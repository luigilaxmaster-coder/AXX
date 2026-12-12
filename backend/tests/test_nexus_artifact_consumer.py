"""Nexus plan -> approved artifact reader -> common command/action receipts."""
import hashlib
from pathlib import Path
import unittest

from backend.tests.test_local_reminder_workflow import LocalReminderWorkflowTests as Fixture


class NexusArtifactConsumerTests(unittest.TestCase):
    setUp = Fixture.setUp
    tearDown = Fixture.tearDown
    _req = Fixture._req

    def _pdf(self, path: Path) -> Path:
        from pypdf import PdfWriter
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        with path.open('wb') as stream:
            writer.write(stream)
        return path

    def _plan(self, path: Path):
        return self._req('POST', '/axx-api/agents/v1/nexus/plan', {
            'instruction': 'Inspecciona archivo',
            'conversation_id': self.cid,
            'hints': {'required_families': ['artifact.inspect']},
            'context_refs': {'artifact.inspect': {'kind': 'pdf', 'path': str(path)}},
        })

    def test_normal_nexus_artifact_inspection_requires_approval_and_persists_both_receipts(self):
        selected = self._pdf(Path(self.rt.base_dir) / 'approved.pdf')
        code, plan = self._plan(selected)
        self.assertEqual(code, 200, plan)
        step = next(x for x in plan['steps'] if x['family'] == 'artifact.inspect')
        self.assertTrue(step['requires_approval'])

        code, waiting = self._req('POST', '/axx-api/agents/v1/nexus/execute', {
            'plan_id': plan['plan_id']})
        self.assertEqual(code, 200, waiting)
        self.assertEqual(waiting['status'], 'waiting_approval')
        self.assertEqual(self.commands.operations(), [])

        code, done = self._req('POST', '/axx-api/agents/v1/nexus/execute', {
            'plan_id': plan['plan_id'], 'confirm_sensitive': True})
        self.assertEqual(code, 200, done)
        self.assertEqual(done['status'], 'completed', done)
        item = next(x for x in done['step_results'].values() if x['family'] == 'artifact.inspect')
        self.assertTrue(item['verified'], item)
        operation_id = item['data']['operation_id']
        command = self.commands.get(operation_id)
        self.assertEqual(command['command_id'], 'axx.artifact.pdf')
        self.assertEqual(command['state'], 'succeeded')
        self.assertTrue(command['postconditions_passed'])
        self.assertEqual(command['output']['sha256'], hashlib.sha256(selected.read_bytes()).hexdigest())
        action = self.executor.get_operation(command['action_operation_id'])
        self.assertEqual(action['state'], 'succeeded')
        self.assertEqual(action['output']['sha256'], command['output']['sha256'])
        replay_code, replay = self._req('POST', '/axx-api/agents/v1/nexus/execute', {
            'plan_id': plan['plan_id'], 'confirm_sensitive': True})
        self.assertEqual(replay_code, 200, replay)
        self.assertEqual(replay['status'], 'completed', replay)
        self.assertEqual(sum(x['command_id'] == 'axx.artifact.pdf' for x in self.commands.operations()), 1)

    def test_nexus_artifact_inspection_cannot_expand_configured_local_roots(self):
        outside = self._pdf(Path(self.work) / 'outside-approved-root.pdf')
        code, plan = self._plan(outside)
        self.assertEqual(code, 200, plan)
        code, result = self._req('POST', '/axx-api/agents/v1/nexus/execute', {
            'plan_id': plan['plan_id'], 'confirm_sensitive': True})
        self.assertEqual(code, 403, result)
        self.assertEqual(self.commands.operations(), [])


if __name__ == '__main__':
    unittest.main()
