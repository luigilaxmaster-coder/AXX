/* AXX Adaptive Performance Engine (`Axx.performance`) — Incremento 08
 * Dynamically adapts render cadence, pixel ratio cap, and background telemetry
 * across ACTIVE, AMBIENT, BACKGROUND, IDLE, and RECOVERY profiles without
 * degrading Optical Glass, tentacles, 3D visual quality, or cognitive services.
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  const Axx = root.Axx || (root.Axx = {});
  Axx.performance = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const PROFILES = Object.freeze({
    ACTIVE: Object.freeze({
      name: 'ACTIVE',
      targetFps: 60,
      ecoFps: 30,
      pixelRatioCap: 1.5,
      telemetryMultiplier: 1,
      pauseRender: false,
      allowParticles: true,
      allowPostProcessing: true,
    }),
    AMBIENT: Object.freeze({
      name: 'AMBIENT',
      targetFps: 30,
      ecoFps: 20,
      pixelRatioCap: 1.35,
      telemetryMultiplier: 1.5,
      pauseRender: false,
      allowParticles: true,
      allowPostProcessing: true,
    }),
    IDLE: Object.freeze({
      name: 'IDLE',
      targetFps: 12,
      ecoFps: 10,
      pixelRatioCap: 1.25,
      telemetryMultiplier: 3,
      pauseRender: false,
      allowParticles: true,
      allowPostProcessing: true,
    }),
    BACKGROUND: Object.freeze({
      name: 'BACKGROUND',
      targetFps: 0,
      ecoFps: 0,
      pixelRatioCap: 1.0,
      telemetryMultiplier: 4,
      pauseRender: true,
      allowParticles: false,
      allowPostProcessing: false,
    }),
    RECOVERY: Object.freeze({
      name: 'RECOVERY',
      targetFps: 15,
      ecoFps: 12,
      pixelRatioCap: 1.15,
      telemetryMultiplier: 3,
      pauseRender: false,
      allowParticles: true,
      allowPostProcessing: true,
    }),
  });

  function createAdaptivePerformanceEngine(options) {
    const opts = options || {};
    const activeWindowMs = Number(opts.activeWindowMs) || 3500;
    const idleWindowMs = Number(opts.idleWindowMs) || 45000;
    const recoveryHeapMb = Number(opts.recoveryHeapMb) || 380;
    const nowFn = typeof opts.now === 'function' ? opts.now : () => (typeof performance !== 'undefined' ? performance.now() : Date.now());
    const hiddenFn = typeof opts.isHidden === 'function' ? opts.isHidden : () => (typeof document !== 'undefined' ? Boolean(document.hidden) : false);

    let lastInteraction = nowFn();
    let surfaceHidden = false;
    let activeMotionLocks = new Set();
    let currentProfile = PROFILES.ACTIVE;
    let recoveryActive = false;
    let recoveryCount = 0;
    const listeners = new Set();
    const managedIntervals = new Map(); // id -> { handle, ownerId, paused }

    function setProfile(next) {
      if (currentProfile.name === next.name) return currentProfile;
      const prev = currentProfile;
      currentProfile = next;
      for (const fn of listeners) {
        try { fn(currentProfile, prev); } catch {}
      }
      return currentProfile;
    }

    function markInteraction(reason = 'input') {
      lastInteraction = nowFn();
      if (!hiddenFn() && !surfaceHidden) {
        evaluate();
      }
      return reason;
    }

    function setSurfaceHidden(hidden) {
      surfaceHidden = Boolean(hidden);
      evaluate();
    }

    function setMotionLock(key, active) {
      if (active) activeMotionLocks.add(String(key));
      else activeMotionLocks.delete(String(key));
      evaluate();
    }

    function checkMemoryPressure() {
      let pressured = false;
      try {
        const mem = typeof performance !== 'undefined' ? performance.memory : null;
        if (mem && Number.isFinite(mem.usedJSHeapSize)) {
          const usedMb = mem.usedJSHeapSize / (1024 * 1024);
          if (usedMb >= recoveryHeapMb) pressured = true;
        }
      } catch {}
      const gfx = root.Axx?.graphics;
      if (gfx) {
        const telemetry = gfx.getTelemetry();
        if (telemetry.violations && telemetry.violations.length > 0) {
          pressured = true;
        }
      }
      if (pressured && !recoveryActive) {
        recoveryActive = true;
        recoveryCount++;
        try { root.Axx?.graphics?.evictStaleCache?.(0); } catch {}
      } else if (!pressured && recoveryActive) {
        recoveryActive = false;
      }
      return recoveryActive;
    }

    function evaluate() {
      if (hiddenFn() || surfaceHidden) {
        return setProfile(PROFILES.BACKGROUND);
      }
      if (checkMemoryPressure()) {
        return setProfile(PROFILES.RECOVERY);
      }
      const elapsed = Math.max(0, nowFn() - lastInteraction);
      if (elapsed < activeWindowMs || activeMotionLocks.size > 0) {
        return setProfile(PROFILES.ACTIVE);
      }
      if (elapsed < idleWindowMs) {
        return setProfile(PROFILES.AMBIENT);
      }
      return setProfile(PROFILES.IDLE);
    }

    function getTargetFps(quality = 'balanced', isInteractingOverride = false) {
      const profile = evaluate();
      if (profile.pauseRender) return 0;
      if (isInteractingOverride && profile.name !== 'RECOVERY') {
        return quality === 'eco' ? PROFILES.ACTIVE.ecoFps : PROFILES.ACTIVE.targetFps;
      }
      return quality === 'eco' ? profile.ecoFps : profile.targetFps;
    }

    function shouldPoll(allowWhenHidden = false) {
      const profile = evaluate();
      if (profile.pauseRender && !allowWhenHidden) return false;
      return true;
    }

    function registerInterval(ownerId, fn, intervalMs, { runWhenHidden = false } = {}) {
      const id = `int-${ownerId}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const handle = setInterval(() => {
        if (!runWhenHidden && !shouldPoll(false)) return;
        try { fn(); } catch {}
      }, Math.max(50, Number(intervalMs) || 1000));
      managedIntervals.set(id, { handle, ownerId: String(ownerId || 'global') });
      return id;
    }

    function clearManagedInterval(id) {
      const rec = managedIntervals.get(id);
      if (!rec) return false;
      clearInterval(rec.handle);
      managedIntervals.delete(id);
      return true;
    }

    function clearOwnerIntervals(ownerId) {
      const key = String(ownerId || 'global');
      let cleared = 0;
      for (const [id, rec] of [...managedIntervals.entries()]) {
        if (rec.ownerId === key) {
          clearInterval(rec.handle);
          managedIntervals.delete(id);
          cleared++;
        }
      }
      return cleared;
    }

    function subscribe(fn) {
      if (typeof fn !== 'function') return () => {};
      listeners.add(fn);
      return () => listeners.delete(fn);
    }

    function getStatus() {
      const profile = evaluate();
      return {
        profile: profile.name,
        targetFps: profile.targetFps,
        pixelRatioCap: profile.pixelRatioCap,
        telemetryMultiplier: profile.telemetryMultiplier,
        pauseRender: profile.pauseRender,
        recoveryCount,
        activeMotionLocks: [...activeMotionLocks],
        managedIntervals: managedIntervals.size,
      };
    }

    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', () => evaluate());
    }

    return {
      PROFILES,
      markInteraction,
      setSurfaceHidden,
      setMotionLock,
      evaluate,
      getProfile: () => evaluate(),
      getTargetFps,
      shouldPoll,
      registerInterval,
      clearManagedInterval,
      clearOwnerIntervals,
      subscribe,
      getStatus,
    };
  }

  const singleton = createAdaptivePerformanceEngine();
  singleton.createEngine = createAdaptivePerformanceEngine;
  return singleton;
});
