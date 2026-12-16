"""Verify recorded Space artifacts without rerunning inference."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists')
    raw = args.receipt.read_bytes()
    report = json.loads(raw)
    checks = {}
    for act, mission in report['missions'].items():
        # The mission workspace is recovered from the read-only runtime database.
        db_path = (args.receipt.parent / 'state.db').resolve()
        with closing(sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True)) as db:
            row = db.execute('SELECT workspace_root FROM autonomous_missions WHERE mission_id=?',
                             (mission['mission_id'],)).fetchone()
        if not row:
            raise ValueError('Mission missing from runtime database')
        root = Path(row[0]).resolve()
        if not root.is_relative_to((args.receipt.parent / 'spaces').resolve()):
            raise ValueError('Workspace outside run directory')
        mismatches = []
        for relative, digest in mission['files_sha256'].items():
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                mismatches.append(relative)
        check = {'hashes_ok': not mismatches, 'mismatches': mismatches, 'runtime_status': mission['status']}
        if not mismatches and mission['status'] == 'completed':
            if act == 'FORGE':
                from backend.agents.code_sandbox import run_sandboxed_python
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp)
                    for name in ('discount.py', 'test_discount.py'):
                        shutil.copy2(root / name, target / name)
                    result = run_sandboxed_python(target / 'test_discount.py', workspace_root=target, timeout_sec=15)
                    check['independent_test_ok'] = result['ok']
            elif act == 'PRISM':
                from backend.spatial.cad_contracts import validate_geometry_task
                folder = root / 'artifacts' / 'model3d'
                geometry = json.loads((folder / 'geometry_task.json').read_text(encoding='utf-8'))
                validate_geometry_task(geometry)
                glb = next(folder.glob('*.glb')).read_bytes()
                magic, version, size = struct.unpack('<4sII', glb[:12])
                step = next(folder.glob('*.step')).read_bytes()
                check['geometry_valid'] = bool(geometry.get('parts'))
                check['glb_header_valid'] = magic == b'glTF' and version == 2 and size == len(glb)
                check['step_header_valid'] = step.lstrip().startswith(b'ISO-10303-21;')
            elif act == 'SCOUT':
                data = json.loads((root / 'artifacts' / 'citations.json').read_text(encoding='utf-8'))
                names = data.get('sources_inspected') or []
                check['sources_exist'] = bool(names) and all(Path(n).name == n and
                                                             (root / 'sources' / n).is_file() for n in names)
                check['report_exists'] = (root / 'artifacts' / 'research_report.md').stat().st_size > 0
        checks[act] = check
    receipt = {'source_receipt_sha256': hashlib.sha256(raw).hexdigest(), 'checks': checks,
               'scope': 'Artifact integrity and focused checks; semantic quality requires review'}
    args.output.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(checks))


if __name__ == '__main__':
    main()
