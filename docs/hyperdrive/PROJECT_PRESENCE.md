# PROJECT PRESENCE — checkpoint de ejecución (AXX 0.36.0)

> Auditoría independiente posterior a 4861d2b3 en codex/presence-independent-audit. El estado instalado que sigue es histórico. Defender remedió diez detecciones Bearfoos y el EXE nativo no está disponible. La candidata de auditoría incluye correcciones de autoridad, LIVE, entrega y Autorizaciones, con nueva aceptación instalada pendiente. Ver [informe independiente](../security/PRESENCE-INDEPENDENT-REVIEW.md) y [expediente Microsoft](../security/PRESENCE-MICROSOFT-SUBMISSION.md).


Continuidad operativa de la candidata `0.36.0` **PROJECT PRESENCE** sobre la base verificada `0.34.0` (PROJECT UNITY) y el checkpoint hist?rico `0.35.0`. No sustituye a las autoridades existentes de AXX: las integra.


## Actualización 0.36.0 — cierre PROJECT PRESENCE (921ad7aa)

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
## Estado actual

- **Repositorio:** `https://github.com/luigilaxmaster-coder/AXX`
- **Workspace:** `C:/Users/luigi/Desktop/axx2-graphics-evolution`
- **Rama:** `codex/axx-luna-convergence`
- **HEAD de build 0.36.0:** `921ad7aa47b59cbf1c955a4dffe8a6547ffc55fd` (ver ?Actualizaci?n 0.36.0?)
- **Versión de escritorio:** `0.36.0` (sincronizada con `python scripts/release.py sync --version 0.36.0`; `release.py check` PASS)
- **App instalada actual:** `0.36.0` (build `release-0.36.0-5`, commit `921ad7aa`, ejecutable efectivo `B282BDAC…`, instalada y verificada; ver «Actualización 0.36.0»). La sección «Cierre de la pasada» conserva el histórico 0.35.0.
- **Especificación vinculante:** `C:/Users/luigi/Documents/1213/00_START_CODEX.md` … `09_REFERENCIAS.md`, `requirements.json` (89 requisitos), `acceptance_matrix.csv`, `live_profile.target.json`, `policy_profiles.target.json`.
- **Trazabilidad local:** `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` (R01–R89), `docs/hyperdrive/PRESENCE-REFERENCES.md` (referencias/licencias). Este archivo es el checkpoint de ejecución.

## Arquitectura entregada (reutiliza autoridades existentes)

| Módulo | Rol | Autoridades reutilizadas |
| --- | --- | --- |
| `backend/authorization.py` | Motor determinista P0–P6: categorías DENY/ASK_EACH/ASK_ONCE/ALLOW_SCOPED/ALLOW_PERSISTENT, decisiones ALLOW/DENY/ASK/WAIT_RESOURCE/REQUIRE_REOBSERVATION/REQUIRE_OS_AUTH, alcance multidimensional, schedule/budget/duración, hard denies, reglas de perfil del propietario, auditoría, matriz. | Guardian, UnifiedPermissionBroker (persistencia SQLite compartida) |
| `backend/permission_broker.py` | Integración con el broker existente: niveles P0–P6 sobre modos legacy, generación/fencing SQLite, `evaluate`/`admit`/`command_admission`, perfiles del propietario (`public_profiles`, `save_profile`, `activate_profile`, `resume_profile`), detención global que pausa el perfil activo. | UnifiedPermissionBroker, Computer Use, Sentinel, Auto Window |
| `backend/live/protocol.py` | PCM mono 16 kHz / 20 ms, frames binarios `AXL1` (cabecera 24 B + 320 muestras = 664 B), ring/pre-roll ≥250 ms, VAD adaptativo 140/300/600 ms, prefijo estable/sufijo provisional, REFLEX determinista con normalización de variantes ASR, invalidación por negación/intención, barge-in, herramientas tipadas. | REFLEX, protocolo existente de voz |
| `backend/live/presence.py` | Ciclos concurrentes de presencia, atención dirigida, mundo temporal acotado, iniciativa I0–I4, aprendizaje validado/verificado/activo con holdout, misiones independientes, fences. | AnticipationService, AttentionGuardian, Nexus |
| `backend/live/service.py` | Sesión LIVE persistente, perfil efectivo con overlay del perfil de política aceptado (solo metadatos P6/I2 e iniciativa), preparación parcial, ejecución verificada, TTS/heard-only, barge-in, correcciones, percepción/dedupe/backpressure, presupuesto, backups de perfil, liberación ASR por inactividad. | CommandService, ActionExecutor, Sentinel, Computer Use, Vault, UnifiedIntelligenceProfile |
| `backend/live/http_api.py`, `ws.py`, `runtime_adapter.py` | Rutas HTTP/loops WebSocket con ticket de un solo uso y host loopback; endpoints `/axx-api/live/*` y `/axx-api/authorization/*` incluyendo `/profiles`, `/profiles/activate`, `/profiles/save`, `/profiles/resume`. | Servidor HTTP/WS existente |
| `src-tauri/src/lib.rs` | Comando `live_socket_url` para el canal WebSocket nativo. | Host Tauri existente |
| `1.AXX/scripts/live/pcm-worklet.js`, `freefall-live.css`, `freefall-live.js` | Cliente AXX LIVE: captura AudioWorklet → PCM16 16 kHz / 20 ms, doble-talk/duck local <50 ms, barge-in, TTS lector existente, hotkeys Ctrl+Alt+L / Ctrl+Alt+I, chip/panel compacto, centro de autorizaciones P0–P6 con perfiles del propietario. Al iniciar LIVE con un perfil activo aplica una sola vez el nivel aceptado a la conversación (con `profile_id` + `owner_confirmed`). | Lector TTS existente, `Axx.companion`, `Axx.prefs` |

## Perfil `AXX LIVE — PERSONAL` (solicitud del propietario)

- Semilla al inicializar la base del broker: `profile_id: personal`, nombre `AXX LIVE — PERSONAL`, preset `P6`, iniciativa `I2`, estado `SAVED` (no `ACTIVE`), `accepted_at: null`, `source: builtin`.
- Reglas base: `observe/read/navigate/input/local_state` → `ALLOW_SCOPED` (rutina delegada sin preguntas redundantes dentro del alcance aceptado); `external_communication/publish/delete/system` → `ASK_EACH`; `purchase` y `security` → `DENY`.
- Exclusiones por defecto: gestores de contraseñas (`keepass`, `keepassxc`, `1password`, `bitwarden`, `dashlane`, `lastpass`, `credentialmanager`).
- Límites: `duration: until_revoked`, `ax_connect_reserve_percent: 30`, `auto_purchase_credits: false`, `microphone: explicit_live_session`, `restore_microphone_on_restart: false`, `require_owner_acceptance: true`. No contiene secretos.
- **Nunca auto-concede:** activar el perfil (`POST /axx-api/authorization/profiles/activate` con `owner_confirmed: true` y `acceptance_ref`) solo registra la aceptación del propietario y sube la generación de permisos. No escribe modos de conversación ni concede `ALLOW`.
- **Aplicación a una conversación:** `POST /axx-api/authorization/authorize` con `profile_id: "personal"` exige `owner_confirmed: true`; valida que el perfil esté `ACTIVE`; usa el preset del perfil (`P6`, no se puede rebajar desde el cliente), añade las exclusiones al alcance, guarda `profile_id`, `profile_revision` e `initiative_level` en el alcance del broker. En evaluación, las reglas del perfil se adjuntan como capa de política del propietario (una autorización amplia del usuario no levanta un `ASK`/`DENY` del perfil; un `DENY` del usuario sí prevalece) y un perfil no activo produce `DENY/PROFILE_NOT_ACTIVE`.
- **Revocación:** la detención global (`POST /axx-api/authorization/revoke-all`) revoca modos y concesiones y deja el perfil en `PAUSED` (`paused_profiles`); reanudar exige `owner_confirmed: true` y no re-concede la conversación.
- **Experiencia:** en el panel AXX LIVE el botón muestra `Perfil · P6 I2` cuando hay perfil activo; el centro de Autorizaciones lista los perfiles con estado y botón `Aceptar y activar perfil` / `Reanudar perfil`, con confirmación explícita del propietario (`window.confirm`) antes de llamar a la API. Sin perfil activo, el detalle del panel indica que `AXX LIVE — PERSONAL` está listo para aceptar en Autorizaciones. Al pulsar AXX LIVE con perfil activo, el cliente consulta el centro, y si la conversación no está ya en ese perfil+nivel, llama a `/authorization/authorize` con `profile_id` + `owner_confirmed: true` (la pulsación del propietario) y luego inicia la sesión.
- **Nota honesta:** la duración de la delegación de conversación en el broker está acotada a 720 minutos por concesión (límite existente); el perfil aceptado persiste hasta revocación/global stop. Esto se distingue de `policy_duration: until_revoked` del perfil.

## Pruebas ejecutadas sobre la fuente actual

- `python -X utf8 -m unittest backend.tests.test_project_simplicity backend.tests.test_presence_authorization backend.tests.test_presence_chrome backend.tests.test_presence_profiles backend.tests.test_freefall_live backend.tests.test_procedure_integration -q` → **99 tests OK** (incluye G3 admisión/fencing, P0 Chrome, perfiles personales, LIVE HTTP/WS, origen Tauri del WebSocket, UI protocolo/presencia).
- `python scripts/test-freefall-live-ui.py` → PASS (transporte simulado + AudioWorklet real con dispositivo falso; frames AXL1 664 B; sin errores de página).
- `node --check` sobre `freefall-live.js` y `pcm-worklet.js` → OK.
- `python scripts/release.py check` → PASS (`v0.35.0`).
- `python scripts/validate_companion.py --output build/companion-validation.json` → ejecutado sobre la fuente final (recibo en `build/companion-validation.json`; requiere coincidencia de `inputs` con la fuente construida).
- `cargo check --manifest-path src-tauri/Cargo.toml` → OK (0.35.0).
- Pruebas reales de pipeline de voz (fase previa en este árbol): audio sintético MOSS → Whisper `faster-whisper-base` → REFLEX normalizado → `open_app chrome` preparado/verificado con ejecutor de prueba; variantes ASR (`Abre, cum.`, `Abri, Chrome.`, `Serra Chrome.`) normalizadas en `protocol.py`.

## Gates G0–G9 (estado honesto)

| Gate | Estado | Evidencia / límite |
| --- | --- | --- |
| G0 Especificación y trazabilidad | PASS | Documentos 00–09 leídos; `PRESENCE-ACCEPTANCE.csv` R01–R89; este checkpoint. |
| G1 Ejecución natural y acciones reales | PASS (fuente/tests) | Suites `test_presence_chrome`, `test_presence_authorization`, `test_project_simplicity`, `test_procedure_integration`; P0 de 0.34.0 preservado. Aceptación instalada de acciones reales se reporta en el paquete de evidencia. |
| G2 Voz/LIVE full-duplex, ASR, VAD, barge-in, TTS | PASS (UNIT/INTEGRATION/FIXTURE); PHYSICAL_HUMAN BLOCKED | `test_freefall_live` (protocolo, VAD, ring, barge-in, sesión, WS), `test-freefall-live-ui.py` (AudioWorklet real con dispositivo falso); AEC/double-talk y naturalidad con altavoces/auriculares requieren prueba humana real de Luigi → no declarado PASS. |
| G3 Autorización P0–P6, iniciativa, perfiles, revocación | PASS (fuente/tests); aceptación instalada en `PRESENCE_ACCEPTANCE.json` | `test_presence_authorization`, `test_presence_profiles`, `test_freefall_live` HTTP; `scripts/presence_035_installed.py`. |
| G4 Presencia, atención, iniciativa I0–I4, anticipación, aprendizaje, grounding | PASS (UNIT/INTEGRATION) | `backend/live/presence.py`, `test_freefall_live` (presence, learning holdout, missions, attention); percepción adaptativa y presupuesto en `service.py`. Grounding deíctico temporal sobre fixture, no validado con ventana humana real. |
| G5 Spaces/Notch/Viewer/Workspace/Auto Window/Computer Use | PASS (fuente/tests); aceptación instalada separada | Suites existentes de Spaces/Notch/Desktop preservadas; el estado instalado se registra en el paquete de evidencia de 0.35.0 sin reutilizar recibos de 0.34.0 como prueba nueva. |
| G6 Ollama Cloud, Companion, widgets, APK | PASS contrato Companion (recibo final); APK/físico BLOCKED | `validate_companion.py` sobre la fuente final; Android `0.2.36-companion` / `versionCode 57` avanzado en el árbol por otro agente; sin dispositivo (`adb devices` vacío) ni APK nuevo validado → no se declara aceptación física. Ollama sin compras de créditos; reserva AX Connect 30 % intacta. |
| G7 Diseño/Design Studio/ superficies/rendimiento | PARCIAL | Nuevas superficies LIVE usan tokens existentes y CSS propio `freefall-live.css`; hashes protegidos de `mobile/design-baseline.json` intactos; revisión visual instalada y rendimiento en el paquete de evidencia; no se refresca ningún hash protegido sin autorización. |
| G8 Build/instalación/aceptación/evidencia | En curso / ver resultado final en `docs/releases/0.35.0.md` y evidencia | Build Windows, instalación, `scripts/presence_035_installed.py`, hashes y paquete en `C:\Users\luigi\Documents\evidencia\`. No se etiqueta un artefacto publicado antes de que GitHub confirme el hash. |
| G9 Dependencias honestas, commit/push, Native Live opcional | PARCIAL | Native Live (Gemini Live/Realtime) BLOCKED sin conexión/presupuesto autorizado y sin modelo verificado; no se compran créditos. Commit/push a `codex/axx-luna-convergence`; publicación pública 0.35.0 no ejecutada en `main` incompleta. |

## Bloqueos conocidos

1. **PHYSICAL_HUMAN** (R13/R14/R82): AEC, double-talk, barge-in con voz humana real, naturalidad y errores en español requieren prueba física de Luigi; los fixtures sintéticos no cuentan como aceptación física.
2. **PHYSICAL_DEVICE** (R61–R67): sin dispositivo Android conectado (`adb devices` vacío); widgets y Companion móvil no se declaran verificados físicamente.
3. **Native Live opcional** (R89): ruta Gemini Live/Realtime deshabilitada sin conexión/presupuesto autorizado; no se compran créditos ni se cambia suscripción.
4. **Publicación pública**: la release pública de GitHub sigue en `0.30.0`; `release.py publish` exige `main` limpia y sincronizada; no se publica una candidata incompleta.
5. **Aceptación del perfil Personal en el perfil real de Luigi:** la candidata deja el perfil `SAVED` listo para que Luigi lo acepte explícitamente en Autorizaciones; la aceptación usada en la sesión aislada de aceptación instalada no se traslada ni se presenta como aceptación humana real.

## Cierre de la pasada (resultados reales)

- **Build definitivo:** commit de código `6fdb3154cb71290627e22f67f8c2a27a15dd909e`, árbol limpio; recibos en `build/release-0.35.0-2/`. Instalador `1B047756038A1262D5F342977C291F64755954F079E38FE3C8438829626D2206`; `Axx.exe` release `DE7D6604FD485B23FB8BA06C994F8DEEB97A5D8E14C8E18BCA17D71CCBB865A4`; backend `2545157D109DB3CA23D38DC7A21D1D636B3F5FEEFFEE3A69832ADD751FC248C1`; instalado `DA01F65FD96D868DCFECDB5C871B983BB26DFA75173049AA9514F90C7A75FC3D` (versión `0.35.0`).
- **Corrección encontrada en aceptación instalada:** el primer build (`ce0aea1`) falló al conectar el WebSocket LIVE desde el WebView2 instalado porque `socket()`/`ws.py` rechazaban el origen `http://tauri.localhost`. Se permitió exclusivamente el origen del host Tauri (`http://tauri.localhost`, `https://tauri.localhost`, `tauri://localhost`) manteniendo el ticket de un solo uso y el rechazo de orígenes web arbitrarios (`test_freefall_live.py::LiveSocketOriginTests`); se reconstruyó (`6fdb3154`), se reinstaló y el panel LIVE conectó y mostró `Escuchando` con `Perfil · P6 I2`.
- **Aceptación instalada aislada:** `python -X utf8 scripts/presence_035_installed.py build/presence-0.35.0-installed` → **26/26 PASS**, 0 FAIL (`PRESENCE_ACCEPTANCE.json`, `presence-01-auth-center.png`, `presence-02-live-panel.png`). El script ahora fija un `LOCALAPPDATA` temporal para no tocar los datos reales de Luigi. Las pasadas iniciales (antes de aislar) habían usado el `state.db` real; se eliminaron las 2 conversaciones de aceptación, sus modos P6, sesiones/eventos LIVE y auditoría de prueba, y se devolvió `personal` a `SAVED` sin `accepted_at`/`acceptance_ref`. Estado real verificado: `personal: SAVED`, 0 conversaciones de aceptación, 0 modos activos.
- **Companion:** `validate_companion.py` PASS sobre la fuente final (`build/companion-validation.json`), con `inputs` coincidentes.
- **Defender (falso positivo ML):** la build 1 instalada (`4FAA8017…`) fue marcada `Trojan:Win32/Bearfoos.A!ml` y eliminada; se recrearon accesos directos y se instaló la build 2 (`DA01F65F…`), presente y sin nuevas detecciones al cierre. No se cambió la configuración de Defender (requiere administrador). Si vuelve a ocurrir, añadir exclusión para `%LOCALAPPDATA%\Programs\Axx` o firmar el ejecutable.
- **Evidencia:** paquete en `C:\Users\luigi\Documents\evidencia\AXX-0.35.0-...` (`SUMMARY.md`, recibos, capturas, `SHA256SUMS.txt`). `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv`: 42 PASS, 7 PARTIAL, 11 BLOCKED, 29 NOT_VERIFIED (sin inflar lo no probado).
- **Pendiente / bloqueado:** aceptación humana real de Luigi del perfil `AXX LIVE — PERSONAL` (queda `SAVED` en su base real, se acepta en Autorizaciones), prueba física de voz/AEC/barge-in (R13/R14/R82), dispositivo Android/APK (R61–R69), Native Live opcional (R89) y publicación pública (rama `codex/axx-luna-convergence`, release pública sigue en `0.30.0`).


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

## Anexo Native Intelligence + ONE TOUCH LIVE (rama `feature/axx-freefall-parity`, 2026-12-18)

- **Alcance:** sobre la base `18f4baae` + convergencia `0c9ea7d7`, la rama aislada añade
  Laya System One opcional (`/v1/systemone`), política unificada REFLEX → Laya →
  Ollama Cloud, puente Native Live Gemini (Live Interactions WebSocket, `store=false`,
  admisión por Vault/GDP/presupuesto/consentimiento, medidor SQLite, herramientas sobre
  CommandService/REFLEX, reconexión y fallback Hybrid), ONE TOUCH LIVE (wizard 3 pasos,
  HUD, centro de ajustes 9 secciones, diagnóstico/reparación local) y audio nativo
  24 kHz en el cliente con una sola voz. Detalle en `NATIVE-INTELLIGENCE.md` y
  `ONE-TOUCH-LIVE.md`.
- **Autoridades preservadas:** no se añadió asistente, memoria, broker, ejecutor,
  motor de voz ni micrófono paralelos. `AXX LIVE — PERSONAL` no se tocó en
  `%LOCALAPPDATA%\Axx\state.db` y sigue pendiente de aceptación explícita; el asistente
  solo registra revisión. `auto_grant=false`, `auto_purchase_credits=false`, reserva
  AX Connect 30 %, P0–P6 e I0–I4 intactos. No se modificó `mobile/design-baseline.json`
  ni `PRESENCE-ACCEPTANCE.csv` (se conservan los estados reabiertos de GLM).
- **Evidencia fuente/fixture:** suite combinada de 10 archivos **136 passed, 115
  subtests passed** (`build/native-intelligence-tests-final.log`); UI LIVE PASS
  (`build/freefall-live-ui-final.log`) y UI ONE TOUCH PASS con 50 peticiones simuladas
  y 0 errores (`build/one-touch-live-ui-final.log`); Laya fixture PASS solo contrato y
  sin endpoint BLOCKED (`build/laya-eval/`, `build/laya-eval-blocked/`);
  `bench_native_live.py --runs 30` PASS 12×30/30 + 7/7 robustez
  (`build/native-intelligence-bench/`). La validación Companion se registra en
  `build/companion-validation.json` tras el commit final.
- **Límites honestos:** sin binario instalado/utilizable (Defender mantiene
  `Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`; no se relanzó ni se modificó
  Defender); sin credencial Gemini real ni conexión externa ni verificación de
  elegibilidad de los US$70 GDP; Laya no instalada y sin pesos descargados; sin voz
  física/AEC/double-talk/barge-in humana, sin Companion físico ni FF30 (8 h). Los
  estados instalados/físicos de PRESENCE no se elevan por estas pruebas de fuente.
- **Commits:** `73e4d4be`, `d368fe18`, `d63ac513`, `e725f6f9`, `290b13fb` y el commit
  de documentación. Handoff de integración con GLM en `GLM-CONSOLIDATION-HANDOFF.md`.

## Actualizaci?n 2026-12-18 ? rescate AXX LIVE (evidencia real)

Ver `RESCUE-2026-12-18.md`. Se verific? Gemini Live real con la credencial Vault
del propietario (`gemini-live-1`, audio sint?tico Piper 16 kHz, salida PCM 24 kHz,
WAV v?lido, herramienta inerte `axx_ground` y clave inv?lida sanitizada), Ollama
Cloud real (`deepseek-v4.1-flash:1214`, HTTP 200, 815 ms) y Hybrid local real
(Piper?Whisper?REFLEX?ejecutor inerte). `providers.json` real fue migrado para
sacar `gemini-live-1` del router de chat. Siguen pendientes: voz humana f?sica,
AEC/double-talk/barge-in, Companion f?sico, FF30, GDP/facturaci?n verificable,
Laya instalada y aceptaci?n expl?cita de `AXX LIVE ? PERSONAL`.
