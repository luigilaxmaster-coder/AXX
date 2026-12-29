#!/usr/bin/env python3
"""Real local Dominican Spanish ASR benchmark (0 downloads, $0 spend).

Synthesizes a 12-phrase Dominican Spanish DIVE command corpus using local
Piper (`piper:es_MX-ald-medium`) as a synthetic proxy, then compares
`faster-whisper-base` (int8 CPU) across 4 configurations:
  A. Raw baseline (no prompt, no normalization)
  B. Previous AXX (old prompt + old SPANISH_CORRECTIONS, beam_size=1)
  C. Enhanced Dominican (DOMINICAN_VOICE_CONTEXT + lexicon, beam_size=1)
  D. Enhanced Dominican (DOMINICAN_VOICE_CONTEXT + lexicon, beam_size=2)

Honest evidence label: LOCAL_REAL_EFFECT (synthetic es-MX audio proxy;
real Dominican speaker validation belongs to physical acceptance).
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sys
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.speech.dominican_asr_lexicon import (  # noqa: E402
    DOMINICAN_VOICE_CONTEXT,
    evaluate_asr_alternatives,
    normalize_dominican_transcript,
)
from backend.speech.piper_tts import PiperSpeechService  # noqa: E402

DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or "") / "Axx"
MODEL_DIR = DATA_DIR / "models" / "faster-whisper-base"
OUT_PATH = REPO_ROOT / "build" / "dive-support" / "dominican-asr-eval.json"

OLD_VOICE_CONTEXT = (
    "Axx, Axxmorcito, Piper, MOSS, Spotify, Google Chrome, Excel, Calculadora, YouTube, "
    "ChatGPT, Obsidian, WhatsApp, Telegram, Discord, Visual Studio Code, Blender. "
    "Órdenes en español dominicano: abre Chrome, abre Excel, abre la calculadora, cierra Chrome, "
    "baja un chin, sube un chin, cambia de ventana, interrumpe."
)

OLD_CORRECTIONS = (
    (re.compile(r"\baxx?\s*morcito\b", re.I), "Axxmorcito"),
    (re.compile(r"\b(?:a\s*x\s*x|a\s*ex\s*ex)\b", re.I), "Axx"),
    (re.compile(r"\b(?:abreme|ábreme)\b", re.I), "abre"),
    (re.compile(r"\b(?:espotifai|espotify|spotifai|spotifay|potifi|potifí|potify|potifay)\b", re.I), "Spotify"),
    (re.compile(r"\b(?:croncil|cronchil|chorome)\b", re.I), "Chrome"),
    (re.compile(r"\b(?:baca|baja|bata|basta|bara|baya|pasta)\s+(?:on|un)\s+(?:tin|fin|chin)\b", re.I), "Baja un chin"),
)

CORPUS: list[tuple[str, str, list[str]]] = [
    ("D01", "Oye Axx, ábreme Spotify.", ["axx", "spotify"]),
    ("D02", "Klk Axx, ¿cómo estás hoy?", ["axx"]),
    ("D03", "Baja un chin el volumen, por favor.", ["baja", "chin", "volumen"]),
    ("D04", "Sube un chin que casi no oigo.", ["sube", "chin"]),
    ("D05", "Espérate, para un segundo.", ["para", "segundo"]),
    ("D06", "Abre Chrome y busca el clima.", ["chrome"]),
    ("D07", "Cambia de pestaña en Chrome.", ["chrome"]),
    ("D08", "Abre Antigravity para revisar el código.", ["antigravity"]),
    ("D09", "Revisa mis notas en Obsidian.", ["obsidian"]),
    ("D10", "Abre Blender y carga la escena.", ["blender"]),
    ("D11", "Tá bien, abre GitHub.", ["github"]),
    ("D12", "Okay, vamos a ponernos serios.", ["serios"]),
]


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-záéíóúüñ0-9]+", text.lower())


def _lev(a: list[str] | str, b: list[str] | str) -> int:
    m, n = len(a), len(b)
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, n + 1):
            cur = dp[j]
            cost = 0 if a[i - 1] == b[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[n]


def _wer(ref: str, hyp: str) -> float:
    r, h = _tokens(ref), _tokens(hyp)
    return _lev(r, h) / max(1, len(r))


def _cer(ref: str, hyp: str) -> float:
    r = " ".join(_tokens(ref))
    h = " ".join(_tokens(hyp))
    return _lev(r, h) / max(1, len(r))


def _old_norm(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    for pat, repl in OLD_CORRECTIONS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def _decode_wav_16k(wav_bytes: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if sr == 16000:
        return pcm
    # Simple linear resample to 16 kHz (matches Whisper input rate cleanly without extra deps).
    n_out = int(round(len(pcm) * 16000.0 / sr))
    x_old = np.linspace(0.0, 1.0, num=len(pcm), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, pcm).astype(np.float32)


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # 1. Synthesize corpus using local Piper (es_MX-ald-medium) and close worker right away.
    audio_items: list[dict[str, Any]] = []
    piper = PiperSpeechService(DATA_DIR, idle_timeout_seconds=180.0)
    try:
        for cid, text, keywords in CORPUS:
            res = piper.synthesize({"voice": "piper:es_MX-ald-medium", "text": text})
            wav = base64.b64decode(res["audio_base64"], validate=True)
            audio_items.append({"id": cid, "ref": text, "keywords": keywords, "audio": _decode_wav_16k(wav)})
    finally:
        piper.close()

    # 2. Load faster-whisper-base once locally.
    from faster_whisper import WhisperModel
    t_load = time.perf_counter()
    model = WhisperModel(
        str(MODEL_DIR),
        device="cpu",
        compute_type="int8",
        cpu_threads=min(4, max(2, (os.cpu_count() or 4) // 2)),
        num_workers=1,
        local_files_only=True,
    )
    load_ms = round((time.perf_counter() - t_load) * 1000.0, 1)

    configs = [
        ("A_raw_baseline", None, 1, lambda t: t.strip()),
        ("B_previous_axx", OLD_VOICE_CONTEXT, 1, _old_norm),
        ("C_dominican_lexicon_b1", DOMINICAN_VOICE_CONTEXT, 1, normalize_dominican_transcript),
        ("D_dominican_lexicon_b2", DOMINICAN_VOICE_CONTEXT, 2, normalize_dominican_transcript),
    ]

    summary: dict[str, Any] = {}
    for label, prompt, beam, norm_fn in configs:
        wers, cers, lats = [], [], []
        kw_hit = kw_tot = 0
        samples = []
        for item in audio_items:
            t0 = time.perf_counter()
            segs, _ = model.transcribe(
                item["audio"],
                language="es",
                task="transcribe",
                beam_size=beam,
                best_of=1,
                temperature=(0.0,),
                condition_on_previous_text=False,
                vad_filter=False,
                initial_prompt=prompt,
            )
            raw_hyp = " ".join(s.text.strip() for s in segs).strip()
            hyp = norm_fn(raw_hyp)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            w = _wer(item["ref"], hyp)
            c = _cer(item["ref"], hyp)
            wers.append(w)
            cers.append(c)
            lats.append(lat_ms)
            hyp_toks = set(_tokens(hyp))
            for kw in item["keywords"]:
                kw_tot += 1
                if kw.lower() in hyp_toks:
                    kw_hit += 1
            samples.append({
                "id": item["id"],
                "ref": item["ref"],
                "raw": raw_hyp,
                "hyp": hyp,
                "wer": round(w, 4),
                "cer": round(c, 4),
                "latency_ms": lat_ms,
            })
        s_lats = sorted(lats)
        summary[label] = {
            "mean_wer": round(sum(wers) / len(wers), 4),
            "mean_cer": round(sum(cers) / len(cers), 4),
            "keyword_accuracy": round(kw_hit / max(1, kw_tot), 4),
            "keywords_matched": f"{kw_hit}/{kw_tot}",
            "mean_latency_ms": round(sum(lats) / len(lats), 1),
            "p50_latency_ms": s_lats[len(s_lats) // 2],
            "samples": samples,
        }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_tier": "LOCAL_REAL_EFFECT",
        "proxy_audio_note": "Synthesized with local piper:es_MX-ald-medium; real Dominican speaker accuracy requires physical mic test.",
        "downloads": 0,
        "spend_usd": 0.0,
        "model_load_ms": load_ms,
        "corpus_size": len(CORPUS),
        "configs": summary,
        "alternatives": evaluate_asr_alternatives(DATA_DIR),
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in summary.items():
        print(f"{k}: WER={v['mean_wer']} CER={v['mean_cer']} KW={v['keywords_matched']} ({v['keyword_accuracy']*100:.1f}%) p50={v['p50_latency_ms']}ms")
    print(f"Saved: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
