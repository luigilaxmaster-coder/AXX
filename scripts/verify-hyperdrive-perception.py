"""Window-only native smoke test and separate synthetic semantic-stage timing.

Run python scripts/verify-hyperdrive-perception.py --native on Windows.
The WPF fixture never receives simulated input. No screenshots or titles are logged.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.agents import scene


def synthetic():
    grant = dict(window_id=1, pid=2, birth='x')
    observed = dict(observation_id='first', window_bounds=dict(x=-600, y=0, width=1200, height=720),
                    monitors=[dict(x=-1000, y=0, width=1000, height=900), dict(x=0, y=0, width=1200, height=1000)],
                    controls=[dict(control_id=str(i), name='Status', enabled=True,
                                   bounds=dict(x=-580+(i % 10)*115, y=10+(i//10)*70, width=110, height=68))
                              for i in range(90)])
    last = scene.build(observed, grant, None, 100)
    times = []
    for i in range(220):
        observed['observation_id'] = str(i)
        observed['controls'][6]['name'] = str(i)
        start = time.perf_counter()
        last = scene.build(observed, grant, last, 101+i)
        times.append((time.perf_counter()-start)*1000)
        if last['transition']['counts']['changed'] != 1 or last['coverage']['truncated']:
            raise RuntimeError('Unexpected change or incomplete semantic coverage')
    return dict(samples=200, nodes=len(last['nodes']), median_ms=statistics.median(times[20:]),
                p95_ms=sorted(times[20:])[189])


def native(root):
    from backend.actions import windows_automation as uia
    from backend.actions.uia_resident_pool import shutdown_resident_uia_pool
    from backend.sentinel import SentinelService

    csc = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    references = ['/reference:' + str(csc.parent / 'WPF' / (name + '.dll')) for name in
                  ('PresentationFramework', 'PresentationCore', 'WindowsBase', 'UIAutomationTypes')]
    exe = root / 'SentinelWindow.exe'
    signal = root / 'status.txt'
    subprocess.run([str(csc), '/nologo', '/target:winexe', '/out:' + str(exe),
                    '/reference:' + str(csc.parent / 'System.Xaml.dll'), *references,
                    str(ROOT / 'scripts/fixtures/SentinelWindow.cs')], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    old_mode = os.environ.get('AXX_UIA_RESIDENT_POOL')
    child = subprocess.Popen([str(exe), str(signal), '--protected'], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(120):
            target = next((w for w in uia.list_windows() if w['pid'] == child.pid
                           and w['title'] == 'AXX Sentinel acceptance source'), None)
            if target:
                break
            if child.poll() is not None:
                raise RuntimeError('Owned window exited before discovery')
            time.sleep(.1)
        if not target:
            raise RuntimeError('Owned WPF window unavailable')
        grant = dict(window_id=target['window_id'], pid=child.pid, cancel=threading.Event(),
                     birth=SentinelService._identity(target['window_id'], child.pid))
        previous = {'0': None, '1': None}
        samples = []
        for i in range(6):
            label = 'Lote actualizado ' + str(17 + i)
            signal.write_text(label, encoding='utf-8')
            time.sleep(.35)
            sample = {}
            for mode in (('0', '1') if i % 2 == 0 else ('1', '0')):
                os.environ['AXX_UIA_RESIDENT_POOL'] = mode
                start = time.perf_counter()
                observed = SentinelService._observe(grant)
                current = scene.build(observed, grant, previous[mode], round(time.time()*1000))
                elapsed = round((time.perf_counter()-start)*1000, 3)
                worker = observed['timings_ms'].get('worker_stages', {})
                if ('pool_ipc_ms' in worker) != (mode == '1'):
                    raise RuntimeError('Expected worker path did not run')
                for row in (observed, current):
                    serialized = json.dumps(row, ensure_ascii=False)
                    if any(marker in serialized for marker in ('PROTECTED_TEST_LABEL', 'EXCLUDED_9F07_SECRET')):
                        raise RuntimeError('Window or password isolation failed')
                    if label not in serialized:
                        raise RuntimeError('Expected status unavailable')
                if not current['window']['visible_regions'] or not SentinelService._geometry_matches(current):
                    raise RuntimeError('Geometry could not be revalidated')
                if previous[mode] and (not any(current['transition']['counts'].values())
                                       or current['scene_id'] == previous[mode]['scene_id']):
                    raise RuntimeError('Expected fresh semantic change')
                previous[mode] = current
                sample['resident_ms' if mode == '1' else 'one_shot_ms'] = elapsed
            if previous['0']['semantic_sha256'] != previous['1']['semantic_sha256']:
                raise RuntimeError('UIA semantic mismatch between workers')
            sample['displays'] = len(current['window']['visible_regions'])
            samples.append(sample)

        # A new worker must be killable even during PowerShell startup.
        shutdown_resident_uia_pool()
        cancellation = threading.Event()
        timer = threading.Timer(.08, cancellation.set)
        start = time.perf_counter()
        timer.start()
        try:
            uia.capture_window(grant['window_id'], grant['pid'], grant['birth'], cancelled=cancellation)
        except ValueError as exc:
            if not cancellation.is_set() or 'cancelada' not in str(exc):
                raise
        else:
            raise RuntimeError('Cancelled capture returned a result')
        finally:
            timer.cancel()
        cancellation_ms = (time.perf_counter() - start)*1000
        return {'paired_semantic_matches': len(samples), 'samples': samples,
                'one_shot_warm_median_ms': statistics.median(s['one_shot_ms'] for s in samples[1:]),
                'resident_warm_median_ms': statistics.median(s['resident_ms'] for s in samples[1:]),
                'cancel_at_80ms_returned_ms': round(cancellation_ms, 3)}
    finally:
        shutdown_resident_uia_pool()
        if old_mode is None:
            os.environ.pop('AXX_UIA_RESIDENT_POOL', None)
        else:
            os.environ['AXX_UIA_RESIDENT_POOL'] = old_mode
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    args = parser.parse_args()
    report = {'synthetic_scene_stage': synthetic()}
    if args.native:
        with tempfile.TemporaryDirectory() as folder:
            report['native_owned_wpf_samples'] = native(Path(folder))
    print(json.dumps(report, indent=2))
