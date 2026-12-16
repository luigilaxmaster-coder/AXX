"""Exclusive local coordination for mutually exclusive AXX operations.

Locks are backed by OS-level file guards so a dead process releases them
automatically. Metadata records owner, run_id, PID, process identity, revision,
heartbeat and acquired resources. A TTL/heartbeat mismatch is reported as
stale for diagnostics but never used by itself to steal a lock: if the recorded
owner process identity is still alive the acquisition is refused.
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
import uuid

try:
    import psutil
except ImportError:  # pragma: no cover - psutil is part of the runtime requirements
    psutil = None

OPERATIONS = {
    'build': ('delivery',),
    'publish': ('delivery', 'release'),
    'install': ('installed-app', 'runtime'),
    'acceptance': ('runtime',),
    'recording': ('runtime',),
}
RESOURCE_DESCRIPTIONS = {
    'delivery': 'Build/installer delivery lock compatible with build/.windows-delivery.lock',
    'release': 'GitHub release publication',
    'installed-app': 'Installed Axx application under %LOCALAPPDATA%\\Programs\\Axx',
    'runtime': 'Axx.exe, user profile and loopback backend ports',
}
DEFAULT_TTL = {'build': 3600, 'publish': 1800}
DEFAULT_TTL_SECONDS = 300


class CoordinationError(RuntimeError):
    """Raised when coordination metadata or a lock cannot be used safely."""


class LockBusy(CoordinationError):
    """Raised when a required resource is owned by another live operation."""

    def __init__(self, message, holders=None):
        super().__init__(message)
        self.holders = list(holders or [])


def repo_root_from(module_file) -> Path:
    return Path(module_file).resolve().parents[2]


def default_owner() -> str:
    user = os.environ.get('AXX_COORDINATION_OWNER') or getpass.getuser()
    host = socket.gethostname()
    session = os.environ.get('OPENCODE_SESSION_ID')
    return f'{user}@{host}' + (f'/{session}' if session else '')


def git_revision(root) -> str:
    try:
        result = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                                capture_output=True, text=True, timeout=10)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return 'unknown'


def process_identity(pid=None):
    pid = os.getpid() if pid is None else int(pid)
    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            cmdline = proc.cmdline()
            return {'pid': pid, 'name': proc.name(), 'exe': str(Path(proc.exe()).resolve()),
                    'cmdline_sha256': hashlib.sha256(
                        json.dumps(cmdline, ensure_ascii=False).encode('utf-8')).hexdigest(),
                    'create_time': proc.create_time()}
        except (psutil.Error, OSError):
            pass
    return {'pid': pid, 'name': None, 'exe': None, 'cmdline_sha256': None, 'create_time': None}


def _identity_alive(identity) -> bool:
    if not isinstance(identity, dict):
        return True
    pid = identity.get('pid')
    if type(pid) is not int or pid <= 0:
        return False
    if psutil is not None:
        try:
            proc = psutil.Process(pid)
            if not proc.is_running():
                return False
            expected_create = identity.get('create_time')
            if expected_create is not None and abs(proc.create_time() - float(expected_create)) > 1.0:
                return False
            expected_exe = identity.get('exe')
            if expected_exe:
                if os.path.normcase(str(Path(proc.exe()).resolve())) != os.path.normcase(
                        str(Path(expected_exe).resolve())):
                    return False
            return True
        except psutil.NoSuchProcess:
            return False
        except (psutil.Error, OSError):
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def record_owner_alive(record) -> bool:
    if not isinstance(record, dict):
        return False
    identity = record.get('identity')
    if isinstance(identity, dict) and identity.get('pid'):
        return _identity_alive(identity)
    pid = record.get('pid')
    if type(pid) is int and pid > 0:
        if psutil is not None:
            try:
                return psutil.Process(pid).is_running()
            except (psutil.Error, OSError):
                return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    return False


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None


def _atomic_write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True), encoding='utf-8')
    os.replace(tmp, path)


class _FileGuard:
    """Cross-platform OS byte-range lock held for the lifetime of the process."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.fd = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        except OSError:
            return False
        try:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b'\0')
            os.lseek(fd, 0, os.SEEK_SET)
            if os.name == 'nt':
                import msvcrt
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                except OSError:
                    os.close(fd)
                    return False
            else:
                import fcntl
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    os.close(fd)
                    return False
            self.fd = fd
            return True
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise

    def release(self):
        if self.fd is None:
            return
        try:
            os.lseek(self.fd, 0, os.SEEK_SET)
            if os.name == 'nt':
                import msvcrt
                try:
                    msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            else:
                import fcntl
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            os.close(self.fd)
            self.fd = None


class _DeliveryGuard:
    """Exclusive lock on build/.windows-delivery.lock compatible with build-windows.ps1."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._file_guard = None
        self.handle = None
        self._kernel32 = None
        self._close_handle = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            self._file_guard = _FileGuard(self.path)
            return self._file_guard.acquire()
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        create_file = kernel32.CreateFileW
        create_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        create_file.restype = wintypes.HANDLE
        generic_read, generic_write = 0x80000000, 0x40000000
        open_always, normal = 4, 0x80
        invalid = wintypes.HANDLE(-1).value
        handle = create_file(str(self.path), generic_read | generic_write, 0, None,
                             open_always, normal, None)
        if handle == invalid:
            return False
        self.handle = handle
        self._kernel32 = kernel32
        self._close_handle = kernel32.CloseHandle
        return True

    def release(self):
        if self._file_guard is not None:
            self._file_guard.release()
            self._file_guard = None
        if self.handle is not None and self._close_handle is not None:
            self._close_handle(self.handle)
        self.handle = None


def _resource_dir(root: Path) -> Path:
    return Path(root).resolve() / 'build' / 'coordination' / 'resources'


def _probe_guard(path: Path) -> bool:
    guard = _FileGuard(path)
    ok = guard.acquire()
    if ok:
        guard.release()
    return ok


class OperationLock:
    """Context manager holding all resource locks required by an operation."""

    def __init__(self, root=None, operation='acceptance', *, owner=None, run_id=None,
                 revision=None, ttl_seconds=None, resources=None):
        if operation not in OPERATIONS:
            raise ValueError(f'Unknown coordination operation: {operation}')
        self.root = Path(root).resolve() if root is not None else repo_root_from(__file__)
        self.operation = operation
        self.owner = owner or default_owner()
        self.run_id = run_id or uuid.uuid4().hex
        self.revision = revision or git_revision(self.root)
        self.ttl_seconds = int(ttl_seconds if ttl_seconds is not None
                               else DEFAULT_TTL.get(operation, DEFAULT_TTL_SECONDS))
        self.resources = tuple(sorted(resources or OPERATIONS[operation]))
        self.identity = process_identity()
        self.records = {}
        self.record = {}
        self._guards = []
        self._delivery_guard = None
        self._heartbeat_stop = threading.Event()
        self._heartbeat_thread = None
        self._meta_lock = threading.RLock()
        self._acquired_at = None
        self.acquired = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False

    def _release_partial(self):
        if self._delivery_guard is not None:
            self._delivery_guard.release()
            self._delivery_guard = None
        for _, guard, _ in self._guards:
            guard.release()
        self._guards.clear()

    def acquire(self):
        if self.acquired:
            return self.record
        res_dir = _resource_dir(self.root)
        acquired_resources = []
        try:
            for resource in self.resources:
                guard_path = res_dir / f'{resource}.guard'
                meta_path = res_dir / f'{resource}.json'
                guard = _FileGuard(guard_path)
                if not guard.acquire():
                    holder = _read_json(meta_path) or {}
                    raise LockBusy(
                        f"Coordination resource '{resource}' is held by "
                        f"{holder.get('operation', 'unknown')} pid={holder.get('pid')}",
                        holders=[holder] if holder else [])
                existing = _read_json(meta_path)
                if existing and record_owner_alive(existing):
                    guard.release()
                    raise LockBusy(
                        f"Recorded owner for '{resource}' is still alive "
                        f"(pid={existing.get('pid')}, run_id={existing.get('run_id')}); "
                        "an expired heartbeat does not authorize stealing the lock.",
                        holders=[existing])
                if existing:
                    try:
                        meta_path.unlink()
                    except OSError:
                        pass
                if resource == 'delivery':
                    delivery_guard = _DeliveryGuard(self.root / 'build' / '.windows-delivery.lock')
                    if not delivery_guard.acquire():
                        guard.release()
                        raise LockBusy(
                            "Build delivery lock 'build/.windows-delivery.lock' is in use",
                            holders=[existing] if existing else [])
                    self._delivery_guard = delivery_guard
                self._guards.append((resource, guard, meta_path))
                acquired_resources.append(resource)
            self._acquired_at = time.time()
            self.records = {}
            self.record = {
                'schema': 1, 'operation': self.operation, 'owner': self.owner,
                'run_id': self.run_id, 'pid': self.identity['pid'],
                'identity': self.identity, 'revision': self.revision,
                'heartbeat': self._acquired_at, 'acquired_at': self._acquired_at,
                'ttl_seconds': self.ttl_seconds,
                'expires_at': self._acquired_at + self.ttl_seconds,
                'resources': acquired_resources, 'root': str(self.root),
            }
            self._write_metadata()
            self.acquired = True
            self._start_heartbeat()
            return self.record
        except Exception:
            self._release_partial()
            self.acquired = False
            raise

    def _write_metadata(self):
        with self._meta_lock:
            for resource, _, meta_path in self._guards:
                record = dict(self.record, resource=resource)
                existing = _read_json(meta_path)
                if existing and existing.get('run_id') not in (None, self.run_id) \
                        and existing.get('pid') not in (None, self.identity['pid']):
                    raise CoordinationError('Coordination metadata was replaced by another owner')
                _atomic_write_json(meta_path, record)
                self.records[resource] = record

    def heartbeat(self):
        if not self.acquired:
            raise CoordinationError('Lock is not acquired')
        now = time.time()
        with self._meta_lock:
            self.record = dict(self.record, heartbeat=now, expires_at=now + self.ttl_seconds)
            self._write_metadata()
        return self.record['heartbeat']

    def _start_heartbeat(self):
        interval = max(0.1, min(5.0, self.ttl_seconds / 3.0))

        def loop():
            while not self._heartbeat_stop.wait(interval):
                try:
                    self.heartbeat()
                except CoordinationError:
                    return
                except Exception:
                    continue

        self._heartbeat_thread = threading.Thread(
            target=loop, name=f'axx-lock-{self.operation}', daemon=True)
        self._heartbeat_thread.start()

    def release(self):
        self._heartbeat_stop.set()
        if self._heartbeat_thread is not None:
            self._heartbeat_thread.join(timeout=2)
            self._heartbeat_thread = None
        with self._meta_lock:
            for _, _, meta_path in self._guards:
                existing = _read_json(meta_path)
                if existing and existing.get('run_id') == self.run_id \
                        and existing.get('pid') == self.identity['pid']:
                    try:
                        meta_path.unlink()
                    except OSError:
                        pass
            if self._delivery_guard is not None:
                self._delivery_guard.release()
                self._delivery_guard = None
            for _, guard, _ in self._guards:
                guard.release()
            self._guards.clear()
            self.records = {}
            self.record = {}
            self.acquired = False


def exclusive(operation, *, root=None, owner=None, run_id=None, revision=None,
              ttl_seconds=None, resources=None):
    return OperationLock(root, operation, owner=owner, run_id=run_id, revision=revision,
                         ttl_seconds=ttl_seconds, resources=resources)


def status(root=None):
    root = Path(root).resolve() if root is not None else repo_root_from(__file__)
    res_dir = _resource_dir(root)
    now = time.time()
    entries = []
    if res_dir.exists():
        for meta_path in sorted(res_dir.glob('*.json')):
            record = _read_json(meta_path)
            if not isinstance(record, dict):
                continue
            resource = record.get('resource') or meta_path.stem
            alive = record_owner_alive(record)
            age = max(0.0, now - float(record.get('heartbeat') or 0))
            ttl = float(record.get('ttl_seconds') or DEFAULT_TTL_SECONDS)
            guard_available = _probe_guard(res_dir / f'{resource}.guard')
            entries.append({
                **record,
                'resource': resource,
                'owner_alive': alive,
                'guard_available': guard_available,
                'heartbeat_age_seconds': round(age, 3),
                'stale': age > ttl,
                'busy': alive or not guard_available,
                'stealable': guard_available and not alive,
            })
    return {'root': str(root), 'observed_at': now, 'resources': entries,
            'operations': {op: list(res) for op, res in OPERATIONS.items()},
            'descriptions': RESOURCE_DESCRIPTIONS}
