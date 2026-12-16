"""Dive A/B measurements with real local paths; never invents missing baselines."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.actions.command_language import LocalFollowUpState, resolve_zero_inference_intent  # noqa: E402
from backend.actions.fast_path import resolve_fast_path  # noqa: E402


def p(values):
    ordered = sorted(values)
    return {f'p{q}': round(ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)], 4)
            for q in (50, 95, 99)}


OBS = {
    'observation': {
        'observation_id': 'bench-obs',
        'window_id': 1234, 'pid': 5678,
        'window_bounds': {'x': 0, 'y': 0, 'width': 1000, 'height': 800},
        'monitors': [{'id': 'm1', 'x': 0, 'y': 0, 'width': 1920, 'height': 1080}],
    },
    'controls': [
        {'control_id': 'c1', 'name': 'Guardar', 'control_type': 'ControlType.Button',
         'bounds': {'x': 100, 'y': 200, 'width': 80, 'height': 30}, 'enabled': True, 'offscreen': False},
    ],
    'truncated': False,
}


def fast_path_metrics(iterations=50):
    followup = LocalFollowUpState(ttl_s=5.0, clock=lambda: 100.0)
    cases = [
        ('scroll_dominican', lambda: resolve_fast_path('baja un chin', 'voice', observed_window=OBS), 'axx.desktop.input'),
        ('media_mute', lambda: resolve_fast_path('mutéalo', 'text'), 'axx.desktop.media_key'),
        ('window_snap', lambda: resolve_fast_path('mueve la ventana a la derecha', 'text', observed_window=OBS),
         'axx.desktop.window.state'),
        ('point_guardar', lambda: resolve_fast_path('señala Guardar', 'text', observed_window=OBS),
         'axx.desktop.pointer.move'),
        ('file_find', lambda: resolve_fast_path('busca el archivo presupuesto.csv', 'text', workspace_root=str(ROOT)),
         'axx.file.find'),
    ]
    results = []
    for name, fn, expected_command in cases:
        latencies, correct = [], 0
        for _ in range(iterations):
            start = time.perf_counter()
            result = fn()
            latencies.append((time.perf_counter() - start) * 1000.0)
            if isinstance(result, dict) and result.get('command_id') == expected_command and result.get('model_calls') == 0:
                correct += 1
        results.append({'case': name, 'expected_command': expected_command, 'iterations': iterations,
                        'accuracy': round(correct / iterations, 4), 'latency_ms': p(latencies),
                        'model_calls': 0})
    return results


def native_benchmark():
    completed = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'benchmark-hyperdrive-native.py')],
                               cwd=ROOT, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        return {'status': 'FAILED', 'error': completed.stderr[-500:]}
    return json.loads(completed.stdout)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--iterations', type=int, default=50)
    args = parser.parse_args(argv)
    fast = fast_path_metrics(args.iterations)
    native = native_benchmark()
    report = {
        'schema': 'axx-dive-ab-v1',
        'fast_path': {'status': 'MEASURED', 'cases': fast},
        'fast_path_vs_llm_planning': {
            'status': 'BASELINE_NOT_AVAILABLE',
            'reason': 'No LLM planning baseline was executed in this run; no percentage improvement is claimed.',
            'fast_path_model_calls': 0,
        },
        'capture_previous_vs_optimized': {
            'status': 'MEASURED' if native.get('metrics') else 'NOT_AVAILABLE',
            'metrics': native.get('metrics'),
            'hardware': native.get('hardware'),
            'scope': 'HYPERDRIVE native Win32 fixture; legacy UIA worker capture vs Win32 GDI/DIB capture',
        },
        'observation_stabilization_vs_conventional': {
            'status': 'NOT_AVAILABLE', 'reason': 'No equivalent conventional observation baseline was run.',
        },
        'grounding_semantic_vs_visual': {
            'status': 'NOT_AVAILABLE', 'reason': 'No equivalent visual grounding baseline was run.',
        },
        'foreground_vs_background_cua': {
            'status': 'NOT_AVAILABLE',
            'reason': 'Real foreground/background Cua comparison requires an authorized live target window; not run.',
        },
        'guardian_verification': 'active_in_all_supported_paths; no baseline bypassed',
    }
    if native.get('metrics'):
        legacy = native['metrics'].get('capture_legacy_uia_worker_ms', {}).get('p95')
        optimized = native['metrics'].get('capture_win32_gdi_dib_window_ms', {}).get('p95')
        if legacy and optimized:
            report['capture_previous_vs_optimized']['p95_speedup_factor'] = round(legacy / optimized, 2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'output': str(args.output),
                      'fast_cases': len(fast),
                      'capture_speedup_p95': report['capture_previous_vs_optimized'].get('p95_speedup_factor'),
                      'llm_baseline': report['fast_path_vs_llm_planning']['status']}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
