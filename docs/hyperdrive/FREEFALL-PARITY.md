# PROJECT FREEFALL PARITY × BEYOND — AXX 0.37.0 (rama `feature/axx-freefall-parity`)

Fecha: 2026-12-18. Base de integración: `18f4baae` (`codex/presence-independent-audit`, GLM-5.4) + convergencia `0c9ea7d7` (`codex/axx-luna-convergence`, DeepSeek) fusionados en el worktree aislado `C:\Users\luigi\Desktop\axx2-freefall-parity`. No se tocó la instalación, preferencias, bases reales, credenciales, Defender ni la compilación activa de GLM. La versión de escritorio se mantiene en `0.37.0` (candidata interna de GLM); no se publicó ni instaló nada.

## 1. Referencias upstream fijadas

- Repositorio: <https://github.com/walidboulanouar/freefall>
- Versión: `v0.3.0`
- Commit consultado: `67d375713405aab12cea4bc5eadab121d822af71`
- Rendimiento upstream: `BENCHMARKS.md` en ese commit (escenarios search/answer/scroll/find/click; pruebas offline con relojes simulados sobre Apple M1 Pro; **no** son mediciones de AXX ni se mezclan con las de esta rama).
- Archivos analizados: `src/freefall/live/{agent,gemini,openai,base,resolve}.py`, `audio/{early,vad,utterance}.py`, `capture/{gate,ring}.py`, `brain/stream_guard.py`, `act/executor.py`, `server/session.py`, `safety/{gate,killswitch,egress}.py`, `privacy.py`, `bench_live.py`, `scripts/bench_{speed,report}.py`; UI `Flight.swift`, `BuddyModel.swift`, `BuddyViews.swift`, `DrawLayer.swift`, `DrawOverlay.swift`, `Overlay.swift`, `FrameGate.swift`, `SecureFieldMask.swift`, `InputTap.swift`.
- Licencia Freefall: MIT, Copyright (c) 2026 Freefall contributors. Solo se extrajeron patrones de ingeniería y se reimplementaron sobre las autoridades de AXX; no se copió la arquitectura macOS ni el personaje. El aviso MIT se conserva al final de este documento.

## 2. Arquitectura real de AXX reutilizada (sin motores duplicados)

| Ciclo objetivo | Autoridad AXX existente | Cambio en esta rama |
| --- | --- | --- |
| 1. Captura y percepción | `1.AXX/scripts/live/pcm-worklet.js`, `capture.rs`, `native_capture.rs`, `LiveService.perceive/_record_perception`, OMNIS/Sentinel/Live Context | Sin cambios de captura ni duplicación; se mantiene AXL1, 20 ms, 16 kHz, pre-roll 250 ms y captura adaptativa 1–2/5/8–10 FPS. |
| 2. Conversación y ASR | `backend/live/service.py` (`handle_audio`, `_run_asr`, `_on_asr_done`), `backend/speech/offline_asr.py`, `moss_tts.py`, `piper_tts.py` | **Reutilización de transcripción anticipada en pausa**; VAD con **escape de ruido estacionario**; los workers ASR/MOSS siguen siendo los de AXX (precalentamiento y liberación ya existentes de GLM/DeepSeek). |
| 3. Comprensión de intención | `backend/live/protocol.py` (`classify_speech`, `StableTranscriptTracker`, `resolve_reflex`, `classify_interruption`) | Sin parser paralelo; se añadió resolución de objetivo por tabla AX (`match_ax_element`) como primer nivel de grounding. |
| 4. Razonamiento y selección de modelo | `LiveService.route_model`, `provider_matrix`, `record_inference`, `backend/inference/*`, Ollama Cloud / AX Connect (reserva 30 %) | Sin cambios de presupuesto ni proveedores; no se consumieron créditos ni inferencias. |
| 5. Ejecución y comprobación | `runtime_adapter.py`, `CommandService`, `ActionExecutor`, `backend/simplicity.py`, `fast_path.py`, `permission_broker.py`, `authorization.py` | `ToolCallBuffer` ahora acepta `fragment_offset`/`fragment_attempt` para dedupe, reordenamiento acotado y rechazo de reintentos divergentes; sigue validando esquema y ejecutando solo tras `ready`. |
| 6. Aprendizaje y anticipación | `backend/live/presence.py`, `anticipation.py`, `action_learning.py`, `session_memory.py`, Nexus | Sin cambios; se preservan P0–P6, I0–I4, rollback y holdout. |
| 7. Telemetría y recuperación | `LiveService.metric/latency_summary/snapshot_metrics`, eventos persistentes, `ws.py` de GLM | Se conservan las métricas existentes; el benchmark y las pruebas nuevas emiten eventos observables (`early_transcript_reused`, `early_transcript_discarded`, `noise_escape`). |

No se añadió un segundo ejecutor, planificador, gestor de permisos, memoria, motor de voz o supervisor de procesos. `LiveService` sigue coordinando sobre las autoridades existentes.

## 3. Matriz de equivalencia Freefall → AXX

| Freefall | AXX equivalente | Estado / diferencia |
| --- | --- | --- |
| `audio/early.py` (transcribe en pausa y reutiliza si no hay más voz) | `service._on_speech_paused/_on_speech_ended/_complete_early_final` | **Implementado** en esta rama con snapshot de pausa, invalidación por voz/ruido posterior y promoción a final sin segunda decodificación; despachado fuera del hilo de audio. |
| `audio/vad.py` (piso adaptativo, hangover, noise escape) | `protocol.AdaptiveVad` | **Implementado** escape de ruido estacionario (ventana 750 ms, 10 dB bajo pico, 6 dB de estabilidad) y actualización del piso; conserva pausa especulativa 140 ms, endpoint 300 ms y extensión 600 ms. |
| `audio/utterance.py` (silencio/noise tags/stop words) | `protocol.classify_speech/classify_interruption`, `resolve_reflex` | Ya existía; se conserva y se prueba junto al nuevo audio. |
| `brain/stream_guard.py` (dedupe/orden/divergencia de deltas) | `protocol.ToolCallBuffer` | **Ampliado** con offsets/intentos opcionales, `stream_repeats/reordered/restarts`, rechazo `stream_diverged`; fragmentos legados sin offset siguen funcionando. |
| `live/resolve.py` (AX primero, luego elección/grounder) | `protocol.match_ax_element` + `LiveService.ground` + `context.ax_elements` | **Primer nivel AX implementado** (roles ES/EN, ordinales, bounds, enabled/offscreen, ventana actual). El grounder visual existente de AXX/OMNI queda como fallback autorizado; no se inventan coordenadas. |
| `live/base.py`/`agent.py`/`gemini.py`/`openai.py` | `LiveService`, `route_model`, `provider_matrix`, Hybrid Live | AXX mantiene Hybrid Live con Ollama Cloud; Native Live opcional sigue `BLOCKED` sin proveedor/créditos autorizados. |
| `capture/ring.py`/`gate.py` | `protocol.AudioRingBuffer`, `LiveSession` adaptive perception | Ya existían; sin regresiones. |
| `act/executor.py` + `safety/*` | `CommandService` + `ActionExecutor` + `permission_broker` + `authorization` | No se duplica; P6/I2 preservados, sin auto-concesión, sin compras. |
| `privacy.py`/`SecureFieldMask.swift` | `perception` sin imágenes crudas, `LiveSession.context` acotado, captura autorizada | Se mantiene el contrato existente; modo privado ampliado no forma parte de este cambio. |
| `Flight/Buddy/Draw/Overlay/FrameGate` Swift | Avatar AXX, Magic Pen, `VirtualCursorOverlay`, Notch, Design Studio | Sin copiar personaje ni UI macOS; se preserva identidad AXX y los patrones de estados/grounding ya existentes. |

## 4. Cambios implementados y contratos

### 4.1 Transcripción anticipada reutilizable (`backend/live/service.py`)
- Se añade `LiveService(..., early_transcript_reuse: bool = True)`.
- En la primera pausa especulativa (`speech_paused`, ~140 ms) se toma el PCM actual y se envía al ASR existente; si el ASR estaba ocupado por un parcial previo, se marca `early_waiting` y se toma el snapshot al terminar, sin decodificar de nuevo la conversación.
- Si el usuario vuelve a hablar o llega sonido/ruido por encima de `max(0.0025, noise_floor * 2.0)` tras el snapshot, se emite `early_transcript_discarded` y se descarta; el final se decodifica completo.
- Si el final llega sin sonido nuevo y hay texto anticipado, se emite `early_transcript_reused` y `transcript_final.early_reused = true`; no se encola `live-f-*` adicional. La finalización se ejecuta en el executor ASR, no dentro del callback de audio.
- Límite honesto: Whisper sigue siendo decodificación incremental por ventanas; `native_streaming` permanece `false`.

### 4.2 Escape de ruido estacionario (`backend/live/protocol.py`)
- `AdaptiveVad(..., noise_escape_ms: int = 750, noise_escape_db: float = 10.0, noise_steady_db: float = 6.0)`; `noise_escape_ms=0` desactiva.
- Un sonido sostenido al menos 10 dB bajo el pico de voz, con variación ≤6 dB durante 750 ms, cierra la locución con `speech_ended.reason='noise_escape'` y eleva el piso para que un ventilador/zumbido no reabra otra locución.
- El habla con sílabas variables no dispara el escape.

### 4.3 Grounding AX estructurado (`protocol.match_ax_element` + `LiveService.ground`)
- Nuevo helper puro que puntúa candidatos por texto/rol/ordinal en español e inglés, exige bounds finitos positivos y excluye `enabled=false`, `disabled=true`, `offscreen=true` o `visible=false`; elige en orden de lectura para ordinales y devuelve centro + confianza + `observation_id`/`window_id` si existen.
- `context.update` acepta `ax_elements` (lista acotada de 64 diccionarios) junto a `current_window`; `ground(selector=...)` intenta AX primero. Si el candidato pertenece a otra `window_id` se rechaza con `ax_rejected='window_mismatch'` y no se reutiliza un `grounded_target` obsoleto. El fallback existente (punto de contexto/Sentinel/grounded_target) se conserva cuando no hay tabla AX.

### 4.4 Guard de fragmentos streaming de herramientas (`protocol.ToolCallBuffer`)
- Campos opcionales `fragment_offset` (int 0–8192) y `fragment_attempt` (int ≥0) en `tool.fragment` (aceptados también por `_control_tool_fragment`).
- Dedupe de fragmentos idénticos, buffer acotado de huecos (máx. 256 entradas), rechazo `stream_diverged` si un duplicado/reintento contradice texto ya comprometido, y `stream_restarts` para reintentos que empiezan igual y añaden sufijo. Los fragmentos sin offset mantienen el comportamiento anterior. La validación de esquema, herramientas irreversibles y admisión por `CommandService` no cambia.

### 4.5 Interrupciones y backchannels en español dominicano (`protocol.classify_interruption` + `LiveService`)
- `INTERRUPTION_CONTINUE_RE` reconoce órdenes de continuar dichas durante TTS/ejecución (`Ajá, sigue`, `Sigue trabajando mientras hago esto`, `Continúa con eso`, `Oye, sigue trabajando`) y las clasifica como `BACKCHANNEL` con `reason='continue_working'` y `continue_working=True`: no detienen TTS, no cancelan trabajo verificado y reanudan la escucha.
- `PAUSE` ampliado con vocabulario dominicano (`Espérate un chin`, `aguanta un chin`, `un segundito`, `para un momento`, prefijos `Axx/Oye/Por favor`); `CANCEL_TASK` cubre `Déjalo así`, `Déjalo quieto`, `No lo hagas`, `No sigas`, `No continúes`, `Olvídate de eso`, `para ya`.
- Nuevo tipo `CHANGE_TARGET` para redirecciones inequívocas (`Abre la otra`, `No, mejor abre la otra pestaña`, `cierra la otra ventana`, `en la otra pestaña`, `Dale para atrás` → `Ve atrás`). En `LiveService` se trata igual que `CORRECTION`: detiene TTS, cancela trabajo incompatible del objetivo anterior, conserva efectos verificados y despacha el texto corregido como nueva intención (`intent_revision` nueva); si no es ejecutable o es ambiguo, sigue el camino de chat/modelo existente.
- `resolve_reflex` acepta `dale para atrás`/`para atrás` como navegación atrás. Las frases existentes (`ok`, `para`, `espera`, `no, mejor abre Excel`, preguntas) mantienen su clasificación y pruebas.

## 5. Pruebas y resultados reproducibles

Evidencia local en `build/freefall-parity-*` (no versionada en Git; los scripts y pruebas sí están en la rama). Todas las pruebas usan SQLite temporal, datos sintéticos y proveedores/ejecutores inertes; no hay modelo, red, micrófono ni efectos Windows reales.

| Prueba | Resultado | Clasificación | Ruta |
| --- | ---: | --- | --- |
| `backend/tests/test_live_parity_audio.py` | **7 passed** | UNIT/FIXTURE | `build/freefall-parity-tests-audio-1.log` |
| `backend/tests/test_live_parity_grounding.py` | **5 passed** | UNIT | `build/freefall-parity-tests-grounding-1.log` |
| `backend/tests/test_live_parity_stream.py` | **5 passed** | UNIT | `build/freefall-parity-tests-stream-1.log` |
| `backend/tests/test_live_parity_language.py` | **5 passed, 26 subtests passed** | UNIT/INTEGRATION | `build/freefall-parity-tests-language-1.log` |
| LIVE/ASR/autoridad/MOSS/framing + paridad | **100 passed, 44 subtests passed** en 10.54 s | UNIT/INTEGRATION | `build/freefall-parity-live-regressions-3.log` |
| LIVE + paridad + lenguaje (7 archivos) | **89 passed, 70 subtests passed** en 11.09 s | UNIT/INTEGRATION | `build/freefall-parity-language-regressions-1.log` |
| `scripts/bench_freefall_parity.py --runs 30 --asr-decode-ms 10` | **PASS**: 12 escenarios ×30/30; LiveService A/B 30/30 con `early_reused=30/30`; baseline 3 decodes vs candidato 2 (0 finales) | SOURCE/FIXTURE | `build/freefall-parity-bench/BENCH_FREEFALL_PARITY.json`, `SUMMARY.md` |

### Benchmark local (30 repeticiones/escenario; Windows 11, Python 3.12; sin modelo/red)

| Escenario | Éxito | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| search | 30/30 | 0.302 | 0.467 | 2.765 |
| answer | 30/30 | 0.063 | 0.101 | 0.135 |
| scroll | 30/30 | 0.073 | 0.121 | 2.322 |
| find | 30/30 | 0.022 | 0.125 | 4.211 |
| click | 30/30 | 0.237 | 0.330 | 0.769 |
| correct | 30/30 | 0.614 | 0.896 | 1.045 |
| interrupt | 30/30 | 0.035 | 0.063 | 3.821 |
| background | 30/30 | 0.202 | 0.256 | 0.275 |
| guide | 30/30 | 0.198 | 0.293 | 0.298 |
| delegate | 30/30 | 0.089 | 0.150 | 0.185 |
| recover | 30/30 | 0.060 | 0.110 | 0.626 |
| resume | 30/30 | 0.045 | 0.060 | 0.099 |

`LiveService` A/B con PCM sintético y retardo ASR inyectado de 10 ms (proxy de decodificación, **no** latencia acústica/modelo/instalada):

| Modo | Éxito | early_reused | Decodes parciales+early (media) | Decodes finales (media) | p50 ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline sin reutilización | 30/30 | 0 | 3 | 1 | 65.55 | 72.55 |
| candidato pausa reutilizada | 30/30 | 30 | 2 | 0 | 54.42 | 59.74 |

**Interpretación:** se elimina una decodificación completa por interacción pausada y se reduce la mediana local en ~11 ms con el proxy de 10 ms. No mide ASR real, modelo, audio físico, altavoces, UI instalada ni GPU; no se compara como superioridad contra los números Apple M1 Pro de Freefall. Las metas p95 acústicas/modelo de la directiva requieren prueba instalada/física posterior a Defender.

## 6. Cobertura FF01–FF30 (clasificación honesta)

| ID | Caso | Cobertura actual | Clasificación / límite |
| --- | --- | --- | --- |
| FF01 | Activación LIVE y primera respuesta sin configuración repetitiva | `test_freefall_live` + `presence_036_live_e2e.py` histórico build 5 | SOURCE/UNIT + INSTALLED histórico; candidata actual no instalada |
| FF02 | Escucha continua PCM real | `test_ring`, `test_freefall_live` + UI AudioWorklet fixture | UNIT/FIXTURE; micrófono físico pendiente |
| FF03 | ASR incremental y prefijo estable | `test_freefall_live` + `test_live_parity_audio` | UNIT; Whisper no es streaming nativo (`native_streaming=false`) |
| FF04 | Preparación antes del final de frase | `test_live_parity_audio` (early reuse) + `test_freefall_live` (action_prepared parcial) | UNIT/FIXTURE; **nuevo** |
| FF05 | REFLEX local sin proveedor | `test_freefall_live`, benchmark `search/scroll` | UNIT/FIXTURE + INSTALLED histórico |
| FF06 | Ejecución incremental de herramientas | `test_live_parity_stream`, `test_freefall_live` | UNIT; **nuevo guard de offsets** |
| FF07 | Interrupción durante TTS | `test_freefall_live`, `test_live_parity_language`, `test_presence_independent_live` | UNIT/INTEGRATION; voz humana pendiente |
| FF08 | Detección de double-talk | `test_freefall_live` AEC degradada + UI fixture | FIXTURE; **PHYSICAL_HUMAN pendiente** |
| FF09 | Evitar acciones por la propia voz TTS | pruebas TTS heard-only/generaciones GLM + `aec` | UNIT/INTEGRATION; prueba física pendiente |
| FF10 | Backchannels sin cancelación indebida | `test_live_parity_language` (`Ajá, sigue`, `Sigue trabajando mientras hago esto`), `test_freefall_live`, `test_presence_independent_live` | UNIT/INTEGRATION; **nuevo continue_working**; física pendiente |
| FF11 | Corrección de intención | `test_live_parity_language` (`CHANGE_TARGET`, `Abre la otra`, `Dale para atrás`), `test_freefall_live`, `test_live_parity_grounding/audio` | UNIT/INTEGRATION; efectos físicos pendientes |
| FF12 | Pausa y reanudación sin órdenes obsoletas | `test_presence_independent_live`, `test_freefall_live` | UNIT/INTEGRATION |
| FF13 | Escuchar mientras existe una misión activa | `test_presence_independent_live` / presencia | UNIT; UI nativa pendiente |
| FF14 | Cambio automático de ventana | `test_freefall_live`, `presence_036_functional` histórico | UNIT + INSTALLED histórico |
| FF15 | Grounding cursor/referencia temporal | `test_freefall_live`, `test_live_parity_grounding` | UNIT; **nuevo AX first**; física pendiente |
| FF16 | UIA/OCR/visión por capacidad | `test_guide_*`, `test_live_parity_grounding` | UNIT/FIXTURE; OCR/visión instalada no re-medida |
| FF17 | Magic Pen contextual | `test_magic_pen*`, `test_live_parity_grounding` | SOURCE/UNIT/FIXTURE; nativo instalado pendiente |
| FF18 | Avatar correlacionado con acción real | `test_freefall_live`, `test-tools-interaction.cjs` | UNIT/FIXTURE; nativo pendiente |
| FF19 | DPI y múltiples monitores | `test-tools-interaction.cjs` (150 %), `presence_036_responsive_audit.py` | FIXTURE; monitores físicos pendientes |
| FF20 | Cua en segundo plano | `test_cua_driver_spaces.py`, `cua-real-app.json` | UNIT/INSTALLED histórico/native fixture; candidata actual no instalada |
| FF21 | Prioridad humana y takeover | `test_freefall_live`, probes viewer históricos | UNIT/INTEGRATION + INSTALLED histórico |
| FF22 | Revocación P6 durante operación | `test_presence_independent_authority`, `test_freefall_live` | UNIT/INTEGRATION; efecto físico concurrente pendiente |
| FF23 | Modo privado y exclusiones sensibles | `test_freefall_live` (contexto acotado/sin imagen cruda), `permission_broker` | UNIT; gestores de contraseñas y autenticadores (Bitwarden, KeePassXC, Authy, 1Password…) bloqueados como objetivo de captura/acción en `auto_window.enrich` (`test_password_managers_are_never_capture_or_action_targets`); lista privada configurable por el propietario pendiente |
| FF24 | Fallback de modelo autorizado | `test_router_diagnostics`, `test_omnis_streaming_and_tiers` | UNIT/INTEGRATION; runtime instalado pendiente |
| FF25 | Recuperación de desconexión | `test_presence_independent_live`, `test_freefall_live` | UNIT/INTEGRATION; red física pendiente |
| FF26 | Memoria y correcciones | `test_memory_http`, `test_degraded_provider_config` | UNIT/INTEGRATION |
| FF27 | Aprendizaje con holdout | `test_procedure_integration`, `test_freefall_live` | UNIT/INTEGRATION; UI nativa pendiente |
| FF28 | Continuidad misión entre Acts y LIVE | `test_freefall_live`, `test_live_parity_audio` | UNIT/INTEGRATION; concurrencia instalada pendiente |
| FF29 | Liberación de procesos y recursos | `test_presence_independent_asr/moss`, mediciones ASR/MOSS | UNIT/FIXTURE + medición real de workers; cierre completo instalado pendiente |
| FF30 | Estabilidad durante 8 horas | `scripts/run_endurance_benchmark.py` existe; no ejecutado en esta rama | **NOT_VERIFIED**; requiere sesión prolongada autorizada |

Matriz canónica de 89 requisitos: `docs/hyperdrive/PRESENCE-ACCEPTANCE.csv` se conserva sin cambios de estado en esta rama (GLM mantiene sus estados reabiertos tras el merge). Los casos FF son evidencia especializada enlazada a los requisitos existentes, no una matriz competidora.

## 7. Decisiones técnicas y seguridad

- No se modifica el protocolo AXL1, el AudioWorklet, el muestreo 16 kHz/20 ms, el pre-roll de 250 ms ni la captura adaptativa existente.
- La reutilización de pausa solo promueve texto cuando no hubo sonido posterior y el snapshot sigue vigente; ante duda (voz reanudada, sonido suave, error ASR, pausa/stop) se cae al camino completo de decodificación final.
- La coincidencia AX no sustituye la verificación de postcondición ni la autorización de `CommandService`; solo aporta un objetivo con bounds positivos y ventana coincidente.
- El guard de streaming rechaza divergencias en lugar de ejecutar una mezcla de planes; las herramientas irreversibles siguen prohibidas en streaming.
- No se desactivó Defender, no se crearon exclusiones, no se relanzaron muestras bloqueadas, no se compró nada, no se llamó a proveedores externos ni se alteró `AXX LIVE — PERSONAL` ni la reserva AX Connect 30 %.

## 8. Limitaciones actuales

- **Defender/instalación:** el build 7 y cualquier binario no firmado siguen bloqueados; no hay build/instalación/aceptación nativa de esta candidata. Las pruebas nativas y físicas quedan para después de la resolución legítima de GLM/propietario.
- **Voz física:** AEC real, double-talk, barge-in con voz humana, naturalidad dominicana y latencias acústicas p95 no se miden aquí; requieren micrófono/altavoces y sesión humana (R13/R14/R82, FF08).
- **Modelo/red:** no se ejecutó inferencia real, no se midió TTFT/coste/tokens ni se validó Native Live; Hybrid Live conserva Ollama Cloud y reserva 30 %.
- **Grounder visual:** el nivel AX se añadió; el grounder visual existente de AXI requiere prueba instalada y no se amplió con nuevos proveedores.
- **Benchmark:** los tiempos locales son funciones aisladas y el A/B usa un retardo ASR inyectado; no equivalen a latencia extremo a extremo ni a Freefall en Apple M1 Pro. No se declara superioridad.
- **Endurance/8h:** FF30 no ejecutado.

## 9. Procedimiento reproducible

```powershell
# En el worktree aislado feature/axx-freefall-parity
python -X utf8 -m pytest -q backend/tests/test_live_parity_audio.py backend/tests/test_live_parity_grounding.py backend/tests/test_live_parity_stream.py backend/tests/test_live_parity_language.py backend/tests/test_freefall_live.py backend/tests/test_presence_independent_asr.py backend/tests/test_presence_independent_live.py backend/tests/test_presence_independent_authority.py backend/tests/test_presence_independent_framing.py backend/tests/test_presence_independent_moss.py
python -X utf8 scripts/bench_freefall_parity.py --runs 30 --asr-decode-ms 10
python -X utf8 -m pytest -q backend/tests/test_presence_profiles.py backend/tests/test_presence_authorization.py backend/tests/test_procedure_integration.py
python -X utf8 scripts/test-freefall-live-ui.py
```

Para el corpus humano/instalado se usará el procedimiento de `docs/hyperdrive/FINAL-ACCEPTANCE-PROCEDURE.md` tras resolver Defender, con consentimiento del propietario y sin grabar sin autorización.

## 10. Handoff de integración con GLM-5.4

- Rama: `feature/axx-freefall-parity`; base `18f4baae` + merge `0c9ea7d7`; commits pequeños revisables:
  - `f4f138ba` merge de convergencia + `12e4d0cd` resolución de matriz (conserva estados reabiertos de GLM y anexa evidencia).
  - `b443cb04` VAD noise escape + reutilización de transcripción anticipada + `test_live_parity_audio.py`.
  - `e6fefcd2` grounding AX + `test_live_parity_grounding.py`.
  - `5a89de07` guard de fragmentos streaming + `test_live_parity_stream.py`.
  - `d3f21265` benchmark offline `bench_freefall_parity.py`.
  - `e329b191` documentación `FREEFALL-PARITY.md` y anexos en PRESENCE/INFINITY.
  - `2533a314` interrupciones/backchannels en español dominicano, `CHANGE_TARGET` y `test_live_parity_language.py`.
  - (este commit de documentación actualiza `FREEFALL-PARITY.md`, `GLM-CONSOLIDATION-HANDOFF.md`, PRESENCE/INFINITY con la sección 4.5 y evidencia de lenguaje).
- Archivos nuevos/tocados: `backend/live/protocol.py`, `backend/live/service.py`, `backend/tests/test_live_parity_{audio,grounding,stream,language}.py`, `scripts/bench_freefall_parity.py`, `docs/hyperdrive/FREEFALL-PARITY.md`, `docs/hyperdrive/GLM-CONSOLIDATION-HANDOFF.md`, `docs/hyperdrive/PROJECT_PRESENCE.md`, `docs/hyperdrive/PROJECT_INFINITY.md`, más la resolución de `PRESENCE-ACCEPTANCE.csv`.
- No se tocaron los archivos activos de la compilación de GLM en su worktree; no se cambió versión, empaquetado ni Defender.
- Al integrar: conservar la versión 0.37.0 de GLM, sus cambios de LIVE/P6/MOSS/suministro y su matriz reabierta; incorporar estos commits y regenerar `validate_companion.py` solo si se modifican inputs móviles (en esta rama no se modificaron). No ejecutar build/instalación hasta la resolución legítima de Defender.

## 10.1 Iteración Native Intelligence + ONE TOUCH LIVE (2026-12-18)

Segunda iteración de la misma rama `feature/axx-freefall-parity` (commits `73e4d4be`,
`d368fe18`, `d63ac513`, `e725f6f9`, `290b13fb` y el commit de documentación). Detalle
completo en `NATIVE-INTELLIGENCE.md` y `ONE-TOUCH-LIVE.md`; esta sección solo resume el
efecto sobre la paridad Freefall y actualiza los límites de las secciones 3 y 8.

- **Native Live (Gemini) implementado en fuente, no activado en real:** puente
  `backend/live/native_live.py` sobre Live Interactions WebSocket oficial con
  transporte inyectable, `store=false`, admisión por Vault/plan/elegibilidad
  GDP/presupuesto/consentimiento/límites, medidor SQLite, audio 16 kHz→24 kHz por el
  mismo AudioWorklet, video 1 FPS opcional, herramientas `axx_control`/`axx_reason`/
  `axx_ground` sobre REFLEX/CommandService/Ollama Cloud/grounding AX, dedupe por
  `call_id`, reconexión con el mismo `interaction.id` y fallback a Hybrid en la misma
  sesión. `gemini-live-duplex-1` queda experimental y exige `experimental_ack=true`.
  La fila `live/base.py` de la sección 3 queda así sucedida: la ruta nativa existe en
  código, pero su activación real sigue bloqueada por credencial/elegibilidad GDP sin
  verificar y por Defender/instalación.
- **Laya System One opcional:** `backend/inference/systemone.py` implementa el cliente
  `/v1/systemone` fail-open (7 kinds, circuit breaker, límites, sin secretos);
  `backend/live/unified.py` fija REFLEX R0 como prioridad, Laya solo como asesor y una
  única llamada de modelo Ollama Cloud (DeepSeek/MiMo/visión). No se descargaron pesos
  ni se instaló Laya; la evaluación real queda bloqueada y el fixture solo valida
  contrato.
- **ONE TOUCH LIVE:** asistente inicial de 3 pasos sin preguntar datos detectables,
  HUD minimalista, 9 secciones de ajustes, modos Automático/Hybrid/Native, cambio de
  modo en la misma sesión conservando historial/misión/autoridad, diagnóstico y
  reparación reversible; `AXX LIVE — PERSONAL` sigue pendiente de aceptación explícita
  y nunca se auto-concede ni se compran créditos. «Escuchando» espera al primer frame
  real del AudioWorklet; en nativo hay una sola voz (sin TTS local) y el texto sigue
  visible si el audio no está disponible. Presencia visual/Magic Pen usan el recibo
  `action_verified.receipt.pointing`.
- **Evidencia de esta iteración (fuente/fixture):** suite combinada de 10 archivos
  **136 passed, 115 subtests passed** en 11.18 s
  (`build/native-intelligence-tests-final.log`); UI `test-freefall-live-ui.py` PASS
  (`main_requests=20`, `real_worklet_frames=2`) y `test-one-touch-live-ui.py` PASS
  (50 peticiones simuladas, 0 errores) en `build/freefall-live-ui-final.log` y
  `build/one-touch-live-ui-final.log`; `eval_laya_dominican.py --fixture` PASS contrato
  24/24 (no mide Laya real) y sin endpoint `BLOCKED`; `bench_native_live.py --runs 30`
  PASS 12 escenarios × 30/30 + 7/7 robustez (coste sintético 5 s USD 0.003917 como
  estimación de lista, no factura) en `build/native-intelligence-bench/`.
- **Límites que permanecen:** sin build/instalación ni aceptación nativa (Defender
  mantiene la detección histórica y no se relanzó nada); sin llamada real a Gemini ni
  verificación de créditos GDP de US$70; Laya no instalada; sin voz física/AEC/
  double-talk/naturalidad humana, sin Companion físico ni FF30 (8 h). El benchmark
  Native mide el puente local con transporte falso, no latencia de red/TTFT/audio real
  ni superioridad frente a Freefall. `mobile/design-baseline.json` y
  `PRESENCE-ACCEPTANCE.csv` quedan intactos.

## 11. Aviso de licencia de referencia

Las ideas de ingeniería analizadas provienen de Freefall (MIT):

```text
MIT License

Copyright (c) 2026 Freefall contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Actualizaci?n 2026-12-18 ? rescate de producci?n

Ver `RESCUE-2026-12-18.md` para diagn?stico y evidencia real. A esta iteraci?n se
a?aden: transporte WebSocket as?ncrono no bloqueante con colas acotadas y errores
sanitizados por HTTP/fase; `send_text` con array de contenido; audio pre-roll
acotado; admisi?n con autorizaci?n de uso del propietario; VAD 0.008 y REFLEX
natural dominicano; normalizaci?n ASR acotada; cat?logo Ollama real descubierto
en segundo plano y selecci?n de modelos verificados; migraci?n de la entrada
Gemini Live fuera del router de chat; UI ONE TOUCH con verificaci?n real de
credencial y mensajes de error espec?ficos.
