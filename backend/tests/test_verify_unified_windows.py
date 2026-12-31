"""Pure report-classification tests for the native Windows fixture probe."""
from pathlib import Path
import runpy
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'verify-unified-windows.py'
summarize = runpy.run_path(str(SCRIPT))['summarize_non_interference']


def sample(phase='idle', foreground=100, x=10, y=20, clipboard=4, last_input_tick=50):
    return {'phase': phase, 'foreground': foreground, 'x': x, 'y': y,
            'clipboard': clipboard, 'last_input_tick': last_input_tick}


class NativeNonInterferenceReportTests(unittest.TestCase):
    def test_stable_idle_and_operations_pass(self):
        report = summarize([sample(), sample(phase='uia_read'), sample(phase='uia_read')])
        self.assertEqual(report['result'], 'PASS')
        self.assertEqual(report['focus_changes'], 0)
        self.assertEqual(report['pointer_changes'], 0)

    def test_unattributed_pointer_or_focus_changes_fail_closed(self):
        report = summarize([sample(phase='uia_read'), sample(phase='uia_read', x=11),
                            sample(phase='uia_read', foreground=101, x=11)])
        self.assertEqual(report['result'], 'FAIL')
        self.assertEqual(report['pointer_changes'], 1)
        self.assertEqual(report['focus_changes'], 1)
        self.assertEqual(report['changes_by_phase']['uia_read']['input_tick_changes'], 0)

    def test_coincident_input_makes_attribution_inconclusive_not_pass(self):
        report = summarize([sample(phase='uia_read'), sample(phase='uia_read', x=11, last_input_tick=51)])
        self.assertEqual(report['result'], 'INCONCLUSIVE_POSSIBLE_EXTERNAL_INPUT')
        self.assertEqual(report['pointer_changes'], 1)
        self.assertEqual(report['last_input_tick_changes'], 1)

    def test_operation_boundary_is_reported_separately(self):
        report = summarize([sample(phase='uia_read'), sample(phase='between_operations', x=11)])
        self.assertEqual(report['result'], 'FAIL')
        self.assertEqual(report['changes_by_phase']['operation_boundary']['pointer_changes'], 1)


if __name__ == '__main__':
    unittest.main()
