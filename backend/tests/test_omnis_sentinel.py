"""Contract/concurrency fixtures. Native observation is exercised by the Windows receipt script."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from types import SimpleNamespace

from backend.agents.events import EventHub
from backend.chat_store import ChatStore
from backend.evolution_flags import EvolutionFeatureFlags
from backend.memory import task_memory
from backend.sentinel import SentinelService


class SentinelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'state.db'
        self.chats = ChatStore(self.path)
        self.hub = EventHub(self.path)
        self.flags = EvolutionFeatureFlags(self.path)
        self.addCleanup(self.chats.close)
        self.addCleanup(self.hub.close)
        self.addCleanup(self.flags.close)
        self.cid = self.chats.mutate('create', {})['id']
        self.adapter = SimpleNamespace(config={'providers': [{'name': 'fixture', 'model': 'test-model',
            'base_url': 'http://127.0.0.1:11434/v1', 'route_kind': 'direct', 'protocol': 'openai',
            'enabled': True, 'allow_sensitive': True}]})
        self.observed = {'title': 'Ensayo', 'observation_id': 'obs1', 'image_sha256': 'a'*64,
            'truncated': False, 'controls': [{'name': 'Estado', 'text': 'Pendiente'},
                {'name': 'PASSWORD_FIXTURE', 'is_password': True}, {'name': 'HIDDEN_FIXTURE', 'offscreen': True}]}
        self.now = 100.
        self.svc = SentinelService(self.hub, self.flags, self.adapter, observer=lambda _: copy.deepcopy(self.observed),
            identity=lambda *_: 'birth', clock=lambda: self.now)
        self.addCleanup(self.svc.close)
        self.body = {'conversation_id': self.cid, 'window_id': 123, 'pid': 456, 'mode': 'ON_DEMAND',
            'observe': True, 'retain': True, 'send_to_provider': True,
            'destination': {'provider_name': 'fixture', 'model': 'test-model'}}
        for flag in ('omnis_core_v1', 'omnis_sentinel_v1'):
            self.flags.set_flag(flag, True, reason='isolated source fixture')

    def begin(self):
        return self.svc.begin(self.body)['grant_id']

    def test_idle_scheduler_and_queued_capture_revocation(self):
        self.assertIsNone(self.svc._next_wake())
        gid = self.begin()
        errors = []
        def read():
            try:
                self.svc.observe(self.cid, gid)
            except ValueError as exc:
                errors.append(str(exc))
        with self.svc.capture_lock:
            worker = threading.Thread(target=read)
            worker.start()
            for _ in range(100):
                if self.svc.grants[self.cid].get('capture_inflight'):
                    break
                threading.Event().wait(.01)
            self.assertIsNotNone(self.svc.grants[self.cid].get('capture_inflight'))
            self.svc.stop(self.cid, gid)
            worker.join(.5)
            self.assertFalse(worker.is_alive())
        self.assertIn('SOURCE_CONTEXT_STALE', errors[0])
        self.assertIsNone(self.svc._next_wake())

    def test_adaptive_idle_schedule_resets_on_native_event(self):
        from types import SimpleNamespace
        watch = SimpleNamespace(revision=0, close=lambda: None)
        watch.snapshot = lambda: {'state':'active', 'revision':watch.revision, 'last_event_monotonic':self.now}
        self.svc.event_factory = lambda *_: watch
        self.body['mode'] = 'ADAPTIVE'
        with self.svc.lock:
            gid = self.begin()
            grant = self.svc.grants[self.cid]
            grant['next'] = float('inf')
        for _ in range(6):
            self.svc.observe(self.cid, gid)
        self.assertEqual(grant['next'] - self.now, 20.)
        watch.revision += 1
        self.svc.status(self.cid)
        self.assertLessEqual(grant['next'] - self.now, 1.)

    def envelope(self):
        return {'provider_name': 'fixture', 'model': 'test-model', 'task': 'chat',
            'selection_mode': 'manual', 'generation': {}, 'messages': [{'role': 'user', 'content': '¿Qué ocurre?'}]}

    def test_off_starts_no_worker_or_capture_and_unknown_fields_fail(self):
        self.flags.set_flag('omnis_sentinel_v1', False)
        with self.assertRaises(ValueError): self.begin()
        self.assertIsNone(self.svc.worker)
        for extra in ({'shell': 'ignored'}, {'mode': {}}, {'pid': True}, {'observe': False}):
            with self.assertRaises(ValueError): self.svc.begin({**self.body, **extra})

    def test_concurrent_same_source_reads_share_one_inflight_capture(self):
        gid = self.begin(); entered, release, joined = threading.Event(), threading.Event(), threading.Event()
        calls = []
        def observer(_):
            calls.append(True); entered.set()
            if not release.wait(5): raise ValueError('Controlled capture timed out')
            return copy.deepcopy(self.observed)
        self.svc.observer = observer
        with ThreadPoolExecutor(max_workers=2) as pool:
            owner = pool.submit(self.svc.observe, self.cid, gid)
            self.assertTrue(entered.wait(3))
            done = self.svc.grants[self.cid]['capture_inflight']; wait = done.wait
            def sharing(timeout): joined.set(); return wait(timeout)
            with patch.object(done, 'wait', side_effect=sharing):
                reader = pool.submit(self.svc.observe, self.cid, gid)
                try: self.assertTrue(joined.wait(3))
                finally: release.set()
                self.assertTrue(reader.result(5)['shared_inflight'])
                self.assertEqual(owner.result(5)['status']['observation_count'], 1)
        self.assertEqual(calls, [True])

    def test_question_reuses_recent_evidence_while_continuous_source_is_observing(self):
        self.body['mode'] = 'FOCUSED'
        # Disable the resident worker's clock schedule for this controlled concurrency case.
        gid = self.begin(); self.svc.observe(self.cid, gid)
        with self.svc.lock:
            grant = self.svc.grants[self.cid]; grant['state'] = 'OBSERVING'; grant['next'] = float('inf')
        with patch.object(self.svc, 'observe', side_effect=AssertionError('Duplicate capture')):
            lease = self.svc.assemble(self.cid, gid, self.envelope())
        self.assertEqual(lease['receipt']['observation_id'], 'obs1'); lease['release']()

    def test_window_discovery_requires_gate_and_interactive_session_without_control(self):
        from backend.actions import windows_automation as uia
        from backend.actions import desktop_input
        with patch.object(uia, '_windows_api', return_value=(None, None)), \
                patch.object(uia, 'list_windows', return_value=[{'window_id': 1, 'pid': 2, 'title': 'Fixture', 'private_field': 'hidden'}]) as windows, \
                patch.object(desktop_input, '_interactive_session') as interactive, patch('backend.sentinel.os.name', 'nt'):
            result = self.svc.targets()
            self.assertFalse(result['input_allowed'])
            self.assertNotIn('private_field', json.dumps(result))
            interactive.assert_called_once()
            self.flags.set_flag('omnis_sentinel_v1', False)
            with self.assertRaises(ValueError): self.svc.targets()
            self.assertEqual(windows.call_count, 1)

    def test_observation_is_metadata_only_and_repeated_content_does_not_emit_change(self):
        gid = self.begin()
        self.svc.observe(self.cid, gid)
        self.svc.observe(self.cid, gid)
        status = self.svc.status(self.cid)
        self.assertEqual(status['observation_count'], 2)
        self.assertEqual(status['change_count'], 1)
        self.assertEqual(status['raw_frames'], 0)
        journal = json.dumps(self.hub.export_flight_recorder(self.cid))
        for private in ('Pendiente', 'Ensayo', 'PASSWORD_FIXTURE', 'HIDDEN_FIXTURE'):
            self.assertNotIn(private, journal)
        binding = self.hub.capture_context(self.cid)
        snapshot = self.hub.context_snapshot(self.cid, event_context=binding)
        self.assertEqual(snapshot['runs'][0]['context_source'], 'sentinel')

    def test_changed_native_evidence_projects_and_stop_cancels_lease(self):
        gid = self.begin()
        envelope = self.envelope()
        lease = self.svc.assemble(self.cid, gid, envelope)
        lease['validate']()
        self.assertIn('Pendiente', json.dumps(envelope))
        self.assertNotIn('PASSWORD_FIXTURE', json.dumps(envelope))
        self.assertEqual(envelope['sensitivity'], 'approved_sensitive')
        self.svc.stop(self.cid, gid)
        self.assertTrue(lease['cancel_event'].is_set())
        with self.assertRaises(ValueError): lease['validate']()
        self.assertFalse(self.svc.status(self.cid)['active'])
        lease['release']()

    def test_semantic_only_change_revokes_lease_without_native_event(self):
        self.observed['controls'][0].update(control_id='status', enabled=True)
        gid = self.begin()
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        self.observed['controls'][0]['enabled'] = False
        self.observed['observation_id'] = 'obs2'
        current = self.svc.observe(self.cid, gid)['status']
        self.assertEqual(current['change_count'], 2)
        self.assertEqual(current['evidence']['image_sha256'], lease['receipt']['image_sha256'])
        self.assertEqual(current['evidence']['text_sha256'], lease['receipt']['text_sha256'])
        self.assertTrue(lease['cancel_event'].is_set())
        with self.assertRaisesRegex(ValueError, 'STALE'):
            lease['validate']()
        lease['release']()

    def test_cached_scene_is_invalidated_on_monitor_change_before_grounding(self):
        bounds = dict(x=-800, y=0, width=800, height=500)
        self.observed.update(window_bounds=bounds, monitors=[bounds])
        self.observed['controls'][0].update(control_id='status', bounds=bounds, enabled=True)
        gid = self.begin()
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        with patch('backend.actions.windows_automation.observe_geometry',
                   return_value={'window_bounds': bounds, 'monitors': [dict(bounds, width=400)]}):
            with self.assertRaisesRegex(ValueError, 'INVALIDATED'):
                self.svc.resolve(self.cid, gid, {'node_id': 'status'})
            self.assertTrue(lease['cancel_event'].is_set())
        lease['release']()

    def test_observe_without_retain_is_ephemeral_and_cannot_submit(self):
        self.body.update(retain=False, send_to_provider=False)
        self.body.pop('destination')
        gid = self.begin()
        self.svc.observe(self.cid, gid)
        self.assertEqual(self.hub.export_flight_recorder(self.cid)['events'], [])
        with self.assertRaises(ValueError): self.svc.assemble(self.cid, gid, self.envelope())

    def test_submission_requires_retention_and_an_exact_eligible_profile(self):
        for change in ({'retain': False}, {'destination': {'provider_name': 'other', 'model': 'test-model'}}):
            with self.assertRaises(ValueError): self.svc.begin({**self.body, **change})
        self.adapter.config['providers'][0]['allow_sensitive'] = False
        with self.assertRaises(ValueError): self.begin()

    def test_fresh_assembly_blocks_wrong_model_automatic_and_tools(self):
        gid = self.begin()
        for change in ({'model': 'other'}, {'selection_mode': 'automatic_free'}, {'generation': {'tools': [{}]}}):
            with self.assertRaises(ValueError): self.svc.assemble(self.cid, gid, {**self.envelope(), **change})

    def test_global_session_auto_window_ttl_and_tools_work_with_authorized_destinations(self):
        body = {**self.body, 'global_session': True, 'auto_window': True, 'ttl_seconds': 600,
                'authorized_destinations': [{'provider_name': 'fixture', 'model': 'test-model'}]}
        body.pop('destination')
        gid = self.svc.begin(body)['grant_id']
        status = self.svc.status(self.cid)
        self.assertTrue(status['global_session'])
        self.assertTrue(status['auto_window'])
        self.assertEqual(status['expires_in'], 600)
        envelope = self.envelope()
        envelope['generation'] = {'tools': [{'type': 'function', 'function': {'name': 'fixture'}}]}
        lease = self.svc.assemble(self.cid, gid, envelope)
        lease['validate']()
        self.assertIn('Pendiente', json.dumps(envelope))
        lease['release']()
        self.svc.stop(self.cid, gid)

    def test_cloud_catalogue_model_uses_same_authorized_source_profile(self):
        from backend.inference.router import profile_id
        provider = self.adapter.config['providers'][0]
        provider.update(kind='ollama_cloud', model='test-model')
        variant = {**provider, 'model': 'kimi-k2.7-code'}
        self.assertEqual(self.svc._recipient({'provider_name': 'fixture', 'model': 'kimi-k2.7-code'}),
                         profile_id(variant))
        self.assertNotEqual(profile_id(variant), profile_id(provider))
        # Exact strictness is preserved for non-cloud providers.
        provider['kind'] = 'custom'
        with self.assertRaises(ValueError):
            self.svc._recipient({'provider_name': 'fixture', 'model': 'kimi-k2.7-code'})

    def test_destination_or_process_change_invalidates_held_lease(self):
        gid = self.begin()
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        self.adapter.config['providers'][0]['base_url'] = 'http://127.0.0.1:9999/v1'
        with self.assertRaises(ValueError): lease['validate']()
        self.adapter.config['providers'][0]['base_url'] = 'http://127.0.0.1:11434/v1'
        self.svc.identity = lambda *_: 'different-process'
        with self.assertRaises(ValueError): lease['validate']()
        lease['release']()

    def test_forget_invalidates_original_grant_and_held_evidence(self):
        gid = self.begin()
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            ref = task_memory.begin_forget(db, self.cid, 'forget-fixture', 0)
        result = self.chats.forget_task(self.cid, ref)
        with self.chats.db() as db:
            db.execute('BEGIN IMMEDIATE')
            task_memory.finish_forget(db, ref, result)
        self.assertFalse(self.svc.status(self.cid)['active'])
        self.assertTrue(lease['cancel_event'].is_set())
        with self.assertRaises(ValueError): lease['validate']()
        self.assertNotIn('Pendiente', json.dumps(self.hub.export_flight_recorder(self.cid)))

    def test_revoke_during_capture_discards_late_result(self):
        gid = self.begin()
        entered, release = threading.Event(), threading.Event()
        errors = []
        def observe(_):
            entered.set()
            release.wait(3)
            return self.observed
        self.svc.observer = observe
        def work():
            try: self.svc.observe(self.cid, gid)
            except ValueError as exc: errors.append(str(exc))
        thread = threading.Thread(target=work)
        thread.start()
        self.assertTrue(entered.wait(2))
        self.svc.stop(self.cid, gid)
        release.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertFalse(self.svc.status(self.cid)['active'])
        self.assertNotIn('sentinel.observation', json.dumps(self.hub.export_flight_recorder(self.cid)))

    def test_capture_failure_and_ttl_never_serve_previous_evidence(self):
        gid = self.begin()
        self.svc.observe(self.cid, gid)
        self.now += 31
        self.assertIsNone(self.svc.status(self.cid)['evidence'])
        def unavailable(_): raise ValueError('PRIVATE_ERROR')
        self.svc.observer = unavailable
        with self.assertRaises(ValueError): self.svc.observe(self.cid, gid)
        status = self.svc.status(self.cid)
        self.assertEqual(status['state'], 'PAUSED')
        self.assertNotIn('PRIVATE_ERROR', json.dumps(status))
        self.assertEqual(self.svc.grants[self.cid]['next'], float('inf'))

    def test_flag_disable_and_expiry_clear_cache_and_cancel_transmission(self):
        gid = self.begin()
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        self.flags.set_flag('omnis_sentinel_v1', False)
        self.assertFalse(self.svc.status(self.cid)['active'])
        self.assertTrue(lease['cancel_event'].is_set())
        self.flags.set_flag('omnis_sentinel_v1', True)
        self.begin()
        self.now += 901
        self.assertFalse(self.svc.status(self.cid)['active'])

    def test_grant_changes_require_stop_and_old_stop_cannot_revoke_new_grant(self):
        gid = self.begin()
        with self.assertRaises(ValueError): self.begin()
        self.svc.stop(self.cid, gid)
        new = self.begin()
        with self.assertRaises(ValueError): self.svc.stop(self.cid, gid)
        self.assertEqual(self.svc.status(self.cid)['grant_id'], new)

    def test_source_events_invalidate_cache_and_old_lease_and_close_with_grant(self):
        watch = SimpleNamespace(revision=0, closed=False)
        watch.snapshot = lambda: {'state': 'active', 'revision': watch.revision, 'last_event_monotonic': self.now}
        watch.close = lambda: setattr(watch, 'closed', True)
        self.svc.event_factory = lambda *_: watch
        self.body['mode'] = 'ADAPTIVE'
        gid = self.begin(); self.svc.observe(self.cid, gid)
        with self.svc.lock: self.svc.grants[self.cid]['next'] = float('inf')
        lease = self.svc.assemble(self.cid, gid, self.envelope())
        watch.revision += 100
        with self.assertRaisesRegex(ValueError, 'STALE'): lease['validate']()
        self.assertTrue(lease['cancel_event'].is_set())
        self.assertTrue(self.svc.status(self.cid)['source_dirty'])
        self.assertLessEqual(self.svc.grants[self.cid]['next'], self.now + 1)
        calls = []
        def fresh(_):
            calls.append(True); return dict(self.observed, observation_id='after-events')
        self.svc.observer = fresh
        scene = self.svc.scene(self.cid, gid, fresh=True)
        self.assertEqual(calls, [True]); self.assertFalse(self.svc.status(self.cid)['source_dirty'])
        self.svc.stop(self.cid, gid); self.assertTrue(watch.closed)
        lease['release']()

    def test_event_during_capture_does_not_publish_a_fresh_scene(self):
        watch = SimpleNamespace(revision=0, close=lambda: None)
        watch.snapshot = lambda: {'state': 'active', 'revision': watch.revision, 'last_event_monotonic': self.now}
        self.svc.event_factory = lambda *_: watch; self.body['mode'] = 'FOCUSED'
        gid = self.begin()
        def changed(_):
            watch.revision += 1; return copy.deepcopy(self.observed)
        self.svc.observer = changed
        with self.assertRaisesRegex(ValueError, 'SOURCE_OBSERVATION_INVALIDATED'): self.svc.scene(self.cid, gid, fresh=True)
        self.assertTrue(self.svc.status(self.cid)['source_dirty'])

    def test_shared_reader_receives_transient_invalidation_instead_of_source_revocation(self):
        watch = SimpleNamespace(revision=0, close=lambda: None)
        watch.snapshot = lambda: {'state': 'active', 'revision': watch.revision, 'last_event_monotonic': self.now}
        self.svc.event_factory = lambda *_: watch; self.body['mode'] = 'ADAPTIVE'
        gid = self.begin(); entered, release, joined = threading.Event(), threading.Event(), threading.Event()
        def changed(_):
            entered.set()
            if not release.wait(5): raise ValueError('Controlled observation timeout')
            watch.revision += 1
            return copy.deepcopy(self.observed)
        self.svc.observer = changed
        with ThreadPoolExecutor(max_workers=2) as pool:
            owner = pool.submit(self.svc.observe, self.cid, gid)
            self.assertTrue(entered.wait(3))
            done = self.svc.grants[self.cid]['capture_inflight']; wait = done.wait
            def sharing(timeout): joined.set(); return wait(timeout)
            with patch.object(done, 'wait', side_effect=sharing):
                reader = pool.submit(self.svc.observe, self.cid, gid)
                try: self.assertTrue(joined.wait(3))
                finally: release.set()
                owner.result(5)
                with self.assertRaisesRegex(ValueError, 'SOURCE_OBSERVATION_INVALIDATED'): reader.result(5)
        self.assertTrue(self.svc.status(self.cid)['active'])


if __name__ == '__main__': unittest.main()
