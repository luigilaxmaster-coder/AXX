/* AXX Live UI Bridge — Mounts the 3-Pane Design Lab Master, Quick Recipe Studio,
 * 8-Way Resize Handles, Window Controls, and Live Optical Materiality directly inside AXX.
 */
(function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  if (Axx.liveUiBridge) return;

  // Palette values stay with interfaceTheme. These are combinations of
  // existing material, geometry, type and timing settings, never avatar data.
  function recipe(id, label, finish, theme, palette, surface, button, shape, fontFamily, radius, density, illumination, motion) {
    return {id, label, finish, theme, palette, surface, button, shape, fontFamily, radius, density, illumination, motion};
  }
  const RECIPES = [
    recipe('obsidian-liquid','Grafito','Vidrio humo','dark','indigo','smoked-glass','optical-glass','squircle','system','lg','comfortable',62,'spring'),
    recipe('apple-minimal','Cerámica','Blanco satén','light','graphite','frosted','frosted','capsule','system','xl','comfortable',72,'spring'),
    recipe('visionos-crystal','Mineral','Cristal azul','dark','blue','crystal','crystal','circle','rounded','lg','spacious',84,'gentle'),
    recipe('linen','Lino','Papel cálido','light','sand','matte','outline','squircle','serif','sm','spacious',18,'gentle'),
    recipe('omox-industrial','Taller','Titanio y oro','dark','amber','obsidian','titanium','hexagon','system','xs','compact',48,'snappy'),
    recipe('camellia','Camelia','Porcelana rosa','light','rose','frosted','solid','organic','rounded','xl','spacious',58,'spring'),
    recipe('amethyst-prism','Ciruela','Vidrio violeta','dark','plum','smoked-glass','optical-glass','organic','serif','xl','comfortable',66,'gentle'),
    recipe('glacier','Glaciar','Hielo óptico','light','blue','crystal','optical-glass','circle','system','md','compact',88,'snappy'),
    recipe('abyss','Abisal','Tinta marina','dark','ocean','optical-glass','crystal','capsule','system','md','comfortable',50,'gentle'),
    recipe('clay','Arcilla','Terracota mate','light','coral','matte','solid','hexagon','serif','sm','comfortable',28,'snappy'),
    recipe('performance-focus','Enfoque','Sin animación','dark','graphite','matte','outline','squircle','system','sm','compact',12,'reduced'),
    recipe('lilac','Nube','Lavanda suave','light','lavender','frosted','crystal','capsule','rounded','lg','spacious',74,'gentle'),
  ];
  function resolveRecipe(r) {
    const colors = Axx.interfaceTheme?.presets?.find(p => p.id === r.palette)?.[r.theme];
    return { ...r, accent: colors?.icons, background: colors?.background, ink: colors?.text };
  }

  let labOverlay = null;
  let labPromise = null;
  let labPanelState = null;
  let activeVisualView = '';
  const activeVisualTargets = new Map();

  function applyLiveSurfaceMaterial(surfaceMat, buttonShape, accent) {
    const mat = surfaceMat || Axx.prefs?.get?.('materials.surfaceMaterial') || 'smoked-glass';
    const shape = buttonShape || Axx.prefs?.get?.('materials.buttonShape') || 'squircle';
    if (accent && /^#[0-9a-f]{6}$/i.test(accent)) {
      document.documentElement.style.setProperty('--axx-accent', accent);
      document.documentElement.style.setProperty('--accent', accent);
    }
    const light = Number(Axx.prefs?.get?.('appearance.illumination'));
    if (Number.isFinite(light)) document.documentElement.style.setProperty('--axx-light-intensity', String(Math.max(0, Math.min(100, light)) / 100));

    // Apply smoked/optical materiality visually to live AXX panels, dock, notch & cards
    const panels = document.querySelectorAll('#panel, .dock-shell, .reach-tray, #mp-toolbar, #mp-widget, .context-menu');
    panels.forEach((el) => {
      if (el.id === 'panel' && el.querySelector('.axx-code-studio:not([hidden])')) return;
      el.dataset.material = mat;
    });

    // Apply shape to dock / radial icon buttons
    document.querySelectorAll('.dock button, .orbit-tool, .axx-icon-button').forEach((btn) => {
      btn.dataset.shape = shape;
    });

    // Mount real QuickLiquid optics safely on non-scrollable floating pills
    const pills = document.querySelectorAll('.dock-shell, #axx-notch-root .notch-island, #mp-toolbar');
    pills.forEach((pill) => {
      if (pill.dataset.axxLiveOpticsMounted || pill.hidden) return;
      const r = pill.getBoundingClientRect();
      if (r.width >= 32 && r.height >= 24 && Axx.materials?.create) {
        pill.dataset.axxLiveOpticsMounted = 'true';
        try {
          Axx.materials.create({ element: pill, ownerId: `live-${pill.id || pill.className.split(' ')[0]}`, material: mat, level: 'glass', radius: 22 });
        } catch (_) {}
      }
    });
  }

  function restoreStoredTarget(element, state) {
      if (state.kind === 'button') Axx.buttonStudio?.disposeButton?.(element);
      else if (state.handle) Axx.materials?.destroy?.(state.handle);
      Axx.graphics?.clearVisualStyle?.(element);
      for (const [name, value] of state.attrs) {
        if (value === null) element.removeAttribute(name);
        else element.setAttribute(name, value);
      }
      if (state.icon) {
        const current = element.querySelector(':scope > svg');
        if (current) current.replaceWith(state.icon);
      }
  }

  function clearStoredSurfaceStyles() {
    for (const [element, state] of activeVisualTargets) {
      restoreStoredTarget(element, state);
    }
    activeVisualTargets.clear();
    activeVisualView = '';
  }

  function applySavedSurfaceStyles(force = false) {
    if (Axx.designLabPreview) return false;
    const companion = Axx.companion;
    const pen = document.getElementById('mp-desktop');
    const current = pen && !pen.hidden ? 'magicpen' : companion?.currentFeature;
    const feature = (Axx.FEATURES || []).find((item) => item.id === current);
    const view = feature?.view ? document.getElementById(`view-${feature.view}`) : null;
    const panel = document.getElementById('panel');
    if (!feature || !view || !panel) return false;
    const surfaceId = 'view-' + (view.querySelector(':scope > .axx-acts-studio:not([hidden])') ? 'acts'
      : view.querySelector(':scope > .axx-code-studio:not([hidden])') ? 'codestudio' : feature.view);
    if (force || surfaceId !== activeVisualView) clearStoredSurfaceStyles();
    activeVisualView = surfaceId;
    for (const [element, state] of activeVisualTargets) {
      if (!element.isConnected) {
        restoreStoredTarget(element, state);
        activeVisualTargets.delete(element);
      }
    }
    const surface = Axx.prefs?.get?.(`surfaces.${surfaceId}`) || {};

    const applyOne = (element, values, ownerId) => {
      if (!element || !values || !Object.keys(values).length) return;
      let state = activeVisualTargets.get(element);
      const signature = JSON.stringify(values);
      if (state?.signature === signature) return;
      if (state) {
        restoreStoredTarget(element, { ...state, icon: state.icon?.cloneNode(true) || null });
      }
      const attrs = new Map(['data-shape', 'data-material', 'data-material-level', 'data-optics', 'data-axx-customized', 'data-axx-personal-material'].map((name) => [name, element.hasAttribute(name) ? element.getAttribute(name) : null]));
      let handle = null, kind = 'material';
      if (element.matches('button,[role="button"]') && (values.shape || values.material)) {
        kind = 'button';
        try { handle = Axx.buttonStudio?.applyButton?.(element, { ownerId, shape: values.shape, material: values.material, level: 'glass' }); } catch (_) {}
      } else if (values.material && Axx.materials?.create) {
        try { handle = Axx.materials.create({ element, ownerId, material: values.material, level: 'glass', radius: Number(values.radius) || 20 }); } catch (_) {}
      }
      Axx.graphics?.applyVisualStyle?.(element, values);
      let icon = null;
      if (values.iconId && element.matches('button,[role="button"]')) {
        const old = element.querySelector(':scope > svg');
        if (old && old.dataset.axxIconId !== values.iconId) {
          icon = old.cloneNode(true);
          const holder = document.createElement('span'); holder.innerHTML = Axx.icons?.renderSvg?.(values.iconId, 20) || '';
          if (holder.firstElementChild) { holder.firstElementChild.dataset.axxIconId = values.iconId; old.replaceWith(holder.firstElementChild); }
        }
      }
      activeVisualTargets.set(element, { attrs, handle, kind, icon, signature });
    };

    if (['material', 'accent', 'light', 'opacity', 'width', 'height', 'offsetX', 'offsetY', 'radius', 'motion', 'fontFamily'].some((key) => key in surface)) {
      applyOne(feature.id === 'magicpen' ? view.querySelector('#mp-toolbar') : panel, surface, `axx-surface-${feature.view}`);
    }
    for (const [selector, values] of Object.entries(surface.components || {})) {
      try { const element = document.querySelector(selector); if (element && view.contains(element)) applyOne(element, values, `axx-component-${feature.view}-${element.id || 'custom'}`); } catch (_) { /* stale or invalid selectors are ignored */ }
    }
    return true;
  }

  function syncRecipes() {
    const theme = Axx.interfaceTheme;
    if (!theme || !Axx.prefs) return;
    const mat = Axx.prefs.get('materials');
    const bg = document.body.style.getPropertyValue('--surface');
    const font = document.getElementById('axx-interface-font')?.value;
    const active = RECIPES.find(r => {
      const c = resolveRecipe(r);
      return r.theme === theme.value && c.accent === theme.accent && c.background === bg &&
        r.shape === mat.buttonShape && r.surface === mat.surfaceMaterial && r.button === mat.buttonMaterial &&
        r.motion === Axx.prefs.get('motion.preset') && (Axx.designLabPreview || !font || r.fontFamily === font) &&
        r.radius === document.documentElement.dataset.axxRadius && r.density === document.documentElement.dataset.axxDensity;
    });
    for (const b of document.querySelectorAll('[data-live-recipe]')) {
      const pressed = String(b.dataset.liveRecipe === active?.id);
      if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
    }
  }

  function recipeButton(r, compact = false) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = compact ? 'dl-recipe-item' : 'axx-chip';
    b.dataset.liveRecipe = r.id;
    b.dataset.sampleShape = r.shape;
    b.setAttribute('aria-pressed', 'false');
    b.title = r.label + ' · ' + r.finish + (r.theme === 'dark' ? ' · Oscuro' : ' · Claro');
    b.setAttribute('aria-label', b.title);
    for (const key of ['accent','background','ink']) b.style.setProperty('--recipe-' + key, r[key]);
    const tile = document.createElement('i');
    tile.className = 'axx-recipe-sample';
    tile.setAttribute('aria-hidden', 'true');
    const name = document.createElement('span');
    name.textContent = r.label;
    b.append(tile, name);
    if (!compact) {
      const finish = document.createElement('small');
      finish.textContent = r.finish;
      b.append(finish);
    }
    return b;
  }

  function applyRecipe(recipeId) {
    const source = RECIPES.find(x => x.id === recipeId);
    if (!source) return false;
    const r = resolveRecipe(source);
    if (!r.accent || !Axx.prefs) return false;
    const preview = Axx.designLabPreview && Axx.prefs.hasTransaction;
    const appearance = { theme: r.theme, accent: r.accent, density: r.density, radius: r.radius };
    if (!preview && Axx.prefs.hasTransaction) return false;
    const tx = preview ? null : Axx.prefs.beginTransaction();
    try {
      Axx.prefs.set('materials', { ...Axx.prefs.get('materials'), surfaceMaterial: r.surface, buttonMaterial: r.button, buttonShape: r.shape });
      Axx.prefs.set('appearance', { ...Axx.prefs.get('appearance'), ...appearance, palette: r.palette, fontFamily: r.fontFamily, illumination: r.illumination }, { recordHistory: false });
      Axx.prefs.set('motion.preset', r.motion, { recordHistory: false });
      if (preview) return true;
      Axx.prefs.commitTransaction(tx);
    } catch (error) {
      if (tx) Axx.prefs.cancelTransaction(tx);
      Axx.companion?.toast?.('No se pudo guardar el estilo.');
      return false;
    }
    Axx.interfaceTheme.commitPalette(r.palette, r.theme);
    Axx.appearance.set(appearance);
    const font = document.getElementById('axx-interface-font');
    if (font) {
      font.value = r.fontFamily;
      font.dispatchEvent(new Event('change', { bubbles: true }));
    }
    Axx.motionStudio?.applyPreset?.(r.motion, { persist: false });
    applyLiveSurfaceMaterial(r.surface, r.shape, r.accent);
    syncRecipes();
    return true;
  }

  function capturePanelState(panel) {
    const c = Axx.companion;
    return {
      panel,
      focus: document.activeElement,
      parent: panel.parentNode,
      next: panel.nextSibling,
      hidden: panel.hidden,
      className: panel.className,
      dataView: panel.getAttribute('data-view'),
      views: Array.from(panel.querySelectorAll('.panel-view')).map((node) => [node, node.hidden]),
      title: document.getElementById('panel-title')?.textContent,
      kicker: document.getElementById('panel-kicker')?.textContent,
      currentFeature: c?.currentFeature,
      panelName: c?.panelName,
      dock: c?.dock ? { family: c.dock.family, level: c.dock.level, selected: c.dock.selected, category: c.dock.category } : null,
    };
  }

  function restorePanelState() {
    const state = labPanelState;
    if (!state) return;
    const { panel, parent, next } = state;
    Axx.designLab?.destroy?.();
    if (parent?.isConnected) parent.insertBefore(panel, next?.parentNode === parent ? next : null);
    panel.className = state.className;
    panel.hidden = state.hidden;
    if (state.dataView === null) panel.removeAttribute('data-view'); else panel.setAttribute('data-view', state.dataView);
    for (const [view, hidden] of state.views) if (view.isConnected) view.hidden = hidden;
    const title = document.getElementById('panel-title'), kicker = document.getElementById('panel-kicker');
    if (title && state.title !== undefined) title.textContent = state.title;
    if (kicker && state.kicker !== undefined) kicker.textContent = state.kicker;
    const c = Axx.companion;
    if (c) {
      c.currentFeature = state.currentFeature;
      c.panelName = state.panelName;
      if (state.dock && c.dock) Object.assign(c.dock, state.dock);
    }
    panel.classList.remove('dl-preview-inert');
    labPanelState = null;
    document.removeEventListener('keydown', onLabKeyDown, true);
    if (labOverlay?.isConnected) labOverlay.remove();
    labOverlay = null;
    labPromise = null;
    applyLiveSurfaceMaterial();
    applySavedSurfaceStyles(true);
    Axx.resident?.schedule?.();
    state.focus?.focus?.({ preventScroll: true });
  }

  async function loadDesignLab() {
    if (labOverlay?.isConnected) { labOverlay.hidden = false; return; }
    const response = await fetch(new URL('design-lab.html', root.location.href));
    if (!response.ok) throw new Error(`No se pudo cargar el Design Lab (${response.status})`);
    const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
    const style = parsed.getElementById('axx-design-lab-styles');
    if (style && !document.getElementById('axx-design-lab-styles')) document.head.append(document.importNode(style, true));
    const template = parsed.querySelector('[data-axx-design-lab-template]');
    if (!template) throw new Error('Plantilla visual de AXX incompleta');
    labOverlay = document.createElement('div');
    labOverlay.id = 'axx-design-lab-modal';
    labOverlay.className = 'axx-lab-overlay';
    labOverlay.setAttribute('role', 'dialog');
    labOverlay.setAttribute('aria-modal', 'true');
    labOverlay.setAttribute('aria-label', 'AXX Design Lab');
    labOverlay.append(document.importNode(template, true));
    document.body.append(labOverlay);
    if (!Axx.designLabModule?.mount) {
      if (!document.querySelector('script[data-axx-design-lab-module]')) {
        const script = document.createElement('script');
        script.src = new URL('scripts/design-lab.js', root.location.href).href;
        script.dataset.axxDesignLabModule = 'true';
        const ready = new Promise((resolve, reject) => { script.onload = resolve; script.onerror = () => reject(new Error('No se pudo cargar el módulo del Design Lab')); });
        document.head.append(script);
        await ready;
      }
    }
    const panel = document.getElementById('panel');
    if (!panel) throw new Error('No existe el panel AXX para previsualizar');
    labPanelState = capturePanelState(panel);
    clearStoredSurfaceStyles();
    Axx.designLabModule.mount(labOverlay, { panel, onClose: restorePanelState });
    document.addEventListener('keydown', onLabKeyDown, true);
    labOverlay.querySelector('#dl-filter')?.focus({ preventScroll: true });
    Axx.resident?.schedule?.();
  }

  function onLabKeyDown(event) {
    if (event.key === 'Tab' && labOverlay?.isConnected) {
      const items = Array.from(labOverlay.querySelectorAll('button,input,textarea,select,a[href],[tabindex]'))
        .filter(el => el.tabIndex >= 0 && !el.disabled && !el.closest('[inert]') && el.getClientRects().length);
      if (items.length && (event.shiftKey ? items[0] : items.at(-1)) === document.activeElement) {
        event.preventDefault();
        (event.shiftKey ? items.at(-1) : items[0]).focus();
      }
    }
    if (event.key === 'Escape' && labOverlay?.isConnected) {
      event.preventDefault(); event.stopImmediatePropagation();
      document.removeEventListener('keydown', onLabKeyDown, true);
      restorePanelState();
    }
  }

  function openDesignLab() {
    if (labPromise) return labPromise;
    labPromise = loadDesignLab().catch((error) => {
      if (labPanelState) restorePanelState();
      else { labOverlay?.remove(); labOverlay = null; }
      labPromise = null;
      console.error('[AXX Design Lab]', error);
      Axx.app?.toast?.(`No se pudo abrir Design Lab: ${error.message}`);
    });
    return labPromise;
  }

  function injectInlineStudioCard() {
    const hosts = [document.getElementById('view-personalize'), document.getElementById('view-settings')].filter(Boolean);
    for (const host of hosts) {
      if (host.querySelector('.axx-live-studio-card')) continue;
      const card = document.createElement('section');
      card.className = 'axx-live-studio-card';
      card.setAttribute('aria-label', 'Personalización visual');
      card.innerHTML =
        '<div class="axx-live-studio-head">' +
          '<div>' +
            '<h3>Estilos de AXX</h3>' +
            '<p>Elige un acabado o ajusta cada detalle en el editor.</p>' +
          '</div>' +
          '<button type="button" class="axx-chip axx-live-lab-cta">Abrir Design Lab</button>' +
        '</div>' +
        '<div class="axx-live-recipe-row"></div>';

      const section = host.querySelector('[data-p7-section="interface"]');
      (section || host).prepend(card);
      card.querySelector('.axx-live-lab-cta')?.addEventListener('click', openDesignLab);
      const row = card.querySelector('.axx-live-recipe-row');
      for (const source of RECIPES) {
        const b = recipeButton(resolveRecipe(source));
        b.addEventListener('click', () => applyRecipe(source.id));
        row.append(b);
      }
      syncRecipes();
    }
  }

  function injectPanelHeaderControls() {
    const head = document.querySelector('#panel .panel-head');
    if (!head || head.querySelector('.axx-panel-lab-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'axx-chip axx-panel-lab-btn';
    btn.title = 'Abrir AXX Design Lab (Ctrl+Alt+D)';
    btn.setAttribute('aria-label', 'Abrir AXX Design Lab');
    btn.textContent = '✦ Design Lab';
    btn.addEventListener('click', (e) => { e.stopPropagation(); openDesignLab(); });

    const maxBtn = document.createElement('button');
    maxBtn.type = 'button';
    maxBtn.className = 'axx-chip axx-panel-max-btn';
    maxBtn.title = 'Maximizar o restaurar panel';
    maxBtn.setAttribute('aria-label', 'Maximizar o restaurar panel');
    maxBtn.textContent = '▢';
    let maximized = false;
    maxBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const panel = document.getElementById('panel');
      if (!panel) return;
      maximized = !maximized;
      panel.classList.toggle('axx-panel-maximized', maximized);
      maxBtn.setAttribute('aria-pressed', String(maximized));
    });

    head.append(btn, maxBtn);
  }

  function injectEightWayResize() {
    const panel = document.getElementById('panel');
    if (!panel || panel.dataset.axxEightWayWired) return;
    panel.dataset.axxEightWayWired = 'true';
    for (const edge of ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw']) {
      const h = document.createElement('div');
      h.className = 'axx-resize-grip';
      h.dataset.edge = edge;
      // Resident Windows owns capture, bounds and the existing per-view layout.
      h.dataset.resizeHandle = edge;
      h.setAttribute('aria-hidden', 'true');
      h.addEventListener('pointerdown', (ev) => {
        if (Axx.resident || Axx.designLabPreview || panel.dataset.windowLocked === 'true') return;
        ev.preventDefault();
        ev.stopPropagation();
        const pid = ev.pointerId;
        const r = panel.getBoundingClientRect();
        const sx = ev.clientX, sy = ev.clientY;
        try { h.setPointerCapture(pid); } catch (_) {}
        const onMove = (m) => {
          if (m.pointerId !== pid) return;
          const dx = m.clientX - sx, dy = m.clientY - sy;
          let left = r.left, top = r.top, w = r.width, ht = r.height;
          if (edge.includes('e')) w = Math.max(300, Math.min(root.innerWidth - 20, r.width + dx));
          if (edge.includes('s')) ht = Math.max(240, Math.min(root.innerHeight - 20, r.height + dy));
          if (edge.includes('w')) { w = Math.max(300, r.width - dx); left = r.right - w; }
          if (edge.includes('n')) { ht = Math.max(240, r.height - dy); top = r.bottom - ht; }
          panel.style.left = Math.round(Math.max(8, left)) + 'px';
          panel.style.top = Math.round(Math.max(8, top)) + 'px';
          panel.style.width = Math.round(w) + 'px';
          panel.style.height = Math.round(ht) + 'px';
          panel.style.maxWidth = 'none';
          panel.style.maxHeight = 'none';
        };
        const onEnd = () => {
          h.removeEventListener('pointermove', onMove);
          h.removeEventListener('pointerup', onEnd);
          h.removeEventListener('pointercancel', onEnd);
          try { h.releasePointerCapture(pid); } catch (_) {}
        };
        h.addEventListener('pointermove', onMove);
        h.addEventListener('pointerup', onEnd);
        h.addEventListener('pointercancel', onEnd);
      });
      panel.appendChild(h);
    }
  }

  function init() {
    if (typeof document === 'undefined') return;
    injectInlineStudioCard();
    injectPanelHeaderControls();
    injectEightWayResize();
    applyLiveSurfaceMaterial();
    Axx.motionStudio?.applyPreset?.(Axx.prefs?.get('motion.preset') || 'spring', { persist: false });
    syncRecipes();
    const companion = Axx.companion;
    if (companion && typeof companion.openFeature === 'function' && !companion.__axxVisualOpenHook) {
      const openFeature = companion.openFeature.bind(companion);
      companion.openFeature = function (...args) {
        const result = openFeature(...args);
        queueMicrotask(() => applySavedSurfaceStyles());
        return result;
      };
      companion.__axxVisualOpenHook = true;
    }
    const panel = document.getElementById('panel');
    if (panel && typeof MutationObserver !== 'undefined') {
      const visualObserver = new MutationObserver(() => applySavedSurfaceStyles());
      visualObserver.observe(panel, { childList: true, subtree: true });
      const pen = document.getElementById('mp-desktop');
      if (pen) visualObserver.observe(pen, { attributes: true, attributeFilter: ['hidden'] });
      for (const studio of panel.querySelectorAll('.axx-code-studio,.axx-acts-studio')) {
        visualObserver.observe(studio, { attributes: true, attributeFilter: ['hidden'], childList: true, subtree: true });
      }
    }
    applySavedSurfaceStyles(true);

    // Sync changes saved in Design Lab iframe immediately via storage event
    root.addEventListener('storage', (ev) => {
      if (ev.key === 'axx.prefs.v1' || ev.key === 'axx.appearance.v1') {
        applyLiveSurfaceMaterial();
      }
    });

    // Global shortcut Ctrl+Alt+D opens AXX Design Lab anywhere
    document.addEventListener('keydown', (ev) => {
      if (ev.ctrlKey && ev.altKey && ev.key.toLowerCase() === 'd') {
        ev.preventDefault();
        openDesignLab();
      }
    });

    if (typeof MutationObserver !== 'undefined' && document.body) {
      const mo = new MutationObserver(() => {
        injectInlineStudioCard();
        injectPanelHeaderControls();
      });
      mo.observe(document.body, { childList: true, subtree: true });
    }
  }

  Axx.liveUiBridge = { openDesignLab, applyRecipe, applyLiveSurfaceMaterial, applySavedSurfaceStyles, recipeButton, syncRecipes, getRecipes: () => RECIPES.map(resolveRecipe) };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
