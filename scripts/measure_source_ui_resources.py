"""Measure source renderer resource behavior over repeated 36-view cycles and summarize installed WebView2 baseline."""
from __future__ import annotations
import functools
import http.server
import json
from pathlib import Path
import socketserver
import statistics
import subprocess
import threading
import time
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/presence-0.36.0-resources'
OUT.mkdir(parents=True, exist_ok=True)
INIT = ("window.Axx=window.Axx||{};window.__TAURI__={core:{invoke:async(name,args)=>{"
        "const desktop={workWidth:1440,workHeight:900,spaceLeft:900,spaceRight:540,spaceAbove:500,spaceBelow:400};"
        "if(name==='native_status')return{native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop};"
        "if(name==='desktop_layout')return{...desktop,...args};return null;}},event:{listen:async()=>()=>{}}};"
        "window.chrome={webview:{postMessage(){},addEventListener(){},removeEventListener(){}}};")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def metrics(cdp):
    raw = cdp.send('Performance.getMetrics')['metrics']
    data = {row['name']: row['value'] for row in raw}
    return {k: data.get(k) for k in ('JSHeapUsedSize', 'Nodes', 'Documents', 'LayoutCount', 'RecalcStyleCount')}


def main():
    receipt = {'kind': 'SOURCE_UI_RESOURCE_MEASUREMENT', 'executed_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    perf_path = ROOT / 'build/presence-0.36.0-performance/INSTALLED_PERFORMANCE.json'
    if perf_path.is_file():
        perf = json.loads(perf_path.read_text(encoding='utf-8'))
        breakdown = perf.get('process_tree_breakdown') or []
        webview = [b for b in breakdown if 'msedgewebview2' in b.get('name', '').lower()]
        receipt['installed_webview2_baseline_build5'] = {
            'source': str(perf_path),
            'process_count': len(webview),
            'rss_mb_sum': round(sum(b.get('rss_mb', 0) for b in webview), 2),
            'largest_process_mb': max((b.get('rss_mb', 0) for b in webview), default=None),
            'tree_rss_peak_mb': (perf.get('process_tree') or {}).get('rss_mb_peak'),
            'tree_cpu_avg_percent': (perf.get('process_tree') or {}).get('tree_cpu_percent_avg'),
            'tree_cpu_peak_percent': (perf.get('process_tree') or {}).get('tree_cpu_percent_peak'),
            'ui_open_p95_ms': {k: v.get('p95') for k, v in (perf.get('measurements') or {}).get('ui_open_ms', {}).items()},
        }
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
            page.wait_for_timeout(500)
            cdp = page.context.new_cdp_session(page)
            cdp.send('Performance.enable')
            features = page.evaluate("""() => { const seen = new Set(); return Axx.FEATURES.filter(f => f?.id && f.view &&
                !['focusNow','tour','reach'].includes(f.id) && !seen.has(f.view) && seen.add(f.view)).map(f => ({id:f.id, view:f.view})); }""")
            before = metrics(cdp)
            samples, open_ms = [], []
            for cycle in range(3):
                for feature in features:
                    t0 = time.monotonic()
                    page.evaluate("id => Axx.companion.openFeature(id)", feature['id'])
                    page.wait_for_timeout(80)
                    open_ms.append(round((time.monotonic() - t0) * 1000, 1))
                samples.append({'cycle': cycle + 1, **metrics(cdp)})
            # Close panel and settle one frame cycle; measure idle retention.
            page.evaluate("() => { try { Axx.app?.closePanel?.(); } catch(e) {} }")
            page.wait_for_timeout(400)
            after = metrics(cdp)
            browser.close()
        server.shutdown()
        server.server_close()
    receipt['source_renderer'] = {
        'scope': 'Local Chromium source renderer with mocked Tauri bridge; not installed WebView2.',
        'features_per_cycle': len(features),
        'cycles': 3,
        'before': before,
        'samples': samples,
        'after_close': after,
        'heap_peak_bytes': max(s['JSHeapUsedSize'] for s in samples),
        'heap_after_bytes': after['JSHeapUsedSize'],
        'nodes_peak': max(s['Nodes'] for s in samples),
        'nodes_after': after['Nodes'],
        'open_feature_ms': {'samples': len(open_ms), 'p50': round(statistics.median(open_ms), 2),
                            'p95': round(sorted(open_ms)[max(0, int(len(open_ms) * 0.95) - 1)], 2),
                            'max': max(open_ms)},
        'page_errors': errors,
        'external_requests': external,
    }
    src = receipt['source_renderer']
    receipt['result'] = 'PASS' if (not errors and not external and src['features_per_cycle'] == 36
                                   and src['heap_after_bytes'] <= src['before']['JSHeapUsedSize'] * 1.1 + 2 * 1024 * 1024
                                   and src['nodes_after'] <= src['before']['Nodes'] * 1.5 + 1000) else 'FAIL'
    (OUT / 'WEBVIEW_CAPTURE.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': receipt['result'], 'installed_webview2_baseline_build5': receipt.get('installed_webview2_baseline_build5'),
                      'features_per_cycle': src['features_per_cycle'], 'heap_peak_mb': round(src['heap_peak_bytes'] / 1048576, 2),
                      'heap_after_mb': round(src['heap_after_bytes'] / 1048576, 2), 'nodes_peak': src['nodes_peak'],
                      'nodes_after': src['nodes_after'], 'open_feature_ms': src['open_feature_ms'],
                      'errors': errors[:2], 'external': external[:2]}, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
