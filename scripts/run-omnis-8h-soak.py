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
from pathlib import Path
import socket
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def _find_installed_processes(installed_dir: Path) -> list[dict]:
    try:
        import psutil
    except ImportError:
        return [{'error': 'psutil_not_installed'}]
    out = []
    prefix = str(installed_dir.resolve()).lower()
    for proc in psutil.process_iter(['pid', 'name', 'exe', 'num_threads']):
        try:
            exe = (proc.info.get('exe') or '').lower()
            if exe.startswith(prefix):
                mi = proc.memory_info()
                out.append({
                    'pid': proc.info['pid'],
                    'name': proc.info['name'],
                    'cpu_percent': proc.cpu_percent(interval=0.1),
                    'rss_mb': round(mi.rss / (1024 * 1024), 2),
                    'num_threads': proc.info['num_threads'],
                    'num_handles': proc.num_handles() if hasattr(proc, 'num_handles') else None,
                })
        except Exception:
            continue
    return out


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
    args = parser.parse_args()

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
    }
    with args.out.open('a', encoding='utf-8') as f:
        f.write(json.dumps(header) + '\n')

    started = time.monotonic()
    deadline = started + args.hours * 3600.0
    sample_idx = 0
    errors = 0
    runtime_json = args.data_dir / 'logs' / 'native-runtime.json'
    state_db = args.data_dir / 'state.db'
    omnis_db = args.data_dir / 'evolution3' / 'omnis_cognitive.db'

    while time.monotonic() < deadline:
        sample_idx += 1
        procs = _find_installed_processes(args.installed_dir)
        host_alive = any((p.get('name') or '').lower() == 'axx.exe' for p in procs)
        backend_alive = any((p.get('name') or '').lower() == 'axx-backend.exe' for p in procs)
        rt_meta = {}
        if runtime_json.is_file():
            try:
                rt_meta = json.loads(runtime_json.read_text(encoding='utf-8'))
            except Exception:
                rt_meta = {'parse_error': True}
        backend_port = int(rt_meta.get('backendPort', 0) or 0)
        backend_tcp = _tcp_listening('127.0.0.1', backend_port) if backend_port > 0 else False
        mobile_tcp = _tcp_listening(args.mobile_host, args.mobile_port)

        ok = host_alive and backend_alive and backend_tcp
        if not ok:
            errors += 1

        record = {
            'event': 'soak_sample',
            'sample': sample_idx,
            'elapsed_s': round(time.monotonic() - started, 1),
            'timestamp': time.time(),
            'ok': ok,
            'host_alive': host_alive,
            'backend_alive': backend_alive,
            'backend_port': backend_port,
            'backend_tcp_ok': backend_tcp,
            'mobile_gateway_tcp_ok': mobile_tcp,
            'window_visible': rt_meta.get('windowVisible'),
            'state_db_bytes': state_db.stat().st_size if state_db.is_file() else 0,
            'omnis_db_bytes': omnis_db.stat().st_size if omnis_db.is_file() else 0,
            'processes': procs,
            'cumulative_errors': errors,
        }
        with args.out.open('a', encoding='utf-8') as f:
            f.write(json.dumps(record) + '\n')
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(args.interval_seconds, remaining))

    summary = {
        'event': 'soak_completed',
        'timestamp': time.time(),
        'elapsed_hours': round((time.monotonic() - started) / 3600.0, 4),
        'samples': sample_idx,
        'cumulative_errors': errors,
        'result': 'PASS_8H_SOAK' if (errors == 0 and (time.monotonic() - started) >= args.hours * 3600.0 - 5) else 'FAIL_OR_INCOMPLETE',
    }
    with args.out.open('a', encoding='utf-8') as f:
        f.write(json.dumps(summary) + '\n')
    print(json.dumps(summary, indent=2))
    return 0 if summary['result'] == 'PASS_8H_SOAK' else 1


if __name__ == '__main__':
    raise SystemExit(main())
