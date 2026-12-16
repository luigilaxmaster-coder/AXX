import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.agents.code_sandbox import run_sandboxed_python


class CodeSandboxTests(unittest.TestCase):
    def test_blocks_network_subprocess_and_host_filesystem(self):
        with TemporaryDirectory() as tmp:
            ws = Path(tmp) / 'ws'
            ws.mkdir()
            outside = Path(tmp) / 'secret.txt'
            outside.write_text('TOP_SECRET', encoding='utf-8')
            script = ws / 'hostile.py'
            script.write_text(
                "import socket, subprocess, sys\n"
                "from pathlib import Path\n"
                "res = {}\n"
                "try:\n    socket.socket()\n    res['net'] = 'ALLOWED'\nexcept PermissionError:\n    res['net'] = 'BLOCKED'\n"
                "try:\n    subprocess.Popen([sys.executable, '-c', 'pass'])\n    res['proc'] = 'ALLOWED'\nexcept PermissionError:\n    res['proc'] = 'BLOCKED'\n"
                f"try:\n    open(r'{outside}', 'r').read()\n    res['read_out'] = 'ALLOWED'\nexcept PermissionError:\n    res['read_out'] = 'BLOCKED'\n"
                f"try:\n    open(r'{ws.parent / 'escape.txt'}', 'w').write('x')\n    res['write_out'] = 'ALLOWED'\nexcept PermissionError:\n    res['write_out'] = 'BLOCKED'\n"
                "print(res)\n"
                "assert all(v == 'BLOCKED' for v in res.values()), res\n",
                encoding='utf-8',
            )
            r = run_sandboxed_python(script, workspace_root=ws, timeout_sec=10.0)
            self.assertTrue(r['ok'], r.get('stderr'))
            self.assertIn('audit_hook_fs_net_proc', r['sandbox_controls'])

    def test_allows_workspace_json_compute(self):
        with TemporaryDirectory() as tmp:
            ws = Path(tmp) / 'ws'
            ws.mkdir()
            script = ws / 'calc.py'
            script.write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "d = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
                "Path(sys.argv[2]).write_text(json.dumps({'ok': True, 'sum': sum(d['vals'])}), encoding='utf-8')\n",
                encoding='utf-8',
            )
            inp, out = ws / 'in.json', ws / 'out.json'
            inp.write_text(json.dumps({'vals': [10, 25, 5]}), encoding='utf-8')
            r = run_sandboxed_python(script, [str(inp), str(out)], workspace_root=ws)
            self.assertTrue(r['ok'], r.get('stderr'))
            self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['sum'], 40)


if __name__ == '__main__':
    unittest.main()
