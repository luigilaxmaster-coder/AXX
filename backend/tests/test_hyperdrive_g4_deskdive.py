import math
import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from backend.actions import windows_automation as uia
from backend.actions.hyperdrive_contract import build_action_spec, validate_action_spec
from backend.actions.native_capture import capture_region_image, capture_window_fast, release_thread_cache
from backend.actions.verification_engine import (
    VERDICT_CONFIRMED,
    VERDICT_CONTRADICTED,
    VERDICT_UNCERTAIN,
    VerificationEngine,
)


def _spawn_fixture():
    fixture_script = Path(__file__).with_name('win32_button_fixture.py')
    proc = subprocess.Popen(
        # Windows' venv launcher creates another Python PID. This stdlib-only
        # fixture must run as the owned Popen process for strict HWND/PID binding
        # and deterministic kill/wait cleanup.
        [getattr(sys, '_base_executable', None) or sys.executable, str(fixture_script)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + 8.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            error = proc.stderr.read(2000).decode('utf-8', errors='replace')
            proc.stderr.close()
            proc.wait(timeout=3)
            raise RuntimeError(f'Win32 fixture exited ({proc.returncode}): {error}')
        for row in uia.list_windows():
            if row['pid'] == proc.pid and 'AXX Act native fixture' in row['title']:
                return proc, row
        time.sleep(0.05)
    proc.kill()
    proc.wait(timeout=3)
    error = proc.stderr.read(2000).decode('utf-8', errors='replace')
    proc.stderr.close()
    raise RuntimeError('Win32 fixture window did not appear in time: ' + error)


class NativeCaptureTests(unittest.TestCase):
    def tearDown(self):
        release_thread_cache()

    def test_win32_gdi_dib_capture_reuse_and_security_guards(self):
        proc, win = _spawn_fixture()
        try:
            hwnd = win['window_id']
            pid = win['pid']
            birth = uia.process_started(pid)
            bounds = uia.observe_geometry(hwnd)['window_bounds']

            times_ms = []
            reused_flags = []
            for _ in range(15):
                t0 = time.perf_counter()
                shot = capture_window_fast(hwnd, pid, birth, expected_bounds=bounds)
                times_ms.append((time.perf_counter() - t0) * 1000.0)
                reused_flags.append(shot['buffer_reused'])
                self.assertEqual(shot['capture_engine'], 'win32_gdi_dib')
                self.assertGreater(len(shot['jpeg']), 100)

            self.assertFalse(reused_flags[0])
            self.assertTrue(all(reused_flags[1:]))
            warm = sorted(times_ms[1:])
            p95 = warm[math.ceil(0.95 * len(warm)) - 1]
            print(json.dumps({'level': 'WIN32_FIXTURE', 'engine': 'win32_gdi_dib',
                              'warm_p95_ms': round(p95, 3), 'samples': len(times_ms),
                              'width': bounds['width'], 'height': bounds['height']}))
            self.assertLess(p95, 60.0)

            # Region capture over the fixture bounds
            img, meta = capture_region_image(bounds['x'], bounds['y'], 120, 80)
            self.assertEqual(img.size, (120, 80))
            self.assertEqual(meta['engine'], 'win32_gdi_dib')

            # Wrong PID or stale geometry must fail closed
            with self.assertRaises(ValueError):
                capture_window_fast(hwnd, pid + 1, birth)
            with self.assertRaises(ValueError):
                capture_window_fast(hwnd, pid, birth, expected_bounds={**bounds, 'width': bounds['width'] + 10})

            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(ValueError):
                capture_window_fast(hwnd, pid, birth, cancelled=cancel)
        finally:
            proc.kill()
            proc.wait(timeout=3)
            proc.stderr.close()


class VerificationEngineTests(unittest.TestCase):
    def test_pixel_diff_alone_never_confirms_goal(self):
        res = VerificationEngine.verify(region_diff={'changed': True, 'change_ratio': 0.12})
        self.assertEqual(res['action_effect'], VERDICT_UNCERTAIN)
        self.assertEqual(res['goal_status'], VERDICT_UNCERTAIN)
        self.assertTrue(res['pixel_only_never_confirms_goal'])

    def test_no_pixel_change_contradicts_when_only_signal(self):
        res = VerificationEngine.verify(region_diff={'changed': False, 'change_ratio': 0.0})
        self.assertEqual(res['action_effect'], VERDICT_CONTRADICTED)
        self.assertEqual(res['goal_status'], VERDICT_UNCERTAIN)

    def test_semantic_confirmation_and_contradiction(self):
        confirmed = VerificationEngine.verify(
            os_check=lambda: (VERDICT_CONFIRMED, 'Window foreground matches'),
            uia_check=lambda: (VERDICT_CONFIRMED, 'Expected control present'),
            region_diff={'changed': True, 'change_ratio': 0.08},
        )
        self.assertEqual(confirmed['action_effect'], VERDICT_CONFIRMED)
        self.assertEqual(confirmed['goal_status'], VERDICT_CONFIRMED)

        contradicted = VerificationEngine.verify(
            os_check=lambda: (VERDICT_CONFIRMED, 'Window alive'),
            ocr_check=lambda: (VERDICT_CONTRADICTED, 'Expected confirmation text missing'),
        )
        self.assertEqual(contradicted['action_effect'], VERDICT_CONTRADICTED)
        self.assertEqual(contradicted['goal_status'], VERDICT_CONTRADICTED)


class HyperdriveContractTests(unittest.TestCase):
    def test_unified_contract_across_tiers(self):
        fast = build_action_spec(
            tier='fast',
            goal='Bajar la pantalla',
            observation_id='obs-1',
            window_identity={'window_id': 123, 'pid': 456},
            preconditions=['authorized_window', 'foreground'],
            target={'x': 500, 'y': 400},
            action={'action': 'scroll', 'delta_y': -240},
            expected_effect={'type': 'scroll_change'},
            motor_source='reflex',
            evidence={'model_calls': 0, 'guard_path': 'Guardian->REFLEX->ActionExecutor'},
        )
        self.assertEqual(fast['tier'], 'fast')

        # Fast tier cannot claim model calls > 0
        bad_fast = dict(fast, evidence={'model_calls': 1})
        with self.assertRaises(ValueError):
            validate_action_spec(bad_fast)

        # Cannot bypass executor
        bad_bypass = dict(fast, tier='intelligent', evidence={'model_calls': 1, 'bypass_executor': True})
        with self.assertRaises(ValueError):
            validate_action_spec(bad_bypass)


if __name__ == '__main__':
    unittest.main()
