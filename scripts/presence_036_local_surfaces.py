"""Source-renderer surface audit in local Chromium (light/dark, all unique views).

Deterministic, offline, mocked Tauri bridge; does not claim installed runtime.
"""
from __future__ import annotations
import functools
import http.server
import json
from pathlib import Path
import socketserver
import subprocess
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-surfaces-source'
OUT.mkdir(parents=True, exist_ok=True)
JS = (ROOT / 'scripts/presence_036_surfaces.py').read_text(encoding='utf-8')
start = JS.index('JS_AUDIT = r"""') + len('JS_AUDIT = r"""')
AUDIT_JS = JS[start:JS.index('"""', start)]

INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{"
        "const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};"
        "if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    handler = functools.partial(Quiet, directory=str(ROOT / '1.AXX'))
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport={'width': 1536, 'height': 816})
            errors, external = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: external.append(r.url) if not r.url.startswith(('http://127.0.0.1', 'data:', 'blob:')) else None)
            page.add_init_script(INIT)
            page.goto(f'http://127.0.0.1:{server.server_address[1]}/Axx.html', wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.Axx?.FEATURES?.length', timeout=20000)
            page.wait_for_timeout(600)
            features = page.evaluate("""() => { const seen = new Set(); return Axx.FEATURES.filter(f => f?.id && f.view &&
                !['focusNow','tour','reach'].includes(f.id) && !seen.has(f.view) && seen.add(f.view))
                .map(({id, view, title}) => ({id, view, title})); }""")
            rows = []
            for theme in ('light', 'dark'):
                page.evaluate("t => Axx.interfaceTheme.apply(t)", theme)
                page.wait_for_timeout(1400)
                for feature in features:
                    try:
                        page.evaluate("id => Axx.companion.openFeature(id)", feature['id'])
                        try:
                            page.wait_for_function("v => { const e = document.getElementById('view-' + v); return !!e && !e.hidden && e.getClientRects().length > 0; }",
                                                   arg=feature['view'], timeout=2000)
                        except Exception:
                            page.evaluate("v => { const p=document.getElementById('panel'); if(p) p.hidden=false; Axx.app?.openPanel?.(v); }", feature['view'])
                            page.wait_for_timeout(300)
                        page.wait_for_timeout(400)
                        row = page.evaluate(AUDIT_JS, {'feature': feature, 'theme': theme})
                        rows.append(row)
                    except Exception as exc:
                        rows.append({**feature, 'theme': theme, 'error': str(exc)[:160], 'visible': False})
            browser.close()
        server.shutdown()
        server.server_close()
    report = {
        'kind': 'SOURCE_LOCAL_SURFACE_AUDIT_036',
        'version': '0.36.0',
        'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'scope': 'Local Chromium against 1.AXX renderer source with mocked Tauri bridge; NOT installed binary acceptance.',
        'viewport': {'width': 1536, 'height': 816, 'dpr': 1},
        'row_count': len(rows),
        'visible_rows': len([r for r in rows if r.get('visible')]),
        'contrast_failure_rows': len([r for r in rows if r.get('contrast_failure_count')]),
        'contrast_failure_total': sum(r.get('contrast_failure_count') or 0 for r in rows),
        'not_visible_rows': [f"{r.get('id')}:{r.get('theme')}" for r in rows if not r.get('visible')],
        'overflow_rows': [f"{r.get('id')}:{r.get('theme')}:{r.get('overflow')}" for r in rows if (r.get('overflow') or 0) > 2],
        'missing_name_rows': len([r for r in rows if r.get('missing_accessible_names')]),
        'missing_names': [{'id': r.get('id'), 'theme': r.get('theme'), 'controls': r.get('missing_accessible_names')} for r in rows if r.get('missing_accessible_names')],
        'page_errors': errors,
        'external_requests': external,
        'rows': rows,
    }
    try:
        report['source_commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    except Exception:
        pass
    report['result'] = 'PASS' if (not errors and not external and report['contrast_failure_rows'] == 0 and report['missing_name_rows'] == 0
                                   and not report['overflow_rows']
                                   and report['visible_rows'] == len(rows) - 2
                                   and all(item.startswith('music:') for item in report['not_visible_rows'])) else 'FAIL'
    (OUT / 'SURFACE_AUDIT.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('result', 'row_count', 'visible_rows', 'contrast_failure_rows', 'contrast_failure_total',
                                             'overflow_rows', 'missing_name_rows', 'page_errors', 'external_requests')}, ensure_ascii=False))
    return 0 if report['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
