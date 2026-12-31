# AXX 0.40.0 — Autonomous Workstations Final Acceptance Matrix

- **Branch:** `codex/axx-workstations-0400`
- **Candidate Binary Commit:** `458e34c6626f442abe4607f20ab3f0a2490d9f26`
- **Desktop Version:** `0.40.0` (Android independent: `0.2.37` / `versionCode 58`)
- **Date:** `2026-12-31`
- **Windows Defender:** `AMServiceEnabled=True`, `AntivirusEnabled=True`, `RealTimeProtectionEnabled=True`
- **Owner Config Integrity (`%LOCALAPPDATA%\Axx\providers.json`):** SHA-256 `59F39440226D289FC517892AFA805A31B995B7A5BA0596DCB849C047404DFFB4` (verified byte-identical before build, after install, and after all provider tests)

## 1. Binary, Installation & CI Verification

| Artifact / Check | Exact Hash / Value | Status |
|---|---|---|
| Installer (`Axx_0.40.0_x64-setup.exe`, 507,757,914 B) | `7D437C7022978621BD7C13BFC6C315ABC708DEB92D6C0A2CDDDB99EB1E4344F0` | `NATIVE_REAL_EFFECT` |
| Built `Axx.exe` (19,820,544 B) | `0530FC19CAE26855BDB69A4E1463975A535062B22E7E0480C017F66FB05BD1F6` | `LOCAL_REAL_EFFECT` |
| Installed `Axx.exe` (`Tauri UNK->NSS`, 3-byte bundle marker) | `D219141DF4A5288E2F7C1B6C4A00927A4823631452FD29BE585BCD9EA2D3ADAD` | `NATIVE_REAL_EFFECT` |
| Built & Installed `resources\axx-backend.exe` (36,691,144 B) | `8AACAF65587F60D38D879517CE479F31F81A3234C647041C789A8ABC2E5DF728` | `NATIVE_REAL_EFFECT` |
| Backend onedir verification (`installed-files.json`) | 3,012 files + 36 license notices verified, manifest `cb4483ef…c47a1bcb` | `NATIVE_REAL_EFFECT` |
| Installed runtime boot (`installed-runtime.json`) | `INSTALLED_RUNTIME_STARTED`, private 127.0.0.1 listener, unauth `401`, registry `0.40.0`, shortcuts intact | `NATIVE_REAL_EFFECT` |
| Paired Companion gate (`build/companion-validation.json`) | `PASS` (16 contract, renderer_build, 157 backend, 90 browser, 8 file selector) | `LOCAL_REAL_EFFECT` |
| GitHub Actions — `Author policy` (`52912788245`) | `success` (30s) on `458e34c6` | `SOURCE_PASS` |
| GitHub Actions — `Desktop and phone compatibility` (`52912788097`) | `success` (8m27s) on `458e34c6` | `SOURCE_PASS` |
| GitHub Actions — `Desktop version consistency` (`52912788118`) | `in_progress` (~25m on GH runner); local `release.py check`, `test-spaces-acts-ui.cjs`, `test-quick-reply.cjs` all `PASS` | `SOURCE_PASS` (CI pending completion) |

## 2. Authorized Ollama Cloud Validation (5 Semantic Tests on Installed `axx-backend.exe`)

Constraints enforced: ONLY `axx1.1` (`deepseek-v4.1-flash:1214`) and `AXX Ultra Geometry` (`gemma4:31b`), no Kimi, no credit purchases, no permanent changes to owner `providers.json`, AX Connect 30% reserve preserved, `retries=0`, isolated temp profile (`build/workstations/ollama-five-tests.json`).

| # | Semantic Test | Connection / Model | Latency | Outcome & Verifiable Evidence | Level |
|---|---|---|---|---|---|
| 1 | Chat Turn 1 (context seed) | `axx1.1` / `deepseek-v4.1-flash:1214` (`max_tokens=1024`) | 1,062 ms | `RECIBIDO` *(note: initial probe at `max_tokens=256` hit `finish_reason=length` inside reasoning tokens; normal `max_tokens=1024` succeeded cleanly)* | `REAL_PROVIDER` |
| 2 | Chat Turn 2 (context continuity) | `axx1.1` / `deepseek-v4.1-flash:1214` (`max_tokens=1024`) | 1,125 ms | `Código LAGO-472 y proyecto AXX-WORKSTATIONS.` | `REAL_PROVIDER` |
| 3 | Magic Pen Request 1 (visual color) | `AXX Ultra Geometry` / `gemma4:31b` | 954 ms | `Rojo` (648 in / 3 out tokens, locked selection SHA-256 `6173053d…`) | `REAL_PROVIDER` |
| 4 | Magic Pen Request 2 (visual shape) | `AXX Ultra Geometry` / `gemma4:31b` | 890 ms | `Cuadrado` (328 in / 4 out tokens) | `REAL_PROVIDER` |
| 5 | Real Act Mission (`FORGE` + tools) | `axx1.1` (Ollama Cloud, 2 bounded calls) | 6,359 ms | `completed`, read `datos.csv`, wrote verified `resumen.md` (`12+18+15=45`, SHA-256 `08c55add…4da23`) | `REAL_PROVIDER` |

- **Total HTTP provider calls (including initial `max_tokens=256` diagnostic):** 8
- **Reported incremental cost:** `$0.00` (covered under existing subscription/free estimates; no credits purchased, no Kimi invoked)

## 3. Unified Capability Acceptance Matrix

| Area | Capability / Check | Evidence | Level |
|---|---|---|---|
| **Spaces Workstations (§3)** | Independent per-Act windows, move/resize/maximize/minimize/tile/restore, persistence across restart | `test-console-ui.cjs` (1440/390/1536×816), `native-final.json` (`first_ui=true`, `recovered_ui=true`) | `NATIVE_REAL_EFFECT` |
| **Spaces Workstations (§3)** | 7 panes per Act (`Escritorio`, `Consola`, `Chat`, `Herramientas`, `Actividad`, `Archivos`, `Control`), surface distinction (`Interna` / `Host` / `Remota`), honest non-desktop wording, SHA-256 evidence | `native-final-FORGE-consola.png`, `native-final-FORGE-archivos.png`, `test-spaces-studio-ui.py` (32 checks, 320–1920px, WCAG 4.5) | `NATIVE_REAL_EFFECT` |
| **Universal Console (§4)** | CMD & PowerShell in Notch + Space, `cwd`, history, incremental `?since`, `stdout`/`stderr` separation, `exit_code` (`0`, `7`), `resize` (`104×30`), Ctrl+C/stop, Unicode (`niño-uno`), ANSI clean, interactive `set /p`, PID & process cleanup | `test_console.py`, `test_workstation_security.py`, `native-final.json` (`cmd` & `powershell` PASS), `test-console-ui.cjs` | `NATIVE_REAL_EFFECT` |
| **Universal Console (§4)** | ConPTY evaluation | Evaluated: dual-pipe + `WindowsJobObject` + `/resize` + full-screen Windows handoff (`POST /window`) avoids PyInstaller/ConPTY handle leaks and Defender friction; reported honestly as `backend: "pipes"` | `LOCAL_REAL_EFFECT` |
| **Act Autonomy (§5)** | Adaptive tool hierarchy (`deterministic → native → mcp → console → opencode → model`), `tool_tier` telemetry, read-only duplicate-call loop guard, OpenCode delegation reuse without double work | `act_tools.py`, `test_act_tools.py`, `test_workstation_security.py`, `ollama-five-tests.json` (Test 5: 2 calls) | `REAL_PROVIDER` / `LOCAL_REAL_EFFECT` |
| **Security (§6)** | 10 real isolation vectors: relative/absolute traversal, junctions/symlinks, parent dir, stripped env/credentials, loopback `127.0.0.1` blocked by AppContainer, cross-Space per-Space AppContainer SID, child process killed by `WindowsJobObject`, OpenCode policy explicitly labeled supervised execution (not OS sandbox) | `test_workstation_security.py` (8/8 PASS on Windows AppContainer) | `LOCAL_REAL_EFFECT` |
| **MCP Integration (§7)** | Shared catalog, discovery, init, tool listing, JSON schema validation, stdio & streamable HTTP execution, DPAPI auth & `401` unauth rejection, timeouts, non-blocking probe, disconnect/revocation, per-Space `connection_bindings` filtering | `test_mcp_host.py`, `test_native_mcp.py`, `test_catalog_mcp_readiness.py`, `Herramientas` pane live catalog | `LOCAL_REAL_EFFECT` |
| **Human Control (§8)** | Full cycle `RUNNING → TAKEOVER_REQUESTED → HUMAN_CONTROL → RESUME_REQUESTED → RUNNING`, workspace snapshot diff (`added`/`modified`/`removed`), stale observation invalidation, live console & instruction handoff | `test_workstation_security.py`, `native-final.json` (`take_state=TAKEOVER_REQUESTED`, `held_state=HUMAN_CONTROL`, `give_state=RESUME_REQUESTED`, `added=['nuevo.txt']`) | `NATIVE_REAL_EFFECT` |
| **16-Step Autonomous + Multi-Agent (§9–10)** | Concurrent FORGE & SCOUT in isolated Spaces, distinct PIDs (`14168` vs `21136`), zero cross-Space leakage, hash-verified handoff (`6419952c…`), independent cancellation, full `Axx.exe` restart recovery | `native-final.json` (`PASS`), `test_workstation_security.py::test_multiagent_independent_cancellation` | `NATIVE_REAL_EFFECT` |
| **Server Resilience (§11)** | 16 proactively pre-warmed HTTP workers (`slow_starts=0`, `max_start_ms=15.0` on installed boot), 32-request queue, 4.1s stall served `204` (`1.07 ms` probe), 5.25s overflow bounded with clean `503` (drained socket prevents WinError 10053 RST), clean thread release | `backend/server.py`, `load.py`, `test_workstations.py`, `test_workstation_security.py`, `native-final.json` | `NATIVE_REAL_EFFECT` |
| **Archived Spaces (§12)** | Search, multi-select + Select All / Clear, dependency inspection (`missions`, `transfers`, owned vs external resources, personal protection), atomic restore, confirmed deletion of removable records without touching disk files | `test_workstations.py`, `spaces-studio.js`; owner profile read-only audit found 35 archived Spaces (10 empty `m=0,t=0,r=0`, 19 with test resources, 6 with historical missions) — all preserved untouched for owner review in UI | `LOCAL_REAL_EFFECT` |
| **Live Voice / Physical Desktop / External Accounts** | Real microphone/speakers, external third-party MCP servers, GitHub release asset publication, physical Android device | Not automated by design | `PHYSICAL_HUMAN` / `NOT_TESTED` |

## 4. Remaining Defects & Owner-Dependent Items

- **GitHub Actions `Desktop version consistency` (`52912788118`):** Still completing its ~45m runner execution at handoff; local checks for both previously failing tests (`test-spaces-acts-ui.cjs` and `test-quick-reply.cjs`) and `release.py check` passed.
- **OpenCode live external account delegation:** Excluded from automated CI/local runs to avoid consuming the owner's external OpenCode account without explicit per-run authorization (`NOT_TESTED` against live external OpenCode account; supervised policy and copy filters verified locally).
- **Owner archived Spaces (35 records in `%LOCALAPPDATA%\Axx\state.db`):** Preserved intact because creation events alone do not conclusively separate owner history; 10 empty records (`m=0, t=0, r=0`, including `RESTORE prueba`, `RESTORE regresión 22-12`, and 5 empty `Prueba de archivos`) are immediately eligible for one-click verified cleanup inside **Spaces → Archivados**.
- **GitHub Release publication & Physical Human checks:** Pending owner's visual/physical sign-off (`FINAL-0400-ACCEPTANCE-PROTOCOL.md`) before any public release publication.
