/* Phase 7 presentation layer. It only MOVES controls that other modules own into labelled groups:
   ids, handlers, persistence and permissions stay with their owners. Nothing is cloned or re-created. */
(function (Axx) {
  'use strict'; if (!Axx?.isNative() || Axx.phase7) return;
  if (!document.getElementById('axx-experience-shell-link')) {
    const style = document.createElement('link'); style.id = 'axx-experience-shell-link';
    style.rel = 'stylesheet'; style.href = 'scripts/experience-shell.css'; document.head.append(style);
    const component = document.createElement('script'); component.src = 'scripts/experience-shell.js'; document.head.append(component);
    const reminders = document.createElement('script'); reminders.src = 'scripts/local-reminders.js'; document.head.append(reminders);
  }
  if (!document.getElementById('axx-desktop-surfaces-link')) {
    const surfaces = document.createElement('link');
    surfaces.id = 'axx-desktop-surfaces-link';
    surfaces.rel = 'stylesheet';
    surfaces.href = 'scripts/desktop-surfaces.css';
    document.head.append(surfaces);
  }
  const $ = id => document.getElementById(id);
  const make = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text) n.textContent = text; return n; };
  const relayout = () => Axx.resident?.schedule?.();
  const labelOf = id => $(id)?.closest('label');

  /** A titled group. `body` receives adopted nodes; `more` is its progressive-disclosure drawer. */
  function group(view, key, title, hint, moreLabel) {
    const g = make('section', 'p7-group'); g.dataset.short = title.split(/ (?:e|y) /)[0]; g.id = 'p7-' + key; g.setAttribute('aria-labelledby', g.id + '-title');
    const head = make('header'), h = make('h3', '', title); h.id = g.id + '-title'; head.append(h, make('p', '', hint));
    g.body = make('div', 'p7-body'); g.append(head, g.body);
    if (moreLabel) { const d = make('details', 'p7-more'); d.append(make('summary', '', moreLabel)); d.ontoggle = relayout; g.more = d; g.append(d); }
    view.append(g); return g;
  }
  /** One decision per row: what it does on the left, the existing control(s) on the right. */
  function row(target, title, hint, controls, tone) {
    const r = make('div', 'p7-row' + (tone ? ' p7-' + tone : '') + (controls.filter(n => n && !n.hidden && n.type !== 'file').length > 2 ? ' p7-stack' : '')), copy = make('div', 'p7-copy'), actions = make('div', 'p7-actions');
    copy.append(make('strong', '', title), make('small', '', hint)); actions.append(...controls.filter(Boolean)); r.append(copy, actions); target.append(r); return r;
  }
  /** Collapsed home for a card owned by another module. Opens itself whenever that module scrolls to its card. */
  function fold(target, card, fallback) {
    if (!card || card.closest('.p7-fold')) return;
    if (card.querySelectorAll('button,input,select,textarea').length < 2) return void target.append(card); // a one-button shortcut is already minimal
    const d = make('details', 'p7-fold');
    const heading = card.querySelector(':scope > summary, :scope h1, :scope h2, :scope h3, :scope h4, :scope legend, :scope > strong');
    const title = (heading?.textContent || card.getAttribute('aria-label') || fallback || 'Integración').trim().replace(/\s+/g, ' ').slice(0, 60);
    d.append(make('summary', '', title)); d.ontoggle = relayout; target.append(d); d.append(card);
    card.scrollIntoView = function (options) { d.open = true; const g = d.closest('details.p7-more'); if (g) g.open = true; return Element.prototype.scrollIntoView.call(this, options); };
  }
  const main = (...ids) => ids.forEach(id => $(id)?.classList.add('p7-main'));
  const nav = (view, groups) => {
    const n = make('nav', 'p7-nav'); n.setAttribute('aria-label', 'Secciones');
    const entries = groups.map(g => {
      const b = make('button', '', g.dataset.short || g.querySelector('h3').textContent);
      b.type = 'button';
      b.setAttribute('aria-controls', g.id);
      b.addEventListener('click', () => {
        setCurrent(g);
        g.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      });
      n.append(b); return [g, b];
    });
    const setCurrent = current => {
      for (const [g, b] of entries) {
        if (g === current) {
          if (!b.hasAttribute('aria-current')) b.setAttribute('aria-current', 'location');
        }
        else b.removeAttribute('aria-current');
      }
    };
    view.prepend(n);
    // Wrapped navigation changes height with label length, zoom and user text size.
    let frame = 0;
    const updateCurrent = () => {
      frame = 0;
      const bounds = n.getBoundingClientRect();
      if (!bounds.height) return;
      const line = Math.max(bounds.bottom, view.getBoundingClientRect().top + n.offsetHeight) + 12;
      let current = groups[0];
      for (const group of groups) {
        if (group.getBoundingClientRect().top > line) break;
        current = group;
      }
      if (view.scrollTop > 0 && view.scrollHeight - view.scrollTop <= view.clientHeight + 1) current = groups.at(-1);
      setCurrent(current);
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(updateCurrent); };
    view.addEventListener('scroll', schedule, { passive: true });
    new ResizeObserver(() => {
      if (n.offsetHeight) view.style.setProperty('--p7-nav-offset', (n.offsetHeight + 8) + 'px');
      schedule();
    }).observe(n);
    setCurrent(groups[0]);
  };

  /* ── Sistema y datos ─────────────────────────────────────────────────────────────── */
  const S = $('view-settings'); let settingsGroups = null;
  // Cards other modules add to this view. Unknown newcomers also land in «Conexiones», never out of sight.
  const PERSONAL = ['axx-interface-theme', 'resident-studio', 'reset-layout'];
  function settings() {
    if (!S) return;
    if (!settingsGroups) {
      const loose = [...S.children];
      for (const title of S.querySelectorAll(':scope>.section-title')) title.hidden = true; // replaced by the group headings
      const win = group(S, 'windows', 'Windows e inicio', 'Cómo aparece AXX en tu escritorio y cómo lo llamas.', 'Dock y distribución de ventanas');
      const data = group(S, 'data', 'Datos y almacenamiento', 'Notas, tareas, historial y preferencias viven solo en este equipo.');
      const backup = group(S, 'backup', 'Copias de seguridad', 'Guarda todo AXX en un archivo o recupéralo desde uno.');
      const perf = group(S, 'performance', 'Rendimiento y diagnóstico', 'Ajusta el detalle gráfico y revisa el estado técnico.');
      const links = group(S, 'connections', 'Conexiones e integraciones', 'Teléfono, Telegram, MCP, control del PC y autonomía. Abre solo la que necesites.');
      const personal = group(S, 'personal', 'Personalización', 'Tema, forma y distribución de AXX.');
      settingsGroups = { win, data, backup, perf, links, personal };

      win.body.append(...[$('native-warning'), labelOf('always-top'), labelOf('autostart'), labelOf('shortcut')].filter(Boolean));
      row(win.body, 'Traer AXX', 'Llévalo junto al cursor o devuélvelo a su sitio.', [$('summon-settings'), $('recenter'), $('reset-position')]);
      row(win.body, 'Presentar y ocultar', 'Modo presentación, ocultar el cuerpo o cerrar la aplicación.', [$('presentation'), $('hide-avatar'), $('quit-native')]);
      win.more.append(...[labelOf('dock-placement'), ...loose.filter(n => n.matches('details.panel-info-fold')), $('dock-position-reset'), $('reset-desktop-layout')].filter(Boolean));
      main('summon-settings');

      row(data.body, 'Exportar mis datos', 'Descarga un archivo JSON con todo lo guardado. No borra nada.', [$('export-data')]);
      row(data.body, 'Borrar datos locales', 'Elimina notas, conversación, tareas, temporizador y preferencias. Pide confirmación y no se puede deshacer.', [$('clear-data')], 'danger');
      data.body.append(...loose.filter(n => n.matches('p.micro-copy') && /telemetr/i.test(n.textContent)));
      main('export-data');

      row(backup.body, 'Crear copia completa', 'Un único archivo con tus datos y ajustes para guardarlo donde quieras.', [$('backup-all')]);
      row(backup.body, 'Restaurar desde una copia', 'Reemplaza los datos locales por los del archivo. Pide confirmación antes de reemplazar.', [$('import-all'), $('import-file')], 'caution');
      main('backup-all');

      perf.body.append(...[labelOf('quality'), labelOf('reduced-motion'), labelOf('static-mode'), labelOf('show-label'), S.querySelector('.compat-info')].filter(Boolean));
      perf.append(...[$('toggle-diagnostics'), $('diagnostics')].filter(Boolean)); // the existing button already is the disclosure
      if ($('desktop-runtime')) fold(perf, $('desktop-runtime'), 'Windows · acciones y memoria');

      for (const id of PERSONAL) if ($(id)) personal.body.append($(id));
      for (const empty of S.querySelectorAll(':scope>.quick-row')) if (!empty.children.length) empty.remove(); // their buttons now live in rows
      mountActivationCenter(links.body);
      nav(S, [win, data, backup, perf, links, personal]);
    }
    const { links, personal } = settingsGroups;
    for (const n of [...S.children]) {
      if (n.matches('.p7-group,.p7-nav,.section-title,[hidden]') || n.tagName === 'INPUT') continue;
      if (n.id === 'mcp-settings-shortcut') links.body.prepend(n);            // it scrolls to the MCP card, which opens its fold
      else if (n.tagName === 'BUTTON') personal.body.append(n);
      else if (n.matches('section,fieldset,article')) fold(links.body, n, 'Integración');
      else links.body.append(n);
    }
  }

  /* ── IA y proveedores ────────────────────────────────────────────────────────────── */
  const A = $('view-ai'); let aiBuilt = false, saved = [], testing = false;
  const CAPS = { text: 'Texto', vision: 'Visión', tools: 'Herramientas' };
  /** Reads the owners' state; it never marks anything verified by itself. */
  function aiFacts() {
    const c = Axx.companion, p = c.data.prefs, b = c.brain, automatic = p.selection_mode === 'automatic_free' && p.provider !== 'chatgpt';
    const entry = p.provider === 'bridge' && !automatic ? saved.find(s => s.name === p.apiConnection && s.model === p.model) : null;
    const connected = b.connected && b.signature === b.signatureOf(p);
    const verified = connected && b.inferenceVerified === true;
    const model = automatic ? 'Selección automática' : p.model || 'Sin modelo seleccionado';
    const route = p.provider === 'chatgpt' ? 'Cuenta ChatGPT' : automatic ? 'Rutas gratuitas sin clave' : entry ? entry.name : connected ? b.providerName : p.model ? 'Conexión guardada' : 'Los comandos locales siguen disponibles';
    const state = verified ? ['ok', 'Respuesta comprobada'] : connected ? ['pending', 'Conectado · respuesta sin comprobar'] : p.model || automatic ? ['off', 'Sin comprobar'] : ['off', 'Sin modelo'];
    const cost = p.provider === 'chatgpt' ? 'Consume la cuota de tu suscripción de ChatGPT.'
      : automatic ? 'Rutas gratuitas de servicios públicos externos. No usa tu saldo.'
      : !entry ? (p.model ? 'Coste sin verificar. Una API externa puede cobrar por uso.' : '—')
      : entry.kind === 'ollama' || entry.cost_evidence === 'direct_local' ? 'Sin coste: el modelo se ejecuta en tu equipo.'
      : entry.billing_allowed ? 'Puede consumir tu saldo o cuota: lo autorizaste en esta conexión.'
      : entry.free_confirmed || entry.cost_evidence === 'free_tier' ? 'Declarada como gratuita. No tiene autorización para usar saldo.'
      : entry.cost_evidence === 'paid' ? 'Marcada como de pago y sin autorización para usar tu saldo.'
      : 'Coste sin verificar. Una API externa puede cobrar por uso.';
    const caps = entry?.capabilities?.length ? entry.capabilities.map(k => CAPS[k] || k).join(' · ') + ' (declaradas' + (entry.tasks?.length ? '; tareas: ' + entry.tasks.join(', ') : '') + ')'
      : p.provider === 'chatgpt' ? 'Texto y herramientas de AXX. La voz usa los motores locales.' : automatic ? 'Se eligen por tarea entre las rutas comprobadas.' : 'Sin declarar. Compruébalas con una tarea real.';
    return { model, route, state, cost, caps };
  }
  function aiRender() {
    if (!aiBuilt) return; const f = aiFacts();
    $('p7-ai-model').textContent = f.model; $('p7-ai-route').textContent = f.route;
    $('p7-ai-state').textContent = f.state[1]; $('p7-ai-state').dataset.state = f.state[0];
    $('p7-ai-cost').textContent = f.cost; $('p7-ai-caps').textContent = f.caps;
    $('gateway-controls').hidden = $('provider-kind').value !== 'freellmapi'; // only the selected platform's own controls
  }
  async function aiTest() {
    const c = Axx.companion, p = c.data.prefs, out = $('p7-ai-result');
    if (testing || c.pending || c.connecting) { out.textContent = 'Espera a que termine la respuesta o la conexión en curso.'; return; }
    out.textContent = 'Comprobando…';
    // A saved API connection has a real inference probe. Its owner disables and restores the view's controls itself.
    if (p.provider === 'bridge' && p.selection_mode !== 'automatic_free' && p.apiConnection && p.model) {
      const probe = $('provider-probe'), refresh = $('provider-refresh');
      // providers.js only loads the saved connections when its tab is clicked; ask it to, then wait for it to settle.
      if (probe.disabled) { refresh.click(); await new Promise(done => { const t = setInterval(() => { if (!refresh.disabled) { clearInterval(t); done(); } }, 40); }); }
      if (!probe.disabled) return probe.click();
    }
    testing = true; $('p7-ai-test').disabled = true;
    try { await c.connect(); const f = aiFacts();    // every other route: the owner's own connection check
      out.textContent = f.state[0] === 'ok' ? 'El modelo respondió en esta sesión.' : c.brain.connected ? 'El servidor responde. La respuesta del modelo se comprobará con tu primera pregunta.' : 'No se pudo conectar. Revisa la conexión elegida abajo.';
    } catch (error) { out.textContent = 'No se comprobó: ' + (error.message || String(error)); }
    finally { testing = false; $('p7-ai-test').disabled = false; aiRender(); }
  }
  function ai() {
    if (!A || !$('provider-probe')) return;              // providers.js builds its panel after startup; retried on open
    if (!aiBuilt) {
      const now = group(A, 'ai-now', 'Modelo en uso', 'Lo que AXX utiliza ahora para responder.');
      now.body.innerHTML = '<div class="p7-ai-head"><div><strong id="p7-ai-model"></strong><small id="p7-ai-route"></small></div><span id="p7-ai-state" role="status"></span></div>'
        + '<dl class="p7-facts"><div><dt>Coste</dt><dd id="p7-ai-cost"></dd></div><div><dt>Capacidades</dt><dd id="p7-ai-caps"></dd></div></dl>'
        + '<div class="p7-actions"><button id="p7-ai-test" class="p7-main" type="button">Probar conexión</button></div><p id="p7-ai-result" role="status" aria-live="polite"></p>';
      now.body.append(...[labelOf('ai-model'), $('ai-status')].filter(Boolean));
      const choose = group(A, 'ai-choose', 'Cambiar o conectar', 'Elige de dónde viene el modelo. Solo verás los controles de esa opción.');
      choose.body.append(A.querySelector('.ai-mode-selector'), $('subpanel-local'), $('subpanel-chatgpt'), $('subpanel-api'));
      const adv = make('details', 'p7-more'); adv.id = 'p7-ai-advanced'; adv.append(make('summary', '', 'Opciones avanzadas')); adv.ontoggle = relayout;
      adv.append(...[labelOf('ai-chat-tools'), labelOf('keep-history'), labelOf('voice-autosend'), A.querySelector(':scope>details.panel-info-fold')].filter(Boolean));
      const mmFold = mountModelManager();
      A.prepend(now); A.append(mmFold, adv);
      // Choosing an option brings its controls to the top, so the status card never pushes them below the fold.
      const tabs = A.querySelector('.ai-mode-selector'); tabs.addEventListener('click', event => { if (event.target.closest('.ai-mode-btn')) tabs.scrollIntoView({ block: 'start' }); });
      $('p7-ai-test').onclick = aiTest;
      new MutationObserver(() => { $('p7-ai-result').textContent = $('provider-probe-result').textContent; aiRender(); }).observe($('provider-probe-result'), { childList: true, characterData: true, subtree: true });
      const sync = Axx.companion.syncProvider.bind(Axx.companion);
      Axx.companion.syncProvider = (...args) => { const result = sync(...args); aiRender(); return result; };
      A.addEventListener('change', () => queueMicrotask(aiRender)); A.addEventListener('click', () => setTimeout(aiRender, 0));
      aiBuilt = true;
    }
    aiRender();
    Axx.backendRequest('GET', '/axx-api/providers').then(r => { saved = r.providers || []; aiRender(); }).catch(() => {});
  }

  /* ── Personalizar AXX ────────────────────────────────────────────────────────────── */
  // One entry, five tabs. Each tab shows the controls where their owner keeps them; nothing is duplicated.
  const TABS = [['shape', 'Forma', 'Forma y materiales', 'appearance'], ['interface', 'Interfaz', 'Interfaz y colores', 'personalize'],
    ['motion', 'Movimiento', 'Movimiento y presencia', 'personalize'], ['sound', 'Sonidos', 'Sonidos y respuesta', 'sound'], ['agent', 'Personalidad', 'Personalidad e instrucciones del agente', 'agent']];
  const P = make('section', 'panel-view'); P.id = 'view-personalize'; P.hidden = true; $('panel').append(P);
  const tabs = make('nav', 'p7-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Personalizar AXX');
  let tab = 'interface', personalBuilt = false; const loans = [];
  // While moving between tabs the panel keeps the size and place of the view the user entered through, so nothing jumps.
  // Saved sizes of every view stay as they are; a resize made inside the tabs is saved for that entry view, as before.
  let entry = null; const R = Axx.resident, inTabs = id => TABS.some(t => t[3] === Axx.FEATURES.find(f => f.id === id)?.view);
  if (R?.panelPositionKey) { const keyOf = R.panelPositionKey.bind(R);
    R.panelPositionKey = id => id === 'panel' && entry && inTabs(Axx.companion.dock.selected) ? 'panel:' + entry : keyOf(id); }
  let pendingNavigation;
  function resetTabScroll(view) {
    // An in-flight wheel or keyboard animation can still send compositor
    // offsets after the content has changed. Cancel only that old gesture.
    pendingNavigation?.abort();
    const controller = pendingNavigation = new AbortController();
    const { signal } = controller;
    const release = () => controller.abort();
    const reset = () => {
      if (view.scrollTop && tabs.parentElement === view)
        view.scrollTo({top: 0, behavior: 'instant'});
    };
    reset();
    for (const type of ['wheel','pointerdown','touchstart','keydown'])
      window.addEventListener(type, release, {capture:true, passive:true, signal});
    view.addEventListener('scroll', reset, {passive:true, signal});
    const end = setTimeout(release, 400);
    signal.addEventListener('abort', () => clearTimeout(end), {once:true});
  }
  const go = key => { const t = TABS.find(t => t[0] === key); if (t[3] === 'personalize') tab = key;
    Axx.companion.openFeature(t[3]);
    // Interface and Motion share the same view. Never inherit a bottom offset
    // from a longer tab or let focusing the sticky tab scroll the panel back.
    const view = $('view-' + t[3]);
    resetTabScroll(view);
    const content = view.querySelector(':scope > [data-p7-section]:not([hidden]), :scope > .p7-group:not([hidden])');
    if (content && !Axx.designLabPreview && !Axx.motion?.getReducedMotion?.() && !document.body.classList.contains('motion-reduced')) {
      Axx.motionStudio?.playInterruptible?.(content, 'enter');
    }
    tabs.querySelector('[aria-selected=true]')?.focus({preventScroll: true});
  };
  for (const [key, label, full] of TABS) { const b = make('button', '', label); b.type = 'button'; b.setAttribute('role', 'tab'); b.title = full; b.setAttribute('aria-label', full); b.dataset.p7Tab = key; b.onclick = () => go(key); tabs.append(b); }
  // Chromium may scroll a sticky button into view on mousedown while the
  // previous tab is still scrolling. go() owns focus with preventScroll.
  tabs.addEventListener('mousedown', event => {
    if (event.button === 0 && event.target.closest('[data-p7-tab]')) event.preventDefault();
  });
  tabs.onkeydown = event => { const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key]; if (!step) return; event.preventDefault();
    const i = TABS.findIndex(t => t[0] === tabs.querySelector('[aria-selected=true]')?.dataset.p7Tab); go(TABS[(i + step + TABS.length) % TABS.length][0]); };
  tabs.addEventListener('keydown', event => {
    const page = tabs.parentElement;
    if (!page || event.altKey || event.ctrlKey || event.metaKey) return;
    const step = Math.max(60, page.clientHeight - tabs.offsetHeight - 20);
    const positions = { PageDown: page.scrollTop + step, PageUp: page.scrollTop - step,
      Home: 0, End: page.scrollHeight };
    if (!Object.hasOwn(positions, event.key)) return;
    event.preventDefault();
    page.scrollTo({top: positions[event.key], behavior: 'instant'});
  });
  const link = (label, run) => { const b = make('button', '', label); b.type = 'button'; b.onclick = run; return b; };
  /** A control shown in two entries lives in whichever one is open; a placeholder keeps its place at home. */
  const lend = (node, slot) => { if (!node) return; const home = document.createComment('p7-home'); node.before(home); loans.push({ node, home, slot }); };
  function personal(view) {
    if (!personalBuilt) {
      const face = make('div'); face.dataset.p7Section = 'interface';
      const theme = group(face, 'theme', 'Tema y colores', 'Claro u oscuro, colores, tipografía y widgets. Cada tema guarda su combinación.');
      const layout = group(face, 'layout', 'Paneles y dock', 'Dónde aparecen el dock y las ventanas, y cómo recuperarlos.');
      const dock = labelOf('dock-placement'), help = dock?.nextElementSibling?.matches('details') ? dock.nextElementSibling : null;
      layout.body.append(...[dock, help].filter(Boolean));
      row(layout.body, 'Recuperar posiciones', 'Devuelve el dock, las ventanas y las medidas de los paneles a su sitio.', [$('dock-position-reset'), $('reset-desktop-layout'), $('reset-layout')]);
      const move = make('div'); move.dataset.p7Section = 'motion';
      const motion = group(move, 'motion', 'Expresión del avatar', 'Ajusta la intensidad y prueba las reacciones.');
      if ($('id20-motion')) motion.body.append($('id20-motion'));
      const calm = group(move, 'calm', 'Menos movimiento', 'Para concentrarte o aligerar el equipo.');
      const presence = group(move, 'presence', 'Presencia', 'Cómo y cuándo se hace notar AXX.');
      row(presence.body, 'Presencia y autonomía', 'Discreto, Copiloto o Full. Se ajusta junto a sus permisos.', [link('Abrir', () => { Axx.companion.openFeature('settings'); $('anticipation-settings')?.scrollIntoView({ block: 'start' }); })]);
      row(presence.body, 'Laboratorio de animaciones', 'Muestras de cada estado. No ejecuta tareas.', [link('Abrir', () => Axx.companion.openFeature('lab'))]);
      P.append(face, move);
      lend($('axx-interface-theme'), theme.body); lend(labelOf('reduced-motion'), calm.body); lend(labelOf('static-mode'), calm.body);
      const more = settingsGroups?.win.more; if (more && more.children.length < 2) more.remove();
      if (settingsGroups) row(settingsGroups.personal.body, 'Personalizar AXX', 'Forma, colores, movimiento, sonidos y personalidad en un solo lugar.', [link('Abrir', () => go('interface'))]).querySelector('button').classList.add('p7-main');
      personalBuilt = true;
    }
    const here = TABS.some(t => t[3] === view);
    if (!here) entry = null; else if (!entry) entry = Axx.companion.dock.selected;
    for (const { node, home, slot } of loans) if (view === 'personalize') slot.append(node); else if (home.parentNode && node.previousSibling !== home) home.after(node);
    if (!here) return;
    const key = view === 'personalize' ? tab : TABS.find(t => t[3] === view)[0];
    const page = $('view-' + view);
    if (page.firstElementChild !== tabs) page.prepend(tabs);
    if (!page.hasAttribute('tabindex')) page.tabIndex = 0;
    page.dataset.p7Page = key;
    const recipes = P.querySelector(':scope > .axx-live-studio-card');
    if (recipes) P.querySelector('[data-p7-section="interface"]')?.prepend(recipes);
    for (const b of tabs.children) { const on = b.dataset.p7Tab === key; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; }
    for (const s of P.querySelectorAll(':scope>[data-p7-section]')) s.hidden = s.dataset.p7Section !== key;
    const activeView = $('panel')?.dataset.view === view && $('view-' + view) && !$('view-' + view).hidden;
    if (activeView && $('panel-title')) $('panel-title').textContent = 'Personalizar AXX';
  }
  if (!Axx.FEATURES.some(f => f.id === 'personalize')) Axx.FEATURES.push({ id: 'personalize', family: 'settings', title: 'Personalizar AXX', description: 'Forma, interfaz, movimiento, sonidos y personalidad del agente.', view: 'personalize', availability: 'DISPONIBLE · LOCAL' });

  /* ── Forma y materiales ──────────────────────────────────────────────────────────── */
  const F = $('view-appearance'); let shapeBuilt = false;
  function appearance() {
    if (!F || shapeBuilt || !$('forms') || !$('palettes')) return;
    const loose = [...F.children].filter(n => n !== tabs), status = F.querySelector('.appearance-preview-status'); // the «Guardar cambios» bar lives on #panel, outside this view
    for (const title of F.querySelectorAll(':scope>.section-title')) title.hidden = true;
    const preview = group(F, 'shape-preview', 'Vista previa', 'Los cambios se prueban en el cuerpo de AXX. Nada se guarda hasta que pulses «Guardar cambios».');
    const shape = group(F, 'shape-form', 'Forma', 'Elige la silueta y su tamaño.');
    const material = group(F, 'shape-material', 'Materiales e iluminación', 'Paleta, luz y acabado de la superficie.');
    const more = make('details', 'p7-more'); more.id = 'p7-shape-advanced'; more.append(make('summary', '', 'Opciones avanzadas')); more.ontoggle = relayout; F.append(more);
    if (status) preview.body.append(status);
    shape.body.append(...[F.querySelector('.id20-catalog-head'), $('forms'), labelOf('scale')].filter(Boolean));
    material.body.append(...[$('palettes'), ...['material-exposure', 'material-roughness', 'material-light', 'material-fluidity', 'floor-toggle'].map(labelOf)].filter(Boolean));
    material.body.prepend(...[document.querySelector('.finish-cards'), $('finish-state'), $('axx-optical-controls')].filter(Boolean));
    // The appearance owner commits and discards materials together with shape and lighting.
    for (const id of ['finish-apply', 'finish-restore']) $(id).hidden = true;
    for (const n of loose) if (n.parentNode === F && !n.hidden) more.append(n); // identity switches, saved styles, camera, capture, help
    shapeBuilt = true;
  }

  /* ── Unified Capability Activation Center & Model Manager (AXX Nexus) ──────────────── */
  let nxOverviewCache = null;
  let nxOverviewPending = null, nxOverviewUpdatedAt = 0;
  async function loadNxOverview(force = false) {
    if (!force && nxOverviewPending) return nxOverviewPending;
    if (!force && nxOverviewUpdatedAt && Date.now() - nxOverviewUpdatedAt < 15000) return nxOverviewCache;
    const pending = Promise.resolve().then(() => Axx.backendRequest('GET', '/axx-api/agents/v1/nexus/activation/overview'))
      .then(value => value && Array.isArray(value.capabilities)
        ? { ...value, capabilities: value.capabilities.filter(c => c && typeof c.id === 'string' && typeof c.state === 'string') } : null)
      .catch(() => null);
    nxOverviewPending = pending;
    try {
      const value = await pending;
      if (nxOverviewPending === pending) { nxOverviewCache = value; nxOverviewUpdatedAt = Date.now(); }
      return value;
    } catch {
      if (nxOverviewPending === pending) { nxOverviewCache = null; nxOverviewUpdatedAt = Date.now(); }
      return null;
    } finally { if (nxOverviewPending === pending) nxOverviewPending = null; }
  }
  function nxBadge(state, label) {
    const span = make('span', 'nx-state-badge', label || state || 'Disponible');
    span.dataset.nxState = state || 'AVAILABLE';
    return span;
  }
  function mountActivationCenter(targetBody) {
    if ($('nx-activation-center')) return;
    const card = make('section', 'nx-card'); card.id = 'nx-activation-center';
    const head = make('div', 'nx-card-head');
    head.append(make('strong', '', 'Configura tu AXX'), make('small', '', 'Empieza con lo que ya tienes. Activa las conexiones cuando las necesites.'));
    const statusLine = make('p', 'nx-status-line', 'Consultando disponibilidad…'); statusLine.id = 'nx-activation-summary';
    statusLine.setAttribute('role', 'status');
    const capList = make('div', 'nx-list'); capList.id = 'nx-cap-list';
    const connHead = make('div', 'nx-subhead'); connHead.append(make('strong', '', 'Conexiones y cuentas'), make('small', '', 'Activa las cuentas que necesites. Las conexiones opcionales no bloquean el núcleo de AXX.'));
    const connList = make('div', 'nx-list'); connList.id = 'nx-conn-list';
    const localBox = make('div', 'nx-local-box');
    localBox.innerHTML = '<strong class="nx-sub-title">Automatización local loopback (n8n / Home Assistant)</strong>'
      + '<div class="nx-local-grid">'
      + '<select id="nx-local-id" aria-label="Servicio local"><option value="connect.n8n">n8n (localhost:5678)</option><option value="connect.home_assistant">Home Assistant (localhost:8123)</option></select>'
      + '<input id="nx-local-url" type="url" value="http://127.0.0.1:5678" aria-label="URL loopback" placeholder="http://127.0.0.1:5678">'
      + '<input id="nx-local-token" type="password" aria-label="Token local" placeholder="API Key o Long-Lived Token">'
      + '<button id="nx-local-save" type="button">Conectar y probar local</button>'
      + '</div><p id="nx-local-result" class="nx-status-line" role="status"></p>';
    const appHead = make('div', 'nx-subhead'); appHead.append(make('strong', '', 'Aplicaciones locales y extensiones'), make('small', '', 'Nunca se instala software de terceros automáticamente.'));
    const appList = make('div', 'nx-list'); appList.id = 'nx-app-list';
    card.append(head, statusLine, capList, connHead, connList, localBox, appHead, appList);
    fold(targetBody, card, 'Centro de activación y conexiones');

    const renderOverview = data => {
      if (!data || !Array.isArray(data.capabilities)) {
        statusLine.textContent = 'No se pudo confirmar la disponibilidad de las capacidades.';
        capList.replaceChildren();
        connList.replaceChildren();
        appList.replaceChildren();
        return;
      }
      const ob = data.onboarding || {};
      statusLine.textContent = `${ob.ready_now_count ?? data.capabilities.filter(cap => cap.state === 'AVAILABLE').length} disponibles · ${ob.optional_activation_count ?? data.capabilities.filter(cap => cap.state !== 'AVAILABLE').length} por activar`;
      capList.replaceChildren();
      for (const cap of data.capabilities) {
        const item = make('div', 'nx-item');
        const info = make('div', 'nx-item-info'); info.append(make('strong', '', cap.title), make('small', '', cap.action_hint || cap.description));
        const ctrl = make('div', 'nx-item-actions'); ctrl.append(nxBadge(cap.state, cap.state_label));
        if (cap.id === 'clipboard_optin') {
          const btn = make('button', '', cap.enabled ? 'Pausar portapapeles' : 'Activar opt-in'); btn.type = 'button';
          btn.onclick = async () => {
            btn.disabled = true;
            try {
              await Axx.backendRequest('POST', cap.enabled ? '/axx-api/agents/v1/nexus/maturity/clipboard/listener/stop' : '/axx-api/agents/v1/nexus/maturity/clipboard/listener/start', cap.enabled ? {} : { opt_in: true });
              renderOverview(await loadNxOverview(true));
            } catch (e) { statusLine.textContent = String(e.message || e); }
            finally { btn.disabled = false; }
          };
          ctrl.append(btn);
        }
        item.append(info, ctrl); capList.append(item);
      }
      connList.replaceChildren();
      for (const g of (data.connections?.groups || [])) {
        const item = make('div', 'nx-item');
        const info = make('div', 'nx-item-info');
        info.append(make('strong', '', `${g.label} (${g.unlocked_requirements_count})`), make('small', '', `${g.official_flow} · ${(g.unlocked_capabilities || []).slice(0, 2).join(', ')}`));
        const ctrl = make('div', 'nx-item-actions'); ctrl.append(nxBadge(g.state, g.state_label));
        const tog = make('button', '', g.enabled ? 'Pausar' : 'Habilitar'); tog.type = 'button';
        tog.onclick = async () => {
          tog.disabled = true;
          try { await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/connections/toggle', { connection_id: g.connection_id, enabled: !g.enabled }); renderOverview(await loadNxOverview(true)); }
          finally { tog.disabled = false; }
        };
        const probe = make('button', '', 'Probar'); probe.type = 'button';
        probe.onclick = async () => {
          probe.disabled = true;
          try { const r = await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/connections/probe', { connection_id: g.connection_id }); statusLine.textContent = `${g.label}: ${r.state_label || r.state || 'comprobado'}`; renderOverview(await loadNxOverview(true)); }
          finally { probe.disabled = false; }
        };
        ctrl.append(probe, tog); item.append(info, ctrl); connList.append(item);
      }
      appList.replaceChildren();
      const allApps = [...(data.local_apps_and_extensions?.applications || []), ...(data.local_apps_and_extensions?.extensions || [])];
      for (const ap of allApps) {
        const item = make('div', 'nx-item');
        const info = make('div', 'nx-item-info');
        info.append(make('strong', '', ap.name), make('small', '', (ap.activation_steps && ap.activation_steps[0]) || (ap.installed ? 'Detectado localmente' : 'Opcional; requiere instalación manual del usuario')));
        const ctrl = make('div', 'nx-item-actions'); ctrl.append(nxBadge(ap.state, ap.installed || ap.manifest_present || ap.cli_detected ? 'Disponible' : 'Requiere app'));
        item.append(info, ctrl); appList.append(item);
      }
      relayout();
    };
    const saveBtn = card.querySelector('#nx-local-save'), svcSel = card.querySelector('#nx-local-id'), urlIn = card.querySelector('#nx-local-url'), tokIn = card.querySelector('#nx-local-token'), localOut = card.querySelector('#nx-local-result');
    if (svcSel && urlIn) svcSel.onchange = () => { if (!tokIn.value) urlIn.value = svcSel.value === 'connect.n8n' ? 'http://127.0.0.1:5678' : 'http://127.0.0.1:8123'; };
    if (saveBtn) saveBtn.onclick = async () => {
      saveBtn.disabled = true; localOut.textContent = 'Probando servicio local...';
      try {
        const res = await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/connections/configure-local', { connector_id: svcSel.value, base_url: urlIn.value, api_key: tokIn.value, enabled: true });
        localOut.textContent = res.reachable ? `Conectado en ${res.base_url}` : `Guardado en ${res.base_url} · demonio no detectado en marcha`;
        renderOverview(await loadNxOverview(true));
      } catch (e) { localOut.textContent = String(e.message || e); }
      finally { saveBtn.disabled = false; }
    };
    loadNxOverview().then(renderOverview);
  }
  function mountModelManager() {
    const foldWrap = make('details', 'p7-more'); foldWrap.id = 'nx-model-fold';
    const sum = make('summary', '', 'Gestor de modelos locales, licencias y compatibilidad'); foldWrap.append(sum); foldWrap.ontoggle = relayout;
    const box = make('section', 'nx-card'); box.id = 'nx-model-manager';
    const meta = make('p', 'nx-status-line', 'Cargando catálogo de modelos opcionales...'); meta.id = 'nx-model-host-info';
    const list = make('div', 'nx-list'); list.id = 'nx-model-list';
    box.append(meta, list); foldWrap.append(box);
    const renderModels = payload => {
      if (!payload || !Array.isArray(payload.models)) { meta.textContent = 'No es necesario descargar todos los modelos; elige solo los que uses.'; return; }
      const hr = payload.host_resources || {};
      meta.textContent = `RAM: ${hr.ram_available_mb || '?'} / ${hr.ram_total_mb || '?'} MB libre · Disco libre: ${hr.disk_free_mb || '?'} MB · Descarga opt-in individual`;
      list.replaceChildren();
      for (const m of payload.models) {
        const item = make('div', 'nx-item');
        const info = make('div', 'nx-item-info');
        info.append(make('strong', '', `${m.id} (${m.task})`), make('small', '', `Licencia ${m.license} · ${m.size_mb} MB · min RAM ${m.min_ram_mb} MB · ${m.compatible ? 'Compatible' : 'RAM/disco ajustado'}`));
        const ctrl = make('div', 'nx-item-actions'); ctrl.append(nxBadge(m.state, m.selected ? 'En uso' : m.state_label));
        const selBtn = make('button', '', m.selected ? 'Seleccionado' : 'Usar'); selBtn.type = 'button'; selBtn.disabled = !!m.selected;
        selBtn.onclick = async () => {
          selBtn.disabled = true;
          try { await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/models/select', { task: m.task, model_id: m.id }); renderModels(await Axx.backendRequest('GET', '/axx-api/agents/v1/nexus/activation/models')); }
          finally { selBtn.disabled = false; }
        };
        ctrl.append(selBtn);
        if (!m.available && m.task === 'dictation') {
          const dlBtn = make('button', '', 'Instalar opt-in'); dlBtn.type = 'button';
          const cancelBtn = make('button', '', 'Cancelar'); cancelBtn.type = 'button'; cancelBtn.hidden = true;
          cancelBtn.onclick = async () => {
            cancelBtn.disabled = true;
            try { await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/models/cancel', { model_id: m.id }); }
            catch {}
          };
          dlBtn.onclick = async () => {
            dlBtn.disabled = true; cancelBtn.hidden = false; cancelBtn.disabled = false; meta.textContent = `Descargando y verificando SHA-256 para ${m.id}...`;
            try { await Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/activation/models/install', { model_id: m.id, approved: true, allow_network: true }); renderModels(await Axx.backendRequest('GET', '/axx-api/agents/v1/nexus/activation/models')); }
            catch (e) { meta.textContent = String(e.message || e); }
            finally { dlBtn.disabled = false; cancelBtn.hidden = true; }
          };
          ctrl.append(dlBtn, cancelBtn);
        }
        item.append(info, ctrl); list.append(item);
      }
      relayout();
    };
    Axx.backendRequest('GET', '/axx-api/agents/v1/nexus/activation/models').then(renderModels).catch(() => {});
    return foldWrap;
  }

  /* ── Wiring ──────────────────────────────────────────────────────────────────────── */
  function sound() {
    const voice = $('axx-dictation'), view = $('view-sound'); if (!voice || !view) return;
    let home = $('p7-dictation');
    if (!home) home = group(view, 'dictation', 'Voz y dictado', 'Dictado global local. Conversación y comandos mantienen sus permisos propios.');
    voice.classList.add('p7-more');
    if (voice.parentNode !== home.body) (home.body || home.querySelector('.p7-body')).append(voice);
  }
  const arrange = { settings, ai, appearance, sound };
  const show = view => { try { arrange[view]?.(); personal(view); } catch (error) { console.error('phase7-ui', error); } };
  const openFeature = Axx.companion.openFeature.bind(Axx.companion);
  Axx.companion.openFeature = function (id) { const result = openFeature(id), view = Axx.FEATURES.find(f => f.id === id)?.view; if (view) show(view); return result; };
  // Views are also opened by the catalog and by other modules; follow whichever one becomes visible.
  new MutationObserver(list => { for (const m of list) if (m.target.classList.contains('panel-view') && !m.target.hidden) show(m.target.id.slice(5)); })
    .observe($('panel'), { attributes: true, attributeFilter: ['hidden'], subtree: true });
  const all = () => { for (const view of Object.keys(arrange)) show(view); show([...$('panel').querySelectorAll(':scope>.panel-view')].find(v => !v.hidden)?.id.slice(5)); };
  Axx.phase7 = { arrange, personalize: go, loadCapabilityOverview: loadNxOverview,
    get capabilityOverview() { return nxOverviewCache; },
    get capabilityOverviewFresh() { return nxOverviewUpdatedAt > 0 && Date.now() - nxOverviewUpdatedAt < 15000; } };
  /* ── Slash Prompt Library Bridge (B-019) ─────────────────────────────────────────── */
  Axx.promptLibrary = {
    async list() { return Axx.backendRequest?.('GET', '/axx-api/agents/v1/nexus/prompts') || { prompts: [] }; },
    async save(payload) { return Axx.backendRequest?.('POST', '/axx-api/agents/v1/nexus/prompts/save', payload); },
    async render(slash_cmd, variables = {}) { return Axx.backendRequest?.('POST', '/axx-api/agents/v1/nexus/prompts/render', { slash_cmd, variables }); },
    attachSlashPopover(inputEl) {
      if (!inputEl || inputEl.dataset.p7SlashBound) return;
      inputEl.dataset.p7SlashBound = '1';
      let box = $('p7-slash-popover');
      if (!box) {
        box = make('div', 'p7-slash-popover'); box.id = 'p7-slash-popover'; box.hidden = true;
        box.setAttribute('role', 'listbox'); box.setAttribute('aria-label', 'Plantillas de prompts');
        inputEl.parentNode?.append(box);
      }
      inputEl.addEventListener('input', async () => {
        const val = String(inputEl.value || '');
        if (!val.startsWith('/') || val.includes(' ')) { box.hidden = true; return; }
        try {
          const data = await Axx.promptLibrary.list();
          const q = val.slice(1).toLowerCase();
          const matches = (data?.prompts || []).filter(p => (p.slash_cmd || '').toLowerCase().includes(q) || (p.title || '').toLowerCase().includes(q)).slice(0, 8);
          box.replaceChildren();
          if (!matches.length) { box.hidden = true; return; }
          for (const item of matches) {
            const btn = make('button', '', `${item.slash_cmd} — ${item.title}`); btn.type = 'button';
            btn.onclick = () => { inputEl.value = item.template_text || item.slash_cmd; box.hidden = true; inputEl.focus(); };
            box.append(btn);
          }
          box.hidden = false;
        } catch { box.hidden = true; }
      });
    },
  };
  if ($('chat-input')) Axx.promptLibrary.attachSlashPopover($('chat-input'));
  all(); setTimeout(() => { all(); if ($('chat-input')) Axx.promptLibrary.attachSlashPopover($('chat-input')); }, 1500); // modules that add their cards after startup
})(window.Axx);
