"""Magic Pen VIE runtime integration with a mocked, non-billable model transport.

This proves the local contract-to-geometry path. It is deliberately not evidence
of a real provider inference, render quality, or human visual acceptance.
"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from backend.magic_pen import MagicPenService
from backend.spend_budget import set_budget_mode


def generated_plan():
    return {
        'schema_version': '1.1', 'kind': 'presentation',
        'title': 'Placa con fijaciones', 'summary': 'Ensamblaje procedural de referencia.',
        'fidelity': 'conceptual',
        'steps': [
            {'id': 's1', 'title': 'Fijaciones', 'body': 'Patrón de montaje.',
             'narration': 'Las fijaciones distribuyen el apriete.', 'basis': 'assumed', 'focus': ['o10']},
            {'id': 's2', 'title': 'Montaje', 'body': 'Unión de placa y soporte.',
             'narration': 'La placa se conecta al soporte.', 'basis': 'assumed', 'focus': ['o11']},
        ],
        'scene': {
            'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio',
            'objects': [{
                'id': 'o10', 'label': 'Fijaciones de montaje', 'group': 'Placa principal',
                'position': [0, 0, 0], 'rotation': [0, 0, 0], 'basis': 'assumed',
                'feature': {'name': 'fastener_field', 'params': {
                    'positions': [[-0.6, -0.4], [0.6, -0.4], [-0.6, 0.4], [0.6, 0.4]],
                }},
            }],
        },
    }


class MagicPenOmniRuntimeTests(unittest.TestCase):
    def test_skill_edit_through_service_persists_scene_and_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            self.addCleanup(service.close)
            document = service.acquire(Image.new('RGB', (100, 100), 'white'), {'id': 'edit-fixture'})
            document = service.save({'id': document['id'], 'expected_revision': 1,
                                     'selection': {'shape': 'rect', 'bounds': [0, 0, 90, 90]}, 'strokes': []})
            provider = {'name': 'fixture', 'model': 'fixture', 'protocol': 'openai', 'spatial_3d': True}
            patch_data = {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Pieza actualizada.', 'ops': [
                {'op': 'object.update', 'object_id': 'o10', 'feature': {'name': 'hollow_conduit',
                 'params': {'path': [[0, 0, 0], [0, 2, 0]], 'radius': .4, 'wall': .1}}}]}
            responses = iter([generated_plan(), patch_data,
                              {'schema_version': '1.0', 'kind': 'patch', 'answer': 'Conservado.', 'ops': []}])
            prompts = []
            def call(*args):
                prompts.append(args[2]['messages'][1]['content'][0]['text'])
                return {'ok': True, 'message': {'content': json.dumps(next(responses))}, 'usage': {},
                        'route': {'provider_name': 'fixture', 'model': 'fixture'}}
            def run(question, base_query_id=None):
                request = {'id': document['id'], 'revision': document['revision'], 'request_id': uuid.uuid4().hex,
                           'question': question, 'provider': 'fixture', 'model': 'fixture',
                           'selection_mode': 'manual', 'format': 'presentation', 'effort': 'low'}
                if base_query_id:
                    request['base_query_id'] = base_query_id
                result = service.start(request)
                deadline = time.monotonic() + 8
                while result.get('state') == 'running' and time.monotonic() < deadline:
                    time.sleep(.02)
                    result = service.query({'id': document['id'], 'query_id': result['id']})
                self.assertEqual(result.get('state'), 'completed', result.get('error'))
                return result
            with patch.object(service, '_provider', return_value=provider), \
                 patch.object(service, '_call', side_effect=call):
                first = run('Construye una placa con fijaciones.')
                edited = run('Sustituye esa pieza por un conducto hueco.', first['id'])
                continued = run('Conserva la pieza y explica su forma.', edited['id'])
            self.assertEqual(edited['presentation']['scene']['objects'][0]['geometry']['op'], 'mesh')
            self.assertIn('hollow_conduit', edited['quality_receipt']['skills_used'])
            scene = service.scenes_v2.get_document(edited['scene_document_ref']['document_id'])
            self.assertEqual(scene['objects'][0]['properties']['geometry']['op'], 'mesh')
            self.assertEqual(scene['metadata']['editable_features'][0]['skill_id'], 'hollow_conduit')
            self.assertIn('RECETAS PARAMÉTRICAS VIGENTES', prompts[-1])
            self.assertIn('hollow_conduit', prompts[-1])
            continued_scene = service.scenes_v2.get_document(continued['scene_document_ref']['document_id'])
            self.assertEqual(continued_scene['metadata']['editable_features'][0]['skill_id'], 'hollow_conduit')

    def test_material_library_is_available_to_model_and_compiled_geometry(self):
        from backend.spatial.geometry_intelligence import contextual_geometry_contract
        from backend.spatial.visual_intelligence import validate_presentation

        for material in ('chrome_polished', 'bronze_cast', 'concrete_cast', 'translucent_polymer'):
            with self.subTest(material=material):
                self.assertIn(material, contextual_geometry_contract('Modelo 3D detallado'))
                plan = generated_plan()
                plan['scene']['objects'][0] = {
                    'id': 'o10', 'label': 'Pieza', 'position': [0, 0, 0],
                    'feature': {'name': 'spur_gear', 'params': {'radius': .6, 'material_key': material}},
                }
                plan['steps'][1]['focus'] = ['o10']
                result = validate_presentation(plan)
                part = result['scene']['objects'][0]
                self.assertIn('pbr', part)
                if material == 'translucent_polymer':
                    self.assertGreater(part['pbr']['transmission'], 0)

    def test_short_functional_3d_request_reaches_staged_runtime(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            self.addCleanup(service.close)
            document = service.acquire(Image.new('RGB', (100, 100), 'white'), {'id': 'stage-fixture'})
            document = service.save({'id': document['id'], 'expected_revision': 1,
                                     'selection': {'shape': 'rect', 'bounds': [0, 0, 90, 90]}, 'strokes': []})
            provider = {'name': 'fixture', 'model': 'fixture', 'protocol': 'openai', 'spatial_3d': True}
            result = {'ok': True, 'message': {'content': json.dumps(generated_plan())}, 'usage': {},
                      'route': {'provider_name': 'fixture', 'model': 'fixture'}}
            with patch.object(service, '_provider', return_value=provider), \
                 patch.object(service, '_identify', return_value=(None, None)), \
                 patch.object(service, '_generate_assembly', return_value=result) as staged:
                pending = service.start({'id': document['id'], 'revision': document['revision'],
                    'request_id': uuid.uuid4().hex,
                    'question': 'Modelo 3D profesional y detallado de una bomba, con ensamblaje funcional',
                    'provider': 'fixture', 'model': 'fixture', 'selection_mode': 'manual',
                    'format': 'presentation', 'effort': 'low'})
                deadline = time.monotonic() + 8
                completed = pending
                while completed.get('state') == 'running' and time.monotonic() < deadline:
                    time.sleep(.02)
                    completed = service.query({'id': document['id'], 'query_id': pending['id']})
                self.assertEqual(completed.get('state'), 'completed', completed.get('error'))
                staged.assert_called_once()

    def test_omni_selects_one_healthy_route_without_changing_manual_selection(self):
        cloud = {'name': 'AXX Ultra Geometry', 'model': 'vision-cloud', 'kind': 'ollama_cloud',
                 'protocol': 'openai', 'capabilities': ['text', 'vision'], 'enabled': True,
                 'billing_allowed': True}
        set_budget_mode(cloud, 'pay_as_you_go', authorize_uncapped=True)  # owner grant; ungranted stays capped
        codex = SimpleNamespace(model_catalog=[{'model': 'included-model', 'input_modalities': ['image']}],
                                verified_model='included-model', verified_at=time.time(), auth_failed=False)
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root, SimpleNamespace(config={'providers': [cloud]}), codex_provider=codex)
            request = {'format': 'presentation', 'selection_mode': 'manual', 'provider': '@omni',
                       'model': 'auto', 'effort': 'auto'}
            try:
                self.assertEqual(service._provider(request)['name'], '@codex')
                service._omni_circuits[('@codex', 'included-model')] = time.monotonic() + 120
                self.assertEqual(service._provider(request)['name'], cloud['name'])
                self.assertEqual(service._provider({**request, 'provider': '@codex', 'model': 'included-model'})['name'], '@codex')
                self.assertEqual(service._provider({**request, 'input_mode': 'text'})['name'], cloud['name'])
            finally:
                service.close()

    def test_vie_runtime_compiles_skills_and_persists_unapproved_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            service = MagicPenService(root)
            document = service.acquire(Image.new('RGB', (240, 160), 'white'), {'id': 'omni-fixture'})
            document = service.save({
                'id': document['id'], 'expected_revision': 1,
                'selection': {'shape': 'rect', 'bounds': [10, 10, 220, 150]}, 'strokes': [],
            })
            provider = {'name': 'fixture', 'model': 'fixture-model', 'protocol': 'openai', 'spatial_3d': True}
            result = {'ok': True, 'message': {'content': json.dumps(generated_plan())},
                      'usage': {'input_tokens': 100, 'output_tokens': 250},
                      'route': {'provider_name': 'fixture', 'model': 'fixture-model'}}
            try:
                with patch.object(service, '_provider', return_value=provider), \
                     patch.object(service, '_call', return_value=result):
                    pending = service.start({
                        'id': document['id'], 'revision': document['revision'],
                        'request_id': uuid.uuid4().hex, 'question': 'Construye una placa con fijaciones.',
                        'provider': 'fixture', 'model': 'fixture-model', 'selection_mode': 'manual',
                        'format': 'presentation', 'effort': 'low',
                    })
                    deadline = time.monotonic() + 8
                    completed = pending
                    while completed.get('state') == 'running' and time.monotonic() < deadline:
                        time.sleep(0.02)
                        completed = service.query({'id': document['id'], 'query_id': pending['id']})

                self.assertNotEqual(completed.get('state'), 'running', 'fixture runtime should complete promptly')
                self.assertEqual(completed.get('state'), 'completed', completed.get('error'))
                plan = completed['presentation']
                pieces = plan['scene']['objects']
                self.assertEqual([piece['id'] for piece in pieces], ['o10', 'o11'])
                self.assertTrue(all(piece['shape'] == 'procedural' for piece in pieces))
                self.assertTrue(completed['quality_receipt']['recipes_used'])
                self.assertNotEqual(completed['quality_receipt']['quality_state'], 'PASS')
                self.assertEqual(completed['quality_receipt']['gates']['G6_graphical_quality']['state'], 'UNKNOWN')
                self.assertEqual(completed['quality_receipt']['gates']['G10_performance']['state'], 'UNKNOWN')
                self.assertTrue(service.verify_quality_receipt(
                    completed['quality_receipt'], plan,
                    scene_revision=completed['quality_receipt']['scene_revision'],
                    scene_document_ref=completed.get('scene_document_ref'),
                ))
                library = service.knowledge.list_recipes()
                self.assertEqual(len(library['approved']), 0)
                self.assertEqual(len(library['candidates']), 1)
            finally:
                service.close()


if __name__ == '__main__':
    unittest.main()
