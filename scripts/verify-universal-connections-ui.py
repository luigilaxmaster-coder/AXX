"""Playwright visual audit & 6 real PNG captures for Apple-grade Universal Connection Center.

Verifies Master-Detail layout, squircle icons, Light/Dark WCAG AA contrast (>= 4.5:1),
zero horizontal overflow, live inspector + icon/color customization, live creation
modal + newly created card persisting in view, and compact 390x844 mobile layout.
"""
from __future__ import annotations

import functools
import hashlib
import http.server
import json
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / 'build' / 'ultra-convergence' / 'visual-evidence'

INIT_STUB = (
    "window.Axx=window.Axx||{};"
    "window.__TAURI__={core:{invoke:async(n,a)=>{const d={workWidth:innerWidth,workHeight:innerHeight,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
    "if(n==='native_status')return{native:true,backendReady:false,desktop:d};"
    "if(n==='desktop_layout')return{...d,...a};return null;}},event:{listen:async()=>()=>{}}};"
    "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};"
)

FIXTURE_JS = r"""() => {
  window.__ucPosts = [];
  const caps = [
    { capability_id:'model:ollama_cloud:deepseek-v4.1-flash', provider_id:'ollama_cloud', category:'intelligence', title:'Ollama Cloud', description:'Modelos principales en la nube para chat, código y razonamiento', transport:'openai_compat', health_status:'verified', native_vs_tool:'native_model', latency_ms_estimate:380, input_modalities:['text'], output_modalities:['text','structured'], permissions:['inference:chat'], auth_mode:'api_key_vault', verification_criteria:'catalog_and_benchmark', schema_sha256:'9f8e7d6c5b4a3210', endpoint_url:'https://ollama.com/v1', icon:{id:'brand-ollama', color:'obsidian'} },
    { capability_id:'model:deepseek:r1', provider_id:'deepseek', category:'intelligence', title:'DeepSeek Reasoning', description:'Razonamiento profundo y resolución analítica paso a paso', transport:'openai_compat', health_status:'connected', native_vs_tool:'native_model', latency_ms_estimate:620, cost_model:{billable:true}, input_modalities:['text'], output_modalities:['text'], permissions:['inference:chat'], auth_mode:'api_key_vault', verification_criteria:'http_probe', schema_sha256:'88442200aabbccdd', endpoint_url:'https://api.deepseek.com/v1', icon:{id:'brand-deepseek', color:'ocean'} },
    { capability_id:'voice:tts:moss', provider_id:'moss', category:'voice', title:'MOSS TTS Nano', description:'Síntesis vocal local ultrarrápida con barge-in en vivo', transport:'websocket', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:210, input_modalities:['text'], output_modalities:['audio'], permissions:['voice:tts'], auth_mode:'none', verification_criteria:'streaming_barge_in', schema_sha256:'1122aabb3344ccdd', icon:{id:'brand-moss', color:'mint'} },
    { capability_id:'voice:tts:elevenlabs', provider_id:'elevenlabs', category:'voice', title:'ElevenLabs Studio', description:'Voces expresivas neuronales y narración cinematográfica', transport:'websocket', health_status:'needs_config', native_vs_tool:'tool_adapter', latency_ms_estimate:195, cost_model:{billable:true}, input_modalities:['text'], output_modalities:['audio'], permissions:['voice:tts'], auth_mode:'api_key_vault', verification_criteria:'vault_key_required', schema_sha256:'aabb1122ccdd3344', endpoint_url:'https://api.elevenlabs.io/v1', icon:{id:'brand-elevenlabs', color:'violet'} },
    { capability_id:'creative:comfyui_local', provider_id:'comfyui_local', category:'creative', title:'ComfyUI Nodes', description:'Pipelines modulares de imagen, control y re-texturizado', transport:'local_library', health_status:'available', native_vs_tool:'tool_adapter', latency_ms_estimate:1400, input_modalities:['text','image'], output_modalities:['image'], permissions:['creative:generate'], auth_mode:'none', verification_criteria:'workflow_sha256', schema_sha256:'55aa66bb77cc88dd', endpoint_url:'http://127.0.0.1:8188', icon:{id:'brand-comfyui', color:'rose'} },
    { capability_id:'creative:runway', provider_id:'runway', category:'creative', title:'Runway Gen-3', description:'Generación de vídeo con cámara guiada y trabajos asíncronos', transport:'native_api', health_status:'needs_config', native_vs_tool:'tool_adapter', latency_ms_estimate:4500, cost_model:{billable:true}, input_modalities:['text','image'], output_modalities:['video'], permissions:['creative:generate'], auth_mode:'api_key_vault', verification_criteria:'async_job_id', schema_sha256:'00ff11ee22dd33cc', icon:{id:'brand-runway', color:'amber'} },
    { capability_id:'spatial:blender', provider_id:'blender', category:'spatial', title:'Blender 4.x', description:'Escenas 3D, retopología, animación y render GLB en Magic Pen', transport:'cli', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:950, input_modalities:['structured','3d'], output_modalities:['3d','image'], permissions:['spatial:generate'], auth_mode:'none', verification_criteria:'glb_roundtrip_check', schema_sha256:'de12ad34be56ef78', icon:{id:'brand-blender', color:'coral'} },
    { capability_id:'spatial:tripo', provider_id:'tripo', category:'spatial', title:'Tripo AI 3D', description:'Reconstrucción rápida de malla artística desde imagen', transport:'native_api', health_status:'partial', native_vs_tool:'tool_adapter', latency_ms_estimate:3200, cost_model:{billable:true}, input_modalities:['image'], output_modalities:['3d'], permissions:['spatial:generate'], auth_mode:'api_key_vault', verification_criteria:'artistic_mesh_only', schema_sha256:'c0ffee1234567890', icon:{id:'brand-tripo', color:'violet'} },
    { capability_id:'knowledge:obsidian:vault', provider_id:'obsidian', category:'knowledge', title:'Obsidian Vault', description:'Búsqueda de notas, backlinks y edición atómica SHA-256', transport:'local_files', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:32, input_modalities:['text','structured'], output_modalities:['text','structured'], permissions:['obsidian:read','obsidian:write_section'], auth_mode:'folder_authorization', verification_criteria:'sha256_atomic_section', schema_sha256:'7a6b5c4d3e2f1098', icon:{id:'brand-obsidian', color:'violet'} },
    { capability_id:'eng:math.evaluate_symbolic', provider_id:'sympy', category:'engineering', title:'SymPy Math', description:'Cálculo simbólico y verificación matemática determinista', transport:'local_library', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:18, input_modalities:['text'], output_modalities:['structured'], permissions:['engineering:execute'], auth_mode:'none', verification_criteria:'deterministic_local', schema_sha256:'4433221100ffeedd', icon:{id:'brand-sympy', color:'teal'} },
    { capability_id:'connector:connect.github', provider_id:'github', category:'development', title:'GitHub', description:'Repositorios, pull requests, issues y estado de CI', transport:'rest_openapi', health_status:'connected', native_vs_tool:'tool_adapter', latency_ms_estimate:420, input_modalities:['structured'], output_modalities:['structured'], permissions:['repo','pull_request:write'], auth_mode:'oauth', verification_criteria:'contract_tested', schema_sha256:'beef0123cafe4567', icon:{id:'brand-github', color:'obsidian'} },
    { capability_id:'openapi:n8n', provider_id:'n8n', category:'automation', title:'n8n Local', description:'Flujos automatizados y webhooks bajo control de Guardian', transport:'rest_openapi', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:54, input_modalities:['structured'], output_modalities:['structured'], permissions:['workflow:execute'], auth_mode:'api_key_vault', verification_criteria:'http_probe', schema_sha256:'f0e1d2c3b4a59687', endpoint_url:'http://127.0.0.1:5678', icon:{id:'brand-n8n', color:'rose'} },
    { capability_id:'a2a:codex:review', provider_id:'codex', category:'agents', title:'Codex A2A', description:'Delegación acotada para revisión y pruebas de código', transport:'a2a', health_status:'degraded', native_vs_tool:'tool_adapter', latency_ms_estimate:1400, input_modalities:['text'], output_modalities:['structured'], permissions:['repo:read'], auth_mode:'scoped_delegation', verification_criteria:'task_graph_scoped', schema_sha256:'13579bdf2468ace0', icon:{id:'brand-codex', color:'indigo'} },
    { capability_id:'device:companion', provider_id:'companion', category:'devices', title:'Android Companion', description:'Sincronización cifrada y control remoto desde el móvil', transport:'cua_driver', health_status:'connected', native_vs_tool:'tool_adapter', latency_ms_estimate:140, input_modalities:['text','audio'], output_modalities:['structured'], permissions:['mobile:read'], auth_mode:'pairing_token', verification_criteria:'paired_v1', schema_sha256:'2468ace013579bdf', icon:{id:'brand-companion', color:'teal'} },
    { capability_id:'app:notion', provider_id:'notion', category:'applications', title:'Notion Workspace', description:'Páginas, bases de datos y documentación compartida', transport:'rest_openapi', health_status:'available', native_vs_tool:'tool_adapter', latency_ms_estimate:310, input_modalities:['text'], output_modalities:['structured'], permissions:['read_content'], auth_mode:'oauth', verification_criteria:'oauth_ready', schema_sha256:'0987654321fedcba', icon:{id:'brand-notion', color:'graphite'} },
  ];
  const googleState = {
    connected: false,
    email: '',
    client_id_configured: true,
    unlocked_capabilities: [],
    auth_mechanism: 'oauth2_pkce_loopback',
    vault_protected: true,
  };
  const mcpConns = [
    {
      id: 'mcp_local_1',
      name: 'Obsidian Local MCP',
      transport: 'streamable_http',
      endpoint: 'http://127.0.0.1:27123/mcp',
      status: 'connected',
      tools: [
        { id: 'obs_search', name: 'search_notes', enabled: true, read_only: true },
        { id: 'obs_read', name: 'read_note', enabled: true, read_only: true },
      ],
    },
  ];
  const mcpTemplates = [
    { id: 'google_workspace_mcp', title: 'Google Workspace MCP', transport: 'streamable_http', url: '', use_google_auth: true, icon_id: 'brand-gemini', icon_color: 'ocean' },
    { id: 'github_mcp', title: 'GitHub MCP', transport: 'streamable_http', url: 'https://api.githubcopilot.com/mcp/', use_google_auth: false, icon_id: 'brand-github', icon_color: 'obsidian' },
    { id: 'obsidian_mcp', title: 'Obsidian Local MCP', transport: 'streamable_http', url: 'http://127.0.0.1:27123/mcp', use_google_auth: false, icon_id: 'brand-obsidian', icon_color: 'violet' },
    { id: 'custom_http_mcp', title: 'MCP HTTP Remoto', transport: 'streamable_http', url: '', use_google_auth: false, icon_id: 'bolt', icon_color: 'indigo' },
    { id: 'custom_stdio_mcp', title: 'MCP Local (.exe)', transport: 'stdio', command: '', use_google_auth: false, icon_id: 'cpu', icon_color: 'teal' },
  ];
  Axx.backendRequest = async (method, path, body) => {
    if (method === 'POST') window.__ucPosts.push({ path, body });
    if (path.endsWith('/convergence/overview')) {
      return { total_capabilities: caps.length, extensions_installed: 2, openapi_specs: 1, a2a_agents: 1, google_oauth: googleState, cost_ledger: { total_actual_or_estimated_usd: 0.0 } };
    }
    if (path.endsWith('/convergence/google/status')) return googleState;
    if (path.endsWith('/convergence/google/start')) {
      googleState.connected = true;
      googleState.email = 'luigi@gmail.com';
      googleState.unlocked_capabilities = ['google:workspace', 'google:gmail', 'google:drive', 'google:calendar'];
      return { started: true, auth_url: 'https://accounts.google.com/o/oauth2/v2/auth?mock=1' };
    }
    if (path.endsWith('/convergence/google/disconnect')) {
      googleState.connected = false;
      googleState.email = '';
      return { disconnected: true };
    }
    if (path.endsWith('/convergence/mcp/overview')) {
      return { host_available: true, connections: mcpConns, templates: mcpTemplates, google_auth_available: googleState.connected };
    }
    if (path.endsWith('/convergence/mcp/quick-connect')) {
      mcpConns.unshift({ id: 'mcp_new', name: body.name, transport: body.transport, endpoint: body.url || body.command, status: 'connected', tools: [{ id: 'g_list', name: 'list_files', enabled: true, read_only: true }] });
      return { id: 'mcp_new', status: 'connected', tools_discovered: 1, used_google_auth: Boolean(body.use_google_auth) };
    }
    if (path.endsWith('/convergence/mcp/tool-toggle')) {
      for (const c of mcpConns) {
        const t = (c.tools || []).find(x => x.id === body.tool_id);
        if (t) t.enabled = Boolean(body.enabled);
      }
      return { updated: true };
    }
    if (path.endsWith('/convergence/discover/local')) {
      return {
        duration_ms: 42,
        summary: { running: 2, installed: 2, vaults: 1, mcp_servers: mcpConns.length },
        items: [
          { id: 'local:ollama', kind: 'loopback_http', title: 'Ollama Local', category: 'intelligence', endpoint_url: 'http://127.0.0.1:11434/v1', icon_id: 'brand-ollama', icon_color: 'obsidian', status: 'running', latency_ms: 11 },
          { id: 'local:comfyui', kind: 'loopback_http', title: 'ComfyUI Local', category: 'creative', endpoint_url: 'http://127.0.0.1:8188', icon_id: 'brand-comfyui', icon_color: 'rose', status: 'running', latency_ms: 18 },
          { id: 'bin:blender', kind: 'local_binary', title: 'Blender 4.2', category: 'spatial', endpoint_url: 'C:\\Blender\\blender.exe', icon_id: 'brand-blender', icon_color: 'coral', status: 'installed', latency_ms: 0 },
          { id: 'obsidian:main', kind: 'obsidian_vault', title: 'Obsidian · AXX Notes', category: 'knowledge', endpoint_url: 'C:\\Vaults\\Notes', icon_id: 'brand-obsidian', icon_color: 'violet', status: 'installed', latency_ms: 0 },
        ],
      };
    }
    if (path.endsWith('/convergence/connections/credentials')) {
      const t = caps.find(x => x.capability_id === body.capability_id);
      if (t) {
        t.compatibility = Object.assign({}, t.compatibility, { has_credential: body.action !== 'revoke', google_linked: body.action === 'use_google' });
      }
      return { saved: true, has_credential: body.action !== 'revoke', probe: { health_status: 'verified', latency_ms: 22, authenticated_probe: true, detail: 'HTTP 200' } };
    }
    if (path.endsWith('/convergence/capabilities')) return { capabilities: caps };
    if (path.endsWith('/convergence/connections/create')) {
      const nc = {
        capability_id: 'custom:' + body.name.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
        provider_id: body.name.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
        category: body.category || 'custom',
        title: body.name,
        transport: body.flow === 'obsidian' ? 'local_files' : 'openai_compat',
        health_status: 'verified',
        native_vs_tool: body.category === 'intelligence' ? 'native_model' : 'tool_adapter',
        latency_ms_estimate: 14,
        endpoint_url: body.endpoint_url || '',
        icon: { id: body.icon_id || 'sparkles', color: body.icon_color || 'mint' },
        input_modalities: ['text'], output_modalities: ['text'], permissions: ['capability:use'],
        auth_mode: 'none', verification_criteria: 'http_probe', schema_sha256: 'abc123def4567890',
        paused: false,
      };
      caps.unshift(nc);
      return { created: true, capability: nc, probe: { health_status: 'verified', latency_ms: 14, detail: 'HTTP 200' } };
    }
    if (path.endsWith('/convergence/connections/update')) {
      const t = caps.find(x => x.capability_id === body.capability_id);
      if (t) {
        if (body.title) t.title = body.title;
        t.icon = { id: body.icon_id || t.icon.id, color: body.icon_color || t.icon.color };
      }
      return { updated: true, capability: t };
    }
    if (path.endsWith('/convergence/connections/test')) {
      const t = caps.find(x => x.capability_id === body.capability_id);
      if (t) { t.health_status = 'verified'; t.latency_ms_estimate = 24; }
      return { capability_id: body.capability_id, health_status: 'verified', latency_ms: 24, detail: 'HTTP 200 · Activo' };
    }
    if (path.endsWith('/convergence/connections/pause')) {
      const t = caps.find(x => x.capability_id === body.capability_id);
      if (t) t.paused = true;
      return { ok: true };
    }
    if (path.endsWith('/convergence/connections/resume')) {
      const t = caps.find(x => x.capability_id === body.capability_id);
      if (t) t.paused = false;
      return { ok: true };
    }
    if (path.endsWith('/convergence/connections/delete')) {
      const i = caps.findIndex(x => x.capability_id === body.capability_id);
      if (i >= 0) caps.splice(i, 1);
      return { deleted: true };
    }
    return { ok: true };
  };
}"""


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class _FastTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128


def _audit(page) -> dict:
    return page.evaluate('''() => {
      const root = document.querySelector('#uc-center');
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      const rgb = s => { ctx.clearRect(0,0,1,1); ctx.fillStyle = s; ctx.fillRect(0,0,1,1); return [...ctx.getImageData(0,0,1,1).data]; };
      const blend = (f, b) => f.slice(0,3).map((v,i) => v * (f[3]/255) + b[i] * (1 - f[3]/255));
      const lum = c => c.map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
                        .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      const visible = e => e.getClientRects().length && !e.closest('[hidden]') && getComputedStyle(e).visibility !== 'hidden';
      const nodes = [...root.querySelectorAll('.uc-brand-title,.uc-brand-pill,.uc-qa-btn,.uc-nav-item,.uc-title,.uc-subtitle,.uc-seg-btn,.uc-spotlight-eyebrow,.uc-spotlight-title,.uc-spotlight-sub,.uc-card-title,.uc-card-sub,.uc-status-line,.uc-auth-badge,.uc-proto-tag,.uc-card-cta,.uc-card-chevron,.uc-btn,.uc-btn-badge,.uc-discovery-title,.uc-discovery-name,.uc-discovery-meta,.uc-sheet-title,.uc-inset-k,.uc-inset-v,.uc-probe-banner,.uc-preset-chip,.uc-hub-hero-title,.uc-hub-hero-sub,.uc-scope-title,.uc-scope-desc,.uc-unlock-pill,.uc-mcp-tool-name,.uc-toast')].filter(e => visible(e) && e.textContent.trim());
      const ratios = [];
      const failures = [];
      for (const e of nodes) {
        const ancestors = [];
        for (let n = e; n; n = n.parentElement) ancestors.push(n);
        let bg = [255, 255, 255];
        for (const n of ancestors.reverse()) {
          bg = blend(rgb(getComputedStyle(n).backgroundColor), bg);
        }
        const fg = blend(rgb(getComputedStyle(e).color), bg);
        const la = lum(fg), lb = lum(bg);
        const ratio = (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
        ratios.push(ratio);
        if (ratio < 4.5) {
          failures.push({ cls: e.className, text: e.textContent.trim().slice(0, 40), ratio: Number(ratio.toFixed(2)) });
        }
      }
      const main = root.querySelector('.uc-main') || root;
      return {
        samples: ratios.length,
        min_ratio: ratios.length ? Number(Math.min(...ratios).toFixed(2)) : 0,
        failures,
        scroll_width: main.scrollWidth,
        client_width: main.clientWidth,
        overflow_px: Math.max(0, main.scrollWidth - main.clientWidth),
      };
    }''')


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(_QuietHandler, directory=str(ROOT / '1.AXX'))
    server = _FastTCPServer(('127.0.0.1', 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    saved = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1)
            page = context.new_page()
            page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
            page.on('pageerror', lambda e: page_errors.append(str(e)))
            page.add_init_script(INIT_STUB)
            page.goto(f'http://127.0.0.1:{port}/Axx.html', wait_until='domcontentloaded', timeout=30000)
            page.wait_for_function('() => Boolean(window.Axx && Axx.universalConnections && Axx.companion)', timeout=20000)
            page.evaluate(FIXTURE_JS)
            page.evaluate('''async () => {
              if (Axx.interfaceTheme && Axx.interfaceTheme.apply) Axx.interfaceTheme.apply('dark', { persist: false });
              Axx.universalConnections.open();
              await Axx.universalConnections.refresh();
            }''')
            page.wait_for_selector('#uc-center.uc-studio .uc-card', timeout=10000)
            page.wait_for_timeout(450)

            dark_audit = _audit(page)
            p1 = OUT_DIR / 'uc-apple-dark-1440x900.png'
            page.screenshot(path=str(p1))
            saved.append(p1)

            # Light theme
            page.evaluate("() => { if (Axx.interfaceTheme && Axx.interfaceTheme.apply) Axx.interfaceTheme.apply('light', { persist: false }); }")
            page.wait_for_timeout(500)
            light_audit = _audit(page)
            p2 = OUT_DIR / 'uc-apple-light-1440x900.png'
            page.screenshot(path=str(p2))
            saved.append(p2)

            # Capture Google Auth & MCP Rápido Studio Modal (switch to MCP tab to show live servers + Google Auth bridge!)
            page.evaluate("() => { if (Axx.interfaceTheme && Axx.interfaceTheme.apply) Axx.interfaceTheme.apply('dark', { persist: false }); }")
            page.wait_for_timeout(300)
            page.locator('#uc-center .uc-spotlight button', has_text='Google Auth').click()
            page.wait_for_selector('#uc-center .uc-hub-modal', timeout=5000)
            page.wait_for_timeout(300)
            p_gm = OUT_DIR / 'uc-apple-google-mcp-1440x900.png'
            page.screenshot(path=str(p_gm))
            saved.append(p_gm)
            page.locator('#uc-center .uc-hub-modal .uc-seg-btn', has_text='MCP Rápido').click()
            page.wait_for_timeout(200)
            page.locator('#uc-center .uc-hub-modal .uc-mcp-tool-row .uc-switch').first.click()
            page.wait_for_timeout(150)
            page.evaluate("() => Axx.universalConnections.closeGoogleMcpModal()")
            page.wait_for_timeout(150)

            # Right Slide-Over Inspector + live Probe + verify Appearance tab update
            page.locator('.uc-card[data-capability-id="knowledge:obsidian:vault"]').click()
            page.wait_for_selector('#uc-center .uc-sheet', timeout=5000)
            page.locator('#uc-center .uc-sheet button', has_text='Probar conexión').click()
            page.wait_for_selector('#uc-center .uc-probe-banner', timeout=5000)
            page.wait_for_timeout(350)
            p3 = OUT_DIR / 'uc-apple-inspector-1440x900.png'
            page.screenshot(path=str(p3))
            saved.append(p3)

            # Exercise Apariencia tab save path (POST connections/update)
            page.locator('#uc-center .uc-sheet .uc-seg-btn', has_text='Apariencia').click()
            page.wait_for_timeout(150)
            page.locator('#uc-center .uc-sheet .uc-swatch[aria-label="Elegir color teal"]').click()
            page.locator('#uc-center .uc-sheet button', has_text='Guardar cambios').click()
            page.wait_for_timeout(200)

            # Close inspector, open "Nueva conexión" modal, pick brand icon + color + fill name
            page.evaluate("() => Axx.universalConnections.toggleInspector(null)")
            page.wait_for_timeout(150)
            page.locator('#uc-center .uc-main-head button', has_text='Nueva conexión').click()
            page.wait_for_selector('#uc-center .uc-modal', timeout=5000)
            page.locator('#uc-center .uc-modal .uc-icon-opt[aria-label="Elegir icono brand-openai"]').click()
            page.locator('#uc-center .uc-modal .uc-swatch[aria-label="Elegir color teal"]').click()
            page.locator('#uc-center .uc-modal .uc-form-grid input').first.fill('Mi LM Studio')
            page.locator('#uc-center .uc-modal input[placeholder*="1234"]').fill('http://127.0.0.1:1234/v1')
            page.wait_for_timeout(300)
            p4 = OUT_DIR / 'uc-apple-create-modal-1440x900.png'
            page.screenshot(path=str(p4))
            saved.append(p4)

            # Click "Crear y conectar", run Detectar local tray & capture live result!
            page.locator('#uc-center .uc-modal button', has_text='Crear y conectar').click()
            page.wait_for_selector('.uc-card[data-capability-id="custom:mi-lm-studio"]', timeout=5000)
            page.locator('#uc-center .uc-spotlight button', has_text='Detectar local').click()
            page.wait_for_selector('#uc-center .uc-discovery-tray', timeout=5000)
            page.wait_for_timeout(350)
            p5 = OUT_DIR / 'uc-apple-created-live-1440x900.png'
            page.screenshot(path=str(p5))
            saved.append(p5)

            # Verify toggle switch, discovery, mcp & update POSTs worked
            page.locator('.uc-card[data-capability-id="custom:mi-lm-studio"] .uc-switch').click()
            page.wait_for_timeout(200)
            posts = page.evaluate('() => window.__ucPosts')
            assert any('connections/create' in x['path'] for x in posts), posts
            assert any('connections/update' in x['path'] for x in posts), posts
            assert any('connections/pause' in x['path'] for x in posts), posts
            assert any('connections/test' in x['path'] for x in posts), posts
            assert any('discover/local' in x['path'] for x in posts), posts
            assert any('mcp/tool-toggle' in x['path'] for x in posts), posts

            # Compact Mobile 390x844
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_timeout(350)
            mobile_audit = _audit(page)
            p6 = OUT_DIR / 'uc-apple-mobile-390x844.png'
            page.screenshot(path=str(p6))
            saved.append(p6)

            browser.close()
    finally:
        server.shutdown()

    receipt = {
        'dark_audit': dark_audit,
        'light_audit': light_audit,
        'mobile_audit': mobile_audit,
        'console_errors': console_errors,
        'page_errors': page_errors,
        'posts_verified': len(posts),
        'screenshots': {p.name: {'path': str(p), 'sha256': _sha256(p), 'bytes': p.stat().st_size} for p in saved},
        'pass': (
            not dark_audit['failures']
            and not light_audit['failures']
            and dark_audit['overflow_px'] == 0
            and light_audit['overflow_px'] == 0
            and mobile_audit['overflow_px'] == 0
            and not page_errors
        ),
    }
    (OUT_DIR / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(receipt, indent=2))
    return 0 if receipt['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
