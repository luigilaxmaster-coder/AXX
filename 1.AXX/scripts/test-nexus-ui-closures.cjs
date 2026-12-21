const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { chromium } = require('playwright');

(async () => {
  const root = path.resolve(__dirname, '..');
  const html = fs.readFileSync(path.join(root, 'Axx.html'), 'utf8');
  const staticHelper = require('./test-static-assets.cjs');
  const server = http.createServer((req, res) => {
    if (/^\/(scripts|styles)\//.test(req.url)) {
      const file = staticHelper.rendererPath(req.url);
      if (fs.existsSync(file)) {
        res.writeHead(200, { 'Content-Type': req.url.includes('.css') ? 'text/css' : 'application/javascript' });
        return res.end(fs.readFileSync(file));
      }
    }
    res.writeHead(200, { 'Content-Type': 'text/html' });
    res.end(html);
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));

  const execPath = process.env.AXX_TEST_CHROMIUM;
  const browser = await chromium.launch(execPath ? { executablePath: execPath, headless: true } : { headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1040 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));

    await page.addInitScript(() => {
      localStorage.setItem('axx.companion.v4', JSON.stringify({
        version: 4,
        prefs: { provider: 'bridge', selection_mode: 'manual', apiConnection: 'Ollama local', model: 'qwen3:4b' },
      }));
      const chat = {
        id: 'nx-ui-chat', title: 'UI Closure', messages: [], draft: '', draft_at: Date.now(), updated: Date.now(),
        mode: 'ask', context: [], links: [], connect_id: 'nx-c', shared_id: 'nx-s', memory_scope: { task_id: 'nx-ui-chat', generation: 0 },
      };
      const providers = [{ name: 'Ollama local', kind: 'ollama', model: 'qwen3:4b', base_url: 'http://127.0.0.1:11434/v1', enabled: true, has_key: false, free_confirmed: true, billing_allowed: false, capabilities: ['text'], tasks: ['chat'] }];
      const desktop = { workWidth: 1920, workHeight: 1040, spaceLeft: 1660, spaceRight: 260, spaceAbove: 800, spaceBelow: 240 };
      window.__TAURI__ = {
        core: {
          invoke: async (name, args) => {
            if (name === 'native_status') return { native: true, backendReady: true, backendError: null, alwaysOnTop: true, desktop };
            if (name === 'desktop_layout') return { ...desktop, ...args };
            if (name !== 'backend_request') return null;
            const p = args.path;
            if (p === '/axx-api/chat/conversations') return { conversations: [chat], groups: [], default_mode: 'ask' };
            if (p.startsWith('/axx-api/chat/conversations?id=')) return structuredClone(chat);
            if (p === '/axx-api/status') return { ready: true, provider: 'Fixture', details: { providers: providers.map((x) => ({ ...x, state: 'ready_locally' })) } };
            if (p === '/axx-api/providers') return { providers };
            if (p === '/axx-api/models') return { models: ['qwen3:4b'] };
            if (p === '/axx-api/agents/v1/nexus/prompts') {
              return {
                prompts: [
                  { slash_cmd: 'explain-code', title: 'Explain Code', template_text: 'Explain {{target}} clearly' },
                  { slash_cmd: 'review-diff', title: 'Review Diff', template_text: 'Review uncommitted changes' },
                ],
              };
            }
            if (p === '/axx-api/agents/v1/nexus/prompts/render') {
              return { rendered_text: 'Explain target clearly' };
            }
            return {};
          },
        },
        event: { listen: async () => () => {} },
      };
    });

    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.waitForFunction(() => Boolean(window.Axx?.desktop?.ready && Axx.chatWorkspace?.ready && Axx.phase7 && Axx.promptLibrary));
    await page.evaluate(() => Axx.companion.openFeature('chat'));
    await page.waitForSelector('#chat-input', { state: 'visible', timeout: 10000 });

    await page.focus('#chat-input');
    await page.fill('#chat-input', '/');
    await page.dispatchEvent('#chat-input', 'input');
    await page.waitForTimeout(300);

    const menuState = await page.evaluate(() => {
      const m = document.querySelector('#p7-slash-popover, .p7-slash-popover');
      if (!m) return { exists: false };
      return { exists: true, visible: !m.hidden && getComputedStyle(m).display !== 'none', text: m.innerText || '' };
    });
    assert.strictEqual(menuState.exists, true, 'Slash prompt popover element (#p7-slash-popover) must exist');
    assert.strictEqual(menuState.visible, true, 'Slash prompt popover must become visible after typing "/"');
    assert(menuState.text.includes('explain-code') || menuState.text.includes('Explain Code'), `Menu missing prompt: ${menuState.text}`);

    const firstBtn = page.locator('#p7-slash-popover button').first();
    await firstBtn.click();
    const afterClick = await page.inputValue('#chat-input');
    assert(afterClick.includes('Explain'), `Expected rendered/template text in #chat-input, got ${JSON.stringify(afterClick)}`);

    const dictDom = await page.evaluate(() => {
      const d = window.Axx?.dictation;
      return Boolean(d && typeof d.configure === 'function');
    });
    assert.strictEqual(dictDom, true, 'Axx.dictation browser controller must exist in DOM');
    const dictMod = require('./dictation-engine.js');
    assert.strictEqual(dictMod.cleanFillers('eh pues hola mundo', 'es'), 'pues hola mundo');
    assert.strictEqual(dictMod.formatForAppTone('eh pues hola mundo', 'outlook'), 'Pues hola mundo.');
    assert(dictMod.normalizeCodeDictation('const fn = open paren x close paren arrow function x').includes('=>'));
    assert.strictEqual(dictMod.classifyVoiceFastPath('abre calculadora').fast_path, true);
    assert.strictEqual(errors.length, 0, `Unexpected page errors: ${errors.join('; ')}`);
    console.log('PASS: B-019 slash prompt library popover + B-028/B-030/F-009 Axx.dictation verified in headless Chromium (0 page errors)');
  } finally {
    await browser.close();
    server.close();
  }
})();
