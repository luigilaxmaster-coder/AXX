"""Owned ai-memory lifecycle: the service must not outlive the backend that started it.

Uses a harmless Python child and inert substitutes. The bundled memory executable
and any AXX candidate binary are never started by this module's tests.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.inference import process_manager
from backend.memory import ai_memory_adapter as adapter_module
from backend.memory.ai_memory_adapter import AiMemoryAdapter


def _alive(pid: int) -> bool:
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    out = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'], capture_output=True, text=True,
                         encoding='utf-8', errors='replace').stdout
    return f'"{pid}"' in out


class OwnedMemoryLifecycleTests(unittest.TestCase):
    def test_start_and_close_use_the_managed_process_infrastructure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            adapter = AiMemoryAdapter(executable=root / 'missing.exe', start_owned=False)
            adapter.executable = root / 'ai-memory.exe'
            adapter.executable.write_bytes(b'inert')
            adapter._startup_timeout = 0.2
            process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: process.poll() is None and process.kill())
            job = process_manager.WindowsJobObject()
            self.addCleanup(job.close)
            spawned, terminated = [], []

            def spawn(command, **kwargs):
                spawned.append((command, kwargs))
                return process, job

            def terminate(proc, owned_job):
                terminated.append((proc, owned_job))

            with patch.object(adapter_module, 'spawn_managed_process', side_effect=spawn), \
                    patch.object(adapter_module, 'terminate_process_tree', side_effect=terminate), \
                    patch.object(adapter, '_request', side_effect=OSError('inert')):
                self.assertFalse(adapter.start())
                adapter.close()
            self.assertEqual(len(spawned), 1)
            # Secrets and AXX variables are not inherited by the owned service.
            environment = spawned[0][1]['env']
            self.assertTrue(all(not key.upper().startswith('AXX_') for key in environment))
            self.assertEqual(terminated, [(process, job)])
            self.assertIsNone(adapter.process)
            self.assertIsNone(adapter._job)
            adapter.close()  # idempotent


@unittest.skipUnless(os.name == 'nt', 'Windows Job Objects')
class AbruptExitTests(unittest.TestCase):
    def test_owned_child_ends_when_the_parent_exits_abruptly(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / 'pid.json'
            parent = textwrap.dedent('''
                import json, os, sys, time
                from backend.inference.process_manager import spawn_managed_process
                child, job = spawn_managed_process([sys.executable, '-c', 'import time; time.sleep(120)'])
                with open(sys.argv[1], 'w') as handle:
                    handle.write(json.dumps({'pid': child.pid, 'job': bool(job and job.handle)}))
                    handle.flush(); os.fsync(handle.fileno())
                time.sleep(0.3)
                os._exit(0)  # the backend dies without running any shutdown path
            ''')
            subprocess.run([sys.executable, '-X', 'utf8', '-c', parent, str(receipt)], cwd=Path(__file__).resolve().parents[2],
                           check=True, timeout=60, capture_output=True)
            state = json.loads(receipt.read_text(encoding='utf-8'))
            self.assertTrue(state['job'], 'the managed spawn must own a Job Object')
            pid = state['pid']
            deadline = time.monotonic() + 15
            while _alive(pid) and time.monotonic() < deadline:
                time.sleep(0.25)
            self.assertFalse(_alive(pid), f'owned child {pid} survived an abrupt parent exit')


if __name__ == '__main__':
    unittest.main()
