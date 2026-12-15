"""Real Windows native performance benchmark for AXX HYPERDRIVE (G1-G4).

Uses temporary Win32 fixture windows and temporary SQLite state; never touches
the user's personal applications or files. Reports exact hardware identity.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.actions import windows_automation as uia
from backend.actions.command_language import LocalFollowUpState, resolve_zero_inference_intent
from backend.actions.executor import ActionExecutor
from backend.actions.native_capture import capture_region_image, capture_window_fast, release_thread_cache
from backend.actions.verification_engine import VERDICT_CONFIRMED, VerificationEngine
from backend.commands import CommandService
from backend.mobile.windows_input import WindowsInput


def percentiles(values):
    ordered = sorted(values)
    return {f'p{p}': round(ordered[math.ceil(p / 100 * len(ordered)) - 1], 3) for p in (50, 95, 99)}


def _spawn_fixture():
    fixture_script = ROOT / 'backend' / 'tests' / 'win32_button_fixture.py'
    proc = subprocess.Popen(
        [sys.executable, str(fixture_script), '--choice'],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        for row in uia.list_windows():
            if row['pid'] == proc.pid and 'AXX Act native fixture' in row['title']:
                return proc, row
        time.sleep(0.05)
    proc.kill()
    raise RuntimeError('Win32 fixture window did not appear in time')


def run_benchmark(iterations: int = 20) -> dict:
    process = psutil.Process()
    start_cpu, start_wall = time.process_time(), time.perf_counter()
    results: dict = {}

    proc, win = _spawn_fixture()
    try:
        hwnd, pid = win['window_id'], win['pid']
        birth = uia.process_started(pid)
        bounds = uia.observe_geometry(hwnd)['window_bounds']

        # 1. Native Win32 GDI/DIB window capture (warm reusable DIB vs 1st cold call)
        win_cap_ms = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            capture_window_fast(hwnd, pid, birth, expected_bounds=bounds)
            win_cap_ms.append((time.perf_counter() - t0) * 1000.0)

        # 2. Native Win32 GDI/DIB region capture
        reg_cap_ms = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            capture_region_image(bounds['x'], bounds['y'], bounds['width'], bounds['height'])
            reg_cap_ms.append((time.perf_counter() - t0) * 1000.0)

        # 3. Legacy UIA worker capture (smaller sample due to PowerShell overhead)
        legacy_cap_ms = []
        for _ in range(min(5, iterations)):
            t0 = time.perf_counter()
            uia.capture_window(hwnd, pid, birth)
            legacy_cap_ms.append((time.perf_counter() - t0) * 1000.0)

        # 4. UIA cold vs warm inspect_controls
        t0 = time.perf_counter()
        uia.inspect_controls(hwnd, pid)
        uia_cold_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        uia_warm_ms = []
        for _ in range(min(10, iterations)):
            t0 = time.perf_counter()
            uia.inspect_controls(hwnd, pid)
            uia_warm_ms.append((time.perf_counter() - t0) * 1000.0)

        results['capture_win32_gdi_dib_window_ms'] = percentiles(win_cap_ms[1:] or win_cap_ms)
        results['capture_win32_gdi_dib_window_cold_ms'] = round(win_cap_ms[0], 3)
        results['capture_win32_gdi_dib_region_ms'] = percentiles(reg_cap_ms[1:] or reg_cap_ms)
        results['capture_legacy_uia_worker_ms'] = percentiles(legacy_cap_ms)
        results['uia_inspect_cold_ms'] = uia_cold_ms
        results['uia_inspect_warm_ms'] = percentiles(uia_warm_ms)
    finally:
        release_thread_cache()
        proc.kill()
        proc.wait(timeout=3)

    # 5. Zero-inference command resolution
    with tempfile.TemporaryDirectory(prefix='axx-hd-bench-') as tmp:
        root = Path(tmp)
        with ActionExecutor(root / 'state.db', root / 'files') as executor:
            svc = CommandService(executor)
            try:
                zero_ms = []
                state = LocalFollowUpState()
                phrases = ['baja un chin', 'otro chin', 'mutéalo', 'busca el archivo test.txt', 'sube el volumen']
                for i in range(iterations):
                    text = phrases[i % len(phrases)]
                    t0 = time.perf_counter()
                    if text in ('baja un chin', 'otro chin'):
                        resolve_zero_inference_intent(text, 'voice', followup_state=state)
                    else:
                        svc.resolve(text, source='voice')
                    zero_ms.append((time.perf_counter() - t0) * 1000.0)
                results['zero_inference_resolve_ms'] = percentiles(zero_ms)
            finally:
                svc.close()

    # 6. Physical takeover cancel latency
    wi = WindowsInput()
    try:
        cancel_ms = []
        for _ in range(iterations):
            wi.cancel('bench_takeover')
            cancel_ms.append(wi.last_cancel_metrics()['cancel_latency_ms'])
        results['physical_takeover_cancel_ms'] = percentiles(cancel_ms)
    finally:
        wi.close()

    # 7. Multi-signal verification engine
    verify_ms = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        VerificationEngine.verify(
            os_check=lambda: (VERDICT_CONFIRMED, 'ok'),
            uia_check=lambda: (VERDICT_CONFIRMED, 'ok'),
            region_diff={'changed': True, 'change_ratio': 0.05},
        )
        verify_ms.append((time.perf_counter() - t0) * 1000.0)
    results['verification_engine_ms'] = percentiles(verify_ms)

    return {
        'hardware': {
            'machine': platform.machine(),
            'processor': platform.processor(),
            'python': platform.python_version(),
            'cpu_count_logical': psutil.cpu_count(logical=True),
        },
        'iterations': iterations,
        'wall_s': round(time.perf_counter() - start_wall, 3),
        'process_cpu_s': round(time.process_time() - start_cpu, 3),
        'rss_mib': round(process.memory_info().rss / 2**20, 2),
        'metrics': results,
        'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT)),
    }


if __name__ == '__main__':
    out = run_benchmark(20)
    out_path = ROOT / 'build' / 'hyperdrive' / 'bench-g1-g4.json'
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding='utf-8')
    print(json.dumps(out, indent=2))
