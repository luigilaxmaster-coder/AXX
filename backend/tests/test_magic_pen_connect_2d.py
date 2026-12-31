"""Regression: a Connect model eligible for 2D still requires strict output."""
import json
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from PIL import Image

from backend.magic_pen import MagicPenService
from backend.tests.test_presentation_plan import plan


class StrictConnectFixture:
    model_catalog = [{'id': 'fixture-connect', 'model': 'fixture-connect',
                      'input_modalities': ['text', 'image'], 'reasoning_efforts': []}]
    def __init__(self):
        self.requests = []

    def generate_spatial(self, request, *, cancel_event=None):
        schema = request['generation'].get('output_schema')
        if not isinstance(schema, dict) or schema.get('type') != 'object' or schema.get('additionalProperties') is not False:
            raise ValueError('A strict output schema is required.')
        self.requests.append(request)
        response = plan() if len(self.requests) == 1 else {
            'schema_version': '1.0', 'kind': 'patch', 'answer': 'Explicación actualizada.',
            'ops': [{'op': 'step.update', 'step_id': 's1', 'body': 'Texto revisado.'}]}
        return {'ok': True, 'message': {'content': json.dumps(response)},
                'usage': {}, 'route': {'provider_name': '@codex', 'model': 'fixture-connect'}}


class MagicPenConnect2DTests(unittest.TestCase):
    def test_2d_generation_and_edit_reach_connect_with_strict_schemas(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = StrictConnectFixture()
            service = MagicPenService(Path(directory), codex_provider=provider)
            self.addCleanup(service.close)
            document = service.acquire(Image.new('RGB', (100, 80), 'white'), {'id': 'owned-fixture'})
            document = service.save({'id': document['id'], 'expected_revision': 1,
                'selection': {'shape': 'rect', 'bounds': [0, 0, 90, 70]}, 'strokes': []})
            service.caps.verify('@codex', 'fixture-connect', 'scene_3d', False, '2D-only test', mode='json_2d')

            def run(base=None):
                body = {'id': document['id'], 'revision': document['revision'], 'request_id': uuid.uuid4().hex,
                        'question': 'Explica la selección en un diagrama.', 'provider': '@codex',
                        'model': 'fixture-connect', 'selection_mode': 'manual', 'format': 'presentation', 'effort': 'auto'}
                if base:
                    body['base_query_id'] = base
                result = service.start(body)
                deadline = time.monotonic() + 5
                while result['state'] == 'running' and time.monotonic() < deadline:
                    time.sleep(.02)
                    result = service.query({'id': document['id'], 'query_id': result['id']})
                self.assertEqual(result['state'], 'completed', result.get('error'))
                return result

            initial = run()
            edited = run(initial['id'])
            self.assertEqual(len(provider.requests), 2)
            self.assertEqual(edited['presentation']['steps'][0]['body'], 'Texto revisado.')
            self.assertNotIn('scene', edited['presentation'])
            self.assertEqual(service.caps.level('@codex', 'fixture-connect', 'scene_3d'), 'no_soportado')


if __name__ == '__main__':
    unittest.main()
