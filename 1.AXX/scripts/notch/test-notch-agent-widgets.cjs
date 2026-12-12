/** Agents and chat identities: Codex green, Claude terracotta, Antigravity blue, with owner-controlled widgets.
 * Presentation preferences only: sessions, permissions and quotas keep coming from the existing Connect routes (fixtures here). */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const http = require('node:http');
const { requirePlaywright, launchChromium } = require('../test-browser-runtime.cjs');

const html = fs.readFileSync(path.join(__dirname, '../../Axx.html'), 'utf8');
const KEY = 'axx.notch.agent-widgets.v1';
const CANON = { codex: '#10a37f', claude: '#d97757', antigravity: '#4285f4' };
const resolveAsset = reqUrl => {
  const clean = reqUrl.split('?')[0];
  if (clean.startsWith('/styles/') && /\.css$/.test(clean)) {
    const root = path.resolve(__dirname, '../..');
    const file = path.resolve(root, `.${clean}`);
    if (file.startsWith(root + path.sep) && fs.existsSync(file)) return file;
  }
  if (!clean.startsWith('/scripts/') || !/\.(js|css)$/.test(clean)) return null;
  const file = require('../test-static-assets.cjs').scriptPath(clean);
  return fs.existsSync(file) ? file : null;
};

(async () => {
  const server = http.createServer((req, res) => {
    const file = resolveAsset(req.url || '');
    if (file) { res.writeHead(200, { 'Content-Type': file.endsWith('.css') ? 'text/css' : 'application/javascript' }); res.end(fs.readFileSync(file)); return; }
    res.writeHead(200, { 'Content-Type': 'text/html' }); res.end(html);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await launchChromium(requirePlaywright().chromium);
  async function open(seed) {
    const context = await browser.newContext({ viewport: { width: 1536, height: 816 }, reducedMotion: 'reduce' });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(value => {
      if (value) localStorage.setItem('axx.notch.agent-widgets.v1', value);
      window.__TAURI__ = { core: { invoke: async (cmd, args) => {
        if (cmd === 'native_status') return { native: true, backendReady: true, shortcut: 'Ctrl+Alt+Space', shortcutError: null, alwaysOnTop: true, autostart: false, timer: null };
        if (cmd === 'notch_monitors') return [{ id: 'D1', primary: true, scaleFactor: 1, workX: 0, workY: 0, workWidth: 1536, workHeight: 816 }];
        if (cmd === 'desktop_layout') return { screenX: 0, screenY: 0, width: args.width || 1536, height: args.height || 816, anchorX: args.anchorX || 768, anchorY: args.anchorY || 0, scaleFactor: 1, workX: 0, workY: 0, workWidth: 1536, workHeight: 816, dockEpoch: args.dockEpoch, geometryRevision: args.geometryRevision, displayId: 'D1', ready: true };
        if (cmd === 'hit_map') return { accepted: true, epoch: args.map?.epoch || 0, revision: args.map?.revision || 0 };
        return {};
      } }, event: { listen: async () => () => {} } };
    }, seed || null);
    await page.goto(`http://127.0.0.1:${server.address().port}/`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(window.Axx?.app && window.Axx?.notch && window.Axx?.agentWidgets));
    await page.evaluate(() => {
      const original = Axx.backendRequest, now = Date.now() / 1000;
      const plans = {
        claude: { provider: 'claude', plan: 'Max 5x', connection: 'connected', checked_at: now - 60, windows: [{ window_minutes: 300, remaining_percent: 62.5, resets_at: now + 9000 }] },
        codex: { provider: 'codex', plan: 'plus', connection: 'connected', checked_at: now - 30, windows: [{ window_minutes: 300, remaining_percent: 88, resets_at: now + 7000 }] },
        antigravity: { provider: 'antigravity', plan: null, connection: 'unknown', checked_at: null, windows: [] }
      };
      Axx.backendRequest = async (method, route, body, signal) => route.startsWith('/axx-api/connect/subscriptions?provider=')
        ? structuredClone(plans[new URL('http://x' + route).searchParams.get('provider')]) : original(method, route, body, signal);
      Axx.notch.setPreferences({ enabled: true, hoverPeek: true });
      Axx.notch.onAvatarDragMove({ pointerClientX: 768, pointerClientY: 16, localX: 768, localY: 16 });
      Axx.notch.onAvatarDragEnd();
    });
    await page.waitForFunction(() => Axx.notch.getState().physical === 'docked');
    return { page, errors, context };
  }
  const show = (page, content) => page.evaluate(c => Axx.notch.dispatch({ type: 'SET_CONTENT_MODE', content: c, size: 'expanded', activate: true }), content);
  const cardOrder = page => page.evaluate(() => [...document.querySelectorAll('.notch-provider-card')].map(n => n.dataset.provider));
  const pillOrder = page => page.evaluate(() => [...document.querySelectorAll('.notch-chat-provider')].map(n => n.dataset.provider));
  const cardAccent = (page, id) => page.evaluate(p => getComputedStyle(document.querySelector(`.notch-provider-card[data-provider="${p}"]`)).getPropertyValue('--agent-accent').trim().toLowerCase(), id);
  const dotColor = (page, id) => page.evaluate(p => getComputedStyle(document.querySelector(`.notch-chat-provider[data-provider="${p}"] .notch-provider-dot`)).backgroundColor, id);

  try {
    // 1. Defaults: each agent has its own colour in Agents and in Chat.
    let { page, errors, context } = await open();
    await show(page, 'agents');
    await page.waitForFunction(() => document.querySelectorAll('.notch-provider-card').length === 3);
    assert.deepEqual(await cardOrder(page), ['codex', 'claude', 'antigravity']);
    for (const [id, color] of Object.entries(CANON)) assert.equal(await cardAccent(page, id), color, `${id} card colour`);
    await page.waitForFunction(() => /88%/.test(document.querySelector('.notch-provider-card[data-provider="codex"]')?.textContent || ''));
    await show(page, 'chat');
    await page.waitForFunction(() => document.querySelectorAll('.notch-chat-provider .notch-provider-dot').length === 3);
    assert.equal(await dotColor(page, 'codex'), 'rgb(16, 163, 127)');
    assert.equal(await dotColor(page, 'claude'), 'rgb(217, 119, 87)');
    assert.equal(await dotColor(page, 'antigravity'), 'rgb(66, 133, 244)');
    await page.click('.notch-chat-provider[data-provider="claude"]');
    assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('.notch-chat-surface')).getPropertyValue('--agent-accent').trim().toLowerCase()), CANON.claude, 'chat surface follows the selected agent');

    // 2. The editor changes colour, order, density and plan visibility, and persists them.
    await show(page, 'agents');
    await page.click('.notch-subscriptions .notch-widget-editor summary');
    const picker = page.locator('.notch-subscriptions [aria-label="Color de Codex personalizado"]');
    await picker.fill('#c2afff');
    assert.equal(await cardAccent(page, 'codex'), '#c2afff');
    assert.equal(JSON.parse(await page.evaluate(k => localStorage.getItem(k), KEY)).colors.codex, '#c2afff');
    await page.selectOption('.notch-subscriptions select[aria-label="Color de Codex"]', 'green');
    assert.equal(await picker.inputValue(), CANON.codex);
    await page.selectOption('.notch-subscriptions select[aria-label="Color de Antigravity"]', 'violet');
    assert.equal(await cardAccent(page, 'antigravity'), '#7c5cff');
    assert.equal(JSON.parse(await page.evaluate(k => localStorage.getItem(k), KEY)).colors.antigravity, 'violet');
    await page.click('.notch-subscriptions button[aria-label="Subir antigravity"]');
    assert.deepEqual(await cardOrder(page), ['codex', 'antigravity', 'claude']);
    assert.equal(await page.evaluate(() => document.activeElement?.dataset.moveProvider), 'antigravity', 'focus stays on the moved control');
    await show(page, 'chat');
    assert.deepEqual(await pillOrder(page), ['codex', 'antigravity', 'claude'], 'chat follows the same order');
    await show(page, 'agents');
    await page.selectOption('.notch-subscriptions select[aria-label="Densidad de widgets"]', 'compact');
    assert.equal(await page.evaluate(() => document.querySelector('.notch-subscriptions').dataset.widgetDensity), 'compact');
    await page.uncheck('.notch-subscriptions label:has-text("Mostrar widget del plan") input');
    assert.equal(await page.evaluate(() => document.querySelectorAll('.notch-provider-allowances').length), 0, 'plan widget hidden');
    await show(page, 'chat');
    assert.equal(await page.evaluate(() => document.querySelector('.notch-chat-quota')?.closest('[hidden]') !== null || document.querySelector('.notch-chat-quota')?.parentElement.hidden), true);
    await show(page, 'agents');
    await page.click('.notch-subscriptions button:has-text("Restablecer diseño de agentes")');
    assert.deepEqual(await cardOrder(page), ['codex', 'claude', 'antigravity']);
    assert.equal(await cardAccent(page, 'antigravity'), CANON.antigravity);

    // 3. Opening a chat from a card selects that agent.
    await page.click('.notch-provider-card[data-provider="claude"] .notch-mode-link:last-child');
    await page.waitForFunction(() => document.querySelector('.notch-chat-provider[data-provider="claude"]')?.getAttribute('aria-pressed') === 'true');

    // 4. Privacy curtain hides plans.
    await page.evaluate(() => Axx.notch.setPreferences({ privacyCurtain: true }));
    await show(page, 'agents');
    await page.waitForFunction(() => /ocultos por tu configuración de privacidad/.test(document.querySelector('.notch-subscriptions')?.textContent || ''));
    assert.deepEqual(errors, []);
    await context.close();

    // 5. Corrupt, hostile or oversized stored preferences fall back to the defaults without throwing.
    for (const seed of ['{bad', JSON.stringify({ order: ['claude', 'x', 'claude', '__proto__'], colors: { codex: 'neon', claude: 'cyan' }, density: 'huge' }), 'x'.repeat(9000)]) {
      const opened = await open(seed);
      const value = await opened.page.evaluate(() => Axx.agentWidgets.get());
      assert.deepEqual(value.order.slice().sort(), ['antigravity', 'claude', 'codex'], 'order always keeps all three agents once');
      assert.equal(value.density, 'comfortable');
      assert.equal(value.colors.codex, 'green', 'unknown colour names are replaced');
      assert.deepEqual(opened.errors, []);
      await opened.context.close();
    }
    const kept = await open(JSON.stringify({ order: ['claude', 'x', 'claude'], colors: { claude: 'cyan' } }));
    const v = await kept.page.evaluate(() => Axx.agentWidgets.get());
    assert.deepEqual(v.order, ['claude', 'codex', 'antigravity']);
    assert.equal(v.colors.claude, 'cyan');
    await kept.context.close();

    console.log('PASS: agents and chat keep one colour per agent, and the owner-controlled widget layout persists and degrades safely');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
