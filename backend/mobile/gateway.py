from __future__ import annotations

import ipaddress
import itertools
import base64
import http.client
import json
import logging
import math
import os
import re
import socket
import ssl
import threading
import time
import uuid
import tempfile
import urllib.parse
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from backend.mobile.trust_store import MobileTrustStore, PairingError, CommandConflict, assert_device_scope
from backend.mobile.shared_state import SharedState
from backend.connect.registry import validate_ui

LOG = logging.getLogger("axx.mobile")
MAX_BODY = 2 * 1024 * 1024


def lan_address():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError as exc:
        raise RuntimeError("No local IPv4 address is available for the phone") from exc
    finally:
        probe.close()
    parsed = ipaddress.ip_address(address)
    if not parsed.is_private:
        raise RuntimeError("Axx Mobile requires a private IPv4 network")
    return address


def _identity_files(data_dir: Path, host: str):
    data_dir.mkdir(parents=True, exist_ok=True)
    cert_path = data_dir / "mobile-host-cert.pem"
    key_path = data_dir / ("mobile-host-key.dpapi" if os.name == 'nt' else "mobile-host-key.pem")
    if cert_path.exists() != key_path.exists():
        raise RuntimeError("Mobile identity is incomplete; restore its certificate and key before enabling access")
    if not cert_path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Axx Desktop Mobile Gateway")])
        address = ipaddress.ip_address(host)
        cert = (x509.CertificateBuilder()
                .subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(datetime.now(timezone.utc) - timedelta(minutes=1))
                .not_valid_after(datetime.now(timezone.utc) + timedelta(days=3650))
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                .sign(key, hashes.SHA256()))
        key_bytes = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption())
        if os.name == 'nt':
            from backend.auth.chatgpt_auth import _dpapi_encrypt
            key_bytes = _dpapi_encrypt(key_bytes)
        cert_bytes = cert.public_bytes(serialization.Encoding.PEM)
        key_tmp, cert_tmp = key_path.with_suffix(".tmp"), cert_path.with_suffix(".tmp")
        key_tmp.write_bytes(key_bytes)
        if os.name != 'nt': os.chmod(key_tmp, 0o600)
        cert_tmp.write_bytes(cert_bytes)
        key_tmp.replace(key_path)
        cert_tmp.replace(cert_path)
    certificate = x509.load_pem_x509_certificate(cert_path.read_bytes())
    fingerprint = certificate.fingerprint(hashes.SHA256()).hex()
    return cert_path, key_path, fingerprint


class BoundedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, *args):
        self.slots = threading.BoundedSemaphore(28)
        self.handler_slots = threading.BoundedSemaphore(22)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class MobileGateway:
    """Opt-in TLS gateway over Axx's existing private backend services."""
    CLAIMED_IDLE_TIMEOUT = 600
    UNCLAIMED_IDLE_TIMEOUT = 120

    def __init__(self, state_path, data_dir, backend_call, pc_name=None, host_resolver=lan_address, tailscale_probe=None):
        self.store = MobileTrustStore(state_path)
        self.store.recover_commands()
        self.shared = SharedState(state_path)
        from .voice import RemoteVoice
        self.voice = RemoteVoice(self.store, self.shared, backend_call)
        from .ambient_audio import AmbientAudioRelay
        self.ambient_audio = AmbientAudioRelay(self.store)
        from .control import RemoteControl
        self.control = RemoteControl(self.store)
        self.data_dir = Path(data_dir) / "mobile"
        from .transfer import FileTransfer
        self.transfers = FileTransfer(self.store, self.data_dir)
        from .dictation import MobileDictation
        self.dictation = MobileDictation(self.store, backend_call)
        self.backend_call = backend_call
        self.desktop_call = backend_call
        self.pc_name = pc_name or socket.gethostname()
        from .widgets import WidgetBoard
        # desktop_call is rebound by for_backend(), so the board reads it lazily.
        self.widgets = WidgetBoard(lambda *args: self.desktop_call(*args), lambda: self.pending_work()['operations'], lambda: self.pc_name)
        self.host_resolver = host_resolver
        from .network import MobileNetwork, tailscale_status
        self.network = MobileNetwork(host_resolver, tailscale_probe or tailscale_status)
        self.httpd = None
        self.thread = None
        self._lock = threading.RLock()
        self._last_pairing = None
        self._identity = None
        self._chat_slots = threading.BoundedSemaphore(2)
        self._last_contact = 0
        self._claimed = False
        self._pairing_deadline = 0
        self.server_epoch = str(uuid.uuid4())
        self._event_cond = threading.Condition()
        self._event_wait_timeout = 20.0
        self._resume_stop = threading.Event()
        persisted = self.store.runtime_state()
        self.preferences = persisted['preferences']
        self.share_history = persisted['share_history']
        self.appearance = persisted['appearance']
        self._avatar_lock = threading.Lock()
        self._avatar_sequence = 0
        self._avatar_events = deque(maxlen=128)
        self.event_hub = None

    def notify_events(self):
        with self._event_cond:
            self._event_cond.notify_all()

    def emit_event(self, event_type, data):
        try:
            cursor = self.shared.record_event(event_type, data)
        except Exception:
            LOG.debug('Could not record mobile event %s', event_type, exc_info=True)
            return None
        if self.event_hub is not None and isinstance(data, dict) and event_type in (
            'operation.changed', 'mission.corrected', 'chat.completed', 'media.control'
        ):
            try:
                conv_id = str(data.get('conversation_id') or data.get('operation_id') or 'mobile-gateway')
                op_id = data.get('operation_id')
                run_id = str(op_id or data.get('command_id') or event_type)
                summary = {k: v for k, v in data.items() if k in ('state', 'phase', 'action', 'key', 'command_id')}
                self.event_hub.publish_event(
                    conversation_id=conv_id,
                    run_id=run_id,
                    agent_id='mobile-gateway',
                    event_type='task.progress',
                    payload={'kind': f'mobile.{event_type}', **summary},
                    correlation_id=str(data.get('correlation_id') or op_id or conv_id),
                    operation_id=op_id,
                    channel='mobile',
                )
            except Exception:
                LOG.debug('Could not bridge mobile event %s to EventHub', event_type, exc_info=True)
        self.notify_events()
        return cursor

    def media_control(self, device_id, body):
        if not isinstance(body, dict) or set(body) != {'action'}:
            raise ValueError('Invalid media control request')
        result = self.control.media_tap(device_id, body['action'])
        self.emit_event('media.control', {
            'action': result['action'],
            'key': result['key'],
            'conversation_id': 'mobile-media',
            'operation_id': f"media-{result['action']}-{int(time.time() * 1000)}",
        })
        return result

    def engine_available(self):
        preferences = dict(self.preferences or {})
        return preferences.get('provider') == 'bridge' and (
            preferences.get('selection_mode') == 'automatic_free' or
            bool(preferences.get('model') and preferences.get('provider_name')))

    @staticmethod
    def _structural_appearance(value):
        if not isinstance(value, dict):
            return value
        return {k: v for k, v in value.items() if k != 'camera'}

    def update_appearance(self, appearance):
        structural_changed = (self.appearance is None) or (self._structural_appearance(appearance) != self._structural_appearance(self.appearance))
        self.appearance = appearance
        if structural_changed:
            self.store.save_runtime_state(appearance=appearance)
            self.emit_event('appearance.changed', {'appearance': appearance})

    def update_desktop_state(self, *, share_history=None, preferences=None, appearance=None):
        prefs_changed = preferences is not None and preferences != self.preferences
        app_structural_changed = appearance is not None and (
            self.appearance is None or self._structural_appearance(appearance) != self._structural_appearance(self.appearance)
        )
        hist_changed = share_history is not None and share_history != self.share_history
        if preferences is not None:
            self.preferences = dict(preferences)
        if appearance is not None:
            self.appearance = appearance
        if share_history is not None:
            self.share_history = share_history
        if hist_changed or prefs_changed or app_structural_changed:
            self.store.save_runtime_state(
                share_history=share_history if hist_changed else None,
                preferences=preferences if prefs_changed else None,
                appearance=appearance if app_structural_changed else None,
            )
        if prefs_changed:
            self.emit_event('model.changed', {'inference': self.preferences,
                                              'model_status': 'ready' if self.engine_available() else 'unconfigured'})
        if app_structural_changed:
            self.emit_event('appearance.changed', {'appearance': self.appearance})
        if hist_changed:
            self.notify_events()

    def poll_events(self, device_id, after=0):
        if type(after) is not int or after < 0:
            raise ValueError('Invalid cursor')
        server = self.httpd
        deadline = time.monotonic() + max(0.05, float(self._event_wait_timeout))
        while True:
            batch = self.shared.stream_events(after, include_messages=self.share_history, device_id=device_id)
            if batch['resync_required'] or batch['events']:
                return {'server_epoch': self.server_epoch, **batch}
            remaining = deadline - time.monotonic()
            if remaining <= 0 or (server is not None and self.httpd is not server):
                return {'server_epoch': self.server_epoch, **batch}
            with self._event_cond:
                self._event_cond.wait(timeout=min(remaining, 1.0))
            if server is not None and self.httpd is not server:
                return {'server_epoch': self.server_epoch, 'cursor': batch['cursor'], 'events': [], 'resync_required': False}

    @staticmethod
    def _avatar_operation_id(device_id, operation_id):
        try:
            if str(uuid.UUID(operation_id)) != operation_id:
                raise ValueError('Invalid avatar operation ID')
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError('Invalid avatar operation ID') from exc
        return str(uuid.uuid5(uuid.NAMESPACE_URL, 'axx-mobile-avatar:' + device_id + ':' + operation_id))

    @staticmethod
    def _avatar_receipt(operation_id, result):
        if not result:
            return None
        output = result.get('output') or {}
        settings = output.get('settings') or {}
        return {'operation_id': operation_id, 'state': result['state'],
                'postconditions_passed': result.get('postconditions_passed') is True,
                'output': {key: settings[key] for key in ('form', 'palette') if key in settings}
                          | ({'finish': output['finish']} if 'finish' in output else {}),
                'error': result.get('error')}

    def avatar_customize(self, device_id, body):
        if not isinstance(body, dict) or set(body) != {'operation_id', 'device_id', 'inputs'} or not isinstance(body['inputs'], dict):
            raise ValueError('Invalid character customization')
        if body['device_id'] != device_id:
            raise ValueError('El enlace cambió; no se envió el ajuste a otra PC')
        inputs = body['inputs']
        allowed = {'action', 'finish'} if inputs.get('action') == 'finish' else {'action', 'form', 'palette'}
        if inputs.get('action') not in {'settings', 'finish'} or set(inputs) - allowed:
            raise ValueError('Only character appearance can be changed')
        validate_ui('axx.ui.identity', inputs)
        operation_id = self._avatar_operation_id(device_id, body['operation_id'])
        if not any(d['device_id'] == device_id and not d['revoked'] and 'input.control' in d['scopes'] for d in self.store.devices()):
            raise ValueError('Aprueba el control de este teléfono en la PC')
        result = self.backend_call('POST', '/axx-api/connect/execute', {
            'operation_id': operation_id, 'command_id': 'axx.ui.identity', 'inputs': inputs, 'origin': 'mobile'})
        return self._avatar_receipt(body['operation_id'], result)

    def avatar_operation(self, device_id, operation_id):
        internal = self._avatar_operation_id(device_id, operation_id)
        result = self.backend_call('GET', '/axx-api/connect/task?operation_id=' + internal, None)
        return self._avatar_receipt(operation_id, result)

    def avatar_gesture(self, device_id, body):
        if not isinstance(body, dict) or set(body) != {'kind', 'dx', 'dy'} or body['kind'] not in ('rotate', 'move', 'end'):
            raise ValueError('Invalid avatar gesture')
        dx, dy = body['dx'], body['dy']
        if any(type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 200 for value in (dx, dy)):
            raise ValueError('Avatar gesture is out of range')
        if body['kind'] == 'end' and (dx != 0 or dy != 0):
            raise ValueError('Avatar end gesture must have zero movement')
        with self._avatar_lock:
            self._avatar_sequence += 1
            event = {'sequence': self._avatar_sequence, 'device_id': device_id,
                     'kind': body['kind'], 'dx': dx, 'dy': dy, 'at': time.monotonic()}
            self._avatar_events.append(event)
            return {'sequence': self._avatar_sequence}

    def avatar_events(self, since):
        if type(since) is not int or since < 0:
            raise ValueError('Invalid avatar sequence')
        with self._avatar_lock:
            now = time.monotonic()
            events = [{key: value for key, value in event.items() if key != 'at'}
                      for event in self._avatar_events if event['sequence'] > since and now - event['at'] <= 2]
            return {'sequence': self._avatar_sequence, 'events': events}

    def clear_avatar_device(self, device_id):
        with self._avatar_lock:
            self._avatar_events = deque((event for event in self._avatar_events if event['device_id'] != device_id), maxlen=128)

    def work_execute(self, device_id, body):
        from backend.commands import TERMINAL
        allowed = {item['id']: item for item in self.work_catalog()['commands']}
        if (not isinstance(body, dict) or set(body) != {'command_id', 'inputs', 'operation_id', 'approved'}
                or body['command_id'] not in allowed or not isinstance(body['inputs'], dict)
                or type(body['approved']) is not bool):
            raise ValueError('Invalid Work command')
        try:
            operation_id = str(uuid.UUID(body['operation_id']))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError('Invalid Work operation ID') from exc
        if operation_id != body['operation_id']:
            raise ValueError('Invalid Work operation ID')
        record = self.store.work_request(operation_id)
        if record and record['device_id'] != device_id:
            raise ValueError('Work operation does not belong to this phone')
        prepared = self.backend_call('POST', '/axx-api/commands/prepare',
                                     {'command_id': body['command_id'], 'inputs': body['inputs'],
                                      'source': 'text', 'operation_id': operation_id})
        if prepared.get('ok') is False:
            raise ValueError(prepared.get('error', {}).get('message', 'Work preparation failed'))
        if prepared.get('state') in TERMINAL:
            record = self.store.work_request(operation_id)
            if not record or record['device_id'] != device_id:
                raise ValueError('Work operation does not belong to this phone')
            return prepared
        self.store.record_work(operation_id, device_id, body['command_id'], prepared['inputs'])
        if allowed[body['command_id']]['pc_approval_required'] or prepared.get('requires_approval'):
            return {**prepared, 'state': 'awaiting_pc_approval', 'pc_approval_required': True}
        if not any(d['device_id'] == device_id and not d['revoked'] and 'tools.control' in d['scopes']
                   for d in self.store.devices()):
            self.backend_call('POST', '/axx-api/commands/cancel', {'operation_id': operation_id})
            raise ValueError('El permiso Work fue revocado antes de ejecutar')
        result = self.backend_call('POST', '/axx-api/commands/execute',
                                   {'operation_id': operation_id, 'approved': False})
        if result.get('ok') is False:
            raise ValueError(result.get('error', {}).get('message', 'Work execution failed'))
        return result

    def work_operation(self, operation_id, device_id=None):
        try:
            canonical = str(uuid.UUID(operation_id))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError('Invalid Work operation ID') from exc
        if canonical != operation_id:
            raise ValueError('Invalid Work operation ID')
        if device_id is not None:
            record = self.store.work_request(operation_id)
            if not record or record['device_id'] != device_id:
                raise ValueError('Work operation does not belong to this phone')
        result = self.backend_call('GET', '/axx-api/commands/operations?operation_id='+urllib.parse.quote(operation_id), None)
        if result.get('ok') is False:
            raise ValueError(result.get('error', {}).get('message', 'Work operation unavailable'))
        return result.get('operation')

    def work_spaces(self):
        """Project only non-content Space status to an authorized paired device."""
        result = self.backend_call('GET', '/axx-api/workspaces/v1/spaces', None)
        if not isinstance(result, dict) or not isinstance(result.get('spaces'), list):
            raise ValueError('Spaces no está disponible en la PC')
        return {'spaces': [{key: row.get(key) for key in
                            ('space_id', 'display_name', 'owner_act_id', 'space_type',
                             'lifecycle_state', 'revision', 'last_activity')}
                           for row in result['spaces'] if isinstance(row, dict)]}

    def space_action(self, device_id, body):
        """Authorized phone widget controls for Spaces/missions (PC remains authority)."""
        if not isinstance(body, dict):
            raise ValueError('Acción de Space inválida')
        kind = body.get('kind')
        action = body.get('action')
        space_id = body.get('space_id')
        if not isinstance(space_id, str) or not re.fullmatch(r'[0-9a-f]{32}', space_id):
            raise ValueError('Space inválido')
        if kind == 'mission':
            mission_id = body.get('mission_id')
            if not isinstance(mission_id, str) or not 1 <= len(mission_id.strip()) <= 160:
                raise ValueError('Misión inválida')
            mission_id = mission_id.strip()
            if action in ('pause', 'resume', 'cancel'):
                if set(body) - {'kind', 'space_id', 'mission_id', 'action'}:
                    raise ValueError('Campos de control inválidos')
                result = self.desktop_call('POST', f'/axx-api/workspaces/v1/spaces/{space_id}/run-control',
                                           {'mission_id': mission_id, 'action': action})
            elif action == 'correct':
                instruction = body.get('instruction')
                if set(body) != {'kind', 'space_id', 'mission_id', 'action', 'instruction'} \
                        or not isinstance(instruction, str) or not 1 <= len(instruction.strip()) <= 4000:
                    raise ValueError('Indica la corrección de la misión')
                result = self.desktop_call('POST', f'/axx-api/workspaces/v1/spaces/{space_id}/run-correct',
                                           {'mission_id': mission_id, 'instruction': instruction.strip()})
            else:
                raise ValueError('Acción de misión no permitida')
            if not isinstance(result, dict) or result.get('ok') is False or (result.get('error') and 'control_request' not in result and 'corrected' not in result):
                error = result.get('error') if isinstance(result, dict) else None
                raise ValueError((error or {}).get('message') if isinstance(error, dict) else 'La PC rechazó la acción')
            self.emit_event('space.action', {'space_id': space_id, 'action': action, 'mission_id': mission_id})
            return {'space_id': space_id, 'mission_id': mission_id, 'action': action,
                    'control_request': result.get('control_request'), 'corrected': result.get('corrected') is True}
        if kind == 'space' and action in ('pause', 'resume'):
            if set(body) != {'kind', 'space_id', 'action'}:
                raise ValueError('Campos de Space inválidos')
            listing = self.desktop_call('GET', '/axx-api/workspaces/v1/spaces', None)
            rows = listing.get('spaces') if isinstance(listing, dict) and isinstance(listing.get('spaces'), list) else []
            space = next((row for row in rows if isinstance(row, dict) and row.get('space_id') == space_id), None)
            if space is None:
                raise ValueError('Space no encontrado')
            target = 'PAUSED' if action == 'pause' else 'READY'
            result = self.desktop_call('POST', f'/axx-api/workspaces/v1/spaces/{space_id}/lifecycle',
                                       {'state': target, 'revision': int(space.get('revision') or 0)})
            if not isinstance(result, dict) or result.get('ok') is False or not isinstance(result.get('space'), dict):
                error = result.get('error') if isinstance(result, dict) else None
                raise ValueError((error or {}).get('message') if isinstance(error, dict) else 'La PC rechazó la acción')
            self.emit_event('space.action', {'space_id': space_id, 'action': action})
            return {'space_id': space_id, 'action': action, 'lifecycle_state': result['space'].get('lifecycle_state')}
        raise ValueError('Acción de Space no permitida')

    def assistance_action(self, device_id, body):
        """Pause/resume/stop the active assistance from the phone control widget."""
        if not isinstance(body, dict) or set(body) - {'action', 'conversation_id'} or body.get('action') not in ('pause', 'resume', 'stop'):
            raise ValueError('Acción de asistencia inválida')
        cid = body.get('conversation_id')
        if cid is not None and (not isinstance(cid, str) or not 1 <= len(cid) <= 80):
            raise ValueError('Conversación inválida')
        if not cid:
            conversations = self.desktop_call('GET', '/axx-api/chat/conversations', None)
            rows = conversations.get('conversations') if isinstance(conversations, dict) else conversations
            latest = max((row for row in (rows if isinstance(rows, list) else [])
                          if isinstance(row, dict) and isinstance(row.get('id'), str)),
                         key=lambda row: float(row.get('updated') or 0), default=None)
            if latest is None:
                raise ValueError('Abre una conversación en la PC para controlar la asistencia')
            cid = latest['id']
        action = body['action']
        path = '/axx-api/permission/' + ('revoke' if action == 'stop' else action)
        result = self.desktop_call('POST', path, {'conversation_id': cid})
        if not isinstance(result, dict) or result.get('ok') is False or not isinstance(result.get('permission'), dict):
            error = result.get('error') if isinstance(result, dict) else None
            raise ValueError((error or {}).get('message') if isinstance(error, dict) else 'La PC rechazó la acción')
        from .widgets import project_assistance
        self.emit_event('assistance.action', {'action': action})
        return {'action': action, 'assistance': project_assistance(result['permission'])}

    def ollama_center(self, refresh=False):
        from .widgets import project_ollama
        result = self.desktop_call('GET', '/axx-api/ollama/center' + ('?refresh=1' if refresh else ''), None)
        if not isinstance(result, dict) or result.get('ok') is False:
            raise ValueError('Ollama Cloud no está disponible en la PC')
        return project_ollama(result)

    def work_catalog(self):
        result = self.backend_call('GET', '/axx-api/commands/executable', None)
        if result.get('ok') is False or not isinstance(result.get('commands'), list):
            raise ValueError('El catálogo ejecutable de la PC no está disponible')
        return result

    def work_resolve(self, body):
        if not isinstance(body, dict) or set(body) != {'text'} or not isinstance(body['text'], str) or not 1 <= len(body['text'].strip()) <= 8000:
            raise ValueError('Escribe una orden de hasta 8.000 caracteres')
        result = self.backend_call('POST', '/axx-api/commands/resolve', {'text': body['text'], 'source': 'text'})
        if result.get('ok') is False:
            raise ValueError(result.get('error', {}).get('message', 'No se pudo interpretar la orden'))
        return result

    def _mission_access(self, device_id):
        with self.store._connect() as db:
            assert_device_scope(db, device_id, 'tools.control')
        if not self.share_history:
            raise ValueError('Activa Guardar historial en la PC para consultar sus misiones')

    def _mission_context(self, device_id, conversation_id=None, *, task_id=None):
        self._mission_access(device_id)
        with self.shared.connect() as db:
            if task_id is not None:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='chat_conversations'").fetchone():
                    raise ValueError('La misión no corresponde a un chat compartido conocido')
                row = db.execute('SELECT shared_id FROM chat_conversations WHERE id=?', (task_id,)).fetchone()
                if not row or not row[0] or conversation_id is not None and conversation_id != row[0]:
                    raise ValueError('La misión no corresponde al chat compartido original')
                conversation_id = row[0]
            if conversation_id is None:
                conversation_id = db.execute('SELECT conversation_id FROM shared_active_conversation WHERE id=1').fetchone()[0]
            if not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 160:
                raise ValueError('Selecciona el chat compartido original')
            chat = self.shared._chat(db, conversation_id)
            if not chat or task_id is not None and chat['id'] != task_id:
                raise ValueError('La misión no corresponde a un chat compartido conocido')
            task_id = chat['id']
        try:
            memory = self.shared.capture_scope(conversation_id)
        except ValueError:
            memory = {}
        return {'conversation_id': conversation_id, 'task_id': task_id, **memory}

    @staticmethod
    def _mission_dto(plan, context, *, brief=False):
        current = (not plan.get('memory_forgotten') and isinstance(plan.get('memory_scope'), dict)
                   and plan.get('memory_scope') == context.get('memory_scope')
                   and plan.get('memory_context_id') == context.get('memory_context_id')
                   and plan.get('conversation_id') == context['task_id'])
        reason = ''
        if not current:
            reason = 'El contexto original ya no está disponible; revisa la misión en la PC'
        elif 'resource_binding_selectors' in plan or plan.get('revalidation'):
            reason = 'Prepara una propuesta explícita nueva en la PC para cambiar estos recursos'
        elif plan.get('workshop_validation') or any(str(ref.get('id', '')).startswith('workshop.cap.') for ref in plan.get('skill_versions', [])):
            reason = 'Crea la revisión de esta capacidad en el taller de la PC'
        elif plan.get('state') not in ('failed', 'awaiting_approval', 'needs_input', 'paused', 'goal_pending'):
            reason = 'Resuelve primero el estado pendiente de la misión en la PC'
        elif plan.get('model_calls_used', 0) >= plan.get('model_call_limit', 2):
            reason = 'Se agotó el presupuesto de inferencias de esta misión'
        elif not isinstance(plan.get('goal_spec'), dict) or not plan.get('plan_hash'):
            reason = 'Revisa el contrato completo de la misión en la PC'
        result = {key: plan.get(key) for key in ('operation_id', 'project_id', 'state', 'plan_hash')}
        result.update(conversation_id=context['conversation_id'], goal_revision=plan.get('goal_revision', 1),
                      can_correct=not bool(reason), correction_reason=reason, executor='pc')
        if not current:
            return result | {'memory_forgotten': True, 'mission': {'mission_id': plan.get('operation_id'), 'state': plan.get('state'), 'memory_forgotten': True}}
        result['mission'] = plan.get('mission', {})
        if not brief:
            result.update({key: plan.get(key) for key in ('goal_spec', 'memory_scope', 'memory_context_id')})
        return result

    def _mission_plan(self, operation_id):
        if not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 160:
            raise ValueError('Identificador de misión inválido')
        result = self.backend_call('GET', '/axx-api/learning/plan?id=' + urllib.parse.quote(operation_id, safe=''), None)
        if (not isinstance(result, dict) or result.get('ok') is False or result.get('operation_id') != operation_id
                or not isinstance(result.get('conversation_id'), str) or not result['conversation_id']):
            raise ValueError('La misión de la PC no está disponible')
        return result

    def work_missions(self, device_id, conversation_id=None):
        context = self._mission_context(device_id, conversation_id)
        result = self.backend_call('GET', '/axx-api/learning/plans?conversation_id=' + urllib.parse.quote(context['task_id'], safe=''), None)
        if not isinstance(result, dict) or result.get('ok') is False or not isinstance(result.get('plans'), list):
            raise ValueError('Las misiones de la PC no están disponibles')
        context = self._mission_context(device_id, context['conversation_id'], task_id=context['task_id'])
        return {'conversation_id': context['conversation_id'], 'executor': 'pc',
                'missions': [self._mission_dto(plan, context, brief=True) for plan in result['plans']
                             if isinstance(plan, dict) and plan.get('conversation_id') == context['task_id']]}

    def omnis_status(self, device_id, conversation_id=None):
        """Read-only DTO for the original shared chat; no screen text/input grants."""
        context = self._mission_context(device_id, conversation_id)
        encoded = urllib.parse.quote(context['task_id'], safe='')
        missions = self.desktop_call('GET', '/axx-api/agents/v1/intelligence/status?conversation_id=' + encoded, None)
        source = self.desktop_call('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + encoded, None)
        # A revocation during either host read must prevent the mobile response.
        current = self._mission_context(device_id, context['conversation_id'], task_id=context['task_id'])
        if any(current.get(k) != context.get(k) for k in ('memory_scope', 'memory_context_id')):
            raise ValueError('El contexto compartido cambió durante la consulta')
        activity = missions.get('computer_activity') if isinstance(missions, dict) else None
        computer = None
        if (isinstance(activity, dict) and isinstance(activity.get('run_id'), str)
                and re.fullmatch(r'actpc-[0-9a-f]{16}', activity['run_id'])
                and activity.get('state') in ('running', 'cancelled', 'completed', 'failed')
                and type(activity.get('gestures')) is int and 0 <= activity['gestures'] <= 12):
            computer = {'run_id': activity['run_id'], 'state': activity['state'], 'gestures': activity['gestures'],
                        'goal_verified': activity.get('goal_verified') is True,
                        'cancel_requested': activity.get('cancel_requested') is True}
        return {'conversation_id': context['conversation_id'], 'executor': 'pc', 'input_allowed': False,
            'computer_activity': computer,
            'missions_available': isinstance(missions, dict) and isinstance(missions.get('missions'), list),
            'missions': missions.get('missions', []) if isinstance(missions, dict) else [],
            'sentinel': {k: source[k] for k in ('active', 'state', 'mode', 'observation_count', 'change_count', 'expires_in') if k in source},
            'raw_frames': 0, 'screen_content_shared': False, 'continuation_review': 'pc'}

    def interrupt_computer(self, device_id, body):
        if (not isinstance(body, dict) or set(body) != {'conversation_id', 'run_id'}
                or not isinstance(body['conversation_id'], str) or not isinstance(body['run_id'], str)
                or not re.fullmatch(r'actpc-[0-9a-f]{16}', body['run_id'])):
            raise ValueError('Indica el chat compartido y la ejecución exacta.')
        context = self._mission_context(device_id, body['conversation_id'])
        # The desktop checks the immutable run ID against the original memory context.
        # A lost reply can be retried only for that run, never for the next one.
        result = self.desktop_call('POST', '/axx-api/agents/v1/computer/act-task/cancel',
                                   {'conversation_id': context['task_id'], 'run_id': body['run_id']})
        self._mission_access(device_id)
        if (not isinstance(result, dict) or result.get('ok') is False or result.get('run_id') != body['run_id']
                or type(result.get('cancel_requested')) is not bool):
            raise ValueError('La PC no confirmó la solicitud para esta tarea.')
        return {'run_id': body['run_id'], 'cancel_requested': result.get('cancel_requested') is True}

    def work_mission(self, device_id, operation_id):
        self._mission_access(device_id)
        plan = self._mission_plan(operation_id)
        context = self._mission_context(device_id, task_id=plan.get('conversation_id'))
        return self._mission_dto(plan, context)

    def work_mission_correct(self, device_id, body):
        fields = {'command_id', 'operation_id', 'conversation_id', 'plan_hash', 'goal_revision', 'text',
                  'goal_spec', 'memory_scope', 'memory_context_id'}
        if (not isinstance(body, dict) or set(body) != fields or not isinstance(body['text'], str)
                or not 1 <= len(body['text'].strip()) <= 4000 or not isinstance(body['goal_spec'], dict)
                or not isinstance(body['command_id'], str) or not 1 <= len(body['command_id'].strip()) <= 128
                or type(body['goal_revision']) is not int or not isinstance(body['plan_hash'], str)
                or not isinstance(body['memory_scope'], dict) or not isinstance(body['memory_context_id'], str)):
            raise ValueError('La corrección requiere el contrato y la revisión exactos de la misión')
        self._mission_access(device_id)
        payload = {'operation': 'mission-correction', **{key: value for key, value in body.items() if key != 'command_id'}}
        existing = self.store.command(device_id, body['command_id'])
        if existing:
            self.store.admit_command(device_id, body['command_id'], payload)
            return self.work_mission_correction(device_id, body['command_id'])
        plan = self._mission_plan(body['operation_id'])
        context = self._mission_context(device_id, body['conversation_id'], task_id=plan.get('conversation_id'))
        detail = self._mission_dto(plan, context)
        if not detail['can_correct']:
            raise ValueError(detail['correction_reason'])
        if any(body[key] != plan.get(key) for key in ('plan_hash', 'goal_revision', 'memory_scope', 'memory_context_id')):
            raise ValueError('La misión cambió; consulta y revisa su contrato vigente antes de corregir')
        correction_id = str(uuid.uuid5(uuid.NAMESPACE_URL, 'axx-mobile-mission:' + device_id + ':' + body['command_id']))
        binding = {'kind': 'mission_correction', 'operation_id': body['operation_id'], 'correction_id': correction_id,
                   'conversation_id': context['conversation_id'], 'from_plan_hash': body['plan_hash'],
                   'from_goal_revision': body['goal_revision'], 'memory_scope': plan['memory_scope'],
                   'memory_context_id': plan['memory_context_id']}
        admitted = self.store.admit_command(device_id, body['command_id'], payload, task_id=correction_id, initial_result=binding)
        if admitted['duplicate']:
            return self.work_mission_correction(device_id, body['command_id'])
        settings = plan.get('planning_settings') or self.preferences or {}
        request = {key: body[key] for key in ('operation_id', 'plan_hash', 'goal_revision', 'text', 'goal_spec')}
        request.update(correction_id=correction_id, origin_device_id=device_id, conversation_id=context['task_id'],
                       memory_scope=plan['memory_scope'], memory_context_id=plan['memory_context_id'],
                       **{key: settings.get(key, 'manual' if key == 'selection_mode' else '')
                          for key in ('model', 'provider_name', 'selection_mode')})
        try:
            self._mission_access(device_id)
            self.backend_call('POST', '/axx-api/learning/repair', request)
        except Exception:
            # An absent acknowledgement cannot authorize replay of the correction.
            self.store.finish_command(correction_id, 'outcome_unknown', binding)
        return self.work_mission_correction(device_id, body['command_id'])

    def work_mission_correction(self, device_id, command_id):
        self._mission_access(device_id)
        command = self.store.command(device_id, command_id)
        if not command:
            return None
        binding = command.get('result') or {}
        if binding.get('kind') != 'mission_correction' or command['task_id'] != binding.get('correction_id'):
            raise ValueError('Este ID no pertenece a una corrección de misión de este teléfono')
        response = {key: binding[key] for key in ('operation_id', 'conversation_id', 'from_plan_hash', 'from_goal_revision')}
        response.update(command_id=command_id, executor='pc', state='outcome_unknown')
        try:
            plan = self._mission_plan(binding['operation_id'])
        except Exception:
            self._mission_access(device_id)
            return response
        context = self._mission_context(device_id, binding['conversation_id'], task_id=plan.get('conversation_id'))
        detail = self._mission_dto(plan, context)
        if (detail.get('memory_forgotten') or binding['memory_scope'] != context.get('memory_scope')
                or binding['memory_context_id'] != context.get('memory_context_id')):
            return response | {'memory_forgotten': True}
        receipt = (plan.get('correction_requests') or {}).get(binding['correction_id'])
        if not receipt:
            return response
        if (not isinstance(receipt, dict) or receipt.get('id') != binding['correction_id']
                or receipt.get('origin_device_id') != device_id or not receipt.get('request_hash')
                or any(receipt.get(key) != binding[key] for key in ('from_plan_hash', 'from_goal_revision'))):
            raise ValueError('El recibo no corresponde a la corrección original de este teléfono')
        receipt = {key: receipt[key] for key in ('id', 'request_hash', 'state', 'from_plan_hash', 'from_goal_revision',
                   'plan_hash', 'goal_revision', 'origin_device_id', 'origin_kind') if key in receipt}
        state = ('pending' if receipt.get('state') == 'pending' else
                 'confirmed' if receipt.get('state') == 'awaiting_approval' and receipt.get('plan_hash')
                 and type(receipt.get('goal_revision')) is int
                 and receipt['goal_revision'] == binding['from_goal_revision'] + 1 else 'rejected')
        self.store.finish_command(command['task_id'], 'running' if state == 'pending' else 'completed' if state == 'confirmed' else 'failed',
                                  binding | {'receipt': receipt})
        return response | {'state': state, 'receipt': receipt, 'mission': detail}

    def pending_work(self):
        rows = self.store.pending_work_requests()
        pending = []
        approved_devices = {row['device_id'] for row in self.store.devices()
                            if not row['revoked'] and 'tools.control' in row['scopes']}
        for record in rows:
            operation_id = record['operation_id']
            if record['device_id'] not in approved_devices:
                continue
            operation = self.work_operation(operation_id)
            if operation and operation['state'] == 'awaiting_approval':
                pending.append(record)
        return {'operations': pending}

    def work_permitted(self, operation_id):
        record = self.store.work_request(operation_id)
        return bool(record and any(d['device_id'] == record['device_id'] and not d['revoked']
                                   and 'tools.control' in d['scopes'] for d in self.store.devices()))

    def approve_work(self, body):
        if not isinstance(body, dict) or set(body) != {'operation_id', 'approved'} or type(body['approved']) is not bool:
            raise ValueError('Invalid Work approval')
        operation_id = body['operation_id']
        record = self.store.work_request(operation_id)
        if not record:
            raise ValueError('Unknown phone Work request')
        if not any(row['device_id'] == record['device_id'] and not row['revoked'] and 'tools.control' in row['scopes']
                   for row in self.store.devices()):
            raise ValueError('This phone no longer has Work permission')
        operation = self.work_operation(operation_id)
        if not operation or operation['command_id'] != record['command_id'] or operation['inputs'] != record['inputs']:
            raise ValueError('Work request changed before approval')
        if not body['approved']:
            return self.backend_call('POST', '/axx-api/commands/cancel', {'operation_id': operation_id})
        return self.desktop_call('POST', '/axx-api/commands/execute', {'operation_id': operation_id, 'approved': True})

    def _prepare_learning_plan(self, device_id, user_text, conversation_id, task_id, *, resolved=None, memory=None):
        if not self.store.device_has_scope(device_id, 'tools.control'):
            return 'Activa el permiso Work de este teléfono en Axx para preparar planes de acción en la PC.'
        thread = ({'id': memory['memory_scope']['task_id']} if memory
                  else self.backend_call('GET', '/axx-api/chat/conversations?shared_id=' + urllib.parse.quote(conversation_id), None))
        if not thread or not thread.get('id'):
            raise ValueError('No se pudo resolver el chat de origen en la PC')
        operation_id = str(uuid.uuid5(uuid.NAMESPACE_URL, 'axx-mobile-plan:' + task_id))
        memory_fields = {key: memory[key] for key in ('memory_scope', 'memory_context_id') if memory and key in memory}
        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'running', 'phase': 'planning', 'summary': user_text[:80]})
        if resolved and resolved.get('match') == 'sequence' and isinstance(resolved.get('steps'), list) and resolved['steps']:
            plan = self.backend_call('POST', '/axx-api/learning/prepare', {
                'text': user_text, 'steps': resolved['steps'], 'operation_id': operation_id,
                'conversation_id': thread['id'], **memory_fields})
        else:
            preferences = dict(self.preferences or {})
            plan = self.backend_call('POST', '/axx-api/learning/propose', {
                'text': user_text, 'operation_id': operation_id, 'conversation_id': thread['id'],
                'model': preferences.get('model', ''), 'provider_name': preferences.get('provider_name', ''),
                'selection_mode': preferences.get('selection_mode', 'manual'), **memory_fields})
        if not isinstance(plan, dict) or plan.get('ok') is False:
            err_msg = (plan.get('error') or {}).get('message') if isinstance(plan, dict) else None
            self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'failed', 'phase': 'failed', 'summary': err_msg or 'No se pudo preparar el plan'})
            return err_msg or 'No se pudo preparar el plan en la PC. Revisa Comandos de Axx en tu PC.'
        plan_op = plan.get('operation_id') or operation_id
        self.store.record_work(plan_op, device_id, 'axx.learning.plan', {'text': user_text[:500]})
        plan_state = plan.get('state', 'awaiting_approval')
        steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
        step_ids = [s.get('command_id') for s in steps if isinstance(s, dict) and s.get('command_id')]
        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': plan_op, 'state': plan_state,
                                              'phase': 'awaiting_approval' if plan_state == 'awaiting_approval' else plan_state,
                                              'summary': f'{len(step_ids)} paso(s)' if step_ids else ''})
        if plan_state == 'needs_input':
            question = plan.get('question') or plan.get('message') or 'Faltan datos para completar el plan.'
            return f'Necesito una aclaración antes de ejecutar: {question} (Operación: {plan_op}).'
        if plan_state == 'awaiting_approval':
            listing = ', '.join(step_ids[:8]) if step_ids else 'plan preparado'
            return f'Plan preparado en la PC ({len(step_ids)} paso(s): {listing}). Revisa y aprueba en Axx de la PC para ejecutarlo. Operación: {plan_op}.'
        return f'Plan registrado en la PC. Estado: {plan_state}. Revisa la operación {plan_op} en Axx de la PC.'

    def _execute_pc_command(self, device_id, user_text, conversation_id, task_id, *, memory=None):
        """Route registered commands and bounded plans; the persisted chat mode stays authoritative."""
        if user_text.split(maxsplit=1)[0] == '/cli':
            return 'Selecciona una ventana observada en Comandos de Axx. /cli no ejecuta controles por nombre desde el teléfono.'
        resolved = self.backend_call('POST', '/axx-api/commands/resolve', {'text': user_text, 'source': 'text'})
        match = resolved.get('match')
        if match in ('sequence', 'sequence_request', 'learned'):
            return self._prepare_learning_plan(device_id, user_text, conversation_id, task_id, resolved=resolved, memory=memory)
        if match != 'exact' or not resolved.get('command_id'):
            # A conversational imperative ("escribe un poema") is not authority
            # to run a PC action. Explicit slash commands remain fail-closed.
            if match in ('needs_input', 'ambiguous', 'unsupported'):
                return resolved.get('message') or 'No se ejecutó ningún paso. Aclara la orden o revisa el plan en Comandos de Axx en la PC.'
            if user_text.startswith('/'):
                return 'No hay un comando exacto registrado para esa orden. Revisa el catálogo de Comandos en la PC.'
            return None
        if not self.store.device_has_scope(device_id, 'tools.control'):
            return 'Activa el permiso Work de este teléfono en Axx para preparar comandos de la PC.'
        if (resolved.get('execution_enabled') is False and resolved.get('has_recipe_details')) or any(
            isinstance(spec, dict) and spec.get('required') and key not in (resolved.get('inputs') or {})
            for key, spec in (resolved.get('parameters') or {}).items()
        ):
            return self._prepare_learning_plan(device_id, user_text, conversation_id, task_id, resolved=resolved, memory=memory)
        thread = {'id':memory['memory_scope']['task_id']} if memory else self.backend_call('GET', '/axx-api/chat/conversations?shared_id='+urllib.parse.quote(conversation_id), None)
        if not thread.get('id'): raise ValueError('No se pudo resolver el chat de origen en la PC')
        operation_id = str(uuid.uuid5(uuid.NAMESPACE_URL, 'axx-mobile:'+task_id))
        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'running', 'phase': 'preparing', 'summary': resolved['command_id']})
        prepared = self.backend_call('POST', '/axx-api/commands/prepare', {
            'command_id': resolved['command_id'], 'inputs': resolved.get('inputs', {}),
            'source': 'text', 'conversation_id': thread['id'], 'operation_id': operation_id,
            **{key:memory[key] for key in ('memory_scope','memory_context_id') if memory and key in memory}})
        if prepared.get('operation_id') != operation_id:
            raise ValueError('La preparación no corresponde a la solicitud móvil')
        self.store.record_work(operation_id, device_id, prepared['command_id'], prepared['inputs'])
        if prepared.get('state') == 'awaiting_approval':
            self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'awaiting_approval', 'phase': 'awaiting_approval', 'summary': prepared['command_id']})
            return f'Orden preparada en la PC: {prepared["command_id"]}. Revisa y aprueba la tarjeta de este chat. Operación: {operation_id}.'
        if prepared.get('state') != 'prepared':
            self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': prepared.get('state', 'failed'), 'phase': 'failed', 'summary': prepared['command_id']})
            return f'La orden no se ejecutó. Estado: {prepared.get("state", "desconocido")}. Operación: {operation_id}.'
        # Never manufacture approval. Auto-safe authorization is evaluated by the backend.
        if not self.store.device_has_scope(device_id, 'tools.control'):
            self.backend_call('POST', '/axx-api/commands/cancel', {'operation_id': operation_id})
            self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'cancelled', 'phase': 'failed', 'summary': 'Permiso Work revocado'})
            return 'El permiso Work fue revocado antes de ejecutar.'
        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'running', 'phase': 'executing', 'summary': prepared['command_id']})
        result = self.backend_call('POST', '/axx-api/commands/execute', {'operation_id': operation_id, 'approved': False})
        if result.get('state') == 'succeeded' and result.get('postconditions_passed') is True:
            self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': 'succeeded', 'phase': 'succeeded', 'summary': prepared['command_id']})
            output = json.dumps(result.get('output'), ensure_ascii=False)[:12000]
            return f'Ejecutado y verificado en la PC: {prepared["command_id"]}.\n{output}'
        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': operation_id, 'state': result.get('state', 'unknown'), 'phase': 'failed', 'summary': prepared['command_id']})
        return f'No se confirmó el efecto en la PC. Estado: {result.get("state", "desconocido")}. Consulta la operación {operation_id} antes de repetir.'

    def command(self, device_id, command_id):
        command = self.store.command(device_id,command_id)
        if command and isinstance(command.get('result'), dict) and command['result'].get('kind') == 'mission_correction':
            return self.work_mission_correction(device_id, command_id)
        if not command or not isinstance(command.get('result'),dict) or not command['result'].get('choices'):
            return command
        with self.shared.connect() as db:
            db.execute('BEGIN')
            message = db.execute('SELECT * FROM shared_messages WHERE id=?',(command['task_id']+':assistant',)).fetchone()
            if (message and self.shared._visible(db,message)) or (not message and not self.shared._has_forget(db)):
                return command
        return dict(command,memory_forgotten=bool(message),requires_review=not bool(message),
                    result={'error':{'code':'MEMORY_SCOPE_CHANGED','message':'La respuesta anterior quedó fuera del contexto reutilizable; su operación se conserva.'}})

    def admit_chat(self, device_id, body):
        if not self.share_history:
            raise ValueError('Activa Guardar historial en el chat de la PC para compartirlo. Puedes usar Work con su permiso.')
        if set(body) - {'command_id', 'operation', 'text', 'conversation_id'} or body.get('operation') != 'chat':
            raise ValueError('Unsupported operation')
        if not isinstance(body.get('text'), str) or not 1 <= len(body['text'].strip()) <= 12000:
            raise ValueError('Enter between 1 and 12000 characters')
        conversation_id = body.get('conversation_id')
        if not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 160:
            raise ValueError('Select a PC conversation')
        body = dict(body)
        command_id = body.get('command_id')
        payload = {k:v for k,v in body.items() if k != 'command_id'}
        admission = self.store.admit_command(device_id, command_id, payload)
        if admission['duplicate']:
            return self.command(device_id, command_id)
        task_id = admission['task_id']
        try:
            memory = self.shared.capture_scope(conversation_id)
        except ValueError:
            self.store.finish_command(task_id,'failed',{'error':{'code':'MEMORY_SCOPE_CHANGED','message':'El contexto del chat cambió; vuelve a consultar su estado.'}})
            return self.command(device_id,command_id)

        user_text = body['text'].strip()
        preferences = dict(self.preferences or {})
        engine_available = preferences.get('provider') == 'bridge' and (
            preferences.get('selection_mode') == 'automatic_free' or
            bool(preferences.get('model') and preferences.get('provider_name')))
        def engine_unavailable():
            self.store.finish_command(task_id, 'failed', {'error':{'code':'ENGINE_NOT_AVAILABLE',
                'message':'Select a configured API connection in Axx. Mobile Axx Connect queries still require tool isolation verification.'}})
        if not self._chat_slots.acquire(blocking=False):
            self.store.finish_command(task_id, 'failed', {'error':{'code':'BUSY','message':'Axx is busy. Your text is still saved on the phone.'}})
            return self.command(device_id, command_id)

        def run():
            try:
                self.store.finish_command(task_id, 'running')
                snapshot = self.shared.merge_messages([{'id':task_id+':user', 'role':'user', 'text':body['text'], 'at':time.time()*1000}], 'mobile', conversation_id, **memory)
                self.notify_events()

                # 1. If this is an explicit or recognizable command/plan for the PC, execute/prepare it directly on the PC
                pc_ans = self._execute_pc_command(device_id, user_text, conversation_id, task_id, memory=memory)
                if pc_ans is not None:
                    ans_msg = {'id':task_id+':assistant', 'role':'assistant', 'text':pc_ans, 'at':time.time()*1000}
                    self.shared.merge_messages([ans_msg], 'pc', conversation_id, **memory)
                    self.emit_event('chat.completed', {'conversation_id': conversation_id, 'message': {**ans_msg, 'source': 'pc', 'conversation_id': conversation_id}})
                    self.store.finish_command(task_id, 'completed', {'choices': [{'message': {'role': 'assistant', 'content': pc_ans}}]})
                    return

                if not engine_available:
                    self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': task_id, 'state': 'failed', 'phase': 'failed', 'summary': 'Modelo no configurado'})
                    engine_unavailable()
                    return

                # 2. General conversational query (with optional bounded chat tools when authorized on both PC and phone)
                pc_sys_prompt = (
                    "Eres Axx, el asistente autónomo ejecutándose en la computadora principal del usuario (Windows PC). "
                    "El usuario se comunica desde su teléfono mediante Axx Mobile. "
                    "Cualquier orden o consulta sobre el sistema, programas, ventanas, procesos o archivos se refiere "
                    "a la PC anfitriona. No afirmes haber ejecutado ninguna acción sin un recibo del ejecutor. "
                )
                messages = [{'role': 'system', 'content': pc_sys_prompt}]
                for m in snapshot['messages'][-100:]:
                    messages.append({'role': m['role'], 'content': m['text']})

                request = {'request_id':task_id, 'conversation_id':memory['memory_scope']['task_id'] if memory else conversation_id, 'messages': messages,
                           **{key:memory[key] for key in ('memory_scope','memory_context_id') if memory and key in memory}}
                for key in ('model', 'provider_name'):
                    request[key] = preferences.get(key, '')
                request['selection_mode'] = preferences.get('selection_mode', 'manual')
                if (preferences.get('chat_tools') is True
                        and self.store.device_has_scope(device_id, 'tools.control')
                        and memory and 'memory_scope' in memory and 'memory_context_id' in memory):
                    request['axx_tools'] = True
                    request['mobile_device_id'] = device_id
                result = self.backend_call('POST', '/axx-api/chat', request)
                if result.get('ok', True) is False:
                    self.store.finish_command(task_id, 'failed', result)
                    self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': task_id, 'state': 'failed', 'phase': 'failed'})
                    return
                answer = result.get('choices', [{}])[0].get('message', {}).get('content')
                tool_receipt = result.get('axx_tool_receipt')
                if isinstance(tool_receipt, dict):
                    t_state = tool_receipt.get('state', 'unknown')
                    t_cmd = tool_receipt.get('command_id') or 'herramienta'
                    t_op = tool_receipt.get('operation_id') or task_id
                    if t_state == 'succeeded' and tool_receipt.get('postconditions_passed') is True:
                        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': t_op, 'state': 'succeeded', 'phase': 'succeeded', 'summary': t_cmd})
                        if result.get('axx_tool_continuation') is True and isinstance(answer, str) and answer.strip():
                            receipt_note = ''
                        else:
                            out_str = json.dumps(tool_receipt.get('output'), ensure_ascii=False)[:8000]
                            receipt_note = f'Ejecutado y verificado en la PC ({t_cmd}):\n{out_str}'
                    elif t_state == 'awaiting_approval':
                        receipt_note = f'Acción preparada en la PC ({t_cmd}). Requiere aprobación en la PC. Operación: {t_op}.'
                        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': t_op, 'state': 'awaiting_approval', 'phase': 'awaiting_approval', 'summary': t_cmd})
                    else:
                        err_text = (tool_receipt.get('error') or {}).get('message') or f'Estado: {t_state}'
                        receipt_note = f'La herramienta no se confirmó ({t_cmd}): {err_text}.'
                        self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': t_op, 'state': t_state, 'phase': 'failed', 'summary': t_cmd})
                    if receipt_note:
                        answer = (answer.strip() + '\n\n' + receipt_note).strip() if isinstance(answer, str) and answer.strip() else receipt_note
                if not isinstance(answer, str):
                    raise ValueError('The engine did not return a conversation response')
                ans_msg = {'id':task_id+':assistant', 'role':'assistant', 'text':answer, 'at':time.time()*1000}
                self.shared.merge_messages([ans_msg], 'pc', conversation_id, **memory)
                self.emit_event('chat.completed', {'conversation_id': conversation_id, 'message': {**ans_msg, 'source': 'pc', 'conversation_id': conversation_id}})
                self.store.finish_command(task_id, 'completed', result)
            except Exception:
                LOG.exception('Mobile conversation outcome unavailable')
                self.emit_event('operation.changed', {'_device_id': device_id, 'operation_id': task_id, 'state': 'outcome_unknown', 'phase': 'outcome_unknown'})
                self.store.finish_command(task_id, 'outcome_unknown', {'error':{'code':'OUTCOME_UNKNOWN','message':'Check status before sending again.'}})
            finally:
                self._chat_slots.release()
        threading.Thread(target=run, name='axx-mobile-chat', daemon=True).start()
        return self.command(device_id, command_id)

    @classmethod
    def for_backend(cls, server, state_path, data_dir):
        def call(method, path, body, *, desktop=False):
            token = server.host_token if desktop else server.mobile_token
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=75)
            try:
                connection.request(method, path, body=json.dumps(body) if body is not None else None,
                                   headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
                response = connection.getresponse()
                raw = response.read(8*1024*1024+1)
                if len(raw) > 8*1024*1024:
                    raise ValueError('Respuesta demasiado grande')
                result = json.loads(raw)
                if response.status >= 400:
                    result['ok'] = False
                return result
            finally:
                connection.close()
        gateway = cls(state_path, data_dir, call)
        gateway.desktop_call = lambda method, path, body: call(method, path, body, desktop=True)
        evo = getattr(server, 'evolution_runtime', None)
        gateway.event_hub = getattr(evo, 'event_hub', None)
        if evo is not None:
            evo.mobile_gateway = gateway
        return gateway

    def status(self):
        with self._lock:
            settings = self.store.access_settings()
            always_on = settings['always_on']
            network = self.network.status(settings['network_mode'])
            network_fields = {'network_mode': settings['network_mode'], 'network': network,
                              'network_ready': network['ready'], 'network_message': network['message'],
                              'remote_ready': settings['network_mode'] == 'tailscale' and network['ready']}
            if not self.httpd:
                return {"enabled": False, "phone_near": False, "always_on": always_on, "devices": self.store.devices(), **network_fields}
            return {"enabled": True, "phone_near": time.monotonic() - self._last_contact < 60, "endpoint": f"https://{self.httpd.server_address[0]}:{self.httpd.server_port}",
                    "fingerprint": self._identity[2], "always_on": always_on, "devices": self.store.devices(), **network_fields}

    def set_network_mode(self, mode):
        self.network.validate_mode(mode)
        if mode != self.store.access_settings()['network_mode']:
            self.stop()
            self.store.set_network_mode(mode)
        return self.start()

    def start(self, create_pairing=True):
        with self._lock:
            settings = self.store.access_settings()
            if self.httpd:
                if settings['network_mode'] == 'tailscale':
                    address = self.network.resolve('tailscale')
                    if address != self.httpd.server_address[0]:
                        raise RuntimeError('La dirección de Tailscale cambió. Apaga el acceso y genera un QR nuevo.')
                return self.pairing() if create_pairing else self.status()
            host = self.network.resolve(settings['network_mode'])
            cert, key, fingerprint = _identity_files(self.data_dir, host)
            gateway = self

            class Handler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def setup(self):
                    self._tls_failed = False
                    self.request.settimeout(10)
                    self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    try:
                        self.request = context.wrap_socket(self.request, server_side=True)
                    except (ssl.SSLError, ConnectionResetError, BrokenPipeError, TimeoutError, EOFError, OSError) as exc:
                        self._tls_failed = True
                        LOG.debug("Mobile gateway TLS handshake aborted by %s: %s", self.client_address, exc)
                        return
                    super().setup()

                def handle(self):
                    if getattr(self, '_tls_failed', False):
                        return
                    super().handle()

                def finish(self):
                    try:
                        if not getattr(self, '_tls_failed', False):
                            super().finish()
                    finally:
                        try:
                            self.request.close()
                        except OSError:
                            pass

                def log_message(self, format, *args):
                    req_path = self.path.split("?", 1)[0]
                    if req_path in (
                        '/v1/lyrics', '/v1/status', '/v1/widgets', '/v1/control/events',
                        '/v1/control/status', '/v1/voice/poll', '/v1/events', '/v1/snapshot',
                        '/v1/ambient/audio', '/v1/ambient/read', '/v1/ambient/transcript', '/v1/ambient/heartbeat', '/v1/ambient/status',
                    ):
                        LOG.debug("%s %s", self.command, req_path)
                    else:
                        LOG.info("%s %s", self.command, req_path)

                def _send(self, status, data, extra_headers=None):
                    body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    if extra_headers:
                        for header_name, header_val in extra_headers.items():
                            self.send_header(header_name, header_val)
                    req_path = urllib.parse.urlsplit(self.path).path
                    client_close = self.headers.get("Connection", "").lower() == "close"
                    keepalive = status == 200 and not client_close and req_path in (
                        '/v1/control/events', '/v1/control/status', '/v1/control/renew',
                        '/v1/status', '/v1/snapshot', '/v1/tasks', '/v1/events',
                        '/v1/voice/poll', '/v1/files/status', '/v1/widgets', '/v1/lyrics',
                    )
                    self.send_header("Connection", "keep-alive" if keepalive else "close")
                    self.end_headers()
                    self.wfile.write(body)
                    self.close_connection = not keepalive

                def _body(self):
                    if self.headers.get('Origin') or self.headers.get('Transfer-Encoding'):
                        raise ValueError('This transport requires the native Axx client')
                    if self.headers.get_content_type() != 'application/json':
                        raise ValueError('application/json is required')
                    length = self.headers.get("Content-Length", "")
                    if not length.isdecimal() or not 0 < int(length) <= MAX_BODY:
                        raise ValueError("Request body is missing or too large")
                    value = json.loads(self.rfile.read(int(length)))
                    if not isinstance(value, dict):
                        raise ValueError("Request must be a JSON object")
                    return value

                def _authorize(self, scope):
                    if gateway.httpd is not self.server:
                        self._send(403, {'ok':False,'error':{'code':'GATEWAY_DISABLED','message':'Mobile access is off on the PC. Generate a new QR in Axx settings.'}})
                        return False
                    if self.headers.get('Origin'):
                        self._send(403, {'ok':False, 'error':{'code':'NATIVE_CLIENT_REQUIRED'}})
                        return False
                    value = self.headers.get("Authorization", "")
                    credential = value[7:] if value.startswith("Bearer ") else ""
                    self.device_id = gateway.store.device_for(credential, scope)
                    if not self.device_id:
                        self._send(403, {"ok": False, "error": {"code": "SCOPE_DENIED",
                                  "message": "This device is not authorized for this operation."}})
                        return False
                    gateway._last_contact = time.monotonic()
                    return True

                def do_GET(self):
                    if not self.server.handler_slots.acquire(blocking=False):
                        self._send(503, {'ok': False, 'error': {'code': 'SERVER_BUSY', 'message': 'Axx está ocupado; reintentando…'}}, {'Retry-After': '1'})
                        return
                    try:
                        routes = {
                            "/v1/status": ("/axx-api/status", "query"),
                            "/v1/catalog": ("/axx-api/actions", "query"),
                            "/v1/providers": ("/axx-api/providers", "query"),
                            "/v1/tasks": ("/axx-api/commands/operations", "query"),
                            "/v1/omnis/overview": ("/axx-api/agents/v1/omnis/overview", "query"),
                        }
                        path = urllib.parse.urlsplit(self.path).path
                        if path == '/v1/ambient/status':
                            if self._authorize('voice'):
                                self._send(200, {'ok': True, 'data': gateway.ambient_audio.phone_status(self.device_id)})
                            return
                        if path == '/v1/work/omnis-status':
                            if not self._authorize('tools.control'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)
                            if set(query) - {'conversation_id'} or any(len(v) != 1 or not v[0] for v in query.values()):
                                raise ValueError('Exact shared conversation required')
                            self._send(200, {'ok': True, 'data': gateway.omnis_status(self.device_id, query.get('conversation_id', [None])[0])})
                            return
                        if path == '/v1/events':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if set(query) - {'after'} or ('after' in query and (len(query['after']) != 1 or not query['after'][0].isdecimal())):
                                raise ValueError('after must be a nonnegative integer')
                            after = int(query['after'][0]) if 'after' in query else 0
                            self.request.settimeout(max(30.0, float(gateway._event_wait_timeout) + 10.0))
                            try:
                                result = gateway.poll_events(self.device_id, after)
                            finally:
                                try:
                                    self.request.settimeout(10)
                                except OSError:
                                    pass
                            self._send(200, {'ok': True, 'data': result})
                            return
                        if path == '/v1/files/status':
                            if self._authorize('query'):
                                self._send(200, {'ok': True, 'data': gateway.transfers.status(self.device_id)})
                            return
                        if path in ('/v1/transfers', '/v1/files/dictation'):
                            if not self._authorize('voice' if path.endswith('/dictation') else 'query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            key = 'request_id' if path.endswith('/dictation') else 'transfer_id'
                            if set(query) != {key} or len(query[key]) != 1:
                                raise ValueError(key + ' required')
                            result = (gateway.dictation.status(self.device_id, query[key][0]) if key == 'request_id'
                                      else gateway.transfers.get(query[key][0], self.device_id))
                            self._send(200, {'ok': True, 'data': result}); return
                        if path == '/v1/control/status':
                            if self._authorize('query'):
                                self._send(200, {'ok':True,'data':gateway.control.status(self.device_id)})
                            return
                        if path == '/v1/command':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if set(query) != {'command_id'} or len(query['command_id']) != 1:
                                raise ValueError('command_id required')
                            command = gateway.command(self.device_id, query['command_id'][0])
                            self._send(200 if command else 404, {'ok':bool(command), 'data':command})
                            return
                        if path == '/v1/avatar/operation':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if set(query) != {'operation_id'} or len(query['operation_id']) != 1:
                                raise ValueError('operation_id required')
                            result = gateway.avatar_operation(self.device_id, query['operation_id'][0])
                            self._send(200 if result else 404, {'ok': bool(result), 'data': result});return
                        if path == '/v1/work/operation':
                            if not self._authorize('tools.control'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if set(query) != {'operation_id'} or len(query['operation_id']) != 1:
                                raise ValueError('operation_id required')
                            operation = gateway.work_operation(query['operation_id'][0], self.device_id)
                            self._send(200 if operation else 404, {'ok': bool(operation), 'data': operation});return
                        if path == '/v1/work/spaces':
                            if self._authorize('tools.control'):
                                self._send(200, {'ok': True, 'data': gateway.work_spaces()})
                            return
                        if path == '/v1/work/catalog':
                            if self._authorize('tools.control'):
                                self._send(200, {'ok': True, 'data': gateway.work_catalog()})
                            return
                        if path in ('/v1/work/missions', '/v1/work/mission', '/v1/work/mission-correction'):
                            if not self._authorize('tools.control'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)
                            key = 'conversation_id' if path.endswith('/missions') else 'command_id' if path.endswith('/mission-correction') else 'operation_id'
                            if (set(query) != {key} and not (path.endswith('/missions') and not query)
                                    or any(len(values) != 1 or not values[0] for values in query.values())):
                                raise ValueError(key + ' required')
                            value = query.get(key, [None])[0]
                            result = (gateway.work_missions(self.device_id, value) if path.endswith('/missions') else
                                      gateway.work_mission_correction(self.device_id, value) if path.endswith('/mission-correction') else
                                      gateway.work_mission(self.device_id, value))
                            self._send(200 if result else 404, {'ok': bool(result), 'data': result}); return
                        if path == '/v1/widgets':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if query not in ({}, {'refresh': ['1']}):
                                raise ValueError('Only refresh=1 is accepted')
                            self._send(200, {'ok': True, 'data': gateway.widgets.snapshot(self.device_id, refresh=bool(query))})
                            return
                        if path == '/v1/widgets/space-action':
                            if not self._authorize('tools.control'): return
                            if urllib.parse.urlsplit(self.path).query:
                                raise ValueError('La acción de Space no admite parámetros en la URL')
                            self._send(200, {'ok': True, 'data': gateway.space_action(self.device_id, body)})
                            return
                        if path == '/v1/widgets/assistance':
                            if not self._authorize('tools.control'): return
                            if urllib.parse.urlsplit(self.path).query:
                                raise ValueError('La acción de asistencia no admite parámetros en la URL')
                            self._send(200, {'ok': True, 'data': gateway.assistance_action(self.device_id, body)})
                            return
                        if path == '/v1/ollama/center':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if query not in ({}, {'refresh': ['1']}):
                                raise ValueError('Only refresh=1 is accepted')
                            self._send(200, {'ok': True, 'data': gateway.ollama_center(bool(query))})
                            return
                        if path == '/v1/lyrics':
                            if not self._authorize('query'): return
                            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                            if set(query) - {'have'} or any(len(v) != 1 or not re.fullmatch(r'[0-9a-f]{16}', v[0]) for v in query.values()):
                                raise ValueError('Only have=<track key> is accepted')
                            self._send(200, {'ok': True, 'data': gateway.widgets.lyrics(self.device_id, query.get('have', [None])[0])})
                            return
                        if path == '/v1/appearance':
                            if self._authorize('query'):
                                self._send(200, {'ok':True,'data':{'appearance':gateway.appearance}})
                            return
                        if path == '/v1/snapshot':
                            if self._authorize('query'):
                                device = next(d for d in gateway.store.devices() if d['device_id'] == self.device_id)
                                snapshot = gateway.shared.snapshot() if gateway.share_history else {'conversation_id':'main','cursor':0,'messages':[]}
                                chat_available = bool(gateway.share_history and snapshot.get('conversation_id') != 'main')
                                chat_blocked_reason = (None if chat_available else
                                                       'history_disabled' if not gateway.share_history else 'no_conversation')
                                model_status = 'ready' if gateway.engine_available() else 'unconfigured'
                                always_on = gateway.store.access_settings()['always_on']
                                self._send(200, {'ok':True, 'data':{**snapshot, 'appearance':gateway.appearance,
                                    'pc_name':gateway.pc_name, 'scopes':device['scopes'], 'inference':gateway.preferences,
                                    'server_epoch': gateway.server_epoch,
                                    'chat_available': chat_available,
                                    'chat_blocked_reason': chat_blocked_reason,
                                    'model_status': model_status,
                                    'always_on': always_on,
                                    'capabilities':{'avatar_customization':True,
                                                    'events_stream': True,
                                                    'live_sync': True,
                                                    'action_brain': True,
                                                    'media_control': True,
                                                    'widgets': True,
                                                    'spaces_status': True,
                                                    'lyrics': True,
                                                    **({'mission_continuity':True,'omnis_status':True} if gateway.share_history else {})}}})
                            return
                        if path not in routes:
                            self._send(404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "Unknown route"}})
                            return
                        backend_path, scope = routes[path]
                        if not self._authorize(scope):
                            return
                        data = gateway.backend_call("GET", backend_path, None)
                        if path == "/v1/catalog":
                            data = {"tools": data.get("tools", [])} if isinstance(data, dict) else {"tools": []}
                        elif path == "/v1/tasks":
                            operations = data.get('operations', [])
                            data = {'operations': [op for op in operations
                                if (gateway.store.work_request(op['operation_id']) or {}).get('device_id') == self.device_id]}
                        self._send(200, {"ok": True, "data": data})
                    except PairingError:
                        self._send(403, {'ok': False, 'error': {'code': 'SCOPE_DENIED', 'message': 'This device is no longer authorized.'}})
                    except (ValueError, TypeError) as exc:
                        self._send(400, {'ok': False, 'error': {'code': 'INVALID_REQUEST', 'message': str(exc)}})
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, ssl.SSLError, OSError):
                        self.close_connection = True
                    except Exception:
                        LOG.exception("Mobile GET failed")
                        try:
                            self._send(502, {"ok": False, "error": {"code": "BACKEND_UNAVAILABLE",
                                      "message": "Axx could not complete the query."}})
                        except OSError:
                            self.close_connection = True
                    finally:
                        self.server.handler_slots.release()

                def do_POST(self):
                    if not self.server.handler_slots.acquire(blocking=False):
                        self._send(503, {'ok': False, 'error': {'code': 'SERVER_BUSY', 'message': 'Axx está ocupado; reintentando…'}}, {'Retry-After': '1'})
                        return
                    try:
                        path = urllib.parse.urlsplit(self.path).path
                        body = self._body()
                        if path == '/v1/files/dictation':
                            if self._authorize('voice'):
                                self._send(200, {'ok': True, 'data': gateway.dictation.submit(self.device_id, body)})
                            return
                        if path in ('/v1/files/search', '/v1/files/browse'):
                            if self._authorize('files.read'):
                                action = gateway.transfers.browse if path.endswith('/browse') else gateway.transfers.search
                                self._send(200, {'ok': True, 'data': action(self.device_id, body)})
                            return
                        if path in ('/v1/transfers/create', '/v1/transfers/chunk', '/v1/transfers/pause',
                                    '/v1/transfers/resume', '/v1/transfers/cancel', '/v1/transfers/finish', '/v1/transfers/receipt'):
                            if not self._authorize('query'): return
                            action = path.rsplit('/', 1)[1]
                            result = (gateway.transfers.create(self.device_id, body) if action == 'create'
                                      else gateway.transfers.chunk(self.device_id, body) if action == 'chunk'
                                      else gateway.transfers.action(action, self.device_id, body))
                            self._send(200, {'ok': True, 'data': result}); return
                        if path in ('/v1/control/acquire','/v1/control/renew','/v1/control/events','/v1/control/release'):
                            operation=path.rsplit('/',1)[1]
                            if not self._authorize('query' if operation=='release' else 'input.control'):return
                            result=getattr(gateway.control,operation)(self.device_id,body)
                            self._send(200, {'ok':True,'data':result});return
                        if path == '/v1/media/control':
                            if not self._authorize('input.control'): return
                            self._send(200, {'ok': True, 'data': gateway.media_control(self.device_id, body)})
                            return
                        if path == '/v1/avatar/customize':
                            if not self._authorize('input.control'):return
                            result = gateway.avatar_customize(self.device_id, body)
                            self._send(200, {'ok':True,'data':result});return
                        if path == '/v1/avatar/gesture':
                            if not self._authorize('input.control'):return
                            self._send(200, {'ok':True,'data':gateway.avatar_gesture(self.device_id,body)});return
                        if path == '/v1/work/execute':
                            if not self._authorize('tools.control'):return
                            self._send(200, {'ok':True,'data':gateway.work_execute(self.device_id,body)});return
                        if path == '/v1/work/resolve':
                            if not self._authorize('tools.control'):return
                            self._send(200, {'ok':True,'data':gateway.work_resolve(body)});return
                        if path == '/v1/work/computer-stop':
                            if not self._authorize('tools.control'):return
                            if urllib.parse.urlsplit(self.path).query:
                                raise ValueError('La interrupción no admite parámetros en la URL')
                            self._send(200, {'ok':True, 'data':gateway.interrupt_computer(self.device_id,body)})
                            return
                        if path == '/v1/work/mission-correct':
                            if not self._authorize('tools.control'):return
                            if urllib.parse.urlsplit(self.path).query:
                                raise ValueError('La corrección no admite parámetros en la URL')
                            self._send(200, {'ok':True,'data':gateway.work_mission_correct(self.device_id,body)});return
                        if path == "/v1/pair/claim":
                            if gateway.httpd is not self.server:
                                raise PairingError('Mobile access is off')
                            authorization = self.headers.get('Authorization', '')
                            credential = authorization[7:] if authorization.startswith('Bearer ') else None
                            result = gateway.store.consume_pairing(body.get("code"), body.get("device_name", ""), credential=credential)
                            gateway._last_contact = time.monotonic()
                            gateway._claimed = True
                            gateway._pairing_deadline = 0
                            self._send(200, {"ok": True, "device_id": result["device_id"],
                                             "credential": result["credential"], "scopes": result["scopes"]})
                            return
                        if path == "/v1/commands":
                            if not self._authorize("query"):
                                return
                            result = gateway.admit_chat(self.device_id, body)
                            self._send(202, {'ok':True, 'data':result})
                            return
                        if path.startswith('/v1/ambient/'):
                            if not self._authorize('voice'): return
                            relay = gateway.ambient_audio
                            if path == '/v1/ambient/request' and set(body) == {'direction'}:
                                result = relay.request(self.device_id, body['direction'])
                            elif path == '/v1/ambient/activate' and set(body) == {'session_id'}:
                                result = relay.activate_from_phone(body['session_id'], self.device_id)
                            elif path == '/v1/ambient/heartbeat' and set(body) == {'session_id'}:
                                result = relay.heartbeat(body['session_id'], 'phone', self.device_id)
                            elif path == '/v1/ambient/stop' and set(body) == {'session_id'}:
                                result = relay.stop(body['session_id'], self.device_id)
                            elif path == '/v1/ambient/audio' and set(body) == {'session_id', 'sequence', 'pcm'}:
                                if not isinstance(body['pcm'], str) or len(body['pcm']) > 43000: raise ValueError('Invalid audio chunk')
                                relay.write(body['session_id'], 'phone', body['sequence'], base64.b64decode(body['pcm'], validate=True), self.device_id)
                                result = {'accepted': True}
                            elif path == '/v1/ambient/read' and set(body) == {'session_id'}:
                                chunk = relay.read(body['session_id'], 'phone', self.device_id)
                                result = None if chunk is None else {'sequence': chunk[0], 'pcm': base64.b64encode(chunk[1]).decode('ascii')}
                            elif path == '/v1/ambient/transcript' and set(body) == {'session_id', 'after'}:
                                result = {'lines': relay.transcript(body['session_id'], self.device_id, body['after'])}
                            else: raise ValueError('Invalid ambient audio request')
                            self._send(200, {'ok': True, 'data': result}); return
                        if path in ('/v1/voice/poll','/v1/voice/audio','/v1/voice/cancel','/v1/voice/action'):
                            if not self._authorize('voice'):return
                            if path.endswith('/poll'):result=gateway.voice.poll(self.device_id,body)
                            elif path.endswith('/audio'):result=gateway.voice.audio(self.device_id,body)
                            elif path.endswith('/action'):result=gateway.voice.phone_action(self.device_id,body)
                            else:
                                if set(body)!={'session_id'}:raise ValueError('session_id required')
                                result=gateway.voice.cancel(body['session_id'],self.device_id)
                            self._send(200, {'ok':True,'data':result});return
                        self._send(404, {"ok": False, "error": {"code": "NOT_FOUND", "message": "Unknown route"}})
                    except CommandConflict:
                        self._send(409, {'ok':False, 'error':{'code':'COMMAND_CONFLICT','message':'This ID already belongs to another request.'}})
                    except PairingError:
                        self._send(403, {"ok": False, "error": {"code": "PAIRING_REJECTED",
                                  "message": "This QR expired, was already used or is invalid. Select Show new QR on your PC and scan again."}})
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        self._send(400, {"ok": False, "error": {"code": "INVALID_REQUEST", "message": str(exc)}})
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, ssl.SSLError, OSError):
                        self.close_connection = True
                    except Exception:
                        LOG.exception("Mobile POST failed")
                        try:
                            self._send(502, {"ok": False, "error": {"code": "BACKEND_UNAVAILABLE",
                                      "message": "Axx could not complete the operation."}})
                        except OSError:
                            self.close_connection = True
                    finally:
                        self.server.handler_slots.release()

            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            if os.name == 'nt':
                from backend.auth.chatgpt_auth import _dpapi_decrypt
                descriptor, temporary = tempfile.mkstemp(dir=self.data_dir, suffix='.pem')
                try:
                    with os.fdopen(descriptor, 'wb') as output: output.write(_dpapi_decrypt(key.read_bytes()))
                    context.load_cert_chain(str(cert), temporary)
                finally:
                    Path(temporary).unlink(missing_ok=True)
            else:
                context.load_cert_chain(str(cert), str(key))
            httpd = BoundedHTTPServer((host, settings['port']), Handler)
            self.httpd = httpd
            self.thread = threading.Thread(target=httpd.serve_forever, name="axx-mobile-gateway", daemon=True)
            self.thread.start()
            self._identity = (cert, key, fingerprint)
            self._last_contact = time.monotonic()
            self._claimed = False
            self.store.set_access_settings(always_on=settings['always_on'], port=httpd.server_port)
            def watchdog():
                while self.httpd is httpd:
                    time.sleep(1)
                    self.expire_idle(httpd)
            threading.Thread(target=watchdog, name='axx-mobile-idle', daemon=True).start()
            return self.pairing() if create_pairing else self.status()

    def set_always_access(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('enabled must be a boolean')
        if enabled:
            self.start(create_pairing=False)
            self.store.set_access_settings(always_on=True, port=self.httpd.server_port)
            return self.status()
        self.store.set_access_settings(always_on=False)
        self.stop()
        return self.status()

    def resume(self):
        if not self.store.access_settings()['always_on']:
            return
        self._resume_stop.clear()
        try:
            self.start(create_pairing=False)
            return
        except (OSError, RuntimeError):
            LOG.warning('Persistent mobile access not ready at startup; retrying in background')

        def _retry():
            # Tailscale or Wi-Fi may come up long after sign-in: keep trying instead of leaving the phone offline until a restart.
            for delay in itertools.chain((3, 6, 12, 20, 30, 30), itertools.repeat(60)):
                if self._resume_stop.wait(delay):
                    return
                with self._lock:
                    if self.httpd or not self.store.access_settings()['always_on']:
                        return
                try:
                    self.start(create_pairing=False)
                    return
                except (OSError, RuntimeError):
                    LOG.debug('Persistent mobile access retry deferred')

        threading.Thread(target=_retry, daemon=True, name='axx-mobile-resume').start()

    def pairing(self):
        with self._lock:
            self.store.invalidate_pairings()
            code = self.store.create_pairing()
            # A fresh QR needs its full scan window, including while Android opens its camera.
            self._pairing_deadline = time.monotonic() + 120
            endpoint = self.status()['endpoint']
            fingerprint = self._identity[2]
            pairing_uri = "axx://pair?" + urllib.parse.urlencode({"endpoint": endpoint, "fingerprint": fingerprint, "code": code})
            return {**self.status(), "endpoint": endpoint, "fingerprint": fingerprint,
                    "pairing_code": code, "pairing_uri": pairing_uri, "expires_in": 120,
                    "scopes": ["query", "voice"]}

    def expire_idle(self, server):
        with self._lock:
            now = time.monotonic()
            timeout = self.CLAIMED_IDLE_TIMEOUT if self._claimed else self.UNCLAIMED_IDLE_TIMEOUT
            if (self.httpd is server and not self.store.access_settings()['always_on'] and now >= self._pairing_deadline
                    and now - self._last_contact > timeout):
                self.stop()

    def close(self):
        self.stop()
        self.control.close()
        self.transfers.close()

    def revoke(self, device_id):
        self.control.disconnect(device_id)
        self.voice.disconnect(device_id)
        self.ambient_audio.disconnect(device_id)
        self.clear_avatar_device(device_id)
        return self.store.revoke(device_id)

    def stop(self):
        self._resume_stop.set()
        self.control.disconnect()
        self.voice.disconnect()
        self.ambient_audio.disconnect()
        with self._lock:
            self.store.invalidate_pairings()
            httpd, thread = self.httpd, self.thread
            self.httpd = self.thread = None
            if not httpd:
                return False
        self.notify_events()
        httpd.shutdown()
        httpd.server_close()
        if thread:
            thread.join(timeout=2)
        return True
