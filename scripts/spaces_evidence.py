"""Fingerprint the source dependencies of native Spaces evidence."""
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    'backend/workspaces/x11_guest.py', 'backend/workspaces/desktop_spaces.py',
    'backend/workspaces/spaces.py', 'backend/workspaces/remote_protocol.py',
    'backend/workspaces/leases.py', 'backend/actions/spaces_desktop_tool.py',
    'backend/actions/execution_contract.py', 'backend/actions/executor.py', 'backend/actions/tools.py',
    'backend/commands.py', 'backend/agents/http_api.py',
    'scripts/test-spaces-desktop-native.py', 'scripts/test-spaces-remote-loopback.py',
)


def source_evidence():
    return {'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),
            'files_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in FILES}}


def verify_evidence(path, expected_scope):
    import json
    receipt=json.loads(Path(path).read_text(encoding='utf-8'))
    source=receipt.get('source', {})
    if (receipt.get('result')!='PASS' or receipt.get('scope')!=expected_scope or source.get('dirty') is not False
            or source.get('files_sha256')!=source_evidence()['files_sha256']):
        raise ValueError('Native receipt does not match the current source and expected scope')
    return receipt
