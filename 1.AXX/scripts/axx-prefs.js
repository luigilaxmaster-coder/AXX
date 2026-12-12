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
  const SECRET_KEY_RE = /(token|secret|password|apikey|api_key|credential|cookie|auth|cert|private_key)/i;

  const DEFAULTS = Object.freeze({
    schemaVersion: SCHEMA_VERSION,
    appearance: { theme: 'dark', accent: '#b0baf0', density: 'comfortable', radius: 'md', materialLevel: 'auto', motionLevel: 'full' },
    icons: { pack: 'axx', bindings: {}, custom: {} },
    radial: { radius: 96, startAngle: -90, spacing: 1.0, order: [], minHitPx: 44 },
    materials: { buttonMaterial: 'optical-glass', buttonShape: 'squircle', surfaceMaterial: 'smoked-glass' },
    motion: { preset: 'spring', speed: 1.0, reduced: false },
    profiles: { active: 'default', manualOverride: false, hysteresisMs: 1200, rules: {} },
    surfaces: {},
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
  let store = load();
  // Reconcile the established interface-theme setting into the versioned
  // preference authority. Older installs can have a newer theme in the legacy
  // key while axx.prefs.v1 still contains its original default.
  const activeTheme = root.Axx?.interfaceTheme?.value;
  if (activeTheme === 'light' || activeTheme === 'dark') {
    if (store.appearance.theme !== activeTheme) {
      store.appearance.theme = activeTheme;
      save();
    }
  }

  function clone(obj) { return JSON.parse(JSON.stringify(obj)); }
  function activeStore() { return transaction ? transaction.draft : store; }
  function readLegacy(k) { try { return localStorage.getItem(k); } catch (_) { return null; } }
  function readLegacyJson(k) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (_) { return null; } }

  function deepMergeDefaults(input) {
    const base = clone(DEFAULTS);
    if (!input || typeof input !== 'object' || Array.isArray(input)) return base;
    for (const domain of ['appearance', 'icons', 'radial', 'materials', 'motion', 'profiles', 'surfaces']) {
      if (input[domain] && typeof input[domain] === 'object' && !Array.isArray(input[domain])) {
        base[domain] = Object.assign(base[domain], input[domain]);
      }
    }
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

  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (_) {}
  }

  function emit(path, value, snapshot = activeStore()) {
    for (const fn of listeners) { try { fn(path, value, clone(snapshot)); } catch (_) {} }
  }

  function get(path) {
    if (!path) return clone(activeStore());
    const parts = String(path).split('.');
    let cur = activeStore();
    for (const p of parts) {
      if (cur == null || typeof cur !== 'object') { cur = undefined; break; }
      cur = cur[p];
    }
    if (cur === undefined && LEGACY_ADAPTERS[path]) {
      const legacyVal = LEGACY_ADAPTERS[path]();
      if (legacyVal !== null && legacyVal !== undefined) return legacyVal;
    }
    return cur && typeof cur === 'object' ? clone(cur) : cur;
  }

  function set(path, value, opts = {}) {
    if (!path || typeof path !== 'string') return;
    if (transaction) {
      if (opts.recordHistory !== false) {
        transaction.undoStack.push(clone(transaction.draft));
        if (transaction.undoStack.length > 30) transaction.undoStack.shift();
        transaction.redoStack.length = 0;
      }
      const parts = path.split('.');
      let cur = transaction.draft;
      for (let i = 0; i < parts.length - 1; i++) {
        const p = parts[i];
        if (!cur[p] || typeof cur[p] !== 'object') cur[p] = {};
        cur = cur[p];
      }
      cur[parts[parts.length - 1]] = value && typeof value === 'object' ? clone(value) : value;
      transaction.dirty = true;
      emit(path, value, transaction.draft);
      return value;
    }
    if (opts.recordHistory !== false) {
      undoStack.push(clone(store));
      if (undoStack.length > 30) undoStack.shift();
      redoStack.length = 0;
    }
    const parts = path.split('.');
    let cur = store;
    for (let i = 0; i < parts.length - 1; i++) {
      const p = parts[i];
      if (!cur[p] || typeof cur[p] !== 'object') cur[p] = {};
      cur = cur[p];
    }
    cur[parts[parts.length - 1]] = value && typeof value === 'object' ? clone(value) : value;
    save();
    emit(path, value);
    return value;
  }

  function stripSecrets(obj) {
    if (Array.isArray(obj)) return obj.map(stripSecrets);
    if (!obj || typeof obj !== 'object') return obj;
    const out = {};
    for (const [k, v] of Object.entries(obj)) {
      if (SECRET_KEY_RE.test(k)) continue;
      out[k] = stripSecrets(v);
    }
    return out;
  }

  function exportConfig() {
    return JSON.stringify({
      schema: 'axx.prefs.v1',
      schemaVersion: SCHEMA_VERSION,
      exportedAt: new Date().toISOString(),
      data: stripSecrets(clone(activeStore())),
    }, null, 2);
  }

  function importConfig(rawText) {
    if (typeof rawText !== 'string' || rawText.length > MAX_IMPORT_BYTES) {
      throw new Error('Axx.prefs: payload inválido o excede 64 KB');
    }
    const parsed = JSON.parse(rawText);
    if (!parsed || parsed.schema !== 'axx.prefs.v1' || typeof parsed.data !== 'object') {
      throw new Error('Axx.prefs: esquema no válido (se requiere axx.prefs.v1)');
    }
    const imported = deepMergeDefaults(stripSecrets(parsed.data));
    if (transaction) {
      transaction.undoStack.push(clone(transaction.draft));
      transaction.redoStack.length = 0;
      transaction.draft = imported;
      transaction.dirty = true;
      emit('*', transaction.draft);
      return clone(transaction.draft);
    }
    undoStack.push(clone(store));
    redoStack.length = 0;
    store = imported;
    save();
    emit('*', store);
    return clone(store);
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
    redoStack.push(clone(store));
    store = undoStack.pop();
    save();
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
    undoStack.push(clone(store));
    store = redoStack.pop();
    save();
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
    undoStack.push(clone(store));
    redoStack.length = 0;
    store = clone(DEFAULTS);
    save();
    emit('*', store);
    return clone(store);
  }

  function beginTransaction() {
    if (transaction) return transaction.id;
    transaction = { id: `prefs-edit-${Date.now().toString(36)}`, draft: clone(store), undoStack: [], redoStack: [], dirty: false };
    emit('*', transaction.draft);
    return transaction.id;
  }

  function commitTransaction(id) {
    if (!transaction || (id && transaction.id !== id)) return false;
    const current = transaction;
    const hasChanges = JSON.stringify(current.draft) !== JSON.stringify(store);
    if (current.dirty && hasChanges) {
      undoStack.push(clone(store));
      if (undoStack.length > 30) undoStack.shift();
      redoStack.length = 0;
      store = deepMergeDefaults(current.draft);
      save();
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

  return {
    KEY,
    SCHEMA_VERSION,
    DEFAULTS,
    get,
    set,
    exportConfig,
    importConfig,
    undo,
    redo,
    reset,
    beginTransaction,
    commitTransaction,
    cancelTransaction,
    get hasTransaction() { return transaction !== null; },
    get transactionDirty() { return Boolean(transaction?.dirty); },
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
  };
});
