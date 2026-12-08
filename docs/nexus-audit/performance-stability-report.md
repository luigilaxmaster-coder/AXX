# AXX Nexus — Performance, Stability & Packaging Readiness Report

Measured locally on candidate worktree `C:\Users\luigi\Desktop\axx2-nexus-convergence` (branch `codex/axx-nexus-core-convergence`, code commit `e08cc3f`).

## 1. Cognitive Runtime Latency, Concurrency & Memory Telemetry

- **Benchmark scope**: 50 iterations of `NexusCognitiveRuntime.plan(mode='query')` + `NexusCognitiveRuntime.execute(plan_id=...)`, 20 iterations of `UniversalSearchService.universal_search` + `DocumentStudioService.create_and_verify_document`, 8-thread concurrent SQLite WAL read/write pressure test (80 total concurrent ops), and live SQLite WAL hot `sqlite3.Connection.backup` + `PRAGMA integrity_check`.
- **Measured Results**:
  - **Idle baseline**: CPU avg **0.0%**, RSS **48.21 MB**, Private **35.36 MB**.
  - **Active workload (`3.78 s` benchmark window)**: CPU **71.9%**, RSS **99.23 MB**, Private **85.98 MB**.
  - `nexus_plan_50`: `p50` **19.113 ms**, `p95` **22.965 ms**, `p99` **23.085 ms**, `max` **23.085 ms** (threshold: `<= 500 ms`).
  - `nexus_execute_50`: `p50` **25.467 ms**, `p95` **28.768 ms**, `p99` **72.813 ms**, `max` **72.813 ms**.
  - `memory_search_20`: `p50` **1.688 ms**, `p95` **14.57 ms**, `max` **14.57 ms**.
  - `document_create_20`: `p50` **2.98 ms**, `p95` **5.503 ms**, `max` **5.503 ms**.
  - **Concurrency (8 threads x 10 ops)**: **1369.0 ms** total, **0** lock/SQLite errors.
  - **SQLite WAL Hot Backup (`sqlite3.backup`)**: **6.33 ms**, `PRAGMA integrity_check` = **`ok`**, **328** restored rows verified across **57** tables.

## 2. WebGL Graphics, Magic Pen 3D & UI Performance

- **`node 1.AXX/scripts/test-graphics-perf.cjs`**: **4/4 PASSED**
  - Verified `Axx.graphics` resource tracking (`spatial-scene.js`) across geometries, materials, textures, and render targets with `liveAfterDispose: 0` across 3 mount/update/dispose cycles and **0** uncaught `pageerror` events.
  - Real SwiftShader renders (`build/nexus-integration/magic-pen-renders/unseen-gearbox.png`, `unseen-electronic-pcb.png`): **768** triangles / **4** draw calls and **1236** triangles / **5** draw calls respectively, finite bounds, `liveAfterDispose: 0`.
- **`node 1.AXX/scripts/notch/test-notch-core.cjs` + `test-notch-obsidian.cjs`**: **PASS** (500 state cycles, interrupts, epoch guards, 864x identity matrix, C0/C1 motion retargeting, Obsidian portrait, zero tendril calls, 14 layout checks).

## 3. Packaging & Release Readiness (Non-Destructive Audit)

- **`python scripts/release.py check`**: **`PASS: desktop versions and README agree (v0.23.19)`**.
- **`compileall`**: Clean bytecode compilation (`COMPILEALL_EXIT=0`) across `backend/agents/nexus_runtime.py`, `backend/agents/maturity_engines.py`, `backend/agents/competitive_systems.py`, `backend/connect/connectors.py`, `backend/agents/http_api.py`, `scripts/release.py`, and `scripts/validate_companion.py`.
- **`cargo check --manifest-path src-tauri/Cargo.toml`**: Compiled crates cleanly using `cargo 1.96.0` until Tauri resource bundling validation failed (`CARGO_EXIT=101`: missing `../workers/dictation-asr/target/release/axx-dictation-asr.exe`, expected until release worker binaries are compiled prior to packaging).
- **Android Manifest Inspection (`mobile/android/app/build.gradle`)**: `applicationId "com.axx.mobile"`, `versionCode 53`, `versionName "0.2.32-companion"`, cleanly separated from desktop `0.23.19`.
- **Remaining External / Hardware Gates (Honestly `BLOCKED`)**:
  - Packaged Windows Tauri worker/release binary build (`axx-dictation-asr.exe`, `Axx.exe`, `axx-backend.exe`), code signing, and physical Desktop WebView2 execution on Intel Iris Xe and RTX 4060 Ti hardware.
  - Physical Android APK release build, signing, USB/LAN pairing, and physical device acceptance.
  - Long-running native 30m/120m/8h desktop soak under packaged binary.
