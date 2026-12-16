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

import psutil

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
    parser.add_argument('--user-data', action='store_true',
                        help='Use the real LOCALAPPDATA profile instead of an isolated temporary data directory.')
    args = parser.parse_args()

    if not args.executable.is_file():
        print(json.dumps({'result': 'FAIL', 'error': f'Executable not found: {args.executable}'}))
        return 1

    import atexit
    from backend.workspaces.coordination import OperationLock
    try:
        probe_lock = OperationLock(ROOT, 'acceptance', revision=None)
        probe_lock.acquire()
    except Exception as exc:
        print(json.dumps({'result': 'BLOCKED', 'error': str(exc)}))
        return 2
    atexit.register(probe_lock.release)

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
        isolated_local = Path(tmp) / 'localappdata'
        isolated_local.mkdir()
        previous_local = os.environ.get('LOCALAPPDATA')
        if not args.user_data:
            os.environ['LOCALAPPDATA'] = str(isolated_local)
        receipt['data_scope'] = 'user-profile' if args.user_data else 'isolated-temp-profile'
        launched = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            instance = launched['status']

            # Basic status
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')

            # List existing Spaces
            listing = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            existing = listing.get('spaces') or []
            receipt['existing_spaces_count'] = len(existing)
            owners = {s.get('owner_act_id') for s in existing if s.get('owner_act_id')}
            receipt['existing_distinct_owner_acts'] = len(owners)
            receipt['spaces_types_available'] = sorted(
                t for t, cap in ((listing.get('capabilities') or {}).get('types') or {}).items()
                if cap.get('status') == 'AVAILABLE')

            # Create a LIGHT Space
            body = {'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'idempotency_key': run_id}
            created = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', body, timeout=15.0)
            space = created.get('space') or {}
            sid = space.get('space_id')
            revision = space.get('revision')
            receipt['created_space_id'] = sid
            receipt['created_space_type'] = space.get('space_type')

            # Verify it appears in listing
            listing2 = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            found = any(s.get('space_id') == sid for s in (listing2.get('spaces') or []))
            receipt['space_listed_after_create'] = found

            # Get detail (detail wraps the space record under 'space')
            detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
            detail_space = detail.get('space') or {}
            receipt['space_detail_retrieved'] = bool(detail_space.get('space_id') == sid)

            # Create a second LIGHT space for handoff and a team space
            second = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'SCOUT', 'space_type': 'LIGHT', 'idempotency_key': run_id + '-scout',
            }, timeout=15.0)
            sid_b = (second.get('space') or {}).get('space_id')
            team = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'ATLAS', 'space_type': 'LIGHT',
                'member_act_ids': ['ATLAS', 'SENTINEL'],
                'team_id': 'omega4-team-' + run_id,
                'display_name': 'OMEGA4 Team Probe',
                'idempotency_key': run_id + '-team',
            }, timeout=15.0)
            team_space = team.get('space') or {}
            receipt['team_space_created'] = (
                team_space.get('team_id') == 'omega4-team-' + run_id
                and set(team_space.get('member_act_ids') or []) == {'ATLAS', 'SENTINEL'}
            )

            # Resource intake, isolated preparation and verified handoff
            project = Path(tmp) / 'omega4-project'
            project.mkdir()
            (project / 'readme.txt').write_text('omega4 installed probe\n', encoding='utf-8')
            (project / '.env').write_text('OMEGA4_PROBE_SECRET=excluded\n', encoding='utf-8')
            intake = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/resources',
                                {'path': str(project)}, timeout=15.0)
            resource = intake.get('resource') or {}
            intake_space = intake.get('space') or {}
            receipt['resource_intake_ok'] = bool(resource.get('resource_id'))
            prepared = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/prepare-resource',
                                  {'resource_id': resource.get('resource_id'), 'revision': intake_space.get('revision')},
                                  timeout=15.0)
            prepared_resource = prepared.get('resource') or {}
            prepared_space = prepared.get('space') or {}
            prepared_path = Path(prepared_resource.get('path', ''))
            receipt['resource_prepare_ok'] = bool(
                prepared_resource.get('prepared') and prepared_path.is_dir()
                and (prepared_path / 'readme.txt').is_file()
                and not (prepared_path / '.env').exists()
            )
            handoff = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/handoff', {
                'resource_id': prepared_resource.get('resource_id'),
                'revision': prepared_space.get('revision'),
                'target_space_id': sid_b,
            }, timeout=15.0)
            copied = handoff.get('resource') or {}
            copied_path = Path(copied.get('path', ''))
            receipt['handoff_verified_ok'] = bool(
                copied.get('verified_sha256') == resource.get('sha256')
                and copied_path.is_dir()
                and (copied_path / 'readme.txt').is_file()
                and not (copied_path / '.env').exists()
            )

            # Lifecycle: suspend (hibernate) then resume; revision is optimistic concurrency
            fresh = (_http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0).get('space') or {}).get('revision', revision)
            lifecycle = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle',
                                   {'state': 'SUSPENDED', 'revision': fresh}, timeout=15.0)
            suspended = lifecycle.get('space') or {}
            receipt['hibernate_ok'] = suspended.get('lifecycle_state') == 'SUSPENDED'
            revision = suspended.get('revision', fresh)

            lifecycle2 = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle',
                                    {'state': 'READY', 'revision': revision}, timeout=15.0)
            resumed = lifecycle2.get('space') or {}
            receipt['resume_ok'] = resumed.get('lifecycle_state') == 'READY'
            revision = resumed.get('revision', revision)

            # Clean up: archive all created spaces (terminal state, preserves audit trail)
            archived_ids = []
            for cleanup_sid in (sid, sid_b, team_space.get('space_id')):
                if not cleanup_sid:
                    continue
                current = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{cleanup_sid}', timeout=15.0)
                rev = (current.get('space') or {}).get('revision')
                archived = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{cleanup_sid}/lifecycle',
                                      {'state': 'ARCHIVED', 'revision': rev}, timeout=15.0)
                if (archived.get('space') or {}).get('lifecycle_state') == 'ARCHIVED':
                    archived_ids.append(cleanup_sid)
            receipt['deleted'] = len(archived_ids) == 3

            receipt['result'] = 'PASS' if all((
                bool(sid) and len(sid) == 32,
                found,
                receipt['space_detail_retrieved'],
                receipt['team_space_created'],
                receipt['resource_intake_ok'],
                receipt['resource_prepare_ok'],
                receipt['handoff_verified_ok'],
                receipt['hibernate_ok'],
                receipt['resume_ok'],
                receipt['deleted'],
                receipt['existing_distinct_owner_acts'] >= 12,
            )) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            if launched is not None:
                _stop_installed_axx()
                try:
                    session_pid = int((launched.get('session') or {}).get('pid'))
                    proc = psutil.Process(session_pid)
                    if (proc.name().lower() == 'axx.exe'
                            and Path(proc.exe()).resolve() == args.executable.resolve()):
                        children = proc.children(recursive=True)
                        for child in children:
                            child.terminate()
                        proc.terminate()
                        psutil.wait_procs([*children, proc], timeout=5)
                except (psutil.Error, ValueError, TypeError):
                    pass
            session_file.unlink(missing_ok=True)
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output)}))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
