"""Bounded Sustained Functional Endurance & Memory/DB Integrity Benchmark for AXX Nexus."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 3)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds', type=float, default=60.0)
    parser.add_argument('--output', type=Path, default=ROOT / 'build' / 'endurance' / 'endurance-report.json')
    args = parser.parse_args()

    proc = psutil.Process(os.getpid())
    rss_start_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    latencies_ms: list[float] = []
    iterations = 0
    errors: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        rt = EvolutionHttpRuntime(work / 'endurance.db', storage_dir=work / 'evo')
        rt.nexus.competitive.allowed_roots = [work, rt.base_dir]
        # Register initial schema & mesh device for continuous churn
        rt.governance.register_schema(
            schema_id='endurance.event',
            version=1,
            required_fields=['seq', 'kind'],
            field_types={'seq': 'int', 'kind': 'str'},
        )
        rt.remote.register_paired_device(
            device_id='endurance-phone',
            device_token='endurance-secret-token-1234',
            granted_scopes=['companion.read'],
        )
        t_start = time.monotonic()
        deadline = t_start + max(5.0, args.seconds)

        try:
            while time.monotonic() < deadline:
                iterations += 1
                it0 = time.monotonic()
                try:
                    # 1. Cognitive intent compile & governance probe
                    rt.nexus.compile_intent(f'Investiga datos locales y genera resumen #{iterations}', mode='query')
                    rt.governance.validate_schema_payload('endurance.event', 1, {'seq': iterations, 'kind': 'tick'})
                    rt.governance.blackboard_put(
                        key='endurance/counter',
                        value={'seq': iterations},
                        owner_agent='axx-ops',
                        grant_scope='scope.endurance',
                        expected_revision=iterations - 1,
                    )
                    rt.governance.record_health_probe(capability_id='endurance.loop', ok=True, latency_ms=1.0)
                    rt.remote.heartbeat(device_id='endurance-phone', presented_token='endurance-secret-token-1234', epoch=1)
                    if iterations % 25 == 0:
                        doc_out = work / f'report-{iterations}.md'
                        rt.nexus.competitive.create_and_verify_document(
                            output_path=doc_out,
                            kind='md',
                            title=f'Endurance {iterations}',
                            sections=[f'Iteration {iterations} verified.'],
                        )
                except Exception as exc:
                    errors.append(f'iter={iterations}: {exc}')
                    break
                latencies_ms.append((time.monotonic() - it0) * 1000.0)
        finally:
            rt.close()

        # Verify SQLite WAL integrity after sustained writes
        db_file = work / 'evo' / 'omnis_cognitive.db'
        conn = sqlite3.connect(str(db_file))
        integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
        conn.close()
        db_size_kb = round(db_file.stat().st_size / 1024.0, 2)

    rss_end_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    rss_delta_mb = round(rss_end_mb - rss_start_mb, 2)
    lat_sorted = sorted(latencies_ms)
    elapsed_s = round(time.monotonic() - t_start, 2)

    report = {
        'mode': 'bounded_automated_functional_endurance',
        'note': f'Automated {elapsed_s}s sustained workload ({iterations} mixed DB/CAS/cognitive cycles); does not replace multi-hour human 2h/8h GUI soak.',
        'duration_seconds': elapsed_s,
        'iterations': iterations,
        'ops_per_second': round(iterations / max(0.01, elapsed_s), 2),
        'rss_start_mb': rss_start_mb,
        'rss_end_mb': rss_end_mb,
        'rss_delta_mb': rss_delta_mb,
        'latency_p50_ms': percentile(lat_sorted, 50.0),
        'latency_p95_ms': percentile(lat_sorted, 95.0),
        'latency_p99_ms': percentile(lat_sorted, 99.0),
        'sqlite_integrity': integrity,
        'sqlite_db_kb': db_size_kb,
        'errors': errors,
        'passed': not errors and integrity == 'ok' and rss_delta_mb < 80.0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
