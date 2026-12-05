"""Regression tests for AXX Magic Pen V8 Industrial Modeling & Finishing Engine."""
from __future__ import annotations

import unittest

from backend.presentation_plan import validate_plan
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.v8_industrial_components import (
    assemble_gaming_pc_v8,
    build_aio_v8,
    build_cable_harness_v8,
    build_chassis_v8,
    build_fan_v8,
    build_gpu_v8,
    build_motherboard_v8,
    build_psu_v8,
    build_radiator_v8,
    wrap_single_component,
)
from backend.spatial.v8_primitives import Frame, Ids, V8_MATERIALS, round_poly, rrect, slot


class TestV8IndustrialEngine(unittest.TestCase):
    def test_primitives_and_frames(self):
        self.assertEqual(V8_MATERIALS['rgb']['color'], '#ffffff')
        poly = rrect(2.0, 1.0, 0.15, 3)
        self.assertGreaterEqual(len(poly), 12)
        sl = slot(0.0, 0.0, 0.5, 0.15, 90.0, hole=True)
        self.assertGreaterEqual(len(sl), 8)
        f = Frame.for_axis('y-', origin=(1.0, 2.0, 3.0))
        pt = f.point((0.0, 0.0, 1.0))
        self.assertAlmostEqual(pt[1], 1.0, places=3)

    def test_all_standalone_v8_components_validate_and_pass_gate(self):
        builders = [
            ('fan', lambda: build_fan_v8(Ids())),
            ('gpu', lambda: build_gpu_v8(Ids())),
            ('motherboard', lambda: build_motherboard_v8(Ids())),
            ('radiator', lambda: build_radiator_v8(Ids())),
            ('aio', lambda: build_aio_v8(Ids())),
            ('psu', lambda: build_psu_v8(Ids())),
            ('chassis', lambda: build_chassis_v8(Ids())),
            ('cables', lambda: build_cable_harness_v8(Ids())),
        ]
        for name, fn in builders:
            with self.subTest(component=name):
                plan = wrap_single_component(fn(), f'Test {name}')
                validate_plan(plan)
                gate = run_deterministic_gate(plan)
                self.assertTrue(gate['passed'], f'{name} failed gate: {gate["blockers"]}')
                self.assertEqual(gate['ai_tokens_used'], 0)

    def test_gaming_pc_v8_full_assembly(self):
        plan = assemble_gaming_pc_v8({'theme': 'white_panoramic', 'rgb_scheme': 'rainbow'})
        validate_plan(plan)
        gate = run_deterministic_gate(
            plan,
            required_groups=['Chasis Panoramico', 'Placa Base ATX', 'GPU Triple Ventilador', 'Radiador 360mm', 'Bomba AIO', 'Fuente Modular PSU', 'Cableado Trenzado'],
            min_industrial_finishes=5,
            min_instance_total=500,
        )
        self.assertTrue(gate['passed'], f'PC V8 gate failed: {gate["blockers"]}')
        self.assertGreaterEqual(gate['total_objects'], 250)
        self.assertGreaterEqual(gate['total_instances'], 1000)
        self.assertGreaterEqual(len(gate['industrial_finishes']), 6)

    def test_preset_v8_candidate_not_auto_activated(self):
        preset = methodology_candidate('product', version=8)
        self.assertEqual(preset['name'], 'MAGIC PEN — HYBRID PROFESSIONAL FIDELITY')
        self.assertEqual(preset['state'], 'candidate')
        self.assertFalse(preset['default'])
        self.assertTrue(preset['visual_review_pending'])
        self.assertIn('industrial_v8', preset)


if __name__ == '__main__':
    unittest.main()
