"""Explicit native Cua acceptance on a real third-party Windows application (Calculator).

Uses the pinned Cua driver in background mode against an independently launched
Windows Calculator window: ensures the display is reset to 0 via the real
clearButton control, then invokes num1Button and verifies the CalculatorResults
label changes to 1 through the same approval-gated CommandService path.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def _visible_calc_window() -> tuple[int, int, str, str] | None:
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
            proc = psutil.Process(pid.value)
            pname = proc.name()
        except psutil.Error:
            return True
        if pname.casefold() in ('applicationframehost.exe', 'calculatorapp.exe', 'calculator.exe') or 'calc' in pname.casefold():
            found.append((int(hwnd), int(pid.value), pname, title))
            return False
        return True
    user32.EnumWindows(callback, 0)
    return found[0] if found else None


def _close_calculator() -> None:
    try:
        subprocess.run(['taskkill', '/IM', 'CalculatorApp.exe', '/F'], capture_output=True, timeout=10)
    except Exception:
        pass
    try:
        subprocess.run(['taskkill', '/IM', 'Calculator.exe', '/F'], capture_output=True, timeout=10)
    except Exception:
        pass


def _launch_calculator(timeout: float = 20.0) -> tuple[subprocess.Popen, int, int, str, str]:
    _close_calculator()
    time.sleep(1.0)
    proc = subprocess.Popen([r'C:\Windows\System32\calc.exe'])
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        window = _visible_calc_window()
        if window is not None:
            return proc, window[0], window[1], window[2], window[3]
        time.sleep(0.4)
    raise RuntimeError('Calculator window did not appear')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must not exist')
    pins = runpy.run_path(str(ROOT / 'scripts/setup-spaces-cua.py'))
    exe = args.driver.resolve()
    if not exe.is_file() or _sha256_file(exe) != pins['EXE_SHA256']:
        raise SystemExit('Driver hash mismatch')
    os.environ.update(AXX_CUA_DRIVER_PATH=str(exe), AXX_CUA_DRIVER_SHA256=pins['EXE_SHA256'],
                      AXX_CUA_DRIVER_VERSION=pins['VERSION'])

    from backend.workspaces.window_identity import read_window_identity
    from backend.workspaces.leases import ResourceLeaseManager, build_window_identity_key
    from backend.workspaces.focus_guard import AttentionGuardian
    from backend.workspaces.manager import BackgroundInteractionRouter
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService

    receipt = {
        'kind': 'SPACES_CUA_REAL_APP_PROBE',
        'result': 'PENDING',
        'driver_version': pins['VERSION'],
        'driver_sha256': pins['EXE_SHA256'],
        'target_app': 'Windows Calculator (real system application)',
        'data_scope': 'temporary lease database and command artifacts; real Calculator window',
    }
    calc_proc = None
    leases = executor = service = None
    hwnd = None
    try:
        calc_proc, hwnd, pid, pname, title = _launch_calculator()
        live = read_window_identity(hwnd)
        key = build_window_identity_key(**{k: live[k] for k in ('hwnd', 'pid', 'process_start_ms', 'class_name', 'process_name')})
        receipt['window'] = {
            'hwnd': hwnd,
            'pid': pid,
            'process_name': pname,
            'process_start_ms': live['process_start_ms'],
            'class_name': live['class_name'],
            'title': title,
            'is_system_calculator': bool(live['class_name'] and pname.casefold() in ('applicationframehost.exe', 'calculatorapp.exe', 'calculator.exe')),
        }
        with tempfile.TemporaryDirectory(prefix='axx-cua-real-') as tmp:
            root = Path(tmp)
            try:
                leases = ResourceLeaseManager(root / 'state.db')
                lease = leases.acquire_lease(lease_id='real-calc', owner_run_id='real-calc-run', resource_type='window', resource_key=key)
                router = BackgroundInteractionRouter(lease_manager=leases, focus_guard=AttentionGuardian(leases),
                                                     browser_manager=None, vm_provider=None)
                executor = ActionExecutor(root / 'state.db', root / 'artifacts')
                executor.runtime_services['spaces_interaction_router'] = router
                service = CommandService(executor)

                def run_invoke(control_id: str, expected: str) -> dict:
                    inputs = dict(owner_run_id='real-calc-run', fencing_token=lease['fencing_token'], window_key=key,
                                  hwnd=hwnd, pid=pid, control_id=control_id,
                                  postcondition=dict(automation_id='CalculatorResults', field='label', equals=expected))
                    pending = service.prepare('axx.spaces.window.invoke', inputs)
                    result = service.execute(pending['operation_id'], approved=True)
                    return {k: result.get(k) for k in ('state', 'output', 'evidence', 'error')}

                reset_result = run_invoke('clearButton', 'La pantalla muestra 0')
                action_result = run_invoke('num1Button', 'La pantalla muestra 1')
                receipt['reset_result'] = reset_result
                receipt['action_result'] = action_result
                action_output = action_result.get('output') or {}
                reset_output = reset_result.get('output') or {}
                receipt['reset_ok'] = bool(reset_result.get('state') == 'succeeded' and reset_output.get('verified') is True)
                receipt['action_confirmed'] = bool(
                    action_result.get('state') == 'succeeded'
                    and action_output.get('verified') is True
                    and action_output.get('executed') is True
                    and action_output.get('status') == 'confirmed')
                receipt['result'] = 'PASS' if (receipt['window']['is_system_calculator']
                                               and receipt['reset_ok'] and receipt['action_confirmed']) else 'FAIL'
                if receipt['result'] != 'PASS' and not receipt.get('error'):
                    receipt['error'] = 'Calculator Cua reset or action postcondition not confirmed'
            finally:
                if service:
                    try: service.close()
                    except Exception: pass
                    service = None
                if executor:
                    try: executor.close()
                    except Exception: pass
                    executor = None
                if leases:
                    try: leases.close()
                    except Exception: pass
                    leases = None
    except Exception as exc:
        receipt['result'] = 'FAIL'
        receipt['error'] = f'{type(exc).__name__}: {exc}'[:800]
    finally:
        if service:
            try: service.close()
            except Exception: pass
        if executor:
            try: executor.close()
            except Exception: pass
        if leases:
            try: leases.close()
            except Exception: pass
        if calc_proc:
            try:
                if hwnd:
                    ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)
                time.sleep(0.5)
                if calc_proc.poll() is None:
                    calc_proc.terminate()
            except Exception:
                pass
        _close_calculator()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({k: receipt.get(k) for k in ('result', 'target_app', 'window', 'reset_ok', 'action_confirmed', 'error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
