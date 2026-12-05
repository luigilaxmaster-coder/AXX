"""AXX Engineering Supervisor CLI — Project Infinity independent local coordinator.

Operates completely independently of Codex and Antigravity sessions using SQLite,
official CLI probes, and cooperative integration with the shared 8-hour soak test.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.agent_transports import AntigravityTransportAdapter, CodexTransportAdapter, OllamaLocalProbe
from backend.agents.engineering_supervisor import EngineeringSupervisor

DEFAULT_DB = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'evolution3' / 'infinity_supervisor.db'
DEFAULT_SOAK_JSONL = ROOT / 'build/omnis/increment-07/codex-soak-8h-native.jsonl'
DEFAULT_SHARED_SOAK_DIR = ROOT / 'build/omnis/soak-8h'
DEFAULT_VIEWS_DIR = ROOT / 'build/omnis/infinity-views'


def _read_soak_state(soak_jsonl: Path) -> dict:
    if not soak_jsonl.is_file():
        return {'active': False, 'reason': 'no_soak_file', 'path': str(soak_jsonl)}
    lines = [ln for ln in soak_jsonl.read_text(encoding='utf-8').splitlines() if ln.strip()]
    if not lines:
        return {'active': False, 'reason': 'empty_soak_file', 'path': str(soak_jsonl)}
    header = json.loads(lines[0])
    last = json.loads(lines[-1])
    samples = [json.loads(ln) for ln in lines[1:] if '"soak_sample"' in ln]
    pid = header.get('monitor_pid')
    pid_alive = False
    if pid:
        try:
            import psutil
            pid_alive = psutil.pid_exists(int(pid))
        except Exception:
            pid_alive = False
    completed = last.get('event') == 'soak_completed'
    return {
        'active': bool(pid_alive and not completed),
        'completed': completed,
        'monitor_pid': pid,
        'pid_alive': pid_alive,
        'target_hours': header.get('target_hours'),
        'started_at': header.get('timestamp'),
        'installed_axx_sha256': header.get('installed_axx_sha256'),
        'installed_backend_sha256': header.get('installed_backend_sha256'),
        'samples_count': len(samples),
        'last_event': last,
        'cumulative_errors': last.get('cumulative_errors', 0),
        'elapsed_s': last.get('elapsed_s', 0.0),
        'soak_jsonl': str(soak_jsonl),
        'stop_marker': str(soak_jsonl.with_suffix('.stop')),
    }


def _sync_shared_soak_registry(sup: EngineeringSupervisor, soak_jsonl: Path, shared_dir: Path) -> dict:
    """Populate build/omnis/soak-8h/ atomically from the real live soak JSONL and Supervisor DB."""
    shared_dir.mkdir(parents=True, exist_ok=True)
    soak = _read_soak_state(soak_jsonl)
    st = sup.status()
    tasks = sup.list_tasks()
    agents = sup.list_agents()

    def _atomic_write(name: str, text: str):
        target = shared_dir / name
        tmp = shared_dir / f'{name}.tmp'
        tmp.write_text(text, encoding='utf-8')
        tmp.replace(target)

    _atomic_write('run-manifest.json', json.dumps({
        'shared_soak_id': f"soak-{soak.get('monitor_pid') or 'none'}",
        'candidate_version': '0.23.15',
        'android_candidate_version': '0.2.31-companion/code52',
        'installed_axx_sha256': soak.get('installed_axx_sha256'),
        'installed_backend_sha256': soak.get('installed_backend_sha256'),
        'monitor_pid': soak.get('monitor_pid'),
        'started_at': soak.get('started_at'),
        'target_seconds': int((soak.get('target_hours') or 8) * 3600),
        'authoritative_jsonl': soak.get('soak_jsonl'),
        'stop_marker': soak.get('stop_marker'),
    }, indent=2))
    _atomic_write('heartbeat.json', json.dumps({
        'timestamp': time.time(),
        'soak_active': soak.get('active'),
        'monitor_pid': soak.get('monitor_pid'),
        'samples_count': soak.get('samples_count'),
        'elapsed_s': soak.get('elapsed_s'),
        'cumulative_errors': soak.get('cumulative_errors'),
        'supervisor_heartbeat': st.get('last_supervisor_heartbeat'),
    }, indent=2))
    _atomic_write('agent-status.json', json.dumps({'continuity': st['continuity'], 'agents': agents}, indent=2))
    _atomic_write('task-queue.json', json.dumps({'tasks': tasks}, indent=2))
    _atomic_write('checkpoints.json', json.dumps({
        'checkpoints': [
            {'task_id': t['task_id'], 'state': t['state'], 'assigned_agent': t['assigned_agent'],
             'fencing_token': t['fencing_token'], 'checkpoint_sha256': t['checkpoint_sha256']}
            for t in tasks
        ]
    }, indent=2))
    _atomic_write('soak-status.json', json.dumps(soak, indent=2))
    _atomic_write('phase-results.json', json.dumps({
        'phase': 'running_8h_monitor' if soak.get('active') else ('completed' if soak.get('completed') else 'idle'),
        'elapsed_s': soak.get('elapsed_s'),
        'samples': soak.get('samples_count'),
        'errors': soak.get('cumulative_errors'),
        'pass_declared': bool(soak.get('completed') and soak.get('last_event', {}).get('result') == 'PASS_8H_HOST_MONITOR'),
    }, indent=2))

    # Mirror JSONL samples into metrics.jsonl & metrics.csv
    if soak_jsonl.is_file():
        lines = [ln for ln in soak_jsonl.read_text(encoding='utf-8').splitlines() if ln.strip()]
        _atomic_write('metrics.jsonl', '\n'.join(lines) + '\n')
        csv_rows = ['sample,timestamp,elapsed_s,ok,backend_tcp_ok,mobile_gateway_tcp_ok,cumulative_errors,state_db_bytes,omnis_db_bytes']
        for ln in lines:
            row = json.loads(ln)
            if row.get('event') == 'soak_sample':
                dbs = row.get('database_bytes') or {}
                csv_rows.append(
                    f"{row.get('sample')},{row.get('timestamp')},{round(row.get('elapsed_s', 0), 2)},"
                    f"{row.get('ok')},{row.get('backend_tcp_ok')},{row.get('mobile_gateway_tcp_ok')},"
                    f"{row.get('cumulative_errors')},{dbs.get('state.db', 0)},{dbs.get('omnis_cognitive.db', 0)}"
                )
        _atomic_write('metrics.csv', '\n'.join(csv_rows) + '\n')

    if not (shared_dir / 'incidents.jsonl').exists():
        _atomic_write('incidents.jsonl', '')

    _atomic_write('handoff.md', (
        '# Joint 8-Hour Soak & Project Infinity Handoff\n\n'
        f"- **Active Soak Monitor PID**: `{soak.get('monitor_pid')}` (`active={soak.get('active')}`)\n"
        f"- **Elapsed Seconds**: `{round(float(soak.get('elapsed_s') or 0), 1)} / 28800`\n"
        f"- **Samples**: `{soak.get('samples_count')}` | **Errors**: `{soak.get('cumulative_errors')}`\n"
        f"- **Continuity Mode**: `{st['continuity']['mode']}` (Level {st['continuity']['level']})\n"
        f"- **Authoritative JSONL**: `{soak.get('soak_jsonl')}`\n"
        f"- **Stop Marker**: `{soak.get('stop_marker')}`\n"
    ))
    _atomic_write('SOAK-REPORT.md', (
        '# AXX OMNIS — Shared 8-Hour Acceptance Report (Live Snapshot)\n\n'
        f"- **Status**: `{'IN_PROGRESS' if soak.get('active') else soak.get('last_event', {}).get('result', 'IDLE')}`\n"
        f"- **Installed Host SHA-256**: `{soak.get('installed_axx_sha256')}`\n"
        f"- **Installed Backend SHA-256**: `{soak.get('installed_backend_sha256')}`\n"
        f"- **Samples**: `{soak.get('samples_count')}` | **Elapsed**: `{round(float(soak.get('elapsed_s') or 0) / 60.0, 1)} min`\n"
        f"- **Cumulative Errors**: `{soak.get('cumulative_errors')}`\n"
        f"- **Final Verdict**: `PENDING_8H_COMPLETION` (never declared PASS before 28,800 real seconds)\n"
    ))
    if soak.get('completed'):
        _atomic_write('soak-final-receipt.json', json.dumps(soak.get('last_event'), indent=2))
    return soak


def _probe_and_register_agents(sup: EngineeringSupervisor) -> dict:
    codex = CodexTransportAdapter().probe()
    agy = AntigravityTransportAdapter().probe()
    ollama_local = OllamaLocalProbe.probe()
    sup.register_agent('codex', 'codex_cli', codex['state'], version=codex.get('version'), capabilities=codex.get('capabilities'), detail={'binary': codex.get('binary')})
    sup.register_agent('antigravity', 'antigravity_cli', agy['state'], version=agy.get('version'), capabilities=agy.get('capabilities'), detail={'binary': agy.get('binary')})
    sup.register_agent(
        'ollama_local', 'ollama_local',
        'AVAILABLE' if ollama_local['daemon_running'] else 'OFFLINE',
        version=None,
        capabilities=['local_reasoning_optional'],
        detail=ollama_local,
    )
    return {'codex': codex, 'antigravity': agy, 'ollama_local': ollama_local}


def main() -> int:
    parser = argparse.ArgumentParser(description='AXX Engineering Supervisor CLI (Project Infinity)')
    parser.add_argument('--db', type=Path, default=DEFAULT_DB)
    parser.add_argument('--soak-jsonl', type=Path, default=DEFAULT_SOAK_JSONL)
    parser.add_argument('--shared-soak-dir', type=Path, default=DEFAULT_SHARED_SOAK_DIR)
    parser.add_argument('--views-dir', type=Path, default=DEFAULT_VIEWS_DIR)

    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('probe-agents')
    sub.add_parser('status')
    sub.add_parser('soak-status')
    sub.add_parser('soak-stop')
    sub.add_parser('checkpoints')
    sub.add_parser('export-views')
    sub.add_parser('report')

    p_run = sub.add_parser('run-daemon')
    p_run.add_argument('--interval-seconds', type=float, default=30.0)
    p_run.add_argument('--max-ticks', type=int, default=0, help='0 = run indefinitely until stop marker')

    p_create = sub.add_parser('create-task')
    p_create.add_argument('--task-id', required=True)
    p_create.add_argument('--objective', required=True)
    p_create.add_argument('--priority', type=int, default=50)
    p_create.add_argument('--worktree', default=None)

    p_assign = sub.add_parser('assign')
    p_assign.add_argument('--task-id', required=True)
    p_assign.add_argument('--agent', required=True, choices=['codex', 'antigravity'])

    p_ctrl = sub.add_parser('control')
    p_ctrl.add_argument('--task-id', required=True)
    p_ctrl.add_argument('--action', required=True, choices=['pause', 'resume', 'cancel'])

    p_xfer = sub.add_parser('transfer')
    p_xfer.add_argument('--task-id', required=True)
    p_xfer.add_argument('--reason', default='QUOTA_EXHAUSTED')
    p_xfer.add_argument('--to-agent', required=True, choices=['codex', 'antigravity'])
    p_xfer.add_argument('--workspace', default=str(ROOT))
    p_xfer.add_argument('--base-sha', default='HEAD')

    args = parser.parse_args()
    sup = EngineeringSupervisor(args.db)
    try:
        if args.cmd == 'probe-agents':
            res = _probe_and_register_agents(sup)
            print(json.dumps(res, indent=2))
            return 0
        if args.cmd == 'status':
            _probe_and_register_agents(sup)
            soak = _sync_shared_soak_registry(sup, args.soak_jsonl, args.shared_soak_dir)
            print(json.dumps({'supervisor': sup.status(), 'soak': soak}, indent=2))
            return 0
        if args.cmd == 'soak-status':
            soak = _sync_shared_soak_registry(sup, args.soak_jsonl, args.shared_soak_dir)
            print(json.dumps(soak, indent=2))
            return 0
        if args.cmd == 'soak-stop':
            marker = args.soak_jsonl.with_suffix('.stop')
            marker.write_text(json.dumps({'stop_requested_at': time.time()}), encoding='utf-8')
            print(json.dumps({'ok': True, 'stop_marker_created': str(marker)}))
            return 0
        if args.cmd == 'checkpoints':
            print(json.dumps({'tasks': [
                {'task_id': t['task_id'], 'state': t['state'], 'assigned_agent': t['assigned_agent'],
                 'fencing_token': t['fencing_token'], 'checkpoint_sha256': t['checkpoint_sha256']}
                for t in sup.list_tasks()
            ]}, indent=2))
            return 0
        if args.cmd == 'export-views':
            files = sup.export_shared_views(args.views_dir)
            print(json.dumps({'exported': files}, indent=2))
            return 0
        if args.cmd == 'report':
            _probe_and_register_agents(sup)
            soak = _sync_shared_soak_registry(sup, args.soak_jsonl, args.shared_soak_dir)
            views = sup.export_shared_views(args.views_dir)
            print(json.dumps({'supervisor': sup.status(), 'soak': soak, 'views': views}, indent=2))
            return 0
        if args.cmd == 'create-task':
            task = sup.create_task(args.task_id, args.objective, [{'id': f'req-{args.task_id}', 'kind': 'artifact'}],
                                   priority=args.priority, worktree_path=args.worktree)
            print(json.dumps(task, indent=2))
            return 0
        if args.cmd == 'assign':
            _probe_and_register_agents(sup)
            task = sup.assign_task(args.task_id, args.agent)
            print(json.dumps(task, indent=2))
            return 0
        if args.cmd == 'control':
            task = sup.control_task(args.task_id, args.action)
            print(json.dumps(task, indent=2))
            return 0
        if args.cmd == 'transfer':
            res = sup.failover_task(
                args.task_id,
                failure_state=args.reason,
                target_agent=args.to_agent,
                workspace=args.workspace,
                base_sha=args.base_sha,
                diff_sha256='pending',
                remaining_requirements=[],
                prior_process_stopped=True,
            )
            print(json.dumps(res, indent=2))
            return 0
        if args.cmd == 'run-daemon':
            stop_file = args.db.with_suffix('.stop')
            ticks = 0
            while not stop_file.exists():
                ticks += 1
                _probe_and_register_agents(sup)
                sup.heartbeat(os.getpid(), 'RUNNING', restarts=0)
                _sync_shared_soak_registry(sup, args.soak_jsonl, args.shared_soak_dir)
                sup.export_shared_views(args.views_dir)
                if args.max_ticks > 0 and ticks >= args.max_ticks:
                    break
                time.sleep(max(1.0, args.interval_seconds))
            sup.heartbeat(os.getpid(), 'STOPPED', restarts=0)
            print(json.dumps({'ok': True, 'ticks': ticks, 'stopped': True}))
            return 0
    finally:
        sup.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
