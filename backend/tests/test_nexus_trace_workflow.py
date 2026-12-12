"""Actual authenticated Nexus trace consumers and transactional event recovery."""
from contextlib import closing
import json
import sqlite3
import threading
import unittest
from unittest.mock import patch

from backend.tests import test_local_reminder_workflow as fixtures


class NexusTraceWorkflowTests(unittest.TestCase):
    # Reuse the authenticated private server fixture without inheriting its tests.
    setUp = fixtures.LocalReminderWorkflowTests.setUp
    tearDown = fixtures.LocalReminderWorkflowTests.tearDown
    _req = fixtures.LocalReminderWorkflowTests._req

    def plan(self):
        csv = self.executor.workspace_root / 'ledger.csv'
        csv.parent.mkdir(parents=True, exist_ok=True)
        csv.write_text('item,amount,currency\nHosting,12,USD\n', encoding='utf-8')
        code, plan = self._req('POST', '/axx-api/agents/v1/nexus/plan', {
            'instruction': 'Concilia gastos', 'conversation_id': self.cid, 'trace_id': 'trace-local-proof',
            'hints': {'required_families': ['data.reconcile']},
            'context_refs': {'data.reconcile': {'csv_path': str(csv), 'expected_total': 12, 'currency': 'USD'}}})
        self.assertEqual(code, 200, plan)
        return plan

    def events(self):
        code, replay = self._req('GET', '/axx-api/agents/v1/events/sse?conversation_id=' + self.cid)
        self.assertEqual(code, 200, replay)
        return [e for e in replay['events'] if e['type'] == 'nexus.plan.completed']

    def test_authenticated_completion_replay_diagnostics_and_schema(self):
        plan = self.plan()
        for _ in range(2):
            code, result = self._req('POST', '/axx-api/agents/v1/nexus/execute', {'plan_id': plan['plan_id'], 'confirm_sensitive': True})
            self.assertEqual(code, 200, result)
            self.assertEqual(result['status'], 'completed', result)
            self.assertEqual(result['trace_id'], 'trace-local-proof')
        events = self.events()
        self.assertEqual(len(events), 1, events)
        event = events[0]
        self.assertEqual(event['run_id'], plan['plan_id'])
        self.assertEqual(event['correlation_id'], 'trace-local-proof')
        self.assertEqual(event['payload']['trace_id'], 'trace-local-proof')
        self.assertEqual(event['payload']['steps_count'], len(plan['steps']))
        import jsonschema
        from pathlib import Path
        schema = json.loads(Path('docs/evolution-3/schemas/runtime-event.schema.json').read_text(encoding='utf-8'))
        jsonschema.validate(event, schema)
        code, diagnostics = self._req('GET', '/axx-api/agents/v1/nexus/diagnostics')
        self.assertEqual(code, 200, diagnostics)
        self.assertGreater(diagnostics['process']['pid'], 0)
        self.assertGreater(diagnostics['process']['threads'], 0)
        self.assertGreater(diagnostics['process']['rss_mb'], 0)

    def test_publication_failure_recovers_from_existing_event_stream(self):
        plan = self.plan()
        with patch.object(self.rt.event_hub, 'flush_outbox', side_effect=RuntimeError('interrupted publication')):
            with self.assertLogs('backend.agents.nexus_runtime', level='WARNING') as logs:
                result = self.rt.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(result['status'], 'completed')
        self.assertIn('trace-local-proof', '\n'.join(logs.output))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_event_outbox WHERE published_seq IS NULL').fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT status FROM nexus_cognitive_plans WHERE plan_id=?", (plan['plan_id'],)).fetchone()[0], 'completed')
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(len(self.events()), 1)

    def test_enqueue_failure_rolls_back_completion(self):
        plan = self.plan()
        with patch.object(self.rt.event_hub, 'enqueue_outbox', side_effect=RuntimeError('outbox write failed')):
            with self.assertRaisesRegex(RuntimeError, 'outbox write failed'):
                self.rt.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_event_outbox').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM nexus_cognitive_plans WHERE plan_id=?", (plan['plan_id'],)).fetchone()[0], 'failed')
        self.assertEqual(self.events(), [])

    def test_invalid_trace_rejected_before_plan_claim_or_command(self):
        plan = self.plan()
        with patch.object(self.rt.nexus, '_dispatch_family_step', side_effect=AssertionError('must not dispatch')):
            with self.assertRaises(ValueError):
                self.rt.nexus.execute(plan_id=plan['plan_id'], trace_id='invalid trace\npassword=value')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_event_outbox').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM nexus_cognitive_plans WHERE plan_id=?", (plan['plan_id'],)).fetchone()[0], 'planned')

    def test_revocation_at_completion_barrier_never_publishes_completion(self):
        plan = self.plan()
        arrived, resume = threading.Event(), threading.Event()
        result, errors = [], []
        original = self.rt.nexus._complete_plan

        def pause(*args, **kwargs):
            arrived.set()
            if not resume.wait(5):
                raise AssertionError('completion barrier not released')
            return original(*args, **kwargs)

        def run():
            try:
                result.append(self.rt.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True))
            except Exception as exc:
                errors.append(exc)

        with patch.object(self.rt.nexus, '_complete_plan', side_effect=pause):
            worker = threading.Thread(target=run)
            worker.start()
            try:
                self.assertTrue(arrived.wait(5))
                self.rt.nexus.revoke_plan(plan['plan_id'])
            finally:
                resume.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(result[0]['status'], 'revoked')
        self.assertEqual(self.events(), [])


if __name__ == '__main__':
    unittest.main()
