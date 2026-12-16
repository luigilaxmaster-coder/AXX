"""Read the current Win32 identity of a specific window without changing focus."""
import ctypes
from ctypes import wintypes
import os
import psutil


def read_window_identity(hwnd):
    if os.name != 'nt' or type(hwnd) is not int or hwnd <= 0:
        raise ValueError('A Windows window handle is required')
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    if not user32.IsWindow(hwnd):
        raise ValueError('Window no longer exists')
    pid = wintypes.DWORD()
    if not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        raise ValueError('Window process unavailable')
    name = ctypes.create_unicode_buffer(256)
    if not user32.GetClassNameW(hwnd, name, len(name)):
        raise ValueError('Window class unavailable')
    process = psutil.Process(pid.value)
    return {'exists': True, 'hwnd': hwnd, 'pid': pid.value,
            'process_start_ms': round(process.create_time() * 1000),
            'class_name': name.value, 'process_name': process.name()}
