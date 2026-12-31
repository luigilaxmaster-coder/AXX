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

    def test_honest_readiness_real_asr_model_and_authorized_visual_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            class _CanaryAsr:
                def __init__(self):
                    self.worker_active = False

                def status(self):
                    return {'available': True, 'engine': 'transcribe-cpp',
                            'model': 'canary-180m-flash-Q8_0.gguf', 'worker_active': self.worker_active}

                def warm(self):
                    pass

            class _ColdPiper:
                def __init__(self):
                    self.available = True
                    self.ready = False
                    self.prepared_voices: list[str] = []
                    self.preparing_voice: str | None = None

                def status(self):
                    return {'available': True, 'ready': self.ready, 'worker_alive': self.ready,
                            'preparing_voice': self.preparing_voice,
                            'prepared_voices': list(self.prepared_voices),
                            'state': 'READY' if self.ready else 'AVAILABLE'}

                def voices(self):
                    return [{'name': 'piper:axx-morcito-es', 'label': 'Morcito', 'language': 'es-DO'},
                            {'name': 'piper:es_MX-ald-medium', 'label': 'Ald', 'language': 'es-MX'}]

                def prepare(self, _body, *, on_ready=None):
                    return self.status()

            class _SpeechWrap:
                def __init__(self):
                    self.piper = _ColdPiper()
                    self.moss = type('M', (), {'status': lambda s: {'available': False, 'state': 'UNAVAILABLE'}})()

            class _Broker:
                def __init__(self, allow_observe: bool):
                    self.allow_observe = allow_observe

                def status(self, _cid, **_kwargs):
                    return {'active': self.allow_observe, 'paused': False, 'level': 'P6' if self.allow_observe else 'P0',
                            'scope': {'observe': self.allow_observe}}

            asr = _CanaryAsr()
            speech = _SpeechWrap()
            broker = _Broker(allow_observe=False)
            looked = []

            def fake_look(_cid):
                looked.append(True)
                return {
                    'window': {'title': 'Presupuesto Q4 - LibreOffice Calc', 'program': 'scalc.exe', 'pid': 777},
                    'focus': '«Celda B4»',
                    'texts': ['Total estimado: 4250 USD', 'Estado: Pendiente de revisión'],
                    'controls': [{'type': 'Edit', 'name': 'B4', 'place': 'centro'}],
                    'windows': [{'title': 'Presupuesto Q4 - LibreOffice Calc'}],
                }

            svc = LiveService(
                Path(tmp), transcription=asr, speech_getter=lambda: speech,
                broker_getter=lambda: broker, screen_reader=fake_look,
            )
            try:
                # While ASR and Piper are cold, readiness MUST NOT claim warm READY
                rd_cold = svc.live_readiness('conv-parity')
                self.assertFalse(rd_cold['component_readiness']['asr_warm'])
                self.assertFalse(rd_cold['component_readiness']['tts_warm'])
                self.assertFalse(rd_cold['component_readiness']['all_warm'])
                self.assertEqual(rd_cold['component_readiness']['asr_model'], 'canary-180m-flash-Q8_0.gguf')
                by_id = {c['id']: c for c in rd_cold['components']}
                self.assertEqual(by_id['asr']['status'], 'WARMING')
                self.assertEqual(by_id['voice']['status'], 'WARMING')

                created = svc.create_session('conv-parity')
                sid = created['session']['live_session_id']
                self.assertEqual(created['session']['asr']['model'], 'canary-180m-flash-Q8_0.gguf')
                self.assertFalse(created['component_readiness']['all_warm'])

                # Unauthorized conversation MUST NOT invoke screen_reader
                events: list[dict] = []
                svc.session(sid).sender = events.append
                svc.handle_text(sid, 'Mira eso, ¿qué dice ahí?', source='voice')
                fu_unauth = next(e for e in events if e.get('type') == 'followup_requested')
                self.assertNotIn('visual_observation', fu_unauth['live_context'])
                self.assertEqual(looked, [])

                # Authorized conversation (PERSONAL P6 observe=True) attaches REAL visual observation
                broker.allow_observe = True
                events.clear()
                svc.handle_text(sid, 'Mira eso, ¿qué dice el total?', source='voice')
                fu_auth = next(e for e in events if e.get('type') == 'followup_requested')
                vo = fu_auth['live_context'].get('visual_observation')
                self.assertIsNotNone(vo)
                self.assertEqual(vo['window']['title'], 'Presupuesto Q4 - LibreOffice Calc')
                self.assertIn('Total estimado: 4250 USD', vo['texts'])

                # Once ASR & Piper become warm, TTS_READY MUST verify the specifically selected voice!
                asr.worker_active = True
                speech.piper.ready = True
                speech.piper.prepared_voices = ['piper:es_MX-ald-medium']  # wrong voice
                rd_wrong_voice = svc.live_readiness('conv-parity')
                self.assertFalse(rd_wrong_voice['readiness_states']['TTS_READY'])

                speech.piper.prepared_voices = ['piper:axx-morcito-es']  # owner's selected voice
                rd_warm = svc.live_readiness('conv-parity')
                self.assertTrue(rd_warm['component_readiness']['all_warm'])
                self.assertEqual(rd_warm['component_readiness']['selected_tts_voice'], 'piper:axx-morcito-es')
                rs = rd_warm['readiness_states']
                self.assertTrue(rs['SESSION_READY'])
                self.assertTrue(rs['ASR_READY'])
                self.assertTrue(rs['TTS_READY'])
                self.assertFalse(rs['MIC_READY'])
                self.assertFalse(rs['LIVE_READY'])

                # Passing device_label alone MUST NOT flip MIC_READY=True without real captured audio frames!
                events.clear()
                svc.attach_socket(sid, events.append)
                self.assertTrue(any(e.get('type') == 'readiness.updated' and e.get('readiness_states', {}).get('TRANSPORT_READY') is True for e in events))
                rd_label_only = svc.live_readiness('conv-parity', client_info={'device_label': 'Intel Smart Sound Mic', 'aec_available': True})
                self.assertFalse(rd_label_only['readiness_states']['MIC_READY'])
                self.assertTrue(rd_label_only['readiness_states']['TRANSPORT_READY'])
                self.assertFalse(rd_label_only['readiness_states']['LIVE_READY'])

                # Starting audio + receiving a real 20 ms PCM16 frame flips MIC_READY=True & LIVE_READY=True via readiness.updated!
                svc.handle_control(sid, {'type': 'audio.start'})
                events.clear()
                from backend.live import protocol as live_proto
                pcm_frame = live_proto.pack_frame(seq=1, sample_rate=16000, pcm=b'\x00\x01' * 320, capture_mono_ms=10.0)
                ing = svc.handle_audio(sid, pcm_frame)
                self.assertTrue(ing.get('accepted'))
                rd_events = [e for e in events if e.get('type') == 'readiness.updated']
                self.assertTrue(any(e.get('reason') == 'mic_first_frame' and e['readiness_states']['MIC_READY'] is True and e['readiness_states']['LIVE_READY'] is True for e in rd_events))
                rd_full = svc.live_readiness('conv-parity')
                self.assertTrue(rd_full['readiness_states']['MIC_READY'])
                self.assertTrue(rd_full['readiness_states']['TRANSPORT_READY'])
                self.assertTrue(rd_full['readiness_states']['LIVE_READY'])
                # Stopping audio drops MIC_READY back to False and emits readiness.updated
                events.clear()
                svc.handle_control(sid, {'type': 'audio.stop'})
                self.assertTrue(any(e.get('type') == 'readiness.updated' and e.get('reason') == 'audio_stopped' and e['readiness_states']['MIC_READY'] is False for e in events))
                self.assertFalse(svc.live_readiness('conv-parity')['readiness_states']['MIC_READY'])
                by_id_w = {c['id']: c for c in rd_warm['components']}
                self.assertEqual(by_id_w['asr']['status'], 'READY')
                self.assertEqual(by_id_w['voice']['status'], 'READY')
            finally:
                svc.close()

    def test_adapter_partial_wakes_immediately_on_condition(self):
        from backend.inference.adapter import ActiveRequest, InferenceAdapter

        adapter = InferenceAdapter.__new__(InferenceAdapter)
        adapter.lock = threading.Lock()
        active = ActiveRequest('req-ev-1', time.monotonic() + 10.0)
        adapter.active_requests = {'req-ev-1': active}

        def push_later():
            time.sleep(0.02)
            active.set_partial('Hola mundo en streaming')

        t = threading.Thread(target=push_later, daemon=True)
        t.start()
        t0 = time.monotonic()
        res = adapter.partial('req-ev-1', after=0, wait=1.0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        t.join(timeout=1.0)
        self.assertTrue(res['active'])
        self.assertEqual(res['text'], 'Hola mundo en streaming')
        self.assertLess(elapsed_ms, 250.0)


if __name__ == '__main__':
    unittest.main()
