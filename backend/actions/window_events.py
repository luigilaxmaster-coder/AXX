"""Content-free, process-scoped WinEvents; no input, screenshots or COM calls.

One bounded dirty slot per authorized source. Events are hints, never evidence:
the existing observer must revalidate HWND/PID/birth, session and permissions.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os
import threading
import time

# Only relevant visibility, focus, geometry, name/value/text and scroll changes.
EVENTS = frozenset((0x8000, 0x8001, 0x8002, 0x8003, 0x8004, 0x8005,
    0x8006, 0x800A, 0x800B, 0x800C, 0x800D, 0x800E, 0x8014, 0x8015, 0x8017, 0x8018))


class ScopedWindowEvents:
    def __init__(self, window_id, pid, wakeup):
        if os.name != 'nt' or any(type(n) is not int or n <= 0 for n in (window_id, pid)):
            raise ValueError('Windows and an exact window/process are required')
        self.window_id, self.pid, self.wakeup = window_id, pid, wakeup
        self.lock = threading.Lock()
        self.stopping, self.ready = threading.Event(), threading.Event()
        self.state, self.revision, self.at = 'starting', 0, None
        self.thread = threading.Thread(target=self._run, name='axx-window-events', daemon=True)
        self.thread.start()

    def snapshot(self):
        with self.lock:
            return {'state': self.state, 'revision': self.revision, 'last_event_monotonic': self.at,
                'content_collected': False, 'scope': 'authorized_window_and_children'}

    def _notify(self, event, window, user):
        if self.stopping.is_set() or event not in EVENTS or not window: return
        # Do not ask for text, accessible objects or titles in the hook callback.
        if int(window) != self.window_id and int(user.GetAncestor(window, 2) or 0) != self.window_id: return
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value != self.pid: return
        with self.lock:
            if self.stopping.is_set(): return
            self.revision += 1
            self.at = time.monotonic()
        self.wakeup.set()

    def _run(self):
        hook = None
        try:
            user = ctypes.WinDLL('user32', use_last_error=True)
            callback_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD,
                wintypes.HWND, wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
            user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user.GetAncestor.restype = wintypes.HWND
            user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            user.GetWindowThreadProcessId.restype = wintypes.DWORD
            user.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                callback_type, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
            user.SetWinEventHook.restype = wintypes.HANDLE
            user.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            user.UnhookWinEvent.restype = wintypes.BOOL
            user.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                wintypes.UINT, wintypes.UINT, wintypes.UINT]
            user.PeekMessageW.restype = wintypes.BOOL
            user.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user.DispatchMessageW.restype = ctypes.c_ssize_t
            def receive(_hook, event, hwnd, _object, _child, _thread, _time):
                try: self._notify(event, hwnd, user)
                except Exception: pass  # Native callback never propagates screen/process data.
            callback = callback_type(receive)  # Retained until after UnhookWinEvent.
            hook = user.SetWinEventHook(0x8000, 0x8018, None, callback, self.pid, 0, 0)
            if not hook: raise OSError('Cannot register scoped event hook')
            with self.lock: self.state = 'active'
            self.ready.set()
            message = wintypes.MSG()
            while not self.stopping.wait(.025):
                # Draining is bounded even under a target event storm.
                for _ in range(256):
                    if self.stopping.is_set() or not user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1): break
                    user.TranslateMessage(ctypes.byref(message)); user.DispatchMessageW(ctypes.byref(message))
        except Exception:
            with self.lock: self.state = 'unavailable_polling'
            self.ready.set(); self.wakeup.set()
        finally:
            if hook: user.UnhookWinEvent(hook)
            with self.lock:
                if self.state == 'active': self.state = 'closed'

    def close(self):
        self.stopping.set()
        # Same registering thread releases its native hook; this never joins
        # the Sentinel worker or invokes a callback into its service lock.
        self.thread.join(timeout=1)
