import threading
import unittest

from PIL import Image, ImageDraw

from backend.agents.hyperdrive_session import RUNTIME_STATES, HaltController, HyperdriveSession, compress_history
from backend.computer_vision import compare_frames, wait_for_visual_stabilization
from backend.mobile.voice import FastVoiceIntentTracker
from backend.sentinel import visible_controls_projection


class HyperdriveSessionAndHaltTests(unittest.TestCase):
    def test_runtime_states_and_halt_semantics(self):
        self.assertEqual(len(RUNTIME_STATES), 12)
        clock = [100.0]
        session = HyperdriveSession(conversation_id='conv-1', clock=lambda: clock[0])
        for st in ('listening', 'observing', 'interpreting', 'executing'):
            session.transition(st)
        self.assertEqual(session.state, 'executing')

        ev = threading.Event()
        session.register_call('call-1', tool='click', cancel_event=ev)
        receipt = session.halt('mouse', now=clock[0])
        self.assertFalse(receipt['silences_audio'])  # Spacedive rule: mouse takeover leaves speech intact
        self.assertTrue(ev.is_set())
        self.assertTrue(session.is_call_cancelled('call-1'))
        self.assertEqual(session.state, 'paused')

        # Trailing words within 3s without user_is_speaking() are suppressed
        clock[0] += 1.2
        self.assertFalse(session.halt_controller.heard_words(now=clock[0]))
        # Once user_is_speaking() fires or > 3s passes, words start a new turn
        session.halt_controller.user_is_speaking()
        self.assertTrue(session.halt_controller.heard_words(now=clock[0]))
        # Cancelled call IDs stay cancelled
        self.assertEqual(session.halt_controller.reason_for_call('call-1'), 'mouse')

        # Escape silences audio
        esc = session.halt('escape', now=clock[0])
        self.assertTrue(esc['silences_audio'])

    def test_barge_in_correction_history_compression_and_restore(self):
        session = HyperdriveSession(conversation_id='conv-2')
        session.start_goal('Abrir informe')
        session.register_call('c1', tool='click')
        session.complete_call('c1', verified=True, summary='Abrió menú')
        ev2 = threading.Event()
        session.register_call('c2', tool='type_text', cancel_event=ev2)
        session.transition('executing')

        corr = session.barge_in_correction('No, abre el presupuesto de diciembre')
        self.assertTrue(ev2.is_set())
        self.assertEqual(corr['cancelled_calls'], ['c2'])
        self.assertEqual(session.state, 'interpreting')
        self.assertEqual(session.goal, 'No, abre el presupuesto de diciembre')

        # History compression drops bulky fields and keeps bounded entries
        bulky = [
            {'kind': 'state_transition', 'raw_controls': [1, 2, 3], 'jpeg': b'123', 'text': 'x' * 600}
            for _ in range(25)
        ] + [{'kind': 'user_correction', 'text': 'Corrige esto'}]
        compressed = compress_history(bulky, max_entries=10)
        self.assertEqual(len(compressed), 10)
        self.assertTrue(any(e.get('kind') == 'user_correction' for e in compressed))
        self.assertTrue(all('jpeg' not in e and 'raw_controls' not in e for e in compressed))

        # Reconnect snapshot transitions executing -> recovering -> paused (never auto-resumes mid-action)
        session.transition('executing')
        snap = session.snapshot()
        restored = HyperdriveSession(session_id=snap['session_id'])
        out = restored.restore(snap)
        self.assertEqual(out['state'], 'paused')
        self.assertEqual(out['reconnect_count'], 1)


class VisualStabilizationAndOffscreenTests(unittest.TestCase):
    def test_compare_frames_and_adaptive_stabilization(self):
        base = Image.new('RGB', (160, 120), color=(20, 20, 20))
        changed = base.copy()
        ImageDraw.Draw(changed).rectangle((80, 60, 150, 110), fill=(240, 240, 240))

        same_diff = compare_frames(base, base)
        self.assertFalse(same_diff['changed'])
        self.assertEqual(same_diff['changed_boxes'], [])

        diff = compare_frames(base, changed)
        self.assertTrue(diff['changed'])
        self.assertGreater(diff['change_ratio'], 0.05)
        self.assertTrue(len(diff['changed_boxes']) >= 1)

        frames = [base, changed, changed, changed]
        idx = [0]
        now = [0.0]

        def cap():
            f = frames[min(idx[0], len(frames) - 1)]
            idx[0] += 1
            now[0] += 0.04
            return f

        res = wait_for_visual_stabilization(
            cap, baseline_frame=base, quiet_s=0.07, timeout_s=1.0, poll_s=0.0, clock=lambda: now[0],
        )
        self.assertTrue(res['stabilized'])
        self.assertTrue(res['reacted'])
        self.assertLessEqual(res['samples'], 5)

        cancel = threading.Event()
        cancel.set()
        with self.assertRaisesRegex(ValueError, 'cancelada'):
            wait_for_visual_stabilization(lambda: base, cancel_event=cancel)

    def test_offscreen_and_password_controls_filtered(self):
        controls = [
            {'control_id': '1', 'name': 'Visible', 'bounds': {'x': 10, 'y': 10, 'width': 40, 'height': 20}, 'offscreen': False},
            {'control_id': '2', 'name': 'Offscreen', 'bounds': {'x': 10, 'y': 10, 'width': 40, 'height': 20}, 'offscreen': True},
            {'control_id': '3', 'name': 'Zero', 'bounds': {'x': 10, 'y': 10, 'width': 0, 'height': 20}, 'offscreen': False},
            {'control_id': '4', 'name': 'Secret', 'bounds': {'x': 10, 'y': 10, 'width': 40, 'height': 20}, 'is_password': True},
        ]
        projected = visible_controls_projection(controls)
        self.assertEqual([c['control_id'] for c in projected], ['1'])


class FastVoiceIntentTests(unittest.TestCase):
    def test_incremental_vad_early_local_intent_and_echo_guard(self):
        tracker = FastVoiceIntentTracker(quiet_blocks_to_end=13, early_speculate_blocks=6)
        tracker.set_tts_speaking(True)
        suppressed = tracker.feed_partial_transcript('baja un chin', echo_cancelled=False)
        self.assertEqual(suppressed['status'], 'echo_suppressed')

        # Explicit stop phrase can still barge-in
        stop = tracker.feed_partial_transcript('detente', echo_cancelled=False)
        self.assertTrue(stop['barge_in'])

        # With AEC active or TTS silent, local command resolves before LLM turn
        tracker.set_tts_speaking(False)
        ready = tracker.feed_partial_transcript('baja un chin')
        self.assertEqual(ready['status'], 'local_intent_ready')
        self.assertEqual(ready['intent']['delta_y'], -240)
        self.assertEqual(ready['model_calls'], 0)

        self.assertEqual(tracker.feed_audio_frame(True)['action'], 'listening')
        for _ in range(5):
            self.assertEqual(tracker.feed_audio_frame(False)['action'], 'waiting_pause')
        # 6th quiet block triggers speculative ASR/intent prep (already cached here, or ready)
        tracker.speculated_intent = None
        self.assertEqual(tracker.feed_audio_frame(False)['action'], 'speculate_asr')
        for _ in range(6):
            tracker.feed_audio_frame(False)
        fin = tracker.feed_audio_frame(False)
        self.assertTrue(fin['end_of_intent'])
        self.assertEqual(fin['action'], 'finalize')


if __name__ == '__main__':
    unittest.main()
