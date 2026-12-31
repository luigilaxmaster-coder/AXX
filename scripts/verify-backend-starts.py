"""Start the real backend on an empty private profile and wait until it answers: imports that only work in tests fail here."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def start_once(command, timeout=180):
    from backend.inference.process_manager import spawn_managed_process, terminate_process_tree
    command = [shutil.which(command[0]) or str(Path(command[0]).resolve()), *command[1:]]
    with tempfile.TemporaryDirectory(prefix='axx-backend-start-', ignore_cleanup_errors=True) as folder:
        private, token = Path(folder), secrets.token_hex(32)
        (private / 'providers.json').write_text('{"allow_paid":false,"providers":[]}')
        ready, log = private / 'ready.json', private / 'runtime.log'
        with log.open('wb') as stream:
            process, job = spawn_managed_process([*command, '--port', '0', '--data-dir', str(private), '--ready-file', str(ready)], cwd=str(ROOT),
                                                 env=os.environ | {'AXX_HOST_TOKEN': token}, stdin=subprocess.DEVNULL, stdout=stream, stderr=stream)
            try:
                deadline = time.monotonic() + timeout
                while not ready.exists():
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError('Backend did not start: ' + log.read_text(errors='replace')[-3000:])
                    time.sleep(.1)
                port = json.loads(ready.read_text())['port']
                request = urllib.request.Request(f'http://127.0.0.1:{port}/axx-api/status', headers={'Authorization': 'Bearer ' + token})
                with urllib.request.urlopen(request, timeout=60) as response:
                    return response.status == 200
            finally:
                terminate_process_tree(process, job)


def helpers_answer(command, timeout=60):
    """With nothing to do each helper says so and ends; one whose imports are missing leaves a traceback."""
    for name in ('router', 'artifact', 'office', 'cad', 'mcp-client', 'transcribe'):
        done = subprocess.run([*command, f'--{name}-worker'], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
        if b'Traceback' in done.stderr or name != 'transcribe' and not done.stdout.strip().startswith(b'{'):
            raise RuntimeError(f'Helper {name} did not start: ' + done.stderr.decode(errors='replace')[-2000:])


if __name__ == '__main__':
    helpers_answer(sys.argv[1:])
    if not start_once(sys.argv[1:]):
        raise SystemExit('Backend status is not available')
    print('{"result": "PASS", "check": "backend_starts"}')
