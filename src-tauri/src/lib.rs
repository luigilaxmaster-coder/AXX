use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    collections::{HashMap, HashSet},
    fs,
    io::Read,
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use tauri::{AppHandle, Emitter, Manager, State};
mod resident;
mod system_media;
mod ambient;
#[cfg(windows)]
mod atmosphere;
mod capture;
#[cfg(windows)]
#[allow(dead_code)]
mod native_capture;
mod magic_pen;
mod realtime_chat;
mod dictation;
#[cfg(windows)]
mod dictation_audio;
#[cfg(windows)]
mod native_drop;
mod file_picker;
mod dictation_shortcut;

const MAX_MESSAGE: usize = 8 * 1024 * 1024;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}
impl Rect {
    fn valid(self) -> bool {
        [self.x, self.y, self.width, self.height]
            .iter()
            .all(|v| v.is_finite())
            && self.width > 0.0
            && self.height > 0.0
    }
    fn contains(self, x: f64, y: f64) -> bool {
        x >= self.x && x <= self.x + self.width && y >= self.y && y <= self.y + self.height
    }
}

#[derive(Clone)]
struct BackendConnection {
    port: u16,
    token: String,
    instance_id: String,
}

#[allow(dead_code)]
struct PixelMask {
    bounds: Rect,
    cols: usize,
    rows: usize,
    bits: Vec<bool>,
}
impl PixelMask {
    fn contains(&self, x: f64, y: f64) -> bool {
        let padded = Rect {
            x: self.bounds.x - 2.0,
            y: self.bounds.y - 2.0,
            width: self.bounds.width + 4.0,
            height: self.bounds.height + 4.0,
        };
        if !padded.contains(x, y) {
            return false;
        }
        let clamped_x = x.clamp(self.bounds.x, self.bounds.x + self.bounds.width);
        let clamped_y = y.clamp(self.bounds.y, self.bounds.y + self.bounds.height);
        let column = (((clamped_x - self.bounds.x) / self.bounds.width * self.cols as f64).floor()
            as usize)
            .min(self.cols - 1);
        let row = (((clamped_y - self.bounds.y) / self.bounds.height * self.rows as f64).floor() as usize)
            .min(self.rows - 1);
        // One sample of tolerance keeps the moving edge reachable between hit map updates.
        for r in row.saturating_sub(1)..=(row + 1).min(self.rows - 1) {
            for c in column.saturating_sub(1)..=(column + 1).min(self.cols - 1) {
                if self.bits[r * self.cols + c] {
                    return true;
                }
            }
        }
        false
    }
}

#[derive(Default)]
pub struct HostState {
    resident: Mutex<resident::Geometry>,
    desktop_error: Mutex<Option<String>>,
    frontend_active: AtomicBool,
    follow: AtomicBool,
    quitting: AtomicBool,
    layout_changing: AtomicBool,
    active_operations: std::sync::atomic::AtomicUsize,
    pub timer_task: Mutex<Option<Value>>,
    pub is_ignoring_cursor: Mutex<bool>,
    mouse_hook_ready: AtomicBool,
    pub interactive_regions: Mutex<Vec<Rect>>,
    pub hit_revision: Mutex<(u64, u64)>,
    /// Webview devicePixelRatio reported with the hit map (f64 bits; 0 = unknown).
    pub hit_dpr: std::sync::atomic::AtomicU64,
    pub prior_focus_hwnd: Mutex<isize>,
    pub allow_click_focus: AtomicBool,
    avatar_mask: Mutex<Option<PixelMask>>,
    pub backend_child: Mutex<Option<Child>>,
    backend: Mutex<Option<BackendConnection>>,
    backend_error: Mutex<Option<String>>,
    shortcut_error: Mutex<Option<String>>,
    restore_shortcut_error: Mutex<Option<String>>,
    restore_shortcut_available: AtomicBool,
    remote_voice_shortcut_error: Mutex<Option<String>>,
    active_requests: Mutex<HashSet<String>>,
    realtime_cancellations: Mutex<HashMap<String, Arc<AtomicBool>>>,
    data_dir: Mutex<PathBuf>,
    preferences_dirty: AtomicBool,
    runtime_revision: std::sync::atomic::AtomicU64,
    runtime_committed: Mutex<u64>,
    stopping: AtomicBool,
    #[cfg(windows)]
    job: Mutex<Option<WinHandle>>,
    #[cfg(windows)]
    instance: Mutex<Option<WinHandle>>,
    #[cfg(windows)]
    summon_event: Mutex<Option<WinHandle>>,
}

#[cfg(windows)]
struct WinHandle(isize);
#[cfg(windows)]
impl Drop for WinHandle {
    fn drop(&mut self) {
        unsafe {
            windows_sys::Win32::Foundation::CloseHandle(self.0 as _);
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct NativeStatusResponse {
    pub native: bool,
    pub window_visible: bool,
    pub shortcut: String,
    pub shortcut_error: Option<String>,
    pub restore_shortcut_error: Option<String>,
    pub restore_shortcut_available: bool,
    pub remote_voice_shortcut: String,
    pub remote_voice_shortcut_error: Option<String>,
    pub always_on_top: bool,
    pub autostart: bool,
    pub timer: Option<Value>,
    pub backend_ready: bool,
    pub backend_error: Option<String>,
    pub backend_instance: Option<String>,
    pub data_directory: String,
    pub desktop: Option<resident::DesktopStatus>,
    pub pointer: Option<Value>,
}

fn pointer_status(app: &AppHandle) -> Option<Value> {
    #[cfg(windows)]
    {
        use windows_sys::Win32::{Foundation::POINT, Graphics::Gdi::ScreenToClient, UI::{HiDpi::GetDpiForWindow, WindowsAndMessaging::*}};
        let window = app.get_webview_window("main")?;
        let hwnd = window.hwnd().ok()?;
        let mut point = POINT {x:0,y:0};
        let mut physical = POINT {x:0,y:0};
        if unsafe { GetCursorPos(&mut point) } == 0 || unsafe { GetPhysicalCursorPos(&mut physical) } == 0 { return None; }
        let screen = json!({"x":point.x,"y":point.y});
        if unsafe { ScreenToClient(hwnd.0 as _,&mut point) } == 0 { return None; }
        let scale = window.scale_factor().ok()?;
        let x = point.x as f64 / scale;
        let y = point.y as f64 / scale;
        let state = app.state::<HostState>();
        let regions = state.interactive_regions.lock().ok()?;
        let mask = state.avatar_mask.lock().ok()?;
        return Some(json!({"screen":screen,"physical":{"x":physical.x,"y":physical.y},
            "client":{"x":point.x,"y":point.y},"logical":{"x":x,"y":y},"scale":scale,
            "dpi":unsafe { GetDpiForWindow(hwnd.0 as _) },"regions":regions.len(),
            "inside":regions.iter().any(|r|r.contains(x,y)) || mask.as_ref().is_some_and(|m|m.contains(x,y)),
            "passthrough":unsafe { GetWindowLongPtrW(hwnd.0 as _,GWL_EXSTYLE) } & WS_EX_TRANSPARENT as isize != 0}));
    }
    #[cfg(not(windows))]
    { let _ = app; None }
}

#[tauri::command]
fn native_status(app: AppHandle, state: State<HostState>) -> NativeStatusResponse {
    let backend = state.backend.lock().unwrap().clone();
    NativeStatusResponse {
        native: true,
        window_visible: app.get_webview_window("main").is_some_and(|w| {
            w.is_visible().unwrap_or(true) && !w.is_minimized().unwrap_or(false)
        }),
        shortcut: "Alt+Shift+A".into(),
        shortcut_error: state.shortcut_error.lock().unwrap().clone(),
        restore_shortcut_error: state.restore_shortcut_error.lock().unwrap().clone(),
        restore_shortcut_available: state.restore_shortcut_available.load(Ordering::Relaxed),
        remote_voice_shortcut: "Ctrl+Alt+Shift+V".into(),
        remote_voice_shortcut_error: state.remote_voice_shortcut_error.lock().unwrap().clone(),
        always_on_top: app
            .get_webview_window("main")
            .and_then(|w| w.is_always_on_top().ok())
            .unwrap_or(false),
        autostart: false,
        timer: state.timer_task.lock().unwrap().clone(),
        backend_ready: backend.is_some(),
        backend_error: state.backend_error.lock().unwrap().clone(),
        backend_instance: backend.as_ref().map(|b| b.instance_id.clone()),
        data_directory: state.data_dir.lock().unwrap().display().to_string(),
        desktop: resident::status(&app),
        pointer: pointer_status(&app),
    }
}

/// The warning a person reads when Windows refuses a global shortcut; the code goes to the log.
#[cfg(windows)]
fn shortcut_taken(keys: &str, instead: &str) -> String {
    let error = std::io::Error::last_os_error();
    log::warn!("Global shortcut {keys} unavailable: {error}");
    let why = if error.raw_os_error() == Some(1409) { "ya lo usa otro programa" } else { "no está disponible ahora" };
    format!("{keys} {why}. {instead}")
}

/// Startup evidence contains no token, request body, or conversation data.
pub fn write_runtime_snapshot(app: &AppHandle) {
    let state = app.state::<HostState>();
    let revision = state.runtime_revision.fetch_add(1, Ordering::SeqCst) + 1;
    let backend = state.backend.lock().unwrap().clone();
    let data_directory = state.data_dir.lock().unwrap().clone();
    let desktop = resident::status(app);
    let visible = app
        .get_webview_window("main")
        .is_some_and(|w| w.is_visible().unwrap_or(false));
    let window_position = app
        .get_webview_window("main")
        .and_then(|w| w.outer_position().ok())
        .map(|p| json!({"x":p.x,"y":p.y}));
    let timestamp = {
        let secs = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs();
        format!("{secs}Z")
    };
    let snapshot = json!({
        "schemaVersion":1,"timestampUtc":timestamp,"version":env!("CARGO_PKG_VERSION"),
        "pid":std::process::id(),"executable":std::env::current_exe().ok().map(|p|p.display().to_string()),
        "backendReady":backend.is_some(),"backendPort":backend.as_ref().map(|b|b.port),
        "backendInstance":backend.as_ref().map(|b|b.instance_id.as_str()),
        "dataDirectory":data_directory.display().to_string(),"windowVisible":visible,"windowPosition":window_position,
        "desktop":desktop,"mouseHookReady":state.mouse_hook_ready.load(Ordering::Relaxed)
    });
    let result = (|| -> Result<(), Box<dyn std::error::Error>> {
        let dir = data_directory.join("logs");
        fs::create_dir_all(&dir)?;
        let bytes = serde_json::to_vec_pretty(&snapshot)?;
        let mut committed = state.runtime_committed.lock().unwrap();
        if revision <= *committed {
            return Ok(());
        }
        let temp = dir.join(format!("native-runtime-{}.tmp", uuid::Uuid::new_v4()));
        fs::write(&temp, bytes)?;
        if let Err(error) = fs::rename(&temp, dir.join("native-runtime.json")) {
            let _ = fs::remove_file(&temp);
            return Err(error.into());
        }
        *committed = revision;
        Ok(())
    })();
    if let Err(error) = result {
        log::warn!("Cannot save sanitized native startup evidence: {error}");
    }
}

fn validate_route(method: &str, path: &str) -> Result<(), String> {
    if !matches!(method, "GET" | "POST" | "PUT" | "DELETE") {
        return Err("Unsupported backend method".into());
    }
    if !path.starts_with("/axx-api/")
        || path.contains(['\r', '\n', '#', '\\'])
        || path.contains("..")
        || path.len() > 2048
    {
        return Err("Invalid backend path".into());
    }
    Ok(())
}

fn backend_timeout_seconds(path: &str) -> u64 {
    if path == "/axx-api/speech/synthesize" {
        230
    } else if matches!(path, "/axx-api/speech/transcribe" | "/axx-api/speech/models/prepare") {
        95
    } else if path == "/axx-api/status"
        || path == "/axx-api/chat/cancel"
        || path == "/axx-api/actions/cancel"
        || path == "/axx-api/commands/cancel"
        || path == "/axx-api/computer/stop"
        || path == "/axx-api/live/shutdown"
    {
        3
    } else if matches!(path, "/axx-api/actions/execute" | "/axx-api/commands/execute" | "/axx-api/learning/propose") {
        150
    } else if matches!(path, "/axx-api/learning/execute" | "/axx-api/learning/resume") {
        1000
    } else if path == "/axx-api/agents/v1/nexus/activation/models/install" {
        1800
    } else {
        73
    }
}

fn request_backend(
    connection: &BackendConnection,
    method: &str,
    path: &str,
    body: Option<Value>,
) -> Result<Value, String> {
    validate_route(method, path)?;
    let client = reqwest::blocking::Client::builder()
        .no_proxy()
        .connect_timeout(Duration::from_secs(3))
        .timeout(Duration::from_secs(backend_timeout_seconds(path)))
        .build()
        .map_err(|_| "Cannot initialize local transport".to_string())?;
    let mut request = client
        .request(
            reqwest::Method::from_bytes(method.as_bytes()).map_err(|_| "Invalid method")?,
            format!("http://127.0.0.1:{}{}", connection.port, path),
        )
        .bearer_auth(&connection.token);
    if let Some(value) = body {
        let encoded = serde_json::to_vec(&value).map_err(|_| "Invalid request JSON")?;
        if encoded.len() > MAX_MESSAGE {
            return Err("Request exceeds 8 MiB".into());
        }
        request = request
            .header("Content-Type", "application/json")
            .body(encoded);
    }
    let response = request.send().map_err(|e| {
        if e.is_timeout() {
            "Local backend timed out"
        } else {
            "Local backend unavailable"
        }
        .to_string()
    })?;
    let status = response.status().as_u16();
    if response
        .content_length()
        .is_some_and(|n| n > MAX_MESSAGE as u64)
    {
        return Err("Backend response exceeds 8 MiB".into());
    }
    let mut bytes = Vec::new();
    response
        .take(MAX_MESSAGE as u64 + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| "Cannot read backend response")?;
    if bytes.len() > MAX_MESSAGE {
        return Err("Backend response exceeds 8 MiB".into());
    }
    let value: Value = serde_json::from_slice(&bytes)
        .map_err(|_| format!("Backend returned invalid JSON (HTTP {status})"))?;
    if status >= 400 {
        let error = value.get("error");
        let code = error
            .and_then(|v| v.get("code"))
            .and_then(Value::as_str)
            .unwrap_or("BACKEND_ERROR");
        let message = error
            .and_then(|v| v.get("message"))
            .and_then(Value::as_str)
            .or_else(|| error.and_then(Value::as_str))
            .unwrap_or("The local operation was rejected");
        let safe_message: String = message
            .chars()
            .filter(|c| !c.is_control())
            .take(512)
            .collect();
        return Err(format!("{code}: {safe_message} (HTTP {status})"));
    }
    Ok(value)
}

#[tauri::command]
fn live_socket_url(app: AppHandle, ticket: String) -> Result<String, String> {
    if !(20..=160).contains(&ticket.len())
        || !ticket
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        return Err("Invalid LIVE ticket".into());
    }
    let state = app.state::<HostState>();
    let connection = state.backend.lock().unwrap().clone().ok_or_else(|| {
        state
            .backend_error
            .lock()
            .unwrap()
            .clone()
            .unwrap_or_else(|| "Backend is starting".into())
    })?;
    Ok(format!(
        "ws://127.0.0.1:{}/axx-api/live/socket?ticket={}",
        connection.port, ticket
    ))
}

#[tauri::command]
async fn backend_request(
    app: AppHandle,
    method: String,
    path: String,
    mut body: Option<Value>,
) -> Result<Value, String> {
    validate_route(&method, &path)?;
    let state = app.state::<HostState>();
    let connection = state.backend.lock().unwrap().clone().ok_or_else(|| {
        state
            .backend_error
            .lock()
            .unwrap()
            .clone()
            .unwrap_or_else(|| "Backend is starting".into())
    })?;
    let request_id = if method == "POST" && path == "/axx-api/chat" {
        let object = body
            .get_or_insert_with(|| json!({}))
            .as_object_mut()
            .ok_or("Chat body must be an object")?;
        object.insert("stream".into(), json!(false));
        let id = object
            .entry("request_id")
            .or_insert_with(|| json!(uuid::Uuid::new_v4().to_string()))
            .as_str()
            .ok_or("request_id must be a string")?
            .to_string();
        state.active_requests.lock().unwrap().insert(id.clone());
        Some(id)
    } else {
        None
    };
    let operation = method == "POST"
        && matches!(
            path.as_str(),
            "/axx-api/actions/execute" | "/axx-api/recipes/execute" | "/axx-api/speech/transcribe" | "/axx-api/commands/execute"
        );
    if operation {
        state.active_operations.fetch_add(1, Ordering::Relaxed);
    }
    let result = tauri::async_runtime::spawn_blocking(move || {
        request_backend(&connection, &method, &path, body)
    })
    .await
    .map_err(|_| "Local transport worker failed".to_string());
    if let Some(id) = request_id {
        app.state::<HostState>()
            .active_requests
            .lock()
            .unwrap()
            .remove(&id);
    }
    if operation {
        app.state::<HostState>()
            .active_operations
            .fetch_sub(1, Ordering::Relaxed);
    }
    result?
}

fn cancel_active(app: &AppHandle) {
    let state = app.state::<HostState>();
    for cancelled in state.realtime_cancellations.lock().unwrap().values() {
        cancelled.store(true, Ordering::Relaxed);
    }
    let ids: Vec<String> = state
        .active_requests
        .lock()
        .unwrap()
        .iter()
        .cloned()
        .collect();
    let connection = state.backend.lock().unwrap().clone();
    state.follow.store(false, Ordering::Relaxed);
    let _ = app.emit("axx-cancel", ());
    if let Some(connection) = connection {
        // A prepared command may be awaiting approval with no worker in flight.
        let command_connection = connection.clone();
        std::thread::spawn(move || {
            let _ = request_backend(
                &command_connection,
                "POST",
                "/axx-api/commands/cancel",
                Some(json!({})),
            );
        });
        if state.active_operations.load(Ordering::Relaxed) > 0 {
            let connection = connection.clone();
            std::thread::spawn(move || {
                let _ = request_backend(
                    &connection,
                    "POST",
                    "/axx-api/actions/cancel",
                    Some(json!({})),
                );
            });
        }
        for id in ids {
            let connection = connection.clone();
            std::thread::spawn(move || {
                let _ = request_backend(
                    &connection,
                    "POST",
                    "/axx-api/chat/cancel",
                    Some(json!({"request_id":id})),
                );
            });
        }
    }
}

#[tauri::command]
fn window_action(action: String, app: AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or("Axx window unavailable")?;
    match action.as_str() {
        "minimize" => window.minimize(),
        "drag" => {
            app.state::<HostState>()
                .follow
                .store(false, Ordering::Relaxed);
            window.start_dragging()
        }
        "open_panel" => {
            let _ = resident::show_passive(&app);
            window.set_focusable(true).map_err(|e| e.to_string())?;
            window.set_focus()
        }
        "close_panel" => window.set_focusable(false),
        "hide" => window.hide(),
        "show" => return resident::show_passive(&app),
        "recenter" => {
            return resident::go_home(&app);
        }
        "cancel" | "escape" => {
            cancel_active(&app);
            Ok(())
        }
        "quit" => {
            request_application_exit(&app);
            Ok(())
        }
        "close" => window.hide(),
        "always-on-top" => window.set_always_on_top(!window.is_always_on_top().unwrap_or(true)),
        _ => return Err("Unknown window action".into()),
    }
    .map_err(|e| e.to_string())
}

/// Request shutdown without waiting for a final native window-state query.
///
/// Position changes are checkpointed by the debounced `preferences_dirty` worker
/// and by the ordinary close handler, so shutdown does not need another monitor query.
pub(crate) fn request_application_exit(app: &AppHandle) {
    app.state::<HostState>()
        .quitting
        .store(true, Ordering::Release);
    log::info!("Axx shutdown requested by the owner");
    app.exit(0);
}

#[tauri::command]
fn set_topmost(enabled: bool, app: AppHandle) -> Result<(), String> {
    app.get_webview_window("main")
        .ok_or("Axx window unavailable")?
        .set_always_on_top(enabled)
        .map_err(|e| e.to_string())?;
    persist_window(&app);
    Ok(())
}

#[tauri::command]
fn set_shortcut(shortcut: String) -> Result<(), String> {
    if shortcut.eq_ignore_ascii_case("Alt+Shift+A") {
        Ok(())
    } else {
        Err("This version uses the fixed global shortcut Alt+Shift+A".into())
    }
}

pub fn rect_covers_monitor(win: (i32, i32, i32, i32), mon: (i32, i32, i32, i32)) -> bool {
    win.0 <= mon.0 && win.1 <= mon.1 && win.2 >= mon.2 && win.3 >= mon.3
}

#[cfg(windows)]
fn foreground_fullscreen_state(app: &AppHandle) -> (bool, bool) {
    use windows_sys::Win32::{
        Foundation::{HWND, RECT},
        Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromWindow},
        UI::WindowsAndMessaging::{GetClassNameW, GetForegroundWindow, GetWindowRect, IsIconic, IsWindowVisible},
    };
    let Some(window) = app.get_webview_window("main") else {
        return (false, false);
    };
    let Ok(own_hwnd) = window.hwnd() else {
        return (false, false);
    };
    unsafe {
        let fg = GetForegroundWindow();
        if fg.is_null() || fg == own_hwnd.0 as HWND || IsWindowVisible(fg) == 0 || IsIconic(fg) != 0 {
            return (false, false);
        }
        let mut cls = [0u16; 64];
        let len = GetClassNameW(fg, cls.as_mut_ptr(), cls.len() as i32);
        if len > 0 {
            let name = String::from_utf16_lossy(&cls[..len as usize]);
            if matches!(name.as_str(), "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd") {
                return (false, false);
            }
        }
        let mut wr = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        if GetWindowRect(fg, &mut wr) == 0 {
            return (false, false);
        }
        let fg_mon = MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST);
        let own_mon = MonitorFromWindow(own_hwnd.0 as HWND, MONITOR_DEFAULTTONEAREST);
        let mut mi = MONITORINFO {
            cbSize: std::mem::size_of::<MONITORINFO>() as u32,
            rcMonitor: RECT { left: 0, top: 0, right: 0, bottom: 0 },
            rcWork: RECT { left: 0, top: 0, right: 0, bottom: 0 },
            dwFlags: 0,
        };
        if GetMonitorInfoW(fg_mon, &mut mi) == 0 {
            return (false, false);
        }
        let covers = rect_covers_monitor(
            (wr.left, wr.top, wr.right, wr.bottom),
            (mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right, mi.rcMonitor.bottom),
        );
        (covers && fg_mon == own_mon, covers)
    }
}

#[tauri::command]
fn notch_fullscreen_status(app: AppHandle) -> Value {
    #[cfg(windows)]
    {
        let (same, any) = foreground_fullscreen_state(&app);
        json!({ "foregroundFullscreenSameMonitor": same, "foregroundFullscreenAnyMonitor": any })
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        json!({ "foregroundFullscreenSameMonitor": false, "foregroundFullscreenAnyMonitor": false })
    }
}

#[tauri::command]
fn notch_monitors(app: AppHandle) -> Vec<Value> {
    let Some(w) = app.get_webview_window("main") else {
        return Vec::new();
    };
    let primary_name = w.primary_monitor().ok().flatten().and_then(|m| m.name().cloned());
    w.available_monitors()
        .unwrap_or_default()
        .into_iter()
        .map(|m| {
            let a = m.work_area();
            let name = m.name().cloned().unwrap_or_else(|| "monitor".into());
            let scale = m.scale_factor();
            json!({
                "id": name,
                "primary": primary_name.as_deref() == Some(name.as_str()),
                "scaleFactor": scale,
                "workX": a.position.x,
                "workY": a.position.y,
                "workWidth": a.size.width as f64 / scale,
                "workHeight": a.size.height as f64 / scale
            })
        })
        .collect()
}

#[tauri::command]
fn notch_focus(
    acquire: bool,
    restore_focus: Option<bool>,
    allow_click_focus: Option<bool>,
    app: AppHandle,
    state: State<HostState>,
) -> Result<Value, String> {
    let window = app
        .get_webview_window("main")
        .ok_or("Axx window unavailable")?;
    if let Some(allow) = allow_click_focus {
        state.allow_click_focus.store(allow, Ordering::Relaxed);
    }
    let click_focus = state.allow_click_focus.load(Ordering::Relaxed);
    if acquire {
        #[cfg(windows)]
        {
            use windows_sys::Win32::{Foundation::HWND, UI::WindowsAndMessaging::GetForegroundWindow};
            if let Ok(own) = window.hwnd() {
                let fg = unsafe { GetForegroundWindow() };
                if !fg.is_null() && fg != own.0 as HWND {
                    *state.prior_focus_hwnd.lock().unwrap() = fg as isize;
                }
            }
        }
        let _ = resident::show_passive(&app);
        window.set_focusable(true).map_err(|e| e.to_string())?;
        window.set_focus().map_err(|e| e.to_string())?;
        return Ok(json!({ "focused": true, "allowClickFocus": true }));
    }
    window.set_focusable(click_focus).map_err(|e| e.to_string())?;
    let mut restored = false;
    if restore_focus.unwrap_or(false) {
        #[cfg(windows)]
        {
            use windows_sys::Win32::{
                Foundation::HWND,
                UI::WindowsAndMessaging::{GetForegroundWindow, IsWindow, SetForegroundWindow},
            };
            let prior = {
                let mut guard = state.prior_focus_hwnd.lock().unwrap();
                let val = *guard;
                *guard = 0;
                val
            };
            if prior != 0 {
                if let Ok(own) = window.hwnd() {
                    let fg = unsafe { GetForegroundWindow() };
                    // Only restore focus if Axx still owns foreground and the prior HWND is still valid.
                    if fg == own.0 as HWND && unsafe { IsWindow(prior as HWND) } != 0 {
                        restored = unsafe { SetForegroundWindow(prior as HWND) } != 0;
                    }
                }
            }
        }
    }
    Ok(json!({ "focused": false, "restored": restored, "allowClickFocus": click_focus }))
}

#[tauri::command]
fn set_timer(task: Value, app: AppHandle, state: State<HostState>) -> Result<(), String> {
    if serde_json::to_vec(&task)
        .map_err(|_| "Invalid timer")?
        .len()
        > 16384
    {
        return Err("Timer data too large".into());
    }
    let is_running = task.get("status").and_then(Value::as_str) == Some("running");
    let task_id = task.get("id").and_then(Value::as_str).map(str::to_string);
    let ends_at = task.get("endsAt").and_then(Value::as_f64).map(|v| v as u64);
    *state.timer_task.lock().unwrap() = Some(task);
    if is_running {
        if let (Some(id), Some(target_ms)) = (task_id, ends_at) {
            let app_handle = app.clone();
            std::thread::spawn(move || {
                loop {
                    let st = app_handle.state::<HostState>();
                    if st.stopping.load(Ordering::Relaxed) {
                        return;
                    }
                    let still_active = {
                        let guard = st.timer_task.lock().unwrap();
                        guard.as_ref().is_some_and(|t| {
                            t.get("id").and_then(Value::as_str) == Some(id.as_str())
                                && t.get("status").and_then(Value::as_str) == Some("running")
                                && t.get("endsAt").and_then(Value::as_f64).map(|v| v as u64) == Some(target_ms)
                        })
                    };
                    if !still_active {
                        return;
                    }
                    let now_ms = SystemTime::now()
                        .duration_since(UNIX_EPOCH)
                        .unwrap_or_default()
                        .as_millis() as u64;
                    if now_ms >= target_ms {
                        let _ = app_handle.emit("axx-timer-due", json!({ "id": id, "endsAt": target_ms }));
                        return;
                    }
                    let wait_ms = (target_ms - now_ms).min(250);
                    std::thread::sleep(Duration::from_millis(wait_ms));
                }
            });
        }
    }
    Ok(())
}

fn accept_hit_map_revision_against_geometry(
    hit_revision: &Mutex<(u64, u64)>,
    geometry_epoch: u64,
    map: &Value,
) -> (bool, u64, u64) {
    let epoch = map.get("epoch").and_then(Value::as_u64);
    let revision = map.get("revision").and_then(Value::as_u64);
    if let (Some(ep), Some(rev)) = (epoch, revision) {
        if ep < geometry_epoch {
            let guard = hit_revision.lock().unwrap();
            return (false, guard.0, guard.1);
        }
        let mut guard = hit_revision.lock().unwrap();
        if !resident::accept_revision(*guard, ep, rev) {
            return (false, guard.0, guard.1);
        }
        *guard = (ep, rev);
        return (true, ep, rev);
    }
    let guard = hit_revision.lock().unwrap();
    (true, guard.0, guard.1)
}

#[tauri::command]
fn hit_map(map: Value, state: State<HostState>) -> Result<Value, String> {
    let geometry_epoch = state.resident.lock().unwrap().dock_epoch;
    let (accepted, ep, rev) =
        accept_hit_map_revision_against_geometry(&state.hit_revision, geometry_epoch, &map);
    if !accepted {
        return Ok(json!({ "accepted": false, "epoch": ep, "revision": rev }));
    }
    let parse = |r: &Value| -> Option<Rect> {
        let rect = Rect {
            x: r.get("x")?.as_f64()?,
            y: r.get("y")?.as_f64()?,
            width: r.get("width")?.as_f64()?,
            height: r.get("height")?.as_f64()?,
        };
        rect.valid().then_some(rect)
    };
    let mut regions: Vec<Rect> = map
        .get("regions")
        .and_then(Value::as_array)
        .map(|r| r.iter().take(256).filter_map(parse).collect())
        .unwrap_or_default();
    let mask = if let (Some(bounds), Some(cols), Some(rows), Some(bits)) = (
        parse(&map),
        map.get("cols").and_then(Value::as_u64),
        map.get("rows").and_then(Value::as_u64),
        map.get("bits").and_then(Value::as_array),
    ) {
        if (1..=128).contains(&cols)
            && (1..=128).contains(&rows)
            && bits.len() == (cols * rows) as usize
            && bits.iter().all(|b| matches!(b.as_u64(), Some(0 | 1)))
        {
            Some(PixelMask {
                bounds,
                cols: cols as usize,
                rows: rows as usize,
                bits: bits.iter().map(|b| b.as_u64() == Some(1)).collect(),
            })
        } else {
            return Err("Invalid avatar alpha mask".into());
        }
    } else {
        if let Some(rect) = parse(&map) {
            regions.push(rect);
        }
        None
    };
    *state.avatar_mask.lock().unwrap() = mask;
    *state.interactive_regions.lock().unwrap() = regions;
    if let Some(dpr) = map.get("dpr").and_then(Value::as_f64) {
        if valid_dpr(dpr) {
            state.hit_dpr.store(dpr.to_bits(), Ordering::Relaxed);
        }
    }
    Ok(json!({ "accepted": true, "epoch": ep, "revision": rev }))
}

fn valid_dpr(dpr: f64) -> bool {
    dpr.is_finite() && (0.5..=8.0).contains(&dpr)
}

/// Physical-to-CSS scale: the webview's own devicePixelRatio wins over the OS monitor scale.
fn effective_scale(reported_bits: u64, fallback: f64) -> f64 {
    let reported = f64::from_bits(reported_bits);
    if valid_dpr(reported) { reported } else { fallback }
}

fn application_data_path(base: PathBuf, identifier: &str) -> PathBuf {
    if identifier != "com.axx.desktop" {
        base.join(identifier).join("Axx")
    } else if base.ends_with("com.axx.desktop") {
        base
    } else {
        base.join("Axx")
    }
}

fn data_directory(app: &AppHandle) -> Result<PathBuf, String> {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .or_else(|| app.path().app_local_data_dir().ok())
        .ok_or("No local application data directory")?;
    let path = application_data_path(base, &app.config().identifier);
    fs::create_dir_all(&path).map_err(|e| format!("Cannot create Axx data directory: {e}"))?;
    Ok(path)
}

fn find_backend(app: &AppHandle) -> Option<PathBuf> {
    // An explicit development candidate can exercise the current Python sources
    // without accidentally selecting a backend binary from an older build.
    #[cfg(debug_assertions)]
    if std::env::var("AXX_DEV_SOURCE_BACKEND").as_deref() == Ok("1") {
        return None;
    }
    let mut paths = Vec::new();
    if let Ok(resource) = app.path().resource_dir() {
        paths.push(resource.join("resources/axx-backend.exe"));
        paths.push(resource.join("axx-backend.exe"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(base) = exe.parent() {
            paths.push(base.join("resources/axx-backend.exe"));
            paths.push(base.join("axx-backend.exe"));
        }
    }
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        let installed = PathBuf::from(local).join("Programs/Axx");
        paths.push(installed.join("resources/axx-backend.exe"));
        paths.push(installed.join("axx-backend.exe"));
    }
    #[cfg(debug_assertions)]
    {
        paths.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources/axx-backend.exe"));
    }
    paths.into_iter().find(|p| p.is_file())
}

fn spawn_backend(app: &AppHandle) -> Result<(), String> {
    let state = app.state::<HostState>();
    if state.stopping.load(Ordering::Relaxed) {
        return Err("Axx is shutting down".into());
    }
    let data = state.data_dir.lock().unwrap().clone();
    let ready = data.join(format!("backend-ready-{}.json", std::process::id()));
    let _ = fs::remove_file(&ready);
    let token = format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    );
    let launch_instance = uuid::Uuid::new_v4().to_string();
    let mut command = if let Some(path) = find_backend(app) {
        Command::new(path)
    } else {
        #[cfg(debug_assertions)]
        {
            let mut c = Command::new("python");
            c.arg(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../backend/server.py"));
            c
        }
        #[cfg(not(debug_assertions))]
        {
            return Err(
                "Packaged backend executable is missing. Repair the Axx installation.".into(),
            );
        }
    };
    command
        .args(["--host", "127.0.0.1", "--port", "0", "--data-dir"])
        .arg(&data)
        .arg("--ready-file")
        .arg(&ready)
        .env("AXX_HOST_TOKEN", &token)
        .env("AXX_HOST_INSTANCE", &launch_instance)
        .current_dir(&data)
        .stdin(Stdio::null())
        .stdout(Stdio::null());
    let logs = data.join("logs");
    fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
    let stderr_path = logs.join("backend-stderr.log");
    if let Ok(meta) = fs::metadata(&stderr_path) {
        if meta.len() > 2 * 1024 * 1024 {
            let prev_path = logs.join("backend-stderr.prev.log");
            let _ = fs::remove_file(&prev_path);
            let _ = fs::rename(&stderr_path, &prev_path);
        }
    }
    let stderr = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(&stderr_path)
        .map_err(|e| e.to_string())?;
    command.stderr(stderr);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // Suspend until assigned to the job so even bootloader descendants are contained.
        command.creation_flags(0x08000000 | 0x00000004);
    }
    let mut child = command
        .spawn()
        .map_err(|e| format!("Cannot start Axx backend: {e}"))?;
    #[cfg(windows)]
    {
        match bind_child_to_job(&child) {
            Ok(job) => *state.job.lock().unwrap() = Some(job),
            Err(error) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(error);
            }
        }
        if let Err(error) = resume_owned_child(child.id()) {
            state.job.lock().unwrap().take();
            let _ = child.kill();
            let _ = child.wait();
            return Err(error);
        }
    }
    *state.backend_child.lock().unwrap() = Some(child);
    let deadline = Instant::now() + Duration::from_secs(90);
    let result = loop {
        if state.stopping.load(Ordering::Relaxed) {
            break Err("Axx is shutting down".into());
        }
        if Instant::now() >= deadline {
            break Err("Axx backend startup timed out after 90 seconds".into());
        }
        if state
            .backend_child
            .lock()
            .unwrap()
            .as_mut()
            .and_then(|c| c.try_wait().ok().flatten())
            .is_some()
        {
            break Err("Axx backend exited during startup; see backend-stderr.log".into());
        }
        if let Ok(bytes) = fs::read(&ready) {
            if let Ok(value) = serde_json::from_slice::<Value>(&bytes) {
                if value.get("instance_id").and_then(Value::as_str)
                    == Some(launch_instance.as_str())
                {
                    if let (Some(port), Some(instance)) = (
                        value
                            .get("port")
                            .and_then(Value::as_u64)
                            .filter(|p| *p > 0 && *p <= 65535),
                        value.get("instance_id").and_then(Value::as_str),
                    ) {
                        let connection = BackendConnection {
                            port: port as u16,
                            token: token.clone(),
                            instance_id: instance.into(),
                        };
                        if let Ok(status) =
                            request_backend(&connection, "GET", "/axx-api/status", None)
                        {
                            if status.get("instance_id").and_then(Value::as_str)
                                == Some(launch_instance.as_str())
                            {
                                *state.backend.lock().unwrap() = Some(connection);
                                if let Ok(session_path) = std::env::var("AXX_OWNER_SESSION_FILE") {
                                    if !session_path.trim().is_empty() {
                                        let backend_pid = state
                                            .backend_child
                                            .lock()
                                            .unwrap()
                                            .as_ref()
                                            .map(|c| c.id());
                                        let session_doc = json!({
                                            "port": port as u16,
                                            "token": token,
                                            "instance_id": instance,
                                            "pid": std::process::id(),
                                            "backend_pid": backend_pid,
                                            "version": env!("CARGO_PKG_VERSION"),
                                            "executable": std::env::current_exe().ok().map(|p| p.display().to_string()),
                                            "data_dir": data.display().to_string(),
                                        });
                                        if let Ok(bytes) = serde_json::to_vec_pretty(&session_doc) {
                                            let tmp = format!("{session_path}.tmp");
                                            if fs::write(&tmp, &bytes).is_ok() {
                                                let _ = fs::rename(&tmp, &session_path);
                                            }
                                        }
                                    }
                                }
                                break Ok(());
                            }
                        }
                    }
                }
            }
        }
        std::thread::sleep(Duration::from_millis(100));
    };
    let _ = fs::remove_file(&ready);
    if result.is_err() {
        terminate_backend(&state);
    }
    result
}

#[cfg(windows)]
fn bind_child_to_job(child: &Child) -> Result<WinHandle, String> {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::System::JobObjects::*;
    unsafe {
        let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if handle.is_null() {
            return Err(format!(
                "Cannot create backend process job: {}",
                std::io::Error::last_os_error()
            ));
        }
        let job = WinHandle(handle as isize);
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        // User-requested application launches may explicitly opt out; sidecar/workers never do.
        info.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK;
        if SetInformationJobObject(
            handle,
            JobObjectExtendedLimitInformation,
            &info as *const _ as _,
            std::mem::size_of_val(&info) as u32,
        ) == 0
            || AssignProcessToJobObject(handle, child.as_raw_handle() as _) == 0
        {
            return Err(format!(
                "Cannot contain backend process tree: {}",
                std::io::Error::last_os_error()
            ));
        }
        Ok(job)
    }
}

#[cfg(windows)]
fn resume_owned_child(pid: u32) -> Result<(), String> {
    use windows_sys::Win32::{
        Foundation::INVALID_HANDLE_VALUE,
        System::{Diagnostics::ToolHelp::*, Threading::*},
    };
    unsafe {
        let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
        if snapshot == INVALID_HANDLE_VALUE {
            return Err("Cannot inspect suspended backend thread".into());
        }
        let _snapshot_guard = WinHandle(snapshot as isize);
        let mut entry: THREADENTRY32 = std::mem::zeroed();
        entry.dwSize = std::mem::size_of::<THREADENTRY32>() as u32;
        let mut found = false;
        let mut present = Thread32First(snapshot, &mut entry);
        while present != 0 {
            if entry.th32OwnerProcessID == pid {
                let thread = OpenThread(THREAD_SUSPEND_RESUME, 0, entry.th32ThreadID);
                if thread.is_null() {
                    return Err("Cannot access owned backend thread".into());
                }
                let _thread_guard = WinHandle(thread as isize);
                if ResumeThread(thread) == u32::MAX {
                    return Err("Cannot resume owned backend thread".into());
                }
                found = true;
            }
            present = Thread32Next(snapshot, &mut entry);
        }
        if found {
            Ok(())
        } else {
            Err("Suspended backend thread is missing".into())
        }
    }
}

fn backend_child_running(state: &HostState) -> bool {
    state.backend_child.lock().unwrap().as_mut()
        .is_some_and(|child| matches!(child.try_wait(), Ok(None)))
}

fn supervise_backend(app: &AppHandle) {
    let state = app.state::<HostState>();
    let mut recovery_attempted = false;
    while !state.stopping.load(Ordering::Relaxed) {
        match spawn_backend(app) {
            Ok(()) => {
                *state.backend_error.lock().unwrap() = None;
                let _ = app.emit("axx-backend-ready", ());
                write_runtime_snapshot(app);
                let ready_at = Instant::now();
                while !state.stopping.load(Ordering::Relaxed) && backend_child_running(&state) {
                    std::thread::sleep(Duration::from_millis(400));
                }
                if state.stopping.load(Ordering::Relaxed) { break; }
                terminate_backend(&state);
                if ready_at.elapsed() >= Duration::from_secs(30) {
                    recovery_attempted = false;
                }
                let error = "El backend se detuvo. Revisa las operaciones pendientes antes de repetirlas.";
                *state.backend_error.lock().unwrap() = Some(error.into());
                let _ = app.emit("axx-backend-lost", json!({ "message": error }));
                write_runtime_snapshot(app);
                if recovery_attempted { break; }
                recovery_attempted = true;
            }
            Err(error) => {
                if !state.stopping.load(Ordering::Relaxed) {
                    log::error!("{error}");
                    *state.backend_error.lock().unwrap() = Some(error.clone());
                    let _ = app.emit("axx-backend-lost", json!({ "message": error }));
                    write_runtime_snapshot(app);
                }
                break;
            }
        }
    }
}

fn terminate_backend(state: &HostState) {
    let connection = state.backend.lock().unwrap().take();
    if let Some(connection) = connection {
        // Killing the backend mid-call leaves the Gemini spending hold open and Gemini blocked next time.
        let _ = request_backend(&connection, "POST", "/axx-api/live/shutdown", Some(json!({})));
    }
    if let Ok(session_path) = std::env::var("AXX_OWNER_SESSION_FILE") {
        if !session_path.trim().is_empty() {
            let _ = fs::remove_file(session_path);
        }
    }
    #[cfg(windows)]
    {
        state.job.lock().unwrap().take();
    }
    if let Some(mut child) = state.backend_child.lock().unwrap().take() {
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn persist_window(app: &AppHandle) {
    resident::persist(app);
}
fn restore_window(app: &AppHandle) {
    resident::restore(app);
}

#[cfg(windows)]
fn start_cursor_hit_test_loop(app: AppHandle) {
    std::thread::spawn(move || {
        use windows_sys::Win32::{
            Foundation::POINT, Graphics::Gdi::ScreenToClient,
            UI::{HiDpi::GetDpiForWindow, WindowsAndMessaging::{GetCursorPos, IsIconic, IsWindowVisible}},
        };
        let mut last_display_check = Instant::now();
        let mut last_fullscreen_check = Instant::now();
        let mut last_fullscreen_same = false;
        let mut last_x = i32::MIN;
        let mut last_y = i32::MIN;
        let mut last_visible = None;
        // The resident window is owned until shutdown. Keep its handle in this
        // worker instead of dispatching visible/monitor/handle queries to the
        // WebView thread on every pointer sample.
        let Some(window) = app.get_webview_window("main") else { return };
        let Ok(hwnd) = window.hwnd() else { return };
        loop {
            let delay = if last_visible == Some(false) { 100 } else { 10 };
            std::thread::sleep(Duration::from_millis(delay));
            let state = app.state::<HostState>();
            if state.stopping.load(Ordering::Relaxed) {
                break;
            }
            if last_display_check.elapsed() > Duration::from_secs(2) {
                resident::recover_display(&app);
                last_display_check = Instant::now();
            }
            if last_fullscreen_check.elapsed() > Duration::from_millis(450) {
                let (same, any) = foreground_fullscreen_state(&app);
                if same != last_fullscreen_same {
                    last_fullscreen_same = same;
                    if let Some(w) = app.get_webview_window("main") {
                        let _ = w.emit(
                            "axx-fullscreen-policy",
                            json!({"foregroundFullscreenSameMonitor": same, "foregroundFullscreenAnyMonitor": any}),
                        );
                    }
                }
                last_fullscreen_check = Instant::now();
            }
            let visible = unsafe { IsWindowVisible(hwnd.0 as _) != 0 && IsIconic(hwnd.0 as _) == 0 };
            if last_visible != Some(visible) && window.emit("axx-window-visibility", visible).is_ok() {
                last_visible = Some(visible);
            }
            if !visible {
                continue;
            }
            let mut point = POINT { x: 0, y: 0 };
            if unsafe { GetCursorPos(&mut point) } == 0 {
                continue;
            }
            let screen_x = point.x;
            let screen_y = point.y;
            if unsafe { ScreenToClient(hwnd.0 as _, &mut point) } == 0 {
                continue;
            }
            let reported = f64::from_bits(state.hit_dpr.load(Ordering::Relaxed));
            let scale = if valid_dpr(reported) {
                reported
            } else {
                let dpi = unsafe { GetDpiForWindow(hwnd.0 as _) };
                if dpi > 0 { dpi as f64 / 96.0 } else { window.scale_factor().unwrap_or(1.0) }
            };
            let x = point.x as f64 / scale;
            let y = point.y as f64 / scale;
            if point.x != last_x || point.y != last_y {
                let _ = window.emit(
                    "axx-cursor",
                    json!({"x":x,"y":y,"screenX":screen_x,"screenY":screen_y,"scaleFactor":scale}),
                );
                last_x = point.x;
                last_y = point.y;
            }
            let regions = state.interactive_regions.lock().unwrap();
            let mask = state.avatar_mask.lock().unwrap();
            let regions_empty = regions.is_empty();
            let mask_present = mask.is_some();
            let inside = regions.iter().any(|r| r.contains(x, y))
                || mask.as_ref().is_some_and(|m| m.contains(x, y));
            drop(mask);
            drop(regions);

            use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
            let lbutton_down = unsafe { GetAsyncKeyState(VK_LBUTTON as i32) } < 0;
            let mut current = state.is_ignoring_cursor.lock().unwrap();
            let ignore = ignore_pointer(inside, !regions_empty || mask_present, lbutton_down, *current);

            if *current != ignore && window.set_ignore_cursor_events(ignore).is_ok() {
                *current = ignore;
            }
            resident::follow_cursor(&app, screen_x as f64, screen_y as f64);
        }
    });
}

#[cfg(windows)]
static KEYBOARD_APP: std::sync::OnceLock<AppHandle> = std::sync::OnceLock::new();

fn ignore_pointer(inside: bool, mapped: bool, dragging: bool, was_ignored: bool) -> bool {
    mapped && !inside && !(dragging && !was_ignored)
}

#[cfg(windows)]
unsafe extern "system" fn mouse_hook(code: i32, wparam: usize, lparam: isize) -> isize {
    use windows_sys::Win32::{Foundation::POINT, Graphics::Gdi::ScreenToClient, UI::{HiDpi::GetDpiForWindow, WindowsAndMessaging::*}};
    if code >= 0 && matches!(wparam as u32, WM_LBUTTONDOWN | WM_LBUTTONUP) {
        if let Some(app) = KEYBOARD_APP.get() {
            if let Some(window) = app.get_webview_window("main") {
                if let Ok(hwnd) = window.hwnd() {
                    if unsafe { IsWindowVisible(hwnd.0 as _) } != 0 {
                        let event = unsafe { &*(lparam as *const MSLLHOOKSTRUCT) };
                        let mut point = POINT { x:event.pt.x, y:event.pt.y };
                        let dpi = unsafe { GetDpiForWindow(hwnd.0 as _) };
                        if dpi > 0 && unsafe { ScreenToClient(hwnd.0 as _, &mut point) } != 0 {
                            let state = app.state::<HostState>();
                            // Never wait on another worker in a low-level input callback.
                            if let (Ok(regions), Ok(mask), Ok(mut ignored)) = (state.interactive_regions.try_lock(), state.avatar_mask.try_lock(), state.is_ignoring_cursor.try_lock()) {
                                let scale = effective_scale(state.hit_dpr.load(Ordering::Relaxed), dpi as f64 / 96.0);
                                let x = point.x as f64 / scale;
                                let y = point.y as f64 / scale;
                                let inside = regions.iter().any(|r| r.contains(x,y)) || mask.as_ref().is_some_and(|m| m.contains(x,y));
                                if wparam as u32 == WM_LBUTTONDOWN && inside && state.allow_click_focus.load(Ordering::Relaxed) {
                                    let fg = unsafe { GetForegroundWindow() };
                                    if !fg.is_null() && fg != hwnd.0 as _ {
                                        if let Ok(mut prior) = state.prior_focus_hwnd.try_lock() {
                                            *prior = fg as isize;
                                        }
                                    }
                                }
                                let ignore = ignore_pointer(inside, !regions.is_empty() || mask.is_some(), wparam as u32 == WM_LBUTTONUP, *ignored);
                                let style = unsafe { GetWindowLongPtrW(hwnd.0 as _, GWL_EXSTYLE) };
                                if *ignored != ignore || (style & WS_EX_TRANSPARENT as isize != 0) != ignore {
                                    if window.set_ignore_cursor_events(ignore).is_ok() {
                                        // Tao queues its style change. Apply the same input bit before Windows routes this click.
                                        let next = if ignore { style | (WS_EX_TRANSPARENT | WS_EX_LAYERED) as isize } else { style & !(WS_EX_TRANSPARENT as isize) };
                                        unsafe { SetWindowLongPtrW(hwnd.0 as _, GWL_EXSTYLE, next); }
                                        *ignored = unsafe { GetWindowLongPtrW(hwnd.0 as _, GWL_EXSTYLE) } & WS_EX_TRANSPARENT as isize != 0;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    // Observe routing only: never swallow, replay or redirect the user's click.
    unsafe { CallNextHookEx(std::ptr::null_mut(), code, wparam, lparam) }
}
#[cfg(windows)]
unsafe extern "system" fn keyboard_hook(code: i32, wparam: usize, lparam: isize) -> isize {
    use windows_sys::Win32::UI::WindowsAndMessaging::*;
    if code >= 0 && matches!(wparam as u32, WM_KEYUP | WM_SYSKEYUP) {
        let event = unsafe { &*(lparam as *const KBDLLHOOKSTRUCT) };
        if let Some(app) = KEYBOARD_APP.get() { dictation_shortcut::released(app, event.vkCode); }
    }
    if code >= 0 && matches!(wparam as u32, WM_KEYDOWN | WM_SYSKEYDOWN) {
        let event = unsafe { &*(lparam as *const KBDLLHOOKSTRUCT) };
        if event.vkCode == 0x1b {
            dictation::cancel();
            if let Some(app) = KEYBOARD_APP.get() {
                let _ = app.emit("axx-dictation-cancel", ());
                if magic_pen::ACTIVE.load(Ordering::Acquire) {
                    let _ = app.emit("axx-pen-escape", ());
                    return unsafe { CallNextHookEx(std::ptr::null_mut(), code, wparam, lparam) };
                }
                let state = app.state::<HostState>();
                if state.frontend_active.load(Ordering::Relaxed)
                    || state.follow.load(Ordering::Relaxed)
                    || state.active_operations.load(Ordering::Relaxed) > 0
                    || !state.active_requests.lock().unwrap().is_empty()
                {
                    cancel_active(app);
                }
            }
        }
    }
    unsafe { CallNextHookEx(std::ptr::null_mut(), code, wparam, lparam) }
}
#[cfg(windows)]
fn start_global_hotkey_thread(app: AppHandle) {
    std::thread::spawn(move || {
        use windows_sys::Win32::UI::{Input::KeyboardAndMouse::*, WindowsAndMessaging::*};
        let _ = KEYBOARD_APP.set(app.clone());
        unsafe {
            let hook =
                SetWindowsHookExW(WH_KEYBOARD_LL, Some(keyboard_hook), std::ptr::null_mut(), 0);
            let mouse = SetWindowsHookExW(WH_MOUSE_LL, Some(mouse_hook), std::ptr::null_mut(), 0);
            app.state::<HostState>().mouse_hook_ready.store(!mouse.is_null(), Ordering::Relaxed);
            if mouse.is_null() { log::warn!("Synchronous pointer routing unavailable: {}", std::io::Error::last_os_error()); }
            write_runtime_snapshot(&app);
            if RegisterHotKey(
                std::ptr::null_mut(),
                1001,
                MOD_ALT | MOD_SHIFT | MOD_NOREPEAT,
                0x41,
            ) == 0
            {
                *app.state::<HostState>().shortcut_error.lock().unwrap() = Some(shortcut_taken("Alt+Mayús+A", "Llama a AXX desde su icono junto al reloj."));
            }
            if hook.is_null() {
                log::warn!(
                    "Global Esc hook unavailable: {}",
                    std::io::Error::last_os_error()
                );
            }
            if RegisterHotKey(std::ptr::null_mut(), 1003, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x20) == 0 {
                *app.state::<HostState>().restore_shortcut_error.lock().unwrap() = Some(shortcut_taken("Ctrl+Alt+Espacio", "Usa Alt+Mayús+A o el icono de AXX junto al reloj."));
            } else {
                app.state::<HostState>().restore_shortcut_available.store(true, Ordering::Relaxed);
            }
            if RegisterHotKey(std::ptr::null_mut(), 1002, MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 0x56) == 0 {
                *app.state::<HostState>().remote_voice_shortcut_error.lock().unwrap() = Some(format!("Ctrl+Alt+Shift+V unavailable: {}", std::io::Error::last_os_error()));
            }
            if RegisterHotKey(std::ptr::null_mut(), 1006, MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 0x4E) == 0 {
                log::warn!(
                    "Global Notch hotkey Alt+Shift+N unavailable: {}",
                    std::io::Error::last_os_error()
                );
            }
            let mut last = Instant::now() - Duration::from_secs(10);
            dictation_shortcut::initialize();
            let mut msg: MSG = std::mem::zeroed();
            while GetMessageW(&mut msg, std::ptr::null_mut(), 0, 0) > 0 {
                dictation_shortcut::message(&app, &msg);
                if msg.message == WM_HOTKEY && msg.wParam == 1003 {
                    let _ = resident::summon(&app, false);
                }
                if msg.message == WM_HOTKEY && msg.wParam == 1006 {
                    log::info!("Notch toggle hotkey Alt+Shift+N triggered");
                    let _ = resident::show_passive(&app);
                    let _ = app.emit("axx-notch-toggle", json!({ "source": "global-hotkey" }));
                }
                if msg.message == WM_HOTKEY && msg.wParam == 1002 {
                    let _ = app.emit("axx-remote-voice-toggle", ());
                }
                if msg.message == WM_HOTKEY && msg.wParam == 1001 {
                    let now = Instant::now();
                    let double = now.duration_since(last) < Duration::from_millis(450);
                    last = now;
                    if double {
                        let _ = resident::go_home(&app);
                    } else {
                        let _ = resident::summon(&app, true);
                    }
                }
            }
            UnregisterHotKey(std::ptr::null_mut(), 1001);
            UnregisterHotKey(std::ptr::null_mut(), 1002);
            UnregisterHotKey(std::ptr::null_mut(), 1003);
            UnregisterHotKey(std::ptr::null_mut(), 1006);
            if !hook.is_null() {
                UnhookWindowsHookEx(hook);
            }
            if !mouse.is_null() { UnhookWindowsHookEx(mouse); }
        }
    });
}

fn instance_object_name(kind: &str, identifier: &str) -> String {
    format!(r"Local\{kind}-{identifier}")
}

#[cfg(windows)]
fn acquire_instance(identifier: &str) -> Result<Option<WinHandle>, String> {
    use windows_sys::Win32::{
        Foundation::{ERROR_ALREADY_EXISTS, GetLastError},
        System::Threading::{CreateMutexW, EVENT_MODIFY_STATE, OpenEventW, SetEvent},
    };
    let name: Vec<u16> = instance_object_name("AxxDesktop", identifier)
        .encode_utf16()
        .chain(Some(0))
        .collect();
    unsafe {
        let handle = CreateMutexW(std::ptr::null(), 0, name.as_ptr());
        if handle.is_null() {
            return Err("Cannot create Axx instance mutex".into());
        }
        let exists = GetLastError() == ERROR_ALREADY_EXISTS;
        let guard = WinHandle(handle as isize);
        if exists {
            let name: Vec<u16> = instance_object_name("AxxResidentSummon", identifier)
                .encode_utf16()
                .chain(Some(0))
                .collect();
            for _ in 0..10 {
                let event = OpenEventW(EVENT_MODIFY_STATE, 0, name.as_ptr());
                if !event.is_null() {
                    SetEvent(event);
                    drop(WinHandle(event as isize));
                    break;
                }
                std::thread::sleep(Duration::from_millis(30));
            }
            Ok(None)
        } else {
            Ok(Some(guard))
        }
    }
}
#[cfg(windows)]
fn start_instance_listener(app: AppHandle) -> Result<(), String> {
    use windows_sys::Win32::System::Threading::{CreateEventW, WaitForSingleObject};
    let name: Vec<u16> = instance_object_name("AxxResidentSummon", &app.config().identifier)
        .encode_utf16()
        .chain(Some(0))
        .collect();
    let event = unsafe { CreateEventW(std::ptr::null(), 0, 0, name.as_ptr()) };
    if event.is_null() {
        return Err("Cannot create resident activation event".into());
    }
    let event = event as isize;
    *app.state::<HostState>().summon_event.lock().unwrap() = Some(WinHandle(event));
    std::thread::spawn(move || {
        loop {
            if app.state::<HostState>().stopping.load(Ordering::Relaxed) {
                break;
            }
            if unsafe { WaitForSingleObject(event as _, 300) } == 0 {
                let _ = resident::summon(&app, false);
            }
        }
    });
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let context = tauri::generate_context!();
    let state = HostState::default();
    #[cfg(windows)]
    {
        match acquire_instance(&context.config().identifier) {
            Ok(Some(handle)) => *state.instance.lock().unwrap() = Some(handle),
            Ok(None) => return,
            Err(error) => {
                eprintln!("{error}");
                return;
            }
        }
    }
    let app = tauri::Builder::default()
        .manage(state)
        .plugin(
            tauri_plugin_log::Builder::default()
                // A resident GUI outlives its launcher. Inherited stdout/stderr
                // pipes may already be closed; fern's fallback would panic if
                // both are unavailable. Keep diagnostics in the native log.
                .targets([tauri_plugin_log::Target::new(
                    tauri_plugin_log::TargetKind::LogDir { file_name: None },
                )])
                .level(log::LevelFilter::Info)
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            dictation::dictation_control,
            dictation_shortcut::dictation_shortcut,
            native_status,
            file_picker::pick_files,
            system_media::system_media_status,
            system_media::system_media_control,
            capture::capture_select,
            capture::capture_selection_finish,
            capture::capture_cancel_selection,
            capture::capture_halo,
            magic_pen::magic_pen_capture,
            magic_pen::magic_pen_session,
            magic_pen::magic_pen_live_guide,
            backend_request,
            live_socket_url,
            realtime_chat::ollama_realtime_chat,
            realtime_chat::ollama_realtime_cancel,
            realtime_chat::ollama_realtime_warmup,
            window_action,
            set_timer,
            hit_map,
            set_topmost,
            set_shortcut,
            notch_focus,
            notch_fullscreen_status,
            notch_monitors,
            resident::notch_pointer_monitor,
            resident::desktop_layout,
            resident::desktop_move_body,
            resident::desktop_activity,
            ambient::ambient_perimeter_sync,
            ambient::ambient_perimeter_hide,
            #[cfg(windows)]
            atmosphere::nimbus_get,
            #[cfg(windows)]
            atmosphere::nimbus_configure,
            #[cfg(windows)]
            atmosphere::nimbus_play,
            #[cfg(windows)]
            atmosphere::nimbus_stop,
            #[cfg(windows)]
            atmosphere::nimbus_refresh,
            #[cfg(windows)]
            atmosphere::nimbus_places,
            #[cfg(windows)]
            atmosphere::nimbus_clear_history
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            #[cfg(windows)]
            dictation_audio::init(handle.clone());
            let state = app.state::<HostState>();
            *state.data_dir.lock().unwrap() =
                data_directory(&handle).map_err(std::io::Error::other)?;
            #[cfg(windows)]
            atmosphere::start(&handle, &state.data_dir.lock().unwrap().clone());
            restore_window(&handle);
            resident::install_tray(&handle)?;
            let backend_handle = handle.clone();
            std::thread::spawn(move || supervise_backend(&backend_handle));
            #[cfg(windows)]
            {
                start_instance_listener(handle.clone()).map_err(std::io::Error::other)?;
                start_cursor_hit_test_loop(handle.clone());
                start_global_hotkey_thread(handle.clone());
                native_drop::install(handle.clone());
            }
            std::thread::spawn(move || {
                loop {
                    std::thread::sleep(Duration::from_millis(400));
                    let state = handle.state::<HostState>();
                    if state.stopping.load(Ordering::Relaxed) {
                        break;
                    }
                    if state.preferences_dirty.swap(false, Ordering::Relaxed) {
                        persist_window(&handle);
                    }
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "capture-selector" && matches!(event, tauri::WindowEvent::CloseRequested { .. }) {
                capture::selector_closed();
            }
            // Auxiliary selection/halo windows must never move the resident or stop its backend.
            if window.label() != "main" { return; }
            let state = window.state::<HostState>();
            match event {
                tauri::WindowEvent::Moved(position) => {
                    resident::record_move(window.app_handle(), position);
                    state.preferences_dirty.store(true, Ordering::Relaxed);
                    if magic_pen::ACTIVE.load(Ordering::Acquire) {
                        let _ = window.emit("axx-pen-geometry", json!({"reason":"move"}));
                    }
                }
                tauri::WindowEvent::Resized(_) => {
                    state.preferences_dirty.store(true, Ordering::Relaxed);
                    if magic_pen::ACTIVE.load(Ordering::Acquire) {
                        let _ = window.emit("axx-pen-geometry", json!({"reason":"resize"}));
                    }
                }
                tauri::WindowEvent::ScaleFactorChanged { .. } => {
                    resident::reconcile_scale(window.app_handle());
                    state.preferences_dirty.store(true, Ordering::Relaxed);
                    if magic_pen::ACTIVE.load(Ordering::Acquire) {
                        let _ = window.emit("axx-pen-geometry", json!({"reason":"scale"}));
                    }
                }
                tauri::WindowEvent::CloseRequested { api, .. } => {
                    persist_window(window.app_handle());
                    if !state.quitting.load(Ordering::Relaxed) {
                        api.prevent_close();
                        state.follow.store(false, Ordering::Relaxed);
                        let _ = window.hide();
                    }
                }
                tauri::WindowEvent::Destroyed => {
                    dictation::cancel();
                    state.stopping.store(true, Ordering::Relaxed);
                    terminate_backend(&state);
                }
                _ => {}
            }
        })
        .build(context)
        .expect("Cannot build Axx application");
    app.run(|app, event| {
        if let tauri::RunEvent::Exit = event {
            dictation::cancel();
            #[cfg(windows)]
            atmosphere::shutdown(app);
            let state = app.state::<HostState>();
            state.stopping.store(true, Ordering::Relaxed);
            terminate_backend(&state);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn candidate_data_is_separate_and_production_paths_stay_compatible() {
        let base = PathBuf::from("local");
        assert_eq!(application_data_path(base.clone(), "com.axx.desktop"), base.join("Axx"));
        assert_eq!(application_data_path(base.clone(), "com.axx.phase8"), base.join("com.axx.phase8").join("Axx"));
        assert_eq!(application_data_path(base.clone(), "com.axx.phase7"), base.join("com.axx.phase7").join("Axx"));
        assert_eq!(application_data_path(base.clone(), "com.axx.integration678"), base.join("com.axx.integration678").join("Axx"));
        let existing = base.join("com.axx.desktop");
        assert_eq!(application_data_path(existing.clone(), "com.axx.desktop"), existing);
        assert_ne!(application_data_path(existing.clone(), "com.axx.phase7"), existing);
    }
    #[test]
    fn instance_objects_preserve_production_identity_and_separate_candidates() {
        assert_eq!(instance_object_name("AxxDesktop", "com.axx.desktop"), r"Local\AxxDesktop-com.axx.desktop");
        assert_eq!(instance_object_name("AxxResidentSummon", "com.axx.desktop"), r"Local\AxxResidentSummon-com.axx.desktop");
        assert_ne!(instance_object_name("AxxDesktop", "com.axx.desktop"),
                   instance_object_name("AxxDesktop", "com.axx.phase5"));
    }

    #[cfg(windows)]
    #[test]
    fn candidate_instance_identity_creates_a_real_named_mutex() {
        let identifier = format!("com.axx.phase5-test.{}", uuid::Uuid::new_v4().simple());
        let guard = acquire_instance(&identifier).expect("valid Windows object namespace");
        assert!(guard.is_some());
    }

    #[test]
    fn long_actions_fit_worker_deadlines_without_delaying_stop() {
        assert!(backend_timeout_seconds("/axx-api/commands/execute") > 120);
        assert!(backend_timeout_seconds("/axx-api/learning/propose") > 140);
        assert!(backend_timeout_seconds("/axx-api/learning/execute") > 8 * 120);
        assert_eq!(backend_timeout_seconds("/axx-api/commands/cancel"), 3);
        assert_eq!(backend_timeout_seconds("/axx-api/status"), 3);
        // A 208 MB voice model over a slow connection.
        assert!(backend_timeout_seconds("/axx-api/agents/v1/nexus/activation/models/install") >= 1800);
    }
    #[test]
    fn hit_regions_validate_and_use_logical_coordinates() {
        let r = Rect {
            x: 10.0,
            y: 20.0,
            width: 100.0,
            height: 50.0,
        };
        assert!(r.valid());
        assert!(r.contains(55.0, 35.0));
        assert!(!r.contains(0.0, 0.0));
        assert!(
            !Rect {
                width: f64::NAN,
                ..r
            }
            .valid()
        );
        assert!(!Rect { height: -1.0, ..r }.valid());
    }
    #[test]
    fn pointer_routing_accepts_first_click_and_preserves_drag_release() {
        let r = Rect { x:710.0,y:490.0,width:320.0,height:56.0 };
        assert!(!ignore_pointer(r.contains(967.0,516.0),true,false,true));
        assert!(ignore_pointer(false,true,false,false), "A new click outside Axx must pass through");
        assert!(!ignore_pointer(false,true,true,false), "A drag started inside must receive its release");
        assert!(ignore_pointer(false,true,true,true), "Do not acquire a drag started in another app");
        assert!(!ignore_pointer(false,false,false,true));
    }
    #[test]
    fn local_proxy_rejects_path_escape_and_non_api_routes() {
        assert!(validate_route("GET", "/axx-api/status").is_ok());
        for path in [
            "http://evil/axx-api/status",
            "/axx-api/../secret",
            "/axx-api/status\r\nX: bad",
            "/index.html",
            "/axx-api/\\evil",
        ] {
            assert!(validate_route("POST", path).is_err());
        }
        assert!(validate_route("CONNECT", "/axx-api/status").is_err());
    }
    #[test]
    fn alpha_mask_preserves_transparent_click_through_holes() {
        let mut bits = vec![false; 64];
        bits[4 * 8 + 4] = true;
        let mask = PixelMask {
            bounds: Rect {
                x: 100.0,
                y: 200.0,
                width: 80.0,
                height: 80.0,
            },
            cols: 8,
            rows: 8,
            bits,
        };
        assert!(mask.contains(145.0, 245.0));
        assert!(mask.contains(135.0, 245.0));
        assert!(!mask.contains(105.0, 205.0));
        assert!(!mask.contains(90.0, 245.0));
    }

    #[test]
    fn private_transport_authenticates_and_parses_real_loopback_response() {
        use std::{
            io::{Read, Write},
            net::TcpListener,
        };
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut input = [0; 4096];
            let size = stream.read(&mut input).unwrap();
            let headers = String::from_utf8_lossy(&input[..size]).to_ascii_lowercase();
            assert!(headers.starts_with("get /axx-api/status http/1.1"));
            assert!(headers.contains("authorization: bearer private-session-test"));
            let payload = "{\"instance_id\":\"test-instance\"}";
            write!(stream,"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",payload.len(),payload).unwrap();
        });
        let connection = BackendConnection {
            port,
            token: "private-session-test".into(),
            instance_id: "test-instance".into(),
        };
        let result = request_backend(&connection, "GET", "/axx-api/status", None).unwrap();
        assert_eq!(result["instance_id"], "test-instance");
        server.join().unwrap();
    }

    #[test]
    fn private_transport_rejects_http_errors_instead_of_reporting_json_as_success() {
        use std::{
            io::{Read, Write},
            net::TcpListener,
        };
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let server = std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(3)))
                .unwrap();
            let mut input = [0; 4096];
            stream.read(&mut input).unwrap();
            let payload =
                "{\"error\":{\"code\":\"FORBIDDEN\",\"message\":\"Private session rejected\"}}";
            write!(stream, "HTTP/1.1 403 Forbidden\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}", payload.len(), payload).unwrap();
        });
        let connection = BackendConnection {
            port,
            token: "test-session".into(),
            instance_id: "test".into(),
        };
        let result = request_backend(
            &connection,
            "POST",
            "/axx-api/commands/execute",
            Some(json!({})),
        );
        assert!(result.is_err(), "HTTP 403 must reject the IPC request");
        let error = result.unwrap_err();
        assert!(error.contains("403"));
        assert!(error.contains("Private session rejected"));
        server.join().unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn backend_monitor_recognizes_owned_child_exit() {
        use std::os::windows::process::CommandExt;
        let state = HostState::default();
        assert!(!backend_child_running(&state));
        let child = Command::new("cmd.exe")
            .args(["/D", "/C", "ping -n 30 127.0.0.1 > NUL"])
            .creation_flags(0x08000000 | 0x00000004)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        let job = bind_child_to_job(&child).unwrap();
        resume_owned_child(child.id()).unwrap();
        *state.job.lock().unwrap() = Some(job);
        *state.backend_child.lock().unwrap() = Some(child);
        assert!(backend_child_running(&state));
        {
            let mut slot = state.backend_child.lock().unwrap();
            let child = slot.as_mut().unwrap();
            child.kill().unwrap();
            child.wait().unwrap();
        }
        assert!(!backend_child_running(&state));
        terminate_backend(&state);
    }

    #[cfg(windows)]
    #[test]
    fn job_cleanup_terminates_owned_suspended_process() {
        use std::os::windows::process::CommandExt;
        let mut child = Command::new("cmd.exe")
            .args(["/D", "/C", "ping -n 30 127.0.0.1 > NUL"])
            .creation_flags(0x08000000 | 0x00000004)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        let job = bind_child_to_job(&child).unwrap();
        resume_owned_child(child.id()).unwrap();
        std::thread::sleep(Duration::from_millis(200));
        assert!(child.try_wait().unwrap().is_none());
        drop(job);
        let deadline = Instant::now() + Duration::from_secs(3);
        loop {
            if child.try_wait().unwrap().is_some() {
                break;
            }
            if Instant::now() >= deadline {
                let _ = child.kill();
                panic!("Owned process survived its job");
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[cfg(windows)]
    #[test]
    #[ignore = "Helper invoked only by explicit-breakaway integration test"]
    fn launch_explicit_breakaway_target_helper() {
        use std::os::windows::process::CommandExt;
        let output = std::env::var_os("AXX_TEST_BREAKAWAY_OUTPUT")
            .expect("Parent-owned test output missing");
        let mut target = Command::new("cmd.exe")
            .args(["/D", "/C", "ping -n 60 127.0.0.1 > NUL"])
            .creation_flags(0x08000000 | 0x01000000)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        fs::write(output, target.id().to_string()).unwrap();
        let _ = target.wait();
    }

    #[cfg(windows)]
    #[test]
    fn explicitly_escaped_user_target_survives_owned_job_cleanup() {
        use std::os::windows::process::CommandExt;
        use windows_sys::Win32::System::Threading::{
            OpenProcess, PROCESS_SYNCHRONIZE, WaitForSingleObject,
        };
        let output =
            std::env::temp_dir().join(format!("axx-breakaway-test-{}.pid", uuid::Uuid::new_v4()));
        let mut owned = Command::new(std::env::current_exe().unwrap())
            .args([
                "--ignored",
                "--exact",
                "tests::launch_explicit_breakaway_target_helper",
                "--nocapture",
            ])
            .env("AXX_TEST_BREAKAWAY_OUTPUT", &output)
            .creation_flags(0x08000000 | 0x00000004)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        let job = bind_child_to_job(&owned).unwrap();
        resume_owned_child(owned.id()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(5);
        let escaped_pid = loop {
            if let Ok(text) = fs::read_to_string(&output) {
                if let Ok(pid) = text.parse::<u32>() {
                    break pid;
                }
            }
            if owned.try_wait().unwrap().is_some() || Instant::now() >= deadline {
                drop(job);
                let _ = owned.kill();
                let _ = owned.wait();
                let _ = fs::remove_file(output);
                panic!("Owned helper did not launch explicit breakaway target");
            }
            std::thread::sleep(Duration::from_millis(20));
        };
        let handle = unsafe { OpenProcess(PROCESS_SYNCHRONIZE, 0, escaped_pid) };
        assert!(!handle.is_null());
        let target = WinHandle(handle as isize);
        drop(job);
        let _ = owned.wait();
        // WAIT_TIMEOUT means the deliberately escaped user target is still running.
        let alive = unsafe { WaitForSingleObject(target.0 as _, 150) } == 258;
        // This is a dedicated test-created target. Reap its exact tree after observing survival.
        let cleanup = Command::new("taskkill.exe")
            .args(["/F", "/T", "/PID", &escaped_pid.to_string()])
            .creation_flags(0x08000000)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .unwrap();
        let _ = fs::remove_file(output);
        assert!(alive, "Explicit user target was killed with backend job");
        assert!(
            cleanup.success(),
            "Could not clean up dedicated escaped test target"
        );
        assert_eq!(unsafe { WaitForSingleObject(target.0 as _, 3000) }, 0);
    }

    #[test]
    fn fullscreen_monitor_rect_check_handles_negative_and_partial_windows() {
        assert!(rect_covers_monitor((0, 0, 1920, 1080), (0, 0, 1920, 1080)));
        assert!(rect_covers_monitor((-1920, 0, 0, 1080), (-1920, 0, 1920 - 1920, 1080)));
        assert!(!rect_covers_monitor((10, 10, 1900, 1040), (0, 0, 1920, 1080)));
    }

    #[test]
    fn webview_dpr_overrides_os_scale_only_when_valid() {
        assert_eq!(effective_scale(1.25f64.to_bits(), 2.0), 1.25);
        assert_eq!(effective_scale(0, 1.5), 1.5);
        assert_eq!(effective_scale(f64::NAN.to_bits(), 1.5), 1.5);
        assert_eq!(effective_scale(99.0f64.to_bits(), 1.0), 1.0);
    }

    #[test]
    fn hit_map_revision_rejects_stale_epoch_and_revision() {
        let lock = Mutex::new((2, 5));
        assert!(accept_hit_map_revision_against_geometry(&lock, 2, &serde_json::json!({ "epoch": 2, "revision": 5 })).0);
        assert!(accept_hit_map_revision_against_geometry(&lock, 2, &serde_json::json!({ "epoch": 2, "revision": 6 })).0);
        assert!(!accept_hit_map_revision_against_geometry(&lock, 2, &serde_json::json!({ "epoch": 2, "revision": 4 })).0);
        assert!(!accept_hit_map_revision_against_geometry(&lock, 2, &serde_json::json!({ "epoch": 1, "revision": 99 })).0);
        assert!(!accept_hit_map_revision_against_geometry(&lock, 4, &serde_json::json!({ "epoch": 3, "revision": 9 })).0);
        assert!(accept_hit_map_revision_against_geometry(&lock, 4, &serde_json::json!({ "epoch": 4, "revision": 1 })).0);
        assert_eq!(*lock.lock().unwrap(), (4, 1));
    }
}
