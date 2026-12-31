"""Saved ONE TOUCH models reach the existing Native and Hybrid execution paths."""
import tempfile
import threading
import unittest
from unittest.mock import Mock

from backend.live.service import default_profile
from backend.live.unified import UnifiedIntelligencePolicy, make_adapter_reasoner
from backend.tests.test_freefall_live import create_attached, wait_for
from backend.tests.test_native_live_integration import FakeReasoner, make_native_service, native_profile_patch
from backend.tests.test_unified_intelligence import FakeAdapter


class EffectiveRoutingTests(unittest.TestCase):
    def test_existing_native_setup_reopens_with_one_vault_resolution_and_no_new_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.save_profile(native_profile_patch())
            svc.save_setup_step(1, {})
            svc.save_setup_step(2, {})
            svc.save_setup_step(3, {})
            svc.close()
            resolver = Mock(return_value='fixture-vault-secret')
            svc, *_ = make_native_service(tmp, credential_resolver=resolver)
            try:
                self.assertTrue(svc.setup_status()['completed'])
                sid = svc.create_session('c1')['session']['live_session_id']
                result = svc.start_native_session(sid)
                self.assertTrue(result['started'])
                resolver.assert_called_once_with()
                self.assertEqual(svc.load_profile()['setup']['completed_steps'], [1, 2, 3])
                svc.stop_native_session(sid)
                self.assertEqual(svc.native_meter.daily_usage()['reserved_usd'], 0)
                svc.update_profile({'native_live': {'privacy': {'consent_confirmed': False}}}, live_session_id=sid)
                self.assertFalse(svc.start_native_session(sid)['started'])
                self.assertFalse(svc.session(sid).closed)
            finally:
                svc.close()

    def test_closing_the_app_settles_gemini_so_it_is_not_blocked_next_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                svc.save_profile(native_profile_patch())
                sid = svc.create_session('c1')['session']['live_session_id']
                self.assertTrue(svc.start_native_session(sid)['started'])
                self.assertGreater(svc.native_meter.daily_usage()['reserved_usd'], 0)
                self.assertEqual(svc.stop_all_sessions('application_exit'), {'stopped': 1})
                self.assertEqual(svc.native_meter.daily_usage()['reserved_usd'], 0)
                self.assertTrue(svc.session(sid).closed)
            finally:
                svc.close()

    def test_concurrent_start_claim_and_reservation_precede_transport_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.save_profile(native_profile_patch())
            sid = svc.create_session('c1')['session']['live_session_id']
            original_factory = svc.native_transport_factory
            entered, release = threading.Event(), threading.Event()
            outcomes, exposure = [], []
            def factory(*args):
                exposure.append(svc.native_meter.daily_usage()['reserved_usd'])
                entered.set()
                if not release.wait(5):
                    raise TimeoutError('fixture did not release transport creation')
                return original_factory(*args)
            svc.native_transport_factory = factory
            worker = threading.Thread(target=lambda: outcomes.append(svc.start_native_session(sid)))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(svc.start_native_session(sid)['reason'], 'ALREADY_STARTING')
            finally:
                release.set()
                worker.join(5)
                svc.close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(exposure, [.5])
            self.assertEqual(len(outcomes), 1)
            self.assertTrue(outcomes[0]['started'])

    def test_factory_failure_releases_only_unused_hold_and_allows_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            original_factory = svc.native_transport_factory
            try:
                svc.save_profile(native_profile_patch())
                sid = svc.create_session('c1')['session']['live_session_id']
                svc.native_transport_factory = Mock(side_effect=RuntimeError('fixture factory failure'))
                self.assertEqual(svc.start_native_session(sid)['reason'], 'TRANSPORT_UNAVAILABLE')
                self.assertEqual(svc.native_meter.daily_usage()['reserved_usd'], 0)
                svc.native_transport_factory = original_factory
                self.assertTrue(svc.start_native_session(sid)['started'])
            finally:
                svc.close()

    def test_saved_models_and_manual_mode_preserve_reflex_and_vision_roles(self):
        profile = default_profile()
        profile['setup'].update(fast_model='saved-flash', reasoning_model='saved-pro')
        policy = UnifiedIntelligencePolicy.from_profile(profile)
        self.assertEqual(policy.decide_reasoning('Resume esto')['model'], 'saved-flash')
        self.assertEqual(policy.decide_reasoning('Analiza esta arquitectura')['model'], 'saved-pro')
        profile['provider'].update(auto_model=False, manual_model='manual-text')
        policy = UnifiedIntelligencePolicy.from_profile(profile)
        self.assertEqual(policy.decide_reasoning('Analiza esto')['model'], 'manual-text')
        self.assertEqual(policy.decide_reasoning('Mira la pantalla')['route'], 'R3')
        reflex = policy.decide_task('Abre Chrome', semantic={'kind': 'reflex', 'action': 'open_app'},
                                    analysis={'executable': True})
        self.assertFalse(reflex['inference'])
        self.assertEqual(reflex['route'], 'R0')

    def test_native_reasoning_uses_persisted_setup_and_live_updates_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            reasoner = FakeReasoner()
            svc, _, events, _, transports, _ = make_native_service(tmp, reasoner=reasoner)
            try:
                svc.save_profile(native_profile_patch())
                svc.save_setup_step(1, {'fast_model': 'saved-flash', 'reasoning_model': 'saved-pro'})
                sid = create_attached(svc, events)
                wait_for(lambda: bool(transports))
                transports[0].emit({'event_type': 'interaction.created', 'id': 'routing-test'})
                session = svc.session(sid)
                first = svc._native_tool_call(session, 'axx_reason',
                    {'text': 'Analiza esta arquitectura', 'task': 'complex_reasoning'}, 'reason-1')
                self.assertEqual(first['model'], 'saved-pro')
                svc.update_profile({'setup': {'reasoning_model': 'updated-pro'}}, live_session_id=sid)
                second = svc._native_tool_call(session, 'axx_reason',
                    {'text': 'Analiza esta arquitectura', 'task': 'complex_reasoning'}, 'reason-2')
                self.assertEqual(second['model'], 'updated-pro')
                self.assertEqual([c['decision']['model'] for c in reasoner.calls], ['saved-pro', 'updated-pro'])
                self.assertEqual(svc.engine_status()['unified']['routing']['R2'], 'updated-pro')
            finally:
                svc.close()

    def test_hybrid_followup_selects_configured_saved_model_without_changing_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _, events, *_ = make_native_service(tmp)
            svc.config_getter = lambda: {'providers': [
                {'name': model, 'kind': 'ollama_cloud', 'enabled': True, 'auth_optional': True,
                 'model': model, 'capabilities': ['text'], 'tasks': ['chat']}
                for model in ('saved-flash', 'saved-pro')]}
            svc._schedule_catalog_probe = Mock()
            try:
                svc.save_setup_step(1, {'fast_model': 'saved-flash', 'reasoning_model': 'saved-pro'})
                sid = create_attached(svc, events)
                svc._request_followup(svc.session(sid), 'Analiza esta arquitectura',
                                      source='question_followup', intent_revision=1)
                routing = [e for e in events if e['type'] == 'followup_requested'][-1]['routing']
                self.assertTrue(routing['available'])
                self.assertEqual(routing['model'], 'saved-pro')
                self.assertEqual(routing['provider_name'], 'saved-pro')
                self.assertEqual(routing['route'], 'R2')
                svc.config_getter = lambda: {'providers': []}
                svc._request_followup(svc.session(sid), 'Resume esto', source='question_followup', intent_revision=2)
                self.assertFalse([e for e in events if e['type'] == 'followup_requested'][-1]['routing']['available'])
            finally:
                svc.close()

    def test_invalid_models_are_rejected_without_saving_and_candidates_are_not_called(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            try:
                before = svc.load_profile()
                for patch in ({'setup': {'fast_model': 1}}, {'setup': {'reasoning_model': ''}},
                              {'provider': {'manual_model': []}}, {'routing': {'R1': {'model': {}}}}):
                    with self.subTest(patch=patch), self.assertRaises(ValueError):
                        svc.save_profile(patch)
                self.assertEqual(svc.load_profile(), before)
            finally:
                svc.close()
        adapter = FakeAdapter(config={'providers': [
            {'name': 'candidate', 'kind': 'ollama_cloud', 'enabled': True, 'candidate_only': True,
             'model': 'deepseek-v4.1-flash:1214'}]})
        result = make_adapter_reasoner(adapter)('Resume esto', UnifiedIntelligencePolicy().decide_reasoning('Resume esto'))
        self.assertFalse(result['ok'])
        self.assertEqual(adapter.calls, [])
