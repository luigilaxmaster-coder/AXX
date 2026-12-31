//! Plays one scene on the desktop: owns the window, the GPU and the frame loop.
use crate::domain::{MonitorPolicy, Quality, ScenePlan, Settings};
use crate::overlay::{self, Overlay};
use crate::render::{Canvas, Desktop, Governor, Gpu};
use crate::stage::Stage;
use serde::Serialize;
use std::sync::atomic::{AtomicIsize, AtomicU64, Ordering::SeqCst};
use std::time::{Duration, Instant};

/// Lock-free side of cancellation: anyone may write, the frame loop reads every frame.
#[derive(Default)]
pub struct Control {
    /// Generation allowed on screen. Any other value takes the running scene off.
    pub wanted: AtomicU64,
    /// Generation asked to leave with its own ending, for live replacement.
    pub retire: AtomicU64,
    /// Overlay window while one exists.
    pub hwnd: AtomicIsize,
}

#[derive(Clone)]
pub struct Job {
    pub generation: u64,
    pub plan: ScenePlan,
    pub settings: Settings,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize)]
pub struct Stats {
    pub phase: &'static str,
    pub tier: &'static str,
    pub adapter: String,
    pub refraction: bool,
    pub seconds: f32,
    pub frames: u32,
    /// Interval between consecutive frame starts, each released by the compositor.
    pub p50_ms: f32,
    pub p95_ms: f32,
    pub p99_ms: f32,
    pub late: u32,
    /// Refreshes that repeated the previous frame, counted by DXGI. `None` when it does not report.
    pub repeated: Option<u32>,
    pub gpu_ms: f32,
    pub cpu_ms: f32,
    pub memory_mib: usize,
    pub drops: usize,
}

#[derive(Debug, Clone, PartialEq)]
pub enum End {
    Finished,
    Stopped,
    /// The desktop no longer allows it.
    Context(&'static str),
    Failed(String),
}

#[derive(Debug, Clone, PartialEq)]
pub enum Progress {
    Recovering,
    Started,
    Stats(Stats),
}

/// How long the GPU device outlives a scene, so consecutive scenes start instantly.
const WARM: Duration = Duration::from_secs(60);
const EDGE_REFRESH: f32 = 1.0 / 15.0;

#[derive(Default)]
pub struct Player {
    gpu: Option<Gpu>,
}

impl Player {
    /// Releases the device after it has been idle for a while. Returns how long the caller may sleep.
    pub fn idle(&mut self, since: Instant) -> Option<Duration> {
        self.gpu.as_ref()?;
        let left = WARM.checked_sub(since.elapsed()).filter(|d| !d.is_zero());
        if left.is_none() {
            self.gpu = None;
        }
        left
    }

    pub fn play(&mut self, job: &Job, control: &Control, report: &mut dyn FnMut(Progress)) -> End {
        overlay::physical_pixels();
        overlay::punctual();
        let mut clock = 0.0;
        for attempt in 0..3 {
            if attempt > 0 {
                report(Progress::Recovering);
                std::thread::sleep(Duration::from_millis(250 * attempt));
            }
            let result = self.session(job, control, &mut clock, report);
            control.hwnd.store(0, SeqCst);
            match result {
                Ok(end) => return end,
                Err(e) if control.wanted.load(SeqCst) != job.generation => {
                    let _ = e;
                    return End::Stopped;
                }
                Err(e) => {
                    self.gpu = None;
                    if attempt == 2 {
                        return End::Failed(format!("No se pudo dibujar la atmósfera: {}", e.message()));
                    }
                }
            }
        }
        unreachable!()
    }

    fn session(&mut self, job: &Job, control: &Control, clock: &mut f32, report: &mut dyn FnMut(Progress)) -> windows::core::Result<End> {
        let s = &job.settings;
        let live = || control.wanted.load(SeqCst) == job.generation;
        if self.gpu.as_ref().is_none_or(Gpu::lost) {
            self.gpu = None;
            self.gpu = Some(Gpu::new()?);
        }
        let gpu = self.gpu.as_ref().unwrap();
        let mut governor = Governor::new(s.quality, overlay::on_battery() && s.quality != Quality::High);
        let mut stats = Window::default();
        let mut total = 0;
        'surface: loop {
            let Some(area) = overlay::target_area(s.monitor_policy) else { return Ok(End::Context("sin pantalla")) };
            let window = Overlay::new(area)?;
            let hwnd = window.hwnd.0 as isize;
            let refresh = overlay::refresh_ms(area);
            let mut stage = Stage::new(job.plan.clone(), area.w, area.h);
            stage.t = *clock;
            let look = job.plan.look;
            // Refraction needs the user's opt-in, one monitor, and an overlay that cannot see itself.
            let mut desktop = (s.capture_desktop && look.glass > 0.0 && s.monitor_policy != MonitorPolicy::All && window.exclude_from_capture())
                .then(|| Desktop::new(gpu, overlay::monitor(s.monitor_policy)).ok())
                .flatten();
            let mut canvas = Canvas::window(gpu, window.hwnd, area.w, area.h)?;
            if !live() {
                return Ok(End::Stopped);
            }
            control.hwnd.store(hwnd, SeqCst);
            window.show();
            report(Progress::Started);

            let edges_matter = s.geometry_interaction && look.rain + look.snow > 0.0;
            let (mut edges, mut edges_at) = (Vec::new(), f32::MIN);
            let started = Instant::now();
            // Simulated milliseconds since `started`: whole refreshes, so motion is even although
            // wake-ups are not, and errors never accumulate.
            let mut simulated = 0.0f32;
            let mut previous = started;
            let mut second = started;
            let mut shown = None;
            loop {
                canvas.wait();
                let now = Instant::now();
                if !live() {
                    // `stop` already dimmed the window: two more composed frames, then gone.
                    for alpha in [70u8, 0] {
                        overlay::fade(hwnd, alpha);
                        if alpha > 0 {
                            std::thread::sleep(Duration::from_millis(16));
                        }
                    }
                    return Ok(End::Stopped);
                }
                if overlay::pump() && overlay::target_area(s.monitor_policy) != Some(area) {
                    control.hwnd.store(0, SeqCst);
                    continue 'surface;
                }
                let interval = (now - previous).as_secs_f32() * 1000.0;
                previous = now;
                let tier = governor.current();
                let step = refresh * tier.interval as f32;
                let behind = (now - started).as_secs_f32() * 1000.0 - simulated;
                let ticks = (behind / step).round().max(1.0);
                // A stall is skipped, not replayed.
                simulated += ticks * step;
                let dt = (ticks * step / 1000.0).min(0.1);
                if edges_matter && stage.t - edges_at >= EDGE_REFRESH {
                    edges = overlay::window_edges(area);
                    edges_at = stage.t;
                }
                if control.retire.load(SeqCst) == job.generation && stage.plan.until.is_none() {
                    stage.plan.until = Some(stage.t + 6.0);
                }
                stage.advance(dt, &edges);
                *clock = stage.t;
                let view = desktop.as_mut().and_then(|d| d.latest(gpu)).cloned();
                canvas.draw(gpu, &stage, &tier, view.as_ref())?;
                let busy = now.elapsed().as_secs_f32() * 1000.0;
                canvas.present(tier.interval)?;
                if total > 0 {
                    stats.add(interval, busy, step);
                    governor.observe(interval, canvas.gpu_ms, refresh);
                }
                total += 1;
                if stage.finished() {
                    return Ok(End::Finished);
                }
                if second.elapsed() >= Duration::from_secs(1) {
                    second = Instant::now();
                    let count = canvas.displayed();
                    shown = shown.or(count);
                    let repeated = count.zip(shown).filter(|_| tier.interval == 1)
                        .map(|((p, r), (p0, r0))| (r - r0).saturating_sub(p - p0));
                    report(Progress::Stats(Stats {
                        phase: stage.plan.phase(stage.t), tier: tier.name, adapter: gpu.adapter.clone(), refraction: view.is_some(), repeated,
                        seconds: stage.t, frames: total, gpu_ms: canvas.gpu_ms, memory_mib: canvas.memory() >> 20,
                        drops: stage.water.as_ref().map_or(0, |w| w.drops().len()), ..stats.summary()
                    }));
                    if let Some(reason) = overlay::blocked(s) {
                        overlay::fade(hwnd, 0);
                        return Ok(End::Context(reason));
                    }
                }
            }
        }
    }
}

/// Frame intervals of the last ten seconds or so.
#[derive(Default)]
struct Window {
    intervals: std::collections::VecDeque<f32>,
    cpu: f32,
    late: u32,
}
impl Window {
    fn add(&mut self, interval: f32, cpu: f32, step: f32) {
        self.intervals.push_back(interval);
        if self.intervals.len() > 600 {
            self.intervals.pop_front();
        }
        self.late += (interval > step * 1.5) as u32;
        self.cpu += (cpu - self.cpu) * if self.cpu == 0.0 { 1.0 } else { 0.05 };
    }
    fn summary(&self) -> Stats {
        let mut v: Vec<f32> = self.intervals.iter().copied().collect();
        v.sort_by(f32::total_cmp);
        let p = |q: usize| v.get((v.len() * q).div_ceil(100).max(1) - 1).copied().unwrap_or(0.0);
        Stats { p50_ms: p(50), p95_ms: p(95), p99_ms: p(99), late: self.late, cpu_ms: self.cpu, ..Default::default() }
    }
}
