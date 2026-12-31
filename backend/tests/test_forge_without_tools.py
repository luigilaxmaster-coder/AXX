"""FORGE without the tools permission must do the task it was given, not the built-in materials calculator.

Observed on the installed 0.38.2: a Space asked for notas.md got materials_app.py, failed and paid for the expensive model.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend.agents.mission_engine import AutonomousMissionEngine as Engine


def forge(goal, content, finish='stop'):
    calls = []

    def route(**kw):
        calls.append(kw)
        return {'ok': True, 'content': content, 'model': kw['primary_model'], 'finish_reason': finish}

    fake = SimpleNamespace(_route_inference=route, nexus_skills=None)
    fake._run_forge_files = lambda *a: Engine._run_forge_files(fake, *a)
    folder = tempfile.TemporaryDirectory()
    ws = Path(folder.name)
    result = Engine._run_forge_node(fake, 'm', 't', goal, ws, ws / 'artifacts', [], {})
    found = {p.relative_to(ws).as_posix(): p.read_text(encoding='utf-8') for p in ws.rglob('*') if p.is_file()}
    folder.cleanup()
    return result, found, calls


class ForgeWithoutToolsTests(unittest.TestCase):
    def test_writes_the_requested_files_with_one_call(self):
        result, found, calls = forge('Crea notas.md y web/index.html', '=== notas.md ===\nMercurio\nVenus\n=== web/index.html ===\n```html\n<p>Hola</p>\n```\n')
        self.assertTrue(result['ok'], result)
        self.assertEqual(found, {'artifacts/app/notas.md': 'Mercurio\nVenus\n', 'artifacts/app/web/index.html': '<p>Hola</p>\n'})
        self.assertFalse(result['artifact']['executed'])
        self.assertEqual(len(calls), 1)

    def test_nothing_is_written_for_unsafe_missing_or_cut_off_files(self):
        for content, finish in (('=== ../fuera.md ===\nx', 'stop'), ('=== a.md ===\nx\n=== b.exe ===\nx', 'stop'),
                                ('Listo, ya está hecho.', 'stop'), ('=== a.md ===\nx', 'length')):
            with self.subTest(content=content, finish=finish):
                result, found, _ = forge('Crea a.md', content, finish)
                self.assertFalse(result['ok'])
                self.assertEqual(found, {})


if __name__ == '__main__':
    unittest.main()
