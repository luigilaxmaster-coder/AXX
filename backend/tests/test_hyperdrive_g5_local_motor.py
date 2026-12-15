import unittest

from backend.actions.local_motor import LocalMotorRouter


class _StubGovernor:
    def __init__(self, *, allow=True, reason='ok'):
        self.allow = allow
        self.reason = reason

    def evaluate_vram_admission(self, required_vram_mb, *, requires_cuda=False, active_models=()):
        return {'allowed': self.allow, 'reason': self.reason}


class LocalMotorTests(unittest.TestCase):
    def _obs(self):
        return {
            'truncated': False,
            'observation': {'observation_id': 'obs-g5', 'window_id': 111, 'pid': 222},
            'controls': [
                {'control_id': 'c1', 'name': 'Guardar', 'bounds': {'x': 10, 'y': 20, 'width': 80, 'height': 30}, 'enabled': True, 'offscreen': False},
                {'control_id': 'c2', 'name': 'Duplicado', 'bounds': {'x': 10, 'y': 60, 'width': 80, 'height': 30}, 'enabled': True, 'offscreen': False},
                {'control_id': 'c3', 'name': 'Duplicado', 'bounds': {'x': 100, 'y': 60, 'width': 80, 'height': 30}, 'enabled': True, 'offscreen': False},
            ],
        }

    def test_uia_and_ocr_resolve_without_model_calls(self):
        router = LocalMotorRouter()
        res_uia = router.resolve_and_build(
            goal='Guardar documento', action_type='click', target_query='Guardar', observed_window=self._obs(),
        )
        self.assertEqual(res_uia['status'], 'ready')
        self.assertEqual(res_uia['spec']['tier'], 'fast')
        self.assertEqual(res_uia['spec']['motor_source'], 'uia')
        self.assertEqual(res_uia['spec']['evidence']['model_calls'], 0)

        # Duplicate abstains cleanly
        dup = router.resolve_and_build(
            goal='Click duplicado', action_type='click', target_query='Duplicado', observed_window=self._obs(),
        )
        self.assertEqual(dup['status'], 'abstained')
        self.assertIsNone(dup['spec'])

        # OCR fallback resolves with 0 model calls
        ocr_lines = [{'text': 'Exportar', 'box': [[50, 50], [110, 50], [110, 70], [50, 70]], 'recognizer_score': 0.95}]
        res_ocr = router.resolve_and_build(
            goal='Exportar archivo', action_type='click', target_query='Exportar',
            observed_window=self._obs(), ocr_lines=ocr_lines,
        )
        self.assertEqual(res_ocr['status'], 'ready')
        self.assertEqual(res_ocr['spec']['motor_source'], 'ocr')
        self.assertEqual(res_ocr['spec']['action'], {'action': 'click', 'x': 80, 'y': 60})

    def test_pluggable_grounder_safety_and_vram_gating(self):
        router_blocked = LocalMotorRouter(governor=_StubGovernor(allow=False, reason='CUDA_UNAVAILABLE_ON_IGPU'))
        with self.assertRaises(ValueError):
            router_blocked.register_grounder('vlx', lambda *a: {}, trust_remote_code=True)
        with self.assertRaises(ValueError):
            router_blocked.register_grounder('vlx', lambda *a: {}, license_ok=False)

        router_blocked.register_grounder('dexter', lambda f, q, o: {'status': 'selected', 'point': {'x': 120, 'y': 90}, 'confidence': 0.9}, required_vram_mb=3078, requires_cuda=True)
        blocked = router_blocked.resolve_and_build(
            goal='Click icono', action_type='click', target_query='Icono oculto',
            observed_window=self._obs(), grounder_name='dexter', image_authorized=True, frame_bytes=b'jpg',
        )
        self.assertEqual(blocked['status'], 'blocked_hardware')
        self.assertEqual(blocked['reason'], 'CUDA_UNAVAILABLE_ON_IGPU')

        router_ok = LocalMotorRouter(governor=_StubGovernor(allow=True))
        router_ok.register_grounder('dexter', lambda f, q, o: {'status': 'selected', 'point': {'x': 120, 'y': 90}, 'confidence': 0.92}, required_vram_mb=3078, requires_cuda=True)
        # Missing image authorization must block
        no_auth = router_ok.resolve_and_build(
            goal='Click icono', action_type='click', target_query='Icono',
            observed_window=self._obs(), grounder_name='dexter', image_authorized=False, frame_bytes=b'jpg',
        )
        self.assertEqual(no_auth['status'], 'needs_image_authorization')

        ok = router_ok.resolve_and_build(
            goal='Click icono', action_type='click', target_query='Icono',
            observed_window=self._obs(), grounder_name='dexter', image_authorized=True, frame_bytes=b'jpg',
        )
        self.assertEqual(ok['status'], 'ready')
        self.assertEqual(ok['spec']['tier'], 'intelligent')
        self.assertEqual(ok['spec']['motor_source'], 'local_motor')
        self.assertEqual(ok['spec']['evidence']['guard_path'], 'Guardian->REFLEX->ActionExecutor')


if __name__ == '__main__':
    unittest.main()
