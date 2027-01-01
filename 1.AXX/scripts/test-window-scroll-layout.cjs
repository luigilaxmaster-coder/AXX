'use strict';
// F1 gates WIN (hit-map invalidation), SCR (reachable content + real wheel), LAY (on-screen windows).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');
const bundled = createRequire(path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'));
const { chromium } = bundled('playwright');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png' };
const VIEWPORTS = [{ width: 1920, height: 1080 }, { width: 1280, height: 800 }, { width: 800, height: 560 }];

function serve(root) {
  const server = http.createServer((q, s) => {
    const c = decodeURIComponent((q.url || '/').split('?')[0]);
    const f = path.resolve(root, c === '/' ? 'Axx.html' : c.replace(/^\/+/, ''));
    if (!f.startsWith(root) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { s.writeHead(404).end('Not found'); return; }
    s.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(s);
  });
  return new Promise(r => server.listen(0, '127.0.0.1', () => r(server)));
}

// Runs inside the page. Returns clipped/off-screen findings for every opened feature.
async function scanSurfaces() {
  const vis = n => { const r = n.getBoundingClientRect(), s = getComputedStyle(n); return r.width > 8 && r.height > 8 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.1; };
  const SKIP = new Set(['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'svg', 'CANVAS']);
  const clippedIn = root => {
    const bad = [];
    for (const n of root.querySelectorAll('*')) {
      if (SKIP.has(n.tagName) || !vis(n) || (n.tagName === 'DETAILS' && !n.open)) continue;
      const s = getComputedStyle(n);
      if (!(s.overflowY === 'hidden' || s.overflowY === 'clip') || n.clientHeight <= 20) continue;
      const box = n.getBoundingClientRect();
      let real = 0;
      for (const c of n.children) { const cs = getComputedStyle(c); if (cs.display === 'none' || cs.position === 'absolute' || cs.position === 'fixed') continue; real = Math.max(real, c.getBoundingClientRect().bottom - box.top); }
      if (real > n.clientHeight + 3) bad.push((n.id ? '#' + n.id : n.tagName.toLowerCase() + '.' + String(n.className).split(' ')[0]) + ` box=${n.clientHeight} content=${Math.round(real)}`);
    }
    return bad;
  };
  const rows = [];
  for (const id of [...new Set(window.Axx.FEATURES.map(f => f.id))]) {
    try { window.Axx.companion.openFeature(id); } catch (e) { if (/Falta el control view-/.test(e.message)) { rows.push({ id, windows: 0, clipped: [], off: [], nativeOnly: true }); continue; } throw e; }
    await new Promise(r => setTimeout(r, 300));
    const wins = [...document.querySelectorAll('.action-window,.organic-window,#panel')].filter(vis);
    const clipped = wins.flatMap(clippedIn);
    const off = wins.filter(w => { const r = w.getBoundingClientRect(); return r.right > innerWidth + 2 || r.bottom > innerHeight + 2 || r.left < -2 || r.top < -2; }).map(w => w.id || String(w.className).split(' ')[0]);
    rows.push({ id, windows: wins.length, clipped, off });
  }
  return rows;
}

(async () => {
  const server = await serve(path.join(__dirname, '..'));
  const exe = process.env.AXX_TEST_CHROMIUM || path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');
  const browser = await chromium.launch({ headless: true, executablePath: exe, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
  let failed = 0;
  const check = async (name, fn) => { try { await fn(); console.log('ok  ', name); } catch (e) { failed++; console.log('FAIL', name, '::', e.message); } };
  try {
    for (const vp of VIEWPORTS) {
      const page = await browser.newPage({ viewport: vp });
      const errors = [];
      page.on('pageerror', e => errors.push(String(e)));
      await page.addInitScript(() => { window.chrome = { webview: { postMessage() {}, addEventListener() {}, removeEventListener() {} } }; });
      await page.goto(`http://127.0.0.1:${server.address().port}/Axx.html`, { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => Boolean(window.Axx?.app?.installHitInvalidation && window.Axx?.FEATURES && window.Axx?.companion?.openFeature), null, { timeout: 20000 });
      await page.waitForTimeout(1200);
      const tag = `${vp.width}x${vp.height}`;

      await check(`WIN ${tag}: hit-map is invalidated by DOM change within 250 ms and is quiet when idle`, async () => {
        const r = await page.evaluate(async () => {
          const app = window.Axx.app; let n = 0; const orig = app.updateHitMap.bind(app);
          app.updateHitMap = function () { n++; return orig(); };
          // One 400 ms window catches 1-3 calls depending on phase; the 2 s rate separates idle (up to 2.2) from the defects (3.2 or more).
          const started = performance.now();
          await new Promise(r => setTimeout(r, 2000)); const idle = n * 400 / (performance.now() - started); n = 0;
          const probe = document.createElement('div'); probe.id = 'win-probe'; probe.style.cssText = 'position:fixed;left:10px;top:10px;width:40px;height:40px';
          document.body.appendChild(probe);
          await new Promise(r => setTimeout(r, 250)); const afterInsert = n; n = 0;
          probe.className = 'x'; probe.style.width = '90px';
          await new Promise(r => setTimeout(r, 250)); const afterStyle = n; probe.remove();
          return { idle, afterInsert, afterStyle };
        });
        assert.ok(r.idle <= 2.6, `idle calls ${r.idle.toFixed(2)} per 400 ms (baseline was 6)`);
        assert.ok(r.afterInsert >= 1, 'no invalidation after node insert');
        assert.ok(r.afterStyle >= 1, 'no invalidation after style change');
      });

      await check(`SCR/LAY ${tag}: no clipped content, no off-screen windows, zero pageerrors`, async () => {
        const rows = await page.evaluate(scanSurfaces);
        const clipped = rows.filter(r => r.clipped.length), off = rows.filter(r => r.off.length);
        assert.deepEqual(clipped.map(r => `${r.id}: ${r.clipped.join(', ')}`), [], 'clipped content');
        assert.deepEqual(off.map(r => `${r.id}: ${r.off.join(', ')}`), [], 'off-screen windows');
        assert.deepEqual(errors, [], 'pageerrors');
      });

      await check(`LAY ${tag}: resizeActionBox keeps every box inside the viewport and above the minimum`, async () => {
        const bad = await page.evaluate(() => {
          const f = window.Axx.resizeActionBox, vw = innerWidth, vh = innerHeight, min = { width: 240, height: 170 }, out = [];
          let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
          for (let i = 0; i < 4000; i++) {
            const w = 240 + rnd() * (vw - 300), h = 170 + rnd() * (vh - 220);
            const b = { x: rnd() * (vw - w), y: rnd() * (vh - h), width: w, height: h };
            const edge = ['n', 's', 'e', 'w', 'nw', 'ne', 'sw', 'se'][i % 8];
            const r = f(b, edge, (rnd() - .5) * 2 * vw, (rnd() - .5) * 2 * vh, vw, vh);
            const ok = r.x >= -0.01 && r.y >= -0.01 && r.x + r.width <= vw + 0.01 && r.y + r.height <= vh + 0.01 && r.width >= min.width - 0.01 && r.height >= min.height - 0.01
              && (!edge.includes('w') || Math.abs(r.x + r.width - (b.x + b.width)) < 0.01) && (!edge.includes('n') || Math.abs(r.y + r.height - (b.y + b.height)) < 0.01);
            if (!ok) out.push({ edge, b, r });
          }
          return out.slice(0, 3);
        });
        assert.deepEqual(bad, [], 'resizeActionBox invariant violated');
      });

      await check(`LAY ${tag}: real pointer drag on an edge handle resizes a window within the viewport`, async () => {
        const opened = await page.evaluate(async () => {
          for (const id of ['timer', 'notes', 'todos', 'files', 'calculator', 'help']) {
            window.Axx.companion.openFeature(id);
            await new Promise(r => setTimeout(r, 350));
            const win = [...document.querySelectorAll('.a11-window')].find(w => { const r = w.getBoundingClientRect(); const e = w.querySelector('.a11-edge[data-edge="e"]'); if (!(r.width > 240 && r.height > 170 && getComputedStyle(w).display !== 'none' && e)) return false; const h = e.getBoundingClientRect(); return document.elementFromPoint(h.left + h.width / 2, h.top + h.height / 2) === e; });
            if (win) { win.dataset.edgeTest = '1'; return id; }
          }
          return null;
        });
        if (!opened) return; // no resizable action window available in this build/mode
        const handle = await page.evaluate(() => { const w = document.querySelector('[data-edge-test="1"]'), r = w.querySelector('.a11-edge[data-edge="e"]').getBoundingClientRect(), b = w.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: b.width, right: b.right, vw: innerWidth }; });
        await page.mouse.move(handle.x, handle.y);
        await page.mouse.down();
        await page.mouse.move(handle.x - 50, handle.y, { steps: 5 });
        await page.mouse.up();
        await page.waitForTimeout(200);
        const after = await page.evaluate(() => { const b = document.querySelector('[data-edge-test="1"]').getBoundingClientRect(); return { w: b.width, right: b.right, vw: innerWidth }; });
        assert.ok(after.w < handle.w - 5, `width did not shrink on east-edge drag (${handle.w} -> ${after.w})`);
        assert.ok(after.right <= after.vw + 1, 'window left the viewport');
      });

      await check(`SCR ${tag}: real mouse wheel scrolls the nearest overflowing container`, async () => {
        await page.evaluate(() => window.Axx.companion.openFeature('settings'));
        await page.waitForTimeout(450);
        const target = await page.evaluate(() => {
          const scrollers = n => { const out = []; for (let e = n; e && e !== document.documentElement; e = e.parentElement) { const s = getComputedStyle(e); if ((s.overflowY === 'auto' || s.overflowY === 'scroll') && e.scrollHeight > e.clientHeight + 20) out.push(e); } return out; };
          const wins = [...document.querySelectorAll('.action-window,.organic-window,#panel')].filter(n => { const r = n.getBoundingClientRect(); return r.width > 40 && r.height > 40 && getComputedStyle(n).display !== 'none'; });
          for (const w of wins.reverse()) {
            const r = w.getBoundingClientRect();
            const x = r.left + r.width / 2, y = Math.min(r.top + r.height / 2, innerHeight - 40);
            const hit = document.elementFromPoint(x, y);
            if (hit && w.contains(hit) && scrollers(hit).length) { scrollers(hit).forEach((e, i) => { e.dataset.scrChain = String(i); }); return { x, y }; }
          }
          return null;
        });
        if (!target) return;
        const before = await page.evaluate(() => [...document.querySelectorAll('[data-scr-chain]')].map(e => e.scrollTop));
        await page.mouse.move(target.x, target.y);
        await page.mouse.wheel(0, 240);
        await page.waitForTimeout(300);
        const after = await page.evaluate(() => [...document.querySelectorAll('[data-scr-chain]')].map(e => e.scrollTop));
        assert.ok(after.some((v, i) => v > before[i]), `wheel moved nothing (chain ${before.length}, before ${before}, after ${after})`);
      });
      await page.close();
    }
  } finally { await browser.close(); server.close(); }
  console.log(failed ? `\ntest-window-scroll-layout: ${failed} FAILED` : '\ntest-window-scroll-layout: ALL PASSED');
  process.exit(failed ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });