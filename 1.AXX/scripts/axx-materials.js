/* AXX material authority — F3.
 * One QuickLiquid adapter for every optical surface. All resources are owned by
 * Axx.graphics; no per-button engine of a different kind ever exists.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.materials = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const graphics = Axx.graphics;
  const perf = Axx.performance;
  const ql = root.AxxQuickLiquid;

  const MATERIALS = Object.freeze({
    'optical-glass': { preset: 'clear', tint: '191, 214, 198', tintOpacity: .07, refractionStrength: 26, chromaticAberration: .22, specularStrength: .34, blur: 4 },
    'smoked-glass': { preset: 'thick', tint: '18, 24, 22', tintOpacity: .24, refractionStrength: 14, chromaticAberration: .09, specularStrength: .22, blur: 8 },
    frosted: { preset: 'thin', tint: '208, 219, 211', tintOpacity: .11, refractionStrength: 9, chromaticAberration: .05, specularStrength: .16, blur: 18 },
    obsidian: { preset: 'thick', tint: '10, 14, 13', tintOpacity: .42, refractionStrength: 5, chromaticAberration: .02, specularStrength: .28, blur: 6 },
    metallic: { preset: 'regular', tint: '182, 190, 184', tintOpacity: .18, refractionStrength: 4, chromaticAberration: .02, specularStrength: .62, blur: 2 },
    titanium: { preset: 'thin', tint: '157, 166, 160', tintOpacity: .13, refractionStrength: 6, chromaticAberration: .03, specularStrength: .48, blur: 3 },
    matte: { preset: 'thin', tint: '127, 138, 131', tintOpacity: .09, refractionStrength: 0, chromaticAberration: 0, specularStrength: .06, blur: 12 },
    crystal: { preset: 'ultra', tint: '229, 235, 230', tintOpacity: .04, refractionStrength: 34, chromaticAberration: .34, specularStrength: .46, blur: 1 },
    outline: { preset: 'thin', tint: '191, 214, 198', tintOpacity: .03, refractionStrength: 2, chromaticAberration: 0, specularStrength: .18, blur: 1 },
    transparent: { preset: 'clear', tint: '255, 255, 255', tintOpacity: .02, refractionStrength: 3, chromaticAberration: 0, specularStrength: .08, blur: 0 },
  });
  const LEVELS = Object.freeze(['flat', 'tint', 'glass', 'liquid']);
  const handles = new Map();
  let globalLevel = 'auto';
  let reduced = false;
  let seq = 0;

  function qualityForProfile() {
    const name = perf?.getProfile?.()?.name || 'ACTIVE';
    if (name === 'BACKGROUND') return 'low';
    if (name === 'AMBIENT' || name === 'IDLE') return 'medium';
    return 'high';
  }

  function accentTint(tint) {
    let accent = '';
    try { accent = root.getComputedStyle?.(root.document?.body)?.getPropertyValue('--accent')?.trim() || ''; } catch (_) {}
    if (!/^#[0-9a-f]{6}$/i.test(accent)) accent = Axx.appearance?.get?.().accent || Axx.prefs?.get?.('appearance.accent') || '';
    if (!/^#[0-9a-f]{6}$/i.test(accent)) return tint;
    const base = tint.split(',').map(Number);
    const color = [1, 3, 5].map((i) => parseInt(accent.slice(i, i + 2), 16));
    if (base.length !== 3 || base.some((n) => !Number.isFinite(n))) return tint;
    return base.map((n, i) => Math.round(n * .92 + color[i] * .08)).join(', ');
  }

  function configFor(material, patch, radius) {
    const spec = MATERIALS[material] || MATERIALS['optical-glass'];
    const preset = ql?.MATERIAL_PRESETS?.[spec.preset] || {};
    const savedLight = Number(Axx.prefs?.get?.('appearance.illumination'));
    const light = Number.isFinite(savedLight) ? Math.max(0, Math.min(100, savedLight)) / 100 : 1;
    return {
      ...ql?.DEFAULT_CONFIG,
      ...preset,
      blur: spec.blur,
      saturation: 1.5,
      tint: accentTint(spec.tint),
      tintOpacity: spec.tintOpacity * (0.55 + light * 0.45),
      refractionStrength: spec.refractionStrength,
      chromaticAberration: spec.chromaticAberration,
      specularStrength: spec.specularStrength * (0.35 + light * 0.65),
      borderRadius: radius,
      quality: qualityForProfile(),
      hoverLighting: !reduced,
      cursorTracking: !reduced,
      parallax: !reduced,
      dynamicLighting: !reduced && qualityForProfile() === 'high',
      inertia: !reduced,
      appearance: Axx.interfaceTheme?.value || Axx.appearance?.get?.().theme || 'dark',
      respectPreferences: true,
      refractionMode: 'auto',
      ...(patch || {}),
    };
  }

  function effectiveLevel(spec) {
    if (globalLevel !== 'auto') return globalLevel === 'off' ? 'flat' : globalLevel;
    if (reduced || document.hidden) return 'flat';
    if (!ql || !ql.LiquidGlassEngine || !graphics) return 'flat';
    return LEVELS.includes(spec.level) ? spec.level : 'glass';
  }

  function ensureEngine(h) {
    if (h.engine || h.level === 'flat' || h.level === 'tint') return;
    const Engine = ql?.LiquidGlassEngine;
    if (!Engine || !h.element?.isConnected || document.hidden) return;
    try {
      const cfg = configFor(h.material, h.patch, h.radius);
      const engine = new Engine(h.element, cfg);
      h.engine = engine;
      h.unregister = graphics.registerDisposer(h.ownerId, () => {
        try { engine.destroy(); } catch (e) { /* teardown must not throw */ }
      });
      h.estimatedBytes = Math.round(cfg.quality === 'high' ? 1024 * 1024 * 4 : 384 * 1024 * 4);
    } catch (e) {
      h.error = String(e?.message || e);
      h.element.dataset.optics = 'fallback';
    }
  }

  function paint(h) {
    if (!h.element) return;
    h.element.dataset.material = h.level === 'glass' || h.level === 'liquid' ? h.material : h.level;
    h.element.dataset.materialLevel = h.level;
    h.element.dataset.optics = h.engine ? 'verified' : (h.level === 'flat' || h.level === 'tint' ? 'css' : 'fallback');
  }

  function create(spec = {}) {
    const element = spec.element || (typeof spec.selector === 'string' ? document.querySelector(spec.selector) : null);
    if (!element) throw new Error('Axx.materials.create: element required');
    const handle = {
      id: `mat-${++seq}`,
      element,
      ownerId: String(spec.ownerId || `materials-${element.id || 'anonymous'}`),
      material: spec.material || 'optical-glass',
      level: 'flat',
      requestedLevel: spec.level || 'glass',
      radius: Number(spec.radius) || 20,
      patch: spec.patch || null,
      engine: null,
      unregister: null,
      resourceId: null,
      estimatedBytes: 0,
    };
    handles.set(handle.id, handle);
    handle.level = effectiveLevel({ level: handle.requestedLevel });
    handle.resourceId = graphics?.acquire({
      ownerId: handle.ownerId,
      kind: 'material',
      label: `material:${handle.material}`,
      cacheKey: `material:${handle.material}:${handle.radius}:${handle.level}`,
      estimatedBytes: 262144,
      resource: handle,
      disposeFn: () => {
        if (handle.engine) { try { handle.engine.destroy(); } catch (e) { /* noop */ } }
        handle.engine = null;
      },
    });
    ensureEngine(handle);
    paint(handle);
    return handle;
  }

  function update(handle, patch = {}) {
    if (!handle || !handles.has(handle.id)) return;
    if (patch.material && MATERIALS[patch.material]) handle.material = patch.material;
    if (patch.radius) handle.radius = Number(patch.radius) || handle.radius;
    if (patch.level) handle.requestedLevel = patch.level;
    // A complete inspector snapshot can remove individual overrides on undo.
    if (patch.replacePatch === true) handle.patch = patch.patch ? { ...patch.patch } : null;
    else if (patch.patch) handle.patch = { ...(handle.patch || {}), ...patch.patch };
    const next = effectiveLevel({ level: handle.requestedLevel });
    if (next !== handle.level) {
      if (handle.engine) { try { handle.engine.destroy(); } catch (e) { /* noop */ } }
      handle.engine = null;
      handle.unregister?.();
      handle.unregister = null;
      handle.level = next;
    }
    if (handle.engine) {
      try { handle.engine.updateConfig(configFor(handle.material, handle.patch, handle.radius)); } catch (e) { handle.error = String(e?.message || e); }
    }
    ensureEngine(handle);
    paint(handle);
  }

  function destroy(handle) {
    if (!handle || !handles.has(handle.id)) return false;
    handle.unregister?.();
    if (handle.engine) { try { handle.engine.destroy(); } catch (e) { /* noop */ } }
    handle.engine = null;
    if (handle.resourceId && graphics) graphics.release(handle.resourceId);
    delete handle.element?.dataset.material;
    delete handle.element?.dataset.materialLevel;
    delete handle.element?.dataset.optics;
    handles.delete(handle.id);
    return true;
  }

  function disposeOwner(ownerId) {
    for (const h of [...handles.values()]) if (h.ownerId === String(ownerId)) destroy(h);
    graphics?.releaseOwner(String(ownerId));
  }

  function setLevel(level) {
    if (level !== 'auto' && level !== 'off' && !LEVELS.includes(level)) throw new Error(`Unknown material level: ${level}`);
    globalLevel = level;
    for (const h of handles.values()) update(h, {});
  }

  function setReducedMotion(value) {
    reduced = Boolean(value);
    for (const h of handles.values()) update(h, {});
  }

  function stats() {
    const telemetry = graphics?.getTelemetry?.() || {};
    return {
      live: handles.size,
      withOptics: [...handles.values()].filter(h => Boolean(h.engine)).length,
      owners: new Set([...handles.values()].map(h => h.ownerId)).size,
      estimatedBytes: [...handles.values()].reduce((n, h) => n + h.estimatedBytes, 0),
      quickLiquidVersion: ql?.version || null,
      quickLiquidMetrics: typeof ql?.metrics === 'function' ? ql.metrics() : null,
      graphicsViolations: telemetry.violations || [],
    };
  }

  function apply(element, material, level = 'glass') {
    return create({ element, material, level, ownerId: `studio-${element?.id || '-'}` });
  }

  return {
    MATERIALS, LEVELS,
    create, update, destroy, disposeOwner, setLevel, setReducedMotion, stats, apply,
    get globalLevel() { return globalLevel; },
  };
});
