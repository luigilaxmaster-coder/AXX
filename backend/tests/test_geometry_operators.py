import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from backend.presentation_plan import PlanError
from backend.spatial.visual_intelligence import validate_geometry

ROOT = Path(__file__).resolve().parents[2]
SQ = [[-1, -1], [1, -1], [1, 1], [-1, 1]]
BOX = {'op': 'extrude', 'profile': SQ, 'depth': 2}

VALID = {
    'hole_grid': {'op': 'extrude', 'profile': SQ, 'depth': 1, 'hole_pattern': {'radius': .1, 'segments': 16, 'grid': {'nx': 3, 'ny': 3, 'dx': .5, 'dy': .5, 'origin': [-.5, -.5]}}},
    'fillet': {'op': 'extrude', 'profile': SQ, 'depth': 1, 'bevel': .2, 'bevel_thickness': .2, 'bevel_segments': 8, 'corner_radius': .25},
    'chamfer': {'op': 'extrude', 'profile': SQ, 'depth': 1, 'bevel': .2, 'bevel_thickness': .2, 'bevel_segments': 1},
    'bezier_5x5': {'op': 'bezier', 'control_points': [[[i, 0, j] for i in range(5)] for j in range(5)], 'thickness': .1},
    'capped_sweep': {'op': 'sweep', 'path': [[0, 0, 0], [0, 2, 0]], 'radius': .25, 'tolerance': .001},
    'shell_cup': {'op': 'shell', 'thickness': .2, 'open': 'z+', 'child': BOX},
    'linear_pattern': {'op': 'pattern', 'mode': 'linear', 'count': 5, 'step': [3, 0, 0], 'child': BOX},
    'radial_pattern': {'op': 'pattern', 'mode': 'radial', 'count': 6, 'axis': 'y', 'child': {'op': 'extrude', 'profile': [[1, -.2], [1.4, -.2], [1.4, .2], [1, .2]], 'depth': .4}},
    'section': {'op': 'section', 'axis': 'y', 'offset': 0, 'keep': 'below', 'child': {'op': 'revolve', 'profile': [[0, -1], [1, -1], [1, 1], [0, 1]], 'segments': 48}},
}
INVALID = {
    'unknown_op': {'op': 'fillet', 'child': BOX},
    'bezier_9': {'op': 'bezier', 'control_points': [[[i, 0, j] for i in range(9)] for j in range(9)]},
    'pattern_count': {'op': 'pattern', 'mode': 'linear', 'count': 500, 'step': [1, 0, 0], 'child': BOX},
    'pattern_zero_step': {'op': 'pattern', 'mode': 'linear', 'count': 3, 'step': [0, 0, 0], 'child': BOX},
    'pattern_mixed': {'op': 'pattern', 'mode': 'linear', 'count': 3, 'step': [1, 0, 0], 'axis': 'y', 'child': BOX},
    'shell_open': {'op': 'shell', 'thickness': .2, 'open': 'w+', 'child': BOX},
    'shell_thickness': {'op': 'shell', 'thickness': 0, 'child': BOX},
    'section_axis': {'op': 'section', 'axis': 'q', 'offset': 0, 'child': BOX},
    'hole_pattern_too_many': {'op': 'extrude', 'profile': SQ, 'depth': 1, 'hole_pattern': {'radius': .01, 'grid': {'nx': 16, 'ny': 16, 'dx': .1, 'dy': .1, 'origin': [0, 0]}}},
    'extra_field': {'op': 'extrude', 'profile': SQ, 'depth': 1, 'script': 'rm -rf'},
    'tolerance_bad': {'op': 'revolve', 'profile': [[0, -1], [1, -1], [1, 1]], 'tolerance': 50},
}


class GeometryOperatorContractTests(unittest.TestCase):
    def test_new_operators_validate_with_bounded_triangle_estimates(self):
        for name, recipe in VALID.items():
            with self.subTest(name=name):
                clean, triangles = validate_geometry(recipe)
                self.assertGreater(triangles, 0)
                self.assertLessEqual(triangles, 400000)
                self.assertEqual(clean['op'], recipe['op'])

    def test_invalid_operators_and_parameters_are_rejected(self):
        for name, recipe in INVALID.items():
            with self.subTest(name=name), self.assertRaises(PlanError):
                validate_geometry(recipe)

    @unittest.skipUnless(shutil.which('node'), 'Node.js is required for the compile bridge')
    def test_validated_recipes_compile_to_closed_manifolds(self):
        jobs = [{'name': n, 'recipe': validate_geometry(r)[0], 'size': [1, 1, 1]} for n, r in VALID.items()]
        for job in jobs:
            job['recipe']['fit'] = 'none'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'jobs.json'
            path.write_text(json.dumps(jobs), encoding='utf-8')
            run = subprocess.run(['node', '--no-warnings', str(ROOT / 'scripts' / 'compile-recipes.mjs'), str(path)], capture_output=True, text=True, timeout=120, cwd=ROOT)
        self.assertEqual(run.returncode, 0, run.stderr[-500:])
        metrics = json.loads(run.stdout)
        for name, m in metrics.items():
            with self.subTest(name=name):
                self.assertNotIn('error', m)
                self.assertGreater(m['tri'], 0)
                self.assertGreater(m['vol'], 0)
                self.assertTrue(m['hasUV'] and m['unitNormals'])
                if name not in ('section',):
                    # CSG section keeps T-junctions; every other operator must be watertight.
                    self.assertEqual((m['open'], m['nonManifold'], m['inconsistent'], m['degenerate']), (0, 0, 0, 0))


if __name__ == '__main__':
    unittest.main()
