"""Independent Native Stage D (30m) & Stage E (2h) Acceptance Harness (Incremento 09).

Monitors a compiled Windows AXX candidate (or isolated native process tree) with
10-second per-process AXX-only telemetry (RSS, USS, PrivateBytes, CPU%, handles,
threads), executes periodic Acceptance Functional 3.0 cycles + 9-artifact Magic Pen
3D geometric fixture lifecycle reproduction, runs Evolution anomaly detection, and
compares against the historical 0.23.15 baseline without touching stable install.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
import psutil

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.performance_anomaly_strategy import evaluate_telemetry_window


HISTORICAL_BASELINE = {
    "version": "0.23.15",
    "gpu_peak_rss_mb": 1486.45,
    "renderer_retained_rss_mb": 710.0,
    "renderer_retained_uss_mb": 449.6,
    "renderer_idle_cpu_pct": 24.2,
    "renderer_post_incident_cpu_pct": 98.5,
    "backend_log_lines_8h": 273011,
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sample_tree(root_pid: int, prev_cpu: dict[int, float], dt_s: float) -> dict:
    host = psutil.Process(root_pid)
    procs = [host, *host.children(recursive=True)]
    items = []
    by_role = {"host": [], "backend": [], "webview_browser": [], "webview_renderer": [], "webview_gpu": [], "webview_other": []}

    for p in procs:
        try:
            name = p.name().lower()
            cmd = p.cmdline()
            mi = p.memory_full_info()
            ct = p.cpu_times()
            cpu_total = ct.user + ct.system
            prev = prev_cpu.get(p.pid)
            cpu_pct = round(max(0.0, (cpu_total - prev) / max(dt_s, 0.1) * 100.0), 2) if prev is not None else 0.0
            prev_cpu[p.pid] = cpu_total

            if p.pid == root_pid:
                role = "host"
            elif "axx-backend" in name:
                role = "backend"
            elif name == "msedgewebview2.exe":
                ptype = next((a.split("=", 1)[1] for a in cmd if a.startswith("--type=")), "browser")
                if ptype == "renderer":
                    role = "webview_renderer"
                elif ptype == "gpu-process":
                    role = "webview_gpu"
                elif ptype == "browser":
                    role = "webview_browser"
                else:
                    role = "webview_other"
            else:
                continue

            rec = {
                "pid": p.pid,
                "role": role,
                "rss_mb": round(mi.rss / 1048576, 2),
                "uss_mb": round(getattr(mi, "uss", 0) / 1048576, 2),
                "private_mb": round(getattr(mi, "private", 0) / 1048576, 2),
                "cpu_pct": cpu_pct,
                "handles": p.num_handles(),
                "threads": p.num_threads(),
            }
            items.append(rec)
            by_role[role].append(rec)
        except (psutil.Error, OSError):
            continue

    def _sum(role_key: str, field: str) -> float:
        return round(sum(x[field] for x in by_role[role_key]), 2)

    wv_roles = ("webview_browser", "webview_renderer", "webview_gpu", "webview_other")
    return {
        "timestamp": time.time(),
        "process_count": len(items),
        "host_rss_mb": _sum("host", "rss_mb"),
        "host_handles": int(_sum("host", "handles")),
        "backend_rss_mb": _sum("backend", "rss_mb"),
        "backend_uss_mb": _sum("backend", "uss_mb"),
        "backend_cpu_pct": _sum("backend", "cpu_pct"),
        "backend_handles": int(_sum("backend", "handles")),
        "webview_total_rss_mb": round(sum(_sum(r, "rss_mb") for r in wv_roles), 2),
        "webview_total_uss_mb": round(sum(_sum(r, "uss_mb") for r in wv_roles), 2),
        "webview_total_private_mb": round(sum(_sum(r, "private_mb") for r in wv_roles), 2),
        "webview_handles": int(sum(_sum(r, "handles") for r in wv_roles)),
        "renderer_rss_mb": _sum("webview_renderer", "rss_mb"),
        "renderer_uss_mb": _sum("webview_renderer", "uss_mb"),
        "renderer_cpu_pct": _sum("webview_renderer", "cpu_pct"),
        "gpu_rss_mb": _sum("webview_gpu", "rss_mb"),
        "gpu_uss_mb": _sum("webview_gpu", "uss_mb"),
        "gpu_cpu_pct": _sum("webview_gpu", "cpu_pct"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage D (30m) / Stage E (2h) Native Acceptance Harness")
    parser.add_argument("--stage", choices=["D", "E"], required=True)
    parser.add_argument("--duration-seconds", type=int, default=1800)
    parser.add_argument("--sample-interval", type=float, default=10.0)
    parser.add_argument("--probe-interval", type=float, default=300.0)
    parser.add_argument("--target-pid", type=int, default=0, help="Existing Axx.exe PID to monitor (0 = launch candidate)")
    parser.add_argument("--candidate-exe", type=Path, default=ROOT / "src-tauri/target/release/Axx.exe")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build/omnis/increment-09")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stage_slug = f"stage-{args.stage.lower()}-{args.duration_seconds}s"
    telemetry_jsonl = args.output_dir / f"{stage_slug}-telemetry.jsonl"
    receipt_json = args.output_dir / f"{stage_slug}-receipt.json"

    launched_proc = None
    target_pid = args.target_pid
    if target_pid <= 0:
        if not args.candidate_exe.is_file():
            raise FileNotFoundError(f"Candidate executable not found: {args.candidate_exe}")
        env = os.environ.copy()
        env["AXX_ISOLATED_ACCEPTANCE"] = "1"
        launched_proc = subprocess.Popen([str(args.candidate_exe)], env=env)
        target_pid = launched_proc.pid
        time.sleep(30.0)

    t0 = time.monotonic()
    last_sample_t = t0
    last_probe_t = 0.0
    prev_cpu: dict[int, float] = {}
    samples: list[dict] = []
    probes: list[dict] = []
    errors = 0

    try:
        while True:
            now = time.monotonic()
            elapsed = now - t0
            try:
                snap = _sample_tree(target_pid, prev_cpu, now - last_sample_t)
                snap["elapsed_s"] = round(elapsed, 2)
                last_sample_t = now
                samples.append(snap)
                with telemetry_jsonl.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"event": "telemetry", **snap}) + "\n")
            except Exception as exc:
                errors += 1
                with telemetry_jsonl.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"event": "error", "elapsed_s": round(elapsed, 2), "error": str(exc)}) + "\n")

            if (now - last_probe_t) >= args.probe_interval or not probes:
                last_probe_t = now
                pr = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/run-omnis-acceptance-v3.py"), "--output", str(args.output_dir / f"{stage_slug}-probes.jsonl")],
                    capture_output=True, text=True, timeout=60,
                )
                probes.append({"elapsed_s": round(elapsed, 2), "returncode": pr.returncode})
                if pr.returncode != 0:
                    errors += 1

            if elapsed >= args.duration_seconds:
                break
            time.sleep(min(args.sample_interval, max(0.5, args.duration_seconds - elapsed)))
    finally:
        if launched_proc is not None and launched_proc.poll() is None:
            launched_proc.terminate()
            try:
                launched_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                launched_proc.kill()

    gpu_max = max((s["gpu_rss_mb"] for s in samples), default=0.0)
    ren_uss_med = statistics.median([s["renderer_uss_mb"] for s in samples]) if samples else 0.0
    ren_cpu_med = statistics.median([s["renderer_cpu_pct"] for s in samples[1:]]) if len(samples) > 1 else 0.0
    wv_handles_delta = (samples[-1]["webview_handles"] - samples[0]["webview_handles"]) if len(samples) >= 2 else 0

    anom = evaluate_telemetry_window(
        gpu_peak_rss_mb=gpu_max,
        renderer_uss_mb=ren_uss_med,
        renderer_idle_cpu_pct=ren_cpu_med,
        renderer_sustained_cpu_pct=max((s["renderer_cpu_pct"] for s in samples[1:]), default=0.0),
        webview_handle_delta=wv_handles_delta,
    )

    receipt = {
        "stage": args.stage,
        "duration_target_s": args.duration_seconds,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "candidate_exe": str(args.candidate_exe),
        "candidate_sha256": _sha256(args.candidate_exe) if args.candidate_exe.is_file() else None,
        "samples_count": len(samples),
        "probes_count": len(probes),
        "probes_passed": sum(1 for p in probes if p["returncode"] == 0),
        "errors": errors,
        "metrics_summary": {
            "gpu_peak_rss_mb": round(gpu_max, 2),
            "renderer_median_uss_mb": round(ren_uss_med, 2),
            "renderer_median_cpu_pct": round(ren_cpu_med, 2),
            "webview_handles_delta": wv_handles_delta,
        },
        "comparison_vs_0_23_15": {
            "baseline": HISTORICAL_BASELINE,
            "gpu_peak_reduction_pct": round((1.0 - gpu_max / HISTORICAL_BASELINE["gpu_peak_rss_mb"]) * 100.0, 2) if gpu_max > 0 else None,
        },
        "evolution_anomaly_check": anom.to_dict(),
        "verdict": f"PASS_STAGE_{args.stage}" if (errors == 0 and len(samples) > 0 and all(p["returncode"] == 0 for p in probes)) else f"FAIL_STAGE_{args.stage}",
    }
    receipt_json.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0 if receipt["verdict"].startswith("PASS_") else 1


if __name__ == "__main__":
    raise SystemExit(main())
