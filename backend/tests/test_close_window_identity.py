"""Close-window identity regressions use fixture state and never touch the desktop."""
import tempfile
import threading
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend.actions import application_tools, desktop
from backend.actions.executor import ActionExecutor
from backend.actions.tools import ToolResult
from backend.commands import CommandService


class CloseWindowIdentityTests(unittest.TestCase):
    def test_legacy_api_shape_is_accepted_then_rejected_without_effect(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        executor = ActionExecutor(Path(temporary.name) / 'state.db', Path(temporary.name) / 'artifacts')
        self.addCleanup(executor.close)
        commands = CommandService(executor)
        self.addCleanup(commands.close)
        control = SimpleNamespace(is_set=lambda: False)
        executor.input_control = SimpleNamespace(automation=lambda cancelled: nullcontext(control))

        # API v1's old shape remains preparable, but it cannot reach WM_CLOSE.
        pending = commands.prepare('axx.desktop.window.close', {
            'window_id': '12', 'pid': 45, 'expected_title': 'Spotify'}, source='voice')
        self.assertIn(pending['state'], ('prepared', 'awaiting_approval'))
        with patch('backend.actions.windows_automation.process_started') as sample_birth, \
             patch('backend.actions.windows_automation.close_window') as close:
            receipt = commands.execute(pending['operation_id'], approved=True)

        self.assertEqual(receipt['state'], 'failed', receipt)
        self.assertFalse(receipt['postconditions_passed'])
        self.assertIn('falta la instancia observada', str(receipt['error']).lower())
        self.assertEqual(receipt['evidence']['verification'], 'observed_window_identity_required')
        self.assertFalse(receipt['evidence']['effect_executed'])
        sample_birth.assert_not_called()
        close.assert_not_called()

    def test_application_tool_forwards_the_selected_window_identity(self):
        window = {'window_id': 18, 'pid': 45, 'title': 'Spotify Premium',
                  'process_started': 'observed-birth'}
        runtime = SimpleNamespace(input_control=SimpleNamespace(automation=lambda event: nullcontext(event)))
        tool = application_tools.ApplicationTool('close')
        with patch.object(application_tools, '_select_window', return_value=(None, window)), \
             patch('backend.actions.tools.DesktopTool.execute_with_control',
                   return_value=ToolResult(True, output={'closed': True},
                                           evidence={'accepted': True, 'verification': 'window_disappeared'})) as dispatch:
            result = tool.execute_with_runtime({'application': 'spotify'}, None, threading.Event(), runtime)

        self.assertTrue(result.success, result.error)
        self.assertEqual(dispatch.call_args.args[0], {
            'window_id': '0x12', 'pid': 45, 'expected_process_started': 'observed-birth',
            'expected_title': 'Spotify Premium'})

    def test_application_tool_rejects_missing_observation_instead_of_resampling(self):
        window = {'window_id': 18, 'pid': 45, 'title': 'Spotify Premium'}
        tool = application_tools.ApplicationTool('close')
        with patch.object(application_tools, '_select_window', return_value=(None, window)), \
             patch.object(application_tools.uia, 'process_started') as sample_birth, \
             patch('backend.actions.tools.DesktopTool.execute_with_control') as dispatch:
            result = tool.execute_with_runtime({'application': 'spotify'}, None, threading.Event(), None)

        self.assertFalse(result.success)
        self.assertIn('instancia de proceso observada', result.error.lower())
        sample_birth.assert_not_called()
        dispatch.assert_not_called()

    def test_legacy_close_shape_fails_before_platform_or_window_access(self):
        result = desktop.open_target('close_window', {
            'window_id': '12', 'pid': 45, 'expected_title': 'Spotify'})
        self.assertFalse(result['success'])
        self.assertEqual(result['output'], {'closed': False})
        self.assertEqual(result['evidence']['verification'], 'observed_window_identity_required')
        self.assertFalse(result['evidence']['accepted'])
        self.assertFalse(result['evidence']['effect_executed'])


if __name__ == '__main__':
    unittest.main()
