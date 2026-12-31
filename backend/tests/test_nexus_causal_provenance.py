"""Nexus consumer proofs: adjacency is not causation and reports are not effect receipts."""
import hashlib
import json
import unittest
from unittest.mock import patch

from backend.actions.artifact_compensation import native_available
from backend.tests import test_nexus_document_admission as fixtures


@unittest.skipUnless(native_available(), 'Requires existing protected artifact writer')
class NexusCausalProvenanceTests(unittest.TestCase):
    setUp = fixtures.NexusDocumentAdmissionTests.setUp
    tearDown = fixtures.NexusDocumentAdmissionTests.tearDown
    plan = fixtures.NexusDocumentAdmissionTests.plan
    run_paused = fixtures.NexusDocumentAdmissionTests.run_paused
    command_id = fixtures.NexusDocumentAdmissionTests.command_id

    def data_plan(self, *, document=True, sections=None):
        self.nexus.competitive.allowed_roots = [self.root]
        csv = self.executor.workspace_root / 'costs.csv'
        csv.parent.mkdir(parents=True, exist_ok=True)
        csv.write_text('item,amount,currency\nHosting,100,USD\n', encoding='utf-8')
        refs = {'data.reconcile': {'csv_path': str(csv), 'expected_total': 100, 'currency': 'USD'}}
        families = ['data.reconcile']
        if document:
            families.append('doc.studio')
            refs['doc.studio'] = {'output_path': str(self.executor.workspace_root / 'report.md'), 'kind': 'md', 'title': 'Report'}
            if sections is not None:
                refs['doc.studio']['sections'] = sections
        plan = self.nexus.plan(instruction='Concilia datos y prepara informe', conversation_id='proof-chat',
                               hints={'required_families': families}, context_refs=refs)
        return plan, csv

    def test_real_consumer_separates_sequence_dataflow_and_journaled_effect(self):
        plan, _ = self.data_plan()
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'completed', result)
        edges = result['causal_edges']
        sequence = [e for e in edges if e['link_kind'] == 'observed_sequence']
        self.assertEqual(len(sequence), 2)
        self.assertFalse(any(e['verified_effect'] for e in sequence))
        dataflow = [e for e in edges if e['link_kind'] == 'data_dependency']
        self.assertEqual(len(dataflow), 1)
        self.assertEqual(dataflow[0]['transformation'], 'bounded_structured_excerpt')
        self.assertFalse(dataflow[0]['verified_effect'])
        effects = [e for e in edges if e['verified_effect']]
        self.assertEqual(len(effects), 1)
        doc = next(row['data'] for row in result['step_results'].values() if row['family'] == 'doc.studio')
        self.assertEqual(effects[0]['from_step'], doc['action_operation_id'])
        self.assertEqual(effects[0]['evidence_scope'], 'operation_receipt')
        self.assertEqual(self.executor.get_operation(effects[0]['from_step'])['state'], 'succeeded')

    def test_planner_dependency_without_consumed_data_is_not_dataflow(self):
        plan, _ = self.data_plan(sections=['A manually supplied section, independent of CSV'])
        self.assertTrue(plan['steps'][-1]['dependencies'])
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertFalse(any(e['link_kind'] == 'data_dependency' for e in result['causal_edges']))

    def test_self_reported_verified_boolean_cannot_create_causal_effect(self):
        plan, _ = self.plan(kind='md')
        forged = {'family': 'doc.studio', 'dispatched': True, 'verified': True,
                  'data': {'operation_id': 'someone-else', 'action_operation_id': 'foreign', 'sha256': '0' * 64}}
        with patch.object(self.nexus, '_dispatch_family_step', return_value=forged):
            result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertFalse(any(e['verified_effect'] for e in result['causal_edges']))
        self.assertEqual(self.nexus.status()['causal_edges']['verified_effect'], 0)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0], 0)

    def test_historical_generic_pass_never_becomes_current_causal_or_revision_evidence(self):
        plan, _ = self.plan(kind='md')
        with self.nexus._db:
            self.nexus._db.execute('INSERT INTO nexus_causal_edges(causal_id,plan_id,from_step,to_step,link_kind,causation_id,evidence_sha256,verified_effect,recorded_at) VALUES(?,?,?,?,?,?,?,?,?)',
                ('legacy', plan['plan_id'], 'intent', plan['steps'][0]['step_id'], 'verified_effect', 'old', '0' * 64, 1, 1))
        self.assertEqual(self.nexus.status()['causal_edges']['verified_effect'], 0)
        revised = self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Prepare the report')
        self.assertEqual(revised['preserved_verified_families'], [])

    def test_revision_retains_actual_artifact_outputs_for_downstream_snapshot(self):
        plan, _ = self.data_plan()
        self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        target = self.executor.workspace_root / 'report.md'
        before = target.read_bytes(), target.stat().st_mtime_ns
        revised = self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Concilia datos, prepara informe y guarda snapshot time machine',
            hints={'required_families': ['data.reconcile', 'doc.studio', 'time_machine.snapshot']})
        self.assertEqual(revised['preserved_verified_families'], ['data.reconcile', 'doc.studio'])
        done = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(done['status'], 'completed', done)
        snapshot = next(v['data'] for v in done['step_results'].values() if v['family'] == 'time_machine.snapshot')
        self.assertEqual(snapshot['content_sha256'], hashlib.sha256(before[0]).hexdigest())
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0], 3)
        snap_op=next(v['data']['operation_id'] for v in done['step_results'].values() if v['family']=='time_machine.snapshot')
        self.assertEqual(self.commands.get(snap_op)['command_id'],'axx.time_machine.snapshot')
        self.assertEqual(self.commands.get(snap_op)['state'],'succeeded')

    def test_changed_csv_after_revision_forces_reconciliation_without_new_effects(self):
        plan, csv = self.data_plan()
        self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        before = self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]
        self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Concilia datos y prepara informe',
            hints={'required_families': ['data.reconcile', 'doc.studio']})
        csv.write_text('item,amount,currency\nDifferent,999,USD\n', encoding='utf-8')
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'unknown', result)
        self.assertEqual(result['dispatched_operations'], 0)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0], before)

    def test_changed_reviewed_contract_invalidates_preserved_family(self):
        plan, _ = self.data_plan()
        self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        revised = self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Prepare a different report',
            hints={'required_families': ['data.reconcile', 'doc.studio']}, context_refs={'doc.studio': {
                'output_path': str(self.executor.workspace_root / 'different.md'), 'kind': 'md', 'title': 'New reviewed content'}})
        self.assertNotIn('doc.studio', revised['preserved_verified_families'])
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'completed', result)
        self.assertTrue((self.executor.workspace_root / 'different.md').exists())

    def test_forgetting_scrubs_new_execution_receipts_and_blocks_reuse(self):
        plan, _ = self.data_plan()
        self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        row = self.nexus._db.execute('SELECT execution_json FROM nexus_cognitive_plans WHERE plan_id=?', (plan['plan_id'],)).fetchone()
        self.assertIn('Hosting', row[0])
        self.nexus.forget_conversation('proof-chat')
        row = self.nexus._db.execute('SELECT instruction,plan_json,execution_json FROM nexus_cognitive_plans WHERE plan_id=?', (plan['plan_id'],)).fetchone()
        self.assertEqual(tuple(row), ('', '{}', '{}'))
        self.assertEqual(self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)['status'], 'revoked')

    def test_common_command_revocation_before_admission_prevents_write(self):
        plan = self.nexus.plan(instruction='Create a reviewed artifact', conversation_id='command-proof',
            hints={'required_families': ['command:axx.artifact.write']}, context_refs={
                'command:axx.artifact.write': {'inputs': {'path': 'command.txt', 'content': 'Reviewed'}}})
        result = self.run_paused(plan, '_claim_owned_dispatch', lambda: self.nexus.revoke_plan(plan['plan_id']))
        self.assertEqual(result['status'], 'revoked', result)
        self.assertFalse((self.executor.workspace_root / 'command.txt').exists())

    def test_foreign_operation_id_cannot_be_borrowed_by_a_nexus_command(self):
        self.commands.prepare('axx.artifact.write', {'path': 'foreign.txt', 'content': 'Foreign preparation'}, operation_id='foreign')
        plan = self.nexus.plan(instruction='Create a reviewed artifact', conversation_id='command-proof',
            hints={'required_families': ['command:axx.artifact.write']}, context_refs={
                'command:axx.artifact.write': {'operation_id': 'foreign', 'inputs': {'path': 'local.txt', 'content': 'Reviewed'}}})
        with self.assertRaises(PermissionError):
            self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(self.commands.get('foreign')['state'], 'awaiting_approval')
        self.assertFalse((self.executor.workspace_root / 'local.txt').exists())

    def test_revoked_revision_leaves_no_new_orphan_plan(self):
        plan, _ = self.plan(kind='md')
        original = self.nexus.plan
        before = self.nexus._db.execute('SELECT COUNT(*) FROM nexus_cognitive_plans').fetchone()[0]
        def revoke(**kwargs):
            self.nexus.revoke_plan(plan['plan_id'])
            return original(**kwargs)
        with patch.object(self.nexus, 'plan', side_effect=revoke), self.assertRaises(PermissionError):
            self.nexus.revise_plan(plan_id=plan['plan_id'],new_instruction='Revised instruction')
        self.assertEqual(self.nexus._db.execute('SELECT COUNT(*) FROM nexus_cognitive_plans').fetchone()[0],before)

