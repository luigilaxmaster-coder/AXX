/* Axx.prefs v1 — F9 single versioned preference authority.
 * Lazy read adapters preserve legacy keys without deleting them and never touch
 * pairing, credentials, grants, drafts, pending operation IDs, or axx.windows11.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.prefs = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const KEY = 'axx.prefs.v1';
  const SCHEMA_VERSION = 1;
  const MAX_IMPORT_BYTES = 65536;
  const unsafeKey = (key) => !key || ['__proto__', 'prototype', 'constructor'].includes(key);
  const SECRET_KEY_RE = /(token|secret|password|apikey|api_key|credential|cookie|auth|cert|private_key)/i;

  const DEFAULTS = Object.freeze({
    schemaVersion: SCHEMA_VERSION,
    appearance: { theme: 'dark', accent: '#b0baf0', density: 'comfortable', radius: 'md', materialLevel: 'auto', motionLevel: 'full' },
    icons: { pack: 'axx', bindings: {}, custom: {} },
    radial: { radius: 96, startAngle: -90, spacing: 1.0, order: [], minHitPx: 44 },
    materials: { buttonMaterial: 'optical-glass', buttonShape: 'squircle', surfaceMaterial: 'smoked-glass' },
    motion: { preset: 'spring', speed: 1.0, reduced: false },
    ambient: { mode: 'ambient', perimeterThicknessPx: 2, perimeterOpacity: 0.30, transitionMs: 200, fullscreenRespect: true, quietApps: [] },
    profiles: { active: 'default', manualOverride: false, hysteresisMs: 1200, rules: {} },
    groups: {}, surfaces: {}, revision: 0,
  });

  const LEGACY_ADAPTERS = {
    'appearance.theme': () => readLegacy('axx.interface.theme'),
    'appearance.density': () => readLegacyJson('axx.appearance.v1')?.density,
    'appearance.accent': () => readLegacyJson('axx.appearance.v1')?.accent,
    'radial.order': () => readLegacyJson('axx.orbit12')?.order,
    'radial.spacing': () => readLegacyJson('axx.orbit17.spacing')?.spacing,
  };

  const listeners = new Set();
  const undoStack = [];
  const redoStack = [];
  let transaction = null;
  let batchDepth = 0;
  let store = load();
  // Reconcile the established interface-theme setting into the versioned
  // preference authority. Older installs can have a newer theme in the legacy
  // key while axx.prefs.v1 still contains its original default.
  const activeTheme = root.Axx?.interfaceTheme?.value;
  if (activeTheme === 'light' || activeTheme === 'dark') {
    if (!store.revision && store.appearance.theme !== activeTheme) {
      store.appearance.theme = activeTheme;
      try { persist(store); } catch (_) { /* read-only host */ }
    }
  }

  function clone(obj) { return JSON.parse(JSON.stringify(obj)); }
  function activeStore() { return transaction ? transaction.draft : store; }
  function readLegacy(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
  function readLegacyJson(k) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (_) { return null; } }

  function deepMergeDefaults(input) {
    const base = clone(DEFAULTS);
    if (!input || typeof input !== 'object' || Array.isArray(input)) return base;
    for (const domain of ['appearance', 'icons', 'radial', 'materials', 'motion', 'ambient', 'profiles', 'groups', 'surfaces']) {
      if (input[domain] && typeof input[domain] === 'object' && !Array.isArray(input[domain])) {
        for (const [key, value] of Object.entries(input[domain])) {
          if (!unsafeKey(key)) base[domain][key] = value;
        }
      }
    }
    base.revision = Number.isSafeInteger(input.revision) && input.revision >= 0 ? input.revision : 0;
    base.schemaVersion = SCHEMA_VERSION;
    return base;
  }

  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      if (!raw) return clone(DEFAULTS);
      return deepMergeDefaults(JSON.parse(raw));
    } catch (_) {
      return clone(DEFAULTS);
    }
  }

  function receive(event) {
    if (event.key !== KEY || !event.newValue) return;
    let next;
    try {
      if (localStorage.getItem(KEY) !== event.newValue) return;
      next = deepMergeDefaults(JSON.parse(event.newValue));
    } catch (_) { return; }
    if (next.revision <= store.revision) return;
    store = next;
    undoStack.length = redoStack.length = 0;
    if (transaction) { transaction.stale = true; return; }
    emit('*', store);
  }
  root.addEventListener?.('storage', receive);

  // One gesture / preset / multi-surface edit is a single reversible change.
  function batch(fn, options = {}) {
    if (batchDepth) return fn();
    const own = !transaction, id = own ? beginTransaction() : transaction.id;
    const old = clone(transaction.draft);
    const dirty = transaction.dirty;
    batchDepth++;
    try {
      const result = fn();
      if (result?.then) throw new Error('La edición debe ser síncrona');
      batchDepth--;
      if (JSON.stringify(transaction.draft) !== JSON.stringify(old)) {
        if (options.recordHistory !== false) {
          transaction.undoStack.push(old);
          if (transaction.undoStack.length > 30) transaction.undoStack.shift();
          transaction.redoStack.length = 0;
        }
        if (!own) emit('*', transaction.draft);
      }
      if (own) commitTransaction(id);
      return result;
    } catch (error) {
      batchDepth = 0;
      if (own) cancelTransaction(id);
      else { transaction.draft = old; transaction.dirty = dirty; }
      throw error;
    }
  }

  function emit(path, value, snapshot = activeStore()) {
    if (batchDepth) return;
    for (const fn of listeners) { try { fn(path, value, clone(snapshot)); } catch (_) {} }
  }

  function get(path) {
    if (!path) return clone(activeStore());
    const parts = String(path).split('.');
    let cur = activeStore();
    for (const p of parts) {
      if (cur == null || typeof cur !== 'object' || !Object.hasOwn(cur, p)) { cur = undefined; break; }
      cur = cur[p];
    }
    if (cur === undefined && LEGACY_ADAPTERS[path]) {
      const legacyVal = LEGACY_ADAPTERS[path]();
      if (legacyVal !== null && legacyVal !== undefined) return legacyVal;
    }
    return cur && typeof cur === 'object' ? clone(cur) : cur;
  }

  function set(path, value, opts = {}) {
    if (!path || typeof path !== 'string' || path.split('.').some(unsafeKey)) return;
    if (path === 'revision' || path.startsWith('revision.')) return;
    if (transaction) {
      if (!batchDepth && opts.recordHistory !== false) {
        transaction.undoStack.push(clone(transaction.draft));
        if (transaction.undoStack.length > 30) transaction.undoStack.shift();
        transaction.redoStack.length = 0;
      }
      const parts = path.split('.');
      let cur = transaction.draft;
      for (let i = 0; i < parts.length - 1; i++) {
        const p = parts[i];
        if (!Object.hasOwn(cur, p) || !cur[p] || typeof cur[p] !== 'object') cur[p] = {};
        cur = cur[p];
      }
      cur[parts[parts.length - 1]] = value && typeof value === 'object' ? clone(value) : value;
      transaction.dirty = true;
      emit(path, value, transaction.draft);
      return value;
    }
    if (JSON.stringify(get(path)) === JSON.stringify(value)) return value;
    const next = clone(store);
    const parts = path.split('.');
    let cur = next;
    for (const part of parts.slice(0,-1)) {
      if (!Object.hasOwn(cur,part) || !cur[part] || typeof cur[part] !== 'object') cur[part] = {};
      cur = cur[part];
    }
    cur[parts.at(-1)] = value && typeof value === 'object' ? clone(value) : value;
    persist(next);
    if (opts.recordHistory !== false) {
      undoStack.push(store);
      if (undoStack.length > 30) undoStack.shift();
      redoStack.length = 0;
    }
    store = next;
    emit(path, value);
    return value;
  }

  // Portable visual fields only. Profiles, automation rules and other local
  // state never travel with a design, even if supplied by an older export.
  function portable(data) {
    const invalid = () => { throw new Error('Preferencia visual no válida'); };
    const record = (v) => v && typeof v === 'object' && !Array.isArray(v) ? v : invalid();
    const range = (lo, hi) => (v) => Number.isFinite(v) && v >= lo && v <= hi;
    const choice = (...items) => (v) => items.includes(v);
    const hex = (v) => typeof v === 'string' && /^#[\da-f]{6}$/i.test(v);
    const icon = (v) => typeof v === 'string' && /^(axx|lucide|user):[\w-]{1,100}$/.test(v);
    const preset = choice('spring', 'snappy', 'gentle', 'reduced');
    const fontFamily = choice('system', 'rounded', 'serif');
    const shape = choice('circle', 'squircle', 'hexagon', 'capsule', 'organic');
    const material = choice('optical-glass','smoked-glass','frosted','obsidian','metallic','titanium','matte','crystal','outline','transparent','solid','inherit');
    const fields = (source, schema) => {
      const out = {};
      for (const [k, check] of Object.entries(schema)) {
        if (!Object.hasOwn(record(source), k)) continue;
        if (!check(source[k])) invalid();
        out[k] = source[k];
      }
      return out;
    };
    record(data);
    const result = {};
    const domains = {
      appearance: { presetId: v => typeof v === 'string' && /^[a-z0-9-]{1,60}$/.test(v),
        fontScale: range(.85,1.4), iconScale: range(.7,1.6), iconWeight: range(1,3), shadow: range(0,100),
        spacing: range(.7,1.5), scrollbar: choice('auto','thin'), shapeEdited: choice(true,false), manual: choice(true,false), explicitAccent: choice('dark','light'), theme: choice('light','dark'), palette: v => typeof v === 'string' && /^[a-z-]{1,32}$/.test(v), accent: hex, density: choice('compact','comfortable','spacious'),
        radius: choice('xs','sm','md','lg','xl','pill'), fontFamily, textScale: choice('normal','large'),
        illumination: range(0,100), opacity: range(40,100), motionLevel: choice('full','reduced'),
        materialLevel: choice('auto','off','flat','tint','glass','liquid') },
      motion: { preset, speed: range(.1,5), reduced: (v) => typeof v === 'boolean' },
      materials: { surfaceMaterial: material, buttonMaterial: material, buttonShape: shape },
      radial: { radius: range(56,240), startAngle: range(-360,360), spacing: range(.1,5), minHitPx: range(44,120),
        order: (v) => Array.isArray(v) && v.every((id) => typeof id === 'string' && /^[\w-]{1,80}$/.test(id) && !unsafeKey(id)) },
    };
    for (const [domain, schema] of Object.entries(domains)) {
      if (Object.hasOwn(data, domain)) result[domain] = fields(data[domain], schema);
    }
    if (Object.hasOwn(data, 'icons')) {
      result.icons = fields(data.icons, { pack: choice('axx','lucide') });
      for (const key of ['custom','bindings']) {
        if (!Object.hasOwn(data.icons, key)) continue;
        const out = result.icons[key] = {};
        for (const [id, value] of Object.entries(record(data.icons[key]))) {
          if (unsafeKey(id) || SECRET_KEY_RE.test(id)) continue;
          if (key === 'custom') {
            if (!root.Axx?.icons?.validateCustom) invalid();
            out[id] = root.Axx.icons.validateCustom(id, value);
          } else {
            if (!/^[\w-]{1,80}$/.test(id) || !icon(value)) invalid();
            out[id] = value;
          }
        }
      }
    }
    const groups = source => {
      const result = {};
      for (const [key, value] of Object.entries(record(source))) {
        if (!['buttons','icons','panels','windows','widgets','sliders','inputs','menus','indicators','radial','titles','secondary','scrollbars','dialogs'].includes(key)) invalid();
        result[key] = fields(value, { fontFamily, shape, color: hex, accent: hex, radius: range(4,40),
          size: range(32,80), fontSize: range(9,28), light: range(0,100), motion: range(0,800), material });
      }
      return result;
    };
    if (Object.hasOwn(data,'groups')) result.groups = groups(data.groups);
    if (Object.hasOwn(data, 'surfaces')) {
      result.surfaces = {};
      for (const [id, surface] of Object.entries(record(data.surfaces))) {
        if (!/^view-[\w-]+$/.test(id)) continue;
        const clean = result.surfaces[id] = fields(surface, { fontFamily, material, light: range(0,100),
          radius: range(8,40), opacity: range(.4,1), accent: hex, motion: preset, offsetX: range(-80,80),
          offsetY: range(-80,80), width: range(320,680), height: range(360,820) });
        if (Object.hasOwn(surface,'groups')) clean.groups = groups(surface.groups);
        if (!Object.hasOwn(surface, 'components')) continue;
        const viewId = ['view-acts','view-codestudio'].includes(id) ? 'view-agent' : id;
        clean.components = {};
        for (const [selector, values] of Object.entries(record(surface.components))) {
          // Accept only the ID and scoped paths emitted by Design Lab.
          if (selector.length > 1024 || !/^#[\w-]+$/.test(selector) &&
              (!selector.startsWith('#' + viewId + ' ') || !/^#[\w-]+ [\w-]+(?:\.[\w-]+|:nth-of-type\(\d+\)| > [\w-]+|\[data-[\w-]+="[\w-]+"\])*$/.test(selector))) invalid();
          clean.components[selector] = fields(values, { fontFamily, material, shape, color: hex, iconId: icon,
            radius: range(4,40), light: range(0,100), size: range(32,80), fontSize: range(9,28),
            offsetX: range(-40,40), offsetY: range(-40,40), motion: range(0,800) });
        }
      }
    }
    if (data.appearance?.colors) {
      result.appearance.colors = {};
      for (const theme of ['light','dark']) {
        const colors = data.appearance.colors[theme];
        if (colors) result.appearance.colors[theme] = fields(colors,{background:hex,text:hex,icons:hex});
      }
    }
    if (!Object.keys(result).length) invalid();
    return result;
  }

  function checkSize(raw) {
    if (typeof raw !== 'string' || new TextEncoder().encode(raw).length > MAX_IMPORT_BYTES) {
      throw new Error('Archivo inválido o superior a 64 KB');
    }
    return raw;
  }

  function exportConfig() {
    return checkSize(JSON.stringify({
      schema: 'axx.prefs.v1', schemaVersion: SCHEMA_VERSION,
      exportedAt: new Date().toISOString(), data: portable(activeStore()),
    }));
  }

  function importConfig(rawText) {
    const parsed = JSON.parse(checkSize(rawText));
    if (parsed?.schema !== 'axx.prefs.v1' || (parsed.schemaVersion !== undefined && parsed.schemaVersion !== SCHEMA_VERSION)) {
      throw new Error('Versión de preferencias incompatible');
    }
    const incoming = portable(parsed.data);
    const imported = clone(activeStore());
    for (const [key, value] of Object.entries(incoming)) {
      if (key === 'surfaces') {
        // Preserve unrelated local surface domains that are not portable.
        const local = Object.entries(imported.surfaces).filter(([id]) => !/^view-[\w-]+$/.test(id));
        imported.surfaces = { ...Object.fromEntries(local), ...value };
      } else if (key === 'groups') imported.groups = value;
      else imported[key] = { ...imported[key], ...value };
    }
    if (transaction) {
      transaction.undoStack.push(clone(transaction.draft));
      if (transaction.undoStack.length > 30) transaction.undoStack.shift();
      transaction.redoStack.length = 0;
      transaction.draft = imported;
      transaction.dirty = true;
    } else {
      persist(imported);
      undoStack.push(clone(store));
      if (undoStack.length > 30) undoStack.shift();
      redoStack.length = 0;
      store = imported;
    }
    emit('*', imported);
    return clone(imported);
  }

  function persist(next) {
    const existing = readLegacyJson(KEY);
    if ((existing?.revision || 0) > store.revision || transaction?.stale)
      throw new Error('La apariencia cambió en otra ventana. Descarta el borrador para cargar la revisión actual.');
    next.revision = (store.revision || 0) + 1;
    const json = JSON.stringify(next);
    localStorage.setItem(KEY, json);
    if (localStorage.getItem(KEY) !== json) throw new Error('No se pudo verificar el guardado');
  }

  function undo() {
    if (transaction) {
      if (!transaction.undoStack.length) return false;
      transaction.redoStack.push(clone(transaction.draft));
      transaction.draft = transaction.undoStack.pop();
      transaction.dirty = true;
      emit('*', transaction.draft);
      return true;
    }
    if (!undoStack.length) return false;
    const next = clone(undoStack.at(-1));
    persist(next);
    redoStack.push(store);
    undoStack.pop();
    store = next;
    emit('*', store);
    return true;
  }

  function redo() {
    if (transaction) {
      if (!transaction.redoStack.length) return false;
      transaction.undoStack.push(clone(transaction.draft));
      transaction.draft = transaction.redoStack.pop();
      transaction.dirty = true;
      emit('*', transaction.draft);
      return true;
    }
    if (!redoStack.length) return false;
    const next = clone(redoStack.at(-1));
    persist(next);
    undoStack.push(store);
    redoStack.pop();
    store = next;
    emit('*', store);
    return true;
  }

  function reset() {
    if (transaction) {
      transaction.undoStack.push(clone(transaction.draft));
      transaction.redoStack.length = 0;
      transaction.draft = clone(DEFAULTS);
      transaction.dirty = true;
      emit('*', transaction.draft);
      return clone(transaction.draft);
    }
    const next = clone(DEFAULTS);
    persist(next);
    undoStack.push(store);
    redoStack.length = 0;
    store = next;
    emit('*', store);
    return clone(store);
  }

  function beginTransaction() {
    if (transaction) return transaction.id;
    transaction = { id: `prefs-edit-${Date.now().toString(36)}`, draft: clone(store), undoStack: clone(undoStack), redoStack: [], dirty: false };
    emit('*', transaction.draft);
    return transaction.id;
  }

  function commitTransaction(id) {
    if (!transaction || (id && transaction.id !== id)) return false;
    const current = transaction;
    const hasChanges = JSON.stringify(current.draft) !== JSON.stringify(store);
    if (current.dirty && hasChanges) {
      const next = deepMergeDefaults(current.draft);
      persist(next); // Leave the draft and history intact on quota or access errors.
      undoStack.push(clone(store));
      if (undoStack.length > 30) undoStack.shift();
      redoStack.length = 0;
      store = next;
    }
    transaction = null;
    emit('*', store);
    return clone(store);
  }

  function cancelTransaction(id) {
    if (!transaction || (id && transaction.id !== id)) return false;
    transaction = null;
    emit('*', store);
    return clone(store);
  }

  const SETTINGS_CATALOG = Object.freeze([
    { path: 'appearance.theme', label: 'Tema visual', tier: 'basic', performanceImpact: 'low', recommended: 'dark', description: 'Alterna entre tema oscuro y claro para toda la interfaz.' },
    { path: 'appearance.density', label: 'Densidad de interfaz', tier: 'basic', performanceImpact: 'low', recommended: 'comfortable', description: 'Ajusta el espaciado en paneles, listas y controles.' },
    { path: 'ambient.mode', label: 'Modo ambiental', tier: 'basic', performanceImpact: 'low', recommended: 'ambient', description: 'Controla la presencia del perímetro y telemetría (Minimal, Ambient, Immersive, Focus, Diagnostic).' },
    { path: 'ambient.perimeterOpacity', label: 'Intensidad del perímetro', tier: 'basic', performanceImpact: 'low', recommended: 0.30, description: 'Opacidad del borde ambiental activo (0% en reposo).' },
    { path: 'ambient.quietApps', label: 'Aplicaciones silenciosas', tier: 'basic', performanceImpact: 'low', recommended: [], description: 'Suprime overlays e interrupciones mientras usas estas aplicaciones.' },
    { path: 'motion.reduced', label: 'Reducir animaciones', tier: 'basic', performanceImpact: 'low', recommended: false, description: 'Desactiva transiciones y resortes para máxima respuesta y menor consumo.' },
    { path: 'materials.buttonMaterial', label: 'Material de controles', tier: 'advanced', performanceImpact: 'medium', recommended: 'optical-glass', description: 'Acabado visual aplicado globalmente a botones y superficies.' },
    { path: 'radial.radius', label: 'Radio del menú radial', tier: 'advanced', performanceImpact: 'low', recommended: 96, description: 'Distancia orbital del menú radial de herramientas.' },
    { path: 'profiles.hysteresisMs', label: 'Histéresis de perfiles contextuales', tier: 'advanced', performanceImpact: 'low', recommended: 1200, description: 'Evita cambios bruscos de perfil al alternar ventanas.' },
  ]);

  function searchSettings(query = '') {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return SETTINGS_CATALOG.slice();
    return SETTINGS_CATALOG.filter(item =>
      item.path.toLowerCase().includes(q) ||
      item.label.toLowerCase().includes(q) ||
      item.description.toLowerCase().includes(q) ||
      item.tier.toLowerCase().includes(q)
    );
  }

  function resolveForAct(actId, groupId = null) {
    const cur = activeStore();
    const aid = String(actId || '').trim().toUpperCase();
    const actOv = cur.surfaces?.[`act:${aid}`];
    if (actOv && typeof actOv === 'object' && Object.keys(actOv).length) {
      return { scope: 'individual', actId: aid, ...actOv };
    }
    const grpOv = groupId ? cur.groups?.[String(groupId).trim().toLowerCase()] : null;
    if (grpOv && typeof grpOv === 'object' && Object.keys(grpOv).length) {
      return { scope: 'group', actId: aid, ...grpOv };
    }
    return { scope: 'global', actId: aid, material: cur.materials?.buttonMaterial || 'optical-glass', motion: cur.motion?.preset || 'spring' };
  }

  return {
    KEY,
    SCHEMA_VERSION,
    DEFAULTS,
    SETTINGS_CATALOG,
    get,
    set,
    batch,
    searchSettings,
    resolveForAct,
    get revision() { return store.revision; },
    exportConfig,
    importConfig,
    undo,
    redo,
    reset,
    beginTransaction,
    commitTransaction,
    cancelTransaction,
    get canUndo() { return Boolean((transaction?.undoStack || undoStack).length); },
    get canRedo() { return Boolean((transaction?.redoStack || redoStack).length); },
    get hasTransaction() { return transaction !== null; },
    get transactionDirty() { return Boolean(transaction?.dirty); },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
