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
  let expanded = false, selected = '', instruction = '', message = '', spaces = null;
  let profiles = [], detail = null, host, items = [], busy = false, creating = false, name = '';
  let previewSpace = '', previewImage = '';
  let resourcePath = '', lastResourcePath = '', resourceView = null;
  let shareBrowser = false, missionProvider = 'ollama_cloud';
  async function browserCommand(inputs) {
    if (!window.confirm('Autorizar esta operación del navegador aislado\n' + JSON.stringify(inputs, null, 2))) return false;
    const pending = await api('POST', '/axx-api/commands/prepare', {
      command_id: 'axx.spaces.browser.control', inputs, operation_id: crypto.randomUUID(), delivery_mode: 'background'
    });
    if (pending.error) throw Error(pending.error.message || 'No se preparó la operación.');
    let result = await api('POST', '/axx-api/commands/execute', {operation_id: pending.operation_id, approved: true});
    for (let i = 0; i < 160 && ['prepared','running','queued'].includes(result.state); i++) {
      await new Promise(resolve => setTimeout(resolve, 250));
      result = (await api('GET', '/axx-api/commands/operations?operation_id=' + encodeURIComponent(pending.operation_id))).operation;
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
  const redraw = () => { if (host?.isConnected) render(host, items); };
  async function perform(fn) {
    if (busy) return;
    busy = true; message = ''; redraw();
    try { await fn(); } catch (e) { message = e.message || String(e); }
    finally { busy = false; redraw(); }
  }
  async function load() {
    const result = await api('GET', base);
    spaces = result.spaces || [];
    if (!spaces.some(s => s.space_id === selected)) selected = spaces.find(s => s.owner_act_id === 'FORGE')?.space_id || spaces[0]?.space_id || '';
    const resultProfiles = await api('GET', '/axx-api/agents/v1/profiles').catch(() => ({}));
    profiles = resultProfiles.profiles || [];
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
    container.querySelector(':scope > .axx-space-portal')?.remove();
    host = container; items = portalItems || [];
    const section = el('section', '', 'notch-surface-block axx-space-portal');
    const toggle = button(expanded ? 'Cerrar Spaces' : 'Spaces · Galería', () => {
      expanded = !expanded; redraw();
      if (expanded && !spaces) void perform(load);
    });
    toggle.setAttribute('aria-expanded', String(expanded)); section.append(toggle);
    if (expanded && spaces) {
      const select = el('select', '', 'notch-field');
      select.setAttribute('aria-label', 'Espacio y especialista');
      for (const s of spaces) {
        const opt = el('option', s.display_name + ' · ' + s.lifecycle_state);
        opt.value = s.space_id; opt.selected = s.space_id === selected; select.append(opt);
      }
      select.addEventListener('change', () => {
        selected = select.value; detail = null; previewSpace = previewImage = ''; shareBrowser = false;
        resourcePath = ''; resourceView = null; redraw();
      });
      const current = spaces.find(s => s.space_id === selected);
      const row = el('div', '', 'axx-space-heading');
      const face = current && portrait(current.owner_act_id);
      if (face) row.append(face);
      row.append(el('strong', current?.display_name || 'Spaces')); section.append(row, select);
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
        void perform(async () => {
          if (!current || !instruction.trim()) throw Error('Selecciona un espacio y escribe un objetivo.');
          let revision = current.revision, copy = '';
          if (resource) {
            const intake = await api('POST', base + '/' + selected + '/resources', {path: resource.path});
            const prepared = await api('POST', base + '/' + selected + '/prepare-resource',
              {resource_id: intake.resource.resource_id, revision: intake.space.revision});
            copy = prepared.resource.path; revision = prepared.space.revision;
            if (!prepared.resource.prepared) throw Error('No se confirmó la copia.');
          }
          const goal = instruction.trim() + (copy ? '\nRecurso autorizado: ' + copy : '');
          const result = await api('POST', base + '/' + selected + '/run', {
            instruction: goal, revision, provider: selectedProvider, include_browser_context: includeBrowser
          });
          if (!result.mission?.mission_id) throw Error('No se confirmó la misión.');
          message = 'Misión · ' + result.mission.mission_id; instruction = ''; shareBrowser = false;
          await load();
        });
      });
      start.disabled = busy || current?.lifecycle_state !== 'READY'; section.append(start);
      if (current) {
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
        for (const mission of detail.missions || []) {
          const line = el('div', mission.mission_id + ' · ' + mission.status, 'axx-space-heading');
          if (mission.status === 'RUNNING') for (const [action, label] of [['pause','Pausar'], ['resume','Reanudar'], ['cancel','Cancelar']]) {
            line.append(button(label, () => void perform(async () => {
              await api('POST', base + '/' + selected + '/run-control', {mission_id: mission.mission_id, action});
              detail = await api('GET', base + '/' + selected);
            })));
          }
          section.append(line);
          for (const event of (mission.activity || []).slice(-6)) {
            section.append(el('span', [event.act_id, event.event_type, event.verification_status].filter(Boolean).join(' · '), 'notch-muted'));
          }
        }
        for (const event of (detail.events || []).slice(0, 5))
          section.append(el('span', event.kind + ' · ' + new Date(event.at_ms).toLocaleString(), 'notch-muted'));
      }
      section.append(button(creating ? 'Cancelar creación' : 'Crear espacio', () => { creating = !creating; redraw(); }));
      if (creating) {
        const field = el('input', '', 'notch-field'); field.placeholder = 'Nombre del espacio'; field.value = name;
        field.setAttribute('aria-label', 'Nombre del nuevo espacio');
        field.addEventListener('input', () => { name = field.value; }); section.append(field);
        const owner = el('select', '', 'notch-field'); owner.setAttribute('aria-label', 'Act responsable');
        const owners = [...new Set(spaces.map(s => s.owner_act_id))];
        for (const id of owners) { const option = el('option', id); option.value = id; owner.append(option); }
        section.append(owner);
        const type = el('select', '', 'notch-field');
        type.setAttribute('aria-label', 'Tipo de espacio');
        for (const id of ['LIGHT', 'BROWSER']) { const opt = el('option', id); opt.value = id; type.append(opt); }
        section.append(type);
        const members = el('select', '', 'notch-field'); members.multiple = true;
        members.setAttribute('aria-label', 'Acts adicionales del equipo');
        for (const id of owners) { const option = el('option', id); option.value = id; members.append(option); }
        section.append(members, button('Guardar espacio', () => {
          const ids = Array.from(members.selectedOptions, o => o.value).filter(id => id !== owner.value);
          const ownerId = owner.value;
          void perform(async () => {
            if (!name.trim()) throw Error('Escribe un nombre.');
            const result = await api('POST', base, {owner_act_id: ownerId, display_name: name.trim(),
              member_act_ids: [ownerId, ...ids], space_type: type.value, idempotency_key: crypto.randomUUID()});
            selected = result.space.space_id; detail = null; creating = false; name = ''; await load();
          });
        }));
      }
    }
    if (message) { const status = el('div', message, 'notch-muted'); status.setAttribute('role', 'status'); section.append(status); }
    container.append(section);
  }
  // Refresh only the selected, visible activity viewer while work is running.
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
