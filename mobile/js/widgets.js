/* Phone widget board: PC state and quick controls as cards you choose, size and order.
 * Layout and sizes are local preferences. Server data comes from GET /v1/widgets (never invented while offline);
 * Touchpad, Chat, Tasks and Files are built from state the app already holds or existing /v1 routes. */
(() => {
  'use strict';
  const transport = window.Capacitor?.Plugins?.AxxTransport, host = document.getElementById('widgets-board');
  const localMedia = window.Capacitor?.Plugins?.AxxLocalMedia;
  const ambientAudio = window.Capacitor?.Plugins?.AxxAmbientAudio;
  if (!host) return;
  const KEYS = {layout: 'axx.mobile.widgets.v1', cache: 'axx.mobile.widgets.cache.v1', hidden: 'axx.mobile.widgets.hidden', sizes: 'axx.mobile.widgets.size.v1', custom: 'axx.mobile.widgets.custom.v1', acquire: 'axx.mobile.widgets.acquire', lyrics: 'axx.mobile.widgets.lyrics', auto: 'axx.mobile.widgets.lyrics.auto', localLookup: 'axx.mobile.widgets.lyrics.local-lookup'};
  const DEFAULT_LAYOUT = ['touchpad', 'agents', 'chat', 'approvals'], MAX_WIDGETS = 16, FRESH_MS = 45000, ID = /^[a-z]+(:[a-z]+)?$/;
  const PROVIDERS = ['claude', 'codex', 'antigravity'], ALL_AGENTS = ['codex', 'claude', 'antigravity', 'omnis'], LAUNCH_TARGETS = ['touchpad', 'chat', 'pc'];
  const AGENT_META = {
    codex: {name: 'Codex', mono: 'CX', color: '#10A37F'},
    claude: {name: 'Claude Code', mono: 'CL', color: '#D97757'},
    antigravity: {name: 'Antigravity', mono: 'AG', color: '#4285F4'},
    omnis: {name: 'OMNIS', mono: 'OM', color: '#8AD4FF'}
  };
  const AGENT_COLORS = [['', 'Por defecto'], ['#10A37F', 'Verde'], ['#D97757', 'Terracota'], ['#4285F4', 'Azul'], ['#8AD4FF', 'Cian'], ['#7C5CFF', 'Violeta'], ['#E0A83A', 'Ámbar'], ['#FF7B8E', 'Rosa']];
  const LOCAL = [['touchpad', 'Touchpad'], ['chat', 'Chat con Axx'], ['tasks', 'Tareas'], ['files', 'Archivos'], ['lyrics', 'Letra'], ['usage', 'Consumo de IA'], ['ambient', 'Audio entre dispositivos'], ['agent:omnis', 'OMNIS']];
  const FALLBACK = [['agent:claude', 'Claude Code'], ['agent:codex', 'Codex'], ['agent:antigravity', 'Antigravity'], ['agent:omnis', 'OMNIS'], ['agents', 'Mis agentes'], ['music', 'Música'], ['telegram', 'Telegram'], ['approvals', 'Aprobaciones'], ['pc', 'Mi PC'], ['ollama', 'Ollama Cloud'], ['spaces', 'Spaces'], ['acts', 'Acts'], ['assistance', 'Asistencia']];
  const SIZES = ['compact', 'medium', 'extended'];
  const asItem = ([id, title]) => ({id, title, kind: id.split(':')[0], provider: id.split(':')[1]});
  const STATE_TEXT = {connected: 'Conectado', reachable: 'CLI disponible', reported: 'Estado recibido', disconnected: 'Sin sesión', unknown: 'Sin sincronizar'};
  const ACTIVE_TASKS = ['running', 'queued', 'awaiting_approval', 'pending', 'prepared'];
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined) node.textContent = text; return node; };
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* quota: the preference stays in memory */ } };
  const status = document.getElementById('widgets-status');
  let layout = cleanLayout(read(KEYS.layout, DEFAULT_LAYOUT)), sizes = cleanSizes(read(KEYS.sizes, {})), customPrefs = read(KEYS.custom, {}), usageWindow = 'month', hideBalances = read(KEYS.hidden, false) === true, acquireOnOpen = read(KEYS.acquire, true) !== false, lyricsOn = read(KEYS.lyrics, false) === true;
  let lyr = {data: null, at: 0, loading: false};
  let board = null, boardAt = 0, binding = null, supported = false, online = false, loading = false, epoch = 0, scopes = [];
  let summary = {chat: null, tasks: null}, files = null, filesAt = 0, filesLoading = false, inputActive = false, pendingTarget = '', launchTimer = 0;
  let nativeKey = '', nativeAt = 0, chatKey = '', chatAt = 0, dialog = null;
  let mediaSource = 'PC_REMOTE', phoneMedia = null, mediaError = '', lyricsRevision = 0;
  let ollamaWindow = '24h', widgetActionError = '';
  let localLookup = read(KEYS.localLookup, false) === true, autoLookupKey = '';
  let ambient = null, ambientLines = [], ambientCursor = -1, ambientError = '', ambientBusy = false, ambientPolling = false;
  const phoneTrack = d => d?.status === 'available' ? JSON.stringify([d.session_id, d.track_id, d.title, d.artist, d.album, d.duration_ms]) : '';

  function cleanLayout(value) {
    const seen = new Set();
    return (Array.isArray(value) ? value : DEFAULT_LAYOUT).filter(id => typeof id === 'string' && ID.test(id) && !seen.has(id) && seen.add(id)).slice(0, MAX_WIDGETS);
  }
  function cleanSizes(value) {
    return Object.fromEntries(Object.entries(value && typeof value === 'object' && !Array.isArray(value) ? value : {}).filter(([id, size]) => ID.test(id) && SIZES.includes(size)));
  }
  const catalog = () => {
    const remote = board?.catalog?.length ? board.catalog.filter(item => item && ID.test(item.id) && typeof item.title === 'string') : FALLBACK.map(asItem);
    return [...LOCAL.map(asItem).filter(item => !remote.some(known => known.id === item.id)), ...remote];
  };
  const age = ms => {
    const minutes = Math.max(0, Math.round((Date.now() - ms) / 60000));
    return minutes < 1 ? 'ahora' : minutes < 60 ? `hace ${minutes} min` : minutes < 1440 ? `hace ${Math.round(minutes / 60)} h` : `hace ${Math.round(minutes / 1440)} d`;
  };
  const percent = value => `${Math.round(value * 10) / 10}%`;
  const validBoard = data => data && Number.isInteger(data.widgets_version) && data.widgets_version >= 1 && Array.isArray(data.agents)
    && data.agents.every(agent => PROVIDERS.includes(agent?.provider) && Array.isArray(agent.windows));
  const goTo = pane => document.querySelector(`[data-pane=${pane}]`)?.click();

  function head(card, title, chipText) {
    const row = el('div', 'widget-head'), name = el('strong', 'widget-title', title);
    row.append(el('span', 'widget-dot'), name);
    if (chipText) row.append(el('span', 'widget-chip', chipText));
    card.append(row);
  }
  const note = (card, text, extra = false) => card.append(el('p', extra ? 'widget-note widget-extra' : 'widget-note', text));
  function action(card, text, handler, {primary = false, disabled = false, label} = {}) {
    const button = el('button', primary ? 'widget-action widget-primary' : 'widget-action', text); button.type = 'button'; button.disabled = disabled;
    if (label) button.setAttribute('aria-label', label);
    button.addEventListener('click', handler); return button;
  }
  function widgetShell(kind, label, id, provider) {
    const card = el('article', `widget widget-${kind}`);
    card.dataset.kind = kind; card.dataset.id = id || kind; card.dataset.size = sizes[id || kind] || 'regular'; card.setAttribute('aria-label', label);
    if (provider) card.dataset.provider = provider;
    return card;
  }

  function agentPref(provider) {
    const raw = customPrefs && typeof customPrefs === 'object' ? customPrefs['agent:' + provider] : null;
    const base = AGENT_META[provider] || {name: provider, mono: 'AX', color: '#8AD4FF'};
    return {
      color: raw && typeof raw.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(raw.color) ? raw.color : '',
      density: raw && (raw.density === 'compact' || raw.density === 'detailed') ? raw.density : 'regular',
      showPlan: raw ? raw.showPlan !== false : true,
      showReset: raw ? raw.showReset !== false : true,
      showAge: raw ? raw.showAge !== false : true,
      effectiveColor: raw && typeof raw.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(raw.color) ? raw.color : base.color
    };
  }
  function saveAgentPref(provider, patch) {
    if (!customPrefs || typeof customPrefs !== 'object') customPrefs = {};
    const cur = agentPref(provider);
    const next = {
      color: patch.color !== undefined ? patch.color : cur.color,
      density: patch.density !== undefined ? patch.density : cur.density,
      showPlan: patch.showPlan !== undefined ? patch.showPlan : cur.showPlan,
      showReset: patch.showReset !== undefined ? patch.showReset : cur.showReset,
      showAge: patch.showAge !== undefined ? patch.showAge : cur.showAge
    };
    customPrefs['agent:' + provider] = next;
    write(KEYS.custom, customPrefs);
    if (typeof transport?.setAgentWidgetPrefs === 'function') {
      Promise.resolve(transport.setAgentWidgetPrefs({prefs: customPrefs})).catch(() => {});
    }
    paint();
  }
  function agentRows(card, agent, pref) {
    if (!agent.windows.length) {
      note(card, agent.connection === 'disconnected' ? 'Sin sesión iniciada en la PC.' : agent.connection === 'unknown' ? 'Sin datos del cliente todavía.' : 'El cliente no informó cuotas numéricas.');
      return;
    }
    const maxWins = pref?.density === 'compact' ? 1 : agent.windows.length;
    agent.windows.slice(0, maxWins).forEach((win, index) => {
      const hasPercent = Number.isFinite(win.remaining_percent), suffix = win.disabled ? 'deshabilitada' : win.expired ? 'último saldo' : 'disponible';
      const extra = index > 0 && pref?.density !== 'detailed' ? ' widget-extra' : '';
      const line = el('div', 'widget-line' + extra);
      line.append(el('span', '', win.label), el('strong', '', hasPercent ? `${percent(win.remaining_percent)} · ${suffix}` : `${Number(win.remaining_amount).toLocaleString('es')} · ${suffix}`));
      card.append(line);
      if (hasPercent) {
        const meter = el('meter', extra.trim()); meter.min = 0; meter.max = 100; meter.value = win.remaining_percent;
        meter.setAttribute('aria-label', `${agent.name} · ${win.label}`); card.append(meter);
      }
      if ((pref ? pref.showReset : true) && Number.isFinite(win.resets_at)) note(card, 'Reinicia ' + new Date(win.resets_at * 1000).toLocaleString('es', {weekday: 'short', hour: '2-digit', minute: '2-digit'}), pref?.density !== 'detailed');
    });
  }
  function renderAgent(provider) {
    const meta = AGENT_META[provider] || {name: provider, mono: 'AX', color: '#8AD4FF'};
    const pref = agentPref(provider);
    const id = 'agent:' + provider;
    const card = widgetShell('agent', meta.name, id, provider);
    card.style.setProperty('--agent-accent', pref.effectiveColor);
    if (pref.density === 'compact') card.dataset.size = 'compact';
    if (provider === 'omnis') {
      const omnis = board?.omnis;
      const chip = !omnis || omnis.state !== 'available' ? 'Sin datos' : omnis.autopilot ? 'Autopilot' : omnis.supervisor ? 'Supervisor' : 'Listo';
      const h = el('div', 'widget-head');
      h.append(el('span', 'widget-badge', meta.mono), el('strong', 'widget-title', meta.name), el('span', 'widget-chip', chip));
      card.append(h);
      if (!omnis || omnis.state !== 'available') {
        note(card, 'Esperando estado de OMNIS en la PC.');
      } else {
        if (pref.showPlan) note(card, `Perfil ${omnis.profile || 'ahorro'}`, false);
        const line = el('div', 'widget-line');
        line.append(el('span', '', 'Misiones activas'), el('strong', '', String(omnis.active_missions || 0)));
        card.append(line);
        if (pref.density !== 'compact') {
          note(card, `Supervisor: ${omnis.supervisor ? 'activo' : 'inactivo'} · Autopilot: ${omnis.autopilot ? 'activo' : 'reposo'}`, false);
        }
      }
      if (pref.showAge && Number.isFinite(board?.generated_at)) note(card, `PC · ${age(board.generated_at * 1000)}`, true);
      return card;
    }
    const agent = board?.agents.find(item => item.provider === provider);
    const h = el('div', 'widget-head');
    h.append(el('span', 'widget-badge', meta.mono), el('strong', 'widget-title', agent?.name || meta.name));
    if (agent) h.append(el('span', 'widget-chip', agent.stale ? 'Dato anterior' : STATE_TEXT[agent.connection] || STATE_TEXT.unknown));
    card.append(h);
    if (!agent) { note(card, 'Esperando datos de la PC.'); return card; }
    if (pref.showPlan && agent.plan) note(card, `Plan ${agent.plan}`, pref.density !== 'detailed');
    agentRows(card, agent, pref);
    if (pref.showAge && Number.isFinite(agent.checked_at)) note(card, `Cliente · ${age(agent.checked_at * 1000)}`, true);
    return card;
  }
  function renderAgents() {
    const card = widgetShell('agents', 'Mis agentes');
    head(card, 'Mis agentes');
    const grid = el('div', 'widget-trio');
    for (const provider of PROVIDERS) {
      const agent = board?.agents.find(item => item.provider === provider), first = agent?.windows.find(win => Number.isFinite(win.remaining_percent));
      const pref = agentPref(provider), meta = AGENT_META[provider] || {mono: 'AX'};
      const cell = el('div', 'widget-cell'); cell.dataset.provider = provider;
      cell.style.setProperty('--agent-accent', pref.effectiveColor);
      const name = el('span', 'widget-cell-name'); name.append(el('span', 'widget-badge', meta.mono), agent?.name || provider);
      cell.append(name, el('strong', 'widget-big', first ? percent(first.remaining_percent) : '—'));
      if (first) { const meter = el('meter'); meter.min = 0; meter.max = 100; meter.value = first.remaining_percent; meter.setAttribute('aria-label', `${agent.name} · ${first.label}`); cell.append(meter); }
      cell.append(el('small', 'widget-note widget-extra', agent ? (agent.stale ? 'Dato anterior' : first ? first.label : STATE_TEXT[agent.connection]) : 'Sin datos'));
      grid.append(cell);
    }
    card.append(grid);
    return card;
  }
  function renderMusic() {
    const card = widgetShell('music', 'Música'), data = board?.media;
    if (localMedia && mediaSource === 'PHONE_LOCAL') {
      head(card, 'Música del teléfono', phoneMedia?.status === 'available' ? ({playing: 'Reproduciendo', paused: 'En pausa', stopped: 'Detenida', unknown: 'Estado desconocido'}[phoneMedia.playback_state] || 'Estado desconocido') : undefined);
      if (phoneMedia?.status === 'permission_required') {
        note(card, 'Android solicita acceso a notificaciones para leer la sesión multimedia. Axx usa solo datos de la sesión de Spotify.');
        card.append(action(card, 'Dar acceso', () => { void localMedia.openPermissionSettings().catch(() => { mediaError = 'No se pudo abrir ajustes.'; paint(); }); }));
      } else if (phoneMedia?.status === 'available') {
        card.append(el('strong', 'widget-track', phoneMedia.title || 'Sin título'));
        note(card, [phoneMedia.artist, phoneMedia.album].filter(Boolean).join(' · ') || 'Spotify', true);
        const actions = Array.isArray(phoneMedia.supported_actions) ? phoneMedia.supported_actions : [];
        const controls = el('div', 'widget-actions');
        for (const [key, label] of [['previous', 'Anterior'], [phoneMedia.playback_state === 'playing' ? 'pause' : 'play', phoneMedia.playback_state === 'playing' ? 'Pausar' : 'Reproducir'], ['next', 'Siguiente']]) {
          controls.append(action(card, label, () => { void localMedia.control({action: key}).then(refreshPhoneMedia).catch(() => { mediaError = 'No se pudo enviar el control a Spotify.'; paint(); }); }, {disabled: !actions.includes(key)}));
        }
        card.append(controls);
      } else note(card, 'Abre Spotify y reproduce una canción en el teléfono.');
      if (mediaError) note(card, mediaError);
      card.append(action(card, 'Abrir Spotify', () => { void localMedia.openSpotify().catch(() => { mediaError = 'No se pudo abrir Spotify.'; paint(); }); }));
      card.append(action(card, 'Usar música del PC', () => void selectMediaSource('PC_REMOTE')));
      return card;
    }
    const chips = {playing: 'Reproduciendo', paused: 'En pausa', idle: 'Sin reproducción', hidden: 'Privado', unavailable: 'Sin datos del PC'};
    head(card, 'Música', data && chips[data.state]);
    if (!data) note(card, 'Esperando datos de la PC.');
    else if (data.state === 'playing' || data.state === 'paused') {
      card.append(el('strong', 'widget-track', data.title));
      if (data.app) note(card, data.app, true);
      if (Number.isFinite(data.updated_at)) note(card, `Notch · ${age(data.updated_at * 1000)}`, true);
    } else note(card, data.state === 'hidden' ? 'Oculto por la privacidad del Notch.' : data.state === 'idle' ? 'Ningún reproductor activo en la PC.' : 'El Notch de la PC no está informando.');
    if (localMedia) card.append(action(card, 'Usar música del teléfono', () => void selectMediaSource('PHONE_LOCAL')));
    if (mediaError) note(card, mediaError);
    return card;
  }
  async function refreshPhoneMedia() {
    if (!localMedia) return;
    try {
      const permission = await localMedia.permission();
      const nextSource = permission.source === 'PHONE_LOCAL' ? 'PHONE_LOCAL' : 'PC_REMOTE';
      const next = nextSource === 'PHONE_LOCAL' ? await localMedia.snapshot() : null;
      if (mediaSource !== nextSource || (mediaSource === 'PHONE_LOCAL' && phoneTrack(phoneMedia) !== phoneTrack(next))) {
        lyricsRevision++; lyr = {data: null, at: 0, loading: false};
      }
      mediaSource = nextSource; phoneMedia = next;
      if (lyr.data?.source_id === 'PHONE_LOCAL' && phoneTrack(next) === lyr.data.phone_key) {
        lyr.at = Date.now(); lyr.clockAt = performance.now(); lyr.data = {...lyr.data, position: (next.position_projected_ms ?? next.position_ms ?? 0) / 1000,
          playing: next.playback_state === 'playing', rate: next.playback_rate || 1, _at: lyr.at};
      }
      mediaError = '';
    } catch { mediaError = 'No se pudo consultar la música del teléfono.'; }
    paint();
    const track = phoneTrack(phoneMedia);
    if (!mediaError && localLookup && lyricsOn && mediaSource === 'PHONE_LOCAL' && track && !document.hidden && autoLookupKey !== track && !lyr.loading) {
      autoLookupKey = track;
      void lookupPhoneLyrics();
    }
  }
  async function selectMediaSource(source) {
    try { await localMedia.setSource({source}); await refreshPhoneMedia(); }
    catch { mediaError = 'No se pudo cambiar la fuente de música.'; paint(); }
  }
  function renderUsage() {
    const card = widgetShell('usage', 'Consumo de IA'), data = board?.provider_usage;
    head(card, 'Consumo de IA', !online && board ? 'Dato anterior' : 'Router');
    if (!data || data.state === 'unavailable') { note(card, 'Datos de consumo no disponibles.'); return card; }
    if (data.state === 'not_configured') { note(card, 'Configura presupuestos en la PC para registrar este consumo.'); return card; }
    if (data.state !== 'available' || !data.windows) { note(card, 'Datos de consumo no disponibles.'); return card; }
    const tabs = el('div', 'widget-tabs');
    for (const [key, label] of [['day', '24h'], ['week', '7d'], ['month', '30d']]) {
      const btn = el('button', 'widget-tab' + (usageWindow === key ? ' active' : ''), label);
      btn.type = 'button'; btn.setAttribute('aria-pressed', String(usageWindow === key));
      btn.addEventListener('click', () => { usageWindow = key; paint(); });
      tabs.append(btn);
    }
    card.append(tabs);
    const providers = data.windows?.[usageWindow]?.providers || [];
    if (!providers.length) note(card, 'Sin solicitudes registradas en esta ventana.');
    for (const item of providers.slice(0, 6)) {
      if (typeof item.provider !== 'string' || !Number.isFinite(item.estimated_cost_usd)) continue;
      const line = el('div', 'widget-line');
      const tokens = (item.reported_input_tokens || 0) + (item.reported_output_tokens || 0);
      const tokLabel = tokens > 0 ? ` · ${tokens.toLocaleString('es')} tok` : '';
      line.append(el('span', '', `${item.provider} (${item.requests || 0}${tokLabel})`), el('strong', '', `$${item.estimated_cost_usd.toFixed(4)} USD`)); card.append(line);
      if (Number.isFinite(item.held_or_uncertain_usd) && item.held_or_uncertain_usd > 0) note(card, `Reserva o importe incierto: $${item.held_or_uncertain_usd.toFixed(4)} USD`, true);
    }
    if (data.windows?.[usageWindow]?.truncated || providers.length > 6) note(card, 'Se muestran los primeros proveedores.', true);
    note(card, 'Importe liquidado estimado para solicitudes con presupuesto. No es el saldo ni el gasto total de la cuenta.');
    if (Number.isFinite(data.generated_at_ms)) note(card, `Actualizado ${age(data.generated_at_ms)}`, true);
    return card;
  }
  function renderAmbient() {
    const card = widgetShell('ambient', 'Audio entre dispositivos');
    const labels = {requested: 'Esperando aprobación en la PC', approved: 'Listo para iniciar', active: 'Sesión activa', stopped: 'Sesión detenida'};
    head(card, 'Audio entre dispositivos', ambient && labels[ambient.state]);
    if (!ambientAudio || !transport) { note(card, 'Disponible en la aplicación Android actualizada.'); return card; }
    if (!binding || !online || !scopes.includes('voice')) {
      note(card, 'Conecta la PC y concede a este teléfono el permiso de voz.'); return card;
    }
    if (!ambient || ambient.state === 'stopped') {
      note(card, 'Solicita una sesión de hasta 10 minutos y apruébala también en la PC.');
      card.append(action(card, 'Escuchar la PC', () => void requestAmbient('pc_to_phone'), {disabled: ambientBusy}));
      card.append(action(card, 'Compartir micrófono del teléfono', () => void requestAmbient('phone_to_pc'), {disabled: ambientBusy}));
    } else {
      note(card, ambient.direction === 'pc_to_phone' ? 'Audio del micrófono de la PC en el teléfono.' : 'Audio del micrófono del teléfono en la PC.');
      if (ambient.state === 'approved') card.append(action(card, 'Iniciar sesión de audio', () => void startAmbient(), {primary: true, disabled: ambientBusy}));
      if (ambient.state === 'active') note(card, 'La notificación de Android permite detener la sesión, incluso con la pantalla bloqueada.');
      if (ambient.state === 'active') note(card, 'La transcripción necesita un motor local de voz disponible en la PC.', true);
      card.append(action(card, 'Detener', () => void stopAmbient(), {disabled: ambientBusy}));
    }
    if (ambientLines.length) {
      const transcript = el('div', 'widget-quote'); transcript.setAttribute('role', 'log'); transcript.setAttribute('aria-live', 'polite');
      ambientLines.forEach(line => transcript.append(el('p', '', line))); card.append(transcript);
    }
    if (ambientError) note(card, ambientError);
    return card;
  }
  async function ambientRequest(path, body) {
    if (!binding) throw Error('Enlaza la PC primero.');
    return (await transport.request({path: '/v1/ambient/' + path, method: body === undefined ? 'GET' : 'POST',
      ...(body === undefined ? {} : {body}), expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint}))?.data;
  }
  async function refreshAmbient() {
    if (ambientPolling || document.hidden || !ambientAudio || !binding || !online || !scopes.includes('voice') || !layout.includes('ambient')) return;
    ambientPolling = true;
    try {
      const next = await ambientRequest('status');
      if (next?.session_id !== ambient?.session_id) { ambientLines = []; ambientCursor = -1; }
      if (next?.state === 'stopped') { ambientLines = []; ambientCursor = -1; }
      ambient = next;
      if (next?.state === 'active') {
        const result = await ambientRequest('transcript', {session_id: next.session_id, after: ambientCursor});
        for (const line of result?.lines || []) if (Number.isInteger(line.sequence) && line.sequence > ambientCursor && typeof line.text === 'string') {
          ambientCursor = line.sequence; ambientLines.push(line.text.slice(0, 1000)); if (ambientLines.length > 20) ambientLines.shift();
        }
      }
      ambientError = '';
    } catch { ambientError = 'No se pudo consultar la sesión de audio.'; }
    finally { ambientPolling = false; paint(); }
  }
  async function requestAmbient(direction) {
    if (ambientBusy) return; ambientBusy = true;
    try { ambient = await ambientRequest('request', {direction}); ambientError = ''; }
    catch { ambientError = 'No se pudo solicitar la sesión. Revisa el permiso de voz y la conexión.'; }
    finally { ambientBusy = false; paint(); }
  }
  async function startAmbient() {
    if (ambientBusy || ambient?.state !== 'approved') return; ambientBusy = true;
    try {
      const p = await ambientAudio.requestAudioPermissions({direction: ambient.direction});
      if (!p.notifications || (ambient.direction === 'phone_to_pc' && !p.microphone)) throw Error('Permisos necesarios no concedidos.');
      await ambientAudio.start({session_id: ambient.session_id, direction: ambient.direction});
      ambientError = ''; setTimeout(() => void refreshAmbient(), 500);
    } catch (error) { ambientError = error?.message || 'No se pudo iniciar el audio.'; }
    finally { ambientBusy = false; paint(); }
  }
  async function stopAmbient() {
    if (ambientBusy || !ambient) return; ambientBusy = true;
    const id = ambient.session_id;
    const results = await Promise.allSettled([ambientAudio.stop(), ambientRequest('stop', {session_id: id})]);
    const local = await ambientAudio.status().catch(() => null);
    if (results.some(result => result.status === 'rejected') || !local || !['idle', 'error'].includes(local.state)) {
      ambientError = 'No se confirmó el cierre completo; revisa la notificación de audio.';
    } else { ambient = null; ambientLines = []; ambientCursor = -1; ambientError = ''; }
    ambientBusy = false; paint();
  }
  function renderTelegram() {
    const card = widgetShell('telegram', 'Telegram'), data = board?.telegram;
    head(card, 'Telegram', data && ({on: 'Activo', off: 'Desactivado', not_configured: 'Sin configurar', unavailable: 'No disponible'})[data.state]);
    if (!data) note(card, 'Esperando datos de la PC.');
    else {
      note(card, data.state === 'on' ? `Cuenta ${data.account_enabled ? 'activa' : 'inactiva'} · Bot ${data.bot_enabled ? 'activo' : 'inactivo'}`
        : data.state === 'off' ? 'Está configurado pero apagado en la PC.' : data.state === 'not_configured' ? 'Configúralo en Axx del PC.' : 'La PC no informó su estado.');
    }
    return card;
  }
  function renderApprovals() {
    const card = widgetShell('approvals', 'Aprobaciones'), pending = board?.approvals?.pending;
    head(card, 'Aprobaciones');
    card.append(el('strong', 'widget-big', Number.isInteger(pending) ? String(pending) : '—'));
    note(card, !Number.isInteger(pending) ? 'Esperando datos de la PC.' : pending ? 'pendientes de aprobar en la PC. Solo la PC puede aprobarlas.' : 'Nada pendiente de aprobar.');
    card.append(action(card, 'Ver acciones', () => goTo('work')));
    return card;
  }
  function renderPc() {
    const card = widgetShell('pc', 'Mi PC');
    head(card, board?.pc_name || document.getElementById('pc-name')?.textContent || 'Mi PC', online ? 'En línea' : 'Sin conexión');
    note(card, `Permisos concedidos: ${scopes.length}`);
    if (boardAt) note(card, `Datos ${age(boardAt)}`, true);
    return card;
  }
  async function widgetPost(path, body) {
    if (!binding || !online) throw Error('Conecta tu PC para continuar.');
    const response = await transport.request({path, method: 'POST', body, expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint});
    if (response?.ok === false) throw Error(response?.error?.message || 'La PC rechazó la acción.');
    return response?.data;
  }
  const money = value => Number.isFinite(value) ? '$' + Number(value).toFixed(2) : '—';
  function renderOllama() {
    const card = widgetShell('ollama', 'Ollama Cloud'), data = board?.ollama;
    head(card, 'Ollama Cloud', !online && board ? 'Dato anterior' : data?.connection === 'CONNECTED' ? 'Oficial' : data?.state === 'NOT_CONFIGURED' ? 'Sin configurar' : '—');
    if (!data || data.state === 'unavailable') { note(card, online ? 'Ollama Cloud no está disponible en la PC.' : 'Conecta tu PC para ver Ollama Cloud.'); return card; }
    if (data.connection !== 'CONNECTED') { note(card, 'Configura y verifica Ollama Cloud en la PC.'); return card; }
    note(card, `${data.plan?.name || 'Plan no identificado'} · ${data.active_model || data.active_provider || 'modelo activo no informado'}`);
    if (data.balance?.modality === 'credits') {
      const included = data.balance.included_balance_usd, allowance = data.balance.included_allowance_usd;
      const line = el('div', 'widget-line'); line.append(el('span', '', 'Créditos incluidos'), el('strong', '', money(included))); card.append(line);
      if (Number.isFinite(included) && Number.isFinite(allowance) && allowance > 0) {
        const meter = el('meter'); meter.min = 0; meter.max = 100; meter.value = Math.max(0, Math.min(100, included * 100 / allowance));
        meter.setAttribute('aria-label', 'Créditos incluidos disponibles'); card.append(meter);
      }
      const bought = el('div', 'widget-line'); bought.append(el('span', '', 'Créditos adquiridos'), el('strong', '', money(data.balance.purchased_balance_usd))); card.append(bought);
    } else if (data.balance?.modality === 'legacy_percent') {
      for (const [key, label] of [['session', 'Sesión'], ['weekly', 'Semanal']]) {
        const row = data.balance.legacy?.[key];
        if (!row || !Number.isFinite(row.remaining_percent)) continue;
        const line = el('div', 'widget-line'); line.append(el('span', '', label), el('strong', '', percent(row.remaining_percent) + ' restante')); card.append(line);
      }
      const bought = el('div', 'widget-line'); bought.append(el('span', '', 'Créditos adquiridos'), el('strong', '', money(data.balance.purchased_balance_usd))); card.append(bought);
    } else note(card, 'Saldo oficial no disponible.');
    const tabs = el('div', 'widget-tabs');
    for (const key of ['24h', '7d', '30d']) {
      const button = el('button', 'widget-tab' + (ollamaWindow === key ? ' active' : ''), key); button.type = 'button';
      button.setAttribute('aria-pressed', String(ollamaWindow === key));
      button.addEventListener('click', () => { ollamaWindow = key; paint(); }); tabs.append(button);
    }
    card.append(tabs);
    const usage = data.usage?.[ollamaWindow];
    if (usage) {
      const line = el('div', 'widget-line'); line.append(el('span', '', `Uso ${ollamaWindow}`), el('strong', '', money(usage.usage_usd))); card.append(line);
      note(card, `${(usage.request_count || 0).toLocaleString('es')} solicitudes · ${(usage.input_tokens || 0).toLocaleString('es')} entrada · ${(usage.output_tokens || 0).toLocaleString('es')} salida`);
    } else note(card, `Sin uso oficial en ${ollamaWindow}.`);
    for (const group of (data.top_models || []).slice(0, 3)) {
      const line = el('div', 'widget-line widget-extra'); line.append(el('span', '', group.model), el('strong', '', money(group.usage_usd))); card.append(line);
    }
    if (data.axx_recorded?.ledger) {
      const ledger = data.axx_recorded.ledger;
      const line = el('div', 'widget-line widget-extra'); line.append(el('span', '', 'Registrado por AXX (estimado)'), el('strong', '', money(ledger.spent_usd) + ' / ' + money(ledger.limit_usd))); card.append(line);
    }
    if (data.sync?.stale) note(card, 'Conservando último saldo oficial válido.', true);
    if (data.sync?.error_code) note(card, 'Aviso: ' + data.sync.error_code, true);
    card.append(action(card, 'Actualizar', () => void refresh(true), {disabled: loading}));
    return card;
  }
  function renderSpaces() {
    const card = widgetShell('spaces', 'Spaces'), data = board?.spaces;
    head(card, 'Spaces', data?.state === 'available' ? `${data.counts?.active_missions || 0} misión${data.counts?.active_missions === 1 ? '' : 'es'}` : '—');
    if (!data || data.state !== 'available') { note(card, online ? 'Spaces no está disponible en la PC.' : 'Conecta tu PC para ver Spaces.'); return card; }
    note(card, `${data.counts?.ready || 0} listos · ${data.counts?.paused || 0} en pausa · ${data.counts?.total || 0} en total`);
    if (widgetActionError) note(card, widgetActionError);
    for (const space of (data.spaces || []).slice(0, 4)) {
      const line = el('div', 'widget-line'); line.append(el('span', '', `${space.display_name} · ${space.type_label || space.space_type}`), el('strong', '', space.state_label || space.lifecycle_state)); card.append(line);
      if (!online || !scopes.includes('tools.control')) continue;
      const missionId = space.active_mission_ids?.[0];
      if (missionId) {
        const row = el('div', 'widget-actions');
        for (const [act, label] of [['pause', 'Pausar misión'], ['cancel', 'Cancelar misión']]) {
          row.append(action(card, label, () => void phoneWidgetAction('/v1/widgets/space-action', {kind: 'mission', space_id: space.space_id, mission_id: missionId, action: act}), {label}));
        }
        card.append(row);
      }
      if (['READY', 'PAUSED', 'SUSPENDED'].includes(space.lifecycle_state)) {
        const act = space.lifecycle_state === 'READY' ? 'pause' : 'resume';
        card.append(action(card, act === 'pause' ? 'Pausar Space' : 'Reanudar Space', () => void phoneWidgetAction('/v1/widgets/space-action', {kind: 'space', space_id: space.space_id, action: act}), {primary: false}));
      }
    }
    return card;
  }
  function renderActs() {
    const card = widgetShell('acts', 'Acts'), data = board?.acts;
    head(card, 'Acts', data?.state === 'available' ? `${data.active_jobs || 0} activos` : '—');
    if (!data || data.state !== 'available') { note(card, online ? 'Acts no está disponible en la PC.' : 'Conecta tu PC para ver los Acts.'); return card; }
    note(card, `${data.enabled || 0}/${data.total || 0} habilitados · perfil ${data.governor_profile || '—'}`);
    const pref = customPrefs && typeof customPrefs.acts === 'object' ? customPrefs.acts : {};
    const all = Array.isArray(data.acts) ? data.acts.filter(act => act && typeof act.act_id === 'string') : [];
    const featured = typeof pref.featured === 'string' && all.some(act => act.act_id === pref.featured) ? pref.featured : '';
    const ordered = featured ? [...all.filter(act => act.act_id === featured), ...all.filter(act => act.act_id !== featured)] : all;
    const limit = pref.density === 'compact' ? 3 : pref.density === 'detailed' ? 8 : 5;
    for (const act of ordered.slice(0, limit)) {
      const isFeatured = act.act_id === featured;
      const line = el('div', 'widget-line'); line.dataset.actId = act.act_id; line.dataset.featured = String(isFeatured);
      line.append(el('span', '', `${act.name} · ${act.role || 'Act'}${isFeatured ? ' · Destacado' : ''}`), el('strong', '', act.active_jobs ? `${act.active_jobs} en curso` : act.enabled ? 'Listo' : 'Deshabilitado')); card.append(line);
      if (act.model) note(card, `${act.model}${act.owned_spaces ? ' · ' + act.owned_spaces + ' Spaces' : ''}`, true);
    }
    if (typeof pref.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(pref.color)) card.style.setProperty('--widget-color', pref.color);
    if (pref.density === 'compact') card.dataset.density = 'compact';
    if (pref.density === 'detailed') card.dataset.density = 'detailed';
    return card;
  }
  function renderAssistance() {
    const card = widgetShell('assistance', 'Asistencia'), data = board?.assistance;
    const label = !data ? '—' : data.state === 'active' ? 'Activa' : data.state === 'paused' ? 'En pausa' : data.state === 'inactive' ? 'Inactiva' : 'No disponible';
    head(card, 'Asistencia', label);
    if (!data || data.state === 'unavailable') { note(card, online ? 'Estado de asistencia no disponible.' : 'Conecta tu PC para controlar la asistencia.'); return card; }
    note(card, `${data.mode_label || data.mode || 'Conversación'} · Live Context ${data.live_context ? 'activo' : 'inactivo'} · Computer Use ${data.computer_use ? 'activo' : 'inactivo'}`);
    if (widgetActionError) note(card, widgetActionError);
    const allowed = online && scopes.includes('tools.control');
    const row = el('div', 'widget-actions');
    if (data.state === 'active') row.append(action(card, 'Pausar', () => void phoneWidgetAction('/v1/widgets/assistance', {action: 'pause'}), {disabled: !allowed}));
    if (data.state === 'paused') row.append(action(card, 'Reanudar', () => void phoneWidgetAction('/v1/widgets/assistance', {action: 'resume'}), {disabled: !allowed}));
    row.append(action(card, 'Detener', () => void phoneWidgetAction('/v1/widgets/assistance', {action: 'stop'}), {primary: true, disabled: !allowed}));
    row.append(action(card, 'Escribir', () => { goTo('chat'); document.getElementById('draft')?.focus(); }));
    card.append(row);
    if (!allowed) note(card, 'Concede «Control de herramientas» a este teléfono en la PC para pausar o detener.', true);
    return card;
  }
  async function phoneWidgetAction(path, body) {
    widgetActionError = '';
    try { await widgetPost(path, body); await refresh(true); }
    catch (error) { widgetActionError = error?.message || 'No se pudo completar la acción.'; paint(); }
  }

  // ---- phone-local widgets ----
  const controlReady = () => online && scopes.includes('input.control') && typeof window.AxxControl?.open === 'function';
  function openControl(mode) {
    if (!controlReady()) { status.textContent = 'El touchpad necesita conexión con la PC y el permiso «Ratón, teclado y gestos» aprobado en la PC.'; return false; }
    return window.AxxControl.open(mode, {acquire: acquireOnOpen});
  }
  function renderTouchpad() {
    const card = widgetShell('touchpad', 'Touchpad');
    const state = inputActive ? 'Control activo' : !online ? 'Sin conexión' : !scopes.includes('input.control') ? 'Aprobar en la PC' : 'Listo';
    head(card, 'Touchpad', state);
    note(card, inputActive ? 'Tu PC responde a este teléfono.' : !online ? 'Conecta tu PC para usarlo.' : !scopes.includes('input.control')
      ? 'Activa «Ratón, teclado y gestos» para este teléfono en Axx del PC.' : 'Toca para controlar el ratón del PC al instante.');
    const row = el('div', 'widget-actions');
    row.append(action(card, 'Abrir touchpad', () => openControl('pad'), {primary: true, disabled: !controlReady()}),
      action(card, 'Teclado', () => openControl('keyboard'), {disabled: !controlReady(), label: 'Abrir teclado remoto'}));
    card.append(row);
    return card;
  }
  function renderChat() {
    const card = widgetShell('chat', 'Chat con Axx'), chat = summary.chat;
    head(card, 'Chat con Axx', !chat ? undefined : chat.available ? 'Disponible' : 'Bloqueado');
    if (chat?.last) {
      card.append(el('span', 'widget-role', chat.last.role === 'user' ? 'Tú' : 'Axx'), el('p', 'widget-quote', chat.last.text));
      if (Number.isFinite(chat.last.at)) note(card, age(chat.last.at), true);
    } else note(card, !chat ? 'Esperando datos de la PC.' : chat.reason === 'history_disabled' ? 'Activa «Guardar historial» en el chat del PC para compartirlo.'
      : chat.reason === 'no_conversation' ? 'Selecciona una conversación guardada en Axx del PC.' : 'Todavía no hay mensajes compartidos.');
    card.append(action(card, 'Escribir', () => { goTo('chat'); document.getElementById('draft')?.focus(); }, {primary: true}));
    return card;
  }
  function renderTasks() {
    const card = widgetShell('tasks', 'Tareas'), data = summary.tasks;
    head(card, 'Tareas', data ? (data.waiting ? 'Esperan tu aprobación' : data.active ? 'En curso' : 'Sin pendientes') : undefined);
    card.append(el('strong', 'widget-big', data ? String(data.active) : '—'));
    note(card, !data ? 'Esperando datos de la PC.' : data.active ? `en curso${data.waiting ? ` · ${data.waiting} esperan tu aprobación en la PC` : ''}` : `${data.total} registradas, ninguna en curso.`);
    for (const item of data?.latest || []) { const line = el('div', 'widget-line widget-extra'); line.append(el('span', '', item.title), el('strong', '', item.state || '—')); card.append(line); }
    card.append(action(card, 'Ver tareas', () => goTo('work')));
    return card;
  }
  function renderFiles() {
    const card = widgetShell('files', 'Archivos');
    head(card, 'Archivos', files ? (files.read || files.write ? 'Permitido' : 'Sin permisos') : undefined);
    if (!files) note(card, !online ? 'Conecta tu PC para ver las transferencias.' : filesLoading ? 'Consultando tu PC…' : 'Esperando datos de la PC.');
    else {
      card.append(el('strong', 'widget-big', String(files.active)));
      note(card, `${files.active === 1 ? 'transferencia activa' : 'transferencias activas'} · Leer ${files.read ? 'sí' : 'no'} · Guardar ${files.write ? 'sí' : 'no'}`);
      if (!files.read && !files.write) note(card, 'Habilita el acceso a archivos para este teléfono en Axx del PC.', true);
    }
    card.append(action(card, 'Abrir archivos', () => goTo('work')));
    return card;
  }
  // ---- Letra: the lyric the PC's Notch is showing, line by line. The PC looks it up; this only receives the lines, never the whole text of an unsynchronized song. ----
  const LYRICS_CHIP = {synced: 'Sincronizada', plain: 'Sin sincronizar', missing: 'Sin letra', instrumental: 'Instrumental', busy: 'Buscando…', unavailable: 'No disponible', no_media: 'Sin música', hidden: 'Privado', disabled: 'Desactivada en el Notch', metadata_required: 'Faltan datos'};
  const LYRICS_NOTE = {plain: 'Solo hay una letra sin sincronizar; no se muestra.', missing: 'No hay letra para esta canción.', instrumental: 'Tema instrumental.', busy: 'Buscando la letra…', unavailable: 'No se pudo consultar la letra.',
    no_media: 'No suena nada en la PC.', hidden: 'Oculto por la privacidad del Notch.', disabled: 'Activa “Buscar letras automáticamente” en el Notch de la PC.', metadata_required: 'La canción no informa su artista.'};
  function lyricsPosition() {
    const d = lyr.data; if (!d) return 0;
    const moved = d.playing && d.advancing !== false ? Math.max(0, performance.now() - (lyr.clockAt ?? performance.now())) / 1000 * (d.rate || 1) : 0;
    return Math.min(d.duration || 3600, Math.max(0, (d.position || 0) + moved));
  }
  function lyricsIndex(lines, at) { let lo = 0, hi = lines.length; while (lo < hi) { const mid = (lo + hi) >> 1; if (lines[mid].at <= at) lo = mid + 1; else hi = mid; } return lo - 1; }
  function paintLyricsLines() {
    const box = host.querySelector('[data-kind="lyrics"] .widget-lyrics'); if (!box || !lyr.data?.lines?.length) return;
    const lines = lyr.data.lines, now = lyricsIndex(lines, lyricsPosition());
    if (box.dataset.index === String(now)) return;
    box.dataset.index = String(now);
    [...box.children].forEach((node, i) => { const line = lines[now + i - 1]; node.textContent = line ? line.text || '·' : ''; });
  }
  function renderLyrics() {
    const card = widgetShell('lyrics', 'Letra'), d = lyr.data;
    head(card, 'Letra', !lyricsOn ? 'Desactivada' : d && LYRICS_CHIP[d.state]);
    if (!lyricsOn) {
      note(card, mediaSource === 'PHONE_LOCAL' ? 'Activa las letras para consultar la canción del teléfono.' : 'La letra viene de la PC y se muestra aquí línea a línea. Está desactivada.');
      card.append(action(card, 'Activar letras', () => setLyrics(true), {primary: true}));
    } else if (!d) note(card, mediaSource === 'PHONE_LOCAL' ? 'Busca la letra de la canción actual.' : online ? 'Consultando la letra…' : 'Sin conexión con la PC.');
    else if (d.lines?.length && ['synced', 'same'].includes(d.state)) {
      card.append(el('strong', 'widget-track', d.title));
      note(card, d.artist, true);
      const box = el('div', 'widget-lyrics'); box.setAttribute('role', 'log'); box.setAttribute('aria-live', 'off');
      for (const role of ['previous', 'current', 'next', 'later']) { const line = el('p', 'lyr-line'); line.dataset.role = role; box.append(line); }
      card.append(box);
      queueMicrotask(paintLyricsLines);
    } else note(card, LYRICS_NOTE[d.state] || (d.state === 'rate_limited' ? 'El servicio pidió esperar antes de volver a consultar.' : 'No hay letra.'));
    if (lyricsOn && mediaSource === 'PHONE_LOCAL' && localMedia?.lookupLyrics) {
      note(card, 'Al buscar se envían título, artista, álbum y duración a LRCLIB.', true);
      card.append(action(card, lyr.loading ? 'Buscando…' : 'Buscar letra', () => void lookupPhoneLyrics(), {disabled: lyr.loading || phoneMedia?.status !== 'available'}));
    }
    if (window.AxxLyricStudio) card.append(action(card, 'Motion Studio', () => window.AxxLyricStudio.open({getData: () => lyr.data}), {label: 'Abrir Motion Studio: letra animada'}));
    return card;
  }
  function setLyrics(value) {
    lyricsOn = value === true; write(KEYS.lyrics, lyricsOn);
    if (typeof transport?.setLyricsEnabled === 'function') Promise.resolve(transport.setLyricsEnabled({enabled: lyricsOn})).catch(() => {});
    if (!lyricsOn) { lyricsRevision++; void localMedia?.cancelLyrics?.().catch(() => {}); lyr = {data: null, at: 0, loading: false}; }
    paint(); if (lyricsOn) { if (mediaSource === 'PHONE_LOCAL') void refreshPhoneMedia(); else void refreshLyrics(true); pushLook(true); } else say('Widget: las letras están desactivadas.');
  }
  async function refreshLyrics(force = false) {
    if (mediaSource === 'PHONE_LOCAL' || !lyricsOn || !online || !binding || lyr.loading || document.hidden || (!force && Date.now() - lyr.at < 4500)) return;
    const mine = epoch, revision = lyricsRevision, have = lyr.data?.lines?.length && lyr.data.track_key ? '?have=' + lyr.data.track_key : ''; lyr.loading = true;
    try {
      const response = await transport.request({path: '/v1/lyrics' + have, method: 'GET', expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint});
      const data = response?.data;
      if (mine !== epoch || revision !== lyricsRevision || mediaSource === 'PHONE_LOCAL' || !data || typeof data.state !== 'string') return;
      const keep = data.state === 'same' && lyr.data?.lines;
      lyr.at = Date.now(); lyr.clockAt = performance.now(); lyr.data = keep ? {...lyr.data, ...data, state: 'synced', lines: lyr.data.lines, _at: lyr.at} : {...data, _at: lyr.at};
      if (!keep) pushLook();
      maybeAutoOpen();
    } catch { if (mine === epoch && revision === lyricsRevision && !lyr.data) lyr.data = {state: 'unavailable'}; }
    finally { if (mine === epoch && revision === lyricsRevision) { lyr.loading = false; paint(); } }
  }
  async function lookupPhoneLyrics() {
    if (!lyricsOn || mediaSource !== 'PHONE_LOCAL' || !phoneTrack(phoneMedia) || lyr.loading) return;
    const revision = ++lyricsRevision, track = phoneTrack(phoneMedia);
    lyr.loading = true; paint();
    try {
      const result = await localMedia.lookupLyrics();
      if (revision !== lyricsRevision || mediaSource !== 'PHONE_LOCAL' || track !== phoneTrack(phoneMedia)) return;
      lyr.at = Date.now(); lyr.clockAt = performance.now();
      lyr.data = {...result, phone_key: track, source_id: 'PHONE_LOCAL', duration: (phoneMedia.duration_ms || 0) / 1000,
        position: (phoneMedia.position_projected_ms ?? phoneMedia.position_ms ?? 0) / 1000,
        playing: phoneMedia.playback_state === 'playing', advancing: true, rate: phoneMedia.playback_rate || 1, _at: lyr.at};
      if (result.state === 'synced') pushLook(true);
    } catch { if (revision === lyricsRevision) lyr.data = {state: 'unavailable'}; }
    finally { if (revision === lyricsRevision) { lyr.loading = false; paint(); } }
  }
  let lookKey = '', lookTimer = 0;
  const say = text => window.AxxLyricStudio?.setWidgetStatus?.(text);
  /** Hands the chosen look (style, palette, typeface and the poster of every phrase) to the home-screen widget, and tells the Studio what happened. */
  function pushLook(force = false) {
    clearTimeout(lookTimer);
    lookTimer = setTimeout(async () => {
      if (typeof transport?.updateWidgets !== 'function') { say('Widget: esta versión de la app no controla el widget.'); return; }
      if (!lyricsOn) { say('Widget: las letras están desactivadas. Actívalas en «Tus widgets».'); return; }
      if ((!binding && mediaSource !== 'PHONE_LOCAL') || !window.AxxLyricStudio) { say('Widget: enlaza tu PC para recibir la letra.'); return; }
      const poster = window.AxxLyricStudio.snapshot(lyr.data), look = poster || window.AxxLyricStudio.snapshot({lines: [{at: 0, text: 'x'}]});
      const payload = look && {...look, trackKey: poster && lyr.data?.track_key ? lyr.data.track_key : '', chunks: poster ? look.chunks : []};
      if (!payload) return;
      const key = JSON.stringify([payload.trackKey, payload.style, payload.palette, payload.font, payload.weight, payload.chunks.length, payload.reduced]);
      if (key === lookKey && !force) return;
      lookKey = key;
      try {
        let result = await transport.updateWidgets({lyricsLook: payload});
        if (result?.lyricsLook === 'lyrics_off') {                    // the phone's own switch was off while the app's was on: bring them together and send again
          await transport.setLyricsEnabled?.({enabled: true}); result = await transport.updateWidgets({lyricsLook: payload});
        }
        if (result?.lyricsLook !== 'applied') { lookKey = ''; say('Widget: no se pudo aplicar el estilo.'); return; }
        const when = new Date().toLocaleTimeString('es', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
        say(!result.placed ? `Widget: estilo guardado (${when}), pero no hay ningún widget «Axx · Letra» en tu pantalla de inicio.`
          : payload.chunks.length ? `Widget: estilo aplicado a ${result.placed} widget${result.placed > 1 ? 's' : ''} (${when}).`
          : `Widget: paleta y tipografía aplicadas (${when}); el cartel llega cuando haya letra sincronizada.`);
      } catch (error) { lookKey = ''; say('Widget: ' + (error?.message || 'no se pudo aplicar el estilo.')); }
    }, force ? 0 : 250);
  }
  // the phone's native switch follows the app's: a look is never silently dropped because the two disagreed
  function syncNativeLyrics() {
    if (typeof transport?.getLyricsEnabled !== 'function' || typeof transport?.setLyricsEnabled !== 'function') return;
    Promise.resolve(transport.getLyricsEnabled()).then(r => { if (r && r.enabled !== lyricsOn) return transport.setLyricsEnabled({enabled: lyricsOn}); }).then(() => { if (lyricsOn) pushLook(true); }).catch(() => {});
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden && lyricsOn) { void refreshLyrics(true); pushLook(); } });
  window.addEventListener('axxLyricLook', pushLook);
  // Automatic: when a song with a synchronized lyric starts playing and the app is in front, the animated lyric opens by itself (once per song; closing it keeps it closed for that song).
  let autoOn = read(KEYS.auto, true) !== false, autoShown = '';
  function maybeAutoOpen() {
    const d = lyr.data;
    if (!autoOn || !lyricsOn || document.hidden || !window.AxxLyricStudio || window.AxxLyricStudio.isOpen() || !d || d.state !== 'synced' || !d.lines?.length || !d.playing || d.track_key === autoShown) return;
    if (document.querySelector('dialog[open]')) return;                                 // never on top of another dialog the person is using
    autoShown = d.track_key;
    window.AxxLyricStudio.open({getData: () => lyr.data, live: true});
  }
  setInterval(() => { if (!document.hidden && lyricsOn) { void refreshLyrics(); paintLyricsLines(); } }, 600);

  const RENDER = {lyrics: renderLyrics, agents: renderAgents, music: renderMusic, usage: renderUsage, ambient: renderAmbient, telegram: renderTelegram, approvals: renderApprovals, pc: renderPc, touchpad: renderTouchpad, chat: renderChat, tasks: renderTasks, files: renderFiles, ollama: renderOllama, spaces: renderSpaces, acts: renderActs, assistance: renderAssistance};

  function paint() {
    const known = new Set(catalog().map(item => item.id));
    const cards = layout.filter(id => known.has(id)).map(id => id.startsWith('agent:') ? renderAgent(id.slice(6)) : RENDER[id]?.()).filter(Boolean);
    host.replaceChildren(...(cards.length ? cards : [el('p', 'widget-note', 'No hay widgets. Usa “Añadir o quitar widgets”.')]));
    const serverWidgets = layout.some(id => !LOCAL.some(([local]) => local === id));
    status.textContent = !binding ? (mediaSource === 'PHONE_LOCAL' ? 'La música del teléfono funciona sin PC; los demás widgets pueden necesitar enlace.' : 'Enlaza tu PC para ver tus widgets.')
      : !supported && online && serverWidgets ? 'Actualiza Axx en tu PC para ver los widgets con datos del PC.'
      : !online && boardAt ? `Sin conexión · datos de ${age(boardAt)}` : online && !board && supported ? (loading ? 'Consultando tu PC…' : 'Esperando datos de la PC…') : '';
    if (dialog?.open) paintEditor();
  }

  function pushNative(force) {
    if (typeof transport?.updateWidgets !== 'function' || !board || !binding) return;
    const payload = {version: 1, hidden: hideBalances, pc_name: board.pc_name || '',
      omnis: board.omnis || undefined,
      ollama: board.ollama || undefined,
      spaces: board.spaces || undefined,
      acts: board.acts || undefined,
      assistance: board.assistance || undefined,
      provider_usage: board.provider_usage || undefined,
      agents: board.agents.map(agent => ({
      provider: agent.provider, name: agent.name, color: agent.color, plan: agent.plan, connection: agent.connection, stale: agent.stale === true, checked_at: agent.checked_at,
      windows: agent.windows.map(win => ({label: win.label, remaining_percent: win.remaining_percent, remaining_amount: win.remaining_amount, resets_at: win.resets_at, expired: win.expired === true}))}))};
    const key = JSON.stringify(payload);
    if (!force && key === nativeKey && Date.now() - nativeAt < 60000) return;
    nativeKey = key; nativeAt = Date.now();
    Promise.resolve(transport.updateWidgets({snapshot: payload})).catch(() => { nativeKey = ''; });
  }
  // The chat widget on the home screen shows the last few messages; hidden mode keeps them off it.
  function pushChat(force) {
    if (typeof transport?.updateWidgets !== 'function' || !summary.chat || !binding) return;
    const chat = summary.chat, payload = {version: 1, hidden: hideBalances, available: chat.available !== false, reason: chat.reason || null, conversation_id: summary.conversationId || null,
      messages: Array.isArray(chat.recent) ? chat.recent.map(m => ({role: m.role, text: m.text, at: m.at})) : []};
    const key = JSON.stringify(payload);
    if (!force && key === chatKey && Date.now() - chatAt < 60000) return;
    chatKey = key; chatAt = Date.now();
    Promise.resolve(transport.updateWidgets({chat: payload})).catch(() => { chatKey = ''; });
  }
  function clearAll() {
    epoch++; lyr = {data: null, at: 0, loading: false}; board = null; boardAt = 0; nativeKey = ''; chatKey = ''; summary = {chat: null, tasks: null}; files = null; filesAt = 0; inputActive = false;
    try { localStorage.removeItem(KEYS.cache); } catch { /* nothing cached */ }
    if (typeof transport?.updateWidgets === 'function') Promise.resolve(transport.updateWidgets({clear: true})).catch(() => {});
    paint();
  }

  async function refreshFiles(force = false) {
    if (!online || !binding || filesLoading || !layout.includes('files') || (!force && files && Date.now() - filesAt < FRESH_MS)) return;
    const mine = epoch; filesLoading = true;
    try {
      const response = await transport.request({path: '/v1/files/status', method: 'GET', expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint});
      const data = response?.data;
      if (mine !== epoch || !data || typeof data !== 'object') return;
      files = {read: data.permissions?.read === true, write: data.permissions?.write === true,
        active: (Array.isArray(data.transfers) ? data.transfers : []).filter(item => !['completed', 'cancelled', 'failed'].includes(item?.state)).length};
      filesAt = Date.now();
    } catch { if (mine === epoch) files = null; }
    finally { filesLoading = false; if (mine === epoch) paint(); }
  }
  async function refresh(force = false) {
    void refreshFiles(force);
    if (!supported || !online || !binding || loading || (!force && board && Date.now() - boardAt < FRESH_MS)) return;
    const mine = epoch; let failed = false; loading = true; paint();
    try {
      const response = await transport.request({path: '/v1/widgets' + (force ? '?refresh=1' : ''), method: 'GET', expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint});
      if (mine !== epoch) return;
      if (!validBoard(response?.data)) throw new Error('Invalid widgets');
      board = response.data; boardAt = Date.now();
      write(KEYS.cache, {device_id: binding.device_id, fingerprint: binding.fingerprint, at: boardAt, board});
      pushNative(force);
    } catch {
      failed = true;
    } finally {
      loading = false; paint();
      if (failed && mine === epoch) status.textContent = 'No se pudo actualizar. Se muestra el último dato recibido.';
    }
  }

  // Repainting replaces the clicked button, so keyboard and screen-reader focus returns to the same control.
  function save(next, id, act) {
    layout = cleanLayout(next); write(KEYS.layout, layout); paint();
    if (layout.includes('files')) void refreshFiles();
    const row = dialog?.open && id ? [...dialog.querySelectorAll('.widget-pick')].find(item => item.dataset.id === id) : null;
    const target = row?.querySelector(`[data-act="${act}"]:not(:disabled)`) || row?.querySelector('[data-act="toggle"]');
    target?.focus();
  }
  function paintEditor() {
    const list = dialog.querySelector('.widget-pick-list'); list.replaceChildren();
    for (const item of catalog()) {
      const at = layout.indexOf(item.id), row = el('div', 'widget-pick'); row.dataset.id = item.id; if (item.provider) row.dataset.provider = item.provider;
      const copy = el('div', 'widget-pick-copy'); copy.append(el('span', 'widget-dot'), el('strong', '', item.title), el('small', 'widget-note', at >= 0 ? `Posición ${at + 1}${sizes[item.id] ? ' · compacto' : ''}` : 'No está en tu pantalla'));
      const toggle = el('button', '', at >= 0 ? 'Quitar' : 'Añadir'); toggle.type = 'button'; toggle.setAttribute('aria-label', `${at >= 0 ? 'Quitar' : 'Añadir'} widget ${item.title}`);
      toggle.dataset.act = 'toggle';
      toggle.addEventListener('click', () => save(at >= 0 ? layout.filter(id => id !== item.id) : [...layout, item.id], item.id, 'toggle'));
      row.append(copy, toggle);
      if (at >= 0) {
        const compact = sizes[item.id] === 'compact', size = el('button', 'widget-move', compact ? 'Normal' : 'Compacto'); size.type = 'button'; size.dataset.act = 'size';
        size.setAttribute('aria-label', `${compact ? 'Tamaño normal' : 'Tamaño compacto'} del widget ${item.title}`); size.setAttribute('aria-pressed', String(compact));
        size.addEventListener('click', () => { if (compact) delete sizes[item.id]; else sizes[item.id] = 'compact'; write(KEYS.sizes, sizes); paint(); dialog.querySelector(`[data-id="${item.id}"] [data-act="size"]`)?.focus(); });
        row.append(size);
        if (['ollama', 'spaces', 'acts', 'assistance'].includes(item.id)) {
          const sizeSelect = el('select', 'widget-move'); sizeSelect.setAttribute('aria-label', 'Tamaño de widget ' + item.title);
          for (const [value, label] of [['regular', 'Normal'], ['compact', 'Compacto'], ['medium', 'Mediano'], ['extended', 'Extendido']]) { const opt = el('option', '', label); opt.value = value; sizeSelect.append(opt); }
          sizeSelect.value = sizes[item.id] || 'regular';
          sizeSelect.addEventListener('change', () => { if (sizeSelect.value === 'regular') delete sizes[item.id]; else sizes[item.id] = sizeSelect.value; write(KEYS.sizes, sizes); paint(); });
          row.append(sizeSelect);
        }
        for (const [label, delta, text] of [['Subir', -1, '↑'], ['Bajar', 1, '↓']]) {
          const move = el('button', 'widget-move', text); move.type = 'button'; move.setAttribute('aria-label', `${label} widget ${item.title}`);
          move.disabled = at + delta < 0 || at + delta >= layout.length; move.dataset.act = label;
          move.addEventListener('click', () => { const next = [...layout]; [next[at], next[at + delta]] = [next[at + delta], next[at]]; save(next, item.id, label); });
          row.append(move);
        }
      }
      if (item.id.startsWith('agent:')) {
        const prov = item.id.slice(6), pref = agentPref(prov);
        const customBox = el('details', 'widget-customizer');
        customBox.append(el('summary', '', 'Personalizar ' + item.title));
        const colSel = el('select'); colSel.setAttribute('aria-label', 'Color de ' + item.title);
        for (const [hex, name] of AGENT_COLORS) { const o = el('option', '', name); o.value = hex; colSel.append(o); }
        colSel.value = pref.color;
        colSel.addEventListener('change', () => saveAgentPref(prov, {color: colSel.value}));
        const denSel = el('select'); denSel.setAttribute('aria-label', 'Densidad de ' + item.title);
        for (const [val, name] of [['regular', 'Normal'], ['compact', 'Compacto'], ['detailed', 'Detallado']]) { const o = el('option', '', name); o.value = val; denSel.append(o); }
        denSel.value = pref.density;
        denSel.addEventListener('change', () => saveAgentPref(prov, {density: denSel.value}));
        customBox.append(colSel, denSel);
        for (const [k, txt] of [['showPlan', 'Plan'], ['showReset', 'Reinicio'], ['showAge', 'Antigüedad']]) {
          const lb = el('label', 'widgets-hide'), cb = el('input'); cb.type = 'checkbox'; cb.checked = pref[k];
          cb.addEventListener('change', () => saveAgentPref(prov, {[k]: cb.checked}));
          lb.append(cb, ' ' + txt); customBox.append(lb);
        }
        row.append(customBox);
      }
      if (item.id === 'acts') {
        const pref = customPrefs && typeof customPrefs.acts === 'object' ? customPrefs.acts : {};
        const customBox = el('details', 'widget-customizer');
        customBox.append(el('summary', '', 'Personalizar Acts'));
        const colSel = el('select'); colSel.setAttribute('aria-label', 'Color de Acts');
        for (const [hex, name] of AGENT_COLORS) { const o = el('option', '', name); o.value = hex; colSel.append(o); }
        colSel.value = typeof pref.color === 'string' ? pref.color : '';
        colSel.addEventListener('change', () => { if (!customPrefs || typeof customPrefs !== 'object') customPrefs = {}; customPrefs.acts = {...(customPrefs.acts || {}), color: colSel.value}; write(KEYS.custom, customPrefs); paint(); });
        const denSel = el('select'); denSel.setAttribute('aria-label', 'Densidad de Acts');
        for (const [value, label] of [['compact', 'Compacto'], ['regular', 'Normal'], ['detailed', 'Detallado']]) { const o = el('option', '', label); o.value = value; denSel.append(o); }
        denSel.value = pref.density || 'regular';
        denSel.addEventListener('change', () => { if (!customPrefs || typeof customPrefs !== 'object') customPrefs = {}; customPrefs.acts = {...(customPrefs.acts || {}), density: denSel.value}; write(KEYS.custom, customPrefs); paint(); });
        const featuredSel = el('select'); featuredSel.setAttribute('aria-label', 'Act destacado'); featuredSel.dataset.actsFeatured = 'true';
        const actOptions = board?.acts?.state === 'available' && Array.isArray(board.acts.acts) ? board.acts.acts.filter(act => act && typeof act.act_id === 'string') : [];
        for (const [value, label] of [['', 'Ninguno'], ...actOptions.map(act => [act.act_id, `${act.name || act.act_id}${act.role ? ' · ' + act.role : ''}`])]) { const o = el('option', '', label); o.value = value; featuredSel.append(o); }
        featuredSel.value = typeof pref.featured === 'string' && actOptions.some(act => act.act_id === pref.featured) ? pref.featured : '';
        featuredSel.addEventListener('change', () => {
          if (!customPrefs || typeof customPrefs !== 'object') customPrefs = {};
          customPrefs.acts = {...(customPrefs.acts || {}), featured: featuredSel.value};
          write(KEYS.custom, customPrefs); paint();
          dialog?.querySelector('[data-acts-featured]')?.focus();
        });
        customBox.append(colSel, denSel, featuredSel);
        row.append(customBox);
      }
      list.append(row);
    }
  }
  const PINS = [['agents', 'Añadir widget de agentes al inicio', 'Planes de Claude, Codex y Antigravity con su antigüedad.'],
    ['codex', 'Añadir Codex al inicio', 'Widget individual de Codex con su cuota, plan y color personalizado.'],
    ['claude', 'Añadir Claude Code al inicio', 'Widget individual de Claude Code con su cuota, plan y color personalizado.'],
    ['antigravity', 'Añadir Antigravity al inicio', 'Widget individual de Antigravity con su cuota, plan y color personalizado.'],
    ['omnis', 'Añadir OMNIS al inicio', 'Widget individual de OMNIS con estado autónomo, misiones y perfil.'],
    ['usage', 'Añadir Consumo de IA al inicio', 'Gasto estimado del router por proveedor en 30 días.'],
    ['touchpad', 'Añadir ratón al inicio', 'Cruceta, clics y scroll que funcionan sin abrir la app; incluye un botón al touchpad a pantalla completa.'],
    ['keyboard', 'Añadir teclado al inicio', 'Teclas, atajos (copiar, pegar, deshacer, Alt+Tab, escritorio) y un botón para escribir texto en el PC con el teclado o el dictado del teléfono.'],
    ['chat', 'Añadir chat al inicio', 'Los últimos mensajes: escribe o dicta desde el inicio, sin abrir la app, y mira la respuesta de Axx en el widget.'],
    ['avatar', 'Añadir la forma de Axx al inicio', 'Mira su forma, color y acabado y cámbialos desde el inicio; la PC aplica y confirma cada cambio.'],
    ['status', 'Añadir «Ahora» al inicio', 'Qué suena en tu PC, si Telegram está activo y cuántas aprobaciones esperan, con su antigüedad.'],
    ['telegram', 'Añadir Telegram al inicio', 'Estado del canal de Telegram de Axx: cuenta, bot, proceso y mensajes. No muestra chats.'],
    ['lyrics', 'Añadir la letra al inicio', 'La letra sincronizada de lo que suena en el Notch de la PC, línea a línea. Solo si activas «Mostrar la letra» y el Notch tiene sus letras activadas.'],
    ['ambient', 'Añadir transcripción al inicio', 'Muestra texto durante una sesión autorizada. El launcher podría conservar el último texto si la app se cierra inesperadamente.'],
    ['media', 'Añadir la música al inicio', 'Qué suena en tu PC con anterior, pausa, siguiente y volumen (usa el control aprobado del teléfono).']];
  function openEditor() {
    if (!dialog) {
      dialog = el('dialog', 'widgets-dialog'); dialog.setAttribute('aria-labelledby', 'widgets-dialog-title');
      const heading = el('header', 'sheet-heading'), title = el('h2', '', 'Tus widgets'); title.id = 'widgets-dialog-title';
      const close = el('button', '', '×'); close.type = 'button'; close.setAttribute('aria-label', 'Cerrar widgets'); close.addEventListener('click', () => dialog.close());
      heading.append(title, close);
      const reset = el('button', '', 'Restablecer widgets'); reset.type = 'button'; reset.addEventListener('click', () => { sizes = {}; write(KEYS.sizes, sizes); save(DEFAULT_LAYOUT); });
      const options = el('div', 'widgets-options');
      const option = (text, checked, onChange) => { const label = el('label', 'widgets-hide'), box = el('input'); box.type = 'checkbox'; box.checked = checked; box.addEventListener('change', () => onChange(box.checked)); label.append(box, ' ' + text); options.append(label); };
      option('Tomar control al abrir el touchpad', acquireOnOpen, value => { acquireOnOpen = value; write(KEYS.acquire, value); });
      option('Ocultar saldos y mensajes en los widgets de inicio', hideBalances, value => { hideBalances = value; write(KEYS.hidden, value); pushNative(true); pushChat(true); });
      option('Mostrar letras sincronizadas en el widget Letra', lyricsOn, value => setLyrics(value));
      if (localMedia?.lookupLyrics) option('Buscar automáticamente letras del teléfono en LRCLIB (envía título, artista, álbum y duración)', localLookup, value => {
        localLookup = value; write(KEYS.localLookup, value); autoLookupKey = '';
        if (value) void refreshPhoneMedia();
        else { lyricsRevision++; void localMedia.cancelLyrics?.().catch(() => {}); lyr.loading = false; paint(); }
      });
      option('Abrir la letra animada sola cuando suene una canción', autoOn, value => { autoOn = value; write(KEYS.auto, value); if (value) maybeAutoOpen(); });
      if (typeof transport?.setWidgetTheme === 'function') {
        const label = el('label', 'widgets-hide'), select = el('select'); select.setAttribute('aria-label', 'Aspecto de los widgets de inicio');
        for (const [value, text] of [['auto', 'Automático (como el teléfono)'], ['light', 'Claro'], ['dark', 'Oscuro']]) { const item = el('option', '', text); item.value = value; select.append(item); }
        Promise.resolve(transport.getWidgetTheme?.()).then(result => { if (result?.mode) select.value = result.mode; }).catch(() => {});
        select.addEventListener('change', async () => { try { await transport.setWidgetTheme({mode: select.value}); } catch { select.value = 'auto'; } });
        label.append('Aspecto de los widgets de inicio ', select); options.append(label);
      }
      const home = el('div', 'widgets-home'), homeNote = el('p', 'hint');
      if (typeof transport?.pinWidget === 'function') {
        for (const [kind, label, description] of PINS) {
          const pin = el('button', '', label); pin.type = 'button'; pin.dataset.pin = kind;
          pin.addEventListener('click', async () => {
            pin.disabled = true;
            try { const result = await transport.pinWidget({kind}); if (kind === 'agents' || kind === 'status' || kind === 'telegram' || kind === 'media') pushNative(true); homeNote.textContent = result?.requested ? 'Confirma el widget en tu pantalla de inicio.' : 'Ya está en tu inicio; se actualizó.'; }
            catch (error) { homeNote.textContent = error?.message || 'Tu pantalla de inicio no permite añadirlo desde Axx.'; }
            finally { pin.disabled = false; }
          });
          home.append(pin, el('p', 'hint', description));
        }
        homeNote.textContent = 'Los widgets de Android solo reciben toques, no arrastres: por eso el ratón es una cruceta con clics y scroll, y el touchpad con deslizamiento está a pantalla completa. Cada botón pide el control a la PC, envía la orden y lo suelta.'; home.append(homeNote);
      } else { homeNote.textContent = 'Los widgets de inicio llegan con una versión nueva de la app de Android.'; home.append(homeNote); }
      dialog.append(heading, el('p', 'hint', 'Elige qué ver, su tamaño y el orden. Los datos del PC son de lectura; el touchpad usa el control que apruebes en la PC.'), el('div', 'widget-pick-list'), reset, options, home);
      document.body.append(dialog);
    }
    paintEditor(); dialog.showModal();
  }

  // ---- launch from home-screen widgets ----
  function runPending() {
    if (!pendingTarget || !online) return;
    const target = pendingTarget; pendingTarget = ''; clearTimeout(launchTimer);
    if (target === 'chat') { goTo('chat'); document.getElementById('draft')?.focus(); return; }
    goTo('pc');
    if (target === 'touchpad') openControl('pad');
  }
  async function takeLaunchTarget() {
    if (typeof transport?.launchTarget !== 'function') return;
    let target = '';
    try { target = (await transport.launchTarget())?.target; } catch { return; }
    if (!LAUNCH_TARGETS.includes(target)) return;
    pendingTarget = target; clearTimeout(launchTimer);
    // Wait for the first authenticated snapshot; if the PC is unreachable, land on the PC pane and say why.
    launchTimer = setTimeout(() => { if (pendingTarget && !online) { pendingTarget = ''; goTo('pc'); status.textContent = 'Sin conexión con la PC: el widget no pudo abrir su función.'; } }, 8000);
    runPending();
  }

  const cached = read(KEYS.cache, null);
  Promise.resolve(transport?.profile?.()).then(profile => {
    if (!profile?.paired) return;
    binding = {device_id: profile.device_id, fingerprint: profile.fingerprint};
    syncNativeLyrics();
    if (cached?.device_id === binding.device_id && cached?.fingerprint === binding.fingerprint && validBoard(cached.board) && Number.isFinite(cached.at)) { board = cached.board; boardAt = cached.at; }
    paint();
  }).catch(() => {}).finally(() => void takeLaunchTarget());
  window.addEventListener('axxLaunchTarget', () => void takeLaunchTarget());
  window.addEventListener('axxSnapshot', event => {
    const detail = event.detail || {};
    if (binding && (binding.device_id !== detail.device_id || binding.fingerprint !== detail.fingerprint)) clearAll();
    binding = {device_id: detail.device_id, fingerprint: detail.fingerprint}; scopes = Array.isArray(detail.scopes) ? detail.scopes : [];
    supported = detail.capabilities?.widgets === true; online = true;
    const tasks = detail.tasks, states = tasks?.states || {};
    summary = {conversationId: typeof detail.conversation_id === 'string' ? detail.conversation_id : null, chat: detail.chat && typeof detail.chat === 'object' ? detail.chat : null,
      tasks: tasks ? {total: Number(tasks.total) || 0, active: ACTIVE_TASKS.reduce((sum, key) => sum + (Number(states[key]) || 0), 0), waiting: Number(states.awaiting_approval) || 0, latest: Array.isArray(tasks.latest) ? tasks.latest : []} : null};
    pushChat(false);
    if (supported) void refresh(); else { paint(); void refreshFiles(); }
    runPending();
  });
  window.addEventListener('axxOffline', () => { online = false; inputActive = false; paint(); });
  window.addEventListener('axxInputActive', event => { inputActive = event.detail?.active === true; paint(); });
  document.getElementById('forget')?.addEventListener('click', () => { binding = null; supported = false; online = false; scopes = []; pendingTarget = ''; clearAll(); }, true);
  document.getElementById('widgets-edit').addEventListener('click', openEditor);
  document.getElementById('widgets-refresh')?.addEventListener('click', () => void refresh(true));
  document.querySelector('[data-pane=pc]')?.addEventListener('click', () => void refresh());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { void refresh(); void refreshPhoneMedia(); } });
  if (localMedia) {
    void refreshPhoneMedia();
    Promise.resolve(localMedia.addListener?.('mediaChanged', () => void refreshPhoneMedia())).catch(() => {});
  }
  setInterval(() => { if (!document.hidden && !document.getElementById('pane-pc')?.hidden) void refresh(); }, 30000);
  setInterval(() => { if (!document.hidden) void refreshAmbient(); }, 2000);
  paint();
})();
