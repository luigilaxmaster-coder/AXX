//! Snapshot exclusion is temporary and restores each window's recording policy.
use tauri::{AppHandle, Manager, WebviewWindow};
use serde_json::{Value, json};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
static BUSY: AtomicBool = AtomicBool::new(false);
pub static ACTIVE: AtomicBool = AtomicBool::new(false);
static LIVE_EPOCH: AtomicU64 = AtomicU64::new(0);

fn clear_live(app: &AppHandle) -> u64 {
    let epoch = LIVE_EPOCH.fetch_add(1, Ordering::AcqRel) + 1;
    for (label, w) in app.webview_windows() {
        if label.strip_prefix("magic-pen-live-").and_then(|v| v.parse::<u64>().ok()).is_some_and(|v| v < epoch) {
            let _ = w.destroy();
        }
    }
    epoch
}

#[cfg(windows)]
fn live_geometry_valid(value: &Value) -> bool {
    use windows_sys::Win32::UI::WindowsAndMessaging::{GetWindowRect, GetWindowThreadProcessId, GetForegroundWindow, IsIconic};
    let Some(hwnd) = value["window"]["window_id"].as_i64() else { return false; };
    let mut rect = windows_sys::Win32::Foundation::RECT { left:0, top:0, right:0, bottom:0 };
    let mut pid = 0;
    unsafe {
        let handle = hwnd as windows_sys::Win32::Foundation::HWND;
        GetWindowThreadProcessId(handle, &mut pid);
        if GetForegroundWindow() != handle || IsIconic(handle) != 0 || GetWindowRect(handle, &mut rect) == 0
            || Some(pid as u64) != value["window"]["pid"].as_u64() { return false; }
    }
    let b = &value["window"]["bounds"];
    [("x",rect.left),("y",rect.top),("width",rect.right-rect.left),("height",rect.bottom-rect.top)]
        .iter().all(|(k,n)| b[k].as_f64().is_some_and(|v| (v-*n as f64).abs()<1.0))
}

/// Coordinates come from the backend's semantic resolver, never from IPC callers.
#[tauri::command]
pub async fn magic_pen_live_guide(app: AppHandle, window: WebviewWindow, body: Option<Value>) -> Result<Value, String> {
    if window.label() != "main" { return Err("Only Axx can resolve a live guide".into()); }
    let epoch = clear_live(&app);
    let Some(body) = body else { return Ok(json!({"state":"STOPPED"})); };
    if !ACTIVE.load(Ordering::Acquire) { return Err("Open Magic Pen before guiding".into()); }
    let connection = app.state::<crate::HostState>().backend.lock().unwrap().clone().ok_or("Backend unavailable")?;
    let value = tauri::async_runtime::spawn_blocking(move || crate::request_backend(&connection,
        "POST", "/axx-api/agents/v1/sentinel/guide/tick", Some(body))).await.map_err(|e| e.to_string())??;
    if LIVE_EPOCH.load(Ordering::Acquire) != epoch || !ACTIVE.load(Ordering::Acquire) { return Err("Guide was stopped".into()); }
    if value["bounds"].is_object() {
        #[cfg(windows)] {
            if !live_geometry_valid(&value) { return Ok(json!({"state":"TARGET_UNAVAILABLE", "bounds":null})); }
            let b = &value["bounds"];
            let number = |key: &str| b[key].as_f64().filter(|v| v.is_finite() && v.abs() <= 1_000_000.0).ok_or("Invalid target geometry");
            let (x,y,width,height) = (number("x")?,number("y")?,number("width")?,number("height")?);
            if width<4.0 || height<4.0 || width>7680.0 || height>4320.0 { return Err("Target exceeds overlay budget".into()); }
            let region = crate::capture::Region{x:x.round() as i32,y:y.round() as i32,width:width.round() as u32,height:height.round() as u32};
            // Each generation owns its own handle. A stopped asynchronous tick
            // cannot destroy or reuse a replacement tick's overlay.
            let label = format!("magic-pen-live-{epoch}");
            let overlay = crate::capture::surface(&app,&label,"magic-pen-live.html".into(),region,false)?;
            if LIVE_EPOCH.load(Ordering::Acquire) != epoch || !ACTIVE.load(Ordering::Acquire) {
                let _ = overlay.destroy();
                return Err("Guide was stopped".into());
            }
            overlay.set_title("Axx · Magic Pen").map_err(|e| e.to_string())?;
            let watched = value.clone();
            std::thread::spawn(move || {
                for _ in 0..6 {
                    std::thread::sleep(std::time::Duration::from_millis(100));
                    if LIVE_EPOCH.load(Ordering::Acquire) != epoch { let _ = overlay.destroy(); return; }
                    if !live_geometry_valid(&watched) { break; }
                }
                let _ = overlay.destroy();
            });
        }
    }
    Ok(value)
}

// A non-blocking lease serializes every change of the main window's capture
// affinity. Unlike a check followed by a write, acquisition is atomic and may
// remain owned across the asynchronous native capture without blocking the UI.
pub struct AffinityLease;
impl AffinityLease {
    pub fn acquire(message: &str) -> Result<Self, String> {
        BUSY.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire)
            .map(|_| Self).map_err(|_| message.to_owned())
    }
}
impl Drop for AffinityLease {
    fn drop(&mut self) { BUSY.store(false, Ordering::Release); }
}

#[tauri::command]
pub fn magic_pen_session(app: AppHandle, window: WebviewWindow, active: bool) -> Result<(), String> {
    if window.label() != "main" { return Err("Sólo Axx puede activar Magic Pen".into()); }
    ACTIVE.store(active, Ordering::Release);
    if !active { clear_live(&app); }
    Ok(())
}

struct CaptureGuard { windows: Vec<(WebviewWindow, u32)>, _lease: AffinityLease }
impl Drop for CaptureGuard {
    fn drop(&mut self) {
        #[cfg(windows)]
        for (window, affinity) in &self.windows {
            if let Ok(hwnd) = window.hwnd() {
                if unsafe { windows_sys::Win32::UI::WindowsAndMessaging::SetWindowDisplayAffinity(hwnd.0 as _, *affinity) } == 0 {
                    log::error!("Could not restore capture affinity for {}", window.label());
                }
            }
        }
    }
}

#[tauri::command]
pub async fn magic_pen_capture(app: AppHandle, window: WebviewWindow, monitor: String) -> Result<Value, String> {
    if window.label() != "main" { return Err("La captura sólo se inicia desde Axx".into()); }
    let lease = AffinityLease::acquire("Hay una captura o un cambio de grabación en curso")?;
    let mut guard = CaptureGuard { windows: Vec::new(), _lease: lease };
    let position = window.inner_position().map_err(|e| e.to_string())?;
    let scale = window.scale_factor().map_err(|e| e.to_string())?;
    let monitor = if monitor.is_empty() {
        let m = window.current_monitor().map_err(|e| e.to_string())?.ok_or("Pantalla no disponible")?;
        let p = m.position(); let s = m.size();
        format!("{},{},{},{}", p.x, p.y, p.x as i64 + s.width as i64, p.y as i64 + s.height as i64)
    } else { monitor };
    #[cfg(windows)]
    for w in app.webview_windows().into_values() {
        let hwnd = w.hwnd().map_err(|e| e.to_string())?;
        let mut previous = 0;
        unsafe {
            use windows_sys::Win32::UI::WindowsAndMessaging::{GetWindowDisplayAffinity, SetWindowDisplayAffinity};
            if GetWindowDisplayAffinity(hwnd.0 as _, &mut previous) == 0 { return Err("No se pudo comprobar la política de captura".into()); }
            guard.windows.push((w, previous));
            if SetWindowDisplayAffinity(hwnd.0 as _, 0x11) == 0 { return Err("No se pudo excluir Axx de la captura".into()); }
        }
    }
    let connection = app.state::<crate::HostState>().backend.lock().unwrap().clone().ok_or("Backend no disponible")?;
    let result = tauri::async_runtime::spawn_blocking(move || {
        std::thread::sleep(std::time::Duration::from_millis(120));
        crate::request_backend(&connection, "POST", "/axx-api/pen/capture", Some(json!({"monitor":monitor})))
    }).await.map_err(|e| e.to_string())?;
    drop(guard);
    let mut document = result?;
    if window.inner_position().map_err(|e| e.to_string())? != position
        || window.scale_factor().map_err(|e| e.to_string())? != scale {
        return Err("La pantalla cambió durante la captura. Selecciona otra vez.".into());
    }
    document["viewport"] = json!({"x":position.x,"y":position.y,"scale":scale});
    Ok(document)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn affinity_lease_excludes_competing_changes_and_releases_on_error() {
        let first = AffinityLease::acquire("busy").unwrap();
        assert!(AffinityLease::acquire("busy").is_err());
        assert!(std::thread::spawn(|| AffinityLease::acquire("busy").is_err()).join().unwrap());
        drop(first);
        let failed = (|| -> Result<(), String> {
            let _lease = AffinityLease::acquire("busy")?;
            Err("capture failed".into())
        })();
        assert!(failed.is_err());
        assert!(AffinityLease::acquire("busy").is_ok());
    }
}
