"""Window Spaces: bind a composite Win32 window identity to a Space through existing lease/UIA/Cua authorities."""
from __future__ import annotations

import json
import sqlite3
import uuid

from .leases import StaleFencingTokenError, build_window_identity_key, verify_window_identity
from .window_identity import read_window_identity

_SENSITIVE_PROCESSES = frozenset({
    '1password.exe', 'keepass.exe', 'keepassxc.exe', 'bitwarden.exe',
    'dashlane.exe', 'lastpass.exe', 'roboform.exe', 'enpass.exe',
    'nordpass.exe', 'protonpass.exe', 'authy.exe',
})
_WINDOW_ACTIONS = frozenset({'focus', 'minimize', 'restore', 'resize'})


def list_eligible_windows(limit: int = 40) -> list[dict]:
    """Enumerate visible top-level Windows eligible for explicit Space binding (excludes password managers)."""
    import os
    if os.name != 'nt':
        return []
    try:
        from backend.actions import windows_automation as uia
        raw = uia.list_windows() if hasattr(uia, 'list_windows') else []
    except Exception:
        raw = []
    out: list[dict] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        hwnd = int(item.get('hwnd') or item.get('window_id') or 0)
        pid = int(item.get('pid') or 0)
        title = str(item.get('title') or '').strip()
        proc = str(item.get('process_name') or uia.process_name(pid) or '').strip()
        if hwnd <= 0 or pid <= 0 or not title:
            continue
        # A program that hides its name could be a password manager: it is not offered either.
        if not proc or proc.lower() in _SENSITIVE_PROCESSES:
            continue
        out.append({
            'hwnd': hwnd,
            'pid': pid,
            'title': title[:160],
            'process_name': proc[:120],
            'class_name': str(item.get('class_name') or '')[:120],
            'bounds': item.get('bounds') or item.get('rect'),
            'monitor': item.get('monitor'),
        })
        if len(out) >= limit:
            break
    return out


class WindowSpaceBindings:
    def __init__(self, spaces, leases):
        self.spaces, self.leases = spaces, leases
        with spaces.lock, spaces.db:
            spaces.db.execute(
                'CREATE TABLE IF NOT EXISTS space_window_v1 '
                '(space_id TEXT PRIMARY KEY, binding TEXT NOT NULL)')

    def _space(self, sid):
        space = self.spaces._get(sid)
        if space.get('space_type') != 'WINDOW' or space['lifecycle_state'] != 'READY':
            raise ValueError('A ready Window Space is required')
        return space

    def _binding(self, sid):
        row = self.spaces.db.execute(
            'SELECT binding FROM space_window_v1 WHERE space_id=?', (sid,)).fetchone()
        return json.loads(row[0]) if row else None

    def _verify(self, binding):
        self.leases.verify_fencing_token(
            resource_type='window', resource_key=binding['window_key'],
            owner_run_id=binding['owner_run_id'], fencing_token=binding['fencing_token'])

    @staticmethod
    def public(binding):
        return {k: binding[k] for k in (
            'session_id', 'owner_run_id', 'fencing_token', 'hwnd', 'pid', 'window_key', 'state')}

    def bind(self, sid, body):
        if not isinstance(body, dict) or set(body) != {'hwnd', 'pid'}:
            raise ValueError('Invalid window binding request')
        hwnd, pid = body['hwnd'], body['pid']
        if type(hwnd) is not int or type(pid) is not int or hwnd <= 0 or pid <= 0:
            raise ValueError('Exact window identity required')
        live = read_window_identity(hwnd)
        if not isinstance(live, dict) or not live.get('exists'):
            raise ValueError('Window does not exist')
        if int(live.get('pid', 0)) != pid:
            raise ValueError('Window process changed')
        key = build_window_identity_key(
            hwnd=hwnd, pid=pid,
            process_start_ms=int(live['process_start_ms']),
            class_name=str(live['class_name']),
            process_name=str(live.get('process_name', '')))
        with self.spaces.lock:
            self._space(sid)
            old = self._binding(sid)
            if old:
                if old['window_key'] == key:
                    try:
                        self._verify(old)
                        return {'binding': self.public(old), 'fresh': False}
                    except StaleFencingTokenError:
                        pass
                self.leases.release_lease(old['lease_id'])
            identity = uuid.uuid4().hex
            lease = self.leases.acquire_lease(
                lease_id=identity, owner_run_id=identity, resource_type='window',
                resource_key=key, ttl_ms=3600000)
            binding = dict(
                session_id=identity, owner_run_id=identity, lease_id=identity,
                fencing_token=lease['fencing_token'], hwnd=hwnd, pid=pid,
                window_key=key, state='bound')
            try:
                with self.spaces.db:
                    self.spaces.db.execute(
                        'INSERT OR REPLACE INTO space_window_v1 VALUES(?,?)',
                        (sid, json.dumps(binding)))
                    self.spaces._event(sid, 'window.bound', {'hwnd': hwnd, 'pid': pid})
                return {'binding': self.public(binding), 'fresh': True}
            except Exception:
                self.leases.release_lease(identity)
                raise

    def observe(self, sid):
        with self.spaces.lock:
            self._space(sid)
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Window Space is not bound')
            self._verify(binding)
        live = read_window_identity(binding['hwnd'])
        verify_window_identity(binding['window_key'], live)
        from backend.actions import windows_automation as uia
        observed = uia.inspect_controls(binding['hwnd'], binding['pid'])
        return {'binding': self.public(binding), 'window': live, 'observation': observed}

    def operation(self, sid, operation, parameters):
        if operation != 'invoke':
            raise ValueError('Unsupported window operation')
        if not isinstance(parameters, dict) or set(parameters) != {'control_id', 'postcondition'}:
            raise ValueError('Invalid window invoke parameters')
        control_id = parameters['control_id']
        postcondition = parameters['postcondition']
        if not isinstance(control_id, str) or not 1 <= len(control_id) <= 160:
            raise ValueError('Invalid control id')
        if (not isinstance(postcondition, dict) or set(postcondition) != {'automation_id', 'field', 'equals'}
                or postcondition['field'] not in ('value', 'label')):
            raise ValueError('Invalid postcondition')
        with self.spaces.lock:
            self._space(sid)
            viewers = getattr(self.spaces, 'viewers', None)
            if viewers is not None and not viewers.agent_control_allowed(sid):
                raise PermissionError('HUMAN_TAKEOVER_ACTIVE')
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Window Space is not bound')
            self._verify(binding)
            live = read_window_identity(binding['hwnd'])
            verify_window_identity(binding['window_key'], live)
            return {
                'owner_run_id': binding['owner_run_id'],
                'fencing_token': binding['fencing_token'],
                'window_key': binding['window_key'],
                'hwnd': binding['hwnd'],
                'pid': binding['pid'],
                'control_id': control_id,
                'postcondition': postcondition,
            }

    def window_action(self, sid, action, bounds=None):
        """Perform a verified Win32 window action (focus/minimize/restore/resize) on a bound Window Space."""
        import os
        if action not in _WINDOW_ACTIONS:
            raise ValueError('Acción de ventana no admitida')
        with self.spaces.lock:
            self._space(sid)
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Window Space is not bound')
            self._verify(binding)
            live = read_window_identity(binding['hwnd'])
            verify_window_identity(binding['window_key'], live)
            hwnd = int(binding['hwnd'])
        if os.name != 'nt':
            return {'ok': True, 'action': action, 'hwnd': hwnd, 'simulated': True}
        import ctypes
        user32 = ctypes.windll.user32
        SW_RESTORE, SW_MINIMIZE = 9, 6
        if action == 'focus':
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
        elif action == 'restore':
            user32.ShowWindow(hwnd, SW_RESTORE)
        elif action == 'minimize':
            user32.ShowWindow(hwnd, SW_MINIMIZE)
        elif action == 'resize':
            if not isinstance(bounds, dict):
                raise ValueError('Dimensiones de ventana inválidas')
            x = int(bounds.get('x', 0))
            y = int(bounds.get('y', 0))
            w = int(bounds.get('width', 0))
            h = int(bounds.get('height', 0))
            if not (200 <= w <= 7680 and 150 <= h <= 4320):
                raise ValueError('Dimensiones de ventana fuera de rango')
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.MoveWindow(hwnd, x, y, w, h, True)
        with self.spaces.lock, self.spaces.db:
            self.spaces._event(sid, 'window.action', {'action': action, 'hwnd': hwnd})
        return {'ok': True, 'action': action, 'hwnd': hwnd, 'window_key': binding['window_key']}

    def release(self, sid):
        with self.spaces.lock:
            self.spaces._get(sid)
            binding = self._binding(sid)
            if not binding:
                return
            self.leases.release_lease(binding['lease_id'])
            with self.spaces.db:
                self.spaces.db.execute('DELETE FROM space_window_v1 WHERE space_id=?', (sid,))
                self.spaces._event(sid, 'window.released', {})

    def close(self):
        with self.spaces.lock:
            try:
                rows = self.spaces.db.execute('SELECT binding FROM space_window_v1').fetchall()
            except sqlite3.ProgrammingError:
                return
            for row in rows:
                binding = json.loads(row[0])
                self.leases.release_lease(binding['lease_id'])
            try:
                with self.spaces.db:
                    self.spaces.db.execute('DELETE FROM space_window_v1')
            except sqlite3.ProgrammingError:
                pass
