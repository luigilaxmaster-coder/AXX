"""Real Ollama Cloud missions inside the installed Axx.exe Spaces engine.

Runs against an isolated temporary profile. The owner's existing Ollama Cloud
credential is decrypted in memory from the real DPAPI vault and injected only
into the child process environment under a new opaque variable name; no
credential is copied to the isolated profile or written to the receipt.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
import shutil
import sqlite3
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


def _find_run(detail: dict, mission_id: str) -> dict | None:
    for row in detail.get('missions') or []:
        if row.get('mission_id') == mission_id:
            return row
    return None


def _poll_mission(port: int, token: str, sid: str, mission_id: str, *, until: set[str],
                  timeout: float) -> tuple[dict | None, float]:
    started = time.perf_counter()
    deadline = started + timeout
    last = None
    while time.monotonic() < deadline:
        detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
        row = _find_run(detail, mission_id)
        last = row
        if row and str(row.get('status', '')).upper() in until:
            return row, round((time.perf_counter() - started) * 1000, 2)
        time.sleep(0.25)
    return last, round((time.perf_counter() - started) * 1000, 2)


def _mission_rows(db_path: Path, mission_id: str) -> dict:
    result = {'mission': None, 'events': []}
    if not db_path.is_file():
        return result
    try:
        with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute('SELECT mission_id,status,instruction,created_at,finished_at FROM autonomous_missions '
                              'WHERE mission_id=?', (mission_id,)).fetchone()
            if row:
                result['mission'] = dict(row)
            result['events'] = [dict(r) for r in con.execute(
                'SELECT seq,act_id,event_type,provider,model_id,input_tokens,output_tokens,estimated_usd,'
                'latency_ms,provenance,verification_status,ts_utc FROM autonomous_mission_events '
                'WHERE mission_id=? ORDER BY seq', (mission_id,))]
    except sqlite3.Error as exc:
        result['error'] = str(exc)[:200]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--real-config', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json')
    parser.add_argument('--provider-name', default='AXX Ultra Geometry')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--cancel-timeout', type=float, default=90.0)
    parser.add_argument('--mission-timeout', type=float, default=150.0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error(f'Executable not found: {args.executable}')
    if not args.real_config.is_file():
        parser.error(f'Real providers config not found: {args.real_config}')

    from backend.inference.vault import CredentialVault

    real_config = json.loads(args.real_config.read_text(encoding='utf-8-sig'))
    matches = [p for p in real_config.get('providers', [])
               if p.get('name') == args.provider_name and p.get('kind') == 'ollama_cloud'
               and p.get('enabled') is True and p.get('api_key_env')]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud profile with credential reference is required')
    original = matches[0]
    try:
        secret = CredentialVault(args.real_config).api_key(original)
    except Exception as exc:
        parser.error(f'Unable to use owner credential in memory: {type(exc).__name__}')
    env_name = 'AXX_API_UNITY_PROBE'
    alias = 'axx11-unity-probe'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = alias
    probe_entry['api_key_env'] = env_name
    probe_entry['enabled'] = True
    probe_config = {k: v for k, v in real_config.items() if k != 'providers'}
    probe_config['allow_paid'] = False
    probe_config['providers'] = [probe_entry]

    import atexit
    from backend.workspaces.coordination import OperationLock
    try:
        lock = OperationLock(ROOT, 'acceptance', revision=None)
        lock.acquire()
    except Exception as exc:
        print(json.dumps({'result': 'BLOCKED', 'error': str(exc)}))
        return 2
    atexit.register(lock.release)

    exe_sha = _sha256_file(args.executable)
    receipt = {
        'kind': 'SPACES_INSTALLED_MISSIONS_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'provider_config': {
            'alias': alias,
            'kind': 'ollama_cloud',
            'configured_model': probe_entry.get('model'),
            'real_provider_source': args.provider_name,
            'credential_injected_via_env': True,
            'secret_recorded': False,
        },
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        app_dir = isolated_local / 'Axx'
        app_dir.mkdir(parents=True)
        (app_dir / 'providers.json').write_text(json.dumps(probe_config, indent=2, ensure_ascii=False), encoding='utf-8')
        session_file = temp / 'axx-owner-session.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_secret = os.environ.get(env_name)
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ[env_name] = secret
        launched = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')
            listing = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/spaces', timeout=15.0)
            receipt['existing_spaces_count'] = len(listing.get('spaces') or [])

            # A) Cancellation of a real running Spaces mission immediately after dispatch.
            run_id = f'installed-missions-{exe_sha[:16]}-{int(time.time())}'
            space_cancel = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'display_name': 'OMEGA4 cancel probe',
                'idempotency_key': run_id + '-cancel'}, timeout=15.0)['space']
            sid_cancel = space_cancel['space_id']
            dispatch = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid_cancel}/run', {
                'instruction': 'Elabora un informe exhaustivo de ingeniería de software en informe.md con doce secciones y '
                               'detalla cada sección antes de terminar.',
                'revision': space_cancel['revision'], 'provider': 'ollama_cloud'}, timeout=30.0)
            mid_cancel = dispatch['mission']['mission_id']
            cancel_req_started = time.perf_counter()
            control = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid_cancel}/run-control',
                                 {'mission_id': mid_cancel, 'action': 'cancel'}, timeout=15.0)
            cancel_row, cancel_poll_ms = _poll_mission(port, token, sid_cancel, mid_cancel,
                                                       until={'CANCELLED', 'COMPLETED', 'FAILED', 'BLOCKED', 'BLOCKED_PROVIDER_QUOTA'},
                                                       timeout=args.cancel_timeout)
            cancel_total_ms = round((time.perf_counter() - cancel_req_started) * 1000, 2)
            cancel_status = str((cancel_row or {}).get('status', '')).upper()
            receipt['cancel_probe'] = {
                'space_id': sid_cancel,
                'mission_id': mid_cancel,
                'dispatch_mission_status': dispatch['mission'].get('status'),
                'control_response': control,
                'final_status': cancel_status,
                'control_request_observed': (cancel_row or {}).get('control_request'),
                'cancel_total_ms': cancel_total_ms,
                'cancel_poll_ms': cancel_poll_ms,
                'cancel_ok': bool(cancel_status == 'CANCELLED'
                                  and (cancel_row or {}).get('control_request') == 'cancel'
                                  and (control.get('receipt') or {}).get('cancelled') is True),
            }

            # B) A simple real mission completes using only the configured global cloud provider.
            space_ok = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'display_name': 'OMEGA4 global config probe',
                'idempotency_key': run_id + '-global'}, timeout=15.0)['space']
            sid_ok = space_ok['space_id']
            dispatch_ok = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid_ok}/run', {
                'instruction': 'Responde en una sola línea con el texto exacto: AXX_UNITY_SPACE_GLOBAL_OK',
                'revision': space_ok['revision'], 'provider': 'ollama_cloud'}, timeout=30.0)
            mid_ok = dispatch_ok['mission']['mission_id']
            mission_started = time.perf_counter()
            ok_row, ok_poll_ms = _poll_mission(port, token, sid_ok, mid_ok,
                                               until={'COMPLETED', 'FAILED', 'CANCELLED', 'BLOCKED', 'BLOCKED_PROVIDER_QUOTA'},
                                               timeout=args.mission_timeout)
            ok_status = str((ok_row or {}).get('status', '')).upper()
            receipt['global_config_probe'] = {
                'space_id': sid_ok,
                'mission_id': mid_ok,
                'final_status': ok_status,
                'poll_ms': ok_poll_ms,
                'total_ms': round((time.perf_counter() - mission_started) * 1000, 2),
            }
            time.sleep(0.5)
            _stop_axx_and_wait(launched, args.executable)
            launched = None
            db_path = app_dir / 'state.db'
            cancel_db = _mission_rows(db_path, mid_cancel)
            ok_db = _mission_rows(db_path, mid_ok)
            # Keep only non-sensitive mission telemetry in the receipt.
            receipt['cancel_probe']['db_status'] = (cancel_db.get('mission') or {}).get('status')
            receipt['cancel_probe']['event_types'] = [e.get('event_type') for e in cancel_db.get('events', [])]
            receipt['cancel_probe']['model_calls'] = sum(1 for e in cancel_db.get('events', [])
                                                         if e.get('event_type') == 'act.model_called')
            receipt['cancel_probe']['estimated_usd'] = round(sum(float(e.get('estimated_usd') or 0.0)
                                                                  for e in cancel_db.get('events', [])), 6)
            model_events = [e for e in ok_db.get('events', []) if e.get('event_type') == 'act.model_called']
            receipt['global_config_probe']['db_status'] = (ok_db.get('mission') or {}).get('status')
            receipt['global_config_probe']['event_types'] = [e.get('event_type') for e in ok_db.get('events', [])]
            receipt['global_config_probe']['model_events'] = [
                {k: e.get(k) for k in ('act_id', 'provider', 'model_id', 'input_tokens', 'output_tokens',
                                       'estimated_usd', 'latency_ms', 'provenance', 'verification_status')}
                for e in model_events]
            receipt['global_config_probe']['estimated_usd'] = round(sum(float(e.get('estimated_usd') or 0.0)
                                                                         for e in ok_db.get('events', [])), 6)
            confirmed = [e for e in model_events
                         if e.get('provider') == 'ollama_cloud' and e.get('verification_status') == 'CONFIRMED'
                         and e.get('model_id')]
            receipt['global_config_probe']['global_config_ok'] = bool(
                ok_status == 'COMPLETED' and confirmed
                and all(e.get('provider') == 'ollama_cloud' for e in model_events))
            receipt['result'] = 'PASS' if (receipt['cancel_probe']['cancel_ok']
                                           and receipt['global_config_probe']['global_config_ok']) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:500]
        finally:
            if launched is not None:
                _stop_axx_and_wait(launched, args.executable)
            time.sleep(0.75)
            session_file.unlink(missing_ok=True)
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local
            if previous_secret is None:
                os.environ.pop(env_name, None)
            else:
                os.environ[env_name] = previous_secret

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'],
                      'cancel': (receipt.get('cancel_probe') or {}).get('final_status'),
                      'cancel_ok': (receipt.get('cancel_probe') or {}).get('cancel_ok'),
                      'global': (receipt.get('global_config_probe') or {}).get('final_status'),
                      'global_config_ok': (receipt.get('global_config_probe') or {}).get('global_config_ok'),
                      'model_events': len((receipt.get('global_config_probe') or {}).get('model_events') or []),
                      'output': str(args.output)}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
