"""Unified permission experience over Guardian, Computer Use and Sentinel.

The user accepts one assistance mode for a conversation/session. The broker
persists that intent, revokes previous grants on change, creates only the
existing granular authorities needed for the selected scope and reports the
real effective state. It never creates a parallel security system and never
lets a model grant itself permissions.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

MODE_LABELS = {
    'conversation': 'Conversación',
    'assistant': 'Asistente activo',
    'autonomous': 'Autónomo',
}
MODE_RULES = {
    'conversation': {'observe': False, 'input': False, 'tools': False, 'delegate': False,
                     'background': False, 'live_context': False},
    'assistant': {'observe': True, 'input': True, 'tools': True, 'delegate': False,
                  'background': False, 'live_context': True},
    'autonomous': {'observe': True, 'input': True, 'tools': True, 'delegate': True,
                   'background': True, 'live_context': True},
}
SCOPES = ('conversation', 'window', 'desktop')
MAX_DURATION_MINUTES = 720


def _clean_text_list(value, limit=40, item_max=240):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError('La lista de aplicaciones o recursos no es válida')
    cleaned = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > item_max:
            raise ValueError('Aplicación o recurso inválido en el alcance')
        cleaned.append(item.strip())
    return list(dict.fromkeys(cleaned))


class UnifiedPermissionBroker:
    def __init__(self, db_path: str):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS axx_permission_modes (
                    conversation_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    scope_json TEXT NOT NULL,
                    destination_json TEXT NOT NULL,
                    pending_intent_json TEXT,
                    granted_at REAL NOT NULL,
                    expires_at REAL,
                    updated_at REAL NOT NULL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def _row(self, conversation_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute('SELECT * FROM axx_permission_modes WHERE conversation_id=?',
                                   (conversation_id,)).fetchone()
        if not row:
            return None
        try:
            scope = json.loads(row['scope_json'] or '{}')
            destination = json.loads(row['destination_json'] or '{}')
            pending = json.loads(row['pending_intent_json']) if row['pending_intent_json'] else None
        except ValueError:
            scope, destination, pending = {}, {}, None
        return {
            'conversation_id': row['conversation_id'], 'mode': row['mode'],
            'scope': scope if isinstance(scope, dict) else {},
            'destination': destination if isinstance(destination, dict) else {},
            'pending_intent': pending, 'granted_at': row['granted_at'],
            'expires_at': row['expires_at'], 'updated_at': row['updated_at'],
        }

    def _store(self, conversation_id: str, *, mode: str, scope: dict, destination: dict,
               pending_intent: Any, granted_at: float, expires_at: float | None) -> None:
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO axx_permission_modes
                   (conversation_id, mode, scope_json, destination_json, pending_intent_json,
                    granted_at, expires_at, updated_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(conversation_id) DO UPDATE SET
                     mode=excluded.mode, scope_json=excluded.scope_json,
                     destination_json=excluded.destination_json,
                     pending_intent_json=excluded.pending_intent_json,
                     granted_at=excluded.granted_at, expires_at=excluded.expires_at,
                     updated_at=excluded.updated_at''',
                (conversation_id, mode, json.dumps(scope, ensure_ascii=False),
                 json.dumps(destination, ensure_ascii=False),
                 json.dumps(pending_intent, ensure_ascii=False) if pending_intent is not None else None,
                 granted_at, expires_at, time.time()))

    def _clear_row(self, conversation_id: str) -> None:
        with self._lock, self._db:
            self._db.execute('DELETE FROM axx_permission_modes WHERE conversation_id=?', (conversation_id,))

    def _active(self, row: dict[str, Any] | None) -> bool:
        return bool(row and row.get('mode') in ('assistant', 'autonomous')
                    and (row.get('expires_at') is None or float(row['expires_at']) > time.time()))

    def set_pending(self, conversation_id: str, intent: dict[str, Any] | None) -> None:
        row = self._row(conversation_id)
        now = time.time()
        if row is None:
            self._store(conversation_id, mode='conversation', scope={'mode': 'conversation'},
                        destination={}, pending_intent=intent, granted_at=now, expires_at=None)
            return
        self._store(conversation_id, mode=row['mode'], scope=row['scope'],
                    destination=row['destination'], pending_intent=intent,
                    granted_at=row['granted_at'], expires_at=row.get('expires_at'))

    def pop_pending(self, conversation_id: str) -> dict[str, Any] | None:
        row = self._row(conversation_id)
        if not row or not row.get('pending_intent'):
            return None
        intent = row['pending_intent']
        self.set_pending(conversation_id, None)
        return intent

    def revoke(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
               connect_id: str | None = None) -> dict[str, Any]:
        if computer_use is not None and connect_id:
            try:
                computer_use.end(connect_id)
            except Exception:
                pass
        if sentinel is not None:
            try:
                sentinel.stop(conversation_id)
            except Exception:
                pass
        self._store(conversation_id, mode='conversation',
                    scope={'mode': 'conversation', 'scope': 'conversation', 'applications': [],
                           'resources': [], 'observe': False, 'input': False},
                    destination={}, pending_intent=None, granted_at=time.time(), expires_at=None)
        return self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                           connect_id=connect_id)

    def authorize(self, conversation_id: str, body: dict[str, Any], *, computer_use: Any = None,
                  sentinel: Any = None, connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError('Solicitud de permiso inválida')
        allowed = {'mode', 'scope', 'duration_minutes', 'destination', 'applications', 'resources',
                   'observe', 'input'}
        if set(body) - allowed or body.get('mode') not in MODE_RULES:
            raise ValueError('Modo de asistencia inválido')
        mode = body['mode']
        rules = MODE_RULES[mode]
        duration = body.get('duration_minutes', 120)
        if type(duration) not in (int, float) or not 5 <= duration <= MAX_DURATION_MINUTES:
            raise ValueError(f'La duración debe estar entre 5 y {MAX_DURATION_MINUTES} minutos')
        scope_request = body.get('scope') or ('conversation' if mode == 'conversation' else 'desktop')
        if scope_request not in SCOPES:
            raise ValueError('Alcance de asistencia inválido')
        if mode == 'conversation' and scope_request != 'conversation':
            raise ValueError('Conversación no concede control del escritorio')
        applications = _clean_text_list(body.get('applications'))
        resources = _clean_text_list(body.get('resources'))
        destination = body.get('destination') if isinstance(body.get('destination'), dict) else {}
        if destination:
            if set(destination) - {'provider_name', 'model', 'allow_sensitive'}:
                raise ValueError('Destinatario de modelo inválido')
            if destination.get('provider_name') and not isinstance(destination['provider_name'], str):
                raise ValueError('Proveedor de destino inválido')
            if config is not None and destination.get('provider_name'):
                known = {p.get('name') for p in config.get('providers', []) if isinstance(p, dict)}
                if destination['provider_name'] not in known:
                    raise ValueError('El proveedor de destino no existe en la configuración')
        scope = {
            'scope': scope_request, 'applications': applications, 'resources': resources,
            'observe': bool(rules['observe'] and body.get('observe', rules['observe'])),
            'input': bool(rules['input'] and body.get('input', rules['input'])) if type(body.get('input', rules['input'])) is bool else bool(rules['input']),
            'tools': bool(rules['tools']), 'delegate': bool(rules['delegate']),
            'background': bool(rules['background']), 'live_context': bool(rules['live_context']),
            'send_to_model': bool(destination.get('provider_name') or destination.get('model')),
        }
        # Preserve a pending user intent across authorization so the operation
        # can resume idempotently without the user repeating the request.
        previous = self._row(conversation_id)
        pending = previous.get('pending_intent') if previous else None
        # Revoke previous authorities before creating the new scope: no
        # permission survives silently from an earlier broader acceptance.
        if computer_use is not None and connect_id:
            try:
                computer_use.end(connect_id)
            except Exception:
                pass
        if sentinel is not None:
            try:
                sentinel.stop(conversation_id)
            except Exception:
                pass
        grants: dict[str, Any] = {'computer_use': None, 'sentinel': None}
        needs_target = False
        if mode != 'conversation' and scope['scope'] in ('desktop', 'window') and computer_use is not None and connect_id:
            if scope['scope'] == 'window':
                needs_target = True
            else:
                try:
                    grants['computer_use'] = computer_use.begin(
                        connect_id, None, None, scope='desktop',
                        image_authorized=True, allow_input=bool(scope['input']),
                        allowed_applications=applications,
                    )
                except ValueError as exc:
                    # Do not claim a grant that the existing authority refused.
                    raise ValueError('Computer Use rechazó el alcance: ' + str(exc)[:180]) from None
        now = time.time()
        self._store(conversation_id, mode=mode, scope=scope, destination=destination,
                    pending_intent=pending, granted_at=now, expires_at=now + float(duration) * 60)
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id, config=config)
        status['grants_created'] = grants
        status['needs_target'] = needs_target
        return status

    def allows(self, conversation_id: str, capability: str) -> bool:
        row = self._row(conversation_id)
        if not self._active(row):
            return False
        rules = MODE_RULES[row['mode']]
        if capability in rules:
            if capability in ('observe', 'input', 'live_context', 'tools', 'delegate', 'background'):
                scoped = row.get('scope') or {}
                return bool(rules[capability] and scoped.get(capability, rules[capability]))
            return bool(rules[capability])
        return False

    def authorize_command(self, conversation_id: str, command_id: str, inputs: dict[str, Any],
                          risk: str | None = None) -> tuple[bool, str]:
        """Whether a deterministic command is covered by the accepted mode."""
        row = self._row(conversation_id)
        if not self._active(row):
            return False, 'No hay un modo de asistencia activo para esta conversación.'
        mode = row['mode']
        scope = row.get('scope') or {}
        if mode == 'conversation':
            return False, 'El modo Conversación no concede control del escritorio ni de aplicaciones.'
        if not scope.get('input', True):
            return False, 'El alcance aceptado es solo de observación; no autoriza entrada física.'
        if scope.get('scope') == 'window':
            return False, 'El alcance de ventana requiere seleccionar la ventana exacta en Computer Use.'
        apps = [a.casefold() for a in scope.get('applications') or []]
        if apps:
            haystack = json.dumps(inputs or {}, ensure_ascii=False).casefold() + ' ' + str(command_id).casefold()
            if not any(app in haystack for app in apps):
                return False, 'La aplicación solicitada está fuera del alcance autorizado.'
        return True, 'covered'

    def status(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
               connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        row = self._row(conversation_id)
        now = time.time()
        expired = bool(row and row.get('expires_at') is not None and float(row['expires_at']) <= now)
        active = self._active(row)
        mode = row['mode'] if active else 'conversation'
        rules = MODE_RULES.get(mode, MODE_RULES['conversation'])
        scope = (row.get('scope') or {}) if active else {'scope': 'conversation'}
        computer_status = {'active': False, 'allow_input': False}
        if computer_use is not None and connect_id:
            try:
                computer_status = computer_use.status(connect_id)
            except Exception:
                computer_status = {'active': False, 'allow_input': False}
        sentinel_status = {'active': False, 'state': 'OFF'}
        if sentinel is not None:
            try:
                sentinel_status = sentinel.status(conversation_id)
            except Exception:
                sentinel_status = {'active': False, 'state': 'OFF'}
        capabilities = []
        if mode == 'conversation':
            capabilities = ['conversación', 'generación de contenido']
        else:
            capabilities = ['observar aplicaciones', 'controlar ventanas', 'usar herramientas compatibles']
            if scope.get('input'):
                capabilities += ['mover mouse y teclado dentro del alcance']
            if mode == 'autonomous':
                capabilities += ['Acts', 'Spaces', 'delegación', 'rutinas y trabajo en segundo plano']
            if scope.get('send_to_model'):
                capabilities += ['enviar observaciones al proveedor autorizado']
        return {
            'conversation_id': conversation_id,
            'mode': mode,
            'mode_label': MODE_LABELS.get(mode, mode),
            'active': active,
            'expired': expired,
            'scope': scope,
            'destination': (row.get('destination') if active else {}) or {},
            'pending_intent': row.get('pending_intent') if row else None,
            'granted_at': row.get('granted_at') if active else None,
            'expires_at': row.get('expires_at') if active else None,
            'expires_in': max(0, int(float(row['expires_at']) - now)) if active and row and row.get('expires_at') else None,
            'capabilities': capabilities,
            'rules': rules,
            'computer_use': computer_status,
            'sentinel': sentinel_status,
            'stop_available': bool(active or computer_status.get('active') or sentinel_status.get('active')),
            'modes': [{'id': key, 'label': MODE_LABELS[key], 'rules': MODE_RULES[key]} for key in MODE_RULES],
        }
