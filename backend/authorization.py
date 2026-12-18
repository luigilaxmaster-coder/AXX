"""AUTHORIZATION P0-P6: deterministic policy layer over AXX's existing authorities.

This module does not open sockets, execute commands or store credentials.  It
evaluates whether the *existing* UnifiedPermissionBroker / CommandService /
Guardian / Computer Use / Sentinel authorities may act for a structured
request.  Persistent policies and temporary grants live in the same SQLite
database as the broker; every decision can be audited.
"""
from __future__ import annotations

import fnmatch
import json
import math
from contextlib import nullcontext
import re
import time
import uuid
from typing import Any

LEVEL_IDS = ('P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6')
LEVEL_META: dict[str, dict[str, Any]] = {
    'P0': {'id': 'P0', 'label': 'Conversación', 'legacy_mode': 'conversation',
           'description': 'Hablar y generar contenido. Sin observación ni control del escritorio.'},
    'P1': {'id': 'P1', 'label': 'Observador', 'legacy_mode': 'assistant',
           'description': 'Observar y leer contexto autorizado. Sin entrada ni herramientas de efecto.'},
    'P2': {'id': 'P2', 'label': 'Supervisado', 'legacy_mode': 'assistant',
           'description': 'Observar y preparar acciones; cada efecto requiere confirmación.'},
    'P3': {'id': 'P3', 'label': 'Colaborador', 'legacy_mode': 'assistant',
           'description': 'Actuar dentro del alcance aceptado; efectos sensibles piden permiso.'},
    'P4': {'id': 'P4', 'label': 'Autónomo', 'legacy_mode': 'autonomous',
           'description': 'Misiones y anticipación dentro del alcance; acciones de alto impacto confirman.'},
    'P5': {'id': 'P5', 'label': 'Avanzado', 'legacy_mode': 'autonomous',
           'description': 'Herramientas y aplicaciones amplias con confirmación para acciones críticas.'},
    'P6': {'id': 'P6', 'label': 'Control total delegado', 'legacy_mode': 'autonomous',
           'description': 'Delegación explícita y persistente; reglas duras y autenticación del sistema siguen vigentes.'},
}
MODES_TO_LEVEL = {'conversation': 'P0', 'assistant': 'P3', 'autonomous': 'P4'}

LEVEL_CAPABILITIES: dict[str, dict[str, bool]] = {
    'P0': {'observe': False, 'input': False, 'tools': False, 'delegate': False,
           'background': False, 'live_context': False, 'computer_use': False,
           'anticipation': False, 'learning': False},
    'P1': {'observe': True, 'input': False, 'tools': False, 'delegate': False,
           'background': False, 'live_context': True, 'computer_use': False,
           'anticipation': False, 'learning': False},
    'P2': {'observe': True, 'input': False, 'tools': True, 'delegate': False,
           'background': False, 'live_context': True, 'computer_use': False,
           'anticipation': False, 'learning': False},
    'P3': {'observe': True, 'input': True, 'tools': True, 'delegate': False,
           'background': False, 'live_context': True, 'computer_use': True,
           'anticipation': False, 'learning': True},
    'P4': {'observe': True, 'input': True, 'tools': True, 'delegate': True,
           'background': True, 'live_context': True, 'computer_use': True,
           'anticipation': True, 'learning': True},
    'P5': {'observe': True, 'input': True, 'tools': True, 'delegate': True,
           'background': True, 'live_context': True, 'computer_use': True,
           'anticipation': True, 'learning': True},
    'P6': {'observe': True, 'input': True, 'tools': True, 'delegate': True,
           'background': True, 'live_context': True, 'computer_use': True,
           'anticipation': True, 'learning': True},
}

CATEGORIES = ('DENY', 'ASK_EACH', 'ASK_ONCE', 'ALLOW_SCOPED', 'ALLOW_PERSISTENT')
DECISIONS = ('ALLOW', 'DENY', 'ASK', 'WAIT_RESOURCE', 'REQUIRE_REOBSERVATION', 'REQUIRE_OS_AUTH')
EFFECT_CLASSES = ('conversation', 'observe', 'read', 'navigate', 'input', 'local_state',
                  'external_communication', 'publish', 'purchase', 'delete', 'security', 'system')
CONSEQUENTIAL_EFFECTS = frozenset({'navigate', 'input', 'local_state', 'external_communication',
                                   'publish', 'purchase', 'delete', 'security', 'system'})
MAX_GRANT_MINUTES = 720
IRREVERSIBLE_EFFECTS = frozenset({'publish', 'purchase', 'delete', 'security', 'system'})
HARD_DENIED = {
    'permission.self_grant': 'Un agente o modelo no puede concederse permisos a sí mismo.',
    'audit.tamper': 'No se puede desactivar, alterar ni borrar la auditoría de autorizaciones.',
    'security.bypass_os_auth': 'AXX no puede omitir la autenticación del sistema operativo.',
    'secret.export_untrusted': 'No se pueden exportar credenciales a un destino no confiable.',
    'safety.disable_kill_switch': 'La detención global de AXX no puede desactivarse por política.',
}

# Deterministic base policy per level and effect class.
LEVEL_MATRIX: dict[str, dict[str, str]] = {
    'P0': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'DENY', 'read': 'ALLOW_SCOPED',
           'navigate': 'DENY', 'input': 'DENY', 'local_state': 'DENY',
           'external_communication': 'DENY', 'publish': 'DENY', 'purchase': 'DENY',
           'delete': 'DENY', 'security': 'DENY', 'system': 'DENY'},
    'P1': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
           'navigate': 'DENY', 'input': 'DENY', 'local_state': 'DENY',
           'external_communication': 'DENY', 'publish': 'DENY', 'purchase': 'DENY',
           'delete': 'DENY', 'security': 'DENY', 'system': 'DENY'},
    'P2': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
           'navigate': 'ASK_EACH', 'input': 'ASK_EACH', 'local_state': 'ASK_EACH',
           'external_communication': 'ASK_EACH', 'publish': 'DENY', 'purchase': 'DENY',
           'delete': 'DENY', 'security': 'DENY', 'system': 'DENY'},
    'P3': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
           'navigate': 'ALLOW_SCOPED', 'input': 'ALLOW_SCOPED', 'local_state': 'ALLOW_SCOPED',
           'external_communication': 'ASK_EACH', 'publish': 'ASK_EACH', 'purchase': 'ASK_EACH',
           'delete': 'ASK_EACH', 'security': 'ASK_EACH', 'system': 'ASK_EACH'},
    'P4': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
           'navigate': 'ALLOW_SCOPED', 'input': 'ALLOW_SCOPED', 'local_state': 'ALLOW_SCOPED',
           'external_communication': 'ASK_ONCE', 'publish': 'ASK_EACH', 'purchase': 'ASK_EACH',
           'delete': 'ASK_EACH', 'security': 'ASK_EACH', 'system': 'ASK_EACH'},
    'P5': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
           'navigate': 'ALLOW_SCOPED', 'input': 'ALLOW_SCOPED', 'local_state': 'ALLOW_SCOPED',
           'external_communication': 'ASK_ONCE', 'publish': 'ASK_ONCE', 'purchase': 'ASK_ONCE',
           'delete': 'ASK_EACH', 'security': 'ASK_EACH', 'system': 'ASK_EACH'},
    'P6': {'conversation': 'ALLOW_PERSISTENT', 'observe': 'ALLOW_PERSISTENT', 'read': 'ALLOW_PERSISTENT',
           'navigate': 'ALLOW_SCOPED', 'input': 'ALLOW_SCOPED', 'local_state': 'ALLOW_SCOPED',
           'external_communication': 'ASK_ONCE', 'publish': 'ASK_ONCE', 'purchase': 'ASK_ONCE',
           'delete': 'ASK_EACH', 'security': 'ASK_ONCE', 'system': 'ASK_ONCE'},
}

SCOPE_DIMENSIONS = ('user', 'device', 'app', 'process', 'window', 'project', 'space', 'act',
                    'resource', 'path', 'command', 'effect_class', 'provider', 'destination',
                    'schedule', 'budget', 'duration', 'exclusions')
SCOPE_MATCH_KEYS = ('user', 'device', 'app', 'process', 'window', 'project', 'space', 'act',
                    'resource', 'path', 'command', 'effect_class', 'provider', 'destination')
_SAFE_ID = re.compile(r'^[A-Za-z0-9_.:@/\\ *?-]{1,240}$')


class AuthorizationError(ValueError):
    pass


def normalize_level(value: Any) -> str:
    if isinstance(value, str) and value.upper() in LEVEL_META:
        return value.upper()
    raise AuthorizationError('Nivel de autorización inválido; usa P0 a P6.')


def level_for_mode(mode: str | None, scope: dict[str, Any] | None = None) -> str:
    if isinstance(scope, dict) and scope.get('level') in LEVEL_META:
        return str(scope['level'])
    return MODES_TO_LEVEL.get(str(mode or 'conversation'), 'P0')


def _clean_values(value: Any, *, limit: int = 80, item_max: int = 240) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or len(value) > limit:
        raise AuthorizationError('Lista de alcance inválida.')
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > item_max:
            raise AuthorizationError('Valor de alcance inválido.')
        out.append(item.strip())
    return list(dict.fromkeys(out))


def clean_scope(raw: Any, *, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate the multidimensional scope. Unknown fields are rejected."""
    scope = dict(base or {})
    if raw is None:
        return scope
    if not isinstance(raw, dict):
        raise AuthorizationError('El alcance debe ser un objeto.')
    allowed = set(SCOPE_DIMENSIONS) | {'exclusions', 'all_apps'}
    extra = set(raw) - allowed
    if extra:
        raise AuthorizationError('Dimensión de alcance desconocida: ' + ', '.join(sorted(extra)))
    for key in ('user', 'device', 'app', 'process', 'window', 'project', 'space', 'act',
                'resource', 'path', 'command', 'effect_class', 'provider', 'destination'):
        if key in raw:
            values = _clean_values(raw[key])
            for item in values:
                if not _SAFE_ID.match(item):
                    raise AuthorizationError(f'Valor inválido en alcance.{key}.')
            scope[key] = values
    if 'exclusions' in raw:
        exclusions = raw['exclusions']
        if not isinstance(exclusions, list) or len(exclusions) > 80:
            raise AuthorizationError('exclusions debe ser una lista acotada.')
        cleaned = []
        for item in exclusions:
            if isinstance(item, str) and item.strip():
                cleaned.append(item.strip()[:240])
            elif isinstance(item, dict) and set(item) == {'value'} and isinstance(item['value'], str) and item['value'].strip():
                cleaned.append(item['value'].strip()[:240])
            elif isinstance(item, dict) and set(item) <= set(SCOPE_MATCH_KEYS):
                entry = {k: _clean_values(v, limit=8) for k, v in item.items()}
                cleaned.append(entry)
            else:
                raise AuthorizationError('Exclusión de alcance inválida.')
        scope['exclusions'] = cleaned
    if 'schedule' in raw:
        schedule = raw['schedule']
        if schedule is None:
            scope.pop('schedule', None)
        elif isinstance(schedule, dict):
            allowed_days = set(range(7))
            days = schedule.get('days')
            if days is not None and (not isinstance(days, list) or any(type(d) is not int or d not in allowed_days or d < 0 or d > 6 for d in days)):
                raise AuthorizationError('schedule.days debe usar enteros 0-6.')
            hours = schedule.get('hours')
            if hours is not None and (not isinstance(hours, list) or len(hours) != 2 or any(type(h) not in (int, float) or not 0 <= h <= 24 for h in hours) or hours[0] >= hours[1]):
                raise AuthorizationError('schedule.hours debe ser [inicio, fin] entre 0 y 24.')
            timezone = schedule.get('timezone', 'local')
            if timezone != 'local' and (not isinstance(timezone, str) or not re.fullmatch(r'[A-Za-z0-9_+/-]{1,64}', timezone)):
                raise AuthorizationError('Zona horaria de alcance inválida.')
            scope['schedule'] = {'days': days, 'hours': hours, 'timezone': timezone}
        else:
            raise AuthorizationError('schedule debe ser un objeto.')
    if 'budget' in raw:
        budget = raw['budget']
        if budget is not None:
            if not isinstance(budget, dict) or set(budget) - {'usd', 'tokens', 'actions'}:
                raise AuthorizationError('budget inválido.')
            clean = {}
            for key in ('usd', 'tokens', 'actions'):
                if key in budget:
                    value = budget[key]
                    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or value > 1_000_000:
                        raise AuthorizationError(f'budget.{key} inválido.')
                    clean[key] = value
            scope['budget'] = clean
    if 'duration' in raw:
        duration = raw['duration']
        if duration is not None:
            if not isinstance(duration, dict) or set(duration) - {'minutes', 'max_actions'}:
                raise AuthorizationError('duration inválido.')
            if 'minutes' in duration and (type(duration['minutes']) not in (int, float) or not 1 <= duration['minutes'] <= MAX_GRANT_MINUTES):
                raise AuthorizationError('duration.minutes debe estar entre 1 y 720.')
            if 'max_actions' in duration and (type(duration['max_actions']) is not int or not 1 <= duration['max_actions'] <= 10000):
                raise AuthorizationError('duration.max_actions inválido.')
            scope['duration'] = dict(duration)
    if 'all_apps' in raw:
        if type(raw['all_apps']) is not bool:
            raise AuthorizationError('all_apps debe ser booleano.')
        scope['all_apps'] = raw['all_apps']
    return scope


def _identity_of(request: dict[str, Any]) -> dict[str, Any]:
    target = request.get('target') if isinstance(request.get('target'), dict) else {}
    identity = request.get('identity') if isinstance(request.get('identity'), dict) else {}
    merged: dict[str, Any] = {}
    for source in (target, identity):
        for key in ('user', 'device', 'app', 'application', 'process', 'window', 'project',
                    'space', 'act', 'resource', 'path', 'command', 'provider', 'destination',
                    'window_id', 'pid', 'process_started'):
            if key in source and source[key] is not None:
                merged[key] = source[key]
    if request.get('effect') in EFFECT_CLASSES:
        merged['effect_class'] = request['effect']
    for key in ('app', 'application', 'process'):
        value = merged.get(key)
        if isinstance(value, str) and value.casefold().endswith('.exe'):
            merged.setdefault('app', value[:-4])
    return merged


def _matches(scope_value: list[str], actual: str) -> bool:
    value = actual.casefold()
    return any(fnmatch.fnmatchcase(value, str(pattern).casefold()) for pattern in scope_value)


def scope_matches(scope: dict[str, Any], request: dict[str, Any], *, now: float | None = None) -> tuple[bool, list[str]]:
    """Check a scope against a structured request. Returns (matches, matched_dimensions)."""
    identity = _identity_of(request)
    matched: list[str] = []
    aliases = {'app': ('app', 'application', 'process'), 'process': ('process', 'app', 'application'),
               'window': ('window', 'window_id'), 'resource': ('resource', 'path')}
    for dim in SCOPE_MATCH_KEYS:
        patterns = scope.get(dim)
        if not patterns:
            continue
        candidates = []
        for source_key in aliases.get(dim, (dim,)):
            val = identity.get(source_key)
            if val is not None and not isinstance(val, (dict, list, bool)):
                candidates.append(str(val))
        # Request-level explicit identity map is also accepted.
        req_dim = request.get(dim)
        if not candidates and isinstance(req_dim, str) and dim == 'command':
            candidates.append(req_dim)
        if not candidates:
            return False, matched
        if not any(_matches(patterns, candidate) for candidate in candidates):
            return False, matched
        matched.append(dim)
    excluded = scope.get('exclusions') or []
    for entry in excluded:
        if isinstance(entry, dict) and set(entry) == {'value'}:
            entry = entry['value']
        if isinstance(entry, str):
            if any(fnmatch.fnmatchcase(str(v).casefold(), entry.casefold()) for v in identity.values() if isinstance(v, (str, int))):
                return False, matched
            continue
        if isinstance(entry, dict):
            hits = 0
            for dim, patterns in entry.items():
                candidates = []
                for source_key in aliases.get(dim, (dim,)):
                    if identity.get(source_key) is not None:
                        candidates.append(str(identity[source_key]))
                if not candidates or not any(_matches(patterns, c) for c in candidates):
                    hits = 0
                    break
                hits += 1
            if hits:
                return False, matched
    schedule = scope.get('schedule')
    if schedule:
        ts = time.time() if now is None else float(now)
        if schedule.get('timezone', 'local') != 'local':
            from datetime import datetime
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                lt = datetime.fromtimestamp(ts, ZoneInfo(schedule['timezone'])).timetuple()
            except (ValueError, ZoneInfoNotFoundError):
                return False, matched
        else:
            lt = time.localtime(ts)
        days = schedule.get('days')
        if days is not None and lt.tm_wday not in days:
            return False, matched
        hours = schedule.get('hours')
        if hours is not None:
            hour = lt.tm_hour + lt.tm_min / 60.0 + lt.tm_sec / 3600.0
            if not (float(hours[0]) <= hour < float(hours[1])):
                return False, matched
    budget = scope.get('budget')
    if budget:
        usage = request.get('usage') if isinstance(request.get('usage'), dict) else {}
        for key, limit in budget.items():
            if key in usage and (type(usage[key]) not in (int, float) or not 0 <= usage[key] <= limit):
                return False, matched
    duration = scope.get('duration')
    if duration:
        if 'max_actions' in duration:
            actions = request.get('actions_taken')
            if isinstance(actions, int) and actions >= duration['max_actions']:
                return False, matched
    return True, matched


def _specificity(scope: dict[str, Any]) -> int:
    return sum(1 for dim in SCOPE_MATCH_KEYS if scope.get(dim)) * 10 + (5 if scope.get('schedule') else 0) + (3 if scope.get('exclusions') else 0)


def _clean_effect(effect: Any) -> str:
    if not isinstance(effect, str) or effect not in EFFECT_CLASSES:
        raise AuthorizationError('Clase de efecto inválida: ' + str(effect)[:60])
    return effect


def _limits_known(scope: dict[str, Any], request: dict[str, Any]) -> bool:
    usage = request.get('usage')
    if scope.get('budget') and (not isinstance(usage, dict) or not scope['budget'].keys() <= usage.keys()):
        return False
    if (scope.get('duration') or {}).get('max_actions'):
        count = request.get('actions_taken')
        return type(count) is int and count >= 0
    return True


def _impact_scope(effect: str, row: dict[str, Any], scope: dict[str, Any]) -> bool:
    if effect not in IRREVERSIBLE_EFFECTS and effect != 'external_communication':
        return True
    if row.get('effect') != effect:
        return False
    def concrete(key: str) -> bool:
        values = scope.get(key)
        return bool(values) and all(not any(c in item for c in '*?[') for item in values)
    if effect in ('external_communication', 'publish', 'purchase'):
        return concrete('destination') and (effect != 'purchase' or 'usd' in (scope.get('budget') or {}))
    return concrete('resource') or concrete('path') or concrete('command')


def evaluate_request(level: str, request: dict[str, Any], *, broker_scope: dict[str, Any] | None = None,
                     policies: list[dict[str, Any]] | None = None, grants: list[dict[str, Any]] | None = None,
                     now: float | None = None) -> dict[str, Any]:
    """Pure deterministic decision engine. No I/O, safe for unit tests and audit replay."""
    level = normalize_level(level)
    if not isinstance(request, dict):
        raise AuthorizationError('Solicitud de autorización inválida.')
    effect = _clean_effect(request.get('effect'))
    ts = time.time() if now is None else float(now)
    base = {'level': level, 'level_label': LEVEL_META[level]['label'], 'effect': effect,
            'category': LEVEL_MATRIX[level][effect], 'at': ts}

    action_id = str(request.get('action_id') or '').strip()
    if action_id in HARD_DENIED:
        return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'HARD_DENY',
                'reason': HARD_DENIED[action_id], 'hard_deny': True}
    if request.get('tamper_audit') is True or request.get('self_grant') is True or request.get('bypass_os_auth') is True:
        code = 'audit.tamper' if request.get('tamper_audit') else 'permission.self_grant' if request.get('self_grant') else 'security.bypass_os_auth'
        return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'HARD_DENY',
                'reason': HARD_DENIED[code], 'hard_deny': True}
    if request.get('paused') is True:
        return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'PAUSED',
                'reason': 'La asistencia está en pausa; reanúdala o vuelve a autorizar.'}
    lease_expires = request.get('lease_expires_at')
    if isinstance(lease_expires, (int, float)) and lease_expires <= ts:
        return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'LEASE_EXPIRED',
                'reason': 'La concesión temporal expiró.'}
    if request.get('revoked') is True:
        return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'REVOKED',
                'reason': 'La autorización fue revocada.'}
    # Structured decisions can be requested by existing authorities that already
    # know a resource is busy or an observation is stale.
    if request.get('resource_available') is False:
        return {**base, 'decision': 'WAIT_RESOURCE', 'category': 'ASK_EACH',
                'reason_code': 'RESOURCE_BUSY', 'reason': 'El recurso autorizado está ocupado; espera y reintenta.'}
    if request.get('requires_os_auth') is True and request.get('os_auth_verified') is not True:
        return {**base, 'decision': 'REQUIRE_OS_AUTH', 'category': 'ASK_EACH',
                'reason_code': 'OS_AUTH_REQUIRED',
                'reason': 'Windows exige autenticación del usuario para esta operación.'}

    if base['category'] == 'DENY':
        return {**base, 'decision': 'DENY', 'reason_code': 'LEVEL_DENIES',
                'reason': f'{LEVEL_META[level]["label"]} no permite {effect}.'}
    identity = _identity_of(request)
    if effect in CONSEQUENTIAL_EFFECTS:
        has_identity = any(isinstance(identity.get(k), str) and identity[k].strip()
                           for k in ('app', 'application', 'process', 'window', 'resource',
                                     'path', 'destination', 'provider'))
        has_identity = has_identity or any(type(identity.get(k)) is int and identity[k] > 0
                                           for k in ('window_id', 'window'))
        if not has_identity:
            return {**base, 'decision': 'REQUIRE_REOBSERVATION', 'category': 'ASK_ONCE',
                    'reason_code': 'IDENTITY_REQUIRED',
                    'reason': 'Falta la identidad estructurada del objetivo; observa antes de actuar, incluso con todas las aplicaciones.'}
    if broker_scope and effect != 'conversation':
        ok, _ = scope_matches(broker_scope, request, now=ts)
        if not ok or not _limits_known(broker_scope, request):
            return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'OUT_OF_SCOPE',
                    'reason': 'El objetivo o sus límites están fuera del alcance aceptado.'}

    # Collect matching explicit policies/grants.  A rule may target an effect
    # class or one exact effect string in `effect` (e.g. "local_state"),
    # and optionally narrow by a list in `request.action_id`.
    rules: list[dict[str, Any]] = []
    for source_name, rows in (('policy', policies or []), ('grant', grants or [])):
        for row in rows:
            if not isinstance(row, dict) or row.get('revoked_at') or row.get('enabled') is False:
                continue
            expires = row.get('expires_at')
            if isinstance(expires, (int, float)) and expires <= ts:
                continue
            row_effect = str(row.get('effect') or '*')
            if row_effect not in ('*', effect):
                continue
            row_scope = row.get('scope') if isinstance(row.get('scope'), dict) else {}
            category = str(row.get('category') or '').upper()
            if category not in CATEGORIES:
                continue
            if source_name == 'grant' and (type(expires) not in (float, int) or not math.isfinite(expires)):
                continue
            matches, _ = scope_matches(row_scope, request, now=ts)
            if not matches:
                continue
            if category.startswith('ALLOW'):
                if not _limits_known(row_scope, request) or not _impact_scope(effect, row, row_scope):
                    continue
                if level == 'P2' and effect in CONSEQUENTIAL_EFFECTS:
                    continue
                minutes = (row_scope.get('duration') or {}).get('minutes')
                if minutes and ts >= float(row.get('created_at', 0)) + minutes * 60:
                    continue
            rules.append({'source': source_name, 'category': category, 'specificity': _specificity(row_scope),
                          'persistent': source_name == 'policy', 'row': row,
                          'created_at': float(row.get('created_at') or 0)})
    if rules:
        # Explicit denials and confirmation requirements are ceilings;
        # persistent policy > temporary grant; newest policy wins ties.
        severity = {'DENY': 4, 'ASK_EACH': 3, 'ASK_ONCE': 3, 'ALLOW_SCOPED': 1, 'ALLOW_PERSISTENT': 1}
        rules.sort(key=lambda r: (-severity[r['category']], -r['specificity'],
                                  0 if r['persistent'] else 1, -r['created_at']))
        chosen = rules[0]
        category = chosen['category']
        row = chosen['row']
        rule_ref = {k: row.get(k) for k in ('policy_id', 'grant_id', 'category', 'effect') if row.get(k) is not None}
        if category == 'DENY':
            return {**base, 'decision': 'DENY', 'category': 'DENY', 'reason_code': 'EXPLICIT_DENY',
                    'reason': str(row.get('reason') or 'Una política o concesión deniega esta acción.'),
                    'rule': rule_ref}
        if category == 'ASK_EACH':
            return {**base, 'decision': 'ASK', 'category': 'ASK_EACH', 'reason_code': 'ASK_EACH',
                    'reason': str(row.get('reason') or 'Esta acción requiere confirmación en cada uso.'),
                    'rule': rule_ref, 'ask_each': True}
        if category == 'ASK_ONCE':
            return {**base, 'decision': 'ASK', 'category': 'ASK_ONCE', 'reason_code': 'ASK_ONCE',
                    'reason': str(row.get('reason') or 'Esta acción requiere una concesión temporal.'),
                    'rule': rule_ref, 'ask_once': True}
        return {**base, 'decision': 'ALLOW', 'category': category, 'reason_code': 'EXPLICIT_ALLOW',
                'reason': str(row.get('reason') or 'Cubierto por una regla explícita vigente.'), 'rule': rule_ref}

    # No explicit rule: apply level matrix.
    category = base['category']
    if category in ('ALLOW_SCOPED', 'ALLOW_PERSISTENT'):
        return {**base, 'decision': 'ALLOW', 'category': category, 'reason_code': 'LEVEL_ALLOWS',
                'reason': f'Permitido por el nivel {level} dentro del alcance vigente.'}
    if category == 'ASK_ONCE':
        return {**base, 'decision': 'ASK', 'category': 'ASK_ONCE', 'reason_code': 'ASK_ONCE',
                'reason': 'El nivel permite esta acción tras una concesión temporal de un solo uso.',
                'ask_once': True}
    return {**base, 'decision': 'ASK', 'category': 'ASK_EACH', 'reason_code': 'ASK_EACH',
            'reason': 'El nivel exige confirmación para esta acción.', 'ask_each': True}


POLICY_PROFILE_DEFINITIONS = {
    'personal': {'name': 'AXX LIVE — PERSONAL', 'preset': 'P6', 'initiative': 'I2',
                 'description': 'Control delegado amplio del propietario para uso personal: rutina sin preguntas redundantes; alto impacto según política.'},
    'oficina': {'name': 'Oficina', 'preset': 'P4', 'initiative': 'I2',
                'description': 'Trabajo de oficina con autonomía dentro del alcance y confirmación para alto impacto.'},
    'programacion': {'name': 'Programación', 'preset': 'P5', 'initiative': 'I2',
                     'description': 'Herramientas técnicas y de código con ejecución de terminal limitada y confirmada.'},
    'arquitectura': {'name': 'Arquitectura', 'preset': 'P4', 'initiative': 'I2',
                     'description': 'Modelos, documentos y aplicaciones de arquitectura dentro de la política aceptada.'},
    'investigacion': {'name': 'Investigación', 'preset': 'P4', 'initiative': 'I2',
                      'description': 'Lectura, navegación y análisis con comunicaciones externas confirmadas.'},
    'presentacion': {'name': 'Presentación', 'preset': 'P3', 'initiative': 'I1',
                     'description': 'Modo de baja interrupción para presentar: rutina acotada y sin sugerencias intrusivas.'},
    'privado': {'name': 'Privado', 'preset': 'P1', 'initiative': 'I0',
                'description': 'Solo observación y conversación; sin efectos sobre el escritorio.'},
}
DEFAULT_PROFILE_EXCLUSIONS = (
    {'app': ['keepass', 'keepassxc', '1password', 'bitwarden', 'dashlane', 'lastpass', 'credentialmanager']},
)


def _profile_rules(preset: str) -> list[dict[str, Any]]:
    base = [{'effect': effect, 'category': category,
             'reason': f'Perfil {preset}: política base {category.lower()}.'}
            for effect, category in LEVEL_MATRIX[preset].items()]
    if preset == 'P6':
        overrides = {
            'observe': 'ALLOW_SCOPED', 'read': 'ALLOW_SCOPED',
            'navigate': 'ALLOW_SCOPED', 'input': 'ALLOW_SCOPED', 'local_state': 'ALLOW_SCOPED',
            'external_communication': 'ASK_EACH', 'publish': 'ASK_EACH',
            'purchase': 'DENY', 'delete': 'ASK_EACH', 'security': 'DENY', 'system': 'ASK_EACH',
        }
        for rule in base:
            if rule['effect'] in overrides:
                rule['category'] = overrides[rule['effect']]
                rule['reason'] = 'Perfil Personal: rutina delegada; alto impacto según la política del propietario.'
    return base


def builtin_profiles() -> list[dict[str, Any]]:
    profiles = []
    for profile_id, meta in POLICY_PROFILE_DEFINITIONS.items():
        preset = meta['preset']
        profiles.append({
            'profile_id': profile_id, 'principal_id': 'owner', 'name': meta['name'],
            'description': meta['description'], 'preset': preset, 'initiative': meta['initiative'],
            'status': 'SAVED', 'scope': {'all_apps': True, 'exclusions': [dict(e) for e in DEFAULT_PROFILE_EXCLUSIONS]},
            'rules': _profile_rules(preset),
            'limits': {'duration': 'until_revoked', 'ax_connect_reserve_percent': 30,
                       'auto_purchase_credits': False, 'microphone': 'explicit_live_session',
                       'restore_microphone_on_restart': False, 'require_owner_acceptance': True},
            'revision': 1, 'accepted_at': None, 'acceptance_ref': None,
            'created_at': 0.0, 'updated_at': 0.0, 'source': 'builtin',
        })
    return profiles


def validate_profile_rules(rules: Any) -> list[dict[str, Any]]:
    if not isinstance(rules, list) or not 1 <= len(rules) <= 40:
        raise AuthorizationError('Las reglas del perfil deben ser una lista acotada.')
    out = []
    seen = set()
    for raw in rules:
        if not isinstance(raw, dict):
            raise AuthorizationError('Regla de perfil inválida.')
        allowed = {'effect', 'category', 'scope', 'reason'}
        if set(raw) - allowed:
            raise AuthorizationError('Regla de perfil con campos no admitidos.')
        effect = raw.get('effect', '*')
        if effect != '*' and effect not in EFFECT_CLASSES:
            raise AuthorizationError('effect de regla de perfil inválido.')
        category = str(raw.get('category') or '').upper()
        if category not in CATEGORIES:
            raise AuthorizationError('category de regla de perfil inválida.')
        if category == 'DENY' and effect == '*':
            raise AuthorizationError('Una denegación de perfil debe indicar una clase de efecto concreta.')
        if category.startswith('ALLOW') and effect == '*':
            raise AuthorizationError('Una autorización de perfil debe indicar una clase de efecto concreta.')
        marker = (effect, category, json.dumps(raw.get('scope') or {}, sort_keys=True))
        if marker in seen:
            raise AuthorizationError('Regla de perfil duplicada.')
        seen.add(marker)
        scope = clean_scope(raw.get('scope') or {})
        if category.startswith('ALLOW') and effect in IRREVERSIBLE_EFFECTS | {'external_communication'}:
            def concrete_scope_value(key: str) -> bool:
                values = scope.get(key) or []
                return bool(values) and all(not any(ch in str(item) for ch in '*?[') for item in values)
            if effect in ('external_communication', 'publish'):
                scoped = concrete_scope_value('destination')
            elif effect == 'purchase':
                scoped = concrete_scope_value('destination') and float((scope.get('budget') or {}).get('usd') or 0) > 0
            elif effect == 'delete':
                scoped = concrete_scope_value('resource') or concrete_scope_value('path')
            else:  # security, system
                scoped = any(concrete_scope_value(key) for key in ('command', 'resource', 'path', 'app'))
            if not scoped:
                raise AuthorizationError(
                    'Una regla ALLOW de alto impacto requiere alcance concreto: destino, recurso/path, comando/aplicación o presupuesto USD para compras.')
        out.append({'effect': effect, 'category': category, 'scope': scope,
                    'reason': str(raw.get('reason') or '')[:400]})
    return out


def profile_from_row(row: Any) -> dict[str, Any]:
    """Parse a persisted profile; corrupt data raises and callers must fail closed."""
    if row is None:
        return None  # type: ignore[return-value]
    try:
        scope = clean_scope(json.loads(row['scope_json']))
        rules = validate_profile_rules(json.loads(row['rules_json']))
        limits = json.loads(row['limits_json'] or '{}')
        if not isinstance(limits, dict):
            raise AuthorizationError('Límites de perfil inválidos.')
        preset = normalize_level(row['preset'])
        initiative = str(row['initiative'] or 'I0')
        if initiative not in ('I0', 'I1', 'I2', 'I3', 'I4'):
            raise AuthorizationError('Iniciativa de perfil inválida.')
        status = str(row['status'] or 'SAVED')
        if status not in ('SAVED', 'ACTIVE', 'PAUSED', 'REVOKED'):
            raise AuthorizationError('Estado de perfil inválido.')
    except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise AuthorizationError('Perfil de autorización dañado.') from exc
    return {
        'profile_id': str(row['profile_id']), 'principal_id': str(row['principal_id'] or 'owner'),
        'name': str(row['name']), 'preset': preset, 'initiative': initiative, 'status': status,
        'scope': scope, 'rules': rules, 'limits': limits, 'revision': int(row['revision'] or 1),
        'created_at': row['created_at'], 'updated_at': row['updated_at'],
        'accepted_at': row['accepted_at'], 'acceptance_ref': row['acceptance_ref'],
        'source': row['source'],
    }


def matrix_document() -> dict[str, Any]:
    return {
        'schema_version': 1,
        'levels': [LEVEL_META[l] for l in LEVEL_IDS],
        'categories': list(CATEGORIES),
        'decisions': list(DECISIONS),
        'effect_classes': list(EFFECT_CLASSES),
        'scope_dimensions': list(SCOPE_DIMENSIONS),
        'matrix': {level: dict(LEVEL_MATRIX[level]) for level in LEVEL_IDS},
        'capabilities': {level: dict(LEVEL_CAPABILITIES[level]) for level in LEVEL_IDS},
        'hard_denied': dict(HARD_DENIED),
        'precedence': [
            'hard_deny', 'paused_revoked_expired', 'wait_resource', 'os_auth',
            'identity_reobservation', 'broker_scope_and_exclusions',
            'deny_over_ask_over_allow', 'most_specific_rule', 'persistent_over_temporary',
            'level_default',
        ],
        'migration': {'conversation': 'P0', 'assistant': 'P3', 'autonomous': 'P4'},
    }


class AuthorizationPolicyStore:
    """SQLite persistence for policies, temporary grants and audit entries.

    The broker owns the connection and passes it in, so policies and legacy
    grants share one transactional store and one revocation path.
    """

    def __init__(self, connection: Any, lock: Any):
        self._db = connection
        self._lock = lock

    def _transaction(self):
        # A store bound to CommandService's transaction borrows it without taking locks.
        if self._lock is None:
            if not self._db.in_transaction:
                raise AuthorizationError('La admisión requiere una transacción abierta.')
            return nullcontext()
        return self._db

    def ensure_schema(self) -> None:
        with self._lock, self._db:
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_authorization_policies (
                policy_id TEXT PRIMARY KEY, effect TEXT NOT NULL, category TEXT NOT NULL,
                scope_json TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                reason TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, expires_at REAL,
                source TEXT NOT NULL DEFAULT 'owner')''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_authorization_grants (
                grant_id TEXT PRIMARY KEY, conversation_id TEXT, live_session_id TEXT,
                effect TEXT NOT NULL, category TEXT NOT NULL, scope_json TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, expires_at REAL,
                max_uses INTEGER, used_count INTEGER NOT NULL DEFAULT 0,
                revoked_at REAL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_authorization_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL,
                conversation_id TEXT, live_session_id TEXT, level TEXT,
                effect TEXT, decision TEXT, reason_code TEXT, request_json TEXT NOT NULL,
                decision_json TEXT NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_authorization_profiles (
                profile_id TEXT PRIMARY KEY, principal_id TEXT NOT NULL DEFAULT 'owner',
                name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                preset TEXT NOT NULL, initiative TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'SAVED', scope_json TEXT NOT NULL,
                rules_json TEXT NOT NULL, limits_json TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL,
                updated_at REAL NOT NULL, accepted_at REAL, acceptance_ref TEXT,
                source TEXT NOT NULL DEFAULT 'builtin')''')
        self.seed_builtin_profiles()

    def seed_builtin_profiles(self) -> None:
        """Insert built-in profiles once; existing owner edits and status are preserved."""
        now = time.time()
        with self._null_or_lock():
            for profile in builtin_profiles():
                self._db.execute('''INSERT OR IGNORE INTO axx_authorization_profiles
                    (profile_id, principal_id, name, description, preset, initiative, status,
                     scope_json, rules_json, limits_json, revision, created_at, updated_at,
                     accepted_at, acceptance_ref, source)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (profile['profile_id'], profile['principal_id'], profile['name'],
                     profile['description'], profile['preset'], profile['initiative'],
                     profile['status'], json.dumps(profile['scope'], ensure_ascii=False),
                     json.dumps(profile['rules'], ensure_ascii=False),
                     json.dumps(profile['limits'], ensure_ascii=False), profile['revision'],
                     now, now, None, None, 'builtin'))

    def _null_or_lock(self):
        return self._lock if self._lock is not None else nullcontext()

    @staticmethod
    def _public_profile(profile: dict[str, Any], *, full: bool = True) -> dict[str, Any]:
        out = {k: profile[k] for k in (
            'profile_id', 'principal_id', 'name', 'preset', 'initiative', 'status',
            'revision', 'created_at', 'updated_at', 'accepted_at', 'acceptance_ref', 'source')}
        out['requires_owner_acceptance'] = profile['status'] != 'ACTIVE'
        out['accepted'] = profile['status'] == 'ACTIVE'
        if full:
            out.update(description=profile.get('description', ''), scope=profile['scope'],
                       rules=profile['rules'], limits=profile['limits'])
        return out

    def list_profiles(self, *, include_all: bool = True) -> list[dict[str, Any]]:
        rows = self._db.execute('SELECT * FROM axx_authorization_profiles ORDER BY created_at, profile_id').fetchall()
        out = []
        for row in rows:
            try:
                profile = profile_from_row(row)
            except AuthorizationError:
                continue
            if not include_all and profile['status'] == 'REVOKED':
                continue
            out.append(self._public_profile(profile))
        return out

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        if not isinstance(profile_id, str) or not re.fullmatch(r'[a-z0-9_-]{2,40}', profile_id):
            raise AuthorizationError('profile_id inválido.')
        row = self._db.execute('SELECT * FROM axx_authorization_profiles WHERE profile_id=?', (profile_id,)).fetchone()
        if not row:
            return None
        return self._public_profile(profile_from_row(row))

    def active_profile(self) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM axx_authorization_profiles WHERE status='ACTIVE' ORDER BY accepted_at DESC LIMIT 1").fetchone()
        if not row:
            return None
        return profile_from_row(row)

    def profile_row(self, db: Any) -> dict[str, Any] | None:
        row = db.execute("SELECT * FROM axx_authorization_profiles WHERE status='ACTIVE' ORDER BY accepted_at DESC LIMIT 1").fetchone()
        if not row:
            return None
        return profile_from_row(row)

    def save_profile_policy(self, profile_id: str, body: dict[str, Any]) -> dict[str, Any]:
        current = self.get_profile(profile_id)
        if current is None:
            raise AuthorizationError('Perfil de autorización inexistente.')
        if not isinstance(body, dict) or set(body) - {'name', 'preset', 'initiative', 'scope', 'rules', 'limits'}:
            raise AuthorizationError('Actualización de perfil inválida.')
        preset = normalize_level(body.get('preset', current['preset']))
        initiative = str(body.get('initiative', current['initiative']))
        if initiative not in ('I0', 'I1', 'I2', 'I3', 'I4'):
            raise AuthorizationError('Iniciativa inválida.')
        scope = clean_scope(body.get('scope', current['scope']))
        rules = validate_profile_rules(body.get('rules', current['rules']))
        limits = dict(current.get('limits') or {})
        if 'limits' in body:
            if not isinstance(body['limits'], dict):
                raise AuthorizationError('Límites de perfil inválidos.')
            limits.update(body['limits'])
        limits['ax_connect_reserve_percent'] = 30
        limits['auto_purchase_credits'] = False
        limits['require_owner_acceptance'] = True
        name = str(body.get('name', current['name']))[:80].strip() or current['name']
        now = time.time()
        with self._null_or_lock(), self._transaction():
            self._db.execute('''UPDATE axx_authorization_profiles SET name=?, preset=?, initiative=?,
                scope_json=?, rules_json=?, limits_json=?, revision=revision+1, updated_at=?,
                status=CASE WHEN status='ACTIVE' THEN 'SAVED' ELSE status END,
                accepted_at=CASE WHEN status='ACTIVE' THEN NULL ELSE accepted_at END,
                acceptance_ref=CASE WHEN status='ACTIVE' THEN NULL ELSE acceptance_ref END
                WHERE profile_id=?''',
                (name, preset, initiative, json.dumps(scope, ensure_ascii=False),
                 json.dumps(rules, ensure_ascii=False), json.dumps(limits, ensure_ascii=False),
                 now, profile_id))
        return self.get_profile(profile_id)

    def activate_profile(self, profile_id: str, *, owner_confirmed: bool,
                         acceptance_ref: str = 'owner-ui') -> dict[str, Any]:
        if owner_confirmed is not True:
            raise AuthorizationError('Activar una política persistente requiere aceptación explícita del propietario.')
        current = self.get_profile(profile_id)
        if current is None:
            raise AuthorizationError('Perfil de autorización inexistente.')
        ref = re.sub(r'[^A-Za-z0-9_.:-]+', '-', str(acceptance_ref or 'owner-ui'))[:80] or 'owner-ui'
        now = time.time()
        with self._null_or_lock(), self._transaction():
            self._db.execute("UPDATE axx_authorization_profiles SET status='SAVED', updated_at=? WHERE status='ACTIVE' AND profile_id!=?",
                             (now, profile_id))
            self._db.execute("UPDATE axx_authorization_profiles SET status='ACTIVE', accepted_at=?, acceptance_ref=?, updated_at=? WHERE profile_id=?",
                             (now, ref, now, profile_id))
            self._db.execute('UPDATE axx_permission_generation SET value=value+1 WHERE singleton=1')
        self.audit(level=current['preset'], conversation_id=None,
                   request={'profile_activation': profile_id},
                   decision={'decision': 'ALLOW', 'reason_code': 'OWNER_ACCEPTED_POLICY',
                             'policy_id': profile_id})
        return self.get_profile(profile_id)

    def pause_active_profile(self, reason: str = 'global_stop') -> int:
        now = time.time()
        with self._null_or_lock(), self._transaction():
            cur = self._db.execute("UPDATE axx_authorization_profiles SET status='PAUSED', updated_at=?, acceptance_ref=NULL WHERE status='ACTIVE'", (now,))
            if cur.rowcount:
                self._db.execute('UPDATE axx_permission_generation SET value=value+1 WHERE singleton=1')
        return cur.rowcount

    def resume_paused_profile(self, profile_id: str, *, owner_confirmed: bool = False) -> dict[str, Any]:
        current = self.get_profile(profile_id)
        if current is None:
            raise AuthorizationError('Perfil de autorización inexistente.')
        if current['status'] != 'PAUSED':
            raise AuthorizationError('El perfil no está pausado.')
        if owner_confirmed is not True:
            raise AuthorizationError('Reanudar una política pausada requiere acción del propietario.')
        return self.activate_profile(profile_id, owner_confirmed=True, acceptance_ref='owner-resume')

    def add_policy(self, body: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise AuthorizationError('Política inválida.')
        allowed = {'effect', 'category', 'scope', 'reason', 'expires_at', 'duration_minutes', 'enabled'}
        if set(body) - allowed:
            raise AuthorizationError('Campos de política no admitidos.')
        effect = body.get('effect', '*')
        if effect != '*' and effect not in EFFECT_CLASSES:
            raise AuthorizationError('effect de política inválido.')
        category = str(body.get('category') or '').upper()
        if category not in CATEGORIES:
            raise AuthorizationError('category de política inválida.')
        if category == 'DENY' and effect == '*':
            raise AuthorizationError('Una denegación persistente debe indicar una clase de efecto concreta.')
        scope = clean_scope(body.get('scope') or {})
        reason = str(body.get('reason') or '')[:400]
        ts = time.time() if now is None else float(now)
        expires_at = body.get('expires_at')
        if expires_at is not None:
            if type(expires_at) not in (int, float) or not math.isfinite(expires_at) or expires_at <= ts:
                raise AuthorizationError('expires_at debe ser una marca futura.')
            expires_at = float(expires_at)
        elif body.get('duration_minutes') is not None:
            minutes = body['duration_minutes']
            if type(minutes) not in (int, float) or not 1 <= minutes <= 525600:
                raise AuthorizationError('duration_minutes inválido.')
            expires_at = ts + float(minutes) * 60
        policy_id = 'pol-' + uuid.uuid4().hex[:16]
        enabled = 1 if body.get('enabled', True) is not False else 0
        with self._lock, self._db:
            self._db.execute('''INSERT INTO axx_authorization_policies
                (policy_id, effect, category, scope_json, enabled, reason, created_at, expires_at, source)
                VALUES(?,?,?,?,?,?,?,?,?)''',
                (policy_id, effect, category, json.dumps(scope, ensure_ascii=False), enabled,
                 reason, ts, expires_at, 'owner'))
        return {'policy_id': policy_id, 'effect': effect, 'category': category, 'scope': scope,
                'enabled': bool(enabled), 'reason': reason, 'created_at': ts, 'expires_at': expires_at,
                'persistent': True}

    def list_policies(self, *, include_disabled: bool = False) -> list[dict[str, Any]]:
        rows = self._db.execute('SELECT * FROM axx_authorization_policies ORDER BY created_at DESC').fetchall()
        out = []
        for row in rows:
            if not include_disabled and not row['enabled']:
                continue
            try:
                raw_scope = json.loads(row['scope_json'])
                if not isinstance(raw_scope, dict):
                    raise AuthorizationError('Alcance inválido.')
                scope = clean_scope(raw_scope)
            except (TypeError, ValueError):
                # Corrupt policy data must never broaden an allow or silently drop a deny.
                raise AuthorizationError('Alcance de autorización dañado.') from None
            out.append({'policy_id': row['policy_id'], 'effect': row['effect'], 'category': row['category'],
                        'scope': scope, 'enabled': bool(row['enabled']), 'reason': row['reason'],
                        'created_at': row['created_at'], 'expires_at': row['expires_at'],
                        'source': row['source'], 'persistent': True})
        return out

    def remove_policy(self, policy_id: str) -> bool:
        if not isinstance(policy_id, str) or not policy_id.startswith('pol-'):
            raise AuthorizationError('policy_id inválido.')
        with self._lock, self._db:
            cur = self._db.execute('DELETE FROM axx_authorization_policies WHERE policy_id=?', (policy_id,))
        return cur.rowcount > 0

    def add_grant(self, body: dict[str, Any], *, conversation_id: str | None = None,
                  now: float | None = None) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise AuthorizationError('Concesión inválida.')
        allowed = {'effect', 'scope', 'reason', 'duration_minutes', 'expires_at', 'max_uses',
                   'category', 'live_session_id', 'one_use'}
        if set(body) - allowed:
            raise AuthorizationError('Campos de concesión no admitidos.')
        effect = body.get('effect', '*')
        if effect != '*' and effect not in EFFECT_CLASSES:
            raise AuthorizationError('effect de concesión inválido.')
        scope = clean_scope(body.get('scope') or {})
        ts = time.time() if now is None else float(now)
        minutes = body.get('duration_minutes', 15)
        if type(minutes) not in (int, float) or not 1 <= minutes <= MAX_GRANT_MINUTES:
            raise AuthorizationError('duration_minutes debe estar entre 1 y 720.')
        expires_at = ts + float(minutes) * 60
        if body.get('expires_at') is not None:
            if type(body['expires_at']) not in (int, float) or not ts < body['expires_at'] <= ts + MAX_GRANT_MINUTES * 60:
                raise AuthorizationError('expires_at de concesión inválido.')
            expires_at = float(body['expires_at'])
        if body.get('one_use') is True:
            category = 'ALLOW_SCOPED'
            max_uses = 1
        else:
            category = str(body.get('category') or 'ALLOW_SCOPED').upper()
            if category not in ('ALLOW_SCOPED', 'ALLOW_PERSISTENT', 'ASK_ONCE', 'ASK_EACH', 'DENY'):
                raise AuthorizationError('category de concesión inválida.')
            max_uses = body.get('max_uses')
            if max_uses is not None and (type(max_uses) is not int or not 1 <= max_uses <= 10000):
                raise AuthorizationError('max_uses inválido.')
        grant_id = 'grt-' + uuid.uuid4().hex[:16]
        live_session_id = body.get('live_session_id')
        for identifier in (conversation_id, live_session_id):
            if identifier is not None and (not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 160):
                raise AuthorizationError('Identificador de concesión inválido.')
        reason = str(body.get('reason') or 'Concesión temporal del propietario.')[:400]
        with self._lock, self._db:
            self._db.execute('''INSERT INTO axx_authorization_grants
                (grant_id, conversation_id, live_session_id, effect, category, scope_json, reason,
                 created_at, expires_at, max_uses, used_count, revoked_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,0,NULL)''',
                (grant_id, conversation_id, live_session_id, effect, category,
                 json.dumps(scope, ensure_ascii=False), reason, ts, expires_at, max_uses))
        return {'grant_id': grant_id, 'conversation_id': conversation_id,
                'live_session_id': live_session_id, 'effect': effect, 'category': category,
                'scope': scope, 'reason': reason, 'created_at': ts, 'expires_at': expires_at,
                'max_uses': max_uses, 'used_count': 0, 'temporary': True}

    def active_grants(self, *, conversation_id: str | None = None, live_session_id: str | None = None,
                      now: float | None = None) -> list[dict[str, Any]]:
        ts = time.time() if now is None else float(now)
        rows = self._db.execute('SELECT * FROM axx_authorization_grants WHERE revoked_at IS NULL').fetchall()
        out = []
        for row in rows:
            if not (type(row['expires_at']) in (int, float) and row['created_at'] <= ts < row['expires_at']
                    <= row['created_at'] + MAX_GRANT_MINUTES * 60):
                continue
            if row['max_uses'] is not None and row['used_count'] >= row['max_uses']:
                continue
            if conversation_id is not None and row['conversation_id'] not in (None, conversation_id):
                continue
            if row['live_session_id'] is not None and row['live_session_id'] != live_session_id:
                continue
            try:
                raw_scope = json.loads(row['scope_json'])
                if not isinstance(raw_scope, dict):
                    raise AuthorizationError('Alcance inválido.')
                scope = clean_scope(raw_scope)
            except (TypeError, ValueError):
                # Corrupt policy data must never broaden an allow or silently drop a deny.
                raise AuthorizationError('Alcance de autorización dañado.') from None
            out.append({'grant_id': row['grant_id'], 'conversation_id': row['conversation_id'],
                        'live_session_id': row['live_session_id'], 'effect': row['effect'],
                        'category': row['category'], 'scope': scope, 'reason': row['reason'],
                        'created_at': row['created_at'], 'expires_at': row['expires_at'],
                        'max_uses': row['max_uses'], 'used_count': row['used_count'],
                        'revoked_at': row['revoked_at'], 'temporary': True})
        return out

    def consume_grant(self, grant_id: str) -> bool:
        """Claim one use under the caller's admission transaction when provided."""
        with self._lock or nullcontext(), self._transaction():
            now = time.time()
            cur = self._db.execute("""UPDATE axx_authorization_grants SET used_count=used_count+1
                WHERE grant_id=? AND revoked_at IS NULL AND created_at<=? AND expires_at>?
                AND (max_uses IS NULL OR used_count<max_uses)""", (grant_id, now, now))
            return cur.rowcount == 1

    def revoke_grant(self, grant_id: str) -> bool:
        if not isinstance(grant_id, str) or not grant_id.startswith('grt-'):
            raise AuthorizationError('grant_id inválido.')
        with self._lock, self._db:
            cur = self._db.execute('UPDATE axx_authorization_grants SET revoked_at=? WHERE grant_id=? AND revoked_at IS NULL',
                                   (time.time(), grant_id))
        return cur.rowcount > 0

    def revoke_all_grants(self, *, live_session_id: str | None = None) -> int:
        with self._lock, self._db:
            if live_session_id:
                cur = self._db.execute('UPDATE axx_authorization_grants SET revoked_at=? WHERE revoked_at IS NULL AND live_session_id=?',
                                       (time.time(), live_session_id))
            else:
                cur = self._db.execute('UPDATE axx_authorization_grants SET revoked_at=? WHERE revoked_at IS NULL',
                                       (time.time(),))
        return cur.rowcount

    def audit(self, *, level: str, request: dict[str, Any], decision: dict[str, Any],
              conversation_id: str | None = None, live_session_id: str | None = None) -> None:
        # Persist metadata only. Requests may contain dictated text, credentials or target titles.
        request = {k: request[k] for k in ('effect',) if request.get(k) in EFFECT_CLASSES}
        decision = {k: decision[k] for k in ('decision', 'reason_code', 'decision_id',
                    'permission_generation', 'category', 'level', 'grant_consumed',
                    'revoked_modes', 'revoked_grants', 'grant_id', 'policy_id') if k in decision}
        with self._lock or nullcontext(), self._transaction():
            self._db.execute('''INSERT INTO axx_authorization_audit
                (at, conversation_id, live_session_id, level, effect, decision, reason_code,
                 request_json, decision_json) VALUES(?,?,?,?,?,?,?,?,?)''',
                (time.time(), conversation_id, live_session_id, level,
                 str(request.get('effect') or '')[:80] if isinstance(request, dict) else '',
                 str(decision.get('decision') or '')[:80], str(decision.get('reason_code') or '')[:120],
                 json.dumps(request, ensure_ascii=False)[:8000],
                 json.dumps(decision, ensure_ascii=False)[:8000]))

    def audit_entries(self, *, limit: int = 100, conversation_id: str | None = None) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        if conversation_id:
            rows = self._db.execute('SELECT * FROM axx_authorization_audit WHERE conversation_id=? ORDER BY id DESC LIMIT ?',
                                    (conversation_id, limit)).fetchall()
        else:
            rows = self._db.execute('SELECT * FROM axx_authorization_audit ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        out = []
        for row in reversed(rows):
            try:
                request = json.loads(row['request_json'])
                decision = json.loads(row['decision_json'])
            except ValueError:
                request, decision = {}, {}
            out.append({'id': row['id'], 'at': row['at'], 'conversation_id': row['conversation_id'],
                        'live_session_id': row['live_session_id'], 'level': row['level'],
                        'effect': row['effect'], 'decision': row['decision'],
                        'reason_code': row['reason_code'], 'request': request, 'result': decision})
        return out
