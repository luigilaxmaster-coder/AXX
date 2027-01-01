"""Bind isolated browser profiles to Spaces. Effects still require CommandService approval."""
import json
import sqlite3
import threading
import uuid

from backend.workspaces.leases import StaleFencingTokenError


class SpaceBrowserBindings:
    def __init__(self, spaces, browsers, leases):
        self.spaces, self.browsers, self.leases = spaces, browsers, leases
        with spaces.lock, spaces.db:
            spaces.db.execute('CREATE TABLE IF NOT EXISTS space_browser_v1 (space_id TEXT PRIMARY KEY, binding TEXT NOT NULL)')

    def _space(self, sid):
        space = self.spaces._get(sid)
        if space['space_type'] != 'BROWSER' or space['lifecycle_state'] != 'READY':
            raise ValueError('A ready Browser Space is required')
        return space

    def _binding(self, sid):
        row = self.spaces.db.execute('SELECT binding FROM space_browser_v1 WHERE space_id=?', (sid,)).fetchone()
        return json.loads(row[0]) if row else None

    def _verify(self, binding):
        self.leases.verify_fencing_token(resource_type='browser_profile', resource_key=binding['profile_id'],
            owner_run_id=binding['owner_run_id'], fencing_token=binding['fencing_token'])

    @staticmethod
    def inputs(binding, operation):
        return {k: binding[k] for k in ('session_id', 'owner_run_id', 'fencing_token')} | {'operation': operation}

    def provision(self, sid):
        with self.spaces.lock:
            space = self._space(sid)
            old = self._binding(sid)
            if old:
                try:
                    self._verify(old)
                    if old['session_id'] in self.browsers.sessions:
                        return self.inputs(old, 'start')
                except StaleFencingTokenError:
                    pass
                self.browsers.retire(old['session_id'])
                self.leases.release_lease(old['lease_id'])
            identity = uuid.uuid4().hex
            profile = 'space-' + sid
            lease = self.leases.acquire_lease(lease_id=identity, owner_run_id=identity,
                resource_type='browser_profile', resource_key=profile, ttl_ms=3600000)
            try:
                self.browsers.create_isolated_session(session_id=identity, profile_id=profile, agent_id=space['owner_act_id'])
                binding = dict(session_id=identity, owner_run_id=identity, lease_id=identity,
                               profile_id=profile, fencing_token=lease['fencing_token'])
                with self.spaces.db:
                    self.spaces.db.execute('INSERT OR REPLACE INTO space_browser_v1 VALUES(?,?)', (sid, json.dumps(binding)))
                    self.spaces._event(sid, 'browser.provisioned', {})
                return self.inputs(binding, 'start')
            except Exception:
                self.browsers.retire(identity)
                self.leases.release_lease(identity)
                raise

    def operation(self, sid, operation, url=None):
        if operation not in ('stop', 'navigate'):
            raise ValueError('Unsupported browser operation')
        with self.spaces.lock:
            self._space(sid)
            viewers = getattr(self.spaces, 'viewers', None)
            if viewers is not None and not viewers.agent_control_allowed(sid):
                raise PermissionError('HUMAN_TAKEOVER_ACTIVE')
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Browser is not provisioned')
            self._verify(binding)
            inputs = self.inputs(binding, operation)
            if operation == 'navigate':
                from backend.workspaces.browser_sessions import public_origin
                public_origin(url)
                inputs['url'] = url
            return inputs

    def preview(self, sid):
        with self.spaces.lock:
            self._space(sid)
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Browser is not provisioned')
            self._verify(binding)
            return self.browsers.preview(binding['session_id'], binding['owner_run_id'], binding['fencing_token'])

    def observe(self, sid):
        """Read a leased browser page for an explicitly requested mission handoff."""
        with self.spaces.lock:
            self._space(sid)
            binding = self._binding(sid)
            if not binding:
                raise ValueError('Browser is not provisioned')
            self._verify(binding)
            return self.browsers._run_admitted(self.inputs(binding, 'observe'), threading.Event())

    def release(self, sid):
        with self.spaces.lock:
            self.spaces._get(sid)
            binding = self._binding(sid)
            if not binding:
                return
            if self.browsers.is_running(binding['session_id']):
                try:
                    self._verify(binding)
                except StaleFencingTokenError:
                    pass
                else:
                    raise ValueError('Stop the browser through the approved command first')
            self.browsers.retire(binding['session_id'])
            self.leases.release_lease(binding['lease_id'])
            with self.spaces.db:
                self.spaces.db.execute('DELETE FROM space_browser_v1 WHERE space_id=?', (sid,))
                self.spaces._event(sid, 'browser.released', {})

    def close(self):
        """Release only sessions owned by these Space bindings on shutdown."""
        with self.spaces.lock:
            try:
                rows = self.spaces.db.execute('SELECT binding FROM space_browser_v1').fetchall()
            except sqlite3.ProgrammingError:
                return
            for row in rows:
                binding = json.loads(row[0])
                self.browsers.retire(binding['session_id'])
                self.leases.release_lease(binding['lease_id'])
            try:
                with self.spaces.db:
                    self.spaces.db.execute('DELETE FROM space_browser_v1')
            except sqlite3.ProgrammingError:
                pass
