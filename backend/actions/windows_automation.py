"""Bounded Windows window observation and UI Automation helpers.

UIA runs in a short-lived, dedicated MTA PowerShell process. The script is a
packaged constant; requests are JSON on stdin and never become PowerShell code.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import base64
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time
import threading
import uuid
from urllib.parse import urlsplit, parse_qs

MAX_WINDOWS = 512
MAX_CONTROLS = 250
MAX_UITEXT = 8192
UIA_TIMEOUT_SECONDS = 8
FIND_TIMEOUT_SECONDS = 9
PRESS_TIMEOUT_SECONDS = 5
SPARE_WRITER_SECONDS = 60
OBSERVATION_SESSION_ID = str(uuid.uuid4())
OBSERVATION_MAX_AGE = 15.0
RESIDENT_READS = ('capture', 'read_content', 'inspect', 'locate_tabs', 'find_named', 'focused_edit')
_observations = {}
_observation_lock = threading.Lock()


def redact_protected_controls(result):
    """Drop protected rows and any aggregate derived before the UIA boundary."""
    controls = result.get('controls') or []
    if not any(row.get('is_password') for row in controls):
        return
    result['controls'] = [row for row in controls if not row.get('is_password')]
    if not any(row.get('control_id') == result.get('focused_control_id') for row in result['controls']):
        result['focused_control_id'] = None
    for key in ('text_fragments', 'text', 'links'):
        result.pop(key, None)


def _remember_observation(result):
    redact_protected_controls(result)
    with _observation_lock:
        now = time.monotonic()
        for key in list(_observations):
            if now - _observations[key]['observation']['completed_monotonic'] > OBSERVATION_MAX_AGE:
                del _observations[key]
        while len(_observations) >= 64:
            del _observations[next(iter(_observations))]
        _observations[result['observation']['observation_id']] = copy.deepcopy({k:v for k,v in result.items() if k != 'native_capture'})


def observe_geometry(window_id):
    from backend.magic_pen import monitors, physical_dpi_context
    class GuiThreadInfo(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('flags', wintypes.DWORD),
                    *[(name, wintypes.HWND) for name in ('active', 'focus', 'capture', 'menu', 'move', 'caret')],
                    ('caret_rect', wintypes.RECT)]
    with physical_dpi_context() as user:
        user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetWindowThreadProcessId.restype = wintypes.DWORD
        user.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GuiThreadInfo)]
        user.GetForegroundWindow.restype = wintypes.HWND
        user.IsIconic.argtypes = [wintypes.HWND]
        rect = wintypes.RECT()
        if not user.GetWindowRect(wintypes.HWND(window_id), ctypes.byref(rect)):
            raise ValueError('La geometría de ventana no está disponible.')
        pid = wintypes.DWORD()
        thread = user.GetWindowThreadProcessId(wintypes.HWND(window_id), ctypes.byref(pid))
        info = GuiThreadInfo(); info.cbSize = ctypes.sizeof(info)
        focused = int(info.focus or 0) if user.GetGUIThreadInfo(thread, ctypes.byref(info)) else None
        dpi = None
        try:
            user.GetDpiForWindow.argtypes = [wintypes.HWND]
            user.GetDpiForWindow.restype = wintypes.UINT
            measured = int(user.GetDpiForWindow(wintypes.HWND(window_id)))
            if measured > 0:
                dpi = measured
        except (AttributeError, OSError):
            pass
        return {'window_bounds': {'x': rect.left, 'y': rect.top, 'width': rect.right-rect.left, 'height': rect.bottom-rect.top},
                'pid': pid.value, 'dpi': dpi,
                'monitors': monitors(), 'focus_hwnd': focused, 'foreground_window_id': int(user.GetForegroundWindow() or 0),
                'minimized': bool(user.IsIconic(wintypes.HWND(window_id)))}


def process_started(pid):
    _, kernel = _windows_api()
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)]*4]
    handle = kernel.OpenProcess(0x1000, False, _positive_int(pid, 'pid'))
    if not handle:
        raise ValueError('No se pudo verificar la instancia del proceso.')
    try:
        created, ended, cpu_kernel, cpu_user = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(ended), ctypes.byref(cpu_kernel), ctypes.byref(cpu_user)):
            raise ValueError('No se pudo verificar el inicio del proceso.')
        return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


def get_observation(observation_id, window_id, expected_pid, *, max_age=OBSERVATION_MAX_AGE):
    """Resolve a backend-issued reference, never a client-asserted timestamp."""
    if not isinstance(observation_id, str) or not 0 < max_age <= OBSERVATION_MAX_AGE:
        raise ValueError('Referencia de observación inválida.')
    with _observation_lock:
        result = copy.deepcopy(_observations.get(observation_id))
    if not result:
        raise ValueError('STALE_OBSERVATION: vuelve a observar la ventana.')
    observed = result['observation']
    age = time.monotonic() - observed['completed_monotonic']
    if (observed['session_id'] != OBSERVATION_SESSION_ID or not 0 <= age <= max_age
            or observed['window_id'] != window_id or observed['pid'] != expected_pid):
        raise ValueError('STALE_OBSERVATION: cambió la sesión, el objetivo o la observación venció.')
    return result


def verified_pointing_metadata(pointing, observation):
    """Revalidate backend UIA provenance; never capture or dispatch host input."""
    if not isinstance(pointing, dict) or not isinstance(observation, dict):
        raise ValueError('Se requiere un objetivo y observación UIA.')
    hwnd = _positive_int(observation.get('window_id'), 'window_id')
    pid = _positive_int(observation.get('pid'), 'pid')
    result = get_observation(observation.get('observation_id'), hwnd, pid, max_age=10.0)
    obs = result['observation']
    if (pointing.get('status') != 'found' or pointing.get('source') != 'uia'
            or result.get('truncated') or not obs.get('process_started')
            or obs.get('coordinate_system') != 'physical_virtual_desktop_pixels'):
        raise ValueError('La observación no acredita el objetivo UIA completo.')
    current = observe_geometry(hwnd)
    if (current.get('pid') != pid or current.get('minimized')
            or process_started(pid) != obs['process_started']
            or any(current.get(k) != obs.get(k) for k in ('window_bounds', 'monitors', 'dpi'))):
        raise ValueError('STALE_OBSERVATION: identidad o geometría cambiaron.')
    dpi = current.get('dpi')
    if type(dpi) is not int or dpi <= 0:
        raise ValueError('DPI de ventana no verificado.')
    controls = [c for c in result.get('controls', []) if c.get('control_id') == pointing.get('control_id')]
    if (not pointing.get('control_id') or len(controls) != 1 or not controls[0].get('enabled')
            or controls[0].get('offscreen') or controls[0].get('is_password')
            or controls[0].get('bounds') != pointing.get('bounds')):
        raise ValueError('El control no está acreditado por la observación.')
    point = pointing.get('point') or {}
    if not all(type(point.get(k)) in (int, float) and math.isfinite(point[k]) for k in ('x', 'y')):
        raise ValueError('Punto físico inválido.')
    def contains(rect):
        return (isinstance(rect, dict)
                and all(type(rect.get(k)) in (int, float) and math.isfinite(rect[k]) for k in ('x', 'y', 'width', 'height'))
                and rect['width'] > 0 and rect['height'] > 0
                and rect['x'] <= point['x'] < rect['x'] + rect['width']
                and rect['y'] <= point['y'] < rect['y'] + rect['height'])
    if not contains(controls[0]['bounds']) or not contains(current.get('window_bounds')):
        raise ValueError('Punto fuera del control o ventana observados.')
    monitors = [m for m in current.get('monitors', []) if m.get('id') and contains(m)]
    remaining = 10.0 - (time.monotonic() - obs['completed_monotonic'])
    if len(monitors) != 1 or not 0 < remaining <= 10:
        raise ValueError('Monitor ambiguo o referencia caducada.')
    monitor = monitors[0]
    return {'observation_id': obs['observation_id'], 'window_id': hwnd, 'pid': pid,
            'monitor_id': monitor['id'], 'dpi': dpi,
            'point': copy.deepcopy(point), 'bounds': copy.deepcopy(pointing['bounds']),
            'monitor_origin': {'x': monitor['x'], 'y': monitor['y']},
            'surface_width': monitor['width'], 'surface_height': monitor['height'],
            'coordinate_system': 'physical_virtual_desktop_pixels',
            'expires_at_ms': int(time.time() * 1000 + remaining * 1000),
            'label': str(controls[0].get('name') or controls[0].get('label') or '')[:120],
            'source': 'uia', 'verified_target': True}


def validate_control_state(window_id, expected_pid, control_id, observation_id, pattern, value):
    """Validate before taking focus, then revalidate again immediately before dispatch."""
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if pattern == 'Value':
        valid = isinstance(value, str) and len(value) <= MAX_UITEXT and '\x00' not in value
        if valid:
            value.encode('utf-16-le')
    elif pattern in ('Toggle', 'SelectionItem'):
        valid = type(value) is bool
    elif pattern == 'ExpandCollapse':
        valid = value in ('expanded', 'collapsed')
    elif pattern == 'RangeValue':
        valid = type(value) in (int, float) and math.isfinite(value)
    elif pattern == 'Scroll':
        valid = (isinstance(value, dict) and set(value) == {'horizontal', 'vertical'}
                 and all(type(v) in (int, float) and math.isfinite(v) and (v == -1 or 0 <= v <= 100) for v in value.values()))
    else:
        valid = False
    if not valid:
        raise ValueError('Patrón o estado UIA no compatible.')
    observed = get_observation(observation_id, window_id, expected_pid)
    matches = [c for c in observed.get('controls', []) if c.get('control_id') == control_id]
    if observed.get('truncated') or len(matches) != 1:
        raise ValueError('La observación está incompleta o el control no es único.')
    control = matches[0]
    if pattern not in control.get('patterns', []) or not control.get('enabled') or control.get('offscreen'):
        raise ValueError('El control observado no admite esta acción.')
    observation = observed['observation']
    if observation.get('minimized') or not observation.get('process_started') or not observation.get('window_bounds'):
        raise ValueError('La observación no acredita identidad y geometría del proceso.')
    return {'operation': 'set_state', 'window_id': window_id, 'pid': expected_pid,
                 'control_id': control_id, 'pattern': pattern, 'state': value,
                 'expected_title': observed['window_title'], 'expected_name': control.get('name', ''),
                 'expected_process_started': observation['process_started'],
                 '_observation_deadline': observation['completed_monotonic'] + OBSERVATION_MAX_AGE,
            'expected_bounds': observation['window_bounds']}


def set_control_state(window_id, expected_pid, control_id, observation_id, pattern, value, cancelled=None):
    """Set an observed UIA state and require native readback of that state."""
    return _uia(validate_control_state(window_id, expected_pid, control_id, observation_id, pattern, value), cancelled=cancelled)


def read_control_grid(window_id, expected_pid, control_id, observation_id, row=0, column=0, rows=10, columns=10, cancelled=None):
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if (any(type(v) is not int or v < 0 for v in (row, column))
            or any(type(v) is not int or not 1 <= v <= 20 for v in (rows, columns)) or rows*columns > 200):
        raise ValueError('Lectura de tabla fuera de límites: máximo 20 por eje y 200 celdas.')
    observed = get_observation(observation_id, window_id, expected_pid)
    matches = [c for c in observed.get('controls', []) if c.get('control_id') == control_id]
    if observed.get('truncated') or len(matches) != 1 or 'Grid' not in matches[0].get('patterns', []):
        raise ValueError('No se observó una tabla única con GridPattern.')
    identity = observed['observation']
    if not identity.get('process_started') or not identity.get('window_bounds'):
        raise ValueError('La observación no acredita identidad y geometría del proceso.')
    return _uia({'operation': 'read_grid', 'window_id': window_id, 'pid': expected_pid, 'control_id': control_id,
                 'row': row, 'column': column, 'rows': rows, 'columns': columns,
                 'expected_title': observed['window_title'], 'expected_name': matches[0].get('name', ''),
                 '_observation_deadline': identity['completed_monotonic'] + OBSERVATION_MAX_AGE,
                 'expected_process_started': identity['process_started'], 'expected_bounds': identity['window_bounds']}, cancelled=cancelled)


class UncertainEffect(ValueError):
    """A dispatched write has no confirmed postcondition; never retry automatically."""


def process_name(pid):
    _, kernel = _windows_api()
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle: return ''
    try:
        name = ctypes.create_unicode_buffer(32768); size = wintypes.DWORD(len(name))
        return Path(name.value).name.lower() if kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)) else ''
    finally:
        kernel.CloseHandle(handle)


def _positive_int(value, label):
    if type(value) is not int or value <= 0 or value > 0xFFFFFFFFFFFFFFFF:
        raise ValueError(f"{label} inválido")
    return value


def _windows_api():
    if os.name != 'nt':
        raise ValueError('El control de ventanas requiere Windows.')
    user = ctypes.WinDLL('user32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    user.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user.EnumWindows.restype = wintypes.BOOL
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.IsWindowVisible.restype = wintypes.BOOL
    user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user.GetWindowTextLengthW.restype = ctypes.c_int
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.restype = ctypes.c_int
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wintypes.HWND
    user.IsWindow.argtypes = [wintypes.HWND]
    user.IsWindow.restype = wintypes.BOOL
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    user.SetForegroundWindow.restype = wintypes.BOOL
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user.AttachThreadInput.restype = wintypes.BOOL
    user.BringWindowToTop.argtypes = [wintypes.HWND]
    user.BringWindowToTop.restype = wintypes.BOOL
    user.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    user.SwitchToThisWindow.restype = None
    user.IsIconic.argtypes = [wintypes.HWND]
    user.IsIconic.restype = wintypes.BOOL
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.ShowWindow.restype = wintypes.BOOL
    user.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
    user.keybd_event.restype = None
    kernel.GetCurrentProcessId.argtypes = []
    kernel.GetCurrentProcessId.restype = wintypes.DWORD
    kernel.GetCurrentThreadId.argtypes = []
    kernel.GetCurrentThreadId.restype = wintypes.DWORD
    return user, kernel


_dwm = None


def _cloaked(hwnd):
    """DWM-cloaked windows (Widgets board, suspended UWP apps, other virtual desktops) report visible but are not on screen."""
    global _dwm
    try:
        if _dwm is None:
            _dwm = ctypes.WinDLL('dwmapi')
            _dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            _dwm.DwmGetWindowAttribute.restype = ctypes.c_long
        value = wintypes.DWORD()
        return _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(value), ctypes.sizeof(value)) == 0 and value.value != 0  # DWMWA_CLOAKED
    except (OSError, AttributeError):
        return False


def list_windows(*, include_untitled=False, include_titles=True):
    """Return visible top-level windows with ephemeral HWND/PID identity."""
    if type(include_untitled) is not bool or type(include_titles) is not bool:raise ValueError('Alcance de ventanas inválido.')
    user, kernel = _windows_api()
    foreground = int(user.GetForegroundWindow() or 0)
    rows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        if not user.IsWindowVisible(hwnd) or _cloaked(hwnd):
            return True
        title_value = ''
        if include_titles:
            title_len = min(max(user.GetWindowTextLengthW(hwnd), 0), 2048)
            if title_len == 0 and not include_untitled:
                return True
            title = ctypes.create_unicode_buffer(title_len + 1)
            user.GetWindowTextW(hwnd, title, len(title))
            title_value = title.value
        class_name = ctypes.create_unicode_buffer(256)
        user.GetClassNameW(hwnd, class_name, len(class_name))
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            rows.append({'window_id': int(hwnd), 'pid': int(pid.value), 'title': title_value,
                         'class_name': class_name.value, 'foreground': int(hwnd) == foreground})
        return len(rows) < MAX_WINDOWS

    callback = callback_type(visit)
    if not user.EnumWindows(callback, 0):
        error = ctypes.get_last_error()
        if error:
            raise ctypes.WinError(error)
    return rows[:MAX_WINDOWS]


def read_window_title(window_id, expected_pid, expected_process_started, cancelled=None):
    """Read only the selected HWND's title, with PID/birth and cancellation checks."""
    window_id, expected_pid = _positive_int(window_id, 'window_id'), _positive_int(expected_pid, 'pid')
    if not isinstance(expected_process_started, str) or not 1 <= len(expected_process_started) <= 80:
        raise ValueError('Falta la instancia observada del proceso.')
    if cancelled is not None and cancelled.is_set():raise ValueError('Lectura de título cancelada.')
    user, _ = _windows_api()
    def identity():
        if cancelled is not None and cancelled.is_set():raise ValueError('Lectura de título cancelada.')
        actual_pid = wintypes.DWORD()
        if (not user.IsWindow(window_id) or not user.GetWindowThreadProcessId(window_id, ctypes.byref(actual_pid))
                or actual_pid.value != expected_pid or process_started(expected_pid) != expected_process_started):
            raise ValueError('Cambió la ventana o instancia de proceso autorizada.')
    identity()
    length = user.GetWindowTextLengthW(window_id)
    if not 0 <= length <= 2048:raise ValueError('El título autorizado excede el límite de lectura.')
    title = ctypes.create_unicode_buffer(length + 1)
    copied = user.GetWindowTextW(window_id, title, len(title))
    identity()
    if copied != length or user.GetWindowTextLengthW(window_id) != copied:
        raise ValueError('El título cambió durante la lectura.')
    return title.value


def read_clipboard_text(*, max_characters=8192, cancelled=None):
    """Read a consented snapshot in the cancellable worker, never change the clipboard."""
    if type(max_characters) is not int or not 1 <= max_characters <= 100000:
        raise ValueError('El límite del portapapeles debe estar entre 1 y 100000 caracteres.')
    result = _uia({'operation':'clipboard', 'max_characters':max_characters}, cancelled=cancelled, timeout=5)
    if (not {'sequence_number', 'available', 'text'} <= set(result)
            or type(result.get('sequence_number')) is not int or not 0 <= result['sequence_number'] <= 0xffffffff
            or type(result.get('available')) is not bool
            or result['available'] != isinstance(result.get('text'), str)
            or result['text'] is not None and not isinstance(result['text'], str)
            or isinstance(result.get('text'), str) and len(result['text']) > max_characters):
        raise ValueError('El worker devolvió una lectura de portapapeles inválida.')
    return {key:result[key] for key in ('sequence_number','available','text')}


def close_window(window_id, expected_pid, cancelled=None, expected_title=None, expected_process_started=None):
    """Ask one observed window to close; never terminate its process."""
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if (not isinstance(expected_process_started, str) or not expected_process_started.strip()
            or len(expected_process_started) > 80 or '\x00' in expected_process_started):
        raise ValueError('El cierre requiere la instancia observada del proceso; solicita una observación nueva.')
    birth = expected_process_started
    if expected_title is not None and (not isinstance(expected_title, str)
            or not expected_title.strip() or len(expected_title) > 2048 or '\x00' in expected_title):
        raise ValueError('El título observado de la ventana no es válido.')
    user, _ = _windows_api()
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    current = next((row for row in list_windows() if row['window_id'] == window_id and row['pid'] == expected_pid), None)
    if not current:
        raise ValueError('La ventana observada ya no existe o cambió de proceso.')
    process = process_name(expected_pid).casefold()
    # File Explorer folder windows (CabinetWClass) are ordinary application windows:
    # closing one with WM_CLOSE never terminates the shared shell process.
    explorer_folder = process == 'explorer.exe' and str(current.get('class_name') or '') == 'CabinetWClass'
    if expected_pid == os.getpid() or (process in {'explorer.exe', 'axx.exe', 'axx-backend.exe'} and not explorer_folder):
        raise ValueError('Esta ventana no se cierra mediante el comando general.')
    if cancelled is not None and cancelled.is_set():
        raise ValueError('Cierre cancelado antes de solicitarlo.')
    pid = wintypes.DWORD()
    if (not user.IsWindow(wintypes.HWND(window_id))
            or not user.GetWindowThreadProcessId(wintypes.HWND(window_id), ctypes.byref(pid))
            or pid.value != expected_pid or process_started(expected_pid) != birth):
        raise ValueError('La ventana cambió antes de solicitar el cierre.')
    if expected_title is not None and read_window_title(window_id, expected_pid, birth, cancelled) != expected_title:
        raise ValueError('El título de la ventana cambió; solicita el cierre de nuevo.')
    if cancelled is not None and cancelled.is_set():
        raise ValueError('Cierre cancelado antes de solicitarlo.')
    if not user.PostMessageW(wintypes.HWND(window_id), 0x0010, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        if not any(row['window_id'] == window_id and row['pid'] == expected_pid for row in list_windows()):
            return {'closed': True, 'window_id': window_id, 'pid': expected_pid}
        time.sleep(0.1)
    return {'closed': False, 'window_id': window_id, 'pid': expected_pid}


def _force_foreground_window(user, kernel, window_id):
    """Best-effort focus for a window launched by Axx.

    Windows foreground-lock rejects a plain SetForegroundWindow from a
    background process. Attaching to the foreground thread and using the
    documented ALT unlock lets Axx activate the window it just launched or
    brought back (e.g. an already-running Chrome/Excel window).
    """
    hwnd = wintypes.HWND(window_id)
    if user.IsIconic(hwnd):
        try:
            user.ShowWindow(hwnd, 9)  # SW_RESTORE
        except Exception:
            pass
    if int(user.GetForegroundWindow() or 0) == window_id:
        return True
    current_tid = kernel.GetCurrentThreadId()
    attached = []
    try:
        for _ in range(2):
            foreground = int(user.GetForegroundWindow() or 0)
            foreground_tid = user.GetWindowThreadProcessId(wintypes.HWND(foreground), None) if foreground else 0
            if foreground_tid and foreground_tid != current_tid and foreground_tid not in attached:
                if user.AttachThreadInput(current_tid, foreground_tid, True):
                    attached.append(foreground_tid)
            try:
                user.BringWindowToTop(hwnd)
            except Exception:
                pass
            user.SetForegroundWindow(hwnd)
            if int(user.GetForegroundWindow() or 0) == window_id:
                return True
            # Classic foreground-lock unlock: a synthetic ALT press marks the
            # calling thread as the last input owner for this activation.
            try:
                user.keybd_event(0x12, 0, 0, 0)
                user.keybd_event(0x12, 0, 2, 0)
            except Exception:
                pass
            user.SetForegroundWindow(hwnd)
            if int(user.GetForegroundWindow() or 0) == window_id:
                return True
            try:
                user.SwitchToThisWindow(hwnd, True)
            except Exception:
                pass
            if int(user.GetForegroundWindow() or 0) == window_id:
                return True
            time.sleep(0.05)
    finally:
        for foreground_tid in attached:
            try:
                user.AttachThreadInput(current_tid, foreground_tid, False)
            except Exception:
                pass
    return int(user.GetForegroundWindow() or 0) == window_id


def observe_foreground(expected_title=None, timeout=5.0, before=None, aliases=(), cancelled=None, control=None, expected_process=None, passive=False, processes=()):
    """Observe launch/focus state without inferring app readiness from dispatch."""
    if type(timeout) not in (int, float) or not 0.0 <= timeout <= 10.0:
        raise ValueError('Timeout de observación inválido')
    before_ids = {row['window_id']: row.get('pid') for row in (before or [])
                  if isinstance(row, dict) and type(row.get('window_id')) is int}
    expected_values = [_normalize(value) for value in (expected_title, *aliases) if isinstance(value, str) and value.strip()]
    deadline = time.monotonic() + timeout
    latest = None
    while True:
        if cancelled is not None and cancelled.is_set():
            raise ValueError('Observación cancelada antes de confirmar el foco.')
        windows = list_windows()
        if expected_process:
            candidates = [row for row in windows if process_name(row['pid']).casefold() == expected_process.casefold()]
            fresh = [row for row in candidates if row['window_id'] not in before_ids
                     or before_ids[row['window_id']] not in (None, row['pid'])]
            titled = [row for row in candidates if str(row.get('title') or '').strip()]
            selected = fresh or titled or candidates
            active = [row for row in selected if row['foreground']]
            target = (active[0] if active else fresh[0] if fresh else titled[0] if titled
                      else selected[0] if selected else None)
            if target:
                birth = process_started(target['pid'])
                if process_name(target['pid']).casefold() != expected_process.casefold():
                    raise ValueError('El proceso de la ventana cambió antes de confirmar el foco.')
                if not target['foreground'] and not passive:
                    try:
                        focus_window(target['window_id'], target['pid'], control, expected_process_started=birth)
                    except ValueError:
                        if cancelled is not None and cancelled.is_set():
                            raise
                current = next((row for row in list_windows() if row['window_id'] == target['window_id'] and row['pid'] == target['pid']), None)
                if current and process_started(current['pid']) != birth:
                    current = None
                if current:
                    current = {**current, 'process_name': expected_process, 'process_started': birth}
                ready = bool(current and current['foreground'])
                return {'launch_requested': True, 'window_observed': current is not None, 'foreground_verified': ready,
                        'ready_for_action': ready, 'window': current,
                        'verification': 'process_window_readback' if ready else 'visible_window_observation' if current else 'launch_handoff_only'}
        # A player shows the song as its title, so the program itself counts too.
        def belongs(row):
            return (any(expected in _normalize(row['title']) for expected in expected_values)
                    or bool(processes and str(row.get('title') or '').strip()) and process_name(row['pid']).casefold() in processes)
        matching = [] if expected_process else [row for row in windows if belongs(row)]
        fresh = [row for row in matching if row['window_id'] not in before_ids]
        active = [row for row in matching if row['foreground']]
        # Never pick an arbitrary background window when the requested title
        # matches more than one target. A single foreground, newly opened, or
        # matching window is enough to identify the intended application.
        latest = (active[0] if len(active) == 1 else None if active else
                  fresh[0] if len(fresh) == 1 else None if fresh else
                  matching[0] if len(matching) == 1 else None)
        if latest:
            if not latest['foreground'] and not passive:
                try:
                    focus_window(latest['window_id'], latest['pid'], control)
                except ValueError:
                    if cancelled is not None and cancelled.is_set():
                        raise
                latest = next((row for row in list_windows() if row['window_id'] == latest['window_id'] and row['pid'] == latest['pid']), None)
            break
        if time.monotonic() >= deadline:
            break
        if cancelled is None:
            time.sleep(0.15)
        elif cancelled.wait(0.15):
            raise ValueError('Observación cancelada antes de confirmar el foco.')
    window_observed = latest is not None
    title_matches = bool(latest and belongs(latest))
    window_observed = bool(latest and title_matches)
    foreground_verified = bool(latest and latest.get('foreground') and title_matches)
    ready = foreground_verified
    return {'launch_requested': True, 'window_observed': window_observed,
            'foreground_verified': foreground_verified, 'ready_for_action': ready,
            'window': latest, 'verification': 'foreground_window_observation' if ready else 'visible_window_observation' if window_observed else 'launch_handoff_only'}


def focus_window(window_id, expected_pid, control=None, expected_process_started=None):
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if expected_process_started is not None and (not isinstance(expected_process_started, str)
            or not expected_process_started.strip() or len(expected_process_started) > 80):
        raise ValueError('Falta la instancia observada del proceso.')
    user, kernel = _windows_api()
    hwnd = wintypes.HWND(window_id)
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not user.IsWindow(hwnd) or pid.value != expected_pid:
        raise ValueError('La ventana observada ya no existe o cambió de proceso.')
    if expected_process_started is not None and process_started(expected_pid) != expected_process_started:
        raise ValueError('La instancia del proceso cambió antes de enfocar la ventana.')
    if control is None:
        if not _force_foreground_window(user, kernel, window_id):
            raise ValueError('Windows no concedió el foco; se requiere el dueño de entrada de Axx.')
    else:
        control.focus(window_id, expected_pid)
    deadline = time.monotonic() + 1.0
    while int(user.GetForegroundWindow() or 0) != window_id:
        if control is not None and control.is_set(): raise ValueError('Foco cancelado por entrada local.')
        if time.monotonic() >= deadline: raise ValueError('No se confirmó el foco de la ventana solicitada.')
        time.sleep(.02)
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value != expected_pid or (control is not None and control.is_set()):
        raise ValueError('La identidad o el control cambió durante el enfoque.')
    return {'window_id': window_id, 'pid': expected_pid, 'foreground_verified': True,
            'verification': 'foreground_window_readback'}


def inspect_controls(window_id, expected_pid, cancelled=None):
    return _uia({'operation': 'inspect', 'window_id': _positive_int(window_id, 'window_id'),
                 'pid': _positive_int(expected_pid, 'pid')}, cancelled=cancelled)


def inspect_focused_control(window_id, expected_pid, cancelled=None):
    return _uia({'operation':'focused_edit','window_id':_positive_int(window_id,'window_id'),
                 'pid':_positive_int(expected_pid,'pid')},cancelled=cancelled,timeout=3)


def capture_window(window_id, expected_pid, process_started, cancelled=None):
    return _uia({'operation':'capture','window_id':_positive_int(window_id,'window_id'),
        'pid':_positive_int(expected_pid,'pid'),'expected_process_started':process_started},cancelled=cancelled)


def inspect_browser_controls(window_id, expected_pid, cancelled=None):
    return _uia({'operation': 'inspect_browser', 'window_id': _positive_int(window_id, 'window_id'),
                 'pid': _positive_int(expected_pid, 'pid')}, cancelled=cancelled)


def find_control(window_id, expected_pid, name, cancelled=None):
    """Resolve an exact semantic button label; abstain on incomplete/ambiguous trees."""
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError('Indica el nombre exacto del botón (máximo 200 caracteres).')
    observed = inspect_controls(window_id, expected_pid, cancelled)
    candidates = [row for row in observed.get('controls', [])
                  if row.get('control_type') == 'ControlType.Button'
                  and row.get('enabled') and not row.get('offscreen')
                  and row.get('supports_invoke_pattern') is True
                  and _normalize(row.get('name', '')).strip() == _normalize(name).strip()]
    status = ('ambiguous' if observed.get('truncated') or len(candidates) > 1
              else 'selected' if len(candidates) == 1 else 'not_found')
    return {'selection_status': status, 'candidate': candidates[0] if status == 'selected' else None,
            'candidate_count': len(candidates), 'observation': observed.get('observation'),
            'window_title': observed.get('window_title'), 'truncated': bool(observed.get('truncated')),
            'reason': 'incomplete_observation' if observed.get('truncated') else status,
            'verification': 'semantic_control_selection', 'effect_executed': False}


def find_named(window_id, expected_pid, names=(), *, editable=False, values=False, limit=20, cancelled=None):
    """Usable controls anywhere in the window whose label is, or else contains, one of these cleaned names; all of them without names."""
    if names or editable:
        _warm_writer()
    return _uia({'operation': 'find_named', 'window_id': _positive_int(window_id, 'window_id'), 'pid': _positive_int(expected_pid, 'pid'),
                 'names': [str(name)[:200] for name in names][:4], 'editable': editable, 'values': values, 'limit': limit}, cancelled=cancelled, timeout=FIND_TIMEOUT_SECONDS)


PRESS_ORDER = ('Invoke', 'Toggle', 'ExpandCollapse', 'SelectionItem')


def press_pattern(control):
    """The control's own way of being pressed, or None when only the mouse can do it."""
    kind, patterns = control.get('control_type'), control.get('patterns') or []
    if kind in ('ControlType.Edit', 'ControlType.Document'):
        return None
    order = (('SelectionItem', *PRESS_ORDER) if kind in ('ControlType.TabItem', 'ControlType.ListItem', 'ControlType.TreeItem', 'ControlType.RadioButton', 'ControlType.DataItem')
             else ('Toggle', *PRESS_ORDER) if kind == 'ControlType.CheckBox' else PRESS_ORDER)
    return next((name for name in order if name in patterns and (control.get('state') or {}).get(name) != 'LeafNode'), None)


def _control_write(operation, observed, control, cancelled, **fields):
    identity = observed['observation']
    return _uia({'operation': operation, 'window_id': identity['window_id'], 'pid': identity['pid'], 'control_id': control['control_id'],
                 'expected_title': observed['window_title'], 'expected_name': control.get('name', ''),
                 'expected_process_started': identity['process_started'], 'expected_bounds': identity['window_bounds'],
                 '_observation_deadline': identity['completed_monotonic'] + OBSERVATION_MAX_AGE, **fields}, cancelled=cancelled, timeout=PRESS_TIMEOUT_SECONDS)


def press_control(observed, control, cancelled=None):
    return _control_write('press', observed, control, cancelled, pattern=press_pattern(control))


def append_control_text(observed, control, text, cancelled=None, *, focus_only=False):
    """Add text to one observed box, or only put the cursor there when its value cannot be written safely."""
    return _control_write('append_text', observed, control, cancelled, text=text, focus_only=focus_only)


def read_window_content(window_id, expected_pid, expected_title, cancelled=None, *, full_window=False, timeout=None, native_title=False,
                        include_capture=False, expected_process_started=None):
    if not isinstance(expected_title, str) or not 1 <= len(expected_title) <= 2048:
        raise ValueError('Indica el título observado de la ventana.')
    if type(full_window) is not bool:raise ValueError('Alcance de ventana inválido.')
    if type(native_title) is not bool:raise ValueError('Tipo de título inválido.')
    payload={'operation': 'read_content', 'window_id': _positive_int(window_id, 'window_id'),
             'pid': _positive_int(expected_pid, 'pid'), 'expected_title': expected_title}
    if full_window:payload['include_browser_chrome']=True
    if native_title:payload['expected_native_title']=expected_title
    if type(include_capture) is not bool: raise ValueError('Captura combinada inválida.')
    if include_capture:
        if (not native_title or not isinstance(expected_process_started, str)
                or not expected_process_started.isdecimal() or len(expected_process_started) > 24):
            raise ValueError('La captura combinada requiere la instancia y el título nativos.')
        payload.update(include_capture=True, expected_process_started=expected_process_started)
    if timeout is not None and (type(timeout) not in (int,float) or not 0.25<=timeout<=15):raise ValueError('Tiempo de lectura inválido.')
    result = _uia(payload, cancelled=cancelled, timeout=timeout)
    return summarize_window_content(result)


def summarize_window_content(result):
    """Keep observed text and links; never infer destinations from labels."""
    redact_protected_controls(result)
    lines, links, seen = [], [], set()
    visible = sorted((row for row in result.get('controls', []) if not row.get('offscreen')),
                     key=lambda row: (row.get('bounds', {}).get('y', 0), row.get('bounds', {}).get('x', 0)))
    for row in visible:
        text = row.get('text') or row.get('value') or row.get('name') or ''
        if text and text not in seen:
            lines.append(text); seen.add(text)
        if row.get('control_type') != 'ControlType.Hyperlink': continue
        url = row.get('value', '')
        try: parsed = urlsplit(url)
        except ValueError: continue
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password: continue
        if any(link['url'] == url for link in links): continue
        link = {'title': row.get('text') or row.get('name') or url, 'url': url, 'control_id': row['control_id']}
        video_id = parse_qs(parsed.query).get('v', [''])[0]
        if (parsed.hostname in ('youtube.com', 'www.youtube.com', 'm.youtube.com') and parsed.path == '/watch'
                and row.get('automation_id') == 'video-title' and len(video_id) == 11
                and all(c.isascii() and (c.isalnum() or c in '-_') for c in video_id)):
            link['video_id'] = video_id
        links.append(link)
    text = '\n'.join(lines)
    result.update(text=text[:24000], links=links, observed_at=time.time(),
                  truncated=result.get('truncated', False) or len(text) > 24000,
                  content_status='observed' if lines else 'unavailable')
    return result


def scrape_window_tree(window_id, expected_pid, cancelled=None):
    return _uia({'operation': 'scrape_app', 'window_id': _positive_int(window_id, 'window_id'),
                 'pid': _positive_int(expected_pid, 'pid')}, cancelled=cancelled)


def locate_tabs(window_id, expected_pid, cancelled=None):
    """The browser's own tabs and which one is in front; never the tabs a page draws, never their names."""
    return _uia({'operation': 'locate_tabs', 'window_id': _positive_int(window_id, 'window_id'),
                 'pid': _positive_int(expected_pid, 'pid')}, cancelled=cancelled)


def locate_edit_controls(window_id, expected_pid, cancelled=None):
    return _uia({'operation': 'locate_edit', 'window_id': _positive_int(window_id, 'window_id'),
                 'pid': _positive_int(expected_pid, 'pid')}, cancelled=cancelled)


def set_control_value(window_id, expected_pid, control_id, value, cancelled=None, expected_title=None):
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if not isinstance(control_id, str) or len(control_id) != 64 or any(c not in '0123456789abcdef' for c in control_id):
        raise ValueError('control_id observado inválido')
    if not isinstance(value, str) or len(value) > MAX_UITEXT or '\x00' in value:
        raise ValueError('El texto debe ser válido y no exceder 8.192 caracteres.')
    value.encode('utf-16-le')
    return _uia({'operation': 'set_value', 'window_id': window_id, 'pid': expected_pid,
                 'control_id': control_id, 'value': value, 'expected_title': expected_title}, cancelled=cancelled)


def read_control_value(window_id, expected_pid, control_id, observation_id, cancelled=None):
    """Read one visible ValuePattern control bound to a fresh backend observation."""
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if not isinstance(control_id, str) or not re.fullmatch(r'[a-f0-9]{64}', control_id):
        raise ValueError('control_id observado inválido')
    observed = get_observation(observation_id, window_id, expected_pid)
    controls = [row for row in observed.get('controls', []) if row.get('control_id') == control_id]
    if (observed.get('truncated') or len(controls) != 1 or not controls[0].get('supports_value_pattern')
            or not controls[0].get('enabled') or controls[0].get('offscreen')):
        raise ValueError('El control de valor no es único, visible o compatible en la observación.')
    identity, control = observed['observation'], controls[0]
    result = _uia({'operation': 'read_value', 'window_id': _positive_int(window_id, 'window_id'),
        'pid': _positive_int(expected_pid, 'pid'), 'control_id': control_id,
        'expected_title': observed['window_title'], 'expected_name': control['name'],
        'expected_process_started': identity['process_started'], 'expected_bounds': identity['window_bounds'],
        '_observation_deadline': identity['completed_monotonic'] + OBSERVATION_MAX_AGE}, cancelled=cancelled)
    if (result.get('verification') != 'uia_control_value_observed' or result.get('control_id') != control_id
            or result.get('window_id') != window_id or result.get('pid') != expected_pid
            or result.get('process_started') != identity['process_started']
            or not isinstance(result.get('value'), str) or len(result['value'].encode('utf-16-le')) > 4096):
        raise ValueError('La lectura del control no coincide con su identidad o excede el límite.')
    return result


def invoke_control(window_id, expected_pid, control_id, expected_title, expected_name, cancelled=None):
    window_id = _positive_int(window_id, 'window_id')
    expected_pid = _positive_int(expected_pid, 'pid')
    if not isinstance(control_id, str) or len(control_id) != 64 or any(c not in '0123456789abcdef' for c in control_id):
        raise ValueError('control_id observado inválido')
    if not all(isinstance(value, str) and 1 <= len(value) <= 2048 for value in (expected_title, expected_name)):
        raise ValueError('La ventana y el botón observados son obligatorios')
    return _uia({'operation': 'invoke', 'window_id': window_id, 'pid': expected_pid,
                 'control_id': control_id, 'expected_title': expected_title, 'expected_name': expected_name}, cancelled=cancelled)


_POWERSHELL = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
_WORKER = Path(__file__).with_name('uia_worker.ps1')
_spare = []
_spare_lock = threading.Lock()


def _start_worker():
    # Windows PowerShell execution policy applies to script files. Pass the
    # fixed, packaged worker as a command payload instead of changing policy.
    # Keep the Windows command line below 32K regardless of worker size/CRLF.
    # This loader is constant; the bundled path is an environment value, and
    # application arguments remain JSON on stdin, never script source.
    loader = "& ([scriptblock]::Create([IO.File]::ReadAllText($env:AXX_UIA_WORKER, [Text.Encoding]::UTF8)))"
    encoded_worker = base64.b64encode(loader.encode('utf-16-le')).decode('ascii')
    runtime_names = {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PSMODULEPATH'}
    env = {key: value for key, value in os.environ.items() if key.upper() in runtime_names}
    env['AXX_UIA_WORKER'] = str(_WORKER.resolve())
    return subprocess.Popen([str(_POWERSHELL), '-NoLogo', '-NoProfile', '-NonInteractive', '-MTA',
                             '-EncodedCommand', encoded_worker],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), env=env)


def _warm_writer():
    """Loading PowerShell is most of what a press costs: start the next one-shot worker while its target is being looked for. It waits for its only request."""
    with _spare_lock:
        if os.name != 'nt' or _spare and _spare[0].poll() is None:
            return
        _spare.clear()
        try:
            process = _start_worker()
        except OSError:
            return
        _spare.append(process)

    def discard():
        with _spare_lock:
            if process not in _spare:
                return
            _spare.remove(process)
        process.kill()
        process.communicate()
    timer = threading.Timer(SPARE_WRITER_SECONDS, discard)
    timer.daemon = True
    timer.start()


def _take_spare():
    with _spare_lock:
        process = _spare.pop() if _spare else None
    return process if process and process.poll() is None else None


def _uia(payload, cancelled=None, timeout=None):
    if os.name != 'nt':
        raise ValueError('UI Automation requiere Windows.')
    if not _POWERSHELL.is_file() or not _WORKER.is_file():
        raise ValueError('El worker UI Automation no está disponible en este runtime.')
    payload = dict(payload)
    if payload['operation'] in ('set_state', 'read_grid', 'read_value', 'press', 'append_text'):
        remaining_ms = int((payload.pop('_observation_deadline', 0) - time.monotonic()) * 1000)
        if not 0 < remaining_ms <= OBSERVATION_MAX_AGE * 1000:
            raise ValueError('STALE_OBSERVATION: la observación caducó antes del worker.')
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetTickCount64.restype = ctypes.c_ulonglong
        payload['expected_tick_deadline'] = kernel.GetTickCount64() + remaining_ms
    request = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    if cancelled is not None and cancelled.is_set(): raise ValueError('UI Automation cancelada antes del despacho.')
    def write_error(message):
        error = UncertainEffect(message)
        error.target = {key: payload[key] for key in ('window_id', 'pid', 'control_id', 'expected_title') if key in payload}
        return error
    error_type = write_error if payload['operation'] in ('set_value', 'invoke', 'set_state', 'press', 'append_text') else ValueError
    # Windows PowerShell execution policy applies to script files. Pass the
    # fixed, packaged worker as a command payload instead of changing policy.
    # Keep the Windows command line below 32K regardless of worker size/CRLF.
    # This loader is constant; the bundled path is an environment value, and
    # application arguments remain JSON on stdin, never script source.
    loader = "& ([scriptblock]::Create([IO.File]::ReadAllText($env:AXX_UIA_WORKER, [Text.Encoding]::UTF8)))"
    encoded_worker = base64.b64encode(loader.encode('utf-16-le')).decode('ascii')
    runtime_names = {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PSMODULEPATH'}
    env = {key: value for key, value in os.environ.items() if key.upper() in runtime_names}
    env['AXX_UIA_WORKER'] = str(_WORKER.resolve())
    started_at = time.time()
    started_monotonic = time.monotonic()
    observing = payload['operation'] in ('inspect', 'inspect_browser', 'read_content', 'scrape_app', 'locate_edit', 'focused_edit', 'find_named')
    geometry = observe_geometry(payload['window_id']) if observing else None
    timeout_sec = timeout or (15.0 if payload.get('operation') in ('inspect', 'scrape_app', 'read_content', 'locate_tabs') else UIA_TIMEOUT_SECONDS)
    deadline = time.monotonic() + timeout_sec

    def finish(response, source):
        if payload['operation'] in RESIDENT_READS:
            if cancelled is not None and cancelled.is_set():
                raise ValueError('UI Automation cancelada durante la observación.')
            if (response.get('window_id') != payload['window_id'] or response.get('pid') != payload['pid']
                    or (payload.get('expected_process_started') and
                        response.get('process_started') != payload['expected_process_started'])):
                raise ValueError('STALE_OBSERVATION: cambió el destino de la lectura.')
        if observing:
            after = observe_geometry(payload['window_id'])
            if any(after.get(k) != geometry.get(k) for k in ('window_bounds', 'monitors', 'minimized', 'pid', 'dpi')):
                raise ValueError('STALE_OBSERVATION: la ventana o los monitores cambiaron durante la observación.')
            response['observation'] = {'schema_version': 1, 'observation_id': str(uuid.uuid4()),
                                       'context_id': 'host', 'session_id': OBSERVATION_SESSION_ID,
                                       'window_id': payload['window_id'], 'pid': payload['pid'],
                                       'process_started': response.get('process_started'),
                                       'process_time_format': 'windows_filetime_100ns',
                                       'started_at': started_at, 'completed_at': time.time(),
                                       'completed_monotonic': time.monotonic(),
                                       **after,
                                       'coordinate_epoch': hashlib.sha256(json.dumps([after['window_bounds'], after['monitors']], sort_keys=True).encode()).hexdigest(),
                                       'duration_ms': round((time.monotonic() - started_monotonic) * 1000, 2),
                                       'coordinate_system': 'physical_virtual_desktop_pixels',
                                       'source': source, 'screenshot': None,
                                       'screenshot_unavailable_reason': 'Esta ruta observa accesibilidad, no captura imagen.'}
            _remember_observation(response)
        return response

    if os.environ.get('AXX_UIA_RESIDENT_POOL', '1') != '0' and payload['operation'] in RESIDENT_READS:
        try:
            from backend.actions.uia_resident_pool import get_resident_uia_pool
            res = get_resident_uia_pool().execute(payload, timeout_s=timeout_sec, cancelled=cancelled)
        except TimeoutError as exc:
            raise ValueError('UI Automation excedió el límite; vuelve a observar la ventana.') from exc
        except (OSError, RuntimeError, ImportError):
            # Only transport/startup failures can fall back, using the original deadline.
            if cancelled is not None and cancelled.is_set():
                raise ValueError('UI Automation cancelada antes de reintentar la lectura.')
            if time.monotonic() >= deadline:
                raise ValueError('UI Automation excedió el límite; vuelve a observar la ventana.')
        else:
            if not isinstance(res, dict) or res.get('success') is not True:
                reason = res.get('error') if isinstance(res, dict) else None
                raise ValueError(str(reason or 'UI Automation no confirmó el resultado.')[:1000])
            return finish(res, 'windows_uia_resident')
    try:
        process = payload['operation'] in ('press', 'append_text', 'set_state') and _take_spare() or _start_worker()
        input_bytes = request.encode('utf-8')
        first_communicate = True
        while True:
            if cancelled is not None and cancelled.is_set():
                process.kill()
                process.communicate()
                raise error_type('UI Automation cancelada; comprueba el estado del control antes de reintentar.')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.communicate()
                raise error_type('UI Automation excedió el límite; verifica la ventana antes de reintentar.')
            try:
                stdout, stderr = process.communicate(input_bytes if first_communicate else None,
                                                     timeout=min(0.1, remaining))
                break
            except subprocess.TimeoutExpired:
                # communicate() must not be called with stdin again after the first timeout.
                first_communicate = False
                continue
        class Completed:
            pass
        result = Completed()
        result.stdout = stdout.decode('utf-8', errors='replace')
        result.stderr = stderr.decode('utf-8', errors='replace')
        result.returncode = process.returncode
    except OSError as exc:
        if 'process' in locals():
            process.kill()
            process.communicate()
            raise error_type('Se perdió el canal del worker; comprueba el efecto antes de reintentar.') from exc
        raise ValueError('No se pudo iniciar el worker de UI Automation.') from exc
    if len(result.stdout.encode('utf-8', errors='replace')) > 512 * 1024:
        raise error_type('La respuesta de UI Automation excede el límite.')
    if result.returncode:
        message = result.stderr.strip()[:1000] or 'UI Automation rechazó la operación.'
        try:
            rejected = json.loads(result.stdout)
        except (ValueError, TypeError):
            rejected = None
        if isinstance(rejected, dict) and rejected.get('success') is False and rejected.get('effect_started') is False:
            raise ValueError(str(rejected.get('error', message))[:1000])
        raise error_type(message)
    try:
        response = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise error_type('UI Automation devolvió una respuesta inválida.') from exc
    if not isinstance(response, dict) or response.get('success') is not True:
        raise error_type(str(response.get('error', 'UI Automation no confirmó el resultado.'))[:1000])
    return finish(response, 'windows_uia')


def _normalize(value):
    import unicodedata
    return ''.join(ch for ch in unicodedata.normalize('NFKD', str(value).casefold())
                   if not unicodedata.combining(ch))
