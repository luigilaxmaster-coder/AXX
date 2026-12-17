"""Unified permission experience over Guardian, Computer Use and Sentinel.

One informed acceptance coordinates the existing authorities: Live Context
(adaptive perception with AUTO WINDOW), Computer Use, tools, Magic Pen,
REFLEX, OMNIS, Acts and Spaces when the accepted scope includes them. It
never creates a parallel security system, never lets a model grant itself
permissions and synchronizes expiry, revocation and effective state.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

from backend.workspaces import auto_window

MODE_LABELS = {
    'conversation': 'Conversación',
    'assistant': 'Asistente activo',
    'autonomous': 'Autónomo',
}
MODE_RULES = {
    'conversation': {'observe': False, 'input': False, 'tools': False, 'delegate': False,
                     'background': False, 'live_context': False, 'computer_use': False},
    'assistant': {'observe': True, 'input': True, 'tools': True, 'delegate': False,
                  'background': False, 'live_context': True, 'computer_use': True},
    'autonomous': {'observe': True, 'input': True, 'tools': True, 'delegate': True,
                   'background': True, 'live_context': True, 'computer_use': True},
}
SCOPES = ('conversation', 'window', 'desktop', 'auto')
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

    @staticmethod
    def _end_authorities(computer_use: Any, sentinel: Any, conversation_id: str,
                         connect_id: str | None) -> list[str]:
        stopped = []
        if computer_use is not None and connect_id:
            try:
                computer_use.end(connect_id)
                stopped.append('computer_use')
            except Exception:
                pass
        if sentinel is not None:
            try:
                sentinel.stop(conversation_id)
                stopped.append('sentinel')
            except Exception:
                pass
        return stopped

    def revoke(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
               connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        stopped = self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
        self._store(conversation_id, mode='conversation',
                    scope={'mode': 'conversation', 'scope': 'conversation', 'applications': [],
                           'excluded_apps': [], 'resources': [], 'all_apps': False, 'auto_window': True,
                           'observe': False, 'input': False, 'tools': False, 'live_context': False,
                           'computer_use': False},
                    destination={}, pending_intent=None, granted_at=time.time(), expires_at=None)
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id, config=config)
        status['stopped'] = stopped
        return status

    @staticmethod
    def _provider(config: dict | None, name: str | None, model: str | None = None):
        if not isinstance(config, dict):
            return None
        rows = [p for p in config.get('providers', []) if isinstance(p, dict) and p.get('name') == name]
        if model is not None:
            rows = [p for p in rows if str(p.get('model') or '') == str(model)]
        return rows[0] if len(rows) == 1 else None

    @classmethod
    def _resolve_destination(cls, body_destination: Any, config: dict | None,
                             intelligence_profile: Any) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
        """Resolve primary authorized destination + allowed sensitive recipient set."""
        if not isinstance(config, dict) or not config.get('providers'):
            return None, []
        primary = None
        if isinstance(body_destination, dict) and body_destination:
            if set(body_destination) - {'provider_name', 'model', 'allow_sensitive'}:
                raise ValueError('Destinatario de modelo inválido')
            provider_name = str(body_destination.get('provider_name') or '').strip()
            model = str(body_destination.get('model') or '').strip()
            if provider_name:
                provider = cls._provider(config, provider_name, model or None)
                if not provider and model:
                    provider = cls._provider(config, provider_name)
                    if provider and provider.get('kind') != 'ollama_cloud':
                        raise ValueError('El modelo indicado no pertenece a la conexión elegida')
                if not provider:
                    raise ValueError('El proveedor de destino no existe en la configuración')
                primary = {'provider_name': provider['name'], 'model': model or str(provider.get('model') or ''),
                           'allow_sensitive': False}
        if primary is None and intelligence_profile is not None:
            try:
                effective = intelligence_profile.public(config).get('effective_primary') or {}
            except Exception:
                effective = {}
            if effective.get('provider_name'):
                provider = (cls._provider(config, effective['provider_name'], effective.get('model'))
                            or cls._provider(config, effective['provider_name']))
                if provider:
                    if (provider.get('kind') != 'ollama_cloud'
                            and effective.get('model')
                            and str(effective['model']) != str(provider.get('model') or '')):
                        provider = None
                if provider:
                    primary = {'provider_name': provider['name'],
                               'model': effective.get('model') or str(provider.get('model') or ''),
                               'allow_sensitive': False}
        if primary is None:
            for provider in config.get('providers', []):
                if isinstance(provider, dict) and provider.get('enabled') is True and provider.get('candidate_only') is not True:
                    primary = {'provider_name': provider['name'], 'model': str(provider.get('model') or ''),
                               'allow_sensitive': False}
                    break
        if primary is None:
            return None, []
        provider = cls._provider(config, primary['provider_name'], primary['model']) or cls._provider(config, primary['provider_name'])
        destinations: list[dict[str, str]] = []
        if provider is not None:
            from backend.inference.router import source_context_reason
            if source_context_reason(provider) != 'eligible':
                raise ValueError(
                    'La conexión elegida no está autorizada para Live Context: en Avanzado, configura su ruta como directa, '
                    'protocolo compatible y activa «Permitir contenido sensible».')
            destinations.append({'provider_name': provider['name'], 'model': primary['model']})
            if provider.get('kind') == 'ollama_cloud' and intelligence_profile is not None:
                try:
                    candidates = intelligence_profile.candidates(
                        config, task='chat', sensitive=True, provider_name=provider['name'], model=primary['model'])
                except Exception:
                    candidates = []
                by_name = {p.get('name'): p for p in config.get('providers', []) if isinstance(p, dict)}
                for item in candidates:
                    target = by_name.get(item.get('provider_name'))
                    if not target or source_context_reason(target) != 'eligible':
                        continue
                    normalized = {'provider_name': item['provider_name'], 'model': item['model']}
                    if normalized not in destinations:
                        destinations.append(normalized)
                    if len(destinations) >= 16:
                        break
            else:
                for extra in (provider.get('fallback_models') or []):
                    normalized = {'provider_name': provider['name'], 'model': str(extra)}
                    if normalized not in destinations:
                        destinations.append(normalized)
        return primary, destinations[:16]

    @staticmethod
    def _intelligence_flags_enabled(runtime: Any) -> None:
        flags = getattr(runtime, 'flags', None) if runtime is not None else None
        if flags is None:
            return
        for flag in ('omnis_core_v1', 'omnis_sentinel_v1', 'omnis_active_v1'):
            try:
                if not flags.is_enabled(flag):
                    flags.set_flag(flag, True, reason='unified_permission_authorization')
            except Exception:
                pass

    @staticmethod
    def _target_payload(resolved: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(resolved, dict):
            return None
        window = resolved.get('window') or {}
        if not window:
            return None
        return {k: window.get(k) for k in (
            'window_id', 'hwnd', 'pid', 'title', 'class_name', 'foreground', 'process_name',
            'executable', 'process_started', 'app_key')}

    def _begin_authorities(self, conversation_id: str, *, mode: str, scope: dict[str, Any],
                           destination: dict[str, Any] | None, authorized_destinations: list[dict[str, str]],
                           ttl_seconds: float, computer_use: Any, sentinel: Any, connect_id: str | None,
                           query_text: str = '') -> dict[str, Any]:
        """Create or recreate the subordinate authorities from one accepted scope."""
        grants: dict[str, Any] = {'computer_use': None, 'sentinel': None}
        needs_target = False
        target: dict[str, Any] | None = None
        sentinel_error = None
        candidates: list[dict[str, Any]] = []
        resolved: dict[str, Any] | None = None
        scope_request = scope.get('scope') or 'desktop'
        all_apps = bool(scope.get('all_apps', True))
        applications = scope.get('applications') or []
        excluded_apps = scope.get('excluded_apps') or []
        allowed_for_cu = None if all_apps else applications
        if mode != 'conversation' and scope.get('auto_window', True):
            resolved = auto_window.resolve_window(
                query_text or '', conversation_id=conversation_id,
                allowed_apps=None if all_apps else applications, excluded_apps=excluded_apps,
                last=auto_window.last_target(conversation_id))
            if resolved.get('status') == 'FOUND':
                target = self._target_payload(resolved)
            elif resolved.get('status') == 'AMBIGUOUS':
                needs_target = True
                candidates = resolved.get('candidates') or []
        elif mode != 'conversation':
            stored = scope.get('target')
            if isinstance(stored, dict) and isinstance(stored.get('window_id'), int) and isinstance(stored.get('pid'), int):
                live = auto_window.current_identity(int(stored['window_id']), int(stored['pid']))
                if live:
                    target = self._target_payload({'window': live})
        if mode != 'conversation' and scope.get('computer_use') and computer_use is not None and connect_id:
            try:
                if scope_request == 'window':
                    if target is None:
                        needs_target = True
                    else:
                        grants['computer_use'] = computer_use.begin(
                            connect_id, int(target['window_id']), int(target['pid']), scope='window',
                            image_authorized=True, allow_input=bool(scope.get('input')),
                            allowed_applications=allowed_for_cu, excluded_applications=excluded_apps,
                            ttl_seconds=ttl_seconds)
                else:
                    grants['computer_use'] = computer_use.begin(
                        connect_id, None, None, scope='desktop',
                        image_authorized=True, allow_input=bool(scope.get('input')),
                        allowed_applications=allowed_for_cu, excluded_applications=excluded_apps,
                        ttl_seconds=ttl_seconds)
            except ValueError as exc:
                raise ValueError('Computer Use rechazó el alcance: ' + str(exc)[:180]) from None
        if mode != 'conversation' and scope.get('live_context'):
            if sentinel is None:
                sentinel_error = 'Live Context no está disponible en esta instalación.'
            elif target is not None:
                try:
                    send_enabled = bool(destination and authorized_destinations)
                    grant_body = {
                        'conversation_id': conversation_id,
                        'window_id': int(target['window_id']), 'pid': int(target['pid']),
                        'mode': 'ON_DEMAND', 'observe': True,
                        'retain': bool(send_enabled), 'send_to_provider': send_enabled,
                        'send_mission_context': bool(send_enabled and mode == 'autonomous'),
                        'ttl_seconds': max(5.0, float(ttl_seconds)), 'global_session': True,
                        'auto_window': True,
                    }
                    if send_enabled:
                        grant_body['destination'] = {'provider_name': destination['provider_name'],
                                                     'model': destination['model']}
                        grant_body['authorized_destinations'] = authorized_destinations[:16]
                    grants['sentinel'] = sentinel.begin(grant_body)
                except ValueError as exc:
                    sentinel_error = str(exc)[:220]
            else:
                sentinel_error = ('Hay varias ventanas equivalentes; elige una o indica la aplicación.'
                                  if needs_target else 'No hay una aplicación externa abierta para observar todavía.')
        return {'grants': grants, 'target': target, 'needs_target': needs_target,
                'candidates': candidates, 'sentinel_error': sentinel_error, 'resolved': resolved}

    def authorize(self, conversation_id: str, body: dict[str, Any], *, computer_use: Any = None,
                  sentinel: Any = None, connect_id: str | None = None, config: dict | None = None,
                  intelligence_profile: Any = None, runtime: Any = None, query_text: str = '') -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError('Solicitud de permiso inválida')
        allowed = {'mode', 'scope', 'duration_minutes', 'destination', 'applications', 'resources',
                   'observe', 'input', 'live_context', 'computer_use', 'auto_window', 'all_apps',
                   'excluded_apps', 'query_text'}
        if set(body) - allowed or body.get('mode') not in MODE_RULES:
            raise ValueError('Modo de asistencia inválido')
        mode = body['mode']
        rules = MODE_RULES[mode]
        duration = body.get('duration_minutes', 120)
        if type(duration) not in (int, float) or not 5 <= duration <= MAX_DURATION_MINUTES:
            raise ValueError(f'La duración debe estar entre 5 y {MAX_DURATION_MINUTES} minutos')
        scope_request = body.get('scope') or ('conversation' if mode == 'conversation' else 'auto')
        if scope_request == 'auto':
            scope_request = 'desktop'
        if scope_request not in SCOPES:
            raise ValueError('Alcance de asistencia inválido')
        if mode == 'conversation' and scope_request != 'conversation':
            raise ValueError('Conversación no concede control del escritorio')
        applications = _clean_text_list(body.get('applications'))
        excluded_apps = _clean_text_list(body.get('excluded_apps'))
        resources = _clean_text_list(body.get('resources'))
        all_apps = body.get('all_apps', not applications) is True
        if all_apps:
            applications = []
        if mode != 'conversation' and not all_apps and not applications:
            raise ValueError('Indica al menos una aplicación o elige todas las aplicaciones habituales.')
        for key in ('observe', 'input', 'live_context', 'computer_use', 'auto_window', 'all_apps'):
            if key in body and type(body[key]) is not bool:
                raise ValueError(f'{key} debe ser booleano')
        live_context_enabled = bool(rules['live_context'] and body.get('live_context', rules['live_context']))
        computer_enabled = bool(rules['computer_use'] and body.get('computer_use', rules['computer_use']))
        auto_window_enabled = bool(body.get('auto_window', True))
        if mode == 'conversation':
            live_context_enabled = computer_enabled = False
        try:
            destination, authorized_destinations = self._resolve_destination(
                body.get('destination'), config, intelligence_profile) if mode != 'conversation' else (None, [])
        except ValueError:
            if live_context_enabled and body.get('destination'):
                raise
            destination, authorized_destinations = None, []
        if live_context_enabled and destination is None and not body.get('destination'):
            # Live Context can still observe locally; sending needs an eligible destination.
            destination = None
        scope = {
            'scope': scope_request, 'applications': applications, 'excluded_apps': excluded_apps,
            'resources': resources, 'all_apps': all_apps,
            'observe': bool(rules['observe'] and body.get('observe', rules['observe'])),
            'input': bool(rules['input'] and body.get('input', rules['input'])),
            'tools': bool(rules['tools']), 'delegate': bool(rules['delegate']),
            'background': bool(rules['background']),
            'live_context': live_context_enabled, 'computer_use': computer_enabled,
            'auto_window': auto_window_enabled,
            'paused': False,
            'send_to_model': bool(destination and authorized_destinations),
        }
        previous = self._row(conversation_id)
        pending = previous.get('pending_intent') if previous else None
        # Revoke previous authorities before creating a new scope.
        self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
        if runtime is not None and mode != 'conversation':
            self._intelligence_flags_enabled(runtime)
        now = time.time()
        ttl_seconds = float(duration) * 60
        materialized = self._begin_authorities(
            conversation_id, mode=mode, scope=scope, destination=destination,
            authorized_destinations=authorized_destinations, ttl_seconds=ttl_seconds,
            computer_use=computer_use, sentinel=sentinel, connect_id=connect_id,
            query_text=query_text or str(body.get('query_text') or ''))
        grants = materialized['grants']
        stored_scope = {**scope, 'target': materialized['target'],
                        'target_candidates': materialized['candidates'][:6],
                        'needs_target': materialized['needs_target'],
                        'sentinel_error': materialized['sentinel_error'],
                        'authorized_destinations': authorized_destinations[:16]}
        self._store(conversation_id, mode=mode, scope=stored_scope, destination=destination or {},
                    pending_intent=pending, granted_at=now, expires_at=now + ttl_seconds)
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id, config=config, intelligence_profile=intelligence_profile)
        status['grants_created'] = grants
        status['needs_target'] = materialized['needs_target']
        return status

    def pause(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
              connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        row = self._row(conversation_id)
        if not self._active(row):
            raise ValueError('No hay una asistencia activa para pausar.')
        # Pause releases both subordinate grants immediately; nothing can act
        # while the accepted assistance is paused.
        self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
        scope = dict(row['scope']); scope['paused'] = True
        self._store(conversation_id, mode=row['mode'], scope=scope, destination=row['destination'],
                    pending_intent=row.get('pending_intent'), granted_at=row['granted_at'],
                    expires_at=row.get('expires_at'))
        return self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                           connect_id=connect_id, config=config)

    def resume(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
               connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        row = self._row(conversation_id)
        if not self._active(row):
            raise ValueError('La asistencia expiró o fue revocada; autoriza de nuevo.')
        scope = dict(row['scope'])
        if not scope.get('paused'):
            return self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                               connect_id=connect_id, config=config)
        now = time.time()
        remaining = (float(row['expires_at']) - now) if row.get('expires_at') else 900.0
        if remaining < 5:
            self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
            raise ValueError('La asistencia expiró; autoriza de nuevo.')
        scope['paused'] = False
        destination = row.get('destination') or {}
        authorized = scope.get('authorized_destinations') or []
        materialized = self._begin_authorities(
            conversation_id, mode=row['mode'], scope=scope,
            destination=destination if destination and authorized else None,
            authorized_destinations=authorized if destination and authorized else [],
            ttl_seconds=remaining, computer_use=computer_use, sentinel=sentinel,
            connect_id=connect_id)
        stored_scope = {**scope, 'target': materialized['target'] or scope.get('target'),
                        'target_candidates': materialized['candidates'][:6],
                        'needs_target': materialized['needs_target'],
                        'sentinel_error': materialized['sentinel_error']}
        self._store(conversation_id, mode=row['mode'], scope=stored_scope, destination=destination,
                    pending_intent=row.get('pending_intent'), granted_at=row['granted_at'],
                    expires_at=row.get('expires_at'))
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id, config=config)
        status['grants_created'] = materialized['grants']
        status['needs_target'] = materialized['needs_target']
        return status

    def ensure_live_context(self, conversation_id: str, *, sentinel: Any = None, config: dict | None = None,
                            intelligence_profile: Any = None, query_text: str = '') -> dict[str, Any]:
        """Auto-window observation for the current turn; switches target when the request changes app."""
        row = self._row(conversation_id)
        if not self._active(row) or row['mode'] == 'conversation':
            return {'status': 'INACTIVE'}
        scope = row.get('scope') or {}
        if not scope.get('live_context') or not scope.get('observe'):
            return {'status': 'DISABLED'}
        if scope.get('paused'):
            return {'status': 'PAUSED'}
        if sentinel is None:
            return {'status': 'UNAVAILABLE'}
        now = time.time()
        remaining = (float(row['expires_at']) - now) if row.get('expires_at') else 900.0
        if remaining <= 2:
            return {'status': 'EXPIRED'}
        allowed_apps = None if scope.get('all_apps', True) else scope.get('applications')
        excluded = scope.get('excluded_apps') or []
        resolved = auto_window.resolve_window(
            query_text or '', conversation_id=conversation_id, allowed_apps=allowed_apps,
            excluded_apps=excluded, last=auto_window.last_target(conversation_id))
        if resolved.get('status') == 'AMBIGUOUS':
            return {'status': 'AMBIGUOUS', 'candidates': resolved.get('candidates') or [],
                    'reason': resolved.get('reason')}
        if resolved.get('status') != 'FOUND':
            return {'status': resolved.get('status') or 'NOT_FOUND', 'reason': resolved.get('reason')}
        target = self._target_payload(resolved)
        destination = row.get('destination') or {}
        authorized = scope.get('authorized_destinations') or []
        send_enabled = bool(destination and authorized)
        current = sentinel.status(conversation_id)
        current_matches = bool(current.get('active') and target and current.get('window_id') == target['window_id']
                               and current.get('pid') == target['pid']
                               and (current.get('expires_in') or 0) > 1
                               and current.get('global_session') is True
                               and bool(current.get('send_to_provider')) == send_enabled)
        if current_matches:
            # Keep the existing valid grant and its evidence between turns.
            return {'status': 'ACTIVE' if send_enabled else 'LOCAL_ONLY', 'grant': current,
                    'target': target, 'reused': True}
        if current.get('active'):
            try:
                sentinel.stop(conversation_id)
            except Exception:
                pass
        try:
            grant = sentinel.begin({
                'conversation_id': conversation_id,
                'window_id': int(target['window_id']), 'pid': int(target['pid']),
                'mode': 'ON_DEMAND', 'observe': True, 'retain': send_enabled,
                'send_to_provider': send_enabled,
                'send_mission_context': bool(send_enabled and row['mode'] == 'autonomous'),
                'ttl_seconds': max(5.0, remaining), 'global_session': True, 'auto_window': True,
                **({'destination': {'provider_name': destination['provider_name'], 'model': destination['model']},
                    'authorized_destinations': authorized[:16]} if send_enabled else {}),
            })
        except ValueError as exc:
            return {'status': 'ERROR', 'reason': str(exc)[:220], 'target': target}
        scope = {**scope, 'target': target, 'needs_target': False, 'sentinel_error': None}
        self._store(conversation_id, mode=row['mode'], scope=scope, destination=destination,
                    pending_intent=row.get('pending_intent'), granted_at=row['granted_at'],
                    expires_at=row.get('expires_at'))
        return {'status': 'ACTIVE' if send_enabled else 'LOCAL_ONLY', 'grant': grant,
                'target': target, 'reused': False}

    def allows(self, conversation_id: str, capability: str) -> bool:
        row = self._row(conversation_id)
        if not self._active(row):
            return False
        scope = row.get('scope') or {}
        if scope.get('paused'):
            return False
        rules = MODE_RULES[row['mode']]
        if capability == 'live_context':
            return bool(rules['live_context'] and scope.get('live_context', True))
        if capability == 'computer_use':
            return bool(rules['computer_use'] and scope.get('computer_use', True))
        if capability in ('observe', 'input', 'tools', 'delegate', 'background'):
            return bool(rules[capability] and scope.get(capability, rules[capability]))
        return bool(rules.get(capability, False))

    def authorize_command(self, conversation_id: str, command_id: str, inputs: dict[str, Any],
                          risk: str | None = None, target_identity: dict[str, Any] | None = None) -> tuple[bool, str]:
        """Structured scope check for a deterministic command; never substring over arbitrary JSON."""
        row = self._row(conversation_id)
        if not self._active(row):
            return False, 'No hay un modo de asistencia activo para esta conversación.'
        mode = row['mode']
        scope = row.get('scope') or {}
        if scope.get('paused'):
            return False, 'La asistencia está en pausa.'
        if mode == 'conversation':
            if risk == 'read':
                return True, 'covered_read_only'
            return False, 'El modo Conversación no concede control del escritorio ni de aplicaciones.'
        if not scope.get('input', True):
            return False, 'El alcance aceptado es solo de observación; no autoriza entrada física.'
        if scope.get('scope') == 'window':
            return False, 'El alcance de ventana requiere seleccionar la ventana exacta en Computer Use.'
        allowed = scope.get('applications') or []
        excluded = scope.get('excluded_apps') or []
        all_apps = bool(scope.get('all_apps', not allowed))
        if all_apps and not excluded:
            return True, 'covered'
        identity = target_identity
        if not isinstance(identity, dict):
            window_id = (inputs or {}).get('window_id')
            pid = (inputs or {}).get('pid')
            if isinstance(window_id, str):
                try:
                    window_id = int(window_id, 16)
                except ValueError:
                    window_id = None
            if isinstance(window_id, int) and isinstance(pid, int):
                identity = auto_window.current_identity(window_id, pid)
            else:
                app_ref = (inputs or {}).get('app_id') or (inputs or {}).get('application') or (inputs or {}).get('path')
                if isinstance(app_ref, str) and app_ref.strip():
                    import ntpath
                    base = ntpath.basename(app_ref).casefold()
                    identity = {'process_name': base, 'executable': app_ref, 'app_key': '', 'title': ''}
        if not isinstance(identity, dict) or not (identity.get('process_name') or identity.get('executable') or identity.get('window_id')):
            return False, 'No se pudo verificar la identidad estructurada de la aplicación objetivo.'
        if any(auto_window._rule_matches(identity, rule) for rule in excluded):
            return False, 'La aplicación objetivo está en la lista de exclusiones.'
        if allowed and not any(auto_window._rule_matches(identity, rule) for rule in allowed):
            return False, 'La aplicación objetivo está fuera del alcance autorizado.'
        return True, 'covered'

    def tool_command_mode(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
                          connect_id: str | None = None, default: str = 'ask') -> str:
        """Effective CommandService mode for model tool calls under the current accepted scope.

        Active Asistente/Autónomo scope covers routine tools; sensitive commands
        still require explicit confirmation inside CommandService. Without an
        active scope the conversation's own mode remains authoritative.
        """
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id)
        if (status.get('active') is True and status.get('mode') in ('assistant', 'autonomous')
                and not status.get('paused')):
            scope = status.get('scope') if isinstance(status.get('scope'), dict) else {}
            if scope.get('tools', True) is not False:
                return 'auto_safe'
        return default

    def status(self, conversation_id: str, *, computer_use: Any = None, sentinel: Any = None,
               connect_id: str | None = None, config: dict | None = None,
               intelligence_profile: Any = None) -> dict[str, Any]:
        row = self._row(conversation_id)
        now = time.time()
        expired = bool(row and row.get('expires_at') is not None and float(row['expires_at']) <= now)
        if expired and row and row.get('mode') in ('assistant', 'autonomous'):
            self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
            self._store(conversation_id, mode='conversation',
                        scope={'mode': 'conversation', 'scope': 'conversation', 'paused': False},
                        destination={}, pending_intent=None, granted_at=now, expires_at=None)
            row = self._row(conversation_id)
        active = self._active(row)
        mode = row['mode'] if active else 'conversation'
        rules = MODE_RULES.get(mode, MODE_RULES['conversation'])
        scope = (row.get('scope') or {}) if active else {'scope': 'conversation', 'paused': False}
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
        # If a subordinate authority was revoked/expired independently, reflect it and do not keep stale access.
        effective_expires = None
        if active:
            candidates = [x for x in (row.get('expires_at'),
                                      (now + computer_status.get('expires_in')) if computer_status.get('active') else None,
                                      (now + sentinel_status.get('expires_in')) if sentinel_status.get('active') else None)
                          if isinstance(x, (int, float))]
            if candidates:
                effective_expires = min(candidates)
                if effective_expires <= now:
                    self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
                    self._store(conversation_id, mode='conversation',
                                scope={'mode': 'conversation', 'scope': 'conversation', 'paused': False},
                                destination={}, pending_intent=None, granted_at=now, expires_at=None)
                    active = False
                    mode = 'conversation'
                    rules = MODE_RULES['conversation']
                    scope = {'scope': 'conversation', 'paused': False}
                    effective_expires = None
        capabilities = []
        if mode == 'conversation':
            capabilities = ['conversación', 'generación de contenido']
        else:
            capabilities = ['observar aplicaciones', 'controlar ventanas', 'usar herramientas compatibles']
            if scope.get('live_context', True):
                capabilities.append('Live Context con Auto Window')
            if scope.get('computer_use', True) and scope.get('input'):
                capabilities += ['mover mouse y teclado dentro del alcance']
            if mode == 'autonomous':
                capabilities += ['Acts', 'Spaces', 'delegación', 'rutinas y trabajo en segundo plano']
            if scope.get('send_to_model'):
                capabilities += ['enviar observaciones al proveedor autorizado']
        destination = (row.get('destination') if active else {}) or {}
        target = (scope.get('target') if active else None)
        sentinel_target = None
        if sentinel_status.get('active'):
            sentinel_target = {'window_id': sentinel_status.get('window_id'), 'pid': sentinel_status.get('pid'),
                               'title': sentinel_status.get('title'), 'application': sentinel_status.get('application'),
                               'window_class': sentinel_status.get('window_class')}
            if sentinel_target.get('window_id'):
                target = {**(target or {}), **{k: v for k, v in sentinel_target.items() if v}}
        return {
            'conversation_id': conversation_id,
            'mode': mode,
            'mode_label': MODE_LABELS.get(mode, mode),
            'active': active,
            'expired': expired,
            'paused': bool(active and scope.get('paused')),
            'scope': scope,
            'destination': destination,
            'target': target,
            'target_candidates': scope.get('target_candidates') or [],
            'needs_target': bool(active and scope.get('needs_target')),
            'sentinel_error': scope.get('sentinel_error') if active else None,
            'pending_intent': row.get('pending_intent') if row else None,
            'granted_at': row.get('granted_at') if active else None,
            'expires_at': effective_expires or (row.get('expires_at') if active else None),
            'expires_in': max(0, int(effective_expires - now)) if active and effective_expires else (
                max(0, int(float(row['expires_at']) - now)) if active and row and row.get('expires_at') else None),
            'capabilities': capabilities,
            'rules': rules,
            'computer_use': computer_status,
            'sentinel': sentinel_status,
            'auto_window': {
                'mode': 'AUTO_WINDOW',
                'target': target,
                'application': (target or {}).get('application') or (target or {}).get('process_name'),
                'title': (target or {}).get('title'),
            },
            'live_context': {
                'enabled': bool(active and scope.get('live_context')),
                'paused': bool(active and scope.get('paused')),
                'active': bool(sentinel_status.get('active')),
                'send_to_model': bool(active and scope.get('send_to_model')),
                'mode': 'AUTO_WINDOW',
                'state': sentinel_status.get('state') if sentinel_status.get('active') else ('PAUSED' if active and scope.get('paused') else 'OFF'),
                'target': target,
                'application': (target or {}).get('application') or (target or {}).get('process_name'),
                'title': (target or {}).get('title'),
                'auto_window': True,
                'grant_id': sentinel_status.get('grant_id'),
                'observation_count': sentinel_status.get('observation_count', 0),
                'change_count': sentinel_status.get('change_count', 0),
                'evidence': sentinel_status.get('evidence'),
                'error': scope.get('sentinel_error') if active else None,
            },
            'stop_available': bool(active or computer_status.get('active') or sentinel_status.get('active')),
            'modes': [{'id': key, 'label': MODE_LABELS[key], 'rules': MODE_RULES[key]} for key in MODE_RULES],
        }
