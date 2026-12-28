"""The installed app runs backend/server.py as a program, not as part of a package."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ServerStartTests(unittest.TestCase):
    def test_server_starts_as_a_program(self):
        done = subprocess.run([sys.executable, 'scripts/verify-backend-starts.py', sys.executable, 'backend/server.py'], cwd=ROOT,
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])

    def test_a_model_answer_does_not_wait_for_the_whole_server_to_load(self):
        done = subprocess.run([sys.executable, '-X', 'importtime', 'backend/server.py', '--router-worker'], cwd=ROOT, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertIn('backend.inference.adapter', done.stderr)
        self.assertNotIn('backend.live', done.stderr)
        self.assertNotIn('backend.agents', done.stderr)


if __name__ == '__main__':
    unittest.main()
