"""DeskDive-inspired physical takeover deadband guard (zero global hooks, zero DLL injection).

Monitors pointer delta and Win32 GetLastInputInfo tick changes ONLY while automation
is active so moving the physical mouse or typing immediately yields control to the human
and invokes the takeover callback at most once per automation burst.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import math
import os
import threading
import time
from typing import Any, Callable


class _LastInputInfo(C.Structure):
    _fields_ = [('cbSize', W.UINT), ('dwTime', W.DWORD)]


def read_win32_host_input() -> tuple[int, int, int]:
    """Read-only physical cursor position and GetLastInputInfo tick on Windows."""
    if os.name != 'nt':
        raise OSError('Win32 host input inspection requires Windows.')
    user = C.WinDLL('user32', use_last_error=True)
    user.GetCursorPos.argtypes = [C.POINTER(W.POINT)]
    user.GetCursorPos.restype = W.BOOL
    user.GetLastInputInfo.argtypes = [C.POINTER(_LastInputInfo)]
    user.GetLastInputInfo.restype = W.BOOL
    pt = W.POINT()
    if not user.GetCursorPos(C.byref(pt)):
        raise OSError('GetCursorPos failed')
    info = _LastInputInfo()
    info.cbSize = C.sizeof(_LastInputInfo)
    if not user.GetLastInputInfo(C.byref(info)):
        raise OSError('GetLastInputInfo failed')
    return int(pt.x), int(pt.y), int(info.dwTime)


class PhysicalTakeoverGuard:
    """Thread-safe deadband & input-tick guard that guarantees at-most-once takeover."""

    def __init__(
        self,
        *,
        deadband_px: int = 18,
        synthetic_grace_ms: float = 250.0,
        on_takeover: Callable[[dict[str, Any]], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.deadband_px = max(4, int(deadband_px))
        self.synthetic_grace_ms = max(0.0, float(synthetic_grace_ms))
        self._on_takeover = on_takeover
        self._clock = clock
        self._lock = threading.RLock()
        self.automation_active = False
        self.session_id: str | None = None
        self.epoch = 0
        self.taken_over = False
        self._baseline_pos: tuple[int, int] | None = None
        self._baseline_tick: int | None = None
        self._last_synthetic_pos: tuple[int, int] | None = None
        self._last_synthetic_at: float = -1e9
        self._last_event: dict[str, Any] | None = None

    def begin_automation(
        self,
        session_id: str,
        *,
        cursor_x: int | None = None,
        cursor_y: int | None = None,
        last_input_tick: int | None = None,
        now: float | None = None,
    ) -> int:
        with self._lock:
            self.epoch += 1
            self.automation_active = True
            self.session_id = str(session_id)
            self.taken_over = False
            self._last_event = None
            self._baseline_pos = (int(cursor_x), int(cursor_y)) if cursor_x is not None and cursor_y is not None else None
            self._baseline_tick = int(last_input_tick) if last_input_tick is not None else None
            self._last_synthetic_pos = self._baseline_pos
            self._last_synthetic_at = (self._clock() if now is None else float(now)) - (self.synthetic_grace_ms / 1000.0 + 1.0)
            return self.epoch

    def end_automation(self) -> None:
        with self._lock:
            self.automation_active = False
            self.session_id = None
            self._baseline_pos = None
            self._baseline_tick = None

    def record_synthetic_cursor(self, x: int, y: int, *, now: float | None = None) -> None:
        with self._lock:
            ts = self._clock() if now is None else float(now)
            self._last_synthetic_pos = (int(x), int(y))
            self._baseline_pos = (int(x), int(y))
            self._last_synthetic_at = ts

    def record_synthetic_input(self, *, last_input_tick: int | None = None, now: float | None = None) -> None:
        with self._lock:
            ts = self._clock() if now is None else float(now)
            self._last_synthetic_at = ts
            if last_input_tick is not None:
                self._baseline_tick = int(last_input_tick)

    def observe_host_input(
        self,
        cursor_x: int,
        cursor_y: int,
        last_input_tick: int,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        callback: Callable[[dict[str, Any]], Any] | None = None
        event: dict[str, Any] | None = None
        with self._lock:
            if not self.automation_active or self.taken_over:
                return {'triggered': False, 'taken_over': self.taken_over, 'epoch': self.epoch}
            ts = self._clock() if now is None else float(now)
            cx, cy, tick = int(cursor_x), int(cursor_y), int(last_input_tick)
            in_grace = (ts - self._last_synthetic_at) * 1000.0 <= self.synthetic_grace_ms

            if self._baseline_pos is None:
                self._baseline_pos = (cx, cy)
            if self._baseline_tick is None:
                self._baseline_tick = tick

            bx, by = self._baseline_pos
            delta_px = math.hypot(cx - bx, cy - by)
            tick_changed = tick != self._baseline_tick

            # Ignore AXX's own synthetic pointer/input inside grace window & tolerance box.
            if in_grace:
                self._baseline_tick = tick
                if self._last_synthetic_pos is not None:
                    sx, sy = self._last_synthetic_pos
                    if math.hypot(cx - sx, cy - sy) <= self.deadband_px:
                        self._baseline_pos = (cx, cy)
                        return {'triggered': False, 'taken_over': False, 'epoch': self.epoch, 'in_grace': True}

            reason: str | None = None
            if delta_px > self.deadband_px:
                reason = 'pointer_deadband'
            elif tick_changed and not in_grace:
                reason = 'keyboard_or_input_tick'

            if reason is None:
                return {'triggered': False, 'taken_over': False, 'epoch': self.epoch, 'delta_px': round(delta_px, 2)}

            self.taken_over = True
            self.epoch += 1
            event = {
                'triggered': True,
                'taken_over': True,
                'reason': reason,
                'session_id': self.session_id,
                'delta_px': round(delta_px, 2),
                'cursor': {'x': cx, 'y': cy},
                'tick': tick,
                'epoch': self.epoch,
                'triggered_at': ts,
            }
            self._last_event = dict(event)
            callback = self._on_takeover

        if callback is not None and event is not None:
            callback(dict(event))
        return event

    def release_takeover(self, *, expected_epoch: int | None = None) -> dict[str, Any]:
        with self._lock:
            if expected_epoch is not None and int(expected_epoch) != self.epoch:
                return {'released': False, 'reason': 'STALE_EPOCH', 'epoch': self.epoch, 'taken_over': self.taken_over}
            self.taken_over = False
            self._baseline_pos = None
            self._baseline_tick = None
            self.epoch += 1
            return {'released': True, 'epoch': self.epoch, 'taken_over': False}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                'automation_active': self.automation_active,
                'session_id': self.session_id,
                'taken_over': self.taken_over,
                'epoch': self.epoch,
                'deadband_px': self.deadband_px,
                'synthetic_grace_ms': self.synthetic_grace_ms,
                'last_event': dict(self._last_event) if self._last_event else None,
            }


class Win32TakeoverWatcher:
    """Optional read-only polling watcher (GetCursorPos + GetLastInputInfo, no hooks)."""

    def __init__(
        self,
        guard: PhysicalTakeoverGuard,
        *,
        poll_interval_s: float = 0.04,
        reader: Callable[[], tuple[int, int, int]] = read_win32_host_input,
    ):
        self.guard = guard
        self.poll_interval_s = max(0.02, float(poll_interval_s))
        self._reader = reader
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name='axx-takeover-watcher', daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 1.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                cx, cy, tick = self._reader()
                self.guard.observe_host_input(cx, cy, tick)
            except Exception:
                pass
            self._stop.wait(self.poll_interval_s)
