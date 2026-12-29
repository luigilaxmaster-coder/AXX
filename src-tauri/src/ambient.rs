//! Non-activating, click-through Ambient Perimeter overlay window managed by Tauri.
//! Multi-monitor & mixed-DPI aware, per-app quiet suppression, and zero paint cost at idle.
use serde::Deserialize;
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindowBuilder};

const PERIMETER_LABEL: &str = "ambient-perimeter";

#[derive(Debug, Deserialize, Default)]
pub struct SpatialAnchorPayload {
    pub x: Option<f64>,
    pub y: Option<f64>,
}

#[derive(Debug, Deserialize, Default)]
pub struct AmbientPrefsPayload {
    pub fullscreen_respect: Option<bool>,
    pub quiet_apps: Option<Vec<String>>,
}

#[derive(Debug, Deserialize)]
pub struct AmbientPayload {
    pub state: Option<String>,
    pub visual_mode: Option<String>,
    pub spatial_anchor: Option<SpatialAnchorPayload>,
    pub preferences: Option<AmbientPrefsPayload>,
}

// Shown and hidden natively: tao's show() activates the window and would take the keyboard from the app being used.
#[cfg(windows)]
fn show_passthrough_window(w: &tauri::WebviewWindow) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, GWL_EXSTYLE, HWND_TOPMOST, SetWindowLongPtrW, SetWindowPos,
        SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
        WS_EX_TRANSPARENT,
    };
    let _ = w.set_ignore_cursor_events(true);
    if let Ok(hwnd) = w.hwnd() {
        unsafe {
            let ex = GetWindowLongPtrW(hwnd.0 as _, GWL_EXSTYLE);
            let next = ex | (WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) as isize;
            SetWindowLongPtrW(hwnd.0 as _, GWL_EXSTYLE, next);
            SetWindowPos(
                hwnd.0 as _,
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
            );
        }
    }
}

#[cfg(not(windows))]
fn show_passthrough_window(w: &tauri::WebviewWindow) {
    let _ = w.set_ignore_cursor_events(true);
    let _ = w.show();
}

#[cfg(windows)]
fn hide_passthrough_window(w: &tauri::WebviewWindow) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{ShowWindow, SW_HIDE};
    if let Ok(hwnd) = w.hwnd() {
        unsafe { ShowWindow(hwnd.0 as _, SW_HIDE) };
    }
}

#[cfg(not(windows))]
fn hide_passthrough_window(w: &tauri::WebviewWindow) {
    let _ = w.hide();
}

/// The overlay has no Tauri capability on purpose, so it cannot listen to events: the state is handed over as a JSON literal.
/// The same script serves before the page exists (it finds the state when it loads) and after.
fn apply_script(payload: &serde_json::Value) -> String {
    format!("window.__AXX_AMBIENT_FIRST={payload};window.__AXX_AMBIENT_APPLY?.(window.__AXX_AMBIENT_FIRST)")
}

#[cfg(windows)]
fn foreground_process_name() -> Option<String> {
    use windows_sys::Win32::Foundation::CloseHandle;
    use windows_sys::Win32::System::Threading::{
        OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::{GetForegroundWindow, GetWindowThreadProcessId};
    unsafe {
        let hwnd = GetForegroundWindow();
        if hwnd.is_null() {
            return None;
        }
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(hwnd, &mut pid);
        if pid == 0 {
            return None;
        }
        let handle = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if handle.is_null() {
            return None;
        }
        let mut buf = [0u16; 512];
        let mut len = buf.len() as u32;
        let ok = QueryFullProcessImageNameW(handle, 0, buf.as_mut_ptr(), &mut len);
        CloseHandle(handle);
        if ok == 0 || len == 0 {
            return None;
        }
        let full = String::from_utf16_lossy(&buf[..len as usize]);
        full.rsplit(['\\', '/']).next().map(|s| s.to_lowercase())
    }
}

#[cfg(not(windows))]
fn foreground_process_name() -> Option<String> {
    None
}

fn is_quiet_app_foreground(quiet_apps: &[String]) -> bool {
    if quiet_apps.is_empty() {
        return false;
    }
    let Some(fg) = foreground_process_name() else {
        return false;
    };
    let fg_stem = fg.strip_suffix(".exe").unwrap_or(&fg);
    quiet_apps.iter().any(|q| {
        let low = q.trim().to_lowercase();
        let stem = low.strip_suffix(".exe").unwrap_or(&low);
        !stem.is_empty() && (fg_stem == stem || fg.contains(stem))
    })
}

fn target_monitor_bounds(app: &AppHandle, anchor: Option<&SpatialAnchorPayload>) -> (i32, i32, u32, u32) {
    if let Ok(monitors) = app.available_monitors() {
        if let Some(a) = anchor {
            if let (Some(ax), Some(ay)) = (a.x, a.y) {
                let px = ax.round() as i32;
                let py = ay.round() as i32;
                for m in &monitors {
                    let pos = m.position();
                    let sz = m.size();
                    if px >= pos.x
                        && px < pos.x + sz.width as i32
                        && py >= pos.y
                        && py < pos.y + sz.height as i32
                    {
                        return (pos.x, pos.y, sz.width.max(640), sz.height.max(480));
                    }
                }
            }
        }
        if let Ok(Some(primary)) = app.primary_monitor() {
            let pos = primary.position();
            let sz = primary.size();
            return (pos.x, pos.y, sz.width.max(640), sz.height.max(480));
        }
        if let Some(first) = monitors.first() {
            let pos = first.position();
            let sz = first.size();
            return (pos.x, pos.y, sz.width.max(640), sz.height.max(480));
        }
    }
    primary_work_bounds()
}

#[cfg(windows)]
fn primary_work_bounds() -> (i32, i32, u32, u32) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{GetSystemMetrics, SM_CXSCREEN, SM_CYSCREEN};
    unsafe {
        let w = GetSystemMetrics(SM_CXSCREEN).max(640) as u32;
        let h = GetSystemMetrics(SM_CYSCREEN).max(480) as u32;
        (0, 0, w, h)
    }
}

#[cfg(not(windows))]
fn primary_work_bounds() -> (i32, i32, u32, u32) {
    (0, 0, 1280, 720)
}

#[tauri::command]
pub fn ambient_perimeter_hide(app: AppHandle) -> Result<(), String> {
    if let Some(w) = app.get_webview_window(PERIMETER_LABEL) {
        hide_passthrough_window(&w);
    }
    Ok(())
}

// async: a sync command runs on the main thread, and building the perimeter webview there
// deadlocks the event loop on Windows, which stalls every IPC call while a mission is active.
#[tauri::command]
pub async fn ambient_perimeter_sync(app: AppHandle, state_json: String) -> Result<bool, String> {
    let parsed: AmbientPayload = serde_json::from_str(&state_json).map_err(|e| e.to_string())?;
    let mut payload: serde_json::Value = serde_json::from_str(&state_json).map_err(|e| e.to_string())?;
    let state_name = parsed.state.as_deref().unwrap_or("idle");
    let mode_name = parsed.visual_mode.as_deref().unwrap_or("ambient");
    let prefs = parsed.preferences.unwrap_or_default();
    let respect_fs = prefs.fullscreen_respect.unwrap_or(true);
    let quiet_list = prefs.quiet_apps.unwrap_or_default();
    let suppressed_fs = respect_fs && crate::foreground_fullscreen_state(&app).0;
    let suppressed_quiet = is_quiet_app_foreground(&quiet_list);

    if state_name == "idle" || mode_name == "minimal" || suppressed_fs || suppressed_quiet {
        if let Some(w) = app.get_webview_window(PERIMETER_LABEL) {
            if w.is_visible().unwrap_or(true) {
                // Otherwise the next show would start with the old glow and cursors.
                let _ = w.eval(apply_script(&payload));
                hide_passthrough_window(&w);
            }
        }
        return Ok(false);
    }

    let (x, y, width, height) = target_monitor_bounds(&app, parsed.spatial_anchor.as_ref());
    if let Some(map) = payload.as_object_mut() {
        // Physical origin of this monitor: the page cannot derive it when the screens have different scales.
        map.insert("monitor".into(), serde_json::json!({ "x": x, "y": y }));
    }
    let script = apply_script(&payload);
    let win = if let Some(existing) = app.get_webview_window(PERIMETER_LABEL) {
        let _ = existing.set_position(PhysicalPosition::new(x, y));
        let _ = existing.set_size(PhysicalSize::new(width, height));
        existing
    } else {
        let created = WebviewWindowBuilder::new(
            &app,
            PERIMETER_LABEL,
            WebviewUrl::App("ambient-perimeter.html".into()),
        )
        .title("Axx · ambient perimeter")
        .transparent(true)
        .decorations(false)
        .shadow(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .resizable(false)
        .visible(false)
        .focused(false)
        .initialization_script(script.as_str())
        .build()
        .map_err(|e| e.to_string())?;
        let _ = created.set_position(PhysicalPosition::new(x, y));
        let _ = created.set_size(PhysicalSize::new(width, height));
        created
    };

    show_passthrough_window(&win);
    win.eval(script).map_err(|e| e.to_string())?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ambient_payload_parses_anchor_and_quiet_apps() {
        let raw = r#"{"state":"executing","visual_mode":"ambient","spatial_anchor":{"x":420,"y":180},"preferences":{"fullscreen_respect":true,"quiet_apps":["SketchUp","notepad.exe"]}}"#;
        let parsed: AmbientPayload = serde_json::from_str(raw).unwrap();
        assert_eq!(parsed.state.as_deref(), Some("executing"));
        assert_eq!(parsed.spatial_anchor.unwrap().x, Some(420.0));
        assert_eq!(parsed.preferences.unwrap().quiet_apps.unwrap().len(), 2);
    }

    #[test]
    fn what_a_window_says_stays_inside_the_json_literal() {
        let hostile = serde_json::json!({ "current_action": "\"};alert(1);//\n" });
        assert_eq!(
            apply_script(&hostile),
            r#"window.__AXX_AMBIENT_FIRST={"current_action":"\"};alert(1);//\n"};window.__AXX_AMBIENT_APPLY?.(window.__AXX_AMBIENT_FIRST)"#
        );
    }
}
