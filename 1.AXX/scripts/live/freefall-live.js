/* PROJECT FREEFALL — AXX LIVE full-duplex client.
 *
 * Capture: AudioWorklet at the real device rate -> mono PCM16 16 kHz / 20 ms
 * binary frames over the persistent loopback WebSocket.  All decisions,
 * authorization, ASR and verification stay in the existing backend owners.
 * Legacy "Voz en vivo" (chat-live.js) remains intact for per-turn dictation.
 */
(function (Axx) {
  'use strict';
  if (!Axx || Axx.freefallLive) return;

  const STATE_LABELS = {
    idle: 'En espera', listening: 'Escuchando', understanding: 'Comprendiendo',
    preparing: 'Preparando', acting: 'Actuando', speaking: 'Hablando',
    verifying: 'Verificando', interrupted: 'Interrumpido', offline: 'Sin conexión',
    needs_attention: 'Requiere atención', paused: 'Pausado'
  };
  const TARGET_LATENCY = { duck: 50, stop: 150, prepare: 100, reflex: 10, firstAction: 500 };

  const S = {
    active: false, starting: false, presenting: false, sessionId: null, lastSessionId: null, session: null,
    conversationId: null, ws: null, ctx: null, stream: null, source: null, node: null,
    fallbackProcessor: null, workletMode: 'pending', transport: null, profile: null,
    seq: 0, deviceRate: 48000, sampleRate: 16000, aec: false, duplexFull: false,
    uiState: 'idle', detail: '', transcript: { stable: '', provisional: '' }, events: [],
    ring: [], droppedFrames: 0, sentFrames: 0, lastEventAt: 0, lastFinalText: '',
    plans: new Map(), receipts: [], followupsSent: new Set(), reader: null, readerHooked: false,
    readerOnChange: null, readerOnError: null, readerOnEnded: null, readerChunks: [],
    tts: {
      active: false, generation: 0, text: '', phrases: [], chunks: [], completedIndex: -1,
      startedAt: 0, firstAudioSent: false, ducking: false, attenuated: false, audible: false,
      stopRequestedAt: 0, kind: 'assistant', serverGeneration: 0, idleWaiters: new Set()
    },
    local: { noise: 0.008, calibrated: 0, voiceRun: 0, voiceOnsetAt: 0, duckLatency: null,
             stopLatency: null, lastRms: 0, meter: 0 },
    ui: {}, task: null, ask: null, resumeRequested: false, resetTimer: null, authNoticeShown: false,
    reconnect: { attempts: 0, timer: null, max: 3 },
    eventCursor: { sessionId: null, seq: -1, generation: -1 },
    lifecycle: 0, textRevision: 0, textQueue: Promise.resolve(),
    turnAck: false, nextTurnId: 0, pendingTurns: new Map(),
    policyProfiles: [], activePolicyProfile: null, authData: null, profileApplyError: null,
    capturing: false, replyMuted: false, pointingTimer: null, localControlHold: false,
    native: { active: false, ctx: null, sources: new Set(), nextTime: 0, generation: 0,
              mode: 'automatic', effectiveMode: 'hybrid', model: null, interactionId: null,
              outputGeneration: 0, status: null, lastPointing: null, engineStatus: null },
    cursors: null
  };

  const now = () => performance.now();
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // -----------------------------------------------------------------------
  // UI (created dynamically; protected CSS files are not modified)
  // -----------------------------------------------------------------------
  function buildUi() {
    if (document.getElementById('freefall-live-panel')) return;
    const launch = document.createElement('button');
    launch.id = 'freefall-live-launch';
    launch.type = 'button';
    launch.className = 'chat-live-launch';
    launch.title = 'AXX LIVE: conversación continua full-duplex con voz, visión y acciones verificadas';
    launch.setAttribute('aria-label', 'AXX LIVE: iniciar conversación continua');
    launch.setAttribute('aria-expanded', 'false');
    launch.setAttribute('aria-controls', 'freefall-live-panel');
    launch.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="M4 10v4m4-7v10m4-13v16m4-13v10m4-7v4"/></svg><span>AXX LIVE</span>';
    const host = document.querySelector('#chat-form .composer-bottom > div') || document.querySelector('#chat-form') || document.body;
    host.append(launch);

    const panel = document.createElement('section');
    panel.id = 'freefall-live-panel';
    panel.hidden = true;
    panel.setAttribute('aria-label', 'AXX LIVE');
    panel.dataset.state = 'idle';
    panel.innerHTML = `
      <div class="ffl-head">
        <button type="button" id="ffl-route" aria-haspopup="dialog">
          <i class="ffl-dot" aria-hidden="true"></i><span class="ffl-state" id="ffl-state-label">En espera</span>
        </button>
        <button type="button" id="ffl-close" title="Minimizar" aria-label="Ocultar panel AXX LIVE (la sesión sigue activa)">−</button>
      </div>
      <div class="ffl-meter" aria-hidden="true"><i id="ffl-meter-fill"></i></div>
      <p class="ffl-transcript" id="ffl-transcript" aria-live="polite"><span class="stable"></span><span class="provisional"></span></p>
      <div id="ffl-answer" role="region" aria-label="Respuesta de Axx" hidden></div>
      <div class="ffl-task" id="ffl-task" role="group" aria-label="Tarea en curso" hidden>
        <p class="ffl-task-text"></p><p class="ffl-task-step" role="status" aria-live="polite"></p>
        <div class="ffl-task-actions">
          <button type="button" class="primary" id="ffl-ask-yes"></button>
          <button type="button" id="ffl-ask-no">No</button>
          <button type="button" id="ffl-task-stop">Detener la tarea</button>
        </div>
      </div>
      <p class="ffl-detail" id="ffl-detail" role="status" aria-live="polite">Pulsa AXX LIVE para hablar sin turnos. El micrófono solo se abre al iniciar la sesión.</p>
      <div class="ffl-controls">
        <button type="button" class="primary" id="ffl-interrupt" hidden>Interrumpir</button>
        <button type="button" id="ffl-pause" hidden>Pausar</button>
        <button type="button" id="ffl-auth-center-btn">Autorizaciones</button>
        <button type="button" id="ffl-open-auth" hidden>Revisar autorización</button>
        <button type="button" id="ffl-unblock-gemini" hidden>Volver a usar Gemini</button>
        <button type="button" id="ffl-stop" hidden>Terminar</button>
      </div>`;
    // Resident overlays must not inherit the chat panel's clipping or visibility.
    document.body.append(panel);

    const chip = document.createElement('button');
    chip.id = 'freefall-live-chip';
    chip.type = 'button';
    chip.hidden = true;
    chip.dataset.state = 'listening';
    chip.setAttribute('aria-label', 'Abrir panel de AXX LIVE');
    chip.innerHTML = '<i class="ffl-chip-dot" aria-hidden="true"></i><span class="ffl-chip-text">AXX LIVE · Escuchando</span>';
    document.body.append(chip);

    const authCenter = document.createElement('section');
    authCenter.id = 'freefall-auth-center';
    authCenter.hidden = true;
    authCenter.setAttribute('role', 'dialog');
    authCenter.setAttribute('aria-labelledby', 'ffl-auth-title');
    authCenter.innerHTML = `
      <div class="ffl-auth-head">
        <div><strong id="ffl-auth-title">Autorizaciones AXX · P0–P6</strong><span class="ffl-auth-sub">Perfil, alcance y detención</span></div>
        <div class="ffl-auth-actions"><button type="button" id="ffl-auth-refresh" aria-label="Actualizar autorizaciones">Actualizar</button><button type="button" id="ffl-auth-close" aria-label="Cerrar autorizaciones">×</button></div>
      </div>
      <p class="ffl-auth-status" id="ffl-auth-status">Sin consultar.</p>
      <div class="ffl-auth-stoprow"><button type="button" class="danger" id="ffl-auth-stop-all">Detención global</button><span id="ffl-auth-msg" class="ffl-auth-msg" role="status"></span></div>
      <div class="ffl-auth-content">
      <h4>Perfiles del propietario</h4>
      <div class="ffl-auth-list ffl-profiles-grid" id="ffl-auth-profiles" role="list"></div>
      <details class="ffl-auth-section" id="ffl-auth-policy-advanced" hidden>
        <summary>Política avanzada del perfil activo</summary>
        <p class="ffl-auth-hint">Cada categoría se configura individualmente. Al guardar, el perfil vuelve a <strong>SAVED</strong> y requiere tu aceptación explícita otra vez. Una regla ALLOW de alto impacto exige alcance concreto; las compras exigen además presupuesto en USD.</p>
        <div id="ffl-auth-policy-editor" class="ffl-policy-editor"></div>
        <button type="button" class="primary" id="ffl-auth-policy-save">Guardar política del perfil</button>
      </details>
      <details class="ffl-auth-section">
        <summary>Nivel manual para esta sesión</summary>
        <div class="ffl-auth-form">
          <label>Nivel<select id="ffl-auth-level">
            <option value="P0">P0 · Conversación</option><option value="P1">P1 · Observador</option>
            <option value="P2">P2 · Supervisado</option><option value="P3" selected>P3 · Colaborador</option>
            <option value="P4">P4 · Autónomo</option><option value="P5">P5 · Avanzado</option>
            <option value="P6">P6 · Control total delegado</option>
          </select></label>
          <label>Aplicaciones (coma; vacío = todas)<input type="text" id="ffl-auth-apps" placeholder="chrome, excel" autocomplete="off"></label>
          <label>Duración<select id="ffl-auth-duration"><option value="15">15 min</option><option value="30" selected>30 min</option><option value="60">60 min</option><option value="120">120 min</option></select></label>
          <button type="button" class="primary" id="ffl-auth-apply">Activar nivel</button>
        </div>
      </details>
      <details class="ffl-auth-section">
        <summary>Matriz de efectos P0–P6</summary>
        <div id="ffl-auth-matrix-host" class="ffl-auth-matrix-wrap"></div>
      </details>
      <details class="ffl-auth-section">
        <summary>Políticas persistentes y concesiones temporales</summary>
        <h4>Políticas persistentes</h4><div class="ffl-auth-list" id="ffl-auth-policies"></div>
        <h4>Concesiones temporales</h4><div class="ffl-auth-list" id="ffl-auth-grants"></div>
      </details>
      <details class="ffl-auth-section">
        <summary>Auditoría reciente</summary>
        <div class="ffl-auth-list" id="ffl-auth-audit"></div>
      </details></div>`;
    document.body.append(authCenter);
    const surfaces = new ResizeObserver(() => { void Axx.app?.updateHitMap?.(); });
    for (const surface of [panel, chip, authCenter]) surfaces.observe(surface);

    S.ui = {
      launch, panel, chip, authCenter,
      stateLabel: panel.querySelector('#ffl-state-label'),
      transcript: panel.querySelector('#ffl-transcript'),
      stable: panel.querySelector('#ffl-transcript .stable'),
      provisional: panel.querySelector('#ffl-transcript .provisional'),
      detail: panel.querySelector('#ffl-detail'),
      task: panel.querySelector('#ffl-task'),
      askYes: panel.querySelector('#ffl-ask-yes'),
      askNo: panel.querySelector('#ffl-ask-no'),
      taskStop: panel.querySelector('#ffl-task-stop'),
      meter: panel.querySelector('#ffl-meter-fill'),
      interrupt: panel.querySelector('#ffl-interrupt'),
      pause: panel.querySelector('#ffl-pause'),
      openAuth: panel.querySelector('#ffl-open-auth'),
      authBtn: panel.querySelector('#ffl-auth-center-btn'),
      unblockGemini: panel.querySelector('#ffl-unblock-gemini'),
      stop: panel.querySelector('#ffl-stop'),
      close: panel.querySelector('#ffl-close'),
      chipText: chip.querySelector('.ffl-chip-text'),
      authStatus: authCenter.querySelector('#ffl-auth-status'),
      authMsg: authCenter.querySelector('#ffl-auth-msg'),
      authLevel: authCenter.querySelector('#ffl-auth-level'),
      authApps: authCenter.querySelector('#ffl-auth-apps'),
      authDuration: authCenter.querySelector('#ffl-auth-duration'),
      authMatrix: authCenter.querySelector('#ffl-auth-matrix-host'),
      authProfiles: authCenter.querySelector('#ffl-auth-profiles'),
      authPolicies: authCenter.querySelector('#ffl-auth-policies'),
      authGrants: authCenter.querySelector('#ffl-auth-grants'),
      authAudit: authCenter.querySelector('#ffl-auth-audit'),
      authPolicySection: authCenter.querySelector('#ffl-auth-policy-advanced'),
      authPolicyEditor: authCenter.querySelector('#ffl-auth-policy-editor'),
      authPolicySave: authCenter.querySelector('#ffl-auth-policy-save')
    };

    Axx.liveCaptions?.mount(panel);
    launch.addEventListener('click', () => { void toggle(); });
    // His hand is on the way to the button: the voice starts loading now.
    launch.addEventListener('pointerenter', warmVoice);
    chip.addEventListener('click', () => show());
    S.ui.close.addEventListener('click', () => hidePanel());
    S.ui.interrupt.addEventListener('click', () => interrupt());
    const answer = approved => {
      const ask = S.ask;
      if (ask && sendControl('ask.answer', { plan_id: ask.plan_id, approved })) { S.ask = null; render(); }
    };
    S.ui.askYes.addEventListener('click', () => answer(true));
    S.ui.askNo.addEventListener('click', () => answer(false));
    S.ui.taskStop.addEventListener('click', () => sendControl('task.stop'));
    S.ui.stop.addEventListener('click', () => { void stop('user_stop'); });
    S.ui.pause.addEventListener('click', () => {
      if (!S.active) return;
      const paused = S.ui.pause.dataset.paused === 'true';
      sendControl(paused ? 'session.resume' : 'session.pause', { reason: 'button' });
      S.ui.pause.dataset.paused = String(!paused);
      S.ui.pause.textContent = paused ? 'Pausar' : 'Reanudar';
    });
    S.ui.openAuth.addEventListener('click', () => { void openAuthCenter(); });
    S.ui.authBtn.addEventListener('click', () => { void openAuthCenter(); });
    S.ui.unblockGemini.addEventListener('click', () => { void unblockGemini(); });
    authCenter.querySelector('#ffl-auth-close').addEventListener('click', closeAuthCenter);
    // Match the workspace explorer. Close the focused transient before the
    // resident's document-capture handler collapses its parent workspace.
    window.addEventListener('keydown', ev => {
      if (ev.key === 'Escape' && !authCenter.hidden && authCenter.contains(ev.target)) {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        closeAuthCenter();
      }
    }, true);
    authCenter.querySelector('#ffl-auth-refresh').addEventListener('click', () => { void refreshAuthCenter(); });
    authCenter.querySelector('#ffl-auth-apply').addEventListener('click', () => { void authorizeFromCenter(); });
    authCenter.querySelector('#ffl-auth-stop-all').addEventListener('click', () => { void globalStopFromCenter(); });
    S.ui.authPolicySave.addEventListener('click', () => { void saveProfilePolicyFromCenter(); });
    S.ui.authProfiles.addEventListener('click', ev => {
      const btn = ev.target && ev.target.closest ? ev.target.closest('[data-profile-action]') : null;
      if (!btn) return;
      void profileActionFromCenter(btn.getAttribute('data-profile-id'), btn.getAttribute('data-profile-action'));
    });
    render();
  }

  // -----------------------------------------------------------------------
  // Redesigned P0-P6 authorization center (over the real broker APIs)
  // -----------------------------------------------------------------------
  function authConversationId() {
    return S.conversationId || conversationId() || '';
  }

  /** The owner books the unconfirmed charge as spent; AXX never does it alone. */
  async function unblockGemini() {
    S.ui.unblockGemini.disabled = true;
    try {
      const result = await request('POST', '/axx-api/live/budget/settle', {});
      if (!result?.available) throw new Error('el registro de gasto sigue sin cerrarse');
      S.native.meterBlocked = false;
      setDetail(`Conté $${Number(result.charged_usd || 0).toFixed(2)} como gastados hoy. Vuelvo a Gemini.`);
      if (S.sessionId) await request('POST', '/axx-api/live/native/start', { live_session_id: S.sessionId });
    } catch (error) {
      setDetail('Gemini sigue bloqueado: ' + String(error?.message || error).slice(0, 180));
    } finally {
      S.ui.unblockGemini.disabled = false;
    }
  }

  async function openAuthCenter() {
    buildUi();
    if (S.ui.authCenter.hidden) S.authReturnFocus = document.activeElement;
    S.ui.authCenter.hidden = false;
    S.ui.authCenter.querySelector('#ffl-auth-close').focus({ preventScroll: true });
    await refreshAuthCenter();
  }

  function closeAuthCenter() {
    S.ui.authCenter.hidden = true;
    const target = S.authReturnFocus?.isConnected ? S.authReturnFocus : S.ui.authBtn;
    if (target && target !== document.body) target.focus({ preventScroll: true });
    S.authReturnFocus = null;
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch] || ch));
  }

  async function refreshPolicyProfiles() {
    try {
      const data = await request('GET', '/axx-api/authorization/profiles');
      if (data && Array.isArray(data.profiles)) {
        S.policyProfiles = data.profiles;
        S.activePolicyProfile = data.active_profile || null;
        render();
      }
    } catch { /* el transporte aún no está listo o es un doble de pruebas */ }
  }

  const PROFILE_EFFECTS = [
    { id: 'observe', label: 'Observar' }, { id: 'read', label: 'Leer' },
    { id: 'navigate', label: 'Navegar / abrir' }, { id: 'input', label: 'Entrada' },
    { id: 'local_state', label: 'Estado local' },
    { id: 'external_communication', label: 'Comunicaciones externas', scope: 'destination', placeholder: 'destino (ej. mail.example)' },
    { id: 'publish', label: 'Publicar', scope: 'destination', placeholder: 'destino (ej. docs.example)' },
    { id: 'delete', label: 'Borrar', scope: 'resource', placeholder: 'recurso/ruta concreta (ej. C:/tmp/a.txt)' },
    { id: 'system', label: 'Sistema / terminal', scope: 'command', placeholder: 'comando o app concreta' },
    { id: 'security', label: 'Seguridad', scope: 'resource', placeholder: 'app/recurso concreto' },
    { id: 'purchase', label: 'Compras', scope: 'destination', budget: true, placeholder: 'destino (ej. store.example)' }
  ];
  const PROFILE_CATEGORIES = ['DENY', 'ASK_EACH', 'ASK_ONCE', 'ALLOW_SCOPED', 'ALLOW_PERSISTENT'];

  function sortedProfiles(profiles) {
    const rank = p => (p.status === 'ACTIVE' ? 0 : p.profile_id === 'personal' ? 1 : p.status === 'PAUSED' ? 2 : 3);
    return profiles.slice().sort((a, b) => rank(a) - rank(b) || String(a.name || '').localeCompare(String(b.name || ''), 'es'));
  }

  function renderProfiles(data) {
    const ui = S.ui;
    const profiles = Array.isArray(data?.profiles) ? sortedProfiles(data.profiles) : [];
    if (!ui.authProfiles) return;
    if (!profiles.length) {
      ui.authProfiles.innerHTML = '<div>Sin perfiles de autorización disponibles.</div>';
      renderProfileEditor();
      return;
    }
    ui.authProfiles.innerHTML = profiles.map(p => {
      const status = String(p.status || 'SAVED');
      const active = status === 'ACTIVE';
      const paused = status === 'PAUSED';
      const isPersonal = p.profile_id === 'personal';
      const action = active ? '' : `<button type="button"${isPersonal ? ' class="primary"' : ''} data-profile-action="${paused ? 'resume' : 'activate'}" data-profile-id="${escapeHtml(p.profile_id)}">${paused ? 'Reanudar' : isPersonal ? 'Aceptar y activar' : 'Activar'}</button>`;
      return `<div class="ffl-auth-profile${active ? ' is-active' : ''}${isPersonal ? ' is-personal' : ''}" role="listitem">
        <div class="ffl-auth-profile-title"><strong>${escapeHtml(p.name)}</strong><span class="ffl-auth-profile-tags">${escapeHtml(p.preset)} · ${escapeHtml(p.initiative)} <span class="ffl-auth-profile-state">${escapeHtml(status === 'ACTIVE' ? 'ACTIVO' : status === 'PAUSED' ? 'PAUSADO' : status === 'SAVED' ? 'LISTO' : status)}</span></span></div>
        <div class="ffl-auth-profile-desc">${escapeHtml(p.description || '')}</div>
        ${active ? '<div class="ffl-auth-profile-meta">Aceptado por el propietario. Al iniciar AXX LIVE se aplica a la conversación.</div>' : paused ? '<div class="ffl-auth-profile-meta">Pausado por detención global; reanudar exige tu acción.</div>' : ''}
        ${action}
      </div>`;
    }).join('');
    renderProfileEditor();
  }

  function renderProfileEditor() {
    const ui = S.ui;
    if (!ui.authPolicyEditor || !ui.authPolicySection) return;
    const active = (S.policyProfiles || []).find(p => p.profile_id === (S.activePolicyProfile?.profile_id));
    if (!active || active.status !== 'ACTIVE') {
      ui.authPolicySection.hidden = true;
      ui.authPolicyEditor.innerHTML = '';
      return;
    }
    ui.authPolicySection.hidden = false;
    const rules = Array.isArray(active.rules) ? active.rules : [];
    const matrix = (S.authData?.matrix?.matrix || {})[active.preset] || {};
    ui.authPolicyEditor.innerHTML = PROFILE_EFFECTS.map(def => {
      const rule = rules.find(r => r.effect === def.id) || {};
      const category = rule.category || matrix[def.id] || 'ASK_EACH';
      const scopeValue = def.scope ? ((rule.scope || {})[def.scope] || []).join(', ') : '';
      const budgetValue = def.budget ? (((rule.scope || {}).budget || {}).usd ?? '') : '';
      const options = PROFILE_CATEGORIES.map(cat => `<option value="${cat}"${cat === category ? ' selected' : ''}>${cat}</option>`).join('');
      return `<div class="ffl-policy-row" data-policy-effect="${def.id}">
        <label><span>${escapeHtml(def.label)}</span><select data-policy-category aria-label="Categoría para ${escapeHtml(def.label)}">${options}</select></label>
        ${def.scope ? `<input type="text" data-policy-scope value="${escapeHtml(scopeValue)}" placeholder="${escapeHtml(def.placeholder)}" aria-label="Alcance para ${escapeHtml(def.label)}" autocomplete="off">` : ''}
        ${def.budget ? `<input type="number" min="0" step="0.01" data-policy-budget value="${escapeHtml(budgetValue)}" placeholder="USD máx." aria-label="Presupuesto USD para ${escapeHtml(def.label)}">` : ''}
      </div>`;
    }).join('');
  }

  async function saveProfilePolicyFromCenter() {
    buildUi();
    const active = S.activePolicyProfile;
    if (!active || !active.profile_id) {
      S.ui.authMsg.textContent = 'No hay un perfil activo que guardar.';
      return;
    }
    const previous = Array.isArray(active.rules) ? active.rules : [];
    const byEffect = new Map(previous.map(rule => [rule.effect, rule]));
    const rules = [];
    for (const def of PROFILE_EFFECTS) {
      const row = S.ui.authPolicyEditor.querySelector(`[data-policy-effect="${def.id}"]`);
      if (!row) continue;
      const category = row.querySelector('[data-policy-category]')?.value || 'ASK_EACH';
      const scopeEl = row.querySelector('[data-policy-scope]');
      const scope = scopeEl ? String(scopeEl.value || '').split(',').map(v => v.trim()).filter(Boolean) : [];
      const budgetEl = row.querySelector('[data-policy-budget]');
      const budgetUsd = budgetEl ? Number(String(budgetEl.value || '').replace(',', '.')) : NaN;
      const existing = byEffect.get(def.id) || {};
      const next = { effect: def.id, category, reason: existing.reason || `Perfil ${active.name}: ${def.label}.` };
      if (def.scope && scope.length) next.scope = { [def.scope]: scope };
      if (def.budget && Number.isFinite(budgetUsd) && budgetUsd > 0) next.scope = { ...(next.scope || {}), budget: { usd: budgetUsd } };
      rules.push(next);
    }
    let confirmed = false;
    if (typeof window.confirm === 'function') {
      confirmed = window.confirm(
        `¿Guardar la política avanzada de ${active.name}?\n\n` +
        'El perfil pasará a SAVED y dejará de conceder permisos hasta que lo aceptes explícitamente de nuevo. ' +
        'Las reglas ALLOW de alto impacto solo se permiten con alcance concreto.'
      );
    }
    if (!confirmed) {
      S.ui.authMsg.textContent = 'Guardado cancelado: la política no cambió.';
      return;
    }
    S.ui.authMsg.textContent = 'Guardando política avanzada…';
    try {
      await request('POST', '/axx-api/authorization/profiles/save', { profile_id: active.profile_id, patch: { rules } });
      await refreshAuthCenter(true);
      S.ui.authMsg.textContent = 'Política guardada. El perfil quedó SAVED: acéptalo de nuevo para aplicarlo.';
    } catch (error) {
      S.ui.authMsg.textContent = String(error?.message || error).slice(0, 220);
    }
  }

  async function profileActionFromCenter(profileId, action) {
    buildUi();
    if (!profileId || !['activate', 'resume'].includes(action)) return;
    const profile = (S.policyProfiles || []).find(p => p.profile_id === profileId) || null;
    const label = profile ? `${profile.name} (${profile.preset} · ${profile.initiative})` : profileId;
    let confirmed = false;
    if (profile && typeof window.confirm === 'function') {
      confirmed = window.confirm(
        `¿${action === 'resume' ? 'Reanudar' : 'Aceptar y activar'} el perfil ${label}?\n\n` +
        `Esto registra tu aceptación como propietario de la política del perfil ${profile.preset} con iniciativa ${profile.initiative} ` +
        'y sus exclusiones (por ejemplo, gestores de contraseñas). El perfil no concede permisos por sí solo: ' +
        `al iniciar AXX LIVE se aplicará el nivel ${profile.preset} a la conversación.` +
        (profile.preset === 'P6' ? '\n\nP6: rutina delegada sin preguntas redundantes; comunicaciones externas, publicación, borrado y cambios de sistema piden confirmación; compras y seguridad siguen denegadas por este perfil.' : '')
      );
    } else if (!profile) {
      confirmed = false;
    }
    if (!confirmed) {
      S.ui.authMsg.textContent = 'Aceptación cancelada: el perfil no se modificó.';
      return;
    }
    S.ui.authMsg.textContent = action === 'resume' ? 'Reanudando perfil…' : 'Registrando aceptación del propietario…';
    try {
      const path = action === 'resume' ? '/axx-api/authorization/profiles/resume' : '/axx-api/authorization/profiles/activate';
      const result = await request('POST', path, {
        profile_id: profileId, owner_confirmed: true,
        acceptance_ref: action === 'resume' ? 'owner-ui-resume' : 'owner-ui-activate'
      });
      if (result && Array.isArray(result.profiles)) {
        S.policyProfiles = result.profiles;
        S.activePolicyProfile = result.active_profile || null;
      }
      await refreshAuthCenter(true);
      S.ui.authMsg.textContent = `Perfil ${label} ${action === 'resume' ? 'reanudado' : 'aceptado'} por el propietario. Al iniciar AXX LIVE se aplicará ${profile?.preset || ''} · ${profile?.initiative || ''}.`;
    } catch (error) {
      S.ui.authMsg.textContent = String(error?.message || error).slice(0, 200);
    }
  }

  function renderAuthCenter(data) {
    const ui = S.ui;
    S.authData = data && typeof data === 'object' ? data : null;
    if (data && Array.isArray(data.profiles)) S.policyProfiles = data.profiles;
    if (data && 'active_profile' in data) S.activePolicyProfile = data.active_profile || null;
    renderProfiles(data);
    const effective = data?.effective || {};
    const matrix = data?.matrix || {};
    const scope = effective.scope || {};
    const apps = Array.isArray(scope.applications) ? scope.applications : [];
    const scopeLabel = scope.all_apps ? 'todas las aplicaciones' : (apps.join(', ') || 'conversación');
    const expiryLabel = effective.persistent ? 'hasta revocación (perfil activo)' : (effective.expires_in != null ? `expira en ${Math.max(1, Math.round(effective.expires_in / 60))} min` : 'sin vencimiento');
    ui.authStatus.textContent = effective.active
      ? `Nivel efectivo: ${effective.level || 'P0'} · ${effective.level_label || ''} · ${effective.paused ? 'Pausado' : 'Activo'} · alcance ${scopeLabel} · ${expiryLabel}${effective.profile_id ? ` · perfil ${effective.profile_id}` : ''}`
      : 'Nivel efectivo: P0 Conversación. Sin observación ni control del escritorio. Acepta un perfil o elige un nivel manual; nada se concede automáticamente.';
    if (effective.level && [...ui.authLevel.options].some(o => o.value === effective.level)) ui.authLevel.value = effective.level;
    if (Array.isArray(matrix.effect_classes) && matrix.matrix) {
      const levels = (matrix.levels || []).map(l => l.id);
      const effects = matrix.effect_classes;
      const shortEffect = { external_communication: 'externo', publish: 'publicar', purchase: 'comprar', delete: 'borrar', security: 'segur.', system: 'sistema', navigate: 'navegar', input: 'entrada', local_state: 'estado', observe: 'observar', conversation: 'charla' };
      const head = `<tr><th scope="col">Nivel</th>${effects.map(e => `<th scope="col" title="${escapeHtml(e)}">${escapeHtml(shortEffect[e] || e)}</th>`).join('')}</tr>`;
      const rows = levels.map(level => {
        const meta = (matrix.levels.find(l => l.id === level) || {});
        return `<tr><th scope="row" title="${escapeHtml(meta.label || '')}">${escapeHtml(level)}</th>${effects.map(effect => {
          const cat = (matrix.matrix[level] || {})[effect] || '';
          const short = { DENY: 'NO', ASK_EACH: 'ASK!', ASK_ONCE: 'ASK1', ALLOW_SCOPED: 'OK', ALLOW_PERSISTENT: 'PERSIST' }[cat] || cat;
          return `<td title="${escapeHtml(meta.label || level)} → ${escapeHtml(effect)}: ${escapeHtml(cat)}">${escapeHtml(short)}</td>`;
        }).join('')}</tr>`;
      }).join('');
      ui.authMatrix.innerHTML = `<table class="ffl-auth-matrix"><thead>${head}</thead><tbody>${rows}</tbody></table>`;
    }
    const fmt = row => {
      const scopeJson = JSON.stringify(row.scope || {});
      return `<div><code>${row.policy_id || row.grant_id || ''}</code> ${row.effect || '*'} · ${row.category || ''} · ${row.reason || ''}<br><code>${scopeJson.slice(0, 180)}</code>${row.expires_at ? ` · vence ${new Date(row.expires_at * 1000).toLocaleTimeString()}` : ''}</div>`;
    };
    ui.authPolicies.innerHTML = (data?.policies || []).length ? data.policies.map(fmt).join('') : '<div>Sin políticas persistentes.</div>';
    ui.authGrants.innerHTML = (data?.grants || []).length ? data.grants.map(fmt).join('') : '<div>Sin concesiones temporales activas.</div>';
    ui.authAudit.innerHTML = (data?.audit || []).slice(-12).reverse().map(row =>
      `<div><code>${new Date((row.at || 0) * 1000).toLocaleTimeString()}</code> ${row.level || ''} · ${row.effect || ''} · <strong>${row.decision || ''}</strong> (${row.reason_code || ''})</div>`
    ).join('') || '<div>Sin decisiones auditadas todavía.</div>';
  }

  async function refreshAuthCenter(preserveMessage = false) {
    buildUi();
    const cid = authConversationId();
    try {
      const center = await request('GET', `/axx-api/authorization/center?conversation_id=${encodeURIComponent(cid)}`);
      renderAuthCenter(center);
      if (!preserveMessage) S.ui.authMsg.textContent = '';
    } catch (error) {
      S.ui.authCenter.hidden = false;
      S.ui.authMsg.textContent = String(error?.message || error).slice(0, 180);
    }
  }

  async function authorizeFromCenter() {
    buildUi();
    const cid = authConversationId();
    const level = S.ui.authLevel.value;
    const apps = S.ui.authApps.value.split(',').map(s => s.trim()).filter(Boolean);
    const duration = Number(S.ui.authDuration.value) || 30;
    const body = {
      conversation_id: cid, level, scope: 'desktop', duration_minutes: duration,
      all_apps: apps.length === 0, applications: apps,
      observe: level !== 'P0', input: ['P3', 'P4', 'P5', 'P6'].includes(level),
      live_context: ['P1', 'P2', 'P3', 'P4', 'P5', 'P6'].includes(level),
      computer_use: ['P3', 'P4', 'P5', 'P6'].includes(level)
    };
    S.ui.authMsg.textContent = 'Aplicando nivel…';
    try {
      const result = await request('POST', '/axx-api/authorization/authorize', body);
      await refreshAuthCenter(true);
      S.ui.authMsg.textContent = `Nivel ${result?.permission?.level || level} aceptado explícitamente para esta sesión.`;
    } catch (error) {
      S.ui.authMsg.textContent = String(error?.message || error).slice(0, 180);
    }
  }

  async function globalStopFromCenter() {
    buildUi();
    S.ui.authMsg.textContent = 'Deteniendo todo…';
    try {
      const result = await request('POST', '/axx-api/authorization/revoke-all', {});
      if (S.active) await stop('global_authorization_stop');
      await refreshAuthCenter(true);
      S.ui.authMsg.textContent = `Detención global aplicada: ${result?.revoked_modes || 0} modos, ${result?.revoked_grants || 0} concesiones y ${result?.paused_profiles || 0} perfiles pausados.`;
    } catch (error) {
      S.ui.authMsg.textContent = String(error?.message || error).slice(0, 180);
    }
  }

  function idleDetailText() {
    const base = 'Pulsa AXX LIVE para hablar sin turnos. El micrófono solo se abre al iniciar la sesión.';
    const active = S.activePolicyProfile;
    if (active) {
      return `${base} Perfil del propietario activo: ${active.name} (${active.preset} · ${active.initiative}).`;
    }
    const saved = (S.policyProfiles || []).find(p => p && p.profile_id === 'personal' && p.status !== 'REVOKED');
    if (saved) {
      return `${base} Perfil ${saved.name} listo: acéptalo en Autorizaciones para aplicar ${saved.preset} · ${saved.initiative}.`;
    }
    return base;
  }

  function renderTask() {
    const { task, ask, ui } = S;
    ui.task.hidden = !(S.active && (task || ask));
    ui.task.querySelector('.ffl-task-text').textContent = ask ? '' : task?.text || '';
    ui.task.querySelector('.ffl-task-step').textContent = ask ? ask.question
      : task?.paused ? 'En pausa. Di «sigue» y continúo.' : task?.step ? `Paso ${task.number}: ${task.step}` : 'Mirando la ventana…';
    ui.askYes.textContent = ask?.whole_task ? 'Autorizar toda la tarea' : 'Sí, hazlo';
    ui.askYes.hidden = ui.askNo.hidden = !ask;
    ui.taskStop.hidden = !task || Boolean(ask);  // «No» already ends it
  }

  function render() {
    if (!S.ui.panel) return;
    renderTask();
    const active = S.active || S.starting;
    const state = active ? S.uiState : 'idle';
    if (active !== S.presenting) {
      S.presenting = active;
      document.body.classList.toggle('ffl-presenting', active);
      Axx.notch?.syncLiveAvatar?.();
      Axx.app?.renderer?.resize?.();
      void Axx.app?.updateHitMap?.();
    }
    const label = state === 'listening' && (S.micMuted || !S.capturing)
      ? (S.micMuted ? 'Micrófono silenciado' : 'Por texto') : STATE_LABELS[state] || STATE_LABELS.idle;
    S.ui.launch.setAttribute('aria-pressed', String(active));
    S.ui.launch.setAttribute('aria-expanded', String(!S.ui.panel.hidden));
    const textNode = S.ui.launch.querySelector('span');
    if (textNode) textNode.textContent = active ? 'AXX LIVE activo' : 'AXX LIVE';
    S.ui.panel.dataset.state = state;
    document.documentElement.dataset.axxLive = active ? state : 'off';
    S.ui.stateLabel.textContent = label;
    if (S.ui.stable.textContent !== S.transcript.stable) S.ui.stable.textContent = S.transcript.stable || '';
    S.ui.provisional.textContent = S.transcript.provisional ? (S.transcript.stable ? ' ' : '') + S.transcript.provisional : '';
    const idleHint = idleDetailText();
    S.ui.detail.textContent = S.detail || (active ? '' : idleHint);
    S.ui.detail.classList.toggle('ffl-routine', active && /^(Te oí:|Te escucho[.…]|Puedes escribir sin|Micrófono no disponible|Comprendiendo…|Micrófono (silenciado localmente|reactivado)|Texto enviado a la misma sesión)/.test(S.detail));
    S.ui.chip.hidden = !active || !S.ui.panel.hidden;  // the chip reopens a hidden panel; with the panel open it only repeated its status
    S.ui.chip.dataset.state = state;
    S.ui.chipText.textContent = S.task?.step ? `Paso ${S.task.number} · ${S.task.step}` : `AXX LIVE · ${label}`;
    S.ui.interrupt.hidden = !active;
    S.ui.pause.hidden = !active;
    S.ui.stop.hidden = !active;
    if (!active && S.ui.panel.classList.contains('ffl-more-open')) {
      S.ui.panel.classList.remove('ffl-more-open');
      S.ui.panel.querySelector('#ffl-more')?.setAttribute('aria-expanded', 'false');
    }
    S.ui.openAuth.hidden = !(active && /autoriz|permiso|observa|perfil|acepta/i.test(S.detail || ''));
    S.ui.unblockGemini.hidden = !(active && S.native.meterBlocked);
    if (S.ui.authBtn) {
      const activeProfile = S.activePolicyProfile;
      S.ui.authBtn.textContent = 'Permisos';  // preset codes like P6 I2 stay in the tooltip, not the everyday label
      S.ui.authBtn.title = activeProfile
        ? `${activeProfile.name} (${activeProfile.preset} ${activeProfile.initiative}): perfil aceptado por el propietario`
        : 'Centro de autorizaciones P0–P6';
    }
    S.ui.meter.style.width = `${Math.round(clamp(S.local.meter, 0, 1) * 100)}%`;
    if (state !== 'idle') {
      document.documentElement.dataset.axxLiveState = state;
    }
    publishPresence(state);
  }

  // -----------------------------------------------------------------------
  // ONE TOUCH presence/audio helpers (real events only; no fake animation)
  // -----------------------------------------------------------------------
  function publishPresence(state, extra = {}) {
    const active = Boolean(S.active || S.starting);
    const current = active ? (state || S.uiState || 'idle') : 'idle';
    const engine = S.native.mode || 'automatic';
    const data = {
      state: current, active, engine,
      effectiveMode: S.native.effectiveMode || 'hybrid',
      native: Boolean(S.native.active), capturing: Boolean(S.capturing),
      pointing: Boolean(extra.pointing), blocked: extra.blocked || null,
      at: now()
    };
    for (const el of [document.documentElement, document.body]) {
      if (!el || !el.dataset) continue;
      el.dataset.axxLiveState = current;
      el.dataset.axxLiveEngine = engine;
      el.dataset.axxLiveNative = data.native ? 'true' : 'false';
      if (extra.pointing !== undefined) el.dataset.axxLivePointing = extra.pointing ? 'true' : 'false';
    }
    window.dispatchEvent(new CustomEvent('axx-live-presence', { detail: data }));
  }

  function ensureNativeAudio() {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!S.native.ctx) {
      try { S.native.ctx = new AC(); } catch { return null; }
    }
    if (S.native.ctx.state === 'suspended') {
      try { void S.native.ctx.resume().catch(() => {}); } catch {}
    }
    return S.native.ctx;
  }

  function decodeBase64Bytes(b64) {
    const binary = atob(String(b64 || ''));
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
  }

  function enqueueNativeAudio(b64, sampleRate = 24000, generation = null) {
    if (!S.active || outputMuted()) return false;
    if (generation != null && Number(generation) < Number(S.native.generation || 0)) return false;
    let bytes;
    try { bytes = decodeBase64Bytes(b64); } catch { return false; }
    if (!bytes.length) return false;
    const ctx = ensureNativeAudio();
    if (!ctx) return false;
    try {
      const count = Math.floor(bytes.byteLength / 2);
      const view = new DataView(bytes.buffer, bytes.byteOffset, count * 2);
      const buffer = ctx.createBuffer(1, count, Number(sampleRate) || 24000);
      const channel = buffer.getChannelData(0);
      for (let i = 0; i < count; i++) channel[i] = view.getInt16(i * 2, true) / 32768;
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      const startAt = Math.max(ctx.currentTime + 0.02, Number(S.native.nextTime) || 0);
      S.native.nextTime = startAt + buffer.duration;
      S.native.sources.add(source);
      source.onended = () => {
        S.native.sources.delete(source);
        if (S.native.sources.size === 0) S.native.nextTime = ctx.currentTime;
      };
      source.start(startAt);
      return true;
    } catch {
      // AudioContext bloqueado o cerrado: el texto/caption sigue visible y Native conserva el estado real.
      return false;
    }
  }

  function stopNativeAudio(closeContext = false) {
    for (const source of Array.from(S.native.sources)) {
      try { source.stop(); } catch {}
    }
    S.native.sources.clear();
    S.native.nextTime = 0;
    if (closeContext && S.native.ctx) {
      try { void S.native.ctx.close?.(); } catch {}
      S.native.ctx = null;
    }
  }

  function liveVoice() {
    const chosen = Axx.symbiosis?.reader?.voiceURI || '';
    return Axx.nativeVoice?.resolveLiveVoice?.(chosen, true) || chosen;
  }

  // Loads the voice unless it was asked for a moment ago; the backend lets it go after 20 quiet minutes.
  function warmVoice() {
    if (now() - (S.voiceWarmAt ?? -Infinity) < 600000) return;
    S.voiceWarmAt = now();
    try { Axx.nativeVoice?.prepareVoice?.(liveVoice()); } catch {}
  }

  // The short words LIVE says first are made once, while nobody talks; afterwards they sound at once.
  async function prepareLeads(epoch) {
    const voice = liveVoice(), key = 'axx.live.leads';
    const texts = (Axx.voicePhrases || []).filter(item => ['quick_lead', 'action_lead', 'still_lead', ...Axx.voiceConversation.liveLeads.map(([context]) => context)].includes(item.context)).map(item => item.text);
    const mark = `${voice}:${texts.length}`;
    if (!voice.startsWith('piper:') || localStorage.getItem(key) === mark) return;
    for (const text of texts) {
      while (epoch === S.lifecycle && S.active && (S.uiState !== 'listening' || localTtsAudible())) await new Promise(resolve => setTimeout(resolve, 1000));
      if (epoch !== S.lifecycle || !S.active) return;
      await request('POST', '/axx-api/speech/synthesize', { text, voice, rate: 0, volume: 100 });
    }
    localStorage.setItem(key, mark);
  }

  // An order that takes a moment gets a short word, so the owner knows AXX heard it.
  function scheduleActionLead() {
    clearTimeout(S.actionLead);
    if (Axx.companion?.data?.prefs?.voicePhrases === false || Axx.companion?.data?.prefs?.voiceLanguage === 'en') return;
    S.actionLead = setTimeout(() => {
      if (!S.active || S.uiState !== 'acting' || S.ownerSpeaking || S.native.active || outputMuted() || localTtsAudible() || Axx.companion?.pending) return;
      const lead = Axx.voiceConversation?.select?.('action_lead');
      if (!lead) return;
      Axx.companion._forceVoiceReplyOnce = true;
      if (Axx.companion.speakReply?.(lead)) S.leadUntil = now() + 3000;
    }, 700);
  }

  function outputMuted() {
    return S.localControlHold || S.session?.manual_mode === true || S.replyMuted || S.profile?.tts?.silent_mode === true || Axx.companion?.data?.prefs?.mutedAll === true;
  }

  function holdControlLocally() {
    S.localControlHold = true;
    invalidateTextTurns();
    S.capturing = false;
    stopNativeAudio();
    stopTTS({ notifyBackend: false, reason: 'owner_takeover' });
    stopLocalResources();
    clearPointing();
    setState('needs_attention', 'Entrada y voz locales detenidas. Comprobando la detención del escritorio…');
  }

  function applyControlSnapshot(snapshot) {
    if (!S.active || !snapshot || snapshot.live_session_id !== S.sessionId
        || !Number.isInteger(snapshot.generation) || snapshot.generation < (S.session?.generation || 0)
        || !Number.isInteger(snapshot.control?.epoch)
        || snapshot.control.epoch < (S.session?.control?.epoch || 0)
        || typeof snapshot.manual_mode !== 'boolean') return false;
    S.session = { ...S.session, ...snapshot };
    S.localControlHold = snapshot.manual_mode;
    if (snapshot.manual_mode) {
      holdControlLocally();
      setState(snapshot.control.state === 'manual' ? 'paused' : 'needs_attention',
        snapshot.control.state === 'manual'
          ? 'Tienes el control: AXX no escucha ni actúa. Pulsa «Abrir micrófono» para volver a hablar.'
          : 'Entrada local detenida. La detención del escritorio requiere comprobación.');
    } else {
      setState('idle', 'Control manual finalizado. Pulsa «Abrir micrófono» para volver a hablar.');
    }
    return true;
  }

  function setReplyMuted(muted) {
    const wasMuted = S.replyMuted;
    S.replyMuted = muted === true;
    if (wasMuted && !S.replyMuted) S.native.generation = Math.max(S.native.generation, S.native.outputGeneration) + 1;
    if (S.replyMuted) {
      stopNativeAudio();
      S.native.generation = Math.max(S.native.generation, S.native.outputGeneration) + 1;
      stopTTS({ notifyBackend: false, reason: 'reply_mute' });
    }
    return S.replyMuted;
  }

  function markCapturing() {
    if (!S.active || S.localControlHold || S.session?.manual_mode === true || S.capturing) return;
    S.capturing = true;
    const detail = S.native.active || ['native', 'duplex_experimental'].includes(S.native.effectiveMode)
      ? 'Te escucho por Native Live. Habla con naturalidad.'
      : S.native.mode === 'native' ? 'Te escucho en modo Hybrid: Native Live no está disponible.'
      : (S.duplexFull ? 'Te escucho. Habla con naturalidad; puedes interrumpir a Axx.' : 'Te escucho. Full-duplex degradado: usa Interrumpir durante la voz.');
    setState('listening', detail);
    window.dispatchEvent(new CustomEvent('axx-live-capturing', {
      detail: { live_session_id: S.sessionId, frames: S.sentFrames, engine: S.native.mode }
    }));
  }

  function clearPointing() {
    clearTimeout(S.pointingTimer);
    S.pointingTimer = null;
    S.native.lastPointing = null;
    try { S.cursors?.clear?.({ keepLayer: true }); } catch {}
    publishPresence(S.uiState, { pointing: false });
  }

  function pointingTarget(event) {
    const receipt = event?.receipt || {};
    const p = event?.pointing || receipt.pointing || receipt.extra?.axx_pointing;
    // No synthetic viewport, monitor, DPI, revision or observation IDs.
    if (!S.active || !p || p.live_session_id !== S.sessionId || !p.observation_id
        || !p.window_id || !p.monitor_id || !Number.isFinite(p.dpi) || p.dpi <= 0
        || !Number.isInteger(p.intent_revision) || p.intent_revision !== S.session?.intent_revision
        || !Number.isFinite(p.expires_at_ms) || p.expires_at_ms <= Date.now()
        || p.expires_at_ms > Date.now() + 10000
        || !Number.isFinite(p.surface_width) || p.surface_width <= 0
        || !Number.isFinite(p.surface_height) || p.surface_height <= 0
        || !Number.isInteger(p.fencing_token) || !event.operation_id
        || !Number.isFinite(p.point?.x) || !Number.isFinite(p.point?.y)) return null;
    return { ...p, x: p.point.x, y: p.point.y, label: String(p.label || '').slice(0, 120) };
  }

  function showPointingFromEvent(event) {
    const target = pointingTarget(event);
    clearPointing();
    if (!target) return false;
    try {
      if (!S.cursors && window.AxxVirtualCursors?.VirtualCursorOverlay)
        S.cursors = new window.AxxVirtualCursors.VirtualCursorOverlay();
      if (!S.cursors) return false;
      S.cursors.applyTelemetryFrame({
        ...target, cursor_id: 'live:' + event.operation_id, agent_id: 'AXX',
        correlating_event_id: event.operation_id, event_type: 'tool.completed',
        action_state: 'verified', surface_type: 'screen'
      });
    } catch { return false; }
    S.native.lastPointing = target;
    publishPresence(S.uiState, { pointing: true });
    window.dispatchEvent(new CustomEvent('axx-magic-pen-point', {
      detail: { ...target, operation_id: event.operation_id, source: 'verified_live_event' }
    }));
    S.pointingTimer = setTimeout(clearPointing, Math.min(1600, target.expires_at_ms - Date.now()));
    return true;
  }

  function setState(state, detail) {
    if (!STATE_LABELS[state]) state = 'understanding';
    const changed = S.uiState !== state;
    S.uiState = state;
    if (typeof detail === 'string' && detail) S.detail = detail;
    render();
    if (changed) {
      try { Axx.resident?.activity?.(); } catch {}
      window.dispatchEvent(new CustomEvent('axx-live-state', { detail: { state, label: STATE_LABELS[state], active: S.active, live_session_id: S.sessionId } }));
    }
  }

  function setTranscript(stable, provisional) {
    S.transcript.stable = String(stable || '');
    S.transcript.provisional = String(provisional || '');
    render();
    Axx.liveCaptions?.owner();
  }

  function show() {
    buildUi();
    S.ui.panel.hidden = false;
    render();
  }

  function hidePanel() {
    if (S.ui.panel) S.ui.panel.hidden = true;
    render();
  }

  // -----------------------------------------------------------------------
  // Transport + audio capture
  // -----------------------------------------------------------------------
  function transport() {
    if (window.__axxLiveTransport) return window.__axxLiveTransport;
    if (!Axx.isNative || !Axx.isNative()) {
      throw new Error('AXX LIVE requiere la aplicación Axx para Windows (transporte nativo).');
    }
    return {
      request: (method, path, body) => Axx.backendRequest(method, path, body),
      socketUrl: async ticket => {
        if (typeof Axx.nativeInvoke === 'function') return Axx.nativeInvoke('live_socket_url', { ticket });
        if (window.__TAURI__?.core?.invoke) return window.__TAURI__.core.invoke('live_socket_url', { ticket });
        throw new Error('No se pudo obtener el canal WebSocket nativo.');
      }
    };
  }

  async function request(method, path, body = null) {
    const t = S.transport || transport();
    if (typeof t.request === 'function') return t.request(method, path, body);
    return Axx.backendRequest(method, path, body);
  }

  function conversationId() {
    const cid = Axx.chatWorkspace?.active?.id || Axx.chatWorkspace?.conversationId || S.lastConversationId;
    if (typeof cid === 'string' && cid) return cid;
    const input = document.getElementById('chat-message');
    if (input?.dataset?.conversationId) return input.dataset.conversationId;
    return null;
  }

  async function openMicrophone(t) {
    const constraints = {
      audio: {
        // The browser's noise suppression eats short words: «sí, dale» was missed half the time on a real microphone.
        echoCancellation: true, noiseSuppression: false, autoGainControl: true, channelCount: 1,
        ...(Axx.nativeVoice?.liveDeviceId ? { deviceId: { exact: Axx.nativeVoice.liveDeviceId } } : {})
      },
      video: false
    };
    let stream;
    if (typeof t.getUserMedia === 'function') {
      stream = await t.getUserMedia(constraints);
    } else {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Este entorno no ofrece captura de micrófono.');
      stream = await navigator.mediaDevices.getUserMedia(constraints);
    }
    if (!stream || !stream.getAudioTracks || !stream.getAudioTracks().length) {
      throw new Error('No se recibió una pista de micrófono válida.');
    }
    const track = stream.getAudioTracks()[0];
    let settings = {};
    let capabilities = {};
    try { settings = track.getSettings?.() || {}; } catch {}
    try { capabilities = track.getCapabilities?.() || {}; } catch {}
    const forcedAec = typeof t.aecAvailable === 'boolean' ? t.aecAvailable : undefined;
    const aec = forcedAec !== undefined ? forcedAec : settings.echoCancellation === true;
    return { stream, track, settings, capabilities, aec };
  }

  async function startAudioPipeline(t, stream) {
    const epoch = S.lifecycle;
    const assertPipeline = () => { if (epoch !== S.lifecycle) throw new Error("Captura cancelada."); };
    if (typeof t.createAudioPipeline === 'function') {
      // Browser/runtime test adapter: returns {sendFrame, stop} with real or synthetic frames.
      const pipeline = await t.createAudioPipeline({ stream, onFrame: handleWorkletFrame });
      if (epoch !== S.lifecycle) { pipeline?.stop?.(); assertPipeline(); }
      if (pipeline && typeof pipeline.stop === 'function') S.fallbackProcessor = pipeline;
      S.workletMode = 'test-adapter';
      return pipeline;
    }
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) throw new Error('Web Audio no está disponible en esta versión de WebView2.');
    const ctx = new Ctx({ latencyHint: 'interactive' });
    S.ctx = ctx;
    await ctx.resume().catch(() => {});
    assertPipeline();
    if (ctx.state !== 'running') throw new Error('El audio está suspendido; vuelve a pulsar AXX LIVE.');
    S.deviceRate = Math.round(ctx.sampleRate || 48000);
    const source = ctx.createMediaStreamSource(stream);
    S.source = source;
    if (ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
      await ctx.audioWorklet.addModule('scripts/live/pcm-worklet.js');
      assertPipeline();
      const node = new AudioWorkletNode(ctx, 'axx-pcm-worklet', {
        numberOfInputs: 1, numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit',
        processorOptions: { targetRate: S.sampleRate, frameMs: 20 }
      });
      node.port.onmessage = event => {
        const data = event.data;
        if (!data || data.type !== 'frame') return;
        handleWorkletFrame(data);
      };
      source.connect(node);
      S.node = node;
      S.workletMode = 'audio_worklet';
      return { stop() { try { node.port.onmessage = null; node.disconnect(); } catch {} } };
    }
    // Compatibility fallback for older WebView2 builds: ScriptProcessor still
    // sends the same 16 kHz/20 ms PCM frames over the same WebSocket protocol.
    const proc = ctx.createScriptProcessor(1024, 1, 1);
    const silent = ctx.createGain();
    silent.gain.value = 0;
    const ring = [];
    let resamplePos = 0;
    let out = [];
    proc.onaudioprocess = ev => {
      const input = ev.inputBuffer.getChannelData(0);
      const ratio = ctx.sampleRate / S.sampleRate;
      ring.push(...input);
      while (out.length < 320 * 2) {
        const i0 = Math.floor(resamplePos);
        if (i0 + 1 >= ring.length) break;
        const a = ring[i0], b = ring[i0 + 1], frac = resamplePos - i0;
        out.push(a + (b - a) * frac);
        resamplePos += ratio;
      }
      while (out.length >= 320) {
        const frame = out.splice(0, 320);
        const pcm = new Int16Array(320); let sum = 0;
        for (let i = 0; i < 320; i++) { const v = clamp(frame[i], -1, 1); pcm[i] = Math.round(v * 32767); sum += v * v; }
        handleWorkletFrame({ pcm: pcm.buffer, rms: Math.sqrt(sum / 320), sampleRate: S.sampleRate, deviceRate: ctx.sampleRate });
      }
      const drop = Math.min(ring.length, Math.floor(resamplePos));
      if (drop > 0) { ring.splice(0, drop); resamplePos -= drop; }
      if (ring.length > 16384) { const extra = ring.length - 8192; ring.splice(0, extra); resamplePos = Math.max(0, resamplePos - extra); }
    };
    source.connect(proc); proc.connect(silent); silent.connect(ctx.destination);
    S.node = proc; S.fallbackProcessor = { stop() { try { proc.onaudioprocess = null; proc.disconnect(); silent.disconnect(); } catch {} } };
    S.workletMode = 'script_processor_fallback';
    return S.fallbackProcessor;
  }

  // -----------------------------------------------------------------------
  // Binary frames + local double-talk ducking
  // -----------------------------------------------------------------------
  function sendControl(type, extra = {}) {
    const ws = S.ws;
    if (!ws || ws.readyState !== 1) return false;
    try {
      ws.send(JSON.stringify({ type, client_mono_ms: roundMs(now()), ...extra }));
      return true;
    } catch { return false; }
  }

  const roundMs = value => Math.round(Number(value || 0) * 1000) / 1000;

  function packAudioFrame(pcmBuffer, sampleRate, seq, captureMonoMs) {
    const pcm = new Uint8Array(pcmBuffer);
    const bytes = new Uint8Array(24 + pcm.byteLength);
    const view = new DataView(bytes.buffer);
    bytes.set([0x41, 0x58, 0x4c, 0x31], 0); // AXL1
    view.setUint8(4, 0);                     // flags
    view.setUint8(5, 1);                     // version
    view.setUint16(6, 24, true);             // header length
    view.setUint32(8, seq >>> 0, true);
    view.setFloat64(12, captureMonoMs, true);
    view.setUint16(20, sampleRate, true);
    view.setUint16(22, pcm.byteLength / 2, true);
    bytes.set(pcm, 24);
    return bytes.buffer;
  }

  function localTtsAudible() {
    return Boolean(S.tts.active && S.tts.audible) ||
      ['starting', 'speaking'].includes(Axx.symbiosis?.reader?.state);
  }

  function attenuateLocal(reason) {
    if (!localTtsAudible() || S.tts.attenuated) return;
    const onset = S.local.voiceOnsetAt || now();
    const started = now();
    let applied = 0;
    for (const chain of activeVoiceChains) {
      try {
        const ctx = chain.context;
        const gain = chain.level?.gain;
        if (gain && ctx) {
          gain.cancelScheduledValues(ctx.currentTime);
          gain.setValueAtTime(Math.min(Number(gain.value) || 0.05, 0.03), ctx.currentTime);
          gain.setTargetAtTime(0.0001, ctx.currentTime, 0.003);
          applied++;
        }
      } catch {}
    }
    const elapsed = now() - started;
    const latency = Math.max(0, now() - onset);
    S.tts.attenuated = true;
    S.tts.ducking = true;
    S.local.duckLatency = roundMs(latency);
    sendControl('barge_in.duck', { latency_ms: roundMs(latency), local_apply_ms: roundMs(elapsed), chains: applied, reason });
    window.dispatchEvent(new CustomEvent('axx-live-duck', { detail: { latency_ms: roundMs(latency), chains: applied, reason } }));
  }

  // A cut voice waits where it stopped: «ajá», a cough or «sigue» go on from that very syllable.
  function holdVoice() {
    const reader = Axx.symbiosis?.reader;
    if (!['starting', 'speaking'].includes(reader?.state)) return;
    const cut = S.cut = { chunks: reader.chunks, at: now(), heard: S.ownerSpeaking };
    reader.pause();
    // The backend asks for more than two loud frames: if it heard nobody, that was a click.
    setTimeout(() => { if (S.cut === cut && !cut.heard) resumeVoice(); }, 700);
  }

  function voiceHeld(within = 600000) {
    const reader = Axx.symbiosis?.reader;
    return Boolean(S.cut && reader?.state === 'paused' && reader.chunks === S.cut.chunks && now() - S.cut.at < within);
  }

  function resumeVoice(within) {
    const held = voiceHeld(within) && S.active && !outputMuted();
    if (held) { restoreLocalChains(); Axx.symbiosis.reader.play(); }
    if (held || !voiceHeld()) S.cut = null;
    return held;
  }

  // The model only knows what it wrote; when he cut the voice, this is what he really heard.
  function markHeard() {
    if (!voiceHeld()) return;
    const reader = Axx.symbiosis.reader, audio = reader.nativeAudio, chunk = reader.chunks[reader.index] || '';
    const played = audio?.duration > 0 ? chunk.slice(0, Math.round(chunk.length * audio.currentTime / audio.duration)).replace(/\S*$/, '') : '';
    const message = Axx.companion?.data?.messages?.findLast?.(item => item.role === 'assistant' && item.source === 'model');
    if (message) message.heard = (reader.chunks.slice(0, reader.index).join(' ') + ' ' + played).trim().slice(-80);
  }

  function restoreLocalChains() {
    for (const chain of activeVoiceChains) {
      try {
        if (Axx.voiceAudio?.applyContext) Axx.voiceAudio.applyContext(chain, S.tts.text || '');
        else if (chain.level?.gain && chain.context) chain.level.gain.setTargetAtTime(1, chain.context.currentTime, 0.02);
      } catch {}
    }
    S.tts.attenuated = false;
    S.tts.ducking = false;
  }

  function handleWorkletFrame(data) {
    if (!S.active || S.localControlHold || S.session?.manual_mode === true || !data || !S.ws) return;
    const rms = Number.isFinite(data.rms) ? data.rms : 0;
    // Without confirmed echo cancellation the microphone would hear AXX's own voice as his words.
    if (!S.duplexFull && localTtsAudible()) return;
    S.local.lastRms = rms;
    S.local.meter = S.local.meter * 0.65 + clamp((20 * Math.log10(Math.max(rms, 1e-5)) + 60) / 60, 0, 1) * 0.35;
    if (!localTtsAudible()) {
      if (rms < 0.03) {
        S.local.calibrated = Math.min(200, S.local.calibrated + 1);
        if (S.local.calibrated > 8) S.local.noise = S.local.noise * 0.985 + rms * 0.015;
      }
      S.local.voiceRun = 0;
      S.local.voiceOnsetAt = 0;
    } else if (S.duplexFull) {
      const threshold = Math.max(0.018, S.local.noise * 2.4 + 0.004);
      if (rms > threshold) {
        S.local.lastLoudAt = now();
        if (!S.local.voiceRun) S.local.voiceOnsetAt = now();
        S.local.voiceRun++;
        if (S.local.voiceRun >= 2) {
          if (S.tts.active) attenuateLocal('double_talk');
          else {
            // Existing reader (for example a chat follow-up answer) has no
            // backend TTS generation: stop it with a manual barge-in.
            S.tts.attenuated = true;
            manualInterruptFromVoice();
          }
        }
      } else {
        S.local.voiceRun = 0;
        S.local.voiceOnsetAt = 0;
        // A click lowered the voice and nobody spoke: give the sentence its volume back.
        if (S.tts.active && S.tts.attenuated && now() - S.local.lastLoudAt > 400) restoreLocalChains();
      }
    }
    if (S.ui.meter && (data.seq % 3 === 0)) S.ui.meter.style.width = `${Math.round(clamp(S.local.meter, 0, 1) * 100)}%`;
    const ws = S.ws;
    if (!ws || ws.readyState !== 1) return;
    if (typeof ws.bufferedAmount === 'number' && ws.bufferedAmount > 262144) {
      S.droppedFrames++;
      return;
    }
    const seq = S.seq++;
    const frame = packAudioFrame(data.pcm, S.sampleRate, seq, Number.isFinite(data.monoMs) ? data.monoMs : now());
    try {
      ws.send(frame);
      S.sentFrames++;
      markCapturing();
      S.ring.push({ seq, at: now(), rms: roundMs(rms), sampleRate: S.sampleRate });
      if (S.ring.length > 16) S.ring.shift();
      if (typeof window.__axxLiveTest?.onFrame === 'function') {
        try { window.__axxLiveTest.onFrame({ seq, rms, sampleRate: S.sampleRate }); } catch {}
      }
    } catch { S.droppedFrames++; }
  }

  // -----------------------------------------------------------------------
  // Voice chains (attenuation actually touches the existing reader output)
  // -----------------------------------------------------------------------
  const activeVoiceChains = new Set();
  function wrapVoiceAudio() {
    const va = Axx.voiceAudio;
    if (!va || va.__fflWrapped) return;
    va.__fflWrapped = true;
    const origChain = va.chain?.bind(va);
    if (origChain) {
      va.chain = function (ctx, voice) {
        const chain = origChain(ctx, voice);
        if (chain) {
          activeVoiceChains.add(chain);
          const dispose = chain.dispose?.bind(chain);
          chain.dispose = () => { activeVoiceChains.delete(chain); dispose?.(); };
          const timer = setInterval(() => { if (!activeVoiceChains.has(chain)) clearInterval(timer); }, 30000);
          if (timer.unref) timer.unref();
        }
        return chain;
      };
    }
    const origAttach = va.attach?.bind(va);
    if (origAttach) {
      va.attach = function (element, voice) {
        const chain = origAttach(element, voice);
        if (chain) {
          activeVoiceChains.add(chain);
          const dispose = chain.dispose?.bind(chain);
          chain.dispose = () => { activeVoiceChains.delete(chain); dispose?.(); };
        }
        return chain;
      };
    }
  }

  // -----------------------------------------------------------------------
  // Reader hooks + TTS streaming over the existing voices
  // -----------------------------------------------------------------------
  function hookReader() {
    const reader = Axx.symbiosis?.reader;
    if (!reader || reader.__fflHooked) return reader || null;
    reader.__fflHooked = true;
    S.reader = reader;
    S.readerOnChange = reader.onChange;
    S.readerOnError = reader.onError;
    S.readerOnEnded = reader.onEnded;
    reader.onChange = function () {
      try { S.readerOnChange?.apply(this, arguments); } catch {}
      onReaderChange(reader);
    };
    reader.onError = function (message) {
      try { S.readerOnError?.apply(this, arguments); } catch {}
      if (S.tts.active) {
        S.tts.active = false;
        restoreLocalChains();
        sendControl('tts.error', { tts_generation: S.tts.serverGeneration, message: String(message || '').slice(0, 180) });
        setState('listening', 'No se pudo reproducir la voz. El texto permanece visible.');
      }
    };
    reader.onEnded = function () {
      try { S.readerOnEnded?.apply(this, arguments); } catch {}
      if (S.tts.active) finishTTS();
    };
    return reader;
  }

  function sendHeardChunks(reader) {
    if (!S.tts.active) return;
    const chunks = Array.isArray(reader.chunks) ? reader.chunks : [];
    S.tts.chunks = chunks.slice();
    const index = Number(reader.index) || 0;
    let upto = -1;
    if (reader.state === 'speaking' || reader.state === 'starting') {
      // Only chunks strictly before the current one are known to be complete.
      upto = index - 1;
      if (reader.state === 'starting' && upto < 0) upto = -1;
    } else if (reader.state === 'ended') {
      upto = chunks.length - 1;
    }
    if (upto > S.tts.completedIndex) {
      const text = chunks.slice(S.tts.completedIndex + 1, upto + 1).join(' ').trim();
      S.tts.completedIndex = upto;
      if (text) sendControl('tts.played', { text, tts_generation: S.tts.serverGeneration });
    }
  }

  function markTrace(stage, extra = {}) {
    const sid = extra.liveSessionId || S.sessionId;
    if (!sid || !stage) return;
    const payload = { live_session_id: sid, stage };
    if (extra.turnId) payload.turn_id = extra.turnId;
    if (extra.bridgePhrase) payload.bridge_phrase = true;
    if (extra.meta && typeof extra.meta === 'object') payload.meta = extra.meta;
    try { void request('POST', '/axx-api/live/traces/mark', payload).catch(() => {}); } catch {}
  }

  function onReaderChange(reader) {
    if (!S.tts.active || S.reader !== reader) return;
    if (['speaking', 'starting'].includes(reader.state) && !S.tts.firstAudioSent && reader.state === 'speaking') {
      S.tts.firstAudioSent = true;
      const firstMs = roundMs(now() - S.tts.startedAt);
      const isBridge = ['progress', 'ack', 'bridge'].includes(S.tts.kind);
      markTrace('tts.first_audio', { bridgePhrase: isBridge, meta: { first_audio_ms: firstMs } });
      markTrace('playback.started', { bridgePhrase: isBridge, meta: { first_audio_ms: firstMs } });
      sendControl('tts.started', {
        first_audio_ms: firstMs,
        engine: reader.current?.engine || 'existing_reader',
        streaming: reader.current?.streaming === true,
        tts_generation: S.tts.serverGeneration
      });
    }
    if (reader.state === 'speaking' && S.tts.captionTurn != null) {
      Axx.liveCaptions?.reply(reader.chunks?.[reader.index], S.tts.captionTurn);
    }
    sendHeardChunks(reader);
  }

  function notifyTtsIdle() {
    for (const resolve of Array.from(S.tts.idleWaiters)) {
      S.tts.idleWaiters.delete(resolve);
      try { resolve(); } catch {}
    }
  }

  function waitForTtsQuiet(timeoutMs = 3000) {
    if (!(S.tts.active && S.tts.audible)) return Promise.resolve();
    return new Promise(resolve => {
      const done = () => { clearTimeout(timer); S.tts.idleWaiters.delete(done); resolve(); };
      const timer = setTimeout(done, timeoutMs);
      S.tts.idleWaiters.add(done);
    });
  }

  function waitForCompanionIdle(busyFn, timeoutMs = 5000) {
    if (!busyFn()) return Promise.resolve();
    return new Promise(resolve => {
      const onIdle = () => {
        if (!busyFn()) { cleanup(); resolve(); }
      };
      const cleanup = () => {
        clearTimeout(timer);
        clearInterval(check);
        window.removeEventListener('axx-companion-idle', onIdle);
      };
      const timer = setTimeout(() => { cleanup(); resolve(); }, timeoutMs);
      // Some Act and legacy cancellation paths clear pending without an idle event.
      const check = setInterval(onIdle, 100);
      window.addEventListener('axx-companion-idle', onIdle);
    });
  }

  function finishTTS() {
    const reader = S.reader;
    if (S.tts.active && reader) sendHeardChunks(reader);
    const generation = S.tts.serverGeneration;
    S.tts.active = false;
    S.tts.phrases = [];
    S.tts.ducking = false;
    notifyTtsIdle();
    restoreLocalChains();
    markTrace('playback.completed');
    sendControl('tts.done', { tts_generation: generation });
    setState(S.active ? 'listening' : 'idle', S.active ? 'Te escucho.' : '');
  }

  function speakReply(event) {
    if (!S.active) return;
    if (S.tts.active) stopTTS({ notifyBackend: false, reason: 'superseded' });
    // While the model's answer is sounding, LIVE's own sentence waits its turn behind it.
    const behind = Axx.symbiosis?.reader?.state === 'speaking' ? Axx.symbiosis.reader : null;
    const generation = Number(event.tts_generation) || 0;
    const text = String(event.text || '').trim();
    if (!text) return;
    const audible = event.tts_active !== false && !outputMuted();
    S.tts.active = true;
    S.tts.generation = generation + 1;
    S.tts.serverGeneration = generation;
    S.tts.text = text;
    S.tts.captionTurn = Axx.liveCaptions?.turn;
    S.tts.phrases = Array.isArray(event.phrases) ? event.phrases.slice() : [text];
    S.tts.chunks = [];
    S.tts.completedIndex = -1;
    S.tts.startedAt = now();
    S.tts.firstAudioSent = false;
    S.tts.ducking = false;
    S.tts.attenuated = false;
    S.tts.audible = audible;
    S.tts.kind = event.kind || 'assistant';
    S.local.voiceRun = 0;
    S.local.voiceOnsetAt = 0;
    setState('acting', event.kind === 'action_result' ? 'Respuesta verificada; hablando…' : 'Axx está respondiendo…');
    if (!audible) {
      // Silent mode or muted output: nothing was heard, so nothing is stored
      // in communicated memory and the backend resumes listening immediately.
      setTimeout(() => {
        if (!S.tts.active || S.tts.generation !== generation + 1) return;
        S.tts.active = false;
        sendControl('tts.done', { tts_generation: generation, silent: true });
        setState('listening', 'Modo silencioso: respuesta visible sin voz.');
      }, 120);
      return;
    }
    if (typeof window.__axxLiveTest?.speakReply === 'function') {
      const handled = window.__axxLiveTest.speakReply(event, {
        played: textPart => sendControl('tts.played', { text: textPart, tts_generation: generation }),
        done: () => finishTTS(),
        stop: () => stopTTS({ notifyBackend: false, reason: 'test' }),
        started: firstMs => sendControl('tts.started', { first_audio_ms: firstMs, tts_generation: generation })
      });
      if (handled === true) return;
    }
    const reader = hookReader();
    if (!reader) {
      S.tts.active = false;
      sendControl('tts.error', { tts_generation: generation, message: 'Lector de voz de Axx no disponible.' });
      sendControl('tts.done', { tts_generation: generation });
      return;
    }
    try {
      if (!reader.voiceURI) {
        try { reader.voiceURI = localStorage.getItem('axx.voice.uri') || ''; } catch {}
      }
      if (behind === reader) {
        S.tts.completedIndex = reader.chunks.length - 1;
        reader.chunks.push(...Axx.readerChunks(text));
        reader.prefetchNativeNext?.();
      } else reader.setText(text, 'Axx LIVE');
      S.tts.chunks = reader.chunks.slice();
      if (behind !== reader) reader.play();
    } catch (error) {
      S.tts.active = false;
      restoreLocalChains();
      sendControl('tts.error', { tts_generation: generation, message: String(error?.message || error).slice(0, 180) });
      sendControl('tts.done', { tts_generation: generation });
    }
  }

  function stopTTS({ notifyBackend = true, reason = 'barge_in', hold = false } = {}) {
    const stopStart = now();
    const generation = S.tts.serverGeneration;
    const wasActive = S.tts.active;
    const onset = S.local.voiceOnsetAt || S.tts.stopRequestedAt || stopStart;
    S.tts.active = false;
    S.tts.generation++;
    S.tts.audible = false;
    S.tts.ducking = false;
    S.tts.stopRequestedAt = 0;
    notifyTtsIdle();
    try { if (S.ui.pause) S.ui.pause.dataset.paused = 'false'; } catch {}
    // Stop the existing reader/stream immediately; this is the same owner used
    // by Axx's voice UI, so MOSS/Piper/WAV playback is actually cancelled.
    if (hold) holdVoice();
    else {
      try { S.reader?.stop?.(); } catch {}
      try { Axx.symbiosis?.reader?.stop?.(); } catch {}
      try { Axx.companion?.stopSpeech?.(); } catch {}
      try { window.speechSynthesis?.cancel?.(); } catch {}
    }
    const elapsed = now() - stopStart;
    const latency = Math.max(elapsed, now() - onset);
    S.local.stopLatency = roundMs(latency);
    restoreLocalChains();
    activeVoiceChains.clear();
    S.local.voiceRun = 0;
    if (notifyBackend && wasActive) {
      markTrace('playback.cancelled', { meta: { latency_ms: roundMs(latency), reason } });
      sendControl('barge_in.stopped', {
        latency_ms: roundMs(latency), local_stop_apply_ms: roundMs(elapsed),
        tts_generation: generation, reason
      });
    }
    return true;
  }

  function manualInterruptFromVoice() {
    S.tts.attenuated = true;
    holdVoice();
    // Talking over a short lead word only silences it: the action it announced goes on.
    if (now() > (S.leadUntil || 0)) {
      sendControl('barge_in.manual', { reason: 'local_double_talk_reader' });
      setState('interrupted', 'Interrumpido: te escucho.');
    }
    S.local.voiceRun = 0;
    setTimeout(() => { S.tts.attenuated = false; restoreLocalChains(); }, 250);
  }

  function interrupt() {
    if (!S.active) return;
    invalidateTextTurns();
    Axx.liveCaptions?.begin();
    S.tts.stopRequestedAt = now();
    const ttsWasActive = S.tts.active;
    if (S.native.active) stopNativeAudio();
    stopTTS({ notifyBackend: false, reason: 'manual' });
    if (!ttsWasActive) {
      try { S.reader?.stop?.(); } catch {}
    }
    sendControl('barge_in.manual', { reason: 'button' });
    // Barge-in also drops the reply still on its way, so late text cannot restart the voice.
    if (Axx.companion?.pending && Axx.companion.pendingKind !== 'act') { try { Axx.companion.cancelRequest(); } catch {} }
    setState('interrupted', 'Interrumpido. Puedes seguir hablando.');
  }

  // -----------------------------------------------------------------------
  // Server events
  // -----------------------------------------------------------------------
  function handleEvent(event) {
    if (!event || typeof event !== 'object') return;
    if (event.live_session_id && event.live_session_id !== S.sessionId) return;
    if (event.type === 'turn.ack') {
      if (event.live_session_id === S.sessionId) S.pendingTurns.get(event.client_turn_id)?.(event.accepted === true);
      return;
    }
    if (event.stale === true && ['action_verified', 'action_delivered', 'action_failed'].includes(event.type)) {
      // Retain history without moving the cursor or speaking for an old turn.
      S.receipts.push({ ...event, receivedAt: now() });
      return;
    }
    if (S.eventCursor.sessionId !== S.sessionId) S.eventCursor = { sessionId: S.sessionId, seq: -1, generation: -1 };
    if (Number.isInteger(event.generation)) {
      if (event.generation < S.eventCursor.generation) return;
      S.eventCursor.generation = event.generation;
      if (S.session) S.session.generation = event.generation;
    }
    if (Number.isInteger(event.event_seq)) {
      if (event.event_seq <= S.eventCursor.seq) return;
      S.eventCursor.seq = event.event_seq;
    }
    if (Number.isInteger(event.intent_revision)) {
      if (S.session && event.intent_revision < (S.session.intent_revision || 0)) return;
      if (S.native.lastPointing && event.intent_revision !== S.native.lastPointing.intent_revision) clearPointing();
      if (S.session) S.session.intent_revision = event.intent_revision;
    }
    if (/revok|window.changed|window_changed/.test(event.type || '') || event.window_changed === true
        || (S.native.lastPointing && event.window_id && event.window_id !== S.native.lastPointing.window_id)) clearPointing();
    S.events.push({ type: event.type, at: now(), data: event });
    if (S.events.length > 400) S.events.splice(0, 100);
    S.lastEventAt = now();
    window.dispatchEvent(new CustomEvent('axx-live-event', { detail: event }));
    switch (event.type) {
      case 'control.state':
        applyControlSnapshot({ ...S.session, live_session_id: S.sessionId,
          generation: event.generation, manual_mode: event.manual_mode, control_owner: event.control_owner,
          control: { ...S.session?.control, epoch: event.takeover_epoch, state: event.state,
            cancellation_pending: event.cancellation_pending, receipt: event.receipt } });
        break;
      case 'socket.attached':
        S.turnAck = event.turn_ack === true && event.live_session_id === S.sessionId;
        if (S.readinessStates && typeof S.readinessStates === 'object') {
          S.readinessStates = { ...S.readinessStates, TRANSPORT_READY: true };
        }
        if (S.componentReadiness && typeof S.componentReadiness === 'object') {
          S.componentReadiness = { ...S.componentReadiness, transport_ready: true };
        }
        break;
      case 'readiness.updated':
        if (event.readiness_states && typeof event.readiness_states === 'object') {
          S.readinessStates = { ...(S.readinessStates || {}), ...event.readiness_states };
        }
        if (event.component_readiness && typeof event.component_readiness === 'object') {
          S.componentReadiness = { ...(S.componentReadiness || {}), ...event.component_readiness };
        }
        if (S.active) {
          const rs = S.readinessStates || {};
          if (rs.LIVE_READY === true && S.uiState === 'preparing') {
            setState('listening', 'LIVE listo; escuchando.');
          } else if (rs.LIVE_READY === true && /precalentando|esperando las primeras muestras/i.test(S.detail || '')) {
            setDetail('LIVE listo; reconocimiento, voz y micrófono activos.');
          } else if (rs.MIC_READY === false && !S.stream && event.reason === 'audio_stopped') {
            setDetail('Micrófono detenido; sesión LIVE en modo texto.');
          } else if (rs.ASR_READY && rs.TTS_READY && /precalentando/i.test(S.detail || '')) {
            setDetail(rs.MIC_READY ? 'LIVE listo; reconocimiento y voz calientes.' : 'Reconocimiento y voz listos; esperando captura de micrófono.');
          }
          render();
          publishPresence(S.uiState);
        }
        break;
      case 'session.started':
        if (event.profile) S.profile = { ...(S.profile || {}), ...event.profile };
        break;
      case 'engine.mode_changed':
        if (S.profile) S.profile = { ...(S.profile || {}), engine: { ...(S.profile.engine || {}), experience_mode: event.experience_mode, mode: event.mode || event.effective_mode } };
        S.native.mode = event.experience_mode || S.native.mode;
        S.native.effectiveMode = event.effective_mode || S.native.effectiveMode;
        setDetail(event.native_started ? 'Modo actualizado; Native Live activo en la misma sesión.' : (event.native_stopped ? 'Modo actualizado; continúo en Hybrid en la misma sesión.' : 'Modo de inteligencia actualizado.'));
        publishPresence(S.uiState);
        break;
      case 'native.admitted':
        S.native.mode = event.mode || S.native.mode;
        S.native.model = event.model || S.native.model;
        setDetail('Native Live autorizado (' + String(event.model || 'Gemini Live') + '); preparando conexión…');
        publishPresence(S.uiState);
        break;
      case 'native.starting':
        setDetail('Preparando Native Live (audio, visión y herramientas)…');
        break;
      case 'native.created':
        S.native.active = true;
        S.native.interactionId = event.interaction_id || null;
        setDetail('Native Live conectado; esperando audio…');
        publishPresence(S.uiState);
        break;
      case 'native.connected':
        S.native.active = true;
        setDetail('Native Live conectado.');
        publishPresence(S.uiState);
        break;
      case 'native.blocked': {
        S.native.active = false;
        S.native.effectiveMode = 'hybrid';
        const reasons = {
          GDP_CREDITS_UNVERIFIED: 'autoriza el uso con topes locales o verifica créditos en Ajustes LIVE > Economía',
          CREDENTIAL_UNAVAILABLE: 'conecta tu API Key de Gemini en Configuración inicial (Vault)',
          PRIVACY_CONSENT_REQUIRED: 'activa el consentimiento de audio/video en Ajustes LIVE > Visión',
          NATIVE_DISABLED: 'actívalo en Ajustes LIVE > Inteligencia o en Configuración inicial',
          DUPLEX_EXPERIMENTAL_NOT_ACKNOWLEDGED: 'confirma Duplex experimental en Ajustes > Inteligencia',
          PAID_USAGE_NOT_AUTHORIZED: 'autoriza el uso con topes locales en Ajustes LIVE > Economía',
          FREE_TIER_UNVERIFIED: 'confirma el free tier o autoriza uso con topes locales',
          DAILY_BUDGET_EXCEEDED: 'se alcanzó el presupuesto diario local de Native Live',
          SESSION_BUDGET_EXHAUSTED: 'se alcanzó el tope de gasto de la sesión Native',
          SESSION_DURATION_EXCEEDED: 'se alcanzó la duración máxima de sesión Native',
          METER_UNAVAILABLE: 'la última sesión de Gemini se cortó sin confirmar su gasto. Pulsa «Volver a usar Gemini» y lo cuento como gastado',
          BUDGET_POLICY_VIOLATION: 'revisa los topes de presupuesto (no se compran créditos)',
          TRANSPORT_UNAVAILABLE: 'no se pudo iniciar el transporte de Gemini',
          HYBRID_DEFAULT: 'Native Live no está seleccionado; uso Hybrid'
        };
        const reason = String(event.reason || '');
        S.native.meterBlocked = reason === 'METER_UNAVAILABLE';
        const base = reasons[reason] || String(event.detail || reason || 'revisa Ajustes LIVE');
        const extra = event.detail && reasons[reason] ? ' (' + String(event.detail).slice(0, 140) + ')' : '';
        const fallback = event.fallback === 'hybrid' ? ' Continúo en Hybrid.' : '';
        setDetail(('Native Live no disponible: ' + base + extra + fallback).slice(0, 260));
        publishPresence(S.uiState, { blocked: event.reason || 'native_blocked' });
        break;
      }
      case 'native.fallback': {
        S.native.active = false;
        S.native.effectiveMode = 'hybrid';
        stopNativeAudio();
        const detail = String(event.detail || event.last_error || '').trim();
        setDetail(('Native Live finalizó (' + String(event.reason || 'sesión') + '); continúo en Hybrid en la misma sesión.'
          + (detail ? ' ' + detail : '')).slice(0, 260));
        publishPresence(S.uiState);
        break;
      }
      case 'native.reconnect':
        setDetail(event.pending ? 'Reconectando Native Live sin perder la sesión…'
          : (event.ok ? 'Native Live reconectado sin perder la sesión.' : 'Native Live no pudo reconectarse; continúo en Hybrid.'));
        break;
      case 'native.error':
      case 'native.protocol_error': {
        const code = String(event.code || event.error || '').slice(0, 60);
        const status = event.http_status ? ' HTTP ' + event.http_status : '';
        const phase = event.phase ? ' [' + String(event.phase).slice(0, 24) + ']' : '';
        const message = String(event.message || 'Error de conexión Native Live').slice(0, 180);
        setDetail(('Native Live: ' + (code ? code + status + phase + ' — ' : '') + message).slice(0, 260));
        break;
      }
      case 'native.audio_start':
        if ((Number(event.output_generation) || 0) < S.native.generation) break;
        S.native.active = true;
        S.native.outputGeneration = Number(event.output_generation) || 0;
        S.native.generation = Math.max(Number(S.native.generation) || 0, S.native.outputGeneration);
        if (!outputMuted()) ensureNativeAudio();
        setState('speaking', 'Axx está hablando' + (S.native.model ? ' por Native Live' : '') + '…');
        publishPresence('speaking');
        break;
      case 'native.audio.append': {
        const gen = Number(event.output_generation) || 0;
        if (gen >= (Number(S.native.generation) || 0)) {
          S.native.generation = gen;
          enqueueNativeAudio(event.data, Number(event.sample_rate) || 24000, gen);
        }
        break;
      }
      case 'native.audio_stop':
        break;
      case 'native.output_interrupted':
        stopNativeAudio();
        setState('interrupted', 'Interrumpido: te escucho.');
        publishPresence('interrupted');
        break;
      case 'native.output_state':
        if (event.active === false) {
          if (S.uiState === 'speaking') setState('listening', 'Te escucho.');
        } else {
          setState('speaking', 'Axx está hablando…');
        }
        break;
      case 'native.transcript_delta': {
        const text = Axx.liveCaptions?.delta(event);
        if (event.source === 'model') Axx.liveCaptions?.reply(text);
        else if (event.source === 'user' && text) setTranscript('', text);
        break;
      }
      case 'native.transcript_final':
        if (event.source === 'model') Axx.liveCaptions?.reply(event.text);
        if (event.source === 'user' && event.text) setTranscript(event.text, '');
        break;
      case 'native.tool_call':
        setState('preparing', 'Native Live preparando una acción autorizada…');
        break;
      case 'native.tool_result':
        if (event.ok) {
          setDetail('Acción verificada por AXX.');
          try { Axx.motion?.attention?.(S.ui.panel); } catch {}
        } else {
          setDetail('La acción no pudo verificarse; no se afirma éxito.');
        }
        break;
      case 'native.interrupted':
        stopNativeAudio();
        break;
      case 'native.budget_exceeded':
        stopNativeAudio();
        setDetail('Presupuesto Native Live alcanzado; continúo en Hybrid. No se compran créditos.');
        publishPresence(S.uiState, { blocked: event.reason || 'budget' });
        break;
      case 'native.user_transcript':
        if (event.classification && ['EMERGENCY_STOP', 'CANCEL_SESSION', 'CANCEL_TASK', 'PAUSE'].includes(event.classification)) {
          setState('interrupted', event.classification === 'PAUSE' ? 'Pausado. Di «continúa» o pulsa Reanudar.' : 'Interrumpido: te escucho.');
        }
        break;
      case 'systemone.decision':
        if (event.ok && event.route === 'review') setDetail('Decisión rápida en revisión; no se ejecutó nada.');
        break;
      case 'perception.changed':
        publishPresence(S.uiState, { pointing: Boolean(S.native.lastPointing && now() - S.native.lastPointing.at < 1600) });
        if (event.native_video_forwarded) setDetail('Vista compartida con Native Live (1 FPS).');
        break;
      case 'duplex_status':
        S.duplexFull = event.full_duplex === true && event.degraded !== true;
        if (!S.duplexFull) setDetail('Full-duplex degradado: este micrófono no confirma cancelación de eco. Usa Interrumpir para hablar durante la respuesta.');
        break;
      case 'audio.started':
        if (S.readinessStates && typeof S.readinessStates === 'object') {
          S.readinessStates = { ...S.readinessStates, MIC_READY: false, LIVE_READY: false };
        }
        if (!S.capturing) setState('preparing', 'Micrófono abierto; esperando las primeras muestras de audio…');
        else setState('listening', S.duplexFull ? 'Te escucho. Habla con naturalidad; puedes interrumpir a Axx.' : 'Te escucho. Full-duplex degradado: usa Interrumpir durante la voz.');
        break;
      case 'audio.stopped':
        if (S.readinessStates && typeof S.readinessStates === 'object') {
          S.readinessStates = { ...S.readinessStates, MIC_READY: false, LIVE_READY: false };
        }
        break;
      case 'socket.detached':
        if (S.readinessStates && typeof S.readinessStates === 'object') {
          S.readinessStates = { ...S.readinessStates, TRANSPORT_READY: false, MIC_READY: false, LIVE_READY: false };
        }
        break;
      case 'vad.ready':
        if (event.threshold != null) S.local.noise = Math.min(S.local.noise, Number(event.threshold) * 0.5 || S.local.noise);
        // A loud room from the start (a fan): this page only learns quiet frames by itself and would take the noise for his voice.
        if (event.noise_floor > S.local.noise) S.local.noise = Math.min(0.05, Number(event.noise_floor));
        break;
      case 'text_turn':
        Axx.liveCaptions?.begin();
        setTranscript(event.text, '');
        break;
      case 'speech_started':
        Axx.liveCaptions?.begin();
        S.local.voiceOnsetAt = S.local.voiceOnsetAt || now();
        S.ownerSpeaking = true;
        if (S.cut) S.cut.heard = true;
        warmVoice();
        clearTimeout(S.actionLead);
        setTranscript('', '');
        setState('listening', event.during_tts ? 'Te escucho durante la respuesta…' : 'Te escucho…');
        break;
      case 'speech_paused':
        if (!S.transcript.provisional) setState('understanding', event.extended ? 'Frase en pausa; espero un poco más…' : 'Comprendiendo…');
        break;
      case 'speech_resumed':
        setState('listening', 'Te escucho…');
        break;
      case 'speech_ended':
        S.ownerSpeaking = false;
        setState('understanding', 'Comprendiendo tu frase…');
        break;
      case 'transcript_partial':
        if (event.native || event.source === 'model') break;  // Native deltas are accumulated separately.
        setTranscript(event.stable_prefix || '', event.provisional_suffix || '');
        setState('understanding', 'Comprendiendo…');
        break;
      case 'transcript_stable':
        setTranscript(event.stable_prefix || S.transcript.stable, event.partial ? (event.provisional_suffix || '') : '');
        break;
      case 'transcript_final':
        if (event.source === 'model') { Axx.liveCaptions?.reply(event.text); break; }
        S.lastFinalText = event.text || '';
        setTranscript(event.text || '', '');
        setState('understanding', S.lastFinalText ? `Te oí: «${S.lastFinalText.slice(0, 120)}»` : 'Sin texto reconocido.');
        break;
      case 'intent_ready':
      case 'action_prepared':
        if (event.plan_id) S.plans.set(event.plan_id, { ...event, receivedAt: now() });
        setState('preparing', event.partial ? 'Preparando la acción mientras hablas…' : 'Preparando la acción…');
        break;
      case 'preparation_invalidated':
        S.plans.clear();
        setDetail('La intención cambió; cancelé la preparación anterior.');
        setState('understanding', 'La intención cambió; aún no ejecuto nada.');
        break;
      case 'intent_blocked':
        setState('understanding', event.reason === 'negation' ? 'De acuerdo: no ejecuto esa orden.' : event.reason === 'question' ? 'Es una pregunta; no la ejecuto como acción.' : 'No ejecuto preguntas, citas ni negaciones.');
        break;
      case 'intent_blocked_followup':
        break;
      case 'action_preparing':
      case 'action_started':
        setState('acting', `Actuando: ${event.action || event.command_id || 'acción'}…`);
        scheduleActionLead();
        // The cursor frame is born right before the press: look now and once more just after.
        for (const wait of [0, 120]) setTimeout(() => { try { void Axx.ambient?.pollNow?.(); } catch {} }, wait);
        break;
      case 'action_verified':
        S.receipts.push({ ...event, receivedAt: now() });
        if (event.effect === 'conversation') break;
        showPointingFromEvent(event);
        setState('verifying', 'Verificando resultado…');
        // The backend speaks only after verification; if no TTS follows, return
        // to listening without claiming anything extra.
        clearTimeout(S.resetTimer);
        S.resetTimer = setTimeout(() => { if (S.active && !S.tts.active && ['verifying'].includes(S.uiState)) setState('listening', S.detail); }, 1200);
        break;
      case 'action_delivered':
        S.receipts.push({ ...event, receivedAt: now() });
        if (!S.tts.active) setState('listening', S.detail);
        break;
      case 'action.cancel_unconfirmed':
        setState('needs_attention', 'La aplicación aún no confirmó que se detuvo.');
        break;
      case 'action_deferred':
        if (event.reason === 'operation_pending')
          setState('needs_attention', 'La acción anterior sigue pendiente. No ejecuté la nueva orden.');
        break;
      case 'action_failed':
        setState('interrupted', `No se completó: ${String(event.error || 'sin verificación').slice(0, 140)}`);
        break;
      case 'action_denied':
        setState('interrupted', String(event.reason || 'La autorización actual no permite esa acción.').slice(0, 180));
        break;
      case 'permission_required':
      case 'action_awaiting_permission':
        if (event.say_yes) {
          S.ask = event;
          S.ui.panel.hidden = false;  // the button that answers has to be in view
          setState('preparing', event.whole_task ? 'Un solo sí vale para toda la tarea. Enviar, borrar o apagar te lo pregunto aparte.' : 'Di «sí» o pulsa el botón.');
        } else setState('preparing', 'Necesito tu autorización. No hice nada todavía.');
        break;
      case 'permission_answered':
        if (event.plan_id && S.ask && event.plan_id !== S.ask.plan_id) break;  // about an older question
        S.ask = null;
        setDetail(event.expired ? 'Esa pregunta ya no está abierta. Dímelo otra vez.' : '');
        break;
      case 'task_started':
        S.task = { text: String(event.text || '').slice(0, 200), number: 0, step: '', paused: false };
        S.detail = '';
        setState('understanding');
        break;
      case 'task_step':
        if (S.task) Object.assign(S.task, { number: event.number, step: String(event.text || '').slice(0, 160) });
        S.detail = '';
        setState('acting');
        break;
      case 'task_paused':
      case 'task_resumed':
        if (S.task) S.task.paused = event.type === 'task_paused';
        render();
        break;
      case 'task_finished':
        S.task = S.ask = null;
        setState('listening', event.text || (event.ok ? 'Tarea terminada.' : 'La tarea no terminó.'));
        break;
      case 'needs_observation':
        setState('preparing', 'Necesito observar de nuevo el objetivo antes de actuar.');
        break;
      case 'os_auth_required':
        setState('preparing', 'Windows necesita tu autenticación para continuar.');
        break;
      case 'clarification_required':
        setDetail(String(event.speech || 'Necesito un poco más de contexto.').slice(0, 220));
        break;
      case 'assistant_message':
        Axx.liveCaptions?.reply(event.text);
        if (event.silent && S.uiState === 'understanding') setState('listening', 'Te escucho.');
        break;
      case 'assistant_reply':
        Axx.liveCaptions?.reply(event.text);
        // Only assistant_reply starts TTS; Native Live owns its own audio and never starts local TTS.
        if (event.native_audio === true || S.native.active) {
          if (event.text) setDetail(String(event.text).slice(0, 200));
          if (!S.native.active && event.tts_active !== true) setState('speaking', 'Respuesta visible; la voz nativa está en curso.');
          break;
        }
        speakReply(event);
        break;
      case 'tts_start':
        if (!S.tts.active) speakReply({ ...event, kind: 'assistant' });
        break;
      case 'tts_stop':
        if (S.native.active) stopNativeAudio();
        if (S.tts.active || ['starting', 'speaking'].includes(S.reader?.state)) {
          stopTTS({ notifyBackend: true, reason: event.reason || 'barge_in', hold: ['barge_in_voice', 'user_pause'].includes(event.reason) });
        } else if (!voiceHeld()) {
          try { S.reader?.stop?.(); } catch {}
        }
        setState('interrupted', event.reason === 'manual_barge_in' ? 'Interrumpido.' : 'Interrumpido: te escucho.');
        break;
      case 'tts_resume':
        setDetail('Te escuché; no cancelé la tarea. Continúo lo que no habías oído.');
        if (event.remaining_text && voiceHeld() && !outputMuted()) {
          Object.assign(S.tts, { active: true, audible: true, serverGeneration: Number(event.tts_generation) || 0, stopRequestedAt: 0 });
          S.tts.generation = S.tts.serverGeneration + 1;
          resumeVoice();
          setState('acting', 'Te escuché; sigo.');
        } else if (event.remaining_text) {
          speakReply({ text: event.remaining_text, phrases: event.phrases || [event.remaining_text],
                       tts_generation: event.tts_generation, kind: 'assistant' });
        } else setState('listening', 'Te escuché; sigo.');
        break;
      case 'backchannel':
        setDetail('Te escuché; no cancelé la tarea.');
        if (!event.during_tts) resumeVoice(15000);
        break;
      case 'listening_resumed':
        // A cough or half a word: nobody asked for anything, so the answer goes on.
        if (['empty_transcript', 'too_short'].includes(event.reason)) resumeVoice(15000);
        break;
      case 'barge_in_detected':
        setState('interrupted', 'Interrumpido.');
        break;
      case 'barge_in_stopped':
        setDetail(`Audio detenido en ${Math.round(Number(event.latency_ms) || 0)} ms.`);
        break;
      case 'interruption_classified': {
        const cls = event.classification || {};
        if (cls.type === 'BACKCHANNEL') setDetail('Backchannel: la tarea sigue.');
        else if (cls.type === 'PAUSE') setState('interrupted', 'Pausado. Di «continúa» o pulsa Reanudar.');
        else if (cls.type === 'CANCEL_TASK') setState('interrupted', 'Detuve mi respuesta. Se conservan los efectos verificados.');
        else if (cls.type === 'CANCEL_SESSION') setState('interrupted', 'Sesión cancelada.');
        else if (cls.type === 'EMERGENCY_STOP') setState('interrupted', 'Detención de emergencia.');
        else if (cls.type === 'CORRECTION') setDetail('Corrección recibida; redirigiendo.');
        else if (cls.type === 'QUESTION') setDetail('Pregunta recibida; respondiendo sin ejecutar la orden anterior.');
        break;
      }
      case 'work_cancelled':
        dropUnspoken();
        setState('interrupted', 'Interrumpí el trabajo. Los efectos verificados se conservan.');
        break;
      case 'paused':
        dropUnspoken();
        if (S.ui.pause) { S.ui.pause.dataset.paused = 'true'; S.ui.pause.textContent = 'Reanudar'; }
        setState('interrupted', 'Pausado. Di «continúa» o pulsa Reanudar.');
        break;
      case 'resumed':
        if (S.ui.pause) { S.ui.pause.dataset.paused = 'false'; S.ui.pause.textContent = 'Pausar'; }
        setState('listening', 'Reanudado. Te escucho.');
        break;
      case 'emergency_stop':
        void cleanupLocal({ reason: 'emergency_stop' });
        setDetail('Detención de emergencia: micrófono y voz locales detenidos.');
        break;
      case 'cancel_session_requested':
      case 'session.closed':
        if (S.active) void cleanupLocal({ keepSessionId: false, reason: 'session_closed' });
        break;
      case 'followup_requested':
        dispatchFollowup(event);
        break;
      case 'error':
        setDetail(String(event.message || 'Error de AXX LIVE').slice(0, 220));
        break;
      default:
        break;
    }
  }

  // «para» while AXX thinks: the answer on its way must not sound afterwards. One cut half way keeps arriving for «sigue».
  function dropUnspoken() {
    if (Axx.companion?.pending && !voiceHeld()) { try { Axx.companion.cancelRequest(); } catch {} }
  }

  function setDetail(text) {
    S.detail = String(text || '').slice(0, 260);
    render();
  }

  // The owner is listening, not reading: whatever AXX could not answer is also said aloud.
  function sayUnanswered(text) {
    setDetail(text);
    Axx.companion._forceVoiceReplyOnce = true;
    Axx.companion.speakReply?.(text);
  }

  async function dispatchFollowup(event) {
    if (S.localControlHold || S.session?.manual_mode === true) return;
    const text = String(event.text || '').trim();
    if (!text) return;
    // The event number tells a question asked again from the same event delivered twice.
    const captionTurn = Axx.liveCaptions?.turn;
    const key = `${event.live_session_id || S.sessionId}:${event.event_seq ?? event.intent_revision}:${text}`;
    if (S.followupsSent.has(key)) return;
    S.followupsSent.add(key);
    if (S.followupsSent.size > 40) S.followupsSent.delete(S.followupsSent.values().next().value);
    setState('understanding', S.uiState === 'preparing' ? 'Abriré lo seguro y continúo con el resto…' : 'Comprendiendo…');
    if (typeof window.__axxLiveTest?.onFollowup === 'function') {
      try { await window.__axxLiveTest.onFollowup(event); } catch (error) { setDetail(String(error?.message || error).slice(0, 180)); }
      return;
    }
    if (!Axx.companion?.send) { setDetail('No pude enviar el seguimiento al chat.'); return; }
    if (event.source === 'continue' && resumeVoice()) return;
    markHeard();
    // A deliberately selected ChatGPT conversation keeps its existing Connect
    // transport, account/quota checks and voice model. Hybrid's automatic
    // Ollama recommendation must not silently replace that personal selection.
    const prefs = Axx.companion.data?.prefs;
    const manualConnect = S.profile?.provider?.auto_model !== false && prefs?.provider === 'chatgpt' && prefs.selection_mode === 'manual'
      && typeof prefs.model === 'string' && prefs.model.trim().length > 0;
    const manualLive = S.profile?.provider?.auto_model === false;
    if (!event.local && manualLive && (!event.routing?.available || !event.routing.provider_name || !event.routing.model)) {
      sayUnanswered('El modelo seleccionado para LIVE no está disponible. Pulsa el estado para cambiarlo.');
      return;
    }
    if (!event.local && !manualConnect && event.routing && event.routing.available !== true) {
      const why = String(event.routing.reason || '').slice(0, 140);
      sayUnanswered(`No hay un modelo listo para LIVE${why ? ': ' + why : ''}. Elige uno en Ajustes › Inteligencia.`);
      return;
    }
    try {
      // A newer spoken turn replaces one still waiting; event-driven wait replaces polling loops.
      S.lastFollowup = key;
      const lifecycle = S.lifecycle;
      await waitForTtsQuiet(3000);
      if (!S.active || S.lifecycle !== lifecycle || S.lastFollowup !== key) return;
      // An Act at work in this chat keeps going: it steps aside, he gets his answer, and it takes its place back. «para» does stop it.
      const actWorks = () => Axx.companion.pendingKind === 'act' && !S.actAside;
      if (Axx.companion.pending && !actWorks()) { try { Axx.companion.cancelRequest(); } catch {} }
      const busy = () => Axx.companion.pending && !actWorks() || Axx.companion.connecting || Axx.companion.externalBusy;
      await waitForCompanionIdle(busy, 5000);
      if (S.lifecycle !== lifecycle || S.localControlHold || S.session?.manual_mode) return;
      if (S.lastFollowup !== key) {
        // The newer question may lean on this one («¿y su capital?»): the model has to see it.
        if (S.active) Axx.companion.message?.('user', text, 'model');
        return;
      }
      if (!S.active) return;
      if (busy()) { sayUnanswered('Todavía estoy terminando lo anterior. Repítemelo en un momento.'); return; }
      Axx.companion._forceVoiceReplyOnce = key;
      if (Axx.companion.pending) { S.actAside = Axx.companion.pending; Axx.companion.pending = null; }
      const sid = S.sessionId;
      const previous = Axx.companion.data?.messages?.at(-1);
      let answered = false;
      const onLiveReply = value => {
        if (!S.active || S.sessionId !== sid || S.lastFollowup !== key || !value) return;
        answered = true;
        Axx.liveCaptions?.reply(value, captionTurn);
      };
      await Axx.companion.send(text, {
        onLiveReply,
        source: 'voice',
        liveSessionId: event.live_session_id || S.sessionId,
        turnId: event.turn_id || null,
        liveContext: event.live_context || null,
        ...(event.local ? { local: event.local } : {}),
        ...(manualConnect ? {} : { liveRoute: event.routing })
      });
      // Built-in commands return synchronously, before the streaming model path.
      const last = Axx.companion.data?.messages?.at(-1);
      if (!answered && last !== previous && last?.role === 'assistant' && last.source === 'local'
          && S.conversationId === conversationId()) onLiveReply(last.text);
    } catch (error) {
      sayUnanswered(`No pude continuar con el modelo: ${String(error?.message || error).slice(0, 160)}`);
    } finally {
      if (S.actAside && !Axx.companion.pending) {
        if (Axx.companion.pendingKind === 'act') { Axx.companion.pending = S.actAside; Axx.companion.setBusy?.(true); }
        S.actAside = null;
      }
      // The sentence that replaced this one still needs its spoken answer.
      if (Axx.companion._forceVoiceReplyOnce === key) Axx.companion._forceVoiceReplyOnce = false;
      if (S.active && !S.tts.active && !['interrupted'].includes(S.uiState)) setState('listening', 'Te escucho.');
    }
  }

  // -----------------------------------------------------------------------
  // Start / stop / resume
  // -----------------------------------------------------------------------
  function clearReconnect() {
    if (S.reconnect.timer) clearTimeout(S.reconnect.timer);
    S.reconnect.timer = null;
  }
  function resetReconnect() {
    clearReconnect();
    S.reconnect.attempts = 0;
  }
  function scheduleReconnect(reason = 'reconnect', sid = S.lastSessionId) {
    if (!sid || S.reconnect.timer || S.reconnect.attempts >= S.reconnect.max) return false;
    const attempt = ++S.reconnect.attempts;
    const epoch = S.lifecycle;
    setState('offline', `Canal LIVE interrumpido. Reconectando (${attempt}/${S.reconnect.max}) sin repetir acciones…`);
    S.reconnect.timer = setTimeout(() => {
      S.reconnect.timer = null;
      if (epoch !== S.lifecycle || S.active || S.starting) return;
      void reconnectSocket(sid, epoch);
    }, Math.min(8000, 400 * 2 ** (attempt - 1)) * (0.75 + Math.random() * 0.5));
    return true;
  }

  async function withConnectionTimeout(pending) {
    let timer;
    try {
      return await Promise.race([pending, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('Tiempo de espera agotado en LIVE.')), 9000);
      })]);
    } finally { clearTimeout(timer); }
  }

  async function connectSocket(started, epoch) {
    const valid = () => epoch === S.lifecycle;
    const url = await S.transport.socketUrl(started.ticket, started);
    if (!valid()) throw new Error('Inicio LIVE cancelado.');
    const ws = typeof S.transport.createSocket === 'function'
      ? await S.transport.createSocket(url, started) : new WebSocket(url);
    if (!valid()) { ws?.close?.(); throw new Error('Inicio LIVE cancelado.'); }
    if (!ws) throw new Error('No se pudo crear el WebSocket LIVE.');
    S.ws = ws;
    ws.binaryType = 'arraybuffer';
    await new Promise((resolve, reject) => {
      let done = false;
      const finish = error => {
        if (done) return;
        done = true; clearTimeout(timer);
        error ? reject(error) : resolve();
      };
      const timer = setTimeout(() => finish(new Error('Tiempo de espera agotado abriendo LIVE.')), 9000);
      ws.onopen = () => finish();
      ws.onerror = ws.onclose = () => finish(new Error('No se pudo conectar LIVE.'));
      if (ws.readyState === 1) finish();
    });
    if (!valid() || S.ws !== ws) { ws.close?.(); throw new Error('Inicio LIVE cancelado.'); }
    ws.onmessage = message => {
      if (!valid() || S.ws !== ws || !S.active) return;
      let payload = message.data;
      try {
        if (typeof payload === 'string') payload = JSON.parse(payload);
        else if (payload instanceof ArrayBuffer || ArrayBuffer.isView(payload))
          payload = JSON.parse(new TextDecoder().decode(payload));
      } catch { return; }
      if (payload && typeof payload === 'object') handleEvent(payload);
    };
    ws.onclose = event => {
      if (!valid() || S.ws !== ws || !S.active) return;
      const sid = S.sessionId;
      void cleanupLocal({ keepSessionId: true, reason: 'socket_closed' });
      // Policy/auth closes require an explicit owner action, never automatic recovery.
      if ([1008, 4001, 4003, 4401, 4403].includes(event?.code) || !scheduleReconnect('socket_closed', sid))
        setDetail('Canal LIVE cerrado. Revisa la autorización antes de iniciar de nuevo.');
    };
    ws.onerror = () => { if (valid() && S.ws === ws) setDetail('Error en el canal LIVE local.'); };
    return ws;
  }

  async function reconnectSocket(sid, epoch) {
    try {
      const ticket = await withConnectionTimeout(request('POST', '/axx-api/live/ticket', { live_session_id: sid }));
      if (epoch !== S.lifecycle) return;
      if (!ticket?.ticket) throw new Error('No hay ticket LIVE válido.');
      await withConnectionTimeout(connectSocket({ ...ticket, session: { live_session_id: sid } }, epoch));
      if (epoch !== S.lifecycle) return;
      S.sessionId = sid;
      S.session = ticket.session || { live_session_id: sid };
      S.active = true;
      // Only transport is recovered. No capture, queued text, tools or Native start is replayed.
      setState(ticket.session?.state === 'paused' ? 'paused' : 'idle', 'Canal recuperado. Pulsa «Abrir micrófono» para volver a hablar.');
      render();
    } catch {
      if (epoch !== S.lifecycle) return;
      S.lifecycle++;
      const ws = S.ws; S.ws = null;
      try { ws?.close?.(); } catch {}
      if (!scheduleReconnect('reconnect_failed', sid)) setDetail('No se pudo recuperar el canal LIVE.');
    }
  }

  async function start(options = {}) {
    if (S.active || S.starting) { show(); return; }
    buildUi();
    show();
    const epoch = ++S.lifecycle;
    const assertCurrent = () => { if (epoch !== S.lifecycle) throw new Error("Inicio LIVE cancelado."); };
    resetReconnect();
    S.starting = true;
    S.capturing = false;
    S.native.active = false;
    S.native.generation = S.native.outputGeneration = 0;
    stopNativeAudio(true);
    S.native.lastPointing = null;
    S.eventCursor = { sessionId: null, seq: -1, generation: -1 };
    publishPresence('preparing');
    S.resumeRequested = options.resume === true;
    S.followupsSent.clear();
    S.receipts = [];
    S.plans.clear();
    setState('understanding', 'Preparando AXX LIVE: perfil, micrófono y sesión…');
    let mic = null;
    try {
      S.transport = transport();
      let cid = conversationId();
      // Telegram's chat belongs to the phone: what is said here goes to a chat of its own.
      const chats = Axx.chatWorkspace?.chats || [];
      if (cid && chats.find(chat => chat.id === cid)?.title === 'Telegram') {
        cid = chats.find(chat => chat.title === 'AXX LIVE')?.id || null;
        if (cid) { try { await Axx.chatWorkspace.select(cid); } catch {} }
      }
      if (!cid) {
        // ONE TOUCH: pulsar LIVE no debe fallar por no tener un chat abierto.
        try {
          const created = await request('POST', '/axx-api/chat/create', { title: 'AXX LIVE' });
          cid = created?.id || created?.conversation?.id || created?.chat?.id || created?.conversation_id || '';
          if (cid) {
            try { await Axx.chatWorkspace?.refresh?.(); } catch {}
            try { await Axx.chatWorkspace?.select?.(cid); } catch {}
          }
        } catch {}
      }
      if (!cid) cid = 'axx-live-default';
      S.conversationId = cid;
      S.lastConversationId = cid;
      const silent = Boolean(Axx.companion?.data?.prefs?.mutedAll || options.textOnly);
      let profile = null;
      let engine = null;
      let authCenter = null;
      const initial = await Promise.allSettled([
        request('GET', '/axx-api/live/profile').then(payload => payload?.profile || payload),
        request('GET', '/axx-api/live/engine'),
        request('GET', `/axx-api/authorization/center?conversation_id=${encodeURIComponent(cid)}`)
      ]);
      if (initial[0].status === 'fulfilled') profile = initial[0].value;
      if (initial[1].status === 'fulfilled') engine = initial[1].value;
      if (initial[2].status === 'fulfilled') authCenter = initial[2].value;
      assertCurrent();
      S.profile = profile && typeof profile === 'object' ? profile : null;
      S.profileApplyError = null;
      if (engine && typeof engine === 'object') {
        S.native.engineStatus = engine;
        S.native.mode = engine.experience_mode || engine.mode || 'automatic';
        // effective_mode is the chosen mode; admission says whether it may actually run.
        S.native.effectiveMode = engine.native_live?.admission?.allowed === false ? 'hybrid' : engine.effective_mode || 'hybrid';
        S.native.model = engine.native_live?.admission?.model || null;
      }
      window.dispatchEvent(new CustomEvent('axx-live-preparing', { detail: { live_session_id: null, phase: 'session' } }));
      if (authCenter && Array.isArray(authCenter.profiles)) {
        S.authData = authCenter;
        S.policyProfiles = authCenter.profiles;
        S.activePolicyProfile = authCenter.active_profile || null;
      }
      const activeProfile = S.activePolicyProfile;
      if (activeProfile && typeof activeProfile.profile_id === 'string' && /^P[0-6]$/.test(activeProfile.preset || '')) {
        const effective = authCenter?.effective || {};
        const wantsPersistent = activeProfile.limits?.duration === 'until_revoked';
        // «Tomar control» pauses the grant. Pressing LIVE again is the owner's decision to hand it back under the accepted profile.
        const heldGrant = effective.paused === true && !options.reconnect;
        const alreadyApplied = effective.active === true && !heldGrant
          && effective.level === activeProfile.preset
          && effective.profile_id === activeProfile.profile_id
          && (!wantsPersistent || effective.persistent === true)
          && (effective.expires_in == null || effective.expires_in > 120);
        if (!alreadyApplied) {
          setState('understanding', `Aplicando perfil ${activeProfile.name} (${activeProfile.preset} · ${activeProfile.initiative})…`);
          const preset = activeProfile.preset;
          let applied = false;
          // Compatible operational grants renew without another owner dialog
          // while the accepted profile and its revision stay unchanged.
          if (!heldGrant) try {
            const renewed = await request('POST', '/axx-api/authorization/renew', {
              conversation_id: cid, profile_id: activeProfile.profile_id
            });
            applied = renewed?.permission?.active === true && renewed?.permission?.profile_id === activeProfile.profile_id;
            if (applied) S.authData = { ...(S.authData || {}), effective: renewed.permission };
          } catch { applied = false; }
          if (!applied) {
            try {
              const body = {
                conversation_id: cid, level: preset, scope: preset === 'P0' ? 'conversation' : 'desktop',
                duration_minutes: 720, all_apps: true, observe: preset !== 'P0',
                input: ['P3', 'P4', 'P5', 'P6'].includes(preset),
                live_context: ['P1', 'P2', 'P3', 'P4', 'P5', 'P6'].includes(preset),
                computer_use: ['P3', 'P4', 'P5', 'P6'].includes(preset),
                profile_id: activeProfile.profile_id, owner_confirmed: true
              };
              if (wantsPersistent) body.persistent = true;
              await request('POST', '/axx-api/authorization/authorize', body);
            } catch (error) {
              S.profileApplyError = String(error?.message || error).slice(0, 180);
              setState('understanding', `No se pudo aplicar el perfil ${activeProfile.name}: ${S.profileApplyError}. AXX LIVE continuará en el nivel actual.`);
            }
          }
        }
      }
      assertCurrent();
      const wantsVoice = !silent && (options.openMic === true || S.profile?.auto_start_voice_on_session !== false);
      if (wantsVoice) {
        setState('understanding', 'Comprobando micrófono y cancelación de eco…');
        try { mic = await openMicrophone(S.transport); }
        catch (error) {
          if (!['NotAllowedError', 'NotFoundError', 'NotReadableError', 'OverconstrainedError'].includes(error?.name)) throw error;
          // Continue through the same ticket and socket without requesting capture again.
          mic = null;
        }
        assertCurrent();
      }
      const clientInfo = mic ? {
        aec_available: mic.aec,
        echo_cancellation: typeof mic.settings.echoCancellation === 'boolean' ? mic.settings.echoCancellation : null,
        noise_suppression: typeof mic.settings.noiseSuppression === 'boolean' ? mic.settings.noiseSuppression : null,
        auto_gain_control: typeof mic.settings.autoGainControl === 'boolean' ? mic.settings.autoGainControl : null,
        device_sample_rate: Number(mic.settings.sampleRate) || 48000,
        device_label: String(mic.track.label || '').slice(0, 160),
        constraints_applied: { echoCancellation: true, noiseSuppression: false, autoGainControl: true, channelCount: 1 },
        double_talk_supported: mic.aec === true
      } : { aec_available: false, mode: 'silent_no_microphone' };
      S.aec = mic?.aec === true;
      S.duplexFull = S.aec && S.profile?.audio?.full_duplex !== false;
      S.deviceRate = Number(mic?.settings?.sampleRate) || 48000;
      S.sampleRate = 16000;
      const startBody = { conversation_id: cid, client: clientInfo };
      if (S.resumeRequested && S.lastSessionId) startBody.resume_session_id = S.lastSessionId;
      // MOSS/voz se precalientan en segundo plano: nunca bloquean la escucha.
      if (typeof Axx.prepareSpeechAudio === 'function') {
        try { const warm = Axx.prepareSpeechAudio(); warm?.catch?.(() => {}); } catch {}
      }
      warmVoice();
      const started = await request('POST', '/axx-api/live/session/start', startBody);
      if (epoch !== S.lifecycle) {
        if (started?.session?.live_session_id) void request('POST', '/axx-api/live/session/stop', { live_session_id: started.session.live_session_id, reason: 'cancelled_start' }).catch(() => {});
        assertCurrent();
      }
      if (!started || !started.session?.live_session_id || !started.ticket) {
        throw new Error('El backend no devolvió una sesión LIVE válida.');
      }
      S.session = started.session;
      S.sessionId = started.session.live_session_id;
      S.componentReadiness = started.component_readiness || null;
      S.readinessStates = started.readiness_states || null;
      if (started.profile) S.profile = started.profile;
      S.duplexFull = Boolean(S.aec && S.profile?.audio?.full_duplex !== false && started.session?.duplex_degraded !== true);
      await withConnectionTimeout(connectSocket(started, epoch));
      assertCurrent();
      S.active = true;
      S.starting = false;
      S.sessionId = started.session.live_session_id;
      S.lastSessionId = S.sessionId;
      resetReconnect();
      if (options.reconnect) setDetail('Sesión LIVE recuperada sin repetir acciones verificadas.');
      else if (S.readinessStates && S.readinessStates.MIC_READY === false) {
        setDetail('Sesión activa sin micrófono verificado (solo texto hasta conectar o permitir micrófono).');
      } else if (S.componentReadiness && S.componentReadiness.all_warm === false) {
        const warming = [];
        if (!S.componentReadiness.asr_warm) warming.push('reconocimiento de voz');
        if (!S.componentReadiness.tts_warm) warming.push('síntesis de voz');
        if (warming.length) setDetail(`Sesión abierta; precalentando ${warming.join(' y ')}…`);
      }
      render();
      sendControl('client.info', clientInfo);
      if (mic) {
        const pipeline = await startAudioPipeline(S.transport, mic.stream);
        assertCurrent();
        S.stream = mic.stream;
        S.source = S.source || null;
        mic.track.addEventListener('ended', () => {
          if (S.active) setDetail('El micrófono se desconectó. Pulsa Micrófono para volver a abrirlo.');
        });
        await S.ctx?.resume?.().catch(() => {});
        sendControl('audio.start', { sample_rate: S.sampleRate, frame_ms: 20, worklet: S.workletMode });
        // "Escuchando" only appears after the worklet sends a real captured frame.
        S.capturing = false;
        setState('preparing', 'Micrófono abierto; esperando las primeras muestras de audio…');
        window.dispatchEvent(new CustomEvent('axx-live-preparing', { detail: { live_session_id: S.sessionId, phase: 'capture', worklet: S.workletMode } }));
        void prepareLeads(epoch).catch(() => {});
      } else {
        setState('listening', wantsVoice ? 'Micrófono no disponible. Puedes escribir o volver a abrirlo.' :
          'Puedes escribir sin activar el micrófono.');
      }
      try { Axx.companion?.emit?.('listening'); Axx.resident?.activity?.(); } catch {}
      window.dispatchEvent(new CustomEvent('axx-live-started', { detail: { live_session_id: S.sessionId, worklet: S.workletMode, duplex: S.duplexFull } }));
    } catch (error) {
      if (mic?.stream) mic.stream.getTracks().forEach(track => { try { track.stop(); } catch {} });
      if (epoch !== S.lifecycle) return;
      S.lifecycle++;
      S.starting = false;
      S.active = false;
      try { S.ws?.close?.(); } catch {}
      S.ws = null;
      stopLocalResources();
      if (S.sessionId && !options.reconnect) {
        try { await request('POST', '/axx-api/live/session/stop', { live_session_id: S.sessionId, reason: 'start_failed' }); } catch {}
      }
      S.sessionId = null;
      if (options.reconnect && scheduleReconnect('start_failed')) return;
      setState('idle', '');
      const message = String(error?.message || error || 'No se pudo iniciar AXX LIVE.');
      setDetail(message);
      try { Axx.companion?.sayStatus?.(message, true); } catch {}
      render();
    }
  }

  function stopLocalResources() {
    try { if (S.fallbackProcessor?.stop) S.fallbackProcessor.stop(); } catch {}
    try { S.node?.port && (S.node.port.onmessage = null); S.node?.disconnect?.(); } catch {}
    try { S.source?.disconnect?.(); } catch {}
    try { S.stream?.getTracks?.().forEach(track => { try { track.stop(); } catch {} }); } catch {}
    try { if (S.ctx && S.ctx.state !== 'closed') void S.ctx.close().catch(() => {}); } catch {}
    S.fallbackProcessor = S.node = S.source = S.stream = S.ctx = null;
    S.local.voiceRun = 0;
    S.local.voiceOnsetAt = 0;
  }

  async function cleanupLocal({ keepSessionId = false, reason = 'user_stop', stopBackend = false } = {}) {
    S.lifecycle++;
    invalidateTextTurns();
    S.textQueue = Promise.resolve();
    S.turnAck = false;
    clearPointing();
    if (reason !== 'socket_closed' && reason !== 'start_failed') resetReconnect();
    const ws = S.ws;
    const oldSession = S.sessionId;
    // A session under manual control refuses microphone and orders for good: the owner's next start must not resume it.
    const held = S.localControlHold || S.session?.manual_mode === true;
    stopTTS({ notifyBackend: false, reason });
    S.active = false;
    S.starting = false;
    S.capturing = false;
    S.micMuted = S.screenShared = false;  // The next socket starts with an open microphone and nothing shared.
    S.native.active = false;
    stopNativeAudio(true);
    publishPresence('idle');
    S.ws = null;
    S.tts.active = false;
    S.tts.audible = false;
    S.tts.ducking = false;
    try { S.reader?.stop?.(); } catch {}
    restoreLocalChains();
    activeVoiceChains.clear();
    stopLocalResources();
    if (ws) {
      ws.onmessage = ws.onclose = ws.onerror = null;
      try { if (ws.readyState === 1 && reason !== 'socket_closed') ws.send(JSON.stringify({ type: 'session.stop', reason })); } catch {}
      try { ws.close?.(); } catch {}
    }
    if (stopBackend && oldSession) {
      try { await request('POST', '/axx-api/live/session/stop', { live_session_id: oldSession, reason }); } catch {}
    }
    if (held && !keepSessionId) S.lastSessionId = null;
    else if (keepSessionId || oldSession) S.lastSessionId = oldSession;
    S.sessionId = null;
    S.session = null;
    S.localControlHold = false;
    S.task = S.ask = null;
    Axx.liveCaptions?.begin();
    S.transcript.stable = ''; S.transcript.provisional = '';
    S.uiState = 'idle';
    S.detail = '';
    if (S.ui.pause) { S.ui.pause.dataset.paused = 'false'; S.ui.pause.textContent = 'Pausar'; }
    render();
    window.dispatchEvent(new CustomEvent('axx-live-stopped', { detail: { reason, live_session_id: oldSession } }));
    try { Axx.resident?.activity?.(); } catch {}
  }

  async function stop(reason = 'user_stop') {
    if (!S.active && !S.starting && !S.sessionId) { S.lifecycle++; S.textRevision++; resetReconnect(); hidePanel(); return; }
    const sid = S.sessionId || S.lastSessionId;
    await cleanupLocal({ reason });
    if (sid) {
      try { await request('POST', '/axx-api/live/session/stop', { live_session_id: sid, reason }); } catch {}
    }
    if (S.active || S.starting) return;
    if (S.ui.panel) S.ui.panel.hidden = true;
    render();
  }

  async function toggle() {
    if (S.active || S.starting) await stop('user_stop');
    else await start({ resume: Boolean(S.lastSessionId) });
  }

  function invalidateTextTurns() {
    S.textRevision++;
    for (const finish of S.pendingTurns.values()) finish(false);
  }

  // The socket preserves order while its reader can preempt a stalled action.
  // Acknowledgement means admitted to LIVE, never that an effect was verified.
  function sendSocketText(clean, valid) {
    const clientTurnId = ++S.nextTurnId;
    return new Promise(resolve => {
      const finish = accepted => {
        clearTimeout(timer);
        S.pendingTurns.delete(clientTurnId);
        resolve(accepted && valid());
      };
      const timer = setTimeout(() => finish(false), 5000);
      S.pendingTurns.set(clientTurnId, finish);
      if (!sendControl('turn.text', { client_turn_id: clientTurnId, source: 'text', text: clean })) finish(false);
    });
  }

  function sendText(text) {
    const clean = String(text || '').trim();
    if (!S.active || !S.sessionId || !clean || clean.length > 4000) return Promise.resolve(false);
    const sid = S.sessionId, epoch = S.lifecycle, revision = S.textRevision;
    const valid = () => S.active && S.sessionId === sid && S.lifecycle === epoch && S.textRevision === revision;
    if (S.localControlHold || S.session?.manual_mode === true) return Promise.resolve(false);
    if (S.turnAck) return sendSocketText(clean, valid);
    // Older peers without turn acknowledgements retain the serial HTTP contract.
    const send = async () => {
      if (!valid()) return false;
      try {
        const result = await request('POST', '/axx-api/live/session/text', { live_session_id: sid, text: clean, source: 'text' });
        if (!valid() || result?.ok !== true || result.live_session_id !== sid) return false;
        if (result.session) S.session = result.session;
        return true;
      } catch { return false; } // An uncertain request is never retried automatically.
    };
    const sent = S.textQueue.then(send, send);
    S.textQueue = sent.then(() => undefined, () => undefined);
    return sent;
  }

  // -----------------------------------------------------------------------
  // Initialization
  // -----------------------------------------------------------------------
  function init() {
    wrapVoiceAudio();
    buildUi();
    hookReader();
    // Hotkey verificado sin conflictos con Alt+Shift+A/V/D/L/N,
    // Ctrl+Alt+Space, Ctrl+Alt+Shift+V ni Escape:
    // Ctrl + Alt + L alterna AXX LIVE; Ctrl + Alt + I interrumpe; Esc dos veces (en 0,7 s) termina LIVE.
    let lastEscape = 0;
    document.addEventListener('keydown', event => {
      if (event.repeat || event.isComposing) return;
      if (event.key === 'Escape' && S.active && !event.ctrlKey && !event.altKey && !event.metaKey) {
        // A single Esc keeps its usual meaning (close Magic Pen, clear search); fields and dialogs keep both presses.
        const busy = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target?.tagName || '') || event.target?.isContentEditable
          || document.querySelector('.ffl-dialog:not([hidden]), #freefall-auth-center:not([hidden])') || Axx.magicPen?.isOpen?.();
        const t = now();
        if (!busy && t - lastEscape < 700) { lastEscape = 0; event.preventDefault(); void stop('escape_twice'); return; }
        lastEscape = busy ? 0 : t;
      }
      if (event.ctrlKey && event.altKey && !event.metaKey && !event.shiftKey && event.code === 'KeyL') {
        event.preventDefault();
        void toggle();
      } else if (event.ctrlKey && event.altKey && !event.metaKey && !event.shiftKey && event.code === 'KeyI') {
        if (S.active) { event.preventDefault(); interrupt(); }
      }
    }, true);
    let readerTimer = 0;
    readerTimer = setInterval(() => {
      if (S.readerHooked) return;
      if (hookReader()) { S.readerHooked = true; clearInterval(readerTimer); }
    }, 600);
    if (readerTimer.unref) readerTimer.unref();
    window.addEventListener('pagehide', () => { void cleanupLocal({ reason: 'pagehide' }); });
    window.addEventListener('beforeunload', () => { void cleanupLocal({ reason: 'beforeunload' }); });
    void refreshPolicyProfiles();
    render();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();

  Axx.freefallLive = {
    get presenting() { return S.presenting; },
    refreshHud: render,
    start: options => start(options || {}),
    stop: reason => stop(reason || 'user_stop'),
    toggle, show, hide: hidePanel, interrupt, sendText, setReplyMuted, holdControlLocally, applyControlSnapshot,
    sendControl: (type, extra) => sendControl(type, extra),
    openAuthorizationCenter: () => openAuthCenter(),
    refreshAuthorizationCenter: () => refreshAuthCenter(),
    profile: async () => request('GET', '/axx-api/live/profile'),
    saveProfile: async (patch, reason = 'owner_update') => request('POST', '/axx-api/live/profile', { patch, reason }),
    restoreProfile: async () => request('POST', '/axx-api/live/profile/restore', {}),
    getProfile: () => S.profile,
    profiles: async () => request('GET', '/axx-api/authorization/profiles'),
    activateProfile: async (profileId, acceptanceRef = 'owner-ui-activate') => request('POST', '/axx-api/authorization/profiles/activate', { profile_id: profileId, owner_confirmed: true, acceptance_ref: acceptanceRef }),
    resumeProfile: async (profileId, acceptanceRef = 'owner-ui-resume') => request('POST', '/axx-api/authorization/profiles/resume', { profile_id: profileId, owner_confirmed: true, acceptance_ref: acceptanceRef }),
    getActivePolicyProfile: () => S.activePolicyProfile,
    getPolicyProfiles: () => (S.policyProfiles || []).slice(),
    get active() { return S.active || S.starting; },
    get ownerSpeaking() { return S.active && S.ownerSpeaking === true; },
    get capturing() { return S.capturing; },
    get repliesMuted() { return S.replyMuted || S.profile?.tts?.silent_mode === true; },
    get nativeActive() { return S.native.active; },
    get engineMode() { return S.native.mode; },
    get effectiveMode() { return S.native.effectiveMode; },
    get sessionId() { return S.sessionId; },
    get state() { return S.active || S.starting ? S.uiState : 'idle'; },
    get label() { return STATE_LABELS[S.uiState] || STATE_LABELS.idle; },
    get duplexFull() { return S.duplexFull; },
    get aec() { return S.aec; },
    get workletMode() { return S.workletMode; },
    get transcript() { return { ...S.transcript }; },
    get lastFinalText() { return S.lastFinalText; },
    get receipts() { return S.receipts.slice(); },
    get plans() { return Array.from(S.plans.values()); },
    get metrics() {
      return {
        sentFrames: S.sentFrames, droppedFrames: S.droppedFrames,
        localDuckLatencyMs: S.local.duckLatency, localStopLatencyMs: S.local.stopLatency,
        deviceRate: S.deviceRate, sampleRate: S.sampleRate, worklet: S.workletMode,
        duplexFull: S.duplexFull, aec: S.aec, ttsActive: S.tts.active,
        capturing: S.capturing, nativeActive: S.native.active, nativeMode: S.native.mode,
        effectiveMode: S.native.effectiveMode, lastPointing: S.native.lastPointing,
        lastEventAt: S.lastEventAt, ring: S.ring.slice(), events: S.events.slice(-120)
      };
    },
    targets: { ...TARGET_LATENCY },
    _state: S
  };
  try { window.dispatchEvent(new CustomEvent('axx-live-ready')); } catch {}
})(window.Axx);
