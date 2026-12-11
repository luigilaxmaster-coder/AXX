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
    'optical-glass': { preset: 'clear', tint: '188, 214, 240', tintOpacity: .07, refractionStrength: 26, chromaticAberration: .22, specularStrength: .34, blur: 4 },
    'smoked-glass': { preset: 'thick', tint: '22, 32, 46', tintOpacity: .24, refractionStrength: 14, chromaticAberration: .09, specularStrength: .22, blur: 8 },
    frosted: { preset: 'thin', tint: '200, 220, 240', tintOpacity: .11, refractionStrength: 9, chromaticAberration: .05, specularStrength: .16, blur: 18 },
    obsidian: { preset: 'thick', tint: '8, 12, 20', tintOpacity: .42, refractionStrength: 5, chromaticAberration: .02, specularStrength: .28, blur: 6 },
    metallic: { preset: 'regular', tint: '176, 194, 214', tintOpacity: .18, refractionStrength: 4, chromaticAberration: .02, specularStrength: .62, blur: 2 },
    titanium: { preset: 'thin', tint: '158, 176, 194', tintOpacity: .13, refractionStrength: 6, chromaticAberration: .03, specularStrength: .48, blur: 3 },
    matte: { preset: 'thin', tint: '120, 140, 162', tintOpacity: .09, refractionStrength: 0, chromaticAberration: 0, specularStrength: .06, blur: 12 },
    crystal: { preset: 'ultra', tint: '225, 240, 255', tintOpacity: .04, refractionStrength: 34, chromaticAberration: .34, specularStrength: .46, blur: 1 },
    outline: { preset: 'thin', tint: '188, 214, 240', tintOpacity: .03, refractionStrength: 2, chromaticAberration: 0, specularStrength: .18, blur: 1 },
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

  function configFor(material, patch, radius) {
    const spec = MATERIALS[material] || MATERIALS['optical-glass'];
    const preset = ql?.MATERIAL_PRESETS?.[spec.preset] || {};
    return {
      ...ql?.DEFAULT_CONFIG,
      ...preset,
      blur: spec.blur,
      saturation: 1.5,
      tint: spec.tint,
      tintOpacity: spec.tintOpacity,
      refractionStrength: spec.refractionStrength,
      chromaticAberration: spec.chromaticAberration,
      specularStrength: spec.specularStrength,
      borderRadius: radius,
      quality: qualityForProfile(),
      hoverLighting: !reduced,
      cursorTracking: !reduced,
      parallax: !reduced,
      dynamicLighting: !reduced && qualityForProfile() === 'high',
      inertia: !reduced,
      appearance: 'dark',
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
    if (patch.patch) handle.patch = { ...(handle.patch || {}), ...patch.patch };
    const next = effectiveLevel({ level: handle.requestedLevel });
    if (next !== handle.level) {
      if (handle.engine) { try { handle.engine.destroy(); } catch (e) { /* noop */ } }
      handle.engine = null;
      handle.unregister?.();
      handle.unregister = null;
      handle.level = next;
    }
    if (handle.engine && handle.patch) {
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
