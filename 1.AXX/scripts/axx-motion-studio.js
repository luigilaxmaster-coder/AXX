/* Axx.motionStudio — F13 Motion Studio with separate channels, reduced motion & zero idle loops. */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.motionStudio = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const PRESETS = Object.freeze({
    snappy:  { duration: 150, easing: 'cubic-bezier(0.18, 0.94, 0.28, 1)' },
    spring:  { duration: 260, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
    gentle:  { duration: 360, easing: 'cubic-bezier(0.25, 0.9, 0.35, 1)' },
    reduced: { duration: 0,   easing: 'linear' },
  });

  function applyPreset(name, options = {}) {
    const p = PRESETS[name] || PRESETS.spring;
    if (options.persist !== false) Axx.prefs?.set?.('motion.preset', name in PRESETS ? name : 'spring');
    Axx.motion?.setReducedMotion?.(name === 'reduced');
    document.documentElement?.style.setProperty('--axx-dur-base', p.duration + 'ms');
    document.documentElement?.style.setProperty('--axx-ease-out', p.easing);
    return p;
  }

  function playInterruptible(element, kind = 'press') {
    const presetName = Axx.prefs?.get?.('motion.preset') || 'spring';
    const p = PRESETS[presetName] || PRESETS.spring;
    return Axx.motion?.play?.(element, kind, { duration: p.duration, easing: p.easing });
  }

  return { PRESETS, applyPreset, playInterruptible, getActiveCount: () => Axx.motion?.getActiveCount?.() || 0 };
});
