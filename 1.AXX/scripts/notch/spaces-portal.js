(() => {
  'use strict';
  const A = window.Axx = window.Axx || {};
  const base = '/axx-api/workspaces/v1/spaces';
  const api = (method, path, body) => A.backendRequest(method, path, body);
  const el = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  const button = (text, fn) => {
    const b = el('button', text, 'notch-pill-btn');
    b.type = 'button'; b.addEventListener('click', fn); return b;
  };
  const TYPE_LABELS = {LIGHT: 'Espacio ligero', BROWSER: 'Navegador aislado', WINDOW: 'Ventana de aplicación', DESKTOP: 'Escritorio local', REMOTE: 'Escritorio remoto', TEAM: 'Equipo de Acts'};
  const ACT_COLORS = {
    FORGE: '#60a5fa', PRISM: '#c084fc', SCOUT: '#34d399', SENTINEL: '#f87171',
    MUSE: '#f472b6', ATLAS: '#fbbf24', LEDGER: '#2dd4bf', CHRONOS: '#a78bfa',
    ARCHIVE: '#38bdf8', OPERATOR: '#fb923c', PULSE: '#4ade80', FLOW: '#818cf8'
  };
  const QUICK_TEMPLATES = [
    { id: 'programming', label: 'Programación', act: 'FORGE', desc: 'Código, Git y pruebas' },
    { id: 'architecture', label: 'Arquitectura', act: 'PRISM', desc: 'CAD, 3D y Magic Pen' },
    { id: 'research', label: 'Investigación', act: 'SCOUT', desc: 'Web, fuentes y notas' },
    { id: 'cinematography', label: 'Cine y vídeo', act: 'MUSE', desc: 'Guión, renders y edición' },
    { id: 'automation', label: 'Automatización', act: 'FLOW', desc: 'Flujos y tareas' }
  ];
  // Shared with the full Spaces view, so both say the same about the same Space.
  const facts = () => A.spacesStudio?.facts;
  const STATE_LABELS = {READY: 'Listo', PAUSED: 'En pausa', SUSPENDED: 'Suspendido', ARCHIVED: 'Archivado'};
  let expanded = false, selected = '', instruction = '', message = '', spaces = null;
  let profiles = [], remoteHosts = [], detail = null, host, items = [], busy = false, creating = false, name = '';
  let previewSpace = '', previewImage = '';
  let desktopSpace = '', desktopImage = '', desktopFrame = '', desktopRefreshing = false;
  let desktopViewer = null, desktopViewerToken = '', desktopViewerLastFrame = 0, desktopViewerCheck = 0;
  let desktopFiles = [];
  let resourcePath = '', lastResourcePath = '', resourceView = null;
  let useTools = false, shareBrowser = false, shareDesktop = false, missionProvider = 'ollama_cloud';
  let delegateDesktop = false, goalKind = 'window_title', goalValue = '';
  let activeTransfer = null;
  let galleryMode = 'grid', gallerySearch = '', galleryType = '', galleryState = '';
  let createOwner = '', createType = 'LIGHT', createMembers = [], createReason = '', suggestion = null;
  let correctionDraft = {};
  let viewerWidth = 1024, viewerPollMs = 600;
  let gallerySort = 'state', toolsOpen = false, moreOpen = false, filtersOpen = false, askedActivity = false;
  let direct = false, tried = false, loadedAt = 0;  // direct: the Notch's own Spaces view, always open
  // Real thumbnails only for bound browser Spaces; cached so the gallery never polls every card.
  const thumbs = new Map(); const THUMB_TTL_MS = 30000;
  const PIN_KEY = 'axx.spaces.pinned';
  const MISSION_LABELS = {STARTING: 'Iniciando', RUNNING: 'En curso', PAUSED: 'En pausa', COMPLETED: 'Completada', SUCCEEDED: 'Completada', FAILED: 'Falló', CANCELLED: 'Cancelada', UNCERTAIN: 'Por verificar', INTERRUPTED: 'Interrumpida', BLOCKED: 'Bloqueada', BLOCKED_PROVIDER_QUOTA: 'Sin cuota'};
  const STEP_LABELS = {pending: 'Pendiente', ready: 'Pendiente', running: 'En curso', completed: 'Hecho', failed: 'Falló', cancelled: 'Cancelado', blocked: 'Bloqueado'};
  // UI preference only (which Spaces float to the top); never part of the Space record.
  const pinned = () => { try { const v = JSON.parse(localStorage.getItem(PIN_KEY) || '[]'); return Array.isArray(v) ? v.filter(x => typeof x === 'string').slice(0, 64) : []; } catch { return []; } };
  const setPinned = ids => { try { localStorage.setItem(PIN_KEY, JSON.stringify([...new Set(ids)].slice(0, 64))); } catch { message = 'No se pudo guardar la preferencia de fijados.'; } };
  const plural = (n, one, many) => n === 1 ? '1 ' + one : n + ' ' + many;
  function ago(ms) {
    if (!Number.isFinite(ms) || ms <= 0) return 'Sin actividad';
    const m = Math.round((Date.now() - ms) / 60000);
    if (m < 1) return 'Activo ahora';
    if (m < 60) return 'Hace ' + m + ' min';
    if (m < 1440) return 'Hace ' + Math.round(m / 60) + ' h';
    return new Date(ms).toLocaleDateString();
  }
  let armedArchiveId = '', armedStepId = '', pendingBrowserOp = null, lastLinkedResource = null;
  function animateReveal(node) {
    try {
      if (!node || typeof node.animate !== 'function') return;
      if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
      node.animate(
        [{ opacity: 0, transform: 'translateY(-4px) scale(0.99)' }, { opacity: 1, transform: 'translateY(0) scale(1)' }],
        { duration: 180, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
      );
    } catch (_) { /* optional animation */ }
  }
  async function executeConfirmedCommand(inputs, commandId = 'axx.spaces.browser.control') {
    const pending = await api('POST', '/axx-api/commands/prepare', {
      command_id: commandId, inputs, operation_id: crypto.randomUUID(), delivery_mode: 'background'
    });
    if (pending.error) throw Error(pending.error.message || 'No se preparó la operación.');
    let result = await api('POST', '/axx-api/commands/execute', {operation_id: pending.operation_id, approved: true});
    for (let i = 0; i < 160 && ['prepared','running','queued'].includes(result.state); i++) {
      await new Promise(resolve => setTimeout(resolve, 250));
      result = (await api('GET', '/axx-api/commands/operations?operation_id=' + encodeURIComponent(pending.operation_id))).operation;
    }
    if (commandId === 'axx.spaces.desktop.control' && ['click','type','key'].includes(inputs.operation)
        && ['unknown','failed'].includes(result?.state) && result?.evidence?.effect_uncertain
        && result?.output?.dispatched === true) {
      message = 'Entrada enviada. Comprueba el resultado en la vista.'; return true;
    }
    if (result?.state !== 'succeeded') throw Error('La operación requiere revisión · ' + (result?.state || 'sin confirmación'));
    return true;
  }
  async function browserCommand(inputs, commandId = 'axx.spaces.browser.control') {
    const key = commandId + ':' + JSON.stringify(inputs);
    if (pendingBrowserOp !== key) {
      pendingBrowserOp = key;
      message = 'Pulsa de nuevo para autorizar esta operación en el Space.';
      redraw();
      return false;
    }
    pendingBrowserOp = null;
    return await executeConfirmedCommand(inputs, commandId);
  }
  async function refreshPreview(sid) {
    const result = await api('GET', base + '/' + sid + '/browser-preview');
    if (previewSpace === sid && selected === sid) {
      previewImage = 'data:image/jpeg;base64,' + result.jpeg_base64;
      const img = host?.querySelector('.axx-space-browser-preview');
      if (img) img.src = previewImage;
    }
  }
  async function refreshDesktop(sid) {
    if (desktopRefreshing) return;
    desktopRefreshing = true;
    try {
      if (!desktopViewer || desktopViewer.space_id !== sid) {
        const opened = await api('POST', base + '/' + sid + '/viewer-open',
          {mode: 'desktop', viewport: {width: 1024, height: 768}, owner: 'notch'});
        desktopViewer = opened.viewer;
        desktopViewerToken = '';
        desktopViewerLastFrame = 0;
        desktopFrame = '';
      }
      if (!['active', 'human'].includes(desktopViewer.state)) return;
      const ack = desktopViewer.frame_id || 0;
      const maxWidth = Math.min(viewerWidth, Math.max(320, Math.floor(window.innerWidth || 1024)));
      const result = await api('GET', base + '/' + sid + '/viewer-frame?session_id=' +
        encodeURIComponent(desktopViewer.session_id) + '&since_frame_id=0&ack_frame_id=' + ack +
        '&max_width=' + maxWidth);
      desktopViewer = result.session || desktopViewer;
      if (result.frame && desktopSpace === sid && selected === sid) {
        desktopImage = 'data:' + result.frame.mime + ';base64,' + result.frame.base64;
        if (result.frame.frame_sha256) desktopFrame = result.frame.frame_sha256;
        desktopViewerLastFrame = Date.now();
        const img = host?.querySelector('.axx-space-desktop-preview');
        if (img) img.src = desktopImage;
      }
    } finally { desktopRefreshing = false; desktopViewerCheck = Date.now(); }
  }
  const redraw = () => { if (host?.isConnected) render(host, items); };
  const transferTerminal = state => ['COMPLETED','CANCELLED','FAILED','INTERRUPTED'].includes(state);
  async function refreshTransfer(sid, tid) {
    const detail = await api('GET', base + '/' + sid + '/transfers/' + encodeURIComponent(tid));
    if (activeTransfer?.transfer_id === tid) {
      activeTransfer = {...activeTransfer, ...detail};
      redraw();
    }
    return detail;
  }
  async function waitForTransfer(sid, tid) {
    let detail = await refreshTransfer(sid, tid);
    for (let i = 0; i < 1200 && !transferTerminal(detail.state); i++) {
      await new Promise(resolve => setTimeout(resolve, 250));
      detail = await refreshTransfer(sid, tid);
    }
    return detail;
  }
  async function runTransfer(sid, body) {
    const created = await api('POST', base + '/' + sid + '/transfers', body);
    activeTransfer = {...created.transfer, result: undefined};
    redraw();
    const detail = await waitForTransfer(sid, created.transfer.transfer_id);
    activeTransfer = {...activeTransfer, ...detail};
    if (detail.state === 'COMPLETED') return detail.result;
    if (detail.state === 'FAILED') throw Error(detail.error || 'La transferencia falló.');
    if (['CANCELLED','INTERRUPTED'].includes(detail.state)) {
      throw Error('Transferencia detenida. Usa Reanudar transferencia para continuar.');
    }
    throw Error('La transferencia sigue en curso.');
  }
  async function cancelActiveTransfer() {
    if (!activeTransfer) return;
    try {
      const result = await api('POST', base + '/' + activeTransfer.space_id + '/transfers/' +
        encodeURIComponent(activeTransfer.transfer_id) + '/cancel', {});
      activeTransfer = {...activeTransfer, ...result.transfer};
    } catch (e) { activeTransfer = {...activeTransfer, error: e.message || String(e)}; }
    redraw();
  }
  async function resumeActiveTransfer() {
    if (!activeTransfer) return;
    await perform(async () => {
      const sid = activeTransfer.space_id, tid = activeTransfer.transfer_id;
      await api('POST', base + '/' + sid + '/transfers/' + encodeURIComponent(tid) + '/resume', {});
      const detail = await waitForTransfer(sid, tid);
      if (detail.state === 'FAILED') throw Error(detail.error || 'La transferencia falló.');
      if (detail.state !== 'COMPLETED') throw Error('Transferencia pendiente de confirmación.');
    });
  }
  async function perform(fn) {
    if (busy) return;
    busy = true; message = ''; redraw();
    try { await fn(); } catch (e) { message = e.message || String(e); }
    finally { busy = false; redraw(); }
  }
  async function load() {
    const result = await api('GET', base);
    spaces = result.spaces || []; loadedAt = Date.now();
    A.spacesSnapshot = {spaces, at: Date.now()};
    remoteHosts = result.remote_hosts || [];
    if (!spaces.some(s => s.space_id === selected)) selected = (spaces.find(s => s.owner_act_id === 'FORGE' && s.lifecycle_state === 'READY') || spaces.find(s => s.lifecycle_state === 'READY') || spaces[0])?.space_id || '';
    const resultProfiles = await api('GET', '/axx-api/agents/v1/profiles').catch(() => ({}));
    profiles = resultProfiles.profiles || [];
    await loadDetail();
  }
  // What the chosen Space is doing is shown at once; a failure keeps the last known activity.
  async function loadDetail() {
    const sid = selected; if (!sid) return;
    const next = await api('GET', base + '/' + sid).catch(() => null);
    if (next && selected === sid) detail = next;
  }
  function selectSpace(id) {
    if (!spaces?.some(s => s.space_id === id)) throw Error('El Space ya no está disponible.');
    selected = id; detail = null; askedActivity = false; previewSpace = previewImage = ''; useTools = shareBrowser = false;
    resourcePath = ''; resourceView = null; shareDesktop = false;
    desktopSpace = desktopImage = desktopFrame = ''; desktopFiles = [];
    delegateDesktop = false; goalValue = '';
    redraw();
    void loadDetail().then(redraw);
  }
  async function openSpace(id) {
    if (typeof id !== 'string' || !id) throw Error('Elige un Space.');
    await load();
    if (!spaces.some(s => s.space_id === id)) throw Error('El Space ya no está disponible.');
    expanded = true;
    selectSpace(id);
    A.resonance?.cue('space-enter');
    return {space_id: id};
  }
  function allActIds() {
    const ids = [...new Set([...(spaces || []).map(s => s.owner_act_id), ...profiles.map(p => String(p.agent_id || '').toUpperCase().replace(/^SYNDICATE-/, ''))].filter(Boolean))];
    return ids.length ? ids : ['ATLAS', 'FORGE', 'MUSE', 'PRISM', 'SCOUT'];
  }
  function applySuggestion(value) {
    if (!value) return;
    suggestion = value;
    name = value.display_name || name;
    createOwner = value.owner_act_id || createOwner;
    createType = value.space_type || createType;
    createMembers = Array.isArray(value.member_act_ids) ? [...new Set(value.member_act_ids)] : [createOwner];
    createReason = value.reason || '';
  }
  async function suggestCreation() {
    const files = items.filter(i => i.path).map(i => i.path);
    const result = await api('POST', base + '/suggest', {instruction: instruction.trim(), resource_paths: files});
    applySuggestion(result.suggestion);
    creating = true;
  }
  const actOf = id => profiles.find(p => String(p.agent_id).toUpperCase().replace(/^SYNDICATE-/, '') === id);
  const actColor = id => A.actAvatar?.tint?.(actOf(id)) || ACT_COLORS[String(id || '').toUpperCase()] || '#8ab4f8';
  const face = (id, spot, size) => A.actAvatar?.face?.(actOf(id), 'notch-' + spot, size, 'axx-space-face')
    || (() => { const badge = el('span', String(id || 'AX').slice(0, 2), 'axx-space-initial'); badge.style.setProperty('--act', actColor(id)); return badge; })();
  const tinted = (node, id) => { node.style.setProperty('--act', actColor(id)); return node; };
  const workOf = s => facts()?.workState(s) || '';
  const stateChip = s => { const work = workOf(s), chip = el('em', facts()?.WORK[work] || STATE_LABELS[s.lifecycle_state] || s.lifecycle_state || '—', 'axx-space-state'); chip.dataset.work = work; return chip; };
  // A mission's result in words; its raw record stays under «Detalles técnicos».
  const outcome = r => typeof r === 'string' ? r
    : Object.values(r?.node_results || {}).map(n => n?.handoff?.result || n?.error_message || n?.error || n?.text).filter(x => typeof x === 'string').join('\n');
  function render(container, portalItems, standalone = container === host && direct) {
    const active = document.activeElement;
    const focusLabel = container.contains(active) ? active.getAttribute('aria-label') : null;
    const selectionStart = focusLabel ? active.selectionStart : null;
    const selectionEnd = focusLabel ? active.selectionEnd : null;
    const old = container.querySelector(':scope > .axx-space-portal');
    if (container !== host) tried = false;
    host = container; items = portalItems || []; direct = standalone;
    if (direct) {
      expanded = true;
      if (!tried && !busy) {
        tried = true;
        if (!spaces) queueMicrotask(() => void perform(load));
        else if (Date.now() - loadedAt > 5000) void load().then(redraw).catch(() => {});
      }
    }
    const section = el('section', '', (direct ? '' : 'notch-surface-block ') + 'axx-space-portal');
    section.setAttribute('aria-label', 'Spaces');
    section.setAttribute('aria-busy', String(busy));
    let out = section;
    const group = (title, cls) => {
      const g = el('section', '', 'axx-space-group ' + cls);
      if (title) g.append(el('h4', title, 'axx-space-group-title'));
      return g;
    };
    const actions = () => el('div', '', 'axx-space-actions');
    const toggle = button(expanded ? 'Cerrar Spaces' : 'Spaces · Galería', () => {
      expanded = !expanded; redraw();
      if (expanded && !spaces) void perform(load);
    });
    toggle.setAttribute('aria-expanded', String(expanded));
    const head = el('header', '', 'axx-space-header'), headActions = actions();
    const browse = el('div', '', 'axx-space-browse');
    const createGroup = group('Nuevo Space', 'axx-space-create');
    const selectedGroup = group('', 'axx-space-selected'), selectedActions = actions();
    const missionGroup = group('', 'axx-space-mission'); missionGroup.setAttribute('aria-label', 'Nueva misión');
    const more = el('details', '', 'axx-space-more'); more.append(el('summary', 'Más'));
    more.open = moreOpen; more.addEventListener('toggle', () => { moreOpen = more.open; });
    const tools = el('details', '', 'axx-space-group axx-space-tools');
    tools.open = toolsOpen; tools.addEventListener('toggle', () => { toolsOpen = tools.open; });
    const activityGroup = group('Actividad y resultados', 'axx-space-activity');
    const tech = el('details', '', 'axx-space-tech'); tech.append(el('summary', 'Detalles técnicos'));
    const statusSlot = el('div', '', 'axx-space-status');
    const intakeGroup = group('Recibido en el Notch', 'axx-space-intake');
    if (expanded && spaces) {
      const ready = spaces.filter(x => x.lifecycle_state === 'READY').length, paused = spaces.filter(x => x.lifecycle_state === 'PAUSED').length;
      const running = spaces.reduce((n, x) => n + (x.active_missions || []).length, 0);
      const titles = el('div', '', 'axx-space-titles');
      if (direct) titles.append(el('h2', 'Spaces', 'axx-space-title'));
      titles.append(el('p', [plural(ready, 'listo', 'listos'), paused ? plural(paused, 'en pausa', 'en pausa') : '', running ? plural(running, 'misión activa', 'misiones activas') : ''].filter(Boolean).join(' · ') || 'Sin Spaces todavía', 'notch-muted axx-space-summary'));
      toggle.classList.add('axx-space-quiet');
      head.append(titles, headActions);
      section.append(head, statusSlot, intakeGroup, createGroup, browse, selectedGroup, activityGroup, tools);
    } else if (!direct) section.append(toggle);
    if (expanded && !spaces) {
      const loading = el('p', busy || direct && !message ? 'Cargando tus Spaces…' : 'No se pudieron cargar los Spaces.', 'notch-muted');
      loading.setAttribute('role', 'status'); out.append(loading);
      if (!busy && (!direct || message)) out.append(button('Reintentar', () => void perform(load)));
    }
    if (expanded && spaces) {
      out = missionGroup;
      const select = el('select', '', 'notch-field');
      select.setAttribute('aria-label', 'Espacio y especialista');
      for (const s of spaces) {
        const opt = el('option', s.display_name + ' · ' + (STATE_LABELS[s.lifecycle_state] || s.lifecycle_state));
        opt.value = s.space_id; opt.selected = s.space_id === selected; select.append(opt);
      }
      select.addEventListener('change', () => {
        selectSpace(select.value);
      });
      const current = spaces.find(s => s.space_id === selected);
      if (current) {
        const act = actOf(current.owner_act_id), owner = current.owner_act_id || '—', running = (detail?.missions || []).find(m => m.status === 'RUNNING');
        const row = tinted(el('div', '', 'axx-space-heading axx-space-hero'), owner);
        row.dataset.state = current.lifecycle_state || '';
        const stage = el('span', '', 'axx-space-stage'); stage.setAttribute('aria-hidden', 'true');
        if (act?.appearance && A.actAvatar?.show) stage.dataset.liveAct = owner; else stage.append(face(owner, 'hero', 96));
        const copy = el('div', '', 'axx-space-copy'), title = el('div', '', 'axx-space-name');
        title.append(el('h3', current.display_name || owner), stateChip(current));
        copy.append(title, el('p', [current.display_name === owner ? '' : owner, facts()?.roleOf(act), TYPE_LABELS[current.space_type] || current.space_type].filter(Boolean).join(' · '), 'notch-muted'));
        if (running) copy.append(el('p', String(running.instruction || '').split('\n')[0].slice(0, 140), 'axx-space-doing'));
        const team = (current.member_act_ids || []).filter(id => id !== owner);
        if (team.length) {
          const crew = el('div', '', 'axx-space-team'); crew.setAttribute('aria-label', 'Equipo');
          for (const id of team.slice(0, 8)) { const chip = tinted(el('span', '', 'axx-space-member'), id); chip.append(face(id, 'team', 28), el('span', id)); crew.append(chip); }
          copy.append(crew);
        }
        copy.append(selectedActions); row.append(stage, copy); selectedGroup.append(row, missionGroup);
      }
      out = browse;
      const toolbar = el('div', '', 'axx-space-toolbar');
      const search = el('input', '', 'notch-field'); search.type = 'search'; search.placeholder = 'Buscar Spaces…';
      search.setAttribute('aria-label', 'Buscar Spaces'); search.value = gallerySearch;
      search.addEventListener('input', () => { gallerySearch = search.value; redraw(); });
      const typeFilter = el('select', '', 'notch-field'); typeFilter.setAttribute('aria-label', 'Filtrar Spaces por tipo');
      typeFilter.append(new Option('Todos los tipos', ''), ...Object.entries(TYPE_LABELS).map(([v, l]) => new Option(l, v)));
      typeFilter.value = galleryType; typeFilter.addEventListener('change', () => { galleryType = typeFilter.value; redraw(); });
      const stateFilter = el('select', '', 'notch-field'); stateFilter.setAttribute('aria-label', 'Filtrar Spaces por estado');
      stateFilter.append(new Option('Todos los estados', ''), ...Object.entries(STATE_LABELS).map(([v, l]) => new Option(l, v)));
      stateFilter.value = galleryState; stateFilter.addEventListener('change', () => { galleryState = stateFilter.value; redraw(); });
      const viewToggle = button(galleryMode === 'grid' ? 'Vista lista' : 'Vista cuadrícula', () => { galleryMode = galleryMode === 'grid' ? 'list' : 'grid'; redraw(); });
      const sort = el('select', '', 'notch-field'); sort.setAttribute('aria-label', 'Ordenar Spaces');
      sort.append(new Option('Por estado', 'state'), new Option('Por nombre', 'name'), new Option('Actividad reciente', 'recent'));
      sort.value = gallerySort; sort.addEventListener('change', () => { gallerySort = sort.value; redraw(); });
      const inUse = [galleryType, galleryState].filter(Boolean).length;
      const filters = button('Buscar' + (inUse ? ' · ' + inUse : ''), () => {
        filtersOpen = !filtersOpen; if (!filtersOpen) gallerySearch = galleryType = galleryState = '';  // closing never leaves Spaces hidden
        redraw(); if (filtersOpen) host?.querySelector('.axx-space-toolbar input')?.focus();
      });
      filters.setAttribute('aria-expanded', String(filtersOpen)); headActions.append(filters);
      if (filtersOpen) { toolbar.append(search, typeFilter, stateFilter, sort, viewToggle); out.append(toolbar); }
      const archived = spaces.filter(s => s.lifecycle_state === 'ARCHIVED').length;
      const pins = pinned();
      const stateRank = {READY: 0, PAUSED: 1, SUSPENDED: 2, ARCHIVED: 3};
      const visible = spaces.filter(s => {
        const text = (String(s.display_name || '') + ' ' + String(s.owner_act_id || '') + ' ' + (TYPE_LABELS[s.space_type] || '')).toLocaleLowerCase();
        return (!gallerySearch.trim() || text.includes(gallerySearch.trim().toLocaleLowerCase()))
          && (!galleryType || s.space_type === galleryType)
          && (galleryState ? s.lifecycle_state === galleryState : s.lifecycle_state !== 'ARCHIVED' || gallerySearch.trim());
      }).sort((a, b) => (pins.includes(b.space_id) - pins.includes(a.space_id))
        || (gallerySort === 'name' ? String(a.display_name || '').localeCompare(String(b.display_name || ''))
          : gallerySort === 'recent' ? (b.last_activity || 0) - (a.last_activity || 0)
          : (stateRank[a.lifecycle_state] ?? 9) - (stateRank[b.lifecycle_state] ?? 9)));
      const gallery = el('div', '', 'axx-space-gallery'); gallery.dataset.mode = galleryMode;
      gallery.setAttribute('role', 'group'); gallery.setAttribute('aria-label', 'Galería de Spaces');
      for (const s of visible) {
        const card = tinted(el('button', '', 'axx-space-card'), s.owner_act_id); card.type = 'button'; card.dataset.selected = String(s.space_id === selected);
        card.setAttribute('aria-pressed', String(s.space_id === selected));
        card.dataset.spaceId = s.space_id; card.dataset.type = s.space_type || 'LIGHT';
        card.dataset.state = s.lifecycle_state || ''; card.dataset.pinned = String(pins.includes(s.space_id));
        const form = el('span', '', 'axx-space-form');
        const miniBar = el('span', '', 'axx-space-minibar');
        miniBar.append(el('i', '', 'axx-mini-dot'), el('span', TYPE_LABELS[s.space_type]?.split(' ')[0] || 'Space', 'axx-mini-kind'));
        form.append(miniBar, face(s.owner_act_id, 'card' + s.space_id, 72));
        card.append(form);
        const missions = (s.active_missions || []).length;
        const footer = (missions ? plural(missions, 'misión activa', 'misiones activas') : 'Sin misiones') + ' · ' + ago(s.last_activity);
        card.title = `${s.display_name || s.owner_act_id || 'Space'} · ${TYPE_LABELS[s.space_type] || 'Espacio'} · ${footer}`;
        if (s.space_type === 'BROWSER' && s.occupancy?.browser_bound) {
          const shot = el('img', '', 'axx-space-thumb'); shot.alt = 'Vista actual del navegador de ' + (s.display_name || 'este Space');
          const cached = thumbs.get(s.space_id);
          if (cached?.src) shot.src = cached.src; else shot.hidden = true;
          if (!cached || Date.now() - cached.at > THUMB_TTL_MS) {
            thumbs.set(s.space_id, {...cached, at: Date.now()});
            api('GET', base + '/' + s.space_id + '/browser-preview').then(r => {
              if (!r?.jpeg_base64) return;
              thumbs.set(s.space_id, {src: 'data:image/jpeg;base64,' + r.jpeg_base64, at: Date.now()});
              shot.src = thumbs.get(s.space_id).src; shot.hidden = false;
            }).catch(() => {});  // no preview is shown rather than a fabricated one
          }
          form.append(shot);
        }
        const chip = stateChip(s); if (chip.dataset.work === 'error') { chip.title = chip.textContent; chip.textContent = 'Atención'; }
        card.append(el('strong', (pins.includes(s.space_id) ? '★ ' : '') + (s.display_name || s.owner_act_id || 'Space')),
          chip, el('small', (TYPE_LABELS[s.space_type] || s.space_type || 'Espacio') + ' · ' + footer, 'notch-muted'));
        card.addEventListener('click', () => {
          createOwner = ''; selectSpace(s.space_id);
        });
        gallery.append(card);
      }
      if (!visible.length) gallery.append(el('p', spaces.length ? 'No hay Spaces con estos filtros. Cambia la búsqueda o elige todos los tipos y estados.' : 'Todavía no hay Spaces. Crea un espacio para organizar el trabajo de tus Acts.', 'notch-muted axx-space-empty'));
      out.append(gallery);
      if (archived && !gallerySearch.trim() && (!galleryState || galleryState === 'ARCHIVED')) {
        const shelf = el('button', galleryState ? 'Volver a los activos' : 'Archivados · ' + archived, 'axx-space-card axx-space-shelf'); shelf.type = 'button';
        shelf.addEventListener('click', () => { galleryState = galleryState ? '' : 'ARCHIVED'; redraw(); }); gallery.append(shelf);
      }
      out = missionGroup;
      const input = el('textarea', '', 'notch-field');
      input.placeholder = `¿Qué debe hacer ${current?.owner_act_id || 'el especialista'}? Puedes soltar archivos en el Notch.`;
      input.setAttribute('aria-label', 'Objetivo de la misión');
      input.value = instruction; input.addEventListener('input', () => { instruction = input.value; });
      input.addEventListener('keydown', ev => { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); missionGroup.querySelector('.axx-space-primary')?.click(); } });
      out.append(input);
      const provider = el('select', '', 'notch-field');
      provider.setAttribute('aria-label', 'Proveedor de la misión');
      for (const [id, label] of [['ollama_cloud', 'Ollama Cloud'], ['axx-connect', 'AX Connect · reserva del 30%']]) {
        const opt = el('option', label); opt.value = id; provider.append(opt);
      }
      provider.value = missionProvider;
      provider.addEventListener('change', () => { missionProvider = provider.value; });
      const compose = el('div', '', 'axx-space-compose'); compose.append(select, provider);
      if (['DESKTOP','REMOTE'].includes(current?.space_type)) {
        const label = el('label', '', 'notch-muted'), toggle = el('input');
        toggle.type = 'checkbox'; toggle.checked = delegateDesktop;
        toggle.addEventListener('change', () => { delegateDesktop = toggle.checked; redraw(); });
        label.append(toggle, document.createTextNode(' Delegar control del escritorio al Act y compartir su estado con el proveedor. Cada acción requiere aprobación.'));
        out.append(label);
        if (delegateDesktop) {
          const kind = el('select', '', 'notch-field'); kind.setAttribute('aria-label', 'Condición final del escritorio');
          for (const [value, title] of [['window_title','Título exacto de ventana'], ['export_name','Nombre de archivo exportado']]) {
            const opt = el('option', title); opt.value = value; kind.append(opt);
          }
          kind.value = goalKind; kind.addEventListener('change', () => { goalKind = kind.value; });
          const value = el('input', '', 'notch-field'); value.value = goalValue; value.placeholder = 'Resultado esperado';
          value.setAttribute('aria-label', 'Resultado esperado del escritorio');
          value.addEventListener('input', () => { goalValue = value.value; }); out.append(kind, value);
        }
      }
      const files = items.filter(i => i.path);
      if (files.length) {
        // Smart Intake: dropped files never run; each action is explicit and uses the verified resource intake.
        intakeGroup.append(el('p', files.slice(-6).map(f => f.name).join(' · ') + (files.length > 6 ? ` · y ${files.length - 6} más` : ''), 'notch-muted'));
        const row = actions();
        const add = button('Añadir al Space', () => void perform(async () => {
          if (!current || current.lifecycle_state !== 'READY') throw Error('Elige un Space listo para recibir archivos.');
          const sid = current.space_id, failed = [];
          for (const f of files) { try { await api('POST', base + '/' + sid + '/resources', {path: f.path}); } catch (e) { failed.push(f.name + ': ' + (e.message || e)); } }
          message = failed.length ? 'No se añadieron: ' + failed.join('; ') : plural(files.length, 'archivo añadido', 'archivos añadidos') + ' a ' + (current.display_name || 'el Space') + ' con huella SHA-256.';
          await load();
        }));
        add.disabled = !current || current.lifecycle_state !== 'READY';
        const prepare = verb => button(verb, () => {
          const f = files.at(-1); resourcePath = f.path; lastResourcePath = f.path; resourceView = null;
          instruction = `${verb} el archivo «${f.name}».`; redraw();
          host?.querySelector('[aria-label="Objetivo de la misión"]')?.focus();
        });
        row.append(add, prepare('Resumir'), prepare('Analizar'), button('Crear Space con esto', () => void perform(async () => { await suggestCreation(); })));
        intakeGroup.append(row);
      }
      const resourceSelect = el('select', '', 'notch-field');
      resourceSelect.setAttribute('aria-label', 'Recurso para copiar');
      const none = el('option', 'Sin archivo'); none.value = ''; resourceSelect.append(none);
      files.forEach((f, i) => { const opt = el('option', f.name); opt.value = String(i + 1); resourceSelect.append(opt); });
      const newestPath = files.at(-1)?.path || '';
      if (newestPath !== lastResourcePath) { resourcePath = newestPath; lastResourcePath = newestPath; resourceView = null; }
      if (resourcePath && !files.some(f => f.path === resourcePath)) { resourcePath = ''; resourceView = null; }
      resourceSelect.value = resourcePath ? String(files.findIndex(f => f.path === resourcePath) + 1) : '';
      resourceSelect.addEventListener('change', () => {
        resourcePath = files[Number(resourceSelect.value) - 1]?.path || '';
        resourceView = null; redraw();
      });
      if (files.length) out.append(resourceSelect);
      const viewResource = button('Vista previa del recurso', () => void perform(async () => {
        if (!current || !resourcePath) return;
        const path = resourcePath, sid = selected;
        const result = await api('POST', base + '/' + sid + '/resources', {path});
        if (selected === sid && resourcePath === path) resourceView = result.resource.preview || {kind: 'metadata'};
        await load();
      }));
      viewResource.disabled = !resourcePath || !current || current.lifecycle_state !== 'READY';
      if (files.length) out.append(viewResource);
      if (resourceView) {
        if (resourceView.kind === 'image' && ['image/png', 'image/jpeg'].includes(resourceView.mime)) {
          const image = el('img', '', 'axx-space-browser-preview'); image.alt = 'Vista previa del recurso';
          image.src = 'data:' + resourceView.mime + ';base64,' + resourceView.base64; out.append(image);
        } else if (resourceView.kind === 'text') {
          out.append(el('pre', resourceView.text + (resourceView.truncated ? '\n…' : ''), 'notch-muted'));
        } else if (resourceView.kind === 'directory') {
          out.append(el('pre', resourceView.entries.join('\n') + (resourceView.total > 20 ? '\n…' : ''), 'notch-muted'));
        } else out.append(el('span', 'Vista previa no disponible para este formato o tamaño.', 'notch-muted'));
      }
      const start = button('Iniciar misión', () => {
        const resource = files[Number(resourceSelect.value) - 1];
        const selectedProvider = provider.value, includeBrowser = shareBrowser && current?.space_type === 'BROWSER';
        const includeDesktop = shareDesktop && ['DESKTOP','REMOTE'].includes(current?.space_type);
        const desktopGoal = delegateDesktop && ['DESKTOP','REMOTE'].includes(current?.space_type) ? {[goalKind]:goalValue.trim()} : null;
        void perform(async () => {
          if (!current || !instruction.trim()) throw Error('Selecciona un espacio y escribe un objetivo.');
          if (desktopGoal && !goalValue.trim()) throw Error('Indica el resultado esperado del escritorio.');
          let revision = current.revision, copy = '';
          if (resource) {
            const intake = await api('POST', base + '/' + selected + '/resources', {path: resource.path});
            const prepared = await runTransfer(selected, {kind: 'prepare',
              resource_id: intake.resource.resource_id, revision: intake.space.revision});
            if (!prepared?.prepared) throw Error('No se confirmó la copia.');
            copy = prepared.path;
            const updated = await api('GET', base + '/' + selected);
            revision = updated.space.revision;
          }
          const goal = instruction.trim() + (copy ? '\nRecurso autorizado: ' + copy : '');
          const result = await api('POST', base + '/' + selected + '/run', {
            instruction: goal, revision, provider: selectedProvider, include_browser_context: includeBrowser,
            ...(useTools && !desktopGoal ? {tools:true} : {}), ...(includeDesktop ? {include_desktop_context:true} : {}), ...(desktopGoal ? {desktop_goal:desktopGoal} : {})
          });
          if (!result.mission?.mission_id) throw Error('No se confirmó la misión.');
          message = 'Misión · ' + result.mission.mission_id; instruction = ''; useTools = shareBrowser = shareDesktop = delegateDesktop = false; goalValue = '';
          await load();
          if (desktopGoal) detail = await api('GET', base + '/' + selected);
        });
      });
      if (activeTransfer?.space_id === selected) {
        const p = activeTransfer.progress || {};
        const done = Number(p.done || 0), total = Number(p.total || 0);
        const pct = total ? Math.min(100, Math.floor(done * 100 / total)) : 0;
        const label = (activeTransfer.kind === 'handoff' ? 'Traspaso' : 'Preparación') + ' · ' +
          activeTransfer.state + ' · ' + pct + '% · ' + done + '/' + total + ' bytes · reutilizado ' +
          (p.reused || 0) + ' · copiado ' + (p.copied || 0);
        out.append(el('span', label, 'notch-muted'));
        if (!transferTerminal(activeTransfer.state))
          out.append(button('Cancelar transferencia', () => void cancelActiveTransfer()));
        if (['CANCELLED','INTERRUPTED','FAILED'].includes(activeTransfer.state))
          out.append(button('Reanudar transferencia', () => void resumeActiveTransfer()));
        if (activeTransfer.error) out.append(el('span', activeTransfer.error, 'notch-muted'));
      }
      start.disabled = busy || current?.lifecycle_state !== 'READY'; start.classList.add('axx-space-primary');
      start.title = current?.lifecycle_state === 'READY' ? 'Ctrl + Intro' : 'Reanuda el Space para iniciar misiones';
      const toolBox = el('label', '', 'axx-space-use-tools'), toolCheck = el('input'); toolCheck.type = 'checkbox'; toolCheck.checked = useTools;
      toolCheck.addEventListener('change', () => { useTools = toolCheck.checked; });
      toolBox.append(toolCheck, el('span', 'Usar herramientas: archivos, web, código y vídeo, solo en la carpeta de este Space'));
      compose.append(start); out.append(compose, toolBox);
      if (current?.lifecycle_state && current.lifecycle_state !== 'READY') out.append(el('p', 'Este Space está ' + (STATE_LABELS[current.lifecycle_state] || current.lifecycle_state).toLowerCase() + '. Reanúdalo para iniciar misiones.', 'notch-muted axx-space-hint'));
      out = tools;
      if (current && ['DESKTOP','REMOTE','BROWSER'].includes(current.space_type))
        tools.append(el('summary', current.space_type === 'BROWSER' ? 'Controles del navegador' : 'Controles del escritorio'));
      if (current) {
        if (['DESKTOP','REMOTE'].includes(current.space_type)) {
          const sid = current.space_id;
          const shareLabel = el('label', '', 'notch-muted'), share = el('input');
          share.type = 'checkbox'; share.checked = shareDesktop;
          share.addEventListener('change', () => { shareDesktop = share.checked; });
          shareLabel.append(share, document.createTextNode(' Guardar y compartir la lista de ventanas con el proveedor de la misión'));
          out.append(shareLabel);
          const desktopApi = (action, body = {}) => api('POST', base + '/' + sid + '/' + action, body);
          const command = inputs => browserCommand(inputs, 'axx.spaces.desktop.control');
          const operation = async (operation, parameters = {}) => {
            const result = await desktopApi('desktop-operation', {operation, parameters});
            return command(result.inputs);
          };
          out.append(button('Iniciar escritorio', () => void perform(async () => {
            const result = await desktopApi('desktop-bind');
            if (await command(result.inputs)) { desktopSpace = sid; await refreshDesktop(sid); }
          })));
          out.append(button(desktopSpace === sid ? 'Cerrar vista de escritorio' : 'Ver escritorio', () => void perform(async () => {
            if (desktopSpace === sid) {
              if (desktopViewer?.session_id) {
                try { await desktopApi('viewer-close', {session_id: desktopViewer.session_id}); } catch (_) {}
              }
              desktopSpace = ''; desktopImage = ''; desktopViewer = null; desktopViewerToken = '';
              return;
            }
            desktopSpace = sid;
            try { await refreshDesktop(sid); } catch (e) { desktopSpace = ''; throw e; }
          })));
          if (desktopViewer?.space_id === sid) {
            const resolution = el('select', '', 'notch-field'); resolution.setAttribute('aria-label', 'Resolución del viewer');
            for (const [value, label] of [[640, '640 px · ligera'], [1024, '1024 px · equilibrada'], [1280, '1280 px · detallada']]) { const opt = el('option', label); opt.value = String(value); resolution.append(opt); }
            resolution.value = String(viewerWidth); resolution.addEventListener('change', () => { viewerWidth = Number(resolution.value) || 1024; });
            const frequency = el('select', '', 'notch-field'); frequency.setAttribute('aria-label', 'Frecuencia del viewer');
            for (const [value, label] of [[600, '600 ms · fluida'], [1000, '1 s · equilibrada'], [1500, '1.5 s · bajo consumo']]) { const opt = el('option', label); opt.value = String(value); frequency.append(opt); }
            frequency.value = String(viewerPollMs); frequency.addEventListener('change', () => { viewerPollMs = Number(frequency.value) || 600; });
            out.append(resolution, frequency);
            const live = desktopViewer.state === 'human'
              ? 'LIVE · CONTROL HUMANO'
              : (desktopViewer.state === 'active' && desktopViewerLastFrame && Date.now() - desktopViewerLastFrame < 2500
                ? 'LIVE' : (['disconnected', 'replaced', 'closed'].includes(desktopViewer.state) ? 'OFFLINE' : 'SNAPSHOT'));
            out.append(el('span', 'Viewer · ' + live + ' · frame ' + (desktopViewer.frame_id || 0) +
              ' · generación ' + (desktopViewer.control_generation || 0), 'notch-muted'));
            if (['active', 'human'].includes(desktopViewer.state))
              out.append(button('Pausar viewer', () => void perform(async () => {
                const r = await desktopApi('viewer-disconnect', {session_id: desktopViewer.session_id});
                desktopViewer = r.viewer;
              })));
            if (desktopViewer.state === 'disconnected')
              out.append(button('Reanudar viewer', () => void perform(async () => {
                const r = await desktopApi('viewer-reconnect', {session_id: desktopViewer.session_id});
                desktopViewer = r.viewer;
                await refreshDesktop(sid);
              })));
            if (desktopViewer.state === 'active')
              out.append(button('Tomar control', () => void perform(async () => {
                const r = await desktopApi('viewer-takeover',
                  {session_id: desktopViewer.session_id, actor: 'owner', engaged: true});
                desktopViewer = r.viewer;
                desktopViewerToken = r.viewer.control_token || '';
              })));
            if (desktopViewer.state === 'human')
              out.append(button('Devolver control', () => void perform(async () => {
                const r = await desktopApi('viewer-takeover',
                  {session_id: desktopViewer.session_id, actor: 'owner', engaged: false,
                   control_token: desktopViewerToken});
                desktopViewer = r.viewer;
                desktopViewerToken = '';
                await refreshDesktop(sid);
              })));
          }
          const viewerInput = async (action, extra) => {
            const mapped = await desktopApi('viewer-input', {
              session_id: desktopViewer.session_id, frame_id: desktopViewer.frame_id, action,
              control_token: desktopViewerToken,
              control_generation: desktopViewer.control_generation, ...extra
            });
            return command(mapped.inputs);
          };
          for (const [app, label] of [['terminal','Abrir terminal'], ['editor','Abrir editor'], ['message','Abrir ventana de prueba']])
            out.append(button(label, () => void perform(async () => {
              if (await operation('launch', {app})) { desktopSpace = sid; await refreshDesktop(sid); }
            })));
          out.append(button('Detener escritorio', () => void perform(async () => {
            if (await operation('stop')) { desktopSpace = desktopImage = ''; await desktopApi('desktop-release'); }
          })));
          if (resourcePath) out.append(button(armedStepId === 'transfer:' + resourcePath ? 'Confirmar envío al escritorio' : 'Transferir recurso al escritorio', () => {
            const path = resourcePath;
            if (armedStepId !== 'transfer:' + path) {
              armedStepId = 'transfer:' + path;
              message = 'Pulsa de nuevo para copiar este archivo al escritorio ' + (current.host_device_id || '') + '.';
              redraw(); return;
            }
            armedStepId = '';
            void perform(async () => {
              const intake = await api('POST', base + '/' + sid + '/resources', {path});
              const prepared = await runTransfer(sid, {kind:'prepare',
                resource_id:intake.resource.resource_id, revision:intake.space.revision});
              if (!prepared?.prepared) throw Error('No se confirmó la copia.');
              if (await operation('transfer', {resource_id:prepared.resource_id, sha256:prepared.sha256})) {
                message = 'Recurso transferido y verificado · ' + prepared.sha256; await load();
              }
            });
          }));
          out.append(button('Listar archivos del escritorio', () => void perform(async () => {
            desktopFiles = (await api('GET', base + '/' + sid + '/desktop-files')).files || [];
          })));
          if (desktopFiles.length) {
            const files = el('select', '', 'notch-field'); files.setAttribute('aria-label', 'Archivo del escritorio');
            desktopFiles.forEach((f, i) => { const opt = el('option', f.name); opt.value = String(i); files.append(opt); });
            out.append(files, button(armedStepId === 'export-file' ? 'Confirmar copia al Space' : 'Copiar archivo al Space', () => {
              const file = desktopFiles[Number(files.value)];
              if (!file) return;
              if (armedStepId !== 'export-file') {
                armedStepId = 'export-file';
                message = 'Pulsa de nuevo para copiar «' + file.name + '» al Space.';
                redraw(); return;
              }
              armedStepId = '';
              void perform(async () => {
                if (await operation('export', {name:file.name, sha256:file.sha256})) {
                  message = 'Archivo copiado y verificado · ' + file.sha256; await load();
                }
              });
            }));
          }
          out.append(button('Reconciliar escritorio', () => void perform(async () => {
            const state = await desktopApi('desktop-reconcile'); message = 'Escritorio · ' + state.state;
            if (state.state === 'stopped') await desktopApi('desktop-release');
          })));
          if (desktopSpace === sid && desktopImage) {
            const img = el('img', '', 'axx-space-desktop-preview');
            img.alt = 'Vista del escritorio de Space'; img.src = desktopImage; img.style.cssText = 'width:100%;height:auto';
            img.addEventListener('click', ev => {
              const r = img.getBoundingClientRect();
              if (!r.width || !r.height) return;
              const x = Math.min(1023, Math.max(0, Math.floor((ev.clientX-r.left)*1024/r.width)));
              const y = Math.min(767, Math.max(0, Math.floor((ev.clientY-r.top)*768/r.height)));
              const frame_sha256 = desktopFrame;
              void perform(async () => {
                if (desktopViewer?.state === 'human') await viewerInput('click', {x, y});
                else await operation('click', {x,y,frame_sha256});
                await refreshDesktop(sid);
              });
            });
            const text = el('input', '', 'notch-field'); text.placeholder = 'Texto para el escritorio';
            const key = el('select', '', 'notch-field'); key.setAttribute('aria-label', 'Tecla del escritorio');
            for (const value of ['Return','Tab','Escape','BackSpace','Up','Down','Left','Right','ctrl+c','ctrl+d','ctrl+a','ctrl+s','ctrl+l']) {
              const option = el('option', value); option.value = value; key.append(option);
            }
            out.append(img, text, button('Escribir texto', () => {
              const value = text.value, frame_sha256 = desktopFrame;
              void perform(async () => {
                if (desktopViewer?.state === 'human') await viewerInput('type', {text: value});
                else await operation('type', {text:value,frame_sha256});
                await refreshDesktop(sid);
              });
            }), key, button('Pulsar tecla', () => {
              const frame_sha256 = desktopFrame, value = key.value;
              void perform(async () => {
                if (desktopViewer?.state === 'human') await viewerInput('key', {key: value});
                else await operation('key', {key:value,frame_sha256});
                await refreshDesktop(sid);
              });
            }));
          }
        }
        if (current.space_type === 'BROWSER') {
          const sid = current.space_id;
          const shareLabel = el('label', '', 'notch-muted');
          const share = el('input'); share.type = 'checkbox'; share.checked = shareBrowser;
          share.addEventListener('change', () => { shareBrowser = share.checked; });
          shareLabel.append(share, document.createTextNode(' Guardar y compartir texto visible del navegador con el proveedor de la misión'));
          out.append(shareLabel);
          const browserApi = (action, body = {}) => api('POST', base + '/' + sid + '/' + action, body);
          out.append(button('Iniciar navegador', () => void perform(async () => {
            const result = await browserApi('browser-bind');
            if (await browserCommand(result.inputs)) {
              previewSpace = sid; await refreshPreview(sid);
            }
          })));
          out.append(button(previewSpace === sid ? 'Cerrar vista' : 'Ver navegador', () => void perform(async () => {
            if (previewSpace === sid) { previewSpace = previewImage = ''; return; }
            previewSpace = sid;
            try { await refreshPreview(sid); } catch (e) { previewSpace = ''; throw e; }
          })));
          const address = el('input', '', 'notch-field');
          address.type = 'url'; address.placeholder = 'https://'; address.setAttribute('aria-label', 'URL del navegador');
          out.append(address, button('Abrir URL', () => {
            const url = address.value;
            void perform(async () => {
              const result = await browserApi('browser-operation', {operation: 'navigate', url});
              if (await browserCommand(result.inputs)) {
                previewSpace = sid; await refreshPreview(sid);
              }
            });
          }));
          out.append(button('Detener navegador', () => void perform(async () => {
            const result = await browserApi('browser-operation', {operation: 'stop'});
            if (await browserCommand(result.inputs)) {
              previewSpace = previewImage = '';
              await browserApi('browser-release');
            }
          })));
          out.append(button(armedStepId === 'release-browser:' + sid ? 'Confirmar liberación' : 'Liberar sesión inactiva o vencida', () => void perform(async () => {
            if (armedStepId !== 'release-browser:' + sid) {
              armedStepId = 'release-browser:' + sid;
              message = 'Pulsa de nuevo para liberar la sesión del navegador de este Space.';
              redraw(); return;
            }
            armedStepId = '';
            await browserApi('browser-release');
            previewSpace = previewImage = '';
          })));
          if (previewSpace === sid && previewImage) {
            const img = el('img', '', 'axx-space-browser-preview');
            img.alt = 'Vista del navegador aislado'; img.src = previewImage;
            img.style.cssText = 'width:100%;height:auto;border-radius:8px';
            out.append(img);
          }
        }
        out = selectedActions;
        const next = current.lifecycle_state === 'READY' ? 'PAUSED' : 'READY';
        if (current.lifecycle_state !== 'ARCHIVED') out.append(button(next === 'READY' ? 'Reanudar espacio' : 'Pausar espacio',
          () => void perform(async () => {
            await api('POST', base + '/' + selected + '/lifecycle', {state: next, revision: current.revision});
            await load(); detail = null;
          })));
        if (current.lifecycle_state === 'READY' || current.lifecycle_state === 'PAUSED') {
          const occ = current.occupancy || {};
          out = more;
          const hibernate = button('Hibernar', () => void perform(async () => {
            if (occ.active_runs) throw Error('Pausa o cancela la misión en curso antes de hibernar este Space.');
            const sid = current.space_id, post = (action, body = {}) => api('POST', base + '/' + sid + '/' + action, body);
            // Release through the same approved operations the controls use; never kill silently.
            if (occ.browser_bound) {
              const stop = await post('browser-operation', {operation: 'stop'});
              if (!await browserCommand(stop.inputs)) return;
              await post('browser-release'); previewSpace = previewImage = '';
            }
            if (occ.desktop_bound) {
              const stop = await post('desktop-operation', {operation: 'stop', parameters: {}});
              if (!await browserCommand(stop.inputs, 'axx.spaces.desktop.control')) return;
              await post('desktop-release'); desktopSpace = desktopImage = ''; desktopViewer = null;
            }
            const fresh = (await api('GET', base + '/' + sid)).space;
            await api('POST', base + '/' + sid + '/lifecycle', {state: 'SUSPENDED', revision: fresh.revision});
            message = 'Space hibernado: recursos liberados. Sus misiones, archivos y resultados se conservan.'; detail = null; await load();
          }));
          hibernate.title = occ.active_runs ? 'Hay una misión en curso' : 'Libera navegador y escritorio y suspende el Space';
          out.append(hibernate);
        }
        const ownerProfile = profiles.find(p => String(p.agent_id).toUpperCase().replace(/^SYNDICATE-/, '') === current.owner_act_id);
        if (ownerProfile?.enabled !== false && ownerProfile && A.acts?.chooseForChat) {
          // Same binding Acts Studio uses: the chat answers as this Act while its missions keep running here.
          selectedActions.prepend(button('Conversar con ' + current.owner_act_id, () => void perform(async () => {
            await A.acts.chooseForChat(ownerProfile.agent_id);
            A.companion?.openFeature?.('chat'); document.getElementById('chat-input')?.focus();
          })));
        }
        selectedActions.append(more); out = more;
        out.append(button('Actividad y resultados', () => void perform(async () => {
          askedActivity = true; detail = await api('GET', base + '/' + selected);
        })));
        const isPinned = pinned().includes(current.space_id);
        out.append(button(isPinned ? 'Quitar de fijados' : 'Fijar arriba', () => {
          setPinned(isPinned ? pinned().filter(id => id !== current.space_id) : [current.space_id, ...pinned()]); redraw();
        }));
        out.append(button('Duplicar', () => void perform(async () => {
          const owner = current.owner_act_id;
          const result = await api('POST', base, {owner_act_id: owner, display_name: String(current.display_name || owner).slice(0, 100) + ' (copia)',
            member_act_ids: Array.isArray(current.member_act_ids) && current.member_act_ids.length ? current.member_act_ids : [owner],
            space_type: current.space_type || 'LIGHT', ...(current.space_type === 'REMOTE' ? {host_device_id: current.host_device_id} : {}),
            idempotency_key: crypto.randomUUID()});
          selected = result.space.space_id; detail = null; message = 'Space duplicado.'; await load();
        })));
        if (current.lifecycle_state !== 'ARCHIVED') {
          const isArmed = armedArchiveId === current.space_id;
          const archive = button(isArmed ? 'Confirmar archivo' : 'Archivar', () => {
            if (!isArmed) {
              armedArchiveId = current.space_id;
              message = 'Archivar es definitivo (conserva recursos y resultados). Pulsa «Confirmar archivo».';
              redraw();
              return;
            }
            armedArchiveId = '';
            void perform(async () => { await api('POST', base + '/' + selected + '/lifecycle', {state: 'ARCHIVED', revision: current.revision}); detail = null; await load(); });
          });
          archive.classList.add('axx-space-danger'); out.append(archive);
        }
      }
      if (detail?.space?.space_id === selected && (askedActivity || detail.missions?.length || detail.resources?.length)) {
        out = activityGroup;
        if (!(detail.missions || []).length) out.append(el('p', 'Todavía no hay misiones en este Space.', 'notch-muted'));
        const resources = detail.resources || [];
        if (resources.length) {
          out.append(el('strong', 'Recursos del Space', 'notch-muted'));
          for (const resource of resources.slice(0, 20)) {
            const namePart = String(resource.path || '').split(/[\\/]/).pop() || 'recurso';
            const info = el('span', `${namePart} · ${resource.kind || 'file'} · ${String(resource.sha256 || '').slice(0, 12)}`, 'notch-muted');
            const preview = button('Vista previa', () => void perform(async () => {
              const path = resource.path, sid = selected;
              const result = await api('POST', base + '/' + sid + '/resources', {path});
              if (selected === sid) resourceView = result.resource.preview || {kind: 'metadata'};
              redraw();
            }));
            out.append(info, preview);
          }
        }
        for (const mission of detail.missions || []) {
          const line = el('div', '', 'axx-space-heading axx-space-mission-card');
          line.dataset.status = mission.status || '';
          line.append(el('strong', String(mission.instruction || 'Misión').split('\n')[0].slice(0, 90)), el('em', MISSION_LABELS[mission.status] || mission.status || '—', 'axx-space-state'));
          line.title = mission.mission_id;
          if (mission.desktop_pending) {
            const stepArmed = armedStepId === mission.desktop_pending;
            line.append(button(stepArmed ? 'Confirmar paso del Act' : 'Revisar paso del Act', () => void perform(async () => {
              const oid = mission.desktop_pending;
              const operation = (await api('GET', '/axx-api/commands/operations?operation_id=' + encodeURIComponent(oid))).operation;
              if (!operation || operation.state !== 'awaiting_approval') throw Error('El paso ya no está pendiente.');
              if (armedStepId !== oid) {
                armedStepId = oid;
                message = 'Paso pendiente: ' + JSON.stringify(operation.inputs || {}).slice(0, 120) + '. Pulsa «Confirmar paso del Act» para aprobar.';
                redraw();
                return;
              }
              armedStepId = '';
              await api('POST', '/axx-api/commands/execute', {operation_id:oid, approved:true});
              detail = await api('GET', base + '/' + selected);
            })));
          }
          const controls = actions();
          if (mission.status === 'RUNNING') for (const [action, label] of [mission.control_request === 'pause' ? ['resume','Reanudar'] : ['pause','Pausar'], ['cancel','Cancelar']]) {
            controls.append(button(label, () => void perform(async () => {
              await api('POST', base + '/' + selected + '/run-control', {mission_id: mission.mission_id, action});
              detail = await api('GET', base + '/' + selected);
            })));
          }
          const steps = Array.isArray(mission.graph) ? mission.graph : [];
          if (steps.length > 1) {
            const plan = el('ol', '', 'axx-space-plan'); plan.setAttribute('aria-label', 'Plan de la misión');
            for (const step of steps.slice(0, 12)) {
              const item = tinted(el('li', '', 'axx-space-step'), step.act); item.dataset.state = step.state || '';
              item.append(face(step.act, 'step' + mission.mission_id + step.task_id, 32), el('strong', step.act || '—'), el('span', String(step.goal || '').slice(0, 90)), el('small', STEP_LABELS[step.state] || step.state || ''));
              item.title = (STEP_LABELS[step.state] || step.state || '') + ' · ' + (step.goal || ''); plan.append(item);
            }
            line.append(plan);
          }
          out.append(line);
          if (['RUNNING', 'PAUSED'].includes(mission.status)) {
            const fix = el('input', '', 'notch-field'); fix.placeholder = 'Corregir instrucción y continuar';
            fix.setAttribute('aria-label', 'Corregir misión ' + mission.mission_id);
            fix.value = correctionDraft[mission.mission_id] || '';
            fix.addEventListener('input', () => { correctionDraft[mission.mission_id] = fix.value; });
            controls.prepend(fix); controls.append(button('Corregir y continuar', () => void perform(async () => {
              const text = (correctionDraft[mission.mission_id] || '').trim();
              if (!text) throw Error('Escribe la corrección para la misión.');
              await api('POST', base + '/' + selected + '/run-correct', {mission_id: mission.mission_id, instruction: text});
              correctionDraft[mission.mission_id] = '';
              detail = await api('GET', base + '/' + selected);
            })));
          }
          if (controls.children.length) line.append(controls);
          if (mission.result !== undefined && mission.result !== null) {
            const said = outcome(mission.result);
            if (said) line.append(el('p', said.slice(0, 600), 'axx-space-outcome'));
            else tech.append(el('span', 'Resultado: ' + JSON.stringify(mission.result).slice(0, 400), 'notch-muted'));
          }
          for (const artifact of (mission.artifacts || []).slice(0, 6)) {
            const title = artifact && typeof artifact === 'object' ? (artifact.title || artifact.name || artifact.path || artifact.kind || 'artefacto') : String(artifact);
            out.append(el('span', 'Entregable: ' + String(title).slice(0, 180), 'notch-muted'));
          }
          for (const event of (mission.activity || []).slice(-6)) {
            tech.append(el('span', [event.act_id, event.event_type, event.verification_status].filter(Boolean).join(' · '), 'notch-muted'));
          }
        }
        for (const transfer of (detail.transfers || []).slice(0, 5)) {
          const p = transfer.progress || {};
          tech.append(el('span', 'Transferencia ' + transfer.kind + ' · ' + transfer.state + ' · ' +
            (p.done || 0) + '/' + (p.total || 0) + ' bytes', 'notch-muted'));
        }
        for (const event of (detail.events || []).slice(0, 5))
          tech.append(el('span', event.kind + ' · ' + new Date(event.at_ms).toLocaleString(), 'notch-muted'));
        if (tech.children.length > 1) out.append(tech);
      }
      out = headActions;
      const createToggle = button(creating ? 'Cancelar' : '+ Nuevo', () => { creating = !creating; redraw(); });
      if (!creating) createToggle.classList.add('axx-space-primary');
      if (A.spacesStudio) {
        const studioBtn = button('Abrir Studio ↗', () => { void A.spacesStudio.open(); });
        studioBtn.classList.add('axx-space-studio-btn');
        out.append(studioBtn);
      }
      out.append(createToggle, ...(direct ? [] : [toggle]));
      out = createGroup;
      if (creating) {
        const quickRow = el('div', '', 'axx-quick-tpl-row');
        quickRow.append(el('span', 'Creación en 1 clic por especialidad:', 'notch-muted'));
        const chips = el('div', '', 'axx-quick-tpl-chips');
        for (const tpl of QUICK_TEMPLATES) {
          const b = tinted(el('button', '', 'axx-tpl-pill'), tpl.act);
          b.type = 'button';
          b.append(el('strong', tpl.label), el('small', tpl.act + ' · ' + tpl.desc));
          b.addEventListener('click', () => void perform(async () => {
            const r = await api('POST', base + '/from-template', {template_id: tpl.id});
            if (!r?.space?.space_id) throw Error('No se pudo crear el Space.');
            selected = r.space.space_id; detail = null; creating = false;
            message = 'Space «' + (r.space.display_name || tpl.label) + '» creado con ' + tpl.act + '.';
            await load();
          }));
          chips.append(b);
        }
        quickRow.append(chips);
        out.append(quickRow);
        if (suggestion) out.append(el('span', `Sugerencia: ${suggestion.type_label || TYPE_LABELS[suggestion.space_type] || suggestion.space_type} · ${suggestion.owner_act_id} · ${suggestion.reason || ''} (${suggestion.confidence || 'MEDIA'})`, 'notch-muted'));
        if (createReason) out.append(el('span', 'Selección automática: ' + createReason, 'notch-muted'));
        const field = el('input', '', 'notch-field'); field.placeholder = 'Nombre del espacio'; field.value = name;
        field.setAttribute('aria-label', 'Nombre del nuevo espacio');
        field.addEventListener('input', () => { name = field.value; }); out.append(field);
        const owners = allActIds();
        if (!owners.includes(createOwner)) createOwner = owners[0] || 'ATLAS';
        const owner = el('select', '', 'notch-field'); owner.setAttribute('aria-label', 'Act responsable');
        for (const id of owners) { const option = el('option', id); option.value = id; owner.append(option); }
        owner.value = createOwner; owner.addEventListener('change', () => { createOwner = owner.value; });
        out.append(owner);
        const type = el('select', '', 'notch-field');
        type.setAttribute('aria-label', 'Tipo de espacio');
        const availableTypes = ['LIGHT', 'BROWSER', 'WINDOW', 'DESKTOP', ...(remoteHosts.length ? ['REMOTE'] : []), 'TEAM'];
        for (const id of availableTypes) { const opt = el('option', TYPE_LABELS[id] || id); opt.value = id; type.append(opt); }
        if (!availableTypes.includes(createType)) createType = 'LIGHT';
        type.value = createType;
        out.append(type);
        const remote = el('select', '', 'notch-field'); remote.setAttribute('aria-label', 'Host remoto autorizado');
        for (const id of remoteHosts) { const opt = el('option', id); opt.value = id; remote.append(opt); }
        remote.hidden = createType !== 'REMOTE'; type.addEventListener('change', () => { createType = type.value; remote.hidden = createType !== 'REMOTE'; });
        out.append(remote);
        out.append(button('Sugerir configuración', () => void perform(async () => { await suggestCreation(); })));
        const members = el('select', '', 'notch-field'); members.multiple = true;
        members.setAttribute('aria-label', 'Acts adicionales del equipo');
        for (const id of owners) { const option = el('option', id); option.value = id; option.selected = createMembers.includes(id); members.append(option); }
        members.addEventListener('change', () => { createMembers = Array.from(members.selectedOptions, o => o.value); });
        out.append(members, button('Guardar espacio', () => {
          const ids = Array.from(members.selectedOptions, o => o.value).filter(id => id !== owner.value);
          const ownerId = owner.value;
          void perform(async () => {
            if (!name.trim()) throw Error('Escribe un nombre.');
            const result = await api('POST', base, {owner_act_id: ownerId, display_name: name.trim(),
              member_act_ids: [ownerId, ...ids], space_type: type.value,
              ...(type.value === 'REMOTE' ? {host_device_id:remote.value} : {}), idempotency_key: crypto.randomUUID()});
            selected = result.space.space_id; detail = null; creating = false; name = ''; suggestion = null; createReason = ''; await load();
          });
        }));
      }
    }
    if (message) { const status = el('div', message, 'notch-muted'); status.setAttribute('role', 'status'); (statusSlot.isConnected || section.contains(statusSlot) ? statusSlot : section).append(status); }
    // Drop sections that ended up with nothing but their own title.
    for (const g of [statusSlot, intakeGroup, createGroup, selectedGroup, missionGroup, tools, activityGroup])
      if (!g.querySelector(':scope > :not(h4,summary,.axx-space-actions:empty)')) g.remove();
    if (old) old.replaceWith(section); else container.append(section);
    // One animated Act at a time (act-avatar.js); the full Spaces view owns it while it is open.
    const stage = section.querySelector('[data-live-act]');
    if (stage && !A.spacesStudio?.state?.open)
      A.actAvatar.show(stage, actOf(stage.dataset.liveAct).appearance, facts()?.MOOD[workOf(spaces.find(s => s.space_id === selected))] || 'idle', 1.3);
    if (focusLabel) {
      const replacement = [...section.querySelectorAll('[aria-label]')]
        .find(node => node.tagName === active.tagName && node.getAttribute('aria-label') === focusLabel);
      replacement?.focus({preventScroll: true});
      if (selectionStart !== null && typeof replacement?.setSelectionRange === 'function') {
        try { replacement.setSelectionRange(selectionStart, selectionEnd); } catch (_) { /* Some input types do not expose a text range. */ }
      }
    }
  }
  // Adaptive viewer polling: only the selected visible desktop, honoring the chosen cadence.
  setInterval(async () => {
    if (expanded && host?.isConnected && desktopSpace === selected && desktopSpace && desktopViewer && !busy && !document.hidden
        && Date.now() - desktopViewerCheck >= viewerPollMs) {
      try { await refreshDesktop(desktopSpace); } catch (_) { desktopViewer = null; desktopSpace = desktopImage = ''; redraw(); }
    }
  }, 150);
  setInterval(async () => {
    if (expanded && host?.isConnected && previewSpace && previewSpace === selected && !busy && !document.hidden) {
      try { await refreshPreview(previewSpace); } catch (_) { previewSpace = previewImage = ''; redraw(); }
    }
    if (!expanded || !host?.isConnected || document.hidden || busy) return;
    if (direct && spaces && Date.now() - loadedAt > 15000 && document.activeElement?.tagName !== 'SELECT') {
      try { await load(); redraw(); } catch (_) { loadedAt = Date.now(); /* keep what was observed; try again later */ }
      return;
    }
    if (!detail?.missions?.some(m => m.status === 'RUNNING')) return;
    const sid = selected;
    try {
      const next = await api('GET', base + '/' + sid);
      if (selected === sid && detail?.space?.space_id === sid) { detail = next; redraw(); }
    } catch (_) { /* Preserve the last observed activity. */ }
  }, 3000);
  /* Level B — Quick Spaces (Notch L3 Peek): fast switcher, activity dots, drop reception + Undo */
  function renderQuick(container, portalItems = [], opts = {}) {
    if (!container) return;
    host = container; items = portalItems || [];
    if (!spaces && !tried) {
      tried = true;
      void load().then(() => { if (host === container && container.isConnected) renderQuick(container, items, opts); }).catch(() => {});
    }
    const wrap = el('section', '', 'axx-quick-spaces');
    wrap.setAttribute('aria-label', 'Quick Spaces');
    const readyList = (spaces || []).filter(s => s.lifecycle_state !== 'ARCHIVED');
    const head = el('div', '', 'axx-quick-head');
    head.append(
      el('strong', 'Spaces · ' + readyList.length, 'axx-quick-title'),
      (() => {
        const grp = el('div', '', 'axx-quick-actions');
        const btnNew = button('+ Nuevo', () => {
          creating = true;
          if (typeof opts.onExpandStage === 'function') opts.onExpandStage();
          else render(container, items, true);
        });
        btnNew.classList.add('axx-space-primary');
        const btnStage = button('Stage', () => {
          if (typeof opts.onExpandStage === 'function') opts.onExpandStage();
          else render(container, items, true);
        });
        const btnStudio = button('Studio', () => {
          if (typeof opts.onOpenStudio === 'function') opts.onOpenStudio();
          else A.spacesStudio?.open?.('overview');
        });
        grp.append(btnNew, btnStage, btnStudio);
        return grp;
      })()
    );
    wrap.append(head);

    if (items.length) {
      const tray = el('div', '', 'axx-drop-tray');
      tray.setAttribute('role', 'region');
      tray.setAttribute('aria-label', 'Soltar elementos en un Space');
      const labels = items.slice(0, 3).map(i => i.name || String(i.path || '').split(/[\\/]/).pop() || 'elemento').join(', ');
      tray.append(el('span', `Soltar ${plural(items.length, 'elemento', 'elementos')}: ${labels}`, 'axx-drop-label'));
      const destRow = el('div', '', 'axx-quick-actions');
      for (const sp of readyList.slice(0, 3)) {
        destRow.append(button('→ ' + (sp.display_name || sp.owner_act_id), () => void perform(async () => {
          let lastRes = null;
          for (const it of items) {
            if (!it.path) continue;
            const r = await api('POST', base + '/' + sp.space_id + '/resources', {path: it.path});
            if (r?.resource?.resource_id) lastRes = {space_id: sp.space_id, resource_id: r.resource.resource_id, name: it.name || it.path};
          }
          lastLinkedResource = lastRes;
          message = 'Vinculado en ' + (sp.display_name || sp.owner_act_id) + ' (archivos originales intactos).';
          await load();
          if (container.isConnected) renderQuick(container, [], opts);
        })));
      }
      tray.append(destRow);
      wrap.append(tray);
    }

    const strip = el('div', '', 'axx-quick-strip');
    strip.setAttribute('role', 'list');
    for (const sp of readyList.slice(0, 8)) {
      const chip = el('button', '', 'axx-quick-chip');
      chip.type = 'button';
      chip.setAttribute('role', 'listitem');
      chip.dataset.selected = String(sp.space_id === selected);
      const work = workOf(sp);
      const dot = el('span', '', 'axx-quick-dot');
      dot.dataset.work = work;
      chip.append(dot, el('span', sp.display_name || sp.owner_act_id, 'axx-quick-name'), el('small', sp.owner_act_id, 'axx-quick-act'));
      chip.addEventListener('click', () => {
        selected = sp.space_id;
        if (A.spacesStudio?.open) {
          void A.spacesStudio.open('focus');
        } else if (typeof opts.onExpandStage === 'function') {
          opts.onExpandStage();
        }
      });
      strip.append(chip);
    }
    if (!readyList.length) strip.append(el('span', 'Sin Spaces activos todavía.', 'notch-muted'));
    wrap.append(strip);

    if (lastLinkedResource) {
      const undoBar = el('div', '', 'axx-undo-bar');
      undoBar.append(
        el('span', 'Vinculado: ' + String(lastLinkedResource.name).split(/[\\/]/).pop(), 'notch-muted'),
        button('Deshacer', () => void perform(async () => {
          const target = lastLinkedResource;
          lastLinkedResource = null;
          await api('POST', base + '/' + target.space_id + '/resource-unlink', {resource_id: target.resource_id});
          message = 'Vínculo deshecho (archivo original intacto).';
          await load();
          if (container.isConnected) renderQuick(container, [], opts);
        }))
      );
      wrap.append(undoBar);
    }
    if (message) {
      const status = el('div', message, 'notch-muted');
      status.setAttribute('role', 'status');
      wrap.append(status);
    }
    container.replaceChildren(wrap);
    animateReveal(wrap);
  }
  A.spacesPortal = {render, renderQuick, openSpace};
})();
