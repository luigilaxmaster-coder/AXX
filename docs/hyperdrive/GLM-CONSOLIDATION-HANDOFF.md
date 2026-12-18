# Handoff para consolidación GLM-5.4 — PROJECT PRESENCE

Fecha: 2026-12-18. Rama de convergencia: `codex/axx-luna-convergence` (`476ec35066c240ebb6a35e3266719473e7b93d8e`). Rama de auditoría independiente (GLM-5.4): `codex/presence-independent-audit` (`d19ba048` al redactar este handoff).

## Propósito

GLM-5.4 conserva la auditoría independiente y su rama. Este handoff documenta los cambios de convergencia posteriores a `bef4f0a0` para consolidarlos sin sobrescribir ninguna de las dos líneas. **No fusionar a ciegas ni reescribir commits de GLM**; conservar sus estados reabiertos de matriz, sus gates de suministro y sus pruebas independientes.

## Qué conserva GLM (no sobrescribir)

Archivos y correcciones de `codex/presence-independent-audit` que deben prevalecer en la consolidación:

- LIVE/P6/MOSS/ASR: `backend/live/service.py`, `backend/live/ws.py`, `backend/live/presence.py`, `backend/permission_broker.py`, `backend/speech/moss_tts.py`, `backend/speech/offline_asr.py`, `backend/server.py`, `scripts/build-windows.ps1`, `scripts/release.py`, `scripts/install-verified-windows.ps1`, `scripts/windows-security-preflight.ps1`, `scripts/verify-installed-files.py`, `scripts/security_bearfoos_audit.py`, `scripts/test_release.py`, `scripts/test_windows_security_preflight.py`, `scripts/test_security_bearfoos_audit.py`, `scripts/test_sanitizer.py`, `package.json`, `package-lock.json`, `scripts/prepare-monaco.cjs`.
- UI/estilo que GLM tocó: `1.AXX/scripts/live/freefall-live.css`, `1.AXX/scripts/live/freefall-live.js`, `1.AXX/scripts/verify-presence-layout.py`, `docs/security/*`.
- Matriz/doc de auditoría: `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` (reabrió R08/R11/R15–R17/R19/R21/R30/R31/R33–R36/R38/R46/R70/R79/R80/R84/R88 y añadió evidencia), `docs/security/PRESENCE-INDEPENDENT-*.md`, `docs/security/PRESENCE-MICROSOFT-SUBMISSION.md`.
- Sus pruebas: `backend/tests/test_presence_independent_*.py`, `scripts/test_sanitizer.py`, `scripts/test_windows_security_preflight.py`, `scripts/test_security_bearfoos_audit.py`, `scripts/test_release.py`.

## Qué aporta esta convergencia (desde `58d758ce`)

1. **Contraste real corregido (`1.AXX/styles/layout.css`):** `#cw-delete`/`#cw-group-delete` en `#view-chat[data-layout=messages]` usaban `#bf3b3b` fijo (2,65:1 oscuro / 4,32:1 claro). Ahora usan el rol AXX `--danger` en capa `axx.layout` posterior; sin tocar `chat-workspace.css` protegido ni `mobile/design-baseline.json`.
2. **Widget Studio móvil R68 — seleccionar Act destacado:** en `mobile/js/widgets.js` (y espejo `mobile/www/js/widgets.js`) el editor de Acts permite elegir «Act destacado»; se persiste en `axx.mobile.widgets.custom.v1.acts.featured`, se ordena primero en el widget con indicador CSS (`mobile/css/widgets.css` y `mobile/www/css/widgets.css`) y texto accesible «Destacado». Es solo presentación local; no concede permisos. Nueva prueba en `mobile/tests/test_widgets_ui.py`; suite UI de widgets **30 passed**.
3. **Auditoría responsive/DPI fuente (`scripts/presence_036_responsive_audit.py`):** 4 clases ventana/DPI (`1024×768@1`, `1366×768@1.25`, `1920×1080@1.5`, `1536×816@2`) × 36 vistas × 2 temas = **288 filas**; 280 visibles (8 de `music` sin backend), **0 contraste, 0 nombres faltantes, 0 overflow, 0 errores, 0 externas**, tras corregir `#cw-delete`. Recibo `build/presence-0.36.0-responsive-source/RESPONSIVE_AUDIT.json` **PASS** (fuente/fixture, no monitores físicos).
4. **Interacción Orbit/paneles/avatar/tentáculos (`1.AXX/scripts/test-tools-interaction.cjs`):** se corrigió el harness para servir `/styles/*` por `rendererPath` (antes devolvía `Axx.html` a CSS) y se actualizaron dos aserciones obsoletas (etiqueta visible «Chat» y forzar respuesta `status` tardía real); **12/12 PASS** (`build/presence-036-test-tools-interaction.log`): catálogo Orbit, arrastre de paneles, borde de área de trabajo, DPI 150 %, resize/cancel/lock, avatar, tentáculos y respuesta obsoleta. `test-chat-usability.cjs` **PASS** y `test-composer-tools.cjs` **9/9 PASS**.
5. **Procedimiento de aceptación definitiva:** `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md` + `scripts/final_acceptance_readiness.py` (solo lectura). Valida fuente limpia, Companion PASS, `release.py check`, presencia de gates GLM (`windows-security-preflight.ps1`, `install-verified-windows.ps1`), protección activa y ausencia de amenaza activa, evidencia del propietario sobre Defender/Microsoft, Authenticode del instalador y estado real `personal` (`SAVED`, sin aceptar, reserva 30 %, sin compra automática). Recibo actual `build/presence-0.36.0-final-readiness.json` = `BLOCKED` (esperado).
6. **Readiness final sobre ?rbol limpio (`476ec350`):** `source_clean=READY`, `companion_contract=READY` (revalidado PASS tras los cambios m?viles), `release_check=READY`, `defender_protection_active=READY`, `no_active_axx_threat=READY` (10 detecciones hist?ricas conservadas), `personal_profile_preserved_saved=READY` (`SAVED`, reserva 30 %, `auto_purchase=false`); bloqueado ?nicamente por `glm_supply_chain_gate=PENDING_GLM_MERGE`, `microsoft_or_owner_resolution=WAITING_OWNER_EVIDENCE`, `installer_authenticode_valid=WAITING_SIGNED_INSTALLER`.
7. **Pruebas fuente ya incorporadas antes de este handoff:** Cua 0.76.3 fixture real + Calculadora en segundo plano (`cua-native.json`, `cua-real-app.json`), OMEGA IV `PARTIAL` con SPC-10 PASS (`build/omega4-0.36.0-cua/`), Galería 15 Spaces + VirtualCursorOverlay 16/16 (`GALLERY_CURSORS.json`), `test-spaces-portal.py` PASS, Notch chat/docking PASS, Widget Studio renderer 8/8, WebView2 recursos 36×3 PASS, ASR/MOSS idle release real, superficies fuente 72 filas PASS, Bearfoos audit y borrador Microsoft.

## Archivos tocados por esta convergencia (para merge)

- `1.AXX/styles/layout.css` (override de contraste en `@layer axx.layout`).
- `1.AXX/scripts/test-tools-interaction.cjs` (harness CSS + expectativas actualizadas).
- `mobile/js/widgets.js`, `mobile/www/js/widgets.js`, `mobile/css/widgets.css`, `mobile/www/css/widgets.css`, `mobile/tests/test_widgets_ui.py`.
- `scripts/presence_036_responsive_audit.py`, `scripts/final_acceptance_readiness.py`, `scripts/presence_036_rollback_fixture.py`.
- `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md`, `docs/hyperdrive/GLM-CONSOLIDATION-HANDOFF.md`, y secciones añadidas en `PROJECT_PRESENCE.md`, `PROJECT_INFINITY.md`, `PRESENCE-DEEPSEEK-HANDOFF.md`, `docs/releases/0.36.0.md`, `PRESENCE-ACCEPTANCE.csv`.
- `backend/tests/test_omega2_autonomy.py` (matcher de fixture actualizado a `[ATLAS] … Reglas:`; sin cambio de producto).
- No se tocaron archivos de la lista de GLM ni `mobile/design-baseline.json`.

## Contratos efectivos

- **Widgets móviles (`mobile/js/widgets.js`):** `localStorage['axx.mobile.widgets.custom.v1']` mantiene `acts: { featured?: string, color?: string, density?: 'compact'|'regular'|'detailed' }`. `featured` solo se aplica si coincide con un `act_id` presente en `board.acts.acts`; nunca viaja al backend ni concede permisos. `Acts` renderiza primero el Act destacado con `data-act-id`, `data-featured="true"` y texto visible «Destacado». El backend `/v1/widgets` no cambia su contrato (`widgets_version: 1`).
- **Contraste destructivo de chat (`1.AXX/styles/layout.css`):** regla dentro de `@layer axx.layout` con `color: var(--danger)` bajo `body.native.axx-resident[data-ui-theme]` y fallback `#9f3d37`; preserva `chat-workspace.css` protegido y `mobile/design-baseline.json` intacto.
- **Harness Orbit/interacción (`1.AXX/scripts/test-tools-interaction.cjs`):** sirve `Axx.html`, `/scripts/*` y `/styles/*` con `rendererPath`; nombre accesible `Chat`, etiqueta visible `Chat` y `svg` presente; el caso de estado obsoleto fuerza una consulta `status` pendiente cambiando temporalmente `Axx.resident.geometry` a `null` y restaurándola antes del arrastre.
- **Readiness (`scripts/final_acceptance_readiness.py`):** solo lectura; salida `kind=FINAL_ACCEPTANCE_READINESS` con `gates`, `blocked_by` y `ready_for_install_acceptance`; exit 0 salvo `--require-ready`; no instala, no lanza Axx, no cambia Defender ni acepta perfiles. `--installer` consulta `Get-AuthenticodeSignature`; `--owner-resolution-evidence` aporta la evidencia del propietario.
- **Auditoría responsive (`scripts/presence_036_responsive_audit.py`):** `AXX_RESPONSIVE_QUICK=1` ejecuta 2 configuraciones y vistas críticas; por defecto 4 clases ventana/DPI × 36 vistas × 2 temas; salida `build/presence-0.36.0-responsive-source/RESPONSIVE_AUDIT.json`.

## Orden de consolidación recomendado

1. En la rama de GLM (o rama nueva de integración), fusionar `codex/axx-luna-convergence` en un commit de merge dedicado; resolver solo conflictos de matriz/documentación conservando los estados reabiertos de GLM y **añadir** la evidencia de convergencia (no reemplazar). En código, conservar las versiones de GLM en `backend/speech/*`, `backend/live/*`, `backend/permission_broker.py`, `scripts/release.py`, `scripts/build-windows.ps1`, `scripts/prepare-monaco.cjs`, `package*.json`; conservar de convergencia `layout.css`, widgets móviles y scripts nuevos.
2. Ejecutar pruebas combinadas: `test_presence_independent_*`, `test_freefall_live`, `test_presence_authorization/profiles`, `test_memory_http`, `test_degraded_provider_config`, `test_sanitizer`, `test_windows_security_preflight`, `test_security_bearfoos_audit`, `test_release`, `mobile/tests/test_widgets_ui.py`, `scripts/test-composer-tools.cjs`, `test-chat-usability.cjs`, `test-notch-*.cjs`, `presence_036_responsive_audit.py`, `presence_036_gallery_cursors.py`, `test-spaces-cua-native.py`, `probe-spaces-cua-real-app.py`, `run-omega-v4.py`.
3. Regenerar **siempre** `python -X utf8 scripts/validate_companion.py --output build/companion-validation.json` tras el merge (los inputs móviles cambiaron) y verificar `validate_receipt` PASS.
4. Ejecutar `python -X utf8 scripts/final_acceptance_readiness.py` sobre el commit de integración limpio; debe seguir `BLOCKED` mientras falten evidencia del propietario/Defender, instalador firmado o archivos GLM. No forzar `READY`.
5. Solo cuando el propietario resuelva Defender/Microsoft y firme Authenticode: seguir `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md` con un único responsable de versión/build/instalación/publicación.

## Evidencia reproducible de esta pasada (local, sin instalar)

| Prueba | Resultado | Ruta |
| --- | --- | --- |
| Auditoría responsive/DPI fuente (288 filas) | PASS; 0 contraste/nombres/overflow/errores | `build/presence-0.36.0-responsive-source/RESPONSIVE_AUDIT.json`, `build/presence-036-responsive-audit.log` |
| Widgets móviles UI + Act destacado | 30 passed | `build/presence-036-mobile-widgets-ui.log`, `build/presence-036-mobile-widget-feature.log` |
| Tool cards/composer | 9/9 PASS | `build/presence-036-composer-tools.log` |
| Chat usability | PASS | `build/presence-036-test-chat-usability.log` |
| Orbit/paneles/avatar/tentáculos | 12/12 PASS | `build/presence-036-test-tools-interaction.log` |
| Readiness de aceptación | BLOCKED esperado (sin firma/evidencia/merge GLM) | `build/presence-0.36.0-final-readiness.json` |

## Limitaciones que no se elevan

- Nada de esto acredita runtime instalado de la candidata integrada: el build 7 sigue bloqueado por Defender y no hay binario firmado.
- La auditoría responsive es Chromium fuente con puente Tauri simulado; DPI físicos/multi-monitor siguen requiriendo prueba nativa.
- Widgets Android físicos, voz humana AEC/double-talk/barge-in, Companion físico y Native Live siguen bloqueados/pendientes.
- OMEGA III/IV/V y Orbit instalados de la candidata final deben re-ejecutarse tras la resolución de Defender; los recibos actuales son de build 5/6 o fuente/fixture.

## Anexo Freefall parity (rama aislada `feature/axx-freefall-parity`, 2026-12-18)

- Esta rama parte de `18f4baae` (GLM 0.37.0), integra la convergencia `0c9ea7d7` en `f4f138ba` + `12e4d0cd`, y a?ade paridad Freefall en commits peque?os: `b443cb04` (reutilizaci?n de transcripci?n anticipada en pausa + escape de ruido estacionario en VAD), `e6fefcd2` (grounding AX estructurado antes del fallback), `5a89de07` (guard de fragmentos streaming con offsets/dedupe/divergencia), `d3f21265` (benchmark offline), `e329b191` (documento `FREEFALL-PARITY.md`), `2533a314` (interrupciones/backchannels en espa?ol dominicano y `CHANGE_TARGET`).
- Referencia fijada: Freefall `v0.3.0`, commit `67d375713405aab12cea4bc5eadab121d822af71` (MIT, aviso conservado en `FREEFALL-PARITY.md`). No se copi? arquitectura macOS ni se a?adieron motores duplicados.
- Evidencia fuente/fixture: `test_live_parity_{audio,grounding,stream,language}.py` (22 tests / 36 subtests), regresi?n LIVE/ASR/autoridad/MOSS/framing + paridad 100 passed / 44 subtests (`build/freefall-parity-live-regressions-3.log`), regresi?n combinada de lenguaje 89 passed / 70 subtests (`build/freefall-parity-language-regressions-1.log`), UI AudioWorklet PASS (`build/freefall-parity-live-ui.log`) y benchmark 12?30/30 + A/B LiveService con `early_reused=30/30` (`build/freefall-parity-bench/`).
- L?mites honestos: evidencia no instalada; sin voz f?sica/AEC humana, modelo/red, Native Live, monitores f?sicos ni FF30 (8 h). Defender/firma/instalaci?n de 0.37.0 siguen bloqueados y son responsabilidad del propietario/GLM. Al integrar, conservar la matriz reabierta de GLM y regenerar `validate_companion.py` solo si los inputs m?viles cambian respecto de su rama.

## Anexo Native Intelligence + ONE TOUCH LIVE (rama aislada `feature/axx-freefall-parity`, 2026-12-18)

- **Commits nuevos (encima de `8103b9c2`):** `73e4d4be` (Laya `/v1/systemone` +
  `credentials.py` + política unificada REFLEX→Laya→Ollama Cloud), `d368fe18`
  (`native_live.py`: Gemini Live Interactions WebSocket inyectable, admisión,
  medidor SQLite, catálogo/precios, herramientas, reconexión/fallback), `d63ac513`
  (integración en `backend/live/service.py`, `http_api.py`, `server.py`, nuevo
  `one_touch.py` y pruebas), `e725f6f9` (UI ONE TOUCH: `one-touch-live.js`, HUD,
  wizard, ajustes 9 secciones, audio nativo, presencia/Magic Pen; `Axx.html`,
  `freefall-live.js/css` y harness UI), `290b13fb` (`eval_laya_dominican.py`,
  `bench_native_live.py`) y el commit de documentación (`NATIVE-INTELLIGENCE.md`,
  `ONE-TOUCH-LIVE.md`, este anexo y secciones en FREEFALL/PRESENCE/INFINITY).
- **Archivos nuevos:** `backend/inference/systemone.py`, `backend/live/credentials.py`,
  `backend/live/unified.py`, `backend/live/native_live.py`, `backend/live/one_touch.py`,
  `backend/tests/test_{systemone_adapter,unified_intelligence,native_live_protocol,native_live_integration,one_touch_live}.py`,
  `1.AXX/scripts/live/one-touch-live.js`, `scripts/{eval_laya_dominican,bench_native_live,test-one-touch-live-ui}.py`,
  `docs/hyperdrive/{NATIVE-INTELLIGENCE,ONE-TOUCH-LIVE}.md`.
- **Archivos compartidos con GLM que esta rama tocó de forma aditiva:** `backend/live/service.py`,
  `backend/live/http_api.py`, `backend/server.py`, `backend/live/ws.py` no tocado,
  `1.AXX/scripts/live/freefall-live.js`, `freefall-live.css`, `1.AXX/Axx.html`,
  `scripts/test-freefall-live-ui.py`. Al consolidar, **no sobrescribir a ciegas**:
  conservar las correcciones de auditoría independiente de GLM (cola WS acotada,
  autoridad P0–P6, MOSS/ASR, `release.py`, build/supply-chain, tests
  `test_presence_independent_*`) y fusionar los hooks/endpoints nuevos de esta rama;
  repetir las suites y regenerar `validate_companion.py`.
- **Contratos nuevos:** `GET /axx-api/live/{engine,systemone,readiness,setup}`;
  `POST /axx-api/live/{native/start,native/stop,systemone/decide,setup/step,setup/gemini,engine/mode,diagnostics/repair}`;
  `POST /axx-api/live/profile` acepta `live_session_id`. Modos:
  `engine.experience_mode=automatic|hybrid|native`; `engine.mode=hybrid|native|duplex_experimental`.
  `connect_gemini_vault` guarda en Vault DPAPI (`storage='vault_dpapi'`,
  `verified=false`) y no verifica créditos ni conecta. Step 3 del wizard nunca activa
  el broker; el preset recomendado es P6, iniciativa por defecto I2 (ajustable I0–I4,
  espejada a `presence.initiative_level`).
- **Evidencia fuente/fixture:** 136 passed / 115 subtests
  (`build/native-intelligence-tests-final.log`); UI LIVE PASS
  (`build/freefall-live-ui-final.log`); UI ONE TOUCH PASS 50 peticiones / 0 errores
  (`build/one-touch-live-ui-final.log`); Laya fixture PASS contrato y real BLOCKED
  (`build/laya-eval/`, `build/laya-eval-blocked/`); benchmark 12×30/30 + 7/7 robustez
  (`build/native-intelligence-bench/`). Companion pendiente de re-ejecución final en
  `build/companion-validation.json`.
- **Bloqueos que se heredan sin elevar:** Defender `Trojan:Win32/Bearfoos.A!ml`
  (ThreatID `2147731250`) activo sin exclusiones y sin binario instalado; no se
  compiló/instaló/relanzó nada; créditos GDP US$70 sin verificar (no se asumieron ni
  consumieron); sin llamada/credencial Gemini real; Laya no instalada ni pesos
  descargados; sin voz física/AEC/double-talk humana, Companion físico, Android físico
  ni FF30 (8 h). Perfil real `AXX LIVE — PERSONAL` intacto en `SAVED`; release pública
  sigue en 0.30.0 y versión de escritorio 0.37.0 sin cambio.
- **Orden recomendado de integración:** fusionar commits pequeños en una rama de
  integración, resolver solo conflictos aditivos en `service.py/http_api.py/server.py`
  y UI, ejecutar `test_systemone_adapter`, `test_unified_intelligence`,
  `test_native_live_protocol`, `test_native_live_integration`, `test_one_touch_live`,
  `test_freefall_live`, `test_live_parity_*`, `test_presence_independent_*`, las dos
  UI fuente y `validate_companion.py`; conservar `PRESENCE-ACCEPTANCE.csv` y
  `mobile/design-baseline.json` intactos.

## Actualizaci?n 2026-12-18 ? rescate AXX LIVE / Gemini real

Ver `docs/hyperdrive/RESCUE-2026-12-18.md` para el diagn?stico completo. Resumen
para integraci?n: los cambios de rescate tocan `backend/live/native_live.py`,
`protocol.py`, `service.py`, `one_touch.py`, `http_api.py`,
`backend/speech/offline_asr.py`, `backend/inference/provider_settings.py`,
`backend/server.py`, `1.AXX/scripts/live/{freefall-live,one-touch-live}.js` y
tests nuevos (`test_live_rescue.py`, `scripts/verify_gemini_live_real.py`). La
entrada real `gemini` de `%LOCALAPPDATA%\Axx\providers.json` qued? migrada a
`native_only` con backup `.pre-native-normalize.bak`; no se toc? el perfil
`AXX LIVE ? PERSONAL` ni se fabric? consentimiento. Evidencia real:
`build/gemini-live-real/gemini-live-real.json`, `build/gemini-tool-probe.json`,
`build/hybrid-real-probe-3.log`, `build/ollama-cloud-real-check-2.json`. El
worktree `presence-independent-audit` de GLM no fue modificado. Antes de
integrar: re-ejecutar la suite focalizada, las UI fuente y
`validate_companion.py` en el ?rbol fusionado; no reemplazar
`PRESENCE-ACCEPTANCE.csv` ni `mobile/design-baseline.json`.
