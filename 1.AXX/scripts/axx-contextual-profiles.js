/* Axx.contextualProfiles — F14 Contextual Profiles with 1200ms hysteresis & per-surface inheritance.
 * Never grants permissions or auto-executes actions on profile change.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.contextualProfiles = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const HYSTERESIS_MS = 1200;
  const PROFILES = Object.freeze({
    default:      { label: 'Default',      density: 'comfortable', material: 'smoked-glass',  motion: 'spring' },
    coding:       { label: 'Coding',       density: 'compact',     material: 'solid',         motion: 'snappy' },
    creative:     { label: 'Creative',     density: 'comfortable', material: 'optical-glass', motion: 'spring' },
    focus:        { label: 'Focus',        density: 'spacious',    material: 'obsidian',      motion: 'reduced' },
    presentation: { label: 'Presentation', density: 'spacious',    material: 'crystal',       motion: 'gentle' },
  });

  let activeProfile = Axx.prefs?.get?.('profiles.active') || 'default';
  let manualOverride = Boolean(Axx.prefs?.get?.('profiles.manualOverride'));
  let lastSwitchAt = 0;
  let switchCount = 0;
  const listeners = new Set();

  function applyVisualProfile(id) {
    const p = PROFILES[id] || PROFILES.default;
    activeProfile = id in PROFILES ? id : 'default';
    document.documentElement?.setAttribute('data-axx-context-profile', activeProfile);
    Axx.prefs?.set?.('profiles.active', activeProfile, { recordHistory: false });
    Axx.appearance?.preview?.({ density: p.density });
    Axx.motionStudio?.applyPreset?.(p.motion);
    for (const fn of listeners) { try { fn(activeProfile, p); } catch (_) {} }
    return activeProfile;
  }

  function requestContextSwitch(candidateId, nowMs = Date.now()) {
    if (Axx.designLabPreview) return { switched: false, reason: 'visual_preview', active: activeProfile };
    if (manualOverride) return { switched: false, reason: 'manual_override', active: activeProfile };
    if (!PROFILES[candidateId] || candidateId === activeProfile) {
      return { switched: false, reason: 'unchanged', active: activeProfile };
    }
    if (lastSwitchAt > 0 && (nowMs - lastSwitchAt) < HYSTERESIS_MS) {
      return { switched: false, reason: 'hysteresis', active: activeProfile };
    }
    lastSwitchAt = nowMs;
    switchCount++;
    applyVisualProfile(candidateId);
    return { switched: true, reason: 'context', active: activeProfile };
  }

  function setManualProfile(id) {
    manualOverride = true;
    Axx.prefs?.set?.('profiles.manualOverride', true);
    lastSwitchAt = Date.now();
    return applyVisualProfile(id);
  }

  function clearManualOverride() {
    manualOverride = false;
    Axx.prefs?.set?.('profiles.manualOverride', false);
  }

  function resolveSurface(surfaceId) {
    const profile = PROFILES[activeProfile] || PROFILES.default;
    const globalMat = Axx.prefs?.get?.('materials.surfaceMaterial') || profile.material;
    const surfaceOverride = (Axx.prefs?.get?.('surfaces') || {})[surfaceId] || {};
    const appearance = Axx.appearance?.get?.() || {};
    return {
      surfaceId,
      profile: activeProfile,
      material: surfaceOverride.material && surfaceOverride.material !== 'inherit' ? surfaceOverride.material : globalMat,
      density: surfaceOverride.density || appearance.density || profile.density,
      motion: surfaceOverride.motion || Axx.prefs?.get?.('motion.preset') || profile.motion,
      radius: surfaceOverride.radius || appearance.radius || 'md',
      fontFamily: surfaceOverride.fontFamily || Axx.prefs?.get?.('appearance.fontFamily'),
      accent: surfaceOverride.accent,
      light: surfaceOverride.light,
      opacity: surfaceOverride.opacity,
      offsetX: surfaceOverride.offsetX,
      offsetY: surfaceOverride.offsetY,
      width: surfaceOverride.width,
      height: surfaceOverride.height,
      components: surfaceOverride.components || {},
    };
  }

  // Layering stays in the existing preference and appearance authorities.
  // Missing component values inherit through the current surface and profile.
  function resolveComponent(surfaceId, componentId) {
    const surface = resolveSurface(surfaceId);
    const profile = PROFILES[surface.profile] || PROFILES.default;
    const globalAppearance = Axx.appearance?.get?.() || {};
    const surfaceValues = (Axx.prefs?.get?.(`surfaces.${surfaceId}`) || {});
    const component = surfaceValues.components?.[componentId] || {};
    const globalValues = {
      material: Axx.prefs?.get?.('materials.buttonMaterial') || profile.material,
      shape: Axx.prefs?.get?.('materials.buttonShape') || 'squircle',
      density: globalAppearance.density || profile.density,
      motion: Axx.prefs?.get?.('motion.preset') || profile.motion,
      color: globalAppearance.accent,
      light: Axx.prefs?.get?.('appearance.illumination') ?? 48,
    };
    const surfaceDefaults = {
      material: surface.material, density: surface.density, fontFamily: surface.fontFamily,
      light: surface.light ?? globalValues.light,
      motion: Axx.motionStudio?.PRESETS?.[surface.motion]?.duration ?? 260,
    };
    return { surfaceId, componentId, ...globalValues, ...surfaceDefaults, ...component };
  }

  return {
    HYSTERESIS_MS,
    PROFILES,
    getActive: () => activeProfile,
    isManualOverride: () => manualOverride,
    getSwitchCount: () => switchCount,
    requestContextSwitch,
    setManualProfile,
    clearManualOverride,
    resolveSurface,
    resolveComponent,
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
