"""Contract checks for the reusable parametric bearing construction skill."""
import math
import unittest

from backend.presentation_plan import PlanError, validate_plan
from backend.spatial.geometric_skill_registry import execute
from backend.spatial.part_factory import compile_feature


class BearingAssemblyTests(unittest.TestCase):
    def test_bearing_emits_races_rolling_elements_and_cage_in_one_frame(self):
        result = execute('bearing_assembly', {'outer_r': .6, 'inner_r': .3, 'width': .25, 'ball_count': 10},
                         {'start_id': 10, 'position': [2, 1, 3], 'rotation': [90, 0, 0]})
        parts = result['objects']
        self.assertEqual([part['id'] for part in parts], ['o10', 'o11', 'o12', 'o13', 'o14'])
        self.assertEqual(result['next_id'], 15)
        self.assertEqual([part['shape'] for part in parts], ['procedural', 'procedural', 'sphere', 'procedural', 'procedural'])
        self.assertEqual(len(parts[2]['instances']), 10)
        for instance in parts[2]['instances']:
            self.assertAlmostEqual(math.hypot(instance['position'][0], instance['position'][2]), .45)
        self.assertEqual(result['component_anchors']['world']['axis_top'], [2, 1, 3.125])
        self.assertFalse(result['provenance']['engineering_certified'])

    def test_reserved_range_and_dimensions_are_checked_before_expansion(self):
        with self.assertRaises(ValueError):
            execute('bearing_assembly', {}, {'start_id': 10, 'reserved_ids': ['o14']})
        with self.assertRaises(ValueError):
            execute('bearing_assembly', {}, {'start_id': 996})
        with self.assertRaises(ValueError):
            execute('bearing_assembly', {'outer_r': .4, 'inner_r': .39})
        with self.assertRaises(ValueError):
            execute('bearing_assembly', {'ball_count': 100})
        with self.assertRaises(ValueError):
            execute('bearing_assembly', {'outer_r': float('nan')})

    def test_normal_plan_rejects_collision_with_following_component(self):
        objects, record = compile_feature({'id': 'o10', 'label': 'Bearing',
                                           'feature': {'name': 'bearing_assembly', 'params': {}}})
        self.assertEqual([part['id'] for part in objects], ['o10', 'o11', 'o12', 'o13', 'o14'])
        self.assertEqual(record['skill_id'], 'bearing_assembly')
        plan = {'schema_version': '1.1', 'kind': 'presentation', 'title': 'Bearing', 'summary': 'Assembly',
                'fidelity': 'conceptual',
                'steps': [{'id': f's{i}', 'title': 'Assembly', 'body': 'Assembly.', 'narration': 'Assembly.',
                           'basis': 'assumed'} for i in (1, 2)],
                'scene': {'fidelity': 'conceptual', 'profile': 'balanced', 'objects': [
                    {'id': 'o10', 'label': 'Bearing', 'feature': {'name': 'bearing_assembly', 'params': {}}},
                    {'id': 'o14', 'label': 'Other', 'shape': 'box', 'size': [1, 1, 1], 'position': [2, 0, 0]},
                ]}}
        with self.assertRaises(PlanError):
            validate_plan(plan)


if __name__ == '__main__':
    unittest.main()
