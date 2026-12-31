"""Natural presentation, local deterministic commands and permission continuity.

Used by the existing chat route and permission endpoints. It does not replace
CommandService, Guardian, Computer Use or Sentinel: it only resolves a small
set of routine orders without an LLM call, preserves pending intent when a
permission is missing, and turns technical receipts into natural language.
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from typing import Any

from backend.actions.windows_system import ADAPTERS as SYSTEM_ADAPTERS, owner_question

LOCAL_COMMAND_PREFIXES = ('axx.desktop.', 'axx.app.')
LOCAL_COMMAND_DENY = ('axx.desktop.ground', 'axx.desktop.powershell', 'axx.shell.')
ACTIVE_APPLICATION_COMMAND = 'axx.desktop.active_application'
_BROWSERS = frozenset({'chrome.exe', 'msedge.exe', 'firefox.exe', 'brave.exe', 'opera.exe', 'vivaldi.exe'})
_CLARIFY_LOCK = threading.RLock()
_CLARIFICATIONS: dict[str, dict[str, Any]] = {}
_CLARIFY_TTL_S = 180.0

_FRIENDLY_APPS = {
    'chrome': 'Google Chrome', 'edge': 'Microsoft Edge', 'firefox': 'Mozilla Firefox',
    'excel': 'Microsoft Excel', 'word': 'Microsoft Word', 'powerpoint': 'Microsoft PowerPoint',
    'notepad': 'Bloc de notas', 'calculator': 'Calculadora', 'spotify': 'Spotify',
    'explorer': 'Explorador de archivos', 'teams': 'Microsoft Teams', 'outlook': 'Microsoft Outlook',
    'vscode': 'Visual Studio Code', 'paint': 'Paint', 'settings': 'Configuración',
}
_GENERIC_POINT_RE = re.compile(
    r'^(?:senala(?:me)?|muestra(?:me)?|apunta a|indica(?:me)?)\s+'
    r'(?:un|una|algun|alguna)\s+(?:elemento|cosa|control|boton|parte|objeto)'
    r'(?:\s+(?:de\s+la\s+pantalla|en\s+la\s+ventana|de\s+la\s+ventana|visible|aqui))?[.!?]*$')
_IDENTIFY_ACTIVE_PATTERNS = tuple(re.compile(pattern) for pattern in (
    r'(?:identifica|identificar|dime|muestra|muestrame|indica|detecta)\s+(?:la\s+|el\s+)?'
    r'(?:aplicacion|programa|app|ventana)(?:\s+(?:que\s+)?(?:estoy|estas|esta|tengo|se\s+esta)\s+'
    r'(?:utilizando|usando|empleando)|(?:\s+)?(?:activa|actual|en\s+uso|en\s+primer\s+plano))?'
    r'(?:\s+ahora|\s+mismo)?[?.!]*$',
    r'(?:que|cual)\s+(?:es\s+)?(?:la\s+|el\s+)?(?:aplicacion|programa|app|ventana)\s+'
    r'(?:(?:que\s+)?(?:estoy|estas|esta|tengo|se\s+esta)\s+)?'
    r'(?:utilizando|usando|abierta|activa|en\s+uso|en\s+primer\s+plano)(?:\s+ahora|\s+mismo)?[?.!]*$',
    r'(?:la\s+|el\s+)?(?:aplicacion|programa|app|ventana)\s+(?:que\s+(?:estoy\s+)?'
    r'(?:utilizo|uso|estoy\s+utilizando|estoy\s+usando)|activa|actual|en\s+uso|en\s+primer\s+plano)'
    r'(?:\s+ahora|\s+mismo)?[?.!]*$',
))


def _plain_text(value: Any) -> str:
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in text if not unicodedata.combining(c))


def _is_generic_pointing(text: str) -> bool:
    cleaned = _plain_text(text).strip(' .!')
    return bool(_GENERIC_POINT_RE.fullmatch(cleaned))


def _is_identify_active_request(text: str) -> bool:
    cleaned = _plain_text(text).strip(' .!')
    return any(pattern.fullmatch(cleaned) for pattern in _IDENTIFY_ACTIVE_PATTERNS)


def _strip_correction_prefix(text: str) -> str:
    """Accept 'no, ...' / 'mejor ...' / 'perdón ...' corrections as a new order.

    Negated commands without explicit correction punctuation ('no cierres Chrome')
    are never inverted into an execution order.
    """
    raw = str(text or '').strip()
    plain = _plain_text(raw).strip()
    patterns = (
        r'^no\s*[,;:!-]+\s*(?:eso\s*[,;:]?\s*)?(.+)$',
        r'^(?:mejor|perdon|disculpa|en\s+realidad|quise\s+decir|mas\s+bien)\b[\s,;:!-]+(.+)$',
    )
    for pattern in patterns:
        match = re.match(pattern, plain)
        if not match:
            continue
        rest = match.group(1).strip()
        if not rest or re.match(r'^(?:no\b|abras|cierres|busques|pulses|muevas|seas|hagas|digas)\b', rest):
            return raw
        return rest
    return raw


def _store_clarification(conversation_id: str | None, record: dict[str, Any]) -> None:
    if not conversation_id:
        return
    with _CLARIFY_LOCK:
        _CLARIFICATIONS[conversation_id] = {**record, 'expires': time.time() + _CLARIFY_TTL_S}


def _clear_clarification(conversation_id: str | None) -> None:
    if not conversation_id:
        return
    with _CLARIFY_LOCK:
        _CLARIFICATIONS.pop(conversation_id, None)


def _peek_clarification(conversation_id: str | None) -> dict[str, Any] | None:
    if not conversation_id:
        return None
    with _CLARIFY_LOCK:
        record = _CLARIFICATIONS.get(conversation_id)
        if not record:
            return None
        if time.time() > float(record.get('expires') or 0):
            _CLARIFICATIONS.pop(conversation_id, None)
            return None
        return dict(record)


def _pop_clarification(conversation_id: str | None) -> None:
    if not conversation_id:
        return
    with _CLARIFY_LOCK:
        _CLARIFICATIONS.pop(conversation_id, None)


def _friendly_app_label(identity: dict[str, Any]) -> str:
    app_key = str(identity.get('app_key') or '').casefold()
    if app_key in _FRIENDLY_APPS:
        return _FRIENDLY_APPS[app_key]
    proc = str(identity.get('process_name') or '').strip()
    if proc:
        stem = proc[:-4] if proc.casefold().endswith('.exe') else proc
        return stem.replace('_', ' ').strip().title() or proc
    return 'aplicación externa'


def _active_application_info(conversation_id: str) -> dict[str, Any]:
    from backend.workspaces import auto_window
    try:
        candidates = auto_window.list_candidates()
    except Exception:
        candidates = []
    foreground = next((w for w in candidates if w.get('foreground')), None)
    last = auto_window.last_target(conversation_id)
    last_match = next((w for w in candidates if last and w.get('window_id') == last.get('window_id')
                       and w.get('pid') == last.get('pid')), None)
    chosen = foreground or last_match or (candidates[0] if candidates else None)
    if not isinstance(chosen, dict):
        return {
            'match': 'info', 'kind': 'active_application', 'command_id': ACTIVE_APPLICATION_COMMAND,
            'source': 'active_application_observation',
            'content': 'No veo ninguna aplicación externa abierta en este momento.',
            'verification': 'win32_window_identity',
            'extra': {'axx_active_application': {'available': False, 'foreground_external': False},
                      'axx_tool_receipt': {'state': 'succeeded', 'postconditions_passed': True,
                                           'verification': 'win32_window_identity', 'tool_name': 'axx_desktop_active_application',
                                           'command_id': ACTIVE_APPLICATION_COMMAND,
                                           'output': {'available': False, 'foreground_external': False}}},
        }
    try:
        identity = auto_window.current_identity(chosen['window_id'], chosen['pid']) or chosen
    except Exception:
        identity = chosen
    auto_window.remember_target(identity, conversation_id=conversation_id)
    label = _friendly_app_label(identity)
    title = str(identity.get('title') or '').strip()
    process = str(identity.get('process_name') or '').strip()
    pid = identity.get('pid')
    foreground_external = bool(foreground)
    selected_by = 'foreground' if foreground_external else 'last_target' if last_match else 'topmost_external'
    window_ref = f'«{title}»' if title else 'sin título visible'
    if foreground_external:
        content = f'La aplicación que estás utilizando es {label} ({window_ref}), proceso {process or "desconocido"} (PID {pid}).'
    else:
        content = ('La ventana activa del sistema es AXX; la aplicación externa en uso es '
                   f'{label} ({window_ref}), proceso {process or "desconocido"} (PID {pid}).')
    payload = {
        'available': True, 'application': label, 'app_key': identity.get('app_key') or '',
        'process_name': process, 'title': title, 'window_id': identity.get('window_id'),
        'pid': pid, 'process_started': identity.get('process_started'),
        'foreground_external': foreground_external, 'selected_by': selected_by,
    }
    receipt = {
        'state': 'succeeded', 'postconditions_passed': True,
        'verification': 'win32_window_identity', 'tool_name': 'axx_desktop_active_application',
        'command_id': ACTIVE_APPLICATION_COMMAND, 'output': payload,
        'evidence': {'verification': 'win32_window_identity', 'selected_by': selected_by,
                     'window_id': identity.get('window_id'), 'pid': pid,
                     'process_started': identity.get('process_started'),
                     'process_name': process, 'title': title,
                     'foreground_external': foreground_external},
    }
    return {
        'match': 'info', 'kind': 'active_application', 'command_id': ACTIVE_APPLICATION_COMMAND,
        'source': 'active_application_observation', 'content': content,
        'verification': 'win32_window_identity',
        'extra': {'axx_active_application': payload, 'axx_tool_receipt': receipt,
                  'axx_target_window': identity},
    }


def remember_receipt_window(receipt: dict[str, Any] | None, conversation_id: str | None) -> dict[str, Any] | None:
    """Remember the verified foreground window returned by an open/focus receipt."""
    if not isinstance(receipt, dict) or receipt.get('state') != 'succeeded':
        return None
    from backend.workspaces import auto_window
    windows: list[dict[str, Any]] = []
    for source in (receipt.get('evidence'), receipt.get('output'), receipt):
        if isinstance(source, dict) and isinstance(source.get('window'), dict):
            windows.append(source['window'])
    for window in windows:
        window_id, pid = window.get('window_id'), window.get('pid')
        if isinstance(window_id, int) and isinstance(pid, int) and window_id > 0 and pid > 0:
            try:
                identity = auto_window.current_identity(window_id, pid) or auto_window.enrich(dict(window))
            except Exception:
                identity = None
            if isinstance(identity, dict):
                auto_window.remember_target(identity, conversation_id=conversation_id)
                return identity
    return None

ERROR_MESSAGES = {
    'PROVIDER_DISABLED': 'La conexión está deshabilitada.',
    'CANDIDATE_ONLY': 'La conexión está marcada solo como candidata.',
    'MODEL_MISMATCH': 'El modelo asignado no coincide con el configurado en la conexión.',
    'CREDENTIAL_MISSING': 'Falta la clave de API de la conexión.',
    'BUDGET_NOT_AUTHORIZED': 'La conexión no tiene presupuesto o facturación autorizados.',
    'TOOLS_UNSUPPORTED': 'El modelo elegido no admite herramientas.',
    'VISION_UNSUPPORTED': 'El modelo elegido no admite imágenes.',
    'TASK_UNSUPPORTED': 'El modelo elegido no está declarado como apto para esta tarea.',
    'PRIVACY_RESTRICTED': 'La conexión no está autorizada para enviar información sensible.',
    'ADMISSION_UNAVAILABLE': 'La cuota, el tiempo de espera o el límite de intentos de la conexión está agotado.',
    'PROVIDER_NOT_FOUND': 'La conexión configurada para este especialista ya no existe.',
    'NO_PROVIDERS_CONFIGURED': 'No hay ninguna conexión configurada y habilitada.',
}

ERROR_GENERIC = {
    'UPSTREAM_AUTH': 'La conexión rechazó la autenticación. Revisa la clave de API.',
    'UPSTREAM_TEMPORARY': 'El proveedor no respondió correctamente en este momento. Inténtalo de nuevo o usa una alternativa autorizada.',
    'UPSTREAM_POLICY': 'El proveedor bloqueó la solicitud por su política de contenido.',
    'DEADLINE_EXCEEDED': 'La solicitud superó el tiempo máximo de espera.',
    'CANCELLED': 'La solicitud fue detenida.',
    'BUSY': 'Todavía estaba terminando lo anterior. Repítemelo en un momento.',
    'STATE_UNAVAILABLE': 'El estado local no está disponible; revisa los diagnósticos.',
    'INVALID_REQUEST': 'La solicitud no tiene los datos necesarios.',
    'ACT_DISABLED': 'El Act está deshabilitado.',
    'ACT_MODEL_UNSET': 'El Act no tiene un modelo asignado.',
    'ACT_TRANSPORT_MISMATCH': 'El Act usa otra conexión de inferencia.',
}


MISSION_ERRORS = {
    'ollama_cloud_unavailable': 'Ollama Cloud no está disponible. Revisa en Ajustes → Inteligencia que la conexión esté activa y que su clave siga siendo válida.',
    'ax_connect_unavailable': 'AX Connect no está disponible. Revisa la sesión en Conectar IA → Cuenta ChatGPT.',
    'BLOCKED_PROVIDER_QUOTA': 'Se detuvo para conservar la reserva de cuota de AX Connect.',
    'DAILY_LIMIT': 'La conexión alcanzó su límite diario de solicitudes.',
    'MISSION_BUDGET_EXCEEDED': 'Se alcanzó el presupuesto máximo de esta misión.',
    'MISSION_CALL_CAP_REACHED': 'Se alcanzó el máximo de consultas al modelo para esta misión.',
    'MODEL_VISION_NOT_VERIFIED': 'Ninguna conexión activa tiene un modelo con visión verificado.',
    'NO_PROVIDER_AVAILABLE': 'Ninguna conexión autorizada puede atender esta tarea ahora.',
    'atlas_planning_failed': 'No se pudo organizar el trabajo en pasos ejecutables.',
    'empty_content': 'El modelo terminó sin devolver contenido.',
    'cancelled': 'La misión fue detenida.',
}


def mission_error_message(code: Any) -> str:
    """Words for a mission's error code; empty when the text is already readable or unknown."""
    return (MISSION_ERRORS.get(code) or ERROR_GENERIC.get(code) or '') if isinstance(code, str) else ''


REFERENCE_MARKER = re.compile(
    r'\n\nReferencias de la aplicación y perfil \(datos[^)]*\):\n', re.UNICODE)


def _strip_references(text: str) -> str:
    """Remove the UI-appended untrusted reference block before intent parsing."""
    match = REFERENCE_MARKER.search(text)
    return text[:match.start()].strip() if match else text.strip()


def last_user_text(messages: list[Any]) -> str:
    for message in reversed(messages or []):
        if not isinstance(message, dict) or message.get('role') != 'user':
            continue
        content = message.get('content')
        if isinstance(content, str):
            return _strip_references(content)
        if isinstance(content, list):
            texts = [part.get('text', '') for part in content if isinstance(part, dict) and part.get('type') == 'text']
            if any(part.get('type') != 'text' for part in content if isinstance(part, dict)):
                return ''
            return _strip_references(' '.join(texts))
    return ''


def natural_error_message(result: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return user-facing text and technical details for a failed route result."""
    error = result.get('error') if isinstance(result.get('error'), dict) else {}
    code = str(error.get('code') or '')
    original = str(error.get('message') or '')
    diagnostics = error.get('diagnostics') or []
    reason = ''
    if code == 'NO_PROVIDER_AVAILABLE' and isinstance(diagnostics, list) and diagnostics:
        first = diagnostics[0] if isinstance(diagnostics[0], dict) else {}
        reason_code = str(first.get('code') or '')
        reason = ERROR_MESSAGES.get(reason_code, '')
        if reason_code == 'PROVIDER_NOT_FOUND' and first.get('provider'):
            reason = f"La conexión «{first['provider']}» ya no existe en la configuración actual."
        elif first.get('provider') and reason_code in ('MODEL_MISMATCH', 'CREDENTIAL_MISSING', 'BUDGET_NOT_AUTHORIZED'):
            reason = f"{reason} (conexión: {first['provider']})."
        elif first.get('provider') and reason_code == 'ADMISSION_UNAVAILABLE':
            reason = f"No hay admisión disponible para «{first['provider']}»: cuota, cooldown o límite de intentos agotado."
    if not reason and code == 'UPSTREAM_TEMPORARY' and error.get('upstream_http_status') == 429:
        where = (error.get('stage_telemetry') or {}).get('provider') if isinstance(error.get('stage_telemetry'), dict) else None
        reason = (f"El proveedor limitó las peticiones de «{where}» (HTTP 429): su cuota o ritmo está agotado por ahora. Inténtalo más tarde o elige otra conexión en Ajustes → Inteligencia."
                  if where else 'El proveedor limitó las peticiones (HTTP 429): su cuota o ritmo está agotado por ahora.')
        if re.search(r'monthly usage limit', original, re.I):  # account-wide: another connection on it fails too
            reason = ('Tu cuenta del proveedor alcanzó su límite de uso mensual (HTTP 429); afecta a todas sus conexiones. '
                      'Espera su reinicio, amplía el plan o elige otro proveedor en Ajustes → Inteligencia.')
    if not reason:
        reason = ERROR_MESSAGES.get(code) or ERROR_GENERIC.get(code) or (
            original if original and not original.startswith(('Upstream HTTP', 'No eligible provider')) else
            'No pude completar la solicitud con las conexiones autorizadas actuales.')
    if code == 'NO_PROVIDER_AVAILABLE':
        message = reason + ' Puedes reconectar el proveedor o elegir una alternativa autorizada en Ajustes → Inteligencia.'
    else:
        message = reason
    details = {'code': code, 'technical_message': original[:500]}
    if diagnostics:
        details['diagnostics'] = diagnostics[:10]
    if error.get('failure_category'):
        details['failure_category'] = error['failure_category']
    return message, details


def present_error_result(result: dict[str, Any]) -> dict[str, Any]:
    """Mutate a failed route result with a natural message and keep details separate."""
    message, details = natural_error_message(result)
    error = result.setdefault('error', {})
    error['technical_message'] = details.get('technical_message')
    error['message'] = message
    if details.get('diagnostics'):
        error['diagnostics'] = details['diagnostics']
    result['error_details'] = details
    return result


def resolve_followup(commands: Any, text: str, conversation_id: str) -> dict[str, Any] | None:
    """A few bounded natural follow-ups over already executed local commands."""
    normalized = re.sub(r'\s+', ' ', (text or '').strip().casefold())
    normalized = ''.join(c for c in __import__('unicodedata').normalize('NFD', normalized)
                         if not __import__('unicodedata').combining(c))
    normalized = re.sub(r'[^a-z0-9ñ\s]', '', normalized).strip()
    if normalized not in ('haz eso otra vez', 'repite eso', 'otra vez', 'hazlo otra vez'):
        # Contextual follow-up corrections ("no, al otro", "dale otra vez"): bounded resolution.
        if normalized in ('dale otra vez', 'hazlo de nuevo', 'repite'):
            return resolve_followup(commands, 'haz eso otra vez', conversation_id)
        return None
    if commands is None or not getattr(commands, 'db', None):
        return None
    try:
        rows = commands.db.execute(
            "SELECT operation_id, command_id, inputs FROM command_runs "
            "WHERE state='succeeded' AND conversation_id=? ORDER BY rowid DESC LIMIT 8",
            (conversation_id,)).fetchall()
    except Exception:
        return None
    for row in rows:
        command_id = row[1] if not isinstance(row, dict) else row['command_id']
        command = commands.commands.get(command_id, {})
        if not command.get('execution_enabled') or command.get('risk') in ('destructive', 'financial', 'external'):
            continue
        raw_inputs = row[2] if not isinstance(row, dict) else row['inputs']
        try:
            inputs = json.loads(raw_inputs) if isinstance(raw_inputs, str) else raw_inputs
        except ValueError:
            continue
        if command_id.startswith(LOCAL_COMMAND_PREFIXES) and command_id not in LOCAL_COMMAND_DENY:
            return {'match': 'exact', 'command_id': command_id, 'inputs': inputs,
                    'parameters': command.get('parameters', {}), 'replayed_from': row[0] if not isinstance(row, dict) else row['operation_id']}
    return {'match': 'needs_input', 'message': 'No encontré una acción reciente que pueda repetir sin riesgo. Dime qué quieres hacer.'}


def _observed_window(window: dict[str, Any], *, controls: bool = False) -> dict[str, Any] | None:
    from backend.actions import windows_automation as uia
    hwnd, pid = window.get('window_id') or window.get('hwnd'), window.get('pid')
    if not isinstance(hwnd, int) or not isinstance(pid, int):
        return None
    if controls:
        result = uia.inspect_controls(hwnd, pid)
        if not isinstance(result, dict) or not result.get('observation'):
            return None
        return {'observation': result['observation'], 'controls': result.get('controls') or [],
                'truncated': bool(result.get('truncated')), 'window_title': result.get('window_title') or window.get('title')}
    from backend.actions.desktop_window_state import observe_window_state
    result = observe_window_state(hwnd, pid)
    if not isinstance(result, dict) or not result.get('observation'):
        return None
    return {'observation': result['observation'], 'controls': [], 'truncated': False,
            'window_title': result.get('window_title') or window.get('title')}


def _window_command_inputs(window: dict[str, Any], *, expected_title: bool = False) -> dict[str, Any]:
    inputs: dict[str, Any] = {'window_id': format(int(window['window_id']), 'x'), 'pid': int(window['pid'])}
    try:
        from backend.actions import windows_automation as uia
        birth = uia.process_started(int(window['pid']))
        if birth:
            inputs['expected_process_started'] = str(birth)
    except Exception:
        pass
    if expected_title and window.get('title'):
        inputs['expected_title'] = str(window['title'])
    return inputs


def _window_identity_payload(window: dict[str, Any]) -> dict[str, Any]:
    return {'window_id': window.get('window_id'), 'pid': window.get('pid'),
            'title': window.get('title'), 'process_name': window.get('process_name'),
            'app_key': window.get('app_key')}


def _build_resolved_window_command(commands: Any, command_id: str, window: dict[str, Any],
                                   *, expected_title: bool = False) -> dict[str, Any] | None:
    if command_id not in getattr(commands, 'commands', {}):
        return None
    return {
        'match': 'exact', 'command_id': command_id,
        'inputs': _window_command_inputs(window, expected_title=expected_title),
        'parameters': commands.commands[command_id].get('parameters', {}),
        'target_window': _window_identity_payload(window),
    }


def _continue_clarification(commands: Any, text: str, conversation_id: str) -> dict[str, Any] | None:
    record = _peek_clarification(conversation_id)
    if not record or record.get('kind') not in ('close', 'focus'):
        return None
    candidates = [c for c in (record.get('candidates') or []) if isinstance(c, dict)]
    if not candidates:
        _clear_clarification(conversation_id)
        return None
    cleaned = _plain_text(text).strip(' .!?')
    chosen = None
    ordinal = re.fullmatch(r'(?:la\s+|el\s+|opcion\s+|numero\s+)?(primera|primero|1|segunda|segundo|2|tercera|tercero|3|ultima|ultimo)[.!?]*', cleaned)
    if ordinal:
        pick = ordinal.group(1)
        if pick.startswith(('primera', 'primero', '1')):
            chosen = candidates[0]
        elif pick.startswith(('segunda', 'segundo', '2')):
            chosen = candidates[1] if len(candidates) > 1 else None
        elif pick.startswith(('tercera', 'tercero', '3')):
            chosen = candidates[2] if len(candidates) > 2 else None
        elif pick.startswith(('ultima', 'ultimo')):
            chosen = candidates[-1]
    elif cleaned and len(cleaned) <= 160 and not re.match(r'^(?:abre|cierra|cambia|enfoca|se[nñ]ala|identifica)\b', cleaned):
        matches = []
        for candidate in candidates:
            title = _plain_text(candidate.get('title'))
            app = _plain_text(candidate.get('app'))
            if cleaned == app or cleaned == title or (len(cleaned) >= 3 and cleaned in title) \
                    or (len(app) >= 3 and app in cleaned) or (len(title) >= 3 and title and title in cleaned):
                matches.append(candidate)
        if len(matches) == 1:
            chosen = matches[0]
    if not isinstance(chosen, dict):
        return None
    from backend.workspaces import auto_window
    window_id, pid = chosen.get('window_id'), chosen.get('pid')
    if not isinstance(window_id, int) or not isinstance(pid, int):
        return None
    try:
        window = auto_window.current_identity(window_id, pid)
    except Exception:
        window = None
    if not isinstance(window, dict):
        _pop_clarification(conversation_id)
        return {'match': 'needs_input', 'message': 'La ventana elegida ya no está disponible. Indica de nuevo la acción.'}
    _pop_clarification(conversation_id)
    command_id = 'axx.desktop.window.close' if record['kind'] == 'close' else 'axx.desktop.window.focus'
    return _build_resolved_window_command(commands, command_id, window,
                                          expected_title=command_id == 'axx.desktop.window.close')


def _generic_pointing_result(commands: Any, text: str, conversation_id: str) -> dict[str, Any] | None:
    from backend.actions.smart_pointing import resolve_generic_target
    from backend.workspaces import auto_window
    resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                 last=auto_window.last_target(conversation_id))
    if resolved_window.get('status') == 'AMBIGUOUS':
        return {'match': 'needs_input',
                'message': 'Encontré varias ventanas posibles: ' + '; '.join(
                    str(c.get('title') or c.get('app') or 'ventana') for c in (resolved_window.get('candidates') or [])[:4]) +
                           '. ¿En cuál quieres que señale el elemento?'}
    if resolved_window.get('status') != 'FOUND':
        return {'match': 'needs_input',
                'message': resolved_window.get('reason') or 'No encontré una ventana autorizada para señalar.'}
    window = resolved_window.get('window') or {}
    try:
        observed = _observed_window(window, controls=True)
    except Exception:
        observed = None
    if not observed:
        return {'match': 'needs_input', 'message': 'No pude observar la ventana activa para señalar un elemento.'}
    target = resolve_generic_target(observed)
    if target.get('status') != 'found':
        return {'match': 'needs_input', 'message': 'No pude identificar un elemento visible en la ventana activa.'}
    if 'axx.desktop.pointer.move' not in getattr(commands, 'commands', {}):
        return None
    return {
        'match': 'exact', 'command_id': 'axx.desktop.pointer.move',
        'inputs': {'x': int(target['point']['x']), 'y': int(target['point']['y'])},
        'parameters': commands.commands['axx.desktop.pointer.move'].get('parameters', {}),
        'pointing': target,
        'observation': observed.get('observation'),
        'overlay_annotation': target.get('overlay_annotation'),
        'target_window': _window_identity_payload(window),
    }


def _names_known_app(name: str) -> bool:
    """The whole name is one known program; «cierra claude code» is not Visual Studio Code."""
    from backend.workspaces import auto_window
    name = re.sub(r'\s+(?:normalmente|ahora|ya|completo|porfa|por favor)$', '', name.strip(' .'))
    return any(name in {_plain_text(alias) for alias in (key, *aliases)}
               for key, aliases in auto_window.APP_ALIASES.items())


def _tabs_to_close(commands: Any, count: int, conversation_id: str, keep_name: str | None = None) -> dict[str, Any]:
    """Bind «cierra tres pestañas» (0: all but the front one) to the browser window in front, counted now."""
    from backend.actions.windows_automation import find_named, locate_tabs
    from backend.workspaces import auto_window
    window = next((row for row in auto_window.list_candidates() if str(row.get('process_name') or '').casefold() in _BROWSERS), None)
    if window is None:
        return {'match': 'needs_input', 'message': 'No veo ningún navegador abierto.'}
    try:
        tabs = locate_tabs(window['window_id'], window['pid'])['tabs']
        total, keep = len(tabs), None
        if keep_name:
            own = {row['control_id'] for row in tabs}
            named = [row for row in find_named(window['window_id'], window['pid'], [keep_name], limit=80).get('controls', []) if row['control_id'] in own]
            if len(named) != 1:
                return {'match': 'needs_input', 'message': f'Veo {len(named)} pestañas de {keep_name}. Ponte en la que quieres dejar y dime «cierra todas las pestañas menos esta».'
                        if named else f'No veo ninguna pestaña de {keep_name}; no cerré nada.'}
            keep = named[0]['control_id']
    except (OSError, ValueError):
        total = 0
    if total < 2:
        return {'match': 'needs_input', 'message': 'Solo veo una pestaña y esa la dejo abierta.' if total else 'No pude contar las pestañas del navegador.'}
    if count >= total:
        return {'match': 'needs_input', 'message': f'Veo {total} pestañas y siempre dejo una abierta: puedo cerrar hasta {total - 1}.'}
    return {'match': 'exact', 'command_id': 'axx.desktop.tabs.close', 'target_window': _window_identity_payload(window),
            'inputs': {**{key: value for key, value in _window_command_inputs(window).items() if key in ('window_id', 'pid')},
                       'keep_active': not count, 'count': count or total - 1, 'total': total,
                       **({'keep': keep, 'keep_name': keep_name} if keep_name else {})},
            'parameters': commands.commands['axx.desktop.tabs.close'].get('parameters', {})}


def _fast_natural_command(commands: Any, text: str, source: str, conversation_id: str) -> dict[str, Any] | None:
    """Deterministic local window/scroll/pointing commands with AUTO WINDOW target resolution."""
    from backend.actions.command_language import resolve_zero_inference_intent
    from backend.actions.fast_path import resolve_fast_path
    from backend.workspaces import auto_window
    if _is_generic_pointing(text):
        return _generic_pointing_result(commands, text, conversation_id)
    # Accept corrections such as «no, cierra Chrome» or «mejor abre Excel» by
    # resolving the corrected order while rejecting negated orders.
    corrected = _strip_correction_prefix(text)
    if corrected != text:
        text = corrected
    try:
        intent = resolve_zero_inference_intent(text, source, followup_state=getattr(commands, 'followup_state', None))
    except Exception:
        intent = None
    if isinstance(intent, dict) and intent.get('intent') == 'close_tabs':
        return _tabs_to_close(commands, intent['count'], conversation_id, intent.get('keep_name'))
    if isinstance(intent, dict) and intent.get('intent') in ('file_find', 'media_key', 'system', 'unsupported'):
        fast = resolve_fast_path(text, source, followup_state=getattr(commands, 'followup_state', None),
                                 workspace_root=str(getattr(getattr(commands, 'executor', None), 'workspace_root', '')),
                                 procedure_library=getattr(commands, 'procedures', None),
                                 learning=getattr(commands, 'learning', None), project_id='')
        if isinstance(fast, dict) and fast.get('match') == 'exact' and fast.get('command_id') in getattr(commands, 'commands', {}):
            command = commands.commands[fast['command_id']]
            if command.get('execution_enabled') is True:
                fast['parameters'] = command.get('parameters', {})
                return fast
        if isinstance(fast, dict) and fast.get('match') in ('needs_input', 'unsupported', 'ambiguous'):
            return {'match': 'needs_input', 'message': fast.get('message') or 'Necesito un poco más de detalle para esa acción.'}
        if isinstance(intent, dict) and intent.get('intent') == 'file_find':
            return None
    focus_app = None
    app_window_action = None
    close_app = False
    generic_close_window = False
    normalized = re.sub(r'\s+', ' ', _plain_text(text).strip())
    normalized = re.sub(r'[^a-z0-9n\s.-]', '', normalized).strip()
    if intent is None:
        # App-qualified window orders stay deterministic only when the named
        # target is a known application; abstract phrases still go to the model.
        for action, verb in (('minimize', 'minimiza'), ('minimize', 'minimizar'), ('maximize', 'maximiza'),
                             ('maximize', 'maximizar'), ('restore', 'restaura'), ('restore', 'restaurar')):
            if named := re.fullmatch(rf'(?:{verb})\s+(?:la\s+ventana\s+(?:de\s+)?)?(?:de\s+)?(?:(?:el|la|mi)\s+)?(.+)', normalized):
                # The whole rest is one program: «minimiza el riesgo de usar Chrome» and «minimiza Chrome, no» are not orders.
                if _names_known_app(named[1]):
                    intent = {'intent': 'window_state', 'action': action, 'model_calls': 0}
                    app_window_action = action
                break
        if intent is None:
            if auto_window._mentioned_apps(text) and re.fullmatch(
                    r'(?:cambia|cambiar|pasa|pasar|salta|saltar)(?:\s+de\s+ventana)?\s+a\s+(.+)', normalized):
                focus_app = True
            elif auto_window._mentioned_apps(text) and re.fullmatch(
                    r'(?:trae|traer|pon|poner|enfoca|enfocar)\s+(.+?)\s+al\s+frente', normalized):
                focus_app = True
            elif (named := re.fullmatch(
                    r'(?:cierra|cerrar|cierrame|sal de|salir de)\s+(?:(?:la|el|mi)\s+)?(?:(?:aplicacion|app|programa|ventana)\s+(?:de\s+)?)?(.+)',
                    normalized)) and _names_known_app(named[1]):
                close_app = True
            elif re.fullmatch(
                    r'(?:cierra|cerrar|cierrame)\s+(?:esa|esta|la)\s+(?:ventana|aplicacion|app)(?:\s+(?:activa|actual|actualmente))?[.!?]*',
                    normalized):
                generic_close_window = True
    if close_app or generic_close_window:
        resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                     last=auto_window.last_target(conversation_id),
                                                     fallback_to_recent=not generic_close_window)
        if resolved_window.get('status') == 'AMBIGUOUS':
            candidates = resolved_window.get('candidates') or []
            _store_clarification(conversation_id, {'kind': 'close', 'text': text, 'candidates': candidates})
            return {'match': 'needs_input',
                    'message': 'Encontré varias ventanas equivalentes: ' + '; '.join(
                        str(c.get('title') or c.get('app') or 'ventana') for c in candidates[:4]) +
                               '. ¿Cuál quieres cerrar?'}
        if resolved_window.get('status') != 'FOUND':
            return {'match': 'needs_input',
                    'message': resolved_window.get('reason') or 'No encontré la aplicación que quieres cerrar.'}
        window = resolved_window['window']
        if 'axx.desktop.window.close' not in getattr(commands, 'commands', {}):
            return None
        return {'match': 'exact', 'command_id': 'axx.desktop.window.close',
                'inputs': _window_command_inputs(window, expected_title=True),
                'parameters': commands.commands['axx.desktop.window.close'].get('parameters', {}),
                'target_window': _window_identity_payload(window)}
    if focus_app:
        resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                     last=auto_window.last_target(conversation_id))
        if resolved_window.get('status') == 'AMBIGUOUS':
            candidates = resolved_window.get('candidates') or []
            _store_clarification(conversation_id, {'kind': 'focus', 'text': text, 'candidates': candidates})
            return {'match': 'needs_input',
                    'message': 'Encontré varias ventanas equivalentes: ' + '; '.join(
                        str(c.get('title') or c.get('app') or 'ventana') for c in candidates[:4]) +
                               '. ¿Cuál quieres enfocar?'}
        if resolved_window.get('status') != 'FOUND':
            return {'match': 'needs_input',
                    'message': resolved_window.get('reason') or 'No encontré la aplicación que quieres enfocar.'}
        window = resolved_window['window']
        if 'axx.desktop.window.focus' not in getattr(commands, 'commands', {}):
            return None
        return {'match': 'exact', 'command_id': 'axx.desktop.window.focus',
                'inputs': _window_command_inputs(window),
                'parameters': commands.commands['axx.desktop.window.focus'].get('parameters', {}),
                'target_window': _window_identity_payload(window)}
    if not isinstance(intent, dict) or intent.get('intent') not in ('window_state', 'scroll', 'point_control'):
        return None
    resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                 last=auto_window.last_target(conversation_id))
    if resolved_window.get('status') == 'AMBIGUOUS':
        candidates = resolved_window.get('candidates') or []
        if intent.get('intent') in ('point_control', 'window_state'):
            _store_clarification(conversation_id, {'kind': 'focus', 'text': text, 'candidates': candidates})
        return {'match': 'needs_input',
                'message': 'Encontré varias ventanas posibles: ' + '; '.join(
                    str(c.get('title') or c.get('app') or 'ventana') for c in candidates[:4]) +
                           '. ¿Cuál quieres usar?'}
    if resolved_window.get('status') != 'FOUND':
        return {'match': 'needs_input',
                'message': resolved_window.get('reason') or 'No encontré una ventana autorizada para esa acción.'}
    window = resolved_window.get('window') or {}
    try:
        observed = _observed_window(window, controls=intent['intent'] == 'point_control')
    except Exception:
        observed = None
    if not observed:
        return {'match': 'needs_input', 'message': 'No pude observar la ventana relevante en este momento.'}
    if app_window_action is not None:
        obs = observed.get('observation') or {}
        if 'axx.desktop.window.state' not in getattr(commands, 'commands', {}):
            return None
        return {'match': 'exact', 'command_id': 'axx.desktop.window.state',
                'inputs': {'window_id': int(obs['window_id']), 'pid': int(obs['pid']),
                           'observation_id': str(obs['observation_id']), 'action': app_window_action},
                'parameters': commands.commands['axx.desktop.window.state'].get('parameters', {}),
                'target_window': {'window_id': window.get('window_id'), 'pid': window.get('pid'),
                                  'title': window.get('title'), 'process_name': window.get('process_name')}}
    fast = resolve_fast_path(text, source, observed_window=observed,
                             followup_state=getattr(commands, 'followup_state', None),
                             workspace_root=str(getattr(getattr(commands, 'executor', None), 'workspace_root', '')),
                             procedure_library=getattr(commands, 'procedures', None),
                             learning=getattr(commands, 'learning', None), project_id='')
    if isinstance(fast, dict) and fast.get('match') == 'exact' and fast.get('command_id') in getattr(commands, 'commands', {}):
        fast['target_window'] = _window_identity_payload(window)
        fast['parameters'] = commands.commands[fast['command_id']].get('parameters', {})
        return fast
    if isinstance(fast, dict) and fast.get('match') in ('ambiguous', 'needs_input', 'not_found',
                                                       'unauthorized', 'needs_observation', 'unsupported'):
        detail = fast.get('pointing') if isinstance(fast.get('pointing'), dict) else {}
        if fast.get('match') == 'ambiguous' and detail:
            _store_clarification(conversation_id, {'kind': 'focus', 'text': text,
                                                   'candidates': detail.get('candidates') or []})
        return {'match': 'needs_input',
                'message': fast.get('message') or 'Necesito un poco más de detalle para esa acción.'}
    return None


def resolve_local(commands: Any, text: str, source: str, conversation_id: str) -> dict[str, Any] | None:
    if commands is None or not text or len(text) > 500:
        return None
    follow = resolve_followup(commands, text, conversation_id)
    if follow is not None:
        return follow
    clarification = _continue_clarification(commands, text, conversation_id)
    if clarification is not None:
        return clarification
    corrected_text = _strip_correction_prefix(text)
    if _is_identify_active_request(corrected_text):
        _clear_clarification(conversation_id)
        return _active_application_info(conversation_id)
    fast_natural = _fast_natural_command(commands, corrected_text, source, conversation_id)
    if fast_natural is not None:
        if fast_natural.get('match') in ('exact', 'info'):
            _clear_clarification(conversation_id)
        return fast_natural
    try:
        resolved = commands.resolve(corrected_text, source, None, '')
    except Exception:
        return None
    if not isinstance(resolved, dict) or resolved.get('match') != 'exact':
        return None
    command_id = resolved.get('command_id')
    if not isinstance(command_id, str) or command_id not in commands.commands:
        return None
    if not command_id.startswith(LOCAL_COMMAND_PREFIXES) or command_id in LOCAL_COMMAND_DENY:
        return None
    if commands.commands[command_id].get('execution_enabled') is not True:
        return None
    # For app-targeted window close, resolve the target automatically and
    # avoid arbitrary choice when several windows are equivalent.
    from backend.workspaces import auto_window
    if command_id == 'axx.desktop.window.close' and auto_window._mentioned_apps(corrected_text):
        picked = auto_window.resolve_window(corrected_text, conversation_id=conversation_id,
                                           last=auto_window.last_target(conversation_id))
        if picked.get('status') == 'AMBIGUOUS':
            candidates = picked.get('candidates') or []
            _store_clarification(conversation_id, {'kind': 'close', 'text': corrected_text,
                                                   'candidates': candidates})
            return {'match': 'needs_input',
                    'message': 'Encontré varias ventanas equivalentes: ' + '; '.join(
                        str(c.get('title') or c.get('app') or 'ventana') for c in candidates[:4]) +
                               '. ¿Cuál quieres cerrar?'}
        if picked.get('status') == 'FOUND':
            window = picked['window']
            resolved = {**resolved, 'inputs': _window_command_inputs(window, expected_title=True),
                        'target_window': window}
    if not resolved.get('target_window'):
        inputs = resolved.get('inputs') if isinstance(resolved.get('inputs'), dict) else {}
        window_ref, pid = inputs.get('window_id'), inputs.get('pid')
        if isinstance(window_ref, str):
            try:
                window_ref = int(window_ref, 16)
            except ValueError:
                window_ref = None
        if isinstance(window_ref, int) and isinstance(pid, int):
            try:
                identity = auto_window.current_identity(window_ref, pid)
            except Exception:
                identity = None
            if identity:
                resolved = {**resolved, 'target_window': identity}
    if resolved.get('target_window'):
        auto_window.remember_target(resolved['target_window'], conversation_id=conversation_id)
    _clear_clarification(conversation_id)
    return resolved


def verified_command_receipt(receipt: dict[str, Any] | None) -> bool:
    if (not isinstance(receipt, dict) or receipt.get('state') != 'succeeded'
            or receipt.get('postconditions_passed') is not True or receipt.get('error')
            or receipt.get('uncertain') or receipt.get('verified') is False):
        return False
    evidence = receipt.get('evidence') or {}
    if not isinstance(evidence, dict):
        return False
    if receipt.get('command_id') in ('axx.desktop.installed_app', 'axx.desktop.open_app', 'axx.desktop.settings'):
        return evidence.get('ready_for_action') is True
    return True


def local_reply_text(command_title: str, command_id: str, receipt: dict[str, Any] | None) -> str:
    if not receipt:
        return f'No pude preparar «{command_title}».'
    state = receipt.get('state')
    error = receipt.get('error') if isinstance(receipt.get('error'), dict) else {}
    title = command_title or 'la acción'
    if state == 'awaiting_approval':
        if isinstance(receipt.get('inputs'), dict) and (question := owner_question(command_id, receipt['inputs'])):
            return f'{question} Apruébalo en la tarjeta de AXX; no se ejecutó nada todavía.'
        return (f'Preparé «{title}». Necesito tu aprobación en la tarjeta de AXX para continuar; '
                'no se ejecutó nada todavía.')
    if state in ('prepared',):
        return f'Preparé «{title}», pero falta un paso para ejecutarla. Revisa la tarjeta de AXX.'
    if verified_command_receipt(receipt):
        if command_id == 'axx.file.find':
            output = receipt.get('output') if isinstance(receipt.get('output'), dict) else {}
            files = output.get('files') if isinstance(output.get('files'), list) else []
            if files:
                names = []
                for item in files[:6]:
                    name = str(item.get('path') or item.get('name') or item) if isinstance(item, dict) else str(item)
                    names.append(name.replace('\\', '/').rsplit('/', 1)[-1])
                more = f' y {len(files) - len(names)} más' if len(files) > len(names) else ''
                return 'Encontré ' + str(len(files)) + ' archivo(s): ' + ', '.join(names) + more + '.'
            return f'Busqué «{title}» en la carpeta autorizada y no encontré coincidencias.'
        if command_id == 'axx.desktop.window.state':
            action = ((receipt.get('inputs') or {}).get('action') if isinstance(receipt.get('inputs'), dict) else None)
            return {
                'minimize': 'Listo, minimicé la ventana solicitada.',
                'maximize': 'Listo, maximicé la ventana solicitada.',
                'restore': 'Listo, restauré la ventana solicitada.',
                'move_resize': 'Listo, moví y redimensioné la ventana solicitada.',
            }.get(action, 'Listo, actualicé la ventana solicitada.')
        if command_id in SYSTEM_ADAPTERS and isinstance(receipt.get('output'), dict) and receipt['output'].get('message'):
            return receipt['output']['message']
        inputs, output = (receipt.get(key) if isinstance(receipt.get(key), dict) else {} for key in ('inputs', 'output'))
        opened = f"abrí {str(output['label'])[:60]}" if output.get('label') else 'abrí la aplicación'
        closed = str(inputs.get('expected_title') or '').rsplit(' - ', 1)[-1].strip()[:60] or 'la ventana solicitada'
        past = {
            'axx.desktop.window.close': f'Listo, cerré {closed}.',
            'axx.desktop.window.focus': 'Listo, puse la ventana en primer plano.',
            'axx.app.close': 'Listo, cerré la aplicación solicitada.',
            'axx.desktop.installed_app': f'Listo, {opened}.',
            'axx.desktop.open_app': f'Listo, {opened}.',
            'axx.desktop.settings': 'Listo, abrí esa página de Configuración.',
            'axx.desktop.open_url': 'Listo, abrí la página.',
            'axx.app.open': 'Listo, abrí la aplicación.',
            'axx.desktop.pointer.move': 'Listo, moví el puntero a la posición solicitada.',
            'axx.desktop.media_key': {'VolumeUp': 'Listo, subí el volumen.', 'VolumeDown': 'Listo, bajé el volumen.',
                                      'MediaNext': 'Listo, pasé a la siguiente.', 'MediaPrevious': 'Listo, volví a la anterior.',
                                      }.get(inputs.get('key'), 'Listo, cambié la reproducción o el sonido.'),
            'axx.desktop.spotify.play': 'Listo, inicié la reproducción en Spotify.',
        }.get(command_id, f'Listo, completé «{title}».')
        return past
    if state == 'succeeded':
        return f'«{title}» se entregó, pero no pude confirmar el efecto final. Revísalo antes de repetir.'
    if state == 'unknown':
        return (f'No pude confirmar si «{title}» terminó. Revísalo en Actividad antes de repetir; '
                'no repetiré el efecto automáticamente.')
    if state in ('blocked', 'cancelled', 'expired', 'failed'):
        reason = error.get('message') or error.get('code') or 'la operación no se completó'
        alternative = error.get('alternative')
        text = f'No pude completar «{title}»: {reason}.'
        if alternative:
            text += f' Alternativa: {alternative}.'
        return text
    return f'Estado de «{title}»: {state or "desconocido"}. Revísalo en Actividad.'


def _trusted_authorization_target(resolved: dict[str, Any]) -> dict[str, Any] | None:
    """Return only an observed window identity for authorization.

    Actor, Space and workspace selectors must come from a trusted session or
    lease, never from command inputs. The broker receives conversation and
    LIVE session scope as separate authenticated arguments; this target holds
    only the window/app facts observed by the server.
    """
    if not isinstance(resolved, dict):
        return None
    target = resolved.get('target_window')
    if not isinstance(target, dict):
        inputs = resolved.get('inputs') if isinstance(resolved.get('inputs'), dict) else {}
        window_id, pid = inputs.get('window_id'), inputs.get('pid')
        if isinstance(window_id, str):
            try:
                window_id = int(window_id, 16)
            except ValueError:
                window_id = None
        if type(window_id) is int and window_id > 0 and type(pid) is int and pid > 0:
            try:
                from backend.workspaces import auto_window
                target = auto_window.current_identity(window_id, pid)
            except Exception:
                target = None
    if not isinstance(target, dict):
        return None
    allowed = ('window_id', 'pid', 'process_started', 'process_name', 'app_key', 'title')
    identity = {key: target[key] for key in allowed if target.get(key) is not None}
    return identity or None


def permission_request_text(command_title: str, reason: str, status: dict[str, Any]) -> str:
    return (f'Necesito permiso para «{command_title}». {reason} '
            'Acepta el modo Asistente activo en Ajustes → Inteligencia y asistencia; '
            'conservaré tu solicitud para retomarla sin que la repitas.')


def execute_local_command(commands: Any, runtime: Any, *, conversation_id: str, chat: dict[str, Any],
                          resolved: dict[str, Any], source: str = 'text', operation_id: str | None = None,
                          live_session_id: str | None = None, expected_generation: int | None = None,
                          owner_spoken: bool = False, owner_approved: bool = False) -> dict[str, Any]:
    """Prepare/execute a resolved deterministic command under the active broker mode.

    ``owner_spoken``: his own words, so a chat he set to «Sin restricciones» applies.
    ``owner_approved``: he answered «sí» to this same local command; other risks still need their own approval.

    Returns a dict with ``needs_permission`` (bool), ``receipt``, ``content``,
    ``command_id``, ``inputs`` and ``title``.
    """
    command_id = resolved['command_id']
    inputs = dict(resolved.get('inputs') or {})
    command = commands.commands.get(command_id, {})
    title = command.get('title') or command_id
    permissions = getattr(runtime, 'permissions', None) if runtime is not None else None
    if permissions is None:
        return {'needs_permission': True, 'reason': 'El sistema de permisos no está disponible.',
                'content': permission_request_text(title, 'El permiso unificado no está inicializado.', {}),
                'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': None}
    status = permissions.status(conversation_id, computer_use=getattr(runtime, 'computer_use', None),
                                sentinel=getattr(runtime, 'sentinel', None),
                                connect_id=chat.get('connect_id'))
    target_identity = _trusted_authorization_target(resolved)
    scope = {'risk': command.get('risk'), 'target_identity': target_identity}
    if live_session_id is not None:
        scope['live_session_id'] = live_session_id
    allowed, reason = permissions.authorize_command(conversation_id, command_id, inputs, **scope)
    if not allowed:
        permissions.set_pending(conversation_id, {
            'kind': 'command', 'command_id': command_id, 'inputs': inputs,
            'text': resolved.get('text') or '', 'created_at': time.time(),
        })
        return {'needs_permission': True, 'reason': reason, 'status': status,
                'content': permission_request_text(title, reason, status),
                'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': None}
    # Covered routine operation: prepare with auto_safe so existing approval
    # rules for sensitive commands stay intact, then execute if prepared.
    try:
        admission = {}
        if hasattr(permissions, 'command_admission'):
            admission['_validate_admission'] = permissions.command_admission(
                conversation_id, command_id, inputs, **scope, expected_generation=expected_generation)
        elif live_session_id is not None:
            raise PermissionError('No se pudo validar la autorización Live.')
        binding = {'operation_id': operation_id} if operation_id else {}
        # Capture the conversation memory binding so the atomic admission
        # (CommandService.execute -> context.validate) can verify it. Without
        # this, any conversation with a connect_id rejects deterministic
        # commands as "Captured chat context is required".
        memory_binding: dict[str, Any] = {}
        if conversation_id and isinstance(chat, dict):
            scope_ref = chat.get('memory_scope')
            context_ref = chat.get('context_id') or chat.get('connect_id')
            if isinstance(scope_ref, dict) and set(scope_ref) == {'task_id', 'generation'}:
                memory_binding['memory_scope'] = dict(scope_ref)
                if isinstance(context_ref, str) and context_ref:
                    memory_binding['memory_context_id'] = context_ref
                dependencies = chat.get('memory_dependencies')
                owner_ref = {'task_id': scope_ref['task_id'], 'generation': scope_ref['generation']}
                if isinstance(context_ref, str) and context_ref:
                    owner_ref['context_id'] = context_ref
                if not (isinstance(dependencies, list) and any(
                        isinstance(ref, dict) and ref.get('task_id') == scope_ref.get('task_id')
                        and ref.get('generation') == scope_ref.get('generation') for ref in dependencies)):
                    dependencies = [owner_ref]
                memory_binding['_memory_dependencies'] = [dict(ref) for ref in dependencies[:24] if isinstance(ref, dict)]
        if memory_binding:
            import inspect as _inspect
            prepare_params = _inspect.signature(commands.prepare).parameters.values()
            if not any(p.name == 'memory_scope' or p.kind == _inspect.Parameter.VAR_KEYWORD
                       for p in prepare_params):
                memory_binding = {}
        free = (owner_spoken and command.get('requires_approval') and hasattr(commands, '_local_autonomy')
                and commands._local_autonomy(command_id, conversation_id, inputs))
        receipt = commands.prepare(command_id, inputs, source, conversation_id=conversation_id,
                                   command_mode='unrestricted' if free else 'auto_safe', channel='desktop', **binding, **memory_binding)
        if operation_id is not None and receipt.get('operation_id') != operation_id:
            raise ValueError('La operación preparada no corresponde a esta solicitud.')
        approved = owner_approved and receipt.get('state') == 'awaiting_approval' and command.get('risk') == 'local_state'
        if admission and (approved or receipt.get('state') == 'prepared') and receipt.get('operation_id'):
            import inspect
            parameters = inspect.signature(commands.execute).parameters.values()
            supports_admission = any(p.name == '_validate_admission' or p.kind == inspect.Parameter.VAR_KEYWORD
                                     for p in parameters)
            if not supports_admission:
                # Production CommandService must support atomic admission. Only an
                # injected test double without that parameter may omit it.
                if type(commands).__module__ == 'backend.commands':
                    raise PermissionError('El ejecutor no admite la admisión atómica de autorización.')
                admission = {}
        if (approved or receipt.get('state') == 'prepared') and receipt.get('operation_id'):
            until = time.monotonic() + 2
            while True:
                try:
                    receipt = commands.execute(receipt['operation_id'], approved=approved, **admission)
                    break
                except ValueError as exc:
                    # Nothing was sent: another command holds the only place. Left prepared, it would block this chat for minutes.
                    if not str(exc).startswith('BUSY'):
                        raise
                    if time.monotonic() > until:
                        commands.cancel(receipt['operation_id'])
                        raise
                    time.sleep(.1)
        elif receipt.get('state') == 'running' and receipt.get('operation_id'):
            receipt = commands.get(receipt['operation_id']) or receipt
    except Exception as exc:
        code = getattr(exc, 'code', None)
        if code == 'APPROVAL_REQUIRED':
            return {'needs_permission': True, 'reason': str(exc), 'content': permission_request_text(title, str(exc), status),
                    'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': commands.get(operation_id or '')}
        return {'needs_permission': False, 'error': str(exc),
                'content': f'No pude preparar «{title}»: {str(exc)[:240]}.',
                'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': None}
    content = local_reply_text(title, command_id, receipt)
    extra: dict[str, Any] = {}
    if verified_command_receipt(receipt):
        remember_receipt_window(receipt, conversation_id)
        pointing = resolved.get('pointing')
        if isinstance(pointing, dict) and pointing.get('status') == 'found' and command_id == 'axx.desktop.pointer.move':
            label = str(pointing.get('label') or 'el elemento').strip()
            window_title = str((resolved.get('target_window') or {}).get('title') or '').strip()
            where = f' en «{window_title}»' if window_title else ''
            content = f'Listo, señalé «{label}»{where}.'
            extra['axx_pointing_annotation'] = resolved.get('overlay_annotation') or pointing.get('overlay_annotation')
            extra['axx_pointing'] = {
                'label': label, 'source': pointing.get('source'), 'control_id': pointing.get('control_id'),
                'bounds': pointing.get('bounds'), 'point': pointing.get('point'),
                'observation': resolved.get('observation'),
                'verified_target': True, 'target_window': resolved.get('target_window'),
            }
        if command_id in ('axx.desktop.installed_app', 'axx.desktop.open_app', 'axx.app.open'):
            hint = str(inputs.get('app') or inputs.get('app_id') or '').strip()
            if hint:
                try:
                    from backend.workspaces import auto_window
                    auto_window.resolve_window(hint, conversation_id=conversation_id)
                except Exception:
                    pass
    return {'needs_permission': False, 'receipt': receipt, 'content': content,
            'command_id': command_id, 'inputs': inputs, 'title': title, 'extra': extra}


INTERNAL_JSON_KEYS = {
    'state', 'postconditions_passed', 'error', 'verification', 'output', 'code', 'message',
    'permissions', 'allow_input', 'visual_capture_status', 'computer_use_status', 'sentinel',
    'foreground_observation', 'capability', 'capabilities', 'query', 'result',
}


def natural_tool_receipt(receipt: dict[str, Any] | None) -> str:
    """Turn a structured tool receipt/output into natural language, keeping details elsewhere."""
    if not isinstance(receipt, dict):
        return 'No recibí un recibo de la herramienta.'
    state = receipt.get('state')
    error = receipt.get('error') if isinstance(receipt.get('error'), dict) else {}
    if state == 'awaiting_approval':
        return 'La operación quedó preparada y espera tu aprobación en AXX.'
    if state in ('blocked', 'failed', 'cancelled'):
        reason = error.get('message') or error.get('code') or 'la herramienta no pudo completar la operación'
        return 'No pude completar la acción: ' + str(reason)[:300] + '.'
    output = receipt.get('output') if isinstance(receipt.get('output'), dict) else {}
    tool = receipt.get('tool_name') or ''
    if tool == 'axx_computer_use_status' or 'computer_use_status' in output:
        status = output.get('computer_use_status')
        if status == 'AVAILABLE':
            return 'Computer Use está disponible y con control físico autorizado en esta conversación.'
        if status == 'OBSERVE_ONLY':
            return 'Computer Use solo permite observar en este momento; el control físico no está autorizado.'
        return 'Computer Use requiere autorización. ' + (output.get('missing_permission') or 'Activa Asistente activo en Inteligencia y asistencia.')
    if tool == 'axx_sentinel_observe' or 'visual_capture_status' in output:
        foreground = output.get('foreground_observation') if isinstance(output.get('foreground_observation'), dict) else {}
        window = foreground.get('window_title') or foreground.get('application')
        base = ('Ventana activa: ' + str(window) + '.') if window else 'No hay una ventana activa detectable.'
        if output.get('visual_capture_status') == 'AVAILABLE':
            return base + ' La observación está autorizada en el modo vigente.'
        return base + ' La observación visual requiere permiso; puedes activarlo en Inteligencia y asistencia.'
    if tool == 'axx_omnis_status':
        version = output.get('version') or ''
        return 'AXX OMNIS ' + str(version) + ' operativo. Proveedor: ' + str(output.get('provider') or 'sin definir') + '.'
    if state == 'succeeded' and (verified_command_receipt(receipt) or
                                 (receipt.get('consultative') and 'postconditions_passed' not in receipt)):
        if receipt.get('consultative'):
            return 'Lo consulté, pero me quedé sin respuesta. Repítemelo, por favor.'
        return 'Acción completada y verificada.'
    if state == 'succeeded':
        return 'La acción se entregó, pero no se confirmó el efecto final. Revísala antes de repetir.'
    return 'Resultado recibido. Revisa los detalles en Comandos.'


def _looks_like_internal_json(parsed: Any) -> bool:
    if isinstance(parsed, dict):
        keys = {str(k).lower() for k in parsed}
        return bool(keys) and (keys <= INTERNAL_JSON_KEYS or
                               (len(keys & INTERNAL_JSON_KEYS) >= 2 and not any(k.startswith('scene') for k in keys)))
    if isinstance(parsed, list) and parsed:
        return all(isinstance(item, dict) and _looks_like_internal_json(item) for item in parsed[:4])
    return False


def naturalize_content(content: Any, tool_receipts: list[Any] | None = None) -> Any:
    """Never show raw internal JSON as the primary chat answer."""
    receipts = [r for r in (tool_receipts or []) if isinstance(r, dict)]
    last = receipts[-1] if receipts else None
    if not isinstance(content, str):
        return natural_tool_receipt(last) if last else content
    stripped = content.strip()
    if not stripped:
        return natural_tool_receipt(last) if last else content
    if stripped.startswith(('{', '[')) and len(stripped) < 60000:
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if parsed is not None and (_looks_like_internal_json(parsed) or receipts):
            if last:
                natural = natural_tool_receipt(last)
                if isinstance(parsed, dict):
                    error = parsed.get('error')
                    if isinstance(error, dict) and error.get('message'):
                        return str(error['message'])[:400]
                    if isinstance(parsed.get('message'), str) and parsed['message'].strip():
                        return parsed['message'].strip()[:400]
                return natural
            if isinstance(parsed, dict) and _looks_like_internal_json(parsed):
                for key in ('message', 'reason', 'summary', 'response'):
                    if isinstance(parsed.get(key), str) and parsed[key].strip():
                        return parsed[key].strip()[:600]
                error = parsed.get('error')
                if isinstance(error, dict) and isinstance(error.get('message'), str):
                    return error['message'][:600]
                return 'He completado la consulta. Los detalles técnicos están disponibles en Comandos.'
    return content


def chat_response(request_id: str, content: str, *, route: dict[str, Any] | None = None,
                  extra: dict[str, Any] | None = None) -> dict[str, Any]:
    response = {
        'request_id': request_id,
        'choices': [{'message': {'role': 'assistant', 'content': content}, 'finish_reason': 'stop'}],
        'axx_router': route or {
            'provider_name': 'axx-reflex', 'model': 'deterministic', 'cognitive_level': 'REFLEX',
            'model_calls': 0, 'upstream_attempts': 0, 'attempt_budget_used': 0,
            'source': 'local_command', 'natural_language': True,
        },
    }
    if extra:
        response.update({k: v for k, v in extra.items() if v is not None})
    return response
