"""Positive & Deliberate Negative Regression Tests for Magic Pen Universal Quality Engine."""
from __future__ import annotations

import copy
import pathlib
import tempfile
import unittest

from backend.magic_pen import MagicPenService
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.knowledge_library import GeometricKnowledgeLibrary
from backend.spatial.quality_floor import (
    build_quality_receipt,
    evaluate_quality_floor,
    is_receipt_valid_for_plan,
)
from backend.spatial.v9_gaming_pc_engine import assemble_gaming_pc_v9


class TestUniversalQualityEngine(unittest.TestCase):
    def test_magic_pen_service_exposes_executable_skills_and_receipts(self):
        with tempfile.TemporaryDirectory() as td:
            svc = MagicPenService(td)
            try:
                catalog = svc.list_geometric_skills()
                self.assertGreaterEqual(len(catalog), 17)
                sel = svc.select_geometric_skills({
                    'features': ['toothed_profile', 'cable_route', 'twisted_blades'],
                    'surface_classes': ['mechanical', 'aerodynamic'],
                })
                chosen_ids = {s['id'] for s in sel['skills']}
                self.assertIn('spur_gear', chosen_ids)
                self.assertIn('braided_route', chosen_ids)

                # Execute a real bounded geometric skill through MagicPenService
                gear = svc.execute_geometric_skill('spur_gear', {'teeth': 12, 'radius': 0.5, 'thickness': 0.2, 'bore': 0.12}, {'label': 'Engranaje motor', 'group': 'Transmision'})
                self.assertEqual(len(gear['objects']), 1)
                self.assertTrue(gear['provenance']['structural_validation'])
                self.assertFalse(gear['provenance']['visual_approval'])

                # Attach revision-bound quality receipt to V10 PC baseline and verify invalidation on edit
                plan = assemble_gaming_pc_v9({'ram_rgb': False})
                receipt = svc.evaluate_plan_quality(
                    plan,
                    generation_id='gen-pc-v10',
                    scene_revision=1,
                    requested_quality='professional',
                    object_domain='electronic_industrial',
                    skills_used=['airfoil', 'smd_field', 'fastener_field', 'braided_route'],
                    required_components=['chasis', 'placa base', 'gpu', 'radiador'],
                )
                self.assertTrue(svc.verify_quality_receipt(receipt, plan, scene_revision=1))
                # UNKNOWN gates (G7/G8 without render/visual review) must NEVER produce PASS
                self.assertEqual(receipt['gates']['G7_performance_export']['state'], 'UNKNOWN')
                self.assertEqual(receipt['gates']['G8_visual_quality']['state'], 'UNKNOWN')
                self.assertNotEqual(receipt['quality_state'], 'PASS')

                # Modifying any part must immediately invalidate the prior receipt
                edited = copy.deepcopy(plan)
                edited['scene']['objects'][0]['color'] = '#ff0000'
                self.assertFalse(svc.verify_quality_receipt(receipt, edited, scene_revision=1))
            finally:
                svc.close()

    def test_deliberate_negative_cases_are_rejected_by_quality_floor(self):
        base_steps = [
            {'id': 's1', 'title': 'A', 'body': 'Body A', 'narration': 'Nar A', 'basis': 'assumed'},
            {'id': 's2', 'title': 'B', 'body': 'Body B', 'narration': 'Nar B', 'basis': 'assumed'},
        ]

        # Negative 1: Fan without blades
        fan_no_blades = {
            'schema_version': '1.1', 'kind': 'presentation', 'title': 'Ventilador roto', 'summary': 'Sin aspas', 'fidelity': 'conceptual', 'steps': base_steps,
            'scene': {'fidelity': 'conceptual', 'objects': [{'id': 'o1', 'label': 'Marco ventilador', 'group': 'Ventilador', 'shape': 'box', 'size': [1, 1, 0.2], 'position': [0, 0, 0], 'color': '#222222'}]},
        }
        r1 = evaluate_quality_floor(fan_no_blades)
        self.assertEqual(r1['quality_state'], 'FAIL')
        self.assertTrue(r1['mandatory_veto'])

        # Negative 2: Planetary gearbox mechanism without any gears
        box_no_gears = {
            'schema_version': '1.1', 'kind': 'presentation', 'title': 'Caja planetaria', 'summary': 'Sin transmision', 'fidelity': 'conceptual', 'steps': base_steps,
            'scene': {'fidelity': 'conceptual', 'objects': [{'id': 'o1', 'label': 'Carcasa reductora planetaria', 'group': 'Caja Planetaria', 'shape': 'cylinder', 'size': [2, 1, 2], 'position': [0, 0, 0], 'color': '#444444'}]},
        }
        r2 = evaluate_quality_floor(box_no_gears)
        self.assertEqual(r2['quality_state'], 'FAIL')

        # Negative 3: Heart anatomical object without cardiac structures
        bare_heart = {
            'schema_version': '1.1', 'kind': 'presentation', 'title': 'Corazon humano', 'summary': 'Solo esfera', 'fidelity': 'illustrative', 'steps': base_steps,
            'scene': {'fidelity': 'illustrative', 'objects': [{'id': 'o1', 'label': 'Corazon generico', 'group': 'Corazon', 'shape': 'sphere', 'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#aa2222'}]},
        }
        r3 = evaluate_quality_floor(bare_heart)
        self.assertEqual(r3['quality_state'], 'FAIL')

        # Negative 4: Missing required blueprint component veto
        r4 = evaluate_quality_floor(bare_heart, required_components=['aorta', 'ventriculo'])
        self.assertEqual(r4['gates']['G1_anatomy_coverage']['state'], 'FAIL')

    def test_persistent_knowledge_library_isolation_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            lib_path = pathlib.Path(td) / 'knowledge.json'
            lib = GeometricKnowledgeLibrary(lib_path)
            lib.register_candidate(
                recipe_id='aerodynamic_impeller', family='aerodynamic',
                parameters={'blade_count': 9, 'camber': 0.11}, operators=['blade', 'revolve'],
                materials=['abs_satin'], anchors=['hub_center'], provenance='v9_surface_modeling',
            )
            # Promotion must fail if any verification check is False
            with self.assertRaises(ValueError):
                lib.promote_candidate('aerodynamic_impeller', verification_checks={'parametrizable': True, 'visual_ok': False})

            all_ok = {k: True for k in ('parametrizable', 'dimension_variation', 'orientation_variation', 'cross_object', 'topology_ok', 'materials_ok', 'export_ok', 'visual_ok')}
            with self.assertRaises(ValueError):
                lib.promote_candidate('aerodynamic_impeller', verification_checks=all_ok, works_for=['fan', 'turbine'])
            candidate = lib.list_recipes('candidates')['aerodynamic_impeller']
            evidence = {
                'scene_sha256': 'a' * 64, 'render_sha256': 'b' * 64, 'scene_revision': 1,
                'recipe_sha256': candidate['sha256'], 'variation_case_ids': ['bearing-small', 'bearing-large'],
                'generalization_case_ids': ['fan', 'turbine'], 'render_environment': 'browser_actual',
                'visual_review': {'scene_sha256': 'a' * 64, 'render_sha256': 'b' * 64,
                                  'source': 'actual_render', 'score': 95, 'critical_defects': []},
                'export_sha256': 'c' * 64, 'export_roundtrip_verified': True,
            }
            approval = {'approved': True, 'source': 'human', 'reviewer': 'test owner'}
            v1 = lib.promote_candidate('aerodynamic_impeller', verification_checks=all_ok,
                                       evidence=evidence, human_visual_approval=approval,
                                       works_for=['fan', 'turbine'])
            self.assertEqual(v1['state'], 'approved')

            # Register a bad v2 and reject it -> approved v1 MUST remain untouched!
            lib.register_candidate(
                recipe_id='aerodynamic_impeller', family='aerodynamic',
                parameters={'blade_count': 2, 'camber': 0.0}, operators=['extrude'],
                materials=['plastic'], anchors=['hub_center'], provenance='bad_gen',
            )
            lib.reject_candidate('aerodynamic_impeller', reason='Flat blades failed visual audit', fails_for=['fan'])
            # Reload from disk to verify persistence across sessions
            lib2 = GeometricKnowledgeLibrary(lib_path)
            recipes = lib2.list_recipes()
            self.assertEqual(recipes['approved']['aerodynamic_impeller']['parameters']['blade_count'], 9)
            self.assertIn('aerodynamic_impeller', recipes['rejected'])

    def test_universal_professional_quality_preset_candidate(self):
        p = methodology_candidate('product', version=11)
        self.assertEqual(p['name'], 'MAGIC PEN — UNIVERSAL PROFESSIONAL QUALITY')
        self.assertEqual(p['state'], 'candidate')
        self.assertFalse(p['default'])
        self.assertIn('universal_quality_engine', p)


if __name__ == '__main__':
    unittest.main()
