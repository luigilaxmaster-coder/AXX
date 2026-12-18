# Handoff DeepSeek → Codex (chat de al lado)

_Actualizado: 2026-12-18 (rama `codex/axx-luna-convergence`; correcciones posteriores a `a56810f6` incluidas)._

## Lo que se hizo aquí

- **AXX LIVE (0.35.0 + 0.36.0)**: motor `backend/live/` (PCM 16 kHz/20 ms `AXL1`, ring ≥250 ms, VAD 140/300/600 ms, prefijo estable/provisional, REFLEX determinista con variantes ASR, invalidación por negación/intención, barge-in/backchannels, TTS heard-only, percepción con dedupe/backpressure, presencia/iniciativa I0–I4, aprendizaje con holdout, misiones, backups). Cliente `1.AXX/scripts/live/` con AudioWorklet, duck local <50 ms, stop <150 ms, hotkeys `Ctrl+Alt+L`/`Ctrl+Alt+I`, HUD flotante compacto y centro de Autorizaciones.
- **Correcciones críticas**: (1) WebSocket LIVE acepta solo origine Tauri (`http://tauri.localhost`…) con ticket de un solo uso; (2) **admisión atómica**: `simplicity.execute_local_command` ahora pasa `memory_scope`/`memory_context_id`/`memory_dependencies` de la conversación a `CommandService.prepare`, desbloqueando órdenes deterministas y LIVE reales (antes fallaban con «Captured chat context is required» / «La autorización cambió antes del despacho»).
- **Autorización P0–P6**: motor en `backend/authorization.py`, integración con `UnifiedPermissionBroker` (generación/fencing SQLite, admisión atómica, revocación global que pausa el perfil). Perfiles del propietario; **`AXX LIVE — PERSONAL` (P6 · I2)** sembrado `SAVED` con `owner_confirmed` obligatorio, exclusiones de gestores de contraseñas, `auto_grant:false`, reserva AX Connect 30 %, sin compras. **Delegación persistente hasta revocación** (`persistent: true`), suspensión inmediata al editar/pausar/revocar, renovación compatible sin diálogo (`/authorization/renew`), reglas `ALLOW` de alto impacto solo con alcance concreto (destinos/recurso/comando; presupuesto USD en compras).
- **UI Autorizaciones**: perfiles priorizados (Personal primero, activo primero), tarjetas compactas, secciones colapsables, matriz responsive, editor de política avanzada por categoría con alcance y presupuesto.
- **Verificación**: 104+ tests de fuente, prueba de audio real local instalado (Piper→Whisper→REFLEX→ventana Win32, negación, cierre, barge-in), aceptación instalada aislada, Companion PASS, revisión de seguridad Defender (`docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`), APK Android `0.2.36-companion`/57 (debug cert `d1ae0589…61a8`).

## Revisión completa obligatoria que debes hacer (Codex)

1. **Funcional LIVE**: conversación full-duplex real con micrófono físico, AEC/double-talk, barge-in con voz humana, naturalidad/errores en español; continuidad, correcciones, negaciones, pausa, backchannels y tareas independientes.
2. **Ejecución natural**: Chat, Acts (12 Acts), voz, Notch y Companion abriendo/cerrando/enfocando/identificando/señalando/corrigiendo/deteniendo con efectos OS independientes y Auto Window + Live Context + Computer Use + Magic Pen coexistiendo.
3. **Autorización**: revisar P0–P6 × I0–I4, alcances, destinos, presupuesto, exclusión de credenciales, hard denies, fencing, prioridad humana, persistencia hasta revocación y ausencia de auto-concesión; confirmar que nunca se restaura micrófono/capturas tras reinicio.
4. **Inteligencia y memoria**: AttentionGuardian, AnticipationService, Nexus, ActionLearning, ProcedureLibrary, SessionMemory, TaskGraph, grounding por cursor, aprendizaje con validación/holdout; no confundir registros con autonomía.
5. **Spaces/Notch/Acts/Viewer**: arrastre nativo desde Explorer, creación de Spaces, Gallery, Smart Intake, Live Viewer, cursores virtuales reales, human takeover, 3 misiones concurrentes, recursos/entregables/aislamiento honesto.
6. **Ollama Center**: datos oficiales de balance/consumo/plan/renovación/modelos, presupuesto interno, reserva 30 %, sin compras ni doble conteo, snapshot compartido con Chat/Notch/Spaces/Companion y routing/fallback sin fuga.
7. **Seguridad**: revisar `docs/security/PRESENCE-0.35-SECURITY-REVIEW.md`; no desactivar Defender ni añadir exclusiones automáticas; evaluar firma Authenticode + timestamp y envío oficial a Microsoft; preservar evidencia.
8. **Matriz R01–R89**: reconciliar PASS con evidencia del nivel exigido (UNIT ≠ NATIVE_UI, FIXTURE ≠ PHYSICAL_HUMAN, HTTP ≠ efecto Windows). Completar los pendientes técnicos, mantener BLOCKED reales.

## Mejora visual obligatoria (G8)

- Auditar en el binario instalado todas las superficies: avatar/radial/tentáculos/Notch/Obsidian/cromo líquido, Chat, Ollama Center, Spaces/Gallery/Viewer, Magic Pen, Code Studio, Design Lab, Companion y widgets.
- Revisar tamaños, proporciones, tipografía, espaciado, contraste, materiales/blur, scroll, resize, DPI 100–200 %, multi-monitor, reduced-motion y accesibilidad.
- Mantener identidad AXX; sin dashboards genéricos; no refrescar hashes de `mobile/design-baseline.json` sin autorización y revisión documentada. Capturas antes/después de la misma superficie/estado/viewport.
- Verificar Design Studio con aplicación global, overrides por ventana/Act/Space/widget, preview/cancel/apply/undo/import/export y persistencia.

## Mejora de todas las funciones (pendientes sugeridos)

- **LIVE**: precisión ASR en español rioplatense/caribeño, TTS streaming real por frases, latencias p95 completas (detección→parcial→intención→acción), barge-in medido con hardware real.
- **P6**: ampliar editor UI para alcance/identidad por regla y perfiles por proyecto/espacio; pruebas de renovación y revocación bajo concurrencia.
- **Spaces**: Smart Intake nativo, previsualizaciones reales, entregables y delegación entre Acts; 3 misiones concurrentes con control humano.
- **Ollama**: estadísticas por tarea y sincronización Companion; verificar fallback sin transferencia no autorizada.
- **Magic Pen/Code Studio**: regresiones de grounding, 3D, BOM/GLB, edición y ejecución autorizada; integrarlos con voz/memoria/Acts.
- **Rendimiento**: medir árbol completo (CPU/RAM/GPU/WebView2/ASR/TTS), reposo y trabajo concurrente; sin LLM pesados locales.
- **Android**: mantener `0.2.36-companion`/57, misma firma; probar instalación/actualización sobre datos y Companion/widgets en dispositivo físico cuando Luigi lo conecte.

## Comandos útiles

```powershell
python -X utf8 -m unittest backend.tests.test_project_simplicity backend.tests.test_presence_authorization backend.tests.test_presence_chrome backend.tests.test_presence_profiles backend.tests.test_freefall_live backend.tests.test_procedure_integration -q
python scripts/validate_companion.py --output build/companion-validation.json
python -X utf8 scripts/presence_036_installed.py build/presence-0.36.0-installed
python -X utf8 scripts/presence_036_live_e2e.py build/presence-0.36.0-live
python -X utf8 scripts/presence_036_functional.py build/presence-0.36.0-functional
```

**Regla de honestidad**: no declarar PASS sin recibo real; mantener `BLOCKED` en física/Android/Native Live; no fabricar aceptación humana del perfil Personal (queda `SAVED` para que Luigi lo acepte).

- **Android f?sico 05:00 AM (18/12):** dispositivo `SM-A217M` (`R58NA1YYWRV`, Android 12/API 31) conectado por USB; se actualiz? `com.axx.mobile` de `0.2.34-companion`/55 a `0.2.36-companion`/57 con `adb install -r` (firma compatible `d1ae0589?61a8`, `firstInstallTime` intacto, sin borrar datos); la app abri? (`MainActivity`, PID 1539, captura `build/android-0.2.36/device/screen-after-launch.png`). Conexi?n Companion con la PC qued? `BLOCKED_EXTERNAL_NETWORK`: la app apunta a `100.88.67.31` (Tailscale) y la PC tiene Tailscale en `NoState` (interfaz APIPA `169.254.83.107`), backend solo en loopback; reconectar Tailscale o re-vincular por QR/LAN antes de probar Companion.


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
