"""Durable 8-hour native host soak harness for AXX OMNIS (for Codex unattended execution).

Monitors the FULL installed native host (Axx.exe + resources/axx-backend.exe +
Mobile Gateway TLS port + native-runtime.json + SQLite growth + CPU/RAM/handles/threads)
without consuming paid cloud credits. Appends durable JSONL telemetry so progress
survives session interruptions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import math
from pathlib import Path
import socket
import sqlite3
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
SHARED_RUN_DIR = ROOT / 'build/omnis/soak-8h'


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


def _atomic(path, text):
    temporary = path.with_name(f'.{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('x', encoding='utf-8', newline='') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_json(directory, name, payload):
    _atomic(directory / name, json.dumps(payload, indent=2, ensure_ascii=False) + '\n')


def _shared_metrics(directory, samples):
    _atomic(directory / 'metrics.jsonl', ''.join(json.dumps(row) + '\n' for row in samples))
    buffer = io.StringIO(newline='')
    fields = ('sample', 'timestamp', 'elapsed_s', 'ok', 'rss_mib', 'cpu_seconds', 'handles', 'threads',
              'state_db_bytes', 'omnis_db_bytes', 'backend_tcp_ok', 'mobile_gateway_tcp_ok', 'cumulative_errors')
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction='ignore')
    writer.writeheader()
    for sample in samples:
        processes = sample['processes']
        writer.writerow({**sample, 'rss_mib': round(sum(row['rss_mb'] for row in processes), 2),
            'cpu_seconds': round(sum(row['cpu_seconds'] for row in processes), 3),
            'handles': sum(row['num_handles'] or 0 for row in processes),
            'threads': sum(row['num_threads'] for row in processes),
            'state_db_bytes': sample['database_bytes']['state.db'],
            'omnis_db_bytes': sample['database_bytes']['omnis_cognitive.db']})
    _atomic(directory / 'metrics.csv', buffer.getvalue())


def _monitor_is_live(manifest):
    import psutil
    try:
        process = psutil.Process(manifest['monitor_pid'])
        if not process.is_running():
            return False
        if 'monitor_birth' in manifest:
            return process.create_time() == manifest['monitor_birth']
        # The shared handoff can predate per-process birth metadata.
        command = process.cmdline()
        return (0 <= manifest['started_at'] - process.create_time() <= 60
                and manifest['authoritative_jsonl'] in command
                and str(Path(__file__).resolve()) in command)
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return False


def _run_exclusively(args, header, axx_exe, backend_exe):
    import msvcrt
    import psutil

    lock_dir = Path(os.environ['LOCALAPPDATA']) / 'AxxSoakControl'
    lock_dir.mkdir(exist_ok=True)
    with (lock_dir / 'native-host.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        for manifest_file in (SHARED_RUN_DIR / 'run-manifest.json',
                              SHARED_RUN_DIR / 'codex-monitor/run-manifest.json'):
            if manifest_file.exists():
                manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
                if _monitor_is_live(manifest):
                    raise RuntimeError('A shared monitor already owns this run. Consult its heartbeat.')
        # Detect a monitor launched before the cross-worktree lock existed.
        for process in psutil.process_iter(['pid', 'cmdline'], ad_value=None):
            command = process.info['cmdline'] or []
            if (process.pid != os.getpid() and len(command) >= 2
                    and Path(command[1]).name.casefold() == Path(__file__).name.casefold()
                    and '--supervise-existing' not in command):
                raise RuntimeError(f'Soak monitor PID {process.pid} already owns the physical host.')
        return monitor(args, header, axx_exe, backend_exe)


def supervise(args):
    import msvcrt
    import psutil
    import subprocess

    directory, journal = args.shared_dir.resolve(), args.supervise_existing.resolve(strict=True)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / '.publisher.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        with journal.open(encoding='utf-8') as stream:
            header = json.loads(stream.readline())
        if (header['event'] != 'soak_started' or header['target_hours'] != 8
                or header['installed_axx_sha256'] != args.expected_host_sha256.lower()
                or header['installed_backend_sha256'] != args.expected_backend_sha256.lower()):
            raise ValueError('Existing journal has a different duration or candidate')
        manifest_file = directory / 'run-manifest.json'
        if manifest_file.exists():
            manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
            source = manifest.get('source_journal', manifest.get('authoritative_jsonl'))
            if source != str(journal) or manifest['monitor_pid'] != header['monitor_pid']:
                raise ValueError('Existing shared directory belongs to a different monitor')
            if 'monitor_birth' not in manifest and _monitor_is_live(manifest):
                manifest = {**header, **manifest, 'source_journal': str(journal),
                            'monitor_birth': psutil.Process(header['monitor_pid']).create_time()}
        else:
            proc = psutil.Process(header['monitor_pid'])
            command = proc.cmdline()
            if str(journal) not in command or str(Path(__file__).resolve()) not in command:
                raise ValueError('Monitor PID does not own the specified journal')
            manifest = {**header, 'monitor_birth': proc.create_time(), 'source_journal': str(journal),
                'candidate_revision': subprocess.check_output(
                    ['git', 'rev-parse', args.candidate_revision + '^{commit}'], cwd=ROOT, text=True).strip(),
                'restart_limit': 0, 'publisher_role': 'read_only_projection'}
            _save_json(directory, 'run-manifest.json', manifest)
        return _publish_run(directory, journal, manifest)


def _publish_run(directory, journal, manifest):
    while True:
        with journal.open(encoding='utf-8') as stream:
            records = [json.loads(line) for line in stream if line.endswith('\n')]
        samples = [row for row in records if row['event'] == 'soak_sample']
        terminal = next((row for row in reversed(records) if row['event'] == 'soak_completed'), None)
        now = time.time()
        last = samples[-1] if samples else records[0]
        live = _monitor_is_live(manifest)
        if not terminal and not live:
            # Re-read after process exit so a terminal record written concurrently wins.
            with journal.open(encoding='utf-8') as stream:
                terminal = next((row for row in reversed([json.loads(line) for line in stream if line.endswith('\n')])
                                 if row['event'] == 'soak_completed'), None)
        age = max(0, now - last['timestamp'])
        state = 'MONITOR_FINISHED' if terminal else 'INTERRUPTED' if not live else 'HEARTBEAT_STALE' if age > 130 else 'RUNNING'
        snapshot = {'state': state, 'monitor_pid': manifest['monitor_pid'], 'publisher_pid': os.getpid(),
            'updated_at': now, 'sample': last.get('sample', 0), 'heartbeat_age_s': round(age, 2),
            'sample_timestamp': last['timestamp'], 'elapsed_s': last.get('elapsed_s', 0),
            'cumulative_errors': last.get('cumulative_errors', 0), 'functional_acceptance': 'PENDING'}
        _shared_metrics(directory, samples)
        incidents = [{'event': 'sample_failed', 'sample': s['sample'], 'timestamp': s['timestamp']}
                     for s in samples if not s['ok']]
        if state in ('INTERRUPTED', 'HEARTBEAT_STALE'):
            incidents.append({'event': state.lower(), 'sample': snapshot['sample'], 'last_sample_timestamp': last['timestamp']})
        _atomic(directory / 'incidents.jsonl', ''.join(json.dumps(row) + '\n' for row in incidents))
        _save_json(directory, 'phase-results.json', {'native_host_monitor': terminal or state,
            'functional_scenarios': 'PENDING', 'gpu': 'NOT_MEASURED', 'paid_calls_by_monitor': 0})
        _save_json(directory, 'heartbeat.json', snapshot)
        _save_json(directory, 'soak-status.json', snapshot)
        if terminal or not live:
            _save_json(directory, 'soak-final-receipt.json', {'result': 'JOINT_ACCEPTANCE_INCOMPLETE',
                'monitor': terminal, 'status': snapshot, 'candidate': manifest})
            _atomic(directory / 'SOAK-REPORT.md', '# Ensayo OMNIS\n\n'
                f'Estado del monitor: {state}. Muestras: {snapshot["sample"]}.\n\n'
                'La aceptación funcional conjunta permanece pendiente.\n')
            return 0 if terminal and terminal['result'] == 'PASS_8H_HOST_MONITOR' else 1
        time.sleep(10)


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
    parser.add_argument('--supervise-existing', type=Path)
    parser.add_argument('--shared-dir', type=Path, default=SHARED_RUN_DIR / 'codex-monitor')
    parser.add_argument('--candidate-revision')
    args = parser.parse_args()
    if args.supervise_existing:
        if not args.candidate_revision or len(args.candidate_revision) not in (7, 40) or any(
                char not in '0123456789abcdef' for char in args.candidate_revision):
            parser.error('Supervision requires an exact candidate Git revision')
        return supervise(args)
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
    return _run_exclusively(args, header, axx_exe, backend_exe)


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
