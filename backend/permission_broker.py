"""Unified permission experience over Guardian, Computer Use and Sentinel.

One informed acceptance coordinates the existing authorities: Live Context
(adaptive perception with AUTO WINDOW), Computer Use, tools, Magic Pen,
REFLEX, OMNIS, Acts and Spaces when the accepted scope includes them. It
never creates a parallel security system, never lets a model grant itself
permissions and synchronizes expiry, revocation and effective state.
"""
from __future__ import annotations

import json
import uuid
import sqlite3
import threading
import time
from typing import Any

from backend.workspaces import auto_window
from backend import authorization as authz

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
MAX_DURATION_MINUTES = authz.MAX_GRANT_MINUTES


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
        # Shared across threads behind self._lock: no thread-local statement cache reuse.
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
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
            self.policy_store = authz.AuthorizationPolicyStore(self._db, self._lock)
            self.policy_store.ensure_schema()
            self._migrate_levels_locked()
            # A shared, durable epoch fences queued work after policy changes or stop.
            self._db.execute("""CREATE TABLE IF NOT EXISTS axx_permission_generation (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), value INTEGER NOT NULL)""")
            self._db.execute('INSERT OR IGNORE INTO axx_permission_generation VALUES(1, 1)')
            for table in ('axx_permission_modes', 'axx_authorization_policies', 'axx_authorization_grants'):
                for event in ('INSERT', 'DELETE', 'UPDATE'):
                    condition = ''
                    if event == 'UPDATE' and table == 'axx_permission_modes':
                        condition = """WHEN NEW.mode IS NOT OLD.mode OR NEW.scope_json IS NOT OLD.scope_json
                            OR NEW.destination_json IS NOT OLD.destination_json
                            OR NEW.expires_at IS NOT OLD.expires_at OR NEW.granted_at IS NOT OLD.granted_at"""
                    if event == 'UPDATE' and table == 'axx_authorization_grants':
                        condition = 'WHEN NEW.used_count = OLD.used_count'
                    self._db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_fence_{event}
                        AFTER {event} ON {table} {condition}
                        BEGIN UPDATE axx_permission_generation SET value=value+1 WHERE singleton=1; END""")

    def _migrate_levels_locked(self) -> None:
        # Preserve legacy mode flags and effective authority while adding the
        # P0-P6 level used by the redesigned authorization center.
        with self._lock, self._db:
            rows = self._db.execute('SELECT conversation_id, mode, scope_json FROM axx_permission_modes').fetchall()
            for row in rows:
                try:
                    scope = json.loads(row['scope_json'] or '{}')
                except ValueError:
                    continue
                if not isinstance(scope, dict) or scope.get('level') in authz.LEVEL_META:
                    continue
                level = authz.level_for_mode(row['mode'], scope)
                scope['level'] = level
                scope['level_label'] = authz.LEVEL_META[level]['label']
                self._db.execute('UPDATE axx_permission_modes SET scope_json=? WHERE conversation_id=?',
                                 (json.dumps(scope, ensure_ascii=False), row['conversation_id']))

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def _row(self, conversation_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._read_mode(self._db, conversation_id)

    @staticmethod
    def _read_mode(db: sqlite3.Connection, conversation_id: str) -> dict[str, Any] | None:
        row = db.execute('SELECT * FROM axx_permission_modes WHERE conversation_id=?',
                         (conversation_id,)).fetchone()
        if not row:
            return None
        try:
            scope = json.loads(row['scope_json'])
            destination = json.loads(row['destination_json'])
            pending = json.loads(row['pending_intent_json']) if row['pending_intent_json'] else None
            if (not isinstance(scope, dict) or not isinstance(destination, dict)
                    or ('level' in scope and scope['level'] not in authz.LEVEL_IDS)
                    or (scope.get('target') is not None and not isinstance(scope['target'], dict))
                    or any(key in scope and type(scope[key]) is not bool for key in
                           ('all_apps', 'observe', 'input', 'tools', 'paused', 'live_context', 'computer_use'))):
                raise ValueError('Invalid permission record')
            if 'dimensions' in scope:
                scope['dimensions'] = authz.clean_scope(scope['dimensions'])
        except (TypeError, ValueError):
            # Existing corrupt rows must not look like absent legacy modes to chat tools.
            return {'conversation_id': conversation_id, 'mode': 'conversation',
                    'scope': {'level': 'P0', 'scope': 'conversation'}, 'destination': {},
                    'pending_intent': None, 'granted_at': row['granted_at'],
                    'expires_at': None, 'updated_at': row['updated_at']}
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
        if not row or row.get('mode') not in ('assistant', 'autonomous'):
            return False
        scope = row.get('scope') if isinstance(row.get('scope'), dict) else {}
        if scope.get('persistent_profile_id'):
            # Only owner-accepted profiles with duration=until_revoked persist;
            # the profile status is verified on every read in status()/_decide().
            return row.get('expires_at') is None and float(row.get('granted_at') or 0) <= time.time()
        return bool(type(row.get('expires_at')) in (int, float)
                    and row['granted_at'] <= time.time() < row['expires_at']
                    <= row['granted_at'] + MAX_DURATION_MINUTES * 60 + 0.001)

    def _profile_active(self, profile_id: Any, *, revision: Any = None, level: Any = None) -> bool:
        if not isinstance(profile_id, str) or not profile_id:
            return True
        with self._lock:
            try:
                profile = self.policy_store.get_profile(profile_id)
            except authz.AuthorizationError:
                return False
        return bool(profile and profile['status'] == 'ACTIVE'
                    and type(revision) is int and revision == profile['revision']
                    and level == profile['preset'] and time.time() < self._profile_deadline(profile))

    @staticmethod
    def _profile_deadline(profile: dict[str, Any]) -> float:
        minutes = ((profile.get('scope') or {}).get('duration') or {}).get('minutes')
        if minutes is None:
            return float('inf')
        accepted_at = profile.get('accepted_at')
        if type(accepted_at) not in (int, float):
            return 0.0
        return float(accepted_at) + float(minutes) * 60.0

    def _subordinate_constraints(self, scope: dict[str, Any], ttl: float) -> tuple[bool, bool, float]:
        """Only delegate restrictions that window-bound authorities can enforce.

        Dynamic budgets, schedules and actor/resource selectors remain subject
        to per-operation admission. They cannot become a broad desktop grant.
        """
        scopes = [self._engine_scope({**scope, 'dimensions': {}}), scope.get('dimensions') or {}]
        profile_id = scope.get('profile_id')
        if profile_id:
            if not self._profile_active(profile_id, revision=scope.get('profile_revision'), level=scope.get('level')):
                return False, True, 0.0
            profile = self.policy_store.get_profile(profile_id)
            scopes.append(profile.get('scope') or {})
            ttl = min(ttl, self._profile_deadline(profile) - time.time())
        bind_window = False
        # A desktop grant cannot enforce an observation denial tied to an app.
        # Bind one evaluated window when such a policy exists.
        bind_window = any(rule.get('effect') in ('*', 'observe')
                          and rule.get('category') in ('DENY', 'ASK_EACH', 'ASK_ONCE')
                          for rule in self.policy_store.list_policies())
        enforceable = {'app', 'process', 'window', 'all_apps', 'exclusions', 'duration'}
        for item in scopes:
            if any(value and key not in enforceable for key, value in item.items()):
                return False, True, ttl
            if (item.get('duration') or {}).get('max_actions'):
                return False, True, ttl
            bind_window = bind_window or any(item.get(key) for key in ('app', 'process', 'window'))
            for exclusion in item.get('exclusions') or []:
                if isinstance(exclusion, dict) and set(exclusion) != {'value'}:
                    if set(exclusion) - {'app', 'process', 'window'}:
                        return False, True, ttl
                    bind_window = bind_window or bool(exclusion.get('window'))
        return ttl >= 5.0, bool(bind_window), ttl

    def _observation_allowed(self, scope: dict[str, Any], target: dict[str, Any]) -> bool:
        request = self._command_request('axx.desktop.window.focus', {}, 'read', target)
        request['effect'] = 'observe'
        scopes = [self._engine_scope({**scope, 'dimensions': {}}), scope.get('dimensions') or {}]
        policies = self.policy_store.list_policies()
        if scope.get('profile_id'):
            profile = self.policy_store.get_profile(scope['profile_id'])
            if not profile or not self._profile_active(profile['profile_id'], revision=scope.get('profile_revision'),
                                                       level=scope.get('level')):
                return False
            scopes.append(profile.get('scope') or {})
            policies.extend({**rule, 'created_at': profile['accepted_at'], 'enabled': True}
                            for rule in profile.get('rules') or [])
        if not all(authz.scope_matches(item, request)[0] and authz._limits_known(item, request) for item in scopes):
            return False
        return authz.evaluate_request(scope.get('level', 'P0'), request, policies=policies)['decision'] == 'ALLOW'

    def set_pending(self, conversation_id: str, intent: dict[str, Any] | None) -> None:
        # A pending-intent update must never restore a snapshot taken before revocation.
        now = time.time()
        with self._lock, self._db:
            self._db.execute("""INSERT INTO axx_permission_modes
                (conversation_id, mode, scope_json, destination_json, pending_intent_json, granted_at, updated_at)
                VALUES (?, 'conversation', '{"mode":"conversation"}', '{}', ?, ?, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                pending_intent_json=excluded.pending_intent_json, updated_at=excluded.updated_at""",
                (conversation_id, json.dumps(intent, ensure_ascii=False) if intent is not None else None, now, now))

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
        with self._lock, self._db:
            self._db.execute('UPDATE axx_authorization_grants SET revoked_at=? WHERE conversation_id=? AND revoked_at IS NULL',
                             (time.time(), conversation_id))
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
        representable, bind_window, ttl_seconds = self._subordinate_constraints(scope, ttl_seconds)
        if not representable:
            return {'grants': grants, 'target': None, 'needs_target': False, 'candidates': [],
                    'sentinel_error': 'El alcance requiere validación por operación; no admite una concesión de captura continua.',
                    'resolved': None}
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
        if target is not None and not self._observation_allowed(scope, target):
            return {'grants': grants, 'target': None, 'needs_target': True, 'candidates': [],
                    'sentinel_error': 'La ventana no está cubierta por la política de observación.',
                    'resolved': resolved}
        if mode != 'conversation' and scope.get('observe') and scope.get('computer_use') and computer_use is not None and connect_id:
            try:
                if scope_request == 'window' or bind_window:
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
        if mode != 'conversation' and scope.get('observe') and scope.get('live_context'):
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
                   'excluded_apps', 'query_text', 'level', 'dimensions', 'profile_id', 'persistent'}
        if set(body) - allowed:
            raise ValueError('Solicitud de autorización contiene campos no admitidos')
        if body.get('level') is not None:
            level = authz.normalize_level(body['level'])
            mode = authz.LEVEL_META[level]['legacy_mode']
            rules = {**MODE_RULES[mode], **authz.LEVEL_CAPABILITIES[level]}
        elif body.get('mode') in MODE_RULES:
            mode = body['mode']
            level = authz.MODES_TO_LEVEL.get(mode, 'P0')
            rules = dict(MODE_RULES[mode])
        else:
            raise ValueError('Modo de asistencia inválido')
        dimensions = authz.clean_scope(body.get('dimensions') or {})
        profile_id = body.get('profile_id')
        persistent = body.get('persistent') is True
        if profile_id is not None:
            if not isinstance(profile_id, str) or not profile_id.strip():
                raise ValueError('profile_id inválido.')
            profile = self.policy_store.get_profile(profile_id)
            if profile is None or profile['status'] != 'ACTIVE':
                raise authz.AuthorizationError('El perfil del propietario no está activo; requiere aceptación explícita.')
            if level != profile['preset'] or time.time() >= self._profile_deadline(profile):
                raise authz.AuthorizationError('El nivel o la duración no coincide con el perfil aceptado.')
            if persistent and (profile.get('limits') or {}).get('duration') != 'until_revoked':
                raise ValueError('El perfil no declara duración hasta revocación.')
        elif persistent:
            raise ValueError('La duración hasta revocación requiere un perfil del propietario.')
        if persistent and level == 'P0':
            raise ValueError('P0 no admite delegación persistente.')
        duration = body.get('duration_minutes', 120)
        if persistent:
            if duration is not None and (type(duration) not in (int, float) or not 0 <= duration <= MAX_DURATION_MINUTES):
                raise ValueError(f'La duración debe estar entre 5 y {MAX_DURATION_MINUTES} minutos')
            duration = MAX_DURATION_MINUTES
        elif type(duration) not in (int, float) or not 5 <= duration <= MAX_DURATION_MINUTES:
            raise ValueError(f'La duración debe estar entre 5 y {MAX_DURATION_MINUTES} minutos')
        scope_request = body.get('scope') or ('conversation' if level == 'P0' else 'auto')
        if scope_request == 'auto':
            scope_request = 'desktop'
        if scope_request not in SCOPES:
            raise ValueError('Alcance de asistencia inválido')
        if level == 'P0' and scope_request != 'conversation':
            raise ValueError('Conversación no concede control del escritorio')
        applications = _clean_text_list(body.get('applications'))
        excluded_apps = _clean_text_list(body.get('excluded_apps'))
        resources = _clean_text_list(body.get('resources'))
        all_apps = body.get('all_apps', not applications) is True
        if all_apps:
            applications = []
        if level != 'P0' and not all_apps and not applications:
            raise ValueError('Indica al menos una aplicación o elige todas las aplicaciones habituales.')
        for key in ('observe', 'input', 'live_context', 'computer_use', 'auto_window', 'all_apps'):
            if key in body and type(body[key]) is not bool:
                raise ValueError(f'{key} debe ser booleano')
        live_context_enabled = bool(rules['live_context'] and body.get('live_context', rules['live_context']))
        computer_enabled = bool(rules['computer_use'] and body.get('computer_use', rules['computer_use']))
        auto_window_enabled = bool(body.get('auto_window', True))
        if level == 'P0':
            live_context_enabled = computer_enabled = False
        if level == 'P1':
            computer_enabled = False
            live_context_enabled = bool(body.get('live_context', True))
        if level == 'P2':
            computer_enabled = False
        if body.get('observe') is False:
            computer_enabled = live_context_enabled = auto_window_enabled = False
        try:
            destination, authorized_destinations = self._resolve_destination(
                body.get('destination'), config, intelligence_profile) if level != 'P0' else (None, [])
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
            'level': level, 'level_label': authz.LEVEL_META[level]['label'],
            'anticipation': bool(rules.get('anticipation', False)),
            'learning': bool(rules.get('learning', False)),
            'dimensions': dimensions,
        }
        if persistent:
            scope['persistent_profile_id'] = profile_id
        else:
            scope['duration_minutes'] = float(duration)
        if profile_id is not None:
            scope.update(profile_id=profile_id, profile_revision=profile['revision'])
        previous = self._row(conversation_id)
        pending = previous.get('pending_intent') if previous else None
        # Revoke previous authorities before creating a new scope.
        self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
        if runtime is not None and level != 'P0' and scope['observe']:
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
                    pending_intent=pending, granted_at=now,
                    expires_at=None if persistent else now + ttl_seconds)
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
        if not self._profile_active(scope.get('profile_id'), revision=scope.get('profile_revision'),
                                    level=scope.get('level')):
            raise ValueError('El perfil del propietario no está activo; vuelve a aceptarlo.')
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
        if not self._profile_active(scope.get('profile_id'), revision=scope.get('profile_revision'),
                                    level=scope.get('level')):
            return {'status': 'INACTIVE'}
        if not scope.get('live_context') or not scope.get('observe'):
            return {'status': 'DISABLED'}
        if scope.get('paused'):
            return {'status': 'PAUSED'}
        if sentinel is None:
            return {'status': 'UNAVAILABLE'}
        now = time.time()
        remaining = (float(row['expires_at']) - now) if row.get('expires_at') else 900.0
        representable, _, remaining = self._subordinate_constraints(scope, remaining)
        if not representable:
            sentinel.stop(conversation_id)
            return {'status': 'DENIED', 'reason': 'El alcance requiere validación por operación.'}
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
        if target is None or not self._observation_allowed(scope, target):
            sentinel.stop(conversation_id)
            return {'status': 'DENIED', 'reason': 'La ventana no está cubierta por la política de observación.'}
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
        if not self._profile_active(scope.get('profile_id'), revision=scope.get('profile_revision'),
                                    level=scope.get('level')):
            return False
        level = authz.level_for_mode(row['mode'], scope)
        level_rules = authz.LEVEL_CAPABILITIES.get(level, {})
        rules = MODE_RULES[row['mode']]
        if capability == 'live_context':
            return bool(level_rules.get('live_context', rules['live_context']) and scope.get('live_context', True))
        if capability == 'computer_use':
            return bool(level_rules.get('computer_use', rules['computer_use']) and scope.get('computer_use', True))
        if capability in ('observe', 'input', 'tools', 'delegate', 'background'):
            base = bool(level_rules.get(capability, rules[capability]))
            return bool(base and scope.get(capability, base))
        return bool(level_rules.get(capability, rules.get(capability, False)))

    @staticmethod
    def _command_request(command_id, inputs, risk, target_identity):
        """Resolve application identity outside the executor's SQLite critical section."""
        launches = ('axx.desktop.open_app', 'axx.desktop.installed_app', 'axx.app.open')
        if command_id in launches or command_id in ('axx.desktop.open_url', 'axx.desktop.search', 'axx.app.browse', 'axx.app.youtube'):
            effect = 'navigate'
        elif command_id in ('axx.desktop.input', 'axx.desktop.pointer.move', 'axx.desktop.window.focus'):
            effect = 'input'
        elif command_id.startswith(('axx.desktop.powershell', 'axx.shell.')):
            effect = 'system'
        elif risk in authz.IRREVERSIBLE_EFFECTS or risk == 'external_communication':
            effect = risk
        elif risk in ('read', 'local_file_read', 'local_content_read'):
            effect = 'read'
        else:
            effect = 'local_state'
        target = dict(target_identity or {})
        window_id, pid = inputs.get('window_id'), inputs.get('pid')
        if isinstance(window_id, str):
            try:
                window_id = int(window_id, 16)
            except ValueError:
                window_id = None
        if type(window_id) is int and type(pid) is int:
            if not target:
                target = auto_window.current_identity(window_id, pid) or {}
            if target.get('window_id') != window_id or target.get('pid') != pid:
                raise PermissionError('La ventana autorizada ya no coincide con el comando.')
        app = inputs.get('app_id') or inputs.get('application') or inputs.get('app')
        if isinstance(app, str) and app.strip() and command_id in launches:
            # Resolve the launched application while retaining only backend-
            # supplied mission dimensions. The requested app name is not an
            # authorization actor, and must not erase the trusted workspace,
            # Space or Act binding already attached to this operation.
            context_keys = ('project', 'workspace_id', 'workspace', 'space', 'space_id', 'act', 'act_id')
            context = {key: target[key] for key in context_keys if key in target}
            target = {**context, 'process_name': app.strip(), 'app_key': app.strip()}
        elif isinstance(app, str) and app.strip() and not target:
            target = {'process_name': app.strip(), 'app_key': app.strip()}
        process = target.get('process_name') or target.get('process') or ''
        identity = {k: target[k] for k in ('window_id', 'pid', 'process_started') if target.get(k)}
        # Project/workspace, Space and Act selectors must come from the
        # trusted target context supplied by the backend caller. Never lift
        # these from model-controlled command inputs: otherwise a request
        # could name its way into a different delegated computer.
        for dimension, aliases in (
                ('project', ('project', 'workspace_id', 'workspace')),
                ('space', ('space', 'space_id')),
                ('act', ('act', 'act_id'))):
            supplied = [target[key] for key in aliases if key in target]
            if not supplied:
                continue
            if any(not isinstance(value, str) or not value.strip() or len(value) > 240
                   for value in supplied):
                raise PermissionError(f'Identidad de {dimension} inválida para la autorización.')
            normalized = {value.strip() for value in supplied}
            if len(normalized) != 1:
                raise PermissionError(f'La identidad de {dimension} no coincide con el destino observado.')
            identity[dimension] = normalized.pop()
        app_key = target.get('app_key') or target.get('app') or str(process).casefold().removesuffix('.exe')
        if app_key:
            identity['app'] = app_key
        if process:
            identity['process'] = process
        if command_id == 'axx.desktop.media_key':
            identity['resource'] = 'desktop.media'
        elif command_id in ('axx.desktop.volume', 'axx.desktop.brightness', 'axx.desktop.radio', 'axx.desktop.lock', 'axx.desktop.minimize_all', 'axx.desktop.power', 'axx.desktop.settings'):
            identity['resource'] = 'desktop.system'
        elif command_id == 'axx.desktop.chrome_profile':
            identity['app'] = 'chrome'
        elif command_id == 'axx.desktop.spotify.play':
            identity['app'] = 'spotify'
        elif command_id == 'axx.app.youtube':
            identity['destination'] = 'https://www.youtube.com/'
        elif command_id in ('axx.desktop.open_url', 'axx.app.browse') and isinstance(inputs.get('url'), str):
            identity['destination'] = inputs['url']
        elif command_id == 'axx.desktop.search' and isinstance(inputs.get('engine'), str):
            from backend.actions.desktop import ENGINES
            if inputs['engine'] in ENGINES:
                identity['destination'] = ENGINES[inputs['engine']][0]
        elif command_id == 'axx.desktop.explorer.folder' and isinstance(inputs.get('path'), str):
            identity['path'] = inputs['path']
        return {'action_id': command_id, 'command': command_id, 'effect': effect,
                'risk': risk, 'identity': identity}

    def authorize_command(self, conversation_id: str, command_id: str, inputs: dict[str, Any],
                          risk: str | None = None, target_identity: dict[str, Any] | None = None,
                          live_session_id: str | None = None) -> tuple[bool, str]:
        row = self._row(conversation_id)
        if not self._active(row):
            return False, 'No hay un modo de asistencia activo para esta conversación.'
        scope = row['scope']
        if scope.get('paused'):
            return False, 'La asistencia está en pausa.'
        if scope.get('scope') == 'window':
            return False, 'El alcance de ventana requiere seleccionar la ventana exacta en Computer Use.'
        try:
            request = self._command_request(command_id, inputs or {}, risk, target_identity)
        except PermissionError as exc:
            return False, str(exc)
        decision = self.evaluate(conversation_id, request, live_session_id=live_session_id)
        if decision['decision'] != 'ALLOW':
            if decision['reason_code'] == 'OUT_OF_SCOPE':
                return False, 'La aplicación objetivo está fuera del alcance autorizado o en las exclusiones.'
            return False, decision.get('reason') or 'La acción requiere autorización.'
        return True, 'covered'

    def command_admission(self, conversation_id: str, command_id: str, inputs: dict[str, Any], *,
                          risk: str | None = None, target_identity: dict[str, Any] | None = None,
                          live_session_id: str | None = None, expected_generation: int | None = None):
        """Capture a preview, never authority. The callback runs in the executor's BEGIN IMMEDIATE."""
        request = self._command_request(command_id, inputs or {}, risk, target_identity)
        preview = self.evaluate(conversation_id, request, live_session_id=live_session_id, audit=False)
        if expected_generation is None:
            expected_generation = preview['permission_generation']

        def validate(db):
            row = self._read_mode(db, conversation_id)
            if (preview['decision'] != 'ALLOW' or not self._active(row)
                    or row['scope'].get('scope') == 'window'):
                raise PermissionError('La operación no tiene autorización vigente.')
            decision = self.admit(conversation_id, request, live_session_id=live_session_id,
                                  expected_generation=expected_generation, db=db)
            if decision['decision'] != 'ALLOW':
                raise PermissionError(decision['reason_code'])
        return validate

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
            if status.get('level') in ('P0', 'P1', 'P2') or not scope.get('input', True):
                return 'ask'
            if scope.get('tools', True) is not False:
                return 'auto_safe'
        return 'ask' if status.get('paused') else default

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
        # Owner profiles are authoritative: editing, pausing or revoking the
        # profile suspends any conversation delegation bound to it immediately.
        if row and row.get('mode') in ('assistant', 'autonomous'):
            bound_scope = row.get('scope') or {}
            bound_profile = bound_scope.get('profile_id')
            if bound_profile:
                if not self._profile_active(bound_profile, revision=bound_scope.get('profile_revision'),
                                            level=bound_scope.get('level')):
                    self._end_authorities(computer_use, sentinel, conversation_id, connect_id)
                    self._store(conversation_id, mode='conversation',
                                scope={'mode': 'conversation', 'scope': 'conversation', 'paused': False, 'level': 'P0'},
                                destination={}, pending_intent=None, granted_at=now, expires_at=None)
                    row = self._row(conversation_id)
        active = self._active(row)
        mode = row['mode'] if active else 'conversation'
        rules = MODE_RULES.get(mode, MODE_RULES['conversation'])
        scope = (row.get('scope') or {}) if active else {'scope': 'conversation', 'paused': False}
        persistent = bool(active and scope.get('persistent_profile_id'))
        level = authz.level_for_mode(mode, scope) if active else 'P0'
        level_label = authz.LEVEL_META[level]['label']
        if active and level != 'P0':
            rules = {**rules, **authz.LEVEL_CAPABILITIES.get(level, {})}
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
        # Persistent profile delegations keep their conversation-level acceptance;
        # subordinate observation/input grants are recreated on demand per turn.
        effective_expires = None
        if active and not persistent:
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
                    level = 'P0'
                    level_label = authz.LEVEL_META[level]['label']
                    rules = MODE_RULES['conversation']
                    scope = {'scope': 'conversation', 'paused': False, 'level': 'P0'}
                    effective_expires = None
        capabilities = []
        if mode == 'conversation':
            capabilities = ['conversación', 'generación de contenido']
        else:
            capabilities = []
            if scope.get('observe'):
                capabilities.append('observar aplicaciones')
            if scope.get('input'):
                capabilities.append('controlar ventanas')
            if scope.get('tools'):
                capabilities.append('usar herramientas compatibles')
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
        if active and level != 'P0':
            capabilities = list(dict.fromkeys(capabilities + [f'nivel {level}: {level_label}']))
        return {
            'conversation_id': conversation_id,
            'mode': mode,
            'mode_label': MODE_LABELS.get(mode, mode),
            'level': level,
            'level_label': level_label,
            'level_description': authz.LEVEL_META[level]['description'],
            'profile_id': scope.get('profile_id') if active else None,
            'initiative': scope.get('initiative_level') if active else None,
            'persistent': bool(active and persistent),
            'authorization_categories': dict(authz.LEVEL_MATRIX[level]),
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

    # ------------------------------------------------------------------
    # AUTHORIZATION P0-P6 extension (uses the same broker database/lock)
    # ------------------------------------------------------------------
    @staticmethod
    def _engine_scope(scope: dict[str, Any]) -> dict[str, Any]:
        """Translate legacy broker scope to multidimensional policy scope."""
        if not isinstance(scope, dict):
            return {}
        dimensions = dict(scope.get('dimensions') or {}) if isinstance(scope.get('dimensions'), dict) else {}
        apps = list(scope.get('applications') or [])
        if apps and not scope.get('all_apps', False):
            dimensions.setdefault('app', apps)
            dimensions.setdefault('process', apps)
        excluded = scope.get('excluded_apps') or []
        if excluded:
            existing = list(dimensions.get('exclusions') or [])
            for item in excluded:
                entry = item if isinstance(item, dict) else {'app': [str(item), str(item).removesuffix('.exe') + '.exe']}
                if entry not in existing:
                    existing.append(entry)
            dimensions['exclusions'] = existing
        target = scope.get('target') if isinstance(scope.get('target'), dict) else None
        if target:
            app = target.get('app_key') or target.get('process_name')
            if app and 'app' not in dimensions and not scope.get('all_apps', False):
                dimensions['app'] = [str(app)]
            if app and 'process' not in dimensions and not scope.get('all_apps', False):
                dimensions['process'] = [str(app)]
            if scope.get('scope') == 'window' and target.get('window_id') is not None:
                dimensions.setdefault('window', [str(target['window_id'])])
        resources = scope.get('resources') or []
        if resources:
            dimensions.setdefault('resource', list(resources))
        return dimensions

    def evaluate(self, conversation_id: str, request: dict[str, Any], *,
                 live_session_id: str | None = None, audit: bool = True) -> dict[str, Any]:
        """Preview only. Limited grants are claimed exclusively at admission."""
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE' if audit else 'BEGIN')
            return self._decide(self._db, conversation_id, request, live_session_id=live_session_id,
                                audit=audit, consume=False, expected_generation=None)

    def admit(self, conversation_id: str, request: dict[str, Any], *,
              live_session_id: str | None = None, expected_generation: int | None = None,
              db: sqlite3.Connection | None = None) -> dict[str, Any]:
        """Recheck and claim one use. CommandService supplies its own write transaction.

        With db, no service lock, commit or second connection is used. The caller must
        refuse dispatch unless the returned decision is ALLOW. Rollback restores uses.
        """
        if db is not None:
            if not db.in_transaction:
                raise authz.AuthorizationError('Se requiere una transacción de admisión activa.')
            return self._decide(db, conversation_id, request, live_session_id=live_session_id,
                                audit=True, consume=True, expected_generation=expected_generation)
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            return self._decide(self._db, conversation_id, request, live_session_id=live_session_id,
                                audit=True, consume=True, expected_generation=expected_generation)

    def _decide(self, db, conversation_id, request, *, live_session_id, audit, consume, expected_generation):
        if not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 160:
            raise authz.AuthorizationError('conversation_id inválido.')
        if not isinstance(request, dict):
            raise authz.AuthorizationError('Solicitud de autorización inválida.')
        if live_session_id is not None and (not isinstance(live_session_id, str) or not 1 <= len(live_session_id) <= 160):
            raise authz.AuthorizationError('live_session_id inválido.')
        generation = db.execute('SELECT value FROM axx_permission_generation WHERE singleton=1').fetchone()[0]
        store = authz.AuthorizationPolicyStore(db, None)
        row = self._read_mode(db, conversation_id)
        active = self._active(row)
        scope = row['scope'] if active else {}
        level = authz.level_for_mode(row['mode'], scope) if active else 'P0'
        effect = request.get('effect')
        def denied(code):
            return {'level': level, 'effect': effect, 'decision': 'DENY', 'category': 'DENY',
                    'reason_code': code, 'reason': 'El permiso no está vigente para esta acción.'}
        profile_id = scope.get('profile_id') if active else None
        profile = None
        if profile_id is not None:
            try:
                profile = store.get_profile(str(profile_id))
            except authz.AuthorizationError:
                profile = None
            if profile is None or profile['status'] != 'ACTIVE':
                profile = None
        profile_excluded = False
        profile_out_of_scope = False
        if profile is not None and effect != 'conversation':
            exclusions = (profile.get('scope') or {}).get('exclusions') or []
            if exclusions:
                excluded_ok, _ = authz.scope_matches({'exclusions': exclusions}, request,
                                                     now=time.time())
                profile_excluded = not excluded_ok
            # A conversation grant may narrow the accepted owner profile. It
            # cannot discard positive selectors, schedules or declared limits.
            profile_scope = profile.get('scope') or {}
            profile_out_of_scope = (not authz.scope_matches(profile_scope, request, now=time.time())[0]
                                    or not authz._limits_known(profile_scope, request))
        if expected_generation is not None and expected_generation != generation:
            decision = denied('PERMISSION_GENERATION_CHANGED')
        elif profile_id is not None and profile is None:
            decision = denied('PROFILE_NOT_ACTIVE')
        elif profile is not None and (type(scope.get('profile_revision')) is not int
                                     or scope['profile_revision'] != profile['revision']
                                     or level != profile['preset']):
            decision = denied('PROFILE_REVISION_CHANGED')
        elif profile is not None and time.time() >= self._profile_deadline(profile):
            decision = denied('PROFILE_SCOPE_EXPIRED')
        elif profile_excluded:
            decision = denied('PROFILE_EXCLUSION')
        elif profile_out_of_scope:
            decision = denied('PROFILE_SCOPE')
        elif effect != 'conversation' and scope.get('paused'):
            decision = denied('PAUSED')
        elif effect == 'observe' and not scope.get('observe'):
            decision = denied('OBSERVATION_DISABLED')
        elif effect in authz.CONSEQUENTIAL_EFFECTS and level not in ('P0', 'P1', 'P2') and not scope.get('input', True):
            decision = denied('INPUT_DISABLED')
        elif effect != 'conversation' and scope.get('scope') == 'window' and not (scope.get('target') or {}).get('window_id'):
            decision = denied('WINDOW_REQUIRED')
        else:
            try:
                grants = store.active_grants(conversation_id=conversation_id, live_session_id=live_session_id)
                # Apply legacy and user-defined scopes as an intersection, even for
                # duplicate dimensions (a broad custom selector cannot erase a limit).
                dimensions = scope.get('dimensions') or {}
                legacy = self._engine_scope({**scope, 'dimensions': {}})
                identity = authz._identity_of(request)
                has_identity = any(isinstance(identity.get(k), str) and identity[k].strip()
                                   for k in ('app', 'application', 'process', 'window', 'resource',
                                             'path', 'destination', 'provider')) or any(
                    type(identity.get(k)) is int and identity[k] > 0 for k in ('window_id', 'window'))
                # A missing target identity is reported as REQUIRE_REOBSERVATION by
                # the pure engine instead of being collapsed into OUT_OF_SCOPE.
                needs_identity = effect in authz.CONSEQUENTIAL_EFFECTS and not has_identity
                if effect != 'conversation' and legacy and not needs_identity and not authz.scope_matches(legacy, request)[0]:
                    decision = denied('OUT_OF_SCOPE')
                else:
                    policies = store.list_policies()
                    if profile is not None:
                        # Owner-accepted profile rules are an explicit policy layer;
                        # they can narrow or back the level but never widen a deny.
                        accepted_at = float(profile.get('accepted_at') or 0)
                        for index, rule in enumerate(profile.get('rules') or []):
                            policies.append({
                                'policy_id': f"profile:{profile['profile_id']}:{index}",
                                'effect': rule.get('effect') or '*',
                                'category': rule.get('category'),
                                'scope': rule.get('scope') or {},
                                'enabled': True, 'reason': rule.get('reason') or '',
                                'created_at': accepted_at, 'persistent': True,
                                'source': 'profile'})
                    decision = authz.evaluate_request(
                        level, request, broker_scope=None if needs_identity else dimensions,
                        policies=policies, grants=grants, now=time.time())
                rule = decision.get('rule') or {}
                if consume and decision['decision'] == 'ALLOW' and rule.get('grant_id'):
                    grant = next(g for g in grants if g['grant_id'] == rule['grant_id'])
                    if grant.get('max_uses'):
                        if store.consume_grant(grant['grant_id']):
                            decision['grant_consumed'] = grant['grant_id']
                        else:
                            decision = denied('GRANT_UNAVAILABLE')
            except authz.AuthorizationError:
                decision = denied('INVALID_AUTHORIZATION')
        decision.update(conversation_id=conversation_id, broker_active=active,
                        broker_paused=bool(scope.get('paused')), permission_generation=generation,
                        decision_id=uuid.uuid4().hex)
        if live_session_id:
            decision['live_session_id'] = live_session_id
        if audit:
            store.audit(level=level, request=request, decision=decision,
                        conversation_id=conversation_id, live_session_id=live_session_id)
        return decision

    def revoke_session_grants(self, live_session_id: str) -> int:
        """Expire exactly this Live session, preserving conversation-wide delegation."""
        if not isinstance(live_session_id, str) or not 1 <= len(live_session_id) <= 160:
            raise authz.AuthorizationError('live_session_id inválido.')
        return self.policy_store.revoke_all_grants(live_session_id=live_session_id)

    # ------------------------------------------------------------------
    # Owner policy profiles: saved presets, explicit acceptance required.
    # ------------------------------------------------------------------
    def public_profiles(self) -> dict[str, Any]:
        with self._lock:
            active = self.policy_store.active_profile()
            return {'profiles': self.policy_store.list_profiles(),
                    'active_profile': self.policy_store._public_profile(active) if active else None}

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self.policy_store.get_profile(profile_id)

    def save_profile(self, profile_id: str, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            saved = self.policy_store.save_profile_policy(profile_id, body)
        self.policy_store.audit(level=saved['preset'], conversation_id=None, request={},
                                decision={'decision': 'ALLOW', 'reason_code': 'PROFILE_SAVED',
                                          'policy_id': profile_id})
        return saved

    def activate_profile(self, profile_id: str, *, owner_confirmed: bool = False,
                         acceptance_ref: str = 'owner-ui') -> dict[str, Any]:
        with self._lock:
            return self.policy_store.activate_profile(
                profile_id, owner_confirmed=owner_confirmed, acceptance_ref=acceptance_ref)

    def pause_active_profile(self) -> int:
        with self._lock:
            return self.policy_store.pause_active_profile()

    def resume_profile(self, profile_id: str, *, owner_confirmed: bool = False) -> dict[str, Any]:
        with self._lock:
            return self.policy_store.resume_paused_profile(
                profile_id, owner_confirmed=owner_confirmed)

    def renew_profile_grant(self, conversation_id: str, profile_id: str, *,
                            computer_use: Any = None, sentinel: Any = None,
                            connect_id: str | None = None, config: dict | None = None,
                            intelligence_profile: Any = None) -> dict[str, Any]:
        """Renew a compatible profile delegation without a new owner dialog.

        Only valid while the accepted profile is still ACTIVE and the stored
        scope belongs to the same profile revision; any profile edit, pause,
        global stop or different scope still requires explicit acceptance.
        """
        if not isinstance(conversation_id, str) or not conversation_id:
            raise authz.AuthorizationError('conversation_id inválido.')
        if not isinstance(profile_id, str) or not profile_id:
            raise authz.AuthorizationError('Indica profile_id.')
        with self._lock:
            self._db.execute('BEGIN IMMEDIATE')
            profile = self.policy_store.get_profile(profile_id)
            if profile is None or profile['status'] != 'ACTIVE':
                self._db.rollback()
                raise authz.AuthorizationError('El perfil del propietario no está activo; requiere aceptación explícita.')
            row = self._read_mode(self._db, conversation_id)
            if not row or row.get('mode') not in ('assistant', 'autonomous'):
                self._db.rollback()
                raise authz.AuthorizationError('No hay una autorización de perfil vigente para renovar.')
            scope = dict(row.get('scope') or {})
            if scope.get('profile_id') != profile_id:
                self._db.rollback()
                raise authz.AuthorizationError('La autorización vigente pertenece a otro perfil o alcance.')
            if (type(scope.get('profile_revision')) is not int
                    or scope['profile_revision'] != profile['revision']
                    or scope.get('level') != profile['preset']):
                self._db.rollback()
                raise authz.AuthorizationError('El perfil cambió desde la concesión; vuelve a aceptarlo explícitamente.')
            if time.time() >= self._profile_deadline(profile):
                self._db.rollback()
                raise authz.AuthorizationError('El plazo del perfil aceptado terminó; requiere una nueva aceptación.')
            now = time.time()
            persistent = bool(scope.get('persistent_profile_id'))
            if persistent:
                granted_at, expires_at = now, None
            else:
                if not self._active(row):
                    self._db.rollback()
                    raise authz.AuthorizationError('La concesión expiró; inicia AXX LIVE de nuevo.')
                try:
                    ttl_minutes = float(scope.get('duration_minutes', 120))
                except (TypeError, ValueError):
                    ttl_minutes = 120.0
                ttl_minutes = max(5.0, min(float(MAX_DURATION_MINUTES), ttl_minutes))
                granted_at, expires_at = now, now + ttl_minutes * 60.0
            self._store(conversation_id, mode=row['mode'], scope=scope,
                        destination=row.get('destination') or {},
                        pending_intent=row.get('pending_intent'),
                        granted_at=granted_at, expires_at=expires_at)
            generation = self._db.execute(
                'SELECT value FROM axx_permission_generation WHERE singleton=1').fetchone()[0]
            self.policy_store.audit(
                level=str(scope.get('level') or profile['preset']), conversation_id=conversation_id,
                request={'effect': 'conversation'},
                decision={'decision': 'ALLOW', 'reason_code': 'PROFILE_GRANT_RENEWED',
                          'policy_id': profile_id, 'level': scope.get('level'),
                          'permission_generation': generation})
            self._db.commit()
        status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                             connect_id=connect_id, config=config,
                             intelligence_profile=intelligence_profile)
        status.update(renewed=True, requires_owner_dialog=False,
                      profile_id=profile_id, initiative=profile['initiative'],
                      persistent=bool(status.get('persistent')))
        return status

    def authorize_level(self, conversation_id: str, body: dict[str, Any], *,
                        computer_use: Any = None, sentinel: Any = None,
                        connect_id: str | None = None, config: dict | None = None,
                        intelligence_profile: Any = None, runtime: Any = None,
                        query_text: str = '') -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError('Solicitud de autorización inválida.')
        profile_id = body.get('profile_id')
        accepted_profile: dict[str, Any] | None = None
        if profile_id is not None:
            if not isinstance(profile_id, str) or not profile_id.strip():
                raise ValueError('profile_id inválido.')
            if body.get('owner_confirmed') is not True:
                raise authz.AuthorizationError(
                    'Aplicar un perfil de autorización requiere confirmación explícita del propietario.')
            accepted_profile = self.policy_store.get_profile(profile_id)
            if accepted_profile is None:
                raise authz.AuthorizationError('Perfil de autorización inexistente.')
            if accepted_profile['status'] != 'ACTIVE':
                raise authz.AuthorizationError(
                    'El perfil no está aceptado y activo; el propietario debe aceptarlo primero.')
            level = authz.normalize_level(accepted_profile['preset'])
        elif 'level' not in body:
            raise ValueError('Indica el nivel P0-P6.')
        else:
            level = authz.normalize_level(body['level'])
        payload = {k: v for k, v in body.items() if k in {
            'scope', 'duration_minutes', 'destination', 'applications', 'resources', 'observe',
            'input', 'live_context', 'computer_use', 'auto_window', 'all_apps', 'excluded_apps',
            'query_text', 'dimensions', 'profile_id', 'persistent'}}
        payload['level'] = level
        if payload.get('persistent') is True:
            if accepted_profile is None:
                raise authz.AuthorizationError('La delegación persistente requiere un perfil aceptado del propietario.')
            if (accepted_profile.get('limits') or {}).get('duration') != 'until_revoked':
                raise ValueError('El perfil no declara duración hasta revocación.')
        if accepted_profile is not None:
            # The profile exclusions are appended to the accepted scope; existing
            # exclusions are preserved (intersection, never widening).
            profile_exclusions = []
            for entry in (accepted_profile.get('scope') or {}).get('exclusions') or []:
                if isinstance(entry, dict) and set(entry) <= set(authz.SCOPE_MATCH_KEYS):
                    profile_exclusions.append({k: list(v) if isinstance(v, list) else [v]
                                               for k, v in entry.items()})
            existing = payload.get('excluded_apps') or []
            if not isinstance(existing, list):
                raise ValueError('excluded_apps debe ser una lista.')
            excluded = list(existing)
            for entry in profile_exclusions:
                for app in entry.get('app') or []:
                    if app not in excluded:
                        excluded.append(app)
            if excluded:
                payload['excluded_apps'] = excluded
            dims = dict(payload.get('dimensions') or {})
            merged_exclusions = list(dims.get('exclusions') or [])
            for entry in profile_exclusions:
                if entry not in merged_exclusions:
                    merged_exclusions.append(entry)
            if merged_exclusions:
                dims['exclusions'] = merged_exclusions
            payload['dimensions'] = dims
        status = self.authorize(conversation_id, payload, computer_use=computer_use,
                                sentinel=sentinel, connect_id=connect_id, config=config,
                                intelligence_profile=intelligence_profile, runtime=runtime,
                                query_text=query_text)
        if accepted_profile is not None:
            scope = dict(self._row(conversation_id) or {}).get('scope') or {}
            scope['profile_id'] = accepted_profile['profile_id']
            scope['profile_revision'] = accepted_profile['revision']
            scope['initiative_level'] = accepted_profile['initiative']
            row = self._row(conversation_id)
            if row:
                self._store(conversation_id, mode=row['mode'], scope=scope,
                            destination=row.get('destination') or {},
                            pending_intent=row.get('pending_intent'),
                            granted_at=row['granted_at'], expires_at=row.get('expires_at'))
            status = self.status(conversation_id, computer_use=computer_use, sentinel=sentinel,
                                 connect_id=connect_id, config=config,
                                 intelligence_profile=intelligence_profile)
            status['profile_id'] = accepted_profile['profile_id']
            status['initiative'] = accepted_profile['initiative']
            status['persistent'] = bool(scope.get('persistent_profile_id'))
        self.policy_store.audit(level=level, request={'grant_level': level, 'body': payload},
                                decision={'decision': 'ALLOW', 'reason_code': 'OWNER_ACCEPTED_LEVEL',
                                          'mode': status.get('mode'), 'level': level,
                                          'policy_id': accepted_profile['profile_id'] if accepted_profile else None},
                                conversation_id=conversation_id)
        return status

    def add_policy(self, body: dict[str, Any]) -> dict[str, Any]:
        policy = self.policy_store.add_policy(body)
        self.policy_store.audit(level='POLICY', request={'add_policy': body},
                                decision={'decision': 'ALLOW', 'reason_code': 'POLICY_SAVED',
                                          'policy_id': policy['policy_id']})
        return policy

    def add_grant(self, body: dict[str, Any], *, conversation_id: str | None = None) -> dict[str, Any]:
        grant = self.policy_store.add_grant(body, conversation_id=conversation_id)
        self.policy_store.audit(level='GRANT', request={'add_grant': body},
                                decision={'decision': 'ALLOW', 'reason_code': 'GRANT_CREATED',
                                          'grant_id': grant['grant_id']},
                                conversation_id=conversation_id,
                                live_session_id=grant.get('live_session_id'))
        return grant

    def revoke_grant(self, grant_id: str) -> bool:
        revoked = self.policy_store.revoke_grant(grant_id)
        self.policy_store.audit(level='GRANT', request={'revoke_grant': grant_id},
                                decision={'decision': 'DENY', 'reason_code': 'GRANT_REVOKED' if revoked else 'GRANT_NOT_FOUND'})
        return revoked

    def revoke_all(self, *, computer_use: Any = None, sentinel: Any = None,
                   connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        """Global stop: revoke active modes, temporary grants and subordinate authorities."""
        now = time.time()
        stopped, failed = [], []
        with self._lock, self._db:
            # Close every durable admission gate before making any external service call.
            self._db.execute('BEGIN IMMEDIATE')
            ids = [row[0] for row in self._db.execute('SELECT conversation_id FROM axx_permission_modes')]
            scope = {'mode': 'conversation', 'scope': 'conversation', 'applications': [],
                     'excluded_apps': [], 'resources': [], 'all_apps': False, 'auto_window': True,
                     'observe': False, 'input': False, 'tools': False, 'live_context': False,
                     'computer_use': False, 'paused': False, 'level': 'P0',
                     'level_label': authz.LEVEL_META['P0']['label']}
            revoked_modes = self._db.execute("""UPDATE axx_permission_modes SET mode='conversation',
                scope_json=?, destination_json='{}', pending_intent_json=NULL, granted_at=?,
                expires_at=NULL, updated_at=? WHERE mode!='conversation'""",
                (json.dumps(scope, ensure_ascii=False), now, now)).rowcount
            self._db.execute('UPDATE axx_permission_modes SET pending_intent_json=NULL WHERE pending_intent_json IS NOT NULL')
            grants = self._db.execute("""UPDATE axx_authorization_grants SET revoked_at=?
                WHERE revoked_at IS NULL""", (now,)).rowcount
            paused_profiles = self._db.execute("""UPDATE axx_authorization_profiles
                SET status='PAUSED', updated_at=?, acceptance_ref=NULL
                WHERE status='ACTIVE'""", (now,)).rowcount
            self._db.execute('UPDATE axx_permission_generation SET value=value+1 WHERE singleton=1')
        if computer_use is not None:
            try:
                computer_use.close()
                stopped.append('computer_use')
            except Exception:
                failed.append('computer_use')
        if sentinel is not None:
            for cid in ids:
                try:
                    sentinel.stop(cid)
                except Exception:
                    failed.append('sentinel')
            if ids and 'sentinel' not in failed:
                stopped.append('sentinel')
        self.policy_store.audit(level='GLOBAL', request={'revoke_all': True},
                                decision={'decision': 'DENY', 'reason_code': 'GLOBAL_STOP_PARTIAL' if failed else 'GLOBAL_STOP',
                                          'revoked_modes': revoked_modes, 'revoked_grants': grants})
        return {'revoked': not failed, 'failed': sorted(set(failed)), 'revoked_modes': revoked_modes,
                'revoked_grants': grants, 'paused_profiles': paused_profiles,
                'stopped': stopped, 'at': now}

    def authorization_center(self, conversation_id: str | None = None, *,
                             computer_use: Any = None, sentinel: Any = None,
                             connect_id: str | None = None, config: dict | None = None) -> dict[str, Any]:
        policies = self.policy_store.list_policies(include_disabled=True)
        grants = self.policy_store.active_grants(conversation_id=conversation_id)
        audit = self.policy_store.audit_entries(limit=100, conversation_id=conversation_id)
        payload: dict[str, Any] = {
            'schema_version': 1,
            'matrix': authz.matrix_document(),
            'policies': policies,
            'grants': grants,
            'audit': audit,
            **self.public_profiles(),
        }
        if conversation_id:
            payload['effective'] = self.status(conversation_id, computer_use=computer_use,
                                               sentinel=sentinel, connect_id=connect_id, config=config)
        return payload
