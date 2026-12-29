import base64
import io
import queue
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

from backend.speech.moss_tts import MossSpeechService
from backend.speech.windows_tts import SpeechError, WindowsSpeechService


class MossStreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = MossSpeechService(Path(self.temp.name))
        self.addCleanup(self.service.close)
        self.voices = patch.object(self.service, '_voice_paths', return_value={'moss:axx-alba': (Path('sample.wav'), 'Axx Alba')})
        self.voices.start(); self.addCleanup(self.voices.stop)
        self.body = {'text': 'Hola. Hello.', 'voice': 'moss:axx-alba'}

    def test_speech_service_does_not_load_an_unselected_moss_model(self):
        with patch('backend.speech.moss_tts.MossSpeechService') as moss:
            service = WindowsSpeechService(Path(self.temp.name))
            self.addCleanup(service.close)
            moss.return_value.start_warmup.assert_not_called()

    def test_listing_voices_does_not_load_an_unselected_model(self):
        with patch.object(self.service, 'start_warmup') as warm:
            self.assertEqual(self.service.voices()[0]['name'], 'moss:axx-alba')
            warm.assert_not_called()

    def test_selected_moss_voice_still_prepares_its_worker(self):
        called = threading.Event()
        with patch.object(self.service, '_ensure_worker', side_effect=lambda: called.set()), \
                patch.object(self.service, '_request', return_value=iter(())):
            self.service.prepare({'voice':'moss:axx-alba'})
            self.assertTrue(called.wait(2))
            deadline=time.monotonic()+2
            while self.service._preparing is not None and time.monotonic()<deadline:time.sleep(.01)
            self.assertIsNone(self.service._preparing)

    def test_stopped_worker_closes_stdin_once(self):
        import io
        from types import SimpleNamespace
        stream = io.BytesIO()
        process = SimpleNamespace(stdin=stream)
        self.service._worker = (process, None, None)
        with patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.service._stop_worker()
            self.service._stop_worker()
            terminate.assert_called_once_with(process, None)
        self.assertTrue(stream.closed)
        self.assertIsNone(self.service._worker)
        with self.assertRaises(BrokenPipeError):
            self.service._send(process, {'cancel': True})

    def test_worker_import_does_not_write_into_packaged_sources(self):
        sources = Path(self.temp.name) / 'packaged-speech'
        sources.mkdir()
        (sources / 'speech_text.py').write_text('VALUE = 1\n')
        worker = sources / 'worker.py'
        worker.write_text('import speech_text, sys\nprint(\'{"ready":true}\', flush=True)\nsys.stdin.read()\n')
        self.service.root = sources
        self.service.python, self.service.script = Path(sys.executable), worker
        process, _, _ = self.service._ensure_worker()
        self.assertIsNone(process.poll())
        self.assertFalse((sources / '__pycache__').exists())

    @staticmethod
    def event():
        return {'chunk': True, 'pcm_base64': base64.b64encode(b'\x01\x00' * 240).decode(),
                'sample_rate': 24000, 'channels': 1}

    def finish(self):
        deadline = time.monotonic() + 2
        while not self.service._stream['done']:
            if time.monotonic() > deadline: self.fail('stream did not finish')
            time.sleep(.01)

    def test_audio_available_before_generation_finishes_and_poll_is_replayable(self):
        gate = threading.Event()
        def generate(_):
            yield self.event()
            gate.wait(2)
            yield self.event()
        with patch.object(self.service, '_request', side_effect=generate):
            sid = self.service.start_stream(self.body)['stream_id']
            try:
                deadline = time.monotonic() + 1
                while not self.service._stream['events'] and time.monotonic() < deadline: time.sleep(.01)
                body = {'stream_id': sid, 'after': 0}
                first = self.service.poll_stream(body)
                self.assertFalse(first['done'])
                self.assertEqual(len(first['events']), 1)
                self.assertEqual(first['events'], self.service.poll_stream(body)['events'])
            finally: gate.set()
            self.finish()
            final = self.service.poll_stream({'stream_id': sid, 'after': 1})
            self.assertTrue(final['done'])
            self.assertEqual(final['events'][0]['seq'], 2)

    def test_invalid_voice_and_cursor_are_rejected(self):
        with self.assertRaises(SpeechError): self.service.start_stream({**self.body, 'voice': '../../other'})
        for body in ({'stream_id': 'x', 'after': -1}, {'stream_id': 'x', 'after': True}, {'stream_id': 'x', 'after': 0}):
            with self.assertRaises(SpeechError): self.service.poll_stream(body)

    def test_selected_language_reaches_worker_and_invalid_language_is_rejected(self):
        for language in (None, 2, '', 'es;command', 'spanish'):
            with self.assertRaises(SpeechError):
                self.service.start_stream({**self.body, 'language': language})
        received = []
        def generate(request):
            received.append(request)
            yield self.event()
        with patch.object(self.service, '_request', side_effect=generate):
            self.service.start_stream({**self.body, 'language': 'es-DO'})
            self.finish()
        self.assertEqual(received[0]['language'], 'es-DO')

    def test_invalid_audio_ends_stream_with_error(self):
        with patch.object(self.service, '_request', return_value=({**self.event(), 'sample_rate': 0} for _ in range(1))):
            sid = self.service.start_stream(self.body)['stream_id']
            self.finish()
            result = self.service.poll_stream({'stream_id': sid, 'after': 0})
            self.assertTrue(result['done'])
            self.assertEqual(result['error']['code'], 'PROCESS_FAILURE')
            self.assertFalse(result['events'])

    def test_poll_batch_is_bounded_and_old_stream_expires(self):
        with patch.object(self.service, '_request', side_effect=lambda _: iter(self.event() for _ in range(12))):
            sid = self.service.start_stream(self.body)['stream_id']; self.finish()
            result = self.service.poll_stream({'stream_id': sid, 'after': 0})
            self.assertEqual(len(result['events']), 8); self.assertFalse(result['done'])
            self.assertTrue(self.service.poll_stream({'stream_id': sid, 'after': 8})['done'])
            self.service.start_stream(self.body); self.finish()
            with self.assertRaises(SpeechError): self.service.poll_stream({'stream_id': sid, 'after': 0})

    def enable_cache(self):
        reference = Path(self.temp.name) / 'reference.wav'
        reference.write_bytes(b'private-reference')
        self.service._voice_paths.return_value = {'moss:axx-alba': (reference, 'Axx Alba')}
        self.service.root = Path(self.temp.name)
        self.service.models = self.service.root / 'models'
        (self.service.root / 'onnx_tts_runtime.py').write_text('# engine fixture')
        (self.service.root / 'ort_cpu_runtime.py').write_text('# engine fixture')
        return reference

    def test_axxmorcito_cache_tracks_selected_language_reference(self):
        spanish = self.enable_cache()
        english = self.service.personal_samples / 'axx-morcito-en.wav'
        english.parent.mkdir(parents=True, exist_ok=True)
        english.write_bytes(b'private-english-reference')
        self.service._voice_paths.return_value = {'moss:axx-morcito': (spanish, 'Axxmorcito')}
        request = {'voice': 'moss:axx-morcito', 'text': 'Hello, I can help.', 'language': 'en'}
        english_key = self.service._cache_path(request)
        spanish_key = self.service._cache_path({**request, 'language': 'es'})
        self.assertNotEqual(english_key, spanish_key)
        english.write_bytes(b'changed-english-reference')
        self.assertNotEqual(english_key, self.service._cache_path(request))
        self.assertEqual(spanish_key, self.service._cache_path({**request, 'language': 'es'}))

    def test_cached_stream_preserves_pcm_without_loading_model(self):
        self.enable_cache()
        request = {**self.body, 'id': 'request1', 'stream': True}
        responses = queue.Queue()
        responses.put({**self.event(), 'id': request['id']})
        responses.put({'id': request['id'], 'ok': True})
        worker = (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None), None, responses)
        with patch.object(self.service, '_ensure_worker', return_value=worker):
            original = list(self.service._request(request))
        with patch.object(self.service, '_ensure_worker', side_effect=AssertionError('cache must bypass the model')):
            replay = list(self.service._request({**request, 'id': 'request2'}))
            wav = self.service.synthesize(self.body)
            self.assertFalse(wav['playback_verified'])
            self.assertEqual(wav['evidence']['frames'], 240)
        self.assertEqual(b''.join(base64.b64decode(e['pcm_base64']) for e in original),
                         b''.join(base64.b64decode(e['pcm_base64']) for e in replay))
        self.assertTrue(all(e['cache_hit'] and e['id'] == 'request2' for e in replay))
        self.assertEqual(self.service._cache_path({**request, 'language': 'es-DO'}),
                         self.service._cache_path({**request, 'language': 'es'}))
        self.assertNotEqual(self.service._cache_path(request), self.service._cache_path({**request, 'text': 'Otra frase.'}))
        old_path = self.service._cache_path(request)
        reference = self.service._voice_paths.return_value['moss:axx-alba'][0]
        reference.write_bytes(b'new-private-voice')
        self.assertNotEqual(old_path, self.service._cache_path(request))

    def test_private_phrase_bank_reuses_only_matching_reference(self):
        self.enable_cache()
        reference = self.service._voice_paths.return_value['moss:axx-alba'][0]
        self.service._voice_paths.return_value = {'moss:axx-morcito': (reference, 'Axxmorcito')}
        request = {'id': 'bank1', 'text': 'Hola, señor.', 'voice': 'moss:axx-morcito', 'language': 'es', 'stream': True}
        cache_path = self.service._cache_path(request)
        bank_path = self.service._phrase_bank_path(request, cache_path)
        bank_path.parent.mkdir(parents=True)
        with wave.open(str(bank_path), 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(24000)
            output.writeframes(b'\x01\x00' * 240)
        with patch.object(self.service, '_ensure_worker', side_effect=AssertionError('bank must bypass MOSS')):
            events = list(self.service._request(request))
        self.assertTrue(events and all(event['cache_hit'] for event in events))
        self.assertEqual(self.service.status()['phrase_bank_files'], 1)
        reference.write_bytes(b'changed-reference')
        self.assertNotEqual(bank_path, self.service._phrase_bank_path(request, self.service._cache_path(request)))

    def test_cancelled_audio_is_not_cached(self):
        self.enable_cache()
        request = {**self.body, 'id': 'cancel', 'stream': True}
        responses = queue.Queue()
        responses.put({**self.event(), 'id': 'cancel'})
        responses.put({'id': 'cancel', 'cancelled': True})
        worker = (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None), None, responses)
        with patch.object(self.service, '_ensure_worker', return_value=worker):
            with self.assertRaises(SpeechError): list(self.service._request(request))
        self.assertFalse(self.service._cache_path(request).exists())

    def test_running_worker_switches_to_new_personal_reference_before_caching(self):
        self.enable_cache()
        self.voices.stop()
        service = self.service
        service.python = Path(sys.executable)
        service.samples = service.root / 'samples'
        for folder in (service.samples, service.personal_samples,
                       service.models / 'MOSS-TTS-Nano-100M-ONNX',
                       service.models / 'MOSS-Audio-Tokenizer-Nano-ONNX'):
            folder.mkdir(parents=True, exist_ok=True)
        service.script = service.root / 'fixture_worker.py'
        service.script.with_name('speech_text.py').write_text('# cache fingerprint fixture')
        # Exercise the real worker protocol/resolution with deterministic WAVs;
        # only the expensive neural runtime is replaced.
        service.script.write_text(f'''
import sys, wave
from types import SimpleNamespace
sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
from backend.speech import moss_worker as worker
class Runtime:
    rng = SimpleNamespace(bit_generator=SimpleNamespace(state={{}}))
    def encode_reference_audio(self, path): return path
    def synthesize_single_chunk(self, **kwargs): self.emit_pcm(b'', 24000, 1)
    def synthesize(self, *, prompt_audio_path, output_audio_path, **kwargs):
        output_audio_path.write_bytes(prompt_audio_path.read_bytes())
        if self.emit_pcm:
            with wave.open(str(prompt_audio_path), 'rb') as audio:
                self.emit_pcm(audio.readframes(audio.getnframes()), audio.getframerate(), audio.getnchannels())
worker.create_runtime = lambda *_: Runtime()
worker.main()
''', encoding='utf-8')
        def sample(path, value):
            with wave.open(str(path), 'wb') as output:
                output.setnchannels(1); output.setsampwidth(2); output.setframerate(24000)
                output.writeframes(bytes((value, 0)) * 240)
            return path.read_bytes()
        reference_a = sample(service.samples / 'axx-alba.wav', 1)
        with service._busy:
            list(service._request({'id': 'prepareA', 'voice': self.body['voice'], 'prepare': True}))
        self.assertEqual(base64.b64decode(service.synthesize(self.body)['audio_base64']), reference_a)
        running = service._worker[0]
        reference_b = sample(service.personal_samples / 'axx-alba.wav', 2)
        self.assertEqual(base64.b64decode(service.synthesize(self.body)['audio_base64']), reference_b)
        self.assertIs(service._worker[0], running, 'Reference changes must not reload ONNX')
        service._stop_worker()
        restarted = MossSpeechService(Path(self.temp.name))
        self.addCleanup(restarted.close)
        for name in ('root', 'models', 'samples', 'python', 'script'):
            setattr(restarted, name, getattr(service, name))
        with patch.object(restarted, '_ensure_worker', side_effect=AssertionError('Expected persistent B cache')):
            self.assertEqual(base64.b64decode(restarted.synthesize(self.body)['audio_base64']), reference_b)

    def test_reference_changed_during_generation_is_not_cached(self):
        reference = self.enable_cache()
        request = {**self.body, 'id': 'changing', 'stream': True}
        original_key = self.service._cache_path(request)
        responses = queue.Queue()
        def send(*_):
            reference.write_bytes(b'changed-during-generation')
            responses.put({**self.event(), 'id': request['id']})
            responses.put({'id': request['id'], 'ok': True})
        worker = (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None), None, responses)
        with patch.object(self.service, '_ensure_worker', return_value=worker), patch.object(self.service, '_send', side_effect=send):
            self.assertTrue(list(self.service._request(request)))
        self.assertNotEqual(original_key, self.service._cache_path(request))
        self.assertFalse(original_key.exists())
        self.assertFalse(self.service._cache_path(request).exists())

    def test_cache_rejects_truncated_wav_and_stays_bounded(self):
        self.enable_cache()
        path = self.service._cache_path(self.body)
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(24000)
            output.writeframes(b'\x01\x00' * 240)
        raw = buffer.getvalue()
        self.service._save_cache(path, raw[:-10])
        self.assertIsNone(self.service._read_cache(path))
        self.service._save_cache(path, b'bad-wav-data' * 10)
        self.assertIsNone(self.service._read_cache(path))
        with patch('backend.speech.moss_tts.MAX_CACHE', len(raw) * 2):
            for index in range(5):
                self.service._save_cache(path.with_name(str(index)+'.wav'), raw)
        self.assertLessEqual(sum(p.stat().st_size for p in path.parent.glob('*.wav')), len(raw)*2)

    def test_background_model_load_does_not_block_cached_speech(self):
        self.enable_cache()
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as output:
            output.setnchannels(1); output.setsampwidth(2); output.setframerate(24000)
            output.writeframes(b'\x01\x00' * 240)
        self.service._save_cache(self.service._cache_path(self.body), buffer.getvalue())
        entered, release = threading.Event(), threading.Event()
        def load():
            entered.set(); release.wait(2)
            raise SpeechError('CANCELLED', 'fixture loading stopped')
        with patch.object(self.service, '_ensure_worker', side_effect=load):
            try:
                self.service.prepare({'voice': self.body['voice']})
                self.assertTrue(entered.wait(1))
                sid = self.service.start_stream(self.body)['stream_id']
                self.finish()
                result = self.service.poll_stream({'stream_id': sid, 'after': 0})
                self.assertIsNone(result['error'])
                self.assertTrue(result['events'][0]['cache_hit'])
                self.assertFalse(release.is_set())
            finally:
                release.set()
                deadline = time.monotonic()+2
                while self.service._preparing and time.monotonic()<deadline: time.sleep(.01)

    def test_moss_worker_emits_mono_pcm_and_conditions_accentless_spanish(self):
        import numpy as np
        from backend.speech import moss_worker
        from types import SimpleNamespace
        fake_meta_codec = {'codec_config': {'sample_rate': 48000, 'channels': 2}}
        emitted = []
        captured_langs = []

        class FakeBaseRuntime:
            def __init__(self, **_kwargs):
                self.codec_meta = fake_meta_codec
                self.manifest = {
                    'prompt_templates': {
                        'user_prompt_prefix_token_ids': [1],
                        'assistant_prompt_prefix_token_ids': [2],
                    },
                    'tts_config': {'audio_start_token_id': 3, 'audio_end_token_id': 4},
                    'generation_defaults': {'max_new_frames': 64},
                }
                self.codec_streaming_session = SimpleNamespace(
                    reset=lambda: None,
                    run_frames=lambda batch: (np.full((1, 2, 1920), 0.2, dtype=np.float32), 1920),
                )

            def encode_text(self, s):
                captured_langs.append(s)
                return [10, 11, 12]

            def build_text_rows(self, ids):
                return [[i] for i in ids]

            def build_audio_prefix_rows(self, codes):
                return list(codes)

            def generate_audio_frames(self, _rows, on_frame=None):
                frames = [[1] * 16, [2] * 16]
                if on_frame:
                    for idx, fr in enumerate(frames):
                        on_frame(frames[:idx + 1], idx, fr)
                return frames

        with patch.dict('sys.modules', {'onnxruntime': SimpleNamespace(), 'onnx_tts_runtime': SimpleNamespace(OnnxTtsRuntime=FakeBaseRuntime)}):
            rt = moss_worker.create_runtime(Path(self.temp.name), Path(self.temp.name) / 'ref')
            rt.emit_pcm = lambda raw, rate, ch: emitted.append((len(raw), rate, ch))
            res = rt.synthesize_single_chunk(text='Perfecto, ya lo tengo listo.', prompt_audio_codes=[[0] * 16], streaming=True)
            rt.estimate_voice_clone_inter_chunk_pause_seconds('Perfecto.')
        self.assertTrue(any('Language: Spanish' in s for s in captured_langs), captured_langs)
        self.assertTrue(emitted and all(rate == 48000 and ch == 1 for _, rate, ch in emitted), emitted)
        self.assertEqual(res['waveform'].shape[1], 1)

    def test_moss_worker_reference_conditioning_trims_and_levels(self):
        import numpy as np
        from backend.speech import moss_worker
        from types import SimpleNamespace
        sr = 48000
        lead = np.zeros(int(sr * 0.4), dtype=np.float32)
        speech = (0.08 * np.sin(2 * np.pi * 165.0 * np.arange(int(sr * 1.0)) / sr) + 0.01).astype(np.float32)
        trail = np.zeros(int(sr * 0.4), dtype=np.float32)
        wav = np.concatenate([lead, speech, trail])[None, None, :]

        class FakeBaseRuntime:
            def __init__(self, **_kwargs):
                pass
            def _load_reference_audio(self, _path):
                return wav

        with patch.dict('sys.modules', {'onnxruntime': SimpleNamespace(), 'onnx_tts_runtime': SimpleNamespace(OnnxTtsRuntime=FakeBaseRuntime)}):
            rt = moss_worker.create_runtime(Path(self.temp.name), Path(self.temp.name) / 'ref')
            cleaned = rt._clean_reference_waveform(wav, sr)
            # Clean, healthy-level reference (60 ms lead/trail, voiced RMS ~0.165) must stay untouched
            clean_lead = np.zeros(int(sr * 0.06), dtype=np.float32)
            clean_speech = (0.233 * np.sin(2 * np.pi * 165.0 * np.arange(int(sr * 1.0)) / sr)).astype(np.float32)
            clean_trail = np.zeros(int(sr * 0.06), dtype=np.float32)
            healthy = np.concatenate([clean_lead, clean_speech, clean_trail])[None, None, :]
            healthy_out = rt._clean_reference_waveform(healthy, sr)
        # Quiet reference with excessive silence IS trimmed (~80 ms lead / 100 ms trail) and boosted
        self.assertLess(cleaned.shape[2], wav.shape[2] - int(sr * 0.5))
        self.assertGreaterEqual(cleaned.shape[2], int(sr * 1.15))
        self.assertLess(abs(float(np.mean(cleaned))), 0.002)
        rms = float(np.sqrt(np.mean(cleaned ** 2)))
        self.assertGreater(rms, 0.08)
        self.assertLessEqual(float(np.max(np.abs(cleaned))), 0.93)
        # Healthy reference retains exact length and RMS within 3%
        self.assertEqual(healthy_out.shape[2], healthy.shape[2])
        healthy_rms_in = float(np.sqrt(np.mean(healthy ** 2)))
        healthy_rms_out = float(np.sqrt(np.mean(healthy_out ** 2)))
        self.assertLess(abs(healthy_rms_out - healthy_rms_in) / healthy_rms_in, 0.03)


class MossResourceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = MossSpeechService(Path(self.temp.name))
        self.addCleanup(self.service.close)
        self.service._idle_timeout = 0  # tests drive timers explicitly
        self.voice_patch = patch.object(self.service, '_voice_paths', return_value={'moss:axx-alba': (Path('sample.wav'), 'Axx Alba')})
        self.voice_patch.start(); self.addCleanup(self.voice_patch.stop)

    @staticmethod
    def fake_worker():
        return (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None, pid=4321), None, queue.Queue())

    def test_listing_voices_and_status_never_spawns_worker(self):
        with patch.object(self.service, '_ensure_worker', side_effect=AssertionError('must stay lazy')):
            self.assertEqual(self.service.voices()[0]['name'], 'moss:axx-alba')
            status = self.service.status()
        self.assertFalse(status['worker_active'])
        self.assertIsNone(status['worker_pid'])
        self.assertTrue(status['light_alternative']['engine'] == 'piper-onnx')

    def test_idle_worker_is_released_when_inactive_and_kept_when_recent(self):
        worker = self.fake_worker()
        self.service._worker, self.service._ready = worker, True
        self.service._last_activity = time.monotonic() - 121
        with patch.object(self.service, '_idle_timeout', 120), \
                patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.assertTrue(self.service.release_idle())
            terminate.assert_called_once_with(worker[0], None)
        self.assertIsNone(self.service._worker)
        self.assertFalse(self.service._ready)

        recent = self.fake_worker()
        self.service._worker, self.service._ready = recent, True
        self.service._last_activity = time.monotonic()
        with patch.object(self.service, '_idle_timeout', 120), \
                patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.assertFalse(self.service.release_idle())
            terminate.assert_not_called()
        self.assertIs(self.service._worker, recent)

    def test_idle_timer_releases_worker_after_timeout(self):
        worker = self.fake_worker()
        self.service._worker, self.service._ready = worker, True
        self.service._idle_timeout = 0.05
        self.service._last_activity = time.monotonic() - 1
        with patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.service._arm_idle_timer()
            deadline = time.monotonic() + 2
            while self.service._worker is not None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIsNone(self.service._worker)
            terminate.assert_called_once_with(worker[0], None)

    def test_cancel_during_model_load_stops_worker_promptly(self):
        worker = self.fake_worker()
        self.service._worker, self.service._starting = worker, True
        with patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.assertEqual(self.service.cancel_active(), 1)
            terminate.assert_called_once_with(worker[0], None)
        self.assertTrue(self.service._cancelled.is_set())
        self.assertIsNone(self.service._worker)

    def test_uncooperative_cancel_escalates_and_releases_worker(self):
        worker = self.fake_worker()
        self.service._worker, self.service._ready = worker, True
        self.service._busy.acquire()
        self.assertTrue(self.service._busy.locked())
        result = {}
        entered = threading.Event()

        def consume():
            try:
                for _ in self.service._request({'id': 'cancel-1', 'voice': 'moss:axx-alba', 'text': 'Hola.'}):
                    pass
            except SpeechError as error:
                result['code'] = error.code
            finally:
                entered.set()

        with patch.object(self.service, '_ensure_worker', return_value=worker), \
                patch.object(self.service, '_send', return_value=None) as send, \
                patch.object(self.service, '_stop_worker') as stop:
            thread = threading.Thread(target=consume)
            thread.start()
            deadline = time.monotonic() + 2
            while self.service._request_id is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(self.service._request_id, 'cancel-1')
            time.sleep(0.05)
            self.assertEqual(self.service.cancel_active(), 1)
            self.assertTrue(entered.wait(3))
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result.get('code'), 'CANCELLED')
            self.assertGreaterEqual(send.call_count, 2)  # request + cancel
            stop.assert_called()
        self.service._busy.release()
        self.service._worker = None


if __name__ == '__main__': unittest.main()
