"""AUTO WINDOW — automatic, identity-verified target selection over Win32/UIA.

Reuses the existing window enumeration and process identity authorities; it
never selects AXX itself as the default target, never falls back to the first
arbitrary window when the request is ambiguous, and returns structured target
identity (HWND, PID, process birth, executable, class, monitor/DPI/geometry)
for authorization and verification.
"""
from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from typing import Any

BLOCKED_PROCESSES = frozenset({
    'cmd.exe', 'powershell.exe', 'pwsh.exe', 'windowsterminal.exe', 'consent.exe',
    'credentialuibroker.exe', 'lockapp.exe', 'winlogon.exe', 'keepass.exe', '1password.exe',
    'axx.exe', 'axx-backend.exe', 'program manager',
    # Password managers and authenticators: never a capture or action target (same set the clipboard excludes).
    'keepassxc.exe', 'bitwarden.exe', 'lastpass.exe', 'dashlane.exe', 'enpass.exe', 'roboform.exe',
    'authy desktop.exe', 'authy.exe', 'yubioath-desktop.exe', 'yubico authenticator.exe',
})
SELF_PROCESSES = frozenset({'axx.exe', 'axx-backend.exe'})
SYSTEM_CLASSES = frozenset({'Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd'})
HELPER_TITLES = frozenset({'popuphost'})
HELPER_CLASS_HINTS = ('popupwindowsitebridge', 'desktopchildsitebridge')
STOPWORDS = frozenset({
    'abre', 'abrir', 'abreme', 'cierra', 'cerrar', 'cierrame', 'cierra', 'minimiza', 'maximiza',
    'restaura', 'mueve', 'mover', 'pon', 'ponme', 'quita', 'baja', 'sube', 'busca', 'buscar',
    'muestra', 'muestrame', 'dime', 'que', 'cual', 'como', 'donde', 'esta', 'este', 'esto',
    'eso', 'esa', 'ese', 'otro', 'otra', 'ventana', 'ventanas', 'aplicacion', 'aplicaciones',
    'programa', 'archivo', 'documento', 'pantalla', 'escritorio', 'ahora', 'mismo', 'misma',
    'puedes', 'podrias', 'quiero', 'necesito', 'por', 'favor', 'para', 'con', 'sin', 'una', 'uno',
    'los', 'las', 'del', 'de', 'la', 'el', 'en', 'y', 'o', 'a', 'un', 'mi', 'mis', 'tu', 'tus',
    'se', 'lo', 'le', 'al', 'copia', 'pega', 'envia', 'guarda', 'lee', 'escribe', 'señala',
    'senala', 'apunta', 'sigue', 'haz', 'hazlo', 'otra', 'vez', 'chin', 'poco', 'volumen',
    'musica', 'reproduce', 'pausa', 'reanuda', 'silencio', 'activa', 'usar', 'usa', 'trabaja',
})
APP_ALIASES: dict[str, tuple[str, ...]] = {
    'chrome': ('chrome', 'google chrome', 'chromium', 'google-chrome'),
    'edge': ('edge', 'microsoft edge', 'msedge'),
    'firefox': ('firefox', 'mozilla firefox'),
    'excel': ('excel', 'microsoft excel', 'xl'),
    'word': ('word', 'microsoft word', 'winword'),
    'powerpoint': ('powerpoint', 'microsoft powerpoint', 'powerpnt'),
    'notepad': ('notepad', 'bloc de notas'),
    'calculator': ('calculator', 'calculadora', 'calc'),
    'spotify': ('spotify',),
    'explorer': ('explorer', 'explorador', 'file explorer', 'explorador de archivos', 'carpeta'),
    'whatsapp': ('whatsapp',),
    'telegram': ('telegram',),
    'vscode': ('visual studio code', 'vs code', 'vscode', 'code'),
    'autocad': ('autocad', 'acad'),
    'blender': ('blender',),
    'obsidian': ('obsidian',),
    'figma': ('figma',),
    'paint': ('paint', 'mspaint', 'paint.net'),
    'snipping': ('recortes', 'snipping tool', 'snipping'),
    'settings': ('configuracion', 'ajustes', 'settings'),
    'teams': ('teams', 'microsoft teams'),
    'outlook': ('outlook',),
    'terminal': ('terminal', 'windows terminal'),
    'filezilla': ('filezilla',),
    'photoshop': ('photoshop',),
    'illustrator': ('illustrator',),
    'sketchup': ('sketchup',),
}
_PROCESS_HINTS: dict[str, tuple[str, ...]] = {
    'chrome': ('chrome.exe', 'chrome'),
    'edge': ('msedge.exe', 'msedge'),
    'firefox': ('firefox.exe', 'firefox'),
    'excel': ('excel.exe',),
    'word': ('winword.exe',),
    'powerpoint': ('powerpnt.exe',),
    'notepad': ('notepad.exe',),
    'calculator': ('calculatorapp.exe', 'calculator.exe', 'calc.exe'),
    'spotify': ('spotify.exe',),
    'explorer': ('explorer.exe',),
    'whatsapp': ('whatsapp.exe',),
    'telegram': ('telegram.exe',),
    'vscode': ('code.exe',),
    'autocad': ('acad.exe',),
    'blender': ('blender.exe',),
    'obsidian': ('obsidian.exe',),
    'figma': ('figma.exe',),
    'paint': ('mspaint.exe', 'paintdotnet.exe'),
    'snipping': ('snippingtool.exe',),
    'settings': ('systemsettings.exe',),
    'teams': ('ms-teams.exe', 'teams.exe'),
    'outlook': ('outlook.exe',),
    'terminal': ('windowsterminal.exe', 'wt.exe'),
    'filezilla': ('filezilla.exe',),
    'photoshop': ('photoshop.exe',),
    'illustrator': ('illustrator.exe',),
    'sketchup': ('sketchup.exe',),
}
_ALIAS_FOR_PROCESS: dict[str, str] = {}
for _key, _hints in _PROCESS_HINTS.items():
    for _hint in _hints:
        _ALIAS_FOR_PROCESS.setdefault(_hint.casefold(), _key)

_STATE_LOCK = threading.RLock()
_LAST_TARGETS: dict[str, dict[str, Any]] = {}
_GLOBAL_LAST: dict[str, Any] = {}


def plain(value: Any) -> str:
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in text if not unicodedata.combining(c))


def tokens(value: Any) -> list[str]:
    return [t for t in re.findall(r'[a-z0-9_.-]+', plain(value)) if t]


def is_helper_window(title: Any, class_name: Any) -> bool:
    """Ignore framework popup/site-bridge windows (e.g. WinUI PopupHost)."""
    title_norm = str(title or '').strip().casefold()
    class_norm = str(class_name or '').casefold()
    return (title_norm in HELPER_TITLES
            or any(hint in class_norm for hint in HELPER_CLASS_HINTS))


def _process_info(pid: int) -> dict[str, Any]:
    try:
        import psutil
        proc = psutil.Process(pid)
        return {'process_name': proc.name(), 'executable': proc.exe(), 'process_started': proc.create_time()}
    except Exception:
        return {'process_name': '', 'executable': '', 'process_started': None}


def _geometry(window_id: int, pid: int) -> dict[str, Any]:
    try:
        from backend.actions import windows_automation as uia
        geometry = uia.observe_geometry(window_id)
        bounds = geometry.get('window_bounds')
        monitors = geometry.get('monitors') or []
        monitor = None
        if isinstance(bounds, dict) and monitors:
            cx = bounds.get('x', 0) + max(1, bounds.get('width', 0)) // 2
            cy = bounds.get('y', 0) + max(1, bounds.get('height', 0)) // 2
            monitor = next((m for m in monitors if m.get('x', 0) <= cx < m.get('x', 0) + m.get('width', 0)
                            and m.get('y', 0) <= cy < m.get('y', 0) + m.get('height', 0)), None)
        return {'bounds': bounds, 'monitors': monitors, 'monitor': monitor,
                'minimized': bool(geometry.get('minimized'))}
    except Exception:
        return {'bounds': None, 'monitors': [], 'monitor': None, 'minimized': None}


def enrich(row: dict[str, Any], *, geometry: bool = False) -> dict[str, Any]:
    window_id = row.get('window_id') if isinstance(row.get('window_id'), int) else row.get('hwnd')
    pid = row.get('pid')
    info = _process_info(pid) if isinstance(pid, int) and pid > 0 else {
        'process_name': '', 'executable': '', 'process_started': None}
    process_name = str(info.get('process_name') or '').casefold()
    title = str(row.get('title') or '')
    class_name = str(row.get('class_name') or '')
    app_key = _ALIAS_FOR_PROCESS.get(process_name, '')
    if not app_key and process_name == 'applicationframehost.exe' and title.strip():
        # UWP/WinUI apps (Calculator, Settings, ...) run under ApplicationFrameHost.exe;
        # their identity comes from the exact window title/alias, never substrings.
        title_norm = plain(title).strip()
        title_words = set(tokens(title_norm))
        for key, aliases in APP_ALIASES.items():
            for alias in (key, *aliases):
                alias_norm = plain(alias).strip()
                if len(alias_norm) >= 3 and (alias_norm in title_words or alias_norm == title_norm):
                    app_key = key
                    break
            if app_key:
                break
    item = {
        'window_id': window_id, 'hwnd': window_id, 'pid': pid, 'title': title[:512],
        'class_name': class_name, 'foreground': bool(row.get('foreground')),
        'process_name': info.get('process_name') or '', 'executable': info.get('executable') or '',
        'process_started': info.get('process_started'),
        'is_self': process_name in SELF_PROCESSES,
        'blocked': (process_name in BLOCKED_PROCESSES or class_name in SYSTEM_CLASSES
                    or is_helper_window(title, class_name)),
        'app_key': app_key,
    }
    if geometry:
        item.update(_geometry(window_id, pid) if isinstance(window_id, int) and isinstance(pid, int) else {
            'bounds': None, 'monitors': [], 'monitor': None, 'minimized': None})
        item['dpi_scale'] = None  # native capture uses physical pixels; DPI metadata comes from Tk/Win32 only when available
    return item


def list_candidates(*, geometry: bool = False) -> list[dict[str, Any]]:
    """Read-only enumeration of normal, visible top-level windows with identity."""
    from backend.actions import windows_automation as uia
    try:
        rows = uia.list_windows(include_untitled=False)
    except Exception:
        return []
    result = []
    for row in rows:
        item = enrich(dict(row), geometry=geometry)
        if not item.get('window_id') or not item.get('pid'):
            continue
        if item['blocked'] or item['is_self']:
            continue
        result.append(item)
    return result


def _matches_app(item: dict[str, Any], app_key: str) -> bool:
    if item.get('app_key') == app_key:
        return True
    hints = _PROCESS_HINTS.get(app_key, (app_key,))
    proc = str(item.get('process_name') or '').casefold()
    exe = str(item.get('executable') or '').casefold()
    if any(hint.casefold() in {proc, exe} or hint.casefold() in proc for hint in hints):
        return True
    # UWP/WinUI apps (Calculator, Settings, ...) are hosted by ApplicationFrameHost.exe;
    # their identity is carried by the exact application title/alias, never by an
    # arbitrary substring of unrelated windows.
    if proc == 'applicationframehost.exe':
        title = plain(item.get('title') or '')
        title_words = set(tokens(title))
        for alias in (app_key, *APP_ALIASES.get(app_key, ())):
            alias_norm = plain(alias).strip()
            if len(alias_norm) >= 3 and (alias_norm in title_words or alias_norm == title):
                return True
    return False


def app_windows(name: str, windows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Open windows of one named program, found by its process: a word in a document title never counts."""
    def squash(value: Any) -> str:
        return re.sub(r'[^a-z0-9]+', '', plain(value))
    from backend.actions.command_language import target_name
    # «guasap», «anti gravity»: closing knows the same spoken names as opening.
    wanted = squash(target_name(name, 'voice'))
    if len(wanted) < 2:
        return []
    key = next((key for key, aliases in APP_ALIASES.items()
                if wanted in {squash(alias) for alias in (key, *aliases)}), None)
    exact, close = [], []
    for item in (list_candidates() if windows is None else windows):
        process = squash(str(item.get('process_name') or '').casefold().removesuffix('.exe'))
        title = str(item.get('title') or '')
        if key and _matches_app(item, key) or process == wanted or (
                process == 'applicationframehost' and squash(title) == wanted):
            exact.append(item)
        elif len(wanted) >= 4 and process.startswith(wanted) or (
                # Programs sign their windows last: «Informe - Contaplus».
                len(wanted) >= 4 and squash(re.split(r'\s[-–—|]\s', title)[-1]) == wanted):
            close.append(item)
    return exact or close


def _mentioned_apps(query: str) -> list[str]:
    text = plain(query)
    words = tokens(text)
    word_set = set(words)
    found: list[tuple[int, str]] = []
    for key, aliases in APP_ALIASES.items():
        best = None
        for alias in (key, *aliases):
            alias_norm = plain(alias)
            if alias_norm in word_set:
                pos = words.index(alias_norm)
                best = pos if best is None else min(best, pos)
            elif ' ' in alias_norm and alias_norm in text:
                best = 0 if best is None else min(best, 0)
            elif len(alias_norm) >= 5 and alias_norm in text and alias_norm not in STOPWORDS:
                best = 0 if best is None else min(best, 0)
        if best is not None:
            found.append((best, key))
    return [key for _, key in sorted(found)]


def _query_tokens(query: str) -> set[str]:
    return {t for t in tokens(query) if len(t) >= 3 and t not in STOPWORDS}


def _app_allowed(item: dict[str, Any], allowed_apps: list[str] | None, excluded_apps: list[str] | None) -> bool:
    if not _is_allowed_by_rule(item, excluded_apps, exclude=True):
        return False
    return _is_allowed_by_rule(item, allowed_apps, exclude=False)


def _rule_matches(item: dict[str, Any], rule: str) -> bool:
    token = plain(rule).strip()
    if not token:
        return False
    # Structured match against process/executable and known app aliases; title
    # matching is restricted to explicit app aliases, never arbitrary words.
    proc = str(item.get('process_name') or '').casefold()
    exe = str(item.get('executable') or '').casefold()
    title = plain(item.get('title') or '')
    for key, aliases in APP_ALIASES.items():
        if any(plain(alias) == token for alias in (key, *aliases)):
            if _matches_app(item, key):
                return True
    if token in proc or token == proc.removesuffix('.exe') or token in exe.replace('\\', '/').rsplit('/', 1)[-1]:
        return True
    if len(token) >= 4 and token in proc:
        return True
    return False


def _is_allowed_by_rule(item: dict[str, Any], rules: list[str] | None, *, exclude: bool) -> bool:
    if not rules:
        return True
    matched = any(_rule_matches(item, rule) for rule in rules)
    return not matched if exclude else matched


def allowed_apps_for(item: dict[str, Any], allowed_apps: list[str] | None, excluded_apps: list[str] | None) -> bool:
    return _app_allowed(item, allowed_apps, excluded_apps)


def remember_target(item: dict[str, Any] | None, *, conversation_id: str | None = None) -> None:
    if not isinstance(item, dict) or not item.get('window_id'):
        return
    snapshot = {k: item.get(k) for k in (
        'window_id', 'hwnd', 'pid', 'title', 'class_name', 'foreground', 'process_name',
        'executable', 'process_started', 'app_key', 'bounds', 'monitor')}
    snapshot['selected_at'] = time.time()
    with _STATE_LOCK:
        if conversation_id:
            _LAST_TARGETS[conversation_id] = snapshot
        _GLOBAL_LAST.clear()
        _GLOBAL_LAST.update(snapshot)


def last_target(conversation_id: str | None = None) -> dict[str, Any] | None:
    with _STATE_LOCK:
        if conversation_id and conversation_id in _LAST_TARGETS:
            return dict(_LAST_TARGETS[conversation_id])
        return dict(_GLOBAL_LAST) if _GLOBAL_LAST else None


def clear_targets() -> None:
    with _STATE_LOCK:
        _LAST_TARGETS.clear()
        _GLOBAL_LAST.clear()


def resolve_window(query: str = '', *, conversation_id: str | None = None,
                   allowed_apps: list[str] | None = None, excluded_apps: list[str] | None = None,
                   windows: list[dict[str, Any]] | None = None,
                   last: dict[str, Any] | None = None,
                   fallback_to_recent: bool = True) -> dict[str, Any]:
    """Resolve the relevant application window for a natural-language request.

    Returns status FOUND, AMBIGUOUS, NOT_FOUND or UNAUTHORIZED with structured
    identity and candidate list. It never returns AXX itself as default.
    """
    candidates = [enrich(dict(w)) if 'process_name' not in w else dict(w)
                  for w in (windows if windows is not None else list_candidates())]
    # Never trust caller-supplied safety flags: recompute identity guards from
    # the process/class fields for every candidate, enriched or injected.
    for w in candidates:
        proc = str(w.get('process_name') or '').casefold()
        if not proc and isinstance(w.get('pid'), int) and w.get('pid') > 0:
            info = _process_info(w['pid'])
            w.update(info)
            proc = str(info.get('process_name') or '').casefold()
        class_name = str(w.get('class_name') or '')
        w['is_self'] = proc in SELF_PROCESSES
        w['blocked'] = (proc in BLOCKED_PROCESSES or class_name in SYSTEM_CLASSES
                        or is_helper_window(w.get('title'), class_name))
        if not w.get('app_key'):
            w['app_key'] = _ALIAS_FOR_PROCESS.get(proc, '')
    usable = [w for w in candidates if not w.get('blocked') and not w.get('is_self')
              and _app_allowed(w, allowed_apps, excluded_apps)]
    if not usable:
        return {'status': 'NOT_FOUND', 'window': None, 'targets': [],
                'candidates': [], 'reason': 'No hay aplicaciones autorizadas abiertas.'}
    last = last or last_target(conversation_id)
    mentioned = _mentioned_apps(query)
    wanted_tokens = _query_tokens(query)

    def rank(w: dict[str, Any], mention_rank: int = 0, title_hits: int = 0):
        is_last = bool(last and last.get('window_id') == w.get('window_id') and last.get('pid') == w.get('pid'))
        return (-title_hits, mention_rank, 0 if is_last else 1, 0 if w.get('foreground') else 1, str(w.get('title') or ''))

    if mentioned:
        targets: list[dict[str, Any]] = []
        missing: list[str] = []
        ambiguous: list[dict[str, Any]] = []
        for app_key in mentioned:
            hits = [w for w in usable if _matches_app(w, app_key)]
            if not hits:
                missing.append(app_key)
                continue
            # Title words from the request disambiguate multiple windows of the same app.
            scored = []
            for w in hits:
                title_words = set(tokens(w.get('title') or ''))
                hits_count = len(wanted_tokens & title_words)
                scored.append((rank(w, title_hits=hits_count), w))
            scored.sort(key=lambda pair: pair[0])
            top = scored[0][1]
            # If several windows of the mentioned app remain equally good and no title/last hint chooses one,
            # ask for a brief clarification instead of guessing.
            tied = [w for key, w in scored if key[:3] == scored[0][0][:3]]
            if len(tied) > 1 and not (last and any(t.get('window_id') == last.get('window_id') and t.get('pid') == last.get('pid') for t in tied)):
                ambiguous = tied[:6]
                break
            targets.append(top)
        if ambiguous:
            return {'status': 'AMBIGUOUS', 'window': None, 'targets': [],
                    'candidates': [{'window_id': w['window_id'], 'pid': w['pid'], 'title': w['title'],
                                    'app': w.get('app_key') or w.get('process_name')} for w in ambiguous],
                    'reason': 'Hay varias ventanas equivalentes; indica cuál quieres usar.'}
        if missing:
            return {'status': 'NOT_FOUND', 'window': None, 'targets': [],
                    'candidates': [{'window_id': w['window_id'], 'pid': w['pid'], 'title': w['title']} for w in usable[:8]],
                    'reason': 'No encontré ninguna ventana abierta de ' + ', '.join(missing) + '.'}
        chosen = targets[0]
        remember_target(chosen, conversation_id=conversation_id)
        return {'status': 'FOUND', 'window': chosen, 'targets': targets, 'candidates': [],
                'reason': 'Aplicación identificada automáticamente', 'mentioned': mentioned}
    # No explicit app mention: the real foreground external window always wins
    # so switching windows updates Auto Window automatically. AXX itself is
    # excluded from `usable`, so while the user types in AXX the last relevant
    # target remains the best answer.
    foreground = next((w for w in usable if w.get('foreground')), None)
    if foreground:
        remember_target(foreground, conversation_id=conversation_id)
        return {'status': 'FOUND', 'window': foreground, 'targets': [foreground], 'candidates': [],
                'reason': 'Ventana activa relevante', 'mentioned': []}
    if last:
        match = next((w for w in usable if w.get('window_id') == last.get('window_id')
                      and w.get('pid') == last.get('pid')), None)
        if match:
            remember_target(match, conversation_id=conversation_id)
            return {'status': 'FOUND', 'window': match, 'targets': [match], 'candidates': [],
                    'reason': 'Última aplicación relevante', 'mentioned': []}
    if not fallback_to_recent:
        return {'status': 'AMBIGUOUS', 'window': None, 'targets': [],
                'candidates': [{'window_id': w['window_id'], 'pid': w['pid'], 'title': w['title']} for w in usable[:6]],
                'reason': 'Indica en qué aplicación quieres trabajar.'}
    # Otherwise the topmost external window in z-order.
    chosen = usable[0]
    remember_target(chosen, conversation_id=conversation_id)
    return {'status': 'FOUND', 'window': chosen, 'targets': [chosen], 'candidates': [],
            'reason': 'Aplicación externa más reciente', 'mentioned': []}


def identity_matches(identity: dict[str, Any] | None, expected: dict[str, Any] | None) -> bool:
    if not isinstance(identity, dict) or not isinstance(expected, dict):
        return False
    if identity.get('window_id') != expected.get('window_id') or identity.get('pid') != expected.get('pid'):
        return False
    if expected.get('process_started') is not None and identity.get('process_started') != expected.get('process_started'):
        return False
    return True


def current_identity(window_id: int, pid: int) -> dict[str, Any] | None:
    """Re-read exact live identity for a window/pid pair."""
    from backend.actions import windows_automation as uia
    rows = [r for r in uia.list_windows(include_untitled=False) if r.get('window_id') == window_id and r.get('pid') == pid]
    if not rows:
        return None
    item = enrich(dict(rows[0]))
    expected = last_target()
    if expected and expected.get('window_id') == window_id and expected.get('pid') == pid:
        if expected.get('process_started') and item.get('process_started') != expected.get('process_started'):
            return None
    return item


def status(conversation_id: str | None = None) -> dict[str, Any]:
    target = last_target(conversation_id)
    return {'mode': 'AUTO_WINDOW', 'target': target,
            'application': (target or {}).get('process_name') or (target or {}).get('app_key') or None,
            'title': (target or {}).get('title'), 'selected_at': (target or {}).get('selected_at')}
