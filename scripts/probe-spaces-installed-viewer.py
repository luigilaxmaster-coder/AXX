"""Real Browser Space and Live Viewer human-takeover probe on installed Axx.exe.

Uses an isolated temporary profile and the installed backend's own CommandService
approval endpoints. No user data or appearance is modified.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import hashlib
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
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
                body: dict | None = None, timeout: float = 20.0) -> dict:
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
                parsed = raw[:400]
            return {'status': resp.status, 'body': parsed}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = raw[:400]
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


def _error_text(result: dict) -> str:
    return json.dumps(result.get('body'), ensure_ascii=False)[:400]


def _foreground_hwnd() -> int | None:
    try:
        return int(ctypes.windll.user32.GetForegroundWindow())
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=float, default=60.0)
    parser.add_argument('--inject-playwright-env', action='store_true')
    parser.add_argument('--hide-playwright-cache', action='store_true',
                        help='Point PLAYWRIGHT_BROWSERS_PATH at an empty directory to test installed Edge/Chrome fallback')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error(f'Executable not found: {args.executable}')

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
        'kind': 'SPACES_INSTALLED_VIEWER_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        isolated_local.mkdir()
        session_file = temp / 'axx-owner-session.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_browsers = os.environ.get('PLAYWRIGHT_BROWSERS_PATH')
        system_browsers = (Path(previous_local) / 'ms-playwright') if previous_local else None
        receipt['playwright_env_injected'] = False
        if args.hide_playwright_cache:
            empty_browsers = temp / 'empty-playwright-cache'
            empty_browsers.mkdir()
            os.environ['PLAYWRIGHT_BROWSERS_PATH'] = str(empty_browsers)
            receipt['playwright_cache_hidden'] = True
        elif args.inject_playwright_env and system_browsers and system_browsers.is_dir():
            os.environ['PLAYWRIGHT_BROWSERS_PATH'] = str(system_browsers)
            receipt['playwright_browsers_path'] = str(system_browsers)
            receipt['playwright_browsers_source'] = 'existing local Playwright browser cache injected via environment'
            receipt['playwright_env_injected'] = True
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        launched = None
        sid = None
        viewer_session = None
        control_token = None

        def approved_browser(inputs: dict) -> dict:
            prepared = _http_json(port, token, 'POST', '/axx-api/commands/prepare', {
                'command_id': 'axx.spaces.browser.control', 'inputs': inputs, 'delivery_mode': 'background'}, timeout=20.0)
            operation_id = prepared.get('operation_id')
            if not operation_id:
                raise RuntimeError('Command prepare did not return operation_id: ' + str(prepared)[:300])
            executed = _http_json(port, token, 'POST', '/axx-api/commands/execute', {
                'operation_id': operation_id, 'approved': True}, timeout=60.0)
            if executed.get('state') != 'succeeded':
                raise RuntimeError('Browser command did not succeed: ' + json.dumps(
                    {k: executed.get(k) for k in ('state', 'error', 'output', 'evidence')},
                    ensure_ascii=False)[:800])
            return executed

        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')
            time.sleep(0.5)
            foreground_before = _foreground_hwnd()
            run_id = f'installed-viewer-{exe_sha[:16]}-{int(time.time())}'

            space = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/spaces', {
                'owner_act_id': 'SCOUT', 'space_type': 'BROWSER', 'display_name': 'OMEGA4 viewer probe',
                'idempotency_key': run_id}, timeout=20.0)['space']
            sid = space['space_id']
            receipt['space_type'] = space.get('space_type')
            bound = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-bind', {}, timeout=20.0)
            start_inputs = bound['inputs']
            start_result = approved_browser(start_inputs)
            receipt['browser_started'] = start_result.get('state') == 'succeeded'

            preview = _http_json(port, token, 'GET', f'/axx-api/workspaces/v1/spaces/{sid}/browser-preview', timeout=30.0)
            preview_bytes = base64.b64decode(preview.get('jpeg_base64') or '', validate=True)
            receipt['browser_preview_jpeg'] = preview_bytes.startswith(bytes.fromhex('ffd8')) and len(preview_bytes) > 100
            receipt['browser_preview_bytes'] = len(preview_bytes)
            foreground_after_browser = _foreground_hwnd()

            opened = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-open', {
                'mode': 'browser', 'viewport': {'width': 640, 'height': 480}, 'owner': 'owner'}, timeout=20.0)['viewer']
            viewer_session = opened['session_id']
            receipt['viewer_opened'] = opened.get('state') == 'active' and opened.get('control') == 'agent'
            frame_resp = _http_json(port, token, 'GET',
                                    f'/axx-api/workspaces/v1/spaces/{sid}/viewer-frame?session_id={viewer_session}', timeout=30.0)
            frame = frame_resp.get('frame') or {}
            frame_bytes = base64.b64decode(frame.get('base64') or '', validate=True)
            receipt['viewer_frame'] = {
                'frame_id': frame.get('frame_id'), 'mime': frame.get('mime'),
                'bytes': len(frame_bytes), 'jpeg_magic': frame_bytes.startswith(bytes.fromhex('ffd8')),
                'has_session': bool((frame_resp.get('session') or {}).get('session_id') == viewer_session),
            }
            receipt['viewer_frame_ok'] = bool(frame_bytes.startswith(bytes.fromhex('ffd8')) and frame.get('frame_id') == 1)

            taken = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-takeover', {
                'session_id': viewer_session, 'actor': 'owner', 'engaged': True}, timeout=20.0)['viewer']
            control_token = taken.get('control_token')
            receipt['human_takeover'] = {
                'state': taken.get('state'), 'control': taken.get('control'),
                'control_generation': taken.get('control_generation'),
                'token_issued': isinstance(control_token, str) and len(control_token) >= 32,
            }
            receipt['human_takeover_ok'] = bool(
                taken.get('state') == 'human' and taken.get('control') == 'human'
                and taken.get('control_generation') == 1 and receipt['human_takeover']['token_issued'])

            blocked = _http_error(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-operation',
                                  {'operation': 'navigate', 'url': 'https://example.com'}, timeout=20.0)
            receipt['agent_navigate_while_human'] = {
                'status': blocked['status'], 'error': _error_text(blocked),
                'blocked': bool(400 <= blocked['status'] < 500
                                and 'HUMAN_TAKEOVER_ACTIVE' in _error_text(blocked)),
            }
            second_takeover = _http_error(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-takeover', {
                'session_id': viewer_session, 'actor': 'other-owner', 'engaged': True}, timeout=20.0)
            receipt['exclusive_takeover'] = {
                'status': second_takeover['status'],
                'blocked': bool(400 <= second_takeover['status'] < 500
                                and 'HUMAN_CONTROL_AUTHORIZATION_REQUIRED' in _error_text(second_takeover)),
            }
            returned = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-takeover', {
                'session_id': viewer_session, 'actor': 'owner', 'engaged': False,
                'control_token': control_token}, timeout=20.0)['viewer']
            control_token = None
            receipt['human_returned'] = {
                'state': returned.get('state'), 'control': returned.get('control'),
                'control_generation': returned.get('control_generation'),
            }
            receipt['human_returned_ok'] = bool(
                returned.get('state') == 'active' and returned.get('control') == 'agent'
                and returned.get('control_generation') == 2)
            navigate = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-operation',
                                  {'operation': 'navigate', 'url': 'https://example.com'}, timeout=20.0)['inputs']
            receipt['agent_navigate_after_return'] = {
                'operation': navigate.get('operation'), 'has_url': navigate.get('url') == 'https://example.com'}
            receipt['agent_control_restored'] = bool(
                navigate.get('operation') == 'navigate' and navigate.get('url') == 'https://example.com')

            closed = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-close',
                                {'session_id': viewer_session}, timeout=20.0)['viewer']
            receipt['viewer_closed'] = closed.get('state') == 'closed'
            viewer_session = None
            stop_inputs = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-operation',
                                     {'operation': 'stop'}, timeout=20.0)['inputs']
            stop_result = approved_browser(stop_inputs)
            receipt['browser_stopped'] = stop_result.get('state') == 'succeeded'
            released = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-release', {}, timeout=20.0)
            receipt['browser_released'] = released.get('released') is True
            foreground_after_stop = _foreground_hwnd()
            receipt['foreground_window'] = {
                'before': foreground_before,
                'after_browser_start': foreground_after_browser,
                'after_browser_stop': foreground_after_stop,
                'preserved': bool(foreground_before is not None
                                  and foreground_before == foreground_after_browser == foreground_after_stop),
            }
            sid = None

            required = (
                receipt['space_type'] == 'BROWSER', receipt['browser_started'], receipt['browser_preview_jpeg'],
                receipt['viewer_opened'], receipt['viewer_frame_ok'], receipt['human_takeover_ok'],
                receipt['agent_navigate_while_human']['blocked'], receipt['exclusive_takeover']['blocked'],
                receipt['human_returned_ok'], receipt['agent_control_restored'], receipt['viewer_closed'],
                receipt['browser_stopped'], receipt['browser_released'],
            )
            receipt['result'] = 'PASS' if all(required) else 'FAIL'
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:500]
        finally:
            # Best-effort cleanup of a live viewer/browser through the same approved routes.
            try:
                if sid and viewer_session:
                    if control_token:
                        _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-takeover', {
                            'session_id': viewer_session, 'actor': 'owner', 'engaged': False,
                            'control_token': control_token}, timeout=10.0)
                    _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/viewer-close',
                               {'session_id': viewer_session}, timeout=10.0)
                if sid:
                    try:
                        stop_inputs = _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-operation',
                                                 {'operation': 'stop'}, timeout=10.0)['inputs']
                        approved_browser(stop_inputs)
                    except Exception:
                        pass
                    try:
                        _http_json(port, token, 'POST', f'/axx-api/workspaces/v1/spaces/{sid}/browser-release', {}, timeout=10.0)
                    except Exception:
                        pass
            except Exception:
                pass
            if launched is not None:
                _stop_axx_and_wait(launched, args.executable)
            time.sleep(0.75)
            session_file.unlink(missing_ok=True)
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local
            if previous_browsers is None:
                os.environ.pop('PLAYWRIGHT_BROWSERS_PATH', None)
            else:
                os.environ['PLAYWRIGHT_BROWSERS_PATH'] = previous_browsers

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'viewer_frame_ok': receipt.get('viewer_frame_ok'),
                      'human_takeover_ok': receipt.get('human_takeover_ok'),
                      'blocked': (receipt.get('agent_navigate_while_human') or {}).get('blocked'),
                      'error': receipt.get('error')}))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
