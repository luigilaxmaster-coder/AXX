"""UIA provenance and LIVE pointing fixtures; no capture, OS reads or input."""
import copy
from contextlib import nullcontext
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend import simplicity
from backend.actions import windows_automation as uia
from backend.live.runtime_adapter import LiveActionRuntime
from backend.live import protocol
from backend.tests.test_freefall_live import make_service, create_attached


class VerifiedPointingTests(unittest.TestCase):
    def setUp(self):
        self.geometry = {'window_bounds': {'x': -1800, 'y': 20, 'width': 1200, 'height': 900},
            'monitors': [{'id': '-1920,0,0,1080', 'x': -1920, 'y': 0, 'width': 1920, 'height': 1080}],
            'pid': 7, 'dpi': 144, 'minimized': False}
        self.observation = {**copy.deepcopy(self.geometry), 'observation_id': 'backend-point-fixture',
            'session_id': uia.OBSERVATION_SESSION_ID, 'window_id': 99, 'pid': 7,
            'process_started': '123456789', 'completed_monotonic': 100.0,
            'coordinate_system': 'physical_virtual_desktop_pixels'}
        self.control = {'control_id': 'c' * 64, 'name': 'Confirmar', 'enabled': True, 'offscreen': False,
            'control_type': 'ControlType.Button', 'bounds': {'x': -1500, 'y': 200, 'width': 100, 'height': 50}}
        self.observed = {'observation': self.observation, 'controls': [self.control], 'truncated': False}
        self.pointing = {'status': 'found', 'source': 'uia', 'control_id': self.control['control_id'],
            'bounds': copy.deepcopy(self.control['bounds']), 'point': {'x': -1450, 'y': 225}, 'label': 'Confirmar'}
        self.addCleanup(lambda: uia._observations.pop('backend-point-fixture', None))
        self.enterContext(patch.object(uia.time, 'monotonic', return_value=101.0))
        self.enterContext(patch.object(uia.time, 'time', return_value=2000000000.0))
        self.enterContext(patch.object(uia, 'observe_geometry', side_effect=lambda hwnd: copy.deepcopy(self.geometry)))
        self.enterContext(patch.object(uia, 'process_started', return_value='123456789'))
        self.remember()

    def remember(self):
        uia._remember_observation(self.observed)

    def metadata(self):
        return uia.verified_pointing_metadata(self.pointing, self.observation)

    def test_negative_physical_coordinates_real_monitor_and_bounded_age(self):
        result = self.metadata()
        self.assertEqual(result['point'], {'x': -1450, 'y': 225})
        self.assertEqual(result['monitor_origin'], {'x': -1920, 'y': 0})
        self.assertEqual((result['surface_width'], result['surface_height']), (1920, 1080))
        self.assertEqual(result['dpi'], 144)
        self.assertEqual(result['expires_at_ms'], 2000000009000)

    def test_absent_backend_reference_is_not_client_provenance(self):
        self.observation['observation_id'] = 'invented-client-reference'
        with self.assertRaises(ValueError):
            self.metadata()

    def test_stale_observation_and_reused_process_are_rejected(self):
        with patch.object(uia.time, 'monotonic', return_value=110.1), self.assertRaises(ValueError):
            self.metadata()
        with patch.object(uia, 'process_started', return_value='replacement-process'), self.assertRaises(ValueError):
            self.metadata()

    def test_changed_pid_geometry_dpi_and_monitor_are_rejected(self):
        original = copy.deepcopy(self.geometry)
        for key, value in (('pid', 8), ('dpi', 192), ('monitors', []), ('minimized', True),
                           ('window_bounds', {'x': 0, 'y': 0, 'width': 1200, 'height': 900})):
            with self.subTest(key=key):
                self.geometry = {**copy.deepcopy(original), key: value}
                with self.assertRaises(ValueError):
                    self.metadata()

    def test_missing_dpi_monitor_and_disabled_or_forged_control_abstain(self):
        for dpi in (None, 0, True):
            with self.subTest(dpi=dpi):
                self.geometry['dpi'] = self.observation['dpi'] = dpi
                self.remember()
                with self.assertRaises(ValueError):
                    self.metadata()
        self.geometry['dpi'] = self.observation['dpi'] = 144
        for change in ({'enabled': False}, {'offscreen': True}, {'is_password': True}):
            original = dict(self.control)
            self.control.update(change)
            self.remember()
            with self.assertRaises(ValueError):
                self.metadata()
            self.control.clear()
            self.control.update(original)
        self.remember()
        self.pointing['point'] = {'x': 0, 'y': 0}
        with self.assertRaises(ValueError):
            self.metadata()

    def test_generic_resolver_preserves_observation_and_runtime_passes_it(self):
        commands = SimpleNamespace(commands={'axx.desktop.pointer.move': {'parameters': {}}})
        window = {'window_id': 99, 'pid': 7, 'title': 'Fixture'}
        with patch('backend.workspaces.auto_window.resolve_window', return_value={'status': 'FOUND', 'window': window}), \
                patch('backend.workspaces.auto_window.last_target', return_value=None), \
                patch.object(simplicity, '_observed_window', return_value=self.observed):
            resolved = simplicity._generic_pointing_result(commands, 'Señala un elemento', 'c1')
        self.assertEqual(resolved['observation'], self.observation)
        runtime = LiveActionRuntime(commands, runtime_getter=lambda: SimpleNamespace())
        with patch.object(simplicity, 'resolve_local', return_value=resolved):
            binding = runtime.resolve({'conversation_id': 'c1'}, {'action': 'point'}, 'Señala un elemento')
        self.assertEqual(binding['pointing']['point'], self.pointing['point'])
        plan = {**binding, 'operation_id': 'fixture-operation', 'authorization': {'decision': 'ALLOW'}}
        outcome = {'receipt': {'state': 'succeeded', 'operation_id': 'fixture-operation', 'postconditions_passed': True}}
        with patch.object(simplicity, 'execute_local_command', return_value=outcome) as execute:
            runtime.execute({'conversation_id': 'c1', 'live_session_id': 'fixture-live'}, {}, '', plan)
        self.assertEqual(execute.call_args.kwargs['resolved']['observation'], self.observation)
        self.assertEqual(execute.call_args.kwargs['resolved']['pointing']['point'], self.pointing['point'])

    def test_generic_phrase_is_final_only_and_has_no_invented_coordinates(self):
        semantic = protocol.resolve_reflex('Señala un elemento')
        self.assertEqual(semantic['kind'], 'reflex')
        self.assertEqual(semantic['action'], 'point')
        self.assertEqual(semantic['inputs'], {})
        self.assertFalse(semantic['executable_on_partial'])
        self.assertNotIn('point', semantic)
        self.assertNotEqual(protocol.resolve_reflex('No señales un elemento').get('kind'), 'reflex')

    def test_generic_phrase_enters_live_without_model_followup(self):
        svc, sid, events, actions = self.service()
        with patch.object(svc, '_request_followup', side_effect=AssertionError('no inference fallback')):
            svc.handle_text(sid, 'Señala un elemento')
        verified = [e for e in events if e['type'] == 'action_verified']
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0]['pointing']['observation_id'], self.observation['observation_id'])
        self.assertEqual(len(actions), 1)

    def test_generic_without_observation_abstains_in_runtime(self):
        commands = SimpleNamespace(commands={'axx.desktop.pointer.move': {'parameters': {}}})
        with patch.object(simplicity, 'resolve_local', return_value={'match': 'needs_input'}):
            result = LiveActionRuntime(commands).resolve({'conversation_id': 'c1'},
                protocol.resolve_reflex('Señala un elemento'), 'Señala un elemento')
        self.assertTrue(result['needs_observation'])
        self.assertEqual(result['inputs'], {})

    def service(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        svc, _, events, actions, _ = make_service(temp.name)
        self.addCleanup(svc.close)
        sid = create_attached(svc, events)
        binding = {'command_id': 'axx.desktop.pointer.move', 'inputs': self.pointing['point'],
            'target_window': {'window_id': 99, 'pid': 7}, 'resolved': {'matched': True},
            'pointing': self.pointing, 'observation': self.observation}
        svc.action_resolver = lambda *args: copy.deepcopy(binding)
        return svc, sid, events, actions

    def test_live_emits_only_revalidated_pointing_with_actual_presence_fence(self):
        svc, sid, events, actions = self.service()
        with svc._lock:
            svc._execute_tool_call(svc.session(sid), {'call_id': 'point-fixture', 'tool': 'point',
                                    'arguments': self.pointing['point']})
        verified = [e for e in events if e['type'] == 'action_verified']
        self.assertEqual(len(verified), 1, events)
        target = verified[0]['pointing']
        self.assertEqual(target['live_session_id'], sid)
        self.assertEqual(target['intent_revision'], svc.session(sid).intent_revision)
        self.assertEqual(target['fencing_token'], svc._presence.status(svc.session(sid).presence_session_id)['fence'])
        self.assertGreater(target['fencing_token'], 0)
        self.assertEqual(target['point']['x'], -1450)
        self.assertEqual(verified[0]['receipt']['pointing'], target)
        self.assertEqual(len(actions), 1)  # Inert executor fixture only.

    def test_live_verified_command_without_dpi_has_no_overlay(self):
        self.geometry['dpi'] = self.observation['dpi'] = None
        self.remember()
        svc, sid, events, _ = self.service()
        svc.action_executor = lambda snapshot, action, text, plan: {
            'state': 'succeeded', 'postconditions_passed': True,
            'operation_id': plan['operation_id'], 'command_id': action['command_id'],
            'pointing': {'point': {'x': 42, 'y': 42}, 'verified_target': True}}
        with svc._lock:
            svc._execute_tool_call(svc.session(sid), {'call_id': 'point-fixture', 'tool': 'point',
                                    'arguments': self.pointing['point']})
        verified = [e for e in events if e['type'] == 'action_verified']
        self.assertEqual(len(verified), 1)
        self.assertNotIn('pointing', verified[0])
        self.assertNotIn('pointing', verified[0]['receipt'])

    def test_live_manual_or_invalidated_fence_never_supplies_pointing(self):
        svc, sid, _, _ = self.service()
        session = svc.session(sid)
        plan = {'command_id': 'axx.desktop.pointer.move', 'pointing': self.pointing,
                'observation': self.observation, 'inputs': self.pointing['point'],
                'target_window': {'window_id': 99, 'pid': 7}, 'generation': session.generation}
        fence = svc._presence.status(session.presence_session_id)['fence']
        self.assertIsNone(svc._verified_live_pointing(session, plan, 0, session.intent_revision))
        session.manual_mode = True
        self.assertIsNone(svc._verified_live_pointing(session, plan, fence, session.intent_revision))
        session.manual_mode = False
        with patch.object(svc._presence, 'check_fence', return_value=False):
            self.assertIsNone(svc._verified_live_pointing(session, plan, fence, session.intent_revision))
        self.assertIsNone(svc._verified_live_pointing(session, plan, fence, session.intent_revision - 1))
        plan['generation'] -= 1
        self.assertIsNone(svc._verified_live_pointing(session, plan, fence, session.intent_revision))


class WindowDpiFixtureTests(unittest.TestCase):
    def test_dpi_is_measured_by_win32_or_left_unverified(self):
        user = Mock()
        def rect(hwnd, out):
            out._obj.left, out._obj.top, out._obj.right, out._obj.bottom = -1920, 0, 0, 1080
            return True
        def pid(hwnd, out):
            out._obj.value = 7
            return 1
        user.GetWindowRect.side_effect = rect
        user.GetWindowThreadProcessId.side_effect = pid
        user.GetGUIThreadInfo.return_value = False
        user.GetForegroundWindow.return_value = 99
        user.IsIconic.return_value = False
        with patch('backend.magic_pen.physical_dpi_context', side_effect=lambda: nullcontext(user)), \
                patch('backend.magic_pen.monitors', return_value=[]):
            user.GetDpiForWindow.return_value = 168
            self.assertEqual(uia.observe_geometry(99)['dpi'], 168)
            user.GetDpiForWindow.return_value = 0
            self.assertIsNone(uia.observe_geometry(99)['dpi'])


if __name__ == '__main__':
    unittest.main()
