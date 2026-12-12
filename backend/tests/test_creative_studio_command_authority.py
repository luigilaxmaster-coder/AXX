import hashlib
import tempfile
import unittest
from pathlib import Path
from PIL import Image

from backend.actions.executor import ActionExecutor
from backend.actions.tools import get_tool
from backend.agents.creative_studio import CreativeStudioService
from backend.commands import ApprovalRequired, CommandService


class CreativeStudioCommandAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.executor = ActionExecutor(self.root / 'state.db', self.root / 'artifacts')
        self.addCleanup(self.executor.close)
        self.commands = CommandService(self.executor)
        self.addCleanup(self.commands.close)
        self.creative = CreativeStudioService(self.root / 'creative')
        self.addCleanup(self.creative.artifacts.close)
        self.executor.creative_studio = self.creative

    def test_creative_texture_requires_command_approval_and_persists_readback_receipts(self):
        operation_id = 'creative-command-1'
        prepared = self.commands.prepare('axx.creative.execute', {
            'action': 'texture_map',
            'parameters': {'material': 'pcb', 'size': 32, 'output_stem': 'ignored-caller-name'},
        }, operation_id=operation_id)
        self.assertTrue(prepared['requires_approval'])
        with self.assertRaises(ApprovalRequired):
            self.commands.execute(operation_id)
        self.assertEqual(self.creative.artifacts.list_artifacts(), [])

        result = self.commands.execute(operation_id, approved=True)
        self.assertEqual(result['state'], 'succeeded', result)
        self.assertTrue(result['postconditions_passed'])
        self.assertEqual(result['command_id'], 'axx.creative.execute')
        output = result['output']
        self.assertEqual(output['result']['status'], 'completed')
        self.assertEqual(output['verification_count'], 3)
        self.assertTrue(all(self.creative.artifacts.verify(a['artifact_id'])['verified']
                            for a in output['verified_artifacts']))
        action_id = 'cmd-' + hashlib.sha256(operation_id.encode()).hexdigest()
        action = self.executor.get_operation(action_id)
        self.assertEqual(action['state'], 'succeeded')
        self.assertEqual(action['evidence']['verification'], 'creative_artifact_store_independent_sha256_readback')
        self.assertFalse(action['evidence']['paid_provider_allowed'])

        Path(output['verified_artifacts'][0]['path']).write_bytes(b'tampered')
        replay = self.commands.execute(operation_id, approved=True)
        self.assertTrue(replay.get('replayed'))
        reconciled = self.commands.reconcile(operation_id)
        self.assertEqual(reconciled['state'], 'unknown')
        self.assertTrue(reconciled['evidence']['reconciliation_required'])
        self.assertEqual(len(self.creative.artifacts.list_artifacts()), 3)

    def test_paid_provider_flags_fail_closed_before_creative_dispatch(self):
        tool = get_tool('creative_studio_action')
        valid, reason = tool.verify_preconditions({'action': 'image_generate', 'parameters': {
            'prompt': 'test', 'allow_paid': True, 'provider_authorized': True, 'budget_approved': True}})
        self.assertFalse(valid)
        self.assertIn('PAID_CREATIVE_DISABLED_BY_PROJECT_POLICY', reason)
        self.assertEqual(self.creative.artifacts.list_artifacts(), [])

    def test_image_edit_rejects_source_outside_executor_and_creative_roots_before_dispatch(self):
        source = self.root / 'unapproved-source.png'
        Image.new('RGB', (8, 8), (10, 20, 30)).save(source)
        prepared = self.commands.prepare('axx.creative.execute', {
            'action': 'image_edit',
            'parameters': {'source_path': str(source), 'operations': []},
        }, operation_id='creative-path-deny')
        result = self.commands.execute(prepared['operation_id'], approved=True)
        self.assertEqual(result['state'], 'failed', result)
        self.assertEqual(result['dispatch_status'], 'rejected')
        self.assertFalse(result['evidence'].get('effect_uncertain', False))
        self.assertEqual(self.creative.artifacts.list_artifacts(), [])


if __name__ == '__main__':
    unittest.main()
