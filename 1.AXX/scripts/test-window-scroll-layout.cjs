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
          await new Promise(r => setTimeout(r, 400)); const idle = n; n = 0;
          const probe = document.createElement('div'); probe.id = 'win-probe'; probe.style.cssText = 'position:fixed;left:10px;top:10px;width:40px;height:40px';
          document.body.appendChild(probe);
          await new Promise(r => setTimeout(r, 250)); const afterInsert = n; n = 0;
          probe.className = 'x'; probe.style.width = '90px';
          await new Promise(r => setTimeout(r, 250)); const afterStyle = n; probe.remove();
          return { idle, afterInsert, afterStyle };
        });
        assert.ok(r.idle <= 2, `idle calls ${r.idle} (baseline was 6 per 400 ms)`);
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