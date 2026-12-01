/* Lyric Motion Engine (LME) v2 — kinetic typography for the synchronized lyric.
 * Pure, deterministic and evaluable at any timestamp: sceneAt(plan, t) never depends on earlier frames, so a seek rebuilds the scene
 * at once. Layout is procedural (rectangle packing with real text measurement), motion is a damped spring (m·x″ + c·x′ + k(x − xt) = 0,
 * closed form). Every style is a program of its own: a layout strategy, an entry choreography, per-word typography (case, tracking, weight,
 * outline, wipe, knocked-out blocks, per-character motion, waves, chromatic split, curved paths) and structural decoration (rules, bars,
 * frames, ghost numerals). No network, no audio analysis. Works in node (tests) and in the phone app (Canvas 2D stage + Motion Studio). */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api; else root.AxxLyricMotion = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const finite = v => typeof v === 'number' && Number.isFinite(v);
  const lerp = (a, b, p) => a + (b - a) * p;
  const pad2 = n => String(n).padStart(2, '0');

  // ---------- determinism ----------
  const hash = text => { let h = 2166136261 >>> 0; for (const ch of String(text)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619) >>> 0; } return h; };
  const prng = seed => { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; };
  const unit = (seed, i) => prng(seed ^ Math.imul(i + 1, 2654435761))();   // one stable random number per (seed, index)

  // ---------- motion physics ----------
  /** Progress (0 → 1) of a mass on a damped spring released at rest, after t seconds. Under-, critically and over-damped, closed form. */
  function spring(t, {k = 180, c = 14, m = 1} = {}) {
    if (!(t > 0)) return 0;
    const w0 = Math.sqrt(k / m), z = c / (2 * Math.sqrt(k * m));
    if (z < 1) { const wd = w0 * Math.sqrt(1 - z * z); return 1 - Math.exp(-z * w0 * t) * (Math.cos(wd * t) + z * w0 / wd * Math.sin(wd * t)); }
    if (Math.abs(z - 1) < 1e-9) return 1 - Math.exp(-w0 * t) * (1 + w0 * t);
    const s = Math.sqrt(z * z - 1), r1 = -w0 * (z - s), r2 = -w0 * (z + s);
    return 1 - (r2 * Math.exp(r1 * t) - r1 * Math.exp(r2 * t)) / (r2 - r1);
  }
  const overshootPercent = ({k = 180, c = 14, m = 1} = {}) => { const z = c / (2 * Math.sqrt(k * m)); return z >= 1 ? 0 : 100 * Math.exp(-Math.PI * z / Math.sqrt(1 - z * z)); };
  const easeOut = p => 1 - Math.pow(1 - clamp(p, 0, 1), 3);

  // ---------- playback clock ----------
  /** position = anchor + (now − anchorAt) × rate while playing; frozen while paused. A small drift is absorbed gradually, a seek snaps. */
  class PlaybackClock {
    constructor({snapMs = 600, blendMs = 400} = {}) { this.snapMs = snapMs; this.blendMs = blendMs; this.anchor = 0; this.at = 0; this.rate = 1; this.playing = false; this.error = 0; this.errorAt = 0; }
    raw(now) { return this.anchor + (this.playing ? (now - this.at) * this.rate : 0); }
    set({positionMs, rate = 1, playing}, now) {
      if (!finite(positionMs) || positionMs < 0) return;
      const predicted = this.position(now), diff = positionMs - predicted;
      if (!this.at || Math.abs(diff) > this.snapMs || playing !== this.playing) this.error = 0;
      else { this.error = -diff; this.errorAt = now; }
      this.anchor = positionMs; this.at = now; this.rate = finite(rate) && rate > 0 && rate <= 8 ? rate : 1; this.playing = !!playing;
    }
    position(now) {
      const fade = this.error ? clamp(1 - (now - this.errorAt) / this.blendMs, 0, 1) : 0;
      return Math.max(0, this.raw(now) + this.error * fade);
    }
  }

  // ---------- lyric model ----------
  const VOWELS = /[aeiouyáéíóúüàèìòùâêîôûäëïöå]+/gi, VOWEL = /[aeiouyáéíóúüàèìòùâêîôûäëïöå]/i;
  const syllables = word => Math.max(1, (word.match(VOWELS) || []).length);
  const STOP = new Set('a al ante con de del e el en la las lo los o u un una unos unas y que se su sus por para sin no ni mi tu me te es ya the of to and in on at an or is it i you'.split(' '));
  const splitWords = text => String(text).split(/\s+/).filter(Boolean);
  const importance = (w, i, n) => { const bare = w.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase(); return STOP.has(bare) ? 0 : Math.min(1, 0.35 + bare.length / 10) + (i === n - 1 ? 0.15 : 0); };
  const normal = text => String(text).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  /** Graphemes, so accents, emoji and combined marks are never split. */
  const graphemes = text => typeof Intl !== 'undefined' && Intl.Segmenter ? Array.from(new Intl.Segmenter(undefined, {granularity: 'grapheme'}).segment(text), s => s.segment) : Array.from(text);

  /** Lines `[{at:seconds,text}]` → a typed track. Line-synchronized sources are LINE_EXACT; inner word times are estimated and say so (or all words share the line start). */
  function buildTrack(lines, {trackId = 'track', durationMs = 0, estimate = true} = {}) {
    const clean = [];
    for (const row of Array.isArray(lines) ? lines : []) {
      if (!row || typeof row.text !== 'string' || !finite(row.at) || row.at < 0 || row.at > 36000) continue;
      const startMs = Math.round(row.at * 1000);
      if (clean.length && startMs < clean[clean.length - 1].startMs) continue;
      clean.push({text: row.text.trim().slice(0, 240), startMs});
    }
    const out = [];
    clean.forEach((row, i) => {
      const next = clean[i + 1], endMs = next ? Math.max(row.startMs + 400, next.startMs) : Math.max(row.startMs + 4000, durationMs || 0);
      const words = splitWords(row.text);
      if (!words.length) return;
      const weights = words.map(w => syllables(w) + (/[,;:.!?…]$/.test(w) ? 0.6 : 0)), total = weights.reduce((a, b) => a + b, 0), span = (endMs - row.startMs) * 0.9;
      let acc = 0;
      const tokens = words.map((text, k) => {
        const startMs = estimate ? Math.round(row.startMs + span * acc / total) : row.startMs;
        acc += weights[k];
        return {id: `l${i}w${k}`, text, startMs, endMs: estimate ? Math.round(row.startMs + span * acc / total) : endMs, timingOrigin: estimate ? 'ESTIMATED' : 'LINE', confidence: estimate ? 0.5 : 1, emphasis: importance(text, k, words.length)};
      });
      out.push({id: `l${i}`, text: row.text, norm: normal(row.text), startMs: row.startMs, endMs, tokens});
    });
    return {trackId, durationMs: durationMs || (out.length ? out[out.length - 1].endMs : 0), timingQuality: estimate ? 'WORD_ESTIMATED' : 'LINE_EXACT', source: 'line-synchronized', lines: out};
  }

  // ---------- rectangle packer (max-rects, best short side fit) ----------
  function packer(W, H) {
    let free = [{x: 0, y: 0, w: W, h: H}];
    const contains = (a, b) => b.x >= a.x - 1e-6 && b.y >= a.y - 1e-6 && b.x + b.w <= a.x + a.w + 1e-6 && b.y + b.h <= a.y + a.h + 1e-6;
    return {
      free: () => free,
      place(w, h, prev) {
        let best = null;
        for (const f of free) {
          if (w > f.w + 1e-6 || h > f.h + 1e-6) continue;
          const short = Math.min(f.w - w, f.h - h), reading = prev ? Math.abs(f.y - prev.y) * 1.2 + Math.abs(f.x - (prev.x + prev.w)) * 0.6 : f.y + f.x * 0.3;
          const score = short + reading * 0.35;
          if (!best || score < best.score) best = {score, x: f.x, y: f.y};
        }
        if (!best) return null;
        const placed = {x: best.x, y: best.y, w, h}, next = [];
        for (const f of free) {
          if (placed.x >= f.x + f.w || placed.x + w <= f.x || placed.y >= f.y + f.h || placed.y + h <= f.y) { next.push(f); continue; }
          if (placed.x > f.x) next.push({x: f.x, y: f.y, w: placed.x - f.x, h: f.h});
          if (placed.x + w < f.x + f.w) next.push({x: placed.x + w, y: f.y, w: f.x + f.w - placed.x - w, h: f.h});
          if (placed.y > f.y) next.push({x: f.x, y: f.y, w: f.w, h: placed.y - f.y});
          if (placed.y + h < f.y + f.h) next.push({x: f.x, y: placed.y + h, w: f.w, h: f.y + f.h - placed.y - h});
        }
        free = next.filter((a, i) => a.w > 2 && a.h > 2 && !next.some((b, j) => i !== j && contains(b, a) && (b.w * b.h > a.w * a.h || j < i)));
        return placed;
      }
    };
  }

  // ---------- style registry ----------
  // kind: how the words are laid out (pack | flow | cascade | grid | stack); scene: a custom scene function; preshow: the whole phrase is on screen from its start.
  const STYLES = {
    architectural: {metrics: 1.1, label: 'Architectural', kind: 'pack', maxWords: 12, tiers: [1, 0.58, 0.36], rotate: true, candidates: 24, enter: [180, 480], reflow: [180, 480], visible: [4, 12], blurb: 'Bloques editoriales que se encajan, giran y se alinean'},
    'typo-stack': {metrics: 1.12, label: 'Typo Stack', kind: 'pack', maxWords: 8, tiers: [1, 0.78, 0.62], rotate: true, candidates: 10, enter: [220, 480], reflow: [180, 350], visible: [3, 8], blurb: 'Palabras que entran de pie, giran y se apilan'},
    cascade: {label: 'Word Cascade', kind: 'cascade', maxWords: 10, tiers: [1, 0.7, 0.5], enter: [180, 350], reflow: [180, 350], visible: [4, 10], blurb: 'Escalera diagonal; lo cantado queda en contorno'},
    'beat-impact': {metrics: 1.1, label: 'Beat Impact', kind: 'flow', maxWords: 4, tiers: [1, 0.4], enter: [100, 240], reflow: [100, 240], visible: [1, 4], blurb: 'Golpe de palabra a pantalla completa'},
    echo: {label: 'Typographic Echo', kind: 'flow', maxWords: 6, tiers: [1, 0.8], enter: [150, 450], reflow: [150, 300], visible: [2, 6], blurb: 'Ondas de contorno que se expanden'},
    minimal: {label: 'Minimal Cinematic', kind: 'flow', maxWords: 8, tiers: [1, 0.9], enter: [500, 900], reflow: [400, 700], visible: [1, 8], blurb: 'Letterbox, trazo fino y mucho aire'},
    swiss: {label: 'Swiss Grid', kind: 'grid', maxWords: 10, tiers: [1, 0.62, 0.42], enter: [220, 420], reflow: [200, 380], visible: [4, 10], blurb: 'Rejilla suiza: bandera a la izquierda, filetes y numeral'},
    brutalist: {metrics: 1.1, label: 'Brutalist Blocks', kind: 'stack', maxWords: 6, tiers: [1], enter: [60, 140], reflow: [60, 140], visible: [2, 6], blurb: 'Bloques justificados a ancho completo, corte seco'},
    karaoke: {label: 'Karaoke Fill', kind: 'flow', maxWords: 10, tiers: [1, 0.9], enter: [200, 300], reflow: [200, 300], visible: [4, 10], preshow: true, blurb: 'Frase en contorno que se rellena palabra a palabra'},
    elastic: {label: 'Elastic', kind: 'flow', maxWords: 5, tiers: [1, 0.8], enter: [200, 600], reflow: [200, 400], visible: [1, 5], blurb: 'Cada letra se estira y rebota como un resorte'},
    fragment: {label: 'Fragment & Assemble', kind: 'flow', maxWords: 4, tiers: [1, 0.8], enter: [150, 500], reflow: [150, 400], visible: [1, 4], blurb: 'Las letras se ensamblan y se dispersan'},
    orbital: {label: 'Orbital Flow', kind: 'flow', maxWords: 8, tiers: [1, 0.7], enter: [350, 900], reflow: [350, 900], visible: [3, 8], blurb: 'Las palabras orbitan alrededor de la activa'},
    ribbon: {label: 'Ribbon Flow', kind: 'flow', maxWords: 8, tiers: [1, 0.85], enter: [300, 700], reflow: [300, 700], visible: [3, 8], blurb: 'Texto sobre una cinta curva que avanza'},
    liquid: {label: 'Liquid Lyrics', kind: 'flow', maxWords: 4, tiers: [1, 0.9], enter: [250, 800], reflow: [250, 600], visible: [1, 4], blurb: 'Ondulaciones líquidas que se calman'},
    chromatic: {label: 'Chromatic Split', kind: 'flow', maxWords: 4, tiers: [1, 0.85], enter: [120, 380], reflow: [120, 300], visible: [1, 4], blurb: 'Separación cromática RGB que se asienta'},
    oversized: {metrics: 1.1, label: 'Oversized', kind: 'flow', maxWords: 3, tiers: [1], enter: [300, 700], reflow: [300, 700], visible: [1, 3], blurb: 'Palabras más grandes que la pantalla y cámara que las recorre'}
  };
  const FONTS = {system: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', serif: 'Georgia, "Times New Roman", serif', mono: 'ui-monospace, "Cascadia Mono", Consolas, monospace'};
  const turned = (w, h, rot) => rot === 0 ? [w, h] : [h, w];

  // ---------- layouts ----------
  function sizeCandidates(words, style, rng, active, count) {
    const out = [];
    for (let c = 0; c < count; c++) out.push(words.map((w, i) => {
      const tier = style.tiers[Math.min(style.tiers.length - 1, w.emphasis >= 0.75 ? 0 : w.emphasis >= 0.45 ? 1 : 2)];
      return clamp(tier * (i === active ? 1.12 : 1) * (c === 0 ? 1 : 0.88 + rng() * 0.24), 0.2, 1.3);
    }));
    return out;
  }
  function scoreLayout(placed, region, prev, words) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, area = 0, cx = 0, cy = 0, tot = 0;
    for (const r of placed.values()) { x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); area += r.w * r.h; cx += (r.x + r.w / 2) * r.w * r.h; cy += (r.y + r.h / 2) * r.w * r.h; tot += r.w * r.h; }
    const box = (x1 - x0) * (y1 - y0) || 1, coverage = area / box, spread = Math.min(1, box / (region.w * region.h)), balance = 1 - Math.hypot(cx / tot - (x0 + x1) / 2, cy / tot - (y0 + y1) / 2) / Math.hypot(x1 - x0, y1 - y0 || 1);
    const sizes = [...placed.values()].map(r => r.px), hierarchy = (Math.max(...sizes) - Math.min(...sizes)) / Math.max(...sizes);
    let order = 0, n = 0;
    const list = words.map(w => placed.get(w.id)).filter(Boolean);
    for (let i = 1; i < list.length; i++) { n++; if (list[i].y + list[i].h / 2 >= list[i - 1].y + list[i - 1].h / 2 - 1 || list[i].x >= list[i - 1].x) order++; }
    let move = 0;
    if (prev) { let m = 0, c = 0; for (const [id, r] of placed) { const p = prev.get(id); if (p) { m += Math.hypot(r.x - p.x, r.y - p.y) / Math.hypot(region.w, region.h) + (r.rot !== p.rot ? 0.15 : 0); c++; } } move = c ? m / c : 0; }
    return coverage * 1.4 + spread * 0.9 + balance * 0.6 + hierarchy * 0.5 + (n ? order / n : 1) * 0.8 - move * 1.1;
  }
  /** Rectangle-packed layout of the first `count` words (rotations, size tiers, continuity). Returns Map id → {x,y,w,h,rot,px}. */
  function layoutWords(words, count, {W, H, styleId, seed, prev, measure, rotation = true, density = 'balanced'}) {
    const style = STYLES[styleId] || STYLES.architectural, active = count - 1, subset = words.slice(0, count);
    const margin = Math.min(W, H) * 0.05, region = {w: W - 2 * margin, h: H - 2 * margin};
    const rng = prng(seed ^ hash(styleId) ^ (count * 2654435761)), gap = Math.min(W, H) * (density === 'compact' ? 0.012 : density === 'loose' ? 0.045 : 0.025);
    const longest = Math.max(...subset.map(w => w.text.length), 1), base = clamp(Math.min(region.h * 0.34, region.w / Math.max(3, longest * 0.62)), 14, 0.5 * Math.min(W, H) * 1.6);
    let best = null;
    for (const sizes of sizeCandidates(subset, style, rng, active, style.candidates)) {
      let shrink = 1;
      for (let attempt = 0; attempt < 10; attempt++, shrink *= 0.9) {
        const placed = new Map(), pk = packer(region.w, region.h);
        let last = null, ok = true;
        const roll = subset.map(() => rng());
        for (let i = 0; i < subset.length && ok; i++) {
          const px = base * sizes[i] * shrink, w0 = measure(subset[i].text, px) + gap, h0 = px * 0.9 + gap;
          let rot = 0;
          if (style.rotate && rotation && subset[i].text.length >= 3 && roll[i] < (styleId === 'architectural' ? 0.42 : 0.3)) rot = roll[i] < 0.21 ? 90 : -90;
          const orders = rot ? [rot, 0] : [0, ...(style.rotate && rotation && w0 > region.w * 0.6 ? [90] : [])];
          let slot = null, used = null;
          for (const r of orders) { const [bw, bh] = turned(w0, h0, r); slot = pk.place(bw, bh, last); if (slot) { used = r; break; } }
          if (!slot) { ok = false; break; }
          const [bw, bh] = turned(w0 - gap, h0 - gap, used);
          placed.set(subset[i].id, {x: slot.x + gap / 2, y: slot.y + gap / 2, w: bw, h: bh, rot: used, px});
          last = slot;
        }
        if (!ok) continue;
        const score = scoreLayout(placed, region, prev, subset);
        if (!best || score > best.score) best = {score, placed};
        break;
      }
    }
    if (!best) {
      const placed = new Map(), px = Math.max(10, base * 0.3);
      subset.forEach((w, i) => placed.set(w.id, {x: region.w / 2 - measure(w.text, px) / 2, y: i * px, w: measure(w.text, px), h: px * 0.9, rot: 0, px}));
      best = {placed};
    }
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const r of best.placed.values()) { x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); }
    const dx = margin + (region.w - (x1 - x0)) / 2 - x0, dy = margin + (region.h - (y1 - y0)) / 2 - y0, out = new Map();
    for (const [id, r] of best.placed) out.set(id, {...r, x: r.x + dx, y: r.y + dy});
    return out;
  }

  /** Cascade (staggered diagonal) and the centred, flowed layouts shared by most styles. */
  function flowLayout(words, count, {W, H, styleId, measure}) {
    const subset = words.slice(0, count), out = new Map(), margin = Math.min(W, H) * 0.06;
    if (styleId === 'cascade') {
      const px = clamp(Math.min(H / (count + 1.5), W / 7), 14, 120);
      subset.forEach((w, i) => {
        let size = px * (w.emphasis >= 0.7 ? 1 : w.emphasis >= 0.4 ? 0.78 : 0.58), width = measure(w.text, size);
        if (width > W - 2 * margin) { size *= (W - 2 * margin) / width; width = W - 2 * margin; }
        const x = clamp(margin + (i % 2 ? W - 2 * margin - width : 0) * 0.9 + (i % 3) * size * 0.4, margin, Math.max(margin, W - margin - width));
        out.set(w.id, {x, y: margin + i * (H - 2 * margin - size) / Math.max(1, count - 1 || 1), w: width, h: size * 0.9, rot: 0, px: size});
      });
      return out;
    }
    const lead = styleId === 'beat-impact' ? 1.25 : 1, base = clamp(Math.min(H * 0.34, W / Math.max(3, Math.max(...subset.map(w => w.text.length)) * 0.62)) * lead, 14, 200);
    const baseSized = subset.map((w, i) => ({w, px: base * (styleId === 'beat-impact' ? (i === count - 1 ? 1 : 0.4) : styleId === 'echo' || styleId === 'karaoke' ? 1 : (i === count - 1 ? 1 : 0.8))}));
    let scale = 1, rows = [], heights = [], total = 0;
    for (let attempt = 0; attempt < 12; attempt++) {                       // shrink everything until the wrapped phrase fits both the width and the height
      const sized = baseSized.map(s => ({w: s.w, px: s.px * scale, width: measure(s.w.text, s.px * scale)}));
      const widest = Math.max(...sized.map(s => s.width));
      if (widest > W - 2 * margin) { scale *= (W - 2 * margin) / widest * 0.995; continue; }
      rows = []; let row = [], rowW = 0;
      for (const s of sized) { if (row.length && rowW + s.width + s.px * 0.3 > W - 2 * margin) { rows.push(row); row = []; rowW = 0; } row.push(s); rowW += s.width + s.px * 0.3; }
      if (row.length) rows.push(row);
      heights = rows.map(r => Math.max(...r.map(s => s.px)) * 0.95); total = heights.reduce((a, b) => a + b, 0);
      if (total <= H - 2 * margin) break;
      scale *= (H - 2 * margin) / total * 0.97;
    }
    let y = (H - total) / 2;
    rows.forEach((r, ri) => {
      const width = r.reduce((a, s) => a + s.width, 0) + (r.length - 1) * r[0].px * 0.3; let x = (W - width) / 2;
      for (const s of r) { out.set(s.w.id, {x, y: y + (heights[ri] - s.px * 0.9) / 2, w: s.width, h: s.px * 0.9, rot: 0, px: s.px}); x += s.width + s.px * 0.3; }
      y += heights[ri];
    });
    return out;
  }

  /** Swiss grid: a narrow left column for the numeral, then flush-left ragged-right setting in the main column, hierarchy by size tier. */
  function gridLayout(words, count, {W, H, measure}) {
    const subset = words.slice(0, count), out = new Map(), margin = Math.min(W, H) * 0.06, colX = margin + (W - 2 * margin) * (W > H ? 0.14 : 0.1), colW = W - colX - margin;
    const longest = Math.max(...subset.map(w => w.text.length), 1), base = clamp(Math.min(H * 0.26, colW / Math.max(2.4, longest * 0.62)), 14, 150);
    const sized = subset.map(w => { const tier = w.emphasis >= 0.75 ? 1 : w.emphasis >= 0.45 ? 0.62 : 0.42; let px = base * tier, width = measure(w.text, px); if (width > colW) { px *= colW / width; width = colW; } return {w, px, width}; });
    const rows = []; let row = [], rowW = 0;
    for (const s of sized) { if (row.length && rowW + s.width + s.px * 0.28 > colW) { rows.push(row); row = []; rowW = 0; } row.push(s); rowW += s.width + s.px * 0.28; }
    if (row.length) rows.push(row);
    const heights = rows.map(r => Math.max(...r.map(s => s.px)) * 0.98), total = heights.reduce((a, b) => a + b, 0), scale = total > H - 2 * margin ? (H - 2 * margin) / total : 1;
    let y = (H - total * scale) / 2;
    rows.forEach((r, ri) => { let x = colX; const rh = heights[ri] * scale; for (const s of r) { const px = s.px * scale, w = s.width * scale; out.set(s.w.id, {x, y: y + (rh - px * 0.9) / 2, w, h: px * 0.9, rot: 0, px}); x += w + px * 0.28; } y += rh; });
    return out;
  }

  /** Brutalist stack: every word becomes a full-width row (justified by scaling its size), rows are packed tight and centred. */
  function stackLayout(words, count, {W, H, measure}) {
    const subset = words.slice(0, count), out = new Map(), margin = Math.min(W, H) * 0.05, usable = W - 2 * margin;
    let rows = subset.map(w => { const probe = 100, px = probe * usable / Math.max(1, measure(w.text, probe)); return {w, px}; });
    const cap = (H - 2 * margin) / (rows.length * 0.98);
    rows = rows.map(r => ({...r, px: Math.min(r.px, cap * 1.15)}));
    const heights = rows.map(r => r.px * 0.98), total = heights.reduce((a, b) => a + b, 0), scale = total > H - 2 * margin ? (H - 2 * margin) / total : 1;
    let y = (H - total * scale) / 2;
    rows.forEach((r, i) => { const px = r.px * scale, w = Math.min(usable, measure(r.w.text, px)), h = heights[i] * scale; out.set(r.w.id, {x: (W - w) / 2, y: y + (h - px * 0.9) / 2, w, h: px * 0.9, rot: 0, px}); y += h; });
    return out;
  }

  // ---------- phrase plans ----------
  function planPhrase(line, {W, H, styleId, seed, measure: rawMeasure, rotation, density, maxVisible}) {
    const style = STYLES[styleId] || STYLES.architectural;
    // heavy, upper-cased styles are measured with those metrics, so a box is never narrower than its glyphs (no overlaps)
    const measure = style.metrics ? (text, px) => rawMeasure(text.toUpperCase(), px) * style.metrics : rawMeasure;
    const chunks = [];
    for (let i = 0; i < line.tokens.length; i += style.maxWords) chunks.push(line.tokens.slice(i, i + style.maxWords));
    return chunks.map((tokens, ci) => {
      const words = tokens.map(t => ({id: t.id, text: t.text, emphasis: t.emphasis, enterMs: t.startMs, endMs: t.endMs, origin: t.timingOrigin}));
      const opts = {W, H, styleId, seed: seed ^ hash(':' + ci), measure, rotation, density};
      const lay = view => style.kind === 'pack' ? layoutWords(view, view.length, {...opts, prev}) : style.kind === 'grid' ? gridLayout(view, view.length, opts) : style.kind === 'stack' ? stackLayout(view, view.length, opts) : flowLayout(view, view.length, opts);
      const layouts = []; let prev = null;
      if (style.preshow) {                                                      // the whole phrase is visible from its start: one composition
        const full = lay(words); for (let j = 0; j < words.length; j++) layouts.push({layout: full, from: 0});
      } else {
        for (let j = 0; j < words.length; j++) {
          const from = Math.max(0, j + 1 - Math.min(maxVisible || style.visible[1], style.visible[1])), layout = lay(words.slice(from, j + 1));
          layouts.push({layout, from}); prev = layout;
        }
      }
      const startMs = words[0].enterMs, endMs = ci === chunks.length - 1 ? line.endMs : tokens[tokens.length - 1].endMs;
      return {id: `${line.id}.${ci}`, phrase: Number(String(line.id).replace(/\D/g, '')) + 1, styleId, words, layouts, startMs, endMs, W, H, seed: seed ^ hash(':' + ci)};
    });
  }

  // ---------- scene evaluation ----------
  const node = (w, target, over) => ({id: w.id, text: w.text, x: target.x, y: target.y, w: target.w, h: target.h, rot: target.rot, scale: 1, alpha: 1, px: target.px, active: false, layer: 0, aria: true, fx: {}, ...over});
  const bounds = nodes => { let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity; for (const n of nodes) { if (n.layer < 0) continue; x0 = Math.min(x0, n.x); y0 = Math.min(y0, n.y); x1 = Math.max(x1, n.x + n.w); y1 = Math.max(y1, n.y + n.h); } return Number.isFinite(x0) ? {x0, y0, x1, y1} : null; };
  const wordOf = (plan, i) => plan.words[i];

  /** Index of the word being sung at t (the last whose start has passed). */
  const activeIndex = (plan, t) => { let j = -1; for (let i = 0; i < plan.words.length; i++) if (plan.words[i].enterMs <= t) j = i; else break; return j; };

  /** The generic scene: reflow by spring between consecutive layouts, an entry choreography for the newest word, then style typography and decoration. */
  function genericScene(plan, t, cfg, ctx) {
    const {k, j, exit, style, W, H} = ctx, nodes = [], speed = cfg.speed || 1;
    const reflowMs = lerp(style.reflow[1], style.reflow[0], k) / speed, enterMs = lerp(style.enter[1], style.enter[0], k) / speed;
    const cur = plan.layouts[j], before = j > 0 ? plan.layouts[j - 1] : null, sinceEnter = t - plan.words[j].enterMs;
    const reflow = k === 0 || style.preshow ? 1 : spring(sinceEnter / reflowMs * 0.9, {k: 180, c: 24, m: 1});
    let maxPx = 0; for (const r of cur.layout.values()) maxPx = Math.max(maxPx, r.px);
    for (let i = cur.from; i <= j; i++) {
      const w = plan.words[i], target = cur.layout.get(w.id); if (!target) continue;
      const origin = before && before.layout.get(w.id), isNew = i === j, rank = j - i;
      let x = target.x, y = target.y, rot = target.rot, scale = 1, alpha = 1;
      if (origin && !isNew) { x = lerp(origin.x, target.x, reflow); y = lerp(origin.y, target.y, reflow); rot = lerp(origin.rot, target.rot, easeOut(reflow)); }
      let p = 1;
      if (isNew && !style.preshow) {
        const mass = clamp(target.px / 60, 0.7, 2.2);
        p = k === 0 ? 1 : spring(sinceEnter / enterMs * 0.8, {k: 180, c: 14 * Math.sqrt(mass), m: mass});
        alpha = k === 0 ? clamp(sinceEnter / 300, 0, 1) : clamp(sinceEnter / Math.max(60, enterMs * 0.5), 0, 1);
        if (k > 0) {
          const id = plan.styleId;
          if (id === 'typo-stack' || id === 'architectural') { rot = target.rot + (1 - p) * 90 * (i % 2 ? -1 : 1) * k; y = target.y - (1 - p) * target.h * 1.3 * k; scale = lerp(0.75, 1, Math.min(1.12, p)); }
          else if (id === 'cascade') x = target.x + (i % 2 ? 1 : -1) * (1 - p) * target.w * 0.6 * k;
          else if (id === 'swiss') x = target.x - (1 - p) * target.px * 0.9 * k;
          else if (id === 'minimal') { y = target.y + (1 - p) * target.h * 0.25 * k; }
          else if (id === 'brutalist') { x = target.x + (sinceEnter < 110 ? (unit(plan.seed, i) - 0.5) * 22 * k : 0); }
          else y = target.y + (1 - p) * target.h * 0.6 * k;
        }
      }
      const n = node(w, target, {x, y, rot, scale, alpha: alpha * (1 - exit) * (isNew || style.preshow ? 1 : clamp(1 - rank * 0.12, 0.35, 1)), active: isNew, i, rank, p, tier: target.px / (maxPx || 1), sinceEnter, token: w});
      nodes.push(n);
    }
    return nodes;
  }

  // per-style typography, motion extras and decoration, applied on top of the generic scene
  const SCENES = {
    architectural(nodes, ctx) {
      for (const n of nodes) {
        n.fx = n.tier > 0.8 ? {upper: true, weight: 800, track: -0.02} : n.tier < 0.5 ? {weight: 400, track: 0.05} : {weight: 600};
        if (n.active && n.tier > 0.8) { n.fx.block = 'accent'; n.fx.upper = true; }
      }
      const bb = bounds(nodes), deco = [];
      if (bb) { const a = ctx.alpha; deco.push({t: 'rule', x1: bb.x0 - 6, y1: bb.y0 - 10, x2: bb.x1 + 6, y2: bb.y0 - 10, a: 0.55 * a}, {t: 'rule', x1: bb.x0 - 6, y1: bb.y1 + 10, x2: bb.x1 + 6, y2: bb.y1 + 10, a: 0.55 * a},
        {t: 'rule', x1: bb.x0 - 10, y1: bb.y0 - 10, x2: bb.x0 - 10, y2: bb.y0 + 18, a: 0.9 * a, w: 2}, {t: 'text', text: pad2(ctx.plan.phrase), x: bb.x0 - 6, y: bb.y0 - 24, px: 11, role: 'dim', a: a, align: 'left', fx: {track: 0.2}}); }
      return deco;
    },
    'typo-stack'(nodes, ctx) {
      for (const n of nodes) n.fx = {upper: true, weight: 900, track: -0.03};
      const bb = bounds(nodes);
      return bb ? [{t: 'bar', x: bb.x0 - 14, y: bb.y0, w: 5, h: (bb.y1 - bb.y0) * clamp(nodes.length / 6, 0.25, 1), role: 'accent', a: ctx.alpha}] : [];
    },
    cascade(nodes, ctx) {
      const deco = [], pts = [];
      for (const n of nodes) { if (!n.active) { n.fx = {mode: 'outline'}; n.alpha *= 0.85; } else n.fx = {weight: 800}; pts.push([n.x + n.w / 2, n.y + n.h / 2]); }
      if (pts.length > 1) deco.push({t: 'poly', pts, a: 0.28 * ctx.alpha});
      return deco;
    },
    'beat-impact'(nodes, ctx) {
      const deco = [];
      for (const n of nodes) {
        n.fx = {upper: true, weight: 900, track: -0.03};
        if (n.active && ctx.k > 0) {
          const p = n.p, slam = lerp(1.7, 1, clamp(p, 0, 1.2)), shake = Math.exp(-n.sinceEnter / 90) * Math.sin(n.sinceEnter / 11) * 5 * ctx.k;
          n.scale = slam; n.x += shake; n.y += shake * 0.6;
          deco.push({t: 'flash', a: 0.26 * Math.exp(-n.sinceEnter / 110) * ctx.alpha * ctx.k});
        } else if (!n.active) n.fx.mode = 'outline';
      }
      return deco;
    },
    echo(nodes, ctx) {
      const extra = [];
      for (const n of nodes) {
        n.fx = {weight: 800, track: -0.01};
        if (n.active && ctx.k > 0) for (let e = 1; e <= 4; e++) { const grow = clamp(n.sinceEnter / 520, 0, 1); extra.push({...n, id: n.id + '~' + e, scale: n.scale * (1 + e * 0.16 * grow), alpha: n.alpha * 0.34 / e * (1 - grow * 0.4), layer: -e, active: false, aria: false, fx: {mode: 'outline', weight: 800, role: 'echo'}}); }
        else if (!n.active) n.fx.mode = 'outline';
      }
      nodes.push(...extra);
      return [];
    },
    minimal(nodes, ctx) {
      for (const n of nodes) n.fx = {weight: 300, track: 0.28};
      const prog = clamp((ctx.t - ctx.plan.startMs) / Math.max(1, ctx.plan.endMs - ctx.plan.startMs), 0, 1), W = ctx.W, H = ctx.H, bar = H * 0.1;
      return [{t: 'bar', x: 0, y: 0, w: W, h: bar, role: 'ambient', a: 1}, {t: 'bar', x: 0, y: H - bar, w: W, h: bar, role: 'ambient', a: 1}, {t: 'rule', x1: W * 0.2, y1: H - bar * 0.5, x2: W * (0.2 + 0.6 * prog), y2: H - bar * 0.5, a: 0.7 * ctx.alpha}];
    },
    swiss(nodes, ctx) {
      for (const n of nodes) n.fx = {weight: 700, track: -0.025};
      const bb = bounds(nodes), W = ctx.W, H = ctx.H, margin = Math.min(W, H) * 0.06, deco = [];
      deco.push({t: 'text', text: pad2(ctx.plan.phrase), x: margin, y: margin * 0.9 + H * 0.12, px: H * 0.2, role: 'dim', a: 0.55 * ctx.alpha, align: 'left', fx: {weight: 800, track: -0.05}});
      if (bb) {
        deco.push({t: 'rule', x1: bb.x0, y1: bb.y0 - 12, x2: Math.min(W - margin, bb.x1 + 12), y2: bb.y0 - 12, a: 0.6 * ctx.alpha, w: 2}, {t: 'rule', x1: bb.x0, y1: bb.y1 + 12, x2: Math.min(W - margin, bb.x1 + 12), y2: bb.y1 + 12, a: 0.35 * ctx.alpha});
        const act = nodes.find(n => n.active); if (act) deco.push({t: 'bar', x: act.x - act.px * 0.34, y: act.y + act.h * 0.3, w: act.px * 0.18, h: act.px * 0.18, role: 'accent', a: ctx.alpha});
      }
      return deco;
    },
    brutalist(nodes, ctx) {
      const W = ctx.W, H = ctx.H, m = Math.min(W, H) * 0.02;
      nodes.forEach((n, idx) => { n.fx = {upper: true, weight: 900, track: -0.04, block: n.active ? 'accent' : idx % 2 ? 'text' : null}; });
      return [{t: 'frame', x: m, y: m, w: W - 2 * m, h: H - 2 * m, lw: Math.max(3, Math.min(W, H) * 0.012), role: 'text', a: 0.9 * ctx.alpha}];
    },
    karaoke(nodes, ctx) {
      const deco = [];
      for (const n of nodes) {
        const tok = n.token, dur = Math.max(1, tok.endMs - tok.enterMs), p = clamp((ctx.t - tok.enterMs) / dur, 0, 1);
        n.fx = {weight: 800, mode: 'wipe', p}; n.active = p > 0 && p < 1; n.alpha = 1 - ctx.exit; n.scale = 1;
      }
      const bb = bounds(nodes), prog = clamp((ctx.t - ctx.plan.startMs) / Math.max(1, ctx.plan.endMs - ctx.plan.startMs), 0, 1);
      if (bb) deco.push({t: 'rule', x1: bb.x0, y1: bb.y1 + 14, x2: lerp(bb.x0, bb.x1, prog), y2: bb.y1 + 14, a: 0.9 * ctx.alpha, w: 3, role: 'accent'}, {t: 'rule', x1: bb.x0, y1: bb.y1 + 14, x2: bb.x1, y2: bb.y1 + 14, a: 0.2 * ctx.alpha});
      return deco;
    },
    elastic(nodes, ctx) {
      for (const n of nodes) {
        n.fx = {weight: 800};
        if (ctx.k === 0) continue;
        const dur = Math.max(1, n.token.endMs - n.token.enterMs), sung = clamp((ctx.t - n.token.enterMs) / dur, 0, 1), long = clamp(dur / 700, 1, 2.2), chars = graphemes(n.text);
        n.fx.chars = chars.map((c, i) => {
          const since = (ctx.t - n.token.enterMs) / 1000 - i * 0.045, wob = since > 0 ? Math.exp(-since * 4.2) * Math.cos(since * 26) : 0, vowel = VOWEL.test(c) && sung > 0 && sung < 1 ? 1 + 0.35 * (long - 1) * Math.sin(Math.PI * sung) : 1;
          return {sx: (1 - 0.24 * wob) * vowel, sy: 1 + 0.4 * wob, dy: -wob * n.px * 0.1, a: since < 0 ? 0 : 1};
        });
      }
      return [];
    },
    fragment(nodes, ctx) {
      const out = ctx.exit, enterMs = ctx.enterMs;
      for (const n of nodes) {
        n.fx = {weight: 800};
        if (ctx.k === 0) continue;
        const chars = graphemes(n.text), seed = hash(ctx.plan.seed + ':' + n.i);
        const gather = n.active ? spring((ctx.t - n.token.enterMs) / enterMs * 0.9, {k: 150, c: 15, m: 1}) : 1, free = clamp(Math.max(1 - gather, out), 0, 1.2);
        n.fx.chars = chars.map((c, i) => ({dx: (unit(seed, i * 3) - 0.5) * n.px * 5 * free, dy: (unit(seed, i * 3 + 1) - 0.5) * n.px * 5 * free, r: (unit(seed, i * 3 + 2) - 0.5) * 360 * free, a: clamp(1 - free * 0.9, 0, 1), s: 1 - free * 0.35}));
        n.alpha = Math.max(n.alpha, 0) ; if (out > 0) n.alpha = 1;
      }
      return [];
    },
    liquid(nodes, ctx) {
      for (const n of nodes) {
        n.fx = {weight: 700};
        if (ctx.k === 0) continue;
        const calm = n.active ? Math.exp(-n.sinceEnter / 900) : 0.18;
        n.fx.wave = {amp: n.px * (0.035 + 0.11 * calm) * ctx.k, len: n.px * 1.5, phase: ctx.t / 170};
      }
      return [];
    },
    chromatic(nodes, ctx) {
      for (const n of nodes) {
        n.fx = {weight: 900, track: -0.03};
        const calm = n.active ? Math.exp(-n.sinceEnter / 320) : 0;
        n.fx.chroma = ctx.k === 0 ? 0 : n.px * (0.012 + 0.07 * calm) * ctx.k;
      }
      return [];
    }
  };

  /** Orbital: the active word sits at the centre, earlier words travel on ellipses whose speed falls with the radius. */
  function orbitalScene(plan, t, cfg, ctx) {
    const {j, k, W, H, exit} = ctx, cx = W / 2, cy = H / 2, cur = plan.layouts[j], nodes = [], deco = [], base = Math.min(W, H);
    const act = plan.words[j], tgt = cur.layout.get(act.id), sinceEnter = t - act.enterMs;
    const grow = k === 0 ? 1 : spring(sinceEnter / 600, {k: 140, c: 16, m: 1});
    for (let i = cur.from; i <= j; i++) {
      const w = plan.words[i], target = cur.layout.get(w.id); if (!target) continue;
      const rank = j - i, rec = clamp(rank / 6, 0, 1);
      if (rank === 0) { nodes.push(node(w, target, {x: cx - target.w / 2, y: cy - target.h / 2, scale: lerp(0.7, 1.12, grow), alpha: (1 - exit) * clamp(sinceEnter / 120, 0, 1), active: true, px: target.px, fx: {weight: 800}, i, rank, p: grow, sinceEnter, token: w})); continue; }
      const a = base * (0.2 + rank * 0.075) * (W > H ? 1.5 : 1), b = a * 0.58, om = (0.75 / (1 + rank * 0.55)) * (k === 0 ? 0 : 1), th = unit(plan.seed, i) * Math.PI * 2 + (t / 1000) * om * (i % 2 ? 1 : -1);
      const sc = clamp(0.62 - rec * 0.25, 0.3, 0.7), x = cx + a * Math.cos(th) - target.w * sc / 2, y = cy + b * Math.sin(th) - target.h * sc / 2;
      nodes.push(node(w, {...target, x, y}, {scale: sc, alpha: (1 - exit) * clamp(1 - rec * 0.55, 0.25, 1), fx: {weight: 600, mode: rank > 3 ? 'outline' : undefined}, i, rank, token: w}));
      deco.push({t: 'ellipse', cx, cy, rx: a, ry: b, a: 0.1 * (1 - exit)});
    }
    ctx.deco = deco; return nodes;
  }

  /** Ribbon: the lyric rides a curved ribbon that scrolls so the active word crosses the centre. Characters follow the curve (renderer). */
  function ribbonScene(plan, t, cfg, ctx) {
    const {j, k, W, H, exit} = ctx, cur = plan.layouts[j], nodes = [], margin = Math.min(W, H) * 0.06;
    const p0 = [margin, H * 0.74], p1 = [W / 2, H * 0.02], p2 = [W - margin, H * 0.74];
    const vis = []; let total = 0;
    for (let i = cur.from; i <= j; i++) { const w = plan.words[i], target = cur.layout.get(w.id); if (target) { vis.push({w, target, i, start: total}); total += target.w + target.px * 0.35; } }
    let pathLen = 0, qa = p0;                                              // real arc length of the ribbon (the renderer measures the same curve)
    for (let i = 1; i <= 48; i++) { const s = i / 48, m = 1 - s, q = [m * m * p0[0] + 2 * m * s * p1[0] + s * s * p2[0], m * m * p0[1] + 2 * m * s * p1[1] + s * s * p2[1]]; pathLen += Math.hypot(q[0] - qa[0], q[1] - qa[1]); qa = q; }
    const last = vis[vis.length - 1], act = last ? last.start + last.target.w / 2 : 0;
    const sinceEnter = t - plan.words[j].enterMs, glide = k === 0 ? 1 : spring(sinceEnter / 700, {k: 120, c: 18, m: 1});
    const prevAct = vis.length > 1 ? vis[vis.length - 2].start + vis[vis.length - 2].target.w / 2 : act, centre = lerp(prevAct, act, glide);
    for (const v of vis) {
      const rank = j - v.i, off = (v.start - centre) / pathLen + 0.5;
      nodes.push(node(v.w, v.target, {alpha: (1 - exit) * clamp(1 - Math.abs(off - 0.5) * 1.6, 0.15, 1) * (rank === 0 ? clamp(sinceEnter / 120, 0, 1) : 1), active: rank === 0, i: v.i, rank, token: v.w, sinceEnter,
        fx: {weight: 800, curve: {p0, p1, p2, u: off, len: v.target.w, pathLen}}}));
    }
    ctx.deco = [{t: 'curve', p0, p1, p2, a: 0.12 * (1 - exit)}];
    return nodes;
  }

  /** Oversized: each word is wider than the screen; the camera pans across it while it is sung. The cut-off is intentional (the pan always ends on the last letters). */
  function oversizedScene(plan, t, cfg, ctx) {
    const {j, k, W, H, exit} = ctx, cur = plan.layouts[j], w = plan.words[j], target = cur.layout.get(w.id), nodes = [];
    const dur = Math.max(1, w.endMs - w.enterMs), prog = clamp((t - w.enterMs) / dur, 0, 1), sinceEnter = t - w.enterMs;
    const px = Math.min(H * 0.8, (W * 1.7) / Math.max(0.5, target.w / target.px) ), width = target.w / target.px * px, over = Math.max(0, width - W * 0.92);
    const pan = k === 0 ? 0.5 : easeOut(prog) * 0.9 + 0.05, zoom = k === 0 ? 1 : lerp(0.96, 1.06, easeOut(prog));
    const x = (W - width) / 2 + (over > 0 ? (0.5 - pan) * over * 2 * 0.5 + 0 : 0), enter = k === 0 ? 1 : easeOut(clamp(sinceEnter / 220, 0, 1));
    nodes.push(node(w, {...target, x, y: (H - px * 0.9) / 2, w: width, h: px * 0.9, px}, {scale: zoom * lerp(1.12, 1, enter), alpha: (1 - exit) * enter, active: true, fx: {upper: true, weight: 900, track: -0.04}, token: w, sinceEnter}));
    const prev = j > 0 ? plan.words[j - 1] : null;
    if (prev && sinceEnter < 260) { const pt = cur.layout.get(prev.id); if (pt) nodes.push(node(prev, {...pt, x: (W - pt.w) / 2, y: (H - pt.h) / 2}, {scale: 1 + sinceEnter / 260 * 0.5, alpha: (1 - sinceEnter / 260) * 0.5 * (1 - exit), layer: -1, aria: false, fx: {mode: 'outline', upper: true, weight: 900}})); }
    ctx.deco = [{t: 'rule', x1: W * 0.08, y1: H * 0.93, x2: W * (0.08 + 0.84 * prog), y2: H * 0.93, a: 0.7 * (1 - exit), w: 3, role: 'accent'}];
    return nodes;
  }

  const CUSTOM = {orbital: orbitalScene, ribbon: ribbonScene, oversized: oversizedScene};

  /** The visible nodes of a phrase plan at time t, plus its decoration. Pure function of (plan, t, cfg): seeking needs no history. */
  function sceneAt(plan, t, cfg) {
    const nodes = [], k = clamp((cfg.intensity ?? 75) / 100, 0, 1), style = STYLES[plan.styleId] || STYLES.architectural;
    nodes.deco = [];
    const j = style.preshow ? Math.min(plan.words.length - 1, Math.max(0, activeIndex(plan, t) < 0 && t >= plan.startMs ? 0 : activeIndex(plan, t))) : activeIndex(plan, t);
    if (j < 0 || (style.preshow && t < plan.startMs)) return nodes;
    const exit = clamp((t - (plan.endMs - 320)) / 320, 0, 1), speed = cfg.speed || 1;
    const ctx = {plan, t, cfg, k, j, exit, style, W: plan.W, H: plan.H, alpha: 1 - exit, enterMs: lerp(style.enter[1], style.enter[0], k) / speed, deco: []};
    let out = CUSTOM[plan.styleId] ? CUSTOM[plan.styleId](plan, t, cfg, ctx) : genericScene(plan, t, cfg, ctx);
    const decorate = SCENES[plan.styleId];
    if (decorate) ctx.deco = decorate(out, ctx) || ctx.deco;
    if (cfg.echoes && k > 0 && plan.styleId !== 'echo') {
      const act = out.find(n => n.active);
      if (act) for (let e = 1; e <= 3; e++) out.push({...act, id: act.id + '~' + e, x: act.x + e * act.px * 0.12 * k, y: act.y + e * act.px * 0.1 * k, alpha: act.alpha * 0.32 / e, active: false, layer: -e, aria: false, fx: {...act.fx, mode: 'outline', role: 'echo'}});
    }
    if (cfg.intensity === 0) for (const n of out) { n.fx = {...n.fx, chars: undefined, wave: undefined, chroma: 0}; }
    out.sort((a, b) => a.layer - b.layer);
    out.deco = ctx.deco.filter(Boolean);
    return out;
  }

  // ---------- adaptive style director ----------
  /** Picks a style per phrase from facts the lyric itself provides: size, duration, gap, repetition, punctuation and capitals. One-shot accents do not change the dominant look;
   *  the dominant style changes only after two phrases of evidence unless a long gap starts a new section, so the look does not flicker. */
  function direct(track, cfg) {
    const choice = [], seen = new Map(); let current = null, pending = null, pendingN = 0;
    track.lines.forEach((line, i) => {
      const n = line.tokens.length, dur = line.endMs - line.startMs, gap = i ? line.startMs - track.lines[i - 1].endMs : 99999, letters = line.text.replace(/[^\p{L}]/gu, ''), caps = letters.length >= 4 && letters === letters.toUpperCase();
      const repeated = (seen.get(line.norm) || 0) >= 1; seen.set(line.norm, (seen.get(line.norm) || 0) + 1);
      let accent = null;
      if (caps || (repeated && n >= 3)) accent = 'brutalist';
      else if (n <= 2 && dur < 4500) accent = line.text.length >= 7 ? 'oversized' : 'beat-impact';
      else if (/\?/.test(line.text) && n <= 6) accent = 'elastic';
      else if (/!/.test(line.text) && n <= 5) accent = 'chromatic';
      else if (dur > 7000 && n <= 5) accent = 'liquid';
      const want = n >= 8 ? 'architectural' : n >= 6 ? 'swiss' : dur > 5500 && n <= 4 ? 'minimal' : gap > 6000 ? 'cascade' : n >= 4 ? 'typo-stack' : 'karaoke';
      if (accent && current) { choice.push(accent); return; }
      if (gap > 6000 || i === 0) { current = want; pending = null; }
      else if (want === current) pending = null;
      else if (want === pending) { if (++pendingN >= 2) { current = want; pending = null; } }
      else { pending = want; pendingN = 1; }
      choice.push(current || want);
    });
    return choice;
  }

  // ---------- palettes, presets ----------
  const PALETTES = {
    monochrome: {bg: '#0b0b0d', text: '#9a9aa3', dim: '#5d5d66', active: '#ffffff', accent: '#d6d6dd', echo: '#ffffff', ambient: '#16161a'},
    midnight: {bg: '#0a1020', text: '#8fa3c7', dim: '#52627f', active: '#eaf1ff', accent: '#6ea8ff', echo: '#b08cff', ambient: '#101a33'},
    aurora: {bg: '#060b1a', text: '#a9b8dd', dim: '#5b6a90', active: '#ffffff', accent: '#4df0d0', echo: '#b46bff', ambient: '#0d1630'},
    sunset: {bg: '#1a0a14', text: '#e8b4a4', dim: '#8f5f66', active: '#fff4ee', accent: '#ff8a4c', echo: '#ff4f8b', ambient: '#2a1020'},
    neon: {bg: '#07070f', text: '#b3b8d9', dim: '#5d6285', active: '#ffffff', accent: '#ff3df0', echo: '#20e3ff', ambient: '#11112a'},
    'cream-editorial': {bg: '#f2ecdf', text: '#4a4741', dim: '#8b867b', active: '#14120f', accent: '#c4411f', echo: '#c4411f', ambient: '#e8e0cf'},
    coral: {bg: '#1a0f0f', text: '#d99b8e', dim: '#8a5d55', active: '#fff1ec', accent: '#ff6b57', echo: '#ffb347', ambient: '#2a1616'},
    'acid-green': {bg: '#0a0d08', text: '#9fb58a', dim: '#58694b', active: '#c6ff3d', accent: '#c6ff3d', echo: '#3dffc6', ambient: '#111a0c'},
    'black-red': {bg: '#0a0a0a', text: '#bdbdbd', dim: '#6b6b6b', active: '#ffffff', accent: '#ff2a2a', echo: '#ff8a3d', ambient: '#150a0a'},
    lavender: {bg: '#14101f', text: '#b5a8d9', dim: '#6f6490', active: '#f3eeff', accent: '#b48cff', echo: '#6ee7ff', ambient: '#1d1730'}
  };
  const luminance = hex => { const v = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(c => c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const mix = (a, b, p) => '#' + [1, 3, 5].map(i => Math.round(lerp(parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16), clamp(p, 0, 1))).toString(16).padStart(2, '0')).join('');

  const DEFAULTS = {v: 1, style: 'adaptive', intensity: 75, speed: 1, palette: 'aurora', rotation: true, echoes: false, estimate: true, reduced: 'auto', fps: 60, density: 'balanced', font: 'system', weight: 700, offset: 0};
  /** Versioned schema: unknown keys are dropped, wrong types or ranges are rejected. Used for presets and for saved settings. */
  function validatePreset(input) {
    if (!input || typeof input !== 'object' || Array.isArray(input) || input.v !== 1) throw new Error('Preset no válido: versión desconocida');
    const out = {...DEFAULTS};
    const pick = (key, ok) => { if (input[key] === undefined) return; if (!ok(input[key])) throw new Error(`Preset no válido: ${key}`); out[key] = input[key]; };
    pick('style', v => v === 'adaptive' || v in STYLES); pick('intensity', v => finite(v) && v >= 0 && v <= 100); pick('speed', v => finite(v) && v >= 0.5 && v <= 2);
    pick('palette', v => v in PALETTES); pick('rotation', v => typeof v === 'boolean'); pick('echoes', v => typeof v === 'boolean'); pick('estimate', v => typeof v === 'boolean');
    pick('reduced', v => v === 'auto' || typeof v === 'boolean'); pick('fps', v => v === 30 || v === 60); pick('density', v => ['compact', 'balanced', 'loose'].includes(v));
    pick('font', v => v in FONTS); pick('weight', v => finite(v) && v >= 300 && v <= 900); pick('offset', v => finite(v) && v >= -500 && v <= 500);
    return out;
  }

  // ---------- engine ----------
  const DEMO_LINES = [
    {at: 0.5, text: 'No quiero que esto tenga fin'}, {at: 4.5, text: 'La luz se dobla sobre la ciudad'}, {at: 8.5, text: 'Respira'},
    {at: 12.5, text: 'Cada palabra encuentra su lugar entre el ruido y el silencio'}, {at: 17.5, text: '¿Y todo encaja?'}, {at: 21.5, text: 'Volvemos a empezar desde el centro del mundo'},
    {at: 26.5, text: 'Luz'}, {at: 30.5, text: 'Se construye una casa con las palabras que nos quedan'}, {at: 35.5, text: 'No quiero que esto tenga fin'}, {at: 39.5, text: 'AHORA'}, {at: 43.5, text: '¡Todo se enciende!'}];

  /** Plans each phrase on demand and keeps them: opening a long song costs nothing up front, a phrase is planned once, and `warm` prepares the next ones ahead of the playhead
   *  (call it from idle time) so a phrase change never stalls a frame. Results are identical to planning the whole track at once (asserted). */
  class Engine {
    constructor({measure}) { this.measure = measure; this.key = ''; this.plans = new Map(); this.dir = null; this.starts = []; this.spent = 0; }
    reset(track, cfg, W, H) {
      const key = [track.trackId, track.lines.length, W | 0, H | 0, cfg.style, cfg.rotation, cfg.density, cfg.font, cfg.weight, cfg.estimate, cfg.echoes].join('|');
      if (key === this.key) return;
      this.key = key; this.plans = new Map(); this.dir = cfg.style === 'adaptive' ? direct(track, cfg) : null; this.starts = track.lines.map(l => l.startMs);
    }
    /** The plans of line `i` (a long line is split into several), computed once. */
    phrase(track, cfg, W, H, i) {
      this.reset(track, cfg, W, H);
      let plans = this.plans.get(i);
      if (!plans) {
        const line = track.lines[i], began = typeof performance !== 'undefined' ? performance.now() : 0, styleId = this.dir ? this.dir[i] : cfg.style;
        // the seed comes from the text, so a repeated line (a chorus) is composed identically every time it returns
        plans = planPhrase(line, {W, H, styleId, seed: hash(track.trackId) ^ hash(line.norm), measure: (text, px) => this.measure(text, px, cfg), rotation: cfg.rotation, density: cfg.density});
        this.plans.set(i, plans); if (began) this.spent += performance.now() - began;
      }
      return plans;
    }
    /** Index of the line whose phrase is current at t (the last line that started), or -1. */
    lineAt(t) { let lo = 0, hi = this.starts.length; while (lo < hi) { const mid = (lo + hi) >> 1; if (this.starts[mid] <= t) lo = mid + 1; else hi = mid; } return lo - 1; }
    /** Plans the lines around t ahead of time. Cheap when they exist already. */
    warm(track, cfg, W, H, t, ahead = 2) { this.reset(track, cfg, W, H); const at = Math.max(0, this.lineAt(t)); for (let i = at; i <= Math.min(track.lines.length - 1, at + ahead); i++) this.phrase(track, cfg, W, H, i); }
    /** Every plan of the track (tests and tools; the stage never needs it). */
    prepare(track, cfg, W, H) { this.reset(track, cfg, W, H); const plans = []; track.lines.forEach((_, i) => plans.push(...this.phrase(track, cfg, W, H, i))); return {key: this.key, plans}; }
    frame(track, cfg, W, H, t) {
      this.reset(track, cfg, W, H);
      const nodes = [], deco = [], at = this.lineAt(t);
      for (let i = Math.max(0, at - 1); i <= at; i++) {
        for (const plan of this.phrase(track, cfg, W, H, i)) if (t >= plan.startMs && t <= plan.endMs + 400) { const sc = sceneAt(plan, t, cfg); nodes.push(...sc); deco.push(...(sc.deco || [])); }
      }
      nodes.deco = deco;
      return nodes;
    }
  }

  /** The finished composition of every phrase, for a surface that cannot animate (the home-screen widget): the scene at its settled moment, same planner and seeds as the live
   * stage, in the style the director chose per phrase. Flags carry what a plain painter can draw: upper-case, outline, a knocked-out block, rules/bars/frames. */
  function snapshot(track, cfg, W, H, measure) {
    const dir = cfg.style === 'adaptive' ? direct(track, cfg) : null, chunks = [], r1 = v => Math.round(v * 10) / 10, pal = PALETTES[cfg.palette];
    const colorOf = role => role === 'accent' ? pal.accent : role === 'text' ? pal.text : role === 'dim' ? pal.dim : role === 'ambient' ? pal.ambient : pal.active;
    track.lines.forEach((line, i) => {
      const styleId = dir ? dir[i] : cfg.style;
      for (const plan of planPhrase(line, {W, H, styleId, seed: hash(track.trackId) ^ hash(line.norm), measure: (text, px) => measure(text, px, cfg), rotation: cfg.rotation, density: cfg.density})) {
        const last = plan.words[plan.words.length - 1], settle = Math.min(plan.endMs - 330, last.enterMs + 1400);
        let scene = sceneAt(plan, Math.max(plan.startMs, settle), {...cfg, intensity: 0});
        if (['orbital', 'ribbon', 'oversized'].includes(styleId)) {         // their geometry is a function of time (orbits, a curve, a camera): the poster is the plain composition of the same words
          const fin = plan.layouts[plan.layouts.length - 1];
          scene = plan.words.slice(fin.from).map((w, idx) => { const r = fin.layout.get(w.id); return r && {text: w.text, x: r.x, y: r.y, w: r.w, h: r.h, rot: 0, scale: 1, px: r.px, active: idx === plan.words.length - fin.from - 1, layer: 0, alpha: 1, fx: {}}; }).filter(Boolean);
          scene.deco = [];
        }
        const words = scene.filter(n => n.layer >= 0 && n.alpha > 0.05).slice(0, 14).map(n => ({t: n.fx.upper ? n.text.toUpperCase() : n.text, x: r1(n.x), y: r1(n.y), w: r1(n.w * n.scale), h: r1(n.h * n.scale), r: n.rot === 90 || n.rot === -90 ? n.rot : 0, p: r1(n.px * n.scale), a: n.active ? 1 : 0,
          o: n.fx.mode === 'outline' ? 1 : 0, b: n.fx.block ? colorOf(n.fx.block) : ''}));
        const d = (scene.deco || []).filter(s => ['rule', 'bar', 'frame'].includes(s.t)).slice(0, 8).map(s => s.t === 'rule' ? {k: 'rule', x1: r1(s.x1), y1: r1(s.y1), x2: r1(s.x2), y2: r1(s.y2), c: colorOf(s.role || 'dim'), a: r1((s.a || 1) * 10) / 10, w: s.w || 1} : {k: s.t, x1: r1(s.x), y1: r1(s.y), x2: r1(s.x + s.w), y2: r1(s.y + s.h), c: colorOf(s.role || 'dim'), a: r1((s.a ?? 1) * 10) / 10, w: s.lw || 0});
        if (words.length) chunks.push({s: plan.startMs, e: plan.endMs, style: styleId, words, d});
      }
    });
    return {version: 1, trackId: track.trackId, W, H, style: cfg.style, font: cfg.font, weight: cfg.weight, palette: {bg: pal.bg, text: pal.text, dim: pal.dim, active: pal.active, accent: pal.accent, echo: pal.echo}, reduced: cfg.intensity === 0, chunks};
  }

  return {snapshot, STYLES, PALETTES, FONTS, DEFAULTS, DEMO_LINES, PlaybackClock, Engine, buildTrack, spring, overshootPercent, layoutWords, flowLayout, gridLayout, stackLayout, planPhrase, sceneAt, direct, validatePreset, contrast, mix, hash, prng, packer, easeOut, graphemes};
});
