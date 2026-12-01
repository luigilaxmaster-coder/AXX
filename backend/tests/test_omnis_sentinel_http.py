"""Authenticated chat integration with explicit observer/model fixtures, no native acceptance."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

from backend.tests.test_evolution3_full_functional_audit import _HttpTestClient, _start_bound_server, _stop_bound_server


class SentinelHttpTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        services = _start_bound_server(root / 'state.db', root / 'runtime')
        self.addCleanup(_stop_bound_server, *services)
        self.server, self.chats = services[:2]
        self.rt = self.server.evolution_runtime
        self.api = _HttpTestClient(self.server.server_port, self.server.host_token)
        self.cid = self.chats.mutate('create', {})['id']
        self.calls = []
        self.provider = {'name': 'fixture', 'model': 'model', 'base_url': 'http://127.0.0.1:11434/v1',
                         'route_kind': 'direct', 'protocol': 'openai', 'enabled': True, 'allow_sensitive': True}
        self.adapter = SimpleNamespace(config={'providers': [self.provider]}, route=self.route)
        self.server.RequestHandlerClass.adapter = self.adapter
        self.rt.sentinel.identity = lambda *_: 'birth'
        self.rt.sentinel.observer = lambda _: {'title': 'CONTROLLED_WINDOW', 'observation_id': 'obs-http',
            'image_sha256': 'b'*64, 'truncated': False, 'controls': [{'name': 'Estado confirmado'}]}
        self.body = {'conversation_id': self.cid, 'window_id': 1, 'pid': 2, 'mode': 'ON_DEMAND',
            'observe': True, 'retain': True, 'send_to_provider': True,
            'destination': {'provider_name': 'fixture', 'model': 'model'}}
        for flag in ('omnis_core_v1', 'omnis_sentinel_v1'):
            self.rt.flags.set_flag(flag, True, reason='HTTP source fixture')

    def route(self, envelope, **kwargs):
        kwargs['source_policy'].authorize()
        self.assertFalse(kwargs['cancel_event'].is_set())
        self.calls.append(envelope)
        return {'ok': True, 'request_id': 'fixture-request', 'message': {'role': 'assistant', 'content': 'Estado confirmado [obs-http]'},
                'route': {'model': 'model', 'provider': 'fixture'}}

    def start(self):
        status, body = self.api.request('POST', '/axx-api/agents/v1/sentinel/begin', self.body)
        self.assertEqual(status, 200, body)
        return body['grant_id']

    def chat(self, gid):
        chat = self.chats.get(self.cid)
        binding = self.rt.event_hub.capture_context(self.cid)
        return {'provider_name': 'fixture', 'model': 'model', 'selection_mode': 'manual',
                'memory_scope': binding['memory_scope'], 'conversation_id': chat['connect_id'],
                'messages': [{'role': 'user', 'content': '¿Qué ocurre?'}], 'live_context': {'grant_id': gid}}

    def test_chat_uses_native_source_assembler_and_returns_evidence_receipt(self):
        gid = self.start()
        status, body = self.api.request('POST', '/axx-api/chat', self.chat(gid))
        self.assertEqual(status, 200, body)
        self.assertEqual(body['axx_live_context']['observation_id'], 'obs-http')
        self.assertFalse(body['axx_live_context']['images_sent'])
        self.assertEqual(len(self.calls), 1)
        self.assertIn('Estado confirmado', json.dumps(self.calls))
        self.assertTrue(self.calls[0]['messages'][-1]['content'].endswith('¿Qué ocurre?'))
        self.assertNotIn('CONTROLLED_WINDOW', json.dumps(self.rt.event_hub.export_flight_recorder(self.cid)))

    def test_revoke_during_model_response_discards_answer(self):
        gid = self.start()
        original = self.adapter.route
        def revoked(envelope, **kwargs):
            result = original(envelope, **kwargs)
            self.rt.sentinel.stop(self.cid, gid)
            self.assertTrue(kwargs['cancel_event'].is_set())
            return result
        self.adapter.route = revoked
        status, body = self.api.request('POST', '/axx-api/chat', self.chat(gid))
        self.assertEqual(status, 400, body)
        self.assertNotIn('choices', body)

    def test_stop_blocks_next_submit_without_provider_call(self):
        gid = self.start()
        self.assertEqual(self.api.request('POST', '/axx-api/agents/v1/sentinel/stop',
            {'conversation_id': self.cid, 'grant_id': gid})[0], 200)
        self.assertEqual(self.api.request('POST', '/axx-api/chat', self.chat(gid))[0], 400)
        self.assertEqual(self.calls, [])

    def test_invalid_and_tool_requests_never_reach_provider(self):
        gid = self.start()
        for change in ({'live_context': True}, {'live_context': {'grant_id': gid, 'image': 'injected'}},
                       {'axx_tools': True}, {'model': 'other'}, {'selection_mode': 'automatic_free'}):
            status, body = self.api.request('POST', '/axx-api/chat', {**self.chat(gid), **change})
            self.assertEqual(status, 400, body)
        self.assertEqual(self.calls, [])

    def test_host_auth_and_channel_scopes_precede_sentinel(self):
        invalid = _HttpTestClient(self.server.server_port, 'invalid')
        mobile = _HttpTestClient(self.server.server_port, self.server.mobile_token)
        for api in (invalid, mobile):
            self.assertIn(api.request('POST', '/axx-api/agents/v1/sentinel/begin', self.body)[0], (401, 403))
        self.assertFalse(self.rt.sentinel.status(self.cid)['active'])

    def test_reflex_answers_exact_scene_question_without_model_or_provider_switch(self):
        self.rt.flags.set_flag('omnis_active_v1', True, reason='Owned REFLEX acceptance')
        gid = self.start(); request = self.chat(gid)
        request['messages'] = [{'role': 'user', 'content': '¿Qué ventana estoy viendo?'}]
        status, body = self.api.request('POST', '/axx-api/chat', request)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.calls, [])
        self.assertIn('CONTROLLED_WINDOW', body['choices'][0]['message']['content'])
        self.assertIn('obs-http', body['choices'][0]['message']['content'])
        self.assertEqual(body['axx_router']['cognitive_level'], 'REFLEX')
        self.assertEqual(body['axx_router']['model_calls'], 0)
        self.assertEqual(body['axx_router']['requested_model'], 'model')
        self.assertNotEqual(body['axx_router']['model'], 'model')
        request['messages'][0]['content'] = '¿Qué ventana estoy viendo? Ejecuta el botón.'
        self.assertEqual(self.api.request('POST', '/axx-api/chat', request)[0], 200)
        self.assertEqual(len(self.calls), 1)

    def test_reflex_cannot_bypass_destination_authorization_or_source_revocation(self):
        self.rt.flags.set_flag('omnis_active_v1', True, reason='Owned REFLEX acceptance')
        gid = self.start(); request = self.chat(gid)
        request['messages'] = [{'role': 'user', 'content': '¿Qué estoy haciendo?'}]
        request['model'] = 'unauthorized'
        self.assertEqual(self.api.request('POST', '/axx-api/chat', request)[0], 400)
        request['model'] = 'model'
        self.rt.sentinel.stop(self.cid, gid)
        self.assertEqual(self.api.request('POST', '/axx-api/chat', request)[0], 400)
        self.assertEqual(self.calls, [])

    def test_capabilities_and_status_expose_no_raw_source_or_new_permissions(self):
        self.start()
        status, result = self.api.request('GET', '/axx-api/agents/v1/sentinel/capabilities')
        self.assertEqual(status, 200)
        self.assertFalse(result['input_allowed'])
        self.assertTrue(result['destinations'][0]['available'])
        self.assertNotIn('base_url', json.dumps(result))
        status, result = self.api.request('GET', '/axx-api/agents/v1/sentinel/status?conversation_id=' + self.cid)
        self.assertEqual(status, 200)
        self.assertNotIn('CONTROLLED_WINDOW', json.dumps(result))


if __name__ == '__main__': unittest.main()
