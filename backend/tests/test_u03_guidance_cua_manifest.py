"""Focused U03 tests: CUA Windows capability manifest, isolated fail-closed gate, and window-bound observation."""
from __future__ import annotations

import time
import unittest

from backend.agents.cua_effects import CUAEffectsAdapter


class U03GuidanceCUAManifestTests(unittest.TestCase):
    def test_platform_manifest_and_isolated_fail_closed(self):
        dispatched = []
        adapter = CUAEffectsAdapter(
            action_executor=lambda req: (dispatched.append(req) or {'delivered': True}),
            isolated_sandbox_available=False,
        )
        manifest = adapter.platform_capability_manifest()
        self.assertEqual(manifest['platform'], 'windows')
        self.assertFalse(manifest['modes']['ISOLATED']['supported'])
        self.assertEqual(manifest['modes']['ISOLATED']['status'], 'UNAVAILABLE_FAIL_CLOSED')
        self.assertFalse(manifest['universal_background_cursor_claimed'])

        with self.assertRaisesRegex(RuntimeError, 'ISOLATED_MODE_UNAVAILABLE'):
            adapter.dispatch(
                action='click',
                app_class='wpf_native',
                mode='sandbox_vm',
                target={'control_id': 'btn_save'},
                authorization_token='tok-1',
                precondition=lambda: True,
                postcondition=lambda: True,
            )
        self.assertEqual(dispatched, [])

    def test_window_observation_contract_rejects_mismatch_occlusion_and_staleness(self):
        expected = {'window_id': 1001, 'pid': 4242, 'process_started': 1700000000.0}
        good = {
            **expected,
            'image_sha256': 'a' * 64,
            'window_bounds': {'x': 0, 'y': 0, 'width': 800, 'height': 600},
            'observed_at': time.time(),
        }
        self.assertTrue(CUAEffectsAdapter.validate_window_observation(good, expected)['valid'])

        wrong_win = {**good, 'window_id': 9999}
        res_mismatch = CUAEffectsAdapter.validate_window_observation(wrong_win, expected)
        self.assertFalse(res_mismatch['valid'])
        self.assertEqual(res_mismatch['state'], 'UNKNOWN')

        occluded = {**good, 'occluded': True}
        res_occ = CUAEffectsAdapter.validate_window_observation(occluded, expected)
        self.assertFalse(res_occ['valid'])
        self.assertEqual(res_occ['state'], 'WAITING_USER')

        stale = {**good, 'observed_at': time.time() - 30.0}
        res_stale = CUAEffectsAdapter.validate_window_observation(stale, expected, max_age_s=5.0)
        self.assertFalse(res_stale['valid'])
        self.assertEqual(res_stale['reason'], 'STALE_OBSERVATION')


if __name__ == '__main__':
    unittest.main()
