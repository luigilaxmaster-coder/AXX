"""OMNIS G1: exercise the existing EventHub with disk, processes and faults.

These are local source/fixture checks, not Windows or provider acceptance.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import contextlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from backend.agents.events import EventHub, RuntimeEventValidationError, validate_runtime_event


class OmnisEventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'events.db'
        self.hub = EventHub(self.path, clock=lambda: 1000)
        self.addCleanup(self.hub.close)

    def publish(self, hub=None, **overrides):
        args = dict(conversation_id='conversation', run_id='run', agent_id='agent',
                    event_type='task.progress', payload={'step': 1}, event_id='source-event')
        args.update(overrides)
        return (hub or self.hub).publish_event(**args)

    def test_duplicate_returns_original_receipt_after_restart_without_advancing_sequence(self):
        original = self.publish(payload={'step': 1, 'nested': {'b': 2, 'a': 1}})
        other = EventHub(self.path, clock=lambda: 2000)
        self.addCleanup(other.close)
        duplicate = self.publish(other, payload={'nested': {'a': 1, 'b': 2}, 'step': 1})
        self.assertEqual(duplicate, original)
        self.assertEqual(self.publish(event_id='next')['seq'], 2)
        self.assertEqual(len(other.replay_sse('conversation')['events']), 2)

    def test_conflicting_id_cannot_replace_content_or_change_scope(self):
        original = self.publish()
        for changed in ({'payload': {'step': 2}}, {'run_id': 'other'},
                        {'agent_id': 'other'}, {'event_type': 'run.completed'},
                        {'conversation_id': 'other'}, {'payload': {'step': True}}):
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(RuntimeEventValidationError, 'EVENT_ID_CONFLICT'):
                    self.publish(**changed)
        self.assertEqual(self.hub.replay_sse('conversation')['events'], [original])
        self.assertEqual(self.publish(event_id='next')['seq'], 2)

    def test_duplicate_receipt_is_redacted_and_independent_of_returned_object(self):
        args = {'payload': {'step': 1, 'password': 'fixture-password'}}
        event = self.publish(**args)
        event['payload']['step'] = 99
        duplicate = self.publish(**args)
        self.assertEqual(duplicate['payload'], {'step': 1, 'password': '[REDACTED_SECRET]'})
        with closing(sqlite3.connect(self.path)) as db, db:
            stored = db.execute('SELECT event_json FROM runtime_events').fetchone()[0]
        self.assertNotIn('fixture-password', stored)

    def test_failed_insert_rolls_back_counter_then_reopens_without_gap(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON runtime_events "
                       "BEGIN SELECT RAISE(ABORT, 'injected fault'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'injected fault'):
            self.publish()
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_event_counters').fetchone()[0], 0)
            db.execute('DROP TRIGGER fail_event')
        reopened = EventHub(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(self.publish(reopened)['seq'], 1)

    def test_process_crash_before_insert_recovers_transaction_without_gap(self):
        code = (
            'import os, sqlite3, sys\nfrom backend.agents.events import EventHub\n'
            'original=sqlite3.connect\n'
            'class CrashConnection(sqlite3.Connection):\n'
            ' def execute(self, sql, parameters=()):\n'
            '  if "INSERT INTO runtime_events" in sql: os._exit(23)\n'
            '  return super().execute(sql, parameters)\n'
            'sqlite3.connect=lambda *a, **k: original(*a, factory=CrashConnection, **k)\n'
            'hub=EventHub(sys.argv[1])\n'
            'hub.publish_event(conversation_id="conversation", run_id="run", agent_id="agent", '
            'event_type="task.progress", event_id="source-event", payload={"step":1})\n'
        )
        result = subprocess.run([sys.executable, '-c', code, str(self.path)],
                                cwd=Path(__file__).resolve().parents[2], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 23, result.stderr.decode(errors='replace'))
        self.assertEqual(self.hub.replay_sse('conversation')['events'], [])
        self.assertEqual(self.publish()['seq'], 1)

    def test_committed_event_survives_process_exit_before_ack_and_retry(self):
        code = (
            'import os, sys\nfrom backend.agents.events import EventHub\n'
            'hub=EventHub(sys.argv[1])\n'
            'hub.publish_event(conversation_id="conversation", run_id="run", agent_id="agent", '
            'event_type="task.progress", event_id="source-event", payload={"step":1})\n'
            'os._exit(24)\n'
        )
        result = subprocess.run([sys.executable, '-c', code, str(self.path)],
                                cwd=Path(__file__).resolve().parents[2], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 24, result.stderr.decode(errors='replace'))
        receipt = self.publish()
        self.assertEqual(receipt['seq'], 1)
        self.assertEqual(self.hub.replay_sse('conversation')['events'], [receipt])

    def test_multiple_hubs_serialize_duplicates_and_distinct_events(self):
        hubs = [EventHub(self.path) for _ in range(4)]
        for hub in hubs:
            self.addCleanup(hub.close)
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda hub: self.publish(hub), hubs))
        self.assertEqual([r['seq'] for r in receipts], [1] * 4)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: self.publish(hubs[i % 4], event_id=f'event-{i}'), range(40)))
        self.assertEqual([r['seq'] for r in self.hub.replay_sse('conversation')['events']], list(range(1, 42)))

    def test_independent_processes_publish_without_sequence_collisions(self):
        code = (
            'import sys\nfrom backend.agents.events import EventHub\n'
            'hub=EventHub(sys.argv[1])\n'
            'for i in range(20):\n'
            ' hub.publish_event(conversation_id="conversation", run_id="run", agent_id="agent", '
            'event_type="task.progress", event_id=f"worker-{sys.argv[2]}-{i}", payload={"step":i})\n'
            'hub.close()\n'
        )
        root = Path(__file__).resolve().parents[2]
        processes = []
        try:
            for worker in range(3):
                processes.append(subprocess.Popen([sys.executable, '-c', code, str(self.path), str(worker)],
                                                  cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
            for process in processes:
                stdout, stderr = process.communicate(timeout=30)
                self.assertEqual(process.returncode, 0, (stdout + stderr).decode(errors='replace'))
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.communicate()
        self.assertEqual([r['seq'] for r in self.hub.replay_sse('conversation')['events']], list(range(1, 61)))

    def test_invalid_payloads_do_not_create_events_or_advance_sequence(self):
        cycle = {}; cycle['self'] = cycle
        deep = {}
        for _ in range(40):
            deep = {'child': deep}
        for payload in ([], '', {'number': float('nan')}, {'number': float('inf')},
                        {'not_json': object()}, {1: 'non-string-key'}, cycle, deep,
                        {'large': 'x' * (256 * 1024 + 1)}):
            with self.subTest(kind=type(payload).__name__):
                with self.assertRaises(RuntimeEventValidationError):
                    self.publish(payload=payload)
        self.assertEqual(self.publish()['seq'], 1)

    def test_long_valid_conversation_id_has_valid_generated_event_id(self):
        event = self.publish(conversation_id='c' * 160, event_id=None)
        self.assertLessEqual(len(event['event_id']), 160)

    def test_source_id_cannot_block_subsequent_generated_ids(self):
        source = self.publish(event_id='evt-conversation-2')
        generated = self.publish(event_id=None)
        self.assertEqual(generated['seq'], 2)
        self.assertNotEqual(generated['event_id'], source['event_id'])
        self.assertEqual(len(self.hub.replay_sse('conversation')['events']), 2)

    def test_invalid_envelopes_and_timestamps_fail_validation(self):
        original = self.publish()
        for change in ({'type': []}, {'type': 'invented.event'}, {'seq': True},
                       {'timestamp': 'yesterday'}, {'timestamp': '2026-11-30'},
                       {'timestamp': '2026-11-30T10:00:00'}, {'unexpected': True}):
            with self.subTest(change=change):
                with self.assertRaises(RuntimeEventValidationError):
                    validate_runtime_event(dict(original, **change))
        for change in ({'event_id': ''}, {'conversation_id': ''}, {'run_id': '../escape'},
                       {'agent_id': None}, {'event_type': []}):
            with self.subTest(change=change):
                with self.assertRaises(RuntimeEventValidationError):
                    self.publish(**change)
        self.assertEqual(self.publish(event_id='next')['seq'], 2)

    def test_pruned_initial_cursor_and_future_cursor_require_snapshot(self):
        for i in range(5):
            self.publish(event_id=f'event-{i}')
        self.hub.prune_events_before('conversation', 4)
        for cursor in (None, 0, 1, 'event-0', 'unknown-id', 99):
            with self.subTest(cursor=cursor):
                replay = self.hub.replay_sse('conversation', last_event_id=cursor)
                self.assertTrue(replay['snapshot_required'])
                self.assertIn('reason', replay['snapshot'])
        replay = self.hub.replay_sse('conversation', last_event_id=3)
        self.assertFalse(replay['snapshot_required'])
        self.assertEqual([r['seq'] for r in replay['events']], [4, 5])

    def test_pruning_cannot_lower_watermark_or_invent_future_events(self):
        for i in range(3):
            self.publish(event_id=f'event-{i}')
        self.hub.prune_events_before('conversation', 3)
        for watermark in (2, 5, -1, True, '3'):
            with self.subTest(watermark=watermark):
                with self.assertRaises(RuntimeEventValidationError):
                    self.hub.prune_events_before('conversation', watermark)
        replay = self.hub.replay_sse('conversation', last_event_id=1)
        self.assertEqual(replay['snapshot']['min_retained_seq'], 3)

    def test_empty_and_fully_pruned_streams_do_not_claim_complete_history(self):
        self.assertFalse(self.hub.replay_sse('conversation')['snapshot_required'])
        self.assertTrue(self.hub.replay_sse('conversation', last_event_id=1)['snapshot_required'])
        self.publish()
        self.hub.prune_events_before('conversation', 2)
        self.assertTrue(self.hub.replay_sse('conversation')['snapshot_required'])
        self.assertEqual(self.publish(event_id='new')['seq'], 2)
        replay = self.hub.replay_sse('conversation', last_event_id=1)
        self.assertFalse(replay['snapshot_required'])
        self.assertEqual([r['seq'] for r in replay['events']], [2])

    def test_missing_row_is_reported_as_gap_instead_of_complete_history(self):
        for i in range(3):
            self.publish(event_id=f'event-{i}')
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM runtime_events WHERE seq=2')
        replay = self.hub.replay_sse('conversation')
        self.assertTrue(replay['snapshot_required'])
        self.assertEqual(replay['snapshot']['reason'], 'event_stream_gap')

    def test_replay_uses_one_snapshot_when_another_hub_prunes(self):
        for i in range(3):
            self.publish(event_id=f'event-{i}')
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
        writer = EventHub(self.path)
        self.addCleanup(writer.close)
        connect = self.hub._connect
        pruned = []

        @contextlib.contextmanager
        def interleave():
            with connect() as db:
                def trace(sql):
                    if 'SELECT * FROM runtime_events' in sql and not pruned:
                        writer.prune_events_before('conversation', 3)
                        pruned.append(True)
                db.set_trace_callback(trace)
                yield db

        with patch.object(self.hub, '_connect', interleave):
            replay = self.hub.replay_sse('conversation')
        self.assertEqual(pruned, [True])
        self.assertFalse(replay['snapshot_required'])
        self.assertEqual([r['seq'] for r in replay['events']], [1, 2, 3])
        self.assertTrue(self.hub.replay_sse('conversation')['snapshot_required'])


if __name__ == '__main__':
    unittest.main()
