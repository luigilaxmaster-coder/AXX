/* Universal Computer Use surface over the unified assistance authorization.
   No provider-specific (ChatGPT/Codex) dependency and no manual window/scope
   selection: AUTO WINDOW + the global intelligence profile drive the session. */
(function (Axx) {
 'use strict';
 if (!Axx?.isNative() || !Axx.chatWorkspace) return;
 const $ = id => document.getElementById(id);
 const host = $('chat-workspace');
 if (!host || $('view-computeruse')) return;
 const companion = Axx.companion;
 if (Array.isArray(Axx.FEATURES)) {
  const feature = Axx.FEATURES.find(item => item && item.id === 'computeruse');
  if (feature) {
   feature.title = 'Computer Use · Asistencia universal';
   feature.description = 'Live Context y Computer Use comparten una sola autorización con Auto Window y cualquier proveedor autorizado.';
   feature.availability = 'AUTO WINDOW · PROVEEDOR GLOBAL';
  }
 }
 const screen = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="2" y="3" width="20" height="14" rx="3"/><path d="M8 21h8M12 17v4m-4-9 3-6 3 6-3-1z"/></svg>';
 const view = document.createElement('section');
 view.id = 'view-computeruse'; view.className = 'panel-view'; view.hidden = true;
 view.innerHTML = `<style>
  #computer-use{color:var(--ink);font-family:var(--interface-font,"Segoe UI",sans-serif)}
  #computer-use [hidden]{display:none!important}
  #computer-use p{color:var(--secondary);line-height:1.5;font-size:12px}
  #computer-use .cu-status{position:sticky;top:0;z-index:1;padding:14px;border:1px solid var(--line);border-radius:14px;background:var(--surface-raised,var(--surface));margin:0 0 14px;display:flex;align-items:center;justify-content:space-between;gap:12px}
  #computer-use .cu-status>div:first-child{min-width:0;flex:1}
  #computer-use .cu-status p{margin:4px 0 0;overflow-wrap:anywhere}
  #computer-use .cu-dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--secondary);margin-right:8px}
  #computer-use[data-active=true] .cu-dot{background:var(--success,#35a678)}
  #computer-use[data-paused=true] .cu-dot{background:#b57822}
  #computer-use .cu-row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
  #computer-use button{min-height:40px;border-radius:10px;background:var(--surface-subtle);color:var(--ink);border:1px solid var(--line);padding:8px 13px;cursor:pointer}
  #computer-use button.primary{background:var(--ink);color:var(--surface-raised,var(--bg));border-color:var(--ink)}
  #computer-use .cu-section{padding:13px 0;border-bottom:1px solid var(--line)}
  #computer-use h3{font-size:13px;margin:0 0 8px}
  #computer-use .cu-help{margin:8px 0 0}
  #computer-use #cu-stop{color:var(--danger,#cf6666)}
  #cu-error,#cu-diagnostic{color:var(--danger,#cf6666)!important}
  .cu-chat-entry{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:6px 0;padding:6px 10px;border:1px solid var(--line);border-radius:10px;color:var(--secondary);font-size:11px}
  .cu-chat-entry button{min-height:40px}
  .cu-launch{display:inline-flex;align-items:center;justify-content:center;width:40px;min-width:40px;min-height:40px;border-radius:12px;background:var(--button);color:var(--ink);border:0;padding:6px}
  .cu-launch svg{width:20px;height:20px;flex:none}.cu-launch span{display:none}
  @media(prefers-reduced-motion:reduce){#computer-use *{animation:none!important;transition:none!important}}
 </style>
 <div id="computer-use">
  <p class="cu-intro">Live Context y Computer Use comparten una sola autorización en <strong>Inteligencia y asistencia</strong>. AXX elige automáticamente la aplicación relevante con Auto Window y usa el modelo global autorizado; no necesitas ChatGPT ni elegir ventanas a mano.</p>
  <div class="cu-status"><div><strong role="status" aria-live="polite"><i class="cu-dot" aria-hidden="true"></i><span id="cu-live">Sin autorizar</span></strong><p id="cu-chat"></p><p id="cu-model"></p><p id="cu-target" hidden></p><p id="cu-diagnostic" role="alert" hidden></p></div><div class="cu-row"><button type="button" id="cu-chat-open">Ir al chat</button></div></div>
  <section class="cu-section">
   <h3>Estado efectivo</h3>
   <p id="cu-summary">Sin asistencia activa. Abre Inteligencia y asistencia para aceptar el modo Asistente activo o Autónomo.</p>
   <div class="cu-row" style="margin-top:10px">
    <button type="button" id="cu-open-hub" class="primary">Configurar en Inteligencia y asistencia</button>
    <button type="button" id="cu-pause" hidden>Pausar</button>
    <button type="button" id="cu-stop" hidden>Detener ahora</button>
   </div>
   <p class="cu-help" id="cu-next"></p>
  </section>
  <details class="cu-section"><summary style="cursor:pointer;font-size:12px;min-height:32px">Alcance, privacidad y parada</summary>
   <p>La autorización agrupada incluye Live Context, Computer Use, herramientas, Magic Pen, REFLEX, OMNIS, Acts y Spaces según el modo aceptado. El alcance de aplicaciones y las exclusiones se configuran una sola vez. Detener ahora revoca de inmediato Live Context y Computer Use; Pausar suspende ambos sin perder la autorización vigente.</p>
   <p>AXX no controla UAC, pantallas bloqueadas, gestores de contraseñas ni terminales protegidas. Las imágenes de control son temporales y no se guardan en el historial. Las operaciones destructivas, financieras o externas conservan su confirmación separada.</p>
  </details>
  <p id="cu-error" role="alert" hidden></p>
 </div>`;
 ($('panel') || document.body).append(view);

 const entry = document.createElement('div');
 entry.className = 'cu-chat-entry';
 entry.innerHTML = '<span id="cu-chat-status">Asistencia · Sin autorizar</span><button id="cu-stop-chat" type="button" hidden>Detener ahora</button><button id="cu-open" type="button" aria-controls="view-computeruse">Ver estado</button>';
 host.append(entry);
 const launcher = document.createElement('button');
 launcher.type = 'button'; launcher.id = 'cu-launch'; launcher.className = 'cu-launch';
 launcher.title = 'Computer Use · Asistencia universal';
 launcher.setAttribute('aria-label', 'Abrir Computer Use y asistencia');
 launcher.innerHTML = screen + '<span>Controlar PC</span>';
 const installLauncher = () => {
  const actions = document.querySelector('.chat20-head-actions');
  if (actions && !$('cu-launch')) actions.prepend(launcher);
 };
 installLauncher();
 setTimeout(installLauncher, 1200);
 const shortcut = document.createElement('section');
 shortcut.className = 'setup-card';
 shortcut.innerHTML = '<strong>Asistencia · Live Context + Computer Use</strong><p>Una sola autorización con Auto Window y cualquier proveedor autorizado. Sin dependencia de ChatGPT.</p><button id="cu-settings-open" type="button">Abrir Inteligencia y asistencia</button>';
 if ($('view-settings')) $('view-settings').prepend(shortcut);

 let status = null, chat = null, polling = false, busy = false;
 const api = (method, path, body) => Axx.backendRequest(method, path, body);
 const text = (id, value) => { const node = $(id); if (node && node.textContent !== value) node.textContent = value; };
 const cleanApp = value => {
  const raw = String(value || '').replace(/\.exe$/i, '').replace(/[_-]+/g, ' ').trim();
  return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : '';
 };
 const effective = () => {
  const perms = status || Axx.simplicity?.permission?.();
  const globalModel = Axx.simplicity?.effectiveModel?.() || {};
  const dest = perms?.destination || {};
  return { provider: dest.provider_name || globalModel.provider || '', model: dest.model || globalModel.model || '' };
 };
 function activeFor(id) {
  const perms = status || Axx.simplicity?.permission?.();
  if (!perms || perms.active !== true || perms.mode === 'conversation' || perms.paused) return false;
  if (perms.conversation_id && id && perms.conversation_id !== id) return false;
  const scope = perms.scope || {};
  if (scope.computer_use === false) return false;
  return Boolean(perms.computer_use?.active || scope.computer_use === true);
 }
 function render() {
  const perms = status || Axx.simplicity?.permission?.() || {};
  const active = perms.active === true && perms.mode !== 'conversation';
  const paused = perms.paused === true;
  const cu = perms.computer_use || {};
  const live = perms.live_context || {};
  const target = live.target || perms.target || {};
  const app = cleanApp(target.application || target.process_name || '');
  const title = String(target.title || '').trim();
  const eff = effective();
  const modelReady = Boolean(eff.provider || eff.model);
  const modelText = modelReady
    ? `Modelo global: ${eff.provider || 'proveedor autorizado'}${eff.model ? ' · ' + eff.model : ''}`
    : 'Modelo global: configúralo en Inteligencia y asistencia';
  const liveState = !active ? 'Sin autorizar' : paused ? 'En pausa' : cu.active
    ? (cu.allow_input ? 'Asistencia activa · puede observar y controlar dentro del alcance' : 'Asistencia activa · solo observación')
    : (live.enabled ? 'Live Context activo · Computer Use preparado' : 'Asistencia activa');
  text('cu-live', liveState);
  text('cu-chat-status', 'Asistencia · ' + liveState);
  // The Sentinel bar already shows the inactive state with its controls; this strip only adds value while active.
  const chatEntry = document.querySelector('.cu-chat-entry'); if (chatEntry) chatEntry.hidden = !active;
  $('computer-use').dataset.active = String(Boolean(active && !paused));
  $('computer-use').dataset.paused = String(Boolean(active && paused));
  text('cu-model', modelText);
  const targetLine = app || title
    ? `Aplicación relevante (Auto Window): ${app || 'aplicación'}${title && title.toLowerCase() !== app.toLowerCase() ? ' · ' + title : ''}`
    : (active ? 'Auto Window: esperando una aplicación relevante' : 'Auto Window: se elegirá automáticamente al autorizar');
  text('cu-target', targetLine); $('cu-target').hidden = !active;
  text('cu-chat', 'Chat: ' + (Axx.chatWorkspace.active?.title || (Axx.chatWorkspace.active?.id ? 'Conversación actual' : 'selecciona una conversación')));
  text('cu-chat-open', Axx.chatWorkspace.active?.id ? 'Ir al chat' : 'Elegir chat');
  const minutes = perms.expires_in != null ? Math.max(1, Math.ceil(perms.expires_in / 60)) : null;
  text('cu-summary', active
    ? `${perms.mode_label || (perms.mode === 'autonomous' ? 'Autónomo' : 'Asistente activo')}${paused ? ' · en pausa' : ' · activo'}${minutes ? ` · ${minutes} min restantes` : ''}. Live Context: ${live.enabled ? (paused ? 'en pausa' : (live.active ? 'observando' : 'listo')) : 'desactivado'}. Computer Use: ${cu.active ? (cu.allow_input ? 'control autorizado' : 'solo observación') : 'inactivo'}.${live.error ? ' ' + live.error : ''}`
    : 'Sin asistencia activa. Abre Inteligencia y asistencia para aceptar el modo Asistente activo o Autónomo.');
  text('cu-next', active
    ? (paused ? 'Pulsa Reanudar para restaurar Live Context y Computer Use con el tiempo restante.' : (live.error ? 'Live Context requiere atención: ' + live.error : 'Escribe tu orden en el chat. AXX observará la aplicación relevante y usará herramientas cuando haga falta.'))
    : 'Un solo consentimiento activa Live Context, Computer Use, herramientas, Magic Pen, REFLEX, OMNIS, Acts y Spaces según el modo.');
  const diagnostic = cu.last_error || live.error;
  $('cu-diagnostic').hidden = !diagnostic;
  text('cu-diagnostic', diagnostic || '');
  $('cu-pause').hidden = !active;
  $('cu-pause').textContent = paused ? 'Reanudar' : 'Pausar';
  $('cu-pause').disabled = busy;
  $('cu-stop').hidden = !(active || perms.stop_available);
  $('cu-stop').disabled = busy;
  $('cu-stop-chat').hidden = !(active || perms.stop_available);
  $('cu-stop-chat').disabled = busy;
  Axx.resident?.schedule?.();
 }
 function emit(next) {
  status = next;
  if (status?.conversation_id) chat = status.conversation_id;
  render();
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
  const cid = chat || Axx.chatWorkspace?.active?.id;
  if (!cid) return { active: false };
  busy = true; render();
  try {
   const result = await api('POST', '/axx-api/permission/revoke', { conversation_id: cid });
   emit(result.permission || { ...(status || {}), active: false, mode: 'conversation', conversation_id: cid });
   Axx.simplicity?.refresh?.();
   return result;
  } finally { busy = false; render(); }
 }
 async function pauseToggle() {
  const cid = chat || Axx.chatWorkspace?.active?.id;
  if (!cid || busy) return;
  busy = true; const wasPaused = status?.paused === true; render();
  try {
   const result = await api('POST', '/axx-api/permission/' + (wasPaused ? 'resume' : 'pause'), { conversation_id: cid });
   emit(result.permission || status);
   Axx.simplicity?.refresh?.();
  } catch (error) {
   $('cu-error').hidden = false; $('cu-error').textContent = error?.message || String(error);
  } finally { busy = false; render(); }
 }
 function open() { Axx.quickReply?.close?.(false); companion.openFeature('computeruse'); void refresh(); }
 function openHub() { Axx.quickReply?.close?.(false); if (Axx.simplicity?.open) Axx.simplicity.open(); else companion.openFeature('ai'); }
 const originalOpen = companion.openFeature.bind(companion);
 companion.openFeature = function (id, ...args) {
  const result = originalOpen(id, ...args);
  if (id === 'computeruse' && !Axx.designLabPreview) { void refresh(); render(); }
  return result;
 };
 $('cu-open').onclick = $('cu-launch').onclick = open;
 $('cu-open-hub').onclick = openHub;
 if ($('cu-settings-open')) $('cu-settings-open').onclick = openHub;
 $('cu-chat-open').onclick = () => companion.openChat();
 $('cu-pause').onclick = () => { void pauseToggle(); };
 $('cu-stop').onclick = $('cu-stop-chat').onclick = () => { void stop().catch(error => { $('cu-error').hidden = false; $('cu-error').textContent = error?.message || String(error); }); };
 document.addEventListener('keydown', event => { if (event.key === 'Escape' && chat && status?.active && !Axx.quickReply?.active) void stop().catch(() => {}); });
 window.addEventListener('axx-permission-update', event => { if (event.detail && typeof event.detail === 'object') emit(event.detail); });
 window.addEventListener('axx-chat-change', () => { void refresh(); });
 window.addEventListener('axx-backend-ready', () => { void refresh(); });
 document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
 setInterval(() => {
  if (document.hidden || polling || busy) return;
  const cid = Axx.chatWorkspace?.active?.id;
  if (!cid) return;
  if (!(status?.active || $('view-computeruse')?.hidden === false)) return;
  polling = true;
  Promise.resolve(refresh()).finally(() => { polling = false; });
 }, 2500);
 Axx.computerUse = { activeFor, stop, open, refresh, state: () => status };
 render();
 void refresh();
})(window.Axx);
