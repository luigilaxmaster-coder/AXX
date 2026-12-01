"""Bounded resident PowerShell UIA/Capture worker pool for Sentinel.

Eliminates per-call PowerShell startup + C# Add-Type compilation (~3.1s/call)
for read-only observations while preserving strict process recycling, timeout
kills, cancellation, and clean shutdown on revocation. Mutations never use this pool.
"""
from __future__ import annotations

import atexit
import base64
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
from typing import Any

MAX_POOL_SIZE = 2
MAX_REQUESTS_PER_WORKER = 200
IDLE_TTL_SECONDS = 120.0
READ_ONLY_RESIDENT_OPS = frozenset({'ping', 'capture', 'read_content'})


class _ResidentWorker:
    def __init__(self, executable: Path, script: Path):
        loader = '& ([scriptblock]::Create([IO.File]::ReadAllText($env:AXX_UIA_RESIDENT_WORKER, [Text.Encoding]::UTF8)))'
        encoded = base64.b64encode(loader.encode('utf-16-le')).decode('ascii')
        runtime_names = {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PSMODULEPATH'}
        env = {k: v for k, v in os.environ.items() if k.upper() in runtime_names}
        env['AXX_UIA_RESIDENT_WORKER'] = str(script.resolve())
        t0 = time.perf_counter()
        self.proc = subprocess.Popen(
            [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-MTA', '-EncodedCommand', encoded],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            env=env,
        )
        ready_line = self._readline_timeout(15.0)
        if not ready_line:
            self.kill()
            raise RuntimeError('Resident UIA worker failed to start')
        meta = json.loads(ready_line)
        if not meta.get('ready'):
            self.kill()
            raise RuntimeError('Resident UIA worker returned invalid ready handshake')
        self.startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.requests_served = 0
        self.last_used = time.monotonic()

    def _readline_timeout(self, timeout_s: float) -> str:
        result: list[bytes] = []

        def _reader():
            try:
                line = self.proc.stdout.readline()
                result.append(line)
            except Exception:
                result.append(b'')

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=timeout_s)
        if t.is_alive():
            self.kill()
            raise TimeoutError('Resident UIA worker timed out')
        return (result[0] if result else b'').decode('utf-8', errors='replace').strip()

    def is_healthy(self) -> bool:
        if self.proc.poll() is not None:
            return False
        if self.requests_served >= MAX_REQUESTS_PER_WORKER:
            return False
        if time.monotonic() - self.last_used > IDLE_TTL_SECONDS:
            return False
        return True

    def execute(self, payload: dict[str, Any], timeout_s: float = 10.0) -> dict[str, Any]:
        t0 = time.perf_counter()
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        self.proc.stdin.write(encoded)
        self.proc.stdin.flush()
        raw = self._readline_timeout(timeout_s)
        ipc_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.requests_served += 1
        self.last_used = time.monotonic()
        if not raw:
            self.kill()
            raise RuntimeError('Resident UIA worker returned empty response')
        data = json.loads(raw)
        if isinstance(data, dict):
            timings = data.setdefault('worker_timings_ms', {})
            timings['pool_ipc_ms'] = ipc_ms
            timings['worker_requests_served'] = self.requests_served
            timings['worker_startup_ms'] = self.startup_ms
        return data

    def kill(self):
        try:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=2)
        except Exception:
            pass


class ResidentUIAPool:
    def __init__(self, max_workers: int = MAX_POOL_SIZE):
        self.max_workers = max(1, min(max_workers, 4))
        self._pool: queue.LifoQueue[_ResidentWorker] = queue.LifoQueue(maxsize=self.max_workers)
        self._lock = threading.Lock()
        self._closed = False
        self._executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        self._script = Path(__file__).with_name('uia_resident_worker.ps1')

    def _acquire(self) -> tuple[_ResidentWorker, bool]:
        while True:
            try:
                worker = self._pool.get_nowait()
            except queue.Empty:
                return _ResidentWorker(self._executable, self._script), False
            if worker.is_healthy():
                return worker, True
            worker.kill()

    def _release(self, worker: _ResidentWorker):
        if self._closed or not worker.is_healthy():
            worker.kill()
            return
        try:
            self._pool.put_nowait(worker)
        except queue.Full:
            worker.kill()

    def execute(self, payload: dict[str, Any], *, timeout_s: float = 10.0) -> dict[str, Any]:
        if os.name != 'nt':
            raise ValueError('Resident UIA pool requires Windows')
        op = payload.get('operation')
        if op not in READ_ONLY_RESIDENT_OPS:
            raise ValueError(f'Operation {op!r} is not permitted on resident read-only pool')
        t_wait = time.perf_counter()
        worker, reused = self._acquire()
        wait_ms = round((time.perf_counter() - t_wait) * 1000.0, 2)
        try:
            res = worker.execute(payload, timeout_s=timeout_s)
            if isinstance(res, dict):
                res.setdefault('worker_timings_ms', {})['pool_acquire_ms'] = wait_ms
                res['worker_reused'] = reused
            self._release(worker)
            return res
        except Exception:
            worker.kill()
            raise

    def shutdown(self):
        self._closed = True
        while True:
            try:
                w = self._pool.get_nowait()
            except queue.Empty:
                break
            w.kill()


_DEFAULT_POOL: ResidentUIAPool | None = None
_POOL_LOCK = threading.Lock()


def get_resident_uia_pool() -> ResidentUIAPool:
    global _DEFAULT_POOL
    with _POOL_LOCK:
        if _DEFAULT_POOL is None:
            _DEFAULT_POOL = ResidentUIAPool()
            atexit.register(_DEFAULT_POOL.shutdown)
        return _DEFAULT_POOL


def shutdown_resident_uia_pool():
    global _DEFAULT_POOL
    with _POOL_LOCK:
        if _DEFAULT_POOL is not None:
            _DEFAULT_POOL.shutdown()
            _DEFAULT_POOL = None
