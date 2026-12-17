"""Installed-binary Spaces and background-workspace probe for PROJECT OMEGA IV.

Launches the installed Axx.exe with an isolated profile, opens an owner
session, exercises the /axx-api/workspaces/v1 endpoints in a bounded,
non-destructive way, stops the process, relaunches it against the same
isolated profile to verify persistence across a real restart, and writes a
receipt consumed by scripts/run-omega-v4.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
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


def _http_error(port: int, token: str | None, method: str, path: str,
                body: dict | None = None, timeout: float = 15.0) -> dict:
    """Return the HTTP status and parsed body for an expected rejected call."""
    url = f'http://127.0.0.1:{port}{path}'
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Host': f'127.0.0.1:{port}'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = raw[:500]
            return {'status': resp.status, 'body': parsed}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw[:500]
        return {'status': exc.code, 'body': parsed}


def _wait_no_axx(timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any((p.info.get('name') or '').lower() == 'axx.exe' for p in psutil.process_iter(['name'])):
            return True
        time.sleep(0.25)
    return False


def _stop_axx_and_wait(proc_info, exe: Path) -> None:
    _stop_installed_axx()
    if proc_info is not None:
        try:
            session_pid = int((proc_info.get('session') or {}).get('pid'))
            proc = psutil.Process(session_pid)
            if proc.name().lower() == 'axx.exe' and Path(proc.exe()).resolve() == exe.resolve():
                children = proc.children(recursive=True)
                for child in children:
                    child.terminate()
                proc.terminate()
                psutil.wait_procs([*children, proc], timeout=5)
        except (psutil.Error, ValueError, TypeError):
            pass
    _wait_no_axx()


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
    timings: dict[str, float] = {}
    receipt = {
        'result': 'PENDING',
        'run_id': run_id,
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'scope': 'installed binary Spaces and background-workspace HTTP API probe with real process restart',
        'probe_version': 2,
    }

    def timed(label: str, fn):
        started = time.perf_counter()
        value = fn()
        timings[label] = round((time.perf_counter() - started) * 1000, 2)
        return value

    with tempfile.TemporaryDirectory() as tmp:
        session_file = Path(tmp) / 'axx-owner-session.json'
        session_file2 = Path(tmp) / 'axx-owner-session-restart.json'
        isolated_local = Path(tmp) / 'localappdata'
        isolated_local.mkdir()
        previous_local = os.environ.get('LOCALAPPDATA')
        if not args.user_data:
            os.environ['LOCALAPPDATA'] = str(isolated_local)
        receipt['data_scope'] = 'user-profile' if args.user_data else 'isolated-temp-profile'
        launched = None
        launched2 = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')

            # Unauthenticated access must be rejected.
            unauth = _http_error(port, None, 'GET', '/axx-api/workspaces/v1/spaces', timeout=10.0)
            receipt['unauthenticated_status'] = unauth['status']
            receipt['unauthenticated_rejected'] = unauth['status'] == 401

            # List existing Spaces (12 seeded personal Spaces, one per Act).
            listing = timed('list_ms', lambda: _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0))
            existing = listing.get('spaces') or []
            receipt['existing_spaces_count'] = len(existing)
            owners = {s.get('owner_act_id') for s in existing if s.get('owner_act_id')}
            receipt['existing_distinct_owner_acts'] = len(owners)
            seeded_ids = {s.get('space_id') for s in existing
                          if s.get('display_name') == s.get('owner_act_id') and s.get('space_type') == 'LIGHT'}
            receipt['spaces_types_available'] = sorted(
                t for t, cap in ((listing.get('capabilities') or {}).get('types') or {}).items()
                if cap.get('status') == 'AVAILABLE')

            # Create a LIGHT Space and verify idempotent re-creation.
            body = {'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'idempotency_key': run_id}
            created = timed('create_ms', lambda: _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', body, timeout=15.0))
            space = created.get('space') or {}
            sid = space.get('space_id')
            revision = space.get('revision')
            receipt['created_space_id'] = sid
            receipt['created_space_type'] = space.get('space_type')
            repeat = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', body, timeout=15.0)
            repeat_sid = (repeat.get('space') or {}).get('space_id')
            listing_after_repeat = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            receipt['dedup_same_id'] = bool(sid and repeat_sid == sid)
            receipt['dedup_listing_count'] = len(listing_after_repeat.get('spaces') or [])
            receipt['dedup_ok'] = bool(receipt['dedup_same_id']
                                       and receipt['dedup_listing_count'] == len(existing) + 1)

            # Verify it appears in listing.
            listing2 = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            found = any(s.get('space_id') == sid for s in (listing2.get('spaces') or []))
            receipt['space_listed_after_create'] = found

            # Get detail (detail wraps the space record under 'space').
            detail = timed('detail_ms', lambda: _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0))
            detail_space = detail.get('space') or {}
            receipt['space_detail_retrieved'] = bool(detail_space.get('space_id') == sid)

            # Invalid space IDs and stale revisions are rejected.
            invalid = _http_error(port, token, 'GET', '/axx-api/workspaces/v1/spaces/not-a-space-id', timeout=10.0)
            receipt['invalid_space_id_status'] = invalid['status']
            receipt['invalid_space_id_rejected'] = 400 <= invalid['status'] < 500
            stale = _http_error(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle',
                                {'state': 'SUSPENDED', 'revision': int(revision) + 99}, timeout=10.0)
            receipt['stale_revision_status'] = stale['status']
            receipt['stale_revision_rejected'] = 400 <= stale['status'] < 500

            # Create a second LIGHT space for handoff and a Team Space.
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
            receipt['team_space_id'] = team_space.get('space_id')

            # Resource intake, isolated preparation and verified handoff.
            project = Path(tmp) / 'omega4-project'
            project.mkdir()
            (project / 'readme.txt').write_text('omega4 installed probe\n', encoding='utf-8')
            (project / '.env').write_text('OMEGA4_PROBE_SECRET=excluded\n', encoding='utf-8')

            def _intake_prepare_handoff():
                intake = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/resources',
                                    {'path': str(project)}, timeout=15.0)
                resource = intake.get('resource') or {}
                intake_space = intake.get('space') or {}
                prepared = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/prepare-resource',
                                      {'resource_id': resource.get('resource_id'), 'revision': intake_space.get('revision')},
                                      timeout=15.0)
                prepared_resource = prepared.get('resource') or {}
                prepared_space = prepared.get('space') or {}
                handoff = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/handoff', {
                    'resource_id': prepared_resource.get('resource_id'),
                    'revision': prepared_space.get('revision'),
                    'target_space_id': sid_b,
                }, timeout=15.0)
                return intake, resource, prepared_resource, handoff

            intake, resource, prepared_resource, handoff = timed('intake_prepare_handoff_ms', _intake_prepare_handoff)
            prepared_path = Path(prepared_resource.get('path', ''))
            copied_path = Path((handoff.get('resource') or {}).get('path', ''))
            receipt['resource_intake_ok'] = bool(resource.get('resource_id'))
            receipt['resource_prepare_ok'] = bool(
                prepared_resource.get('prepared') and prepared_path.is_dir()
                and (prepared_path / 'readme.txt').is_file()
                and not (prepared_path / '.env').exists()
            )
            receipt['handoff_verified_ok'] = bool(
                (handoff.get('resource') or {}).get('verified_sha256') == resource.get('sha256')
                and copied_path.is_dir()
                and (copied_path / 'readme.txt').is_file()
                and not (copied_path / '.env').exists()
            )
            receipt['originals_preserved_ok'] = bool(
                (project / 'readme.txt').read_text(encoding='utf-8') == 'omega4 installed probe\n'
                and (project / '.env').read_text(encoding='utf-8') == 'OMEGA4_PROBE_SECRET=excluded\n'
            )

            # Background workspace ResourceLease exclusivity and stale fencing rejection.
            lease_key = 'omega4-probe-window-' + run_id
            lease_a = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'lease-' + run_id + '-1', 'owner_run_id': 'run-a-' + run_id,
                'resource_type': 'window', 'resource_key': lease_key, 'ttl_ms': 60000,
            }, timeout=10.0)['lease']
            conflict = _http_error(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'lease-' + run_id + '-2', 'owner_run_id': 'run-b-' + run_id,
                'resource_type': 'window', 'resource_key': lease_key, 'ttl_ms': 60000,
            }, timeout=10.0)
            receipt['lease_exclusive_conflict_status'] = conflict['status']
            receipt['lease_exclusive_conflict_body'] = str(conflict.get('body'))[:300]
            receipt['lease_exclusive_conflict_rejected'] = bool(conflict['status'] >= 400)
            _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/release',
                       {'lease_id': lease_a['lease_id']}, timeout=10.0)
            lease_b = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'lease-' + run_id + '-3', 'owner_run_id': 'run-c-' + run_id,
                'resource_type': 'window', 'resource_key': lease_key, 'ttl_ms': 60000,
            }, timeout=10.0)['lease']
            receipt['fencing_token_monotonic'] = bool(
                lease_b['fencing_token'] > lease_a['fencing_token'] and lease_a['fencing_token'] >= 1)
            flags = _http_json(port, token, 'GET', '/axx-api/agents/v1/flags', timeout=10.0).get('flags') or []
            background_flag = next((f for f in flags if f.get('flag_id') == 'computer_background_v1'), None)
            receipt['background_flag_initial_enabled'] = bool(background_flag and background_flag.get('enabled'))
            bg_revision = int(background_flag.get('revision', 0)) if background_flag else None
            toggled_background_flag = False
            try:
                if background_flag and not background_flag.get('enabled') and not args.user_data:
                    enabled_flag = _http_json(port, token, 'POST', '/axx-api/agents/v1/flags/set', {
                        'flag_id': 'computer_background_v1', 'enabled': True,
                        'expected_revision': bg_revision, 'actor': 'owner',
                        'reason': 'OMEGA IV isolated installed probe',
                        'gate_receipt_ref': 'omega4-installed-probe',
                    }, timeout=10.0)['flag']
                    bg_revision = int(enabled_flag['revision'])
                    toggled_background_flag = True
                receipt['background_flag_enabled_for_probe'] = bool(background_flag and background_flag.get('enabled')) or toggled_background_flag
                stale_act = _http_error(port, token, 'POST', '/axx-api/workspaces/v1/uia/act', {
                    'owner_run_id': lease_a['owner_run_id'], 'fencing_token': lease_a['fencing_token'],
                    'leased_window_key': lease_key,
                    'live_window_info': {'hwnd': 1, 'pid': 1, 'process_start_ms': 1, 'class_name': 'Probe'},
                    'uia_pattern': 'InvokePattern', 'control_id': 'probe',
                }, timeout=10.0)
                receipt['stale_fencing_status'] = stale_act['status']
                receipt['stale_fencing_body'] = str(stale_act.get('body'))[:300]
                stale_body = str(stale_act.get('body')).lower()
                receipt['stale_fencing_rejected'] = bool(
                    400 <= stale_act['status'] < 500
                    and 'feature_disabled' not in stale_body)
                no_fallback = _http_error(port, token, 'POST', '/axx-api/workspaces/v1/uia/act', {
                    'owner_run_id': lease_b['owner_run_id'], 'fencing_token': lease_b['fencing_token'],
                    'leased_window_key': lease_key,
                    'live_window_info': {'hwnd': 1, 'pid': 1, 'process_start_ms': 1, 'class_name': 'Probe'},
                    'uia_pattern': 'InvokePattern', 'control_id': 'probe',
                    'attempted_silent_sendinput_fallback': True,
                }, timeout=10.0)
                receipt['silent_sendinput_fallback_status'] = no_fallback['status']
                receipt['silent_sendinput_fallback_body'] = str(no_fallback.get('body'))[:300]
                fallback_body = str(no_fallback.get('body')).lower()
                receipt['silent_sendinput_fallback_rejected'] = bool(
                    400 <= no_fallback['status'] < 500
                    and 'feature_disabled' not in fallback_body)
            finally:
                if toggled_background_flag:
                    try:
                        _http_json(port, token, 'POST', '/axx-api/agents/v1/flags/set', {
                            'flag_id': 'computer_background_v1', 'enabled': False,
                            'expected_revision': bg_revision, 'actor': 'owner',
                            'reason': 'restore default after OMEGA IV isolated probe',
                        }, timeout=10.0)
                        receipt['background_flag_restored_default'] = True
                    except Exception as exc:
                        receipt['background_flag_restored_default'] = False
                        receipt['background_flag_restore_error'] = str(exc)[:200]
                _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/release',
                           {'lease_id': lease_b['lease_id']}, timeout=10.0)

            # Lifecycle: suspend (hibernate) before the restart; resume after it.
            fresh = (_http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0).get('space') or {}).get('revision', revision)
            lifecycle = timed('hibernate_ms', lambda: _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle',
                               {'state': 'SUSPENDED', 'revision': fresh}, timeout=15.0))
            suspended = lifecycle.get('space') or {}
            receipt['hibernate_ok'] = suspended.get('lifecycle_state') == 'SUSPENDED'
            receipt['suspended_revision'] = suspended.get('revision')

            # Real restart: stop the installed process and relaunch against the same isolated profile.
            instance_before = receipt['instance_id']
            _stop_axx_and_wait(launched, args.executable)
            launched = None
            restart_started = time.perf_counter()
            launched2 = _launch_installed_axx(args.executable, session_file2, timeout_s=args.timeout)
            timings['restart_ready_ms'] = round((time.perf_counter() - restart_started) * 1000, 2)
            port2 = int(launched2['session']['port'])
            token2 = str(launched2['session']['token'])
            status2 = _http_json(port2, token2, 'GET', '/axx-api/status', timeout=10.0)
            receipt['instance_id_after_restart'] = status2.get('instance_id')
            receipt['restart_new_instance'] = bool(status2.get('instance_id') != instance_before)
            listing3 = _http_json(port2, token2, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            spaces3 = listing3.get('spaces') or []
            persisted = next((s for s in spaces3 if s.get('space_id') == sid), None)
            receipt['spaces_after_restart'] = len(spaces3)
            receipt['space_persisted_after_restart'] = persisted is not None
            receipt['suspended_state_persisted'] = bool(
                persisted is not None and persisted.get('lifecycle_state') == 'SUSPENDED')
            detail_after = _http_json(port2, token2, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
            detail_space_after = detail_after.get('space') or {}
            resources_after = detail_after.get('resources') or []
            receipt['resources_persisted_after_restart'] = bool(
                any(r.get('resource_id') == resource.get('resource_id') for r in resources_after))
            receipt['persistence_restart_ok'] = bool(
                receipt['restart_new_instance'] and receipt['space_persisted_after_restart']
                and receipt['suspended_state_persisted'] and receipt['resources_persisted_after_restart'])
            revision_after = detail_space_after.get('revision', receipt.get('suspended_revision'))
            lifecycle2 = timed('resume_ms', lambda: _http_json(port2, token2, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/lifecycle',
                               {'state': 'READY', 'revision': revision_after}, timeout=15.0))
            resumed = lifecycle2.get('space') or {}
            receipt['resume_ok'] = resumed.get('lifecycle_state') == 'READY'
            receipt['resume_after_restart_ok'] = bool(receipt['resume_ok'] and receipt['restart_new_instance'])

            # Clean up: archive all created spaces (terminal state, preserves audit trail).
            archived_ids = []
            for cleanup_sid in (sid, sid_b, team_space.get('space_id')):
                if not cleanup_sid:
                    continue
                current = _http_json(port2, token2, 'GET', f'/axx-api/workspaces/v1/spaces/{cleanup_sid}', timeout=15.0)
                rev = (current.get('space') or {}).get('revision')
                archived = _http_json(port2, token2, 'POST', f'/axx-api/workspaces/v1/spaces/{cleanup_sid}/lifecycle',
                                      {'state': 'ARCHIVED', 'revision': rev}, timeout=15.0)
                if (archived.get('space') or {}).get('lifecycle_state') == 'ARCHIVED':
                    archived_ids.append(cleanup_sid)
            receipt['archived_count'] = len(archived_ids)
            receipt['deleted'] = len(archived_ids) == 3

            # A fresh process must still contain every originally seeded personal Space.
            listing4 = _http_json(port2, token2, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            after_ids = {s.get('space_id') for s in (listing4.get('spaces') or [])}
            receipt['seeded_spaces_count'] = len(seeded_ids)
            receipt['seeded_spaces_persisted_after_restart'] = len(seeded_ids & after_ids)
            receipt['seeded_spaces_after_restart_ok'] = len(seeded_ids) == 12 and seeded_ids <= after_ids
            receipt['lifecycle_hibernate_resume_ok'] = bool(receipt['hibernate_ok'] and receipt['resume_ok'])

            required = (
                bool(sid) and len(sid) == 32,
                found,
                receipt['space_detail_retrieved'],
                receipt['dedup_ok'],
                receipt['team_space_created'],
                receipt['resource_intake_ok'],
                receipt['resource_prepare_ok'],
                receipt['handoff_verified_ok'],
                receipt['originals_preserved_ok'],
                receipt['hibernate_ok'],
                receipt['resume_ok'],
                receipt['persistence_restart_ok'],
                receipt['lease_exclusive_conflict_rejected'],
                receipt['fencing_token_monotonic'],
                receipt['stale_fencing_rejected'],
                receipt['silent_sendinput_fallback_rejected'],
                receipt['unauthenticated_rejected'],
                receipt['invalid_space_id_rejected'],
                receipt['stale_revision_rejected'],
                receipt['deleted'],
                receipt['seeded_spaces_after_restart_ok'],
                receipt['existing_distinct_owner_acts'] >= 12,
            )
            receipt['result'] = 'PASS' if all(required) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            if launched is not None:
                _stop_axx_and_wait(launched, args.executable)
            if launched2 is not None:
                _stop_axx_and_wait(launched2, args.executable)
            session_file.unlink(missing_ok=True)
            session_file2.unlink(missing_ok=True)
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local

    receipt['latency_ms'] = timings
    receipt['total_probe_ms'] = round(sum(timings.values()), 2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'restart_ok': receipt.get('persistence_restart_ok'),
                      'fencing_ok': receipt.get('stale_fencing_rejected'),
                      'dedup_ok': receipt.get('dedup_ok')}))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
