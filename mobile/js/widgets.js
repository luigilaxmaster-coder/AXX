/* Phone widget board: read-only PC state as cards you choose and order. The layout is a local
 * preference; the data comes from GET /v1/widgets and is never invented while offline. */
(() => {
  'use strict';
  const transport = window.Capacitor?.Plugins?.AxxTransport, host = document.getElementById('widgets-board');
  if (!host) return;
  const LAYOUT_KEY = 'axx.mobile.widgets.v1', CACHE_KEY = 'axx.mobile.widgets.cache.v1', HIDE_KEY = 'axx.mobile.widgets.hidden';
  const DEFAULT_LAYOUT = ['agents', 'telegram', 'approvals'], MAX_WIDGETS = 12, FRESH_MS = 45000, ID = /^[a-z]+(:[a-z]+)?$/;
  const PROVIDERS = ['claude', 'codex', 'antigravity'];
  const FALLBACK_CATALOG = [['agent:claude', 'Claude Code'], ['agent:codex', 'Codex'], ['agent:antigravity', 'Antigravity'],
    ['agents', 'Mis agentes'], ['music', 'Música'], ['telegram', 'Telegram'], ['approvals', 'Aprobaciones'], ['pc', 'Mi PC']].map(([id, title]) => ({id, title, kind: id.split(':')[0], provider: id.split(':')[1]}));
  const STATE_TEXT = {connected: 'Conectado', reachable: 'CLI disponible', reported: 'Estado recibido', disconnected: 'Sin sesión', unknown: 'Sin sincronizar'};
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined) node.textContent = text; return node; };
  const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
  const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* quota: the preference stays in memory */ } };
  const status = document.getElementById('widgets-status');
  let layout = cleanLayout(read(LAYOUT_KEY, DEFAULT_LAYOUT)), hideBalances = read(HIDE_KEY, false) === true;
  let board = null, boardAt = 0, binding = null, supported = false, online = false, loading = false, epoch = 0, scopes = [];
  let nativeKey = '', nativeAt = 0, dialog = null;

  function cleanLayout(value) {
    const seen = new Set();
    return (Array.isArray(value) ? value : DEFAULT_LAYOUT).filter(id => typeof id === 'string' && ID.test(id) && !seen.has(id) && seen.add(id)).slice(0, MAX_WIDGETS);
  }
  const catalog = () => board?.catalog?.length ? board.catalog.filter(item => item && ID.test(item.id) && typeof item.title === 'string') : FALLBACK_CATALOG;
  const age = ms => {
    const minutes = Math.max(0, Math.round((Date.now() - ms) / 60000));
    return minutes < 1 ? 'ahora' : minutes < 60 ? `hace ${minutes} min` : minutes < 1440 ? `hace ${Math.round(minutes / 60)} h` : `hace ${Math.round(minutes / 1440)} d`;
  };
  const percent = value => `${Math.round(value * 10) / 10}%`;
  const validBoard = data => data && Number.isInteger(data.widgets_version) && data.widgets_version >= 1 && Array.isArray(data.agents)
    && data.agents.every(agent => PROVIDERS.includes(agent?.provider) && Array.isArray(agent.windows));

  function head(card, title, chipText) {
    const row = el('div', 'widget-head'), name = el('strong', 'widget-title', title);
    row.append(el('span', 'widget-dot'), name);
    if (chipText) row.append(el('span', 'widget-chip', chipText));
    card.append(row);
  }
  function note(card, text) { card.append(el('p', 'widget-note', text)); }
  function widgetShell(kind, label, provider) {
    const card = el('article', `widget widget-${kind}`);
    card.dataset.kind = kind; card.setAttribute('aria-label', label);
    if (provider) card.dataset.provider = provider;
    return card;
  }

  function agentRows(card, agent) {
    if (!agent.windows.length) {
      note(card, agent.connection === 'disconnected' ? 'Sin sesión iniciada en la PC.' : agent.connection === 'unknown' ? 'Sin datos del cliente todavía.' : 'El cliente no informó cuotas numéricas.');
      return;
    }
    for (const win of agent.windows) {
      const hasPercent = Number.isFinite(win.remaining_percent), suffix = win.disabled ? 'deshabilitada' : win.expired ? 'último saldo' : 'disponible';
      const line = el('div', 'widget-line');
      line.append(el('span', '', win.label), el('strong', '', hasPercent ? `${percent(win.remaining_percent)} · ${suffix}` : `${Number(win.remaining_amount).toLocaleString('es')} · ${suffix}`));
      card.append(line);
      if (hasPercent) {
        const meter = el('meter'); meter.min = 0; meter.max = 100; meter.value = win.remaining_percent;
        meter.setAttribute('aria-label', `${agent.name} · ${win.label}`); card.append(meter);
      }
      if (Number.isFinite(win.resets_at)) card.append(el('small', 'widget-note', 'Reinicia ' + new Date(win.resets_at * 1000).toLocaleString('es', {weekday: 'short', hour: '2-digit', minute: '2-digit'})));
    }
  }
  function renderAgent(provider) {
    const agent = board?.agents.find(item => item.provider === provider);
    const card = widgetShell('agent', agent?.name || provider, provider);
    if (!agent) { head(card, provider === 'claude' ? 'Claude Code' : provider === 'codex' ? 'Codex' : 'Antigravity'); note(card, 'Esperando datos de la PC.'); return card; }
    head(card, agent.name, agent.stale ? 'Dato anterior' : STATE_TEXT[agent.connection] || STATE_TEXT.unknown);
    if (agent.plan) card.append(el('small', 'widget-note', `Plan ${agent.plan}`));
    agentRows(card, agent);
    if (Number.isFinite(agent.checked_at)) card.append(el('small', 'widget-note', `Cliente · ${age(agent.checked_at * 1000)}`));
    return card;
  }
  function renderAgents() {
    const card = widgetShell('agents', 'Mis agentes');
    head(card, 'Mis agentes');
    const grid = el('div', 'widget-trio');
    for (const provider of PROVIDERS) {
      const agent = board?.agents.find(item => item.provider === provider), first = agent?.windows.find(win => Number.isFinite(win.remaining_percent));
      const cell = el('div', 'widget-cell'); cell.dataset.provider = provider;
      const name = el('span', 'widget-cell-name'); name.append(el('span', 'widget-dot'), agent?.name || provider);
      cell.append(name, el('strong', 'widget-big', first ? percent(first.remaining_percent) : '—'));
      if (first) { const meter = el('meter'); meter.min = 0; meter.max = 100; meter.value = first.remaining_percent; meter.setAttribute('aria-label', `${agent.name} · ${first.label}`); cell.append(meter); }
      cell.append(el('small', 'widget-note', agent ? (agent.stale ? 'Dato anterior' : first ? first.label : STATE_TEXT[agent.connection]) : 'Sin datos'));
      grid.append(cell);
    }
    card.append(grid);
    return card;
  }
  function renderMusic() {
    const card = widgetShell('music', 'Música'), data = board?.media;
    const chips = {playing: 'Reproduciendo', paused: 'En pausa', idle: 'Sin reproducción', hidden: 'Privado', unavailable: 'Sin datos del PC'};
    head(card, 'Música', data && chips[data.state]);
    if (!data) note(card, 'Esperando datos de la PC.');
    else if (data.state === 'playing' || data.state === 'paused') {
      card.append(el('strong', 'widget-track', data.title));
      if (data.app) note(card, data.app);
      if (Number.isFinite(data.updated_at)) card.append(el('small', 'widget-note', `Notch · ${age(data.updated_at * 1000)}`));
    } else note(card, data.state === 'hidden' ? 'Oculto por la privacidad del Notch.' : data.state === 'idle' ? 'Ningún reproductor activo en la PC.' : 'El Notch de la PC no está informando.');
    return card;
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
    const open = el('button', 'widget-action', 'Ver acciones'); open.type = 'button';
    open.addEventListener('click', () => document.querySelector('[data-pane=work]')?.click());
    card.append(open);
    return card;
  }
  function renderPc() {
    const card = widgetShell('pc', 'Mi PC');
    head(card, board?.pc_name || document.getElementById('pc-name')?.textContent || 'Mi PC', online ? 'En línea' : 'Sin conexión');
    note(card, `Permisos concedidos: ${scopes.length}`);
    if (boardAt) card.append(el('small', 'widget-note', `Datos ${age(boardAt)}`));
    return card;
  }
  const RENDER = {agents: renderAgents, music: renderMusic, telegram: renderTelegram, approvals: renderApprovals, pc: renderPc};

  function paint() {
    const known = new Set(catalog().map(item => item.id));
    const cards = layout.filter(id => known.has(id)).map(id => id.startsWith('agent:') ? renderAgent(id.slice(6)) : RENDER[id]?.()).filter(Boolean);
    host.replaceChildren(...(cards.length ? cards : [el('p', 'widget-note', 'No hay widgets. Usa “Añadir o quitar widgets”.')]));
    status.textContent = !binding ? 'Enlaza tu PC para ver tus widgets.'
      : !supported && online ? 'Actualiza Axx en tu PC para usar widgets.'
      : !online && boardAt ? `Sin conexión · datos de ${age(boardAt)}` : online && !board ? (loading ? 'Consultando tu PC…' : 'Esperando datos de la PC…') : '';
    if (dialog?.open) paintEditor();
  }

  function pushNative(force) {
    if (typeof transport?.updateWidgets !== 'function' || !board || !binding) return;
    const payload = {version: 1, hidden: hideBalances, pc_name: board.pc_name || '', agents: board.agents.map(agent => ({
      provider: agent.provider, name: agent.name, color: agent.color, plan: agent.plan, connection: agent.connection, stale: agent.stale === true, checked_at: agent.checked_at,
      windows: agent.windows.map(win => ({label: win.label, remaining_percent: win.remaining_percent, remaining_amount: win.remaining_amount, resets_at: win.resets_at, expired: win.expired === true}))}))};
    const key = JSON.stringify(payload);
    if (!force && key === nativeKey && Date.now() - nativeAt < 60000) return;
    nativeKey = key; nativeAt = Date.now();
    Promise.resolve(transport.updateWidgets({snapshot: payload})).catch(() => { nativeKey = ''; });
  }
  function clearAll() {
    epoch++; board = null; boardAt = 0; nativeKey = '';
    try { localStorage.removeItem(CACHE_KEY); } catch { /* nothing cached */ }
    if (typeof transport?.updateWidgets === 'function') Promise.resolve(transport.updateWidgets({clear: true})).catch(() => {});
    paint();
  }

  async function refresh(force = false) {
    if (!supported || !online || !binding || loading || (!force && board && Date.now() - boardAt < FRESH_MS)) return;
    const mine = epoch; let failed = false; loading = true; paint();
    try {
      const response = await transport.request({path: '/v1/widgets' + (force ? '?refresh=1' : ''), method: 'GET', expected_device_id: binding.device_id, expected_fingerprint: binding.fingerprint});
      if (mine !== epoch) return;
      if (!validBoard(response?.data)) throw new Error('Invalid widgets');
      board = response.data; boardAt = Date.now();
      write(CACHE_KEY, {device_id: binding.device_id, fingerprint: binding.fingerprint, at: boardAt, board});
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
    layout = cleanLayout(next); write(LAYOUT_KEY, layout); paint();
    const row = dialog?.open && id ? [...dialog.querySelectorAll('.widget-pick')].find(item => item.dataset.id === id) : null;
    const target = row?.querySelector(`[data-act="${act}"]:not(:disabled)`) || row?.querySelector('[data-act="toggle"]');
    target?.focus();
  }
  function paintEditor() {
    const list = dialog.querySelector('.widget-pick-list'); list.replaceChildren();
    for (const item of catalog()) {
      const at = layout.indexOf(item.id), row = el('div', 'widget-pick'); row.dataset.id = item.id; if (item.provider) row.dataset.provider = item.provider;
      const copy = el('div', 'widget-pick-copy'); copy.append(el('span', 'widget-dot'), el('strong', '', item.title), el('small', 'widget-note', at >= 0 ? `Posición ${at + 1}` : 'No está en tu pantalla'));
      const toggle = el('button', '', at >= 0 ? 'Quitar' : 'Añadir'); toggle.type = 'button'; toggle.setAttribute('aria-label', `${at >= 0 ? 'Quitar' : 'Añadir'} widget ${item.title}`);
      toggle.dataset.act = 'toggle';
      toggle.addEventListener('click', () => save(at >= 0 ? layout.filter(id => id !== item.id) : [...layout, item.id], item.id, 'toggle'));
      row.append(copy, toggle);
      if (at >= 0) for (const [label, delta, text] of [['Subir', -1, '↑'], ['Bajar', 1, '↓']]) {
        const move = el('button', 'widget-move', text); move.type = 'button'; move.setAttribute('aria-label', `${label} widget ${item.title}`);
        move.disabled = at + delta < 0 || at + delta >= layout.length; move.dataset.act = label;
        move.addEventListener('click', () => { const next = [...layout]; [next[at], next[at + delta]] = [next[at + delta], next[at]]; save(next, item.id, label); });
        row.append(move);
      }
      list.append(row);
    }
  }
  function openEditor() {
    if (!dialog) {
      dialog = el('dialog', 'widgets-dialog'); dialog.setAttribute('aria-labelledby', 'widgets-dialog-title');
      const heading = el('header', 'sheet-heading'), title = el('h2', '', 'Tus widgets'); title.id = 'widgets-dialog-title';
      const close = el('button', '', '×'); close.type = 'button'; close.setAttribute('aria-label', 'Cerrar widgets'); close.addEventListener('click', () => dialog.close());
      heading.append(title, close);
      const reset = el('button', '', 'Restablecer widgets'); reset.type = 'button'; reset.addEventListener('click', () => save(DEFAULT_LAYOUT));
      const hide = el('label', 'widgets-hide'), box = el('input'); box.type = 'checkbox'; box.checked = hideBalances;
      box.addEventListener('change', () => { hideBalances = box.checked; write(HIDE_KEY, hideBalances); pushNative(true); });
      hide.append(box, ' Ocultar saldos en el widget de inicio');
      const home = el('div', 'widgets-home'), homeNote = el('p', 'hint');
      if (typeof transport?.pinWidget === 'function') {
        const pin = el('button', '', 'Añadir widget de agentes al inicio'); pin.type = 'button';
        pin.addEventListener('click', async () => {
          pin.disabled = true;
          try { const result = await transport.pinWidget({kind: 'agents'}); pushNative(true); homeNote.textContent = result?.requested ? 'Confirma el widget en tu pantalla de inicio.' : 'Ya está en tu inicio; se actualizó.'; }
          catch (error) { homeNote.textContent = error?.message || 'Tu pantalla de inicio no permite añadirlo desde Axx.'; }
          finally { pin.disabled = false; }
        });
        homeNote.textContent = 'Muestra tus planes en la pantalla de inicio con los últimos datos recibidos y su antigüedad.'; home.append(pin, homeNote);
      } else { homeNote.textContent = 'Los widgets de inicio llegan con una versión nueva de la app de Android.'; home.append(homeNote); }
      dialog.append(heading, el('p', 'hint', 'Elige qué ver y en qué orden. Solo se muestran datos de lectura de tu PC.'), el('div', 'widget-pick-list'), reset, hide, home);
      document.body.append(dialog);
    }
    paintEditor(); dialog.showModal();
  }

  const cached = read(CACHE_KEY, null);
  Promise.resolve(transport?.profile?.()).then(profile => {
    if (!profile?.paired) return;
    binding = {device_id: profile.device_id, fingerprint: profile.fingerprint};
    if (cached?.device_id === binding.device_id && cached?.fingerprint === binding.fingerprint && validBoard(cached.board) && Number.isFinite(cached.at)) { board = cached.board; boardAt = cached.at; }
    paint();
  }).catch(() => {});
  window.addEventListener('axxSnapshot', event => {
    const detail = event.detail || {};
    if (binding && (binding.device_id !== detail.device_id || binding.fingerprint !== detail.fingerprint)) clearAll();
    binding = {device_id: detail.device_id, fingerprint: detail.fingerprint}; scopes = Array.isArray(detail.scopes) ? detail.scopes : [];
    supported = detail.capabilities?.widgets === true; online = true;
    if (supported) void refresh(); else paint();
  });
  window.addEventListener('axxOffline', () => { online = false; paint(); });
  document.getElementById('forget')?.addEventListener('click', () => { binding = null; supported = false; online = false; scopes = []; clearAll(); }, true);
  document.getElementById('widgets-edit').addEventListener('click', openEditor);
  document.getElementById('widgets-refresh')?.addEventListener('click', () => void refresh(true));
  document.querySelector('[data-pane=pc]')?.addEventListener('click', () => void refresh());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void refresh(); });
  setInterval(() => { if (!document.hidden && !document.getElementById('pane-pc')?.hidden) void refresh(); }, 30000);
  paint();
})();
