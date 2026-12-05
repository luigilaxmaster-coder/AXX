"""An isolated test service may consult bounded, unapproved candidate recipes."""
import json
from pathlib import Path
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from PIL import Image

from backend.magic_pen import MagicPenService
from backend.tests.test_part_factory_integration import plan_with_skill


class ExperimentalRecipeTests(unittest.TestCase):
    def make_document(self, service):
        doc = service.acquire(Image.new('RGB', (100, 100), 'white'), {'id': 'fixture'})
        return service.save({'id': doc['id'], 'expected_revision': 1,
                             'selection': {'shape': 'rect', 'bounds': [0, 0, 100, 100]}, 'strokes': []})

    def make_candidate(self, service):
        return service.part_factory.remember_candidates(
            [{'skill_id': 'fastener_field', 'params': {'positions': [[0, 0], [1, 0]]}}],
            provenance={'test': 'isolated'}, domain='mechanical')[0]

    def body(self, doc, candidate):
        return {'id': doc['id'], 'revision': doc['revision'], 'request_id': uuid.uuid4().hex,
                'question': 'Construye una placa.', 'provider': 'fixture', 'model': 'fixture-model',
                'selection_mode': 'manual', 'format': 'presentation', 'effort': 'low',
                'experimental_recipe_ids': [candidate]}

    def test_default_service_rejects_experimental_selection(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            try:
                doc = self.make_document(service)
                candidate = self.make_candidate(service)
                with self.assertRaisesRegex(ValueError, 'servicio aislado'):
                    service.start(self.body(doc, candidate))
                self.assertEqual(service.knowledge.list_recipes('approved'), {})
            finally:
                service.close()

    def test_candidate_snapshot_flows_to_prompt_and_sealed_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root, allow_experimental_recipes=True)
            try:
                doc = self.make_document(service)
                candidate = self.make_candidate(service)
                before = service.knowledge.list_recipes('candidates')[candidate]
                selected = {'name': 'fixture', 'model': 'fixture-model', 'protocol': 'openai', 'spatial_3d': True}
                result = {'ok': True, 'message': {'content': json.dumps(plan_with_skill())},
                          'route': {'provider_name': 'fixture', 'model': 'fixture-model'}}
                with patch.object(service, '_provider', return_value=selected), \
                     patch.object(service, '_call', return_value=result) as call:
                    pending = service.start(self.body(doc, candidate))
                    deadline = time.monotonic() + 8
                    complete = pending
                    while complete['state'] == 'running' and time.monotonic() < deadline:
                        time.sleep(.02)
                        complete = service.query({'id': doc['id'], 'query_id': pending['id']})
                self.assertEqual(complete['state'], 'completed', complete.get('error'))
                system_prompt = call.call_args.args[2]['messages'][0]['content']
                self.assertIn('RECETAS CANDIDATAS PARA PRUEBA AISLADA', system_prompt)
                self.assertIn(candidate, system_prompt)
                self.assertIn('fastener_field', system_prompt)
                self.assertIn('positions', system_prompt)
                consulted = complete['quality_receipt']['experimental_recipes_consulted']
                self.assertEqual(consulted[0]['id'], candidate)
                self.assertEqual(consulted[0]['state'], 'candidate')
                self.assertEqual(consulted[0]['sha256'], before['sha256'])
                self.assertEqual(consulted[0]['parameters'], before['parameters'])
                self.assertTrue(service.verify_quality_receipt(
                    complete['quality_receipt'], complete['presentation'],
                    scene_revision=complete['quality_receipt']['scene_revision'],
                    scene_document_ref=complete.get('scene_document_ref')))
                self.assertNotEqual(complete['quality_receipt']['quality_state'], 'PASS')
                self.assertEqual(service.knowledge.list_recipes('approved'), {})
            finally:
                service.close()

    def test_unknown_duplicate_and_tampered_parameters_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root, allow_experimental_recipes=True)
            try:
                doc = self.make_document(service)
                candidate = self.make_candidate(service)
                body = self.body(doc, 'unknown')
                with self.assertRaisesRegex(ValueError, 'no está disponible'):
                    service.start(body)
                body = self.body(doc, candidate)
                body['experimental_recipe_ids'].append(candidate)
                with self.assertRaisesRegex(ValueError, 'únicos'):
                    service.start(body)
                path = Path(root) / 'magic-pen' / 'geometric-knowledge.json'
                data = json.loads(path.read_text(encoding='utf-8'))
                data['candidates'][candidate]['parameters']['arbitrary_code'] = 'not permitted'
                path.write_text(json.dumps(data), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Unknown parameters'):
                    service.start(self.body(doc, candidate))
                self.assertEqual(service.knowledge.list_recipes('approved'), {})
            finally:
                service.close()


if __name__ == '__main__':
    unittest.main()
