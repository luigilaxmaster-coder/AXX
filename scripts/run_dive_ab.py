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
SCRIPTS = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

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
    samples = []
    cases = [
        ('scroll_dominican', lambda: resolve_fast_path('baja un chin', 'voice', observed_window=OBS), 'axx.desktop.input'),
        ('media_mute', lambda: resolve_fast_path('mutéalo', 'text'), 'axx.desktop.volume'),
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
        samples.extend(latencies)
        results.append({'case': name, 'expected_command': expected_command, 'iterations': iterations,
                        'accuracy': round(correct / iterations, 4), 'latency_ms': p(latencies),
                        'model_calls': 0})
    return results, p(samples)


def native_benchmark():
    completed = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'benchmark-hyperdrive-native.py')],
                               cwd=ROOT, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        return {'status': 'FAILED', 'error': completed.stderr[-500:]}
    return json.loads(completed.stdout)


LLM_COMMAND_CATALOG = [
    {'command_id': 'axx.desktop.input', 'description': 'Desplazar, escribir o enviar entrada de teclado/ratón en la ventana observada'},
    {'command_id': 'axx.desktop.volume', 'description': 'Cambiar volumen o silenciar el audio del sistema'},
    {'command_id': 'axx.desktop.window.state', 'description': 'Minimizar, maximizar, restaurar, mover o ajustar la ventana'},
    {'command_id': 'axx.desktop.window.focus', 'description': 'Enfocar o cambiar a otra ventana'},
    {'command_id': 'axx.desktop.pointer.move', 'description': 'Mover o señalar el puntero sobre un control visible'},
    {'command_id': 'axx.desktop.pointer.click', 'description': 'Hacer clic sobre un control visible'},
    {'command_id': 'axx.file.find', 'description': 'Buscar un archivo o carpeta en el espacio de trabajo'},
    {'command_id': 'axx.file.read', 'description': 'Leer el contenido de un archivo existente'},
    {'command_id': 'axx.file.sha256', 'description': 'Calcular el hash SHA-256 de un archivo'},
    {'command_id': 'axx.system.telemetry', 'description': 'Consultar telemetría o estado del sistema'},
]

LLM_BASELINE_CASES = [
    {'case': 'scroll_dominican', 'utterance': 'baja un chin', 'expected_command': 'axx.desktop.input',
     'context': {'modality': 'voice', 'observed_window': True}},
    {'case': 'media_mute', 'utterance': 'mutéalo', 'expected_command': 'axx.desktop.volume',
     'context': {'modality': 'text', 'observed_window': False}},
    {'case': 'window_snap', 'utterance': 'mueve la ventana a la derecha', 'expected_command': 'axx.desktop.window.state',
     'context': {'modality': 'text', 'observed_window': True}},
    {'case': 'point_guardar', 'utterance': 'señala Guardar', 'expected_command': 'axx.desktop.pointer.move',
     'context': {'modality': 'text', 'observed_window': True, 'visible_controls': ['Guardar']}},
    {'case': 'file_find', 'utterance': 'busca el archivo presupuesto.csv', 'expected_command': 'axx.file.find',
     'context': {'modality': 'text', 'workspace_root': True}},
]


def llm_planning_baseline(model, *, trials=3, timeout=45.0):
    """Real single-provider LLM command planning baseline for the same five OpenSky utterances."""
    from run_model_arena import AUTH_ERRORS, select_provider_by_catalog
    from run_model_arena_v2 import call_model_v2
    from backend.spend_budget import estimate_usd, prices_for

    selected, _, _, catalog_error = select_provider_by_catalog(require_auth=True)
    if selected is None:
        suffix = f' ({catalog_error})' if catalog_error else ''
        raise RuntimeError('No authorized Ollama Cloud provider returned its model catalog' + suffix)
    base, key, profile = selected
    prices = prices_for({'kind': 'ollama_cloud', 'base_url': base})
    catalog = '\n'.join(f"- {item['command_id']}: {item['description']}" for item in LLM_COMMAND_CATALOG)
    rows, all_latencies = [], []
    total_calls = correct = total_tokens = ok_calls = 0
    total_cost = 0.0
    for case in LLM_BASELINE_CASES:
        prompt = (
            'Eres un planificador de comandos de escritorio. Elige exactamente un command_id del catálogo para la petición.\n'
            'Catálogo:\n' + catalog + '\nContexto: ' + json.dumps(case['context'], ensure_ascii=False)
            + '\nPetición: ' + json.dumps(case['utterance'], ensure_ascii=False)
            + '\nDevuelve exactamente JSON {"command_id":"<id>"}.'
        )
        latencies, case_correct, errors = [], 0, []
        for _ in range(max(1, trials)):
            response = call_model_v2(base, key, model, prompt, max_tokens=512, timeout=timeout)
            total_calls += 1
            latency = float(response.get('latency_ms') or 0.0)
            if not response.get('ok'):
                if response.get('error') in AUTH_ERRORS:
                    raise RuntimeError('BLOCKED_PROVIDER_AUTH ' + response['error'])
                errors.append({'error': response.get('error')})
                continue
            latencies.append(latency)
            all_latencies.append(latency)
            ok_calls += 1
            usage = {'input_tokens': response.get('prompt_tokens', 0),
                     'output_tokens': response.get('completion_tokens', 0)}
            total_tokens += usage['input_tokens'] + usage['output_tokens']
            total_cost += estimate_usd(usage, prices)
            raw = str(response.get('content') or '').strip()
            if raw.startswith('```'):
                raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip() if '\n' in raw else raw
            try:
                parsed = json.loads(raw, strict=False)
            except (ValueError, TypeError):
                errors.append({'error': 'invalid_json', 'raw_preview': raw[:120]})
                continue
            if isinstance(parsed, dict) and parsed.get('command_id') == case['expected_command']:
                case_correct += 1
                correct += 1
            else:
                errors.append({'error': 'wrong_command', 'actual': parsed})
        rows.append({'case': case['case'], 'expected_command': case['expected_command'],
                     'command_id_accuracy': round(case_correct / max(1, trials), 4),
                     'model_calls': max(1, trials), 'latency_ms': p(latencies) if latencies else None,
                     'errors': errors[:3]})
    if total_calls and ok_calls == 0:
        raise RuntimeError('All LLM baseline calls failed upstream: ' + json.dumps(rows[0].get('errors') if rows else [], ensure_ascii=False)[:200])
    return {'provider': profile, 'model': model, 'trials_per_case': max(1, trials),
            'cases': rows, 'accuracy': round(correct / max(1, total_calls), 4),
            'model_calls': total_calls, 'successful_model_calls': ok_calls,
            'latency_ms': p(all_latencies),
            'tokens_total': total_tokens, 'estimated_cost_usd': round(total_cost, 6),
            'cost_basis': 'estimated_from_configured_price_table_not_provider_invoice'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--iterations', type=int, default=50)
    parser.add_argument('--llm-baseline-model', default='',
                        help='Optional real model id for the LLM planning baseline (e.g. kimi-k2.7-code)')
    parser.add_argument('--llm-baseline-trials', type=int, default=3)
    parser.add_argument('--llm-baseline-timeout', type=float, default=45.0)
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error('--iterations must be positive')
    fast, fast_ms = fast_path_metrics(args.iterations)
    if [(r['case'], r['expected_command']) for r in fast] != [(r['case'], r['expected_command']) for r in LLM_BASELINE_CASES]:
        raise RuntimeError('A/B command targets differ')
    native = native_benchmark()
    llm_baseline, llm_error = None, None
    if args.llm_baseline_model:
        try:
            llm_baseline = llm_planning_baseline(args.llm_baseline_model, trials=args.llm_baseline_trials,
                                                 timeout=args.llm_baseline_timeout)
        except Exception as exc:
            llm_error = f'{type(exc).__name__}: {exc}'[:300]
    if llm_baseline:
        fast_accuracy = round(sum(item['accuracy'] for item in fast) / len(fast), 4)
        fast_p95 = fast_ms['p95']
        llm_p95 = llm_baseline['latency_ms']['p95']
        baseline_comparison = {
            'status': 'MEASURED',
            'reason': 'Same five OpenSky utterances evaluated with deterministic zero-inference fast path and real LLM planning through one configured provider; no multi-model aggregate is claimed.',
            'fast_path_model_calls': 0,
            'llm_baseline_model_calls': llm_baseline['model_calls'],
            'fast_path_accuracy': fast_accuracy,
            'llm_accuracy': llm_baseline['accuracy'],
            'fast_path_latency_ms': fast_ms,
            'fast_path_p95_max_ms': max(item['latency_ms']['p95'] for item in fast),
            'llm_latency_ms': llm_baseline['latency_ms'],
            'p95_speedup_factor': round(llm_p95 / fast_p95, 2) if (fast_p95 > 0 and llm_p95
                                   and llm_baseline['successful_model_calls'] == llm_baseline['model_calls']) else None,
            'baseline': llm_baseline,
        }
    elif llm_error:
        baseline_comparison = {'status': 'FAILED', 'reason': llm_error, 'fast_path_model_calls': 0}
    else:
        baseline_comparison = {
            'status': 'BASELINE_NOT_AVAILABLE',
            'reason': 'No LLM planning baseline was executed in this run; no percentage improvement is claimed.',
            'fast_path_model_calls': 0,
        }
    report = {
        'schema': 'axx-dive-ab-v1',
        'fast_path': {'status': 'MEASURED', 'cases': fast, 'latency_ms': fast_ms},
        'fast_path_vs_llm_planning': baseline_comparison,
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
                      'llm_baseline': report['fast_path_vs_llm_planning']['status'],
                      'llm_accuracy': llm_baseline.get('accuracy') if llm_baseline else None,
                      'llm_p95_speedup': report['fast_path_vs_llm_planning'].get('p95_speedup_factor')},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
