/* PROJECT SIMPLICITY — one place to connect, choose intelligence level, choose
   assistance level and accept a grouped scope. It builds on AXX's existing
   providers, AgentRegistry, Guardian/Computer Use/Sentinel and Model Router. */
(function (Axx) {
  'use strict';
  if (!Axx) return;

  const $ = id => document.getElementById(id);
  const esc = value => String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  // Natural summary for tool receipts: technical details stay in the command card.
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
  const wait = () => {
    if (!Axx.backendRequest || !$('view-ai') || !Axx.companion) return setTimeout(wait, 80);
    init();
  };

  const MODE_COPY = {
    conversation: {
      label: 'Conversación',
      short: 'Conversa y genera contenido',
      detail: 'Permite funciones conversacionales y generación de contenido. No concede control del escritorio.',
      can: ['Conversar, resumir y redactar', 'Generar contenido y analizar texto', 'Consultar comandos de lectura'],
      cannot: 'No observa ni controla aplicaciones.',
    },
    assistant: {
      label: 'Asistente activo',
      short: 'Observa y actúa con permiso',
      detail: 'Permite las capacidades rutinarias autorizadas dentro del alcance que aceptes.',
      can: ['Observar aplicaciones e identificar ventanas', 'Abrir y cerrar aplicaciones normalmente y cambiar ventanas',
        'Usar mouse, teclado y multimedia dentro del alcance', 'Buscar y organizar recursos autorizados',
        'Usar Magic Pen y herramientas compatibles'],
      cannot: 'No delega en Acts ni ejecuta rutinas en segundo plano.',
    },
    autonomous: {
      label: 'Autónomo',
      short: 'Acts, Spaces y trabajo continuo',
      detail: 'Incluye lo anterior y permite trabajo delegado y persistente según el alcance autorizado.',
      can: ['Todo lo incluido en Asistente activo', 'Delegar en Acts y equipos', 'Usar Spaces, handoffs y misiones prolongadas',
        'Rutinas, automatizaciones, trabajo en segundo plano y recuperación'],
      cannot: 'Las operaciones sensibles, destructivas, financieras o externas siguen requiriendo confirmación.',
    },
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
    if (desc) desc.textContent = 'Conecta una vez, elige cómo quieres que AXX piense y te ayude. Las conexiones y modelos técnicos siguen disponibles en Avanzado.';

    const hub = document.createElement('section');
    hub.id = 'simplicity-hub';
    hub.setAttribute('aria-label', 'Inteligencia y asistencia');
    hub.innerHTML = `
      <section class="sp-glass sp-hero">
        <div>
          <p class="sp-eyebrow">Una sola configuración · todos los módulos</p>
          <h3 class="sp-title">Inteligencia y asistencia</h3>
          <p class="sp-sub">La misma conexión y el mismo criterio se aplican al chat, ATLAS, SYNDICATE, los doce Acts, Magic Pen, Computer Use, Spaces, Code Studio, Nexus, Dive y rutinas. No necesitas configurar cada especialista por separado.</p>
        </div>
        <div id="sp-status-grid" class="sp-status-grid" aria-live="polite">
          <div class="sp-status"><small>Inteligencia</small><strong class="sp-skeleton">&nbsp;</strong></div>
          <div class="sp-status"><small>Asistencia</small><strong class="sp-skeleton">&nbsp;</strong></div>
          <div class="sp-status"><small>Acts preparados</small><strong class="sp-skeleton">&nbsp;</strong></div>
        </div>
        <div id="sp-alert"></div>
      </section>
      <section class="sp-glass sp-steps">
        <div class="sp-step" id="sp-step-provider">
          <div class="sp-step-head"><span class="sp-step-num">1</span><div><h4>Proveedor principal</h4><p>Una conexión autorizada alimenta todos los módulos.</p></div></div>
          <div id="sp-provider-body"></div>
        </div>
        <div class="sp-step" id="sp-step-intelligence">
          <div class="sp-step-head"><span class="sp-step-num">2</span><div><h4>Nivel de inteligencia</h4><p>Elige rendimiento; AXX selecciona modelos compatibles dentro de lo autorizado.</p></div></div>
          <div id="sp-intelligence-body"></div>
        </div>
        <div class="sp-step" id="sp-step-assistance">
          <div class="sp-step-head"><span class="sp-step-num">3</span><div><h4>Nivel de asistencia</h4><p>Una decisión clara sustituye permisos repetidos por subsistema.</p></div></div>
          <div id="sp-assistance-body"></div>
        </div>
        <div class="sp-step" id="sp-step-consent">
          <div class="sp-step-head"><span class="sp-step-num">4</span><div><h4>Alcance y autorización</h4><p>Revisa qué puede hacer, con qué recursos, qué se envía y cómo detenerlo.</p></div></div>
          <div id="sp-consent-body"></div>
        </div>
        <div id="sp-active"></div>
        <p id="sp-feedback" class="sp-feedback" role="status" aria-live="polite"></p>
      </section>
      <details class="sp-glass sp-ranking" id="sp-ranking">
        <summary><strong>Ranking de modelos por tarea</strong><small id="sp-ranking-summary">Conexión · disponibilidad · capacidades · rendimiento · calidad · coste</small></summary>
        <div class="sp-ranking-body" id="sp-ranking-body">
          <p class="sp-note">Abre esta sección para cargar las recomendaciones por tarea con evidencia medida y declarada separadas. No ejecuta inferencias.</p>
        </div>
      </details>`;
    view.prepend(hub);

    // Preserve the existing technical connection UI, collapsed under Avanzado.
    const advanced = document.createElement('details');
    advanced.className = 'sp-glass sp-advanced-panel';
    advanced.id = 'sp-advanced';
    advanced.innerHTML = '<summary>Avanzado · conexiones guardadas, catálogos y permisos técnicos</summary><div class="sp-advanced-body"></div>';
    const advBody = advanced.querySelector('.sp-advanced-body');
    const legacy = [...view.children].filter(node => node !== hub && node !== advanced && node !== desc);
    legacy.forEach(node => advBody.append(node));
    view.append(advanced);

    const state = {
      overview: null, ranking: null, rankingLoading: false, busy: false,
      preference: 'balanced', selectedMode: 'conversation', selectedProvider: '',
      selectedModel: '', allowed: [], budgetMode: 'authorized', duration: 120,
      applications: '', destination: '', loaded: false,
    };
    let feedbackTimer = null;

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

    function profileData() { return state.overview?.profile || {}; }
    function permissions() { return state.overview?.permissions || { mode: 'conversation', mode_label: 'Conversación', active: false }; }
    function connections() {
      const all = (profileData().connections || []).filter(c => c && c.name);
      const clear = all.filter(c => !(c.kind === 'freellmapi' && /^(Candidate |Axx anonymous )/i.test(c.name)));
      return clear.length ? clear : all;
    }
    function readyConnections() { return connections().filter(c => c.ready); }

    function syncFromOverview() {
      const p = profileData();
      state.preference = p.preference || 'balanced';
      state.selectedProvider = p.primary_provider || '';
      state.selectedModel = p.primary_model || '';
      state.allowed = Array.isArray(p.allowed_providers) ? [...p.allowed_providers] : [];
      state.budgetMode = p.budget_mode || 'authorized';
      const perms = permissions();
      if (perms.mode && MODE_COPY[perms.mode]) state.selectedMode = perms.mode;
      if (!state.destination) {
        const eff = p.effective_primary || {};
        state.destination = eff.provider_name ? eff.provider_name + '|' + (eff.model || '') : '';
      }
      state.loaded = true;
    }

    async function refreshOverview(updateState = true) {
      const cid = activeConversation();
      const overview = await api('GET', '/axx-api/intelligence/overview' + (cid ? '?conversation_id=' + encodeURIComponent(cid) : ''));
      state.overview = overview;
      if (updateState) syncFromOverview();
      render();
    }

    async function saveProfile(patch, successText) {
      if (state.busy) return;
      state.busy = true;
      try {
        const result = await api('POST', '/axx-api/intelligence/profile', patch);
        if (state.overview) {
          state.overview.profile = result;
          const eff = result.effective_primary || {};
          const connection = connections().find(c => c.name === result.primary_provider);
          state.primaryModel = result.primary_model || connection?.model || '';
          state.destination = eff.provider_name ? eff.provider_name + '|' + (eff.model || '') : '';
          await refreshOverview(false);
          syncFromSelection();
          render();
        }
        if (successText) setFeedback(successText, 'ok');
      } catch (error) {
        setFeedback(error?.message || String(error), 'bad');
      } finally { state.busy = false; }
    }
    function syncFromSelection() {
      const p = profileData();
      state.preference = p.preference || state.preference;
      state.selectedProvider = p.primary_provider || state.selectedProvider;
      state.selectedModel = p.primary_model || state.selectedModel;
      state.allowed = Array.isArray(p.allowed_providers) ? [...p.allowed_providers] : state.allowed;
      state.budgetMode = p.budget_mode || state.budgetMode;
    }

    function destinationOptions() {
      const p = profileData();
      const options = ['<option value="">Solo en este equipo (sin enviar observaciones al modelo)</option>'];
      for (const c of readyConnections()) {
        const value = c.name + '|' + (c.model || '');
        const label = c.name + ' · ' + (c.model || 'modelo') + (c.kind ? ' (' + c.kind + ')' : '');
        const selected = state.destination === value || (!state.destination && p.effective_primary?.provider_name === c.name) ? ' selected' : '';
        options.push('<option value="' + esc(value) + '"' + selected + '>' + esc(label) + '</option>');
      }
      if (state.destination && !options.some(html => html.includes('value="' + esc(state.destination) + '"'))) {
        const [name, model] = state.destination.split('|');
        options.push('<option value="' + esc(state.destination) + '" selected>' + esc(name + ' · ' + (model || '')) + '</option>');
      }
      return options.join('');
    }
    function destinationData() {
      if (!state.destination) return null;
      const [provider_name, model] = state.destination.split('|');
      if (!provider_name) return null;
      return { provider_name, model: model || '', allow_sensitive: false };
    }

    function renderStatus() {
      const o = state.overview; if (!o) return;
      const p = profileData(); const eff = p.effective_primary || {};
      const perms = permissions();
      const grid = $('sp-status-grid');
      const intelligenceText = o.connected ? `${eff.provider_name || 'Principal'} · ${eff.model || ''}` : 'Sin proveedor listo';
      const assistanceText = perms.active ? `${perms.mode_label || 'Asistente'} · activo` : (perms.mode_label || 'Conversación');
      const acts = o.acts || { enabled: 0, total: 0 };
      grid.innerHTML = `
        <div class="sp-status" data-state="${o.connected ? 'ok' : 'bad'}"><small>Inteligencia</small><strong>${esc(intelligenceText)}</strong></div>
        <div class="sp-status" data-state="${perms.active ? 'ok' : 'warn'}"><small>Asistencia</small><strong>${esc(assistanceText)}</strong></div>
        <div class="sp-status" data-state="${acts.total && acts.enabled === acts.total ? 'ok' : 'warn'}"><small>Acts preparados</small><strong>${esc((acts.enabled ?? 0) + '/' + (acts.total ?? 0))}</strong></div>`;
      const alert = $('sp-alert');
      const diagnostics = (o.diagnostics || []).filter(d => d && d.code === 'NO_PROVIDER_AVAILABLE');
      if (!o.connected) {
        const issues = diagnostics[0]?.connections || connections().filter(c => c.issue).slice(0, 3);
        alert.innerHTML = `<div class="sp-alert"><div><strong>Falta una conexión lista</strong><span>${esc(issues.length ? issues.map(c => c.name + ': ' + (c.issue || 'pendiente')).join(' · ') : 'Conecta o reconecta un proveedor para activar la inteligencia y los doce Acts.')}</span></div><button type="button" class="sp-btn sp-primary" data-sp-action="open-providers">Reconectar proveedor</button></div>`;
      } else if (o.onboarding_needed) {
        const step = perms.active ? 5 : 4;
        alert.innerHTML = `<div class="sp-alert"><div><strong>Configuración rápida · paso ${step} de 5</strong><span>1 Proveedor ✓ · 2 Inteligencia ✓ · 3 Asistencia · 4 Aceptar alcance · 5 Empezar. Sigue los pasos de abajo; no perderás tus preferencias.</span></div><button type="button" class="sp-btn" data-sp-action="finish-onboarding">Omitir guía</button></div>`;
      } else { alert.innerHTML = ''; }
    }

    function renderProvider() {
      const p = profileData();
      const conns = connections();
      const current = conns.find(c => c.name === state.selectedProvider) || readyConnections()[0] || null;
      const options = ['<option value="">Selecciona una conexión</option>', ...conns.map(c =>
        `<option value="${esc(c.name)}"${c.name === state.selectedProvider ? ' selected' : ''}>${esc(c.name)} · ${esc(c.model || '')}${c.ready ? '' : ' · ' + esc(c.issue || 'pendiente')}</option>`)].join('');
      const chips = conns.slice(0, 8).map(c => `<span class="sp-check" title="${esc(c.issue || (c.ready ? 'Lista' : 'Pendiente'))}"><span class="${c.ready ? '' : 'sp-issue'}" aria-hidden="true">${c.ready ? '●' : '○'}</span>${esc(c.name)}</span>`).join('');
      const body = $('sp-provider-body');
      body.innerHTML = `
        <div class="sp-field-row">
          <label class="sp-field"><span>Conexión principal</span><select id="sp-primary-provider">${options}</select></label>
          <div class="sp-field"><span>Estado</span>
            <div class="sp-actions">
              <span class="sp-badge" data-kind="${current?.ready ? 'measured' : 'declared'}">${esc(current ? (current.ready ? 'Lista para usar' : (current.issue || 'Requiere configuración')) : 'Sin conexión')}</span>
              <button type="button" class="sp-btn" data-sp-action="open-providers">Configurar / reconectar</button>
            </div>
          </div>
        </div>
        <div class="sp-checks" aria-label="Conexiones detectadas">${chips || '<span class="sp-note">Aún no hay conexiones guardadas. Usa «Configurar / reconectar» para añadir Ollama Cloud u otro proveedor.</span>'}</div>
        <p class="sp-note">Los secretos siguen en Secure Vault (DPAPI). Una conexión habilitada se reutiliza en todos los módulos; no se copian claves ni se activa facturación automáticamente. AX Connect conserva su reserva del 30 %.</p>`;
    }

    function renderIntelligence() {
      const p = profileData();
      const labels = p.preferences || [
        { id: 'fast', label: 'Rápido' }, { id: 'balanced', label: 'Equilibrado' },
        { id: 'max', label: 'Máxima inteligencia' }, { id: 'manual', label: 'Manual' }];
      const descriptions = {
        fast: 'Prioriza respuesta rápida y rutas locales o ligeras.',
        balanced: 'Equilibra calidad, velocidad y especialidad por tarea.',
        max: 'Prioriza los modelos más capaces disponibles en tus conexiones autorizadas.',
        manual: 'Conservas la selección exacta por Act en Avanzado.',
      };
      const ready = readyConnections();
      const allowedChecked = state.allowed.length ? new Set(state.allowed) : new Set(ready.map(c => c.name));
      const allowedHtml = ready.map(c => `<label class="sp-check"><input type="checkbox" data-sp-allowed value="${esc(c.name)}"${allowedChecked.has(c.name) ? ' checked' : ''}><span>${esc(c.name)} · ${esc(c.model || '')}</span></label>`).join('')
        || '<span class="sp-note">Conecta un proveedor para elegir alternativas autorizadas.</span>';
      $('sp-intelligence-body').innerHTML = `
        <div class="sp-segment" role="radiogroup" aria-label="Nivel de inteligencia">
          ${labels.map(item => `<button type="button" class="sp-choice" role="radio" aria-checked="${state.preference === item.id}" data-preference="${esc(item.id)}"><strong>${esc(item.label)}</strong><small>${esc(descriptions[item.id] || '')}</small></button>`).join('')}
        </div>
        <div class="sp-field-row">
          <div class="sp-field"><span>Proveedores alternativos permitidos para fallback</span><div class="sp-checks">${allowedHtml}</div></div>
          <label class="sp-field"><span>Presupuesto autorizado</span>
            <select id="sp-budget">
              <option value="free_only"${state.budgetMode === 'free_only' ? ' selected' : ''}>Solo rutas gratuitas o locales</option>
              <option value="authorized"${state.budgetMode === 'authorized' ? ' selected' : ''}>También conexiones con cuota ya autorizadas</option>
            </select>
          </label>
        </div>
        <p class="sp-note">Si una conexión o modelo falla, AXX probará solo alternativas habilitadas y ya autorizadas, con diagnóstico específico (credencial, cuota, cooldown, capacidad, privacidad o presupuesto). Nunca compra créditos ni activa facturación.</p>`;
    }

    function renderAssistance() {
      $('sp-assistance-body').innerHTML = `
        <div class="sp-segment" style="grid-template-columns:repeat(3,minmax(0,1fr))" role="radiogroup" aria-label="Nivel de asistencia">
          ${Object.entries(MODE_COPY).map(([id, item]) => `<button type="button" class="sp-choice" role="radio" aria-checked="${state.selectedMode === id}" data-mode="${id}"><strong>${esc(item.label)}</strong><small>${esc(item.detail)}</small></button>`).join('')}
        </div>`;
    }

    function consentSummaryHtml() {
      const mode = MODE_COPY[state.selectedMode] || MODE_COPY.conversation;
      const perms = permissions();
      const destination = destinationData();
      const apps = state.applications.split(/[,\n]/).map(s => s.trim()).filter(Boolean);
      const minutes = Number(state.duration) || 120;
      const durationLabel = minutes >= 60 ? (minutes % 60 === 0 ? (minutes / 60) + ' h' : (minutes / 60).toFixed(1) + ' h') : minutes + ' min';
      return `
        <div class="sp-consent">
          <h5>Qué estás aceptando</h5>
          <ul>${mode.can.map(item => `<li>${esc(item)}</li>`).join('')}<li>${esc(mode.cannot)}</li></ul>
          <dl class="sp-consent-grid">
            <div><dt>Aplicaciones / recursos</dt><dd>${esc(apps.length ? apps.join(', ') : (state.selectedMode === 'conversation' ? 'Solo conversación' : 'Escritorio completo autorizado; puedes limitar aplicaciones arriba'))}</dd></div>
            <div><dt>Información que puede observar</dt><dd>${esc(state.selectedMode === 'conversation' ? 'Ninguna observación de escritorio' : 'Ventanas y aplicaciones dentro del alcance; metadatos y contenido accesible autorizado')}</dd></div>
            <div><dt>Información que se envía al modelo</dt><dd>${esc(destination ? 'Tus mensajes y, si usas Live Context, observaciones autorizadas del alcance' : 'Solo el texto que escribes; las observaciones permanecen en este equipo')}</dd></div>
            <div><dt>Proveedor que la recibe</dt><dd>${esc(destination ? destination.provider_name + ' · ' + (destination.model || 'modelo configurado') : 'Ninguno para observaciones; el chat usa tu conexión principal')}</dd></div>
            <div><dt>Duración</dt><dd>${esc(durationLabel)}${perms.active ? ' · hay una autorización previa vigente hasta ' + esc(new Date(perms.expires_at * 1000).toLocaleTimeString('es', {hour:'2-digit',minute:'2-digit'})) : ''}</dd></div>
            <div><dt>Límites y condiciones</dt><dd>Operaciones sensibles, destructivas, financieras o externas piden confirmación. No se concede acceso ilimitado permanente en esta conversación.</dd></div>
            <div><dt>Cómo detenerlo</dt><dd>Botón «Detener ahora» debajo y botón de detener del chat. La revocación invalida las operaciones posteriores.</dd></div>
          </dl>
          <div class="sp-actions">
            <button type="button" class="sp-btn sp-primary" id="sp-authorize"${state.busy ? ' disabled' : ''}>Aceptar y activar ${esc(mode.label.toLowerCase())}</button>
            ${perms.stop_available || perms.active ? '<button type="button" class="sp-btn sp-danger" data-sp-action="revoke">Detener ahora</button>' : ''}
          </div>
        </div>`;
    }
    function refreshConsentSummary() {
      const target = $('sp-consent-summary');
      if (target) target.innerHTML = consentSummaryHtml();
    }
    function renderConsent() {
      const perms = permissions();
      $('sp-consent-body').innerHTML = `
        <div class="sp-field-row">
          <label class="sp-field"><span>Aplicaciones o recursos permitidos (opcional, separados por coma)</span>
            <input id="sp-apps" type="text" maxlength="600" placeholder="chrome, spotify, Documentos" value="${esc(state.applications)}"${state.selectedMode === 'conversation' ? ' disabled' : ''}>
          </label>
          <label class="sp-field"><span>Duración del permiso</span>
            <select id="sp-duration">
              ${[[30,'30 minutos'],[60,'1 hora'],[120,'2 horas'],[480,'8 horas'],[720,'12 horas']].map(([v,l]) => `<option value="${v}"${Number(state.duration) === v ? ' selected' : ''}>${l}</option>`).join('')}
            </select>
          </label>
          <label class="sp-field"><span>Destino autorizado si se comparte observación</span>
            <select id="sp-destination"${state.selectedMode === 'conversation' ? ' disabled' : ''}>${destinationOptions()}</select>
          </label>
          <div class="sp-field"><span>Estado de la conversación</span>
            <div class="sp-active" data-active="${perms.active ? 'true' : 'false'}" style="padding:9px 11px">
              <div><strong>${esc(perms.mode_label || 'Conversación')}${perms.active ? ' · activo' : ' · sin activar'}</strong>
              <p>${esc(perms.active ? ('Hasta ' + new Date(perms.expires_at * 1000).toLocaleTimeString('es', {hour:'2-digit',minute:'2-digit'}) + (perms.pending_intent ? ' · 1 intención pendiente' : '')) : 'Acepta el alcance para habilitar esta conversación.')}</p></div>
            </div>
          </div>
        </div>
        <div id="sp-consent-summary">${consentSummaryHtml()}</div>`;
    }

    function renderActive() {
      const perms = permissions();
      const pending = perms.pending_intent;
      const body = $('sp-active');
      if (!perms.active && !perms.stop_available && !pending) { body.innerHTML = ''; return; }
      const caps = (perms.capabilities || []).slice(0, 6).join(' · ');
      body.innerHTML = `
        <div class="sp-active" data-active="${perms.active ? 'true' : 'false'}">
          <div>
            <strong>${esc(perms.mode_label || 'Conversación')}${perms.active ? ' · autorización vigente' : ' · detenida'}</strong>
            <p>${esc(caps || 'Conversación y generación de contenido')}${perms.expires_in ? ' · quedan ' + Math.ceil(perms.expires_in / 60) + ' min' : ''}${pending ? ' · intención pendiente: ' + esc(pending.command_id || pending.text || 'comando') : ''}</p>
          </div>
          <div class="sp-actions">
            ${perms.stop_available || perms.active ? '<button type="button" class="sp-btn sp-danger" data-sp-action="revoke">Detener ahora</button>' : ''}
            <button type="button" class="sp-btn" data-sp-action="open-chat">Abrir chat</button>
          </div>
        </div>`;
    }

    function renderRanking() {
      const root = $('sp-ranking-body');
      if (state.rankingLoading) { root.innerHTML = '<p class="sp-note">Cargando evidencia de modelos…</p>'; return; }
      const r = state.ranking;
      if (!r) {
        root.innerHTML = '<div class="sp-actions"><button type="button" class="sp-btn sp-primary" id="sp-load-ranking">Cargar ranking por tarea</button><span class="sp-note">Usa evidencia existente (Model Arena V2, intentos locales y tabla de capacidades). No ejecuta inferencias ni inventa puntuaciones.</span></div>';
        return;
      }
      const cats = r.categories || [];
      const entries = r.entries || [];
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
        <div class="sp-actions"><button type="button" class="sp-btn" id="sp-load-ranking">Actualizar evidencia</button>
          <span class="sp-note">${esc(r.note || 'Datos medidos y declarados separados.')}</span></div>
        <div class="sp-category-grid" aria-label="Recomendaciones por tarea">${catHtml}</div>
        <p class="sp-note">Fuentes: Model Arena ${sources.model_arena?.available ? 'disponible' : 'no disponible'}; rendimiento del router ${sources.router_performance?.available ? 'medido' : 'sin mediciones'}; tabla de capacidades ${sources.capability_table?.available ? 'disponible' : 'sin datos'}; ${sources.provider_configuration?.connections ?? 0} conexiones.</p>
        <div class="sp-ranked-list" aria-label="Detalle de modelos">${entryHtml || '<p class="sp-note">No hay modelos configurados para listar.</p>'}</div>`;
    }

    async function loadRanking() {
      if (state.rankingLoading) return;
      state.rankingLoading = true; renderRanking();
      try {
        state.ranking = await api('GET', '/axx-api/intelligence/ranking');
      } catch (error) {
        setFeedback('No se pudo cargar el ranking: ' + (error?.message || String(error)), 'bad');
      } finally { state.rankingLoading = false; renderRanking(); }
    }

    function render() { renderStatus(); renderProvider(); renderIntelligence(); renderAssistance(); renderConsent(); renderActive(); }

    function openProvidersPanel() {
      const advanced = $('sp-advanced'); if (advanced) advanced.open = true;
      const apiTab = $('tab-mode-api'); if (apiTab) apiTab.click();
      const providerDetails = $('provider-advanced'); if (providerDetails) providerDetails.open = true;
      const target = $('provider-name') || $('provider-key');
      if (target) { target.scrollIntoView({ behavior: 'smooth', block: 'center' }); setTimeout(() => target.focus({ preventScroll: true }), 150); }
    }

    hub.addEventListener('click', async event => {
      const target = event.target.closest('button');
      if (!target) return;
      if (target.dataset.spAction === 'open-providers') { openProvidersPanel(); return; }
      if (target.dataset.spAction === 'open-chat') { Axx.companion?.openChat?.(); return; }
      if (target.dataset.spAction === 'finish-onboarding') {
        await saveProfile({ onboarding_completed: true }, 'Guía omitida. Todo sigue disponible en Inteligencia y asistencia.');
        return;
      }
      if (target.dataset.preference) {
        const preference = target.dataset.preference;
        state.preference = preference; renderIntelligence();
        await saveProfile({ preference }, 'Nivel de inteligencia actualizado y propagado a los Acts heredados.');
        return;
      }
      if (target.dataset.mode) {
        state.selectedMode = target.dataset.mode; renderAssistance(); renderConsent(); return;
      }
      if (target.id === 'sp-authorize') {
        if (state.busy) return;
        state.busy = true; renderConsent();
        try {
          const cid = await ensureConversation();
          if (!cid) throw new Error('Abre o crea una conversación para activar la asistencia.');
          const apps = state.applications.split(/[,\n]/).map(s => s.trim()).filter(Boolean);
          const body = {
            conversation_id: cid, mode: state.selectedMode,
            scope: state.selectedMode === 'conversation' ? 'conversation' : 'desktop',
            duration_minutes: Number(state.duration) || 120,
            applications: apps,
          };
          const destination = destinationData();
          if (state.selectedMode !== 'conversation' && destination) body.destination = destination;
          const result = await api('POST', '/axx-api/permission/authorize', body);
          if (!profileData().onboarding_completed) {
            try { await api('POST', '/axx-api/intelligence/profile', { onboarding_completed: true }); } catch (_) {}
          }
          await refreshOverview();
          const resumed = result?.resumed?.content;
          setFeedback(resumed ? 'Permiso activado. Retomé tu solicitud: ' + resumed
            : 'Permiso activado para ' + (result?.permission?.mode_label || state.selectedMode) + '. Puedes usar AXX o detenerlo cuando quieras.', 'ok');
        } catch (error) { setFeedback(error?.message || String(error), 'bad'); }
        finally { state.busy = false; render(); }
        return;
      }
      if (target.dataset.spAction === 'revoke') {
        if (state.busy) return;
        state.busy = true;
        try {
          const cid = activeConversation() || await ensureConversation();
          if (cid) await api('POST', '/axx-api/permission/revoke', { conversation_id: cid });
          await refreshOverview();
          setFeedback('Permisos revocados. Las operaciones posteriores quedan bloqueadas.', 'ok');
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
        state.selectedProvider = conn.name; state.selectedModel = conn.model || '';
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
      if (target.id === 'sp-budget') {
        state.budgetMode = target.value;
        await saveProfile({ budget_mode: target.value }, 'Presupuesto autorizado actualizado. No se activó ninguna facturación nueva.');
        return;
      }
      if (target.id === 'sp-duration') { state.duration = Number(target.value) || 120; refreshConsentSummary(); return; }
      if (target.id === 'sp-destination') { state.destination = target.value; refreshConsentSummary(); return; }
    });
    hub.addEventListener('input', event => {
      if (event.target.id === 'sp-apps') { state.applications = event.target.value; refreshConsentSummary(); }
    });

    const ranking = $('sp-ranking');
    ranking.addEventListener('toggle', () => { if (ranking.open && !state.ranking && !state.rankingLoading) void loadRanking(); });

    // Keep the assistance card in sync when the active conversation changes.
    window.addEventListener('axx-chat-change', () => void refreshOverview(false).then(render).catch(() => {}));
    document.addEventListener('visibilitychange', () => { if (!document.hidden && state.loaded) void refreshOverview(false).then(render).catch(() => {}); });

    refreshOverview().catch(error => setFeedback('No se pudo leer el estado de inteligencia: ' + (error?.message || String(error)), 'bad'));
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wait, { once: true });
  else wait();
})(window.Axx);
