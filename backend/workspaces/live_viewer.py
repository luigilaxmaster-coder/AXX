"""Authenticated live-viewer session state built on existing Space capture and input authorities."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import threading
import time
import uuid

from PIL import Image

from .leases import StaleFencingTokenError

VIEWER_MODES = ('desktop', 'browser')
VIEWER_STATES = ('active', 'human', 'disconnected', 'closed', 'replaced')


class LiveViewerService:
    """One high-frequency viewer per Space; captures stay on demand and are never fabricated."""

    def __init__(self, spaces, desktops=None, browsers=None):
        self.spaces, self.desktops, self.browsers = spaces, desktops, browsers
        self.lock = threading.RLock()
        self.sessions: dict[str, dict] = {}
        self.by_space: dict[str, str] = {}

    @staticmethod
    def _validate_viewport(value):
        if (not isinstance(value, dict) or set(value) != {'width', 'height'}
                or type(value['width']) is not int or type(value['height']) is not int
                or not 1 <= value['width'] <= 4096 or not 1 <= value['height'] <= 4096):
            raise ValueError('viewport requires bounded integer width and height')
        return {'width': value['width'], 'height': value['height']}

    def _public(self, session):
        return {
            'session_id': session['session_id'],
            'space_id': session['space_id'],
            'mode': session['mode'],
            'state': session['state'],
            'control': session['control'],
            'owner': session['owner'],
            'viewport': dict(session['viewport']),
            'source_size': dict(session['source_size']) if session.get('source_size') else None,
            'frame_id': session['frame_id'],
            'last_frame_at_ms': session.get('last_frame_at_ms'),
            'ack_frame_id': session['ack_frame_id'],
            'dropped_frames': session['dropped_frames'],
            'control_generation': session['control_generation'],
            'pending_human_actions': len(session['pending_tickets']),
            'last_error': session.get('last_error'),
        }

    def _session(self, sid, session_id):
        session = self.sessions.get(session_id)
        if not session or session['space_id'] != sid:
            raise ValueError('Viewer session not found in this Space')
        return session

    def _active_source(self, sid, mode):
        space = self.spaces._get(sid)
        if mode == 'desktop':
            if space.get('space_type') not in ('DESKTOP', 'REMOTE') or self.desktops is None:
                raise ValueError('Desktop viewer requires an active Desktop or Remote Space')
            binding = self.desktops._binding(sid)
            if not binding or binding.get('state') != 'running':
                raise ValueError('Desktop viewer requires a running bound session')
        elif mode == 'browser':
            if space.get('space_type') != 'BROWSER' or self.browsers is None:
                raise ValueError('Browser viewer requires an active Browser Space')
            binding = self.browsers._binding(sid)
            if not binding or not self.browsers.browsers.is_running(binding['session_id']):
                raise ValueError('Browser viewer requires a running browser binding')
        else:
            raise ValueError('Unsupported viewer mode')
        return space

    def open(self, sid, body):
        if not isinstance(body, dict) or not {'mode', 'viewport'}.issubset(body) or set(body) - {'mode', 'viewport', 'owner'}:
            raise ValueError('Invalid viewer open request')
        mode = body['mode']
        if mode not in VIEWER_MODES:
            raise ValueError('Unsupported viewer mode')
        viewport = self._validate_viewport(body['viewport'])
        owner = body.get('owner', 'owner')
        if not isinstance(owner, str) or not 1 <= len(owner) <= 120:
            raise ValueError('Invalid viewer owner')
        self._active_source(sid, mode)
        with self.lock:
            previous = self.by_space.get(sid)
            if previous and previous in self.sessions:
                self.sessions[previous]['state'] = 'replaced'
            session_id = uuid.uuid4().hex
            session = {
                'session_id': session_id, 'space_id': sid, 'mode': mode,
                'state': 'active', 'control': 'agent', 'owner': owner,
                'viewport': viewport, 'source_size': None,
                'frame_id': 0, 'last_frame': None, 'last_frame_at_ms': None,
                'ack_frame_id': 0, 'dropped_frames': 0, 'last_error': None,
                'control_generation': 0, 'control_token_hash': None,
                'pending_tickets': set(), 'control_actor': None,
                'opened_at_ms': int(time.time() * 1000),
            }
            self.sessions[session_id] = session
            self.by_space[sid] = session_id
        return self._public(session)

    def _adapt_frame(self, raw: bytes, mime: str, max_width):
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ('PNG', 'JPEG', 'WEBP'):
                raise ValueError('Unsupported viewer image format')
            source_width, source_height = image.size
            format_name = image.format
            output = image
            if max_width and source_width > max_width:
                ratio = max_width / source_width
                output = image.resize((max_width, max(1, int(round(source_height * ratio)))), Image.Resampling.LANCZOS)
            if output is image:
                return raw, source_width, source_height, mime, source_width, source_height
            buffer = io.BytesIO()
            if format_name == 'JPEG':
                output.convert('RGB').save(buffer, format='JPEG', quality=70, optimize=True)
                return (buffer.getvalue(), output.width, output.height, 'image/jpeg',
                        source_width, source_height)
            output.save(buffer, format='PNG', optimize=True)
            return (buffer.getvalue(), output.width, output.height, 'image/png',
                    source_width, source_height)

    def capture(self, sid, session_id, *, since_frame_id=0, ack_frame_id=None,
                force=False, max_width=None):
        with self.lock:
            session = self._session(sid, session_id)
            if session['state'] not in ('active', 'human'):
                raise ValueError('Viewer session is not active')
            if type(since_frame_id) is not int or since_frame_id < 0:
                raise ValueError('Invalid since_frame_id')
            if ack_frame_id is not None:
                if type(ack_frame_id) is not int or not 0 <= ack_frame_id <= session['frame_id']:
                    raise ValueError('Invalid ack_frame_id')
                session['ack_frame_id'] = max(session['ack_frame_id'], ack_frame_id)
            if max_width is not None and (type(max_width) is not int or not 32 <= max_width <= 2048):
                raise ValueError('Invalid max_width')
            latest = session['last_frame']
            if not force and latest is not None and since_frame_id == session['frame_id']:
                return {'session': self._public(session), 'frame': None, 'reason': 'up_to_date'}
            if (not force and latest is not None and ack_frame_id is not None
                    and ack_frame_id < session['frame_id']):
                session['dropped_frames'] += 1
                return {'session': self._public(session), 'frame': dict(latest),
                        'backpressure': True, 'coalesced': True}
            try:
                if session['mode'] == 'desktop':
                    captured = self.desktops.preview_frame(sid)
                    mime, encoded = 'image/png', captured['png_base64']
                    frame_sha = captured.get('frame_sha256')
                else:
                    mime, encoded = 'image/jpeg', self.browsers.preview(sid)
                    frame_sha = None
            except StaleFencingTokenError as exc:
                session['last_error'] = 'STALE_LEASE'
                raise
            except Exception as exc:
                session['last_error'] = str(exc)[:200]
                raise
            raw = base64.b64decode(encoded, validate=True)
            adapted, width, height, final_mime, source_width, source_height = self._adapt_frame(raw, mime, max_width)
            session['frame_id'] += 1
            now_ms = int(time.time() * 1000)
            session['source_size'] = {'width': source_width, 'height': source_height}
            session['last_frame_at_ms'] = now_ms
            frame = {
                'frame_id': session['frame_id'], 'timestamp_ms': now_ms,
                'mime': final_mime, 'width': width, 'height': height,
                'base64': base64.b64encode(adapted).decode('ascii'),
                'frame_sha256': frame_sha,
                'source': session['mode'], 'session_id': session_id,
            }
            session['last_frame'] = frame
            session['last_error'] = None
            with self.spaces.db:
                self.spaces._event(sid, 'viewer.frame.captured',
                                   {'session_id': session_id, 'frame_id': session['frame_id'],
                                    'timestamp_ms': now_ms})
            return {'session': self._public(session), 'frame': frame}

    def _check_control_token(self, session, token):
        expected = session.get('control_token_hash')
        if not isinstance(token, str) or not expected or not hmac.compare_digest(
                hashlib.sha256(token.encode('utf-8')).hexdigest(), expected):
            raise PermissionError('HUMAN_CONTROL_AUTHORIZATION_REQUIRED')

    def takeover(self, sid, body):
        if (not isinstance(body, dict) or set(body) not in (
                {'session_id', 'actor', 'engaged'},
                {'session_id', 'actor', 'engaged', 'control_token'})
                or not isinstance(body['actor'], str) or not 1 <= len(body['actor']) <= 120
                or type(body['engaged']) is not bool):
            raise ValueError('Invalid takeover request')
        with self.lock:
            session = self._session(sid, body['session_id'])
            if session['state'] not in ('active', 'human'):
                raise ValueError('Viewer session is not active')
            if body['engaged']:
                if session['state'] == 'human':
                    self._check_control_token(session, body.get('control_token'))
                token = uuid.uuid4().hex + uuid.uuid4().hex
                session['control_generation'] += 1
                session['control_token_hash'] = hashlib.sha256(token.encode('utf-8')).hexdigest()
                session['control_actor'] = body['actor']
                session['pending_tickets'].clear()
                session['state'], session['control'] = 'human', 'human'
                kind = 'viewer.human.takeover'
                public = dict(self._public(session), control_token=token)
            else:
                if session['state'] != 'human':
                    raise ValueError('Human control is not engaged')
                self._check_control_token(session, body.get('control_token'))
                if session['pending_tickets']:
                    raise ValueError('RECONCILE_PENDING_HUMAN_ACTIONS')
                session['control_generation'] += 1
                session['control_token_hash'] = None
                session['control_actor'] = None
                session['state'], session['control'] = 'active', 'agent'
                kind = 'viewer.human.returned'
                public = self._public(session)
            with self.spaces.db:
                self.spaces._event(sid, kind, {'session_id': session['session_id'], 'actor': body['actor'],
                                               'control_generation': session['control_generation']})
            return public

    def input(self, sid, body):
        if not isinstance(body, dict) or 'session_id' not in body or 'frame_id' not in body:
            raise ValueError('Invalid viewer input request')
        action = body.get('action')
        if action not in ('click', 'key', 'type'):
            raise ValueError('Unsupported viewer input action')
        with self.lock:
            session = self._session(sid, body['session_id'])
            if session['state'] != 'human' or session['control'] != 'human':
                raise PermissionError('HUMAN_TAKEOVER_REQUIRED')
            self._check_control_token(session, body.get('control_token'))
            if (body.get('control_generation') is not None
                    and body.get('control_generation') != session['control_generation']):
                raise PermissionError('STALE_CONTROL_GENERATION')
            if type(body['frame_id']) is not int or body['frame_id'] != session['frame_id']:
                raise ValueError('Stale viewer frame; refresh before input')
            if session['mode'] != 'desktop':
                raise ValueError('Browser viewer input requires an authorized browser operation')
            source = session.get('source_size')
            if not source:
                raise ValueError('Viewer frame dimensions unavailable')
            if action == 'click':
                x, y = body.get('x'), body.get('y')
                if (type(x) is not int or type(y) is not int
                        or not 0 <= x < session['viewport']['width']
                        or not 0 <= y < session['viewport']['height']):
                    raise ValueError('Coordinates outside viewer viewport')
                mapped_x = min(source['width'] - 1, int(x * source['width'] / session['viewport']['width']))
                mapped_y = min(source['height'] - 1, int(y * source['height'] / session['viewport']['height']))
                frame = session.get('last_frame') or {}
                if not frame.get('frame_sha256'):
                    raise ValueError('Desktop frame hash unavailable')
                params = {'x': mapped_x, 'y': mapped_y, 'frame_sha256': frame['frame_sha256']}
                mapped = {'x': mapped_x, 'y': mapped_y}
            else:
                if len(set(body) - {'session_id', 'frame_id', 'action', 'key', 'text',
                                    'control_token', 'control_generation'}) > 0:
                    raise ValueError('Unexpected input parameters')
                frame = session.get('last_frame') or {}
                if not frame.get('frame_sha256'):
                    raise ValueError('Desktop frame hash unavailable')
                if action == 'key':
                    params = {'key': body.get('key'), 'frame_sha256': frame['frame_sha256']}
                    mapped = {'key': body.get('key')}
                else:
                    params = {'text': body.get('text'), 'frame_sha256': frame['frame_sha256']}
                    mapped = {'text_length': len(body.get('text') or '')}
            try:
                inputs = self.desktops.operation(sid, action, params)
            except Exception as exc:
                raise ValueError('Input is not authorized for this Space: ' + str(exc)[:120]) from exc
            signature = hashlib.sha256(json.dumps(
                inputs, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
            session['pending_tickets'].add((signature, session['control_generation']))
            return {'session_id': session['session_id'], 'frame_id': body['frame_id'],
                    'action': action, 'mapped': mapped, 'coordinate_space': 'source_native',
                    'control_generation': session['control_generation'],
                    'inputs': inputs, 'dispatch': 'requires approved command execution'}

    def consume_human_ticket(self, sid, inputs):
        with self.lock:
            active = self.by_space.get(sid)
            session = self.sessions.get(active) if active else None
            if not session or session['state'] != 'human':
                return True
            signature = hashlib.sha256(json.dumps(
                inputs, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()
            ticket = (signature, session['control_generation'])
            if ticket not in session['pending_tickets']:
                return False
            session['pending_tickets'].discard(ticket)
            return True

    def disconnect(self, sid, session_id):
        with self.lock:
            session = self._session(sid, session_id)
            if session['state'] not in ('active', 'human', 'disconnected'):
                raise ValueError('Viewer session cannot be disconnected')
            session['state'] = 'disconnected'
            return self._public(session)

    def reconnect(self, sid, session_id):
        with self.lock:
            session = self._session(sid, session_id)
            if session['state'] not in ('disconnected',):
                raise ValueError('Viewer session is not disconnected')
            session['state'], session['control'] = 'active', 'agent'
            with self.spaces.db:
                self.spaces._event(sid, 'viewer.reconnected', {'session_id': session_id})
            return self._public(session)

    def close_session(self, sid, session_id):
        with self.lock:
            session = self._session(sid, session_id)
            session['state'] = 'closed'
            if self.by_space.get(sid) == session_id:
                self.by_space.pop(sid, None)
            return self._public(session)

    def close(self):
        with self.lock:
            self.sessions.clear()
            self.by_space.clear()

    def agent_control_allowed(self, sid):
        with self.lock:
            active = self.by_space.get(sid)
            session = self.sessions.get(active) if active else None
            return not (session and session['state'] == 'human')

    def current_frame_sha(self, sid):
        with self.lock:
            active = self.by_space.get(sid)
            session = self.sessions.get(active) if active else None
            if not session or session['state'] != 'human':
                return None
            return (session.get('last_frame') or {}).get('frame_sha256')

    def status(self, sid=None):
        with self.lock:
            if sid is None:
                return [self._public(s) for s in self.sessions.values()]
            active = self.by_space.get(sid)
            return self._public(self.sessions[active]) if active in self.sessions else None
