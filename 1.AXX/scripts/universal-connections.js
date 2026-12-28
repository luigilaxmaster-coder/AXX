/* Universal Connection Center — Apple-inspired minimal hub over AXX Convergence API.
 * ZERO secrets stored in localStorage. Uses private authenticated backend endpoints only.
 */
(function (A) {
  'use strict';
  if (!A || A.universalConnections) return;

  const CATEGORIES = [
    { id: 'all', label: 'Todo' },
    { id: 'intelligence', label: 'Inteligencia' },
    { id: 'voice', label: 'Voz' },
    { id: 'creative', label: 'Creatividad' },
    { id: 'spatial', label: '3D y CAD' },
    { id: 'knowledge', label: 'Conocimiento' },
    { id: 'engineering', label: 'Bibliotecas' },
    { id: 'applications', label: 'Aplicaciones' },
    { id: 'automation', label: 'Automatización' },
    { id: 'agents', label: 'Agentes' },
    { id: 'devices', label: 'Dispositivos' },
    { id: 'development', label: 'Desarrollo' },
    { id: 'custom', label: 'Personalizado' },
  ];

  const PROFILES = [
    { id: 'auto', label: 'Automático' },
    { id: 'fast', label: 'Más rápido' },
    { id: 'max', label: 'Mejor calidad' },
    { id: 'economy', label: 'Económico' },
    { id: 'private_local', label: 'Privado/local' },
    { id: 'manual', label: 'Personalizado' },
  ];

  const STATE_LABELS = {
    available: 'Disponible',
    needs_config: 'Necesita configuración',
    connected: 'Conectado',
    verified: 'Verificado',
    partial: 'Parcial',
    degraded: 'Degradado',
    blocked: 'Bloqueado',
    incompatible: 'Incompatible',
  };

  const FLOW_MODES = [
    { id: 'preset', label: 'Preset oficial' },
    { id: 'url', label: 'URL compatible' },
    { id: 'mcp', label: 'Servidor MCP' },
    { id: 'openapi', label: 'Importar OpenAPI' },
    { id: 'a2a', label: 'Agente A2A' },
    { id: 'obsidian', label: 'Vault Obsidian' },
    { id: 'sdk', label: 'Extensión SDK' },
  ];

  const state = {
    category: 'all',
    profile: 'auto',
    flow: 'preset',
    capabilities: [],
    statusText: 'Listo para consultar el ecosistema.',
  };

  const api = async (method, sub, body) => {
    if (typeof A.backendRequest !== 'function') {
      throw new Error('Requiere Axx Desktop conectado al backend privado.');
    }
    const res = await A.backendRequest(method, '/axx-api/agents/v1/convergence/' + sub, body);
    if (res && res.error) throw new Error(res.error.message || res.error);
    return res;
  };

  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  };

  const host = document.getElementById('view-settings');
  const root = document.createElement('section');
  root.id = 'uc-center';
  root.setAttribute('aria-label', 'Centro Universal de Conexiones');
  if (host) host.append(root);

  function render() {
    root.replaceChildren();
    const header = el('div', 'uc-header');
    const titles = el('div');
    titles.append(
      el('h3', 'uc-title', 'Centro Universal de Conexiones'),
      el('p', 'uc-subtitle', state.statusText)
    );
    const profiles = el('div', 'uc-profile-row');
    for (const p of PROFILES) {
      const btn = el('button', 'uc-pill', p.label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.profile === p.id));
      btn.onclick = () => { state.profile = p.id; render(); };
      profiles.append(btn);
    }
    const refreshBtn = el('button', 'uc-btn', 'Actualizar');
    refreshBtn.type = 'button';
    refreshBtn.onclick = () => void refresh();
    profiles.append(refreshBtn);
    header.append(titles, profiles);

    const catRow = el('div', 'uc-cats');
    for (const c of CATEGORIES) {
      const btn = el('button', 'uc-pill', c.label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.category === c.id));
      btn.onclick = () => { state.category = c.id; render(); };
      catRow.append(btn);
    }

    const grid = el('div', 'uc-grid');
    const filtered = state.category === 'all'
      ? state.capabilities
      : state.capabilities.filter(c => String(c.category || 'custom').toLowerCase() === state.category);
    if (!filtered.length) {
      grid.append(el('p', 'uc-meta', 'Sin capacidades cargadas en esta categoría todavía. Pulsa Actualizar o añade una conexión guiada.'));
    } else {
      for (const cap of filtered.slice(0, 60)) {
        const card = el('article', 'uc-card');
        const head = el('div', 'uc-card-head');
        const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
        const badge = el('span', 'uc-badge', STATE_LABELS[hs]);
        badge.dataset.state = hs;
        head.append(el('h4', 'uc-card-title', cap.title || cap.capability_id), badge);
        const meta = el('p', 'uc-meta', `${cap.provider_id} · ${cap.transport} · ${cap.native_vs_tool === 'native_model' ? 'Modelo nativo' : 'Adaptador'}`);
        const actions = el('div', 'uc-actions');
        const testBtn = el('button', 'uc-btn', 'Probar');
        testBtn.type = 'button';
        testBtn.onclick = () => void runAction('POST', 'connections/test', { capability_id: cap.capability_id });
        const toggleBtn = el('button', 'uc-btn', cap.paused ? 'Reanudar' : 'Pausar');
        toggleBtn.type = 'button';
        toggleBtn.onclick = () => void runAction('POST', cap.paused ? 'connections/resume' : 'connections/pause', { capability_id: cap.capability_id });
        const discBtn = el('button', 'uc-btn', 'Desconectar');
        discBtn.type = 'button';
        discBtn.onclick = () => void runAction('POST', 'connections/disconnect', { capability_id: cap.capability_id });
        actions.append(testBtn, toggleBtn, discBtn);
        card.append(head, meta, actions);
        grid.append(card);
      }
    }

    const guided = el('div', 'uc-guided');
    guided.append(el('strong', null, 'Añadir conexión guiada'));
    const flowRow = el('div', 'uc-guided-row');
    const select = el('select');
    select.setAttribute('aria-label', 'Tipo de integración');
    for (const f of FLOW_MODES) {
      const opt = el('option', null, f.label);
      opt.value = f.id;
      opt.selected = f.id === state.flow;
      select.append(opt);
    }
    select.onchange = () => { state.flow = select.value; render(); };
    const nameInput = el('input');
    nameInput.placeholder = 'Identificador o nombre (sin credenciales aquí)';
    nameInput.autocomplete = 'off';
    const targetInput = el('input');
    targetInput.placeholder = state.flow === 'obsidian' ? 'Ruta local del vault autorizado' : 'URL HTTPS o loopback';
    targetInput.autocomplete = 'off';
    const connectBtn = el('button', 'uc-btn', 'Conectar');
    connectBtn.type = 'button';
    connectBtn.onclick = () => void handleGuidedConnect(nameInput.value.trim(), targetInput.value.trim());
    flowRow.append(select, nameInput, targetInput, connectBtn);
    guided.append(flowRow);

    const adv = el('details');
    adv.style.marginTop = '10px';
    adv.append(
      el('summary', 'uc-meta', 'Avanzado y seguridad'),
      el('p', 'uc-meta', 'Las credenciales nunca se guardan en localStorage: permanecen en el Vault privado del backend. Compras automáticas desactivadas y reserva AX Connect 30% preservada.')
    );

    root.append(header, catRow, grid, guided, adv);
  }

  async function runAction(method, sub, body) {
    try {
      await api(method, sub, body);
      await refresh();
    } catch (err) {
      state.statusText = err.message || 'No se pudo completar la operación.';
      render();
    }
  }

  async function handleGuidedConnect(name, target) {
    if (!name || !target) {
      state.statusText = 'Completa nombre y destino para continuar.';
      render();
      return;
    }
    if (state.flow === 'a2a') {
      await runAction('POST', 'a2a/discover', { agent: target });
    } else if (state.flow === 'obsidian') {
      await runAction('POST', 'obsidian/vaults/authorize', { vault_id: name, name, root_path: target });
    } else {
      state.statusText = `Flujo "${state.flow}" preparado para ${name}. Usa el formulario correspondiente sin guardar claves en el cliente.`;
      render();
    }
  }

  async function refresh() {
    try {
      const ov = await api('GET', 'overview');
      const caps = await api('GET', 'capabilities');
      state.capabilities = (caps && caps.capabilities) || [];
      state.statusText = `${ov.total_capabilities || state.capabilities.length} capacidades · ${ov.extensions_installed || 0} extensiones · perfil ${state.profile}`;
    } catch (err) {
      state.statusText = err.message || 'Backend de convergencia no disponible.';
    }
    render();
  }

  if (A.FEATURES && Array.isArray(A.FEATURES)) {
    A.FEATURES.push({
      id: 'universal-connections',
      family: 'settings',
      title: 'Centro Universal',
      view: 'settings',
      description: 'Conecta modelos, voz, creatividad, 3D/CAD, Obsidian, MCP, OpenAPI y agentes A2A.',
      availability: 'ECOSISTEMA UNIVERSAL',
    });
  }

  render();
  A.universalConnections = {
    categories: CATEGORIES,
    profiles: PROFILES,
    states: STATE_LABELS,
    refresh,
    render,
    setCategory(id) { state.category = id; render(); },
    setProfile(id) { state.profile = id; render(); },
  };
})(window.Axx);
