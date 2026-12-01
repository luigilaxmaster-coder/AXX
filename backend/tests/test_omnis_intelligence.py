"""Actual SQLite, CommandService effects and independent artifact readback."""
from pathlib import Path
import tempfile
import unittest
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.chat_store import ChatStore
from backend.agents.http_api import EvolutionHttpRuntime
from backend.agents.intelligence import MissionIntelligence
from backend.memory import task_memory
from backend.tests.test_acts_inference import act_spec, CANONICAL_AXX_FORMS


class MissionIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name); db = root / 'state.db'
        self.chats = ChatStore(db); self.addCleanup(self.chats.close)
        self.cid = self.chats.mutate('create', {})['id']
        self.executor = ActionExecutor(db, root / 'artifacts'); self.addCleanup(self.executor.close)
        self.commands = CommandService(self.executor); self.addCleanup(self.commands.close)
        self.rt = EvolutionHttpRuntime(db, storage_dir=root / 'runtime', chat_store=self.chats,
            action_executor=self.executor, command_service=self.commands)
        self.addCleanup(self.rt.close)
        for flag in ('omnis_core_v1', 'omnis_active_v1', 'omnis_overseer_v1', 'omnis_continuity_v1'):
            self.rt.flags.set_flag(flag, True, reason='Owned temporary artifact acceptance')
        criteria = [{'id': name, 'kind': 'text_exact', 'parameters': {'path': name + '.txt', 'text': name}}
                    for name in ('first', 'second')]
        self.graph = self.rt.orchestrator.start_run(run_id='mission', conversation_id=self.cid, lead_agent_id='lead',
            goal_spec={'objective': 'Produce exactly two declared files', 'criteria': criteria}, nodes=[
                {'task_id': name, 'depends_on': [] if name == 'first' else ['first'],
                 'action_spec': {'criterion_id': name, 'command_id': 'axx.artifact.write',
                                 'inputs': {'path': name + '.txt', 'content': name}}}
                for name in ('first', 'second')])['graph']
        self.binding = self.rt.event_hub.capture_context(self.cid)

    def checkpoint(self):
        return self.rt.event_hub.save_checkpoint(self.cid, event_context=self.binding,
            checkpoint_id='checkpoint', run_id='mission', expected_goal_hash=self.graph['goal_hash'],
            expected_graph_version=self.graph['graph_version'])

    def resume(self, checkpoint, **changes):
        args = dict(checkpoint_id=checkpoint['checkpoint_id'],
                    expected_checkpoint_sha256=checkpoint['checkpoint_sha256'], confirmed=True)
        args.update(changes)
        return self.rt.intelligence.resume(self.cid, **args)

    def complete_first(self):
        self.commands.prepare('axx.artifact.write', {'path': 'first.txt', 'content': 'first'},
            operation_id='original-first', conversation_id=self.cid)
        self.assertEqual(self.commands.execute('original-first', approved=True)['state'], 'succeeded')
        self.rt.task_graph.lease_and_start_task('first', lease_id='original-owner', operation_id='original-first')
        self.rt.task_graph.submit_for_verification('first', result={'operation_id': 'original-first'}, evidence={'receipt': True})
        self.rt.task_graph.complete_verified_task('first', verifier_evidence={'verified': True, 'receipt': 'original-first'})

    def test_only_pending_artifact_executes_and_original_prefix_remains(self):
        self.complete_first()
        before = self.rt.task_graph.get_task('first')
        audit = self.rt.intelligence.audit(self.cid, 'mission')
        self.assertEqual(audit['missing_requirement_ids'], ['second'])
        self.assertFalse(audit['goal_verified'])
        self.assertEqual(audit['findings'][0]['requirement_id'], 'second')
        self.assertEqual(audit['findings'][0]['category'], 'pending_requirement')
        result = self.resume(self.checkpoint())
        self.assertEqual(result['effects_dispatched'], 1)
        self.assertEqual([r['task_id'] for r in result['receipts']], ['second'])
        self.assertTrue(result['after']['goal_verified'])
        self.assertEqual(result['after']['findings'], [])
        self.assertEqual(self.rt.task_graph.get_task('first'), before)
        self.assertEqual((self.executor.workspace_root / 'second.txt').read_text(), 'second')
        self.assertFalse(result['verified_prefix_replayed'])

    def test_agent_completed_report_does_not_prove_missing_artifacts(self):
        for task in ('first', 'second'):
            self.rt.task_graph.ready_tasks('mission')
            self.rt.task_graph.lease_and_start_task(task, lease_id='reported-' + task)
            self.rt.task_graph.submit_for_verification(task, result={'reported': 'done'}, evidence={'claimed': True})
            self.rt.task_graph.complete_verified_task(task, verifier_evidence={'verified': True, 'claimed': True})
        audit = self.rt.intelligence.audit(self.cid, 'mission')
        self.assertEqual(audit['reported_state'], 'completed')
        self.assertEqual(audit['missing_requirement_ids'], ['first', 'second'])
        self.assertFalse(audit['goal_verified'])
        self.assertEqual(audit['todo_obligations_added'], 0)

    def test_no_authorization_disabled_flag_and_unsafe_agent_command_block(self):
        checkpoint = self.checkpoint()
        with self.assertRaises(ValueError): self.resume(checkpoint, confirmed=False)
        self.rt.flags.set_flag('omnis_active_v1', False, reason='Revoked')
        with self.assertRaises(ValueError): self.resume(checkpoint)
        self.rt.flags.set_flag('omnis_active_v1', True, reason='Fixture')
        with self.rt.task_graph._connect() as db, db:
            db.execute("UPDATE task_graph_nodes SET action_spec_json=? WHERE task_id='first'",
                ('{"criterion_id":"first","command_id":"axx.shell.powershell","inputs":{}}',))
        with self.assertRaisesRegex(ValueError, 'differs'): self.resume(checkpoint)
        self.assertEqual(self.executor.list_operations(), [])

    def test_existing_wrong_output_is_not_overwritten(self):
        target = self.executor.workspace_root / 'first.txt'; target.write_text('wrong')
        with self.assertRaisesRegex(ValueError, 'OUTPUT_MISMATCH'): self.resume(self.checkpoint())
        self.assertEqual(target.read_text(), 'wrong')
        self.assertEqual(self.rt.task_graph.get_task('first')['attempt'], 0)

    def test_reserved_continuation_needs_live_owner_even_after_restart(self):
        for identity in ('omnis-orphan', 'omnis-stale'):
            self.commands.prepare('axx.artifact.write', {'path': identity + '.txt', 'content': 'never'},
                operation_id=identity, conversation_id=self.cid)
        self.rt.task_graph.lease_and_start_task('first', lease_id='previous-runtime', operation_id='omnis-stale')
        self.rt.intelligence.close()
        self.rt.intelligence = MissionIntelligence(self.rt)
        for identity in ('omnis-orphan', 'omnis-stale'):
            result = self.commands.execute(identity, approved=True)
            self.assertEqual(result['state'], 'failed')
            self.assertEqual(result['error']['code'], 'DISPATCH_REJECTED')
            self.assertFalse((self.executor.workspace_root / (identity + '.txt')).exists())

    def test_review_does_not_offer_unsafe_or_mismatching_producer(self):
        import json
        with self.rt.task_graph._connect() as db, db:
            db.execute("UPDATE task_graph_nodes SET action_spec_json=? WHERE task_id='first'",
                (json.dumps({'criterion_id': 'first', 'command_id': 'axx.artifact.write',
                    'inputs': {'path': 'unapproved.txt', 'content': 'wrong'}}),))
        result = self.rt.intelligence.prepare_continuation(self.cid, 'mission')
        self.assertFalse(result['can_request_resume'])
        self.assertEqual(result['producer_blockers'][0]['reason'], 'ORIGINAL_TYPED_COMMAND_MISMATCH')
        self.assertEqual(self.executor.list_operations(), [])

    def test_unknown_and_cancelled_never_dispatch(self):
        checkpoint = self.checkpoint()
        self.rt.task_graph.lease_and_start_task('first', lease_id='lost', operation_id='unknown-original')
        self.rt.task_graph.mark_unknown('first')
        with self.assertRaisesRegex(ValueError, 'BLOCKED'): self.resume(checkpoint)
        self.assertEqual(self.executor.list_operations(), [])

    def test_cross_chat_and_mutated_goal_rejected(self):
        other = self.chats.mutate('create', {})['id']
        with self.assertRaises(ValueError): self.rt.intelligence.audit(other, 'mission')
        checkpoint = self.checkpoint()
        with self.rt.task_graph._connect() as db, db:
            db.execute("UPDATE task_graph_runs SET goal_hash=? WHERE run_id='mission'", ('f' * 64,))
        with self.assertRaisesRegex(ValueError, 'BLOCKED'): self.resume(checkpoint)

    def test_missing_confirmed_prefix_is_detected_without_replaying_or_dispatching_suffix(self):
        self.complete_first(); checkpoint = self.checkpoint()
        before = self.rt.task_graph.get_task('first')
        (self.executor.workspace_root / 'first.txt').unlink()
        audit = self.rt.intelligence.audit(self.cid, 'mission')
        finding = next(f for f in audit['findings'] if f['requirement_id'] == 'first')
        self.assertEqual(finding['category'], 'reported_completion_gap')
        prepared = self.rt.intelligence.prepare_continuation(self.cid, 'mission')
        self.assertFalse(prepared['can_request_resume']); self.assertTrue(prepared['producer_blockers'])
        with self.assertRaisesRegex(ValueError, 'independent requirement evidence changed'): self.resume(checkpoint)
        self.assertFalse((self.executor.workspace_root / 'second.txt').exists())
        self.assertEqual(self.rt.task_graph.get_task('first'), before)
        self.assertEqual(len(self.executor.list_operations()), 1)
        args = self.handoff_args(checkpoint); calls = []
        with self.assertRaisesRegex(ValueError, 'before transport'):
            self.rt.intelligence.handoff(self.cid, infer=lambda *a, **k: calls.append(True), **args)
        self.assertEqual(calls, [])

    def test_confirmed_prefix_bytes_are_leased_during_pending_effect(self):
        import os
        if os.name != 'nt': self.skipTest('Windows file leases required')
        self.complete_first(); execute = self.commands.execute; checked = []
        def with_concurrent_edit(operation_id, **kwargs):
            with self.assertRaises(OSError):
                (self.executor.workspace_root / 'first.txt').write_text('concurrent user edit', encoding='utf-8')
            checked.append(True)
            return execute(operation_id, **kwargs)
        self.commands.execute = with_concurrent_edit
        result = self.resume(self.checkpoint())
        self.assertEqual(checked, [True]); self.assertTrue(result['after']['goal_verified'])
        self.assertEqual((self.executor.workspace_root / 'first.txt').read_text(), 'first')

    def test_cancelled_requirement_is_not_suggested_for_reactivation(self):
        self.rt.task_graph.cancel_task('first', reason='Explicit user cancellation')
        audit = self.rt.intelligence.audit(self.cid, 'mission')
        self.assertEqual(audit['findings'], [])
        self.assertEqual(audit['recovery_disposition'], 'cancelled_no_reactivation')
        self.assertFalse(self.rt.intelligence.prepare_continuation(self.cid, 'mission')['can_request_resume'])

    def test_watch_restores_original_generation_and_forget_erases_selection(self):
        self.rt.intelligence.watch(self.cid, 'mission')
        self.rt.intelligence.close()
        self.rt.intelligence = MissionIntelligence(self.rt)
        self.assertIn((self.cid, 'mission'), self.rt.intelligence.watches)
        self.assertIsNone(self.rt.intelligence.watches[(self.cid, 'mission')]['latest'])
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.cid, 'forget', 0)
        self.chats.forget_task(self.cid, ref)
        with self.rt.task_graph._connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_mission_watches').fetchone()[0], 0)
        with self.assertRaises(ValueError): self.rt.intelligence.audit(self.cid, 'mission')

    def handoff_args(self, checkpoint):
        self.rt.flags.set_flag('agent_profiles_v1', True, reason='Selected transport fixture')
        self.rt.registry.create_profile(act_spec('recipient', 'Recipient', CANONICAL_AXX_FORMS[0], 'fixture', 'model'))
        return dict(checkpoint_id=checkpoint['checkpoint_id'], expected_checkpoint_sha256=checkpoint['checkpoint_sha256'],
            target_act_id='recipient', target_revision=1, operation_id='omnis-handoff-once', confirmed=True,
            resolve=lambda _: {'act_id': 'recipient', 'revision': 1})

    def test_handoff_ack_then_exact_continuation_and_retry_does_not_resend(self):
        self.complete_first(); checkpoint = self.checkpoint(); args = self.handoff_args(checkpoint)
        calls = []
        def infer(act, envelope, cid, cancel_event=None):
            calls.append(envelope)
            self.assertNotIn('tools', envelope['generation'])
            return {'ok': True, 'message': {'content': 'Only second remains'}}, {'model_verified': True}
        result = self.rt.intelligence.handoff(self.cid, infer=infer, **args)
        self.assertTrue(result['continuation']['after']['goal_verified'])
        self.assertEqual(result['continuation']['effects_dispatched'], 1)
        replay = self.rt.intelligence.handoff(self.cid, infer=infer, **args)
        self.assertTrue(replay['replayed']); self.assertEqual(len(calls), 1)

    def test_lost_handoff_ack_never_resends_or_dispatches_under_new_identity(self):
        checkpoint = self.checkpoint(); args = self.handoff_args(checkpoint); calls = []
        def lost(*a, **k): calls.append(True); raise TimeoutError('Controlled lost response')
        with self.assertRaises(TimeoutError): self.rt.intelligence.handoff(self.cid, infer=lost, **args)
        with self.assertRaisesRegex(ValueError, 'reconcile'): self.rt.intelligence.handoff(self.cid, infer=lost, **args)
        args['operation_id'] = 'omnis-handoff-another'
        with self.assertRaisesRegex(ValueError, 'already admitted'): self.rt.intelligence.handoff(self.cid, infer=lost, **args)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.executor.list_operations(), [])

    def test_close_cancels_real_inflight_handoff_owner_before_closing_journals(self):
        import threading
        checkpoint = self.checkpoint(); args = self.handoff_args(checkpoint)
        entered = threading.Event(); failures = []
        def infer(*a, cancel_event=None, **k):
            entered.set()
            if not cancel_event.wait(3): raise AssertionError('Handoff cancellation did not reach the transport')
            raise ValueError('Controlled transport cancelled')
        def transfer():
            try: self.rt.intelligence.handoff(self.cid, infer=infer, **args)
            except ValueError as exc: failures.append(str(exc))
        owner = threading.Thread(target=transfer); owner.start()
        self.assertTrue(entered.wait(3))
        self.rt.intelligence.close(); owner.join(3)
        self.assertFalse(owner.is_alive())
        self.assertEqual(failures, ['Controlled transport cancelled'])
        with self.rt.registry._connect() as db:
            row = db.execute('SELECT status FROM act_team_run_receipts WHERE run_id=?', (args['operation_id'],)).fetchone()
        self.assertEqual(row['status'], 'unknown')
        self.assertEqual(self.executor.list_operations(), [])


if __name__ == '__main__': unittest.main()
