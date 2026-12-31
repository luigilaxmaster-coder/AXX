"""CLI for AXX exclusive operation locks.

Examples:
  python scripts/coordination.py status
  python scripts/coordination.py run acceptance -- python scripts/run_omega_v3.py --profile full
  python scripts/coordination.py run publish -- python scripts/release.py publish ...
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.workspaces.coordination import (  # noqa: E402
    LockBusy, OPERATIONS, OperationLock, exclusive, status,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    sub = parser.add_subparsers(dest='command', required=True)

    status_parser = sub.add_parser('status', help='Show coordination resources and owners')
    status_parser.add_argument('--json', action='store_true')

    run_parser = sub.add_parser('run', help='Hold an operation lock while running a command')
    run_parser.add_argument('operation', choices=sorted(OPERATIONS))
    run_parser.add_argument('--owner')
    run_parser.add_argument('--run-id')
    run_parser.add_argument('--revision')
    run_parser.add_argument('--ttl', type=int)
    run_parser.add_argument('operation_command', nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if args.command == 'status':
        report = status(args.root)
        if args.json:
            print(json.dumps(report, sort_keys=True))
        else:
            print(f"Coordination root: {report['root']}")
            if not report['resources']:
                print('No active or recorded coordination resources.')
            for item in report['resources']:
                state = 'BUSY' if item['busy'] else 'STALE_RELEASABLE'
                print(f"- {item['resource']}: {state} operation={item.get('operation')} "
                      f"owner={item.get('owner')} pid={item.get('pid')} "
                      f"run_id={item.get('run_id')} revision={item.get('revision')} "
                      f"heartbeat_age={item.get('heartbeat_age_seconds')}s stale={item.get('stale')}")
        return 0

    command = list(args.operation_command or [])
    if command and command[0] == '--':
        command = command[1:]
    if not command:
        print('A command after -- is required', file=sys.stderr)
        return 2
    try:
        with OperationLock(args.root, args.operation, owner=args.owner, run_id=args.run_id,
                           revision=args.revision, ttl_seconds=args.ttl) as lock:
            print(json.dumps(lock.record, sort_keys=True), file=sys.stderr)
            completed = subprocess.run(command, cwd=args.root)
            return completed.returncode
    except LockBusy as error:
        print(json.dumps({'error': 'LOCK_BUSY', 'message': str(error),
                          'holders': error.holders}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
