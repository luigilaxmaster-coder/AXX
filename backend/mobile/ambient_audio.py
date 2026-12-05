"""Ephemeral, explicitly approved PC/phone microphone relay.

The relay stores bounded PCM in memory only. It does not capture audio or start
microphones; the owner on each device must do that after explicit consent.
"""
from __future__ import annotations

from collections import deque
import secrets
import threading
import time


class AmbientAudioRelay:
    MAX_DURATION = 600.0
    IDLE_TIMEOUT = 15.0
    MAX_CHUNK = 32_000  # one second of 16 kHz mono signed 16-bit PCM
    MAX_BUFFER = 160_000  # five seconds; old audio is discarded, never persisted
    MAX_CHUNK_AGE = 5.0

    def __init__(self, store, clock=time.monotonic):
        self.store = store
        self.clock = clock
        self.lock = threading.RLock()
        self.session = None

    def _device_allowed(self, device_id):
        return any(d.get('device_id') == device_id and not d.get('revoked') and 'voice' in d.get('scopes', [])
                   for d in self.store.devices())

    def _close(self, reason):
        s = self.session
        if s:
            s['state'] = 'stopped'
            s['reason'] = reason
            s['chunks'].clear()
            s['bytes'] = 0
            s['lines'].clear()

    def _live(self):
        s = self.session
        if s and s['state'] in ('requested', 'approved', 'active'):
            now = self.clock()
            if not self._device_allowed(s['device_id']):
                self._close('permission_revoked')
            elif now >= s['expires'] or (s['state'] == 'active' and
                    (now - s['seen_phone'] > self.IDLE_TIMEOUT or now - s['seen_pc'] > self.IDLE_TIMEOUT)):
                self._close('expired')
        return s

    def _public(self, s):
        if not s:
            return None
        return {k: s[k] for k in ('session_id', 'device_id', 'direction', 'state', 'reason', 'dropped_chunks')}

    def request(self, device_id, direction):
        if direction not in ('pc_to_phone', 'phone_to_pc') or not self._device_allowed(device_id):
            raise ValueError('Device or direction is not authorized')
        with self.lock:
            current = self._live()
            if current and current['state'] != 'stopped':
                raise ValueError('Another microphone session is active')
            now = self.clock()
            self.session = {'session_id': secrets.token_hex(16), 'device_id': device_id,
                'direction': direction, 'state': 'requested', 'reason': None,
                'expires': now + 60.0, 'seen_phone': now, 'seen_pc': now, 'chunks': deque(),
                'bytes': 0, 'next_seq': 0, 'dropped_chunks': 0, 'lines': deque(maxlen=20), 'next_line': 0}
            return self._public(self.session)

    def approve_on_pc(self, session_id):
        with self.lock:
            s = self._require(session_id)
            if s['state'] != 'requested':
                raise ValueError('Session is not awaiting PC approval')
            s['state'] = 'approved'; s['seen_pc'] = self.clock()
            return self._public(s)

    def activate_from_phone(self, session_id, device_id):
        with self.lock:
            s = self._require(session_id, device_id)
            if s['state'] != 'approved':
                raise ValueError('Session needs explicit PC approval')
            now = self.clock()
            s.update(state='active', seen_phone=now, seen_pc=now, expires=now + self.MAX_DURATION)
            return self._public(s)

    def _require(self, session_id, device_id=None):
        s = self._live()
        if not s or s['session_id'] != session_id or (device_id is not None and s['device_id'] != device_id):
            raise ValueError('Unknown microphone session')
        if s['state'] == 'stopped':
            raise ValueError('Microphone session stopped')
        return s

    def heartbeat(self, session_id, party, device_id=None):
        with self.lock:
            s = self._require(session_id, device_id)
            if party not in ('pc', 'phone') or (party == 'phone' and device_id != s['device_id']):
                raise ValueError('Microphone participant not authorized')
            s['seen_' + party] = self.clock()
            return self._public(s)

    def write(self, session_id, source, sequence, pcm, device_id=None):
        if type(sequence) is not int or sequence < 0 or not isinstance(pcm, bytes) or not 0 < len(pcm) <= self.MAX_CHUNK or len(pcm) % 2:
            raise ValueError('Invalid PCM chunk')
        with self.lock:
            s = self._require(session_id, device_id)
            expected = 'pc' if s['direction'] == 'pc_to_phone' else 'phone'
            if s['state'] != 'active' or source != expected or (source == 'phone' and device_id != s['device_id']):
                raise ValueError('Audio source not authorized')
            if sequence != s['next_seq']:
                raise ValueError('Out-of-order audio chunk')
            s['next_seq'] += 1
            self._drop_expired(s)
            while s['chunks'] and s['bytes'] + len(pcm) > self.MAX_BUFFER:
                _, _, old = s['chunks'].popleft(); s['bytes'] -= len(old); s['dropped_chunks'] += 1
            s['chunks'].append((sequence, self.clock(), pcm)); s['bytes'] += len(pcm)

    def _drop_expired(self, s):
        now = self.clock()
        while s['chunks'] and now - s['chunks'][0][1] > self.MAX_CHUNK_AGE:
            _, _, old = s['chunks'].popleft(); s['bytes'] -= len(old); s['dropped_chunks'] += 1

    def read(self, session_id, sink, device_id=None):
        with self.lock:
            s = self._require(session_id, device_id)
            expected = 'phone' if s['direction'] == 'pc_to_phone' else 'pc'
            if s['state'] != 'active' or sink != expected or (sink == 'phone' and device_id != s['device_id']):
                raise ValueError('Audio recipient not authorized')
            self._drop_expired(s)
            if not s['chunks']:
                return None
            sequence, _, pcm = s['chunks'].popleft(); s['bytes'] -= len(pcm)
            return sequence, pcm

    def stop(self, session_id, device_id=None):
        with self.lock:
            s = self._live()
            if not s or s['session_id'] != session_id or (device_id is not None and s['device_id'] != device_id):
                raise ValueError('Unknown microphone session')
            if s['state'] == 'stopped':
                return self._public(s)
            self._close('user_stopped')
            return self._public(s)

    def publish_transcript(self, session_id, text):
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            raise ValueError('Invalid transcript segment')
        with self.lock:
            s = self._require(session_id)
            if s['state'] != 'active':
                raise ValueError('Microphone session is not active')
            sequence = s['next_line']; s['next_line'] += 1
            s['lines'].append((sequence, self.clock(), text.strip()))
            return sequence

    def transcript(self, session_id, device_id, after=-1):
        if type(after) is not int or after < -1:
            raise ValueError('Invalid transcript cursor')
        with self.lock:
            s = self._require(session_id, device_id)
            if s['state'] != 'active':
                raise ValueError('Microphone session is not active')
            now = self.clock()
            while s['lines'] and now - s['lines'][0][1] > 60:
                s['lines'].popleft()
            return [{'sequence': seq, 'text': text} for seq, _, text in s['lines'] if seq > after]

    def status(self):
        with self.lock:
            return self._public(self._live())

    def phone_status(self, device_id):
        with self.lock:
            s = self._live()
            return self._public(s) if s and s['device_id'] == device_id else None

    def disconnect(self, device_id=None):
        with self.lock:
            if self.session and (device_id is None or self.session['device_id'] == device_id):
                self._close('disconnected')
