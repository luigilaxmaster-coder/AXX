"""Fast Win32 GDI/DIB window and region capture with thread-local buffer reuse.

Adapted from DeskDive's gdi.rs (Apache-2.0/MIT) into Python ctypes for AXX's
backend observation path, bypassing PowerShell IPC overhead while preserving
strict PID, process birth, geometry, DPI awareness, and non-black guarantees.
"""
from __future__ import annotations

import base64
import ctypes as C
from ctypes import wintypes as W
import io
import os
import threading
import time
from typing import Any

from PIL import Image

PW_RENDERFULLCONTENT = 2
DIB_RGB_COLORS = 0
BI_RGB = 0
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
GA_ROOT = 2
GA_ROOTOWNER = 3
MONITOR_DEFAULTTONEAREST = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9
MIN_VISIBLE_RATIO_FOR_SCREEN_BLT = 0.8

_GEN_LOCK = threading.Lock()
_CAPTURE_GENERATION = 0


def _next_capture_generation() -> int:
    global _CAPTURE_GENERATION
    with _GEN_LOCK:
        _CAPTURE_GENERATION += 1
        return _CAPTURE_GENERATION


def _process_name_for_pid(pid: int) -> str | None:
    if not pid or pid <= 0:
        return None
    try:
        import psutil  # type: ignore
        return psutil.Process(int(pid)).name()
    except Exception:
        return None


class _BitmapInfoHeader(C.Structure):
    _fields_ = [
        ('biSize', W.DWORD),
        ('biWidth', W.LONG),
        ('biHeight', W.LONG),
        ('biPlanes', W.WORD),
        ('biBitCount', W.WORD),
        ('biCompression', W.DWORD),
        ('biSizeImage', W.DWORD),
        ('biXPelsPerMeter', W.LONG),
        ('biYPelsPerMeter', W.LONG),
        ('biClrUsed', W.DWORD),
        ('biClrImportant', W.DWORD),
    ]


class _BitmapInfo(C.Structure):
    _fields_ = [('bmiHeader', _BitmapInfoHeader), ('bmiColors', W.DWORD * 3)]


class _PhysicalPixels:
    """Temporarily set Per-Monitor V2 DPI awareness on the calling thread."""

    def __init__(self, user):
        self.user = user
        self.previous = None

    def __enter__(self):
        self.previous = self.user.SetThreadDpiAwarenessContext(C.c_void_p(-4))
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.previous:
            self.user.SetThreadDpiAwarenessContext(self.previous)


_GDI_CACHE = None
_GDI_LOCK = threading.Lock()


def _win32_gdi():
    global _GDI_CACHE
    if _GDI_CACHE is not None:
        return _GDI_CACHE
    with _GDI_LOCK:
        if _GDI_CACHE is not None:
            return _GDI_CACHE
        user = C.WinDLL('user32', use_last_error=True)
        gdi = C.WinDLL('gdi32', use_last_error=True)
        user.GetDC.argtypes = [W.HWND]
        user.GetDC.restype = W.HDC
        user.ReleaseDC.argtypes = [W.HWND, W.HDC]
        user.ReleaseDC.restype = C.c_int
        user.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
        user.PrintWindow.restype = W.BOOL
        user.IsWindow.argtypes = [W.HWND]
        user.IsWindow.restype = W.BOOL
        user.IsWindowVisible.argtypes = [W.HWND]
        user.IsWindowVisible.restype = W.BOOL
        user.IsIconic.argtypes = [W.HWND]
        user.IsIconic.restype = W.BOOL
        user.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
        user.GetWindowRect.restype = W.BOOL
        user.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
        user.GetWindowThreadProcessId.restype = W.DWORD
        user.SetThreadDpiAwarenessContext.argtypes = [C.c_void_p]
        user.SetThreadDpiAwarenessContext.restype = C.c_void_p
        user.GetForegroundWindow.argtypes = []
        user.GetForegroundWindow.restype = W.HWND
        user.WindowFromPoint.argtypes = [W.POINT]
        user.WindowFromPoint.restype = W.HWND
        user.GetAncestor.argtypes = [W.HWND, W.UINT]
        user.GetAncestor.restype = W.HWND
        user.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
        user.MonitorFromWindow.restype = W.HMONITOR
        user.GetDpiForWindow.argtypes = [W.HWND]
        user.GetDpiForWindow.restype = W.UINT
        gdi.CreateCompatibleDC.argtypes = [W.HDC]
        gdi.CreateCompatibleDC.restype = W.HDC
        gdi.CreateDIBSection.argtypes = [W.HDC, C.POINTER(_BitmapInfo), W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]
        gdi.CreateDIBSection.restype = W.HBITMAP
        gdi.SelectObject.argtypes = [W.HDC, W.HANDLE]
        gdi.SelectObject.restype = W.HANDLE
        gdi.DeleteObject.argtypes = [W.HANDLE]
        gdi.DeleteObject.restype = W.BOOL
        gdi.DeleteDC.argtypes = [W.HDC]
        gdi.DeleteDC.restype = W.BOOL
        gdi.BitBlt.argtypes = [W.HDC, C.c_int, C.c_int, C.c_int, C.c_int, W.HDC, C.c_int, C.c_int, W.DWORD]
        gdi.BitBlt.restype = W.BOOL
        gdi.GdiFlush.argtypes = []
        gdi.GdiFlush.restype = W.BOOL
        _GDI_CACHE = (user, gdi)
        return _GDI_CACHE


def _dwm_extended_bounds(hwnd: Any, fallback: dict[str, int]) -> dict[str, int]:
    """Return DWM visible frame bounds (excluding invisible resize shadows) when available."""
    try:
        dwmapi = C.WinDLL('dwmapi', use_last_error=True)
        get_attr = dwmapi.DwmGetWindowAttribute
        get_attr.argtypes = [W.HWND, W.DWORD, C.c_void_p, W.DWORD]
        get_attr.restype = C.c_long
        rect = W.RECT()
        hr = get_attr(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, C.byref(rect), C.sizeof(rect))
        if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
            return {
                'x': int(rect.left),
                'y': int(rect.top),
                'width': int(rect.right - rect.left),
                'height': int(rect.bottom - rect.top),
            }
    except Exception:
        pass
    return dict(fallback)


def get_window_provenance(window_id: int, expected_pid: int | None = None, *, user: Any = None) -> dict[str, Any]:
    """Collect read-only Win32 identity, monitor, DPI, foreground, and DWM frame provenance."""
    if user is None:
        user, _ = _win32_gdi()
    hwnd = W.HWND(int(window_id))
    rect = W.RECT()
    if not user.GetWindowRect(hwnd, C.byref(rect)):
        raise OSError('GetWindowRect falló')
    bounds = {
        'x': int(rect.left),
        'y': int(rect.top),
        'width': int(rect.right - rect.left),
        'height': int(rect.bottom - rect.top),
    }
    visible_bounds = _dwm_extended_bounds(hwnd, bounds)
    actual_pid = W.DWORD()
    user.GetWindowThreadProcessId(hwnd, C.byref(actual_pid))
    fg_raw = user.GetForegroundWindow()
    fg_hwnd = int(fg_raw) if fg_raw else 0
    mon_raw = user.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    monitor_id = int(mon_raw) if mon_raw else 0
    try:
        dpi = int(user.GetDpiForWindow(hwnd) or 96)
    except Exception:
        dpi = 96
    pid_val = int(actual_pid.value)
    return {
        'window_id': int(window_id),
        'pid': pid_val,
        'pid_matches': True if expected_pid is None else pid_val == int(expected_pid),
        'window_bounds': bounds,
        'visible_bounds': visible_bounds,
        'foreground_window_id': fg_hwnd,
        'is_foreground': fg_hwnd == int(window_id),
        'monitor_id': monitor_id,
        'dpi': dpi,
    }


def verify_window_surface_ownership(
    window_id: int,
    expected_pid: int,
    bounds: dict[str, int] | None = None,
    *,
    user: Any = None,
    sample_grid: int = 3,
    min_visible_ratio: float = MIN_VISIBLE_RATIO_FOR_SCREEN_BLT,
    process_name_fn=None,
) -> dict[str, Any]:
    """Verify via Win32 Z-order hit-testing that expected_pid owns the visible desktop pixels.

    Used BEFORE any screen-DC BitBlt fallback so an occluded window (e.g. AXX behind Chrome)
    fails closed instead of returning another application's pixels stamped with AXX's HWND/PID.
    """
    if user is None:
        user, _ = _win32_gdi()
    if process_name_fn is None:
        process_name_fn = _process_name_for_pid
    hwnd = W.HWND(int(window_id))
    prov = get_window_provenance(window_id, expected_pid, user=user)
    target_bounds = bounds if isinstance(bounds, dict) and bounds.get('width', 0) > 0 and bounds.get('height', 0) > 0 else prov['visible_bounds']
    if isinstance(bounds, dict) and prov.get('visible_bounds'):
        # Prefer DWM visible bounds (no invisible drop shadow) clamped inside requested bounds.
        vb = prov['visible_bounds']
        if vb['width'] > 0 and vb['height'] > 0:
            target_bounds = vb

    x0 = int(target_bounds['x'])
    y0 = int(target_bounds['y'])
    w = int(target_bounds['width'])
    h = int(target_bounds['height'])
    # A point every 64 px, up to the borders: a notice between two far points would end up in the picture.
    pad = min(8, w // 4, h // 4)
    def spread(start: int, size: int) -> list[int]:
        count = max(2, int(sample_grid), (size - 2 * pad) // 64 + 2)
        return [start + pad + (size - 1 - 2 * pad) * i // (count - 1) for i in range(count)]
    xs, ys = spread(x0, w), spread(y0, h)

    owned = 0
    total = 0
    occluders_by_key: dict[tuple[int, int], dict[str, Any]] = {}
    for py in ys:
        for px in xs:
            hit = user.WindowFromPoint(W.POINT(int(px), int(py)))
            if not hit:
                continue  # Outside the screen: nobody else's picture is there. With no point at all it is refused below.
            total += 1
            root = user.GetAncestor(hit, GA_ROOT) or hit
            hit_pid = W.DWORD()
            user.GetWindowThreadProcessId(root, C.byref(hit_pid))
            r_hwnd = int(root)
            r_pid = int(hit_pid.value)
            # Its own menus and dialogs count; another window of the same program (a second Chrome) does not.
            if r_pid == int(expected_pid) and (r_hwnd == int(window_id) or int(user.GetAncestor(hit, GA_ROOTOWNER) or 0) == int(window_id)):
                owned += 1
            else:
                key = (r_hwnd, r_pid)
                if key not in occluders_by_key:
                    occluders_by_key[key] = {
                        'hwnd': r_hwnd,
                        'pid': r_pid,
                        'process_name': process_name_fn(r_pid) or f'pid:{r_pid}',
                    }

    visible_ratio = round(owned / max(1, total), 4)
    occluding = list(occluders_by_key.values())
    z_order_verified = bool(not occluding and visible_ratio >= float(min_visible_ratio))
    return {
        'window_id': int(window_id),
        'expected_pid': int(expected_pid),
        'owned_points': owned,
        'total_points': total,
        'visible_ratio': visible_ratio,
        'min_visible_ratio': float(min_visible_ratio),
        'z_order_verified': z_order_verified,
        'occluding_windows': occluding,
        'foreground_window_id': prov['foreground_window_id'],
        'is_foreground': prov['is_foreground'],
        'monitor_id': prov['monitor_id'],
        'dpi': prov['dpi'],
        'visible_bounds': prov['visible_bounds'],
    }


class _ReusableDib:
    """Thread-local 32-bit top-down DIB buffer reused across consecutive frames."""

    def __init__(self, user, gdi):
        self.user = user
        self.gdi = gdi
        self.screen = user.GetDC(None)
        if not self.screen:
            raise OSError('No se pudo obtener GetDC(NULL)')
        self.dc = gdi.CreateCompatibleDC(self.screen)
        if not self.dc:
            user.ReleaseDC(None, self.screen)
            raise OSError('No se pudo crear CreateCompatibleDC')
        self.bitmap = None
        self.previous = None
        self.bits = C.c_void_p()
        self.width = 0
        self.height = 0
        self.byte_len = 0
        self.reused_count = 0

    def ensure_size(self, width: int, height: int) -> bool:
        if width <= 0 or height <= 0 or width * height > 34_000_000:
            raise ValueError('Dimensiones de captura fuera de límites')
        if self.bitmap and self.width == width and self.height == height:
            self.reused_count += 1
            return True
        self._release_bitmap()
        info = _BitmapInfo()
        info.bmiHeader.biSize = C.sizeof(_BitmapInfoHeader)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height  # top-down
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = BI_RGB
        bits = C.c_void_p()
        bmp = self.gdi.CreateDIBSection(self.screen, C.byref(info), DIB_RGB_COLORS, C.byref(bits), None, 0)
        if not bmp or not bits.value:
            raise OSError('CreateDIBSection falló')
        prev = self.gdi.SelectObject(self.dc, bmp)
        if not prev:
            self.gdi.DeleteObject(bmp)
            raise OSError('SelectObject falló')
        self.bitmap = bmp
        self.previous = prev
        self.bits = bits
        self.width = width
        self.height = height
        self.byte_len = width * height * 4
        return False

    def to_image(self) -> tuple[Image.Image, bool]:
        if not self.gdi.GdiFlush():
            raise OSError('GdiFlush falló')
        raw = C.string_at(self.bits.value, self.byte_len)
        image = Image.frombuffer('RGB', (self.width, self.height), raw, 'raw', 'BGRX', 0, 1)
        # Fast non-black check without creating an extra L-mode copy; confirm via getextrema only if sample is zero.
        sample = raw[:: max(4, (len(raw) // 4096) & ~3)]
        is_black = not any(sample) and image.convert('L').getextrema() == (0, 0)
        return image, is_black

    def _release_bitmap(self):
        if self.bitmap:
            if self.previous:
                self.gdi.SelectObject(self.dc, self.previous)
                self.previous = None
            self.gdi.DeleteObject(self.bitmap)
            self.bitmap = None
        self.width = self.height = self.byte_len = 0

    def close(self):
        self._release_bitmap()
        if self.dc:
            self.gdi.DeleteDC(self.dc)
            self.dc = None
        if self.screen:
            self.user.ReleaseDC(None, self.screen)
            self.screen = None


_THREAD_LOCAL = threading.local()


def _thread_dib(user, gdi) -> _ReusableDib:
    dib = getattr(_THREAD_LOCAL, 'dib', None)
    if dib is None or dib.dc is None:
        dib = _ReusableDib(user, gdi)
        _THREAD_LOCAL.dib = dib
    return dib


def release_thread_cache() -> None:
    dib = getattr(_THREAD_LOCAL, 'dib', None)
    if dib is not None:
        dib.close()
        _THREAD_LOCAL.dib = None


def capture_region_image(x: int, y: int, width: int, height: int) -> tuple[Image.Image, dict[str, Any]]:
    """Capture physical desktop region (x, y, width, height) into an RGB PIL Image."""
    if os.name != 'nt':
        raise ValueError('La captura GDI nativa requiere Windows.')
    user, gdi = _win32_gdi()
    with _PhysicalPixels(user):
        dib = _thread_dib(user, gdi)
        reused = dib.ensure_size(int(width), int(height))
        if not gdi.BitBlt(dib.dc, 0, 0, int(width), int(height), dib.screen, int(x), int(y), SRCCOPY | CAPTUREBLT):
            raise OSError('BitBlt de región falló')
        image, _ = dib.to_image()
        return image, {'engine': 'win32_gdi_dib', 'buffer_reused': reused, 'reused_count': dib.reused_count}


def capture_window_fast(
    window_id: int,
    expected_pid: int,
    expected_birth: str,
    *,
    expected_bounds: dict[str, int] | None = None,
    max_side: int = 1280,
    jpeg_quality: int = 80,
    cancelled=None,
) -> dict[str, Any]:
    """Capture an authorized Win32 window using PrintWindow/BitBlt and reusable DIB buffers."""
    if os.name != 'nt':
        raise ValueError('La captura GDI nativa requiere Windows.')
    if cancelled is not None and cancelled.is_set():
        raise ValueError('Captura cancelada.')
    from . import windows_automation as uia
    user, gdi = _win32_gdi()
    with _PhysicalPixels(user):
        hwnd = W.HWND(int(window_id))
        actual_pid = W.DWORD()
        user.GetWindowThreadProcessId(hwnd, C.byref(actual_pid))
        if not user.IsWindow(hwnd) or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
            raise ValueError('La ventana no está visible y restaurada para captura.')
        if actual_pid.value != int(expected_pid) or uia.process_started(expected_pid) != expected_birth:
            raise ValueError('La identidad del proceso o ventana cambió durante la captura.')
        rect = W.RECT()
        if not user.GetWindowRect(hwnd, C.byref(rect)):
            raise OSError('GetWindowRect falló')
        bounds = {
            'x': rect.left,
            'y': rect.top,
            'width': rect.right - rect.left,
            'height': rect.bottom - rect.top,
        }
        if expected_bounds is not None and bounds != expected_bounds:
            raise ValueError('La geometría cambió durante la captura; observa de nuevo.')
        if bounds['width'] <= 0 or bounds['height'] <= 0:
            raise ValueError('La ventana tiene dimensiones nulas.')
        generation = _next_capture_generation()
        provenance = get_window_provenance(int(window_id), int(expected_pid), user=user)
        execution_context = {
            'thread_id': threading.get_ident(),
            'dpi_awareness': 'per_monitor_v2',
            'captured_at_monotonic': round(time.monotonic(), 4),
        }

        def _require_unoccluded_for_screen_blt() -> dict[str, Any]:
            ownership = verify_window_surface_ownership(
                int(window_id), int(expected_pid), bounds, user=user
            )
            if not ownership['z_order_verified']:
                occluders = ', '.join(
                    f"{o['process_name']}(pid={o['pid']},hwnd={o['hwnd']})"
                    for o in ownership['occluding_windows']
                ) or 'unknown'
                raise ValueError(
                    "Esa ventana no se deja capturar y otra la tapa; tráela al frente. "
                    f"CAPTURE_OCCLUDED_BY_OTHER_WINDOW: visible_ratio={ownership['visible_ratio']:.2f}, "
                    f"target_pid={int(expected_pid)}, occluders=[{occluders}]"
                )
            return ownership

        dib = _thread_dib(user, gdi)
        reused = dib.ensure_size(bounds['width'], bounds['height'])
        printed = bool(user.PrintWindow(hwnd, dib.dc, PW_RENDERFULLCONTENT))
        method = 'print_window'
        surface_isolated = True
        z_order_verified = True
        ownership: dict[str, Any] | None = None
        if not printed:
            ownership = _require_unoccluded_for_screen_blt()
            if not gdi.BitBlt(dib.dc, 0, 0, bounds['width'], bounds['height'], dib.screen, bounds['x'], bounds['y'], SRCCOPY | CAPTUREBLT):
                raise OSError('PrintWindow y BitBlt fallaron')
            method = 'bitblt'
            surface_isolated = False
        image, is_black = dib.to_image()
        if is_black:
            # Retry once with BitBlt ONLY if the target window actually owns the visible pixels.
            if method == 'print_window':
                ownership = _require_unoccluded_for_screen_blt()
                if gdi.BitBlt(
                    dib.dc, 0, 0, bounds['width'], bounds['height'], dib.screen, bounds['x'], bounds['y'], SRCCOPY | CAPTUREBLT
                ):
                    image, is_black = dib.to_image()
                    method = 'bitblt_fallback'
                    surface_isolated = False
            if is_black:
                raise ValueError('La captura nativa devolvió una imagen negra.')
        # Re-verify identity, geometry, monitor, and DPI after pixel read.
        after_prov = get_window_provenance(int(window_id), int(expected_pid), user=user)
        if (not after_prov['pid_matches']
                or uia.process_started(expected_pid) != expected_birth
                or after_prov['window_bounds'] != bounds
                or after_prov['monitor_id'] != provenance['monitor_id']
                or after_prov['dpi'] != provenance['dpi']):
            raise ValueError('CAPTURE_CONTEXT_CHANGED: la identidad, geometría, monitor o DPI cambió durante la captura.')
        if cancelled is not None and cancelled.is_set():
            raise ValueError('Captura cancelada.')
        if max(image.size) > max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format='JPEG', quality=jpeg_quality)
        jpeg_bytes = buf.getvalue()
        return {
            'window_id': int(window_id),
            'pid': int(expected_pid),
            'process_started': expected_birth,
            'window_bounds': bounds,
            'visible_bounds': after_prov['visible_bounds'],
            'monitor_id': after_prov['monitor_id'],
            'dpi': after_prov['dpi'],
            'foreground_window_id': after_prov['foreground_window_id'],
            'capture_generation': generation,
            'execution_context': execution_context,
            'surface_isolated': surface_isolated,
            'z_order_verified': z_order_verified,
            'surface_ownership': ownership,
            'width': image.width,
            'height': image.height,
            'jpeg': base64.b64encode(jpeg_bytes).decode('ascii'),
            'capture_engine': 'win32_gdi_dib',
            'capture_method': method,
            'buffer_reused': reused,
            'reused_count': dib.reused_count,
        }
