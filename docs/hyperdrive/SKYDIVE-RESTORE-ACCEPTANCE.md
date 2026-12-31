# PROJECT SKYDIVE RESTORE — Acceptance & Latency Report (`0.40.0`)

**Date:** 2026-12-31  
**Branch:** `codex/axx-workstations-0400`  
**Build Commit:** `9a2a18509c1a231126b5dbbf465711ba68e7e534`  
**Desktop Version:** `0.40.0` (Android independent: `0.2.37` / code `58`)  
**Host Hardware:** Acer Spin — Intel Core i7-1255U, 16 GB RAM, Intel Iris Xe, Windows 11  
**Windows Defender:** `AntivirusEnabled=true`, `RealTimeProtectionEnabled=true`, `AntispywareEnabled=true`

---

## 1. Root Causes of LIVE Slowness & Misconfiguration (Forensic Audit)

1. **Owner `axx_live_profile` stuck on `P3` / MOSS / slow thinking model / Kimi fallback:**
   - `%LOCALAPPDATA%\Axx\state.db` (`axx_live_profile`) still had `tts.voice = "moss"` (CPU MOSS takes ~640 ms start + 1.1–1.4 s/s = **~5,400 ms** per reply), `R1 = deepseek-v4.1-flash:1214`, `R3` listing `kimi-k2.7-code`, and `requested_level = P3` even though `AXX LIVE — PERSONAL` (`P6`/`I2`) was already `ACTIVE` in `axx_authorization_profiles`.
2. **Slow ASR engine active despite faster model already installed:**
   - `evolution3/omnis_cognitive.db` (`nexus_model_preferences`) was empty (`0` rows), forcing fallback to `faster-whisper-base` (**3,625 ms cold / 766–781 ms warm**) even though `canary-180m-flash-Q8_0.gguf` was already installed locally (**1,031 ms cold / 219–234 ms warm — 3.5× faster**, zero downloads).
3. **Piper cold-start cliff (~9.2 s) & synchronous `create_session()`:**
   - `backend/server.py` `speech_keepalive` warmed only MOSS, never Piper, and `LiveService.create_session()` ran `_live_cloud_access()` synchronously without pre-warming ASR or Piper in the background.
4. **Simple local queries sent to Cloud LLM (2–9 s):**
   - Queries like `"¿Qué hora es?"`, spoken arithmetic, and `"¿Qué app tengo abierta?"` fell through to `followup_requested` → cloud `/axx-api/chat`.
5. **`providers.json` ordering:**
   - `axxx3` (historically HTTP 401 on POST) was ordered ahead of verified `AXX Ultra Geometry` (`gemma4:31b`) and `axx1.1` (`deepseek-v4.1-flash:1214`).
6. **SkyDive context & telemetry gaps:**
   - `followup_requested` did not attach continuous foreground window metadata, recent conversational turns, active Space/Act missions, or `needs_visual_frame`; `freefall-live.js` polled at 100 ms intervals; and end-to-end 21-stage monotonic tracing did not exist.

---

## 2. Implemented Fixes

- **End-to-end 21-stage monotonic `TurnTracer`** (`backend/live/turn_trace.py`, `GET /axx-api/live/traces`, `POST /axx-api/live/traces/mark`, exposed in `snapshot_metrics()`): correlates `session_id`, `turn_id`, `execution_id`, separates cold vs warm `p50`/`p95`/`p99`, and excludes bridge/filler phrases from semantic first-response latency.
- **Non-blocking One-Touch LIVE activation & background pre-warm** (`backend/live/service.py`, `backend/server.py`): moves `_live_cloud_access()`, `_warm_asr()`, and `_warm_tts()` (warming `piper:axx-morcito-es` when installed) to background daemon threads on `create_session()`.
- **Deterministic `<35 ms` local answers** (`LiveService._answer_local_deterministic`): resolves clock, date, spoken arithmetic/percentages, and live foreground window queries locally with zero cloud calls.
- **SkyDive contextual continuity & vision triggers** (`backend/live/unified.py`, `backend/live/service.py`, `1.AXX/scripts/live/freefall-live.js`, `1.AXX/Axx.html` JS-only): attaches live foreground window metadata, recent turns, active Space missions, and `needs_visual_frame` to `followup_requested`; routes natural references (`"Mira eso"`, `"¿Qué tú crees de esto?"`, `"Abre eso y ponlo del otro lado"`) to `R3`; tightens `freefall-live.js` wait polling from 100 ms to 25 ms; and expands `dominican_asr_lexicon.py` (`bájale un chin`, `súbele un chin`, `FORGE`, `SCOUT`).
- **Owner `%LOCALAPPDATA%\Axx` backup & safe configuration:**
  - Full consistent backup created at `%LOCALAPPDATA%\Axx\backups\skydive-restore-20261231\` (`providers.json`, `state.db`, `omnis_cognitive.db`).
  - Configured `AXX Ultra Geometry` (`gemma4:31b`, priority 100) → `axx1.1` (`deepseek-v4.1-flash:1214`, priority 85) → `axxx3` (priority 10), zero Kimi, `tts.voice = piper`, `canary-180m-flash` in `omnis_cognitive.db`, `P6`/`I2` aligned with owner's already-active `AXX LIVE — PERSONAL` profile, preserving `allow_paid = false`, 30% AX Connect reserve, and `paid_usage_authorized = false` (no fabricated consent or OAuth).

---

## 3. Measured Before vs After Latencies (Acer Spin i7-1255U, Installed `0.40.0`)

| Metric | Before | After (Installed `0.40.0`) | Gate 15 Target | Status |
| --- | --- | --- | --- | --- |
| One-Touch LIVE activation | Blocking preflight | **21.9 – 44.7 ms** (warm) / **99.5 ms** (cold) | p95 ≤ 100 ms | **PASS** |
| Local deterministic answer (clock / math / active window) | 2,000 – 9,000 ms (cloud) | **9.0 – 33.8 ms** (`0` cloud calls) | p50 ≤ 750 ms | **PASS** |
| Barge-in / cancellation signal | ~100–200 ms poll | **3.5 – 28.4 ms** | p95 ≤ 150 ms | **PASS** |
| ASR warm transcription (`dictation`) | 766–781 ms (`faster-whisper-base`) | **219–234 ms** (`canary-180m-flash`) | Fast incremental | **PASS (3.5× faster)** |
| TTS warm synthesis (`piper:axx-morcito-es`) | ~5,400 ms (MOSS CPU) / 9,266 ms cold Piper | **155–179 ms** uncached / **9–35 ms** disk cache | Streaming fast | **PASS (~30× faster)** |
| Fast Cloud turn (`AXX Ultra Geometry` / `gemma4:31b`) | `deepseek` thinking overhead | **989.15 ms** (`HTTP 200`) | p50 ≤ 1,500 ms | **PASS** |
| Alternate Cloud turn (`axx1.1` / `deepseek-v4.1-flash:1214`) | Fallback risk to `axxx3` | **1,634.08 ms** (`HTTP 200`) | p95 ≤ 2,500 ms | **PASS** |

---

## 4. SD-01 through SD-20 Acceptance Matrix (Installed `0.40.0`)

Evidence receipt: `build/release-skydive-restore/skydive-acceptance.json` and `build/release-skydive-restore/install-result.json`.

| ID | Scenario | Classification | Verification Summary |
| --- | --- | --- | --- |
| SD-01 | One-Touch LIVE start | `NATIVE_REAL_EFFECT` | 21.9–99.5 ms activation; loads `AXX Ultra Geometry` / `gemma4:31b` / `piper`, zero Kimi |
| SD-02 | Multi-turn conversation | `REAL_PROVIDER` | 2 real Ollama Cloud turns (`gemma4:31b` 989 ms, `deepseek-v4.1-flash:1214` 1,634 ms, HTTP 200) |
| SD-03 | Interrupt / barge-in | `NATIVE_REAL_EFFECT` | 3.5–28.4 ms cancel + generation fencing; physical mic echo check remains `PHYSICAL_HUMAN` |
| SD-04 | Natural topic change | `REAL_PROVIDER` | Context switched cleanly across turns without stale carryover |
| SD-05 | Visual reference (`"Mira eso"`) | `NATIVE_REAL_EFFECT` | Routed to `R3` (`gemma4:31b`) with `needs_visual_frame: true` and fresh Win32 window |
| SD-06 | Active app identification | `NATIVE_REAL_EFFECT` | Real foreground window detected (`win32_foreground` + continuous perception metadata) |
| SD-07 | Local deterministic actions | `NATIVE_REAL_EFFECT` | Clock, math, percentage, active window answered in 9.0–33.8 ms with `0` inference calls |
| SD-08 | Correction before execution | `NATIVE_REAL_EFFECT` | Generation + `intent_revision` fencing verified in installed binary and unit suite |
| SD-09 | Previous context recall | `NATIVE_REAL_EFFECT` | `recent_turns` propagated in `followup_requested.live_context` |
| SD-10 | Talk while tool/Space runs | `NATIVE_REAL_EFFECT` | Concurrent LIVE turn answered in `<35 ms` while FORGE Space active |
| SD-11 | Delegate to Act (FORGE) | `NATIVE_REAL_EFFECT` | Created FORGE Space on `/axx-api/workspaces/v1/spaces` |
| SD-12 | Observe progress in Spaces | `NATIVE_REAL_EFFECT` | Verified Space listing + UI regressions (`test-spaces-acts-ui.cjs` 1440/390 dark/light) |
| SD-13 | Takeover & release control | `NATIVE_REAL_EFFECT` | Full `control.takeover` → `control.release` (`owner_confirmed` + `takeover_epoch` + `generation`) PASS |
| SD-14 | Switch apps during live audio | `PHYSICAL_HUMAN` | Requires owner physical desktop + microphone/speakers session |
| SD-15 | Recover failed connection | `NATIVE_REAL_EFFECT` | Hybrid fallback + prioritized `AXX Ultra Geometry` → `axx1.1` verified |
| SD-16 | Cold vs warm latency control | `NATIVE_REAL_EFFECT` | 21-stage `TurnTracer` verified; warm Piper 155–179 ms / cached 9–35 ms |
| SD-17 | Dominican expressions & ASR | `NATIVE_REAL_EFFECT` | `canary-180m-flash` active + lexicon tests PASS; live Dominican speech remains `PHYSICAL_HUMAN` |
| SD-18 | Persistence after restart | `NATIVE_REAL_EFFECT` | Restarted installed `axx-backend.exe`; profile (`gemma4:31b`, `piper`, `P6`/`I2`) persisted intact |
| SD-19 | Close LIVE & free resources | `NATIVE_REAL_EFFECT` | `/axx-api/live/shutdown` cleanly stopped sessions; zero orphan processes |
| SD-20 | Owner config integrity | `NATIVE_REAL_EFFECT` | Backup present, credentials untouched, `mobile/design-baseline.json` intact (`271/271` Companion PASS) |

---

## 5. Artifacts, Hashes, CI & Owner-Only Actions

- **Source Commit:** `9a2a18509c1a231126b5dbbf465711ba68e7e534` (`source_tree_clean: true`)
- **Installer (`Axx_0.40.0_x64-setup.exe`):** `77A22A2F2D2D188DFB3A28C8E0EDBB015F9B85E351584B74EB7511EB7BC5E992` (507,774,527 bytes)
- **Installed `Axx.exe` (`%LOCALAPPDATA%\Programs\Axx\Axx.exe`):** `4C7603BD8A58769D246B42B63C772D8AFA18CF050AEBC86D1EBE6216BAAC880C`
- **Installed `axx-backend.exe`:** `FEAB17DC1F8771FB78E8A8422E747AC92EE9FF2B6A42245B5DE1ECC5504B144E` (3,012 bundle files verified)
- **Companion Gate:** `PASS` (`271/271`: 16 contract, renderer build, 157 backend, 90 browser, 8 file selector)
- **GitHub Actions (`9a2a1850`):** `Author policy` PASS, `Desktop and phone compatibility` PASS.
- **Owner-only interventions (never fabricated):**
  1. **Gemini Native Live (optional):** `%LOCALAPPDATA%\Axx\state.db` retains an unsettled hold (`9cf0ccb2b8c04e44a916682816a86a72`, `$0.50` reserved / `$0.0188` consumed from dead PID `9232`) and `paid_usage_authorized = false`. If you want Gemini Native Live in addition to the fast Ollama Cloud Hybrid default, click **«Volver a usar Gemini»** in AXX LIVE and explicitly authorize Native Live billing/consent.
  2. **Physical audio/mic verification (`SD-14`, `SD-03` acoustic AEC, `SD-17` live Dominican voice):** Speak to installed AXX LIVE with your physical microphone/speakers to confirm real acoustic barge-in and AEC on your Acer Spin.
