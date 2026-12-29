"""Private persistent MOSS worker: incremental PCM, context-aware voice shifts, and cooperative cancellation."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time

if __package__:
    from .speech_text import detect_voice_language, prepare_spoken_text, resolve_language
else:
    from speech_text import detect_voice_language, prepare_spoken_text, resolve_language

try:
    if __package__:
        from .prosody import ProsodyAnalyzer, HumanizerDSP, StreamingMossMaster
    else:
        from prosody import ProsodyAnalyzer, HumanizerDSP, StreamingMossMaster
except ImportError:
    ProsodyAnalyzer = None
    HumanizerDSP = None
    StreamingMossMaster = None

PERSONAL_VOICES = (
    'axx-morcito', 'axx-morcito-calma', 'axx-morcito-emocion', 'axx-morcito-atencion',
    'axx-sam',
    'axx-valeria', 'axx-elena', 'axx-mateo', 'axx-dante',
    'axx-alba', 'axx-nova', 'axx-aura', 'axx-titan'
)
FALLBACK_VOICES = ('voz_referencia', 'voz_referencia_completo')


class SynthesisCancelled(Exception):
    pass


class WarmupComplete(Exception):
    pass


class _SilentChunkRetry(Exception):
    pass


def create_runtime(model_root, cache_root):
    import numpy as np
    import onnxruntime as ort
    from onnx_tts_runtime import OnnxTtsRuntime

    class LazySession:
        def __init__(self, factory):
            self._factory = factory
            self._session = None

        def _get(self):
            if self._session is None:
                self._session = self._factory()
            return self._session

        def run(self, *args, **kwargs):
            return self._get().run(*args, **kwargs)

        def get_outputs(self, *args, **kwargs):
            return self._get().get_outputs(*args, **kwargs)

        def get_inputs(self, *args, **kwargs):
            return self._get().get_inputs(*args, **kwargs)

        def get_providers(self, *args, **kwargs):
            return self._get().get_providers(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._get(), name)

    class StreamingRuntime(OnnxTtsRuntime):
        def __init__(self, **kwargs):
            self.reference_codes = {}
            self.mood_reference_codes = {}
            self.mood_codes_by_mood = {}
            self.active_language = 'es'
            self.active_voice_name = ''
            self.language_prompt_tokens = {}
            self.emit_pcm = None
            self.cancelled = threading.Event()
            super().__init__(**kwargs)

        def _session(self, path_value):
            options = ort.SessionOptions()
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.intra_op_num_threads = self.thread_count
            options.inter_op_num_threads = 1
            options.add_session_config_entry('session.intra_op.allow_spinning', '0')
            options.add_session_config_entry('session.inter_op.allow_spinning', '0')
            return ort.InferenceSession(str(path_value), sess_options=options, providers=['CPUExecutionProvider'])

        def _create_sessions(self):
            tts, codec = self.tts_meta_path.parent, self.codec_meta_path.parent
            int8_dir = tts.parent / 'MOSS-TTS-Nano-100M-ONNX-INT8'
            int8_overrides = {}
            if os.environ.get('AXX_MOSS_FP32') != '1' and (int8_dir / 'int8-verified.json').is_file():
                try:
                    receipt = json.loads((int8_dir / 'int8-verified.json').read_text(encoding='utf-8'))
                    fp = []
                    for nm in ('moss_tts_prefill.onnx', 'moss_tts_decode_step.onnx', 'moss_tts_global_shared.data',
                               'moss_tts_local_fixed_sampled_frame.onnx', 'moss_tts_local_shared.data'):
                        p = tts / nm
                        if p.is_file():
                            st = p.stat()
                            fp.append([nm, st.st_size, st.st_mtime_ns])
                    if receipt.get('verified') is True and receipt.get('fp32_fingerprint') == fp:
                        chosen = receipt.get('chosen') or {}
                        mapping = {
                            'prefill': 'moss_tts_prefill.int8.onnx',
                            'decode': 'moss_tts_decode_step.int8.onnx',
                            'local_fixed_sampled_frame': 'moss_tts_local_fixed_sampled_frame.int8.onnx',
                        }
                        for key in chosen.get('sessions', []):
                            if key in mapping and (int8_dir / mapping[key]).is_file():
                                int8_overrides[key] = int8_dir / mapping[key]
                except (OSError, ValueError):
                    int8_overrides = {}
            configs = {
                'prefill': (tts, self.tts_meta['files'], 'prefill'),
                'decode': (tts, self.tts_meta['files'], 'decode_step'),
                'local_fixed_sampled_frame': (tts, self.tts_meta['files'], 'local_fixed_sampled_frame'),
                'codec_encode': (codec, self.codec_meta['files'], 'encode'),
                'codec_decode_step': (codec, self.codec_meta['files'], 'decode_step'),
            }
            return {
                name: LazySession(
                    (lambda p=int8_overrides[name]: self._session(p))
                    if name in int8_overrides
                    else (lambda f=folder, fl=files, k=key: self._session(f / fl[k]))
                )
                for name, (folder, files, key) in configs.items()
            }

        @staticmethod
        def _clean_reference_waveform(waveform, sample_rate: int):
            arr = np.asarray(waveform, dtype=np.float32).copy()
            if arr.ndim != 3 or arr.shape[2] < int(sample_rate * 0.2):
                return arr
            # Work on mono view to locate speech bounds cleanly
            mono = arr[0].mean(axis=0)
            mono = mono - float(np.mean(mono))
            active = np.where(np.abs(mono) > 0.01)[0]
            trimmed_head = False
            trimmed_tail = False
            if len(active) >= int(sample_rate * 0.15):
                first_idx = int(active[0])
                last_idx = int(active[-1])
                lead_keep = int(0.080 * sample_rate)
                trail_keep = int(0.100 * sample_rate)
                start = max(0, first_idx - lead_keep) if first_idx > int(0.120 * sample_rate) else 0
                end = min(arr.shape[2], last_idx + trail_keep) if (arr.shape[2] - 1 - last_idx) > int(0.150 * sample_rate) else arr.shape[2]
                if end - start >= int(sample_rate * 0.25):
                    trimmed_head = start > 0
                    trimmed_tail = end < arr.shape[2]
                    arr = arr[:, :, start:end].copy()
            # DC removal per channel
            arr -= np.mean(arr, axis=2, keepdims=True)
            # Only adjust loudness when outside the healthy [0.11, 0.22] voiced RMS band
            mono2 = arr[0].mean(axis=0)
            voiced = mono2[np.abs(mono2) > 0.01]
            if len(voiced) >= 64:
                voiced_rms = float(np.sqrt(np.mean(voiced.astype(np.float64) ** 2)))
                if 1e-4 < voiced_rms < 0.11:
                    gain = float(np.clip(0.145 / voiced_rms, 1.0, 2.0))
                    arr *= gain
                elif voiced_rms > 0.22:
                    gain = float(np.clip(0.175 / voiced_rms, 0.55, 1.0))
                    arr *= gain
            # C1 soft-knee ceiling only when peak exceeds 0.94
            peak = float(np.max(np.abs(arr))) if arr.size else 0.0
            if peak > 0.94:
                knee, ceiling = 0.84, 0.92
                h = ceiling - knee
                abs_a = np.abs(arr)
                mask = abs_a > knee
                arr[mask] = np.sign(arr[mask]) * (knee + h * np.tanh((abs_a[mask] - knee) / h))
            # Edge cosine fades only when trimmed or non-zero at boundary
            if trimmed_head or (arr.shape[2] > 0 and float(np.max(np.abs(arr[:, :, 0]))) > 0.005):
                fi = min(int(0.008 * sample_rate), arr.shape[2] // 4)
                if fi > 0:
                    c_in = 0.5 * (1.0 - np.cos(np.pi * np.arange(fi, dtype=np.float32) / fi))
                    arr[:, :, :fi] *= c_in[None, None, :]
            if trimmed_tail or (arr.shape[2] > 0 and float(np.max(np.abs(arr[:, :, -1]))) > 0.005):
                fo = min(int(0.015 * sample_rate), arr.shape[2] // 4)
                if fo > 0:
                    c_out = 0.5 * (1.0 + np.cos(np.pi * np.arange(fo, dtype=np.float32) / fo))
                    arr[:, :, -fo:] *= c_out[None, None, :]
            return arr.astype(np.float32, copy=False)

        def _load_reference_audio(self, reference_audio_path):
            raw = super()._load_reference_audio(reference_audio_path)
            target_sr = int(self.codec_meta['codec_config']['sample_rate'])
            return self._clean_reference_waveform(raw, target_sr)

        def encode_reference_audio(self, reference_audio_path):
            path = Path(reference_audio_path).resolve()
            codec_files = sorted(self.codec_meta_path.parent.glob('*'))
            signature = 'refprep-v3|' + '|'.join(f'{p.name}:{p.stat().st_size}:{p.stat().st_mtime_ns}'
                                                 for p in codec_files if p.is_file())
            key = hashlib.sha256(path.read_bytes() + signature.encode()).hexdigest()
            if key not in self.reference_codes:
                cache = cache_root / (key + '.json')
                try:
                    codes = json.loads(cache.read_text(encoding='utf-8'))
                    if not isinstance(codes, list) or not 1 <= len(codes) <= 2000 or any(
                            not isinstance(row, list) or len(row) != 16 or any(type(v) is not int or not 0 <= v < 1024 for v in row)
                            for row in codes):
                        raise ValueError('Invalid reference code cache')
                except (OSError, ValueError):
                    codes = super().encode_reference_audio(path)
                    cache_root.mkdir(parents=True, exist_ok=True)
                    temp = cache.with_suffix('.tmp')
                    temp.write_text(json.dumps(codes), encoding='utf-8')
                    temp.replace(cache)
                # Cap reference prompt to 96 frames (~7.68s) so complete reference sentences stay intact without mid-word truncation
                self.reference_codes[key] = codes[:96] if isinstance(codes, list) else codes
            return self.reference_codes[key]

        def build_voice_clone_request_rows(self, prompt_audio_codes, text_token_ids, language_name='Spanish'):
            prefix_text_token_ids = [
                *self.manifest["prompt_templates"]["user_prompt_prefix_token_ids"],
                int(self.manifest["tts_config"]["audio_start_token_id"]),
            ]
            lang_tokens = self.language_prompt_tokens.get(language_name)
            if lang_tokens is None:
                lang_prompt = f"- Instruction: None - Tokens: None - Quality: None - Sound Event: None - Ambient Sound: None - Language: {language_name} - Text: "
                lang_tokens = self.encode_text(lang_prompt)
                self.language_prompt_tokens[language_name] = lang_tokens
            suffix_text_token_ids = [
                int(self.manifest["tts_config"]["audio_end_token_id"]),
                *lang_tokens,
                *text_token_ids,
                *self.manifest["prompt_templates"]["assistant_prompt_prefix_token_ids"],
                int(self.manifest["tts_config"]["audio_start_token_id"]),
            ]
            rows = [
                *self.build_text_rows(prefix_text_token_ids),
                *self.build_audio_prefix_rows(prompt_audio_codes),
                *self.build_text_rows(suffix_text_token_ids),
            ]
            return {
                "inputIds": rows,
                "attentionMask": [[1 for _ in rows]],
            }

        def synthesize_single_chunk(self, *, text, prompt_audio_codes, streaming):
            chunk_mood = ProsodyAnalyzer.detect_mood(text) if ProsodyAnalyzer is not None else 'neutral'
            clean_text = re.sub(r'^[¡¿\s]+', '', text).strip() or text.strip()
            rate = int(self.codec_meta['codec_config']['sample_rate'])
            lang_code = self.active_language if self.active_language in ('es', 'en') else detect_voice_language(text, 'auto')
            language_name = 'English' if lang_code == 'en' else 'Spanish'

            defaults = self.manifest.get('generation_defaults') or {}
            old_max = defaults.get('max_new_frames', 375)
            char_len = len(clean_text)
            frames = []
            tokens = []
            waveforms = []

            for attempt in range(3):
                active_codes = (
                    self.mood_codes_by_mood.get(chunk_mood, prompt_audio_codes)
                    if attempt == 0 else prompt_audio_codes
                )
                attempt_text = clean_text if attempt == 0 else (
                    clean_text if clean_text[-1:] in '.!?' else clean_text + '.'
                )
                tokens = self.encode_text(attempt_text)
                rows = self.build_voice_clone_request_rows(active_codes, tokens, language_name=language_name)
                pending, waveforms = [], []
                emitted = 0
                decoded_frames = 0
                chunk_master = (
                    StreamingMossMaster(rate, voice_id=self.active_voice_name, mood=chunk_mood)
                    if StreamingMossMaster is not None else None
                )
                self.codec_streaming_session.reset()
                defaults['max_new_frames'] = min(
                    int(old_max),
                    max(32, min(len(tokens) * 5 + 16, int(char_len * 1.40) + 16))
                )

                def decode(force=False):
                    nonlocal emitted, decoded_frames
                    budget = 2 if emitted == 0 else 4
                    if not pending:
                        if force and emitted > 0 and chunk_master is not None:
                            tail = chunk_master.flush_tail()
                            if len(tail) > 0:
                                tail_wav = tail[:, None]
                                waveforms.append(tail_wav)
                                emitted += len(tail_wav)
                                if self.emit_pcm:
                                    self.emit_pcm(np.clip(tail_wav * 32767, -32768, 32767).astype('<i2').tobytes(), rate, 1)
                        return
                    if not force and len(pending) < budget:
                        return
                    frames_batch = list(pending)
                    pending.clear()
                    decoded = self.codec_streaming_session.run_frames(frames_batch)
                    if decoded is None:
                        return
                    audio, length = decoded
                    if length <= 0:
                        return
                    waveform = np.asarray(audio[0, :, :length].T, dtype=np.float32)
                    if waveform.ndim == 2 and waveform.shape[1] > 1:
                        waveform = waveform.mean(axis=1, keepdims=True)
                    decoded_frames += len(frames_batch)

                    if chunk_master is not None and len(waveform) > 0:
                        mono = chunk_master.process(
                            waveform[:, 0],
                            is_first=(emitted == 0),
                            is_last=force,
                        )
                        waveform = mono[:, None]
                    else:
                        if emitted == 0 and len(waveform) > 32:
                            fade_in = min(int(0.0015 * rate), len(waveform) // 2)
                            if fade_in > 0:
                                curve_in = 0.5 * (1.0 - np.cos(np.pi * np.arange(fade_in, dtype=np.float32) / fade_in))
                                waveform[:fade_in] *= curve_in[:, None]
                        if force and len(waveform) > 64:
                            fade_len = min(int(0.015 * rate), len(waveform) // 2)
                            if fade_len > 0:
                                waveform[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)[:, None]

                    if len(waveform) == 0:
                        return
                    waveforms.append(waveform)
                    emitted += len(waveform)
                    if self.emit_pcm:
                        self.emit_pcm(np.clip(waveform * 32767, -32768, 32767).astype('<i2').tobytes(), rate, 1)

                def on_frame(_frames, _index, frame):
                    if self.cancelled.is_set():
                        raise SynthesisCancelled()
                    pending.append(list(frame))
                    decode()

                try:
                    if self.cancelled.is_set():
                        raise SynthesisCancelled()
                    frames = self.generate_audio_frames(rows, on_frame=on_frame)
                    decode(True)
                    if self.cancelled.is_set():
                        raise SynthesisCancelled()
                    if waveforms:
                        break
                finally:
                    defaults['max_new_frames'] = old_max
                    self.codec_streaming_session.reset()

            waveform = np.concatenate(waveforms) if waveforms else np.zeros((0, 1), dtype=np.float32)
            return {'text': text, 'text_token_ids': tokens, 'generated_frames': frames, 'waveform': waveform}

        def estimate_voice_clone_inter_chunk_pause_seconds(self, text_chunk):
            # Context-aware inter-chunk breath pause aligned with original human cadence
            stripped = str(text_chunk).rstrip()
            chunk_mood = ProsodyAnalyzer.detect_mood(stripped) if ProsodyAnalyzer is not None else 'neutral'
            if chunk_mood == 'serious':
                seconds = .22
            elif chunk_mood in ('affectionate', 'reflective'):
                seconds = .18
            elif chunk_mood == 'intro':
                seconds = .09
            elif stripped.endswith(('?', '¿', '!', '¡')):
                seconds = .16
            elif stripped.endswith((',', ';', ':')):
                seconds = .07
            else:
                seconds = .14
            if self.emit_pcm:
                rate = int(self.codec_meta['codec_config']['sample_rate'])
                channels = 1
                if HumanizerDSP is not None:
                    pause_arr = HumanizerDSP.create_natural_breath_pause(
                        int(round(seconds * 1000)), rate, breath=(seconds >= 0.16)
                    )
                    pause_bytes = np.clip(pause_arr * 32767.0, -32768.0, 32767.0).astype('<i2').tobytes()
                else:
                    pause_bytes = bytes(round(rate * seconds) * channels * 2)
                self.emit_pcm(pause_bytes, rate, channels)
            return seconds

    default_threads = str(min(4, max(2, (os.cpu_count() or 4) // 2)))
    threads = max(2, min(8, int(os.environ.get('AXX_MOSS_THREADS', default_threads))))
    return StreamingRuntime(model_dir=model_root, thread_count=threads, execution_provider='cpu')


def main():
    model_root, personal_samples, output_root = (Path(p).resolve() for p in sys.argv[1:4])
    sys.path.insert(0, str(model_root.parent))
    started = time.monotonic()
    runtime = create_runtime(model_root, output_root.parent / 'reference-cache')
    voices = {f'moss:{name}': name for name in (*PERSONAL_VOICES, *FALLBACK_VOICES)}
    output_root.mkdir(parents=True, exist_ok=True)
    requests, events, event_lock = queue.Queue(maxsize=2), {}, threading.Lock()

    def receive():
        for line in sys.stdin:
            try:
                request = json.loads(line)
                request_id = request['id']
                if not isinstance(request_id, str) or not request_id.isascii() or not request_id.isalnum() or len(request_id) > 32:
                    continue
                with event_lock:
                    if request.get('cancel'):
                        if request_id in events:
                            events[request_id].set()
                        continue
                    event = threading.Event()
                    events[request_id] = event
                requests.put((request, event))
            except (ValueError, KeyError, TypeError):
                continue
        requests.put(None)

    threading.Thread(target=receive, daemon=True).start()
    print(json.dumps({'ready': True, 'startup_ms': round((time.monotonic() - started) * 1000)}), flush=True)
    while True:
        entry = requests.get()
        if entry is None:
            break
        request, runtime.cancelled = entry
        request_id = request['id']
        output = output_root / f'{request_id}.wav'
        started = time.monotonic()
        try:
            name = voices[request['voice']]
            voice = model_root.parent / 'samples' / f'{name}.wav'
            personal = personal_samples / f'{name}.wav'
            # Match the service's current reference instead of its startup path.
            if name in PERSONAL_VOICES and personal.is_file():
                voice = personal
            # Axxmorcito styles may ship their own English reference; otherwise
            # they share the base English clip.
            morcito = name.startswith('axx-morcito')
            english = personal_samples / f'{name}-en.wav'
            if morcito and not english.is_file():
                english = personal_samples / 'axx-morcito-en.wav'
            lang = detect_voice_language(request.get('text', ''), request.get('language', 'auto'))
            runtime.active_language = lang
            runtime.active_voice_name = name
            is_english = (
                morcito and not request.get('prepare') and english.is_file() and lang == 'en'
            )
            if is_english:
                voice = english

            # Populate mood-specific reference codes for automatic contextual shifts on base axx-morcito
            runtime.mood_reference_codes = {}
            runtime.mood_codes_by_mood = {}
            if name == 'axx-morcito' and not request.get('prepare') and lang != 'en':
                style_map = (
                    ('axx-morcito-calma.wav', ('serious', 'affectionate', 'reflective')),
                    ('axx-morcito-atencion.wav', ('question',)),
                    ('axx-morcito-emocion.wav', ('excited',)),
                )
                for filename, moods in style_map:
                    style_file = personal_samples / filename
                    if style_file.is_file():
                        try:
                            style_codes = runtime.encode_reference_audio(style_file)
                            for mood in moods:
                                runtime.mood_codes_by_mood[mood] = style_codes
                        except Exception:
                            pass
            elif morcito and request.get('prepare'):
                for style_file in (
                    personal_samples / 'axx-morcito-calma.wav',
                    personal_samples / 'axx-morcito-atencion.wav',
                    personal_samples / 'axx-morcito-emocion.wav',
                ):
                    if style_file.is_file():
                        try:
                            runtime.encode_reference_audio(style_file)
                        except Exception:
                            pass

            if request.get('prepare'):
                codes = runtime.encode_reference_audio(voice)
                if morcito and english.is_file():
                    runtime.encode_reference_audio(english)
                # Ready means the actual prefill, frame and PCM decoder have
                # executed, not merely that their ONNX sessions were allocated.
                rng_state = runtime.rng.bit_generator.state
                def warm_pcm(*_):
                    raise WarmupComplete()
                runtime.emit_pcm = warm_pcm
                try:
                    runtime.synthesize_single_chunk(text='Hola. Hello.', prompt_audio_codes=codes, streaming=True)
                except WarmupComplete:
                    pass
                finally:
                    runtime.rng.bit_generator.state = rng_state
                    runtime.emit_pcm = None
                print(json.dumps({'id': request_id, 'ok': True}), flush=True)
                continue
            text = request['text']
            if not voice.is_file() or not isinstance(text, str) or not 1 <= len(text.strip()) <= 360 or '\x00' in text:
                raise ValueError('Invalid speech request')

            def emit(raw, rate, channels):
                print(json.dumps({'id': request_id, 'chunk': True, 'pcm_base64': base64.b64encode(raw).decode('ascii'),
                                  'sample_rate': rate, 'channels': channels,
                                  'elapsed_ms': round((time.monotonic() - started) * 1000)}), flush=True)

            runtime.emit_pcm = emit if request.get('stream') else None
            spoken, language = prepare_spoken_text(text, request.get('language', 'auto'))
            runtime.synthesize(text=spoken, prompt_audio_path=voice, output_audio_path=output,
                               streaming=True, sample_mode='fixed', enable_wetext=False,
                               enable_normalize_tts_text=language not in ('es', 'en'),
                               voice_clone_max_text_tokens=84)
            print(json.dumps({'id': request_id, 'ok': True,
                              'elapsed_ms': round((time.monotonic() - started) * 1000)}), flush=True)
        except SynthesisCancelled:
            print(json.dumps({'id': request_id, 'ok': False, 'cancelled': True}), flush=True)
        except Exception:
            print(json.dumps({'id': request_id, 'ok': False}), flush=True)
        finally:
            runtime.emit_pcm = None
            runtime.mood_reference_codes = {}
            runtime.mood_codes_by_mood = {}
            runtime.active_language = 'es'
            runtime.active_voice_name = ''
            if request.get('stream'):
                output.unlink(missing_ok=True)
            with event_lock:
                events.pop(request_id, None)


if __name__ == '__main__':
    main()
