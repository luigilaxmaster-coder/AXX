"""PROJECT RESTORE: run the recovery suites on the owner's Windows PC and summarize them as JSON.

Several Acts, Spaces and LIVE suites only pass on Windows (native artifact compensation, DPAPI,
UI Automation), so the cloud sandbox cannot give them a verdict. This runner executes the same
test files locally with the build's Python, makes no model call and changes no user data, and
writes counts plus failing test ids only (no output, no paths beyond the repository).

    python scripts/restore/run-windows-suites.py --output build/restore/suites.json
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUITES = {
    'acts': ['backend/tests/test_act*.py', 'backend/tests/test_acts*.py'],
    'spaces': ['backend/tests/test_*space*.py', 'backend/tests/test_spaces*.py'],
    'live': ['backend/tests/test_*live*.py', 'backend/tests/test_unified*.py', 'backend/tests/test_freefall*.py'],
    'connect': ['backend/connect/tests/test_*.py'],
    'inference': ['backend/inference/tests/test_*.py'],
}
NODE_CHECKS = ['scripts/restore/test-dive.cjs', 'scripts/restore/test-axx-connect-diagnostics.cjs',
               '1.AXX/scripts/test-spaces-acts-ui.cjs']


def files_for(patterns):
    found = set()
    for pattern in patterns:
        found.update(str(p.relative_to(ROOT)).replace('\\', '/') for p in ROOT.glob(pattern))
    return sorted(found)


def run_suite(name, files):
    report = ROOT / 'build' / 'restore' / f'junit-{name}.xml'
    report.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', f'--junitxml={report}', *files],
                          cwd=ROOT, capture_output=True, text=True, timeout=3600)
    result = {'files': len(files), 'exit_code': proc.returncode, 'seconds': round(time.monotonic() - started, 1)}
    if not report.exists():
        tail = (proc.stdout + proc.stderr)[-600:]
        result['verdict'] = 'NOT_RUN'
        result['reason'] = 'pytest no produjo informe' + (': pytest no está instalado' if 'No module named pytest' in tail else '')
        return result
    suite = ET.parse(report).getroot()
    suites = [suite] if suite.tag == 'testsuite' else list(suite)
    counts = {k: sum(int(s.get(k, 0)) for s in suites) for k in ('tests', 'failures', 'errors', 'skipped')}
    failing = []
    for case in suite.iter('testcase'):
        if case.find('failure') is not None or case.find('error') is not None:
            failing.append(f"{case.get('classname', '')}::{case.get('name', '')}"[:200])
    result.update(counts, passed=counts['tests'] - counts['failures'] - counts['errors'] - counts['skipped'],
                  failing=failing[:200], verdict='PASS' if counts['failures'] == counts['errors'] == 0 else 'FAIL')
    return result


def run_node(path):
    if not (ROOT / path).exists():
        return {'verdict': 'NOT_RUN', 'reason': 'archivo ausente'}
    try:
        proc = subprocess.run(['node', path], cwd=ROOT, capture_output=True, text=True, timeout=600)
    except FileNotFoundError:
        return {'verdict': 'NOT_RUN', 'reason': 'node no está en PATH'}
    last = (proc.stdout.strip().splitlines() or [''])[-1]
    return {'exit_code': proc.returncode, 'verdict': 'PASS' if proc.returncode == 0 else 'FAIL',
            'last_line': re.sub(r'[A-Za-z]:\\[^\s]+', '<path>', last)[:200]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--suite', action='append', choices=sorted(SUITES), help='solo estas suites')
    args = parser.parse_args()
    summary = {'schema': 'axx.restore.windows-suites/v1', 'platform': sys.platform, 'python': sys.version.split()[0],
               'commit': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
               'suites': {}, 'node': {}}
    for name in args.suite or sorted(SUITES):
        summary['suites'][name] = run_suite(name, files_for(SUITES[name]))
    for path in NODE_CHECKS:
        summary['node'][path] = run_node(path)
    verdicts = [s['verdict'] for s in summary['suites'].values()] + [n['verdict'] for n in summary['node'].values()]
    summary['verdict'] = 'PASS' if all(v == 'PASS' for v in verdicts) else 'FAIL' if 'FAIL' in verdicts else 'PARTIAL'
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v.get('verdict') for k, v in {**summary['suites'], **summary['node']}.items()}, ensure_ascii=False))
    return 0 if summary['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
