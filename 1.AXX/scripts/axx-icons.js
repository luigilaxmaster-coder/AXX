/* Axx.icons — F10 Icon/Action Indirection, Local On-Demand Packs & Strict SVG Sanitizer.
 * Rule 7 & 9: iconId != actionId; personalization never changes what an action executes.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.icons = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const MAX_SVG_BYTES = 16384;
  const ALLOWED_TAGS = new Set(['svg', 'path', 'circle', 'rect', 'line', 'polyline', 'polygon', 'ellipse', 'g']);
  const FORBIDDEN_RE = /<\s*(script|foreignObject|iframe|object|embed|style|animate|set)\b|on[a-z]+\s*=|javascript\s*:|data\s*:\s*text\/html|https?:\/\/|xlink:href\s*=\s*["'](?!#)/i;

  /** Bundled default AXX Signature minimal set (zero CDN, zero full catalog at startup) */
  const BUNDLED = {
    'axx:undo':      '<path d="m9 5-6 6 6 6M3 11h11a6 6 0 0 1 6 6v2"/>',
    'axx:redo':      '<path d="m15 5 6 6-6 6M21 11H10a6 6 0 0 0-6 6v2"/>',
    'axx:close':     '<path d="m6 6 12 12M18 6 6 18"/>',
    'axx:chat':      '<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H5l-2 2v-7.5a8.5 8.5 0 1 1 18-3Z"/>',
    'axx:magicpen':  '<path d="m12 3 2.5 5.5L20 11l-5.5 2.5L12 19l-2.5-5.5L4 11l5.5-2.5Z"/>',
    'axx:code':      '<path d="m8 9-4 3 4 3m8-6 4 3-4 3m-3-9-2 12"/>',
    'axx:acts':      '<circle cx="12" cy="7" r="3"/><circle cx="6" cy="17" r="2.5"/><circle cx="18" cy="17" r="2.5"/><path d="M12 10v3m-4 2 4-2 4 2"/>',
    'axx:voice':     '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0m-7 7v3"/>',
    'axx:music':     '<path d="M9 18V6l11-2v12"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    'axx:settings':  '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/>',
    'axx:notes':     '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    'axx:ai':        '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    'axx:timer':     '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2.5M9 2h6"/>',
    // Voice and live-control set used by AXX LIVE.
    'axx:mic-off':     '<path d="M15 9.5V6a3 3 0 0 0-5.7-1.3M9 9v2a3 3 0 0 0 4.6 2.5M5 11a7 7 0 0 0 11.2 5.6M19 11a7 7 0 0 1-.7 3M12 18v3M4 4l16 16"/>',
    'axx:speaker':     '<path d="M4 10v4h4l5 4V6L8 10Z"/><path d="M16.5 9a4.5 4.5 0 0 1 0 6M19 6.5a8 8 0 0 1 0 11"/>',
    'axx:speaker-off': '<path d="M4 10v4h4l5 4V6L8 10Z"/><path d="m17 9.5 5 5m0-5-5 5"/>',
    'axx:screen':      '<rect x="3" y="4" width="18" height="12" rx="2.5"/><path d="M8.5 20h7M12 16v4"/>',
    'axx:hand':        '<path d="M8 13V6a1.5 1.5 0 0 1 3 0v5m0-6.5a1.5 1.5 0 0 1 3 0V11m0-4.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7h-.4a6 6 0 0 1-5-2.7l-2-3.2a1.6 1.6 0 0 1 2.6-1.8L8 15"/>',
    'axx:pointer':     '<path d="m5 3 14 7.5-6.2 1.8L10.5 19Z"/>',
    'axx:sliders':     '<path d="M4 7h9m4 0h3M4 17h3m4 0h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
    'axx:pause':       '<path d="M9 6v12M15 6v12"/>',
    'axx:power':       '<path d="M12 3.5v8"/><path d="M7.4 6.6a7 7 0 1 0 9.2 0"/>',
    'axx:send':        '<path d="M12 19V5m-6 6 6-6 6 6"/>',
    'axx:shield':      '<path d="M12 3 5 6v5.2c0 4.4 3 8.1 7 9.8 4-1.7 7-5.4 7-9.8V6Z"/><path d="m9 12 2 2 4-4"/>',
    'axx:checklist':   '<path d="M10 6h10M10 12h10M10 18h10M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>',
    'axx:wave':        '<path d="M4 10v4m4-7v10m4-13v16m4-13v10m4-7v4"/>',
    'axx:more':        '<circle cx="6" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18" cy="12" r="1.2"/>',
  };

  const registry = new Map(Object.entries(BUNDLED));
  const loadedPacks = new Set(['axx']);
  let selectedPack = Axx.prefs?.get?.('icons.pack') === 'lucide' ? 'lucide' : 'axx';

  function shortHash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return (h >>> 0).toString(16).padStart(8, '0');
  }

  function sanitizeSvg(rawSvg) {
    if (typeof rawSvg !== 'string' || !rawSvg.trim()) {
      throw new Error('SVG vacío');
    }
    if (new TextEncoder().encode(rawSvg).length > MAX_SVG_BYTES) {
      throw new Error('SVG excede el tamaño máximo permitido (16 KB)');
    }
    if (/<!|<\?/.test(rawSvg) || FORBIDDEN_RE.test(rawSvg.replace(/\sxmlns=["']http:\/\/www\.w3\.org\/2000\/svg["']/g, ''))) {
      throw new Error('SVG rechazado: contiene script, evento inline o referencia externa');
    }
    if (typeof DOMParser !== 'undefined') {
      const doc = new DOMParser().parseFromString(rawSvg, 'image/svg+xml');
      if (doc.querySelector('parsererror')) throw new Error('SVG malformado');
      const svg = doc.documentElement;
      if (!svg || svg.tagName.toLowerCase() !== 'svg') throw new Error('Raíz <svg> requerida');
      const all = [svg, ...svg.querySelectorAll('*')];
      for (const node of all) {
        const tag = node.tagName.toLowerCase();
        if (!ALLOWED_TAGS.has(tag)) throw new Error(`Etiqueta SVG no permitida: <${tag}>`);
        for (const attr of Array.from(node.attributes)) {
          const name = attr.name.toLowerCase();
          if (name.startsWith('on') || name === 'href' || name === 'xlink:href' || name === 'style') {
            throw new Error(`Atributo SVG no permitido: ${attr.name}`);
          }
          if (/url\s*\(|javascript\s*:/i.test(attr.value)) {
            throw new Error(`Valor de atributo SVG no permitido en ${attr.name}`);
          }
        }
      }
      return svg.innerHTML.trim();
    }
    return rawSvg.replace(/^<svg[^>]*>/i, '').replace(/<\/svg>\s*$/i, '').trim();
  }

  function importCustomSvg(rawSvg) {
    const cleanInner = sanitizeSvg(rawSvg);
    const id = 'user:' + shortHash(cleanInner);
    validateCustom(id, cleanInner);
    registry.set(id, cleanInner);
    const custom = Object.assign({}, Axx.prefs?.get?.('icons.custom') || {});
    custom[id] = cleanInner;
    Axx.prefs?.set?.('icons.custom', custom);
    return id;
  }

  async function loadPack(packName) {
    if (loadedPacks.has(packName)) return true;
    if (!/^[a-z0-9-]+$/.test(packName)) throw new Error('Nombre de pack inválido');
    const res = await fetch(`assets/icons/${packName}-pack.json`);
    if (!res.ok) throw new Error(`Pack no disponible: ${packName}`);
    const data = await res.json();
    if (data && typeof data.icons === 'object') {
      for (const [k, inner] of Object.entries(data.icons)) {
        registry.set(`${packName}:${k}`, sanitizeSvg(`<svg viewBox="0 0 24 24">${inner}</svg>`));
      }
    }
    loadedPacks.add(packName);
    return true;
  }

  let packRequest = 0;
  async function setPack(packName, options = {}) {
    if (!['axx', 'lucide'].includes(packName)) throw new Error('Pack de iconos no disponible');
    const request = ++packRequest;
    if (packName === 'lucide') await loadPack(packName);
    if (request !== packRequest) return selectedPack;
    selectedPack = packName;
    if (options.persist !== false) Axx.prefs?.set?.('icons.pack', packName);
    return selectedPack;
  }

  function bindAction(actionId, iconId) {
    if (!actionId || !iconId) return;
    const bindings = Object.assign({}, Axx.prefs?.get?.('icons.bindings') || {});
    bindings[actionId] = iconId;
    Axx.prefs?.set?.('icons.bindings', bindings);
  }

  function resolveIconId(actionId) {
    const bindings = Axx.prefs?.get?.('icons.bindings') || {};
    if (bindings[actionId] && registry.has(bindings[actionId])) return bindings[actionId];
    if (registry.has(`${selectedPack}:${actionId}`)) return `${selectedPack}:${actionId}`;
    if (registry.has(`axx:${actionId}`)) return `axx:${actionId}`;
    if (registry.has(actionId)) return actionId;
    return 'axx:magicpen';
  }

  function renderSvg(actionOrIconId, size = 20) {
    const iconId = registry.has(actionOrIconId) ? actionOrIconId : resolveIconId(actionOrIconId);
    const inner = registry.get(iconId) || BUNDLED['axx:magicpen'];
    return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
  }

  // Hydrate previously imported user icons lazily from Axx.prefs
  function validateCustom(id, inner) {
    if (typeof inner !== 'string' || id !== 'user:' + shortHash(inner) || typeof DOMParser === 'undefined') {
      throw new Error('Identificador de icono no válido');
    }
    return sanitizeSvg('<svg>' + inner + '</svg>');
  }

  function syncCustom() {
    const saved = Axx.prefs?.get?.('icons.custom') || {};
    for (const id of registry.keys()) if (id.startsWith('user:') && !Object.hasOwn(saved, id)) registry.delete(id);
    for (const [id, inner] of Object.entries(saved)) {
      if (!id.startsWith('user:') || registry.get(id) === inner) continue;
      try { registry.set(id, validateCustom(id, inner)); }
      catch (_) { registry.delete(id); }
    }
  }
  syncCustom();
  Axx.prefs?.subscribe?.((path) => {
    if (['*', 'icons', 'icons.custom'].includes(path)) syncCustom();
  });

  return {
    sanitizeSvg, validateCustom,
    importCustomSvg,
    loadPack,
    setPack,
    getPack: () => selectedPack,
    bindAction,
    resolveIconId,
    renderSvg,
    listLoaded: () => Array.from(registry.keys()),
    getLoadedPacks: () => Array.from(loadedPacks),
  };
});
