"""G4 convergence tests: cross-store scoped forgetting, Sentinel purge, and scoped memory search."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from backend.action_learning import ActionLearning
from backend.actions.executor import ActionExecutor
from backend.agents.events import EventHub
from backend.chat_store import ChatStore
from backend.commands import CommandService
from backend.evolution_flags import EvolutionFeatureFlags
from backend.memory import task_memory
from backend.memory.procedural_memory import ProceduralMemory
from backend.sentinel import SentinelService
from backend.session_memory import apply_change, preview_change
from backend.tests.test_acts_inference import _Server, act_spec
from backend.tests.test_session_memory import Model


class G4MemoryAndPerceptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name).resolve()
        self.executor = ActionExecutor(self.root / 'state.db', self.root / 'artifacts')
        self.commands = CommandService(self.executor)
        self.model = Model()
        self.learning = ActionLearning(self.commands, self.model)
        self.commands.learning = self.learning
        self.chats = ChatStore(self.executor.db_path)
        self.event_hub = EventHub(self.executor.db_path)
        self.flags = EvolutionFeatureFlags(self.executor.db_path)
        for flag in ('omnis_core_v1', 'omnis_sentinel_v1'):
            self.flags.set_flag(flag, True, reason='g4 sentinel fixture')
        self.memory = ProceduralMemory(db_path=self.executor.db_path)

        adapter = SimpleNamespace(config={'providers': [{
            'name': 'fixture',
            'model': 'local-g4',
            'base_url': 'http://127.0.0.1:11434/v1',
            'route_kind': 'direct',
            'protocol': 'openai',
            'enabled': True,
            'allow_sensitive': True,
        }]})
        observed = {
            'title': 'G4 Window',
            'observation_id': 'obs-g4-1',
            'image_sha256': 'b' * 64,
            'truncated': False,
            'controls': [{'name': 'Note', 'text': 'G4 visible context'}],
        }
        self.sentinel = SentinelService(
            self.event_hub,
            self.flags,
            adapter,
            observer=lambda _: copy.deepcopy(observed),
            identity=lambda *_: 'birth-g4',
            clock=lambda: 100.0,
        )

    def tearDown(self) -> None:
        self.sentinel.close()
        self.flags.close()
        self.event_hub.close()
        self.memory.close()
        self.chats.close()
        self.learning.close()
        self.commands.close()
        self.executor.close()
        self.tmp.cleanup()

    def test_forget_session_retires_separate_event_hub_outbox_sentinel_and_procedural_search(self) -> None:
        sess_a = self.chats.mutate('create', {'title': 'Session A'})['id']
        sess_b = self.chats.mutate('create', {'title': 'Session B'})['id']
        scope_a = task_memory.snapshot(self.learning.db, sess_a)
        scope_b = task_memory.snapshot(self.learning.db, sess_b)
        chat_a = self.chats.get(sess_a)
        chat_b = self.chats.get(sess_b)

        # Register verified procedural recipes for both sessions (offline ai-memory -> SQLite fallback).
        self.memory.register_recipe(
            id='recipe-g4-a',
            intent_key='deploy_sensor_telemetry_a',
            steps=[{'tool': 'system_telemetry', 'args': {}}],
            schema={'type': 'object'},
            memory_scope=scope_a,
            memory_context_id=chat_a['connect_id'],
        )
        self.memory.register_recipe(
            id='recipe-g4-b',
            intent_key='deploy_sensor_telemetry_b',
            steps=[{'tool': 'system_telemetry', 'args': {}}],
            schema={'type': 'object'},
            memory_scope=scope_b,
            memory_context_id=chat_b['connect_id'],
        )
        hits_before = self.memory.search_recipes('sensor telemetry', memory_scope=scope_a, memory_context_id=chat_a['connect_id'])
        self.assertEqual({h['id'] for h in hits_before}, {'recipe-g4-a', 'recipe-g4-b'})
        self.assertTrue(all(h['source'] == 'sqlite_fallback' for h in hits_before))

        # Produce an effect journal receipt for session A that MUST survive forgetting.
        prepared = self.learning.prepare_steps(
            'Write G4 artifact',
            [{'command_id': 'axx.artifact.write', 'inputs': {'path': 'g4-keep.txt', 'content': 'KEEP_ME'}}],
            conversation_id=sess_a,
            memory_scope=scope_a,
        )
        exec_res = self.learning.execute(prepared['operation_id'], approved=True, plan_hash=prepared['plan_hash'])
        self.assertEqual(exec_res['state'], 'succeeded')
        ops_before = self.executor.db.execute('SELECT operation_id, tool_name, state FROM operations ORDER BY rowid').fetchall()
        self.assertEqual(len(ops_before), 1)

        # Record EventHub committed + un-flushed outbox rows on separate events.db, plus active Sentinel grants.
        self.event_hub.publish_event(
            conversation_id=sess_a,
            run_id='run-g4-a',
            agent_id='sentinel',
            event_type='task.progress',
            payload={'session_note': 'SENSITIVE_G4_A'},
        )
        self.event_hub.publish_event(
            conversation_id=sess_b,
            run_id='run-g4-b',
            agent_id='sentinel',
            event_type='task.progress',
            payload={'session_note': 'KEEP_G4_B'},
        )
        with self.event_hub.lock, self.event_hub._connect() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                self.event_hub.enqueue_outbox(
                    db,
                    conversation_id=sess_a,
                    run_id='run-g4-a',
                    agent_id='sentinel',
                    event_type='task.progress',
                    payload={'secret_outbox': 'DROP_ME'},
                    event_context={'memory_scope': scope_a, 'memory_context_id': chat_a['connect_id'], 'memory_dependencies': [scope_a]},
                    context_source='sentinel',
                )
        grant_a = self.sentinel.begin({
            'conversation_id': sess_a, 'window_id': 11, 'pid': 22, 'mode': 'ON_DEMAND',
            'observe': True, 'retain': True, 'send_to_provider': True,
            'destination': {'provider_name': 'fixture', 'model': 'local-g4'},
        })
        self.sentinel.observe(sess_a, grant_a['grant_id'])
        grant_b = self.sentinel.begin({
            'conversation_id': sess_b, 'window_id': 33, 'pid': 44, 'mode': 'ON_DEMAND',
            'observe': True, 'retain': True, 'send_to_provider': True,
            'destination': {'provider_name': 'fixture', 'model': 'local-g4'},
        })
        self.assertTrue(self.sentinel.status(sess_a)['active'])

        # Preview & apply scoped forgetting across ChatStore, ProceduralMemory, EventHub, and Sentinel.
        preview = preview_change(
            self.learning,
            'Olvida lo que aprendiste de esta sesión.',
            sess_a,
            chats=self.chats,
            memory_scope=scope_a,
            memory_context_id=chat_a['connect_id'],
        )
        self.assertEqual(preview['status'], 'ready')
        applied = apply_change(
            self.learning,
            {'change': preview['change'], 'review_hash': preview['review_hash'], 'confirmed': True},
            chats=self.chats,
            memory=self.memory,
            event_hub=self.event_hub,
            sentinel=self.sentinel,
        )
        self.assertEqual(applied['state'], 'applied')
        self.assertTrue(applied['effect_journal_preserved'])

        # 1. Sentinel grant dropped immediately for A; B unaffected.
        self.assertFalse(self.sentinel.status(sess_a)['active'])
        self.assertTrue(self.sentinel.status(sess_b)['active'])

        # 2. Separate EventHub context & pending outbox retired for A; B remains intact.
        self.assertEqual(self.event_hub.export_flight_recorder(sess_a)['events'], [])
        with self.event_hub._connect() as db:
            pending_a = db.execute(
                'SELECT count(*) FROM runtime_event_outbox WHERE conversation_id=? AND published_seq IS NULL',
                (sess_a,),
            ).fetchone()[0]
        self.assertEqual(pending_a, 0)
        b_events = self.event_hub.export_flight_recorder(sess_b)['events']
        self.assertEqual(len(b_events), 1)
        self.assertEqual(b_events[0]['payload']['session_note'], 'KEEP_G4_B')

        # 3. Scoped procedural search excludes A (forgotten) and legacy un-scoped; preserves B.
        new_scope_a = task_memory.snapshot(self.learning.db, sess_a)
        new_chat_a = self.chats.get(sess_a)
        self.assertEqual(new_scope_a['generation'], scope_a['generation'] + 1)
        hits_after = self.memory.search_recipes('sensor telemetry', memory_scope=new_scope_a, memory_context_id=new_chat_a['connect_id'])
        self.assertEqual([h['id'] for h in hits_after], ['recipe-g4-b'])

        # 4. ActionExecutor effect receipt & file on disk are preserved byte-for-byte.
        self.assertTrue((self.root / 'artifacts' / 'g4-keep.txt').is_file())
        ops_after = self.executor.db.execute('SELECT operation_id, tool_name, state FROM operations ORDER BY rowid').fetchall()
        self.assertEqual(ops_after, ops_before)

    def test_private_act_memory_search_isolation_and_forget(self) -> None:
        http_dir = self.root / 'act_http'
        http_dir.mkdir(parents=True, exist_ok=True)
        srv = _Server(http_dir, [])
        try:
            srv.rt.flags.set_flag('agent_profiles_v1', True, reason='g4 act memory fixture')
            for aid in ('act-alpha', 'act-beta'):
                srv.rt.registry.create_profile(act_spec(aid, aid.title(), 'Core', 'fixture-local', 'fixture-model'))
            c1, m1 = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/save', {
                'agent_id': 'act-alpha',
                'content': 'Calibrate optical gimbal filter with 12ms window',
                'source_ref': 'lab_calibration',
            })
            self.assertEqual(c1, 200, m1)
            c2, _ = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/save', {
                'agent_id': 'act-alpha',
                'content': 'Check thermal enclosure thresholds before build',
                'source_ref': 'thermal_sop',
            })
            self.assertEqual(c2, 200)
            c3, _ = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/save', {
                'agent_id': 'act-beta',
                'content': 'Optical gimbal private secret note for beta only',
                'source_ref': 'beta_private',
            })
            self.assertEqual(c3, 200)

            sc, res = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/search', {
                'agent_id': 'act-alpha',
                'query': 'optical gimbal filter',
            })
            self.assertEqual(sc, 200, res)
            self.assertEqual(len(res['results']), 1)
            self.assertEqual(res['results'][0]['memory_id'], m1['memory']['memory_id'])
            self.assertNotIn('beta', json.dumps(res))

            # Forgetting alpha memory clears search results cleanly.
            fc, _ = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/forget', {
                'agent_id': 'act-alpha',
                'memory_id': m1['memory']['memory_id'],
                'expected_revision': m1['memory']['revision'],
            })
            self.assertEqual(fc, 200)
            sc2, res2 = srv.api.request('POST', '/axx-api/agents/v1/profiles/memory/search', {
                'agent_id': 'act-alpha',
                'query': 'optical gimbal',
            })
            self.assertEqual(sc2, 200)
            self.assertEqual(res2['results'], [])
        finally:
            srv.close()


if __name__ == '__main__':
    unittest.main()
