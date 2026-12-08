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
- **P1 Candidate Build Verification (Commit `a255ce4c25f4aa80a2c24e63819f9c0eab317b6a`) — RESOLVED IN CANDIDATE**:
  - `workers/dictation-asr/target/release/axx-dictation-asr.exe`: **3,707,392 bytes**, PE `0x8664` (`AMD64`), SHA-256 `495b7547b4b388d5590b812cb6d3c05ee5daa2a00330ee995a895391324b0cb5`, `cargo test --release --locked` `2/2` PASS, framed protocol smoke `AXX_ASR_V1 {"ok":false}` `rc=0`.
  - `src-tauri/resources/axx-backend.exe` + `_internal/`: **46,158,363 bytes**, PE `0x8664`, SHA-256 `4a0fea00bb91b0b7f6c2b964186a49839b49edc5c0c134e0dda0908576da0b18`, `backend_bundle.py verify` PASS, `--verify-mobile-qr` PASS (`6711` bytes SVG), `--configure-native-gateway --help` `rc=0`.
  - `cargo check --manifest-path src-tauri/Cargo.toml`: **`EXIT=0`** (all staged resources verified).
  - `build/tauri-target/release/Axx.exe`: **17,251,328 bytes**, PE `0x8664`, SHA-256 `31f8f3bed1efaefaefa5a3c1efefa7733eb6a84b1e3a616aea2b4c88f4bc3993`.
  - `build/tauri-target/release/bundle/nsis/Axx_0.23.19_x64-setup.exe`: **574,899,116 bytes** (`548.27 MiB`), SHA-256 `5a08531f7144b84b2c153809178fdf87b7c01893a34e84e11c1849a3740faffb`.
  - `mobile/android/app/build/outputs/apk/debug/app-debug.apk`: **15,419,377 bytes**, SHA-256 `6541cf1040395eb883b67526c3728bf7f1b8c7f064133af3b7a661c1bcc59b1d` (`assembleDebug` + `testDebugUnitTest` + `lintDebug` `BUILD SUCCESSFUL`).
- **Remaining External / Hardware Gates (Honestly `BLOCKED`)**:
  - Physical interactive Desktop WebView2 execution & signing on Intel Iris Xe and RTX 4060 Ti hardware (`Axx.exe` GUI session).
  - Physical Android USB/LAN pairing, camera/microphone hardware corpus tests, and physical device acceptance on `app-debug.apk`.
  - Long-running native 2h/8h desktop soak under packaged interactive GUI + external OAuth credentials.

## 4. Isolated Candidate Runtime, Speech & Regression Verification (`2026-12-08`)

- **Isolated Windows Host (`build/tauri-target/release/Axx.exe` `0.23.19`)**: Booted with `LOCALAPPDATA`/`APPDATA` redirected to `build/isolated-localappdata` (`native-runtime.json`: `backendReady: true` on loopback port `52607`, `dockEpoch: 1`, `mouseHookReady: true`, `windowVisible: true`, startup `15.06 s`, zero impact on active user `%LOCALAPPDATA%\Axx`).
- **Real Local ASR Transcription**: `OfflineTranscriptionService.transcribe` (`faster-whisper-base`, CPU `int8`, `external_calls: 0`) transcribed a local `4.24 s` WAV sample (`"Hello, I can help you with that."`, `inference: 703 ms`, `service_total: 4281 ms`); `transcribe-cpp` GGUF inference awaits local GGUF model files under `%LOCALAPPDATA%\Axx\models\dictation`.
- **Post-Edit Regression**: **13 Python modules (`88 OK / 2 skipped / 0 failed`)**, **7/7 Notch suites (incl. fixed `test-notch-ui.cjs`)**, **31/31 `phase7-ui` (`0` contrast failures)**, **`4/4` `test-graphics-perf`**, **`test-dictation-engine.cjs` PASS**, and **`validate_companion.py PASS` (`118c8daf43bbbebecff8b4c9c45d31c30c76b5a6b530bbcdbf9471b7852c8ac6`)**.

## 5. Sustained Functional Endurance, Multilingual ASR Corpus & UIA Telemetry (`2026-12-08`)

- **Bounded Sustained Endurance (`scripts/run_endurance_benchmark.py --seconds 45`)**: **`24,550`** ciclos mixtos continuos en **`45.22 s`** (**`542.9 ops/s`**) sobre `NexusCognitiveRuntime` + `PlatformGovernanceManager` CAS/Schema/Health + `RemoteWorkerContinuityService` + `DocumentStudio` verificados, RSS **`47.42 MB` -> `49.86 MB`** (`+2.44 MB`), latencia `p50=0.0 ms` / `p95=16.0 ms` / `p99=16.0 ms`, `PRAGMA integrity_check = ok` (`180.0 KB` WAL). No sustituye soak humano GUI de 2h–8h.
- **Multilingual WAV ASR Benchmark (`build/asr-corpus/asr-benchmark-report.json`)**: `faster-whisper-base` (cpu/int8, offline `external_calls=0`) sobre WAV reales sintetizados por `WindowsSpeechService` (`es-MX` Piper, `en-US` SAPI, `it-IT` SAPI): **`mean WER = 0.089`**, **`mean CER = 0.0429`**, español e italiano `0.00 WER`, ruido `18 dB` (`0.0833 WER`), silencio `2.0 s` (`""` sin alucinaciones).
- **Native Candidate Win32 UIA (`scripts/verify_native_uia.ps1`)**: `Axx.exe` aislado detectado vía UIA (`Tauri Window` `"Axx"`, `1920x1020`, `9` controles WebView2 `WRY_WEBVIEW` + `Chrome_WidgetWin_1`, `RSS 50.29 MB`, `handles 507`, `backendReady: true`).

## 6. Extended 330s Multi-Subsystem Endurance Soak (`2026-12-08`)

- **Extended Endurance (`build/endurance/run_extended_endurance.py`, `AXX_ENDURANCE_SECONDS=330`, `build/endurance/endurance-extended-report.json`)**:
  - Duración real: **`330.23 s`** (`requested_duration_s: 330.0`).
  - Carga ejecutada con `unexpected_errors: 0`: **`597`** ciclos completos (`597` CAS wins / `1791` CAS conflicts, `597` idempotency replays / `597` idempotency conflicts, `597` documentos verificados en `DocumentStudio`, `299` ejecuciones `NexusCognitiveRuntime`, `29` recuperaciones de circuit breaker, `597` mesh heartbeats, `11` reaperturas SQLite `restart_reopen`).
  - Latencia (`ms`): `cas_blackboard` (`p50=2.48`, `p95=65.92`, `max=572.1`), `connector_idem_sync` (`p50=19.75`, `p95=65.64`, `max=1254.61`), `document_studio` (`p50=51.4`, `p95=69.9`, `max=343.62`), `nexus_execute` (`p50=39.37`, `p95=55.58`, `max=526.67`), `mesh_heartbeat` (`p50=0.43`, `p95=1.42`, `max=131.43`), `restart_reopen` (`p50=14.07`, `p95=23.08`, `max=23.08`).
  - Huella de memoria y SQLite WAL: RSS **`53.53 MB` -> `54.75 MB` max** (`rss_mb_delta: 1.22 MB`, final tras reapertura **`53.89 MB`**), handles muestreados **`291` -> `563`** (`final_restart_recovery.handles: 630`), `wal_integrity: "ok"` en todas las muestras (`11/11`), recuperación exacta (`restart_recovered_revision: 597`, `restart_recovered_sync_cursor: "cur-597"`), `passed: true`. No sustituye un soak interactivo humano GUI/GPU de 2h–8h.

## 7. Handle Leak Root-Cause Fix & Leak-Free 330.42s Endurance Soak (`2026-12-08`, Amendment 01)

- **Causa raíz del crecimiento de handles**: Instrumentación por subsistema y `gc.get_referrers` localizó la fuga exacta en `NexusCognitiveRuntime.execute` (`backend/agents/nexus_runtime.py`): `self._revocation_events.setdefault(plan_id, threading.Event())` retenía indefinidamente una instancia `threading.Event` (`Condition` + `Lock` + handle Win32) por cada `plan_id` ejecutado (`+41` handles por 40 llamadas), y `revoke_plan()` también la insertaba aunque el plan no estuviera corriendo.
- **Corrección verificada**: Limpieza obligatoria en bloque `try...finally` (`self._revocation_events.pop(plan_id, None)`), `revoke_plan` restringido a eventos en vuelo, y cierre en `NexusCognitiveRuntime.close()` invocado desde `EvolutionHttpRuntime.close()`. Resultado en micro-prueba de 60 llamadas: **`286 -> 286` (`delta = 0`)** (`test_nexus_runtime_zero_handle_leak` **PASS**).
- **Reejecución completa (`build/endurance/run_extended_endurance.py`, `330.42 s`, `build/endurance/endurance-extended-report.json`)**:
  - **`612` ciclos completos**, `612` CAS wins / `1836` CAS conflicts, `612` replays / `612` conflictos de idempotencia, `612` documentos PDF/XLSX/DOCX verificados, `306` ejecuciones `NexusCognitiveRuntime`, `30` recuperaciones circuit breaker, `612` mesh heartbeats, `11` SQLite `PRAGMA integrity_check = ok`, **`unexpected_errors: 0`**, **`passed: true`**.
  - **Huella estable sin fugas**: RSS **`53.49 MB` -> `54.64 MB` max** (`rss_mb_delta: +1.15 MB`, final tras reapertura `53.68 MB`), **handles muestreados `289..293` (`290` inicial -> `289` final en t=302.14s, `handles_delta: -1`)**, latencias (`ms`): `cas_blackboard p50=2.8 / p95=21.84`, `connector_idem_sync p50=21.98 / p95=44.23`, `document_studio p50=58.24 / p95=84.49`, `nexus_execute p50=39.36 / p95=77.62`, `mesh_heartbeat p50=0.42 / p95=0.98`, `restart_reopen p50=12.81 / p95=22.29`. Sustituye ensayos de 2h/8h e hardware dual bajo limitación aceptada por el propietario ([GENESIS_OBJECTIVE_AMENDMENT_01.md](../nexus/GENESIS_OBJECTIVE_AMENDMENT_01.md)).

## 8. Final Endurance, Handle-Leak & 5-Cycle Reopen Verification (`2026-12-08`)

- **Sustained Soak (`AXX_ENDURANCE_SECONDS=330 python -u build/endurance/run_extended_endurance.py`, `build/endurance/endurance-extended-report.json`)**:
  - **Duration & Throughput**: **`337.44 s`** actual (`330.0 s` target), **`517`** full cycles, **`517`** CAS wins / **`1551`** conflicts, **`517`** idempotency replays / **`517`** conflicts, **`519`** independently SHA-256 verified documents, **`259`** Nexus multi-step executions, **`25`** circuit breaker open->recover cycles, **`517`** SQLite mesh heartbeats, **`12`** periodic restart/reopen verifications, **`0` unexpected errors**, **`passed: true`**.
  - **Resource Envelope & Reopen Leak-Freedom**:
    - `rss_mb_min`: **`94.71 MB`**, `rss_mb_max`: **`95.64 MB`**, `rss_mb_delta`: **`+0.93 MB`**, `rss_after_close_mb`: **`93.48 MB`**.
    - `handles_max`: **`431`**, `handles_min`: **`420`**, `handles_delta`: **`-11`** under continuous multi-subsystem load; `handles_after_first_close`: **`379`**.
    - **5-Cycle Runtime Reopen/Read/Close Symmetry**: `reopen_5_cycle_closed_handles = [471, 471, 471, 471, 471]`, **`reopen_handle_delta = 0`**, plus unit test `test_repeated_runtime_reopen_and_close_handles_stay_constant` PASS.
  - **Latencies (`p50` / `p95` ms)**: `cas_blackboard` **`3.0 / 6.27`**, `connector_idem_sync` **`22.02 / 31.22`**, `document_studio` **`60.21 / 77.79`**, `nexus_execute` **`148.52 / 180.37`**, `mesh_heartbeat` **`0.34 / 1.14`**, `restart_reopen` **`14.54 / 18.59`**.
- **Concurrencia Audio/Hilos, Recursos (`I-019`) y Precisión Numérica (`D-002`) (`test_deep_capability_proofs`)**:
  - 6 hilos concurrentes de generación/lectura WAV PCM + `ResourceGovernor(profile_name='Balanceado')` bajo telemetría `cpu_percent=91.0` (`cad_step_export` diferido `allowed=False`, `voice_dictation` admitido `allowed=True`, 0 errores, incremento de handles `<= 40`).
  - FEM 2D estructural verificado contra deflexión y fuerza axial analítica cerradas (`error relativo < 1e-6`); CFD 2D Navier-Stokes Chorin verificado en convergencia de malla `21x12 -> 41x21` hacia perfil Poiseuille (`div_l2 < 0.05`, `is_engineering_verified=True`).
