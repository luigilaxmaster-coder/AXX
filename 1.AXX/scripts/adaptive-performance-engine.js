/* AXX Adaptive Performance Engine 2.0 (`Axx.performance`) — Incremento 09
 * Adapts render cadence, pixel ratio cap, and background telemetry across
 * ACTIVE, AMBIENT, IDLE, BACKGROUND, and RECOVERY profiles with hysteresis,
 * native window/overlay effective visibility (not just document.hidden),
 * visual guidance protection, scene complexity awareness, and zero visual
 * degradation of Optical Glass, tentacles, or 3D quality.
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
    const downgradeHysteresisMs = Number(opts.downgradeHysteresisMs ?? 1500);
    const nowFn = typeof opts.now === 'function' ? opts.now : () => (typeof performance !== 'undefined' ? performance.now() : Date.now());
    const hiddenFn = typeof opts.isHidden === 'function' ? opts.isHidden : () => (typeof document !== 'undefined' ? Boolean(document.hidden) : false);

    let lastInteraction = nowFn();
    let lastTransitionAt = nowFn();
    let surfaceHidden = false;
    let nativeWindowVisible = true;
    let guidanceOverlayActive = false;
    let sceneComplexity = 'normal'; // 'low' | 'normal' | 'high'
    let interactionLatencyMs = 0;
    const activeMotionLocks = new Set();
    let currentProfile = PROFILES.ACTIVE;
    let recoveryActive = false;
    let recoveryCount = 0;
    let transitionsCount = 0;
    const listeners = new Set();
    const managedIntervals = new Map();

    const RANK = { BACKGROUND: 0, IDLE: 1, RECOVERY: 2, AMBIENT: 3, ACTIVE: 4 };

    function setProfile(next, forceImmediate = false) {
      if (currentProfile.name === next.name) return currentProfile;
      const now = nowFn();
      const isDowngrade = RANK[next.name] < RANK[currentProfile.name];
      // Hysteresis prevents rapid oscillation when stepping down, while upgrades to ACTIVE/BACKGROUND are immediate.
      if (isDowngrade && !forceImmediate && next.name !== 'BACKGROUND' && (now - lastTransitionAt) < downgradeHysteresisMs) {
        return currentProfile;
      }
      const prev = currentProfile;
      currentProfile = next;
      lastTransitionAt = now;
      transitionsCount++;
      for (const fn of listeners) {
        try { fn(currentProfile, prev); } catch {}
      }
      return currentProfile;
    }

    function isEffectivelyHidden() {
      // Never suspend a surface providing active visual guidance (e.g., Magic Pen live overlay).
      if (guidanceOverlayActive) return false;
      return Boolean(hiddenFn() || surfaceHidden || !nativeWindowVisible);
    }

    function markInteraction(reason = 'input', latencyMs = null) {
      lastInteraction = nowFn();
      if (Number.isFinite(latencyMs) && latencyMs >= 0) {
        interactionLatencyMs = Math.round(latencyMs * 10) / 10;
      }
      if (!isEffectivelyHidden()) {
        evaluate(true);
      }
      return reason;
    }

    function setSurfaceHidden(hidden) {
      surfaceHidden = Boolean(hidden);
      evaluate(true);
    }

    function setNativeWindowVisible(visible) {
      nativeWindowVisible = Boolean(visible);
      evaluate(true);
    }

    function setGuidanceOverlayActive(active) {
      guidanceOverlayActive = Boolean(active);
      evaluate(true);
    }

    function setSceneComplexity(level) {
      if (['low', 'normal', 'high'].includes(level)) {
        sceneComplexity = level;
      }
    }

    function setMotionLock(key, active) {
      if (active) activeMotionLocks.add(String(key));
      else activeMotionLocks.delete(String(key));
      evaluate(true);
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

    function evaluate(forceImmediate = false) {
      if (isEffectivelyHidden()) {
        return setProfile(PROFILES.BACKGROUND, true);
      }
      if (checkMemoryPressure()) {
        return setProfile(PROFILES.RECOVERY, true);
      }
      const elapsed = Math.max(0, nowFn() - lastInteraction);
      if (elapsed < activeWindowMs || activeMotionLocks.size > 0 || guidanceOverlayActive) {
        return setProfile(PROFILES.ACTIVE, true);
      }
      if (elapsed < idleWindowMs) {
        return setProfile(PROFILES.AMBIENT, forceImmediate);
      }
      return setProfile(PROFILES.IDLE, forceImmediate);
    }

    function getTargetFps(quality = 'balanced', isInteractingOverride = false) {
      const profile = evaluate();
      if (profile.pauseRender) return 0;
      if (isInteractingOverride && profile.name !== 'RECOVERY') {
        return quality === 'eco' ? PROFILES.ACTIVE.ecoFps : PROFILES.ACTIVE.targetFps;
      }
      let fps = quality === 'eco' ? profile.ecoFps : profile.targetFps;
      if (sceneComplexity === 'high' && profile.name === 'AMBIENT') {
        fps = Math.min(fps, 24);
      }
      return fps;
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
        version: '2.0',
        profile: profile.name,
        targetFps: profile.targetFps,
        pixelRatioCap: profile.pixelRatioCap,
        telemetryMultiplier: profile.telemetryMultiplier,
        pauseRender: profile.pauseRender,
        nativeWindowVisible,
        guidanceOverlayActive,
        sceneComplexity,
        interactionLatencyMs,
        recoveryCount,
        transitionsCount,
        activeMotionLocks: [...activeMotionLocks],
        managedIntervals: managedIntervals.size,
      };
    }

    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', () => evaluate(true));
    }

    return {
      PROFILES,
      markInteraction,
      setSurfaceHidden,
      setNativeWindowVisible,
      setGuidanceOverlayActive,
      setSceneComplexity,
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
