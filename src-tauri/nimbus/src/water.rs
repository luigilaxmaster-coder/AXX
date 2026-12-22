//! Water on the virtual glass: pinned and sliding drops, capillary coalescence and a thin film.
//!
//! Units are surface pixels and seconds; gravity, drag and tension are effective values tuned by
//! eye, not SI. Mass equals volume (density 1). Every transfer goes through the ledger.
//!
//! Surface: each drop contributes `exp(k*s)` where `s` is its implicit distance field, and the
//! liquid surface is `s = ln(sum)/k`. One drop yields an exact spherical cap; touching drops yield
//! one smooth sheet, whatever their order or number. `render.hlsl` evaluates the same functions.
use std::collections::BTreeMap;

pub const STEP: f32 = 1.0 / 120.0;
const MAX_STEPS: u32 = 8;
/// Contact angle of the resting drops (cotangent and volume coefficient of the cap).
pub const COT: f32 = 0.70;
/// Sharpness of the union, per reference pixel. ln(2)/K is the neck a bare contact produces.
pub const K: f32 = 0.60;
const FILM_CELL: f32 = 6.0;

#[derive(Debug, Clone, Copy)]
pub struct Rng(u64);
impl Rng {
    pub fn new(seed: u32) -> Self {
        Rng(seed as u64 ^ 0x9E37_79B9_7F4A_7C15)
    }
    pub fn f(&mut self) -> f32 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 40) as f32 / (1u64 << 24) as f32
    }
    pub fn range(&mut self, a: f32, b: f32) -> f32 {
        a + (b - a) * self.f()
    }
}

/// Volume of a spherical cap with footprint radius 1 at our contact angle.
fn cap_volume() -> f32 {
    let theta = (1.0 / COT).atan();
    let h = (theta * 0.5).tan();
    std::f32::consts::PI * h * (3.0 + h * h) / 6.0
}

#[derive(Debug, Clone)]
pub struct Drop {
    pub id: u32,
    pub x: f64,
    pub y: f64,
    prev: (f64, f64),
    pub vx: f32,
    pub vy: f32,
    pub m: f64,
    seed: f32,
    /// Footprint stretch above and below the centre, tail narrowing and lean of the path.
    up: f32,
    down: f32,
    tail: f32,
    lean: f32,
    wobble: f32,
    wobble_v: f32,
    pub pinned: bool,
    trail: f32,
    /// Volume correction of the cluster rooted here and the outline it was measured for.
    fac: std::cell::Cell<(f32, f32)>,
}

impl Drop {
    pub fn radius(&self) -> f32 {
        let area = 0.5 * (self.up * (1.0 - 0.30 * self.tail) + self.down);
        (self.m as f32 / (cap_volume() * area)).max(0.0).cbrt()
    }
    /// Footprint radius toward `(dx, dy)`, ignoring the small contour irregularity.
    fn reach(&self, a: f32, dx: f32, dy: f32) -> f32 {
        let d = (dx * dx + dy * dy).sqrt().max(1e-4);
        let (u, v) = (dx / d, dy / d / if dy < 0.0 { self.up } else { self.down });
        a / (u * u + v * v).sqrt()
    }
}

/// One drop as the shader sees it.
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct GpuDrop {
    pub x: f32,
    pub y: f32,
    pub a: f32,
    /// Height correction that keeps the rendered volume equal to the mass.
    pub fac: f32,
    pub up: f32,
    pub down: f32,
    pub tail: f32,
    pub lean: f32,
    pub seed: f32,
    pub irregular: f32,
    pub pad: [f32; 2],
}

/// Implicit field of one drop: zero on the contact line, positive inside. Mirrored in HLSL.
pub fn field(d: &GpuDrop, x: f32, y: f32) -> f32 {
    let mut v = y - d.y;
    let mut u = x - d.x - d.lean * v;
    if v < 0.0 {
        u *= 1.0 + d.tail * -v / d.a;
        v /= d.up;
    } else {
        v /= d.down;
    }
    let t = v.atan2(u);
    let w = d.irregular
        * (0.050 * (2.0 * t + d.seed).sin() + 0.040 * (3.0 * t + 1.7 * d.seed).sin() + 0.022 * (5.0 * t + 2.3 * d.seed).sin());
    let r2 = (u * u + v * v) / ((1.0 + w) * (1.0 + w));
    (d.a * d.a - r2) / (2.0 * d.a)
}

/// Height of the shared surface. Mirrored in HLSL.
pub fn surface(drops: &[GpuDrop], x: f32, y: f32, k: f32) -> f32 {
    let (mut e, mut ea, mut ef) = (0.0f32, 0.0f32, 0.0f32);
    for d in drops {
        let w = (k * field(d, x, y)).clamp(-20.0, 10.5).exp();
        e += w;
        ea += w * d.a;
        ef += w * d.fac;
    }
    let (s, a, fac) = (e.max(1e-12).ln() / k, ea / e, ef / e);
    let c = a * COT;
    if s <= 0.0 { 0.0 } else { fac * ((c * c + 2.0 * a * s).sqrt() - c) }
}

#[derive(Debug, Clone, Copy, Default)]
pub struct Ledger {
    pub spawn: f64,
    pub evaporated: f64,
    pub drained: f64,
}

#[derive(Debug, Clone, Copy)]
pub struct Rain {
    /// 0..=1 arrival rate and typical size.
    pub rate: f32,
    pub size: f32,
    pub wind: f32,
    /// Multiplies evaporation, for clearing the glass on exit.
    pub drying: f32,
}

pub struct Water {
    w: f32,
    h: f32,
    /// Pixels per reference pixel (height / 1080).
    pub scale: f32,
    drops: Vec<Drop>,
    film: Vec<f64>,
    pub film_w: usize,
    pub film_h: usize,
    film_live: bool,
    contacts: BTreeMap<(u32, u32), f32>,
    rng: Rng,
    next_id: u32,
    debt: f32,
    steps: u64,
    due: f32,
    pub ledger: Ledger,
    pub merges: u64,
    /// Discarded simulation time after a stall, for telemetry.
    pub dropped_time: f32,
    /// Laboratory switch: no gravity, pinning, film or evaporation.
    pub free: bool,
}

impl Water {
    pub fn new(w: u32, h: u32, seed: u32) -> Self {
        let (w, h) = (w.max(1) as f32, h.max(1) as f32);
        let scale = h / 1080.0;
        let cell = FILM_CELL * scale;
        let (film_w, film_h) = ((w / cell).ceil() as usize, (h / cell).ceil() as usize);
        Self {
            w, h, scale, drops: Vec::with_capacity(1024), film: vec![0.0; film_w * film_h], film_w, film_h,
            film_live: false, contacts: BTreeMap::new(), rng: Rng::new(seed), next_id: 1, debt: 0.0, steps: 0,
            due: 0.0, ledger: Ledger::default(), merges: 0, dropped_time: 0.0, free: false,
        }
    }

    pub fn drops(&self) -> &[Drop] {
        &self.drops
    }

    pub fn mass(&self) -> f64 {
        self.drops.iter().map(|d| d.m).sum::<f64>() + self.film.iter().sum::<f64>()
    }

    /// Relative ledger error.
    pub fn imbalance(&self) -> f64 {
        let l = self.ledger;
        (l.spawn - self.mass() - l.evaporated - l.drained).abs() / l.spawn.max(1e-9)
    }

    pub fn add(&mut self, x: f32, y: f32, radius: f32, vx: f32, vy: f32) -> u32 {
        let m = (cap_volume() * radius.powi(3)) as f64;
        self.ledger.spawn += m;
        self.insert(x as f64, y as f64, m, vx, vy)
    }

    fn insert(&mut self, x: f64, y: f64, m: f64, vx: f32, vy: f32) -> u32 {
        let id = self.next_id;
        self.next_id += 1;
        let seed = self.rng.range(0.0, 6.283);
        let trail = self.rng.range(8.0, 40.0) * self.scale;
        self.drops.push(Drop {
            id, x, y, prev: (x, y), vx, vy, m, seed, up: 1.0, down: 1.0, tail: 0.0, lean: 0.0,
            wobble: 0.0, wobble_v: 0.0, pinned: true, trail, fac: Default::default(),
        });
        id
    }

    /// Advance by wall time; the physics only ever sees `STEP`.
    pub fn advance(&mut self, dt: f32, rain: Rain) {
        self.debt += dt.clamp(0.0, 1.0);
        let mut n = 0;
        while self.debt >= STEP {
            if n == MAX_STEPS {
                self.dropped_time += self.debt;
                self.debt = 0.0;
                break;
            }
            self.step(rain);
            self.debt -= STEP;
            n += 1;
        }
    }

    fn step(&mut self, rain: Rain) {
        for d in &mut self.drops {
            d.prev = (d.x, d.y);
        }
        if !self.free {
            self.rainfall(rain);
            self.forces(rain.wind);
        }
        self.coalesce();
        self.motion();
        if !self.free {
            self.film_step(rain.drying);
            self.evaporate(rain.drying);
        }
        self.steps += 1;
    }

    fn rainfall(&mut self, rain: Rain) {
        let s = self.scale;
        let area = (self.w * self.h) / (1920.0 * 1080.0 * s * s);
        // A full pane catches fewer new drops rather than losing old ones.
        let room = (1.0 - self.drops.len() as f32 / (1100.0 * area.max(0.2))).max(0.0);
        self.due += rain.rate * room * area * STEP * 74.0;
        while self.due >= 1.0 {
            self.due -= 1.0;
            let (x, y) = (self.rng.f() * self.w, self.rng.f() * self.h);
            // Sizes are heavily skewed: a mist of specks, some beads, rare fat drops.
            let u = self.rng.f();
            let r = if u < 0.60 {
                self.rng.range(1.1, 2.5)
            } else if u < 0.90 {
                self.rng.range(2.8, 6.2) * (0.62 + 0.55 * rain.size)
            } else {
                self.rng.range(7.0, 13.5) * (0.28 + 0.80 * rain.size)
            };
            let id = self.add(x, y, r * s, 0.0, 0.0);
            let d = self.drops.last_mut().unwrap();
            debug_assert_eq!(d.id, id);
            // The impact flattens the drop; tension makes it ring.
            d.wobble = 0.35;
            d.trail *= 0.5;
        }
    }

    fn forces(&mut self, wind: f32) {
        let s = self.scale;
        let film_scale = 1.0 / (FILM_CELL * s).powi(2);
        for d in &mut self.drops {
            let a = d.radius();
            let speck = a < 2.5 * s;
            if !speck {
                let (x, y) = (d.x as f32 / s, d.y as f32 / s);
                // Fixed heterogeneity of the glass: a place that holds a drop always holds it.
                let grip = value_noise(x * 0.021, y * 0.021);
                let cell = cell_index(d.x, d.y, FILM_CELL * s, self.film_w, self.film_h);
                let wet = (self.film[cell] as f32 * film_scale / (0.35 * s)).min(1.0);
                let hold = 6.9 * s * (0.80 + 0.55 * grip) * (1.0 - 0.28 * wet);
                if d.pinned && a > hold {
                    d.pinned = false;
                } else if !d.pinned && a < 0.80 * hold {
                    d.pinned = true;
                }
                if d.pinned {
                    let drag = (-STEP / 0.07).exp();
                    d.vx *= drag;
                    d.vy *= drag;
                } else {
                    let q = a / hold;
                    let target = 46.0 * s * (q * q * q - 0.35).clamp(0.15, 11.0);
                    let drift = (value_noise(x * 0.013 + 40.0, y * 0.017) - 0.5) * 0.62 + 0.20 * wind;
                    let ease = 1.0 - (-STEP / 0.16).exp();
                    d.vy += (target - d.vy) * ease;
                    d.vx += (target * drift - d.vx) * ease * 0.6;
                }
            }
            let speed = (d.vy.max(0.0) / (260.0 * s)).min(1.0);
            // Damped ring of the surface; small drops ring faster.
            let omega = 46.0 / (a / (5.0 * s)).max(0.6).powf(1.2).max(1.0);
            d.wobble_v += (-omega * omega * d.wobble - 9.0 * d.wobble_v) * STEP;
            d.wobble += d.wobble_v * STEP;
            let sag = (a / (14.0 * s)).min(1.0) * 0.12;
            let ease = 1.0 - (-STEP / 0.09).exp();
            let w = d.wobble.clamp(-0.35, 0.35);
            d.up += (1.0 + sag + 1.15 * speed + w * 0.6 - d.up) * ease;
            d.down += (1.0 + 0.4 * sag + 0.10 * speed - w * 0.5 - d.down) * ease;
            d.tail += (0.50 * speed + 0.4 * sag - d.tail) * ease;
            let lean = if d.vy > 8.0 * s { (d.vx / d.vy).clamp(-0.6, 0.6) } else { 0.0 };
            d.lean += (lean - d.lean) * ease * 0.6;
        }
    }

    /// Broad phase over a uniform grid, in stable id order, then capillary exchange.
    fn coalesce(&mut self) {
        let n = self.drops.len();
        if n < 2 {
            self.contacts.clear();
            return;
        }
        let s = self.scale;
        let cell = 36.0 * s;
        let (gw, gh) = ((self.w / cell) as i32 + 3, (self.h / cell) as i32 + 3);
        let at = |x: f64, y: f64| {
            let cx = ((x as f32 / cell) as i32 + 1).clamp(0, gw - 1);
            let cy = ((y as f32 / cell) as i32 + 1).clamp(0, gh - 1);
            (cx, cy)
        };
        let mut start = vec![0u32; (gw * gh) as usize + 1];
        for d in &self.drops {
            let (cx, cy) = at(d.x, d.y);
            start[(cy * gw + cx) as usize + 1] += 1;
        }
        for i in 1..start.len() {
            start[i] += start[i - 1];
        }
        let mut fill = start.clone();
        let mut items = vec![0u32; n];
        for (i, d) in self.drops.iter().enumerate() {
            let (cx, cy) = at(d.x, d.y);
            let slot = &mut fill[(cy * gw + cx) as usize];
            items[*slot as usize] = i as u32;
            *slot += 1;
        }
        let radii: Vec<f32> = self.drops.iter().map(Drop::radius).collect();
        let largest = radii.iter().fold(0.0f32, |a, b| a.max(*b));
        let mut pairs: Vec<(usize, usize)> = Vec::new();
        for i in 0..n {
            let a = radii[i];
            // Two specks at rest cannot start touching; whoever moves or grows does the asking.
            if a < 2.5 * s && !self.free {
                continue;
            }
            let reach = a * self.drops[i].up.max(1.0) + largest * 2.2 + s;
            let (cx, cy) = at(self.drops[i].x, self.drops[i].y);
            let r = (reach / cell).ceil() as i32;
            for y in (cy - r).max(0)..=(cy + r).min(gh - 1) {
                for x in (cx - r).max(0)..=(cx + r).min(gw - 1) {
                    let c = (y * gw + x) as usize;
                    for &j in &items[start[c] as usize..start[c + 1] as usize] {
                        let j = j as usize;
                        let asks_too = radii[j] >= 2.5 * s || self.free;
                        if j == i || (asks_too && j < i) {
                            continue;
                        }
                        let (dx, dy) = ((self.drops[j].x - self.drops[i].x) as f32, (self.drops[j].y - self.drops[i].y) as f32);
                        let gap = (dx * dx + dy * dy).sqrt()
                            - self.drops[i].reach(a, dx, dy)
                            - self.drops[j].reach(radii[j], -dx, -dy);
                        // Touching means touching: no pull across dry glass.
                        if gap < 0.4 * s {
                            pairs.push((i.min(j), i.max(j)));
                        }
                    }
                }
            }
        }
        pairs.sort_unstable();
        pairs.dedup();
        let mut contacts = BTreeMap::new();
        for (i, j) in pairs {
            if self.drops[i].m <= 0.0 || self.drops[j].m <= 0.0 {
                continue;
            }
            let key = (self.drops[i].id, self.drops[j].id);
            let age = self.contacts.get(&key).copied().unwrap_or(0.0) + STEP;
            contacts.insert(key, age);
            // Laplace pressure is higher in the smaller drop, so it empties into the larger one.
            let (big, small) = if self.drops[i].m >= self.drops[j].m { (i, j) } else { (j, i) };
            self.exchange(big, small, radii[small], age);
        }
        self.contacts = contacts;
        self.drops.retain(|d| d.m > 0.0);
    }

    fn exchange(&mut self, big: usize, small: usize, small_radius: f32, age: f32) {
        let (b, s) = (self.drops[big].clone(), self.drops[small].clone());
        let (mb, ms) = (b.m, s.m);
        let (dx, dy) = ((s.x - b.x) as f32, (s.y - b.y) as f32);
        let dist = (dx * dx + dy * dy).sqrt().max(1e-3);
        // Capillary time grows with size (sqrt(rho L^3 / gamma)), slowed for the eye.
        let size = small_radius / (5.0 * self.scale);
        let tau = 0.055 + 0.085 * size.powf(1.5).min(3.0);
        let open = (age / (0.6 * tau)).min(1.0);
        // Pull along the line of centres: equal and opposite impulses.
        let mu = (mb * ms / (mb + ms)) as f32;
        let closing = -((s.vx - b.vx) * dx + (s.vy - b.vy) * dy) / dist;
        let wanted = 0.55 * dist / tau * open;
        let impulse = mu * (wanted - closing).max(0.0) * (1.0 - (-STEP / 0.035).exp());
        let (jx, jy) = (impulse * dx / dist, impulse * dy / dist);
        let mut moved = ms * (1.0 - (-(STEP * open / tau) as f64 * (1.0 + 2.0 * (1.0 - ms / mb))).exp());
        if ms - moved < 0.01 * mb || ms - moved < cap_volume() as f64 * (0.7 * self.scale as f64).powi(3) {
            moved = ms;
            self.merges += 1;
        }
        let total = mb + moved;
        let (sv, bv) = ((s.vx - jx / ms as f32, s.vy - jy / ms as f32), (b.vx + jx / mb as f32, b.vy + jy / mb as f32));
        let share = moved / total;
        let d = &mut self.drops[big];
        d.vx = bv.0 + (sv.0 - bv.0) * share as f32;
        d.vy = bv.1 + (sv.1 - bv.1) * share as f32;
        d.x += (s.x - b.x) * share;
        d.y += (s.y - b.y) * share;
        d.m = total;
        // Swallowing something noticeable sets the surface ringing.
        d.wobble_v += 5.0 * share as f32 * if dy.abs() > dx.abs() { 1.0 } else { -1.0 };
        let e = &mut self.drops[small];
        e.vx = sv.0;
        e.vy = sv.1;
        e.m = ms - moved;
    }

    fn motion(&mut self) {
        let s = self.scale;
        let cell = FILM_CELL * s;
        let mut beads: Vec<(f64, f64, f64)> = Vec::new();
        for d in &mut self.drops {
            let (dx, dy) = (d.vx as f64 * STEP as f64, d.vy as f64 * STEP as f64);
            d.x += dx;
            d.y += dy;
            let travelled = (dx * dx + dy * dy).sqrt() as f32;
            if self.free || d.pinned || travelled < 1e-3 {
                continue;
            }
            let a = d.radius();
            // Wet the glass behind, and drink the film ahead.
            let ahead = cell_index(d.x, d.y + (a * d.down) as f64, cell, self.film_w, self.film_h);
            let drink = self.film[ahead] * 0.25;
            self.film[ahead] -= drink;
            let wet = ((0.34 * s * 1.25 * a * travelled) as f64).min(0.02 * d.m);
            d.m += drink - wet;
            let top = d.y - (0.7 * a * d.up) as f64;
            let across = [-0.45f32, 0.0, 0.45];
            for o in across {
                let c = cell_index(d.x + (o * a) as f64, top, cell, self.film_w, self.film_h);
                self.film[c] += wet / across.len() as f64;
            }
            self.film_live = true;
            d.trail -= travelled;
            if d.trail <= 0.0 {
                // The rivulet breaks into beads (Rayleigh-Plateau), unevenly.
                let r = a * (0.13 + 0.20 * fract(d.seed * 7.13 + d.y as f32 * 0.37));
                d.trail = a * (1.1 + 4.2 * fract(d.seed * 3.7 + d.y as f32 * 0.113));
                let m = (cap_volume() * r.powi(3)) as f64;
                let side = (fract(d.y as f32 * 0.71 + d.seed) - 0.5) * 0.7 * a;
                if r > 0.9 * s && m < 0.05 * d.m {
                    d.m -= m;
                    beads.push((d.x + side as f64 - (d.lean * a * d.up) as f64, d.y - (a * d.up + r + 1.5 * s) as f64, m));
                }
            }
        }
        for (x, y, m) in beads {
            self.insert(x, y, m, 0.0, 0.0);
        }
        let (w, h) = (self.w as f64, self.h as f64);
        let mut lost = 0.0;
        self.drops.retain(|d| {
            let r = (d.radius() * 2.5) as f64;
            let inside = d.y - r < h && d.x > -r && d.x < w + r && d.y > -r - 40.0;
            if !inside {
                lost += d.m;
            }
            inside
        });
        self.ledger.drained += lost;
    }

    /// Conservative thin film: downhill flux ~h^3, lateral relaxation, evaporation. Runs at 60 Hz.
    fn film_step(&mut self, drying: f32) {
        if !self.film_live || self.steps % 2 == 1 {
            return;
        }
        let dt = 2.0 * STEP as f64;
        let s = self.scale as f64;
        let area = (FILM_CELL as f64 * s).powi(2);
        let dry = 0.020 * s * dt * area * drying as f64;
        let (w, h) = (self.film_w, self.film_h);
        let mut live = false;
        let (mut gone, mut drained) = (0.0, 0.0);
        for y in (0..h).rev() {
            for x in 0..w {
                let i = y * w + x;
                let mut m = self.film[i];
                if m <= 0.0 {
                    continue;
                }
                live = true;
                let lost = dry.min(m);
                m -= lost;
                gone += lost;
                let thick = m / area / s;
                // Speed 26 h^2 px/s in cells per step, CFL-limited.
                let flux = m * (26.0 * thick * thick * dt / FILM_CELL as f64).min(0.45);
                m -= flux;
                if y + 1 < h { self.film[i + w] += flux } else { drained += flux }
                if x + 1 < w {
                    let even = 0.02 * (m - self.film[i + 1]);
                    if even > 0.0 {
                        m -= even;
                        self.film[i + 1] += even;
                    }
                }
                self.film[i] = m;
            }
        }
        self.film_live = live;
        self.ledger.evaporated += gone;
        self.ledger.drained += drained;
    }

    fn evaporate(&mut self, drying: f32) {
        // Loss follows the contact line, so specks vanish first.
        let rate = 0.42 * (self.scale * self.scale * STEP) * drying;
        let floor = (cap_volume() * (0.45 * self.scale).powi(3)) as f64;
        let mut gone = 0.0;
        for d in &mut self.drops {
            let mut lost = (rate * d.radius()) as f64;
            if d.m - lost < floor {
                lost = d.m;
            }
            d.m -= lost;
            gone += lost;
        }
        self.ledger.evaporated += gone;
        self.drops.retain(|d| d.m > 0.0);
    }

    /// Interpolated render state. Clusters and stretched drops get a volume correction.
    pub fn snapshot(&self, out: &mut Vec<GpuDrop>) {
        out.clear();
        let t = (self.debt / STEP).clamp(0.0, 1.0) as f64;
        out.extend(self.drops.iter().map(|d| {
            let a = d.radius();
            GpuDrop {
                x: (d.prev.0 + (d.x - d.prev.0) * t) as f32,
                y: (d.prev.1 + (d.y - d.prev.1) * t) as f32,
                a, fac: 1.0, up: d.up, down: d.down, tail: d.tail, lean: d.lean, seed: d.seed,
                irregular: (a / (4.0 * self.scale)).min(1.0), pad: [0.0; 2],
            }
        }));
        let index: BTreeMap<u32, usize> = self.drops.iter().enumerate().map(|(i, d)| (d.id, i)).collect();
        let mut root: Vec<usize> = (0..out.len()).collect();
        fn find(root: &mut [usize], mut i: usize) -> usize {
            while root[i] != i {
                root[i] = root[root[i]];
                i = root[i];
            }
            i
        }
        for (a, b) in self.contacts.keys() {
            if let (Some(&a), Some(&b)) = (index.get(a), index.get(b)) {
                let (a, b) = (find(&mut root, a), find(&mut root, b));
                root[a.max(b)] = a.min(b);
            }
        }
        let mut groups: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
        for i in 0..out.len() {
            let r = find(&mut root, i);
            if r != i || out[i].a > 3.0 * self.scale {
                groups.entry(r).or_default().push(i);
            }
        }
        for (r, mut members) in groups {
            if !members.contains(&r) {
                members.push(r);
            }
            // The correction depends on shape only and integrating it is the costliest part of a frame,
            // so it is redone when the outline has visibly changed.
            let (home, size) = (out[r], out[r].a);
            let shape: f32 = members.iter().map(|&i| {
                let d = &out[i];
                d.up + 2.0 * d.down + 3.0 * d.tail + 5.0 * d.lean + (3.0 * d.a + 4.0 * (d.x - home.x) + 5.0 * (d.y - home.y)) / size
            }).sum();
            let (mut fac, known) = self.drops[r].fac.get();
            if (shape - known).abs() > 0.03 * members.len() as f32 {
                let parts: Vec<GpuDrop> = members.iter().map(|&i| out[i]).collect();
                let mass: f64 = members.iter().map(|&i| self.drops[i].m).sum();
                fac = (mass as f32 / volume(&parts, self.k(), 22)).clamp(0.5, 2.0);
                self.drops[r].fac.set((fac, shape));
            }
            for i in members {
                out[i].fac = fac;
            }
        }
    }

    pub fn k(&self) -> f32 {
        K / self.scale
    }

    /// Film thickness as UNORM16 (65535 = 2 reference pixels).
    pub fn film_texture(&self, out: &mut Vec<u16>) -> bool {
        let to = 65535.0 / (2.0 * self.scale as f64 * (FILM_CELL as f64 * self.scale as f64).powi(2));
        out.clear();
        out.extend(self.film.iter().map(|m| (m * to).min(65535.0) as u16));
        self.film_live
    }

    pub fn film(&self) -> &[f64] {
        &self.film
    }
    pub fn film_live(&self) -> bool {
        self.film_live
    }
    pub fn film_cell(&self) -> f32 {
        FILM_CELL * self.scale
    }
}

/// Integral of the shared surface over the group's bounding box.
pub fn volume(parts: &[GpuDrop], k: f32, cells: usize) -> f32 {
    let (mut x0, mut y0, mut x1, mut y1) = (f32::MAX, f32::MAX, f32::MIN, f32::MIN);
    for d in parts {
        let side = d.a * (1.15 + d.lean.abs() * d.up);
        x0 = x0.min(d.x - side);
        x1 = x1.max(d.x + side);
        y0 = y0.min(d.y - 1.12 * d.a * d.up);
        y1 = y1.max(d.y + 1.12 * d.a * d.down);
    }
    let (sx, sy) = ((x1 - x0) / cells as f32, (y1 - y0) / cells as f32);
    let mut sum = 0.0;
    for j in 0..cells {
        for i in 0..cells {
            sum += surface(parts, x0 + (i as f32 + 0.5) * sx, y0 + (j as f32 + 0.5) * sy, k);
        }
    }
    (sum * sx * sy).max(1e-6)
}

fn fract(x: f32) -> f32 {
    x - x.floor()
}

fn cell_index(x: f64, y: f64, cell: f32, w: usize, h: usize) -> usize {
    let cx = ((x / cell as f64).max(0.0) as usize).min(w - 1);
    let cy = ((y / cell as f64).max(0.0) as usize).min(h - 1);
    cy * w + cx
}

fn value_noise(x: f32, y: f32) -> f32 {
    let (xi, yi) = (x.floor(), y.floor());
    let (fx, fy) = (x - xi, y - yi);
    let (ux, uy) = (fx * fx * (3.0 - 2.0 * fx), fy * fy * (3.0 - 2.0 * fy));
    let h = |x: f32, y: f32| {
        let n = (x as i32).wrapping_mul(374761393).wrapping_add((y as i32).wrapping_mul(668265263)) as u32;
        let n = (n ^ (n >> 13)).wrapping_mul(1274126177);
        ((n ^ (n >> 16)) & 0xFFFF) as f32 / 65535.0
    };
    let a = h(xi, yi) + (h(xi + 1.0, yi) - h(xi, yi)) * ux;
    let b = h(xi, yi + 1.0) + (h(xi + 1.0, yi + 1.0) - h(xi, yi + 1.0)) * ux;
    a + (b - a) * uy
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    const DRY: Rain = Rain { rate: 0.0, size: 0.5, wind: 0.0, drying: 0.0 };
    const STORM: Rain = Rain { rate: 1.0, size: 1.0, wind: 0.3, drying: 1.0 };

    fn lab() -> Water {
        let mut w = Water::new(1920, 1080, 7);
        w.free = true;
        w
    }
    fn momentum(w: &Water) -> (f64, f64, f64, f64, f64) {
        w.drops.iter().fold((0.0, 0.0, 0.0, 0.0, 0.0), |t, d| {
            (t.0 + d.m, t.1 + d.m * d.x, t.2 + d.m * d.y, t.3 + d.m * d.vx as f64, t.4 + d.m * d.vy as f64)
        })
    }

    #[test]
    fn a_lone_drop_is_a_spherical_cap_with_its_own_volume() {
        for r in [4.0f32, 12.0, 25.0] {
            let mut w = lab();
            w.add(500.0, 500.0, r, 0.0, 0.0);
            let mut g = vec![];
            w.snapshot(&mut g);
            g[0].fac = 1.0;
            g[0].irregular = 0.0;
            let v = volume(&g, K, 200);
            assert!((v / w.drops[0].m as f32 - 1.0).abs() < 0.02, "{r}: {v}");
            assert!(field(&g[0], 500.0 + r, 500.0).abs() < 1e-3);
        }
    }

    #[test]
    fn package_merge_oracle_mass_centre_and_momentum() {
        let doc: Value = serde_json::from_str(include_str!("../fixtures/fluid_cases.json")).unwrap();
        for case in doc["cases"].as_array().unwrap().iter().filter(|c| c["drops"].is_array()) {
            let mut w = lab();
            for d in case["drops"].as_array().unwrap() {
                let f = |k: &str| d[k].as_f64().unwrap();
                // Fixture units are arbitrary: scale so that the drops touch.
                let r = ((f("m") * 60.0) as f32 / cap_volume()).cbrt();
                w.add(900.0 + f("x") as f32 * 1.6, 500.0 + f("y") as f32 * 1.6, r, f("vx") as f32, f("vy") as f32);
            }
            let before = momentum(&w);
            for _ in 0..600 {
                w.step(DRY);
            }
            let after = momentum(&w);
            assert_eq!(w.drops.len(), 1, "{}", case["id"]);
            for (a, b) in [(before.0, after.0), (before.3, after.3), (before.4, after.4)] {
                assert!((a - b).abs() < 1e-3 * before.0, "{} {before:?} {after:?}", case["id"]);
            }
            // The centre moves only with the (conserved) mean velocity.
            let t = 600.0 * STEP as f64;
            assert!((after.1 - before.1 - before.3 * t).abs() / before.0 < 0.05);
            assert!((after.2 - before.2 - before.4 * t).abs() / before.0 < 0.05);
        }
    }

    /// Follow a merge frame by frame: rendered volume within 5% and no visible jump.
    fn watch_merge(radii: &[(f32, f32, f32)]) {
        let mut w = lab();
        for &(x, y, r) in radii {
            w.add(x, y, r, 0.0, 0.0);
        }
        let (mut g, mut last, mut frames) = (vec![], None::<f32>, 0);
        let wet = |g: &[GpuDrop]| {
            let mut n = 0;
            for y in 0..140 {
                for x in 0..180 {
                    n += (surface(g, 410.0 + x as f32, 430.0 + y as f32, K) > 0.0) as u32;
                }
            }
            n as f32
        };
        for _ in 0..240 {
            w.advance(1.0 / 60.0, DRY);
            w.snapshot(&mut g);
            let v = volume(&g, K, 160);
            assert!((v / w.mass() as f32 - 1.0).abs() < 0.05, "frame {frames}: {} drops {}", v / w.mass() as f32, g.len());
            let area = wet(&g);
            if let Some(l) = last {
                assert!((area - l).abs() / l < 0.09, "jump at {frames}: {l} -> {area}");
            }
            last = Some(area);
            frames += 1;
        }
        assert_eq!(w.drops.len(), 1);
        assert!(w.imbalance() < 1e-9);
    }

    #[test]
    fn two_drops_merge_smoothly() {
        watch_merge(&[(480.0, 500.0, 14.0), (508.0, 500.0, 14.0)]);
        watch_merge(&[(480.0, 500.0, 18.0), (504.0, 503.0, 7.0)]);
    }

    #[test]
    fn three_drops_merge_smoothly() {
        watch_merge(&[(480.0, 500.0, 13.0), (505.0, 500.0, 12.0), (492.0, 521.0, 12.0)]);
    }

    #[test]
    fn dry_glass_separates_drops() {
        let mut w = lab();
        w.add(500.0, 500.0, 10.0, 0.0, 0.0);
        w.add(521.5, 500.0, 10.0, 0.0, 0.0);
        for _ in 0..1200 {
            w.step(DRY);
        }
        assert_eq!(w.drops.len(), 2);
        assert!(w.drops.iter().all(|d| d.vx == 0.0 && d.vy == 0.0));
    }

    #[test]
    fn a_fed_drop_unpins_slides_and_leaves_film_and_beads() {
        let mut w = Water::new(1920, 1080, 3);
        w.add(600.0, 300.0, 6.0, 0.0, 0.0);
        for _ in 0..240 {
            w.step(DRY);
        }
        assert!(w.drops[0].pinned && (w.drops[0].y - 300.0).abs() < 1.0, "small drops hold");
        for i in 0..10 {
            w.add(600.0 + (i as f32 - 4.5) * 2.0, 296.0 + (i % 3) as f32 * 3.0, 5.0, 0.0, 0.0);
        }
        for _ in 0..240 {
            w.step(DRY);
        }
        let lead = w.drops.iter().max_by(|a, b| a.m.total_cmp(&b.m)).unwrap();
        assert!(lead.y > 330.0, "{lead:?}");
        assert!(w.film.iter().sum::<f64>() > 0.0 && w.drops.len() > 1);
        assert!(w.film.iter().all(|m| *m >= 0.0));
        assert!(w.imbalance() < 1e-9);
    }

    #[test]
    fn storm_balances_its_mass() {
        let mut w = Water::new(1366, 768, 11);
        for _ in 0..(60 * 60) {
            w.advance(1.0 / 60.0, STORM);
        }
        assert!(w.merges > 20 && w.drops.len() > 100, "{} {}", w.merges, w.drops.len());
        assert!(w.ledger.drained > 0.0 && w.ledger.evaporated > 0.0);
        assert!(w.imbalance() < 1e-4, "{}", w.imbalance());
        assert!(w.drops.iter().all(|d| d.m > 0.0 && d.x.is_finite() && d.y.is_finite()));
    }

    #[test]
    fn frame_rate_does_not_change_the_physics() {
        let run = |fps: u32| {
            let mut w = Water::new(1366, 768, 5);
            for _ in 0..fps * 6 {
                w.advance(1.0 / fps as f32, STORM);
            }
            w
        };
        let (a, b, c) = (run(30), run(60), run(120));
        for other in [&b, &c] {
            assert!(a.steps.abs_diff(other.steps) <= 2);
            assert!((a.mass() / other.mass() - 1.0).abs() < 0.01);
        }
    }

    #[test]
    fn a_stall_does_not_replay_minutes() {
        let mut w = Water::new(800, 600, 5);
        w.advance(600.0, STORM);
        assert_eq!(w.steps, MAX_STEPS as u64);
        assert!(w.dropped_time > 0.5);
    }
}
