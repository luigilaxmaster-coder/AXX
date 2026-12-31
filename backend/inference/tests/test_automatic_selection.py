import copy
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from backend.inference.adapter import InferenceAdapter
from backend.inference.router import Router, RequestError, UpstreamError, http_transport
from backend.inference import provider_settings


class AutomaticSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = patch.dict(os.environ, {'AUTO_TEST_KEY': 'offline-only'})
        self.key.start()
        self.addCleanup(self.key.stop)
        self.calls, self.responses = [], {}
        self.config = {'providers': [self.provider('a'), self.provider('b')]}

    def provider(self, name, **fields):
        return dict(name=name, model='model-' + name, base_url='https://' + name + '.example/v1',
                    api_key_env='AUTO_TEST_KEY', enabled=True, free_confirmed=True, billing_allowed=False,
                    cost_evidence='free_tier', route_kind='direct', context_window=32768,
                    capabilities=['text'], daily_attempt_limit=100, **fields)

    def adapter(self):
        def transport(provider, payload, timeout):
            self.calls.append((provider['name'], payload))
            result = self.responses.get(provider['name'], {'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]})
            if isinstance(result, Exception):
                raise result
            return copy.deepcopy(result)
        state = Path(self.tmp.name) / 'state.db'
        router = Router(self.config, state=state, transport=transport)
        adapter = InferenceAdapter(self.config, state, router_instance=router)
        self.addCleanup(adapter.close)
        return adapter

    def request(self, adapter, **fields):
        return adapter.route(dict(messages=[{'role': 'user', 'content': 'hello'}], selection_mode='automatic_free', **fields))

    def assert_no_durable_route_canaries(self, adapter, canaries):
        metadata = [json.loads(row[0]) for row in adapter.router.db.execute('SELECT metadata FROM inference_routes')]
        serialized = json.dumps(metadata, ensure_ascii=False) + '\n'.join(adapter.router.db.iterdump())
        for canary in canaries:
            self.assertNotIn(canary, serialized)
        for path in (adapter.state_path, Path(str(adapter.state_path) + '-wal')):
            if path.exists():
                data = path.read_bytes()
                for canary in canaries:
                    self.assertNotIn(canary.encode('utf-8'), data, str(path))

    def test_automatic_ignores_manual_pins_and_excludes_billing(self):
        self.config['providers'][0]['billing_allowed'] = True
        result = self.request(self.adapter(), model='model-a', provider_name='a')
        self.assertTrue(result['ok'], result)
        self.assertEqual([name for name, _ in self.calls], ['b'])
        self.assertNotIn('selection_mode', self.calls[0][1])

    def test_unknown_or_paid_cost_is_never_automatic(self):
        self.config['providers'][0]['cost_evidence'] = 'unknown'
        self.config['providers'][1]['cost_evidence'] = 'paid'
        result = self.request(self.adapter())
        self.assertFalse(result['ok'])
        self.assertIs(result['error']['upstream_attempted'], False)
        self.assertEqual(self.calls, [])

    def test_local_proxy_requires_explicit_downstream_free_evidence(self):
        self.config['providers'] = [dict(self.config['providers'][0], base_url='http://127.0.0.1:1234/v1',
                                         route_kind='proxy', cost_evidence='direct_local')]
        self.assertFalse(self.request(self.adapter())['ok'])
        self.assertEqual(self.calls, [])

    def test_explicit_direct_local_is_eligible_without_key(self):
        self.config['providers'] = [dict(self.config['providers'][0], base_url='http://127.0.0.1:1234/v1',
                                         route_kind='direct', cost_evidence='direct_local', api_key_env='MISSING_AUTO_KEY')]
        self.assertTrue(self.request(self.adapter())['ok'])

    def test_manual_preserves_billing_and_pinned_selection(self):
        self.config['providers'][0].update(billing_allowed=True, free_confirmed=False, cost_evidence='unknown')
        result = self.adapter().route({'model': 'model-a', 'provider_name': 'a', 'messages': [{'role': 'user', 'content': 'hi'}]})
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['route']['model'], 'model-a')
        self.assertEqual([name for name, _ in self.calls], ['a'])

    def test_task_capabilities_and_context_are_hard_filters(self):
        self.config['providers'][0].update(context_window=1, task_priority={'vision': 0})
        self.config['providers'][1]['capabilities'] = ['text', 'vision']
        self.assertTrue(self.request(self.adapter(), task='vision')['ok'])
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_unknown_context_and_missing_capability_are_ineligible(self):
        del self.config['providers'][0]['context_window']
        self.config['providers'][1]['capabilities'] = ['vision']
        self.assertFalse(self.request(self.adapter())['ok'])
        self.assertEqual(self.calls, [])

    def test_curated_task_priority_is_deterministic(self):
        self.config['providers'][0]['task_priority'] = {'plan': 80}
        self.config['providers'][1]['task_priority'] = {'plan': 10}
        self.assertTrue(self.request(self.adapter(), task='plan')['ok'])
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_automatic_prefers_confirmed_local_unless_priority_or_failure_says_otherwise(self):
        local = self.config['providers'][1]
        local.update(base_url='http://127.0.0.1:1234/v1', cost_evidence='direct_local')
        adapter = self.adapter()
        decision = self.request(adapter)['route']['stage_telemetry']['automatic_selection']
        self.assertTrue(decision['direct_local'])
        self.assertEqual(self.calls[-1][0], 'b')
        self.config['providers'][0]['task_priority'] = {'plan': 0}
        self.assertEqual(self.request(adapter, task='plan')['route']['provider'], 'a')
        self.responses['b'] = UpstreamError(401)
        for _ in range(2):
            self.assertEqual(self.request(adapter)['route']['provider'], 'a')
        self.calls.clear()
        self.assertEqual(self.request(adapter)['route']['attempts'], 1)
        self.assertEqual([name for name, _ in self.calls], ['a'])
        self.assertNotIn('automatic_selection', self.calls[-1][1])

    def test_automatic_never_classifies_a_cloud_relay_as_direct_local(self):
        local = dict(self.config['providers'][0], base_url='http://127.0.0.1:11434/v1',
                     cost_evidence='direct_local')
        self.config['providers'] = [
            dict(local, model='gemma4:cloud'), dict(local, name='c', model='big:123b-cloud'),
            dict(local, name='d', kind='ollama_cloud'), dict(local, name='e', remote_host='https://ollama.com'),
        ]
        adapter = self.adapter()
        self.assertFalse(any(p['automatic_free_eligible'] for p in adapter.get_status()['providers']))
        self.assertFalse(self.request(adapter)['ok'])
        self.assertFalse(self.calls)

    def test_latency_tiebreaker_is_bounded_isolated_and_robust_to_outliers(self):
        adapter = self.adapter()
        a, b = self.config['providers']
        for ms in (1250, 1250, 1200):
            adapter.router._record(a, 'chat', 4, True, ms / 1000, 200)
        for ms in (150, 145):
            adapter.router._record(b, 'chat', 4, True, ms / 1000, 200)
        # No speed estimate for b until its third success.
        self.assertEqual(self.request(adapter)['route']['provider'], 'a')
        adapter.router._record(b, 'chat', 4, True, 40, 200)
        adapter.close()
        restored = self.adapter()
        route = self.request(restored)['route']
        self.assertEqual(route['provider'], 'b')
        decision = route['stage_telemetry']['automatic_selection']
        self.assertEqual(decision['median_ms'], 150.0)
        self.assertEqual(decision['task_outcomes'], 0)
        self.assertEqual(self.request(restored, task='plan')['route']['provider'], 'a')
        self.assertEqual(self.request(restored, generation={'max_tokens': 16})['route']['provider'], 'a')
        self.assertEqual(self.request(restored)['route']['provider'], 'b')
        for _ in range(32):
            restored.router._record(a, 'chat', 4, True, .25, 200)
        self.assertEqual(restored.router.db.execute(
            "SELECT count(*) FROM inference_attempt_window WHERE profile_id=? AND task='chat' AND workload=4",
            (route['profile_id'],)).fetchone()[0], 5)
        self.assertEqual(restored.router.db.execute(
            "SELECT max(n) FROM (SELECT count(*) AS n FROM inference_attempt_window GROUP BY profile_id,task,workload)"
        ).fetchone()[0], 24)
        restored.router.db.execute('UPDATE inference_attempt_window SET at=0')
        restored.router.db.commit()
        self.assertEqual(self.request(restored)['route']['provider'], 'a')

    def test_new_profile_and_different_tool_modality_never_inherit_attempt_history(self):
        for provider in self.config['providers']:
            provider['capabilities'] = ['text', 'tools']
        adapter = self.adapter()
        a = self.config['providers'][0]
        for _ in range(3):
            adapter.router._record(a, 'chat', 4, False, .1, 503)
        self.assertEqual(self.request(adapter)['route']['provider'], 'b')
        tool = {'type': 'function', 'function': {'name': 'offline'}}
        self.assertEqual(self.request(adapter, generation={'tools': [tool]})['route']['provider'], 'a')
        a['credential_revision'] = 2
        route = self.request(adapter)['route']
        self.assertEqual(route['provider'], 'a')
        self.assertEqual(route['stage_telemetry']['automatic_selection']['samples'], 0)

    def test_competing_ollama_models_prefer_one_already_loaded_without_swapping(self):
        for provider in self.config['providers']:
            provider.update(base_url='http://127.0.0.1:11434/v1', cost_evidence='direct_local')
        with Router(self.config, state=Path(self.tmp.name) / 'state.db') as router:
            with patch('backend.inference.router._probe_ollama_ps', return_value=['model-b']) as probe:
                ranked = router._automatic_candidates({'messages': []}, 'chat', False, 0,
                                                      time.monotonic() + 3, 4)
                probe.assert_called_once()
                self.assertLessEqual(probe.call_args.kwargs['timeout'], .15)
                self.assertEqual(ranked[0][0]['name'], 'b')
                self.assertTrue(ranked[0][1]['resident'])

    def test_fast_failed_tasks_cannot_outrank_a_slower_route_with_verified_success(self):
        adapter = self.adapter()
        for provider in self.config['providers']:
            for _ in range(5):
                route = adapter.route({'provider_name': provider['name'],
                                       'messages': [{'role': 'user', 'content': 'hello'}]})['route']
                adapter.record_outcome(route, 'chat', 'failed' if provider['name'] == 'a' else 'succeeded')
        for _ in range(10):
            adapter.router._record(self.config['providers'][0], 'chat', 4, True, .001, 200)
            adapter.router._record(self.config['providers'][1], 'chat', 4, True, 3, 200)
        chosen = self.request(adapter)['route']
        self.assertEqual(chosen['provider'], 'b')
        evidence = chosen['stage_telemetry']['automatic_selection']
        self.assertEqual(evidence['task_success_rate'], 1)
        self.assertEqual(evidence['task_failures'], 0)
        self.assertEqual(evidence['median_ms'], 3000.0)
        self.assertEqual(evidence['task_outcomes'], 5)

    def test_automatic_rechecks_free_policy_on_failover(self):
        adapter = self.adapter()
        def payment_change(provider, payload, timeout):
            self.calls.append(provider['name'])
            self.config['providers'][1]['billing_allowed'] = True
            raise UpstreamError(503)
        adapter.router.transport = payment_change
        self.assertFalse(self.request(adapter)['ok'])
        self.assertEqual(self.calls, ['a'])

    def test_automatic_auth_failure_can_try_next_route(self):
        for status in (401, 403):
            with self.subTest(status=status):
                self.calls.clear()
                self.responses['a'] = UpstreamError(status)
                self.assertTrue(self.request(self.adapter())['ok'])
                self.assertEqual([name for name, _ in self.calls], ['a', 'b'])

    def test_policy_and_payment_stop_automatic_fallback(self):
        for error in (UpstreamError(403, is_policy=True), UpstreamError(402)):
            self.calls.clear()
            self.responses['a'] = error
            self.assertEqual(self.request(self.adapter())['error']['code'], 'UPSTREAM_POLICY')
            self.assertEqual([name for name, _ in self.calls], ['a'])

    def test_attempt_limit_survives_auth_fallback(self):
        self.config['max_attempts'] = 1
        self.responses['a'] = UpstreamError(401)
        result = self.request(self.adapter())
        self.assertFalse(result['ok'])
        self.assertIs(result['error']['upstream_attempted'], True)
        self.assertEqual([name for name, _ in self.calls], ['a'])

    def test_real_worker_capacity_error_proves_no_upstream_inference(self):
        adapter = InferenceAdapter({'providers': []}, Path(self.tmp.name) / 'empty.db')
        self.addCleanup(adapter.close)
        result = self.request(adapter)
        self.assertEqual(result['error']['code'], 'NO_PROVIDER_AVAILABLE')
        self.assertIs(result['error']['upstream_attempted'], False)
        adapter.conversation_locks['default'] = 'busy-fixture'
        result = self.request(adapter)
        self.assertEqual(result['error']['code'], 'BUSY')
        self.assertIs(result['error']['upstream_attempted'], False)

    def test_unknown_proxy_identity_never_invents_responder(self):
        self.config['providers'][0].update(route_kind='proxy', model='automatic')
        route = self.request(self.adapter())['route']
        self.assertEqual(route['provider'], 'a')
        self.assertIsNone(route['model'])
        self.assertIsNone(route['responder_model'])
        self.assertEqual(route['identity'], 'unverified_profile')
        self.assertEqual(route['configured_model'], 'automatic')

    def test_proxy_echoing_selection_alias_is_not_an_actual_model_identity(self):
        self.config['providers'][0].update(route_kind='proxy', model='auto/quality')
        self.responses['a'] = {'model': 'auto/quality', 'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]}
        route = self.request(self.adapter())['route']
        self.assertIsNone(route['responder_model'])
        self.assertEqual(route['identity'], 'unverified_profile')

    def test_freellmapi_requires_explicit_endpoint_and_stays_unverified(self):
        with self.assertRaises(ValueError):
            provider_settings.endpoint('', 'freellmapi')
        adapter = self.adapter()
        provider_settings.save({'provider': 'freellmapi', 'name': 'gateway', 'model': 'auto',
                                'base_url': 'http://127.0.0.1:19001/v1'}, adapter,
                               Path(self.tmp.name) / 'providers.json')
        provider = adapter.config['providers'][-1]
        self.assertEqual(provider['route_kind'], 'proxy')
        self.assertEqual(provider['cost_evidence'], 'unknown')
        self.assertFalse(adapter.get_status()['providers'][-1]['automatic_free_eligible'])

    def test_reported_identity_and_outcomes_remain_separate_from_http_metrics(self):
        self.responses['a'] = {'model': 'actual-model', 'provider': 'actual-provider',
                               'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]}
        adapter = self.adapter()
        route = self.request(adapter, task='plan')['route']
        self.assertEqual(route['responder_model'], 'actual-model')
        self.assertEqual(route['responder_provider'], 'actual-provider')
        self.assertEqual(route['identity'], 'reported')
        adapter.record_outcome(route, 'plan', 'failed')
        adapter.record_outcome(route, 'plan', 'failed')
        metrics = adapter.record_outcome(route, 'plan', 'user_confirmed')
        self.assertEqual(metrics['failed'], 1)
        self.assertEqual(metrics['user_confirmed'], 1)
        self.assertEqual(adapter.get_status()['providers'][0]['metrics']['successes'], 1)
        with self.assertRaises(ValueError):
            adapter.record_outcome(route, 'chat', 'succeeded')
        with self.assertRaises(ValueError):
            adapter.record_outcome(dict(route, profile_id='forged'), 'plan', 'succeeded')

    def test_outcome_requires_the_original_stage_telemetry(self):
        adapter = self.adapter()
        route = self.request(adapter, task='plan')['route']
        tampered = copy.deepcopy(route)
        tampered['stage_telemetry']['inference_ms'] += 1
        with self.assertRaisesRegex(ValueError, 'does not match its route receipt'):
            adapter.record_outcome(tampered, 'plan', 'succeeded')
        self.assertEqual(adapter.router.db.execute('SELECT COUNT(*) FROM task_outcomes').fetchone()[0], 0)
        self.assertEqual(adapter.record_outcome(route, 'plan', 'succeeded')['succeeded'], 1)

    def test_sensitive_unknown_reported_names_are_not_retained_in_manual_or_automatic_routes(self):
        canaries = ('PRIVATE_MODEL_ROUTE_CANARY', 'PRIVATE_PROVIDER_ROUTE_CANARY')
        self.responses['a'] = {'model': canaries[0], 'provider': canaries[1],
                               'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]}
        for kind in ('direct', 'proxy'):
            for mode in ('manual', 'automatic_free'):
                with self.subTest(route_kind=kind, selection_mode=mode):
                    self.config['providers'] = [dict(self.provider('a'), route_kind=kind, allow_sensitive=True)]
                    adapter = self.adapter()
                    try:
                        result = adapter.route({'messages': [{'role': 'user', 'content': 'synthetic context'}],
                            'task': 'plan', 'selection_mode': mode, 'provider_name': 'a', 'model': 'model-a',
                            'sensitivity': 'approved_sensitive'})
                        self.assertTrue(result['ok'], result)
                        route = result['route']
                        self.assert_no_durable_route_canaries(adapter, canaries)
                        self.assertEqual(route['provider'], 'a')
                        self.assertEqual(route['configured_model'], 'model-a')
                        self.assertEqual(route['model'], 'model-a' if mode == 'manual' else None)
                        self.assertIsNone(route['responder_model'])
                        self.assertIsNone(route['responder_provider'])
                        self.assertEqual(route['identity'], 'unverified_profile')
                        self.assertEqual(route['attribution_id'], route['profile_id'])
                        self.assertEqual((route['attempts'], route['upstream_attempts'], route['attempt_budget_used']), (1, 1, 1))
                        stored = adapter.router.db.execute('SELECT metadata FROM inference_routes WHERE route_id=?',
                                                           (route['route_id'],)).fetchone()
                        self.assertEqual(json.loads(stored[0]), route)
                        self.assertGreaterEqual(adapter.record_outcome(route, 'plan', 'succeeded')['succeeded'], 1)
                    finally:
                        adapter.close()

    def test_sensitive_exact_configured_names_are_preserved_except_proxy_model_alias(self):
        self.responses['a'] = {'model': 'model-a', 'provider': 'a',
                               'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]}
        for kind in ('direct', 'proxy'):
            for mode in ('manual', 'automatic_free'):
                with self.subTest(route_kind=kind, selection_mode=mode):
                    self.config['providers'] = [dict(self.provider('a'), route_kind=kind, allow_sensitive=True)]
                    adapter = self.adapter()
                    try:
                        result = adapter.route({'messages': [{'role': 'user', 'content': 'synthetic context'}],
                            'task': 'plan', 'selection_mode': mode, 'provider_name': 'a', 'model': 'model-a',
                            'sensitivity': 'approved_sensitive'})
                        self.assertTrue(result['ok'], result)
                        route = result['route']
                        expected_model = 'model-a' if kind == 'direct' else None
                        self.assertEqual(route['responder_model'], expected_model)
                        self.assertEqual(route['responder_provider'], 'a')
                        self.assertEqual(route['model'], 'model-a' if mode == 'manual' else expected_model)
                        self.assertEqual(route['identity'], 'reported' if kind == 'direct' else 'unverified_profile')
                        self.assertGreaterEqual(adapter.record_outcome(route, 'plan', 'succeeded')['succeeded'], 1)
                    finally:
                        adapter.close()

    def test_sensitive_cancellation_after_real_route_insert_retains_no_reported_canaries(self):
        canaries = ('PRIVATE_CANCEL_MODEL_CANARY', 'PRIVATE_CANCEL_PROVIDER_CANARY')
        self.config['providers'] = [dict(self.provider('a'), allow_sensitive=True)]
        self.responses['a'] = {'model': canaries[0], 'provider': canaries[1],
                               'choices': [{'message': {'role': 'assistant', 'content': 'discarded synthetic answer'}}]}
        adapter = self.adapter()
        event, captured = threading.Event(), []
        original = adapter.router._route_metadata
        def cancel_after_insert(*args, **kwargs):
            route = original(*args, **kwargs)
            captured.append(route)
            event.set()
            return route
        with patch.object(adapter.router, '_route_metadata', side_effect=cancel_after_insert):
            result = adapter.route({'request_id': 'sensitive-late-cancel',
                'messages': [{'role': 'user', 'content': 'synthetic context'}], 'task': 'plan',
                'selection_mode': 'automatic_free', 'sensitivity': 'approved_sensitive'}, cancel_event=event)
        self.assertTrue(event.is_set())
        self.assertEqual(len(captured), 1)
        self.assertEqual(result['error']['code'], 'CANCELLED')
        self.assertNotIn('message', result)
        self.assertEqual(adapter.router.db.execute('SELECT count(*) FROM inference_routes').fetchone()[0], 1)
        self.assert_no_durable_route_canaries(adapter, canaries)
        self.assertEqual(adapter.router.db.execute('SELECT count(*) FROM task_outcomes').fetchone()[0], 0)

    def test_direct_router_sensitive_input_is_sanitized_and_invalid_types_never_dispatch(self):
        canaries = ('PRIVATE_DIRECT_MODEL_CANARY', 'PRIVATE_DIRECT_PROVIDER_CANARY')
        provider = dict(self.provider('a'), allow_sensitive=True)
        self.config['providers'] = [provider]
        response = {'model': canaries[0], 'provider': canaries[1],
                    'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]}
        self.responses['a'] = response
        adapter = self.adapter()
        request = {'messages': [{'role': 'user', 'content': 'synthetic context'}],
                   'axx_task': 'plan', 'selection_mode': 'automatic_free'}
        for value in (1, 'sensitive'):
            with self.subTest(axx_sensitive=value), self.assertRaisesRegex(RequestError, 'axx_sensitive must be boolean'):
                adapter.router.chat(dict(request, axx_sensitive=value))
        self.assertEqual(self.calls, [])
        self.assertEqual(adapter.router.db.execute('SELECT count(*) FROM inference_routes').fetchone()[0], 0)
        result = adapter.router.chat(dict(request, axx_sensitive=True))
        self.assert_no_durable_route_canaries(adapter, canaries)
        self.assertIsNone(result['axx_router']['responder_model'])
        self.assertIsNone(result['axx_router']['responder_provider'])
        self.assertIsNone(result['axx_router']['model'])

    def test_observed_ranking_requires_five_real_task_outcomes(self):
        adapter = self.adapter()
        for _ in range(4):
            route = self.request(adapter)['route']
            self.assertEqual(route['provider'], 'a')
            adapter.record_outcome(route, 'chat', 'failed')
        route = self.request(adapter)['route']
        self.assertEqual(route['provider'], 'a')
        adapter.record_outcome(route, 'chat', 'failed')
        self.assertEqual(self.request(adapter)['route']['provider'], 'b')

    def test_invalid_selection_and_metadata_are_typed(self):
        adapter = self.adapter()
        result = adapter.route({'selection_mode': True, 'messages': [{'role': 'user', 'content': 'hello'}]})
        self.assertEqual(result['error']['code'], 'INVALID_REQUEST')
        for field, value in [('cost_evidence', True), ('route_kind', []), ('context_window', True),
                             ('task_priority', {'chat': True}), ('task_priority', {'bogus': 1})]:
            config = copy.deepcopy(self.config)
            config['providers'][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                Router._validate_config(None, config)

    def test_explicit_gemini_model_is_never_replaced_on_save_or_dispatch(self):
        from backend.inference.router import _prepare_http_request
        adapter = self.adapter()
        provider_settings.save({'provider': 'gemini', 'name': 'gemini', 'model': 'models/gemini-2.5-flash'},
                               adapter, Path(self.tmp.name) / 'providers.json')
        provider = adapter.config['providers'][-1]
        self.assertEqual(provider['model'], 'gemini-2.5-flash')
        request = _prepare_http_request(provider, {'model': provider['model'], 'messages': []})
        self.assertEqual(json.loads(request[3])['model'], provider['model'])

    def test_provider_edits_preserve_account_limits_and_metadata(self):
        adapter = self.adapter()
        adapter.config['providers'][0].update(quota_scope_id='account', scope_limit=7, daily_attempt_limit=8,
                                              task_priority={'plan': 4})
        provider_settings.save({'provider': 'custom', 'name': 'a', 'model': 'model-a',
                                'base_url': 'https://a.example/v1'}, adapter, Path(self.tmp.name) / 'providers.json')
        provider = adapter.config['providers'][0]
        self.assertEqual(provider['quota_scope_id'], 'account')
        self.assertEqual(provider['scope_limit'], 7)
        self.assertEqual(provider['daily_attempt_limit'], 8)
        self.assertEqual(provider['cost_evidence'], 'free_tier')
        self.assertEqual(provider['task_priority'], {'plan': 4})
        public = provider_settings.public_entries(adapter.config)[0]
        self.assertEqual(public['context_window'], 32768)
        self.assertNotIn('api_key_env', public)

    def test_saved_local_proxy_is_not_automatic_by_address(self):
        adapter = self.adapter()
        provider_settings.save({'provider': 'compat', 'name': 'proxy', 'model': 'auto'}, adapter,
                               Path(self.tmp.name) / 'providers.json')
        provider = adapter.config['providers'][-1]
        self.assertEqual(provider['cost_evidence'], 'unknown')
        self.assertEqual(provider['route_kind'], 'unknown')

    def test_disabled_missing_key_and_shared_quota_are_filtered_before_ranking(self):
        self.config['providers'] += [self.provider('c'), self.provider('d')]
        self.config['providers'][0]['enabled'] = False
        self.config['providers'][1]['api_key_env'] = 'MISSING_AUTO_TEST_KEY'
        self.config['providers'][2].update(quota_scope_id='shared', scope_limit=1)
        self.config['providers'][3].update(quota_scope_id='shared', scope_limit=1)
        adapter = self.adapter()
        self.assertTrue(self.request(adapter)['ok'])
        self.assertFalse(self.request(adapter)['ok'])
        self.assertEqual([name for name, _ in self.calls], ['c'])
        self.assertFalse(any(p['automatic_free_eligible'] for p in adapter.get_status()['providers']))

    def test_image_context_budget_and_declared_tasks_are_required(self):
        self.config['providers'][0].update(capabilities=['text', 'vision'])
        self.config['providers'][1].update(capabilities=['text', 'vision'], image_context_tokens=8192, tasks=['vision'], max_output_tokens=800)
        adapter = self.adapter()
        request = {'selection_mode': 'automatic_free', 'task': 'vision', 'messages': [
            {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,aaaa'}}]}]}
        result = adapter.route(request)
        self.assertTrue(result['ok'], result)
        self.assertEqual([name for name, _ in self.calls], ['b'])
        self.assertEqual(self.calls[-1][1]['max_tokens'], 512)
        result = adapter.route({**request, 'generation': {'max_tokens': 1024}})
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.calls[-1][1]['max_tokens'], 800)
        self.assertEqual([name for name, _ in self.calls], ['b', 'b'])

    def test_reasoning_model_that_spends_the_target_thinking_gets_one_roomier_retry(self):
        reasoning = self.provider('r')
        reasoning.update(capabilities=['text', 'vision'], image_context_tokens=8192, tasks=['vision'], max_output_tokens=8192)
        self.config['providers'] = [reasoning]
        empty = {'choices': [{'message': {'role': 'assistant', 'content': ''}, 'finish_reason': 'length'}]}
        full = {'choices': [{'message': {'role': 'assistant', 'content': 'a red square'}, 'finish_reason': 'stop'}]}
        adapter = self.adapter()
        transport = adapter.router.transport
        def thinking(provider, payload, timeout):
            self.calls.append((provider['name'], dict(payload)))
            return copy.deepcopy(full if payload['max_tokens'] >= 4096 else empty)
        adapter.router.transport = thinking
        result = adapter.route({'selection_mode': 'automatic_free', 'task': 'vision', 'messages': [
            {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,aaaa'}}]}]})
        self.assertTrue(result['ok'], result)
        self.assertEqual([payload['max_tokens'] for _, payload in self.calls], [512, 4096])

    def test_a_model_that_stops_without_a_word_is_asked_once_more(self):
        self.config['providers'] = [self.provider('r')]
        adapter = self.adapter()
        silent = {'choices': [{'message': {'role': 'assistant', 'content': ''}, 'finish_reason': 'stop'}]}
        spoken = {'choices': [{'message': {'role': 'assistant', 'content': 'listo'}, 'finish_reason': 'stop'}]}
        def transport(provider, payload, timeout):
            self.calls.append((provider['name'], dict(payload)))
            return copy.deepcopy(silent if len(self.calls) == 1 else spoken)
        adapter.router.transport = transport
        result = self.request(adapter)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['message']['content'], 'listo')
        self.assertEqual([len(payload['messages']) for _, payload in self.calls], [1, 2])
        self.calls.clear(); spoken['choices'][0]['message']['content'] = ''
        self.assertFalse(self.request(adapter, upstream_attempt_budget=2)['ok'])
        self.assertEqual(len(self.calls), 2)

    def test_explicit_budget_is_not_expanded_after_a_length_stop(self):
        self.config['providers'] = [self.provider('r', max_output_tokens=8192)]
        self.responses['r'] = {'choices': [{'message': {'role': 'assistant', 'content': ''}, 'finish_reason': 'length'}]}
        result = self.request(self.adapter(), generation={'max_tokens': 300})
        self.assertFalse(result['ok'])
        self.assertTrue(self.calls)
        self.assertTrue(all(payload.get('max_tokens') == 300 for _, payload in self.calls), self.calls)

    def test_tool_capabilities_and_context_include_tool_definitions(self):
        self.config['providers'][1]['capabilities'] = ['text', 'tools']
        adapter = self.adapter()
        result = self.request(adapter, task='parameters', generation={'tools': [
            {'type': 'function', 'function': {'name': 'offline', 'parameters': {'type': 'object'}}}]})
        self.assertTrue(result['ok'], result)
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_outcomes_persist_and_unverified_proxy_is_profile_attributed(self):
        adapter = self.adapter()
        route = self.request(adapter, task='repair')['route']
        self.assertEqual(route['attribution_id'], route['profile_id'])
        adapter.record_outcome(route, 'repair', 'succeeded')
        adapter.close()
        restored = self.adapter()
        counts = restored.record_outcome(route, 'repair', 'user_rejected')
        self.assertEqual(counts['succeeded'], 1)
        self.assertEqual(counts['user_rejected'], 1)
        for invalid in (None, 1, {}, 'http_success'):
            with self.assertRaises(ValueError):
                restored.record_outcome(route, 'repair', invalid)

    def test_new_model_does_not_inherit_cost_context_or_task_evidence(self):
        adapter = self.adapter()
        path = Path(self.tmp.name) / 'providers.json'
        provider_settings.save({'provider': 'custom', 'name': 'a', 'model': 'different',
                                'base_url': 'https://a.example/v1'}, adapter, path)
        provider = adapter.config['providers'][0]
        self.assertEqual(provider['cost_evidence'], 'unknown')
        self.assertNotIn('context_window', provider)
        self.assertEqual(provider['capabilities'], ['text'])
        self.assertFalse(adapter.get_status()['providers'][0]['automatic_free_eligible'])

    def test_invalid_provider_boolean_does_not_mutate_saved_configuration(self):
        adapter = self.adapter()
        before = copy.deepcopy(adapter.config)
        for field in ('enabled', 'free_confirmed', 'billing_allowed'):
            with self.assertRaises(ValueError):
                provider_settings.save({'provider': 'custom', 'name': 'a', 'model': 'model-a',
                                        'base_url': 'https://a.example/v1', field: 'true'}, adapter,
                                       Path(self.tmp.name) / 'providers.json')
        self.assertEqual(adapter.config, before)

    def test_actual_worker_persists_automatic_route_receipt_for_host_outcome(self):
        observed = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                response = json.dumps({'model': 'local-fixture', 'choices': [
                    {'message': {'role': 'assistant', 'content': 'local fixture response'}}]}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(response)
        server = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.config['providers'] = [dict(self.config['providers'][0], cost_evidence='direct_local',
                                         base_url=f'http://127.0.0.1:{server.server_port}/v1')]
        adapter = InferenceAdapter(self.config, Path(self.tmp.name) / 'worker.db')
        self.addCleanup(adapter.close)
        result = self.request(adapter, task='plan')
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['route']['responder_model'], 'local-fixture')
        self.assertNotIn('selection_mode', observed[0])
        self.assertEqual(adapter.record_outcome(result['route'], 'plan', 'succeeded')['succeeded'], 1)

    def test_gateway_routed_header_reports_real_responder_not_profile_alias(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({'model': 'auto:axx_plan', 'choices': [
            {'message': {'role': 'assistant', 'content': 'ok'}}]}).encode()
        response.__enter__.return_value.headers = {'X-Routed-Via': 'provider/model%2Factual'}
        with patch('backend.inference.router.urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = response
            result = http_transport(dict(self.config['providers'][0], kind='freellmapi'),
                                    {'messages': [{'role': 'user', 'content': 'hello'}]}, 1)
        self.assertEqual(result['model'], 'model/actual')
        self.assertEqual(result['provider'], 'provider')

    def gateway(self, limit=3):
        self.config['providers'][0].update(kind='freellmapi', route_kind='proxy', model='auto:axx_chat',
                                          gateway_profile_verified=True, gateway_attempt_limit=limit,
                                          gateway_free_model_ids=[1], gateway_timeout_ms=20000)

    def test_gateway_attempt_bound_uses_remaining_global_budget(self):
        self.gateway()
        self.responses['a'] = UpstreamError(503)
        with patch('backend.inference.freellmapi.verify_provider', return_value={'gateway_attempt_limit': 3}) as verify:
            result = self.request(self.adapter())
        self.assertFalse(result['ok'])
        self.assertEqual([name for name, _ in self.calls], ['a'])
        verify.assert_called_once()

    def test_bounded_gateway_failure_falls_back_to_next_verified_gateway(self):
        self.gateway(limit=1)
        self.config['providers'][1].update(kind='freellmapi',route_kind='proxy',model='auto:axx_chat',
            gateway_profile_verified=True,gateway_attempt_limit=1,gateway_free_model_ids=[2])
        self.responses['a']=UpstreamError(503)
        with patch('backend.inference.freellmapi.verify_provider',return_value={'gateway_attempt_limit':1}):
            result=self.request(self.adapter())
        self.assertTrue(result['ok'],result)
        self.assertEqual([name for name,_ in self.calls],['a','b'])
        self.assertEqual(result['route']['attempt_budget_used'],2)

    def test_gateway_live_policy_failure_blocks_traffic_and_uses_other_eligible_route(self):
        self.gateway()
        with patch('backend.inference.freellmapi.verify_provider', side_effect=ValueError('profile changed')):
            result = self.request(self.adapter())
        self.assertTrue(result['ok'], result)
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_gateway_over_budget_is_filtered_and_unverified_flags_cannot_enable_it(self):
        self.gateway(limit=4)
        with patch('backend.inference.freellmapi.verify_provider', return_value={'gateway_attempt_limit': 4}):
            result = self.request(self.adapter())
        self.assertTrue(result['ok'])
        self.assertEqual([name for name, _ in self.calls], ['b'])
        self.calls.clear()
        self.config['providers'][0]['gateway_profile_verified'] = False
        with patch('backend.inference.freellmapi.verify_provider') as verify:
            self.assertTrue(self.request(self.adapter())['ok'])
            verify.assert_not_called()

    def test_gateway_cannot_follow_prior_attempt_when_remaining_budget_is_insufficient(self):
        self.gateway()
        self.config['providers'].reverse()
        self.responses['b'] = UpstreamError(401)
        with patch('backend.inference.freellmapi.verify_provider', return_value={'gateway_attempt_limit': 3}):
            result = self.request(self.adapter())
        self.assertFalse(result['ok'])
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_gateway_route_distinguishes_outer_attempts_from_reserved_downstream_budget(self):
        self.gateway()
        with patch('backend.inference.freellmapi.verify_provider', return_value={'gateway_attempt_limit': 3}):
            route = self.request(self.adapter())['route']
        self.assertEqual(route['attempts'], 1)
        self.assertEqual(route['attempt_budget_used'], 3)

    def test_gateway_save_uses_live_verified_metadata_not_browser_flags(self):
        adapter = self.adapter()
        with patch('backend.inference.freellmapi.configure_gateway_credentials', return_value='AXX_API_DASHBOARD'), \
                patch('backend.inference.freellmapi.verify_provider', return_value={
                    'gateway_profile_verified': True, 'gateway_attempt_limit': 3, 'gateway_timeout_ms': 20000,
                    'context_window': 4096, 'capabilities': ['text']}):
            provider_settings.save({'provider': 'freellmapi', 'name': 'gateway', 'model': 'auto:axx_chat',
                                    'base_url': 'http://127.0.0.1:19001/v1', 'cost_evidence': 'free_tier',
                                    'free_confirmed': True, 'gateway_free_model_ids': [1],
                                    'gateway_attempt_limit': 1, 'gateway_dashboard_env': 'ATTACKER_CHOSEN_ENV'},
                                   adapter, Path(self.tmp.name) / 'providers.json')
        entry = adapter.config['providers'][-1]
        self.assertEqual(entry['gateway_attempt_limit'], 3)
        self.assertEqual(entry['gateway_dashboard_env'], 'AXX_API_DASHBOARD')
        self.assertNotIn('gateway_dashboard_env', provider_settings.public_entries(adapter.config)[-1])

    def test_gateway_local_address_does_not_replace_required_inference_key(self):
        self.gateway()
        self.config['providers'][0].update(base_url='http://127.0.0.1:19001/v1', api_key_env='MISSING_GATEWAY_KEY')
        adapter = self.adapter()
        self.assertEqual(adapter.get_status()['providers'][0]['state'], 'missing_key')
        with patch('backend.inference.freellmapi.verify_provider') as verify:
            self.assertTrue(self.request(adapter)['ok'])
            verify.assert_not_called()
        self.assertEqual([name for name, _ in self.calls], ['b'])

    def test_gateway_discovery_uses_filtered_catalog_helper(self):
        body = {'provider': 'freellmapi', 'base_url': 'http://127.0.0.1:19001/v1'}
        with patch('backend.inference.freellmapi.discover', return_value={'models': ['ready-model']}) as discover:
            self.assertEqual(provider_settings.discover(body, self.config), {'models': ['ready-model']})
            discover.assert_called_once_with(body, self.config)


if __name__ == '__main__':
    unittest.main()
