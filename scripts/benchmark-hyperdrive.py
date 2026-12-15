"""Measure local, reversible commands and journal recovery, without observing the owner's desktop."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService


def percentiles(values):
    ordered = sorted(values)
    return {f'p{p}': round(ordered[math.ceil(p / 100 * len(ordered)) - 1], 3) for p in (50, 95, 99)}


def benchmark(count):
    timings = {key: [] for key in ('prepare', 'execute_with_receipt', 'total_with_readback', 'cancel_prepared', 'replay')}
    process = psutil.Process()
    rss = [process.memory_info().rss]
    start_cpu, start_wall = time.process_time(), time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='axx-bench-') as temp:
        root = Path(temp)
        files, db = root / 'files', root / 'state.db'
        identities = {}
        with ActionExecutor(db, files) as executor:
            commands = CommandService(executor)
            try:
                for index in range(count):
                    name = f'entrada-{index}.txt'
                    content = f'Prueba local {index} · Axx\n' * (1 + index % 10)
                    op = f'write-{index}'
                    before = time.perf_counter()
                    prepared = commands.prepare('axx.artifact.write', {'path': name, 'content': content},
                                                operation_id=op, command_mode='ask')
                    admitted = time.perf_counter()
                    if prepared.get('state') != 'awaiting_approval' or (files / name).exists():
                        raise RuntimeError('Unexpected effect before approval')
                    result = commands.execute(op, approved=True)
                    returned = time.perf_counter()
                    path = files / name
                    actual = path.read_bytes()
                    if (result.get('state') != 'succeeded' or result.get('postconditions_passed') is not True
                            or result.get('model_calls_used') != 0 or actual != content.encode()
                            or hashlib.sha256(actual).hexdigest() != result['evidence']['sha256']):
                        raise RuntimeError('Independent readback failed')
                    identities[op] = (path, path.stat().st_mtime_ns, actual)
                    timings['total_with_readback'].append((time.perf_counter() - before) * 1000)
                    timings['prepare'].append((admitted - before) * 1000)
                    timings['execute_with_receipt'].append((returned - admitted) * 1000)
                    cancelled = f'stop-{index}'
                    commands.prepare('axx.artifact.write', {'path': cancelled + '.txt', 'content': content},
                                     operation_id=cancelled, command_mode='ask')
                    start = time.perf_counter()
                    receipt = commands.cancel(cancelled)
                    timings['cancel_prepared'].append((time.perf_counter() - start) * 1000)
                    if (receipt.get('state') != 'cancelled' or commands.execute(cancelled, approved=True)['state'] != 'cancelled'
                            or (files / (cancelled + '.txt')).exists()):
                        raise RuntimeError('Cancelled operation was admitted')
                    rss.append(process.memory_info().rss)
            finally:
                commands.close()
        with ActionExecutor(db, files) as executor:
            commands = CommandService(executor)
            try:
                for op, (path, mtime, data) in identities.items():
                    start = time.perf_counter()
                    receipt = commands.execute(op, approved=True)
                    timings['replay'].append((time.perf_counter() - start) * 1000)
                    if (not receipt.get('replayed') or receipt['state'] != 'succeeded'
                            or path.stat().st_mtime_ns != mtime or path.read_bytes() != data):
                        raise RuntimeError('Replay did not preserve original output')
                if len(executor.list_operations(limit=2 * count)) != count:
                    raise RuntimeError('Unexpected operation count after reopening the journal')
            finally:
                commands.close()
    return {'scope': 'temporary_files_command_service', 'per_case_count': count, 'model_calls': 0,
            'wall_s': round(time.perf_counter() - start_wall, 3), 'process_cpu_s': round(time.process_time() - start_cpu, 3),
            'max_sampled_rss_mib': round(max(rss) / 2**20, 2), 'gpu': None, 'vram': None,
            'timings_ms': {key: percentiles(values) for key, values in timings.items()},
            'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.count <= 500:
        parser.error('count must be between 1 and 500')
    print(json.dumps(benchmark(args.count), indent=2))
