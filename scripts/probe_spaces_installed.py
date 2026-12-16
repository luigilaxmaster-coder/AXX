"""Minimal installed-binary Spaces probe for PROJECT OMEGA IV.

Launches the installed Axx.exe, opens an owner session, and exercises the
/axx-api/workspaces/v1/spaces endpoints in a bounded, non-destructive way.
Generates a receipt that can be consumed by scripts/run-omega-v4.py as
installed-binary evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_omega_v3 import _http_json, _launch_installed_axx, _stop_installed_axx


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=60.0)
    args = parser.parse_args()

    if not args.executable.is_file():
        print(json.dumps({'result': 'FAIL', 'error': f'Executable not found: {args.executable}'}))
        return 1

    exe_sha = _sha256_file(args.executable)
    run_id = f'omega4-installed-{exe_sha[:16]}-{int(time.time())}'
    receipt = {
        'result': 'PENDING',
        'run_id': run_id,
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'scope': 'installed binary Spaces HTTP API probe',
    }

    with tempfile.TemporaryDirectory() as tmp:
        session_file = Path(tmp) / 'axx-owner-session.json'
        launched = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            instance = launched['status']

            # Basic status
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = status.get('version')
            receipt['instance_id'] = status.get('instance_id')

            # List existing Spaces
            listing = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            existing = listing.get('spaces') or []
            receipt['existing_spaces_count'] = len(existing)

            # Create a LIGHT Space
            body = {'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'idempotency_key': run_id}
            created = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', body, timeout=15.0)
            space = created.get('space') or {}
            sid = space.get('space_id')
            receipt['created_space_id'] = sid
            receipt['created_space_type'] = space.get('space_type')

            # Verify it appears in listing
            listing2 = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            found = any(s.get('space_id') == sid for s in (listing2.get('spaces') or []))
            receipt['space_listed_after_create'] = found

            # Get detail
            detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
            receipt['space_detail_retrieved'] = bool(detail.get('space_id') == sid)

            # Lifecycle: hibernate then resume (bounded)
            lifecycle = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle', {'action': 'hibernate'}, timeout=15.0)
            receipt['hibernate_ok'] = lifecycle.get('space', {}).get('state') == 'hibernating'

            lifecycle2 = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle', {'action': 'resume'}, timeout=15.0)
            receipt['resume_ok'] = lifecycle2.get('space', {}).get('state') in ('idle', 'active', 'resumed')

            # Clean up: delete the created space
            _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle', {'action': 'delete'}, timeout=15.0)
            receipt['deleted'] = True

            receipt['result'] = 'PASS' if all((
                sid and len(sid) == 32,
                found,
                receipt['space_detail_retrieved'],
                receipt['hibernate_ok'],
                receipt['resume_ok'],
                receipt['deleted'],
            )) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            if launched is not None:
                _stop_installed_axx()
            session_file.unlink(missing_ok=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output)}))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
