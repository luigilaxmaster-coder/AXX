//! Weather, wind and sky. Missing data stays `None`; nothing here invents an observation.
use crate::domain::{Layers, Look, Scene, valid_coordinates};
use serde::{Deserialize, Serialize};
use serde_json::Value;

pub const ATTRIBUTION: &str = "Datos: Open-Meteo.com (CC BY 4.0). Estimación de modelo, no un sensor local.";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Hour {
    pub at_utc: i64,
    pub temperature_c: Option<f64>,
    pub weather_code: Option<i64>,
    pub precipitation_probability: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Snapshot {
    pub provider: String,
    pub lat: f64,
    pub lon: f64,
    pub timezone: String,
    pub utc_offset_s: i64,
    pub valid_at_utc: i64,
    pub fetched_at_utc: i64,
    pub temperature_c: Option<f64>,
    pub humidity_pct: Option<f64>,
    pub cloud_pct: Option<f64>,
    pub wind_ms: Option<f64>,
    pub gust_ms: Option<f64>,
    /// Meteorological: where the wind comes from.
    pub wind_from_deg: Option<f64>,
    pub precipitation_mm: Option<f64>,
    pub precipitation_interval_s: Option<f64>,
    pub is_day: Option<bool>,
    pub weather_code: Option<i64>,
    pub sunrise_utc: Option<i64>,
    pub sunset_utc: Option<i64>,
    pub uv_index_max: Option<f64>,
    pub hourly: Vec<Hour>,
}

impl Snapshot {
    pub fn validate(&self) -> Result<(), String> {
        let within = |v: Option<f64>, lo: f64, hi: f64| v.is_none_or(|v| v.is_finite() && v >= lo && v <= hi);
        let ok = valid_coordinates(self.lat, self.lon)
            && within(self.humidity_pct, 0.0, 100.0)
            && within(self.cloud_pct, 0.0, 100.0)
            && within(self.precipitation_mm, 0.0, 1000.0)
            && within(self.wind_ms, 0.0, 150.0)
            && within(self.gust_ms, 0.0, 200.0)
            && within(self.wind_from_deg, 0.0, 360.0)
            && within(self.temperature_c, -100.0, 70.0)
            && self.valid_at_utc > 0;
        ok.then_some(()).ok_or("Datos meteorológicos fuera de rango".into())
    }

    pub fn stale(&self, now_utc: i64, stale_minutes: u32) -> bool {
        // A reading from the future is as untrustworthy as an old one.
        let age = now_utc - self.valid_at_utc;
        age > stale_minutes as i64 * 60 || age < -3600
    }

    /// Accumulated millimetres are only a rate once divided by their interval.
    pub fn rain_mm_h(&self) -> Option<f64> {
        let interval = self.precipitation_interval_s.filter(|s| *s > 0.0)?;
        Some(self.precipitation_mm? * 3600.0 / interval)
    }
}

pub fn forecast_path(lat: f64, lon: f64) -> String {
    // Two decimals (~1 km) are plenty for weather and keep the exact address private.
    format!(
        "/v1/forecast?latitude={lat:.2}&longitude={lon:.2}\
         &current=temperature_2m,relative_humidity_2m,is_day,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m,wind_gusts_10m,precipitation\
         &hourly=temperature_2m,weather_code,precipitation_probability&daily=sunrise,sunset,uv_index_max\
         &timeformat=unixtime&timezone=auto&wind_speed_unit=ms&forecast_days=2&forecast_hours=12"
    )
}

pub fn parse_forecast(body: &[u8], now_utc: i64) -> Result<Snapshot, String> {
    let v: Value = serde_json::from_slice(body).map_err(|_| "Respuesta meteorológica ilegible")?;
    let cur = &v["current"];
    let f = |k: &str| cur[k].as_f64();
    let first = |k: &str| v["daily"][k].get(0).cloned().unwrap_or(Value::Null);
    let hours = v["hourly"]["time"].as_array().cloned().unwrap_or_default();
    let snapshot = Snapshot {
        provider: "open-meteo".into(),
        lat: v["latitude"].as_f64().ok_or("Falta latitud")?,
        lon: v["longitude"].as_f64().ok_or("Falta longitud")?,
        timezone: v["timezone"].as_str().unwrap_or("UTC").chars().take(64).collect(),
        utc_offset_s: v["utc_offset_seconds"].as_i64().unwrap_or(0),
        valid_at_utc: cur["time"].as_i64().ok_or("Falta la hora de la observación")?,
        fetched_at_utc: now_utc,
        temperature_c: f("temperature_2m"),
        humidity_pct: f("relative_humidity_2m"),
        cloud_pct: f("cloud_cover"),
        wind_ms: f("wind_speed_10m"),
        gust_ms: f("wind_gusts_10m"),
        wind_from_deg: f("wind_direction_10m"),
        precipitation_mm: f("precipitation"),
        precipitation_interval_s: f("interval"),
        is_day: cur["is_day"].as_i64().map(|d| d == 1),
        weather_code: cur["weather_code"].as_i64(),
        sunrise_utc: first("sunrise").as_i64(),
        sunset_utc: first("sunset").as_i64(),
        uv_index_max: first("uv_index_max").as_f64(),
        hourly: hours
            .iter()
            .take(24)
            .enumerate()
            .filter_map(|(i, t)| {
                let at = |k: &str| v["hourly"][k].get(i).cloned().unwrap_or(Value::Null);
                Some(Hour {
                    at_utc: t.as_i64()?,
                    temperature_c: at("temperature_2m").as_f64(),
                    weather_code: at("weather_code").as_i64(),
                    precipitation_probability: at("precipitation_probability").as_f64(),
                })
            })
            .collect(),
    };
    snapshot.validate()?;
    Ok(snapshot)
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Place {
    pub name: String,
    pub region: String,
    pub country: String,
    pub lat: f64,
    pub lon: f64,
    pub timezone: String,
}

pub fn parse_places(body: &[u8]) -> Result<Vec<Place>, String> {
    let v: Value = serde_json::from_slice(body).map_err(|_| "Respuesta de búsqueda ilegible")?;
    let text = |r: &Value, k: &str| r[k].as_str().unwrap_or("").chars().take(80).collect::<String>();
    Ok(v["results"]
        .as_array()
        .into_iter()
        .flatten()
        .take(8)
        .filter_map(|r| {
            let (lat, lon) = (r["latitude"].as_f64()?, r["longitude"].as_f64()?);
            (valid_coordinates(lat, lon) && !text(r, "name").is_empty()).then(|| Place {
                name: text(r, "name"),
                region: text(r, "admin1"),
                country: text(r, "country"),
                lat,
                lon,
                timezone: text(r, "timezone"),
            })
        })
        .collect())
}

pub fn percent_encode(s: &str) -> String {
    s.bytes()
        .map(|b| match b {
            b'a'..=b'z' | b'A'..=b'Z' | b'0'..=b'9' | b'-' | b'_' | b'.' => (b as char).to_string(),
            _ => format!("%{b:02X}"),
        })
        .collect()
}

/// Destination vector (east, north) in m/s for a wind described by its origin.
pub fn wind_vector(speed: f64, from_deg: f64) -> (f64, f64) {
    let a = from_deg.to_radians();
    (-speed * a.sin(), -speed * a.cos())
}

/// `None` when the data does not describe a scene we can honestly show.
pub fn direct(s: &Snapshot, now_utc: i64) -> Option<(Scene, Look)> {
    let code = s.weather_code?;
    let cloud = s.cloud_pct.unwrap_or(match code { 0 => 5.0, 1 => 25.0, 2 => 50.0, _ => 90.0 }) as f32 / 100.0;
    let sun = sun_position(now_utc, s.lat, s.lon);
    let day = s.is_day.unwrap_or(sun.elevation > -0.8);
    let rising = sun.azimuth < 180.0;
    let low_sun = (-5.0..8.0).contains(&sun.elevation);
    let windy = s.wind_ms.unwrap_or(0.0) >= 11.0;
    let scene = match code {
        0..=3 if low_sun && cloud < 0.85 => if rising { Scene::Dawn } else { Scene::Sunset },
        0..=3 if windy => Scene::Wind,
        0..=2 if !day => Scene::Night,
        0..=1 => Scene::Sun,
        2 if cloud < 0.6 => Scene::Sun,
        2 | 3 => Scene::Cloud,
        45 | 48 => Scene::Fog,
        51..=57 => Scene::Drizzle,
        61..=67 | 80..=82 if !day => Scene::Midrain,
        61..=67 | 80..=82 if cloud <= 0.5 => Scene::Sunshower,
        61..=67 | 80..=82 => Scene::Rain,
        71..=77 | 85 | 86 => Scene::Snow,
        95 | 96 | 99 if low_sun && !rising => Scene::Goldstorm,
        95 | 96 | 99 => Scene::Storm,
        _ => return None,
    };
    let mut look = Look::of(scene, &Layers::default());
    // Data modulates the scene; it never replaces the phenomenon.
    if look.cloud > 0.0 {
        look.cloud *= 0.55 + 0.45 * cloud;
    }
    if let (Some(v), Some(from)) = (s.wind_ms, s.wind_from_deg) {
        // Virtual orientation: the desktop looks north, so east is to the right.
        let gust = s.gust_ms.unwrap_or(v).max(v).min(v * 1.8);
        look.wind = (wind_vector(0.6 * v + 0.4 * gust, from).0 / 16.0).clamp(-1.0, 1.0) as f32;
    }
    if look.rain > 0.0 {
        if let Some(rate) = s.rain_mm_h().filter(|r| *r > 0.0) {
            // Perceived density saturates: 1 mm/h ~0.35, 10 mm/h ~0.8.
            let heavy = 1.0 - (-(rate as f32) * 0.16).exp();
            look.rain = (0.25 + 0.75 * heavy).min(1.0);
            look.drop_size = (look.drop_size * (0.6 + 0.7 * heavy)).min(1.0);
        }
    }
    if look.sun > 0.0 {
        // East is on the right, so a morning sun rises there when facing north; facing south would mirror it.
        let x = 0.5 + 0.38 * (sun.azimuth.to_radians().sin() as f32);
        look.sun_pos = [x, (0.86 - 0.72 * (sun.elevation.clamp(0.0, 70.0) as f32 / 70.0)).clamp(0.12, 0.86)];
    }
    let moon = moon_position(now_utc, s.lat, s.lon);
    look.moon_phase = moon.phase as f32;
    if look.moon > 0.0 && moon.elevation < 0.0 {
        look.moon = 0.0;
    }
    Some((scene, look))
}

#[derive(Debug, Clone, Copy)]
pub struct Sky {
    pub elevation: f64,
    /// Degrees clockwise from north.
    pub azimuth: f64,
    /// Moon only: 0 new, 0.5 full.
    pub phase: f64,
}

fn horizontal(d: f64, ra: f64, dec: f64, lat: f64, lon: f64) -> (f64, f64) {
    let sidereal = (280.46061837 + 360.98564736629 * d + lon).to_radians();
    let (h, phi) = (sidereal - ra, lat.to_radians());
    let elevation = (phi.sin() * dec.sin() + phi.cos() * dec.cos() * h.cos()).asin();
    let azimuth = h.sin().atan2(h.cos() * phi.sin() - dec.tan() * phi.cos());
    (elevation.to_degrees(), (azimuth.to_degrees() + 180.0).rem_euclid(360.0))
}

fn equatorial(lon: f64, lat: f64) -> (f64, f64) {
    let e = 23.4393f64.to_radians();
    (
        (lon.sin() * e.cos() - lat.tan() * e.sin()).atan2(lon.cos()),
        (lat.sin() * e.cos() + lat.cos() * e.sin() * lon.sin()).asin(),
    )
}

fn days(utc: i64) -> f64 {
    utc as f64 / 86400.0 - 10957.5
}

fn sun_longitude(d: f64) -> f64 {
    let g = (357.529 + 0.98560028 * d).to_radians();
    (280.459 + 0.98564736 * d + 1.915 * g.sin() + 0.020 * (2.0 * g).sin()).to_radians()
}

/// Low-precision almanac formula (about 0.01 degrees), more than a screen can show.
pub fn sun_position(utc: i64, lat: f64, lon: f64) -> Sky {
    let d = days(utc);
    let (ra, dec) = equatorial(sun_longitude(d), 0.0);
    let (elevation, azimuth) = horizontal(d, ra, dec, lat, lon);
    Sky { elevation, azimuth, phase: 0.0 }
}

/// Truncated lunar theory: about one degree, an approximation that only places a decorative moon.
pub fn moon_position(utc: i64, lat: f64, lon: f64) -> Sky {
    let d = days(utc);
    let r = |a: f64| a.to_radians();
    let anomaly = r(134.963 + 13.064993 * d);
    let longitude = r(218.316 + 13.176396 * d) + r(6.289) * anomaly.sin();
    let latitude = r(5.128) * r(93.272 + 13.229350 * d).sin();
    let (ra, dec) = equatorial(longitude, latitude);
    let (elevation, azimuth) = horizontal(d, ra, dec, lat, lon);
    let phase = ((longitude - sun_longitude(d)).to_degrees() / 360.0).rem_euclid(1.0);
    Sky { elevation, azimuth, phase }
}

#[derive(Debug, Clone)]
pub struct HttpError {
    pub message: String,
    pub retry_after_s: Option<u64>,
}

/// GET over the operating system's HTTPS stack (certificates and proxy are Windows' own).
#[cfg(windows)]
pub fn https_get(host: &str, path: &str) -> Result<Vec<u8>, HttpError> {
    use windows::Win32::Networking::WinHttp::*;
    use windows::core::{HSTRING, PCWSTR, w};
    const MAX_BODY: usize = 256 * 1024;
    struct Handle(*mut core::ffi::c_void);
    impl Drop for Handle {
        fn drop(&mut self) {
            if !self.0.is_null() {
                unsafe { let _ = WinHttpCloseHandle(self.0); }
            }
        }
    }
    let fail = |m: &str| HttpError { message: m.into(), retry_after_s: None };
    let open = |h: *mut core::ffi::c_void| if h.is_null() { Err(fail("Sin conexión de red")) } else { Ok(Handle(h)) };
    unsafe {
        let session = open(WinHttpOpen(w!("axx-nimbus/1"), WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, PCWSTR::null(), PCWSTR::null(), 0))?;
        let offline = |_| fail("Sin conexión con el servicio meteorológico");
        WinHttpSetTimeouts(session.0, 5000, 5000, 5000, 8000).map_err(offline)?;
        let connection = open(WinHttpConnect(session.0, &HSTRING::from(host), 443, 0))?;
        let request = open(WinHttpOpenRequest(
            connection.0, w!("GET"), &HSTRING::from(path), PCWSTR::null(), PCWSTR::null(), std::ptr::null(), WINHTTP_FLAG_SECURE,
        ))?;
        WinHttpSendRequest(request.0, None, None, 0, 0, 0).map_err(offline)?;
        WinHttpReceiveResponse(request.0, std::ptr::null_mut()).map_err(offline)?;
        let number = |what: u32| {
            let (mut value, mut size) = (0u32, 4u32);
            WinHttpQueryHeaders(request.0, what | WINHTTP_QUERY_FLAG_NUMBER, PCWSTR::null(),
                Some(&mut value as *mut u32 as _), &mut size, std::ptr::null_mut()).ok().map(|_| value)
        };
        let status = number(WINHTTP_QUERY_STATUS_CODE).unwrap_or(0);
        if status != 200 {
            return Err(HttpError {
                message: format!("El servicio meteorológico respondió {status}"),
                retry_after_s: number(WINHTTP_QUERY_RETRY_AFTER).map(u64::from),
            });
        }
        let mut body = Vec::new();
        let mut chunk = [0u8; 8192];
        loop {
            let mut read = 0u32;
            WinHttpReadData(request.0, chunk.as_mut_ptr() as _, chunk.len() as u32, &mut read).map_err(offline)?;
            if read == 0 {
                return Ok(body);
            }
            body.extend_from_slice(&chunk[..read as usize]);
            if body.len() > MAX_BODY {
                return Err(fail("Respuesta meteorológica demasiado grande"));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// `YYYY-MM-DDTHH:MM:SSZ`, for fixtures only.
    fn utc(s: &str) -> i64 {
        let n = |a: usize, b: usize| s[a..b].parse::<i64>().unwrap();
        let (y, m, d) = (n(0, 4) - (n(5, 7) <= 2) as i64, n(5, 7), n(8, 10));
        let doy = (153 * (m + if m > 2 { -3 } else { 9 }) + 2) / 5 + d - 1;
        let days = 365 * y + y / 4 - y / 100 + y / 400 + doy - 719468;
        days * 86400 + n(11, 13) * 3600 + n(14, 16) * 60 + n(17, 19)
    }

    fn fixture(input: &Value) -> Snapshot {
        Snapshot {
            provider: "synthetic".into(),
            lat: input["lat_deg"].as_f64().unwrap(),
            lon: input["lon_deg"].as_f64().unwrap(),
            timezone: input["timezone_iana"].as_str().unwrap().into(),
            utc_offset_s: 0,
            valid_at_utc: utc(input["valid_at_utc"].as_str().unwrap()),
            fetched_at_utc: utc(input["fetched_at_utc"].as_str().unwrap()),
            temperature_c: input["temperature_c"].as_f64(),
            humidity_pct: input["humidity_pct"].as_f64(),
            cloud_pct: input["cloud_pct"].as_f64(),
            wind_ms: input["wind_speed_ms"].as_f64(),
            gust_ms: None,
            wind_from_deg: input["wind_from_deg"].as_f64(),
            precipitation_mm: input["precipitation_mm"].as_f64(),
            precipitation_interval_s: input["precipitation_interval_s"].as_f64(),
            is_day: input["is_day"].as_bool(),
            weather_code: input["weather_code"].as_i64(),
            sunrise_utc: None,
            sunset_utc: None,
            uv_index_max: None,
            hourly: vec![],
        }
    }

    #[test]
    fn package_weather_fixtures() {
        let doc: Value = serde_json::from_str(include_str!("../fixtures/weather_cases.json")).unwrap();
        let mut seen = 0;
        for case in doc["cases"].as_array().unwrap() {
            let id = case["id"].as_str().unwrap();
            let Some(input) = case.get("input").filter(|i| i.is_object()) else { continue };
            seen += 1;
            let s = fixture(input);
            if case["expect_reject"] == true {
                assert!(s.validate().is_err(), "{id}");
                continue;
            }
            s.validate().unwrap();
            if case["expect_no_auto"] == true {
                assert!(s.stale(utc(case["now_utc"].as_str().unwrap()), 45), "{id}");
                continue;
            }
            assert!(!s.stale(s.fetched_at_utc, 45));
            let got = direct(&s, s.valid_at_utc).map(|p| p.0.id());
            match case["expected_base_or_plan"].as_str().unwrap() {
                "neutral_or_unavailable" => assert_eq!(got, None, "{id}"),
                want => assert_eq!(got.as_deref(), Some(want), "{id}"),
            }
        }
        assert!(seen >= 12);
    }

    #[test]
    fn wind_modulates_rain_and_uses_its_real_direction() {
        let doc: Value = serde_json::from_str(include_str!("../fixtures/weather_cases.json")).unwrap();
        let s = fixture(&doc["cases"][1]["input"]);
        let (scene, look) = direct(&s, s.valid_at_utc).unwrap();
        assert_eq!(scene, Scene::Rain);
        assert!(look.wind < -0.5, "an easterly blows to the left, got {}", look.wind);
        let (e, n) = wind_vector(10.0, 180.0);
        assert!(e.abs() < 1e-9 && (n - 10.0).abs() < 1e-9);
        assert!((s.rain_mm_h().unwrap() - 8.0).abs() < 1e-9);
    }

    #[test]
    fn missing_precipitation_is_not_zero() {
        let body = br#"{"latitude":18.5,"longitude":-69.9,"timezone":"America/Santo_Domingo","utc_offset_seconds":-14400,
            "current":{"time":1797264000,"interval":900,"weather_code":61,"is_day":1}}"#;
        let s = parse_forecast(body, 1797264300).unwrap();
        assert_eq!((s.precipitation_mm, s.cloud_pct, s.rain_mm_h()), (None, None, None));
        assert!(parse_forecast(b"<html>", 0).is_err());
        assert!(parse_forecast(br#"{"latitude":1,"longitude":1,"current":{}}"#, 0).is_err());
        assert!(parse_forecast(br#"{"latitude":1,"longitude":1,"current":{"time":5,"cloud_cover":400}}"#, 0).is_err());
    }

    #[test]
    fn sun_and_moon_match_known_events() {
        // June solstice: overhead at local solar noon on the Tropic of Cancer.
        let noon = sun_position(utc("2026-06-21T12:02:00Z"), 23.44, 0.0);
        assert!(noon.elevation > 89.0, "{noon:?}");
        assert!(sun_position(utc("2026-06-21T00:00:00Z"), 80.0, 0.0).elevation > 0.0, "midnight sun");
        assert!(sun_position(utc("2026-12-21T12:00:00Z"), 80.0, 0.0).elevation < 0.0, "polar night");
        let morning = sun_position(utc("2026-03-20T09:00:00Z"), 40.0, 0.0);
        assert!((90.0..180.0).contains(&morning.azimuth));
        // Full moon 2024-01-25 17:54 UTC, new moon 2024-01-11 11:57 UTC.
        assert!((moon_position(utc("2024-01-25T17:54:00Z"), 0.0, 0.0).phase - 0.5).abs() < 0.015);
        let new = moon_position(utc("2024-01-11T11:57:00Z"), 0.0, 0.0).phase;
        assert!(new.min(1.0 - new) < 0.015);
    }

    #[test]
    fn queries_are_escaped() {
        assert_eq!(percent_encode("São Paulo&x=1"), "S%C3%A3o%20Paulo%26x%3D1");
    }
}
