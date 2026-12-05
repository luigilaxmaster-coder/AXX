import copy
import json
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from PIL import Image

from backend.spatial.construction_compiler import compile_construction
from backend.spatial.semantic_enrichment import enrich_bearing_raceways
from backend.tests.test_construction_compiler import request, plan
from backend.presentation_plan import validate_plan


class SemanticEnrichmentTests(unittest.TestCase):
    def test_runtime_seals_executed_enrichment_trace(self):
        from backend.magic_pen import MagicPenService
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            try:
                document = service.acquire(Image.new('RGB', (100, 100), 'white'), {'id': 'enrich-fixture'})
                document = service.save({'id': document['id'], 'expected_revision': 1,
                    'selection': {'shape': 'rect', 'bounds': [0, 0, 90, 90]}, 'strokes': []})
                obj = request()
                obj['enrichment'] = 'functional'
                response = {'ok': True, 'message': {'content': json.dumps(plan(obj))}, 'usage': {},
                            'route': {'provider_name': 'fixture', 'model': 'fixture'}}
                provider = {'name': 'fixture', 'model': 'fixture', 'protocol': 'openai', 'spatial_3d': True}
                with patch.object(service, '_provider', return_value=provider), patch.object(service, '_call', return_value=response):
                    pending = service.start({'id': document['id'], 'revision': document['revision'],
                        'request_id': uuid.uuid4().hex, 'question': 'Conjunto de referencia', 'provider': 'fixture',
                        'model': 'fixture', 'selection_mode': 'manual', 'format': 'presentation', 'effort': 'low'})
                    completed, deadline = pending, time.monotonic() + 8
                    while completed.get('state') == 'running' and time.monotonic() < deadline:
                        time.sleep(.02)
                        completed = service.query({'id': document['id'], 'query_id': pending['id']})
                self.assertEqual(completed['state'], 'completed', completed.get('error'))
                receipt = completed['quality_receipt']
                self.assertEqual(receipt['enrichment_operations'][0]['status'], 'applied')
                graph, = receipt['construction_recipes_created']
                self.assertEqual(graph['state'], 'candidate')
                self.assertNotEqual(receipt['quality_state'], 'PASS')
                self.assertTrue(service.verify_quality_receipt(receipt, completed['presentation'],
                    scene_revision=receipt['scene_revision'], scene_document_ref=completed.get('scene_document_ref')))
            finally:
                service.close()
            restarted = MagicPenService(root)
            try:
                recipe = {'recipe_id': graph['recipe_id'], 'candidate': True}
                original = restarted.preview_geometric_recipe(recipe)
                variant = restarted.preview_geometric_recipe({**recipe, 'overrides': [
                    {'path': ['construction', 'children', 0, 'geometry', 'depth'], 'value': .3}]})
                self.assertNotEqual(original['variant_sha256'], variant['variant_sha256'])
                self.assertEqual(original['scene']['objects'][1:], variant['scene']['objects'][1:])
                self.assertEqual(variant['scene']['objects'][0]['geometry']['depth'], .3)
                self.assertEqual(restarted.preview_geometric_recipe(recipe), original)
                with self.assertRaises(ValueError):
                    restarted.preview_geometric_recipe({**recipe, 'candidate': False})
            finally:
                restarted.close()

    def test_raceway_enrichment_is_local_idempotent_and_parametric(self):
        for params in ({'outer_r': .6, 'inner_r': .3, 'width': .25},
                       {'outer_r': .9, 'inner_r': .45, 'width': .32}):
            obj = request()
            obj['construction']['children'][1]['children'][0]['params'] = params
            original, runs = compile_construction(obj)
            saved = copy.deepcopy(original)
            enriched, trace = enrich_bearing_raceways(original, runs[0])
            self.assertEqual(trace['status'], 'applied')
            self.assertEqual(original, saved)
            self.assertEqual([o['id'] for o in enriched], [o['id'] for o in original])
            self.assertNotEqual(enriched[1]['geometry'], original[1]['geometry'])
            self.assertNotEqual(enriched[2]['geometry'], original[2]['geometry'])
            self.assertEqual(enriched[3:], original[3:])
            repeated, second = enrich_bearing_raceways(enriched, runs[0])
            self.assertEqual(repeated, enriched)
            self.assertEqual(second['status'], 'unchanged_existing_or_unsupported')
            obj['enrichment'] = 'functional'
            scene = validate_plan(plan(obj))
            self.assertEqual(scene['scene']['objects'][1]['geometry'], enriched[1]['geometry'])

    def test_unrelated_or_modified_geometry_is_not_changed(self):
        original, runs = compile_construction(request())
        unrelated, trace = enrich_bearing_raceways(original, {'skill_id': 'airfoil'})
        self.assertEqual(unrelated, original)
        self.assertEqual(trace['status'], 'not_applicable')
        modified = copy.deepcopy(original)
        modified[1]['geometry']['profile'][0][0] += .01
        preserved, trace = enrich_bearing_raceways(modified, runs[0])
        self.assertEqual(preserved, modified)
        self.assertEqual(trace['status'], 'unchanged_existing_or_unsupported')


if __name__ == '__main__':
    unittest.main()
