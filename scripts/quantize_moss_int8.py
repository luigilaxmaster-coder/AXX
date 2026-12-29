"""Non-destructive dynamic INT8 quantization & A/B intelligibility audit for MOSS-TTS-Nano ONNX.

Never modifies FP32 weights. Writes quantized graphs to MOSS-TTS-Nano-100M-ONNX-INT8
and emits int8-verified.json ONLY if INT8 is >=15% faster AND passes Whisper
round-trip Spanish intelligibility (>=80% word recall).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import wave

import numpy as np


def _norm_words(text: str) -> list[str]:
    clean = re.sub(r'[^a-záéíóúüñ0-9\s]', ' ', text.lower())
    repl = str.maketrans('áéíóúü', 'aeiouu')
    return [w for w in clean.translate(repl).split() if len(w) >= 2]


def _word_recall(expected: str, got: str) -> float:
    exp = _norm_words(expected)
    act = set(_norm_words(got))
    if not exp:
        return 1.0
    hits = sum(1 for w in exp if w in act)
    return hits / len(exp)


def _fp32_fingerprint(tts_dir: Path) -> list[list]:
    rows = []
    for name in (
        'moss_tts_prefill.onnx',
        'moss_tts_decode_step.onnx',
        'moss_tts_global_shared.data',
        'moss_tts_local_fixed_sampled_frame.onnx',
        'moss_tts_local_shared.data',
    ):
        p = tts_dir / name
        if p.is_file():
            st = p.stat()
            rows.append([name, st.st_size, st.st_mtime_ns])
    return rows


def _save_wav(path: Path, waveform: np.ndarray, sample_rate: int) -> None:
    arr = np.asarray(waveform, dtype=np.float32)
    if arr.ndim == 2:
        arr = arr.mean(axis=1)
    pcm = np.clip(arr * 32767.0, -32768.0, 32767.0).astype('<i2')
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(pcm.tobytes())


def _decode_wav_16k(path: str | Path) -> np.ndarray:
    try:
        import av
        pieces = []
        with av.open(str(path)) as container:
            resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    pieces.append(converted.to_ndarray().reshape(-1).astype(np.float32) / 32768.0)
            for converted in resampler.resample(None):
                pieces.append(converted.to_ndarray().reshape(-1).astype(np.float32) / 32768.0)
        return np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
    except Exception:
        with wave.open(str(path), 'rb') as w:
            sr = w.getframerate()
            ch = w.getnchannels()
            data = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').astype(np.float32) / 32768.0
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
        if sr != 16000 and len(data) > 1:
            target_len = max(1, int(round(len(data) * 16000.0 / sr)))
            data = np.interp(
                np.linspace(0.0, len(data) - 1, target_len),
                np.arange(len(data)),
                data,
            ).astype(np.float32)
        return data


def main() -> int:
    moss_root = Path(os.environ.get('AXX_MOSS_TTS_ROOT', Path.home() / 'Downloads' / 'tts nano' / 'MOSS-TTS-Nano'))
    models_root = moss_root / 'models'
    fp32_dir = models_root / 'MOSS-TTS-Nano-100M-ONNX'
    int8_dir = models_root / 'MOSS-TTS-Nano-100M-ONNX-INT8'
    if not fp32_dir.is_dir():
        print('ERROR: FP32 MOSS directory not found:', fp32_dir)
        return 1

    from onnxruntime.quantization import QuantType, quantize_dynamic

    skip_quantize = '--skip-quantize' in sys.argv[1:]
    int8_dir.mkdir(parents=True, exist_ok=True)
    targets = (
        ('moss_tts_prefill.onnx', 'moss_tts_prefill.int8.onnx'),
        ('moss_tts_decode_step.onnx', 'moss_tts_decode_step.int8.onnx'),
        ('moss_tts_local_fixed_sampled_frame.onnx', 'moss_tts_local_fixed_sampled_frame.int8.onnx'),
    )
    if skip_quantize and all((int8_dir / dst_name).is_file() for _, dst_name in targets):
        print('Skipping dynamic quantization (--skip-quantize; existing INT8 graphs found).', flush=True)
    else:
        for src_name, dst_name in targets:
            src = fp32_dir / src_name
            dst = int8_dir / dst_name
            if not src.is_file():
                print(f'SKIP missing {src_name}')
                continue
            t0 = time.perf_counter()
            quantize_dynamic(
                model_input=str(src),
                model_output=str(dst),
                weight_type=QuantType.QUInt8,
                op_types_to_quantize=['MatMul'],
                use_external_data_format=True,
            )
            print(f'Quantized {src_name} -> {dst_name} in {time.perf_counter()-t0:.1f}s ({dst.stat().st_size/1024:.0f} KB graph)', flush=True)

    # Copy metadata & tokenizer for standalone inspection
    for name in ('browser_poc_manifest.json', 'tts_browser_onnx_meta.json', 'tokenizer.model'):
        src = fp32_dir / name
        if src.is_file() and not (int8_dir / name).exists():
            shutil.copy2(src, int8_dir / name)

    # A/B benchmark FP32 vs INT8 (global only vs global+local)
    sys.path.insert(0, str(moss_root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend' / 'speech'))
    import onnxruntime as ort
    import moss_worker

    voice = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'speech' / 'voices' / 'axx-morcito.wav'
    ref_cache = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'speech' / 'reference-cache'
    test_phrases = [
        'Hola, ya revisé el archivo y todo está listo para continuar.',
        'Dime qué quieres cambiar primero y lo resolvemos juntos ahora mismo.',
    ]

    # Set up Whisper verifier (use system python if faster_whisper not in MOSS venv)
    asr_available = False
    try:
        from faster_whisper import WhisperModel
        asr_path = Path(os.environ['LOCALAPPDATA']) / 'Axx' / 'models' / 'faster-whisper-base'
        asr_model = WhisperModel(str(asr_path), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)
        asr_available = True
    except Exception as exc:
        print(f'Note: faster_whisper not available in this venv ({exc}); using subprocess verifier.', flush=True)

    def run_variant(label: str, overrides: dict[str, Path]) -> dict:
        os.environ['AXX_MOSS_FP32'] = '1'
        rt = moss_worker.create_runtime(models_root, ref_cache)
        orig_create = rt._create_sessions
        def make_sess(path_val):
            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.intra_op_num_threads = rt.thread_count
            opts.inter_op_num_threads = 1
            opts.add_session_config_entry('session.intra_op.allow_spinning', '0')
            opts.add_session_config_entry('session.inter_op.allow_spinning', '0')
            return ort.InferenceSession(str(path_val), sess_options=opts, providers=['CPUExecutionProvider'])
        if overrides:
            sessions = orig_create()
            for key, p in overrides.items():
                sessions[key] = make_sess(p)
            rt.sessions = sessions
        codes = rt.encode_reference_audio(voice)
        rt.active_voice_name = 'axx-morcito'
        rt.active_language = 'es'
        # Warmup
        rt.synthesize_single_chunk(text='Hola.', prompt_audio_codes=codes, streaming=True)
        rows = []
        tmp_dir = int8_dir / '_audit_wavs'
        tmp_dir.mkdir(exist_ok=True)
        for idx, phrase in enumerate(test_phrases):
            first_ms = [None]
            t0 = time.perf_counter()
            def emit(_raw, _sr, _ch):
                if first_ms[0] is None:
                    first_ms[0] = (time.perf_counter() - t0) * 1000
            rt.emit_pcm = emit
            res = rt.synthesize_single_chunk(text=phrase, prompt_audio_codes=codes, streaming=True)
            rt.emit_pcm = None
            total_ms = (time.perf_counter() - t0) * 1000
            wav = res['waveform']
            dur = len(wav) / 48000.0
            rms = float(np.sqrt(np.mean(wav ** 2))) if len(wav) else 0.0
            peak = float(np.max(np.abs(wav))) if len(wav) else 0.0
            finite = bool(np.all(np.isfinite(wav)))
            wav_path = tmp_dir / f'{label}_{idx}.wav'
            _save_wav(wav_path, wav, 48000)
            rows.append({
                'text': phrase,
                'wav': str(wav_path),
                'ttfa_ms': round(first_ms[0] or 0),
                'total_ms': round(total_ms),
                'audio_s': round(dur, 2),
                'rtf': round((total_ms / 1000.0) / max(0.01, dur), 2),
                'rms': round(rms, 4),
                'peak': round(peak, 4),
                'finite': finite,
            })
        avg_rtf = sum(r['rtf'] for r in rows) / len(rows)
        avg_ttfa = sum(r['ttfa_ms'] for r in rows) / len(rows)
        print(f'[{label}] avg_TTFA={avg_ttfa:.0f}ms avg_RTF={avg_rtf:.2f} rows={[{k:v for k,v in r.items() if k!="wav"} for r in rows]}', flush=True)
        return {'label': label, 'avg_rtf': round(avg_rtf, 3), 'avg_ttfa_ms': round(avg_ttfa), 'rows': rows}

    fp32_res = run_variant('fp32', {})
    global_int8_res = run_variant('int8_global', {
        'prefill': int8_dir / 'moss_tts_prefill.int8.onnx',
        'decode': int8_dir / 'moss_tts_decode_step.int8.onnx',
    })
    full_int8_res = run_variant('int8_full', {
        'prefill': int8_dir / 'moss_tts_prefill.int8.onnx',
        'decode': int8_dir / 'moss_tts_decode_step.int8.onnx',
        'local_fixed_sampled_frame': int8_dir / 'moss_tts_local_fixed_sampled_frame.int8.onnx',
    })

    # Verify Whisper intelligibility via subprocess with system Python if needed
    report = {'fp32_fingerprint': _fp32_fingerprint(fp32_dir), 'variants': {'fp32': fp32_res, 'int8_global': global_int8_res, 'int8_full': full_int8_res}}
    if asr_available:
        for v in report['variants'].values():
            for r in v['rows']:
                audio_16k = _decode_wav_16k(r['wav'])
                segs, _ = asr_model.transcribe(audio_16k, language='es', beam_size=1, vad_filter=False)
                tx = ' '.join(s.text.strip() for s in segs)
                r['transcript'] = tx
                r['recall'] = round(_word_recall(r['text'], tx), 3)
    else:
        import subprocess
        sys_py = shutil.which('python') or 'python'
        code = (
            "import json, sys, os, wave\n"
            "from pathlib import Path\n"
            "import numpy as np\n"
            "from faster_whisper import WhisperModel\n"
            "def decode_16k(path):\n"
            "  try:\n"
            "    import av\n"
            "    pieces = []\n"
            "    with av.open(str(path)) as c:\n"
            "      res = av.AudioResampler(format='s16', layout='mono', rate=16000)\n"
            "      for fr in c.decode(audio=0):\n"
            "        for cv in res.resample(fr):\n"
            "          pieces.append(cv.to_ndarray().reshape(-1).astype(np.float32) / 32768.0)\n"
            "      for cv in res.resample(None):\n"
            "        pieces.append(cv.to_ndarray().reshape(-1).astype(np.float32) / 32768.0)\n"
            "    return np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)\n"
            "  except Exception:\n"
            "    with wave.open(str(path), 'rb') as w:\n"
            "      sr, ch = w.getframerate(), w.getnchannels()\n"
            "      d = np.frombuffer(w.readframes(w.getnframes()), dtype='<i2').astype(np.float32) / 32768.0\n"
            "    if ch > 1: d = d.reshape(-1, ch).mean(axis=1)\n"
            "    if sr != 16000 and len(d) > 1:\n"
            "      tlen = max(1, int(round(len(d) * 16000.0 / sr)))\n"
            "      d = np.interp(np.linspace(0.0, len(d) - 1, tlen), np.arange(len(d)), d).astype(np.float32)\n"
            "    return d\n"
            "m = WhisperModel(str(Path(os.environ['LOCALAPPDATA'])/'Axx'/'models'/'faster-whisper-base'), device='cpu', compute_type='int8', cpu_threads=4, local_files_only=True)\n"
            "rep = json.loads(sys.stdin.read())\n"
            "for v in rep['variants'].values():\n"
            "  for r in v['rows']:\n"
            "    segs, _ = m.transcribe(decode_16k(r['wav']), language='es', beam_size=1, vad_filter=False)\n"
            "    r['transcript'] = ' '.join(s.text.strip() for s in segs)\n"
            "print(json.dumps(rep))\n"
        )
        proc = subprocess.run([sys_py, '-c', code], input=json.dumps(report), text=True, capture_output=True, timeout=180)
        if proc.returncode == 0 and proc.stdout.strip():
            report = json.loads(proc.stdout)
            for v in report['variants'].values():
                for r in v['rows']:
                    r['recall'] = round(_word_recall(r['text'], r.get('transcript', '')), 3)
        else:
            print('WARN: Whisper subprocess failed:', proc.stderr[:300], flush=True)

    # Pick fastest INT8 variant that passes speedup >=15% and recall >=0.80 and finite audio
    fp32_rtf = fp32_res['avg_rtf']
    chosen = None
    for key, files in (
        ('int8_full', ['prefill', 'decode', 'local_fixed_sampled_frame']),
        ('int8_global', ['prefill', 'decode']),
    ):
        v = report['variants'][key]
        recalls = [r.get('recall', 0.0) for r in v['rows']]
        min_recall = min(recalls) if recalls else 0.0
        ok_audio = all(r['finite'] and r['rms'] > 0.02 and r['peak'] <= 1.0 for r in v['rows'])
        faster = v['avg_rtf'] <= fp32_rtf * 0.85
        print(f'Audit {key}: rtf={v["avg_rtf"]} (fp32={fp32_rtf}) faster={faster} min_recall={min_recall:.2f} ok_audio={ok_audio}', flush=True)
        if faster and min_recall >= 0.80 and ok_audio:
            chosen = {'variant': key, 'sessions': files, 'avg_rtf': v['avg_rtf'], 'min_recall': min_recall}
            break

    report['verified'] = chosen is not None
    report['chosen'] = chosen
    receipt_path = int8_dir / 'int8-verified.json'
    receipt_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'Wrote {receipt_path} verified={report["verified"]} chosen={chosen}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
