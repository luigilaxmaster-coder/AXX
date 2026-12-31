//! Local Windows media transport and output metering. No microphone or audio capture.
use serde_json::{Value, json};
use std::sync::{Arc, Mutex, OnceLock, mpsc};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

struct Request {
    id: String,
    command: String,
    value: Option<f64>,
    expires: Instant,
    reply: mpsc::Sender<Result<bool, String>>,
}
struct Service {
    state: Arc<Mutex<Value>>,
    commands: mpsc::SyncSender<Request>,
}
static SERVICE: OnceLock<Service> = OnceLock::new();
fn now() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}
// SMTC positions are anchored at LastUpdatedTime, rather than at our polling time.
fn timeline_position(position: f64, duration: f64, playing: bool, updated_ms: f64, observed_ms: f64, rate: f64) -> f64 {
    let elapsed = (observed_ms - updated_ms) / 1000.0;
    let advance = if playing && elapsed.is_finite() && (0.0..=3600.0).contains(&elapsed) && rate.is_finite() && (0.0..=8.0).contains(&rate) { elapsed * rate } else { 0.0 };
    (position + advance).max(0.0).min(if duration > 0.0 { duration } else { f64::MAX })
}
fn service() -> &'static Service {
    SERVICE.get_or_init(|| {
        let state = Arc::new(Mutex::new(
            json!({"available":false,"audioAvailable":false,"peak":0,"sessions":[],"updatedAt":0}),
        ));
        let (commands, rx) = mpsc::sync_channel(4);
        let shared = state.clone();
        std::thread::spawn(move || {
            #[cfg(windows)]
            if let Err(e) = native::run(shared.clone(), rx) {
                shared.lock().unwrap()["error"] = json!(e.to_string());
            }
            #[cfg(not(windows))]
            {
                let _ = rx;
                shared.lock().unwrap()["error"] = json!("Disponible en Windows");
            }
        });
        Service { state, commands }
    })
}
#[tauri::command]
pub fn system_media_status() -> Value {
    service().state.lock().unwrap().clone()
}

pub fn control(id: String, command: String, value: Option<f64>) -> Result<bool, String> {
    if id.is_empty() || !["play", "pause", "next", "previous", "seek", "mute", "unmute"].contains(&command.as_str()) {
        return Err("Control multimedia no válido".into());
    }
    if command == "seek" && !value.is_some_and(|v| v.is_finite() && (0.0..=604800.0).contains(&v)) {
        return Err("Posición no válida".into());
    }
    let (reply, rx) = mpsc::channel();
    service()
        .commands
        .try_send(Request {
            id,
            command,
            value,
            expires: Instant::now() + Duration::from_secs(3),
            reply,
        })
        .map_err(|_| "El reproductor está ocupado")?;
    rx.recv_timeout(Duration::from_secs(5))
        .map_err(|_| "El reproductor no respondió")?
}
#[tauri::command]
pub async fn system_media_control(
    id: String,
    command: String,
    value: Option<f64>,
) -> Result<bool, String> {
    tauri::async_runtime::spawn_blocking(move || control(id, command, value))
        .await
        .map_err(|e| e.to_string())?
}

/// AXX plays through its own WebView2 processes, so its voice and chimes are not something the owner is listening to.
/// Only an unbroken line of WebView2 processes counts: a program AXX opened is still the owner's.
#[cfg(any(windows, test))]
fn own_sound(mut pid: u32, own: u32, running: &std::collections::HashMap<u32, (u32, bool)>) -> bool {
    for _ in 0..8 {
        if pid == own { return true; }
        match running.get(&pid) { Some((parent, true)) => pid = *parent, _ => return false }
    }
    false
}

#[cfg(windows)]
mod native {
    use super::*;
    use windows::{
        Media::Control::*,
        Win32::{
            Media::Audio::{Endpoints::*, *},
            System::{Com::*, WinRT::*, Threading::*},
            Foundation::CloseHandle,
        },
        core::*,
    };
    type Session = GlobalSystemMediaTransportControlsSession;
    type Manager = GlobalSystemMediaTransportControlsSessionManager;
    struct AudioTarget {
        id: String,
        app: String,
        control: IAudioSessionControl2,
        volume: ISimpleAudioVolume,
        meter: IAudioMeterInformation,
    }
    /// pid -> (parent, is a WebView2 process)
    fn processes() -> std::collections::HashMap<u32, (u32, bool)> {
        use windows_sys::Win32::{Foundation::{CloseHandle, INVALID_HANDLE_VALUE}, System::Diagnostics::ToolHelp::*};
        let mut all = std::collections::HashMap::new();
        unsafe {
            let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
            if snapshot == INVALID_HANDLE_VALUE { return all; }
            let mut entry: PROCESSENTRY32W = std::mem::zeroed();
            entry.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
            let mut present = Process32FirstW(snapshot, &mut entry);
            while present != 0 {
                let end = entry.szExeFile.iter().position(|c| *c == 0).unwrap_or(entry.szExeFile.len());
                let webview = String::from_utf16_lossy(&entry.szExeFile[..end]).eq_ignore_ascii_case("msedgewebview2.exe");
                all.insert(entry.th32ProcessID, (entry.th32ParentProcessID, webview));
                present = Process32NextW(snapshot, &mut entry);
            }
            CloseHandle(snapshot);
        }
        all
    }
    fn process_name(pid: u32) -> String {
        unsafe {
            if let Ok(handle) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) {
                let mut buffer = vec![0u16; 32768];
                let mut length = buffer.len() as u32;
                let result = QueryFullProcessImageNameW(handle, PROCESS_NAME_WIN32, PWSTR(buffer.as_mut_ptr()), &mut length);
                let _ = CloseHandle(handle);
                if result.is_ok() {
                    let path = String::from_utf16_lossy(&buffer[..length as usize]);
                    return path.rsplit('\\').next().unwrap_or(&path).to_string();
                }
            }
        }
        format!("Aplicación {pid}")
    }
    fn audio_targets() -> Result<Vec<AudioTarget>> {
        unsafe {
            let enumerator: IMMDeviceEnumerator = CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
            let devices = enumerator.EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE)?;
            let mut targets = Vec::new();
            let running = processes();
            for index in 0..devices.GetCount()?.min(16) {
                let Ok(device) = devices.Item(index) else { continue; };
                let Ok(manager) = device.Activate::<IAudioSessionManager2>(CLSCTX_ALL, None) else { continue; };
                let Ok(sessions) = manager.GetSessionEnumerator() else { continue; };
                for n in 0..sessions.GetCount()?.min(128) {
                    let candidate = (|| -> Result<AudioTarget> {
                        let session: IAudioSessionControl2 = sessions.GetSession(n)?.cast()?;
                        let pid = session.GetProcessId()?;
                        if pid == 0 || own_sound(pid, std::process::id(), &running) || session.GetState()? == AudioSessionStateExpired {
                            return Err(Error::from_hresult(HRESULT(0x80004005u32 as i32)));
                        }
                        let raw = session.GetSessionInstanceIdentifier()?;
                        let identifier = raw.to_string();
                        CoTaskMemFree(Some(raw.0.cast()));
                        let identifier = identifier?;
                        use std::hash::{Hash, Hasher};
                        let mut hash = std::collections::hash_map::DefaultHasher::new();
                        identifier.hash(&mut hash); index.hash(&mut hash);
                        Ok(AudioTarget { id: format!("audio-{:x}", hash.finish()), app: process_name(pid),
                            volume: session.cast()?, meter: session.cast()?, control: session })
                    })();
                    if let Ok(target) = candidate { targets.push(target); }
                }
            }
            Ok(targets)
        }
    }
    // Bound all WinRT requests. A stalled media app must not hang Axx or accumulate workers.
    macro_rules! wait {
        ($expr:expr) => {{
            let op = $expr?;
            let deadline = Instant::now() + Duration::from_millis(600);
            while op.Status()?.0 == 0 {
                if Instant::now() >= deadline {
                    let _ = op.Cancel();
                    return Err(Error::new(
                        windows::core::HRESULT(0x800705B4u32 as i32),
                        "El reproductor no respondió",
                    ));
                }
                std::thread::sleep(Duration::from_millis(10));
            }
            op.GetResults()
        }};
    }
    fn manager() -> Result<Manager> {
        wait!(Manager::RequestAsync())
    }
    fn properties(s: &Session) -> Result<GlobalSystemMediaTransportControlsSessionMediaProperties> {
        wait!(s.TryGetMediaPropertiesAsync())
    }
    fn transport(s: &Session, r: &Request) -> Result<bool> {
        let c = s.GetPlaybackInfo()?.Controls()?;
        match r.command.as_str() {
            "play" if c.IsPlayEnabled()? => wait!(s.TryPlayAsync()),
            "pause" if c.IsPauseEnabled()? => wait!(s.TryPauseAsync()),
            "next" if c.IsNextEnabled()? => wait!(s.TrySkipNextAsync()),
            "previous" if c.IsPreviousEnabled()? => wait!(s.TrySkipPreviousAsync()),
            "seek" if c.IsPlaybackPositionEnabled()? => {
                let t = s.GetTimelineProperties()?;
                let ticks =
                    (r.value.unwrap_or(0.0) * 10_000_000.0) as i64 + t.StartTime()?.Duration;
                wait!(s.TryChangePlaybackPositionAsync(ticks.clamp(
                    t.MinSeekTime()?.Duration,
                    t.MaxSeekTime()?.Duration.max(t.MinSeekTime()?.Duration)
                )))
            }
            _ => Ok(false),
        }
    }
    fn meters() -> Result<Vec<IAudioMeterInformation>> {
        unsafe {
            let enumerator: IMMDeviceEnumerator =
                CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL)?;
            let devices = enumerator.EnumAudioEndpoints(eRender, DEVICE_STATE_ACTIVE)?;
            let mut out = Vec::new();
            for i in 0..devices.GetCount()? {
                if let Ok(m) = devices
                    .Item(i)
                    .and_then(|d| d.Activate::<IAudioMeterInformation>(CLSCTX_ALL, None))
                {
                    out.push(m);
                }
            }
            Ok(out)
        }
    }
    pub fn run(shared: Arc<Mutex<Value>>, rx: mpsc::Receiver<Request>) -> Result<()> {
        unsafe {
            RoInitialize(RO_INIT_MULTITHREADED)?;
        }
        let mut mgr = manager().ok();
        let mut known: Vec<(String, Session)> = vec![];
        let mut serial = 0u64;
        let mut outputs = vec![];
        let mut audio: Vec<AudioTarget> = vec![];
        let mut last = Instant::now() - Duration::from_secs(10);
        let mut last_devices = last;
        loop {
            if let Ok(r) = rx.try_recv() {
                if Instant::now() > r.expires {
                    let _ = r
                        .reply
                        .send(Err("La orden caducó; vuelve a intentarlo".into()));
                    continue;
                }
                // Re-enumerate before acting: stale IDs never switch to another media application.
                let target = known.iter().find(|(id, _)| *id == r.id).map(|(_, s)| s);
                let live = mgr.as_ref().and_then(|m| m.GetSessions().ok());
                let result = if let Some(a) = audio.iter().find(|a| a.id == r.id) {
                    unsafe {
                        if !["mute", "unmute"].contains(&r.command.as_str()) || a.control.GetState().ok() == Some(AudioSessionStateExpired) {
                            Err("La sesión de audio ya no admite ese control".into())
                        } else {
                            a.volume.SetMute(r.command == "mute", std::ptr::null()).map(|_| true).map_err(|e| e.to_string())
                        }
                    }
                } else if let Some(s) = target.filter(|s| {
                    live.as_ref()
                        .is_some_and(|xs| xs.into_iter().any(|x| x == **s))
                }) {
                    transport(s, &r).map_err(|e| e.to_string()).and_then(|ok| {
                        if ok {
                            Ok(true)
                        } else {
                            Err("La aplicación no acepta ese control ahora".into())
                        }
                    })
                } else {
                    Err("La sesión terminó. Elige un reproductor disponible".into())
                };
                let _ = r.reply.send(result);
                last = Instant::now() - Duration::from_secs(10);
            }
            if last_devices.elapsed() >= Duration::from_secs(3) {
                audio = audio_targets().unwrap_or_default();
                match meters() {
                    Ok(meters) => {
                        outputs = meters;
                        shared.lock().unwrap()["audioError"] = json!("");
                    }
                    Err(e) => {
                        outputs.clear();
                        shared.lock().unwrap()["audioError"] = json!(e.to_string());
                    }
                }
                last_devices = Instant::now();
            }
            let mut peak = 0.0f32;
            for output in &outputs {
                if let Ok(p) = unsafe { output.GetPeakValue() } {
                    peak = peak.max(p);
                }
            }
            {
                let mut state = shared.lock().unwrap();
                state["peak"] = json!(peak.clamp(0.0, 1.0));
                state["audioAvailable"] = json!(!outputs.is_empty());
                state["updatedAt"] = json!(now());
            }
            if last.elapsed() >= Duration::from_millis(750) {
                if mgr.is_none() {
                    mgr = manager().ok();
                }
                let mut rows = vec![];
                let mut next = vec![];
                let mut current_id = String::new();
                let cycle = Instant::now();
                if let Some(m) = &mgr {
                    if let Ok(sessions) = m.GetSessions() {
                        let current = m.GetCurrentSession().ok();
                        for s in sessions.into_iter().take(32) {
                            let id = known
                                .iter()
                                .find(|(_, old)| *old == s)
                                .map(|(id, _)| id.clone())
                                .unwrap_or_else(|| {
                                    serial += 1;
                                    format!("media-{serial}")
                                });
                            if current.as_ref() == Some(&s) {
                                current_id = id.clone();
                            }
                            // A closing or unresponsive app cannot terminate the monitor.
                            let row = (|| -> Result<Value> {
                                let info = s.GetPlaybackInfo()?;
                                let c = info.Controls()?;
                                let p = if cycle.elapsed() < Duration::from_millis(300) {
                                    properties(&s).ok()
                                } else {
                                    None
                                };
                                let t = s.GetTimelineProperties().ok();
                                let start = t
                                    .as_ref()
                                    .and_then(|t| t.StartTime().ok())
                                    .map_or(0, |t| t.Duration);
                                let seconds = |n: i64| ((n - start) as f64 / 10_000_000.0).max(0.0);
                                let playing = info.PlaybackStatus()? == GlobalSystemMediaTransportControlsSessionPlaybackStatus::Playing;
                                let rate = info.PlaybackRate().and_then(|v| v.Value()).ok().filter(|v| v.is_finite() && (0.0..=8.0).contains(v)).unwrap_or(1.0);
                                let duration = t.as_ref().and_then(|t| t.EndTime().ok()).map_or(0.0, |v| seconds(v.Duration));
                                let updated = t.as_ref().and_then(|t| t.LastUpdatedTime().ok()).map(|v| v.UniversalTime as f64 / 10_000.0 - 11_644_473_600_000.0);
                                let observed = now() as f64;
                                let position = t.as_ref().and_then(|t| t.Position().ok()).map_or(0.0, |v| seconds(v.Duration));
                                let advancing = updated.is_some_and(|v| (0.0..=3_600_000.0).contains(&(observed-v)));
                                let position = timeline_position(position, duration, playing, updated.unwrap_or(f64::NAN), observed, rate);
                                Ok(
                                    json!({"id":id,"app":s.SourceAppUserModelId()?.to_string(),"title":p.as_ref().and_then(|p|p.Title().ok()).map(|p|p.to_string()).unwrap_or_default(),"subtitle":p.as_ref().and_then(|p|p.Artist().ok()).map(|p|p.to_string()).unwrap_or_default(),"album":p.as_ref().and_then(|p|p.AlbumTitle().ok()).map(|p|p.to_string()).unwrap_or_default(),"playing":playing,"playbackRate":rate,"timelineAdvancing":advancing,"canPlay":c.IsPlayEnabled()?,"canPause":c.IsPauseEnabled()?,"canNext":c.IsNextEnabled()?,"canPrevious":c.IsPreviousEnabled()?,"canSeek":c.IsPlaybackPositionEnabled()?,"time":position,"duration":duration}),
                                )
                            })();
                            if let Ok(row) = row {
                                rows.push(row);
                            }
                            next.push((id, s));
                        }
                    } else {
                        mgr = None;
                    }
                }
                for a in &audio {
                    let app = a.app.to_lowercase().trim_end_matches(".exe").to_string();
                    if rows.iter().any(|row| row["app"].as_str().unwrap_or_default().to_lowercase().contains(&app) && (row["canPause"].as_bool() == Some(true) || row["canPlay"].as_bool() == Some(true))) { continue; }
                    unsafe {
                        let active = a.control.GetState().ok() == Some(AudioSessionStateActive);
                        let muted = a.volume.GetMute().map(|v| v.as_bool()).unwrap_or(false);
                        let level = a.meter.GetPeakValue().unwrap_or(0.0);
                        if active || muted {
                            rows.push(json!({"id":a.id,"app":a.app,"title":a.app.trim_end_matches(".exe"),
                                "subtitle":"Audio de la aplicación","playing":active && !muted,"muted":muted,
                                "controlKind":"volume","processId":a.control.GetProcessId().unwrap_or(0),"canMute":true,"canPlay":false,"canPause":false,
                                "canNext":false,"canPrevious":false,"canSeek":false,"peak":level,"time":0,"duration":0}));
                        }
                    }
                }
                known = next;
                let mut state = shared.lock().unwrap();
                state["sessions"] = json!(rows);
                state["currentId"] = json!(current_id);
                state["available"] = json!(mgr.is_some());
                state["sessionsUpdatedAt"] = json!(now());
                last = Instant::now();
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_the_sound_of_axx_itself_is_left_out() {
        // 1 Axx, 2-3 its webview, 4 Spotify opened by Axx, 5-6 WhatsApp opened by Axx with its own webview, 7 orphan webview.
        let all = [(1, (0, false)), (2, (1, true)), (3, (2, true)), (4, (1, false)), (5, (1, false)), (6, (5, true)), (7, (99, true))].into();
        let own: Vec<u32> = (1..9).filter(|pid| own_sound(*pid, 1, &all)).collect();
        assert_eq!(own, [1, 2, 3]);
    }
    #[test]
    fn timeline_tracks_pause_rate_seek_and_invalid_clocks() {
        assert_eq!(timeline_position(10.0, 60.0, true, 1000.0, 3000.0, 1.0), 12.0);
        assert_eq!(timeline_position(10.0, 60.0, false, 1000.0, 3000.0, 1.0), 10.0);
        assert_eq!(timeline_position(4.0, 60.0, true, 3000.0, 3000.0, 1.0), 4.0);
        assert_eq!(timeline_position(10.0, 60.0, true, 1000.0, 3000.0, 2.0), 14.0);
        assert_eq!(timeline_position(59.0, 60.0, true, 1000.0, 3000.0, 1.0), 60.0);
        assert_eq!(timeline_position(10.0, 60.0, true, f64::NAN, 3000.0, 1.0), 10.0);
        assert_eq!(timeline_position(10.0, 60.0, true, 4000.0, 3000.0, 1.0), 10.0);
    }
    #[test]
    fn rejects_arbitrary_commands_and_bad_positions() {
        assert!(control("x".into(), "shell".into(), None).is_err());
        for value in [f64::NAN, -1.0, f64::INFINITY, 604801.0] {
            assert!(control("x".into(), "seek".into(), Some(value)).is_err());
        }
    }
}
