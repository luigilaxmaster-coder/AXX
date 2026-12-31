"""One console command of an Act, inside a Windows AppContainer.

Windows itself enforces the limit, not a list of forbidden words: the command can read and write its Space folder and
the programs installed for every user, and it can go out to the internet. It cannot open the owner's documents, keys or
browser data, nor reach the local network or AXX's own services on this computer.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import msvcrt
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

from backend.inference.process_manager import WindowsJobObject

SHELLS = {'cmd': 'System32/cmd.exe', 'powershell': 'System32/WindowsPowerShell/v1.0/powershell.exe'}
INTERNET = 'S-1-15-3-1'  # internetClient: outgoing only, without the local network or this computer's own servers
MAX_OUTPUT = 200_000
_READY: set[Path] = set()


class _SidAttributes(ctypes.Structure):
    _fields_ = [('Sid', ctypes.c_void_p), ('Attributes', wintypes.DWORD)]


class _Capabilities(ctypes.Structure):
    _fields_ = [('AppContainerSid', ctypes.c_void_p), ('Capabilities', ctypes.POINTER(_SidAttributes)),
                ('CapabilityCount', wintypes.DWORD), ('Reserved', wintypes.DWORD)]


class _StartupInfo(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('lpReserved', wintypes.LPWSTR), ('lpDesktop', wintypes.LPWSTR), ('lpTitle', wintypes.LPWSTR),
                *[(n, wintypes.DWORD) for n in ('dwX', 'dwY', 'dwXSize', 'dwYSize', 'dwXCountChars', 'dwYCountChars', 'dwFillAttribute', 'dwFlags')],
                ('wShowWindow', wintypes.WORD), ('cbReserved2', wintypes.WORD), ('lpReserved2', ctypes.c_void_p),
                ('hStdInput', wintypes.HANDLE), ('hStdOutput', wintypes.HANDLE), ('hStdError', wintypes.HANDLE),
                ('lpAttributeList', ctypes.c_void_p)]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [('hProcess', wintypes.HANDLE), ('hThread', wintypes.HANDLE), ('pid', wintypes.DWORD), ('tid', wintypes.DWORD)]


def _apis():
    k32, adv, env = (ctypes.WinDLL(n, use_last_error=True) for n in ('kernel32', 'advapi32', 'userenv'))
    env.CreateAppContainerProfile.argtypes = [wintypes.LPCWSTR] * 3 + [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    env.CreateAppContainerProfile.restype = env.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
    env.DeriveAppContainerSidFromAppContainerName.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD,
                                   ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
    for name in ('ResumeThread', 'CloseHandle', 'TerminateProcess', 'WaitForSingleObject', 'GetExitCodeProcess'):
        getattr(k32, name).argtypes = [wintypes.HANDLE] + {'TerminateProcess': [wintypes.UINT], 'WaitForSingleObject': [wintypes.DWORD],
                                                           'GetExitCodeProcess': [ctypes.POINTER(wintypes.DWORD)]}.get(name, [])
    return k32, adv, env


def _container(adv, env, ws: Path):
    """One identity per Space, so an Act cannot read the Space of another."""
    sid, text = ctypes.c_void_p(), wintypes.LPWSTR()
    profile = 'AXX.Space.' + hashlib.sha256(str(ws).lower().encode()).hexdigest()[:24]
    made = env.CreateAppContainerProfile(profile, 'AXX · consola de Acts', 'Consola limitada a la carpeta de un Space', None, 0, ctypes.byref(sid))
    if made < 0 and env.DeriveAppContainerSidFromAppContainerName(profile, ctypes.byref(sid)) < 0:
        raise OSError('Windows no permitió aislar la consola.')
    if not adv.ConvertSidToStringSidW(sid, ctypes.byref(text)):
        raise ctypes.WinError(ctypes.get_last_error())
    return sid, text.value


def _allow(ws: Path, sid: str) -> None:
    """Opens the Space folder to its own container, once: repeating it could follow a link the console left inside."""
    def icacls(*args):
        tool = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/icacls.exe'
        done = subprocess.run([str(tool), str(ws), *args], capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
        if done.returncode:
            raise OSError('No se pudo preparar la carpeta del Space para la consola.')
        return done.stdout.decode('ascii', 'replace')
    if sid not in icacls():
        icacls('/grant', f'*{sid}:(OI)(CI)M', '/C', '/Q')


def environment(ws: Path, home: Path) -> dict[str, str]:
    """Only what programs need to start: no keys, no tokens and no path to the owner's profile."""
    root = os.environ.get('SystemRoot', r'C:\Windows')
    programs = [os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')]
    shared = [p for p in os.environ.get('PATH', '').split(';') if p and any(p.lower().startswith(r.lower() + '\\') for r in (root, *programs))]
    places = dict.fromkeys(('USERprofile', 'HOME', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'), str(home))
    return {'SystemRoot': root, 'windir': root, 'SystemDrive': root[:2], 'ComSpec': root + r'\System32\cmd.exe',
            'PATHEXT': '.COM;.EXE;.BAT;.CMD;.PS1', 'PATH': ';'.join(dict.fromkeys([root + r'\System32', root, *shared])),
            'ProgramFiles': programs[0], 'ProgramFiles(x86)': programs[1], 'ProgramData': os.environ.get('ProgramData', r'C:\ProgramData'),
            'NUMBER_OF_PROCESSORS': os.environ.get('NUMBER_OF_PROCESSORS', '2'), 'PROCESSOR_ARCHITECTURE': os.environ.get('PROCESSOR_ARCHITECTURE', 'AMD64'),
            'PYTHONIOENCODING': 'utf-8', 'AXX_SPACE': str(ws), **places}


def run(command: str, ws: Path, *, shell: str = 'powershell', timeout: float = 120, stopped=lambda: False, progress=None) -> dict:
    """Runs to the end, to `timeout` or until `stopped()`; whatever it started ends with it."""
    ws = Path(ws).resolve(strict=True)
    program = Path(os.environ.get('SystemRoot', r'C:\Windows')) / SHELLS[shell]
    if not isinstance(command, str) or not command.strip() or len(command) > 20000 or '\0' in command:
        raise ValueError('Falta el comando, o es demasiado largo: guárdalo en un archivo del Space y ejecútalo.')
    k32, adv, env_api = _apis()
    sid, name = _container(adv, env_api, ws)
    home = ws / '.consola'
    home.mkdir(exist_ok=True)
    if home.is_junction() or home.is_symlink() or home.resolve() != home:
        raise ValueError('Directorio de consola no válido.')
    script = home / ('orden-' + uuid.uuid4().hex + '.cmd')
    if ws not in _READY:  # what is created later inherits it
        _allow(ws, name)
        _READY.add(ws)
    setup = environment(ws, home)
    if shell == 'cmd':
        # A script file, because cmd only reads and writes UTF-8 after chcp has run on an earlier line.
        with script.open('xb') as command_file:
            command_file.write(('@echo off\r\nchcp 65001>nul\r\n' + command.replace('\r\n', '\n').replace('\n', '\r\n') + '\r\n').encode('utf-8'))
        line = f'"{program}" /D /C .consola\\{script.name}'
    else:
        # The drive is needed because PowerShell checks every parent folder, and the container cannot see them.
        setup['AXX_ORDEN'] = ('$ProgressPreference="SilentlyContinue"; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); $OutputEncoding=[Console]::OutputEncoding; '
                              '$null=New-PSDrive -Name Space -PSProvider FileSystem -Root $env:AXX_SPACE -Scope Global; Set-Location Space:\\;\n' + command)
        line = f'"{program}" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -OutputFormat Text -Command "Invoke-Expression $env:AXX_ORDEN"'
    internet = ctypes.c_void_p()
    adv.ConvertStringSidToSidW(INTERNET, ctypes.byref(internet))
    caps = _Capabilities(sid, ctypes.pointer(_SidAttributes(internet, 4)), 1, 0)
    size = ctypes.c_size_t()
    k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    attributes = ctypes.create_string_buffer(size.value)
    read_end, write_end = os.pipe()
    nul = os.open('NUL', os.O_RDONLY)
    job, info, chunks, total = WindowsJobObject(), _ProcessInfo(), [], 0
    try:
        for fd in (write_end, nul):
            os.set_handle_inheritable(msvcrt.get_osfhandle(fd), True)
        out, null = msvcrt.get_osfhandle(write_end), msvcrt.get_osfhandle(nul)
        handles = (wintypes.HANDLE * 2)(out, null)
        start = _StartupInfo(cb=ctypes.sizeof(_StartupInfo), dwFlags=0x100, hStdInput=null, hStdOutput=out, hStdError=out)
        if (not k32.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size))
                or not k32.UpdateProcThreadAttribute(attributes, 0, 0x20009, ctypes.byref(caps), ctypes.sizeof(caps), None, None)
                or not k32.UpdateProcThreadAttribute(attributes, 0, 0x20002, handles, ctypes.sizeof(handles), None, None)):
            raise ctypes.WinError(ctypes.get_last_error())
        start.lpAttributeList = ctypes.addressof(attributes)
        block = ctypes.create_unicode_buffer(''.join(f'{k}={v}\0' for k, v in sorted(setup.items(), key=lambda i: i[0].upper())) + '\0')
        # Suspended until it belongs to the job, so nothing it starts can outlive it. Unicode block, extended info, no window.
        if not k32.CreateProcessW(str(program), ctypes.create_unicode_buffer(line), None, None, True, 0x4 | 0x400 | 0x80000 | 0x08000000,
                                  block, str(ws), ctypes.byref(start), ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        k32.DeleteProcThreadAttributeList(attributes)
        if not job.assign_process(info.hProcess):
            k32.TerminateProcess(info.hProcess, 1)
            raise OSError('Windows no permitió limitar la consola.')
        k32.ResumeThread(info.hThread)
    except BaseException:
        os.close(read_end)
        job.close()
        raise
    finally:
        os.close(write_end)
        os.close(nul)

    if progress:
        progress(info.pid, '')

    def collect():
        nonlocal total
        recent, last = b'', 0.0
        with os.fdopen(read_end, 'rb', buffering=0) as pipe:
            while chunk := pipe.read(8192):
                total += len(chunk)
                chunks.append(chunk)
                if progress:
                    recent = (recent + chunk)[-12000:]
                    if time.monotonic() - last >= .1:
                        progress(info.pid, recent.decode('utf-8', 'replace'))
                        last = time.monotonic()
                while sum(map(len, chunks)) > MAX_OUTPUT:
                    chunks.pop(0)
    reader = threading.Thread(target=collect, daemon=True)
    reader.start()
    began, ended = time.monotonic(), 'exit'
    while k32.WaitForSingleObject(info.hProcess, 100) == 0x102:
        if stopped():
            ended = 'stopped'
            break
        if time.monotonic() - began > timeout:
            ended = 'timeout'
            break
    code = wintypes.DWORD()
    k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    job.close()  # ends anything still running
    reader.join(3)
    if shell == 'cmd':
        script.unlink(missing_ok=True)
    for handle in (info.hThread, info.hProcess):
        k32.CloseHandle(handle)
    return {'pid': info.pid, 'shell': shell, 'output': b''.join(chunks).decode('utf-8', 'replace'), 'truncated': total > MAX_OUTPUT, 'ended': ended,
            'exit_code': ctypes.c_int32(code.value).value if ended == 'exit' else None, 'seconds': round(time.monotonic() - began, 2)}
