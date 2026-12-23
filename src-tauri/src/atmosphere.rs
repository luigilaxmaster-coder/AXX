//! Axx NIMBUS commands. The overlay, its schedule and its state live in `axx-nimbus`; this only connects them.
use axx_nimbus::domain::Settings;
use axx_nimbus::service::{HistoryEntry, PlayRequest, Service, Status, World};
use axx_nimbus::world::Place;
use serde::Serialize;
use std::path::Path;
use tauri::{AppHandle, Emitter, Manager, State};

#[derive(Serialize)]
pub struct Overview {
    settings: Settings,
    status: Status,
    history: Vec<HistoryEntry>,
}

pub fn start(app: &AppHandle, data: &Path) {
    let events = app.clone();
    let notify = Box::new(move |status: &Status| { let _ = events.emit("axx-nimbus", status); });
    app.manage(Service::start(data.join("nimbus"), World::default(), notify));
}

pub fn shutdown(app: &AppHandle) {
    if let Some(service) = app.try_state::<Service>() {
        service.shutdown();
    }
}

fn overview(service: &Service) -> Overview {
    Overview { settings: service.settings(), status: service.status(), history: service.history() }
}

// `async` keeps files, network and replies away from the window thread.
#[tauri::command(async)]
pub fn nimbus_get(service: State<Service>) -> Overview {
    overview(&service)
}
#[tauri::command(async)]
pub fn nimbus_configure(service: State<Service>, settings: Settings) -> Result<Overview, String> {
    service.configure(settings)?;
    Ok(overview(&service))
}
#[tauri::command(async)]
pub fn nimbus_play(service: State<Service>, request: PlayRequest) -> Result<u64, String> {
    service.play(request)
}
#[tauri::command(async)]
pub fn nimbus_stop(service: State<Service>) {
    service.stop();
}
#[tauri::command(async)]
pub fn nimbus_refresh(service: State<Service>) {
    service.refresh();
}
#[tauri::command(async)]
pub fn nimbus_places(service: State<Service>, query: String) -> Result<Vec<Place>, String> {
    service.places(&query)
}
#[tauri::command(async)]
pub fn nimbus_clear_history(service: State<Service>) -> Result<(), String> {
    service.clear_history()
}
