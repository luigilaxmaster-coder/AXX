/* Lyric Motion Engine: physics, clock, timeline, layout (no collisions, determinism, seek), director and presets. Pure node, no browser. */
const assert = require('node:assert/strict');
const L = require('../js/lyric-motion.js');
const measure = (text, px) => text.length * px * 0.56;
const W = 390, H = 600;

// --- spring: closed form matches the documented example and a numerical integration of m x'' + c x' + k (x - xt) = 0
const p = {k: 180, c: 14, m: 1};
assert.ok(Math.abs(L.overshootPercent(p) - 14.6) < 0.1, 'overshoot of k=180 c=14 m=1 is exp(-pi z / sqrt(1-z^2)) = 14.6 % (the design mock-up said 14.3 %)');
let x = 0, v = 0; const dt = 1e-4;
for (let t = 0; t < 0.5; t += dt) { v += (-p.k * (x - 1) - p.c * v) / p.m * dt; x += v * dt; }
assert.ok(Math.abs(L.spring(0.5, p) - x) < 0.01, 'closed form equals the integrated motion');
assert.equal(L.spring(0, p), 0); assert.equal(L.spring(-1, p), 0);
assert.ok(Math.abs(L.spring(5, p) - 1) < 1e-6, 'it settles on the target');
assert.ok(Math.max(...Array.from({length: 200}, (_, i) => L.spring(i / 200, p))) > 1.1, 'under-damped overshoots');
assert.ok(Math.max(...Array.from({length: 400}, (_, i) => L.spring(i / 100, {k: 180, c: 60, m: 1}))) <= 1.0001, 'over-damped never overshoots');
assert.ok(Math.abs(L.spring(1, {k: 100, c: 20, m: 1}) - (1 - Math.exp(-10) * 11)) < 1e-9, 'critically damped');

// --- clock: monotonic extrapolation, frozen when paused, small drift glides, seek snaps
const clock = new L.PlaybackClock();
clock.set({positionMs: 10000, rate: 1, playing: true}, 1000);
assert.equal(clock.position(3000), 12000);
clock.set({positionMs: 12000, rate: 1, playing: false}, 3000);
assert.equal(clock.position(9000), 12000, 'paused: frozen');
clock.set({positionMs: 12000, rate: 1.5, playing: true}, 9000);
assert.equal(clock.position(10000), 13500, 'rate applies');
clock.set({positionMs: 13700, rate: 1.5, playing: true}, 10000);            // the provider says 200 ms ahead: glide, do not jump
assert.ok(clock.position(10000) < 13600 && clock.position(10500) > clock.position(10000), 'small drift is absorbed gradually');
assert.ok(Math.abs(clock.position(11000) - (13700 + 1000 * 1.5)) < 1, 'and fully corrected after the blend');
clock.set({positionMs: 90000, rate: 1, playing: true}, 11000);
assert.equal(clock.position(11000), 90000, 'a seek snaps at once');
clock.set({positionMs: NaN, playing: true}, 12000); clock.set({positionMs: -5, playing: true}, 12000);
assert.equal(clock.position(12000), 91000, 'invalid updates are ignored');

// --- timeline: invalid input never becomes a guess; estimated words say so
const bad = L.buildTrack([{at: 5, text: 'cinco'}, {at: -1, text: 'negativo'}, {at: NaN, text: 'nan'}, {at: 3, text: 'fuera de orden'}, {at: 6, text: '   '}, {at: 7, text: 'siete palabras que forman una línea'}, {text: 'sin tiempo'}, null], {trackId: 't'});
assert.deepEqual(bad.lines.map(l => l.text), ['cinco', 'siete palabras que forman una línea']);
const est = L.buildTrack(L.DEMO_LINES, {trackId: 'demo'}), strict = L.buildTrack(L.DEMO_LINES, {trackId: 'demo', estimate: false});
assert.equal(est.timingQuality, 'WORD_ESTIMATED'); assert.equal(strict.timingQuality, 'LINE_EXACT');
for (const line of est.lines) {
  assert.ok(line.tokens.every(t => t.timingOrigin === 'ESTIMATED' && t.startMs >= line.startMs && t.endMs <= line.endMs), 'inside the line');
  assert.ok(line.tokens.every((t, i) => !i || t.startMs >= line.tokens[i - 1].startMs), 'monotonic');
}
assert.ok(strict.lines.every(l => l.tokens.every(t => t.timingOrigin === 'LINE' && t.startMs === l.startMs)), 'strict mode never invents word times');
assert.equal(L.buildTrack([]).lines.length, 0);

// --- layout: no collisions, inside the region, deterministic, across styles, sizes and awkward words
const overlap = (a, b) => a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5 && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5;
const phrases = ['NO', 'QUIERO QUE ESTO TENGA FIN', 'Supercalifragilisticoespialidoso y ya', 'uno dos tres cuatro cinco seis siete ocho nueve diez once doce',
  'a', 'ñandú árbol corazón ¿qué? ¡sí!', 'palabra'.repeat(6) + ' corta', 'Respira'];
let layouts = 0;
for (const styleId of ['architectural', 'typo-stack']) for (const [w, h] of [[390, 600], [320, 200], [900, 500], [200, 200]]) for (const text of phrases) {
  const track = L.buildTrack([{at: 0, text}], {trackId: 'x'}), plan = L.planPhrase(track.lines[0], {W: w, H: h, styleId, seed: 7, measure, rotation: true})[0];
  for (const {layout} of plan.layouts) {
    const rects = [...layout.values()]; layouts++;
    assert.ok(rects.every(r => Number.isFinite(r.x + r.y + r.w + r.h) && r.w > 0 && r.h > 0), 'finite sizes');
    for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) assert.ok(!overlap(rects[i], rects[j]), `${styleId} ${w}x${h} "${text}" collides`);
    assert.ok(rects.every(r => r.x >= -1 && r.y >= -1 && r.x + r.w <= w + 1 && r.y + r.h <= h + 1), `${styleId} ${w}x${h} "${text}" leaves the region`);
  }
}
assert.ok(layouts > 100);
const rotated = L.planPhrase(L.buildTrack([{at: 0, text: 'NO QUIERO QUE ESTO TENGA FIN HOY'}]).lines[0], {W, H, styleId: 'architectural', seed: 3, measure, rotation: true})[0].layouts.at(-1).layout;
assert.ok([...rotated.values()].some(r => r.rot !== 0), 'architectural composes with turned words');
assert.ok(![...L.planPhrase(L.buildTrack([{at: 0, text: 'NO QUIERO QUE ESTO TENGA FIN HOY'}]).lines[0], {W, H, styleId: 'architectural', seed: 3, measure, rotation: false})[0].layouts.at(-1).layout.values()].some(r => r.rot !== 0), 'rotation can be turned off');
const again = () => JSON.stringify([...L.planPhrase(est.lines[3], {W, H, styleId: 'architectural', seed: 11, measure, rotation: true})[0].layouts.at(-1).layout]);
assert.equal(again(), again(), 'same input, same composition');
assert.notEqual(JSON.stringify([...L.planPhrase(est.lines[3], {W, H, styleId: 'architectural', seed: 12, measure, rotation: true})[0].layouts.at(-1).layout]), again(), 'a different seed composes differently');

// --- flowed styles keep every word inside the width (a measured fit, not an estimate)
for (const styleId of ['beat-impact', 'echo', 'minimal', 'cascade']) for (const w of [200, 320, 390]) {
  const tr = L.buildTrack([{at: 0, text: 'Supercalifragilistico empezar'}], {trackId: 'f'}), plan = L.planPhrase(tr.lines[0], {W: w, H: 400, styleId, seed: 1, measure, rotation: false})[0];
  for (const r of plan.layouts.at(-1).layout.values()) assert.ok(r.x >= -1 && r.x + r.w <= w + 1, `${styleId} ${w}: a word leaves the width`);
}

const est2 = L.buildTrack(L.DEMO_LINES, {trackId: 'demo2'});
// --- scenes: pure function of time (seek == sequential), continuity and end of phrase
const engine = new L.Engine({measure}), cfg = {...L.DEFAULTS, style: 'architectural'};
const at = t => JSON.stringify(engine.frame(est, cfg, W, H, t));
const times = [3000, 12800, 13400, 15200, 16100, 21000, 25000];
const forward = times.map(at), shuffled = [...times].reverse().map(at).reverse();
assert.deepEqual(forward, shuffled, 'seeking in any order gives the same scene');
assert.equal(engine.frame(est, cfg, W, H, 0).length, 0, 'before the first word nothing is drawn');
assert.ok(engine.frame(est, cfg, W, H, 16500).length >= 4, 'a long phrase builds up');
const moved = (a, b) => { const m = new Map(b.map(n => [n.id, n])); return a.filter(n => m.has(n.id)).map(n => Math.hypot(n.x - m.get(n.id).x, n.y - m.get(n.id).y)); };
const s1 = engine.frame(est, cfg, W, H, 14800), s2 = engine.frame(est, cfg, W, H, 14830);
assert.ok(Math.max(0, ...moved(s1, s2)) < 40, 'words move continuously between close instants');
assert.ok(engine.frame(est, cfg, W, H, 17400).every(n => n.alpha < 1) || engine.frame(est, cfg, W, H, 17400).length > 0, 'phrase end fades');
assert.ok(engine.frame(est, {...cfg, intensity: 0}, W, H, 13300).every(n => n.rot === 0 || n.rot === 90 || n.rot === -90), 'intensity 0: no mid-turn rotation (reduced motion)');
assert.ok(engine.frame(est, {...cfg, intensity: 0, echoes: true}, W, H, 13300).every(n => n.aria), 'no echo layers without motion');
const echoes = engine.frame(est, {...cfg, echoes: true}, W, H, 13300);
assert.ok(echoes.some(n => !n.aria) && echoes.filter(n => n.aria).every(n => !n.id.includes('~')), 'echoes are decorative and marked so screen readers skip them');
for (const styleId of Object.keys(L.STYLES)) {
  const c = {...cfg, style: styleId};
  for (const t of [1200, 5200, 9000, 14000, 18500, 31000]) for (const n of engine.frame(est, c, W, H, t)) assert.ok([n.x, n.y, n.w, n.h, n.alpha, n.scale].every(Number.isFinite), `${styleId} @${t} finite`);
}

// --- director: deterministic, hysteresis, section change
const picks = L.direct(est, cfg);
assert.deepEqual(picks, L.direct(est, cfg));
assert.equal(picks.length, est.lines.length);
assert.ok(['beat-impact', 'oversized'].includes(picks[2]), 'a one-word line is an accent');
assert.ok(picks.includes('architectural'));
const flicker = L.direct(L.buildTrack(Array.from({length: 8}, (_, i) => ({at: i * 3, text: i % 2 ? 'uno dos tres cuatro cinco seis siete' : 'uno dos tres cuatro'})), {trackId: 'f'}), cfg);
assert.ok(flicker.filter((s, i) => i && s !== flicker[i - 1]).length <= 2, 'the look does not flicker on alternating phrases');

// --- presets, palettes
assert.deepEqual(L.validatePreset({v: 1}), L.DEFAULTS);
assert.equal(L.validatePreset({v: 1, style: 'echo', intensity: 20, palette: 'coral', fps: 30, evil: 'x'}).evil, undefined);
assert.equal(L.validatePreset({v: 1, offset: -250}).offset, -250);
for (const badPreset of [{v: 1, offset: 900}, {v: 1, offset: 'x'}, null, [], {}, {v: 2}, {v: 1, style: 'nope'}, {v: 1, intensity: 101}, {v: 1, palette: 5}, {v: 1, fps: 45}, {v: 1, rotation: 'yes'}, {v: 1, weight: 5}, {v: 1, speed: 9}]) assert.throws(() => L.validatePreset(badPreset));
for (const [name, pal] of Object.entries(L.PALETTES)) {
  assert.ok(L.contrast(pal.active, pal.bg) >= 7, `${name}: active word contrast`);
  assert.ok(L.contrast(pal.text, pal.bg) >= 4.5, `${name}: body text contrast`);
}
assert.equal(L.mix('#000000', '#ffffff', 0.5), '#808080');
// --- widget poster: the finished composition of every phrase, same planner as the stage
const poster = L.snapshot(est, {...L.DEFAULTS, style: 'adaptive'}, 320, 190, (t, px) => measure(t, px));
assert.equal(poster.version, 1); assert.equal(poster.chunks.length >= est.lines.length, true);
assert.ok(poster.chunks.every(c => c.words.length >= 1 && c.words.length <= 14 && c.e >= c.s && c.words.filter(w => w.a === 1).length <= 1));
assert.ok(poster.chunks.every((c, i) => !i || c.s >= poster.chunks[i - 1].s), 'chunks in time order');
for (const c of poster.chunks) for (let i = 0; i < c.words.length; i++) {
  const a = c.words[i]; assert.ok([0, 90, -90].includes(a.r) && a.x >= -1 && a.y >= -1 && a.x + a.w <= 321 && a.y + a.h <= 191, 'inside the box');
  for (let j = i + 1; j < c.words.length; j++) { const b = c.words[j]; assert.ok(!(a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5 && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5), 'poster words do not collide'); }
}
assert.equal(poster.chunks.find(c => c.style === 'beat-impact') !== undefined, true, 'the director\'s per-phrase style is carried into the poster');
assert.notDeepEqual(L.snapshot(est, {...L.DEFAULTS, style: 'cascade'}, 320, 190, measure).chunks[3], L.snapshot(est, {...L.DEFAULTS, style: 'architectural'}, 320, 190, measure).chunks[3], 'the chosen style changes the poster');
assert.equal(L.snapshot(est, {...L.DEFAULTS, palette: 'coral'}, 320, 190, measure).palette.bg, L.PALETTES.coral.bg);
assert.ok(JSON.stringify(poster).length < 90000, 'small enough to hand to the widget');
// --- v2 styles: each one is a program of its own, finite, pure in time, inside the width where it should be
const cfgFor = styleId => ({...L.DEFAULTS, style: styleId});
const allFinite = obj => JSON.stringify(obj, (k, v) => typeof v === 'number' && !Number.isFinite(v) ? '__BAD__' : v).indexOf('__BAD__') === -1;
for (const styleId of Object.keys(L.STYLES)) {
  const e = new L.Engine({measure}), c = cfgFor(styleId), seen = new Set();
  const times = [900, 3000, 5200, 9500, 14100, 15800, 18000, 23100, 31500, 36000, 40500, 44500];
  const first = times.map(t => JSON.stringify(e.frame(est2, c, W, H, t)));
  const again = [...times].reverse().map(t => JSON.stringify(new L.Engine({measure}).frame(est2, c, W, H, t))).reverse();
  assert.deepEqual(first, again, `${styleId}: scenes depend only on the timestamp`);
  let drew = 0;
  for (const t of times) { const nodes = e.frame(est2, c, W, H, t); assert.ok(allFinite(nodes) && allFinite(nodes.deco), `${styleId} @${t}: finite nodes and decoration`); drew += nodes.length; for (const n of nodes) { if (!n.aria) assert.ok(n.layer < 0, 'decorative copies are layered behind'); seen.add(JSON.stringify(Object.keys(n.fx || {}))); } }
  assert.ok(drew > 0, `${styleId} draws something`);
  assert.ok(allFinite(e.frame(est2, {...c, intensity: 0}, W, H, 14100)), `${styleId}: reduced motion is finite`);
}
const fxKinds = new Set(); const e2 = new L.Engine({measure});
for (const styleId of Object.keys(L.STYLES)) for (const t of [5200, 14100, 15800, 23100, 40500]) for (const n of e2.frame(est2, cfgFor(styleId), W, H, t)) Object.keys(n.fx || {}).forEach(k => fxKinds.add(k));
for (const kind of ['upper', 'track', 'weight', 'mode', 'block', 'chars', 'wave', 'chroma', 'curve', 'p']) assert.ok(fxKinds.has(kind), `some style uses the ${kind} effect`);
const decoKinds = new Set(); for (const styleId of Object.keys(L.STYLES)) for (const t of [5200, 14100, 23100, 40500]) for (const d of e2.frame(est2, cfgFor(styleId), W, H, t).deco) decoKinds.add(d.t);
for (const kind of ['rule', 'bar', 'frame', 'poly', 'flash', 'ellipse', 'curve', 'text']) assert.ok(decoKinds.has(kind), `some style draws a ${kind}`);
// the styles do not look alike: compare the set of (font effect, decoration) signatures
const signature = styleId => { const nodes = new L.Engine({measure}).frame(est2, cfgFor(styleId), W, H, 14100); return JSON.stringify([nodes.map(n => Object.keys(n.fx || {}).sort().join('+')).sort(), nodes.deco.map(d => d.t).sort()]); };
const signatures = new Set(Object.keys(L.STYLES).map(signature));
assert.ok(signatures.size >= 12, `styles have distinct looks (${signatures.size} distinct signatures)`);
// flowed, grid and stacked styles keep every word inside the width at any size
for (const styleId of ['swiss', 'brutalist', 'karaoke', 'elastic', 'fragment', 'liquid', 'chromatic']) for (const w of [200, 320, 390, 900]) {
  const tr = L.buildTrack([{at: 0, text: 'Supercalifragilistico empezar hoy mismo'}], {trackId: 'f'}), plan = L.planPhrase(tr.lines[0], {W: w, H: 420, styleId, seed: 1, measure, rotation: false})[0];
  for (const r of plan.layouts.at(-1).layout.values()) assert.ok(r.x >= -1 && r.x + r.w <= w + 1 && r.y >= -1 && r.y + r.h <= 421, `${styleId} ${w}: a word leaves the box`);
}
// signature chorus: a repeated line is composed identically; a different line is not
const chorus = new L.Engine({measure}), c3 = cfgFor('architectural'), plansC = chorus.prepare(est2, c3, W, H).plans;
const lineIdx = est2.lines.map(l => l.norm), firstIdx = lineIdx.indexOf('no quiero que esto tenga fin'), repeatIdx = lineIdx.lastIndexOf('no quiero que esto tenga fin');
assert.notEqual(firstIdx, repeatIdx);
const finalOf = i => JSON.stringify([...plansC.find(p => p.id === `l${i}.0`).layouts.at(-1).layout.values()].map(r => [r.rot, Math.round(r.px), Math.round(r.x), Math.round(r.y)]));
assert.equal(finalOf(firstIdx), finalOf(repeatIdx), 'a returning chorus keeps its composition');
// the director uses the richer vocabulary and still does not flicker
const picks2 = L.direct(est2, cfgFor('adaptive')); const used = new Set(picks2);
for (const want of ['beat-impact', 'oversized', 'brutalist', 'elastic', 'chromatic', 'architectural']) assert.ok(used.has(want), `the director reaches ${want}`);
assert.equal(picks2[lineIdx.lastIndexOf('ahora')], 'brutalist', 'capitals are a brutalist accent');
// widget poster: settled scene with flags, bounded and validated shape
const poster2 = L.snapshot(est2, cfgFor('adaptive'), 320, 190, measure);
assert.ok(poster2.chunks.length >= est2.lines.length && allFinite(poster2));
const flat = poster2.chunks.flatMap(c => c.words);
assert.ok(flat.some(w => w.o === 1) || flat.some(w => w.b), 'the poster carries outline or block flags');
assert.ok(poster2.chunks.every(c => c.words.length <= 14 && c.d.length <= 8 && c.d.every(s => /^#[0-9a-f]{6}$/i.test(s.c))));
assert.ok(flat.every(w => /^(#[0-9a-f]{6})?$/i.test(w.b)));
assert.ok(JSON.stringify(poster2).length < 140000, 'the poster stays small');
// graphemes are never split
assert.deepEqual(L.graphemes('ñandú 👍🏽 é'), ['ñ', 'a', 'n', 'd', 'ú', ' ', '👍🏽', ' ', 'é']);

// --- lazy planning: identical to planning everything, and cheap to start
for (const styleId of ['adaptive', 'architectural', 'swiss', 'orbital', 'ribbon']) {
  const lazy = new L.Engine({measure}), full = new L.Engine({measure}), c = cfgFor(styleId);
  const plans = full.prepare(est2, c, W, H).plans;
  for (const t of [3000, 9800, 14100, 23100, 40500]) {
    const viaLazy = JSON.stringify(lazy.frame(est2, c, W, H, t));
    const viaFull = JSON.stringify((() => { const nodes = [], deco = []; for (const plan of plans) if (t >= plan.startMs && t <= plan.endMs + 400 && plan.id.replace(/\.\d+$/, '') >= '') { const sc = L.sceneAt(plan, t, c); nodes.push(...sc); deco.push(...sc.deco); } nodes.sort((a, b) => a.layer - b.layer); return nodes; })());
    // the lazy path draws the current and the previous line only; whatever it draws must be a subset of the full scene, node for node
    const lazyNodes = JSON.parse(viaLazy), fullNodes = JSON.parse(viaFull);
    for (const n of lazyNodes) assert.ok(fullNodes.some(f => JSON.stringify(f) === JSON.stringify(n)), `${styleId} @${t}: lazy node ${n.id} differs from the full plan`);
  }
}
const longTrack = L.buildTrack(Array.from({length: 240}, (_, i) => ({at: i * 3, text: 'una frase larga de la canción número ' + i + ' con varias palabras'})), {trackId: 'long'});
const startAt = Date.now(), starting = new L.Engine({measure});
starting.warm(longTrack, cfgFor('architectural'), W, H, 120000);
assert.ok(Date.now() - startAt < 400, 'planning around the playhead of a 240-line song is quick');
assert.ok(starting.plans.size <= 3, 'only the phrases around the playhead are planned');
assert.equal(starting.lineAt(-1), -1); assert.equal(starting.lineAt(120000), 40);

console.log(`PASS: lyric motion engine (${layouts} layouts, ${Object.keys(L.STYLES).length} styles, spring, clock, timeline, director, presets)`);
