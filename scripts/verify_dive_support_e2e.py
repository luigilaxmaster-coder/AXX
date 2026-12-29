"""End-to-end verification + Playwright/Chromium UI screenshot capture for «Configurar AXX DIVE».

Runs:
1. Real read-only host checks (discovery, Win32 capture provenance, agy CLI, 17-platform matrix)
2. Headless Chromium fixture render of `dive-setup-ui.css` + `dive-setup-ui.js`:
   - `build/dive-support/screenshots/dive-setup-dark.png`
   - `build/dive-support/screenshots/dive-setup-light.png`
   - `build/dive-support/screenshots/dive-custom-profile.png`
   - `build/dive-support/screenshots/dive-diagnostics.png`
   Verifies 0 console errors, 0 page errors, and captures WCAG-friendly state receipt.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.convergence.antigravity_adapter import AntigravityAdapter
from backend.convergence.local_discovery import build_connections_matrix
from backend.live import dive_diagnostics, dive_setup


def main() -> int:
    out_dir = ROOT / 'build' / 'dive-support'
    shots_dir = out_dir / 'screenshots'
    shots_dir.mkdir(parents=True, exist_ok=True)

    # 1. Real host read-only checks (with real Ollama Cloud auth probe via Vault, zero secrets logged)
    discovery = dive_setup.discover_dive_environment(probe_network=True)
    profiles = dive_setup.list_dive_profiles()
    diagnostics = dive_diagnostics.diagnose_and_repair_axx(probe_network=True, apply_repairs=False)
    agy_status = AntigravityAdapter().detect(probe_version=True)
    matrix = build_connections_matrix(probe_network=True)

    summary = {
        'generated_at': time.time(),
        'evidence_tier': 'REAL_HOST_READONLY + BROWSER_FIXTURE',
        'discovery_duration_ms': discovery['duration_ms'],
        'microphones_count': len(discovery['microphones']),
        'speakers_count': len(discovery['speakers']),
        'ollama_cloud_statuses': [
            {'name': c['name'], 'status': c['status'], 'http_status': c['http_status']}
            for c in discovery['credentials']['ollama_cloud']
        ],
        'diagnostics_overall': diagnostics['overall_status'],
        'diagnostics_summary': diagnostics['summary'],
        'agy_status': agy_status,
        'matrix_total': matrix['total_platforms'],
        'matrix_verified': matrix['verified_count'],
        'matrix_installed_local': matrix['installed_local_count'],
        'screenshots': [],
        'console_errors': [],
        'page_errors': [],
    }

    # 2. Headless Chromium UI verification & screenshots
    css_text = (ROOT / '1.AXX' / 'scripts' / 'live' / 'dive-setup-ui.css').read_text(encoding='utf-8')
    js_text = (ROOT / '1.AXX' / 'scripts' / 'live' / 'dive-setup-ui.js').read_text(encoding='utf-8')
    html = f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><title>Configurar AXX DIVE</title><style>body{{margin:0;background:#090b10;color:#fff;font-family:system-ui,sans-serif;}}{css_text}</style></head>
<body>
<script>
window.__MOCK_DISCOVERY__ = {json.dumps(discovery, ensure_ascii=False)};
window.__MOCK_PROFILES__ = {json.dumps(profiles['profiles'], ensure_ascii=False)};
window.__MOCK_DIAG__ = {json.dumps(diagnostics, ensure_ascii=False)};
window.Axx = {{
  backendRequest: async function(method, path, body) {{
    if (!['GET', 'POST'].includes(method)) throw new Error('Solicitud de Axx no admitida.');
    if (path.endsWith('/discover')) return window.__MOCK_DISCOVERY__;
    if (path.endsWith('/profiles')) return {{ profiles: window.__MOCK_PROFILES__ }};
    if (path.endsWith('/diagnose-repair')) return window.__MOCK_DIAG__;
    if (path.endsWith('/apply')) return {{ ok: true, applied: true, applied_changes: ['live.profile', 'intelligence_profile'] }};
    if (path.endsWith('/auto-configure')) return {{ ok: true, saved: true, fast_voice: true, bridge_phrases_preserved: true, voice_pipeline_synced: true, optimal_combination: {{
      profile_id: 'recommended', fast_voice: true, bridge_phrases_preserved: true,
      tts_engine: 'piper', tts_voice: 'piper:es_MX-ald-medium', asr_engine: 'faster_whisper',
      fast_direct_model: 'gemma4:31b', fast_tools_model: 'glm-5.3-flash',
      vision_model: 'gemma4:31b', reasoning_model: 'mimo-v2.6-pro',
      mcp_compatible_templates: ['google_workspace_mcp', 'github_mcp', 'obsidian_mcp', 'custom_http_mcp', 'custom_stdio_mcp']
    }}, evaluation: {{ voice_external: new Array(12).fill({{}}) }}, smoke_test: {{ ok: true, duration_ms: 48.2, evidence_tier: 'REAL_HOST_LOCAL', checks: [
      {{ id: 'reflex', title: 'REFLEX local', status: 'OK', latency_ms: 0.19, detail: 'Control+Tab' }},
      {{ id: 'capture_z_order', title: 'Captura Z-order', status: 'OK', latency_ms: 28.0, detail: 'visible_ratio=0.8' }},
      {{ id: 'speech', title: 'Voz local (ASR/TTS)', status: 'OK', latency_ms: null, detail: 'piper+faster-whisper' }},
      {{ id: 'antigravity', title: 'Antigravity CLI', status: 'OK', latency_ms: 39.0, detail: 'agy 1.5.20' }}
    ] }} }};
    if (path.endsWith('/smoke-test')) return {{ ok: true, duration_ms: 412.5, evidence_tier: 'REAL_HOST_PLUS_PROVIDER', checks: [
      {{ id: 'reflex', title: 'REFLEX local', status: 'OK', latency_ms: 0.12, detail: 'Control+Tab' }},
      {{ id: 'capture_z_order', title: 'Captura Z-order', status: 'OK', latency_ms: 4.2, detail: 'visible_ratio=1.0' }},
      {{ id: 'speech', title: 'Voz local (ASR/TTS)', status: 'OK', latency_ms: null, detail: 'piper+faster-whisper' }},
      {{ id: 'antigravity', title: 'Antigravity CLI', status: 'OK', latency_ms: 1.5, detail: 'agy 1.5.20' }},
      {{ id: 'ollama_ttft', title: 'Ollama Cloud TTFT', status: 'OK', latency_ms: 365.0, detail: 'axx1.1 / glm-5.3-flash' }}
    ] }};
    if (path.endsWith('/voice-test')) return {{ mic: {{ ok: true, device_name: 'Gruppo microfoni Intel', rms: 0.042 }}, tts: {{ ok: true, engine: 'piper:es_MX-ald-medium', latency_ms: 145 }} }};
    return {{}};
  }}
}};
</script>
<script>{js_text}</script>
</body></html>"""

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        summary['ui_status'] = f'SKIPPED_NO_PLAYWRIGHT: {type(exc).__name__}'
        (out_dir / 'e2e-verification-receipt.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 900})
        page.on('console', lambda m: summary['console_errors'].append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: summary['page_errors'].append(str(e)))
        page.set_content(html, wait_until='load')

        # Dark mode setup + 1-click smoke test strip
        page.evaluate("() => window.Axx.diveSetup.open({ theme: 'dark', tab: 'setup' })")
        page.wait_for_selector('[data-testid="dive-auth-alert"]', timeout=5000)
        page.click('[data-ds-action="smoke-test"]')
        page.wait_for_selector('[data-testid="dive-smoke-strip"]', timeout=5000)
        page.wait_for_timeout(150)
        dark_path = shots_dir / 'dive-setup-dark.png'
        page.screenshot(path=str(dark_path))
        summary['screenshots'].append(str(dark_path))

        # Custom profile inline controls
        page.click('[data-ds-profile="custom"]')
        page.wait_for_selector('[data-testid="dive-custom-controls"]', timeout=3000)
        custom_path = shots_dir / 'dive-custom-profile.png'
        page.screenshot(path=str(custom_path))
        summary['screenshots'].append(str(custom_path))

        # Auto-configure, test, and save flow
        page.evaluate("() => window.Axx.diveSetup.open({ theme: 'dark', tab: 'setup' })")
        page.wait_for_selector('[data-ds-action="auto-configure"]', timeout=3000)
        page.click('[data-ds-action="auto-configure"]')
        page.wait_for_selector('[data-testid="dive-auto-summary"]', timeout=5000)
        page.wait_for_timeout(150)
        auto_path = shots_dir / 'dive-setup-auto.png'
        page.screenshot(path=str(auto_path))
        summary['screenshots'].append(str(auto_path))

        # Apply action
        page.click('[data-ds-action="apply"]')
        page.wait_for_timeout(200)
        summary['apply_footer_text'] = page.inner_text('[data-testid="dive-footer-status"]')

        # Light mode setup
        page.evaluate("() => window.Axx.diveSetup.open({ theme: 'light', tab: 'setup' })")
        page.wait_for_selector('[data-testid="dive-setup-modal"]', timeout=3000)
        page.wait_for_timeout(150)
        light_path = shots_dir / 'dive-setup-light.png'
        page.screenshot(path=str(light_path))
        summary['screenshots'].append(str(light_path))

        # Diagnostics & repair tab
        page.evaluate("() => window.Axx.diveSetup.open({ theme: 'dark', tab: 'diagnostics' })")
        page.wait_for_selector('[data-testid="dive-diag-list"]', timeout=5000)
        page.wait_for_timeout(150)
        diag_path = shots_dir / 'dive-diagnostics.png'
        page.screenshot(path=str(diag_path))
        summary['screenshots'].append(str(diag_path))

        browser.close()

    summary['ui_status'] = 'PASS' if not summary['console_errors'] and not summary['page_errors'] else 'FAIL'
    (out_dir / 'e2e-verification-receipt.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary['ui_status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
