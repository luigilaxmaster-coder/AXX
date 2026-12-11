"""Passive Opt-In Win32 Clipboard Listener (D-022 / B-004).

Security & privacy invariants:
- Fail-closed default: disabled unless explicitly initialized/started with opt_in=True.
- Password manager, private/incognito window, and secret/token/JWT/credit-card
  exclusions drop sensitive samples immediately without logging or persistence.
- Deduplicates via SHA-256 of normalized text without storing raw duplicates.
- Enforces bounded reads/retention and revocation at persistence admission.
- Ambiguous producers (including browser private-mode ambiguity) abstain.
- Purge fences stale observations even if a blocked native read outlives stop.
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
import unicodedata
from typing import Any, Callable

CF_UNICODETEXT = 13
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_CLIPBOARD_CHARS = 32768
GA_ROOT = 2
# Browser titles/clipboard helper windows do not establish private-mode identity.
# These sources abstain until an authenticated, privacy-aware source is available.
_UNVERIFIABLE_BROWSER_APPS = frozenset({
    'chrome.exe', 'msedge.exe', 'firefox.exe', 'brave.exe', 'opera.exe',
    'vivaldi.exe', 'chromium.exe', 'iexplore.exe', 'arc.exe',
})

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
    combined = unicodedata.normalize('NFKC', f'{app_name or ""} {window_title or ""}').casefold()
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

        self.user32.GetClipboardOwner.argtypes = []
        self.user32.GetClipboardOwner.restype = wintypes.HWND
        self.user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetAncestor.restype = wintypes.HWND
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.restype = ctypes.c_int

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

        self.kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
        self.kernel32.GlobalSize.restype = ctypes.c_size_t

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
        if type(opt_in) is not bool:
            raise ValueError('opt_in must be a boolean')
        self._opt_in = opt_in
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
        self._generation = 0
        self._purging = False
        self._purge_failed = False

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
        info = self._window_identity(self._win32().user32.GetForegroundWindow())
        return info['app'], info['title']

    def _window_identity(self, hwnd: int) -> dict[str, Any]:
        """Read bounded identity metadata with query-only process rights; no clipboard access."""
        api = self._win32()
        if not hwnd:
            return {'hwnd': 0, 'pid': 0, 'app': '', 'title': '', 'class': ''}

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

        class_buf = ctypes.create_unicode_buffer(256)
        api.user32.GetClassNameW(hwnd, class_buf, len(class_buf))
        return {'hwnd': int(hwnd), 'pid': int(pid.value), 'app': app_name,
                'title': title, 'class': class_buf.value}

    def _clipboard_origin(self) -> dict[str, Any] | None:
        api = self._win32()
        owner = api.user32.GetClipboardOwner()
        foreground = api.user32.GetForegroundWindow()
        if not owner or not foreground:
            return None
        root = api.user32.GetAncestor(owner, GA_ROOT)
        foreground_root = api.user32.GetAncestor(foreground, GA_ROOT)
        if not root or root != foreground_root:
            return None
        owner_info = self._window_identity(owner)
        info = self._window_identity(root)
        if (not info['pid'] or owner_info['pid'] != info['pid'] or
                not info['app'] or not info['title'] or not info['class']):
            return None
        if is_sensitive_foreground(info['app'], info['title']):
            return None
        if (info['app'].casefold() in _UNVERIFIABLE_BROWSER_APPS or
                info['class'].casefold().startswith(('chrome_', 'mozilla'))):
            return None
        return {**info, 'owner': int(owner), 'foreground': int(foreground)}

    def _read_locked_unicode_text(self) -> str | None:
        """Caller owns OpenClipboard; validate allocation before any memory copy."""
        api = self._win32()
        handle = api.user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        size = int(api.kernel32.GlobalSize(handle))
        if size < 2 or size % 2 or size > (MAX_CLIPBOARD_CHARS + 1) * 2:
            return None
        ptr = api.kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            raw = ctypes.string_at(ptr, size)
            end = next((i for i in range(0, size, 2) if raw[i:i + 2] == b'\x00\x00'), None)
            if end is None:
                return None
            try:
                return raw[:end].decode('utf-16-le', errors='strict')
            except UnicodeError:
                return None
        finally:
            api.kernel32.GlobalUnlock(handle)

    def _read_verified_snapshot(self, expected_sequence: int) -> dict[str, Any] | None:
        """Fail closed on ambiguous producer, delayed rendering or focus/sequence changes.

        The clipboard lock prevents other clipboard writers during this snapshot;
        stable owner/window metadata excludes detectable focus/identity changes.
        Consent is fenced separately at persistence admission, not by this lock.
        """
        api = self._win32()
        if not api.user32.OpenClipboard(None):
            return None
        try:
            if not expected_sequence or self.get_clipboard_sequence_number() != expected_sequence:
                return None
            origin = self._clipboard_origin()
            if origin is None:
                return None
            text = self._read_locked_unicode_text()
            if (text is None or self.get_clipboard_sequence_number() != expected_sequence or
                    self._clipboard_origin() != origin):
                return None
            return {'text': text, 'origin': origin, 'sequence': expected_sequence}
        finally:
            api.user32.CloseClipboard()

    def read_clipboard_unicode_text(self) -> str | None:
        """Compatibility helper, subject to the same consent/source fence as polling."""
        with self._lock:
            if not self._opt_in or self._stop_event.is_set() or self._purging or self._purge_failed:
                return None
            generation = self._generation
        sample = self._read_verified_snapshot(self.get_clipboard_sequence_number())
        with self._lock:
            if generation != self._generation or not self._opt_in or self._stop_event.is_set():
                return None
            return sample['text'] if sample else None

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
        *,
        _generation: int | None = None,
        _origin: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Deterministically evaluate, filter, deduplicate, and store one clipboard sample."""
        with self._lock:
            if _generation is not None and (self._generation != _generation or
                    not self._opt_in or self._stop_event.is_set()):
                return {'captured': False, 'excluded': True, 'deduplicated': False, 'reason': 'consent_generation_changed'}
            if not self._opt_in:
                raise PermissionError('Win32ClipboardListener requires explicit opt_in=True')
            if self._purging or self._purge_failed:
                return {'captured': False, 'excluded': True, 'deduplicated': False, 'reason': 'purge_pending'}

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
                existing['source_verification'] = 'win32_owner_snapshot' if _origin else 'caller_supplied_unverified'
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
                'source_verification': 'win32_owner_snapshot' if _origin else 'caller_supplied_unverified',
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
            if not self._opt_in or self._stop_event.is_set() or self._purging or self._purge_failed:
                return None
            generation = self._generation
            self.poll_cycles += 1
            seq = self.get_clipboard_sequence_number()
            if self._last_sequence is None:
                self._last_sequence = seq
                return None
            if seq == self._last_sequence:
                return None

        sample = self._read_verified_snapshot(seq)
        if sample is None:
            return None
        result = self.process_clipboard_sample(sample['text'], app_name=sample['origin']['app'],
            window_title=sample['origin']['title'], _generation=generation, _origin=sample['origin'])
        with self._lock:
            if generation == self._generation:
                self._last_sequence = seq
        return result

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
        if opt_in is not None and type(opt_in) is not bool:
            raise ValueError('opt_in must be a boolean')
        with self._lock:
            if opt_in is False:
                self._opt_in = False
                self._generation += 1
                self._stop_event.set()
            if not self._opt_in and opt_in is not True:
                raise PermissionError('Cannot start Win32ClipboardListener without explicit opt_in=True')
            if self._purging or self._purge_failed:
                raise RuntimeError('Clipboard purge must finish successfully before enabling capture')
            if self._thread is not None and self._thread.is_alive():
                if self._stop_event.is_set():
                    raise RuntimeError('Clipboard listener is still stopping')
                return
            self._win32()
            self._last_sequence = self.get_clipboard_sequence_number()
            self._generation += 1
            self._opt_in = True
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name='axx-win32-clipboard-listener',
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Fence capture immediately, then join boundedly; a pending native read stays stopped."""
        with self._lock:
            thread = self._thread
            self._generation += 1
            self._stop_event.set()
        if thread is not None and thread is not threading.current_thread():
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
            if self._purging:
                raise RuntimeError('Clipboard purge already in progress')
            self._purging = True
            self._generation += 1
            self._opt_in = False
        try:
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
        except Exception:
            with self._lock:
                self._purge_failed = True
            raise
        else:
            with self._lock:
                self._purge_failed = False
        finally:
            with self._lock:
                self._purging = False
        return {
            'opt_in': False,
            'running': self.is_running,
            'purged_entries': purged_local,
        }
