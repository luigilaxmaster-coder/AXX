"""Real OS drag-and-drop from Windows Explorer to the installed Axx Notch.

Uses an isolated installed Axx profile with CDP to read Notch geometry and a
temporary Explorer window with one fixture file. The drag uses real Win32
mouse input across windows and verifies the Tauri drop reached the installed
Notch Smart Shelf/portal. No user files or profile are modified.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil
import win32api
import win32con
import win32gui

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_omega_v3 import _http_json, _launch_installed_axx, _stop_installed_axx

# Make Win32 coordinates match the per-monitor DPI-aware Axx window and Tauri drag payload.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()
user32 = ctypes.windll.user32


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


def _explorer_windows() -> set[int]:
    found = set()

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == 'CabinetWClass':
            found.add(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    return found


def _uia_rect(hwnd: int, names: list[str]) -> tuple[int, int, int, int] | None:
    escaped = [n.replace("'", "''") for n in names]
    conditions = []
    for name in escaped:
        conditions.append(
            f"$c = New-Object System.Windows.Automation.PropertyCondition("
            f"[System.Windows.Automation.AutomationElement]::NameProperty, '{name}'); "
            "$el = $root.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $c); "
            "if ($el) { $r = $el.Current.BoundingRectangle; "
            "Write-Output ('{0},{1},{2},{3}' -f [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height); break }")
    ps = (
        "Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public class Dpi { "
        "[DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware(); }'; "
        "[Dpi]::SetProcessDPIAware() | Out-Null; "
        "Add-Type -AssemblyName UIAutomationClient; Add-Type -AssemblyName UIAutomationTypes; "
        f"$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]{int(hwnd)}); "
        + " ".join(conditions)
    )
    encoded = base64.b64encode(ps.encode('utf-16le')).decode('ascii')
    try:
        proc = subprocess.run(['powershell', '-NoProfile', '-EncodedCommand', encoded],
                              capture_output=True, timeout=20)
        stdout = proc.stdout.decode('cp1252', errors='replace')
    except Exception:
        return None
    for line in stdout.splitlines():
        parts = line.strip().split(',')
        if len(parts) == 4 and all(re.fullmatch(r'-?\d+', p) for p in parts):
            x, y, w, h = (int(p) for p in parts)
            if w > 4 and h > 4:
                return x, y, w, h
    return None


def _force_foreground(hwnd: int) -> bool:
    kernel32 = ctypes.windll.kernel32
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    cur_tid = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur_tid, fg_tid, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(cur_tid, fg_tid, False)
    time.sleep(0.4)
    return bool(user32.GetForegroundWindow() == hwnd)


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ('dx', wintypes.LONG), ('dy', wintypes.LONG),
        ('mouseData', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
        ('time', wintypes.DWORD), ('dwExtraInfo', ctypes.c_void_p),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [('type', wintypes.DWORD), ('mi', _MOUSEINPUT)]


def _send_mouse(flags: int, x: int | None = None, y: int | None = None) -> bool:
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
    dx = dy = 0
    if x is not None and y is not None:
        dx = int(round(x * 65535 / max(1, screen_w - 1)))
        dy = int(round(y * 65535 / max(1, screen_h - 1)))
        flags |= 0x8000 | 0x0001  # ABSOLUTE | MOVE
    inp = _INPUT(type=0, mi=_MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=None))
    sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
    return sent == 1


def _click(x: int, y: int) -> None:
    _send_mouse(0, int(x), int(y))
    time.sleep(0.15)
    _send_mouse(0x0002)
    time.sleep(0.08)
    _send_mouse(0x0004)


def _mouse_drag(start: tuple[int, int], end: tuple[int, int], *, steps: int = 36,
                mid_screenshot: Path | None = None) -> None:
    import pyautogui
    pyautogui.moveTo(int(start[0]), int(start[1]), duration=0.2)
    time.sleep(0.35)
    pyautogui.mouseDown(button='left')
    time.sleep(0.45)
    pyautogui.moveTo(int(end[0]), int(end[1]), duration=1.6, tween=pyautogui.easeInOutQuad)
    time.sleep(0.6)
    if mid_screenshot is not None:
        try:
            from PIL import ImageGrab
            ImageGrab.grab().save(mid_screenshot)
        except Exception:
            pass
    pyautogui.mouseUp(button='left')
    time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path,
                        default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx' / 'Axx.exe')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=9233)
    parser.add_argument('--timeout', type=float, default=60.0)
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

    from playwright.sync_api import sync_playwright

    exe_sha = _sha256_file(args.executable)
    receipt = {
        'kind': 'SPACES_INSTALLED_NATIVE_DRAG_PROBE',
        'result': 'PENDING',
        'installed_exe': str(args.executable),
        'installed_exe_sha256': exe_sha,
        'data_scope': 'isolated-temp-profile',
        'input_source': 'real Win32 mouse input from Windows Explorer to installed Axx Notch',
    }
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        isolated_local = temp / 'localappdata'
        isolated_local.mkdir()
        fixture_dir = temp / 'AxxDragFixtureFolder'
        fixture_dir.mkdir()
        fixture = fixture_dir / 'AXXDragFixture.txt'
        fixture.write_text('AXX native drag fixture\n', encoding='utf-8')
        session_file = temp / 'axx-owner-session.json'
        previous_local = os.environ.get('LOCALAPPDATA')
        previous_webview = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')
        os.environ['LOCALAPPDATA'] = str(isolated_local)
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (
            f'--remote-debugging-port={args.port} --remote-allow-origins=*')
        launched = None
        explorer_hwnd = None
        previous_foreground = user32.GetForegroundWindow()
        try:
            launched = _launch_installed_axx(args.executable, session_file, timeout_s=args.timeout)
            port = int(launched['session']['port'])
            token = str(launched['session']['token'])
            status = _http_json(port, token, 'GET', '/axx-api/status', timeout=10.0)
            receipt['axx_version'] = (launched.get('session') or {}).get('version') or status.get('version')
            receipt['instance_id'] = status.get('instance_id')
            axx_pid = int(launched['proc'].pid)
            receipt['axx_pid'] = axx_pid
            try:
                receipt['axx_children'] = [p.pid for p in psutil.Process(axx_pid).children(recursive=True)]
            except Exception as exc:
                receipt['axx_children_error'] = str(exc)[:120]

            # Native Explorer window with one fixture file.
            before_windows = _explorer_windows()
            subprocess.Popen(['explorer.exe', str(fixture_dir)])
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and explorer_hwnd is None:
                new = _explorer_windows() - before_windows
                for hwnd in new:
                    title = win32gui.GetWindowText(hwnd)
                    if fixture_dir.name.lower() in title.lower() or 'AxxDragFixtureFolder' in title:
                        explorer_hwnd = hwnd
                        break
                if explorer_hwnd is None and new:
                    explorer_hwnd = next(iter(new))
                if explorer_hwnd is None:
                    time.sleep(0.4)
            if explorer_hwnd is None:
                raise RuntimeError('Explorer fixture window did not appear')
            win32gui.ShowWindow(explorer_hwnd, win32con.SW_RESTORE)
            win32gui.SetWindowPos(explorer_hwnd, win32con.HWND_TOPMOST, 20, 520, 900, 440,
                                  win32con.SWP_SHOWWINDOW)
            time.sleep(0.5)
            receipt['explorer_foreground'] = _force_foreground(explorer_hwnd)
            receipt['foreground_hwnd'] = int(user32.GetForegroundWindow())
            rect = _uia_rect(explorer_hwnd, [fixture.name, fixture.stem])
            receipt['explorer'] = {
                'hwnd': int(explorer_hwnd),
                'title': win32gui.GetWindowText(explorer_hwnd),
                'window_rect': list(win32gui.GetWindowRect(explorer_hwnd)),
                'fixture_name': fixture.name,
                'fixture_sha256': _sha256_file(fixture),
                'item_rect': list(rect) if rect else None,
            }
            if rect is None:
                raise RuntimeError('Explorer fixture file item not found through UI Automation')
            # The UIA row spans its columns; its center is inside the widened details view.
            start = (int(rect[0] + rect[2] / 2), int(rect[1] + rect[3] / 2))
            _click(*start)
            time.sleep(0.35)
            receipt['file_selected_by_click'] = True

            page = None
            with sync_playwright() as pw:
                browser = None
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline and page is None:
                    try:
                        browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{args.port}')
                        for context in browser.contexts:
                            for candidate in context.pages:
                                if 'Axx.html' in candidate.url:
                                    page = candidate
                                    break
                        if page is None:
                            browser.close()
                            browser = None
                    except Exception:
                        browser = None
                    if page is None:
                        time.sleep(1.0)
                if page is None:
                    raise RuntimeError('Installed WebView2 CDP page did not become available')
                page.wait_for_function('() => window.Axx && Axx.notch && Axx.notch.getState', timeout=60000)
                # Ensure Notch is docked and open the production portal view.
                setup = page.evaluate("""() => {
                  const prefs = Axx.notch.getPreferences();
                  if (!prefs.enabled || !Axx.notch.isDocked()) {
                    Axx.notch.setPreferences({...prefs, enabled: true, rememberStableMode: true, lastStablePhysical: 'docked'});
                    if (Axx.notch.dockNow) Axx.notch.dockNow();
                  }
                  Axx.notch.wakeFromIdleFade?.(false);
                  return {prefs: Axx.notch.getPreferences(), state: Axx.notch.getState(), docked: Axx.notch.isDocked()};
                }""")
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if page.evaluate('() => Axx.notch.isDocked()'):
                        break
                    time.sleep(0.25)
                page.evaluate("""() => {
                  Axx.notch.dispatch({type:'SET_CONTENT_MODE', content:'portal', size:'expanded'});
                  Axx.notch.wakeFromIdleFade?.(false);
                }""")
                time.sleep(0.7)
                hit_update = page.evaluate("""async () => {
                  const before = {regions: Axx.resident?.interactiveRegions?.(), notch: Axx.notch.interactiveRegions?.()};
                  let ack = null, manualError = null;
                  try {
                    const stageRect = Axx.app.renderer.canvas.getBoundingClientRect();
                    const regions = Axx.resident?.interactiveRegions?.() || Axx.notch.interactiveRegions?.() || [];
                    const mask = {width: stageRect.width, height: stageRect.height, cols: 8, rows: 8, bits: Array(64).fill(0)};
                    ack = await Axx.app.bridge.hit(mask, stageRect, regions);
                  } catch (e) { manualError = String(e.message || e); }
                  if (Axx.app?.updateHitMap) await Axx.app.updateHitMap();
                  await new Promise(r => setTimeout(r, 350));
                  return {before, ack, manualError, hitRevision: Axx.notch?.getHitRevision?.(),
                          stateRevision: {epoch: Axx.notch?.getState?.().dockEpoch, revision: Axx.notch?.getState?.().geometryRevision},
                          after: {regions: Axx.resident?.interactiveRegions?.(), notch: Axx.notch.interactiveRegions?.()}};
                }""")
                receipt['hit_map_update'] = hit_update
                tauri_probe = page.evaluate("""() => {
                  window.__omegaDragEvents = [];
                  window.__omegaHtmlDrag = [];
                  for (const n of ['dragenter','dragover','drop','dragleave']) {
                    window.addEventListener(n, e => window.__omegaHtmlDrag.push({name:n, x:e.clientX, y:e.clientY, files:(e.dataTransfer?.files?.length)||0}), true);
                  }
                  window.__omegaDragListener = {available: false, errors: []};
                  if (typeof window.__TAURI__?.event?.listen === 'function') {
                    window.__omegaDragListener.available = true;
                    for (const name of ['tauri://drag-enter','tauri://drag-over','tauri://drag-drop','tauri://drag-leave']) {
                      window.__TAURI__.event.listen(name, ev => window.__omegaDragEvents.push({name, payload: ev?.payload}))
                        .catch(e => window.__omegaDragListener.errors.push(name + ':' + String(e?.message || e)));
                    }
                  }
                  return {tauri: typeof window.__TAURI__, listen: typeof window.__TAURI__?.event?.listen,
                          listener: window.__omegaDragListener};
                }""")
                receipt['tauri_listener'] = tauri_probe
                time.sleep(0.3)
                geometry = page.evaluate("""() => {
                  const el = document.getElementById('axx-notch-shell');
                  const r = el ? el.getBoundingClientRect() : null;
                  return {rect: r ? {left:r.left, top:r.top, width:r.width, height:r.height, right:r.right, bottom:r.bottom} : null,
                          dpr: window.devicePixelRatio || 1, inner: {w: window.innerWidth, h: window.innerHeight},
                          screen: {x: window.screenX, y: window.screenY},
                          state: Axx.notch.getState(), docked: Axx.notch.isDocked(),
                          shell_text: el ? el.innerText.slice(0, 500) : ''};
                }""")
                receipt['notch'] = {'setup': setup, 'geometry': geometry}
                notch = geometry.get('rect')
                if not notch or not geometry.get('docked'):
                    raise RuntimeError('Installed Notch did not become docked with measurable geometry')
                dpr = float(geometry.get('dpr') or 1.0)
                # Window is at screen (0,0); convert CSS coordinates to physical DPI-aware pixels.
                # PORTAL_DRAG_ENTER switches a docked Notch from expanded to the
                # compact/peek strip at the top; the drop must land inside that
                # strip (top center), not at the old expanded y coordinate.
                target = (
                    int(round((geometry['screen']['x'] + notch['left'] + notch['width'] / 2) * dpr)),
                    int(round((geometry['screen']['y'] + notch['top'] + 14) * dpr)),
                )
                receipt['explorer_foreground_after_notch'] = bool(user32.GetForegroundWindow() == explorer_hwnd)
                receipt['foreground_before_drag'] = int(user32.GetForegroundWindow())
                receipt['drag'] = {'start_screen': list(start), 'target_screen': list(target),
                                   'notch_css': notch, 'dpr': dpr}
                try:
                    from PIL import ImageGrab
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    ImageGrab.grab().save(args.output.parent / 'before_drag.png')
                except Exception:
                    pass
                # Diagnose which top-level HWND is under the drop point after the hit-test loop settles.
                _send_mouse(0, *target)
                time.sleep(0.5)
                under = win32gui.WindowFromPoint(target)
                receipt['window_under_target'] = {
                    'hwnd': int(under), 'class': win32gui.GetClassName(under),
                    'title': win32gui.GetWindowText(under)}
                try:
                    _pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(under, ctypes.byref(_pid))
                    import psutil as _ps
                    _proc = _ps.Process(int(_pid.value))
                    receipt['window_under_target']['pid'] = int(_pid.value)
                    receipt['window_under_target']['process'] = _proc.name()
                    receipt['window_under_target']['in_axx_tree'] = (
                        int(_pid.value) == receipt.get('axx_pid')
                        or int(_pid.value) in set(receipt.get('axx_children') or []))
                    try:
                        receipt['window_under_target']['parent_chain'] = []
                        curp = _proc
                        while curp is not None and len(receipt['window_under_target']['parent_chain']) < 5:
                            receipt['window_under_target']['parent_chain'].append((curp.pid, curp.name()))
                            curp = curp.parent()
                    except Exception:
                        pass
                except Exception as exc:
                    receipt['window_under_target']['pid_error'] = f'{type(exc).__name__}: {exc}'
                axx_windows = []

                def _enum_axx(h, _):
                    if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) == 'Axx':
                        u32 = ctypes.windll.user32
                        u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
                        ex = u32.GetWindowLongPtrW(h, -20)
                        axx_windows.append({'hwnd': int(h), 'rect': list(win32gui.GetWindowRect(h)),
                                            'exstyle': hex(ex & 0xffffffffffffffff),
                                            'transparent': bool(ex & 0x20), 'topmost': bool(ex & 0x8)})
                    return True
                win32gui.EnumWindows(_enum_axx, None)
                receipt['axx_windows_at_target'] = axx_windows
                _send_mouse(0, *start)
                time.sleep(0.25)
                # Real Windows mouse drag Explorer -> Notch.
                _mouse_drag(start, target, mid_screenshot=args.output.parent / 'mid_drag.png')
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                receipt['cursor_after_drag'] = [int(pt.x), int(pt.y)]
                try:
                    from PIL import ImageGrab
                    ImageGrab.grab().save(args.output.parent / 'after_drag.png')
                except Exception:
                    pass
                # Wait for the native Tauri drag-drop event to update the installed Notch portal DOM.
                try:
                    page.wait_for_function(
                        "() => { const t = document.getElementById('axx-notch-shell')?.innerText || ''; "
                        "return t.includes('Archivo recibido') || t.includes('AXXDragFixture.txt'); }",
                        timeout=8000)
                except Exception:
                    pass
                observed = page.evaluate("""() => {
                  const shell = document.getElementById('axx-notch-shell');
                  const text = shell?.innerText || '';
                  return {
                    has_receipt: text.includes('Archivo recibido') || text.includes('listo para usar'),
                    has_fixture: text.includes('AXXDragFixture.txt'),
                    receipt_text: (document.querySelector('.notch-portal-receipt')?.innerText || '').slice(0, 200),
                    shelf_items: Array.from(document.querySelectorAll('.notch-shelf-item')).map(e => e.innerText.slice(0, 160)),
                    shell_text_tail: text.slice(-600),
                    state: Axx.notch.getState(),
                  };
                }""")
                receipt['drop_observed'] = observed
                try:
                    ole32 = ctypes.windll.ole32
                    ole32.RevokeDragDrop.argtypes = [wintypes.HWND]
                    ole32.RevokeDragDrop.restype = ctypes.c_long
                    children = []
                    if axx_windows:
                        def _enum_child(ch, _):
                            children.append(int(ch))
                            return True
                        win32gui.EnumChildWindows(axx_windows[0]['hwnd'], _enum_child, None)
                    checked = []
                    for h in [*(axx_windows[0]['hwnd'] for _ in [0] if axx_windows), *children]:
                        if h not in children and axx_windows and h != axx_windows[0]['hwnd']:
                            continue
                        try:
                            hr = int(ole32.RevokeDragDrop(h))
                            checked.append({'hwnd': h, 'class': win32gui.GetClassName(h),
                                            'rect': list(win32gui.GetWindowRect(h)), 'revoke_hresult': hr})
                        except Exception:
                            pass
                    receipt['ole_drop_target_check'] = {
                        'under_hresult': int(ole32.RevokeDragDrop(under)),
                        'registered_children': [c for c in checked if c['revoke_hresult'] == 0],
                        'checked_count': len(checked),
                        'sample': checked[:12],
                    }
                except Exception as exc:
                    receipt['ole_drop_target_check'] = f'error: {type(exc).__name__}: {exc}'
                try:
                    receipt['tauri_drag_events'] = page.evaluate('() => window.__omegaDragEvents || []')[-12:]
                    receipt['html_drag_events'] = page.evaluate('() => window.__omegaHtmlDrag || []')[-12:]
                except Exception as exc:
                    receipt['tauri_drag_events'] = f'error: {type(exc).__name__}'
                receipt['native_drag_delivered'] = bool(
                    observed.get('has_receipt') and observed.get('has_fixture')
                    and any('AXXDragFixture.txt' in item for item in observed.get('shelf_items') or []))
                receipt['result'] = 'PASS' if receipt['native_drag_delivered'] else 'FAIL'
                if browser is not None:
                    browser.close()
        except Exception as exc:
            receipt['result'] = 'FAIL'
            receipt['error'] = f'{type(exc).__name__}: {exc}'[:700]
        finally:
            try:
                if explorer_hwnd:
                    win32gui.PostMessage(explorer_hwnd, win32con.WM_CLOSE, 0, 0)
            except Exception:
                pass
            try:
                if previous_foreground and user32.IsWindow(previous_foreground):
                    user32.SetForegroundWindow(previous_foreground)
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
            if previous_webview is None:
                os.environ.pop('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', None)
            else:
                os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = previous_webview

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'output': str(args.output),
                      'native_drag_delivered': receipt.get('native_drag_delivered'),
                      'receipt_text': (receipt.get('drop_observed') or {}).get('receipt_text'),
                      'error': receipt.get('error')}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
