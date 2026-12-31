"""Measure installed AXX 0.33.0 UI/backend/process performance over CDP.

Read-only: opens and closes existing features, restores the current view, and
never changes settings, history, credentials, or the 3D interface.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time

import psutil
from playwright.sync_api import sync_playwright


def stats(values):
    ordered = sorted(float(v) for v in values)
    def pct(q):
        return round(ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)], 4)
    return {'samples': len(ordered), 'min': round(ordered[0], 4), 'avg': round(sum(ordered) / len(ordered), 4),
            'p50': pct(50), 'p95': pct(95), 'p99': pct(99), 'max': round(ordered[-1], 4)}


def process_tree(root_pid):
    try:
        root = psutil.Process(root_pid)
        return [root, *root.children(recursive=True)]
    except psutil.Error:
        return []


def sample_tree(root_pid, stop_event, samples):
    def cpu_time(procs):
        total = 0.0
        for proc in procs:
            try:
                times = proc.cpu_times()
                total += times.user + times.system
            except psutil.Error:
                pass
        return total
    prev_cpu, prev_wall = cpu_time(process_tree(root_pid)), time.time()
    while not stop_event.is_set():
        time.sleep(0.5)
        current = process_tree(root_pid)
        if not current:
            continue
        now = time.time()
        cpu_now = cpu_time(current)
        elapsed = max(0.001, now - prev_wall)
        cpu_percent = max(0.0, (cpu_now - prev_cpu) / elapsed * 100.0)
        prev_cpu, prev_wall = cpu_now, now
        rss_mb = 0.0
        names = []
        for proc in current:
            try:
                rss_mb += proc.memory_info().rss / (1024 * 1024)
                names.append(proc.name())
            except psutil.Error:
                pass
        samples.append({'at': round(now, 3), 'process_count': len(current), 'rss_mb': round(rss_mb, 2),
                        'tree_cpu_percent': round(cpu_percent, 2), 'process_names': sorted(set(names))})


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--port', type=int, default=9224)
    ap.add_argument('--repeats', type=int, default=12)
    ap.add_argument('--backend-requests', type=int, default=25)
    args = ap.parse_args()
    runtime_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'logs' / 'native-runtime.json'
    runtime = json.loads(runtime_path.read_text(encoding='utf-8-sig'))
    exe = Path(runtime['executable'])
    receipt = {
        'kind': 'INSTALLED_PERFORMANCE',
        'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'installed_version': runtime.get('version'),
        'installed_exe': str(exe),
        'installed_exe_sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
        'runtime': {'pid': runtime.get('pid'), 'backendPort': runtime.get('backendPort'),
                    'backendInstance': runtime.get('backendInstance'), 'timestampUtc': runtime.get('timestampUtc')},
        'scope': 'Installed WebView2 renderer over CDP + authenticated native backend; no model inference.',
        'limitations': [
            'UI timings are measured inside the installed renderer with two requestAnimationFrame waits after a real feature open.',
            'Process tree RSS/CPU sampled from the actual installed Axx.exe tree (WebView2, backend, ai-memory) on this host.',
            'Not a GPU frame-time capture and not a provider billing measurement.',
        ],
    }
    samples = []
    stop_event = threading.Event()
    sampler = threading.Thread(target=sample_tree, args=(int(runtime['pid']), stop_event, samples), daemon=True)
    sampler.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{args.port}')
            page = next(p for ctx in browser.contexts for p in ctx.pages if 'Axx.html' in p.url)
            page.wait_for_function("() => window.Axx?.chatWorkspace?.ready && Axx.performance && Axx.companion", timeout=90000)
            saved = page.evaluate("() => ({view:Axx.companion.dock.selected||'', hidden:document.getElementById('panel')?.hidden !== false})")
            measurements = page.evaluate("""async ({repeats, backendRequests}) => {
              const frame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
              const percentile = (values, q) => { const s=[...values].sort((a,b)=>a-b); return s[Math.max(0, Math.ceil(q/100*s.length)-1)]; };
              const summarize = values => ({samples:values.length, min:+Math.min(...values).toFixed(4),
                avg:+(values.reduce((a,b)=>a+b,0)/values.length).toFixed(4), p50:+percentile(values,50).toFixed(4),
                p95:+percentile(values,95).toFixed(4), p99:+percentile(values,99).toFixed(4), max:+Math.max(...values).toFixed(4)});
              const ui = {};
              for (const id of ['settings','chat','ai']) {
                const values = []; let visibleCount = 0;
                for (let i=0;i<repeats;i++) {
                  const t0 = performance.now();
                  Axx.resident.summon(false); Axx.companion.openFeature(id);
                  await frame();
                  if (!document.getElementById('panel').hidden) visibleCount++;
                  values.push(performance.now() - t0);
                  Axx.app.closePanel(); await frame();
                }
                ui[id] = {...summarize(values), visible_all: visibleCount === repeats};
              }
              const hubValues = []; let hubVisible = 0;
              for (let i=0;i<Math.min(repeats,10);i++) {
                const t0 = performance.now();
                Axx.simplicity.open(); await frame();
                const hub = document.getElementById('simplicity-hub');
                if (hub && !hub.hidden) hubVisible++;
                hubValues.push(performance.now() - t0);
                Axx.app.closePanel(); await frame();
              }
              const backendValues = [];
              for (let i=0;i<backendRequests;i++) {
                const t0 = performance.now();
                await Axx.backendRequest('GET', '/axx-api/status');
                backendValues.push(performance.now() - t0);
              }
              const nav = performance.getEntriesByType('navigation')[0];
              const status = Axx.performance.getStatus?.() || null;
              return {
                ui_open_ms: ui,
                simplicity_hub_open_ms: {...summarize(hubValues), visible_all: hubVisible === hubValues.length},
                backend_status_ms: summarize(backendValues),
                navigation: nav ? {dom_content_loaded_ms: +nav.domContentLoadedEventEnd.toFixed(2),
                  load_event_ms: +nav.loadEventEnd.toFixed(2), transfer_size: nav.transferSize,
                  decoded_body_size: nav.decodedBodySize} : null,
                performance_status: status,
                viewport: {width: innerWidth, height: innerHeight, dpr: devicePixelRatio},
              };
            }""", {'repeats': args.repeats, 'backendRequests': args.backend_requests})
            # Restore the owner's previous view/panel state.
            try:
                page.evaluate("""async saved => {
                  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
                  if (saved.view) { Axx.resident.summon(false); Axx.companion.openFeature(saved.view); }
                  await frame();
                  if (saved.hidden) Axx.app.closePanel();
                }""", saved)
            except Exception as exc:
                receipt['restore_warning'] = str(exc)[:200]
            browser.close()
        receipt['measurements'] = measurements
    finally:
        stop_event.set()
        sampler.join(timeout=3)
    if samples:
        rss = [s['rss_mb'] for s in samples]
        cpus = [s['tree_cpu_percent'] for s in samples]
        counts = [s['process_count'] for s in samples]
        receipt['process_tree'] = {
            'samples': len(samples),
            'logical_cpu_count': psutil.cpu_count(),
            'process_count_avg': round(sum(counts) / len(counts), 2),
            'process_count_max': max(counts),
            'rss_mb_avg': round(sum(rss) / len(rss), 2),
            'rss_mb_peak': round(max(rss), 2),
            'tree_cpu_percent_avg': round(sum(cpus) / len(cpus), 2),
            'tree_cpu_percent_peak': round(max(cpus), 2),
            'process_names': samples[-1].get('process_names'),
        }
    # The tree includes Axx.exe plus its installed backend/WebView2 workers and
    # configured child runtimes (TTS/gateway/AX Connect), so expose the breakdown.
    breakdown = []
    for proc in process_tree(int(runtime['pid'])):
        try:
            breakdown.append({'pid': proc.pid, 'name': proc.name(),
                              'rss_mb': round(proc.memory_info().rss / (1024 * 1024), 2)})
        except psutil.Error:
            pass
    breakdown.sort(key=lambda item: -item['rss_mb'])
    receipt['process_tree_breakdown'] = breakdown
    receipt['process_tree_scope_note'] = (
        'Aggregate covers the complete installed Axx.exe process tree: renderer/WebView2, backend workers, '
        'ai-memory, gateway and configured AX Connect/TTS child runtimes. Values are current process RSS, not GPU VRAM.'
    )
    receipt['completed_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    receipt['result'] = 'PASS' if 'measurements' in receipt and receipt['measurements'].get('ui_open_ms', {}).get('settings', {}).get('visible_all') else 'FAIL'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    summary = {'result': receipt['result'], 'output': str(args.output),
               'ui': {k: v.get('p95') for k, v in receipt.get('measurements', {}).get('ui_open_ms', {}).items()},
               'hub_p95': receipt.get('measurements', {}).get('simplicity_hub_open_ms', {}).get('p95'),
               'backend_p95': receipt.get('measurements', {}).get('backend_status_ms', {}).get('p95'),
               'rss_peak_mb': receipt.get('process_tree', {}).get('rss_mb_peak')}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if receipt['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
