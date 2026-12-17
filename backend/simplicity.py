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


def _fast_natural_command(commands: Any, text: str, source: str, conversation_id: str) -> dict[str, Any] | None:
    """Deterministic local window/scroll/pointing commands with AUTO WINDOW target resolution."""
    from backend.actions.command_language import resolve_zero_inference_intent
    from backend.actions.fast_path import resolve_fast_path
    from backend.workspaces import auto_window
    try:
        intent = resolve_zero_inference_intent(text, source, followup_state=getattr(commands, 'followup_state', None))
    except Exception:
        intent = None
    focus_app = None
    app_window_action = None
    close_app = False
    if intent is None:
        # App-qualified window orders stay deterministic only when the named
        # target is a known application; abstract phrases still go to the model.
        normalized = re.sub(r'\s+', ' ', (text or '').strip().casefold())
        normalized = ''.join(c for c in __import__('unicodedata').normalize('NFD', normalized)
                             if not __import__('unicodedata').combining(c))
        normalized = re.sub(r'[^a-z0-9ñ\s.-]', '', normalized).strip()
        for action, verb in (('minimize', 'minimiza'), ('minimize', 'minimizar'), ('maximize', 'maximiza'),
                             ('maximize', 'maximizar'), ('restore', 'restaura'), ('restore', 'restaurar')):
            if re.fullmatch(rf'(?:{verb})\s+(?:la\s+ventana\s+(?:de\s+)?)?(?:de\s+)?(.+)', normalized):
                if auto_window._mentioned_apps(text):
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
            elif auto_window._mentioned_apps(text) and re.fullmatch(
                    r'(?:cierra|cerrar|cierrame|sal de|salir de)\s+(?:(?:la|el)\s+)?(.+)', normalized):
                close_app = True
    if close_app:
        resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                     last=auto_window.last_target(conversation_id))
        if resolved_window.get('status') == 'AMBIGUOUS':
            candidates = resolved_window.get('candidates') or []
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
        inputs = {'window_id': format(int(window['window_id']), 'x'), 'pid': int(window['pid'])}
        try:
            from backend.actions import windows_automation as uia
            birth = uia.process_started(int(window['pid']))
            if birth:
                inputs['expected_process_started'] = str(birth)
        except Exception:
            pass
        if window.get('title'):
            inputs['expected_title'] = str(window['title'])
        return {'match': 'exact', 'command_id': 'axx.desktop.window.close', 'inputs': inputs,
                'parameters': commands.commands['axx.desktop.window.close'].get('parameters', {}),
                'target_window': {'window_id': window.get('window_id'), 'pid': window.get('pid'),
                                  'title': window.get('title'), 'process_name': window.get('process_name')}}
    if focus_app:
        resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                     last=auto_window.last_target(conversation_id))
        if resolved_window.get('status') != 'FOUND':
            return {'match': 'needs_input',
                    'message': resolved_window.get('reason') or 'No encontré la aplicación que quieres enfocar.'}
        window = resolved_window['window']
        if 'axx.desktop.window.focus' not in getattr(commands, 'commands', {}):
            return None
        return {'match': 'exact', 'command_id': 'axx.desktop.window.focus',
                'inputs': {'window_id': format(int(window['window_id']), 'x'), 'pid': int(window['pid'])},
                'parameters': commands.commands['axx.desktop.window.focus'].get('parameters', {}),
                'target_window': {'window_id': window.get('window_id'), 'pid': window.get('pid'),
                                  'title': window.get('title'), 'process_name': window.get('process_name')}}
    if not isinstance(intent, dict) or intent.get('intent') not in ('window_state', 'scroll', 'point_control'):
        return None
    resolved_window = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                 last=auto_window.last_target(conversation_id))
    if resolved_window.get('status') == 'AMBIGUOUS':
        return {'match': 'needs_input',
                'message': 'Encontré varias ventanas posibles: ' + '; '.join(
                    str(c.get('title') or c.get('app') or 'ventana') for c in (resolved_window.get('candidates') or [])[:4]) +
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
        fast['target_window'] = {'window_id': window.get('window_id'), 'pid': window.get('pid'),
                                 'title': window.get('title'), 'process_name': window.get('process_name')}
        fast['parameters'] = commands.commands[fast['command_id']].get('parameters', {})
        return fast
    if isinstance(fast, dict) and fast.get('match') in ('ambiguous', 'needs_input', 'not_found',
                                                       'unauthorized', 'needs_observation', 'unsupported'):
        return {'match': 'needs_input',
                'message': fast.get('message') or 'Necesito un poco más de detalle para esa acción.'}
    return None


def resolve_local(commands: Any, text: str, source: str, conversation_id: str) -> dict[str, Any] | None:
    if commands is None or not text or len(text) > 500:
        return None
    follow = resolve_followup(commands, text, conversation_id)
    if follow is not None:
        return follow
    fast_natural = _fast_natural_command(commands, text, source, conversation_id)
    if fast_natural is not None:
        return fast_natural
    try:
        resolved = commands.resolve(text, source, None, '')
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
    if command_id == 'axx.desktop.window.close':
        from backend.workspaces import auto_window
        picked = auto_window.resolve_window(text, conversation_id=conversation_id,
                                           last=auto_window.last_target(conversation_id))
        if picked.get('status') == 'AMBIGUOUS':
            return {'match': 'needs_input',
                    'message': 'Encontré varias ventanas equivalentes: ' + '; '.join(
                        str(c.get('title') or c.get('app') or 'ventana') for c in (picked.get('candidates') or [])[:4]) +
                               '. ¿Cuál quieres cerrar?'}
        if picked.get('status') == 'FOUND':
            window = picked['window']
            inputs = {'window_id': format(int(window['window_id']), 'x'), 'pid': int(window['pid'])}
            try:
                from backend.actions import windows_automation as uia
                birth = uia.process_started(int(window['pid']))
                if birth:
                    inputs['expected_process_started'] = str(birth)
            except Exception:
                pass
            if window.get('title'):
                inputs['expected_title'] = str(window['title'])
            resolved = {**resolved, 'inputs': inputs, 'target_window': window}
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
        if command_id == 'axx.desktop.window.state':
            action = ((receipt.get('inputs') or {}).get('action') if isinstance(receipt.get('inputs'), dict) else None)
            return {
                'minimize': 'Listo, minimicé la ventana solicitada.',
                'maximize': 'Listo, maximicé la ventana solicitada.',
                'restore': 'Listo, restauré la ventana solicitada.',
                'move_resize': 'Listo, moví y redimensioné la ventana solicitada.',
            }.get(action, 'Listo, actualicé la ventana solicitada.')
        past = {
            'axx.desktop.window.close': 'Listo, cerré la ventana solicitada.',
            'axx.desktop.window.focus': 'Listo, puse la ventana en primer plano.',
            'axx.app.close': 'Listo, cerré la aplicación solicitada.',
            'axx.desktop.installed_app': 'Listo, abrí la aplicación.',
            'axx.desktop.open_app': 'Listo, abrí la aplicación.',
            'axx.desktop.open_url': 'Listo, abrí la página.',
            'axx.app.open': 'Listo, abrí la aplicación.',
            'axx.desktop.pointer.move': 'Listo, moví el puntero a la posición solicitada.',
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
    target_identity = resolved.get('target_window')
    if target_identity is None:
        window = inputs.get('window_id') if isinstance(inputs, dict) else None
        pid = inputs.get('pid') if isinstance(inputs, dict) else None
        if isinstance(window, str):
            try:
                window = int(window, 16)
            except ValueError:
                window = None
        if isinstance(window, int) and isinstance(pid, int):
            try:
                from backend.workspaces import auto_window
                target_identity = auto_window.current_identity(window, pid)
            except Exception:
                target_identity = None
    allowed, reason = permissions.authorize_command(conversation_id, command_id, inputs,
                                                    risk=command.get('risk'), target_identity=target_identity)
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
