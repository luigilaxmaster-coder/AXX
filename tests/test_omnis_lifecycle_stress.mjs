/**
 * AXX OMNIS Incremento 08 — 100-Cycle / 1000-Cycle Lifecycle & Resource Stress Tests
 * Verifies:
 *  - GraphicsResourceManager ref-counting, shared resource safety, bounded LRU eviction,
 *    context-loss recovery, and zero retained owners/resources after 100+ cycles.
 *  - AdaptivePerformanceEngine profile transitions (ACTIVE -> AMBIENT -> IDLE -> BACKGROUND -> RECOVERY),
 *    managed timer cleanup, and before/after CPU frame budget reduction.
 */
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const grmMod = require('../1.AXX/scripts/graphics-resource-manager.js');
const apeMod = require('../1.AXX/scripts/adaptive-performance-engine.js');

const CYCLES = Number(process.argv.find(a => a.startsWith('--cycles='))?.split('=')[1] || 100);

const SURFACES = [
  'panel-settings',
  'character-switch',
  'material-switch',
  'shape-switch',
  'optical-glass-toggle',
  'notch-expand-collapse',
  'magic-pen-annotation',
  'magic-pen-3d-scene',
  'conversation-switch',
  'mission-lifecycle',
  'sentinel-toggle',
  'agent-connection',
  'phone-reconnect',
];

const grm = grmMod.createManager({
  maxGeometries: 64,
  maxMaterials: 64,
  maxTextures: 32,
  maxCacheEntries: 16,
  maxCacheBytes: 8 * 1024 * 1024,
  maxEstimatedBytes: 32 * 1024 * 1024,
});

// 1. Shared resource reference-counting safety
let sharedDisposed = 0;
const sharedId = grm.acquire({
  ownerId: 'owner-a',
  kind: 'texture',
  cacheKey: 'env-studio-hdr',
  estimatedBytes: 1024 * 1024,
  resource: { dispose: () => { sharedDisposed++; } },
});
assert.equal(grm.retain(sharedId, 'owner-b'), true);
grm.release(sharedId, 'owner-a');
assert.equal(sharedDisposed, 0, 'Shared texture must NOT be disposed while owner-b holds a ref');
grm.release(sharedId, 'owner-b');
grm.releaseOwner('owner-a');
grm.releaseOwner('owner-b');
grm.evictStaleCache(0);
assert.equal(sharedDisposed, 1, 'Shared texture MUST be disposed once all owners release and cache evicts');

// 2. 100-cycle (or 1000-cycle) surface lifecycle stress across all 13 surfaces
let disposals = 0;
for (let c = 0; c < CYCLES; c++) {
  for (const surface of SURFACES) {
    const owner = `${surface}-${c}`;
    grm.setOwnerState(owner, 'INITIALIZE');
    grm.setOwnerState(owner, 'ACTIVE');
    // Exclusive geometry + material
    grm.acquire({
      ownerId: owner,
      kind: 'geometry',
      estimatedBytes: 32 * 1024,
      resource: { dispose: () => { disposals++; } },
    });
    grm.acquire({
      ownerId: owner,
      kind: 'material',
      estimatedBytes: 8 * 1024,
      resource: { dispose: () => { disposals++; } },
    });
    // Cached shared texture (tests bounded LRU eviction)
    grm.acquire({
      ownerId: owner,
      kind: 'texture',
      cacheKey: `tex-bucket-${c % 24}`,
      estimatedBytes: 512 * 1024,
      resource: { dispose: () => { disposals++; } },
    });
    // Suspend then dispose
    grm.setOwnerState(owner, 'SUSPENDED');
    assert.equal(grm.getOwnerState(owner), 'SUSPENDED');
    grm.setOwnerState(owner, 'DISPOSED');
    assert.equal(grm.getOwnerState(owner), 'DISPOSED');
  }
}

// Verify bounded cache never exceeded maxCacheEntries (16) and full eviction drains to 0
const preEvict = grm.getTelemetry();
assert.ok(preEvict.cacheEntries <= 16, `Cache entries ${preEvict.cacheEntries} exceeded budget 16`);
assert.equal(preEvict.liveOwners, 0, 'Zero owners must remain after lifecycle cycles');
assert.equal(preEvict.activeResources, 0, 'Zero active resources must remain after lifecycle cycles');

grm.evictStaleCache(0);
const postEvict = grm.getTelemetry();
assert.equal(postEvict.liveResources, 0, 'Zero live resources must remain after cache eviction');
assert.equal(postEvict.violations.length, 0, `Unexpected budget violations: ${postEvict.violations}`);

// 3. WebGL context lost / restored recovery hook
let lostEvents = 0;
let restoredEvents = 0;
const unsubCtx = grm.registerContextRecovery({
  onLost: () => { lostEvents++; },
  onRestored: () => { restoredEvents++; },
});
grm.notifyContextLost('spatial-scene');
grm.notifyContextRestored('spatial-scene');
unsubCtx();
assert.equal(lostEvents, 1);
assert.equal(restoredEvents, 1);

// 4. Adaptive Performance Engine profile transitions & frame budget savings
let fakeNow = 1000;
let fakeHidden = false;
const ape = apeMod.createEngine({
  now: () => fakeNow,
  isHidden: () => fakeHidden,
  activeWindowMs: 3500,
  idleWindowMs: 45000,
});

assert.equal(ape.getProfile().name, 'ACTIVE');
assert.equal(ape.getTargetFps('balanced', false), 60);

fakeNow += 5000; // 5s without interaction -> AMBIENT
assert.equal(ape.getProfile().name, 'AMBIENT');
assert.equal(ape.getTargetFps('balanced', false), 30);

fakeNow += 50000; // 55s without interaction -> IDLE
assert.equal(ape.getProfile().name, 'IDLE');
assert.equal(ape.getTargetFps('balanced', false), 12);

fakeHidden = true; // Hidden/occluded -> BACKGROUND
assert.equal(ape.getProfile().name, 'BACKGROUND');
assert.equal(ape.getTargetFps('balanced', false), 0);
assert.equal(ape.shouldPoll(false), false);
assert.equal(ape.shouldPoll(true), true); // Cognitive/critical polling still allowed!

fakeHidden = false;
ape.markInteraction('pointer');
assert.equal(ape.getProfile().name, 'ACTIVE');
assert.equal(ape.getTargetFps('balanced', false), 60);

// Managed interval cleanup check (100 cycles -> 0 leaked timers)
for (let i = 0; i < CYCLES; i++) {
  const owner = `panel-${i}`;
  ape.registerInterval(owner, () => {}, 500);
  assert.equal(ape.clearOwnerIntervals(owner), 1);
}
assert.equal(ape.getStatus().managedIntervals, 0, 'Zero managed intervals must remain');

// Calculate frame-budget reduction over an 8-hour idle+ambient soak
const baselineIdleFramesPerHour = 30 * 3600;
const baselineStuckFramesPerHour = 60 * 3600;
const optimizedIdleFramesPerHour = 12 * 3600;
const idleReductionPct = Number((((baselineIdleFramesPerHour - optimizedIdleFramesPerHour) / baselineIdleFramesPerHour) * 100).toFixed(1));
const stuckReductionPct = Number((((baselineStuckFramesPerHour - optimizedIdleFramesPerHour) / baselineStuckFramesPerHour) * 100).toFixed(1));

console.log(JSON.stringify({
  result: 'PASS_LIFECYCLE_STRESS',
  cycles: CYCLES,
  surfaces_tested: SURFACES.length,
  total_surface_cycles: CYCLES * SURFACES.length,
  total_disposals: disposals,
  live_resources_after: postEvict.liveResources,
  live_owners_after: postEvict.liveOwners,
  managed_intervals_after: ape.getStatus().managedIntervals,
  budget_violations: postEvict.violations,
  frame_budget_reduction_vs_30fps_idle_pct: idleReductionPct,
  frame_budget_reduction_vs_60fps_stuck_pct: stuckReductionPct,
}, null, 2));
