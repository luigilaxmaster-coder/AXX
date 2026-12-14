/* Axx.appearance — F4 (appearance only).
 * Preview is non-destructive; commit persists a validated, secret-free subset.
 * Theme/color/font stay with the existing Axx.interfaceTheme authority.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.appearance = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const KEY = 'axx.appearance.v1';
  const DEFAULTS = Object.freeze({
    theme: Axx.interfaceTheme?.value || 'dark', accent: Axx.interfaceTheme?.accent || '#b0baf0', density: 'comfortable', radius: 'md',
    materialLevel: 'auto', motionLevel: 'full', avatarPreset: 'default',
  });
  const ENUMS = {
    theme: ['light', 'dark'], density: ['compact', 'comfortable', 'spacious'],
    radius: ['xs', 'sm', 'md', 'lg', 'xl', 'pill'],
    materialLevel: ['auto', 'off', 'flat', 'tint', 'glass', 'liquid'],
    motionLevel: ['reduced', 'full'], avatarPreset: ['default'],
  };
  const HEX = /^#[0-9a-f]{6}$/i;
  const listeners = new Set();
  let committed = load();
  let working = { ...committed };
  let previewing = false;
  let previewAccentActive = false;

  function load() {
    try {
      const raw = JSON.parse(localStorage.getItem(KEY) || 'null');
      return raw && typeof raw === 'object' ? validate(raw) : { ...DEFAULTS };
    } catch (e) { return { ...DEFAULTS }; }
  }
  function validate(input) {
    const out = { ...DEFAULTS };
    for (const [k, v] of Object.entries(input || {})) {
      if (!(k in DEFAULTS)) continue;
      if (ENUMS[k] && !ENUMS[k].includes(v)) continue;
      if (k === 'accent' && !HEX.test(v)) continue;
      out[k] = v;
    }
    return out;
  }
  function emit() { for (const fn of listeners) fn({ ...committed }, { ...working }); }

  function paint(values) {
    const r = document.documentElement, b = document.body;
    r.dataset.axxDensity = values.density;
    r.dataset.axxRadius = values.radius;
    r.dataset.axxMotion = values.motionLevel === 'reduced' ? 'reduced' : 'full';
    if (!Axx.interfaceTheme) {
      b.dataset.uiTheme = values.theme;
      if (HEX.test(values.accent)) r.style.setProperty('--accent', values.accent);
    } else if (previewing) {
      Axx.interfaceTheme.previewAppearance?.(values.theme, previewAccentActive ? values.accent : null);
    }
    if (HEX.test(values.accent)) r.style.setProperty('--axx-accent', values.accent);
    Axx.materials?.setLevel?.(values.materialLevel);
    Axx.motion?.setReducedMotion?.(values.motionLevel === 'reduced');
  }

  function preview(patch) {
    if (!patch || typeof patch !== 'object') return get();
    if (!previewing) working = validate(get());
    if (Object.prototype.hasOwnProperty.call(patch, 'accent')) previewAccentActive = true;
    working = validate({ ...working, ...patch });
    previewing = true;
    paint(working);
    emit();
    return get();
  }
  function cancel() {
    Axx.interfaceTheme?.cancelAppearancePreview?.();
    previewing = false;
    previewAccentActive = false;
    working = validate(get());
    paint(working);
    emit();
    return get();
  }
  function commit() {
    const next = validate(working);
    if (Axx.prefs && !Axx.prefs.hasTransaction) {
      Axx.prefs.set('appearance', { ...Axx.prefs.get('appearance'), ...next,
        ...(previewAccentActive ? { explicitAccent:next.theme } : {}) });
    }
    committed = next;
    working = { ...committed };
    previewing = false;
    try { localStorage.setItem(KEY, JSON.stringify(committed)); } catch (e) { /* storage can be read-only */ }
    // Theme changes resolve their own per-theme palette. Only write an accent
    // back to that palette when the user explicitly changed it in this draft.
    const syncAccent = previewAccentActive;
    if (Axx.interfaceTheme) Axx.interfaceTheme.commitAppearance?.(committed.theme, syncAccent ? committed.accent : null);
    previewAccentActive = false;
    paint(committed);
    emit();
    return get();
  }
  function hydrate(values) {
    const next = validate({ ...committed, ...values });
    previewing = previewAccentActive = false;
    working = { ...next };
    committed = next;
    paint(next);
    emit();
  }
  function set(patch) { previewAccentActive = Object.hasOwn(patch || {}, 'accent'); working = validate({ ...get(), ...patch }); return commit(); }
  function reset() { working = { ...DEFAULTS }; return commit(); }
  function get() {
    const values = { ...(previewing ? working : committed) };
    if (!previewing && Axx.interfaceTheme) { values.theme = Axx.interfaceTheme.value; values.accent = Axx.interfaceTheme.accent; }
    return values;
  }
  function exportConfig() {
    return {
      schema: 'axx.appearance.v1',
      exportedAt: new Date().toISOString(),
      values: { ...committed },
    };
  }
  function importConfig(json) {
    const parsed = typeof json === 'string' ? JSON.parse(json) : json;
    const values = parsed?.values || parsed;
    if (!values || typeof values !== 'object') throw new Error('Configuración de apariencia no válida');
    working = validate(values);
    return commit();
  }

  paint(committed);
  return {
    KEY, DEFAULTS, ENUMS,
    get, preview, cancel, commit, hydrate, set, reset,
    exportConfig, importConfig, validate,
    get isPreviewing() { return previewing; },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
