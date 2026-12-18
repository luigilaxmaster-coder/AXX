"""Read-only OMEGA V evidence aggregation; never executes tests or the app.

Consumes an explicit manifest and normalized external test receipts. PASS means
only source/fixture verification. Matrix statuses and historical evidence remain
verbatim; installation, security, physical acceptance and release stay gated.
Paths in manifests/receipts are relative to --root and must remain inside it.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {'PASS', 'FAIL', 'PARTIAL', 'BLOCKED', 'NOT_VERIFIED', 'UNKNOWN'}
REQUIREMENTS = {f'R{i:02}' for i in range(1, 90)}
FREEFALL = {f'FF{i:02}' for i in range(1, 31)}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_file(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or '\\' in name:
        raise ValueError('paths must be nonempty relative POSIX paths')
    rel = PurePosixPath(name)
    if rel.is_absolute() or '..' in rel.parts or ':' in name:
        raise ValueError(f'unsafe path: {name}')
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f'missing or escaped file: {name}')
    return path


def checked_file(root: Path, record: dict) -> Path:
    if not isinstance(record, dict):
        raise ValueError('file record must be an object')
    path = local_file(root, record['path'])
    digest = record['sha256']
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError(f'invalid SHA-256: {record["path"]}')
    if sha256(path) != digest:
        raise ValueError(f'SHA-256 mismatch: {record["path"]}')
    return path


def git_head(root: Path) -> str:
    # Git metadata only; no app, test runner, network, inference or scan.
    result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root,
                            capture_output=True, text=True, check=True, timeout=15)
    return result.stdout.strip()


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict):
        raise ValueError(f'expected JSON object: {path.name}')
    return data


def validate_source(root: Path, source: dict, head: str) -> None:
    if source.get('source_commit') != head or not re.fullmatch(r'[0-9a-f]{40,64}', head):
        raise ValueError('source_commit must equal current full Git HEAD')
    hashes = source.get('source_files_sha256')
    if not isinstance(hashes, dict) or not hashes:
        raise ValueError('nonempty source_files_sha256 required')
    for name, digest in hashes.items():
        checked_file(root, {'path': name, 'sha256': digest})


def fixture_status(receipts: list[dict]) -> str:
    states = {r['status'] for r in receipts}
    if not states:
        return 'NOT_VERIFIED'
    for state in ('FAIL', 'BLOCKED', 'UNKNOWN', 'NOT_VERIFIED', 'PARTIAL'):
        if state in states:
            return state
    return 'PASS'


def aggregate(root: Path, manifest_path: Path) -> dict:
    root = root.resolve()
    manifest = read_json(manifest_path)
    if manifest.get('kind') != 'OMEGA_V_ACCEPTANCE_INPUT_V1':
        raise ValueError('unexpected manifest kind')
    head = git_head(root)
    validate_source(root, manifest, head)
    matrix_path = checked_file(root, manifest['matrix'])
    ff_path = checked_file(root, manifest['freefall'])
    # Bind the aggregator and both canonical matrices as well as caller-selected
    # implementation/tests. The full map must match every supplied receipt.
    for name in ('scripts/omega_v5_acceptance.py', manifest['matrix']['path'], manifest['freefall']['path']):
        if name not in manifest['source_files_sha256']:
            raise ValueError(f'source binding missing: {name}')
    rows = list(csv.DictReader(io.StringIO(matrix_path.read_text(encoding='utf-8-sig'))))
    if len(rows) != 89 or {r.get('requirement_id') for r in rows} != REQUIREMENTS:
        raise ValueError('matrix must contain R01–R89 exactly once')
    if any(not r.get('status') for r in rows):
        raise ValueError('matrix status missing')
    freefall = []
    for line in ff_path.read_text(encoding='utf-8-sig').splitlines():
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if cells and re.fullmatch(r'FF\d{2}', cells[0]):
            if len(cells) != 4:
                raise ValueError('Freefall table requires four columns')
            freefall.append(dict(zip(('id', 'case', 'coverage', 'classification_limit'), cells)))
    if len(freefall) != 30 or {r['id'] for r in freefall} != FREEFALL:
        raise ValueError('Freefall table must contain FF01–FF30 exactly once')
    specs = manifest.get('receipts')
    if not isinstance(specs, list) or any(not isinstance(s, dict) for s in specs):
        raise ValueError('receipts list required (may be empty)')
    identities = [s.get('id') for s in specs]
    if any(not isinstance(i, str) or not i.strip() for i in identities) or len(set(identities)) != len(identities):
        raise ValueError('receipt IDs must be unique nonempty strings')
    receipts = []
    for spec in specs:
        coverage = spec.get('coverage')
        if (not isinstance(coverage, list) or not coverage or
                any(not isinstance(i, str) or i not in REQUIREMENTS | FREEFALL for i in coverage) or
                len(set(coverage)) != len(coverage)):
            raise ValueError(f'invalid coverage: {spec["id"]}')
        item = {'id': spec['id'], 'coverage': coverage, 'scope': 'SOURCE_FIXTURE', 'status': 'FAIL'}
        try:
            path = checked_file(root, spec)
            receipt = read_json(path)
            if receipt.get('kind') != 'OMEGA_V_SOURCE_TEST_RECEIPT_V1' or receipt.get('id') != spec['id']:
                raise ValueError('receipt kind or identity mismatch')
            if receipt.get('scope') != 'SOURCE_FIXTURE':
                raise ValueError('only SOURCE_FIXTURE receipts are accepted')
            if (receipt.get('source_commit') != head or
                    receipt.get('source_files_sha256') != manifest['source_files_sha256']):
                raise ValueError('stale or incomplete receipt source binding')
            status = receipt.get('status')
            if status not in STATUSES:
                raise ValueError('unknown receipt status')
            command = receipt.get('command')
            if not isinstance(command, list) or not command or any(not isinstance(x, str) or not x for x in command):
                raise ValueError('recorded command required')
            artifacts = receipt.get('artifacts')
            if not isinstance(artifacts, list) or not artifacts:
                raise ValueError('checksummed test logs required')
            for artifact in artifacts:
                checked_file(root, artifact)
            exit_code = receipt.get('exit_code')
            if type(exit_code) is not int:
                raise ValueError('integer subprocess exit_code required')
            if exit_code != 0:
                status = 'FAIL'
            if status == 'PASS' and (type(receipt.get('tests_passed')) is not int or
                                     receipt['tests_passed'] <= 0 or type(receipt.get('tests_failed')) is not int or
                                     receipt['tests_failed'] != 0):
                raise ValueError('PASS requires positive tests_passed and zero tests_failed')
            item.update(status=status, path=spec['path'], sha256=spec['sha256'],
                        exit_code=exit_code, artifacts=artifacts, command=command)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            item['error'] = str(exc)
        receipts.append(item)
    for row in rows:
        # Original status is historical matrix authority, never a current PASS.
        row['source_fixture_status'] = fixture_status([r for r in receipts if row['requirement_id'] in r['coverage']])
    for row in freefall:
        row['status'] = 'NOT_VERIFIED'
        row['source_fixture_status'] = fixture_status([r for r in receipts if row['id'] in r['coverage']])
    return {
        'kind': 'OMEGA_V_ACCEPTANCE_REPORT_V1', 'source_commit': head,
        'source_files_sha256': manifest['source_files_sha256'],
        'manifest_sha256': sha256(manifest_path), 'scope': 'SOURCE_FIXTURE_ONLY',
        'overall_verdict': 'BLOCKED',
        'source_fixture_verdict': fixture_status(receipts),
        'requirements': rows, 'freefall': freefall, 'receipts': receipts,
        'gates': {'security': 'BLOCKED', 'native_installed': 'BLOCKED',
                  'physical': 'NOT_VERIFIED', 'FF30_eight_hour': 'NOT_VERIFIED',
                  'release': 'NOT_AUTHORIZED'},
        'limitations': [
            'Caller-selected source hashes and coverage are explicit assertions, not independently proven test coverage.',
            'Matrix statuses and references are preserved historical claims, not acceptance of this revision.',
            'Fixture receipts cannot establish installed/native/physical/security acceptance or authorize release.',
            'Defender resolution, installed acceptance, human/device evidence and eight-hour soak remain external gates.',
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, help='Write report here; otherwise emit JSON to stdout.')
    parser.add_argument('--require-complete', action='store_true', help='Exit 1 for incomplete overall acceptance (always gated by this source-only tool).')
    args = parser.parse_args()
    try:
        manifest_path = args.manifest if args.manifest.is_absolute() else args.root / args.manifest
        report = aggregate(args.root, manifest_path)
        data = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            output = args.output if args.output.is_absolute() else args.root / args.output
            # Never overwrite any input, source or existing evidence.
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open('x', encoding='utf-8') as stream:
                stream.write(data)
        else:
            print(data, end='')
        return int(args.require_complete or any(r['status'] == 'FAIL' for r in report['receipts']))
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        print(f'OMEGA V invalid input: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
