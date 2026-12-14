/* Axx.radialDesigner — F11 Radial Menu Designer on the real renderer.
 * Enforces anti-overlap geometry, >=44px hit targets, monitor/edge adaptation,
 * keyboard navigation, and persistence via Axx.prefs. Zero second action executor.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.radialDesigner = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const MIN_HIT_PX = 44;
  const MIN_GAP_PX = 8;

  function computeLayout(items, opts = {}) {
    const count = Array.isArray(items) ? items.length : 0;
    if (!count) return [];
    const saved = Axx.prefs?.get?.('radial') || {};
    const hitPx = Math.max(MIN_HIT_PX, Number(opts.hitPx || saved.minHitPx) || MIN_HIT_PX);
    const minCircumference = count * (hitPx + MIN_GAP_PX);
    const minRadius = Math.ceil(minCircumference / (2 * Math.PI));
    const requestedRadius = Number(opts.radius || saved.radius) || 96;
    const radius = Math.max(minRadius, Math.min(240, requestedRadius));
    const startDeg = Number.isFinite(opts.startAngle) ? opts.startAngle : (Number(saved.startAngle) || -90);
    const stepDeg = 360 / count;

    const anchorX = Number.isFinite(opts.anchorX) ? opts.anchorX : 0;
    const anchorY = Number.isFinite(opts.anchorY) ? opts.anchorY : 0;
    const vw = Number(opts.viewportWidth) || 0;
    const vh = Number(opts.viewportHeight) || 0;

    return items.map((item, i) => {
      const angleDeg = startDeg + i * stepDeg;
      const rad = (angleDeg * Math.PI) / 180;
      let x = Math.round(Math.cos(rad) * radius);
      let y = Math.round(Math.sin(rad) * radius);
      if (vw > 0 && vh > 0) {
        const margin = hitPx / 2 + 8;
        const absX = Math.max(margin, Math.min(vw - margin, anchorX + x));
        const absY = Math.max(margin, Math.min(vh - margin, anchorY + y));
        x = Math.round(absX - anchorX);
        y = Math.round(absY - anchorY);
      }
      return {
        actionId: typeof item === 'string' ? item : item.id,
        angleDeg: Math.round(angleDeg * 10) / 10,
        radius,
        x,
        y,
        hitPx,
      };
    });
  }

  function hasOverlap(layout) {
    for (let i = 0; i < layout.length; i++) {
      for (let j = i + 1; j < layout.length; j++) {
        const d = Math.hypot(layout[i].x - layout[j].x, layout[i].y - layout[j].y);
        if (d < Math.min(layout[i].hitPx, layout[j].hitPx)) return true;
      }
    }
    return false;
  }

  function saveConfig(patch) {
    const cur = Axx.prefs?.get?.('radial') || {};
    const next = Object.assign({}, cur, patch);
    next.minHitPx = Math.max(MIN_HIT_PX, Number(next.minHitPx) || MIN_HIT_PX);
    next.radius = Math.max(56, Math.min(240, Number(next.radius) || 96));
    Axx.prefs?.set?.('radial', next);
    return next;
  }

  function bindKeyboardNav(container) {
    if (!container || container.dataset.radialKbBound) return;
    container.dataset.radialKbBound = 'true';
    container.addEventListener('keydown', (ev) => {
      const btns = Array.from(container.querySelectorAll('button:not(:disabled)'));
      if (!btns.length) return;
      const idx = btns.indexOf(document.activeElement);
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowDown') {
        ev.preventDefault();
        btns[(idx + 1) % btns.length].focus();
      } else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowUp') {
        ev.preventDefault();
        btns[(idx - 1 + btns.length) % btns.length].focus();
      }
    });
  }

  return { MIN_HIT_PX, computeLayout, hasOverlap, saveConfig, bindKeyboardNav };
});
