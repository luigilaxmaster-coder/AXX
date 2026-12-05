"""Runtime integration checks for bounded Part Factory skills and quality receipts."""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from backend.presentation_plan import validate_plan
from backend.spatial.geometric_skill_registry import GeometricSkillRegistry
from backend.spatial.knowledge_library import GeometricKnowledgeLibrary
from backend.spatial.part_factory import PartFactory, collect_feature_calls
from backend.spatial.quality_floor import build_quality_receipt, is_receipt_valid_for_plan


def plan_with_skill():
    return {
        'schema_version': '1.1', 'kind': 'presentation', 'title': 'Placa con fijaciones',
        'summary': 'Detalle procedural de montaje.', 'fidelity': 'conceptual',
        'steps': [
            {'id': 's1', 'title': 'Fijaciones', 'body': 'Tornillos de montaje.', 'narration': 'Cada tornillo fija la placa.', 'basis': 'assumed', 'focus': ['o10']},
            {'id': 's2', 'title': 'Montaje', 'body': 'Las fijaciones conectan la cubierta.', 'narration': 'El patrón distribuye el apriete.', 'basis': 'assumed', 'focus': ['o11']},
        ],
        'scene': {
            'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio',
            'objects': [{
                'id': 'o10', 'label': 'Fijaciones de la placa', 'group': 'Placa principal',
                'position': [0, 0, 0], 'rotation': [0, 0, 0], 'basis': 'assumed',
                'feature': {'name': 'fastener_field', 'params': {
                    'positions': [[-0.6, -0.4], [0.6, -0.4], [-0.6, 0.4], [0.6, 0.4]],
                }},
            }],
        },
    }


class PartFactoryIntegrationTests(unittest.TestCase):
    def test_vie_compiles_bounded_pattern_skill_into_selectable_parts(self):
        compiled = validate_plan(plan_with_skill())
        objects = compiled['scene']['objects']
        self.assertEqual([o['id'] for o in objects], ['o10', 'o11'])
        self.assertTrue(all(o['shape'] == 'procedural' for o in objects))
        self.assertEqual(len(objects[0]['instances']), 4)
        self.assertEqual(len(objects[1]['instances']), 4)

    def test_invalid_skill_parameters_are_rejected_before_scene_acceptance(self):
        plan = plan_with_skill()
        plan['scene']['objects'][0]['feature']['params']['arbitrary_code'] = 'raise Exception()'
        with self.assertRaises(ValueError):
            validate_plan(plan)

    def test_vie_lays_out_semantic_diagram_without_extra_inference(self):
        plan = plan_with_skill()
        plan['diagram'] = {'nodes': [
            {'id': 'd1', 'label': 'Tornillo', 'step_id': 's1', 'object_id': 'o10'},
            {'id': 'd2', 'label': 'Arandela', 'step_id': 's2', 'object_id': 'o11'},
        ], 'edges': [{'from': 'd1', 'to': 'd2', 'label': 'montaje'}]}
        diagram = validate_plan(plan)['diagram']
        self.assertEqual([node['object_id'] for node in diagram['nodes']], ['o10', 'o11'])
        self.assertEqual(diagram['edges'], plan['diagram']['edges'])
        self.assertNotEqual(diagram['nodes'][0]['bounds'], diagram['nodes'][1]['bounds'])

    def test_candidate_variant_is_read_only_and_requires_explicit_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'knowledge.json'
            factory = PartFactory(GeometricKnowledgeLibrary(path))
            calls = [{'skill_id': 'perforated_plate', 'params': {'width': 2.4, 'nx': 7, 'ny': 3}}]
            key, = factory.remember_candidates(calls, provenance={'generation_id': 'test'}, domain='product')
            original = path.read_bytes()
            reopened = PartFactory(GeometricKnowledgeLibrary(path))
            with self.assertRaises(ValueError):
                reopened.rebuild_recipe(key, {'width': 1.6})
            variant = reopened.rebuild_recipe(key, {'width': 1.6, 'nx': 4}, allow_candidate=True)
            self.assertEqual(variant['scene']['objects'][0]['size'][0], 1.6)
            self.assertEqual(variant['scene']['objects'][0]['geometry']['hole_pattern']['grid']['nx'], 4)
            self.assertEqual(path.read_bytes(), original)

    def test_validated_calls_persist_as_candidates_without_auto_approval(self):
        raw = plan_with_skill()
        calls = collect_feature_calls(raw)
        self.assertEqual(len(calls), 1)
        with tempfile.TemporaryDirectory() as td:
            store = GeometricKnowledgeLibrary(Path(td) / 'knowledge.json')
            factory = PartFactory(store)
            ids = factory.remember_candidates(calls, provenance={'generation_id': 'case-1'}, domain='electronic')
            self.assertEqual(len(ids), 1)
            saved = store.list_recipes()
            self.assertIn(ids[0], saved['candidates'])
            self.assertEqual(saved['candidates'][ids[0]]['state'], 'candidate')
            self.assertEqual(saved['approved'], {})
            self.assertEqual(store.search_approved(family='electronic'), [])

    def test_unused_library_features_do_not_claim_execution(self):
        plan = plan_with_skill()
        plan['scene']['geometry_library'] = {
            'unused_gear': {'feature': {'name': 'spur_gear', 'params': {}}},
            'used_gear': {'feature': {'name': 'spur_gear', 'params': {}}},
        }
        plan['scene']['objects'].append({'id': 'o30', 'geometry_id': 'used_gear'})
        calls = collect_feature_calls(plan)
        self.assertEqual([item['label'] for item in calls], ['used_gear', 'Fijaciones de la placa'])

    def test_receipt_binds_entire_plan_and_exact_component_ids(self):
        scene = validate_plan(plan_with_skill())
        receipt = build_quality_receipt(
            scene, generation_id='omni-case-01', scene_revision=1,
            object_domain='electronic', blueprint={
                'version': '1.0', 'functional_required': False,
                'requirements': [{'id': 'r1', 'name': 'Fijaciones', 'importance': 'required',
                                 'object_ids': ['o10', 'o11'], 'expected_operators': ['extrude'], 'min_parts': 2}],
            },
        )
        self.assertEqual(receipt['gates']['G1_anatomy_coverage']['state'], 'PASS')
        self.assertNotEqual(receipt['quality_state'], 'PASS')
        self.assertEqual(receipt['gates']['G6_graphical_quality']['state'], 'UNKNOWN')
        self.assertEqual(receipt['gates']['G10_performance']['state'], 'UNKNOWN')
        self.assertTrue(is_receipt_valid_for_plan(receipt, scene, scene_revision=1))
        edited = copy.deepcopy(scene)
        edited['steps'][0]['narration'] = 'Narración modificada.'
        self.assertFalse(is_receipt_valid_for_plan(receipt, edited, scene_revision=1))
        tampered = copy.deepcopy(receipt)
        tampered['quality_state'] = 'PASS'
        self.assertFalse(is_receipt_valid_for_plan(tampered, scene, scene_revision=1))

    def test_registry_selection_and_parameter_limits_are_executable(self):
        registry = GeometricSkillRegistry()
        selected = registry.select({'features': ['camber'], 'surface_classes': ['aerodynamic'], 'operators': ['blade']})
        self.assertTrue({'airfoil', 'aerodynamic_rotor_assembly'} & {skill['id'] for skill in selected['skills']})
        with self.assertRaises(ValueError):
            registry.execute('fastener_field', {'positions': [[0, 0]] * 65})


if __name__ == '__main__':
    unittest.main()
