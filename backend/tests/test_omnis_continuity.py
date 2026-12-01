"""Durable mission indexes and non-executing recovery proposals on real SQLite."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from backend.agents.continuity import ContinuityConflict
from backend.agents.events import EventHub
from backend.agents.orchestrator import MultiAgentOrchestrator
from backend.agents.superpowers import IndependentVerifierService
from backend.agents.task_graph import TaskGraphEngine
from backend.chat_store import ChatStore
from backend.memory import task_memory


class OmnisContinuityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'state.db'
        self.chats = ChatStore(self.path)
        self.addCleanup(self.chats.close)
        self.cid = self.chats.mutate('create', {})['id']
        self.other = self.chats.mutate('create', {})['id']
        self.hub = EventHub(self.path)
        self.addCleanup(self.hub.close)
        self.graph = TaskGraphEngine(self.path)
        self.addCleanup(self.graph.close)
        self.orchestrator = MultiAgentOrchestrator(task_graph=self.graph, event_hub=self.hub,
                                                  verifier=IndependentVerifierService())
        self.run = self.orchestrator.start_run(run_id='mission', conversation_id=self.cid, lead_agent_id='lead',
            goal_spec={'objective': 'PRIVATE_GOAL'}, nodes=[{'task_id': 'first', 'is_pure': True},
            {'task_id': 'second', 'depends_on': ['first'], 'is_pure': True}])['graph']
        self.binding = self.hub.capture_context(self.cid)

    def save(self, hub=None, **changes):
        args = dict(event_context=self.binding, checkpoint_id='checkpoint', run_id='mission',
                    expected_goal_hash=self.run['goal_hash'], expected_graph_version=self.run['graph_version'])
        args.update(changes)
        return (hub or self.hub).save_checkpoint(self.cid, **args)

    def reconcile(self, checkpoint):
        return self.hub.reconcile_checkpoint(self.cid, event_context=self.binding,
            checkpoint_id=checkpoint['checkpoint_id'], expected_checkpoint_sha256=checkpoint['checkpoint_sha256'])

    def complete_first(self, unverified_items=None):
        self.graph.lease_and_start_task('first', lease_id='lease-first', operation_id='op-first')
        self.graph.submit_for_verification('first', result={'fixture': 'PRIVATE_RESULT'}, evidence={'fixture': True})
        self.graph.complete_verified_task('first', verifier_evidence={'verified': True, 'fixture': 'independent-test'},
                                         unverified_items=unverified_items)

    def test_checkpoint_survives_reopen_is_idempotent_and_contains_refs_not_effect_parameters(self):
        checkpoint = self.save()
        reopened = EventHub(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(self.save(reopened), checkpoint)
        self.assertEqual(reopened.load_checkpoint(self.cid, event_context=self.binding, checkpoint_id='checkpoint'), checkpoint)
        self.assertFalse(checkpoint['goal_verified'])
        self.assertFalse(checkpoint['contains_effect_parameters'])
        self.assertNotIn('PRIVATE_GOAL', json.dumps(checkpoint))
        self.assertEqual(checkpoint['goal_ref']['goal_hash'], self.run['goal_hash'])

    def test_pending_work_is_only_a_proposal_without_automatic_redispatch(self):
        proposal = self.reconcile(self.save())
        self.assertTrue(proposal['resume_eligible'])
        self.assertTrue(proposal['requires_authorization'])
        self.assertFalse(proposal['can_resume_automatically'])
        self.assertEqual(proposal['effects_dispatched'], 0)
        self.assertEqual(set(proposal['pending_task_ids']), {'first', 'second'})
        self.assertEqual(self.graph.get_task('first')['attempt'], 0)

    def test_verified_prefix_is_retained_and_not_requested_again(self):
        self.complete_first()
        checkpoint = self.save()
        proposal = self.reconcile(checkpoint)
        self.assertEqual(proposal['verified_task_ids'], ['first'])
        self.assertEqual(proposal['pending_task_ids'], ['second'])
        self.assertNotIn('PRIVATE_RESULT', json.dumps(checkpoint))
        self.assertTrue(proposal['goal_verification_pending'])

    def test_active_owner_and_unknown_effect_block_handoff_without_repeating_operation(self):
        checkpoint = self.save()
        self.graph.lease_and_start_task('first', lease_id='lease-first', operation_id='effect-original')
        active = self.reconcile(checkpoint)
        self.assertFalse(active['resume_eligible'])
        self.assertIn('active_owner_not_reconciled', active['blocking_reasons'])
        self.graph.mark_unknown('first')
        unknown = self.reconcile(checkpoint)
        self.assertIn('effect-original', unknown['operation_ids_to_reconcile'])
        self.assertIn('unknown_effects_require_reconciliation', unknown['blocking_reasons'])
        self.assertEqual(self.graph.get_task('first')['attempt'], 1)

    def test_explicit_cancellation_is_never_treated_as_abandonment(self):
        checkpoint = self.save()
        self.graph.cancel_task('first', reason='Owner cancelled')
        proposal = self.reconcile(checkpoint)
        self.assertFalse(proposal['resume_eligible'])
        self.assertIn('human_or_cancelled_state', proposal['blocking_reasons'])
        self.assertFalse(proposal['can_resume_automatically'])

    def test_goal_revision_and_verified_receipt_drift_are_detected(self):
        self.complete_first()
        checkpoint = self.save()
        with self.chats.db() as db:
            db.execute("UPDATE task_graph_runs SET goal_hash=? WHERE run_id='mission'", ('f' * 64,))
            db.execute("UPDATE task_graph_nodes SET evidence_json='{}' WHERE task_id='first'")
        proposal = self.reconcile(checkpoint)
        self.assertIn('goal_revision_changed', proposal['blocking_reasons'])
        self.assertIn('verified_prefix_changed', proposal['blocking_reasons'])
        self.assertFalse(proposal['resume_eligible'])

    def test_stale_source_request_digest_and_checkpoint_id_conflicts_are_explicit(self):
        with self.assertRaises(ContinuityConflict):
            self.save(expected_goal_hash='f' * 64)
        checkpoint = self.save()
        with self.assertRaises(ContinuityConflict):
            self.save(expected_graph_version=2)
        with self.assertRaises(ContinuityConflict):
            self.hub.reconcile_checkpoint(self.cid, event_context=self.binding,
                checkpoint_id='checkpoint', expected_checkpoint_sha256='f' * 64)
        fresh = self.save(checkpoint_id='second-checkpoint')
        self.assertEqual(fresh['revision'], checkpoint['revision'] + 1)

    def test_tampered_checkpoint_and_cross_chat_access_are_rejected(self):
        self.save()
        with self.assertRaises(ValueError):
            self.hub.load_checkpoint(self.other, event_context=self.hub.capture_context(self.other), checkpoint_id='checkpoint')
        with self.chats.db() as db:
            db.execute("UPDATE runtime_mission_checkpoints SET checkpoint_json=json_set(checkpoint_json,'$.run_status','completed')")
        with self.assertRaisesRegex(ContinuityConflict, 'INTEGRITY'):
            self.hub.load_checkpoint(self.cid, event_context=self.binding, checkpoint_id='checkpoint')

    def test_forgetting_invalidates_checkpoint_and_erases_its_payload(self):
        checkpoint = self.save()
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.cid, 'forget', 0)
        result = self.chats.forget_task(self.cid, ref)
        self.assertEqual(result['counts']['checkpoints_retired'], 1)
        with self.assertRaises(ValueError):
            self.reconcile(checkpoint)
        with self.chats.db() as db:
            row = db.execute('SELECT checkpoint_json,checkpoint_sha256,invalidated FROM runtime_mission_checkpoints').fetchone()
            self.assertEqual(tuple(row), ('{}', '', 1))

    def test_handoff_requires_exact_target_and_does_not_send_context_or_grants(self):
        checkpoint = self.save()
        args = dict(event_context=self.binding, checkpoint_id='checkpoint',
                    expected_checkpoint_sha256=checkpoint['checkpoint_sha256'])
        prepared = self.hub.prepare_context_handoff(self.cid, target={'provider': 'claude', 'session_id': 'selected'}, **args)
        self.assertEqual(prepared['dispatch_status'], 'not_dispatched')
        self.assertTrue(prepared['requires_context_transfer_authorization'])
        self.assertEqual(prepared['grants_added'], [])
        for target in ({'provider': 'unregistered', 'session_id': 'x'},
                       {'provider': 'claude', 'session_id': 'x', 'approved': True},
                       {'provider': 'claude', 'session_id': '\0'}):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.hub.prepare_context_handoff(self.cid, target=target, **args)

    def test_two_hubs_create_one_checkpoint_receipt_under_concurrency(self):
        other = EventHub(self.path)
        self.addCleanup(other.close)
        with ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(lambda hub: self.save(hub), [self.hub, other]))
        self.assertEqual(receipts[0], receipts[1])
        with self.chats.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_mission_checkpoints').fetchone()[0], 1)

    def test_reconciliation_preserves_spent_budget_instead_of_rearming_it(self):
        checkpoint = self.save()
        with self.chats.db() as db:
            db.execute('UPDATE task_graph_runs SET spent_cost_usd=max_cost_usd WHERE run_id=?', ('mission',))
        proposal = self.reconcile(checkpoint)
        self.assertEqual(proposal['budget']['remaining_cost_usd'], 0)
        self.assertIn('budget_exhausted', proposal['blocking_reasons'])
        self.assertFalse(proposal['resume_eligible'])

    def test_completed_task_with_unverified_items_stays_pending_for_review(self):
        self.complete_first(unverified_items=['native-check-still-pending'])
        checkpoint = self.save()
        proposal = self.reconcile(checkpoint)
        self.assertNotIn('first', proposal['verified_task_ids'])
        self.assertIn('first', proposal['pending_task_ids'])
        self.assertIn('task_has_unverified_items', proposal['blocking_reasons'])
        self.assertFalse(proposal['resume_eligible'])
        self.assertTrue(proposal['goal_verification_pending'])

    def test_revoked_approved_card_cannot_even_lease_the_original_task(self):
        self.orchestrator.request_human_approval(conversation_id=self.cid, run_id='mission', task_id='first',
            agent_id='lead', operation_id='approved-before-forget', tool_name='fixture', risk_class='low')
        self.orchestrator.resolve_human_approval(operation_id='approved-before-forget', approved=True)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.cid, 'forget', 0)
        self.chats.forget_task(self.cid, ref)
        effect = Mock()
        with self.assertRaises(ValueError):
            self.orchestrator.dispatch_approved_tool(operation_id='approved-before-forget', lease_id='late',
                verifier_agent_id='independent', execute_fn=effect)
        effect.assert_not_called()
        self.assertEqual(self.graph.get_task('first')['attempt'], 0)


if __name__ == '__main__':
    unittest.main()
