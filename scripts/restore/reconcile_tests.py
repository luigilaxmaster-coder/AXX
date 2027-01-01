#!/usr/bin/env python3
"""Run every Python test file outside CI, one file per process, and record why each one fails.

Same tool on Linux (cloud) and Windows (owner's PC, through OpenCode):

    python scripts/restore/reconcile_tests.py run --output build/test-reconcile.json
    python scripts/restore/reconcile_tests.py run --only-failed build/test-reconcile.json --jobs 1 --output build/test-reconcile-retry.json

Each file gets a pytest run with a JUnit report. Files that pytest does not collect
(standalone scripts named test-*.py) are run as scripts instead. Nothing is installed,
no test is changed, and the result is a measurement: the cause labels from `classify`
are first-pass hints that the reconciliation document confirms or corrects by hand.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED_PREFIXES = ("evidence/", "vendor/", "2.analisis e integracion profunda/", "build/", "node_modules/")
TEST_NAME = re.compile(r"(^|/)test[_-][^/]*\.py$")
CI_DOTTED = re.compile(r"\b((?:backend|scripts|mobile)(?:\.[A-Za-z0-9_]+)+)\b")
CI_PATTERN = re.compile(r"-p (test[_\w]*\.py)")
CI_PATH = re.compile(r"[\w./-]*test[_-][\w.-]*\.py")


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return sorted(p for p in out.splitlines() if TEST_NAME.search(p))


def ci_referenced() -> set[str]:
    refs: set[str] = set()
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        text = wf.read_text(encoding="utf-8")
        refs.update(m.replace(".", "/") + ".py" for m in CI_DOTTED.findall(text))
        refs.update("scripts/" + m for m in CI_PATTERN.findall(text))
        refs.update(CI_PATH.findall(text))
    return refs


def scope() -> list[dict]:
    refs = ci_referenced()
    rows = []
    for path in tracked_files():
        if path.startswith(EXCLUDED_PREFIXES):
            continue
        rows.append({"file": path, "named_in_ci": path in refs})
    return rows


# Ordered: the first rule that matches wins. Labels are hints that the reconciliation
# document confirms by hand; "unclassified" always needs a person to read the trace.
RULES: list[tuple[str, re.Pattern]] = [
    ("missing_dependency", re.compile(
        r"ModuleNotFoundError|No module named|\(ModuleNotFoundError\)"
        r"|CAD kernel unavailable|install requirements-[\w-]+\.txt|requires the pinned PyAV"
        r"|Executable doesn't exist|playwright install"
        r"|El modelo local de transcripción o su motor no está disponible", re.I)),
    ("environment_windows", re.compile(
        r"El comando documental no admite parámetros ejecutables"  # artifact writes need a Windows handle-rooted folder (commands.py)
        r"|Un adaptador directo o su entorno todavía no está disponible"  # same commands, seen from anticipation missions
        r"|COMPENSATION_\w+_UNAVAILABLE|requiere (Axx para )?Windows|requires Windows|Windows DPAPI"
        r"|has no attribute 'WinDLL'|does not have the attribute 'WinDLL'|has no attribute 'WINFUNCTYPE'|has no attribute 'windll'"
        r"|cannot instantiate 'WindowsPath'|No such file or directory: 'cmd'|reserved Windows name"
        r"|En este sistema configura la clave mediante variables de entorno|La captura requiere Windows"
        r"|ARTIFACT_CREATION_UNAVAILABLE|winreg|_winapi|pywintypes|msvcrt", re.I)),
    ("environment_display", re.compile(r"_tkinter|no display name|\$DISPLAY", re.I)),
    ("environment_version", re.compile(r"'\d+\.\d+\.\d+\.post\d+' != '\d+\.\d+\.\d+'")),
]


def classify(text: str) -> str:
    for label, rx in RULES:
        if rx.search(text):
            return label
    return "unclassified"


PROBE_SCRIPT = r"""
import json, os, tempfile
from pathlib import Path
out = {'os_name': os.name}
try:
    import backend.server  # noqa: F401
    out['server_import'] = 'ok'
except Exception as exc:
    out['server_import'] = type(exc).__name__ + ': ' + str(exc)[:200]
try:
    from backend.actions.executor import ActionExecutor
    root = Path(tempfile.mkdtemp())
    res = ActionExecutor(root / 's.db', root / 'art').execute_action('file_artifact_writer', {'path': str(root / 'art' / 'p.txt'), 'content': 'x'})
    out['artifact_creation'] = 'ok' if res.get('state') == 'succeeded' else str(res.get('error'))[:200]
except Exception as exc:
    out['artifact_creation'] = type(exc).__name__ + ': ' + str(exc)[:200]
print(json.dumps(out))
"""


def host_probe() -> dict:
    """What this host can do, measured once; used to explain failures that only show a final state."""
    proc = subprocess.run([sys.executable, "-c", PROBE_SCRIPT], cwd=ROOT, capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PYTHONPATH": str(ROOT)})
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {"error": (proc.stdout + proc.stderr)[-500:]}


ARTIFACT_USE = re.compile(r"axx\.artifact\.write|axx\.document\.create|file_artifact_writer|axx\.learned")
DESKTOP_USE = re.compile(r"axx\.desktop\.|desktop_|windows_apps|focus_window")
WORKER_SIGNS = re.compile(r"PROCESS_FAILURE|Inference worker exited without a result|Inferencia pendiente|runtime_delivered")


def inferred_hint(path: str, failure_text: str, probe: dict) -> str | None:
    """Explain a bare state mismatch from what the test drives and what this host measured it cannot do."""
    try:
        src = (ROOT / path).read_text(encoding="utf-8")
    except OSError:
        return None
    if WORKER_SIGNS.search(failure_text) and "ModuleNotFoundError" in probe.get("server_import", ""):
        return "missing_dependency_indirect"
    if probe.get("artifact_creation", "ok") != "ok" and ARTIFACT_USE.search(src):
        return "environment_windows_inferred"
    if probe.get("os_name") != "nt" and DESKTOP_USE.search(src):
        return "environment_windows_inferred"
    return None


def run_pytest(path: str, timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "r.xml"
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header",
               "-o", "addopts=", "-o", "junit_logging=all", f"--junitxml={report}", path]
        started = time.monotonic()
        try:
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout,
                                  env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        except subprocess.TimeoutExpired as exc:
            tail = (exc.stdout or b"")[-2000:] if isinstance(exc.stdout, bytes) else (exc.stdout or "")[-2000:]
            return {"runner": "pytest", "exit": 124, "seconds": timeout, "tests": None, "failures": [],
                    "status": "timeout", "tail": str(tail)}
        seconds = round(time.monotonic() - started, 1)
        failures, counts = [], {"tests": 0, "skipped": 0, "failed": 0}
        skips = []
        if report.exists():
            tree = ET.parse(report)
            for case in tree.iter("testcase"):
                counts["tests"] += 1
                name = f"{case.get('classname')}::{case.get('name')}"
                for tag in ("failure", "error"):
                    el = case.find(tag)
                    if el is not None:
                        logs = "".join((case.findtext(t) or "") for t in ("system-out", "system-err"))
                        detail = (el.get("message") or "") + "\n" + (el.text or "") + "\n" + logs
                        failures.append({"test": name, "kind": tag, "hint": classify(detail),
                                         "message": (el.get("message") or "")[:2000],
                                         "detail_tail": (el.text or "")[-6000:],
                                         "logs_tail": logs[-2000:]})
                        counts["failed"] += 1
                        break
                sk = case.find("skipped")
                if sk is not None:
                    counts["skipped"] += 1
                    skips.append({"test": name, "reason": (sk.get("message") or "")[:300]})
    if proc.returncode == 5:
        status = "no_pytest_cases"
    elif proc.returncode == 0:
        status = "passed_with_skips" if counts["skipped"] else "passed"
    elif failures:
        status = "failed"
    else:
        status = "error"
    return {"runner": "pytest", "exit": proc.returncode, "seconds": seconds, **counts, "status": status,
            "failures": failures, "skips": skips,
            "tail": "" if proc.returncode == 0 else (proc.stdout + proc.stderr)[-3000:]}


def run_script(path: str, timeout: int) -> dict:
    started = time.monotonic()
    try:
        proc = subprocess.run([sys.executable, path], cwd=ROOT, capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return {"runner": "script", "exit": 124, "seconds": timeout, "status": "timeout", "tail": ""}
    tail = (proc.stdout + proc.stderr)[-3000:]
    return {"runner": "script", "exit": proc.returncode, "seconds": round(time.monotonic() - started, 1),
            "status": "passed" if proc.returncode == 0 else "failed",
            "hint": None if proc.returncode == 0 else classify(tail), "tail": "" if proc.returncode == 0 else tail}


def run_one(row: dict, timeout: int) -> dict:
    if "-" in Path(row["file"]).name:
        # test-*.py files are standalone harnesses: not importable modules, so pytest cannot judge them.
        return {**row, "pytest": {"runner": "pytest", "status": "not_a_pytest_module", "failures": []},
                "script": run_script(row["file"], timeout)}
    result = run_pytest(row["file"], timeout)
    row = {**row, "pytest": result}
    if result["status"] == "no_pytest_cases":
        row["script"] = run_script(row["file"], timeout)
    return row


FINAL = ("passing", "passing_with_skips", "skipped", "real_failure", "missing_dependency", "environment_limit",
         "obsolete", "timeout", "harness_needs_arguments", "unclassified")


def final_status(row: dict, overrides: dict, probe: dict) -> tuple[str, str]:
    """One status per file, with the evidence that decided it."""
    p, s = row["pytest"], row.get("script")
    if p["status"] in ("passed", "passed_with_skips"):
        if p.get("tests") and p.get("skipped") == p.get("tests"):
            return "skipped", "; ".join(sorted({x["reason"] for x in p.get("skips", [])}))[:300]
        return ("passing_with_skips", f"{p['skipped']} of {p['tests']} skipped") if p["skipped"] else ("passing", f"{p['tests']} tests")
    o = overrides.get(row["file"])
    # An override explains a failure read on one kind of host; a pass, or another host, speaks for itself.
    if o and o.get("applies_to", probe.get("os_name")) == probe.get("os_name") and not (s and s.get("status") == "passed"):
        return o["status"], o["evidence"]
    if p["status"] == "timeout":
        return "timeout", f"no result within {p['seconds']} s"
    if s is not None and p["status"] in ("no_pytest_cases", "not_a_pytest_module"):
        if s["status"] == "passed":
            return "passing", "standalone script exit 0"
        if s["status"] == "timeout":
            return "timeout", "standalone script did not finish"
        if "the following arguments are required" in (s.get("tail") or ""):
            return "harness_needs_arguments", "acceptance harness; needs --config/--driver/--output from a native run"
        hint = classify(s.get("tail") or "")
        return ({"missing_dependency": "missing_dependency", "unclassified": "unclassified"}.get(hint, "environment_limit"),
                f"script exit {s['exit']}: {hint}")
    hints = []
    for f in p["failures"]:
        h = f["hint"]
        if h == "unclassified":
            h = inferred_hint(row["file"], f["message"] + f.get("detail_tail", ""), probe) or h
        hints.append(h)
    if not hints:
        return "unclassified", f"pytest exit {p.get('exit')} without a failing case"
    if "unclassified" in hints:
        return "unclassified", f"{hints.count('unclassified')} of {len(hints)} failing tests need reading"
    deps = [h for h in hints if h.startswith("missing_dependency")]
    if deps:
        return "missing_dependency", f"{len(deps)} of {len(hints)} failing tests: " + ", ".join(sorted(set(deps)))
    return "environment_limit", ", ".join(sorted(set(hints)))


def summarize(result_path: str, overrides_path: str | None) -> dict:
    data = json.loads(Path(result_path).read_text(encoding="utf-8"))
    overrides = json.loads(Path(overrides_path).read_text(encoding="utf-8"))["files"] if overrides_path else {}
    probe = data.get("probe") or host_probe()
    rows, totals = [], {k: 0 for k in FINAL}
    for row in data["results"]:
        status, evidence = final_status(row, overrides, probe)
        totals[status] += 1
        rows.append({"file": row["file"], "named_in_ci": row["named_in_ci"], "status": status, "evidence": evidence,
                     "failing_tests": [f["test"] for f in row["pytest"].get("failures", [])]})
    return {"head": data["head"], "platform": data["platform"], "probe": probe, "files": len(rows), "totals": totals, "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--output", required=True)
    r.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    r.add_argument("--timeout", type=int, default=600)
    r.add_argument("--only-failed", help="earlier result file; rerun only files that did not pass")
    r.add_argument("--files", nargs="*", help="explicit file list")
    sub.add_parser("list")
    c = sub.add_parser("summarize")
    c.add_argument("result")
    c.add_argument("--overrides")
    c.add_argument("--output", required=True)
    args = ap.parse_args()

    rows = scope()
    if args.cmd == "summarize":
        out = summarize(args.result, args.overrides)
        Path(args.output).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(out["totals"], indent=1))
        return 0
    if args.cmd == "list":
        print(json.dumps(rows, indent=1))
        return 0
    if args.files:
        rows = [x for x in rows if x["file"] in set(args.files)]
    if args.only_failed:
        prev = json.loads(Path(args.only_failed).read_text(encoding="utf-8"))
        bad = {x["file"] for x in prev["results"] if x["pytest"]["status"] not in ("passed", "passed_with_skips")
               and x.get("script", {}).get("status") != "passed"}
        rows = [x for x in rows if x["file"] in bad]

    results = []
    with futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for i, res in enumerate(pool.map(lambda x: run_one(x, args.timeout), rows), 1):
            results.append(res)
            print(f"[{i}/{len(rows)}] {res['pytest']['status']:<18} {res['file']}", flush=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    out = {"head": head, "probe": host_probe(), "platform": platform.platform(), "python": sys.version.split()[0],
           "jobs": args.jobs, "timeout": args.timeout, "files": len(results), "results": results}
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(out, indent=1), encoding="utf-8")
    counts: dict[str, int] = {}
    for x in results:
        counts[x["pytest"]["status"]] = counts.get(x["pytest"]["status"], 0) + 1
    print(json.dumps(counts, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
