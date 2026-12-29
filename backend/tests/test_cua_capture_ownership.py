"""Tests for CUA window capture surface ownership, occlusion guard, and target binding."""
from __future__ import annotations

import base64
import ctypes as C
from ctypes import wintypes as W
import io
import os
import sys
from types import SimpleNamespace
from unittest import mock

from PIL import Image
import pytest

from backend.actions import native_capture
from backend import computer_vision


def _make_jpeg(color=(40, 120, 220), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, format='JPEG')
    return buf.getvalue()


class _FakeUser32:
    """Minimal fake Win32 user32 supporting Z-order hit testing and provenance."""

    def __init__(self, *, target_hwnd=101, target_pid=1000, hit_map=None,
                 bounds=(100, 100, 500, 400), fg_hwnd=101, monitor_id=1, dpi=96,
                 print_ok=True, bounds_sequence=None, dpi_sequence=None, monitor_sequence=None):
        self.target_hwnd = target_hwnd
        self.target_pid = target_pid
        self.hit_map = hit_map or {}
        self.bounds = bounds
        self.bounds_sequence = list(bounds_sequence or [])
        self.dpi_sequence = list(dpi_sequence or [])
        self.monitor_sequence = list(monitor_sequence or [])
        self.fg_hwnd = fg_hwnd
        self.monitor_id = monitor_id
        self.dpi = dpi
        self.print_ok = print_ok

    def SetThreadDpiAwarenessContext(self, ctx):
        return 1

    def IsWindow(self, hwnd):
        return True

    def IsWindowVisible(self, hwnd):
        return True

    def IsIconic(self, hwnd):
        return False

    def GetWindowRect(self, hwnd, rect_ptr):
        b = self.bounds_sequence.pop(0) if self.bounds_sequence else self.bounds
        rect = C.cast(rect_ptr, C.POINTER(W.RECT)).contents
        rect.left, rect.top, rect.right, rect.bottom = b
        return 1

    def GetWindowThreadProcessId(self, hwnd, pid_ptr):
        val = int(hwnd.value) if hasattr(hwnd, 'value') else int(hwnd or 0)
        if val == self.target_hwnd:
            pid = self.target_pid
        elif isinstance(self.hit_map, dict):
            pid = self.hit_map.get(val, 2000)
        else:
            pid = 2000
        C.cast(pid_ptr, C.POINTER(W.DWORD)).contents.value = pid
        return 1

    def GetForegroundWindow(self):
        return self.fg_hwnd

    def MonitorFromWindow(self, hwnd, flags):
        return self.monitor_sequence.pop(0) if self.monitor_sequence else self.monitor_id

    def GetDpiForWindow(self, hwnd):
        return self.dpi_sequence.pop(0) if self.dpi_sequence else self.dpi

    def WindowFromPoint(self, pt):
        if callable(self.hit_map):
            return self.hit_map(pt.x, pt.y)
        return self.target_hwnd

    def GetAncestor(self, hwnd, flag):
        return hwnd

    def PrintWindow(self, hwnd, dc, flags):
        return 1 if self.print_ok else 0


class _FakeGdi32:
    def __init__(self):
        self.bitblt_calls = 0

    def BitBlt(self, *args):
        self.bitblt_calls += 1
        return 1


class _FakeDib:
    def __init__(self, image_bytes_sequence):
        self.dc = 1
        self.screen = 2
        self.reused_count = 0
        self._seq = list(image_bytes_sequence)

    def ensure_size(self, w, h):
        return False

    def to_image(self):
        img, is_black = self._seq.pop(0) if len(self._seq) > 1 else self._seq[0]
        return img, is_black


def test_occlusion_blocks_bitblt_when_chrome_covers_axx():
    """PrintWindow returning black while Chrome owns the screen points MUST fail closed."""
    fake_user = _FakeUser32(
        target_hwnd=101,
        target_pid=1000,
        hit_map=lambda x, y: 999,  # Chrome HWND
        print_ok=True,
    )
    fake_gdi = _FakeGdi32()
    black_img = Image.new('RGB', (400, 300), (0, 0, 0))
    fake_dib = _FakeDib([(black_img, True)])

    with mock.patch.object(native_capture, 'os', SimpleNamespace(name='nt')), \
         mock.patch.object(native_capture, '_win32_gdi', return_value=(fake_user, fake_gdi)), \
         mock.patch.object(native_capture, '_thread_dib', return_value=fake_dib), \
         mock.patch.object(native_capture, '_dwm_extended_bounds', side_effect=lambda h, fb: fb), \
         mock.patch.object(native_capture, '_process_name_for_pid', return_value='chrome.exe'), \
         mock.patch('backend.actions.windows_automation.process_started', return_value='birth-1'):
        with pytest.raises(ValueError, match='CAPTURE_OCCLUDED_BY_OTHER_WINDOW') as exc:
            native_capture.capture_window_fast(101, 1000, 'birth-1')
    assert 'chrome.exe' in str(exc.value)
    assert fake_gdi.bitblt_calls == 0


def test_printwindow_fail_unoccluded_foreground_allows_verified_bitblt():
    """When PrintWindow fails but target window truly owns 100% of visible pixels, BitBlt succeeds."""
    fake_user = _FakeUser32(
        target_hwnd=101,
        target_pid=1000,
        hit_map=lambda x, y: 101,
        print_ok=False,
    )
    fake_gdi = _FakeGdi32()
    good_img = Image.new('RGB', (400, 300), (30, 140, 200))
    fake_dib = _FakeDib([(good_img, False)])

    with mock.patch.object(native_capture, 'os', SimpleNamespace(name='nt')), \
         mock.patch.object(native_capture, '_win32_gdi', return_value=(fake_user, fake_gdi)), \
         mock.patch.object(native_capture, '_thread_dib', return_value=fake_dib), \
         mock.patch.object(native_capture, '_dwm_extended_bounds', side_effect=lambda h, fb: fb), \
         mock.patch('backend.actions.windows_automation.process_started', return_value='birth-1'):
        out = native_capture.capture_window_fast(101, 1000, 'birth-1')

    assert fake_gdi.bitblt_calls == 1
    assert out['capture_method'] == 'bitblt'
    assert out['surface_isolated'] is False
    assert out['z_order_verified'] is True
    assert out['surface_ownership']['visible_ratio'] == 1.0
    assert out['capture_generation'] >= 1
    assert out['dpi'] == 96
    assert out['monitor_id'] == 1


def test_mid_capture_dpi_or_monitor_change_is_rejected():
    """Changing DPI/monitor between start and end of capture must raise CAPTURE_CONTEXT_CHANGED."""
    fake_user = _FakeUser32(
        target_hwnd=101,
        target_pid=1000,
        print_ok=True,
        dpi_sequence=[96, 144],  # changed before post-capture verification
    )
    fake_gdi = _FakeGdi32()
    good_img = Image.new('RGB', (400, 300), (20, 100, 180))
    fake_dib = _FakeDib([(good_img, False)])

    with mock.patch.object(native_capture, 'os', SimpleNamespace(name='nt')), \
         mock.patch.object(native_capture, '_win32_gdi', return_value=(fake_user, fake_gdi)), \
         mock.patch.object(native_capture, '_thread_dib', return_value=fake_dib), \
         mock.patch.object(native_capture, '_dwm_extended_bounds', side_effect=lambda h, fb: fb), \
         mock.patch('backend.actions.windows_automation.process_started', return_value='birth-1'):
        with pytest.raises(ValueError, match='CAPTURE_CONTEXT_CHANGED'):
            native_capture.capture_window_fast(101, 1000, 'birth-1')


def test_assert_capture_matches_target_rejects_mismatch_and_unverified():
    shot = {
        'window_id': 101,
        'pid': 1000,
        'process_started': 'birth-1',
        'capture_generation': 4,
        'z_order_verified': True,
        'surface_isolated': True,
    }
    ok = computer_vision.assert_capture_matches_target(shot, 101, 1000, 'birth-1')
    assert ok['verified'] is True

    with pytest.raises(ValueError, match='CAPTURE_TARGET_MISMATCH'):
        computer_vision.assert_capture_matches_target(shot, 202, 1000, 'birth-1')
    with pytest.raises(ValueError, match='CAPTURE_TARGET_MISMATCH'):
        computer_vision.assert_capture_matches_target(shot, 101, 9999, 'birth-1')
    with pytest.raises(ValueError, match='CAPTURE_TARGET_MISMATCH'):
        computer_vision.assert_capture_matches_target(shot, 101, 1000, 'birth-2')
    with pytest.raises(ValueError, match='CAPTURE_SURFACE_UNVERIFIED'):
        computer_vision.assert_capture_matches_target(
            {**shot, 'z_order_verified': False}, 101, 1000, 'birth-1'
        )


def test_points_off_the_screen_are_nobodys():
    """A window hanging over the edge is still its own; one with no visible point at all is refused."""
    bounds = {'x': 0, 'y': 0, 'width': 400, 'height': 300}
    for edge, verified in ((360, True), (-1, False)):
        user = _FakeUser32(target_hwnd=100, target_pid=1000, hit_map=lambda x, y: 100 if x < edge else 0)
        own = native_capture.verify_window_surface_ownership(100, 1000, bounds, user=user)
        assert own['z_order_verified'] is verified


def test_native_windows_smoke_foreground_provenance():
    """Read-only host smoke test verifying Win32 provenance & Z-order ownership APIs."""
    if os.name != 'nt':
        pytest.skip('Windows-only smoke test')
    user, _ = native_capture._win32_gdi()
    fg = user.GetForegroundWindow()
    if not fg:
        pytest.skip('No foreground window in current session')
    prov = native_capture.get_window_provenance(int(fg), user=user)
    assert prov['window_id'] == int(fg)
    assert prov['pid'] > 0
    assert prov['dpi'] > 0
    assert prov['window_bounds']['width'] > 0
    own = native_capture.verify_window_surface_ownership(
        int(fg), prov['pid'], prov['window_bounds'], user=user
    )
    assert own['total_points'] >= 9
    assert 0.0 <= own['visible_ratio'] <= 1.0
