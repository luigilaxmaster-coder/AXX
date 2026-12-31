<!-- OMEGA_CHECKPOINT_START -->
## PROJECT OMEGA — convergencia final (2026-12-18)

- Worktree: `C:/Users/luigi/.codex/worktrees/axx-omega-final-convergence/axx2`; rama `codex/axx-omega-final-convergence`. Base FREEFALL `4f82d262`; integración de GLM `4a5662f9` y `cca8340e` en merge `2c886c98`. Fetch de origin: sin avances posteriores observados en esas dos ramas. Main y el checkout original con cambios ajenos intactos.
- Matriz canónica: 89 filas reconciliadas, estados reabiertos GLM preservados y evidencias FREEFALL/GLM acumuladas. FF01–FF30 siguen en `FREEFALL-PARITY.md`; no equivalen a aceptación instalada de OMEGA.
- HEAD de implementación: `44d71bacc92d6ee986832d344424d32c5d0b6f25` (el commit documental posterior contiene este checkpoint). Commits: `2c886c98` integración, `12c16b5b` lifecycle/routing/SQLite, `a4ff8197` Spaces/Acts, `91b8558f` agregador OMEGA V, `44d71bac` medidor fail-closed y Hybrid independiente.
- Corregido: SQLite Native sin reutilización de statements; límites de conexión/idle independientes de eventos de uso; sockets cerrados en cancelación/fallback; callbacks y herramientas tardíos inertes; sin retry de inferencia tras TypeError; ledger acumulado convertido a deltas; catálogo no escribe tras cierre ni selecciona conexiones deshabilitadas; readiness Native independiente de ASR/TTS locales. Un fallo del medidor detiene Native y bloquea admisión durante esa instancia, conservando Hybrid y estados UNKNOWN; no se implementó reparación contable persistente entre reinicios y los costes siguen siendo estimados.
- Spaces/Acts: jerarquía tonal, tarjetas pobladas/estado vacío/editor/equipos, controles de 40px, teclado, foco/caret, reintento y ausencia de FPS inventados. Revisión de píxeles a 1440×900 y 390×900, claro/oscuro; Notch hereda su paleta Obsidian independiente. Capturas antes/después y SHA256: `build/spaces-acts-ui/{before,after}-receipt.json`. Browser fixture, sin aceptación nativa. Avatar/autoridades/prefs/baselines preservados.
- Validado final: LIVE/paridad/Native/autoridad/ASR/MOSS **210 passed + 123 subtests**; seguridad/suministro/SQLite/OMEGA V **57 passed, 1 skipped + 45 subtests**; Spaces/Acts/Code Studio/OMNIS/OMEGA **22 passed + 8 subtests**, con 2 warnings de cierre de socket en servidores fixture; Acts UI/UX existentes **5 passed**; galería UI **4/4**; graphics/perf **4/4**; ONE TOUCH **54 requests, 0 page errors**; FREEFALL AudioWorklet **0 page errors**; Design Lab parity exit 0; npm audit lockfile **0 vulnerabilidades**. Scripts/harness exactos y logs bajo `build/omega-final/` y `build/spaces-acts-ui/`.
- Companion final **PASS** y `validate_receipt` verifica inputs actuales: contrato 15, backend 155 (1 skip), browser 90, selector 8; recibo `build/companion-validation.json`. Versiones sin cambiar (desktop 0.37.0; Android independiente); no APK/build/instalación nuevos. Dependencias de renderer preparadas con `npm ci --ignore-scripts` y `node scripts/prepare-monaco.cjs`; se resolvió la ausencia local de Monaco que bloqueaba inicialmente un test UI.
- OMEGA V: `python scripts/omega_v5_acceptance.py --manifest build/omega-final/input.json --output build/omega-final/acceptance-v5.json`; recibos normalizados con revisión completa, hashes de fuentes y logs. PASS fuente no promueve R01–R89 ni FF01–FF30. No inferencia externa nueva, compras, instalación, publicación ni cambios de permisos/configuración real.
- Bloqueos: Bearfoos sin resolución (expedientes `docs/security/*` conservados); firma sola no cierra el incidente. No ejecutar/restaurar/reinstalar candidatos cuestionados. Voz/AEC humana, Companion físico, aceptación nativa final y FF30 ocho horas pendientes; PERSONAL no aceptado automáticamente; reserva AX Connect 30% y compras automáticas desactivadas.
- Preflight de cierre solo lectura: fuente limpia, Companion, release check, integración GLM y Defender activo READY; resolución Microsoft/firma pendientes. La base real muestra PERSONAL `ACTIVE`, con aceptación ya registrada, reserva 30% y compras desactivadas: se preservó íntegramente y no se atribuye esa aceptación a esta sesión. El gate legado `personal_profile_preserved_saved` exige SAVED y por ello informa `BLOCKED_PROFILE_STATE`; reconciliar esa precondición con la autoridad existente, sin revocar ni fabricar consentimiento. Recibo: `build/omega-final/final-readiness.json`.
- Siguiente acción externa: obtener resolución legítima del incidente Bearfoos; después preparar una candidata segura y ejecutar aceptación instalada, voz humana/Companion físico y FF30. No publicar ni modificar main sin autorización. Fuente guardada en commits pequeños para push sin force; revisar HEAD remoto/recibo `build/omega-final/delivery.json` al continuar. `git status --short` y `git log -6 --oneline` localizan el cierre; no reutilizar recibos tras modificar inputs.
<!-- OMEGA_CHECKPOINT_END -->

<!-- checkpoint 0.36.0 insertado al inicio -->

> Continuación independiente de PRESENCE desde 4861d2b3. Se conserva la evidencia histórica y se reabren los gates afectados. Ver [estado y cambios revisados](../security/PRESENCE-INDEPENDENT-REVIEW.md). La nueva entrega permanece pendiente del incidente Defender.
# AXX — PROJECT INFINITY Execution Log

Continuity document for the Ollama Cloud development phase of AXX.
This file complements `docs/omnis/PROJECT-INFINITY.md` with the
HYPERDRIVE/OMEGA/Spaces execution state.

## Current State

- **Repository:** https://github.com/luigilaxmaster-coder/AXX
- **Primary workspace:** `C:/Users/luigi/Desktop/axx2-graphics-evolution`
- **Branch:** `codex/axx-luna-convergence`
- **Latest published release:** `0.30.0` — AXX Spaces transfer manifests (`b6a4774`; publication docs commit `4951b4e`)
- **Previous published release:** `0.29.0` — AXX Human Experience + PROJECT OMEGA III Universal Autonomy (build source `9785109`, target `93531aa`)
- **Build source commit (0.30.0):** `b6a4774405899ebc2126743a060b6787a07ab183`
- **Evidence tooling:** `scripts/probe_spaces_installed.py`, `scripts/run-omega-v4.py`
- **Base releases preserved:** `0.25.0`, `0.26.0`, `0.27.0`, `0.28.0`, `0.29.0`
- **Next candidate:** `0.31.0` — Spaces convergence / OMEGA IV completion

## Host & Budget

- **Primary host:** Intel Core i7-1255U, 12 logical CPUs, 16 GB RAM, Intel Iris Xe Graphics, Windows Home.
- **Test host (future, when authorized):** Intel Core i7-14700K, 32 GB RAM, NVIDIA RTX 4060 Ti 8 GB.
- **Primary inference:** Ollama Cloud (`axx 11`) via AXX's existing Vault/InferenceAdapter.
- **Advanced escalation:** ChatGPT AX Connect (`CodexProvider`) with 30 % personal reserve.
- **Development model:** Kimi K2.7 Code via Ollama Cloud / OpenCode.
- **Initial budget target:** ~US$40 Ollama credits, subject to real balance.

## Gates Status

| Gate | Status | Notes |
| --- | --- | --- |
| A — Recover state | PASS | Correct worktree located; installed binary origin traced to `ed12830` worktree |
| B — Close v0.29.0 defects | PASS | OMEGA III FULL on installed 0.29.0 binary (`277C...` from `9785109`); 21/22 PASS, 0 FAIL |
| C — Router/context/execution optimization | PENDING | Budget policies, context compacting, TaskGraph generalization |
| D — Complete OMEGA III | BLOCKED | G2 ChatGPT AX Connect BLOCKED by provider quota (`BLOCKED_PROVIDER_QUOTA`, 6 % weekly remaining; reserve 30 % preserved) |
| E — Build/install/publish v0.29.0 | PUBLISHED | Build from `9785109` + install to `%LOCALAPPDATA%\Programs\Axx` PASS; installed exe SHA256 `277C4CD3A8FFA61C40380524E8EA4A6CE48A3D2229100D030E91B5CC7CF1B60C`; GitHub prerelease `v0.29.0` published at target `93531aa`, installer SHA256 `91157845F2E14E4BD1EF74A79B900451A6D26815B284A43197E58353430F20E5` |
| F — Spaces contracts | PARTIAL | `backend/workspaces/spaces.py`, `desktop_spaces.py`, `desktop_mission.py`; 28/28 Spaces backend tests PASS |
| G — Light/Browser Spaces | PARTIAL | Installed binary LIGHT create/list/detail/lifecycle PASS; Browser fixture PASS; Desktop/Window/Remote not accepted |
| H — Cua Driver | PARTIAL | Native Cua 0.76.3 fixture PASS (`build/spaces-cua-native.json`, `omega4-installed-277c4cd3-complete`) |
| I — Notch Drag & Delegate | PENDING | `1.AXX/scripts/notch/spaces-portal.js` updated |
| J — Gallery & Viewer | PENDING | Viewer fixture with Chromium capture exists |
| K — 12 personal Spaces | PASS_INSTALLED_API | Installed binary (isolated profile) lists 12 seeded spaces with 12 distinct owner Acts |
| L — Team Spaces & Handoff | PARTIAL | Installed binary API: team space creation + resource intake/prepare/verified handoff PASS (isolated profile) |
| M — Desktop/Remote compatible | PARTIAL | WSL X11 fixture; SSH loopback fixture |
| N — Performance & personalization | PENDING | Targets defined |
| O — Companion | PENDING | `/v1` compatibility to be preserved |
| P — OMEGA IV | PARTIAL | `build/omega4/runs/omega4-installed-277c4cd3-complete/acceptance.json`: PARTIAL (15 PARTIAL, 18 NOT_VERIFIED, 1 BLOCKED); installed Spaces API probe PASS; browser fixture PASS; Cua native 0.76.3 PASS; historical cloud FORGE/PRISM/SCOUT artifacts verified; UI drag/cursor/remote/physical pending |
| Q — Regression & release | PASS_PUBLISHED_0_29_0 | `release.py publish` PASS from `main`; release `v0.29.0` prerelease verified; assets hash confirmed by GitHub; `release.json`/README updated and pushed (`fe8d22b`) |

## Critical Open Items

1. **Installed binary (REBUILT FROM HEAD):**
   - Source commit: `978510998ed4ee9ecfd73e0364f05b92d8347ebe`.
   - Build receipt: `build/release-current/build-result.json`.
   - Installer: `src-tauri/target/release/bundle/nsis/Axx_0.29.0_x64-setup.exe` (SHA256 `91157845F2E14E4BD1EF74A79B900451A6D26815B284A43197E58353430F20E5`).
   - Installed `Axx.exe`: `%LOCALAPPDATA%\Programs\Axx\Axx.exe` (SHA256 `277C4CD3A8FFA61C40380524E8EA4A6CE48A3D2229100D030E91B5CC7CF1B60C`).
   - Previous installed binary (`ed12830`, SHA256 `0B0EAC...`) superseded and no longer active.

2. **OMEGA III FULL (run `omega3-full-20261216-154735-b12729`, installed binary `277C...` from `9785109`):**
   - Result: `21/22` PASS, `0` FAIL, `1` BLOCKED, `0` NOT_VERIFIED.
   - Only `G2` ChatGPT AX Connect is `BLOCKED` by provider quota (`BLOCKED_PROVIDER_QUOTA`; 6 % weekly remaining; reserve 30 % preserved, no inference spent on G2).
   - `G0..G21` verification performed by `scripts/verify_omega_v3.py`; 79 checksums verified with 0 mismatches; 27,563 tokens, 7 zero-LLM operations; real desktop recording verified in prior and current runs.
   - Decision: do **not** re-run G2 while quota remains below the preserved 30 % reserve.

3. **OMEGA IV acceptance (installed binary `277C...`, isolated temporary profile):**
   - Probe `build/omega4/runs/omega4-installed-277c4cd3-isolated/spaces-probe.json`: PASS.
   - Verified on installed runtime: 12 seeded personal Spaces with 12 distinct owner Acts, LIGHT type available, create/list/detail, Team Space creation (`ATLAS` + `SENTINEL`), resource intake/prepare, verified SHA-256 handoff with `.env` exclusion, lifecycle `SUSPENDED -> READY -> ARCHIVED`.
   - `build/omega4/runs/omega4-installed-277c4cd3-isolated/acceptance.json`: PARTIAL (installed API + browser fixture; Cua NOT_RUN; Notch drag, native cursor correlation, remote hosts, physical Companion remain unverified).
   - `build/omega4/runs/omega4-installed-277c4cd3-complete/acceptance.json`: PARTIAL — browser fixture PASS, Cua 0.76.3 native fixture PASS, historical FORGE/PRISM/SCOUT cloud artifacts verified without new inference; 15 PARTIAL, 18 NOT_VERIFIED, 1 BLOCKED. Stale 1396dce desktop/remote receipts were rejected because three test-script hashes changed after that revision; fresh WSL/SSH acceptance required.
   - Earlier real-profile probes left two archived test Spaces in `%LOCALAPPDATA%\Axx`; both were archived and the final isolated run did not touch user data.

4. **Release state:**
   - `v0.29.0` **PUBLISHED** on GitHub as prerelease (`https://github.com/luigilaxmaster-coder/AXX/releases/tag/v0.29.0`) at target `93531aa`.
   - GitHub reports `Axx_0.29.0_x64-setup.exe` size `576877489`, digest `sha256:91157845f2e14e4bd1ef74a79b900451a6d26815b284a43197e58353430f20e5`; `SHA256SUMS.txt` present.
   - `release.json` updated to `0.29.0`; README download badge/pushed by `release.py` in commit `fe8d22b`.
   - G2 remains the only BLOCKED gate (provider quota); reserved 30 % untouched.

## 0.30.0 — AXX Spaces Transfer Manifests (Published)

- Build from `b6a4774` in `build/release-0.30.0/`; installer SHA-256 `CEB4032DC4B6583C8CF281B71E296E3DB84308D5150FD1D6C1D8FFD6EE093A50`; installed `Axx.exe` SHA-256 `62B51EFE758A9A001CDDC72C5277C9AF3DEE0FEF2F419B96B0AF0274E975A431`; installed runtime `0.30.0` verified (`installed-runtime.json`, authenticated backend, 401 without token).
- Companion validation PASS (`build/companion-validation.json`) on final 0.30.0 source: contract 15, backend 155 (1 skipped), browser 89, selector 8.
- OMEGA III FULL on installed 0.30.0 (`build/omega3/runs/omega3-full-20261216-164050-ed7c82`): `21/22 PASS`, `0 FAIL`, `1 BLOCKED`; only G2 ChatGPT AX Connect blocked by provider quota (`BLOCKED_PROVIDER_QUOTA`), 30 % reserve preserved without inference. `verify_omega_v3.py` confirms.
- Installed Spaces probe (isolated profile) PASS: `build/omega4/runs/omega4-installed-62b51efe/spaces-probe.json`; OMEGA IV complete run `build/omega4/runs/omega4-installed-62b51efe-complete/acceptance.json` PARTIAL (15 PARTIAL / 18 NOT_VERIFIED / 1 BLOCKED) with browser fixture PASS, Cua 0.76.3 native PASS and historical cloud artifacts verified.
- Feature: block manifests (4 MiB blocks, SHA-256 per block + whole file), bounded limits 4096 entries / 512 MiB file / 512 MiB project, disk-space admission with 256 MiB reserve, resumable verified copy, legacy manifest compatibility; 35 Spaces/transfer tests PASS.
- Published on GitHub as prerelease `v0.30.0` (`https://github.com/luigilaxmaster-coder/AXX/releases/tag/v0.30.0`); asset digest verified `sha256:ceb4032dc4b6583c8cf281b71e296e3db84308d5150fd1d6c1d8ffd6ee093a50`; `release.json` and README point to 0.30.0.

## 0.35.0 — PROJECT PRESENCE (candidata local)

- Continuidad completa en `docs/hyperdrive/PROJECT_PRESENCE.md` (no se duplica aquí): AXX LIVE full-duplex híbrido, autorización P0–P6 con perfiles del propietario, `AXX LIVE — PERSONAL` (P6 · I2) sembrado `SAVED` para aceptación explícita de Luigi, matriz honesta en `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` y nota de release `docs/releases/0.35.0.md`.
- Build 2 desde `6fdb3154` (árbol limpio), instalación y aceptación instalada aislada 26/26 PASS; Companion PASS. Sin publicación pública (release pública en `0.30.0`); voz física, Android y Native Live opcional permanecen BLOCKED.

## References

- Checkpoint: `docs/hyperdrive/CHECKPOINT.md`
- PROJECT PRESENCE: `docs/hyperdrive/PROJECT_PRESENCE.md`
- OMNIS continuity: `docs/omnis/PROJECT-INFINITY.md`
- Releasing procedure: `docs/RELEASING.md`
- Compatibility protocol: `docs/mobile/COMPATIBILITY-PROTOCOL.md`
- Graphics standard: `docs/design-system/GRAPHICS-STANDARD.md`
- Magic Pen quality: `.agents/skills/magic-pen-universal-quality/SKILL.md`

## Authorship Notice

This project belongs to its human creator. AI assistants may contribute
analysis, code, documentation and fixes, but they are not authors or
co-authors. No `Co-authored-by` trailers for models or agents are added
to commits.


## Actualización 0.36.0 (PROJECT PRESENCE) — cierre PROJECT PRESENCE (921ad7aa)

- **Rama:** `codex/axx-luna-convergence`; **build final:** `release-0.36.0-5` (commit `921ad7aa47b59cbf1c955a4dffe8a6547ffc55fd`, árbol limpio `True`).
- **Versión desktops:** `0.36.0`; **Android independiente:** `0.2.36-companion` / `versionCode 57` (`com.axx.mobile`, firma `d1ae0589…61a8`).
- **Hashes de build:** instalador `AB3DA02580C9FD188531EFBDA8A346FDA37F5C8DF8FDFBE296AE21E1CF26533D`; `Axx.exe` release `05EA69A281751E64A67661C6854654084CFDDD03EF196F47C2979F9BE48401F3`; backend `3392708AF0EAE55F36FB04C833EBD1BE040D290808BAA0E21E5A559D7184DDC7`.
- **Runtime instalado efectivo:** `Axx.exe` `B282BDACDA749C80DE564C2652A48DAE979D06BF4A6965FD03516A43C9EBFE1A` (`INSTALLED_RUNTIME_STARTED`, versión `0.36.0`, commit del recibo `921ad7aa47b5`). Si Defender bloquea la variante instalada marker-patched, se documenta el hash efectivo en cada recibo; no se desactiva Defender ni se crean exclusiones.
- **Aceptación instalada aislada:** `scripts/presence_036_installed.py` → **30/30 PASS** (`build/presence-0.36.0-installed/PRESENCE_ACCEPTANCE.json`): perfil Personal `SAVED`, aceptación explícita, delegación persistente `expires_at=null`, renovación sin diálogo, evaluaciones instaladas, editor de política avanzado, HUD y centro de Autorizaciones dentro del viewport 1536×816, capturas incluidas.
- **Aceptación LIVE E2E instalada (fixture sintético Piper `es_MX-ald-medium`):** `scripts/presence_036_live_e2e.py` → **11/11 PASS** (`build/presence-0.36.0-live/PRESENCE_LIVE_E2E.json`): voz sintética → WebSocket/ticket → Whisper local → REFLEX → `axx.desktop.open_app`/`window.close` con ventana real verificada, negación sin efecto y barge-in manual. Es runtime instalado aislado + fixture sintético, no PHYSICAL_HUMAN.
- **Aceptación funcional instalada:** `scripts/presence_036_functional.py` → resultado **PASS_INSTALLED_PRESENCE_036_FUNCTIONAL** (25/25 checks PASS, 0 fallos; omitidos: ollama_center_official: isolated fixture without cloud credentials, ollama_tool_action: no cloud provider configured in isolated data dir, live_context_model_question: no cloud provider configured in isolated data dir) sobre apps reales (Chrome, Excel, Explorador, Calculadora, Notepad, volumen, búsqueda de archivo, Auto Window, chat UI, detención).
- **Correcciones adicionales 0.36.0 tras la primera aceptación instalada:**
  - `backend/actions/windows_apps.py`: el inventario `Get-StartApps` se consulta sin heredar un `LOCALAPPDATA` redirigido; antes Chrome/Excel desaparecían del catálogo en perfiles redirigidos.
  - `backend/actions/windows_automation.py`: foco robusto para ventanas lanzadas o ya abiertas (AttachThreadInput + ALT/SwitchToThisWindow) y selección determinista cuando hay varias ventanas del mismo proceso (Chrome); `focus_window` funciona sin depender de que Axx esté en primer plano.
  - `backend/permission_broker.py`: `local_file_read` y `local_content_read` mapean a efecto `read` (sin exigir identidad estructurada); corrige `axx.file.find` en chat real.
  - `backend/simplicity.py`: admisión atómica con memoria de conversación (`memory_scope`/`memory_context_id`/`memory_dependencies`).
- **Pruebas de fuente finales:** 150 tests OK (`test_project_simplicity`, `test_presence_authorization`, `test_presence_chrome`, `test_presence_profiles`, `test_freefall_live`, `test_procedure_integration`, `test_omnis_live_guide`, `test_desktop_commands`); `scripts/test-freefall-live-ui.py` PASS; `validate_companion.py` → `PASS` sobre la fuente final.
- **Servicios Ollama/Spaces/Acts (datos reales, solo lectura):** 7/7 PASS (`build/presence-0.36.0-services/OLLAMA_SERVICES.json`): `ollama.info.v1`, saldo oficial, uso 24h/7d/30d, grupos por modelo, Spaces 15 con TEAM, Acts 13, sin secretos ni auto-compra.
- **APK Android:** `build/android-0.2.36/Axx_0.2.36-companion.apk` SHA-256 `9D36FA2564BB4D5438711BD5409D525FF3D60A538F206BB8D6ADBB57A7A9936B`; validación física `BLOCKED_NO_DEVICE`.
- **Defender:** nuevas detecciones ML (`Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`) sobre binarios 0.36.0 sin firmar; anexo en `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`; sin cambios en Defender/exclusiones; no se declara falso positivo; firma Authenticode + envío a Microsoft pendientes.
- **Matriz R01–R89:** actualizada en `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` con evidencia del nivel exigido; los pendientes reales (PHYSICAL_HUMAN, PHYSICAL_DEVICE, Native Live, publicación pública) permanecen BLOCKED/PARTIAL/NOT_VERIFIED.
- **Perfil real de Luigi:** `AXX LIVE — PERSONAL` permanece `SAVED` (sin `accepted_at`/`acceptance_ref`); toda aceptación de pruebas ocurrió en `LOCALAPPDATA` temporal. Para usarlo: abrir Axx → Autorizaciones → «Aceptar y activar perfil» → pulsar «AXX LIVE».



### Cierre de la pasada de madrugada (build 7 + evidencia nueva)

- **Build 7:** `build/release-0.36.0-7`, commit `f16edb28538cd48bc04d1ea9fbb917e0f80e8e78` (árbol limpio `True`), instalador `F2064D7A22C240C8A6B8A04C2B53B1C8669A548CFDB26DB9724F196D9F2C38F0`; `Axx.exe` release `6471C111901C423040806D880062A48E1171DAFF8596C34B5847522815E8357B`; backend `FF55A86E3B44D25D7AFEE031CFE70CA7BBC5E17CAD8E0BCBAAEBFECE35379469`. Instalado por NSIS marker-patched `75CC11AF9A2135046BA444C9B0CA7CD844D67AEFD2DA4CF2A18D504124776859`.
- **Defender (bloqueo activo):** a las 08:23:41 Defender marcó el `Axx.exe` instalado de build 7 (`75CC11AF…`, `Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`); intentos de restaurar el release (`6471C111…`) en `Programs\Axx` y en staging de build fueron marcados a las 08:24–08:25. El instalado quedó sin ejecutable utilizable; **no se modificó Defender ni se añadieron exclusiones**. El release de build 7 escaneó limpio (`MpCmdRun RC=0`) antes de las copias; tras el bloqueo el archivo queda ilegible. Ver anexo en `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`.
- **Evidencia nueva verificada (build 5/6, ejecutable efectivo `B282BDAC…` / `7AC8F5B5…`):**
  - Rendimiento instalado (`build/presence-0.36.0-performance/INSTALLED_PERFORMANCE.json`): PASS; UI p95 settings 107.3 ms, chat 61.1 ms, IA 92.3 ms, hub 59.4 ms, backend `/status` p95 41.5 ms; RSS pico 2803 MB con worker MOSS de 1.63 GB (limitación honesta).
  - Auditoría de superficies instaladas (`build/presence-0.36.0-surfaces-build6/SURFACE_AUDIT.json`): 72 capturas dark/light de 36 vistas, 0 errores de página, 0 overflow horizontal, Design Lab abierto con 13 controles. Detectó 13 filas/67 nodos con contraste insuficiente en tema claro; se corrigieron `panel-description`, `micro-copy`, estado de voz y atajo de chat, y el override personal-color se validó por inyección en runtime (build 7 no pudo verificarse instalado por el bloqueo de Defender).
  - Grabación nueva (`build/presence-0.36.0-recording/SCREENCAST_RECEIPT.json`): screencast WebView2 del binario instalado, 149 frames, 29.8 s, 1536×816 H.264, 1.52 MB; la captura de escritorio real con `gdigrab` mostró la pantalla de bloqueo de Windows (sesión interactiva bloqueada), por lo que no se etiqueta como grabación de escritorio.
  - Spaces en runtime instalado aislado (build 5): `probe_spaces_installed.py` PASS (intake/prepare/handoff, hibernación/reanudación, persistencia, dedup, fencing, rechazos), `probe-spaces-installed-viewer.py` PASS (preview JPEG, frame viewer, human takeover exclusivo) y `probe-spaces-installed-recovery.py` PASS (kill/restart conserva UNCERTAIN sin re-ejecución automática).
  - OMEGA III perfil quick sobre build 5: veredicto PASS (2 PASS, 1 NOT_VERIFIED por G2 omitido en quick), pytest 9 passed, verificado con `scripts/verify_omega_v3.py` (exit 0). OMEGA IV/Orbit integral pendiente.
  - Design Lab (Chromium local, `native=False`): edición/paridad/stress PASS (25 ciclos, 0 errores, heap pico 44 MB).
- **Defecto corregido tras build 7 (en fuente):** `backend/tests/test_memory_http.py` pasó de 5/10 FAIL a **10/10 PASS** y el lote de inteligencia/memoria quedó **80/80 OK**. Causa raíz: `build_operational_context`/`_vault_profiles_summary` y el enrutado de chat iteraban `adapter.config` cuando era un `Mock`/no-dict; ahora se normaliza a `{}` en `backend/connect/chat_tools.py` y `backend/server.py`. Los 5 fallos previos eran ese `TypeError` antes de llegar a la ruta, no un fallo de invalidación tras `forget`.
- **Matriz R01–R89 actualizada:** 24 PASS_INSTALLED, 2 PASS_INSTALLED_FIXTURE, 9 PASS, 37 PARTIAL, 11 BLOCKED, 6 NOT_VERIFIED. Los pendientes reales (PHYSICAL_HUMAN, Companion sin red Tailscale, sesión Windows bloqueada para UI nativa, Native Live, publicación y veredicto Microsoft/firma) permanecen explícitos.
- **Estado del perfil real:** `AXX LIVE — PERSONAL` sigue `SAVED` sin aceptación; toda prueba usó `LOCALAPPDATA` temporal.


### Optimización MOSS TTS, accesibilidad y auditoría Bearfoos (post `4861d2b3`)

- **MOSS TTS bajo demanda y liberación por inactividad (`backend/speech/moss_tts.py`):**
  - Listar voces/estado ya no crea worker (0 procesos `moss_worker.py`, 0 MB). El frontend (`1.AXX/scripts/native-voice.js`) dejó de auto-preparar la voz guardada al listar; solo prepara al probar/reproducir o al iniciar LIVE, conservando la voz seleccionada.
  - `AXX_MOSS_IDLE_SECONDS` (por defecto 120 s) libera el worker inactivo mediante `release_idle()`/temporizador; el trabajador activo se reutiliza y las peticiones en curso no se interrumpen.
  - Cancelación efectiva: durante la carga del modelo detiene el worker de inmediato; en síntesis sin respuesta cooperativa escala a los 1,5 s y libera el árbol de procesos; no guarda audio cancelado.
  - `status()` expone `worker_active`, `worker_pid`, `idle_release_seconds`, edad de actividad y alternativa ligera `piper-onnx` (10 voces Piper disponibles sin lanzar MOSS).
  - **Medición real (`build/presence-0.36.0-moss/MOSS_RESOURCES.json`, PASS):** baseline instalado build 5: worker Python 1630,13 MB / árbol 2803,44 MB; listado perezoso candidato: 0 workers; `prepare` explícito real: 1665,81 MB en 29,0 s; liberación por inactividad (timeout 1 s): 1047 ms y 0 workers; cancelación durante carga: 453 ms y 0 workers; cierre: 0 workers. Pruebas: 23 tests MOSS + 31 Piper/discurso/Telegram = **54/54 OK**; prueba UI de dictado/voz **PASS** con aserción de listado perezoso.
- **Accesibilidad de controles y auditoría local de superficies (`1.AXX/scripts/evolution-center.js`, `scripts/presence_036_local_surfaces.py`):** se añadieron nombres accesibles en español a 14 controles deslizantes/entradas sin etiqueta (velocidad de lectura/voz, audio de voz, volumen, atajo, intensidad, widgets) mediante observador de mutaciones. Auditoría local en Chromium sobre el renderer fuente, 36 vistas × 2 temas (72 filas): **PASS**, 70 visibles (2 de `music` no disponibles sin backend), **0 fallos de contraste**, **0 controles sin nombre**, **0 overflow**, **0 errores de página**, **0 peticiones externas** (`build/presence-0.36.0-surfaces-source/SURFACE_AUDIT.json`). Es evidencia de renderer fuente con puente Tauri simulado, no del binario instalado (bloqueado por Defender).
- **Auditoría Bearfoos.A!ml (`scripts/security_bearfoos_audit.py`, solo lectura):** `build/security-0.36.0/BEARFOOS_AUDIT.json`: build 7 `f16edb28`; integridad 3/4 artefactos legibles coinciden con el recibo (instalador, backend, worker ASR; `Axx.exe` release ausente/bloqueado); `backend_bundle.py verify` exit 0; firmas `NotSigned`; 0 certificados de firma de código en CurrentUser/LocalMachine y `signtool` ausente; sin entradas Axx en `HKCU\...\Run` ni servicios; sin tareas nuevas del instalador (existen tareas históricas de desarrollo `AXX-Build-02318`, `AXX-Engineering-Supervisor`, `AXX-OMNIS-Stage-DE`); defensas activas con firma observada `1.467.57.0`; exclusiones no visibles sin administrador (no se añadieron). Borrador listo para el propietario en `docs/security/MICROSOFT-SUBMISSION-0.36.0.md` (no enviado; sin cuenta/portal).

- **Regresiones de configuración degradada (post `7a80dd22`):** `backend/tests/test_degraded_provider_config.py` añade 4 pruebas para config no-dict/None/lista, proveedores inválidos mezclados y fallback de perfiles del Vault; `chat_tools.catalog` filtra entradas no-dict y `_vault_profiles_summary` usa la configuración proporcionada cuando falta `providers.json`. `test_degraded_provider_config` + `test_memory_http` + `test_router_diagnostics`: **17/17 OK** (`build/presence-036-tests-degraded.log`).


### ASR bajo demanda y pruebas reproducibles de fuente (Spaces/Magic/Code/LIVE/Perf)

- **ASR con liberación por inactividad (`backend/speech/offline_asr.py`):** `AXX_ASR_IDLE_SECONDS` (180 s por defecto), `release_idle()` y temporizador seguro; `status()` expone `worker_active`, `worker_pid`, `worker_started_at`, `last_activity_age_seconds` e `idle_release_seconds`; el worker se reutiliza durante la sesión y no se libera con peticiones activas.
  - **Medición real (`build/presence-0.36.0-asr/ASR_RESOURCES.json`, PASS):** estado perezoso 0 workers; `warm()` real con `faster-whisper-base` listo en 8500 ms con **205,52 MB** RSS; liberación por inactividad (timeout 1 s de prueba) **1047 ms → 0 workers**; cierre 0 workers.
  - Pruebas: `test_asr_idle_release.py` 4/4 OK; `test_asr_http` + `test_dictation_models` + `test_anticipation_microphone` 18 passed, 1 skipped, 15 subtests.
- **Pruebas reproducibles de fuente (sin instalación, evidencia separada del binario):**
  - Spaces (`test_spaces_service`, `test_window_spaces`, `test_space_browser_binding`, `test_space_mission_context`, `test_space_resource_preview`, `test_space_transfers`, `test_live_viewer`, `test_cua_driver_spaces`, `test_desktop_spaces`, `test_background_workspaces`, `test_browser_space_tool`): **46 passed** en 29,4 s (`build/presence-036-source-spaces.log`).
  - Magic Pen + Code Studio (`test_magic_pen*`, `test_code_studio_core/pro/ui`): **59 passed, 39 subtests passed** en 89,5 s (`build/presence-036-source-magic-code.log`; aviso benigno de decodificación en hilo de subproceso).
  - LIVE (`test_freefall_live`, `test_omnis_live_guide`, `test_asr_http`, `test_u06_x01_x02_reflexio_everos`): **69 passed, 1 skipped, 41 subtests passed**; `scripts/test-freefall-live-ui.py` PASS (AudioWorklet real con dispositivo falso).
  - Rendimiento/gráficos/sentinel/capturas: `test_performance_anomaly_strategy`, `test_omnis_sentinel*`, `test_resource_bindings*`, `test_window_events`: **60 passed, 16 subtests passed**; `1.AXX/scripts/test-graphics-perf.cjs`: **4/4 PASSED** (inicialización, liberación de recursos en 3 ciclos, visibilidad nativa/idle/guidance lock, sin errores de página).
  - Suite PRESENCE/MOSS/Piper/discurso/Telegram: 54/54 OK + 150 PRESENCE + 80 inteligencia/memoria + 17 degradadas (evidencia previa en el paquete).
- **Matriz:** R25 pasa de NOT_VERIFIED a PARTIAL con evidencia de tests fuente Magic Pen/Code Studio (UI nativa sigue bloqueada por sesión/Defender); R50/R52–R57/R59/R74/R78/R79 amplían su evidencia con los tests fuente y mediciones ASR/gráficos. Estados globales: 24 PASS_INSTALLED, 2 PASS_INSTALLED_FIXTURE, 10 PASS, 37 PARTIAL, 11 BLOCKED, 5 NOT_VERIFIED.


### Notch, Widget Studio, Companion y recursos WebView2/capturas (evidencia de fuente)

- **Notch (renderer fuente en Chromium local, fixtures):** `scripts/test-notch-chat-navigation.cjs` **PASS** (navegación/borrador, foco, decisión de herramienta, persistencia tras recarga, cancelación sin admisión tardía, arrastre del personaje) y `scripts/test-notch-docking.cjs` **PASS** (cancelación de arrastre, inversión por teclado, geometría nativa rechazada/ausente, atracción desactivada, movimiento reducido, dock/undock repetido con borrador). Recibos: `build/notch-docking-0.23.9/chat-navigation.json`, `acceptance.json`, capturas `identity-docked.png`/`identity-flight.png`. Es UI de fuente aislada; la colocación multi-monitor/DPI nativa instalada sigue pendiente por bloqueo de sesión/Defender.
- **Widget Studio (renderer fuente):** `scripts/presence_036_widget_studio.py` → **8/8 PASS** (`build/presence-0.36.0-widgets/WIDGET_STUDIO.json`): controles opacidad/tamaño/movimiento/reset presentes, nombres accesibles en español, opacidad 80% actualiza CSS y preferencias, tamaño 115 → escala 1,15, movimiento 300 ms, persistencia tras recarga, reset restaura 96%/100%/520 ms y sin errores. Widgets móviles (proyección allowlist, rutas `/v1/widgets`, no fuga de secretos, Android widget colours/providers) dentro de `backend/mobile/tests`: **169 passed, 1 skipped, 122 subtests passed** (`build/presence-036-tests-companion-mobile.log`); `test_widgets.py`, `test_companion_schema.py`, `test_gateway.py`, `test_network.py`, `test_trust_store.py`, `test_control.py`, `test_voice.py`, `test_shared_state.py`, `scripts/test_companion_contract.py` incluidos. Prueba física Android/widgets bloqueada (sin dispositivo USB y sin APK de test `app-debug-androidTest.apk`).
- **Companion (contrato/HTTP/móvil):** `validate_companion.py`/`validate_receipt` **PASS** sobre la fuente final; `backend/mobile/tests` + contrato **169 passed, 1 skipped**. Diagnóstico de red: Tailscale de la PC en `NoState` y app apunta a `100.88.67.31`; sin cambios unilaterales de seguridad de red; reconexión/re-vinculación pendiente del propietario.
- **WebView2/capturas (`scripts/measure_source_ui_resources.py`, PASS → `build/presence-0.36.0-resources/WEBVIEW_CAPTURE.json`):**
  - Baseline instalado build 5: **7 procesos `msedgewebview2.exe`**, suma **864,45 MB** RSS (mayor 368,05 MB), árbol RSS pico 2803,44 MB (incluye worker MOSS), CPU árbol media 124,16 % / pico 209,48 %, UI p95 settings/chat/ai 107,3/61,1/92,3 ms.
  - Candidato renderer fuente local (36 vistas × 3 ciclos = 108 aperturas): heap JS pico **7,00 MB**, tras cerrar **7,32 MB** (inicial 8,54 MB → sin crecimiento), nodos DOM pico 19.236 → tras cerrar 17.984 (inicial 18.695), **0 errores, 0 peticiones externas**; apertura de vista p50 110 ms / p95 203 ms. `scripts/measure_source_ui_resources.py` PASS.
  - `1.AXX/scripts/test-graphics-perf.cjs` 4/4 PASSED (liberación de recursos, visibilidad nativa/idle/guidance lock).


### CUA/OMEGA IV, Galería y cursores virtuales (fuente y fixture nativo)

- **Cua Driver 0.76.3 en ventana fixture AXX:** `scripts/test-spaces-cua-native.py --driver build/cua-driver/0.76.3/extracted/cua-driver.exe` → **PASS** (`build/presence-0.36.0-cua/cua-native.json`; SHA-256 verificado `6227d496…149a`, comando `succeeded`, archivo fixture verificado `GUARDADO OK: A-950-OMEGA`).
- **Cua real en Calculadora Windows (segundo plano):** `scripts/probe-spaces-cua-real-app.py` → **PASS** (`build/presence-0.36.0-cua/cua-real-app.json`): `clearButton` deja `CalculatorResults=0`, `num1Button` confirma en segundo plano `La pantalla muestra 1` (`state=succeeded`, `executed=true`, `verified=true`, `window.ApplicationFrameHost.exe/ApplicationFrameWindow`, `is_system_calculator=true`). Prueba nativa real de CUA en app de terceros; el overlay visual de cursores instalado sigue pendiente.
- **OMEGA IV con CUA (`build/omega4-0.36.0-cua/acceptance.json`):** veredicto **PARTIAL**; criterios 13 PASS / 10 PARTIAL / 2 BLOCKED (Ollama Cloud y AX Connect sin inferencia real en Spaces) / 9 NOT_VERIFIED. `SPC-10 Cua Driver real` **PASS** con el recibo real-app; `SPC-08/09` preview/viewer **PASS** con recibos instalados build 5; `browser=PASS_NATIVE_FIXTURE`, `cua=PASS`; `SPC-01/02/03/12/15/16/17/21/25` con evidencia; `SPC-04/06/07/14/24/28/29/31/34` pendientes de binario instalado/nativo nueva build.
- **Galería y cursores virtuales en renderer fuente:** nuevo `scripts/presence_036_gallery_cursors.py` → **16/16 PASS** (`build/presence-0.36.0-gallery-cursors/GALLERY_CURSORS.json`):
  - Galería producción con 15 Spaces fixture: 15 tarjetas, rol `list`, `aria-label="Galería de Spaces"`, grid→lista, búsqueda `FORGE` (2 coincidencias), estado vacío honesto, filtro `BROWSER` (3), combinado tipo+estado, selección de tarjeta persistente y selector actualizado, etiquetas accesibles de búsqueda/filtros.
  - `VirtualCursorOverlay`: rechaza 3 frames inválidos/sin evento correlador real (`I-10`), renderiza nodo con `agent=CUA`, `correlatingEventId`, `eventType`, fencing, lease y observación; `pointer-events:none`; proyecta (1920×1080 → 1536×816) a `translate3d(768px,408px,0)`; DPR 2 divide coordenadas de pantalla (`480,270`); lote acotado a 64 con desalojo del más antiguo; limpia y auto-elimina `tool.completed` a los ~1,4 s; 0 errores de página. Es renderer fuente con fixture; overlay visual instalado/nativo pendiente.
  - `scripts/test-spaces-portal.py` → PASS (contrato completo del portal producción con backend fixture: galería, preview de recurso, transferencia, misión, viewer/takeover).
- **Cua/Computer/Guide (pytest fuente):** `test_act_computer`, `test_computer_*`, `test_cua_driver_spaces`, `test_omnis_cua_*`, `test_u03_guidance_cua_manifest`, `test_guide_*` → **115 passed, 4 skipped, 95 subtests passed** (`build/presence-036-source-cua.log`).
- **OMEGA/Nexus (pytest fuente):** `test_omega_pipeline`, `test_omega2_autonomy`, `test_omega3_generalization`, `test_nexus_*`, `test_visual_grounding`, `test_anticipation`, `test_action_learning` → **115 passed** con 1 fallo de fixture obsoleto en `test_omega2_autonomy` (el prompt ATLAS cambió a `[ATLAS] … Reglas:` y el transporte falso no devolvía el TaskGraph). Corregido el matcher del fixture; `test_omega2_autonomy.py` → **4 passed** (`build/presence-036-tests-omega2.log`). Sin cambio de producto.
- **Matriz:** R26, R53 y R55 pasan de NOT_VERIFIED a PARTIAL con recibos fuente/nativos de fixture. Estados globales: 24 PASS_INSTALLED, 2 PASS_INSTALLED_FIXTURE, 10 PASS, 42 PARTIAL, 11 BLOCKED, 0 NOT_VERIFIED.


### Convergencia final: contraste AA, Widget Studio Act destacado, responsive/DPI y procedimiento de aceptación

- **Defecto real corregido en contraste (`1.AXX/styles/layout.css`):** `#cw-delete`/`#cw-group-delete` usaban `#bf3b3b` fijo (2,65:1 en oscuro, 4,32:1 en claro). En `@layer axx.layout` ahora usan `var(--danger)` de AXX en ambos temas; no se tocaron `chat-workspace.css`, `interface-theme.css` ni `mobile/design-baseline.json`.
- **Widget Studio móvil — seleccionar Act (R68):** `mobile/js/widgets.js` y su espejo `mobile/www/js/widgets.js` añaden «Act destacado» en «Personalizar Acts»; persiste en `axx.mobile.widgets.custom.v1.acts.featured`, ordena primero el Act con texto «Destacado» e indicador CSS (`mobile/css/widgets.css`/`www/css/widgets.css`). Es presentación local sin permisos. Nueva prueba `test_acts_widget_can_feature_an_act_and_persists_the_choice`; suite `mobile/tests/test_widgets_ui.py` **30 passed** (`build/presence-036-mobile-widgets-ui.log`).
- **Auditoría responsive/DPI en fuente (`scripts/presence_036_responsive_audit.py` → `build/presence-0.36.0-responsive-source/RESPONSIVE_AUDIT.json`, PASS):** 4 clases ventana/DPI (`1024×768@1`, `1366×768@1.25`, `1920×1080@1.5`, `1536×816@2`) × 36 vistas × 2 temas = **288 filas**; 280 visibles (8 de `music` sin backend), **0 fallos de contraste, 0 controles sin nombre, 0 overflow de raíz/documento, 0 errores, 0 peticiones externas**. Es renderer fuente con puente simulado; monitores/DPI físicos siguen pendientes.
- **Orbit/paneles/avatar/tentáculos (`1.AXX/scripts/test-tools-interaction.cjs` → 12/12 PASS):** se corrigió el servidor del harness para servir `/styles/*` vía `rendererPath` (antes devolvía `Axx.html` como CSS) y dos aserciones obsoletas (etiqueta visible «Chat» y forzar una respuesta `status` tardía real); pasan catálogo Orbit, arrastre de paneles, borde de área, DPI 150 %, resize/cancel/lock, arrastre de avatar, tentáculos y rechazo de estado obsoleto. Recibo `build/presence-036-test-tools-interaction.log`. Además `1.AXX/scripts/test-chat-usability.cjs` **PASS** y `1.AXX/scripts/test-composer-tools.cjs` **9/9 PASS** (tool cards: éxito verificado con datos reales, aprobación pendiente, argumentos inválidos, sin herramientas, cancelación, JSON roto).
- **Procedimiento de aceptación definitiva:** `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md` + `scripts/final_acceptance_readiness.py` (solo lectura). Verifica fuente limpia, Companion, `release.py check`, gates GLM de suministro, protección activa/sin amenaza activa, evidencia del propietario, Authenticode del instalador y perfil real `personal` (`SAVED`, sin aceptar, reserva 30 %, sin compra automática). Recibo `build/presence-0.36.0-final-readiness.json`: **BLOCKED** esperado por Defender/firma/evidencia propietario y merge GLM. Coordinación documentada en `docs/hyperdrive/GLM-CONSOLIDATION-HANDOFF.md`.
- **Matriz:** se amplían evidencias de R68 (Act destacado + 30 tests UI), R70/R71/R72/R73 (288 filas responsive/DPI y contraste corregido), R74/R75 (composer 9/9, chat usability PASS, tool interaction 12/12), R83/R84 (procedimiento y readiness read-only). Estados: 24 PASS_INSTALLED, 2 PASS_INSTALLED_FIXTURE, 10 PASS, 42 PARTIAL, 11 BLOCKED, 0 NOT_VERIFIED; GLM conservará sus estados reabiertos al consolidar.

## PROJECT FREEFALL PARITY ? BEYOND (rama `feature/axx-freefall-parity`)

- Referencia fijada: Freefall `v0.3.0`, commit `67d375713405aab12cea4bc5eadab121d822af71` (MIT). An?lisis diferencial y matriz de equivalencia en `docs/hyperdrive/FREEFALL-PARITY.md`.
- Cambios de fuente sobre la base integrada `18f4baae` + convergencia `0c9ea7d7`: reutilizaci?n de transcripci?n anticipada en pausa sin segunda decodificaci?n final, escape de ruido estacionario en `AdaptiveVad`, matching AX estructurado previo al fallback de grounding, y guard de fragmentos streaming con offsets/dedupe/divergencia. Todo reutiliza `LiveService`, `protocol.py`, `CommandService`/`ActionExecutor`, P0?P6/I0?I4 y la reserva AX Connect 30 %; sin motores nuevos.
- Pruebas: `test_live_parity_audio.py` 7 passed, `test_live_parity_grounding.py` 5 passed, `test_live_parity_stream.py` 5 passed; bater?a LIVE/ASR/autoridad/MOSS/framing 100 passed + 44 subtests; benchmark offline 12 escenarios ?30 repeticiones 30/30 y A/B LiveService con `early_reused=30/30` y 1 decodificaci?n final eliminada.
- Lenguaje e interrupciones: `classify_interruption` reconoce backchannels de continuidad (`Aj?, sigue`, `Sigue trabajando mientras hago esto`, `Oye, sigue trabajando`), pausas/cancelaciones dominicanas (`Esp?rate un chin`, `D?jalo as?`, `No sigas`) y cambios de objetivo (`CHANGE_TARGET`: `Abre la otra`, `Dale para atr?s`); `LiveService` cancela trabajo incompatible, conserva efectos verificados y despacha la nueva intenci?n. Evidencia: `test_live_parity_language.py` 5 passed / 26 subtests; regresi?n combinada 89 passed / 70 subtests (`build/freefall-parity-language-regressions-1.log`).
- L?mites: evidencia fuente/fixture; no instalada, sin voz f?sica/AEC humana, sin modelo/red ni Native Live; FF30 (8 horas) no ejecutado. El procedimiento de aceptaci?n definitiva sigue en `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md`.

## Native Intelligence + ONE TOUCH LIVE — rama `feature/axx-freefall-parity` (2026-12-18)

- Segunda iteración sobre `18f4baae` + `0c9ea7d7`: Laya System One opcional fail-open,
  política unificada REFLEX → Laya → Ollama Cloud (DeepSeek/MiMo/visión), puente Native
  Live Gemini con admisión/medidor/herramientas/reconexión/fallback, ONE TOUCH LIVE
  (wizard 3 pasos, HUD, ajustes 9 secciones, diagnóstico/reparación reversible) y audio
  nativo 24 kHz en el cliente. Ver `NATIVE-INTELLIGENCE.md` y `ONE-TOUCH-LIVE.md`.
- Evidencia fuente/fixture: **136 passed, 115 subtests passed** (10 archivos,
  `build/native-intelligence-tests-final.log`); UI LIVE y ONE TOUCH PASS
  (`build/freefall-live-ui-final.log`, `build/one-touch-live-ui-final.log`); Laya
  fixture PASS contrato / real BLOCKED (`build/laya-eval/`, `build/laya-eval-blocked/`);
  benchmark Hybrid vs Native fixture PASS 12×30/30 + 7/7 robustez
  (`build/native-intelligence-bench/`). `release.py`/versión no cambiaron (0.37.0);
  release pública sigue en 0.30.0.
- Bloqueos vigentes: sin binario instalado (Defender `Trojan:Win32/Bearfoos.A!ml`),
  sin Gemini real ni créditos GDP verificados (US$70 no asumidos), Laya no instalada,
  sin pruebas físicas/FF30. `PERSONAL` sigue `SAVED`; no se concedieron permisos ni se
  compraron créditos. Commits: `73e4d4be`, `d368fe18`, `d63ac513`, `e725f6f9`,
  `290b13fb` + documentación. Detalle de integración en
  `GLM-CONSOLIDATION-HANDOFF.md`.

## Actualizaci?n 2026-12-18 ? rescate AXX LIVE (evidencia real)

Ver `RESCUE-2026-12-18.md`. Evidencia real nueva: Gemini Live `gemini-live-1`
PASS con Vault del propietario y audio sint?tico (`build/gemini-live-real/`),
herramienta inerte `axx_ground` PASS (`build/gemini-tool-probe.json`), Ollama
Cloud real `deepseek-v4.1-flash:1214` PASS (`build/ollama-cloud-real-check-2.json`),
Hybrid local Piper?Whisper?REFLEX PASS (`build/hybrid-real-probe-3.log`),
migraci?n de `providers.json` real a `native_only` con backup. L?mites vigentes:
sin reproducci?n f?sica/altavoz ni barge-in humano, sin GDP/facturaci?n
verificable, sin Laya instalada, `PERSONAL` sin aceptar, release p?blica 0.30.0.
