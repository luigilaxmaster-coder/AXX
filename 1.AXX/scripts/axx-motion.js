/* AXX motion authority — F3.
 * Physical, interruptible, reversible motion with zero idle timers/loops.
 * Durations/easing come from tokens.css; reduced motion lands on the final state.
 */
(function (root, factory) {
  const api = factory(root);
  const Axx = root.Axx || (root.Axx = {});
  Axx.motion = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : window, function (root) {
  'use strict';

  const Axx = root.Axx || (root.Axx = {});
  const active = new WeakMap();
  const live = new Set();
  const mq = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
  let forcedReduced = false;

  function reduced() {
    if (forcedReduced) return true;
    if (root.Axx?.performance?.getStatus?.()?.motionLock) return true;
    return Boolean(mq?.matches);
  }
  function token(name, fallback) {
    if (typeof getComputedStyle !== 'function') return fallback;
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }
  function ms(name, fallback) {
    const v = token(name, fallback);
    if (v.endsWith('ms')) return parseFloat(v);
    if (v.endsWith('s')) return parseFloat(v) * 1000;
    return parseFloat(v) || parseFloat(fallback);
  }

  const KEYFRAMES = {
    press: [{ transform: 'scale(1)' }, { transform: 'scale(.955)', offset: .45 }, { transform: 'scale(1)' }],
    enter: [{ opacity: 0, transform: 'translateY(8px) scale(.985)' }, { opacity: 1, transform: 'none' }],
    exit: [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-6px) scale(.99)' }],
    layout: [{ transform: 'translate(var(--axx-layout-dx,0), var(--axx-layout-dy,0))' }, { transform: 'none' }],
    attention: [{ transform: 'scale(1)' }, { transform: 'scale(1.035)', offset: .35 }, { transform: 'scale(1)' }],
    celebrate: [{ transform: 'scale(1) rotate(0deg)' }, { transform: 'scale(1.06) rotate(-1.5deg)', offset: .35 }, { transform: 'scale(1) rotate(0deg)' }],
    orbit: [{ transform: 'rotate(0deg)' }, { transform: 'rotate(360deg)' }],
    disperse: [{ opacity: 1, transform: 'translate(0,0)' }, { opacity: 0, transform: 'translate(var(--axx-disperse-x,14px), var(--axx-disperse-y,-8px))' }],
    contract: [{ opacity: 0, transform: 'scale(1.08)' }, { opacity: 1, transform: 'scale(1)' }],
    reveal: [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }],
  };

  function play(element, kind, options = {}) {
    if (!element || !element.animate) return { cancel() {}, reverse() {}, finished: Promise.resolve() };
    const prev = active.get(element);
    if (prev) prev.cancel();
    const frames = KEYFRAMES[kind] || KEYFRAMES.enter;
    const duration = Number.isFinite(options.duration) ? options.duration
      : ms(kind === 'press' || kind === 'attention' ? '--axx-dur-fast' : '--axx-dur-base', 260);
    const easing = options.easing || token(kind === 'press' ? '--axx-ease-spring' : '--axx-ease-out', 'cubic-bezier(.22,1,.36,1)');
    if (reduced() && !options.force) {
      const a = element.animate(frames[frames.length - 1], { duration: 0, fill: 'forwards' });
      a.finish();
      return { cancel: () => a.cancel(), reverse() {}, finished: a.finished };
    }
    const animation = element.animate(frames, {
      duration,
      easing,
      delay: options.delay || 0,
      iterations: 1,
      fill: options.fill || 'none',
      direction: 'normal',
      composite: 'replace',
    });
    active.set(element, animation);
    live.add(animation);
    animation.finished.then(() => { if (active.get(element) === animation) active.delete(element); live.delete(animation); }).catch(() => { live.delete(animation); });
    return {
      animation,
      cancel: () => animation.cancel(),
      reverse: () => { animation.playbackRate = -1; animation.play(); },
      finished: animation.finished,
    };
  }

  const api = {
    play,
    press: (el, o) => play(el, 'press', o),
    enter: (el, o) => play(el, 'enter', o),
    exit: (el, o) => play(el, 'exit', o),
    layout: (el, o) => play(el, 'layout', o),
    attention: (el, o) => play(el, 'attention', o),
    celebrate: (el, o) => play(el, 'celebrate', o),
    orbit: (el, o) => play(el, 'orbit', { ...o, iterations: Infinity }),
    disperse: (el, o) => play(el, 'disperse', o),
    contract: (el, o) => play(el, 'contract', o),
    reveal: (el, o) => play(el, 'reveal', o),
    stagger(nodes, kind, step = 28, options = {}) {
      return [...nodes].map((n, i) => play(n, kind, { ...options, delay: (options.delay || 0) + i * step }));
    },
    stop(element) { const a = active.get(element); if (a) { a.cancel(); live.delete(a); } active.delete(element); },
    setReducedMotion(value) { forcedReduced = Boolean(value); },
    getReducedMotion: reduced,
    getActiveCount() { return live.size; }, // diagnostic only
  };
  return api;
});
