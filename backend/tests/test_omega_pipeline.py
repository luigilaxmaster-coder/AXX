"""End-to-end deterministic tests for PROJECT OMEGA runner, independent evaluator, and report."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import unittest

from backend.omega.runner import run_omega
from scripts.verify_omega import evaluate_run
import importlib.util

_ROOT = Path(__file__).resolve().parents[2]
_rep_spec = importlib.util.spec_from_file_location('omega_report', _ROOT / 'scripts' / 'omega-report.py')
_rep_mod = importlib.util.module_from_spec(_rep_spec)
_rep_spec.loader.exec_module(_rep_mod)


class OmegaPipelineTests(unittest.TestCase):
    def test_omega_quick_no_record_produces_verified_12_act_artifacts_and_report(self):
        res = run_omega(profile='quick', record=False)
        run_dir = Path(res['run_dir'])
        try:
            acc = evaluate_run(run_dir)
            self.assertEqual(acc['summary']['FAIL'], 0, json.dumps(acc, indent=2, ensure_ascii=False))
            self.assertEqual(acc['criteria']['OMEGA-17']['status'], 'PASS')
            self.assertEqual(acc['criteria']['OMEGA-15']['status'], 'PASS')
            self.assertEqual(acc['criteria']['OMEGA-16']['status'], 'PASS')
            self.assertEqual(acc['criteria']['OMEGA-05']['status'], 'PASS')
            self.assertEqual(acc['criteria']['OMEGA-20']['status'], 'PASS')
            self.assertEqual(acc['criteria']['OMEGA-21']['status'], 'PASS')
            report_html, summary_md = _rep_mod.build_report(run_dir)
            self.assertTrue(report_html.is_file())
            self.assertTrue(summary_md.is_file())
            self.assertIn('OMEGA-17', report_html.read_text(encoding='utf-8'))
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
