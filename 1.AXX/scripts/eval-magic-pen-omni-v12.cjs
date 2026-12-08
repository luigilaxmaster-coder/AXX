'use strict';
/**
 * Renders multi-angle SwiftShader WebGL captures (hero, front, exploded, section_3q, clay)
 * for V12 OMNI candidate assemblies generated cleanly by backend PartFactory/GeometricSkillRegistry
 * from stdin/file JSON, verifies zero WebGL resource leaks & measures visual coverage + kinematics.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');

const bundled = createRequire(
  path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json')
);
const { chromium } = bundled('playwright');

(async () => {
  const inputJson = process.argv[2];
  const outDir = process.argv[3] || path.resolve(__dirname, '../../build/magic-pen-omni-v12');
  assert.ok(inputJson && fs.existsSync(inputJson), 'Missing scenes JSON path argument');
  const payload = JSON.parse(fs.readFileSync(inputJson, 'utf8'));
  const assemblies = payload.assemblies || [];
  assert.ok(assemblies.length >= 4, 'Expected at least 4 unseen V12 assemblies');
  fs.mkdirSync(outDir, { recursive: true });

  const scriptRoot = path.resolve(__dirname);
  const server = http.createServer((req, res) => {
    const cleanUrl = (req.url || '/').split('?')[0];
    if (cleanUrl === '/' || cleanUrl === '/eval.html') {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      res.end('<!doctype html><html><body style="margin:0;background:#0e1116"></body></html>');
      return;
    }
    if (cleanUrl.startsWith('/scripts/')) {
      const target = path.resolve(scriptRoot, cleanUrl.slice('/scripts/'.length));
      if (!target.startsWith(scriptRoot) || !fs.existsSync(target)) {
        res.writeHead(404); res.end('Not found'); return;
      }
      res.writeHead(200, {
        'Content-Type': cleanUrl.endsWith('.css') ? 'text/css; charset=utf-8' : 'application/javascript; charset=utf-8',
      });
      res.end(fs.readFileSync(target));
      return;
    }
    res.writeHead(404); res.end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const execPath = process.env.AXX_TEST_CHROMIUM ||
    path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');
  const browser = await chromium.launch({
    headless: true,
    executablePath: execPath,
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'],
  });
  const report = { generated_at_utc: new Date().toISOString(), assemblies: [] };
  try {
    const page = await browser.newPage({ viewport: { width: 1024, height: 700 } });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(`http://127.0.0.1:${server.address().port}/eval.html`);

    for (const dom of assemblies) {
      const res = await page.evaluate(async item => {
        const { mountScene, prepareGeometry, liveScenes } = await import('/scripts/spatial-scene.js');
        const { simulationState } = await import('/scripts/magic-pen/simulation-engine.js');
        const preparedGeometry = await prepareGeometry(item.scene);
        const host = document.createElement('div');
        host.style.cssText = 'width:960px;height:640px;position:fixed;left:0;top:0';
        document.body.append(host);
        const t0 = performance.now();
        const view = mountScene(host, {
          fidelity: item.scene.fidelity || 'conceptual',
          profile: item.scene.profile || 'professional',
          objects: item.scene.objects,
          arrows: item.scene.arrows || [],
        }, { reducedMotion: true, preparedGeometry });
        const qa = view.qa();
        const heroUrl = view.studioCapture({ preset: 'hero', backdrop: 'dark_studio', bloom: true, pixelRatio: 1 });
        const frontUrl = view.studioCapture({ preset: 'front', backdrop: 'dark_studio', bloom: false, pixelRatio: 1 });
        const expUrl = view.studioCapture({ preset: 'isometric', exploded: true, backdrop: 'dark_studio', bloom: true, pixelRatio: 1 });
        const secUrl = view.studioCapture({
          preset: 'section_3q',
          section: item.section || { axis: 'z', offset: 0.05 },
          backdrop: 'light_studio',
          bloom: false,
          pixelRatio: 1,
        });
        view.setInspectionMode('clay');
        const clayUrl = view.studioCapture({ preset: 'isometric', backdrop: 'light_studio', bloom: false, pixelRatio: 1 });
        view.setInspectionMode('material');

        let kinSummary = null;
        if (item.simulation && Array.isArray(item.simulation.channels) && item.simulation.channels.length) {
          const sim1 = simulationState(item.simulation, 0.5);
          const sim2 = simulationState(item.simulation, 1.5);
          kinSummary = { channels: item.simulation.channels.length, t0_5: sim1.telemetry, t1_5: sim2.telemetry };
        }

        const measureCoverage = async dataUrl => {
          const img = new Image();
          img.src = dataUrl;
          await img.decode();
          const c = document.createElement('canvas');
          c.width = img.width; c.height = img.height;
          const x = c.getContext('2d');
          x.drawImage(img, 0, 0);
          const d = x.getImageData(0, 0, c.width, c.height).data;
          let active = 0;
          for (let i = 0; i < d.length; i += 4) {
            if (d[i] > 28 || d[i + 1] > 28 || d[i + 2] > 38) active++;
          }
          return +((active * 100) / (img.width * img.height)).toFixed(2);
        };

        const heroCov = await measureCoverage(heroUrl);
        const frontCov = await measureCoverage(frontUrl);
        const expCov = await measureCoverage(expUrl);
        const elapsedMs = +(performance.now() - t0).toFixed(1);
        view.dispose();
        host.remove();
        return {
          qa, heroCov, frontCov, expCov, elapsedMs, kinSummary,
          liveAfterDispose: liveScenes(),
          heroUrl, frontUrl, expUrl, secUrl, clayUrl,
        };
      }, dom);

      for (const [suffix, dataUrl] of [
        ['hero', res.heroUrl],
        ['front', res.frontUrl],
        ['exploded', res.expUrl],
        ['section', res.secUrl],
        ['clay', res.clayUrl],
      ]) {
        fs.writeFileSync(path.join(outDir, `${dom.id}-${suffix}.png`), Buffer.from(dataUrl.split(',')[1], 'base64'));
      }
      assert.ok(res.qa.webgl && res.qa.finite, `${dom.id}: WebGL non-finite`);
      assert.ok(res.qa.triangles >= 400, `${dom.id}: insufficient triangles (${res.qa.triangles})`);
      assert.ok(res.heroCov >= 8.0 && res.frontCov >= 6.0 && res.expCov >= 6.0, `${dom.id}: sparse coverage`);
      assert.equal(res.liveAfterDispose, 0, `${dom.id}: WebGL leak`);

      report.assemblies.push({
        id: dom.id,
        domain: dom.domain,
        objects: res.qa.objects,
        triangles: res.qa.triangles,
        heroCov: res.heroCov,
        frontCov: res.frontCov,
        expCov: res.expCov,
        elapsedMs: res.elapsedMs,
        hasKinematics: Boolean(res.kinSummary),
      });
    }
    assert.equal(errors.length, 0, errors.join('\n'));
    fs.writeFileSync(path.join(outDir, 'v12-render-report.json'), JSON.stringify(report, null, 2));
    console.log('PASS_OMNI_V12_RENDERS:', JSON.stringify(report.assemblies));
  } finally {
    await browser.close();
    server.close();
  }
})().catch(err => {
  console.error(err);
  process.exit(1);
});
