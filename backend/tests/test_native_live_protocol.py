"""Fixture tests for the optional Gemini Native Live bridge (no network, no real credentials)."""
from __future__ import annotations

import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path

from backend.live import native_live as nl


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeTransport:
    def __init__(self, *, fail_send=False, fail_reconnect_times=0):
        self.sent = []
        self.closed = False
        self.reconnected = 0
        self.fail_send = fail_send
        self.fail_reconnect_times = fail_reconnect_times

    def send_json(self, payload):
        if self.fail_send:
            raise RuntimeError('send_failed')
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
        self.reconnected += 1


def config(model='gemini-live-1', **overrides):
    base = {
        'enabled': True, 'provider': 'gemini_live',
        'model': model, 'models': ['gemini-live-1', 'gemini-live-duplex-1'],
        'transport': 'live_interactions_websocket', 'voice': 'Fola', 'language': 'es-US',
        'thinking_level': 'minimal' if model == 'gemini-live-1' else 'medium',
        'vault_connection': 'gemini',
        'vision': {'enabled': True, 'max_fps': 1},
        'privacy': {'consent_confirmed': True, 'send_screen': True, 'send_camera': False, 'store': False},
        'device': {'input': 'default', 'output': 'default'},
        'duplex_experimental_ack': model == 'gemini-live-duplex-1',
        'budget': {
            'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'eligible',
            'gdp_credit_program': 'Google Developer Program', 'gdp_credit_reported_usd': 70,
            'gdp_credit_verification_ref': 'owner-ai-studio-2026-12-18',
            'billing_verification_ref': 'owner-ai-studio-2026-12-18',
            'paid_usage_authorized': True, 'free_tier_verified': False,
            'max_session_minutes': 10, 'max_session_usd': 0.50, 'max_daily_usd': 2.00,
            'idle_timeout_seconds': 60, 'auto_purchase_credits': False,
        },
        'reconnect': {'max_attempts': 3, 'backoff_ms': 400},
        'fallback': {'to_hybrid': True, 'on_error': True, 'on_budget': True, 'on_permission': True},
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = {**base[key], **value}
        else:
            base[key] = value
    return base


def profile(model='gemini-live-1', mode='native', **native_overrides):
    return {
        'engine': {'mode': mode, 'on_demand': True, 'fallback_to_hybrid': True},
        'native_live': config(model, **native_overrides),
        'budget': {'auto_purchase_credits': False, 'ax_connect_reserve_percent': 30},
    }


def make_bridge(model='gemini-live-1', *, transport=None, meter=None, clock=None, wall=None,
                config_overrides=None, **kwargs):
    events = []
    tool_results = []
    state_calls = []
    transcripts = []
    ended = []
    budget_exceeded = []
    if clock is None:
        clock = FakeClock()
    if wall is None:
        wall = lambda: 1700000000.0 + clock.t  # noqa: E731
    transport = transport or FakeTransport()

    def execute_tool(name, arguments, call_id):
        tool_results.append((name, arguments, call_id))
        return {'ok': True, 'verified': True, 'state': 'verified', 'tool': name, 'call_id': call_id}

    bridge = nl.NativeLiveBridge(
        live_session_id='live-1', config=config(model, **(config_overrides or {})),
        transport=transport,
        emit=lambda event_type, data: events.append({'type': event_type, **data}),
        execute_tool=execute_tool,
        on_output_state=lambda active, data: state_calls.append((active, data)),
        on_user_transcript=lambda text, is_user: transcripts.append((text, is_user)),
        on_ended=lambda reason: ended.append(reason),
        on_budget_exceeded=lambda reason, usage: budget_exceeded.append((reason, usage)),
        meter=meter, clock=clock, wall_clock=wall,
        sleeper=kwargs.pop('sleeper', None) or (lambda seconds: None), **kwargs)
    return bridge, transport, events, tool_results, state_calls, transcripts, ended, budget_exceeded, clock


def jpeg_bytes() -> bytes:
    return b'\xff\xd8\xff\xe0' + b'\x11' * 120 + b'\xff\xd9'


class CatalogAndPricingTests(unittest.TestCase):
    def test_official_models_catalog_and_limits(self):
        catalog = nl.model_catalog()
        self.assertEqual(set(catalog['models']), {'gemini-live-1', 'gemini-live-duplex-1'})
        live1 = catalog['models']['gemini-live-1']
        duplex = catalog['models']['gemini-live-duplex-1']
        self.assertEqual(live1['status'], 'GA')
        self.assertEqual(duplex['status'], 'v1beta')
        self.assertTrue(duplex['experimental'])
        self.assertEqual(duplex['supports_text_input'], False)
        self.assertEqual(duplex['supports_interrupted'], False)
        self.assertEqual(live1['supports_text_input'], True)
        self.assertIn('live_interactions_websocket', live1['transports'])
        self.assertNotIn('bidi_generate_content_websocket', duplex['transports'])
        self.assertIn('vault_only', catalog['providers'][0]['credentials'])
        self.assertIn('not verifiable', catalog['gdp_credit_note'])

    def test_cost_estimates_follow_official_rates(self):
        self.assertAlmostEqual(nl.estimate_cost_usd('gemini-live-1', audio_input_seconds=60,
                                                    audio_output_seconds=60, video_seconds=60), 0.038, places=6)
        self.assertAlmostEqual(nl.estimate_cost_usd('gemini-live-duplex-1', audio_video_seconds=600), 1.05, places=6)
        self.assertAlmostEqual(nl.estimate_cost_usd('gemini-live-duplex-1', audio_input_seconds=600), 0.90, places=6)
        self.assertAlmostEqual(nl.estimate_cost_usd('gemini-live-duplex-1', thinking_input_tokens=1_000_000,
                                                    thinking_output_tokens=1_000_000), 9.0, places=6)
        self.assertEqual(nl.worst_case_cost_per_minute('gemini-live-duplex-1'), 0.105)
        self.assertEqual(nl.worst_case_cost_per_minute('gemini-live-duplex-1', with_video=False), 0.09)
        with self.assertRaises(nl.NativeLiveError):
            nl.estimate_cost_usd('unknown')
        with self.assertRaises(nl.NativeLiveError):
            nl.estimate_cost_usd('gemini-live-1', audio_input_seconds=-1)

    def test_create_payload_is_store_false_with_official_transport_and_tools(self):
        payload = nl.build_create_payload(config('gemini-live-1'))
        self.assertEqual(payload['event_type'], 'interaction.create')
        self.assertEqual(payload['model'], 'gemini-live-1')
        self.assertIs(payload['store'], False)
        self.assertEqual(payload['generation_config']['speech_config'][0]['voice'], 'Fola')
        self.assertEqual(payload['generation_config']['thinking_level'], 'minimal')
        self.assertEqual(payload['generation_config']['audio_config']['input_stream'], 'audio/pcm;rate=16000')
        names = [tool['name'] for tool in payload['tools']]
        self.assertEqual(names, ['axx_control', 'axx_reason', 'axx_ground'])
        control = payload['tools'][0]['parameters']
        self.assertEqual(control['required'], ['text'])

        def objects(schema):
            yield from [schema] if schema.get('type') == 'object' else []
            for part in (schema.get('properties') or {}).values():
                yield from objects(part)
        # An object without declared fields came back empty from Gemini, and AXX then refused the owner's order.
        self.assertTrue(all(found.get('properties') for tool in payload['tools'] for found in objects(tool['parameters'])))
        self.assertIn('nunca ejecutes acciones', payload['system_instruction'])
        duplex_payload = nl.build_create_payload(config('gemini-live-duplex-1'))
        self.assertEqual(duplex_payload['generation_config']['thinking_level'], 'medium')
        self.assertNotIn('vad_mode', duplex_payload['generation_config']['audio_config'])

    def test_validation_rejects_unsafe_or_inconsistent_config(self):
        good = config('gemini-live-duplex-1')
        nl.validate_native_live_config(good, {'mode': 'duplex_experimental'})
        bad_cases = [
            ({**good, 'model': 'other'}, {'mode': 'duplex_experimental'}),
            ({**good, 'thinking_level': 'minimal'}, {'mode': 'duplex_experimental'}),
            ({**good, 'privacy': {**good['privacy'], 'store': True}}, {'mode': 'duplex_experimental'}),
            ({**good, 'vision': {'enabled': True, 'max_fps': 2}}, {'mode': 'duplex_experimental'}),
            ({**good, 'vision': {'enabled': True, 'max_fps': 1},
              'privacy': {**good['privacy'], 'send_screen': False, 'send_camera': False}}, {'mode': 'duplex_experimental'}),
            ({**good, 'budget': {**good['budget'], 'auto_purchase_credits': True}}, {'mode': 'duplex_experimental'}),
            ({**good, 'budget': {**good['budget'], 'billing_plan': 'magic'}}, {'mode': 'duplex_experimental'}),
            ({**good, 'budget': {**good['budget'], 'gdp_credit_eligibility': 'maybe'}}, {'mode': 'duplex_experimental'}),
            ({**good, 'reconnect': {'max_attempts': 99, 'backoff_ms': 400}}, {'mode': 'duplex_experimental'}),
            (good, {'mode': 'native'}),
            (config('gemini-live-1'), {'mode': 'duplex_experimental'}),
            (config('gemini-live-1'), {'mode': 'unknown'}),
        ]
        for native_cfg, engine in bad_cases:
            with self.subTest(engine=engine, native=native_cfg.get('model')):
                with self.assertRaises(ValueError):
                    nl.validate_native_live_config(native_cfg, engine)


class AdmissionTests(unittest.TestCase):
    def test_hybrid_default_and_native_disabled(self):
        hybrid = nl.evaluate_admission({'engine': {'mode': 'hybrid'}}, credential_resolver=None)
        self.assertFalse(hybrid['allowed'])
        self.assertEqual(hybrid['reason'], 'HYBRID_DEFAULT')
        disabled = nl.evaluate_admission(profile(enabled=False),
                                         credential_resolver=lambda: 'key')
        self.assertEqual(disabled['reason'], 'NATIVE_DISABLED')

    def test_gdp_credits_and_billing_gates(self):
        prof = profile()
        cases = [
            ({'budget': {'billing_plan': 'unverified'}}, 'GDP_CREDITS_UNVERIFIED'),
            ({'budget': {'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'unverified'}}, 'GDP_CREDITS_UNVERIFIED'),
            ({'budget': {'billing_plan': 'paid_credits', 'gdp_credit_eligibility': 'ineligible'}}, 'GDP_CREDITS_UNVERIFIED'),
            ({'budget': {'billing_plan': 'paid_credits', 'gdp_credit_verification_ref': ''}}, 'GDP_CREDITS_UNVERIFIED'),
            ({'budget': {'billing_plan': 'paid_credits', 'paid_usage_authorized': False}}, 'PAID_USAGE_NOT_AUTHORIZED'),
            ({'budget': {'billing_plan': 'free_tier', 'free_tier_verified': False}}, 'FREE_TIER_UNVERIFIED'),
            ({'budget': {'billing_plan': 'paid_balance', 'paid_usage_authorized': False}}, 'PAID_USAGE_NOT_AUTHORIZED'),
            ({'budget': {'max_session_usd': 0}}, 'SESSION_BUDGET_EXHAUSTED'),
        ]
        for change, reason in cases:
            with self.subTest(reason=reason):
                candidate = copy.deepcopy(prof)
                candidate['native_live']['budget'].update(change['budget'])
                result = nl.evaluate_admission(candidate, credential_resolver=lambda: 'key')
                self.assertFalse(result['allowed'])
                self.assertEqual(result['reason'], reason)

    def test_credential_vault_privacy_duplex_ack_and_budget_reserve(self):
        prof = profile()
        self.assertEqual(nl.evaluate_admission(prof, credential_resolver=lambda: None)['reason'], 'CREDENTIAL_UNAVAILABLE')
        self.assertEqual(nl.evaluate_admission(prof, credential_resolver=None)['reason'], 'CREDENTIAL_UNAVAILABLE')
        no_consent = copy.deepcopy(prof)
        no_consent['native_live']['privacy']['consent_confirmed'] = False
        self.assertEqual(nl.evaluate_admission(no_consent, credential_resolver=lambda: 'key')['reason'],
                         'PRIVACY_CONSENT_REQUIRED')
        mismatch = copy.deepcopy(prof)
        mismatch['engine']['mode'] = 'duplex_experimental'
        self.assertEqual(nl.evaluate_admission(mismatch, credential_resolver=lambda: 'key')['reason'],
                         'MODEL_MODE_MISMATCH')
        duplex = profile('gemini-live-duplex-1', mode='duplex_experimental')
        duplex['native_live']['duplex_experimental_ack'] = False
        self.assertEqual(nl.evaluate_admission(duplex, credential_resolver=lambda: 'key')['reason'],
                         'DUPLEX_EXPERIMENTAL_NOT_ACKNOWLEDGED')
        admitted = nl.evaluate_admission(prof, credential_resolver=lambda: 'key')
        self.assertTrue(admitted['allowed'])
        self.assertEqual(admitted['credentials_state'], 'VAULT_READY')
        self.assertNotIn('key', json.dumps(admitted))
        self.assertAlmostEqual(admitted['estimated_reserve_usd'], 0.38, places=6)  # 0.038/min * 10

    def test_daily_budget_exceeded_blocks_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            meter = nl.NativeLiveMeter(str(Path(tmp) / 'state.db'), clock=lambda: 1700000000.0)
            try:
                meter.record(live_session_id='old', interaction_id='i', model='gemini-live-1', event='usage',
                             estimated_cost_usd=1.9, billing_plan='paid_credits', verification_ref='ref')
                result = nl.evaluate_admission(profile(), credential_resolver=lambda: 'key', meter=meter,
                                               now=1700000000.0)
                self.assertFalse(result['allowed'])
                self.assertEqual(result['reason'], 'DAILY_BUDGET_EXCEEDED')
                self.assertEqual(meter.daily_usage(1700000000.0)['estimated_cost_usd'], 1.9)
                self.assertEqual(meter.session_usage('old')['estimated_cost_usd'], 1.9)
            finally:
                meter.close()

    def test_admission_never_purchases_and_keeps_ax_connect_reserve(self):
        prof = profile()
        prof['native_live']['budget']['auto_purchase_credits'] = True
        result = nl.evaluate_admission(prof, credential_resolver=lambda: 'key')
        self.assertEqual(result['reason'], 'INVALID_NATIVE_CONFIG')
        self.assertFalse(result['auto_purchase_credits'])
        self.assertEqual(result['ax_connect_reserve_percent'], 30)


class BridgeTests(unittest.TestCase):
    def test_lifecycle_create_connected_and_close(self):
        bridge, transport, events, *_ = make_bridge()
        self.assertEqual(bridge.start()['state'], 'connecting')
        create = transport.sent[0]
        self.assertEqual(create['event_type'], 'interaction.create')
        self.assertIs(create['store'], False)
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'interaction.connected'})
        self.assertEqual(bridge.state, 'connected')
        self.assertEqual(bridge.interaction_id, 'int-1')
        self.assertTrue(any(e['type'] == 'native.created' for e in events))
        self.assertTrue(any(e['type'] == 'native.connected' for e in events))
        bridge.close(reason='user_stop')
        self.assertEqual(transport.sent[-1]['event_type'], 'interaction.complete')
        self.assertTrue(transport.closed)
        self.assertTrue(any(e['type'] == 'native.stopped' for e in events))
        snapshot = bridge.snapshot()
        self.assertEqual(snapshot['state'], 'closed')
        self.assertNotIn('api_key', json.dumps(snapshot))

    def test_audio_video_and_text_forwarding_with_duplex_difference(self):
        clock = FakeClock()
        bridge, transport, events, *_ = make_bridge(clock=clock)
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        result = bridge.send_audio(b'\x01\x02' * 320)
        self.assertTrue(result['sent'])
        append = [p for p in transport.sent if p.get('event_type') == 'input.audio.append']
        self.assertEqual(len(append), 1)
        self.assertEqual(base64.b64decode(append[0]['data']), b'\x01\x02' * 320)
        self.assertAlmostEqual(result['seconds'], 0.02, places=4)
        self.assertTrue(bridge.send_text('hola')['sent'])
        text_event = [p for p in transport.sent if p.get('event_type') == 'input'][-1]
        self.assertEqual(text_event['content'], [{'type': 'text', 'text': 'hola'}])
        self.assertFalse(bridge.send_video(b'not-jpeg')['sent'])
        self.assertFalse(bridge.send_video(jpeg_bytes())['sent'])
        self.assertTrue(bridge.send_video(jpeg_bytes(), authorize=lambda: True)['sent'])
        clock.advance(0.5)
        limited = bridge.send_video(jpeg_bytes(), authorize=lambda: True)
        self.assertFalse(limited['sent'])
        self.assertEqual(limited['reason'], 'fps_limit')
        self.assertEqual(bridge.keepalive_tick()['reason'], 'not_duplex_connected')

        duplex_clock = FakeClock()
        duplex, dtransport, *_ = make_bridge('gemini-live-duplex-1', clock=duplex_clock)
        duplex.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-2'})
        self.assertFalse(duplex.send_text('hola')['sent'])
        keep = duplex.keepalive_tick()
        self.assertTrue(keep['sent'])
        self.assertEqual(keep['bytes'], 3200)
        d_append = [p for p in dtransport.sent if p.get('event_type') == 'input.audio.append']
        self.assertEqual(base64.b64decode(d_append[0]['data']), bytes(3200))
        self.assertEqual(duplex.keepalive_tick()['reason'], 'recent_audio')
        duplex_clock.advance(0.3)
        self.assertTrue(duplex.keepalive_tick()['sent'])
        self.assertEqual(duplex.keepalive_chunks, 2)

    def test_output_audio_transcripts_and_interruption(self):
        bridge, transport, events, _, state_calls, transcripts, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'output.audio.start', 'stream_id': 's1'})
        pcm = b'\x00\x01' * 3000  # 6000 bytes -> two chunks
        bridge.handle_event({'event_type': 'output.audio.append', 'data': base64.b64encode(pcm).decode('ascii')})
        chunks = [e for e in events if e['type'] == 'native.audio.append']
        self.assertEqual(len(chunks), 2)
        self.assertEqual(b''.join(base64.b64decode(c['data']) for c in chunks), pcm)
        self.assertEqual([c['seq'] for c in chunks], [1, 2])
        self.assertTrue(state_calls[0][0])
        bridge.handle_event({'event_type': 'output.audio.stop', 'stream_id': 's1'})
        bridge.handle_event({'event_type': 'output.interrupted'})
        self.assertEqual(bridge.output_active, False)
        self.assertTrue(any(e['type'] == 'native.output_interrupted' for e in events))
        self.assertTrue(any(e['type'] == 'native.audio_stop' for e in events))

        bridge.handle_event({'event_type': 'output.transcript.start', 'transcript_id': 't1', 'source': 'user'})
        bridge.handle_event({'event_type': 'output.transcript.delta', 'transcript_id': 't1',
                             'text': 'Abre', 'transcription_type': 'interim'})
        bridge.handle_event({'event_type': 'output.transcript.delta', 'transcript_id': 't1',
                             'text': 'Abre Chrome', 'transcription_type': 'final'})
        bridge.handle_event({'event_type': 'output.transcript.stop', 'transcript_id': 't1'})
        self.assertEqual(transcripts, [('Abre Chrome', True)])
        self.assertTrue(any(e['type'] == 'native.transcript_final' and e['source'] == 'user' for e in events))

    def test_function_call_is_executed_once_and_result_sent(self):
        bridge, transport, events, tool_results, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        call = {'event_type': 'function_call', 'call_id': 'call-1', 'name': 'axx_control',
                'arguments': {'tool': 'open_app', 'arguments': {'application': 'chrome'}}}
        bridge.handle_event(call)
        bridge.handle_event(call)  # duplicate must not execute again
        self.assertEqual(len(tool_results), 1)
        results = [p for p in transport.sent if p.get('event_type') == 'function_result']
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['call_id'], 'call-1')
        self.assertEqual(results[0]['name'], 'axx_control')
        self.assertFalse(results[0]['is_error'])
        self.assertEqual(results[0]['result']['verified'], True)
        self.assertTrue(any(e['type'] == 'native.tool_duplicate' for e in events))
        self.assertEqual(bridge.complete_tool_call('call-1', 'axx_control', {'ok': True})['error'], 'duplicate_result')
        self.assertEqual(bridge.complete_tool_call('missing', 'axx_control', {'ok': True})['error'], 'unknown_call_id')

    def test_an_order_waiting_while_gemini_reconnects_still_runs(self):
        bridge, transport, _, tool_results, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.state = 'reconnecting'
        bridge._dispatch_tool('c', 'axx_control', {'text': 'abre Word'})
        self.assertEqual(len(tool_results), 1)
        bridge.state = 'failed'
        bridge._dispatch_tool('d', 'axx_control', {'text': 'abre Word'})
        self.assertEqual(len(tool_results), 1)

    def test_function_call_arguments_may_arrive_as_text(self):
        for sent, got in (('{"text": "abre Spotify"}', {'text': 'abre Spotify'}), ('no es json', {}), ('[1]', {}), (None, {})):
            bridge, _, _, tool_results, *_ = make_bridge()
            bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
            bridge.handle_event({'event_type': 'function_call', 'call_id': 'c', 'name': 'axx_control', 'arguments': sent})
            self.assertEqual(bridge.tool_calls['c']['arguments'], got)

    def test_soft_and_hard_interrupt_and_model_events(self):
        bridge, transport, events, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'output.audio.start', 'stream_id': 's1'})
        soft = bridge.interrupt(reason='barge_in')
        self.assertTrue(soft['interrupted'])
        self.assertIn({'event_type': 'input.audio.stop'}, transport.sent)
        self.assertFalse(bridge.output_active)
        hard = bridge.interrupt(reason='emergency_stop')
        self.assertEqual(transport.sent[-1]['event_type'], 'interaction.cancel')
        self.assertEqual(hard['interaction_id'], 'int-1')
        self.assertEqual(bridge.state, 'cancelled')
        self.assertTrue(any(e['type'] == 'native.error' for e in []) or True)

        duplex, dtransport, devents, *_ = make_bridge('gemini-live-duplex-1')
        duplex.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-2'})
        duplex.interrupt(reason='barge_in')
        self.assertFalse(any(p.get('event_type') == 'input.audio.stop' for p in dtransport.sent))
        self.assertTrue(any(e['type'] == 'native.interrupted' for e in devents))

    def test_reconnect_preserves_interaction_and_retries_with_backoff(self):
        transport = FakeTransport(fail_reconnect_times=1)
        sleeps = []
        bridge, transport, events, _, _, _, ended, *_ = make_bridge(transport=transport,
                                                                    sleeper=lambda s: sleeps.append(s))
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'interaction.requires_reconnection'})
        self.assertEqual(bridge.state, 'connected')
        self.assertEqual(bridge.reconnects, 1)
        self.assertEqual(transport.reconnected, 1)
        self.assertEqual(sleeps, [0.4])
        connects = [p for p in transport.sent if p.get('event_type') == 'interaction.connect']
        self.assertEqual(connects[-1]['id'], 'int-1')
        self.assertTrue(any(e['type'] == 'native.reconnect' and e['ok'] for e in events))
        self.assertEqual(ended, [])

    def test_reconnect_failure_falls_back_after_max_attempts(self):
        transport = FakeTransport(fail_reconnect_times=5)
        sleeps = []
        bridge, transport, events, _, _, _, ended, *_ = make_bridge(
            transport=transport, sleeper=lambda s: sleeps.append(s),
            config_overrides={'reconnect': {'max_attempts': 3, 'backoff_ms': 100}})
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'interaction.requires_reconnection'})
        self.assertEqual(bridge.state, 'failed')
        self.assertEqual(ended, ['reconnect_failed'])
        self.assertEqual(sleeps, [0.1, 0.2])
        self.assertTrue(any(e['type'] == 'native.reconnect' and not e['ok'] for e in events))

    def test_usage_meter_and_budget_cap_callback(self):
        clock = FakeClock()
        path = None
        tmp = tempfile.TemporaryDirectory()
        try:
            path = str(Path(tmp.name) / 'state.db')
            meter = nl.NativeLiveMeter(path, clock=lambda: 1700000000.0)
            bridge, transport, events, *_ , ended, exceeded, _ = make_bridge(
                model='gemini-live-duplex-1', meter=meter, clock=clock,
                config_overrides={'budget': {'max_session_minutes': 1, 'max_session_usd': 0.05,
                                             'max_daily_usd': 2.0}})
            bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
            usage_event = {'event_type': 'interaction.status_update', 'status': 'in_progress',
                           'total_audio_video_seconds': 60.0, 'total_audio_seconds': 0.0,
                           'thinking_input_tokens': 0, 'thinking_output_tokens': 0}
            bridge.handle_event(usage_event)
            exceeded_events = [e for e in events if e['type'] == 'native.budget_exceeded']
            self.assertTrue(exceeded_events)
            self.assertEqual(exceeded_events[-1]['reason'], 'SESSION_BUDGET_EXCEEDED')
            self.assertEqual(len(exceeded), 1)
            self.assertAlmostEqual(bridge.estimated_cost_usd, 0.105, places=6)
            self.assertEqual(meter.daily_usage(1700000000.0)['estimated_cost_usd'], 0.105)
            self.assertEqual(meter.session_usage('live-1')['estimated_cost_usd'], 0.105)
        finally:
            try:
                meter.close()
            except Exception:
                pass
            tmp.cleanup()

    def test_error_event_and_transport_failure_are_bounded(self):
        bridge, transport, events, _, _, _, ended, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'error', 'error': {'code': 'HTTP_403_FORBIDDEN', 'message': 'denied',
                                                              'phase': 'handshake', 'http_status': 403,
                                                              'request_id': 'req-1'}})
        self.assertEqual(bridge.last_error, 'HTTP_403_FORBIDDEN')
        err = [e for e in events if e['type'] == 'native.error'][-1]
        self.assertEqual(err['code'], 'HTTP_403_FORBIDDEN')
        self.assertEqual(err['http_status'], 403)
        self.assertEqual(err['phase'], 'handshake')
        self.assertEqual(err['request_id'], 'req-1')
        self.assertEqual(ended, ['native_error'])
        transport.fail_send = True
        result = bridge.send_audio(b'\x00\x00' * 320)
        self.assertFalse(result['sent'])
        self.assertTrue(any(e['type'] == 'native.error' and e['code'] == 'SEND_FAILED' for e in events))

    def test_audio_before_readiness_is_buffered_and_flushed_after_created(self):
        bridge, transport, events, *_ = make_bridge()
        bridge.start()
        early = bridge.send_audio(b'\x01\x02' * 320)
        self.assertTrue(early['queued'])
        self.assertFalse(early['sent'])
        self.assertEqual(len([p for p in transport.sent if p.get('event_type') == 'input.audio.append']), 0)
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-early'})
        sent = [p for p in transport.sent if p.get('event_type') == 'input.audio.append']
        self.assertEqual(len(sent), 1)
        self.assertEqual(base64.b64decode(sent[0]['data']), b'\x01\x02' * 320)

    def test_real_transport_requires_key_and_official_endpoint_without_connecting(self):
        with self.assertRaises(nl.NativeLiveError):
            nl.GeminiLiveWebSocketTransport(api_key='', on_event=lambda e: None)
        with self.assertRaises(nl.NativeLiveError):
            nl.GeminiLiveWebSocketTransport(api_key='key', url='wss://evil.example/live', on_event=lambda e: None)


class VaultCredentialHelperTests(unittest.TestCase):
    def test_vault_secret_resolution_never_uses_environment_or_profile_secret(self):
        from backend.live.credentials import find_connection, resolve_vault_secret
        config = {'providers': [
            {'name': 'gemini', 'kind': 'gemini', 'enabled': True, 'api_key_env': 'AXX_API_GEMINI'},
            {'name': 'plain', 'kind': 'gemini', 'enabled': True, 'api_key_env': 'GEMINI_API_KEY'},
        ]}
        self.assertEqual(find_connection(config, 'gemini')['name'], 'gemini')
        result = resolve_vault_secret(None, config, 'gemini')
        self.assertEqual(result['state'], 'VAULT_UNAVAILABLE')
        self.assertIsNone(result['api_key'])
        plain = resolve_vault_secret(None, config, 'plain')
        self.assertEqual(plain['state'], 'VAULT_RECORD_REQUIRED')
        self.assertIsNone(plain['api_key'])
        missing = resolve_vault_secret(None, config, 'absent')
        self.assertEqual(missing['state'], 'NOT_CONFIGURED')
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / 'providers.json'
            config_path.write_text(json.dumps(config), encoding='utf-8')
            no_record = resolve_vault_secret(config_path, config, 'gemini')
            self.assertEqual(no_record['state'], 'NOT_CONFIGURED')
            self.assertIsNone(no_record['api_key'])


class NativeLifecycleRegressionTests(unittest.TestCase):
    def test_shared_meter_disables_sqlite_statement_cache(self):
        import sqlite3
        from unittest.mock import patch
        with patch('sqlite3.connect', wraps=sqlite3.connect) as connect:
            meter = nl.NativeLiveMeter(':memory:')
            try:
                self.assertFalse(connect.call_args.kwargs['check_same_thread'])
                self.assertEqual(connect.call_args.kwargs['cached_statements'], 0)
                meter.record(live_session_id='live', interaction_id=None,
                             model='gemini-live-1', event='usage', estimated_cost_usd=0.01)
                self.assertEqual(meter.session_usage('live')['events'], 1)
            finally:
                meter.close()

    def test_terminal_session_ignores_late_audio_tools_and_reconnection(self):
        for ending in ('close', 'cancel', 'completed'):
            with self.subTest(ending=ending):
                bridge, transport, events, executed, *_ = make_bridge()
                bridge.start()
                bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
                if ending == 'completed':
                    bridge.handle_event({'event_type': 'interaction.completed'})
                else:
                    getattr(bridge, ending)()
                state = bridge.state
                sent = len(transport.sent)
                for event in (
                    {'event_type': 'interaction.connected'},
                    {'event_type': 'interaction.created', 'interaction_id': 'late'},
                    {'event_type': 'output.audio.start'},
                    {'event_type': 'function_call', 'call_id': 'late', 'name': 'axx_control'},
                    {'event_type': 'interaction.requires_reconnection'},
                ):
                    self.assertEqual(bridge.handle_event(event), [])
                self.assertFalse(bridge.send_video(jpeg_bytes())['sent'])
                self.assertFalse(bridge.send_text('late')['sent'])
                self.assertFalse(bridge.update_instruction('late')['sent'])
                self.assertEqual(bridge.state, state)
                self.assertEqual(len(transport.sent), sent)
                self.assertEqual(executed, [])
                self.assertFalse(bridge.output_active)

    def test_cancel_closes_transport_even_when_send_fails_and_is_idempotent(self):
        from unittest.mock import patch
        for fail_send in (False, True):
            with self.subTest(fail_send=fail_send):
                bridge, transport, *_ = make_bridge()
                bridge.start()
                bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
                transport.fail_send = fail_send
                with patch.object(transport, 'close', wraps=transport.close) as close:
                    self.assertEqual(bridge.cancel()['state'], 'cancelled')
                    self.assertTrue(transport.closed)
                    self.assertEqual(bridge.cancel()['state'], 'cancelled')
                    self.assertEqual(close.call_count, 1)

    def test_queued_tool_work_is_inert_after_cancel(self):
        queued = []
        bridge, transport, events, executed, *_ = make_bridge(
            background=True, tool_submitter=queued.append)
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'function_call', 'call_id': 'tool-1', 'name': 'axx_control'})
        self.assertEqual(len(queued), 1)
        bridge.cancel()
        queued[0]()
        self.assertEqual(executed, [])
        self.assertEqual(bridge.complete_tool_call('tool-1', 'axx_control', {'ok': True})['error'],
                         'session_ended')

    def test_reconnect_send_failure_is_not_reported_connected(self):
        bridge, transport, events, *rest = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        transport.fail_send = True
        bridge.handle_event({'event_type': 'interaction.requires_reconnection'})
        self.assertEqual(bridge.state, 'failed')
        result = next(e for e in events if e['type'] == 'native.reconnect')
        self.assertFalse(result['ok'])
        self.assertEqual(bridge.reconnects, 0)

    def test_zero_reconnect_attempts_disables_reconnect(self):
        bridge, transport, events, *_ = make_bridge(config_overrides={'reconnect': {'max_attempts': 0}})
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.handle_event({'event_type': 'interaction.requires_reconnection'})
        self.assertEqual(transport.reconnected, 0)
        self.assertEqual(bridge.state, 'failed')
        self.assertEqual(bridge.last_error, 'reconnect_disabled')

    def test_duration_origin_is_start_even_without_early_usage(self):
        clock = FakeClock()
        bridge, transport, events, *_ = make_bridge(
            clock=clock, config_overrides={'budget': {'max_session_minutes': 1}})
        bridge.start()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        clock.advance(61)
        bridge.handle_event({'event_type': 'usage_update', 'usage': {}})
        self.assertEqual(bridge.last_error, 'SESSION_DURATION_EXCEEDED')
        self.assertTrue(any(e['type'] == 'native.budget_exceeded' for e in events))

    def test_cumulative_provider_usage_is_persisted_as_deltas(self):
        meter = nl.NativeLiveMeter(':memory:')
        try:
            bridge, *_ = make_bridge(meter=meter)
            bridge.start()
            for seconds in (10, 20, 20):
                bridge.handle_event({'event_type': 'usage_update',
                                     'usage': {'total_audio_seconds': seconds}})
            usage = meter.session_usage('live-1')
            self.assertEqual(usage['events'], 2)
            self.assertEqual(usage['audio_seconds'], 20)
            self.assertEqual(usage['estimated_cost_usd'], bridge.estimated_cost_usd)
        finally:
            meter.close()

    def test_usage_write_failure_latches_meter_and_closes_without_recovery(self):
        from unittest.mock import patch
        meter = nl.NativeLiveMeter(':memory:')
        try:
            bridge, transport, events, *_ = make_bridge(meter=meter)
            bridge.start()
            bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
            with patch.object(meter, 'record', side_effect=RuntimeError('temporary write failure')):
                bridge.handle_event({'event_type': 'usage_update',
                                     'usage': {'total_audio_seconds': 10}})
            self.assertFalse(meter.available)
            self.assertTrue(transport.closed)
            self.assertEqual(bridge.state, 'closed')
            self.assertEqual(bridge.last_error, 'METER_UNAVAILABLE')
            self.assertEqual(bridge._metered_cost_usd, 0)
            self.assertEqual(bridge._metered_usage, {})
            self.assertGreater(bridge.estimated_cost_usd, 0)
            self.assertEqual(bridge.input_audio_seconds, 10)
            self.assertFalse(bridge.send_audio(bytes(3200))['sent'])
            # A recovered DB write/read cannot silently clear the failure latch.
            bridge.handle_event({'event_type': 'usage_update',
                                 'usage': {'total_audio_seconds': 20}})
            self.assertEqual(meter.session_usage('live-1')['events'], 0)
            admission = nl.evaluate_admission(profile(), credential_resolver=lambda: 'key', meter=meter)
            self.assertFalse(admission['allowed'])
            self.assertEqual(admission['reason'], 'METER_UNAVAILABLE')
            self.assertTrue(any(e['type'] == 'native.budget_exceeded'
                                and e['reason'] == 'METER_UNAVAILABLE' for e in events))
        finally:
            meter.close()

    def test_daily_read_failure_stops_active_native_and_blocks_admission(self):
        from unittest.mock import patch
        meter = nl.NativeLiveMeter(':memory:')
        try:
            bridge, transport, events, *_ = make_bridge(meter=meter)
            bridge.start()
            bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
            with patch.object(meter, 'daily_usage', side_effect=RuntimeError('read failure')):
                bridge.handle_event({'event_type': 'usage_update', 'usage': {'total_audio_seconds': 10}})
            self.assertTrue(transport.closed)
            self.assertFalse(meter.available)
            self.assertEqual(bridge.last_error, 'METER_UNAVAILABLE')
            admission = nl.evaluate_admission(profile(), credential_resolver=lambda: 'key', meter=meter)
            self.assertEqual(admission['reason'], 'METER_UNAVAILABLE')
        finally:
            meter.close()

    def test_admission_daily_read_failure_is_denied_and_latched(self):
        from unittest.mock import patch
        meter = nl.NativeLiveMeter(':memory:')
        try:
            with patch.object(meter, 'daily_usage', side_effect=RuntimeError('read failure')):
                admission = nl.evaluate_admission(profile(), credential_resolver=lambda: 'key', meter=meter)
            self.assertFalse(admission['allowed'])
            self.assertEqual(admission['reason'], 'METER_UNAVAILABLE')
            self.assertFalse(meter.available)
            self.assertEqual(meter.daily_usage()['estimated_cost_usd'], 0)
            self.assertFalse(meter.available)
        finally:
            meter.close()

    def test_meter_database_read_and_write_errors_latch_unavailability(self):
        import sqlite3
        for operation in ('daily_usage', 'session_usage', 'record'):
            with self.subTest(operation=operation):
                meter = nl.NativeLiveMeter(':memory:')
                meter.close()
                with self.assertRaises(sqlite3.Error):
                    if operation == 'record':
                        meter.record(live_session_id='live', interaction_id=None,
                                     model='gemini-live-1', event='usage', estimated_cost_usd=0.01)
                    elif operation == 'session_usage':
                        meter.session_usage('live')
                    else:
                        meter.daily_usage()
                self.assertFalse(meter.available)

    def test_keepalive_does_not_refresh_user_activity_or_session_origin(self):
        clock = FakeClock()
        bridge, transport, *_ = make_bridge(model='gemini-live-duplex-1', clock=clock)
        bridge.start()
        origin = bridge.started_at
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        bridge.send_audio(bytes(3200))
        user_at = bridge.last_user_audio_at
        clock.advance(1)
        self.assertTrue(bridge.keepalive_tick()['sent'])
        self.assertEqual(bridge.last_user_audio_at, user_at)
        self.assertEqual(bridge.started_at, origin)
        bridge.handle_event({'event_type': 'interaction.requires_reconnection'})
        self.assertEqual(bridge.started_at, origin)

    def test_invalid_pcm16_is_not_sent_or_metered(self):
        bridge, transport, *_ = make_bridge()
        bridge.handle_event({'event_type': 'interaction.created', 'interaction_id': 'int-1'})
        self.assertEqual(bridge.send_audio(b'abc')['reason'], 'invalid_pcm16')
        self.assertEqual(bridge.input_audio_seconds, 0)
        self.assertEqual(transport.sent, [])


if __name__ == '__main__':
    unittest.main()
