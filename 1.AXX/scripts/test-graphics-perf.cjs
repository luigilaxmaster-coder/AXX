'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');

const bundled = createRequire(
  path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json')
);
const { chromium } = bundled('playwright');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
};

function startStaticServer(rootDir) {
  const server = http.createServer((req, res) => {
    const clean = decodeURIComponent((req.url || '/').split('?')[0]);
    const rel = clean === '/' ? 'Axx.html' : clean.replace(/^\/+/, '');
    const filePath = path.resolve(rootDir, rel);
    if (!filePath.startsWith(rootDir) || !fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      res.writeHead(404).end('Not found');
      return;
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(filePath).toLowerCase()] || 'application/octet-stream' });
    fs.createReadStream(filePath).pipe(res);
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(server)));
}

(async () => {
  const rootDir = path.join(__dirname, '..');
  const server = await startStaticServer(rootDir);
  const { port } = server.address();
  const executablePath = process.env.AXX_TEST_CHROMIUM
    || path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');
  const browser = await chromium.launch({
    headless: true,
    executablePath,
    args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'],
  });

  const checks = [];
  let failed = 0;
  const check = async (name, fn) => {
    try {
      await fn();
      checks.push({ name, ok: true });
      console.log('ok  ', name);
    } catch (err) {
      failed++;
      checks.push({ name, ok: false, error: err?.message || String(err) });
      console.log('FAIL', name, '::', err?.message || String(err));
    }
  };

  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
    const pageErrors = [];
    page.on('pageerror', err => pageErrors.push(String(err)));

    await page.addInitScript(() => {
      window.chrome = { webview: { postMessage() {}, addEventListener() {}, removeEventListener() {} } };
    });

    await page.goto(`http://127.0.0.1:${port}/Axx.html`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(window.Axx?.graphics && window.Axx?.performance), null, { timeout: 15000 });

    await check('Axx.graphics and Axx.performance initialize cleanly', async () => {
      const info = await page.evaluate(() => ({
        gfx: typeof window.Axx.graphics.getTelemetry,
        perf: typeof window.Axx.performance.getStatus,
        initial: window.Axx.graphics.getTelemetry(),
      }));
      assert.equal(info.gfx, 'function');
      assert.equal(info.perf, 'function');
      assert.deepEqual(info.initial.violations, []);
    });

    await check('spatial-scene tracks geometries, materials, textures, renderTarget and releases cleanly across 3 cycles', async () => {
      const result = await page.evaluate(async () => {
        const { mountScene } = await import('/scripts/spatial-scene.js');
        const gfx = window.Axx.graphics;
        const baseline = gfx.getTelemetry();
        const cycles = [];

        const makeScene = (suffix, count) => ({
          id: 'g8-perf-' + suffix,
          profile: 'balanced',
          objects: Array.from({ length: count }, (_, idx) => ({
            id: `part_${suffix}_${idx}`,
            shape: idx % 2 === 0 ? 'box' : 'cylinder',
            size: [0.8, 0.8, 0.8],
            position: [(idx - 1) * 1.4, 0, 0],
            color: idx % 2 === 0 ? '#4f7cac' : '#52b788',
          })),
          arrows: [],
        });

        for (let i = 0; i < 3; i++) {
          const host = document.createElement('div');
          host.style.cssText = 'position:fixed;left:0;top:0;width:480px;height:360px;z-index:-1;';
          document.body.appendChild(host);

          const viewer = mountScene(host, makeScene(`c${i}`, 3));
          const mounted = gfx.getTelemetry();
          const statsAfterMount = viewer.getResourceStats();
          const qa = viewer.qa();

          await viewer.update(makeScene(`c${i}_upd`, 2));
          const updated = gfx.getTelemetry();

          viewer.dispose();
          host.remove();
          const disposed = gfx.getTelemetry();
          cycles.push({ mounted, updated, disposed, statsAfterMount, qa });
        }
        return { baseline, cycles };
      });

      assert.equal(result.baseline.liveOwners, 0);
      assert.equal(result.baseline.activeResources, 0);
      for (const [idx, c] of result.cycles.entries()) {
        assert.equal(c.qa.webgl, true, `cycle ${idx} webgl active`);
        assert.ok(c.mounted.liveOwners >= 1, `cycle ${idx} liveOwners >= 1`);
        assert.ok(c.mounted.activeResources >= 8, `cycle ${idx} activeResources >= 8`);
        assert.ok((c.mounted.byKind.geometry || 0) >= 3, `cycle ${idx} tracked geometries`);
        assert.ok((c.mounted.byKind.material || 0) >= 3, `cycle ${idx} tracked materials`);
        assert.ok((c.mounted.byKind.renderTarget || 0) >= 1, `cycle ${idx} tracked renderTarget`);
        assert.ok((c.mounted.byKind.texture || 0) >= 1, `cycle ${idx} tracked texture`);
        assert.deepEqual(c.mounted.violations, []);
        assert.deepEqual(c.updated.violations, []);
        assert.equal(c.disposed.liveOwners, 0, `cycle ${idx} liveOwners 0 after dispose`);
        assert.equal(c.disposed.activeResources, 0, `cycle ${idx} activeResources 0 after dispose`);
        assert.equal(c.disposed.liveResources, 0, `cycle ${idx} liveResources 0 after dispose`);
      }
    });

    await check('Axx.performance honors native visibility, idle, and guidance lock transitions', async () => {
      const perfState = await page.evaluate(() => {
        const p = window.Axx.performance;
        p.markInteraction();
        const active = p.getStatus();
        p.setNativeWindowVisible(false);
        const hidden = p.getStatus();
        p.setNativeWindowVisible(true);
        p.setGuidanceOverlayActive(true);
        const guided = p.getStatus();
        p.setGuidanceOverlayActive(false);
        return { active, hidden, guided };
      });
      assert.equal(perfState.active.profile, 'ACTIVE');
      assert.equal(perfState.active.targetFps, 60);
      assert.equal(perfState.hidden.profile, 'BACKGROUND');
      assert.equal(perfState.hidden.pauseRender, true);
      assert.equal(perfState.guided.pauseRender, false);
    });

    await check('no uncaught pageerrors during graphics and perf harness', async () => {
      assert.deepEqual(pageErrors, []);
    });
  } finally {
    await browser.close();
    server.close();
  }

  if (failed > 0) {
    console.error(`\ntest-graphics-perf: ${failed} FAILED`);
    process.exitCode = 1;
  } else {
    console.log(`\ntest-graphics-perf: ${checks.length}/${checks.length} PASSED`);
  }
})();
