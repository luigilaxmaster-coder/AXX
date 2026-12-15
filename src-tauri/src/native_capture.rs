//! Native Win32 GDI/DIB screen and window capture with Per-Monitor V2 DPI awareness
//! and thread-local DIB buffer reuse (adapted from DeskDive's gdi.rs, Apache-2.0/MIT).

use std::cell::RefCell;
use std::io;
use std::mem::size_of;
use std::ptr::null_mut;

use windows_sys::Win32::{
    Foundation::{HWND, RECT},
    Graphics::Gdi::{
        BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BitBlt, CAPTUREBLT, CreateCompatibleDC,
        CreateDIBSection, DIB_RGB_COLORS, DeleteDC, DeleteObject, GdiFlush, GetDC, HBITMAP, HDC,
        HGDIOBJ, ReleaseDC, SRCCOPY, SelectObject,
    },
    UI::{
        HiDpi::{
            DPI_AWARENESS_CONTEXT, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
            SetThreadDpiAwarenessContext,
        },
        WindowsAndMessaging::{
            GetSystemMetrics, GetWindowRect, IsIconic, IsWindow, IsWindowVisible,
            SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN, SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN,
        },
    },
};

const PW_RENDERFULLCONTENT: u32 = 2;

#[link(name = "user32")]
unsafe extern "system" {
    fn PrintWindow(hwnd: HWND, hdc_blt: HDC, n_flags: u32) -> i32;
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CaptureRect {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

/// RAII guard for Per-Monitor V2 physical pixel coordinates on the current thread.
pub struct PhysicalPixels(DPI_AWARENESS_CONTEXT);

impl PhysicalPixels {
    pub fn enter() -> io::Result<Self> {
        let previous =
            unsafe { SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) };
        if previous.is_null() {
            return Err(io::Error::last_os_error());
        }
        Ok(Self(previous))
    }
}

impl Drop for PhysicalPixels {
    fn drop(&mut self) {
        unsafe {
            SetThreadDpiAwarenessContext(self.0);
        }
    }
}

pub fn virtual_screen_bounds() -> io::Result<CaptureRect> {
    let _pixels = PhysicalPixels::enter()?;
    unsafe {
        let width = GetSystemMetrics(SM_CXVIRTUALSCREEN);
        let height = GetSystemMetrics(SM_CYVIRTUALSCREEN);
        if width <= 0 || height <= 0 {
            return Err(io::Error::other("Virtual screen bounds unavailable"));
        }
        Ok(CaptureRect {
            x: GetSystemMetrics(SM_XVIRTUALSCREEN),
            y: GetSystemMetrics(SM_YVIRTUALSCREEN),
            width: width as u32,
            height: height as u32,
        })
    }
}

pub struct DibSurface {
    screen: HDC,
    dc: HDC,
    bitmap: HBITMAP,
    previous: HGDIOBJ,
    bits: *mut u8,
    width: u32,
    height: u32,
    len: usize,
}

impl DibSurface {
    pub fn new(width: u32, height: u32) -> io::Result<Self> {
        let len = width
            .checked_mul(height)
            .and_then(|pixels| pixels.checked_mul(4))
            .filter(|&len| len > 0 && len <= i32::MAX as u32)
            .ok_or_else(|| io::Error::other("Invalid DIB size"))?;
        let mut info: BITMAPINFO = unsafe { std::mem::zeroed() };
        info.bmiHeader.biSize = size_of::<BITMAPINFOHEADER>() as u32;
        info.bmiHeader.biWidth = width as i32;
        info.bmiHeader.biHeight = -(height as i32);
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        info.bmiHeader.biCompression = BI_RGB;
        unsafe {
            let mut dib = Self {
                screen: GetDC(null_mut()),
                dc: null_mut(),
                bitmap: null_mut(),
                previous: null_mut(),
                bits: null_mut(),
                width,
                height,
                len: len as usize,
            };
            if dib.screen.is_null() {
                return Err(io::Error::last_os_error());
            }
            dib.dc = CreateCompatibleDC(dib.screen);
            if dib.dc.is_null() {
                return Err(io::Error::last_os_error());
            }
            let mut bits = null_mut();
            dib.bitmap =
                CreateDIBSection(dib.screen, &info, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
            if dib.bitmap.is_null() || bits.is_null() {
                return Err(io::Error::last_os_error());
            }
            dib.bits = bits.cast();
            dib.previous = SelectObject(dib.dc, dib.bitmap);
            if dib.previous.is_null() {
                return Err(io::Error::last_os_error());
            }
            Ok(dib)
        }
    }

    fn read_rgba(&self) -> Vec<u8> {
        let mut data = unsafe { std::slice::from_raw_parts(self.bits, self.len).to_vec() };
        for pixel in data.chunks_exact_mut(4) {
            pixel.swap(0, 2);
            pixel[3] = 255;
        }
        data
    }
}

impl Drop for DibSurface {
    fn drop(&mut self) {
        unsafe {
            if !self.previous.is_null() && !self.dc.is_null() {
                SelectObject(self.dc, self.previous);
            }
            if !self.bitmap.is_null() {
                DeleteObject(self.bitmap);
            }
            if !self.dc.is_null() {
                DeleteDC(self.dc);
            }
            if !self.screen.is_null() {
                ReleaseDC(null_mut(), self.screen);
            }
        }
    }
}

thread_local! {
    static REUSABLE_DIB: RefCell<Option<DibSurface>> = const { RefCell::new(None) };
}

fn with_reusable_dib<F, R>(width: u32, height: u32, f: F) -> io::Result<R>
where
    F: FnOnce(&DibSurface) -> io::Result<R>,
{
    REUSABLE_DIB.with(|slot| {
        let mut guard = slot.borrow_mut();
        let needs_new = match guard.as_ref() {
            Some(existing) => existing.width != width || existing.height != height,
            None => true,
        };
        if needs_new {
            *guard = Some(DibSurface::new(width, height)?);
        }
        let dib = guard
            .as_ref()
            .ok_or_else(|| io::Error::other("DIB unavailable"))?;
        f(dib)
    })
}

pub fn capture_region_rgba(bounds: CaptureRect) -> io::Result<Vec<u8>> {
    if bounds.width == 0 || bounds.height == 0 {
        return Err(io::Error::other("Capture region must be non-empty"));
    }
    let _pixels = PhysicalPixels::enter()?;
    with_reusable_dib(bounds.width, bounds.height, |dib| unsafe {
        if BitBlt(
            dib.dc,
            0,
            0,
            bounds.width as i32,
            bounds.height as i32,
            dib.screen,
            bounds.x,
            bounds.y,
            SRCCOPY | CAPTUREBLT,
        ) == 0
            || GdiFlush() == 0
        {
            return Err(io::Error::last_os_error());
        }
        Ok(dib.read_rgba())
    })
}

pub fn capture_window_rgba(hwnd_raw: usize) -> io::Result<(CaptureRect, Vec<u8>)> {
    let hwnd: HWND = hwnd_raw as HWND;
    let _pixels = PhysicalPixels::enter()?;
    unsafe {
        if IsWindow(hwnd) == 0 || IsWindowVisible(hwnd) == 0 || IsIconic(hwnd) != 0 {
            return Err(io::Error::other("Window is not visible and restored"));
        }
        let mut rect = RECT {
            left: 0,
            top: 0,
            right: 0,
            bottom: 0,
        };
        if GetWindowRect(hwnd, &mut rect) == 0 {
            return Err(io::Error::last_os_error());
        }
        let width = (rect.right - rect.left).max(0) as u32;
        let height = (rect.bottom - rect.top).max(0) as u32;
        if width == 0 || height == 0 {
            return Err(io::Error::other("Window has zero physical bounds"));
        }
        let bounds = CaptureRect {
            x: rect.left,
            y: rect.top,
            width,
            height,
        };
        let rgba = with_reusable_dib(width, height, |dib| {
            let printed = PrintWindow(hwnd, dib.dc, PW_RENDERFULLCONTENT) != 0;
            if !printed
                && BitBlt(
                    dib.dc,
                    0,
                    0,
                    width as i32,
                    height as i32,
                    dib.screen,
                    bounds.x,
                    bounds.y,
                    SRCCOPY | CAPTUREBLT,
                ) == 0
            {
                return Err(io::Error::last_os_error());
            }
            if GdiFlush() == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(dib.read_rgba())
        })?;
        Ok((bounds, rgba))
    }
}

pub fn diff_ratio_rgba(prev: &[u8], curr: &[u8], channel_threshold: u8) -> f64 {
    if prev.len() != curr.len() || prev.is_empty() {
        return 1.0;
    }
    let mut changed = 0usize;
    let total = prev.len() / 4;
    for (a, b) in prev.chunks_exact(4).zip(curr.chunks_exact(4)) {
        if a[0].abs_diff(b[0]) > channel_threshold
            || a[1].abs_diff(b[1]) > channel_threshold
            || a[2].abs_diff(b[2]) > channel_threshold
        {
            changed += 1;
        }
    }
    changed as f64 / total.max(1) as f64
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dib_surface_and_region_capture_reuse_work() {
        let bounds = virtual_screen_bounds().expect("virtual screen bounds");
        assert!(bounds.width > 0 && bounds.height > 0);
        let region = CaptureRect {
            x: bounds.x,
            y: bounds.y,
            width: 64,
            height: 64,
        };
        let frame1 = capture_region_rgba(region).expect("first region capture");
        let frame2 = capture_region_rgba(region).expect("reused dib capture");
        assert_eq!(frame1.len(), 64 * 64 * 4);
        assert_eq!(frame2.len(), 64 * 64 * 4);
        assert!(diff_ratio_rgba(&frame1, &frame1, 8) == 0.0);
    }

    #[test]
    fn diff_ratio_detects_changed_pixels() {
        let a = vec![10u8, 10, 10, 255, 10, 10, 10, 255];
        let b = vec![10u8, 10, 10, 255, 240, 240, 240, 255];
        assert!((diff_ratio_rgba(&a, &b, 12) - 0.5).abs() < 1e-9);
    }
}
