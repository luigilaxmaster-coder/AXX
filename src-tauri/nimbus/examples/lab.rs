//! Laboratory: deterministic offscreen frames of any scene. Never touches the desktop.
//! lab <out-dir> <WxH> <tier 0-4> <scene[:t1,t2,...]>...   (writes premultiplied BGRA)
use axx_nimbus::{domain::*, render::*, stage::*};
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    let (w, h) = a[1].split_once('x').map(|(w, h)| (w.parse::<u32>().unwrap(), h.parse::<u32>().unwrap())).unwrap();
    let tier = TIERS[a[2].parse::<usize>().unwrap()];
    let started = std::time::Instant::now();
    let gpu = Gpu::new().unwrap();
    println!("{} init {:?}", gpu.adapter, started.elapsed());
    let bg = std::env::var("NIMBUS_BG").ok().map(|p| picture(&gpu, w, h, &std::fs::read(p).unwrap()).unwrap());
    let seed = std::env::var("NIMBUS_SEED").map_or(7, |s| s.parse().unwrap());
    let edges = if std::env::var("NIMBUS_EDGES").as_deref() == Ok("0") { vec![] } else { vec![Edge { id: 77, x0: w as f32 * 0.16, x1: w as f32 * 0.46, y: h as f32 * 0.62, origin: w as f32 * 0.16 }] };
    for arg in &a[3..] {
        let (id, times) = arg.split_once(':').unwrap_or((arg, "11"));
        let mut times: Vec<f32> = times.split(',').map(|t| t.parse().unwrap()).collect();
        let scene = Scene::parse(id).expect("scene");
        let mut plan = ScenePlan::new(scene, Look::of(scene, &Layers::default()), seed, 22.0, 0.75);
        plan.flashes = std::env::var("NIMBUS_FLASH").is_ok();
        let mut stage = Stage::new(plan, w, h);
        let mut canvas = Canvas::offscreen(&gpu, w, h).unwrap();
        let clock = std::time::Instant::now();
        let mut frames = 0;
        let (mut sim, mut draw) = (0.0f32, 0.0f32);
        while !times.is_empty() {
            let t = std::time::Instant::now();
            stage.advance(1.0 / 60.0, &edges);
            sim = sim.max(t.elapsed().as_secs_f32() * 1000.0);
            // Volumes only need enough history to converge before a capture.
            if times[0] - stage.t < 0.7 {
                let t = std::time::Instant::now();
                canvas.draw(&gpu, &stage, &tier, bg.as_ref()).unwrap();
                draw += t.elapsed().as_secs_f32() * 1000.0;
                frames += 1;
            }
            if stage.t >= times[0] {
                let pixels = canvas.read(&gpu).unwrap();
                canvas.draw(&gpu, &stage, &tier, bg.as_ref()).unwrap();
                assert!(pixels.chunks_exact(4).all(|p| p[0] <= p[3] && p[1] <= p[3] && p[2] <= p[3]), "{id}: not premultiplied");
                std::fs::write(format!("{}/{id}_{:05.2}.bgra", a[0], times[0]), &pixels).unwrap();
                times.remove(0);
            }
        }
        let water = stage.water.as_ref().map(|w| (w.drops().len(), w.merges, w.imbalance()));
        println!("{id} frames {frames} gpu {:.2} ms cpu draw {:.2} sim max {sim:.2} wall {:?} water {water:?} mem {} MiB", canvas.gpu_ms, draw / frames as f32, clock.elapsed(), canvas.memory() >> 20);
    }
}
