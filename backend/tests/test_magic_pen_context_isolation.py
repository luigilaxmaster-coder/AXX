import tempfile
import unittest
import uuid
from pathlib import Path
from PIL import Image
from backend.magic_pen import MagicPenService
from backend.prompts import compose, SPATIAL_ROLES, CORE

# Vocabulary of the desktop-action planner that must never reach a geometry turn.
FORBIDDEN = ('Eres Axx', 'Buscar, abrir', 'ActionExecutor', 'computer_use', 'COMPUTER_USE', 'AXX_PROMPT axx-contracts-1 mode=planning',
             'mode=computer_use', 'mode=conversation')


class MagicPenContextIsolationTests(unittest.TestCase):
    def test_every_geometric_role_is_isolated_from_the_desktop_assistant_core(self):
        for role in SPATIAL_ROLES:
            with self.subTest(role=role):
                text = compose('spatial', role=role, contract='CONTRATO-X')['text']
                self.assertIn('MAGIC PEN', text); self.assertIn('CONTRATO-X', text)
                self.assertNotIn(CORE[:60], text)
                for word in FORBIDDEN[:2]: self.assertNotIn(word, text)
                self.assertIn('Prohibido solicitar', text)
        with self.assertRaises(ValueError): compose('spatial', role='computer_use')

    def test_non_spatial_modes_are_unchanged(self):
        self.assertIn(CORE[:60], compose('conversation')['text'])
        self.assertIn(CORE[:60], compose('planning')['text'])

    def test_requests_for_every_protocol_carry_only_the_geometric_context(self):
        for protocol, name in (('openai', 'openai-like'), ('anthropic', 'claude-like'), ('ollama', 'ollama-like')):
            with self.subTest(protocol=protocol), tempfile.TemporaryDirectory() as temp:
                class Adapter:
                    config = {'providers': [{'name': name, 'model': 'm', 'protocol': protocol, 'enabled': True,
                                             'free_confirmed': True, 'capabilities': ['vision']}]}
                    request = None
                    def route(self, request):
                        self.request = request
                        return {'ok': True, 'message': {'content': 'fixture'}}
                adapter = Adapter()
                service = MagicPenService(Path(temp), adapter)
                try:
                    doc = service.acquire(Image.new('RGB', (200, 100), 'white'), {'id': 't', 'x': 0, 'y': 0})
                    service.save({'id': doc['id'], 'expected_revision': 1, 'selection': {'shape': 'rect', 'bounds': [10, 10, 50, 50]}, 'strokes': []})
                    service.analyze({'id': doc['id'], 'revision': 2, 'question': 'Crea un modelo 3D detallado de esto', 'format': 'presentation',
                                     'provider': name, 'model': 'm', 'request_id': uuid.uuid4().hex})
                finally:
                    service.close()
                system = [m['content'] for m in adapter.request['messages'] if m['role'] == 'system']
                self.assertTrue(system)
                for content in system:
                    self.assertIn('MAGIC PEN', content)
                    for word in FORBIDDEN: self.assertNotIn(word, content)
                self.assertNotIn('tools', adapter.request['generation'])


if __name__ == '__main__':
    unittest.main()
