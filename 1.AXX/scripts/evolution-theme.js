/**
 * AXX — Optical Spatial Intelligence · Unified Design System & QuickLiquid Loader
 *
 * Dynamically attaches the layered Optical Spatial stylesheets (`optical-tokens.css`,
 * `evolution-theme.css`, `optical-surfaces.css`) plus the local offline QuickLiquid 0.2.0
 * bundle and centralized `Axx.opticalUI` adapter with zero impact on protected baseline hashes.
 */
(function (global) {
  'use strict';

  function ensureStylesheet(id, href, onLoad) {
    if (typeof document === 'undefined') return null;
    const existing = document.getElementById(id);
    if (existing) return existing;
    const link = document.createElement('link');
    link.id = id;
    link.rel = 'stylesheet';
    link.href = href;
    if (typeof onLoad === 'function') link.onload = onLoad;
    (document.head || document.documentElement).appendChild(link);
    return link;
  }

  function ensureScript(id, src, onLoad) {
    if (typeof document === 'undefined') return null;
    const existing = document.getElementById(id);
    if (existing) {
      if (typeof onLoad === 'function') onLoad();
      return existing;
    }
    const script = document.createElement('script');
    script.id = id;
    script.src = src;
    script.async = false;
    if (typeof onLoad === 'function') script.onload = onLoad;
    (document.head || document.body || document.documentElement).appendChild(script);
    return script;
  }

  function initEvolutionTheme() {
    if (typeof document === 'undefined') return;

    // 1. Unified Optical Spatial tokens (CSS Cascade Layers root)
    ensureStylesheet('axx-osi-tokens-link', 'scripts/design-system/optical-tokens.css');

    // 2. Reconciled Evolution 3.0 layer
    ensureStylesheet('axx-evolution-theme-link', 'scripts/evolution-theme.css', function () {
      document.documentElement.classList.add('axx-evolution-theme-active');
    });

    // 3. Unified Optical Spatial surfaces & studios
    ensureStylesheet('axx-osi-surfaces-link', 'scripts/design-system/optical-surfaces.css', function () {
      document.documentElement.classList.add('axx-osi-theme-active');
    });

    // 4. Local offline QuickLiquid 0.2.0 bundle -> Centralized Axx.opticalUI adapter
    ensureScript('axx-quick-liquid-vendor', 'scripts/vendor/quick-liquid-0.2.0.iife.js', function () {
      ensureScript('axx-quick-liquid-adapter', 'scripts/design-system/quick-liquid-adapter.js');
    });
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initEvolutionTheme);
    } else {
      initEvolutionTheme();
    }
  }

  if (typeof module === 'object' && module.exports) {
    module.exports = { initEvolutionTheme };
  } else {
    global.AxxEvolutionTheme = { initEvolutionTheme };
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
