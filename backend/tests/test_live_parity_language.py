"""Natural Spanish/Dominican interruption and backchannel regressions."""
from __future__ import annotations

import tempfile
import unittest

from backend.live import protocol as proto
from backend.tests.test_freefall_live import FakeASR, create_attached, feed_sequence, make_service, wait_for


class InterruptionLanguageTests(unittest.TestCase):
    def test_dominican_backchannels_continue_without_cancelling(self):
        for text in ('Ajá, sigue', 'ajá sigue', 'Sigue trabajando mientras hago esto',
                     'Continúa con eso', 'sigue ahí', 'Oye, sigue trabajando'):
            with self.subTest(text=text):
                result = proto.classify_interruption(text, active_kind='speaking')
                self.assertEqual(result['type'], 'BACKCHANNEL', result)
                self.assertFalse(result['should_stop_tts'], result)
                self.assertFalse(result['cancels_work'], result)
                self.assertTrue(result['resume_after'], result)

    def test_dominican_pause_and_cancel_phrases(self):
        for text in ('Espérate un chin', 'Axx, espera un momento', 'aguanta un chin',
                     'para un momento', 'un segundito'):
            with self.subTest(text=text):
                result = proto.classify_interruption(text, active_kind='speaking')
                self.assertEqual(result['type'], 'PAUSE', result)
                self.assertTrue(result['should_stop_tts'])
                self.assertFalse(result['cancels_work'])
        for text in ('Déjalo así', 'dejalo quieto', 'No lo hagas', 'no sigas',
                     'Olvídate de eso', 'para ya'):
            with self.subTest(text=text):
                result = proto.classify_interruption(text, active_kind='speaking')
                self.assertEqual(result['type'], 'CANCEL_TASK', result)
                self.assertTrue(result['cancels_work'])

    def test_corrections_and_change_target_without_breaking_existing_classes(self):
        for text in ('No, no era ese', 'no, mejor en el otro', 'mejor abre Excel', 'Abre Excel'):
            with self.subTest(text=text):
                self.assertEqual(proto.classify_interruption(text, active_kind='speaking')['type'], 'CORRECTION')
        for text in ('Abre la otra', 'No, mejor abre la otra pestaña', 'cierra la otra ventana',
                     'en la otra pestaña', 'Dale para atrás'):
            with self.subTest(text=text):
                result = proto.classify_interruption(text, active_kind='speaking')
                self.assertEqual(result['type'], 'CHANGE_TARGET', result)
                self.assertTrue(result['should_stop_tts'])
                self.assertTrue(result['cancels_work'])
                self.assertTrue(result.get('corrected_text'))
        back = proto.classify_interruption('Dale para atrás', active_kind='speaking')
        self.assertEqual(back['corrected_text'], 'Ve atrás')
        self.assertEqual(proto.resolve_reflex('Dale para atrás')['action'], 'back')


class InterruptionServiceTests(unittest.TestCase):
    def test_change_target_barge_in_cancels_incompatible_work_and_keeps_verified_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancelled = []
            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(
                tmp, asr=asr, cancel=lambda cid, op, reason: cancelled.append((op, reason)) or True)
            try:
                sid = create_attached(svc, events)
                feed_sequence(svc, sid, clock, silence=16)
                svc.handle_text(sid, 'Abre Chrome')
                session = svc.session(sid)
                self.assertEqual(len(session.verified_effects), 1)
                self.assertTrue(session.tts_active)
                # Simulate an active unverified operation that must be cancelled by a target change.
                session.active_operation = {'operation_id': 'op-in-flight', 'command_id': 'axx.app.open'}
                asr.final = 'Abre la otra'
                seq, tms = feed_sequence(svc, sid, clock, start_seq=100, start_ms=5000, speech=28, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'interruption_classified' and e.get('final') for e in events),
                         message='interruption classification missing')
                classified = [e for e in events if e['type'] == 'interruption_classified' and e.get('final')][-1]
                self.assertEqual(classified['classification']['type'], 'CHANGE_TARGET')
                self.assertTrue(any(op == 'op-in-flight' and reason == 'barge_in_change_target' for op, reason in cancelled), cancelled)
                effects = svc.session(sid).verified_effects
                self.assertGreaterEqual(len(effects), 1, 'verified effects are preserved')
                self.assertEqual(effects[0].get('action'), 'open_app')
                self.assertEqual(effects[0].get('clause'), 'Abre Chrome')
            finally:
                svc.close()

    def test_continue_working_backchannel_during_tts_preserves_work_and_resumes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cancelled = []
            asr = FakeASR(final='Abre Chrome')
            svc, broker, events, actions, clock = make_service(
                tmp, asr=asr, cancel=lambda cid, op, reason: cancelled.append(op) or True)
            try:
                sid = create_attached(svc, events)
                feed_sequence(svc, sid, clock, silence=16)
                svc.handle_text(sid, 'Abre Chrome')
                session = svc.session(sid)
                session.active_operation = {'operation_id': 'op-keep', 'command_id': 'axx.app.open'}
                asr.final = 'Sigue trabajando mientras hago esto'
                seq, tms = feed_sequence(svc, sid, clock, start_seq=100, start_ms=5000, speech=28, tail_silence=26)
                wait_for(lambda: any(e['type'] == 'backchannel' or e['type'] == 'tts_resume' for e in events),
                         message='backchannel classification missing')
                classified = [e for e in events if e['type'] == 'interruption_classified' and e.get('final')][-1]
                self.assertEqual(classified['classification']['type'], 'BACKCHANNEL')
                self.assertEqual(classified['classification'].get('reason'), 'continue_working')
                self.assertEqual(cancelled, [])
                self.assertEqual(len(svc.session(sid).verified_effects), 1)
                self.assertTrue(any(e['type'] == 'backchannel' for e in events))
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
