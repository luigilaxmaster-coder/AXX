"""Magic Pen through Axx Connect: every format must send the strict schema the Codex transport requires."""
import json
import tempfile
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from backend.connect.provider import ProviderError
from backend.magic_pen import MagicPenService

PLAN = {'schema_version': '1.0', 'kind': 'presentation', 'title': 'Riego', 'summary': 'Tres piezas.', 'fidelity': 'conceptual',
        'steps': [{'id': 's1', 'title': 'Tanque', 'body': 'Guarda agua.', 'narration': 'Guarda agua.', 'basis': 'observed'},
                  {'id': 's2', 'title': 'Bomba', 'body': 'Impulsa el agua.', 'narration': 'Impulsa el agua.', 'basis': 'observed'}],
        'diagram': {'nodes': [{'id': 'd1', 'label': 'Tanque', 'step_id': 's1', 'bounds': [.05, .3, .25, .2]},
                              {'id': 'd2', 'label': 'Bomba', 'step_id': 's2', 'bounds': [.6, .3, .25, .2]}],
                    'edges': [{'from': 'd1', 'to': 'd2', 'label': 'agua'}]}}


class Codex:
    """Same admission rule as CodexProvider.generate_spatial: no strict object schema, no call."""
    model_catalog = [{'model': 'm', 'input_modalities': ['text', 'image'], 'reasoning_efforts': ['low', 'xhigh']}]

    def __init__(self):
        self.requests = []

    def generate_spatial(self, request, *, cancel_event=None):
        self.requests.append(request)
        schema = request['generation'].get('output_schema')
        if not isinstance(schema, dict) or schema.get('additionalProperties') is not False:
            raise ProviderError('INVALID_INPUT', 'A strict output schema is required.')
        answer = {'answer': 'Veo 4827.'} if 'answer' in schema['properties'] else PLAN
        return {'ok': True, 'message': {'content': json.dumps(answer)}, 'route': {'model': 'm', 'provider_name': '@codex'}}


class CodexFormatTests(unittest.TestCase):
    def ask(self, **extra):
        with tempfile.TemporaryDirectory() as root:
            codex = Codex()
            service = MagicPenService(root, SimpleNamespace(config={'providers': []}), codex_provider=codex)
            try:
                doc = service.acquire(Image.new('RGB', (100, 100), 'white'), {'id': 'fixture'})
                doc = service.save({'id': doc['id'], 'expected_revision': 1, 'strokes': [],
                                    'selection': {'shape': 'rect', 'bounds': [0, 0, 90, 90]}})
                q = service.start({'id': doc['id'], 'revision': doc['revision'], 'request_id': uuid.uuid4().hex, 'question': '¿Qué es?',
                                   'provider': '@codex', 'model': 'm', 'selection_mode': 'manual', **extra})
                end = time.monotonic() + 8
                while q['state'] == 'running' and time.monotonic() < end:
                    time.sleep(.02)
                    q = service.query({'id': doc['id'], 'query_id': q['id']})
                return q, codex.requests
            finally:
                service.close()

    def test_diagram_with_a_model_that_only_passed_2d(self):
        # The owner's saved model: its real aptitude test said diagrams yes, 3D no.
        with patch('backend.magic_pen.MagicPenService._row', lambda self, name, model, protocol, _3d, efforts, **x: {
                'name': name, 'model': model, 'protocol': protocol, 'spatial_3d': False, 'aptitude': {}, 'efforts': efforts, **x}):
            q, sent = self.ask(format='presentation', effort='xhigh')
        self.assertEqual(q['state'], 'completed', q.get('error'))
        self.assertEqual([n['label'] for n in q['presentation']['diagram']['nodes']], ['Tanque', 'Bomba'])
        self.assertEqual(sent[0]['deadline_ms'], 240000)

    def test_plain_question(self):
        q, _ = self.ask()
        self.assertEqual((q['state'], q['response']), ('completed', 'Veo 4827.'), q.get('error'))


if __name__ == '__main__':
    unittest.main()
