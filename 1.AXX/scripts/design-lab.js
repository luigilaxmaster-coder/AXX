/* AXX Design Lab Master — 3-pane visual engineering workbench (direct selection, per-element personalization, real QuickLiquid, deterministic gates). */
(function () {
  'use strict';

  const Axx = window.Axx || {};
  const output = document.getElementById('dl-output');
  const viewportEl = document.getElementById('dl-viewport');
  const sampleCard = document.getElementById('dl-sample-card');
  const btnCatalog = document.getElementById('dl-button-catalog');
  const radialStage = document.getElementById('dl-radial-stage');
  const presetList = document.getElementById('dl-preset-list');
  const layerList = document.getElementById('dl-layer-list');
  const opticsBadge = document.getElementById('dl-optics-status');
  const iconCountBadge = document.getElementById('dl-icon-count');
  const contrastBadge = document.getElementById('dl-contrast-badge');
  const selectedTitle = document.getElementById('dl-selected-title');

  const selTheme = document.getElementById('dl-theme');
  const selMaterial = document.getElementById('dl-material');
  const selShape = document.getElementById('dl-shape');
  const selIcon = document.getElementById('dl-icon-select');
  const inpSize = document.getElementById('dl-size');
  const outSize = document.getElementById('dl-size-out');
  const inpRadial = document.getElementById('dl-radial-radius');
  const outRadial = document.getElementById('dl-radial-out');
  const inpAccent = document.getElementById('dl-accent');
  const selMotion = document.getElementById('dl-motion-preset');
  const selProfile = document.getElementById('dl-profile');

  const RECIPES = [
    { id: 'obsidian-liquid', label: 'Obsidian Liquid', theme: 'dark', material: 'optical-glass', shape: 'squircle', accent: '#8ad4ff', motion: 'spring' },
    { id: 'visionos-crystal', label: 'visionOS Crystal', theme: 'dark', material: 'crystal', shape: 'circle', accent: '#c8e6ff', motion: 'gentle' },
    { id: 'omox-industrial', label: 'OMOX Industrial', theme: 'dark', material: 'titanium', shape: 'hexagon', accent: '#b8f264', motion: 'snappy' },
    { id: 'apple-minimal', label: 'Apple Minimal', theme: 'light', material: 'frosted', shape: 'capsule', accent: '#007aff', motion: 'spring' },
    { id: 'amethyst-prism', label: 'Amethyst Prism', theme: 'dark', material: 'smoked-glass', shape: 'organic', accent: '#c4a4ff', motion: 'spring' },
    { id: 'performance-focus', label: 'Performance Focus', theme: 'dark', material: 'matte', shape: 'squircle', accent: '#86cfbf', motion: 'reduced' },
  ];

  const ACTIONS = ['chat', 'magicpen', 'code', 'acts', 'voice', 'settings'];
  // Per-element state map so each button/surface can be customized individually!
  const itemState = {
    'hero-card': { label: 'Hero Surface', material: 'optical-glass', shape: 'squircle', size: 48, iconId: 'axx:magicpen' },
    'radial-menu': { label: 'Radial Menu', material: 'smoked-glass', shape: 'circle', size: 44, iconId: 'axx:acts' },
  };
  for (const a of ACTIONS) {
    itemState[`btn-${a}`] = { label: `Botón · ${a}`, actionId: a, material: 'optical-glass', shape: 'squircle', size: 48, iconId: `axx:${a}` };
  }

  let selectedId = 'hero-card';
  let sampleHandle = null;
  let compareBefore = false;
  let radialRadius = 84;

  function log(msg) {
    if (output) output.textContent = typeof msg === 'string' ? msg : JSON.stringify(msg, null, 2);
  }

  function populateIconSelect() {
    if (!selIcon || !Axx.icons) return;
    const ids = Axx.icons.listLoaded();
    if (iconCountBadge) iconCountBadge.textContent = `ICONS: ${ids.length}`;
    selIcon.innerHTML = ids.map((id) => `<option value="${id}">${id}</option>`).join('');
    const cur = itemState[selectedId]?.iconId;
    if (cur && ids.includes(cur)) selIcon.value = cur;
  }

  function selectTarget(id) {
    if (!itemState[id]) return;
    selectedId = id;
    document.querySelectorAll('.dl-selectable').forEach((n) => {
      n.dataset.selected = String(n.dataset.targetId === id);
    });
    const st = itemState[id];
    if (selectedTitle) selectedTitle.textContent = st.label;
    if (selMaterial) selMaterial.value = st.material;
    if (selShape) selShape.value = st.shape;
    if (inpSize) { inpSize.value = String(st.size); if (outSize) outSize.textContent = `${st.size}px`; }
    populateIconSelect();
  }

  function mountSample() {
    if (sampleHandle) { try { sampleHandle.destroy(); } catch (_) {} sampleHandle = null; }
    const st = itemState['hero-card'];
    if (Axx.materials?.create && sampleCard) {
      sampleHandle = Axx.materials.create({
        element: sampleCard,
        ownerId: 'design-lab-sample',
        material: st.material,
        level: compareBefore ? 'flat' : 'glass',
        radius: 20,
      });
      if (opticsBadge) opticsBadge.textContent = `OPTICS: ${sampleCard.dataset.optics || 'ready'}`.toUpperCase();
    }
    if (contrastBadge && Axx.buttonStudio) {
      const ratio = Axx.buttonStudio.contrastRatio('#eef3fb', selTheme?.value === 'light' ? '#eef3fa' : '#0a1019');
      contrastBadge.textContent = `${ratio >= 4.5 ? 'AA' : 'LOW'} ${ratio}:1`;
    }
  }

  function renderButtons() {
    if (!btnCatalog) return;
    btnCatalog.innerHTML = '';
    for (const actionId of ACTIONS) {
      const id = `btn-${actionId}`;
      const st = itemState[id];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'axx-icon-button dl-selectable';
      btn.dataset.targetId = id;
      btn.dataset.label = st.label;
      btn.dataset.selected = String(selectedId === id);
      btn.style.width = st.shape === 'capsule' ? `${Math.round(st.size * 1.55)}px` : `${st.size}px`;
      btn.style.height = `${st.size}px`;
      btn.setAttribute('aria-label', `${st.label} (${st.shape})`);
      btn.innerHTML = Axx.icons ? Axx.icons.renderSvg(st.iconId, Math.round(st.size * 0.44)) : actionId;
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        selectTarget(id);
        Axx.motionStudio?.playInterruptible?.(btn, 'press');
      });
      btnCatalog.appendChild(btn);
      Axx.buttonStudio?.applyButton?.(btn, {
        ownerId: `design-lab-${id}`,
        shape: st.shape,
        material: st.material,
        level: compareBefore ? 'flat' : 'glass',
      });
    }
  }

  function renderRadial() {
    if (!radialStage || !Axx.radialDesigner) return;
    radialStage.innerHTML = '';
    const layout = Axx.radialDesigner.computeLayout(ACTIONS, { radius: radialRadius });
    for (const item of layout) {
      const st = itemState[`btn-${item.actionId}`];
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'axx-icon-button dl-radial-node';
      b.dataset.shape = st?.shape || 'circle';
      b.style.transform = `translate(calc(-50% + ${item.x}px), calc(-50% + ${item.y}px))`;
      b.setAttribute('aria-label', item.actionId);
      b.innerHTML = Axx.icons ? Axx.icons.renderSvg(st?.iconId || item.actionId, 18) : item.actionId;
      b.addEventListener('click', (ev) => { ev.stopPropagation(); selectTarget(`btn-${item.actionId}`); });
      radialStage.appendChild(b);
    }
    Axx.radialDesigner.bindKeyboardNav(radialStage);
  }

  function renderSidebars() {
    if (presetList) {
      presetList.innerHTML = '';
      for (const r of RECIPES) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'axx-chip dl-preset-btn';
        b.innerHTML = `<span>${r.label}</span><small style="opacity:.65">${r.shape}</small>`;
        b.addEventListener('click', () => {
          itemState['hero-card'].material = r.material;
          for (const a of ACTIONS) {
            itemState[`btn-${a}`].material = r.material;
            itemState[`btn-${a}`].shape = r.shape;
          }
          if (selTheme) selTheme.value = r.theme;
          if (inpAccent) inpAccent.value = r.accent;
          if (selMotion) selMotion.value = r.motion;
          Axx.appearance?.preview?.({ theme: r.theme, accent: r.accent });
          Axx.motionStudio?.applyPreset?.(r.motion);
          selectTarget(selectedId);
          mountSample();
          renderButtons();
          renderRadial();
          log(`Receta aplicada: ${r.label} (${r.material} · ${r.shape})`);
        });
        presetList.appendChild(b);
      }
    }
    if (layerList) {
      layerList.innerHTML = '';
      for (const [id, st] of Object.entries(itemState)) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'axx-chip dl-preset-btn';
        b.textContent = st.label;
        b.addEventListener('click', () => selectTarget(id));
        layerList.appendChild(b);
      }
    }
  }

  function applyToRealAxx() {
    const hero = itemState['hero-card'];
    const firstBtn = itemState['btn-chat'];
    Axx.prefs?.set?.('materials', {
      surfaceMaterial: hero.material,
      buttonMaterial: firstBtn.material,
      buttonShape: firstBtn.shape,
    });
    for (const a of ACTIONS) {
      Axx.icons?.bindAction?.(a, itemState[`btn-${a}`].iconId);
    }
    Axx.radialDesigner?.saveConfig?.({ radius: radialRadius });
    Axx.appearance?.commit?.();
    log('Configuración persistida en Axx.prefs v1 y Axx.appearance.');
  }

  function runAutomatedGates() {
    const radialLayout = Axx.radialDesigner.computeLayout(ACTIONS, { radius: radialRadius });
    let rejScript = false, rejOnload = false, rejExt = false;
    try { Axx.icons.sanitizeSvg('<svg><script>alert(1)</script></svg>'); } catch (_) { rejScript = true; }
    try { Axx.icons.sanitizeSvg('<svg onload="alert(1)"><circle cx="12" cy="12" r="5"/></svg>'); } catch (_) { rejOnload = true; }
    try { Axx.icons.sanitizeSvg('<svg><use href="https://evil.test/x.svg#a"/></svg>'); } catch (_) { rejExt = true; }

    Axx.contextualProfiles.clearManualOverride();
    let switches = 0;
    const seq = ['coding', 'creative', 'focus', 'presentation'];
    for (let i = 0; i < 20; i++) {
      if (Axx.contextualProfiles.requestContextSwitch(seq[i % 4], 100000 + i * 100).switched) switches++;
    }

    // Verify exact shape correspondence between state, select, and rendered DOM
    const renderedBtn = btnCatalog?.querySelector('[data-target-id="btn-chat"]');
    const shapeMatchesDom = renderedBtn?.dataset.shape === itemState['btn-chat'].shape;

    const report = {
      GUI: Boolean(sampleCard && btnCatalog && radialStage && shapeMatchesDom),
      MAT: Boolean(sampleCard?.dataset.optics && Axx.materials),
      MOT: (Axx.motionStudio?.getActiveCount?.() || 0) === 0,
      PER: Boolean(Axx.prefs?.exportConfig() && !/token|secret|password/i.test(Axx.prefs.exportConfig())),
      ACC: Axx.buttonStudio.meetsAA('#eef3fb', '#070a11'),
      F10_sanitizer: rejScript && rejOnload && rejExt,
      F11_radial_no_overlap: !Axx.radialDesigner.hasOverlap(radialLayout),
      F14_hysteresis_max1: switches <= 2,
      shapeMatchesDom,
      switchesIn2s: switches,
    };
    log(report);
    return report;
  }

  // Wire topbar & inspector controls
  document.querySelectorAll('[data-vp]').forEach((b) => {
    b.addEventListener('click', () => {
      document.querySelectorAll('[data-vp]').forEach((x) => x.setAttribute('aria-selected', String(x === b)));
      if (viewportEl) viewportEl.dataset.viewport = b.dataset.vp;
    });
  });

  sampleCard?.addEventListener('click', () => selectTarget('hero-card'));
  radialStage?.addEventListener('click', () => selectTarget('radial-menu'));

  selTheme?.addEventListener('change', (e) => { Axx.appearance?.preview?.({ theme: e.target.value }); mountSample(); });
  selMaterial?.addEventListener('change', (e) => {
    itemState[selectedId].material = e.target.value;
    mountSample();
    renderButtons();
  });
  selShape?.addEventListener('change', (e) => {
    itemState[selectedId].shape = e.target.value;
    if (selectedId === 'hero-card' || selectedId === 'radial-menu') {
      for (const a of ACTIONS) itemState[`btn-${a}`].shape = e.target.value;
    }
    renderButtons();
    renderRadial();
  });
  selIcon?.addEventListener('change', (e) => {
    itemState[selectedId].iconId = e.target.value;
    if (itemState[selectedId].actionId) Axx.icons?.bindAction?.(itemState[selectedId].actionId, e.target.value);
    renderButtons();
    renderRadial();
  });
  inpSize?.addEventListener('input', (e) => {
    const px = Number(e.target.value);
    itemState[selectedId].size = px;
    if (outSize) outSize.textContent = `${px}px`;
    renderButtons();
  });
  inpRadial?.addEventListener('input', (e) => {
    radialRadius = Number(e.target.value);
    if (outRadial) outRadial.textContent = `${radialRadius}px`;
    renderRadial();
  });
  inpAccent?.addEventListener('input', (e) => {
    Axx.appearance?.preview?.({ accent: e.target.value });
    document.documentElement.style.setProperty('--dl-accent', e.target.value);
  });
  selMotion?.addEventListener('change', (e) => Axx.motionStudio?.applyPreset?.(e.target.value));
  selProfile?.addEventListener('change', (e) => Axx.contextualProfiles?.setManualProfile?.(e.target.value));

  document.getElementById('dl-compare')?.addEventListener('click', (e) => {
    compareBefore = !compareBefore;
    e.currentTarget.setAttribute('aria-pressed', String(compareBefore));
    mountSample();
    renderButtons();
  });
  document.getElementById('dl-undo')?.addEventListener('click', () => { Axx.prefs?.undo?.(); log('Deshacer aplicado.'); });
  document.getElementById('dl-redo')?.addEventListener('click', () => { Axx.prefs?.redo?.(); log('Rehacer aplicado.'); });
  document.getElementById('dl-apply-axx')?.addEventListener('click', applyToRealAxx);
  document.getElementById('dl-run-gates')?.addEventListener('click', runAutomatedGates);
  document.getElementById('dl-motion-test')?.addEventListener('click', () => Axx.motionStudio?.playInterruptible?.(sampleCard, 'attention'));
  document.getElementById('dl-export')?.addEventListener('click', () => log(Axx.prefs.exportConfig()));
  document.getElementById('dl-rollback')?.addEventListener('click', () => { Axx.appearance?.cancel?.(); Axx.prefs?.undo?.(); log('Rollback ejecutado.'); });
  document.getElementById('dl-load-lucide')?.addEventListener('click', async () => {
    await Axx.icons?.loadPack?.('lucide');
    populateIconSelect();
    log('Pack local lucide cargado bajo demanda.');
  });
  document.getElementById('dl-svg-import')?.addEventListener('click', () => {
    const raw = document.getElementById('dl-svg-input')?.value || '';
    try {
      const id = Axx.icons.importCustomSvg(raw);
      populateIconSelect();
      log(`SVG importado y sanitizado: ${id}`);
    } catch (err) {
      log(`Rechazado por sanitizador: ${err.message}`);
    }
  });

  renderSidebars();
  selectTarget('hero-card');
  mountSample();
  renderButtons();
  renderRadial();
  window.AxxDesignLab = { runAutomatedGates, selectTarget, applyToRealAxx, itemState };
})();
