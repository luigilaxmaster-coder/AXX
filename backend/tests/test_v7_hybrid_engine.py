"""Unit tests for AXX Magic Pen V7 Hybrid Geometry Engine, Deterministic Gate, Job Budget & Reconciled SpendBudget."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.spend_budget import SpendBudget, prices_for
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.job_budget import JobBudgetExceededError, JobExecutionBudget
from backend.spatial.v7_feature_library import (
    build_chassis_assembly, build_fan_assembly, build_gpu_assembly, build_motherboard_assembly,
)


class V7HybridEngineTests(unittest.TestCase):
    def test_fan_and_gpu_guarantee_blade_clearance_inside_bore(self):
        fan = build_fan_assembly(1, [0, 0, 0], diameter=1.2, thickness=0.25, axis='z+', blade_count=9)
        self.assertTrue(fan['envelope']['blade_within_bore'])
        self.assertLess(fan['envelope']['blade_tip_r'], fan['envelope']['bore_r'])

        gpu = build_gpu_assembly(1, [0, 0, 0], length=2.8, height=0.45, depth=1.1, fan_count=3)
        self.assertEqual(len(gpu['fan_envelopes']), 3)
        for env in gpu['fan_envelopes']:
            self.assertTrue(env['fits_inside_shroud'])
            self.assertLess(env['blade_tip_r'], env['aperture_r'])

    def test_deterministic_gate_catches_rotor_protrusion_and_glass_misalignment(self):
        plan = {'scene': {'objects': [
            {'id': 'o1', 'label': 'Cristal', 'shape': 'box', 'size': [2, 2, 0.05], 'position': [0, 0, 2.5], 'material': 'glass'},
        ]}}
        gate = run_deterministic_gate(
            plan,
            fan_envelopes=[{'blade_tip_r': 0.55, 'bore_r': 0.45}],
            glass_plane_z=1.0,
            required_groups=['Gabinete ATX'],
        )
        self.assertFalse(gate['passed'])
        kinds = {b['kind'] for b in gate['blockers']}
        self.assertIn('rotor_protrusion', kinds)
        self.assertIn('glass_misaligned', kinds)
        self.assertIn('missing_required_group', kinds)
        self.assertEqual(gate['ai_tokens_used'], 0)

    def test_job_execution_budget_enforces_call_and_duplicate_audit_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            jb = JobExecutionBudget(max_paid_calls=2, max_repairs=1, max_visual_audits=2, cache_path=Path(tmp) / 'c.json')
            jb.check_call('engineer_spec')
            jb.record_call('engineer_spec', model='glm-5.4', seconds=2.0, usd=0.004)
            jb.check_call('visual_audit', revision_hash='rev1')
            jb.record_call('visual_audit', model='kimi-k2.7-code', seconds=1.5, usd=0.003, revision_hash='rev1')
            with self.assertRaises(JobBudgetExceededError):
                jb.check_call('visual_audit', revision_hash='rev1')
            with self.assertRaises(JobBudgetExceededError):
                jb.check_call('repair')

    def test_reconciled_ollama_cloud_pricing_and_statement(self):
        p = prices_for({'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1'})
        self.assertFalse(p['assumed'])
        self.assertEqual(p['confidence'], 'reconciled_calibrated')
        self.assertLess(p['out'], 3.0)  # Never Anthropic $15/1M!

        with tempfile.TemporaryDirectory() as tmp:
            sb = SpendBudget(Path(tmp) / 'ledger.json')
            sb.reconcile_provider_statement(
                provider='ollama_cloud', provider_reported_usd=1.64,
                provider_reported_requests=435, provider_reported_tokens=1600000,
            )
            s = sb.summary()
            self.assertEqual(s['provider_reported_usd'], 1.64)
            self.assertEqual(s['confidence'], 'reconciled_calibrated')
            self.assertAlmostEqual(s['avg_usd_per_request_calibrated'], 1.64 / 435, places=4)

    def test_preset_v7_is_candidate_and_not_default(self):
        p = methodology_candidate('electronic', version=7)
        self.assertEqual(p['name'], 'MAGIC PEN — HYBRID ULTRA FIDELITY')
        self.assertEqual(p['state'], 'candidate')
        self.assertFalse(p['default'])


if __name__ == '__main__':
    unittest.main()
