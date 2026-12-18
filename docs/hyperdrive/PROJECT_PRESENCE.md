# PROJECT PRESENCE — checkpoint de ejecución (AXX 0.36.0)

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
