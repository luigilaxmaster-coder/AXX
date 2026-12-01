"""Supervision of the real Connect journal with synthetic, scoped turn events."""
import json
import hashlib
from pathlib import Path
import tempfile
import threading
import time
import unittest

from backend.agents.events import EventHub
from backend.chat_store import ChatStore
from backend.connect.provider import CodexProvider
from backend.memory import task_memory


class OmnisOverseerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.now = time.time() * 1000
        self.path = root / 'state.db'
        self.chats = ChatStore(self.path, lambda: self.now)
        self.addCleanup(self.chats.close)
        self.a = self.chats.mutate('create', {})['id']
        self.b = self.chats.mutate('create', {})['id']
        self.provider = CodexProvider(None, self.path, root)
        self.addCleanup(self.provider.close)
        self.hub = EventHub(self.path, clock=lambda: int(self.now))
        self.addCleanup(self.hub.close)
        self.binding = self.hub.capture_context(self.a)

    def turn(self, key, provider='codex', owner=None, state='processing'):
        owner = owner or self.a
        captured = self.hub.capture_context(owner)
        run = {'request_id': key, 'conversation_id': owner, **captured, 'state': state,
               'external_target': {'provider': provider, 'session_id': 'selected-fixture-session',
                                   'cwd': 'PRIVATE_PROJECT_PATH'},
               'created_at': self.now / 1000, 'updated_at': self.now / 1000, 'last_event': 0,
               'response': 'PRIVATE_RESPONSE', 'inference_verified': True,
               '_cancel': threading.Event(), '_done': threading.Event()}
        safe = {k: v for k, v in run.items() if not k.startswith('_')}
        with self.provider.db:
            self.provider.db.execute('INSERT INTO connect_runs VALUES(?,?,?,?,?,?)',
                (key, 'fixture', owner, json.dumps(safe), self.now / 1000, self.now / 1000))
        self.provider._event(run, 'session/dispatched', {'provider': provider, 'private': 'PRIVATE_ARGUMENTS'})
        return run

    def snapshot(self, **kwargs):
        return self.hub.supervision_snapshot(self.a, event_context=self.binding, **kwargs)

    def test_three_provider_turns_are_scoped_metadata_without_global_session_access(self):
        for name in ('codex', 'claude', 'antigravity'):
            self.turn(name, name)
        self.turn('foreign-chat', owner=self.b)
        result = self.snapshot()
        self.assertEqual({r['provider'] for r in result['runs']}, {'codex', 'claude', 'antigravity'})
        self.assertEqual(len(result['runs']), 3)
        self.assertFalse(result['can_resume_automatically'])
        self.assertEqual(result['effects_dispatched'], 0)
        self.assertIsNone(self.provider.process)
        for secret in ('PRIVATE_RESPONSE', 'PRIVATE_PROJECT_PATH', 'PRIVATE_ARGUMENTS', 'selected-fixture-session'):
            self.assertNotIn(secret, json.dumps(result))
        for run in result['runs']:
            self.assertEqual(run['connection_coverage'], 'partial')
            self.assertEqual(run['progress_evidence']['journal'], 'connect_events')

    def test_completion_identity_is_distinct_from_verified_goal(self):
        run = self.turn('completed')
        run['state'] = 'completed'
        self.provider._event(run, 'turn/completed', {'reported': 'done'})
        result = self.snapshot()['runs'][0]
        self.assertEqual(result['health'], 'reported_complete')
        self.assertTrue(result['inference_identity_verified'])
        self.assertEqual(result['verification_status'], 'unverified')
        self.assertEqual(result['attention_reason'], 'goal_verification_pending')

    def test_ephemeral_act_inference_is_owned_by_original_chat_not_transport_thread(self):
        run = self.turn('act-handoff')
        run.update(purpose='act_inference', external_target=None,
            conversation_id='axx-act_inference-' + hashlib.sha256(b'act-handoff').hexdigest()[:32])
        self.provider._event(run, 'turn/started')
        result = self.snapshot()
        self.assertEqual(result['invalid_rows_skipped'], 0)
        self.assertEqual(result['runs'][0]['request_id'], 'act-handoff')
        self.assertEqual(result['runs'][0]['health'], 'running')
        self.assertEqual(self.hub.supervision_snapshot(self.b, event_context=self.hub.capture_context(self.b))['runs'], [])

    def test_malformed_ephemeral_transport_identity_cannot_bypass_original_context_validation(self):
        run = self.turn('wrong-handoff')
        run.update(purpose='act_inference', external_target=None, conversation_id='axx-act_inference-not-the-request-hash')
        self.provider._event(run, 'turn/started')
        result = self.snapshot()
        self.assertEqual(result['runs'], [])
        self.assertEqual(result['invalid_rows_skipped'], 1)

    def test_silence_recommends_inspection_never_abandonment_or_resubmission(self):
        self.turn('silent')
        self.now += 6 * 60 * 1000
        result = self.snapshot()['runs'][0]
        self.assertEqual(result['health'], 'running_silent')
        self.assertEqual(result['attention_reason'], 'inspect_progress_without_resubmission')
        self.assertFalse(result['can_resume_automatically'])

    def test_waiting_user_cancelled_and_unknown_are_distinct_even_after_long_silence(self):
        for state in ('awaiting_approval', 'cancelled', 'unknown'):
            self.turn(state, state=state)
        self.now += 3600000
        states = {r['request_id']: r for r in self.snapshot()['runs']}
        self.assertEqual(states['awaiting_approval']['health'], 'waiting_for_user')
        self.assertEqual(states['cancelled']['health'], 'cancelled')
        self.assertIsNone(states['cancelled']['attention_reason'])
        self.assertEqual(states['unknown']['attention_reason'], 'reconcile_original_operation')

    def test_barrier_excludes_revoked_owner_and_derived_foreign_turns(self):
        self.turn('private')
        ref = None
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.a, 'forget', 0)
        with self.assertRaises(ValueError):
            self.snapshot()
        result = self.chats.forget_task(self.a, ref)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.finish_forget(db, ref, result)
        self.binding = self.hub.capture_context(self.a)
        self.assertEqual(self.snapshot()['runs'], [])

    def test_event_window_and_pruning_are_explicit_and_cursors_do_not_repeat_work(self):
        run = self.turn('history')
        self.provider._event(run, 'item/agentMessage/delta', {'delta': 'PRIVATE_TEXT'})
        with self.provider.db:
            self.provider.db.execute('DELETE FROM connect_events WHERE request_id=? AND seq=1', ('history',))
        result = self.snapshot()['runs'][0]
        self.assertTrue(result['history_pruned'])
        self.assertEqual(result['history_window'], 'last_128_events')
        self.assertNotIn('PRIVATE_TEXT', json.dumps(result))
        self.assertEqual(result['progress_evidence']['seq'], 2)
        self.assertEqual(self.snapshot()['runs'][0]['progress_evidence'], result['progress_evidence'])

    def test_limits_and_missing_source_are_explicit(self):
        for index in range(3):
            self.turn('run-' + str(index))
        limited = self.snapshot(limit=1)
        self.assertEqual(len(limited['runs']), 1)
        self.assertTrue(limited['limit_reached'])
        for args in ({'limit': True}, {'limit': 101}, {'stall_after_ms': 1}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.snapshot(**args)
        with self.provider.db:
            self.provider.db.execute('DROP TABLE connect_events')
        partial = self.snapshot()
        self.assertIn('connect_events_unavailable', partial['partial_sources'])
        self.assertTrue(all(r['last_progress_at_ms'] is None for r in partial['runs']))

    def test_assembled_supervision_carries_secondary_source_revocation(self):
        run = self.turn('derived')
        secondary = self.hub.capture_context(self.b)
        run['memory_dependencies'].append(dict(secondary['memory_scope'], context_id=secondary['memory_context_id']))
        self.provider._event(run, 'item/agentMessage/delta', {'delta': 'fixture'})
        snapshot = self.snapshot()
        captured = {key: snapshot[key] for key in ('memory_scope', 'memory_context_id', 'memory_dependencies')}
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.begin_forget(db, self.b, 'forget-secondary', 0)
        with self.assertRaises(ValueError):
            self.hub.validate_context(self.a, captured)


if __name__ == '__main__':
    unittest.main()
