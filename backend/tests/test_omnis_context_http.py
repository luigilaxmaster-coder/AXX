"""Bound local HTTP tests; no real providers or installed/native acceptance."""
from pathlib import Path
import tempfile
import unittest

from backend.memory import task_memory
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient, _start_bound_server, _stop_bound_server,
)


class OmnisContextHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.services = _start_bound_server(root / 'state.db', root / 'runtime')
        self.addCleanup(_stop_bound_server, *self.services)
        self.server, self.chats = self.services[:2]
        self.rt = self.server.evolution_runtime
        self.api = _HttpTestClient(self.server.server_port, self.server.host_token)
        self.cid = self.chats.mutate('create', {})['id']

    def test_core_off_is_visible_and_blocks_context_reads_without_changing_other_flags(self):
        status, body = self.api.request('GET', '/axx-api/agents/v1/context/status')
        self.assertEqual(status, 200)
        self.assertFalse(body['enabled'])
        self.assertFalse(body['grants_permissions'])
        self.assertEqual(body['sentinel'], 'window_live_context_gated')
        status, _ = self.api.request('GET', '/axx-api/agents/v1/context/snapshot?conversation_id=' + self.cid)
        self.assertEqual(status, 503)
        self.rt.acts.record(self.cid, 'disabled-run', {'act_id': 'fixture'}, 'run.started', {})
        captured = self.rt.event_hub.capture_context(self.cid)
        self.assertEqual(self.rt.event_hub.context_snapshot(self.cid, event_context=captured)['runs'], [])
        self.assertFalse(any(flag['enabled'] for flag in self.rt.flags.list_flags()))

    def test_enabled_native_act_records_feed_scoped_projection_and_bounded_events(self):
        self.rt.flags.set_flag('omnis_core_v1', True, reason='isolated fixture')
        self.rt.acts.record(self.cid, 'run', {'act_id': 'fixture'}, 'run.started', {})
        self.rt.acts.record(self.cid, 'run', {'act_id': 'fixture'}, 'run.completed', {'model_verified': True})
        status, body = self.api.request('GET', '/axx-api/agents/v1/context/snapshot?conversation_id=' + self.cid)
        self.assertEqual(status, 200, body)
        self.assertEqual(body['runs'][0]['reported_state'], 'reported_complete')
        self.assertEqual(body['runs'][0]['verification_status'], 'unverified')
        status, page = self.api.request('GET', '/axx-api/agents/v1/context/events?limit=1&conversation_id=' + self.cid)
        self.assertEqual(status, 200, page)
        self.assertEqual(len(page['events']), 1)
        self.assertTrue(page['has_more'])
        status, _ = self.api.request('GET', '/axx-api/agents/v1/context/events?limit=1000&conversation_id=' + self.cid)
        self.assertEqual(status, 400)

    def test_host_authentication_precedes_context_access_and_no_ingestion_endpoint_exists(self):
        other = _HttpTestClient(self.server.server_port, 'invalid-fixture-token')
        self.assertIn(other.request('GET', '/axx-api/agents/v1/context/status')[0], (401, 403))
        self.assertNotEqual(self.api.request('POST', '/axx-api/agents/v1/context/events',
                                             {'approved': True, 'payload': 'untrusted'})[0], 200)
        self.assertEqual(self.rt.event_hub.export_flight_recorder(self.cid)['events'], [])

    def test_forget_barrier_blocks_late_act_record_and_new_admission_uses_new_generation(self):
        self.rt.flags.set_flag('omnis_core_v1', True, reason='isolated fixture')
        self.rt.acts.record(self.cid, 'old-run', {'act_id': 'fixture'}, 'run.started', {'private': 'PRIVATE_FIXTURE'})
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.cid, 'forget', 0)
        result = self.chats.forget_task(self.cid, ref)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.finish_forget(db, ref, result)
        with self.assertRaises(ValueError):
            self.rt.acts.record(self.cid, 'old-run', {'act_id': 'fixture'}, 'run.completed', {})
        self.rt.acts.record(self.cid, 'fresh-run', {'act_id': 'fixture'}, 'run.started', {})
        status, body = self.api.request('GET', '/axx-api/agents/v1/context/snapshot?conversation_id=' + self.cid)
        self.assertEqual(status, 200, body)
        self.assertEqual(body['memory_scope']['generation'], 1)
        self.assertEqual([run['run_id'] for run in body['runs']], ['fresh-run'])

    def test_supervision_has_its_own_gate_and_never_enables_provider_access(self):
        self.rt.flags.set_flag('omnis_core_v1', True, reason='isolated fixture')
        endpoint = '/axx-api/agents/v1/context/supervision?conversation_id=' + self.cid
        code, body = self.api.request('GET', endpoint)
        self.assertEqual(code, 503)
        self.assertEqual(body['error']['code'], 'OVERSEER_DISABLED')
        self.rt.flags.set_flag('omnis_overseer_v1', True, reason='isolated fixture')
        code, body = self.api.request('GET', endpoint)
        self.assertEqual(code, 200, body)
        self.assertEqual(body['effects_dispatched'], 0)
        self.assertIn('connect_journal_unavailable', body['partial_sources'])
        self.assertEqual(body['runs'], [])

    def test_checkpoint_api_is_gated_scoped_idempotent_and_returns_proposals_only(self):
        from backend.agents import context
        cid = self.cid
        binding = self.rt.event_hub.capture_context(cid)
        graph = self.rt.orchestrator.start_run(run_id='mission', conversation_id=cid, lead_agent_id='lead',
            nodes=[{'task_id': 'first', 'is_pure': True}], goal_spec={'objective': 'fixture'})['graph']
        body = {'conversation_id': cid, 'event_context': binding, 'checkpoint_id': 'saved', 'run_id': 'mission',
                'expected_goal_hash': graph['goal_hash'], 'expected_graph_version': graph['graph_version']}
        endpoint = '/axx-api/agents/v1/context/checkpoints/save'
        self.assertEqual(self.api.request('POST', endpoint, body)[0], 503)
        for flag in ('omnis_core_v1', 'omnis_continuity_v1'):
            self.rt.flags.set_flag(flag, True, reason='isolated fixture')
        code, checkpoint = self.api.request('POST', endpoint, body)
        self.assertEqual(code, 200, checkpoint)
        self.assertEqual(self.api.request('POST', endpoint, body), (200, checkpoint))
        read = '/axx-api/agents/v1/context/checkpoints?conversation_id=' + cid + '&checkpoint_id=saved'
        self.assertEqual(self.api.request('GET', read), (200, checkpoint))
        stale = dict(body, expected_graph_version=2)
        self.assertEqual(self.api.request('POST', endpoint, stale)[0], 409)
        proposal = {'conversation_id': cid, 'event_context': binding, 'checkpoint_id': 'saved',
                    'expected_checkpoint_sha256': checkpoint['checkpoint_sha256']}
        code, handoff = self.api.request('POST', '/axx-api/agents/v1/context/handoff/prepare',
                                       dict(proposal, target={'provider': 'claude', 'session_id': 'selected'}))
        self.assertEqual(code, 200, handoff)
        self.assertEqual(handoff['dispatch_status'], 'not_dispatched')
        self.assertEqual(handoff['effects_dispatched'], 0)
        self.assertEqual(handoff['grants_added'], [])
        with self.chats.db() as db:
            context.retire(db, [cid])
        self.assertEqual(self.api.request('GET', read)[0], 400)


if __name__ == '__main__':
    unittest.main()
