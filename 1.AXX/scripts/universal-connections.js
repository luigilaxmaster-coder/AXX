/* Universal Connection Center — Apple-inspired dual-theme hub over AXX Convergence API.
 * ZERO credentials or state stored in localStorage. Private authenticated backend only.
 */
(function (A) {
  'use strict';
  if (!A || A.universalConnections) return;

  const ICONS = {
    hub: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><circle cx="5" cy="6" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="5" cy="18" r="2"/><circle cx="19" cy="18" r="2"/><path d="M7 7.5 10 10M17 7.5 14 10M7 16.5 10 14M17 16.5 14 14"/></svg>',
    all: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
    intelligence: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/><circle cx="12" cy="12" r="4"/></svg>',
    voice: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    creative: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 2.4 5.6L20 11l-5.6 2.4L12 19l-2.4-5.6L4 11l5.6-2.4Z"/></svg>',
    spatial: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 4 7.5v9L12 21l8-4.5v-9Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/></svg>',
    knowledge: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5Z"/><path d="M4 5.5v15"/></svg>',
    engineering: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6M10 3v5l-4.5 9a2 2 0 0 0 1.8 3h9.4a2 2 0 0 0 1.8-3L14 8V3"/></svg>',
    applications: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="14" rx="2"/><path d="M3 9h18M8 21h8"/></svg>',
    automation: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2 4 14h7l-1 8 10-12h-7Z"/></svg>',
    agents: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="7" width="14" height="11" rx="3"/><path d="M12 3v4M9 12h.01M15 12h.01M9 15h6"/></svg>',
    devices: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></svg>',
    development: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/></svg>',
    custom: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 4 6.5v5.5c0 4.5 3.4 8.2 8 9 4.6-.8 8-4.5 8-9V6.5Z"/><path d="m9 12 2 2 4-4"/></svg>',
    ledger: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v20M17 6H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>',
    layers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 9 5-9 5-9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></svg>',
  };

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
    { id: 'preset', label: 'Preset oficial', namePlaceholder: 'Nombre de la conexión', targetPlaceholder: 'URL HTTPS o loopback del preset' },
    { id: 'url', label: 'URL compatible', namePlaceholder: 'Ej. DeepSeek o vLLM local', targetPlaceholder: 'https://api.ejemplo.com/v1' },
    { id: 'mcp', label: 'Servidor MCP', namePlaceholder: 'Ej. mcp-github', targetPlaceholder: 'https://... o http://127.0.0.1:4000/mcp' },
    { id: 'openapi', label: 'Importar OpenAPI', namePlaceholder: 'spec-id', targetPlaceholder: 'URL OpenAPI 3.0/3.1' },
    { id: 'a2a', label: 'Agente A2A', namePlaceholder: 'agent-id', targetPlaceholder: 'https://agente/.well-known/agent.json' },
    { id: 'obsidian', label: 'Vault Obsidian', namePlaceholder: 'Ej. Proyectos', targetPlaceholder: 'Ruta local del vault autorizado' },
    { id: 'sdk', label: 'Extensión SDK', namePlaceholder: 'ext.mi.adaptador', targetPlaceholder: 'Manifiesto revisado o ruta local' },
  ];

  const QUICK_PRESETS = [
    { name: 'Ollama Cloud', target: 'https://ollama.com/v1', flow: 'preset' },
    { name: 'OpenRouter', target: 'https://openrouter.ai/api/v1', flow: 'preset' },
    { name: 'DeepSeek', target: 'https://api.deepseek.com/v1', flow: 'preset' },
    { name: 'ElevenLabs', target: 'https://api.elevenlabs.io/v1', flow: 'preset' },
    { name: 'ComfyUI Local', target: 'http://127.0.0.1:8188', flow: 'url' },
    { name: 'Blender', target: 'local://blender', flow: 'sdk' },
    { name: 'Poly Haven', target: 'https://api.polyhaven.com', flow: 'preset' },
    { name: 'Obsidian Vault', target: 'C:\\Vaults\\Principal', flow: 'obsidian' },
    { name: 'n8n Local', target: 'http://127.0.0.1:5678', flow: 'url' },
  ];

  const state = {
    category: 'all',
    profile: 'auto',
    flow: 'preset',
    searchQuery: '',
    stateFilter: 'all',
    expandedId: null,
    studioOpen: false,
    wizardName: '',
    wizardTarget: '',
    overview: null,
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

  const iconEl = (name) => {
    const span = el('span');
    span.setAttribute('aria-hidden', 'true');
    span.innerHTML = ICONS[name] || ICONS.custom;
    return span.firstChild || span;
  };

  const host = document.getElementById('view-settings');
  const root = document.createElement('section');
  root.id = 'uc-center';
  root.setAttribute('aria-label', 'Centro Universal de Conexiones');
  if (host) host.append(root);

  function syncStudioMount() {
    if (root.classList && typeof root.classList.toggle === 'function') {
      root.classList.toggle('uc-studio', state.studioOpen);
    }
    const targetParent = state.studioOpen ? (document.body || host) : host;
    if (targetParent && root.parentNode !== targetParent && typeof targetParent.append === 'function') {
      targetParent.append(root);
    }
  }

  function openStudio() {
    state.studioOpen = true;
    syncStudioMount();
    render();
    void refresh();
  }

  function closeStudio() {
    state.studioOpen = false;
    syncStudioMount();
    render();
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && state.studioOpen) closeStudio();
    });
  }

  function categoryCount(catId) {
    if (catId === 'all') return state.capabilities.length;
    return state.capabilities.filter(c => String(c.category || 'custom').toLowerCase() === catId).length;
  }

  function filteredCapabilities() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.capabilities.filter(c => {
      const cat = String(c.category || 'custom').toLowerCase();
      if (state.category !== 'all' && cat !== state.category) return false;
      const hs = STATE_LABELS[c.health_status] ? c.health_status : 'available';
      if (state.stateFilter !== 'all' && hs !== state.stateFilter) return false;
      if (q) {
        const hay = `${c.title || ''} ${c.capability_id || ''} ${c.provider_id || ''} ${c.transport || ''} ${cat}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderKpis() {
    const wrap = el('div', 'uc-kpis');
    const ov = state.overview || {};
    const total = state.capabilities.length || ov.total_capabilities || 0;
    const active = state.capabilities.filter(c => (c.health_status === 'verified' || c.health_status === 'connected') && !c.paused).length;
    const extCount = (ov.extensions_installed || 0) + (ov.openapi_specs || 0) + (ov.a2a_agents || 0);
    const ledgerUsd = ov.cost_ledger && typeof ov.cost_ledger.total_actual_or_estimated_usd === 'number'
      ? '$' + ov.cost_ledger.total_actual_or_estimated_usd.toFixed(2)
      : '$0.00';

    const items = [
      { label: 'Capacidades activas', value: `${active} / ${total}`, sub: 'Conectadas o verificadas', icon: 'intelligence' },
      { label: 'Protocolos y SDK', value: String(extCount), sub: `${ov.openapi_specs || 0} OpenAPI · ${ov.a2a_agents || 0} A2A · ${ov.extensions_installed || 0} SDK`, icon: 'layers' },
      { label: 'Guardia de seguridad', value: 'Activa', sub: 'Vault DPAPI · Compras OFF · AX 30%', icon: 'shield' },
      { label: 'Coste y Ledger', value: ledgerUsd, sub: 'Sin recargas automáticas', icon: 'ledger' },
    ];
    for (const item of items) {
      const tile = el('div', 'uc-kpi');
      const top = el('div', 'uc-kpi-top');
      top.append(el('span', null, item.label), iconEl(item.icon));
      tile.append(top, el('div', 'uc-kpi-value', item.value), el('div', 'uc-kpi-sub', item.sub));
      wrap.append(tile);
    }
    return wrap;
  }

  function renderCard(cap) {
    const cat = String(cap.category || 'custom').toLowerCase();
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const expanded = state.expandedId === cap.capability_id;
    const card = el('article', 'uc-card');
    card.dataset.capabilityId = cap.capability_id;
    card.dataset.expanded = String(expanded);

    const head = el('div', 'uc-card-head');
    const idBox = el('div', 'uc-card-id');
    const iconBox = el('div', 'uc-cat-icon');
    iconBox.append(iconEl(cat));
    const textBox = el('div');
    textBox.append(
      el('h4', 'uc-card-title', cap.title || cap.capability_id),
      el('p', 'uc-card-provider', cap.provider_id || 'local')
    );
    idBox.append(iconBox, textBox);

    const badge = el('span', 'uc-badge', STATE_LABELS[hs]);
    badge.dataset.state = hs;
    head.append(idBox, badge);

    const chips = el('div', 'uc-chips');
    chips.append(
      el('span', 'uc-chip', cap.transport || 'sdk'),
      el('span', cap.native_vs_tool === 'native_model' ? 'uc-chip uc-chip-accent' : 'uc-chip',
        cap.native_vs_tool === 'native_model' ? 'Modelo nativo' : 'Adaptador')
    );
    if (typeof cap.latency_ms_estimate === 'number') {
      chips.append(el('span', 'uc-chip', `${Math.round(cap.latency_ms_estimate)} ms`));
    }
    const billable = cap.cost_model && cap.cost_model.billable;
    chips.append(el('span', 'uc-chip', billable ? 'Facturable' : 'Sin coste'));

    card.append(head, chips);

    if (expanded) {
      const insp = el('div', 'uc-inspector');
      const inM = Array.isArray(cap.input_modalities) ? cap.input_modalities.join(', ') : 'text';
      const outM = Array.isArray(cap.output_modalities) ? cap.output_modalities.join(', ') : 'text';
      const perms = Array.isArray(cap.permissions) && cap.permissions.length ? cap.permissions.join(', ') : 'ninguno';
      const rows = [
        ['Modalidades', `${inM} -> ${outM}`],
        ['Auth', cap.auth_mode || 'none'],
        ['Permisos', perms],
        ['Verificación', cap.verification_criteria || 'contract'],
        ['Esquema', cap.schema_sha256 ? String(cap.schema_sha256).slice(0, 12) : 'n/a'],
      ];
      for (const [k, v] of rows) {
        const r = el('div', 'uc-insp-row');
        r.append(el('span', 'uc-insp-k', k), el('span', 'uc-insp-v', v));
        insp.append(r);
      }
      const authBtn = el('button', 'uc-btn uc-btn-primary', 'Autorizar alcance');
      authBtn.type = 'button';
      authBtn.onclick = () => void runAction('POST', 'connections/permissions', {
        capability_id: cap.capability_id,
        scopes: Array.isArray(cap.permissions) && cap.permissions.length ? cap.permissions : ['capability:use'],
      });
      insp.append(authBtn);
      card.append(insp);
    }

    const actions = el('div', 'uc-actions');
    const testBtn = el('button', 'uc-btn', 'Probar');
    testBtn.type = 'button';
    testBtn.onclick = () => void runAction('POST', 'connections/test', { capability_id: cap.capability_id });

    const detBtn = el('button', 'uc-btn', expanded ? 'Ocultar' : 'Detalles');
    detBtn.type = 'button';
    detBtn.setAttribute('aria-expanded', String(expanded));
    detBtn.onclick = () => {
      state.expandedId = expanded ? null : cap.capability_id;
      render();
    };

    const toggleBtn = el('button', 'uc-btn', cap.paused ? 'Reanudar' : 'Pausar');
    toggleBtn.type = 'button';
    toggleBtn.onclick = () => void runAction('POST', cap.paused ? 'connections/resume' : 'connections/pause', { capability_id: cap.capability_id });

    const discBtn = el('button', 'uc-btn uc-btn-danger', 'Desconectar');
    discBtn.type = 'button';
    discBtn.onclick = () => void runAction('POST', 'connections/disconnect', { capability_id: cap.capability_id });

    actions.append(testBtn, detBtn, toggleBtn, discBtn);
    card.append(actions);
    return card;
  }

  function renderWizard() {
    const wiz = el('div', 'uc-wizard');
    wiz.id = 'uc-wizard';
    const head = el('div', 'uc-wizard-head');
    head.append(
      el('h4', 'uc-wizard-title', 'Añadir conexión guiada'),
      el('span', 'uc-result-count', 'Sin JSON manual · Sin secretos en navegador')
    );

    const tabs = el('div', 'uc-wizard-tabs');
    for (const f of FLOW_MODES) {
      const btn = el('button', 'uc-pill', f.label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.flow === f.id));
      btn.onclick = () => { state.flow = f.id; render(); };
      tabs.append(btn);
    }

    const presets = el('div', 'uc-presets');
    for (const p of QUICK_PRESETS) {
      const chip = el('button', 'uc-preset-chip', p.name);
      chip.type = 'button';
      chip.onclick = () => {
        state.flow = p.flow;
        state.wizardName = p.name;
        state.wizardTarget = p.target;
        render();
      };
      presets.append(chip);
    }

    const curFlow = FLOW_MODES.find(f => f.id === state.flow) || FLOW_MODES[0];
    const row = el('div', 'uc-guided-row');
    const nameInput = el('input', 'uc-input');
    nameInput.placeholder = curFlow.namePlaceholder;
    nameInput.value = state.wizardName;
    nameInput.autocomplete = 'off';
    nameInput.oninput = () => { state.wizardName = nameInput.value; };

    const targetInput = el('input', 'uc-input');
    targetInput.placeholder = curFlow.targetPlaceholder;
    targetInput.value = state.wizardTarget;
    targetInput.autocomplete = 'off';
    targetInput.oninput = () => { state.wizardTarget = targetInput.value; };

    const connectBtn = el('button', 'uc-btn uc-btn-primary', 'Conectar');
    connectBtn.type = 'button';
    connectBtn.onclick = () => void handleGuidedConnect(nameInput.value.trim(), targetInput.value.trim());

    row.append(nameInput, targetInput, connectBtn);

    const adv = el('details', 'uc-security-note');
    adv.append(
      el('summary', null, 'Avanzado y seguridad'),
      el('p', null, 'Las credenciales nunca se almacenan en el navegador: permanecen en el Vault privado del backend (DPAPI). Compras automáticas desactivadas y reserva AX Connect 30% preservada.')
    );

    wiz.append(head, tabs, presets, row, adv);
    return wiz;
  }

  function render() {
    syncStudioMount();
    root.replaceChildren();
    const shell = el('div', 'uc-shell');

    const header = el('div', 'uc-header');
    const top = el('div', 'uc-header-top');
    const titleGroup = el('div', 'uc-title-group');
    const emblem = el('div', 'uc-emblem');
    emblem.append(iconEl('hub'));
    const titles = el('div');
    titles.append(
      el('h3', 'uc-title', 'Centro Universal de Conexiones'),
      el('p', 'uc-subtitle', state.statusText)
    );
    titleGroup.append(emblem, titles);

    const headerActions = el('div', 'uc-header-actions');
    const refreshBtn = el('button', 'uc-btn', 'Actualizar');
    refreshBtn.type = 'button';
    refreshBtn.onclick = () => void refresh();
    const newConnBtn = el('button', 'uc-btn uc-btn-primary', '+ Conectar');
    newConnBtn.type = 'button';
    newConnBtn.onclick = () => {
      const target = root.querySelector ? root.querySelector('#uc-wizard') : null;
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    };
    const modeBtn = el('button', 'uc-btn', state.studioOpen ? 'Cerrar' : 'Pantalla completa');
    modeBtn.type = 'button';
    modeBtn.onclick = () => {
      if (state.studioOpen) closeStudio();
      else openStudio();
    };
    headerActions.append(refreshBtn, newConnBtn, modeBtn);
    top.append(titleGroup, headerActions);

    const seg = el('div', 'uc-segmented');
    seg.setAttribute('role', 'group');
    seg.setAttribute('aria-label', 'Perfil de selección');
    for (const p of PROFILES) {
      const btn = el('button', 'uc-seg-btn', p.label);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.profile === p.id));
      btn.onclick = () => { state.profile = p.id; render(); };
      seg.append(btn);
    }
    header.append(top, seg);

    const kpis = renderKpis();

    const toolbar = el('div', 'uc-toolbar');
    const searchWrap = el('div', 'uc-search-wrap');
    searchWrap.append(iconEl('search'));
    const searchInput = el('input', 'uc-search-input');
    searchInput.type = 'search';
    searchInput.placeholder = 'Buscar proveedor, modelo, transporte o capacidad…';
    searchInput.setAttribute('aria-label', 'Buscar capacidades');
    searchInput.value = state.searchQuery;
    searchInput.oninput = () => { state.searchQuery = searchInput.value; render(); };
    searchWrap.append(searchInput);

    const stateSelect = el('select', 'uc-select');
    stateSelect.setAttribute('aria-label', 'Filtrar por estado');
    const allOpt = el('option', null, 'Todos los estados');
    allOpt.value = 'all';
    allOpt.selected = state.stateFilter === 'all';
    stateSelect.append(allOpt);
    for (const [k, label] of Object.entries(STATE_LABELS)) {
      const opt = el('option', null, label);
      opt.value = k;
      opt.selected = state.stateFilter === k;
      stateSelect.append(opt);
    }
    stateSelect.onchange = () => { state.stateFilter = stateSelect.value; render(); };

    const filtered = filteredCapabilities();
    toolbar.append(searchWrap, stateSelect, el('span', 'uc-result-count', `${filtered.length} ${filtered.length === 1 ? 'resultado' : 'resultados'}`));

    const catRow = el('div', 'uc-cats');
    for (const c of CATEGORIES) {
      const btn = el('button', 'uc-pill');
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.category === c.id));
      btn.append(iconEl(c.id), el('span', null, c.label), el('span', 'uc-count', String(categoryCount(c.id))));
      btn.onclick = () => { state.category = c.id; render(); };
      catRow.append(btn);
    }

    const grid = el('div', 'uc-grid');
    if (!filtered.length) {
      grid.append(el('div', 'uc-empty', 'Sin capacidades que coincidan con este filtro. Ajusta la búsqueda o añade una conexión guiada abajo.'));
    } else {
      for (const cap of filtered.slice(0, 60)) {
        grid.append(renderCard(cap));
      }
    }

    shell.append(header, kpis, toolbar, catRow, grid, renderWizard());
    root.append(shell);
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
      state.statusText = `Flujo "${state.flow}" preparado para ${name}. Configura su clave únicamente en el Vault del backend.`;
      render();
    }
  }

  async function refresh() {
    try {
      const ov = await api('GET', 'overview');
      const caps = await api('GET', 'capabilities');
      state.overview = ov || null;
      state.capabilities = (caps && caps.capabilities) || [];
      const total = (ov && ov.total_capabilities) || state.capabilities.length;
      const ext = (ov && ov.extensions_installed) || 0;
      state.statusText = `${total} capacidades sincronizadas · ${ext} extensiones SDK · perfil ${state.profile}`;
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
    open: openStudio,
    close: closeStudio,
    refresh,
    render,
    setCategory(id) { state.category = id; render(); },
    setProfile(id) { state.profile = id; render(); },
    setSearch(q) { state.searchQuery = String(q || ''); render(); },
    setStateFilter(st) { state.stateFilter = String(st || 'all'); render(); },
    toggleInspector(id) { state.expandedId = state.expandedId === id ? null : id; render(); },
    setFlow(flow) { state.flow = String(flow || 'preset'); render(); },
  };
})(window.Axx);
