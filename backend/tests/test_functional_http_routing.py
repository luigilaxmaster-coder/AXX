"""Real AXX HTTP/SQLite routing with an inert, controlled upstream transport."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.agents.syndicate import provision
from backend.inference.router import UpstreamError
from backend.tests.test_acts_inference import _Server, act_spec, provider


class FunctionalHttpRoutingTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', {'AXX_TEST_NO_KEY': 'offline-fixture-only'}))
        cloud = {**provider('cloud', 'https://cloud.example/v1', 'cloud-model'), 'kind': 'ollama_cloud',
                 'auth_optional': True, 'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision'],
                 'context_window': 65536, 'image_context_tokens': 4096}
        local = {**provider('local', 'http://127.0.0.1:11434/v1', 'local-model'), 'kind': 'ollama', 'auth_optional': True}
        self.server = _Server(root, [cloud, local])
        self.addCleanup(self.server.close)
        self.server.rt.flags.set_flag('agent_profiles_v1', True, reason='isolated routing contract')
        self.server.rt.intelligence_profile.save({'primary_provider': 'local', 'primary_model': 'local-model',
                                                 'budget_mode': 'authorized', 'preference': 'economy'}, self.server.adapter.config)
        provision(self.server.rt.registry, self.server.adapter.config)
        self.calls = []
        self.fail_cloud = False
        def transport(connection, payload, timeout):
            self.calls.append(connection['name'])
            if self.fail_cloud and connection['name'] == 'cloud':
                raise UpstreamError(503, message='Controlled cloud failure')
            return {'model': payload['model'], 'choices': [{'message': {'role': 'assistant', 'content': 'controlled answer'},
                                                          'finish_reason': 'stop'}]}
        self.server.adapter.router.transport = transport

    def test_failed_cloud_act_never_reintroduces_local_through_fresh_http_candidates(self):
        self.fail_cloud = True
        code, result = self.server.api.request('POST', '/axx-api/chat', {
            'act_id': 'syndicate-atlas', 'messages': [{'role': 'user', 'content': 'Synthetic cloud-only task'}],
            'request_id': 'cloud-only-http-contract'})
        self.assertGreaterEqual(code, 400, result)
        self.assertTrue(self.calls)
        self.assertEqual(set(self.calls), {'cloud'})

    def test_team_helpers_resolve_and_revalidate_with_real_cloud_configuration(self):
        from types import SimpleNamespace
        from backend.agents.http_api import EvolutionHTTP
        api = EvolutionHTTP.__new__(EvolutionHTTP)
        api.rt = self.server.rt
        api.handler = SimpleNamespace(adapter=self.server.adapter)
        act = api._resolve_act('syndicate-atlas')
        self.assertEqual(act['provider_name'], 'cloud')
        result, receipt = api._infer_act(act, {'messages': [{'role': 'user', 'content': 'Owned team task'}],
            'generation': {'max_tokens': 100}, 'task': 'chat', 'request_id': 'team-helper-cloud-contract'}, None)
        self.assertTrue(result['ok'], result)
        self.assertTrue(receipt['model_verified'], receipt)
        self.assertEqual(self.calls, ['cloud'])

    def test_image_without_explicit_task_is_routed_as_vision_and_preserved(self):
        request = {'provider': 'bridge', 'selection_mode': 'automatic_free', 'allow_fallback': False, 'request_id': 'image-http-contract',
                   'messages': [{'role': 'user', 'content': [
                       {'type': 'text', 'text': 'Owned synthetic image'},
                       {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AA=='}}]}]}
        with patch.object(self.server.adapter, 'route', wraps=self.server.adapter.route) as route:
            code, result = self.server.api.request('POST', '/axx-api/chat', request)
        self.assertEqual(code, 200, result)
        self.assertEqual(self.calls, ['cloud'])
        routed = route.call_args.args[0]
        self.assertEqual(routed['task'], 'vision')
        self.assertEqual(routed['messages'][-1]['content'][1]['type'], 'image_url')

    def test_automatic_chat_honors_authorized_cloud_profile_without_weakening_free_router(self):
        self.server.rt.intelligence_profile.save({'primary_provider': 'cloud', 'primary_model': 'cloud-model'},
                                                self.server.adapter.config)
        code, result = self.server.api.request('POST', '/axx-api/chat', {
            'provider': 'bridge', 'selection_mode': 'automatic_free', 'allow_fallback': False,
            'model': 'obsolete-local-pin', 'provider_name': 'local', 'request_id': 'automatic-owner-http-contract',
            'messages': [{'role': 'user', 'content': 'Owned synthetic chat'}]})
        self.assertEqual(code, 200, result)
        self.assertEqual(self.calls, ['cloud'])
        self.assertEqual(result['axx_router']['selection_policy'], 'owner_unified_profile')

    def test_translation_endpoint_uses_authorized_primary_chat_connection(self):
        self.server.rt.intelligence_profile.save({'primary_provider': 'cloud', 'primary_model': 'cloud-model'},
                                                self.server.adapter.config)
        code, result = self.server.api.request('POST', '/axx-api/translate', {
            'text': 'Owned synthetic translation', 'source_lang': 'en', 'target_lang': 'es',
            'selection_mode': 'automatic_free', 'request_id': 'translation-http-contract'})
        self.assertEqual(code, 200, result)
        self.assertEqual(result['translated_text'], 'controlled answer')
        self.assertEqual(self.calls, ['cloud'])

    def test_explicit_no_fallback_act_is_not_silently_rerouted(self):
        self.fail_cloud = True
        spec = act_spec('personal-explicit', 'Personal', 'Core', 'cloud', 'cloud-model')
        spec['intelligence'].update(inherit_global=False, fallback='none')
        self.server.rt.registry.create_profile(spec)
        code, result = self.server.api.request('POST', '/axx-api/chat', {
            'act_id': 'personal-explicit', 'messages': [{'role': 'user', 'content': 'Synthetic strict route'}],
            'request_id': 'no-fallback-http-contract'})
        self.assertGreaterEqual(code, 400, result)
        self.assertTrue(self.calls)
        self.assertEqual(set(self.calls), {'cloud'})
