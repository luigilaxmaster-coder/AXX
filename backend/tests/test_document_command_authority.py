"""Real documents through the existing approval, executor, journal and creation identity."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.actions.artifact_compensation import native_available
from backend.actions.executor import ActionExecutor
from backend.agents.competitive_systems import CompetitiveSystemsManager
from backend.commands import ApprovalRequired, CommandService
from backend.actions.document_spec import validate_document_spec


class DocumentSpecTests(unittest.TestCase):
    def test_validation_freezes_nested_data_before_the_caller_can_change_it(self):
        original = {'kind': 'DOCX', 'title': 'Approved', 'sections': ['Original']}
        validated = validate_document_spec(original)
        original['sections'].append('Changed after validation')
        self.assertEqual(validated['kind'], 'docx')
        self.assertEqual(validated['sections'], ['Original'])

    def test_recursive_and_oversized_inputs_are_refused(self):
        rows = []
        rows.append(rows)
        for spec in ({'kind': 'md', 'title': 'Recursive', 'rows': rows},
                     {'kind': 'md', 'title': 'Too large', 'sections': ['x' * 65537]}):
            with self.subTest(title=spec['title']), self.assertRaises(ValueError):
                validate_document_spec(spec)


@unittest.skipUnless(native_available(), 'Requires the existing native protected artifact writer')
class DocumentCommandAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.executor = ActionExecutor(self.root / 'state.db', workspace_root=self.root / 'artifacts')
        self.commands = CommandService(self.executor)

    def tearDown(self):
        self.commands.close()
        self.executor.close()
        self.temp.cleanup()

    def inputs(self, kind='md', name=None):
        return {'path': name or f'report.{kind}', 'document': {'kind': kind, 'title': 'Authority report',
            'sections': ['Verified temporary fixture'], 'rows': [['Name', 'Value'], ['A', 20]],
            'slides': [{'title': 'Review', 'bullets': ['Temporary fixture']}]}}

    def test_all_formats_use_common_approval_and_journal_without_duplicate_writes(self):
        for kind in ('md', 'html', 'csv', 'pdf', 'docx', 'xlsx', 'pptx'):
            with self.subTest(kind=kind):
                inputs = self.inputs(kind)
                op = 'document-' + kind
                prepared = self.commands.prepare('axx.document.create', inputs, operation_id=op)
                self.assertTrue(prepared['requires_approval'])
                target = self.executor.workspace_root / inputs['path']
                self.assertFalse(target.exists())
                with self.assertRaises(ApprovalRequired):
                    self.commands.execute(op)
                result = self.commands.execute(op, approved=True)
                self.assertEqual(result['state'], 'succeeded', result)
                self.assertTrue(result['postconditions_passed'])
                self.assertEqual(result['output']['kind'], kind)
                self.assertEqual(result['output']['sha256'], hashlib.sha256(target.read_bytes()).hexdigest())
                action = self.executor.get_operation(result['action_operation_id'])
                self.assertEqual(action['state'], 'succeeded')
                self.assertEqual(action['tool_name'], 'file_artifact_writer')
                self.assertTrue(action['evidence']['creation_receipt']['verified'])
                before = target.stat().st_mtime_ns
                self.assertTrue(self.commands.prepare('axx.document.create', inputs, operation_id=op)['replayed'])
                self.assertTrue(self.commands.execute(op, approved=True)['replayed'])
                self.assertEqual(target.stat().st_mtime_ns, before)

    def test_bad_specs_traversal_and_existing_targets_never_write(self):
        valid = self.inputs()
        for changed in ({'path': '../escape.md'}, {'path': 'wrong.pdf'}, {'document': {'kind': 'exe', 'title': 'Bad'}},
                        {'document': {'kind': 'md', 'title': 'Bad', 'script': 'no execution'}},
                        {'document': {'kind': 'xlsx', 'title': 'Bad', 'rows': [[float('nan')]]}},
                        {'document': {'kind': 'md', 'title': 'Bad', 'sections': ['x' * 8001]}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.commands.prepare('axx.document.create', valid | changed)
        target = self.executor.workspace_root / 'report.md'
        target.write_text('Preserve existing data')
        with self.assertRaises(ValueError):
            self.commands.prepare('axx.document.create', valid)
        self.assertEqual(target.read_text(), 'Preserve existing data')

    def test_failed_independent_verification_is_unknown_and_never_repeats_the_mutation(self):
        inputs = self.inputs('docx')
        op = 'uncertain-document'
        self.commands.prepare('axx.document.create', inputs, operation_id=op)
        with patch.object(CompetitiveSystemsManager, 'verify_document', side_effect=ValueError('fixture parse failure')):
            result = self.commands.execute(op, approved=True)
        self.assertEqual(result['state'], 'unknown', result)
        self.assertFalse(result['postconditions_passed'])
        target = self.executor.workspace_root / 'report.docx'
        before = target.read_bytes(), target.stat().st_mtime_ns
        again = self.commands.execute(op, approved=True)
        self.assertEqual(again['state'], 'unknown')
        self.assertTrue(again['replayed'])
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)

    def test_document_can_use_existing_identity_bound_compensation(self):
        self.commands.prepare('axx.document.create', self.inputs(), operation_id='source-doc')
        self.commands.execute('source-doc', approved=True)
        target = self.executor.workspace_root / 'report.md'
        original = target.read_bytes()
        preview = self.commands.compensation_preview('source-doc')
        self.assertTrue(preview['available'], preview)
        source = self.commands.prepare_compensation('source-doc', preview['source_receipt_hash'],
            preview['compensation']['revision'], operation_id='undo-doc')
        self.assertTrue(source['requires_approval'])
        moved = self.commands.execute('undo-doc', approved=True)
        self.assertEqual(moved['state'], 'succeeded', moved)
        self.assertFalse(target.exists())
        preview = self.commands.compensation_preview('source-doc')
        self.assertEqual(preview['action'], 'restore')
        self.commands.prepare_compensation('source-doc', preview['source_receipt_hash'],
            preview['compensation']['revision'], action='restore', operation_id='restore-doc')
        restored = self.commands.execute('restore-doc', approved=True)
        self.assertEqual(restored['state'], 'succeeded', restored)
        self.assertEqual(target.read_bytes(), original)

    def test_changed_document_spec_cannot_borrow_a_creation_receipt(self):
        self.commands.prepare('axx.document.create', self.inputs(), operation_id='source-doc')
        self.commands.execute('source-doc', approved=True)
        self.assertTrue(self.commands.compensation_preview('source-doc')['available'])
        row = self.commands.get('source-doc')
        row['inputs']['document']['title'] = 'Different approved data'
        with self.commands.db:
            self.commands.db.execute('UPDATE command_runs SET result_json=? WHERE operation_id=?',
                                     (json.dumps(row), 'source-doc'))
        self.assertFalse(self.commands.compensation_preview('source-doc')['available'])

    def test_cancelled_and_expired_preparations_have_no_document_effect(self):
        self.commands.prepare('axx.document.create', self.inputs(name='cancelled.md'), operation_id='cancelled-doc')
        self.commands.cancel('cancelled-doc')
        self.assertEqual(self.commands.execute('cancelled-doc', approved=True)['state'], 'cancelled')
        self.assertFalse((self.executor.workspace_root / 'cancelled.md').exists())
        self.commands.prepare('axx.document.create', self.inputs(name='expired.md'), operation_id='expired-doc')
        with self.commands.db:
            self.commands.db.execute('UPDATE command_runs SET expires_at=0 WHERE operation_id=?', ('expired-doc',))
        self.assertEqual(self.commands.execute('expired-doc', approved=True)['state'], 'expired')
        self.assertFalse((self.executor.workspace_root / 'expired.md').exists())


if __name__ == '__main__':
    unittest.main()
