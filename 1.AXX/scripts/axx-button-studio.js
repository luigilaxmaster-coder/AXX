/* Axx.buttonStudio — F12 Button Material Studio routed through the single Axx.materials adapter.
 * Supports circle, squircle, hexagon, capsule, organic shapes & WCAG AA contrast verification.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.buttonStudio = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const SHAPES = Object.freeze(['circle', 'squircle', 'hexagon', 'capsule', 'organic']);
  const handles = new WeakMap();

  function parseHex(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
    if (!m) return [255, 255, 255];
    const n = parseInt(m[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function luminance(hex) {
    const [r, g, b] = parseHex(hex).map((v) => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function contrastRatio(fgHex, bgHex) {
    const l1 = luminance(fgHex);
    const l2 = luminance(bgHex);
    return Math.round(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)) * 100) / 100;
  }

  function applyButton(element, opts = {}) {
    if (!element) throw new Error('Axx.buttonStudio.applyButton: element required');
    const shape = SHAPES.includes(opts.shape) ? opts.shape : (Axx.prefs?.get?.('materials.buttonShape') || 'squircle');
    const material = opts.material || Axx.prefs?.get?.('materials.buttonMaterial') || 'optical-glass';
    element.dataset.shape = shape;

    const prev = handles.get(element);
    if (prev && typeof prev.destroy === 'function') prev.destroy();
    if (Axx.materials?.create) {
      const h = Axx.materials.create({
        element,
        ownerId: opts.ownerId || `button-studio-${element.id || shape}`,
        material,
        level: opts.level || 'glass',
        radius: shape === 'circle' || shape === 'capsule' ? 999 : 14,
        patch: opts.patch || null,
      });
      handles.set(element, h);
      return h;
    }
    element.dataset.material = material;
    return null;
  }

  function disposeButton(element) {
    const prev = handles.get(element);
    if (prev && typeof prev.destroy === 'function') prev.destroy();
    handles.delete(element);
  }

  return { SHAPES, contrastRatio, meetsAA: (fg, bg) => contrastRatio(fg, bg) >= 4.5, applyButton, disposeButton };
});
