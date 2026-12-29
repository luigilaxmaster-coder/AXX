/* Universal Connection Center — macOS Sequoia Master-Detail Studio.
 * Full create/edit/icon-picker/probe/toggle/delete lifecycle over AXX Convergence API.
 * ZERO localStorage calls. ZERO secrets persisted in the browser.
 */
(function (A) {
  'use strict';
  if (!A || A.universalConnections) return;

  // 20 crisp monochrome SF-inspired vector icons (usable for brands & custom connections).
  const ICON_PATHS = {
    sparkles: '<path d="m12 3 2.1 5.4L19.5 10.5l-5.4 2.1L12 18l-2.1-5.4L4.5 10.5l5.4-2.1Z"/><path d="M19 3v3M20.5 4.5h-3"/>',
    brain: '<path d="M9.5 4a3 3 0 0 0-3 3v.5A2.5 2.5 0 0 0 5 10a2.5 2.5 0 0 0 1 2 2.5 2.5 0 0 0 1.5 4.5H9a3 3 0 0 0 3 3V4Z"/><path d="M14.5 4a3 3 0 0 1 3 3v.5A2.5 2.5 0 0 1 19 10a2.5 2.5 0 0 1-1 2 2.5 2.5 0 0 1-1.5 4.5H15a3 3 0 0 1-3 3V4Z"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
    waveform: '<path d="M4 12v1M8 8v8M12 5v14M16 9v6M20 11v2"/>',
    palette: '<circle cx="12" cy="12" r="9"/><circle cx="9" cy="9" r="1"/><circle cx="14.5" cy="8.5" r="1"/><circle cx="8" cy="14" r="1"/><circle cx="15" cy="14.5" r="1"/>',
    film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
    cube: '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    compass: '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2.2 5.2-5.2 2.2 2.2-5.2Z"/>',
    book: '<path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15H7.5A2.5 2.5 0 0 0 5 20.5Z"/><path d="M5 5.5v15"/>',
    diamond: '<path d="M12 3 4 10l8 11 8-11Z"/><path d="m4 10 8 2 8-2"/>',
    flask: '<path d="M9 3h6M10 3v5l-4.5 9a2 2 0 0 0 1.8 3h9.4a2 2 0 0 0 1.8-3L14 8V3"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 10-12h-7Z"/>',
    code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    git: '<circle cx="6" cy="6" r="2.2"/><circle cx="18" cy="6" r="2.2"/><circle cx="6" cy="18" r="2.2"/><path d="M6 8.2v7.6M18 8.2v1a4 4 0 0 1-4 4H8.2"/>',
    bot: '<rect x="5" y="7" width="14" height="11" rx="3"/><path d="M12 3v4M9.2 12h.01M14.8 12h.01M9 15.2h6"/>',
    globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
    database: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.66 3.13 3 7 3s7-1.34 7-3V6M5 12v6c0 1.66 3.13 3 7 3s7-1.34 7-3v-6"/>',
    plug: '<path d="M9 3v5M15 3v5M6.5 8h11v3a5.5 5.5 0 0 1-11 0ZM12 16.5V21"/>',
  };

  const UI_ICONS = {
    all: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
    active: '<circle cx="12" cy="12" r="8"/><path d="m8.8 12.2 2.2 2.2 4.4-4.6"/>',
    attention: '<path d="M12 4 3.5 19h17Z"/><path d="M12 9.5v4.5M12 16.5h.01"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.6L20 8.5"/><path d="M20 4v4.5h-4.5"/>',
    shield: '<path d="M12 3 4.5 6.2V12c0 4.2 3.1 7.7 7.5 8.8 4.4-1.1 7.5-4.6 7.5-8.8V6.2Z"/><path d="m9 12.2 2 2 4-4"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    expand: '<path d="M15 4h5v5M9 20H4v-5M20 4l-6 6M4 20l6-6"/>',
  };

  const ICON_IDS = Object.keys(ICON_PATHS);
  const COLORS = ['indigo', 'ocean', 'mint', 'violet', 'amber', 'rose', 'obsidian', 'graphite'];

  const CATEGORIES = [
    { id: 'all', label: 'Todas', icon: 'all' },
    { id: 'intelligence', label: 'Inteligencia', icon: 'sparkles' },
    { id: 'voice', label: 'Voz', icon: 'mic' },
    { id: 'creative', label: 'Creatividad', icon: 'palette' },
    { id: 'spatial', label: '3D y CAD', icon: 'cube' },
    { id: 'knowledge', label: 'Conocimiento', icon: 'book' },
    { id: 'engineering', label: 'Bibliotecas', icon: 'flask' },
    { id: 'applications', label: 'Aplicaciones', icon: 'globe' },
    { id: 'automation', label: 'Automatización', icon: 'bolt' },
    { id: 'agents', label: 'Agentes', icon: 'bot' },
    { id: 'devices', label: 'Dispositivos', icon: 'phone' },
    { id: 'development', label: 'Desarrollo', icon: 'code' },
    { id: 'custom', label: 'Personalizado', icon: 'plug' },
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

  const FLOW_OPTIONS = [
    { id: 'preset', label: 'Preset oficial / OpenAI-compat' },
    { id: 'url', label: 'API REST / URL compatible' },
    { id: 'mcp', label: 'Servidor MCP' },
    { id: 'openapi', label: 'Especificación OpenAPI 3.x' },
    { id: 'a2a', label: 'Agente A2A' },
    { id: 'obsidian', label: 'Vault de Obsidian' },
    { id: 'sdk', label: 'Extensión SDK' },
  ];

  const QUICK_PRESETS = [
    { name: 'Ollama Cloud', category: 'intelligence', flow: 'preset', endpoint: 'https://ollama.com/v1', icon: 'sparkles', color: 'obsidian' },
    { name: 'OpenRouter', category: 'intelligence', flow: 'preset', endpoint: 'https://openrouter.ai/api/v1', icon: 'brain', color: 'indigo' },
    { name: 'DeepSeek', category: 'intelligence', flow: 'preset', endpoint: 'https://api.deepseek.com/v1', icon: 'cpu', color: 'ocean' },
    { name: 'ElevenLabs', category: 'voice', flow: 'preset', endpoint: 'https://api.elevenlabs.io/v1', icon: 'waveform', color: 'violet' },
    { name: 'ComfyUI Local', category: 'creative', flow: 'url', endpoint: 'http://127.0.0.1:8188', icon: 'palette', color: 'rose' },
    { name: 'Blender 4.x', category: 'spatial', flow: 'sdk', endpoint: 'local://blender', icon: 'cube', color: 'amber' },
    { name: 'Obsidian Vault', category: 'knowledge', flow: 'obsidian', endpoint: '', icon: 'diamond', color: 'violet' },
    { name: 'GitHub', category: 'development', flow: 'preset', endpoint: 'https://api.github.com', icon: 'git', color: 'obsidian' },
    { name: 'n8n Local', category: 'automation', flow: 'url', endpoint: 'http://127.0.0.1:5678', icon: 'bolt', color: 'rose' },
    { name: 'Agente A2A', category: 'agents', flow: 'a2a', endpoint: 'https://agente/.well-known/agent.json', icon: 'bot', color: 'mint' },
  ];

  // Auto-resolve signature icon + color when a capability has no custom icon saved yet.
  const BRAND_ICONS = [
    [/ollama/i, 'sparkles', 'obsidian'],
    [/deepseek/i, 'cpu', 'ocean'],
    [/openrouter|anthropic|claude/i, 'brain', 'indigo'],
    [/openai|gemini/i, 'sparkles', 'ocean'],
    [/elevenlabs|deepgram|cartesia/i, 'waveform', 'violet'],
    [/moss|piper|whisper|kokoro/i, 'mic', 'mint'],
    [/comfyui|flux|stable|ideogram/i, 'palette', 'rose'],
    [/runway|veo|kling|luma/i, 'film', 'amber'],
    [/blender|cad|freecad|sketchup|revit/i, 'cube', 'amber'],
    [/tripo|meshy|hunyuan|trellis/i, 'compass', 'violet'],
    [/obsidian/i, 'diamond', 'violet'],
    [/notion|zotero|logseq|readwise/i, 'book', 'obsidian'],
    [/sympy|numpy|scipy|pandas|duckdb/i, 'flask', 'mint'],
    [/github|gitlab|codex|vscode/i, 'git', 'obsidian'],
    [/openapi|n8n|home|mcp|webhook/i, 'bolt', 'ocean'],
    [/a2a/i, 'bot', 'indigo'],
    [/companion|android|mobile|cua/i, 'phone', 'mint'],
  ];

  const CATEGORY_FALLBACK = {
    intelligence: ['sparkles', 'indigo'],
    voice: ['mic', 'violet'],
    creative: ['palette', 'rose'],
    spatial: ['cube', 'amber'],
    knowledge: ['diamond', 'violet'],
    engineering: ['flask', 'mint'],
    applications: ['globe', 'ocean'],
    automation: ['bolt', 'ocean'],
    agents: ['bot', 'indigo'],
    devices: ['phone', 'mint'],
    development: ['code', 'obsidian'],
    custom: ['plug', 'graphite'],
  };

  function resolveVisual(cap) {
    if (cap && cap.icon && (cap.icon.id || cap.icon.color)) {
      const catDef = CATEGORY_FALLBACK[cap.category] || ['plug', 'graphite'];
      return {
        id: ICON_PATHS[cap.icon.id] ? cap.icon.id : catDef[0],
        color: COLORS.includes(cap.icon.color) ? cap.icon.color : catDef[1],
      };
    }
    const hay = `${(cap && cap.title) || ''} ${(cap && cap.provider_id) || ''} ${(cap && cap.capability_id) || ''}`;
    for (const [re, iconId, color] of BRAND_ICONS) {
      if (re.test(hay)) return { id: iconId, color };
    }
    const catDef = CATEGORY_FALLBACK[String((cap && cap.category) || 'custom').toLowerCase()] || ['plug', 'graphite'];
    return { id: catDef[0], color: catDef[1] };
  }

  const state = {
    category: 'all',
    quickView: 'all', // 'all' | 'active' | 'attention'
    profile: 'auto',
    flow: 'preset',
    searchQuery: '',
    stateFilter: 'all',
    expandedId: null,
    studioOpen: false,
    modalOpen: false,
    lastProbe: null,
    editDraft: null,
    createDraft: {
      name: '',
      category: 'intelligence',
      flow: 'url',
      endpoint: '',
      token: '',
      description: '',
      icon_id: 'sparkles',
      icon_color: 'indigo',
      auto_test: true,
    },
    toast: '',
    overview: null,
    capabilities: [],
    statusText: 'Ecosistema listo',
  };

  let toastTimer = null;
  function showToast(msg) {
    state.toast = String(msg || '');
    if (toastTimer && typeof clearTimeout === 'function') clearTimeout(toastTimer);
    if (typeof setTimeout === 'function') {
      toastTimer = setTimeout(() => { state.toast = ''; render(); }, 3400);
    }
    render();
  }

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

  const svgIcon = (name, isUi) => {
    const body = (isUi ? UI_ICONS[name] : ICON_PATHS[name]) || ICON_PATHS.plug;
    const holder = el('span');
    holder.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
    return holder.firstChild || holder;
  };

  const squircle = (iconId, color, large) => {
    const box = el('div', large ? 'uc-squircle uc-squircle-lg' : 'uc-squircle');
    box.dataset.color = COLORS.includes(color) ? color : 'indigo';
    box.append(svgIcon(iconId, false));
    return box;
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
    state.modalOpen = false;
    syncStudioMount();
    render();
  }

  function openCreateModal() {
    state.modalOpen = true;
    state.createDraft = {
      name: '',
      category: state.category === 'all' ? 'intelligence' : state.category,
      flow: 'url',
      endpoint: '',
      token: '',
      description: '',
      icon_id: (CATEGORY_FALLBACK[state.category] || ['sparkles'])[0],
      icon_color: (CATEGORY_FALLBACK[state.category] || ['sparkles', 'indigo'])[1],
      auto_test: true,
    };
    render();
  }

  function closeCreateModal() {
    state.modalOpen = false;
    if (state.createDraft) state.createDraft.token = '';
    render();
  }

  function selectInspector(capId) {
    if (!capId || state.expandedId === capId) {
      state.expandedId = null;
      state.editDraft = null;
      state.lastProbe = null;
    } else {
      const cap = state.capabilities.find(c => c.capability_id === capId);
      const vis = resolveVisual(cap);
      state.expandedId = capId;
      state.lastProbe = null;
      state.editDraft = cap ? {
        title: cap.title || '',
        endpoint_url: cap.endpoint_url || (cap.compatibility && cap.compatibility.endpoint_url) || '',
        icon_id: vis.id,
        icon_color: vis.color,
      } : null;
    }
    render();
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        if (state.modalOpen) closeCreateModal();
        else if (state.expandedId) selectInspector(null);
        else if (state.studioOpen) closeStudio();
      }
    });
  }

  function filteredCapabilities() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.capabilities.filter(c => {
      const cat = String(c.category || 'custom').toLowerCase();
      const hs = STATE_LABELS[c.health_status] ? c.health_status : 'available';
      if (state.quickView === 'active' && !((hs === 'verified' || hs === 'connected') && !c.paused)) return false;
      if (state.quickView === 'attention' && !['needs_config', 'degraded', 'blocked', 'incompatible'].includes(hs)) return false;
      if (state.category !== 'all' && cat !== state.category) return false;
      if (state.stateFilter !== 'all' && hs !== state.stateFilter) return false;
      if (q) {
        const hay = `${c.title || ''} ${c.capability_id || ''} ${c.provider_id || ''} ${c.transport || ''} ${cat}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function countFor(catId) {
    if (catId === 'all') return state.capabilities.length;
    return state.capabilities.filter(c => String(c.category || 'custom').toLowerCase() === catId).length;
  }

  function renderSidebar() {
    const sb = el('aside', 'uc-sidebar');

    const brand = el('div', 'uc-brand');
    const brandLeft = el('div', 'uc-brand-left');
    brandLeft.append(el('span', 'uc-brand-dot'), el('span', 'uc-brand-title', 'Ecosistema'));
    const activeN = state.capabilities.filter(c => (c.health_status === 'verified' || c.health_status === 'connected') && !c.paused).length;
    brand.append(brandLeft, el('span', 'uc-brand-meta', `${activeN} activas`));

    const searchWrap = el('div', 'uc-search');
    searchWrap.append(svgIcon('search', true));
    const searchInput = el('input');
    searchInput.type = 'search';
    searchInput.placeholder = 'Buscar…';
    searchInput.setAttribute('aria-label', 'Buscar conexiones');
    searchInput.value = state.searchQuery;
    searchInput.oninput = () => { state.searchQuery = searchInput.value; render(); };
    searchWrap.append(searchInput);

    const quickGroup = el('nav', 'uc-nav-group');
    const attnN = state.capabilities.filter(c => ['needs_config', 'degraded', 'blocked', 'incompatible'].includes(c.health_status)).length;
    const quicks = [
      { id: 'all', label: 'Todas', icon: 'all', count: state.capabilities.length },
      { id: 'active', label: 'Activas', icon: 'active', count: activeN },
      { id: 'attention', label: 'Atención', icon: 'attention', count: attnN },
    ];
    for (const q of quicks) {
      const btn = el('button', 'uc-nav-item');
      btn.type = 'button';
      btn.setAttribute('aria-current', String(state.quickView === q.id && state.category === 'all'));
      btn.append(svgIcon(q.icon, true), el('span', null, q.label), el('span', 'uc-nav-count', String(q.count)));
      btn.onclick = () => { state.quickView = q.id; state.category = 'all'; render(); };
      quickGroup.append(btn);
    }

    const catGroup = el('nav', 'uc-nav-group uc-nav-cats');
    catGroup.append(el('div', 'uc-nav-label', 'Categorías'));
    for (const c of CATEGORIES.slice(1)) {
      const btn = el('button', 'uc-nav-item');
      btn.type = 'button';
      btn.setAttribute('aria-current', String(state.category === c.id));
      btn.append(svgIcon(c.icon, false), el('span', null, c.label), el('span', 'uc-nav-count', String(countFor(c.id))));
      btn.onclick = () => { state.category = c.id; state.quickView = 'all'; render(); };
      catGroup.append(btn);
    }

    const foot = el('div', 'uc-sidebar-foot');
    const profSel = el('select', 'uc-foot-select');
    profSel.setAttribute('aria-label', 'Perfil de selección');
    for (const p of PROFILES) {
      const opt = el('option', null, `Perfil: ${p.label}`);
      opt.value = p.id;
      opt.selected = state.profile === p.id;
      profSel.append(opt);
    }
    profSel.onchange = () => { state.profile = profSel.value; showToast(`Perfil activo: ${(PROFILES.find(p => p.id === state.profile) || {}).label}`); };

    const shield = el('div', 'uc-shield-line');
    shield.append(svgIcon('shield', true), el('span', null, 'Vault DPAPI · Compras OFF · AX 30%'));
    foot.append(profSel, shield);

    sb.append(brand, searchWrap, quickGroup, catGroup, foot);
    return sb;
  }

  function renderCard(cap) {
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const vis = resolveVisual(cap);
    const card = el('article', 'uc-card');
    card.dataset.capabilityId = cap.capability_id;
    card.dataset.selected = String(state.expandedId === cap.capability_id);
    card.dataset.paused = String(Boolean(cap.paused));
    card.onclick = () => selectInspector(cap.capability_id);

    const top = el('div', 'uc-card-top');
    const copy = el('div', 'uc-card-copy');
    const modeLabel = cap.native_vs_tool === 'native_model' ? 'Modelo nativo' : 'Adaptador';
    copy.append(
      el('h4', 'uc-card-title', cap.title || cap.capability_id),
      el('p', 'uc-card-sub', `${cap.provider_id || 'local'} · ${modeLabel}`)
    );

    const toggle = el('button', 'uc-switch');
    toggle.type = 'button';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(!cap.paused));
    toggle.setAttribute('aria-label', cap.paused ? `Reanudar ${cap.title}` : `Pausar ${cap.title}`);
    toggle.onclick = (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      void runAction('POST', cap.paused ? 'connections/resume' : 'connections/pause',
        { capability_id: cap.capability_id },
        cap.paused ? `${cap.title} reanudado` : `${cap.title} en pausa`);
    };

    top.append(squircle(vis.id, vis.color, false), copy, toggle);

    const foot = el('div', 'uc-card-foot');
    const st = el('div', 'uc-status-line');
    const dot = el('span', 'uc-dot');
    dot.dataset.state = hs;
    const parts = [STATE_LABELS[hs]];
    if (typeof cap.latency_ms_estimate === 'number' && cap.latency_ms_estimate > 0) parts.push(`${Math.round(cap.latency_ms_estimate)} ms`);
    parts.push(cap.cost_model && cap.cost_model.billable ? 'Facturable' : 'Sin coste');
    st.append(dot, el('span', null, parts.join(' · ')));

    foot.append(st, el('span', 'uc-card-link', 'Configurar ›'));
    card.append(top, foot);
    return card;
  }

  function renderInspector() {
    if (!state.expandedId) return null;
    const cap = state.capabilities.find(c => c.capability_id === state.expandedId);
    if (!cap) return null;
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const vis = resolveVisual(cap);
    if (!state.editDraft) {
      state.editDraft = {
        title: cap.title || '',
        endpoint_url: cap.endpoint_url || (cap.compatibility && cap.compatibility.endpoint_url) || '',
        icon_id: vis.id,
        icon_color: vis.color,
      };
    }

    const backdrop = el('div', 'uc-sheet-backdrop');
    backdrop.onclick = (e) => { if (e.target === backdrop) selectInspector(null); };

    const sheet = el('aside', 'uc-sheet');
    sheet.setAttribute('aria-label', `Configurar ${cap.title}`);

    const head = el('div', 'uc-sheet-head');
    const headCopy = el('div');
    headCopy.style.flex = '1 1 auto';
    headCopy.style.minWidth = '0';
    const sub = el('p', 'uc-sheet-sub');
    const dot = el('span', 'uc-dot');
    dot.dataset.state = hs;
    sub.append(dot, el('span', null, `${STATE_LABELS[hs]} · ${cap.transport || 'sdk'}`));
    headCopy.append(el('h4', 'uc-sheet-title', state.editDraft.title || cap.title), sub);
    const closeBtn = el('button', 'uc-btn uc-btn-ghost');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Cerrar inspector');
    closeBtn.append(svgIcon('close', true));
    closeBtn.onclick = () => selectInspector(null);
    head.append(squircle(state.editDraft.icon_id, state.editDraft.icon_color, true), headCopy, closeBtn);

    const probeActions = el('div', 'uc-sheet-actions');
    const probeBtn = el('button', 'uc-btn uc-btn-primary', 'Probar conexión');
    probeBtn.type = 'button';
    probeBtn.onclick = async () => {
      try {
        const res = await api('POST', 'connections/test', { capability_id: cap.capability_id });
        state.lastProbe = res;
        await refresh();
        showToast(res && res.detail ? `Prueba: ${res.detail}` : 'Conexión comprobada');
      } catch (err) {
        showToast(err.message || 'No se pudo probar la conexión');
      }
    };
    const authBtn = el('button', 'uc-btn', 'Autorizar alcance');
    authBtn.type = 'button';
    authBtn.onclick = () => void runAction('POST', 'connections/permissions', {
      capability_id: cap.capability_id,
      scopes: Array.isArray(cap.permissions) && cap.permissions.length ? cap.permissions : ['capability:use'],
    }, 'Alcance autorizado');
    probeActions.append(probeBtn, authBtn);

    sheet.append(head, probeActions);
    if (state.lastProbe) {
      const msg = `${STATE_LABELS[state.lastProbe.health_status] || state.lastProbe.health_status} · ${state.lastProbe.latency_ms || 0} ms · ${state.lastProbe.detail || ''}`;
      sheet.append(el('div', 'uc-probe-banner', msg));
    }

    // Personalizar nombre e icono
    const cust = el('div');
    cust.append(el('h5', 'uc-section-title', 'Personalizar icono y nombre'));
    const nameField = el('div', 'uc-field');
    const nInput = el('input');
    nInput.value = state.editDraft.title;
    nInput.setAttribute('aria-label', 'Nombre visible');
    nInput.oninput = () => { state.editDraft.title = nInput.value; };
    nameField.append(el('label', null, 'Nombre'), nInput);

    const iconLabel = el('p', 'uc-section-title', 'Icono');
    iconLabel.style.marginTop = '12px';
    const iconGrid = el('div', 'uc-icon-grid');
    for (const id of ICON_IDS) {
      const opt = el('button', 'uc-icon-opt');
      opt.type = 'button';
      opt.setAttribute('aria-label', `Icono ${id}`);
      opt.setAttribute('aria-pressed', String(state.editDraft.icon_id === id));
      opt.append(svgIcon(id, false));
      opt.onclick = () => { state.editDraft.icon_id = id; render(); };
      iconGrid.append(opt);
    }

    const colLabel = el('p', 'uc-section-title', 'Color');
    colLabel.style.marginTop = '12px';
    const swatches = el('div', 'uc-swatch-row');
    for (const col of COLORS) {
      const sw = el('button', 'uc-swatch');
      sw.type = 'button';
      sw.dataset.color = col;
      sw.setAttribute('aria-label', `Color ${col}`);
      sw.setAttribute('aria-pressed', String(state.editDraft.icon_color === col));
      sw.onclick = () => { state.editDraft.icon_color = col; render(); };
      swatches.append(sw);
    }

    const saveBtn = el('button', 'uc-btn', 'Guardar cambios');
    saveBtn.type = 'button';
    saveBtn.style.marginTop = '12px';
    saveBtn.onclick = () => void runAction('POST', 'connections/update', {
      capability_id: cap.capability_id,
      title: state.editDraft.title.trim() || cap.title,
      icon_id: state.editDraft.icon_id,
      icon_color: state.editDraft.icon_color,
    }, 'Cambios guardados');

    cust.append(nameField, iconLabel, iconGrid, colLabel, swatches, saveBtn);

    // Inset spec list
    const specWrap = el('div');
    specWrap.append(el('h5', 'uc-section-title', 'Detalles técnicos'));
    const list = el('div', 'uc-inset-list');
    const inM = Array.isArray(cap.input_modalities) ? cap.input_modalities.join(', ') : 'text';
    const outM = Array.isArray(cap.output_modalities) ? cap.output_modalities.join(', ') : 'text';
    const rows = [
      ['Modalidades', `${inM} → ${outM}`],
      ['Transporte', cap.transport || 'sdk'],
      ['Autenticación', cap.auth_mode || 'none'],
      ['Endpoint', cap.endpoint_url || (cap.compatibility && cap.compatibility.endpoint_url) || 'local'],
      ['Verificación', cap.verification_criteria || 'contract'],
      ['Esquema', cap.schema_sha256 ? String(cap.schema_sha256).slice(0, 12) : 'n/a'],
    ];
    for (const [k, v] of rows) {
      const r = el('div', 'uc-inset-row');
      r.append(el('span', 'uc-inset-k', k), el('span', 'uc-inset-v', v));
      list.append(r);
    }
    specWrap.append(list);

    const danger = el('div', 'uc-danger-zone');
    const discBtn = el('button', 'uc-btn uc-btn-danger', 'Desconectar');
    discBtn.type = 'button';
    discBtn.onclick = () => void runAction('POST', 'connections/disconnect', { capability_id: cap.capability_id }, 'Conexión desconectada');
    const delBtn = el('button', 'uc-btn uc-btn-danger', 'Eliminar');
    delBtn.type = 'button';
    delBtn.onclick = async () => {
      await runAction('POST', 'connections/delete', { capability_id: cap.capability_id }, 'Conexión eliminada');
      selectInspector(null);
    };
    danger.append(discBtn, delBtn);

    sheet.append(cust, specWrap, danger);
    backdrop.append(sheet);
    return backdrop;
  }

  function renderCreateModal() {
    if (!state.modalOpen) return null;
    const d = state.createDraft;
    const backdrop = el('div', 'uc-modal-backdrop');
    backdrop.onclick = (e) => { if (e.target === backdrop) closeCreateModal(); };

    const modal = el('div', 'uc-modal');
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', 'Nueva conexión');

    // Live Squircle Preview Header
    const preview = el('div', 'uc-modal-preview');
    const pCopy = el('div');
    pCopy.style.flex = '1 1 auto';
    pCopy.append(
      el('h4', 'uc-sheet-title', d.name.trim() || 'Nueva conexión'),
      el('p', 'uc-subtitle', 'Elige un preset o personaliza icono, color y endpoint.')
    );
    const closeBtn = el('button', 'uc-btn uc-btn-ghost');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Cerrar modal');
    closeBtn.append(svgIcon('close', true));
    closeBtn.onclick = closeCreateModal;
    preview.append(squircle(d.icon_id, d.icon_color, true), pCopy, closeBtn);

    // Quick Presets
    const presetWrap = el('div');
    presetWrap.append(el('p', 'uc-section-title', 'Presets rápidos'));
    const pRow = el('div', 'uc-presets-row');
    for (const p of QUICK_PRESETS) {
      const btn = el('button', 'uc-preset-pill', p.name);
      btn.type = 'button';
      btn.onclick = () => {
        d.name = p.name;
        d.category = p.category;
        d.flow = p.flow;
        d.endpoint = p.endpoint;
        d.icon_id = p.icon;
        d.icon_color = p.color;
        render();
      };
      pRow.append(btn);
    }
    presetWrap.append(pRow);

    // Icon & Color Picker
    const iconWrap = el('div');
    iconWrap.append(el('p', 'uc-section-title', 'Icono'));
    const iGrid = el('div', 'uc-icon-grid');
    for (const id of ICON_IDS) {
      const opt = el('button', 'uc-icon-opt');
      opt.type = 'button';
      opt.setAttribute('aria-label', `Elegir icono ${id}`);
      opt.setAttribute('aria-pressed', String(d.icon_id === id));
      opt.append(svgIcon(id, false));
      opt.onclick = () => { d.icon_id = id; render(); };
      iGrid.append(opt);
    }
    iconWrap.append(iGrid);

    const colWrap = el('div');
    colWrap.append(el('p', 'uc-section-title', 'Color del icono'));
    const swRow = el('div', 'uc-swatch-row');
    for (const col of COLORS) {
      const sw = el('button', 'uc-swatch');
      sw.type = 'button';
      sw.dataset.color = col;
      sw.setAttribute('aria-label', `Elegir color ${col}`);
      sw.setAttribute('aria-pressed', String(d.icon_color === col));
      sw.onclick = () => { d.icon_color = col; render(); };
      swRow.append(sw);
    }
    colWrap.append(swRow);

    // Form fields
    const formGrid = el('div', 'uc-form-grid');
    const nameField = el('div', 'uc-field');
    const nameInput = el('input');
    nameInput.placeholder = 'Ej. Mi Servidor Ollama';
    nameInput.value = d.name;
    nameInput.oninput = () => { d.name = nameInput.value; };
    nameField.append(el('label', null, 'Nombre'), nameInput);

    const catField = el('div', 'uc-field');
    const catSel = el('select');
    for (const c of CATEGORIES.slice(1)) {
      const o = el('option', null, c.label);
      o.value = c.id;
      o.selected = d.category === c.id;
      catSel.append(o);
    }
    catSel.onchange = () => { d.category = catSel.value; };
    catField.append(el('label', null, 'Categoría'), catSel);

    const flowField = el('div', 'uc-field');
    const flowSel = el('select');
    for (const f of FLOW_OPTIONS) {
      const o = el('option', null, f.label);
      o.value = f.id;
      o.selected = d.flow === f.id;
      flowSel.append(o);
    }
    flowSel.onchange = () => { d.flow = flowSel.value; };
    flowField.append(el('label', null, 'Protocolo'), flowSel);

    const tokenField = el('div', 'uc-field');
    const tokenInput = el('input');
    tokenInput.type = 'password';
    tokenInput.placeholder = 'Opcional · Solo se envía al Vault';
    tokenInput.autocomplete = 'off';
    tokenInput.value = d.token;
    tokenInput.oninput = () => { d.token = tokenInput.value; };
    tokenField.append(el('label', null, 'Credencial / API Key'), tokenInput);

    formGrid.append(nameField, catField, flowField, tokenField);

    const epField = el('div', 'uc-field');
    const epInput = el('input');
    epInput.placeholder = d.flow === 'obsidian' ? 'Ruta local del vault (Ej. C:\\Vaults\\Notas)' : 'https://api.ejemplo.com/v1 o http://127.0.0.1:8000';
    epInput.value = d.endpoint;
    epInput.oninput = () => { d.endpoint = epInput.value; };
    epField.append(el('label', null, d.flow === 'obsidian' ? 'Ruta local del vault' : 'Endpoint / URL'), epInput);

    const checkRow = el('label', 'uc-check-row');
    const cb = el('input');
    cb.type = 'checkbox';
    cb.checked = d.auto_test;
    cb.onchange = () => { d.auto_test = cb.checked; };
    checkRow.append(cb, el('span', null, 'Probar conexión automáticamente al crear'));

    const foot = el('div', 'uc-modal-foot');
    const cancelBtn = el('button', 'uc-btn', 'Cancelar');
    cancelBtn.type = 'button';
    cancelBtn.onclick = closeCreateModal;
    const submitBtn = el('button', 'uc-btn uc-btn-primary', 'Crear y conectar');
    submitBtn.type = 'button';
    submitBtn.onclick = () => void submitCreate();
    foot.append(cancelBtn, submitBtn);

    modal.append(preview, presetWrap, iconWrap, colWrap, formGrid, epField, checkRow, foot);
    backdrop.append(modal);
    return backdrop;
  }

  async function submitCreate() {
    const d = state.createDraft;
    const name = d.name.trim();
    if (!name) {
      showToast('Escribe un nombre para la conexión');
      return;
    }
    const payload = {
      name,
      category: d.category,
      flow: d.flow,
      endpoint_url: d.flow === 'obsidian' ? '' : d.endpoint.trim(),
      vault_path: d.flow === 'obsidian' ? d.endpoint.trim() : '',
      icon_id: d.icon_id,
      icon_color: d.icon_color,
      auto_test: Boolean(d.auto_test),
    };
    if (d.token) payload.api_key = d.token;
    d.token = '';
    try {
      const res = await api('POST', 'connections/create', payload);
      state.modalOpen = false;
      await refresh();
      const label = res && res.probe && res.probe.detail ? ` (${res.probe.detail})` : '';
      showToast(`«${name}» conectada${label}`);
    } catch (err) {
      showToast(err.message || 'No se pudo crear la conexión');
    }
  }

  function renderMain() {
    const main = el('main', 'uc-main');
    const catObj = CATEGORIES.find(c => c.id === state.category) || CATEGORIES[0];
    const heading = state.quickView === 'active'
      ? 'Conexiones activas'
      : state.quickView === 'attention'
        ? 'Requieren atención'
        : (state.category === 'all' ? 'Conexiones' : catObj.label);
    const filtered = filteredCapabilities();

    const head = el('header', 'uc-main-head');
    const left = el('div');
    left.append(
      el('h3', 'uc-title', heading),
      el('p', 'uc-subtitle', `${filtered.length} ${filtered.length === 1 ? 'integración' : 'integraciones'} · Perfil ${((PROFILES.find(p => p.id === state.profile) || {}).label) || state.profile}`)
    );

    const actions = el('div', 'uc-head-actions');
    const refBtn = el('button', 'uc-btn');
    refBtn.type = 'button';
    refBtn.append(svgIcon('refresh', true), el('span', null, 'Actualizar'));
    refBtn.onclick = () => void refresh();

    const newBtn = el('button', 'uc-btn uc-btn-primary');
    newBtn.type = 'button';
    newBtn.append(svgIcon('plus', true), el('span', null, 'Nueva conexión'));
    newBtn.onclick = openCreateModal;

    const modeBtn = el('button', 'uc-btn');
    modeBtn.type = 'button';
    modeBtn.append(svgIcon(state.studioOpen ? 'close' : 'expand', true), el('span', null, state.studioOpen ? 'Cerrar' : 'Pantalla completa'));
    modeBtn.onclick = () => { if (state.studioOpen) closeStudio(); else openStudio(); };

    actions.append(refBtn, newBtn, modeBtn);
    head.append(left, actions);

    // Minimal typographic hairline strip
    const ov = state.overview || {};
    const activeN = state.capabilities.filter(c => (c.health_status === 'verified' || c.health_status === 'connected') && !c.paused).length;
    const protoN = (ov.extensions_installed || 0) + (ov.openapi_specs || 0) + (ov.a2a_agents || 0);
    const costStr = ov.cost_ledger && typeof ov.cost_ledger.total_actual_or_estimated_usd === 'number'
      ? '$' + ov.cost_ledger.total_actual_or_estimated_usd.toFixed(2)
      : '$0.00';

    const strip = el('div', 'uc-stats-strip');
    for (const [k, v] of [
      ['Activas', `${activeN} de ${state.capabilities.length}`],
      ['Protocolos', `${protoN} externos`],
      ['Seguridad', 'Vault · 30% AX'],
      ['Coste hoy', costStr],
    ]) {
      const s = el('div', 'uc-stat');
      s.append(el('span', 'uc-stat-k', k), el('span', 'uc-stat-v', v));
      strip.append(s);
    }

    const grid = el('div', 'uc-grid');
    if (!filtered.length) {
      grid.append(el('div', 'uc-empty', 'No hay conexiones que coincidan con este filtro. Pulsa «Nueva conexión» para añadir una.'));
    } else {
      for (const cap of filtered.slice(0, 60)) {
        grid.append(renderCard(cap));
      }
    }

    main.append(head, strip, grid);
    return main;
  }

  function render() {
    syncStudioMount();
    root.replaceChildren();
    const app = el('div', 'uc-app');
    app.append(renderSidebar(), renderMain());
    root.append(app);
    const insp = renderInspector();
    if (insp) root.append(insp);
    const modal = renderCreateModal();
    if (modal) root.append(modal);
    if (state.toast) root.append(el('div', 'uc-toast', state.toast));
  }

  async function runAction(method, sub, body, okMsg) {
    try {
      await api(method, sub, body);
      await refresh();
      if (okMsg) showToast(okMsg);
    } catch (err) {
      showToast(err.message || 'No se pudo completar la operación');
    }
  }

  async function refresh() {
    try {
      const ov = await api('GET', 'overview');
      const caps = await api('GET', 'capabilities');
      state.overview = ov || null;
      state.capabilities = (caps && caps.capabilities) || [];
      state.statusText = `${state.capabilities.length} capacidades sincronizadas`;
    } catch (err) {
      state.statusText = err.message || 'Backend no disponible';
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
    icons: ICON_IDS,
    colors: COLORS,
    open: openStudio,
    close: closeStudio,
    openCreateModal,
    closeCreateModal,
    refresh,
    render,
    setCategory(id) { state.category = id; state.quickView = 'all'; render(); },
    setProfile(id) { state.profile = id; render(); },
    setSearch(q) { state.searchQuery = String(q || ''); render(); },
    setStateFilter(st) { state.stateFilter = String(st || 'all'); render(); },
    toggleInspector: selectInspector,
    setFlow(flow) { state.flow = String(flow || 'preset'); if (state.createDraft) state.createDraft.flow = state.flow; render(); },
  };
})(window.Axx);
