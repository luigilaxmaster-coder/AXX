/* Desktop-only presentation. Keep speech in the current session, persist appearance only. */
(function (Axx) {
  'use strict';
  if (!Axx || Axx.liveCaptions) return;
  const KEY = 'axx.live.captions.v1';
  const positions = { bottom: 'Abajo', middle: 'Centro', top: 'Bajo el popup',
    left: 'Abajo a la izquierda', right: 'Abajo a la derecha' };
  const defaults = { enabled: true, position: 'bottom', color: '#9de7d9', size: 21 };
  function normalize(value) {
    return {
      enabled: value?.enabled !== false,
      position: Object.hasOwn(positions, value?.position) ? value.position : defaults.position,
      color: /^#[a-f0-9]{6}$/i.test(value?.color) ? value.color : defaults.color,
      size: [17, 21, 26].includes(value?.size) ? value.size : defaults.size
    };
  }
  let prefs = defaults;
  try { prefs = normalize(JSON.parse(localStorage.getItem(KEY))); } catch {}
  let host, user, answer, timer, serial = 0;
  const native = new Map();
  function apply() {
    if (!host) return;
    host.dataset.position = prefs.position;
    host.style.setProperty('--caption-size', prefs.size + 'px');
    host.style.setProperty('--caption-color', prefs.color);
    // Choose a contrasting backdrop without changing the owner's selected hue.
    const [r, g, b] = prefs.color.slice(1).match(/../g).map(x => {
      const v = parseInt(x, 16) / 255;
      return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
    });
    const backdrop = .2126*r + .7152*g + .0722*b > .179 ? '#030508f5' : '#fffffff7';
    host.style.setProperty('--caption-bg', backdrop);
    document.getElementById('ffl-caption-preview')?.style.setProperty('--caption-bg', backdrop);
    if (!prefs.enabled) host.hidden = true;
  }
  function mount(panel) {
    host = document.createElement('section');
    host.id = 'ffl-captions';
    host.hidden = true;
    host.setAttribute('aria-label', 'Subtítulos de AXX LIVE');
    user = panel.querySelector('#ffl-transcript');
    answer = panel.querySelector('#ffl-answer');
    answer.setAttribute('aria-live', 'polite');
    host.append(user, answer);
    document.body.append(host);
    const measure = () => {
      const surface = panel.hidden ? document.getElementById('freefall-live-chip') : panel;
      host.style.setProperty('--caption-top', Math.max(12, surface.getBoundingClientRect().bottom + 16) + 'px');
    };
    const observer = new ResizeObserver(measure);
    observer.observe(panel);
    observer.observe(document.getElementById('freefall-live-chip'));
    window.addEventListener('resize', measure);
    apply();
  }
  function reveal(node) {
    if (!prefs.enabled || !Axx.freefallLive?.active) return;
    host.hidden = false;
    node.scrollTop = node.scrollHeight;
    clearTimeout(timer);
    timer = setTimeout(function expire() {
      if (Axx.freefallLive?.active && Axx.freefallLive.state === 'speaking') {
        timer = setTimeout(expire, 2000);
      } else host.hidden = true;
    }, 12000);
  }
  function begin() {
    serial++;
    clearTimeout(timer);
    native.clear();
    if (!host) return;
    host.hidden = answer.hidden = true;
    answer.textContent = '';
    user.hidden = true;
  }
  function owner() {
    if (!user?.textContent.trim()) return;
    user.hidden = false;
    reveal(user);
  }
  function reply(value, turn = serial) {
    if (!host || turn !== serial || !Axx.freefallLive?.active || !prefs.enabled) return;
    const text = String(value || '').trim();
    if (!text || answer.textContent === text && !host.hidden) return;
    answer.textContent = text.slice(-6000);
    answer.hidden = false;
    reveal(answer);
  }
  function delta(event) {
    const id = event.transcript_id || 'default';
    const parts = native.get(id) || '';
    const text = (parts + (event.text || '')).slice(-4000);
    if (native.size >= 4 && !native.has(id)) native.delete(native.keys().next().value);
    if (!event.interim) native.set(id, text);
    return text;
  }
  function save(value) {
    prefs = normalize(value);
    apply();
    try { localStorage.setItem(KEY, JSON.stringify(prefs)); return true; } catch { return false; }
  }
  Axx.liveCaptions = { mount, begin, owner, reply, delta, save, positions, defaults,
    get turn() { return serial; }, get prefs() { return { ...prefs }; } };
})(window.Axx);
