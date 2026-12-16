# AXX HYPERDRIVE Convergence Checkpoint

- Branch: `codex/axx-luna-convergence`
- HEAD: `71e09a5eaa2668a70bad17d1e278c2b81cb7243b` (7 commits ahead of `origin/codex/axx-luna-convergence`)
- Base releases preserved: `0.25.0` (`c2bfed101719b84c2fdea3753b54a6ed79a45bc6`), `0.26.0` (`b63f1d7`), `0.27.0` (`fe66ff5`), `0.28.0` (`8c9bb3e`)
- Candidate target: `0.29.0` (AXX Human Experience + PROJECT OMEGA III Universal Autonomy)
- Reference host hardware (measured): `Intel64 Family 6 Model 154 Stepping 4` (i7-1255U, 12 logical CPUs, 16 GB RAM, Intel Iris Xe Graphics; no dedicated NVIDIA GPU)
- Active continuity document: `docs/hyperdrive/PROJECT_INFINITY.md`
- Previous branch reference: `codex/axx-hyperdrive` (superseded by `codex/axx-luna-convergence`)

## Gate Commits

| Gate | Commit | Scope |
| --- | --- | --- |
| G0 + G1 | `8e3fc0425060b129ec0ead1ab4c21c15713087bf` | `THIRD_PARTY_NOTICES.md` (Spacedive `01903331d`, Opensky `681c34405`, DeskDive `0f887c190`), `syndicate.py` `refresh_bindings` / team routines / `verified_summary`, `routines.py` + `http_api.py` `cost_ledger` & `paused_budget_exceeded` |
| G2 | `15c5f45f5a5d84baa6e6296e1580e432` | `smart_pointing.py`, `command_language.py` zero-inference + Dominican Spanish + follow-up state, `fast_path.py`, desktop media key, `TakeoverTracker` + `WM_MOUSEMOVE` physical cancel |
| G3 | `8899f5c795f1aa29e1804e62a9ab74261526bfe9` | `hyperdrive_session.py` (12 runtime states, `HaltController`, `barge_in_correction`, history compression, snapshot/restore), `computer_vision.py` visual stabilization, `sentinel.py` offscreen/password filtering, `mobile/voice.py` `FastVoiceIntentTracker` |
| G4 | `e547162d23c73339e71967839d022ed2fa14712d` | `src-tauri/src/native_capture.rs`, `backend/actions/native_capture.py` (Win32 GDI/DIB reusable surface, Per-Monitor V2 DPI), `verification_engine.py`, `hyperdrive_contract.py`, `act_computer.py` |
| G5 | `6abab9bbd4fa2e6e78b8970b12ccde269a594c8a` | `docs/hyperdrive/SPECIALIZED-MODELS-EVAL.md` (`Dexter-1-0.8B` & `VLX-Decide-1.0-2B` VRAM/license analysis), `backend/actions/local_motor.py` (`LocalMotorRouter`) |
| G6 | `2043bd1b4415301f5bb0cc88645a852936aadc07` | `resource_governor.py` (`laptop_iris_xe`, `desktop_rtx_8gb`, VRAM admission), `backend/inference/escalation.py` (3 tiers, 30% ChatGPT reserve, HTTP 401 circuit breaker) |
| G7 | `4abf83bce48f0357e05270d299884f9102073ab0` | `routines.py` `trigger_meta_json` migration, `routine_composer.py` (compose, validate, simulate, scheduler E2E, skill promotion) |
| G8 | `8b65c3a795f1aa29eb1134ba9e965cbd6ed036d1` | `hyperdrive_session.py` ES labels/`status_payload`, `http_api.py` `/axx-api/agents/v1/hyperdrive/{status,interrupt,correct}`, `notch-projections.js`, `windows_input.py` lazy `_takeover()` |
| G9 prep | `72bf1f721bb2e3629e1804e62a9ab742611d10d7` | Admit strictly read-only `inspect` in `ResidentUIAPool`, `uia_resident_worker.ps1`, `uia_worker.ps1`, `windows_automation.py` |

## G9 Verification Receipts (`72bf1f7`)

- **Python 19-module suite**: `Ran 131 tests in 170.704s — OK (skipped=3)` (`PY_SUITE_EXIT=0`).
- **Rust Cargo tests** (`cargo test --manifest-path src-tauri/Cargo.toml`): `app_lib` 34 passed / 0 failed / 2 ignored (interactive desktop & breakaway helpers), `anchor_stability_challenge_test` 4 passed, `cursor_throttling_test` 6 passed, `transparent_clickthrough_challenge_test` 5 passed (`49 passed, 0 failed, 2 ignored`, `CARGO_EXIT=0`).
- **Companion Compatibility** (`validate_companion.py` on `8b65c3a`): `contract` 15/15 OK, `renderer_build` OK, `backend_tests` 155 OK (skipped=1), `browser_tests` 89 OK, `desktop file selector` 8 OK (`PASS`). Final `0.26.0` run is executed before release build.
- **Native Benchmarks** (`scripts/benchmark-hyperdrive-native.py` -> `build/hyperdrive/bench-g9-final.json`, 20 iterations, clean tree):
  - `capture_win32_gdi_dib_window_ms`: `p50=16.504 ms`, `p95=22.624 ms`, `cold=46.683 ms` (vs legacy UIA worker `p95=1125.543 ms`)
  - `capture_win32_gdi_dib_region_ms`: `p50=16.908 ms`, `p95=18.124 ms`
  - `uia_inspect_cold_ms`: `183.395 ms`; `uia_inspect_warm_ms`: `p50=16.997 ms`, `p95=30.317 ms` (down from `739.644 ms` / `842.359 ms` pre-resident `inspect`)
  - `zero_inference_resolve_ms`: `p50=0.169 ms`, `p95=2.358 ms`, 0 LLM calls
  - `physical_takeover_cancel_ms`: `p50=0.004 ms`, `p95=0.013 ms`
  - `verification_engine_ms`: `p50=0.006 ms`, `p95=0.014 ms`
- **Command Benchmarks** (`scripts/benchmark-hyperdrive.py --count 20` -> `build/hyperdrive/bench-g9-commands.json`):
  - `prepare`: `p50=1.691 ms`, `p95=2.391 ms`; `execute_with_receipt`: `p50=22.422 ms`, `p95=26.515 ms`
  - `total_with_readback`: `p50=24.323 ms`, `p95=28.332 ms`; `cancel_prepared`: `p95=1.656 ms`; `replay`: `p95=0.146 ms`; `model_calls=0`
- **Provider Read-Only Probes**:
  - **Ollama local manifests**: `llama3.2:1b`, `qwen2.5:latest`, `qwen2.5:7b-instruct`. `python -m backend.inference.tests.live_ollama`: `llama3.2:1b` passed 6/6 fixtures (`OLLAMA_EXIT=0`, inference `703–1516 ms`). `backend.tests.live_syndicate` with `llama3.2:1b` returned `failed` because `llama3.2:1b` emitted a Spanish refusal on `"Extrae el código..."`, which `verified_summary()` correctly rejected; the exact same SYNDICATE ATLAS routine flow executed against installed local `qwen2.5:latest` completed with `status=completed`, `summary="〔ATLAS · qwen2.5:latest〕\nLIRIO-817"`.
  - **ChatGPT Connect (`CodexProvider` / `codex` CLI `0.160.0`)**: authenticated (`planType: plus`), catalog `['gpt-6.1-terra', 'gpt-6.1-sol', 'gpt-6-astra', 'gpt-6-sol', 'gpt-6-luna', 'gpt-5.6-luna']`; `account/rateLimits/read` reports `300m` window `100% used (0% remaining)`, `10080m` window `94% used (6% remaining)`, `personal_reserve_percent=30`, `ordinary_usage_allowed=false`.
- **Hardware & Scope Notes**:
  - Dedicated RTX 4060 Ti (8 GB) GPU/VRAM tests were not executed on this laptop host (i7-1255U / Iris Xe).
  - Android APK build and physical device acceptance remain independent.

## 0.27.0 Candidate — SYNDICATE Cloud Edition + PROJECT OMEGA

- **Ollama Cloud Vault Recovery**: Verified valid key `AXX_API_72B24B6857FDD7EEDD8728D3` (`HTTP 200` on `https://ollama.com/v1/chat/completions`, 28 catalog models, SSE streaming `mimo-v2.6-flash`, tool calling `minimax-m3.1-flash`, vision `glm-5.3-flash`). Expired key `axxx3` returns `401` and triggers single-probe circuit breaker.
- **SYNDICATE Operational Cloud Catalog**: `syndicate_catalog.py` & `syndicate.py` mapped 12 Acts + AXX coordinator to live Ollama Cloud IDs, added `authorize_operational_syndicate`, `build_team_graph`, and `/axx-api/agents/v1/syndicate/authorize` + `/axx-api/agents/v1/omega/{runs,status}`.
- **Intelligent Routine Composer**: `routine_composer.py` added `compile_routine_spec_intelligent`, `check_file_trigger_and_dispatch` with SQLite `routine_file_triggers` SHA-256 deduplication and restart recovery.
- **PROJECT OMEGA Verification**:
  - Targeted unittest suite (`test_syndicate`, `test_syndicate_operational`, `test_hyperdrive_g7_routines`, `test_routine_composer_intelligent`, `test_omega_pipeline`): `15 tests OK` (0 failures).
  - `OMEGA QUICK` (`omega-quick-20261215-195232-ddd8ea`): `26 PASS, 0 FAIL, 0 BLOCKED, 1 NOT_VERIFIED` (`OMEGA-10` deferred to `profile=live`); decodable `full-recording.mp4` (`9.0 s`, `3,928,600` bytes) + `highlight.mp4` (`4,201,315` bytes) + 45 SHA-256 checksums. Fixed `recorder.snap()` tuple unpacking before `0.27.0` build & `OMEGA LIVE`.
  - `OMEGA LIVE` (`build/omega/runs/omega-live-20261215-204959-1bf7c1`): `27/27 PASS, 0 FAIL, 0 BLOCKED`, 12/15 Ollama Cloud calls across 7 models, `48.4 s` / `24,472,541` bytes `full-recording.mp4`, `52` checksums, published `v0.27.0` (`fe66ff5`).

## 0.28.0 Candidate — AXX Ambient Experience & PROJECT OMEGA II True Native Autonomy

- **Ambient Perimeter & Native UX (`ambient_state.py`, `1.AXX/ambient-perimeter.html`, `src-tauri/src/ambient.rs`, `acts-studio.js`, `notch-projections.js`, `axx-prefs.js`, `adaptive-performance-engine.js`)**:
  - Replaced default Tkinter corner HUD (`OmegaOverlayProcess` `diagnostic_hud=False`) with GPU-composited click-through `WS_EX_TRANSPARENT | WS_EX_NOACTIVATE` Ambient Perimeter, 5 visual modes (`minimal`, `ambient`, `immersive`, `focus`, `diagnostic`), 16 authentic runtime states + `disconnected`, zero forced `offsetWidth` reflows, live metamorphic 3D `Axx.actAvatar` bindings, and 0-LLM conversational preference resolution (`resolve_preference_intent`).
- **True Native Autonomy & Isolation (`mission_engine.py`, `code_sandbox.py`, `nexus_skills.py`, `context_compactor.py`, `http_api.py`, `router.py`, `adapter.py`)**:
  - `AutonomousMissionEngine` routes exclusively through `InferenceAdapter` (Ollama Cloud `axx 11`, HTTP 401 circuit breaker, max 2 concurrent calls, atomic budget reservation, zero hardcoded FORGE/PRISM fallbacks), hardened Win32 Job Object + `sys.addaudithook` sandbox, background `axx-routine-scheduler` file-change execution across restarts, and canonical Nexus skill promotion & post-restart REFLEX 0-LLM recovery.
- **OMEGA II Gate G8 Pre-Build Verification**:
  - Rust (`cargo test --manifest-path src-tauri/Cargo.toml`): `49 passed, 0 failed, 2 ignored`.
  - Python 5-module targeted suite (`test_code_sandbox`, `test_ambient_experience`, `test_omega2_autonomy`, `test_syndicate_operational`, `test_routine_composer_intelligent`): `14 tests OK`.
  - Node UI checks (`test-graphics-perf.cjs` 4/4, `test-interface-theme.cjs` 11 palettes, `test-notch-agent-widgets.cjs`): `PASS`.
  - Published `v0.28.0` (`8c9bb3e`) after `omega2-live-20261215-235157-8b47f7` (`20/20 PASS`, `9,797` tokens / `$0.013133`).

## 0.29.0 Candidate — AXX Human Experience & PROJECT OMEGA III Universal Autonomy

- **Universal Mission Engine & 12 Operational Acts (`mission_engine.py`, `specialist_executors.py`, `context_compactor.py`, `http_api.py`)**:
  - Workspace-scoped plan cache, in-mission prompt deduplication, `pause`/`resume`/`cancel`/`correct` mission controls, universal `FORGE` (bugfix + CSV + Code Studio), `PRISM` (8+ piece modular furniture + partial single-part edit + BOM + Blender 4.5 verification), `LEDGER` (discounts/taxes/warnings + 0-LLM delta), `CHRONOS` (priorities + 0-LLM single-task move), `SCOUT` (contradictions + prompt-injection defense), `MUSE` (brand kit + SVG + HTML), `PULSE` (full AXX process-tree telemetry + safe cleanup), `OPERATOR` (real Notepad + Win32 fixture), `ARCHIVE` (isolated index), `SENTINEL` (0-LLM deterministic audit), and `FLOW` (universal folder-watch triage across full restart).
- **ChatGPT AX Connect + Autonomous Nexus Learning (`nexus_skills.py`, `mission_engine.py`)**:
  - Canonical `CodexProvider` integration with official quota read, 30% reserve enforcement (`BLOCKED_PROVIDER_QUOTA`), Act-level binding, controlled Ollama Cloud vs ChatGPT comparison, plus autonomous holdout-validated Nexus skill promotion & rollback with zero manual evaluator registration.
- **Multi-Monitor Ambient, Organic Motion & Telemetry (`src-tauri/src/ambient.rs`, `ambient-perimeter.html`, `ambient_state.py`, `command_language.py`, `acts-studio.js`, `adaptive-performance-engine.js`, `axx-prefs.js`)**:
  - Monitor-targeted Ambient Perimeter, foreground `quiet_apps` suppression, damped spring Act avatar motion, RAF frame-time telemetry (`p50/p95/p99`, dropped frames, long tasks), searchable settings catalog, global/group/individual Act override precedence, and conversational Undo/Redo.
- **PROJECT OMEGA III Suite (`run_omega_v3.py`, `verify_omega_v3.py`, `omega_v3_report.py`)**:
  - Profiles `quick`, `connect`, and `full`, gates `G0..G21`, `capability-matrix.json`, immutable SHA-256 verification, `REPORT_V3.html`, and `SUMMARY_V3.md`.

## Recovery State (2026-12-16)

- Working tree clean on `codex/axx-luna-convergence` at `71e09a5`.
- Installed `Axx.exe` currently at `%LOCALAPPDATA%\Programs\Axx\Axx.exe` with SHA256 `0B0EAC3590E2146C6E30A18200A3E88DB9E089EAFD03F8D97C3AC9A43E1366C8`.
- Last local build receipt (`build/release-0.29.0/build-result.json`) points to source commit `d52ba72` and reports executable SHA256 `B29CE98117AFFAB86A4DD519489E788F77A84FD27DD49044765C9FE0071784EA`; installed-runtime receipt reports `6AA9923B0E22880EF9B7954AC868A8C932896BB0EB495B7543BF1AC6F7B25437`. These do not match the currently installed binary.
- `release.json` root still shows `0.28.0`; `v0.29.0` has not been published to GitHub.
- `build/omega4/runs/omega4-visual-71e09a5` contains the latest OMEGA IV partial acceptance (PARTIAL, many `NOT_VERIFIED` / `PASS_SOURCE_FIXTURE` SPC items).
- OMEGA III FULL acceptance against the currently installed binary is pending.
- Next work: reconcile installed binary origin, update `PROJECT_INFINITY.md`, run OMEGA III FULL, then proceed with AXX Spaces integration.

