"""Exercise the Acts approval and execution contract on a local HTTP instance."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from backend.action_learning import ActionLearning
from backend.memory import task_memory
from backend.actions.executor import ActionExecutionError
from backend.actions.tools import get_tool
from backend.agents import context as runtime_context
from backend.agents.task_graph import TaskGraphEngine
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient, _grant_fixture_artifact_writer, _start_bound_server, _stop_bound_server,
)


class ActsHttpAdmissionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.services = None
        self.addCleanup(self.close_runtime)
        self.open_runtime()
        self.runtime.flags.set_flag('team_chat_v1', True, reason='isolated Acts admission fixture')
        self.runtime.flags.set_flag('agent_profiles_v1', True, reason='isolated Acts profile fixture')
        _grant_fixture_artifact_writer(self.runtime, self.executor.workspace_root, 'axx-builder')
        self.params = {'path': 'artifact.txt', 'content': 'approved text'}
        self.card = {'conversation_id': 'review-chat', 'run_id': 'review-run', 'task_id': 'review-task',
                     'agent_id': 'axx-builder', 'operation_id': 'review-op', 'tool_name': 'file_artifact_writer',
                     'parameters': self.params}
        self.effect = self.executor.workspace_root / 'artifact.txt'
        self.post('runs/start', {
            'run_id': 'review-run', 'conversation_id': 'review-chat', 'lead_agent_id': 'axx-lead',
            'nodes': [{'task_id': 'review-task', 'agent_id': 'axx-builder', 'max_attempts': 1,
                       'action_spec': {'tool_name': 'file_artifact_writer', 'inputs': self.params}}],
        })

    def open_runtime(self):
        self.services = _start_bound_server(self.root / 'state.db', self.root)
        server, self.chats, _, self.executor, _, _ = self.services
        self.runtime = server.evolution_runtime
        self.client = _HttpTestClient(server.server_port, server.host_token)

    def close_runtime(self):
        if self.services is not None:
            services, self.services = self.services, None
            _stop_bound_server(*services)

    def post(self, route, body, status=200):
        actual, payload = self.client.request('POST', f'/axx-api/agents/v1/{route}', body)
        self.assertEqual(actual, status, payload)
        return payload

    def approve(self, **fields):
        card = self.post('approvals/request', self.card | fields)['approval']
        self.post('approvals/resolve', {'operation_id': 'review-op', 'approved': True})
        return card

    def execute(self, status=200, **fields):
        return self.post('runs/execute-task', {'task_id': 'review-task', 'operation_id': 'review-op'} | fields, status)

    def read_operation(self, status=200, **fields):
        query = urlencode(dict(run_id='review-run', task_id='review-task', operation_id='review-op') | fields)
        code, result = self.client.request('GET', '/axx-api/agents/v1/runs/operation?' + query)
        self.assertEqual(code, status, result)
        return result.get('operation')

    def reconcile(self, status=200, **fields):
        return self.post('runs/reconcile', dict(run_id='review-run', conversation_id='review-chat',
                                               lead_agent_id='axx-lead') | fields, status)

    def assert_unstarted(self):
        node = self.runtime.task_graph.get_task('review-task')
        self.assertEqual(node['state'], 'ready')
        self.assertEqual(node['attempt'], 0)
        self.assertFalse(node['dispatched'])
        self.assertIsNone(self.executor.get_operation('review-op'))
        self.assertFalse(self.effect.exists())

    def test_exact_mode_is_reviewed_and_an_omitted_mode_uses_the_approved_value(self):
        card = self.approve()
        self.assertEqual(card['delivery_mode'], 'background')
        events = self.runtime.event_hub.replay_sse('review-chat')['events']
        reviewed = next(event['payload'] for event in events if event['type'] == 'approval.requested')
        self.assertEqual(reviewed['delivery_mode'], 'background')
        self.assertNotIn('parameters', reviewed)
        self.execute(status=403, delivery_mode='foreground')
        self.assert_unstarted()
        node = self.execute()['task']
        self.assertEqual((node['state'], node['operation_id'], node['attempt']), ('completed', 'review-op', 1))
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])
        self.assertTrue(self.executor.get_operation('review-op')['postconditions_passed'])

    def test_wrong_owner_or_changed_parameters_cannot_open_a_review(self):
        for body in ({'agent_id': 'axx-lead'}, {'conversation_id': 'other-chat'},
                     {'run_id': 'other-run'}, {'parameters': self.params | {'content': 'changed'}}):
            with self.subTest(body=body):
                self.post('approvals/request', self.card | body, status=403)
        self.assert_unstarted()

    def test_missing_or_denying_grant_keeps_review_closed(self):
        registry = self.runtime.registry
        self.assertTrue(registry.revoke_permission('axx-builder', 'axx-builder.files'))
        self.post('approvals/request', self.card, status=403)
        registry.grant_permission(grant_id='allow', agent_id='axx-builder', tool_id='axx.computer',
                                  resource_pattern=str(self.effect), operation_kinds=['files'])
        registry.grant_permission(grant_id='deny', agent_id='axx-builder', tool_id='axx.computer',
                                  resource_pattern=str(self.effect), operation_kinds=['files'], approval_mode='deny')
        self.post('approvals/request', self.card, status=403)
        self.assert_unstarted()

    def test_grant_cannot_expand_the_profile_root(self):
        registry = self.runtime.registry
        profile = registry.get_profile('axx-builder')
        registry.update_profile('axx-builder', {'workspace': profile['workspace'] | {
            'allowed_roots': [str(self.executor.workspace_root / 'subfolder')],
        }}, expected_revision=profile['revision'])
        self.post('approvals/request', self.card, status=403)
        self.assert_unstarted()

    def test_reissued_identical_grant_cannot_dispatch_an_older_review(self):
        card = self.approve()
        self.assertEqual(card['capability_id'], 'axx.artifact.write')
        registry = self.runtime.registry
        self.assertTrue(registry.revoke_permission('axx-builder', 'axx-builder.files'))
        registry.grant_permission(grant_id='axx-builder.files', agent_id='axx-builder', tool_id='axx.computer',
                                  resource_pattern=str(self.executor.workspace_root / '*'), operation_kinds=['files'])
        self.execute(status=403)
        self.assert_unstarted()
        fresh = self.post('approvals/request', self.card | {'operation_id': 'fresh-review'})['approval']
        self.assertNotEqual(card['capability_fingerprint'], fresh['capability_fingerprint'])
        self.post('approvals/resolve', {'operation_id': 'fresh-review', 'approved': True})
        self.assertEqual(self.execute(operation_id='fresh-review')['task']['state'], 'completed')

    def test_lease_transaction_rechecks_grant_after_preflight(self):
        self.approve()
        tool = get_tool('file_artifact_writer')
        preconditions = tool.verify_preconditions

        def revoke_after_preconditions(inputs):
            result = preconditions(inputs)
            self.assertTrue(result[0])
            self.assertTrue(self.runtime.registry.revoke_permission('axx-builder', 'axx-builder.files'))
            return result

        with patch.object(tool, 'verify_preconditions', side_effect=revoke_after_preconditions):
            self.execute(status=403)
        self.assert_unstarted()

    def test_lease_transaction_rechecks_feature_flags_after_preflight(self):
        self.approve()
        tool = get_tool('file_artifact_writer')
        preconditions = tool.verify_preconditions

        for flag in ('team_chat_v1', 'agent_profiles_v1'):
            with self.subTest(flag=flag):
                def disable_after_preconditions(inputs):
                    result = preconditions(inputs)
                    self.assertTrue(result[0])
                    self.runtime.flags.set_flag(flag, False, reason='isolated dispatch gate fixture')
                    return result

                with patch.object(tool, 'verify_preconditions', side_effect=disable_after_preconditions):
                    self.execute(status=403)
                self.assert_unstarted()
                self.runtime.flags.set_flag(flag, True, reason='restore isolated dispatch gate fixture')

    def test_disabled_catalog_and_expired_grant_reject_before_attempt(self):
        self.approve()
        entry = self.runtime.command_service.commands['axx.artifact.write']
        entry['execution_enabled'] = False
        self.execute(status=403)
        self.assert_unstarted()
        entry['execution_enabled'] = True
        registry = self.runtime.registry
        registry.grant_permission(grant_id='axx-builder.files', agent_id='axx-builder', tool_id='axx.computer',
                                  resource_pattern=str(self.effect), operation_kinds=['files'],
                                  expires_at_ms=registry.clock())
        self.execute(status=403)
        self.assert_unstarted()

    def test_catalog_text_limit_applies_to_the_stored_task(self):
        oversized = self.params | {'content': 'é' * 32769}
        self.post('runs/start', {'run_id': 'oversized-run', 'conversation_id': 'review-chat', 'lead_agent_id': 'axx-builder',
                                 'nodes': [{'task_id': 'oversized-task', 'action_spec': {
                                     'tool_name': 'file_artifact_writer', 'inputs': oversized}}]})
        self.post('approvals/request', self.card | {'run_id': 'oversized-run', 'task_id': 'oversized-task',
                                                    'parameters': oversized}, status=400)
        self.assertEqual(self.runtime.task_graph.get_task('oversized-task')['attempt'], 0)
        self.assertIsNone(self.executor.get_operation('review-op'))

    def test_changed_destination_precondition_does_not_consume_attempt(self):
        self.approve()
        self.effect.write_text('other owner', encoding='utf-8')
        self.execute(status=400)
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['attempt'], 0)
        self.assertEqual(self.effect.read_text(encoding='utf-8'), 'other owner')
        self.assertIsNone(self.executor.get_operation('review-op'))

    def test_operation_id_keeps_first_review_and_does_not_change_mode(self):
        self.approve(delivery_mode='foreground')
        self.post('approvals/request', self.card | {'delivery_mode': 'background'}, status=403)
        existing = self.post('approvals/request', self.card | {'delivery_mode': 'foreground'})['approval']
        self.assertEqual((existing['status'], existing['delivery_mode']), ('approved', 'foreground'))
        self.assert_unstarted()
        self.assertEqual(self.execute()['task']['state'], 'completed')

    def test_retired_context_is_rejected_before_dispatch(self):
        self.approve()
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.begin_forget(db, 'review-chat', 'clear-review-context', 0)
        self.execute(status=400)
        self.assert_unstarted()

    def test_context_retired_after_lease_blocks_executor_dispatch(self):
        self.approve()
        execute = self.executor.execute_action

        def retire_before_executor(*args, **kwargs):
            self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'running')
            with self.chats.db() as db:
                db.execute('BEGIN IMMEDIATE')
                task_memory.begin_forget(db, 'review-chat', 'retire-after-lease', 0)
            return execute(*args, **kwargs)

        with patch.object(self.executor, 'execute_action', side_effect=retire_before_executor):
            self.assertNotIn('task', self.execute(status=400))
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'failed')
        receipt = self.executor.get_operation('review-op')
        self.assertEqual((receipt['state'], receipt['dispatch_status'], receipt['effect_status']),
                         ('failed', 'not_attempted', 'not_observed'))
        self.assertTrue(receipt['evidence']['admission_denied'])
        self.assertEqual(receipt['inputs'], {})
        self.assertFalse(self.effect.exists())

    def _dispatch_with_preclaim_barrier(self, before_claim):
        entered = threading.Event()
        release = threading.Event()
        execute = self.executor.execute_action

        def synchronized(*args, **kwargs):
            entered.set()
            if not release.wait(timeout=8):
                raise TimeoutError('Fixture failed to release dispatch barrier')
            return execute(*args, **kwargs)

        with patch.object(self.executor, 'execute_action', side_effect=synchronized):
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(self.execute)
                try:
                    self.assertTrue(entered.wait(timeout=8))
                    self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'running')
                    before_claim()
                finally:
                    release.set()
                return pending.result(timeout=15)['task']

    def _assert_refused_claim(self):
        receipt = self.executor.get_operation('review-op')
        self.assertEqual((receipt['dispatch_status'], receipt['effect_status']), ('not_attempted', 'not_observed'))
        self.assertTrue(receipt['evidence']['admission_denied'])
        self.assertEqual(receipt['inputs'], {})
        self.assertFalse(self.effect.exists())

    def test_durable_cancel_in_another_graph_blocks_claim_without_local_signal(self):
        self.approve()
        other = TaskGraphEngine(self.runtime.task_graph.db_path, action_executor=self.executor)
        self.addCleanup(other.close)

        def stop():
            self.assertTrue(other.cancel_task('review-task')['cancel_requested'])

        outcome = self._dispatch_with_preclaim_barrier(stop)
        self.assertEqual(outcome['state'], 'cancelled')
        self._assert_refused_claim()

    def test_foreground_fencing_revoked_after_lease_blocks_claim_even_when_idle(self):
        self.approve(delivery_mode='foreground')
        guard = self.runtime.focus_guard

        def revoke():
            guard.lease_manager.preempt_and_revoke_resource('host_input', guard.host_resource_key)
            self.assertFalse(guard.is_human_busy()[0])

        outcome = self._dispatch_with_preclaim_barrier(revoke)
        self.assertEqual(outcome['state'], 'failed')
        self._assert_refused_claim()

    def test_approval_expiration_after_lease_blocks_executor_claim(self):
        self.approve()
        runtime = self.runtime
        expires = runtime.task_graph.get_approval('review-op')['expires_at_ms']
        clock = runtime.event_hub.clock

        def expire():
            runtime.event_hub.clock = lambda: expires

        self.addCleanup(setattr, runtime.event_hub, 'clock', clock)
        self.assertEqual(self._dispatch_with_preclaim_barrier(expire)['state'], 'failed')
        self._assert_refused_claim()

    def test_reissued_grant_after_lease_does_not_authorize_executor_claim(self):
        self.approve()
        registry = self.runtime.registry

        def reissue():
            self.assertTrue(registry.revoke_permission('axx-builder', 'axx-builder.files'))
            registry.grant_permission(grant_id='axx-builder.files', agent_id='axx-builder',
                                      tool_id='axx.computer', resource_pattern=str(self.executor.workspace_root / '*'),
                                      operation_kinds=['files'])

        self.assertEqual(self._dispatch_with_preclaim_barrier(reissue)['state'], 'failed')
        self._assert_refused_claim()

    def test_expired_grant_after_lease_blocks_executor_claim(self):
        registry = self.runtime.registry
        clock = registry.clock
        expires = clock() + 60_000
        registry.grant_permission(grant_id='axx-builder.files', agent_id='axx-builder',
                                  tool_id='axx.computer', resource_pattern=str(self.executor.workspace_root / '*'),
                                  operation_kinds=['files'], expires_at_ms=expires)
        self.approve()
        self.addCleanup(setattr, registry, 'clock', clock)

        self.assertEqual(self._dispatch_with_preclaim_barrier(lambda: setattr(registry, 'clock', lambda: expires))['state'],
                         'failed')
        self._assert_refused_claim()

    def test_interruption_after_claim_retains_unknown_and_never_repeats_effect(self):
        self.approve()
        primitive = self.executor.invoke_primitive

        def lose_result(*args, **kwargs):
            with self.chats.db() as db:
                self.assertEqual(db.execute("SELECT state FROM operations WHERE operation_id='review-op'").fetchone()[0],
                                 'running')
            primitive(*args, **kwargs)
            self.assertTrue(self.effect.exists())
            raise OSError('isolated loss of result after artifact write')

        with patch.object(self.executor, 'invoke_primitive', side_effect=lose_result) as dispatch:
            self.assertEqual(self.execute()['task']['state'], 'unknown')
            self.assertEqual(self.read_operation()['receipt']['effect_status'], 'unknown')
            self.execute(status=403)
            self.assertEqual(self.reconcile()['requeued_safe'], [])
            self.assertEqual(dispatch.call_count, 1)
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_lost_dispatch_refusal_recovers_without_claiming_an_unknown_effect(self):
        self.approve()
        execute = self.executor.execute_action

        def disable_before_executor(*args, **kwargs):
            self.runtime.flags.set_flag('team_chat_v1', False, reason='isolated post-lease refusal')
            return execute(*args, **kwargs)

        with patch.object(self.executor, 'execute_action', side_effect=disable_before_executor):
            with patch.object(self.runtime.task_graph, '_record_dispatch_result',
                              side_effect=OSError('isolated interruption after dispatch refusal')):
                self.execute(status=500)
        self.assertFalse(self.effect.exists())
        operation = self.read_operation()
        self.assertEqual(operation['task_state'], 'running')
        self.assertEqual(operation['receipt']['dispatch_status'], 'not_attempted')

        self.close_runtime()
        self.open_runtime()
        self.assertEqual(self.reconcile()['reconciled_unknown'], [])
        self.assertEqual(self.read_operation()['task_state'], 'failed')
        self.assertEqual(self.read_operation()['receipt']['effect_status'], 'not_observed')
        self.assertFalse(self.effect.exists())

    def test_context_retired_while_queued_is_rechecked_at_admission(self):
        self.approve()
        waiting = threading.Event()
        original_wait = self.executor.wait_for_reads

        def observe_wait():
            waiting.set()
            original_wait()

        self.executor.wait_for_reads = observe_wait
        self.addCleanup(setattr, self.executor, 'wait_for_reads', original_wait)
        with self.executor.reads_done:
            self.executor.parallel_reads += 1
        with ThreadPoolExecutor(max_workers=1) as pool:
            queued = pool.submit(self.execute, status=400)
            try:
                self.assertTrue(waiting.wait(timeout=5))
                with self.chats.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    task_memory.begin_forget(db, 'review-chat', 'clear-queued-context', 0)
            finally:
                with self.executor.reads_done:
                    self.executor.parallel_reads -= 1
                    self.executor.reads_done.notify_all()
            queued.result(timeout=15)
        self.assert_unstarted()

    def test_expired_review_does_not_consume_an_attempt(self):
        card = self.approve()
        self.runtime.event_hub.clock = lambda: card['expires_at_ms']
        self.post('approvals/resolve', {'operation_id': 'review-op', 'approved': True}, status=403)
        self.execute(status=403)
        self.assert_unstarted()

    def test_existing_executor_receipt_does_not_belong_to_a_new_task(self):
        receipt = self.executor.execute_action('file_artifact_writer', {'path': 'other.txt', 'content': 'original'},
                                               operation_id='review-op')
        self.assertTrue(receipt['postconditions_passed'])
        self.approve()
        self.execute(status=403)
        self.assertFalse(self.effect.exists())
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['attempt'], 0)
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_resolving_a_completed_card_cannot_change_the_task_to_cancelled(self):
        self.approve()
        completed = self.execute()['task']
        self.post('approvals/resolve', {'operation_id': 'review-op', 'approved': False}, status=403)
        self.assertEqual(self.runtime.task_graph.get_task('review-task'), completed)

    def test_http_status_and_effect_receipt_share_an_operation_id(self):
        self.approve()
        completed = self.execute()['task']

        status, graph = self.client.request('GET', '/axx-api/agents/v1/runs/status?run_id=review-run')
        self.assertEqual(status, 200)
        self.assertEqual(graph['nodes'][0], completed)

        status, journal = self.client.request('GET', '/axx-api/actions/operations')
        self.assertEqual(status, 200)
        self.assertEqual(len(journal['operations']), 1)
        self.assertEqual(journal['operations'][0]['operation_id'], completed['operation_id'])
        self.assertEqual(journal['operations'][0]['state'], 'succeeded')
        self.assertTrue(journal['operations'][0]['postconditions_passed'])

    def test_discarded_response_can_be_read_back_after_the_runtime_restarts(self):
        self.approve()
        self.execute()  # Discard the execution response as a client that lost it would.
        self.close_runtime()
        self.open_runtime()

        operation = self.read_operation()
        self.assertEqual(operation['task_state'], 'completed')
        self.assertEqual(operation['attempt'], 1)
        self.assertTrue(operation['independently_verified'])
        self.assertEqual(operation['receipt'], {'state':'succeeded', 'dispatch_status':'delivered',
                                               'effect_status':'confirmed', 'postconditions_passed':True})
        self.assertNotIn(self.params['content'], str(operation))
        self.assertNotIn(str(self.effect), str(operation))
        self.assertEqual(self.read_operation(), operation)
        self.execute(status=403)
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_readback_rejects_mismatched_ids_and_retired_context(self):
        self.approve()
        self.execute()
        for pair in ({'run_id':'other-run'}, {'task_id':'other-task'}, {'operation_id':'other-operation'}):
            with self.subTest(pair=pair):
                self.read_operation(status=403, **pair)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.begin_forget(db, 'review-chat', 'retire-readback', 0)
        self.read_operation(status=400)
        status_code, status_payload = self.client.request('GET', '/axx-api/agents/v1/runs/status?run_id=review-run')
        self.assertEqual(status_code, 400, status_payload)
        self.assertNotIn(self.params['content'], str(status_payload))

    def commit_interrupted_execution(self, task_id='review-task', operation_id='review-op', *, bind=True):
        graph = self.runtime.task_graph
        node = graph.lease_and_start_task(task_id, lease_id='interrupted-lease', operation_id=operation_id,
                                          _executor_managed=True, _executor_delivery_mode='background')
        binding = {'_task_owner': graph._operation_owner(node)} if bind else {}
        return self.executor.execute_action('file_artifact_writer', self.params, operation_id=operation_id,
                                            delivery_mode='background', **binding)

    def test_recovery_requires_independent_verification_of_the_bound_effect(self):
        self.assertTrue(self.commit_interrupted_execution()['postconditions_passed'])
        self.reconcile(status=403, conversation_id='other-chat')
        self.assertEqual(self.read_operation()['task_state'], 'running')
        self.assertFalse(self.read_operation()['independently_verified'])
        self.close_runtime()
        self.open_runtime()
        summary = self.reconcile()
        self.assertEqual(summary['verifying_from_journal'], ['review-task'])
        self.assertEqual(summary['verified_after_recovery'], ['review-task'])
        operation = self.read_operation()
        self.assertTrue(operation['independently_verified'])
        self.assertEqual(operation['attempt'], 1)
        self.assertEqual(self.reconcile()['verified_after_recovery'], [])
        self.assertEqual(len(self.executor.list_operations()), 1)

    def start_uncertain_dispatch(self):
        self.runtime.task_graph.lease_and_start_task(
            'review-task', lease_id='interrupted-lease', operation_id='review-op',
            _executor_managed=True, _executor_delivery_mode='background',
        )

    def assert_durable_unknown_events(self):
        status, payload = self.client.request('GET', '/axx-api/agents/v1/events/sse?conversation_id=review-chat')
        self.assertEqual(status, 200, payload)
        events = payload['events']
        self.assertEqual([event['type'] for event in events], ['run.started', 'run.unknown', 'approval.requested'])
        self.assertEqual([event['seq'] for event in events], [1, 2, 3])
        self.assertEqual(events[1]['payload'], {'unknown_tasks': ['review-task'], 'auto_retry_blocked': True})
        self.assertEqual(events[2]['payload'], {'unknown_tasks': ['review-task'], 'reason': 'reconcile_unknown_side_effect'})
        self.assertEqual([event['operation_id'] for event in events[1:]], ['review-op', 'review-op'])
        self.assertEqual([event['task_id'] for event in events[1:]], ['review-task', 'review-task'])
        self.assertNotIn(self.params['content'], str(events))
        self.assertFalse(self.effect.exists())
        self.assertIsNone(self.executor.get_operation('review-op'))

    def test_unknown_recovery_events_replay_after_publication_is_interrupted(self):
        self.start_uncertain_dispatch()
        insert_event = self.runtime.event_hub._insert_event_in_tx

        def fail_second_event(db, **event):
            if event['event_type'] == 'approval.requested':
                raise OSError('isolated publication interruption')
            return insert_event(db, **event)

        with patch.object(self.runtime.event_hub, '_insert_event_in_tx', side_effect=fail_second_event):
            self.reconcile(status=500)
        self.assertEqual(self.read_operation()['task_state'], 'unknown')
        self.close_runtime()
        self.open_runtime()
        self.assertEqual(self.reconcile()['reconciled_unknown'], [])
        self.assert_durable_unknown_events()
        self.assert_durable_unknown_events()

    def test_startup_recovery_records_events_with_the_original_run_context(self):
        self.start_uncertain_dispatch()
        self.close_runtime()
        self.open_runtime()
        learning = ActionLearning(self.services[4], adapter=None)
        self.addCleanup(learning.close)
        self.assertEqual(self.read_operation()['task_state'], 'unknown')
        self.assertEqual(self.reconcile()['reconciled_unknown'], [])
        self.assert_durable_unknown_events()

    def test_outbox_revocation_does_not_publish_stale_events_or_block_a_new_run(self):
        self.start_uncertain_dispatch()
        with patch.object(self.runtime.event_hub, 'flush_outbox', return_value=[]):
            self.assertEqual(self.reconcile()['reconciled_unknown'], ['review-task'])
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            forgotten = task_memory.begin_forget(db, 'review-chat', 'retire-recovery-events', 0)
            task_memory.finish_forget(db, forgotten, {})

        self.post('runs/start', {
            'run_id': 'review-run-after-forget', 'conversation_id': 'review-chat', 'lead_agent_id': 'axx-lead',
            'nodes': [{'task_id': 'review-task-after-forget', 'agent_id': 'axx-builder'}],
        })
        status, payload = self.client.request('GET', '/axx-api/agents/v1/events/sse?conversation_id=review-chat')
        self.assertEqual(status, 200, payload)
        self.assertEqual([(event['run_id'], event['type']) for event in payload['events']],
                         [('review-run-after-forget', 'run.started')])
        self.read_operation(status=400)
        self.assertFalse(self.effect.exists())

    def test_outbox_does_not_hide_corruption_or_database_errors_as_revocation(self):
        self.start_uncertain_dispatch()
        with patch.object(self.runtime.event_hub, 'flush_outbox', return_value=[]):
            self.reconcile()

        errors = (json.JSONDecodeError('corrupt context metadata', '', 0), sqlite3.DatabaseError('isolated DB failure'))
        for error in errors:
            with self.subTest(error=type(error)), patch.object(runtime_context, 'validate', side_effect=error):
                with self.assertRaises(type(error)):
                    self.runtime.event_hub.replay_sse('review-chat')
        self.assert_durable_unknown_events()

    def test_changed_file_is_not_verified_from_old_postconditions(self):
        self.assertTrue(self.commit_interrupted_execution()['postconditions_passed'])
        self.effect.write_text('changed after effect', encoding='utf-8')
        self.assertEqual(self.reconcile()['verified_after_recovery'], [])
        operation = self.read_operation()
        self.assertEqual(operation['receipt']['effect_status'], 'confirmed')
        self.assertEqual(operation['task_state'], 'verifying')
        self.assertFalse(operation['independently_verified'])
        self.assertEqual(self.effect.read_text(encoding='utf-8'), 'changed after effect')

    def test_context_retired_during_recovery_verification_cannot_complete(self):
        self.assertTrue(self.commit_interrupted_execution()['postconditions_passed'])
        verifier = self.runtime.verifier.verify_task

        def verify_then_retire(*args, **kwargs):
            verdict = verifier(*args, **kwargs)
            self.assertTrue(verdict['verified'], verdict)
            with self.chats.db() as db:
                db.execute('BEGIN IMMEDIATE')
                task_memory.begin_forget(db, 'review-chat', 'retire-verification', 0)
            return verdict

        with patch.object(self.runtime.verifier, 'verify_task', side_effect=verify_then_retire):
            self.reconcile(status=400)
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'verifying')
        self.read_operation(status=400)

    def test_legacy_managed_dispatch_cannot_adopt_an_unowned_receipt_at_restart(self):
        graph = self.runtime.task_graph
        graph.lease_and_start_task('review-task', lease_id='legacy-lease', operation_id='review-op',
                                   _executor_managed=True)
        receipt = self.executor.execute_action('file_artifact_writer', self.params,
                                               operation_id='review-op', delivery_mode='background')
        self.assertTrue(receipt['postconditions_passed'])
        self.close_runtime()
        self.open_runtime()
        self.reconcile()
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'unknown')
        self.read_operation(status=403)
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_context_retired_during_failed_verification_cannot_expose_task(self):
        self.approve()

        def fail_after_retirement(*args, **kwargs):
            with self.chats.db() as db:
                db.execute('BEGIN IMMEDIATE')
                task_memory.begin_forget(db, 'review-chat', 'retire-failed-verification', 0)
            return {'verified': False, 'reason': 'Independent check did not pass'}

        with patch.object(self.runtime.verifier, 'verify_task', side_effect=fail_after_retirement):
            response = self.execute(status=400)
        self.assertNotIn('task', response)
        self.assertNotIn(self.params['content'], str(response))

    def test_context_retired_during_execute_verification_cannot_complete(self):
        self.approve()
        verifier = self.runtime.verifier.verify_task

        def verify_then_retire(*args, **kwargs):
            verdict = verifier(*args, **kwargs)
            self.assertTrue(verdict['verified'], verdict)
            with self.chats.db() as db:
                db.execute('BEGIN IMMEDIATE')
                task_memory.begin_forget(db, 'review-chat', 'retire-exec-verify', 0)
            return verdict

        with patch.object(self.runtime.verifier, 'verify_task', side_effect=verify_then_retire):
            response = self.execute(status=400)
        self.assertNotIn('task', response)
        self.assertNotIn(self.params['content'], str(response))
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'verifying')
        self.read_operation(status=400)

    def test_legacy_managed_verifying_task_cannot_adopt_unowned_receipt(self):
        graph = self.runtime.task_graph
        graph.lease_and_start_task('review-task', lease_id='legacy-verifying-lease', operation_id='review-op',
                                   _executor_managed=True)
        receipt = self.executor.execute_action('file_artifact_writer', self.params,
                                               operation_id='review-op', delivery_mode='background')
        self.assertTrue(receipt['postconditions_passed'])
        node = graph.submit_for_verification('review-task', result={'ok': True}, evidence={'source': 'legacy'})
        verdict = self.runtime.verifier.verify_task(node, verifier_agent_id='axx-verifier')
        self.assertFalse(verdict['verified'])
        self.assertEqual(verdict['status'], 'missing_executor_receipt')
        self.reconcile()
        self.assertEqual(graph.get_task('review-task')['state'], 'unknown')

    def test_unowned_command_cannot_replay_a_task_owned_receipt(self):
        self.assertTrue(self.commit_interrupted_execution()['postconditions_passed'])
        with self.assertRaisesRegex(ActionExecutionError, 'belongs to another task'):
            self.executor.execute_action('file_artifact_writer', self.params,
                                         operation_id='review-op', delivery_mode='background')
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_other_receipt_does_not_prove_a_task_even_if_described_as_pure(self):
        self.post('runs/start', {'run_id': 'pure-run', 'conversation_id': 'review-chat', 'lead_agent_id': 'axx-lead',
                                 'nodes': [{'task_id': 'pure-task', 'agent_id': 'axx-builder',
                                            'is_pure': True, 'max_attempts': 2,
                                            'action_spec': {'tool_name': 'file_artifact_writer', 'inputs': self.params}}]})
        self.assertTrue(self.commit_interrupted_execution('pure-task', 'foreign-op', bind=False)['postconditions_passed'])
        summary = self.reconcile(run_id='pure-run')
        self.assertEqual(summary['reconciled_unknown'], ['pure-task'])
        self.assertEqual(summary['requeued_safe'], [])
        operation = self.read_operation(run_id='pure-run', task_id='pure-task', operation_id='foreign-op')
        self.assertIsNone(operation['receipt'])
        self.assertEqual(operation['task_state'], 'unknown')
        self.assertFalse(operation['independently_verified'])
        self.post('approvals/request', {'conversation_id': 'review-chat', 'run_id': 'pure-run', 'task_id': 'pure-task',
                                        'agent_id': 'axx-builder', 'operation_id': 'fresh-pure-op',
                                        'tool_name': 'file_artifact_writer', 'parameters': self.params})
        self.post('approvals/resolve', {'operation_id': 'fresh-pure-op', 'approved': True})
        self.execute(status=400, task_id='pure-task', operation_id='fresh-pure-op')
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_concurrent_requests_create_one_operation_and_one_attempt(self):
        self.approve()
        ready = threading.Barrier(2)

        def dispatch():
            ready.wait(timeout=5)
            return self.client.request('POST', '/axx-api/agents/v1/runs/execute-task',
                                       {'task_id': 'review-task', 'operation_id': 'review-op'})[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(dispatch), pool.submit(dispatch)
            self.assertEqual(sorted((first.result(timeout=15), second.result(timeout=15))), [200, 403])
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['attempt'], 1)
        self.assertEqual(len(self.executor.list_operations()), 1)
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])

    def test_cancel_before_lease_keeps_attempt_zero(self):
        self.approve()
        node = self.post('runs/cancel', {'task_id': 'review-task'})['task']
        self.assertEqual((node['state'], node['attempt']), ('cancelled', 0))
        self.execute(status=400)
        self.assertIsNone(self.executor.get_operation('review-op'))
        self.assertFalse(self.effect.exists())

    def test_http_cancel_cannot_read_a_completed_task_from_a_retired_context(self):
        self.approve()
        self.assertEqual(self.execute()['task']['state'], 'completed')
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.begin_forget(db, 'review-chat', 'retire-completed-cancel', 0)

        response = self.post('runs/cancel', {'task_id': 'review-task'}, status=400)
        self.assertNotIn('task', response)
        self.assertNotIn(self.params['content'], str(response))
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'completed')
        self.assertTrue(self.effect.exists())

    def test_retired_active_task_remains_cancellable_by_the_internal_owner(self):
        self.approve()
        ready = threading.Event()
        resume = threading.Event()
        actual_execute = self.executor.execute_action

        def wait_before_effect(*args, **kwargs):
            ready.set()
            if not resume.wait(10):
                raise TimeoutError('Cancellation test did not release the executor')
            return actual_execute(*args, **kwargs)

        with patch.object(self.executor, 'execute_action', side_effect=wait_before_effect):
            with ThreadPoolExecutor(max_workers=1) as pool:
                dispatch = pool.submit(self.execute, status=400)
                try:
                    self.assertTrue(ready.wait(5))
                    with self.chats.db() as db:
                        db.execute('BEGIN IMMEDIATE')
                        task_memory.begin_forget(db, 'review-chat', 'retire-active-cancel', 0)

                    response = self.post('runs/cancel', {'task_id': 'review-task'}, status=400)
                    self.assertNotIn('task', response)
                    self.assertNotIn(self.params['content'], str(response))
                    self.assertFalse(self.runtime.task_graph.get_task('review-task')['cancel_requested'])
                    cancelled = self.runtime.task_graph.cancel_task('review-task', reason='Stop retired local work')
                    self.assertTrue(cancelled['cancel_requested'])
                finally:
                    resume.set()
                self.assertNotIn('task', dispatch.result(timeout=10))
        self.assertEqual(self.runtime.task_graph.get_task('review-task')['state'], 'cancelled')
        self.assertEqual(self.executor.get_operation('review-op')['dispatch_status'], 'not_attempted')
        self.assertFalse(self.effect.exists())

    def _cancel_at_executor_boundary(self, *, after_effect):
        self.approve()
        at_boundary = threading.Event()
        allow_return = threading.Event()
        actual_execute = self.executor.execute_action

        def wait_at_boundary(*args, **kwargs):
            receipt = actual_execute(*args, **kwargs) if after_effect else None
            at_boundary.set()
            if not allow_return.wait(timeout=10):
                raise TimeoutError('Cancellation test did not release the executor')
            return receipt if after_effect else actual_execute(*args, **kwargs)

        self.executor.execute_action = wait_at_boundary
        self.addCleanup(setattr, self.executor, 'execute_action', actual_execute)
        with ThreadPoolExecutor(max_workers=2) as pool:
            dispatch = pool.submit(self.execute)
            try:
                self.assertTrue(at_boundary.wait(timeout=5))
                readback = self.read_operation()
                self.assertEqual(readback['task_state'], 'running')
                if after_effect:
                    self.assertEqual(readback['receipt']['effect_status'], 'confirmed')
                else:
                    self.assertIsNone(readback['receipt'])
                cancel = pool.submit(self.post, 'runs/cancel', {'task_id': 'review-task'})
                pending = cancel.result(timeout=5)['task']
                self.assertEqual(pending['state'], 'running')
                self.assertTrue(pending['cancel_requested'])
                repeated = self.post('runs/cancel', {'task_id': 'review-task'})['task']
                self.assertEqual(repeated, pending)
            finally:
                allow_return.set()
            outcome = dispatch.result(timeout=10)['task']
        return outcome, self.executor.get_operation('review-op')

    def test_cancel_after_lease_before_executor_dispatch_prevents_the_real_write(self):
        outcome, receipt = self._cancel_at_executor_boundary(after_effect=False)
        self.assertEqual((outcome['state'], outcome['attempt']), ('cancelled', 1))
        self.assertEqual(receipt['dispatch_status'], 'not_attempted')
        self.assertFalse(self.effect.exists())

    def test_cancel_after_verified_write_preserves_the_real_effect_and_receipt(self):
        outcome, receipt = self._cancel_at_executor_boundary(after_effect=True)
        self.assertEqual((outcome['state'], outcome['attempt']), ('cancelled_with_effects', 1))
        self.assertEqual(receipt['effect_status'], 'confirmed')
        self.assertEqual(outcome['evidence']['executor_receipt']['operation_id'], receipt['operation_id'])
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])
        self.execute(status=403)
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_cancel_during_independent_verification_keeps_the_observed_effect(self):
        self._cancel_during_verification('axx-verifier')

    def test_cancel_and_negative_verdict_returns_cancelled_with_effects(self):
        self._cancel_during_verification('axx-builder')

    def _cancel_during_verification(self, verifier_agent_id):
        self.approve()
        actual_verify = self.runtime.verifier.verify_task

        def cancel_before_verification(*args, **kwargs):
            cancelled = self.post('runs/cancel', {'task_id': 'review-task'})['task']
            self.assertEqual(cancelled['state'], 'cancelled_with_effects')
            return actual_verify(*args, **kwargs)

        self.runtime.verifier.verify_task = cancel_before_verification
        self.addCleanup(setattr, self.runtime.verifier, 'verify_task', actual_verify)
        outcome = self.execute(verifier_agent_id=verifier_agent_id)['task']
        self.assertEqual(outcome['state'], 'cancelled_with_effects')
        self.assertTrue(self.executor.get_operation('review-op')['postconditions_passed'])

    def test_recovery_of_pending_cancel_without_receipt_blocks_redispatch(self):
        self.approve()
        graph = self.runtime.task_graph
        graph.lease_and_start_task('review-task', lease_id='prior-dispatch', operation_id='review-op',
                                   _executor_managed=True)
        self.assertTrue(self.post('runs/cancel', {'task_id': 'review-task'})['task']['cancel_requested'])
        reopened = TaskGraphEngine(graph.db_path, action_executor=self.executor)
        self.addCleanup(reopened.close)
        summary = reopened.reconcile_after_crash('review-run')
        self.assertEqual(summary['reconciled_unknown'], ['review-task'])
        self.assertEqual(summary['requeued_safe'], [])
        self.assertEqual(reopened.get_task('review-task')['state'], 'unknown')
        self.assertFalse(self.effect.exists())

    def test_recovery_preserves_confirmed_effect_under_pending_cancel(self):
        self.approve()
        graph = self.runtime.task_graph
        receipt = self.commit_interrupted_execution()
        self.assertEqual(receipt['effect_status'], 'confirmed')
        self.assertTrue(self.post('runs/cancel', {'task_id': 'review-task'})['task']['cancel_requested'])
        reopened = TaskGraphEngine(graph.db_path, action_executor=self.executor)
        self.addCleanup(reopened.close)
        summary = reopened.reconcile_after_crash('review-run')
        self.assertEqual(summary['completed_from_journal'], [])
        self.assertEqual(summary['reconciled_unknown'], [])
        recovered = reopened.get_task('review-task')
        self.assertEqual(recovered['state'], 'cancelled_with_effects')
        self.assertEqual(recovered['evidence']['executor_receipt']['effect_status'], 'confirmed')
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])
        self.assertEqual(len(self.executor.list_operations()), 1)

    def test_process_exit_after_cancel_intent_reconciles_the_committed_receipt(self):
        graph = self.runtime.task_graph
        worker = '''
import os
from pathlib import Path
import sys
from backend.actions.executor import ActionExecutor
from backend.agents.task_graph import TaskGraphEngine

db_path, workspace = map(Path, sys.argv[1:])
executor = ActionExecutor(db_path=db_path, workspace_root=workspace)
graph = TaskGraphEngine(db_path, action_executor=executor)
node = graph.lease_and_start_task('review-task', lease_id='child-lease', operation_id='review-op',
                                  _executor_managed=True, _executor_delivery_mode='background')
receipt = executor.execute_action('file_artifact_writer', {'path': 'artifact.txt', 'content': 'approved text'},
                                  operation_id='review-op', _task_owner=graph._operation_owner(node))
assert receipt['postconditions_passed'] is True
assert graph.cancel_task('review-task')['cancel_requested'] is True
os._exit(19)
'''
        child = subprocess.run([sys.executable, '-c', worker, graph.db_path, str(self.executor.workspace_root)],
                               capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(child.returncode, 19, child.stderr)
        self.assertEqual(graph.get_task('review-task')['state'], 'running')
        self.post('runs/reconcile', {'run_id': 'review-run', 'conversation_id': 'review-chat',
                                     'lead_agent_id': 'axx-lead'})
        node = graph.get_task('review-task')
        self.assertEqual((node['state'], node['attempt']), ('cancelled_with_effects', 1))
        self.assertEqual(self.read_operation()['receipt']['effect_status'], 'confirmed')
        self.assertEqual(self.effect.read_text(encoding='utf-8'), self.params['content'])
        self.assertEqual(len(self.executor.list_operations()), 1)
