from collections import Counter
import unittest

from backend.spatial.part_factory import PartFactory
from backend.spatial.quality_floor import canonical_scene_hash, evaluate_quality_floor
from backend.presentation_plan import validate_plan
from backend.tests.test_construction_compiler import plan


def graph(name, params):
    return {'id': 'o1', 'label': name, 'construction': {'kind': 'skill', 'name': name, 'params': params}}


class ChannelAndPanelSkillsTests(unittest.TestCase):
    def test_channel_has_oriented_wall_and_dimensions_that_survive_plan(self):
        params = dict(bore=1, start_width=.3, end_width=.7, height=.45, wall=.06)
        source = graph('curved_channel', params)
        scene = validate_plan(plan(source))['scene']
        recipe = scene['objects'][0]['geometry']
        self.assertEqual(recipe['fit'], 'none')
        self.assertEqual(PartFactory.retained_constructions([source], scene), [source])
        # The staged route prepends its subsystem to the existing path.
        scene['objects'][0]['assembly_path'].insert(0, 'Subsystem')
        self.assertEqual(PartFactory.retained_constructions([source], scene), [source])
        ends = recipe['vertices']
        self.assertAlmostEqual(ends[1][0] - ends[0][0], .3)
        self.assertAlmostEqual(abs(ends[-7][2] - ends[-8][2]), .7)
        edges = Counter((a, b) for i, j, k in recipe['faces'] for a, b in [(i, j), (j, k), (k, i)])
        self.assertTrue(all(count == edges[b, a] == 1 for (a, b), count in edges.items()))
        scene['objects'][0]['position'] = [1, 0, 0]
        self.assertEqual(PartFactory.retained_constructions([source], scene), [])
        with self.assertRaisesRegex(ValueError, 'consumes'):
            validate_plan(plan(graph('curved_channel', {**params, 'wall': .16})))

    def test_panel_emits_holes_at_explicit_coordinates(self):
        params = {'outline': [[-1, -.5], [1, -.5], [1, .5], [-1, .5]],
                  'holes': [[-.7, .1, .11], [.55, -.15, .08]], 'depth': .2}
        obj, = validate_plan(plan(graph('mounting_panel', params)))['scene']['objects']
        hole, _ = obj['geometry']['holes']
        self.assertAlmostEqual(max(x for x, _ in hole), -.59)
        self.assertAlmostEqual(min(y for _, y in hole), -.01)
        with self.assertRaisesRegex(ValueError, 'boundary'):
            validate_plan(plan(graph('mounting_panel', {**params, 'holes': [[.99, 0, .2]]})))

    def test_procedural_mesh_requires_revision_bound_fidelity_evidence(self):
        source = graph('curved_channel', dict(bore=1, start_width=.3, end_width=.7, height=.45, wall=.06))
        candidate = validate_plan(plan(source))
        evidence = dict(scene_sha256=canonical_scene_hash(candidate), evidence_sha256='a' * 64,
                        method='cad_inspection', verified=True)

        def gate(**evidence_options):
            return evaluate_quality_floor(candidate, **evidence_options)['gates']['G2_geometry_surfaces']['state']

        self.assertEqual(gate(), 'PARTIAL')
        self.assertEqual(gate(geometry_evidence=evidence), 'PASS')
        candidate['scene']['objects'][0]['position'][0] = 1
        self.assertEqual(gate(geometry_evidence=evidence), 'PARTIAL')
