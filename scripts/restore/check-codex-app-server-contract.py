"""PROJECT RESTORE G1: check AX Connect's app-server calls against the schema a real Codex binary publishes.

Usage:
    python scripts/restore/check-codex-app-server-contract.py --codex PATH\\TO\\codex.exe [--output receipt.json]

The schema comes from ``codex app-server generate-json-schema`` of the binary under test, so the result
is evidence about that exact runtime. Nothing is authenticated, no model is called and no user
configuration is read: CODEX_HOME points to an empty temporary directory.

Result levels: PASS means every method, parameter, response field and notification AX Connect relies
on is declared by that runtime. It does not prove a logged-in turn works; use
scripts/restore/axx-connect-transport-smoke.py for the live transport.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

# Requests AX Connect sends (backend/connect/provider.py, codex_project.py) and the parameters it sets.
REQUESTS = {
    'initialize': ['clientInfo', 'capabilities'],
    'config/read': ['includeLayers'],
    'account/read': ['refreshToken'],
    'account/rateLimits/read': [],
    'account/login/start': ['type'],
    'account/login/cancel': ['loginId'],
    'account/logout': [],
    'model/list': ['limit', 'includeHidden', 'cursor'],
    'thread/list': ['limit', 'sortKey', 'sortDirection', 'archived', 'sourceKinds', 'cursor'],
    'thread/read': ['threadId', 'includeTurns'],
    'thread/start': ['model', 'modelProvider', 'cwd', 'approvalPolicy', 'sandbox', 'approvalsReviewer', 'serviceTier',
                     'developerInstructions', 'config', 'ephemeral', 'dynamicTools', 'environments',
                     'allowProviderModelFallback'],
    'thread/resume': ['threadId', 'model', 'modelProvider', 'cwd', 'approvalPolicy', 'sandbox', 'approvalsReviewer',
                      'serviceTier', 'developerInstructions', 'config'],
    'turn/start': ['threadId', 'input', 'environments', 'approvalPolicy', 'sandboxPolicy', 'effort', 'outputSchema',
                   'cwd', 'approvalsReviewer', 'model', 'serviceTier'],
    'turn/interrupt': ['threadId', 'turnId'],
}
# Response fields AX Connect reads.
RESPONSES = {
    'ModelListResponse': ['data', 'nextCursor'],
    'Model': ['id', 'model', 'displayName', 'description', 'inputModalities', 'isDefault', 'supportedReasoningEfforts'],
    'ThreadStartResponse': ['thread', 'model', 'modelProvider'],
    'ThreadResumeResponse': ['thread', 'model', 'modelProvider'],
    'TurnStartResponse': ['turn'],
    'GetAccountRateLimitsResponse': ['rateLimits', 'rateLimitsByLimitId', 'ordinaryUsageAllowed'],
    'ConfigReadResponse': ['config'],
}
NOTIFICATIONS = ['item/agentMessage/delta', 'turn/completed', 'item/started', 'item/completed',
                 'account/updated', 'account/rateLimits/updated']
SERVER_REQUESTS_HANDLED = ['item/tool/call', 'item/commandExecution/requestApproval', 'item/fileChange/requestApproval',
                           'item/permissions/requestApproval', 'mcpServer/elicitation/request']


def _definitions(schema_dir: Path) -> dict:
    merged = {}
    for bundle in ('codex_app_server_protocol.schemas.json', 'codex_app_server_protocol.v2.schemas.json'):
        path = schema_dir / bundle
        if path.is_file():
            data = json.loads(path.read_text(encoding='utf-8'))
            merged.update(data.get('definitions') or data.get('$defs') or {})
    return merged


def _load(schema_dir: Path, definitions: dict, name: str):
    for file in glob.glob(str(schema_dir / '**' / (name + '.json')), recursive=True):
        return json.loads(Path(file).read_text(encoding='utf-8'))
    return definitions.get(name)


def _properties(schema, definitions) -> set[str]:
    if not isinstance(schema, dict):
        return set()
    if '$ref' in schema:
        return _properties(definitions.get(schema['$ref'].split('/')[-1]), definitions)
    names = set(schema.get('properties') or {})
    local = schema.get('definitions') or {}
    for alternative in (schema.get('oneOf') or []) + (schema.get('anyOf') or []) + (schema.get('allOf') or []):
        names |= _properties(alternative, {**definitions, **local})
    return names


def _methods(union: dict) -> dict[str, str | None]:
    result = {}
    for variant in union.get('oneOf', []):
        props = variant.get('properties', {})
        method = (props.get('method') or {}).get('enum', [None])[0]
        reference = (props.get('params') or {}).get('$ref')
        result[method] = reference.split('/')[-1] if reference else None
    return result


def check(schema_dir: Path) -> dict:
    definitions = _definitions(schema_dir)
    findings, checked = [], 0
    client = _methods(json.loads((schema_dir / 'ClientRequest.json').read_text(encoding='utf-8')))
    definitions.update(json.loads((schema_dir / 'ClientRequest.json').read_text(encoding='utf-8')).get('definitions', {}))
    for method, keys in REQUESTS.items():
        checked += 1
        if method not in client:
            findings.append({'kind': 'request_missing', 'method': method}); continue
        reference = client[method]
        declared = _properties(_load(schema_dir, definitions, reference), definitions) if reference else set()
        missing = [key for key in keys if key not in declared]
        if missing:
            findings.append({'kind': 'param_missing', 'method': method, 'params': missing})
    for name, keys in RESPONSES.items():
        checked += 1
        schema = _load(schema_dir, definitions, name)
        if schema is None and name == 'Model':
            schema = (_load(schema_dir, definitions, 'ModelListResponse') or {}).get('definitions', {}).get('Model')
        declared = _properties(schema, definitions)
        missing = [key for key in keys if key not in declared]
        if schema is None or missing:
            findings.append({'kind': 'response_field_missing', 'type': name, 'fields': missing or keys})
    notifications = _methods(json.loads((schema_dir / 'ServerNotification.json').read_text(encoding='utf-8')))
    for method in NOTIFICATIONS:
        checked += 1
        if method not in notifications:
            findings.append({'kind': 'notification_missing', 'method': method})
    server = _methods(json.loads((schema_dir / 'ServerRequest.json').read_text(encoding='utf-8')))
    unhandled = sorted(m for m in server if m and m not in SERVER_REQUESTS_HANDLED)
    for method in SERVER_REQUESTS_HANDLED:
        checked += 1
        if method not in server:
            findings.append({'kind': 'server_request_retired', 'method': method, 'severity': 'info'})
    blocking = [f for f in findings if f.get('severity') != 'info']
    return {'result': 'PASS' if not blocking else 'FAIL', 'checked': checked, 'findings': findings,
            # Answered with a JSON-RPC error by CodexProvider._server_request, so they never stall a turn.
            'server_requests_answered_with_error': unhandled}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--codex', required=True, help='Path to the codex executable under test')
    parser.add_argument('--output', help='Write the JSON receipt here')
    args = parser.parse_args()
    codex = Path(args.codex).resolve()
    if not codex.is_file():
        print(json.dumps({'result': 'BLOCKED', 'reason': 'codex executable not found', 'codex': str(codex)}))
        return 2
    version = subprocess.run([str(codex), '--version'], capture_output=True, text=True, timeout=30).stdout.strip()
    home = Path(tempfile.mkdtemp(prefix='axx-contract-home-', dir=str(Path.home())))
    out = Path(tempfile.mkdtemp(prefix='axx-contract-schema-'))
    try:
        env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ('TOKEN', 'API_KEY', 'SECRET', 'PASSWORD'))}
        env['CODEX_HOME'] = str(home)
        # AX Connect declares capabilities.experimentalApi, so experimental fields (dynamicTools, environments)
        # are part of the contract it negotiates.
        generated = subprocess.run([str(codex), 'app-server', 'generate-json-schema', '--out', str(out), '--experimental'],
                                   capture_output=True, text=True, timeout=120, env=env)
        if generated.returncode != 0 or not (out / 'ClientRequest.json').is_file():
            receipt = {'result': 'FAIL', 'reason': 'generate-json-schema failed', 'codex_version': version,
                       'stderr_tail': generated.stderr[-600:]}
        else:
            bundle = out / 'codex_app_server_protocol.schemas.json'
            receipt = {'codex_version': version, 'codex_sha256': hashlib.sha256(codex.read_bytes()).hexdigest(),
                       'schema_sha256': hashlib.sha256(bundle.read_bytes()).hexdigest() if bundle.is_file() else None,
                       **check(out)}
    finally:
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(out, ignore_errors=True)
    receipt['level'] = 'CONTRACT (schema of the real binary; no login, no inference)'
    text = json.dumps(receipt, indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
