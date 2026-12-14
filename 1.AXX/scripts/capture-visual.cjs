'use strict';
// Deterministic visual capture for AXX surfaces. Same fixtures, same viewport, same states.
// Usage: node capture-visual.cjs <output-dir> [comma,separated,feature,ids]
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { createRequire } = require('node:module');
const bundled = createRequire(path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'));
const { chromium } = bundled('playwright');

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png' };
const DEFAULT = ['base', 'settings', 'appearance', 'chat', 'voices', 'notes', 'timer', 'commands', 'ai', 'magicpen', 'lab', 'help'];
const VIEWPORTS = [{ name: 'wide', width: 1440, height: 900 }, { name: 'small', width: 820, height: 620 }];

function serve(root) {
  const server = http.createServer((q, s) => {
    const clean = decodeURIComponent((q.url || '/').split('?')[0]);
    const f = path.resolve(root, clean === '/' ? 'Axx.html' : clean.replace(/^\/+/, ''));
    if (!f.startsWith(root) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { s.writeHead(404).end('Not found'); return; }
    s.writeHead(200, { 'Content-Type': MIME[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(s);
  });
  return new Promise(r => server.listen(0, '127.0.0.1', () => r(server)));
}

(async () => {
  const out = path.resolve(process.argv[2] || path.join(__dirname, '..', 'evidence', 'visual', 'capture'));
  const ids = (process.argv[3] || DEFAULT.join(',')).split(',').filter(Boolean);
  fs.mkdirSync(out, { recursive: true });
  const server = await serve(path.join(__dirname, '..'));
  const url = `http://127.0.0.1:${server.address().port}/Axx.html`;
  const exe = process.env.AXX_TEST_CHROMIUM || path.join(process.env.LOCALAPPDATA, 'ms-playwright/chromium_headless_shell-1248/chrome-headless-shell-win64/chrome-headless-shell.exe');
  const browser = await chromium.launch({ headless: true, executablePath: exe, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
  const manifest = [];
  try {
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
      const page = await context.newPage();
      await page.addInitScript(() => {
        window.chrome = { webview: { postMessage() {}, addEventListener() {}, removeEventListener() {} } };
        try { localStorage.removeItem('axx.windows11'); localStorage.removeItem('axx.orbit12'); } catch (e) { /* isolated context anyway */ }
      });
      await page.goto(url, { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => Boolean(window.Axx?.app && window.Axx?.companion?.openFeature && window.Axx?.FEATURES), null, { timeout: 20000 });
      // Freeze moving surfaces; the avatar renderer is validated separately.
      await page.addStyleTag({ content: '#stage,.stage-light,.avatar-caption,#flow-pill,.orbit-halo,.orbit-guide{visibility:hidden!important;animation:none!important;transition:none!important}' });
      await page.waitForTimeout(600);
      for (const id of ids) {
        if (id !== 'base') {
          const ok = await page.evaluate(async key => {
            try { window.Axx.companion.openFeature(key); return true; } catch (e) { return /Falta el control view-/.test(e.message) ? null : false; }
          }, id);
          if (!ok) continue; // null = native-only, false = unsupported in this build
          await page.waitForTimeout(500);
        }
        const file = path.join(out, `${vp.name}-${id}.png`);
        await page.screenshot({ path: file, animations: 'disabled', caret: 'hide' });
        manifest.push({ viewport: vp.name, surface: id, sha256: require('node:crypto').createHash('sha256').update(fs.readFileSync(file)).digest('hex') });
      }
      await context.close();
    }
  } finally { await browser.close(); server.close(); }
  fs.writeFileSync(path.join(out, 'manifest.json'), JSON.stringify({ date: new Date().toISOString(), views: VIEWPORTS, entries: manifest }, null, 2));
  console.log(`captured ${manifest.length} surfaces into ${out}`);
})().catch(e => { console.error(e); process.exit(1); });
