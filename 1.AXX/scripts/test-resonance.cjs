/**
 * PROJECT RESONANCE · pruebas sin navegador (Node).
 * Cubre la síntesis (PCM limpio, determinista, distinto por señal y paleta),
 * el enrutamiento de eventos reales y la lógica del AudioManager real de
 * Axx.html (paletas, caché, consentimiento y reposo) con un AudioContext falso.
 * No sustituye la escucha en Windows: ver docs/recovery/RESONANCE-WINDOWS-HANDOFF.md.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const resonance = require('./axx-resonance.js');
const html = fs.readFileSync(path.join(__dirname, '..', 'Axx.html'), 'utf8');
const passed = [], failed = [];
async function check(name, fn) {
  try { await fn(); passed.push(name); } catch (e) { failed.push({ name, error: e.message }); }
}

function stats(pcm) {
  let peak = 0, power = 0, sum = 0, maxStep = 0;
  for (let i = 0; i < pcm.length; i++) {
    peak = Math.max(peak, Math.abs(pcm[i])); power += pcm[i] ** 2; sum += pcm[i];
    if (i) maxStep = Math.max(maxStep, Math.abs(pcm[i] - pcm[i - 1]));
  }
  return { peak, rms: Math.sqrt(power / pcm.length), dc: Math.abs(sum / pcm.length), maxStep, first: pcm[0], last: pcm[pcm.length - 1] };
}

function originalSignalNames() {
  const start = html.indexOf('Axx.SIGNALS = {'), end = html.indexOf('};', start);
  assert.ok(start > 0 && end > start, 'Axx.SIGNALS not found in Axx.html');
  return [...html.slice(start, end).matchAll(/^\s+'?([a-z0-9-]+)'?: \{ label:/gm)].map(m => m[1]);
}

function extractClass(name, exportLine) {
  const start = html.indexOf('class ' + name + ' {'), end = html.indexOf(exportLine, start);
  assert.ok(start > 0 && end > start, name + ' not found');
  return html.slice(start, end);
}

class FakeParam { setTargetAtTime(v) { this.value = v; } setValueAtTime(v) { this.value = v; } cancelScheduledValues() {} }
class FakeContext {
  constructor() { this.state = 'running'; this.currentTime = 1; this.sampleRate = 48000; this.destination = {}; this.buffers = 0; this.started = []; this.suspends = 0; }
  createGain() { return { gain: new FakeParam(), connect() {}, disconnect() {} }; }
  createBuffer(channels, length, rate) { this.buffers++; return { numberOfChannels: channels, length, sampleRate: rate, copyToChannel() {} }; }
  createBufferSource() { const ctx = this; return { connect() {}, disconnect() {}, start() { ctx.started.push(this); }, stop() {}, onended: null }; }
  async resume() { this.state = 'running'; }
  async suspend() { this.suspends++; this.state = 'suspended'; }
}

function audioManagerSandbox(withResonance = true) {
  const timers = [];
  const sandbox = {
    Axx: { clamp: (v, a, b) => Math.min(b, Math.max(a, v)) },
    AudioContext: FakeContext,
    document: { hidden: false },
    setTimeout: (fn, ms) => { const t = { fn, ms, cleared: false }; timers.push(t); return t; },
    clearTimeout: t => { if (t) t.cleared = true; },
    Date, Math, Map, Set, Promise, Number, Object, Array, Float32Array, Error
  };
  vm.createContext(sandbox);
  vm.runInContext(extractClass('EffectGate', 'Axx.EffectGate = EffectGate;') + '\nAxx.EffectGate = EffectGate;', sandbox);
  vm.runInContext(extractClass('AudioManager', 'Axx.AudioManager = AudioManager;') + '\nAxx.AudioManager = AudioManager;', sandbox);
  const Axx = sandbox.Axx;
  Axx.SIGNALS = {};
  for (const [name, cue] of Object.entries(resonance.CUES)) Axx.SIGNALS[name] = { label: cue.label, duration: cue.duration, channel: cue.channel };
  Axx.synthesizeSignal = (name, rate) => resonance.renderMono(name, rate);
  if (withResonance) resonance.install(Axx, null);
  const runTimers = () => { for (const t of timers.splice(0)) if (!t.cleared) t.fn(); };
  return { Axx, timers, runTimers };
}

(async () => {
  await check('Every cue renders clean, non-clipped PCM in every palette at 44.1 and 48 kHz', () => {
    let count = 0;
    for (const palette of Object.keys(resonance.PALETTES)) for (const rate of [44100, 48000]) for (const name of Object.keys(resonance.CUES)) {
      const s = stats(resonance.renderMono(name, rate, palette));
      const where = JSON.stringify({ palette, rate, name, ...s });
      assert.ok(s.peak > .1 && s.peak < .9, where);
      assert.ok(s.rms > .02 && s.dc < .01 && s.maxStep < .2, where);
      assert.equal(s.first, 0, where); assert.equal(s.last, 0, where);
      count++;
    }
    assert.ok(count >= 37 * 4 * 2);
  });

  await check('Stereo output stays bounded and decorrelated (controlled width, not a mono copy)', () => {
    const { left, right } = resonance.render('live-start', 48000, 'crystal');
    let diff = 0, peak = 0;
    for (let i = 0; i < left.length; i++) { diff += Math.abs(left[i] - right[i]); peak = Math.max(peak, Math.abs(left[i]), Math.abs(right[i])); }
    assert.ok(diff / left.length > 1e-4, 'channels are identical');
    assert.ok(peak <= .7, 'stereo peak ' + peak);
  });

  await check('Rendering is deterministic and every cue has its own waveform', () => {
    const a = resonance.renderMono('success', 48000, 'obsidian'), b = resonance.renderMono('success', 48000, 'obsidian');
    assert.deepEqual(Buffer.from(a.buffer), Buffer.from(b.buffer));
    const seen = new Map();
    for (const name of Object.keys(resonance.CUES)) {
      const pcm = resonance.renderMono(name, 22050, 'obsidian');
      const key = pcm.length + ':' + Array.from(pcm.subarray(0, 400)).join();
      assert.ok(!seen.has(key), name + ' duplicates ' + seen.get(key));
      seen.set(key, name);
    }
  });

  await check('Palettes change the material of the same cue', () => {
    const lengths = new Set(), signatures = new Set();
    for (const palette of Object.keys(resonance.PALETTES)) {
      const pcm = resonance.renderMono('notification', 48000, palette);
      lengths.add(pcm.length);
      signatures.add(Array.from(pcm.subarray(200, 260)).map(v => v.toFixed(4)).join());
    }
    assert.equal(signatures.size, Object.keys(resonance.PALETTES).length);
    assert.equal(resonance.paletteName('unknown'), 'obsidian');
  });

  await check('Every original Axx signal is re-voiced and every alias resolves', () => {
    const originals = originalSignalNames();
    assert.ok(originals.length >= 21, 'parsed ' + originals.length);
    for (const name of originals) assert.ok(resonance.CUES[name], 'missing cue for ' + name);
    for (const [alias, target] of Object.entries(resonance.ALIASES)) assert.ok(resonance.CUES[target], alias + ' → ' + target);
    for (const event of ['activate', 'deactivate', 'notch-open', 'pen-open', 'live-start', 'dive-in', 'space-enter', 'act-start', 'task-start', 'task-done', 'confirm', 'error', 'notification', 'interaction', 'reconnect', 'transfer'])
      assert.ok(resonance.resolve(event), 'mandate event without cue: ' + event);
    assert.equal(resonance.resolve('constructor'), null);
    assert.equal(resonance.resolve('__proto__'), null);
  });

  await check('Rendering cost stays small enough for lazy first play', () => {
    const t = process.hrtime.bigint();
    for (const name of Object.keys(resonance.CUES)) resonance.render(name, 48000, 'obsidian');
    const perCue = Number(process.hrtime.bigint() - t) / 1e6 / Object.keys(resonance.CUES).length;
    console.log('Average render per cue (ms):', perCue.toFixed(2));
    assert.ok(perCue < 60, 'render too slow: ' + perCue);
  });

  await check('cue() uses the existing semantic bus for state and goes direct for surface taps', () => {
    const emitted = [], played = [], listeners = {};
    const win = { document: { readyState: 'complete', getElementById: () => null }, addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); } };
    const Axx = { SIGNALS: { call: { label: 'x', duration: .3 } }, synthesizeSignal: () => 'legacy' };
    Axx.companion = { emit: (type, origin, detail) => emitted.push({ type, origin, detail }), audio: { play: (...args) => { played.push(args); return true; } } };
    const r = resonance.install(Axx, Object.assign(win, { setTimeout: () => 0 }));
    assert.equal(typeof Axx.synthesizeSignalLegacy, 'function');
    assert.ok(Axx.SIGNALS['dive-in'] && Axx.SIGNALS['dive-in'].channel === 'state');
    assert.equal(typeof Axx.SIGNALS.call.family, 'string', 'legacy fallback fields kept');
    assert.equal(r.cue('task-done'), true);
    assert.deepEqual(emitted.pop(), { type: 'success', origin: 'real', detail: undefined });
    assert.equal(r.cue('click', { surface: 'notch', palette: 'soft' }), true);
    assert.deepEqual(played.pop(), ['click', 'ui', undefined, false, 'soft']);
    assert.equal(r.cue('rm -rf /'), false);
    listeners['axx-live-started'][0]();
    assert.equal(emitted.pop().type, 'live-start');
    Axx.dive = { state: { open: true } };
    listeners['axx-live-started'][0]();
    assert.equal(emitted.length, 0, 'Dive entry must not also play the LIVE cue');
    delete Axx.dive;
    listeners['axx-sound-cue'][0]({ detail: { event: 'dive-in' } });
    assert.equal(emitted.pop().type, 'dive-in');
    listeners['axx-sound-cue'][0]({ detail: { event: 42 } });
    listeners.online[0]();
    assert.equal(emitted.length, 0, 'online without a previous offline must stay silent');
    listeners.offline[0](); listeners.online[0]();
    assert.equal(emitted.pop().type, 'reconnect');
  });

  await check('AudioManager renders stereo buffers once per palette and keeps an LRU cap', async () => {
    const { Axx } = audioManagerSandbox();
    const audio = new Axx.AudioManager();
    audio.context(); audio.setConsent(true);
    audio.configure({ volume: .3, sound: 'discreet', mutedAll: false, soundCategories: { ui: true, state: true, notification: true }, soundPalette: 'crystal' });
    assert.equal(audio.palette, 'crystal');
    assert.equal(audio.play('success', 'notification'), true);
    assert.equal(audio.ctx.started[0].buffer.numberOfChannels, 2);
    const before = audio.ctx.buffers;
    audio.buffer('success');
    assert.equal(audio.ctx.buffers, before, 'cached buffer was rendered again');
    audio.configure({ volume: .3, sound: 'discreet', mutedAll: false, soundCategories: { ui: true, state: true, notification: true }, soundPalette: 'soft' });
    assert.equal(audio.cache.size, 0, 'palette change must drop old material');
    for (const name of Object.keys(resonance.CUES)) for (const p of Object.keys(resonance.PALETTES)) audio.buffer(name, p);
    assert.ok(audio.cache.size <= 48, 'cache size ' + audio.cache.size);
  });

  await check('AudioManager still blocks cues without consent, while muted, capturing or hidden', () => {
    const { Axx } = audioManagerSandbox();
    const audio = new Axx.AudioManager();
    audio.context();
    assert.equal(audio.play('confirm', 'ui'), false, 'no consent');
    audio.setConsent(true);
    audio.setContext(false, true);
    assert.equal(audio.play('confirm', 'ui'), false, 'capture');
    audio.setContext(false, false); audio.muteAll(true);
    assert.equal(audio.play('confirm', 'ui'), false, 'muted');
    audio.muteAll(false);
    assert.equal(audio.play('confirm', 'ui'), true);
  });

  await check('Discreet keeps quiet on routine taps and never repeats a notice within seconds', () => {
    const { Axx } = audioManagerSandbox();
    const audio = new Axx.AudioManager();
    audio.context(); audio.setConsent(true);
    for (const name of resonance.ROUTINE) assert.ok(resonance.CUES[name] && !audio.play(name, 'ui'), name);
    assert.equal(audio.play('error', 'state'), true);
    audio.active.clear(); audio.gate.clear(); audio.ctx.currentTime += 1;
    assert.equal(audio.play('error', 'state'), false, 'same notice one second later');
    audio.ctx.currentTime += 4;
    assert.equal(audio.play('error', 'state'), true);
    audio.profile = 'expressive';
    assert.equal(audio.play('click', 'ui'), true);
  });

  await check('Idle audio device is released after quiet time and the next cue resumes it', async () => {
    const { Axx, runTimers } = audioManagerSandbox();
    const audio = new Axx.AudioManager();
    audio.context(); audio.setConsent(true);
    assert.equal(audio.play('confirm', 'ui'), true);
    audio.setContext(true, false); // voice speaking: keep the device
    runTimers();
    assert.equal(audio.ctx.state, 'running');
    audio.setContext(false, false);
    audio.active.clear();
    runTimers();
    assert.equal(audio.ctx.state, 'suspended');
    assert.equal(audio.autoSuspended, true);
    const started = audio.ctx.started.length;
    audio.ctx.currentTime += 1;
    assert.equal(audio.play('notification', 'notification'), true);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(audio.ctx.state, 'running');
    assert.equal(audio.ctx.started.length, started + 1, 'resumed cue did not start');
    audio.setConsent(false);
    audio.active.clear(); runTimers();
    audio.ctx.currentTime += 1;
    assert.equal(audio.play('confirm', 'ui'), false, 'consent withdrawn must not resume the device');
  });

  await check('Preferences keep the palette through the existing companion decoder only', () => {
    assert.match(html, /soundPalette: 'obsidian'/);
    assert.match(html, /\['obsidian', 'crystal', 'soft', 'tactile'\]\.includes\(p\.soundPalette\)/);
    assert.match(html, /id="sound-palette"/);
    for (const key of Object.keys(resonance.PALETTES)) assert.match(html, new RegExp('<option[^>]*value="' + key + '"'));
    assert.match(html, /<script src="scripts\/axx-resonance\.js"><\/script>/);
  });

  await check('Real product hooks call the cue engine at confirmed events only', () => {
    const read = rel => fs.readFileSync(path.join(__dirname, rel), 'utf8').replace(/\r\n/g, '\n');
    assert.match(read('transfer.js'), /Recibido y verificado\.'\);pulse\(\);A\.resonance\?\.cue\('transfer-complete'\)/);
    assert.match(read('notch/spaces-portal.js'), /selectSpace\(id\);\n\s+A\.resonance\?\.cue\('space-enter'\);/);
    assert.match(read('agents/acts-studio.js'), /completed: 'act-done'/);
    const pen = read('magic-pen.js');
    for (const event of ['pen-open', 'pen-close', 'pen-result']) assert.ok(pen.includes("cue('" + event + "')"), event);
    const notch = read('notch/notch-ui.js');
    assert.match(notch, /resonance\.cue\(signal, \{ surface: 'notch', palette \}\)/);
    assert.match(html, /this\.emit\('sleep'\); this\.app\.setVisible\(false\)/);
    assert.match(read('axx-resonance.js'), /axx-dive-active/);
    assert.match(read('live/dive.js'), /classList\.add\('axx-dive-active'\)/);
  });

  console.log(JSON.stringify({ kind: 'AXX_RESONANCE_NODE', passed, failed }, null, 2));
  if (failed.length) process.exitCode = 1;
})().catch(e => { console.error(e); process.exitCode = 1; });
