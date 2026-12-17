"""Natural presentation, local deterministic commands and permission continuity.

Used by the existing chat route and permission endpoints. It does not replace
CommandService, Guardian, Computer Use or Sentinel: it only resolves a small
set of routine orders without an LLM call, preserves pending intent when a
permission is missing, and turns technical receipts into natural language.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

LOCAL_COMMAND_PREFIXES = ('axx.desktop.', 'axx.app.')
LOCAL_COMMAND_DENY = ('axx.desktop.ground', 'axx.desktop.powershell', 'axx.shell.')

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
    'STATE_UNAVAILABLE': 'El estado local no está disponible; revisa los diagnósticos.',
    'INVALID_REQUEST': 'La solicitud no tiene los datos necesarios.',
    'ACT_DISABLED': 'El Act está deshabilitado.',
    'ACT_MODEL_UNSET': 'El Act no tiene un modelo asignado.',
    'ACT_TRANSPORT_MISMATCH': 'El Act usa otra conexión de inferencia.',
}


def last_user_text(messages: list[Any]) -> str:
    for message in reversed(messages or []):
        if not isinstance(message, dict) or message.get('role') != 'user':
            continue
        content = message.get('content')
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            texts = [part.get('text', '') for part in content if isinstance(part, dict) and part.get('type') == 'text']
            if any(part.get('type') != 'text' for part in content if isinstance(part, dict)):
                return ''
            return ' '.join(texts).strip()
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


def resolve_local(commands: Any, text: str, source: str, conversation_id: str) -> dict[str, Any] | None:
    if commands is None or not text or len(text) > 500:
        return None
    follow = resolve_followup(commands, text, conversation_id)
    if follow is not None:
        return follow
    try:
        resolved = commands.resolve(text, source, None, '')
    except Exception:
        return None
    if not isinstance(resolved, dict) or resolved.get('match') != 'exact':
        return resolved if isinstance(resolved, dict) and resolved.get('match') in ('needs_input',) and False else None
    command_id = resolved.get('command_id')
    if not isinstance(command_id, str) or command_id not in commands.commands:
        return None
    if not command_id.startswith(LOCAL_COMMAND_PREFIXES) or command_id in LOCAL_COMMAND_DENY:
        return None
    if commands.commands[command_id].get('execution_enabled') is not True:
        return None
    return resolved


def local_reply_text(command_title: str, command_id: str, receipt: dict[str, Any] | None) -> str:
    if not receipt:
        return f'No pude preparar «{command_title}».'
    state = receipt.get('state')
    error = receipt.get('error') if isinstance(receipt.get('error'), dict) else {}
    title = command_title or 'la acción'
    if state == 'awaiting_approval':
        return (f'Preparé «{title}». Necesito tu aprobación en la tarjeta de AXX para continuar; '
                'no se ejecutó nada todavía.')
    if state in ('prepared',):
        return f'Preparé «{title}», pero falta un paso para ejecutarla. Revisa la tarjeta de AXX.'
    if state == 'succeeded' and receipt.get('postconditions_passed') is True:
        past = {
            'axx.desktop.window.close': 'Listo, cerré la ventana solicitada.',
            'axx.app.close': 'Listo, cerré la aplicación solicitada.',
            'axx.desktop.installed_app': 'Listo, abrí la aplicación.',
            'axx.desktop.open_app': 'Listo, abrí la aplicación.',
            'axx.desktop.open_url': 'Listo, abrí la página.',
            'axx.app.open': 'Listo, abrí la aplicación.',
            'axx.desktop.media_key': 'Listo, ajusté la reproducción o el volumen.',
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


def permission_request_text(command_title: str, reason: str, status: dict[str, Any]) -> str:
    return (f'Necesito permiso para «{command_title}». {reason} '
            'Acepta el modo Asistente activo en Ajustes → Inteligencia y asistencia; '
            'conservaré tu solicitud para retomarla sin que la repitas.')


def execute_local_command(commands: Any, runtime: Any, *, conversation_id: str, chat: dict[str, Any],
                          resolved: dict[str, Any], source: str = 'text') -> dict[str, Any]:
    """Prepare/execute a resolved deterministic command under the active broker mode.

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
    allowed, reason = permissions.authorize_command(conversation_id, command_id, inputs, risk=command.get('risk'))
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
        receipt = commands.prepare(command_id, inputs, source, conversation_id=conversation_id,
                                   command_mode='auto_safe', channel='desktop')
        if receipt.get('state') == 'prepared' and receipt.get('operation_id'):
            receipt = commands.execute(receipt['operation_id'], approved=False)
        elif receipt.get('state') == 'running' and receipt.get('operation_id'):
            receipt = commands.get(receipt['operation_id']) or receipt
    except Exception as exc:
        code = getattr(exc, 'code', None)
        if code == 'APPROVAL_REQUIRED':
            return {'needs_permission': True, 'reason': str(exc), 'content': permission_request_text(title, str(exc), status),
                    'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': commands.get(resolved.get('operation_id') or '')}
        return {'needs_permission': False, 'error': str(exc),
                'content': f'No pude preparar «{title}»: {str(exc)[:240]}.',
                'command_id': command_id, 'inputs': inputs, 'title': title, 'receipt': None}
    content = local_reply_text(title, command_id, receipt)
    return {'needs_permission': False, 'receipt': receipt, 'content': content,
            'command_id': command_id, 'inputs': inputs, 'title': title}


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
    if state == 'succeeded' and receipt.get('postconditions_passed', True) is True:
        if receipt.get('consultative'):
            return 'Consulta completada. Los detalles técnicos están disponibles en la tarjeta de la herramienta.'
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
