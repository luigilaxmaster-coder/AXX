"""Native commands that build webview windows must be async.

A synchronous Tauri command runs on the main thread; building a webview there deadlocks the
Windows event loop and every later IPC call from the UI stays pending (observed on the installed
0.37.1 build while an Act mission kept the ambient perimeter active).
"""
import json
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / 'src-tauri' / 'src'
BUILDS_WINDOW = re.compile(r'WebviewWindowBuilder::new|\bsurface\(')
OPENS_PAGE = re.compile(r'(?:WebviewWindowBuilder::new|\bsurface)\(\s*&?app\s*,\s*&?("[^"]+"|\w+)\s*,\s*(?:WebviewUrl::App\()?"([\w-]+\.html)')


def commands(text):
    parts = re.split(r'#\[tauri::command\]\s*', text)[1:]
    for part in parts:
        signature = part.split('{', 1)[0]
        # The command body ends where the next top-level item starts.
        body = re.split(r'\n(?:#\[|pub |fn |mod |impl |struct |enum |static |const |use )', part, maxsplit=1)[0]
        name = re.search(r'fn\s+(\w+)', signature)
        yield (name.group(1) if name else '?'), 'async fn' in signature, body


class NativeWindowCommandsTest(unittest.TestCase):
    def test_commands_that_build_windows_are_async(self):
        offenders, checked = [], 0
        for path in sorted(SRC.glob('*.rs')):
            for name, is_async, body in commands(path.read_text(encoding='utf-8')):
                if BUILDS_WINDOW.search(body):
                    checked += 1
                    if not is_async:
                        offenders.append(f'{path.name}:{name}')
        self.assertGreaterEqual(checked, 2, 'expected the ambient perimeter and capture commands')
        self.assertEqual(offenders, [])

    def test_the_ambient_perimeter_sync_is_one_of_them(self):
        text = (SRC / 'ambient.rs').read_text(encoding='utf-8')
        self.assertIn('pub async fn ambient_perimeter_sync', text)

    def test_pages_of_windows_without_a_capability_do_not_wait_for_events(self):
        """Tauri refuses event.listen there without a word, and the window stays empty."""
        allowed = {label for path in (SRC.parent / 'capabilities').glob('*.json')
                   for label in json.loads(path.read_text(encoding='utf-8'))['windows']}
        opened = {}
        for path in sorted(SRC.glob('*.rs')):
            text = path.read_text(encoding='utf-8')
            names = dict(re.findall(r'const (\w+): &str = "([^"]+)"', text))
            for label, page in OPENS_PAGE.findall(text):
                opened[names.get(label, label.strip('"'))] = page
        self.assertEqual(opened.get('ambient-perimeter'), 'ambient-perimeter.html')
        self.assertEqual(opened.get('capture-halo'), 'capture-overlay.html')
        for label, page in opened.items():
            if label not in allowed:
                with self.subTest(label=label, page=page):
                    html = (SRC.parents[1] / '1.AXX' / page).read_text(encoding='utf-8')
                    self.assertNotRegex(html, r'__TAURI__\??\.event')


if __name__ == '__main__':
    unittest.main()
