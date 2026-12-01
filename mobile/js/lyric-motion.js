/* Lyric Motion Engine (LME) v1 — kinetic typography for the synchronized lyric.
 * Pure, deterministic and evaluable at any timestamp: sceneAt(plan, t) never depends on earlier frames, so a seek rebuilds the scene
 * at once. Layout is procedural (candidate search over a rectangle packer with real text measurement), motion is a damped spring
 * (m·x'' + c·x' + k·(x − xt) = 0, closed form). No network, no audio analysis, no provider: it consumes a lyric track and a clock.
 * Works in node (tests) and in the phone app (Canvas 2D stage + Motion Studio). */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api; else root.AxxLyricMotion = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const finite = v => typeof v === 'number' && Number.isFinite(v);

  // ---------- determinism ----------
  const hash = text => { let h = 2166136261 >>> 0; for (const ch of String(text)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619) >>> 0; } return h; };
  const prng = seed => { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; };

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
  const lerp = (a, b, p) => a + (b - a) * p;

  // ---------- playback clock ----------
  /** position = anchor + (now − anchorAt) × rate while playing; frozen while paused. A small drift is absorbed gradually, a seek snaps. */
  class PlaybackClock {
    constructor({snapMs = 600, blendMs = 400} = {}) { this.snapMs = snapMs; this.blendMs = blendMs; this.anchor = 0; this.at = 0; this.rate = 1; this.playing = false; this.error = 0; this.errorAt = 0; }
    raw(now) { return this.anchor + (this.playing ? (now - this.at) * this.rate : 0); }
    set({positionMs, rate = 1, playing}, now) {
      if (!finite(positionMs) || positionMs < 0) return;
      const predicted = this.position(now), diff = positionMs - predicted;
      if (!this.at || Math.abs(diff) > this.snapMs || playing !== this.playing) this.error = 0;     // first sample, a seek or a pause/resume: no blending
      else { this.error = -diff; this.errorAt = now; }                                               // small drift: start from where the viewer is and glide to the truth
      this.anchor = positionMs; this.at = now; this.rate = finite(rate) && rate > 0 && rate <= 8 ? rate : 1; this.playing = !!playing;
    }
    position(now) {
      const fade = this.error ? clamp(1 - (now - this.errorAt) / this.blendMs, 0, 1) : 0;
      return Math.max(0, this.raw(now) + this.error * fade);
    }
  }

  // ---------- lyric model ----------
  const VOWELS = /[aeiouyáéíóúüàèìòùâêîôûäëïöå]+/gi;
  const syllables = word => Math.max(1, (word.match(VOWELS) || []).length);
  const STOP = new Set('a al ante con de del e el en la las lo los o u un una unos unas y que se su sus por para sin no ni mi tu me te es ya the of to and in on at an or is it i you'.split(' '));
  const splitWords = text => String(text).split(/\s+/).filter(Boolean);
  const importance = (w, i, n) => { const bare = w.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase(); return STOP.has(bare) ? 0 : Math.min(1, 0.35 + bare.length / 10) + (i === n - 1 ? 0.15 : 0); };

  /** Lines `[{at:seconds,text}]` → a typed track. Line-synchronized sources are LINE_EXACT; inner word times are estimated and say so (or all words share the line start). */
  function buildTrack(lines, {trackId = 'track', durationMs = 0, estimate = true} = {}) {
    const clean = [];
    for (const row of Array.isArray(lines) ? lines : []) {
      if (!row || typeof row.text !== 'string' || !finite(row.at) || row.at < 0 || row.at > 36000) continue;      // invalid timestamps are dropped, never guessed
      const startMs = Math.round(row.at * 1000);
      if (clean.length && startMs < clean[clean.length - 1].startMs) continue;                                    // out of order
      clean.push({text: row.text.trim().slice(0, 240), startMs});
    }
    const out = [];
    clean.forEach((row, i) => {
      const next = clean[i + 1], endMs = next ? Math.max(row.startMs + 400, next.startMs) : Math.max(row.startMs + 4000, durationMs || 0);
      const words = splitWords(row.text);
      if (!words.length) return;                                                                                  // an instrumental gap: nothing to draw
      const weights = words.map(w => syllables(w) + (/[,;:.!?…]$/.test(w) ? 0.6 : 0)), total = weights.reduce((a, b) => a + b, 0), span = (endMs - row.startMs) * 0.9;
      let acc = 0;
      const tokens = words.map((text, k) => {
        const startMs = estimate ? Math.round(row.startMs + span * acc / total) : row.startMs;
        acc += weights[k];
        return {id: `l${i}w${k}`, text, startMs, endMs: estimate ? Math.round(row.startMs + span * acc / total) : endMs, timingOrigin: estimate ? 'ESTIMATED' : 'LINE', confidence: estimate ? 0.5 : 1, emphasis: importance(text, k, words.length)};
      });
      out.push({id: `l${i}`, text: row.text, startMs: row.startMs, endMs, tokens});
    });
    return {trackId, durationMs: durationMs || (out.length ? out[out.length - 1].endMs : 0), timingQuality: estimate ? 'WORD_ESTIMATED' : 'LINE_EXACT', source: 'line-synchronized', lines: out};
  }

  // ---------- rectangle packer (max-rects, best short side fit) ----------
  function packer(W, H) {
    let free = [{x: 0, y: 0, w: W, h: H}];
    const contains = (a, b) => b.x >= a.x - 1e-6 && b.y >= a.y - 1e-6 && b.x + b.w <= a.x + a.w + 1e-6 && b.y + b.h <= a.y + a.h + 1e-6;
    return {
      free: () => free,
      /** Best free slot for w×h, scoring slots by leftover short side; `bias` (0..1) pulls toward the slot after the previous word in reading order. */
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

  // ---------- styles ----------
  const STYLES = {
    architectural: {label: 'Architectural', maxWords: 12, tiers: [1, 0.58, 0.36], rotate: true, candidates: 24, pack: true, enter: [180, 480], reflow: [180, 480], visible: [4, 12]},
    'typo-stack': {label: 'Typo Stack', maxWords: 8, tiers: [1, 0.78, 0.62], rotate: true, candidates: 10, pack: true, enter: [220, 480], reflow: [180, 350], visible: [3, 8]},
    cascade: {label: 'Word Cascade', maxWords: 10, tiers: [1, 0.7, 0.5], rotate: false, candidates: 1, pack: false, enter: [180, 350], reflow: [180, 350], visible: [4, 10]},
    'beat-impact': {label: 'Beat Impact', maxWords: 4, tiers: [1, 0.4], rotate: false, candidates: 1, pack: false, enter: [100, 240], reflow: [100, 240], visible: [1, 4]},
    echo: {label: 'Typographic Echo', maxWords: 6, tiers: [1, 0.8], rotate: false, candidates: 1, pack: false, enter: [150, 450], reflow: [150, 300], visible: [2, 6]},
    minimal: {label: 'Minimal Cinematic', maxWords: 8, tiers: [1, 0.9], rotate: false, candidates: 1, pack: false, enter: [500, 900], reflow: [400, 700], visible: [1, 8]}
  };
  const FONTS = {system: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', serif: 'Georgia, "Times New Roman", serif', mono: 'ui-monospace, "Cascadia Mono", Consolas, monospace'};

  /** Axis-aligned box of a rect of size w×h turned by 0/90/−90 degrees (the only turns the layout makes). */
  const turned = (w, h, rot) => rot === 0 ? [w, h] : [h, w];

  function sizeCandidates(words, style, rng, active, count) {
    const out = [];
    for (let c = 0; c < count; c++) {
      out.push(words.map((w, i) => {
        const tier = style.tiers[Math.min(style.tiers.length - 1, w.emphasis >= 0.75 ? 0 : w.emphasis >= 0.45 ? 1 : 2)];
        const jitter = c === 0 ? 1 : 0.88 + rng() * 0.24;
        return clamp(tier * (i === active ? 1.12 : 1) * jitter, 0.2, 1.3);
      }));
    }
    return out;
  }

  /** Layout of the first `count` words in a W×H region. Returns Map id → {x,y,w,h,rot,px} (rect = turned box, centre-anchored drawing). */
  function layoutWords(words, count, {W, H, styleId, seed, prev, measure, rotation = true, density = 'balanced'}) {
    const style = STYLES[styleId] || STYLES.architectural, active = count - 1, subset = words.slice(0, count);
    const margin = Math.min(W, H) * 0.05, region = {w: W - 2 * margin, h: H - 2 * margin};
    const rng = prng(seed ^ hash(styleId) ^ (count * 2654435761)), gap = Math.min(W, H) * (density === 'compact' ? 0.012 : density === 'loose' ? 0.045 : 0.025);
    const longest = Math.max(...subset.map(w => w.text.length), 1), base = clamp(Math.min(region.h * 0.34, region.w / Math.max(3, longest * 0.62)), 14, 0.5 * Math.min(W, H) * 1.6);
    let best = null;
    const candidates = sizeCandidates(subset, style, rng, active, style.candidates);
    for (const sizes of candidates) {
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
        if (!best || score > best.score) best = {score, placed, region};
        break;
      }
    }
    if (!best) {                                                       // nothing fitted: the tiniest centred stack (always legible)
      const placed = new Map(), px = Math.max(10, base * 0.3);
      subset.forEach((w, i) => placed.set(w.id, {x: region.w / 2 - measure(w.text, px) / 2, y: i * px, w: measure(w.text, px), h: px * 0.9, rot: 0, px}));
      best = {placed, region};
    }
    // centre the composition in the region, then move to canvas coordinates
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const r of best.placed.values()) { x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); }
    const dx = margin + (region.w - (x1 - x0)) / 2 - x0, dy = margin + (region.h - (y1 - y0)) / 2 - y0, out = new Map();
    for (const [id, r] of best.placed) out.set(id, {...r, x: r.x + dx, y: r.y + dy});
    return out;
  }

  function scoreLayout(placed, region, prev, words) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, area = 0, cx = 0, cy = 0, tot = 0;
    for (const r of placed.values()) { x0 = Math.min(x0, r.x); y0 = Math.min(y0, r.y); x1 = Math.max(x1, r.x + r.w); y1 = Math.max(y1, r.y + r.h); area += r.w * r.h; cx += (r.x + r.w / 2) * r.w * r.h; cy += (r.y + r.h / 2) * r.w * r.h; tot += r.w * r.h; }
    const box = (x1 - x0) * (y1 - y0) || 1, coverage = area / box, spread = Math.min(1, box / (region.w * region.h)), balance = 1 - Math.hypot(cx / tot - (x0 + x1) / 2, cy / tot - (y0 + y1) / 2) / Math.hypot(x1 - x0, y1 - y0 || 1);
    const sizes = [...placed.values()].map(r => r.px), hierarchy = (Math.max(...sizes) - Math.min(...sizes)) / Math.max(...sizes);
    // reading order: later words should not sit above-left of earlier ones
    let order = 0, n = 0;
    const list = words.map(w => placed.get(w.id)).filter(Boolean);
    for (let i = 1; i < list.length; i++) { n++; if (list[i].y + list[i].h / 2 >= list[i - 1].y + list[i - 1].h / 2 - 1 || list[i].x >= list[i - 1].x) order++; }
    let move = 0;
    if (prev) { let m = 0, c = 0; for (const [id, r] of placed) { const p = prev.get(id); if (p) { m += Math.hypot(r.x - p.x, r.y - p.y) / Math.hypot(region.w, region.h) + (r.rot !== p.rot ? 0.15 : 0); c++; } } move = c ? m / c : 0; }
    return coverage * 1.4 + spread * 0.9 + balance * 0.6 + hierarchy * 0.5 + (n ? order / n : 1) * 0.8 - move * 1.1;
  }

  /** Non-packing layouts: cascade (staggered diagonal), impact / echo / minimal (centred, flowed). */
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
    const sized = subset.map((w, i) => { const px = base * (styleId === 'beat-impact' ? (i === count - 1 ? 1 : 0.4) : styleId === 'echo' ? 1 : (i === count - 1 ? 1 : 0.8)); return {w, px, width: measure(w.text, px)}; });
    // measured, not estimated: if the widest word does not fit the width, every size shrinks by the same factor
    const widest = Math.max(...sized.map(s => s.width)), fit = widest > W - 2 * margin ? (W - 2 * margin) / widest : 1;
    if (fit < 1) for (const s of sized) { s.px *= fit; s.width *= fit; }
    const rows = []; let row = [], rowW = 0;
    for (const s of sized) { if (row.length && rowW + s.width + s.px * 0.3 > W - 2 * margin) { rows.push(row); row = []; rowW = 0; } row.push(s); rowW += s.width + s.px * 0.3; }
    if (row.length) rows.push(row);
    const heights = rows.map(r => Math.max(...r.map(s => s.px)) * 0.95), total = heights.reduce((a, b) => a + b, 0);
    let y = (H - total) / 2;
    rows.forEach((r, ri) => {
      const width = r.reduce((a, s) => a + s.width, 0) + (r.length - 1) * r[0].px * 0.3; let x = (W - width) / 2;
      for (const s of r) { out.set(s.w.id, {x, y: y + (heights[ri] - s.px * 0.9) / 2, w: s.width, h: s.px * 0.9, rot: 0, px: s.px}); x += s.width + s.px * 0.3; }
      y += heights[ri];
    });
    return out;
  }

  // ---------- phrase plans ----------
  /** Everything needed to evaluate one phrase at any time: the word list, its enter times and the layout after each word arrived. */
  function planPhrase(line, {W, H, styleId, seed, measure, rotation, density, maxVisible}) {
    const style = STYLES[styleId] || STYLES.architectural;
    const chunks = [];
    for (let i = 0; i < line.tokens.length; i += style.maxWords) chunks.push(line.tokens.slice(i, i + style.maxWords));
    return chunks.map((tokens, ci) => {
      const words = tokens.map(t => ({id: t.id, text: t.text, emphasis: t.emphasis, enterMs: t.startMs, origin: t.timingOrigin}));
      const layouts = []; let prev = null;
      for (let j = 0; j < words.length; j++) {
        const from = Math.max(0, j + 1 - Math.min(maxVisible || style.visible[1], style.visible[1]));   // older words beyond the visible limit stay out of the composition
        const view = words.slice(from, j + 1);
        const opts = {W, H, styleId, seed: seed ^ hash(line.id + ':' + ci), prev, measure, rotation, density};
        const layout = style.pack ? layoutWords(view, view.length, opts) : flowLayout(view, view.length, opts);
        layouts.push({layout, from}); prev = layout;
      }
      const startMs = words[0].enterMs, endMs = ci === chunks.length - 1 ? line.endMs : tokens[tokens.length - 1].endMs;
      return {id: `${line.id}.${ci}`, styleId, words, layouts, startMs, endMs};
    });
  }

  // ---------- scene evaluation ----------
  const rotationDeg = (r, p, intensity) => r.rot + (1 - p) * 90 * (intensity > 0 ? 1 : 0);
  /** The visible nodes of a phrase plan at time t. Pure function of (plan, t, cfg): seeking needs no history. */
  function sceneAt(plan, t, cfg) {
    const nodes = [], k = clamp((cfg.intensity ?? 75) / 100, 0, 1), style = STYLES[plan.styleId] || STYLES.architectural;
    let j = -1;
    for (let i = 0; i < plan.words.length; i++) if (plan.words[i].enterMs <= t) j = i; else break;
    if (j < 0) return nodes;
    const exit = clamp((t - (plan.endMs - 320)) / 320, 0, 1), speed = cfg.speed || 1;
    const reflowMs = lerp(style.reflow[1], style.reflow[0], k) / speed, enterMs = lerp(style.enter[1], style.enter[0], k) / speed;
    const cur = plan.layouts[j], before = j > 0 ? plan.layouts[j - 1] : null, sinceEnter = t - plan.words[j].enterMs;
    const reflow = k === 0 ? 1 : spring(sinceEnter / reflowMs * 0.9, {k: 180, c: 24, m: 1});
    for (let i = cur.from; i <= j; i++) {
      const w = plan.words[i], target = cur.layout.get(w.id); if (!target) continue;
      const origin = before && before.layout.get(w.id), isNew = i === j;
      let x = target.x, y = target.y, rot = target.rot, scale = 1, alpha = 1;
      if (origin && !isNew) { x = lerp(origin.x, target.x, reflow); y = lerp(origin.y, target.y, reflow); rot = lerp(origin.rot, target.rot, easeOut(reflow)); }
      if (isNew) {
        const mass = clamp(target.px / 60, 0.7, 2.2), p = k === 0 ? 1 : spring(sinceEnter / enterMs * 0.8, {k: 180, c: 14 * Math.sqrt(mass), m: mass});
        const fade = clamp(sinceEnter / Math.max(60, enterMs * 0.5), 0, 1);
        alpha = k === 0 ? clamp(sinceEnter / 300, 0, 1) : fade;
        if (k > 0) {
          if (plan.styleId === 'typo-stack' || plan.styleId === 'architectural') { rot = target.rot + (1 - p) * 90 * (i % 2 ? -1 : 1) * k; y = target.y - (1 - p) * target.h * 1.3 * k; scale = lerp(0.75, 1, Math.min(1.12, p)); }
          else if (plan.styleId === 'beat-impact') { scale = lerp(0.4, 1, p); }
          else if (plan.styleId === 'cascade') { x = target.x + (i % 2 ? 1 : -1) * (1 - p) * target.w * 0.6 * k; }
          else { y = target.y + (1 - p) * target.h * 0.6 * k; }
        }
      }
      const active = isNew, rank = j - i;
      nodes.push({id: w.id, text: w.text, x, y, w: target.w, h: target.h, rot, scale, alpha: alpha * (1 - exit) * (active ? 1 : clamp(1 - rank * 0.12, 0.35, 1)), px: target.px, active, layer: 0, aria: true});
      if ((cfg.echoes || plan.styleId === 'echo') && active && k > 0) {
        for (let e = 1; e <= 3; e++) nodes.push({id: w.id + '~' + e, text: w.text, x: x + e * target.px * 0.12 * k, y: y + e * target.px * 0.1 * k, w: target.w, h: target.h, rot, scale, alpha: alpha * (1 - exit) * 0.32 / e, px: target.px, active: false, layer: -e, aria: false});
      }
    }
    return nodes.sort((a, b) => a.layer - b.layer);
  }

  // ---------- adaptive style director ----------
  /** Picks a style per phrase from facts the lyric itself provides (word count, duration, preceding gap). A style is kept unless the evidence says otherwise twice, so the look does not flicker. */
  function direct(track, cfg) {
    const choice = []; let current = null, pending = null, pendingN = 0;
    track.lines.forEach((line, i) => {
      const n = line.tokens.length, dur = line.endMs - line.startMs, gap = i ? line.startMs - track.lines[i - 1].endMs : 99999;
      let want = n <= 2 && dur < 4500 ? 'beat-impact' : n >= 6 ? 'architectural' : dur > 5500 && n <= 4 ? 'minimal' : gap > 6000 ? 'cascade' : 'typo-stack';
      if (want === 'beat-impact' && current) { choice.push('beat-impact'); return; }                  // a one-word hit is a one-shot accent: the dominant style stays
      if (gap > 6000 || i === 0) { current = want; pending = null; }                                  // a new section may change the look at once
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
    midnight: {bg: '#0a1020', text: '#8fa3c7', dim: '#52627f', active: '#eaf1ff', accent: '#6ea8ff', echo: '#6ea8ff', ambient: '#101a33'},
    'cream-editorial': {bg: '#f2ecdf', text: '#4a4741', dim: '#8b867b', active: '#14120f', accent: '#c4411f', echo: '#c4411f', ambient: '#e8e0cf'},
    coral: {bg: '#1a0f0f', text: '#d99b8e', dim: '#8a5d55', active: '#fff1ec', accent: '#ff6b57', echo: '#ff6b57', ambient: '#2a1616'},
    'acid-green': {bg: '#0a0d08', text: '#9fb58a', dim: '#58694b', active: '#c6ff3d', accent: '#c6ff3d', echo: '#c6ff3d', ambient: '#111a0c'}
  };
  const luminance = hex => { const v = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(c => c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const mix = (a, b, p) => '#' + [1, 3, 5].map(i => Math.round(lerp(parseInt(a.slice(i, i + 2), 16), parseInt(b.slice(i, i + 2), 16), clamp(p, 0, 1))).toString(16).padStart(2, '0')).join('');

  const DEFAULTS = {v: 1, style: 'adaptive', intensity: 75, speed: 1, palette: 'midnight', rotation: true, echoes: false, estimate: true, reduced: 'auto', fps: 60, density: 'balanced', font: 'system', weight: 700};
  /** Versioned schema: unknown keys are dropped, wrong types or ranges are rejected. Used for presets and for saved settings. */
  function validatePreset(input) {
    if (!input || typeof input !== 'object' || Array.isArray(input) || input.v !== 1) throw new Error('Preset no válido: versión desconocida');
    const out = {...DEFAULTS};
    const pick = (key, ok) => { if (input[key] === undefined) return; if (!ok(input[key])) throw new Error(`Preset no válido: ${key}`); out[key] = input[key]; };
    pick('style', v => v === 'adaptive' || v in STYLES); pick('intensity', v => finite(v) && v >= 0 && v <= 100); pick('speed', v => finite(v) && v >= 0.5 && v <= 2);
    pick('palette', v => v in PALETTES); pick('rotation', v => typeof v === 'boolean'); pick('echoes', v => typeof v === 'boolean'); pick('estimate', v => typeof v === 'boolean');
    pick('reduced', v => v === 'auto' || typeof v === 'boolean'); pick('fps', v => v === 30 || v === 60); pick('density', v => ['compact', 'balanced', 'loose'].includes(v));
    pick('font', v => v in FONTS); pick('weight', v => finite(v) && v >= 300 && v <= 900);
    return out;
  }

  // ---------- engine ----------
  const DEMO_LINES = [
    {at: 0.5, text: 'No quiero que esto tenga fin'}, {at: 4.5, text: 'La luz se dobla sobre la ciudad'}, {at: 8.5, text: 'Respira'},
    {at: 12.5, text: 'Cada palabra encuentra su lugar entre el ruido y el silencio'}, {at: 17.5, text: 'Y todo encaja'}, {at: 21.5, text: 'Volvemos a empezar desde el centro del mundo'},
    {at: 26.5, text: 'Luz'}, {at: 30.5, text: 'Se construye una casa con las palabras que nos quedan'}];

  class Engine {
    constructor({measure}) { this.measure = measure; this.cache = null; }
    /** Rebuilds plans only when the track, size or look-defining settings change. */
    prepare(track, cfg, W, H) {
      const key = [track.trackId, track.lines.length, W | 0, H | 0, cfg.style, cfg.rotation, cfg.density, cfg.font, cfg.weight, cfg.estimate, cfg.echoes].join('|');
      if (this.cache && this.cache.key === key) return this.cache;
      const dir = cfg.style === 'adaptive' ? direct(track, cfg) : null, plans = [];
      track.lines.forEach((line, i) => {
        const styleId = dir ? dir[i] : cfg.style;
        plans.push(...planPhrase(line, {W, H, styleId, seed: hash(track.trackId), measure: (text, px) => this.measure(text, px, cfg), rotation: cfg.rotation, density: cfg.density}));
      });
      return (this.cache = {key, plans});
    }
    frame(track, cfg, W, H, t) {
      const {plans} = this.prepare(track, cfg, W, H), nodes = [];
      let lo = 0, hi = plans.length;
      while (lo < hi) { const mid = (lo + hi) >> 1; if (plans[mid].startMs <= t) lo = mid + 1; else hi = mid; }
      for (let i = Math.max(0, lo - 2); i < Math.min(plans.length, lo + 1); i++) if (t >= plans[i].startMs && t <= plans[i].endMs + 400) nodes.push(...sceneAt(plans[i], t, cfg));
      return nodes;
    }
  }

  /** The finished composition of every phrase, for a surface that cannot animate (the home-screen widget). Same planner and seeds as the live
   * stage, so the poster is what the stage ends up showing; each chunk carries the style the director chose for it. Coordinates are in a W×H box. */
  function snapshot(track, cfg, W, H, measure) {
    const dir = cfg.style === 'adaptive' ? direct(track, cfg) : null, chunks = [], r1 = v => Math.round(v * 10) / 10;
    track.lines.forEach((line, i) => {
      const styleId = dir ? dir[i] : cfg.style;
      for (const plan of planPhrase(line, {W, H, styleId, seed: hash(track.trackId), measure: (text, px) => measure(text, px, cfg), rotation: cfg.rotation, density: cfg.density})) {
        const last = plan.layouts[plan.layouts.length - 1], words = [];
        plan.words.forEach((w, k) => { const r = k >= last.from && last.layout.get(w.id); if (r) words.push({t: w.text, x: r1(r.x), y: r1(r.y), w: r1(r.w), h: r1(r.h), r: r.rot, p: r1(r.px), a: k === plan.words.length - 1 ? 1 : 0}); });
        if (words.length) chunks.push({s: plan.startMs, e: plan.endMs, style: styleId, words});
      }
    });
    const pal = PALETTES[cfg.palette];
    return {version: 1, trackId: track.trackId, W, H, style: cfg.style, font: cfg.font, weight: cfg.weight, palette: {bg: pal.bg, text: pal.text, dim: pal.dim, active: pal.active}, reduced: cfg.intensity === 0, chunks};
  }

  return {snapshot, STYLES, PALETTES, FONTS, DEFAULTS, DEMO_LINES, PlaybackClock, Engine, buildTrack, spring, overshootPercent, layoutWords, flowLayout, planPhrase, sceneAt, direct, validatePreset, contrast, mix, hash, prng, packer, easeOut};
});
