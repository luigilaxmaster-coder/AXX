"""Measure local ASR worker lifecycle: lazy status, warm RSS, idle release."""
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
from backend.speech.offline_asr import OfflineTranscriptionService


def workers():
    rows = []
    try:
        me = psutil.Process()
        for proc in [me, *me.children(recursive=True)]:
            try:
                cmd = ' '.join(proc.cmdline())
                if '--transcribe-worker' in cmd:
                    rows.append({'pid': proc.pid, 'rss_mb': round(proc.memory_info().rss / 1048576, 2), 'name': proc.name()})
            except (psutil.Error, OSError):
                pass
    except psutil.Error:
        pass
    return rows


def wait(predicate, timeout, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def main():
    receipt = {'kind': 'ASR_RESOURCE_LIFECYCLE', 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    with tempfile.TemporaryDirectory(prefix='asr-measure-') as tmp:
        service = OfflineTranscriptionService(Path(tmp))
        service._idle_timeout = 60
        status = service.status()
        receipt['model'] = status.get('model')
        receipt['available'] = status.get('available')
        receipt['lazy_status'] = {'worker_active': status.get('worker_active'), 'worker_processes': workers(),
                                  'idle_release_seconds': status.get('idle_release_seconds')}
        try:
            service.warm()
            t0 = time.monotonic()
            warmed = wait(lambda: bool(service._worker) and not service._io_lock.locked() and service._worker[0].poll() is None, 120)
            procs = workers()
            receipt['warm_worker'] = {'ready': bool(warmed), 'elapsed_ms': round((time.monotonic() - t0) * 1000, 1),
                                      'worker_processes': procs, 'rss_mb': round(sum(p['rss_mb'] for p in procs), 2),
                                      'status': {k: service.status().get(k) for k in ('worker_active', 'worker_pid', 'idle_release_seconds', 'available')}}
            if warmed:
                t1 = time.monotonic()
                service._idle_timeout = 1.0
                service._touch_worker()
                released = wait(lambda: service._worker is None, 8)
                receipt['idle_release'] = {'timeout_seconds': 1.0, 'released': bool(released),
                                           'elapsed_ms': round((time.monotonic() - t1) * 1000, 1),
                                           'worker_processes_after': workers(), 'status_worker_active': service.status().get('worker_active')}
        finally:
            service.close()
            receipt['after_close'] = {'worker_processes': workers()}
    receipt['completed_utc'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    ok = bool(receipt.get('lazy_status', {}).get('worker_active') is False
              and not receipt.get('lazy_status', {}).get('worker_processes')
              and receipt.get('warm_worker', {}).get('ready') is True
              and receipt.get('idle_release', {}).get('released') is True
              and not receipt.get('after_close', {}).get('worker_processes'))
    receipt['result'] = 'PASS' if ok else 'FAIL'
    out = ROOT / 'build/presence-0.36.0-asr/ASR_RESOURCES.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False)[:1800])
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
