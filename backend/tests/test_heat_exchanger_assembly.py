"""The V10 fin-and-header pattern works as a bounded reusable construction skill."""
import unittest

from backend.spatial.geometric_skill_registry import execute
from backend.spatial.part_factory import compile_feature


class HeatExchangerAssemblyTests(unittest.TestCase):
    def test_expands_headers_rails_ports_and_instanced_core(self):
        result = execute('finned_heat_exchanger_assembly',
                         {'length': 3.2, 'width': 1.1, 'thickness': .3, 'fin_count': 36},
                         {'start_id': 30, 'position': [2, 1, 3], 'rotation': [0, 90, 0]})
        parts = result['objects']
        self.assertEqual([obj['id'] for obj in parts], [f'o{i}' for i in range(30, 37)])
        self.assertEqual([obj['geometry']['op'] for obj in parts],
                         ['extrude', 'extrude', 'extrude', 'extrude', 'revolve', 'revolve', 'extrude'])
        fins = parts[-1]
        self.assertEqual(len(fins['instances']), 36)
        positions = [instance['position'][0] for instance in fins['instances']]
        self.assertTrue(all(b - a > fins['size'][0] for a, b in zip(positions, positions[1:])))
        self.assertLess(positions[-1] + fins['size'][0] / 2, 3.2 / 2)
        self.assertAlmostEqual(result['component_anchors']['local']['inlet'][2], -.242)
        self.assertNotEqual(result['component_anchors']['world']['inlet'], result['component_anchors']['local']['inlet'])
        self.assertFalse(result['provenance']['engineering_certified'])

    def test_rejects_unsafe_ranges_and_preserves_requested_id(self):
        for params in ({'length': .8, 'fin_count': 96}, {'fin_count': 7}, {'width': float('nan')},
                       {'housing_finish': 'unknown'}):
            with self.assertRaises(ValueError):
                execute('finned_heat_exchanger_assembly', params)
        with self.assertRaises(ValueError):
            execute('finned_heat_exchanger_assembly', {}, {'start_id': 20, 'reserved_ids': ['o26']})
        with self.assertRaises(ValueError):
            execute('finned_heat_exchanger_assembly', {}, {'start_id': 994})
        parts, record = compile_feature({'id': 'o10', 'label': 'Módulo térmico',
                                         'feature': {'name': 'finned_heat_exchanger_assembly', 'params': {}}})
        self.assertEqual([obj['id'] for obj in parts], [f'o{i}' for i in range(10, 17)])
        self.assertEqual(record['params']['fin_count'], 36)


if __name__ == '__main__':
    unittest.main()
