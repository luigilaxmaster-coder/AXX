/* AXX Live UI Bridge — Mounts the 3-Pane Design Lab Master, Quick Recipe Studio,
 * 8-Way Resize Handles, Window Controls, and Live Optical Materiality directly inside AXX.
 */
(function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  if (Axx.liveUiBridge) return;

  const RECIPES = [
    { id: 'obsidian-liquid', label: 'Obsidian Liquid', theme: 'dark', surface: 'smoked-glass', button: 'optical-glass', shape: 'squircle', accent: '#8ad4ff', motion: 'spring' },
    { id: 'visionos-crystal', label: 'visionOS Crystal', theme: 'dark', surface: 'crystal', button: 'crystal', shape: 'circle', accent: '#c8e6ff', motion: 'gentle' },
    { id: 'omox-industrial', label: 'OMOX Industrial', theme: 'dark', surface: 'obsidian', button: 'titanium', shape: 'hexagon', accent: '#b8f264', motion: 'snappy' },
    { id: 'apple-minimal', label: 'Apple Minimal', theme: 'light', surface: 'frosted', button: 'frosted', shape: 'capsule', accent: '#007aff', motion: 'spring' },
    { id: 'amethyst-prism', label: 'Amethyst Prism', theme: 'dark', surface: 'smoked-glass', button: 'optical-glass', shape: 'organic', accent: '#c4a4ff', motion: 'spring' },
    { id: 'performance-focus', label: 'Performance', theme: 'dark', surface: 'matte', button: 'outline', shape: 'squircle', accent: '#86cfbf', motion: 'reduced' },
  ];

  let labOverlay = null;
  let activeRecipeId = 'obsidian-liquid';

  function applyLiveSurfaceMaterial(surfaceMat, buttonShape, accent) {
    const mat = surfaceMat || Axx.prefs?.get?.('materials.surfaceMaterial') || 'smoked-glass';
    const shape = buttonShape || Axx.prefs?.get?.('materials.buttonShape') || 'squircle';
    if (accent && /^#[0-9a-f]{6}$/i.test(accent)) {
      document.documentElement.style.setProperty('--axx-accent', accent);
      document.documentElement.style.setProperty('--accent', accent);
    }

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

  function applyRecipe(recipeId) {
    const r = RECIPES.find((x) => x.id === recipeId) || RECIPES[0];
    activeRecipeId = r.id;
    Axx.prefs?.set?.('materials', { surfaceMaterial: r.surface, buttonMaterial: r.button, buttonShape: r.shape });
    Axx.appearance?.set?.({ theme: r.theme, accent: r.accent });
    Axx.motionStudio?.applyPreset?.(r.motion);
    applyLiveSurfaceMaterial(r.surface, r.shape, r.accent);
    document.querySelectorAll('[data-live-recipe]').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.liveRecipe === r.id));
    });
  }

  function openDesignLab() {
    if (labOverlay && labOverlay.isConnected) {
      labOverlay.hidden = false;
      return;
    }
    labOverlay = document.createElement('div');
    labOverlay.id = 'axx-design-lab-modal';
    labOverlay.className = 'axx-lab-overlay';
    labOverlay.setAttribute('role', 'dialog');
    labOverlay.setAttribute('aria-label', 'AXX Design Lab Master');
    labOverlay.innerHTML =
      '<div class="axx-lab-frame">' +
        '<div class="axx-lab-bar">' +
          '<span class="axx-badge" data-tone="accent">AXX DESIGN LAB MASTER · v0.24.1</span>' +
          '<span style="font-size:12px;color:var(--axx-ink-soft);margin-left:8px;">Editor visual en vivo (QuickLiquid 0.2.0 · F0–F14)</span>' +
          '<button type="button" class="axx-chip" id="axx-lab-close" style="margin-left:auto;min-height:30px;padding:4px 12px;">Cerrar ✕</button>' +
        '</div>' +
        '<iframe src="design-lab.html" title="AXX Design Lab Master" class="axx-lab-iframe"></iframe>' +
      '</div>';
    document.body.appendChild(labOverlay);
    labOverlay.querySelector('#axx-lab-close')?.addEventListener('click', () => {
      labOverlay.hidden = true;
      applyLiveSurfaceMaterial();
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && labOverlay && !labOverlay.hidden) {
        labOverlay.hidden = true;
        applyLiveSurfaceMaterial();
      }
    });
  }

  function injectInlineStudioCard() {
    const hosts = [document.getElementById('view-personalize'), document.getElementById('view-settings')].filter(Boolean);
    for (const host of hosts) {
      if (host.querySelector('.axx-live-studio-card')) continue;
      const card = document.createElement('section');
      card.className = 'axx-live-studio-card';
      card.setAttribute('data-material', 'smoked-glass');
      const recipeBtns = RECIPES.map((r) =>
        `<button type="button" class="axx-chip" data-live-recipe="${r.id}" aria-pressed="${r.id === activeRecipeId}">${r.label}</button>`
      ).join('');
      card.innerHTML =
        '<div class="axx-live-studio-head">' +
          '<div>' +
            '<span class="axx-badge" data-tone="accent">GRAPHICS EVOLUTION · v0.24.1</span>' +
            '<h3>AXX Design Lab &amp; Optical Studio</h3>' +
            '<p>Cambia recetas visuales, materiales QuickLiquid, formas de botones e iconos en tiempo real.</p>' +
          '</div>' +
          '<button type="button" class="axx-chip axx-live-lab-cta" aria-selected="true">✦ Abrir Design Lab (3 paneles)</button>' +
        '</div>' +
        `<div class="axx-live-recipe-row">${recipeBtns}</div>`;

      host.prepend(card);
      card.querySelector('.axx-live-lab-cta')?.addEventListener('click', openDesignLab);
      card.querySelectorAll('[data-live-recipe]').forEach((b) => {
        b.addEventListener('click', () => applyRecipe(b.dataset.liveRecipe));
      });
    }
  }

  function injectPanelHeaderControls() {
    const head = document.querySelector('#panel .panel-head');
    if (!head || head.querySelector('.axx-panel-lab-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'axx-chip axx-panel-lab-btn';
    btn.title = 'Abrir AXX Design Lab Master (Ctrl+Alt+D)';
    btn.setAttribute('aria-label', 'Abrir AXX Design Lab Master');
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
      h.setAttribute('aria-hidden', 'true');
      h.addEventListener('pointerdown', (ev) => {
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

    // Sync changes saved in Design Lab iframe immediately via storage event
    root.addEventListener('storage', (ev) => {
      if (ev.key === 'axx.prefs.v1' || ev.key === 'axx.appearance.v1') {
        applyLiveSurfaceMaterial();
      }
    });

    // Global shortcut Ctrl+Alt+D opens AXX Design Lab Master anywhere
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

  Axx.liveUiBridge = { openDesignLab, applyRecipe, applyLiveSurfaceMaterial };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
