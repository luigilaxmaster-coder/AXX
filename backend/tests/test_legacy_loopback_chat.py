"""Legacy IPv6 CSP bridge: bounded request-only configuration, no inference/OS.

All model workers, HTTP upstreams and providers are fixtures.
"""
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

from backend.inference.adapter import InferenceAdapter, legacy_local_provider, worker_environment
from backend.inference import provider_settings, router


CONNECTION = {'kind': 'ollama', 'base_url': 'http://[::1]:11434'}
RESPONSE = {'ok': True, 'result': {'choices': [{'message': {'role': 'assistant', 'content': 'fixture'},
                                              'finish_reason': 'stop'}]}}


class LegacyLoopbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.adapter = InferenceAdapter({'allow_paid': False, 'providers': []}, Path(self.temp.name) / 'state.db')
        self.addCleanup(self.adapter.close)
        self.request = {'request_id': 'legacy-test', 'conversation_id': 'legacy', 'model': 'fixture-model',
                        'messages': [{'role': 'user', 'content': 'fixture'}], 'selection_mode': 'manual'}

    def test_only_literal_loopback_or_localhost_origin_is_accepted(self):
        for origin in ('http://[::1]:11434', 'https://[::1]:1234/', 'http://127.0.0.2:1234', 'http://localhost'):
            with self.subTest(origin=origin):
                provider = legacy_local_provider({'kind': 'compat', 'base_url': origin}, 'model', {})
                self.assertTrue(provider['base_url'].endswith('/v1'))
                self.assertTrue(provider['legacy_loopback'])
        for origin in ('http://192.168.1.1', 'http://example.com', 'https://example.com', 'http://0.0.0.0',
                       'file:///etc/passwd', 'http://localhost.evil', 'http://127.1', 'http://[::]',
                       'http://u:p@[::1]', 'http://[::1]/v1', 'http://[::1]/%2e', 'http://[::1]?x',
                       'http://[::1]#', 'http://[::1]:0', 'http://[::1]:65536', 'http://[::1]:',
                       'http://[::1]\\evil', 'http://[::1]\n'):
            with self.subTest(origin=origin), self.assertRaises((ValueError, router.RequestError)):
                legacy_local_provider({'kind': 'ollama', 'base_url': origin}, 'model', {})
        for value in (None, [], {'kind': 'openai', 'base_url': 'http://[::1]'},
                      {**CONNECTION, 'api_key': 'rejected'}):
            with self.subTest(value=value), self.assertRaises(router.RequestError):
                legacy_local_provider(value, 'model', {})

    def test_worker_receives_single_ephemeral_route_without_mutating_config_or_credentials(self):
        before = copy.deepcopy(self.adapter.config)
        with patch.object(self.adapter, '_worker_result', return_value=RESPONSE) as worker:
            result = self.adapter.route(self.request, legacy_local=CONNECTION)
        self.assertTrue(result['ok'], result)
        active, request, config = worker.call_args.args
        self.assertEqual(active.request_id, 'legacy-test')
        self.assertEqual(config['max_attempts'], 1)
        self.assertEqual(len(config['providers']), 1)
        provider = config['providers'][0]
        self.assertEqual(provider['base_url'], 'http://[::1]:11434/v1')
        self.assertEqual(request['provider_name'], provider['name'])
        self.assertEqual(self.adapter.config, before)
        self.assertNotIn('provider_name', self.request)
        with patch.dict(os.environ, {provider['api_key_env']: 'must-not-enter-worker'}):
            self.assertNotIn(provider['api_key_env'], worker_environment(config, request))

    def test_budget_gate_observes_exact_ephemeral_route_and_existing_limits_are_preserved(self):
        gate = SimpleNamespace(reserve=Mock(return_value=None), delivered=Mock(), settle=Mock(return_value=None), close=Mock())
        self.adapter.cost_gate = gate
        with patch.object(self.adapter, '_worker_result', return_value=RESPONSE):
            result = self.adapter.route(self.request, legacy_local=CONNECTION)
        self.assertTrue(result['ok'], result)
        self.assertTrue(gate.reserve.call_args.args[1]['legacy_loopback'])
        gate.settle.assert_called_once()
        saved = legacy_local_provider(CONNECTION, 'fixture-model', {})
        saved.update(name='existing-local', daily_attempt_limit=37, scope_limit=12, quota_scope_id='existing-scope')
        before = copy.deepcopy(saved)
        resolved = legacy_local_provider(CONNECTION, 'fixture-model', {'providers': [saved]})
        for key in ('name', 'daily_attempt_limit', 'scope_limit', 'quota_scope_id'):
            self.assertEqual(resolved[key], saved[key])
        self.assertEqual(saved, before)

    def test_cancellation_and_forbidden_tools_do_not_dispatch_worker(self):
        cancelled = threading.Event()
        cancelled.set()
        with patch.object(self.adapter, '_worker_result') as worker:
            result = self.adapter.route(self.request, legacy_local=CONNECTION, cancel_event=cancelled)
            self.assertEqual(result['error']['code'], 'CANCELLED')
            for extra in ({'selection_mode': 'automatic_free'}, {'generation': {'tools': [{}]}},
                          {'provider_name': 'cloud'}):
                result = self.adapter.route({**self.request, **extra}, legacy_local=CONNECTION)
                self.assertEqual(result['error']['code'], 'INVALID_REQUEST')
            worker.assert_not_called()

    def test_ipv6_https_transport_disables_proxies_redirects_and_authorization(self):
        provider = legacy_local_provider({'kind': 'compat', 'base_url': 'https://[::1]:1234'}, 'model', {})
        response = io.BytesIO(json.dumps(RESPONSE['result']).encode())
        response.status = 200
        with patch.dict(os.environ, {provider['api_key_env']: 'never-send'}), \
             patch('backend.inference.router.urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            router.http_transport(provider, {'messages': self.request['messages']}, 1)
        handlers = build.call_args.args
        self.assertTrue(any(isinstance(h, router.NoRedirect) for h in handlers))
        self.assertTrue(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in handlers))
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, 'https://[::1]:1234/v1/chat/completions')
        self.assertNotIn('authorization', {k.lower() for k in request.headers})
        self.assertIsNone(router.NoRedirect().redirect_request(request, None, 302, 'Moved', {}, 'https://example.com'))

    def test_discovery_uses_existing_parser_without_proxy_or_saved_key(self):
        response = io.BytesIO(b'{"models":[{"name":"fixture-model"}]}')
        with patch('backend.inference.provider_settings.urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            value = provider_settings.discover({'provider': 'ollama', 'base_url': 'http://[::1]:11434/v1'}, {}, loopback_only=True)
        self.assertEqual(value, {'models': ['fixture-model']})
        self.assertTrue(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies == {} for h in build.call_args.args))
        self.assertEqual(build.return_value.open.call_args.args[0].full_url, 'http://[::1]:11434/api/tags')


class LegacyLoopbackHTTPTests(unittest.TestCase):
    def setUp(self):
        from backend.tests.test_evolution3_full_functional_audit import _HttpTestClient, _start_bound_server, _stop_bound_server
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        services = _start_bound_server(root / 'state.db', root / 'runtime')
        self.addCleanup(_stop_bound_server, *services)
        self.server, self.chats = services[:2]
        self.adapter = InferenceAdapter({'allow_paid': False, 'providers': []}, root / 'inference.db')
        self.addCleanup(self.adapter.close)
        self.server.RequestHandlerClass.adapter = self.adapter
        self.api = _HttpTestClient(self.server.server_port, self.server.host_token)
        self.chat = self.chats.mutate('create', {})
        binding = self.server.evolution_runtime.event_hub.capture_context(self.chat['id'])
        self.body = {'legacy_local': CONNECTION, 'provider': 'ollama', 'model': 'fixture-model',
                     'selection_mode': 'manual', 'allow_fallback': False,
                     'memory_scope': binding['memory_scope'], 'conversation_id': self.chats.get(self.chat['id'])['context_id'],
                     'messages': [{'role': 'user', 'content': '¿Cuál es el resultado de esta lectura?'}]}

    def test_existing_chat_handler_passes_ephemeral_config_without_saving_provider(self):
        before = copy.deepcopy(self.adapter.config)
        with patch.object(self.adapter, '_worker_result', return_value=RESPONSE) as worker:
            status, body = self.api.request('POST', '/axx-api/chat', self.body)
        self.assertEqual(status, 200, body)
        self.assertEqual(body['choices'][0]['message']['content'], 'fixture')
        self.assertEqual(worker.call_count, 1)
        self.assertEqual(worker.call_args.args[2]['providers'][0]['base_url'], 'http://[::1]:11434/v1')
        self.assertEqual(self.adapter.config, before)

    def test_handler_rejects_fallback_ambiguous_identity_or_unknown_shape_before_dispatch(self):
        with patch.object(self.adapter, '_worker_result') as worker:
            for extra in ({'allow_fallback': True}, {'provider_name': 'other'}, {'legacy_local': []},
                          {'legacy_local': {**CONNECTION, 'api_key': 'reject'}}, {'axx_tools': True}):
                status, body = self.api.request('POST', '/axx-api/chat', {**self.body, **extra})
                self.assertEqual(status, 400, body)
            worker.assert_not_called()

    def test_discovery_contract_is_explicit_and_never_writes_config(self):
        with patch('backend.server.provider_settings.discover', return_value={'models': ['fixture-model']}) as discover:
            status, body = self.api.request('POST', '/axx-api/providers/discover', {'legacy_local': CONNECTION})
        self.assertEqual(status, 200, body)
        self.assertEqual(discover.call_args.args, ({'provider': 'ollama', 'base_url': 'http://[::1]:11434/v1'}, {}))
        self.assertEqual(discover.call_args.kwargs, {'loopback_only': True})
        self.assertEqual(self.adapter.config['providers'], [])


if __name__ == '__main__':
    unittest.main()
