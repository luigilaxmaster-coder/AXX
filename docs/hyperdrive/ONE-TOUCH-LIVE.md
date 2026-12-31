# ONE TOUCH LIVE — activación guiada, HUD y centro de configuración

Fecha: 2026-12-18. Rama: `feature/axx-freefall-parity`. Este documento describe la
experiencia ONE TOUCH añadida sobre `Axx.freefallLive`, `LiveService`, el broker
P0–P6 existente y el Vault DPAPI; complementa `NATIVE-INTELLIGENCE.md` y
`FREEFALL-PARITY.md`. No crea otro asistente, memoria, permisos, ejecutor ni motor de
voz.

## 1. Principios implementados

- **No preguntar datos detectables:** el asistente lee proveedores, modelos, ASR,
  voces, Laya, Gemini, captura, monitores, permisos y hardware desde las autoridades
  existentes (`GET /axx-api/live/readiness`).
- **Preparar sin conceder:** el perfil recomendado `AXX LIVE — PERSONAL` se persiste
  como datos (`RECOMMENDED_SETUP`: `es-DO`, Ollama Cloud, auto-modelo, REFLEX,
  DeepSeek/MiMo, Laya opcional, voz MOSS/Piper, P6, I2) sin activar el broker ni
  escribir credenciales. El paso 3 solo registra la revisión del propietario
  (`acceptance_ref` + `exclusions_ack`); la aceptación efectiva sigue ocurriendo en
  Autorizaciones con confirmación explícita.
- **Sin permisos automáticos:** el backend mantiene `auto_grant=false`,
  `auto_purchase_credits=false`, reserva AX Connect del 30 %, `require_owner_acceptance`
  y `PERSONAL` pendiente de aceptación. El asistente nunca aprueba por el usuario.
- **Sin conexiones externas automáticas:** habilitar Native Live o guardar la API key
  de Gemini en Vault no inicia una sesión Native ni consume créditos; Native Live
  requiere admisión (Vault, plan/elegibilidad GDP verificados, presupuesto,
  consentimiento, límites y `duplex_experimental_ack` si aplica).
- **HUD limpio:** sin códigos técnicos, JSON ni logs; los motivos se muestran como
  frases breves en español.
- **Escucha real:** el estado «Escuchando» no aparece hasta que el AudioWorklet captura
  y entrega el primer frame PCM real (`markCapturing`); antes se muestra preparación.

## 2. Asistente inicial de 3 pasos

Implementado en `1.AXX/scripts/live/one-touch-live.js` y `backend/live/one_touch.py`;
persistido en el perfil LIVE del backend (`profile.setup`).

1. **Inteligencia:** muestra detección real; permite preparar Laya opcional y Native
   Live, y conectar la API key de Gemini mediante Vault (`POST /setup/gemini` →
   `provider='gemini'`, guardado DPAPI; devuelve `storage='vault_dpapi'`,
   `verified=false`). No verifica créditos GDP ni conecta con Gemini.
2. **Voz y percepción:** detecta dispositivos; prueba micrófono (con permiso explícito
   del navegador solo durante la prueba) y voz; guarda idioma, voz MOSS/Piper, respaldo,
   dispositivos, AEC y consentimiento de pantalla. Compartir pantalla queda por defecto
   desactivado; activarlo enciende `vision.enabled=true` y consentimiento de forma
   explícita y reversible.
3. **Autoridad:** muestra qué puede observar/ejecutar, límites y exclusiones (gestores
   de contraseñas excluidos). Permite elegir iniciativa I0–I4 y duración máxima de
   sesión; si el propietario marca revisión de PERSONAL, exige `acceptance_ref` y
   `exclusions_ack` y registra la revisión. **No activa el broker ni concede
   permisos.** El preset del perfil recomendado permanece P6; la iniciativa por defecto
   es I2.

`setup.completed` se marca al completar el paso 3 con revisión registrada; el estado
sobrevive reinicios (SQLite del backend). En arranques posteriores el asistente no se
repite salvo que el propietario lo abra desde Ajustes.

## 3. HUD minimalista

- Controles: activar/detener LIVE, estado de modo, micrófono, interrupción, compartir
  pantalla (cuando aplica), Ajustes y Configuración inicial. Conserva atajos existentes
  (`Ctrl+Alt+L`, `Ctrl+Alt+I`) y el botón de stop visible.
- Estados publicados en `data-axx-live-*` (`state`, `engine`, `native`, `pointing`) y
  eventos `axx-live-state` / `axx-live-event` / `axx-live-presence` para que el avatar,
  Magic Pen y el cursor virtual reaccionen a eventos reales.
- En Native Live, el audio PCM16 24 kHz se reproduce con Web Audio en el mismo cliente;
  una sola voz (no se inicia TTS local para la respuesta nativa). El texto/caption
  sigue visible si el audio no puede reproducirse. La presencia visual usa
  `action_verified.receipt.pointing` para señalar objetivos verificados; no inventa
  coordenadas.
- Los filtros visuales orgánicos de `freefall-live.css` respetan
  `prefers-reduced-motion` y no usan bucles infinitos.

## 4. Modos de inteligencia

| Experiencia | Comportamiento |
| --- | --- |
| `automatic` (por defecto) | Usa Hybrid; solo intenta Native si `auto_native_opt_in=true`, `native_live.enabled=true` y la admisión lo permite. |
| `hybrid` | Ollama Cloud + ASR local + MOSS/Piper + REFLEX + percepción adaptativa. |
| `native` | Gemini Live (`gemini-live-1`) como interfaz audiovisual; REFLEX/herramientas y política unificada siguen siendo la autoridad; fallback a Hybrid en la misma sesión. |
| `duplex_experimental` | `gemini-live-duplex-1` solo con `experimental_ack=true`; no es modo siempre activo; fallback disponible. |

Cambiar el modo desde el HUD o Ajustes con una sesión activa aplica el cambio a esa
misma sesión (`live_session_id`), conservando historial, misión, autoridad y efectos
verificados. El backend detiene/reinicia solo el puente Native cuando hace falta
(cambio de modelo o vuelta a Hybrid). `engine.mode_changed` informa si Native quedó
activo, detenido o bloqueado por admisión.

## 5. Centro de configuración (9 secciones)

`Axx.freefallLive` abre el centro desde el HUD o Ajustes; las secciones son:

1. **General:** perfil y estado, modo de experiencia, idioma, inicio de voz y acceso a
   la configuración inicial.
2. **Inteligencia:** modo (Automático/Hybrid/Native), opt-in de Native en Automático,
   modelo Live/Duplex, nivel de razonamiento, ack experimental, Laya opcional
   (endpoint/tiempo/umbral), rutas R1/R2/R3 y estado de Vault/admisión.
3. **Voz:** voz Hybrid y respaldo, velocidad, volumen, modo silencioso, dispositivos y
   prueba de voz; muestra estado de ASR/MOSS/Piper sin descargar modelos.
4. **Visión:** Auto Window, Live Context, percepción adaptativa, FPS, visión Native,
   consentimiento, pantalla/cámara, monitores y `store=false`.
5. **Acciones:** permisos de funciones (siguen sujetos al broker P0–P6), REFLEX fijo.
6. **Autonomía:** estado de PERSONAL y perfil activo, iniciativa I0–I4 y apertura de
   Autorizaciones (aceptar/pausar/revocar solo con confirmación expresa).
7. **Economía:** plan de facturación, elegibilidad GDP y referencias de verificación,
   autorización de uso pagado, free tier, duración y topes de gasto, inactividad,
   reserva del 30 % y compra automática desactivada; consumo diario estimado local.
8. **Rendimiento:** CPU/RAM/GPU/perfil hardware, límites de Laya y reintentos de
   Native; nota de liberación de workers ASR.
9. **Diagnóstico:** `GET /readiness`, botón «Comprobar y reparar LIVE»
   (`POST /diagnostics/repair`) y resultado de la última comprobación.

`POST /axx-api/live/profile` valida el perfil completo con
`_validate_profile`: `auto_grant=false`, `auto_purchase_credits=false`, reserva 30 %,
PCM 16 kHz/20 ms, VAD en rangos, `store=false`, sin secretos en el perfil, etc. Si el
parche cambia `setup.initiative`, el backend refleja el valor en
`presence.initiative_level`; el preset recomendado P6 no se rebaja desde el cliente.

## 6. Diagnóstico y reparación reversible

`LiveService.repair_live` solo ejecuta acciones locales y reversibles:

- valida el perfil y, si está corrupto, intenta restaurar el respaldo compatible;
- precalienta el worker ASR propio si el motor lo permite;
- si la sesión está en Hybrid con un puente Native incompatible, lo cierra y continúa
  en Hybrid; si está en un modo Native activo con audio y sin puente, intenta
  reconectar en la misma sesión pasando por la admisión existente (sin credenciales,
  consentimiento y presupuesto verificados no conecta);
- libera el worker ASR inactivo cuando no hay audio;

Devuelve `security_preserved` con `auto_grant=false`, `auto_purchase_credits=false`,
`defender_modified=false`, `external_credentials_changed=false`, y enumera las
acciones requeridas por el propietario (p. ej. aceptar PERSONAL, conectar proveedor).

## 7. Pruebas y evidencia

| Prueba | Resultado | Clasificación | Evidencia |
| --- | ---: | --- | --- |
| `backend/tests/test_one_touch_live.py` | 13 tests: setup de 3 pasos, sin secretos, sin activar broker, consentimiento explícito, modos, cambio de modo en sesión, `connect_gemini_vault`, repair, iniciativa I0–I4 | UNIT/INTEGRATION | incluido en `build/native-intelligence-tests-final.log` (136 passed, 115 subtests) |
| `scripts/test-one-touch-live-ui.py` | PASS; 50 peticiones simuladas, `page_errors=[]`; HUD, los 3 pasos, Vault Gemini, 9 secciones, guardado, cambio de modo, audio nativo, presencia y repair | FIXTURE/SOURCE | `build/one-touch-live-ui-final.log` |
| `scripts/test-freefall-live-ui.py` | PASS; `main_requests=20`, `real_worklet_frames=2`, sin errores; incluye gating de «Escuchando» tras frame real | FIXTURE/SOURCE | `build/freefall-live-ui-final.log` |
| `node --check` en `freefall-live.js` y `one-touch-live.js` | OK | SOURCE | — |
| `git diff --check` | OK | SOURCE | — |

No se declaró PASS instalado, nativo ni físico: el binario instalado no está presente
tras la detección histórica de Defender y no se relanzó; no se tocó
`mobile/design-baseline.json`.

## 8. Límites actuales

- **Instalado/nativo:** sin build/instalación nueva por el incidente
  `Trojan:Win32/Bearfoos.A!ml` (ThreatID `2147731250`) sin veredicto de Microsoft;
  Defender permanece activo sin exclusiones. La UI se probó en Chromium fuente con
  transporte/WS simulado, no dentro de WebView2/Tauri instalado.
- **Voz física:** AEC, double-talk, barge-in con voz humana y naturalidad dominicana
  requieren prueba física de Luigi; no se ejecutó FF30 (8 h).
- **Gemini/Native real:** sin credencial/consentimiento real en esta pasada; no se
  verificó elegibilidad GDP ni se consumieron créditos; no se midió latencia de red ni
  TTFT real.
- **Laya:** no instalada ni descargada; el endpoint `/v1/systemone` no está corriendo;
  el fixture valida contrato, no precisión.
- **Perfil real:** `AXX LIVE — PERSONAL` en `%LOCALAPPDATA%\Axx\state.db` no se tocó;
  permanece `SAVED` pendiente de aceptación explícita.
- **Companion/Android/Tailscale:** pendientes de dispositivo físico; la validación
  Companion de esta fuente se registra aparte en `build/companion-validation.json`.

## 9. Reproducción

```powershell
# En C:\Users\luigi\Desktop\axx2-freefall-parity
node --check 1.AXX/scripts/live/freefall-live.js
node --check 1.AXX/scripts/live/one-touch-live.js
python -X utf8 scripts/test-freefall-live-ui.py
python -X utf8 scripts/test-one-touch-live-ui.py
python -X utf8 -m pytest -q backend/tests/test_one_touch_live.py backend/tests/test_native_live_integration.py
python -X utf8 scripts/validate_companion.py --output build/companion-validation.json
```

## 10. Handoff

Commits de código de la iteración: `73e4d4be` (Laya+unified), `d368fe18`
(Native Live), `d63ac513` (integración LIVE+ONE TOUCH backend), `e725f6f9`
(UI ONE TOUCH/audio nativo), `290b13fb` (eval/bench). El commit de documentación
actualiza este archivo, `NATIVE-INTELLIGENCE.md`, `FREEFALL-PARITY.md`,
`PROJECT_PRESENCE.md`, `PROJECT_INFINITY.md` y `GLM-CONSOLIDATION-HANDOFF.md`.

Al integrar con GLM: no sobrescribir sus archivos de `presence-independent-audit`
(lista en `GLM-CONSOLIDATION-HANDOFF.md`), conservar estados reabiertos de
`PRESENCE-ACCEPTANCE.csv`, regenerar `validate_companion.py` y no instalar/publicar
hasta resolver Defender/firma/Authenticode y la aceptación del propietario.

## Actualizaci?n 2026-12-18 ? rescate ONE TOUCH

Ver `RESCUE-2026-12-18.md`. Cambios: casilla `wiz-native-usage` para autorizar
uso Native con topes locales; `connect_gemini_vault` verifica el cat?logo real
antes de guardar (una clave inv?lida no sobrescribe la existente) y puede
verificar una credencial ya guardada en Vault sin volver a pegarla; el paso 3
marca onboarding completado mediante `setup_completed()` sin activar `AXX LIVE
? PERSONAL`; la sincronizaci?n de consentimiento desde `native_live.privacy`
evita sobrescrituras; LIVE no exige chat previo y muestra errores nativos
detallados en espa?ol. La entrada `gemini` real de `providers.json` qued?
migrada a `native_only` (backup `.pre-native-normalize.bak`). El propietario
conserva la decisi?n de consentir y autorizar; no se fabric? consentimiento.
