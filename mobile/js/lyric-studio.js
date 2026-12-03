/* Motion Studio + Canvas 2D stage for the Lyric Motion Engine. Opens from the "Letra" widget card; with no live lyric it plays the built-in
 * demo song (original text), so every style can be tried without a PC or an account. Settings persist; presets validate against the engine's
 * versioned schema. The stage draws only; it never asks the network for anything. */
(function () {
  'use strict';
  const L = window.AxxLyricMotion; if (!L) return;
  const KEY = 'axx.mobile.lyricmotion.v1', PRESETS = 'axx.mobile.lyricmotion.presets.v1';
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* quota: kept in memory */ } };
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const reducedPref = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true;
  let cfg; try { cfg = L.validatePreset({...read(KEY, {v: 1}), v: 1}); } catch { cfg = {...L.DEFAULTS}; }
  const save = () => { write(KEY, cfg); window.dispatchEvent(new Event('axxLyricLook')); };

  const LEAD_MS = 140, rgba = (hex, a) => `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${a})`;
  const measureCache = new Map(), ctx0 = document.createElement('canvas').getContext('2d');
  const fontOf = (px, c) => `${c.weight} ${Math.max(6, Math.round(px))}px ${L.FONTS[c.font]}`;
  function measure(text, px, c) {
    const key = `${c.font}|${c.weight}|${Math.round(px)}|${text}`; let w = measureCache.get(key);
    if (w === undefined) { ctx0.font = fontOf(px, c); w = ctx0.measureText(text).width; measureCache.set(key, w); if (measureCache.size > 4000) measureCache.delete(measureCache.keys().next().value); }
    return w;
  }

  /** The stage: draws engine nodes on a canvas at the clock's position. */
  class Stage {
    constructor(canvas, source) { this.canvas = canvas; this.ctx = canvas.getContext('2d'); this.source = source; this.engine = new L.Engine({measure}); this.raf = 0; this.last = 0; this.palette = {...L.PALETTES[cfg.palette]}; this.stats = {frames: 0, ms: 0, worst: 0}; this.lastLine = ''; this.quality = 0; this.ring = []; this.calm = 0; this.warmAt = 0; }
    effective() { const reduced = cfg.reduced === 'auto' ? reducedPref() : cfg.reduced === true; if (reduced) return {...cfg, intensity: 0, echoes: false}; return this.quality >= 1 ? {...cfg, echoes: false} : cfg; }
    resize() {
      const dpr = Math.min(2, window.devicePixelRatio || 1), r = this.canvas.getBoundingClientRect();
      const w = Math.max(160, Math.round(r.width)), h = Math.max(120, Math.round(r.height));
      if (this.W !== w || this.H !== h || this.dpr !== dpr) { this.W = w; this.H = h; this.dpr = dpr; this.canvas.width = Math.round(w * dpr); this.canvas.height = Math.round(h * dpr); }
    }
    /** Paints one frame: background, decoration behind, nodes (each with its own typography effects), decoration in front. */
    draw(t) {
      this.resize();
      const c = this.effective(), ctx = this.ctx, target = L.PALETTES[c.palette], pal = this.palette;
      for (const k of Object.keys(target)) pal[k] = L.mix(pal[k], target[k], 0.08);                           // palette changes glide instead of cutting
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = pal.bg; ctx.fillRect(0, 0, this.W, this.H);
      this.backdrop(t, c, pal);
      // a lyric that appears a hair before it is sung reads as in sync; one that appears after it reads as late (the offset slider adds to this)
      const track = this.source.track(c), tt = t + (c.offset || 0) + (this.source.demo ? 0 : LEAD_MS), nodes = track ? this.engine.frame(track, c, this.W, this.H, tt) : [], deco = nodes.deco || [];
      if (track && performance.now() - this.warmAt > 500) { this.warmAt = performance.now(); const w = () => this.engine.warm(track, c, this.W, this.H, tt, 2); (window.requestIdleCallback || (f => setTimeout(f, 0)))(w); }   // the next phrases are planned in idle time
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      for (const d of deco) if (d.t === 'bar' && d.role === 'ambient' || d.t === 'flash') this.deco(d);        // full-bleed layers sit behind the words
      for (const d of deco) if (!(d.t === 'bar' && d.role === 'ambient') && d.t !== 'flash') this.deco(d);
      for (const n of nodes) this.node(n, c);
      if (!nodes.length) {                                                                                  // silence breathes
        ctx.globalAlpha = 0.25 + 0.2 * Math.sin(t / 700); ctx.fillStyle = pal.dim; ctx.font = fontOf(Math.min(this.W, this.H) * 0.12, c); ctx.fillText('♪', this.W / 2, this.H / 2); ctx.globalAlpha = 1;
      }
      const live = nodes.filter(n => n.aria && n.active).map(n => n.text).join(' ');
      if (live && this.onLine) { const line = nodes.filter(n => n.aria).map(n => n.text).join(' '); if (line !== this.lastLine) { this.lastLine = line; this.onLine(line); } }
    }
    /** Two soft colour fields that drift slowly behind the words, plus a vignette: depth instead of a flat colour. Still when motion is reduced. */
    backdrop(t, c, pal) {
      const ctx = this.ctx, W = this.W, H = this.H, R = Math.max(W, H), light = L.contrast(pal.bg, '#ffffff') < 3, s = c.intensity === 0 ? 0 : t / 1000 * 0.3 * c.speed;
      const field = (x, y, r, col, a) => { const g = ctx.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, rgba(col, a)); g.addColorStop(1, rgba(col, 0)); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H); };
      field(W * (0.18 + 0.14 * Math.sin(s)), H * (0.12 + 0.12 * Math.cos(s * 0.8)), R * 0.75, pal.accent, light ? 0.16 : 0.30);
      field(W * (0.86 + 0.1 * Math.cos(s * 0.7)), H * (0.92 + 0.08 * Math.sin(s * 1.1)), R * 0.7, pal.echo, light ? 0.12 : 0.24);
      if (!light) { const v = ctx.createRadialGradient(W / 2, H / 2, R * 0.35, W / 2, H / 2, R * 0.85); v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.45)'); ctx.fillStyle = v; ctx.fillRect(0, 0, W, H); }
    }
    colour(role, fallback) { return this.palette[role] || this.palette[fallback]; }
    deco(d) {
      const ctx = this.ctx; ctx.save(); ctx.globalAlpha = Math.max(0, Math.min(1, d.a ?? 1));
      const col = this.colour(d.role, 'text');
      if (d.t === 'rule') { ctx.strokeStyle = col; ctx.lineWidth = d.w || 1; ctx.beginPath(); ctx.moveTo(d.x1, d.y1); ctx.lineTo(d.x2, d.y2); ctx.stroke(); }
      else if (d.t === 'bar') { ctx.fillStyle = this.colour(d.role, 'accent'); ctx.fillRect(d.x, d.y, d.w, d.h); }
      else if (d.t === 'frame') { ctx.strokeStyle = col; ctx.lineWidth = d.lw || 3; ctx.strokeRect(d.x, d.y, d.w, d.h); }
      else if (d.t === 'flash') { ctx.fillStyle = this.palette.accent; ctx.fillRect(0, 0, this.W, this.H); }
      else if (d.t === 'poly') { ctx.strokeStyle = this.palette.accent; ctx.lineWidth = 1; ctx.setLineDash([4, 5]); ctx.beginPath(); d.pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.stroke(); }
      else if (d.t === 'ellipse') { ctx.strokeStyle = this.palette.text; ctx.lineWidth = 1; ctx.beginPath(); ctx.ellipse(d.cx, d.cy, d.rx, d.ry, 0, 0, Math.PI * 2); ctx.stroke(); }
      else if (d.t === 'curve') { ctx.strokeStyle = this.palette.accent; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(...d.p0); ctx.quadraticCurveTo(d.p1[0], d.p1[1], d.p2[0], d.p2[1]); ctx.stroke(); }
      else if (d.t === 'text') { ctx.fillStyle = col; ctx.font = fontOf(d.px, {...cfg, weight: d.fx?.weight ?? cfg.weight}); ctx.textAlign = d.align || 'left'; if ('letterSpacing' in ctx) ctx.letterSpacing = ((d.fx?.track || 0) * d.px) + 'px'; ctx.fillText(d.t === 'text' ? d.text : '', d.x, d.y); }
      ctx.restore();
    }
    /** One word with its effects: case, tracking, weight, outline, wipe, knocked-out block, per-character motion, wave, chromatic split, curved path. */
    node(n, c) {
      const ctx = this.ctx, fx = n.fx || {}, px = Math.max(4, n.px), text = fx.upper ? n.text.toUpperCase() : n.text, weight = fx.weight ?? c.weight, pal = this.palette;
      const fill = fx.role === 'echo' ? pal.echo : n.active ? pal.active : pal.text;
      ctx.save(); ctx.globalAlpha = Math.max(0, Math.min(1, n.alpha)); ctx.font = fontOf(px, {...c, weight}); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      if ('letterSpacing' in ctx) ctx.letterSpacing = ((fx.track || 0) * px) + 'px';
      const outline = (color, width) => { ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineJoin = 'round'; };
      if (fx.curve) { this.curved(n, text, fill, c, weight); ctx.restore(); return; }
      ctx.translate(n.x + n.w / 2, n.y + n.h / 2); ctx.rotate(n.rot * Math.PI / 180); ctx.scale(n.scale, n.scale);
      if (fx.block) {                                                                                      // a solid block with the word knocked out of it
        const padX = px * 0.12, padY = px * 0.04; ctx.fillStyle = pal[fx.block] || pal.accent; ctx.fillRect(-n.w / 2 - padX, -n.h / 2 - padY, n.w + 2 * padX, n.h + 2 * padY);
        ctx.fillStyle = pal.bg; ctx.fillText(text, 0, 0);
      } else if (fx.chars) {
        const chars = L.graphemes(text), widths = chars.map(ch => ctx.measureText(ch).width), total = widths.reduce((a, b) => a + b, 0); let x = -total / 2;
        chars.forEach((ch, i) => { const f = fx.chars[i] || {}; ctx.save(); ctx.globalAlpha *= f.a ?? 1; ctx.translate(x + widths[i] / 2 + (f.dx || 0), f.dy || 0); ctx.rotate((f.r || 0) * Math.PI / 180); ctx.scale((f.sx ?? f.s ?? 1), (f.sy ?? f.s ?? 1)); ctx.fillStyle = fill; ctx.fillText(ch, 0, 0); ctx.restore(); x += widths[i]; });
      } else if (fx.wave && this.quality < 1) {
        this.waved(text, px, fill, fx.wave, n, c, weight);
      } else if (fx.chroma && this.quality < 1) {
        const light = L.contrast(pal.bg, '#ffffff') < 3, dx = fx.chroma;
        ctx.globalCompositeOperation = light ? 'multiply' : 'lighter';
        for (const [col, off] of [[pal.accent, -dx], [pal.active, 0], [pal.echo, dx]]) { ctx.fillStyle = col; ctx.globalAlpha = Math.max(0, Math.min(1, n.alpha)) * (light ? 0.9 : 0.7); ctx.fillText(text, off, 0); }
      } else if (fx.mode === 'outline') {
        outline(fill, Math.max(1.5, px * 0.035)); ctx.strokeText(text, 0, 0);
      } else if (fx.mode === 'wipe') {
        outline(pal.dim, Math.max(1.5, px * 0.03)); ctx.strokeText(text, 0, 0);
        const w = ctx.measureText(text).width; ctx.save(); ctx.beginPath(); ctx.rect(-w / 2, -px, w * (fx.p || 0), px * 2); ctx.clip(); ctx.fillStyle = n.active ? pal.active : pal.accent; ctx.fillText(text, 0, 0); ctx.restore();
        if ((fx.p || 0) >= 1) { ctx.fillStyle = pal.text; ctx.fillText(text, 0, 0); }
      } else {
        ctx.fillStyle = fill;
        if (n.active && c.intensity > 0 && this.quality < 1 && L.contrast(pal.bg, '#ffffff') >= 3) {          // the word being sung glows and turns from white to the accent
          const g = ctx.createLinearGradient(0, -px / 2, 0, px / 2); g.addColorStop(0, pal.active); g.addColorStop(1, L.mix(pal.active, pal.accent, 0.5)); ctx.fillStyle = g;
          ctx.shadowColor = pal.accent; ctx.shadowBlur = px * 0.35 * this.dpr;
        }
        ctx.fillText(text, 0, 0);
      }
      ctx.restore();
    }
    /** Vertical strips of the word shifted by a travelling sine: a liquid ripple that is cheap on a 2D canvas. */
    waved(text, px, fill, wave, n, c, weight) {
      const ctx = this.ctx, w = Math.ceil(ctx.measureText(text).width + px * 0.4), h = Math.ceil(px * 1.6);
      const off = this.wave || (this.wave = document.createElement('canvas')); off.width = w; off.height = h; const o = off.getContext('2d');
      o.font = ctx.font; o.textAlign = 'center'; o.textBaseline = 'middle'; o.fillStyle = fill; o.fillText(text, w / 2, h / 2);
      const strip = 3; for (let x = 0; x < w; x += strip) ctx.drawImage(off, x, 0, strip, h, -w / 2 + x, -h / 2 + Math.sin(x / wave.len * Math.PI * 2 + wave.phase) * wave.amp, strip, h);
    }
    /** Characters set along a quadratic Bézier ribbon, each turned to the tangent. */
    curved(n, text, fill, c, weight) {
      const ctx = this.ctx, {p0, p1, p2, u, pathLen} = n.fx.curve, pt = s => { const m = 1 - s; return [m * m * p0[0] + 2 * m * s * p1[0] + s * s * p2[0], m * m * p0[1] + 2 * m * s * p1[1] + s * s * p2[1]]; };
      const samples = 48, lens = [0]; let prev = pt(0); for (let i = 1; i <= samples; i++) { const q = pt(i / samples); lens.push(lens[i - 1] + Math.hypot(q[0] - prev[0], q[1] - prev[1])); prev = q; }
      const total = lens[samples], at = dist => { const d = Math.max(0, Math.min(total, dist)); let i = 1; while (i < samples && lens[i] < d) i++; return (i - 1 + (d - lens[i - 1]) / Math.max(1e-6, lens[i] - lens[i - 1])) / samples; };
      const chars = L.graphemes(text), widths = chars.map(ch => ctx.measureText(ch).width); let run = u * total;
      chars.forEach((ch, i) => {
        const mid = run + widths[i] / 2; run += widths[i]; if (mid < 0 || mid > total) return;
        const s = at(mid), q = pt(s), q2 = pt(Math.min(1, s + 0.01)), q1 = pt(Math.max(0, s - 0.01));
        ctx.save(); ctx.translate(q[0], q[1]); ctx.rotate(Math.atan2(q2[1] - q1[1], q2[0] - q1[0])); ctx.fillStyle = fill; ctx.fillText(ch, 0, 0); ctx.restore();
      });
    }
    start() {
      if (this.running) return;
      this.running = true;
      this.visibility = () => {
        if (document.hidden) { if (this.raf) cancelAnimationFrame(this.raf); this.raf = 0; }
        else if (this.running && this.canvas.isConnected && !this.raf) this.raf = requestAnimationFrame(this.tick);
      };
      this.tick = now => {
        this.raf = 0;
        if (!this.running || document.hidden || !this.canvas.isConnected) return;
        this.raf = requestAnimationFrame(this.tick);
        if (now - this.last < (cfg.fps === 30 || this.quality >= 2 ? 33 : 15)) return;
        this.last = now; const began = performance.now();
        this.draw(this.source.position(performance.now()));
        const spent = performance.now() - began; this.stats.frames++; this.stats.ms += spent; this.stats.worst = Math.max(this.stats.worst, spent);
        this.govern(spent);
      };
      document.addEventListener('visibilitychange', this.visibility);
      this.visibility();
    }
    /** Performance governor: when frames get expensive the stage sheds its costliest effects (strips, split, echoes), then halves the frame rate; it recovers when calm. */
    govern(spent) {
      this.ring.push(spent); if (this.ring.length < 90) return;
      const avg = this.ring.reduce((a, b) => a + b, 0) / this.ring.length; this.ring = [];
      const before = this.quality;
      if (avg > 9 && this.quality < 2) { this.quality++; this.calm = 0; } else if (avg < 3.5 && this.quality > 0 && ++this.calm >= 4) { this.quality--; this.calm = 0; }
      if (avg <= 9) this.calm = avg < 3.5 ? this.calm : 0;
      if (this.quality !== before) this.onQuality?.(this.quality);
    }
    stop() { this.running = false; if (this.raf) cancelAnimationFrame(this.raf); this.raf = 0; if (this.visibility) document.removeEventListener('visibilitychange', this.visibility); this.visibility = null; }
  }

  // ---------- source: live lyric from the PC, or the demo song ----------
  function demoSource() {
    const clock = new L.PlaybackClock(), cache = {};
    clock.set({positionMs: 0, rate: 1, playing: true}, performance.now());
    return {demo: true, clock, position: now => clock.position(now) % 36000,
      track: c => cache[c.estimate] || (cache[c.estimate] = L.buildTrack(L.DEMO_LINES, {trackId: 'demo', durationMs: 36000, estimate: c.estimate})),
      restart: () => clock.set({positionMs: 0, rate: 1, playing: true}, performance.now())};
  }
  function liveSource(getData) {
    const clock = new L.PlaybackClock({snapMs: 900, blendMs: 700}), cache = {}; let seen = null;
    return {demo: false, clock,
      // each PC answer re-anchors the clock (a small drift is absorbed over 0.7 s, a seek or a pause snaps); in between, the clock runs on its own
      position: now => {
        const d = getData();
        if (d && d !== seen && Number.isFinite(d.position)) {
          seen = d; const rate = d.rate || 1, playing = !!d.playing && d.advancing !== false, late = playing && d._at ? Math.max(0, Date.now() - d._at) * rate : 0;
          clock.set({positionMs: d.position * 1000 + late, rate, playing}, now);
        }
        return clock.position(now);
      },
      track: c => {
        const d = getData(); if (!d?.lines?.length) return null;
        const key = d.track_key + c.estimate;
        return cache.key === key ? cache.track : (cache.key = key, cache.track = L.buildTrack(d.lines, {trackId: d.track_key || 'live', durationMs: (d.duration || 0) * 1000, estimate: c.estimate}));
      }};
  }

  // ---------- Motion Studio ----------
  let dialog = null, stage = null, widgetNote = null;
  const setWidgetStatus = text => { if (widgetNote) widgetNote.textContent = text; lastWidgetStatus = text; };
  let lastWidgetStatus = '';
  function control(parent, label, node) { const row = el('label', 'ms-row'); row.append(el('span', '', label), node); parent.append(row); return node; }
  function select(options, value, onChange) { const s = el('select'); for (const [v, t] of options) { const o = el('option', '', t); o.value = String(v); s.append(o); } s.value = String(value); s.addEventListener('change', () => onChange(s.value)); return s; }
  function checkbox(value, onChange) { const c = el('input'); c.type = 'checkbox'; c.checked = value; c.addEventListener('change', () => onChange(c.checked)); return c; }

  function open({getData, onClose, live: liveMode = false} = {}) {
    if (dialog) return;
    const live = getData && getData()?.lines?.length ? liveSource(getData) : demoSource();
    dialog = el('dialog', 'motion-studio'); dialog.setAttribute('aria-labelledby', 'ms-title');
    const head = el('header', 'sheet-heading'), title = el('h2', '', 'Motion Studio'); title.id = 'ms-title';
    const close = el('button', '', '×'); close.type = 'button'; close.setAttribute('aria-label', 'Cerrar Motion Studio');
    head.append(title, close);
    const canvas = el('canvas', 'ms-canvas'); canvas.setAttribute('aria-hidden', 'true');
    const sr = el('div', 'ms-sr'); sr.setAttribute('role', 'log'); sr.setAttribute('aria-live', 'polite');                    // the lyric as plain text, once per line; echoes and fragments are never read
    const note = el('p', 'hint', live.demo ? 'Letra de demostración (original). Abre una canción con letra sincronizada para verla aquí.' : (getData()?.source_id === 'PHONE_LOCAL' ? 'Letra de la música del teléfono.' : 'Letra en vivo de tu PC.'));
    const panel = el('div', 'ms-panel');
    const group = (title, description) => { const section = el('section', 'ms-group'); section.append(el('h3', 'ms-group-title', title)); if (description) section.append(el('p', 'hint ms-group-description', description)); panel.append(section); return section; };
    const composition = group('Composición', 'Elige cómo se organiza cada frase.');
    stage = new Stage(canvas, live); stage.onLine = text => { sr.textContent = text; };
    const qualityNote = el('p', 'hint ms-quality'); qualityNote.textContent = 'Calidad automática: alta.'; stage.onQuality = q => { qualityNote.textContent = 'Calidad automática: ' + (q === 0 ? 'alta.' : q === 1 ? 'media (sin ondas ni separación de color ni ecos).' : 'ahorro (30 fps).'); };
    const apply = (key, value) => { cfg = {...cfg, [key]: value}; save(); };
    const describe = () => { blurb.textContent = cfg.style === 'adaptive' ? 'El director elige el estilo frase a frase según su longitud, su duración y su puntuación.' : L.STYLES[cfg.style]?.blurb || ''; };
    const blurb = el('p', 'hint ms-blurb');
    const styleSelect = control(composition, 'Estilo', select([['adaptive', 'Adaptativo (director)'], ...Object.entries(L.STYLES).map(([id, s]) => [id, s.label])], cfg.style, v => { apply('style', v); describe(); }));
    composition.append(blurb); describe();
    // quick switch: the button, or a tap on the canvas, moves to the next style (adaptive → each style → adaptive)
    const order = ['adaptive', ...Object.keys(L.STYLES)];
    const next = () => { const to = order[(order.indexOf(cfg.style) + 1) % order.length]; apply('style', to); styleSelect.value = to; describe(); sr.textContent = 'Estilo: ' + (to === 'adaptive' ? 'Adaptativo' : L.STYLES[to].label); };
    const nextButton = el('button', 'ms-next', 'Siguiente estilo'); nextButton.type = 'button'; nextButton.addEventListener('click', next);
    canvas.addEventListener('click', next); canvas.setAttribute('title', 'Toca para cambiar de estilo');
    composition.append(nextButton);
    widgetNote = el('p', 'hint ms-widget'); widgetNote.setAttribute('role', 'status'); widgetNote.textContent = lastWidgetStatus || 'Widget: el estilo se aplica solo al widget «Axx · Letra» al elegirlo.'; panel.append(widgetNote);
    const appearance = group('Estilo visual', 'Personaliza color, tipografía y espacio.');
    control(appearance, 'Paleta', select(Object.keys(L.PALETTES).map(id => [id, id.replace('-', ' ')]), cfg.palette, v => apply('palette', v)));
    control(appearance, 'Densidad', select([['compact', 'Compacta'], ['balanced', 'Equilibrada'], ['loose', 'Aireada']], cfg.density, v => apply('density', v)));
    control(appearance, 'Tipografía', select([['system', 'Sistema'], ['serif', 'Serif editorial'], ['mono', 'Monoespaciada']], cfg.font, v => apply('font', v)));
    const weight = control(appearance, 'Peso', el('input')); weight.type = 'range'; weight.min = 300; weight.max = 900; weight.step = 100; weight.value = cfg.weight; weight.addEventListener('input', () => apply('weight', Number(weight.value)));
    const motion = group('Movimiento', 'Ajusta el ritmo y la intensidad.');
    const intensity = control(motion, 'Intensidad de movimiento', el('input')); intensity.type = 'range'; intensity.min = 0; intensity.max = 100; intensity.value = cfg.intensity; intensity.addEventListener('input', () => apply('intensity', Number(intensity.value)));
    const speed = control(motion, 'Velocidad de transición', el('input')); speed.type = 'range'; speed.min = 0.5; speed.max = 2; speed.step = 0.1; speed.value = cfg.speed; speed.addEventListener('input', () => apply('speed', Number(speed.value)));
    control(motion, 'Rotaciones de palabras', checkbox(cfg.rotation, v => apply('rotation', v)));
    control(motion, 'Ecos', checkbox(cfg.echoes, v => apply('echoes', v)));
    control(motion, 'Reducir movimiento', select([['auto', 'Como el sistema'], ['true', 'Siempre'], ['false', 'Nunca']], String(cfg.reduced), v => apply('reduced', v === 'auto' ? 'auto' : v === 'true')));
    control(motion, 'Fotogramas', select([[60, '60 fps'], [30, '30 fps (ahorro)']], cfg.fps, v => apply('fps', Number(v))));
    const timing = group('Sincronización', 'El tiempo por palabra puede ser estimado.');
    const offsetInput = control(timing, 'Compensación de tiempo (ms)', el('input')); offsetInput.type = 'range'; offsetInput.min = -500; offsetInput.max = 500; offsetInput.step = 25; offsetInput.value = cfg.offset; offsetInput.setAttribute('aria-valuetext', cfg.offset + ' milisegundos'); offsetInput.addEventListener('input', () => { apply('offset', Number(offsetInput.value)); offsetInput.setAttribute('aria-valuetext', offsetInput.value + ' milisegundos'); });
    control(timing, 'Estimar el tiempo de cada palabra', checkbox(cfg.estimate, v => apply('estimate', v)));
    const reset = el('button', '', 'Restablecer'); reset.type = 'button'; reset.addEventListener('click', () => { cfg = {...L.DEFAULTS}; save(); rebuild(); });
    const restart = live.demo ? (() => { const b = el('button', '', 'Reiniciar demostración'); b.type = 'button'; b.addEventListener('click', () => live.restart()); return b; })() : null;
    // presets: saved locally, exported as JSON and imported through the same schema check
    const presets = read(PRESETS, {}), presetBox = el('div', 'ms-presets'), presetSelect = select([['', 'Presets guardados…'], ...Object.keys(presets).map(n => [n, n])], '', () => {});
    const presetName = el('input'); presetName.placeholder = 'Nombre del preset'; presetName.maxLength = 40; presetName.setAttribute('aria-label', 'Nombre del preset');
    const textarea = el('textarea'); textarea.rows = 4; textarea.setAttribute('aria-label', 'JSON del preset'); textarea.placeholder = 'Pega aquí un preset para importarlo';
    const msg = el('p', 'hint'); msg.setAttribute('role', 'status');
    const button = (text, fn) => { const b = el('button', '', text); b.type = 'button'; b.addEventListener('click', fn); return b; };
    function rebuild() { dialog.remove(); dialog = null; stage.stop(); open({getData, onClose, live: liveMode}); }
    presetBox.append(presetSelect, presetName,
      button('Guardar', () => { const name = presetName.value.trim(); if (!name) { msg.textContent = 'Escribe un nombre.'; return; } presets[name] = cfg; write(PRESETS, presets); msg.textContent = `Guardado «${name}».`; presetSelect.append(Object.assign(el('option', '', name), {value: name})); }),
      button('Cargar', () => { const p = presets[presetSelect.value]; if (!p) return; try { cfg = L.validatePreset(p); save(); rebuild(); } catch (e) { msg.textContent = e.message; } }),
      button('Duplicar', () => { const src = presets[presetSelect.value]; if (!src) return; let n = `${presetSelect.value} copia`; while (presets[n]) n += '+'; presets[n] = src; write(PRESETS, presets); msg.textContent = `Duplicado como «${n}».`; }),
      button('Borrar', () => { if (!presets[presetSelect.value]) return; delete presets[presetSelect.value]; write(PRESETS, presets); rebuild(); }),
      button('Exportar', () => { textarea.value = JSON.stringify(cfg, null, 1); msg.textContent = 'Copia este JSON para compartirlo.'; }),
      button('Importar', () => { try { cfg = L.validatePreset(JSON.parse(textarea.value)); save(); msg.textContent = 'Preset importado.'; rebuild(); } catch (e) { msg.textContent = e instanceof SyntaxError ? 'El JSON no es válido.' : e.message; } }),
      textarea, msg);
    panel.append(el('div', 'ms-actions'));
    const savedLooks = group('Estilos guardados', 'Guarda o comparte tu configuración.'); savedLooks.append(presetBox);
    panel.querySelector('.ms-actions').append(reset, ...(restart ? [restart] : []));
    if (liveMode) {                                                                                   // live mode: the lyric fills the screen, the settings fold away
      dialog.classList.add('ms-live'); const more = el('details', 'ms-more'); more.append(el('summary', '', 'Ajustes de la letra animada'), note, qualityNote, panel);
      dialog.append(head, canvas, sr, more);
    } else dialog.append(head, canvas, sr, note, qualityNote, panel);
    document.body.append(dialog);
    const shut = () => { stage?.stop(); stage = null; widgetNote = null; dialog?.close(); dialog?.remove(); dialog = null; onClose?.(); };
    close.addEventListener('click', shut); dialog.addEventListener('cancel', event => { event.preventDefault(); shut(); });
    dialog.showModal(); stage.start(); window.dispatchEvent(new Event('axxLyricLook'));   // opening the studio re-sends the saved look, so the widget and the app agree
    window.AxxLyricStudio.stage = stage;
  }

  /** The widget poster for a lyric (`data` is the /v1/lyrics answer): the same engine, the saved look, a 320×190 box. Null when there is no synchronized lyric. */
  function snapshot(data) {
    if (!data?.lines?.length) return null;
    const c = {...cfg}, track = L.buildTrack(data.lines, {trackId: data.track_key || 'live', durationMs: (data.duration || 0) * 1000, estimate: c.estimate});
    return L.snapshot(track, c, 320, 190, measure);
  }
  window.AxxLyricStudio = {isOpen: () => !!dialog, setWidgetStatus, snapshot, open, get config() { return {...cfg}; }, stage: null, Stage};
})();
