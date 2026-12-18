"""Measure the MOSS TTS lifecycle on the real local engine without touching user data.

Baseline reference: installed performance run (build 5) showed a 1.63 GB MOSS
worker after UI startup. Candidate phases: lazy listing, explicit prepare,
idle release, cancel during model load, and Piper light alternative.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.speech.moss_tts import MossSpeechService
from backend.speech.piper_tts import PiperSpeechService


def worker_processes():
    rows = []
    try:
        me = psutil.Process()
        for proc in [me, *me.children(recursive=True)]:
            try:
                cmd = ' '.join(proc.cmdline())
                if 'moss_worker.py' in cmd:
                    rows.append({'pid': proc.pid, 'rss_mb': round(proc.memory_info().rss / 1048576, 2), 'name': proc.name()})
            except (psutil.Error, OSError):
                pass
    except psutil.Error:
        pass
    return rows


def wait_until(predicate, timeout, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def main():
    real_voices = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'speech' / 'voices'
    receipt = {'kind': 'MOSS_RESOURCE_LIFECYCLE', 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    perf_path = ROOT / 'build/presence-0.36.0-performance/INSTALLED_PERFORMANCE.json'
    if perf_path.is_file():
        perf = json.loads(perf_path.read_text(encoding='utf-8'))
        breakdown = perf.get('process_tree_breakdown') or []
        receipt['baseline_installed_build5'] = {
            'source': str(perf_path),
            'rss_peak_mb': (perf.get('process_tree') or {}).get('rss_mb_peak'),
            'python_worker_mb': max((b.get('rss_mb', 0) for b in breakdown if b.get('name') == 'python.exe'), default=None),
            'process_names': (perf.get('process_tree') or {}).get('process_names'),
        }
    with tempfile.TemporaryDirectory(prefix='moss-measure-') as tmp:
        temp = Path(tmp)
        service = MossSpeechService(temp)
        service._idle_timeout = 120
        if real_voices.is_dir():
            service.personal_samples = real_voices  # read-only: preserve user's selected voice
        voices = service.voices()
        selected = next((v['name'] for v in voices if v['name'] == 'moss:axx-morcito'), voices[0]['name'] if voices else None)
        status = service.status()
        receipt['available'] = service.available
        receipt['selected_voice'] = selected
        receipt['voice_count'] = len(voices)
        receipt['lazy_listing'] = {'worker_active': status.get('worker_active'), 'worker_processes': worker_processes(),
                                   'idle_release_seconds': status.get('idle_release_seconds'),
                                   'read_only_personal_voices': bool(real_voices.is_dir())}
        real_axx = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx'
        piper_arg = real_axx if (real_axx / 'speech' / 'piper' / 'models').is_dir() else temp
        piper = PiperSpeechService(piper_arg)
        try:
            piper_voices = piper.voices() if hasattr(piper, 'voices') else []
            receipt['light_alternative'] = {'engine': 'piper-onnx', 'available': bool(piper._models()) if hasattr(piper, '_models') else piper.available,
                                            'voices': [v['name'] for v in (piper_voices if isinstance(piper_voices, list) else [])] or sorted((piper._models() if hasattr(piper, '_models') else {}).keys()),
                                            'models_dir': str(piper.models) if piper_arg == real_axx else 'temp',
                                            'moss_workers_spawned': len(worker_processes())}
        finally:
            piper.close()
        try:
            if selected and service.available:
                t0 = time.monotonic()
                service.prepare({'voice': selected})
                ready = wait_until(lambda: selected in service.status().get('prepared_voices', []), 150)
                elapsed = round((time.monotonic() - t0) * 1000, 1)
                procs = worker_processes()
                receipt['explicit_prepare'] = {
                    'ready': bool(ready), 'elapsed_ms': elapsed,
                    'worker_processes': procs, 'rss_mb': round(sum(p['rss_mb'] for p in procs), 2),
                    'status': {k: service.status().get(k) for k in ('worker_active', 'worker_pid', 'prepared_voices', 'idle_release_seconds')},
                }
                # Idle release: shorten timeout for the measurement and re-arm.
                if ready and service._worker:
                    t1 = time.monotonic()
                    service._idle_timeout = 1.0
                    service._touch_worker()
                    released = wait_until(lambda: service._worker is None, 6)
                    receipt['idle_release'] = {
                        'timeout_seconds': 1.0, 'released': bool(released),
                        'elapsed_ms': round((time.monotonic() - t1) * 1000, 1),
                        'worker_processes_after': worker_processes(),
                        'status_worker_active': service.status().get('worker_active'),
                    }
                # Cancel during a fresh model load.
                if ready:
                    t2 = time.monotonic()
                    service.prepare({'voice': selected})  # worker was released; starts a fresh load
                    started = wait_until(lambda: service._starting or bool(service._worker), 5, 0.01)
                    time.sleep(0.4)
                    cancelled = service.cancel_active()
                    gone = wait_until(lambda: service._worker is None and not service._starting, 6)
                    receipt['cancel_during_load'] = {
                        'load_started': bool(started), 'cancel_returned': cancelled,
                        'released': bool(gone), 'elapsed_ms': round((time.monotonic() - t2) * 1000, 1),
                        'worker_processes_after': worker_processes(),
                    }
            else:
                receipt['explicit_prepare'] = {'skipped': 'MOSS engine unavailable'}
        finally:
            service.close()
            receipt['after_close'] = {'worker_processes': worker_processes()}
    receipt['completed_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    ok = bool(receipt.get('lazy_listing', {}).get('worker_active') is False
              and receipt.get('explicit_prepare', {}).get('ready') is True
              and receipt.get('idle_release', {}).get('released') is True
              and receipt.get('cancel_during_load', {}).get('released') is True
              and not receipt.get('after_close', {}).get('worker_processes'))
    receipt['result'] = 'PASS' if ok else 'FAIL'
    out = ROOT / 'build/presence-0.36.0-moss/MOSS_RESOURCES.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: receipt.get(k) for k in ('result', 'available', 'selected_voice', 'baseline_installed_build5', 'lazy_listing', 'explicit_prepare', 'idle_release', 'cancel_during_load', 'light_alternative', 'after_close')}, ensure_ascii=False)[:2200])
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
