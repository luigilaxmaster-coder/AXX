"""Integration tests: LiveService + Native Live bridge + Laya System 1 + unified policy.

All transports, credentials and reasoners are injected fakes; no network, real
API key, model download or OS action is used.
"""
from __future__ import annotations

import base64
import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch as mock_patch
from backend.permission_broker import UnifiedPermissionBroker

from backend.live import protocol as proto
from backend.live.service import LiveService
from backend.tests.test_freefall_live import (
    FakeASR,
    FakeBroker,
    FakeClock,
    create_attached,
    feed_sequence,
    speech_frame,
    wait_for,
)


def jpeg_bytes() -> bytes:
    return b'\xff\xd8\xff\xe0' + b'\x22' * 200 + b'\xff\xd9'


class FakeNativeTransport:
    def __init__(self, config, secret, on_event):
        self.config = copy.deepcopy(config)
        self.secret = secret
        self.on_event = on_event
        self.sent = []
        self.closed = False
        self.reconnects = 0
        self.fail_reconnect_times = 0
        self.lock = threading.Lock()

    def send_json(self, payload):
        with self.lock:
            self.sent.append(copy.deepcopy(payload))

    def send_guarded_json(self, payload, *, authorize):
        if authorize():
            self.send_json(payload)

    def close(self):
        self.closed = True

    def reconnect(self):
        if self.fail_reconnect_times > 0:
            self.fail_reconnect_times -= 1
            raise RuntimeError('reconnect_failed')
        self.reconnects += 1

    def emit(self, event):
        self.on_event(event)

    def events(self, event_type=None):
        with self.lock:
            rows = list(self.sent)
        return [r for r in rows if event_type is None or r.get('event_type') == event_type]


class FakeSystemOne:
    def __init__(self, decisions=None):
        self.decisions = decisions or {}
        self.calls = []

    def evaluate(self, text, *, kind, state=None, session_id=None):
        self.calls.append({'text': text, 'kind': kind, 'state': copy.deepcopy(state), 'session_id': session_id})
        configured = self.decisions.get(kind)
        if callable(configured):
            configured = configured(text, state)
        if configured is None:
            configured = self.decisions.get('*')
        if configured is None:
            configured = {'ok': True, 'provider': 'laya_http', 'model': 'convaiinnovations/laya-multilingual',
                          'kind': kind, 'decision': 'direct_user', 'confidence': 0.9, 'route': 'auto',
                          'abstain': False, 'reasons': [], 'queries': 2, 'state_bytes': 100,
                          'latency_ms': 4.0, 'usage': {'requests': 1, 'queries': 2, 'estimated_cost_usd': 0.0}}
        return copy.deepcopy(configured)

    def status(self):
        return {'provider': 'laya_http', 'model': 'convaiinnovations/laya-multilingual',
                'configured': True, 'enabled': True, 'calls': len(self.calls), 'estimated_cost_usd': 0.0}


class FakeReasoner:
    def __init__(self, *, fail=None):
        self.calls = []
        self.fail = fail

    def __call__(self, text, decision, context):
        self.calls.append({'text': text, 'decision': copy.deepcopy(decision), 'context': dict(context or {})})
        if self.fail:
            return {'ok': False, 'error': self.fail}
        return {'ok': True, 'engine': 'ollama_cloud', 'route': decision['route'],
                'model': decision['model'], 'text': 'Respuesta operativa única.',
                'tokens_in': 30, 'tokens_out': 12}


def make_native_service(tmp, *, asr=None, broker=None, executor=None, systemone=None,
                        reasoner=None, credential_resolver=lambda: 'vault-test-key', cancel=None):
    clock = FakeClock()
    clock.advance = lambda seconds: setattr(clock, 't', clock.t + float(seconds))
    broker = broker or FakeBroker()
    events, actions, transports = [], [], []

    def default_executor(snapshot, action, text, plan):
        actions.append({'action': action, 'text': text, 'plan': plan})
        return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'),
                'operation_id': plan.get('operation_id'), 'content': 'Listo, la acción quedó verificada.'}

    def factory(config, secret, on_event):
        transport = FakeNativeTransport(config, secret, on_event)
        transports.append(transport)
        return transport

    svc = LiveService(
        tmp, str(Path(tmp) / 'state.db'), transcription=asr or FakeASR(final=''),
        action_executor=executor or default_executor, cancel_operation=cancel,
        broker_getter=lambda: broker, config_getter=lambda: {'providers': []},
        clock=clock, wall_clock=clock.wall,
        systemone=systemone, reasoner=reasoner,
        native_transport_factory=factory, credential_resolver=credential_resolver)
    return svc, broker, events, actions, transports, clock


def native_profile_patch(model='gemini-live-1', mode='native', **native_overrides):
    base_native = {
        'enabled': True, 'model': model,
        'thinking_level': 'minimal' if model == 'gemini-live-1' else 'medium',
        'duplex_experimental_ack': mode == 'duplex_experimental',
        'vision': {'enabled': False, 'max_fps': 1},
        'privacy': {'consent_confirmed': True, 'send_screen': False, 'send_camera': False, 'store': False},
        'budget': {
            'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'eligible',
            'gdp_credit_verification_ref': 'owner-ai-studio-ref',
            'billing_verification_ref': 'owner-ai-studio-ref',
            'paid_usage_authorized': True, 'max_session_minutes': 10,
            'max_session_usd': 0.50, 'max_daily_usd': 2.00, 'auto_purchase_credits': False,
        },
        'fallback': {'to_hybrid': True, 'on_error': True, 'on_budget': True, 'on_permission': True},
    }
    for key, value in native_overrides.items():
        if isinstance(value, dict) and isinstance(base_native.get(key), dict):
            base_native[key] = {**base_native[key], **value}
        else:
            base_native[key] = value
    return {'engine': {'mode': mode, 'experience_mode': 'native' if mode != 'hybrid' else 'hybrid',
                       'label': 'Native Live' if mode == 'native' else 'Duplex experimental',
                       'on_demand': True, 'fallback_to_hybrid': True},
            'native_live': base_native}


class NativeProfileTests(unittest.TestCase):
    def test_default_profile_is_hybrid_and_engine_status_is_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ , = make_native_service(tmp)
            try:
                profile = svc.load_profile()
                self.assertEqual(profile['engine']['mode'], 'hybrid')
                self.assertIs(profile['native_live']['enabled'], False)
                self.assertIs(profile['native_live']['budget']['auto_purchase_credits'], False)
                self.assertEqual(profile['budget']['ax_connect_reserve_percent'], 30)
                self.assertIs(profile['systemone']['enabled'], False)
                status = svc.engine_status()
                self.assertEqual(status['mode'], 'hybrid')
                self.assertTrue(status['hybrid_default'])
                self.assertEqual([m['id'] for m in status['modes']], ['automatic', 'hybrid', 'native'])
                self.assertEqual([m['id'] for m in status['native_variants']], ['native', 'duplex_experimental'])
                self.assertEqual(status['native_live']['admission']['reason'], 'HYBRID_DEFAULT')
                self.assertEqual(status['native_live']['catalog']['models']['gemini-live-1']['status'], 'GA')
                self.assertEqual(status['native_live']['catalog']['models']['gemini-live-duplex-1']['status'], 'v1beta')
                self.assertEqual(status['systemone']['enabled'], False)
                self.assertEqual(status['ax_connect_reserve_percent'], 30)
                self.assertFalse(status['auto_purchase_credits'])
                self.assertFalse(status['native_live']['admission']['auto_purchase_credits'])
            finally:
                svc.close()

    def test_profile_rejects_secrets_and_invalid_engine_model_combinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ , = make_native_service(tmp)
            try:
                with self.assertRaises(ValueError):
                    svc.save_profile({'native_live': {'api_key': 'secret'}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'native_live': {'vault_token': 'secret'}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'engine': {'mode': 'unknown'}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'engine': {'mode': 'duplex_experimental'}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'native_live': {'privacy': {'store': True}}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'native_live': {'budget': {'auto_purchase_credits': True}}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'native_live': {'thinking_level': 'minimal', 'model': 'gemini-live-duplex-1'},
                                      'engine': {'mode': 'duplex_experimental'}})
                saved = svc.save_profile(native_profile_patch('gemini-live-duplex-1', 'duplex_experimental'))
                self.assertEqual(saved['profile']['engine']['mode'], 'duplex_experimental')
                self.assertEqual(saved['profile']['native_live']['model'], 'gemini-live-duplex-1')
                self.assertTrue(saved['backup_created'])
                restored = svc.restore_profile()
                self.assertEqual(restored['profile']['engine']['mode'], 'hybrid')
            finally:
                svc.close()


class NativeIntegrationTests(unittest.TestCase):
    def test_blocked_native_admission_keeps_local_hybrid_path_working(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre'], final='Abre Chrome')
            svc, broker, events, actions, transports, clock = make_native_service(tmp, asr=asr)
            try:
                patch = native_profile_patch()
                patch['native_live']['enabled'] = False
                svc.save_profile(patch)
                sid = create_attached(svc, events)
                blocked = [e for e in events if e['type'] == 'native.blocked']
                self.assertTrue(blocked)
                self.assertEqual(blocked[-1]['reason'], 'NATIVE_DISABLED')
                self.assertEqual(transports, [])
                self.assertEqual(svc.session(sid).native_bridge, None)
                # The same session stays on Hybrid: local VAD/ASR and REFLEX still work.
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=10, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events))
                self.assertTrue(asr.calls)
                self.assertTrue(any(c.startswith('live-') for c in asr.calls))

                # Unverified GDP credits are blocked even when Native is enabled.
                events.clear()
                patch = native_profile_patch()
                patch['native_live']['budget'].update({'billing_plan': 'unverified',
                                                       'gdp_credit_eligibility': 'unverified'})
                svc.save_profile(patch)
                svc.stop_session(sid, 'test_reset')
                sid2 = create_attached(svc, events)
                blocked = [e for e in events if e['type'] == 'native.blocked']
                self.assertEqual(blocked[-1]['reason'], 'GDP_CREDITS_UNVERIFIED')
                self.assertEqual(transports, [])
            finally:
                svc.close()

    def test_native_start_forwards_single_audio_and_transcript_without_local_asr_or_tts(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(final='no debe usarse')
            svc, broker, events, actions, transports, clock = make_native_service(tmp, asr=asr)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                self.assertEqual(transport.config['model'], 'gemini-live-1')
                self.assertEqual(transport.secret, 'vault-test-key')
                create = transport.events('interaction.create')
                self.assertEqual(len(create), 1)
                self.assertIs(create[0]['store'], False)
                self.assertEqual([t['name'] for t in create[0]['tools']], ['axx_control', 'axx_reason', 'axx_ground'])
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-native-1'})
                transport.emit({'event_type': 'interaction.connected'})
                session = svc.session(sid)
                self.assertIsNotNone(session.native_bridge)
                self.assertEqual(session.native_bridge.interaction_id, 'int-native-1')

                # The client microphone is the only capture path; PCM is forwarded to the native transport.
                seq, tms = 0, 0.0
                for _ in range(5):
                    seq += 1
                    tms += 20
                    svc.handle_audio(sid, speech_frame(seq, tms))
                    clock.advance(0.02)
                sent_audio = transport.events('input.audio.append')
                self.assertEqual(len(sent_audio), 5)
                decoded = base64.b64decode(sent_audio[0]['data'])
                self.assertEqual(len(decoded), proto.FRAME_BYTES)
                self.assertEqual(asr.calls, [], 'local ASR must not run while native transport owns the stream')
                self.assertFalse(session.vad.speaking)
                self.assertEqual(session.audio_frames, 5)

                # Native output audio is delivered as chunks and owns the single voice.
                transport.emit({'event_type': 'output.audio.start', 'stream_id': 's1'})
                pcm = b'\x01\x00' * 1500
                transport.emit({'event_type': 'output.audio.append',
                                'data': base64.b64encode(pcm).decode('ascii')})
                chunks = [e for e in events if e['type'] == 'native.audio.append']
                self.assertTrue(chunks)
                self.assertEqual(b''.join(base64.b64decode(c['data']) for c in chunks), pcm)
                self.assertTrue(svc.session(sid).tts_active)
                spoken = svc._speak(svc.session(sid), 'Listo, abrí Chrome.')
                self.assertFalse(spoken['spoken'])
                self.assertEqual(spoken['reason'], 'native_audio_owner')
                self.assertFalse(any(e['type'] == 'tts_start' for e in events))
                reply = [e for e in events if e['type'] == 'assistant_reply'][-1]
                self.assertTrue(reply['native_audio'])
                self.assertEqual(reply['tts_provider'], 'gemini_live_native')
                self.assertFalse(reply['tts_active'])
                transport.emit({'event_type': 'output.audio.stop', 'stream_id': 's1'})
                transport.emit({'event_type': 'interaction.status_update', 'status': 'idle'})
                self.assertFalse(svc.session(sid).tts_active)
                self.assertTrue(any(e['type'] == 'listening_resumed' and e.get('reason') == 'native_output_done'
                                    for e in events))

                # Native transcripts feed the existing UI/event contract, marked as native.
                transport.emit({'event_type': 'output.transcript.start', 'transcript_id': 'u1', 'source': 'user'})
                transport.emit({'event_type': 'output.transcript.delta', 'transcript_id': 'u1',
                                'text': 'Abre', 'transcription_type': 'final'})
                transport.emit({'event_type': 'output.transcript.stop', 'transcript_id': 'u1'})
                self.assertTrue(any(e['type'] == 'transcript_partial' and e.get('native') for e in events))
                finals = [e for e in events if e['type'] == 'transcript_final' and e.get('native')]
                self.assertEqual(finals[-1]['text'], 'Abre')
                self.assertEqual(finals[-1]['source'], 'user')

                # The secret and raw state never leak into snapshots or events.
                blob = json.dumps({'events': events, 'snapshot': svc.session(sid).snapshot(),
                                   'engine': svc.engine_status()}, ensure_ascii=False)
                self.assertNotIn('vault-test-key', blob)
            finally:
                svc.close()

    def test_native_tool_control_reflex_verification_and_duplicate_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-c1'})
                call = {'event_type': 'function_call', 'call_id': 'call-open-1', 'name': 'axx_control',
                        'arguments': {'tool': 'open_app', 'arguments': {'application': 'chrome'}}}
                transport.emit(call)
                wait_for(lambda: len(transport.events('function_result')) == 1)
                result = transport.events('function_result')[0]
                self.assertEqual(result['call_id'], 'call-open-1')
                self.assertFalse(result['is_error'])
                self.assertTrue(result['result']['verified'])
                self.assertEqual(result['result']['route'], 'R0')
                self.assertEqual(result['result']['engine'], 'reflex')
                self.assertFalse(result['result']['inference'])
                self.assertEqual(len(actions), 1)
                # Duplicate call_id must not execute a second action.
                transport.emit(call)
                time.sleep(0.1)
                self.assertEqual(len(actions), 1)
                self.assertEqual(len(transport.events('function_result')), 1)
                self.assertTrue(any(e['type'] == 'native.tool_duplicate' for e in events))

                # Disallowed tool and malformed arguments are rejected, never executed.
                transport.emit({'event_type': 'function_call', 'call_id': 'call-bad', 'name': 'shell',
                                'arguments': {'cmd': 'whoami'}})
                wait_for(lambda: any(r['call_id'] == 'call-bad' for r in transport.events('function_result')))
                bad = next(r for r in transport.events('function_result') if r['call_id'] == 'call-bad')
                self.assertTrue(bad['is_error'])
                self.assertEqual(len(actions), 1)
            finally:
                svc.close()

    def test_native_tool_reason_uses_unified_policy_once_and_reflex_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            reasoner = FakeReasoner()
            svc, broker, events, actions, transports, clock = make_native_service(tmp, reasoner=reasoner)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-r1'})
                transport.emit({'event_type': 'function_call', 'call_id': 'reason-1', 'name': 'axx_reason',
                                'arguments': {'text': 'Planifica y analiza la arquitectura del despliegue',
                                              'task': 'complex_reasoning'}})
                wait_for(lambda: any(r['call_id'] == 'reason-1' for r in transport.events('function_result')))
                result = next(r for r in transport.events('function_result') if r['call_id'] == 'reason-1')
                self.assertFalse(result['is_error'])
                payload = result['result']
                self.assertTrue(payload['ok'])
                self.assertEqual(payload['engine'], 'ollama_cloud')
                self.assertEqual(payload['route'], 'R2')
                self.assertEqual(payload['model'], 'mimo-v2.6-pro')
                self.assertEqual(payload['models_called'], ['mimo-v2.6-pro'])
                self.assertEqual(len(reasoner.calls), 1)
                self.assertEqual(reasoner.calls[0]['decision']['route'], 'R2')
                self.assertEqual(svc.budget(sid)['inference_calls'], 1)
                self.assertEqual(svc.budget(sid)['by_route']['R2']['calls'], 1)

                # Deterministic REFLEX text is never sent to the generative reasoner.
                transport.emit({'event_type': 'function_call', 'call_id': 'reason-2', 'name': 'axx_reason',
                                'arguments': {'text': 'Abre Chrome'}})
                wait_for(lambda: any(r['call_id'] == 'reason-2' for r in transport.events('function_result')))
                reflex = next(r for r in transport.events('function_result') if r['call_id'] == 'reason-2')
                self.assertTrue(reflex['is_error'])
                self.assertEqual(reflex['result']['error'], 'REFLEX_PRIORITY_USE_AXX_CONTROL')
                self.assertEqual(reflex['result']['route'], 'R0')
                self.assertEqual(len(reasoner.calls), 1)
                self.assertEqual(actions, [])

                # Fast task selects DeepSeek R1 with one call.
                transport.emit({'event_type': 'function_call', 'call_id': 'reason-3', 'name': 'axx_reason',
                                'arguments': {'text': 'Resume este correo en una frase', 'task': 'fast_task'}})
                wait_for(lambda: any(r['call_id'] == 'reason-3' for r in transport.events('function_result')))
                fast = next(r for r in transport.events('function_result') if r['call_id'] == 'reason-3')
                self.assertEqual(fast['result']['route'], 'R1')
                self.assertEqual(fast['result']['model'], 'deepseek-v4.1-flash:1214')
                self.assertEqual(len(reasoner.calls), 2)
                self.assertEqual(svc.budget(sid)['inference_calls'], 2)
            finally:
                svc.close()

    def test_permission_denied_tool_does_not_execute_or_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            broker = FakeBroker(decision={'decision': 'DENY', 'category': 'DENY', 'reason_code': 'DENIED',
                                          'reason': 'not allowed', 'level': 'P3'})
            svc, broker, events, actions, transports, clock = make_native_service(tmp, broker=broker)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-p1'})
                transport.emit({'event_type': 'function_call', 'call_id': 'call-denied', 'name': 'axx_control',
                                'arguments': {'tool': 'open_app', 'arguments': {'application': 'chrome'}}})
                wait_for(lambda: any(r['call_id'] == 'call-denied' for r in transport.events('function_result')))
                result = next(r for r in transport.events('function_result') if r['call_id'] == 'call-denied')
                self.assertTrue(result['is_error'])
                self.assertFalse(result['result']['verified'])
                self.assertEqual(actions, [])
            finally:
                svc.close()

    def test_ground_tool_never_invents_coordinates(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                svc.save_profile(native_profile_patch())
                sid = create_attached(svc, events)
                svc.handle_control(sid, {'type': 'context.update', 'context': {
                    'current_window': {'window_id': 'w1', 'pid': 7, 'title': 'Doc'},
                    'ax_elements': [{'role': 'button', 'name': 'Enviar', 'window_id': 'w1',
                                     'bounds': {'x': 10, 'y': 20, 'width': 80, 'height': 30}}]}})
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-g1'})
                transport.emit({'event_type': 'function_call', 'call_id': 'ground-1', 'name': 'axx_ground',
                                'arguments': {'selector': 'Enviar'}})
                wait_for(lambda: any(r['call_id'] == 'ground-1' for r in transport.events('function_result')))
                result = next(r for r in transport.events('function_result') if r['call_id'] == 'ground-1')
                self.assertFalse(result['is_error'])
                self.assertTrue(result['result']['grounded'])
                self.assertEqual(result['result']['source'], 'ax_match')
                self.assertEqual(result['result']['point'], {'x': 50, 'y': 35})
                svc.handle_control(sid, {'type': 'context.update', 'context': {'grounded_target': None}})
                transport.emit({'event_type': 'function_call', 'call_id': 'ground-2', 'name': 'axx_ground',
                                'arguments': {'selector': 'No existe'}})
                wait_for(lambda: any(r['call_id'] == 'ground-2' for r in transport.events('function_result')))
                missing = next(r for r in transport.events('function_result') if r['call_id'] == 'ground-2')
                self.assertFalse(missing['result']['grounded'])
                self.assertIsNone(missing['result']['point'])
            finally:
                svc.close()

    def test_reconnect_failure_falls_back_to_hybrid_same_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre'], final='Abre Chrome')
            svc, broker, events, actions, transports, clock = make_native_service(tmp, asr=asr)
            try:
                patch = native_profile_patch()
                patch['native_live']['reconnect'] = {'max_attempts': 2, 'backoff_ms': 50}
                svc.save_profile(patch)
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                transport.fail_reconnect_times = 5
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-f1'})
                transport.emit({'event_type': 'interaction.requires_reconnection'})
                self.assertIsNone(svc.session(sid).native_bridge)
                fallback = [e for e in events if e['type'] == 'native.fallback']
                self.assertTrue(fallback)
                self.assertEqual(fallback[-1]['to'], 'hybrid')
                self.assertTrue(fallback[-1]['single_authority_preserved'])
                self.assertFalse(any(e['type'] == 'session.closed' for e in events))
                # Hybrid continues in the same session without losing verified effects.
                seq, tms = feed_sequence(svc, sid, clock, start_seq=50, start_ms=5000, silence=16)
                feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=10, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'transcript_final' and not e.get('native') for e in events))
                self.assertTrue(asr.calls)
            finally:
                svc.close()

    def test_duplex_requires_ack_keepalive_and_soft_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, transports, clock = make_native_service(tmp)
            try:
                patch = native_profile_patch('gemini-live-duplex-1', 'duplex_experimental')
                patch['native_live']['duplex_experimental_ack'] = False
                svc.save_profile(patch)
                sid = create_attached(svc, events)
                self.assertEqual(transports, [])
                blocked = [e for e in events if e['type'] == 'native.blocked']
                self.assertEqual(blocked[-1]['reason'], 'DUPLEX_EXPERIMENTAL_NOT_ACKNOWLEDGED')
                # Acknowledge the experimental duplex model and start a new session with that profile.
                patch['native_live']['duplex_experimental_ack'] = True
                svc.save_profile(patch)
                svc.stop_session(sid, 'profile_change')
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                self.assertEqual(transport.config['model'], 'gemini-live-duplex-1')
                create = transport.events('interaction.create')[0]
                self.assertEqual(create['model'], 'gemini-live-duplex-1')
                self.assertEqual(create['generation_config']['thinking_level'], 'medium')
                self.assertNotIn('vad_mode', create['generation_config']['audio_config'])
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-d1'})
                transport.emit({'event_type': 'interaction.connected'})
                svc.sweep_native_live()
                keepalive = transport.events('input.audio.append')
                self.assertTrue(keepalive)
                self.assertEqual(base64.b64decode(keepalive[-1]['data']), bytes(3200))
                svc.handle_control(sid, {'type': 'barge_in.manual'})
                self.assertTrue(any(e['type'] == 'native.interrupted' for e in events))
                self.assertFalse(any(p.get('event_type') == 'input.audio.stop' for p in transport.sent))
                svc.stop_native_session(sid, 'test_stop')
                self.assertTrue(transport.closed)
            finally:
                svc.close()

    def test_vision_forwarding_requires_privacy_and_never_stores_raw_jpeg(self):
        window = {'window_id': 1, 'pid': 2, 'process_started': 'fixture-birth',
                  'app_key': 'notepad', 'process_name': 'notepad.exe'}
        class VisionBroker(FakeBroker):
            _command_request = staticmethod(UnifiedPermissionBroker._command_request)
            def status(self, *args, **kwargs):
                return {**super().status(*args, **kwargs), 'scope': {'send_to_model': True,
                    'authorized_destinations': [{'provider_name': 'gemini', 'model': 'gemini-live-1'}]}}
            def evaluate(self, *args, **kwargs):
                return {**super().evaluate(*args, **kwargs), 'permission_generation': 1}
            def admit(self, cid, request, *, expected_generation, **kwargs):
                return self.evaluate(cid, request, **kwargs)
        with tempfile.TemporaryDirectory() as tmp, mock_patch(
                'backend.workspaces.auto_window.current_identity', return_value=window):
            svc, broker, events, actions, transports, clock = make_native_service(tmp, broker=VisionBroker())
            try:
                patch = native_profile_patch()
                svc.save_profile(patch)
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 1)
                transport = transports[0]
                transport.emit({'event_type': 'interaction.created', 'interaction_id': 'int-v1'})

                def sampler(**kwargs):
                    frame = {'observed_at_mono': clock.t, 'mode': kwargs.get('mode'), 'source': 'test',
                             'native_jpeg_base64': base64.b64encode(jpeg_bytes()).decode('ascii'),
                             'frame_sha256': 'hash-v1', 'identity': {'window_id': 1, 'pid': 2}}
                    return frame

                denied = svc.perceive(sid, capture=True, sampler=sampler)
                self.assertFalse(denied.get('sampled'))
                self.assertEqual(denied.get('reason'), 'screen_consent_required')
                denied_share = svc.set_screen_share(sid, True)
                self.assertFalse(denied_share.get('ok'))
                self.assertEqual(denied_share.get('reason'), 'screen_consent_required')
                self.assertFalse(transport.events('input.video.append'))
                self.assertNotIn('native_jpeg_base64', json.dumps(events, ensure_ascii=False))

                # Enable authorized vision with explicit consent and start a new session with that profile.
                patch = native_profile_patch(vision={'enabled': True, 'max_fps': 1},
                                             privacy={'consent_confirmed': True, 'send_screen': True,
                                                      'send_camera': False, 'store': False})
                svc.save_profile(patch)
                svc.stop_session(sid, 'profile_change')
                sid = create_attached(svc, events)
                wait_for(lambda: len(transports) == 2)
                transport2 = transports[1]
                svc.handle_control(sid, {'type': 'context.update', 'context': {'current_window': window}})
                transport2.emit({'event_type': 'interaction.created', 'interaction_id': 'int-v2'})
                clock.advance(2.0)
                seen = {}
                def probe(**kwargs):
                    seen['capture'] = kwargs.get('capture')
                    return {'observed_at_mono': clock.t, 'mode': kwargs.get('mode'), 'source': 'probe'}
                svc.perceive(sid, mode='rest', sampler=probe)
                self.assertFalse(seen.get('capture'))
                self.assertTrue(svc.set_screen_share(sid, True).get('screen_shared'))
                svc.perceive(sid, mode='rest', sampler=probe)
                self.assertTrue(seen.get('capture'))
                self.assertFalse(svc.set_screen_share(sid, False).get('screen_shared'))
                svc.perceive(sid, mode='rest', sampler=probe)
                self.assertFalse(seen.get('capture'))
                self.assertTrue(svc.set_screen_share(sid, True).get('screen_shared'))
                clock.advance(2.0)
                result = svc.perceive(sid, capture=True, sampler=lambda **k: {**sampler(**k), 'frame_sha256': 'hash-v2'})
                self.assertTrue(result.get('sampled'))
                video = transport2.events('input.video.append')
                self.assertEqual(len(video), 1)
                self.assertEqual(base64.b64decode(video[0]['data']), jpeg_bytes())
                self.assertNotIn('native_jpeg_base64', json.dumps(events, ensure_ascii=False))
                changed = [e for e in events if e['type'] == 'perception.changed'][-1]
                self.assertTrue(changed['native_video_forwarded'])
                self.assertFalse(changed['image_sent_to_model'])
            finally:
                svc.close()


class SystemOneIntegrationTests(unittest.TestCase):
    def test_dispatch_records_advisory_and_reflex_keeps_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            systemone = FakeSystemOne()
            svc, broker, events, actions, transports, clock = make_native_service(tmp, systemone=systemone)
            try:
                sid = create_attached(svc, events)
                actions.clear()
                svc.handle_text(sid, 'Abre Chrome')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events))
                self.assertEqual(len(actions), 1)
                decisions = [e for e in events if e['type'] == 'systemone.decision']
                self.assertTrue(decisions)
                self.assertEqual(decisions[-1]['kind'], 'intent')
                self.assertTrue(decisions[-1]['advisory_only'])
                self.assertTrue(decisions[-1]['reflex_priority'])
                plans = [e for e in events if e['type'] == 'unified.plan']
                self.assertTrue(plans)
                self.assertEqual(plans[-1]['route'], 'R0')
                self.assertEqual(plans[-1]['engine'], 'reflex')
                self.assertFalse(plans[-1]['inference'])
                self.assertEqual(plans[-1]['models_called'], [])
                snapshot = svc.session(sid).snapshot()
                self.assertEqual(snapshot['systemone']['calls'], 1)
                self.assertEqual(snapshot['systemone']['last']['kind'], 'intent')
                self.assertEqual(svc.budget(sid)['systemone']['calls'], 1)
                self.assertTrue(svc.systemone_status()['enabled'])
                decision = svc.systemone_evaluate(sid, 'stale_context', 'eso de ahí')
                self.assertTrue(decision['ok'])
                self.assertEqual(systemone.calls[-1]['kind'], 'stale_context')
                with self.assertRaises(ValueError):
                    svc.systemone_evaluate(sid, 'unknown', 'hola')
            finally:
                svc.close()

    def test_systemone_incomplete_semantic_endpoint_discards_early_snapshot_and_decodes_final(self):
        with tempfile.TemporaryDirectory() as tmp:
            decisions = {
                'semantic_endpoint': {'ok': True, 'provider': 'laya_http',
                                      'model': 'convaiinnovations/laya-multilingual',
                                      'kind': 'semantic_endpoint', 'decision': 'incomplete',
                                      'confidence': 0.91, 'route': 'auto', 'abstain': False,
                                      'reasons': [], 'queries': 2, 'state_bytes': 90, 'latency_ms': 3.0,
                                      'primary': {'decision': 'incomplete', 'confidence': 0.91, 'complete': False},
                                      'usage': {'requests': 1, 'queries': 2, 'estimated_cost_usd': 0.0}},
            }
            systemone = FakeSystemOne(decisions)
            asr = FakeASR(partials=['Abre'], final='Abre Chrome')
            svc, broker, events, actions, transports, clock = make_native_service(
                tmp, asr=asr, systemone=systemone)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=8)
                wait_for(lambda: bool(svc._sessions[sid].utterance and svc._sessions[sid].utterance.get('early_text')),
                         message='early partial missing')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=10)
                wait_for(lambda: any(e['type'] == 'transcript_final' and not e.get('native') for e in events),
                         message='final transcript missing')
                self.assertTrue(any(c['kind'] == 'semantic_endpoint' for c in systemone.calls))
                discarded = [e for e in events if e['type'] == 'early_transcript_discarded']
                self.assertTrue(discarded)
                self.assertEqual(discarded[-1]['reason'], 'systemone_incomplete')
                self.assertTrue(any(e['type'] == 'semantic_endpoint_incomplete' for e in events))
                final = [e for e in events if e['type'] == 'transcript_final' and not e.get('native')][-1]
                self.assertEqual(final['text'], 'Abre Chrome')
                self.assertFalse(final.get('early_reused'))
                self.assertTrue(any(c.startswith('live-f-') for c in asr.calls))
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
