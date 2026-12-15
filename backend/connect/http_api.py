"""Authenticated Axx transports; credentials stay in the native backend."""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
import urllib.parse

from backend.auth.chatgpt_auth import _dpapi_encrypt, _dpapi_decrypt


def publish_endpoint(state_dir, server, *, telegram=False):
    if os.name != 'nt':
        return  # This installation's local discovery requires Windows DPAPI.
    directory = Path(state_dir) / ('telegram' if telegram else 'connect')
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'endpoint.dpapi'
    payload = {'port': server.server_port, 'token': server.telegram_token if telegram else server.host_token,
               'instance_id': server.instance_id, 'pid': os.getpid()}
    temporary = path.with_suffix('.tmp')
    temporary.write_bytes(_dpapi_encrypt(json.dumps(payload).encode('utf-8')))
    os.replace(temporary, path)


def remove_endpoint(state_dir, instance_id, *, telegram=False):
    path = Path(state_dir) / ('telegram' if telegram else 'connect') / 'endpoint.dpapi'
    try:
        value = json.loads(_dpapi_decrypt(path.read_bytes()))
        if value.get('instance_id') == instance_id:
            path.unlink(missing_ok=True)
    except (OSError, ValueError, RuntimeError):
        pass


class ConnectHTTP:
    """No public routes; caller has already checked host, origin and bearer."""
    def __init__(self, handler):
        self.h = handler
        self.service = handler.connect
        self.provider = handler.provider

    def _engine(self, synchronous=False):
        server = self.h.server
        if not self.provider:
            return {'state': 'unavailable', 'inference_verified': False}
        if getattr(self.provider, 'local_enabled', True) is False:
            return self.provider.status()
        def update():
            try:
                result = self.provider.status()
                result['checked_at'] = time.time()
                with server.connect_engine_lock:
                    server.connect_engine_status = result
                return result
            finally:
                with server.connect_engine_lock:
                    server.connect_engine_checking = False
        if synchronous:
            return update()
        with server.connect_engine_lock:
            cached = server.connect_engine_status
            stale = not cached or time.time() - cached.get('checked_at', 0) > 30
            if stale and not server.connect_engine_checking:
                server.connect_engine_checking = True
                threading.Thread(target=update, name='axx-connect-health', daemon=True).start()
        return dict(cached or {'state': 'checking', 'authenticated': False, 'inference_verified': False},
                    status_source='last_runtime_check', refresh_pending=server.connect_engine_checking)

    def get(self, path):
        if not path.startswith('/axx-api/connect/'):
            return False
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.h.path).query)
        def one(key, default=None):
            values = query.get(key, [default])
            if len(values) != 1:
                raise ValueError('Duplicate query field')
            return values[0]
        if not self.service:
            raise ValueError('Axx Connect is unavailable')
        def require_provider():
            if not self.provider:
                raise ValueError('Axx Connect provider is unavailable')
            return self.provider
        if path == '/axx-api/connect/status':
            result = self.service.status()
            result['instance_id'] = self.h.server.instance_id
            result['engine'] = self._engine(synchronous=one('engine', '0') == '1')
        elif path == '/axx-api/connect/sessions':
            result = require_provider().desktop_sessions(one('provider', 'codex'), one('cursor'))
        elif path == '/axx-api/connect/usage':
            result = require_provider().session_usage(one('provider', 'codex'))
        elif path == '/axx-api/connect/subscriptions':
            refresh = one('refresh', '0') in ('1', 'true')
            result = require_provider().subscription_status(one('provider'), refresh=refresh)
        elif path == '/axx-api/connect/subscriptions/setup':
            from .subscriptions import bridge_setup
            result = bridge_setup(require_provider().subscription_directory, one('provider'))
        elif path == '/axx-api/connect/client/login':
            from .client_login import status
            result = status(one('provider'))
        elif path == '/axx-api/connect/capabilities':
            result = self.service.capabilities(one('q', ''), int(one('limit', 100)), int(one('offset', 0)))
        elif path == '/axx-api/connect/task':
            task = self.service.get_task(one('operation_id'))
            if getattr(self.h, 'request_channel', 'desktop') == 'mobile' and (not task or task.get('origin') != 'mobile'
                    or task.get('command_id') != 'axx.ui.identity'):
                self.h._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': 'Unknown mobile appearance operation'}})
                return True
            result = self.service._task_projection(task)
        elif path == '/axx-api/connect/run':
            result = require_provider().get(one('request_id'), after=int(one('after', 0)))
        elif path == '/axx-api/connect/ui/claim':
            result = self.service.ui_claim()
        elif path == '/axx-api/connect/history':
            with self.service.lock:
                tasks = [self.service._task_projection(json.loads(row[0])) for row in self.service.db.execute('SELECT result_json FROM connect_tasks ORDER BY created_at DESC LIMIT 50')]
                operations = [self.service._task_projection(operation) for operation in self.h.commands.operations()]
            result = {'operations': operations, 'tasks': tasks, 'runs': self.provider.history() if self.provider else []}
        else:
            self.h._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': 'Unknown Axx Connect route'}})
            return True
        self.h._send_json(200, result)
        return True

    def post(self, path, body):
        if not path.startswith('/axx-api/connect/'):
            return False
        if not self.service or not self.provider:
            raise ValueError('Axx Connect is unavailable')
        if path == '/axx-api/connect/usage/reserve':
            if not isinstance(body, dict) or set(body) != {'percent'}:
                raise ValueError('Indica únicamente el porcentaje de reserva.')
            result = self.provider.set_personal_reserve(body['percent'])
        elif path == '/axx-api/connect/session/start':
            result = self.provider.start_desktop_session(body)
        elif path == '/axx-api/connect/client/login':
            from .client_login import start
            if not isinstance(body, dict) or set(body) != {'provider'}:
                raise ValueError('Selecciona un proveedor oficial, sin credenciales.')
            result = start(body['provider'])
        elif path == '/axx-api/connect/subscriptions/setup':
            from .subscriptions import install_bridge
            if not isinstance(body, dict) or set(body) != {'provider'}:
                raise ValueError('Selecciona únicamente el proveedor de estado.')
            result = install_bridge(self.provider.subscription_directory, body['provider'])
            with self.provider.subscription_locks[body['provider']]:
                self.provider.subscription_cache.pop(body['provider'], None)
        elif path == '/axx-api/connect/start':
            if isinstance(body,dict) and body.get('memory_scope') is not None:
                body = dict(body)
                if 'memory_context_id' not in body and 'conversation_id' in body:
                    body['memory_context_id'] = body['conversation_id']
                if body.get('purpose','chat') in ('chat','voice') and body.get('memory_context_id') != body.get('conversation_id'):
                    raise ValueError('La solicitud debe conservar el contexto opaco original del chat')
            if isinstance(body, dict) and 'act_thread' in body:
                raise ValueError('act_thread is assigned by the server')
            if isinstance(body, dict) and 'act_id' in body:
                from backend.agents.http_api import EvolutionHTTP
                rt = EvolutionHTTP(self.h).rt
                rt.flags.require_enabled_for_new_dispatch('agent_profiles_v1')
                act = rt.acts.resolve(body['act_id'], transport='connect', expected_revision=body.get('act_revision'))
                body = rt.acts.apply_to_connect(body, act)
                rt.acts.record(body.get('memory_context_id', body.get('conversation_id')), body.get('request_id'), act,
                               'run.started', {'requested_provider': act['provider_name'], 'requested_model': act['model'],
                                               'revision': act['revision']})
            result = self.provider.start(body)
        elif path == '/axx-api/connect/cancel':
            if set(body) - {'operation_id', 'request_id','prevent_late_admission'}:
                raise ValueError('Unsupported cancellation fields')
            if 'prevent_late_admission' in body:
                if 'request_id' not in body or type(body['prevent_late_admission']) is not bool:raise ValueError('Invalid pending-send cancellation')
                result=self.provider.cancel(body['request_id'],prevent_late_admission=body['prevent_late_admission'])
            else:
                result = self.provider.cancel(body['request_id']) if 'request_id' in body else self.service.cancel_task(body.get('operation_id'))
        elif path == '/axx-api/connect/execute':
            result = self.service.execute(body)
        elif path == '/axx-api/connect/ui/complete':
            result = self.service.ui_complete(body)
        elif path == '/axx-api/connect/ui/claim':
            if set(body) != {'handlers'}:
                raise ValueError('A UI handler announcement is required')
            result = self.service.ui_claim(body['handlers'])
        elif path == '/axx-api/connect/approval':
            if set(body) != {'request_id', 'approval_id', 'decision'}:
                raise ValueError('Invalid approval fields')
            result = self.provider.approve(body['request_id'], body['approval_id'], body['decision'])
        elif path == '/axx-api/connect/login':
            if body:
                raise ValueError('Login accepts no credentials')
            result = self.provider.login()
            url = result.get('authUrl') or result.get('auth_url')
            if url:
                import webbrowser
                parsed = urllib.parse.urlsplit(url)
                if parsed.scheme != 'https' or parsed.hostname not in {'auth.openai.com', 'chatgpt.com'} or parsed.username or parsed.password or parsed.port not in {None, 443}:
                    raise ValueError('Runtime returned an unexpected authentication host')
                webbrowser.open(url)
        elif path in ('/axx-api/connect/disconnect', '/axx-api/connect/logout'):
            if body:
                raise ValueError('Local disconnect accepts no parameters')
            result = self.provider.disconnect()
            with self.h.server.connect_engine_lock:
                self.h.server.connect_engine_status = None
        elif path == '/axx-api/connect/login-cancel':
            if body:
                raise ValueError('Login cancellation accepts no parameters')
            result = self.provider.login_cancel()
        elif path == '/axx-api/connect/reconnect':
            if body:
                raise ValueError('Reconnect accepts no parameters')
            result = self.provider.reconnect()
        else:
            self.h._send_json(404, {'error': {'code': 'NOT_FOUND', 'message': 'Unknown Axx Connect route'}})
            return True
        self.h._send_json(200, result)
        return True
