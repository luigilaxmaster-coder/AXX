/* Universal Connection Center — Apple Obsidian / macOS Sequoia Edition.
 * Live DPAPI Vault credentials, Google OAuth 2.0 PKCE -> Fast MCP Bridge, parallel
 * local discovery, bespoke brand marks, monograms & Grid/List views.
 * ZERO localStorage calls. ZERO secrets persisted in the browser.
 */
(function (A) {
  'use strict';
  if (!A || A.universalConnections) return;

  const ICON_PATHS = {
    sparkles: '<path d="m12 3 2.1 5.4L19.5 10.5l-5.4 2.1L12 18l-2.1-5.4L4.5 10.5l5.4-2.1Z" fill="currentColor" fill-opacity="0.24"/><path d="m12 3 2.1 5.4L19.5 10.5l-5.4 2.1L12 18l-2.1-5.4L4.5 10.5l5.4-2.1Z"/><path d="M19 3.2v3M20.5 4.7h-3"/>',
    brain: '<path d="M9.5 4a3 3 0 0 0-3 3v.5A2.5 2.5 0 0 0 5 10a2.5 2.5 0 0 0 1 2 2.5 2.5 0 0 0 1.5 4.5H9a3 3 0 0 0 3 3V4Z" fill="currentColor" fill-opacity="0.22"/><path d="M9.5 4a3 3 0 0 0-3 3v.5A2.5 2.5 0 0 0 5 10a2.5 2.5 0 0 0 1 2 2.5 2.5 0 0 0 1.5 4.5H9a3 3 0 0 0 3 3V4Z"/><path d="M14.5 4a3 3 0 0 1 3 3v.5A2.5 2.5 0 0 1 19 10a2.5 2.5 0 0 1-1 2 2.5 2.5 0 0 1-1.5 4.5H15a3 3 0 0 1-3 3V4Z"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor" fill-opacity="0.18"/><rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1" fill="currentColor"/><path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" fill-opacity="0.28"/><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
    waveform: '<path d="M4 11.5v2M8 7.5v10M12 4.5v15M16 8.5v8M20 11v3" stroke-width="2.2"/>',
    palette: '<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity="0.16"/><circle cx="12" cy="12" r="9"/><circle cx="9" cy="9" r="1.2" fill="currentColor"/><circle cx="14.5" cy="8.5" r="1.2" fill="currentColor"/><circle cx="8" cy="14" r="1.2" fill="currentColor"/><circle cx="15" cy="14.5" r="1.2" fill="currentColor"/>',
    film: '<rect x="3" y="5" width="18" height="14" rx="2.5" fill="currentColor" fill-opacity="0.16"/><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M7.5 5v14M16.5 5v14M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21"/>',
    cube: '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9Z" fill="currentColor" fill-opacity="0.18"/><path d="M12 3 4 7.5v9L12 21l8-4.5v-9Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
    compass: '<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity="0.16"/><circle cx="12" cy="12" r="9"/><path d="m15.8 8.2-2.4 5.4-5.4 2.4 2.4-5.4Z" fill="currentColor" fill-opacity="0.45"/>',
    book: '<path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15H7.5A2.5 2.5 0 0 0 5 20.5Z" fill="currentColor" fill-opacity="0.18"/><path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15H7.5A2.5 2.5 0 0 0 5 20.5Z"/><path d="M5 5.5v15M9 7.5h6M9 11h4"/>',
    diamond: '<path d="M12 2.8 4.5 10.2 12 21.2l7.5-11Z" fill="currentColor" fill-opacity="0.22"/><path d="M12 2.8 4.5 10.2 12 21.2l7.5-11Z"/><path d="m4.5 10.2 7.5 2.4 7.5-2.4M12 2.8v18.4"/>',
    flask: '<path d="M9 3h6M10 3v5l-4.5 9a2 2 0 0 0 1.8 3h9.4a2 2 0 0 0 1.8-3L14 8V3" fill="currentColor" fill-opacity="0.16"/><path d="M9 3h6M10 3v5l-4.5 9a2 2 0 0 0 1.8 3h9.4a2 2 0 0 0 1.8-3L14 8V3M7.2 15h9.6"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 10-12h-7Z" fill="currentColor" fill-opacity="0.32"/><path d="M13 2 4 14h7l-1 8 10-12h-7Z"/>',
    code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    git: '<circle cx="6" cy="6" r="2.2" fill="currentColor"/><circle cx="18" cy="6" r="2.2" fill="currentColor"/><circle cx="6" cy="18" r="2.2" fill="currentColor"/><path d="M6 8.2v7.6M18 8.2v1a4 4 0 0 1-4 4H8.2"/>',
    bot: '<rect x="5" y="7" width="14" height="11" rx="3.2" fill="currentColor" fill-opacity="0.2"/><rect x="5" y="7" width="14" height="11" rx="3.2"/><path d="M12 3v4M9 15.2h6"/><circle cx="9.2" cy="11.8" r="1.1" fill="currentColor"/><circle cx="14.8" cy="11.8" r="1.1" fill="currentColor"/>',
    globe: '<circle cx="12" cy="12" r="9" fill="currentColor" fill-opacity="0.16"/><circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.6" fill="currentColor" fill-opacity="0.18"/><rect x="7" y="2.5" width="10" height="19" rx="2.6"/><path d="M10.5 18h3"/>',
    database: '<ellipse cx="12" cy="6" rx="7" ry="3" fill="currentColor" fill-opacity="0.28"/><ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.66 3.13 3 7 3s7-1.34 7-3V6M5 12v6c0 1.66 3.13 3 7 3s7-1.34 7-3v-6"/>',
    plug: '<path d="M9 3v5M15 3v5M6.5 8h11v3a5.5 5.5 0 0 1-11 0ZM12 16.5V21" fill="currentColor" fill-opacity="0.18"/><path d="M9 3v5M15 3v5M6.5 8h11v3a5.5 5.5 0 0 1-11 0ZM12 16.5V21"/>',
  };

  const BRAND_PATHS = {
    'brand-ollama': '<circle cx="12" cy="12.5" r="7.5" fill="currentColor" fill-opacity="0.14"/><path d="M8.6 9.8V6.2c0-.9 1.2-1.2 1.6-.4l1.1 2.1h1.4l1.1-2.1c.4-.8 1.6-.5 1.6.4v3.6c1.5.9 2.3 2.7 2.1 4.6-.3 3.2-2.6 5.1-5.5 5.1s-5.2-1.9-5.5-5.1c-.2-1.9.6-3.7 2.1-4.6Z" fill="currentColor" fill-opacity="0.22"/><path d="M8.6 9.8V6.2c0-.9 1.2-1.2 1.6-.4l1.1 2.1h1.4l1.1-2.1c.4-.8 1.6-.5 1.6.4v3.6c1.5.9 2.3 2.7 2.1 4.6-.3 3.2-2.6 5.1-5.5 5.1s-5.2-1.9-5.5-5.1c-.2-1.9.6-3.7 2.1-4.6Z"/><circle cx="9.6" cy="12.7" r="1" fill="currentColor"/><circle cx="14.4" cy="12.7" r="1" fill="currentColor"/><path d="M10.8 15.2c.7.5 1.7.5 2.4 0"/>',
    'brand-deepseek': '<path d="M4.2 14.5c2.2-5.4 6.7-7.8 11.4-6.4 1.6.5 2.9-.5 3.6-1.9-.2 2.4-1.3 4.3-2.9 5.5 1.2.4 2.3.5 3.5.3-.9 1.3-2.3 2-3.8 2-.9 2.9-3.9 4.7-7.3 4.4-2.1-.2-3.7-1.5-4.5-3.9Z" fill="currentColor" fill-opacity="0.28"/><path d="M4.2 14.5c2.2-5.4 6.7-7.8 11.4-6.4 1.6.5 2.9-.5 3.6-1.9-.2 2.4-1.3 4.3-2.9 5.5 1.2.4 2.3.5 3.5.3-.9 1.3-2.3 2-3.8 2-.9 2.9-3.9 4.7-7.3 4.4-2.1-.2-3.7-1.5-4.5-3.9Z"/><circle cx="12.6" cy="11.2" r="1.15" fill="currentColor"/>',
    'brand-openai': '<g stroke-width="1.6"><path d="M12 4.5a3.5 3.5 0 0 1 3.3 4.6l-3.3 1.9V4.5Z" fill="currentColor" fill-opacity="0.22"/><circle cx="12" cy="12" r="2.8"/><path d="M12 4.2a3.6 3.6 0 0 1 3.4 2.4M18.8 8.2a3.6 3.6 0 0 1-1.3 4.9M18.8 15.8a3.6 3.6 0 0 1-4.8 1.4M12 19.8a3.6 3.6 0 0 1-3.4-2.4M5.2 15.8a3.6 3.6 0 0 1 1.3-4.9M5.2 8.2A3.6 3.6 0 0 1 10 6.8"/><path d="M12 4.2v5M18.8 8.2l-4.4 2.5M18.8 15.8l-4.4-2.5M12 19.8v-5M5.2 15.8l4.4-2.5M5.2 8.2l4.4 2.5"/></g>',
    'brand-claude': '<g stroke-width="2"><path d="M12 3.5v17M3.5 12h17M6 6l12 12M18 6 6 18M8.7 4.2l6.6 15.6M19.8 8.7 4.2 15.3"/></g><circle cx="12" cy="12" r="2.2" fill="currentColor"/>',
    'brand-gemini': '<path d="M12 2.8c.5 4.8 4.4 8.7 9.2 9.2-4.8.5-8.7 4.4-9.2 9.2-.5-4.8-4.4-8.7-9.2-9.2 4.8-.5 8.7-4.4 9.2-9.2Z" fill="currentColor" fill-opacity="0.34"/><path d="M12 2.8c.5 4.8 4.4 8.7 9.2 9.2-4.8.5-8.7 4.4-9.2 9.2-.5-4.8-4.4-8.7-9.2-9.2 4.8-.5 8.7-4.4 9.2-9.2Z"/>',
    'brand-elevenlabs': '<rect x="7.5" y="4.5" width="3.2" height="15" rx="1.6" fill="currentColor"/><rect x="13.3" y="4.5" width="3.2" height="15" rx="1.6" fill="currentColor"/>',
    'brand-moss': '<circle cx="12" cy="12" r="8" fill="currentColor" fill-opacity="0.16"/><rect x="6.5" y="10" width="2" height="4" rx="1" fill="currentColor"/><rect x="10.2" y="6.8" width="2.2" height="10.4" rx="1.1" fill="currentColor"/><rect x="14.1" y="8.4" width="2.1" height="7.2" rx="1.05" fill="currentColor"/><rect x="17.8" y="10.6" width="1.8" height="2.8" rx="0.9" fill="currentColor"/>',
    'brand-comfyui': '<circle cx="7" cy="7.5" r="2.2" fill="currentColor"/><circle cx="17" cy="7.5" r="2.2" fill="currentColor"/><circle cx="12" cy="16.5" r="2.4" fill="currentColor" fill-opacity="0.35"/><circle cx="12" cy="16.5" r="2.4"/><path d="M9.2 7.5h5.6M8.2 9.4l2.8 5.1M15.8 9.4 13 14.5"/>',
    'brand-runway': '<path d="M4.5 18.5 10.5 5.5h3l6 13" fill="none" stroke-width="2"/><path d="M8.5 14h7l2 4.5H6.5Z" fill="currentColor" fill-opacity="0.32"/><path d="M9.5 10.5h5"/>',
    'brand-blender': '<circle cx="12.5" cy="13.5" r="5" fill="currentColor" fill-opacity="0.2"/><circle cx="12.5" cy="13.5" r="5"/><circle cx="12.5" cy="13.5" r="2" fill="currentColor"/><path d="M9 5.5h6.5M5.2 12l4.2-2.2M10.8 8.5l4.4-3"/>',
    'brand-tripo': '<path d="M12 3.2 4.4 7.6v8.8L12 20.8l7.6-4.4V7.6Z" fill="currentColor" fill-opacity="0.2"/><path d="M12 3.2 4.4 7.6v8.8L12 20.8l7.6-4.4V7.6Z"/><path d="m12 3.2 7.6 4.4L12 12 4.4 7.6ZM12 12v8.8"/><circle cx="12" cy="12" r="1.9" fill="currentColor"/>',
    'brand-obsidian': '<path d="M13.6 2.8 6.4 8.2 4.6 15.8 11.4 21.2l7.4-5.2L19 9.4Z" fill="currentColor" fill-opacity="0.28"/><path d="M13.6 2.8 6.4 8.2 4.6 15.8 11.4 21.2l7.4-5.2L19 9.4Z"/><path d="m13.6 2.8-2.8 9.8 8-3.2M10.8 12.6 4.6 15.8M10.8 12.6l.6 8.6"/>',
    'brand-sympy': '<path d="M6.5 6h11M12 6c-2 3.2-2.5 5.4-1.6 7.8 1 2.7 1.8 3.6 2.4 4.2M7.2 18h9.6" stroke-width="2"/><circle cx="17.5" cy="14" r="1.8" fill="currentColor"/>',
    'brand-github': '<path d="M12 3.2a8.8 8.8 0 0 0-2.8 17.2c.4.1.6-.2.6-.4v-1.6c-2.4.5-2.9-1-2.9-1-.4-1-1-1.3-1-1.3-.8-.5.1-.5.1-.5.9.1 1.3.9 1.3.9.8 1.3 2 .9 2.5.7.1-.6.3-.9.6-1.2-1.9-.2-3.9-1-3.9-4.3 0-.9.3-1.7.9-2.3-.1-.2-.4-1.1.1-2.3 0 0 .7-.2 2.4.9a8.2 8.2 0 0 1 4.4 0c1.7-1.1 2.4-.9 2.4-.9.5 1.2.2 2.1.1 2.3.6.6.9 1.4.9 2.3 0 3.3-2 4.1-3.9 4.3.3.3.6.8.6 1.6v2.4c0 .2.2.5.6.4A8.8 8.8 0 0 0 12 3.2Z" fill="currentColor" stroke="none"/>',
    'brand-n8n': '<circle cx="6" cy="12" r="2.2" fill="currentColor"/><circle cx="12" cy="7.5" r="2.2" fill="currentColor" fill-opacity="0.35"/><circle cx="12" cy="7.5" r="2.2"/><circle cx="18" cy="12" r="2.2" fill="currentColor"/><circle cx="12" cy="16.5" r="2.2" fill="currentColor" fill-opacity="0.35"/><circle cx="12" cy="16.5" r="2.2"/><path d="M8.1 11.2 10.2 8.9M13.8 8.9l2.1 2.3M8.1 12.8l2.1 2.3M13.8 15.1l2.1-2.3"/>',
    'brand-notion': '<rect x="4.5" y="4" width="15" height="16" rx="2.6" fill="currentColor" fill-opacity="0.16"/><rect x="4.5" y="4" width="15" height="16" rx="2.6"/><path d="M8.6 16V8.5l6.8 7.5V8.5" stroke-width="2.1"/>',
    'brand-codex': '<rect x="4" y="5" width="16" height="14" rx="3" fill="currentColor" fill-opacity="0.18"/><rect x="4" y="5" width="16" height="14" rx="3"/><path d="m8 10 2.6 2L8 14M12.5 14.5H16" stroke-width="2"/>',
    'brand-companion': '<rect x="6.8" y="2.8" width="10.4" height="18.4" rx="2.8" fill="currentColor" fill-opacity="0.18"/><rect x="6.8" y="2.8" width="10.4" height="18.4" rx="2.8"/><path d="M10.2 5.4h3.6M10.6 18.2h2.8"/><circle cx="12" cy="11.6" r="2.1" fill="currentColor" fill-opacity="0.45"/>',
  };

  const UI_ICONS = {
    all: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>',
    list: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    active: '<circle cx="12" cy="12" r="8"/><path d="m8.8 12.2 2.2 2.2 4.4-4.6"/>',
    attention: '<path d="M12 4 3.5 19h17Z"/><path d="M12 9.5v4.5M12 16.5h.01"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.6L20 8.5"/><path d="M20 4v4.5h-4.5"/>',
    shield: '<path d="M12 3 4.5 6.2V12c0 4.2 3.1 7.7 7.5 8.8 4.4-1.1 7.5-4.6 7.5-8.8V6.2Z"/><path d="m9 12.2 2 2 4-4"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    expand: '<path d="M15 4h5v5M9 20H4v-5M20 4l-6 6M4 20l6-6"/>',
    pulse: '<path d="M3 12h4l2.4-6 4.2 12L16.5 12H21"/>',
    radar: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4"/><path d="m12 12 6-6"/>',
    lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
  };

  const GOOGLE_G_SVG = '<svg class="uc-google-g" viewBox="0 0 24 24" aria-hidden="true">'
    + '<path fill="#4285F4" d="M23.52 12.27c0-.85-.08-1.68-.22-2.48H12v4.69h6.46a5.52 5.52 0 0 1-2.39 3.62v3h3.87c2.26-2.08 3.58-5.15 3.58-8.83Z"/>'
    + '<path fill="#34A853" d="M12 24c3.24 0 5.95-1.07 7.94-2.9l-3.87-3c-1.07.72-2.45 1.15-4.07 1.15-3.13 0-5.78-2.11-6.73-4.96H1.27v3.1A12 12 0 0 0 12 24Z"/>'
    + '<path fill="#FBBC05" d="M5.27 14.29a7.2 7.2 0 0 1 0-4.58v-3.1H1.27a12 12 0 0 0 0 10.78l4-3.1Z"/>'
    + '<path fill="#EA4335" d="M12 4.75c1.76 0 3.34.6 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.27 6.61l4 3.1C6.22 6.86 8.87 4.75 12 4.75Z"/>'
    + '</svg>';

  const ICON_IDS = Object.keys(ICON_PATHS);
  const BRAND_ICON_IDS = Object.keys(BRAND_PATHS);
  const COLORS = ['indigo', 'ocean', 'teal', 'mint', 'violet', 'amber', 'coral', 'rose', 'obsidian', 'graphite'];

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
    needs_config: 'Necesita clave',
    connected: 'Conectado',
    verified: 'Verificado',
    partial: 'Parcial',
    degraded: 'Degradado',
    blocked: 'Bloqueado',
    incompatible: 'Incompatible',
  };

  // Only a time measured in this session is shown; what the catalog estimates is not a fact.
  const measuredMs = {};
  const stateLabel = (cap, hs) => hs === 'verified' && !measuredMs[cap.capability_id] ? 'Listo' : STATE_LABELS[hs];
  const remember = probe => { if (probe && probe.capability_id && probe.latency_ms > 0) measuredMs[probe.capability_id] = probe.latency_ms; return probe; };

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
    { name: 'Ollama Cloud', category: 'intelligence', flow: 'preset', endpoint: 'https://ollama.com/v1', icon: 'brand-ollama', color: 'obsidian' },
    { name: 'OpenRouter', category: 'intelligence', flow: 'preset', endpoint: 'https://openrouter.ai/api/v1', icon: 'brand-openai', color: 'indigo' },
    { name: 'DeepSeek', category: 'intelligence', flow: 'preset', endpoint: 'https://api.deepseek.com/v1', icon: 'brand-deepseek', color: 'ocean' },
    { name: 'OpenAI', category: 'intelligence', flow: 'preset', endpoint: 'https://api.openai.com/v1', icon: 'brand-openai', color: 'teal' },
    { name: 'Claude', category: 'intelligence', flow: 'preset', endpoint: 'https://api.anthropic.com/v1', icon: 'brand-claude', color: 'coral' },
    { name: 'ElevenLabs', category: 'voice', flow: 'preset', endpoint: 'https://api.elevenlabs.io/v1', icon: 'brand-elevenlabs', color: 'violet' },
    { name: 'ComfyUI', category: 'creative', flow: 'url', endpoint: 'http://127.0.0.1:8188', icon: 'brand-comfyui', color: 'rose' },
    { name: 'Blender 4.x', category: 'spatial', flow: 'sdk', endpoint: 'local://blender', icon: 'brand-blender', color: 'amber' },
    { name: 'Obsidian', category: 'knowledge', flow: 'obsidian', endpoint: '', icon: 'brand-obsidian', color: 'violet' },
    { name: 'GitHub', category: 'development', flow: 'preset', endpoint: 'https://api.github.com', icon: 'brand-github', color: 'obsidian' },
    { name: 'n8n Local', category: 'automation', flow: 'url', endpoint: 'http://127.0.0.1:5678', icon: 'brand-n8n', color: 'rose' },
    { name: 'Agente A2A', category: 'agents', flow: 'a2a', endpoint: 'https://agente/.well-known/agent.json', icon: 'brand-codex', color: 'mint' },
  ];

  const BRAND_ICONS = [
    [/ollama/i, 'brand-ollama', 'obsidian'],
    [/deepseek/i, 'brand-deepseek', 'ocean'],
    [/openai|gpt/i, 'brand-openai', 'teal'],
    [/claude|anthropic/i, 'brand-claude', 'coral'],
    [/gemini|google/i, 'brand-gemini', 'ocean'],
    [/elevenlabs/i, 'brand-elevenlabs', 'violet'],
    [/moss|piper|whisper|kokoro|deepgram|cartesia/i, 'brand-moss', 'mint'],
    [/comfyui|flux|stable|ideogram/i, 'brand-comfyui', 'rose'],
    [/runway|veo|kling|luma/i, 'brand-runway', 'amber'],
    [/blender|cad|freecad|sketchup|revit/i, 'brand-blender', 'amber'],
    [/tripo|meshy|hunyuan|trellis/i, 'brand-tripo', 'violet'],
    [/obsidian/i, 'brand-obsidian', 'violet'],
    [/notion|zotero|logseq|readwise/i, 'brand-notion', 'graphite'],
    [/sympy|numpy|scipy|pandas|duckdb/i, 'brand-sympy', 'mint'],
    [/github|gitlab/i, 'brand-github', 'obsidian'],
    [/n8n|home|webhook/i, 'brand-n8n', 'rose'],
    [/codex|a2a/i, 'brand-codex', 'indigo'],
    [/companion|android|mobile|cua/i, 'brand-companion', 'teal'],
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
    devices: ['phone', 'teal'],
    development: ['code', 'obsidian'],
    custom: ['plug', 'graphite'],
  };

  const CATEGORY_TAGLINE = {
    intelligence: 'Razonamiento, texto y salida estructurada',
    voice: 'Síntesis y reconocimiento de voz en vivo',
    creative: 'Generación visual, vídeo y flujos creativos',
    spatial: 'Modelado 3D, render y geometría paramétrica',
    knowledge: 'Notas, backlinks y contexto documental',
    engineering: 'Cálculo simbólico y herramientas deterministas',
    applications: 'Espacio de trabajo y API externa autorizada',
    automation: 'Workflows y disparadores automatizados',
    agents: 'Delegación acotada en TaskGraph',
    devices: 'Control remoto y sincronización Companion',
    development: 'Repositorios, código y revisiones',
    custom: 'Integración personalizada por el usuario',
  };

  const TRANSPORT_LABELS = {
    openai_compat: 'OpenAI API',
    native_api: 'API nativa',
    rest_openapi: 'REST / OpenAPI',
    websocket: 'WebSocket',
    webrtc: 'WebRTC',
    local_files: 'Vault local',
    local_library: 'Local',
    cli: 'CLI local',
    mcp_local: 'MCP local',
    mcp_remote: 'MCP remoto',
    streamable_http: 'MCP HTTP',
    stdio: 'MCP stdio',
    a2a: 'A2A',
    cua_driver: 'Companion',
    sdk: 'SDK',
    webhook: 'Webhook',
  };

  const GOOGLE_PRESETS = [
    { id: 'mcp_fast', title: 'MCP Rápido', desc: 'Lectura de Gmail, Drive y Calendar + puente MCP' },
    { id: 'workspace', title: 'Workspace Total', desc: 'Correo, agenda, Docs, Sheets y Drive' },
    { id: 'gemini', title: 'Gemini AI', desc: 'Modelos y recuperación con cuenta Google' },
  ];

  function isValidIconId(id) {
    return typeof id === 'string' && (Boolean(ICON_PATHS[id]) || Boolean(BRAND_PATHS[id]) || /^mono:.{1,2}$/u.test(id));
  }

  function resolveVisual(cap) {
    if (cap && cap.icon && (cap.icon.id || cap.icon.color)) {
      const catDef = CATEGORY_FALLBACK[cap.category] || ['plug', 'graphite'];
      return {
        id: isValidIconId(cap.icon.id) ? cap.icon.id : catDef[0],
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

  function describeCapability(cap) {
    if (cap && cap.description && String(cap.description).trim().length > 4) {
      return String(cap.description).trim();
    }
    return CATEGORY_TAGLINE[String((cap && cap.category) || 'custom').toLowerCase()] || CATEGORY_TAGLINE.custom;
  }

  function formatTransport(t) {
    return TRANSPORT_LABELS[t] || String(t || 'SDK');
  }

  function authKindFor(cap) {
    const compat = (cap && cap.compatibility) || {};
    if (compat.google_linked || cap.auth_mode === 'oauth_google_pkce') return ['google', 'Google'];
    if (compat.has_credential) return ['vault', 'Vault'];
    if (cap.auth_mode === 'none' || compat.local) return ['local', 'Local'];
    return null;
  }

  function signalLevel(ms) {
    if (typeof ms !== 'number' || ms <= 0) return null;
    if (ms < 300) return 'fast';
    if (ms < 1000) return 'mid';
    return 'slow';
  }

  const state = {
    category: 'all',
    quickView: 'all',
    viewMode: 'grid',       // 'grid' | 'list'
    profile: 'auto',
    flow: 'preset',
    searchQuery: '',
    stateFilter: 'all',
    expandedId: null,
    inspectorTab: 'summary', // 'summary' | 'credentials' | 'appearance'
    iconMode: 'brands',
    studioOpen: false,
    modalOpen: false,
    hubModalOpen: false,
    hubTab: 'google',        // 'google' | 'mcp'
    sweeping: false,
    discovering: false,
    discoveryResult: null,
    googleStatus: { connected: false, email: '', client_id_configured: false, unlocked_capabilities: [] },
    googleDraft: { preset: 'mcp_fast', client_id: '', client_secret: '' },
    mcpOverview: { host_available: false, connections: [], templates: [] },
    mcpDraft: { name: '', transport: 'streamable_http', url: '', command: '', token: '', use_google_auth: false },
    credDraft: '',
    lastProbe: null,
    editDraft: null,
    createDraft: {
      name: '',
      category: 'intelligence',
      flow: 'url',
      endpoint: '',
      token: '',
      description: '',
      icon_id: 'brand-ollama',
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
    const body = (isUi ? UI_ICONS[name] : (BRAND_PATHS[name] || ICON_PATHS[name])) || ICON_PATHS.plug;
    const holder = el('span');
    holder.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
    return holder.firstChild || holder;
  };

  const googleG = () => {
    const holder = el('span');
    holder.innerHTML = GOOGLE_G_SVG;
    return holder.firstChild || holder;
  };

  const squircle = (iconId, color, sizeClass) => {
    const cls = sizeClass ? `uc-squircle ${sizeClass}` : 'uc-squircle';
    const box = el('div', cls);
    box.dataset.color = COLORS.includes(color) ? color : 'indigo';
    if (typeof iconId === 'string' && iconId.startsWith('mono:')) {
      box.append(el('span', 'uc-mono-glyph', iconId.slice(5).trim().slice(0, 2).toUpperCase() || 'AX'));
    } else {
      box.append(svgIcon(iconId, false));
    }
    return box;
  };

  const signalBars = (ms) => {
    const lvl = signalLevel(ms);
    if (!lvl) return null;
    const wrap = el('span', 'uc-signal');
    wrap.dataset.level = lvl;
    wrap.setAttribute('aria-hidden', 'true');
    wrap.append(el('i'), el('i'), el('i'));
    return wrap;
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
    state.hubModalOpen = false;
    syncStudioMount();
    render();
  }

  function openCreateModal() {
    state.modalOpen = true;
    state.hubModalOpen = false;
    state.toast = '';
    const catDef = CATEGORY_FALLBACK[state.category] || ['sparkles', 'indigo'];
    state.iconMode = 'brands';
    state.createDraft = {
      name: '',
      category: state.category === 'all' ? 'intelligence' : state.category,
      flow: 'url',
      endpoint: '',
      token: '',
      description: '',
      icon_id: state.category === 'all' ? 'brand-ollama' : catDef[0],
      icon_color: catDef[1],
      auto_test: true,
    };
    render();
  }

  function closeCreateModal() {
    state.modalOpen = false;
    if (state.createDraft) state.createDraft.token = '';
    render();
  }

  function openGoogleMcpModal(tab) {
    state.hubModalOpen = true;
    state.modalOpen = false;
    state.hubTab = tab === 'mcp' ? 'mcp' : 'google';
    state.toast = '';
    render();
    void refreshGoogleAndMcp();
  }

  function closeGoogleMcpModal() {
    state.hubModalOpen = false;
    state.googleDraft.client_secret = '';
    state.mcpDraft.token = '';
    render();
  }

  function setViewMode(mode) {
    state.viewMode = mode === 'list' ? 'list' : 'grid';
    render();
  }

  function selectInspector(capId) {
    if (!capId || state.expandedId === capId) {
      state.expandedId = null;
      state.editDraft = null;
      state.credDraft = '';
      state.lastProbe = null;
      state.inspectorTab = 'summary';
    } else {
      const cap = state.capabilities.find(c => c.capability_id === capId);
      const vis = resolveVisual(cap);
      state.expandedId = capId;
      state.inspectorTab = 'summary';
      state.credDraft = '';
      state.iconMode = vis.id.startsWith('mono:') ? 'monogram' : (BRAND_PATHS[vis.id] ? 'brands' : 'icons');
      state.lastProbe = null;
      state.editDraft = cap ? {
        title: cap.title || '',
        description: describeCapability(cap),
        endpoint_url: cap.endpoint_url || (cap.compatibility && cap.compatibility.endpoint_url) || '',
        icon_id: vis.id,
        icon_color: vis.color,
      } : null;
    }
    render();
  }

  function setInspectorTab(tab) {
    state.inspectorTab = ['summary', 'credentials', 'appearance'].includes(tab) ? tab : 'summary';
    render();
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        if (state.hubModalOpen) closeGoogleMcpModal();
        else if (state.modalOpen) closeCreateModal();
        else if (state.expandedId) selectInspector(null);
        else if (state.studioOpen) closeStudio();
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k' && state.studioOpen) {
        if (typeof e.preventDefault === 'function') e.preventDefault();
        const input = root.querySelector('.uc-search input');
        if (input && typeof input.focus === 'function') input.focus();
      }
    });
  }

  function isHealthyActive(c) {
    const hs = STATE_LABELS[c.health_status] ? c.health_status : 'available';
    return (hs === 'verified' || hs === 'connected') && !c.paused;
  }

  function needsAttention(c) {
    return ['needs_config', 'degraded', 'blocked', 'incompatible'].includes(c.health_status);
  }

  function filteredCapabilities() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.capabilities.filter(c => {
      const cat = String(c.category || 'custom').toLowerCase();
      const hs = STATE_LABELS[c.health_status] ? c.health_status : 'available';
      if (state.quickView === 'active' && !isHealthyActive(c)) return false;
      if (state.quickView === 'attention' && !needsAttention(c)) return false;
      if (state.category !== 'all' && cat !== state.category) return false;
      if (state.stateFilter !== 'all' && hs !== state.stateFilter) return false;
      if (q) {
        const hay = `${c.title || ''} ${c.description || ''} ${c.capability_id || ''} ${c.provider_id || ''} ${c.transport || ''} ${cat}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function countFor(catId) {
    if (catId === 'all') return state.capabilities.length;
    return state.capabilities.filter(c => String(c.category || 'custom').toLowerCase() === catId).length;
  }

  async function refreshGoogleAndMcp() {
    try {
      const [gRes, mRes] = await Promise.all([
        api('GET', 'google/status').catch(() => null),
        api('GET', 'mcp/overview').catch(() => null),
      ]);
      if (gRes && typeof gRes === 'object') state.googleStatus = gRes;
      if (mRes && typeof mRes === 'object') state.mcpOverview = mRes;
    } catch (_err) {
      /* graceful */
    }
    render();
  }

  async function discoverLocal(autoRegister) {
    state.discovering = true;
    render();
    try {
      const res = await api('POST', 'discover/local', { auto_register: Boolean(autoRegister) });
      state.discoveryResult = res;
      if (autoRegister) await refresh();
      const s = (res && res.summary) || {};
      showToast(`Detectado: ${s.running || 0} activos · ${s.installed || 0} instalados · ${s.vaults || 0} vaults`);
    } catch (err) {
      showToast(err.message || 'No se pudo escanear el entorno local');
    } finally {
      state.discovering = false;
      render();
    }
  }

  async function testActiveConnections() {
    const targets = state.capabilities.filter(c => !c.paused && (c.health_status === 'verified' || c.health_status === 'connected')).slice(0, 8);
    if (!targets.length) {
      showToast('No hay conexiones activas para probar');
      return;
    }
    state.sweeping = true;
    render();
    let ok = 0;
    const times = [];
    for (const c of targets) {
      try {
        const res = remember(await api('POST', 'connections/test', { capability_id: c.capability_id }));
        if (res && res.reachable !== false) ok += 1;
        if (res && res.latency_ms > 0) times.push(res.latency_ms);
      } catch (_err) { /* continue */ }
    }
    state.sweeping = false;
    await refresh();
    showToast(`${ok}/${targets.length} activas${times.length ? ` · latencia media ${Math.round(times.reduce((a, b) => a + b, 0) / times.length)} ms` : ''}`);
  }

  function renderSidebar() {
    const sb = el('aside', 'uc-sidebar');
    const activeN = state.capabilities.filter(isHealthyActive).length;

    const brand = el('div', 'uc-brand');
    const brandLeft = el('div', 'uc-brand-left');
    brandLeft.append(el('span', 'uc-brand-badge', 'AX'), el('span', 'uc-brand-title', 'Ecosistema'));
    const pill = el('span', 'uc-brand-pill');
    pill.append(el('span', 'uc-brand-pill-dot'), el('span', null, `${activeN} ON`));
    brand.append(brandLeft, pill);

    const searchWrap = el('div', 'uc-search');
    searchWrap.append(svgIcon('search', true));
    const searchInput = el('input');
    searchInput.type = 'search';
    searchInput.placeholder = 'Buscar…';
    searchInput.setAttribute('aria-label', 'Buscar conexiones');
    searchInput.value = state.searchQuery;
    searchInput.oninput = () => { state.searchQuery = searchInput.value; render(); };
    searchWrap.append(searchInput, el('kbd', 'uc-kbd', '⌘K'));

    // Quick Auth Buttons (Google & MCP Hub)
    const qa = el('div', 'uc-quick-auth');
    const gBtn = el('button', 'uc-qa-btn');
    gBtn.type = 'button';
    gBtn.dataset.connected = String(Boolean(state.googleStatus.connected));
    gBtn.append(googleG(), el('span', null, state.googleStatus.connected ? 'Google ON' : 'Google Auth'));
    gBtn.onclick = () => openGoogleMcpModal('google');

    const mBtn = el('button', 'uc-qa-btn');
    mBtn.type = 'button';
    const mcpCount = (state.mcpOverview.connections || []).length;
    mBtn.append(svgIcon('bolt', false), el('span', null, mcpCount ? `MCP (${mcpCount})` : 'MCP Hub'));
    mBtn.onclick = () => openGoogleMcpModal('mcp');
    qa.append(gBtn, mBtn);

    const diveBtn = el('button', 'uc-qa-btn uc-dive-btn');
    diveBtn.type = 'button';
    diveBtn.append(svgIcon('sparkles', false), el('span', null, 'Configurar AXX DIVE'));
    diveBtn.onclick = () => { if (A.diveSetup && typeof A.diveSetup.open === 'function') A.diveSetup.open({ tab: 'setup' }); };
    qa.append(diveBtn);

    const quickGroup = el('nav', 'uc-nav-group');
    const attnN = state.capabilities.filter(needsAttention).length;
    for (const q of [
      { id: 'all', label: 'Todas', icon: 'all', count: state.capabilities.length },
      { id: 'active', label: 'Activas', icon: 'active', count: activeN },
      { id: 'attention', label: 'Atención', icon: 'attention', count: attnN },
    ]) {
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
    const pCard = el('div', 'uc-profile-card');
    pCard.append(el('span', 'uc-profile-label', 'Enrutamiento'));
    const profSel = el('select', 'uc-foot-select');
    profSel.setAttribute('aria-label', 'Perfil de selección');
    for (const p of PROFILES) {
      const opt = el('option', null, p.label);
      opt.value = p.id;
      opt.selected = state.profile === p.id;
      profSel.append(opt);
    }
    profSel.onchange = () => { state.profile = profSel.value; showToast(`Perfil: ${(PROFILES.find(p => p.id === state.profile) || {}).label}`); };
    pCard.append(profSel);

    const shield = el('div', 'uc-shield-line');
    shield.append(svgIcon('shield', true), el('span', null, 'Vault DPAPI · Compras OFF · AX 30%'));
    foot.append(pCard, shield);

    sb.append(brand, searchWrap, qa, quickGroup, catGroup, foot);
    return sb;
  }

  function renderSpotlight() {
    const ov = state.overview || {};
    const activeCaps = state.capabilities.filter(isHealthyActive);
    const protoN = (ov.extensions_installed || 0) + (ov.openapi_specs || 0) + (ov.a2a_agents || 0);
    const costStr = ov.cost_ledger && typeof ov.cost_ledger.total_actual_or_estimated_usd === 'number'
      ? '$' + ov.cost_ledger.total_actual_or_estimated_usd.toFixed(2)
      : '$0.00';

    const hero = el('section', 'uc-spotlight');
    const copy = el('div', 'uc-spotlight-copy');
    copy.append(
      el('span', 'uc-spotlight-eyebrow', 'Convergencia activa'),
      el('h4', 'uc-spotlight-title', `${activeCaps.length} de ${state.capabilities.length} motores listos`),
      el('p', 'uc-spotlight-sub', `${protoN} externos · Vault DPAPI · Reserva AX 30% · ${costStr} hoy`)
    );

    const right = el('div', 'uc-spotlight-right');
    if (activeCaps.length) {
      const dock = el('div', 'uc-stack-dock');
      for (const cap of activeCaps.slice(0, 5)) {
        const vis = resolveVisual(cap);
        const item = el('div', 'uc-stack-item');
        item.title = cap.title || cap.capability_id;
        item.append(squircle(vis.id, vis.color, 'uc-squircle-sm'), el('span', 'uc-stack-dot'));
        dock.append(item);
      }
      right.append(dock);
    }

    const acts = el('div', 'uc-spotlight-actions');
    const gBtn = el('button', 'uc-btn uc-btn-google');
    gBtn.type = 'button';
    gBtn.dataset.connected = String(Boolean(state.googleStatus.connected));
    gBtn.append(googleG(), el('span', null, state.googleStatus.connected ? (state.googleStatus.email || 'Google conectado') : 'Google Auth'));
    gBtn.onclick = () => openGoogleMcpModal('google');

    const mcpBtn = el('button', 'uc-btn');
    mcpBtn.type = 'button';
    const toolN = (state.mcpOverview.connections || []).reduce((acc, c) => acc + ((c.tools || []).length), 0);
    mcpBtn.append(svgIcon('bolt', false), el('span', null, 'MCP Rápido'), el('span', 'uc-btn-badge', String(toolN)));
    mcpBtn.onclick = () => openGoogleMcpModal('mcp');

    const scanBtn = el('button', 'uc-btn');
    scanBtn.type = 'button';
    scanBtn.append(svgIcon('radar', true), el('span', null, state.discovering ? 'Escaneando…' : 'Detectar local'));
    scanBtn.onclick = () => void discoverLocal(false);

    const sweepBtn = el('button', 'uc-btn');
    sweepBtn.type = 'button';
    sweepBtn.append(svgIcon('pulse', true), el('span', null, state.sweeping ? 'Probando…' : 'Probar activos'));
    sweepBtn.onclick = () => void testActiveConnections();

    acts.append(gBtn, mcpBtn, scanBtn, sweepBtn);
    right.append(acts);
    hero.append(copy, right);
    return hero;
  }

  function renderDiscoveryTray() {
    const res = state.discoveryResult;
    if (!res || !Array.isArray(res.items)) return null;
    const found = res.items.filter(x => x.status === 'running' || x.status === 'installed');
    const tray = el('section', 'uc-discovery-tray');
    const head = el('div', 'uc-discovery-head');
    head.append(el('h5', 'uc-discovery-title', `Entorno local detectado (${found.length} disponibles · ${res.duration_ms || 0} ms)`));

    const hActs = el('div', 'uc-head-actions');
    const allBtn = el('button', 'uc-btn uc-btn-primary uc-btn-xs', 'Activar todos');
    allBtn.type = 'button';
    allBtn.onclick = () => void discoverLocal(true);
    const hideBtn = el('button', 'uc-btn uc-btn-ghost uc-btn-xs', 'Ocultar');
    hideBtn.type = 'button';
    hideBtn.onclick = () => { state.discoveryResult = null; render(); };
    hActs.append(allBtn, hideBtn);
    head.append(hActs);
    tray.append(head);

    if (!found.length) {
      tray.append(el('p', 'uc-subtitle', 'No se detectaron servicios adicionales en localhost ahora mismo.'));
      return tray;
    }

    const grid = el('div', 'uc-discovery-grid');
    for (const it of found.slice(0, 8)) {
      const row = el('div', 'uc-discovery-item');
      const copy = el('div', 'uc-discovery-copy');
      const statusTxt = it.status === 'running' ? `Activo · ${it.latency_ms || 0} ms` : 'Instalado';
      copy.append(el('div', 'uc-discovery-name', it.title), el('div', 'uc-discovery-meta', statusTxt));
      const actBtn = el('button', 'uc-btn uc-btn-xs', 'Activar');
      actBtn.type = 'button';
      actBtn.onclick = async () => {
        await runAction('POST', 'connections/create', {
          name: it.title,
          category: it.category,
          flow: it.kind === 'obsidian_vault' ? 'obsidian' : (it.kind === 'loopback_http' ? 'url' : 'sdk'),
          endpoint_url: it.kind === 'obsidian_vault' ? '' : (it.endpoint_url || ''),
          vault_path: it.kind === 'obsidian_vault' ? (it.endpoint_url || '') : '',
          icon_id: it.icon_id,
          icon_color: it.icon_color,
          auto_test: it.kind === 'loopback_http',
        }, `${it.title} activado`);
      };
      row.append(squircle(it.icon_id, it.icon_color, 'uc-squircle-sm'), copy, actBtn);
      grid.append(row);
    }
    tray.append(grid);
    return tray;
  }

  function renderIconStudio(draft, onSelect, onColor) {
    const wrap = el('div');
    wrap.style.display = 'grid';
    wrap.style.gap = '9px';

    const seg = el('div', 'uc-segmented uc-segmented-full');
    for (const [m, label] of [['brands', 'Marcas'], ['icons', 'Iconos'], ['monogram', 'Monograma']]) {
      const b = el('button', 'uc-seg-btn', label);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(state.iconMode === m));
      b.onclick = () => { state.iconMode = m; render(); };
      seg.append(b);
    }
    wrap.append(seg);

    if (state.iconMode === 'monogram') {
      const box = el('div', 'uc-mono-box');
      const liveSq = squircle(draft.icon_id.startsWith('mono:') ? draft.icon_id : 'mono:AX', draft.icon_color, '');
      const f = el('div', 'uc-field');
      f.style.flex = '1 1 auto';
      const inp = el('input');
      inp.maxLength = 2;
      inp.placeholder = 'LM';
      inp.setAttribute('aria-label', 'Monograma de 1 o 2 letras');
      inp.value = draft.icon_id.startsWith('mono:') ? draft.icon_id.slice(5) : '';
      inp.oninput = () => {
        const clean = inp.value.trim().slice(0, 2).toUpperCase();
        const nextId = `mono:${clean || 'AX'}`;
        draft.icon_id = nextId;
        const g = liveSq.querySelector('.uc-mono-glyph');
        if (g) g.textContent = clean || 'AX';
        if (typeof onSelect === 'function') onSelect(nextId, true);
      };
      f.append(el('label', null, 'Iniciales (1–2 caracteres)'), inp);
      box.append(liveSq, f);
      wrap.append(box);
    } else {
      const ids = state.iconMode === 'brands' ? BRAND_ICON_IDS : ICON_IDS;
      const grid = el('div', 'uc-icon-grid');
      for (const id of ids) {
        const opt = el('button', 'uc-icon-opt');
        opt.type = 'button';
        opt.setAttribute('aria-label', `Elegir icono ${id}`);
        opt.setAttribute('aria-pressed', String(draft.icon_id === id));
        opt.append(svgIcon(id, false));
        opt.onclick = () => onSelect(id, false);
        grid.append(opt);
      }
      wrap.append(grid);
    }

    const colLabel = el('p', 'uc-section-title', 'Acabado');
    colLabel.style.marginBottom = '0';
    const swRow = el('div', 'uc-swatch-row');
    for (const col of COLORS) {
      const sw = el('button', 'uc-swatch');
      sw.type = 'button';
      sw.dataset.color = col;
      sw.setAttribute('aria-label', `Elegir color ${col}`);
      sw.setAttribute('aria-pressed', String(draft.icon_color === col));
      sw.onclick = () => onColor(col);
      swRow.append(sw);
    }
    wrap.append(colLabel, swRow);
    return wrap;
  }

  function renderCard(cap) {
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const vis = resolveVisual(cap);
    const attn = needsAttention(cap);
    const auth = authKindFor(cap);
    const card = el('article', 'uc-card');
    card.dataset.capabilityId = cap.capability_id;
    card.dataset.color = vis.color;
    card.dataset.selected = String(state.expandedId === cap.capability_id);
    card.dataset.paused = String(Boolean(cap.paused));
    card.onclick = () => selectInspector(cap.capability_id);

    const top = el('div', 'uc-card-top');
    const copy = el('div', 'uc-card-copy');
    copy.append(
      el('h4', 'uc-card-title', cap.title || cap.capability_id),
      el('p', 'uc-card-sub', describeCapability(cap))
    );

    const toggle = el('button', 'uc-switch');
    toggle.type = 'button';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(!cap.paused));
    if (attn) toggle.dataset.muted = 'true';
    toggle.setAttribute('aria-label', cap.paused ? `Reanudar ${cap.title}` : `Pausar ${cap.title}`);
    toggle.onclick = (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      void runAction('POST', cap.paused ? 'connections/resume' : 'connections/pause',
        { capability_id: cap.capability_id },
        cap.paused ? `${cap.title} reanudado` : `${cap.title} en pausa`);
    };

    top.append(squircle(vis.id, vis.color, ''), copy, toggle);

    const foot = el('div', 'uc-card-foot');
    const st = el('div', 'uc-status-line');
    const dot = el('span', 'uc-dot');
    dot.dataset.state = hs;
    const ms = measuredMs[cap.capability_id];
    st.append(dot, el('span', null, `${stateLabel(cap, hs)}${ms ? ` · ${Math.round(ms)} ms` : ''}`));
    const bars = signalBars(ms);
    if (bars) st.append(bars);

    const rightMeta = el('div', 'uc-card-meta-right');
    const protoLabel = formatTransport(cap.transport);
    if (auth && !(auth[0] === 'local' && protoLabel === 'Local')) {
      const ab = el('span', 'uc-auth-badge', auth[1]);
      ab.dataset.kind = auth[0];
      rightMeta.append(ab);
    }
    rightMeta.append(el('span', 'uc-proto-tag', protoLabel));
    rightMeta.append(attn ? el('span', 'uc-card-cta', 'Configurar') : el('span', 'uc-card-chevron', '›'));

    foot.append(st, rightMeta);
    card.append(top, foot);
    return card;
  }

  function renderListRow(cap) {
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const vis = resolveVisual(cap);
    const auth = authKindFor(cap);
    const row = el('div', 'uc-list-row');
    row.dataset.capabilityId = cap.capability_id;
    row.dataset.selected = String(state.expandedId === cap.capability_id);
    row.onclick = () => selectInspector(cap.capability_id);

    const copy = el('div', 'uc-card-copy');
    copy.append(el('h4', 'uc-card-title', cap.title || cap.capability_id), el('p', 'uc-card-sub', describeCapability(cap)));

    const st = el('div', 'uc-status-line uc-list-hide-sm');
    const dot = el('span', 'uc-dot');
    dot.dataset.state = hs;
    const ms = measuredMs[cap.capability_id];
    st.append(dot, el('span', null, `${stateLabel(cap, hs)}${ms ? ` · ${Math.round(ms)} ms` : ''}`));
    const bars = signalBars(ms);
    if (bars) st.append(bars);

    const tags = el('div', 'uc-card-meta-right uc-list-hide-sm');
    const protoLabel = formatTransport(cap.transport);
    if (auth && !(auth[0] === 'local' && protoLabel === 'Local')) {
      const ab = el('span', 'uc-auth-badge', auth[1]);
      ab.dataset.kind = auth[0];
      tags.append(ab);
    }
    tags.append(el('span', 'uc-proto-tag', protoLabel));

    const toggle = el('button', 'uc-switch');
    toggle.type = 'button';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(!cap.paused));
    if (needsAttention(cap)) toggle.dataset.muted = 'true';
    toggle.onclick = (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      void runAction('POST', cap.paused ? 'connections/resume' : 'connections/pause',
        { capability_id: cap.capability_id },
        cap.paused ? `${cap.title} reanudado` : `${cap.title} en pausa`);
    };

    row.append(squircle(vis.id, vis.color, 'uc-squircle-sm'), copy, st, tags, toggle, el('span', 'uc-card-chevron', '›'));
    return row;
  }

  function renderInspector() {
    if (!state.expandedId) return null;
    const cap = state.capabilities.find(c => c.capability_id === state.expandedId);
    if (!cap) return null;
    const hs = STATE_LABELS[cap.health_status] ? cap.health_status : 'available';
    const vis = resolveVisual(cap);
    const compat = cap.compatibility || {};
    if (!state.editDraft) {
      state.editDraft = {
        title: cap.title || '',
        description: describeCapability(cap),
        endpoint_url: cap.endpoint_url || compat.endpoint_url || '',
        icon_id: vis.id,
        icon_color: vis.color,
      };
    }

    const backdrop = el('div', 'uc-sheet-backdrop');
    backdrop.onclick = (e) => { if (e.target === backdrop) selectInspector(null); };

    const sheet = el('aside', 'uc-sheet');
    sheet.setAttribute('aria-label', `Configurar ${cap.title}`);

    const hero = el('div', 'uc-sheet-hero');
    hero.dataset.tint = state.editDraft.icon_color || vis.color;

    const head = el('div', 'uc-sheet-head');
    const headCopy = el('div');
    headCopy.style.flex = '1 1 auto';
    headCopy.style.minWidth = '0';
    const titleEl = el('h4', 'uc-sheet-title', state.editDraft.title || cap.title);
    const sub = el('p', 'uc-sheet-sub');
    const dot = el('span', 'uc-dot');
    dot.dataset.state = hs;
    sub.append(dot, el('span', null, `${STATE_LABELS[hs]} · ${formatTransport(cap.transport)}`));
    headCopy.append(titleEl, sub);

    const closeBtn = el('button', 'uc-btn uc-btn-ghost uc-btn-icon');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Cerrar inspector');
    closeBtn.append(svgIcon('close', true));
    closeBtn.onclick = () => selectInspector(null);
    head.append(squircle(state.editDraft.icon_id, state.editDraft.icon_color, 'uc-squircle-lg'), headCopy, closeBtn);

    const seg = el('div', 'uc-segmented uc-segmented-full');
    for (const [id, label] of [['summary', 'Resumen'], ['credentials', 'Credenciales'], ['appearance', 'Apariencia']]) {
      const b = el('button', 'uc-seg-btn', label);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(state.inspectorTab === id));
      b.onclick = () => setInspectorTab(id);
      seg.append(b);
    }
    hero.append(head, seg);

    const body = el('div', 'uc-sheet-body');

    if (state.inspectorTab === 'summary') {
      const actions = el('div', 'uc-sheet-actions');
      const probeBtn = el('button', 'uc-btn uc-btn-primary', 'Probar conexión');
      probeBtn.type = 'button';
      probeBtn.onclick = async () => {
        try {
          const res = await api('POST', 'connections/test', { capability_id: cap.capability_id });
          state.lastProbe = remember(res);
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
      actions.append(probeBtn, authBtn);
      body.append(actions);

      if (state.lastProbe) {
        const banner = el('div', 'uc-probe-banner');
        const pDot = el('span', 'uc-dot');
        pDot.dataset.state = state.lastProbe.health_status || 'verified';
        const authTxt = state.lastProbe.authenticated_probe ? ' · Auth Vault' : '';
        banner.append(pDot, el('span', null, `${STATE_LABELS[state.lastProbe.health_status] || state.lastProbe.health_status}${state.lastProbe.latency_ms > 0 ? ` · ${state.lastProbe.latency_ms} ms` : ''} · ${state.lastProbe.detail || ''}${authTxt}`));
        body.append(banner);
      }

      // Editable Endpoint
      const epWrap = el('div', 'uc-field');
      epWrap.append(el('label', null, 'Endpoint / URL'));
      const epRow = el('div', 'uc-inline-row');
      const epInput = el('input');
      epInput.value = state.editDraft.endpoint_url;
      epInput.placeholder = 'https://api.ejemplo.com/v1';
      epInput.oninput = () => { state.editDraft.endpoint_url = epInput.value; };
      const epSave = el('button', 'uc-btn', 'Guardar');
      epSave.type = 'button';
      epSave.onclick = () => void runAction('POST', 'connections/update', {
        capability_id: cap.capability_id,
        endpoint_url: state.editDraft.endpoint_url.trim(),
      }, 'Endpoint actualizado');
      epRow.append(epInput, epSave);
      epWrap.append(epRow);
      body.append(epWrap);

      const specWrap = el('div');
      specWrap.append(el('h5', 'uc-section-title', 'Detalles técnicos'));
      const list = el('div', 'uc-inset-list');
      const inM = Array.isArray(cap.input_modalities) ? cap.input_modalities.join(', ') : 'text';
      const outM = Array.isArray(cap.output_modalities) ? cap.output_modalities.join(', ') : 'text';
      for (const [k, v] of [
        ['Modalidades', `${inM} → ${outM}`],
        ['Protocolo', formatTransport(cap.transport)],
        ['Autenticación', cap.auth_mode || 'none'],
        ['Verificación', cap.verification_criteria || 'contract'],
        ['Esquema', cap.schema_sha256 ? String(cap.schema_sha256).slice(0, 12) : 'n/a'],
      ]) {
        const r = el('div', 'uc-inset-row');
        r.append(el('span', 'uc-inset-k', k), el('span', 'uc-inset-v', v));
        list.append(r);
      }
      specWrap.append(list);
      body.append(specWrap);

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
      body.append(danger);
    } else if (state.inspectorTab === 'credentials') {
      const hasCred = Boolean(compat.has_credential);
      const vCard = el('div', 'uc-vault-card');
      vCard.dataset.ok = String(hasCred);
      const vCopy = el('div', 'uc-hub-hero-copy');
      vCopy.append(
        el('h5', 'uc-discovery-name', hasCred ? 'Protegida en DPAPI Vault' : 'Sin credencial guardada'),
        el('p', 'uc-discovery-meta', hasCred ? (compat.google_linked ? 'Vinculada a tu cuenta de Google OAuth' : 'Cifrada con DPAPI · nunca expuesta al navegador') : 'Guarda una clave API o vincula tu cuenta de Google')
      );
      vCard.append(svgIcon('lock', true), vCopy);
      body.append(vCard);

      const keyField = el('div', 'uc-field');
      const keyInput = el('input');
      keyInput.type = 'password';
      keyInput.autocomplete = 'off';
      keyInput.placeholder = 'sk-... o Bearer token';
      keyInput.value = state.credDraft;
      keyInput.oninput = () => { state.credDraft = keyInput.value; };
      keyField.append(el('label', null, 'Nueva API Key / Token'), keyInput);
      body.append(keyField);

      const credActs = el('div', 'uc-sheet-actions');
      const saveCred = el('button', 'uc-btn uc-btn-primary', 'Guardar en Vault y probar');
      saveCred.type = 'button';
      saveCred.onclick = async () => {
        const key = state.credDraft.trim();
        state.credDraft = '';
        if (!key) { showToast('Introduce una credencial'); return; }
        try {
          const res = await api('POST', 'connections/credentials', { capability_id: cap.capability_id, action: 'save', api_key: key, auto_test: true });
          state.lastProbe = remember(res.probe || null);
          await refresh();
          showToast(res.probe && res.probe.detail ? `Guardada · ${res.probe.detail}` : 'Guardada en DPAPI Vault');
        } catch (err) {
          showToast(err.message || 'No se pudo guardar');
        }
      };
      credActs.append(saveCred);

      const linkGoogle = el('button', 'uc-btn uc-btn-google');
      linkGoogle.type = 'button';
      linkGoogle.append(googleG(), el('span', null, 'Usar Google Auth'));
      linkGoogle.onclick = async () => {
        if (!state.googleStatus.connected) {
          openGoogleMcpModal('google');
          return;
        }
        await runAction('POST', 'connections/credentials', { capability_id: cap.capability_id, action: 'use_google', auto_test: true }, 'Vinculada a Google Auth');
      };
      credActs.append(linkGoogle);

      if (hasCred) {
        const revBtn = el('button', 'uc-btn uc-btn-danger', 'Revocar clave');
        revBtn.type = 'button';
        revBtn.onclick = () => void runAction('POST', 'connections/credentials', { capability_id: cap.capability_id, action: 'revoke' }, 'Credencial revocada');
        credActs.append(revBtn);
      }
      body.append(credActs);
    } else {
      const nameField = el('div', 'uc-field');
      const nInput = el('input');
      nInput.value = state.editDraft.title;
      nInput.setAttribute('aria-label', 'Nombre visible');
      nInput.oninput = () => {
        state.editDraft.title = nInput.value;
        titleEl.textContent = nInput.value || cap.title;
      };
      nameField.append(el('label', null, 'Nombre'), nInput);

      const studio = renderIconStudio(
        state.editDraft,
        (nextId, silent) => { state.editDraft.icon_id = nextId; if (!silent) render(); },
        (nextCol) => { state.editDraft.icon_color = nextCol; render(); }
      );

      const saveBtn = el('button', 'uc-btn uc-btn-primary', 'Guardar cambios');
      saveBtn.type = 'button';
      saveBtn.onclick = () => void runAction('POST', 'connections/update', {
        capability_id: cap.capability_id,
        title: state.editDraft.title.trim() || cap.title,
        icon_id: state.editDraft.icon_id,
        icon_color: state.editDraft.icon_color,
      }, 'Apariencia guardada');

      body.append(nameField, studio, saveBtn);
    }

    sheet.append(hero, body);
    backdrop.append(sheet);
    return backdrop;
  }

  function renderGoogleMcpModal() {
    if (!state.hubModalOpen) return null;
    const backdrop = el('div', 'uc-modal-backdrop');
    backdrop.onclick = (e) => { if (e.target === backdrop) closeGoogleMcpModal(); };

    const modal = el('div', 'uc-hub-modal');
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', 'Google Auth y MCP Rápido');

    const head = el('div', 'uc-modal-head');
    head.append(el('h4', 'uc-sheet-title', 'Acceso rápido'));
    const closeBtn = el('button', 'uc-btn uc-btn-ghost uc-btn-icon');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Cerrar');
    closeBtn.append(svgIcon('close', true));
    closeBtn.onclick = closeGoogleMcpModal;
    head.append(closeBtn);

    const seg = el('div', 'uc-segmented uc-segmented-full');
    for (const [id, label] of [['google', 'Google Auth'], ['mcp', 'MCP Rápido']]) {
      const b = el('button', 'uc-seg-btn', label);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(state.hubTab === id));
      b.onclick = () => { state.hubTab = id; render(); };
      seg.append(b);
    }
    modal.append(head, seg);

    if (state.hubTab === 'google') {
      const gs = state.googleStatus || {};
      const hero = el('div', 'uc-hub-hero');
      const gSq = el('div', 'uc-google-squircle');
      gSq.append(googleG());
      const hCopy = el('div', 'uc-hub-hero-copy');
      hCopy.append(
        el('h5', 'uc-hub-hero-title', gs.connected ? `Conectado · ${gs.email || 'Google'}` : 'Conecta tu cuenta de Google'),
        el('p', 'uc-hub-hero-sub', gs.connected ? 'Sesión OAuth 2.0 PKCE protegida en DPAPI Vault · lista para MCP' : 'Un solo inicio de sesión habilita Gmail, Drive, Calendar y acceso rápido a MCP.')
      );
      hero.append(gSq, hCopy);
      modal.append(hero);

      // Unlocked capabilities chips
      const unlockWrap = el('div');
      unlockWrap.append(el('p', 'uc-section-title', 'Capacidades que se habilitan'));
      const uRow = el('div', 'uc-unlocked-pills');
      for (const lbl of ['Gmail', 'Google Drive', 'Calendar', 'Docs & Sheets', 'Gemini AI', 'Puente MCP Auth']) {
        uRow.append(el('span', 'uc-unlock-pill', lbl));
      }
      unlockWrap.append(uRow);
      modal.append(unlockWrap);

      // 3 Scope presets
      const scWrap = el('div');
      scWrap.append(el('p', 'uc-section-title', 'Alcance de autorización'));
      const pGrid = el('div', 'uc-preset-grid-3');
      for (const p of GOOGLE_PRESETS) {
        const b = el('button', 'uc-scope-card');
        b.type = 'button';
        b.setAttribute('aria-pressed', String(state.googleDraft.preset === p.id));
        b.append(el('span', 'uc-scope-title', p.title), el('span', 'uc-scope-desc', p.desc));
        b.onclick = () => { state.googleDraft.preset = p.id; render(); };
        pGrid.append(b);
      }
      scWrap.append(pGrid);
      modal.append(scWrap);

      // Optional Desktop Client ID (saved encrypted to Vault)
      if (!gs.connected) {
        const cidGrid = el('div', 'uc-form-grid');
        const cidField = el('div', 'uc-field');
        const cidInput = el('input');
        cidInput.placeholder = gs.client_id_configured ? 'Client ID ya configurado en Vault' : 'xxxx.apps.googleusercontent.com';
        cidInput.value = state.googleDraft.client_id;
        cidInput.oninput = () => { state.googleDraft.client_id = cidInput.value; };
        cidField.append(el('label', null, 'Google OAuth Desktop Client ID'), cidInput);

        const csecField = el('div', 'uc-field');
        const csecInput = el('input');
        csecInput.type = 'password';
        csecInput.autocomplete = 'off';
        csecInput.placeholder = 'Opcional · Solo se guarda en DPAPI Vault';
        csecInput.value = state.googleDraft.client_secret;
        csecInput.oninput = () => { state.googleDraft.client_secret = csecInput.value; };
        csecField.append(el('label', null, 'Client Secret (opcional)'), csecInput);
        cidGrid.append(cidField, csecField);
        modal.append(cidGrid);
      }

      const foot = el('div', 'uc-modal-foot');
      if (gs.connected) {
        const revBtn = el('button', 'uc-btn uc-btn-danger', 'Desconectar Google');
        revBtn.type = 'button';
        revBtn.onclick = async () => {
          await runAction('POST', 'google/disconnect', {}, 'Cuenta de Google desconectada');
          await refreshGoogleAndMcp();
        };
        const goMcp = el('button', 'uc-btn uc-btn-primary', 'Abrir MCP con Google →');
        goMcp.type = 'button';
        goMcp.onclick = () => { state.hubTab = 'mcp'; render(); };
        foot.append(revBtn, goMcp);
      } else {
        const cancelBtn = el('button', 'uc-btn', 'Cancelar');
        cancelBtn.type = 'button';
        cancelBtn.onclick = closeGoogleMcpModal;
        const startBtn = el('button', 'uc-btn uc-btn-primary');
        startBtn.type = 'button';
        startBtn.textContent = 'Continuar con Google';
        startBtn.onclick = async () => {
          const payload = {
            preset: state.googleDraft.preset,
            open_browser: true,
          };
          if (state.googleDraft.client_id.trim()) payload.client_id = state.googleDraft.client_id.trim();
          if (state.googleDraft.client_secret.trim()) payload.client_secret = state.googleDraft.client_secret.trim();
          state.googleDraft.client_secret = '';
          try {
            const res = await api('POST', 'google/start', payload);
            await refreshGoogleAndMcp();
            showToast(res && res.started ? 'Autorización abierta en tu navegador' : 'Flujo Google iniciado');
          } catch (err) {
            showToast(err.message || 'Configura un Google OAuth Client ID primero');
          }
        };
        foot.append(cancelBtn, startBtn);
      }
      modal.append(foot);
    } else {
      const mo = state.mcpOverview || { connections: [], templates: [] };
      const d = state.mcpDraft;

      // Templates row
      const tWrap = el('div');
      tWrap.append(el('p', 'uc-section-title', 'Plantillas MCP rápidas'));
      const tRow = el('div', 'uc-presets-row');
      for (const tpl of (mo.templates || [])) {
        const chip = el('button', 'uc-preset-chip');
        chip.type = 'button';
        chip.append(squircle(tpl.icon_id || 'bolt', tpl.icon_color || 'indigo', 'uc-squircle-xs'), el('span', null, tpl.title));
        chip.onclick = () => {
          d.name = tpl.title;
          d.transport = tpl.transport || 'streamable_http';
          d.url = tpl.url || '';
          d.command = tpl.command || '';
          d.use_google_auth = Boolean(tpl.use_google_auth);
          render();
        };
        tRow.append(chip);
      }
      tWrap.append(tRow);
      modal.append(tWrap);

      // Quick connect form
      const form = el('div', 'uc-form-grid');
      const nf = el('div', 'uc-field');
      const ni = el('input');
      ni.placeholder = 'Ej. Google Workspace MCP';
      ni.value = d.name;
      ni.oninput = () => { d.name = ni.value; };
      nf.append(el('label', null, 'Nombre del servidor'), ni);

      const tf = el('div', 'uc-field');
      const ts = el('select');
      for (const [val, lbl] of [['streamable_http', 'Streamable HTTP (remoto/local)'], ['stdio', 'Ejecutable local (.exe)']]) {
        const o = el('option', null, lbl);
        o.value = val;
        o.selected = d.transport === val;
        ts.append(o);
      }
      ts.onchange = () => { d.transport = ts.value; render(); };
      tf.append(el('label', null, 'Transporte'), ts);
      form.append(nf, tf);
      modal.append(form);

      // His Google session goes only to the address it was ticked for.
      let gCb = null;
      const epf = el('div', 'uc-field');
      const epi = el('input');
      epi.placeholder = d.transport === 'stdio' ? 'C:\\ruta\\servidor-mcp.exe' : 'https://mcp.ejemplo.com/mcp o http://127.0.0.1:27123/mcp';
      epi.value = d.transport === 'stdio' ? d.command : d.url;
      epi.oninput = () => { if (d.transport === 'stdio') d.command = epi.value; else { d.url = epi.value; if (d.use_google_auth) { d.use_google_auth = false; if (gCb) gCb.checked = false; } } };
      epf.append(el('label', null, d.transport === 'stdio' ? 'Ruta ejecutable .exe' : 'URL del servidor MCP'), epi);
      modal.append(epf);

      if (d.transport === 'streamable_http') {
        const gRow = el('label', 'uc-check-row');
        gCb = el('input');
        gCb.type = 'checkbox';
        gCb.checked = d.use_google_auth;
        gCb.onchange = () => { d.use_google_auth = gCb.checked; render(); };
        gRow.append(gCb, el('span', null, 'Entregar mi sesión de Google a este servidor'));
        modal.append(gRow);

        if (!d.use_google_auth) {
          const tkf = el('div', 'uc-field');
          const tki = el('input');
          tki.type = 'password';
          tki.autocomplete = 'off';
          tki.placeholder = 'Bearer token opcional';
          tki.value = d.token;
          tki.oninput = () => { d.token = tki.value; };
          tkf.append(el('label', null, 'Token MCP (opcional)'), tki);
          modal.append(tkf);
        }
      }

      const connectBtn = el('button', 'uc-btn uc-btn-primary', 'Conectar y descubrir herramientas');
      connectBtn.type = 'button';
      connectBtn.onclick = async () => {
        const payload = {
          name: d.name.trim(),
          transport: d.transport,
          url: d.url.trim(),
          command: d.command.trim(),
          use_google_auth: Boolean(d.use_google_auth),
        };
        if (d.token) payload.token = d.token;
        d.token = '';
        try {
          const res = await api('POST', 'mcp/quick-connect', payload);
          await refreshGoogleAndMcp();
          await refresh();
          showToast(res.probe_error ? `Guardado (${res.probe_error})` : `MCP conectado · ${res.tools_discovered || 0} herramientas`);
        } catch (err) {
          showToast(err.message || 'No se pudo conectar el servidor MCP');
        }
      };
      modal.append(connectBtn);

      // Connected MCP servers with live tool switches
      const conns = mo.connections || [];
      if (conns.length) {
        const sWrap = el('div');
        sWrap.style.display = 'grid';
        sWrap.style.gap = '8px';
        sWrap.append(el('p', 'uc-section-title', `Servidores MCP conectados (${conns.length})`));
        for (const conn of conns) {
          const sc = el('div', 'uc-mcp-server-card');
          const sh = el('div', 'uc-mcp-server-head');
          const scCopy = el('div', 'uc-hub-hero-copy');
          scCopy.append(el('div', 'uc-discovery-name', conn.name), el('div', 'uc-discovery-meta', `${conn.status} · ${(conn.tools || []).length} herramientas · ${conn.endpoint || ''}`));
          const dc = el('button', 'uc-btn uc-btn-danger uc-btn-xs', 'Desconectar');
          dc.type = 'button';
          dc.onclick = async () => {
            await runAction('POST', 'mcp/disconnect', { id: conn.id }, `${conn.name} desconectado`);
            await refreshGoogleAndMcp();
          };
          sh.append(scCopy, dc);
          sc.append(sh);
          for (const tool of (conn.tools || []).slice(0, 6)) {
            const tr = el('div', 'uc-mcp-tool-row');
            tr.append(el('span', 'uc-mcp-tool-name', tool.name));
            const sw = el('button', 'uc-switch');
            sw.type = 'button';
            sw.setAttribute('role', 'switch');
            sw.setAttribute('aria-checked', String(Boolean(tool.enabled)));
            sw.onclick = async () => {
              await runAction('POST', 'mcp/tool-toggle', { tool_id: tool.id, enabled: !tool.enabled, read_only: Boolean(tool.read_only !== false) }, `${tool.name} ${!tool.enabled ? 'activada' : 'pausada'}`);
              await refreshGoogleAndMcp();
            };
            tr.append(sw);
            sc.append(tr);
          }
          sWrap.append(sc);
        }
        modal.append(sWrap);
      }
    }

    backdrop.append(modal);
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

    const head = el('div', 'uc-modal-head');
    head.append(el('h4', 'uc-sheet-title', 'Nueva conexión'));
    const closeBtn = el('button', 'uc-btn uc-btn-ghost uc-btn-icon');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Cerrar modal');
    closeBtn.append(svgIcon('close', true));
    closeBtn.onclick = closeCreateModal;
    head.append(closeBtn);

    const stage = el('div', 'uc-live-stage');
    stage.append(el('span', 'uc-section-title', 'Vista previa en vivo'));
    const liveCard = el('div', 'uc-live-stage-card');
    const liveSq = squircle(d.icon_id, d.icon_color, '');
    const liveCopy = el('div', 'uc-card-copy');
    const liveTitle = el('h4', 'uc-card-title', d.name.trim() || 'Tu nueva conexión');
    const liveSub = el('p', 'uc-card-sub', CATEGORY_TAGLINE[d.category] || CATEGORY_TAGLINE.custom);
    liveCopy.append(liveTitle, liveSub);
    liveCard.append(liveSq, liveCopy, el('span', 'uc-proto-tag', formatTransport(d.flow === 'url' ? 'openai_compat' : d.flow)));
    stage.append(liveCard);

    const presetWrap = el('div');
    presetWrap.append(el('p', 'uc-section-title', 'Presets rápidos'));
    const pRow = el('div', 'uc-presets-row');
    for (const p of QUICK_PRESETS) {
      const chip = el('button', 'uc-preset-chip');
      chip.type = 'button';
      chip.append(squircle(p.icon, p.color, 'uc-squircle-xs'), el('span', null, p.name));
      chip.onclick = () => {
        d.name = p.name;
        d.category = p.category;
        d.flow = p.flow;
        d.endpoint = p.endpoint;
        d.icon_id = p.icon;
        d.icon_color = p.color;
        state.iconMode = 'brands';
        render();
      };
      pRow.append(chip);
    }
    presetWrap.append(pRow);

    const studio = renderIconStudio(
      d,
      (nextId, silent) => {
        d.icon_id = nextId;
        if (silent) {
          const g = liveSq.querySelector('.uc-mono-glyph');
          if (g) g.textContent = nextId.slice(5).trim().slice(0, 2).toUpperCase() || 'AX';
        } else {
          render();
        }
      },
      (nextCol) => { d.icon_color = nextCol; render(); }
    );

    const formGrid = el('div', 'uc-form-grid');
    const nameField = el('div', 'uc-field');
    const nameInput = el('input');
    nameInput.placeholder = 'Ej. Mi LM Studio';
    nameInput.value = d.name;
    nameInput.oninput = () => { d.name = nameInput.value; liveTitle.textContent = nameInput.value.trim() || 'Tu nueva conexión'; };
    nameField.append(el('label', null, 'Nombre'), nameInput);

    const catField = el('div', 'uc-field');
    const catSel = el('select');
    for (const c of CATEGORIES.slice(1)) {
      const o = el('option', null, c.label);
      o.value = c.id;
      o.selected = d.category === c.id;
      catSel.append(o);
    }
    catSel.onchange = () => { d.category = catSel.value; liveSub.textContent = CATEGORY_TAGLINE[d.category] || CATEGORY_TAGLINE.custom; };
    catField.append(el('label', null, 'Categoría'), catSel);

    const flowField = el('div', 'uc-field');
    const flowSel = el('select');
    for (const f of FLOW_OPTIONS) {
      const o = el('option', null, f.label);
      o.value = f.id;
      o.selected = d.flow === f.id;
      flowSel.append(o);
    }
    flowSel.onchange = () => { d.flow = flowSel.value; render(); };
    flowField.append(el('label', null, 'Protocolo'), flowSel);

    const tokenField = el('div', 'uc-field');
    const tokenInput = el('input');
    tokenInput.type = 'password';
    tokenInput.placeholder = 'Opcional · Cifrado en DPAPI Vault';
    tokenInput.autocomplete = 'off';
    tokenInput.value = d.token;
    tokenInput.oninput = () => { d.token = tokenInput.value; };
    tokenField.append(el('label', null, 'Credencial / API Key'), tokenInput);
    formGrid.append(nameField, catField, flowField, tokenField);

    const epField = el('div', 'uc-field');
    const epInput = el('input');
    epInput.placeholder = d.flow === 'obsidian' ? 'Ruta local del vault (Ej. C:\\Vaults\\Notas)' : 'https://api.ejemplo.com/v1 o http://127.0.0.1:1234/v1';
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

    modal.append(head, stage, presetWrap, studio, formGrid, epField, checkRow, foot);
    backdrop.append(modal);
    return backdrop;
  }

  async function submitCreate() {
    const d = state.createDraft;
    const name = d.name.trim();
    if (!name) { showToast('Escribe un nombre para la conexión'); return; }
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
      ? 'Activas'
      : state.quickView === 'attention'
        ? 'Atención'
        : (state.category === 'all' ? 'Conexiones' : catObj.label);
    const filtered = filteredCapabilities();

    const head = el('header', 'uc-main-head');
    const left = el('div', 'uc-head-left');
    left.append(
      el('h3', 'uc-title', heading),
      el('p', 'uc-subtitle', `${filtered.length} ${filtered.length === 1 ? 'integración' : 'integraciones'}`)
    );

    const actions = el('div', 'uc-head-actions');
    const seg = el('div', 'uc-segmented');
    for (const [qid, label] of [['all', 'Todas'], ['active', 'Activas'], ['attention', 'Atención']]) {
      const b = el('button', 'uc-seg-btn', label);
      b.type = 'button';
      b.setAttribute('aria-pressed', String(state.quickView === qid));
      b.onclick = () => { state.quickView = qid; render(); };
      seg.append(b);
    }

    const viewToggle = el('div', 'uc-view-toggle');
    for (const [vm, ic, lbl] of [['grid', 'all', 'Vista cuadrícula'], ['list', 'list', 'Vista lista']]) {
      const vb = el('button', 'uc-view-btn');
      vb.type = 'button';
      vb.setAttribute('aria-label', lbl);
      vb.setAttribute('aria-pressed', String(state.viewMode === vm));
      vb.append(svgIcon(ic, true));
      vb.onclick = () => setViewMode(vm);
      viewToggle.append(vb);
    }

    const refBtn = el('button', 'uc-btn uc-btn-icon');
    refBtn.type = 'button';
    refBtn.title = 'Actualizar';
    refBtn.setAttribute('aria-label', 'Actualizar conexiones');
    refBtn.append(svgIcon('refresh', true));
    refBtn.onclick = () => void refresh();

    const newBtn = el('button', 'uc-btn uc-btn-primary');
    newBtn.type = 'button';
    newBtn.append(svgIcon('plus', true), el('span', null, 'Nueva conexión'));
    newBtn.onclick = openCreateModal;

    const modeBtn = el('button', 'uc-btn uc-btn-icon');
    modeBtn.type = 'button';
    modeBtn.title = state.studioOpen ? 'Cerrar' : 'Pantalla completa';
    modeBtn.setAttribute('aria-label', state.studioOpen ? 'Cerrar Centro Universal' : 'Abrir en pantalla completa');
    modeBtn.append(svgIcon(state.studioOpen ? 'close' : 'expand', true));
    modeBtn.onclick = () => { if (state.studioOpen) closeStudio(); else openStudio(); };

    actions.append(seg, viewToggle, refBtn, newBtn, modeBtn);
    head.append(left, actions);

    main.append(head, renderSpotlight());
    const tray = renderDiscoveryTray();
    if (tray) main.append(tray);

    if (!filtered.length) {
      const emptyGrid = el('div', 'uc-grid');
      emptyGrid.append(el('div', 'uc-empty', 'No hay conexiones que coincidan con este filtro. Pulsa «Nueva conexión» o «Detectar local».'));
      main.append(emptyGrid);
    } else if (state.viewMode === 'list') {
      const list = el('div', 'uc-list');
      for (const cap of filtered.slice(0, 60)) list.append(renderListRow(cap));
      main.append(list);
    } else {
      const grid = el('div', 'uc-grid');
      for (const cap of filtered.slice(0, 60)) grid.append(renderCard(cap));
      main.append(grid);
    }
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
    const hub = renderGoogleMcpModal();
    if (hub) root.append(hub);
    const modal = renderCreateModal();
    if (modal) root.append(modal);
    if (state.toast) {
      const toast = el('div', 'uc-toast');
      toast.setAttribute('role', 'status');
      toast.append(el('span', 'uc-toast-dot'), el('span', null, state.toast));
      root.append(toast);
    }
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
      const [ov, caps] = await Promise.all([
        api('GET', 'overview'),
        api('GET', 'capabilities'),
      ]);
      state.overview = ov || null;
      if (ov && ov.google_oauth) state.googleStatus = ov.google_oauth;
      state.capabilities = (caps && caps.capabilities) || [];
      state.statusText = `${state.capabilities.length} capacidades sincronizadas`;
      const mRes = await api('GET', 'mcp/overview').catch(() => null);
      if (mRes && typeof mRes === 'object') state.mcpOverview = mRes;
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
      description: 'Conecta modelos, voz, creatividad, 3D/CAD, Obsidian, Google Auth, MCP, OpenAPI y agentes A2A.',
      availability: 'ECOSISTEMA UNIVERSAL',
    });
  }

  render();
  A.universalConnections = {
    categories: CATEGORIES,
    profiles: PROFILES,
    states: STATE_LABELS,
    icons: ICON_IDS,
    brandIcons: BRAND_ICON_IDS,
    colors: COLORS,
    open: openStudio,
    close: closeStudio,
    openCreateModal,
    closeCreateModal,
    openGoogleMcpModal,
    closeGoogleMcpModal,
    discoverLocal,
    refresh,
    render,
    setViewMode,
    setCategory(id) { state.category = id; state.quickView = 'all'; render(); },
    setProfile(id) { state.profile = id; render(); },
    setSearch(q) { state.searchQuery = String(q || ''); render(); },
    setStateFilter(st) { state.stateFilter = String(st || 'all'); render(); },
    toggleInspector: selectInspector,
    setInspectorTab,
    setFlow(flow) { state.flow = String(flow || 'preset'); if (state.createDraft) state.createDraft.flow = state.flow; render(); },
  };
})(window.Axx);
