"""Installed-binary end-to-end probe: real Cua cursor telemetry + DOM overlay + fencing without flags.

Launches the installed AXX in an isolated profile with the pinned Cua driver, drives the real
Windows Calculator in background, verifies the emitted telemetry frame (Act/executor identity,
observation, position, lease, fencing), the rendered DOM node, stale fencing/exclusivity,
revocation, uncertain effects, no-replay and restart fencing. No feature flag is toggled.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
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


def _wait_no_axx(timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any((p.info.get('name') or '').lower() == 'axx.exe' for p in psutil.process_iter(['name'])):
            return True
        time.sleep(0.25)
    return False


def _stop_app(proc_info, exe: Path) -> None:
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


def _http_call(port: int, token: str, method: str, path: str, body=None, timeout: float = 20.0) -> dict:
    data = None if body is None else json.dumps(body).encode('utf-8')
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, method=method,
                                 headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return {'status': resp.status, 'body': json.loads(raw) if raw else {}}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try: parsed = json.loads(raw) if raw else {}
        except Exception: parsed = raw.decode('utf-8', 'replace')[:500]
        return {'status': exc.code, 'body': parsed}
    except Exception as exc:
        return {'status': 0, 'body': f'{type(exc).__name__}: {exc}'[:300]}


def _command(port: int, token: str, command_id: str, inputs: dict, timeout: float = 75.0) -> dict:
    prepared = _http_call(port, token, 'POST', '/axx-api/commands/prepare',
                          {'command_id': command_id, 'inputs': inputs, 'delivery_mode': 'background'}, timeout=20.0)
    pending = prepared.get('body') if isinstance(prepared.get('body'), dict) else {}
    oid = pending.get('operation_id')
    if not oid:
        return {'http_status': prepared.get('status'), 'prepare': pending, 'state': None, 'operation_id': None}
    executed = _http_call(port, token, 'POST', '/axx-api/commands/execute',
                          {'operation_id': oid, 'approved': True}, timeout=timeout)
    result = executed.get('body') if isinstance(executed.get('body'), dict) else {}
    deadline = time.monotonic() + timeout
    while result.get('state') in ('prepared', 'running', 'queued') and time.monotonic() < deadline:
        time.sleep(0.25)
        poll = _http_call(port, token, 'GET', '/axx-api/commands/operations?operation_id=' + urllib.parse.quote(oid), timeout=15.0)
        body = poll.get('body') if isinstance(poll.get('body'), dict) else {}
        result = body.get('operation') or result
    return {'http_status': executed.get('status'), 'execute_body': executed.get('body') if executed.get('status') != 200 else None,
            'operation_id': oid, **result}


def _visible_calc_window():
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        lowered = title.casefold()
        if not ('calculadora' in lowered or 'calculator' in lowered):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            pname = psutil.Process(pid.value).name()
        except psutil.Error:
            return True
        if 'calc' in pname.casefold() or pname.casefold() == 'applicationframehost.exe':
            found.append((int(hwnd), int(pid.value), pname, title))
            return False
        return True
    user32.EnumWindows(callback, 0)
    return found[0] if found else None


def _close_calculator() -> None:
    for image in ('CalculatorApp.exe', 'Calculator.exe'):
        try:
            subprocess.run(['taskkill', '/IM', image, '/F'], capture_output=True, timeout=10)
        except Exception:
            pass


def _launch_calculator(timeout: float = 20.0):
    _close_calculator()
    time.sleep(0.8)
    proc = subprocess.Popen([r'C:\Windows\System32\calc.exe'])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window = _visible_calc_window()
        if window is not None:
            return proc, window
        time.sleep(0.4)
    raise RuntimeError('Calculator window did not appear')


def _connect_page(pw, cdp_port: int):
    browser = None
    page = None
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and page is None:
        try:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{cdp_port}', timeout=5000)
            for context in browser.contexts:
                for candidate in context.pages:
                    if 'Axx.html' in candidate.url:
                        page = candidate
                        break
            if page is None:
                browser.close(); browser = None
        except Exception:
            browser = None
        if page is None:
            time.sleep(1.0)
    if page is None:
        raise RuntimeError('Installed WebView2 CDP page did not become available')
    page.wait_for_function('() => window.Axx && Axx.backendRequest && Axx.evolution3', timeout=60000)
    return browser, page


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=9237)
    parser.add_argument('--timeout', type=float, default=60.0)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    if not args.executable.is_file():
        parser.error('Executable not found')
    pins = runpy.run_path(str(ROOT / 'scripts/setup-spaces-cua.py'))
    driver = args.driver.resolve()
    if not driver.is_file() or _sha256_file(driver) != pins['EXE_SHA256']:
        parser.error('Cua driver hash mismatch')
    from backend.workspaces.window_identity import read_window_identity
    from backend.workspaces.leases import build_window_identity_key

    import atexit
    from backend.workspaces.coordination import OperationLock
    try:
        lock = OperationLock(ROOT, 'acceptance', revision=None); lock.acquire()
    except Exception as exc:
        print(json.dumps({'result': 'BLOCKED', 'error': str(exc)})); return 2
    atexit.register(lock.release)

    from playwright.sync_api import sync_playwright
    exe_sha = _sha256_file(args.executable)
    receipt = {
        'kind': 'SPACES_INSTALLED_CURSORS_FENCING_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'driver_version': pins['VERSION'],
        'driver_sha256': pins['EXE_SHA256'],
    }
    calc = None
    hwnd = None
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        app_dir = isolated_local / 'Axx'
        app_dir.mkdir(parents=True)
        (app_dir / 'providers.json').write_text(json.dumps({'providers': []}), encoding='utf-8')
        session_a = temp / 'session-a.json'
        session_b = temp / 'session-b.json'
        previous = {k: os.environ.get(k) for k in ('LOCALAPPDATA', 'AXX_CUA_DRIVER_PATH', 'AXX_CUA_DRIVER_SHA256',
                                                  'AXX_CUA_DRIVER_VERSION', 'WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')}
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ['AXX_CUA_DRIVER_PATH'] = str(driver)
        os.environ['AXX_CUA_DRIVER_SHA256'] = pins['EXE_SHA256']
        os.environ['AXX_CUA_DRIVER_VERSION'] = pins['VERSION']
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = f'--remote-debugging-port={args.port} --remote-allow-origins=*'
        launched = None
        try:
            calc, (hwnd, win_pid, pname, title) = _launch_calculator()
            live = read_window_identity(hwnd)
            key = build_window_identity_key(**{k: live[k] for k in ('hwnd', 'pid', 'process_start_ms', 'class_name', 'process_name')})
            receipt['window'] = {'hwnd': hwnd, 'pid': win_pid, 'process_name': pname, 'title': title,
                                 'class_name': live['class_name'], 'key': key}
            launched = _launch_installed_axx(args.executable, session_a, timeout_s=args.timeout)
            port = int(launched['session']['port']); token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')
            flags_before = _http_json(port, token, 'GET', '/axx-api/agents/v1/flags', timeout=10.0).get('flags') or []
            flag = next((f for f in flags_before if f.get('flag_id') == 'computer_background_v1'), {})
            receipt['background_flag_before'] = bool(flag.get('enabled'))
            receipt['background_flag_revision_before'] = flag.get('revision')

            owner = 'cursor-probe-owner'
            lease = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'cursor-lease-1', 'owner_run_id': owner, 'resource_type': 'window',
                'resource_key': key, 'ttl_ms': 180000}, timeout=15.0)['lease']
            receipt['lease_initial'] = {'fencing_token': lease['fencing_token'], 'lease_id': lease['lease_id']}

            def invoke_inputs(owner_id, fencing, control_id, expected):
                return {'owner_run_id': owner_id, 'fencing_token': fencing, 'window_key': key,
                        'hwnd': hwnd, 'pid': win_pid, 'control_id': control_id,
                        'postcondition': {'automation_id': 'CalculatorResults', 'field': 'label', 'equals': expected}}

            # 1) Real background Cua control; first reset display to 0 (may be already satisfied), then press 1.
            reset = _command(port, token, 'axx.spaces.window.invoke', invoke_inputs(owner, lease['fencing_token'], 'clearButton', 'La pantalla muestra 0'))
            action = _command(port, token, 'axx.spaces.window.invoke', invoke_inputs(owner, lease['fencing_token'], 'num1Button', 'La pantalla muestra 1'))
            receipt['reset_result'] = {k: reset.get(k) for k in ('state', 'output', 'evidence', 'error', 'http_status')}
            receipt['action_result'] = {k: action.get(k) for k in ('state', 'output', 'evidence', 'error', 'http_status', 'operation_id')}
            receipt['action_confirmed'] = bool(action.get('state') == 'succeeded'
                                               and (action.get('output') or {}).get('verified') is True
                                               and (action.get('output') or {}).get('executed') is True)

            # 2) Cursor telemetry frame from the installed backend.
            frames_payload = _http_json(port, token, 'GET', '/axx-api/workspaces/v1/cursors/frames?since=0&limit=64', timeout=10.0)
            frames = frames_payload.get('frames') or []
            receipt['frames_payload'] = {'count': len(frames), 'next_seq': frames_payload.get('next_seq'),
                                         'latest_seq': frames_payload.get('latest_seq'), 'backpressure': frames_payload.get('backpressure')}
            receipt['cursor_frames'] = frames
            cua_frames = [f for f in frames if f.get('agent_id') == 'CUA' and f.get('surface_type') == 'window']
            target_frame = cua_frames[-1] if cua_frames else None
            receipt['cursor_frame_ok'] = bool(
                target_frame and target_frame.get('observation_id') == 'num1Button'
                and target_frame.get('lease_id') == key
                and target_frame.get('fencing_token') == lease['fencing_token']
                and target_frame.get('correlating_event_id', '').startswith('cua:')
                and isinstance(target_frame.get('x'), (int, float)) and isinstance(target_frame.get('y'), (int, float))
                and target_frame.get('affects_physical_host_cursor') is False)
            if target_frame is not None:
                poll2 = _http_json(port, token, 'GET', f"/axx-api/workspaces/v1/cursors/frames?since={target_frame['seq']}&limit=64", timeout=10.0)
                receipt['cursor_ack_poll'] = {'frames': len(poll2.get('frames') or []), 'next_seq': poll2.get('next_seq')}
                receipt['cursor_backpressure_ack_ok'] = poll2.get('frames') == []

            # 3) DOM overlay node rendered by the installed frontend poller from the real backend frame.
            with sync_playwright() as pw:
                browser, page = _connect_page(pw, args.port)
                try:
                    page.wait_for_function(
                        "(fid) => Array.from(document.querySelectorAll('.axx-virtual-cursor')).some(n => n.dataset.correlatingEventId === fid && n.dataset.agentId === 'CUA')",
                        arg=target_frame.get('correlating_event_id') if target_frame else '__none__', timeout=15000)
                except Exception:
                    pass
                dom = page.evaluate("""() => Array.from(document.querySelectorAll('.axx-virtual-cursor')).map(n => ({
                    cursorId: n.dataset.cursorId, agentId: n.dataset.agentId, eventType: n.dataset.eventType,
                    correlatingEventId: n.dataset.correlatingEventId, leaseId: n.dataset.leaseId,
                    observationId: n.dataset.observationId, fencingToken: n.dataset.fencingToken,
                    surfaceType: n.dataset.surfaceType, actionState: n.dataset.actionState,
                    tag: n.querySelector('.axx-virtual-cursor-tag')?.textContent || '',
                    transform: n.style.transform || ''}))""")
                receipt['dom_nodes'] = dom
                node = next((n for n in dom if target_frame and n.get('correlatingEventId') == target_frame.get('correlating_event_id')), None)
                receipt['dom_node_ok'] = bool(
                    node and node.get('agentId') == 'CUA' and node.get('eventType') == 'tool.dispatched'
                    and node.get('observationId') == 'num1Button' and node.get('leaseId') == key[:120]
                    and str(node.get('fencingToken')) == str(lease['fencing_token'])
                    and 'CUA' in (node.get('tag') or '') and node.get('actionState') == 'clicking')
                try:
                    browser.close()
                except Exception:
                    pass

            # 4) Fencing without flags: exclusive lease conflict, stale token after release/reacquire, revocation.
            conflict = _http_call(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'cursor-lease-conflict', 'owner_run_id': 'cursor-probe-other',
                'resource_type': 'window', 'resource_key': key, 'ttl_ms': 60000})
            receipt['lease_conflict_status'] = conflict.get('status')
            receipt['lease_conflict_rejected'] = conflict.get('status') >= 400
            _http_call(port, token, 'POST', '/axx-api/workspaces/v1/leases/release', {'lease_id': lease['lease_id']})
            lease2 = _http_json(port, token, 'POST', '/axx-api/workspaces/v1/leases/acquire', {
                'lease_id': 'cursor-lease-2', 'owner_run_id': 'cursor-probe-owner-2',
                'resource_type': 'window', 'resource_key': key, 'ttl_ms': 180000}, timeout=15.0)['lease']
            receipt['lease_generation'] = {'initial': lease['fencing_token'], 'after_release': lease2['fencing_token'],
                                           'monotonic': lease2['fencing_token'] > lease['fencing_token']}
            stale = _command(port, token, 'axx.spaces.window.invoke',
                             invoke_inputs(owner, lease['fencing_token'], 'clearButton', 'La pantalla muestra 0'))
            stale_err = json.dumps(stale, ensure_ascii=False).lower()
            receipt['stale_result'] = {k: stale.get(k) for k in ('state', 'http_status', 'error', 'execute_body')}
            receipt['stale_fencing_rejected'] = bool(stale.get('state') not in ('succeeded',) and
                any(marker in stale_err for marker in ('stale', 'lease', 'fencing', 'forbidden', '403')))
            revoke = _http_call(port, token, 'POST', '/axx-api/workspaces/v1/focus-guard/revoke', {})
            receipt['emergency_revocation'] = revoke
            receipt['emergency_revocation_ok'] = bool(revoke.get('status') == 200 and
                isinstance(revoke.get('body'), dict) and revoke['body'].get('status') == 'revoked' and
                int(revoke['body'].get('new_fencing_token') or 0) > 0)

            # 5) Uncertain effect (postcondition mismatch) must stay unknown and must not replay or draw a cursor.
            frames_before_uncertain = len((_http_json(port, token, 'GET', '/axx-api/workspaces/v1/cursors/frames?since=0&limit=128', timeout=10.0).get('frames') or []))
            uncertain = _command(port, token, 'axx.spaces.window.invoke',
                                 invoke_inputs('cursor-probe-owner-2', lease2['fencing_token'], 'clearButton', 'La pantalla muestra 999'))
            receipt['uncertain_result'] = {k: uncertain.get(k) for k in ('state', 'output', 'evidence', 'error', 'http_status', 'operation_id')}
            receipt['uncertain_effect_state'] = uncertain.get('state')
            receipt['uncertain_detected'] = bool(uncertain.get('state') == 'unknown'
                and (uncertain.get('output') or {}).get('status') == 'uncertain'
                and (uncertain.get('output') or {}).get('verified') is False)
            retry = _http_call(port, token, 'POST', '/axx-api/commands/execute', {'operation_id': uncertain.get('operation_id'), 'approved': True}, timeout=30.0)
            frames_after_uncertain = len((_http_json(port, token, 'GET', '/axx-api/workspaces/v1/cursors/frames?since=0&limit=128', timeout=10.0).get('frames') or []))
            receipt['uncertain_retry'] = {'status': retry.get('status'), 'body': str(retry.get('body'))[:400]}
            receipt['uncertain_no_duplicate_cursor'] = frames_after_uncertain == frames_before_uncertain
            receipt['uncertain_retry_no_replay'] = bool(retry.get('status') in (200, 400, 409) and
                (not isinstance(retry.get('body'), dict) or (retry['body'].get('state') == 'unknown' or retry['body'].get('output', {}).get('executed') is not True)))

            flags_after = _http_json(port, token, 'GET', '/axx-api/agents/v1/flags', timeout=10.0).get('flags') or []
            flag_after = next((f for f in flags_after if f.get('flag_id') == 'computer_background_v1'), {})
            receipt['background_flag_after'] = bool(flag_after.get('enabled'))
            receipt['no_flags_toggled'] = bool(receipt['background_flag_before'] == receipt['background_flag_after']
                                               and receipt['background_flag_revision_before'] == flag_after.get('revision'))

            # 6) Restart fencing: stale lease owner from before restart remains rejected in a fresh process.
            _http_call(port, token, 'POST', '/axx-api/workspaces/v1/leases/release', {'lease_id': lease2['lease_id']})
            _stop_app(launched, args.executable); launched = None; time.sleep(0.6)
            launched = _launch_installed_axx(args.executable, session_b, timeout_s=args.timeout)
            port_b = int(launched['session']['port']); token_b = str(launched['session']['token'])
            receipt['restart_instance_id'] = _http_json(port_b, token_b, 'GET', '/axx-api/status', timeout=10.0).get('instance_id')
            receipt['restart_new_instance'] = receipt['restart_instance_id'] != receipt['instance_id']
            stale_restart = _command(port_b, token_b, 'axx.spaces.window.invoke',
                                     invoke_inputs('cursor-probe-owner-2', lease2['fencing_token'], 'clearButton', 'La pantalla muestra 0'))
            stale_restart_err = json.dumps(stale_restart, ensure_ascii=False).lower()
            receipt['restart_stale_result'] = {k: stale_restart.get(k) for k in ('state', 'http_status', 'error', 'execute_body')}
            receipt['restart_stale_rejected'] = bool(stale_restart.get('state') not in ('succeeded',) and
                any(marker in stale_restart_err for marker in ('stale', 'lease', 'fencing', 'forbidden', '403')))
            fresh_frames = _http_json(port_b, token_b, 'GET', '/axx-api/workspaces/v1/cursors/frames?since=0&limit=64', timeout=10.0)
            receipt['restart_frames_empty'] = not (fresh_frames.get('frames') or [])

            receipt['fencing_ok'] = bool(
                receipt.get('lease_conflict_rejected') and receipt.get('stale_fencing_rejected')
                and receipt.get('lease_generation', {}).get('monotonic')
                and receipt.get('emergency_revocation_ok') and receipt.get('uncertain_detected')
                and receipt.get('uncertain_no_duplicate_cursor') and receipt.get('uncertain_retry_no_replay')
                and receipt.get('restart_new_instance') and receipt.get('restart_stale_rejected'))
            receipt['cursors_end_to_end_ok'] = bool(
                receipt.get('action_confirmed') and receipt.get('cursor_frame_ok')
                and receipt.get('cursor_backpressure_ack_ok') and receipt.get('dom_node_ok'))
            receipt['result'] = 'PASS' if (receipt['cursors_end_to_end_ok'] and receipt['fencing_ok'] and receipt['no_flags_toggled']) else 'FAIL'
            if receipt['result'] != 'PASS' and not receipt.get('error'):
                receipt['error'] = 'cursors_ok=%s fencing_ok=%s no_flags_toggled=%s' % (
                    receipt['cursors_end_to_end_ok'], receipt['fencing_ok'], receipt['no_flags_toggled'])
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:900]
        finally:
            if launched is not None:
                _stop_app(launched, args.executable)
            if calc is not None:
                try:
                    if hwnd:
                        ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)
                    time.sleep(0.4)
                    if calc.poll() is None:
                        calc.terminate()
                except Exception:
                    pass
            _close_calculator()
            time.sleep(0.5)
            session_a.unlink(missing_ok=True); session_b.unlink(missing_ok=True)
            for k, v in previous.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({k: receipt.get(k) for k in ('result', 'error', 'action_confirmed', 'cursor_frame_ok', 'dom_node_ok',
                                                  'stale_fencing_rejected', 'uncertain_detected', 'uncertain_retry_no_replay',
                                                  'restart_stale_rejected', 'no_flags_toggled', 'cursors_end_to_end_ok',
                                                  'fencing_ok')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
