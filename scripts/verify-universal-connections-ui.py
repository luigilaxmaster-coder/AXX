"""Playwright visual audit & screenshot evidence for Universal Connection Center (#uc-center).

Serves 1.AXX/ locally (queue=128), loads real Axx.html with native stub, injects
a representative Convergence API fixture spanning all 12 categories and 8 real states,
verifies interactive flows, audits WCAG AA contrast (>= 4.5:1) & zero horizontal
overflow in BOTH dark and light themes, and saves 4 real PNG screenshots + receipt.json.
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
    { capability_id:'model:ollama_cloud:deepseek-v4.1-flash', provider_id:'ollama_cloud', category:'intelligence', title:'Ollama Cloud · DeepSeek Flash', transport:'openai_compat', health_status:'verified', native_vs_tool:'native_model', latency_ms_estimate:420, input_modalities:['text'], output_modalities:['text','structured'], permissions:['inference:chat'], auth_mode:'api_key_vault', verification_criteria:'catalog_and_benchmark', schema_sha256:'9f8e7d6c5b4a3210' },
    { capability_id:'voice:tts:moss', provider_id:'moss', category:'voice', title:'MOSS TTS Nano (local)', transport:'websocket', health_status:'connected', native_vs_tool:'tool_adapter', latency_ms_estimate:260, input_modalities:['text'], output_modalities:['audio'], permissions:['voice:tts'], auth_mode:'none', verification_criteria:'streaming_barge_in', schema_sha256:'1122aabb3344ccdd' },
    { capability_id:'voice:tts:elevenlabs', provider_id:'elevenlabs', category:'voice', title:'ElevenLabs Voice Studio', transport:'websocket', health_status:'needs_config', native_vs_tool:'tool_adapter', latency_ms_estimate:210, cost_model:{billable:true}, input_modalities:['text'], output_modalities:['audio'], permissions:['voice:tts'], auth_mode:'api_key_vault', verification_criteria:'oauth_or_vault_key', schema_sha256:'aabb1122ccdd3344' },
    { capability_id:'creative:comfyui_local', provider_id:'comfyui_local', category:'creative', title:'ComfyUI Local Nodes', transport:'local_library', health_status:'available', native_vs_tool:'tool_adapter', latency_ms_estimate:1800, input_modalities:['text','image'], output_modalities:['image'], permissions:['creative:generate'], auth_mode:'none', verification_criteria:'workflow_sha256', schema_sha256:'55aa66bb77cc88dd' },
    { capability_id:'creative:runway', provider_id:'runway', category:'creative', title:'Runway Gen-3 Video', transport:'native_api', health_status:'needs_config', native_vs_tool:'tool_adapter', latency_ms_estimate:4500, cost_model:{billable:true}, input_modalities:['text','image'], output_modalities:['video'], permissions:['creative:generate'], auth_mode:'api_key_vault', verification_criteria:'async_job_id', schema_sha256:'00ff11ee22dd33cc' },
    { capability_id:'spatial:blender', provider_id:'blender', category:'spatial', title:'Blender 4.x Engine', transport:'cli', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:950, input_modalities:['structured','3d'], output_modalities:['3d','image'], permissions:['spatial:generate'], auth_mode:'none', verification_criteria:'glb_roundtrip_check', schema_sha256:'de12ad34be56ef78' },
    { capability_id:'spatial:tripo', provider_id:'tripo', category:'spatial', title:'Tripo AI 3D (Artístico)', transport:'native_api', health_status:'partial', native_vs_tool:'tool_adapter', latency_ms_estimate:3200, cost_model:{billable:true}, input_modalities:['image'], output_modalities:['3d'], permissions:['spatial:generate'], auth_mode:'api_key_vault', verification_criteria:'artistic_mesh_only', schema_sha256:'c0ffee1234567890' },
    { capability_id:'knowledge:obsidian:vault', provider_id:'obsidian', category:'knowledge', title:'Obsidian Knowledge Vault', transport:'local_files', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:35, input_modalities:['text','structured'], output_modalities:['text','structured'], permissions:['obsidian:read','obsidian:write_section'], auth_mode:'folder_authorization', verification_criteria:'sha256_atomic_section', schema_sha256:'7a6b5c4d3e2f1098' },
    { capability_id:'eng:math.evaluate_symbolic', provider_id:'sympy', category:'engineering', title:'SymPy Symbolic Math', transport:'local_library', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:18, input_modalities:['text'], output_modalities:['structured'], permissions:['engineering:execute'], auth_mode:'none', verification_criteria:'deterministic_local', schema_sha256:'4433221100ffeedd' },
    { capability_id:'connector:connect.github', provider_id:'github', category:'development', title:'GitHub PR & Repo SDK', transport:'rest_openapi', health_status:'connected', native_vs_tool:'tool_adapter', latency_ms_estimate:620, input_modalities:['structured'], output_modalities:['structured'], permissions:['repo','pull_request:write'], auth_mode:'oauth', verification_criteria:'contract_tested', schema_sha256:'beef0123cafe4567' },
    { capability_id:'openapi:widgets:get', provider_id:'openapi:widgets', category:'automation', title:'OpenAPI · Widgets API', transport:'rest_openapi', health_status:'blocked', native_vs_tool:'tool_adapter', latency_ms_estimate:480, input_modalities:['structured'], output_modalities:['structured'], permissions:['openapi:widgets:get'], auth_mode:'bearer_vault', verification_criteria:'explicit_enable_required', schema_sha256:'f0e1d2c3b4a59687' },
    { capability_id:'a2a:codex:review', provider_id:'a2a:codex', category:'agents', title:'A2A · Codex Code Review', transport:'a2a', health_status:'degraded', native_vs_tool:'tool_adapter', latency_ms_estimate:1400, input_modalities:['text'], output_modalities:['structured'], permissions:['repo:read'], auth_mode:'scoped_delegation', verification_criteria:'task_graph_scoped', schema_sha256:'13579bdf2468ace0' },
    { capability_id:'device:companion', provider_id:'companion', category:'devices', title:'Android Companion', transport:'cua_driver', health_status:'connected', native_vs_tool:'tool_adapter', latency_ms_estimate:140, input_modalities:['text','audio'], output_modalities:['structured'], permissions:['mobile:read'], auth_mode:'pairing_token', verification_criteria:'paired_v1', schema_sha256:'2468ace013579bdf' },
    { capability_id:'app:legacy_com', provider_id:'legacy', category:'applications', title:'Conector Legacy OS', transport:'ipc', health_status:'incompatible', native_vs_tool:'tool_adapter', latency_ms_estimate:0, input_modalities:['text'], output_modalities:['text'], permissions:[], auth_mode:'none', verification_criteria:'unsupported_os', schema_sha256:'deadbeef00001111' },
    { capability_id:'ext:custom:cad', provider_id:'ext.custom', category:'custom', title:'Extensión CAD Personalizada', transport:'sdk', health_status:'verified', native_vs_tool:'tool_adapter', latency_ms_estimate:110, input_modalities:['structured'], output_modalities:['3d'], permissions:['math:read'], auth_mode:'none', verification_criteria:'isolated_subprocess', schema_sha256:'9988776655443322' },
  ];
  Axx.backendRequest = async (method, path, body) => {
    if (method === 'POST') window.__ucPosts.push({ path, body });
    if (path.endsWith('/convergence/overview')) {
      return {
        total_capabilities: caps.length,
        extensions_installed: 2,
        openapi_specs: 1,
        a2a_agents: 1,
        cost_ledger: { total_actual_or_estimated_usd: 0.0 },
      };
    }
    if (path.endsWith('/convergence/capabilities')) return { capabilities: caps };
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


def _audit_contrast_and_overflow(page) -> dict:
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
      const nodes = [...root.querySelectorAll('.uc-title,.uc-subtitle,.uc-seg-btn,.uc-kpi-top,.uc-kpi-value,.uc-kpi-sub,.uc-pill,.uc-card-title,.uc-card-provider,.uc-badge,.uc-chip,.uc-btn,.uc-insp-k,.uc-insp-v,.uc-wizard-title,.uc-preset-chip,.uc-result-count')].filter(e => visible(e) && e.textContent.trim());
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
      return {
        samples: ratios.length,
        min_ratio: ratios.length ? Number(Math.min(...ratios).toFixed(2)) : 0,
        failures,
        scroll_width: root.scrollWidth,
        client_width: root.clientWidth,
        overflow_px: Math.max(0, root.scrollWidth - root.clientWidth),
      };
    }''')


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    handler = functools.partial(_QuietHandler, directory=str(ROOT / '1.AXX'))
    server = _FastTCPServer(('127.0.0.1', 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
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
              else document.body.dataset.uiTheme = 'dark';
              Axx.universalConnections.open();
              await Axx.universalConnections.refresh();
              document.querySelector('#uc-center').scrollTop = 0;
            }''')
            page.wait_for_selector('#uc-center.uc-studio .uc-card', timeout=10000)
            page.wait_for_timeout(300)

            dark_audit = _audit_contrast_and_overflow(page)
            dark_path = OUT_DIR / 'uc-dark-desktop-1440x900.png'
            page.screenshot(path=str(dark_path), full_page=False)

            # Light theme (using real Axx.interfaceTheme.apply API)
            page.evaluate('''() => {
              if (Axx.interfaceTheme && Axx.interfaceTheme.apply) Axx.interfaceTheme.apply('light', { persist: false });
              else document.body.dataset.uiTheme = 'light';
              document.querySelector('#uc-center').scrollTop = 0;
            }''')
            page.wait_for_timeout(500)
            light_audit = _audit_contrast_and_overflow(page)
            light_path = OUT_DIR / 'uc-light-desktop-1440x900.png'
            page.screenshot(path=str(light_path), full_page=False)

            # Dark theme with Capability Inspector expanded + Wizard scrolled into view
            page.evaluate('''() => {
              if (Axx.interfaceTheme && Axx.interfaceTheme.apply) Axx.interfaceTheme.apply('dark', { persist: false });
              else document.body.dataset.uiTheme = 'dark';
              Axx.universalConnections.setProfile('private_local');
              Axx.universalConnections.setCategory('knowledge');
              Axx.universalConnections.toggleInspector('knowledge:obsidian:vault');
              Axx.universalConnections.setFlow('obsidian');
              document.querySelector('#uc-center').scrollTop = 0;
            }''')
            page.wait_for_timeout(250)
            insp_path = OUT_DIR / 'uc-inspector-wizard-dark-1440x900.png'
            page.screenshot(path=str(insp_path), full_page=False)

            # Verify interactive action POST
            page.evaluate("() => Axx.universalConnections.setCategory('all')")
            page.wait_for_timeout(150)
            page.locator('.uc-card[data-capability-id="spatial:blender"] button', has_text='Probar').click()
            page.wait_for_timeout(150)
            posts = page.evaluate('() => window.__ucPosts')
            assert any('connections/test' in item['path'] for item in posts), f'Expected test POST, got {posts}'

            # Compact mobile viewport 390x844
            page.set_viewport_size({'width': 390, 'height': 844})
            page.evaluate('''() => {
              Axx.universalConnections.toggleInspector(null);
              Axx.universalConnections.setCategory('all');
              document.querySelector('#uc-center').scrollTop = 0;
            }''')
            page.wait_for_timeout(250)
            mobile_audit = _audit_contrast_and_overflow(page)
            mobile_path = OUT_DIR / 'uc-mobile-390x844.png'
            page.screenshot(path=str(mobile_path), full_page=False)

            browser.close()
    finally:
        server.shutdown()

    screenshots = {
        p.name: {'path': str(p), 'sha256': _sha256(p), 'bytes': p.stat().st_size}
        for p in (dark_path, light_path, insp_path, mobile_path)
    }
    receipt = {
        'dark_audit': dark_audit,
        'light_audit': light_audit,
        'mobile_audit': mobile_audit,
        'console_errors': console_errors,
        'page_errors': page_errors,
        'posts_verified': len(posts),
        'screenshots': screenshots,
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
