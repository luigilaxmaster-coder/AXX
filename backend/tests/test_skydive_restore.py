"""Targeted tests for PROJECT SKYDIVE RESTORE (Gates 2-15)."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path

from backend.live.service import LiveService, default_profile
from backend.live.turn_trace import STAGES, TurnTracer
from backend.live import unified as unified_policy
from backend.speech.dominican_asr_lexicon import normalize_dominican_transcript


class _FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += float(seconds)


class _FakePiper:
    def __init__(self):
        self.available = True
        self.prepared: list[str] = []
        self.ready_event = threading.Event()

    def voices(self):
        return [
            {'name': 'piper:axx-morcito-es', 'label': 'Morcito', 'language': 'es-DO'},
            {'name': 'piper:es_MX-ald-medium', 'label': 'Ald', 'language': 'es-MX'},
        ]

    def prepare(self, body):
        self.prepared.append(body['voice'])
        self.ready_event.set()
        return {'available': True, 'ready': True}


class _FakeSpeech:
    def __init__(self):
        self.piper = _FakePiper()


class _FakeTranscription:
    def __init__(self):
        self.warmed = threading.Event()
        self.warm_calls = 0

    def status(self):
        return {'worker_active': False}

    def warm(self):
        self.warm_calls += 1
        self.warmed.set()


class SkyDiveRestoreTests(unittest.TestCase):
    def test_turn_tracer_all_stages_bridge_exclusion_and_cold_warm_stats(self):
        clk = _FakeClock(10.0)
        tracer = TurnTracer(clock=clk)
        self.assertEqual(len(STAGES), 21)
        tracer.mark_session_ready('live-1', activation_ms=12.5, cold=True)

        # Turn 1 (cold): bridge phrase MUST NOT count as model.first_useful_content or playback.started
        t1 = tracer.start_turn('live-1', source='voice')
        tracer.mark('live-1', 'speech.started', turn_id=t1)
        clk.advance(0.02)
        tracer.mark('live-1', 'audio.first_frame', turn_id=t1)
        clk.advance(0.18)
        tracer.mark('live-1', 'asr.first_partial', turn_id=t1)
        clk.advance(0.20)
        tracer.mark('live-1', 'speech.ended', turn_id=t1)
        clk.advance(0.22)
        tracer.mark('live-1', 'asr.final', turn_id=t1)
        clk.advance(0.01)
        tracer.mark('live-1', 'intent.resolved', turn_id=t1)
        tracer.mark('live-1', 'context.ready', turn_id=t1)
        tracer.mark('live-1', 'model.request.started', turn_id=t1)
        clk.advance(0.10)
        # Bridge filler arrives early at +100ms — must go to bridge_marks ONLY
        tracer.mark('live-1', 'tts.request.started', turn_id=t1, bridge_phrase=True)
        tracer.mark('live-1', 'playback.started', turn_id=t1, bridge_phrase=True)
        clk.advance(0.45)
        tracer.mark('live-1', 'model.first_token', turn_id=t1)
        tracer.mark('live-1', 'model.first_useful_content', turn_id=t1)
        clk.advance(0.15)
        tracer.mark('live-1', 'tts.request.started', turn_id=t1, bridge_phrase=False)
        tracer.mark('live-1', 'tts.first_audio', turn_id=t1, bridge_phrase=False)
        tracer.mark('live-1', 'playback.started', turn_id=t1, bridge_phrase=False)
        clk.advance(0.50)
        tracer.mark('live-1', 'playback.completed', turn_id=t1)
        tracer.mark('live-1', 'turn.completed', turn_id=t1)

        # Turn 2 (warm): fast turn + barge-in cancellation
        t2 = tracer.start_turn('live-1', source='voice', execution_id='op-9')
        tracer.mark('live-1', 'speech.ended', turn_id=t2)
        clk.advance(0.01)
        tracer.mark('live-1', 'asr.final', turn_id=t2)
        tracer.mark('live-1', 'intent.resolved', turn_id=t2)
        tracer.mark('live-1', 'tool.dispatched', turn_id=t2, execution_id='op-9')
        clk.advance(0.04)
        tracer.mark('live-1', 'tool.first_effect', turn_id=t2, execution_id='op-9')
        tracer.mark('live-1', 'tool.completed', turn_id=t2, execution_id='op-9')
        tracer.mark('live-1', 'interruption.detected', turn_id=t2)
        clk.advance(0.03)
        tracer.mark('live-1', 'playback.cancelled', turn_id=t2)
        tracer.mark('live-1', 'turn.completed', turn_id=t2)

        turns = tracer.export_turns('live-1')
        self.assertEqual(len(turns), 2)
        self.assertTrue(turns[0]['cold'])
        self.assertFalse(turns[1]['cold'])
        # Bridge marks isolated; useful content latency reflects real +780ms after speech.ended, NOT +330ms bridge
        self.assertIn('playback.started', turns[0]['bridge_marks'])
        self.assertGreaterEqual(turns[0]['derived_ms']['end_of_speech_to_useful_ms'], 750.0)
        self.assertGreaterEqual(turns[0]['derived_ms']['end_of_speech_to_first_audio_ms'], 900.0)
        self.assertEqual(turns[1]['derived_ms']['cancel_ms'], 30.0)
        self.assertEqual(turns[1]['execution_id'], 'op-9')

        summary = tracer.summary('live-1')
        self.assertEqual(summary['cold_turn_count'], 1)
        self.assertEqual(summary['warm_turn_count'], 1)
        self.assertEqual(summary['activation_ms']['p50_ms'], 12.5)
        self.assertEqual(summary['warm']['cancel_ms']['p95_ms'], 30.0)

    def test_default_profile_excludes_kimi_and_prefers_fast_piper(self):
        prof = default_profile()
        self.assertEqual(prof['tts']['voice'], 'piper')
        self.assertNotIn('kimi-k2.7-code', prof['routing']['R3']['candidates'])
        self.assertNotIn('kimi-k3.1-pro', prof['routing']['R3']['candidates'])

    def test_skydive_vision_references_route_to_r3(self):
        for phrase in (
            'Mira eso',
            '¿Qué tú crees de esto?',
            'Chequea esto que tengo abierto',
            '¿Qué opinas de esto?',
            'Abre eso y ponlo del otro lado',
        ):
            self.assertRegex(phrase, unified_policy.VISION_RE, f'Expected visual trigger for: {phrase}')

    def test_dominican_lexicon_skydive_phrases(self):
        self.assertIn('bájale un chin', normalize_dominican_transcript('bajale on tin al volumen'))
        self.assertIn('súbele un chin', normalize_dominican_transcript('subele un tin'))
        self.assertIn('FORGE', normalize_dominican_transcript('dale eso a forje'))
        self.assertIn('SCOUT', normalize_dominican_transcript('dile a escaut que busque'))

    def test_nonblocking_session_activation_prewarms_asr_and_piper_and_answers_locally(self):
        with tempfile.TemporaryDirectory() as tmp:
            speech = _FakeSpeech()
            asr = _FakeTranscription()

            class _SlowCenter:
                def live_auth_states(self, _providers):
                    time.sleep(0.25)
                    return {}

            svc = LiveService(
                Path(tmp),
                transcription=asr,
                speech_getter=lambda: speech,
                center_getter=lambda: _SlowCenter(),
                config_getter=lambda: {'providers': [
                    {'name': 'AXX Ultra Geometry', 'kind': 'ollama_cloud',
                     'base_url': 'https://ollama.com/v1', 'model': 'gemma4:31b',
                     'enabled': True, 'capabilities': ['text', 'vision', 'tools']},
                ]},
            )
            try:
                t0 = time.monotonic()
                created = svc.create_session('conv-skydive')
                activation_ms = (time.monotonic() - t0) * 1000.0
                # Must NOT block on _SlowCenter's 250ms preflight!
                self.assertLess(activation_ms, 180.0)
                sid = created['session']['live_session_id']

                # Background warm-up kicks in immediately for ASR + owner's Piper voice
                self.assertTrue(asr.warmed.wait(timeout=2.0))
                self.assertTrue(speech.piper.ready_event.wait(timeout=2.0))
                self.assertEqual(speech.piper.prepared, ['piper:axx-morcito-es'])

                events: list[dict] = []
                sess = svc.session(sid)
                sess.sender = events.append
                sess.context['current_window'] = {'title': 'main.py - Visual Studio Code', 'app': 'Code.exe', 'pid': 4242}

                # Deterministic local answers: clock, math, active window (<50 ms, zero cloud followups!)
                for q, expected_sub in (
                    ('¿Qué hora es?', 'Son las '),
                    ('¿Cuánto es 15 por 8?', '120'),
                    ('¿Cuánto es el 15 por ciento de 200?', '30'),
                    ('¿Qué app tengo abierta?', 'main.py - Visual Studio Code'),
                ):
                    events.clear()
                    t_q = time.monotonic()
                    svc.handle_text(sid, q, source='voice')
                    dt_ms = (time.monotonic() - t_q) * 1000.0
                    self.assertLess(dt_ms, 100.0)
                    replies = [e for e in events if e.get('type') == 'assistant_reply']
                    followups = [e for e in events if e.get('type') == 'followup_requested']
                    self.assertEqual(len(followups), 0, f'Unexpected cloud followup for local query: {q}')
                    self.assertTrue(replies, f'Missing local reply for: {q}')
                    self.assertIn(expected_sub, replies[-1]['text'])

                # Cloud followup carries real SkyDive live_context + turn_id
                events.clear()
                svc.handle_text(sid, 'Mira eso, ¿qué tú crees de esto?', source='voice')
                followups = [e for e in events if e.get('type') == 'followup_requested']
                self.assertEqual(len(followups), 1)
                fu = followups[0]
                self.assertTrue(fu.get('turn_id'))
                lc = fu.get('live_context') or {}
                self.assertEqual((lc.get('active_window') or {}).get('title'), 'main.py - Visual Studio Code')
                self.assertTrue(lc.get('needs_visual_frame'))

                # Trace report includes activation + local + followup turns
                report = svc.trace_report(sid)
                self.assertGreaterEqual(report['summary']['turn_count'], 5)
                self.assertIsNotNone(report['summary']['activation_ms']['p50_ms'])
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
