'use strict';
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const { chromium } = createRequire(path.join(process.env.USERPROFILE, '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/package.json'))('playwright');

const { rendererPath } = require('./test-static-assets.cjs');
const root = path.resolve(__dirname, '..');
const output = path.resolve(process.env.AXX_THEME_EVIDENCE || path.join(root, 'evidence', 'interface-theme'));
const server = http.createServer((req, res) => {
  const file = req.url === '/' ? path.join(root, 'Axx.html') : rendererPath(req.url || '/');
  try {
    if (!file.startsWith(root) || !fs.statSync(file).isFile()) throw new Error('not found');
    const ext = path.extname(file).toLowerCase();
    const type = ({ '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.mjs': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml' })[ext] || 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': type }); res.end(fs.readFileSync(file));
  } catch { res.writeHead(404).end('Not found'); }
});

(async () => {
  fs.mkdirSync(output, { recursive: true });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const exe = process.env.AXX_TEST_CHROMIUM;
  assert.ok(exe, 'Set AXX_TEST_CHROMIUM to the installed Chromium executable.');
  const browser = await chromium.launch({ headless: true, executablePath: exe, args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
  const errors = [];
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', event => { if (event.type() === 'error') errors.push(event.text()); });
    await page.addInitScript(() => {
      window.__TAURI__ = { core: { invoke: async (name, args) => {
        const desktop = { workWidth: 1440, workHeight: 900, spaceLeft: 900, spaceRight: 540, spaceAbove: 500, spaceBelow: 400 };
        if (name === 'native_status') return { native: true, backendReady: false, shortcut: 'Alt+Shift+A', desktop };
        if (name === 'desktop_layout') return { ...desktop, ...args };
        return null;
      } }, event: { listen: async () => () => {} } };
      window.chrome = { webview: { postMessage() {}, addEventListener() {}, removeEventListener() {} } };
    });
    await page.goto(`http://127.0.0.1:${server.address().port}`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(window.Axx?.resident?.firstFrame && window.Axx?.interfaceTheme), null, { timeout: 20000 });
    await page.evaluate(() => {
      window.__panelTitleWrites = [];
      const node = document.querySelector('#panel-title');
      let prototype = node;
      while (prototype && !Object.getOwnPropertyDescriptor(prototype, 'textContent')) prototype = Object.getPrototypeOf(prototype);
      const descriptor = Object.getOwnPropertyDescriptor(prototype, 'textContent');
      Object.defineProperty(prototype, 'textContent', { ...descriptor, set(value) {
        if (this.id === 'panel-title') window.__panelTitleWrites.push({ value: String(value), stack: new Error().stack });
        descriptor.set.call(this, value);
      }});
    });
    await page.evaluate(() => Axx.companion.openFeature('settings'));
    await page.locator('#axx-interface-theme').waitFor();

    const count = await page.locator('.axx-color-presets [data-preset]').count();
    assert.equal(count, await page.evaluate(() => Axx.interfaceTheme.presets.length), 'The existing appearance editor should expose all color presets.');
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.presets[0].id), 'obsidian', 'Neutral Obsidian is the default palette.');
    const initial = await page.evaluate(() => ({ theme: Axx.interfaceTheme.value, accent: getComputedStyle(document.body).getPropertyValue('--accent').trim() }));
    assert.equal(initial.accent, '#b0baf0', 'Fresh installations should start with the non-green Indigo accent.');

    let settingsRoute = null;
    const capture = async theme => {
      await page.locator(`#axx-interface-theme [data-axx-theme="${theme}"]`).click();
      await page.locator(`.axx-color-presets [data-preset="indigo"]`).click();
      await page.waitForTimeout(80);
      const contrast = await page.evaluate(() => {
        const parse = value => {
          const hex = value.trim().match(/^#([0-9a-f]{6})$/i);
          const m = hex ? [0, 2, 4].map(i => parseInt(hex[1].slice(i, i + 2), 16)) : value.match(/\d+(?:\.\d+)?/g)?.map(Number) || [];
          return m.length >= 3 ? m.slice(0, 3).map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0) : 0;
        };
        const ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        const css = getComputedStyle(document.body);
        return { text: ratio(parse(css.getPropertyValue('--ink')), parse(css.getPropertyValue('--surface'))), action: ratio(1, parse(css.getPropertyValue('--accent-fill'))) };
      });
      assert.ok(contrast.text >= 4.5, `${theme} text contrast ${contrast.text.toFixed(2)}:1`);
      assert.ok(contrast.action >= 4.5, `${theme} button text contrast ${contrast.action.toFixed(2)}:1`);
      const route = await page.evaluate(() => ({ view: document.querySelector('#panel')?.dataset.view, title: document.querySelector('#panel-title')?.textContent.trim() }));
      const titleWrites = await page.evaluate(() => window.__panelTitleWrites);
      assert.equal(route.view, 'settings', `${theme} theme selection must not navigate away from settings.`);
      assert.equal(await page.evaluate(() => Axx.prefs.get('appearance.theme')), theme, `${theme} theme is synchronized with the versioned preference authority.`);
      if (settingsRoute) assert.deepEqual(route, settingsRoute, `Switching appearance must not change the current settings label. Writes: ${JSON.stringify(titleWrites)}`);
      else settingsRoute = route;
      await page.screenshot({ path: path.join(output, `${theme}-settings.png`), animations: 'disabled', caret: 'hide' });
    };
    await capture('dark');
    await capture('light');

    for (const mode of ['light', 'dark']) {
      for (const preset of await page.evaluate(() => Axx.interfaceTheme.presets.map(({ id }) => id))) {
        await page.locator(`#axx-interface-theme [data-axx-theme="${mode}"]`).click();
        await page.locator(`.axx-color-presets [data-preset="${preset}"]`).click();
        const result = await page.evaluate(id => {
          const palette = Axx.interfaceTheme.presets.find(item => item.id === id);
          const saved = JSON.parse(localStorage.getItem('axx.interface.customization'));
          const css = getComputedStyle(document.body);
          const parse = value => {
            const hex = value.trim().match(/^#([0-9a-f]{6})$/i);
            const m = hex ? [0, 2, 4].map(i => parseInt(hex[1].slice(i, i + 2), 16)) : value.match(/\d+(?:\.\d+)?/g)?.map(Number) || [];
            return m.length >= 3 ? m.slice(0, 3).map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0) : 0;
          };
          const ratio = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
          return { palette, saved, surface: css.getPropertyValue('--surface').trim(), accent: css.getPropertyValue('--accent').trim(), fill: css.getPropertyValue('--accent-fill').trim(), textContrast: ratio(parse(css.getPropertyValue('--ink')), parse(css.getPropertyValue('--surface'))), buttonContrast: ratio(1, parse(css.getPropertyValue('--accent-fill'))) };
        }, preset);
        assert.deepEqual(result.saved[mode], result.palette[mode], `${preset} ${mode} palette must persist to the existing preference key.`);
        assert.equal(result.surface.toLowerCase(), result.palette[mode].background);
        assert.equal(result.accent.toLowerCase(), result.palette[mode].icons);
        assert.ok(result.textContrast >= 4.5, `${preset} ${mode} text contrast ${result.textContrast.toFixed(2)}:1`);
        assert.ok(result.buttonContrast >= 4.5, `${preset} ${mode} button contrast ${result.buttonContrast.toFixed(2)}:1`);
      }
    }

    await page.locator('#axx-interface-theme [data-axx-theme="light"]').click();
    await page.locator('#axx-color-icons').evaluate(input => { input.value = '#a23d72'; input.dispatchEvent(new Event('input', { bubbles: true })); });
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).getPropertyValue('--accent').trim()), '#a23d72', 'The current mode must accept a custom accent color.');
    await page.locator('.axx-color-presets [data-preset="indigo"]').click();
    const previewBase = await page.evaluate(() => ({ theme: Axx.interfaceTheme.value, accent: Axx.interfaceTheme.accent, storedTheme: localStorage.getItem('axx.interface.theme') }));
    await page.evaluate(() => Axx.appearance.preview({ theme: 'dark', accent: '#884499' }));
    const preview = await page.evaluate(() => ({ theme: Axx.interfaceTheme.value, accent: getComputedStyle(document.body).getPropertyValue('--accent').trim(), storedTheme: localStorage.getItem('axx.interface.theme') }));
    assert.equal(preview.theme, 'dark');
    assert.equal(preview.accent, '#884499', 'Axx.appearance preview accent must reach production semantic tokens.');
    assert.equal(preview.storedTheme, previewBase.storedTheme, 'Appearance preview must not persist its temporary theme.');
    await page.evaluate(() => Axx.appearance.cancel());
    const cancelled = await page.evaluate(() => ({ theme: Axx.interfaceTheme.value, accent: Axx.interfaceTheme.accent, storedTheme: localStorage.getItem('axx.interface.theme') }));
    assert.equal(cancelled.theme, previewBase.theme, 'Cancel restores the theme active before preview.');
    assert.equal(cancelled.accent, previewBase.accent, 'Cancel restores the palette accent.');
    assert.equal(cancelled.storedTheme, previewBase.storedTheme);
    await page.evaluate(() => { Axx.appearance.preview({ theme: 'dark', accent: '#884499' }); Axx.appearance.commit(); });
    const committed = await page.evaluate(() => ({ theme: Axx.interfaceTheme.value, accent: Axx.interfaceTheme.accent, stored: JSON.parse(localStorage.getItem('axx.interface.customization')) }));
    assert.equal(committed.theme, 'dark');
    assert.equal(committed.accent, '#884499', 'Applying the Design Lab accent writes through the existing interface theme preference.');
    assert.equal(committed.stored.dark.icons, '#884499');
    const themeOnlyCommit = await page.evaluate(() => {
      const indigo = Axx.interfaceTheme.presets.find(item => item.id === 'indigo');
      const rose = Axx.interfaceTheme.presets.find(item => item.id === 'rose');
      Axx.interfaceTheme.commitAppearance('light', indigo.light.icons);
      Axx.interfaceTheme.commitAppearance('dark', rose.dark.icons);
      Axx.appearance.preview({ theme: 'light' });
      Axx.appearance.commit();
      const afterLight = JSON.parse(localStorage.getItem('axx.interface.customization'));
      Axx.appearance.preview({ theme: 'dark' });
      Axx.appearance.commit();
      const afterDark = JSON.parse(localStorage.getItem('axx.interface.customization'));
      return { afterLight, afterDark, indigo, rose };
    });
    assert.equal(themeOnlyCommit.afterLight.light.icons, themeOnlyCommit.indigo.light.icons, 'Switching to light without editing the accent preserves the light palette.');
    assert.equal(themeOnlyCommit.afterDark.dark.icons, themeOnlyCommit.rose.dark.icons, 'Switching to dark without editing the accent preserves the dark palette.');
    const chatBackgrounds = {};
    for (const theme of ['dark', 'light']) {
      await page.evaluate(theme => {
        const preset = Axx.interfaceTheme.presets.find(item => item.id === 'indigo');
        Axx.interfaceTheme.commitAppearance(theme, preset[theme].icons);
        Axx.companion.openFeature('voices');
      }, theme);
      await page.waitForFunction(() => !document.querySelector('#view-voices')?.hidden, null, { timeout: 5000 });
      const voiceTheme = await page.evaluate(() => {
        const host = document.querySelector('.voice-studio-now');
        const title = host?.querySelector('strong');
        const probe = document.createElement('span');
        probe.style.background = 'var(--surface-subtle)';
        document.body.append(probe);
        const expectedSurface = getComputedStyle(probe).backgroundColor;
        probe.remove();
        const probeText = document.createElement('span');
        probeText.style.color = 'var(--ink)';
        document.body.append(probeText);
        const expectedText = getComputedStyle(probeText).color;
        probeText.remove();
        return {
          surface: host ? getComputedStyle(host).backgroundColor : '',
          surfaceImage: host ? getComputedStyle(host).backgroundImage : '',
          title: title ? getComputedStyle(title).color : '',
          expectedSurface,
          expectedText,
        };
      });
      assert.equal(voiceTheme.surface, voiceTheme.expectedSurface, `${theme} voice surfaces follow active tonal tokens.`);
      assert.equal(voiceTheme.surfaceImage, 'none', `${theme} voice card has no theme-inconsistent gradient.`);
      assert.equal(voiceTheme.title, voiceTheme.expectedText, `${theme} voice text follows active text tokens.`);
      await page.screenshot({ path: path.join(output, `${theme}-voices.png`), animations: 'disabled', caret: 'hide' });
    }
    for (const theme of ['dark', 'light']) {
      await page.evaluate(theme => {
        const preset = Axx.interfaceTheme.presets.find(item => item.id === 'indigo');
        Axx.interfaceTheme.commitAppearance(theme, preset[theme].icons);
        Axx.companion.openFeature('chat');
      }, theme);
      await page.waitForFunction(() => document.querySelector('#panel')?.dataset.view === 'chat', null, { timeout: 5000 });
      const chatTheme = await page.evaluate(() => {
        const panel = document.querySelector('#panel[data-view=chat]');
        const probe = document.createElement('span');
        probe.style.background = 'var(--surface)';
        document.body.append(probe);
        const expectedSurface = getComputedStyle(probe).backgroundColor;
        probe.remove();
        return { background: getComputedStyle(panel).backgroundColor, foreground: getComputedStyle(panel).color, expectedSurface, theme: Axx.interfaceTheme.value };
      });
      assert.equal(chatTheme.theme, theme, `${theme} conversation route uses the selected interface theme.`);
      assert.notEqual(chatTheme.foreground, 'rgba(0, 0, 0, 0)', `${theme} conversation text remains visible.`);
      chatBackgrounds[theme] = chatTheme.background;
      await page.screenshot({ path: path.join(output, `${theme}-chat.png`), animations: 'disabled', caret: 'hide' });
    }
    assert.notEqual(chatBackgrounds.dark, chatBackgrounds.light, 'Conversation surface visibly follows dark and light palettes.');
    await page.evaluate(() => {
      localStorage.setItem('axx.interface.theme', 'light');
      localStorage.setItem(Axx.prefs.KEY, JSON.stringify({ schemaVersion: 1, appearance: { theme: 'dark' } }));
    });
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(Axx?.interfaceTheme && Axx?.prefs), null, { timeout: 15000 });
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'light', 'The established light theme survives startup when the versioned preference contains an older default.');
    assert.equal(await page.evaluate(() => Axx.prefs.get('appearance.theme')), 'light', 'Startup reconciles the existing light theme into Axx.prefs.');
    await page.evaluate(() => Axx.interfaceTheme.apply('light'));
    await page.evaluate(() => Axx.companion.openFeature('settings'));
    const prefsBeforeLab = await page.evaluate(() => JSON.stringify(Axx.prefs.get()));
    await page.evaluate(() => Axx.liveUiBridge.openDesignLab());
    await page.waitForSelector('#axx-design-lab-modal #panel #view-settings:not([hidden])', { timeout: 10000 });
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'light', 'Opening the Design Lab retains the active light theme.');
    await page.locator('#dl-cancel').click();
    await page.waitForFunction(() => !document.querySelector('#axx-design-lab-modal') && !Axx.prefs.hasTransaction);
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'light', 'Cancelling the untouched Design Lab restores the existing light theme.');
    assert.equal(await page.evaluate(() => JSON.stringify(Axx.prefs.get())), prefsBeforeLab, 'Cancelling the untouched Design Lab leaves the preference store unchanged.');
    await page.evaluate(() => Axx.companion.openFeature('settings'));
    await page.evaluate(() => Axx.liveUiBridge.openDesignLab());
    await page.waitForSelector('#axx-design-lab-modal #panel #view-settings:not([hidden])', { timeout: 10000 });
    await page.locator('#dl-apply').click();
    await page.waitForFunction(() => !document.querySelector('#axx-design-lab-modal') && !Axx.prefs.hasTransaction);
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'light', 'Applying an untouched Design Lab preserves the existing light theme.');
    assert.equal(await page.evaluate(() => Axx.prefs.get('appearance.theme')), 'light', 'Applying the Design Lab leaves the versioned preference theme aligned.');
    await page.evaluate(() => Axx.liveUiBridge.openDesignLab());
    await page.waitForSelector('#axx-design-lab-modal #panel #view-settings:not([hidden])', { timeout: 10000 });
    await page.locator('#dl-controls [data-setting="theme"]').selectOption('dark');
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'dark', 'Design Lab theme changes update the live preview.');
    await page.locator('#dl-cancel').click();
    await page.waitForFunction(() => !document.querySelector('#axx-design-lab-modal') && !Axx.prefs.hasTransaction);
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'light', 'Cancelling a theme preview restores the active light theme.');
    assert.equal(await page.evaluate(() => Axx.prefs.get('appearance.theme')), 'light', 'Cancelling a theme preview leaves the persisted theme unchanged.');
    await page.evaluate(() => Axx.companion.openFeature('settings'));
    await page.evaluate(() => Axx.liveUiBridge.openDesignLab());
    await page.waitForSelector('#axx-design-lab-modal #panel #view-settings:not([hidden])', { timeout: 10000 });
    await page.locator('#dl-controls [data-setting="theme"]').selectOption('dark');
    await page.locator('#dl-apply').click();
    await page.waitForFunction(() => !document.querySelector('#axx-design-lab-modal') && !Axx.prefs.hasTransaction);
    assert.equal(await page.evaluate(() => Axx.interfaceTheme.value), 'dark', 'Applying a Design Lab theme persists the selected theme.');
    assert.equal(await page.evaluate(() => Axx.prefs.get('appearance.theme')), 'dark', 'The selected theme remains aligned in Axx.prefs.');
    // Exercise edge movement in a clean native-renderer page. The settings/design-lab
    // route above intentionally changes motion and pointer state, so it is unsuitable
    // for a deterministic animation assertion.
    const edgeContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'no-preference' });
    const edgePage = await edgeContext.newPage();
    edgePage.on('pageerror', error => errors.push(error.message));
    edgePage.on('console', event => { if (event.type() === 'error') errors.push(event.text()); });
    await edgePage.addInitScript(() => {
      const desktop = { workWidth: 1440, workHeight: 900, spaceLeft: 720, spaceRight: 720, spaceAbove: 450, spaceBelow: 450 };
      window.__TAURI__ = { core: { invoke: async (name, args) => {
        if (name === 'native_status') return { native: true, backendReady: false, shortcut: 'Alt+Shift+A', desktop };
        if (name === 'desktop_layout') return { ...desktop, ...args };
        return null;
      } }, event: { listen: async () => () => {} } };
      window.chrome = { webview: { postMessage() {}, addEventListener() {}, removeEventListener() {} } };
    });
    await edgePage.goto(`http://127.0.0.1:${server.address().port}`, { waitUntil: 'domcontentloaded' });
    await edgePage.waitForFunction(() => Boolean(window.Axx?.resident?.firstFrame && window.Axx?.companion && window.Axx?.app?.renderer), null, { timeout: 20000 });
    await edgePage.locator('#panel').evaluate(panel => { panel.hidden = true; });
    const edgeTargets = {};
    for (const [edge, geometry] of Object.entries({
      left: { spaceLeft: 0, spaceRight: 1440, spaceAbove: 450, spaceBelow: 450 },
      right: { spaceLeft: 1440, spaceRight: 0, spaceAbove: 450, spaceBelow: 450 },
      top: { spaceLeft: 720, spaceRight: 720, spaceAbove: 0, spaceBelow: 900 },
      bottom: { spaceLeft: 720, spaceRight: 720, spaceAbove: 900, spaceBelow: 0 },
    })) {
      await edgePage.evaluate(value => {
        Axx.app.store.data.settings.reducedMotion = false;
        Axx.app.store.data.settings.staticMode = false;
        Axx.companion.data.prefs.mode = 'companion';
        Axx.companion.data.prefs.follow = false;
        Axx.companion.drag = null;
        Axx.companion.dockDrag = null;
        Axx.companion.pointer.known = false;
        Axx.companion.pointer.inside = false;
        Axx.companion.follower.tx = 720;
        Axx.companion.follower.ty = 450;
        Axx.companion.follower.sx.reset(720);
        Axx.companion.follower.sy.reset(450);
        Axx.resident.geometry = { workWidth: 1440, workHeight: 900, ...value };
        for (let frame = 0; frame < 3; frame++) Axx.companion.frame(1 / 60);
      }, geometry);
      edgeTargets[edge] = await edgePage.evaluate(() => ({ stretch: [...Axx.app.renderer.stretch], geometry: { ...Axx.resident.geometry }, mode: Axx.companion.data.prefs.mode, reduced: Axx.companion.reduced, follower: { x: Axx.companion.follower.x, y: Axx.companion.follower.y } }));
      await edgePage.screenshot({ path: path.join(output, `avatar-edge-${edge}.png`), animations: 'disabled', caret: 'hide' });
    }
    assert.ok(edgeTargets.left.stretch[0] > 0.08 && edgeTargets.right.stretch[0] < -0.08, `Avatar edge response is asymmetric: ${JSON.stringify(edgeTargets)}`);
    assert.ok(edgeTargets.top.stretch[1] > 0.08 && edgeTargets.bottom.stretch[1] < -0.08, `Avatar vertical edge response is asymmetric: ${JSON.stringify(edgeTargets)}`);
    await edgePage.emulateMedia({ reducedMotion: 'reduce' });
    const reducedMotionState = await edgePage.evaluate(() => {
      Axx.app.store.data.settings.reducedMotion = true;
      Axx.companion.tick(); // The production tick reconciles the stored setting to the companion motion state.
      Axx.resident.geometry = { workWidth: 1440, workHeight: 900, spaceLeft: 0, spaceRight: 1440, spaceAbove: 0, spaceBelow: 900 };
      Axx.companion.frame(1 / 60);
      return { reduced: Axx.companion.reduced, stretch: [...Axx.app.renderer.stretch] };
    });
    const reducedEdgeTarget = reducedMotionState.stretch;
    assert.equal(reducedMotionState.reduced, true, 'Reduced motion setting propagates through the production companion tick.');
    assert.ok(Math.abs(reducedEdgeTarget[0]) < 0.01 && Math.abs(reducedEdgeTarget[1]) < 0.01, `Reduced motion must suppress edge lean: ${JSON.stringify(reducedEdgeTarget)}`);
    fs.writeFileSync(path.join(output, 'avatar-edge-results.json'), JSON.stringify({
      schema_version: 1,
      environment: 'Chromium headless with controlled Tauri geometry bridge; production AXX renderer and Companion frame loop',
      viewport: '1440x900',
      edgeTargets,
      reducedMotion: reducedMotionState,
    }, null, 2) + '\n');
    await edgeContext.close();
    await page.waitForTimeout(120);
    assert.deepEqual(errors, [], `Unexpected browser errors: ${errors.join('; ')}`);
    console.log(`PASS: ${count} palettes; light/dark persistence; custom accent; WCAG text/button contrast; no browser errors. Evidence: ${output}`);
  } finally { await browser.close(); server.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
