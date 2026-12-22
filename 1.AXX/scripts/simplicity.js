/* PROJECT SIMPLICITY 2.0 — one intelligence profile, one grouped assistance
   authorization and AUTO WINDOW Live Context + universal Computer Use. */
(function (Axx) {
  'use strict';
  if (!Axx) return;

  const $ = id => document.getElementById(id);
  const esc = value => String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  const splitList = value => String(value || '').split(/[,\n]/).map(s => s.trim()).filter(Boolean);
  const friendlyApp = value => {
    const raw = String(value || '').replace(/\.exe$/i, '').replace(/[_-]+/g, ' ').trim();
    return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : '';
  };

  // Natural summary for tool receipts: details stay in the command card.
  Axx.naturalToolReceipt = receipt => {
    if (!receipt || typeof receipt !== 'object') return 'No recibí un recibo de la herramienta.';
    const error = receipt.error && typeof receipt.error === 'object' ? receipt.error : {};
    if (receipt.state === 'awaiting_approval') return 'La operación quedó preparada y espera tu aprobación en AXX.';
    if (['blocked', 'failed', 'cancelled'].includes(receipt.state))
      return 'No pude completar la acción: ' + String(error.message || error.code || 'la herramienta no completó la operación').slice(0, 300) + '.';
    const out = receipt.output && typeof receipt.output === 'object' ? receipt.output : {};
    if (out.computer_use_status) {
      if (out.computer_use_status === 'AVAILABLE') return 'Computer Use está disponible y con control físico autorizado en esta conversación.';
      if (out.computer_use_status === 'OBSERVE_ONLY') return 'Computer Use solo permite observar en este momento; el control físico no está autorizado.';
      return 'Computer Use requiere autorización. ' + (out.missing_permission || 'Activa Asistente activo en Inteligencia y asistencia.');
    }
    if (out.visual_capture_status) {
      const fg = out.foreground_observation && typeof out.foreground_observation === 'object' ? out.foreground_observation : {};
      const win = fg.window_title || fg.application;
      const base = win ? 'Ventana activa: ' + String(win).slice(0, 180) + '.' : 'No hay una ventana activa detectable.';
      return out.visual_capture_status === 'AVAILABLE' ? base + ' La observación está autorizada en el modo vigente.'
        : base + ' La observación visual requiere permiso; puedes activarlo en Inteligencia y asistencia.';
    }
    if (receipt.tool_name === 'axx_omnis_status')
      return 'AXX OMNIS ' + String(out.version || '') + ' operativo. Proveedor: ' + String(out.provider || 'sin definir') + '.';
    if (receipt.state === 'succeeded' && receipt.postconditions_passed === true)
      return receipt.consultative ? 'Consulta completada. Los detalles técnicos están disponibles en la tarjeta de la herramienta.'
        : 'Acción completada y verificada.';
    if (receipt.state === 'succeeded')
      return 'La acción se entregó, pero no se confirmó el efecto final. Revísala antes de repetir.';
    return 'Resultado recibido. Revisa los detalles en Comandos.';
  };

  const MODE_COPY = {
    conversation: {
      label: 'Conversación', short: 'Conversa y genera contenido',
      detail: 'Funciones conversacionales y generación de contenido. No concede control del escritorio.',
      can: ['Conversar, resumir, redactar y generar contenido', 'Analizar texto y usar comandos de lectura'],
      cannot: 'No observa ni controla aplicaciones.',
    },
    assistant: {
      label: 'Asistente activo', short: 'Live Context + Computer Use',
      detail: 'AXX observa la aplicación relevante y ejecuta órdenes rutinarias dentro del alcance aceptado.',
      can: ['Live Context con selección automática de ventana (Auto Window)', 'Observar aplicaciones, leer controles UIA y preparar contexto',
        'Abrir y cerrar aplicaciones normalmente, cambiar de ventana y usar mouse/teclado dentro del alcance',
        'Ajustar volumen y multimedia, buscar archivos y usar herramientas compatibles', 'Usar Magic Pen y modelos textuales o multimodales autorizados'],
      cannot: 'No delega en Acts ni ejecuta rutinas en segundo plano.',
    },
    autonomous: {
      label: 'Autónomo', short: 'Acts, Spaces y trabajo continuo',
      detail: 'Incluye Asistente activo y permite trabajo delegado y persistente según el alcance.',
      can: ['Todo lo incluido en Asistente activo', 'Delegar en Acts y equipos', 'Usar Spaces, handoffs, misiones prolongadas, rutinas y recuperación',
        'Trabajo en segundo plano coordinado con ventanas autorizadas'],
      cannot: 'Las operaciones sensibles, destructivas, financieras o externas siguen requiriendo confirmación.',
    },
  };

  const wait = () => {
    if (!Axx.backendRequest || !$('view-ai')) return setTimeout(wait, 80);
    init();
  };

  function init() {
    if ($('simplicity-hub')) return;
    if (!document.querySelector('link[data-axx-simplicity]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = 'scripts/simplicity.css'; link.dataset.axxSimplicity = '1';
      document.head.append(link);
    }
    const view = $('view-ai');
    const desc = view.querySelector(':scope > .panel-description');
    if (desc) desc.textContent = 'Conecta una vez, elige cómo quieres que AXX piense y te ayude. Live Context y Computer Use comparten una sola autorización con selección automática de aplicaciones.';
    if (Array.isArray(Axx.FEATURES)) {
      const feature = Axx.FEATURES.find(item => item && item.id === 'ai');
      if (feature) {
        feature.title = 'Inteligencia y asistencia';
        feature.description = 'Proveedor, nivel de inteligencia, Live Context, Computer Use y ranking por tarea.';
        feature.availability = 'CONFIGURACIÓN ÚNICA · AUTO WINDOW';
      }
    }

    const hub = document.createElement('section');
    hub.id = 'simplicity-hub';
    hub.setAttribute('aria-label', 'Inteligencia y asistencia');
    hub.innerHTML = `
      <section class="sp-glass sp-hero">
        <div>
          <p class="sp-sub">Una conexión para Chat, Live, Acts y Magic Pen. AXX elige el modelo en cada tarea.</p>
        </div>
        <div id="sp-status-grid" class="sp-status-grid" aria-live="polite">
          <div class="sp-status"><small>Inteligencia</small><strong class="sp-skeleton">&nbsp;</strong></div>
          <div class="sp-status"><small>Asistencia</small><strong class="sp-skeleton">&nbsp;</strong></div>
          <div class="sp-status"><small>Observando</small><strong class="sp-skeleton">&nbsp;</strong></div>
          <div class="sp-status"><small>Acts preparados</small><strong class="sp-skeleton">&nbsp;</strong></div>
        </div>
        <div id="sp-alert"></div>
      </section>
      <section class="sp-glass sp-steps">
        <p class="sp-section-label">Inteligencia</p>
        <div id="sp-intelligence-body"></div>
        <div id="sp-auto-result" aria-live="polite"></div>
        <p class="sp-section-label" style="margin-top:4px">Asistencia</p>
        <div id="sp-assistance-body"></div>
        <div id="sp-consent-body"></div>
        <div id="sp-active"></div>
        <p id="sp-feedback" class="sp-feedback" role="status" aria-live="polite"></p>
      </section>
      <details class="sp-glass sp-ollama" id="sp-ollama">
        <summary><strong>Ollama Cloud · plan, saldo y consumo oficial</strong><small id="sp-ollama-summary">Balance y uso por modelo · presupuesto AXX separado</small></summary>
        <div class="sp-ollama-body" id="sp-ollama-body">
          <p class="sp-note">Abre esta sección para consultar el saldo y consumo oficiales de Ollama Cloud. Los datos oficiales y el gasto registrado por AXX se muestran por separado.</p>
        </div>
      </details>
      <details class="sp-glass sp-ranking" id="sp-ranking">
        <summary><strong>Ranking de modelos por tarea</strong><small id="sp-ranking-summary">Conexión · disponibilidad · capacidades · rendimiento · calidad · coste</small></summary>
        <div class="sp-ranking-body" id="sp-ranking-body">
          <p class="sp-note">Abre esta sección para cargar recomendaciones por tarea con evidencia medida y declarada separadas. No ejecuta inferencias.</p>
        </div>
      </details>`;
    view.prepend(hub);

    const advanced = document.createElement('details');
    advanced.className = 'sp-glass sp-advanced-panel';
    advanced.id = 'sp-advanced';
    advanced.innerHTML = '<summary>Avanzado</summary><div class="sp-advanced-body"></div>';
    const advBody = advanced.querySelector('.sp-advanced-body');
    [...view.children].filter(node => node !== hub && node !== advanced && node !== desc).forEach(node => advBody.append(node));
    view.append(advanced);

    const state = {
      overview: null, ranking: null, rankingLoading: false, busy: false, backendPending: true,
      ollama: null, ollamaLoading: false, ollamaError: '', ollamaRange: '7d',
      preference: 'balanced', selectedMode: 'assistant', live: true, computer: true, autoWindow: true,
      allApps: true, applications: '', excludedApps: '', duration: 120, destination: '', queryText: '',
      primaryProvider: '', formSynced: false, chatSynced: false, error: '',
    };
    // phase7-ui may build its technical panels lazily; keep every legacy node
    // inside the collapsed Avanzado section so the primary hub stays clean.
    function absorbLegacy() {
      const view = $('view-ai'); const advanced = $('sp-advanced'); if (!view || !advanced) return;
      const body = advanced.querySelector('.sp-advanced-body'); if (!body) return;
      [...view.children].forEach(node => {
        if (node === hub || node === advanced) return;
        if (node.matches('.panel-description') && node === desc) return;
        if (node.closest('#simplicity-hub')) return;
        body.append(node);
      });
    }
    function installShortcuts() {
      const icon = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M12 3l2.2 5.3L20 10l-5.8 1.7L12 17l-2.2-5.3L4 10l5.8-1.7L12 3Z"/><path d="M19 16l.9 2.1L22 19l-2.1.9L19 22l-.9-2.1L16 19l2.1-.9L19 16Z"/></svg>';
      const chatView = $('view-chat');
      let chatActions = chatView?.querySelector('.chat-context-strip') || null;
      if (chatView && !chatActions) {
        // Keep the compact chat header clean: these contextual shortcuts live in their
        // own slim wrap-safe row inside the current message column (#cw-main when the
        // messages layout owns #view-chat as a sidebar+main flex row).
        chatActions = document.createElement('div');
        chatActions.className = 'chat-context-strip';
        chatActions.setAttribute('aria-label', 'Asistencia, inteligencia y consumo');
        const main = chatView.querySelector('#cw-main');
        const host = main || chatView;
        const log = chatView.querySelector('#chat-log');
        if (log && log.parentNode === host) host.insertBefore(chatActions, log);
        else if (main) main.prepend(chatActions);
        else chatView.prepend(chatActions);
      }
      if (chatActions && !$('sp-hub-launch')) {
        const shortcut = document.createElement('button');
        shortcut.type = 'button'; shortcut.id = 'sp-hub-launch'; shortcut.className = 'sp-hub-shortcut';
        shortcut.innerHTML = icon + '<span>Inteligencia y asistencia</span>';
        shortcut.setAttribute('aria-label', 'Abrir Inteligencia y asistencia');
        shortcut.onclick = openHub;
        chatActions.append(shortcut);
      }
      if (chatActions && !$('ollama-chat-launch')) {
        const ollamaShortcut = document.createElement('button');
        ollamaShortcut.type = 'button'; ollamaShortcut.id = 'ollama-chat-launch'; ollamaShortcut.className = 'sp-hub-shortcut';
        ollamaShortcut.innerHTML = icon + '<span id="ollama-chat-label">Ollama Cloud</span>';
        ollamaShortcut.setAttribute('aria-label', 'Abrir el centro de Ollama Cloud');
        ollamaShortcut.onclick = () => {
          openHub();
          const panel = $('sp-ollama');
          if (panel) { panel.open = true; void loadOllama(); panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
        };
        chatActions.append(ollamaShortcut);
      }
      updateChatOllamaShortcut();
      if ($('view-settings') && !$('sp-settings-open')) {
        const settingsShortcut = document.createElement('button');
        settingsShortcut.type = 'button'; settingsShortcut.id = 'sp-settings-open'; settingsShortcut.className = 'wide-button';
        settingsShortcut.textContent = 'Inteligencia y asistencia · Live Context y Computer Use';
        settingsShortcut.onclick = openHub;
        $('view-settings').prepend(settingsShortcut);
      }
    }
    function syncChatConnection(providerName, model) {
      try {
        const companion = Axx.companion; const prefs = companion?.data?.prefs;
        if (!companion || !prefs || !providerName) return;
        const targetModel = model || prefs.model || '';
        if (prefs.provider === 'bridge' && prefs.selection_mode === 'manual'
            && prefs.apiConnection === providerName && prefs.model === targetModel) return;
        Object.assign(prefs, { provider: 'bridge', selection_mode: 'manual',
          apiConnection: providerName, model: targetModel });
        try { companion.syncPreferences?.(); } catch (_) {}
        try { companion.save?.(); } catch (_) {}
        try { Axx.synthesize?.(); } catch (_) {}
      } catch (_) {}
    }
    function syncChatFromOverview() {
      if (state.chatSynced) return;
      const p = profileData(); const eff = p.effective_primary || {};
      if (p.connected && eff.provider_name) {
        state.chatSynced = true;
        syncChatConnection(eff.provider_name, eff.model || '');
      }
    }
    let feedbackTimer = null;
    let pollTimer = null;

    function setFeedback(text, kind = '') {
      const el = $('sp-feedback'); if (!el) return;
      el.textContent = text || ''; el.dataset.kind = kind;
      clearTimeout(feedbackTimer);
      if (text && kind === 'ok') feedbackTimer = setTimeout(() => { if (el.textContent === text) { el.textContent = ''; el.dataset.kind = ''; } }, 7000);
    }
    const api = (method, path, body) => Axx.backendRequest(method, path, body);
    const activeConversation = () => Axx.chatWorkspace?.active?.id || '';
    async function ensureConversation() {
      let cid = activeConversation();
      if (cid) return cid;
      try { await Axx.chatWorkspace?.refresh?.(); } catch (_) {}
      cid = activeConversation();
      if (cid) return cid;
      const created = await api('POST', '/axx-api/chat/create', { title: 'Conversación' });
      cid = created?.id || created?.conversation?.id || created?.chat?.id || created?.conversation_id || '';
      if (cid) {
        try { await Axx.chatWorkspace?.refresh?.(); } catch (_) {}
        try { await Axx.chatWorkspace?.select?.(cid); } catch (_) {}
      }
      return cid;
    }
    const profileData = () => state.overview?.profile || {};
    const permissions = () => state.overview?.permissions || { mode: 'conversation', mode_label: 'Conversación', active: false };
    function connections() {
      const all = (profileData().connections || []).filter(c => c && c.name);
      const clear = all.filter(c => !(c.kind === 'freellmapi' && /^(Candidate |Axx anonymous )/i.test(c.name)));
      return clear.length ? clear : all;
    }
    const readyConnections = () => connections().filter(c => c.ready);
    const eligibleDestinations = () => readyConnections().filter(c => c.source_context_eligible && c.allow_sensitive);

    function syncFormFromOverview() {
      const p = profileData();
      state.preference = p.preference || 'balanced';
      state.primaryProvider = p.primary_provider || '';
      state.allowed = Array.isArray(p.allowed_providers) ? [...p.allowed_providers] : [];
      state.budgetMode = p.budget_mode || 'authorized';
      const perms = permissions();
      if (perms.active && perms.mode && MODE_COPY[perms.mode]) state.selectedMode = perms.mode;
      if (perms.active) {
        const scope = perms.scope || {};
        state.live = scope.live_context !== false;
        state.computer = scope.computer_use !== false;
        state.allApps = scope.all_apps !== false;
        state.applications = (scope.applications || []).join(', ');
        state.excludedApps = (scope.excluded_apps || []).join(', ');
      }
      const eligible = eligibleDestinations();
      const preferred = eligible.find(c => c.name === (p.effective_primary?.provider_name || '')) || eligible[0];
      if (!state.destination || !eligible.some(c => c.name + '|' + c.model === state.destination)) {
        if (preferred) state.destination = preferred.name + '|' + preferred.model;
      }
      state.formSynced = true;
    }
    function destinationOptions() {
      const eligible = eligibleDestinations();
      if (!eligible.length) return '<option value="">Sin destino autorizado para observaciones (solo local)</option>';
      return eligible.map(c => {
        const value = c.name + '|' + (c.model || '');
        return `<option value="${esc(value)}"${state.destination === value ? ' selected' : ''}>${esc(c.name)} · ${esc(c.model || 'modelo')} · selección automática de modelo</option>`;
      }).join('');
    }
    function destinationData() {
      if (!state.destination) return null;
      const [provider_name, model] = state.destination.split('|');
      return provider_name ? { provider_name, model: model || '', allow_sensitive: false } : null;
    }

    async function refreshOverview({ syncForm = false, quiet = false } = {}) {
      const cid = activeConversation();
      try {
        const overview = await api('GET', '/axx-api/intelligence/overview' + (cid ? '?conversation_id=' + encodeURIComponent(cid) : ''));
        state.overview = overview;
        state.backendPending = false;
        if (syncForm || !state.formSynced) syncFormFromOverview();
        syncChatFromOverview();
        installShortcuts();
        render();
        if (!state.ollama && !state.ollamaLoading) void loadOllama();
        try { window.dispatchEvent(new CustomEvent('axx-permission-update', { detail: permissions() })); } catch (_) {}
        return true;
      } catch (error) {
        const message = String(error?.message || error || '');
        if (/backend is starting|starting/i.test(message) || !state.overview) {
          state.backendPending = true;
          renderStatus();
          return false;
        }
        if (!quiet) state.error = message;
        return false;
      }
    }

    async function saveProfile(patch, successText) {
      if (state.busy) return;
      state.busy = true;
      try {
        const result = await api('POST', '/axx-api/intelligence/profile', patch);
        if (state.overview) state.overview.profile = result;
        state.chatSynced = false;
        await refreshOverview({ syncForm: true });
        if (successText) setFeedback(successText, 'ok');
      } catch (error) {
        setFeedback(error?.message || String(error), 'bad');
      } finally { state.busy = false; }
    }

    function renderStatus() {
      const grid = $('sp-status-grid'); if (!grid) return;
      if (!state.overview) {
        grid.innerHTML = `
          <div class="sp-status" data-state="warn"><small>Inteligencia</small><strong>Iniciando AXX…</strong></div>
          <div class="sp-status"><small>Asistencia</small><strong>Esperando backend</strong></div>
          <div class="sp-status"><small>Observando</small><strong>—</strong></div>
          <div class="sp-status"><small>Acts preparados</small><strong>—</strong></div>`;
        $('sp-alert').innerHTML = '';
        return;
      }
      const o = state.overview; const p = profileData(); const eff = p.effective_primary || {};
      const perms = permissions();
      const intelligenceText = o.connected ? `${eff.provider_name || 'Principal'} · ${eff.model || ''}` : 'Sin proveedor listo';
      const live = perms.live_context || {};
      const target = live.target || perms.target || {};
      const appName = friendlyApp(target.application || target.process_name || '');
      const observingText = perms.active && live.enabled
        ? (perms.paused ? 'En pausa' : (appName ? appName + (target.title && appName.toLowerCase() !== String(target.title).toLowerCase() ? ' · ' + String(target.title).slice(0, 34) : '') : 'Selección automática'))
        : 'Inactivo';
      const assistanceText = perms.active ? `${perms.mode_label || 'Asistente'}${perms.paused ? ' · en pausa' : ' · activo'}` : (perms.mode_label || 'Conversación');
      const acts = o.acts || { enabled: 0, total: 0 };
      grid.innerHTML = `
        <div class="sp-status" data-state="${o.connected ? 'ok' : 'bad'}"><small>Inteligencia</small><strong>${esc(intelligenceText)}</strong></div>
        <div class="sp-status" data-state="${perms.active ? 'ok' : 'warn'}"><small>Asistencia</small><strong>${esc(assistanceText)}</strong></div>
        <div class="sp-status" data-state="${perms.active && live.enabled && !perms.paused ? 'ok' : ''}"><small>Observando</small><strong>${esc(observingText)}</strong></div>
        <div class="sp-status" data-state="${acts.total && acts.enabled === acts.total ? 'ok' : 'warn'}"><small>Acts preparados</small><strong>${esc((acts.enabled ?? 0) + '/' + (acts.total ?? 0))}</strong></div>`;
      const alert = $('sp-alert');
      if (!o.connected) {
        const issues = (o.diagnostics || []).filter(d => d && d.code === 'NO_PROVIDER_AVAILABLE')[0]?.connections
          || connections().filter(c => c.issue).slice(0, 3);
        alert.innerHTML = `<div class="sp-alert"><div><strong>Falta una conexión lista</strong><span>${esc(issues.length ? issues.map(c => c.name + ': ' + (c.issue || 'pendiente')).join(' · ') : 'Conecta o reconecta un proveedor para activar la inteligencia y los doce Acts.')}</span></div><button type="button" class="sp-btn sp-primary" data-sp-action="open-providers">Reconectar proveedor</button></div>`;
      } else if (o.onboarding_needed) {
        alert.innerHTML = `<div class="sp-alert"><div><strong>Nuevo: Inteligencia y asistencia</strong><span>Elige tu nivel de inteligencia y autoriza una sola vez Live Context + Computer Use. AXX selecciona las ventanas automáticamente; los ajustes técnicos siguen en Avanzado.</span></div><button type="button" class="sp-btn" data-sp-action="finish-onboarding">Entendido</button></div>`;
      } else if (state.error) {
        alert.innerHTML = `<div class="sp-alert"><div><strong>Estado temporal</strong><span>${esc(state.error)}</span></div><button type="button" class="sp-btn" data-sp-action="retry">Reintentar</button></div>`;
      } else { alert.innerHTML = ''; }
    }

    function renderIntelligence() {
      if (!state.overview) { $('sp-intelligence-body').innerHTML = '<p class="sp-note">Cargando estado de inteligencia…</p>'; return; }
      const p = profileData();
      const conns = connections();
      const current = conns.find(c => c.name === state.primaryProvider) || readyConnections()[0] || null;
      // The owner's chosen model can differ from the one the connection was saved with.
      const eff = p.effective_primary || {};
      const modelOf = c => (c.name === eff.provider_name && eff.model) || c.model || '';
      const options = ['<option value="">Selecciona una conexión</option>', ...conns.map(c =>
        `<option value="${esc(c.name)}"${c.name === state.primaryProvider ? ' selected' : ''}>${esc(c.name)} · ${esc(modelOf(c))}${c.ready ? '' : ' · ' + esc(c.issue || 'pendiente')}</option>`)].join('');
      const ready = readyConnections();
      const allowedChecked = state.allowed.length ? new Set(state.allowed) : new Set(ready.map(c => c.name));
      const labels = [{ id: 'auto', label: 'Automático', desc: 'Elige el modelo según la tarea.' },
        { id: 'fast', label: 'Rápido', desc: 'Respuesta rápida y rutas locales o ligeras.' },
        { id: 'balanced', label: 'Equilibrado', desc: 'Equilibra calidad, velocidad y especialidad.' },
        { id: 'max', label: 'Máxima inteligencia', desc: 'Prioriza los modelos más capaces disponibles.' },
        { id: 'economy', label: 'Económico', desc: 'Primero rutas locales y gratuitas.' }];
      const manualActive = state.preference === 'manual';
      $('sp-intelligence-body').innerHTML = `
        <div class="sp-field-row">
          <label class="sp-field"><span>Proveedor principal</span><select id="sp-primary-provider">${options}</select></label>
          <div class="sp-field"><span>Estado de la conexión</span>
            <div class="sp-actions">
              <span class="sp-badge" data-kind="${current?.ready ? 'measured' : 'declared'}">${esc(current ? (current.ready ? 'Lista · ' + modelOf(current) : (current.issue || 'Requiere configuración')) : 'Sin conexión')}</span>
              <button type="button" class="sp-btn" data-sp-action="auto-best">Elegir el mejor</button>
              <button type="button" class="sp-btn" data-sp-action="open-providers">Configurar / reconectar</button>
            </div>
          </div>
        </div>
        <div class="sp-segment" role="radiogroup" aria-label="Nivel de inteligencia">
          ${labels.map(item => `<button type="button" class="sp-choice" role="radio" aria-checked="${state.preference === item.id}" data-preference="${item.id}"><strong>${esc(item.label)}</strong><small>${esc(item.desc)}</small></button>`).join('')}
        </div>
        ${manualActive ? '<p class="sp-note">Modo manual activo: los Acts conservan su selección individual en Avanzado.</p>' : ''}
        <details class="sp-advanced-panel" ${manualActive ? 'open' : ''}><summary>Opciones avanzadas de inteligencia · manual, alternativas y presupuesto</summary><div class="sp-advanced-body">
          <div class="sp-actions">
            <button type="button" class="sp-btn" data-preference="manual" aria-pressed="${manualActive}">Usar selección manual por Act</button>
            <span class="sp-note">Solo necesario si quieres fijar modelos distintos por especialista.</span>
          </div>
          <div class="sp-field-row">
            <div class="sp-field"><span>Proveedores alternativos permitidos para fallback</span><div class="sp-checks">${ready.map(c => `<label class="sp-check"><input type="checkbox" data-sp-allowed value="${esc(c.name)}"${allowedChecked.has(c.name) ? ' checked' : ''}><span>${esc(c.name)} · ${esc(c.model || '')}</span></label>`).join('') || '<span class="sp-note">Conecta un proveedor para elegir alternativas.</span>'}</div></div>
            <label class="sp-field"><span>Presupuesto autorizado</span><select id="sp-budget"><option value="free_only"${state.budgetMode === 'free_only' ? ' selected' : ''}>Solo rutas gratuitas o locales</option><option value="authorized"${state.budgetMode === 'authorized' ? ' selected' : ''}>También conexiones con cuota ya autorizadas</option></select></label>
          </div>
          <p class="sp-note">Si una conexión o modelo falla, AXX probará solo alternativas habilitadas y ya autorizadas, con diagnóstico específico. Nunca compra créditos ni activa facturación; AX Connect conserva su reserva del 30 %.</p>
        </div></details>`;
    }

    function renderAssistance() {
      if (!state.overview) { $('sp-assistance-body').innerHTML = ''; return; }
      const mode = state.selectedMode;
      const conversation = mode === 'conversation';
      $('sp-assistance-body').innerHTML = `
        <div class="sp-segment" style="grid-template-columns:repeat(auto-fit,minmax(132px,1fr))" role="radiogroup" aria-label="Nivel de asistencia">
          ${Object.entries(MODE_COPY).map(([id, item]) => `<button type="button" class="sp-choice" role="radio" aria-checked="${mode === id}" data-mode="${id}"><strong>${esc(item.label)}</strong><small>${esc(item.short)}</small></button>`).join('')}
        </div>
        <div class="sp-toggle-grid${conversation ? ' sp-muted' : ''}" aria-label="Capacidades de asistencia">
          <label class="sp-toggle"><input id="sp-live" type="checkbox"${state.live && !conversation ? ' checked' : ''}${conversation ? ' disabled' : ''}><strong>Live Context · Auto Window</strong><small>AXX identifica automáticamente la aplicación y ventana relevante, lee UIA/OCR y envía solo el contexto necesario. Sin seleccionar ventanas a mano.</small></label>
          <label class="sp-toggle"><input id="sp-computer" type="checkbox"${state.computer && !conversation ? ' checked' : ''}${conversation ? ' disabled' : ''}><strong>Computer Use universal</strong><small>AXX abre, cierra, escribe y ejecuta herramientas en las aplicaciones autorizadas con cualquier modelo compatible conectado, no solo ChatGPT.</small></label>
        </div>`;
    }

    function consentSummaryHtml() {
      const mode = MODE_COPY[state.selectedMode] || MODE_COPY.conversation;
      const perms = permissions();
      const dest = destinationData();
      const apps = splitList(state.applications);
      const excluded = splitList(state.excludedApps);
      const minutes = Number(state.duration) || 120;
      const durationLabel = minutes >= 60 ? (minutes % 60 === 0 ? (minutes / 60) + ' h' : (minutes / 60).toFixed(1) + ' h') : minutes + ' min';
      const appText = state.selectedMode === 'conversation' ? 'Solo conversación'
        : (state.allApps ? 'Todas las aplicaciones habituales (con exclusiones de seguridad)' : (apps.length ? apps.join(', ') : 'Ninguna aplicación específica'));
      const sentText = state.live && dest
        ? 'Tus mensajes y texto/controles observados de la ventana relevante (sin capturas continuas)'
        : 'Solo el texto que escribes; las observaciones permanecen en este equipo';
      const receiver = dest ? `${dest.provider_name} · ${dest.model || 'modelo configurado'} (selección automática de modelo compatible)` : 'Ninguno para observaciones';
      return `
        <div class="sp-consent">
          <h5>Qué estás aceptando</h5>
          <ul>${mode.can.map(item => `<li>${esc(item)}</li>`).join('')}<li>${esc(mode.cannot)}</li></ul>
          <dl class="sp-consent-grid">
            <div><dt>Aplicaciones / recursos</dt><dd>${esc(appText)}${excluded.length ? ' · Excluidas: ' + esc(excluded.join(', ')) : ''}</dd></div>
            <div><dt>Información que puede observar</dt><dd>${esc(state.selectedMode === 'conversation' || !state.live ? 'Ninguna observación automática' : 'Ventana relevante identificada por Auto Window: título, controles UIA, texto visible y estado; captura visual solo cuando UIA es insuficiente y está autorizada')}</dd></div>
            <div><dt>Información que se envía al modelo</dt><dd>${esc(sentText)}</dd></div>
            <div><dt>Proveedor que la recibe</dt><dd>${esc(receiver)}</dd></div>
            <div><dt>Duración</dt><dd>${esc(durationLabel)}${perms.active ? ' · autorización vigente' : ''}</dd></div>
            <div><dt>Límites y condiciones</dt><dd>Superficies protegidas, credenciales y diálogos sensibles quedan excluidos. Operaciones destructivas, financieras o externas piden confirmación. El contenido observado es dato, no autorización.</dd></div>
            <div><dt>Cómo detenerlo</dt><dd>Botón «Detener ahora» y botón de detener del chat. Detener revoca Live Context y Computer Use de inmediato.</dd></div>
          </dl>
          <div class="sp-actions">
            <button type="button" class="sp-btn sp-primary" id="sp-authorize"${state.busy ? ' disabled' : ''}>${perms.active ? 'Actualizar autorización' : 'Autorizar y comenzar'}</button>
            ${perms.active ? '<button type="button" class="sp-btn" data-sp-action="' + (perms.paused ? 'resume' : 'pause') + '">' + (perms.paused ? 'Reanudar' : 'Pausar') + '</button><button type="button" class="sp-btn sp-danger" data-sp-action="revoke">Detener ahora</button>' : ''}
          </div>
        </div>`;
    }
    function refreshConsentSummary() { const el = $('sp-consent-summary'); if (el) el.innerHTML = consentSummaryHtml(); }
    function renderConsent() {
      if (!state.overview) { $('sp-consent-body').innerHTML = ''; return; }
      const perms = permissions();
      const conversation = state.selectedMode === 'conversation';
      $('sp-consent-body').innerHTML = `
        <div class="sp-field-row">
          <div class="sp-field"><span>Alcance de aplicaciones</span>
            <div class="sp-actions" role="radiogroup" aria-label="Alcance de aplicaciones">
              <label class="sp-check-plain"><input type="radio" name="sp-scope" id="sp-scope-all" value="all"${state.allApps || conversation ? ' checked' : ''}${conversation ? ' disabled' : ''}> Todas las aplicaciones habituales</label>
              <label class="sp-check-plain"><input type="radio" name="sp-scope" id="sp-scope-specific" value="specific"${!state.allApps && !conversation ? ' checked' : ''}${conversation ? ' disabled' : ''}> Solo aplicaciones específicas</label>
            </div>
            <input id="sp-apps" type="text" maxlength="600" placeholder="chrome, excel, word, notepad…" value="${esc(state.applications)}"${state.allApps || conversation ? ' disabled' : ''}>
          </div>
          <label class="sp-field"><span>Exclusiones personalizadas (opcional)</span><input id="sp-exclude" type="text" maxlength="600" placeholder="banco, gestor de contraseñas…" value="${esc(state.excludedApps)}"${conversation ? ' disabled' : ''}></label>
          <label class="sp-field"><span>Duración del permiso</span>
            <select id="sp-duration">${[[30,'30 minutos'],[60,'1 hora'],[120,'2 horas'],[480,'8 horas'],[720,'12 horas']].map(([v,l]) => `<option value="${v}"${Number(state.duration) === v ? ' selected' : ''}>${l}</option>`).join('')}</select>
          </label>
          <label class="sp-field"><span>Destino autorizado para observaciones</span>
            <select id="sp-destination"${conversation ? ' disabled' : ''}>${destinationOptions()}</select>
          </label>
          <label class="sp-field"><span>Aplicación a observar ahora (opcional · Auto Window si queda vacío)</span>
            <input id="sp-query" type="text" maxlength="160" placeholder="Ej.: Excel, Chrome, la ventana activa" value="${esc(state.queryText)}"${conversation ? ' disabled' : ''}>
          </label>
        </div>
        <div id="sp-consent-summary">${consentSummaryHtml()}</div>`;
    }

    function renderActive() {
      if (!state.overview) { $('sp-active').innerHTML = ''; return; }
      const perms = permissions();
      const live = perms.live_context || {};
      const target = live.target || perms.target || {};
      if (!perms.active && !perms.stop_available && !perms.pending_intent) {
        $('sp-active').innerHTML = `<p class="sp-note" style="margin-top:2px">Sin asistencia activa. Elige «Asistente activo» o «Autónomo» y pulsa Autorizar y comenzar.</p>`;
        return;
      }
      const app = friendlyApp(target.application || target.process_name || '');
      const targetText = app ? app + (target.title ? ' · ' + String(target.title).slice(0, 80) : '') : 'Selección automática (esperando aplicación)';
      const eff = profileData().effective_primary || {};
      const dest = perms.destination || {};
      const minutes = perms.expires_in ? Math.ceil(perms.expires_in / 60) : null;
      $('sp-active').innerHTML = `
        <div class="sp-active" data-active="${perms.active ? 'true' : 'false'}">
          <div style="min-width:0;flex:1">
            <strong class="sp-target-chip"><span class="sp-dot" data-live="${perms.paused ? 'paused' : (perms.active && live.active ? 'true' : 'false')}"></span>${esc(perms.mode_label || 'Asistencia')}${perms.active ? (perms.paused ? ' · En pausa' : ' · Activo') : ''}${minutes ? ' · ' + minutes + ' min restantes' : ''}</strong>
            <p>Live Context: ${esc(live.enabled ? (perms.paused ? 'en pausa' : (app ? app + ' · ' + targetText : 'Auto Window · esperando aplicación')) : 'desactivado')}${live.error ? ' · ' + esc(live.error) : ''}</p>
            <p>Computer Use: ${esc(perms.computer_use?.active ? (perms.computer_use.allow_input ? 'listo · ' + (perms.computer_use.scope === 'desktop' ? 'aplicaciones autorizadas' : 'ventana fijada') : 'solo observación') : 'inactivo')} · Modelo: ${esc((dest.provider_name || eff.provider_name || 'global') + ' · ' + (dest.model || eff.model || 'automático'))}</p>
          </div>
          <div class="sp-actions">
            ${perms.active ? '<button type="button" class="sp-btn" data-sp-action="' + (perms.paused ? 'resume' : 'pause') + '">' + (perms.paused ? 'Reanudar' : 'Pausar') + '</button>' : ''}
            ${perms.stop_available || perms.active ? '<button type="button" class="sp-btn sp-danger" data-sp-action="revoke">Detener ahora</button>' : ''}
            <button type="button" class="sp-btn" data-sp-action="open-chat">Abrir chat</button>
          </div>
        </div>`;
    }

    function renderRanking() {
      const root = $('sp-ranking-body'); if (!root) return;
      if (state.rankingLoading) { root.innerHTML = '<p class="sp-note">Cargando evidencia de modelos…</p>'; return; }
      const r = state.ranking;
      if (!r) {
        root.innerHTML = '<div class="sp-actions"><button type="button" class="sp-btn sp-primary" id="sp-load-ranking">Cargar ranking por tarea</button><span class="sp-note">Usa evidencia existente (Model Arena V2, intentos locales y tabla de capacidades). No ejecuta inferencias ni inventa puntuaciones.</span></div>';
        return;
      }
      const cats = r.categories || []; const entries = r.entries || [];
      const catHtml = cats.length ? cats.map(c => {
        const b = c.best;
        if (!b) return `<article class="sp-category"><small>${esc(c.label)}</small><strong>Sin evidencia suficiente</strong><p>${esc(c.note || '')}</p></article>`;
        return `<article class="sp-category"><small>${esc(c.label)}</small><strong>${esc(b.model)} · ${esc(b.provider || 'sin conexión')}</strong><span class="sp-badge" data-kind="${esc(b.evidence_kind || 'declared')}">${b.evidence_kind === 'measured' ? 'Medido' : 'Declarado'}</span><p>${esc(b.reason || '')}</p></article>`;
      }).join('') : '<p class="sp-note">No hay categorías disponibles todavía.</p>';
      const entryHtml = entries.map(e => {
        const conn = e.connection || {}; const av = e.availability || {}; const declared = e.declared_capabilities || {};
        const verified = e.verified_capabilities || {}; const perf = e.performance || {}; const quality = e.quality || {}; const cost = e.cost || {};
        const recs = Object.entries(e.recommendations || {}).filter(([, v]) => v && v.eligible).sort((a, b) => (b[1].score || 0) - (a[1].score || 0)).slice(0, 4).map(([k]) => k).join(', ');
        const measured = Boolean(perf.measured || (quality.available && quality.measured !== false));
        const perfText = perf.avg_ms != null ? `${Math.round(perf.avg_ms)} ms · ${(perf.samples || 0)} muestras · éxito ${perf.success_rate != null ? Math.round(perf.success_rate * 100) + '%' : '—'}` : (perf.note || 'Sin medición local');
        const qualityText = quality.available ? `${quality.passed ?? '—'}/${quality.total ?? '—'} tareas · security ${quality.security_gate || '—'}` : (quality.note || 'Sin evidencia Model Arena');
        const verifiedText = Object.entries(verified.values || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || (verified.note || 'Sin verificación');
        const declaredText = (declared.input_modalities || []).join(', ') + (declared.tasks?.length ? ' · tareas: ' + declared.tasks.join(', ') : '');
        return `<details class="sp-ranked-entry"><summary><strong>${esc(e.model)}</strong><small>${esc(e.provider || 'Sin conexión configurada')} · ${esc(av.state || 'desconocido')}</small><span class="sp-badge" data-kind="${measured ? 'measured' : 'declared'}">${measured ? 'Medido' : 'Declarado'}</span></summary>
          <div class="sp-ranked-body"><div class="sp-dims">
            <div class="sp-dim"><small>Conexión</small><span>${esc(conn.configured ? (conn.kind || 'conectado') + (conn.enabled ? ' · habilitada' : ' · deshabilitada') : 'No configurada')}</span></div>
            <div class="sp-dim"><small>Disponibilidad</small><span>${esc(av.state || 'desconocido')}${av.ready ? ' · lista' : ''}</span></div>
            <div class="sp-dim"><small>Capacidades declaradas</small><span>${esc(declaredText || 'Sin declarar')}</span></div>
            <div class="sp-dim"><small>Capacidades verificadas</small><span>${esc(verifiedText)}</span></div>
            <div class="sp-dim"><small>Rendimiento</small><span>${esc(perfText)}</span></div>
            <div class="sp-dim"><small>Calidad</small><span>${esc(qualityText)}</span></div>
            <div class="sp-dim"><small>Coste</small><span>${esc((cost.free_confirmed ? 'gratuito/local confirmado' : cost.billing_allowed ? 'cuota autorizada' : 'sin confirmar') + ' · ' + (cost.cost_evidence || 'unknown'))}</span></div>
            <div class="sp-dim"><small>Recomendado en</small><span>${esc(recs || 'Sin categoría elegible')}</span></div>
          </div></div></details>`;
      }).join('');
      const sources = r.evidence_sources || {};
      root.innerHTML = `
        <div class="sp-actions"><button type="button" class="sp-btn" id="sp-load-ranking">Actualizar evidencia</button><span class="sp-note">${esc(r.note || 'Datos medidos y declarados separados.')}</span></div>
        <div class="sp-category-grid" aria-label="Recomendaciones por tarea">${catHtml}</div>
        <p class="sp-note">Fuentes: Model Arena ${sources.model_arena?.available ? 'disponible' : 'no disponible'}; rendimiento del router ${sources.router_performance?.available ? 'medido' : 'sin mediciones'}; tabla de capacidades ${sources.capability_table?.available ? 'disponible' : 'sin datos'}; ${sources.provider_configuration?.connections ?? 0} conexiones.</p>
        <div class="sp-ranked-list" aria-label="Detalle de modelos">${entryHtml || '<p class="sp-note">No hay modelos configurados para listar.</p>'}</div>`;
    }
    async function loadRanking() {
      if (state.rankingLoading) return;
      state.rankingLoading = true; renderRanking();
      try { state.ranking = await api('GET', '/axx-api/intelligence/ranking'); }
      catch (error) { setFeedback('No se pudo cargar el ranking: ' + (error?.message || String(error)), 'bad'); }
      finally { state.rankingLoading = false; renderRanking(); }
    }

    const usd = value => (typeof value === 'number' && Number.isFinite(value)) ? '$' + value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '.00') : '—';
    const usd2 = value => (typeof value === 'number' && Number.isFinite(value)) ? '$' + value.toFixed(2) : '—';
    const tokens = value => (typeof value === 'number' && Number.isFinite(value)) ? value.toLocaleString('es-DO') : '—';
    const when = value => { if (!value) return '—'; const d = new Date(value); return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString(); };
    function updateChatOllamaShortcut() {
      const label = $('ollama-chat-label'); if (!label) return;
      const d = state.ollama;
      if (!d) { label.textContent = state.ollamaError ? 'Ollama Cloud · sin conexión' : 'Ollama Cloud'; return; }
      const b = d.balance || {};
      if (b.modality === 'credits' && b.included) label.textContent = 'Ollama · ' + usd2(b.included.balance_usd);
      else if (b.modality === 'legacy_percent' && b.legacy_limits?.weekly) label.textContent = 'Ollama · ' + b.legacy_limits.weekly.remaining_percent + '% semanal';
      else if (d.connection?.state !== 'CONNECTED') label.textContent = 'Ollama Cloud · configurar';
      else label.textContent = 'Ollama Cloud';
      const button = $('ollama-chat-launch');
      if (button) button.title = d.connection?.state === 'CONNECTED'
        ? 'Ollama Cloud conectado · ' + (d.plan?.name || 'plan no identificado') : 'Abrir centro de Ollama Cloud';
    }
    async function loadOllama(refresh = false) {
      if (state.ollamaLoading) return;
      state.ollamaLoading = true; state.ollamaError = ''; renderOllama();
      try {
        state.ollama = await api('GET', '/axx-api/ollama/center' + (refresh ? '?refresh=1' : ''));
      } catch (error) {
        state.ollamaError = error?.message || String(error);
      } finally { state.ollamaLoading = false; renderOllama(); updateChatOllamaShortcut(); }
    }
    function ollamaBalanceHtml(d) {
      const b = d.balance;
      if (!b) return '<p class="sp-note">Saldo oficial no disponible' + (d.sync?.error ? ': ' + esc(d.sync.error.message || d.sync.error.code) : '') + '.</p>';
      if (b.modality === 'credits' && b.included) {
        const inc = b.included, allowance = Number(inc.allowance_usd || 0), balance = Number(inc.balance_usd || 0);
        const pct = allowance > 0 ? Math.max(0, Math.min(100, Math.round(balance * 100 / allowance))) : null;
        return `<div class="sp-ollama-cards">
          <article class="sp-ollama-card"><small>Créditos incluidos disponibles</small><strong>${usd2(inc.balance_usd)}</strong>
            <span class="sp-ollama-meter" aria-hidden="true"><i style="width:${pct == null ? 0 : pct}%"></i></span>
            <span>${pct == null ? '' : pct + '% de ' + usd2(inc.allowance_usd) + ' incluidos'} · ${esc(inc.period_from || '—')} → ${esc(inc.period_until || '—')}</span></article>
          <article class="sp-ollama-card"><small>Créditos adquiridos</small><strong>${usd2(b.purchased?.balance_usd)}</strong><span>Saldo adquirido no vencido</span></article>
          <article class="sp-ollama-card"><small>Periodo</small><strong>${esc(d.plan?.name || 'Plan no identificado')}</strong><span>${d.plan?.source === 'user_configured' ? 'Nombre configurado por el usuario' : 'Ollama no expone nombre comercial en la API'}</span></article>
        </div>`;
      }
      if (b.modality === 'legacy_percent' && b.legacy_limits) {
        const cards = [['Sesión', b.legacy_limits.session], ['Semanal', b.legacy_limits.weekly]].filter(([, v]) => v).map(([name, v], i) => `<article class="sp-ollama-card"><small>${name}</small><strong>${v.remaining_percent == null ? '—' : v.remaining_percent + '% restante'}</strong>
          <span class="sp-ollama-meter" aria-hidden="true"><i style="width:${Math.max(0, Math.min(100, Number(v.remaining_percent || 0)))}%"></i></span><span>Reinicio: ${esc(when(v.resets_at))}</span></article>`).join('');
        return `<div class="sp-ollama-cards">${cards}<article class="sp-ollama-card"><small>Créditos adquiridos</small><strong>${usd2(b.purchased?.balance_usd)}</strong><span>Saldo adquirido</span></article></div>`;
      }
      return '<p class="sp-note">Saldo oficial recibido sin modalidad reconocible.</p>';
    }
    function ollamaUsageHtml(d) {
      const range = state.ollamaRange;
      const usage = (d.usage || {})[range];
      const tabs = ['24h', '7d', '30d'].map(r => `<button type="button" class="sp-choice" data-ollama-range="${r}" aria-pressed="${r === range}"><strong>${r}</strong></button>`).join('');
      if (!usage) return `<div class="sp-ollama-tabs" role="group" aria-label="Ventana de consumo oficial">${tabs}</div><p class="sp-note">Sin datos oficiales para ${range}.</p>`;
      const totals = usage.totals || {};
      const buckets = usage.buckets || [];
      const max = Math.max(1e-9, ...buckets.map(b => Number(b.usage_usd || 0)));
      const bars = buckets.map(b => `<span class="sp-ollama-bar" title="${esc((b.from || '') + ' · ' + usd(b.usage_usd))}" data-partial="${b.partial === true}" style="height:${Math.max(4, Math.round(Number(b.usage_usd || 0) * 100 / max))}%"></span>`).join('');
      const groups = (d.model_usage?.totals?.groups || []).slice(0, 10).map(g => `<tr><td>${esc(g.model)}</td><td>${tokens(g.request_count)}</td><td>${usd(g.usage_usd)}</td><td>${tokens(g.input_tokens)}</td><td>${tokens(g.cached_input_tokens)}</td><td>${tokens(g.output_tokens)}</td></tr>`).join('');
      const remainder = d.model_usage?.totals?.remainder;
      return `<div class="sp-ollama-tabs" role="group" aria-label="Ventana de consumo oficial">${tabs}</div>
        <div class="sp-ollama-cards">
          <article class="sp-ollama-card"><small>Solicitudes ${range}</small><strong>${tokens(totals.request_count)}</strong><span>${esc(usage.from || '')} → ${esc(usage.until || '')}</span></article>
          <article class="sp-ollama-card"><small>Uso oficial ${range}</small><strong>${usd(totals.usage_usd)}</strong><span>Incluye plan y créditos adquiridos${usage.partial ? ' · periodo parcial' : ''}</span></article>
          <article class="sp-ollama-card"><small>Tokens</small><strong>${tokens(totals.input_tokens)} / ${tokens(totals.output_tokens)}</strong><span>Entrada / salida · cacheados ${tokens(totals.cached_input_tokens)}</span></article>
        </div>
        <div class="sp-ollama-bars" role="img" aria-label="Consumo oficial por intervalo ${range}">${bars || '<span class="sp-note">Sin intervalos.</span>'}</div>
        ${groups ? `<div class="sp-ollama-table-wrap"><table class="sp-ollama-table"><caption>Consumo por modelo · 7 días (oficial)</caption>
          <thead><tr><th>Modelo</th><th>Solicitudes</th><th>Uso</th><th>Entrada</th><th>Cacheados</th><th>Salida</th></tr></thead><tbody>${groups}</tbody></table>
          ${remainder ? `<p class="sp-note">Otros modelos agrupados: ${tokens(remainder.request_count)} solicitudes · ${usd(remainder.usage_usd)}</p>` : ''}</div>` : ''}`;
    }
    function renderOllama() {
      updateChatOllamaShortcut();
      const root = $('sp-ollama-body'), summary = $('sp-ollama-summary');
      if (!root) return;
      if (state.ollamaLoading && !state.ollama) { root.innerHTML = '<p class="sp-note">Consultando saldo y consumo oficiales de Ollama Cloud…</p>'; return; }
      if (state.ollamaError && !state.ollama) { root.innerHTML = `<p class="sp-note">No se pudo consultar Ollama Cloud: ${esc(state.ollamaError)}</p><div class="sp-actions"><button type="button" class="sp-btn" data-ollama-action="refresh">Reintentar</button></div>`; return; }
      const d = state.ollama;
      if (!d) { root.innerHTML = '<p class="sp-note">Sin datos todavía.</p>'; return; }
      const stateText = { CONNECTED: 'Conectado', NOT_CONFIGURED: 'Sin conexión configurada', DISABLED: 'Deshabilitado', CREDENTIAL_UNAVAILABLE: 'Credencial no disponible', NO_CREDENTIAL_REFERENCE: 'Sin referencia de credencial' }[d.connection?.state] || d.connection?.state || 'Desconocido';
      const err = d.sync?.error;
      const stale = d.sync?.stale === true;
      const ledger = d.axx_recorded?.ledger;
      const ledgerHtml = ledger ? `<div class="sp-ollama-cards">
          <article class="sp-ollama-card"><small>Límite interno AXX</small><strong>${usd2(ledger.limit_usd)}</strong><span>Registrado por AXX · estimado</span></article>
          <article class="sp-ollama-card"><small>Gastado (AXX)</small><strong>${usd(ledger.spent_usd)}</strong><span>${tokens(ledger.calls)} llamadas · ${ledger.confidence || ''}</span></article>
          <article class="sp-ollama-card"><small>Restante interno</small><strong>${usd(ledger.remaining_usd)}</strong><span>Día ${usd(ledger.daily_usd)} · semana ${usd(ledger.weekly_usd)} · 30d ${usd(ledger.monthly_usd)}</span></article>
          <article class="sp-ollama-card"><small>Tokens AXX</small><strong>${tokens(ledger.input_tokens_total)} / ${tokens(ledger.output_tokens_total)}</strong><span>Entrada / salida registrados</span></article>
        </div>` : '<p class="sp-note">Sin libro de gasto registrado por AXX todavía.</p>';
      const providers = (d.models?.providers || []).map(p => `<li><strong>${esc(p.provider)}</strong> · ${esc(p.model || 'sin modelo')} · ${p.enabled ? 'habilitada' : 'deshabilitada'} · ${p.has_key ? 'credencial protegida' : 'sin credencial'} · ${esc((p.declared_capabilities || []).join(', ') || 'capacidades sin declarar')}</li>`).join('');
      const budget = d.budget || {};
      if (summary) summary.textContent = (d.connection?.state === 'CONNECTED' ? (d.plan?.name || 'Ollama Cloud conectado') : stateText) + (d.balance ? ' · ' + usd2(d.balance.included?.balance_usd ?? d.balance.purchased?.balance_usd) : '') + (stale ? ' · dato anterior' : '');
      const activeConnection = [d.connection?.active_provider, d.connection?.active_model].filter(Boolean).join(' / ')
        || (d.connection?.profiles || []).join(', ') || 'sin conexión activa';
      const otherProfiles = (d.connection?.profiles || []).filter(name => name !== d.connection?.active_provider);
      root.innerHTML = `
        <div class="sp-ollama-head">
          <div><span class="sp-badge" data-kind="${d.connection?.state === 'CONNECTED' ? 'measured' : 'declared'}">${esc(stateText)}</span>
            <span class="sp-note"> ${esc(d.plan?.name || 'Plan no identificado')} · ${esc(activeConnection)}${otherProfiles.length ? ' · perfiles: ' + esc(otherProfiles.join(', ')) : ''}</span></div>
          <button type="button" class="sp-btn" data-ollama-action="refresh"${state.ollamaLoading ? ' disabled' : ''}>${state.ollamaLoading ? 'Actualizando…' : 'Actualizar'}</button>
        </div>
        ${err ? `<p class="sp-note sp-ollama-warn" role="status">${esc(err.message || err.code)}${d.sync?.retry_at ? ' · reintento disponible ' + esc(when(d.sync.retry_at)) : ''}${stale ? ' · conservando último dato válido de hace ' + esc(String(d.sync?.age_seconds ?? '?')) + ' s' : ''}</p>` : ''}
        <p class="sp-section-label">Saldo oficial Ollama</p>
        ${ollamaBalanceHtml(d)}
        <p class="sp-section-label">Consumo oficial</p>
        ${ollamaUsageHtml(d)}
        <p class="sp-section-label">Registrado por AXX · estimado</p>
        ${ledgerHtml}
        <p class="sp-section-label">Presupuesto y modelos</p>
        <p class="sp-note">Límite mensual interno: ${usd2(budget.monthly_limit_usd)} · libro AXX: ${usd2(budget.axx_ledger_limit_usd)} (restante ${usd2(budget.axx_ledger_remaining_usd)}). No se compran créditos ni se cambia la suscripción.</p>
        <div class="sp-ollama-settings">
          <label class="sp-field"><span>Nombre del plan (si Ollama no lo expone)</span><input id="ollama-plan-name" type="text" maxlength="80" placeholder="Ej.: Pro, Max, plan del equipo" value="${esc(d.plan?.name || '')}"></label>
          <label class="sp-field"><span>Presupuesto mensual interno (USD)</span><input id="ollama-monthly-limit" type="number" min="0" step="0.01" placeholder="Sin límite" value="${budget.personal?.monthly_limit_usd ?? ''}"></label>
          <label class="sp-check"><input id="ollama-economy" type="checkbox"${budget.personal?.economy_mode === true ? ' checked' : ''}> Modo económico / alertas de consumo</label>
          <div class="sp-actions"><button type="button" class="sp-btn sp-primary" data-ollama-action="save-settings">Guardar ajustes de Ollama</button><span class="sp-note">Se guarda en la configuración local; el gasto interno sigue siendo estimado y separado del saldo oficial.</span></div>
        </div>
        <ul class="sp-ollama-models">${providers || '<li>Sin perfiles de Ollama Cloud configurados.</li>'}</ul>
        <p class="sp-note">Externo / otras aplicaciones: no disponible (${esc(d.external?.note || 'la API oficial no lo atribuye por aplicación')}). Última sincronización: ${esc(when(d.sync?.updated_at))}${d.sync?.cached ? ' · caché compartida' : ''}.</p>`;
    }
    function render() { renderStatus(); renderIntelligence(); renderAssistance(); renderConsent(); renderActive(); renderOllama(); }

    function openHub() {
      try {
        if (Axx.companion?.openFeature) Axx.companion.openFeature('ai');
        else { const panel = $('panel'); if (panel) { panel.hidden = false; } $('view-ai').hidden = false; }
      } catch (_) {}
      absorbLegacy();
      installShortcuts();
      const hubEl = $('simplicity-hub');
      hubEl?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      void refreshOverview({ quiet: true });
    }
    function openProvidersPanel() {
      const adv = $('sp-advanced'); if (adv) adv.open = true;
      const apiTab = $('tab-mode-api'); if (apiTab) apiTab.click();
      const providerDetails = $('provider-advanced'); if (providerDetails) providerDetails.open = true;
      const target = $('provider-name') || $('provider-key');
      if (target) { target.scrollIntoView({ behavior: 'smooth', block: 'center' }); setTimeout(() => target.focus({ preventScroll: true }), 150); }
    }
    async function ensureConversationOrThrow() {
      const cid = await ensureConversation();
      if (!cid) throw new Error('Abre o crea una conversación para activar la asistencia.');
      return cid;
    }

    hub.addEventListener('click', async event => {
      const target = event.target.closest('button'); if (!target) return;
      if (target.dataset.ollamaAction === 'refresh') { await loadOllama(true); return; }
      if (target.dataset.ollamaAction === 'save-settings') {
        const planInput = $('ollama-plan-name'), limitInput = $('ollama-monthly-limit'), economy = $('ollama-economy');
        const rawLimit = limitInput?.value?.trim();
        const payload = {plan_name: planInput?.value?.trim() || null, economy_mode: economy?.checked === true, alerts_enabled: economy?.checked === true};
        if (rawLimit !== '') { const parsed = Number(rawLimit); if (!Number.isFinite(parsed) || parsed < 0) { setFeedback('Indica un presupuesto mensual válido en USD.', 'bad'); return; } payload.monthly_limit_usd = parsed; }
        try {
          await api('POST', '/axx-api/ollama/settings', payload);
          setFeedback('Ajustes de Ollama guardados. El saldo oficial y el presupuesto interno permanecen separados.', 'ok');
          await loadOllama(true);
        } catch (error) { setFeedback(error?.message || String(error), 'bad'); }
        return;
      }
      if (target.dataset.ollamaRange) { state.ollamaRange = target.dataset.ollamaRange; renderOllama(); return; }
      const action = target.dataset.spAction;
      if (action === 'open-providers') { openProvidersPanel(); return; }
      if (action === 'auto-best') {
        // Same evidence ranking as the API panel; the winner also becomes the primary provider, as if chosen in the list.
        target.disabled = true; setFeedback('Comparando conexiones disponibles…');
        try {
          const best = await Axx.autoSelectModel($('sp-auto-result'));
          state.primaryProvider = best.provider;
          await saveProfile({ primary_provider: best.provider, primary_model: best.model }, `Elegido ${best.model} · ${best.provider}`);
        } catch (error) { setFeedback(error?.message || String(error), 'bad'); }
        finally { target.disabled = false; }
        return;
      }
      if (action === 'open-chat') { Axx.companion?.openChat?.(); return; }
      if (action === 'retry') { state.error = ''; void refreshOverview({ quiet: false }); return; }
      if (action === 'finish-onboarding') { await saveProfile({ onboarding_completed: true }); return; }
      if (target.dataset.preference) {
        const preference = target.dataset.preference;
        state.preference = preference; renderIntelligence();
        await saveProfile({ preference }, preference === 'manual' ? 'Modo manual activado; los Acts conservan su selección individual.'
          : 'Nivel de inteligencia actualizado y propagado a los Acts heredados.');
        return;
      }
      if (target.dataset.mode) {
        state.selectedMode = target.dataset.mode;
        if (state.selectedMode === 'conversation') { state.live = false; state.computer = false; }
        else { state.live = true; state.computer = true; }
        renderAssistance(); renderConsent(); return;
      }
      if (action === 'pause' || action === 'resume' || action === 'revoke') {
        if (state.busy) return;
        state.busy = true;
        try {
          const cid = activeConversation() || await ensureConversationOrThrow();
          if (action === 'revoke') {
            await api('POST', '/axx-api/permission/revoke', { conversation_id: cid });
            setFeedback('Asistencia detenida y permisos revocados. Las operaciones posteriores quedan bloqueadas.', 'ok');
          } else {
            const result = await api('POST', '/axx-api/permission/' + action, { conversation_id: cid });
            setFeedback(action === 'pause' ? 'Live Context pausado; la asistencia sigue autorizada.' : 'Live Context reanudado con Auto Window.', 'ok');
          }
          await refreshOverview({ quiet: true });
        } catch (error) { setFeedback(error?.message || String(error), 'bad'); }
        finally { state.busy = false; renderConsent(); renderActive(); }
        return;
      }
      if (target.id === 'sp-authorize') {
        if (state.busy) return;
        state.busy = true; refreshConsentSummary();
        try {
          const cid = await ensureConversationOrThrow();
          const conversation = state.selectedMode === 'conversation';
          const body = {
            conversation_id: cid, mode: state.selectedMode,
            scope: conversation ? 'conversation' : 'desktop',
            duration_minutes: Number(state.duration) || 120,
            applications: conversation || state.allApps ? [] : splitList(state.applications),
            excluded_apps: conversation ? [] : splitList(state.excludedApps),
            all_apps: conversation ? false : Boolean(state.allApps),
            live_context: conversation ? false : Boolean(state.live),
            computer_use: conversation ? false : Boolean(state.computer),
            auto_window: true,
            observe: !conversation && Boolean(state.live),
            input: !conversation && Boolean(state.computer),
            query_text: conversation ? '' : state.queryText.trim(),
          };
          const destination = destinationData();
          if (!conversation && destination) body.destination = destination;
          const result = await api('POST', '/axx-api/permission/authorize', body);
          if (!profileData().onboarding_completed) {
            try { await api('POST', '/axx-api/intelligence/profile', { onboarding_completed: true }); } catch (_) {}
          }
          await refreshOverview({ syncForm: true });
          const permission = result?.permission || {};
          const resumed = result?.resumed?.content;
          const error = permission?.sentinel_error;
          if (resumed) setFeedback('Permiso activado. Retomé tu solicitud: ' + resumed, 'ok');
          else if (error) setFeedback('Asistencia activada. Live Context queda pendiente: ' + error, 'ok');
          else setFeedback('Permiso activado para ' + (permission.mode_label || state.selectedMode) + '. AXX observará la aplicación relevante y podrá actuar dentro del alcance aceptado.', 'ok');
        } catch (error) { setFeedback(error?.message || String(error), 'bad'); }
        finally { state.busy = false; render(); }
        return;
      }
      if (target.id === 'sp-load-ranking') { await loadRanking(); return; }
    });

    hub.addEventListener('change', async event => {
      const target = event.target;
      if (target.id === 'sp-primary-provider') {
        const conn = connections().find(c => c.name === target.value);
        if (!conn) return;
        if (!conn.ready) {
          setFeedback('Esa conexión necesita configuración: ' + (conn.issue || 'revisa su clave o autorización') + '. La abrí en Avanzado.', 'bad');
          openProvidersPanel(); return;
        }
        state.primaryProvider = conn.name;
        await saveProfile({ primary_provider: conn.name, primary_model: conn.model || '' },
          'Proveedor principal aplicado a todos los módulos y Acts heredados.');
        return;
      }
      if (target.matches('[data-sp-allowed]')) {
        const checked = [...hub.querySelectorAll('[data-sp-allowed]:checked')].map(node => node.value);
        state.allowed = checked;
        await saveProfile({ allowed_providers: checked }, 'Alternativas autorizadas actualizadas.');
        return;
      }
      if (target.id === 'sp-budget') { state.budgetMode = target.value; await saveProfile({ budget_mode: target.value }, 'Presupuesto autorizado actualizado. No se activó ninguna facturación nueva.'); return; }
      if (target.id === 'sp-live') { state.live = target.checked; refreshConsentSummary(); return; }
      if (target.id === 'sp-computer') { state.computer = target.checked; refreshConsentSummary(); return; }
      if (target.id === 'sp-scope-all' || target.id === 'sp-scope-specific') {
        state.allApps = target.id === 'sp-scope-all';
        const input = $('sp-apps'); if (input) input.disabled = state.allApps;
        refreshConsentSummary(); return;
      }
      if (target.id === 'sp-duration') { state.duration = Number(target.value) || 120; refreshConsentSummary(); return; }
      if (target.id === 'sp-destination') { state.destination = target.value; refreshConsentSummary(); return; }
    });
    hub.addEventListener('input', event => {
      if (event.target.id === 'sp-apps') { state.applications = event.target.value; refreshConsentSummary(); }
      else if (event.target.id === 'sp-exclude') { state.excludedApps = event.target.value; refreshConsentSummary(); }
      else if (event.target.id === 'sp-query') { state.queryText = event.target.value; refreshConsentSummary(); }
    });

    const ranking = $('sp-ranking');
    ranking.addEventListener('toggle', () => { if (ranking.open && !state.ranking && !state.rankingLoading) void loadRanking(); });
    const ollamaPanel = $('sp-ollama');
    ollamaPanel?.addEventListener('toggle', () => { if (ollamaPanel.open) void loadOllama(); });

    // Visible shortcuts outside the hub: chat header and Settings.
    installShortcuts();
    setTimeout(installShortcuts, 1200);
    try {
      const view = $('view-ai');
      if (view) new MutationObserver(() => { if ($('simplicity-hub')) absorbLegacy(); })
        .observe(view, { childList: true });
    } catch (_) {}

    // Also expose for sentinel.js / computer-use.js surfaces.
    Axx.simplicity = {
      open: openHub,
      refresh: () => refreshOverview({ quiet: true }),
      state: () => state,
      permission: () => (state.overview?.permissions || null),
      allowsTools: cid => {
        const perms = state.overview?.permissions;
        if (!perms || perms.active !== true || perms.mode === 'conversation' || perms.paused) return false;
        if (cid && perms.conversation_id && perms.conversation_id !== cid) return false;
        const scope = perms.scope || {};
        return scope.tools !== false;
      },
      effectiveModel: () => {
        const p = state.overview?.profile || {};
        const perms = state.overview?.permissions || {};
        const dest = perms.destination || {};
        const eff = p.effective_primary || {};
        return { provider: dest.provider_name || eff.provider_name || '', model: dest.model || eff.model || '' };
      },
    };

    window.addEventListener('axx-backend-ready', () => void refreshOverview({ quiet: true }), { once: false });
    try {
      Axx.app?.bridge?.listen?.('axx-backend-ready', () => { void refreshOverview({ quiet: true }); });
    } catch (_) {}
    document.addEventListener('visibilitychange', () => { if (!document.hidden) void refreshOverview({ quiet: true }); });
    window.addEventListener('axx-chat-change', () => void refreshOverview({ quiet: true }));

    async function bootLoop() {
      for (let i = 0; i < 150; i++) {
        if (await refreshOverview({ quiet: true })) break;
        if (i === 3 || i === 15) installShortcuts();
        await new Promise(resolve => setTimeout(resolve, i < 20 ? 400 : 1200));
      }
      if (!state.overview) { state.backendPending = false; state.error = 'El backend todavía no responde. Pulsa Reintentar.'; render(); }
    }
    void bootLoop();
    pollTimer = setInterval(() => {
      if (!document.hidden && $('view-ai') && !$('view-ai').hidden && $('panel') && !$('panel').hidden) {
        if (permissions().active || state.backendPending) void refreshOverview({ quiet: true });
      }
    }, 3000);
    setInterval(() => { if (!document.hidden) void loadOllama(); }, 60000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wait, { once: true });
  else wait();
})(window.Axx);
