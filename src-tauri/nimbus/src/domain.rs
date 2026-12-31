//! Settings, scene catalogue and timeline. No I/O and no GPU.
use serde::{Deserialize, Serialize};

pub const SCHEMA: u32 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Scene {
    Sun, Cloud, Rain, Storm, Fog, Wind, Night, Snow, Sunset, Dawn, Vortex, Drizzle,
    Sunshower, Goldstorm, Midrain, Aurora, Ocean, Dust, Stars, Custom,
}

impl Scene {
    pub const ALL: [Scene; 20] = {
        use Scene::*;
        [Sun, Cloud, Rain, Storm, Fog, Wind, Night, Snow, Sunset, Dawn, Vortex, Drizzle,
         Sunshower, Goldstorm, Midrain, Aurora, Ocean, Dust, Stars, Custom]
    };
    pub fn id(self) -> String {
        format!("{self:?}").to_lowercase()
    }
    pub fn parse(id: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|s| s.id() == id)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Layers {
    pub cloud: f32,
    pub rain: f32,
    pub wind: f32,
    pub fog: f32,
    pub light: f32,
    pub particle: f32,
}
impl Default for Layers {
    fn default() -> Self {
        Self { cloud: 1.0, rain: 1.0, wind: 0.42, fog: 0.0, light: 0.0, particle: 1.0 }
    }
}
impl Layers {
    fn valid(&self) -> bool {
        [self.cloud, self.rain, self.wind, self.fog, self.light, self.particle]
            .iter()
            .all(|v| v.is_finite() && (0.0..=1.0).contains(v))
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Preset {
    pub name: String,
    pub layers: Layers,
    pub intensity: f32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Location {
    pub name: String,
    #[serde(default)]
    pub country: String,
    pub lat: f64,
    pub lon: f64,
    pub timezone: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    /// Only plays what the user asks for.
    Manual,
    /// Every `interval_minutes`, plus confirmed weather changes when `change_trigger` is on.
    Periodic,
    /// Only on confirmed weather changes.
    Reactive,
    /// Continuous, low density, replaced as the weather changes.
    Live,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Quality {
    Auto,
    Eco,
    Balanced,
    High,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MonitorPolicy {
    Active,
    Primary,
    All,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ReducedMotion {
    System,
    On,
    Off,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Settings {
    pub schema_version: u32,
    pub enabled: bool,
    pub mode: Mode,
    pub interval_minutes: u32,
    pub duration_seconds: u32,
    pub fetch_minutes: u32,
    pub stale_minutes: u32,
    pub change_trigger: bool,
    pub change_cooldown_minutes: u32,
    pub pending_ttl_minutes: u32,
    pub intensity: f32,
    pub quality: Quality,
    pub monitor_policy: MonitorPolicy,
    pub location: Option<Location>,
    pub capture_desktop: bool,
    pub audio: bool,
    pub voice: bool,
    pub reduced_motion: ReducedMotion,
    pub flashes: bool,
    pub geometry_interaction: bool,
    pub history_opt_in: bool,
    pub history_days: u32,
    pub suspend_fullscreen: bool,
    pub suspend_locked: bool,
    pub suspend_focus: bool,
    pub suspend_battery_low: bool,
    /// Local wall-clock minutes `[start, end)`, may wrap midnight.
    pub quiet_hours: Option<(u32, u32)>,
    pub quiet_apps: Vec<String>,
    pub layers: Layers,
    pub presets: Vec<Preset>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            schema_version: SCHEMA,
            enabled: false,
            mode: Mode::Periodic,
            interval_minutes: 60,
            duration_seconds: 22,
            fetch_minutes: 15,
            stale_minutes: 45,
            change_trigger: true,
            change_cooldown_minutes: 10,
            pending_ttl_minutes: 10,
            intensity: 0.75,
            quality: Quality::Auto,
            monitor_policy: MonitorPolicy::Active,
            location: None,
            capture_desktop: false,
            audio: false,
            voice: false,
            reduced_motion: ReducedMotion::System,
            flashes: false,
            geometry_interaction: true,
            history_opt_in: false,
            history_days: 7,
            suspend_fullscreen: true,
            suspend_locked: true,
            suspend_focus: true,
            suspend_battery_low: true,
            quiet_hours: None,
            quiet_apps: Vec::new(),
            layers: Layers::default(),
            presets: Vec::new(),
        }
    }
}

impl Settings {
    pub fn validate(&self) -> Result<(), String> {
        let range = |name: &str, v: u32, lo: u32, hi: u32| {
            (lo..=hi).contains(&v).then_some(()).ok_or(format!("{name} debe estar entre {lo} y {hi}"))
        };
        if self.schema_version != SCHEMA {
            return Err(format!("schema_version {} no compatible", self.schema_version));
        }
        range("interval_minutes", self.interval_minutes, 1, 1440)?;
        range("duration_seconds", self.duration_seconds, 5, 120)?;
        range("fetch_minutes", self.fetch_minutes, 15, 1440)?;
        range("stale_minutes", self.stale_minutes, 15, 1440)?;
        range("change_cooldown_minutes", self.change_cooldown_minutes, 1, 1440)?;
        range("pending_ttl_minutes", self.pending_ttl_minutes, 1, 120)?;
        range("history_days", self.history_days, 1, 30)?;
        if !(self.intensity.is_finite() && (0.1..=1.0).contains(&self.intensity)) {
            return Err("intensity debe estar entre 0.1 y 1".into());
        }
        if !self.layers.valid() {
            return Err("Cada capa debe estar entre 0 y 1".into());
        }
        if let Some((a, b)) = self.quiet_hours {
            if a >= 1440 || b >= 1440 || a == b {
                return Err("Horario silencioso no válido".into());
            }
        }
        if self.quiet_apps.len() > 64 || self.quiet_apps.iter().any(|a| a.trim().is_empty() || a.len() > 128) {
            return Err("Lista de aplicaciones no válida".into());
        }
        if self.presets.len() > 40
            || self.presets.iter().any(|p| {
                p.name.trim().is_empty() || p.name.chars().count() > 60 || !p.layers.valid()
                    || !p.intensity.is_finite() || !(0.1..=1.0).contains(&p.intensity)
            })
        {
            return Err("Preset no válido".into());
        }
        if let Some(l) = &self.location {
            if !valid_coordinates(l.lat, l.lon) || l.name.trim().is_empty() || l.name.len() > 200
                || l.country.len() > 200 || l.timezone.len() > 64
            {
                return Err("Ubicación no válida".into());
            }
        }
        Ok(())
    }

    pub fn quiet_at(&self, minute: u32) -> bool {
        match self.quiet_hours {
            Some((a, b)) if a < b => (a..b).contains(&minute),
            Some((a, b)) => minute >= a || minute < b,
            None => false,
        }
    }
}

pub fn valid_coordinates(lat: f64, lon: f64) -> bool {
    lat.is_finite() && lon.is_finite() && lat.abs() <= 90.0 && lon.abs() <= 180.0
}

/// What the renderer draws. Weights are 0..=1; positions are fractions of the surface.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Look {
    pub cloud: f32,
    /// 0 = white fair-weather cloud, 1 = cumulonimbus.
    pub cloud_dark: f32,
    /// How far clouds hang down, as a fraction of the height.
    pub cloud_reach: f32,
    pub fog: f32,
    pub rain: f32,
    /// Water adhering to the virtual glass.
    pub glass: f32,
    /// 0 = drizzle, 1 = heavy drops.
    pub drop_size: f32,
    pub snow: f32,
    pub leaves: f32,
    pub dust: f32,
    pub sun: f32,
    pub moon: f32,
    pub stars: f32,
    pub aurora: f32,
    pub ocean: f32,
    pub vortex: f32,
    pub lightning: f32,
    /// Soft darkening of the upper sky, so night reads on a white desktop.
    pub veil: f32,
    pub rainbow: f32,
    /// Signed, -1..=1. Positive blows to the right.
    pub wind: f32,
    pub sun_pos: [f32; 2],
    pub sun_color: [f32; 3],
    /// Direct light on clouds and water.
    pub key: [f32; 3],
    pub ambient: [f32; 3],
    /// Phase of the moon, 0 = new, 0.5 = full.
    pub moon_phase: f32,
}

const DAY_KEY: [f32; 3] = [1.0, 0.985, 0.95];
const DAY_AMB: [f32; 3] = [0.50, 0.55, 0.63];
const NIGHT_KEY: [f32; 3] = [0.50, 0.58, 0.76];
const NIGHT_AMB: [f32; 3] = [0.19, 0.235, 0.345];

impl Look {
    const NONE: Look = Look {
        cloud: 0.0, cloud_dark: 0.2, cloud_reach: 0.26, fog: 0.0, rain: 0.0, glass: 0.0, drop_size: 0.6,
        snow: 0.0, leaves: 0.0, dust: 0.0, sun: 0.0, moon: 0.0, stars: 0.0, aurora: 0.0, ocean: 0.0,
        vortex: 0.0, lightning: 0.0, veil: 0.0, rainbow: 0.0, wind: 0.18, sun_pos: [0.80, 0.17],
        sun_color: [1.0, 0.86, 0.56], key: DAY_KEY, ambient: DAY_AMB, moon_phase: 0.36,
    };

    pub fn of(scene: Scene, layers: &Layers) -> Look {
        let n = Self::NONE;
        let night = Look { key: NIGHT_KEY, ambient: NIGHT_AMB, veil: 0.55, ..n };
        match scene {
            Scene::Sun => Look { sun: 1.0, cloud: 0.42, cloud_dark: 0.0, cloud_reach: 0.17, dust: 0.0, ..n },
            Scene::Cloud => Look { cloud: 1.0, cloud_dark: 0.30, cloud_reach: 0.34, ..n },
            Scene::Rain => Look { cloud: 0.95, cloud_dark: 0.55, cloud_reach: 0.27, rain: 0.75, glass: 0.85, wind: 0.24, ..n },
            Scene::Storm => Look {
                cloud: 1.0, cloud_dark: 0.95, cloud_reach: 0.38, rain: 1.0, glass: 1.0, drop_size: 0.9,
                lightning: 1.0, wind: 0.62, key: [0.86, 0.90, 0.98], ambient: [0.40, 0.45, 0.54], ..n
            },
            Scene::Fog => Look { fog: 1.0, wind: 0.12, ..n },
            Scene::Wind => Look { leaves: 1.0, fog: 0.12, wind: 0.85, ..n },
            Scene::Night => Look { moon: 1.0, stars: 0.85, cloud: 0.42, cloud_dark: 0.25, cloud_reach: 0.20, ..night },
            Scene::Snow => Look {
                snow: 1.0, cloud: 0.75, cloud_dark: 0.16, cloud_reach: 0.20, wind: 0.14,
                ambient: [0.60, 0.65, 0.73], ..n
            },
            Scene::Sunset => Look {
                sun: 1.0, cloud: 0.72, cloud_dark: 0.35, cloud_reach: 0.27, sun_pos: [0.76, 0.74],
                sun_color: [1.0, 0.50, 0.20], key: [1.0, 0.52, 0.27], ambient: [0.40, 0.33, 0.46], ..n
            },
            Scene::Dawn => Look {
                sun: 0.85, cloud: 0.55, cloud_dark: 0.08, cloud_reach: 0.21, fog: 0.20, sun_pos: [0.20, 0.72],
                sun_color: [1.0, 0.76, 0.62], key: [0.98, 0.77, 0.70], ambient: [0.52, 0.53, 0.66], wind: 0.08, ..n
            },
            Scene::Vortex => Look {
                vortex: 1.0, cloud: 1.0, cloud_dark: 0.85, cloud_reach: 0.30, dust: 0.12, wind: 0.45,
                key: [0.90, 0.92, 0.95], ambient: [0.42, 0.45, 0.51], ..n
            },
            Scene::Drizzle => Look {
                cloud: 0.75, cloud_dark: 0.32, cloud_reach: 0.19, rain: 0.34, glass: 0.55, drop_size: 0.12,
                fog: 0.22, wind: 0.08, ..n
            },
            Scene::Sunshower => Look {
                sun: 0.9, cloud: 0.62, cloud_dark: 0.18, cloud_reach: 0.21, rain: 0.62, glass: 0.75,
                rainbow: 1.0, key: [1.0, 0.92, 0.74], ..n
            },
            Scene::Goldstorm => Look {
                sun: 0.72, cloud: 1.0, cloud_dark: 0.88, cloud_reach: 0.36, rain: 0.85, glass: 0.9, drop_size: 0.8,
                lightning: 0.7, wind: 0.42, sun_pos: [0.87, 0.60], sun_color: [1.0, 0.58, 0.24],
                key: [1.0, 0.60, 0.29], ambient: [0.27, 0.30, 0.42], ..n
            },
            Scene::Midrain => Look {
                moon: 0.8, stars: 0.12, cloud: 0.95, cloud_dark: 0.5, cloud_reach: 0.29, rain: 0.70, glass: 0.9, ..night
            },
            Scene::Aurora => Look { aurora: 1.0, stars: 0.65, veil: 0.7, wind: 0.06, ..night },
            Scene::Ocean => Look { ocean: 1.0, fog: 0.16, wind: 0.22, ..n },
            Scene::Dust => Look {
                dust: 1.0, wind: 0.72, key: [1.0, 0.86, 0.66], ambient: [0.60, 0.50, 0.38], ..n
            },
            Scene::Stars => Look { stars: 1.0, veil: 0.8, wind: 0.0, ..night },
            Scene::Custom => Look {
                cloud: layers.cloud, cloud_dark: 0.25 + 0.35 * layers.rain, rain: layers.rain,
                glass: layers.rain, wind: layers.wind, fog: layers.fog, sun: layers.light,
                leaves: layers.particle * layers.wind, dust: 0.0,
                snow: 0.0, ..n
            },
        }
    }

    pub fn volumetric(&self) -> bool {
        self.cloud + self.fog + self.dust + self.vortex + self.aurora > 0.001
    }
}

#[derive(Debug, Clone)]
pub struct ScenePlan {
    pub scene: Scene,
    pub look: Look,
    pub seed: u32,
    pub duration: f32,
    pub intensity: f32,
    /// Live scenes hold until they are stopped or `until` says when to be gone.
    pub endless: bool,
    pub until: Option<f32>,
    pub reduced_motion: bool,
    pub flashes: bool,
}

impl ScenePlan {
    pub fn new(scene: Scene, look: Look, seed: u32, duration: f32, intensity: f32) -> Self {
        Self { scene, look, seed, duration, intensity, endless: false, until: None, reduced_motion: false, flashes: false }
    }

    /// Phase boundaries keep the 3-4-8-4-3 proportion of the reference 22 s cut.
    pub fn phase(&self, t: f32) -> &'static str {
        let u = match self.until {
            Some(_) => 1.0,
            None if self.endless => (t / self.duration).min(0.5),
            None => t / self.duration,
        };
        match u * 22.0 {
            x if x < 3.0 => "enter",
            x if x < 7.0 => "establish",
            x if x < 15.0 => "develop",
            x if x < 19.0 => "inform",
            _ => "exit",
        }
    }

    pub fn envelope(&self, t: f32) -> Envelope {
        let f = self.duration / 22.0;
        let fall = |lead: f32, len: f32| {
            let (end, f) = match self.until {
                Some(end) => (end, 1.0),
                None if self.endless => return 1.0,
                None => (self.duration, f),
            };
            1.0 - smooth((t - end + (lead + len) * f) / (len * f))
        };
        let rise = |start: f32, len: f32| smooth((t - start * f) / (len * f));
        Envelope {
            sky: rise(0.0, 3.6) * fall(0.0, 3.2),
            // Precipitation follows its cloud in, and stops before the cloud leaves.
            fall: rise(1.1, 3.6) * fall(1.5, 3.0),
            glass: rise(1.4, 2.6) * fall(0.0, 2.2),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Envelope {
    pub sky: f32,
    pub fall: f32,
    pub glass: f32,
}

pub fn smooth(x: f32) -> f32 {
    let x = x.clamp(0.0, 1.0);
    x * x * x * (x * (x * 6.0 - 15.0) + 10.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn catalogue_has_twenty_unique_scenes_that_draw_something() {
        let mut ids: Vec<_> = Scene::ALL.iter().map(|s| s.id()).collect();
        ids.sort();
        ids.dedup();
        assert_eq!(ids.len(), 20);
        for scene in Scene::ALL {
            assert_eq!(Scene::parse(&scene.id()), Some(scene));
            let l = Look::of(scene, &Layers::default());
            assert!(l.volumetric() || l.stars + l.ocean + l.sun + l.rain > 0.0, "{scene:?}");
        }
        assert_eq!(Scene::parse("auto"), None);
    }

    #[test]
    fn a_zero_layer_costs_nothing() {
        let zero = Layers { cloud: 0.0, rain: 0.0, wind: 0.0, fog: 0.0, light: 0.0, particle: 0.0 };
        let l = Look::of(Scene::Custom, &zero);
        assert!(!l.volumetric());
        assert_eq!(l.rain + l.glass + l.sun + l.leaves + l.snow, 0.0);
    }

    #[test]
    fn defaults_are_private_and_off() {
        let s = Settings::default();
        assert!(!s.enabled && !s.capture_desktop && !s.audio && !s.voice && !s.flashes && !s.history_opt_in);
        s.validate().unwrap();
    }

    #[test]
    fn settings_reject_unknown_and_out_of_range_values() {
        assert!(serde_json::from_str::<Settings>(r#"{"enabled":true,"exec":"calc"}"#).is_err());
        assert!(serde_json::from_str::<Settings>(r#"{"quality":"ultra"}"#).is_err());
        for bad in [
            r#"{"interval_minutes":0}"#, r#"{"duration_seconds":999}"#, r#"{"intensity":7}"#,
            r#"{"layers":{"cloud":-1}}"#, r#"{"fetch_minutes":1}"#, r#"{"schema_version":9}"#,
            r#"{"location":{"name":"x","lat":120,"lon":0,"timezone":"UTC"}}"#, r#"{"quiet_hours":[60,60]}"#,
        ] {
            assert!(serde_json::from_str::<Settings>(bad).unwrap().validate().is_err(), "{bad}");
        }
    }

    #[test]
    fn quiet_hours_wrap_midnight() {
        let s = Settings { quiet_hours: Some((22 * 60, 7 * 60)), ..Default::default() };
        assert!(s.quiet_at(23 * 60) && s.quiet_at(60) && !s.quiet_at(12 * 60) && !s.quiet_at(7 * 60));
    }

    #[test]
    fn timeline_starts_and_ends_empty_without_jumps() {
        for duration in [5.0f32, 22.0, 120.0] {
            let p = ScenePlan::new(Scene::Rain, Look::of(Scene::Rain, &Layers::default()), 1, duration, 0.75);
            let (a, b) = (p.envelope(0.0), p.envelope(duration));
            for v in [a.sky, a.fall, a.glass, b.sky, b.fall, b.glass] {
                assert!(v < 1e-3, "{duration} {a:?} {b:?}");
            }
            let mut last = a;
            for i in 1..=(duration * 60.0) as u32 {
                let e = p.envelope(i as f32 / 60.0);
                assert!((e.sky - last.sky).abs() < 0.06 && (e.fall - last.fall).abs() < 0.07);
                last = e;
            }
        }
    }
}
