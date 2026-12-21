"""Read-only installed Axx health audit. Reports availability, never functional acceptance.

Uses the same DPAPI endpoint as Connect, keeps the bearer in this process, and
never writes raw responses, chat contents, credentials, images or account data.
Run: python scripts/diagnose-functional-runtime.py --output build/functional/runtime.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.connect.mcp_server import LocalAxxClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/functional/runtime.json')
    args = parser.parse_args()
    client = LocalAxxClient()
    descriptor = client._descriptor()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    report = {'schema_version': 1, 'scope': 'INSTALLED_READ_ONLY_HEALTH',
              'functional_acceptance': 'NOT_ESTABLISHED', 'inference_called': False,
              'instance_id': descriptor['instance_id'], 'checks': []}

    def probe(name, route, project, *, body=None):
        started = time.monotonic()
        value = None
        try:
            data = None if body is None else json.dumps(body).encode()
            request = urllib.request.Request('http://127.0.0.1:' + str(descriptor['port']) + route,
                data=data, headers={'Authorization': 'Bearer ' + descriptor['token'],
                                    'Content-Type': 'application/json'})
            with opener.open(request, timeout=15) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ValueError('Oversize response')
                value = json.loads(raw)
            safe = project(value)
            row = {'name': name, 'transport': 'RESPONDED', 'detail': safe}
        except urllib.error.HTTPError as exc:
            row = {'name': name, 'transport': 'FAILED', 'http_status': exc.code}
        except Exception as exc:
            row = {'name': name, 'transport': 'FAILED', 'error_type': type(exc).__name__}
        row['elapsed_ms'] = round((time.monotonic() - started) * 1000, 1)
        report['checks'].append(row)
        return value

    probe('backend', '/axx-api/status', lambda d: {'ready': d.get('ready')})
    probe('connect', '/axx-api/connect/status?engine=1', lambda d: {
        'executor': d.get('executor'), 'ui_connected': d.get('ui_connected'),
        'engine': {k: (d.get('engine') or {}).get(k) for k in (
            'state', 'authenticated', 'inference_verified', 'runtime', 'models',
            'local_connection_enabled', 'catalog_state', 'catalog_error')}})
    chats = probe('chat_storage', '/axx-api/chat/conversations', lambda d: {'conversations': len(d.get('conversations', []))})
    probe('commands', '/axx-api/commands?limit=1', lambda d: {'counts': d.get('counts')})
    probe('speech', '/axx-api/speech/status', lambda d: {
        k: d.get(k) for k in ('tts', 'custom', 'asr', 'piper')})
    probe('screen', '/axx-api/screen/status', lambda d: {'available': d.get('available'), 'state': d.get('state')})
    if chats and chats.get('conversations'):
        from urllib.parse import urlencode
        query = urlencode({'conversation_id': chats['conversations'][0]['id']})
        probe('computer', '/axx-api/computer/status?' + query,
              lambda d: {'state': d.get('state'), 'active': d.get('active')})
    else:
        report['checks'].append({'name': 'computer', 'transport': 'NOT_RUN', 'reason': 'NO_CONVERSATION'})
    probe('live_engine', '/axx-api/live/engine', lambda d: {
        'mode': d.get('mode'), 'effective_mode': d.get('effective_mode'),
        'native_admission': (d.get('native_live') or {}).get('admission')})
    probe('live_readiness', '/axx-api/live/readiness', lambda d: {
        'overall': d.get('overall'), 'can_start': d.get('can_start'),
        'issues': d.get('issues'), 'warnings': d.get('warnings'),
        'components': d.get('components'), 'provider_kind': d.get('provider_kind')})
    probe('magic_pen', '/axx-api/pen/status', lambda d: {
        'saved_documents': len(d.get('history', [])),
        'vision_routes': [{k: r.get(k) for k in ('name', 'model', 'status', 'spatial_3d')}
                          for r in (d.get('capabilities') or {}).get('vision', [])],
        'connect_routes': [{k: r.get(k) for k in ('model', 'status', 'spatial_3d')}
                           for r in (d.get('capabilities') or {}).get('codex_vision', [])]}, body={})
    probe('telegram', '/axx-api/telegram/status', lambda d: {
        k: d.get(k) for k in ('state', 'enabled', 'connected', 'available')})
    probe('anticipation', '/axx-api/anticipation/status', lambda d: {
        k: d.get(k) for k in ('state', 'enabled', 'available')})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
    return int(any(row['transport'] == 'FAILED' for row in report['checks']))


if __name__ == '__main__':
    raise SystemExit(main())
