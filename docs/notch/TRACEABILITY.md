# Reparación 0.23.8 · 2026-11-29

| Requisito | Corrección | Evidencia |
| --- | --- | --- |
| Consultas consistentes en conexiones compartidas | Caché de sentencias desactivada en 32 conexiones de producción | `backend/tests/test_sqlite_concurrency.py` y estrés de lectura sobre perfil habitual |
| Respuesta real de la aplicación | Backend corregido bajo el host nativo y el perfil habitual | 24 respuestas HTTP 200 sin errores SQLite nuevos; usuario confirma que ahora responde |
| Conservación de datos | Sin migraciones, borrados ni reinicio de preferencias | Integridad SQLite y suites de memoria/olvido; recibos de actualización separados |

Detalle: [0.23.8](../releases/0.23.8.md). La aceptación de candidata y la instalación final se registran por separado.

---
# Incremento 0.23.7 · 2026-11-29

| Requisito | Implementación | Verificación |
| --- | --- | --- |
| Tamaño y reflujo legible | Preferencias aditivas, layout y container queries | 40 combinaciones browser y barra mínima |
| Permanencia y recuperación | Temporizador por interacción, región del borde y atajo | Browser y verificador nativo |
| Cualquier monitor | Selector, destino del cursor, geometría y reconciliación DPI nativa | Fixtures de origen negativo y dos monitores reales |
| Chat de tres agentes | Connect durable, CLI/ACP y conservación de borradores | Tests backend y respuestas reales en conversaciones propias |
| Música sincronizada sin rótulos ajenos | MediaHub16/NativeMusic y supresión visual acoplada | Tres fases y ausencia del rótulo fuera del notch |

El estado final de instalación/publicación se acredita mediante los recibos privados de la entrega. Detalle y límites: [0.23.7](ADAPTIVE-NOTCH-AND-DIRECT-CHAT-0.23.7.md). Las filas inferiores conservan su estado histórico.

---
# AXX Project Singularity — Phase II Traceability Matrix

## Incremento Obsidian y chat directo — 2026-11-27

| ID | Requisito | Autoridad / implementación | Evidencia | Estado |
| --- | --- | --- | --- | --- |
| OBS-01 | Muñeco real integrado, sin identidad de muestra | `SoftwareRenderer.captureIdentityPNG`, `notch-ui.js` | Capturas Chromium y WebView2; test de cero llamadas a `tendril()` y restauración del renderer | `NATIVE_VALIDATED` para el retrato, no para dictado físico |
| OBS-02 | Perfiles, material, acento, tamaño, contraste y movimiento | Preferencias aditivas; normalización y panel de personalización | `test-notch-obsidian.cjs`, `02-personalization.png` | `AUTOMATED_TESTS_PASSED` |
| OBS-03 | Navegación clara y acción «Escribir» directa | Inicio / Acciones / Archivos / Chat / Ajustes; geometría semántica | Suite UI y 13 comprobaciones de layout/navegación | `AUTOMATED_TESTS_PASSED` |
| OBS-04 | Chat con conversaciones y proyectos reales de Codex | Connect existente, thread/list/read/resume y mismo threadId | `live-session-probe.json`: respuesta real en sesión efímera; WebView2: selector habilitado, 16 opciones del proyecto seleccionado | `NATIVE_VALIDATED` para descubrimiento/lectura; envío real probado en backend, no con teclado físico |
| OBS-05 | Saldos de cinco horas y semanales | `account/rateLimits/read`, porcentajes y resets reales | `live-readonly.json`; WebView2 con dos ventanas reales | `NATIVE_VALIDATED` para Codex |
| OBS-06 | Conversación con Claude Code local | Adaptador CLI dentro del lifecycle de Connect; stdin, sin herramientas/hooks/MCP | CLI 2.1.111 y 27 sesiones detectadas; tests de transporte y aislamiento | `PARTIALLY_IMPLEMENTED`: inferencia y cuotas reales pendientes |
| OBS-07 | Antigravity | Requiere instalación/conexión CLI/ACP y validación real | No se encontró `agy` en rutas revisadas; envío bloqueado con explicación | `BLOCKED` por conexión ausente; no se afirma soporte |
| OBS-08 | Rechazo, desconexión y reconciliación sin duplicar envío | ID durable existente; bloqueo de destino; GET al mismo request_id | Browser: rechazo BUSY conserva borrador; pérdida tras admisión no repite POST | `AUTOMATED_TESTS_PASSED` |
| OBS-09 | Preservación y compatibilidad | Flag opt-in; `/v1` y baseline protegidos conservados | Recibo `build/obsidian/companion-validation.json` PASS | `AUTOMATED_TESTS_PASSED`; Android físico separado |
| OBS-10 | Candidata aislada revisable | Debug Tauri + `AXX_DEV_SOURCE_BACKEND=1`, perfil `com.axx.obsidian-candidate` | `build/obsidian/native/`, lanzador privado `Launch-Obsidian.ps1` | `NATIVE_VALIDATED` para arranque/renderer/backend; sin instalación/publicación |

Las filas Phase II conservadas debajo son históricas y no convierten las funciones nuevas en aceptadas. Especificación y límites: [Obsidian](OBSIDIAN-DESIGN-AND-DIRECT-CHAT.md).

Classification taxonomy used strictly across all entries:
`NOT_STARTED` | `DESIGNED_ONLY` | `SCAFFOLDED` | `PARTIALLY_IMPLEMENTED` | `IMPLEMENTED_UNTESTED` | `AUTOMATED_TESTS_PASSED` | `NATIVE_VALIDATED` | `ACCEPTED` | `BLOCKED` | `DEFERRED_WITH_JUSTIFICATION`

| ID | Invariant / Requirement | Phase | Architecture / Symbol | Verification Evidence | Status |
|---|---|---|---|---|---|
| REQ-00 | Branch isolation, baseline hashes & repo integrity (`INV-06`, `INV-08`) | A | `feat/notch-singularity`, `.agents/rules/axx-singularity.md`, `mobile/design-baseline.json`, version `0.23.5` untouched | `python scripts/validate_companion.py --output build/companion-validation.json` | `AUTOMATED_TESTS_PASSED` |
| REQ-01 | Single runtime, dual presentation (`INV-01`) | D/F | [notch-coordinator.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-coordinator.js) reading live `App`, `Companion`, `CommandLibrary`, `NativeMusic`, `NativeVoice`, `MagicPen`, `Transfer`, `Evolution3` | `test-notch-core.cjs`, `test-notch-ui.cjs`, `test-notch-phase2.cjs`, live `Axx.exe` WinRT Media + Timer | `NATIVE_VALIDATED` |
| REQ-02 | Zero tentacles & CPU renderer suspend when docked (`INV-02`) | D/F | `tendrilsBlocked()` in [notch-state.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-state.js), `OrganicTendrils`, `OrganicDesk`, `FlowExperience`, `SoftwareRenderer.setHidden(true)`, `#task-chip` suppressed | `test-notch-core.cjs`, `test-notch-ui.cjs`, `test-notch-phase2.cjs` (`renderer.hidden === true`, `tendrilVisible: false`), `native-window-expanded.png` | `NATIVE_VALIDATED` |
| REQ-03 | Reversible `DockSnapshot` + deliberate docked edit preservation (`INV-03`) | D/F | [notch-snapshot.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-snapshot.js), `explicitIdentityEditRevision` | `test-notch-core.cjs` (`864×` matrix), `test-notch-phase2.cjs` (`form: 7, palette: 2` edit while docked preserved on undock) | `AUTOMATED_TESTS_PASSED` |
| REQ-04 | Native Windows geometry revisioning & `hit_map` epoch lock (`INV-07`) | E/G | `src-tauri/src/resident.rs`, `src-tauri/src/lib.rs`, `1.AXX/Axx.html` (`bridge.hit` checks `accepted !== false`) | `cargo test` (`45` passed), live `Axx.exe` (`hit_map` `epoch: 0 -> { accepted: false, epoch: 1, revision: 7 }`), `test-notch-phase2.cjs` (`droppedAfterStale: 1`) | `NATIVE_VALIDATED` |
| REQ-05 | Click-through (`WS_EX_TRANSPARENT`) & selective click focus (`allow_click_focus`) | E/G | `HostState.allow_click_focus`, `notch_focus`, `mouse_hook`, `ignore_pointer` in `src-tauri/src/lib.rs` | Unit/Challenge tests (`transparent_clickthrough_challenge_test`: `5/5`); live cross-app desktop mouse click-through **blocked in non-interactive agent session** (`GetCursorPos == 0` / locked WinSta0) | `BLOCKED` (live interactive desktop click-through check) |
| REQ-06 | Trajectory-aware dock approach & C0/C1 motion + Reduced Motion | D/F | [notch-layout.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-layout.js) (`evaluateApproach`), [notch-motion.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-motion.js) | `test-notch-core.cjs`, `test-notch-phase2.cjs` (`02-approach-preview.png`, Run 2 `reducedMotion: 'reduce'`) | `AUTOMATED_TESTS_PASSED` |
| REQ-07 | Adaptive Composition Engine 2.0 (`L0..L5`) & Orbit/Parallel 2.0 | H | [notch-layout.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-layout.js), [notch.css](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch.css), [notch-ui.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-ui.js) | `test-notch-phase2.cjs` screenshots (`03-compact-idle.png` through `11-undocked-restored.png`) + `native-window-expanded.png` (`dpi: 120`, `580×424`) | `NATIVE_VALIDATED` |
| REQ-08 | Media Panoramic + WinRT `time`/`duration`/`canSeek`/`peak`/`sessions` | L | [notch-projections.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-projections.js), `src-tauri/src/system_media.rs` | `test-notch-phase2.cjs` (`05-media-panoramic.png`), live `Axx.exe` reading host GSMTC player (`01:25 / 03:50`) | `NATIVE_VALIDATED` |
| REQ-09 | Agent Observatory, DevPulse (`gitPanel`), Approval Inbox (`wa-*`) | L | [notch-projections.js](file:///c:/Users/luigi/Desktop/axx2/1.AXX/scripts/notch/notch-projections.js) (`collectAgentProjections`), `workApprovals`, `agentTimeline` | `test-notch-phase2.cjs` (`07-agent-observatory.png`), `test-notch-ui.cjs` | `AUTOMATED_TESTS_PASSED` |
| REQ-10 | Portal 2.0 Smart Shelf + Intent 2.0 + Capability Passport | I/J | `#notch-portal-zone`, `#notch-intent-form`, `#notch-capability-passport`, `Safe Offline Queue` | `test-notch-phase2.cjs` (`06-intent-palette.png`, `08-portal-shelf.png`, `queuedAfterOffline: 1`), `test-command-library.cjs` (`34/34`), `native-window-expanded.png` | `NATIVE_VALIDATED` |
| REQ-11 | Stage 2.0 & Detachable Continuum (`Desacoplar Stage` / `Reacoplar`) | K | `#notch-stage-bar`, `SET_STAGE_DETACHED`, shared `#panel[data-notch-stage="true"]` | `test-notch-phase2.cjs` (`09-stage-continuum.png`: Portal attachments preserved in live chat composer) | `AUTOMATED_TESTS_PASSED` |
| REQ-12 | Resource Lens, Recall & Threads, Context Freeze, Privacy Curtain, High Contrast | M | `collectRecallData`, `TOGGLE_CONTEXT_FREEZE`, `privacyCurtain`, `forced-colors: active` CSS rules | `test-notch-phase2.cjs` (`10-privacy-highcontrast.png` @150% scale) | `AUTOMATED_TESTS_PASSED` |
| REQ-13 | Native hotkeys, tray toggle & fullscreen suppression across monitors | E | `Alt+Shift+N` (`id=1004` + DOM keydown), `resident-notch-toggle`, `notch_fullscreen_status`, `notch_monitors` | Live `Axx.exe` `notch_monitors` (`DISPLAY1` + `DISPLAY2`), `notch_fullscreen_status`, `test-notch-phase2.cjs` Run 3 (`hiddenVisible: false -> recoveredVisible: true`); tray physical click requires unlocked desktop | `AUTOMATED_TESTS_PASSED` (Native IPC verified; physical click `BLOCKED` in agent session) |
| REQ-14 | Companion `/v1` compatibility & existing AXX integrity | N/O | `mobile/companion-contract.json`, `mobile/design-baseline.json` | `validate_companion.py`: `contract: 15`, `backend: 119 (1 skipped)`, `browser: 60`, `selector: 8` | `AUTOMATED_TESTS_PASSED` |
