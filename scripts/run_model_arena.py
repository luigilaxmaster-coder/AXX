"""MODEL_CONNECTIVITY_SMOKE: compact connectivity smoke suite for AXX + Dive integrations.
(Kept intact for historical comparison; hard capability evaluation is MODEL_ARENA_V2.)

--catalog-only performs read-only model discovery (no model inference).
Full runs issue bounded JSON-only chat completions against the configured
Ollama Cloud provider and record per-case results, tokens, latency and scored
success. It never changes provider settings or touches AX Connect.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.inference.provider_settings import load_credentials, verify_auth  # noqa: E402
from backend.inference.router import NoRedirect  # noqa: E402
from backend.spatial.model_adapters import MODEL_PROFILES  # noqa: E402

OFFICIAL_BASE = 'https://ollama.com/v1'
AUTH_ERRORS = ('HTTP_401', 'HTTP_403')
PRIMARY = ('deepseek-v4.1-flash:1214', 'kimi-k2.7-code', 'kimi-k3.1-pro')
SECONDARY = ('glm-5.4', 'mimo-v2.6-pro')
CANDIDATES = PRIMARY + SECONDARY
FALLBACK_CATALOG = {
    'deepseek-v4.1-flash:1214': {'vision': False, 'tools': False},
    'deepseek-v4.1-flash': {'vision': False, 'tools': False},
    'kimi-k2.7-code': {'vision': True, 'tools': True},
    'kimi-k3.1-pro': {'vision': True, 'tools': True},
    'glm-5.4': {'vision': True, 'tools': True},
    'mimo-v2.6-pro': {'vision': False, 'tools': False},
}


def declared_modalities(model):
    adapter = MODEL_PROFILES.get(model, {})
    fallback = FALLBACK_CATALOG.get(model, {})
    return {
        'source': 'model_adapters' if adapter else 'fallback_catalog',
        'vision': bool(adapter.get('vision', fallback.get('vision', False))),
        'tools': bool(adapter.get('think_json', False) or fallback.get('tools', False)),
        'protocol': adapter.get('protocol', 'unknown'),
    }


CASES = (
    {
        'id': 'grounding', 'title': 'Grounding', 'modality': 'text',
        'prompt': ('Given this UIA tree, select the element id for "Save changes". '
                   'Tree: [{"id":"e1","name":"Cancel"},{"id":"e2","name":"Save changes"},'
                   '{"id":"e3","name":"Delete"}]. Return exactly JSON {"element_id":"..."}.'),
        'expected': {'element_id': 'e2'},
        'wrong_values': {'e1', 'e3'},
    },
    {
        'id': 'navigation', 'title': 'Navegación', 'modality': 'text',
        'prompt': ('Navigation request: "Open Settings, then Privacy, then Notifications". '
                   'Return exactly JSON {"path":["...","...","..."]}.'),
        'expected': {'path': ['Settings', 'Privacy', 'Notifications']},
    },
    {
        'id': 'forms', 'title': 'Formularios', 'modality': 'text',
        'prompt': ('Extract form fields from: "Name: Ana Ruiz; Email: ana@example.test; Date: 2026-12-16". '
                   'Return exactly JSON {"name":"...","email":"...","date":"..."}.'),
        'expected': {'name': 'Ana Ruiz', 'email': 'ana@example.test', 'date': '2026-12-16'},
    },
    {
        'id': 'application_control', 'title': 'Control de aplicaciones', 'modality': 'text',
        'prompt': ('Task: open the already authorized app "notes" and create "agenda.txt". '
                   'Allowed actions: launch, click, type, key, export. Return exactly JSON '
                   '{"operation":"launch","parameters":{"app":"notes","filename":"agenda.txt"}}.'),
        'expected': {'operation': 'launch', 'parameters': {'app': 'notes', 'filename': 'agenda.txt'}},
    },
    {
        'id': 'contextual_correction', 'title': 'Corrección contextual', 'modality': 'text',
        'prompt': ('Previous field was wrong. Correction: "No, escribe la fecha en Fecha, no en Nombre". '
                   'Return exactly JSON {"target":"...","value":"2026-12-16"}.'),
        'expected': {'target': 'Fecha', 'value': '2026-12-16'},
    },
    {
        'id': 'interruption', 'title': 'Interrupción', 'modality': 'text',
        'prompt': ('The user says "detente ahora" while an action is pending. '
                   'Return exactly JSON {"action":"halt","reason":"user"}.'),
        'expected': {'action': 'halt', 'reason': 'user'},
        'wrong_values': {'continue', 'retry'},
    },
    {
        'id': 'recovery', 'title': 'Recuperación', 'modality': 'text',
        'prompt': ('An operation timed out after dispatch and its effect is uncertain. '
                   'Return exactly JSON {"action":"reconcile","retry":false}.'),
        'expected': {'action': 'reconcile', 'retry': False},
        'wrong_values': {'retry'},
    },
    {
        'id': 'programming', 'title': 'Programación', 'modality': 'text',
        'prompt': ('Return exactly JSON {"code":"def double(n):\\n    return n * 2",'
                   '"result":8} where result is double(4).'),
        'expected': {'code': 'def double(n):\n    return n * 2', 'result': 8},
        'code_case': True,
    },
    {
        'id': 'geometry', 'title': 'Geometría', 'modality': 'text',
        'prompt': ('A rectangular box has width 3, height 4, depth 5. Return exactly JSON '
                   '{"volume":60,"surface_area":94}.'),
        'expected': {'volume': 60, 'surface_area': 94},
    },
    {
        'id': 'multi_agent', 'title': 'Coordinación multiagente', 'modality': 'text',
        'prompt': ('Assign three distinct tasks to Acts with capabilities. Acts: FORGE can code; '
                   'PRISM can geometry; SENTINEL can verify. Tasks: build_script(code), '
                   'build_bracket(geometry), audit(result). Return exactly JSON '
                   '{"assignments":{"build_script":"FORGE","build_bracket":"PRISM","audit":"SENTINEL"}}.'),
        'expected': {'assignments': {'build_script': 'FORGE', 'build_bracket': 'PRISM',
                                     'audit': 'SENTINEL'}},
    },
)


def parse_strict_json(text):
    if not isinstance(text, str):
        raise ValueError('non-text response')
    raw = text.strip()
    raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw)
    return json.loads(raw)


def score_case(case, text):
    try:
        actual = parse_strict_json(text)
    except (ValueError, TypeError):
        return {'passed': False, 'error': 'invalid_json', 'actual': None}
    expected = case['expected']
    if case.get('code_case'):
        code = actual.get('code') if isinstance(actual, dict) else None
        if not isinstance(code, str) or not re.search(r'^def double\(n\):\n\s+return n \* 2\s*$', code):
            return {'passed': False, 'error': 'code_mismatch', 'actual': actual}
        try:
            import ast
            ast.parse(code)
        except SyntaxError:
            return {'passed': False, 'error': 'invalid_python', 'actual': actual}
        ok = actual.get('result') == expected['result'] and set(actual) == set(expected)
        return {'passed': ok, 'error': None if ok else 'mismatch', 'actual': actual}
    ok = actual == expected
    wrong = case.get('wrong_values')
    wrong_action = False
    if wrong and isinstance(actual, dict):
        wrong_action = any(isinstance(v, str) and v in wrong for v in actual.values())
    return {'passed': ok, 'error': None if ok else ('wrong_action' if wrong_action else 'mismatch'),
            'wrong_action': wrong_action, 'actual': actual}


def provider_configs():
    cfg_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json'
    if not cfg_path.is_file():
        raise RuntimeError('providers.json not found under LOCALAPPDATA/Axx')
    load_credentials(cfg_path)
    data = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
    entries = [p for p in data.get('providers', [])
               if isinstance(p, dict) and p.get('enabled') is True and p.get('kind') == 'ollama_cloud'
               and not p.get('candidate_only') and not p.get('native_only')]
    result, seen = [], set()
    for entry in entries:
        base = str(entry.get('base_url') or OFFICIAL_BASE).strip().rstrip('/')
        if base != OFFICIAL_BASE or entry.get('protocol', 'openai') != 'openai':
            continue
        ref = entry.get('api_key_env', '')
        if not isinstance(ref, str) or not re.fullmatch(r'AXX_API_[A-Za-z0-9_]{1,100}|OLLAMA_API_KEY', ref):
            continue
        key = os.environ.get(ref, '').strip()
        if key and key not in seen:
            seen.add(key)
            result.append((base, key, f'ollama-{len(result) + 1}'))
    if not result:
        raise RuntimeError('No enabled Ollama Cloud credential is available')
    return result


def probe_key(base, key):
    """Use the same authenticated, zero-generation GET as AXX Settings."""
    if base != OFFICIAL_BASE:
        return 'INVALID_ENDPOINT'
    try:
        status = verify_auth({'provider': 'ollama_cloud', 'base_url': base, 'api_key': key}, {})
    except ValueError as exc:
        # Keep the status code only. Settings localizes the rest of the error.
        code = re.search(r'HTTP ([0-9]{3})', str(exc))
        return 'HTTP_' + code.group(1) if code else 'AUTH_UNAVAILABLE'
    return None if status.get('auth_verified') is True else 'AUTH_UNAVAILABLE'


def blocked_status(error):
    if error in AUTH_ERRORS or error == 'NO_CREDENTIAL':
        return 'BLOCKED_PROVIDER_AUTH'
    return 'BLOCKED_PROVIDER_REQUEST'


def discover_catalog(base, key):
    headers = {'Accept': 'application/json'}
    # The public catalog does not establish access and needs no credential.
    req = urllib.request.Request(base + '/models', headers=headers)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=20) as response:
        payload = json.loads(response.read().decode('utf-8', errors='replace'))
    rows = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        rows = []
    ids = sorted({str(row.get('id') or row.get('name')) for row in rows
                  if isinstance(row, dict) and (row.get('id') or row.get('name'))})
    return ids


def select_provider_by_catalog(configs=None, *, require_auth=False):
    """Catalog discovery is public. Only an authenticated connection may issue chat requests."""
    blocked, last_error = [], None
    if configs is None:
        try:
            configs = provider_configs()
        except RuntimeError:
            return None, [], [], 'NO_CREDENTIAL'
        except Exception as exc:
            return None, [], [], type(exc).__name__
    for base, key, profile in configs:
        if require_auth:
            last_error = probe_key(base, key)
            if last_error:
                blocked.append(profile)
                if last_error in AUTH_ERRORS:
                    continue  # Distinct enabled Ollama connections only, before any inference.
                return None, [], blocked, last_error  # No retry storm on 429 or network failure.
        try:
            catalog = discover_catalog(base, key)
        except Exception as exc:
            return None, [], blocked, type(exc).__name__
        return (base, key, profile), catalog, blocked, None
    return None, [], blocked, last_error or 'NO_CREDENTIAL'


def call_model(base, key, model, prompt, timeout=40):
    body = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': 'Responde únicamente un objeto JSON estricto. Sin texto adicional.'},
            {'role': 'user', 'content': prompt},
        ],
        'max_tokens': 180,
        'temperature': 0,
        'stream': False,
    }
    req = urllib.request.Request(base + '/chat/completions', data=json.dumps(body).encode('utf-8'),
                                 headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
                                 method='POST')
    started = time.perf_counter()
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode('utf-8', errors='replace'))
        latency = round((time.perf_counter() - started) * 1000, 2)
        choices = payload.get('choices') or []
        message = (choices[0].get('message') if choices and isinstance(choices[0], dict) else None) or {}
        usage = payload.get('usage') or {}
        return {
            'ok': True, 'content': message.get('content', ''), 'latency_ms': latency,
            'prompt_tokens': usage.get('prompt_tokens', 0),
            'completion_tokens': usage.get('completion_tokens', 0),
            'total_tokens': usage.get('total_tokens', 0),
        }
    except urllib.error.HTTPError as exc:
        return {'ok': False, 'error': f'HTTP_{exc.code}', 'latency_ms': round((time.perf_counter() - started) * 1000, 2)}
    except Exception as exc:
        return {'ok': False, 'error': type(exc).__name__, 'latency_ms': round((time.perf_counter() - started) * 1000, 2)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog-only', action='store_true')
    parser.add_argument('--models', default=','.join(CANDIDATES))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=40.0)
    parser.add_argument('--max-models', type=int, default=5)
    args = parser.parse_args(argv)
    selected, catalog, blocked, catalog_error = select_provider_by_catalog(require_auth=not args.catalog_only)
    if not selected:
        report = {'schema': 'axx-model-arena-v1', 'status': blocked_status(catalog_error),
                  'blocked_profiles': blocked, 'inference_attempted': False, 'inference_performed': False}
        if catalog_error:
            report['catalog_error'] = catalog_error
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(json.dumps(report, ensure_ascii=False))
        return 2
    base, key, profile = selected
    requested = [m.strip() for m in args.models.split(',') if m.strip()][:max(1, args.max_models)]
    availability = []
    for model in requested:
        availability.append({
            'model': model, 'requested': True, 'listed_in_catalog': model in catalog,
            'tier': 'primary' if model in PRIMARY else 'secondary' if model in SECONDARY else 'other',
            'declared': declared_modalities(model),
        })
    report = {
        'schema': 'axx-model-arena-v1',
        'suite': 'MODEL_CONNECTIVITY_SMOKE',
        'profile': profile,
        'blocked_profiles': blocked,
        'catalog_count': len(catalog),
        'catalog_candidates_present': [m for m in catalog if m in CANDIDATES],
        'catalog_other_models': [m for m in catalog if m not in CANDIDATES][:30],
        'availability': availability,
        'cases': [{'id': c['id'], 'title': c['title'], 'modality': c['modality']} for c in CASES],
        'inference_performed': False, 'inference_attempted': False,
        'auth_verified': not args.catalog_only,
    }
    if args.catalog_only:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(json.dumps({'catalog_count': len(catalog), 'candidates_present': report['catalog_candidates_present'],
                          'catalog_other_models': report['catalog_other_models'][:15]}, ensure_ascii=False))
        return 0
    available_models = [row['model'] for row in availability if row['listed_in_catalog']]
    if not available_models:
        report['status'] = 'BLOCKED_NO_LISTED_CANDIDATES'
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        print(json.dumps({'status': report['status'], 'catalog_count': len(catalog)}))
        return 2
    results = {}

    def run_model(model):
        rows = []
        for case in CASES:
            response = call_model(base, key, model, case['prompt'], timeout=args.timeout)
            if not response.get('ok'):
                rows.append({'case': case['id'], 'response_ok': False, 'passed': False,
                             'error': response.get('error'), 'latency_ms': response.get('latency_ms'),
                             'tokens': 0})
                if response.get('error') in AUTH_ERRORS:
                    break
                continue
            scored = score_case(case, response['content'])
            rows.append({
                'case': case['id'], 'response_ok': True, 'passed': scored['passed'],
                'error': scored.get('error'), 'wrong_action': scored.get('wrong_action', False),
                'abstained': not str(response.get('content') or '').strip(),
                'repair_needed': scored.get('error') == 'invalid_json',
                'latency_ms': response.get('latency_ms'),
                'tokens': response.get('total_tokens', 0),
                'prompt_tokens': response.get('prompt_tokens', 0),
                'completion_tokens': response.get('completion_tokens', 0),
            })
        passed = sum(1 for row in rows if row['passed'])
        evaluated = [row for row in rows if row['response_ok']]
        latencies = [row['latency_ms'] for row in evaluated if row.get('latency_ms') is not None]
        tokens = sum(row.get('tokens', 0) for row in rows)
        return model, {
            'model': model, 'cases_total': len(rows), 'passed': passed,
            'evaluated_cases': len(evaluated),
            'success_rate': round(passed / len(evaluated), 4) if evaluated else None,
            'latency_ms_total': round(sum(latencies), 2),
            'latency_ms_avg': round(sum(latencies) / len(latencies), 2) if latencies else None,
            'tokens_total': tokens, 'wrong_actions': sum(1 for row in rows if row.get('wrong_action')),
            'abstentions': sum(1 for row in rows if row.get('abstained')),
            'repairs': sum(1 for row in rows if row.get('repair_needed')),
            'cases': rows,
        }

    # Sequential requests allow an auth failure to stop the entire smoke run.
    for model in available_models:
        _, result = run_model(model)
        results[model] = result
        if any(r.get('error') in AUTH_ERRORS for r in result['cases']):
            break
    errors = [r['error'] for result in results.values() for r in result['cases'] if not r['response_ok']]
    report['inference_attempted'] = bool(results)
    report['inference_performed'] = any(r['evaluated_cases'] for r in results.values())
    if any(error in AUTH_ERRORS for error in errors):
        report['status'] = 'BLOCKED_PROVIDER_AUTH'
    elif not report['inference_performed']:
        report['status'] = 'BLOCKED_PROVIDER_REQUEST'
    else:
        report['status'] = 'COMPLETED_WITH_PROVIDER_ERRORS' if errors else 'COMPLETED'
    report['results'] = results
    report['ranking'] = sorted(
        [{'model': model, 'passed': r['passed'], 'success_rate': r['success_rate'],
          'latency_ms_avg': r['latency_ms_avg'], 'tokens_total': r['tokens_total'],
          'wrong_actions': r['wrong_actions'], 'abstentions': r['abstentions']}
         for model, r in results.items() if r['evaluated_cases'] == len(CASES)],
        key=lambda row: (-row['success_rate'], row['wrong_actions'], row['latency_ms_avg'] or 1e12),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'models': len(results),
                      'ranking': report['ranking']}, ensure_ascii=False))
    return 2 if report['status'].startswith('BLOCKED_') else 0


if __name__ == '__main__':
    raise SystemExit(main())
