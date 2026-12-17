"""Installed-binary concurrency and background-execution probe with three real Spaces missions."""
from __future__ import annotations

import argparse
from contextlib import closing
import ctypes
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


def _stop_and_wait(proc_info, exe: Path) -> None:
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


def _foreground() -> int:
    try:
        return int(ctypes.windll.user32.GetForegroundWindow())
    except Exception:
        return 0


def _tree_sample(root_pid: int):
    """Sample the full Axx process tree (renderer, backend, workers) for RSS and cumulative CPU."""
    try:
        root = psutil.Process(root_pid)
        procs = [root, *root.children(recursive=True)]
    except psutil.Error:
        return None
    rss_mb = 0.0
    cpu_s = 0.0
    for proc in procs:
        try:
            rss_mb += proc.memory_info().rss / (1024 * 1024)
            times = proc.cpu_times()
            cpu_s += float(times.user) + float(times.system)
        except psutil.Error:
            pass
    return {'rss_mb': round(rss_mb, 2), 'cpu_s': cpu_s, 'process_count': len(procs)}


def _mission_times(db_path: Path, mission_ids: list[str]) -> list[dict]:
    rows = []
    if not db_path.is_file():
        return rows
    try:
        with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            for mid in mission_ids:
                row = con.execute('SELECT mission_id,status,created_at,finished_at FROM autonomous_missions WHERE mission_id=?', (mid,)).fetchone()
                if row:
                    rows.append(dict(row))
    except sqlite3.Error:
        pass
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--real-config', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json')
    parser.add_argument('--provider-name', default='AXX Ultra Geometry')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--mission-timeout', type=float, default=150.0)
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
    env_name = 'AXX_API_UNITY_CONCURRENCY'
    probe_entry = {k: v for k, v in original.items() if k != 'credential_revision'}
    probe_entry['name'] = 'axx11-unity-concurrency'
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
        'kind': 'SPACES_INSTALLED_CONCURRENCY_PROBE',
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
        session_file = temp / 'session.json'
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
            foreground_before = _foreground()
            receipt['foreground_window'] = {'before': foreground_before}
            run_id = f'installed-concurrency-{exe_sha[:16]}-{int(time.time())}'
            specs = [
                ('FORGE', 'Responde en una sola línea con el texto exacto: AXX_CONCURRENCY_FORGE_OK'),
                ('PRISM', 'Responde en una sola línea con el texto exacto: AXX_CONCURRENCY_PRISM_OK'),
                ('SCOUT', 'Responde en una sola línea con el texto exacto: AXX_CONCURRENCY_SCOUT_OK'),
            ]
            missions = []
            for index, (act, instruction) in enumerate(specs):
                space = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                    'owner_act_id': act, 'space_type': 'LIGHT', 'display_name': act + ' concurrency probe',
                    'idempotency_key': run_id + f'-{index}'}, timeout=15.0)['space']
                missions.append({'act': act, 'space_id': space['space_id'], 'revision': space['revision'], 'instruction': instruction})
            app_pid = int((launched['session'] or {}).get('pid'))
            idle_sample = _tree_sample(app_pid)
            started_wall = time.time()
            for mission in missions:
                dispatch = _http_json(port, token, 'POST', f"/axx-api/workspaces/v1/spaces/{mission['space_id']}/run", {
                    'instruction': mission['instruction'], 'revision': mission['revision'], 'provider': 'ollama_cloud'}, timeout=30.0)
                mission['mission_id'] = dispatch['mission']['mission_id']
                mission['dispatched_at'] = time.time()
            receipt['missions'] = missions
            deadline = time.monotonic() + args.mission_timeout
            foreground_during = set()
            overlap_observed = 0.0
            resource_samples = []
            prev = _tree_sample(app_pid)
            prev_wall = started_wall
            while time.monotonic() < deadline:
                active = 0
                terminal = 0
                for mission in missions:
                    detail = _http_json(port, token, 'GET', f"/axx-api/workspaces/v1/spaces/{mission['space_id']}", timeout=15.0)
                    row = next((m for m in detail.get('missions', []) if m.get('mission_id') == mission['mission_id']), None)
                    status_name = str((row or {}).get('status', '')).upper()
                    mission['final_status'] = status_name
                    if status_name in ('COMPLETED', 'FAILED', 'CANCELLED', 'BLOCKED', 'BLOCKED_PROVIDER_QUOTA'):
                        terminal += 1
                    elif status_name == 'RUNNING':
                        active += 1
                if active >= 2:
                    overlap_observed += 0.5
                foreground_during.add(_foreground())
                sample = _tree_sample(app_pid)
                now_wall = time.time()
                if sample and prev is not None:
                    elapsed = max(0.001, now_wall - prev_wall)
                    cpu_pct = max(0.0, (sample['cpu_s'] - prev['cpu_s']) / elapsed * 100.0)
                    resource_samples.append({'t': round(now_wall - started_wall, 2), 'active_missions': active,
                                             'rss_mb': sample['rss_mb'], 'process_count': sample['process_count'],
                                             'tree_cpu_percent': round(cpu_pct, 2)})
                    prev = sample
                    prev_wall = now_wall
                if terminal == len(missions):
                    break
                if active == 0 and terminal > 0 and terminal < len(missions):
                    break
                time.sleep(0.5)
            foreground_after = _foreground()
            during = resource_samples
            receipt['resources'] = {
                'idle_before': idle_sample,
                'samples': len(during) + (1 if idle_sample else 0),
                'mission_samples': len(during),
                'peak_rss_mb': round(max([s['rss_mb'] for s in during] + ([idle_sample['rss_mb']] if idle_sample else [0.0])), 2),
                'avg_rss_mb': round(sum(s['rss_mb'] for s in during) / len(during), 2) if during else 0.0,
                'peak_tree_cpu_percent': round(max((s['tree_cpu_percent'] for s in during), default=0.0), 2),
                'avg_tree_cpu_percent': round(sum(s['tree_cpu_percent'] for s in during) / len(during), 2) if during else 0.0,
                'peak_process_count': max((s['process_count'] for s in during), default=0),
                'series': during[:240],
            }
            receipt['foreground_window'].update({'during': sorted(foreground_during), 'after': foreground_after,
                                                 'preserved': bool(foreground_before and foreground_before in foreground_during
                                                                   and foreground_after == foreground_before)})
            receipt['observed_overlap_sec'] = overlap_observed
            receipt['elapsed_sec'] = round(time.time() - started_wall, 3)
            _stop_and_wait(launched, args.executable)
            launched = None
            time.sleep(0.3)
            db_rows = _mission_times(app_dir / 'state.db', [m['mission_id'] for m in missions])
            by_id = {r['mission_id']: r for r in db_rows}
            intervals = []
            for mission in missions:
                row = by_id.get(mission['mission_id'])
                if row and row.get('created_at') is not None and row.get('finished_at') is not None:
                    intervals.append((float(row['created_at']), float(row['finished_at']), row.get('status')))
                mission['db_status'] = (row or {}).get('status')
                mission['db_created_at'] = (row or {}).get('created_at')
                mission['db_finished_at'] = (row or {}).get('finished_at')
            receipt['db_intervals'] = intervals
            overlap_ms = 0.0
            if len(intervals) == len(missions):
                overlap_start = max(i[0] for i in intervals)
                overlap_end = min(i[1] for i in intervals)
                # Also check pairwise overlap (all three need not share one instant).
                pairwise = []
                for i in range(len(intervals)):
                    for j in range(i + 1, len(intervals)):
                        pairwise.append(max(0.0, min(intervals[i][1], intervals[j][1]) - max(intervals[i][0], intervals[j][0])))
                overlap_ms = round(max(pairwise or [0.0]) * 1000, 2)
                receipt['common_overlap_ms'] = round(max(0.0, overlap_end - overlap_start) * 1000, 2)
            receipt['overlap_ms'] = overlap_ms
            all_completed = all(m.get('final_status') == 'COMPLETED' and m.get('db_status') == 'completed' for m in missions)
            receipt['all_completed'] = all_completed
            receipt['concurrency_ok'] = bool(all_completed and (overlap_ms > 0 or overlap_observed > 0))
            receipt['background_execution_ok'] = bool(receipt['foreground_window']['preserved'])
            receipt['result'] = 'PASS' if (receipt['concurrency_ok'] and receipt['background_execution_ok']) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:600]
        finally:
            if launched is not None:
                _stop_and_wait(launched, args.executable)
            time.sleep(0.5)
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
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'all_completed': receipt.get('all_completed'),
                      'overlap_ms': receipt.get('overlap_ms'), 'observed_overlap_sec': receipt.get('observed_overlap_sec'),
                      'foreground_preserved': (receipt.get('foreground_window') or {}).get('preserved'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
