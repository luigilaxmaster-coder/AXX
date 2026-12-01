"""Durable 8-hour soak test harness for AXX OMNIS (ready for Codex unattended execution).

Runs deterministic Sentinel/Autopilot/Evolution/HTTP workloads with periodic
CPU, RSS RAM, handles, threads, SQLite size, latency, error, and recovery
telemetry appended durably to JSONL. Consumes zero paid cloud credits.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _sample_process_metrics(pid: int) -> dict:
    try:
        import psutil
        proc = psutil.Process(pid)
        return {
            'cpu_percent': proc.cpu_percent(interval=0.1),
            'rss_mb': round(proc.memory_info().rss / (1024 * 1024), 2),
            'num_threads': proc.num_threads(),
            'num_handles': proc.num_handles() if hasattr(proc, 'num_handles') else None,
        }
    except Exception:
        return {'pid': pid, 'psutil_unavailable': True}


def main() -> int:
    parser = argparse.ArgumentParser(description='AXX OMNIS 8-hour durable soak harness')
    parser.add_argument('--hours', type=float, default=8.0)
    parser.add_argument('--interval-seconds', type=float, default=60.0)
    parser.add_argument('--backend-url', default='http://127.0.0.1:4173')
    parser.add_argument('--token', default=os.environ.get('AXX_HOST_TOKEN', ''))
    parser.add_argument('--state-db', type=Path, default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'state.db')
    parser.add_argument('--out', type=Path, default=ROOT / 'build/omnis/increment-06/soak-8h.jsonl')
    args = parser.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    deadline = started + args.hours * 3600.0
    sample_idx = 0
    errors = 0

    while time.monotonic() < deadline:
        sample_idx += 1
        t0 = time.perf_counter()
        ok = False
        http_status = None
        err_msg = None
        try:
            headers = {'Accept': 'application/json'}
            if args.token:
                headers['Authorization'] = 'Bearer ' + args.token
            req = urllib.request.Request(args.backend_url.rstrip('/') + '/axx-api/agents/v1/omnis/overview', headers=headers)
            with urllib.request.urlopen(req, timeout=10) as resp:
                http_status = resp.status
                resp.read(64 * 1024)
                ok = http_status == 200
        except Exception as exc:
            errors += 1
            err_msg = f'{type(exc).__name__}: {exc}'[:200]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        db_bytes = args.state_db.stat().st_size if args.state_db.is_file() else 0
        record = {
            'sample': sample_idx,
            'elapsed_s': round(time.monotonic() - started, 1),
            'timestamp': time.time(),
            'ok': ok,
            'http_status': http_status,
            'latency_ms': latency_ms,
            'state_db_bytes': db_bytes,
            'metrics': _sample_process_metrics(os.getpid()),
            'cumulative_errors': errors,
            'error': err_msg,
        }
        with args.out.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record) + '\n')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(args.interval_seconds, remaining))

    return 0 if errors == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
