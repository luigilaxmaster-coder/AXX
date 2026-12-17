/* Live Context + AUTO WINDOW status over the unified permission broker.
   No manual window/provider selection lives here: one grouped authorization in
   "Inteligencia y asistencia" drives Sentinel, tools and Computer Use. */
(function (Axx) {
 'use strict';
 if (!Axx?.isNative()) return;
 const $ = id => document.getElementById(id);
 if ($('sentinel-panel')) return;
 const paths = {
  context:'<rect x="3" y="4" width="18" height="13" rx="3"/><path d="M8 21h8m-4-4v4M7 8v2m5-2v2m5-2v2"/>',
  pause:'<path d="M9 5v14M15 5v14"/>', play:'<path d="m8 5 11 7-11 7V5Z"/>',
  stop:'<rect x="6" y="6" width="12" height="12" rx="3"/>',
  settings:'<path d="M4 7h16M4 17h16"/><rect x="7" y="4" width="4" height="6" rx="1.5"/><rect x="13" y="14" width="4" height="6" rx="1.5"/>'
 };
 const icon = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name]}</svg>`;
 const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = 'scripts/sentinel.css';
 if (!document.querySelector('link[href="scripts/sentinel.css"]')) document.head.append(css);
 const bar = document.createElement('section');
 bar.id = 'sentinel-panel'; bar.setAttribute('aria-label', 'Asistencia y contexto en vivo');
 bar.innerHTML = `<button id="slc-open" class="slc-launch" type="button" title="Abrir Inteligencia y asistencia"><span class="slc-mark">${icon('context')}</span><span class="slc-bar-copy"><strong>Asistencia · Auto Window</strong><span id="slc-bar-source">Inactiva · configura en Inteligencia y asistencia</span></span></button>
  <span id="slc-bar-state" class="slc-state"><i></i><span>Desactivado</span></span>
  <button id="slc-pause" class="slc-icon-button" type="button" aria-label="Pausar asistencia" title="Pausar" hidden>${icon('pause')}</button>
  <button id="slc-stop" class="slc-icon-button" type="button" aria-label="Detener ahora y revocar permisos" title="Detener ahora" hidden>${icon('stop')}</button>
  <button id="slc-settings" class="slc-icon-button" type="button" aria-label="Configurar Inteligencia y asistencia" title="Configurar">${icon('settings')}</button>`;
 const form = $('chat-form'); const main = $('cw-main');
 if (form) form.before(bar); else if (main) main.prepend(bar);
 let status = null, owner = null, busy = false, revision = 0, lastAnswer = null;
 const api = (method, path, body) => Axx.backendRequest(method, path, body);
 const cleanApp = value => {
  const raw = String(value || '').replace(/\.exe$/i, '').replace(/[_-]+/g, ' ').trim();
  return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : '';
 };
 const current = () => {
  const cached = Axx.simplicity?.permission?.();
  if (cached?.conversation_id === owner || !status) return cached || status;
  return status;
 };
 function contextFor(cid) {
  const perms = current();
  if (!perms || perms.active !== true || perms.mode === 'conversation' || perms.paused) return null;
  if (perms.conversation_id && cid && perms.conversation_id !== cid) return null;
  return { auto: true, mode: perms.mode, live_context: Boolean(perms.live_context?.enabled) };
 }
 function prepare(prefs, cid) {
  const perms = current();
  // The backend auto-selects the window through AUTO WINDOW and attaches the
  // observation. Never disable Axx tools: the accepted assistant scope owns them.
  if (prefs && typeof prefs === 'object') delete prefs.live_context;
  if (prefs && perms && perms.active === true && perms.mode !== 'conversation'
      && !perms.paused && (!cid || !perms.conversation_id || perms.conversation_id === cid)
      && (perms.scope?.tools !== false || Axx.simplicity?.allowsTools?.(cid))) {
    prefs.axx_tools = true;
  }
 }
 function render() {
  if (!bar.isConnected) return;
  const perms = current() || {};
  const active = perms.active === true;
  const paused = perms.paused === true;
  const live = perms.live_context || {};
  const target = live.target || perms.target || {};
  const app = cleanApp(target.application || target.process_name || '');
  const title = String(target.title || '').slice(0, 78);
  const liveEnabled = Boolean(perms.live_context?.enabled);
  const state = !active ? 'OFF' : paused ? 'PAUSED' : liveEnabled ? (live.active ? (live.state || 'READY') : 'READY') : 'OFF';
  bar.dataset.state = state;
  const stateLabel = !active ? 'Desactivado' : paused ? 'En pausa' : liveEnabled ? (live.active ? 'Live Context' : 'Listo') : (perms.computer_use?.active ? 'Computer Use' : 'Activo');
  $('slc-bar-state').lastElementChild.textContent = stateLabel;
  if (active) {
    $('slc-bar-source').textContent = liveEnabled
      ? (app ? `${app}${title && app.toLowerCase() !== title.toLowerCase() ? ' · ' + title : ''}` : 'Auto Window · esperando aplicación relevante')
      : `Computer Use ${perms.computer_use?.active ? 'activo' : 'preparado'} · sin observación automática`;
  } else {
    $('slc-bar-source').textContent = 'Inactiva · configura en Inteligencia y asistencia';
  }
  $('slc-bar-source').title = $('slc-bar-source').textContent;
  $('slc-pause').hidden = !(active && liveEnabled);
  $('slc-pause').disabled = busy;
  $('slc-pause').innerHTML = icon(paused ? 'play' : 'pause');
  $('slc-pause').title = paused ? 'Reanudar' : 'Pausar';
  $('slc-pause').setAttribute('aria-label', paused ? 'Reanudar asistencia' : 'Pausar asistencia');
  $('slc-stop').hidden = !(active || perms.stop_available);
  $('slc-stop').disabled = busy;
 }
 function emit(value) {
  status = value;
  if (value?.conversation_id) owner = value.conversation_id;
  render();
  try { window.dispatchEvent(new CustomEvent('axx-permission-update', { detail: value })); } catch (_) {}
 }
 async function refresh() {
  const cid = Axx.chatWorkspace?.active?.id;
  if (!cid) { render(); return; }
  try {
    const next = await api('GET', '/axx-api/permission/status?conversation_id=' + encodeURIComponent(cid));
    if (Axx.chatWorkspace?.active?.id === cid) emit(next);
  } catch (_) { render(); }
 }
 async function stop() {
  const cid = owner || Axx.chatWorkspace?.active?.id;
  if (!cid) return { active: false };
  const rev = ++revision; busy = true; render();
  try {
    const result = await api('POST', '/axx-api/permission/revoke', { conversation_id: cid });
    if (rev === revision) { lastAnswer = null; emit(result.permission || { ...(status || {}), active: false, mode: 'conversation' }); }
    Axx.simplicity?.refresh?.();
    return result;
  } finally { busy = false; render(); }
 }
 async function pauseToggle() {
  const cid = owner || Axx.chatWorkspace?.active?.id;
  if (!cid || busy) return;
  const rev = ++revision; busy = true; const wasPaused = status?.paused === true; render();
  try {
    const result = await api('POST', '/axx-api/permission/' + (wasPaused ? 'resume' : 'pause'), { conversation_id: cid });
    if (rev === revision) emit(result.permission || status);
    Axx.simplicity?.refresh?.();
    if (!wasPaused) Axx.app?.toast?.('Asistencia en pausa. Live Context y Computer Use quedaron suspendidos.');
  } catch (error) { Axx.app?.toast?.(error?.message || String(error)); }
  finally { busy = false; render(); }
 }
 function open() { Axx.quickReply?.close?.(false); Axx.simplicity?.open?.(); }
 function close() {}
 function received(receipt) {
  if (!receipt) return;
  lastAnswer = receipt;
  void refresh();
 }
 function sourceForGuidance() { return null; }
 function snapshot() {
  const perms = current();
  if (!perms?.active || !perms?.live_context?.enabled) return null;
  const live = perms.live_context || {};
  return { state: perms.paused ? 'PAUSED' : (live.state || 'READY'),
    grant_id: live.grant_id || ('auto-' + (perms.conversation_id || 'chat')),
    mode: 'ON_DEMAND', observation_count: live.observation_count || 0,
    evidence: live.evidence || lastAnswer || null };
 }
 $('slc-open').onclick = open;
 $('slc-settings').onclick = open;
 $('slc-stop').onclick = () => { void stop().catch(error => Axx.app?.toast?.(error?.message || String(error))); };
 $('slc-pause').onclick = () => { void pauseToggle(); };
 window.addEventListener('axx-chat-change', () => { void refresh(); });
 window.addEventListener('axx-backend-ready', () => { void refresh(); });
 window.addEventListener('axx-permission-update', event => {
  if (event.detail && typeof event.detail === 'object') { status = event.detail; owner = event.detail.conversation_id || owner; render(); }
 });
 document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
 setInterval(() => {
  if (document.hidden || busy) return;
  if (!Axx.chatWorkspace?.active?.id && !status) return;
  void refresh();
 }, 2500);
 Axx.sentinel = { contextFor, prepare, received, stop, open, close, sourceForGuidance, snapshot, refresh,
  state: () => status };
 render();
 void refresh();
})(window.Axx);
