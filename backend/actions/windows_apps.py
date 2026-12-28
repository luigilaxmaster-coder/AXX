"""Windows Start application inventory, addressed by an observed application ID."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from difflib import SequenceMatcher

_cache = []
_updated = 0
_lock = threading.Lock()
_warm_lock = threading.Lock()
TTL = 60


def installed_apps(refresh=False):
    if os.name != 'nt':
        return []
    rows = _cache
    if rows and not refresh:
        # A Start-menu read takes 2-8 s: serve the last one now and renew it behind.
        if time.monotonic() - _updated >= TTL and not _lock.locked():
            warm()
        return list(rows)
    return _read_inventory(refresh)


def warm():
    """Refresh the observed inventory in the background at most once at a time."""
    if not _warm_lock.acquire(blocking=False):
        return

    def refresh():
        try:
            _renew()
        finally:
            _warm_lock.release()

    worker = threading.Thread(target=refresh, name='axx-app-inventory', daemon=True)
    try:
        worker.start()
    except RuntimeError:
        _warm_lock.release()
        raise


def _renew():
    try:
        _read_inventory(False)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass


def _read_inventory(refresh):
    global _cache, _updated
    asked = time.monotonic()
    with _lock:
        # Another caller may have finished the same read while this one waited.
        if _cache and (_updated >= asked or not refresh and time.monotonic() - _updated < TTL):
            return list(_cache)
        executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        # Fixed inventory query only. User text never becomes PowerShell source.
        script = "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); $ErrorActionPreference='Stop'; @(Get-StartApps | Select-Object Name,AppID) | ConvertTo-Json -Compress"
        try:
            # Get-StartApps must resolve the real signed-in user's Start menu.
            # A redirected/inherited LOCALAPPDATA (packaged hosts, per-task
            # profiles, tests) otherwise hides classic desktop applications.
            query_env = os.environ.copy()
            query_env.pop('LOCALAPPDATA', None)
            result = subprocess.run([str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
                                    capture_output=True, timeout=12, env=query_env,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise ValueError('Windows no pudo consultar las aplicaciones instaladas.')
            rows = json.loads(result.stdout.decode('utf-8-sig'))
            if not isinstance(rows, list) or len(rows) > 10000:
                raise ValueError('Inventario de aplicaciones inválido.')
            fresh = [{'name': r['Name'], 'app_id': r['AppID']} for r in rows
                     if isinstance(r, dict) and isinstance(r.get('Name'), str) and isinstance(r.get('AppID'), str)
                     and 0 < len(r['AppID']) <= 1024 and not any(ord(c) < 32 for c in r['AppID'])]
            if not fresh:
                raise ValueError('Inventario de aplicaciones vacío.')
        except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired):
            if _cache:
                _updated = time.monotonic()
                return list(_cache)
            raise
        _cache = fresh
        _updated = time.monotonic()
        return list(_cache)


def capability_status(app):
    """Keep installed-app discovery separate from per-action UIA readiness."""
    if not isinstance(app, dict) or not isinstance(app.get('name'), str) or not isinstance(app.get('app_id'), str):
        raise ValueError('Aplicación observada inválida.')
    return {**app, 'status': {'detected': True, 'registered_routes': ['axx.desktop.window.inspect', 'axx.desktop.window.set_value', 'axx.desktop.window.invoke'],
                             'generic_route_registered': True, 'app_specific_actions_validated': [],
                             'available': 'installed', 'control_availability': 'unknown'}}


def find_app(name, normalize):
    # installed_apps() returns cached rows and starts one background refresh
    # when they expire. Do not repeat the slow PowerShell query synchronously
    # after a miss: a new app becomes available on the next request once the
    # refresh completes, while existing matches stay fast and available.
    return _match(name, normalize, installed_apps())


def listed(name, normalize, exact=False):
    """Whether the last inventory has this program; never waits for Windows."""
    rows = [normalize(row['name']) for row in _cache]
    return bool(_squash(name)) and any(_squash(re.sub(r'[\d.\s]+$', '', row)) == _squash(name) or not exact and set(name.split()) <= set(row.split())
                                       for row in rows)


def _squash(text):
    return re.sub(r'[^a-z0-9ñ]+', '', text)


def _has_words(have, words):
    """«obs» is «OBS Studio», never «Obsidian»: whole words, except a long word being completed."""
    return all(any(h == w or len(w) >= 5 and h.startswith(w) for h in have) for w in words)


def _match(name, normalize, rows):
    wanted = _squash(name)
    if not wanted:
        return []
    # Windows can list one program twice (its installer and its own shortcut); one name is one program.
    unique = {}
    for row in rows:
        unique.setdefault(normalize(row['name']).strip(), row)
    rows = list(unique.values())
    exact = [row for row in rows if _squash(normalize(row['name'])) == wanted]
    if exact:
        return exact
    words = name.split()
    partial = [row for row in rows if len(wanted) >= 3 and _has_words(re.findall(r'[a-z0-9ñ]+', normalize(row['name'])), words)]
    if partial:
        # Installers add helpers next to the program («Uninstall X», «X Help»): the plain one wins.
        main = [row for row in partial if not re.search(r'\b(?:uninstall|desinstalar|help|ayuda|readme|manual|documentation|website)\b', normalize(row['name']))]
        return main or partial
    # Speech recognition can alter one syllable. Only resolve a unique, strong
    # match to an application ID observed in the current Windows inventory.
    if len(wanted) < 5:
        return []
    ranked = sorted(((SequenceMatcher(None, wanted, _squash(normalize(row['name']))).ratio(), row) for row in rows),
                    key=lambda item: item[0], reverse=True)
    if not ranked or ranked[0][0] < 0.8:
        return []
    if len(ranked)>1 and ranked[0][0]-ranked[1][0]<0.15:
        return [row for score,row in ranked[:6] if score>=0.8 and ranked[0][0]-score<0.15]
    return [ranked[0][1]]
