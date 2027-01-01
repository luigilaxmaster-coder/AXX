"""Installed-binary Spaces mission recovery probe: kill Axx mid-mission and verify UNCERTAIN preservation."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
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


def _kill_app(proc_info, exe: Path) -> None:
    _stop_installed_axx()
    if proc_info is not None:
        try:
            session_pid = int((proc_info.get('session') or {}).get('pid'))
            proc = psutil.Process(session_pid)
            if proc.name().lower() == 'axx.exe' and Path(proc.exe()).resolve() == exe.resolve():
                children = proc.children(recursive=True)
                for child in children:
                    try:
                        child.kill()
                    except psutil.Error:
                        pass
                proc.kill()
                psutil.wait_procs([*children, proc], timeout=5)
        except (psutil.Error, ValueError, TypeError):
            pass
    _wait_no_axx()


def _mission_row(db_path: Path, mission_id: str) -> dict:
    result = {}
    if not db_path.is_file():
        return result
    try:
        with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute('SELECT mission_id,status,created_at,finished_at FROM autonomous_missions WHERE mission_id=?', (mission_id,)).fetchone()
            if row:
                result['mission'] = dict(row)
            result['events'] = [dict(r) for r in con.execute(
                'SELECT seq,event_type,provider,model_id,verification_status FROM autonomous_mission_events WHERE mission_id=? ORDER BY seq',
                (mission_id,))]
            run = con.execute('SELECT request_key,status,mission_id,control_request FROM space_runs_v1 WHERE mission_id=?', (mission_id,)).fetchone()
            if run:
                result['run'] = dict(run)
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
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error('Executable not found')
    if not args.real_config.is_file():
        parser.error('Real providers config not found')

    from backend.inference.vault import CredentialVault
    real_config = json.loads(args.real_config.read_text(encoding='utf-8-sig'))
    matches = [p for p in real_config.get('providers', [])
               if p.get('name') == args.provider_name and p.get('kind') == 'ollama_cloud'
               and p.get('enabled') is True and p.get('api_key_env')]
    if len(matches) != 1:
        parser.error('Exactly one enabled Ollama Cloud profile required')
    original = matches[0]
    try:
        secret = CredentialVault(args.real_config).api_key(original)
    except Exception as exc:
        parser.error(f'Unable to use owner credential in memory: {type(exc).__name__}')
    env_name = 'AXX_API_UNITY_RECOVERY'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = 'axx11-unity-recovery'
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
        'kind': 'SPACES_INSTALLED_RECOVERY_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'provider_config': {'alias': probe_entry['name'], 'secret_recorded': False},
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        app_dir = isolated_local / 'Axx'
        app_dir.mkdir(parents=True)
        (app_dir / 'providers.json').write_text(json.dumps(probe_config, indent=2, ensure_ascii=False), encoding='utf-8')
        session_file = temp / 'session1.json'
        session_file2 = temp / 'session2.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_secret = os.environ.get(env_name)
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ[env_name] = secret
        launched = None
        launched2 = None
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_before'] = status.get('instance_id')
            run_id = f'installed-recovery-{exe_sha[:16]}-{int(time.time())}'
            space = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'FORGE', 'space_type': 'LIGHT', 'display_name': 'OMEGA4 recovery probe',
                'idempotency_key': run_id}, timeout=15.0)['space']
            sid = space['space_id']
            dispatch = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/run', {
                'instruction': 'Elabora un informe extenso de ingeniería en informe.md con veinte secciones detalladas.',
                'revision': space['revision'], 'provider': 'ollama_cloud'}, timeout=30.0)
            mid = dispatch['mission']['mission_id']
            detail = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
            row = next((m for m in detail.get('missions', []) if m.get('mission_id') == mid), None)
            receipt['before_kill'] = {'mission_id': mid, 'api_status': (row or {}).get('status'), 'active_missions': detail.get('space', {}).get('active_missions')}
            _kill_app(launched, args.executable)
            launched = None
            db_pre = _mission_row(app_dir / 'state.db', mid)
            receipt['after_kill_db'] = db_pre
            launched2 = _launch_installed_axx(args.executable, session_file2, timeout_s=args.timeout)
            port2 = int(launched2['session']['port'])
            token2 = str(launched2['session']['token'])
            status2 = _http_json(port2, token2, 'GET', '/axx-api/status', timeout=10.0)
            receipt['instance_after'] = status2.get('instance_id')
            receipt['restart_new_instance'] = status2.get('instance_id') != receipt['instance_before']
            detail2 = _http_json(port2, token2, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}', timeout=15.0)
            row2 = next((m for m in detail2.get('missions', []) if m.get('mission_id') == mid), None)
            receipt['after_restart'] = {
                'mission_id': mid,
                'api_status': (row2 or {}).get('status'),
                'active_missions': detail2.get('space', {}).get('active_missions'),
                'control_request': (row2 or {}).get('control_request'),
            }
            db_post = _mission_row(app_dir / 'state.db', mid)
            receipt['after_restart_db'] = db_post
            post_status = str((row2 or {}).get('status', '')).upper()
            db_run_status = str((db_post.get('run') or {}).get('status', '')).upper()
            receipt['recovery_uncertain_ok'] = bool(
                receipt['restart_new_instance'] and post_status == 'UNCERTAIN' and db_run_status == 'UNCERTAIN'
                and not (db_post.get('mission') or {}).get('finished_at'))
            receipt['no_automatic_rerun_ok'] = bool(
                len(db_post.get('events') or []) == len(db_pre.get('events') or [])
                and (db_post.get('run') or {}).get('mission_id') == mid)
            receipt['result'] = 'PASS' if (receipt['recovery_uncertain_ok'] and receipt['no_automatic_rerun_ok']) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:600]
        finally:
            for info in (launched2, launched):
                if info is not None:
                    try:
                        _kill_app(info, args.executable)
                    except Exception:
                        pass
            time.sleep(0.5)
            session_file.unlink(missing_ok=True)
            session_file2.unlink(missing_ok=True)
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
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'before': receipt.get('before_kill'), 'after': receipt.get('after_restart'),
                      'uncertain': receipt.get('recovery_uncertain_ok'), 'no_rerun': receipt.get('no_automatic_rerun_ok'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
