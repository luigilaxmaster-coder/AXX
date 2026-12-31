"""Authorization scope comes from trusted session/observation context, never tool payloads."""
from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend import simplicity
from backend.live.service import LiveService, LiveSession, default_profile


class AuthorizationContextTests(unittest.TestCase):
    def test_target_identity_filters_model_scope_fields(self):
        resolved = {
            'command_id': 'axx.desktop.window.focus',
            'inputs': {'window_id': '0x20', 'pid': 42,
                       'workspace_id': 'spoof-workspace', 'space_id': 'spoof-space',
                       'act_id': 'spoof-act'},
            'target_window': {'window_id': 32, 'pid': 42, 'process_started': 'observed-birth',
                              'process_name': 'editor.exe', 'app_key': 'editor', 'title': 'Editor',
                              'workspace_id': 'spoof-workspace', 'space_id': 'spoof-space',
                              'act_id': 'spoof-act'},
        }

        self.assertEqual(simplicity._trusted_authorization_target(resolved), {
            'window_id': 32, 'pid': 42, 'process_started': 'observed-birth',
            'process_name': 'editor.exe', 'app_key': 'editor', 'title': 'Editor',
        })

    def test_local_command_passes_only_observed_target_identity_to_broker(self):
        permissions = SimpleNamespace(
            status=Mock(return_value={}),
            authorize_command=Mock(return_value=(False, 'scope mismatch')),
            set_pending=Mock(),
        )
        runtime = SimpleNamespace(permissions=permissions, computer_use=None, sentinel=None)
        commands = SimpleNamespace(commands={'axx.desktop.window.focus': {'title': 'Cambiar ventana'}})
        resolved = {
            'command_id': 'axx.desktop.window.focus',
            'inputs': {'window_id': '0x20', 'pid': 42, 'act_id': 'model-act'},
            'target_window': {'window_id': 32, 'pid': 42, 'process_started': 'birth',
                              'title': 'Editor', 'act_id': 'model-act', 'space_id': 'model-space'},
        }

        result = simplicity.execute_local_command(commands, runtime, conversation_id='chat-1',
                                                  chat={}, resolved=resolved)

        self.assertTrue(result['needs_permission'])
        kwargs = permissions.authorize_command.call_args.kwargs
        self.assertEqual(kwargs['target_identity'], {
            'window_id': 32, 'pid': 42, 'process_started': 'birth', 'title': 'Editor',
        })
        self.assertEqual(permissions.authorize_command.call_args.args[0], 'chat-1')

    def test_live_initiative_uses_same_sanitized_target_and_session_scope(self):
        conversation_id, live_session_id = 'chat-live-1', 'live-session-1'
        command_id = 'axx.desktop.window.focus'
        target = {'window_id': 32, 'pid': 42, 'process_started': 'observed-birth',
                  'process_name': 'editor.exe', 'title': 'Editor',
                  'space_id': 'proposal-spoof', 'act_id': 'proposal-spoof'}
        resolved = {
            'command_id': command_id, 'inputs': {'window_id': '0x20', 'pid': 42,
                                                  'space_id': 'input-spoof', 'act_id': 'input-spoof'},
            'target_window': target,
            'resolved': {'matched': True, 'risk': 'desktop_open'},
        }

        class Broker:
            def __init__(self):
                self.target_identity = None
                self.evaluation = None

            def _command_request(self, _command_id, _inputs, _risk, target_identity):
                self.target_identity = target_identity
                return {'effect': 'input', 'identity': target_identity or {}}

            def evaluate(self, cid, request, *, live_session_id=None):
                self.evaluation = (cid, request, live_session_id)
                return {'decision': 'ALLOW'}

        broker = Broker()
        session = LiveSession(live_session_id=live_session_id, conversation_id=conversation_id,
                              presence_session_id='presence-1', mission_id='mission-1',
                              profile=default_profile(), level='P3', presence_fence=7,
                              now_mono=1.0, now_wall=1.0)
        presence = SimpleNamespace(evaluate_initiative=lambda *_args, **kwargs: {
            'decision': 'ALLOW' if kwargs.get('authorized') else 'DENY',
            'authorized': kwargs.get('authorized'),
        })
        runtime = SimpleNamespace(command_service=SimpleNamespace(commands={
            command_id: {'execution_enabled': True, 'risk': 'desktop_open'},
        }))
        service = object.__new__(LiveService)
        service._lock = threading.RLock()
        service._sessions = {live_session_id: session}
        service._presence = presence
        service._presence_fence = lambda _session: 7
        service._broker = lambda: broker
        service._resolve_reflex_timed = lambda *_args: {'kind': 'reflex', 'action': 'focus'}
        service.runtime_getter = lambda: runtime
        service.action_resolver = lambda *_args: resolved

        result = service.evaluate_initiative(live_session_id, {
            'effect': 'act', 'text': 'enfoca Editor',
            'target_identity': {'space_id': 'proposal-spoof', 'act_id': 'proposal-spoof'},
        })

        self.assertTrue(result['authorized'])
        self.assertEqual(broker.target_identity, {
            'window_id': 32, 'pid': 42, 'process_started': 'observed-birth',
            'process_name': 'editor.exe', 'title': 'Editor',
        })
        self.assertEqual(broker.evaluation[0], conversation_id)
        self.assertEqual(broker.evaluation[2], live_session_id)

    def test_window_ids_without_observed_target_are_reobserved_before_authorization(self):
        resolved = {'inputs': {'window_id': '0x20', 'pid': 42, 'act_id': 'spoof'}}
        current = {'window_id': 32, 'pid': 42, 'process_started': 'fresh-birth',
                   'title': 'Editor', 'space_id': 'not-in-identity'}
        with patch('backend.workspaces.auto_window.current_identity', return_value=current) as observe:
            identity = simplicity._trusted_authorization_target(resolved)

        observe.assert_called_once_with(32, 42)
        self.assertEqual(identity, {'window_id': 32, 'pid': 42, 'process_started': 'fresh-birth', 'title': 'Editor'})


if __name__ == '__main__':
    unittest.main()
