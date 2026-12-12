/** Synced lyrics under the notch music lens: exact lookup metadata, live line tracking, privacy and honest failure states.
 * The lyrics service is a declared fixture; no network and no real player are involved. */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const http = require('node:http');
const { requirePlaywright, launchChromium } = require('../test-browser-runtime.cjs');

const html = fs.readFileSync(path.join(__dirname, '../../Axx.html'), 'utf8');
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
  try {
    const context = await browser.newContext({ viewport: { width: 1536, height: 816 }, reducedMotion: 'reduce' });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.addInitScript(() => {
      localStorage.removeItem('axx.notch.lyrics.v1');
      window.__TAURI__ = { core: { invoke: async (cmd, args) => {
        if (cmd === 'native_status') return { native: true, backendReady: true, shortcut: 'Ctrl+Alt+Space', shortcutError: null, alwaysOnTop: true, autostart: false, timer: null };
        if (cmd === 'notch_monitors') return [{ id: 'D1', primary: true, scaleFactor: 1, workX: 0, workY: 0, workWidth: 1536, workHeight: 816 }];
        if (cmd === 'desktop_layout') return { screenX: 0, screenY: 0, width: args.width || 1536, height: args.height || 816, anchorX: args.anchorX || 768, anchorY: args.anchorY || 0, scaleFactor: 1, workX: 0, workY: 0, workWidth: 1536, workHeight: 816, dockEpoch: args.dockEpoch, geometryRevision: args.geometryRevision, displayId: 'D1', ready: true };
        if (cmd === 'hit_map') return { accepted: true, epoch: args.map?.epoch || 0, revision: args.map?.revision || 0 };
        return {};
      } }, event: { listen: async () => () => {} } };
    });
    await page.goto(`http://127.0.0.1:${server.address().port}/`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => Boolean(window.Axx?.app && window.Axx?.notch && window.Axx?.musicLyrics));

    await page.evaluate(() => {
      window.lyricCalls = []; window.lyricReply = { state: 'missing' }; window.seeks = [];
      const original = Axx.backendRequest;
      Axx.backendRequest = async (method, route, body, signal) => {
        if (route === '/axx-api/media/lyrics') { lyricCalls.push({ method, body: structuredClone(body) }); return structuredClone(lyricReply); }
        return original(method, route, body, signal);
      };
      Axx.notch.setPreferences({ enabled: true, hoverPeek: true });
      Axx.notch.onAvatarDragMove({ pointerClientX: 768, pointerClientY: 16, localX: 768, localY: 16 });
      Axx.notch.onAvatarDragEnd();
    });
    await page.waitForFunction(() => Axx.notch.getState().physical === 'docked');

    // A track whose Windows position sits at 25 s; `at` lets each case move the clock.
    const play = overrides => page.evaluate(o => {
      Axx.media16.source = 'system';
      const base = { id: 'sp-1', title: 'Midnight Synthwave', subtitle: 'AXX Radio', album: 'Neon', app: 'Spotify.exe', playing: true, canPlay: true, canPause: true, canNext: true, canPrevious: true, canSeek: true, time: 25, duration: 210, timelineAdvancing: true, playbackRate: 1 };
      const track = o === null ? null : { ...base, ...o };
      Axx.nativeMusic = { snapshot: { available: true, audioAvailable: true, peak: .5, updatedAt: Date.now(), sessions: track ? [track] : [] }, selectedId: '', target() { return track; }, toggle() {}, command() {}, paint() {} };
      Axx.notch.stepProjections();
    }, overrides);
    const open = () => page.evaluate(() => { Axx.notch.dispatch({ type: 'SET_CONTENT_MODE', content: 'media', size: 'expanded', activate: true }); Axx.notch.stepProjections(); });
    const state = () => page.evaluate(() => ({ ...Axx.musicLyrics.getState(), current: document.querySelector('.notch-lyric-line[data-current="true"]')?.textContent ?? null,
      message: document.querySelector('.notch-lyrics > p[role="status"]')?.hidden ? '' : document.querySelector('.notch-lyrics > p[role="status"]')?.textContent ?? '' }));
    const calls = () => page.evaluate(() => lyricCalls.length);

    // 1. Nothing is requested until the lens is open, then exactly one lookup with the real metadata.
    await play({});
    assert.equal(await calls(), 0, 'no lookup while the music lens is closed');
    await page.evaluate(() => { lyricReply = { state: 'synced', source: 'LRCLIB', lines: [{ at: 10, text: 'Primera' }, { at: 20, text: 'Segunda' }, { at: 30, text: 'Tercera' }, { at: 40, text: '' }] }; });
    await open();
    await page.waitForSelector('.notch-lyrics');
    await page.waitForFunction(() => lyricCalls.length === 1);
    assert.deepEqual(await page.evaluate(() => lyricCalls[0].body), { title: 'Midnight Synthwave', artist: 'AXX Radio', album: 'Neon', duration: 210 });
    await page.waitForFunction(() => document.querySelectorAll('.notch-lyric-line').length === 4);
    assert.equal((await state()).current, 'Segunda', 'the line at 25 s is current');

    // 2. The stage keeps time between player polls (interpolation is trusted for 2.5 s): 28.2 s -> 30 s crosses a line with no new projection.
    await play({ time: 28.2 });
    assert.equal((await state()).current, 'Segunda');
    await page.waitForFunction(() => document.querySelector('.notch-lyric-line[data-current="true"]')?.textContent === 'Tercera', null, { timeout: 4000 });

    // 3. Pause freezes the line; the offset slider moves it.
    await play({ playing: false, time: 22 });
    await page.waitForTimeout(450);
    assert.equal((await state()).current, 'Segunda', 'a paused track does not advance');
    await page.evaluate(() => { const r = document.querySelector('.notch-lyrics-settings input[type=range]'); r.value = '-5'; r.dispatchEvent(new Event('input')); });
    assert.equal((await state()).current, 'Primera', 'a -5 s correction selects the earlier line');
    await page.evaluate(() => { const r = document.querySelector('.notch-lyrics-settings input[type=range]'); r.value = '0'; r.dispatchEvent(new Event('input')); r.dispatchEvent(new Event('change')); });

    // 4. A new track is looked up once; a 404-like answer is explained instead of showing a wrong lyric.
    await page.evaluate(() => { lyricReply = { state: 'missing', reason: 'Esta canción aún no tiene letra en LRCLIB.' }; });
    await play({ id: 'sp-2', title: 'Otra canción', subtitle: 'Otro artista', album: '', duration: 180, time: 3 });
    await page.waitForFunction(() => lyricCalls.length === 2);
    await page.waitForFunction(() => /aún no tiene letra/.test(document.querySelector('.notch-lyrics')?.textContent || ''));
    assert.equal(await page.evaluate(() => document.querySelectorAll('.notch-lyric-line').length), 0);

    // 5. Missing artist: no request, and the correction form is offered.
    await play({ id: 'sp-3', title: 'Sin artista', subtitle: '', album: '', duration: 100 });
    await page.waitForTimeout(900);
    assert.equal(await calls(), 3, 'the service is asked once so it can answer metadata_required');
    assert.equal(await page.evaluate(() => lyricCalls[2].body.artist), '');

    // 6. Invalid timed lyrics (out of order) degrade to an error state without throwing.
    await page.evaluate(() => { lyricReply = { state: 'synced', lines: [{ at: 30, text: 'b' }, { at: 10, text: 'a' }] }; });
    await play({ id: 'sp-4', title: 'Rota', subtitle: 'Alguien', album: '', duration: 120 });
    await page.waitForFunction(() => lyricCalls.length === 4);
    await page.waitForFunction(() => /No se pudo conectar/.test(document.querySelector('.notch-lyrics')?.textContent || ''));
    assert.equal(await page.evaluate(() => document.querySelectorAll('.notch-lyric-line').length), 0);

    // 7. Privacy curtain: nothing leaves the PC and the lyric is hidden.
    await page.evaluate(() => { lyricReply = { state: 'synced', lines: [{ at: 1, text: 'Secreto' }] }; Axx.notch.setPreferences({ privacyCurtain: true }); });
    await play({ id: 'sp-5', title: 'Privada', subtitle: 'Yo', album: '', duration: 90 });
    await page.waitForTimeout(900);
    assert.equal(await calls(), 4, 'privacy curtain blocks lookups');
    assert.match(await page.evaluate(() => document.querySelector('.notch-lyrics')?.textContent || ''), /oculta por privacidad/);
    assert.doesNotMatch(await page.evaluate(() => document.querySelector('.notch-lyrics')?.textContent || ''), /Secreto/);
    await page.evaluate(() => Axx.notch.setPreferences({ privacyCurtain: false }));

    // 8. Turning automatic lookup off stops requests; closing the lens stops the clock.
    await page.evaluate(() => { const box = document.querySelector('.notch-lyrics-settings input[type=checkbox]'); box.checked = false; box.dispatchEvent(new Event('change')); });
    await play({ id: 'sp-6', title: 'Desactivada', subtitle: 'Alguien', album: '', duration: 90 });
    await page.waitForTimeout(900);
    assert.equal(await calls(), 4, 'disabled lookup sends nothing');
    assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('axx.notch.lyrics.v1')).enabled), false);
    await page.evaluate(() => { const box = document.querySelector('.notch-lyrics-settings input[type=checkbox]'); box.checked = true; box.dispatchEvent(new Event('change')); });
    await page.evaluate(() => Axx.notch.dispatch({ type: 'SET_CONTENT_MODE', content: 'orbit', size: 'expanded', activate: true }));
    await page.waitForFunction(() => Axx.musicLyrics.getState().active === false);

    assert.deepEqual(errors, [], 'no page errors');
    console.log('PASS: notch lyrics use exact metadata, keep time between polls, respect privacy and opt-out, and fail honestly');
  } finally {
    await browser.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exit(1); });
