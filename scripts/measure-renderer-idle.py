"""Measure the real AXX renderer's idle cost and leak behaviour in Chromium (BROWSER_FIXTURE, not native).

CDP Performance metrics give main-thread task time, JS heap and DOM size. The script records idle cost on the
home surface, opens every registered surface once, returns home, forces GC and measures again, so a growing heap
or a busier idle main thread after navigation shows up as a regression. Not a substitute for WebView2/DPI data.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import hashlib
import io
import os
import socketserver
import subprocess
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

INIT = ("window.Axx=window.Axx||{};window.Axx.designLabPreview=true;window.__TAURI__={core:{invoke:async(name,args)=>{"
        "const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};"
        "if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")


class Quiet(http.server.SimpleHTTPRequestHandler):
    overrides = {}

    def log_message(self, *args):
        pass

    def send_head(self):
        data = self.overrides.get(self.path.split('?', 1)[0])
        if data is None:
            return super().send_head()
        self.send_response(200)
        self.send_header('Content-Type', self.guess_type(self.path))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        return io.BytesIO(data)


def metrics(cdp) -> dict:
    return {m['name']: m['value'] for m in cdp.send('Performance.getMetrics')['metrics']}


def idle_window(page, cdp, seconds: float) -> dict:
    """Main-thread busy share over a passive wait (no probe rAF forcing frames), then frame cadence separately."""
    before = metrics(cdp)
    page.wait_for_timeout(seconds * 1000)
    after = metrics(cdp)
    wall = after['Timestamp'] - before['Timestamp']
    # A frame counter forces paints, so it is measured after the busy window and never mixed into it.
    frames = page.evaluate("""ms => new Promise(done => { let n = 0, worst = 0, last = performance.now(); const end = last + ms;
        const tick = t => { n++; worst = Math.max(worst, t - last); last = t; if (t < end) requestAnimationFrame(tick); else done({n, worst}); };
        requestAnimationFrame(tick); })""", 2000)
    frames['n'] = frames['n'] * wall / 2.0  # normalize the 2 s sample to the reported window
    return {'seconds': round(wall, 2),
            'main_thread_busy_pct': round(100 * (after['TaskDuration'] - before['TaskDuration']) / wall, 2),
            'script_pct': round(100 * (after['ScriptDuration'] - before['ScriptDuration']) / wall, 2),
            'layouts': int(after['LayoutCount'] - before['LayoutCount']),
            'fps': round(frames['n'] / wall, 1), 'worst_frame_ms': round(frames['worst'], 1),
            'js_heap_mb': round(after['JSHeapUsedSize'] / 2**20, 2), 'dom_nodes': int(after['Nodes'])}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--axx-root', type=Path, default=Path('1.AXX'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=float, default=8.0)
    parser.add_argument('--baseline-head', help='Serve the four VERTEX local-change files from this revision')
    parser.add_argument('--profile', action='store_true', help='Sample JS hotspots after the measured idle windows')
    args = parser.parse_args()
    root = args.axx_root.resolve()
    compared = ['Axx.html', 'scripts/native-capture.js', 'scripts/native-music.js', 'scripts/test-native-capture.cjs']
    Quiet.overrides = {}
    if args.baseline_head:
        revision = subprocess.check_output(['git', 'rev-parse', '--verify', args.baseline_head + '^{commit}'], text=True).strip()
        Quiet.overrides = {'/' + name: subprocess.check_output(['git', 'show', f'{revision}:1.AXX/{name}']) for name in compared}
    source_hashes = {name: hashlib.sha256(Quiet.overrides.get('/' + name, (root / name).read_bytes())).hexdigest() for name in compared}
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=str(root)))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('AXX_TEST_CHROMIUM') or None,
                                        headless=True, args=['--js-flags=--expose-gc'])
            page = browser.new_page(viewport={'width': 1366, 'height': 768}, reduced_motion='reduce')
            page.add_init_script(INIT)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_address[1]}/Axx.html', wait_until='domcontentloaded')
            page.wait_for_function('() => Boolean(window.Axx?.FEATURES?.length && window.Axx?.companion?.openFeature)', timeout=30000)
            page.wait_for_timeout(1500)
            page.evaluate('() => Axx.resident.home(false)')
            page.wait_for_timeout(800)
            cdp = page.context.new_cdp_session(page)
            cdp.send('Performance.enable')
            page.evaluate('() => window.gc?.()')
            baseline = idle_window(page, cdp, args.seconds)
            ids = page.evaluate("() => [...new Set(Axx.FEATURES.filter(f => f?.id && f.view && !['focusNow','tour','reach','studio','magicpen'].includes(f.id)).map(f => f.id))]")
            for feature in ids:
                try:
                    page.evaluate('id => Axx.companion.openFeature(id)', feature)
                    page.wait_for_timeout(120)
                except Exception as error:  # an unopenable surface is reported, not hidden
                    errors.append(f'{feature}: {error}')
            # The actual Home authority closes App-owned panels and the flow.
            # Companion has no closePanel(); the old probe left Personalize open.
            page.evaluate('() => Axx.resident.home(false)')
            page.wait_for_timeout(800)
            assert page.evaluate('() => document.querySelector("#panel").hidden && Axx.flow.nav.step===0'), 'Home did not close the current product surface'
            page.evaluate('() => window.gc?.()')
            after_nav = idle_window(page, cdp, args.seconds)
            app_state = page.evaluate('''() => ({flow_step:Axx.flow?.nav?.step, selected_tool:Axx.actions?.selected,
                panel_hidden:document.querySelector('#panel')?.hidden, panel_view:document.querySelector('#panel')?.dataset.view,
                notch_physical:Axx.notch?.getState?.().physical, notch_content:Axx.notch?.getState?.().content,
                pending:!!Axx.companion?.pending, renderer:Axx.app.renderer.diagnostics(),
                tendrils:[Axx.organic?.tendrils,Axx.flow?.tendrils].filter(Boolean).map(t=>({visible:t.visibleCount,
                  empty:t.emptyFrame,buffers:t.buffers?.size,draw_ms:t.drawMs})),
                spaces_studio_open:Axx.spacesStudio?.state?.open})''')
            hotspots = []
            if args.profile:
                cdp.send('Profiler.enable')
                cdp.send('Profiler.start')
                page.wait_for_timeout(2000)
                profile = cdp.send('Profiler.stop')['profile']
                hotspots = sorted([{'function': n['callFrame']['functionName'], 'line': n['callFrame']['lineNumber'],
                                    'hits': n.get('hitCount', 0)} for n in profile['nodes']],
                                  key=lambda n: n['hits'], reverse=True)[:15]
            # Accessibility labels must still be applied to controls mounted during navigation.
            unlabeled = page.evaluate("""() => { const names = Axx.accessibilityLabels?.names || {};
                return Object.keys(names).filter(id => { const el = document.getElementById(id);
                  return el && el.matches('input,select,textarea,[role=slider]') && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby'); }); }""")
            canvases = page.evaluate("""() => [...document.querySelectorAll('canvas')].map(c => { const r = c.getBoundingClientRect();
                return {id: c.id, px: c.width * c.height, visible: r.width > 0 && r.height > 0 && !c.closest('[hidden]')}; })""")
            browser.close()
    finally:
        server.shutdown(); server.server_close()
    report = {'schema_version': 1, 'level': 'BROWSER_FIXTURE', 'environment': 'Chromium headless, 1366x768, DPR 1, reduced motion; physical CPU/GPU not measured',
              'app_state': app_state, 'js_hotspots': hotspots,
              'baseline_head': args.baseline_head, 'compared_source_sha256': source_hashes,
              'native_webview2': False, 'surfaces_opened': len(ids), 'baseline_idle': baseline, 'idle_after_all_surfaces': after_nav,
              'heap_growth_mb': round(after_nav['js_heap_mb'] - baseline['js_heap_mb'], 2),
              'visible_canvas_megapixels': round(sum(c['px'] for c in canvases if c['visible']) / 1e6, 2),
              'canvases': canvases, 'unlabeled_mapped_controls': unlabeled, 'page_errors': errors}
    assert report['baseline_idle']['seconds'] > 0 and report['surfaces_opened'] > 0, 'measurement did not run'
    assert not unlabeled, f'controls lost their accessible name: {unlabeled}'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('baseline_idle', 'idle_after_all_surfaces', 'heap_growth_mb', 'visible_canvas_megapixels', 'surfaces_opened', 'unlabeled_mapped_controls')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
