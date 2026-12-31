"""Windows pseudoconsole. Keep the two synchronous pipe directions on separate threads."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as w
from contextlib import ExitStack
import msvcrt
import os
import subprocess
import threading

from backend.inference.process_manager import WindowsJobObject


class StartupInfoEx(ct.Structure):
    _fields_ = [('cb', w.DWORD), ('reserved', w.LPWSTR), ('desktop', w.LPWSTR), ('title', w.LPWSTR),
                *[(k, w.DWORD) for k in ('x', 'y', 'width', 'height', 'cols', 'rows', 'fill', 'flags')],
                ('show', w.WORD), ('size', w.WORD), ('reserved2', w.LPVOID),
                ('stdin', w.HANDLE), ('stdout', w.HANDLE), ('stderr', w.HANDLE), ('attrs', w.LPVOID)]


class ProcessInfo(ct.Structure):
    _fields_ = [('process', w.HANDLE), ('thread', w.HANDLE), ('pid', w.DWORD), ('tid', w.DWORD)]


_kernel = ct.WinDLL('kernel32', use_last_error=True)


def _api(name, result, *args):
    fn = getattr(_kernel, name)
    fn.argtypes, fn.restype = args, result
    return fn


_create = _api('CreatePseudoConsole', w.LONG, w.DWORD, w.HANDLE, w.HANDLE, w.DWORD, ct.POINTER(w.HANDLE))
_resize = _api('ResizePseudoConsole', w.LONG, w.HANDLE, w.DWORD)
_destroy = _api('ClosePseudoConsole', None, w.HANDLE)
_init = _api('InitializeProcThreadAttributeList', w.BOOL, w.LPVOID, w.DWORD, w.DWORD, ct.POINTER(ct.c_size_t))
_update = _api('UpdateProcThreadAttribute', w.BOOL, w.LPVOID, w.DWORD, ct.c_size_t, w.LPVOID,
               ct.c_size_t, w.LPVOID, w.LPVOID)
_delete = _api('DeleteProcThreadAttributeList', None, w.LPVOID)
_spawn = _api('CreateProcessW', w.BOOL, w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL, w.DWORD,
              w.LPVOID, w.LPCWSTR, ct.POINTER(StartupInfoEx), ct.POINTER(ProcessInfo))
_close = _api('CloseHandle', w.BOOL, w.HANDLE)
_resume = _api('ResumeThread', w.DWORD, w.HANDLE)
_wait = _api('WaitForSingleObject', w.DWORD, w.HANDLE, w.DWORD)
_exit = _api('GetExitCodeProcess', w.BOOL, w.HANDLE, ct.POINTER(w.DWORD))
_kill = _api('TerminateProcess', w.BOOL, w.HANDLE, w.UINT)


def _check(ok):
    if not ok:
        raise ct.WinError(ct.get_last_error())


def _size(cols, rows):
    # COORD is passed by value, two consecutive little-endian SHORTs.
    return cols | (rows << 16)


class PtyProcess:
    def __init__(self, argv, cwd, env, cols, rows):
        self.job = WindowsJobObject()
        self.lock = threading.Lock()
        self.pc = w.HANDLE()
        self.done = threading.Event()
        with ExitStack() as rollback, ExitStack() as transient:
            rollback.callback(self.job.close)
            inp, self.writer = os.pipe()
            transient.callback(os.close, inp)
            rollback.callback(os.close, self.writer)
            self.reader, out = os.pipe()
            transient.callback(os.close, out)
            rollback.callback(os.close, self.reader)
            hr = _create(_size(cols, rows), msvcrt.get_osfhandle(inp), msvcrt.get_osfhandle(out),
                         0, ct.byref(self.pc))
            if hr < 0:
                raise OSError(hr, 'CreatePseudoConsole')
            rollback.callback(_destroy, self.pc)
            size = ct.c_size_t()
            _init(None, 1, 0, ct.byref(size))
            attrs = ct.create_string_buffer(size.value)
            _check(_init(attrs, 1, 0, ct.byref(size)))
            transient.callback(_delete, attrs)
            _check(_update(attrs, 0, 0x00020016, self.pc, ct.sizeof(w.HANDLE), None, None))
            # Do not fall back to the launching backend's redirected stdio.
            info = StartupInfoEx(cb=ct.sizeof(StartupInfoEx), flags=subprocess.STARTF_USESTDHANDLES,
                                 attrs=ct.addressof(attrs))
            pi = ProcessInfo()
            command = ct.create_unicode_buffer(subprocess.list2cmdline(argv))
            block = ct.create_unicode_buffer(''.join(f'{k}={v}\0' for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())))
            # Suspended until the job owns the shell. No inherited handles.
            flags = 0x00080000 | 0x00000400 | 0x00000004  # extended startup, Unicode, suspended
            _check(_spawn(argv[0], command, None, None, False, flags, block, cwd, ct.byref(info), ct.byref(pi)))
            transient.callback(_close, pi.thread)
            rollback.callback(_close, pi.process)
            rollback.callback(_kill, pi.process, 1)
            _check(self.job.assign_process(pi.process))
            _check(_resume(pi.thread) != 0xffffffff)
            self.pid, self.handle = pi.pid, pi.process
            rollback.pop_all()

    def resize(self, cols, rows):
        with self.lock:
            if not self.pc or _resize(self.pc, _size(cols, rows)) < 0:
                raise ValueError('No se pudo ajustar el tamaño de la terminal.')

    def wait(self):
        # Drain the read pipe concurrently until ClosePseudoConsole has flushed the final frame.
        _wait(self.handle, 0xffffffff)
        code = w.DWORD()
        _exit(self.handle, ct.byref(code))
        _close(self.handle)
        with self.lock:
            self.job.close()
            pc, self.pc = self.pc, None
        _destroy(pc)
        self.done.set()
        return code.value

    def close(self):
        with self.lock:
            self.job.close()
        self.done.wait(3)
