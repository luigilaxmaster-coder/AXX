"""Read-only installed services check for PROJECT PRESENCE 0.36 (real owner data).

Launches the installed Axx.exe with its normal owner data directory, uses an
isolated owner-session token file, performs GET-only checks (Ollama official
center, Spaces listing, Acts profiles) and never prints credentials.

Usage: python -X utf8 scripts/presence_036_services_check.py [output_dir]
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.run_omega_v3 import _http_json  # noqa: E402

EXE = Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'Axx' / 'Axx.exe'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'build' / 'presence-0.36.0-services'
OUT.mkdir(parents=True, exist_ok=True)
REPORT: dict = {'kind': 'PRESENCE_036_SERVICES_CHECK', 'checks': [], 'failures': [],
                'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}


def check(name, condition, detail=None):
    entry = {'name': name, 'pass': bool(condition), 'detail': detail}
    REPORT['checks'].append(entry)
    if not condition:
        REPORT['failures'].append(entry)
    print(('PASS: ' if condition else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:260]), flush=True)
    return bool(condition)


def stop_installed():
    targets = []
    for proc in psutil.process_iter(['name', 'exe']):
        try:
            if (proc.info.get('name') or '').lower() == 'axx.exe' and Path(proc.info.get('exe') or '').resolve() == EXE.resolve():
                targets.append(proc)
        except Exception:
            continue
    children = []
    for proc in targets:
        try:
            children.extend(proc.children(recursive=True))
        except Exception:
            pass
    for proc in children + targets:
        try:
            proc.terminate()
        except Exception:
            pass
    _, alive = psutil.wait_procs(children + targets, timeout=6)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass
    time.sleep(0.8)


def contains_secret(value) -> bool:
    text = json.dumps(value, ensure_ascii=False).lower()
    return any(marker in text for marker in ('api_key', 'sk-', 'bearer ', 'password"', 'secret"'))


def main():
    proc = None
    try:
        stop_installed()
        session = Path(tempfile.gettempdir()) / f'presence036-services-{uuid.uuid4().hex[:8]}.json'
        env = os.environ.copy()
        env['AXX_OWNER_SESSION_FILE'] = str(session)
        proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
        deadline = time.monotonic() + 90
        doc = None
        while time.monotonic() < deadline:
            try:
                if session.is_file():
                    doc = json.loads(session.read_text(encoding='utf-8'))
                    if doc.get('port') and doc.get('token'):
                        status = _http_json(int(doc['port']), str(doc['token']), 'GET', '/axx-api/status', timeout=5)
                        if status.get('ready'):
                            break
            except Exception:
                pass
            if proc.poll() is not None:
                raise RuntimeError(f'Axx.exe exited with {proc.returncode}')
            time.sleep(0.4)
        if not doc:
            raise RuntimeError('Installed Axx backend did not become ready')
        port, token = int(doc['port']), str(doc['token'])

        def api(method, path, body=None, timeout=90):
            return _http_json(port, token, method, path, body, timeout=timeout)

        center = api('GET', '/axx-api/ollama/center', timeout=120)
        center_public = {
            'schema_version': center.get('schema_version'),
            'connection': center.get('connection'),
            'plan': center.get('plan'),
            'balance': center.get('balance'),
            'usage_totals': {k: (v or {}).get('totals') for k, v in (center.get('usage') or {}).items()},
            'model_groups': ((center.get('model_usage') or {}).get('totals') or {}).get('groups'),
            'axx_recorded': center.get('axx_recorded'),
            'external': center.get('external'),
            'sync': {k: (center.get('sync') or {}).get(k) for k in ('stale', 'error', 'as_of', 'cached') if k in (center.get('sync') or {})},
            'budget': center.get('budget'),
            'reserve': center.get('ax_connect_reserve_percent') or center.get('budget', {}).get('ax_connect_reserve_percent') if isinstance(center.get('budget'), dict) else None,
        }
        REPORT['ollama_center'] = center_public
        balance = center.get('balance') if isinstance(center.get('balance'), dict) else {}
        included = balance.get('included') if isinstance(balance.get('included'), dict) else {}
        balance_value = included.get('balance_usd')
        if balance_value is None:
            balance_value = balance.get('balance_usd')
        usage = center.get('usage') if isinstance(center.get('usage'), dict) else {}
        groups = ((center.get('model_usage') or {}).get('totals') or {}).get('groups') or []
        check('Ollama center exposes official schema ollama.info.v1 with official balance',
              center.get('schema_version') == 'ollama.info.v1' and balance_value is not None,
              {'schema': center.get('schema_version'), 'balance_usd': balance_value})
        check('Ollama center reports official 24h/7d/30d usage and per-model statistics',
              all(k in usage for k in ('24h', '7d', '30d')) and bool(groups),
              {'usage_keys': list(usage.keys()), 'model_groups': len(groups)})
        check('Ollama center separates official data, AXX estimated ledger and unavailable external attribution',
              (center.get('axx_recorded') or {}).get('source') == 'axx_local_records'
              and (center.get('external') or {}).get('available') is False,
              {'axx_source': (center.get('axx_recorded') or {}).get('source'), 'external': center.get('external')})
        check('Ollama center response contains no API key or secret fields', not contains_secret(center))
        budget = center.get('budget') if isinstance(center.get('budget'), dict) else {}
        auto_purchase = budget.get('auto_purchase', center.get('auto_purchase_credits'))
        REPORT['auto_purchase'] = auto_purchase
        check('Ollama budget keeps automatic purchases disabled', auto_purchase is not True)

        listing = api('GET', '/axx-api/workspaces/v1/spaces')
        spaces = listing.get('spaces') or []
        types = ((listing.get('capabilities') or {}).get('types') or {})
        REPORT['spaces'] = {'count': len(spaces), 'types': list(types.keys()),
                            'names': [s.get('display_name') or s.get('name') for s in spaces[:14]]}
        check('Spaces listing exposes seed Spaces and friendly type labels including TEAM',
              len(spaces) >= 12 and 'TEAM' in types, {'count': len(spaces), 'types': list(types.keys())})

        profiles_resp = api('GET', '/axx-api/agents/v1/profiles')
        profiles = profiles_resp.get('profiles') if isinstance(profiles_resp, dict) else profiles_resp
        acts = profiles if isinstance(profiles, list) else []
        REPORT['acts'] = {'count': len(acts), 'names': [a.get('name') or a.get('agent_id') for a in acts if isinstance(a, dict)][:16]}
        check('Acts catalogue is available in the installed runtime', len(acts) >= 10, {'count': len(acts)})
    except Exception as exc:
        REPORT['error'] = f'{type(exc).__name__}: {exc}'
        check('Services check completed without unexpected error', False, REPORT['error'])
    finally:
        try:
            if proc is not None and proc.poll() is None:
                stop_installed()
        except Exception:
            pass
        REPORT['finished_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        REPORT['summary'] = {'total': len(REPORT['checks']),
                             'passed': sum(1 for c in REPORT['checks'] if c['pass']),
                             'failed': len(REPORT['failures']),
                             'all_pass': not REPORT['failures']}
        receipt = OUT / 'OLLAMA_SERVICES.json'
        receipt.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'receipt': str(receipt), 'summary': REPORT['summary']}, ensure_ascii=False), flush=True)
    return 0 if REPORT['summary']['all_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
