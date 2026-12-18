"""Source-renderer responsive/DPI audit across window classes and themes (fixture bridge, no install).

Uses the same WCAG contrast, accessible-name and overflow checks as the 1536x816 audit.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
from pathlib import Path
import socketserver
import subprocess
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-responsive-source'
OUT.mkdir(parents=True, exist_ok=True)
JS = (ROOT / 'scripts/presence_036_surfaces.py').read_text(encoding='utf-8')
start = JS.index('JS_AUDIT = r"""') + len('JS_AUDIT = r"""')
AUDIT_JS = JS[start:JS.index('"""', start)]

INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{" 
        "const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};"
        "if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")

# Window classes / DPI combinations declared in docs/design-system/acceptance.json.
CONFIGS = [
    ('win-1024x768-dpr100', 1024, 768, 1.0),
    ('win-1366x768-dpr125', 1366, 768, 1.25),
    ('win-1920x1080-dpr150', 1920, 1080, 1.5),
    ('win-1536x816-dpr200', 1536, 816, 2.0),
]
CRITICAL_VIEWS = {'settings', 'chat', 'ai', 'spaces', 'notch', 'magicpen', 'code', 'widgets',
                  'authorizations', 'design', 'ollama', 'live'}


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    quick = os.environ.get('AXX_RESPONSIVE_QUICK') == '1'
    configs = CONFIGS[:2] if quick else CONFIGS
    handler = functools.partial(Quiet, directory=str(ROOT / '1.AXX'))
    rows, errors, external = [], [], []
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_address[1]}/Axx.html'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            for name, width, height, dpr in configs:
                context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=dpr)
                page = context.new_page()
                page.on('pageerror', lambda e, n=name: errors.append(f'{n}: {e}'))
                page.on('request', lambda r, n=name: external.append(f'{n}: {r.url}') if not r.url.startswith(('http://127.0.0.1', 'data:', 'blob:')) else None)
                page.add_init_script(INIT)
                page.goto(url, wait_until='domcontentloaded')
                page.wait_for_function('() => !!window.Axx?.FEATURES?.length', timeout=25000)
                page.wait_for_timeout(600)
                features = page.evaluate("""() => { const seen = new Set(); return Axx.FEATURES.filter(f => f?.id && f.view &&
                    !['focusNow','tour','reach'].includes(f.id) && !seen.has(f.view) && seen.add(f.view))
                    .map(({id, view, title}) => ({id, view, title})); }""")
                if quick:
                    features = [f for f in features if f['view'] in CRITICAL_VIEWS]
                for theme in ('light', 'dark'):
                    page.evaluate("t => Axx.interfaceTheme.apply(t)", theme)
                    page.wait_for_timeout(300 if quick else 600)
                    for feature in features:
                        try:
                            page.evaluate("id => Axx.companion.openFeature(id)", feature['id'])
                            try:
                                page.wait_for_function("v => { const e = document.getElementById('view-' + v); return !!e && !e.hidden && e.getClientRects().length > 0; }",
                                                       arg=feature['view'], timeout=2000)
                            except Exception:
                                page.evaluate("v => { const p=document.getElementById('panel'); if(p) p.hidden=false; Axx.app?.openPanel?.(v); }", feature['view'])
                                page.wait_for_timeout(250)
                            page.wait_for_timeout(120 if quick else 280)
                            row = page.evaluate(AUDIT_JS, {'feature': feature, 'theme': theme})
                            row.update({'window_class': name, 'width': width, 'height': height, 'dpr': dpr,
                                        'page_dpr': page.evaluate('() => window.devicePixelRatio'),
                                        'doc_overflow': page.evaluate('() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)')})
                            rows.append(row)
                        except Exception as exc:
                            rows.append({**feature, 'theme': theme, 'window_class': name, 'error': str(exc)[:180], 'visible': False})
                context.close()
            browser.close()
        server.shutdown()
        server.server_close()
    bad_contrast = [r for r in rows if r.get('contrast_failure_count')]
    bad_names = [r for r in rows if r.get('missing_accessible_names')]
    bad_overflow = [r for r in rows if (r.get('overflow') or 0) > 2]
    bad_doc = [r for r in rows if (r.get('doc_overflow') or 0) > 2]
    missing = [r for r in rows if r.get('error') or not r.get('visible')]
    not_music_missing = [r for r in missing if r.get('view') != 'music']
    report = {
        'kind': 'SOURCE_RESPONSIVE_DPI_AUDIT_036', 'version': '0.36.0',
        'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'scope': 'Local Chromium renderer source with mocked Tauri bridge; window classes/DPI emulated in CSS pixels, NOT physical monitors or installed binary.',
        'configs': [{'name': n, 'width': w, 'height': h, 'dpr': d} for n, w, h, d in configs],
        'quick': quick, 'row_count': len(rows),
        'visible_rows': len([r for r in rows if r.get('visible')]),
        'contrast_failure_rows': len(bad_contrast),
        'contrast_failure_total': sum(r.get('contrast_failure_count') or 0 for r in rows),
        'missing_name_rows': len(bad_names),
        'overflow_rows': [f"{r.get('window_class')}:{r.get('id')}:{r.get('theme')}:{r.get('overflow')}" for r in bad_overflow],
        'document_overflow_rows': [f"{r.get('window_class')}:{r.get('id')}:{r.get('theme')}:{r.get('doc_overflow')}" for r in bad_doc],
        'missing_visible_non_music': [f"{r.get('window_class')}:{r.get('id')}:{r.get('theme')}:{r.get('error') or 'hidden'}" for r in not_music_missing],
        'failures': {
            'contrast': [{'window_class': r.get('window_class'), 'id': r.get('id'), 'theme': r.get('theme'),
                          'failures': r.get('contrast_failures')} for r in bad_contrast],
            'names': [{'window_class': r.get('window_class'), 'id': r.get('id'), 'theme': r.get('theme'),
                       'controls': r.get('missing_accessible_names')} for r in bad_names],
        },
        'page_errors': errors, 'external_requests': external, 'rows': rows,
    }
    try:
        report['source_commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        report['source_tree_clean'] = not bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip())
    except Exception:
        pass
    report['result'] = 'PASS' if (not errors and not external and not bad_contrast and not bad_names
                                   and not bad_overflow and not bad_doc and not not_music_missing) else 'FAIL'
    (OUT / 'RESPONSIVE_AUDIT.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('result', 'quick', 'row_count', 'visible_rows', 'contrast_failure_rows',
                                             'missing_name_rows', 'overflow_rows', 'document_overflow_rows',
                                             'missing_visible_non_music')}, ensure_ascii=False)[:2500])
    return 0 if report['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
