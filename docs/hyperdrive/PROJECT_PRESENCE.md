# PROJECT PRESENCE — checkpoint de ejecución (AXX 0.35.0)

Continuidad operativa de la candidata `0.35.0` **PROJECT PRESENCE** sobre la base verificada `0.34.0` (PROJECT UNITY). No sustituye a las autoridades existentes de AXX: las integra.

## Estado actual

- **Repositorio:** `https://github.com/luigilaxmaster-coder/AXX`
- **Workspace:** `C:/Users/luigi/Desktop/axx2-graphics-evolution`
- **Rama:** `codex/axx-luna-convergence`
- **HEAD base:** `80caf40d43808b90feb9ed32a256a33e8ea7d89d` (0.34.0 documentada y empujada)
- **Versión de escritorio:** `0.35.0` (sincronizada con `python scripts/release.py sync --version 0.35.0`; `release.py check` PASS)
- **App instalada actual:** `0.34.0` hasta ejecutar build + `install-verified-windows.ps1` de esta candidata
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

- `python -X utf8 -m unittest backend.tests.test_project_simplicity backend.tests.test_presence_authorization backend.tests.test_presence_chrome backend.tests.test_presence_profiles backend.tests.test_freefall_live backend.tests.test_procedure_integration -q` → **98 tests OK** (incluye G3 admisión/fencing, P0 Chrome, perfiles personales, LIVE HTTP/WS, UI protocolo/presencia).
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

## Siguientes pasos

1. Verificar recibo de `validate_companion.py` sobre la fuente final.
2. Build Windows con `scripts/build-windows.ps1 -EvidenceDirectory build/release-0.35.0`, instalar con `scripts/install-verified-windows.ps1`, verificar hash y versión `0.35.0`.
3. Ejecutar `scripts/presence_035_installed.py` sobre el binario instalado y emitir el paquete `AXX-0.35.0-...` con capturas, recibos, hashes y `SHA256SUMS.txt`.
4. Actualizar `docs/releases/0.35.0.md`, `PRESENCE-ACCEPTANCE.csv`, README (vía `release.py sync`) y este checkpoint con los resultados reales.
5. Commit con identidad humana configurada y push a `codex/axx-luna-convergence`; informar lo bloqueado sin declararlo PASS.
