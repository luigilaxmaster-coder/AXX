"""Source-renderer test for Widget Studio appearance controls (opacity/size/motion/persistence/reset)."""
from __future__ import annotations
import functools
import http.server
import json
from pathlib import Path
import socketserver
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-widgets'
OUT.mkdir(parents=True, exist_ok=True)
INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{"
        "const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};"
        "if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    checks = []
    errors = []

    def check(name, ok, detail=None):
        checks.append({'name': name, 'pass': bool(ok), 'detail': detail})
        print(('PASS: ' if ok else 'FAIL: ') + name + ('' if detail is None else ' :: ' + str(detail)[:220]))

    handler = functools.partial(Quiet, directory=str(ROOT / '1.AXX'))
    with socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{server.server_address[1]}/Axx.html'
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1536, 'height': 816})
            page = context.new_page()
            page.set_default_timeout(15000)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script(INIT)
            page.goto(url, wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.Axx?.interfaceTheme && !!Axx.prefs', timeout=20000)
            page.wait_for_timeout(400)
            page.evaluate("() => { Axx.companion.openFeature('settings'); }")
            page.wait_for_timeout(700)
            present = page.evaluate("""() => ['axx-widget-opacity','axx-widget-size','axx-widget-motion','axx-widgets-reset'].every(id => !!document.getElementById(id))""")
            check('Widget Studio controls exist (opacity, size, motion, reset)', present)
            labels = page.evaluate("""() => ['axx-widget-opacity','axx-widget-size','axx-widget-motion'].map(id => (document.getElementById(id)?.getAttribute('aria-label') || '').trim())""")
            check('Widget Studio sliders have accessible names', all(labels), labels)
            # Change values, verify CSS + JS projections + storage.
            page.evaluate("""() => {
              for (const [id,v] of [['axx-widget-opacity','80'],['axx-widget-size','115'],['axx-widget-motion','300']]) {
                const el=document.getElementById(id); el.value=v; el.dispatchEvent(new Event('input',{bubbles:true}));
              }
            }""")
            page.wait_for_timeout(250)
            state = page.evaluate("""() => ({
              opacityVar: getComputedStyle(document.documentElement).getPropertyValue('--widget-opacity').trim(),
              scale: Axx.interfaceTheme.widgetScale, motion: Axx.interfaceTheme.motionDuration,
              saved: JSON.parse(localStorage.getItem('axx.interface.customization')||'{}'),
              prefOpacity: Axx.prefs.get('appearance.opacity'),
              outputs: ['axx-widget-opacity-value','axx-widget-size-value','axx-widget-motion-value'].map(id=>document.getElementById(id)?.textContent)
            })""")
            check('Widget opacity updates CSS and preferences', state['opacityVar'] == '80%' and state['saved'].get('opacity') == 80 and state['prefOpacity'] == 80, state)
            check('Widget size updates response scale', abs(float(state['scale']) - 1.15) < 1e-9 and state['saved'].get('widgetSize') == 115, state['scale'])
            check('Widget motion updates transition duration', int(state['motion']) == 300 and state['saved'].get('motion') == 300, state['motion'])
            # Reload and confirm persistence.
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function('() => !!window.Axx?.interfaceTheme && !!Axx.prefs', timeout=20000)
            page.wait_for_timeout(500)
            restored = page.evaluate("""() => ({
              opacity: document.getElementById('axx-widget-opacity')?.value,
              size: document.getElementById('axx-widget-size')?.value,
              motion: document.getElementById('axx-widget-motion')?.value,
              css: getComputedStyle(document.documentElement).getPropertyValue('--widget-opacity').trim(),
              scale: Axx.interfaceTheme.widgetScale
            })""")
            check('Widget Studio values persist across reload', restored.get('opacity') == '80' and restored.get('size') == '115' and restored.get('motion') == '300' and restored.get('css') == '80%' and abs(float(restored.get('scale') or 0) - 1.15) < 1e-9, restored)
            # Reset defaults.
            page.evaluate("""() => { document.getElementById('axx-widgets-reset')?.click(); }""")
            page.wait_for_timeout(300)
            default_state = page.evaluate("""() => ({
              opacity: document.getElementById('axx-widget-opacity')?.value,
              size: document.getElementById('axx-widget-size')?.value,
              motion: document.getElementById('axx-widget-motion')?.value,
              css: getComputedStyle(document.documentElement).getPropertyValue('--widget-opacity').trim(),
              saved: JSON.parse(localStorage.getItem('axx.interface.customization')||'{}')
            })""")
            check('Widget Studio reset restores defaults', default_state.get('opacity') == '96' and default_state.get('size') == '100' and default_state.get('motion') == '520' and default_state.get('css') == '96%' and default_state.get('saved', {}).get('opacity') in (None, 96) and not any(k in default_state.get('saved', {}) for k in ('widgetSize', 'motion')), default_state)
            check('No page errors during Widget Studio flow', not errors, errors[:3])
            browser.close()
        server.shutdown()
        server.server_close()
    result = 'PASS' if checks and all(c['pass'] for c in checks) else 'FAIL'
    receipt = {'kind': 'SOURCE_WIDGET_STUDIO_036', 'version': '0.36.0', 'result': result,
               'scope': 'Local Chromium source renderer with mocked Tauri bridge; not installed/phone widget acceptance.',
               'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'checks': checks, 'page_errors': errors}
    (OUT / 'WIDGET_STUDIO.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': result, 'checks': len(checks), 'passed': sum(1 for c in checks if c['pass']), 'receipt': str(OUT / 'WIDGET_STUDIO.json')}))
    return 0 if result == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
