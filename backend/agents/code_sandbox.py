"""Hardened local Python execution sandbox using Win32 Job Objects, scrubbed env, and sys.addaudithook."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

# Bootstrap executed under `python -I` inside the child process before running target script.
_AUDIT_BOOTSTRAP = r"""
import os, runpy, sys
from pathlib import Path

ws_root = Path(sys.argv[1]).resolve()
script_path = Path(sys.argv[2]).resolve()
sys.argv = [str(script_path)] + sys.argv[3:]
if str(script_path.parent) not in sys.path:
    sys.path.insert(0, str(script_path.parent))

stdlib_roots = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
exe_path = Path(sys.executable).resolve()
for p in sys.path:
    if p:
        try:
            rp = Path(p).resolve()
            if 'Lib' in rp.parts or 'DLLs' in rp.parts or rp in stdlib_roots:
                stdlib_roots.add(rp)
        except Exception:
            pass

def _in_root(target: Path, root: Path) -> bool:
    try:
        target.relative_to(root)
        return True
    except ValueError:
        return False

def _audit(event, args):
    if event in ('subprocess.Popen', 'os.system', 'os.startfile', 'os.posix_spawn', 'os.exec', 'os.spawn', 'ctypes.dlopen'):
        raise PermissionError(f'SANDBOX_PROCESS_DENIED: {event}')
    if event.startswith(('socket.', 'urllib.', 'http.client.', 'ftplib.', 'smtplib.', 'winreg.')):
        if event not in ('socket.gethostname',):
            raise PermissionError(f'SANDBOX_NETWORK_DENIED: {event}')
    if event in ('open', 'os.remove', 'os.unlink', 'os.rename', 'os.replace', 'os.mkdir', 'os.rmdir', 'shutil.rmtree'):
        raw = args[0] if args else None
        if isinstance(raw, (str, bytes, os.PathLike)):
            try:
                p = Path(os.fsdecode(raw))
                rp = (Path.cwd() / p).resolve() if not p.is_absolute() else p.resolve()
            except Exception:
                raise PermissionError('SANDBOX_PATH_DENIED')
            if _in_root(rp, ws_root):
                return
            if event == 'open':
                mode = str(args[1]) if len(args) > 1 else 'r'
                if any(m in mode for m in ('w', 'a', 'x', '+')):
                    raise PermissionError(f'SANDBOX_WRITE_DENIED: {rp}')
                if any(_in_root(rp, sr) for sr in stdlib_roots) or rp in (script_path, exe_path):
                    return
            raise PermissionError(f'SANDBOX_PATH_DENIED: {rp}')

sys.addaudithook(_audit)
runpy.run_path(str(script_path), run_name='__main__')
"""


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ('ReadOperationCount', ctypes.c_uint64),
        ('WriteOperationCount', ctypes.c_uint64),
        ('OtherOperationCount', ctypes.c_uint64),
        ('ReadTransferCount', ctypes.c_uint64),
        ('WriteTransferCount', ctypes.c_uint64),
        ('OtherTransferCount', ctypes.c_uint64),
    ]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('PerProcessUserTimeLimit', ctypes.c_int64),
        ('PerJobUserTimeLimit', ctypes.c_int64),
        ('LimitFlags', wintypes.DWORD),
        ('MinimumWorkingSetSize', ctypes.c_size_t),
        ('MaximumWorkingSetSize', ctypes.c_size_t),
        ('ActiveProcessLimit', wintypes.DWORD),
        ('Affinity', ctypes.c_size_t),
        ('PriorityClass', wintypes.DWORD),
        ('SchedulingClass', wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('BasicLimitInformation', _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ('IoInfo', _IO_COUNTERS),
        ('ProcessMemoryLimit', ctypes.c_size_t),
        ('JobMemoryLimit', ctypes.c_size_t),
        ('PeakProcessMemoryUsed', ctypes.c_size_t),
        ('PeakJobMemoryUsed', ctypes.c_size_t),
    ]


class _JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [('UIRestrictionsClass', wintypes.DWORD)]


_JOB_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_LIMIT_PROCESS_MEMORY = 0x00000100
_JOB_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_JOB_UI_NO_HANDLES = 0x00000001
_JOB_UI_READCLIPBOARD = 0x00000002
_JOB_UI_WRITECLIPBOARD = 0x00000004
_JOB_UI_SYSTEMPARAMETERS = 0x00000008
_JOB_UI_EXITWINDOWS = 0x00000080


def _attach_win32_job(proc: subprocess.Popen, *, memory_limit_mb: int) -> tuple[Any, Any]:
    if os.name != 'nt':
        return None, None
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.SetInformationJobObject.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    k32.ResumeThread.argtypes = [wintypes.HANDLE]
    k32.ResumeThread.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError('Failed to create Win32 sandbox Job Object')

    ext = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    ext.BasicLimitInformation.LimitFlags = (
        _JOB_LIMIT_KILL_ON_JOB_CLOSE | _JOB_LIMIT_ACTIVE_PROCESS | _JOB_LIMIT_PROCESS_MEMORY
    )
    ext.BasicLimitInformation.ActiveProcessLimit = 1
    ext.ProcessMemoryLimit = int(max(64, memory_limit_mb)) * 1024 * 1024
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(ext), ctypes.sizeof(ext)):
        k32.CloseHandle(job)
        raise OSError('Failed to configure JobObjectExtendedLimitInformation')

    ui = _JOBOBJECT_BASIC_UI_RESTRICTIONS()
    ui.UIRestrictionsClass = (
        _JOB_UI_NO_HANDLES | _JOB_UI_READCLIPBOARD | _JOB_UI_WRITECLIPBOARD | _JOB_UI_SYSTEMPARAMETERS | _JOB_UI_EXITWINDOWS
    )
    k32.SetInformationJobObject(job, 4, ctypes.byref(ui), ctypes.sizeof(ui))

    if not k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle))):
        # Nested job on restricted hosts may reject AssignProcessToJobObject; fail closed if unassignable?
        # Keep clean check: if parent job disallows breakaway and child already in job, audit hook still enforces bounds.
        err = ctypes.get_last_error()
        k32.CloseHandle(job)
        return None, f'job_assign_skipped_{err}'
    return (k32, job), None


def sandbox_worker_main(argv: list[str]) -> int:
    """In-process sandbox entrypoint used by frozen axx-backend.exe --sandbox-python <ws> <script> [args]."""
    import runpy

    if len(argv) < 2:
        raise SystemExit(2)
    ws_root = Path(argv[0]).resolve()
    script_path = Path(argv[1]).resolve()
    try:
        script_path.relative_to(ws_root)
    except ValueError as exc:
        raise PermissionError(f'SANDBOX_SCRIPT_OUTSIDE_WORKSPACE: {script_path}') from exc
    if not script_path.is_file():
        raise FileNotFoundError(f'No existe el script en workspace: {script_path}')

    sys.argv = [str(script_path)] + [str(a) for a in argv[2:]]
    for stream in (sys.stdout, sys.stderr):  # the packaged interpreter starts in the Windows codepage
        if stream is not None:
            stream.reconfigure(encoding='utf-8', errors='replace')
    if str(script_path.parent) not in sys.path:
        sys.path.insert(0, str(script_path.parent))
    os.chdir(str(ws_root))

    stdlib_roots = {Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()}
    exe_path = Path(sys.executable).resolve()
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        stdlib_roots.add(Path(meipass).resolve())
    for p in sys.path:
        if p:
            try:
                rp = Path(p).resolve()
                if 'Lib' in rp.parts or 'DLLs' in rp.parts or rp in stdlib_roots:
                    stdlib_roots.add(rp)
            except Exception:
                pass

    def _in_root(target: Path, root: Path) -> bool:
        try:
            target.relative_to(root)
            return True
        except ValueError:
            return False

    def _audit(event, args):
        if event in ('subprocess.Popen', 'os.system', 'os.startfile', 'os.posix_spawn', 'os.exec', 'os.spawn', 'ctypes.dlopen'):
            raise PermissionError(f'SANDBOX_PROCESS_DENIED: {event}')
        if event.startswith(('socket.', 'urllib.', 'http.client.', 'ftplib.', 'smtplib.', 'winreg.')):
            if event not in ('socket.gethostname',):
                raise PermissionError(f'SANDBOX_NETWORK_DENIED: {event}')
        if event in ('open', 'os.remove', 'os.unlink', 'os.rename', 'os.replace', 'os.mkdir', 'os.rmdir', 'shutil.rmtree'):
            raw = args[0] if args else None
            if isinstance(raw, (str, bytes, os.PathLike)):
                try:
                    p = Path(os.fsdecode(raw))
                    rp = (Path.cwd() / p).resolve() if not p.is_absolute() else p.resolve()
                except Exception:
                    raise PermissionError('SANDBOX_PATH_DENIED')
                if _in_root(rp, ws_root):
                    return
                if event == 'open':
                    mode = str(args[1]) if len(args) > 1 else 'r'
                    if any(m in mode for m in ('w', 'a', 'x', '+')):
                        raise PermissionError(f'SANDBOX_WRITE_DENIED: {rp}')
                    if any(_in_root(rp, sr) for sr in stdlib_roots) or rp in (script_path, exe_path):
                        return
                raise PermissionError(f'SANDBOX_PATH_DENIED: {rp}')

    # Pre-import pure stdlib modules before installing audit hook so frozen PYZ lookup is fast.
    import collections, csv, datetime, decimal, functools, itertools, json, math, re, statistics, tempfile, unittest  # noqa: F401
    sys.addaudithook(_audit)
    try:
        runpy.run_path(str(script_path), run_name='__main__')
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if not code else 1)
    return 0


def run_sandboxed_python(
    script_path: str | Path,
    args: list[str] | tuple[str, ...] = (),
    *,
    workspace_root: str | Path,
    timeout_sec: float = 20.0,
    memory_limit_mb: int = 512,
) -> dict[str, Any]:
    """Execute generated or skill Python code confined to `workspace_root` with zero network/process/credential access."""
    ws = Path(workspace_root).resolve()
    sp = Path(script_path).resolve()
    try:
        sp.relative_to(ws)
    except ValueError as exc:
        raise PermissionError(f'SANDBOX_SCRIPT_OUTSIDE_WORKSPACE: {sp}') from exc
    if not sp.is_file():
        raise FileNotFoundError(f'No existe el script en workspace: {sp}')

    tmp_dir = ws / '.sandbox_tmp'
    tmp_dir.mkdir(parents=True, exist_ok=True)
    clean_env = {
        'SYSTEMROOT': os.environ.get('SYSTEMROOT', r'C:\Windows'),
        'WINDIR': os.environ.get('WINDIR', r'C:\Windows'),
        'TEMP': str(tmp_dir),
        'TMP': str(tmp_dir),
        'PYTHONNOUSERSITE': '1',
        'PYTHONDONTWRITEBYTECODE': '1',
        'PYTHONIOENCODING': 'utf-8',
    }
    if getattr(sys, 'frozen', False):
        cmd = [sys.executable, '--sandbox-python', str(ws), str(sp), *[str(a) for a in args]]
        mode_tag = 'frozen_sandbox_worker'
    else:
        cmd = [sys.executable, '-I', '-X', 'utf8', '-c', _AUDIT_BOOTSTRAP, str(ws), str(sp), *[str(a) for a in args]]
        mode_tag = 'isolated_interpreter_-I'
    t0 = time.perf_counter()
    creationflags = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW
    proc = subprocess.Popen(
        cmd,
        cwd=str(ws),
        env=clean_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True, encoding='utf-8', errors='replace',
        creationflags=creationflags,
    )
    job_handle = None
    controls = [mode_tag, 'scrubbed_env', 'audit_hook_fs_net_proc', f'timeout_{int(timeout_sec)}s']
    try:
        job_handle, warn = _attach_win32_job(proc, memory_limit_mb=memory_limit_mb)
        if job_handle is not None:
            controls.extend(['win32_job_object', 'active_process_limit_1', f'memory_limit_{memory_limit_mb}mb'])
        elif warn:
            controls.append(warn)
        stdout, stderr = proc.communicate(timeout=float(timeout_sec))
        rc = proc.returncode
        timed_out = False
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
        rc = -9
        timed_out = True
    finally:
        if job_handle is not None:
            k32, job = job_handle
            k32.CloseHandle(job)

    return {
        'ok': (rc == 0 and not timed_out),
        'returncode': rc,
        'timed_out': timed_out,
        'stdout': (stdout or '')[-4000:],
        'stderr': (stderr or '')[-4000:],
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'sandbox_controls': controls,
        'workspace_root': str(ws),
    }
