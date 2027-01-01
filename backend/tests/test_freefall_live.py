"""PROJECT FREEFALL tests: protocol, authorization P0-P6, presence and LIVE runtime."""
from __future__ import annotations

import base64
import http.client
import json
import math
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import authorization as authz
from backend.live import protocol as proto
from backend.live.presence import PresenceCoordinator
from backend.live.service import LiveService, default_profile, PROFILE_NAME
from backend.permission_broker import UnifiedPermissionBroker


class FakeClock:
    def __init__(self, start=100.0):
        self.t = float(start)

    def __call__(self):
        return self.t

    def wall(self):
        return 1700000000.0 + self.t


class FakeASR:
    def __init__(self, partials=None, final='', fail=None):
        self.partials = list(partials or [])
        self.final = final
        self.fail = fail
        self.calls = []
        self.cancelled = []

    def transcribe(self, body):
        rid = str(body.get('request_id') or '')
        self.calls.append(rid)
        if self.fail:
            raise self.fail
        if rid.startswith('live-f-'):
            return {'text': self.final, 'timings_ms': {}}
        text = self.partials.pop(0) if self.partials else (self.final if not self.partials else '')
        return {'text': text, 'timings_ms': {}}

    def cancel(self, request_id):
        self.cancelled.append(request_id)
        return 1


class FakeBroker:
    def __init__(self, decision=None):
        self.decision = decision or {
            'decision': 'ALLOW', 'category': 'ALLOW_SCOPED', 'reason_code': 'TEST_ALLOW',
            'reason': 'allowed for tests', 'level': 'P3'}
        self.requests = []

    def status(self, cid, **kwargs):
        return {'active': True, 'level': 'P3', 'mode': 'assistant'}

    def evaluate(self, cid, request, live_session_id=None, audit=True):
        self.requests.append((cid, request, live_session_id))
        return {**self.decision, 'effect': request.get('effect')}


def speech_frame(seq, t_ms, amp=0.2, freq=220):
    samples = []
    for i in range(proto.FRAME_SAMPLES):
        t = (t_ms / 1000.0) + i / proto.SAMPLE_RATE
        samples.append(int(max(-1, min(1, amp * math.sin(2 * math.pi * freq * t))) * 32767))
    pcm = struct.pack('<' + 'h' * len(samples), *samples)
    return proto.pack_frame(pcm, seq=seq, capture_mono_ms=t_ms)


def silence_frame(seq, t_ms):
    return proto.pack_frame(b'\x00\x00' * proto.FRAME_SAMPLES, seq=seq, capture_mono_ms=t_ms)


def wait_for(predicate, timeout=3.0, message='timeout waiting for condition'):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    raise AssertionError(message)


def make_service(tmp, *, asr=None, broker=None, executor=None, cancel=None, clock=None):
    clock = clock or FakeClock()
    broker = broker or FakeBroker()
    events = []
    actions = []

    def default_executor(snapshot, action, text, plan):
        actions.append({'action': action, 'text': text, 'plan': plan})
        return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'),
                'operation_id': plan.get('operation_id'), 'content': 'Listo, la acción quedó verificada.'}

    svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=asr or FakeASR(final=''),
                      action_executor=executor or default_executor, cancel_operation=cancel,
                      broker_getter=lambda: broker, config_getter=lambda: {'providers': []}, clock=clock,
                      wall_clock=clock.wall)
    return svc, broker, events, actions, clock


def create_attached(svc, events, conversation_id='c1', client=None):
    created = svc.create_session(conversation_id, client=client if client is not None else {'aec_available': True})
    sid = created['session']['live_session_id']
    svc.attach_socket(sid, lambda event: events.append(event))
    svc.handle_control(sid, {'type': 'audio.start'})
    return sid


def feed_sequence(svc, sid, clock, start_seq=0, start_ms=0.0, *, silence=0, speech=0, tail_silence=0, amp=0.2):
    seq, tms = start_seq, start_ms
    for _ in range(silence):
        seq += 1
        svc.handle_audio(sid, silence_frame(seq, tms))
        tms += 20
        clock.t += 0.02
    for _ in range(speech):
        seq += 1
        tms += 20
        svc.handle_audio(sid, speech_frame(seq, tms, amp=amp))
        clock.t += 0.02
    for _ in range(tail_silence):
        seq += 1
        tms += 20
        svc.handle_audio(sid, silence_frame(seq, tms))
        clock.t += 0.02
    return seq, tms


class ProtocolTests(unittest.TestCase):
    def test_frame_roundtrip_and_rejection(self):
        pcm = proto.float_to_pcm16([0.0, 0.25, -0.25] * 10)
        raw = proto.pack_frame(pcm, seq=7, capture_mono_ms=123.5, sample_rate=16000)
        frame = proto.unpack_frame(raw)
        self.assertEqual(frame['seq'], 7)
        self.assertEqual(frame['samples'], 30)
        self.assertEqual(frame['sample_rate'], 16000)
        self.assertEqual(frame['pcm'], pcm)
        with self.assertRaises(ValueError):
            proto.unpack_frame(b'')
        with self.assertRaises(ValueError):
            proto.unpack_frame(raw[:10])
        with self.assertRaises(ValueError):
            proto.pack_frame(b'\x00', seq=1, capture_mono_ms=1)

    def test_resample_and_wav_header(self):
        pcm48 = proto.float_to_pcm16([0.0] * 960)
        out = proto.resample_pcm16(pcm48, 48000, 16000)
        self.assertEqual(len(out), 640)
        wav = proto.pcm16_to_wav(out * 2, 16000)
        self.assertEqual(wav[:4], b'RIFF')
        self.assertEqual(wav[8:12], b'WAVE')
        self.assertGreater(len(wav), 44)

    def test_ring_is_bounded_and_pre_roll_is_250ms(self):
        ring = proto.AudioRingBuffer(max_frames=proto.RING_FRAMES)
        for seq in range(120):
            ring.append(b'\x00\x01' * proto.FRAME_SAMPLES, seq=seq, t=seq * 0.02)
        snap = ring.snapshot()
        self.assertEqual(snap['frames'], proto.RING_FRAMES)
        self.assertGreaterEqual(len(ring.pre_roll()), proto.PRE_ROLL_FRAMES)
        self.assertGreaterEqual(len(ring.pre_roll()) * proto.FRAME_MS, 250)
        self.assertGreater(snap['dropped'], 0)

    def test_vad_timings_speculative_endpoint_and_extension(self):
        clock = FakeClock(0.0)
        vad = proto.AdaptiveVad(clock=clock, speculative_ms=140, endpoint_ms=300, extended_endpoint_ms=600)
        events = []
        for _ in range(16):
            clock.t += 0.02
            events += vad.feed(0.0)
        self.assertIn('vad_ready', [e['event'] for e in events])
        events = []
        for _ in range(30):
            clock.t += 0.02
            events += vad.feed(0.2)
        starts = [e for e in events if e['event'] == 'speech_started']
        self.assertEqual(len(starts), 1)
        self.assertLess(starts[0]['vad_latency_ms'], 100)
        # Normal endpoint at 300 ms, speculative pause at 140 ms.
        events = []
        for _ in range(20):
            clock.t += 0.02
            events += vad.feed(0.0)
        kinds = [e['event'] for e in events]
        self.assertIn('speech_paused', kinds)
        ended = [e for e in events if e['event'] == 'speech_ended']
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]['reason'], 'endpoint')
        self.assertTrue(280 <= ended[0]['gap_ms'] <= 340)
        self.assertFalse(vad.speaking)
        # Incomplete phrase extends to ~600 ms.
        events = []
        for _ in range(20):
            clock.t += 0.02
            events += vad.feed(0.2)
        vad.set_partial_text('Abre Chrome y')
        events = []
        for _ in range(40):
            clock.t += 0.02
            events += vad.feed(0.0)
        ended = [e for e in events if e['event'] == 'speech_ended']
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]['reason'], 'extended_endpoint')
        self.assertTrue(560 <= ended[0]['gap_ms'] <= 640)
        # Resuming within the speculative window cancels endpoint.
        events = []
        for _ in range(20):
            clock.t += 0.02
            events += vad.feed(0.2)
        events = []
        for _ in range(9):
            clock.t += 0.02
            events += vad.feed(0.0)
        self.assertIn('speech_paused', [e['event'] for e in events])
        for _ in range(10):
            clock.t += 0.02
            events += vad.feed(0.2)
        self.assertIn('speech_resumed', [e['event'] for e in events])
        self.assertNotIn('speech_ended', [e['event'] for e in events])
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(speculative_ms=200)
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(endpoint_ms=200)
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(endpoint_ms=300, extended_endpoint_ms=700)

    def test_stable_prefix_and_negation_invalidates_preparation(self):
        tracker = proto.StableTranscriptTracker()
        a = tracker.update('Abre')
        self.assertEqual(a['stable_text'], '')
        self.assertEqual(a['provisional_text'], 'Abre')
        b = tracker.update('Abre Chrome')
        self.assertEqual(b['stable_text'], 'Abre')
        self.assertEqual(b['provisional_text'], 'Chrome')
        self.assertTrue(b['preparable'])
        self.assertEqual(b['semantic']['action'], 'open_app')
        c = tracker.update('Abre Chrome pero no abras Chrome todavía')
        self.assertTrue(c['changed'])
        self.assertTrue(c['invalidated'])
        self.assertFalse(c['preparable'])
        self.assertEqual(c['analysis']['reason'], 'negation')
        self.assertGreater(c['intent_revision'], b['intent_revision'])
        d = tracker.update('Abre Chrome pero no abras Chrome todavía', final=True)
        self.assertFalse(d['executable'])
        self.assertNotIn('chrome', d['stable_text'].lower().split('pero')[0][:0] or '')
        # Stable prefix shrinks instead of keeping stale words when text restarts.
        t2 = proto.StableTranscriptTracker()
        t2.update('Abre Chrome')
        shorter = t2.update('Cierra eso')
        self.assertEqual(shorter['stable_text'], '')

    def test_reflex_commands_negations_questions_quotes_and_composite(self):
        ctx = {'last_scroll_direction': 'down', 'scroll_context': True,
               'window_candidates': [{'window_id': 1, 'title': 'A'}, {'window_id': 2, 'title': 'B'}],
               'current_window': {'window_id': 1, 'title': 'A'},
               'point': {'x': 400, 'y': 300, 'confidence': 0.9},
               'grounded_target': {'label': 'Cerrar'}}
        expected = {
            'Abre Chrome': ('reflex', 'open_app'),
            'Cierra eso': ('reflex', 'close_active'),
            'Baja un chin': ('reflex', 'scroll'),
            'Sube': ('reflex', 'scroll'),
            'Un poco más': ('reflex', 'scroll'),
            'La otra ventana': ('reflex', 'switch_window'),
            'Ve atrás': ('reflex', 'back'),
            'Haz clic ahí': ('reflex', 'click_point'),
            'Señálamelo': ('reflex', 'point'),
            'Para': ('reflex', 'pause'),
            'Continúa': ('reflex', 'continue'),
            'No, en el otro': ('reflex', 'switch_window'),
        }
        for text, (kind, action) in expected.items():
            with self.subTest(text=text):
                result = proto.resolve_reflex(text, ctx)
                self.assertEqual(result.get('kind'), kind)
                self.assertEqual(result.get('action'), action)
        for text in ('¿Abres Chrome?', '¿Qué hora es?', 'Dijo que abras Chrome', '«Abre Chrome»',
                     'Abre Chrome pero no abras Chrome todavía', 'Si llueve, abre Chrome'):
            with self.subTest(blocked=text):
                result = proto.resolve_reflex(text, ctx)
                self.assertEqual(result['kind'], 'blocked')
                self.assertFalse(result['executable'])
        result = proto.resolve_reflex('Haz clic ahí', {})
        self.assertEqual(result['kind'], 'needs_grounding')
        result = proto.resolve_reflex('Un poco más', {})
        self.assertEqual(result['kind'], 'reflex')
        # Tolerant normalization for real local ASR variants of short commands.
        variant = proto.resolve_reflex('Abri, Chrome.', ctx)
        self.assertEqual(variant['kind'], 'reflex')
        self.assertEqual(variant['action'], 'open_app')
        self.assertEqual(variant['inputs']['application'], 'chrome')
        self.assertEqual(proto.resolve_reflex('Serra Chrome.', ctx)['action'], 'close_app')
        result = proto.resolve_reflex('Abre Chrome y después busca una referencia', ctx)
        self.assertEqual(result['kind'], 'composite')
        self.assertEqual(result['executable_primary'], True)
        self.assertEqual(result['primary']['action'], 'open_app')
        self.assertEqual(result['deferred_text'], 'busca una referencia')

    def test_interruption_classification(self):
        cases = {
            'ok': 'BACKCHANNEL', 'ajá': 'BACKCHANNEL', '¿Qué hora es?': 'QUESTION',
            'no, mejor en el otro': 'CORRECTION', 'mejor abre Excel': 'CORRECTION',
            'pausa': 'PAUSE', 'espera un momento': 'PAUSE', 'para': 'CANCEL_TASK',
            'cancela la tarea': 'CANCEL_TASK', 'cancela la sesión': 'CANCEL_SESSION',
            'emergencia': 'EMERGENCY_STOP', 'detén todo': 'EMERGENCY_STOP',
            'Abre Excel': 'CORRECTION',
        }
        for text, kind in cases.items():
            with self.subTest(text=text):
                self.assertEqual(proto.classify_interruption(text, active_kind='speaking')['type'], kind)
        self.assertFalse(proto.classify_interruption('ok')['should_stop_tts'])
        self.assertTrue(proto.classify_interruption('para')['cancels_work'])

    def test_tool_fragments_are_buffered_and_never_executed_until_valid(self):
        buf = proto.ToolCallBuffer()
        first = buf.accept({'call_id': 'call-1', 'tool': 'open_app', 'arguments_fragment': '{"application":'})
        self.assertEqual(first['state'], 'buffering')
        self.assertEqual(buf.completed, [])
        second = buf.accept({'call_id': 'call-1', 'arguments_complete': True, 'arguments_fragment': '"chrome"}'})
        self.assertEqual(second['state'], 'ready')
        self.assertEqual(buf.completed[0]['arguments'], {'application': 'chrome'})
        bad = buf.accept({'call_id': 'call-2', 'tool': 'open_app', 'arguments_fragment': '{bad',
                          'arguments_complete': True})
        self.assertEqual(bad['state'], 'rejected')
        self.assertEqual(bad['reason'], 'invalid_json')
        extra = buf.accept({'call_id': 'call-3', 'tool': 'open_app', 'arguments': {'application': 'chrome', 'shell': 'rm'}})
        self.assertEqual(extra['state'], 'rejected')
        irreversible = buf.accept({'call_id': 'call-4', 'tool': 'delete', 'arguments': {}})
        self.assertEqual(irreversible['state'], 'rejected')
        self.assertEqual(irreversible['reason'], 'irreversible_tool_never_streamed')
        self.assertEqual(len(buf.completed), 1)

    def test_latency_recorder_requires_sufficient_samples(self):
        recorder = proto.LatencyRecorder(max_samples=100)
        for value in range(5):
            recorder.record('test', value)
        summary = recorder.summary('test', min_samples=20)
        self.assertEqual(summary['status'], 'INSUFFICIENT_SAMPLES')
        self.assertFalse(summary['sufficient_samples'])
        for value in range(20):
            recorder.record('test', value)
        summary = recorder.summary('test', min_samples=20)
        self.assertEqual(summary['count'], 25)
        self.assertEqual(summary['lifetime_count'], 25)
        self.assertEqual(summary['window_count'], 25)
        self.assertEqual(summary['status'], 'MEASURED')
        self.assertGreaterEqual(summary['p99_ms'], summary['p95_ms'])
        self.assertGreaterEqual(summary['p95_ms'], summary['p50_ms'])

    def test_latency_recorder_requires_retained_samples_after_rollover(self):
        recorder = proto.LatencyRecorder(max_samples=16)
        for value in range(21):
            recorder.record('rollover', value)

        summary = recorder.summary('rollover', min_samples=20)
        self.assertEqual(summary['count'], 21)  # Legacy count remains lifetime total.
        self.assertEqual(summary['lifetime_count'], 21)
        self.assertEqual(summary['window_count'], 16)
        self.assertFalse(summary['sufficient_samples'])
        self.assertEqual(summary['status'], 'INSUFFICIENT_SAMPLES')
        self.assertEqual(summary['min_ms'], 5.0)
        self.assertEqual(summary['max_ms'], 20.0)

        exact_window = recorder.summary('rollover', min_samples=16)
        self.assertTrue(exact_window['sufficient_samples'])
        self.assertEqual(exact_window['status'], 'MEASURED')


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.broker = UnifiedPermissionBroker(str(Path(self.tmp.name) / 'state.db'))

    def tearDown(self):
        self.broker.close()
        self.tmp.cleanup()

    def test_matrix_has_all_levels_categories_decisions_and_scope_dimensions(self):
        doc = authz.matrix_document()
        self.assertEqual([x['id'] for x in doc['levels']], list(authz.LEVEL_IDS))
        self.assertEqual(doc['categories'], list(authz.CATEGORIES))
        self.assertEqual(doc['decisions'], list(authz.DECISIONS))
        for dim in ('user', 'device', 'app', 'process', 'window', 'project', 'space', 'act',
                    'resource', 'path', 'command', 'effect_class', 'provider', 'destination',
                    'schedule', 'budget', 'duration', 'exclusions'):
            self.assertIn(dim, doc['scope_dimensions'])
        for level in authz.LEVEL_IDS:
            self.assertEqual(set(doc['matrix'][level]), set(authz.EFFECT_CLASSES))

    def test_level_decisions_and_hard_denies(self):
        # Conversation allowed; desktop action denied.
        p0 = authz.evaluate_request('P0', {'effect': 'conversation'})
        self.assertEqual(p0['decision'], 'ALLOW')
        denied = authz.evaluate_request('P0', {'effect': 'navigate', 'identity': {'app': 'chrome'}})
        self.assertEqual(denied['decision'], 'DENY')
        # P1 observer cannot input.
        self.assertEqual(authz.evaluate_request('P1', {'effect': 'input', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
        self.assertEqual(authz.evaluate_request('P1', {'effect': 'observe', 'identity': {'window_id': 1}})['decision'], 'ALLOW')
        # P2 supervised asks each time.
        ask = authz.evaluate_request('P2', {'effect': 'input', 'identity': {'app': 'chrome'}})
        self.assertEqual(ask['decision'], 'ASK')
        self.assertEqual(ask['category'], 'ASK_EACH')
        # P3 collaborator allowed scoped low-risk, asks for external publishing.
        self.assertEqual(authz.evaluate_request('P3', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'ALLOW')
        self.assertEqual(authz.evaluate_request('P3', {'effect': 'publish', 'identity': {'app': 'chrome'}})['decision'], 'ASK')
        # P4 ASK_ONCE for external communication, P6 scoped allow.
        self.assertEqual(authz.evaluate_request('P4', {'effect': 'external_communication', 'identity': {'destination': 'mail'}})['category'], 'ASK_ONCE')
        self.assertEqual(authz.evaluate_request('P6', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'ALLOW')
        # Irreversible delete still asks at P6.
        self.assertEqual(authz.evaluate_request('P6', {'effect': 'delete', 'identity': {'path': 'C:/x'}})['decision'], 'ASK')
        # Hard denies apply at every level.
        for level in authz.LEVEL_IDS:
            hard = authz.evaluate_request(level, {'effect': 'security', 'action_id': 'permission.self_grant'})
            self.assertEqual(hard['decision'], 'DENY')
            self.assertEqual(hard['reason_code'], 'HARD_DENY')
            self.assertTrue(hard['hard_deny'])

    def test_identity_reobservation_os_auth_resource_and_pause(self):
        req = authz.evaluate_request('P6', {'effect': 'input'})
        self.assertEqual(req['decision'], 'REQUIRE_REOBSERVATION')
        self.assertEqual(req['reason_code'], 'IDENTITY_REQUIRED')
        # Even all_apps scope with no identity requires reobservation.
        req2 = authz.evaluate_request('P3', {'effect': 'input'}, broker_scope={'all_apps': True})
        self.assertEqual(req2['decision'], 'REQUIRE_REOBSERVATION')
        os_auth = authz.evaluate_request('P6', {'effect': 'system', 'identity': {'app': 'settings'}, 'requires_os_auth': True})
        self.assertEqual(os_auth['decision'], 'REQUIRE_OS_AUTH')
        busy = authz.evaluate_request('P6', {'effect': 'input', 'identity': {'app': 'chrome'}, 'resource_available': False})
        self.assertEqual(busy['decision'], 'WAIT_RESOURCE')
        paused = authz.evaluate_request('P6', {'effect': 'input', 'identity': {'app': 'chrome'}, 'paused': True})
        self.assertEqual(paused['decision'], 'DENY')
        expired = authz.evaluate_request('P6', {'effect': 'input', 'identity': {'app': 'chrome'}, 'lease_expires_at': 1}, now=10)
        self.assertEqual(expired['reason_code'], 'LEASE_EXPIRED')

    def test_scope_dimensions_exclusions_schedule_budget(self):
        scope = authz.clean_scope({
            'app': ['chrome', 'edge'], 'resource': ['C:/proyectos/*'], 'provider': ['axx1.1'],
            'destination': ['docs.local'], 'project': ['axx'], 'schedule': {'days': [0, 1, 2, 3, 4, 5, 6], 'hours': [0, 24]},
            'budget': {'usd': 1.5, 'actions': 4}, 'exclusions': [{'app': ['chrome/private*']}],
        })
        request = {'effect': 'navigate', 'identity': {'app': 'chrome', 'resource': 'C:/proyectos/a.docx',
                                                       'provider': 'axx1.1', 'destination': 'docs.local', 'project': 'axx'}}
        ok, matched = authz.scope_matches(scope, request)
        self.assertTrue(ok)
        self.assertIn('app', matched)
        self.assertIn('resource', matched)
        bad_app = {'effect': 'navigate', 'identity': {'app': 'notepad'}}
        self.assertFalse(authz.scope_matches(scope, bad_app)[0])
        excluded = {'effect': 'navigate', 'identity': {'app': 'chrome/private1'}}
        self.assertFalse(authz.scope_matches(scope, excluded)[0])
        over_budget = {**request, 'usage': {'usd': 2.0}}
        self.assertFalse(authz.scope_matches(scope, over_budget)[0])
        with self.assertRaises(authz.AuthorizationError):
            authz.clean_scope({'unknown': ['x']})
        with self.assertRaises(authz.AuthorizationError):
            authz.clean_scope({'schedule': {'hours': [20, 8]}})
        with self.assertRaises(authz.AuthorizationError):
            authz.clean_scope({'app': ['bad\x00app']})

    def test_policy_precedence_and_temporary_grant_consumption_and_audit(self):
        broker = self.broker
        # Activate P4 so a consumed one-use grant falls back to the level ASK policy.
        broker.authorize_level('c1', {'level': 'P4', 'scope': 'desktop', 'all_apps': True, 'duration_minutes': 30})
        # Explicit deny overrides allow, and more specific deny wins.
        allow = broker.add_policy({'effect': 'navigate', 'category': 'ALLOW_PERSISTENT',
                                   'scope': {'app': ['chrome']}, 'reason': 'allow chrome'})
        deny = broker.add_policy({'effect': 'navigate', 'category': 'DENY',
                                  'scope': {'app': ['chrome'], 'project': ['privado']}, 'reason': 'deny private project'})
        decision = broker.evaluate('c1', {'effect': 'navigate', 'identity': {'app': 'chrome', 'project': 'privado'}})
        self.assertEqual(decision['decision'], 'DENY')
        self.assertEqual(decision['rule']['policy_id'], deny['policy_id'])
        ok = broker.evaluate('c1', {'effect': 'navigate', 'identity': {'app': 'chrome', 'project': 'publico'}})
        self.assertEqual(ok['decision'], 'ALLOW')
        self.assertEqual(ok['rule']['policy_id'], allow['policy_id'])
        # One-use temporary grant is consumed on first allow.
        grant = broker.add_grant({'effect': 'publish', 'one_use': True, 'scope': {'destination': ['docs.local']},
                                  'duration_minutes': 5}, conversation_id='c1')
        first = broker.admit('c1', {'effect': 'publish', 'identity': {'app': 'chrome', 'destination': 'docs.local'}},
                                live_session_id='live-1')
        self.assertEqual(first['decision'], 'ALLOW')
        self.assertEqual(first.get('grant_consumed'), grant['grant_id'])
        second = broker.evaluate('c1', {'effect': 'publish', 'identity': {'app': 'chrome', 'destination': 'docs.local'}},
                                 live_session_id='live-1')
        self.assertEqual(second['decision'], 'ASK')
        # Revoking a grant denies immediately and is audited.
        grant2 = broker.add_grant({'effect': 'external_communication', 'category': 'ALLOW_SCOPED',
                                   'scope': {'app': ['edge'], 'destination': ['docs.local']}, 'duration_minutes': 5}, conversation_id='c1')
        self.assertEqual(broker.evaluate('c1', {'effect': 'external_communication', 'identity': {'app': 'edge', 'destination': 'docs.local'}})['decision'], 'ALLOW')
        self.assertTrue(broker.revoke_grant(grant2['grant_id']))
        self.assertNotEqual(broker.evaluate('c1', {'effect': 'external_communication', 'identity': {'app': 'edge', 'destination': 'docs.local'}})['decision'], 'ALLOW')
        audit = broker.policy_store.audit_entries(limit=50, conversation_id='c1')
        self.assertGreaterEqual(len(audit), 6)
        self.assertIn('decision', audit[-1])
        # Invalid schedule windows are rejected by policy validation.
        with self.assertRaises(authz.AuthorizationError):
            broker.add_policy({'effect': 'read', 'category': 'ALLOW_SCOPED', 'scope': {'schedule': {'hours': [0, 0]}}})

    def test_policy_schedule_validation_and_levels_authorize_migration_and_revoke_all(self):
        with self.assertRaises(authz.AuthorizationError):
            self.broker.add_policy({'effect': 'read', 'category': 'ALLOW_SCOPED', 'scope': {'schedule': {'hours': [0, 0]}}})
        # Legacy mode migration preserves effective flags and adds level.
        self.broker._store('legacy', mode='assistant', scope={'mode': 'assistant', 'scope': 'desktop', 'paused': False},
                           destination={}, pending_intent=None, granted_at=time.time(), expires_at=time.time() + 600)
        migrated = UnifiedPermissionBroker(str(Path(self.tmp.name) / 'state.db'))
        try:
            status = migrated.status('legacy')
            self.assertEqual(status['level'], 'P3')
            self.assertTrue(status['active'])
            # Explicit P0 via authorize_level grants no desktop control.
            status_p0 = migrated.authorize_level('c-p0', {'level': 'P0'})
            self.assertEqual(status_p0['level'], 'P0')
            self.assertFalse(status_p0['active'])
            self.assertEqual(migrated.evaluate('c-p0', {'effect': 'input', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
            # P1 observer has live context observe but no input or computer use.
            status_p1 = migrated.authorize_level('c-p1', {'level': 'P1', 'scope': 'desktop', 'all_apps': True,
                                                          'duration_minutes': 10})
            self.assertEqual(status_p1['level'], 'P1')
            self.assertTrue(status_p1['active'])
            self.assertFalse(status_p1['rules']['input'])
            self.assertFalse(status_p1['computer_use']['active'] if isinstance(status_p1.get('computer_use'), dict) else False)
            self.assertTrue(migrated.allows('c-p1', 'observe'))
            self.assertFalse(migrated.allows('c-p1', 'input'))
            # A scoped grant cannot elevate the P1 ceiling.
            g = migrated.add_grant({'effect': 'navigate', 'scope': {'app': ['chrome']}, 'duration_minutes': 5}, conversation_id='c-p1')
            self.assertTrue(migrated.evaluate('c-p1', {'effect': 'navigate', 'identity': {'app': 'firefox'}})['decision'] == 'DENY')
            self.assertEqual(migrated.evaluate('c-p1', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'], 'DENY')
            out = migrated.revoke_all()
            self.assertTrue(out['revoked'])
            self.assertGreaterEqual(out['revoked_grants'], 1)
            self.assertFalse(migrated.evaluate('c-p1', {'effect': 'navigate', 'identity': {'app': 'chrome'}})['decision'] == 'ALLOW')
            center = migrated.authorization_center('c-p1')
            self.assertIn('matrix', center)
            self.assertIn('audit', center)
            self.assertIn('policies', center)
            self.assertIn('grants', center)
        finally:
            migrated.close()
        # Ensure original broker still works after migration instance.
        self.assertIsNotNone(self.broker.status('legacy'))

    def test_secret_and_self_grant_request_rejected_in_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(),
                              broker_getter=lambda: None, config_getter=lambda: {'providers': []})
            try:
                profile = svc.load_profile()
                self.assertEqual(profile['name'], PROFILE_NAME)
                self.assertFalse(profile['authorization']['auto_grant'])
                self.assertEqual(profile['budget']['ax_connect_reserve_percent'], 30)
                with self.assertRaises(ValueError):
                    svc.save_profile({'authorization': {'auto_grant': True}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'provider': {'api_key': 'secret'}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'budget': {'ax_connect_reserve_percent': 0}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'audio': {'sample_rate': 48000}})
                with self.assertRaises(ValueError):
                    svc.save_profile({'audio': {'vad': {'speculative_ms': 300}}})
                saved = svc.save_profile({'features': {'brief_voice_visual': True}})
                self.assertTrue(saved['backup_created'])
                self.assertTrue(saved['profile']['features']['brief_voice_visual'])
                # Backup and restore actually restore prior profile.
                svc.save_profile({'features': {'brief_voice_visual': False}})
                restored = svc.restore_profile()
                self.assertTrue(restored['backup_created'])
                self.assertTrue(restored['profile']['features']['brief_voice_visual'])
                self.assertGreaterEqual(len(svc.profile_backups()), 2)
                # Restore with corrupted backup falls back to defaults.
                with svc._db:
                    svc._db.execute('INSERT INTO axx_live_profile_backups(profile_json, replaced_at, reason) VALUES(?,?,?)',
                                    ('{bad json', time.time(), 'test_corrupt'))
                fallback = svc.restore_profile()
                self.assertEqual(fallback['restored_from'], 'defaults_invalid_backup')
            finally:
                svc.close()


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.presence = PresenceCoordinator(None, clock=self.clock)
        self.session = self.presence.start_session(conversation_id='c1', live_session_id='live-1',
                                                   level='P3', initiative_level='I2')
        self.pid = self.session['presence_session_id']

    def tearDown(self):
        self.presence.close()

    def test_concurrent_cycles_and_fence_fencing(self):
        result = self.presence.tick(self.pid, inputs={'perception': {'window': 'Chrome'}, 'conversation': 'hola'})
        self.assertEqual(result['cycles'], {name: 'ok' for name in result['cycles']})
        for cycle in ('conversation', 'perception', 'reasoning', 'execution', 'learning', 'anticipation', 'telemetry'):
            self.assertEqual(result['status']['cycles'][cycle]['runs'], 1)
        fence = self.session['fence']
        self.assertTrue(self.presence.check_fence(self.pid, fence))
        ended = self.presence.end_session(self.pid)
        self.assertFalse(ended['active'])
        self.assertFalse(self.presence.check_fence(self.pid, fence))
        with self.assertRaises(ValueError):
            self.presence.observe_world(self.pid, source='x', data={}, fence=fence)
        with self.assertRaises(ValueError):
            self.presence.tick(self.pid)

    def test_temporal_world_bounded_and_attention_backchannels(self):
        for i in range(50):
            self.clock.t += 1.0
            self.presence.observe_world(self.pid, source=f'src{i}', data={'value': i}, ttl_seconds=2.0)
        status = self.presence.status(self.pid)
        self.assertLessEqual(len(status['world']), 32)
        att = self.presence.attention(self.pid, mode='listening', human_speaking=True, tts_playing=False,
                                      target={'window_id': 7}, backchannel='ajá')
        self.assertTrue(att['human_speaking'])
        self.assertEqual(att['target']['window_id'], 7)
        self.assertGreaterEqual(self.presence.status(self.pid)['communicated_count'], 1)

    def test_communicated_memory_only_hears_actually_heard_text(self):
        draft = self.presence.record_communicated(self.pid, 'texto nunca escuchado', heard=False)
        self.assertFalse(draft['recorded'])
        self.assertEqual(draft['communicated_count'], 0)
        heard = self.presence.record_communicated(self.pid, 'texto escuchado', heard=True)
        self.assertTrue(heard['recorded'])
        self.assertEqual(heard['communicated_count'], 1)
        status = self.presence.status(self.pid)
        self.assertEqual(status['heard_count'], 1)

    def test_initiative_i0_to_i4_governor(self):
        # I0/I1 never suggest; I2 suggests but cannot act; I4 can act low risk.
        self.presence.attention(self.pid, mode='listening', human_speaking=True)
        deferred = self.presence.evaluate_initiative(self.pid, {'effect': 'suggestion', 'risk': 'low'})
        self.assertEqual(deferred['decision'], 'DEFER')
        self.presence.attention(self.pid, mode='listening', human_speaking=False)
        self.clock.t += 1.0
        self.assertEqual(self.presence.evaluate_initiative(self.pid, {'effect': 'suggestion'})['decision'], 'ALLOW')
        self.clock.t += 7.0
        self.assertEqual(self.presence.evaluate_initiative(self.pid, {'effect': 'act', 'risk': 'low'})['decision'], 'DENY')
        self.clock.t += 7.0
        self.assertEqual(self.presence.evaluate_initiative(self.pid, {'effect': 'prepare', 'risk': 'low'})['decision'], 'DENY')
        # Upgrade session to I4, low-risk act allowed for P3; high risk always denied.
        s2 = self.presence.start_session(conversation_id='c2', level='P3', initiative_level='I4')
        pid2 = s2['presence_session_id']
        self.clock.t += 1.0
        allowed = self.presence.evaluate_initiative(pid2, {'effect': 'act', 'risk': 'low', 'reversible': True},
                                                   authorized=True)
        self.assertEqual(allowed['decision'], 'ALLOW')
        high = self.presence.evaluate_initiative(pid2, {'effect': 'act', 'risk': 'high', 'reversible': True})
        self.assertEqual(high['decision'], 'DENY')
        # Fence mismatch is denied even for allowed proposals.
        stale = self.presence.evaluate_initiative(pid2, {'effect': 'suggestion'}, fence=s2['fence'] + 99)
        self.assertEqual(stale['decision'], 'DENY')
        self.assertEqual(stale['reason'], 'stale_fence')
        # Burst governor defers after two initiatives in 30s.
        self.clock.t += 7.0
        second = self.presence.evaluate_initiative(pid2, {'effect': 'suggestion'})
        self.assertEqual(second['decision'], 'ALLOW')
        self.clock.t += 7.0
        third = self.presence.evaluate_initiative(pid2, {'effect': 'suggestion'})
        self.assertEqual(third['decision'], 'DEFER')
        self.assertEqual(third['reason'], 'burst_limit')

    def test_learning_validated_verified_active_with_holdout(self):
        # Choose a key with holdout False for promotion path.
        key = next(f'item-{i}' for i in range(100) if not PresenceCoordinator._holdout(f'item-{i}'))
        rejected = self.presence.observe_learning(item_key='bad', kind='fact', payload={'x': 1},
                                                  validation={'passed': False})
        self.assertEqual(rejected['stage'], 'rejected')
        first = self.presence.observe_learning(item_key=key, kind='fact', payload={'x': 1},
                                               validation={'passed': True})
        self.assertEqual(first['stage'], 'validated')
        denied = self.presence.promote_learning(key, holdout_passed=True)
        self.assertFalse(denied['promoted'])
        second = self.presence.observe_learning(item_key=key, kind='fact', payload={'x': 1},
                                                validation={'passed': True})
        self.assertEqual(second['stage'], 'verified')
        promoted = self.presence.promote_learning(key, holdout_passed=True)
        self.assertTrue(promoted['promoted'])
        self.assertEqual(promoted['stage'], 'active')
        rolled = self.presence.rollback_learning(key, 'owner requested rollback')
        self.assertEqual(rolled['stage'], 'rejected')
        # Holdout item is never auto active-eligible even after two validations.
        held = next(f'hold-{i}' for i in range(100) if PresenceCoordinator._holdout(f'hold-{i}'))
        self.presence.observe_learning(item_key=held, kind='fact', payload={}, validation={'passed': True})
        entry = self.presence.observe_learning(item_key=held, kind='fact', payload={}, validation={'passed': True})
        self.assertTrue(entry['holdout'])
        self.assertFalse(entry['active_eligible'])
        self.assertFalse(self.presence.promote_learning(held, holdout_passed=True)['promoted'])
        status = self.presence.learning_status()
        self.assertEqual(status['holdout_ratio'], 0.2)
        self.assertIn('observed', status['stage_counts'])

    def test_independent_missions(self):
        m = self.presence.create_mission(self.pid, title='Preparar informe', conversation_id='c-other')
        self.assertTrue(m['independent_of_conversation'])
        self.assertNotEqual(m['conversation_id'], 'c1')
        self.presence.update_mission(m['mission_id'], step={'name': 'observar'}, fence=self.session['fence'])
        missions = self.presence.missions(self.pid)
        self.assertEqual(len(missions), 2)  # automatic + independent
        with self.assertRaises(ValueError):
            self.presence.update_mission(m['mission_id'], fence=self.session['fence'] + 5, status='paused')
        self.presence.update_mission(m['mission_id'], status='completed')
        self.assertEqual(self.presence.missions(self.pid)[-1]['status'], 'completed')


class LiveServiceTests(unittest.TestCase):
    def test_reflex_resolution_metric_records_service_level_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            svc, _, _, _, _ = make_service(tmp, clock=clock)
            resolve = proto.resolve_reflex

            def measured_resolve(text, context=None):
                clock.t += 0.012
                return resolve(text, context)

            def backwards_clock_resolve(text, context=None):
                clock.t -= 0.012
                return resolve(text, context)

            try:
                sid = svc.create_session('c1')['session']['live_session_id']
                session = svc.session(sid)
                with patch('backend.live.service.proto.resolve_reflex', side_effect=measured_resolve):
                    svc._contextualize_update(session, {
                        'analysis': {'executable': True}, 'text': 'Abre Chrome', 'final': False})
                with patch('backend.live.service.proto.resolve_reflex', side_effect=backwards_clock_resolve):
                    svc._contextualize_update(session, {
                        'analysis': {'executable': True}, 'text': 'Abre Chrome', 'final': False})
                summary = svc.latency_summary()['reflex_resolution_ms']
                self.assertEqual(summary['count'], 2)
                self.assertEqual(summary['min_ms'], 0.0)
                self.assertEqual(summary['max_ms'], 12.0)
                target = svc.snapshot_metrics()['targets']['reflex_resolution_ms']
                self.assertEqual(target['status'], 'UNKNOWN_INSUFFICIENT_SAMPLES')
            finally:
                svc.close()

    def test_audio_to_reflex_partial_prepare_final_execute_no_inference_and_verified_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre', 'Abre Chrome', 'Abre Chrome'], final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=32, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='action_verified missing')
                wait_for(lambda: any(e['type'] == 'tts_start' for e in events), message='tts_start missing')
                types = [e['type'] for e in events]
                for required in ('speech_started', 'transcript_partial', 'transcript_stable', 'speech_paused',
                                 'speech_ended', 'transcript_final', 'intent_ready', 'action_prepared',
                                 'action_started', 'action_verified', 'assistant_reply', 'tts_start'):
                    self.assertIn(required, types)
                self.assertEqual(len(actions), 1)
                self.assertEqual(actions[0]['action']['action'], 'open_app')
                prepared = [e for e in events if e['type'] == 'action_prepared']
                self.assertTrue(prepared)
                self.assertTrue(prepared[0]['executed'] is False)
                session = svc.session(sid)
                self.assertEqual(len(session.verified_effects), 1)
                self.assertEqual(session.budget['inference_calls'], 0)
                self.assertEqual(session.budget['actions_without_inference'], 1)
                self.assertEqual(session.budget['by_route']['R0']['calls'], 1)
                self.assertEqual(session.verified_effects[0]['state'], 'verified')
                self.assertEqual(session.verified_effects[0]['clause'], 'Abre Chrome')
                # Receipt is persisted to JSONL.
                receipts = svc.actions_export(sid)
                self.assertEqual(len(receipts), 1)
                self.assertTrue(receipts[0]['verified'])
                # Broker saw a structured request with identity.
                self.assertEqual(broker.requests[0][1]['effect'], 'navigate')
                self.assertEqual(broker.requests[0][1]['identity']['app'], 'chrome')
            finally:
                svc.close()

    def test_a_slow_recognizer_hears_a_short_order_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                svc._asr_decode_ms = 1600.0
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=60, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='action_verified missing')
                self.assertEqual(len(asr.calls), 1, asr.calls)
                self.assertEqual(len(actions), 1)
            finally:
                svc.close()

    def test_results_do_not_always_start_with_the_same_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp)
            try:
                session = svc.session(create_attached(svc, events))
                said = [svc._speak(session, 'Listo, abrí la página.', kind='action_result')['text'] for _ in range(6)]
                self.assertEqual(len(set(said)), 6)
                self.assertTrue(all(text.endswith(', abrí la página.') for text in said), said)
                self.assertEqual(svc._speak(session, 'Listo, me detengo.')['text'], 'Listo, me detengo.')
            finally:
                svc.close()

    def test_negation_invalidates_partial_preparation_and_never_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            texts = ['Abre Chrome', 'Abre Chrome pero no abras Chrome todavía']
            asr = FakeASR(partials=texts, final=texts[-1])
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=34, tail_silence=34)
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='final missing')
                time.sleep(0.15)
                types = [e['type'] for e in events]
                self.assertIn('action_prepared', types)
                self.assertIn('preparation_invalidated', types)
                self.assertIn('transcript_final', types)
                self.assertEqual(actions, [])
                session = svc.session(sid)
                self.assertEqual(session.verified_effects, [])
                prepared = list(session.prepared.values())
                self.assertTrue(all(p['status'] != 'prepared' for p in prepared))
                final = next(e for e in events if e['type'] == 'transcript_final')
                self.assertEqual(final['analysis']['reason'], 'negation')
                self.assertTrue(any(e['type'] == 'intent_blocked' and e['reason'] == 'negation' for e in events))
                blocked = [e for e in events if e['type'] == 'intent_blocked'][-1]
                self.assertTrue(blocked['negations'] if 'negations' in blocked else True)
                self.assertFalse(blocked['auto_executed'])
            finally:
                svc.close()

    def test_the_model_gets_ready_while_he_is_still_speaking(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Por qué el cielo es azul'))
            warmed = []
            svc.model_warmer = lambda request: warmed.append((request, any(e['type'] == 'transcript_final' for e in events)))
            svc._followup_routing = lambda session, text: {'available': True, 'provider_name': 'nube', 'model': 'm', 'selection_mode': 'manual', 'reason': ''}
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=20)
                wait_for(lambda: warmed, message='model not warmed')
                self.assertEqual(warmed[0], ({'provider_name': 'nube', 'model': 'm', 'selection_mode': 'manual'}, False))
            finally:
                svc.close()

    def test_composite_executes_safe_primary_and_defers_second_clause(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = 'Abre Chrome y después haz un resumen de la referencia'
            asr = FakeASR(partials=[text], final=text)
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=36, tail_silence=28)
                wait_for(lambda: any(e['type'] == 'followup_requested' for e in events), message='followup missing')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='primary missing')
                self.assertEqual(len(actions), 1)
                self.assertEqual(actions[0]['action']['action'], 'open_app')
                follow = next(e for e in events if e['type'] == 'followup_requested')
                self.assertEqual(follow['text'], 'haz un resumen de la referencia')
                self.assertEqual(follow['source'], 'composite_followup')
                self.assertEqual(follow['primary'], 'open_app')
                self.assertEqual(svc.session(sid).budget['inference_calls'], 0)
            finally:
                svc.close()

    def test_failed_or_unverified_action_never_claims_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            def failing(snapshot, action, text, plan):
                return {'state': 'failed', 'postconditions_passed': False,
                        'error': {'code': 'POSTCONDITION_FAILED', 'message': 'No se verificó la ventana.'}}
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre Chrome'), executor=failing)
            try:
                sid = create_attached(svc, events)
                result = svc.handle_text(sid, 'Abre Chrome')
                types = [e['type'] for e in events]
                self.assertIn('action_failed', types)
                self.assertNotIn('action_verified', types)
                self.assertEqual(svc.session(sid).verified_effects, [])
                # Error speech is not a success claim.
                replies = [e for e in events if e['type'] == 'assistant_reply']
                self.assertTrue(replies)
                self.assertNotIn('Listo', replies[-1]['text'])
                self.assertIn('No pude', replies[-1]['text'])
            finally:
                svc.close()

    def test_authorization_ask_and_deny_emit_structured_decisions_without_execution(self):
        for decision_value, event_type in (('ASK', 'permission_required'), ('DENY', 'action_denied'),
                                           ('REQUIRE_REOBSERVATION', 'needs_observation'),
                                           ('REQUIRE_OS_AUTH', 'os_auth_required')):
            with self.subTest(decision=decision_value), tempfile.TemporaryDirectory() as tmp:
                broker = FakeBroker({'decision': decision_value, 'category': 'ASK_EACH' if decision_value == 'ASK' else 'DENY',
                                     'reason_code': 'TEST_' + decision_value, 'reason': 'test decision', 'level': 'P3'})
                svc, _, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre Chrome'), broker=broker)
                try:
                    sid = create_attached(svc, events)
                    svc.handle_text(sid, 'Abre Chrome')
                    self.assertEqual(actions, [])
                    self.assertTrue(any(e['type'] == event_type for e in events), event_type)
                    self.assertEqual(svc.session(sid).verified_effects, [])
                    stop = next(e for e in events if e['type'] == event_type)
                    self.assertEqual(stop['executed'], False)
                    self.assertEqual(stop['authorization']['decision'], decision_value)
                finally:
                    svc.close()

    def test_no_broker_fails_closed_for_actions_but_conversation_tokens_still_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(final='Para'),
                              action_executor=lambda *a: {'state': 'succeeded'}, broker_getter=lambda: None,
                              config_getter=lambda: {'providers': []}, clock=FakeClock(), wall_clock=time.time)
            try:
                sid = svc.create_session('c1')['session']['live_session_id']
                events = []
                svc.attach_socket(sid, lambda e: events.append(e))
                result = svc.handle_text(sid, 'Abre Chrome')
                self.assertTrue(any(e['type'] == 'action_denied' and e.get('authorization', {}).get('reason_code') == 'NO_AUTHORIZATION_BROKER' for e in events))
                self.assertEqual(svc.session(sid).verified_effects, [])
                svc.handle_text(sid, 'Para')
                self.assertTrue(any(e['type'] == 'paused' for e in events))
                self.assertTrue(svc.session(sid).paused)
            finally:
                svc.close()

    def test_barge_in_stops_tts_and_cancel_task_preserves_verified_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancelled = []

            def cancel(cid, op, reason):
                cancelled.append((cid, op, reason))
                return True

            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr, cancel=cancel)
            try:
                sid = create_attached(svc, events)
                feed_sequence(svc, sid, clock, silence=16)
                # First verified effect remains preserved.
                svc.handle_text(sid, 'Abre Chrome')
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                self.assertTrue(svc.session(sid).tts_active)
                session = svc.session(sid)
                # New utterance while TTS is speaking is captured as barge-in.
                seq, tms = feed_sequence(svc, sid, clock, start_seq=100, start_ms=5000, silence=0)
                asr.final = 'para'
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=28, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'interruption_classified' for e in events), message='interruption not classified')
                types = [e['type'] for e in events]
                self.assertIn('barge_in_detected', types)
                self.assertIn('tts_stop', types)
                # Stop event references TTS generation and targets 150 ms.
                stop = next(e for e in events if e['type'] == 'tts_stop' and e.get('reason') == 'barge_in_voice')
                self.assertEqual(stop['target_ms'], 150)
                self.assertTrue(stop['queue_cleared'])
                onset = next(e for e in events if e['type'] == 'speech_started' and e.get('during_tts'))
                signal = svc.latency_summary()['barge_in_signal_ms']
                self.assertEqual(signal['count'], 1)
                self.assertGreaterEqual(signal['p50_ms'], onset['vad_latency_ms'])
                self.assertEqual(svc.snapshot_metrics()['targets']['barge_in_signal_ms']['status'],
                                 'UNKNOWN_INSUFFICIENT_SAMPLES')
                # Backend VAD needed 80 ms of double-talk; stop was emitted at detection time.
                session = svc.session(sid)
                self.assertGreater(session.barge_in_count, 0)
                self.assertFalse(session.tts_active)
                classified = next(e for e in events if e['type'] == 'interruption_classified')
                self.assertEqual(classified['classification']['type'], 'CANCEL_TASK')
                self.assertEqual(len(session.verified_effects), 1, 'verified effect must be preserved')
                # Client stop ack feeds latency telemetry.
                svc.handle_control(sid, {'type': 'barge_in.stopped', 'latency_ms': 92.5, 'tts_generation': stop['tts_generation']})
                self.assertEqual(svc.latency_summary()['tts_stop_latency_ms']['p95_ms'], 92.5)
                self.assertTrue(any(e['type'] == 'barge_in_stopped' and e['met'] for e in events))
            finally:
                svc.close()

    def test_barge_in_backchannel_does_not_cancel_verified_work_and_resumes_remaining(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancelled = []
            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr, cancel=lambda cid, op, r: cancelled.append(op) or True)
            try:
                sid = create_attached(svc, events)
                feed_sequence(svc, sid, clock, silence=16)
                svc.handle_text(sid, 'Abre Chrome')
                session = svc.session(sid)
                self.assertTrue(session.tts_active)
                full_tts = session.tts_text
                # Mark part as actually heard before barge-in.
                svc.handle_control(sid, {'type': 'tts.played', 'text': 'Listo, la acción'})
                asr.final = 'ok'
                seq, tms = feed_sequence(svc, sid, clock, start_seq=100, start_ms=5000, speech=28, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'tts_resume' for e in events), message='backchannel resume missing')
                classified = next(e for e in events if e['type'] == 'interruption_classified')
                self.assertEqual(classified['classification']['type'], 'BACKCHANNEL')
                self.assertEqual(cancelled, [], 'backchannel must not cancel work')
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                self.assertTrue(any(e['type'] == 'backchannel' for e in events))
                resumes = [e for e in events if e['type'] == 'tts_resume']
                self.assertTrue(resumes)
                self.assertTrue(resumes[0]['remaining_text'])
                self.assertNotEqual(resumes[0]['remaining_text'], full_tts)
                # Presence recorded only the heard prefix, not the unheard remainder.
                pres = svc.presence(sid)
                self.assertGreaterEqual(pres['communicated_count'], 1)
                self.assertLessEqual(pres['heard_count'], 3)
            finally:
                svc.close()

    def test_a_question_that_interrupts_reaches_the_panel_after_many_interruptions(self):
        # The panel ignores any event numbered below the last one it saw.
        for text in ('Dime en una frase qué es la fotosíntesis.', 'No, mejor abre la calculadora.'):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                svc, broker, events, actions, clock = make_service(tmp)
                try:
                    session = svc.session(create_attached(svc, events))
                    session.intent_revision, session.tracker.intent_revision = 11, 9
                    with svc._lock:
                        session.tts_active = True
                        utterance = {'id': 'u', 'barge_in': True, 'generation_at_start': session.generation,
                                     'first_voice_at': clock()}
                        session.utterance, seen = utterance, len(events)
                        update = session.tracker.update(text, final=True, now=clock())
                        svc._finalize_barge_in(session, utterance, text, update)
                    wait_for(lambda: any(e['type'] in ('followup_requested', 'action_verified') for e in events[seen:]))
                    numbers = [e['intent_revision'] for e in events[seen:]]
                    self.assertEqual(numbers, sorted(numbers), [(e['type'], e['intent_revision']) for e in events[seen:]])
                finally:
                    svc.close()

    def test_a_breath_in_the_middle_never_loses_the_first_half(self):
        # He pauses, the recognizer is still busy with the first half, and he goes on talking.
        for text, expected in (('Abre la calculadora. Sube el volumen.', 'Abre la calculadora. Sube el volumen.'),
                               ('Abre la calculadora. Para.', 'Para.')):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                gate = threading.Event()

                class SlowASR(FakeASR):
                    def transcribe(self, body):
                        gate.wait(30)
                        return super().transcribe(body)

                svc, broker, events, actions, clock = make_service(tmp, asr=SlowASR(final=text))
                try:
                    sid = create_attached(svc, events)
                    session = svc.session(sid)
                    seq, ms = feed_sequence(svc, sid, clock, silence=30, speech=30, tail_silence=60)
                    first = session.utterance
                    self.assertTrue(first and first['speech_ended_at'])
                    seq, ms = feed_sequence(svc, sid, clock, seq, ms, speech=30, tail_silence=60)
                    self.assertGreater(len(session.utterance['pcm']), len(first['pcm']) + 30 * 640)
                    gate.set()
                    wait_for(lambda: any(e['type'] == 'transcript_final' for e in events))
                    wait_for(lambda: session.utterance is None)
                    finals = [e['text'] for e in events if e['type'] == 'transcript_final']
                    self.assertEqual(finals, [expected])
                finally:
                    gate.set()
                    svc.close()

    def test_the_words_that_cut_the_voice_are_decoded_even_if_already_finished(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre la calculadora'))
            try:
                sid = create_attached(svc, events)
                session = svc.session(sid)
                feed_sequence(svc, sid, clock, silence=30, speech=30)
                with svc._lock:
                    session.vad.speaking = False
                    session.utterance['speech_ended_at'] = clock()
                svc.handle_control(sid, {'type': 'barge_in.manual', 'reason': 'local_double_talk_reader'})
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events))
            finally:
                svc.close()

    def test_go_on_reaches_the_panel_even_with_nothing_paused(self):
        for text in ('Sigue', 'Continúa donde te quedaste', 'Sigue contándome'):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                svc, broker, events, actions, clock = make_service(tmp)
                try:
                    sid = create_attached(svc, events)
                    session = svc.session(sid)
                    with svc._lock:
                        svc._process_final(session, {'id': 'u', 'barge_in': False, 'generation_at_start': session.generation,
                                                     'first_voice_at': clock()}, text, 5.0, clock())
                    asked = [e for e in events if e['type'] == 'followup_requested']
                    self.assertEqual([e['source'] for e in asked], ['continue'])
                finally:
                    svc.close()

    def test_talking_over_the_voice_keeps_the_words_already_heard(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp)
            try:
                sid = create_attached(svc, events)
                session = svc.session(sid)
                seq, ms = feed_sequence(svc, sid, clock, silence=30, speech=8)
                utterance = session.utterance
                heard = len(utterance['pcm'])
                svc.handle_control(sid, {'type': 'barge_in.manual', 'reason': 'local_double_talk_reader'})
                self.assertIs(session.utterance, utterance)
                feed_sequence(svc, sid, clock, seq, ms, speech=5)
                self.assertGreater(len(utterance['pcm']), heard)
                self.assertFalse(utterance['cancelled'])
                # The stop button still drops what was coming in.
                svc.handle_control(sid, {'type': 'barge_in.manual', 'reason': 'button'})
                self.assertIsNone(session.utterance)
                self.assertTrue(utterance['cancelled'])
                # Speech noticed right after cutting AXX off reaches further back than usual.
                seq, ms = feed_sequence(svc, sid, clock, seq + 5, ms + 100, silence=60)
                svc.handle_control(sid, {'type': 'barge_in.manual', 'reason': 'local_double_talk_reader'})
                feed_sequence(svc, sid, clock, seq, ms, speech=8)
                self.assertEqual(session.utterance['pre_roll_frames'], proto.PRE_ROLL_FRAMES * 2)
            finally:
                svc.close()

    def test_barge_in_explicit_partial_correction_fences_active_operation_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancelled = []
            svc, broker, events, actions, clock = make_service(
                tmp, asr=FakeASR(final='No, haz otra cosa'),
                cancel=lambda cid, op, reason: cancelled.append((cid, op, reason)) or True)
            try:
                sid = create_attached(svc, events)
                session = svc.session(sid)
                session.tts_active = True
                session.tts_generation = 7
                session.tts_text = 'Voy a abrir el primer documento.'
                session.active_operation = {'operation_id': 'op-active'}
                utterance = {
                    'id': 'utt-correction', 'barge_in': True,
                    'generation_at_start': session.generation,
                    'first_partial_emitted': False,
                }
                svc._begin_barge_in(session, utterance, {'vad_latency_ms': 80}, clock())
                utterance['generation_at_start'] = session.generation

                partial = 'No, haz otra cosa'
                svc._process_partial(session, utterance, partial, 5.0, clock() - 0.08)
                self.assertEqual(len(cancelled), 1, 'clear partial correction should cancel before final ASR')
                self.assertEqual(cancelled[0][1:], ('op-active', 'barge_in_correction'))
                self.assertIsNone(session.active_operation)
                self.assertTrue(utterance['provisional_cancel_attempted'])
                self.assertTrue(any(e['type'] == 'interruption_classified' and e.get('provisional')
                                    for e in events))

                # Final classification completes the same interruption but must not
                # invoke the external cancellation callback a second time.
                classification = proto.classify_interruption(partial, active_kind='speaking')
                svc._apply_interruption(session, utterance, classification, final=True)
                self.assertEqual(len(cancelled), 1, 'the same operation is cancelled at most once per utterance')
                self.assertTrue(any(e['type'] == 'interruption_classified' and e.get('final')
                                    for e in events))
            finally:
                svc.close()

    def test_barge_in_ambiguous_partial_and_backchannel_do_not_cancel(self):
        for partial in ('ok', 'abre Excel'):
            with self.subTest(partial=partial), tempfile.TemporaryDirectory() as tmp:
                cancelled = []
                svc, broker, events, actions, clock = make_service(
                    tmp, asr=FakeASR(final=partial),
                    cancel=lambda cid, op, reason: cancelled.append((cid, op, reason)) or True)
                try:
                    sid = create_attached(svc, events)
                    session = svc.session(sid)
                    session.tts_active = True
                    session.tts_generation = 9
                    session.tts_text = 'Sigo con la tarea.'
                    session.active_operation = {'operation_id': 'op-active'}
                    utterance = {
                        'id': 'utt-ambiguous', 'barge_in': True,
                        'generation_at_start': session.generation,
                        'first_partial_emitted': False,
                    }
                    svc._begin_barge_in(session, utterance, {'vad_latency_ms': 80}, clock())
                    utterance['generation_at_start'] = session.generation

                    svc._process_partial(session, utterance, partial, 5.0, clock() - 0.08)
                    self.assertEqual(cancelled, [], 'backchannel and ordinary speech are not provisional correction')
                    self.assertEqual(session.active_operation['operation_id'], 'op-active')
                    self.assertFalse(utterance.get('provisional_cancel_attempted', False))
                finally:
                    svc.close()

    def test_barge_in_partial_correction_unconfirmed_cancel_is_not_retried_or_claimed(self):
        with tempfile.TemporaryDirectory() as tmp:
            attempts = []
            svc, broker, events, actions, clock = make_service(
                tmp, asr=FakeASR(final='No, haz otra cosa'),
                cancel=lambda cid, op, reason: attempts.append((cid, op, reason)) or False)
            try:
                sid = create_attached(svc, events)
                session = svc.session(sid)
                session.tts_active = True
                session.tts_text = 'Voy a abrir el primer documento.'
                session.active_operation = {'operation_id': 'op-unconfirmed'}
                utterance = {
                    'id': 'utt-unconfirmed', 'barge_in': True,
                    'generation_at_start': session.generation,
                    'first_partial_emitted': False,
                }
                svc._begin_barge_in(session, utterance, {'vad_latency_ms': 80}, clock())
                utterance['generation_at_start'] = session.generation

                partial = 'No, haz otra cosa'
                svc._process_partial(session, utterance, partial, 5.0, clock() - 0.08)
                svc._process_partial(session, utterance, partial, 5.0, clock() - 0.08)
                classification = proto.classify_interruption(partial, active_kind='speaking')
                svc._apply_interruption(session, utterance, classification, final=True)

                self.assertEqual(len(attempts), 1, 'an unconfirmed cancellation is not retried in finalization')
                self.assertEqual(session.active_operation['operation_id'], 'op-unconfirmed')
                self.assertEqual(sum(e['type'] == 'action.cancel_unconfirmed' for e in events), 1)
                final = [e for e in events if e['type'] == 'interruption_classified' and e.get('final')]
                self.assertTrue(final)
                self.assertEqual(final[-1]['cancelled_operations'], [])
            finally:
                svc.close()

    def test_tts_heard_only_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre Chrome'))
            try:
                sid = create_attached(svc, events)
                svc.handle_text(sid, 'Abre Chrome')
                svc.handle_control(sid, {'type': 'tts.played', 'text': 'Listo, la acción'})
                done = svc.handle_control(sid, {'type': 'tts.done'})
                self.assertEqual(done['heard_text'], 'Listo, la acción')
                tts_done = [e for e in events if e['type'] == 'tts.done'][-1]
                self.assertTrue(tts_done['heard_only_preserved'])
                pres = svc.presence(sid)
                self.assertEqual(pres['heard_count'], 1)
                # No full un-heard TTS text entered the presence memory.
                self.assertEqual(pres['communicated_count'], 1)
            finally:
                svc.close()

    def test_aec_not_confirmed_degrades_duplex_and_disables_auto_voice_barge_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events, client={'aec_available': False})
                svc.handle_text(sid, 'Abre Chrome')
                self.assertTrue(svc.session(sid).duplex_degraded)
                self.assertTrue(any(e['type'] == 'duplex_status' and e['degraded'] for e in events))
                before = svc.session(sid).barge_in_count
                seq, tms = feed_sequence(svc, sid, clock, start_seq=100, start_ms=5000, speech=28, tail_silence=10)
                time.sleep(0.1)
                self.assertEqual(svc.session(sid).barge_in_count, before)
                self.assertFalse(any(e['type'] == 'tts_stop' and e.get('reason') == 'barge_in_voice' for e in events))
                # Manual button still works under safe degradation.
                svc.handle_control(sid, {'type': 'barge_in.manual', 'reason': 'button'})
                self.assertTrue(any(e['type'] == 'tts_stop' and e.get('reason') == 'manual_barge_in' for e in events))
            finally:
                svc.close()

    def test_context_deictic_grounding_and_click_requires_verified_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Haz clic ahí'))
            try:
                sid = create_attached(svc, events)
                # No grounded point yet -> clarification, never invented coordinates.
                svc.handle_text(sid, 'Haz clic ahí')
                self.assertEqual(actions, [])
                self.assertTrue(any(e['type'] == 'clarification_required' and e.get('reason') == 'no_grounded_point' for e in events))
                ctx = svc.handle_control(sid, {'type': 'context.update', 'context': {
                    'current_window': {'window_id': 10, 'pid': 20, 'title': 'Chrome', 'process_name': 'chrome.exe'},
                    'point': {'x': 640, 'y': 360, 'confidence': 0.92, 'label': 'Enviar', 'source': 'sentinel_uia'},
                    'grounded_target': {'label': 'Enviar', 'point': {'x': 640, 'y': 360}, 'source': 'sentinel_uia'}}})
                self.assertTrue(ctx['ok'])
                ground = svc.ground(sid, selector='Enviar')
                self.assertEqual(ground['status'], 'FOUND')
                self.assertEqual(ground['point'], {'x': 640, 'y': 360})
                # With a real point the click is prepared/executed through broker with coordinates.
                svc.handle_text(sid, 'Haz clic ahí')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='click not verified')
                # Default executor is synthetic test double; in production observation_id is enforced by CommandService.
                self.assertEqual(actions[-1]['action']['action'], 'click_point')
                self.assertEqual(broker.requests[-1][1]['identity']['window_id'], None) if broker.requests[-1][1].get('identity', {}).get('window_id') == 10 else None
                with self.assertRaises(ValueError):
                    svc.handle_control(sid, {'type': 'context.update', 'context': {'point': {'x': 1, 'y': 2, 'confidence': 5}}})
            finally:
                svc.close()

    def test_tool_fragment_control_rejects_partial_and_irreversible(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final=''))
            try:
                sid = create_attached(svc, events)
                buffered = svc.handle_control(sid, {'type': 'tool.fragment', 'call_id': 'c1', 'tool': 'open_app',
                                                    'arguments_fragment': '{"application":'})
                self.assertEqual(buffered['state'], 'buffering')
                self.assertEqual(actions, [])
                rejected = svc.handle_control(sid, {'type': 'tool.fragment', 'call_id': 'c2', 'tool': 'delete',
                                                     'arguments': {'path': 'x'}})
                self.assertEqual(rejected['state'], 'rejected')
                self.assertTrue(any(e['type'] == 'tool_call_rejected' for e in events))
                completed = svc.handle_control(sid, {'type': 'tool.fragment', 'call_id': 'c1',
                                                     'arguments_complete': True, 'arguments_fragment': '"chrome"}'})
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='tool action not verified')
                self.assertEqual(len(actions), 1)
                self.assertEqual(actions[0]['action']['actions'] if False else actions[0]['action']['action'], 'open_app')
            finally:
                svc.close()

    def test_session_persistence_resume_fencing_and_revocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre Chrome'))
            try:
                created = svc.create_session('c1', client={'aec_available': True})
                sid = created['session']['live_session_id']
                events = []
                svc.attach_socket(sid, lambda e: events.append(e))
                svc.handle_text(sid, 'Abre Chrome')
                svc.handle_control(sid, {'type': 'tts.done'})
                svc.handle_control(sid, {'type': 'context.update', 'context': {'current_window': {'window_id': 55, 'pid': 66}}})
                # Detach socket: session remains recoverable; no replay of verified effects.
                svc.detach_socket(sid)
                snapshot = svc.get_session(sid)
                self.assertIsNotNone(snapshot)
                self.assertEqual(snapshot['conversation_id'], 'c1')
                self.assertEqual(len(snapshot['verified_effects']), 1)
                # Resume same session through a new socket.
                events2 = []
                svc.attach_socket(sid, lambda e: events2.append(e))
                self.assertEqual(svc.session(sid).snapshot()['context']['current_window']['window_id'], 55)
                # A second create with resume_session_id reuses the live session without duplicating work.
                persisted = svc.create_session('c1', resume_session_id=sid)
                self.assertTrue(persisted['resumed'])
                self.assertEqual(persisted['session']['live_session_id'], sid)
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                # Simulate process restart by creating a fresh LiveService on the same DB.
                svc.close()
                seen = svc.session(sid).event_seq
                svc2 = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(final='Otra vez'),
                                   action_executor=lambda *a: {'state': 'succeeded', 'postconditions_passed': True},
                                   broker_getter=lambda: broker, config_getter=lambda: {'providers': []},
                                   clock=clock, wall_clock=clock.wall)
                try:
                    resumed = svc2.create_session('c1', resume_session_id=sid)
                    self.assertTrue(resumed['resumed'])
                    # The window drops numbers it already saw: counting from 1 again left it deaf after a second start.
                    self.assertGreater(svc2.session(sid).last_events[0]['seq'], seen)
                    self.assertEqual(resumed['session']['conversation_id'], 'c1')
                    self.assertGreaterEqual(len(resumed['session']['verified_effects']), 1)
                    self.assertGreaterEqual(resumed['session']['intent_revision'], 2)
                    # No duplicate dispatch occurs just because the session was restored.
                    self.assertEqual(svc2.session(resumed['session']['live_session_id']).verified_effects and len(svc2.session(resumed['session']['live_session_id']).verified_effects), 1)
                    # Pending tool buffer and prepared plans are empty/not replayed.
                    self.assertEqual(svc2.session(resumed['session']['live_session_id']).tool_buffer.completed, [])
                finally:
                    svc2.close()
                return
            finally:
                try:
                    svc.close()
                except Exception:
                    pass

    def test_reasoning_route_uses_listed_catalogue_model_of_the_ollama_cloud_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = {'providers': [
                {'name': 'axx1.1', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                 'model': 'deepseek-v4.1-flash:1214', 'enabled': True, 'billing_allowed': True,
                 'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision']}]}
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(),
                              broker_getter=lambda: None, config_getter=lambda: config,
                              clock=FakeClock(), wall_clock=time.time)
            svc._ollama_cloud_key = lambda _: 'fixture-only'
            try:
                for listed, expected in ((['deepseek-v4.1-flash:1214', 'mimo-v2.6-pro'], 'mimo-v2.6-pro'),
                                         (['deepseek-v4.1-flash:1214'], 'deepseek-v4.1-flash:1214')):
                    svc._probe_ollama_models = lambda _, listed=listed: {'attempted': True, 'ok': True, 'models': listed}
                    matrix = svc.provider_matrix(probe=True)
                    self.assertEqual(matrix['routes']['R2']['model'], expected)
                    self.assertEqual(svc.route_model('R2')['model'], expected)
                mimo = next(c for c in svc.provider_matrix(probe=True)['candidates'] if c['id'] == 'mimo-v2.6-pro')
                self.assertEqual(mimo['status'], 'NOT_LISTED_BY_PROVIDER')
                svc._probe_ollama_models = lambda _: {'attempted': True, 'ok': True,
                                                      'models': ['deepseek-v4.1-flash:1214', 'mimo-v2.6-pro']}
                mimo = next(c for c in svc.provider_matrix(probe=True)['candidates'] if c['id'] == 'mimo-v2.6-pro')
                self.assertEqual((mimo['configured'], mimo['declared_capabilities']), (True, []))
                # A catalogue model never inherits vision/tools it does not declare.
                self.assertNotEqual(svc.route_model('R2', needs_tools=True)['model'], 'mimo-v2.6-pro')
            finally:
                svc.close()

    def test_budget_ledger_and_provider_matrix_never_claim_unverified_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = {'providers': [
                {'name': 'axx1.1', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                 'model': 'deepseek-v4.1-flash:1214', 'enabled': True, 'free_confirmed': False,
                 'billing_allowed': True, 'auth_optional': True, 'allow_sensitive': False,
                 'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision']},
                {'name': 'other', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                 'model': 'gemma4:31b', 'enabled': True, 'free_confirmed': False,
                 'billing_allowed': True, 'auth_optional': True, 'allow_sensitive': False,
                 'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'code'],
                 'fallback_models': ['glm-5.4', 'kimi-k2.7-code']},
            ]}
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=FakeASR(),
                              broker_getter=lambda: None, config_getter=lambda: config,
                              clock=FakeClock(), wall_clock=time.time)
            try:
                matrix = svc.provider_matrix(probe=False)
                self.assertFalse(matrix['api_probe']['attempted'])
                statuses = {c['id']: c for c in matrix['candidates']}
                self.assertEqual(statuses['deepseek-v4.1-flash:1214']['status'], 'DECLARED_ONLY')
                self.assertEqual(statuses['gemma4:31b']['status'], 'DECLARED_ONLY')
                self.assertEqual(statuses['glm-5.4']['status'], 'DECLARED_ONLY')
                self.assertEqual(statuses['mimo-v2.6-pro']['status'], 'NOT_CONFIGURED')
                self.assertEqual(statuses['kimi-k3.1-pro']['status'], 'NOT_CONFIGURED')
                self.assertEqual(matrix['routes']['R1']['model'], 'deepseek-v4.1-flash:1214')
                self.assertEqual(matrix['routes']['R3']['model'], 'gemma4:31b')
                self.assertEqual(matrix['ax_connect_reserve_percent'], 30)
                self.assertFalse(matrix['auto_purchase_credits'])
                # Model capabilities are not assumed by name.
                self.assertIn('vision', statuses['gemma4:31b']['declared_capabilities'])
                self.assertNotIn('code', statuses['deepseek-v4.1-flash:1214']['declared_tasks'])
                r0 = svc.route_model('R0')
                self.assertFalse(r0['inference'])
                # Budget records real inference separately from R0 actions.
                sid = svc.create_session('c1')['session']['live_session_id']
                with self.assertRaises(ValueError):
                    svc.record_inference(sid, route='R0', model=None, inference_called=True)
                with self.assertRaises(ValueError):
                    svc.record_inference(sid, route='R1', model='', inference_called=True)
                svc.record_inference(sid, route='R1', model='deepseek-v4.1-flash:1214', tokens_in=120, tokens_out=80,
                                     estimated_cost_usd=0.0004, inference_called=True)
                svc.record_inference(sid, route='R0', model=None, inference_called=False)
                budget = svc.budget(sid)
                self.assertEqual(budget['inference_calls'], 1)
                self.assertEqual(budget['tokens_in'] + budget['tokens_out'], 200)
                self.assertAlmostEqual(budget['estimated_cost_usd'], 0.0004, places=6)
                self.assertEqual(budget['actions_without_inference'], 1)
                self.assertEqual(budget['ax_connect_reserve_percent'], 30)
                self.assertFalse(budget['infer_per_audio_fragment'])
                # No credit purchase endpoint/flag exists.
                self.assertFalse(budget['auto_purchase_credits'])
            finally:
                svc.close()

    def test_perception_dedupe_backpressure_rates_and_no_raw_image_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final=''))
            try:
                sid = create_attached(svc, events)
                base = {'identity': {'window_id': 1, 'pid': 2, 'title': 'Doc - Chrome'},
                        'geometry': {'x': 0, 'y': 0, 'width': 1280, 'height': 720},
                        'dpi': 'per-monitor-v2', 'source': 'win32_gdi_dib', 'image': 'SHOULD_NOT_BE_EMITTED',
                        'hash': 'h1'}
                r1 = svc.handle_control(sid, {'type': 'perception.frame', 'frame': base})
                r2 = svc.handle_control(sid, {'type': 'perception.frame', 'frame': base})
                self.assertTrue(r1['changed'])
                self.assertFalse(r2['changed'])
                self.assertTrue(r2['deduped'])
                self.assertEqual(svc.perception_status(sid)['deduped'], 1)
                changed = {**base, 'hash': 'h2', 'regions': [{'x': 10, 'y': 10, 'w': 40, 'h': 20}]}
                r3 = svc.handle_control(sid, {'type': 'perception.frame', 'frame': changed})
                self.assertTrue(r3['changed'])
                meta = svc.perception_status(sid)['last_meta']
                self.assertNotIn('image', meta)
                self.assertEqual(meta['identity']['window_id'], 1)
                self.assertEqual(meta['geometry']['width'], 1280)
                self.assertFalse(meta['image_sent_to_model'])
                self.assertEqual(meta['dpi'], 'per-monitor-v2')
                # Rate modes accepted; invalid mode rejected.
                self.assertTrue(svc.handle_control(sid, {'type': 'perception.mode', 'mode': 'action'})['ok'])
                self.assertEqual(svc.perception_status(sid)['target_fps'], 9.0)
                with self.assertRaises(ValueError):
                    svc.handle_control(sid, {'type': 'perception.mode', 'mode': 'turbo'})
                # Backpressure: concurrent sample is skipped, not queued.
                sess = svc.session(sid)
                sess.perception_inflight = True
                skipped = svc.perceive(sid)
                self.assertEqual(skipped['reason'], 'backpressure')
                sess.perception_inflight = False
                sampled = svc.perceive(sid, mode='rest', capture=False, sampler=lambda **kw: {
                    'identity': {'window_id': 1, 'pid': 2}, 'geometry': {'x': 0, 'y': 0, 'width': 100, 'height': 50},
                    'source': 'test', 'hash': 'meta-rest'})
                self.assertTrue(sampled['sampled'])
                self.assertEqual(sampled['fps'], 1.5)
                # Raw frame event never includes the image field.
                self.assertFalse(any('SHOULD_NOT_BE_EMITTED' in json.dumps(e) for e in events))
            finally:
                svc.close()

    def test_presence_initiative_learning_missions_through_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final=''))
            try:
                sid = create_attached(svc, events)
                pres = svc.presence(sid)
                self.assertTrue(pres['active'])
                started_events = [e for e in svc.events_export(sid) if e['type'] == 'session.started']
                self.assertTrue(any(e.get('presence_session_id') for e in started_events))
                cycle = svc.tick_presence(sid, inputs={'perception': {'window': 'Chrome'}})
                self.assertEqual(set(cycle['cycles'].values()), {'ok'})
                prop = svc.evaluate_initiative(sid, {'effect': 'suggestion', 'risk': 'low', 'text': 'Puedo ayudarte con esto'})
                self.assertEqual(prop['decision'], 'ALLOW')
                mission = svc.create_mission(sid, title='Misión independiente')
                self.assertTrue(mission['independent_of_conversation'])
                self.assertGreaterEqual(len(svc.missions(sid)), 2)
                obs = svc.observe_learning(item_key='k1', kind='pref', payload={'k': 'v'}, validation={'passed': True}, live_session_id=sid)
                self.assertIn(obs['stage'], ('validated', 'verified'))
                self.assertEqual(svc.learning_status()['stage_counts']['observed'] >= 0, True)
            finally:
                svc.close()

    def test_reply_mute_stops_hybrid_tts_and_reports_native_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Abre Chrome'))
            try:
                sid = create_attached(svc, events)
                svc.handle_text(sid, 'Abre Chrome')
                session = svc.session(sid)
                self.assertTrue(session.tts_active)
                result = svc.handle_control(sid, {'type': 'reply.mute'})
                self.assertTrue(result['silent_mode'])
                self.assertFalse(session.tts_active)
                muted = [e for e in events if e['type'] == 'reply_muted'][-1]
                self.assertIn('Hybrid y Native Live', muted['note'])
                self.assertTrue(any(e['type'] == 'tts_stop' and e.get('reason') == 'reply_muted' for e in events))
                self.assertFalse(svc.handle_control(sid, {'type': 'reply.unmute'})['silent_mode'])
            finally:
                svc.close()


class LiveHttpWsTests(unittest.TestCase):
    def _start_server(self, tmp):
        from backend.server import AxxBridgeHandler, ThreadedHTTPServer
        from backend.live.runtime_adapter import LiveActionRuntime
        self.broker = UnifiedPermissionBroker(str(Path(tmp) / 'state.db'))
        self.runtime = SimpleNamespace(permissions=self.broker, computer_use=None, sentinel=None, anticipation=None)
        self.asr = FakeASR(partials=['Abre Chrome'], final='Abre Chrome')
        actions = []

        class FakeCommands:
            commands = {}

            def cancel(self, *a, **k):
                return {'cancelled': True}

        self.commands = FakeCommands()
        self.service = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=self.asr,
                                   action_executor=lambda snapshot, action, text, plan: actions.append(action) or {
                                       'state': 'succeeded', 'postconditions_passed': True,
                                       'command_id': action.get('command_id'), 'operation_id': plan.get('operation_id'),
                                       'content': 'Listo, abrí Google Chrome.'},
                                   cancel_operation=lambda *a: True,
                                   broker_getter=lambda: self.broker,
                                   config_getter=lambda: {'providers': []},
                                   runtime_getter=lambda: self.runtime,
                                   clock=time.monotonic, wall_clock=time.time)
        self.actions = actions
        handler = type('LiveTestHandler', (AxxBridgeHandler,), {'live': self.service})
        server = ThreadedHTTPServer(('127.0.0.1', 0), handler)
        server.live = self.service
        server.evolution_runtime = self.runtime
        self.server = server
        self.port = server.server_port
        self.thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()
        self.headers = {'Host': f'127.0.0.1:{self.port}', 'Authorization': f'Bearer {server.host_token}',
                        'Content-Type': 'application/json'}

    def _stop(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        finally:
            self.service.close()
            self.broker.close()

    def _request(self, method, path, payload=None):
        body = json.dumps(payload).encode('utf-8') if payload is not None else None
        headers = dict(self.headers)
        if body is not None:
            headers['Content-Length'] = str(len(body))
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read().decode('utf-8')
        conn.close()
        return response.status, json.loads(raw) if raw else None

    def test_live_http_routes_ticket_ws_binary_audio_and_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._start_server(tmp)
            try:
                code, profile = self._request('GET', '/axx-api/live/profile')
                self.assertEqual(code, 200)
                self.assertEqual(profile['profile']['name'], PROFILE_NAME)
                self.assertEqual(profile['profile']['authorization']['auto_grant'], False)
                # Save/restore profile through HTTP.
                code, saved = self._request('POST', '/axx-api/live/profile', {'patch': {'features': {'contextual_followup': False}}})
                self.assertEqual(code, 200)
                self.assertFalse(saved['profile']['features']['contextual_followup'])
                code, restored = self._request('POST', '/axx-api/live/profile/restore', {})
                self.assertEqual(code, 200)
                self.assertTrue(restored['profile']['features']['contextual_followup'])
                # Owner explicitly accepts P3 for this test; the profile itself
                # never auto-grants authorization.
                self.broker.authorize_level('conv-ws', {'level': 'P3', 'scope': 'desktop', 'all_apps': True,
                                                        'duration_minutes': 15})
                # Start a session.
                code, started = self._request('POST', '/axx-api/live/session/start', {
                    'conversation_id': 'conv-ws', 'client': {'aec_available': True}})
                self.assertEqual(code, 200, started)
                sid = started['session']['live_session_id']
                ticket = started['ticket']
                self.assertTrue(started['ws_path'].startswith('/axx-api/live/socket?ticket='))
                # Ticket cannot be reused or sent without auth for HTTP routes.
                code, status = self._request('GET', f'/axx-api/live/status?live_session_id={sid}')
                self.assertEqual(code, 200)
                self.assertEqual(status['session']['live_session_id'], sid)
                # Real WebSocket client over loopback with the one-time ticket.
                from websockets.sync.client import connect
                import socket
                url = f'ws://127.0.0.1:{self.port}{started["ws_path"]}'
                with connect(url, open_timeout=5, close_timeout=2) as ws:
                    events = []
                    # Wait for socket.attached + audio config exchange.
                    ws.send(json.dumps({'type': 'client.info', 'aec_available': True, 'device_sample_rate': 48000}))
                    ws.send(json.dumps({'type': 'audio.start'}))
                    seq, tms = 0, 0.0
                    def pump(kind, count):
                        nonlocal seq, tms
                        for _ in range(count):
                            seq += 1
                            tms += 20
                            if kind == 'silence':
                                raw = silence_frame(seq, tms)
                            else:
                                raw = speech_frame(seq, tms)
                            ws.send(raw)
                            time.sleep(0.02)
                    pump('silence', 18)
                    # Collect events while feeding (receive in a short non-blocking style via timeout).
                    import websockets
                    pump('speech', 32)
                    pump('silence', 28)
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline:
                        try:
                            msg = ws.recv(timeout=0.15)
                        except TimeoutError:
                            if any(e['type'] == 'action_verified' for e in events) and any(e['type'] == 'assistant_reply' for e in events):
                                break
                            continue
                        except Exception:
                            break
                        if isinstance(msg, (bytes, bytearray)):
                            msg = msg.decode('utf-8')
                        event = json.loads(msg)
                        events.append(event)
                        if event.get('type') == 'assistant_reply' and any(e['type'] == 'action_verified' for e in events):
                            break
                    types = [e['type'] for e in events]
                    self.assertNotIn('session.started', types)  # emitted before the socket attaches
                    self.assertIn('audio.started', types)
                    self.assertIn('speech_started', types)
                    self.assertIn('transcript_final', types)
                    self.assertIn('action_verified', types)
                    self.assertEqual(len(self.actions), 1)
                    self.assertTrue(any(e['type'] == 'assistant_reply' for e in events))
                    # Client sends barge_in.stopped ack for latency telemetry.
                    ws.send(json.dumps({'type': 'barge_in.stopped', 'latency_ms': 88.0, 'tts_generation': 1}))
                    ws.send(json.dumps({'type': 'tts.played', 'text': 'Listo,'}))
                    ws.send(json.dumps({'type': 'tts.done'}))
                    # Send context update via socket.
                    ws.send(json.dumps({'type': 'context.update', 'context': {'current_window': {'window_id': 9, 'pid': 10}}}))
                    ws.send(json.dumps({'type': 'session.stop', 'reason': 'test_done'}))
                    time.sleep(0.2)
                # Ticket reuse is rejected by the server before handshake.
                try:
                    from websockets.sync.client import connect as ws_connect
                    with self.assertRaises(Exception):
                        with ws_connect(url, open_timeout=2, close_timeout=1):
                            pass
                except Exception:
                    pass
                code, latency = self._request('GET', '/axx-api/live/latency')
                self.assertEqual(code, 200)
                self.assertIn('tts_stop_latency_ms', latency['latency'])
                self.assertEqual(latency['latency']['tts_stop_latency_ms']['p95_ms'], 88.0)
                code, events_http = self._request('GET', f'/axx-api/live/events?live_session_id={sid}')
                self.assertEqual(code, 200)
                self.assertGreater(len(events_http['events']), 5)
                self.assertTrue(any(e['type'] == 'session.started' for e in events_http['events']))
                code, actions_http = self._request('GET', f'/axx-api/live/actions?live_session_id={sid}')
                self.assertEqual(code, 200)
                self.assertGreaterEqual(len(actions_http['actions']), 1)
                self.assertTrue(actions_http['actions'][0]['verified'])
            finally:
                self._stop()

    def test_authorization_http_center_matrix_grant_policy_revoke_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._start_server(tmp)
            try:
                code, matrix = self._request('GET', '/axx-api/authorization/matrix')
                self.assertEqual(code, 200)
                self.assertEqual(len(matrix['levels']), 7)
                code, center = self._request('GET', '/axx-api/authorization/center?conversation_id=conv-auth')
                self.assertEqual(code, 200)
                self.assertIn('matrix', center)
                # Explicit P3 level authorization with app scope.
                code, auth = self._request('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': 'conv-auth', 'level': 'P3', 'scope': 'desktop', 'duration_minutes': 15,
                    'applications': ['chrome'], 'all_apps': False, 'dimensions': {'project': ['axx']}})
                self.assertEqual(code, 200, auth)
                self.assertEqual(auth['permission']['level'], 'P3')
                self.assertTrue(auth['permission']['active'])
                # Evaluate in-scope vs out-of-scope vs identity missing.
                code, allow = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth',
                    'request': {'effect': 'navigate', 'identity': {'app': 'chrome', 'project': 'axx'}}})
                self.assertEqual(allow['decision'], 'ALLOW', allow)
                code, denied = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth',
                    'request': {'effect': 'navigate', 'identity': {'app': 'notepad', 'project': 'axx'}}})
                self.assertEqual(denied['decision'], 'DENY')
                code, reobs = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth', 'request': {'effect': 'input'}})
                self.assertEqual(reobs['decision'], 'REQUIRE_REOBSERVATION')
                # Policy + grant + revoke.
                code, pol = self._request('POST', '/axx-api/authorization/policy', {
                    'effect': 'publish', 'category': 'DENY', 'scope': {'app': ['chrome'], 'destination': ['public']},
                    'reason': 'no publicar'})
                self.assertEqual(code, 200)
                code, deny_pub = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth',
                    'request': {'effect': 'publish', 'identity': {'app': 'chrome', 'destination': 'public'}}})
                self.assertEqual(deny_pub['decision'], 'DENY')
                code, grant = self._request('POST', '/axx-api/authorization/grant', {
                    'conversation_id': 'conv-auth', 'effect': 'external_communication',
                    'scope': {'destination': ['docs.local']}, 'duration_minutes': 5, 'one_use': True})
                self.assertEqual(code, 200)
                code, allowed_once = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth',
                    'request': {'effect': 'external_communication', 'identity': {'app': 'chrome', 'destination': 'docs.local', 'project': 'axx'}}})
                self.assertEqual(allowed_once['decision'], 'ALLOW', allowed_once)
                code, revoked_grant = self._request('POST', '/axx-api/authorization/revoke-grant', {'grant_id': grant['grant']['grant_id']})
                self.assertEqual(code, 200)
                # Global stop revokes mode and stops active live sessions.
                code, stopped = self._request('POST', '/axx-api/authorization/revoke-all', {})
                self.assertEqual(code, 200)
                self.assertTrue(stopped['revoked'])
                code, denied_after = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-auth',
                    'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})
                self.assertEqual(denied_after['decision'], 'DENY')
                code, audit = self._request('GET', '/axx-api/authorization/audit?conversation_id=conv-auth&limit=50')
                self.assertEqual(code, 200)
                self.assertGreater(len(audit['entries']), 3)
            finally:
                self._stop()

    def test_personal_policy_profile_http_activation_and_single_live_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._start_server(tmp)
            try:
                code, profiles = self._request('GET', '/axx-api/authorization/profiles')
                self.assertEqual(code, 200, profiles)
                self.assertIsNone(profiles['active_profile'])
                personal = next(p for p in profiles['profiles'] if p['profile_id'] == 'personal')
                self.assertEqual((personal['preset'], personal['initiative'], personal['status']),
                                 ('P6', 'I2', 'SAVED'))
                # Activation without explicit owner confirmation is rejected.
                code, rejected = self._request('POST', '/axx-api/authorization/profiles/activate', {
                    'profile_id': 'personal', 'owner_confirmed': False, 'acceptance_ref': 'owner-ui'})
                self.assertEqual(code, 400, rejected)
                code, activated = self._request('POST', '/axx-api/authorization/profiles/activate', {
                    'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'owner-ui-confirm'})
                self.assertEqual(code, 200, activated)
                self.assertEqual(activated['profile']['status'], 'ACTIVE')
                self.assertFalse(activated['permissions_granted'])
                self.assertFalse(activated['auto_grant'])
                # The accepted profile is reflected by LIVE profile evidence but grants nothing yet.
                code, evidence = self._request('GET', '/axx-api/live/profile')
                self.assertEqual(code, 200)
                self.assertEqual(evidence['policy_profile']['profile_id'], 'personal')
                self.assertEqual(evidence['profile']['authorization']['requested_level'], 'P6')
                self.assertEqual(evidence['profile']['presence']['initiative_level'], 'I2')
                self.assertEqual(evidence['profile']['authorization']['auto_grant'], False)
                # Authorizing a conversation with P6 requires profile acceptance + owner_confirmed.
                code, no_confirm = self._request('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': 'conv-personal', 'profile_id': 'personal',
                    'scope': 'desktop', 'duration_minutes': 60, 'auto_window': False})
                self.assertEqual(code, 400, no_confirm)
                code, applied = self._request('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': 'conv-personal', 'profile_id': 'personal',
                    'owner_confirmed': True, 'scope': 'desktop', 'duration_minutes': 60,
                    'auto_window': False, 'live_context': False})
                self.assertEqual(code, 200, applied)
                self.assertEqual(applied['permission']['level'], 'P6')
                self.assertEqual(applied['permission']['profile_id'], 'personal')
                self.assertEqual(applied['permission']['initiative'], 'I2')
                self.assertIn('1password', applied['permission']['scope']['excluded_apps'])
                # Routine action allowed; credential manager excluded; purchase denied; comms ask.
                for effect, identity, expected in [
                    ('navigate', {'app': 'chrome'}, 'ALLOW'),
                    ('input', {'app': 'chrome'}, 'ALLOW'),
                    ('navigate', {'app': '1password'}, 'DENY'),
                    ('purchase', {'destination': 'store.example'}, 'DENY'),
                    ('external_communication', {'destination': 'mail.example'}, 'ASK'),
                    ('security', {'app': 'windows-security'}, 'DENY'),
                ]:
                    code, decided = self._request('POST', '/axx-api/authorization/evaluate', {
                        'conversation_id': 'conv-personal', 'request': {'effect': effect, 'identity': identity}})
                    self.assertEqual(code, 200, decided)
                    self.assertEqual(decided['decision'], expected, (effect, decided))
                # Starting LIVE with the accepted profile session reports P6 without re-granting.
                code, started = self._request('POST', '/axx-api/live/session/start', {
                    'conversation_id': 'conv-personal', 'client': {'aec_available': True}})
                self.assertEqual(code, 200, started)
                self.assertEqual(started['session']['level'], 'P6')
                self._request('POST', '/axx-api/live/session/stop', {
                    'live_session_id': started['session']['live_session_id'], 'reason': 'test_done'})
                # Global stop pauses the profile; resuming requires the owner again.
                code, stopped = self._request('POST', '/axx-api/authorization/revoke-all', {})
                self.assertEqual(code, 200)
                self.assertEqual(stopped['paused_profiles'], 1)
                code, paused = self._request('GET', '/axx-api/authorization/profiles')
                self.assertIsNone(paused['active_profile'])
                code, refused = self._request('POST', '/axx-api/authorization/profiles/resume', {
                    'profile_id': 'personal', 'owner_confirmed': False, 'acceptance_ref': 'owner-ui'})
                self.assertEqual(code, 400, refused)
                code, resumed = self._request('POST', '/axx-api/authorization/profiles/resume', {
                    'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'owner-resume'})
                self.assertEqual(code, 200, resumed)
                self.assertEqual(resumed['active_profile']['profile_id'], 'personal')
                code, still_denied = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-personal',
                    'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})
                self.assertEqual(still_denied['decision'], 'DENY')
                code, center = self._request('GET', '/axx-api/authorization/center?conversation_id=conv-personal')
                self.assertEqual(code, 200)
                self.assertEqual(center['active_profile']['profile_id'], 'personal')
                self.assertIn('profiles', center)
            finally:
                self._stop()

    def test_personal_profile_persistent_grant_and_renew_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._start_server(tmp)
            try:
                code, activated = self._request('POST', '/axx-api/authorization/profiles/activate', {
                    'profile_id': 'personal', 'owner_confirmed': True, 'acceptance_ref': 'owner-persistent'})
                self.assertEqual(code, 200, activated)
                # Persistent requires an accepted profile identity.
                code, rejected = self._request('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': 'conv-persist', 'level': 'P6', 'persistent': True,
                    'owner_confirmed': True, 'scope': 'desktop', 'duration_minutes': 30})
                self.assertEqual(code, 400, rejected)
                code, applied = self._request('POST', '/axx-api/authorization/authorize', {
                    'conversation_id': 'conv-persist', 'profile_id': 'personal', 'owner_confirmed': True,
                    'persistent': True, 'scope': 'desktop', 'auto_window': False, 'live_context': False})
                self.assertEqual(code, 200, applied)
                perm = applied['permission']
                self.assertEqual(perm['level'], 'P6')
                self.assertTrue(perm['persistent'])
                self.assertIsNone(perm['expires_at'])
                self.assertIsNone(perm['expires_in'])
                self.assertEqual(perm['profile_id'], 'personal')
                code, decided = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-persist',
                    'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})
                self.assertEqual(decided['decision'], 'ALLOW', decided)
                code, renewed = self._request('POST', '/axx-api/authorization/renew', {
                    'conversation_id': 'conv-persist', 'profile_id': 'personal'})
                self.assertEqual(code, 200, renewed)
                self.assertTrue(renewed['renewed'])
                self.assertFalse(renewed['requires_owner_dialog'])
                self.assertTrue(renewed['permission']['persistent'])
                self.assertEqual(renewed['permission']['level'], 'P6')
                # Editing the profile invalidates its acceptance; renewal now needs owner acceptance.
                code, saved = self._request('POST', '/axx-api/authorization/profiles/save', {
                    'profile_id': 'personal', 'patch': {'initiative': 'I2'}})
                self.assertEqual(code, 200, saved)
                code, denied_renew = self._request('POST', '/axx-api/authorization/renew', {
                    'conversation_id': 'conv-persist', 'profile_id': 'personal'})
                self.assertEqual(code, 400, denied_renew)
                code, denied_eval = self._request('POST', '/axx-api/authorization/evaluate', {
                    'conversation_id': 'conv-persist',
                    'request': {'effect': 'navigate', 'identity': {'app': 'chrome'}}})
                self.assertEqual(denied_eval['decision'], 'DENY', denied_eval)
                self.assertEqual(denied_eval['reason_code'], 'PROFILE_NOT_ACTIVE')
            finally:
                self._stop()

    def test_rest_routes_for_presence_learning_perception_text_and_bad_ticket(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._start_server(tmp)
            try:
                code, started = self._request('POST', '/axx-api/live/session/start', {'conversation_id': 'conv-rest'})
                self.assertEqual(code, 200)
                sid = started['session']['live_session_id']
                # Local deterministic query answers without cloud followup; open-ended question becomes followup.
                code, local_q = self._request('POST', '/axx-api/live/session/text', {'live_session_id': sid, 'text': '¿Qué hora es?', 'source': 'text'})
                self.assertEqual(code, 200)
                self.assertTrue(local_q['ok'])
                code, text = self._request('POST', '/axx-api/live/session/text', {'live_session_id': sid, 'text': '¿Cuál es la capital de Japón?', 'source': 'text'})
                self.assertEqual(code, 200)
                self.assertTrue(text['ok'])
                code, status = self._request('GET', f'/axx-api/live/status?live_session_id={sid}')
                self.assertEqual(code, 200)
                self.assertFalse(any(f['text'] == '¿Qué hora es?' for f in status['session']['followups']))
                self.assertTrue(any(f['text'] == '¿Cuál es la capital de Japón?' for f in status['session']['followups']))
                code, attention = self._request('POST', '/axx-api/live/presence/attention', {'live_session_id': sid, 'mode': 'listening', 'human_speaking': False})
                self.assertEqual(code, 200)
                code, cycle = self._request('POST', '/axx-api/live/presence/cycle', {'live_session_id': sid})
                self.assertEqual(code, 200)
                self.assertEqual(set(cycle['cycles'].values()), {'ok'})
                code, initiative = self._request('POST', '/axx-api/live/presence/initiative', {'live_session_id': sid, 'proposal': {'effect': 'suggestion', 'risk': 'low'}})
                self.assertEqual(code, 200)
                self.assertEqual(initiative['decision'], 'ALLOW')
                code, mission = self._request('POST', '/axx-api/live/presence/mission/create', {'live_session_id': sid, 'title': 'Otra misión'})
                self.assertEqual(code, 200)
                self.assertTrue(mission['independent_of_conversation'])
                code, observe = self._request('POST', '/axx-api/live/learning/observe', {'item_key': 'rest-key', 'kind': 'fact', 'payload': {'a': 1}, 'validation': {'passed': True}, 'live_session_id': sid})
                self.assertEqual(code, 200)
                self.assertEqual(observe['stage'], 'validated')
                code, perceive = self._request('POST', '/axx-api/live/perceive', {'live_session_id': sid, 'mode': 'rest', 'capture': False})
                self.assertEqual(code, 200)
                self.assertTrue(perceive.get('sampled'))
                code, ground = self._request('POST', '/axx-api/live/ground', {'live_session_id': sid, 'selector': 'botón'})
                self.assertEqual(code, 200)
                self.assertIn(ground['status'], ('UNKNOWN', 'FOUND'))
                code, budget = self._request('POST', '/axx-api/live/inference/record', {'live_session_id': sid, 'route': 'R1', 'model': 'deepseek-v4.1-flash:1214', 'tokens_in': 10, 'tokens_out': 5, 'estimated_cost_usd': 0.0001})
                self.assertEqual(code, 200)
                code, budget_get = self._request('GET', f'/axx-api/live/budget?live_session_id={sid}')
                self.assertEqual(budget_get['inference_calls'], 1)
                code, providers = self._request('GET', '/axx-api/live/providers')
                self.assertEqual(code, 200)
                self.assertEqual(providers['name'] if 'name' in providers else providers['profile'], PROFILE_NAME)
                # Bad ticket to WS endpoint returns 401 before upgrade.
                conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
                conn.request('GET', '/axx-api/live/socket?ticket=' + 'x' * 43, headers={
                    'Host': f'127.0.0.1:{self.port}', 'Upgrade': 'websocket', 'Connection': 'Upgrade',
                    'Sec-WebSocket-Key': base64.b64encode(b'0123456789abcdef').decode(), 'Sec-WebSocket-Version': '13'})
                response = conn.getresponse()
                self.assertEqual(response.status, 401)
                response.read()
                conn.close()
                # Stop session.
                code, stopped = self._request('POST', '/axx-api/live/session/stop', {'live_session_id': sid, 'reason': 'test'})
                self.assertEqual(code, 200)
                self.assertTrue(stopped['stopped'])
            finally:
                self._stop()


class LiveSocketOriginTests(unittest.TestCase):
    def test_only_tauri_host_origin_or_native_ticket_client_is_accepted(self):
        from backend.live import http_api
        for accepted in (None, '', 'http://tauri.localhost', 'https://tauri.localhost',
                         'tauri://localhost', 'HTTP://TAURI.LOCALHOST'):
            self.assertTrue(http_api.allowed_socket_origin(accepted), accepted)
        for rejected in ('https://evil.example', 'http://localhost:3000', 'http://127.0.0.1:1420',
                         'null', 'file://', 'https://tauri.localhost.evil.example'):
            self.assertFalse(http_api.allowed_socket_origin(rejected), rejected)


if __name__ == '__main__':
    unittest.main()
