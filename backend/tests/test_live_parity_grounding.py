"""AX structured grounding regressions (Freefall AX-first resolver pattern)."""
from __future__ import annotations

import tempfile
import unittest

from backend.live import protocol as proto
from backend.tests.test_freefall_live import FakeASR, create_attached, make_service


CANDIDATES = [
    {'role': 'Button', 'name': 'Enviar', 'bounds': {'x': 600, 'y': 330, 'width': 80, 'height': 60},
     'window_id': 10, 'observation_id': 'obs-1', 'enabled': True},
    {'role': 'Edit', 'name': 'Buscar en la página', 'bounds': {'x': 100, 'y': 80, 'width': 400, 'height': 40},
     'window_id': 10, 'observation_id': 'obs-1', 'enabled': True},
    {'role': 'Button', 'name': 'Resultado 1', 'bounds': {'x': 100, 'y': 200, 'width': 200, 'height': 30},
     'window_id': 10, 'observation_id': 'obs-2', 'enabled': True},
    {'role': 'Button', 'name': 'Resultado 2', 'bounds': {'x': 100, 'y': 240, 'width': 200, 'height': 30},
     'window_id': 10, 'observation_id': 'obs-2', 'enabled': True},
    {'role': 'Button', 'name': 'Eliminar', 'bounds': {'x': 900, 'y': 20, 'width': 70, 'height': 30},
     'window_id': 10, 'enabled': False},
    {'role': 'Button', 'name': 'Fuera de pantalla', 'bounds': {'x': 4000, 'y': 20, 'width': 70, 'height': 30},
     'window_id': 10, 'offscreen': True},
    {'role': 'Button', 'name': 'Otra ventana', 'bounds': {'x': 400, 'y': 300, 'width': 70, 'height': 30},
     'window_id': 99, 'enabled': True},
]


class AxMatchTests(unittest.TestCase):
    def test_spanish_name_role_and_bounds_center(self):
        match = proto.match_ax_element('el botón Enviar', CANDIDATES)
        self.assertIsNotNone(match)
        self.assertEqual(match['source'], 'ax_match')
        self.assertEqual(match['label'], 'Enviar')
        self.assertEqual(match['point'], {'x': 640, 'y': 360})
        self.assertGreaterEqual(match['confidence'], 0.9)
        self.assertEqual(match['candidate']['observation_id'], 'obs-1')

    def test_role_word_and_ordinal_pick_in_reading_order(self):
        match = proto.match_ax_element('el segundo botón resultado', CANDIDATES)
        self.assertIsNotNone(match)
        self.assertEqual(match['label'], 'Resultado 2')
        self.assertEqual(match['point'], {'x': 200, 'y': 255})
        match_last = proto.match_ax_element('el último resultado', CANDIDATES)
        self.assertEqual(match_last['label'], 'Resultado 2')
        field = proto.match_ax_element('el campo de búsqueda', CANDIDATES)
        self.assertEqual(field['label'], 'Buscar en la página')
        # Ordinal out of range must not invent a target.
        self.assertIsNone(proto.match_ax_element('el noveno resultado', CANDIDATES))

    def test_disabled_offscreen_invalid_bounds_and_unknown_are_ignored(self):
        self.assertIsNone(proto.match_ax_element('Eliminar', CANDIDATES))
        self.assertIsNone(proto.match_ax_element('Fuera de pantalla', CANDIDATES))
        self.assertIsNone(proto.match_ax_element('inexistente total', CANDIDATES))
        self.assertIsNone(proto.match_ax_element('algo', [
            {'role': 'Button', 'name': 'algo', 'bounds': {'x': 0, 'y': 0, 'width': 0, 'height': 20}},
            {'role': 'Button', 'name': 'algo', 'bounds': {'x': 'x', 'y': 0, 'width': 20, 'height': 20}},
        ]))


class GroundingServiceTests(unittest.TestCase):
    def test_ground_uses_ax_match_and_rejects_other_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Haz clic ahí'))
            try:
                sid = create_attached(svc, events)
                ctx = svc.handle_control(sid, {'type': 'context.update', 'context': {
                    'current_window': {'window_id': 10, 'pid': 20, 'title': 'Chrome', 'process_name': 'chrome.exe'},
                    'ax_elements': CANDIDATES,
                }})
                self.assertTrue(ctx['ok'])
                ground = svc.ground(sid, selector='el botón Enviar')
                self.assertEqual(ground['status'], 'FOUND')
                self.assertEqual(ground['source'], 'ax_match')
                self.assertEqual(ground['point'], {'x': 640, 'y': 360})
                self.assertEqual(ground['observation_id'], 'obs-1')
                self.assertEqual(ground['target']['window_id'], 10)
                # A target from another window is not grounded from the AX table.
                wrong = svc.ground(sid, selector='Otra ventana')
                self.assertEqual(wrong['status'], 'UNKNOWN')
                self.assertIsNone(wrong.get('point'))
                self.assertEqual(wrong['ax_rejected'], 'window_mismatch')
                # A twin higher up in another window does not hide the one in front.
                twin = {'role': 'Button', 'name': 'Enviar', 'window_id': 99, 'bounds': {'x': 0, 'y': 0, 'width': 80, 'height': 20}}
                svc.handle_control(sid, {'type': 'context.update', 'context': {'ax_elements': [twin, *CANDIDATES]}})
                self.assertEqual(svc.ground(sid, selector='el botón Enviar')['point'], {'x': 640, 'y': 360})
                # Context stays bounded.
                with self.assertRaises(ValueError):
                    svc.handle_control(sid, {'type': 'context.update', 'context': {'ax_elements': 'bad'}})
                with self.assertRaises(ValueError):
                    svc.handle_control(sid, {'type': 'context.update', 'context': {'ax_elements': [{}] * 65}})
            finally:
                svc.close()

    def test_context_point_fallback_still_works_without_ax_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, broker, events, actions, clock = make_service(tmp, asr=FakeASR(final='Haz clic ahí'))
            try:
                sid = create_attached(svc, events)
                svc.handle_control(sid, {'type': 'context.update', 'context': {
                    'current_window': {'window_id': 10},
                    'point': {'x': 640, 'y': 360, 'confidence': 0.92, 'label': 'Enviar', 'source': 'sentinel_uia'},
                }})
                ground = svc.ground(sid, selector='Enviar')
                self.assertEqual(ground['status'], 'FOUND')
                self.assertEqual(ground['source'], 'client_context')
                self.assertEqual(ground['point'], {'x': 640, 'y': 360})
            finally:
                svc.close()


if __name__ == '__main__':
    unittest.main()
