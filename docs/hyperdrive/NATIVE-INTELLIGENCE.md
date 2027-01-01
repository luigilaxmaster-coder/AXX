# AXX Native Intelligence — Laya System One + Native Live (Gemini) + ONE TOUCH

Fecha: 2026-12-18. Rama: `feature/axx-freefall-parity` (worktree aislado
`C:\Users\luigi\Desktop\axx2-freefall-parity`; no toca el worktree activo de GLM
`presence-independent-audit/axx2` ni sus archivos de compilación). Este documento
complementa `FREEFALL-PARITY.md` y `ONE-TOUCH-LIVE.md`; no sustituye la matriz
`PRESENCE-ACCEPTANCE.csv` ni eleva estados de evidencia sin prueba del nivel exigido.

## 1. Estado honesto de la iteración

- **Implementado y probado en fuente/fixture:** adaptador opcional Laya
  `/v1/systemone`, política unificada REFLEX → Laya → Ollama Cloud (DeepSeek/MiMo/visión),
  puente Native Live Gemini con admisión/presupuesto/medidor/reconexión, integración
  en `LiveService`, ONE TOUCH LIVE (asistente de 3 pasos, HUD, centro de ajustes,
  diagnóstico/reparación) y reproducción de audio PCM 24 kHz en el cliente LIVE.
- **Evidencia de ejecución real NO obtenida en esta pasada:** no se descargaron pesos
  Laya ni se inició `laya-serve`; no hay credencial Gemini real en Vault inspeccionada
  ni conexión externa a Gemini; no se verificó elegibilidad de los créditos del Google
  Developer Program; no se ejecutó build/instalación nativa nueva; no hay voz física ni
  Companion físico. Todo eso permanece `BLOCKED`/`UNKNOWN` según corresponda.
- **Defender sigue activo**, sin exclusiones. No se relanzó ningún binario bloqueado
  (`Trojan:Win32/Bearfoos.A!ml`, ThreatID `2147731250`). El binario instalado
  `%LOCALAPPDATA%\Programs\Axx\Axx.exe` no está presente tras las detecciones
  históricas; no se restauró ni desactivó protección alguna.

## 2. Referencias fijadas y licencias

| Componente | Referencia | Licencia / uso |
| --- | --- | --- |
| Laya System One | `convaiinnovations/laya-multilingual` (322M), commit `d271d5625fc09acfb6e28398584275fdbec9134f`, contrato `laya-serve` `POST /v1/systemone` con `{state, questions}` | Apache-2.0. No se descargaron pesos ni se instaló el paquete `laya`. AXX solo define el cliente HTTP opcional; el servidor Laya no se empaqueta. |
| Gemini Native Live | `gemini-live-1` (GA) y `gemini-live-duplex-1` (v1beta, experimental) | Documentación oficial de Google AI (diciembre 2026): Live Interactions API sobre WebSocket/WebRTC y BidiGenerateContent; `store=false`; credenciales solo por Vault/DPAPI. |
| Freefall | `walidboulanouar/freefall` v0.3.0, commit `67d375713405aab12cea4bc5eadab121d822af71` | MIT; aviso conservado en `FREEFALL-PARITY.md`. Solo se reutilizaron patrones de ingeniería sobre autoridades AXX. |

### Notas oficiales de Gemini usadas para el catálogo local

- `gemini-live-1`: GA; audio PCM16 16 kHz de entrada y PCM16 24 kHz de salida; video
  JPEG 1 FPS; `thinking_level` mínimo/low/medium/high; admite texto, `interrupted` y VAD
  manual; `store=false`; precios de lista usados en estimaciones: audio entrada
  USD 0.005/min, video USD 0.015/min, audio salida USD 0.018/min, texto entrada
  USD 0.75/1M y salida USD 4.50/1M.
- `gemini-live-duplex-1`: v1beta, solo Live Interactions; full-duplex; sin
  `output.interrupted`, sin entrada de texto ni VAD manual; `thinking_level`
  low/medium/high (no `minimal`); keepalive de silencio 100–500 ms; idle 60 s;
  optimizado para inglés; audio USD 0.09/min, audio+video USD 0.105/min, razonamiento
  USD 1.50/1M entrada y USD 7.50/1M salida. Requiere `experimental_ack=true` y no se
  usa como modo siempre activo.
- Precios y disponibilidad son datos de lista para estimación local, no una factura ni
  una garantía de saldo. El catálogo está en `backend/live/native_live.py`
  (`GEMINI_MODELS`).

### Créditos Google Developer Program (US$70)

La elegibilidad de créditos promocionales/Cloud para Gemini API **no es verificable
desde una API key** ni se asume. El propietario debe confirmarla en AI Studio/Cloud
Billing y registrar su referencia. En el perfil, `billing_plan=unverified` o
`gdp_credit_eligibility=unverified` bloquean Native Live; `connect_gemini_vault` solo
guarda la credencial cifrada con DPAPI en el Vault existente, no verifica créditos ni
realiza llamadas facturables. `auto_purchase_credits=false` y la reserva AX Connect
del 30 % permanecen intactos.

## 3. Arquitectura (sin motores duplicados)

| Módulo | Responsabilidad | Autoridades reutilizadas |
| --- | --- | --- |
| `backend/inference/systemone.py` | Cliente HTTP opcional `LayaSystemOne` para los 7 `kind` (attention, intent, backchannel, correction, quick_decision, semantic_endpoint, stale_context), esquemas cortos en español, validación de endpoint HTTPS/local, circuit breaker, rate/session limits, parse defensivo y fail-open. | `Vault` para credencial opcional; nunca concede permisos ni ejecuta. |
| `backend/live/credentials.py` | Resolución/estado de secretos desde Vault sin exponer valores. | Vault/DPAPI existente. |
| `backend/live/unified.py` | `UnifiedIntelligencePolicy`: REFLEX R0 con prioridad; Laya solo como asesor (`advisory_only=True`, `reflex_priority=True`); después Ollama Cloud R1 DeepSeek / R2 MiMo / R3 visión con una sola llamada de modelo; `make_adapter_reasoner` para `axx_reason`. | `InferenceAdapter`/router y Ollama Cloud existentes. |
| `backend/live/native_live.py` | Puente Native Live: admisión, medidor SQLite, construcción del payload, transporte WebSocket oficial inyectable, audio/video/texto, keepalive duplex, eventos, dedupe por `call_id`, reconexión acotada con el mismo `interaction.id`, presupuesto y snapshot; transporte `GeminiLiveWebSocketTransport` con clave solo en cabecera. | Sesión LIVE, presupuesto y `CommandService`/`ActionExecutor` existentes. |
| `backend/live/service.py` | Autoridad LIVE: hooks Native en captura/audio/TTS/herramientas/reconexión/keepalive/visión, `engine_status`, `start/stop_native_session`, `sweep_native_live`, `systemone_*`, `live_readiness`, `setup_status`, `save_setup_step`, `set_engine_mode`, `update_profile`, `repair_live`. | Una sola sesión LIVE, un solo AudioWorklet, una sola voz y el mismo broker P0–P6. |
| `backend/live/one_touch.py` | `RECOMMENDED_SETUP`, pasos 1–3, perfiles de modo, detección de hardware, `effective_engine_mode`, `connect_gemini_vault` y validaciones sin secretos. | Perfil LIVE, read-only readiness y Vault. |
| `backend/live/http_api.py` | Endpoints `/axx-api/live/*` nuevos descritos abajo. | API HTTP loopback existente. |
| `backend/server.py` | Inyecta `reasoner=make_adapter_reasoner(adapter)` y `speech_getter=lambda: speech` en `LiveService`. | Wiring existente. |
| `1.AXX/scripts/live/freefall-live.js` | Reproduce audio nativo PCM16 24 kHz, mantiene una sola voz (en nativo `_speak` emite caption sin TTS local), difiere «Escuchando» hasta el primer frame real del AudioWorklet, estados `native.*`, presencia y cursor virtual/Magic Pen desde `action_verified.receipt.pointing`. | Cliente LIVE, AudioWorklet, avatar y `VirtualCursorOverlay` existentes. |

### Flujo de una sesión

1. El cliente abre la sesión LIVE habitual (`create_session` + ticket + socket WS).
2. En modo efectivo `native`/`duplex_experimental`, `LiveService.start_native_session`
   evalúa admisión; si se permite, crea el puente y conecta el transporte.
3. El audio PCM16 16 kHz del mismo AudioWorklet se reenvía a Native; no hay segundo
   micrófono ni segundo ASR. La salida PCM16 24 kHz se reproduce en el cliente y no se
   inicia TTS local.
4. Las herramientas nativas se despachan por las autoridades existentes:
   - `axx_control` → REFLEX / `CommandService` / `ActionExecutor` con la misma
     autorización P0–P6 y verificación de postcondiciones.
   - `axx_reason` → política unificada + reasoner Ollama Cloud.
   - `axx_ground` → grounding AX existente (con asesoría Laya opcional).
   - Llamadas duplicadas por `call_id` se deduplican antes de ejecutar.
5. Un fallo de Native, presupuesto agotado o permiso denegado hace fallback a Hybrid en
   la misma sesión sin conceder permisos ni comprar créditos. La reconexión reintenta
   con el mismo `interaction.id` y reintentos acotados.

### Herramientas y eventos relevantes

- Herramientas nativas: `axx_control`, `axx_reason`, `axx_ground`; declaraciones en
  `native_live._tool_declarations()`.
- Eventos hacia el cliente: `native.admitted`, `native.starting`, `native.created`,
  `native.connected`, `native.blocked`, `native.fallback`, `native.reconnect`,
  `native.error`, `native.protocol_error`, `native.audio_start`,
  `native.audio.append`, `native.audio_stop`, `native.output_interrupted`,
  `native.output_state`, `native.transcript_delta`, `native.transcript_final`,
  `native.tool_call`, `native.tool_result`, `native.interrupted`,
  `native.budget_exceeded`, `native.user_transcript`, `engine.mode_changed`.
- El HUD no muestra códigos técnicos, JSON ni logs; los motivos se traducen a textos
  breves en español.

### Modos

- `engine.experience_mode`: `automatic` (por defecto), `hybrid`, `native`.
- `engine.mode` técnico: `hybrid`, `native`, `duplex_experimental`.
- En Automático se usa Hybrid salvo `engine.auto_native_opt_in=true` **y**
  `native_live.enabled=true` **y** la admisión lo permita.
- Cambiar de modo en una sesión activa (`set_engine_mode` o `update_profile` con
  `live_session_id`) conserva historial, misión, autoridad y efectos verificados; si
  hace falta, detiene/reinicia solo el puente Native.
- Laya nunca ejecuta ni concede; REFLEX siempre tiene prioridad. Si `/v1/systemone`
  falla o no está configurado, el flujo continúa por REFLEX/Ollama Cloud.

### Contratos HTTP nuevos (`/axx-api/live`)

| Método y ruta | Uso |
| --- | --- |
| `GET /engine` | Estado técnico, experiencia, catálogo Native, admisión y perfil público sin secretos. |
| `GET /systemone` | Estado del asesor Laya (sin mostrar credenciales). |
| `GET /readiness` | Diagnóstico real no mutante: proveedores, ASR, voz, captura, monitores, permisos, presupuesto y hardware. |
| `GET /setup` | Estado del asistente de 3 pasos, perfil recomendado y estado de PERSONAL. |
| `POST /native/start`, `POST /native/stop` | Inicio/parada explícitos de Native en una sesión LIVE; pasan por admisión. |
| `POST /systemone/decide` | Consulta acotada al asesor Laya para un `kind` permitido. |
| `POST /setup/step` | Guarda un paso 1–3 validado; nunca concede permisos ni escribe Vault. |
| `POST /setup/gemini` | Guarda la API key de Gemini cifrada en Vault DPAPI; no verifica créditos ni conecta. |
| `POST /engine/mode` | Cambia Automático/Hybrid/Native/Duplex experimental; Duplex exige `experimental_ack=true`. |
| `POST /diagnostics/repair` | Comprobaciones y reparaciones reversibles locales; no concede permisos, no compra créditos, no toca Defender. |
| `POST /profile` | Acepta `live_session_id` opcional para aplicar el parche a la sesión actual conservando historial. |

## 4. Evaluación Laya (`scripts/eval_laya_dominican.py`)

- **Modo real:** `python scripts/eval_laya_dominican.py --endpoint-url http://127.0.0.1:8000/v1/systemone`
  contra un `laya-serve` ya iniciado por el propietario. El script no descarga pesos ni
  instala paquetes.
- **Modo fixture:** `python scripts/eval_laya_dominican.py --fixture` levanta un stub
  HTTP local determinista para validar contrato `/v1/systemone`, transporte, límites,
  métricas, latencia medida y fail-open.
- **Sin endpoint ni fixture:** devuelve `BLOCKED` (`NO_LAY_SERVER_OR_FIXTURE`, exit 2)
  y no inventa precisión.
- Corpus: 24 casos en español dominicano repartidos en 6 `kind` (attention 6,
  backchannel 4, correction 4, quick_decision 4, semantic_endpoint 3, stale_context 3).

Resultados de esta pasada:

| Ejecución | Resultado | Evidencia |
| --- | --- | --- |
| `--fixture` | `PASS` **solo contrato**: 24/24 contra el stub, review rate 0.625, 0 fallos, latencia local media 182.9 ms, 48 queries; **no mide precisión de Laya** | `build/laya-eval/LAYA_EVAL.json`, `build/laya-eval/SUMMARY.md`, `build/laya-eval-run.log` |
| Sin endpoint | `BLOCKED` (`NO_LAY_SERVER_OR_FIXTURE`) | `build/laya-eval-blocked/LAYA_EVAL.json`, `build/laya-eval-blocked.log` |

Límites documentados de Laya (no ocultar): modelo pequeño no calibrado para zero-shot
en todas las tareas; se recomienda usar menos de 20 opciones por pregunta; es más
débil en decisiones tipadas zero-shot; por eso AXX lo usa solo como asesor acotado y
fail-open, nunca como autoridad de ejecución.

## 5. Benchmark Hybrid vs Native (`scripts/bench_native_live.py`)

Clasificación: **SOURCE/FIXTURE**. Usa el mismo corpus dominicano de 12 escenarios en
ambos caminos; el transporte Native, credenciales y reasoner son dobles locales sin
red, sin micrófono físico, sin modelo Gemini real y sin facturación.

- `python scripts/bench_native_live.py --runs 30` → **PASS**: 12/12 escenarios × 30
  repeticiones en Hybrid y Native fixture; 7/7 comprobaciones de robustez
  (`gdp_credits_unverified_blocked`, `vault_credential_missing_blocked`,
  `duplex_requires_explicit_ack`, `duplicate_tool_call_deduplicated`,
  `reconnect_same_interaction_id`, `permission_denial_is_error_result`,
  `cancellation_sends_interaction_cancel`).
- El coste sintético de 5 s de audio+video con `gemini-live-1` se estima en
  **USD 0.003917** según precios de lista; es una estimación, no una factura.
- Evidencia: `build/native-intelligence-bench/BENCH_NATIVE_LIVE.json`,
  `build/native-intelligence-bench/SUMMARY.md`,
  `build/native-intelligence-bench-run.log`.
- La latencia Hybrid mide `handle_text`/ejecutor falso local; la latencia Native mide
  el puente local con transporte falso. **No** sustituyen latencia acústica, TTFT de
  Gemini, red real ni UI instalada; no se declara superioridad frente a Freefall.

## 6. Pruebas y resultados

Todas las pruebas usan SQLite temporal, datos sintéticos y proveedores/transportes
inertes. Evidencia local en `build/` (no versionada):

| Prueba | Resultado | Clasificación | Ruta |
| --- | ---: | --- | --- |
| Suite combinada Native/Laya/ONE TOUCH/LIVE/paridad (10 archivos) | **136 passed, 115 subtests passed** en 11.18 s | UNIT/INTEGRATION/FIXTURE | `build/native-intelligence-tests-final.log` |
| `test_systemone_adapter.py` (incluida arriba) | 11 tests, 31 subtests previos | UNIT/FIXTURE | — |
| `test_unified_intelligence.py` | 13 tests | UNIT | — |
| `test_native_live_protocol.py` | 20 tests, 20 subtests | UNIT/FIXTURE | — |
| `test_native_live_integration.py` | 13 tests | INTEGRATION/FIXTURE | — |
| `test_one_touch_live.py` | 13 tests (incluye iniciativa I0–I4 y espejo a presencia) | UNIT/INTEGRATION | — |
| UI fuente `scripts/test-freefall-live-ui.py` | PASS; `main_requests=20`, `real_worklet_frames=2`, sin errores de página | FIXTURE/SOURCE | `build/freefall-live-ui-final.log` |
| UI fuente `scripts/test-one-touch-live-ui.py` | PASS; 50 peticiones simuladas, sin errores de página; HUD, wizard, 9 secciones, audio nativo, presencia y repair | FIXTURE/SOURCE | `build/one-touch-live-ui-final.log` |
| `eval_laya_dominican.py --fixture` | PASS contrato (no precisión Laya) | FIXTURE | `build/laya-eval/` |
| `eval_laya_dominican.py` sin endpoint | BLOCKED esperado | BLOCKED | `build/laya-eval-blocked/` |
| `bench_native_live.py --runs 30` | PASS 12×30/30 + 7/7 robustez | SOURCE/FIXTURE | `build/native-intelligence-bench/` |

No se tocaron `mobile/design-baseline.json`, los archivos protegidos de Companion ni
`PRESENCE-ACCEPTANCE.csv` (los estados reabiertos de GLM se conservan).

## 7. Límites y bloqueos que NO se elevan

1. **Laya real:** no instalada, sin pesos descargados, endpoint local no disponible;
   la evaluación real de precisión/latencia en español dominicano queda pendiente de
   autorización e instalación del propietario. El resultado 24/24 del fixture es solo
   del stub de contrato.
2. **Gemini real:** sin credencial real en Vault inspeccionada ni conexión externa; no
   se verificó la elegibilidad de los US$70 GDP ni el saldo; no se consumieron créditos.
   Native Live real, TTFT, calidad de audio/video y reconexión de red no están medidos.
3. **Instalado/nativo:** sin build/instalación de esta candidata; Defender mantiene la
   detección histórica sobre binarios sin firmar; el binario instalado no está
   disponible. La UI se verificó en Chromium fuente con transporte simulado.
4. **Físico:** micrófono/altavoz reales, AEC, double-talk, barge-in con voz humana,
   naturalidad, monitores físicos, Companion Android/Tailscale y FF30 (8 h) siguen
   pendientes.
5. **Perfil real `AXX LIVE — PERSONAL`:** no se tocó; permanece `SAVED`/pendiente de
   aceptación explícita en Autorizaciones. El asistente solo registra revisión.

## 8. Reproducción

```powershell
# En C:\Users\luigi\Desktop\axx2-freefall-parity
python -X utf8 -m pytest -q backend/tests/test_systemone_adapter.py backend/tests/test_unified_intelligence.py backend/tests/test_native_live_protocol.py backend/tests/test_native_live_integration.py backend/tests/test_one_touch_live.py backend/tests/test_freefall_live.py backend/tests/test_live_parity_audio.py backend/tests/test_live_parity_grounding.py backend/tests/test_live_parity_stream.py backend/tests/test_live_parity_language.py
python -X utf8 scripts/test-freefall-live-ui.py
python -X utf8 scripts/test-one-touch-live-ui.py
python -X utf8 scripts/eval_laya_dominican.py --fixture
python -X utf8 scripts/eval_laya_dominican.py   # BLOCKED si no hay laya-serve
python -X utf8 scripts/bench_native_live.py --runs 30
# Solo con consentimiento explícito del propietario y laya-serve ya iniciado:
python -X utf8 scripts/eval_laya_dominican.py --endpoint-url http://127.0.0.1:8000/v1/systemone
```

## 9. Handoff / commits de esta iteración

- `73e4d4be` feat(live): adaptador Laya + política unificada y pruebas.
- `d368fe18` feat(live): puente Native Live + admisión/medidor/transporte y pruebas.
- `d63ac513` feat(live): integración en `LiveService`, HTTP API, `one_touch.py` y pruebas.
- `e725f6f9` feat(ui): HUD ONE TOUCH, wizard, centro de ajustes, audio nativo y pruebas UI.
- `290b13fb` test(bench): evaluación Laya y benchmark Hybrid vs Native.
- El commit de documentación actualiza este archivo, `ONE-TOUCH-LIVE.md`,
  `FREEFALL-PARITY.md`, `PROJECT_PRESENCE.md`, `PROJECT_INFINITY.md` y
  `GLM-CONSOLIDATION-HANDOFF.md`.

Al integrar con GLM: conservar sus archivos/estados activos, no reemplazar la matriz
`PRESENCE-ACCEPTANCE.csv`, regenerar `validate_companion.py` tras el merge y no
instalar/publicar hasta resolver Defender/firma/Authenticode y la aceptación del
propietario.

## Actualizaci?n 2026-12-18 ? rescate con Gemini real

Ver `RESCUE-2026-12-18.md`. La credencial Gemini del propietario result? v?lida
(HTTP 200, 75 modelos) y `gemini-live-1` respondi? en sesi?n Live real con audio
sint?tico Piper y herramienta inerte. Las afirmaciones previas de este documento
sobre "sin credencial Gemini real" quedan superadas por esa evidencia. El fallo
era de transporte/configuraci?n AXX (entrada `gemini` contaminando el router de
chat, `input.content` incorrecto, esperas bloqueantes, errores descartados,
audio pre-`interaction.created` perdido, admisi?n/consentimiento incompletos).
`providers.json` real ya fue migrado a `native_only` con backup; el perfil real
sigue sin consentimiento fabricado y Hybrid/REFLEX es la ruta operativa.
Evidencia: `build/gemini-live-real/gemini-live-real.json`,
`build/gemini-tool-probe.json`, `build/gemini-badkey-transport-2.log`.
