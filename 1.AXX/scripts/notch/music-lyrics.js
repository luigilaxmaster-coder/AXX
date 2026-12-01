/* One lyrics surface for native and local playback. No audio upload or background lookup. */
(function (A) {
  'use strict';
  const KEY = 'axx.notch.lyrics.v1';
  let prefs = { enabled: true, expanded: false, offset: 0 };
  try { const p = JSON.parse(localStorage.getItem(KEY) || '{}'); prefs = { enabled: p.enabled !== false, expanded: p.expanded === true, offset: Number.isFinite(p.offset) ? Math.max(-5, Math.min(5, p.offset)) : 0 }; } catch {}
  const el = (tag, cls, text) => { const n = document.createElement(tag); n.className = cls || ''; if (text !== undefined) n.textContent = text; return n; };
  const root = el('section', 'notch-lyrics'); root.setAttribute('aria-label', 'Letra de la canción');
  const head = el('div', 'notch-row-between'), badge = el('span', 'notch-eyebrow', 'LETRA'), expand = el('button', 'notch-mode-link', 'Ampliar'); expand.type = 'button';
  expand.setAttribute('aria-label', 'Ampliar letra'); head.append(badge, expand);
  const message = el('p', 'notch-muted'); message.setAttribute('role', 'status');
  const viewport = el('div', 'notch-lyrics-viewport'); viewport.setAttribute('tabindex', '0'); viewport.setAttribute('aria-label', 'Letra desplazable');
  const linesHost = el('div', 'notch-lyrics-lines'); viewport.append(linesHost);
  const follow = el('button', 'notch-mode-link', 'Volver a la línea actual'); follow.type = 'button'; follow.hidden = true;
  const settings = el('details', 'notch-lyrics-settings'); settings.append(el('summary', '', 'Opciones de letra'));
  const enableLabel = el('label', 'notch-row-between', 'Buscar letras automáticamente'), enable = el('input'); enable.type = 'checkbox'; enable.checked = prefs.enabled; enableLabel.append(enable);
  const disclosure = el('p', 'notch-muted', 'LRCLIB recibe título, artista, álbum y duración cuando esta vista está abierta. No se envía audio ni tu cuenta.');
  const offsetLabel = el('label', 'notch-widget-field', 'Ajustar sincronización'), offset = el('input'); offset.type = 'range'; offset.min = '-5'; offset.max = '5'; offset.step = '.25'; offset.value = String(prefs.offset); offset.setAttribute('aria-label', 'Ajuste de letra en segundos');
  const offsetValue = el('output'); offsetLabel.append(offset, offsetValue);
  const manual = el('form', 'notch-lyrics-correction'), title = el('input', 'notch-field'), artist = el('input', 'notch-field');
  title.placeholder = 'Título de la canción'; title.setAttribute('aria-label', 'Corregir título de la canción'); title.maxLength = 300;
  artist.placeholder = 'Artista'; artist.setAttribute('aria-label', 'Corregir artista'); artist.maxLength = 300;
  const search = el('button', 'notch-pill-btn', 'Buscar esta canción'); search.type = 'submit'; manual.append(title, artist, search);
  const retry = el('button', 'notch-mode-link', 'Volver a buscar'); retry.type = 'button';
  const source = el('span', 'notch-muted notch-lyrics-source', 'Letras · LRCLIB');
  settings.append(enableLabel, disclosure, offsetLabel, manual, retry); root.append(head, message, viewport, follow, settings, source);
  let projection = null, metadata = null, track = '', result = null, epoch = 0, controller = null, active = false, waitingAt = 0, retryAt = 0, index = -2, manualScroll = false, seek = null, privateMode = false, lastOffset = prefs.offset;
  const cache = new Map();
  function save() { try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch { message.textContent = 'No se pudo guardar la preferencia.'; } }
  function resetRequest() { epoch++; controller?.abort(); controller = null; waitingAt = 0; }
  function render() {
    root.dataset.expanded = String(prefs.expanded); expand.textContent = prefs.expanded ? 'Reducir' : 'Ampliar'; expand.setAttribute('aria-expanded', String(prefs.expanded));
    offsetValue.textContent = `${prefs.offset > 0 ? '+' : ''}${prefs.offset.toFixed(2)} s`; enable.checked = prefs.enabled;
    root.dataset.state = result?.state || 'idle'; linesHost.replaceChildren(); index = -2; manualScroll = false; follow.hidden = true;
    const state = privateMode ? 'private' : !prefs.enabled ? 'disabled' : !projection ? 'empty' : result?.state || 'waiting';
    const labels = { private: 'Letra oculta por privacidad.', disabled: 'Letras automáticas desactivadas.', empty: 'Pon una canción para ver su letra.', waiting: 'Preparando la letra…', loading: 'Buscando letra…', metadata_required: 'Falta el artista o el título. Corrígelo en Opciones de letra.', missing: 'No hay una letra que coincida con esta canción.', instrumental: 'Pista instrumental · sin letra.', unavailable: 'No se pudo conectar con LRCLIB. Puedes volver a intentarlo.', busy: 'Esperando al servicio de letras…', plain: 'Letra disponible sin tiempos. Desplázala a tu ritmo.', synced: '' };
    message.textContent = result?.reason && ['missing', 'metadata_required'].includes(state) ? result.reason : labels[state] || '';
    message.hidden = !message.textContent;
    const show = !privateMode && prefs.enabled;
    viewport.hidden = !show || !['synced', 'plain'].includes(result?.state);
    expand.hidden = viewport.hidden; source.hidden = viewport.hidden; settings.hidden = privateMode;
    if (show && result?.state === 'synced') {
      badge.textContent = 'LETRA EN TIEMPO REAL';
      for (const line of result.lines || []) { const n = el('p', 'notch-lyric-line', line.text || '♪'); n.dataset.at = String(line.at); linesHost.append(n); }
    } else if (show && result?.state === 'plain') { badge.textContent = 'LETRA'; linesHost.append(el('p', 'notch-lyric-plain', result.plain)); }
    else badge.textContent = 'LETRA';
    settings.querySelectorAll('input:not([type="checkbox"]),button').forEach(n => n.disabled = !prefs.enabled);
    search.disabled = !prefs.enabled || !projection;
    paintPosition(true);
  }
  function position() {
    const meta = projection?.mediaMeta || {}, fresh = Date.now() - (projection?.updatedAt || 0);
    const advance = meta.playing && meta.timelineAdvancing !== false && fresh >= 0 && fresh < 2500 ? fresh / 1000 * (meta.playbackRate || 1) : 0;
    return Math.min(meta.duration || Infinity, Math.max(0, (meta.time || 0) + advance + prefs.offset));
  }
  function paintPosition(force = false) {
    if (!active || privateMode || !prefs.enabled || result?.state !== 'synced') return;
    const lines = result.lines || [], pos = position(); let lo = 0, hi = lines.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (lines[mid].at <= pos) lo = mid + 1; else hi = mid; }
    const next = lo - 1; if (!force && next === index) return; index = next;
    [...linesHost.children].forEach((n, i) => { n.dataset.current = String(i === index); n.dataset.distance = String(Math.min(3, Math.abs(i - Math.max(0, index)))); });
    if (manualScroll) return;
    const current = linesHost.children[Math.max(0, index)]; if (!current) return;
    const y = current.offsetTop - linesHost.offsetTop - viewport.clientHeight / 2 + current.offsetHeight / 2;
    viewport.scrollTo({ top: Math.max(0, y), behavior: !force && !window.matchMedia('(prefers-reduced-motion: reduce)').matches && prefs.expanded ? 'smooth' : 'instant' });
  }
  async function load() {
    if (!active || privateMode || !prefs.enabled || !metadata) return;
    const key = JSON.stringify(metadata), cached = cache.get(key);
    if (cached && cached.until > Date.now()) { result = cached.result; render(); return; }
    resetRequest(); const expected = epoch; controller = new AbortController(); result = { state: 'loading' }; render();
    try {
      const response = await A.backendRequest('POST', '/axx-api/media/lyrics', metadata, controller.signal);
      if (expected !== epoch || !active || privateMode || !prefs.enabled) return;
      if (!response || !['synced', 'plain', 'missing', 'instrumental', 'metadata_required', 'unavailable', 'busy'].includes(response.state)) throw Error('Invalid lyrics result');
      if (response.state === 'synced' && (!Array.isArray(response.lines) || response.lines.length > 4000 || response.lines.some((line, i) => !Number.isFinite(line.at) || line.at < 0 || typeof line.text !== 'string' || line.text.length > 1500 || i && response.lines[i - 1].at > line.at))) throw Error('Invalid timed lyrics');
      result = response;
      const delay = Math.max(2, Math.min(3600, Number(response.retry_after) || 30)); retryAt = Date.now() + delay * 1000;
      if (!['busy', 'unavailable'].includes(response.state)) { cache.set(key, { result: response, until: Date.now() + (['synced', 'plain', 'instrumental'].includes(response.state) ? 21600000 : 300000) }); while (cache.size > 32) cache.delete(cache.keys().next().value); }
    } catch (error) { if (expected !== epoch || error.name === 'AbortError') return; result = { state: 'unavailable' }; retryAt = Date.now() + 30000; }
    finally { if (expected === epoch) { controller = null; render(); } }
  }
  // The notch only pushes a projection about once a second; lyric lines change at arbitrary times, so while visible
  // the stage keeps its own 100 ms clock and interpolates from the last real playback position.
  let ticker = 0;
  const visibleNow = () => root.isConnected && !root.closest('[hidden]') && !document.hidden;
  function stop() { clearInterval(ticker); ticker = 0; if (active) { active = false; resetRequest(); } }
  function pump() {
    if (privateMode || !prefs.enabled) return;
    if (waitingAt && Date.now() >= waitingAt) { waitingAt = 0; if (metadata) void load(); }
    // Retry a rate-limited lookup once after its advertised delay, only while visible.
    if (result?.state === 'busy' && Date.now() >= retryAt && !controller) void load();
    paintPosition();
  }
  function update(media, privacy, onSeek) {
    const showing = visibleNow();
    if (!showing) { stop(); return; }
    if (!ticker) ticker = setInterval(() => { if (!visibleNow()) stop(); else pump(); }, 100);
    if (!active && (!result || result.state === 'loading')) { result = null; waitingAt = Date.now() + 550; }
    active = true; projection = media; seek = onSeek;
    const m = media?.mediaMeta || {}, nextTrack = JSON.stringify([media?.id, media?.title, m.artist, m.album, Math.round(m.duration || 0)]);
    if (nextTrack !== track) {
      resetRequest(); track = nextTrack; metadata = media ? { title: m.trackTitle || media.title || '', artist: m.artist || '', album: m.album || '', duration: Math.min(3600, Math.max(0, m.duration || 0)) } : null;
      title.value = metadata?.title || ''; artist.value = metadata?.artist || ''; result = null; retryAt = 0;
      waitingAt = Date.now() + 550; render();
    }
    if (privateMode !== Boolean(privacy)) { privateMode = Boolean(privacy); resetRequest(); result = null; if (!privateMode) waitingAt = Date.now() + 550; render(); }
    if (lastOffset !== prefs.offset) { lastOffset = prefs.offset; paintPosition(true); }
    pump();
  }
  expand.onclick = () => { prefs.expanded = !prefs.expanded; save(); render(); };
  enable.onchange = () => { prefs.enabled = enable.checked; resetRequest(); result = null; if (prefs.enabled) waitingAt = Date.now() + 50; save(); render(); };
  offset.oninput = () => { prefs.offset = Number(offset.value); offsetValue.textContent = `${prefs.offset > 0 ? '+' : ''}${prefs.offset.toFixed(2)} s`; paintPosition(true); };
  offset.onchange = save;
  const pauseFollow = () => { if (prefs.expanded) { manualScroll = true; follow.hidden = false; } };
  viewport.addEventListener('wheel', pauseFollow, { passive: true }); viewport.addEventListener('touchstart', pauseFollow, { passive: true }); viewport.addEventListener('keydown', e => { if (['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End'].includes(e.key)) pauseFollow(); });
  follow.onclick = () => { manualScroll = false; follow.hidden = true; paintPosition(true); };
  linesHost.addEventListener('dblclick', event => { const line = event.target.closest('[data-at]'); if (line && projection?.mediaMeta?.canSeek) seek?.(Math.max(0, Number(line.dataset.at) - prefs.offset)); });
  manual.onsubmit = event => { event.preventDefault(); if (!prefs.enabled || !projection) return; metadata = { title: title.value.trim(), artist: artist.value.trim(), album: '', duration: metadata?.duration || 0 }; if (!metadata.title || !metadata.artist) { message.hidden = false; message.textContent = 'Escribe título y artista.'; return; } cache.delete(JSON.stringify(metadata)); void load(); };
  retry.onclick = () => { if (Date.now() < retryAt) { message.hidden = false; message.textContent = 'Espera unos segundos antes de volver a buscar.'; return; } if (metadata) cache.delete(JSON.stringify(metadata)); void load(); };
  window.addEventListener('pagehide', stop);
  render();
  A.musicLyrics = { root, mount(host) { host.append(root); }, update, getState() { return { state: result?.state || 'idle', index, active, enabled: prefs.enabled, offset: prefs.offset }; } };
})(window.Axx || (window.Axx = {}));
