# AXX Nexus — Performance, Stability & Packaging Readiness Report

Measured locally on candidate worktree `C:\Users\luigi\Desktop\axx2-nexus-convergence` (branch `codex/axx-nexus-core-convergence`).

## 1. Cognitive Runtime Latency & Memory Telemetry

- **Benchmark command**: 30 iterations of `NexusCognitiveRuntime.plan(mode='query')` + `NexusCognitiveRuntime.execute(...)` + SQLite WAL `connection.backup(...)` against isolated temporary SQLite databases.
- **Results**:
  - `plan_p50_ms`: **12.92 ms**
  - `plan_p95_ms`: **14.34 ms** (target threshold: `<= 500 ms` local REFLEX/planning)
  - `exec_p50_ms`: **17.21 ms**
  - `exec_p95_ms`: **20.58 ms**
  - `rss_before_mb`: **47.51 MB**
  - `rss_after_mb`: **49.22 MB** (`rss_delta_mb`: **+1.71 MB** across 30 plan+execute DB cycles)
  - `sqlite_backup_integrity`: **`ok`** (`PRAGMA integrity_check` passed on hot WAL `sqlite3.backup` target)

## 2. WebGL Graphics & UI Performance

- **`node 1.AXX/scripts/test-graphics-perf.cjs`**: **4/4 PASSED**
  - Verified `Axx.graphics` tracking across `spatial-scene` geometries, materials, textures, and render targets with **0** leaked resources across 3 mount/update/dispose cycles and **0** uncaught `pageerror` events.
  - Verified `Axx.performance` transitions across native visibility, idle, and guidance lock states.
- **`node 1.AXX/scripts/notch/test-notch-core.cjs` + `test-notch-obsidian.cjs`**: **PASS** (500 state cycles, interrupts, epoch guards, 864x identity matrix, C0/C1 motion retargeting, Obsidian portrait, zero tendril calls, 14 layout checks).

## 3. Packaging & Release Readiness (Non-Destructive Audit)

- **`python scripts/release.py check`**: **`PASS: desktop versions and README agree (v0.23.19)`**.
- **`compileall`**: clean bytecode check across `backend/agents/nexus_runtime.py`, `backend/agents/competitive_systems.py`, `backend/connect/connectors.py`, `backend/agents/http_api.py`, `scripts/release.py`, and `scripts/validate_companion.py`.
- **Remaining External / Hardware Gates (Honestly `BLOCKED`)**:
  - Packaged Windows Tauri binary build & physical Desktop WebView2 execution on Intel Iris Xe and RTX 4060 Ti hardware.
  - Physical Android APK build, USB/LAN pairing, and Samsung/physical handset acceptance.
  - Long-running native 30m/120m/8h desktop soak under packaged binary.
