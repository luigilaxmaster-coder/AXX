"""Adapter connecting the LIVE engine to AXX's existing CommandService.

No new executor, permission broker or action catalogue is created here: the
adapter resolves the deterministic order through ``backend.simplicity`` and
delegates prepare/execute/verification to the existing CommandService and
ActionExecutor.
"""
from __future__ import annotations

import copy
import re
from typing import Any

# What a spoken or Gemini «order» may become. Everything else stays with the chat model and its approvals.
ORDER_COMMANDS = frozenset((
    'axx.desktop.open_app', 'axx.desktop.installed_app', 'axx.desktop.open_url', 'axx.desktop.search', 'axx.desktop.explorer.folder',
    'axx.app.browse', 'axx.app.youtube', 'axx.desktop.media_key', 'axx.desktop.spotify.play', 'axx.desktop.window.focus',
    'axx.desktop.window.state', 'axx.desktop.window.close', 'axx.desktop.pointer.move', 'axx.file.find'))
# AXX's own sections: the chat already knows how to open them, so never look for a program with that name.
OWN_SECTIONS = re.compile(r'(?:los\s+|las\s+|el\s+|la\s+|mis?\s+)?(?:magic\s+pen|spaces?|acts?|chat|biblioteca|code\s+studio|companion|nexus|notch|design\s+(?:lab|studio)|'
                          r'(?:\w+\s+){1,3}de\s+axx)')
_GO_TO = re.compile(r'(?:ve|vete|pasa|pasame|pasate|cambia|cambiate|enfoca|muestrame|ensename|trae|traeme|regresa|vuelve|llevame)\s+(?:a\s+|al\s+|para\s+)?(?:la\s+ventana\s+de\s+|el\s+|la\s+)?(.+?)(?:\s+al\s+frente)?')
_PLACE = re.compile(r'(?:pon|ponme|mueve|pasa|manda|lleva|tira|coloca|deja)\s+(?:el\s+|la\s+)?(.+?)\s+(?:(?:a|en|hacia)\s+la\s+(izquierda|derecha)|(?:a|en|para)?\s*(?:al|la|el)\s+(otr[oa]|segund[oa])\s+(?:pantalla|monitor)|(?:en\s+|a\s+)?(grande|pantalla\s+completa))')

from backend import simplicity
from backend.actions.desktop import APPS, plain
from backend.live.protocol import _ASKS, money_word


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

    @staticmethod
    def _input(semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """Bind keys, dictation or scrolling to the window the owner is using, observed now."""
        from backend.workspaces import auto_window
        picked = auto_window.resolve_window('', conversation_id=conversation_id,
                                            last=auto_window.last_target(conversation_id))
        window = picked.get('window') if picked.get('status') == 'FOUND' else None
        observed = simplicity._observed_window(window) if window else None
        if not observed:
            return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True,
                    'error': 'No veo ninguna ventana abierta donde hacerlo.'}
        return {'command_id': 'axx.desktop.input', 'target_window': simplicity._window_identity_payload(window),
                'inputs': LiveActionRuntime._input_fields(semantic, observed['observation'])}

    @staticmethod
    def _input_fields(semantic: dict[str, Any], obs: dict[str, Any]) -> dict[str, Any]:
        given = semantic.get('inputs') or {}
        inputs: dict[str, Any] = {'window_id': int(obs['window_id']), 'pid': int(obs['pid']),
                                  'observation_id': str(obs['observation_id'])}
        if semantic.get('action') == 'scroll':
            bounds = obs['window_bounds']
            size = min(2000, max(60, abs(int(semantic.get('magnitude') or given.get('magnitude') or 300))))
            down = (semantic.get('direction') or given.get('direction')) != 'up'
            return {**inputs, 'action': 'scroll', 'x': int(bounds['x']) + int(bounds['width']) // 2,
                    'y': int(bounds['y']) + int(bounds['height']) // 2, 'delta_x': 0, 'delta_y': -size if down else size}
        if semantic.get('action') == 'type_text':
            return {**inputs, 'action': 'type_text', 'text': given['text']}
        arrows = {'Left': 'ArrowLeft', 'Right': 'ArrowRight', 'Up': 'ArrowUp', 'Down': 'ArrowDown'}
        return {**inputs, 'action': 'hotkey', 'keys': [arrows.get(key, key) for key in given['keys']]}

    @staticmethod
    def _placed(order: str) -> dict[str, Any] | None:
        """«ve a Chrome», «pon Word a la izquierda», «pasa Spotify al otro monitor»: orders about one open program."""
        from backend.actions.fast_path import resolve_fast_path
        from backend.workspaces import auto_window
        if (match := _PLACE.fullmatch(order)) and (windows := auto_window.app_windows(match[1])):
            wanted = f'mueve la ventana a la {match[2]}' if match[2] else 'mueve la ventana a la otra pantalla' if match[3] else 'maximiza la ventana'
            observed = simplicity._observed_window(windows[0])
            placed = observed and resolve_fast_path(wanted, 'voice', observed_window=observed)
            return placed and {**placed, 'target_window': simplicity._window_identity_payload(windows[0])}
        if (match := _GO_TO.fullmatch(order)) and (windows := auto_window.app_windows(match[1])):
            return {'match': 'exact', 'command_id': 'axx.desktop.window.focus', 'inputs': simplicity._window_command_inputs(windows[0]),
                    'target_window': simplicity._window_identity_payload(windows[0])}
        return None

    @staticmethod
    def _click(semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """Press one visible control whose name is what the owner said; never a guess between two."""
        from backend.actions.smart_pointing import resolve_semantic_target
        from backend.workspaces import auto_window
        picked = auto_window.resolve_window('', conversation_id=conversation_id, last=auto_window.last_target(conversation_id))
        window = picked.get('window') if picked.get('status') == 'FOUND' else None
        try:
            observed = simplicity._observed_window(window, controls=True) if window else None
        except (OSError, ValueError):
            observed = None
        stop = {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True}
        if not observed:
            return {**stop, 'error': 'No pude mirar los botones de esa ventana.'}
        name = semantic['target']
        if semantic.get('tab'):
            observed['controls'] = [row for row in observed['controls'] if row.get('control_type') == 'ControlType.TabItem']
        found = resolve_semantic_target(observed, name)
        if found['status'] != 'found':
            kind = 'una pestaña' if semantic.get('tab') else 'un botón'
            return {**stop, 'error': f'Veo varios que dicen «{name}». Dime cuál.' if found['status'] == 'ambiguous'
                    else f'No veo {kind} que diga «{name}» en esa ventana.'}
        # The screen decides what a button does, not the word he used: «confirmar» may be «Confirmar pago».
        label = re.sub(r'\s+', ' ', plain(found['label'])).strip()
        if not semantic.get('tab') and money_word(label):
            return {**stop, 'error': f'Ese botón dice «{found["label"]}»; ese lo pulsas tú.'}
        if not semantic.get('tab') and not re.match(rf'{re.escape(plain(name).strip())}(?!\w)', label):
            return {**stop, 'error': f'No veo un botón que diga «{name}»; el más parecido dice «{found["label"]}».'}
        obs = observed['observation']
        return {'command_id': 'axx.desktop.input', 'target_window': simplicity._window_identity_payload(window), 'label': found['label'][:60],
                'inputs': {'window_id': int(obs['window_id']), 'pid': int(obs['pid']), 'observation_id': str(obs['observation_id']),
                           'action': 'click', 'x': int(found['point']['x']), 'y': int(found['point']['y'])}}

    def _close(self, name: str, conversation_id: str) -> dict[str, Any]:
        """Close only a window whose own program carries the name the owner said."""
        from backend.workspaces import auto_window
        windows = auto_window.app_windows(name)
        label = APPS[name][0] if name in APPS else name
        if len(windows) == 1:
            return {'command_id': 'axx.desktop.window.close',
                    'inputs': simplicity._window_command_inputs(windows[0], expected_title=True),
                    'target_window': simplicity._window_identity_payload(windows[0])}
        if windows:
            simplicity._store_clarification(conversation_id, {'kind': 'close', 'text': f'cierra {name}', 'candidates': [
                {'window_id': w['window_id'], 'pid': w['pid'], 'title': w['title'],
                 'app': w.get('app_key') or w.get('process_name')} for w in windows[:6]]})
        return {'command_id': 'axx.desktop.window.close', 'inputs': {}, 'needs_observation': True,
                'candidates': [simplicity._window_identity_payload(w) for w in windows[:6]],
                'error': f'Tienes {len(windows)} ventanas de {label}. ¿La primera, la segunda…? Dime cuál cierro.' if windows
                else f'No veo ninguna ventana de {label} abierta.'}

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
        direct = action in ('hotkey', 'back', 'type_text', 'scroll', 'click_name')
        if action == 'open_app' and OWN_SECTIONS.fullmatch(re.sub(r'^\w+\s+', '', plain(text).strip(' .!'))):
            return {'command_id': None, 'inputs': {}, 'unmatched': True}
        try:
            resolved = None if direct else simplicity.resolve_local(commands, text, 'voice', conversation_id)
            if action == 'order' and (placed := self._placed(semantic['order'])):
                resolved = placed
            if action == 'order' and (not resolved or resolved.get('match') != 'exact') and semantic['order'] != text:
                resolved = simplicity.resolve_local(commands, semantic['order'], 'voice', conversation_id) or resolved
        except Exception as exc:
            resolved = None
            resolve_error = str(exc)[:240]
        else:
            resolve_error = None
        if isinstance(resolved, dict) and resolved.get('match') == 'exact' and resolved.get('command_id') in known:
            result = resolved
        if result is None and action == 'order' and (found := re.fullmatch(r'(?:busca|buscar|buscame|búscame|googlea)\s+(?:en\s+(youtube|google|internet)\s+)?(.+)', text.strip(' .'), re.I)) and _ASKS.search(found[2]):
            # «busca cómo abrir y cerrar un PDF»: one question to look for, not two orders.
            result = {'command_id': 'axx.desktop.search', 'inputs': {'engine': 'youtube' if plain(found[1] or '') == 'youtube' else 'google', 'query': found[2][:500]}}
        if action == 'order':
            if result is None or result['command_id'] not in ORDER_COMMANDS and not (
                    result['command_id'] == 'axx.desktop.input' and result['inputs'].get('action') == 'scroll'):
                message = (resolved or {}).get('message') if result is None else None
                return {'command_id': None, 'inputs': {}, 'unmatched': not message,
                        'error': message or resolve_error or 'No es una orden que pueda hacer yo solo.'}
        elif direct:
            if 'axx.desktop.input' not in known:
                return {'command_id': None, 'inputs': {}, 'error': 'El control del teclado y el ratón no está disponible.'}
            result = (self._click if action == 'click_name' else self._input)(semantic, conversation_id)
            if result.get('needs_observation'):
                return result
        if result is None and action == 'open_app':
            application = str(inputs.get('application') or '').strip()
            app_key = application.casefold()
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
            elif app_key in APPS and 'axx.desktop.open_app' in known:
                result = {'command_id': 'axx.desktop.open_app', 'inputs': {'app': app_key}}
            elif semantic.get('maybe_talk') and not (picked or {}).get('message'):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            else:
                resolved = picked or resolved
                resolve_error = (resolved or {}).get('message') or f'No encontré {application} instalado en esta PC.'
        elif result is None and action == 'close_app' and str(inputs.get('application') or '').strip():
            result = self._close(str(inputs['application']).strip(), conversation_id)
            if semantic.get('maybe_talk') and result.get('needs_observation') and not result['candidates'] and not simplicity._names_known_app(inputs['application']):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            if result.get('needs_observation'):
                return result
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
        elif result is None and action == 'switch_window':
            window = semantic.get('window') if isinstance(semantic.get('window'), dict) else None
            if window is None:
                from backend.workspaces import auto_window
                # Windows lists windows front to back: the second one is where the owner was before.
                window = next(iter(auto_window.list_candidates()[1:]), None)
            if window and window.get('window_id') and window.get('pid') and 'axx.desktop.window.focus' in known:
                result = {'command_id': 'axx.desktop.window.focus',
                          'inputs': simplicity._window_command_inputs(window),
                          'target_window': simplicity._window_identity_payload(window)}
            else:
                return {'command_id': 'axx.desktop.window.focus', 'inputs': {},
                        'needs_observation': True, 'error': 'No hay otra ventana observada disponible.'}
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
                         'risk': command.get('risk'), 'title': command.get('title'), 'label': result.get('label')},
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
        window = plan.get('target_window')
        if command_id == 'axx.desktop.input' and window and action.get('action') in ('hotkey', 'back', 'type_text', 'scroll'):
            # Pressing LIVE leaves AXX in front: bring the owner's window back before any key, and look again.
            observed = simplicity._observed_window(window)
            if observed and observed['observation'].get('foreground_window_id') not in (None, window['window_id']):
                front = simplicity.execute_local_command(
                    commands, runtime, conversation_id=conversation_id, chat=chat, source='voice',
                    resolved={'command_id': 'axx.desktop.window.focus', 'inputs': simplicity._window_command_inputs(window),
                              'target_window': window},
                    operation_id=plan['operation_id'] + '-focus', live_session_id=snapshot['live_session_id'],
                    expected_generation=plan['authorization'].get('permission_generation'))
                if not simplicity.verified_command_receipt(front.get('receipt')):
                    return {'state': 'failed', 'error': {'code': 'FOCUS_FAILED',
                                                         'message': 'No pude traer esa ventana al frente; no envié nada.'}}
                observed = simplicity._observed_window(window)
            if not observed:
                return {'state': 'failed', 'error': {'code': 'WINDOW_GONE', 'message': 'Esa ventana ya no está abierta.'}}
            resolved['inputs'] = self._input_fields(action, observed['observation'])
        outcome = simplicity.execute_local_command(commands, runtime, conversation_id=conversation_id,
                                                   chat=chat, resolved=resolved, source='voice',
                                                   operation_id=plan['operation_id'],
                                                   live_session_id=snapshot['live_session_id'],
                                                   expected_generation=plan['authorization'].get('permission_generation'),
                                                   owner_spoken=plan.get('owner_order') is True,
                                                   owner_approved=plan.get('owner_said_yes') is True)
        waiting = outcome.get('receipt') if isinstance(outcome.get('receipt'), dict) else {}
        if waiting.get('state') == 'awaiting_approval' and known[command_id].get('risk') == 'local_state':
            # LIVE asks out loud and prepares it again on «sí»; left pending it would block the chat's next orders.
            commands.cancel(waiting['operation_id'])
            return {'state': 'awaiting_permission', 'needs_permission': True, 'approvable': True, 'command_id': command_id,
                    'inputs': resolved['inputs'], 'operation_id': waiting['operation_id']}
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
