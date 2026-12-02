"""Durable 8-hour native host soak harness for AXX OMNIS (for Codex unattended execution).

Monitors the FULL installed native host (Axx.exe + resources/axx-backend.exe +
Mobile Gateway TLS port + native-runtime.json + SQLite growth + CPU/RAM/handles/threads)
without consuming paid cloud credits. Appends durable JSONL telemetry so progress
survives session interruptions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import math
from pathlib import Path
import socket
import sqlite3
import time

ROOT = Path(__file__).resolve().parents[1]


def _find_installed_processes(host_pid, axx_exe, backend_exe):
    import psutil

    out = []
    try:
        host = psutil.Process(host_pid)
        if Path(host.exe()).resolve() != axx_exe.resolve():
            return out
        processes = [host, *host.children(recursive=True)]
    except (psutil.Error, OSError):
        return out
    for proc in processes:
        try:
            path = Path(proc.exe()).resolve()
            role = 'host' if proc.pid == host_pid else 'backend' if path == backend_exe.resolve() else None
            if role is None and path.name.lower() != 'msedgewebview2.exe':
                continue
            with proc.oneshot():
                cpu = proc.cpu_times()
                out.append({
                    'pid': proc.pid, 'role': role or 'webview', 'birth': proc.create_time(),
                    'cpu_seconds': round(cpu.user + cpu.system, 3),
                    'rss_mb': round(proc.memory_info().rss / (1024 * 1024), 2),
                    'num_threads': proc.num_threads(),
                    'num_handles': proc.num_handles() if hasattr(proc, 'num_handles') else None,
                })
        except (psutil.Error, OSError):
            continue
    return out


def _database_check(path):
    if not path.is_file():
        return False
    try:
        with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5) as db:
            return db.execute('PRAGMA quick_check').fetchall() == [('ok',)]
    except sqlite3.Error:
        return False


def _write(stream, record):
    stream.write(json.dumps(record, allow_nan=False) + '\n')
    stream.flush()
    os.fsync(stream.fileno())


def verdict(hours, elapsed, errors, stopped):
    if stopped or hours <= 0 or elapsed < hours * 3600 or errors:
        return 'FAIL_OR_INCOMPLETE'
    return 'PASS_8H_HOST_MONITOR' if hours >= 8 else 'PASS_SHORT_HOST_MONITOR'


def _tcp_listening(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description='AXX OMNIS 8-hour installed native host soak harness')
    parser.add_argument('--hours', type=float, default=8.0)
    parser.add_argument('--interval-seconds', type=float, default=60.0)
    parser.add_argument('--installed-dir', type=Path, default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Axx')
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx')
    parser.add_argument('--mobile-host', default='192.168.7.218')
    parser.add_argument('--mobile-port', type=int, default=51598)
    parser.add_argument('--out', type=Path, default=ROOT / 'build/omnis/increment-07/soak-8h-native.jsonl')
    parser.add_argument('--expected-host-sha256', required=True)
    parser.add_argument('--expected-backend-sha256', required=True)
    args = parser.parse_args()
    if (not math.isfinite(args.hours) or not 0 < args.hours <= 24
            or not math.isfinite(args.interval_seconds) or not 1 <= args.interval_seconds <= 300):
        parser.error('Invalid duration or sampling interval')

    args.out.parent.mkdir(parents=True, exist_ok=True)
    axx_exe = args.installed_dir / 'Axx.exe'
    backend_exe = args.installed_dir / 'resources' / 'axx-backend.exe'
    header = {
        'event': 'soak_started',
        'timestamp': time.time(),
        'target_hours': args.hours,
        'installed_axx_sha256': hashlib.sha256(axx_exe.read_bytes()).hexdigest() if axx_exe.is_file() else None,
        'installed_backend_sha256': hashlib.sha256(backend_exe.read_bytes()).hexdigest() if backend_exe.is_file() else None,
        'paid_inference_calls': 0,
        'monitor_pid': os.getpid(),
    }
    if (header['installed_axx_sha256'] != args.expected_host_sha256.lower()
            or header['installed_backend_sha256'] != args.expected_backend_sha256.lower()):
        parser.exit(2, 'Installed candidate does not match both expected hashes.\n')
    return monitor(args, header, axx_exe, backend_exe)


def monitor(args, header, axx_exe, backend_exe):
    import psutil

    started = time.monotonic()
    deadline = started + args.hours * 3600.0
    sample_idx = 0
    errors = 0
    runtime_json = args.data_dir / 'logs' / 'native-runtime.json'
    state_db = args.data_dir / 'state.db'
    omnis_db = args.data_dir / 'evolution3' / 'omnis_cognitive.db'
    stop = args.out.with_suffix('.stop')
    if stop.exists():
        raise ValueError('Use a new evidence path with no stop marker')
    databases = (state_db, omnis_db)
    identity, last_time = None, None

    with args.out.open('x', encoding='utf-8') as stream:
        header['database_checks'] = {p.name: _database_check(p) for p in databases}
        errors += sum(not valid for valid in header['database_checks'].values())
        _write(stream, header)
        while True:
            sample_started = time.monotonic()
            sample_idx += 1
            try:
                metadata = json.loads(runtime_json.read_text(encoding='utf-8'))
                host_pid, backend_port = metadata['pid'], metadata['backendPort']
                valid = (type(host_pid) is int and type(backend_port) is int and 0 < backend_port < 65536
                         and metadata['backendReady'] is True
                         and Path(metadata['executable']).resolve() == axx_exe.resolve()
                         and Path(metadata['dataDirectory']).resolve() == args.data_dir.resolve())
            except (OSError, ValueError, TypeError, KeyError):
                valid = False
            procs = _find_installed_processes(host_pid, axx_exe, backend_exe) if valid else []
            host = next((p for p in procs if p['role'] == 'host'), None)
            backend_pids = {p['pid'] for p in procs if p['role'] == 'backend'}
            listeners = {(c.laddr.ip, c.laddr.port): c.pid for c in psutil.net_connections(kind='tcp')
                         if c.status == psutil.CONN_LISTEN and c.pid in backend_pids}
            owner = listeners.get(('127.0.0.1', backend_port)) if valid else None
            backend = next((p for p in procs if p['pid'] == owner), None)
            current_identity = ((host['pid'], host['birth'], backend['pid'], backend['birth'], metadata.get('backendInstance'))
                                if host and backend else None)
            if identity is None:
                identity = current_identity
            backend_tcp = bool(backend and _tcp_listening('127.0.0.1', backend_port))
            mobile_tcp = ((args.mobile_host, args.mobile_port) in listeners or ('0.0.0.0', args.mobile_port) in listeners)
            mobile_tcp = mobile_tcp and _tcp_listening(args.mobile_host, args.mobile_port)
            stamp = time.time()
            gap = None if last_time is None else stamp - last_time
            last_time = stamp
            ok = bool(current_identity is not None and current_identity == identity and backend_tcp and mobile_tcp
                      and (gap is None or 0 < gap <= args.interval_seconds * 2 + 10))
            errors += not ok
            _write(stream, {
                'event': 'soak_sample', 'sample': sample_idx, 'timestamp': stamp,
                'elapsed_s': time.monotonic() - started, 'gap_s': gap, 'ok': ok,
                'identity': current_identity, 'backend_tcp_ok': backend_tcp,
                'mobile_gateway_tcp_ok': mobile_tcp, 'processes': procs,
                'database_bytes': {p.name: p.stat().st_size if p.is_file() else None for p in databases},
                'cumulative_errors': errors,
            })
            if stop.exists() or time.monotonic() >= deadline:
                break
            while not stop.exists() and time.monotonic() < min(deadline, sample_started + args.interval_seconds):
                time.sleep(min(1, max(0, min(deadline, sample_started + args.interval_seconds) - time.monotonic())))
        final_checks = {p.name: _database_check(p) for p in databases}
        errors += sum(not valid for valid in final_checks.values())
        elapsed = time.monotonic() - started
        summary = {
            'event': 'soak_completed', 'timestamp': time.time(), 'elapsed_hours': elapsed / 3600,
            'samples': sample_idx, 'cumulative_errors': errors, 'database_checks': final_checks,
            'stop_requested': stop.exists(),
            'result': verdict(args.hours, elapsed, errors, stop.exists()),
        }
        _write(stream, summary)
    print(json.dumps(summary, indent=2))
    return 0 if summary['result'].startswith('PASS_') else 1


if __name__ == '__main__':
    raise SystemExit(main())
