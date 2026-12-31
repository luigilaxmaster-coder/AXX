//! Everything in a scene that has memory: wind, glass water, lightning, splashes and settled snow.
//! Pure and deterministic for a given seed and sequence of steps.
use crate::domain::{Envelope, ScenePlan, smooth};
use crate::water::{Rain, Rng, Water};

/// Visible top edge of a window, in surface pixels.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Edge {
    pub id: isize,
    pub x0: f32,
    pub x1: f32,
    pub y: f32,
    /// Left side of the owning window: snow travels with it.
    pub origin: f32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Segment {
    pub a: [f32; 2],
    pub b: [f32; 2],
    pub width: f32,
    pub bright: f32,
    pub u: f32,
    /// 0 lightning, 1 splash droplet.
    pub kind: f32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct LedgeColumn {
    pub x: f32,
    pub w: f32,
    pub y: f32,
    pub h0: f32,
    pub h1: f32,
    pub seed: f32,
    pub pad: [f32; 2],
}

struct Splash {
    p: [f32; 2],
    v: [f32; 2],
    life: f32,
    size: f32,
}

struct Ledge {
    edge: Edge,
    /// Height per column across the whole window width.
    heights: Vec<f32>,
}

const COLUMN: f32 = 9.0;

pub struct Stage {
    pub plan: ScenePlan,
    pub w: f32,
    pub h: f32,
    pub t: f32,
    /// Integrated drift in heights, now and one frame ago.
    pub drift: f32,
    pub drift_prev: f32,
    pub gust: f32,
    pub water: Option<Water>,
    splashes: Vec<Splash>,
    ledges: Vec<Ledge>,
    bolt: Vec<Segment>,
    strike: f32,
    next_strike: f32,
    pub flash: [f32; 4],
    rng: Rng,
    splash_due: f32,
}

impl Stage {
    pub fn new(mut plan: ScenePlan, w: u32, h: u32) -> Self {
        if plan.reduced_motion {
            // Keep the weather, drop the agitation.
            let l = &mut plan.look;
            l.wind *= 0.25;
            for v in [&mut l.rain, &mut l.snow, &mut l.leaves, &mut l.dust, &mut l.glass] {
                *v *= 0.4;
            }
            plan.flashes = false;
        }
        let water = (plan.look.glass > 0.0).then(|| Water::new(w, h, plan.seed));
        let mut rng = Rng::new(plan.seed ^ 0x51A6E);
        let next_strike = plan.duration * rng.range(0.24, 0.32);
        Self {
            w: w as f32, h: h as f32, t: 0.0, drift: plan.seed as f32 % 97.0, drift_prev: plan.seed as f32 % 97.0,
            gust: 0.0, water, splashes: vec![], ledges: vec![], bolt: vec![], strike: f32::MAX, next_strike,
            flash: [0.0; 4], rng, splash_due: 0.0, plan,
        }
    }

    pub fn envelope(&self) -> Envelope {
        self.plan.envelope(self.t)
    }

    pub fn finished(&self) -> bool {
        self.t >= self.plan.until.unwrap_or(if self.plan.endless { f32::MAX } else { self.plan.duration })
    }

    pub fn advance(&mut self, dt: f32, edges: &[Edge]) {
        let dt = dt.clamp(0.0, 0.1);
        self.t += dt;
        let (look, env) = (self.plan.look, self.envelope());
        // One wind for the whole scene: slow breathing plus gusts that grow with its strength.
        let wave = |f: f32, o: f32| (self.t * f + o).sin();
        let breath = 0.5 * wave(0.37, self.plan.seed as f32) + 0.3 * wave(0.91, 1.7) + 0.2 * wave(1.83, 4.1);
        self.gust = look.wind * (1.0 + breath * (0.25 + 0.65 * look.wind.abs()));
        self.drift_prev = self.drift;
        self.drift += self.gust * 0.55 * dt;
        if let Some(water) = &mut self.water {
            let leaving = 1.0 - env.glass;
            let drying = if self.plan.until.is_some() || (self.t > self.plan.duration * 0.5 && !self.plan.endless) { 1.0 + 9.0 * leaving } else { 1.0 };
            water.advance(dt, Rain { rate: look.glass * env.fall * self.plan.intensity * 1.25, size: look.drop_size, wind: self.gust, drying });
        }
        self.lightning(dt, look.lightning * env.sky);
        self.splash(dt, look.rain * env.fall * self.plan.intensity, edges);
        self.settle(dt, look.snow, env, edges);
    }

    fn lightning(&mut self, dt: f32, amount: f32) {
        if amount <= 0.01 {
            self.flash[3] = 0.0;
            self.bolt.clear();
            return;
        }
        if self.t >= self.next_strike {
            self.next_strike = self.t + self.rng.range(3.6, 7.5);
            self.strike = 0.0;
            let aspect = self.w / self.h;
            let x = self.rng.range(0.16, 0.84) * aspect;
            let reach = self.plan.look.cloud_reach;
            self.flash = [x, reach * self.rng.range(0.35, 0.8), 0.45, 0.0];
            self.bolt.clear();
            let end = [x + self.rng.range(-0.16, 0.16), self.rng.range(0.42, 0.66)];
            self.branch([x, reach * 0.25], end, 0.0015, 1.0, 0);
        }
        self.strike += dt;
        // Rise and fall slowly enough to read as light inside the cloud, never as a strobe.
        let (rise, fall) = if self.plan.flashes { (0.05, 0.28) } else { (0.16, 0.60) };
        let pulse = smooth(self.strike / rise) * (-(self.strike - rise).max(0.0) / fall).exp();
        self.flash[3] = pulse * amount * if self.plan.flashes { 1.9 } else { 1.0 };
        if self.strike > fall * 6.0 {
            self.bolt.clear();
        }
    }

    fn branch(&mut self, a: [f32; 2], b: [f32; 2], width: f32, bright: f32, depth: u32) {
        let mut line = vec![a, b];
        let mut kick = ((b[0] - a[0]).powi(2) + (b[1] - a[1]).powi(2)).sqrt() * 0.16;
        for _ in 0..(6 - depth.min(2)) {
            let mut next = Vec::with_capacity(line.len() * 2);
            for p in line.windows(2) {
                let (dx, dy) = (p[1][0] - p[0][0], p[1][1] - p[0][1]);
                let l = (dx * dx + dy * dy).sqrt().max(1e-5);
                let k = self.rng.range(-1.0, 1.0) * kick;
                next.push(p[0]);
                next.push([(p[0][0] + p[1][0]) * 0.5 - dy / l * k, (p[0][1] + p[1][1]) * 0.5 + dx / l * k]);
            }
            next.push(*line.last().unwrap());
            line = next;
            kick *= 0.54;
        }
        let n = line.len() as f32;
        for (i, p) in line.windows(2).enumerate() {
            let u = i as f32 / n;
            self.bolt.push(Segment { a: p[0], b: p[1], width: width * (1.0 - 0.65 * u), bright: bright * (1.0 - 0.55 * u), u, kind: 0.0 });
            if depth < 2 && u > 0.12 && self.rng.f() < 0.10 / (1.0 + depth as f32) {
                let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
                let (turn, len) = (self.rng.range(-0.8, 0.8), self.rng.range(0.16, 0.42) * (1.0 - u));
                let end = [p[1][0] + (dx * turn.cos() - dy * turn.sin()) * len, p[1][1] + (dx * turn.sin() + dy * turn.cos()) * len];
                self.branch(p[1], end, width * 0.55, bright * 0.5, depth + 1);
            }
        }
    }

    fn splash(&mut self, dt: f32, rain: f32, edges: &[Edge]) {
        let total: f32 = edges.iter().map(|e| e.x1 - e.x0).sum::<f32>() / self.h;
        self.splash_due += rain * total * 46.0 * dt;
        while self.splash_due >= 1.0 {
            self.splash_due -= 1.0;
            let mut at = self.rng.f() * total * self.h;
            let Some(e) = edges.iter().find(|e| {
                let hit = at < e.x1 - e.x0;
                if !hit {
                    at -= e.x1 - e.x0;
                }
                hit
            }) else { break };
            let (x, y) = ((e.x0 + at) / self.h, e.y / self.h);
            for _ in 0..2 + (self.rng.f() * 3.0) as u32 {
                let (angle, speed) = (self.rng.range(-1.15, 1.15), self.rng.range(0.10, 0.30));
                let size = self.rng.range(0.0005, 0.0012);
                self.splashes.push(Splash { p: [x, y], v: [angle.sin() * speed + self.gust * 0.06, -angle.cos() * speed], life: 0.0, size });
            }
        }
        for s in &mut self.splashes {
            s.life += dt;
            s.v[1] += 1.9 * dt;
            s.p[0] += s.v[0] * dt;
            s.p[1] += s.v[1] * dt;
        }
        self.splashes.retain(|s| s.life < 0.42);
    }

    fn settle(&mut self, dt: f32, snow: f32, env: Envelope, edges: &[Edge]) {
        if snow <= 0.0 {
            return;
        }
        for e in edges {
            let columns = (((e.x1 - e.origin) / COLUMN).ceil() as usize).clamp(1, 1024);
            match self.ledges.iter_mut().find(|l| l.edge.id == e.id && (l.edge.x0 - l.edge.origin - e.x0 + e.origin).abs() < 2.0) {
                Some(l) => {
                    l.edge = *e;
                    l.heights.resize(columns, 0.0);
                }
                None => self.ledges.push(Ledge { edge: *e, heights: vec![0.0; columns] }),
            }
        }
        for l in &mut self.ledges {
            let here = edges.iter().any(|e| *e == l.edge);
            let first = ((l.edge.x0 - l.edge.origin) / COLUMN).max(0.0) as usize;
            let n = l.heights.len();
            for i in first..n {
                // Uneven supply, thinner near the ends where it falls off.
                let x = i as f32 * 0.31 + l.edge.id as f32 % 13.0;
                let supply = 0.65 + 0.25 * x.sin() + 0.20 * (x * 2.7).sin();
                let end = ((i - first).min(n - 1 - i) as f32 / 5.0).min(1.0);
                let grow = if here { snow * env.fall * supply * end * 0.0011 } else { -0.03 };
                let melt = 0.010 * (1.0 - env.sky);
                l.heights[i] = (l.heights[i] + (grow - melt) * dt).clamp(0.0, 0.014);
            }
            for i in first + 1..n.saturating_sub(1) {
                let even = (l.heights[i - 1] + l.heights[i + 1]) * 0.5 - l.heights[i];
                l.heights[i] += even * (dt * 1.5).min(0.4);
            }
        }
        self.ledges.retain(|l| edges.contains(&l.edge) || l.heights.iter().any(|h| *h > 0.0));
    }

    pub fn segments(&self, out: &mut Vec<Segment>) {
        out.clear();
        if self.flash[3] > 0.004 {
            let visible = if self.plan.flashes { 1.0 } else { 0.62 };
            out.extend(self.bolt.iter().map(|s| Segment { bright: (s.bright * self.flash[3] * visible).min(1.0), ..*s }));
        }
        out.extend(self.splashes.iter().map(|s| Segment {
            a: [s.p[0] - s.v[0] * 0.012, s.p[1] - s.v[1] * 0.012],
            b: s.p, width: s.size, bright: 0.62 * (1.0 - s.life / 0.42), u: 0.0, kind: 1.0,
        }));
    }

    pub fn ledge_columns(&self, out: &mut Vec<LedgeColumn>) {
        out.clear();
        let k = 1.0 / self.h;
        for l in &self.ledges {
            let first = ((l.edge.x0 - l.edge.origin) / COLUMN).max(0.0) as usize;
            for i in first..l.heights.len().saturating_sub(1) {
                let (h0, h1) = (l.heights[i], l.heights[i + 1]);
                if h0 + h1 > 0.0006 {
                    let x = (l.edge.origin + i as f32 * COLUMN) * k;
                    out.push(LedgeColumn { x, w: COLUMN * k, y: l.edge.y * k, h0, h1, seed: (l.edge.id % 991) as f32, pad: [0.0; 2] });
                }
            }
        }
        out.truncate(4096);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::domain::{Layers, Look, Scene};

    fn stage(scene: Scene) -> Stage {
        Stage::new(ScenePlan::new(scene, Look::of(scene, &Layers::default()), 9, 22.0, 0.75), 1366, 768)
    }
    const EDGE: Edge = Edge { id: 5, x0: 200.0, x1: 900.0, y: 300.0, origin: 200.0 };

    #[test]
    fn same_seed_same_scene() {
        let run = || {
            let mut s = stage(Scene::Storm);
            let (mut segs, mut out) = (vec![], vec![]);
            for _ in 0..600 {
                s.advance(1.0 / 60.0, &[EDGE]);
                s.segments(&mut segs);
                out.push((segs.len(), s.drift, s.flash[3]));
            }
            (out, s.water.unwrap().mass())
        };
        assert_eq!(run(), run());
    }

    #[test]
    fn lightning_is_gradual_and_spaced() {
        let mut s = stage(Scene::Storm);
        let (mut last, mut peaks, mut up) = (0.0f32, 0, false);
        for _ in 0..22 * 60 {
            s.advance(1.0 / 60.0, &[]);
            let f = s.flash[3];
            assert!((f - last).abs() < 0.28, "{last} -> {f}");
            if up && f < last { peaks += 1; }
            up = f > last;
            last = f;
        }
        assert!((1..=7).contains(&peaks), "{peaks}");
    }

    #[test]
    fn snow_follows_its_window_and_melts_when_it_goes() {
        let mut s = stage(Scene::Snow);
        for _ in 0..600 {
            s.advance(1.0 / 60.0, &[EDGE]);
        }
        let mut c = vec![];
        s.ledge_columns(&mut c);
        let before: f32 = c.iter().map(|c| c.h0).sum();
        assert!(before > 0.0);
        let moved = Edge { x0: 260.0, x1: 960.0, y: 340.0, origin: 260.0, ..EDGE };
        s.advance(1.0 / 60.0, &[moved]);
        s.ledge_columns(&mut c);
        assert!((c.iter().map(|c| c.h0).sum::<f32>() - before).abs() < before * 0.05);
        assert!((c[0].y * 768.0 - 340.0).abs() < 0.1);
        for _ in 0..90 {
            s.advance(1.0 / 60.0, &[]);
        }
        s.ledge_columns(&mut c);
        assert!(c.is_empty());
    }

    #[test]
    fn reduced_motion_calms_everything() {
        let mut p = ScenePlan::new(Scene::Wind, Look::of(Scene::Wind, &Layers::default()), 1, 22.0, 0.75);
        p.reduced_motion = true;
        p.flashes = true;
        let s = Stage::new(p, 800, 600);
        assert!(s.plan.look.leaves < 0.5 && s.plan.look.wind < 0.3 && !s.plan.flashes);
    }
}
