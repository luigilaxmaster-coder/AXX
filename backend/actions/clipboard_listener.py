"""Passive Opt-In Win32 Clipboard Listener (D-022 / B-004).

Security & privacy invariants:
- Fail-closed default: disabled unless explicitly initialized/started with opt_in=True.
- Password manager, private/incognito window, and secret/token/JWT/credit-card
  exclusions drop sensitive samples immediately without logging or persistence.
- Deduplicates via SHA-256 of normalized text without storing raw duplicates.
- Enforces bounded retention (max_entries, max_age_seconds) and complete
  revocation via disable_and_purge() with blocking thread join and zero handle leaks.
"""
from __future__ import annotations

from collections import OrderedDict
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

CF_UNICODETEXT = 13
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_CLIPBOARD_CHARS = 32768

BLOCKED_SENSITIVE_APPS = (
    'keepass',
    'keepassxc',
    '1password',
    'bitwarden',
    'lastpass',
    'dashlane',
    'enpass',
    'roboform',
    'authy',
    'yubico',
    'credential',
    'vault',
    'private',
    'incognito',
    'inprivate',
    'windows security',
    'keychain',
)

_SECRET_PATTERNS = (
    re.compile(r'\bsk-(?:live-|proj-)?[A-Za-z0-9_-]{16,}\b'),
    re.compile(r'\bgh[pousr]_[A-Za-z0-9]{16,}\b'),
    re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b'),
    re.compile(r'\bAIza[0-9A-Za-z_-]{20,}\b'),
    re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'),
    re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----'),
    re.compile(r'\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b'),
    re.compile(r'\bBearer\s+[A-Za-z0-9._~+/=-]{8,}\b', re.IGNORECASE),
    re.compile(
        r'\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|token)\s*[:=]\s*\S+',
        re.IGNORECASE,
    ),
)

_CARD_CANDIDATE_RE = re.compile(r'(?<!\d)(?:\d[ -]?){13,19}(?!\d)')


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = ord(ch) - 48
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def contains_sensitive_secret(text: str) -> bool:
    """Detect API keys, private keys, JWTs, Bearer tokens, credentials, or Luhn-valid cards."""
    if not text:
        return False
    for pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            return True
    for match in _CARD_CANDIDATE_RE.finditer(text):
        digits = re.sub(r'[ -]', '', match.group(0))
        if _luhn_valid(digits):
            return True
    return False


def is_sensitive_foreground(app_name: str, window_title: str) -> bool:
    """Return True if the active executable or window title matches a sensitive/private context."""
    combined = f'{app_name or ""} {window_title or ""}'.casefold()
    return any(marker in combined for marker in BLOCKED_SENSITIVE_APPS)


class _Win32Api:
    """Bound Win32 user32/kernel32 functions with explicit 64-bit safe argtypes/restypes."""

    def __init__(self) -> None:
        if os.name != 'nt':
            raise RuntimeError('Win32ClipboardListener requires Windows (nt)')
        self.user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

        self.user32.GetClipboardSequenceNumber.argtypes = []
        self.user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

        self.user32.GetForegroundWindow.argtypes = []
        self.user32.GetForegroundWindow.restype = wintypes.HWND

        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextLengthW.restype = ctypes.c_int

        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetWindowTextW.restype = ctypes.c_int

        self.user32.OpenClipboard.argtypes = [wintypes.HWND]
        self.user32.OpenClipboard.restype = wintypes.BOOL

        self.user32.GetClipboardData.argtypes = [wintypes.UINT]
        self.user32.GetClipboardData.restype = wintypes.HANDLE

        self.user32.CloseClipboard.argtypes = []
        self.user32.CloseClipboard.restype = wintypes.BOOL

        self.kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalLock.restype = ctypes.c_void_p

        self.kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalUnlock.restype = wintypes.BOOL

        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.OpenProcess.restype = wintypes.HANDLE

        self.kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self.kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel32.CloseHandle.restype = wintypes.BOOL


class Win32ClipboardListener:
    """Passive opt-in Win32 clipboard observer with password-manager and secret exclusions."""

    def __init__(
        self,
        *,
        opt_in: bool = False,
        manager: Any | None = None,
        on_capture: Callable[[dict[str, Any]], Any] | None = None,
        on_purge: Callable[[], Any] | None = None,
        poll_interval_s: float = 0.25,
        max_entries: int = 200,
        max_age_seconds: float | None = 3600.0,
    ) -> None:
        self._opt_in = bool(opt_in)
        self._manager = manager
        self._on_capture = on_capture
        self._on_purge = on_purge
        self._poll_interval_s = max(0.05, float(poll_interval_s))
        self._max_entries = max(1, int(max_entries))
        self._max_age_seconds = None if max_age_seconds is None else max(0.1, float(max_age_seconds))

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._entries: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._last_sequence: int | None = None
        self.ignored_sensitive_count: int = 0
        self.deduplicated_count: int = 0
        self.poll_cycles: int = 0
        self._api: _Win32Api | None = None

    @property
    def opt_in(self) -> bool:
        with self._lock:
            return self._opt_in

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def _win32(self) -> _Win32Api:
        if self._api is None:
            self._api = _Win32Api()
        return self._api

    def get_clipboard_sequence_number(self) -> int:
        """Read current Win32 clipboard sequence counter via user32.GetClipboardSequenceNumber."""
        return int(self._win32().user32.GetClipboardSequenceNumber())

    def read_foreground_window_info(self) -> tuple[str, str]:
        """Return (executable_name, window_title) of the current foreground window safely."""
        api = self._win32()
        hwnd = api.user32.GetForegroundWindow()
        if not hwnd:
            return '', ''

        title = ''
        length = api.user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(min(length + 1, 2048))
            copied = api.user32.GetWindowTextW(hwnd, buf, len(buf))
            if copied > 0:
                title = buf.value

        pid = wintypes.DWORD(0)
        api.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        app_name = ''
        if pid.value:
            proc_handle = api.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if proc_handle:
                try:
                    size = wintypes.DWORD(1024)
                    path_buf = ctypes.create_unicode_buffer(size.value)
                    if api.kernel32.QueryFullProcessImageNameW(proc_handle, 0, path_buf, ctypes.byref(size)):
                        app_name = Path(path_buf.value).name
                finally:
                    api.kernel32.CloseHandle(proc_handle)

        return app_name, title

    def read_clipboard_unicode_text(self) -> str | None:
        """Read CF_UNICODETEXT from Win32 clipboard with guaranteed CloseClipboard/GlobalUnlock."""
        api = self._win32()
        if not api.user32.OpenClipboard(None):
            return None
        try:
            handle = api.user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return None
            ptr = api.kernel32.GlobalLock(handle)
            if not ptr:
                return None
            try:
                return ctypes.wstring_at(ptr)
            finally:
                api.kernel32.GlobalUnlock(handle)
        finally:
            api.user32.CloseClipboard()

    def _prune_locked(self, now: float) -> None:
        if self._max_age_seconds is not None:
            cutoff = now - self._max_age_seconds
            expired = [k for k, v in self._entries.items() if v['captured_at'] < cutoff]
            for k in expired:
                del self._entries[k]
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def process_clipboard_sample(
        self,
        text: str,
        app_name: str = '',
        window_title: str = '',
    ) -> dict[str, Any]:
        """Deterministically evaluate, filter, deduplicate, and store one clipboard sample."""
        with self._lock:
            if not self._opt_in:
                raise PermissionError('Win32ClipboardListener requires explicit opt_in=True')

            raw = str(text or '')
            normalized = raw.replace('\r\n', '\n').strip()
            if not normalized or len(normalized) > MAX_CLIPBOARD_CHARS:
                return {'captured': False, 'excluded': False, 'deduplicated': False, 'reason': 'empty_or_oversized'}

            if is_sensitive_foreground(app_name, window_title):
                self.ignored_sensitive_count += 1
                return {'captured': False, 'excluded': True, 'deduplicated': False, 'reason': 'sensitive_foreground_app'}

            if contains_sensitive_secret(normalized):
                self.ignored_sensitive_count += 1
                return {'captured': False, 'excluded': True, 'deduplicated': False, 'reason': 'sensitive_secret_pattern'}

            now = time.time()
            self._prune_locked(now)
            sha = hashlib.sha256(normalized.encode('utf-8')).hexdigest()

            if sha in self._entries:
                self.deduplicated_count += 1
                existing = self._entries[sha]
                existing['captured_at'] = now
                existing['source_app'] = str(app_name or '')[:120]
                existing['window_title'] = str(window_title or '')[:200]
                self._entries.move_to_end(sha)
                return {
                    'captured': False,
                    'excluded': False,
                    'deduplicated': True,
                    'content_sha256': sha,
                }

            entry = {
                'content_sha256': sha,
                'text': normalized,
                'source_app': str(app_name or '')[:120],
                'window_title': str(window_title or '')[:200],
                'captured_at': now,
            }
            self._entries[sha] = entry
            self._prune_locked(now)

            manager_receipt = None
            if self._manager is not None:
                manager_receipt = self._manager.clipboard_capture(
                    text=normalized,
                    source_app=entry['source_app'],
                    window_title=entry['window_title'],
                    opt_in=True,
                )
            if self._on_capture is not None:
                self._on_capture(dict(entry))

            return {
                'captured': True,
                'excluded': False,
                'deduplicated': False,
                'content_sha256': sha,
                'manager_receipt': manager_receipt,
            }

    def poll_once(self) -> dict[str, Any] | None:
        """Execute one passive sequence-number check and process change if observed."""
        with self._lock:
            if not self._opt_in:
                return None
            self.poll_cycles += 1
            seq = self.get_clipboard_sequence_number()
            if self._last_sequence is None:
                self._last_sequence = seq
                return None
            if seq == self._last_sequence:
                return None
            self._last_sequence = seq

        app_name, window_title = self.read_foreground_window_info()
        if is_sensitive_foreground(app_name, window_title):
            with self._lock:
                self.ignored_sensitive_count += 1
            return {'captured': False, 'excluded': True, 'deduplicated': False, 'reason': 'sensitive_foreground_app'}

        text = self.read_clipboard_unicode_text()
        if text is None:
            return None
        return self.process_clipboard_sample(text, app_name=app_name, window_title=window_title)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except PermissionError:
                break
            except Exception:
                # Clipboard ownership races or transient Win32 errors never crash the listener.
                pass
            self._stop_event.wait(self._poll_interval_s)

    def start(self, *, opt_in: bool | None = None) -> None:
        """Start passive polling thread only when explicit opt-in is enabled."""
        with self._lock:
            if opt_in is True:
                self._opt_in = True
            elif opt_in is False:
                self._opt_in = False
            if not self._opt_in:
                raise PermissionError('Cannot start Win32ClipboardListener without explicit opt_in=True')
            if self._thread is not None and self._thread.is_alive():
                return
            self._win32()
            self._last_sequence = self.get_clipboard_sequence_number()
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name='axx-win32-clipboard-listener',
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop the polling thread cleanly with blocking join so no threads or handles leak."""
        with self._lock:
            thread = self._thread
            self._stop_event.set()
        if thread is not None:
            thread.join(timeout=max(0.1, float(timeout)))
        with self._lock:
            if self._thread is not None and not self._thread.is_alive():
                self._thread = None

    def list_entries(self) -> list[dict[str, Any]]:
        """Return a snapshot of non-expired in-memory clipboard entries."""
        with self._lock:
            self._prune_locked(time.time())
            return [dict(v) for v in reversed(self._entries.values())]

    def disable_and_purge(self, timeout: float = 2.0) -> dict[str, Any]:
        """Revoke opt-in, stop polling thread cleanly, and purge captured clipboard history."""
        with self._lock:
            self._opt_in = False
        self.stop(timeout=timeout)
        with self._lock:
            purged_local = len(self._entries)
            self._entries.clear()
            self._last_sequence = None
        if self._manager is not None:
            if hasattr(self._manager, 'clipboard_purge'):
                self._manager.clipboard_purge()
            elif hasattr(self._manager, '_lock') and hasattr(self._manager, '_db'):
                with self._manager._lock, self._manager._db:
                    self._manager._db.execute('DELETE FROM nexus_clipboard_history')
        if self._on_purge is not None:
            self._on_purge()
        return {
            'opt_in': False,
            'running': self.is_running,
            'purged_entries': purged_local,
        }
