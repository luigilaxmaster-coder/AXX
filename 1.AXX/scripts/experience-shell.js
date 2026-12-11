/* One navigation component over existing Companion routes. No execution authority,
   microphone capture, provider selection, avatar settings or persisted state here. */
(function (Axx) {
  'use strict';
  if (!Axx?.isNative?.() || Axx.experienceShell) return;
  const panel = document.getElementById('panel'), head = panel?.querySelector('.panel-head');
  if (!head) return;
  const lifecycle = new AbortController(), reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const $ = id => document.getElementById(id);
  const make = (tag, cls, text) => { const node = document.createElement(tag); node.className = cls; if (text) node.textContent = text; return node; };
  const groups = { actions: 'Crear y trabajar', tools: 'Herramientas', states: 'Presencia', settings: 'Preferencias' };
  // Explicit navigation-only IDs: focusNow, tour and other action shortcuts must
  // never turn a search result into an unreviewed operation.
  const navigation = new Set(['chat','magicpen','converter','notes','todos','calculator','files','appearance','personalize',
    'lab','audio','sound','ai','agent','commands','settings','inbox','help','voices','reader','mobile','telegram','computeruse']);
  const bar = make('nav', 'axx-experience-bar'); bar.setAttribute('aria-label', 'Espacio de trabajo');
  const toggle = make('button', 'axx-experience-trigger', 'Explorar'); toggle.type = 'button';
  toggle.setAttribute('aria-haspopup', 'dialog'); toggle.setAttribute('aria-expanded', 'false'); toggle.setAttribute('aria-controls', 'axx-experience-explorer');
  const location = make('span', 'axx-experience-location');
  const activity = make('span', 'axx-experience-activity'); activity.setAttribute('role', 'status'); activity.setAttribute('aria-live', 'polite');
  bar.append(toggle, location, activity);
  const explorer = make('section', 'axx-experience-explorer'); explorer.id = 'axx-experience-explorer'; explorer.hidden = true;
  explorer.setAttribute('role', 'dialog'); explorer.setAttribute('aria-labelledby', 'axx-experience-title');
  const title = make('h3', 'axx-experience-title', '¿Dónde seguimos?'); title.id = 'axx-experience-title';
  const hint = make('p', 'axx-experience-hint', 'Abre un espacio. Las acciones conservan sus controles y permisos.');
  const search = make('input', 'axx-experience-search'); search.type = 'search'; search.placeholder = 'Buscar un espacio'; search.setAttribute('aria-label', 'Buscar un espacio'); search.autocomplete = 'off';
  const results = make('div', 'axx-experience-results'); results.setAttribute('role', 'list');
  const empty = make('p', 'axx-experience-empty', 'No hay espacios con ese nombre.'); empty.hidden = true;
  explorer.append(title, hint, search, results, empty); head.after(bar, explorer);
  panel.classList.add('axx-experience-shell');
  let frame = 0, current = '', lastRuntime = '', disposed = false;
  const metrics = { animationFrames: 0, navigations: 0 };

  function routes() {
    const seen = new Set();
    const unified = (Axx.FEATURES || []).some(feature => feature.id === 'personalize' && $('view-personalize'));
    return (Axx.FEATURES || []).filter(feature => {
      // Phase7 owns the canonical entry and tabs. Historical aliases remain
      // usable by saved shortcuts, but do not compete as separate destinations.
      if (unified && ['appearance', 'sound'].includes(feature.view)) return false;
      if (unified && feature.view === 'agent' && typeof Axx.codeStudio?.open !== 'function') return false;
      if (!navigation.has(feature.id) || !$( 'view-' + feature.view) || seen.has(feature.view)) return false;
      seen.add(feature.view); return true;
    }).map(feature => unified && feature.view === 'agent' ? {...feature,
      title: 'Code Studio y Acts', description: 'Archivos, cambios revisables y trabajo supervisado en el proyecto.', opensCodeStudio: true} : feature);
  }
  function cancelMotion() {
    if (frame) cancelAnimationFrame(frame);
    frame = 0; explorer.style.removeProperty('transform'); explorer.style.removeProperty('opacity');
  }
  function reveal() {
    cancelMotion();
    if (reduced.matches || document.hidden || Axx.performance?.getProfile?.().pauseRender || !Axx.Spring) return;
    const spring = new Axx.Spring(7, 340, 37);
    let previous = performance.now(), started = previous;
    function step(now) {
      frame = 0;
      if (disposed || explorer.hidden || document.hidden || reduced.matches) { cancelMotion(); return; }
      const y = spring.step(0, (now - previous) / 1000); previous = now;
      explorer.style.transform = `translateY(${-y}px)`;
      explorer.style.opacity = String(Math.max(0, Math.min(1, 1 - y / 9)));
      metrics.animationFrames++;
      if (now - started < 650 && (Math.abs(y) > .08 || Math.abs(spring.velocity) > .2)) frame = requestAnimationFrame(step);
      else cancelMotion();
    }
    frame = requestAnimationFrame(step);
  }
  function close({ focus = false } = {}) {
    explorer.hidden = true; toggle.setAttribute('aria-expanded', 'false'); cancelMotion();
    if (focus && !panel.hidden) toggle.focus({ preventScroll: true });
  }
  function renderResults() {
    const query = search.value.trim().toLocaleLowerCase();
    const matches = routes().filter(feature => `${feature.title} ${feature.description || ''}`.toLocaleLowerCase().includes(query));
    results.replaceChildren(); let lastGroup = '';
    const ordered = matches.sort((a, b) => String(a.family || '').localeCompare(String(b.family || '')));
    for (const feature of ordered) {
      if (lastGroup !== feature.family) {
        lastGroup = feature.family;
        const label = make('p', 'axx-experience-section', groups[feature.family] || 'Con AXX');
        label.setAttribute('role', 'presentation'); results.append(label);
      }
      const row = make('div', 'axx-experience-result'); row.setAttribute('role', 'listitem');
      const button = make('button', 'axx-experience-route'); button.type = 'button'; button.dataset.feature = feature.id;
      const name = make('span', '', feature.title), detail = make('small', '', feature.description || '');
      button.append(name, detail);
      if (feature.view === current) button.setAttribute('aria-current', 'page');
      row.append(button); results.append(row);
    }
    empty.hidden = matches.length > 0;
  }
  function syncRuntime() {
    const state = $('status')?.dataset.state || 'unknown';
    const demo = $('demo-marker') && !$('demo-marker').hidden;
    const label = Axx.STATE_NAMES?.[state];
    const value = demo ? 'Muestra visual' : label || '';
    if (lastRuntime !== `${state}/${demo}/${value}`) {
      lastRuntime = `${state}/${demo}/${value}`; activity.textContent = value;
      activity.dataset.activity = demo ? 'demo' : state;
      activity.hidden = !value || (!demo && state === 'idle');
    }
  }
  function syncPanel() {
    if (panel.hidden) { close(); return; }
    const view = panel.dataset.view || '';
    if (view !== current) {
      current = view; close();
      const route = routes().find(feature => feature.view === view);
      location.textContent = route ? (groups[route.family] || 'Con AXX') : 'Con AXX';
    }
    syncRuntime();
  }
  toggle.addEventListener('click', () => {
    if (!explorer.hidden) { close({ focus: true }); return; }
    search.value = ''; renderResults(); explorer.hidden = false;
    const top = bar.offsetTop + bar.offsetHeight + 6;
    explorer.style.top = `${top}px`;
    explorer.style.maxHeight = `${Math.max(120, Math.min(560, panel.clientHeight - top - 16))}px`;
    toggle.setAttribute('aria-expanded', 'true'); search.focus({ preventScroll: true }); reveal();
    results.scrollTop = 0; explorer.scrollTop = 0;
  }, { signal: lifecycle.signal });
  results.addEventListener('click', event => {
    const button = event.target.closest('button[data-feature]');
    if (!button || !results.contains(button)) return;
    // Resolve again, so a removed route cannot survive in a stale result.
    const live = routes().find(item => item.id === button.dataset.feature);
    if (!live || typeof Axx.companion?.openFeature !== 'function') return;
    close(); metrics.navigations++;
    if (live.opensCodeStudio) Axx.companion.openFeature('codestudio');
    else Axx.companion.openFeature(live.id);
  }, { signal: lifecycle.signal });
  search.addEventListener('input', renderResults, { signal: lifecycle.signal });
  // The resident's Escape listener runs at document capture. Consume Escape at
  // window capture only while this local transient owns focus; otherwise it
  // would collapse the whole workspace before this component can restore focus.
  window.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || explorer.hidden || (!explorer.contains(event.target) && !toggle.contains(event.target))) return;
    event.preventDefault(); event.stopImmediatePropagation(); close({ focus: true });
  }, { capture: true, signal: lifecycle.signal });
  explorer.addEventListener('keydown', event => {
    const choices = [search, ...results.querySelectorAll('button')];
    const position = choices.indexOf(document.activeElement);
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close({ focus: true }); }
    else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = (position + (event.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length;
      choices[next]?.focus();
    }
  }, { signal: lifecycle.signal });
  document.addEventListener('pointerdown', event => { if (!explorer.hidden && !explorer.contains(event.target) && !toggle.contains(event.target)) close(); }, { signal: lifecycle.signal });
  document.addEventListener('focusin', event => { if (!explorer.hidden && !explorer.contains(event.target) && !toggle.contains(event.target)) close(); }, { signal: lifecycle.signal });
  document.addEventListener('visibilitychange', () => { if (document.hidden) close(); }, { signal: lifecycle.signal });
  window.addEventListener('resize', () => close(), { signal: lifecycle.signal });
  reduced.addEventListener('change', cancelMotion, { signal: lifecycle.signal });
  const panelObserver = new MutationObserver(syncPanel); panelObserver.observe(panel, { attributes: true, attributeFilter: ['hidden', 'data-view'] });
  const runtimeObserver = new MutationObserver(syncRuntime);
  if ($('status')) runtimeObserver.observe($('status'), { attributes: true, attributeFilter: ['data-state'] });
  if ($('demo-marker')) runtimeObserver.observe($('demo-marker'), { attributes: true, attributeFilter: ['hidden'] });
  syncPanel();
  Axx.resident?.schedule?.();
  Axx.experienceShell = {
    close,
    status: () => ({ view: current, activity: activity.dataset.activity, open: !explorer.hidden, animationPending: !!frame, ...metrics }),
    dispose() {
      disposed = true; close(); lifecycle.abort(); panelObserver.disconnect(); runtimeObserver.disconnect();
      bar.remove(); explorer.remove(); panel.classList.remove('axx-experience-shell'); delete Axx.experienceShell;
    }
  };
})(window.Axx);
