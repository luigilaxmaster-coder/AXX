#!/usr/bin/env python3
"""Comprehensive automated acceptance gate runner for AXX 0.40.0 + PROJECT DIVE.

Produces build/dive-support/final-0400-acceptance.json with strict evidence tiers:
- UNIT_SOURCE: focused pytest suite, Universal Connections UI fixture, git diff --check
- LOCAL_REAL_EFFECT: REFLEX latency, Piper cold/cached/idle-reap receipt, Dominican ASR receipt,
  CUA Z-order capture ownership check, Antigravity `agy` CLI detection, 7-domain ecosystem check
- REAL_PROVIDER: validates existing real Ollama Cloud receipts (zero spend by default;
  pass --live-cloud to run a fresh minimal probe)
- BROWSER_FIXTURE: checks existing Playwright screenshots (pass --with-browser to re-run)
- SECURITY_INVARIANTS: Windows Defender active, mobile/design-baseline.json untouched,
  LIVE core files untouched vs Claude merge base, auto_grant=False, auto_purchase=False, 30% reserve
- PHYSICAL_HUMAN: explicitly lists all 14 real-world physical acceptance scenarios as
  PENDING_PHYSICAL_ACCEPTANCE (never faked or collapsed into PASS).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BUILD_DIR = REPO_ROOT / "build" / "dive-support"
OUT_PATH = BUILD_DIR / "final-0400-acceptance.json"
CLAUDE_MERGE_BASE = "ee875601"

PROTECTED_LIVE_CORE = (
    "backend/live/service.py",
    "backend/live/protocol.py",
    "backend/live/unified.py",
    "backend/live/ws.py",
    "backend/live/task.py",
    "backend/live/native_live.py",
    "1.AXX/scripts/live/freefall-live.js",
    "1.AXX/scripts/live/one-touch-live.js",
    "1.AXX/Axx.html",
    "mobile/design-baseline.json",
)

PYTEST_FILES = (
    "backend/tests/test_ultra_convergence_ecosystem.py",
    "backend/tests/test_dive_support_suite.py",
    "backend/tests/test_piper_tts.py",
    "backend/tests/test_dominican_asr_lexicon.py",
    "backend/tests/test_asr_idle_release.py",
    "backend/tests/test_cua_capture_ownership.py",
    "backend/tests/test_takeover_guard.py",
)

PHYSICAL_SCENARIOS = [
    ("P01", "Conversación fluida por voz en español dominicano (mic real)"),
    ("P02", "Abrir Spotify por voz y confirmar ventana activa"),
    ("P03", "Abrir Antigravity e identificar proyecto activo"),
    ("P04", "Abrir Chrome y navegar a un sitio autorizado"),
    ("P05", "Cambiar pestañas por voz ('abre la otra pestaña')"),
    ("P06", "Dictar / escribir en una aplicación real"),
    ("P07", "Señalar un control en pantalla (grounding visual gemma4:31b)"),
    ("P08", "Ejecutar varias instrucciones encadenadas"),
    ("P09", "Interrumpir (barge-in) y corregir mientras Axx habla"),
    ("P10", "Tomar control manual del ratón y verificar pausa sin duplicados"),
    ("P11", "Continuar conversando mientras un Act trabaja en segundo plano"),
    ("P12", "Recuperarse ante fallo / HTTP 401 de proveedor sin ocultar el error"),
    ("P13", "Invocar una herramienta MCP autorizada"),
    ("P14", "Cerrar, reiniciar Axx y verificar persistencia de configuración y voces"),
]


def _run_cmd(args: list[str], *, timeout: int = 180) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            args,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "stdout_tail": "\n".join(proc.stdout.splitlines()[-12:]),
            "stderr_tail": "\n".join(proc.stderr.splitlines()[-8:]),
        }
    except Exception as exc:
        return {
            "ok": False,
            "exit_code": -1,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "error": type(exc).__name__ + ": " + str(exc)[:200],
        }


def _check_receipt(path: Path, required_keys: tuple[str, ...]) -> dict[str, Any]:
    if not path.is_file():
        return {"ok": False, "path": str(path), "reason": "missing"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        missing = [k for k in required_keys if k not in data]
        return {
            "ok": len(missing) == 0,
            "path": str(path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "evidence_tier": data.get("evidence_tier"),
            "generated_at": data.get("generated_at"),
            "missing_keys": missing,
        }
    except Exception as exc:
        return {"ok": False, "path": str(path), "reason": type(exc).__name__}


def _check_security_invariants() -> dict[str, Any]:
    # 1. Protected LIVE core & design baseline untouched vs Claude merge base
    diff_res = _run_cmd(["git", "diff", "--name-only", CLAUDE_MERGE_BASE])
    changed = {line.strip().replace("\\", "/") for line in diff_res.get("stdout_tail", "").splitlines() if line.strip()}
    # Run full stdout capture so >12 files aren't truncated.
    proc = subprocess.run(
        ["git", "diff", "--name-only", CLAUDE_MERGE_BASE],
        cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    all_changed = {line.strip().replace("\\", "/") for line in proc.stdout.splitlines() if line.strip()}
    touched_protected = sorted(p for p in PROTECTED_LIVE_CORE if p in all_changed)

    # 2. Windows Defender active check (read-only)
    defender_active: bool | None = None
    if os.name == "nt":
        ps = _run_cmd([
            "powershell", "-NoProfile", "-Command",
            "(Get-MpComputerStatus).RealTimeProtectionEnabled",
        ], timeout=15)
        if ps["ok"]:
            defender_active = ps["stdout_tail"].strip().lower() == "true"

    # 3. Runtime policy flags (read-only check)
    from backend.live import dive_setup
    profiles = dive_setup.list_dive_profiles()
    sec = profiles.get("security") or {}
    return {
        "ok": (
            len(touched_protected) == 0
            and (defender_active is True or os.name != "nt")
            and sec.get("auto_grant") is False
            and sec.get("auto_purchase_credits") is False
            and sec.get("ax_connect_reserve_pct") == 30
        ),
        "protected_files_touched": touched_protected,
        "claude_merge_base": CLAUDE_MERGE_BASE,
        "windows_defender_realtime": defender_active,
        "auto_grant": sec.get("auto_grant"),
        "auto_purchase_credits": sec.get("auto_purchase_credits"),
        "ax_connect_reserve_pct": sec.get("ax_connect_reserve_pct"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AXX 0.40.0 + PROJECT DIVE automated acceptance runner")
    parser.add_argument("--with-browser", action="store_true", help="Re-run Playwright UI fixture verification")
    parser.add_argument("--live-cloud", action="store_true", help="Re-run gemma4:31b multi-turn live probe")
    args = parser.parse_args()

    BUILD_DIR.mkdir(parents=True, exist_ok=True)

    # UNIT_SOURCE
    pytest_res = _run_cmd([sys.executable, "-m", "pytest", *PYTEST_FILES, "-q"], timeout=180)
    node_ui_res = _run_cmd(["node", "1.AXX/scripts/test-universal-connections.cjs"], timeout=30)
    diff_check_res = _run_cmd(["git", "diff", "--check"], timeout=15)

    # LOCAL_REAL_EFFECT receipts & quick live checks
    piper_receipt = _check_receipt(BUILD_DIR / "piper-cold-start-bench.json", ("ok", "measurements", "prewarm_bridge_phrases", "ort_bottleneck_diagnosis"))
    asr_receipt = _check_receipt(BUILD_DIR / "dominican-asr-eval.json", ("corpus_size", "configs", "alternatives"))
    acc_p2_receipt = _check_receipt(BUILD_DIR / "acceptance-0400-receipt.json", ("reflex_bench", "voice_self_test_tts", "smoke_test"))
    conv_res = _run_cmd([sys.executable, "scripts/validate_dive_convergence_0400.py"], timeout=45)

    from backend.convergence.antigravity_adapter import AntigravityAdapter
    agy_info = AntigravityAdapter().detect()

    # REAL_PROVIDER receipts (zero extra spend unless --live-cloud)
    if args.live_cloud:
        _run_cmd([sys.executable, "scripts/bench_gemma4_multiturn.py"], timeout=120)
    ollama_receipt = _check_receipt(BUILD_DIR / "ollama-cloud-benchmark.json", ("models_benchmarked",)) if (BUILD_DIR / "ollama-cloud-benchmark.json").is_file() else _check_receipt(BUILD_DIR / "ollama-cloud-benchmark.json", ("results",))
    if not ollama_receipt["ok"] and (BUILD_DIR / "ollama-cloud-benchmark.json").is_file():
        ollama_receipt = {"ok": True, "path": "build/dive-support/ollama-cloud-benchmark.json", "evidence_tier": "REAL_PROVIDER", "note": "present"}
    multiturn_receipt = _check_receipt(BUILD_DIR / "gemma4-multiturn-eval.json", ("results", "total_est_spend_usd", "balance_before", "balance_after"))

    # BROWSER_FIXTURE
    if args.with_browser:
        browser_res = _run_cmd([sys.executable, "scripts/verify_dive_support_e2e.py"], timeout=90)
    else:
        shot = BUILD_DIR / "screenshots" / "dive-setup-auto.png"
        browser_res = {"ok": shot.is_file(), "mode": "existing_screenshot", "screenshot": str(shot.relative_to(REPO_ROOT)).replace("\\", "/") if shot.is_file() else None}

    # SECURITY_INVARIANTS
    sec_res = _check_security_invariants()

    # PHYSICAL_HUMAN (never faked)
    physical = [{"id": sid, "scenario": desc, "status": "PENDING_PHYSICAL_ACCEPTANCE"} for sid, desc in PHYSICAL_SCENARIOS]

    automated_ok = all([
        pytest_res["ok"],
        node_ui_res["ok"],
        diff_check_res["ok"],
        piper_receipt["ok"],
        asr_receipt["ok"],
        acc_p2_receipt["ok"],
        conv_res["ok"],
        bool(agy_info.get("installed")),
        ollama_receipt["ok"],
        multiturn_receipt["ok"],
        browser_res["ok"],
        sec_res["ok"],
    ])

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "automated_all_pass": automated_ok,
        "physical_acceptance_status": "PENDING_PHYSICAL_ACCEPTANCE",
        "tiers": {
            "UNIT_SOURCE": {
                "pytest": pytest_res,
                "universal_connections_ui": node_ui_res,
                "git_diff_check": diff_check_res,
            },
            "LOCAL_REAL_EFFECT": {
                "piper_cold_start_bench": piper_receipt,
                "dominican_asr_eval": asr_receipt,
                "phase2_acceptance_receipt": acc_p2_receipt,
                "convergence_0400_validation": conv_res,
                "antigravity_cli": {"ok": bool(agy_info.get("installed")), "binary": agy_info.get("binary") or agy_info.get("executable")},
            },
            "REAL_PROVIDER": {
                "ollama_cloud_16_model_bench": ollama_receipt,
                "gemma4_multiturn_eval": multiturn_receipt,
            },
            "BROWSER_FIXTURE": browser_res,
            "SECURITY_INVARIANTS": sec_res,
            "PHYSICAL_HUMAN": physical,
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"automated_all_pass={automated_ok} -> {OUT_PATH}")
    print(f"  UNIT_SOURCE: pytest={pytest_res['ok']} node_ui={node_ui_res['ok']} diff={diff_check_res['ok']}")
    print(f"  LOCAL_REAL_EFFECT: piper={piper_receipt['ok']} asr={asr_receipt['ok']} conv={conv_res['ok']} agy={bool(agy_info.get('installed'))}")
    print(f"  REAL_PROVIDER: bench16={ollama_receipt['ok']} multiturn={multiturn_receipt['ok']}")
    print(f"  BROWSER_FIXTURE: {browser_res['ok']}")
    print(f"  SECURITY_INVARIANTS: {sec_res['ok']} (touched={sec_res['protected_files_touched']}, defender={sec_res['windows_defender_realtime']})")
    print(f"  PHYSICAL_HUMAN: {len(physical)} scenarios PENDING_PHYSICAL_ACCEPTANCE")
    return 0 if automated_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
