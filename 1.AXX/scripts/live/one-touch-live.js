/* ONE TOUCH LIVE — HUD mínimo, asistente de 3 pasos y centro de configuración.
 * Reutiliza Axx.freefallLive, el perfil LIVE persistido, el broker P0–P6,
 * Vault (vía backend /axx-api/live/setup/gemini) y los endpoints de readiness.
 * No crea otro asistente, memoria, permisos ni ejecutor.
 */
(function (Axx) {
  'use strict';
  if (!Axx || Axx.oneTouchLive) return;

  const state = {
    setup: null, engine: null, readiness: null, devices: [], tabs: [], activeTab: 'general',
    wizardStep: 1, wizardBusy: false, status: '', pendingMessage: null, settingsOpen: false,
    lastRepair: null, initTimer: null, controlPending: false
  };
  const $ = id => document.getElementById(id);
  const esc = value => String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch] || ch));

  async function request(method, path, body = null) {
    if (window.__axxLiveTransport && typeof window.__axxLiveTransport.request === 'function') {
      return window.__axxLiveTransport.request(method, path, body);
    }
    if (typeof Axx.backendRequest === 'function') return Axx.backendRequest(method, path, body);
    throw new Error('Backend no disponible.');
  }

  function live() { return Axx.freefallLive || null; }
  function liveState() { return live()?._state || null; }
  function activeSessionId() { return live()?.sessionId || null; }
  function conversationId() {
    return Axx.chatWorkspace?.active?.id || Axx.chatWorkspace?.conversationId || live()?._state?.lastConversationId || null;
  }
  function detail(text) {
    const st = liveState();
    if (st) st.detail = String(text || '').slice(0, 260);
    live()?.refreshHud?.();
    const el = $('ffl-detail');
    if (el) el.textContent = String(text || '').slice(0, 260);
  }
  function statusText(text) {
    state.status = String(text || '').slice(0, 260);
    for (const id of ['ffl-setup-status', 'ffl-settings-status']) {
      const el = $(id);
      if (el) el.textContent = state.status;
    }
    for (const id of ['ffl-wizard-status']) {
      const el = $(id);
      if (el) el.textContent = state.status;
    }
  }
  function modeLabel(mode) {
    return ({ automatic: 'Automático', hybrid: 'Hybrid', native: 'Native Live',
      duplex_experimental: 'Native Live · Duplex experimental' }[mode] || mode || 'Automático');
  }

  // -------------------------------------------------------------------------
  // HUD
  // -------------------------------------------------------------------------
  // Icons come from Axx.icons as CSS masks, so the controls keep their live text labels untouched.
  function setIcon(el, iconId) {
    const svg = window.Axx?.icons?.renderSvg?.(iconId, 24);
    if (el && svg) el.style.setProperty('--ffl-icon', `url("data:image/svg+xml;utf8,${encodeURIComponent(svg.replace(' aria-hidden="true"', ' xmlns="http://www.w3.org/2000/svg"'))}")`);
  }
  // Minimal HUD: the keys you need while talking stay in view; everything else waits behind «Más».
  const ROUND = { 'ffl-mic-toggle': 'axx:voice', 'ffl-interrupt': 'axx:hand', 'ffl-stop': 'axx:power', 'ffl-more': 'axx:more' };
  const CHIPS = { 'ffl-mute-reply': 'axx:speaker', 'ffl-share-screen': 'axx:screen', 'ffl-pause': 'axx:pause', 'ffl-takeover': 'axx:pointer', 'ffl-release-control': 'axx:pointer', 'ffl-quick-settings': 'axx:sliders',
    'ffl-setup-open': 'axx:checklist', 'ffl-auth-center-btn': 'axx:shield', 'ffl-open-auth': 'axx:shield' };
  function dressControls(panel) {
    // Inline !important: the global finish sheen and the #panel field size are layered !important rules that would
    // otherwise draw on the label box of these keys and enlarge the mode picker; the circle carries the sheen instead.
    for (const [id, icon] of Object.entries(ROUND)) { const el = $(id); if (el) { el.classList.add('ffl-round'); el.style.setProperty('box-shadow', 'none', 'important'); setIcon(el, icon); } }
    $('ffl-hud-mode')?.style.setProperty('font-size', '12px', 'important');
    for (const [id, icon] of Object.entries(CHIPS)) { const el = $(id); if (el) { el.classList.add('ffl-chip-btn'); setIcon(el, icon); } }
    setIcon(panel.querySelector('.ffl-hud-mode'), 'axx:wave');
    setIcon($('ffl-text-send'), 'axx:send');
    for (const id of ['ffl-mute-reply', 'ffl-share-screen', 'ffl-pause', 'ffl-takeover', 'ffl-quick-settings', 'ffl-setup-open', 'ffl-auth-center-btn'])
      $(id)?.classList.add('ffl-extra');
    panel.querySelector('.ffl-hud-mode')?.classList.add('ffl-extra');
  }

  function injectHud() {
    const panel = $('freefall-live-panel');
    if (!panel) return false;
    const controls = panel.querySelector('.ffl-controls');
    if (!controls || $('ffl-hud-mode')) return true;
    const modeWrap = document.createElement('label');
    modeWrap.className = 'ffl-hud-mode';
    modeWrap.innerHTML = '<span class="ffl-sr">Modo de inteligencia</span><select id="ffl-hud-mode" aria-label="Modo de inteligencia LIVE">' +
      '<option value="automatic">Automático</option><option value="hybrid">Hybrid</option><option value="native">Native Live</option></select>';
    controls.prepend(modeWrap);
    const add = (id, label, title, cls) => {
      const button = document.createElement('button');
      button.type = 'button'; button.id = id; button.textContent = label;
      if (title) button.title = title;
      if (cls) button.className = cls;
      controls.insertBefore(button, controls.querySelector('#ffl-stop') || null);
      return button;
    };
    add('ffl-mic-toggle', 'Micrófono', 'Silenciar o reactivar el micrófono local');
    add('ffl-mute-reply', 'Silenciar respuesta', 'Silenciar la voz de Axx en Hybrid y Native Live');
    add('ffl-share-screen', 'Compartir ventana', 'Compartir la ventana autorizada con la percepción de AXX');
    add('ffl-takeover', 'Tomar control', 'Detener la entrada local y solicitar el control manual del escritorio');
    add('ffl-release-control', 'Salir del control manual', 'Permitir nuevas solicitudes sin reanudar acciones ni captura');
    $('ffl-release-control').hidden = true;
    add('ffl-quick-settings', 'Ajustes rápidos', 'Centro de configuración LIVE');
    add('ffl-setup-open', 'Configuración inicial', 'Asistente de configuración en tres pasos');
    const subtitles = add('ffl-subtitles', 'Subtítulos', 'Posición, tamaño y color de los subtítulos', 'ffl-extra ffl-chip-btn');
    setIcon(subtitles, 'axx:sliders');
    subtitles.addEventListener('click', () => { void openSettings('captions'); });
    const more = add('ffl-more', 'Más', 'Más opciones de LIVE');
    more.setAttribute('aria-expanded', 'false');
    more.addEventListener('click', () => more.setAttribute('aria-expanded', String(panel.classList.toggle('ffl-more-open'))));
    const composer = document.createElement('form');
    composer.id = 'ffl-text-form'; composer.className = 'ffl-text-form';
    composer.innerHTML = '<input id="ffl-text-input" type="text" maxlength="4000" autocomplete="off" placeholder="Escribe a Axx…" aria-label="Mensaje de texto para Axx LIVE"><button type="submit" id="ffl-text-send" aria-label="Enviar"><span class="ffl-sr">Enviar</span></button>';
    panel.querySelector('.ffl-controls')?.before(composer);
    const hint = document.createElement('p');
    hint.id = 'ffl-setup-hint'; hint.className = 'ffl-detail'; hint.hidden = true;
    hint.textContent = 'Configuración inicial pendiente. Pulse «Configuración inicial» para preparar LIVE una sola vez.';
    panel.querySelector('.ffl-detail')?.before(hint);
    $('ffl-route').addEventListener('click', () => { void openSettings('intelligence'); });
    $('ffl-hud-mode').addEventListener('change', event => { void changeHudMode(event.target.value); });
    $('ffl-mic-toggle').addEventListener('click', () => toggleMic());
    $('ffl-mute-reply').addEventListener('click', () => { void toggleReplyMute(); });
    $('ffl-share-screen').addEventListener('click', () => { void shareScreen(); });
    $('ffl-takeover').addEventListener('click', () => { void takeoverControl(); });
    $('ffl-release-control').addEventListener('click', () => { void releaseControl(); });
    $('ffl-quick-settings').addEventListener('click', () => { void openSettings(state.activeTab || 'general'); });
    $('ffl-setup-open').addEventListener('click', () => { void openSetup(); });
    composer.addEventListener('submit', event => { event.preventDefault(); void sendHudText(); });
    dressControls(panel);
    const head = panel.querySelector('.ffl-head');
    for (const id of ['ffl-mic-toggle', 'ffl-interrupt', 'ffl-more', 'ffl-stop']) {
      const key = $(id);
      key.title ||= key.textContent;
      head.insertBefore(key, $('ffl-close'));
    }
    return true;
  }

  function syncHud() {
    const st = liveState();
    const profile = st?.profile || state.profile || {};
    const provider = profile.provider || {};
    const prefs = Axx.companion?.data?.prefs || {};
    const chat = prefs.provider === 'chatgpt' && prefs.selection_mode === 'manual' && prefs.model;
    const route = $('ffl-route');
    const label = st?.native?.active ? 'Native · ' + (st.native.model || 'Gemini')
      : provider.auto_model === false ? provider.connection + ' · ' + provider.manual_model
      : chat ? 'ChatGPT · ' + chat : 'Auto · ' + (profile.routing?.R1?.model || 'Ollama Cloud');
    if (route) {
      route.title = label + ' · Cambiar modelo';
      route.setAttribute('aria-label', $('ffl-state-label').textContent + ' · ' + route.title);
    }
    const mode = state.engine?.experience_mode || st?.native?.mode || 'automatic';
    const select = $('ffl-hud-mode');
    if (select && document.activeElement !== select) select.value = ['automatic', 'hybrid', 'native'].includes(mode) ? mode : 'automatic';
    const mic = $('ffl-mic-toggle');
    if (mic) {
      const track = st?.stream?.getAudioTracks?.()[0];
      const connected = Boolean(st?.active && track && track.readyState !== 'ended');
      const muted = Boolean(st?.micMuted);
      mic.setAttribute('aria-pressed', String(muted));
      // Without a live track the key reopens the microphone (same session) instead of faking a mute toggle.
      const reopen = Boolean(st?.active && !connected);
      mic.disabled = !connected && !reopen;
      mic.textContent = reopen ? 'Abrir micrófono' : !connected ? 'Micrófono desconectado' : muted ? 'Activar micrófono' : 'Micrófono';
      setIcon(mic, !connected || muted ? 'axx:mic-off' : 'axx:voice');
      mic.title = reopen ? 'Abrir micrófono' : muted ? 'Activar micrófono' : 'Silenciar micrófono';
    }
    const mute = $('ffl-mute-reply');
    if (mute) {
      const muted = Boolean(st?.replyMuted || st?.profile?.tts?.silent_mode);
      mute.setAttribute('aria-pressed', String(muted));
      mute.textContent = muted ? 'Activar respuesta' : 'Silenciar respuesta';
      setIcon(mute, muted ? 'axx:speaker-off' : 'axx:speaker');
    }
    const share = $('ffl-share-screen');
    if (share) {
      const on = Boolean(st?.screenShared || st?.session?.screen_shared);
      share.setAttribute('aria-pressed', String(on));
      share.textContent = on ? 'Dejar de compartir' : 'Compartir ventana';
    }
    const takeover = $('ffl-takeover');
    const manual = st?.session?.manual_mode === true;
    const control = st?.session?.control;
    if (takeover) {
      takeover.disabled = !(st && st.active) || state.controlPending;
      takeover.textContent = manual || st?.localControlHold ? 'Comprobar control manual' : 'Tomar control';
    }
    const release = $('ffl-release-control');
    if (release) {
      release.hidden = !manual;
      release.disabled = state.controlPending || control?.state !== 'manual' || control?.cancellation_pending === true;
    }
    if (share) share.disabled = state.controlPending || manual || st?.localControlHold === true;
    const hint = $('ffl-setup-hint');
    if (hint) hint.hidden = !state.setup || state.setup.completed === true;
    const openSetupBtn = $('ffl-setup-open');
    if (openSetupBtn) openSetupBtn.classList.toggle('primary', Boolean(state.setup && !state.setup.completed));
  }

  async function changeHudMode(mode) {
    if (!['automatic', 'hybrid', 'native'].includes(mode)) return;
    try {
      statusText('Aplicando modo ' + modeLabel(mode) + '…');
      const sid = activeSessionId();
      const result = await request('POST', '/axx-api/live/engine/mode', {
        mode, live_session_id: sid || undefined
      });
      await refreshEngine();
      syncHud();
      if (result?.session_applied?.native_started) detail('Modo actualizado; Native Live activo en la misma sesión.');
      else if (result?.session_applied?.native_reason) detail('Modo actualizado; ' + (result.session_applied.native_reason === 'HYBRID_DEFAULT' ? 'sigo en Hybrid.' : 'Native Live no disponible (' + result.session_applied.native_reason + '); sigo en Hybrid.'));
      else detail('Modo de inteligencia actualizado. Conservo la misma conversación y autoridad.');
    } catch (error) {
      detail(String(error?.message || error).slice(0, 220));
      await refreshEngine();
      syncHud();
    }
  }

  function toggleMic() {
    const st = liveState();
    if (!st || !st.active) { detail('Inicia LIVE para usar el micrófono.'); return; }
    const track = st.stream?.getAudioTracks?.()[0];
    if (!track || track.readyState === 'ended') {
      if (Axx.companion?.data?.prefs?.mutedAll) { detail('Desactiva el silencio global para abrir el micrófono.'); return; }
      // Reopen through the existing resume path: same session and context, verified actions are not repeated.
      // After «Tomar control» there is no session to resume, so this starts a clean one.
      detail('Volviendo a abrir el micrófono…');
      void (async () => { try { await live()?.stop?.('mic_reopen'); await live()?.start?.({ resume: true, openMic: true }); } catch {} syncHud(); })();
      return;
    }
    st.micMuted = !st.micMuted;
    try { track.enabled = !st.micMuted; } catch {}
    live()?.refreshHud?.();
    syncHud();
    detail(st.micMuted ? 'Micrófono silenciado localmente.' : 'Micrófono reactivado. Te escucho.');
  }

  async function toggleReplyMute() {
    const st = liveState();
    if (!st) return;
    const next = !(st.replyMuted || st.profile?.tts?.silent_mode === true);
    live()?.setReplyMuted?.(next);
    st.replyMuted = next;
    if (st.profile) st.profile = { ...st.profile, tts: { ...(st.profile.tts || {}), silent_mode: next } };
    if (st.active && typeof live()?.sendControl === 'function') {
      live().sendControl(next ? 'reply.mute' : 'reply.unmute');
    }
    try {
      await request('POST', '/axx-api/live/profile', {
        patch: { tts: { silent_mode: next } }, reason: 'hud_reply_mute',
        ...(st.active && activeSessionId() ? { live_session_id: activeSessionId() } : {})
      });
    } catch {}
    syncHud();
    detail(next ? 'Respuestas silenciadas en Hybrid y Native Live.' : 'Respuesta reactivada.');
  }

  async function sendHudText() {
    const st = liveState();
    const input = $('ffl-text-input');
    const text = String(input?.value || '').trim();
    if (!st || !st.active || !activeSessionId()) { detail('Inicia LIVE para escribir a Axx.'); return; }
    if (!text) return;
    if (st.localControlHold || st.session?.manual_mode === true) { detail('Tienes el control: AXX no actúa. Pulsa «Abrir micrófono» para devolvérselo y vuelve a enviar.'); return; }
    const sid = activeSessionId();
    const send = $('ffl-text-send');
    if (send?.disabled) return;
    const previous = state.pendingMessage;
    if (previous && previous.sid === sid && previous.text === text) return;
    const pending = state.pendingMessage = { sid, text };
    // A new correction must be sendable while the previous receipt is in flight.
    if (send && !st.turnAck) send.disabled = true;
    try {
      const sent = await live()?.sendText?.(text);
      if (sid !== activeSessionId() || state.pendingMessage !== pending || input?.value.trim() !== text) return;
      if (!sent) throw new Error('Envío sin confirmación. El texto se conserva; revisa la sesión antes de volver a enviar.');
      if (input && input.value.trim() === text) input.value = '';
      if (!st.turnAck) detail('Texto enviado a la misma sesión LIVE.');
    } catch (error) {
      detail(String(error?.message || error).slice(0, 220));
    } finally {
      if (state.pendingMessage === pending) {
        state.pendingMessage = null;
        if (send) send.disabled = false;
      }
    }
  }

  async function takeoverControl() {
    const st = liveState();
    const sid = activeSessionId();
    if (!st || !st.active || !sid || state.controlPending) return;
    state.controlPending = true;
    live()?.holdControlLocally?.();
    syncHud();
    try {
      const result = await request('POST', '/axx-api/live/control', {
        live_session_id: sid, message: { type: 'control.takeover' }
      });
      if (sid !== activeSessionId() || !st.active) return;
      if (!live()?.applyControlSnapshot?.(result?.session))
        throw new Error('No se recibió una confirmación vigente del control manual. La entrada local permanece detenida.');
      if (result.ok !== true || result.result?.state !== 'manual')
        detail('Entrada local detenida. La detención del escritorio requiere comprobación; pulsa «Comprobar control manual».');
    } catch (error) {
      if (sid === activeSessionId()) detail(String(error?.message || error).slice(0, 220));
    } finally { state.controlPending = false; syncHud(); }
  }

  async function releaseControl() {
    const st = liveState(), sid = activeSessionId(), session = st?.session;
    if (!st?.active || !sid || state.controlPending || session?.manual_mode !== true
        || session.control?.state !== 'manual' || session.control?.cancellation_pending === true
        || !Number.isInteger(session.control?.epoch) || !Number.isInteger(session.generation)) return;
    state.controlPending = true;
    syncHud();
    try {
      // This button is the owner's explicit release action; no automatic retries.
      const result = await request('POST', '/axx-api/live/control', { live_session_id: sid,
        message: { type: 'control.release', owner_confirmed: true,
          takeover_epoch: session.control.epoch, generation: session.generation } });
      if (sid !== activeSessionId() || !st.active) return;
      if (!live()?.applyControlSnapshot?.(result?.session) || result.ok !== true)
        throw new Error('El control manual continúa. Comprueba las autorizaciones y vuelve a intentarlo.');
    } catch (error) {
      if (sid === activeSessionId()) detail(String(error?.message || error).slice(0, 220));
    } finally { state.controlPending = false; syncHud(); }
  }

  async function shareScreen() {
    const st = liveState();
    if (!st || !st.active || !activeSessionId()) { detail('Inicia LIVE para compartir la ventana autorizada.'); return; }
    const currently = Boolean(st.screenShared || st.session?.screen_shared);
    if (currently) {
      try {
        const result = await request('POST', '/axx-api/live/session/share', {
          live_session_id: activeSessionId(), enabled: false
        });
        if (!result?.ok) throw new Error('No se pudo detener la captura.');
        st.screenShared = false;
        if (st.session) st.session.screen_shared = false;
        syncHud();
        detail('Captura detenida. No se enviarán más imágenes de la ventana.');
      } catch (error) {
        detail(String(error?.message || error).slice(0, 220));
      }
      return;
    }
    const profile = st.profile || {};
    const privacy = profile.native_live?.privacy || {};
    if (privacy.send_screen !== true || privacy.consent_confirmed !== true) {
      detail('Compartir ventana requiere consentimiento en Ajustes > Visión. Aún no se envía ninguna imagen.');
      void openSettings('vision');
      return;
    }
    try {
      const shared = await request('POST', '/axx-api/live/session/share', {
        live_session_id: activeSessionId(), enabled: true
      });
      if (!shared?.ok) throw new Error('El servidor denegó la captura: falta consentimiento vigente.');
      st.screenShared = true;
      if (st.session) st.session.screen_shared = true;
      syncHud();
      const result = await request('POST', '/axx-api/live/perceive', {
        live_session_id: activeSessionId(), mode: 'interaction', capture: true
      });
      detail(result?.sampled === true
        ? 'Ventana autorizada compartida. Pulsa «Dejar de compartir» para detener la captura.'
        : 'Captura autorizada, pero no se obtuvo imagen de la ventana.');
    } catch (error) {
      detail(String(error?.message || error).slice(0, 220));
    }
  }

  // -------------------------------------------------------------------------
  // Data refresh
  // -------------------------------------------------------------------------
  async function refreshEngine() {
    try {
      const [engine, setup] = await Promise.all([
        request('GET', '/axx-api/live/engine').catch(() => null),
        request('GET', '/axx-api/live/setup').catch(() => null)
      ]);
      if (engine && typeof engine === 'object') state.engine = engine;
      if (setup && typeof setup === 'object' && setup.setup) state.setup = setup;
      syncHud();
    } catch {}
  }

  async function refreshReadiness() {
    try {
      const readiness = await request('GET', '/axx-api/live/readiness' + (conversationId() ? '?conversation_id=' + encodeURIComponent(conversationId()) : ''));
      if (readiness && typeof readiness === 'object') state.readiness = readiness;
    } catch {}
    return state.readiness;
  }

  async function loadDevices() {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) { state.devices = []; return state.devices; }
      const all = await navigator.mediaDevices.enumerateDevices();
      state.devices = all.filter(d => d.kind === 'audioinput' || d.kind === 'audiooutput')
        .map((d, i) => ({ kind: d.kind, deviceId: d.deviceId || '', label: d.label || (d.kind === 'audioinput' ? 'Micrófono ' + (i + 1) : 'Salida ' + (i + 1)) }));
    } catch { state.devices = []; }
    return state.devices;
  }
  function deviceOptions(kind, selected) {
    const rows = state.devices.filter(d => d.kind === kind);
    const current = selected || 'auto';
    const opts = ['<option value="auto"' + (current === 'auto' ? ' selected' : '') + '>Automático (detectar)</option>'];
    rows.forEach((d, i) => {
      const value = esc(d.label || d.deviceId || ('Dispositivo ' + (i + 1)));
      opts.push('<option value="' + value + '"' + (current === value ? ' selected' : '') + '>' + esc(d.label || value) + '</option>');
    });
    if (current !== 'auto' && !rows.some(d => (d.label || d.deviceId) === current)) {
      opts.push('<option value="' + esc(current) + '" selected>' + esc(current) + '</option>');
    }
    return opts.join('');
  }

  // -------------------------------------------------------------------------
  // Setup wizard (3 pasos)
  // -------------------------------------------------------------------------
  function ensureWizard() {
    if ($('ffl-setup-wizard')) return;
    const dialog = document.createElement('section');
    dialog.id = 'ffl-setup-wizard';
    dialog.className = 'ffl-dialog ffl-setup-wizard';
    dialog.hidden = true;
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'ffl-wizard-title');
    dialog.innerHTML = `
      <div class="ffl-dialog-head">
        <div><span class="ffl-kicker">PRIMERA CONFIGURACIÓN</span><h3 id="ffl-wizard-title">Preparar AXX LIVE una sola vez</h3></div>
        <button type="button" class="ffl-dialog-close" data-wizard-action="close" aria-label="Cerrar configuración inicial">×</button>
      </div>
      <ol class="ffl-wizard-steps" id="ffl-wizard-steps"></ol>
      <div class="ffl-wizard-body" id="ffl-wizard-body"></div>
      <p class="ffl-dialog-status" id="ffl-wizard-status" role="status" aria-live="polite"></p>
      <div class="ffl-dialog-actions">
        <button type="button" data-wizard-action="back" id="ffl-wizard-back">Atrás</button>
        <button type="button" class="primary" data-wizard-action="save-step" id="ffl-wizard-next">Guardar y continuar</button>
      </div>`;
    document.body.append(dialog);
    dialog.addEventListener('click', event => {
      const button = event.target.closest?.('[data-wizard-action]');
      if (!button) return;
      void wizardAction(button.getAttribute('data-wizard-action'));
    });
    dialog.addEventListener('change', event => {
      const target = event.target;
      if (!target?.id) return;
      if (target.id === 'wiz-send-screen' && target.checked) {
        const consent = $('wiz-consent');
        if (consent) consent.checked = true;
      }
    });
  }

  async function openSetup(step) {
    ensureWizard();
    if (step) state.wizardStep = step;
    state.status = '';
    await Promise.all([refreshEngine(), refreshReadiness(), loadDevices()]);
    const dialog = $('ffl-setup-wizard');
    dialog.hidden = false;
    renderWizard();
    dialog.querySelector('#ffl-wizard-next')?.focus({ preventScroll: true });
  }

  function renderWizard() {
    const setup = state.setup?.setup || {};
    const readiness = state.readiness || {};
    const steps = state.setup?.steps || [
      { step: 1, label: 'Inteligencia' }, { step: 2, label: 'Voz y percepción' }, { step: 3, label: 'Autoridad' }];
    const stepsEl = $('ffl-wizard-steps');
    if (stepsEl) {
      stepsEl.innerHTML = steps.map(s => `<li class="${s.step === state.wizardStep ? 'is-current' : ''}${s.completed ? ' is-done' : ''}" data-step="${s.step}"><span>${s.step}</span>${esc(s.label)}</li>`).join('');
    }
    const body = $('ffl-wizard-body');
    if (!body) return;
    const detected = (readiness.components || []).map(c => `<li data-status="${esc(c.status)}"><strong>${esc(c.label)}</strong><span>${esc(c.detail || '')}</span></li>`).join('');
    const vaultState = String(state.engine?.native_live?.vault_state || state.readiness?.native_live?.vault_state || 'UNKNOWN');
    const vaultReady = vaultState === 'READY';
    if (state.wizardStep === 1) {
      body.innerHTML = `
        <p class="ffl-hint">AXX ya detectó proveedores, modelos, ASR, voces, Laya, Gemini, captura, monitores, permisos y recursos. Solo decide lo que requiere tu intervención.</p>
        <ul class="ffl-detected">${detected}</ul>
        <div class="ffl-form-grid">
          <label class="ffl-check"><input type="checkbox" id="wiz-systemone" ${setup.systemone_mode === 'laya' ? 'checked' : ''}> Activar Laya cuando esté disponible (opcional; si falla, REFLEX continúa)</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-native-enabled" ${(state.engine?.native_live?.profile?.enabled === true || Boolean(setup.native_usage_authorized)) ? 'checked' : ''}> Preparar Native Live (no se conecta hasta autorizar y dar consentimiento)</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-native-usage" ${(state.profile?.native_live?.budget?.owner_usage_authorized === true || state.engine?.native_live?.profile?.budget?.owner_usage_authorized === true || state.profile?.native_live?.budget?.paid_usage_authorized === true) ? 'checked' : ''}> Autorizo usar Gemini Live con topes locales (sin compra automática; el plan real no es verificable por API)</label>
          <p class="ffl-hint" id="wiz-vault-state">${vaultReady
            ? 'Credencial Gemini detectada en Vault (READY). No necesitas volver a pegar la API Key; puedes verificar la credencial existente directamente.'
            : 'Aún no hay credencial Gemini en Vault. Pega la API Key solo si vas a conectar Gemini Live; se guarda cifrada en Vault.'}</p>
          <label>${vaultReady ? 'Reemplazar Gemini API Key (opcional; déjalo vacío para usar la de Vault)' : 'Gemini API Key (solo si vas a conectar Native Live)'}<input type="password" id="wiz-gemini-key" autocomplete="off" placeholder="${vaultReady ? 'Vacío = verificar la credencial existente en Vault' : 'Se guarda cifrada en Vault, nunca en el perfil'}"></label>
          <label>Modelo Gemini detectado / Live<input type="text" id="wiz-gemini-model" value="gemini-live-1" autocomplete="off"></label>
          <div class="ffl-inline"><button type="button" data-wizard-action="connect-gemini" id="ffl-wizard-gemini-btn">${vaultReady ? 'Verificar credencial Gemini de Vault' : 'Conectar Gemini con Vault'}</button><span class="ffl-hint">${vaultReady ? 'No vuelve a pedir la API Key; verifica autenticación y modelo contra el catálogo real.' : 'No verifica créditos GDP ni realiza llamadas facturables.'}</span></div>
        </div>
        <p class="ffl-hint">El motor operativo principal sigue siendo Ollama Cloud; REFLEX ejecuta órdenes deterministas y Native Live es opcional.</p>`;
    } else if (state.wizardStep === 2) {
      body.innerHTML = `
        <p class="ffl-hint">Dispositivos detectados en este equipo. La prueba usa el micrófono solo mientras la ejecutas.</p>
        <ul class="ffl-detected">${detected}</ul>
        <div class="ffl-form-grid">
          <label>Micrófono<select id="wiz-input-device">${deviceOptions('audioinput', setup.input_device)}</select></label>
          <label>Salida<select id="wiz-output-device">${deviceOptions('audiooutput', setup.output_device)}</select></label>
          <label>Voz para Hybrid<select id="wiz-voice"><option value="moss"${setup.voice === 'moss' || !setup.voice ? ' selected' : ''}>MOSS (personalizada)</option><option value="piper"${setup.voice === 'piper' ? ' selected' : ''}>Piper (ligera)</option><option value="auto"${setup.voice === 'auto' ? ' selected' : ''}>Automática</option></select></label>
          <label>Respaldo<select id="wiz-voice-fallback"><option value="piper"${setup.voice_fallback !== 'none' ? ' selected' : ''}>Piper</option><option value="none"${setup.voice_fallback === 'none' ? ' selected' : ''}>Sin respaldo</option></select></label>
          <label>Idioma<input type="text" id="wiz-language" value="${esc(setup.language || 'es-DO')}" maxlength="16"></label>
          <label class="ffl-check"><input type="checkbox" id="wiz-aec" ${setup.aec_verified ? 'checked' : ''}> Cancelación de eco disponible</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-mic-verified" ${setup.mic_verified ? 'checked' : ''}> Micrófono comprobado</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-voice-test" ${setup.voice_test_passed ? 'checked' : ''}> Voz probada</label>
          <div class="ffl-inline"><button type="button" data-wizard-action="test-mic">Probar micrófono</button><button type="button" data-wizard-action="test-voice">Probar voz</button></div>
          <label class="ffl-check"><input type="checkbox" id="wiz-send-screen" ${setup.privacy?.screen_share_default ? 'checked' : ''}> Permitir compartir pantalla con Native Live (consentimiento)</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-consent" ${setup.privacy?.native_consent_confirmed ? 'checked' : ''}> Confirmo el consentimiento para enviar audio/video a Gemini Live cuando yo lo active</label>
        </div>
        <p class="ffl-hint">Compartir pantalla permanece desactivado por defecto; puedes cambiarlo en cualquier momento.</p>`;
    } else {
      const personal = state.setup?.profile || {};
      body.innerHTML = `
        <p class="ffl-hint">Perfil recomendado: <strong>${esc(personal.name || 'AXX LIVE — PERSONAL')}</strong> · ${esc(personal.preset || 'P6')} · ${esc(personal.initiative || 'I2')} · estado <strong>${esc(personal.status || 'PENDING_OWNER_ACCEPTANCE')}</strong>.</p>
        <div class="ffl-authority-grid">
          <div><h4>Puede observar</h4><p>Ventana autorizada, pantalla cuando compartes, contexto LIVE y percepción adaptativa.</p></div>
          <div><h4>Puede ejecutar</h4><p>REFLEX y comandos tipados dentro del perfil aceptado; Computer Use, Magic Pen, Cua y segundo plano según permisos vigentes.</p></div>
          <div><h4>Límites</h4><p>Compras automáticas deshabilitadas; reserva AX Connect 30 %; créditos GDP no se consumen hasta verificar elegibilidad.</p></div>
          <div><h4>Exclusiones</h4><p>Gestores de contraseñas excluidos por defecto; puedes revisar y revocar en Autorizaciones.</p></div>
        </div>
        <div class="ffl-form-grid">
          <label>Iniciativa<select id="wiz-initiative"><option value="I0"${setup.initiative === 'I0' ? ' selected' : ''}>I0 · mínima</option><option value="I1"${setup.initiative === 'I1' ? ' selected' : ''}>I1 · baja</option><option value="I2"${setup.initiative === 'I2' || !setup.initiative ? ' selected' : ''}>I2 · recomendada</option><option value="I3"${setup.initiative === 'I3' ? ' selected' : ''}>I3 · alta</option><option value="I4"${setup.initiative === 'I4' ? ' selected' : ''}>I4 · máxima</option></select></label>
          <label>Duración máxima de sesión Native (min)<input type="number" min="1" max="60" id="wiz-session-minutes" value="${esc(state.engine?.native_live?.profile?.budget?.max_session_minutes || 10)}"></label>
          <label class="ffl-check"><input type="checkbox" id="wiz-exclusions" ${setup.exclusions_ack ? 'checked' : ''}> Revisé las exclusiones y límites de PERSONAL</label>
          <label class="ffl-check"><input type="checkbox" id="wiz-accept-personal" ${setup.acceptance_ref ? 'checked' : ''}> Revisé PERSONAL para aceptarlo explícitamente</label>
          <label>Referencia de revisión<input type="text" id="wiz-acceptance-ref" value="${esc(setup.acceptance_ref || '')}" placeholder="Ej.: owner-setup-review-2026-12-18" autocomplete="off"></label>
          <div class="ffl-inline"><button type="button" data-wizard-action="open-auth">Abrir Autorizaciones y aceptar PERSONAL</button><span class="ffl-hint">La aceptación efectiva ocurre allí, con tu confirmación; este asistente no concede permisos.</span></div>
        </div>`;
    }
    const back = $('ffl-wizard-back');
    const next = $('ffl-wizard-next');
    if (back) back.disabled = state.wizardStep <= 1 || state.wizardBusy;
    if (next) {
      next.disabled = state.wizardBusy;
      next.textContent = state.wizardStep >= 3 ? 'Finalizar configuración' : 'Guardar y continuar';
    }
    statusText(state.status || '');
  }

  function wizardData() {
    const step = state.wizardStep;
    if (step === 1) {
      const data = {
        provider: 'ollama_cloud', auto_model: true, reflex: true,
        systemone_mode: $('wiz-systemone')?.checked ? 'laya' : 'off',
        systemone_enabled: Boolean($('wiz-systemone')?.checked),
        native_audiovisual: 'optional',
        native_enabled: Boolean($('wiz-native-enabled')?.checked),
        native_usage_authorized: Boolean($('wiz-native-usage')?.checked),
        fast_model: 'deepseek-v4.1-flash:1214', reasoning_model: 'mimo-v2.6-pro'
      };
      return data;
    }
    if (step === 2) {
      return {
        language: $('wiz-language')?.value || 'es-DO',
        voice: $('wiz-voice')?.value || 'moss',
        voice_fallback: $('wiz-voice-fallback')?.value || 'piper',
        input_device: $('wiz-input-device')?.value || 'auto',
        output_device: $('wiz-output-device')?.value || 'auto',
        aec_available: Boolean($('wiz-aec')?.checked),
        mic_verified: Boolean($('wiz-mic-verified')?.checked),
        speaker_verified: Boolean($('wiz-voice-test')?.checked),
        voice_test_passed: Boolean($('wiz-voice-test')?.checked),
        send_screen: Boolean($('wiz-send-screen')?.checked),
        consent_confirmed: Boolean($('wiz-consent')?.checked)
      };
    }
    const data = {
      initiative: $('wiz-initiative')?.value || 'I2',
      session_minutes: Number($('wiz-session-minutes')?.value) || 10,
      exclusions_ack: Boolean($('wiz-exclusions')?.checked)
    };
    if ($('wiz-accept-personal')?.checked) {
      data.accept_personal = true;
      data.owner_confirmed = true;
      data.acceptance_ref = String($('wiz-acceptance-ref')?.value || '').trim();
    }
    return data;
  }

  async function wizardAction(action) {
    if (state.wizardBusy) return;
    const dialog = $('ffl-setup-wizard');
    if (action === 'close') { if (dialog) dialog.hidden = true; return; }
    if (action === 'open-auth') {
      try { Axx.freefallLive?.openAuthorizationCenter?.(); detail('Revisa y acepta AXX LIVE — PERSONAL en Autorizaciones.'); } catch {}
      return;
    }
    if (action === 'test-mic') {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error('Micrófono no disponible en este entorno.');
        const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
        const track = stream.getAudioTracks()[0];
        const settings = track?.getSettings?.() || {};
        const aec = settings.echoCancellation === true;
        if ($('wiz-aec')) $('wiz-aec').checked = aec;
        if ($('wiz-mic-verified')) $('wiz-mic-verified').checked = true;
        try { stream.getTracks().forEach(t => t.stop()); } catch {}
        statusText(aec ? 'Micrófono comprobado; cancelación de eco confirmada.' : 'Micrófono comprobado; cancelación de eco no confirmada (full-duplex se degrada).');
      } catch (error) {
        if ($('wiz-mic-verified')) $('wiz-mic-verified').checked = false;
        statusText('No se pudo probar el micrófono: ' + String(error?.message || error).slice(0, 160));
      }
      return;
    }
    if (action === 'test-voice') {
      try {
        const phrase = 'Hola, soy Axx. Estoy listo para ayudarte.';
        const synth = window.speechSynthesis;
        if (synth && typeof SpeechSynthesisUtterance === 'function') {
          const utterance = new SpeechSynthesisUtterance(phrase);
          utterance.lang = ($('wiz-language')?.value || 'es-DO').replace('-', '_');
          utterance.rate = 1; utterance.volume = 0.8;
          synth.cancel(); synth.speak(utterance);
          if ($('wiz-voice-test')) $('wiz-voice-test').checked = true;
          statusText('Prueba de voz enviada al altavoz. Confirma que la escuchaste.');
        } else if (Axx.companion?.say) {
          await Axx.companion.say(phrase);
          if ($('wiz-voice-test')) $('wiz-voice-test').checked = true;
          statusText('Prueba de voz enviada.');
        } else {
          statusText('No hay motor de voz de prueba disponible en este entorno; no marco la voz como verificada.');
        }
      } catch (error) {
        if ($('wiz-voice-test')) $('wiz-voice-test').checked = false;
        statusText('No se pudo probar la voz: ' + String(error?.message || error).slice(0, 160));
      }
      return;
    }
    if (action === 'connect-gemini') {
      const key = String($('wiz-gemini-key')?.value || '').trim();
      const model = String($('wiz-gemini-model')?.value || 'gemini-live-1').trim();
      if (!model) { statusText('Indica el modelo de Gemini.'); return; }
      state.wizardBusy = true; renderWizard();
      try {
        const payload = { model, name: 'gemini' };
        if (key) payload.api_key = key;
        const result = await request('POST', '/axx-api/live/setup/gemini', payload);
        if ($('wiz-gemini-key')) $('wiz-gemini-key').value = '';
        if (result?.verified) {
          if ($('wiz-native-enabled')) $('wiz-native-enabled').checked = true;
          const source = result.existing_credential_reused ? 'Credencial existente en Vault (' : 'Credencial guardada cifrada en Vault (';
          const detail = source + String(result.connection || 'gemini') + '). Autenticación verificada: ' +
            String(result.models_count || 0) + ' modelos reales; ' + (result.model_available ? String(result.model || model) + ' disponible.' : 'modelo ' + String(result.model || model) + ' no listado.') +
            ' El plan/facturación sigue sin verificarse por API.';
          statusText(detail);
        } else if (result?.auth_error) {
          statusText((result.stored === false ? 'No se guardó la credencial' : 'Credencial guardada en Vault') +
            ', la verificación falló (' + String(result.auth_error) +
            (result.http_status ? ' HTTP ' + result.http_status : '') + ')' +
            (result.auth_message ? ': ' + String(result.auth_message).slice(0, 140) : '') + '. Revisa la API Key.');
        } else if (result?.stored === false) {
          statusText('La credencial no se guardó: ' + String(result?.note || 'verificación no completada'));
        } else {
          statusText('Credencial guardada cifrada en Vault' + (result?.connection ? ' (' + result.connection + ')' : '') + '. Sin verificación de red en este entorno.');
        }
        await Promise.all([refreshEngine(), refreshReadiness()]);
      } catch (error) {
        statusText('No se pudo conectar ni verificar la credencial: ' + String(error?.message || error).slice(0, 180));
      } finally {
        state.wizardBusy = false;
        renderWizard();
      }
      return;
    }
    if (action === 'back') {
      if (state.wizardStep > 1) { state.wizardStep -= 1; state.status = ''; renderWizard(); }
      return;
    }
    if (action === 'save-step') {
      state.wizardBusy = true; renderWizard();
      try {
        const result = await request('POST', '/axx-api/live/setup/step', { step: state.wizardStep, data: wizardData() });
        state.status = (result?.warnings || []).join(' ') || 'Paso guardado.';
        await refreshEngine();
        if (state.wizardStep < 3) {
          state.wizardStep += 1;
          await refreshReadiness();
        } else {
          await refreshReadiness();
          detail('Configuración inicial completada. Pulsa LIVE para comenzar; PERSONAL sigue pendiente de tu aceptación en Autorizaciones.');
          if (dialog) dialog.hidden = true;
        }
      } catch (error) {
        state.status = 'No se pudo guardar: ' + String(error?.message || error).slice(0, 200);
      } finally {
        state.wizardBusy = false;
        renderWizard();
      }
    }
  }

  // -------------------------------------------------------------------------
  // Settings center (9 secciones)
  // -------------------------------------------------------------------------
  const TABS = [
    ['general', 'General'], ['intelligence', 'Inteligencia'], ['voice', 'Voz'],
    ['captions', 'Subtítulos'], ['vision', 'Visión'], ['actions', 'Acciones'], ['autonomy', 'Autonomía'],
    ['economy', 'Economía'], ['performance', 'Rendimiento'], ['diagnostics', 'Diagnóstico']
  ];

  function ensureSettings() {
    if ($('ffl-settings-center')) return;
    const dialog = document.createElement('section');
    dialog.id = 'ffl-settings-center';
    dialog.className = 'ffl-dialog ffl-settings-center';
    dialog.hidden = true;
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-labelledby', 'ffl-settings-title');
    dialog.innerHTML = `
      <div class="ffl-dialog-head">
        <div><span class="ffl-kicker">CENTRO DE CONFIGURACIÓN LIVE</span><h3 id="ffl-settings-title">Ajustes de AXX LIVE</h3></div>
        <button type="button" class="ffl-dialog-close" data-settings-action="close" aria-label="Cerrar ajustes">×</button>
      </div>
      <nav class="ffl-settings-tabs" id="ffl-settings-tabs" role="tablist" aria-label="Secciones de configuración LIVE"></nav>
      <div class="ffl-settings-body" id="ffl-settings-body"></div>
      <p class="ffl-dialog-status" id="ffl-settings-status" role="status" aria-live="polite"></p>
      <div class="ffl-dialog-actions">
        <button type="button" data-settings-action="close">Cerrar</button>
        <button type="button" class="primary" data-settings-action="save" id="ffl-settings-save">Guardar cambios</button>
      </div>`;
    document.body.append(dialog);
    new ResizeObserver(() => { void Axx.app?.updateHitMap?.(); }).observe(dialog);
    dialog.addEventListener('input', event => {
      if (event.target.closest('#ffl-caption-controls')) {
        saveCaptions();
        return;
      }
      if (!['ffl-model-search', 'ffl-model-source'].includes(event.target.id)) return;
      const query = $('ffl-model-search').value.trim().toLowerCase();
      const group = $('ffl-model-source').value;
      const select = $('ffl-live-model');
      let count = 0;
      for (const option of select.options) {
        if (!/^\d+$/.test(option.value)) continue;
        const row = state.liveModels.rows[Number(option.value)];
        option.hidden = (group !== 'all' && row.source !== group) || !option.text.toLowerCase().includes(query);
        if (!option.hidden) count++;
      }
      $('ffl-model-count').textContent = count === 1 ? '1 opción' : count + ' opciones';
    });
    dialog.addEventListener('click', event => {
      const tab = event.target.closest?.('[data-settings-tab]');
      if (tab) { state.activeTab = tab.getAttribute('data-settings-tab'); state.status = ''; renderSettings(); return; }
      const action = event.target.closest?.('[data-settings-action]');
      if (!action) return;
      const name = action.getAttribute('data-settings-action');
      if (name === 'caption-reset') { Axx.liveCaptions.save(Axx.liveCaptions.defaults); renderSettings(); }
      else if (name === 'close') { dialog.hidden = true; state.settingsOpen = false; }
      else if (name === 'save') void saveSettings();
      else if (name === 'repair') void runRepair();
      else if (name === 'settle-budget') void settleBudget(action);
      else if (name === 'open-auth') { try { Axx.freefallLive?.openAuthorizationCenter?.(); } catch {} }
      else if (name === 'test-voice') testVoiceSettings();
      else if (name === 'fast-voice') { $('chat-live-fast-voice')?.click(); }
      else if (name === 'one-touch-profile' || name === 'check-repair') { dialog.hidden = true; state.settingsOpen = false; Axx.diveSetup?.open({ tab: name === 'check-repair' ? 'diagnostics' : 'setup' }); }
      else if (name === 'open-setup') { dialog.hidden = true; state.settingsOpen = false; void openSetup(); }
    });
  }

  // Models that can answer LIVE, read fresh each time Settings opens (subscription, API, local).
  // The lightest one that works is recommended; any ready one can be chosen; nothing is invented.
  async function loadLiveModels() {
    const get = path => request('GET', '/axx-api/' + path).catch(() => null);
    const [rank, local, usage, cloud, saved] = await Promise.all([
      get('intelligence/ranking'), get('ollama/models'), get('connect/usage?provider=codex'),
      get('live/providers'), get('providers')]);
    const configured = new Map((saved?.providers || []).map(p => [p.name, p]));
    const entries = (rank?.entries || []).filter(e => e.connection?.configured && e.model);
    const valid = value => typeof value === 'string' && value.length <= 120 && !!value.trim();
    const listed = cloud?.api_probe?.ok && Array.isArray(cloud.api_probe.models)
      ? new Set(cloud.api_probe.models.filter(m => valid(m) && /^[A-Za-z0-9_.:/-]{2,120}$/.test(m))) : null;
    const localModels = new Map((local?.models || []).map(m => [typeof m === 'string' ? m : m.name || m.model, m]));
    const states = { disabled: 'conexión desactivada', missing_key: 'falta la clave', cooldown: 'en espera' };
    const rows = [];
    const localProfiles = entries.filter(e => e.kind === 'ollama' ||
      /^http:\/\/(127\.0\.0\.1|localhost):11434(?:\/|$)/.test(e.connection.base_url || ''));
    const mainLocal = localProfiles.find(e => e.availability?.ready);
    const seen = new Set();
    for (const e of entries) {
      const profile = configured.get(e.provider) || {};
      if (profile.candidate_only) continue;
      const loc = localProfiles.includes(e), live = e.recommendations?.live || {};
      const source = loc ? 'local' : e.kind === 'ollama_cloud' ? 'cloud' : 'api';
      const unavailable = !e.availability?.ready ? (states[e.availability?.state] || 'no disponible')
        : live.eligible === false ? 'no declara conversación' : '';
      const models = new Set([e.model, ...(profile.fallback_models || [])].filter(valid));
      if (source === 'cloud' && listed) for (const id of listed) models.add(id);
      if (e === mainLocal && local?.available) for (const id of localModels.keys()) {
        if (valid(id) && !localProfiles.some(other => other.model === id)) models.add(id);
      }
      for (const model of models) {
        const identity = JSON.stringify([e.provider, model]);
        if (seen.has(identity)) continue;
        seen.add(identity);
        const record = localModels.get(model);
        const blocked = unavailable || (loc && !local?.available ? 'Ollama local no está abierto'
          : loc && !record ? 'no instalado'
          : loc && (record?.remote || /[:-]cloud$/i.test(model)) ? 'alias remoto · usa Ollama Cloud'
          : loc && record?.declared && !record.capabilities?.includes('completion') ? 'sin conversación'
          : source === 'cloud' && listed && !listed.has(model) ? 'fuera del catálogo' : '');
        rows.push({ connection: e.provider, kind: e.kind || (loc ? 'ollama' : 'api'), source, local: loc,
          model, blocked, score: model === e.model ? Number(live.score) || 0 : -1,
          ms: model === e.model ? e.performance?.avg_ms ?? null : null });
      }
    }
    rows.sort((a, b) => Number(!!a.blocked) - Number(!!b.blocked) || b.score - a.score ||
      a.connection.localeCompare(b.connection) || a.model.localeCompare(b.model));
    const windows = (usage?.windows || []).map(w => Number(w?.remaining_percent)).filter(Number.isFinite);
    const left = windows.length ? Math.min(...windows) : null, reserve = usage?.personal_reserve_percent ?? 30;
    state.liveModels = {
      rows, recommended: rows.find(r => !r.blocked) || null,
      subscription: !usage || usage.available === false ? 'sin conexión' : left !== null && left <= reserve
        ? `protegida: queda ${left} %, tu reserva es ${reserve} %` : 'se respeta la elección manual del chat en automático'
    };
  }
  function liveModelLabel(r) {
    return `${r.model} · ${r.local ? 'local · ' + r.connection : r.connection}${r.ms ? ' · ' + (r.ms / 1000).toFixed(1) + ' s' : ''}`;
  }
  function liveModelSection(profile) {
    const lm = state.liveModels || { rows: [], recommended: null };
    const prov = profile.provider || {};
    const manual = prov.auto_model === false ? { connection: prov.connection, model: prov.manual_model } : null;
    let current = manual ? lm.rows.findIndex(r => r.connection === manual.connection && r.model === manual.model) : -1;
    const opts = [`<option value="auto"${manual ? '' : ' selected'}>Automático (Ollama Cloud)</option>`];
    lm.rows.forEach((r, i) => opts.push(`<option value="${i}"${i === current ? ' selected' : ''}${r.blocked && i !== current ? ' disabled' : ''}>${esc(liveModelLabel(r))}${r === lm.recommended ? ' · mínimo recomendado' : ''}${r.blocked ? ' — ' + esc(r.blocked) : ''}</option>`));
    if (manual && current < 0) opts.push(`<option value="keep" selected>${esc(manual.model + ' · ' + manual.connection)} — no disponible ahora</option>`);
    opts.push(`<option value="" disabled>Suscripción de ChatGPT — ${esc(lm.subscription || 'sin lectura')}</option>`);
    const rec = lm.recommended;
    return `
        <h4>Modelo que responde en LIVE</h4>
        <div class="ffl-model-filter">
          <label>Origen<select id="ffl-model-source"><option value="all">Todos</option><option value="cloud">Ollama Cloud</option><option value="local">Ollama local</option><option value="api">Otras API</option></select></label>
          <label>Buscar<input type="search" id="ffl-model-search" placeholder="Modelo o conexión" autocomplete="off"></label>
          <span id="ffl-model-count" role="status">${lm.rows.length} opciones</span>
        </div>
        <label>Modelo<select id="ffl-live-model">${opts.join('')}</select></label>
        <p class="ffl-hint">${rec ? 'Mínimo recomendado: <strong>' + esc(liveModelLabel(rec)) + '</strong>. La selección manual fija el modelo de conversación de LIVE. La visión requiere autorización independiente.' : 'No hay ningún modelo listo para conversar. Activa una conexión o abre Ollama local.'}</p>`;
  }

  async function openSettings(tab) {
    ensureSettings();
    state.activeTab = TABS.some(t => t[0] === tab) ? tab : 'general';
    state.status = '';
    await Promise.all([refreshEngine(), refreshReadiness(), loadDevices(), loadLiveModels()]);
    try {
      const payload = await request('GET', '/axx-api/live/profile');
      if (payload?.profile) state.profile = payload.profile;
      else if (payload && typeof payload === 'object' && payload.id) state.profile = payload;
    } catch {}
    const dialog = $('ffl-settings-center');
    dialog.hidden = false; state.settingsOpen = true;
    renderSettings();
    dialog.querySelector('[data-settings-tab][aria-selected="true"]')?.focus({ preventScroll: true });
  }

  function profileValue(path, fallback) {
    const source = state.profile || liveState()?.profile || {};
    let value = source;
    for (const part of path.split('.')) value = value && typeof value === 'object' ? value[part] : undefined;
    return value === undefined || value === null ? fallback : value;
  }
  function checkbox(path, label, extra = '') {
    const checked = profileValue(path, false) === true ? ' checked' : '';
    return `<label class="ffl-check"><input type="checkbox" data-setting="${esc(path)}" data-type="bool"${checked}> ${esc(label)}${extra ? ' <small>' + esc(extra) + '</small>' : ''}</label>`;
  }
  function selectField(path, label, options) {
    const value = String(profileValue(path, options[0][0]));
    return `<label>${esc(label)}<select data-setting="${esc(path)}" data-type="text">` +
      options.map(([id, text]) => `<option value="${esc(id)}"${id === value ? ' selected' : ''}>${esc(text)}</option>`).join('') + '</select></label>';
  }
  function numberField(path, label, min, max, step = 1) {
    const value = profileValue(path, '');
    return `<label>${esc(label)}<input type="number" data-setting="${esc(path)}" data-type="number" min="${min}" max="${max}" step="${step}" value="${esc(value)}"></label>`;
  }
  function textField(path, label, placeholder = '', type = 'text') {
    const value = profileValue(path, '');
    return `<label>${esc(label)}<input type="${type}" data-setting="${esc(path)}" data-type="text" value="${esc(value)}" placeholder="${esc(placeholder)}" autocomplete="off"></label>`;
  }
  function readRow(label, value) {
    return `<div class="ffl-read-row"><span>${esc(label)}</span><strong>${esc(value)}</strong></div>`;
  }
  function readOnlyFeatures(features) {
    const entries = Object.entries(features || {}).map(([k, v]) => `<span class="ffl-pill">${esc(k)}: ${esc(v)}</span>`).join('');
    return `<div class="ffl-pills">${entries}</div>`;
  }

  function saveCaptions() {
    const stored = Axx.liveCaptions.save({
      enabled: $('ffl-caption-enabled').checked, position: $('ffl-caption-position').value,
      color: $('ffl-caption-color').value, size: Number($('ffl-caption-size').value)
    });
    const preview = $('ffl-caption-preview');
    preview.style.color = Axx.liveCaptions.prefs.color;
    preview.style.fontSize = Axx.liveCaptions.prefs.size + 'px';
    statusText(stored ? 'Subtítulos guardados en este equipo.' : 'Cambio aplicado solo a esta sesión.');
    return stored;
  }

  function settingsSectionHtml(tab) {
    if (tab === 'captions') {
      const { prefs, positions } = Axx.liveCaptions;
      const option = (value, label, selected) => `<option value="${value}"${value === selected ? ' selected' : ''}>${label}</option>`;
      return `<section id="ffl-caption-controls">
        <label class="ffl-inline"><input type="checkbox" id="ffl-caption-enabled"${prefs.enabled ? ' checked' : ''}> Mostrar subtítulos en el escritorio</label>
        <div class="ffl-form-grid">
          <label>Posición<select id="ffl-caption-position">${Object.entries(positions).map(([key, label]) => option(key, label, prefs.position)).join('')}</select></label>
          <label>Tamaño<select id="ffl-caption-size">${[17,21,26].map((n, i) => option(n, ['Pequeño','Mediano','Grande'][i], prefs.size)).join('')}</select></label>
          <label>Color de la respuesta de AXX<input type="color" id="ffl-caption-color" value="${prefs.color}"></label>
          <div class="ffl-inline"><button type="button" data-settings-action="caption-reset">Restablecer</button></div>
        </div>
        <p id="ffl-caption-preview" style="color:${prefs.color};font-size:${prefs.size}px">Así se verá la respuesta de AXX.</p>
        <p class="ffl-hint">Los cambios se aplican al instante. Los subtítulos desaparecen al terminar la sesión.</p>
      </section>`;
    }
    const engine = state.engine || {};
    const setup = state.setup?.setup || {};
    const readiness = state.readiness || {};
    const profile = state.profile || liveState()?.profile || {};
    const nativeProfile = engine.native_live?.profile || profile.native_live || {};
    const budget = nativeProfile.budget || {};
    const personal = state.setup?.profile || {};
    if (tab === 'general') {
      return `
        <h4>General</h4>
        ${readRow('Perfil', personal.name || 'AXX LIVE — PERSONAL')}
        ${readRow('Estado de configuración', state.setup?.completed ? 'Completada' : 'Pendiente (asistente de 3 pasos)')}
        ${readRow('Modo de experiencia', modeLabel(engine.experience_mode || 'automatic'))}
        ${readRow('Atajos', 'Ctrl+Alt+L activar/detener · Ctrl+Alt+I interrumpir')}
        <div class="ffl-form-grid">
          ${textField('language', 'Idioma de conversación', 'es-DO')}
          ${checkbox('auto_start_voice_on_session', 'Iniciar con micrófono al pulsar LIVE')}
          <div class="ffl-inline"><button type="button" data-settings-action="open-setup">Abrir configuración inicial</button><span class="ffl-hint">No se repite en cada arranque.</span></div>
          <div class="ffl-inline"><button type="button" data-settings-action="one-touch-profile">Configurar en un toque</button><button type="button" data-settings-action="check-repair">Comprobar y reparar</button></div>
        </div>`;
    }
    if (tab === 'intelligence') {
      const routes = readiness.model_routes || {};
      return `
        ${liveModelSection(profile)}
        <h4>Inteligencia y routing</h4>
        <div class="ffl-form-grid">
          ${selectField('engine.experience_mode', 'Modo de inteligencia', [['automatic', 'Automático'], ['hybrid', 'Hybrid'], ['native', 'Native Live']])}
          ${checkbox('engine.auto_native_opt_in', 'Permitir Native Live en Automático', 'solo si está habilitado, autorizado y con presupuesto')}
          ${selectField('native_live.model', 'Modelo Native Live', [['gemini-live-1', 'Gemini Live 1 (GA)'], ['gemini-live-duplex-1', 'Gemini Live Duplex 1 (experimental)']])}
          ${selectField('native_live.thinking_level', 'Razonamiento Native', [['minimal', 'Mínimo'], ['low', 'Bajo'], ['medium', 'Medio'], ['high', 'Alto']])}
          ${checkbox('native_live.duplex_experimental_ack', 'Confirmo Duplex experimental (v1beta, optimizado para inglés, no continuo)')}
          ${checkbox('systemone.enabled', 'Laya System One (opcional, /v1/systemone)')}
          ${textField('systemone.base_url', 'Dirección local de Laya', 'http://127.0.0.1:8000')}
          ${numberField('systemone.timeout_ms', 'Tiempo máximo Laya (ms)', 50, 5000, 10)}
          ${numberField('systemone.confidence_threshold', 'Umbral de confianza Laya', 0.1, 1, 0.01)}
        </div>
        <p class="ffl-hint">En Hybrid, la voz se procesa en el equipo. REFLEX atiende órdenes directas. En automático se respeta ChatGPT si ya lo elegiste en el chat. Estas son las rutas automáticas de Ollama.</p>
        ${readRow('Rápida (R1)', routes.R1?.model || 'sin modelo verificado')}
        ${readRow('Razonamiento (R2)', routes.R2?.model || 'sin modelo verificado')}
        ${readRow('Visión (R3)', routes.R3?.model || 'sin modelo verificado')}
        ${readRow('Vault Gemini', engine.native_live?.vault_state || 'NO_CONFIGURADO')}
        ${readRow('Admisión Native', (engine.native_live?.admission?.reason || 'HYBRID_DEFAULT'))}
        <p class="ffl-hint">La credencial de Gemini se guarda solo en Vault desde el asistente inicial; nunca en el perfil LIVE.</p>`;
    }
    if (tab === 'voice') {
      return `
        <h4>Voz, ASR y dispositivos</h4>
        <div class="ffl-form-grid">
          ${selectField('tts.voice', 'Voz para Hybrid', [['moss', 'MOSS (personalizada)'], ['piper', 'Piper (ligera)'], ['auto', 'Automática']])}
          ${selectField('tts.fallback_voice', 'Respaldo de voz', [['piper', 'Piper'], ['none', 'Sin respaldo'], ['auto', 'Automática']])}
          ${numberField('tts.speed', 'Velocidad', 0.5, 2, 0.05)}
          ${numberField('tts.volume', 'Volumen', 0, 1, 0.05)}
          ${checkbox('tts.silent_mode', 'Silenciar respuestas locales por defecto')}
          <label>Micrófono<select id="ffl-settings-input-device">${deviceOptions('audioinput', setup.input_device)}</select></label>
          <label>Salida<select id="ffl-settings-output-device">${deviceOptions('audiooutput', setup.output_device)}</select></label>
          <div class="ffl-inline"><button type="button" data-settings-action="test-voice">Probar voz</button></div>
        <label class="ffl-check"><input type="checkbox" data-settings-action="fast-voice" ${Axx.liveConversation?.fastVoice === false ? '' : 'checked'}> Voz rápida, sin trabas</label>
        </div>
        ${readRow('Reconocedor de voz', readiness.asr?.model || (readiness.asr?.available ? 'Disponible' : 'Comprobar'))}
        ${readRow('MOSS', readiness.speech?.moss?.state || 'DESCONOCIDO')}
        ${readRow('Piper', readiness.speech?.piper?.state || 'DESCONOCIDO')}
        <p class="ffl-hint">MOSS y Piper usan tus motores instalados; cambiar de voz no descarga modelos.</p>`;
    }
    if (tab === 'vision') {
      return `
        <h4>Visión y privacidad</h4>
        <div class="ffl-form-grid">
          ${checkbox('features.auto_window', 'Auto Window')}
          ${checkbox('features.live_context', 'Live Context')}
          ${checkbox('features.adaptive_perception', 'Percepción continua adaptativa')}
          ${numberField('perception.rest_fps', 'FPS en reposo', 1, 2, 0.1)}
          ${numberField('perception.interaction_fps', 'FPS en interacción', 4, 6, 0.1)}
          ${numberField('perception.action_fps', 'FPS en acción', 8, 10, 0.1)}
          ${checkbox('native_live.vision.enabled', 'Permitir visión Native Live (1 FPS)')}
          ${checkbox('native_live.privacy.consent_confirmed', 'Consentimiento para audio/video Native Live')}
          ${checkbox('native_live.privacy.send_screen', 'Compartir pantalla con Native Live')}
          ${checkbox('native_live.privacy.send_camera', 'Compartir cámara con Native Live')}
        </div>
        ${readRow('Captura de pantalla', readiness.capture_available ? 'Disponible' : 'No disponible')}
        ${readRow('Monitores', String(readiness.monitors?.count ?? 'Desconocido'))}
        ${readRow('Almacenamiento Native', 'store=false obligatorio')}
        <p class="ffl-hint">La captura solo ocurre sobre la ventana autorizada. Las imágenes no se guardan en eventos ni en el perfil.</p>`;
    }
    if (tab === 'actions') {
      return `
        <h4>Acciones</h4>
        <div class="ffl-form-grid">
          ${checkbox('features.computer_use', 'Computer Use disponible según permisos')}
          ${checkbox('features.magic_pen_contextual', 'Magic Pen contextual')}
          ${checkbox('features.barge_in', 'Interrupción / barge-in')}
          ${checkbox('features.brief_voice_visual', 'Respuestas breves de voz y visuales')}
          ${checkbox('features.contextual_followup', 'Seguimiento contextual')}
          ${checkbox('features.memory', 'Memoria contextual')}
          ${checkbox('features.nexus_learning', 'Nexus y aprendizaje')}
          ${checkbox('features.anticipation', 'Anticipación')}
          ${checkbox('features.acts', 'Acts')}
          ${checkbox('features.spaces', 'Spaces')}
        </div>
        <p class="ffl-hint">Estas opciones no conceden permisos: Computer Use, Cua, ejecución en segundo plano y comandos siguen sujetos al perfil P0–P6 aceptado y al broker.</p>
        ${readRow('REFLEX', 'Siempre activo (R0)')}`;
    }
    if (tab === 'autonomy') {
      const policies = state.setup?.authorization || {};
      return `
        <h4>Autonomía y autoridad</h4>
        ${readRow('Perfil PERSONAL', (personal.status || 'PENDING_OWNER_ACCEPTANCE') + ' · ' + (personal.preset || 'P6') + ' · ' + (personal.initiative || 'I2'))}
        ${readRow('Perfil activo', (policies.active_profile?.name || 'Ninguno'))}
        <div class="ffl-form-grid">
          ${selectField('setup.initiative', 'Iniciativa LIVE', [['I0', 'I0 mínima'], ['I1', 'I1 baja'], ['I2', 'I2 recomendada'], ['I3', 'I3 alta'], ['I4', 'I4 máxima']])}
          <div class="ffl-inline"><button type="button" data-settings-action="open-auth">Abrir Autorizaciones</button><span class="ffl-hint">Aceptar, pausar o revocar PERSONAL siempre requiere tu confirmación expresa.</span></div>
        </div>
        <p class="ffl-hint">Exclusiones predeterminadas: gestores de contraseñas. AXX nunca concede permisos, restaura concesiones vencidas ni reinicia sesiones revocadas automáticamente.</p>`;
    }
    if (tab === 'economy') {
      const meter = readiness.budget?.native_meter?.daily || {};
      return `
        <h4>Economía y presupuesto</h4>
        <div class="ffl-form-grid">
          ${selectField('native_live.budget.billing_plan', 'Plan de facturación Native', [['unverified', 'Sin verificar (bloqueado)'], ['free_tier', 'Free tier verificado'], ['paid_credits', 'Créditos GDP verificados'], ['paid_balance', 'Saldo pagado autorizado']])}
          ${selectField('native_live.budget.gdp_credit_eligibility', 'Elegibilidad créditos GDP', [['unverified', 'Sin verificar'], ['eligible', 'Elegible (verificado)'], ['ineligible', 'No elegible'], ['not_applicable', 'No aplica']])}
          ${textField('native_live.budget.billing_verification_ref', 'Referencia verificación facturación', 'Verificado en AI Studio/Cloud Billing')}
          ${textField('native_live.budget.gdp_credit_verification_ref', 'Referencia elegibilidad créditos GDP', 'Captura/ID de verificación')}
          ${checkbox('native_live.budget.paid_usage_authorized', 'Autorizo uso pagado dentro de los límites')}
          ${checkbox('native_live.budget.free_tier_verified', 'Confirmo free tier verificado')}
          ${numberField('native_live.budget.max_session_minutes', 'Duración máx. sesión (min)', 1, 60, 1)}
          ${numberField('native_live.budget.max_session_usd', 'Gasto máx. por sesión (USD)', 0, 100, 0.05)}
          ${numberField('native_live.budget.max_daily_usd', 'Gasto máx. diario (USD)', 0, 1000, 0.05)}
          ${numberField('native_live.budget.idle_timeout_seconds', 'Inactividad antes de cerrar (s)', 10, 600, 5)}
        </div>
        ${readRow('Reserva AX Connect', '30 % (fija)')}
        ${readRow('Compra automática de créditos', 'Desactivada')}
        ${readRow('Consumo diario estimado Native', '$' + Number(meter.estimated_cost_usd || 0).toFixed(4) + ' (estimado local, no factura)')}
        <p class="ffl-hint">Los US$70 de créditos Google Developer Program no se consumen hasta que verifiques su elegibilidad en AI Studio/Cloud Billing y registres la referencia. AXX no compra ni recarga créditos.</p>`;
    }
    if (tab === 'performance') {
      const hw = readiness.hardware || {};
      return `
        <h4>Rendimiento</h4>
        ${readRow('CPU', hw.cpu_percent != null ? hw.cpu_percent + ' %' : 'Desconocido')}
        ${readRow('RAM', hw.ram_percent != null ? hw.ram_percent + ' %' : 'Desconocido')}
        ${readRow('GPU', hw.gpu?.state || 'UNKNOWN')}
        ${readRow('Perfil hardware', hw.hardware_profile || 'No detectado')}
        <div class="ffl-form-grid">
          ${numberField('systemone.max_calls_per_minute', 'Laya máx. llamadas/min', 1, 600, 1)}
          ${numberField('systemone.max_calls_per_session', 'Laya máx. llamadas/sesión', 1, 10000, 1)}
          ${numberField('native_live.reconnect.max_attempts', 'Reintentos Native', 0, 10, 1)}
          ${numberField('native_live.reconnect.backoff_ms', 'Espera entre reintentos (ms)', 50, 10000, 50)}
        </div>
        <p class="ffl-hint">El worker ASR se precalienta al iniciar y se libera tras inactividad. Los workers propios bloqueados pueden reiniciarse desde Diagnóstico.</p>`;
    }
    const components = (readiness.components || []).map(c => `<li data-status="${esc(c.status)}"><strong>${esc(c.label)}</strong><span>${esc(c.status)} · ${esc(c.detail || '')}</span>${c.remediation ? '<em>' + esc(c.remediation) + '</em>' : ''}${c.id === 'budget' && c.status === 'NEEDS_ACTION' ? '<button type="button" data-settings-action="settle-budget">Dar el gasto por hecho</button>' : ''}</li>`).join('');
    const actions = (state.lastRepair?.actions || []).map(a => `<li data-result="${esc(a.result)}"><strong>${esc(a.check)}</strong><span>${esc(a.result)} · ${esc(a.detail || '')}</span></li>`).join('');
    return `
      <h4>Diagnóstico y reparación</h4>
      <div class="ffl-inline"><button type="button" data-settings-action="repair" id="ffl-repair-btn">Comprobar y reparar LIVE</button><span class="ffl-hint">Solo repara de forma reversible dentro de tus permisos; no concede permisos, no compra créditos ni toca Defender.</span></div>
      <p class="ffl-hint">Estado general: <strong>${esc(readiness.overall || 'DESCONOCIDO')}</strong>${readiness.issue_count ? '' : ''}. ${esc((readiness.issues || []).length ? 'Hay ' + readiness.issues.length + ' punto(s) que requieren tu acción.' : 'Sin incidencias bloqueantes detectadas.')}</p>
      <ul class="ffl-detected" id="ffl-diagnostics-list">${components || '<li>Sin diagnóstico disponible.</li>'}</ul>
      ${actions ? '<h4>Resultado de la última comprobación</h4><ul class="ffl-detected" id="ffl-repair-results">' + actions + '</ul>' : ''}`;
  }

  function renderSettings() {
    const tabsEl = $('ffl-settings-tabs');
    const bodyEl = $('ffl-settings-body');
    if (!tabsEl || !bodyEl) return;
    tabsEl.innerHTML = TABS.map(([id, label]) => `<button type="button" role="tab" data-settings-tab="${id}" aria-selected="${id === state.activeTab}" aria-controls="ffl-settings-body">${esc(label)}</button>`).join('');
    bodyEl.innerHTML = settingsSectionHtml(state.activeTab);
    if (state.activeTab === 'captions') {
      $('ffl-caption-preview').style.setProperty('--caption-bg', $('ffl-captions').style.getPropertyValue('--caption-bg'));
    }
    statusText(state.status || '');
  }

  function readGather() {
    const patch = {};
    const dialog = $('ffl-settings-center');
    if (!dialog) return patch;
    const assign = (path, value) => {
      const parts = path.split('.');
      let node = patch;
      for (let i = 0; i < parts.length - 1; i++) {
        if (!node[parts[i]] || typeof node[parts[i]] !== 'object') node[parts[i]] = {};
        node = node[parts[i]];
      }
      node[parts[parts.length - 1]] = value;
    };
    dialog.querySelectorAll('[data-setting]').forEach(input => {
      const path = input.getAttribute('data-setting');
      const type = input.getAttribute('data-type');
      let value;
      if (type === 'bool') value = Boolean(input.checked);
      else if (type === 'number') value = Number(String(input.value).replace(',', '.'));
      else value = String(input.value || '').trim();
      assign(path, value);
    });
    const inputDevice = $('ffl-settings-input-device');
    const outputDevice = $('ffl-settings-output-device');
    if (inputDevice) assign('setup.input_device', inputDevice.value || 'auto');
    if (outputDevice) assign('setup.output_device', outputDevice.value || 'auto');
    const engine = patch.engine || {};
    const native = patch.native_live || {};
    if (engine.experience_mode === 'native') {
      const duplex = native.model === 'gemini-live-duplex-1';
      engine.mode = duplex ? 'duplex_experimental' : 'native';
      engine.duplex_experimental = duplex;
      engine.label = duplex ? 'Native Live · Duplex experimental' : 'Native Live';
      if (duplex) {
        if (native.duplex_experimental_ack !== true) throw new Error('Duplex experimental requiere confirmar la casilla experimental.');
        if (native.thinking_level === 'minimal') native.thinking_level = 'medium';
      }
    } else {
      engine.mode = 'hybrid';
      engine.duplex_experimental = false;
      engine.label = engine.experience_mode === 'hybrid' ? 'Hybrid' : 'Automático';
    }
    const pick = $('ffl-live-model')?.value;
    const row = /^\d+$/.test(pick || '') ? state.liveModels?.rows?.[Number(pick)] : null;
    if (pick === 'auto' && state.profile?.provider?.auto_model === false) patch.provider = {
      connection: state.liveModels?.rows.find(r => r.source === 'cloud' && !r.blocked)?.connection || state.profile.provider.connection, kind: 'ollama_cloud', auto_model: true, manual_model: '', selection_mode: 'automatic_live' };
    else if (row && !row.blocked) patch.provider = { connection: row.connection, kind: row.kind, auto_model: false, manual_model: row.model, selection_mode: 'manual' };
    // The wizard is the only place that enables/disables Laya or stores provider credentials.
    return patch;
  }

  async function saveSettings() {
    try {
      if (state.activeTab === 'captions') { saveCaptions(); return; }
      const patch = readGather();
      statusText('Guardando ajustes LIVE…');
      const sid = activeSessionId();
      const result = await request('POST', '/axx-api/live/profile', {
        patch, reason: 'settings_center', ...(sid ? { live_session_id: sid } : {})
      });
      await Promise.all([refreshEngine(), refreshReadiness()]);
      try {
        const payload = await request('GET', '/axx-api/live/profile');
        if (payload?.profile) state.profile = payload.profile;
      } catch {}
      if (sid && sid === activeSessionId() && result?.session_applied?.applied) {
        const st = liveState();
        st.profile = { ...st.profile, ...(result.profile || {}), ...(patch.provider ? {provider: patch.provider} : {}) };
        syncHud();
      }
      statusText(result?.session_applied?.applied
        ? 'Ajustes guardados y aplicados a la sesión actual sin cambiar historial ni autoridad.'
        : 'Ajustes guardados. Se aplicarán al iniciar la próxima sesión LIVE.');
      renderSettings();
    } catch (error) {
      statusText('No se pudo guardar: ' + String(error?.message || error).slice(0, 220));
    }
  }

  function testVoiceSettings() {
    Axx.companion._forceVoiceReplyOnce = true;
    statusText(Axx.companion.speakReply('Hola, soy Axx. Así suena mi voz.') === false ? 'AXX tiene las respuestas en silencio.' : 'Así suena mi voz.');
  }

  async function settleBudget(button) {
    button.disabled = true;
    try {
      const result = await request('POST', '/axx-api/live/budget/settle', {});
      state.status = result?.available ? `Se contaron $${Number(result.charged_usd || 0).toFixed(2)} como gastados hoy. Gemini vuelve a estar disponible.` : 'Gemini sigue bloqueado: el registro de gasto no se pudo cerrar.';
      await refreshReadiness(); await refreshEngine();
    } catch (error) {
      state.status = 'No se pudo cerrar el gasto pendiente: ' + String(error?.message || error).slice(0, 180);
    }
    renderSettings();
  }

  async function runRepair() {
    const button = $('ffl-repair-btn');
    if (button) { button.disabled = true; button.textContent = 'Comprobando…'; }
    state.status = 'Comprobando dependencias y reparando solo lo reversible…';
    statusText(state.status);
    try {
      const repair = await request('POST', '/axx-api/live/diagnostics/repair', {
        conversation_id: conversationId() || undefined,
        live_session_id: activeSessionId() || undefined
      });
      state.lastRepair = repair;
      const summary = repair?.summary || {};
      state.status = `Diagnóstico: ${summary.repaired || 0} reparado(s), ${summary.action_required || 0} requieren tu acción, ${summary.blocked || 0} bloqueado(s).`;
      await refreshReadiness(); await refreshEngine();
      renderSettings();
    } catch (error) {
      state.status = 'No se pudo completar el diagnóstico: ' + String(error?.message || error).slice(0, 180);
      renderSettings();
    } finally {
      if ($('ffl-repair-btn')) { $('ffl-repair-btn').disabled = false; $('ffl-repair-btn').textContent = 'Comprobar y reparar LIVE'; }
    }
  }

  // -------------------------------------------------------------------------
  // Init
  // -------------------------------------------------------------------------
  function init() {
    if (state.initialized || !injectHud()) return;
    state.initialized = true;
    void refreshEngine();
    window.addEventListener('axx-live-started', () => { void refreshEngine(); void refreshReadiness(); });
    window.addEventListener('axx-live-stopped', () => { syncHud(); });
    window.addEventListener('axx-live-state', () => { syncHud(); });
    window.addEventListener('axx-live-presence', () => { syncHud(); });
    window.addEventListener('axx-live-event', event => {
      const type = event?.detail?.type;
      if (type === 'native.blocked' || type === 'native.fallback' || type === 'engine.mode_changed') void refreshEngine();
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        for (const id of ['ffl-setup-wizard', 'ffl-settings-center']) {
          const dlg = $(id);
          if (dlg && !dlg.hidden) { event.preventDefault(); event.stopImmediatePropagation(); dlg.hidden = true; }
        }
      }
    }, true);
    // Refresh setup/engine when the panel is shown (setup might have been completed in a previous session).
    const observer = new MutationObserver(() => { if (!$('freefall-live-panel')?.hidden) { void refreshEngine(); syncHud(); } });
    const panel = $('freefall-live-panel');
    if (panel) observer.observe(panel, { attributes: true, attributeFilter: ['hidden'] });
    renderSettings();
  }

  function boot() {
    if (!Axx.freefallLive) { setTimeout(boot, 120); return; }
    if (!injectHud()) { setTimeout(boot, 120); return; }
    if (state.initTimer) clearTimeout(state.initTimer);
    init();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot, { once: true });
  else boot();
  window.addEventListener('axx-live-ready', boot);

  Axx.oneTouchLive = {
    refresh: () => Promise.all([refreshEngine(), refreshReadiness()]),
    openSetup, openSettings,
    changeMode: changeHudMode,
    repair: runRepair,
    get state() { return state; }
  };
})(window.Axx);
