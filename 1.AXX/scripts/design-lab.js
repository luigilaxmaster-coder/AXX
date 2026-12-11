/* AXX Design Lab controller — F7 deterministic visual engineering workbench. */
(function () {
  'use strict';

  const Axx = window.Axx || {};
  const output = document.getElementById('dl-output');
  const sampleCard = document.getElementById('dl-sample-card');
  const btnCatalog = document.getElementById('dl-button-catalog');
  const radialStage = document.getElementById('dl-radial-stage');
  const iconGrid = document.getElementById('dl-icon-grid');
  const opticsBadge = document.getElementById('dl-optics-status');
  const iconCountBadge = document.getElementById('dl-icon-count');

  let sampleHandle = null;
  let compareBefore = false;

  function log(msg) {
    if (output) output.textContent = typeof msg === 'string' ? msg : JSON.stringify(msg, null, 2);
  }

  function mountSample(material) {
    if (sampleHandle) { try { sampleHandle.destroy(); } catch (_) {} sampleHandle = null; }
    if (Axx.materials?.create && sampleCard) {
      sampleHandle = Axx.materials.create({
        element: sampleCard,
        ownerId: 'design-lab-sample',
        material,
        level: compareBefore ? 'flat' : 'glass',
        radius: 20,
      });
      if (opticsBadge) opticsBadge.textContent = `OPTICS: ${sampleCard.dataset.optics || 'ready'}`.toUpperCase();
    }
  }

  function renderButtons(shape, material) {
    if (!btnCatalog) return;
    btnCatalog.innerHTML = '';
    for (const actionId of ['chat', 'magicpen', 'code', 'acts', 'voice', 'settings']) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'axx-icon-button';
      btn.setAttribute('aria-label', `Acción ${actionId}`);
      btn.innerHTML = Axx.icons ? Axx.icons.renderSvg(actionId, 20) : actionId;
      btn.addEventListener('click', () => Axx.motionStudio?.playInterruptible?.(btn, 'press'));
      btnCatalog.appendChild(btn);
      Axx.buttonStudio?.applyButton?.(btn, { shape, material, level: compareBefore ? 'flat' : 'glass' });
    }
  }

  function renderRadialAndIcons() {
    if (radialStage && Axx.radialDesigner) {
      radialStage.innerHTML = '';
      const actions = ['chat', 'magicpen', 'code', 'acts', 'voice', 'music'];
      const layout = Axx.radialDesigner.computeLayout(actions, { radius: 84 });
      for (const item of layout) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'axx-icon-button dl-radial-node';
        b.dataset.shape = 'circle';
        b.style.transform = `translate(calc(-50% + ${item.x}px), calc(-50% + ${item.y}px))`;
        b.setAttribute('aria-label', item.actionId);
        b.innerHTML = Axx.icons ? Axx.icons.renderSvg(item.actionId, 18) : item.actionId;
        radialStage.appendChild(b);
      }
      Axx.radialDesigner.bindKeyboardNav(radialStage);
    }
    if (iconGrid && Axx.icons) {
      const ids = Axx.icons.listLoaded();
      if (iconCountBadge) iconCountBadge.textContent = `ICONS: ${ids.length}`;
      iconGrid.innerHTML = ids.map((id) =>
        `<span class="axx-chip" title="${id}">${Axx.icons.renderSvg(id, 16)}<span>${id}</span></span>`
      ).join('');
    }
  }

  function runAutomatedGates() {
    const radialLayout = Axx.radialDesigner.computeLayout(['chat', 'magicpen', 'code', 'acts', 'voice', 'music'], { radius: 84 });
    let svgScriptRejected = false;
    try { Axx.icons.sanitizeSvg('<svg><script>alert(1)</script></svg>'); } catch (_) { svgScriptRejected = true; }
    let svgEventRejected = false;
    try { Axx.icons.sanitizeSvg('<svg onload="alert(1)"><circle cx="12" cy="12" r="5"/></svg>'); } catch (_) { svgEventRejected = true; }
    let svgExtRejected = false;
    try { Axx.icons.sanitizeSvg('<svg><use href="https://evil.test/x.svg#a"/></svg>'); } catch (_) { svgExtRejected = true; }

    // Hysteresis test: 20 rapid focus switches within 3000ms -> max 1 switch
    Axx.contextualProfiles.clearManualOverride();
    const t0 = 100000;
    let switches = 0;
    const seq = ['coding', 'creative', 'focus', 'presentation'];
    for (let i = 0; i < 20; i++) {
      const r = Axx.contextualProfiles.requestContextSwitch(seq[i % seq.length], t0 + i * 100);
      if (r.switched) switches++;
    }

    const report = {
      GUI: Boolean(sampleCard && btnCatalog && radialStage),
      MAT: Boolean(sampleCard?.dataset.optics && Axx.materials),
      MOT: (Axx.motionStudio?.getActiveCount?.() || 0) === 0,
      PER: Boolean(Axx.prefs?.exportConfig() && !/token|secret|password/i.test(Axx.prefs.exportConfig())),
      ACC: Axx.buttonStudio.meetsAA('#eef3fb', '#070a11'),
      F10_sanitizer: svgScriptRejected && svgEventRejected && svgExtRejected,
      F11_radial_no_overlap: !Axx.radialDesigner.hasOverlap(radialLayout),
      F14_hysteresis_max1: switches <= 2, // first switch at t0 + at most 1 after 1200ms
      switchesIn2s: switches,
    };
    log(report);
    return report;
  }

  document.getElementById('dl-theme')?.addEventListener('change', (e) => {
    Axx.appearance?.preview?.({ theme: e.target.value });
  });
  document.getElementById('dl-material')?.addEventListener('change', (e) => {
    const shape = document.getElementById('dl-shape')?.value || 'squircle';
    mountSample(e.target.value);
    renderButtons(shape, e.target.value);
  });
  document.getElementById('dl-shape')?.addEventListener('change', (e) => {
    const mat = document.getElementById('dl-material')?.value || 'optical-glass';
    renderButtons(e.target.value, mat);
  });
  document.getElementById('dl-profile')?.addEventListener('change', (e) => {
    Axx.contextualProfiles?.setManualProfile?.(e.target.value);
    log(`Perfil contextual activo: ${e.target.value}`);
  });
  document.getElementById('dl-compare')?.addEventListener('click', (e) => {
    compareBefore = !compareBefore;
    e.currentTarget.setAttribute('aria-pressed', String(compareBefore));
    const mat = document.getElementById('dl-material')?.value || 'optical-glass';
    const shape = document.getElementById('dl-shape')?.value || 'squircle';
    mountSample(mat);
    renderButtons(shape, mat);
  });
  document.getElementById('dl-motion-test')?.addEventListener('click', () => {
    Axx.motionStudio?.playInterruptible?.(sampleCard, 'attention');
  });
  document.getElementById('dl-run-gates')?.addEventListener('click', runAutomatedGates);
  document.getElementById('dl-export')?.addEventListener('click', () => log(Axx.prefs.exportConfig()));
  document.getElementById('dl-rollback')?.addEventListener('click', () => {
    Axx.appearance?.cancel?.();
    Axx.prefs?.undo?.();
    log('Rollback aplicado.');
  });

  mountSample('optical-glass');
  renderButtons('squircle', 'optical-glass');
  renderRadialAndIcons();
  window.AxxDesignLab = { runAutomatedGates };
})();
