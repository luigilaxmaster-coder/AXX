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
      for (const [cacheKey, id] of [...cache.entries()]) {
        const rec = resources.get(id);
        if (!rec || rec.disposed) {
          cache.delete(cacheKey);
          continue;
        }
        const overBudget = cache.size > budgets.maxCacheEntries || cacheBytesTotal() > budgets.maxCacheBytes;
        if (rec.refCount === 0 && (forceAllUnreferenced || overBudget)) {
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
      evictCacheToBudget(false);
      return id;
    }

    function retain(resourceId, ownerId) {
      const rec = resources.get(resourceId);
      if (!rec || rec.disposed) return false;
      const owner = ensureOwner(ownerId);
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
      if (rec.owners.has(key)) {
        rec.owners.delete(key);
        rec.refCount = Math.max(0, rec.refCount - 1);
      }
      const owner = owners.get(key);
      if (owner) {
        owner.resourceIds.delete(resourceId);
        owner.updatedAt = nowMs();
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
      return () => owner.disposers.delete(fn);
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
      reset,
    };
  }

  const singleton = createGraphicsResourceManager();
  singleton.createManager = createGraphicsResourceManager;
  return singleton;
});
