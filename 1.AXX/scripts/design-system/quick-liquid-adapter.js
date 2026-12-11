/**
 * AXX — Optical Spatial Intelligence · Centralized QuickLiquid 0.2.0 Adapter (`Axx.opticalUI`)
 *
 * Manages real QuickLiquid instances (`LiquidGlassEngine`, `LiquidInteractive`,
 * `LiquidTabBar`, `LiquidSwitch`, `LiquidPopover`, `LiquidMorphModal`,
 * `AnimationScheduler`) with:
 * - Selective optical distribution (never refracts Monaco, Magic Pen 3D canvas, or raw data tables)
 * - 5 Graphic Quality Profiles (`efficiency`, `balanced`, `quality`, `ultra`, `automatic`)
 *   synchronized with `Axx.performance` (`ACTIVE`, `AMBIENT`, `IDLE`, `BACKGROUND`, `RECOVERY`)
 * - Automatic suspension & resource cleanup on offscreen/hidden/removed elements
 * - Dynamic synchronization with AXX's 9 canonical avatar palettes & light/dark theme
 * - Real WebView2 / Chromium SVG backdrop-filter refraction probe with clean fallback
 * - Accessibility compliance (`prefers-reduced-motion`, `prefers-reduced-transparency`, `body.motion-reduced`)
 */
(function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  if (Axx.opticalUI) return;

  const STORAGE_KEY = 'axx.optical.quality.profile';
  const VALID_PROFILES = Object.freeze(['efficiency', 'balanced', 'quality', 'ultra', 'automatic']);

  /** Graphic quality profile budgets */
  const QUALITY_PROFILES = Object.freeze({
    efficiency: Object.freeze({
      id: 'efficiency',
      label: 'Efficiency',
      glassQuality: 'low',
      refractionMode: 'css',
      maxLiveLenses: 2,
      enableInteractive: false,
      enableTabBar: true,
      cursorTracking: false,
      chromaticAberration: 0,
      refractionStrength: 0,
    }),
    balanced: Object.freeze({
      id: 'balanced',
      label: 'Balanced',
      glassQuality: 'medium',
      refractionMode: 'auto',
      maxLiveLenses: 6,
      enableInteractive: true,
      enableTabBar: true,
      cursorTracking: true,
      chromaticAberration: 0.14,
      refractionStrength: 18,
    }),
    quality: Object.freeze({
      id: 'quality',
      label: 'Quality',
      glassQuality: 'high',
      refractionMode: 'auto',
      maxLiveLenses: 10,
      enableInteractive: true,
      enableTabBar: true,
      cursorTracking: true,
      chromaticAberration: 0.24,
      refractionStrength: 24,
    }),
    ultra: Object.freeze({
      id: 'ultra',
      label: 'Ultra',
      glassQuality: 'ultra',
      refractionMode: 'auto',
      maxLiveLenses: 14,
      enableInteractive: true,
      enableTabBar: true,
      cursorTracking: true,
      chromaticAberration: 0.32,
      refractionStrength: 28,
    }),
  });

  /**
   * Selective surface presets tailored to AXX's component taxonomy.
   * Hero/floating chrome gets optical refraction; professional/dense panels stay distortion-free.
   */
  const SURFACE_ROLES = Object.freeze({
    notch: {
      material: 'regular',
      blur: 24,
      saturation: 175,
      bezelWidth: 16,
      thickness: 0.72,
      ior: 1.48,
      edgeHighlight: 0.42,
      specularStrength: 0.48,
      hoverLighting: true,
      parallax: false,
      inertia: true,
      elevation: 18,
      noiseOpacity: 0.018,
      borderRadius: 24,
      priority: 10,
    },
    dock: {
      material: 'thin',
      blur: 22,
      saturation: 170,
      bezelWidth: 14,
      thickness: 0.65,
      ior: 1.46,
      edgeHighlight: 0.38,
      specularStrength: 0.44,
      hoverLighting: true,
      parallax: false,
      inertia: true,
      elevation: 16,
      noiseOpacity: 0.015,
      borderRadius: 22,
      priority: 9,
    },
    commandbar: {
      material: 'thin',
      blur: 20,
      saturation: 165,
      bezelWidth: 12,
      thickness: 0.58,
      ior: 1.45,
      edgeHighlight: 0.36,
      specularStrength: 0.42,
      hoverLighting: true,
      parallax: false,
      inertia: true,
      elevation: 14,
      noiseOpacity: 0.014,
      borderRadius: 18,
      priority: 8,
    },
    popover: {
      material: 'regular',
      blur: 22,
      saturation: 165,
      bezelWidth: 12,
      thickness: 0.6,
      ior: 1.46,
      edgeHighlight: 0.34,
      specularStrength: 0.36,
      hoverLighting: false,
      parallax: false,
      inertia: false,
      elevation: 20,
      noiseOpacity: 0.012,
      borderRadius: 16,
      priority: 7,
    },
    widget: {
      material: 'thick',
      blur: 24,
      saturation: 160,
      bezelWidth: 14,
      thickness: 0.68,
      ior: 1.45,
      edgeHighlight: 0.32,
      specularStrength: 0.34,
      hoverLighting: true,
      parallax: false,
      inertia: true,
      elevation: 14,
      noiseOpacity: 0.016,
      borderRadius: 20,
      priority: 6,
    },
    modal: {
      material: 'thick',
      blur: 26,
      saturation: 155,
      bezelWidth: 16,
      thickness: 0.7,
      ior: 1.44,
      edgeHighlight: 0.3,
      specularStrength: 0.32,
      hoverLighting: false,
      parallax: false,
      inertia: false,
      elevation: 24,
      noiseOpacity: 0.014,
      borderRadius: 24,
      priority: 5,
    },
  });

  /** Selectors strictly excluded from optical refraction for legibility & 3D fidelity */
  const NO_REFRACT_SELECTOR = [
    '[data-osi-no-refract="true"]',
    '#mp-canvas',
    '.mp-scene-canvas',
    '.monaco-editor',
    '.axx-code-studio',
    'pre',
    'code',
    'table',
  ].join(',');

  let selectedProfile = 'automatic';
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (VALID_PROFILES.includes(saved)) selectedProfile = saved;
  } catch (_) {}

  let suspended = false;
  let webView2ProbeResult = null;
  const surfaces = new Map();       // HTMLElement -> { role, config, engine, visible, active }
  const interactives = new Map();   // HTMLElement -> LiquidInteractive instance
  const tabBars = new Map();        // HTMLElement -> { controller, items }
  const listeners = new Set();

  let intersectionObserver = null;
  let mutationObserver = null;
  let scanTimer = null;

  function getQL() {
    return root.QuickLiquid || null;
  }

  function prefersReducedMotion() {
    try {
      if (document.body?.classList.contains('motion-reduced')) return true;
      return Boolean(root.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  function prefersReducedTransparency() {
    try {
      return Boolean(root.matchMedia?.('(prefers-reduced-transparency: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  function currentAppearance() {
    const t = document.body?.dataset?.uiTheme;
    if (t === 'light') return 'light';
    if (t === 'dark') return 'dark';
    return 'dark';
  }

  function detectHardwareTier() {
    try {
      const cores = navigator.hardwareConcurrency || 4;
      const mem = navigator.deviceMemory || 8;
      if (cores >= 12 && mem >= 16) return 'quality';
      if (cores >= 6 && mem >= 8) return 'balanced';
      return 'efficiency';
    } catch (_) {
      return 'balanced';
    }
  }

  function resolveEffectiveBudget() {
    if (prefersReducedTransparency()) return QUALITY_PROFILES.efficiency;
    if (selectedProfile !== 'automatic' && QUALITY_PROFILES[selectedProfile]) {
      return QUALITY_PROFILES[selectedProfile];
    }
    const baseTier = detectHardwareTier();
    const perfName = Axx.performance?.getProfile?.()?.name || 'ACTIVE';
    if (perfName === 'BACKGROUND' || perfName === 'RECOVERY') {
      return QUALITY_PROFILES.efficiency;
    }
    if (perfName === 'IDLE') {
      return QUALITY_PROFILES.efficiency;
    }
    if (perfName === 'AMBIENT' && baseTier === 'quality') {
      return QUALITY_PROFILES.balanced;
    }
    return QUALITY_PROFILES[baseTier] || QUALITY_PROFILES.balanced;
  }

  /**
   * Native capability probe for SVG displacement backdrop-filter in Chromium / WebView2.
   * Note: In transparent desktop overlay windows, CSS backdrop-filter refracts within the
   * WebView2 compositing surface; external OS windows behind a transparent HWND are not
   * guaranteed to be sampled by SVG displacement filters.
   */
  function probeWebView2Refraction() {
    if (webView2ProbeResult) return webView2ProbeResult;
    const isWebView2 = typeof navigator !== 'undefined' && /Edg\//.test(navigator.userAgent || '') && Boolean(root.__TAURI__ || root.__TAURI_INTERNALS__);
    let cssBackdrop = false;
    let svgFilterBackdrop = false;
    try {
      cssBackdrop = Boolean(root.CSS?.supports?.('backdrop-filter', 'blur(12px)') || root.CSS?.supports?.('-webkit-backdrop-filter', 'blur(12px)'));
      svgFilterBackdrop = Boolean(root.CSS?.supports?.('backdrop-filter', 'url(#axx-probe)'));
    } catch (_) {}
    webView2ProbeResult = {
      isWebView2,
      cssBackdrop,
      svgFilterBackdrop,
      externalDesktopRefractionGuaranteed: false,
      localSurfaceRefraction: cssBackdrop && svgFilterBackdrop,
      strategy: cssBackdrop && svgFilterBackdrop ? 'quick-liquid-svg-local' : (cssBackdrop ? 'css-optical-fallback' : 'solid-specular-fallback'),
      probedAt: Date.now(),
    };
    document.documentElement?.setAttribute('data-osi-refraction-strategy', webView2ProbeResult.strategy);
    return webView2ProbeResult;
  }

  function buildEngineConfig(role, overrides) {
    const base = SURFACE_ROLES[role] || SURFACE_ROLES.widget;
    const budget = resolveEffectiveBudget();
    const probe = probeWebView2Refraction();
    const appearance = currentAppearance();
    const reducedMotion = prefersReducedMotion();
    const mode = budget.refractionMode === 'css' || !probe.localSurfaceRefraction ? 'css' : 'auto';

    return Object.assign(
      {},
      base,
      {
        appearance,
        quality: budget.glassQuality,
        refractionMode: mode,
        refractionStrength: mode === 'css' ? 0 : budget.refractionStrength,
        chromaticAberration: mode === 'css' ? 0 : budget.chromaticAberration,
        cursorTracking: !reducedMotion && budget.cursorTracking && base.hoverLighting,
        hoverLighting: !reducedMotion && base.hoverLighting,
        inertia: !reducedMotion && base.inertia,
        dynamicLighting: !reducedMotion && budget.cursorTracking,
        respectPreferences: true,
        tint: appearance === 'light' ? '#ffffff' : '#0b1019',
        tintOpacity: appearance === 'light' ? 0.52 : 0.44,
      },
      overrides || {}
    );
  }

  function isElementEligible(el) {
    if (!el || !(el instanceof HTMLElement)) return false;
    if (!el.isConnected) return false;
    if (el.matches(NO_REFRACT_SELECTOR) || el.closest(NO_REFRACT_SELECTOR)) return false;
    if (el.hidden) return false;
    const style = root.getComputedStyle?.(el);
    if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
    const rect = el.getBoundingClientRect();
    return rect.width >= 24 && rect.height >= 24;
  }

  function countActiveLenses() {
    let n = 0;
    for (const entry of surfaces.values()) {
      if (entry.engine) n++;
    }
    return n;
  }

  function mountEngine(el, entry) {
    if (suspended || entry.engine) return;
    const QL = getQL();
    if (!QL?.LiquidGlassEngine) return;
    const budget = resolveEffectiveBudget();
    if (countActiveLenses() >= budget.maxLiveLenses) return;
    if (!isElementEligible(el)) return;

    try {
      const cfg = buildEngineConfig(entry.role, entry.overrides);
      entry.engine = new QL.LiquidGlassEngine(el, cfg);
      entry.active = true;
      el.setAttribute('data-osi-ql-active', 'true');
    } catch (err) {
      entry.active = false;
      el.setAttribute('data-osi-ql-fallback', 'true');
      if (console?.debug) console.debug('[AXX OpticalUI] Fallback for', entry.role, err);
    }
  }

  function unmountEngine(el, entry) {
    if (!entry.engine) return;
    try {
      entry.engine.destroy();
    } catch (_) {}
    entry.engine = null;
    entry.active = false;
    if (el?.isConnected) el.removeAttribute('data-osi-ql-active');
  }

  function registerSurface(el, role = 'widget', overrides = null) {
    if (!el || !(el instanceof HTMLElement)) return null;
    if (el.matches(NO_REFRACT_SELECTOR) || el.closest(NO_REFRACT_SELECTOR)) return null;
    const existing = surfaces.get(el);
    if (existing) {
      existing.role = role;
      existing.overrides = overrides;
      if (existing.engine) {
        try { existing.engine.updateConfig(buildEngineConfig(role, overrides)); } catch (_) {}
      }
      return existing;
    }

    const entry = {
      role,
      overrides,
      engine: null,
      visible: true,
      active: false,
      priority: (SURFACE_ROLES[role]?.priority) || 5,
    };
    surfaces.set(el, entry);
    el.setAttribute('data-osi-surface', role);
    if (intersectionObserver) intersectionObserver.observe(el);
    if (!suspended && isElementEligible(el)) mountEngine(el, entry);
    return entry;
  }

  function unregisterSurface(el) {
    const entry = surfaces.get(el);
    if (!entry) return;
    unmountEngine(el, entry);
    if (intersectionObserver) {
      try { intersectionObserver.unobserve(el); } catch (_) {}
    }
    surfaces.delete(el);
  }

  function attachInteractive(el, config) {
    if (!el || !(el instanceof HTMLElement) || interactives.has(el)) return null;
    if (prefersReducedMotion()) return null;
    const budget = resolveEffectiveBudget();
    if (!budget.enableInteractive) return null;
    const QL = getQL();
    if (!QL?.LiquidInteractive) return null;
    try {
      const inst = new QL.LiquidInteractive(el, Object.assign({
        pressScale: 0.965,
        hoverLift: 1.5,
        ripple: false,
        spring: { stiffness: 420, damping: 32, mass: 1 },
      }, config || {}));
      interactives.set(el, inst);
      el.setAttribute('data-osi-interactive', 'true');
      return inst;
    } catch (_) {
      return null;
    }
  }

  function attachTabBar(container, itemSelector) {
    if (!container || !(container instanceof HTMLElement) || tabBars.has(container)) return null;
    const budget = resolveEffectiveBudget();
    if (!budget.enableTabBar) return null;
    const QL = getQL();
    if (!QL?.LiquidTabBar) return null;
    const items = Array.from(container.querySelectorAll(itemSelector || 'button, [role="tab"]')).filter((n) => n instanceof HTMLElement);
    if (items.length < 2) return null;
    try {
      const controller = new QL.LiquidTabBar(container, items, {
        spring: 'snappy',
        glass: false,
        hoverFollower: !prefersReducedMotion(),
        stretch: prefersReducedMotion() ? 0 : 0.14,
      });
      const activeIdx = items.findIndex((b) => b.getAttribute('aria-selected') === 'true' || b.getAttribute('aria-pressed') === 'true' || b.classList.contains('active'));
      if (activeIdx >= 0) controller.selectImmediate(activeIdx);
      const onClick = (ev) => {
        const idx = items.findIndex((b) => b === ev.target || b.contains(ev.target));
        if (idx >= 0) controller.select(idx);
      };
      container.addEventListener('click', onClick);
      tabBars.set(container, { controller, items, onClick });
      container.setAttribute('data-osi-tabbar', 'true');
      return controller;
    } catch (_) {
      return null;
    }
  }

  function refreshAllSurfaces() {
    const budget = resolveEffectiveBudget();
    document.documentElement?.setAttribute('data-osi-quality', budget.id);
    document.documentElement?.setAttribute('data-osi-profile-choice', selectedProfile);

    // Sort by priority so hero surfaces always keep their optical budget first
    const ordered = Array.from(surfaces.entries()).sort((a, b) => b[1].priority - a[1].priority);
    let mounted = 0;

    for (const [el, entry] of ordered) {
      if (!el.isConnected) {
        unregisterSurface(el);
        continue;
      }
      const shouldBeActive = !suspended && entry.visible && isElementEligible(el) && mounted < budget.maxLiveLenses;
      if (shouldBeActive) {
        if (!entry.engine) {
          mountEngine(el, entry);
        } else {
          try { entry.engine.updateConfig(buildEngineConfig(entry.role, entry.overrides)); } catch (_) {}
        }
        if (entry.engine) mounted++;
      } else if (entry.engine) {
        unmountEngine(el, entry);
      }
    }
  }

  function suspendAll() {
    if (suspended) return;
    suspended = true;
    for (const [el, entry] of surfaces.entries()) {
      unmountEngine(el, entry);
    }
    try { getQL()?.AnimationScheduler?.shared?.()?.cancelAll?.(); } catch (_) {}
  }

  function resumeAll() {
    if (!suspended) return;
    suspended = false;
    refreshAllSurfaces();
  }

  function setQualityProfile(profile) {
    if (!VALID_PROFILES.includes(profile)) return selectedProfile;
    selectedProfile = profile;
    try { localStorage.setItem(STORAGE_KEY, profile); } catch (_) {}
    refreshAllSurfaces();
    for (const fn of listeners) {
      try { fn(getStatus()); } catch (_) {}
    }
    return selectedProfile;
  }

  /** Sync AXX's 9 canonical avatar palettes into CSS custom properties */
  function syncAvatarPalette() {
    let idx = null;
    try {
      const state = Axx.app?.state || Axx.state;
      if (state && Number.isInteger(state.palette)) {
        idx = state.palette;
      } else {
        const activeBtn = document.querySelector('.palette-option.active, [data-palette][aria-pressed="true"], [data-palette][aria-checked="true"]');
        if (activeBtn && activeBtn.dataset.palette !== undefined) {
          idx = Number(activeBtn.dataset.palette);
        }
      }
    } catch (_) {}
    if (Number.isInteger(idx) && idx >= 0 && idx <= 8) {
      document.documentElement?.setAttribute('data-axx-palette', String(idx));
    } else if (!document.documentElement?.hasAttribute('data-axx-palette')) {
      document.documentElement?.setAttribute('data-axx-palette', '0');
    }
  }

  /** Discover and wire AXX surfaces selectively */
  function scanAndWireDOM() {
    syncAvatarPalette();

    const surfaceSelectors = [
      ['#axx-notch-root .notch-island, #axx-notch-root .notch-shell', 'notch'],
      ['.dock-shell', 'dock'],
      ['.search-launch, .axx-command-bar', 'commandbar'],
      ['#panel:not([hidden])', 'modal'],
      ['.status, .task-chip', 'commandbar'],
      ['.context-menu, .reach-delivery, .reach-preview', 'popover'],
      ['#mp-desktop #mp-toolbar', 'commandbar'],
      ['.axx-agent-designer-modal', 'modal'],
    ];

    for (const [sel, role] of surfaceSelectors) {
      document.querySelectorAll(sel).forEach((el) => {
        if (el.id === 'panel' && el.querySelector('.axx-code-studio:not([hidden])')) return;
        if (!surfaces.has(el) && isElementEligible(el)) {
          registerSurface(el, role);
        }
      });
    }

    // Wire LiquidTabBar on segmented controls
    const tabSelectors = [
      '.axx-acts-segments',
      '.axx-acts-tabs',
      '.reach-tabs',
      '#view-personalize .p7-tabs',
    ];
    for (const sel of tabSelectors) {
      document.querySelectorAll(sel).forEach((el) => {
        if (!tabBars.has(el)) attachTabBar(el);
      });
    }

    // Wire tactile LiquidInteractive on dock & primary CTAs (bounded count)
    if (interactives.size < 24) {
      document.querySelectorAll('.dock button, .companion-ctas .primary, .presence-controls button').forEach((el) => {
        if (interactives.size < 24) attachInteractive(el);
      });
    }

    ensureQualitySettingsControl();
  }

  /** Inject Graphic Quality Profile selector into Settings without breaking existing controls */
  function ensureQualitySettingsControl() {
    if (document.getElementById('axx-optical-quality-card')) return;
    const host = document.getElementById('axx-interface-theme') || document.getElementById('view-settings');
    if (!host) return;

    const section = document.createElement('div');
    section.id = 'axx-optical-quality-card';
    section.className = 'osi-quality-control';
    section.innerHTML =
      '<div class="osi-quality-head">' +
        '<strong>Motor óptico y calidad gráfica</strong>' +
        '<span id="osi-quality-badge" class="osi-tech-badge">AUTO</span>' +
      '</div>' +
      '<p class="osi-quality-copy">Controla la refracción óptica (QuickLiquid), iluminación especular y presupuesto de rendimiento en tiempo real.</p>' +
      '<div class="osi-quality-row">' +
        '<label for="axx-optical-quality-select">Perfil gráfico</label>' +
        '<select id="axx-optical-quality-select" aria-label="Perfil gráfico óptico">' +
          '<option value="automatic">Automático (Adaptativo)</option>' +
          '<option value="efficiency">Efficiency (Máxima autonomía)</option>' +
          '<option value="balanced">Balanced (Equilibrado)</option>' +
          '<option value="quality">Quality (Óptica completa)</option>' +
          '<option value="ultra">Ultra (Supermuestreo 2×)</option>' +
        '</select>' +
      '</div>';

    host.appendChild(section);
    const select = section.querySelector('#axx-optical-quality-select');
    const badge = section.querySelector('#osi-quality-badge');
    if (select) {
      select.value = selectedProfile;
      select.addEventListener('change', (ev) => {
        setQualityProfile(ev.target.value);
        if (badge) badge.textContent = resolveEffectiveBudget().label.toUpperCase();
      });
    }
    if (badge) badge.textContent = resolveEffectiveBudget().label.toUpperCase();
  }

  function scheduleScan() {
    if (scanTimer) return;
    scanTimer = root.setTimeout(() => {
      scanTimer = null;
      scanAndWireDOM();
      refreshAllSurfaces();
    }, 120);
  }

  function getStatus() {
    const budget = resolveEffectiveBudget();
    return {
      selectedProfile,
      effectiveProfile: budget.id,
      suspended,
      registeredSurfaces: surfaces.size,
      activeLenses: countActiveLenses(),
      interactiveCount: interactives.size,
      tabBarCount: tabBars.size,
      appearance: currentAppearance(),
      palette: document.documentElement?.getAttribute('data-axx-palette') || '0',
      probe: probeWebView2Refraction(),
    };
  }

  function getMetrics() {
    const QL = getQL();
    let qlMetrics = null;
    let schedulerMetrics = null;
    try { qlMetrics = QL?.LiquidGlassEngine?.collectMetrics?.() || null; } catch (_) {}
    try { schedulerMetrics = QL?.AnimationScheduler?.shared?.()?.metrics || null; } catch (_) {}
    return {
      status: getStatus(),
      quickLiquid: qlMetrics,
      scheduler: schedulerMetrics,
      performanceProfile: Axx.performance?.getProfile?.()?.name || 'UNKNOWN',
    };
  }

  function destroy() {
    suspendAll();
    for (const inst of interactives.values()) {
      try { inst.destroy(); } catch (_) {}
    }
    interactives.clear();
    for (const [el, entry] of tabBars.entries()) {
      try { el.removeEventListener('click', entry.onClick); } catch (_) {}
      try { entry.controller.destroy(); } catch (_) {}
    }
    tabBars.clear();
    surfaces.clear();
    intersectionObserver?.disconnect();
    mutationObserver?.disconnect();
  }

  function init() {
    if (typeof document === 'undefined') return;
    probeWebView2Refraction();
    document.documentElement.classList.add('axx-osi-ready');

    if (typeof IntersectionObserver !== 'undefined') {
      intersectionObserver = new IntersectionObserver((entries) => {
        let changed = false;
        for (const item of entries) {
          const entry = surfaces.get(item.target);
          if (!entry) continue;
          const nextVis = item.isIntersecting;
          if (entry.visible !== nextVis) {
            entry.visible = nextVis;
            changed = true;
          }
        }
        if (changed) refreshAllSurfaces();
      }, { threshold: 0.01 });
    }

    if (typeof MutationObserver !== 'undefined') {
      mutationObserver = new MutationObserver((mutations) => {
        let themeChanged = false;
        let domChanged = false;
        for (const m of mutations) {
          if (m.type === 'attributes' && (m.attributeName === 'data-ui-theme' || m.attributeName === 'class')) {
            themeChanged = true;
          } else if (m.type === 'childList' && (m.addedNodes.length || m.removedNodes.length)) {
            domChanged = true;
          }
        }
        if (themeChanged) refreshAllSurfaces();
        if (domChanged) scheduleScan();
      });
      if (document.body) {
        mutationObserver.observe(document.body, {
          attributes: true,
          attributeFilter: ['data-ui-theme', 'class', 'hidden', 'data-view'],
          childList: true,
          subtree: true,
        });
      }
    }

    document.addEventListener('visibilitychange', () => {
      if (document.hidden) suspendAll();
      else resumeAll();
    });

    // Listen to palette clicks so UI immediately harmonizes with the 9 avatar palettes
    document.addEventListener('click', (ev) => {
      const btn = ev.target?.closest?.('[data-palette], .palette-option');
      if (btn) root.setTimeout(syncAvatarPalette, 30);
    }, true);

    // Subscribe to AXX Adaptive Performance Engine 2.0
    if (typeof Axx.performance?.subscribe === 'function') {
      Axx.performance.subscribe((profile) => {
        if (profile?.name === 'BACKGROUND') suspendAll();
        else {
          if (suspended && !document.hidden) suspended = false;
          refreshAllSurfaces();
        }
      });
    }

    scanAndWireDOM();
    refreshAllSurfaces();
  }

  Axx.opticalUI = {
    version: '1.0.0',
    quickLiquidVersion: '0.2.0',
    PROFILES: VALID_PROFILES,
    SURFACE_ROLES,
    registerSurface,
    unregisterSurface,
    attachInteractive,
    attachTabBar,
    setQualityProfile,
    getQualityProfile: () => selectedProfile,
    getEffectiveBudget: resolveEffectiveBudget,
    syncAvatarPalette,
    probeWebView2Refraction,
    suspend: suspendAll,
    resume: resumeAll,
    refresh: refreshAllSurfaces,
    getStatus,
    getMetrics,
    subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
    destroy,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', init);
    } else {
      init();
    }
  }

  if (typeof module === 'object' && module.exports) {
    module.exports = Axx.opticalUI;
  }
})(typeof globalThis !== 'undefined' ? globalThis : window);
