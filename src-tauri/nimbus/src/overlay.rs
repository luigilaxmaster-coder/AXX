//! The Win32 side: one transparent, click-through, never-activated window, and what surrounds it.
use crate::domain::{MonitorPolicy, Settings};
use crate::stage::Edge;
use windows::Win32::Foundation::*;
use windows::Win32::Graphics::Dwm::*;
use windows::Win32::Graphics::Gdi::*;
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Power::{GetSystemPowerStatus, SYSTEM_POWER_STATUS};
use windows::Win32::System::StationsAndDesktops::*;
use windows::Win32::System::Threading::*;
use windows::Win32::UI::HiDpi::*;
use windows::Win32::UI::Shell::*;
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::core::{BOOL, PCWSTR, PWSTR, w};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Area {
    pub x: i32,
    pub y: i32,
    pub w: u32,
    pub h: u32,
}

/// Physical pixels everywhere, whatever the host process declared.
pub fn physical_pixels() {
    unsafe { SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) };
}

/// The frame loop needs little time but needs it punctually, also while the computer is busy.
pub fn punctual() {
    let _ = unsafe { SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST) };
}

fn monitor_area(m: HMONITOR) -> Option<Area> {
    let mut i = MONITORINFO { cbSize: size_of::<MONITORINFO>() as u32, ..Default::default() };
    unsafe { GetMonitorInfoW(m, &mut i) }.as_bool().then(|| {
        let r = i.rcMonitor;
        Area { x: r.left, y: r.top, w: (r.right - r.left) as u32, h: (r.bottom - r.top) as u32 }
    })
}

pub fn monitor(policy: MonitorPolicy) -> HMONITOR {
    unsafe {
        let mut p = POINT::default();
        if policy == MonitorPolicy::Active {
            let _ = GetCursorPos(&mut p);
            let fg = GetForegroundWindow();
            if !fg.is_invalid() && !is_shell(fg) {
                return MonitorFromWindow(fg, MONITOR_DEFAULTTOPRIMARY);
            }
        }
        MonitorFromPoint(p, MONITOR_DEFAULTTOPRIMARY)
    }
}

pub fn target_area(policy: MonitorPolicy) -> Option<Area> {
    if policy == MonitorPolicy::All {
        // One window over the whole virtual desktop: one simulation, no seams between monitors.
        let m = |i| unsafe { GetSystemMetrics(i) };
        let (w, h) = (m(SM_CXVIRTUALSCREEN), m(SM_CYVIRTUALSCREEN));
        return (w > 0 && h > 0).then(|| Area { x: m(SM_XVIRTUALSCREEN), y: m(SM_YVIRTUALSCREEN), w: w as u32, h: h as u32 });
    }
    monitor_area(monitor(policy)).filter(|a| a.w > 0 && a.h > 0)
}

unsafe extern "system" fn procedure(hwnd: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    unsafe {
        match msg {
            WM_NCHITTEST => LRESULT(HTTRANSPARENT as isize),
            WM_MOUSEACTIVATE => LRESULT(MA_NOACTIVATE as isize),
            WM_DISPLAYCHANGE | WM_DPICHANGED => {
                let _ = PostThreadMessageW(GetCurrentThreadId(), WM_APP, WPARAM(0), LPARAM(0));
                LRESULT(0)
            }
            _ => DefWindowProcW(hwnd, msg, w, l),
        }
    }
}

pub struct Overlay {
    pub hwnd: HWND,
    pub area: Area,
}

impl Overlay {
    /// Created hidden: nothing is shown until the first transparent frame is committed.
    pub fn new(area: Area) -> windows::core::Result<Self> {
        const CLASS: PCWSTR = w!("AxxNimbusOverlay");
        unsafe {
            let instance: HINSTANCE = GetModuleHandleW(None)?.into();
            RegisterClassW(&WNDCLASSW { lpfnWndProc: Some(procedure), hInstance: instance, lpszClassName: CLASS, ..Default::default() });
            let hwnd = CreateWindowExW(
                WS_EX_NOREDIRECTIONBITMAP | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
                CLASS, w!("Axx Nimbus"), WS_POPUP, area.x, area.y, area.w as i32, area.h as i32, None, None, Some(instance), None,
            )?;
            SetLayeredWindowAttributes(hwnd, COLORREF(0), 255, LWA_ALPHA)?;
            // Otherwise the shell takes us for a full-screen application and silences the user's notifications.
            SetPropW(hwnd, w!("NonRudeHWND"), Some(HANDLE(1 as _)))?;
            Ok(Self { hwnd, area })
        }
    }
    pub fn show(&self) {
        unsafe {
            let _ = SetWindowPos(self.hwnd, Some(HWND_TOPMOST), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW);
        }
    }
    /// Keep the overlay out of screen capture, so refraction never feeds on itself.
    pub fn exclude_from_capture(&self) -> bool {
        unsafe { SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE) }.is_ok()
    }
}
impl Drop for Overlay {
    fn drop(&mut self) {
        unsafe {
            let _ = RemovePropW(self.hwnd, w!("NonRudeHWND"));
            let _ = DestroyWindow(self.hwnd);
        }
    }
}

/// Whole-window opacity, applied by the compositor. Works from any thread, so 0 makes the overlay
/// vanish even when its renderer is stuck.
pub fn fade(hwnd: isize, alpha: u8) {
    unsafe {
        let _ = SetLayeredWindowAttributes(HWND(hwnd as _), COLORREF(0), alpha, LWA_ALPHA);
    }
}

/// Milliseconds between refreshes of the area's monitor.
pub fn refresh_ms(area: Area) -> f32 {
    let centre = POINT { x: area.x + area.w as i32 / 2, y: area.y + area.h as i32 / 2 };
    let mut i = MONITORINFOEXW::default();
    i.monitorInfo.cbSize = size_of::<MONITORINFOEXW>() as u32;
    let mut mode = DEVMODEW { dmSize: size_of::<DEVMODEW>() as u16, ..Default::default() };
    let ok = unsafe {
        GetMonitorInfoW(MonitorFromPoint(centre, MONITOR_DEFAULTTONEAREST), &mut i.monitorInfo).as_bool()
            && EnumDisplaySettingsW(PCWSTR(i.szDevice.as_ptr()), ENUM_CURRENT_SETTINGS, &mut mode).as_bool()
    };
    // 0 and 1 mean "hardware default"; 59 is how 59.94 Hz is reported.
    if ok && mode.dmDisplayFrequency > 1 { 1000.0 / mode.dmDisplayFrequency as f32 } else { 1000.0 / 60.0 }
}

/// Dispatches this thread's messages. Returns true when displays changed.
pub fn pump() -> bool {
    let mut changed = false;
    unsafe {
        let mut m = MSG::default();
        while PeekMessageW(&mut m, None, 0, 0, PM_REMOVE).as_bool() {
            changed |= m.message == WM_APP && m.hwnd.is_invalid();
            DispatchMessageW(&m);
        }
    }
    changed
}

fn class_name(h: HWND) -> String {
    let mut b = [0u16; 64];
    let n = unsafe { GetClassNameW(h, &mut b) }.max(0) as usize;
    String::from_utf16_lossy(&b[..n])
}
fn is_shell(h: HWND) -> bool {
    matches!(class_name(h).as_str(), "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd")
}

/// Visible stretches of window top edges. Rectangles and stacking order only: no titles, no contents.
pub fn window_edges(area: Area) -> Vec<Edge> {
    unsafe extern "system" fn each(h: HWND, l: LPARAM) -> BOOL {
        let list = unsafe { &mut *(l.0 as *mut Vec<(HWND, RECT)>) };
        unsafe {
            if !IsWindowVisible(h).as_bool() || IsIconic(h).as_bool() || GetWindowLongW(h, GWL_EXSTYLE) as u32 & WS_EX_TRANSPARENT.0 != 0 {
                return true.into();
            }
            let mut cloaked = 0u32;
            let _ = DwmGetWindowAttribute(h, DWMWA_CLOAKED, &mut cloaked as *mut u32 as _, 4);
            let mut r = RECT::default();
            if cloaked != 0 || DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, &mut r as *mut RECT as _, size_of::<RECT>() as u32).is_err() {
                return true.into();
            }
            if r.right - r.left > 80 && r.bottom - r.top > 30 {
                list.push((h, r));
            }
        }
        (list.len() < 48).into()
    }
    let mut windows: Vec<(HWND, RECT)> = Vec::new();
    unsafe {
        let _ = EnumWindows(Some(each), LPARAM(&mut windows as *mut _ as isize));
    }
    edges_from(&windows.iter().map(|(h, r)| (h.0 as isize, *r, is_shell(*h) && class_name(*h) != "Shell_TrayWnd")).collect::<Vec<_>>(), area)
}

/// `windows` is front to back: (id, rectangle, belongs to the desktop itself).
fn edges_from(windows: &[(isize, RECT, bool)], area: Area) -> Vec<Edge> {
    let mut out = Vec::new();
    for (i, &(id, r, desktop)) in windows.iter().enumerate() {
        // A maximised window has no visible edge to land on.
        if desktop || r.top <= area.y + 6 || r.top >= area.y + area.h as i32 - 4 {
            continue;
        }
        let mut spans = vec![(r.left.max(area.x), r.right.min(area.x + area.w as i32))];
        for (_, f, d) in &windows[..i] {
            if *d || f.top > r.top || f.bottom <= r.top {
                continue;
            }
            spans = spans.into_iter().flat_map(|(a, b)| [(a, b.min(f.left)), (a.max(f.right), b)]).collect();
        }
        for (a, b) in spans.into_iter().filter(|(a, b)| b - a > 40) {
            let k = |v: i32| (v - area.x) as f32;
            out.push(Edge { id, x0: k(a), x1: k(b), y: (r.top - area.y) as f32, origin: k(r.left) });
        }
    }
    out.truncate(24);
    out
}

fn foreground_exe() -> Option<String> {
    unsafe {
        let mut pid = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), Some(&mut pid));
        let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid).ok()?;
        let mut b = [0u16; 512];
        let mut n = b.len() as u32;
        let ok = QueryFullProcessImageNameW(process, PROCESS_NAME_WIN32, PWSTR(b.as_mut_ptr()), &mut n).is_ok();
        let _ = CloseHandle(process);
        let path = String::from_utf16_lossy(&b[..n as usize]);
        ok.then(|| path.rsplit(['\\', '/']).next().unwrap_or("").to_lowercase())
    }
}

/// Why the overlay must not be on screen right now, in the user's words.
pub fn blocked(s: &Settings) -> Option<&'static str> {
    unsafe {
        if s.suspend_locked {
            // The input desktop is not ours while Windows is locked or showing UAC.
            match OpenInputDesktop(DESKTOP_CONTROL_FLAGS(0), false, DESKTOP_READOBJECTS) {
                Ok(d) => { let _ = CloseDesktop(d); }
                Err(_) => return Some("sesión bloqueada"),
            }
        }
        match SHQueryUserNotificationState() {
            Ok(QUNS_NOT_PRESENT) if s.suspend_locked => return Some("sesión bloqueada"),
            Ok(QUNS_BUSY | QUNS_RUNNING_D3D_FULL_SCREEN) if s.suspend_fullscreen => return Some("pantalla completa"),
            Ok(QUNS_PRESENTATION_MODE) if s.suspend_fullscreen => return Some("presentación"),
            Ok(QUNS_QUIET_TIME) if s.suspend_focus => return Some("concentración"),
            _ => {}
        }
        if s.suspend_battery_low && battery_low() {
            return Some("batería baja");
        }
        if !s.quiet_apps.is_empty() {
            if let Some(exe) = foreground_exe() {
                let stem = |n: &str| n.trim().to_lowercase().trim_end_matches(".exe").to_string();
                if s.quiet_apps.iter().any(|a| stem(a) == stem(&exe)) {
                    return Some("aplicación excluida");
                }
            }
        }
    }
    None
}

fn power() -> SYSTEM_POWER_STATUS {
    let mut p = SYSTEM_POWER_STATUS::default();
    unsafe {
        let _ = GetSystemPowerStatus(&mut p);
    }
    p
}
fn battery_low() -> bool {
    let p = power();
    p.ACLineStatus == 0 && (p.SystemStatusFlag == 1 || p.BatteryLifePercent <= 20)
}
pub fn on_battery() -> bool {
    power().ACLineStatus == 0
}

pub fn system_reduces_motion() -> bool {
    let mut on = BOOL(1);
    unsafe {
        let _ = SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, Some(&mut on as *mut BOOL as _), SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS(0));
    }
    !on.as_bool()
}

#[cfg(test)]
mod tests {
    use super::*;
    const A: Area = Area { x: -1920, y: 0, w: 1920, h: 1080 };
    fn r(left: i32, top: i32, right: i32, bottom: i32) -> RECT {
        RECT { left, top, right, bottom }
    }

    #[test]
    fn covered_edges_do_not_collect_rain() {
        let front = (1, r(-1500, 100, -1000, 700), false);
        let back = (2, r(-1700, 300, -600, 900), false);
        let e = edges_from(&[front, back], A);
        assert_eq!(e.iter().filter(|e| e.id == 1).count(), 1);
        let b: Vec<_> = e.iter().filter(|e| e.id == 2).map(|e| (e.x0, e.x1, e.y)).collect();
        assert_eq!(b, [(220.0, 420.0, 300.0), (920.0, 1320.0, 300.0)], "negative monitor origins map to the surface");
    }

    #[test]
    fn maximised_windows_and_the_desktop_have_no_edge() {
        assert!(edges_from(&[(1, r(-1920, 0, 0, 1040), false), (2, r(-1920, 50, 0, 1080), true)], A).is_empty());
    }
}
