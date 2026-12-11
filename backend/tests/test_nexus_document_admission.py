"""Production-wired Nexus documents: real effects, durable ownership and admission races."""
import hashlib
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.actions.artifact_compensation import native_available
from backend.actions.executor import ActionExecutor
from backend.agents.competitive_systems import CompetitiveSystemsManager
from backend.agents.http_api import EvolutionHttpRuntime
from backend.commands import CommandService
from backend.chat_store import ChatStore
from backend.memory import task_memory


@unittest.skipUnless(native_available(), 'Requires the existing native protected artifact writer')
class NexusDocumentAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / 'state.db'
        self.executor = ActionExecutor(self.db, workspace_root=self.root / 'artifacts')
        self.commands = CommandService(self.executor)
        self.rt = EvolutionHttpRuntime(self.db, storage_dir=self.root / 'runtime',
            action_executor=self.executor, command_service=self.commands)
        self.nexus = self.rt.nexus

    def tearDown(self):
        self.rt.close()
        self.commands.close()
        self.executor.close()
        self.temp.cleanup()

    def plan(self, name='report', kind='docx', conversation='document-chat'):
        target = self.executor.workspace_root / f'{name}.{kind}'
        plan = self.nexus.plan(instruction='Crea un informe', conversation_id=conversation,
            hints={'required_families': ['doc.studio']}, context_refs={'doc.studio': {
                'output_path': str(target), 'kind': kind, 'title': 'Reviewed report', 'sections': ['Approved text']}})
        return plan, target

    def run_paused(self, plan, boundary, mutation):
        """Both sides rendezvous; no timing sleep is used to manufacture ordering."""
        arrived, resume = threading.Event(), threading.Event()
        result, errors = [], []
        original = getattr(self.executor, boundary)

        def pause(*args, **kwargs):
            arrived.set()
            if not resume.wait(8):
                raise AssertionError('Admission barrier was not released')
            return original(*args, **kwargs)

        def run():
            try:
                result.append(self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True))
            except Exception as exc:
                errors.append(exc)

        with patch.object(self.executor, boundary, side_effect=pause):
            worker = threading.Thread(target=run)
            worker.start()
            try:
                self.assertTrue(arrived.wait(8), 'Worker did not reach the actual admission boundary')
                mutation()
            finally:
                resume.set()
                worker.join(8)
            self.assertFalse(worker.is_alive(), 'Dispatch retained a worker')
        self.assertEqual(errors, [])
        self.assertEqual(len(result), 1)
        return result[0]

    def command_id(self, plan):
        step = next(s for s in plan['steps'] if s['family'] == 'doc.studio')
        return 'nexus-doc-' + hashlib.sha256(f"{plan['plan_id']}:1:{step['step_id']}".encode()).hexdigest()

    def test_real_document_uses_both_journals_and_identity_bound_compensation(self):
        plan, target = self.plan()
        with patch.object(self.nexus.competitive, 'create_and_verify_document', side_effect=AssertionError('Legacy writer forbidden')):
            result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'completed', result)
        command = self.commands.get(self.command_id(plan))
        self.assertEqual(command['command_id'], 'axx.document.create')
        self.assertEqual(command['state'], 'succeeded')
        action = self.executor.get_operation(command['action_operation_id'])
        self.assertTrue(action['evidence']['creation_receipt']['verified'])
        self.assertTrue(self.commands.compensation_preview(command['operation_id'])['available'])
        before = target.read_bytes(), target.stat().st_mtime_ns
        replay = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(replay['status'], 'completed', replay)
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0], 1)

    def test_revocation_committed_before_admission_prevents_effect(self):
        plan, target = self.plan()
        result = self.run_paused(plan, '_claim_owned_dispatch', lambda: self.nexus.revoke_plan(plan['plan_id']))
        self.assertEqual(result['status'], 'revoked', result)
        self.assertFalse(target.exists())
        command = self.commands.get(self.command_id(plan))
        self.assertTrue(command['evidence']['admission_denied'])
        self.assertEqual(command['dispatch_status'], 'not_attempted')

    def test_replay_rechecks_the_actual_artifact_without_rewriting_external_edits(self):
        plan, target = self.plan(kind='md')
        self.assertEqual(self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)['status'], 'completed')
        target.write_text('User edit after the original successful operation', encoding='utf-8')
        before = target.read_bytes(), target.stat().st_mtime_ns
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'unknown', result)
        self.assertFalse(any(edge['verified_effect'] for edge in result['causal_edges']))
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)
        self.assertEqual(self.commands.get(self.command_id(plan))['state'], 'succeeded')  # Historical receipt retained.

    def test_cancellation_expiry_and_memory_retirement_at_admission_prevent_effect(self):
        for cause in ('cancel', 'expiry', 'forget'):
            with self.subTest(cause=cause):
                plan, target = self.plan(cause, conversation='chat-' + cause)

                def mutate():
                    if cause == 'cancel':
                        self.commands.cancel(self.command_id(plan))
                    else:
                        with closing(sqlite3.connect(self.db)) as db, db:
                            if cause == 'expiry':
                                db.execute('UPDATE command_runs SET expires_at=0 WHERE operation_id=?', (self.command_id(plan),))
                            else:
                                db.execute('BEGIN IMMEDIATE')
                                task_memory.begin_forget(db, 'chat-forget', 'forget-fixture', 0)

                result = self.run_paused(plan, '_claim_owned_dispatch', mutate)
                self.assertEqual(result['status'], 'failed', result)
                self.assertFalse(target.exists())
                self.assertFalse(any(edge['verified_effect'] for edge in result['causal_edges']))

    def test_revocation_after_admission_preserves_known_effect_and_never_revives_plan(self):
        plan, target = self.plan()
        result = self.run_paused(plan, 'invoke_primitive', lambda: self.nexus.revoke_plan(plan['plan_id']))
        self.assertTrue(target.exists())
        self.assertEqual(result['status'], 'revoked', result)
        command = self.commands.get(self.command_id(plan))
        self.assertEqual(command['state'], 'succeeded')
        before = target.stat().st_mtime_ns
        self.assertEqual(self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)['status'], 'revoked')
        self.assertEqual(target.stat().st_mtime_ns, before)
        self.assertFalse(self.nexus._update_plan_status(plan['plan_id'], 'completed'))

    def test_concurrent_execution_and_revision_cannot_replace_running_authority(self):
        plan, target = self.plan()

        def competing():
            with self.assertRaises(PermissionError):
                self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
            with self.assertRaises(PermissionError):
                self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Replace report')
            self.nexus.execute(plan_id=plan['plan_id'])  # Awaiting approval cannot overwrite running.
            self.assertEqual(self.nexus._db.execute('SELECT status FROM nexus_cognitive_plans WHERE plan_id=?',
                                                    (plan['plan_id'],)).fetchone()[0], 'running')

        self.assertEqual(self.run_paused(plan, '_claim_owned_dispatch', competing)['status'], 'completed')
        self.assertTrue(target.exists())

    def test_unknown_parser_result_survives_service_recovery_without_repeating_effect(self):
        plan, target = self.plan()
        with patch.object(CompetitiveSystemsManager, 'verify_document', side_effect=ValueError('Unreadable fixture')):
            result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'unknown', result)
        before = target.read_bytes(), target.stat().st_mtime_ns
        self.commands.close()
        self.commands = CommandService(self.executor)
        self.rt.command_service = self.commands
        result = self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'unknown', result)
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)

    def test_foreign_owner_legacy_context_and_changed_parameters_never_write(self):
        plan, target = self.plan()
        with self.assertRaises(ValueError):
            self.nexus.execute(plan_id=plan['plan_id'], conversation_id='foreign-chat', confirm_sensitive=True)
        with self.assertRaises(PermissionError):
            self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True,
                context_refs={'doc.studio': {'title': 'Changed after approval'}})
        plan.pop('context_binding')
        self.nexus._save_plan(plan['plan_id'], 'document-chat', 'command', 'Crea un informe', plan, status='planned')
        with self.assertRaises(PermissionError):
            self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertFalse(target.exists())

    def test_model_allowed_roots_never_expand_executor_workspace(self):
        target = self.root / 'outside.docx'
        plan = self.nexus.plan(instruction='Crea un informe', conversation_id='scope-chat',
            hints={'required_families': ['doc.studio']}, context_refs={'allowed_roots': [str(self.root)],
            'doc.studio': {'output_path': str(target), 'kind': 'docx', 'title': 'Outside'}})
        with self.assertRaises(PermissionError):
            self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertFalse(target.exists())

    def test_original_connect_alias_uses_canonical_command_owner(self):
        store = ChatStore(self.db)
        try:
            with store.db() as db:
                owner = store._new(db, {'connect_id': 'original-connect-alias'})
            plan, target = self.plan(conversation='original-connect-alias')
            result = self.nexus.execute(plan_id=plan['plan_id'], conversation_id=owner, confirm_sensitive=True)
            self.assertEqual(result['status'], 'completed', result)
            self.assertTrue(target.exists())
            self.assertEqual(self.commands.get(self.command_id(plan))['conversation_id'], owner)
        finally:
            store.close()

    def test_prepared_command_tampering_is_rejected_in_same_admission_transaction(self):
        plan, target = self.plan()

        def change_preparation():
            import json
            with closing(sqlite3.connect(self.db)) as db, db:
                row = db.execute('SELECT result_json FROM command_runs WHERE operation_id=?',
                                 (self.command_id(plan),)).fetchone()
                changed = json.loads(row[0])
                changed['inputs']['document']['title'] = 'Different reviewed content'
                db.execute('UPDATE command_runs SET result_json=? WHERE operation_id=?',
                           (json.dumps(changed), self.command_id(plan)))

        result = self.run_paused(plan, '_claim_owned_dispatch', change_preparation)
        self.assertEqual(result['status'], 'failed', result)
        self.assertFalse(target.exists())

    def test_revision_cas_cannot_resurrect_a_revoked_plan(self):
        plan, target = self.plan()
        original = self.nexus.plan

        def revoke_during_replan(**kwargs):
            self.nexus.revoke_plan(plan['plan_id'])
            return original(**kwargs)

        with patch.object(self.nexus, 'plan', side_effect=revoke_during_replan), self.assertRaises(PermissionError):
            self.nexus.revise_plan(plan_id=plan['plan_id'], new_instruction='Revised approved report')
        self.assertEqual(self.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)['status'], 'revoked')
        self.assertFalse(target.exists())

    def test_close_retires_admission_and_waits_for_owned_worker(self):
        plan, target = self.plan()
        closing = threading.Event()
        closer_errors = []
        original_wait = self.nexus._idle.wait_for

        def waiting(*args, **kwargs):
            closing.set()  # close has already committed revoked before waiting.
            return original_wait(*args, **kwargs)

        def close():
            try:
                self.nexus.close()
            except Exception as exc:
                closer_errors.append(exc)

        closer = threading.Thread(target=close)

        def start_close():
            closer.start()
            self.assertTrue(closing.wait(8))

        with patch.object(self.nexus._idle, 'wait_for', side_effect=waiting):
            result = self.run_paused(plan, '_claim_owned_dispatch', start_close)
            closer.join(8)
        self.assertFalse(closer.is_alive())
        self.assertEqual(closer_errors, [])
        self.assertEqual(result['status'], 'revoked', result)
        self.assertFalse(target.exists())

