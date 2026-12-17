"""Probe AX Connect inside a real Spaces mission under the 30% quota reserve.

Uses the canonical CodexProvider (existing owner sign-in) and fresh local state.
If the reserve blocks the mission, records the quota snapshot and the explicit
BLOCKED_PROVIDER_QUOTA result instead of spending or bypassing the reserve.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--timeout', type=float, default=180.0)
    args = ap.parse_args()
    if args.output.exists():
        ap.error('Output directory must be new')
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    from backend.connect.provider import CodexProvider
    from backend.connect.service import ConnectService
    from backend.inference.adapter import InferenceAdapter
    from backend.agents.ambient_state import AmbientStateManager
    from backend.agents.mission_engine import AutonomousMissionEngine
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService

    args.output.mkdir(parents=True)
    (args.output / 'workspace').mkdir()
    db = args.output / 'state.db'
    leases = ResourceLeaseManager(db)
    spaces = SpacesService(db, args.output / 'spaces', leases, mission_budget_usd=0.5, mission_max_calls=4)
    executor = ActionExecutor(db, args.output / 'artifacts')
    commands = CommandService(executor)
    connect = ConnectService(commands, None)
    provider = CodexProvider(commands, db, args.output / 'workspace', dispatcher=connect.dispatch)
    adapter = InferenceAdapter({'allow_paid': False, 'providers': []}, state_path=db)
    ambient = AmbientStateManager(db)
    engine = AutonomousMissionEngine(db_path=db, registry=None, routines=None, ambient=ambient,
                                     nexus_skills=None, adapter=adapter, provider=provider)
    spaces.bind_missions(engine)
    report = {
        'kind': 'SPACES_AX_CONNECT_RESERVE_PROBE',
        'timestamp_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'source_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip()),
        'codex_path_env': os.environ.get('AXX_CODEX_PATH', ''),
        'inference_called': False,
    }
    try:
        status = provider.status()
        usage = provider.session_usage('codex')
        report['provider_status'] = {'authenticated': bool(status.get('authenticated')),
                                     'state': status.get('state'), 'diagnostic': status.get('diagnostic'),
                                     'plan': (status.get('account') or {}).get('planType'),
                                     'runtime': status.get('runtime'),
                                     'models': status.get('models', [])[:6]}
        report['quota_snapshot'] = usage
        space = spaces.create({'owner_act_id': 'FORGE', 'display_name': 'AX Connect reserve probe',
                               'idempotency_key': 'ax-connect-' + uuid.uuid4().hex[:10]})
        sid = space['space_id']
        root = Path(space['workspace_root'])
        (root / 'discount.py').write_text('def discounted(price, rate):\n    return price * (1 + rate)\n', encoding='utf-8')
        (root / 'test_discount.py').write_text(
            'import unittest\nfrom discount import discounted\n'
            'class DiscountTests(unittest.TestCase):\n'
            '    def test_discount(self):\n        self.assertEqual(discounted(100, 0.2), 80)\n'
            'if __name__ == "__main__":\n    unittest.main()\n', encoding='utf-8')
        receipt = spaces.run(sid, {
            'instruction': 'Corrige el defecto lógico de discount.py. Ejecuta test_discount.py y conserva la API.',
            'revision': space['revision'], 'provider': 'axx-connect'})
        mid = receipt['mission']['mission_id']
        deadline = time.monotonic() + args.timeout
        mission = engine.get_mission(mid)
        while mission['status'] == 'running' and time.monotonic() < deadline:
            time.sleep(0.5)
            mission = engine.get_mission(mid)
        report['mission_id'] = mid
        report['space_id'] = sid
        report['mission_status'] = mission['status']
        report['mission_result'] = mission.get('result')
        report['events'] = [{k: event.get(k) for k in ('event_type', 'act_id', 'provider', 'model_id',
                                                        'verification_status', 'provenance', 'details')}
                            for event in mission.get('events', []) if event.get('provider') == 'axx-connect'
                            or event.get('event_type') in ('provider.quota_blocked', 'act.model_called')]
        report['model_events'] = [event for event in report['events'] if event.get('event_type') == 'act.model_called']
        report['inference_called'] = any(event.get('provider') == 'axx-connect'
                                         and event.get('event_type') == 'act.model_called'
                                         for event in mission.get('events', []))
        quota_blocked = (mission['status'] == 'blocked_provider_quota'
                         or any(event.get('event_type') == 'provider.quota_blocked' for event in mission.get('events', []))
                         or any(isinstance(node, dict) and node.get('error') == 'BLOCKED_PROVIDER_QUOTA'
                                for node in ((mission.get('result') or {}).get('node_results') or {}).values()))
        if quota_blocked:
            report['result'] = 'BLOCKED_PROVIDER_QUOTA'
        elif mission['status'] == 'completed' and report['model_events']:
            files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob('*') if p.is_file() and '.sandbox_tmp' not in p.parts}
            report['files_sha256'] = files
            report['result'] = 'PASS_REAL_AX_CONNECT_IN_SPACES'
        else:
            report['result'] = 'FAIL'
    except Exception as exc:
        report['result'] = 'FAIL'
        report['error'] = f'{type(exc).__name__}: {exc}'[:500]
    finally:
        for closer in (engine, ambient, adapter, provider, connect, commands, executor, spaces, leases):
            try:
                closer.close()
            except Exception:
                pass
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'spaces-ax-connect-probe.json').write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'result': report.get('result'), 'mission_status': report.get('mission_status'),
                      'inference_called': report.get('inference_called'),
                      'reserve': (report.get('quota_snapshot') or {}).get('personal_reserve_percent'),
                      'windows': (report.get('quota_snapshot') or {}).get('windows'),
                      'output': str(args.output / 'spaces-ax-connect-probe.json')}, ensure_ascii=False))
    return 0 if report.get('result') == 'PASS_REAL_AX_CONNECT_IN_SPACES' else (2 if report.get('result') == 'BLOCKED_PROVIDER_QUOTA' else 1)


if __name__ == '__main__':
    raise SystemExit(main())
