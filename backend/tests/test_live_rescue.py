"""Focused rescue regressions: natural REFLEX, setup/consent, Vault isolation, transport queues."""
from __future__ import annotations

import asyncio
import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path

from backend.inference import provider_settings
from backend.live import native_live as nl
from backend.live import one_touch
from backend.live import protocol as proto
from backend.live.service import LiveService
from backend.tests.test_freefall_live import (
    FakeASR,
    FakeBroker,
    FakeClock,
    create_attached,
    make_service,
    wait_for,
)
from backend.tests.test_one_touch_live import make_native_service, native_profile_patch


class ReflexNaturalSpanishTests(unittest.TestCase):
    def test_polite_fillers_and_close_phrases_are_deterministic(self):
        cases = {
            'Puedes abrir a Spotify.': ('open_app', {'application': 'spotify'}),
            'Okay, por esto, abre, Spotify.': ('open_app', {'application': 'spotify'}),
            'Abre Calculadora': ('open_app', {'application': 'calculator'}),
            'Abre Excel': ('open_app', {'application': 'excel'}),
            'Encierra mi Chrome si es posible.': ('close_app', {'application': 'chrome'}),
            'No, mejor abre Excel.': ('open_app', {'application': 'excel'}),
            'Interrumpe': ('pause', None),
        }
        for text, (action, inputs) in cases.items():
            with self.subTest(text=text):
                result = proto.resolve_reflex(text)
                self.assertEqual(result.get('kind'), 'reflex', result)
                self.assertEqual(result.get('action'), action, result)
                if inputs is not None:
                    self.assertEqual(result.get('inputs'), inputs, result)

    def test_asr_common_mishearings_are_normalized_before_reflex(self):
        from backend.speech.offline_asr import _normalize_spanish_transcript as norm
        cases = {
            'Encierva mi Chrome Suite es posible.': ('close_app', {'application': 'chrome'}),
            'Puedes abrir las potifí.': ('open_app', {'application': 'spotify'}),
            'Basta un chin.': ('scroll', None),
            'Bata un chin.': ('scroll', None),
            'Avé la calculadora.': ('open_app', {'application': 'calculator'}),
        }
        for raw, (action, inputs) in cases.items():
            with self.subTest(raw=raw):
                result = proto.resolve_reflex(norm(raw))
                self.assertEqual(result.get('kind'), 'reflex', result)
                self.assertEqual(result.get('action'), action, result)
                if inputs is not None:
                    self.assertEqual(result.get('inputs'), inputs, result)

    def test_a_polite_question_is_an_order(self):
        # The recognizer writes the question marks, not him.
        for text, application in (('¿Puedes abrir Spotify?', 'spotify'), ('Si puedes, abre Chrome', 'chrome'), ('¿Me abres el Word?', 'winword')):
            with self.subTest(text=text):
                result = proto.resolve_reflex(text)
                self.assertEqual((result.get('action'), result['inputs']['application']), ('open_app', application), result)

    def test_questions_and_negations_are_not_executed(self):
        for text in ('¿Cómo puedo abrir Spotify?', 'Abre Chrome pero no abras Chrome todavía',
                     'Si Spotify se cierra, abre Chrome'):
            with self.subTest(text=text):
                result = proto.resolve_reflex(text)
                self.assertIn(result.get('kind'), ('blocked',), result)
                self.assertFalse(result.get('executable', True))

    def test_change_window_and_switch(self):
        ctx = {'window_candidates': [{'window_id': 1, 'title': 'A'}, {'window_id': 2, 'title': 'B'}],
               'current_window': {'window_id': 1, 'title': 'A'}}
        result = proto.resolve_reflex('Cambia de ventana', ctx)
        self.assertEqual(result.get('kind'), 'reflex', result)
        self.assertEqual(result.get('action'), 'switch_window')
        self.assertEqual(result['window']['window_id'], 2)

    def test_hybrid_service_executes_natural_polite_command_without_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(final='Puedes abrir a Spotify.')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                svc.handle_text(sid, 'Puedes abrir a Spotify.')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events))
                self.assertTrue(actions)
                self.assertEqual(actions[-1]['action']['inputs']['application'], 'spotify')
                self.assertFalse(any(e['type'] == 'followup_requested' for e in events))
            finally:
                svc.close()


class FakeNativeAdapter:
    def __init__(self, config):
        self.config = copy.deepcopy(config)
        self.lock = threading.RLock()
        self.active_requests = 0
        self.updated = []

    def update_config(self, config):
        self.config = copy.deepcopy(config)
        self.updated.append(copy.deepcopy(config))


class NativeCredentialIsolationTests(unittest.TestCase):
    def test_legacy_gemini_live_entry_is_removed_from_chat_router(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'providers.json'
            legacy = {
                'timeout_seconds': 20, 'global_deadline_seconds': 70, 'max_attempts': 3,
                'max_request_bytes': 2097152, 'allow_paid': False,
                'providers': [{
                    'name': 'gemini', 'kind': 'gemini', 'protocol': 'openai',
                    'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
                    'model': 'gemini-live-1', 'api_key_env': 'AXX_API_GEMINI_TEST',
                    'enabled': True, 'free_confirmed': False, 'billing_allowed': False,
                    'cost_evidence': 'unknown', 'route_kind': 'unknown',
                    'daily_attempt_limit': 1000, 'max_output_tokens': 16384,
                    'capabilities': ['text', 'vision'],
                    'tasks': ['chat', 'vision'], 'allow_sensitive': True,
                    'task_priority': {'chat': 50},
                }],
            }
            path.write_text(json.dumps(legacy), encoding='utf-8')
            adapter = FakeNativeAdapter(legacy)
            result = provider_settings.normalize_native_entries(adapter, path)
            self.assertTrue(result['changed'])
            saved = json.loads(path.read_text(encoding='utf-8'))
            entry = saved['providers'][0]
            self.assertIs(entry['enabled'], False)
            self.assertIs(entry['native_only'], True)
            self.assertEqual(entry['tasks'], [])
            self.assertEqual(entry['capabilities'], [])
            self.assertEqual(entry['api_key_env'], 'AXX_API_GEMINI_TEST')
            self.assertEqual(entry['name'], 'gemini')
            self.assertEqual(entry['kind'], 'gemini')
            self.assertTrue(Path(result['backup']).is_file())
            # Idempotent second pass.
            self.assertFalse(provider_settings.normalize_native_entries(adapter, path)['changed'])

    def test_provider_save_native_only_is_not_chat_selectable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'providers.json'
            config = {
                'timeout_seconds': 20, 'global_deadline_seconds': 70, 'max_attempts': 3,
                'max_request_bytes': 2097152, 'allow_paid': False, 'providers': [],
            }
            path.write_text(json.dumps(config), encoding='utf-8')
            adapter = FakeNativeAdapter(config)
            original = provider_settings.CredentialVault
            created_envs = []

            class MemoryVault:
                def __init__(self, config_path):
                    self.records = {}
                def put(self, reference, secret, binding):
                    self.records[reference] = (secret, binding)
                    created_envs.append(reference)
                def status(self, entry):
                    return {'state': 'STORED_PROTECTED', 'stored': True}

            provider_settings.CredentialVault = MemoryVault
            try:
                saved = provider_settings.save(
                    {'provider': 'gemini', 'name': 'gemini', 'model': 'gemini-live-1',
                     'api_key': 'AIza-test-only-not-a-real-key', 'native_only': True},
                    adapter, path)
            finally:
                provider_settings.CredentialVault = original
                for reference in created_envs:
                    __import__('os').environ.pop(reference, None)
            self.assertTrue(saved['ok'])
            entry = json.loads(path.read_text(encoding='utf-8'))['providers'][0]
            self.assertIs(entry['enabled'], False)
            self.assertIs(entry['native_only'], True)
            self.assertEqual(entry['tasks'], [])
            self.assertEqual(entry['capabilities'], [])

    def test_connect_gemini_vault_uses_verify_result_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            class FakeSettings:
                def __init__(self):
                    self.calls = []
                def save(self, body, adapter, config_path):
                    self.calls.append(copy.deepcopy(body))
                    return {'ok': True}
                def normalize_native_entries(self, adapter, config_path):
                    return {'changed': False}
            fake = FakeSettings()
            seen = {}
            def verify(key, model):
                seen['model'] = model
                return {'verified': True, 'auth_verified': True, 'http_status': 200,
                        'models_count': 75, 'model_available': True,
                        'live_models': ['gemini-live-1'], 'billing_verified': False}
            result = one_touch.connect_gemini_vault(
                object(), 'providers.json', {'api_key': 'AIza-test-only-not-a-real-key',
                                             'model': 'gemini-live-1', 'name': 'gemini'},
                provider_settings_module=fake, verify_fn=verify)
            self.assertTrue(fake.calls[0]['native_only'])
            self.assertEqual(seen['model'], 'gemini-live-1')
            self.assertTrue(result['verified'])
            self.assertTrue(result['model_available'])
            self.assertFalse(result['billing_verified'])

    def test_connect_gemini_vault_does_not_store_when_verification_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            class FakeSettings:
                def __init__(self):
                    self.calls = []
                def save(self, body, adapter, config_path):
                    self.calls.append(copy.deepcopy(body))
                    return {'ok': True}
                def normalize_native_entries(self, adapter, config_path):
                    return {'changed': False}
            fake = FakeSettings()
            result = one_touch.connect_gemini_vault(
                object(), str(Path(tmp) / 'providers.json'),
                {'api_key': 'AIza-test-only-not-a-real-key', 'model': 'gemini-live-1', 'name': 'gemini'},
                provider_settings_module=fake,
                verify_fn=lambda key, model: {'verified': False, 'auth_verified': False, 'http_status': 400,
                                              'auth_error': 'INVALID_REQUEST', 'auth_message': 'API key not valid'})
            self.assertFalse(result['ok'])
            self.assertFalse(result['stored'])
            self.assertEqual(fake.calls, [])
            self.assertEqual(result['http_status'], 400)
            self.assertNotIn('AIza-test-only', json.dumps(result))

    def test_connect_gemini_vault_can_verify_existing_credential_without_repasting(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'providers.json'
            config_path.write_text(json.dumps({'providers': [{'name': 'gemini', 'kind': 'gemini'}]}),
                                   encoding='utf-8')
            class FakeSettings:
                def __init__(self):
                    self.calls = []
                def save(self, body, adapter, config_path):
                    self.calls.append(copy.deepcopy(body))
                    return {'ok': True}
            fake = FakeSettings()
            seen = {}
            def verify(key, model):
                seen['key'] = key
                return {'verified': True, 'auth_verified': True, 'http_status': 200,
                        'models_count': 75, 'model_available': True,
                        'live_models': ['gemini-live-1'], 'billing_verified': False}
            with patch('backend.live.credentials.resolve_vault_secret',
                       return_value={'state': 'READY', 'connection': 'gemini',
                                     'api_key': 'vault-test-key'}):
                result = one_touch.connect_gemini_vault(
                    object(), str(config_path), {'model': 'gemini-live-1', 'name': 'gemini'},
                    provider_settings_module=fake, verify_fn=verify)
            self.assertTrue(result['ok'])
            self.assertTrue(result['verified'])
            self.assertTrue(result['existing_credential_reused'])
            self.assertFalse(result['stored'])
            self.assertEqual(fake.calls, [])
            self.assertEqual(seen['key'], 'vault-test-key')
            self.assertNotIn('vault-test-key', json.dumps(result))

    def test_verify_gemini_credential_parses_catalog_and_http_errors(self):
        class Response:
            status = 200
            def __init__(self, payload):
                self.payload = payload
            def read(self, limit):
                return json.dumps(self.payload).encode('utf-8')
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        ok = one_touch.verify_gemini_credential(
            'test-key', 'gemini-live-1',
            opener=lambda req: Response({'models': [{'name': 'models/gemini-live-1'},
                                                    {'name': 'models/gemini-live-duplex-1'}]}))
        self.assertTrue(ok['verified'])
        self.assertTrue(ok['model_available'])
        self.assertEqual(ok['models_count'], 2)
        body = json.dumps({'error': {'message': 'API key not valid', 'status': 'INVALID_ARGUMENT'}}).encode()
        def bad(req):
            raise urllib.error.HTTPError(req.full_url, 400, 'Bad Request', {}, io.BytesIO(body))
        denied = one_touch.verify_gemini_credential('bad-key', 'gemini-live-1', opener=bad)
        self.assertFalse(denied['verified'])
        self.assertEqual(denied['http_status'], 400)
        self.assertEqual(denied['auth_error'], 'INVALID_REQUEST')
        self.assertNotIn('bad-key', json.dumps(denied))


class SetupCompletionAndAdmissionTests(unittest.TestCase):
    def test_finalizing_step3_completes_onboarding_without_granting_personal(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = FakeBroker()
            svc, broker, events, actions, transports, clock = make_native_service(tmp, broker=broker)
            try:
                third = svc.save_setup_step(3, {'initiative': 'I2', 'exclusions_ack': True})
                self.assertTrue(third['ok'])
                status = svc.setup_status()
                self.assertTrue(status['completed'])
                self.assertTrue(status['setup']['completed'])
                self.assertEqual(status['setup']['authorization_status'], 'PENDING_OWNER_ACCEPTANCE')
                self.assertEqual(broker.requests, [])
            finally:
                svc.close()

    def test_setup_status_syncs_native_consent_and_admits_only_with_owner_authorization(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.update_profile({'native_live': {'privacy': {'consent_confirmed': True}}})
                status = svc.setup_status()
                self.assertTrue(status['setup']['privacy']['native_consent_confirmed'])
                svc.save_setup_step(1, {'native_enabled': True, 'native_usage_authorized': False})
                prof = svc.load_profile()
                prof['engine']['mode'] = 'native'
                blocked = nl.evaluate_admission(prof, credential_resolver=lambda: 'vault-test-key')
                self.assertFalse(blocked['allowed'])
                self.assertEqual(blocked['reason'], 'GDP_CREDITS_UNVERIFIED')
                svc.save_setup_step(1, {'native_enabled': True, 'native_usage_authorized': True})
                prof = svc.load_profile()
                self.assertTrue(prof['native_live']['budget']['owner_usage_authorized'])
                self.assertTrue(prof['native_live']['budget']['paid_usage_authorized'])
                prof['engine']['mode'] = 'native'
                admitted = nl.evaluate_admission(prof, credential_resolver=lambda: 'vault-test-key')
                self.assertTrue(admitted['allowed'], admitted)
                self.assertTrue(admitted['billing_plan_unverified'])
                self.assertTrue(admitted['owner_usage_authorized'])
            finally:
                svc.close()


class EngineReadinessAndLatencyConfigTests(unittest.TestCase):
    def test_engine_status_admission_uses_effective_automatic_native_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.update_profile({
                    'engine': {'mode': 'hybrid', 'experience_mode': 'automatic',
                               'auto_native_opt_in': True},
                    'native_live': {
                        'enabled': True, 'model': 'gemini-live-1', 'thinking_level': 'medium',
                        'privacy': {'consent_confirmed': True, 'store': False,
                                    'send_screen': False, 'send_camera': False},
                        'budget': {'billing_plan': 'unverified', 'paid_usage_authorized': True,
                                   'owner_usage_authorized': True, 'max_session_minutes': 10,
                                   'max_session_usd': 0.5, 'max_daily_usd': 2.0,
                                   'auto_purchase_credits': False},
                    }})
                status = svc.engine_status()
                self.assertEqual(status['effective_mode'], 'native')
                self.assertTrue(status['native_live']['admission']['allowed'], status['native_live']['admission'])
                self.assertEqual(status['native_live']['admission']['reason'], 'ADMITTED')
                # Consent is still required: no fabricated consent, specific reason.
                svc.update_profile({'native_live': {'privacy': {'consent_confirmed': False}}})
                blocked = svc.engine_status()
                self.assertEqual(blocked['native_live']['admission']['reason'], 'PRIVACY_CONSENT_REQUIRED')
                self.assertFalse(blocked['native_live']['admission']['allowed'])
            finally:
                svc.close()

    def test_one_touch_native_enable_and_mode_use_minimal_thinking_for_live1(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.update_profile({'native_live': {'enabled': False, 'model': 'gemini-live-1',
                                                    'thinking_level': 'medium'}})
                svc.save_setup_step(1, {'native_enabled': True, 'native_usage_authorized': True})
                self.assertEqual(svc.load_profile()['native_live']['thinking_level'], 'minimal')
                svc.update_profile({'native_live': {'thinking_level': 'medium'}})
                svc.set_engine_mode(None, 'native')
                self.assertEqual(svc.load_profile()['native_live']['thinking_level'], 'minimal')
            finally:
                svc.close()


class NativeTransportQueueTests(unittest.TestCase):
    def test_control_priority_and_bounded_audio_drop_oldest(self):
        transport = nl.GeminiLiveWebSocketTransport(api_key='test-key', on_event=lambda e: None,
                                                    auto_start=False, audio_queue_limit=4,
                                                    control_queue_limit=4)
        try:
            transport._enqueue('create', 'interaction.create')
            transport._enqueue('complete', 'interaction.complete')
            for i in range(6):
                transport._enqueue(json.dumps({'event_type': 'input.audio.append', 'i': i}),
                                   'input.audio.append')
            self.assertEqual(list(transport._control), ['create', 'complete'])
            realtime = list(transport._realtime)
            self.assertEqual(len(realtime), 4)
            self.assertEqual([json.loads(x)['i'] for x in realtime], [2, 3, 4, 5])
            self.assertEqual(transport.stats()['dropped'], 2)
        finally:
            transport.close()

    def test_error_classification_distinguishes_http_timeout_tls_and_ws_close(self):
        transport = nl.GeminiLiveWebSocketTransport(api_key='test-key-123456', on_event=lambda e: None,
                                                    auto_start=False)

        class WithResponse(Exception):
            def __init__(self, status, body=b'{}', headers=None, message='failure'):
                super().__init__(message)
                self.response = type('R', (), {'status_code': status, 'body': body,
                                               'headers': headers or {}})()

        expected = {400: 'HTTP_400_INVALID_REQUEST', 401: 'HTTP_401_UNAUTHORIZED',
                    403: 'HTTP_403_FORBIDDEN', 404: 'HTTP_404_NOT_FOUND',
                    429: 'HTTP_429_RATE_LIMITED', 500: 'HTTP_500_SERVER_ERROR',
                    503: 'HTTP_503_SERVER_ERROR'}
        for status, code in expected.items():
            exc = WithResponse(status, body=json.dumps({'error': {'message': 'bad request key test-key-123456'}}).encode(),
                               headers={'x-request-id': 'req-1', 'retry-after': '7'})
            got = transport._classify_exc(exc, 'handshake')
            self.assertEqual(got[0], code, (status, got))
            self.assertEqual(got[2], status)
            self.assertEqual(got[3], 'req-1')
            self.assertEqual(got[4], '7')
        self.assertEqual(transport._classify_exc(asyncio.TimeoutError(), 'open')[0], 'TIMEOUT')
        self.assertEqual(transport._classify_exc(OSError('TLS handshake failed'), 'open')[0], 'TLS_ERROR')
        self.assertEqual(transport._classify_exc(OSError('getaddrinfo failed'), 'open')[0], 'NETWORK_ERROR')
        closed = type('ConnectionClosed', (Exception,), {'code': 1007, 'reason': 'policy'})('closed by peer')
        self.assertEqual(transport._classify_exc(closed, 'receive')[0], 'WS_CLOSED')
        emitted = []
        transport.on_event = emitted.append
        transport._emit_error('HTTP_403_FORBIDDEN', 'denied key test-key-123456 AIza' + 'x' * 24, 'handshake',
                              http_status=403, request_id='req-9')
        payload = emitted[-1]['error']
        self.assertEqual(payload['code'], 'HTTP_403_FORBIDDEN')
        self.assertEqual(payload['http_status'], 403)
        self.assertEqual(payload['request_id'], 'req-9')
        self.assertNotIn('test-key-123456', payload['message'])
        self.assertNotIn('AIza', payload['message'])
        transport.close()

    def test_invalid_api_key_event_maps_to_specific_sanitized_code(self):
        from backend.tests.test_native_live_protocol import make_bridge
        bridge, transport, events, *_ = make_bridge()
        bridge.handle_event({'event_type': 'error', 'error': {
            'code': 'invalid_request', 'message': 'API key not valid. Please pass a valid API key.'}})
        err = [e for e in events if e['type'] == 'native.error'][-1]
        self.assertEqual(err['code'], 'API_KEY_INVALID')
        self.assertEqual(err['original_code'], 'invalid_request')
        self.assertIn('API key not valid', err['message'])

    def test_transport_requires_official_endpoint_before_starting(self):
        with self.assertRaises(nl.NativeLiveError):
            nl.GeminiLiveWebSocketTransport(api_key='', on_event=lambda e: None)
        with self.assertRaises(nl.NativeLiveError):
            nl.GeminiLiveWebSocketTransport(api_key='key', url='wss://evil.example/live',
                                            on_event=lambda e: None)


if __name__ == '__main__':
    unittest.main()
