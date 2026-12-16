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
    'backend/workspaces/desktop_mission.py', 'backend/agents/mission_engine.py', 'backend/connect/provider.py',
    '1.AXX/scripts/notch/spaces-portal.js', 'scripts/test-spaces-desktop-mission-native.py',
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


def verify_desktop_cloud(path):
    receipt = verify_evidence(path, 'source runtime, real Ollama vision, synthetic WSL editor workflow')
    source = receipt['source']
    subprocess.run(['git', 'merge-base', '--is-ancestor', source['commit'], 'HEAD'], cwd=ROOT, check=True)
    runner = ROOT / 'scripts/run-spaces-desktop-cloud.py'
    events = receipt.get('model_events') or []
    if (receipt.get('runner_sha256') != hashlib.sha256(runner.read_bytes()).hexdigest()
            or receipt.get('approved_steps') != 4 or not events
            or any(e.get('provider') != 'ollama_cloud' or not e.get('model_id') for e in events)
            or receipt.get('export_sha256') != hashlib.sha256(b'AXX desktop mission fixture').hexdigest()):
        raise ValueError('Invalid cloud desktop acceptance receipt')
    return receipt


def verify_cloud_evidence(receipt_path, verification_path):
    """Check historical runtime receipts and current artifact bytes without inference."""
    import json
    import sqlite3
    from contextlib import closing
    receipt_path=Path(receipt_path); raw=receipt_path.read_bytes()
    receipt=json.loads(raw); verification=json.loads(Path(verification_path).read_text(encoding='utf-8'))
    digest=hashlib.sha256(raw).hexdigest()
    if receipt.get('source_dirty') is not False or verification.get('source_receipt_sha256')!=digest:
        raise ValueError('Cloud receipt provenance mismatch')
    subprocess.run(['git','merge-base','--is-ancestor',receipt['source_commit'],'HEAD'],cwd=ROOT,check=True)
    verified={}
    db_path=(receipt_path.parent/'state.db').resolve()
    with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro',uri=True)) as db:
        for act,mission in receipt['missions'].items():
            if act not in ('FORGE','PRISM','SCOUT') or mission['status']!='completed': continue
            check=verification['checks'].get(act,{})
            required={'FORGE':['independent_test_ok'],'PRISM':['geometry_valid','glb_header_valid','step_header_valid'],
                      'SCOUT':['sources_exist','report_exists']}[act]
            if not check.get('hashes_ok') or not all(check.get(k) is True for k in required): continue
            if not any(e.get('provider')=='ollama_cloud' and e.get('verification_status')=='CONFIRMED'
                       for e in mission['model_events']): continue
            row=db.execute('SELECT workspace_root FROM autonomous_missions WHERE mission_id=?',(mission['mission_id'],)).fetchone()
            if not row: raise ValueError('Missing mission workspace')
            root=Path(row[0]).resolve()
            if not root.is_relative_to((receipt_path.parent/'spaces').resolve()): raise ValueError('Invalid workspace')
            for name,sha in mission['files_sha256'].items():
                path=(root/name).resolve()
                if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
                    raise ValueError('Cloud artifact changed: '+name)
            verified[act]={'source_commit':receipt['source_commit'],'receipt_sha256':digest}
    return verified
