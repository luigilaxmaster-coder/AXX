"""Independent AXX 0.40.0 (`bae5e17c`) acceptance receipt generator.

Measures on the synced isolated worktree (never mutates AXX runtime state, never prints secrets):
- REFLEX latency (20 iterations, p50 / p95 ms)
- Real Spanish Piper TTS self-test (`dive_setup.run_voice_self_test(mode='tts')`)
- Real 1-click DIVE smoke test (`dive_setup.run_dive_smoke_test(run_cloud=True)` — 1 tiny glm-5.3-flash stream)
- Win32 capture Z-order provenance & read-only PhysicalTakeoverGuard Win32 probe
- Antigravity CLI (`agy`) status
- Honest static audit of `backend/live/service.py` for Defects 4 (`ground` pre-filter) and 6 (`_ollama_cloud_key` shadowing)
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.convergence.antigravity_adapter import AntigravityAdapter
from backend.live import dive_setup, protocol
from backend.live.takeover_guard import read_win32_host_input


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 4)


def _check_service_py_defects() -> dict[str, object]:
    src = (ROOT / 'backend' / 'live' / 'service.py').read_text(encoding='utf-8', errors='replace')
    # Defect 4: ground() checks window_id mismatch only after match_ax_element returns one winner
    d4_open = 'proto.match_ax_element(' in src and "result['ax_rejected'] = 'window_mismatch'" in src
    # Defect 6: _ollama_cloud_key() iterates entries and returns first READY key without connection preference
    d6_open = 'def _ollama_cloud_key(self, providers' in src and 'for entry in entries:' in src and 'return key' in src
    return {
        'defect_4_ground_prefilter_open': d4_open,
        'defect_6_ollama_cloud_key_shadowing_open': d6_open,
        'note': 'Static inspection only; backend/live/service.py is owned by Claude and left untouched.',
    }


def main() -> int:
    out_dir = ROOT / 'build' / 'dive-support'
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. REFLEX latency (20 iterations)
    reflex_samples: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        rf = protocol.resolve_reflex('abre la otra pestaña')
        reflex_samples.append((time.perf_counter() - t0) * 1000.0)
        assert rf and rf.get('keys') == ['Control', 'Tab']

    # 2. Real Spanish Piper TTS self-test (zero downloads)
    voice_res = dive_setup.run_voice_self_test(mode='tts', tts_engine='auto')
    tts = voice_res.get('tts') or {}
    tts_summary = {k: v for k, v in tts.items() if k != 'audio_base64'}

    # 3. 1-click live DIVE smoke test (includes 1 tiny glm-5.3-flash TTFT probe via axx1.1)
    smoke = dive_setup.run_dive_smoke_test(run_cloud=True)

    # 4. Read-only Win32 PhysicalTakeoverGuard probe
    takeover_probe = {'ok': False}
    if os.name == 'nt':
        try:
            cx, cy, tick = read_win32_host_input()
            takeover_probe = {'ok': True, 'cursor_read': True, 'tick_non_negative': tick >= 0, 'x': cx, 'y': cy}
        except Exception as exc:
            takeover_probe = {'ok': False, 'error': type(exc).__name__}

    # 5. Antigravity CLI status
    agy = AntigravityAdapter().detect(probe_version=True)

    receipt = {
        'generated_at': time.time(),
        'synced_head': 'bae5e17c',
        'evidence_tier': 'REAL_HOST_PLUS_PROVIDER',
        'reflex_bench': {
            'iterations': len(reflex_samples),
            'p50_ms': _percentile(reflex_samples, 50),
            'p95_ms': _percentile(reflex_samples, 95),
            'mean_ms': round(statistics.mean(reflex_samples), 4),
        },
        'voice_self_test_tts': tts_summary,
        'smoke_test': smoke,
        'takeover_guard_win32_probe': takeover_probe,
        'antigravity': {
            'installed': agy.get('installed'),
            'version': agy.get('version'),
            'status': agy.get('status'),
        },
        'service_py_defects': _check_service_py_defects(),
    }
    path = out_dir / 'acceptance-0400-receipt.json'
    path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0 if smoke.get('ok') else 1


if __name__ == '__main__':
    raise SystemExit(main())
