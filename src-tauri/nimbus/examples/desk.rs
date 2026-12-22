//! Real-desktop bench. `desk run <out.json> [scene] [quality]` plays on the screen for about a minute.
//! Input is only injected into a window this bench owns, and only when nobody is using the computer.
use axx_nimbus::{domain::*, service::*};
use std::time::{Duration, Instant};
use windows::Win32::Foundation::*;
use windows::Win32::Graphics::Gdi::*;
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::ProcessStatus::*;
use windows::Win32::System::SystemInformation::GetTickCount;
use windows::Win32::System::Threading::*;
use windows::Win32::UI::Input::KeyboardAndMouse::*;
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::core::w;

const COUNTS: u32 = WM_APP + 1;
static mut SEEN: [isize; 4] = [0; 4];

unsafe extern "system" fn target_proc(h: HWND, m: u32, wp: WPARAM, l: LPARAM) -> LRESULT {
    unsafe {
        match m {
            WM_LBUTTONDOWN => { SEEN[0] += 1; SetCapture(h); }
            WM_LBUTTONUP => { SEEN[1] += 1; let _ = ReleaseCapture(); }
            WM_MOUSEWHEEL => SEEN[2] += 1,
            WM_MOUSEMOVE if wp.0 & 1 != 0 => SEEN[3] += 1,
            COUNTS => return LRESULT(SEEN[wp.0]),
            WM_DESTROY => PostQuitMessage(0),
            _ => return DefWindowProcW(h, m, wp, l),
        }
        LRESULT(0)
    }
}

/// A plain window in another process: half white, half dark, like the user's own applications.
fn target() {
    unsafe {
        axx_nimbus::overlay::physical_pixels();
        let i = GetModuleHandleW(None).unwrap();
        let class = w!("NimbusBenchTarget");
        RegisterClassW(&WNDCLASSW { lpfnWndProc: Some(target_proc), hInstance: i.into(), lpszClassName: class, hbrBackground: HBRUSH(GetStockObject(WHITE_BRUSH).0), ..Default::default() });
        CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOPMOST, class, w!("Nimbus bench"), WS_POPUP | WS_VISIBLE, 500, 260, 900, 560, None, None, Some(i.into()), None).unwrap();
        let mut m = MSG::default();
        while GetMessageW(&mut m, None, 0, 0).as_bool() { DispatchMessageW(&m); }
    }
}

fn cpu_s() -> f64 {
    let (mut a, mut b, mut k, mut u) = Default::default();
    unsafe { GetProcessTimes(GetCurrentProcess(), &mut a, &mut b, &mut k, &mut u).unwrap() };
    let f = |t: FILETIME| ((t.dwHighDateTime as u64) << 32 | t.dwLowDateTime as u64) as f64 / 1e7;
    f(k) + f(u)
}
fn memory_mib() -> f64 {
    let mut c = PROCESS_MEMORY_COUNTERS::default();
    unsafe { GetProcessMemoryInfo(GetCurrentProcess(), &mut c, size_of_val(&c) as u32).unwrap() };
    c.PagefileUsage as f64 / 1048576.0
}
fn handles() -> u32 {
    let mut n = 0;
    unsafe { GetProcessHandleCount(GetCurrentProcess(), &mut n).unwrap() };
    n
}
fn overlay() -> bool {
    unsafe { FindWindowW(w!("AxxNimbusOverlay"), None) }.is_ok_and(|h| !h.is_invalid())
}
/// Nothing of the overlay is on screen: no window, or fully transparent.
fn gone() -> bool {
    let Ok(h) = (unsafe { FindWindowW(w!("AxxNimbusOverlay"), None) }) else { return true };
    let mut alpha = 255u8;
    unsafe { GetLayeredWindowAttributes(h, None, Some(&mut alpha), None) }.is_err() || alpha == 0
}
fn idle_ms() -> u32 {
    let mut i = LASTINPUTINFO { cbSize: size_of::<LASTINPUTINFO>() as u32, dwTime: 0 };
    unsafe { let _ = GetLastInputInfo(&mut i); GetTickCount().wrapping_sub(i.dwTime) }
}
fn wait(what: &str, limit: f32, f: impl Fn() -> bool) -> f64 {
    let t = Instant::now();
    while !f() {
        assert!(t.elapsed().as_secs_f32() < limit, "timed out: {what}");
        std::thread::sleep(Duration::from_micros(500));
    }
    t.elapsed().as_secs_f64() * 1000.0
}
fn mouse(flags: MOUSE_EVENT_FLAGS, data: i32) {
    let i = INPUT { r#type: INPUT_MOUSE, Anonymous: INPUT_0 { mi: MOUSEINPUT { dwFlags: flags, mouseData: data as u32, ..Default::default() } } };
    unsafe { SendInput(&[i], size_of::<INPUT>() as i32) };
}

/// (clicks sent, clicks received, wheel received, drag moves received), or why it could not run.
fn input_test(t: HWND) -> Result<[isize; 4], String> {
    if idle_ms() < 5000 {
        return Err("someone is using the computer".into());
    }
    unsafe {
        let mut home = POINT::default();
        let _ = GetCursorPos(&mut home);
        let mut sent = 0;
        let own = |x, y| { let _ = SetCursorPos(x, y); WindowFromPoint(POINT { x, y }) == t };
        for i in 0..100 {
            let (x, y) = (560 + (i * 83) % 780, 300 + (i * 47) % 480);
            if !own(x, y) { return Err(format!("hit test at {x},{y} is not the window below")); }
            mouse(MOUSEEVENTF_LEFTDOWN, 0);
            mouse(MOUSEEVENTF_LEFTUP, 0);
            sent += 1;
            std::thread::sleep(Duration::from_millis(12));
        }
        for _ in 0..20 { if own(900, 500) { mouse(MOUSEEVENTF_WHEEL, 120); } std::thread::sleep(Duration::from_millis(8)); }
        if own(600, 400) {
            mouse(MOUSEEVENTF_LEFTDOWN, 0);
            for x in 0..40 { let _ = SetCursorPos(600 + x * 10, 400 + x * 5); std::thread::sleep(Duration::from_millis(8)); }
            mouse(MOUSEEVENTF_LEFTUP, 0);
        }
        std::thread::sleep(Duration::from_millis(100));
        let _ = SetCursorPos(home.x, home.y);
        let n = |k: usize| SendMessageW(t, COUNTS, Some(WPARAM(k)), None).0;
        Ok([sent, n(0) - 1, n(2), n(3)])
    }
}

/// Pixels of our own bench window with the overlay above it, as the screen shows them.
fn grab(path: &str) {
    unsafe {
        let (w, h) = (900, 560);
        let screen = GetDC(None);
        let dc = CreateCompatibleDC(Some(screen));
        let bmp = CreateCompatibleBitmap(screen, w, h);
        let old = SelectObject(dc, bmp.into());
        BitBlt(dc, 0, 0, w, h, Some(screen), 500, 260, SRCCOPY | CAPTUREBLT).unwrap();
        let mut info = BITMAPINFO::default();
        info.bmiHeader = BITMAPINFOHEADER { biSize: 40, biWidth: w, biHeight: -h, biPlanes: 1, biBitCount: 32, ..Default::default() };
        let mut px = vec![0u8; (w * h * 4) as usize];
        GetDIBits(dc, bmp, 0, h as u32, Some(px.as_mut_ptr() as _), &mut info, DIB_RGB_COLORS);
        SelectObject(dc, old);
        let _ = DeleteObject(bmp.into());
        let _ = DeleteDC(dc);
        ReleaseDC(None, screen);
        std::fs::write(path, px).unwrap();
    }
}

fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    if a[0] == "target" { return target(); }
    axx_nimbus::overlay::physical_pixels();
    let out = &a[1];
    let scene = Scene::parse(a.get(2).map_or("rain", |s| s)).unwrap();
    let quality = serde_json::from_value(serde_json::json!(a.get(3).map_or("auto", |s| s))).unwrap();
    let dir = std::env::temp_dir().join(format!("nimbus-desk-{}", std::process::id()));
    let service = Service::start(dir.clone(), World::default(), Box::new(|_| {}));
    service.configure(Settings { enabled: true, mode: Mode::Manual, quality, ..Default::default() }).unwrap();
    let play = |s, d| service.play(PlayRequest { scene: Some(s), duration_seconds: Some(d), seed: Some(7), ..Default::default() });
    struct Below(std::process::Child);
    impl Drop for Below { fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); } }
    let _below = Below(std::process::Command::new(std::env::current_exe().unwrap()).arg("target").spawn().unwrap());
    let find = || unsafe { FindWindowW(w!("NimbusBenchTarget"), None) }.ok();
    wait("bench window", 5.0, || find().is_some());
    let target = find().unwrap();
    std::thread::sleep(Duration::from_millis(300));

    // The user may change windows meanwhile, so only our own processes count as stolen focus.
    let ours = |h: HWND| unsafe { let mut p = 0; GetWindowThreadProcessId(h, Some(&mut p)); p == std::process::id() };
    let stolen = std::cell::Cell::new(0);
    let watch = |s: f32| { let t = Instant::now(); while t.elapsed().as_secs_f32() < s { if ours(unsafe { GetForegroundWindow() }) { stolen.set(stolen.get() + 1); } std::thread::sleep(Duration::from_millis(20)); } };

    println!("context: {:?}", axx_nimbus::overlay::blocked(&service.settings()));
    let t = Instant::now();
    play(scene, 22).unwrap();
    wait("first frame", 10.0, || service.status().state == State::Playing);
    let cold_ms = t.elapsed().as_secs_f64() * 1000.0;
    watch(6.0);
    let input = input_test(target);
    watch(4.0);
    grab(&format!("{out}.bgra"));
    let (c0, t0) = (cpu_s(), Instant::now());
    watch(6.0);
    let cpu_pct = (cpu_s() - c0) / t0.elapsed().as_secs_f64() * 100.0;
    let playing = service.status().stats;
    let mem_playing = memory_mib();
    wait("natural end", 20.0, || !overlay());

    axx_nimbus::overlay::punctual();
    let mut stops = Vec::new();
    for _ in 0..20 {
        play(scene, 22).unwrap();
        wait("shown", 5.0, || service.status().state == State::Playing && overlay());
        std::thread::sleep(Duration::from_millis(250));
        let t = Instant::now();
        service.stop();
        wait("gone", 2.0, gone);
        stops.push(t.elapsed().as_secs_f64() * 1000.0);
        wait("closed", 2.0, || !overlay());
    }
    stops.sort_by(f64::total_cmp);
    let (m0, h0) = (memory_mib(), handles());
    for i in 0..80 {
        play(Scene::ALL[i % 20], 22).unwrap();
        wait("shown", 5.0, || service.status().state == State::Playing && overlay());
        service.stop();
        wait("gone", 2.0, || !overlay());
    }
    let (m1, h1) = (memory_mib(), handles());
    let (c0, t0) = (cpu_s(), Instant::now());
    std::thread::sleep(Duration::from_secs(8));
    let idle_cpu_pct = (cpu_s() - c0) / t0.elapsed().as_secs_f64() * 100.0;
    let input = input.map_or_else(|e| serde_json::json!({"skipped": e}), |i| serde_json::json!({"sent": i[0], "clicks": i[1], "wheel_of_20": i[2], "drag_moves": i[3]}));
    let report = serde_json::json!({
        "scene": scene, "quality": quality, "stats": playing, "cold_start_ms": cold_ms, "cpu_pct_of_one_core": cpu_pct,
        "commit_playing_mib": mem_playing, "input": input, "foreground_stolen_samples": stolen.get(),
        "stop_ms": {"n": stops.len(), "p50": stops[9], "p95": stops[18], "max": stops[19], "definition": "stop() until the overlay has opacity 0 or no window"},
        "cycles_80": {"commit_mib": [m0, m1], "handles": [h0, h1]},
        "idle": {"overlay_window": overlay(), "cpu_pct_of_one_core": idle_cpu_pct}
    });
    std::fs::write(out, serde_json::to_vec_pretty(&report).unwrap()).unwrap();
    println!("{report:#}");
    drop(service);
    let _ = std::fs::remove_dir_all(dir);
}
