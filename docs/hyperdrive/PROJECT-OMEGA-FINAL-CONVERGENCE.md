# PROJECT AXX — OMEGA FINAL CONVERGENCE (`0.40.0`)

**Repository:** `https://github.com/luigilaxmaster-coder/AXX`  
**Branch:** `codex/axx-workstations-0400`  
**Installed Binary Commit:** `e61465a763613f94d753eda690ef1ae6e7d4d3ce` (`source_tree_clean: true`)  
**Desktop Version:** `0.40.0` (Android independent: `0.2.37` / code `58`)  
**Hardware:** Acer Spin SP314-55N — Intel Core i7-1255U, 16 GB RAM, Intel Iris Xe, Windows 11  
**Structured Acceptance Receipt:** `docs/hyperdrive/omega-final-acceptance.json` (exact copy of `build/release-omega-final/omega-final-acceptance.json`)

---

## 1. Effective Architecture & Canonical Authorities Preserved

No parallel runtimes were created; all fixes converged onto existing canonical owners:

| Capability | Backend Authority | Frontend Owner | Config / Policy Source | Status |
| --- | --- | --- | --- | --- |
| LIVE Realtime (SkyDive/Freefall) | `backend/live/service.py`, `turn_trace.py`, `unified.py`, `native_live.py` | `1.AXX/scripts/live/freefall-live.js`, `Axx.html` | `%LOCALAPPDATA%\Axx\state.db` (`axx_live_profile`) | `VERIFIED_REAL` (hybrid/native/visual); acoustic `PHYSICAL_HUMAN` |
| Streaming Inference & Capability Router | `backend/inference/adapter.py`, `router.py`, `ollama_cloud.py` | `Axx.html` (`BrainClient`) | `%LOCALAPPDATA%\Axx\providers.json` + DPAPI Vault | `VERIFIED_REAL` |
| Local ASR (`canary-180m-flash`) | `backend/speech/offline_asr.py`, `dominican_asr_lexicon.py` | `freefall-live.js` | `%LOCALAPPDATA%\Axx\evolution3\omnis_cognitive.db` | `VERIFIED_REAL` (real Spanish audio); owner live voice `PHYSICAL_HUMAN` |
| Local TTS (`piper:axx-morcito-es`) | `backend/speech/piper_tts.py`, `backend/server.py` | `Axx.html` (`symbiosis.reader`) | `axx_live_profile` (`tts.voice = piper`) | `VERIFIED_REAL` |
| Visual Perception & Control | `backend/actions/native_capture.py`, `backend/live/runtime_adapter.py`, `backend/sentinel.py` | `freefall-live.js`, `Axx.html` | Permission Broker (`AXX LIVE — PERSONAL` `P6`/`I2`) | `VERIFIED_REAL` |
| Autonomous Acts (12 profiles) | `backend/agents/http_api.py`, `registry`, `autopilot`, TaskGraph | `1.AXX/scripts/spaces/*` | `state.db` + `evolution3/` | `VERIFIED_REAL` |
| Spaces & Universal Console | `backend/workspaces/spaces.py`, `consoles.py`, `leases.py` | `1.AXX/scripts/spaces/act-desktop.js` | `state.db` + per-Space isolated roots | `VERIFIED_REAL` |
| OpenCode & MCP | `opencode v2.5.1` (`npm\opencode.ps1`), `backend/mcp_host` | `Spaces` / `Universal Connections` | Vault + Permission Broker | `IMPLEMENTED` / `NATIVE_REAL_EFFECT` |
| Magic Pen | `backend/magic_pen` (25 geometric skills + recipes) | `Axx.html` / Magic Pen UI | `providers.json` (`AXX Ultra Geometry`) | `VERIFIED_REAL` |
| Notch & Design Studio | `src-tauri/` resident host (`native_surface.ready=true`) | `1.AXX/scripts/notch/*`, `mobile/design-baseline.json` | Owner preferences | `VERIFIED_REAL` |
| Companion (Desktop/Phone Gate) | `backend/mobile/gateway.py` | `mobile/` | `mobile/design-baseline.json` (`271/271` PASS) | `SOURCE_PASS` / physical phone `PHYSICAL_HUMAN` |

---

## 2. Root Defects Resolved Across SkyDive Restore & OMEGA Parity

1. **Event-driven streaming & dispatch (zero polling):**
   - `backend/inference/adapter.py`: replaced `30 ms` `time.sleep` polling in `adapter.partial()` with `threading.Condition` (`ActiveRequest.partial_cond`) waking immediately when a streaming token arrives or finishes.
   - `1.AXX/scripts/live/freefall-live.js` + `1.AXX/Axx.html`: replaced `25 ms` polling loops in `dispatchFollowup()` with event-driven promises (`S.tts.idleWaiters` + `window` `'axx-companion-idle'` event).
2. **Honest component readiness & real ASR model reporting:**
   - `backend/live/service.py`: `create_session()` reports actual active ASR model (`canary-180m-flash-Q8_0.gguf`, not hardcoded `faster-whisper-base`); `_speech_status()` preserves `ready` and `worker_alive`; `live_readiness()` reports `WARMING` while cold and `READY` + `all_warm=true` only when both ASR and Piper workers are warm.
3. **True Level-2/Level-3 multimodal visual comprehension (`capture_window_fast` → `image_url`):**
   - `backend/live/service.py` (`_build_live_context`) + `1.AXX/Axx.html`: when `needs_visual_frame=true` under authorized `PERSONAL (P6)` observation (excluding password managers/sensitive titles), captures the live window via Win32 `capture_window_fast` and attaches the bounded JPEG `image_url` directly to the multimodal turn for `gemma4:31b` (without persisting base64 into chat history).
4. **Owner zero-friction PERSONAL configuration & official Gemini reconciliation:**
   - Backups stored at `%LOCALAPPDATA%\Axx\backups\skydive-restore-20261231\` and `skydive-parity-20261231\`.
   - `providers.json` validated via `Router._validate_config`: `AXX Ultra Geometry` (`gemma4:31b`, priority 100) → `axx1.1` (`deepseek-v4.1-flash:1214`, priority 85); `axxx3` excluded from automatic selection (`candidate_only: true`) while preserving its entry/key; zero Kimi; `allow_paid: false`; 30% AX Connect reserve.
   - `omnis_cognitive.db`: `dictation` set to already-installed `canary-180m-flash` (`transcribe-cpp`, `sha256_verified=1`).
   - Gemini Native dead-PID hold (`9cf0ccb2b8c04e44a916682816a86a72`, PID `9232`) reconciled via official `NativeLiveMeter.charge_unresolved()` (`charged_usd: 0.481195`, `unresolved_reservations: 0`, zero billing rows deleted, `engine.mode = 'hybrid'`, `paid_usage_authorized = false`).

---

## 3. Real Measured Evidence on Installed `0.40.0` (`e61465a7`)

All measurements below were captured directly against installed `%LOCALAPPDATA%\Programs\Axx\resources\axx-backend.exe` (`4F3B2116F2E9CB94475D95B490AAB076A7976543FACCD7B04F3F39D43F2066BF`) and installed `Axx.exe` (`3E27F31E8BD7BE1CDE379549A8F826CEF8479D9E098F708C72CF75354E74A160`):

### 3.1 Random-Content Visual SkyDive Test (Section 04.5 — `L09/L10/SD-05`)
- **Test window:** Native Win32 `tkinter` window generated live with random code **`OM-MV7E`**, 4 randomly colored shapes (`AMARILLO`, `VERDE`, `MORADO`, `AZUL`), and an interactive button (`CONFIRMAR ACCION`).
- **Capture:** Win32 `capture_window_fast` (`print_window`, `870×599` JPEG) sent to `AXX Ultra Geometry` (`gemma4:31b`) with **zero hint of the code or colors in the prompt**.
- **Model response (`HTTP 200`, `1,158.0 ms`):**
  > *"El código exacto es **OM-MV7E**. Las cuatro figuras son: un círculo amarillo, un cuadrado verde, un triángulo púrpura y un rectángulo azul."*
- **Verified action:** Click dispatched to the button → window state flipped to `ACCION_VERIFICADA` (`button_click_verified: true`). Classification: **`REAL_PROVIDER`**.

### 3.2 Contextual Memory & Streaming Piper Segment Synthesis (`L06/SD-09`)
- **Recall:** Retrieved **`ALFA-742`** and **`reportes`** accurately (`memory_ok: true`).
- **Streaming timings (no bridge phrases counted; single real sample — not reported as p95):**
  - `first_partial_ms` (event-driven `adapter.partial`): **`1,139.72 ms`** (arrived before `full_reply_ms = 1,417.22 ms`)
  - First semantic sentence (`"El código del proyecto es ALFA-742."`) synthesized by warm `piper:axx-morcito-es` in **`425.09 ms`** → first useful spoken audio ready at **`1,584.19 ms`**.

### 3.3 Real Concurrent FORGE Execution, Supervision & Deliverable (`L11/SD-10`, `A07/SD-11/SD-12`, `S10/S11/SD-13`)
- Created FORGE Space (`e000cdcfd1a64e69b7c81c45f2283047`) + PowerShell console (`PID 17368`) running a 1.8 s command writing `omega_deliverable.txt`.
- While FORGE was actively running (`forge_still_running_during_live: true`), LIVE answered `"¿Cuánto es 24 por 5?"` → `"Son 120."` concurrently in **`20.03 ms`**.
- Deliverable verified on disk (`OMEGA_FORGE_DELIVERABLE_OK PID=17368`) and observed in real console output (`console_observed: true`, `space_detail_ok: true`).
- Full `control.takeover` → `control.release` (`owner_confirmed`, `takeover_epoch`, `generation`) passed under owner's real **`AXX LIVE — PERSONAL (P6/I2)`** profile.

### 3.4 Component Latencies, ASR, Resources & Regressions
- **Session activation:** `44.31 ms`; honest `WARMING` (`cold_all_warm: false`) → `READY` (`all_warm: true`, `asr_warm_wall_ms: 114.39 ms`, `tts_warm_wall_ms: 114.39 ms`).
- **Canary-180M-Flash real Spanish audio (`L02/P14`):** `404.64 ms` → exact transcript `"mira eso, ¿qué código aparece en la pantalla?"`.
- **Deterministic local answers (`n=10` real samples):** `p50 = 26.24 ms`, `p95 = 36.26 ms` (Target p95 ≤ 100 ms: **PASS**).
- **Acer Spin resource footprint (installed `axx-backend.exe`):** `working_set = 174.4 MB`, `threads = 60`, `0` orphan processes after shutdown.
- **Automated suites on `e61465a7`:** `109/109` LIVE/SkyDive `unittest` PASS, `3/3` Chromium UI regressions (`test-console-ui.cjs`, `test-spaces-acts-ui.cjs`, `test-quick-reply.cjs`) PASS, **Companion Gate `271/271` PASS**, `install-verified-windows.ps1` **PASS** (`INSTALLED_RUNTIME_STARTED`, `native_window_visible: true`, `3,012` bundle files verified), Windows Defender active (`AntivirusEnabled=true`, `RealTimeProtectionEnabled=true`).
- **GitHub Actions (`e61465a7`):** `Author policy` **PASS**, `Desktop and phone compatibility` **PASS**.

---

## 4. Hashes, Honest Blockers & Remaining Owner Physical Checks

- **Commit:** `e61465a763613f94d753eda690ef1ae6e7d4d3ce`
- **Installer (`Axx_0.40.0_x64-setup.exe`):** `7FC87BCBE362E5D1F3F7AF16CE6AA8929D5229707016AC2194DAF69AE7558EEA` (507,778,807 bytes)
- **Installed `Axx.exe`:** `3E27F31E8BD7BE1CDE379549A8F826CEF8479D9E098F708C72CF75354E74A160`
- **Installed `axx-backend.exe`:** `4F3B2116F2E9CB94475D95B490AAB076A7976543FACCD7B04F3F39D43F2066BF`
- **`release_ready`:** `false` (honestly held pending owner physical verification per Section 25):
  1. `L04 / SD-03`: Acoustic microphone/speaker barge-in and AEC verification on physical Acer Spin hardware (`PHYSICAL_HUMAN`).
  2. `L07 / SD-17`: Live spoken Dominican Spanish voice recognition by the owner (`PHYSICAL_HUMAN`).
  3. `SD-14`: Interactive multi-app switching during a live voice/screen session (`PHYSICAL_HUMAN`).
  4. `P12`: Physical Android Companion device pairing/validation on LAN (`PHYSICAL_HUMAN`).
