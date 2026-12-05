"""G1 scoped journal/projection tests with real ChatStore, SQLite and crashes."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch

from backend.agents.events import EventHub
from backend.chat_store import ChatStore, TTL
from backend.memory import task_memory


class OmnisContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'state.db'
        self.now = time.time() * 1000
        self.chats = ChatStore(self.path, clock=lambda: self.now)
        self.addCleanup(self.chats.close)
        self.hub = EventHub(self.path, clock=lambda: int(self.now))
        self.addCleanup(self.hub.close)
        self.a = self.chats.mutate('create', {})['id']
        self.b = self.chats.mutate('create', {})['id']
        self.binding = self.hub.capture_context(self.a)

    def publish(self, *, owner=None, binding=None, **changes):
        args = {'conversation_id': owner or self.a, 'run_id': 'run', 'agent_id': 'agent',
                'event_type': 'task.progress', 'payload': {'step': 1}, 'event_id': 'event-1',
                'event_context': binding or self.binding, 'context_source': 'act'}
        args.update(changes)
        return self.hub.publish_event(**args)

    def begin_forget(self, task=None):
        task = task or self.a
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            return task_memory.begin_forget(db, task, 'forget-' + task, task_memory.state(db, task)['generation'])

    def forget(self, task=None):
        task = task or self.a
        ref = self.begin_forget(task)
        result = self.chats.forget_task(task, ref)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.finish_forget(db, ref, result)
        return result

    def test_projection_is_scoped_metadata_and_reported_completion_is_unverified(self):
        self.publish(event_type='run.started')
        self.publish(event_id='done', event_type='run.completed', payload={'response': 'PRIVATE_REPORT'})
        other = self.hub.capture_context(self.b)
        self.publish(owner=self.b, binding=other, event_id='other', payload={'response': 'KEEP_B'})
        snapshot = self.hub.context_snapshot(self.a, event_context=self.binding)
        self.assertEqual(len(snapshot['runs']), 1)
        self.assertEqual(snapshot['runs'][0]['reported_state'], 'reported_complete')
        self.assertEqual(snapshot['runs'][0]['verification_status'], 'unverified')
        self.assertEqual(snapshot['coverage'], 'partial')
        self.assertFalse(snapshot['contains_frames'])
        self.assertFalse(snapshot['grants_permissions'])
        self.assertNotIn('PRIVATE_REPORT', json.dumps(snapshot))
        self.assertNotIn('KEEP_B', json.dumps(snapshot))

    def test_duplicate_is_one_event_and_one_projection_update(self):
        event = self.publish()
        self.assertEqual(event, self.publish())
        with self.chats.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_events').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT last_seq FROM runtime_context_runs').fetchone()[0], 1)

    def test_barrier_rejects_late_publish_replay_export_and_snapshot_before_cleanup(self):
        self.publish(payload={'response': 'PRIVATE_A'})
        self.begin_forget()
        with self.assertRaises(ValueError):
            self.publish(event_id='late', payload={'response': 'LATE_PRIVATE_A'})
        with self.assertRaises(ValueError):
            self.hub.context_snapshot(self.a, event_context=self.binding)
        self.assertEqual(self.hub.replay_sse(self.a)['events'], [])
        self.assertEqual(self.hub.export_flight_recorder(self.a)['events'], [])

    def test_forget_removes_content_and_projection_preserves_other_chat_and_counters(self):
        self.publish(payload={'response': 'PRIVATE_A'})
        other = self.hub.capture_context(self.b)
        keep = self.publish(owner=self.b, binding=other, event_id='keep', payload={'response': 'KEEP_B'})
        result = self.forget()
        self.assertEqual(result['counts']['events_retired'], 1)
        self.assertEqual(result['counts']['projections_removed'], 1)
        with self.chats.db() as db:
            row = db.execute("SELECT event_json,invalidated FROM runtime_events WHERE event_id='event-1'").fetchone()
            self.assertEqual(json.loads(row[0])['payload'], {})
            self.assertEqual(row[1], 1)
            self.assertNotIn('PRIVATE_A', row[0])
            self.assertEqual(db.execute('SELECT last_seq FROM runtime_event_counters WHERE conversation_id=?', (self.a,)).fetchone()[0], 1)
        self.assertEqual(self.hub.replay_sse(self.b)['events'], [keep])
        fresh = self.hub.capture_context(self.a)
        self.assertEqual(fresh['memory_scope']['generation'], 1)
        self.assertEqual(self.publish(binding=fresh, run_id='new-run', event_id='fresh')['seq'], 2)
        with self.assertRaises(ValueError):
            self.publish(binding=fresh, event_id='event-1')

    def test_forgetting_a_dependency_invalidates_derived_snapshot_and_payload(self):
        other = self.hub.capture_context(self.b)
        derived = copy.deepcopy(other)
        derived['memory_dependencies'].append(dict(self.binding['memory_scope'],
                                                   context_id=self.binding['memory_context_id']))
        self.publish(owner=self.b, binding=derived, event_id='derived', payload={'response': 'DERIVED_A'})
        snapshot = self.hub.context_snapshot(self.b, event_context=other)
        self.assertEqual(len(snapshot['runs']), 1)
        self.forget()
        with self.assertRaises(ValueError):
            self.hub.validate_context(self.b, derived)
        self.assertEqual(self.hub.context_snapshot(self.b, event_context=other)['runs'], [])
        self.assertEqual(self.hub.export_flight_recorder(self.b)['events'], [])
        with self.chats.db() as db:
            self.assertNotIn('DERIVED_A', db.execute("SELECT event_json FROM runtime_events WHERE event_id='derived'").fetchone()[0])

    def test_context_rotation_invalidates_same_generation_and_original_alias(self):
        self.publish()
        old_alias = self.binding['memory_context_id']
        alias_binding = self.hub.capture_context(old_alias)
        self.assertEqual(alias_binding['memory_scope'], self.binding['memory_scope'])
        group = self.chats.mutate('group', {'title': 'group'})['id']
        self.chats.mutate('update', {'id': self.a, 'group_id': group})
        self.assertEqual(self.hub.capture_context(self.a)['memory_scope']['generation'], 0)
        with self.assertRaises(ValueError):
            self.publish(event_id='late')
        with self.assertRaises(ValueError):
            self.hub.capture_context(old_alias)
        self.assertEqual(self.hub.replay_sse(self.a)['events'], [])
        fresh = self.hub.capture_context(self.a)
        self.publish(binding=fresh, run_id='new-run', event_id='fresh')
        with self.assertRaisesRegex(ValueError, 'CONTEXT_RUN_CONFLICT'):
            self.publish(binding=fresh, event_id='same-run')

    def test_deleted_owner_and_expired_owner_cannot_reappear_via_alias(self):
        alias = self.binding['memory_context_id']
        self.publish()
        self.chats.mutate('delete', {'id': self.a})
        for owner in (self.a, alias):
            with self.subTest(owner=owner), self.assertRaises(ValueError):
                self.hub.capture_context(owner)
        self.assertEqual(self.hub.replay_sse(self.a)['events'], [])
        other = self.hub.capture_context(self.b)
        self.publish(owner=self.b, binding=other, event_id='expire')
        self.now += TTL + 1
        self.chats.purge()
        with self.assertRaises(ValueError):
            self.hub.capture_context(self.b)
        self.assertEqual(self.hub.export_flight_recorder(self.b)['events'], [])

    def test_original_connect_alias_and_owner_share_scoped_snapshot(self):
        alias = self.binding['memory_context_id']
        self.publish(owner=alias, binding=self.hub.capture_context(alias))
        self.assertEqual(len(self.hub.context_snapshot(self.a, event_context=self.binding)['runs']), 1)
        with self.assertRaises(ValueError):
            self.publish(owner=self.b, binding=self.binding, event_id='wrong-owner')

    def test_projection_failure_rolls_back_journal_and_counter(self):
        with self.chats.db() as db:
            db.execute("CREATE TRIGGER fail_projection BEFORE INSERT ON runtime_context_runs "
                       "BEGIN SELECT RAISE(ABORT, 'projection fault'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'projection fault'):
            self.publish()
        with self.chats.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_events').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM runtime_event_counters').fetchone()[0], 0)
            db.execute('DROP TRIGGER fail_projection')
        self.assertEqual(self.publish()['seq'], 1)

    def test_process_crash_between_journal_and_projection_recovers_atomically(self):
        code = (
            'import json, os, sys\nfrom backend.agents.events import EventHub\n'
            'from backend.agents import context\n'
            'hub=EventHub(sys.argv[1])\n'
            'context.project=lambda *a, **k: os._exit(37)\n'
            'hub.publish_event(conversation_id=sys.argv[2],run_id="run",agent_id="agent",'
            'event_type="run.started",event_id="crash",event_context=json.loads(sys.argv[3]),context_source="act")\n'
        )
        result = subprocess.run([sys.executable, '-c', code, str(self.path), self.a, json.dumps(self.binding)],
                                cwd=Path(__file__).resolve().parents[2], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 37, result.stderr.decode(errors='replace'))
        self.assertEqual(self.hub.replay_sse(self.a)['events'], [])
        self.assertEqual(self.hub.context_snapshot(self.a, event_context=self.binding)['runs'], [])
        self.assertEqual(self.publish()['seq'], 1)

    def test_rebuild_is_idempotent_bounded_and_never_executes_effects(self):
        self.publish(event_type='run.started')
        self.publish(event_id='done', event_type='run.completed')
        before = self.hub.context_snapshot(self.a, event_context=self.binding)['runs']
        with self.assertRaisesRegex(ValueError, 'CONTEXT_RECOVERY_BUDGET'):
            self.hub.rebuild_context(self.a, event_context=self.binding, max_events=1)
        with self.chats.db() as db:
            db.execute('DELETE FROM runtime_context_runs')
        for _ in range(2):
            receipt = self.hub.rebuild_context(self.a, event_context=self.binding)
            self.assertEqual(receipt['replayed_events'], 2)
            self.assertEqual(receipt['effects_dispatched'], 0)
            self.assertEqual(self.hub.context_snapshot(self.a, event_context=self.binding)['runs'], before)

    def test_context_page_has_fixed_watermark_and_cannot_cross_scope(self):
        for i in range(5):
            self.publish(event_id=f'event-{i}')
        page = self.hub.context_events_page(self.a, event_context=self.binding, limit=2)
        self.assertEqual([e['seq'] for e in page['events']], [1, 2])
        self.publish(event_id='new-after-first-page')
        with self.assertRaises(ValueError):
            self.hub.context_events_page(self.b, event_context=self.hub.capture_context(self.b), cursor=page['next_cursor'])
        collected = list(page['events'])
        while page['next_cursor']:
            page = self.hub.context_events_page(self.a, event_context=self.binding, limit=2, cursor=page['next_cursor'])
            collected.extend(page['events'])
        self.assertEqual([e['seq'] for e in collected], [1, 2, 3, 4, 5])
        self.assertLessEqual(page['payload_bytes'], 512 * 1024)

    def test_page_limits_revoked_cursor_and_pruning(self):
        for i in range(3):
            self.publish(event_id=f'event-{i}')
        page = self.hub.context_events_page(self.a, event_context=self.binding, limit=1)
        for args in ({'limit': 0}, {'limit': True}, {'limit': 101}, {'max_bytes': 1}, {'cursor': 'invalid!'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.hub.context_events_page(self.a, event_context=self.binding, **args)
        self.hub.prune_events_before(self.a, 3)
        self.assertTrue(self.hub.context_events_page(self.a, event_context=self.binding)['snapshot_required'])
        self.forget()
        with self.assertRaises(ValueError):
            self.hub.context_events_page(self.a, event_context=self.binding, cursor=page['next_cursor'])

    def test_cancelled_and_unknown_runs_do_not_become_complete_after_late_success(self):
        for run, status in [('cancelled', 'run.cancelled'), ('unknown', 'run.unknown')]:
            self.publish(run_id=run, event_id=run, event_type=status)
            self.publish(run_id=run, event_id=run + '-late', event_type='run.completed')
        runs = self.hub.context_snapshot(self.a, event_context=self.binding)['runs']
        self.assertEqual({r['run_id']: r['reported_state'] for r in runs}, {'cancelled': 'cancelled', 'unknown': 'unknown'})

    def test_legacy_rows_are_excluded_from_context_and_scrubbed_on_forget(self):
        self.hub.publish_event(conversation_id=self.a, run_id='legacy', agent_id='agent',
                               event_type='run.completed', payload={'response': 'LEGACY_PRIVATE'})
        self.assertEqual(self.hub.context_snapshot(self.a, event_context=self.binding)['runs'], [])
        self.assertEqual(self.hub.context_events_page(self.a, event_context=self.binding)['events'], [])
        self.forget()
        self.assertEqual(self.hub.export_flight_recorder(self.a)['events'], [])
        with self.chats.db() as db:
            self.assertNotIn('LEGACY_PRIVATE', db.execute('SELECT event_json FROM runtime_events').fetchone()[0])

    def test_actual_forget_coordinator_retires_projection_and_closes_its_barrier(self):
        from backend.actions.executor import ActionExecutor
        from backend.commands import CommandService
        from backend.action_learning import ActionLearning
        from backend.tests.test_session_memory import Model
        executor = ActionExecutor(self.path, Path(self.temp.name) / 'artifacts')
        self.addCleanup(executor.close)
        commands = CommandService(executor)
        self.addCleanup(commands.close)
        learning = ActionLearning(commands, Model())
        self.addCleanup(learning.close)
        self.publish(payload={'response': 'COORDINATOR_PRIVATE'})
        result = learning.forget_session(self.a, 'coordinator-forget', self.binding['memory_scope'],
                                        memory_context_id=self.binding['memory_context_id'], chats=self.chats)
        self.assertEqual(result['state'], 'applied')
        self.assertTrue(result['effect_journal_preserved'])
        self.assertFalse(task_memory.state(learning.db, self.a)['forgetting'])
        self.assertEqual(self.hub.export_flight_recorder(self.a)['events'], [])
        self.assertEqual(result['counts']['chat']['counts']['events_retired'], 1)

    def test_inference_rejects_late_context_before_passing_result_to_mutators(self):
        from backend.agents.http_api import EvolutionHTTP
        self.publish(event_type='run.started')
        api = EvolutionHTTP.__new__(EvolutionHTTP)
        acts = SimpleNamespace(apply_to_router=Mock(), verify_router=Mock(return_value={'model_verified': True}),
                               resolve=Mock())
        def route(envelope):
            self.forget()
            return {'ok': True, 'route': {}, 'message': {'content': 'LATE_FIXTURE'}}
        adapter = SimpleNamespace(route=Mock(side_effect=route))
        api.rt = SimpleNamespace(event_hub=self.hub, acts=acts)
        api.handler = SimpleNamespace(adapter=adapter)
        act = {'transport': 'router', 'act_id': 'agent', 'revision': 1}
        with self.assertRaises(ValueError):
            api._infer_act(act, {'request_id': 'run', 'messages': []}, self.a)
        self.assertEqual(adapter.route.call_count, 1)
        with self.assertRaises(ValueError):
            api._infer_act(act, {'request_id': 'run', 'messages': []}, self.a)
        self.assertEqual(adapter.route.call_count, 1)  # Revoked admission does not call a provider.

    def test_retained_admission_prevents_rebinding_after_all_events_are_pruned(self):
        self.publish()
        self.hub.prune_events_before(self.a, 2)
        self.forget()
        with self.assertRaises(ValueError):
            self.hub.run_context(self.a, 'run')
        fresh = self.hub.capture_context(self.a)
        with self.assertRaises(ValueError):
            self.publish(binding=fresh, event_id='late')
        self.assertEqual(self.publish(binding=fresh, run_id='fresh-run', event_id='fresh')['seq'], 2)

    def test_missing_context_and_alias_owned_by_another_chat_are_rejected(self):
        missing = copy.deepcopy(self.binding)
        missing['memory_context_id'] = None
        with self.assertRaises(ValueError):
            self.publish(binding=missing)
        copied = self.chats.mutate('create', {'connect_id': self.binding['memory_context_id']})['id']
        with self.assertRaises(ValueError):
            binding = self.hub.capture_context(copied)
            self.hub.validate_context(copied, binding)

    def test_forget_and_projection_writers_serialize_without_a_stale_commit(self):
        from backend.agents import context
        entered, release = threading.Event(), threading.Event()
        original = context.project
        def paused(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise TimeoutError('Fixture writer was not released')
            return original(*args, **kwargs)
        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(context, 'project', paused):
            writer = pool.submit(self.publish)
            self.assertTrue(entered.wait(5))
            forgetting = pool.submit(self.forget)
            release.set()
            self.assertEqual(writer.result(timeout=10)['seq'], 1)
            self.assertEqual(forgetting.result(timeout=10)['counts']['events_retired'], 1)
        self.assertEqual(self.hub.replay_sse(self.a)['events'], [])
        with self.assertRaises(ValueError):
            self.publish(event_id='late')

    def test_actual_binding_matches_the_published_source_schema(self):
        from jsonschema import Draft202012Validator
        root = Path(__file__).resolve().parents[2]
        schema = json.loads((root / 'docs/omnis/contracts/runtime-context-binding.schema.json').read_text())
        validator = Draft202012Validator(schema)
        validator.validate(self.binding)
        validator.validate(self.hub.capture_context(self.binding['memory_context_id']))
        self.assertFalse(validator.is_valid(dict(self.binding, approved=True)))
        malformed = copy.deepcopy(self.binding)
        malformed['memory_scope']['generation'] = True
        self.assertFalse(validator.is_valid(malformed))

    def test_migration_never_rebinds_unattributed_legacy_runs_to_current_context(self):
        self.hub.publish_event(conversation_id=self.a, run_id='legacy', agent_id='agent',
                               event_type='run.completed', payload={'report': 'MANUAL_HISTORY'})
        with self.chats.db() as db:
            db.execute("DELETE FROM runtime_run_bindings WHERE run_id='legacy'")
            db.execute("UPDATE runtime_events SET memory_scope_json=NULL,memory_context_id=NULL WHERE run_id='legacy'")
        reopened = EventHub(self.path)
        self.addCleanup(reopened.close)
        with self.assertRaisesRegex(ValueError, 'LEGACY_CONTEXT_UNATTRIBUTED'):
            reopened.run_context(self.a, 'legacy')
        with self.assertRaisesRegex(ValueError, 'LEGACY_CONTEXT_UNATTRIBUTED'):
            reopened.publish_event(conversation_id=self.a, run_id='legacy', agent_id='agent',
                                    event_type='run.completed', event_context=self.binding)
        self.assertEqual(reopened.context_snapshot(self.a, event_context=self.binding)['runs'], [])
        self.assertEqual(len(reopened.replay_sse(self.a)['events']), 1)

    def test_assembled_snapshot_and_page_keep_secondary_fact_dependencies(self):
        other = self.hub.capture_context(self.b)
        derived = copy.deepcopy(other)
        derived['memory_dependencies'].append(dict(self.binding['memory_scope'],
                                                   context_id=self.binding['memory_context_id']))
        self.publish(owner=self.b, binding=derived, event_id='derived')
        snapshot = self.hub.context_snapshot(self.b, event_context=other)
        page = self.hub.context_events_page(self.b, event_context=other)
        bindings = [{key: result[key] for key in ('memory_scope', 'memory_context_id', 'memory_dependencies')}
                    for result in (snapshot, page)]
        self.begin_forget()
        for binding in bindings:
            with self.subTest(binding=binding), self.assertRaises(ValueError):
                self.hub.validate_context(self.b, binding)


if __name__ == '__main__':
    unittest.main()
