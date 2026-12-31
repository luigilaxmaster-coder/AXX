import math
import tempfile
import time
import unittest
from pathlib import Path

from backend.actions.command_language import LocalFollowUpState, resolve_zero_inference_intent
from backend.actions.executor import ActionExecutor
from backend.actions.fast_path import resolve_fast_path
from backend.actions.smart_pointing import resolve_semantic_target
from backend.commands import CommandService
from backend.mobile.windows_input import TAKEOVER_LIMITS, TakeoverTracker, WindowsInput, align_pointer_checked


class ZeroInferenceAndFastPathTests(unittest.TestCase):
    def test_dominican_and_spanish_scroll_with_bounded_followup(self):
        clock = [100.0]
        state = LocalFollowUpState(ttl_s=5.0, clock=lambda: clock[0])

        r1 = resolve_zero_inference_intent('Baja un chin', 'voice', followup_state=state, now=clock[0])
        self.assertEqual(r1['intent'], 'scroll')
        self.assertEqual(r1['delta_y'], -240)
        self.assertEqual(r1['model_calls'], 0)

        clock[0] += 1.0
        r2 = resolve_zero_inference_intent('otro chin', 'voice', followup_state=state, now=clock[0])
        self.assertEqual(r2['intent'], 'scroll')
        self.assertEqual(r2['direction'], 'down')
        self.assertEqual(r2['delta_y'], -240)

        # Flipping direction in follow-up
        clock[0] += 1.0
        r3 = resolve_zero_inference_intent('más arriba', 'voice', followup_state=state, now=clock[0])
        self.assertEqual(r3['direction'], 'up')
        self.assertGreater(r3['delta_y'], 0)

        # Expired follow-up must not guess
        clock[0] += 10.0
        self.assertIsNone(resolve_zero_inference_intent('otro chin', 'voice', followup_state=state, now=clock[0]))

    def test_media_window_pointing_and_file_commands(self):
        state = LocalFollowUpState()
        self.assertEqual(resolve_zero_inference_intent('mutéalo')['inputs'], {'muted': True})
        self.assertEqual(resolve_zero_inference_intent('quita el silencio')['inputs'], {'muted': False})
        sube = resolve_zero_inference_intent('sube un chin el volumen')
        self.assertEqual((sube['key'], sube['repeat']), ('VolumeUp', 1))
        self.assertEqual(resolve_zero_inference_intent('minimiza la ventana')['action'], 'minimize')
        self.assertEqual(resolve_zero_inference_intent('mueve la ventana a la izquierda')['action'], 'snap_left')
        self.assertEqual(resolve_zero_inference_intent('señala Guardar'), {'intent': 'point_control', 'query': 'Guardar'.lower(), 'model_calls': 0})
        self.assertEqual(resolve_zero_inference_intent('busca el archivo presupuesto.csv')['pattern'], 'presupuesto.csv')

        # Complex/ambiguous utterances must fall through to LLM
        self.assertIsNone(resolve_zero_inference_intent('baja el informe de ventas y resúmelo'))
        self.assertIsNone(resolve_zero_inference_intent('minimiza los riesgos del proyecto'))
        self.assertIsNone(resolve_zero_inference_intent('señala los errores del documento y corrígelos'))

    def test_fast_path_window_scroll_snap_and_command_service(self):
        obs = {
            'observation': {
                'observation_id': 'obs-1',
                'window_id': 1234,
                'pid': 5678,
                'window_bounds': {'x': 0, 'y': 0, 'width': 1000, 'height': 800},
                'monitors': [{'id': 'm1', 'x': 0, 'y': 0, 'width': 1920, 'height': 1080}],
            },
            'controls': [
                {'control_id': 'c1', 'name': 'Guardar', 'control_type': 'ControlType.Button',
                 'bounds': {'x': 100, 'y': 200, 'width': 80, 'height': 30}, 'enabled': True, 'offscreen': False},
            ],
            'truncated': False,
        }
        res_scroll = resolve_fast_path('baja un chin', 'voice', observed_window=obs)
        self.assertEqual(res_scroll['command_id'], 'axx.desktop.input')
        self.assertEqual(res_scroll['inputs']['delta_y'], -240)
        self.assertEqual(res_scroll['model_calls'], 0)

        res_snap = resolve_fast_path('mueve la ventana a la derecha', observed_window=obs)
        self.assertEqual(res_snap['command_id'], 'axx.desktop.window.state')
        self.assertEqual(res_snap['inputs']['bounds'], {'x': 960, 'y': 0, 'width': 960, 'height': 1080})

        res_point = resolve_fast_path('señala Guardar', observed_window=obs)
        self.assertEqual(res_point['command_id'], 'axx.desktop.pointer.move')
        self.assertEqual(res_point['inputs'], {'x': 140, 'y': 215})
        self.assertEqual(res_point['overlay_annotation']['kind'], 'highlight')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ActionExecutor(root / 'state.db', root / 'files') as executor:
                svc = CommandService(executor)
                try:
                    resolved_media = svc.resolve('mutéalo', source='voice')
                    self.assertEqual(resolved_media['match'], 'exact')
                    self.assertEqual(resolved_media['command_id'], 'axx.desktop.volume')
                    self.assertEqual(resolved_media['model_calls'], 0)

                    resolved_find = svc.resolve('busca el archivo nota.txt', source='text')
                    self.assertEqual(resolved_find['match'], 'exact')
                    self.assertEqual(resolved_find['command_id'], 'axx.file.find')
                    self.assertEqual(resolved_find['inputs']['pattern'], '*nota.txt*')
                finally:
                    svc.close()


class SmartPointingTests(unittest.TestCase):
    def test_uia_ocr_and_abstention_cascade(self):
        obs = {
            'truncated': False,
            'controls': [
                {'control_id': 'c1', 'name': 'Enviar', 'bounds': {'x': 10, 'y': 20, 'width': 60, 'height': 24}, 'enabled': True, 'offscreen': False},
                {'control_id': 'c2', 'name': 'Cancelar', 'bounds': {'x': 80, 'y': 20, 'width': 60, 'height': 24}, 'enabled': True, 'offscreen': False},
                {'control_id': 'c3', 'name': 'Cancelar', 'bounds': {'x': 150, 'y': 20, 'width': 60, 'height': 24}, 'enabled': True, 'offscreen': False},
                {'control_id': 'c4', 'name': 'Guardar borrador', 'bounds': {'x': 220, 'y': 20, 'width': 90, 'height': 24}, 'enabled': False, 'offscreen': False},
                {'control_id': 'c5', 'name': 'Oculto', 'bounds': {'x': 2000, 'y': 20, 'width': 50, 'height': 24}, 'enabled': True, 'offscreen': True},
            ],
        }
        ok = resolve_semantic_target(obs, 'botón Enviar')
        self.assertEqual((ok['status'], ok['source'], ok['point']), ('found', 'uia', {'x': 40, 'y': 32}))
        self.assertIsNotNone(ok['overlay_annotation'])

        dup = resolve_semantic_target(obs, 'Cancelar')
        self.assertEqual(dup['status'], 'ambiguous')
        self.assertIsNone(dup['point'])

        dis = resolve_semantic_target(obs, 'Guardar borrador')
        self.assertEqual(dis['status'], 'disabled')

        off = resolve_semantic_target(obs, 'Oculto')
        self.assertEqual(off['status'], 'offscreen')

        ocr_lines = [
            {'text': 'Exportar PDF', 'box': [[10, 10], [90, 10], [90, 30], [10, 30]], 'recognizer_score': 0.96},
        ]
        ocr = resolve_semantic_target(obs, 'Exportar PDF', ocr_lines=ocr_lines, ocr_transform={'offset_x': 500, 'offset_y': 300})
        self.assertEqual((ocr['status'], ocr['source'], ocr['point']), ('found', 'ocr', {'x': 550, 'y': 320}))

        miss = resolve_semantic_target(obs, 'Inexistente', ocr_lines=ocr_lines, allow_visual_grounding=True)
        self.assertEqual(miss['status'], 'needs_visual_grounding')


class InputTakeoverTests(unittest.TestCase):
    def test_takeover_modes_and_desk_nudge_filtering(self):
        self.assertEqual(TAKEOVER_LIMITS, {'sensitive': 5.0, 'standard': 10.0, 'controller': 16.0})
        t = TakeoverTracker('sensitive', pause_s=0.3, grace_s=1.0)
        t.task_started(10.0)
        self.assertFalse(t.moved(100, 100, 10.05))
        # Tiny 3px desk jitter does not cancel
        self.assertFalse(t.moved(103, 100, 10.10))
        # Net displacement >= 5px in sensitive mode cancels immediately
        self.assertTrue(t.moved(106, 100, 10.15))

        # Pause > 300ms resets anchor
        t2 = TakeoverTracker('standard', pause_s=0.3, grace_s=1.0)
        t2.task_started(20.0)
        self.assertFalse(t2.moved(200, 200, 20.05))
        self.assertFalse(t2.moved(206, 200, 20.10))
        # After 0.5s pause, anchor resets to new point
        self.assertFalse(t2.moved(210, 200, 20.60))
        self.assertFalse(t2.moved(214, 200, 20.65))
        self.assertTrue(t2.moved(221, 200, 20.70))

    def test_align_pointer_checked(self):
        pos = [100, 100]
        def get_pos(): return (pos[0], pos[1])
        def move_ok(x, y): pos[0], pos[1] = x, y
        self.assertEqual(align_pointer_checked(150, 150, get_pos, move_ok, 'standard')['confirmed'], True)

        # User pulls pointer far away during move -> immediate abort
        def move_drifted(x, y): pos[0], pos[1] = x + 40, y
        with self.assertRaisesRegex(ValueError, 'moved off target'):
            align_pointer_checked(300, 300, get_pos, move_drifted, 'standard')

    def test_windows_input_cancel_latency_under_50ms(self):
        wi = WindowsInput()
        try:
            wi.set_takeover_mode('sensitive')
            latencies = []
            for i in range(10):
                wi.cancel('test_takeover')
                metrics = wi.last_cancel_metrics()
                latencies.append(metrics['cancel_latency_ms'])
                self.assertEqual(metrics['takeover_mode'], 'sensitive')
            latencies.sort()
            p95 = latencies[math.ceil(0.95 * len(latencies)) - 1]
            self.assertLess(p95, 50.0)
        finally:
            wi.close()


if __name__ == '__main__':
    unittest.main()
