/* AXX Dive: the visible desktop mode of the existing AXX LIVE layer.
 *
 * Dive is not a second engine. Entering it starts (or reuses) the AXX LIVE session owned by
 * freefall-live.js, shows what that session perceives and does, and hands the work to the
 * existing Spaces, Magic Pen and Chat surfaces. Capture still needs the screen consent the
 * backend enforces; Escape interrupts the running action and leaves Dive. The LIVE profile's
 * features.dive switch decides whether Dive is offered.
 */
(function (A) {
  'use strict';
  if (!A || A.dive) return;
  const doc = document;
  const S = {open: false, hud: null, view: null, timer: 0, epoch: 0, session: null, error: '', enabled: null, busy: false, entering: false};
  const POLL_MS = 1500;
  // Sound cue contract of the central engine (axx-resonance.js): a no-op when no engine listens.
  const cue = event => { try { globalThis.dispatchEvent?.(new CustomEvent('axx-sound-cue', {detail: {event}})); } catch {} };

  const el = (tag, props = {}, ...kids) => {
    const node = doc.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value == null || value === false) continue;
      if (key === 'text') node.textContent = value;
      else if (key === 'class') node.className = value;
      else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : String(value));
    }
    for (const kid of kids.flat()) if (kid != null) node.append(kid.nodeType ? kid : doc.createTextNode(String(kid)));
    return node;
  };
  const live = () => A.freefallLive || null;
  const request = (method, path, body) => A.backendRequest(method, path, body);
  const ago = at => {
    const seconds = typeof at === 'number' && at > 0 ? Math.max(0, Math.round(Date.now() / 1000 - (at > 1e12 ? at / 1000 : at))) : null;
    return seconds == null ? 'sin datos' : seconds < 2 ? 'ahora' : 'hace ' + seconds + ' s';
  };

  function ensureCss() {
    if (doc.querySelector('link[href="scripts/live/dive.css"]')) return;
    doc.head?.append(el('link', {rel: 'stylesheet', href: 'scripts/live/dive.css'}));
  }

  async function readEnabled() {
    try {
      const response = await live()?.profile?.();
      const profile = response?.profile || response || {};
      S.enabled = (profile.features || {}).dive !== false;
    } catch { S.enabled = null; }
    return S.enabled;
  }

  async function setEnabled(value) {
    S.busy = true; render();
    try {
      await live().saveProfile({features: {dive: value === true}}, value ? 'owner_enable_dive' : 'owner_disable_dive');
      S.enabled = value === true; S.error = '';
      if (!S.enabled && S.open) exit('disabled');
    } catch (error) {
      S.error = 'No se pudo cambiar Dive en el perfil LIVE: ' + (error?.message || error);
    } finally { S.busy = false; render(); }
  }

  async function enter() {
    if (S.open || S.entering || A.designLabPreview) return;
    const engine = live();
    if (!engine) { S.error = 'AXX LIVE no está disponible en esta ventana.'; render(); return; }
    S.entering = true;
    try {
      if (await readEnabled() === false) { S.error = 'Dive está desactivado en el perfil LIVE.'; return; }
      ensureCss();
      S.open = true; S.error = ''; const epoch = ++S.epoch;
      ensureHud(); render();
      if (!engine.active) await engine.start({source: 'dive'});
      if (epoch !== S.epoch) return;
      doc.documentElement.classList.add('axx-dive-active');
      cue('dive-in');
      poll(epoch);
    } catch (error) {
      S.error = 'No se pudo entrar en Dive: ' + (error?.message || error);
    } finally { S.entering = false; render(); }
  }

  function exit(reason = 'user_exit') {
    if (!S.open) return;
    S.open = false; ++S.epoch;
    clearTimeout(S.timer); S.timer = 0;
    // Leaving Dive stops what LIVE is doing right now; the conversation itself stays open.
    if (reason !== 'disabled') { try { live()?.interrupt?.(); } catch {} }
    doc.documentElement.classList.remove('axx-dive-active');
    cue('dive-out');
    if (S.hud) S.hud.hidden = true;
    render();
  }

  // Poll only while Dive is open and visible: one status read every 1.5 s, no capture.
  function poll(epoch) {
    clearTimeout(S.timer);
    if (!S.open || epoch !== S.epoch) return;
    S.timer = setTimeout(async () => {
      if (!S.open || epoch !== S.epoch) return;
      if (doc.visibilityState !== 'hidden') await refresh(epoch);
      poll(epoch);
    }, POLL_MS);
  }

  async function refresh(epoch = S.epoch) {
    const sid = live()?.sessionId;
    if (!sid) { S.session = null; renderHud(); return; }
    try {
      const result = await request('GET', '/axx-api/live/status?live_session_id=' + encodeURIComponent(sid));
      if (epoch !== S.epoch) return;
      S.session = result?.session || null; S.error = '';
    } catch (error) {
      if (epoch === S.epoch) S.error = 'Sin estado de LIVE: ' + (error?.message || error);
    }
    renderHud();
  }

  async function shareWindow() {
    const sid = live()?.sessionId;
    if (!sid) return;
    try {
      const shared = await request('POST', '/axx-api/live/session/share', {live_session_id: sid, enabled: true});
      if (!shared?.ok) { S.error = 'Compartir la ventana requiere tu consentimiento en Ajustes > Visión.'; renderHud(); return; }
      await request('POST', '/axx-api/live/perceive', {live_session_id: sid, mode: 'interaction', capture: true});
      await refresh();
    } catch (error) { S.error = String(error?.message || error).slice(0, 200); renderHud(); }
  }

  // Magic Pen already listens for verified LIVE pointing; a target that is still inside its own
  // expiry window is re-delivered once Magic Pen has captured the screen. Nothing is synthesised.
  function carryPointing(target) {
    if (!target || !Number.isFinite(target.expires_at_ms) || target.expires_at_ms <= Date.now()) return false;
    const tick = () => {
      const pen = A.magicPen;
      if (!pen?.isOpen?.() || target.expires_at_ms <= Date.now()) return;
      if (pen.state === 'selecting') {
        globalThis.dispatchEvent?.(new CustomEvent('axx-magic-pen-point', {detail: {...target, source: 'dive_hand_off'}}));
        return;
      }
      setTimeout(tick, 200);
    };
    setTimeout(tick, 200);
    return true;
  }

  // Hand-offs open the existing owners with the same LIVE conversation; nothing runs by itself.
  // Dive leaves first so its HUD is gone before the destination captures the screen.
  function handOff(target) {
    const engine = live();
    const conversation = engine?._state?.conversationId || null;
    const pointing = engine?.metrics?.lastPointing || null;
    exit('hand_off');
    if (target === 'spaces') A.spacesStudio?.open?.();
    else if (target === 'magic-pen') { A.magicPen?.open?.(); carryPointing(pointing); }
    else if (target === 'chat') {
      if (conversation) void A.chatWorkspace?.select?.(conversation);
      A.companion?.openFeature?.('chat');
    }
  }

  function ensureHud() {
    if (S.hud) { S.hud.hidden = false; return S.hud; }
    S.hud = el('aside', {id: 'axx-dive-hud', class: 'axx-dive-hud', role: 'region', 'aria-label': 'Dive', 'aria-live': 'polite'});
    doc.body.append(S.hud);
    return S.hud;
  }

  function fact(label, value) {
    return el('div', {class: 'dive-fact'}, el('span', {class: 'dive-fact-label', text: label}), el('span', {class: 'dive-fact-value', text: value}));
  }

  function renderHud() {
    if (!S.hud) return;
    S.hud.hidden = !S.open;
    if (!S.open) { S.hud.replaceChildren(); return; }
    const engine = live() || {}, session = S.session || {}, perception = session.perception || {};
    const target = session.target || {}, control = session.control || {}, metrics = engine.metrics || {};
    const pointing = metrics.lastPointing;
    const plans = Array.isArray(engine.plans) ? engine.plans : [], receipts = Array.isArray(engine.receipts) ? engine.receipts : [];
    const lastPlan = plans[plans.length - 1], lastReceipt = receipts[receipts.length - 1];
    const windowName = target.title || target.name || target.process || target.app || '';
    S.hud.replaceChildren(
      el('div', {class: 'dive-head'},
        el('span', {class: 'dive-dot', 'data-state': engine.state || 'idle', 'aria-hidden': 'true'}),
        el('strong', {text: 'Dive'}), el('span', {class: 'dive-state', text: engine.label || 'En espera'}),
        el('button', {type: 'button', class: 'dive-exit', 'aria-label': 'Salir de Dive (Escape)', onclick: () => exit()}, 'Salir')),
      el('div', {class: 'dive-facts'},
        fact('Ventana', windowName || 'Sin ventana identificada'),
        fact('Percepción', session.screen_shared ? (perception.mode || 'reposo') + ' · ' + ago(perception.last_at) : 'Sin compartir'),
        fact('Señalado', pointing ? String(pointing.label || pointing.selector || pointing.status || 'objetivo').slice(0, 60) : 'Ninguno'),
        fact('Control', control.state || 'humano'),
        fact('Acción', lastReceipt ? String(lastReceipt.summary || lastReceipt.command_id || lastReceipt.state || 'registrada').slice(0, 80)
          : lastPlan ? String(lastPlan.summary || lastPlan.intent || 'plan en curso').slice(0, 80) : 'Ninguna')),
      S.error ? el('p', {class: 'dive-error', role: 'alert', text: S.error}) : null,
      el('div', {class: 'dive-actions'},
        session.screen_shared ? null : el('button', {type: 'button', onclick: () => void shareWindow()}, 'Compartir ventana'),
        el('button', {type: 'button', onclick: () => handOff('spaces')}, 'Llevar a Spaces'),
        el('button', {type: 'button', onclick: () => handOff('magic-pen')}, 'Señalar con Magic Pen'),
        el('button', {type: 'button', onclick: () => handOff('chat')}, 'Seguir en Chat')));
  }

  function render() {
    // Other surfaces (the Notch chip) follow Dive's open/enabled state; announced only on change.
    const announced = S.open + '|' + S.enabled;
    if (announced !== S.announced) {
      S.announced = announced;
      try { globalThis.dispatchEvent?.(new CustomEvent('axx-dive-state', {detail: {open: S.open, enabled: S.enabled}})); } catch {}
    }
    renderHud();
    if (!S.view) return;
    const status = S.view.querySelector('.dive-view-status'), toggle = S.view.querySelector('.dive-view-toggle'), go = S.view.querySelector('.dive-view-enter');
    if (status) status.textContent = S.error || (S.enabled === false ? 'Desactivado en el perfil LIVE.' : S.open ? 'Dive activo.' : 'Listo para entrar.');
    if (toggle) { toggle.textContent = S.enabled === false ? 'Activar Dive' : 'Desactivar Dive'; toggle.disabled = S.busy; }
    if (go) { go.disabled = S.busy || S.entering || S.enabled === false; go.textContent = S.open ? 'Salir de Dive' : 'Entrar en Dive'; }
  }

  function mountView() {
    const panel = doc.getElementById('panel');
    if (!panel || doc.getElementById('view-dive')) return;
    S.view = el('section', {id: 'view-dive', class: 'panel-view', hidden: true},
      el('h2', {text: 'Dive'}),
      el('p', {text: 'AXX LIVE en tu escritorio: ve la ventana que compartes, señala, actúa con tu permiso y te deja seguir en Spaces, Magic Pen o Chat. Escape detiene la acción y sale.'}),
      el('p', {class: 'dive-view-status', role: 'status'}),
      el('div', {class: 'quick-row'},
        el('button', {type: 'button', class: 'primary dive-view-enter', onclick: () => S.open ? exit() : void enter()}, 'Entrar en Dive'),
        el('button', {type: 'button', class: 'dive-view-toggle', onclick: () => void setEnabled(S.enabled === false)}, 'Desactivar Dive')));
    panel.append(S.view);
  }

  doc.addEventListener('keydown', event => {
    if (S.open && event.key === 'Escape' && !event.repeat) { event.stopPropagation(); exit('escape'); }
  }, true);

  if (Array.isArray(A.FEATURES) && !A.FEATURES.some(feature => feature.id === 'dive')) {
    A.FEATURES.push({id: 'dive', family: 'actions', title: 'Dive', view: 'dive',
      description: 'AXX LIVE en tu escritorio: percepción, señalado y acciones verificadas con tu permiso.',
      availability: 'AXX LIVE · CONSENTIMIENTO DE PANTALLA'});
  }
  mountView();
  const openFeature = A.companion?.openFeature?.bind(A.companion);
  if (openFeature) A.companion.openFeature = id => {
    const result = openFeature(id);
    if (id === 'dive' && !A.designLabPreview) { void readEnabled().then(render); }
    return result;
  };

  A.dive = {enter, exit, refresh, setEnabled, readEnabled, handOff, get state() { return S; }, pollMs: POLL_MS};
})(window.Axx);
