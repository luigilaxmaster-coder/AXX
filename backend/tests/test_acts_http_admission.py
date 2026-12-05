"""Exercise the Acts approval and execution contract on a local HTTP instance."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest

from backend.memory import task_memory
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient, _start_bound_server, _stop_bound_server,
)


class ActsHttpAdmissionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        services = _start_bound_server(root / 'state.db', root)
        self.addCleanup(_stop_bound_server, *services)
        server, self.chats, _, self.executor, _, _ = services
        self.runtime = server.evolution_runtime
        self.runtime.flags.set_flag('team_chat_v1', True, reason='isolated Acts admission fixture')
        self.client = _HttpTestClient(server.server_port, server.host_token)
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
