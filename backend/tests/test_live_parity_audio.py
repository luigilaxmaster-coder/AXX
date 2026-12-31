"""Freefall parity audio/ASR source regressions: stationary noise escape and paused transcript reuse."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest

from backend.live import protocol as proto
from backend.live.service import LiveService
from backend.tests.test_freefall_live import (
    FakeASR, FakeBroker, FakeClock, create_attached, feed_sequence, make_service, wait_for,
)


class NoiseEscapeTests(unittest.TestCase):
    def _calibrate(self, vad, clock, frames=16):
        events = []
        for _ in range(frames):
            clock.t += 0.02
            events += vad.feed(0.0)
        self.assertIn('vad_ready', [e['event'] for e in events])

    def test_steady_fan_after_speech_closes_utterance_and_does_not_reopen(self):
        clock = FakeClock(0.0)
        vad = proto.AdaptiveVad(clock=clock, noise_escape_ms=400)
        self._calibrate(vad, clock)
        events = []
        for _ in range(30):
            clock.t += 0.02
            events += vad.feed(0.2)
        self.assertTrue(any(e['event'] == 'speech_started' for e in events))
        events = []
        for _ in range(30):  # 600 ms of steady lower-level fan noise
            clock.t += 0.02
            events += vad.feed(0.05)
        ended = [e for e in events if e['event'] == 'speech_ended']
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]['reason'], 'noise_escape')
        self.assertTrue(ended[0].get('noise_escape'))
        self.assertFalse(vad.speaking)
        self.assertGreaterEqual(vad.noise_escape_ms, 400)
        self.assertGreater(vad.noise_floor, 0.02)
        # Fan alone after escape must not reopen a speech utterance.
        reopened = []
        for _ in range(30):
            clock.t += 0.02
            reopened += vad.feed(0.05)
        self.assertFalse(any(e['event'] == 'speech_started' for e in reopened))

    def test_varying_speech_syllables_do_not_trigger_noise_escape(self):
        clock = FakeClock(0.0)
        vad = proto.AdaptiveVad(clock=clock, noise_escape_ms=300)
        self._calibrate(vad, clock)
        events = []
        for i in range(40):
            clock.t += 0.02
            events += vad.feed(0.2 if i % 2 == 0 else 0.11)
        self.assertFalse(any(e['event'] == 'speech_ended' for e in events))
        self.assertTrue(vad.speaking)
        events = []
        for _ in range(20):
            clock.t += 0.02
            events += vad.feed(0.0)
        ended = [e for e in events if e['event'] == 'speech_ended']
        self.assertEqual(ended[-1]['reason'], 'endpoint')

    def test_invalid_noise_escape_configuration_is_rejected(self):
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(noise_escape_ms=-1)
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(noise_escape_db=2.0)
        with self.assertRaises(ValueError):
            proto.AdaptiveVad(noise_steady_db=20.0)


class EarlyTranscriptReuseTests(unittest.TestCase):
    def test_paused_snapshot_is_reused_as_final_without_second_decode(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre Chrome'], final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=8)
                wait_for(lambda: bool(svc._sessions[sid].utterance and svc._sessions[sid].utterance.get('early_text')), message='early partial missing')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=10)
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='final missing')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='action missing')
                final = next(e for e in events if e['type'] == 'transcript_final')
                self.assertTrue(final.get('early_reused'))
                self.assertEqual(final['text'], 'Abre Chrome')
                self.assertTrue(any(e['type'] == 'early_transcript_reused' for e in events))
                self.assertFalse(any(rid.startswith('live-f-') for rid in asr.calls), asr.calls)
                self.assertGreaterEqual(len([rid for rid in asr.calls if rid.startswith('live-p-')]), 1, asr.calls)
                self.assertEqual(len(actions), 1)
            finally:
                svc.close()

    def test_paused_snapshot_still_inflight_at_endpoint_becomes_final(self):
        with tempfile.TemporaryDirectory() as tmp:
            class HeldASR(FakeASR):
                def __init__(self):
                    super().__init__(partials=[], final='')
                    self.release = threading.Event()
                    self.entered = threading.Event()
                    self.partial_calls = 0
                def transcribe(self, body):
                    rid = str(body.get('request_id') or '')
                    self.calls.append(rid)
                    if rid.startswith('live-p-'):
                        self.partial_calls += 1
                        if self.partial_calls >= 2:  # the paused snapshot (first is the initial partial)
                            self.entered.set()
                            self.release.wait(5)
                        return {'text': 'Abre Chrome', 'timings_ms': {}}
                    return {'text': 'Abre Chrome', 'timings_ms': {}}
            asr = HeldASR()
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                wait_for(lambda: any(e['type'] == 'transcript_partial' for e in events), message='initial partial missing')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=8)
                self.assertTrue(asr.entered.wait(3), 'early ASR did not start')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=10)
                time.sleep(0.05)
                asr.release.set()
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='final missing')
                wait_for(lambda: any(e['type'] == 'action_verified' for e in events), message='action missing')
                final = next(e for e in events if e['type'] == 'transcript_final')
                self.assertTrue(final.get('early_reused'))
                self.assertFalse(any(rid.startswith('live-f-') for rid in asr.calls), asr.calls)
                self.assertEqual(len(actions), 1)
            finally:
                svc.close()

    def test_noise_without_words_is_decoded_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            class NoiseASR(FakeASR):
                def __init__(self):
                    super().__init__(partials=[], final='')
                    self.release, self.entered, self.partial_calls = threading.Event(), threading.Event(), 0
                def transcribe(self, body):
                    rid = str(body.get('request_id') or '')
                    self.calls.append(rid)
                    if rid.startswith('live-p-'):
                        self.partial_calls += 1
                        if self.partial_calls >= 2:
                            self.entered.set()
                            self.release.wait(5)
                    return {'text': '', 'timings_ms': {}}
            asr = NoiseASR()
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                wait_for(lambda: any(e['type'] == 'transcript_partial' for e in events), message='initial partial missing')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=8)
                self.assertTrue(asr.entered.wait(3), 'early ASR did not start')
                feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=10)
                time.sleep(0.05)
                asr.release.set()
                wait_for(lambda: any(e['type'] == 'listening_resumed' for e in events), message='listening not resumed')
                self.assertFalse(any(rid.startswith('live-f-') for rid in asr.calls), asr.calls)
                self.assertEqual(actions, [])
            finally:
                svc.close()

    def test_misheard_open_order_only_counts_for_a_known_app(self):
        for text in ('A ver la calculadora.', 'Avila, calculadora.', 'Habré la calculadora.'):  # heard through the owner's laptop microphone
            self.assertEqual(proto.resolve_reflex(text)['inputs'], {'application': 'calculator'}, text)
        for text in ('a ver la película', 'a ver el precio de excel', 'Ávila', '¿a ver la calculadora?'):
            self.assertNotEqual(proto.resolve_reflex(text)['kind'], 'reflex', text)

    def test_resumed_speech_discards_early_transcript_and_decodes_full_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre Chrome', 'Abre Chrome y Excel'], final='Abre Chrome y Excel')
            svc, broker, events, actions, clock = make_service(tmp, asr=asr)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=8)
                wait_for(lambda: bool(svc._sessions[sid].utterance and svc._sessions[sid].utterance.get('early_text')), message='early partial missing')
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=12)
                self.assertTrue(any(e['type'] == 'speech_resumed' for e in events))
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=24)
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='final missing')
                final = next(e for e in events if e['type'] == 'transcript_final')
                self.assertEqual(final['text'], 'Abre Chrome y Excel')
                self.assertTrue(any(e['type'] == 'early_transcript_discarded' for e in events))
                live_partials = [rid for rid in asr.calls if rid.startswith('live-p-')]
                self.assertGreaterEqual(len(live_partials), 2, asr.calls)
                if not final.get('early_reused'):
                    self.assertTrue(any(rid.startswith('live-f-') for rid in asr.calls), asr.calls)
            finally:
                svc.close()

    def test_disabling_early_reuse_keeps_separate_final_decode(self):
        with tempfile.TemporaryDirectory() as tmp:
            asr = FakeASR(partials=['Abre Chrome'], final='Abre Chrome')
            clock = FakeClock()
            broker = FakeBroker()
            events, actions = [], []
            from pathlib import Path
            def default_executor(snapshot, action, text, plan):
                actions.append(action)
                return {'state': 'succeeded', 'postconditions_passed': True,
                        'command_id': action.get('command_id'), 'operation_id': plan.get('operation_id'),
                        'content': 'Listo.'}
            svc = LiveService(tmp, str(Path(tmp) / 'state.db'), transcription=asr,
                              action_executor=default_executor, broker_getter=lambda: broker,
                              config_getter=lambda: {'providers': []}, clock=clock, wall_clock=clock.wall,
                              early_transcript_reuse=False)
            try:
                sid = create_attached(svc, events)
                seq, tms = feed_sequence(svc, sid, clock, silence=16)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, speech=8)
                seq, tms = feed_sequence(svc, sid, clock, start_seq=seq, start_ms=tms, tail_silence=20)
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='final missing')
                final = next(e for e in events if e['type'] == 'transcript_final')
                self.assertFalse(final.get('early_reused'))
                self.assertTrue(any(rid.startswith('live-f-') for rid in asr.calls), asr.calls)
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
