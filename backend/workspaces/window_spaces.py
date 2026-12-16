"""Window Spaces: bind a composite Win32 window identity to a Space through existing lease/UIA/Cua authorities."""
from __future__ import annotations

import json
import sqlite3
import uuid

from .leases import StaleFencingTokenError, build_window_identity_key, verify_window_identity
from .window_identity import read_window_identity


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
