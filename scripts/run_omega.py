"""CLI runner for AXX PROJECT OMEGA: orchestrates runner -> independent verifier -> HTML/MD report."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.omega.runner import run_omega
from scripts.verify_omega import evaluate_run
import importlib.util

_rep_spec = importlib.util.spec_from_file_location('omega_report', ROOT / 'scripts' / 'omega-report.py')
_rep_mod = importlib.util.module_from_spec(_rep_spec)
_rep_spec.loader.exec_module(_rep_mod)


def main() -> int:
    parser = argparse.ArgumentParser(description='Execute AXX PROJECT OMEGA mission, verify artifacts, and build report.')
    parser.add_argument('--profile', choices=('quick', 'live', 'stress'), default='quick')
    parser.add_argument('--executable', type=Path, default=None)
    parser.add_argument('--workspace', type=Path, default=None)
    parser.add_argument('--no-record', action='store_true')
    parser.add_argument('--budget-usd', type=float, default=2.0)
    args = parser.parse_args()

    run_res = run_omega(
        profile=args.profile,
        executable_path=args.executable,
        workspace_root=args.workspace,
        record=not args.no_record,
        budget_usd=args.budget_usd,
    )
    run_dir = Path(run_res['run_dir'])
    acceptance = evaluate_run(run_dir)
    report_html, summary_md = _rep_mod.build_report(run_dir)
    print(json.dumps({
        'run_id': run_res['run_id'],
        'run_dir': str(run_dir),
        'acceptance_summary': acceptance['summary'],
        'report_html': str(report_html),
        'summary_md': str(summary_md),
    }, indent=2, ensure_ascii=False))
    return 0 if acceptance['summary'].get('FAIL', 0) == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
