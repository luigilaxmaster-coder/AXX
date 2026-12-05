"""Regression tests for AXX Magic Pen V9 (Reference Lock, Surface Modeling, Continuous RGB, Preset V9)."""
from __future__ import annotations

import pathlib
import tempfile
import unittest

from backend.presentation_plan import validate_plan
from backend.spatial.deterministic_gate import run_deterministic_gate
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.reference_lock import ReferenceLockError, create_reference_lock, verify_reference_lock
from backend.spatial.v8_industrial_components import wrap_single_component
from backend.spatial.v8_primitives import Ids
from backend.spatial.v9_gaming_pc_engine import assemble_gaming_pc_v9, build_black_panoramic_chassis_v9, build_motherboard_v9
from backend.spatial.v9_surface_modeling import build_aerodynamic_fan_v9, build_sculpted_gpu_v9


class TestV9SurfaceAndReferenceLock(unittest.TestCase):
    def test_reference_lock_blocks_silent_substitution_and_assembly_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = pathlib.Path(td) / 'orig.bin'
            p2 = pathlib.Path(td) / 'other.bin'
            p1.write_bytes(b'original-black-panoramic-pc')
            p2.write_bytes(b'different-white-exploded-pc')
            lock = create_reference_lock(
                p1, object_id='pc_black', identity='Black panoramic PC', assembly_state='assembled',
                primary_colors=['black'], materials=['glass'], proportions={'d_h': 1.0},
                visible_components=['chassis'], layout='dual_chamber', orientation='3q',
                mounting_config='horizontal_gpu', distinctive_features=['45deg_glass'],
            )
            self.assertTrue(verify_reference_lock(lock, image_path=p1, comparison_assembly_state='assembled')['verified'])
            with self.assertRaises(ReferenceLockError):
                verify_reference_lock(lock, image_path=p2, comparison_assembly_state='assembled')
            with self.assertRaises(ReferenceLockError):
                verify_reference_lock(lock, image_path=p1, comparison_assembly_state='exploded')

    def test_v9_lofted_fan_and_sculpted_gpu_validate_and_pass_clearance(self):
        fan = build_aerodynamic_fan_v9(Ids())
        env = fan['meta']['fan_envelope']
        self.assertLess(env['blade_tip_r'], env['bore_r'])
        fan_plan = wrap_single_component(fan, 'Fan V9')
        validate_plan(fan_plan)
        gate = run_deterministic_gate(fan_plan, fan_envelopes=[env])
        self.assertTrue(gate['passed'], gate['blockers'])

        gpu = build_sculpted_gpu_v9(Ids())
        gpu_plan = wrap_single_component(gpu, 'GPU V9')
        validate_plan(gpu_plan)
        self.assertTrue(run_deterministic_gate(gpu_plan)['passed'])

    def test_v9_gaming_pc_full_assembly(self):
        plan = assemble_gaming_pc_v9({'ram_rgb': False})
        validate_plan(plan)
        gate = run_deterministic_gate(
            plan,
            required_groups=['Chasis Panoramico Negro V9', 'Placa Base ATX V9', 'Tarjeta Grafica RTX V9', 'Radiador 360mm Blanco V9', 'Bomba AIO Infinita V9'],
            min_industrial_finishes=5,
            min_instance_total=300,
        )
        self.assertTrue(gate['passed'], gate['blockers'])
        self.assertIn('pcb_silkscreen', gate['industrial_finishes'])

    def test_preset_v9_candidate_not_auto_activated(self):
        preset = methodology_candidate('product', version=9)
        self.assertEqual(preset['name'], 'MAGIC PEN — HYBRID PROFESSIONAL FIDELITY V9')
        self.assertEqual(preset['state'], 'candidate')
        self.assertFalse(preset['default'])
        self.assertTrue(preset['visual_review_pending'])
        self.assertIn('photoreal_v9', preset)


if __name__ == '__main__':
    unittest.main()
