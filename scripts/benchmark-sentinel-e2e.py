"""End-to-end Sentinel pipeline stage benchmark.

Explicitly separates each stage so IPC round-trip latency is NEVER conflated
with full UIA + semantic scene + REFLEX desktop comprehension latency.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.actions.uia_resident_pool import ResidentUIAPool
from backend.agents.scene import build as build_scene


def _percentiles(values: list[float]) -> dict[str, float]:
    s = sorted(values)
    return {
        'samples': len(s),
        'p50_ms': round(statistics.median(s), 3),
        'p95_ms': round(s[int(0.95 * (len(s) - 1))], 3),
        'p99_ms': round(s[-1], 3),
    }


def main() -> int:
    pool = ResidentUIAPool(max_workers=2)
    try:
        # Stage 1: Cold resident worker startup (PowerShell + Add-Type C# + UIA assemblies)
        t0 = time.perf_counter()
        first = pool.execute({'operation': 'ping'})
        cold_startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        # Stage 2: Warm IPC round-trip only (30 samples, NO UIA traversal)
        ipc_samples = []
        for _ in range(30):
            ts = time.perf_counter()
            res = pool.execute({'operation': 'ping'})
            assert res['success']
            ipc_samples.append((time.perf_counter() - ts) * 1000.0)

        # Stage 3: Semantic scene normalization & construction (30 samples, 60 synthetic UIA controls)
        fixture_obs = {
            'observation_id': 'bench-obs-1',
            'window_id': 12345,
            'pid': 6789,
            'window_title': 'AXX OMNIS Benchmark Window',
            'process_started': '133700000000000000',
            'window_bounds': {'x': 0, 'y': 0, 'width': 1280, 'height': 720},
            'controls': [
                {
                    'control_id': f'{i:064x}',
                    'name': f'Control {i}',
                    'control_type': 'Button' if i % 3 == 0 else 'Text',
                    'enabled': True,
                    'offscreen': False,
                    'bounds': {'x': 10 + (i % 10) * 80, 'y': 40 + (i // 10) * 36, 'width': 72, 'height': 28},
                }
                for i in range(60)
            ],
            'text_fragments': [f'Visible text line {i}' for i in range(30)],
            'observation': {'observation_id': 'bench-obs-1', 'window_bounds': {'x': 0, 'y': 0, 'width': 1280, 'height': 720}},
        }
        grant = {'grant_id': 'bench-grant', 'window_id': 12345, 'pid': 6789, 'birth': '133700000000000000', 'process_started': '133700000000000000', 'mode': 'ask'}
        scene_samples = []
        for _ in range(30):
            ts = time.perf_counter()
            scene = build_scene(fixture_obs, grant, None, int(time.time() * 1000))
            assert scene is not None
            scene_samples.append((time.perf_counter() - ts) * 1000.0)

        report = {
            'classification': 'SEPARATED_STAGE_BENCHMARK_NOT_FULL_DESKTOP_CAPTURE',
            'cold_resident_worker_startup_ms': cold_startup_ms,
            'warm_ipc_ping_only': _percentiles(ipc_samples),
            'semantic_scene_build_60_controls': _percentiles(scene_samples),
            'historical_native_uia_and_capture_reference_ms': {
                'source': 'docs/omnis/RECOVERY-ACCEPTANCE-20261201.md',
                'uia_tree_ms': 370.606,
                'native_capture_ms': 342.977,
                'previous_cold_total_ms': 3872.432,
                'projected_warm_e2e_with_resident_pool_ms': round(370.606 + 342.977 + statistics.median(ipc_samples) + statistics.median(scene_samples), 2),
            },
            'timestamp': time.time(),
        }
        out = ROOT / 'build/omnis/increment-06/sentinel-e2e-stage-benchmark.json'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
        return 0
    finally:
        pool.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
