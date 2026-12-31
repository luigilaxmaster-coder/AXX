"""Bounded resident PowerShell UIA/Capture worker pool for Sentinel.

Amortizes PowerShell startup and C# Add-Type compilation
for read-only observations while preserving strict process recycling, timeout
kills, cancellation, and clean shutdown on revocation. Mutations never use this pool.
"""
from __future__ import annotations

import atexit
import base64
import json
import math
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
READ_ONLY_RESIDENT_OPS = frozenset({'ping', 'capture', 'read_content', 'inspect', 'locate_tabs', 'find_named', 'focused_edit'})
MAX_RESPONSE_BYTES = 512 * 1024


def _check_cancelled(cancelled):
    if cancelled is not None and cancelled.is_set():
        raise ValueError('UI Automation cancelada durante la lectura residente.')


class _Cancellation:
    def __init__(self, closing, caller):
        self.closing = closing
        self.caller = caller

    def is_set(self):
        return self.closing.is_set() or (self.caller is not None and self.caller.is_set())


class _ResidentWorker:
    def __init__(self, executable: Path, script: Path, startup_timeout: float, cancelled=None):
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
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            env=env,
        )
        try:
            meta = json.loads(self._exchange(t0 + startup_timeout, cancelled))
            if not isinstance(meta, dict) or meta.get('ready') is not True:
                raise RuntimeError('Resident UIA worker returned invalid ready handshake')
        except Exception:
            self.kill()
            raise
        self.startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.requests_served = 0
        self.last_used = time.monotonic()

    def _exchange(self, deadline: float, cancelled, request: bytes | None = None) -> str:
        """Keep both pipe operations within the same deadline, including startup."""
        result: list[bytes] = []

        def _reader():
            try:
                if request is not None:
                    self.proc.stdin.write(request)
                    self.proc.stdin.flush()
                line = self.proc.stdout.readline(MAX_RESPONSE_BYTES + 3)
                result.append(line)
            except Exception:
                result.append(b'')

        _check_cancelled(cancelled)
        t = threading.Thread(target=_reader, daemon=True, name='axx-uia-pipe')
        t.start()
        while t.is_alive():
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise TimeoutError('Resident UIA worker timed out')
            _check_cancelled(cancelled)
            t.join(timeout=min(remaining, .02) if cancelled is not None else remaining)
        _check_cancelled(cancelled)
        raw = result[0] if result else b''
        if len(raw.rstrip(b'\r\n')) > MAX_RESPONSE_BYTES:
            self.kill()
            raise ValueError('La respuesta de UI Automation excede el límite.')
        if not raw.endswith(b'\n'):
            raise RuntimeError('Resident UIA channel was closed')
        return raw.decode('utf-8').strip()

    def is_healthy(self) -> bool:
        if self.proc.poll() is not None:
            return False
        if self.requests_served >= MAX_REQUESTS_PER_WORKER:
            return False
        if time.monotonic() - self.last_used > IDLE_TTL_SECONDS:
            return False
        return True

    def execute(self, payload: dict[str, Any], timeout_s: float = 10.0, cancelled=None) -> dict[str, Any]:
        t0 = time.perf_counter()
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        raw = self._exchange(t0 + timeout_s, cancelled, encoded)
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
        except (OSError, subprocess.TimeoutExpired):
            if self.proc.poll() is None:
                return  # Closing a pipe while the worker is alive can block the cancellation path.
        for stream in (self.proc.stdin, self.proc.stdout):
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass


class ResidentUIAPool:
    def __init__(self, max_workers: int = MAX_POOL_SIZE):
        self.max_workers = max(1, min(max_workers, 4))
        self._pool: queue.LifoQueue[_ResidentWorker] = queue.LifoQueue(maxsize=self.max_workers)
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(self.max_workers)
        self._closing = threading.Event()
        self._idle_timer = None
        self._executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        self._script = Path(__file__).with_name('uia_resident_worker.ps1')

    def _acquire(self, deadline: float, cancelled=None) -> tuple[_ResidentWorker, bool]:
        while True:
            _check_cancelled(cancelled)
            try:
                with self._lock:
                    worker = self._pool.get_nowait()
            except queue.Empty:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    raise TimeoutError('Resident UIA acquisition exceeded the request deadline')
                return _ResidentWorker(self._executable, self._script, min(remaining, 15.0), cancelled), False
            if worker.is_healthy():
                return worker, True
            worker.kill()

    def _release(self, worker: _ResidentWorker):
        with self._lock:
            if not self._closing.is_set() and worker.is_healthy():
                try:
                    self._pool.put_nowait(worker)
                    if self._idle_timer is None:
                        self._schedule_reaping(IDLE_TTL_SECONDS)
                    return
                except queue.Full:
                    pass
        worker.kill()

    def _schedule_reaping(self, delay):
        self._idle_timer = threading.Timer(max(.01, delay), self._reap_idle)
        self._idle_timer.daemon = True
        self._idle_timer.start()

    def _reap_idle(self):
        # Do not leave idle PowerShell processes resident until the next request.
        expired, live = [], []
        with self._lock:
            self._idle_timer = None
            while True:
                try:
                    worker = self._pool.get_nowait()
                except queue.Empty:
                    break
                (live if worker.is_healthy() and not self._closing.is_set() else expired).append(worker)
            for worker in reversed(live):
                self._pool.put_nowait(worker)
            if live:
                self._schedule_reaping(min(w.last_used for w in live) + IDLE_TTL_SECONDS - time.monotonic())
        for worker in expired:
            worker.kill()

    def execute(self, payload: dict[str, Any], *, timeout_s: float = 10.0, cancelled=None) -> dict[str, Any]:
        if os.name != 'nt':
            raise ValueError('Resident UIA pool requires Windows')
        if type(timeout_s) not in (int, float) or not math.isfinite(timeout_s) or not 0 < timeout_s <= 60:
            raise ValueError('Invalid resident UIA timeout')
        op = payload.get('operation')
        if op not in READ_ONLY_RESIDENT_OPS:
            raise ValueError(f'Operation {op!r} is not permitted on resident read-only pool')
        cancelled = _Cancellation(self._closing, cancelled)
        t_wait = time.perf_counter()
        while True:
            _check_cancelled(cancelled)
            remaining = t_wait + timeout_s - time.perf_counter()
            if remaining <= 0:
                raise TimeoutError('Resident UIA worker capacity exhausted')
            if self._slots.acquire(timeout=min(remaining, .02) if cancelled is not None else remaining):
                break
        worker = None
        try:
            _check_cancelled(cancelled)
            worker, reused = self._acquire(t_wait + timeout_s, cancelled)
            _check_cancelled(cancelled)
            elapsed = time.perf_counter() - t_wait
            remaining = timeout_s - elapsed
            if remaining <= 0:
                raise TimeoutError('Resident UIA acquisition exceeded the request deadline')
            res = worker.execute(payload, timeout_s=remaining, cancelled=cancelled)
            _check_cancelled(cancelled)
            if isinstance(res, dict):
                res.setdefault('worker_timings_ms', {})['pool_acquire_ms'] = round(elapsed * 1000, 2)
                res['worker_reused'] = reused
            self._release(worker)
            return res
        except Exception:
            if worker is not None:
                worker.kill()
            raise
        finally:
            self._slots.release()

    def shutdown(self):
        with self._lock:
            self._closing.set()
            if self._idle_timer:
                self._idle_timer.cancel()
                self._idle_timer = None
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
        return _DEFAULT_POOL


def shutdown_resident_uia_pool():
    global _DEFAULT_POOL
    with _POOL_LOCK:
        if _DEFAULT_POOL is not None:
            _DEFAULT_POOL.shutdown()
            _DEFAULT_POOL = None


atexit.register(shutdown_resident_uia_pool)
