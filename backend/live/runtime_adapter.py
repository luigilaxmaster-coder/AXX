"""Adapter connecting the LIVE engine to AXX's existing CommandService.

No new executor, permission broker or action catalogue is created here: the
adapter resolves the deterministic order through ``backend.simplicity`` and
delegates prepare/execute/verification to the existing CommandService and
ActionExecutor.
"""
from __future__ import annotations

import copy
from typing import Any

from backend import simplicity


class LiveActionRuntime:
    def __init__(self, commands: Any, chats: Any = None, runtime_getter=None,
                 computer_use: Any = None, sentinel: Any = None):
        self.commands = commands
        self.chats = chats
        self.runtime_getter = runtime_getter
        self.computer_use = computer_use
        self.sentinel = sentinel

    def _chat(self, conversation_id: str) -> dict[str, Any]:
        if self.chats is not None:
            try:
                chat = self.chats.get(conversation_id)
                if isinstance(chat, dict):
                    return chat
            except Exception:
                pass
        return {'id': conversation_id, 'connect_id': conversation_id}

    def _runtime(self) -> Any:
        runtime = self.runtime_getter() if self.runtime_getter else None
        if runtime is None:
            return None
        if getattr(runtime, 'computer_use', None) is None and self.computer_use is not None:
            runtime.computer_use = self.computer_use
        if getattr(runtime, 'sentinel', None) is None and self.sentinel is not None:
            runtime.sentinel = self.sentinel
        return runtime

    def resolve(self, snapshot: dict[str, Any], semantic: dict[str, Any], text: str) -> dict[str, Any]:
        """Resolve a REFLEX semantic into a typed existing command without side effects."""
        commands = self.commands
        conversation_id = str(snapshot.get('conversation_id') or '')
        action = semantic.get('action')
        command_id = semantic.get('command_id')
        inputs = copy.deepcopy(semantic.get('inputs') or {})
        if commands is None or not hasattr(commands, 'commands'):
            return {'command_id': command_id, 'inputs': inputs, 'resolved': None}
        known = getattr(commands, 'commands', {})
        result: dict[str, Any] | None = None
        # Prefer the existing natural resolver and its window/observation bindings.
        try:
            resolved = simplicity.resolve_local(commands, text, 'voice', conversation_id)
        except Exception as exc:
            resolved = None
            resolve_error = str(exc)[:240]
        else:
            resolve_error = None
        if isinstance(resolved, dict) and resolved.get('match') == 'exact' and resolved.get('command_id') in known:
            result = resolved
        if result is None and action == 'open_app':
            application = str(inputs.get('application') or '').strip()
            app_key = application.casefold()
            alias = {'calculator': 'calculator', 'calculadora': 'calculator', 'settings': 'settings',
                     'configuracion': 'settings', 'configuración': 'settings', 'msedge': 'edge',
                     'winword': 'word', 'code': 'visual studio code'}
            query = alias.get(app_key, app_key)
            # Variants such as "Abri la calculadora." reach here when the chat
            # resolver did not match verbatim; retry through the same deterministic
            # resolver with a canonical imperative, then use the desktop commands
            # (never axx.app.open, which depends on the remote MCP bridge).
            try:
                picked = simplicity.resolve_local(commands, f'Abre {application}', 'voice', conversation_id)
            except Exception:
                picked = None
            if isinstance(picked, dict) and picked.get('match') == 'exact' and picked.get('command_id') in known:
                result = picked
            else:
                target = {'command_id': 'axx.desktop.open_app', 'inputs': {'app': query}}
                if 'axx.desktop.open_app' not in known:
                    target = {'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': query}}
                if target['command_id'] in known:
                    result = target
        elif result is None and action in ('close_active', 'close_app'):
            target_app = str(inputs.get('application') or '').strip()
            from backend.workspaces import auto_window
            # Close requires a concrete observed window identity (window_id + pid);
            # never send an application-only axx.app.close that cannot be admitted.
            picked = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                last=auto_window.last_target(conversation_id))
            if picked.get('status') != 'FOUND' and target_app:
                picked = auto_window.resolve_window(target_app, conversation_id=conversation_id,
                                                    last=auto_window.last_target(conversation_id))
            if picked.get('status') == 'FOUND':
                window = picked.get('window') or {}
                candidate = {'command_id': 'axx.desktop.window.close',
                             'inputs': simplicity._window_command_inputs(window, expected_title=True),
                             'target_window': simplicity._window_identity_payload(window)}
            elif picked.get('status') == 'AMBIGUOUS':
                return {'command_id': 'axx.desktop.window.close', 'inputs': {},
                        'needs_observation': True,
                        'candidates': [simplicity._window_identity_payload(c) for c in (picked.get('candidates') or [])[:6]],
                        'error': 'Hay varias ventanas equivalentes; elige una.'}
            else:
                return {'command_id': 'axx.desktop.window.close', 'inputs': {},
                        'needs_observation': True,
                        'error': 'No hay una ventana observada que coincida; enfoca o abre la aplicación antes de cerrarla.'}
            if candidate['command_id'] in known:
                result = candidate
        elif result is None and action == 'scroll':
            # Existing fast path binds scroll to a fresh observed window.
            from backend.actions.fast_path import resolve_fast_path
            try:
                picked = simplicity.resolve_local(commands, 'Baja un chin' if semantic.get('direction') == 'down' else 'Sube un chin',
                                                  'voice', conversation_id)
            except Exception:
                picked = None
            if isinstance(picked, dict) and picked.get('match') == 'exact':
                result = picked
            else:
                return {'command_id': 'axx.desktop.input', 'inputs': {},
                        'needs_observation': True,
                        'error': 'Necesito observar la ventana autorizada antes de desplazar.'}
        elif result is None and action == 'switch_window':
            window = semantic.get('window') if isinstance(semantic.get('window'), dict) else None
            if window and window.get('window_id') and window.get('pid') and 'axx.desktop.window.focus' in known:
                result = {'command_id': 'axx.desktop.window.focus',
                          'inputs': simplicity._window_command_inputs(window),
                          'target_window': simplicity._window_identity_payload(window)}
            else:
                return {'command_id': 'axx.desktop.window.focus', 'inputs': {},
                        'needs_observation': True, 'error': 'No hay otra ventana observada disponible.'}
        elif result is None and action == 'back':
            # Back navigation uses the existing window-state/input owner with an
            # actual observation; no synthetic coordinates or shell commands.
            try:
                picked = simplicity.resolve_local(commands, 'Ve atrás', 'voice', conversation_id)
            except Exception:
                picked = None
            if isinstance(picked, dict) and picked.get('match') == 'exact':
                result = picked
            else:
                return {'command_id': 'axx.desktop.input', 'inputs': {},
                        'needs_observation': True,
                        'error': 'Necesito observar la ventana activa antes de navegar atrás.'}
        elif result is None and action in ('point', 'click_point'):
            point = semantic.get('point')
            if action == 'point' and isinstance(point, dict) and type(point.get('x')) is int and type(point.get('y')) is int \
                    and 'axx.desktop.pointer.move' in known:
                result = {'command_id': 'axx.desktop.pointer.move',
                          'inputs': {'x': point['x'], 'y': point['y']}}
            else:
                return {'command_id': command_id or 'axx.desktop.input', 'inputs': {},
                        'needs_observation': True,
                        'error': 'Necesito un punto o control observado con identidad verificada.'}
        if result is None:
            message = resolve_error or 'No encontré una acción tipada verificable para esa orden.'
            return {'command_id': command_id, 'inputs': inputs, 'error': message,
                    'resolved': resolved if isinstance(resolved, dict) else None}
        command = known.get(result.get('command_id'), {})
        result = {
            **result,
            'command_id': result['command_id'],
            'inputs': dict(result.get('inputs') or {}),
            'target_window': result.get('target_window'),
            'resolved': {'matched': True, 'command_id': result['command_id'],
                         'risk': command.get('risk'), 'title': command.get('title')},
        }
        return result

    def execute(self, snapshot: dict[str, Any], action: dict[str, Any], text: str,
                plan: dict[str, Any]) -> dict[str, Any]:
        """Prepare and execute through CommandService; return its verified receipt."""
        commands = self.commands
        runtime = self._runtime()
        conversation_id = str(snapshot.get('conversation_id') or '')
        command_id = plan.get('command_id')
        known = getattr(commands, 'commands', {})
        binding = plan.get('resolved')
        if (not isinstance(binding, dict) or binding.get('matched') is not True
                or binding.get('command_id') != command_id or command_id not in known
                or not plan.get('operation_id') or not snapshot.get('live_session_id')
                or (plan.get('authorization') or {}).get('decision') != 'ALLOW'):
            return {'state': 'blocked', 'error': {'code': 'LIVE_BINDING_REQUIRED',
                                                 'message': 'Falta la acción autorizada de esta sesión.'}}
        resolved = {'command_id': command_id, 'inputs': dict(plan.get('inputs') or {}),
                    'pointing': copy.deepcopy(plan.get('pointing')),
                    'observation': copy.deepcopy(plan.get('observation')),
                    'overlay_annotation': copy.deepcopy(plan.get('overlay_annotation')),
                    'target_window': plan.get('target_window'),
                    'parameters': known[command_id].get('parameters', {})}
        if runtime is None:
            return {'state': 'failed', 'error': {'code': 'NO_RUNTIME',
                                                 'message': 'El runtime de permisos no está disponible.'}}
        chat = self._chat(conversation_id)
        outcome = simplicity.execute_local_command(commands, runtime, conversation_id=conversation_id,
                                                   chat=chat, resolved=resolved, source='voice',
                                                   operation_id=plan['operation_id'],
                                                   live_session_id=snapshot['live_session_id'],
                                                   expected_generation=plan['authorization'].get('permission_generation'))
        if outcome.get('needs_permission') or (outcome.get('receipt') or {}).get('state') == 'awaiting_approval':
            return {'state': 'awaiting_permission', 'needs_permission': True,
                    'reason': outcome.get('reason') or outcome.get('content'),
                    'content': outcome.get('content'),
                    'command_id': resolved.get('command_id'), 'inputs': resolved.get('inputs'),
                    'operation_id': (outcome.get('receipt') or {}).get('operation_id') if isinstance(outcome.get('receipt'), dict) else None}
        receipt = outcome.get('receipt')
        if isinstance(receipt, dict):
            receipt = dict(receipt)
            receipt.setdefault('content', outcome.get('content'))
            extra = outcome.get('extra') if isinstance(outcome.get('extra'), dict) else None
            if extra:
                receipt['extra'] = extra
                if isinstance(extra.get('axx_pointing'), dict):
                    receipt['pointing'] = extra['axx_pointing']
            if receipt.get('operation_id'):
                receipt['live_operation_id'] = plan.get('operation_id')
            return receipt
        return {'state': 'failed', 'command_id': resolved.get('command_id'), 'inputs': resolved.get('inputs'),
                'error': {'code': 'NO_RECEIPT', 'message': outcome.get('error') or outcome.get('content') or 'Sin recibo del ejecutor.'}}

    def cancel(self, conversation_id: str, operation_id: str, reason: str = '') -> bool:
        commands = self.commands
        if commands is None:
            return False
        try:
            result = commands.cancel(operation_id)
            return isinstance(result, dict) and result.get('state') == 'cancelled'
        except Exception:
            return False
