"""G1. Real command/receipt code with isolated Windows and no model calls."""
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend import simplicity
from backend.actions import desktop, windows_automation as windows
from backend.actions.executor import ActionExecutor
from backend.chat_store import ChatStore
from backend.commands import CommandService
from backend.permission_broker import UnifiedPermissionBroker
from backend.server import _local_act_event


class ChromeAcceptanceTests(unittest.TestCase):
    chrome = {'name': 'Google Chrome', 'app_id': 'Chrome'}
    other = {'name': 'Chrome Remote Desktop', 'app_id': 'Remote'}
    browser = {'window_id': 123, 'pid': 567, 'title': 'Nueva pestaña', 'foreground': True}

    def setUp(self):
        self.apps = self.enterContext(patch('backend.actions.windows_apps.installed_apps',
                                            return_value=[self.other, self.chrome]))
        self.launch = self.enterContext(patch.object(desktop.os, 'startfile', create=True))
        self.listing = self.enterContext(patch.object(windows, 'list_windows', return_value=[self.browser]))
        self.process = self.enterContext(patch.object(windows, 'process_name', return_value='CHROME.EXE'))
        self.birth = self.enterContext(patch.object(windows, 'process_started', return_value='12345'))
        self.focus = self.enterContext(patch.object(windows, 'focus_window'))

    def test_does_not_launch_an_unrelated_chrome_substring(self):
        for source, text in [('text', 'Abre Chrome'), ('voice', 'Abre Google Chrome')]:
            with self.subTest(source=source):
                self.apps.return_value = [self.other, self.chrome]
                self.assertEqual(desktop.resolve_desktop(text, source)['inputs'], {'app_id': 'Chrome'})
                self.apps.return_value = [self.other]
                self.assertEqual(desktop.resolve_desktop(text, source)['match'], 'unsupported')
        self.launch.assert_not_called()

    def test_identity_ignores_title_and_uses_process_instance_for_focus(self):
        self.listing.side_effect = [[], [{**self.browser, 'foreground': False}], [self.browser]]
        control = object()
        result = desktop.open_target('installed_app', {'app_id': 'Chrome'}, control=control)
        self.launch.assert_called_once_with(r'shell:AppsFolder\Chrome')
        self.focus.assert_called_once_with(123, 567, control, expected_process_started='12345')
        self.assertTrue(result['success'])
        self.assertEqual(result['evidence']['verification'], 'process_window_readback')
        self.assertEqual(result['evidence']['window']['process_name'], 'chrome.exe')
        self.assertEqual(result['evidence']['window']['process_started'], '12345')

    def test_redirected_profile_falls_back_to_explorer_shell_namespace(self):
        self.launch.side_effect = FileNotFoundError(2, 'shell target under redirected LOCALAPPDATA')
        with patch.object(desktop.subprocess, 'Popen') as popen:
            result = desktop.open_target('installed_app', {'app_id': 'Chrome'}, control=object())
        self.assertTrue(result['success'], result)
        popen.assert_called_once()
        self.assertTrue(popen.call_args.args[0][0].lower().endswith('explorer.exe'))
        self.assertEqual(popen.call_args.args[0][1], r'shell:AppsFolder\Chrome')
        self.assertEqual(result['evidence']['launcher'], 'explorer.exe shell handoff')

    def test_title_in_another_process_is_never_focused(self):
        self.process.return_value = 'notepad.exe'
        self.listing.return_value = [{**self.browser, 'title': 'Google Chrome'}]
        observed = windows.observe_foreground('Google Chrome', expected_process='chrome.exe',
                                              timeout=0, control=object())
        self.assertFalse(observed['ready_for_action'])
        self.assertFalse(observed['window_observed'])
        self.focus.assert_not_called()

    def test_reused_pid_or_lost_window_invalidates_readback(self):
        self.birth.side_effect = ['12345', '67890']
        observed = windows.observe_foreground('Chrome', expected_process='chrome.exe', timeout=0)
        self.assertFalse(observed['ready_for_action'])
        self.assertIsNone(observed['window'])
        self.birth.side_effect = None
        self.listing.side_effect = [[self.browser], [{**self.browser, 'pid': 987}]]
        observed = windows.observe_foreground('Chrome', expected_process='chrome.exe', timeout=0)
        self.assertFalse(observed['window_observed'])
        self.assertFalse(observed['ready_for_action'])

    def test_multiple_running_windows_are_activated_without_requiring_a_new_window(self):
        first = {'window_id': 111, 'pid': 567, 'title': 'Google Chrome', 'foreground': False}
        second = {'window_id': 222, 'pid': 567, 'title': 'Documento - Google Chrome', 'foreground': False}
        before = [first, second]
        self.listing.side_effect = [before, [{**first, 'foreground': True}, second]]
        observed = windows.observe_foreground('Chrome', timeout=0, before=before,
                                             expected_process='chrome.exe')
        self.assertTrue(observed['ready_for_action'], observed)
        self.assertEqual(observed['window']['window_id'], 111)
        self.focus.assert_called_once()
        self.assertIsNone(self.focus.call_args.args[2])

    def test_focus_denied_preserves_uncertainty_after_dispatch(self):
        self.listing.return_value = [{**self.browser, 'foreground': False}]
        self.focus.side_effect = ValueError('Foco denegado')
        result = desktop.open_target('installed_app', {'app_id': 'Chrome'}, control=object())
        self.assertFalse(result['success'])
        self.assertTrue(result['evidence']['window_observed'])
        self.assertTrue(result['evidence']['reconciliation_required'])
        self.assertFalse(result['evidence']['ready_for_action'])

    def test_owner_mouse_during_launch_is_checked_by_looking_not_reported_as_failure(self):
        class Lease:
            cancelled = threading.Event()
            taken = False
            def is_set(self): return self.taken
            def wait(self, _): self.taken = True; return True   # the owner moves the mouse
        shown = {**self.browser, 'foreground': True}
        self.listing.side_effect = [[], []] + [[shown]] * 4
        lease = Lease()
        result = desktop.open_target('installed_app', {'app_id': 'Chrome'}, cancelled=lease, control=lease)
        self.assertTrue(result['success'], result)
        self.focus.assert_not_called()

    def test_lost_observation_after_dispatch_is_unknown_and_not_replayed(self):
        self.listing.side_effect = [[], OSError('No window readback')]
        with tempfile.TemporaryDirectory() as tmp:
            executor = ActionExecutor(Path(tmp) / 'state.db', Path(tmp) / 'artifacts')
            commands = CommandService(executor)
            try:
                operation = commands.prepare('axx.desktop.installed_app', {'app_id': 'Chrome'})
                result = commands.execute(operation['operation_id'])
                self.assertEqual(result['state'], 'unknown', result)
                self.assertFalse(result['postconditions_passed'])
                self.assertTrue(result['evidence']['effect_uncertain'])
                self.assertEqual(commands.execute(operation['operation_id'])['state'], 'unknown')
                self.launch.assert_called_once()
            finally:
                commands.close()
                executor.close()

    def test_deterministic_chat_command_passes_atomic_admission_with_real_chat_memory(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        db = root / 'state.db'
        chats = ChatStore(str(db))
        self.addCleanup(chats.close)
        cid = chats.mutate('create', {'title': 'memoria'})['id']
        broker = UnifiedPermissionBroker(str(db))
        self.addCleanup(broker.close)
        broker.activate_profile('personal', owner_confirmed=True, acceptance_ref='test')
        broker.authorize_level(cid, {'profile_id': 'personal', 'owner_confirmed': True,
                                     'persistent': True, 'scope': 'desktop', 'auto_window': False,
                                     'live_context': False, 'computer_use': False,
                                     'observe': True, 'input': True})
        executor = ActionExecutor(db, root / 'artifacts')
        self.addCleanup(executor.close)
        commands = CommandService(executor)
        self.addCleanup(commands.close)
        runtime = SimpleNamespace(permissions=broker, computer_use=None, sentinel=None)
        generation = broker.evaluate(cid, {
            'effect': 'navigate', 'identity': {'app': 'calculator'},
            'action_id': 'axx.desktop.open_app'}, live_session_id='live-1')['permission_generation']
        tool = Mock()
        tool.verify_preconditions.return_value = (True, '')
        tool.execute_admitted.return_value = SimpleNamespace(
            success=True, evidence={'ready_for_action': True, 'verification': 'fixture'},
            output={}, error=None)
        tool.verify_admitted.return_value = (True, 'ok')
        tool.verify_postconditions.return_value = (True, 'ok')
        with patch('backend.actions.executor.get_tool', return_value=tool):
            outcome = simplicity.execute_local_command(
                commands, runtime, conversation_id=cid, chat=chats.get(cid),
                resolved={'command_id': 'axx.desktop.open_app', 'inputs': {'app': 'calculator'},
                          'target_window': None, 'parameters': {}},
                source='voice', operation_id='liveop-memory-regression',
                live_session_id='live-1', expected_generation=generation)
        receipt = outcome.get('receipt') or {}
        self.assertIsNone(outcome.get('error'), outcome)
        self.assertEqual(receipt.get('state'), 'succeeded', receipt)
        self.assertTrue(tool.execute_admitted.called)

    def test_act_event_requires_observed_success(self):
        self.assertEqual(_local_act_event(None)[0], 'run.unknown')
        self.assertEqual(_local_act_event({'needs_permission': True})[0], 'approval.requested')
        outcome = {'command_id': 'axx.desktop.installed_app'}
        for state, event in [('unknown', 'run.unknown'), ('failed', 'run.failed'),
                             ('blocked', 'run.failed'), ('cancelled', 'run.cancelled'),
                             ('awaiting_approval', 'approval.requested'), ('succeeded', 'run.unknown')]:
            with self.subTest(state=state):
                self.assertEqual(_local_act_event({**outcome, 'receipt': {'state': state}})[0], event)
        receipt = {'state': 'succeeded', 'postconditions_passed': True,
                   'evidence': {'verification': 'os_handoff', 'ready_for_action': False}}
        self.assertEqual(_local_act_event({**outcome, 'receipt': receipt})[0], 'run.unknown')
        receipt['evidence'] = {'ready_for_action': True, 'verification': 'process_window_readback'}
        self.assertEqual(_local_act_event({**outcome, 'receipt': receipt})[0], 'run.completed')
