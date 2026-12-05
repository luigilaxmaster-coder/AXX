import copy
import unittest

from backend.presentation_plan import PlanError, validate_plan
from backend.spatial.construction_compiler import compile_construction
from backend.spatial.part_factory import collect_feature_calls


def request():
    return {'id': 'o10', 'label': 'Conjunto', 'position': [2, 0, 0], 'rotation': [0, 0, 90],
            'construction': {'kind': 'group', 'label': 'Bastidor', 'children': [
                {'kind': 'geometry', 'label': 'Perfil', 'size': [2, 1, .2], 'position': [1, 0, 0],
                 'geometry': {'op': 'extrude', 'profile': [[-1, -.5], [1, -.5], [1, .5], [-1, .5]], 'depth': .2}},
                {'kind': 'group', 'label': 'Soporte', 'position': [0, 1, 0], 'children': [
                    {'kind': 'skill', 'label': 'Rodamiento', 'name': 'bearing_assembly', 'params': {}}]}]}}


def plan(obj):
    return {'schema_version': '1.1', 'kind': 'presentation', 'title': 'Conjunto', 'summary': 'Ejemplo',
            'fidelity': 'conceptual', 'steps': [
                {'id': 's1', 'title': 'Una', 'body': 'Una', 'narration': 'Una', 'basis': 'assumed'},
                {'id': 's2', 'title': 'Dos', 'body': 'Dos', 'narration': 'Dos', 'basis': 'assumed'}],
            'scene': {'fidelity': 'conceptual', 'profile': 'balanced', 'objects': [obj]}}


class ConstructionCompilerTests(unittest.TestCase):
    def test_nested_geometry_and_skill_compile_through_normal_plan(self):
        original = request()
        before = copy.deepcopy(original)
        objects, executed = compile_construction(original)
        self.assertEqual(original, before)
        self.assertEqual([o['id'] for o in objects], [f'o{i}' for i in range(10, 16)])
        self.assertEqual(objects[0]['position'], [2, 1, 0])
        self.assertEqual(objects[1]['position'], [1, 0, 0])
        self.assertEqual(objects[1]['assembly_path'], ['Bastidor', 'Soporte', 'Rodamiento'])
        self.assertEqual(executed[0]['skill_id'], 'bearing_assembly')
        compiled = validate_plan(plan(original))
        self.assertEqual(len(compiled['scene']['objects']), 6)
        calls = collect_feature_calls(plan(original))
        self.assertEqual(calls[0]['skill_id'], 'bearing_assembly')
        self.assertEqual(calls[0]['source_object_id'], 'o10')
        self.assertEqual(calls[0]['generated_ids'], [f'o{i}' for i in range(11, 16)])

    def test_cycles_invalid_operators_and_colliding_ids_are_rejected(self):
        cyc = request()
        cyc['construction']['children'].append(cyc['construction'])
        with self.assertRaises(ValueError):
            compile_construction(cyc)
        bad = request()
        bad['construction']['children'][0]['geometry'] = {'op': 'eval', 'code': 'danger'}
        with self.assertRaises(ValueError):
            compile_construction(bad)
        collision = plan(request())
        collision['scene']['objects'].append({'id': 'o15', 'label': 'colisión', 'shape': 'box',
                                              'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#ffffff'})
        with self.assertRaises(PlanError):
            validate_plan(collision)


if __name__ == '__main__':
    unittest.main()
