"""Negative & classification tests for the multi-stage geometric assembly audit."""
import unittest
from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.visual_intelligence import deterministic_defects, validate_presentation
from backend.spatial.assembly_generation import should_decompose


class MultiStageAssemblyAuditTests(unittest.TestCase):
    def test_structural_requests_select_staged_construction_across_domains(self):
        for question in ('Modelo 3D de un microscopio y explica cómo funciona',
                         'Riñón 3D con estructura interna',
                         '3D gearbox with exploded assembly',
                         'Excavadora 3D con sus componentes',
                         'Modelo profesional 3D detallado de una válvula cardíaca',
                         'High-fidelity complex 3D architectural pavilion'):
            with self.subTest(question=question):
                self.assertTrue(should_decompose(question))
        self.assertFalse(should_decompose('Una esfera roja en 3D'))
        self.assertFalse(should_decompose('Esfera roja profesional en 3D'))
        self.assertTrue(should_decompose('modelo 3D', {'componentes': ['p'] * 6}))
        self.assertFalse(should_decompose('modelo 3D', {'componentes': ['p'] * 5}))

    def test_obb_only_overlap_inside_extrude_hole_is_not_flagged_as_real_collision(self):
        # Square fan frame with a circular central cutout, and a motor hub sitting cleanly inside the hole.
        hole = [[-0.6, -0.6], [-0.6, 0.6], [0.6, 0.6], [0.6, -0.6]]
        scene = {'objects': [
            {'id': 'o1', 'label': 'Frame', 'shape': 'procedural', 'size': [2, 2, 0.3], 'position': [0, 0, 0], 'color': '#222222',
             'geometry': {'op': 'extrude', 'profile': [[-1, -1], [1, -1], [1, 1], [-1, 1]], 'holes': [hole], 'depth': 0.3}},
            {'id': 'o2', 'label': 'Hub', 'shape': 'cylinder', 'size': [0.5, 0.5, 0.28], 'position': [0, 0, 0], 'color': '#555555'},
        ]}
        res = analyze_assembly(scene)
        self.assertEqual(res['collisions'], [])
        self.assertEqual(res['overlap_summary'].get('obb_only_overlap'), 1)
        self.assertTrue(res['passed'])

    def test_real_solid_collision_is_caught(self):
        scene = {'objects': [
            {'id': 'o1', 'label': 'Block A', 'shape': 'box', 'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#888888', 'group': 'A'},
            {'id': 'o2', 'label': 'Block B', 'shape': 'box', 'size': [1, 1, 1], 'position': [0.3, 0, 0], 'color': '#888888', 'group': 'B'},
        ]}
        res = analyze_assembly(scene)
        self.assertEqual(len(res['collisions']), 1)
        self.assertEqual(res['collisions'][0]['classification'], 'real_collision')
        self.assertFalse(res['passed'])

    def test_disconnected_cable_and_floating_part_and_bad_scale_are_caught(self):
        scene = {'objects': [
            {'id': 'o1', 'label': 'Host', 'shape': 'box', 'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#888888'},
            {'id': 'o2', 'label': 'Target', 'shape': 'box', 'size': [1, 1, 1], 'position': [1.0, 0, 0], 'color': '#888888'},
            {'id': 'o3', 'label': 'Floating', 'shape': 'box', 'size': [0.5, 0.5, 0.5], 'position': [5, 5, 0], 'color': '#888888'},
            {'id': 'o4', 'label': 'BadScale', 'shape': 'box', 'size': [0.5, 0.5, 0.5], 'position': [0, 0.7, 0], 'scale': [1, 0, 1], 'color': '#888888'},
            {'id': 'o5', 'label': 'BrokenWire', 'shape': 'procedural', 'size': [1, 1, 1], 'position': [0, 0, 0], 'color': '#111111',
             'geometry': {'op': 'sweep', 'path': [[0, 2, 0], [1, 2, 0]], 'radius': 0.05, 'fit': 'none'}},
        ], 'connections': [
            {'id': 'c1', 'object_id': 'o5', 'radius': 0.05,
             'from': {'object_id': 'o1', 'anchor': [0, 0, 0]}, 'to': {'object_id': 'o2', 'anchor': [0, 0, 0]}}
        ]}
        res = analyze_assembly(scene)
        self.assertTrue(any(f['object_id'] == 'o3' for f in res['floating_parts']))
        self.assertIn('o4', res['out_of_bounds'])
        self.assertEqual(len(res['disconnected_connections']), 1)
        self.assertFalse(res['passed'])

    def test_instanced_parts_contact_uses_instance_positions_not_origin(self):
        scene = {'objects': [
            {'id': 'o1', 'label': 'Panel', 'shape': 'box', 'size': [4, 4, 0.2], 'position': [3, 0, 0], 'color': '#444444'},
            {'id': 'o2', 'label': 'Screws', 'shape': 'cylinder', 'size': [0.1, 0.1, 0.1], 'position': [0, 0, 0], 'color': '#cccccc',
             'instances': [{'position': [3.0, 1.5, 0.1], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}]},
        ]}
        res = analyze_assembly(scene)
        self.assertEqual(res['floating_parts'], [])
        self.assertTrue(res['passed'])


if __name__ == '__main__':
    unittest.main()
