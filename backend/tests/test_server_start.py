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

    @unittest.skipUnless(sys.platform == 'win32', 'holds the interpreter with a Windows call')
    def test_a_call_that_holds_the_interpreter_is_named_in_the_log(self):
        code = ('import ctypes,sys,time; from backend.server import watch_stalls; watch_stalls(sys.stderr, .4); time.sleep(1); print("quiet", flush=True)\n'
                'def holder(): ctypes.PyDLL("kernel32").Sleep(1500)\nholder()')
        done = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertEqual(done.stderr.count('Timeout'), 1, done.stderr[-2000:])
        self.assertIn('in holder', done.stderr)


if __name__ == '__main__':
    unittest.main()
