"""Read-only Windows latency probe for app inventory and UI Automation.

The probe separates in-memory inventory hits, explicit Get-StartApps refresh,
resident UIA reads, and a fixed benign PowerShell process-start command. It
never accepts command text and emits no application names, window titles, or
control labels. UIA inspection is run only when the caller supplies one window
handle and PID.

Example (choose a non-sensitive window first):
    python scripts/bench_windows_latency.py --window-id 12345 --pid 6789 --output build/dive/windows-latency.json
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.actions import uia_resident_pool, windows_apps


def _percentiles(values: list[float]) -> dict[str, object]:
    """Return nearest-rank latency percentiles and disclose tail resolution."""
    if not values:
        return {'samples': 0, 'p50_ms': None, 'p95_ms': None, 'p99_ms': None,
                'p99_resolution': 'no_successful_samples'}
    ordered = sorted(values)

    def nearest_rank(percentile: float) -> float:
        index = max(0, math.ceil(percentile * len(ordered)) - 1)
        return round(ordered[index], 3)

    return {
        'samples': len(ordered),
        'p50_ms': nearest_rank(0.50),
        'p95_ms': nearest_rank(0.95),
        'p99_ms': nearest_rank(0.99),
        'p99_resolution': 'tail_diagnostic_only_under_100_samples' if len(ordered) < 100 else 'nearest_rank_100_plus_samples',
    }


def _measure(label: str, runs: int, operation: Callable[[], object]) -> dict[str, object]:
    values: list[float] = []
    failures: dict[str, int] = {}
    for _ in range(runs):
        started = time.perf_counter()
        try:
            operation()
        except Exception as exc:  # The report intentionally omits exception text and app data.
            key = type(exc).__name__[:80]
            failures[key] = failures.get(key, 0) + 1
        else:
            values.append((time.perf_counter() - started) * 1000.0)
    return {
        'stage': label,
        **_percentiles(values),
        'attempts': runs,
        'failures_by_type': failures,
        'status': 'MEASURED' if values else 'FAILED_NO_SAMPLES',
    }


def _fixed_powershell_start() -> None:
    """Time one fresh process with a constant no-op; never accepts user source."""
    executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not executable.is_file():
        raise FileNotFoundError('Windows PowerShell executable unavailable')
    env_names = {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'PROGRAMDATA', 'PSMODULEPATH'}
    env = {key: value for key, value in os.environ.items() if key.upper() in env_names}
    result = subprocess.run(
        [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', "[Console]::Out.Write('ready')"],
        capture_output=True,
        timeout=10,
        env=env,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if result.returncode != 0 or result.stdout.strip() != b'ready':
        raise RuntimeError('Fixed PowerShell process-start probe failed')


def _refresh_startapps_inventory() -> None:
    """Measure a fresh fixed Get-StartApps query without retaining its data.

    The app inventory wrapper serves stale cache when a refresh fails. Calling
    it directly therefore measures a cache return in that failure case, not
    the native Windows query this stage claims to time.
    """
    executable = Path(os.environ.get('SystemRoot', r'C:\\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not executable.is_file():
        raise FileNotFoundError('Windows PowerShell executable unavailable')
    env = os.environ.copy()
    env.pop('LOCALAPPDATA', None)
    script = "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); $ErrorActionPreference='Stop'; @(Get-StartApps | Select-Object Name,AppID) | ConvertTo-Json -Compress"
    result = subprocess.run(
        [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
        capture_output=True,
        timeout=12,
        env=env,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if result.returncode != 0:
        raise RuntimeError('Fixed Get-StartApps query failed')
    try:
        rows = json.loads(result.stdout.decode('utf-8-sig'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError('Fixed Get-StartApps query returned invalid JSON') from exc
    if not isinstance(rows, list) or len(rows) > 10000:
        raise RuntimeError('Fixed Get-StartApps query returned an invalid inventory')
    del rows


def run_probe(*, runs: int = 30, refresh_runs: int = 10,
              window_id: int | None = None, pid: int | None = None) -> dict[str, object]:
    if os.name != 'nt':
        return {
            'schema': 'axx.windows_latency_probe.v1',
            'classification': 'UNSUPPORTED_NON_WINDOWS',
            'timestamp_utc': datetime.now(timezone.utc).isoformat(),
            'stages': [],
        }
    if type(runs) is not int or not 3 <= runs <= 500:
        raise ValueError('runs must be an integer from 3 through 500')
    if type(refresh_runs) is not int or not 3 <= refresh_runs <= 100:
        raise ValueError('refresh_runs must be an integer from 3 through 100')
    if (window_id is None) != (pid is None):
        raise ValueError('window_id and pid must be supplied together')
    if window_id is not None and (type(window_id) is not int or window_id <= 0 or type(pid) is not int or pid <= 0):
        raise ValueError('window_id and pid must be positive integers')

    stages: list[dict[str, object]] = []
    # Prime the in-memory cache outside the timed cache-hit series.
    try:
        windows_apps.installed_apps(refresh=True)
    except Exception as exc:
        stages.append({'stage': 'installed_apps_cache_hit', 'status': 'BLOCKED_CACHE_PRIME_FAILED',
                       'error_type': type(exc).__name__})
    else:
        stages.append(_measure('installed_apps_cache_hit', runs,
                               lambda: windows_apps.installed_apps(refresh=False)))

    # Query the fixed Windows inventory command directly. The wrapper's stale
    # cache fallback would otherwise make failed refreshes appear near-zero.
    stages.append(_measure('installed_apps_refresh_get_startapps', refresh_runs,
                           _refresh_startapps_inventory))

    stages.append(_measure('fresh_powershell_fixed_noop_process', refresh_runs, _fixed_powershell_start))

    if window_id is None:
        stages.append({'stage': 'resident_uia_inspect', 'status': 'NOT_RUN_REQUIRES_EXPLICIT_WINDOW_AND_PID',
                       'samples': 0, 'p50_ms': None, 'p95_ms': None, 'p99_ms': None})
    else:
        reader = uia_resident_pool.ResidentUIAPool(max_workers=1)
        try:
            # Discard the first operation's data; report startup separately from warm reads.
            first_started = time.perf_counter()
            first = reader.execute({'operation': 'inspect', 'window_id': window_id, 'pid': pid}, timeout_s=10)
            startup_ms = round((time.perf_counter() - first_started) * 1000.0, 3)
            if not isinstance(first, dict) or first.get('success') is not True:
                raise RuntimeError('Resident UIA warmup failed')
            del first

            def inspect_target() -> None:
                result = reader.execute({'operation': 'inspect', 'window_id': window_id, 'pid': pid}, timeout_s=10)
                if not isinstance(result, dict) or result.get('success') is not True:
                    raise RuntimeError('Resident UIA read failed')
                # Do not persist or print control names or values.
                del result

            stage = _measure('resident_uia_inspect_warm', runs, inspect_target)
            stage['first_inspect_including_worker_startup_ms'] = startup_ms
            stage['window_identity_written_to_report'] = False
            stages.append(stage)
        except Exception as exc:
            stages.append({'stage': 'resident_uia_inspect', 'status': 'FAILED_SETUP',
                           'error_type': type(exc).__name__, 'window_identity_written_to_report': False})
        finally:
            reader.shutdown()

    return {
        'schema': 'axx.windows_latency_probe.v1',
        'classification': 'NATIVE_READ_ONLY_STAGE_PROBE',
        'timestamp_utc': datetime.now(timezone.utc).isoformat(),
        'host': {'os': platform.platform(), 'python': platform.python_version()},
        'inputs': {'inventory_cache_runs': runs, 'refresh_and_process_runs': refresh_runs,
                   'uia_target_explicitly_supplied': window_id is not None},
        'scope': 'Measurements are local native probe results; they do not establish user-facing end-to-end or physical voice latency.',
        'stages': stages,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=int, default=30, help='cache-hit and warm UIA samples (3–500)')
    parser.add_argument('--refresh-runs', type=int, default=10, help='full inventory and fresh PowerShell samples (3–100)')
    parser.add_argument('--window-id', type=int, help='explicit non-sensitive target HWND for read-only UIA inspection')
    parser.add_argument('--pid', type=int, help='PID corresponding to --window-id')
    parser.add_argument('--output', type=Path, help='optional JSON report path')
    args = parser.parse_args(argv)
    report = run_probe(runs=args.runs, refresh_runs=args.refresh_runs,
                       window_id=args.window_id, pid=args.pid)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + '\n', encoding='utf-8')
    print(rendered)
    return 0 if report['classification'] != 'UNSUPPORTED_NON_WINDOWS' else 2


if __name__ == '__main__':
    raise SystemExit(main())
