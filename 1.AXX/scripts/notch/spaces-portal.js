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
  const STATE_LABELS = {READY: 'Listo', PAUSED: 'En pausa', SUSPENDED: 'Suspendido', ARCHIVED: 'Archivado'};
  let expanded = false, selected = '', instruction = '', message = '', spaces = null;
  let profiles = [], remoteHosts = [], detail = null, host, items = [], busy = false, creating = false, name = '';
  let previewSpace = '', previewImage = '';
  let desktopSpace = '', desktopImage = '', desktopFrame = '', desktopRefreshing = false;
  let desktopViewer = null, desktopViewerToken = '', desktopViewerLastFrame = 0, desktopViewerCheck = 0;
  let desktopFiles = [];
  let resourcePath = '', lastResourcePath = '', resourceView = null;
  let shareBrowser = false, shareDesktop = false, missionProvider = 'ollama_cloud';
  let delegateDesktop = false, goalKind = 'window_title', goalValue = '';
  let activeTransfer = null;
  let galleryMode = 'grid', gallerySearch = '', galleryType = '', galleryState = '';
  let createOwner = '', createType = 'LIGHT', createMembers = [], createReason = '', suggestion = null;
  let correctionDraft = {};
  let viewerWidth = 1024, viewerPollMs = 600;
  async function browserCommand(inputs, commandId = 'axx.spaces.browser.control') {
    if (!window.confirm('Autorizar esta operación de Space\n' + JSON.stringify(inputs, null, 2))) return false;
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
    spaces = result.spaces || [];
    A.spacesSnapshot = {spaces, at: Date.now()};
    remoteHosts = result.remote_hosts || [];
    if (!spaces.some(s => s.space_id === selected)) selected = (spaces.find(s => s.owner_act_id === 'FORGE' && s.lifecycle_state === 'READY') || spaces.find(s => s.lifecycle_state === 'READY') || spaces[0])?.space_id || '';
    const resultProfiles = await api('GET', '/axx-api/agents/v1/profiles').catch(() => ({}));
    profiles = resultProfiles.profiles || [];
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
  function portrait(id) {
    const p = profiles.find(p => String(p.agent_id).toUpperCase().replace(/^SYNDICATE-/, "") === id);
    if (!p?.appearance || !A.actAvatar?.paint) return null;
    const image = el('img', '', 'axx-space-face');
    image.alt = ''; image.width = 32; image.height = 32;
    if (p.thumbnail?.svg) image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(p.thumbnail.svg);
    return A.actAvatar.paint(image, p.appearance, 64);
  }
  function render(container, portalItems) {
    const active = document.activeElement;
    const focusLabel = container.contains(active) ? active.getAttribute('aria-label') : null;
    const selectionStart = focusLabel ? active.selectionStart : null;
    const selectionEnd = focusLabel ? active.selectionEnd : null;
    container.querySelector(':scope > .axx-space-portal')?.remove();
    host = container; items = portalItems || [];
    const section = el('section', '', 'notch-surface-block axx-space-portal');
    section.setAttribute('aria-busy', String(busy));
    const toggle = button(expanded ? 'Cerrar Spaces' : 'Spaces · Galería', () => {
      expanded = !expanded; redraw();
      if (expanded && !spaces) void perform(load);
    });
    toggle.setAttribute('aria-expanded', String(expanded)); section.append(toggle);
    if (expanded && !spaces) {
      const loading = el('p', busy ? 'Cargando tus Spaces…' : 'No se pudieron cargar los Spaces.', 'notch-muted');
      loading.setAttribute('role', 'status'); section.append(loading);
      if (!busy) section.append(button('Reintentar', () => void perform(load)));
    }
    if (expanded && spaces) {
      const select = el('select', '', 'notch-field');
      select.setAttribute('aria-label', 'Espacio y especialista');
      for (const s of spaces) {
        const opt = el('option', s.display_name + ' · ' + (STATE_LABELS[s.lifecycle_state] || s.lifecycle_state));
        opt.value = s.space_id; opt.selected = s.space_id === selected; select.append(opt);
      }
      select.addEventListener('change', () => {
        selected = select.value; detail = null; previewSpace = previewImage = ''; shareBrowser = false;
        resourcePath = ''; resourceView = null; shareDesktop = false;
        desktopSpace = desktopImage = desktopFrame = ''; desktopFiles = []; redraw();
        delegateDesktop = false; goalValue = '';
      });
      const current = spaces.find(s => s.space_id === selected);
      const row = el('div', '', 'axx-space-heading');
      const face = current && portrait(current.owner_act_id);
      if (face) row.append(face);
      row.append(el('strong', current?.display_name || 'Spaces'));
      if (current) row.append(el('span', `${TYPE_LABELS[current.space_type] || current.space_type || 'Espacio'} · ${STATE_LABELS[current.lifecycle_state] || current.lifecycle_state || '—'}`, 'notch-muted'));
      section.append(row, select);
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
      toolbar.append(search, typeFilter, stateFilter, viewToggle); section.append(toolbar);
      const stateRank = {READY: 0, PAUSED: 1, SUSPENDED: 2, ARCHIVED: 3};
      const visible = spaces.filter(s => {
        const text = (String(s.display_name || '') + ' ' + String(s.owner_act_id || '') + ' ' + (TYPE_LABELS[s.space_type] || '')).toLocaleLowerCase();
        return (!gallerySearch.trim() || text.includes(gallerySearch.trim().toLocaleLowerCase()))
          && (!galleryType || s.space_type === galleryType) && (!galleryState || s.lifecycle_state === galleryState);
      }).sort((a, b) => (stateRank[a.lifecycle_state] ?? 9) - (stateRank[b.lifecycle_state] ?? 9));
      const gallery = el('div', '', 'axx-space-gallery'); gallery.dataset.mode = galleryMode;
      gallery.setAttribute('role', 'list'); gallery.setAttribute('aria-label', 'Galería de Spaces');
      for (const s of visible) {
        const card = el('button', '', 'axx-space-card'); card.type = 'button'; card.dataset.selected = String(s.space_id === selected);
        card.setAttribute('aria-pressed', String(s.space_id === selected));
        card.dataset.spaceId = s.space_id; card.dataset.type = s.space_type || 'LIGHT';
        const cardFace = portrait(s.owner_act_id); if (cardFace) card.append(cardFace); else card.append(el('span', String(s.owner_act_id || 'A').slice(0, 1), 'axx-space-initial'));
        const activityStamp = s.last_activity ? new Date(s.last_activity).toLocaleDateString() : 'sin actividad';
        const footer = `${(s.active_missions || []).length || 0} misión(es) · ${activityStamp}`;
        card.title = `${s.owner_act_id || '—'} · ${footer}`;
        card.append(el('strong', s.display_name || s.owner_act_id || 'Space'),
          el('span', (TYPE_LABELS[s.space_type] || s.space_type || 'Espacio') + ' · ' + (STATE_LABELS[s.lifecycle_state] || s.lifecycle_state || '—'), 'notch-muted'),
          el('small', footer, 'notch-muted'));
        card.addEventListener('click', () => {
          selected = s.space_id; detail = null; previewSpace = previewImage = ''; shareBrowser = false;
          resourcePath = ''; resourceView = null; shareDesktop = false;
          desktopSpace = desktopImage = desktopFrame = ''; desktopFiles = []; delegateDesktop = false; goalValue = '';
          createOwner = ''; redraw();
        });
        gallery.append(card);
      }
      if (!visible.length) gallery.append(el('p', spaces.length ? 'No hay Spaces con estos filtros. Cambia la búsqueda o elige todos los tipos y estados.' : 'Todavía no hay Spaces. Crea un espacio para organizar el trabajo de tus Acts.', 'notch-muted axx-space-empty'));
      section.append(gallery);
      const input = el('textarea', '', 'notch-field');
      input.placeholder = 'Describe el objetivo para el especialista';
      input.setAttribute('aria-label', 'Objetivo de la misión');
      input.value = instruction; input.addEventListener('input', () => { instruction = input.value; });
      section.append(input);
      const provider = el('select', '', 'notch-field');
      provider.setAttribute('aria-label', 'Proveedor de la misión');
      for (const [id, label] of [['ollama_cloud', 'Ollama Cloud'], ['axx-connect', 'AX Connect · reserva del 30%']]) {
        const opt = el('option', label); opt.value = id; provider.append(opt);
      }
      provider.value = missionProvider;
      provider.addEventListener('change', () => { missionProvider = provider.value; });
      section.append(provider);
      if (['DESKTOP','REMOTE'].includes(current?.space_type)) {
        const label = el('label', '', 'notch-muted'), toggle = el('input');
        toggle.type = 'checkbox'; toggle.checked = delegateDesktop;
        toggle.addEventListener('change', () => { delegateDesktop = toggle.checked; redraw(); });
        label.append(toggle, document.createTextNode(' Delegar control del escritorio al Act y compartir su estado con el proveedor. Cada acción requiere aprobación.'));
        section.append(label);
        if (delegateDesktop) {
          const kind = el('select', '', 'notch-field'); kind.setAttribute('aria-label', 'Condición final del escritorio');
          for (const [value, title] of [['window_title','Título exacto de ventana'], ['export_name','Nombre de archivo exportado']]) {
            const opt = el('option', title); opt.value = value; kind.append(opt);
          }
          kind.value = goalKind; kind.addEventListener('change', () => { goalKind = kind.value; });
          const value = el('input', '', 'notch-field'); value.value = goalValue; value.placeholder = 'Resultado esperado';
          value.setAttribute('aria-label', 'Resultado esperado del escritorio');
          value.addEventListener('input', () => { goalValue = value.value; }); section.append(kind, value);
        }
      }
      const files = items.filter(i => i.path);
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
      section.append(resourceSelect);
      const viewResource = button('Vista previa del recurso', () => void perform(async () => {
        if (!current || !resourcePath) return;
        const path = resourcePath, sid = selected;
        const result = await api('POST', base + '/' + sid + '/resources', {path});
        if (selected === sid && resourcePath === path) resourceView = result.resource.preview || {kind: 'metadata'};
        await load();
      }));
      viewResource.disabled = !resourcePath || !current || current.lifecycle_state !== 'READY';
      section.append(viewResource);
      if (resourceView) {
        if (resourceView.kind === 'image' && ['image/png', 'image/jpeg'].includes(resourceView.mime)) {
          const image = el('img', '', 'axx-space-browser-preview'); image.alt = 'Vista previa del recurso';
          image.src = 'data:' + resourceView.mime + ';base64,' + resourceView.base64; section.append(image);
        } else if (resourceView.kind === 'text') {
          section.append(el('pre', resourceView.text + (resourceView.truncated ? '\n…' : ''), 'notch-muted'));
        } else if (resourceView.kind === 'directory') {
          section.append(el('pre', resourceView.entries.join('\n') + (resourceView.total > 20 ? '\n…' : ''), 'notch-muted'));
        } else section.append(el('span', 'Vista previa no disponible para este formato o tamaño.', 'notch-muted'));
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
            ...(includeDesktop ? {include_desktop_context:true} : {}), ...(desktopGoal ? {desktop_goal:desktopGoal} : {})
          });
          if (!result.mission?.mission_id) throw Error('No se confirmó la misión.');
          message = 'Misión · ' + result.mission.mission_id; instruction = ''; shareBrowser = shareDesktop = delegateDesktop = false; goalValue = '';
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
        section.append(el('span', label, 'notch-muted'));
        if (!transferTerminal(activeTransfer.state))
          section.append(button('Cancelar transferencia', () => void cancelActiveTransfer()));
        if (['CANCELLED','INTERRUPTED','FAILED'].includes(activeTransfer.state))
          section.append(button('Reanudar transferencia', () => void resumeActiveTransfer()));
        if (activeTransfer.error) section.append(el('span', activeTransfer.error, 'notch-muted'));
      }
      start.disabled = busy || current?.lifecycle_state !== 'READY'; section.append(start);
      if (current) {
        if (['DESKTOP','REMOTE'].includes(current.space_type)) {
          const sid = current.space_id;
          const shareLabel = el('label', '', 'notch-muted'), share = el('input');
          share.type = 'checkbox'; share.checked = shareDesktop;
          share.addEventListener('change', () => { shareDesktop = share.checked; });
          shareLabel.append(share, document.createTextNode(' Guardar y compartir la lista de ventanas con el proveedor de la misión'));
          section.append(shareLabel);
          const desktopApi = (action, body = {}) => api('POST', base + '/' + sid + '/' + action, body);
          const command = inputs => browserCommand(inputs, 'axx.spaces.desktop.control');
          const operation = async (operation, parameters = {}) => {
            const result = await desktopApi('desktop-operation', {operation, parameters});
            return command(result.inputs);
          };
          section.append(button('Iniciar escritorio', () => void perform(async () => {
            const result = await desktopApi('desktop-bind');
            if (await command(result.inputs)) { desktopSpace = sid; await refreshDesktop(sid); }
          })));
          section.append(button(desktopSpace === sid ? 'Cerrar vista de escritorio' : 'Ver escritorio', () => void perform(async () => {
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
            section.append(resolution, frequency);
            const live = desktopViewer.state === 'human'
              ? 'LIVE · CONTROL HUMANO'
              : (desktopViewer.state === 'active' && desktopViewerLastFrame && Date.now() - desktopViewerLastFrame < 2500
                ? 'LIVE' : (['disconnected', 'replaced', 'closed'].includes(desktopViewer.state) ? 'OFFLINE' : 'SNAPSHOT'));
            section.append(el('span', 'Viewer · ' + live + ' · frame ' + (desktopViewer.frame_id || 0) +
              ' · generación ' + (desktopViewer.control_generation || 0), 'notch-muted'));
            if (['active', 'human'].includes(desktopViewer.state))
              section.append(button('Pausar viewer', () => void perform(async () => {
                const r = await desktopApi('viewer-disconnect', {session_id: desktopViewer.session_id});
                desktopViewer = r.viewer;
              })));
            if (desktopViewer.state === 'disconnected')
              section.append(button('Reanudar viewer', () => void perform(async () => {
                const r = await desktopApi('viewer-reconnect', {session_id: desktopViewer.session_id});
                desktopViewer = r.viewer;
                await refreshDesktop(sid);
              })));
            if (desktopViewer.state === 'active')
              section.append(button('Tomar control', () => void perform(async () => {
                const r = await desktopApi('viewer-takeover',
                  {session_id: desktopViewer.session_id, actor: 'owner', engaged: true});
                desktopViewer = r.viewer;
                desktopViewerToken = r.viewer.control_token || '';
              })));
            if (desktopViewer.state === 'human')
              section.append(button('Devolver control', () => void perform(async () => {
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
            section.append(button(label, () => void perform(async () => {
              if (await operation('launch', {app})) { desktopSpace = sid; await refreshDesktop(sid); }
            })));
          section.append(button('Detener escritorio', () => void perform(async () => {
            if (await operation('stop')) { desktopSpace = desktopImage = ''; await desktopApi('desktop-release'); }
          })));
          if (resourcePath) section.append(button('Transferir recurso al escritorio', () => {
            const path = resourcePath;
            if (!window.confirm('Transferir una copia de este archivo al escritorio ' + current.host_device_id + '\n' + path)) return;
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
          section.append(button('Listar archivos del escritorio', () => void perform(async () => {
            desktopFiles = (await api('GET', base + '/' + sid + '/desktop-files')).files || [];
          })));
          if (desktopFiles.length) {
            const files = el('select', '', 'notch-field'); files.setAttribute('aria-label', 'Archivo del escritorio');
            desktopFiles.forEach((f, i) => { const opt = el('option', f.name); opt.value = String(i); files.append(opt); });
            section.append(files, button('Copiar archivo al Space', () => {
              const file = desktopFiles[Number(files.value)];
              if (!file || !window.confirm('Copiar al Space: ' + file.name)) return;
              void perform(async () => {
                if (await operation('export', {name:file.name, sha256:file.sha256})) {
                  message = 'Archivo copiado y verificado · ' + file.sha256; await load();
                }
              });
            }));
          }
          section.append(button('Reconciliar escritorio', () => void perform(async () => {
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
            section.append(img, text, button('Escribir texto', () => {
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
          section.append(shareLabel);
          const browserApi = (action, body = {}) => api('POST', base + '/' + sid + '/' + action, body);
          section.append(button('Iniciar navegador', () => void perform(async () => {
            const result = await browserApi('browser-bind');
            if (await browserCommand(result.inputs)) {
              previewSpace = sid; await refreshPreview(sid);
            }
          })));
          section.append(button(previewSpace === sid ? 'Cerrar vista' : 'Ver navegador', () => void perform(async () => {
            if (previewSpace === sid) { previewSpace = previewImage = ''; return; }
            previewSpace = sid;
            try { await refreshPreview(sid); } catch (e) { previewSpace = ''; throw e; }
          })));
          const address = el('input', '', 'notch-field');
          address.type = 'url'; address.placeholder = 'https://'; address.setAttribute('aria-label', 'URL del navegador');
          section.append(address, button('Abrir URL', () => {
            const url = address.value;
            void perform(async () => {
              const result = await browserApi('browser-operation', {operation: 'navigate', url});
              if (await browserCommand(result.inputs)) {
                previewSpace = sid; await refreshPreview(sid);
              }
            });
          }));
          section.append(button('Detener navegador', () => void perform(async () => {
            const result = await browserApi('browser-operation', {operation: 'stop'});
            if (await browserCommand(result.inputs)) {
              previewSpace = previewImage = '';
              await browserApi('browser-release');
            }
          })));
          section.append(button('Liberar sesión inactiva o vencida', () => void perform(async () => {
            if (!window.confirm('¿Liberar la sesión del navegador de este espacio?')) return;
            await browserApi('browser-release');
            previewSpace = previewImage = '';
          })));
          if (previewSpace === sid && previewImage) {
            const img = el('img', '', 'axx-space-browser-preview');
            img.alt = 'Vista del navegador aislado'; img.src = previewImage;
            img.style.cssText = 'width:100%;height:auto;border-radius:8px';
            section.append(img);
          }
        }
        const next = current.lifecycle_state === 'READY' ? 'PAUSED' : 'READY';
        if (current.lifecycle_state !== 'ARCHIVED') section.append(button(next === 'READY' ? 'Reanudar espacio' : 'Pausar espacio',
          () => void perform(async () => {
            await api('POST', base + '/' + selected + '/lifecycle', {state: next, revision: current.revision});
            await load(); detail = null;
          })));
        section.append(button('Actividad y resultados', () => void perform(async () => {
          detail = await api('GET', base + '/' + selected);
        })));
      }
      if (detail?.space?.space_id === selected) {
        const resources = detail.resources || [];
        if (resources.length) {
          section.append(el('strong', 'Recursos del Space', 'notch-muted'));
          for (const resource of resources.slice(0, 20)) {
            const namePart = String(resource.path || '').split(/[\\/]/).pop() || 'recurso';
            const info = el('span', `${namePart} · ${resource.kind || 'file'} · ${String(resource.sha256 || '').slice(0, 12)}`, 'notch-muted');
            const preview = button('Vista previa', () => void perform(async () => {
              const path = resource.path, sid = selected;
              const result = await api('POST', base + '/' + sid + '/resources', {path});
              if (selected === sid) resourceView = result.resource.preview || {kind: 'metadata'};
              redraw();
            }));
            section.append(info, preview);
          }
        }
        for (const mission of detail.missions || []) {
          const line = el('div', mission.mission_id + ' · ' + mission.status, 'axx-space-heading');
          if (mission.desktop_pending) line.append(button('Revisar paso del Act', () => void perform(async () => {
            const oid = mission.desktop_pending;
            const operation = (await api('GET', '/axx-api/commands/operations?operation_id=' + encodeURIComponent(oid))).operation;
            if (!operation || operation.state !== 'awaiting_approval') throw Error('El paso ya no está pendiente.');
            if (!window.confirm('Autorizar este paso del Act?\n' + JSON.stringify(operation.inputs, null, 2))) return;
            await api('POST', '/axx-api/commands/execute', {operation_id:oid, approved:true});
            detail = await api('GET', base + '/' + selected);
          })));
          if (mission.status === 'RUNNING') for (const [action, label] of [['pause','Pausar'], ['resume','Reanudar'], ['cancel','Cancelar']]) {
            line.append(button(label, () => void perform(async () => {
              await api('POST', base + '/' + selected + '/run-control', {mission_id: mission.mission_id, action});
              detail = await api('GET', base + '/' + selected);
            })));
          }
          section.append(line);
          if (mission.instruction) section.append(el('span', 'Instrucción: ' + String(mission.instruction).slice(0, 240), 'notch-muted'));
          if (['RUNNING', 'PAUSED'].includes(mission.status)) {
            const fix = el('input', '', 'notch-field'); fix.placeholder = 'Corregir instrucción y continuar';
            fix.setAttribute('aria-label', 'Corregir misión ' + mission.mission_id);
            fix.value = correctionDraft[mission.mission_id] || '';
            fix.addEventListener('input', () => { correctionDraft[mission.mission_id] = fix.value; });
            section.append(fix, button('Corregir y continuar', () => void perform(async () => {
              const text = (correctionDraft[mission.mission_id] || '').trim();
              if (!text) throw Error('Escribe la corrección para la misión.');
              await api('POST', base + '/' + selected + '/run-correct', {mission_id: mission.mission_id, instruction: text});
              correctionDraft[mission.mission_id] = '';
              detail = await api('GET', base + '/' + selected);
            })));
          }
          if (mission.result !== undefined && mission.result !== null) {
            const rendered = typeof mission.result === 'string' ? mission.result : JSON.stringify(mission.result);
            section.append(el('span', 'Resultado: ' + rendered.slice(0, 400), 'notch-muted'));
          }
          for (const artifact of (mission.artifacts || []).slice(0, 6)) {
            const title = artifact && typeof artifact === 'object' ? (artifact.title || artifact.name || artifact.path || artifact.kind || 'artefacto') : String(artifact);
            section.append(el('span', 'Entregable: ' + String(title).slice(0, 180), 'notch-muted'));
          }
          for (const event of (mission.activity || []).slice(-6)) {
            section.append(el('span', [event.act_id, event.event_type, event.verification_status].filter(Boolean).join(' · '), 'notch-muted'));
          }
        }
        for (const transfer of (detail.transfers || []).slice(0, 5)) {
          const p = transfer.progress || {};
          section.append(el('span', 'transfer ' + transfer.kind + ' · ' + transfer.state + ' · ' +
            (p.done || 0) + '/' + (p.total || 0) + ' bytes', 'notch-muted'));
        }
        for (const event of (detail.events || []).slice(0, 5))
          section.append(el('span', event.kind + ' · ' + new Date(event.at_ms).toLocaleString(), 'notch-muted'));
      }
      if (items.some(i => i.path)) section.append(button('Crear Space con lo arrastrado', () => void perform(async () => {
        await suggestCreation();
      })));
      section.append(button(creating ? 'Cancelar creación' : 'Crear espacio', () => { creating = !creating; redraw(); }));
      if (creating) {
        if (suggestion) section.append(el('span', `Sugerencia: ${suggestion.type_label || TYPE_LABELS[suggestion.space_type] || suggestion.space_type} · ${suggestion.owner_act_id} · ${suggestion.reason || ''} (${suggestion.confidence || 'MEDIA'})`, 'notch-muted'));
        if (createReason) section.append(el('span', 'Selección automática: ' + createReason, 'notch-muted'));
        const field = el('input', '', 'notch-field'); field.placeholder = 'Nombre del espacio'; field.value = name;
        field.setAttribute('aria-label', 'Nombre del nuevo espacio');
        field.addEventListener('input', () => { name = field.value; }); section.append(field);
        const owners = allActIds();
        if (!owners.includes(createOwner)) createOwner = owners[0] || 'ATLAS';
        const owner = el('select', '', 'notch-field'); owner.setAttribute('aria-label', 'Act responsable');
        for (const id of owners) { const option = el('option', id); option.value = id; owner.append(option); }
        owner.value = createOwner; owner.addEventListener('change', () => { createOwner = owner.value; });
        section.append(owner);
        const type = el('select', '', 'notch-field');
        type.setAttribute('aria-label', 'Tipo de espacio');
        const availableTypes = ['LIGHT', 'BROWSER', 'WINDOW', 'DESKTOP', ...(remoteHosts.length ? ['REMOTE'] : []), 'TEAM'];
        for (const id of availableTypes) { const opt = el('option', TYPE_LABELS[id] || id); opt.value = id; type.append(opt); }
        if (!availableTypes.includes(createType)) createType = 'LIGHT';
        type.value = createType;
        section.append(type);
        const remote = el('select', '', 'notch-field'); remote.setAttribute('aria-label', 'Host remoto autorizado');
        for (const id of remoteHosts) { const opt = el('option', id); opt.value = id; remote.append(opt); }
        remote.hidden = createType !== 'REMOTE'; type.addEventListener('change', () => { createType = type.value; remote.hidden = createType !== 'REMOTE'; });
        section.append(remote);
        section.append(button('Sugerir configuración', () => void perform(async () => { await suggestCreation(); })));
        const members = el('select', '', 'notch-field'); members.multiple = true;
        members.setAttribute('aria-label', 'Acts adicionales del equipo');
        for (const id of owners) { const option = el('option', id); option.value = id; option.selected = createMembers.includes(id); members.append(option); }
        members.addEventListener('change', () => { createMembers = Array.from(members.selectedOptions, o => o.value); });
        section.append(members, button('Guardar espacio', () => {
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
    if (message) { const status = el('div', message, 'notch-muted'); status.setAttribute('role', 'status'); section.append(status); }
    container.append(section);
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
    if (!expanded || !host?.isConnected || !detail?.missions?.some(m => m.status === 'RUNNING') || busy) return;
    const sid = selected;
    try {
      const next = await api('GET', base + '/' + sid);
      if (selected === sid && detail?.space?.space_id === sid) { detail = next; redraw(); }
    } catch (_) { /* Preserve the last observed activity. */ }
  }, 3000);
  A.spacesPortal = {render};
})();
