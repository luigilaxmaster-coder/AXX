"""Static host metadata without WMI, subprocesses or device enumeration on Windows.

CPython's platform.uname/win32_ver may wait on WMI even for system() and
machine(). These values are used during LIVE readiness, telemetry and recipe
learning. Read the native version/architecture once and preserve their existing
string forms; never put a WMI fallback on these request paths.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
from functools import lru_cache
import logging
import os
import platform
import sys

LOG = logging.getLogger('axx.host_environment')
_ARCHITECTURES = {0: 'x86', 1: 'MIPS', 2: 'Alpha', 3: 'PowerPC',
                  5: 'ARM', 6: 'ia64', 9: 'AMD64', 12: 'ARM64'}
# CPython's Windows release labels, retained for existing recipe fingerprints.
_CLIENT_RELEASES = (((10, 1, 0), 'post11'), ((10, 0, 22000), '11'),
    ((6, 4, 0), '10'), ((6, 3, 0), '8.1'), ((6, 2, 0), '8'),
    ((6, 1, 0), '7'), ((6, 0, 0), 'Vista'), ((5, 2, 3790), 'XP64'),
    ((5, 2, 0), 'XPMedia'), ((5, 1, 0), 'XP'), ((5, 0, 0), '2000'))
_SERVER_RELEASES = (((10, 1, 0), 'post2025Server'), ((10, 0, 26100), '2025Server'),
    ((10, 0, 20348), '2022Server'), ((10, 0, 17763), '2019Server'),
    ((6, 4, 0), '2016Server'), ((6, 3, 0), '2012ServerR2'),
    ((6, 2, 0), '2012Server'), ((6, 1, 0), '2008ServerR2'),
    ((6, 0, 0), '2008Server'), ((5, 2, 0), '2003Server'), ((5, 0, 0), '2000Server'))


@dataclass(frozen=True, slots=True)
class HostEnvironment:
    system: str
    release: str
    version: str
    machine: str
    processor: str
    description: str


def _native_windows_version() -> tuple[tuple[int, int, int], int, int, int]:
    """Read OS metadata through the documented RtlGetVersion API.

    https://learn.microsoft.com/windows/win32/devnotes/rtlgetversion
    sys.getwindowsversion().platform_version can describe the base DLL build
    rather than the running OS build. This metadata is not a capability gate.
    """
    class VersionInfo(ctypes.Structure):
        _fields_ = [('size', ctypes.c_uint32), ('major', ctypes.c_uint32),
            ('minor', ctypes.c_uint32), ('build', ctypes.c_uint32),
            ('platform', ctypes.c_uint32), ('service_pack', ctypes.c_wchar * 128),
            ('sp_major', ctypes.c_uint16), ('sp_minor', ctypes.c_uint16),
            ('suite_mask', ctypes.c_uint16), ('product_type', ctypes.c_uint8),
            ('reserved', ctypes.c_uint8)]
    info = VersionInfo()
    info.size = ctypes.sizeof(info)
    api = ctypes.WinDLL('ntdll', use_last_error=True).RtlGetVersion
    api.argtypes = [ctypes.POINTER(VersionInfo)]
    api.restype = ctypes.c_long
    if api(ctypes.byref(info)) != 0:
        raise OSError('Native Windows version query failed')
    return (info.major, info.minor, info.build), info.product_type, info.sp_major, info.sp_minor


def _native_windows_machine() -> str:
    class SystemInfo(ctypes.Structure):
        _fields_ = [('architecture', ctypes.c_uint16), ('reserved', ctypes.c_uint16),
            ('page_size', ctypes.c_uint32), ('minimum_address', ctypes.c_void_p),
            ('maximum_address', ctypes.c_void_p), ('processor_mask', ctypes.c_size_t),
            ('processor_count', ctypes.c_uint32), ('processor_type', ctypes.c_uint32),
            ('allocation_granularity', ctypes.c_uint32), ('processor_level', ctypes.c_uint16),
            ('processor_revision', ctypes.c_uint16)]
    info = SystemInfo()
    api = ctypes.WinDLL('kernel32', use_last_error=True).GetNativeSystemInfo
    api.argtypes = [ctypes.POINTER(SystemInfo)]
    api.restype = None
    api(ctypes.byref(info))
    return _ARCHITECTURES.get(info.architecture, '')


def _windows_machine() -> str:
    try:
        machine = _native_windows_machine()
        if machine:
            return machine
    except (AttributeError, OSError):
        LOG.warning('Native Windows architecture unavailable; using process architecture metadata')
    # WOW64 reports the native architecture here. Unknown values stay unknown.
    value = os.environ.get('PROCESSOR_ARCHITEW6432') or os.environ.get('PROCESSOR_ARCHITECTURE', '')
    return next((arch for arch in _ARCHITECTURES.values() if arch.casefold() == value.casefold()), '')


@lru_cache(maxsize=1)
def host_environment() -> HostEnvironment:
    if sys.platform != 'win32':
        return HostEnvironment(platform.system(), platform.release(), platform.version(),
                               platform.machine(), platform.processor(), platform.platform())
    release = version = service_pack = ''
    try:
        native, product_type, sp_major, sp_minor = _native_windows_version()
        numbers = tuple(int(part) for part in native[:3])
        if len(numbers) != 3 or numbers[0] <= 0 or any(part < 0 for part in numbers) or product_type not in (1, 2, 3):
            raise ValueError('Invalid native Windows version')
        version = '.'.join(map(str, numbers))
        labels = _CLIENT_RELEASES if product_type == 1 else _SERVER_RELEASES
        release = next((label for threshold, label in labels if numbers >= threshold), '')
        service_pack = 'SP' + str(sp_major) + ('.' + str(sp_minor) if sp_minor else '')
    except (AttributeError, OSError, TypeError, ValueError):
        LOG.warning('Native Windows version unavailable; host version remains unknown')
    machine = _windows_machine()
    processor = os.environ.get('PROCESSOR_IDENTIFIER', '')
    description = '-'.join(part for part in ('Windows', release, version, service_pack) if part)
    return HostEnvironment('Windows', release, version, machine, processor, description)
