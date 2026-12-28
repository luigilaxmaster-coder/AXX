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


if __name__ == '__main__':
    unittest.main()
