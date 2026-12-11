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
    return {
      surfaceId,
      profile: activeProfile,
      material: surfaceOverride.material && surfaceOverride.material !== 'inherit' ? surfaceOverride.material : globalMat,
      density: surfaceOverride.density || profile.density,
      motion: surfaceOverride.motion || profile.motion,
    };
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
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
