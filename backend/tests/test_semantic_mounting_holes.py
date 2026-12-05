"""Bounded declarative hole enrichment; not mechanical certification."""
import copy
import math
import unittest

from backend.spatial.semantic_enrichment import enrich_mounting_holes, enrich_bearing_raceways
from backend.spatial.construction_compiler import compile_construction
from backend.tests.test_construction_compiler import request


def panel(profile, rotation=None):
    return {'id': 'o22', 'label': 'Panel', 'shape': 'procedural', 'size': [4, 3, .2],
            'position': [1, 2, 3], 'rotation': rotation or [0, 0, 0], 'color': '#999999',
            'material': 'metal_brushed', 'geometry': {'op': 'extrude', 'profile': profile, 'depth': .2}}


def req(holes):
    return {'feature': 'mounting_holes', 'object_id': 'o22', 'holes': holes}


class SemanticMountingHoleTests(unittest.TestCase):
    def test_holes_change_only_geometry_and_work_on_variants_and_rotations(self):
        scenarios = [
            (panel([[-2, -1], [2, -1], [2, 1], [-2, 1]], [90, 0, 30]),
             req([{'center': [-1, 0], 'radius': .1}, {'center': [1, 0], 'radius': .1}])),
            (panel([[-2, -1], [2, -1], [1.5, 2], [-1.5, 2]][::-1]),
             req([{'center': [0, .2], 'radius': .2}]))]
        for obj, requirement in scenarios:
            with self.subTest(obj=obj):
                original = [obj, {'id': 'o23', 'label': 'untouched'}]
                before = copy.deepcopy(original)
                enriched, trace = enrich_mounting_holes(original, requirement)
                self.assertEqual(original, before)
                self.assertEqual(trace['status'], 'applied')
                self.assertEqual(enriched[1], original[1])
                self.assertEqual({k: v for k, v in enriched[0].items() if k != 'geometry'},
                                 {k: v for k, v in original[0].items() if k != 'geometry'})
                self.assertEqual(len(enriched[0]['geometry']['holes']), len(requirement['holes']))
                self.assertNotEqual(trace['before_geometry_sha256'], trace['after_geometry_sha256'])
                repeated, second = enrich_mounting_holes(enriched, requirement)
                self.assertEqual(second['status'], 'unchanged_existing')
                self.assertEqual(repeated, enriched)

    def test_rejects_unsafe_and_unapplicable_requirements_without_mutating(self):
        obj = panel([[-1, -1], [1, -1], [1, 1], [-1, 1]])
        tests = [
            req([{'center': [.95, 0], 'radius': .2}]),
            req([{'center': [0, 0], 'radius': .2}, {'center': [.1, 0], 'radius': .2}]),
            req([{'center': [float('nan'), 0], 'radius': .2}]),
            req([{'center': [0, 0], 'radius': .2}] * 13),
        ]
        for requirement in tests:
            with self.subTest(requirement=requirement):
                output, trace = enrich_mounting_holes([obj], requirement)
                self.assertEqual(trace['status'], 'reverted')
                self.assertEqual(output, [obj])
        concave = panel([[-1, -1], [1, -1], [0, 0], [1, 1], [-1, 1]])
        output, trace = enrich_mounting_holes([concave], req([{'center': [-.5, 0], 'radius': .1}]))
        self.assertEqual(trace['status'], 'unchanged_existing_or_unsupported')
        self.assertEqual(output, [concave])
        output, trace = enrich_mounting_holes([obj], {'feature': 'cooling_fins'})
        self.assertEqual(trace['status'], 'not_applicable')
        self.assertEqual(output, [obj])

    def test_bearing_recess_has_smooth_end_transitions(self):
        objects, runs = compile_construction(request())
        enriched, trace = enrich_bearing_raceways(objects, runs[0])
        self.assertEqual(trace['status'], 'applied')
        # Interior recess has 17 samples and joins the straight vertical edge;
        # the first interval's radial displacement is much smaller than the middle's.
        profile = enriched[2]['geometry']['profile']
        samples = profile[2:19]
        self.assertEqual(len(samples), 17)
        end_delta = abs(samples[1][0] - samples[0][0])
        mid_delta = abs(samples[4][0] - samples[3][0])
        self.assertLess(end_delta, mid_delta * .4)
        self.assertTrue(all(math.isfinite(x) for p in profile for x in p))


if __name__ == '__main__':
    unittest.main()
