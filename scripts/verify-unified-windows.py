"""Real native UIA/SQLite acceptance on a disposable WPF application.

Run from repository root: python scripts/verify-unified-windows.py.
No provider calls, user documents, credentials, or global input are used.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.actions.executor import ActionExecutor
from backend.actions.windows_automation import list_windows
from backend.commands import CommandService


def summarize_non_interference(samples):
    """Keep state changes visible and mark input-attribution uncertainty honestly.

    GetLastInputInfo is not process-attributed. A coincident tick makes a
    changed focus or pointer inconclusive; it never turns that change into PASS.
    """
    phases = {}
    focus_changes = pointer_changes = clipboard_changes = input_changes = 0
    for before, after in zip(samples, samples[1:]):
        phase = after['phase'] if before['phase'] == after['phase'] else 'operation_boundary'
        row = phases.setdefault(phase, {'focus_changes': 0, 'pointer_changes': 0,
                                        'clipboard_changes': 0, 'input_tick_changes': 0})
        focus = before['foreground'] != after['foreground']
        pointer = (before['x'], before['y']) != (after['x'], after['y'])
        clipboard = before['clipboard'] != after['clipboard']
        input_changed = before['last_input_tick'] != after['last_input_tick']
        focus_changes += int(focus)
        pointer_changes += int(pointer)
        clipboard_changes += int(clipboard)
        input_changes += int(input_changed)
        row['focus_changes'] += int(focus)
        row['pointer_changes'] += int(pointer)
        row['clipboard_changes'] += int(clipboard)
        row['input_tick_changes'] += int(input_changed)
    changed = bool(focus_changes or pointer_changes or clipboard_changes)
    changed_with_possible_input = any(
        (row['focus_changes'] or row['pointer_changes'] or row['clipboard_changes']) and row['input_tick_changes']
        for row in phases.values())
    result = ('PASS' if not changed else
              'INCONCLUSIVE_POSSIBLE_EXTERNAL_INPUT' if changed_with_possible_input else 'FAIL')
    return {'result': result, 'samples': len(samples), 'interval_ms': 10,
            'focus_changes': focus_changes, 'pointer_changes': pointer_changes,
            'clipboard_changes': clipboard_changes, 'last_input_tick_changes': input_changes,
            'changes_by_phase': phases,
            'attribution_limit': 'LastInputInfo is process-unattributed; overlap is inconclusive, not proof of external input.'}


def main():
    if os.name != 'nt':
        raise RuntimeError('Windows native acceptance requires Windows')
    evidence = Path('build/unified-native')
    evidence.mkdir(parents=True, exist_ok=True)
    executable = evidence.resolve() / 'UnifiedControl.exe'
    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    references = ['/reference:' + str(csc.parent / 'WPF' / (name + '.dll'))
                  for name in ('PresentationFramework', 'PresentationCore', 'WindowsBase')]
    subprocess.run([str(csc), '/nologo', '/target:winexe', '/out:' + str(executable),
                    '/reference:' + str(csc.parent / 'System.Xaml.dll'), *references,
                    str(Path(__file__).with_name('fixtures') / 'UnifiedControl.cs')], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    child = subprocess.Popen([str(executable)], creationflags=subprocess.CREATE_NO_WINDOW)
    report = {'kind':'NATIVE_FIXTURE_ACCEPTANCE', 'operations':[], 'not_tested':['physical typing', '1000-operation background stress', 'VLM', 'Cua', 'REA', 'VM']}
    try:
        deadline = time.monotonic() + 10
        window = None
        while window is None and time.monotonic() < deadline:
            window = next((item for item in list_windows() if item['pid'] == child.pid), None)
            time.sleep(.1)
        assert window, 'Native fixture did not expose a window'
        with tempfile.TemporaryDirectory() as directory:
            with ActionExecutor(Path(directory) / 'state.db', Path(directory) / 'artifacts') as executor:
                commands = CommandService(executor)
                try:
                    active_phase = {'name': 'idle_before'}
                    def run(command, inputs):
                        active_phase['name'] = command
                        try:
                            pending = commands.prepare(command, inputs, delivery_mode='background')
                            result = commands.execute(pending['operation_id'], approved=True)
                            report['operations'].append(result)
                            assert result['state'] == 'succeeded', result
                            return result
                        finally:
                            active_phase['name'] = 'between_operations'
                    identity = {'window_id':hex(window['window_id']), 'pid':child.pid}
                    user = ctypes.WinDLL('user32', use_last_error=True)
                    user.GetForegroundWindow.restype = wintypes.HWND
                    user.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
                    user.GetClipboardSequenceNumber.restype = wintypes.DWORD
                    class LASTINPUTINFO(ctypes.Structure):
                        _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
                    user.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
                    user.GetLastInputInfo.restype = wintypes.BOOL
                    def snapshot():
                        point = wintypes.POINT()
                        if not user.GetCursorPos(ctypes.byref(point)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        last_input = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
                        if not user.GetLastInputInfo(ctypes.byref(last_input)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        return {'phase': active_phase['name'],
                                'foreground': int(user.GetForegroundWindow() or 0),
                                'x': point.x, 'y': point.y,
                                'clipboard': int(user.GetClipboardSequenceNumber()),
                                'last_input_tick': int(last_input.dwTime)}
                    samples = [snapshot()]
                    stop = threading.Event()
                    def monitor():
                        while not stop.wait(.01):
                            samples.append(snapshot())
                    watcher = threading.Thread(target=monitor)
                    watcher.start()
                    try:
                        time.sleep(.5)  # Establish a measured idle baseline first.
                        process = run('axx.process.inspect', {'pid':child.pid})
                        observed = run('axx.desktop.window.inspect', identity)
                        assert observed['output']['observation']['process_started'] == process['output']['process_started']
                        assert observed['output']['observation']['screenshot'] is None
                        for name, status in [('Confirmar','selected'), ('Duplicado','ambiguous'), ('Ausente','not_found')]:
                            result = run('axx.desktop.window.find', identity | {'name':name})
                            assert result['output']['selection_status'] == status, result
                        written = run('axx.artifact.write', {'path':'acceptance.txt', 'content':'Axx background verification'})
                        assert written['effect_status'] == 'confirmed'
                        assert (Path(directory) / 'artifacts/acceptance.txt').read_text() == 'Axx background verification'
                    finally:
                        active_phase['name'] = 'idle_after'
                        time.sleep(.5)
                        stop.set()
                        watcher.join(2)
                    samples.append(snapshot())
                    report['non_interference'] = summarize_non_interference(samples)
                    if report['non_interference']['result'] == 'FAIL':
                        report['result'] = 'FAIL'
                        raise AssertionError(report['non_interference'])
                    report['result'] = report['non_interference']['result']
                finally:
                    commands.close()
    except Exception as exc:
        report.update(result='FAIL', error=str(exc))
        raise
    finally:
        child.terminate()
        child.wait(timeout=5)
        (evidence / 'receipt.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'result':report['result'], 'non_interference':report['non_interference']}, indent=2))
    return 2 if report['result'] == 'INCONCLUSIVE_POSSIBLE_EXTERNAL_INPUT' else 0


if __name__ == '__main__':
    raise SystemExit(main())
