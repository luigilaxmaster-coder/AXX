import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from backend.spatial.geometry_intelligence import (
    GENERATOR_CATALOG, MATERIAL_LIBRARY, synthesize_detail_budget,
    gen_spur_gear, gen_bearing, gen_shaft_stepped, gen_coil_spring,
    gen_pcb_board, gen_heatsink_finned, gen_axial_fan_rotor,
    gen_perforated_plate, gen_ribbed_housing, gen_bezier_shell, gen_tapered_conduit, gen_hollow_conduit,
)

ROOT = Path(__file__).resolve().parents[2]


class GeometryIntelligenceTests(unittest.TestCase):
    def test_hollow_conduit_compiles_closed_wall_with_open_lumen(self):
        from collections import Counter
        from backend.spatial.part_factory import compile_feature
        target = {'id': 'o1', 'label': 'Conducto hueco', 'feature': {
            'name': 'hollow_conduit', 'params': {'path': [[0, 0, 0], [0, 1, 0], [1, 2, 0]],
                                                   'radius': .3, 'wall': .06}}}
        objects, record = compile_feature(target)
        geometry = objects[0]['geometry']
        self.assertEqual(record['skill_id'], 'hollow_conduit')
        self.assertEqual(len(geometry['vertices']), 96)
        edges = Counter(tuple(sorted((a, b))) for face in geometry['faces']
                        for a, b in zip(face, face[1:] + face[:1]))
        self.assertTrue(all(count == 2 for count in edges.values()))
        self.assertAlmostEqual(math.dist(geometry['vertices'][0], [0, 0, 0]), .3)
        self.assertAlmostEqual(math.dist(geometry['vertices'][16], [0, 0, 0]), .24)
        target['feature']['params']['wall'] = .3
        with self.assertRaises(ValueError):
            compile_feature(target)

    def test_hollow_conduit_long_curved_route_fits_scene_budget(self):
        from backend.spatial.part_factory import compile_feature
        path = [[2*math.sin(i*.2), i*.25, 2*math.cos(i*.2)] for i in range(12)]
        objects, _ = compile_feature({'id': 'o1', 'label': 'Conducto curvo', 'feature': {
            'name': 'hollow_conduit', 'params': {'path': path}}})
        self.assertLess(len(json.dumps(objects[0]['geometry'])), 30000)

    def test_hollow_conduit_taper_tracks_distance_and_preserves_wall(self):
        from backend.spatial.part_factory import compile_feature
        target = {'id': 'o1', 'label': 'Transición', 'feature': {
            'name': 'hollow_conduit', 'params': {'path': [[0, 0, 0], [0, 1, 0], [0, 4, 0]],
                                                   'radius': .4, 'taper': 2, 'wall': .1}}}
        geometry = compile_feature(target)[0][0]['geometry']
        for offset, center, outer in ((0, [0, 0, 0], .4), (32, [0, 1, 0], .5),
                                      (64, [0, 4, 0], .8)):
            self.assertAlmostEqual(math.dist(geometry['vertices'][offset], center), outer)
            self.assertAlmostEqual(math.dist(geometry['vertices'][offset+16], center), outer-.1)
        target['feature']['params'].update(taper=.2, wall=.1)
        with self.assertRaises(ValueError):
            compile_feature(target)

    def test_widening_conduit_bounds_include_larger_end(self):
        from backend.spatial.part_factory import compile_feature
        parts, _ = compile_feature({'id': 'o1', 'label': 'Conducto',
            'feature': {'name': 'tapered_conduit', 'params': {
                'path': [[0, 0, 0], [0, 2, 0]], 'r_start': .1, 'r_end': .6}}})
        self.assertEqual(parts[0]['size'], [1.2, 3.2, 1.2])
        self.assertEqual(parts[0]['geometry']['radius_end'], .6)

    def test_detail_synthesis_adapts_tolerance_and_never_subdivides_flat_surfaces(self):
        hero = synthesize_detail_budget(surface_class='aerodynamic', bounding_size=[1, 1, 1], importance='hero', hardware_profile='maximum')
        light = synthesize_detail_budget(surface_class='hard_surface', bounding_size=[1, 1, 1], importance='secondary', hardware_profile='light')
        self.assertLess(hero['chord_tolerance'], light['chord_tolerance'])
        self.assertFalse(hero['subdivide_flat_surfaces'])
        self.assertFalse(light['subdivide_flat_surfaces'])

    def test_ai_feature_contract_expands_natively_and_contextual_discovery_scopes_prompt(self):
        from backend.presentation_plan import validate_plan
        from backend.spatial.geometry_intelligence import contextual_geometry_contract, detect_oversimplified_parts
        mech_prompt = contextual_geometry_contract('Modela un turbofán aeronáutico en corte')
        self.assertIn('spur_gear', mech_prompt)
        self.assertIn('axial_fan_rotor', mech_prompt)
        self.assertNotIn('pcb_board', mech_prompt)
        org_prompt = contextual_geometry_contract('Modela un corazón anatómico')
        self.assertIn('bezier_shell', org_prompt)
        self.assertNotIn('spur_gear', org_prompt)
        plan = validate_plan({
            'schema_version': '1.1', 'kind': 'presentation', 'title': 'AI Feature Test', 'summary': 'Uses feature generator.', 'fidelity': 'conceptual',
            'steps': [
                {'id': 's1', 'title': 'Gear', 'body': 'Gear', 'narration': 'Gear', 'basis': 'assumed', 'focus': ['o1']},
                {'id': 's2', 'title': 'Box', 'body': 'Box', 'narration': 'Box', 'basis': 'assumed', 'focus': ['o2']},
            ],
            'scene': {'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio', 'objects': [
                {'id': 'o1', 'label': 'Engranaje principal', 'shape': 'procedural', 'position': [0, 0, 0], 'group': 'Transmisión',
                 'feature': {'name': 'spur_gear', 'params': {'radius': 0.5, 'teeth': 12, 'thickness': 0.15}}},
                {'id': 'o2', 'label': 'Tarjeta gráfica GPU', 'shape': 'box', 'size': [2, 0.5, 1], 'position': [2, 0, 0], 'color': '#222222'},
            ]},
        })
        self.assertEqual(plan['scene']['objects'][0]['geometry']['op'], 'extrude')
        self.assertEqual(len(plan['scene']['objects'][0]['geometry']['profile']), 48)
        simple = detect_oversimplified_parts(plan)
        self.assertEqual(len(simple), 1)
        self.assertEqual(simple[0]['object_id'], 'o2')

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_every_parametric_generator_compiles_to_valid_geometry(self):
        built = [
            gen_spur_gear('o1', 'Gear', 'Mech', [0, 0, 0]),
            gen_bearing('o2', 'Bearing', 'Mech', [0, 0, 0]),
            gen_shaft_stepped('o3', 'Shaft', 'Mech', [0, 0, 0]),
            gen_coil_spring('o4', 'Spring', 'Mech', [0, 0, 0]),
            gen_pcb_board('o5', 'PCB', 'Elec', [0, 0, 0]),
            gen_heatsink_finned('o6', 'Heatsink', 'Therm', [0, 0, 0]),
            gen_axial_fan_rotor('o7', 'Rotor', 'Aero', [0, 0, 0]),
            gen_perforated_plate('o8', 'Plate', 'Struct', [0, 0, 0]),
            gen_ribbed_housing('o9', 'Housing', 'Struct', [0, 0, 0]),
            gen_bezier_shell('o10', 'Shell', 'Org', [0, 0, 0]),
            gen_tapered_conduit('o11', 'Nozzle', 'Hydr', [0, 0, 0], path=[[0, 0, 0], [0, 1, 0], [0.8, 1.5, 0]]),
            gen_hollow_conduit('o12', 'Hollow conduit', 'Hydr', [0, 0, 0], path=[[0, 0, 0], [0, 1, 0], [0.8, 1.5, 0]]),
        ]
        self.assertEqual(len(built), len(GENERATOR_CATALOG))
        jobs = [{'name': b['object']['id'], 'recipe': b['object']['geometry'], 'size': b['object']['size']} for b in built]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'gen.json'
            p.write_text(json.dumps(jobs), encoding='utf-8')
            run = subprocess.run(['node', '--no-warnings', str(ROOT / 'scripts' / 'compile-recipes.mjs'), str(p)],
                                 capture_output=True, text=True, timeout=60, cwd=ROOT)
        self.assertEqual(run.returncode, 0, run.stderr[-400:])
        metrics = json.loads(run.stdout)
        for name, m in metrics.items():
            with self.subTest(name=name):
                self.assertNotIn('error', m)
                self.assertGreater(m['tri'], 0)
                self.assertTrue(m['hasUV'] and m['unitNormals'])
                self.assertEqual(m['degenerate'], 0)


if __name__ == '__main__':
    unittest.main()
