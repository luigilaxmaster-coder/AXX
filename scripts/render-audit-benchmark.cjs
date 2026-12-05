// Render a Magic Pen plan with Graphics V3: Hero PBR, Clay, Wireframe, Normals, Technical, 6-angle sheet, optional Macro shots, p50/p95 frame time, memory/dispose check, and GLB export.
const fs = require('node:fs'), path = require('node:path'), http = require('node:http');
const { execFileSync } = require('node:child_process');
const { chromium } = require(process.env.USERPROFILE + '/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

const planFile = path.resolve(process.argv[2]);
const tag = process.argv[3] || path.basename(planFile, '.json');
const macroArg = process.argv.indexOf('--macro');
const macroIds = macroArg >= 0 && process.argv[macroArg + 1] ? process.argv[macroArg + 1].split(',').filter(Boolean) : [];
const viewsArg = process.argv.indexOf('--views');
const extraViews = viewsArg >= 0 && process.argv[viewsArg + 1] ? process.argv[viewsArg + 1].split(',').filter(Boolean) : [];
const backdropArg = process.argv.indexOf('--backdrop');
const backdrop = backdropArg >= 0 && process.argv[backdropArg + 1] ? process.argv[backdropArg + 1] : null;
const studioMode = process.argv.includes('--studio');
const stressCycles = process.argv.includes('--stress') ? 5 : 1;

const base = path.resolve(__dirname, '../1.AXX');
const out = path.resolve('build/magic-pen-vie');
fs.mkdirSync(out, { recursive: true });

const raw = JSON.parse(fs.readFileSync(planFile, 'utf8'));
const plan = raw.plan || raw.presentation || raw;
if (!plan?.scene?.objects?.length) { console.error('No scene objects in', planFile); process.exit(1); }

(async () => {
  const server = http.createServer((req, res) => {
    if (req.url === '/') {
      res.setHeader('Content-Type', 'text/html');
      return res.end('<!doctype html><html><body style="margin:0;background:#121822"><div id="host" style="width:1200px;height:800px"></div></body></html>');
    }
    const file = path.resolve(base, '.' + decodeURIComponent(req.url.split('?')[0]));
    if (!file.startsWith(base + path.sep)) { res.writeHead(403); return res.end(); }
    try { res.setHeader('Content-Type', file.endsWith('.js') ? 'application/javascript' : 'text/plain'); res.end(fs.readFileSync(file)); }
    catch { res.writeHead(404); res.end(); }
  });
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.AXX_TEST_CHROMIUM,
    args: ['--use-gl=angle', '--use-angle=d3d11', '--enable-webgl', '--ignore-gpu-blocklist'],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto('http://127.0.0.1:' + server.address().port);

    const res = await page.evaluate(async ({ scene, macroIds, extraViews, studioMode, backdrop, stressCycles }) => {
      const runtime = await import('/scripts/spatial-scene.js');
      const host = document.getElementById('host');
      const heapMB = () => performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576 * 10) / 10 : null;
      const heapBefore = heapMB();
      const t0 = performance.now();
      const prepared = await runtime.prepareGeometry(scene);
      const compile_ms = performance.now() - t0;
      const tMount = performance.now();
      let viewer = runtime.mountScene(host, scene, { preparedGeometry: prepared });
      const mount_ms = performance.now() - tMount;
      const warmup_ms = await viewer.warmupAsync();
      const times = [];
      let qa;
      for (let i = 0; i < 20; i++) {
        const tf = performance.now();
        qa = viewer.qa();
        times.push(performance.now() - tf);
      }
      times.sort((a, b) => a - b);
      const p50_ms = times[Math.floor(times.length * 0.5)];
      const p95_ms = times[Math.floor(times.length * 0.95)];
      const p99_ms = times[times.length - 1];
      const tStudio0 = performance.now();
      const hero = studioMode && viewer.studioCapture ? viewer.studioCapture({ preset: 'hero', rgb: true, pixelRatio: 2, backdrop, bloom: true }) : viewer.snapshot();
      const studio_capture_ms = performance.now() - tStudio0;
      const clay = viewer.inspectionModeShot('clay');
      const wireframe = viewer.inspectionModeShot('wireframe');
      const normals = viewer.inspectionModeShot('normals');
      const technical = viewer.inspectionModeShot('technical');
      const sheet = viewer.inspectionSheet();
      const views = {};
      for (const v of extraViews) {
        if (!viewer.studioCapture) continue;
        if (v === 'rgb_off') views[v] = viewer.studioCapture({ preset: 'hero', rgb: false, pixelRatio: studioMode ? 2 : 1.5, backdrop, bloom: false });
        else if (v === 'exploded') views[v] = viewer.studioCapture({ preset: 'hero', rgb: true, exploded: true, pixelRatio: studioMode ? 2 : 1.5, backdrop, bloom: true });
        else if (v === 'section') views[v] = viewer.studioCapture({ preset: 'hero', rgb: true, section: { axis: 'x' }, pixelRatio: studioMode ? 2 : 1.5, backdrop, bloom: true });
        else if (v === 'macro') views[v] = viewer.studioCapture({ preset: 'macro', rgb: true, zoom: 0.72, pixelRatio: studioMode ? 2 : 1.5, backdrop, bloom: true });
        else views[v] = viewer.studioCapture({ preset: v, rgb: true, pixelRatio: studioMode ? 2 : 1.5, backdrop, bloom: true });
      }
      const macros = macroIds.length ? viewer.inspectionParts(macroIds) : [];
      const parts = viewer.geometrySnapshot({ assembled: true });
      viewer.dispose();
      for (let c = 1; c < stressCycles; c++) {
        const p2 = await runtime.prepareGeometry(scene);
        const v2 = runtime.mountScene(host, scene, { preparedGeometry: p2 });
        v2.qa();
        v2.dispose();
      }
      const heapAfter = heapMB();
      return {
        compile_ms, mount_ms, warmup_ms, p50_ms, p95_ms, p99_ms, studio_capture_ms, qa, hero, clay, wireframe, normals, technical, sheet, views, macros, parts,
        live_after_dispose: runtime.liveScenes(), stress_cycles: stressCycles, heap_before_mb: heapBefore, heap_after_mb: heapAfter,
      };
    }, { scene: plan.scene, macroIds, extraViews, studioMode, backdrop, stressCycles });

    fs.writeFileSync(path.join(out, `${tag}-hero.png`), Buffer.from(res.hero.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(out, `${tag}-clay.png`), Buffer.from(res.clay.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(out, `${tag}-wireframe.png`), Buffer.from(res.wireframe.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(out, `${tag}-normals.png`), Buffer.from(res.normals.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(out, `${tag}-technical.png`), Buffer.from(res.technical.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(out, `${tag}-sheet.png`), Buffer.from(res.sheet.split(',')[1], 'base64'));
    for (const [vName, vData] of Object.entries(res.views || {})) {
      fs.writeFileSync(path.join(out, `${tag}-${vName}.png`), Buffer.from(vData.split(',')[1], 'base64'));
    }
    for (const m of res.macros) {
      fs.writeFileSync(path.join(out, `${tag}-macro-${m.object_id}.png`), Buffer.from(m.image.split(',')[1], 'base64'));
    }
    const partsPath = path.join(out, `${tag}-parts.json`);
    const glbPath = path.join(out, `${tag}.glb`);
    fs.writeFileSync(partsPath, JSON.stringify(res.parts));

    let glbReceipt = null;
    try {
      const py = `
import json, pathlib, sys
from backend.spatial.scene_document import import_presentation_plan_v1
from backend.spatial.mesh_export import export_renderer_glb
raw = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))
plan = raw.get('plan') or raw.get('presentation') or raw
doc = import_presentation_plan_v1(plan, document_id='bench', source_id='bench')
parts = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding='utf-8'))
glb, receipt = export_renderer_glb(doc, parts)
pathlib.Path(sys.argv[3]).write_bytes(glb)
print(json.dumps({**receipt, 'bytes': len(glb)}))
`;
      glbReceipt = JSON.parse(execFileSync('python', ['-c', py, planFile, partsPath, glbPath], { encoding: 'utf-8' }).trim());
    } catch (e) {
      glbReceipt = { valid: false, error: String(e.stderr || e.message).slice(0, 300) };
    }

    const report = {
      tag, source: planFile, errors,
      compile_ms: Math.round(res.compile_ms * 10) / 10,
      mount_ms: Math.round(res.mount_ms * 10) / 10,
      warmup_ms: Math.round((res.warmup_ms || 0) * 10) / 10,
      frame_p50_ms: Math.round(res.p50_ms * 10) / 10,
      frame_p95_ms: Math.round(res.p95_ms * 10) / 10,
      frame_p99_ms: Math.round((res.p99_ms || 0) * 10) / 10,
      studio_capture_ms: Math.round((res.studio_capture_ms || 0) * 10) / 10,
      qa: res.qa, export_parts: res.parts.length,
      views_captured: Object.keys(res.views || {}),
      macros_captured: res.macros.map(m => m.object_id),
      stress_cycles: res.stress_cycles,
      heap_before_mb: res.heap_before_mb, heap_after_mb: res.heap_after_mb,
      live_after_dispose: res.live_after_dispose,
      glb: glbReceipt,
    };
    fs.writeFileSync(path.join(out, `${tag}-report.json`), JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report, null, 2));
  } finally {
    await browser.close();
    server.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
