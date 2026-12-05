"""V9-derived parametric rotor is available through the ordinary skill registry."""
import unittest

from backend.spatial.geometric_skill_registry import execute
from backend.spatial.part_factory import compile_feature


class AerodynamicRotorAssemblyTests(unittest.TestCase):
    def test_rebuilds_rotor_with_independent_selectable_subcomponents(self):
        result = execute('aerodynamic_rotor_assembly', {'size': 1.2, 'depth': .25, 'blade_count': 7},
                         {'start_id': 20, 'position': [2, 1, 3], 'rotation': [0, 90, 0]})
        parts = result['objects']
        self.assertEqual([item['id'] for item in parts], [f'o{i}' for i in range(20, 29)])
        blades = parts[-1]
        self.assertEqual(blades['geometry']['op'], 'blade')
        self.assertEqual(len(blades['instances']), 7)
        self.assertAlmostEqual(blades['instances'][1]['rotation'][1], 360 / 7, places=2)
        self.assertEqual(result['component_anchors']['local']['axis_front'], [0, 0, .125])
        axis_front = result['component_anchors']['world']['axis_front']
        for actual, expected in zip(axis_front, [2.125, 1, 3]):
            self.assertAlmostEqual(actual, expected)
        self.assertFalse(result['provenance']['engineering_certified'])

    def test_bounds_and_id_reservations_are_validated(self):
        for params in ({'size': 1, 'depth': .8}, {'blade_count': 2}, {'size': float('nan')}):
            with self.assertRaises(ValueError):
                execute('aerodynamic_rotor_assembly', params)
        with self.assertRaises(ValueError):
            execute('aerodynamic_rotor_assembly', {}, {'start_id': 20, 'reserved_ids': ['o28']})
        with self.assertRaises(ValueError):
            execute('aerodynamic_rotor_assembly', {}, {'start_id': 992})

    def test_feature_compiler_preserves_requested_id_and_registry_version(self):
        parts, record = compile_feature({'id': 'o10', 'label': 'Rotating module',
                                         'feature': {'name': 'aerodynamic_rotor_assembly', 'params': {}}})
        self.assertEqual([item['id'] for item in parts], [f'o{i}' for i in range(10, 19)])
        self.assertEqual(record['skill_id'], 'aerodynamic_rotor_assembly')
        self.assertEqual(record['params']['blade_count'], 9)


if __name__ == '__main__':
    unittest.main()
