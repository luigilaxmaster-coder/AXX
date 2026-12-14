/* AXX Graphics Resource Manager (`Axx.graphics`) — Incremento 08
 * Centralized ownership, reference counting, bounded LRU cache eviction,
 * explicit component lifecycle (INITIALIZE -> ACTIVE -> SUSPENDED -> DISPOSED),
 * WebGL context recovery hooks, and resource budget telemetry.
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  const Axx = root.Axx || (root.Axx = {});
  Axx.graphics = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function () {
  'use strict';

  const LIFECYCLE_STATES = Object.freeze({
    INITIALIZE: 'INITIALIZE',
    ACTIVE: 'ACTIVE',
    SUSPENDED: 'SUSPENDED',
    DISPOSED: 'DISPOSED',
  });

  const DEFAULT_BUDGETS = Object.freeze({
    maxGeometries: 256,
    maxMaterials: 256,
    maxTextures: 128,
    maxRenderTargets: 16,
    maxGlbAssets: 8,
    maxCacheEntries: 64,
    maxCacheBytes: 48 * 1024 * 1024,
    maxEstimatedBytes: 192 * 1024 * 1024,
  });

  function createGraphicsResourceManager(customBudgets) {
    const budgets = { ...DEFAULT_BUDGETS, ...(customBudgets || {}) };
    const resources = new Map(); // id -> record
    const owners = new Map();    // ownerId -> { state, resourceIds: Set, createdAt, updatedAt, disposers: Set }
    const cache = new Map();     // cacheKey -> resourceId (insertion-ordered for LRU)
    const contextHooks = new Set();
    const visualSnapshots = new WeakMap();
    let seq = 0;
    let totalAcquired = 0;
    let totalReleased = 0;
    let totalEvicted = 0;
    let contextLostCount = 0;

    function nowMs() {
      return Date.now();
    }

    function ensureOwner(ownerId) {
      const key = String(ownerId || 'global');
      let entry = owners.get(key);
      if (!entry) {
        entry = {
          ownerId: key,
          state: LIFECYCLE_STATES.INITIALIZE,
          resourceIds: new Set(),
          disposers: new Set(),
          createdAt: nowMs(),
          updatedAt: nowMs(),
        };
        owners.set(key, entry);
      }
      return entry;
    }

    function setOwnerState(ownerId, nextState) {
      if (!LIFECYCLE_STATES[nextState]) {
        throw new Error(`Invalid lifecycle state: ${nextState}`);
      }
      const entry = ensureOwner(ownerId);
      entry.state = nextState;
      entry.updatedAt = nowMs();
      if (nextState === LIFECYCLE_STATES.DISPOSED) {
        releaseOwner(ownerId);
      }
      return entry.state;
    }

    function getOwnerState(ownerId) {
      return owners.get(String(ownerId))?.state || LIFECYCLE_STATES.DISPOSED;
    }

    function disposeRecord(record) {
      if (!record || record.disposed) return false;
      record.disposed = true;
      record.releasedAt = nowMs();
      try {
        if (typeof record.disposeFn === 'function') {
          record.disposeFn(record.resource);
        } else if (record.resource && typeof record.resource.dispose === 'function') {
          record.resource.dispose();
        }
      } catch {
        // Defensive: never throw during resource cleanup.
      }
      record.resource = null;
      record.disposeFn = null;
      resources.delete(record.id);
      if (record.cacheKey && cache.get(record.cacheKey) === record.id) {
        cache.delete(record.cacheKey);
      }
      totalReleased++;
      return true;
    }

    function cacheBytesTotal() {
      let sum = 0;
      for (const id of cache.values()) {
        const rec = resources.get(id);
        if (rec && !rec.disposed) sum += rec.estimatedBytes;
      }
      return sum;
    }

    function evictCacheToBudget(forceAllUnreferenced) {
      let evicted = 0;
      let bytes = cacheBytesTotal();
      if (!forceAllUnreferenced && cache.size <= budgets.maxCacheEntries && bytes <= budgets.maxCacheBytes) return 0;
      for (const [cacheKey, id] of [...cache.entries()]) {
        const rec = resources.get(id);
        if (!rec || rec.disposed) {
          cache.delete(cacheKey);
          continue;
        }
        const overBudget = cache.size > budgets.maxCacheEntries || bytes > budgets.maxCacheBytes;
        if (rec.refCount === 0 && (forceAllUnreferenced || overBudget)) {
          bytes -= rec.estimatedBytes;
          cache.delete(cacheKey);
          disposeRecord(rec);
          evicted++;
          totalEvicted++;
        }
      }
      return evicted;
    }

    function acquire({
      ownerId = 'global',
      kind = 'other',
      resource = null,
      cacheKey = null,
      estimatedBytes = 0,
      disposeFn = null,
      label = '',
    } = {}) {
      const owner = ensureOwner(ownerId);
      if (owner.state === LIFECYCLE_STATES.INITIALIZE) {
        owner.state = LIFECYCLE_STATES.ACTIVE;
      }
      owner.updatedAt = nowMs();

      if (cacheKey && cache.has(cacheKey)) {
        const existingId = cache.get(cacheKey);
        const existing = resources.get(existingId);
        if (existing && !existing.disposed) {
          // Refresh LRU order
          cache.delete(cacheKey);
          cache.set(cacheKey, existingId);
          if (!existing.owners.has(owner.ownerId)) {
            existing.owners.add(owner.ownerId);
            existing.refCount++;
            owner.resourceIds.add(existing.id);
          }
          existing.lastUsedAt = nowMs();
          return existing.id;
        }
        cache.delete(cacheKey);
      }

      const id = `res-${++seq}`;
      const record = {
        id,
        kind: String(kind),
        label: String(label || kind),
        cacheKey: cacheKey || null,
        resource,
        disposeFn,
        estimatedBytes: Math.max(0, Number(estimatedBytes) || 0),
        owners: new Set([owner.ownerId]),
        refCount: 1,
        acquiredAt: nowMs(),
        lastUsedAt: nowMs(),
        releasedAt: null,
        disposed: false,
      };
      resources.set(id, record);
      owner.resourceIds.add(id);
      if (cacheKey) {
        cache.set(cacheKey, id);
      }
      totalAcquired++;
      if (cacheKey) evictCacheToBudget(false);
      return id;
    }

    function retain(resourceId, ownerId) {
      const rec = resources.get(resourceId);
      if (!rec || rec.disposed) return false;
      const owner = ensureOwner(ownerId);
      if (owner.state === LIFECYCLE_STATES.INITIALIZE) owner.state = LIFECYCLE_STATES.ACTIVE;
      if (!rec.owners.has(owner.ownerId)) {
        rec.owners.add(owner.ownerId);
        rec.refCount++;
        owner.resourceIds.add(resourceId);
      }
      rec.lastUsedAt = nowMs();
      return true;
    }

    function release(resourceId, ownerId) {
      const rec = resources.get(resourceId);
      if (!rec || rec.disposed) return false;
      const key = String(ownerId || 'global');
      if (!rec.owners.delete(key)) return false;
      rec.refCount = rec.owners.size;
      const owner = owners.get(key);
      if (owner) {
        owner.resourceIds.delete(resourceId);
        owner.updatedAt = nowMs();
        if (!owner.resourceIds.size && !owner.disposers.size) owners.delete(key);
      }
      if (rec.refCount === 0) {
        if (rec.cacheKey && cache.get(rec.cacheKey) === rec.id) {
          evictCacheToBudget(false);
          return true;
        }
        return disposeRecord(rec);
      }
      return true;
    }

    function registerDisposer(ownerId, fn) {
      if (typeof fn !== 'function') return () => {};
      const owner = ensureOwner(ownerId);
      owner.disposers.add(fn);
      return () => {
        const removed = owner.disposers.delete(fn);
        if (!owner.disposers.size && !owner.resourceIds.size && owners.get(owner.ownerId) === owner) {
          owners.delete(owner.ownerId);
        }
        return removed;
      };
    }

    function releaseOwner(ownerId) {
      const key = String(ownerId || 'global');
      const owner = owners.get(key);
      if (!owner) return 0;
      let released = 0;
      for (const fn of [...owner.disposers]) {
        try { fn(); } catch {}
      }
      owner.disposers.clear();
      for (const id of [...owner.resourceIds]) {
        if (release(id, key)) released++;
      }
      owner.resourceIds.clear();
      owner.state = LIFECYCLE_STATES.DISPOSED;
      owner.updatedAt = nowMs();
      owners.delete(key);
      return released;
    }

    function evictStaleCache(maxAgeMs = 0) {
      if (maxAgeMs <= 0) {
        return evictCacheToBudget(true);
      }
      const cutoff = nowMs() - maxAgeMs;
      let evicted = 0;
      for (const [cacheKey, id] of [...cache.entries()]) {
        const rec = resources.get(id);
        if (rec && !rec.disposed && rec.refCount === 0 && rec.lastUsedAt <= cutoff) {
          cache.delete(cacheKey);
          disposeRecord(rec);
          evicted++;
          totalEvicted++;
        }
      }
      return evicted;
    }

    function registerContextRecovery(hooks) {
      if (!hooks || typeof hooks !== 'object') return () => {};
      contextHooks.add(hooks);
      return () => contextHooks.delete(hooks);
    }

    function notifyContextLost(source = 'webgl') {
      contextLostCount++;
      evictCacheToBudget(true);
      for (const h of contextHooks) {
        try { h.onLost?.(source); } catch {}
      }
    }

    function notifyContextRestored(source = 'webgl') {
      for (const h of contextHooks) {
        try { h.onRestored?.(source); } catch {}
      }
    }

    function getTelemetry() {
      const byKind = {};
      let estimatedBytes = 0;
      let activeCount = 0;
      let cachedUnreferenced = 0;
      for (const rec of resources.values()) {
        if (rec.disposed) continue;
        byKind[rec.kind] = (byKind[rec.kind] || 0) + 1;
        estimatedBytes += rec.estimatedBytes;
        if (rec.refCount > 0) activeCount++;
        else cachedUnreferenced++;
      }
      const violations = [];
      if ((byKind.geometry || 0) > budgets.maxGeometries) violations.push(`geometries:${byKind.geometry}>${budgets.maxGeometries}`);
      if ((byKind.material || 0) > budgets.maxMaterials) violations.push(`materials:${byKind.material}>${budgets.maxMaterials}`);
      if ((byKind.texture || 0) > budgets.maxTextures) violations.push(`textures:${byKind.texture}>${budgets.maxTextures}`);
      if ((byKind.renderTarget || 0) > budgets.maxRenderTargets) violations.push(`renderTargets:${byKind.renderTarget}>${budgets.maxRenderTargets}`);
      if ((byKind.glb || 0) > budgets.maxGlbAssets) violations.push(`glb:${byKind.glb}>${budgets.maxGlbAssets}`);
      if (estimatedBytes > budgets.maxEstimatedBytes) violations.push(`bytes:${estimatedBytes}>${budgets.maxEstimatedBytes}`);

      return {
        liveResources: resources.size,
        activeResources: activeCount,
        cachedUnreferenced,
        cacheEntries: cache.size,
        liveOwners: owners.size,
        byKind,
        estimatedBytes,
        totalAcquired,
        totalReleased,
        totalEvicted,
        contextLostCount,
        budgets,
        violations,
      };
    }

    function reset() {
      for (const id of [...owners.keys()]) releaseOwner(id);
      for (const rec of [...resources.values()]) disposeRecord(rec);
      cache.clear();
      owners.clear();
      resources.clear();
    }

    // Visual overrides share the product graphics authority and are reversible.
    // Callers provide already validated semantic values from Axx.prefs.
    function applyVisualStyle(element, values = {}) {
      if (!element?.style) return false;
      let snapshot = visualSnapshots.get(element);
      if (!snapshot) {
        snapshot = { properties: new Map(), attrs: new Map() };
        visualSnapshots.set(element, snapshot);
      }
      const rememberProperty = (name) => {
        if (!snapshot.properties.has(name)) snapshot.properties.set(name, element.style.getPropertyValue(name));
      };
      const rememberAttr = (name) => {
        if (!snapshot.attrs.has(name)) snapshot.attrs.set(name, element.hasAttribute(name) ? element.getAttribute(name) : null);
      };
      const bounded = (v, min, max) => Number.isFinite(Number(v)) ? Math.max(min, Math.min(max, Number(v))) : null;
      const mappings = [
        ['radius', '--axx-personal-radius', 4, 48, 'px'],
        ['size', '--axx-personal-size', 28, 160, 'px'],
        ['width', '--axx-personal-width', 260, 900, 'px'],
        ['height', '--axx-personal-height', 300, 900, 'px'],
        ['offsetX', '--axx-personal-x', -120, 120, 'px'],
        ['offsetY', '--axx-personal-y', -120, 120, 'px'],
        ['fontSize', '--axx-personal-font-size', 8, 40, 'px'],
        ['light', '--axx-personal-light', 0, 100, ''],
        ['motion', '--axx-personal-motion', 0, 1200, 'ms'],
      ];
      rememberAttr('data-axx-overrides');
      const overrides = new Set((element.getAttribute('data-axx-overrides') || '').split(' ').filter(Boolean));
      for (const key of ['shape','material','opacity','color','accent','fontFamily', ...mappings.map(([name]) => name)]) {
        if (values[key] != null) overrides.add(key);
      }
      element.setAttribute('data-axx-overrides', [...overrides].join(' '));
      rememberAttr('data-axx-customized');
      element.setAttribute('data-axx-customized', 'true');
      for (const [key, property, min, max, unit] of mappings) {
        if (!(key in values)) continue;
        rememberProperty(property);
        const raw = values[key];
        const n = bounded(key === 'motion' ? (globalThis.Axx?.motionStudio?.PRESETS?.[raw]?.duration ?? raw) : raw, min, max);
        if (n === null) element.style.removeProperty(property);
        else element.style.setProperty(property, `${key === 'opacity' ? n / 100 : key === 'light' ? n / 100 * 0.34 : n}${unit}`);
      }
      if ('opacity' in values) {
        rememberProperty('--axx-personal-opacity');
        const rawOpacity = Number(values.opacity);
        const opacity = bounded(rawOpacity > 1 ? rawOpacity / 100 : rawOpacity, 0.35, 1);
        if (opacity === null) element.style.removeProperty('--axx-personal-opacity');
        else element.style.setProperty('--axx-personal-opacity', String(opacity));
      }
      if ('color' in values) {
        rememberProperty('--axx-personal-color');
        if (/^#[0-9a-f]{6}$/i.test(String(values.color))) element.style.setProperty('--axx-personal-color', values.color);
        else element.style.removeProperty('--axx-personal-color');
      }
      if ('accent' in values) {
        rememberProperty('--axx-personal-accent');
        if (/^#[0-9a-f]{6}$/i.test(String(values.accent))) element.style.setProperty('--axx-personal-accent', values.accent);
        else element.style.removeProperty('--axx-personal-accent');
      }
      if ('fontFamily' in values) {
        rememberProperty('--axx-personal-font-family');
        const fonts = { system: '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif', rounded: '"Trebuchet MS", "Segoe UI", sans-serif', serif: 'Georgia, serif' };
        if (fonts[values.fontFamily]) element.style.setProperty('--axx-personal-font-family', fonts[values.fontFamily]);
        else element.style.removeProperty('--axx-personal-font-family');
      }
      if ('material' in values) {
        rememberAttr('data-axx-personal-material');
        if (/^(solid|frosted|smoked-glass|optical-glass|obsidian|metallic|titanium|matte|crystal|outline|transparent)$/.test(String(values.material))) element.setAttribute('data-axx-personal-material', values.material);
        else element.removeAttribute('data-axx-personal-material');
      }
      if ('shape' in values) {
        rememberAttr('data-shape');
        if (/^(circle|squircle|hexagon|capsule|organic)$/.test(String(values.shape))) element.setAttribute('data-shape', values.shape);
        else element.removeAttribute('data-shape');
      }
      return true;
    }

    function clearVisualStyle(element) {
      const snapshot = visualSnapshots.get(element);
      if (!snapshot) return false;
      for (const [name, value] of snapshot.properties) {
        if (value) element.style.setProperty(name, value);
        else element.style.removeProperty(name);
      }
      for (const [name, value] of snapshot.attrs) {
        if (value === null) element.removeAttribute(name);
        else element.setAttribute(name, value);
      }
      visualSnapshots.delete(element);
      return true;
    }

    return {
      STATES: LIFECYCLE_STATES,
      acquire,
      retain,
      release,
      registerDisposer,
      releaseOwner,
      setOwnerState,
      getOwnerState,
      evictStaleCache,
      registerContextRecovery,
      notifyContextLost,
      notifyContextRestored,
      getTelemetry,
      applyVisualStyle,
      clearVisualStyle,
      reset,
    };
  }

  const singleton = createGraphicsResourceManager();
  singleton.createManager = createGraphicsResourceManager;
  return singleton;
});
