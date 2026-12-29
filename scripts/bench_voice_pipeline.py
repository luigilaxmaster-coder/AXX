#!/usr/bin/env python3
"""Local offline voice pipeline benchmark for Axx Dive Support.

Strictly local and read-only regarding live Axx state:
- NO downloads of models or packages.
- NO paid external calls (Gemini Live, ElevenLabs, etc.).
- NEVER touches %LOCALAPPDATA%\\Axx\\speech caches (temp dir used for outputs).
- Reports honest evidence_tier per sub-test:
    LOCAL_REAL_EFFECT | UNIT_SYNTHETIC | NOT_INSTALLED
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import unicodedata
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.live.protocol import AdaptiveVad, FRAME_MS, SAMPLE_RATE, rms_pcm16  # noqa: E402
from backend.speech.offline_asr import VOICE_CONTEXT, _normalize_spanish_transcript  # noqa: E402
from backend.speech.piper_tts import PiperSpeechService  # noqa: E402
from backend.speech.windows_tts import WindowsSpeechService  # noqa: E402

OUT_PATH = REPO_ROOT / "build" / "dive-support" / "voice-pipeline-benchmark.json"
LIVE_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Axx"
MODELS_DIR = LIVE_DATA_DIR / "models"
SPEECH_DIR = LIVE_DATA_DIR / "speech"
MOSS_ROOT = Path(os.environ.get("AXX_MOSS_TTS_ROOT", Path.home() / "Downloads" / "tts nano" / "MOSS-TTS-Nano"))

DOMINICAN_PHRASES = [
    "Oye Axx, ábreme Spotify",
    "Espérate un chin, mejor abre la otra pestaña",
    "Dale para atrás",
    "¿Qué ves en mi pantalla ahora mismo?",
]

SPEECH_MODULES = [
    "offline_asr.py",
    "moss_tts.py",
    "piper_tts.py",
    "windows_tts.py",
    "universal_voice.py",
    "dictation_models.py",
    "prosody.py",
    "speech_text.py",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_for_wer(text: str, *, strip_accents: bool = False) -> str:
    t = (text or "").lower()
    if strip_accents:
        t = "".join(ch for ch in unicodedata.normalize("NFKD", t) if not unicodedata.combining(ch))
    t = re.sub(r"[^a-z0-9áéíóúüñ\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _levenshtein(a: list[str] | str, b: list[str] | str) -> int:
    n, m = len(a), len(b)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        ai = a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return prev[m]


def _wer_cer(ref: str, hyp: str, *, strip_accents: bool = True) -> dict[str, float]:
    r = _normalize_for_wer(ref, strip_accents=strip_accents)
    h = _normalize_for_wer(hyp, strip_accents=strip_accents)
    rw, hw = r.split(), h.split()
    wer = _levenshtein(rw, hw) / max(1, len(rw))
    cer = _levenshtein(r, h) / max(1, len(r))
    return {"wer": round(wer, 4), "cer": round(cer, 4)}


def _inspect_speech_modules() -> list[dict[str, Any]]:
    base = REPO_ROOT / "backend" / "speech"
    rows = []
    for name in SPEECH_MODULES:
        p = base / name
        if not p.is_file():
            rows.append({"module": name, "exists": False})
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        classes = re.findall(r"^class\s+([A-Za-z0-9_]+)", text, re.MULTILINE)
        rows.append({
            "module": name,
            "exists": True,
            "bytes": p.stat().st_size,
            "lines": text.count("\n") + 1,
            "classes": classes,
        })
    return rows


def _check_package(mod_name: str) -> dict[str, Any]:
    spec = importlib.util.find_spec(mod_name)
    if spec is None:
        return {"installed": False, "version": None}
    try:
        mod = __import__(mod_name)
        return {"installed": True, "version": getattr(mod, "__version__", "installed")}
    except Exception as exc:
        return {"installed": False, "version": None, "import_error": type(exc).__name__}


def _check_availability() -> dict[str, Any]:
    fw_models = []
    if MODELS_DIR.is_dir():
        for d in sorted(MODELS_DIR.glob("faster-whisper-*")):
            if d.is_dir() and (d / "model.bin").is_file():
                size_mb = round(sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) / (1024 * 1024), 2)
                fw_models.append({"name": d.name, "path": str(d), "size_mb": size_mb})

    piper_root = SPEECH_DIR / "piper"
    piper_py = piper_root / ".venv" / "Scripts" / "python.exe"
    piper_models = []
    if (piper_root / "models").is_dir():
        for f in sorted((piper_root / "models").glob("*.onnx")):
            if ".bak" in f.name:
                continue
            piper_models.append({
                "name": f.stem,
                "size_mb": round(f.stat().st_size / (1024 * 1024), 2),
                "has_config": f.with_suffix(".onnx.json").is_file(),
            })

    moss_py = MOSS_ROOT / ".venv" / "Scripts" / "python.exe"
    moss_models = []
    if (MOSS_ROOT / "models").is_dir():
        for d in sorted((MOSS_ROOT / "models").iterdir()):
            if d.is_dir() and ".bak" not in d.name:
                sz = round(sum(f.stat().st_size for f in d.rglob("*") if f.is_file() and "_audit_wavs" not in str(f)) / (1024 * 1024), 2)
                moss_models.append({"name": d.name, "size_mb": sz})

    dictation_dir = MODELS_DIR / "dictation"
    dictation_files = []
    if dictation_dir.is_dir():
        dictation_files = [f.name for f in sorted(dictation_dir.iterdir()) if f.is_file()]

    return {
        "faster_whisper": {**_check_package("faster_whisper"), "cached_models": fw_models},
        "parakeet": {**_check_package("parakeet"), "dictation_files": dictation_files},
        "webrtcvad": _check_package("webrtcvad"),
        "silero_vad": _check_package("silero_vad"),
        "moss": {
            "installed": moss_py.is_file() and bool(moss_models),
            "venv_exists": moss_py.is_file(),
            "root_exists": MOSS_ROOT.is_dir(),
            "models": moss_models,
        },
        "piper": {
            "python_pkg_in_main_env": _check_package("piper")["installed"],
            "isolated_venv_exists": piper_py.is_file(),
            "installed": piper_py.is_file() and bool(piper_models),
            "models": piper_models,
        },
        "windows_tts": {
            "installed": os.name == "nt" and (Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe").is_file(),
            "mechanism": "System.Speech.Synthesis.SpeechSynthesizer (SAPI)",
        },
        "gemini_live": _check_package("google.genai"),
        "livekit": _check_package("livekit"),
        "pipecat": _check_package("pipecat"),
        "elevenlabs": _check_package("elevenlabs"),
    }


def _enumerate_audio_devices() -> dict[str, Any]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        default_in, default_out = sd.default.device
        inputs, outputs = [], []
        for idx, d in enumerate(devices):
            row = {
                "index": idx,
                "name": d.get("name"),
                "hostapi": d.get("hostapi"),
                "max_input_channels": d.get("max_input_channels"),
                "max_output_channels": d.get("max_output_channels"),
                "default_samplerate": d.get("default_samplerate"),
            }
            if d.get("max_input_channels", 0) > 0:
                inputs.append({**row, "is_default": idx == default_in})
            if d.get("max_output_channels", 0) > 0:
                outputs.append({**row, "is_default": idx == default_out})
        return {
            "evidence_tier": "LOCAL_REAL_EFFECT",
            "default_input_index": int(default_in) if default_in is not None else None,
            "default_output_index": int(default_out) if default_out is not None else None,
            "input_count": len(inputs),
            "output_count": len(outputs),
            "inputs": inputs,
            "outputs": outputs,
        }
    except Exception as exc:
        return {
            "evidence_tier": "LOCAL_REAL_EFFECT",
            "error": f"{type(exc).__name__}: {str(exc)[:180]}",
        }


def _wav_to_16k_float32(wav_bytes: bytes) -> tuple[np.ndarray, float, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        frames = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError(f"Unsupported sample width: {sw}")
    arr = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    duration = len(arr) / float(sr)
    if sr != 16000 and len(arr) > 1:
        target_len = max(1, int(round(len(arr) * 16000.0 / sr)))
        x_old = np.linspace(0.0, 1.0, len(arr), endpoint=False)
        x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
        arr = np.interp(x_new, x_old, arr).astype(np.float32)
    return arr, duration, sr


def _cpu_percent_delta(t_start: float, c_start: float, n_cpus: int) -> float:
    wall = max(1e-4, time.perf_counter() - t_start)
    cpu = max(0.0, time.process_time() - c_start)
    return round((cpu / wall) * 100.0, 1)


def _sys_cpu_percent_delta(proc_snap_start: list[Any], wall_start: float) -> float:
    # Measure CPU time of this process + note child processes run externally
    return round(psutil.cpu_percent(interval=None), 1)


def _bench_windows_tts(tmp_dir: Path) -> dict[str, Any]:
    svc = WindowsSpeechService(tmp_dir)
    # Only query Windows SAPI voices directly (avoid touching MOSS/Piper in this check)
    try:
        res = svc._run({"action": "voices"})
        sapi_voices = [v for v in res.get("voices", []) if v.get("enabled")]
    except Exception as exc:
        return {"engine": "windows_sapi", "evidence_tier": "LOCAL_REAL_EFFECT", "error": str(exc)}

    es_voices = [v for v in sapi_voices if str(v.get("language", "")).lower().startswith("es")]
    selected = es_voices[0]["name"] if es_voices else (sapi_voices[0]["name"] if sapi_voices else None)
    selected_lang = es_voices[0]["language"] if es_voices else (sapi_voices[0]["language"] if sapi_voices else None)

    utterances = []
    wavs: list[tuple[str, bytes, float]] = []
    for phrase in DOMINICAN_PHRASES:
        psutil.cpu_percent(interval=None)
        t0 = time.perf_counter()
        c0 = time.process_time()
        # Use direct SAPI call to avoid initializing piper/moss voice lists
        out_wav = tmp_dir / f"sapi_{len(wavs)}.wav"
        try:
            svc._run({
                "action": "synthesize",
                "text": phrase,
                "voice": selected,
                "rate": 0,
                "volume": 100,
                "output": str(out_wav),
            })
            total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            sys_cpu = _sys_cpu_percent_delta([], t0)
            proc_cpu = _cpu_percent_delta(t0, c0, 1)
            raw = out_wav.read_bytes()
            with wave.open(io.BytesIO(raw), "rb") as w:
                dur = round(w.getnframes() / float(w.getframerate()), 3)
            wavs.append((phrase, raw, dur))
            utterances.append({
                "phrase": phrase,
                "ok": True,
                "ttfa_ms": total_ms,
                "total_synthesis_ms": total_ms,
                "audio_duration_s": dur,
                "rtf": round((total_ms / 1000.0) / max(0.01, dur), 3),
                "system_cpu_pct": sys_cpu,
                "parent_proc_cpu_pct": proc_cpu,
                "wav_bytes": len(raw),
                "streaming": False,
            })
        except Exception as exc:
            utterances.append({
                "phrase": phrase,
                "ok": False,
                "error": f"{type(exc).__name__}: {str(exc)[:140]}",
            })

    svc.close()
    return {
        "engine": "windows_sapi",
        "evidence_tier": "LOCAL_REAL_EFFECT",
        "installed_sapi_voices": sapi_voices,
        "selected_voice": selected,
        "selected_language": selected_lang,
        "spanish_voice_available": bool(es_voices),
        "note": "Non-streaming PowerShell SAPI subprocess; TTFA equals total synthesis time (includes PS cold start per call).",
        "utterances": utterances,
        "_wavs": wavs,
    }


def _bench_piper_tts(tmp_dir: Path) -> dict[str, Any]:
    piper_root = SPEECH_DIR / "piper"
    piper_py = piper_root / ".venv" / "Scripts" / "python.exe"
    piper_models = piper_root / "models"
    if not piper_py.is_file() or not piper_models.is_dir():
        return {"engine": "piper-onnx", "evidence_tier": "NOT_INSTALLED", "available": False}

    # Point PiperSpeechService at temp data_dir while reusing read-only venv & models
    svc = PiperSpeechService(tmp_dir)
    svc.root = piper_root
    svc.python = piper_py
    svc.models = piper_models

    # Pick public Spanish model (avoid personal/private cloned voices)
    available = svc._models()
    preferred = [u for u in ("piper:es_MX-ald-medium", "piper:es_ES-carlfm-x_low") if u in available]
    if not preferred:
        return {"engine": "piper-onnx", "evidence_tier": "NOT_INSTALLED", "available": False, "reason": "No public Spanish Piper ONNX model found"}

    voice_uri = preferred[0]
    utterances = []
    wavs: list[tuple[str, bytes, float]] = []
    try:
        for idx, phrase in enumerate(DOMINICAN_PHRASES):
            psutil.cpu_percent(interval=None)
            t0 = time.perf_counter()
            c0 = time.process_time()
            try:
                res = svc.synthesize({"text": phrase, "voice": voice_uri, "rate": 0, "volume": 100})
                total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                sys_cpu = _sys_cpu_percent_delta([], t0)
                proc_cpu = _cpu_percent_delta(t0, c0, 1)
                raw = base64.b64decode(res["audio_base64"])
                dur = float(res["duration_seconds"])
                wavs.append((phrase, raw, dur))
                utterances.append({
                    "phrase": phrase,
                    "call_index": idx,
                    "cold_start": idx == 0,
                    "ok": True,
                    "ttfa_ms": total_ms,
                    "total_synthesis_ms": total_ms,
                    "audio_duration_s": dur,
                    "rtf": round((total_ms / 1000.0) / max(0.01, dur), 3),
                    "system_cpu_pct": sys_cpu,
                    "parent_proc_cpu_pct": proc_cpu,
                    "wav_bytes": len(raw),
                    "streaming": False,
                })
            except Exception as exc:
                utterances.append({
                    "phrase": phrase,
                    "call_index": idx,
                    "ok": False,
                    "error": f"{type(exc).__name__}: {str(exc)[:180]}",
                })
    finally:
        svc.close()

    return {
        "engine": "piper-onnx",
        "evidence_tier": "LOCAL_REAL_EFFECT",
        "selected_voice": voice_uri,
        "selected_language": available[voice_uri][2],
        "available_public_voices": preferred,
        "note": "Persistent Piper ONNX worker; call 0 includes worker+model cold load, calls 1+ are warm. Output kept in temp dir.",
        "utterances": utterances,
        "_wavs": wavs,
    }


def _bench_faster_whisper(wav_sources: list[tuple[str, str, bytes, float]]) -> dict[str, Any]:
    fw_path = MODELS_DIR / "faster-whisper-base"
    if not (fw_path / "model.bin").is_file():
        return {"engine": "faster-whisper", "evidence_tier": "NOT_INSTALLED", "reason": "No cached faster-whisper model on disk"}

    try:
        from faster_whisper import WhisperModel
    except Exception as exc:
        return {"engine": "faster-whisper", "evidence_tier": "NOT_INSTALLED", "error": type(exc).__name__}

    psutil.cpu_percent(interval=None)
    t_load = time.perf_counter()
    c_load = time.process_time()
    model = WhisperModel(str(fw_path), device="cpu", compute_type="int8", local_files_only=True)
    load_ms = round((time.perf_counter() - t_load) * 1000.0, 1)
    load_cpu = _cpu_percent_delta(t_load, c_load, 1)

    results = []
    for source_engine, ref_text, wav_bytes, orig_dur in wav_sources:
        audio, dur, sr = _wav_to_16k_float32(wav_bytes)
        psutil.cpu_percent(interval=None)
        t0 = time.perf_counter()
        c0 = time.process_time()
        segs, info = model.transcribe(
            audio,
            language="es",
            task="transcribe",
            beam_size=2,
            best_of=2,
            patience=1.0,
            temperature=(0.0, 0.2),
            condition_on_previous_text=False,
            vad_filter=False,
            max_new_tokens=128,
            initial_prompt=VOICE_CONTEXT,
        )
        raw_text = " ".join(s.text.strip() for s in segs).strip()
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        proc_cpu = _cpu_percent_delta(t0, c0, 1)
        sys_cpu = _sys_cpu_percent_delta([], t0)
        norm_text = _normalize_spanish_transcript(raw_text)

        raw_err = _wer_cer(ref_text, raw_text, strip_accents=True)
        norm_err = _wer_cer(ref_text, norm_text, strip_accents=True)
        strict_err = _wer_cer(ref_text, norm_text, strip_accents=False)

        results.append({
            "source_tts": source_engine,
            "reference": ref_text,
            "raw_transcript": raw_text,
            "normalized_transcript": norm_text,
            "audio_duration_s": round(dur, 3),
            "source_sample_rate": sr,
            "latency_ms": lat_ms,
            "rtf": round((lat_ms / 1000.0) / max(0.01, dur), 3),
            "proc_cpu_pct": proc_cpu,
            "system_cpu_pct": sys_cpu,
            "language_prob": round(float(info.language_probability), 4),
            "raw_wer": raw_err["wer"],
            "raw_cer": raw_err["cer"],
            "normalized_wer": norm_err["wer"],
            "normalized_cer": norm_err["cer"],
            "strict_accent_wer": strict_err["wer"],
        })

    by_source: dict[str, dict[str, Any]] = {}
    for src in sorted({r["source_tts"] for r in results}):
        sub = [r for r in results if r["source_tts"] == src]
        by_source[src] = {
            "count": len(sub),
            "avg_latency_ms": round(sum(r["latency_ms"] for r in sub) / len(sub), 1),
            "avg_rtf": round(sum(r["rtf"] for r in sub) / len(sub), 3),
            "avg_normalized_wer": round(sum(r["normalized_wer"] for r in sub) / len(sub), 4),
            "avg_normalized_cer": round(sum(r["normalized_cer"] for r in sub) / len(sub), 4),
        }

    return {
        "engine": "faster-whisper",
        "model": "faster-whisper-base (int8, CPU, local_files_only=True)",
        "evidence_tier": "LOCAL_REAL_EFFECT",
        "load_time_ms": load_ms,
        "load_cpu_pct": load_cpu,
        "summary_by_tts_source": by_source,
        "transcriptions": results,
    }


def _bench_vad_synthetic() -> dict[str, Any]:
    """Synthetic PCM tests for AdaptiveVad (+ webrtcvad frame latency comparison)."""
    rng = np.random.default_rng(42)

    def make_frame(amp: float, noise_amp: float = 0.001, freq: float = 220.0, offset: int = 0) -> bytes:
        n = SAMPLE_RATE * FRAME_MS // 1000
        t = (np.arange(n) + offset) / float(SAMPLE_RATE)
        sig = amp * np.sin(2 * math.pi * freq * t) + noise_amp * rng.standard_normal(n)
        pcm = np.clip(sig * 32767.0, -32768.0, 32767.0).astype("<i2").tobytes()
        return pcm

    # Scenario 1: Speech pause & endpoint detection (complete phrase)
    vad = AdaptiveVad(clock=lambda: 0.0)
    t_s = 0.0
    events_1 = []
    # 400 ms calibration silence
    for i in range(20):
        t_s += 0.02
        events_1.extend(vad.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i))
    # 400 ms speech
    for i in range(20, 40):
        t_s += 0.02
        events_1.extend(vad.feed(rms_pcm16(make_frame(0.12, 0.002, offset=i * 320)), t=t_s, seq=i))
    # 500 ms trailing silence
    for i in range(40, 65):
        t_s += 0.02
        events_1.extend(vad.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i))

    # Scenario 2: Incomplete Spanish phrase extension ("abre la...")
    vad_ext = AdaptiveVad(clock=lambda: 0.0)
    vad_ext.set_partial_text("espérate un chin, y")
    t_s = 0.0
    events_2 = []
    for i in range(20):
        t_s += 0.02
        events_2.extend(vad_ext.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i))
    for i in range(20, 40):
        t_s += 0.02
        events_2.extend(vad_ext.feed(rms_pcm16(make_frame(0.12, 0.002, offset=i * 320)), t=t_s, seq=i))
    for i in range(40, 80):
        t_s += 0.02
        events_2.extend(vad_ext.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i))

    # Scenario 3: Stationary fan noise escape after speech peak
    vad_fan = AdaptiveVad(clock=lambda: 0.0)
    t_s = 0.0
    events_3 = []
    for i in range(20):
        t_s += 0.02
        events_3.extend(vad_fan.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i))
    # Loud speech onset (peak ~ -15 dBFS)
    for i in range(20, 30):
        t_s += 0.02
        events_3.extend(vad_fan.feed(rms_pcm16(make_frame(0.25, 0.002, offset=i * 320)), t=t_s, seq=i))
    # Steady fan noise ~ 18 dB below peak (~0.03 RMS, still above initial threshold 0.008)
    for i in range(30, 85):
        t_s += 0.02
        events_3.extend(vad_fan.feed(rms_pcm16(make_frame(0.0, 0.03, offset=i * 320)), t=t_s, seq=i))

    # Scenario 4: Barge-in during active TTS
    vad_bi = AdaptiveVad(clock=lambda: 0.0)
    t_s = 0.0
    events_4_weak = []
    events_4_strong = []
    for i in range(20):
        t_s += 0.02
        vad_bi.feed(rms_pcm16(make_frame(0.0, 0.002)), t=t_s, seq=i)
    # Weak echo residual (RMS ~0.010, below TTS gate 0.012+)
    for i in range(20, 30):
        t_s += 0.02
        events_4_weak.extend(vad_bi.feed(rms_pcm16(make_frame(0.010, 0.001)), t=t_s, seq=i, tts_active=True))
    # Strong user barge-in (RMS ~0.10, sustained >= 80 ms)
    for i in range(30, 40):
        t_s += 0.02
        events_4_strong.extend(vad_bi.feed(rms_pcm16(make_frame(0.14, 0.002)), t=t_s, seq=i, tts_active=True))

    # Compare per-frame processing cost vs webrtcvad (if installed)
    frame_speech = make_frame(0.12, 0.002)
    t0 = time.perf_counter()
    for _ in range(200):
        vad.feed(rms_pcm16(frame_speech), t=t_s + 0.02)
        t_s += 0.02
    adaptive_us = round(((time.perf_counter() - t0) * 1e6) / 200.0, 2)

    webrtcvad_info: dict[str, Any] = {"installed": False}
    try:
        import webrtcvad
        wvad = webrtcvad.Vad(2)
        t1 = time.perf_counter()
        hits = 0
        for _ in range(200):
            if wvad.is_speech(frame_speech, SAMPLE_RATE):
                hits += 1
        w_us = round(((time.perf_counter() - t1) * 1e6) / 200.0, 2)
        webrtcvad_info = {
            "installed": True,
            "aggressiveness": 2,
            "avg_frame_us": w_us,
            "synthetic_speech_hits_of_200": hits,
        }
    except Exception as exc:
        webrtcvad_info = {"installed": False, "error": type(exc).__name__}

    s1_pause = next((e for e in events_1 if e["event"] == "speech_paused"), None)
    s1_end = next((e for e in events_1 if e["event"] == "speech_ended"), None)
    s2_ext = next((e for e in events_2 if e.get("extended")), None)
    s2_end = next((e for e in events_2 if e["event"] == "speech_ended"), None)
    s3_esc = next((e for e in events_3 if e.get("reason") == "noise_escape"), None)
    s4_bi = next((e for e in events_4_strong if e["event"] == "speech_started"), None)

    return {
        "evidence_tier": "UNIT_SYNTHETIC",
        "adaptive_vad_avg_frame_us": adaptive_us,
        "webrtcvad_comparison": webrtcvad_info,
        "speech_pause_detection": {
            "passed": bool(s1_pause and s1_end),
            "speculative_pause_gap_ms": s1_pause.get("gap_ms") if s1_pause else None,
            "endpoint_gap_ms": s1_end.get("gap_ms") if s1_end else None,
            "endpoint_reason": s1_end.get("reason") if s1_end else None,
        },
        "incomplete_phrase_extension": {
            "passed": bool(s2_ext and s2_end and s2_end.get("reason") == "extended_endpoint"),
            "extended_at_gap_ms": s2_ext.get("gap_ms") if s2_ext else None,
            "final_endpoint_gap_ms": s2_end.get("gap_ms") if s2_end else None,
        },
        "stationary_fan_noise_escape": {
            "passed": bool(s3_esc),
            "escape_reason": s3_esc.get("reason") if s3_esc else None,
            "escape_duration_ms": s3_esc.get("duration_ms") if s3_esc else None,
            "steady_db": s3_esc.get("steady_db") if s3_esc else None,
        },
        "barge_in_detection": {
            "weak_echo_ignored": not any(e["event"] == "speech_started" for e in events_4_weak),
            "strong_barge_in_triggered": bool(s4_bi),
            "barge_in_vad_latency_ms": s4_bi.get("vad_latency_ms") if s4_bi else None,
            "passed": (not any(e["event"] == "speech_started" for e in events_4_weak)) and bool(s4_bi),
        },
        "echo_self_trigger_note": (
            "AdaptiveVad raises threshold to max(threshold*1.8, 0.012) and requires 80 ms confirmation "
            "during TTS playback, reducing weak echo false triggers. However, energy-only VAD CANNOT "
            "reliably distinguish loud loudspeaker echo from user speech without acoustic echo cancellation "
            "(AEC reference subtraction / WebRTC AEC3) or headset isolation."
        ),
    }


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    print("[1/5] Inspecting backend/speech modules...")
    modules = _inspect_speech_modules()

    print("[2/5] Checking host availability...")
    availability = _check_availability()

    print("[3/5] Enumerating audio devices via sounddevice...")
    audio_devices = _enumerate_audio_devices()

    tts_results: list[dict[str, Any]] = []
    asr_inputs: list[tuple[str, str, bytes, float]] = []

    with tempfile.TemporaryDirectory(prefix="axx-voice-bench-") as tmp:
        tmp_path = Path(tmp)

        print("[4/5] Running local offline TTS benchmarks (windows_sapi + piper-onnx)...")
        win_res = _bench_windows_tts(tmp_path)
        for phrase, raw, dur in win_res.pop("_wavs", []):
            asr_inputs.append(("windows_sapi", phrase, raw, dur))
        tts_results.append(win_res)
        print(f"  windows_sapi: voice={win_res.get('selected_voice')} lang={win_res.get('selected_language')} ok={sum(1 for u in win_res.get('utterances',[]) if u.get('ok'))}/{len(DOMINICAN_PHRASES)}")

        piper_res = _bench_piper_tts(tmp_path)
        for phrase, raw, dur in piper_res.pop("_wavs", []):
            asr_inputs.append(("piper-onnx", phrase, raw, dur))
        tts_results.append(piper_res)
        print(f"  piper-onnx: voice={piper_res.get('selected_voice')} lang={piper_res.get('selected_language')} ok={sum(1 for u in piper_res.get('utterances',[]) if u.get('ok'))}/{len(DOMINICAN_PHRASES)}")

        # MOSS status (not synthesized in benchmark to avoid heavy CPU load & reading personal voice samples)
        moss_entry = {
            "engine": "moss-onnx",
            "evidence_tier": "NOT_RUN_INVENTORY_ONLY",
            "available": availability["moss"]["installed"],
            "models": availability["moss"]["models"],
            "note": "MOSS-TTS-Nano venv and ONNX/INT8 models are present on disk. Skipped live synthesis in this benchmark to avoid heavy CPU load and avoid touching live speech caches/personal reference audio.",
        }
        tts_results.append(moss_entry)

        print("[5/5] Running faster-whisper offline ASR + AdaptiveVad synthetic tests...")
        asr_result = _bench_faster_whisper(asr_inputs)
        print(f"  faster-whisper: load={asr_result.get('load_time_ms')}ms summary={asr_result.get('summary_by_tts_source')}")

    vad_result = _bench_vad_synthetic()
    print(f"  AdaptiveVad: pause={vad_result['speech_pause_detection']['passed']} ext={vad_result['incomplete_phrase_extension']['passed']} fan={vad_result['stationary_fan_noise_escape']['passed']} barge_in={vad_result['barge_in_detection']['passed']}")

    report = {
        "timestamp": _now_iso(),
        "phrases_tested": DOMINICAN_PHRASES,
        "speech_modules": modules,
        "availability": availability,
        "audio_devices": audio_devices,
        "tts_benchmarks": tts_results,
        "asr_benchmark": asr_result,
        "vad_benchmark": vad_result,
        "downloads_performed": 0,
        "external_paid_calls": 0,
        "evidence_tiers_summary": {
            "audio_devices": audio_devices.get("evidence_tier"),
            "windows_sapi": tts_results[0].get("evidence_tier"),
            "piper_onnx": tts_results[1].get("evidence_tier"),
            "moss_onnx": tts_results[2].get("evidence_tier"),
            "faster_whisper": asr_result.get("evidence_tier"),
            "adaptive_vad": vad_result.get("evidence_tier"),
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[DONE] Wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
