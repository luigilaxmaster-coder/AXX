/* Act avatars drawn with AXX's own avatar renderer (SoftwareRenderer: 3D mesh on the CPU, Canvas 2D).
 * One hidden renderer makes cached still portraits; one live renderer animates the Act that is working or being
 * edited. Never one renderer per card, and the global avatar (Axx.app.renderer and its settings) is never touched. */
(function (Axx) {
  'use strict';
  if (!Axx?.SoftwareRenderer || !Axx.FORMS || !Axx.PALETTES || !Axx.MOTION_PROFILES) return;

  // Act materials -> AXX finishes; materials without a finish of their own get a studio tweak.
  const FINISH = {obsidian: 'obsidian', optical_glass: 'opticalglass', iridescent_pearl: 'prism', brushed_titanium: 'obsidian',
    velvet_matte: 'smoke', bioluminescent_gel: 'prism'};
  const MATERIAL_STUDIO = {brushed_titanium: {roughness: .3, exposure: 1.12}, velvet_matte: {roughness: .42, exposure: .92},
    bioluminescent_gel: {roughness: .03, exposure: 1.45}};
  const MATERIAL_LABEL = {obsidian: 'Obsidiana', optical_glass: 'Cristal óptico', iridescent_pearl: 'Perla iridiscente',
    brushed_titanium: 'Titanio cepillado', velvet_matte: 'Terciopelo mate', bioluminescent_gel: 'Gel bioluminiscente'};
  const GESTURES = {ripple: 'Onda', nod: 'Asentir', sway: 'Balanceo', stretch: 'Estirar', orbit: 'Órbita', gather: 'Recoger'};
  // Act/run states -> AXX motion states (keys of Axx.MOTION_PROFILES) and the reaction slot each one uses.
  const MOTION = {idle: 'idle', planning: 'thinking', thinking: 'thinking', working: 'processing', awaiting_approval: 'approval',
    paused: 'paused', blocked: 'error', completed: 'success', failed: 'error', disabled: 'offline', speaking: 'speaking'};
  const REACTION = {planning: 'thinking', thinking: 'thinking', working: 'working', awaiting_approval: 'approval',
    completed: 'completed', failed: 'error', blocked: 'error'};
  const tick = cb => (document.hidden ? setTimeout(cb, 0) : requestAnimationFrame(cb));
  // Each portrait holds the page about 0.2 s: while he talks or waits for an answer they wait their turn (15 s at most, counted from the request).
  const answering = () => { const live = Axx.freefallLive; return !!Axx.companion?.pending || ['starting', 'speaking'].includes(Axx.symbiosis?.reader?.state) || !!live?.active && (live.ownerSpeaking || ['understanding', 'acting', 'speaking', 'verifying'].includes(live.state)); };
  const quiet = (cb, until) => (answering() && performance.now() < until ? setTimeout(quiet, 300, cb, until) : tick(cb));
  const userSettings = () => ({...Axx.DEFAULT_SETTINGS, ...(Axx.app?.store?.data?.settings || {})});
  const reduced = look => !!look?.reduce_motion || !!userSettings().reducedMotion || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const int = (v, max) => Math.min(max, Math.max(0, Number.parseInt(v, 10) || 0));

  function normal(look = {}) {
    return {form_id: int(look.form_id, Axx.FORMS.length - 1), palette_id: int(look.palette_id, Axx.PALETTES.length - 1),
      material_preset: FINISH[look.material_preset] ? look.material_preset : 'obsidian', studio: look.studio || {},
      scale: Number(look.scale) || 1, animation_intensity: look.animation_intensity, reactions: look.reactions || {},
      reduce_motion: !!look.reduce_motion};
  }
  // zoom frames the form for its box: portraits and small presence boxes need it larger than the main avatar does.
  function settingsFor(look, still, zoom = 1) {
    return {...userSettings(), form: look.form_id, palette: look.palette_id, keepForm: true, actionMorph: false,
      scale: zoom * Math.min(1.3, Math.max(.6, look.scale)), reducedMotion: still || reduced(look), staticMode: !!still};
  }
  function studioFor(look) {
    const s = look.studio, out = {...MATERIAL_STUDIO[look.material_preset], living: true, autoRotate: false};
    if (Number.isFinite(s.exposure)) out.exposure = s.exposure;
    if (Number.isFinite(s.roughness)) out.roughness = s.roughness;
    if (Number.isFinite(s.light_angle)) out.lightAngle = s.light_angle * Math.PI / 180;
    if (Number.isFinite(s.fluidity)) out.fluidity = s.fluidity;
    if (Number.isFinite(look.animation_intensity)) out.intensity = .2 + Math.min(2, Math.max(0, look.animation_intensity)) * .75;
    return out;
  }
  function apply(r, look, still, zoom) {
    r.configure(settingsFor(look, still, zoom)); r.setFinish(FINISH[look.material_preset]); r.setStudio(studioFor(look));
    r.setForm(look.form_id, true); r.resetCamera();
  }
  function makeRenderer(canvas, look, still) {
    const mode = document.body.dataset.renderMode;  // the constructor writes the global render mode; keep the app's value
    const r = new Axx.SoftwareRenderer(canvas, settingsFor(look, still));
    if (mode === undefined) delete document.body.dataset.renderMode; else document.body.dataset.renderMode = mode;
    r.onError = () => {}; r.ownStage = true;
    return r;
  }
  const keyOf = (look, size) => [look.form_id, look.palette_id, look.material_preset, JSON.stringify(look.studio), look.scale, size].join('|');

  // ---- Still portraits: one hidden renderer, sequential queue, cached PNG per look and size ----
  const cache = new Map();
  let shot = null, queue = Promise.resolve();
  // Forms differ a lot in width and height: crop to what was drawn so none is cut and all read at the same size.
  function framed(canvas) {
    const {width: w, height: h} = canvas, px = canvas.getContext('2d').getImageData(0, 0, w, h).data;
    let left = w, top = h, right = -1, bottom = -1;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (px[(y * w + x) * 4 + 3] > 12) {
      if (x < left) left = x; if (x > right) right = x; if (y < top) top = y; bottom = y;
    }
    if (right < left) return canvas.toDataURL('image/png');
    const side = Math.max(right - left + 1, bottom - top + 1) * 1.1, out = document.createElement('canvas');
    out.width = out.height = w;
    out.getContext('2d').drawImage(canvas, (left + right + 1 - side) / 2, (top + bottom + 1 - side) / 2, side, side, 0, 0, w, w);
    return out.toDataURL('image/png');
  }
  function portrait(rawLook, size = 128) {
    const look = normal(rawLook), key = keyOf(look, size);
    if (!cache.has(key)) {
      const until = performance.now() + 15000;
      const job = queue.then(() => new Promise(resolve => quiet(() => {
        try {
          const r = stillRenderer(look, size); apply(r, look, true, 1); r.resize();
          r.draw(0);
          resolve(framed(r.canvas));
        } catch { resolve(null); }  // renderer unavailable: callers keep their SVG fallback
      }, until)));
      queue = job; cache.set(key, job);
      if (cache.size > 400) cache.delete(cache.keys().next().value);
    }
    return cache.get(key);
  }
  // The same form drawn from `count` angles of one full turn, on transparent PNG (video work in a Space).
  function turn(rawLook, size, index, count) {
    const look = normal(rawLook), r = stillRenderer(look, size);
    apply(r, look, true, 1); r.resize(); r.angle = [-.18, .08 + 2 * Math.PI * index / count];
    r.draw(0);
    return r.canvas.toDataURL('image/png');
  }
  // AXX's native input indicator (windows_input) draws the renderer's shading LUT around the real cursor. While an Act
  // controls the mouse it lends its own palette/finish here; the key changes with the look so the table is re-sent.
  function material(rawLook) {
    const look = normal(rawLook);
    try {
      const r = stillRenderer(look, shot?.size || 128); apply(r, look, true, 1.7);
      const table = r.materialTable();
      return table ? {table, key: ('act:' + r.lutKey).slice(0, 300)} : null;
    } catch { return null; }  // renderer unavailable: the indicator keeps AXX's own material
  }
  // The single hidden still renderer (portraits and indicator material); recreated only when the size changes.
  function stillRenderer(look, size) {
    if (!shot || shot.size !== size) {
      shot?.renderer.observer?.disconnect();
      shot?.stage.remove();
      const stage = Object.assign(document.createElement('div'), {className: 'axx-act-avatar-stage'});
      stage.setAttribute('aria-hidden', 'true');
      stage.style.cssText = `position:fixed;left:${-4 * size}px;top:0;width:${size}px;height:${size}px;pointer-events:none;opacity:0;contain:strict`;
      const canvas = document.createElement('canvas'); canvas.style.cssText = 'width:100%;height:100%;display:block';
      stage.append(canvas); document.body.append(stage);
      shot = {size, stage, renderer: makeRenderer(canvas, look, true)};
      shot.renderer.droplets = shot.renderer.tendril = () => {};  // a portrait is the form itself, without loose drops
    }
    return shot.renderer;
  }
  // Fill an <img> with the real portrait; the existing src (SVG fallback) stays if rendering is unavailable.
  function paint(img, look, size) {
    const token = keyOf(normal(look), size); img.dataset.avatarKey = token;
    void portrait(look, size).then(url => { if (url && img.dataset.avatarKey === token) { img.src = url; img.dataset.real = 'true'; } });
    return img;
  }

  // One <img> per place, reused across repaints so a portrait never flashes. null when the Act has no look yet.
  const faces = new Map();
  function face(act, spot, size, className) {
    if (!act?.appearance) return null;
    const key = [spot, act.agent_id, size].join('|'), wanted = JSON.stringify(act.appearance);
    let img = faces.get(key);
    if (!img) {
      img = Object.assign(document.createElement('img'), {className, alt: '', width: size, height: size, draggable: false});
      img.style.visibility = 'hidden'; img.onload = () => { img.style.visibility = ''; };  // no empty frame while the form renders
      faces.set(key, img); if (faces.size > 300) faces.delete(faces.keys().next().value);
    }
    if (img.dataset.look !== wanted) {
      img.dataset.look = wanted;
      void portrait(act.appearance, size * 2).then(url => {
        const src = url || act.thumbnail?.svg && 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(act.thumbnail.svg);
        if (src && img.dataset.look === wanted) img.src = src;
      });
    }
    return img;
  }
  const tint = act => Axx.PALETTES[act?.appearance?.palette_id]?.colors?.[0] || '';

  // ---- Live: a single animated renderer that moves to whichever host shows the working/edited Act ----
  const live = {renderer: null, canvas: null, host: null, key: '', look: null, state: ''};
  // A panel can hide its connected subtree without removing the canvas. Stop
  // rendering while hidden, retaining the host/state so reopening resumes it.
  const visibilityObserver = new MutationObserver(syncVisibility);
  function observeVisibility() {
    visibilityObserver.disconnect();
    for (let node = live.host; node; node = node.parentElement)
      visibilityObserver.observe(node, {attributes: true, attributeFilter: ['hidden', 'class', 'style'], childList: true});
  }
  function syncVisibility() {
    const r = live.renderer;
    if (!r || !live.host) return;
    if (!live.canvas.isConnected) { hide(); return; }
    const visible = !document.hidden && !Axx.performance?.getProfile().pauseRender && live.canvas.getClientRects().length > 0
      && getComputedStyle(live.canvas).visibility !== 'hidden';
    if (!visible) { r.stop(); r.hidden = true; }
    else if (r.hidden || !r.frameHandle) { r.setHidden(false); r.startLoop(); }
  }
  document.addEventListener('visibilitychange', syncVisibility);
  Axx.performance?.subscribe?.((current, previous) => {
    if (current.pauseRender !== previous.pauseRender) syncVisibility();
  });
  function show(host, rawLook, state = 'working', zoom = 1) {
    if (!host) return;
    const look = normal(rawLook), key = keyOf(look, zoom);
    if (!live.canvas) {
      live.canvas = Object.assign(document.createElement('canvas'), {className: 'axx-act-live'});
      live.canvas.setAttribute('role', 'img');
    }
    if (live.canvas.parentElement !== host) host.append(live.canvas);
    live.host = host;
    if (!live.renderer) {
      live.renderer = makeRenderer(live.canvas, look, false);
      live.renderer.onFrame = syncVisibility;
    }
    const changed = live.key !== key;
    if (changed) { apply(live.renderer, look, false, zoom); live.key = key; }
    const sameState = !changed && live.state === state;
    live.look = look;
    live.canvas.setAttribute('aria-label', Axx.FORMS[look.form_id].name + ' · ' + Axx.PALETTES[look.palette_id].name);
    if (!sameState) setState(state);  // a repaint of the same Act must not replay its gesture
    observeVisibility(); syncVisibility();
  }
  function setState(state) {
    const r = live.renderer; if (!r) return;
    live.state = state;
    r.setState(MOTION[state] || 'processing', state === 'working' ? .85 : .45);
    const gesture = live.look?.reactions?.[REACTION[state]];
    if (GESTURES[gesture]) r.performGesture20(gesture);
  }
  function hide(host) {
    if (!live.renderer || (host && live.host !== host)) return;
    visibilityObserver.disconnect();
    live.renderer.stop(); live.canvas.remove(); live.host = null; live.renderer.hidden = true;
  }
  // Drag to turn the live preview, like the main avatar.
  function rotatable(host) {
    let last = null;
    host.addEventListener('pointerdown', e => { if (live.host !== host) return; last = [e.clientX, e.clientY]; host.setPointerCapture(e.pointerId); });
    host.addEventListener('pointermove', e => { if (!last || live.host !== host) return;
      live.renderer.rotate((e.clientX - last[0]) * .012, (e.clientY - last[1]) * .012); last = [e.clientX, e.clientY]; });
    host.addEventListener('pointerup', () => { last = null; });
    return host;
  }

  Axx.actAvatar = {portrait, turn, paint, face, tint, show, hide, setState, rotatable, normal, material, FINISH, MATERIAL_LABEL, GESTURES, MOTION,
    get liveHost() { return live.host; }};
})(window.Axx);
