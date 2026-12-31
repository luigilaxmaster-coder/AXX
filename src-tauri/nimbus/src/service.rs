//! The single authority: settings, schedule, weather, cancellation and state. No UI, no pixels.
use crate::domain::{Layers, Look, Mode, ReducedMotion, Scene, ScenePlan, Settings};
use crate::overlay;
use crate::player::{Control, End, Job, Player, Progress, Stats};
use crate::world::{self, HttpError, Place, Snapshot};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering::SeqCst;
use std::sync::mpsc::{Receiver, RecvTimeoutError, SyncSender, sync_channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    #[default]
    Disabled,
    Idle,
    /// Due, waiting for the desktop to allow it.
    Pending,
    Preparing,
    Playing,
    Fading,
    Suspended,
    Recovering,
    Faulted,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    Manual,
    Schedule,
    Change,
    Live,
}

/// What a caller asks to see. Without `scene`, the current weather decides.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct PlayRequest {
    pub scene: Option<Scene>,
    pub layers: Option<Layers>,
    pub intensity: Option<f32>,
    pub duration_seconds: Option<u32>,
    pub seed: Option<u32>,
}

#[derive(Debug, Clone, Default, Serialize)]
pub struct Status {
    pub state: State,
    pub generation: u64,
    pub scene: Option<Scene>,
    pub source: Option<Source>,
    /// Why nothing is on screen, or why the last scene left.
    pub reason: Option<String>,
    pub error: Option<String>,
    pub next_in_s: Option<u64>,
    pub weather: Option<Snapshot>,
    pub weather_scene: Option<Scene>,
    pub weather_stale: bool,
    pub weather_error: Option<String>,
    pub fetching: bool,
    pub stats: Option<Stats>,
    pub attribution: &'static str,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct HistoryEntry {
    pub at_utc: i64,
    pub place: String,
    pub temperature_c: Option<f64>,
    pub humidity_pct: Option<f64>,
    pub wind_ms: Option<f64>,
    pub precipitation_mm: Option<f64>,
    pub weather_code: Option<i64>,
}

pub type Fetch = Arc<dyn Fn(&str, &str) -> Result<Vec<u8>, HttpError> + Send + Sync>;
pub type PlayFn = Box<dyn FnMut(&Job, &Control, &mut dyn FnMut(Progress)) -> End + Send>;

/// Everything outside the process that the service touches, replaceable in tests.
pub struct World {
    pub fetch: Fetch,
    pub blocked: Box<dyn Fn(&Settings) -> Option<&'static str> + Send>,
    /// `None` uses the real overlay.
    pub play: Option<PlayFn>,
    pub local_minute: Box<dyn Fn() -> u32 + Send>,
}
impl Default for World {
    fn default() -> Self {
        Self {
            fetch: Arc::new(world::https_get),
            blocked: Box::new(overlay::blocked),
            play: None,
            local_minute: Box::new(|| {
                let t = unsafe { windows::Win32::System::SystemInformation::GetLocalTime() };
                t.wHour as u32 * 60 + t.wMinute as u32
            }),
        }
    }
}

// ---------------------------------------------------------------------------------------------
// Schedule: pure, driven by a monotonic clock in seconds.

#[derive(Debug, Clone, Copy, PartialEq)]
struct Due {
    source: Source,
    expires: f64,
}

#[derive(Debug, Default)]
struct Planner {
    next: f64,
    /// Last scene the weather settled on, and a different one waiting for a second reading.
    settled: Option<Scene>,
    candidate: Option<Scene>,
    changed_at: Option<f64>,
    due: Option<Due>,
}

/// Phenomena worth interrupting for: their onset needs no second reading.
fn wet(s: Scene) -> bool {
    use Scene::*;
    matches!(s, Drizzle | Rain | Midrain | Sunshower | Storm | Goldstorm | Snow)
}

impl Planner {
    fn restart(&mut self, s: &Settings, now: f64) {
        self.next = now + s.interval_minutes as f64 * 60.0;
        self.due = None;
    }

    /// A new valid reading. Returns true when the weather is confirmed to have changed.
    fn weather(&mut self, s: &Settings, scene: Scene, now: f64) -> bool {
        let Some(settled) = self.settled else {
            self.settled = Some(scene);
            return false;
        };
        if scene == settled {
            self.candidate = None;
            return false;
        }
        if self.candidate != Some(scene) && wet(scene) == wet(settled) {
            self.candidate = Some(scene);
            return false;
        }
        (self.settled, self.candidate) = (Some(scene), None);
        let cooling = self.changed_at.is_some_and(|t| now - t < s.change_cooldown_minutes as f64 * 60.0);
        if s.change_trigger && !cooling && matches!(s.mode, Mode::Periodic | Mode::Reactive) {
            self.changed_at = Some(now);
            self.due = Some(Due { source: Source::Change, expires: now + s.pending_ttl_minutes as f64 * 60.0 });
        }
        true
    }

    /// What should start now. Missed intervals collapse into one; a blocked event waits, then expires.
    fn poll(&mut self, s: &Settings, now: f64, allowed: bool) -> Option<Source> {
        if s.mode == Mode::Periodic && now >= self.next {
            self.next = now + s.interval_minutes as f64 * 60.0;
            self.due.get_or_insert(Due { source: Source::Schedule, expires: now + s.pending_ttl_minutes as f64 * 60.0 });
        }
        if self.due.is_some_and(|d| now > d.expires) {
            self.due = None;
        }
        if !allowed {
            return None;
        }
        self.due.take().map(|d| d.source)
    }
}

// ---------------------------------------------------------------------------------------------
// Files.

fn write_atomic(path: &Path, bytes: &[u8]) -> Result<(), String> {
    use std::io::Write;
    let temporary = path.with_extension("tmp");
    let run = || -> std::io::Result<()> {
        std::fs::create_dir_all(path.parent().unwrap())?;
        let mut f = std::fs::File::create(&temporary)?;
        f.write_all(bytes)?;
        f.sync_all()?;
        std::fs::rename(&temporary, path)
    };
    run().map_err(|e| format!("No se pudo guardar la configuración de Atmósfera: {e}"))
}

/// Unreadable or newer settings are kept aside, never overwritten, and everything starts off.
fn load_settings(path: &Path) -> (Settings, Option<String>) {
    let Ok(bytes) = std::fs::read(path) else { return (Settings::default(), None) };
    match serde_json::from_slice::<Settings>(&bytes).map_err(|e| e.to_string()).and_then(|s| s.validate().map(|_| s)) {
        Ok(s) => (s, None),
        Err(e) => {
            let aside = path.with_extension(format!("invalid-{}.json", utc()));
            let _ = std::fs::rename(path, &aside);
            (Settings::default(), Some(format!("La configuración no era válida ({e}); se guardó aparte y Atmósfera empieza apagada")))
        }
    }
}

fn utc() -> i64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64)
}

// ---------------------------------------------------------------------------------------------
// Actor.

type Reply<T> = SyncSender<Result<T, String>>;
enum Msg {
    Configure(Box<Settings>, Reply<()>),
    Play(PlayRequest, Reply<u64>),
    Stop,
    Refresh,
    ClearHistory(Reply<()>),
    Weather(u64, Result<Snapshot, HttpError>),
    Player(u64, Progress),
    Ended(u64, End),
    Shutdown,
}

struct Shared {
    control: Control,
    status: Mutex<Status>,
    settings: Mutex<Settings>,
    history: Mutex<Vec<HistoryEntry>>,
}

pub struct Service {
    shared: Arc<Shared>,
    tx: SyncSender<Msg>,
    fetch: Fetch,
    actor: Mutex<Option<std::thread::JoinHandle<()>>>,
}

impl Service {
    /// `notify` runs on the service thread whenever the status changes, at most once a second while playing.
    pub fn start(dir: PathBuf, world: World, notify: Box<dyn Fn(&Status) + Send>) -> Self {
        let (settings, warning) = load_settings(&dir.join("settings.json"));
        let history = std::fs::read(dir.join("history.json")).ok().and_then(|b| serde_json::from_slice(&b).ok()).unwrap_or_default();
        let shared = Arc::new(Shared {
            control: Control::default(),
            status: Mutex::new(Status { error: warning, attribution: world::ATTRIBUTION, ..Default::default() }),
            settings: Mutex::new(settings.clone()),
            history: Mutex::new(history),
        });
        let (tx, rx) = sync_channel(64);
        let fetch = world.fetch.clone();
        let mut actor = Actor {
            shared: shared.clone(), tx: tx.clone(), dir, settings, world, notify, clock: Instant::now(), planner: Planner::default(),
            generation: 0, playing: None, jobs: None, weather: None, weather_generation: 0, fetching: false, fetch_at: 0.0,
            failures: 0, history_warned: false,
        };
        let handle = std::thread::Builder::new().name("nimbus-service".into()).spawn(move || actor.run(rx)).expect("thread");
        Self { shared, tx, fetch, actor: Mutex::new(Some(handle)) }
    }

    pub fn status(&self) -> Status {
        self.shared.status.lock().unwrap().clone()
    }
    pub fn settings(&self) -> Settings {
        self.shared.settings.lock().unwrap().clone()
    }
    pub fn history(&self) -> Vec<HistoryEntry> {
        self.shared.history.lock().unwrap().clone()
    }

    fn ask<T>(&self, make: impl FnOnce(Reply<T>) -> Msg) -> Result<T, String> {
        let (tx, rx) = sync_channel(1);
        self.tx.try_send(make(tx)).map_err(|_| "Atmósfera está ocupada; inténtalo de nuevo")?;
        rx.recv_timeout(Duration::from_secs(5)).map_err(|_| "Atmósfera no respondió")?
    }
    pub fn configure(&self, s: Settings) -> Result<(), String> {
        s.validate()?;
        self.ask(|r| Msg::Configure(Box::new(s), r))
    }
    pub fn play(&self, request: PlayRequest) -> Result<u64, String> {
        self.ask(|r| Msg::Play(request, r))
    }
    pub fn refresh(&self) {
        let _ = self.tx.try_send(Msg::Refresh);
    }
    pub fn clear_history(&self) -> Result<(), String> {
        self.ask(Msg::ClearHistory)
    }

    /// Idempotent, from any thread, and does not depend on the service or the renderer being responsive.
    pub fn stop(&self) {
        let control = &self.shared.control;
        control.wanted.store(0, SeqCst);
        let _ = self.tx.try_send(Msg::Stop);
        let hwnd = control.hwnd.load(SeqCst);
        if hwnd == 0 {
            return;
        }
        overlay::fade(hwnd, 150);
        let shared = self.shared.clone();
        // The renderer normally fades out in about 35 ms. If it is late, the compositor hides it.
        let _ = std::thread::Builder::new().name("nimbus-stop".into()).spawn(move || {
            overlay::punctual();
            std::thread::sleep(Duration::from_millis(45));
            if shared.control.hwnd.load(SeqCst) == hwnd && shared.control.wanted.load(SeqCst) == 0 {
                overlay::fade(hwnd, 0);
            }
        });
    }

    /// Blocks on the network for a few seconds at most: call it away from the UI thread.
    pub fn places(&self, query: &str) -> Result<Vec<Place>, String> {
        let query = query.trim();
        if query.chars().count() < 2 || query.chars().count() > 80 {
            return Err("Escribe al menos dos letras".into());
        }
        let path = format!("/v1/search?name={}&count=8&language=es&format=json", world::percent_encode(query));
        world::parse_places(&(self.fetch)("geocoding-api.open-meteo.com", &path).map_err(|e| e.message)?)
    }

    pub fn shutdown(&self) {
        self.stop();
        let _ = self.tx.send(Msg::Shutdown);
        if let Some(h) = self.actor.lock().unwrap().take() {
            let _ = h.join();
        }
    }
}
impl Drop for Service {
    fn drop(&mut self) {
        self.shutdown();
    }
}

struct Playing {
    generation: u64,
    scene: Scene,
    source: Source,
    since: f64,
}

struct Actor {
    shared: Arc<Shared>,
    tx: SyncSender<Msg>,
    dir: PathBuf,
    settings: Settings,
    world: World,
    notify: Box<dyn Fn(&Status) + Send>,
    clock: Instant,
    planner: Planner,
    generation: u64,
    playing: Option<Playing>,
    jobs: Option<(SyncSender<Job>, std::thread::JoinHandle<()>)>,
    weather: Option<Snapshot>,
    weather_generation: u64,
    fetching: bool,
    fetch_at: f64,
    failures: u32,
    history_warned: bool,
}

/// A live scene is replaced now and then so its clock keeps sub-pixel precision.
const LIVE_RENEWAL_S: f64 = 1800.0;

impl Actor {
    fn now(&self) -> f64 {
        self.clock.elapsed().as_secs_f64()
    }
    fn status(&self, change: impl FnOnce(&mut Status)) {
        let copy = {
            let mut s = self.shared.status.lock().unwrap();
            change(&mut s);
            s.clone()
        };
        (self.notify)(&copy);
    }
    fn rest_state(&self) -> State {
        if self.settings.enabled { State::Idle } else { State::Disabled }
    }

    fn run(&mut self, rx: Receiver<Msg>) {
        self.planner.restart(&self.settings, 0.0);
        self.status(|_| {});
        loop {
            let wait = self.tick();
            match rx.recv_timeout(wait) {
                Ok(Msg::Shutdown) | Err(RecvTimeoutError::Disconnected) => break,
                Ok(m) => self.handle(m),
                Err(RecvTimeoutError::Timeout) => {}
            }
        }
        self.shared.control.wanted.store(0, SeqCst);
        if let Some((jobs, thread)) = self.jobs.take() {
            drop(jobs);
            // The player reports into this channel: keep draining so it can finish.
            while !thread.is_finished() {
                let _ = rx.recv_timeout(Duration::from_millis(10));
            }
        }
    }

    /// Runs whatever is due and returns how long nothing else will be.
    fn tick(&mut self) -> Duration {
        if !self.settings.enabled {
            return Duration::from_secs(3600);
        }
        let now = self.now();
        let mode = self.settings.mode;
        if self.settings.location.is_some() && mode != Mode::Manual && now >= self.fetch_at {
            self.fetch();
        }
        let quiet = self.settings.quiet_at((self.world.local_minute)());
        let blocked = || if quiet { Some("horario silencioso") } else { (self.world.blocked)(&self.settings) };
        let mut wait = (self.fetch_at - now).max(1.0);
        if let Some(p) = &self.playing {
            // The frame loop watches the desktop itself; quiet hours are ours.
            if quiet && p.source != Source::Manual {
                self.cancel("horario silencioso");
            } else if p.source == Source::Live && (now - p.since > LIVE_RENEWAL_S || self.current_scene().is_some_and(|(s, _)| s != p.scene)) {
                self.shared.control.retire.store(p.generation, SeqCst);
            }
            return Duration::from_secs_f64(wait.min(30.0));
        }
        let fresh = self.current_scene().is_some();
        let wants = mode == Mode::Live || self.planner.due.is_some() || (mode == Mode::Periodic && now >= self.planner.next);
        let reason = if wants { blocked() } else { None };
        let source = match mode {
            Mode::Live if reason.is_none() && fresh => Some(Source::Live),
            Mode::Live => None,
            // Without current data an automatic scene would be a lie, so it waits like any blocked event.
            _ => self.planner.poll(&self.settings, now, reason.is_none() && fresh),
        };
        if let Some(source) = source {
            let (scene, look) = self.current_scene().unwrap();
            self.start(scene, look, source, &PlayRequest::default());
            return Duration::from_secs(5);
        }
        let waiting = mode == Mode::Live || self.planner.due.is_some();
        let next = (mode == Mode::Periodic).then(|| (self.planner.next - now).max(0.0));
        if waiting {
            wait = wait.min(5.0);
        } else if let Some(n) = next {
            wait = wait.min(n.max(0.05));
        }
        let why = reason.or((waiting && !fresh).then_some("sin datos meteorológicos vigentes"));
        let state = if waiting { if mode == Mode::Live { State::Suspended } else { State::Pending } } else { State::Idle };
        let changed = {
            let s = self.shared.status.lock().unwrap();
            s.state != State::Faulted && (s.state != state || (waiting && s.reason.as_deref() != why))
        };
        if changed {
            self.status(|s| {
                s.state = state;
                if waiting {
                    s.reason = why.map(Into::into);
                }
            });
        }
        self.shared.status.lock().unwrap().next_in_s = next.map(|n| n as u64);
        // Capped, so a machine back from sleep catches up within a minute.
        Duration::from_secs_f64(wait.min(60.0))
    }

    /// The scene today's data supports, if the data is current.
    fn current_scene(&self) -> Option<(Scene, Look)> {
        let w = self.weather.as_ref()?;
        let now = utc();
        (!w.stale(now, self.settings.stale_minutes)).then(|| world::direct(w, now)).flatten()
    }

    fn start(&mut self, scene: Scene, look: Look, source: Source, r: &PlayRequest) -> u64 {
        self.generation += 1;
        let generation = self.generation;
        let s = &self.settings;
        let live = source == Source::Live;
        let seed = r.seed.unwrap_or(generation as u32 ^ utc() as u32);
        // Live stays all day behind the user's work: same scene, quieter.
        let intensity = r.intensity.unwrap_or(s.intensity) * if live { 0.6 } else { 1.0 };
        let mut plan = ScenePlan::new(scene, look, seed, r.duration_seconds.unwrap_or(s.duration_seconds) as f32, intensity);
        plan.endless = live;
        plan.reduced_motion = match s.reduced_motion {
            ReducedMotion::On => true,
            ReducedMotion::Off => false,
            ReducedMotion::System => overlay::system_reduces_motion(),
        };
        plan.flashes = s.flashes && !plan.reduced_motion;
        let job = Job { generation, plan, settings: s.clone() };
        self.playing = Some(Playing { generation, scene, source, since: self.now() });
        // The new generation replaces whatever is on screen; the frame loop notices on its next frame.
        self.shared.control.wanted.store(generation, SeqCst);
        self.status(|s| {
            (s.state, s.generation, s.scene, s.source) = (State::Preparing, generation, Some(scene), Some(source));
            (s.reason, s.error, s.stats) = (None, None, None);
        });
        if self.jobs.as_ref().is_none_or(|(_, t)| t.is_finished()) {
            self.jobs = Some(self.spawn_player());
        }
        if self.jobs.as_ref().unwrap().0.try_send(job).is_err() {
            self.playing = None;
            self.status(|s| (s.state, s.error) = (State::Faulted, Some("El dibujante no responde".into())));
        }
        generation
    }

    fn spawn_player(&mut self) -> (SyncSender<Job>, std::thread::JoinHandle<()>) {
        let (jobs, inbox) = sync_channel::<Job>(16);
        let (tx, shared) = (self.tx.clone(), self.shared.clone());
        let mut custom = self.world.play.take();
        let thread = std::thread::Builder::new().name("nimbus-player".into()).spawn(move || {
            let mut player = Player::default();
            let mut idle = Instant::now();
            loop {
                let job = match player.idle(idle) {
                    Some(left) => match inbox.recv_timeout(left) {
                        Ok(j) => j,
                        Err(RecvTimeoutError::Timeout) => continue,
                        Err(RecvTimeoutError::Disconnected) => return,
                    },
                    None => match inbox.recv() {
                        Ok(j) => j,
                        Err(_) => return,
                    },
                };
                let g = job.generation;
                let end = if shared.control.wanted.load(SeqCst) != g {
                    End::Stopped
                } else {
                    // Progress may be dropped under pressure; endings may not.
                    let mut report = |p| { let _ = tx.try_send(Msg::Player(g, p)); };
                    match &mut custom {
                        Some(f) => f(&job, &shared.control, &mut report),
                        None => player.play(&job, &shared.control, &mut report),
                    }
                };
                idle = Instant::now();
                if tx.send(Msg::Ended(g, end)).is_err() {
                    return;
                }
            }
        }).expect("thread");
        (jobs, thread)
    }

    fn cancel(&mut self, reason: &str) {
        self.shared.control.wanted.store(0, SeqCst);
        if self.playing.is_some() {
            self.status(|s| (s.state, s.reason) = (State::Fading, Some(reason.into())));
        }
    }

    fn handle(&mut self, m: Msg) {
        match m {
            Msg::Configure(next, reply) => { let _ = reply.send(self.configure(*next)); }
            Msg::Play(r, reply) => { let _ = reply.send(self.play(r)); }
            Msg::Stop => {
                self.planner.due = None;
                self.cancel("detenida");
                if self.settings.mode == Mode::Live && self.settings.enabled {
                    // Otherwise live mode would bring it straight back.
                    self.settings.mode = Mode::Manual;
                    let _ = self.save();
                }
            }
            Msg::Refresh => {
                if self.settings.location.is_some() && !self.fetching && self.now() >= self.refresh_at() {
                    self.fetch();
                }
            }
            Msg::ClearHistory(reply) => {
                self.shared.history.lock().unwrap().clear();
                let r = match std::fs::remove_file(self.dir.join("history.json")) {
                    Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(format!("No se pudo borrar el historial: {e}")),
                    _ => Ok(()),
                };
                let _ = reply.send(r);
            }
            Msg::Weather(g, r) if g == self.weather_generation => self.weather_arrived(r),
            Msg::Player(g, p) if self.playing.as_ref().is_some_and(|x| x.generation == g) && self.shared.control.wanted.load(SeqCst) == g => {
                self.status(|s| match p {
                    Progress::Recovering => s.state = State::Recovering,
                    Progress::Started => s.state = State::Playing,
                    Progress::Stats(x) => s.stats = Some(x),
                });
            }
            Msg::Ended(g, end) if self.playing.as_ref().is_some_and(|x| x.generation == g) => {
                self.playing = None;
                let rest = self.rest_state();
                self.status(|s| {
                    s.state = rest;
                    match end {
                        End::Finished => s.reason = Some("terminada".into()),
                        End::Stopped => s.reason = s.reason.take().or(Some("detenida".into())),
                        End::Context(why) => s.reason = Some(why.into()),
                        End::Failed(e) => (s.state, s.error) = (State::Faulted, Some(e)),
                    }
                });
                if self.shared.status.lock().unwrap().state == State::Faulted && self.settings.mode == Mode::Live {
                    self.settings.mode = Mode::Manual;
                    let _ = self.save();
                }
            }
            // Obsolete generations.
            _ => {}
        }
    }

    fn play(&mut self, r: PlayRequest) -> Result<u64, String> {
        if !self.settings.enabled {
            return Err("Activa Atmósfera para reproducir una escena".into());
        }
        let probe = Settings {
            layers: r.layers.unwrap_or(self.settings.layers),
            intensity: r.intensity.unwrap_or(self.settings.intensity),
            duration_seconds: r.duration_seconds.unwrap_or(self.settings.duration_seconds),
            ..Settings::default()
        };
        probe.validate()?;
        if let Some(why) = (self.world.blocked)(&self.settings) {
            return Err(format!("Ahora no se puede mostrar: {why}"));
        }
        let (scene, look) = match r.scene {
            Some(s) => (s, Look::of(s, &probe.layers)),
            None => self.current_scene().ok_or("No hay datos meteorológicos vigentes para tu ubicación")?,
        };
        self.planner.due = None;
        Ok(self.start(scene, look, Source::Manual, &r))
    }

    fn save(&self) -> Result<(), String> {
        write_atomic(&self.dir.join("settings.json"), &serde_json::to_vec_pretty(&self.settings).map_err(|e| e.to_string())?)?;
        *self.shared.settings.lock().unwrap() = self.settings.clone();
        Ok(())
    }

    fn configure(&mut self, next: Settings) -> Result<(), String> {
        next.validate()?;
        let old = std::mem::replace(&mut self.settings, next);
        if let Err(e) = self.save() {
            self.settings = old;
            return Err(e);
        }
        let now = self.now();
        let s = &self.settings;
        if s.location != old.location {
            // Whatever is in flight belongs to the previous place.
            self.weather_generation += 1;
            (self.weather, self.fetching, self.failures, self.fetch_at) = (None, false, 0, now);
            self.planner = Planner::default();
            self.planner.restart(s, now);
            self.status(|s| (s.weather, s.weather_scene, s.weather_error, s.fetching, s.weather_stale) = (None, None, None, false, false));
        } else if (s.enabled, s.mode, s.interval_minutes) != (old.enabled, old.mode, old.interval_minutes) {
            self.planner.restart(s, now);
        }
        let s = &self.settings;
        if !s.history_opt_in && old.history_opt_in {
            self.shared.history.lock().unwrap().clear();
            let _ = std::fs::remove_file(self.dir.join("history.json"));
        }
        // Consent and "off" apply to what is on screen, not to the next scene.
        let live_left = self.playing.as_ref().is_some_and(|p| p.source == Source::Live) && s.mode != Mode::Live;
        if !s.enabled || live_left || (old.capture_desktop && !s.capture_desktop) {
            self.cancel(if s.enabled { "configuración cambiada" } else { "desactivada" });
        }
        let (idle, rest) = (self.playing.is_none(), self.rest_state());
        self.status(|s| if idle { (s.state, s.reason, s.error, s.next_in_s) = (rest, None, None, None) });
        Ok(())
    }

    // -- weather

    /// Earliest manual refresh: a minute after a good answer, or whatever the server asked for after a bad one.
    fn refresh_at(&self) -> f64 {
        if self.failures > 0 { self.fetch_at } else { self.fetch_at - self.settings.fetch_minutes as f64 * 60.0 + 60.0 }
    }

    fn fetch(&mut self) {
        let now = self.now();
        // Also the guard against a second request while one is in flight.
        self.fetch_at = now + self.settings.fetch_minutes as f64 * 60.0;
        let Some(place) = self.settings.location.clone().filter(|_| !self.fetching) else { return };
        self.fetching = true;
        let (tx, fetch, g) = (self.tx.clone(), self.world.fetch.clone(), self.weather_generation);
        self.status(|s| s.fetching = true);
        let _ = std::thread::Builder::new().name("nimbus-weather".into()).spawn(move || {
            let r = fetch("api.open-meteo.com", &world::forecast_path(place.lat, place.lon))
                .and_then(|b| world::parse_forecast(&b, utc()).map_err(|message| HttpError { message, retry_after_s: None }));
            let _ = tx.send(Msg::Weather(g, r));
        });
    }

    fn weather_arrived(&mut self, r: Result<Snapshot, HttpError>) {
        self.fetching = false;
        let now = self.now();
        match r {
            Ok(w) => {
                self.failures = 0;
                let stale = w.stale(utc(), self.settings.stale_minutes);
                self.weather = Some(w.clone());
                let scene = self.current_scene().map(|(s, _)| s);
                if let Some(scene) = scene {
                    self.planner.weather(&self.settings, scene, now);
                }
                self.remember(&w);
                self.status(|s| (s.weather, s.weather_scene, s.weather_stale, s.weather_error, s.fetching) = (Some(w), scene, stale, None, false));
            }
            Err(e) => {
                self.failures = (self.failures + 1).min(8);
                let backoff = (60u64 << (self.failures - 1)).min(3600) as f64 * (1.0 + (utc() % 20) as f64 / 100.0);
                self.fetch_at = now + backoff.max(e.retry_after_s.unwrap_or(0).min(86_400) as f64);
                let stale = self.weather.as_ref().is_some_and(|w| w.stale(utc(), self.settings.stale_minutes));
                self.status(|s| (s.weather_error, s.weather_stale, s.fetching) = (Some(e.message), stale, false));
            }
        }
    }

    fn remember(&mut self, w: &Snapshot) {
        if !self.settings.history_opt_in {
            return;
        }
        let bytes = {
            let mut h = self.shared.history.lock().unwrap();
            let oldest = utc() - self.settings.history_days as i64 * 86_400;
            h.retain(|e| e.at_utc >= oldest && e.at_utc != w.valid_at_utc);
            h.push(HistoryEntry {
                at_utc: w.valid_at_utc, place: self.settings.location.as_ref().map_or(String::new(), |l| l.name.clone()),
                temperature_c: w.temperature_c, humidity_pct: w.humidity_pct, wind_ms: w.wind_ms, precipitation_mm: w.precipitation_mm,
                weather_code: w.weather_code,
            });
            serde_json::to_vec(&*h).unwrap_or_default()
        };
        if let Err(e) = write_atomic(&self.dir.join("history.json"), &bytes) {
            if !std::mem::replace(&mut self.history_warned, true) {
                self.status(|s| s.error = Some(e));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::domain::Location;
    use std::sync::atomic::{AtomicU32, AtomicUsize};

    const MIN: f64 = 60.0;

    #[test]
    fn missed_intervals_collapse_into_one_event() {
        let s = Settings { enabled: true, ..Default::default() };
        let mut p = Planner::default();
        p.restart(&s, 0.0);
        assert_eq!(p.poll(&s, 59.0 * MIN, true), None);
        // The machine slept for nine hours.
        assert_eq!(p.poll(&s, 600.0 * MIN, true), Some(Source::Schedule));
        assert_eq!(p.poll(&s, 601.0 * MIN, true), None);
        assert_eq!(p.poll(&s, 660.0 * MIN, true), Some(Source::Schedule));
    }

    #[test]
    fn blocked_events_wait_then_expire() {
        let s = Settings { enabled: true, ..Default::default() };
        let mut p = Planner::default();
        p.restart(&s, 0.0);
        assert_eq!(p.poll(&s, 60.0 * MIN, false), None);
        assert_eq!(p.poll(&s, 65.0 * MIN, true), Some(Source::Schedule), "still fresh");
        assert_eq!(p.poll(&s, 120.0 * MIN, false), None);
        assert_eq!(p.poll(&s, 131.0 * MIN, true), None, "expired instead of interrupting late");
    }

    #[test]
    fn changes_are_confirmed_and_cooled_down() {
        let s = Settings { enabled: true, mode: Mode::Reactive, ..Default::default() };
        let mut p = Planner::default();
        p.weather(&s, Scene::Sun, 0.0);
        p.weather(&s, Scene::Cloud, 15.0 * MIN);
        assert_eq!(p.poll(&s, 15.0 * MIN, true), None, "one reading is not a change");
        p.weather(&s, Scene::Cloud, 30.0 * MIN);
        assert_eq!(p.poll(&s, 30.0 * MIN, true), Some(Source::Change));
        p.weather(&s, Scene::Rain, 35.0 * MIN);
        assert_eq!(p.poll(&s, 35.0 * MIN, true), None, "cooldown");
        p.weather(&s, Scene::Cloud, 60.0 * MIN);
        assert_eq!(p.poll(&s, 60.0 * MIN, true), Some(Source::Change), "rain stopping is relevant at once");
    }

    fn body(code: i64, at: i64) -> Vec<u8> {
        format!(r#"{{"latitude":18.5,"longitude":-69.9,"timezone":"America/Santo_Domingo","utc_offset_seconds":-14400,
            "current":{{"time":{at},"interval":900,"temperature_2m":28.0,"weather_code":{code},"cloud_cover":95,"is_day":1,"precipitation":0.4}}}}"#).into_bytes()
    }
    fn city() -> Option<Location> {
        Some(Location { name: "Santo Domingo".into(), country: "RD".into(), lat: 18.48, lon: -69.93, timezone: "America/Santo_Domingo".into() })
    }
    fn dir(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("nimbus-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        d
    }
    fn until(what: &str, f: impl Fn() -> bool) {
        let t = Instant::now();
        while !f() {
            assert!(t.elapsed() < Duration::from_secs(5), "timed out: {what}");
            std::thread::sleep(Duration::from_millis(5));
        }
    }
    /// A renderer without a screen that notices when two scenes overlap.
    fn fake(overlaps: Arc<AtomicU32>) -> PlayFn {
        let active = Arc::new(AtomicU32::new(0));
        Box::new(move |job, control, report| {
            overlaps.fetch_add(active.fetch_add(1, SeqCst), SeqCst);
            report(Progress::Started);
            let end = loop {
                if control.wanted.load(SeqCst) != job.generation { break End::Stopped; }
                if control.retire.load(SeqCst) == job.generation { break End::Finished; }
                std::thread::sleep(Duration::from_millis(1));
            };
            active.fetch_sub(1, SeqCst);
            end
        })
    }
    fn service(d: &Path, fetch: Fetch, overlaps: &Arc<AtomicU32>) -> Service {
        let world = World { fetch, blocked: Box::new(|_| None), play: Some(fake(overlaps.clone())), local_minute: Box::new(|| 720) };
        Service::start(d.into(), world, Box::new(|_| {}))
    }
    fn offline() -> Fetch {
        Arc::new(|_, _| Err(HttpError { message: "sin red".into(), retry_after_s: Some(120) }))
    }
    fn scene(s: Scene) -> PlayRequest {
        PlayRequest { scene: Some(s), ..Default::default() }
    }

    #[test]
    fn starts_and_stops_a_hundred_times_without_overlap_or_leftovers() {
        let (d, overlaps) = (dir("cycle"), Arc::new(AtomicU32::new(0)));
        let s = service(&d, offline(), &overlaps);
        assert!(s.play(scene(Scene::Rain)).is_err(), "off by default");
        s.configure(Settings { enabled: true, mode: Mode::Manual, ..Default::default() }).unwrap();
        for i in 0..100u64 {
            let g = s.play(scene(Scene::ALL[i as usize % 20])).unwrap();
            assert_eq!(g, i + 1);
            if i % 3 == 0 { until("playing", || s.status().state == State::Playing); }
            if i % 2 == 0 { s.stop(); s.stop(); }
        }
        s.stop();
        until("idle", || s.status().state == State::Idle);
        assert_eq!(overlaps.load(SeqCst), 0);
        s.play(scene(Scene::Fog)).unwrap();
        until("playing", || s.status().state == State::Playing);
        s.configure(Settings::default()).unwrap();
        until("disabled", || s.status().state == State::Disabled);
        drop(s);
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn live_mode_uses_one_request_and_only_current_data() {
        let (d, overlaps) = (dir("live"), Arc::new(AtomicU32::new(0)));
        let calls = Arc::new(AtomicUsize::new(0));
        let c = calls.clone();
        let fetch: Fetch = Arc::new(move |host, path| {
            assert!(host == "api.open-meteo.com" && path.contains("latitude=18.48"));
            // First answer is two hours old.
            let age = if c.fetch_add(1, SeqCst) == 0 { 7200 } else { 0 };
            Ok(body(61, utc() - age))
        });
        let s = service(&d, fetch, &overlaps);
        let settings = Settings { enabled: true, mode: Mode::Live, location: city(), history_opt_in: true, ..Default::default() };
        s.configure(settings.clone()).unwrap();
        until("weather", || s.status().weather.is_some());
        for _ in 0..5 { s.refresh(); }
        until("suspended", || s.status().state == State::Suspended);
        let st = s.status();
        assert!(st.weather_stale && st.weather_scene.is_none());
        assert_eq!(st.reason.as_deref(), Some("sin datos meteorológicos vigentes"));
        assert!(s.play(PlayRequest::default()).is_err());
        assert_eq!(calls.load(SeqCst), 1, "refresh is rate limited");
        // Another place: the old answer is dropped and a current one plays.
        s.configure(Settings { location: city().map(|l| Location { name: "Otra".into(), ..l }), ..settings }).unwrap();
        until("live", || s.status().state == State::Playing);
        assert_eq!((s.status().source, s.history().len()), (Some(Source::Live), 2));
        s.stop();
        until("stopped", || s.status().state == State::Idle);
        assert_eq!(s.settings().mode, Mode::Manual, "stop means stop");
        s.clear_history().unwrap();
        assert!(s.history().is_empty() && !d.join("history.json").exists());
        drop(s);
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn network_errors_are_reported_and_back_off() {
        let (d, overlaps) = (dir("net"), Arc::new(AtomicU32::new(0)));
        let calls = Arc::new(AtomicUsize::new(0));
        let c = calls.clone();
        let s = service(&d, Arc::new(move |_, _| {
            c.fetch_add(1, SeqCst);
            Err(HttpError { message: "El servicio meteorológico respondió 429".into(), retry_after_s: Some(600) })
        }), &overlaps);
        s.configure(Settings { enabled: true, location: city(), ..Default::default() }).unwrap();
        until("error", || s.status().weather_error.is_some());
        s.refresh();
        std::thread::sleep(Duration::from_millis(60));
        assert_eq!(calls.load(SeqCst), 1);
        assert!(s.status().weather.is_none());
        s.play(scene(Scene::Snow)).unwrap();
        until("manual works offline", || s.status().state == State::Playing);
        drop(s);
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn settings_survive_a_restart_and_corruption_is_set_aside() {
        let (d, overlaps) = (dir("disk"), Arc::new(AtomicU32::new(0)));
        let s = service(&d, offline(), &overlaps);
        s.configure(Settings { enabled: true, mode: Mode::Manual, intensity: 0.4, ..Default::default() }).unwrap();
        assert!(s.configure(Settings { intensity: 9.0, ..Default::default() }).is_err());
        drop(s);
        let s = service(&d, offline(), &overlaps);
        assert_eq!(s.settings().intensity, 0.4);
        drop(s);
        std::fs::write(d.join("settings.json"), b"{\"schema_version\":2,\"enabled\":true}").unwrap();
        let s = service(&d, offline(), &overlaps);
        assert!(!s.settings().enabled && s.status().error.is_some());
        assert!(std::fs::read_dir(&d).unwrap().flatten().any(|f| f.file_name().to_string_lossy().contains("invalid")));
        drop(s);
        let _ = std::fs::remove_dir_all(d);
    }
}
