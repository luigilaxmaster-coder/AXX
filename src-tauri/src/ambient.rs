//! Non-activating, click-through Ambient Perimeter overlay window managed by Tauri.
use serde::Deserialize;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindowBuilder};

const PERIMETER_LABEL: &str = "ambient-perimeter";

#[derive(Debug, Deserialize)]
pub struct AmbientPayload {
    pub state: Option<String>,
    pub visual_mode: Option<String>,
}

#[cfg(windows)]
fn configure_passthrough_window(w: &tauri::WebviewWindow) {
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, GWL_EXSTYLE, HWND_TOPMOST, SetWindowLongPtrW, SetWindowPos,
        SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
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
                SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE,
            );
        }
    }
}

#[cfg(not(windows))]
fn configure_passthrough_window(w: &tauri::WebviewWindow) {
    let _ = w.set_ignore_cursor_events(true);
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
        let _ = w.hide();
    }
    Ok(())
}

#[tauri::command]
pub fn ambient_perimeter_sync(app: AppHandle, state_json: String) -> Result<bool, String> {
    let parsed: AmbientPayload = serde_json::from_str(&state_json).map_err(|e| e.to_string())?;
    let state_name = parsed.state.as_deref().unwrap_or("idle");
    let mode_name = parsed.visual_mode.as_deref().unwrap_or("ambient");

    if state_name == "idle" || mode_name == "minimal" || crate::foreground_fullscreen_state(&app).0 {
        if let Some(w) = app.get_webview_window(PERIMETER_LABEL) {
            let _ = w.hide();
        }
        return Ok(false);
    }

    let (x, y, width, height) = primary_work_bounds();
    let win = if let Some(existing) = app.get_webview_window(PERIMETER_LABEL) {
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
        .build()
        .map_err(|e| e.to_string())?;
        let _ = created.set_position(PhysicalPosition::new(x, y));
        let _ = created.set_size(PhysicalSize::new(width, height));
        configure_passthrough_window(&created);
        created
    };

    configure_passthrough_window(&win);
    let _ = win.show();
    let payload: serde_json::Value = serde_json::from_str(&state_json).map_err(|e| e.to_string())?;
    let _ = win.emit("axx-ambient-state", payload);
    Ok(true)
}
