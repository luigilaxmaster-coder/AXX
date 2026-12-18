# CHECKPOINT — LATENCIA REAL, CONFIGURACIÓN Y ACEPTACIÓN FÍSICA (2026-12-18)

Estado base: rama `feature/axx-freefall-parity`, checkpoint anterior `207909eb`.
Este documento corrige la métrica histórica de `4297 ms`, registra la medición
real separada por etapas, las optimizaciones de fuente verificables, la
configuración recomendada y el procedimiento de aceptación física. No publica
0.37.0 ni reinstala la candidata bloqueada por Defender.

## 1. Aclaración exacta de los "4297 ms" anteriores

En `scripts/verify_gemini_live_real.py` (versión anterior):

- `turn_start = time.monotonic()` se tomaba **antes de enviar** todos los chunks
  PCM, con `time.sleep(0.02)` por chunk (ritmo real de 20 ms).
- La entrada total era `sent_chunks=210` × 20 ms = **4.2 s** (voz + 50 chunks de
  silencio final). `first_audio_start` se registraba al recibir
  `native.audio_start` del proveedor.
- `turn_end_to_first_audio = first_audio_start - turn_start` =
  **4297 ms**. Ese valor incluía los ~4.2 s de envío de audio a ritmo real; solo
  ~97 ms transcurrieron entre el último chunk enviado y `audio_start`.
- Además, el campo llamado `interaction_created` (16 625 ms) **no** medía
  `interaction.created`: era `first_audio_start - start_t` e incluía la
  síntesis Piper (~11 s) que se ejecutaba después de crear la sesión, más el
  envío de 4.2 s. La creación real de la sesión fue ~750 ms (`connect_ms`).
- Por tanto, el 4297 ms **no era** la latencia desde el fin de voz ni desde el
  endpoint; era una métrica contaminada por el ritmo de subida y por la
  ubicación de la síntesis.

### 1.1 Medición corregida (una sesión real enfocada, `gemini-live-1`)

`scripts/verify_gemini_live_real.py` ahora pre-sintetiza el audio Piper **antes**
de abrir la sesión, marca todos los tiempos con `time.monotonic()` en un solo
proceso y expone la línea de tiempo de eventos. Evidencia:
`build/gemini-live-timing-20261218/gemini-live-real.json` (resultado `PASS`,
coste local estimado US$0.001696, sin factura del proveedor).

| Etapa | Marca / delta | Valor medido |
| --- | --- | ---: |
| Inicio de sesión (`session_start`) | marca 0 ms | 0 ms |
| `interaction.created` | `session_created` | **813 ms** |
| Inicio de voz (`voice_start`, primer PCM) | marca | 813 ms |
| Primer evento del proveedor tras inicio de voz | `native.status in_progress` | **265 ms tras `voice_start`** (no es respuesta todavía) |
| Fin de voz (`voice_end`, último PCM de voz) | marca | 4 188 ms (voz: **3 375 ms**) |
| Endpoint / fin de silencio local (`stream_end`, 50 chunks de 20 ms) | marca | 5 235 ms (silencio enviado: 1 047 ms) |
| Primer evento de respuesta (transcripción usuario final + `output.audio.start`) | `first_transcript_final` / `first_audio_start` | 5 157 ms |
| **Fin de voz → primer audio del proveedor** | `first_audio_start - voice_end` | **969 ms** |
| **Inicio de voz → primer audio del proveedor** | `first_audio_start - voice_start` | **4 344 ms** (incluye 3 375 ms hablando) |
| Primer PCM recibido (`output.audio.append`) | `first_audio_chunk` | 5 157 ms; **0 ms** después de `audio.start` |
| `stream_end` → primer audio | `first_audio_start - stream_end` | **−78 ms** (el audio llegó antes de que el emisor terminara su último chunk de silencio; el endpoint VAD lo decide el servidor) |
| Primer audio reproducido físicamente | no medido en script headless | **UNKNOWN** (requiere runtime/altavoz) |
| Primera acción verificada | no aplica a esta sonda conversacional | **UNKNOWN** (se mide en runtime con `action_verified` / `native.tool_result`) |
| Salida de audio | 101 280 bytes PCM16 24 kHz | 2.11 s; WAV válido |

Notas de medición:

- El endpoint VAD del servidor no emite un evento propio; `stream_end` es el fin
  del silencio local enviado, no una marca del servidor. En esta muestra el
  proveedor cerró el turno del usuario y empezó a responder a los 5 157 ms,
  ~969 ms después del fin de la voz.
- La reproducción física y la primera acción verificada **no** se infieren de
  una sesión de red; quedan como etapas separadas para la aceptación instalada.
- Esta fue una sola medición enfocada; no se hicieron llamadas adicionales a
  modelos para "auditar" de nuevo.

## 2. Optimizaciones de ruta crítica aplicadas (sin llamadas extra a modelos)

1. **Admisión real en Automático** (`backend/live/service.py`):
   `engine_status()` evaluaba la admisión con el `engine.mode` persistido
   (`hybrid`) aunque `effective_engine_mode()` resolviera `native` por
   `auto_native_opt_in + native_live.enabled`. Ahora evalúa el modo efectivo y
   muestra `ADMITTED` o la razón exacta (`PRIVACY_CONSENT_REQUIRED`, etc.). Esto
   evita que ONE TOUCH/readiness informen `HYBRID_DEFAULT` cuando Native ya
   está autorizado.
2. **Live 1 con razonamiento mínimo** (`backend/live/service.py`,
   `backend/live/one_touch.py`): al habilitar Native en el asistente o
   seleccionar el modo Native para `gemini-live-1`, se fija
   `thinking_level='minimal'` (el perfil real tenía `medium`). La interfaz
   audiovisual responde directamente; no se añade una llamada a Ollama para
   conversación normal.
3. **Selección de proveedor del razonador Native** (`backend/live/unified.py`):
   `make_adapter_reasoner` elegía la primera conexión `ollama_cloud` habilitada
   (en la configuración real `axxx3`, `gemma4:31b`) aunque el modelo elegido
   fuera DeepSeek/MiMo. Ahora prioriza la conexión que declara ese modelo y, si
   ninguna lo declara (p. ej. MiMo Pro), una con capacidades `tools`+`vision`
   (en la configuración real `axx1.1`). Sigue haciendo **una sola** llamada de
   modelo (`single_model_call=true`).
4. **Credencial Vault existente sin volver a pedir la API Key**
   (`backend/live/one_touch.py`, `backend/live/http_api.py`,
   `1.AXX/scripts/live/one-touch-live.js`): el asistente muestra
   `Credencial Gemini detectada en Vault (READY)` y el botón
   `Verificar credencial Gemini de Vault`; con el campo vacío verifica la
   credencial guardada (solo `GET /v1beta/models`, sin generación) y no
   sobrescribe `providers.json`. Si el propietario pega una clave nueva, se
   verifica y solo se guarda si es válida.
5. **Enrutamiento existente preservado:** REFLEX determinista (R0) tiene
   prioridad y no llama a modelos; Gemini Live 1 responde directamente cuando
   puede; `axx_control` ejecuta REFLEX/CommandService sin inferencia;
   `axx_reason` solo se invoca si Gemini decide delegar; Ollama Cloud/Acts
   intervienen solo para preguntas/tareas que lo requieren; Hybrid conserva
   REFLEX local + ASR/MOSS sin esperar a Laya.

## 3. Configuración recomendada (y estado real actual)

Recomendada y ya cableada en el producto:

| Elemento | Valor |
| --- | --- |
| Ruta audiovisual preferente | **Gemini Live 1** (`gemini-live-1`, `thinking_level=minimal`, `store=false`, Vault `gemini`) cuando el propietario autorice uso con topes y consentimiento |
| Alternativa económica/independiente | **Hybrid Live** (VAD 0.008 + ASR local + REFLEX + MOSS/Piper + Ollama Cloud) |
| Inteligencia operativa rápida | **DeepSeek Flash** (`deepseek-v4.1-flash:1214`, R1) |
| Razonamiento complejo | **MiMo Pro** (`mimo-v2.6-pro`, R2) |
| Acciones inmediatas | **REFLEX** determinista (R0) |
| Laya System One | Opcional; si falla o no está, no bloquea arranque ni LIVE |
| Voz Hybrid | **MOSS** (respaldo Piper) |
| Selección | Automática por disponibilidad, capacidad verificada, latencia y coste existentes; catálogo Ollama real en segundo plano; nunca `gemini-live-1` en el router de chat |
| Reserva AX Connect | **30 %** |
| Compras automáticas | **false** (`auto_purchase_credits=false`); no se compraron créditos ni se asumió plan |

Estado real observado en `%LOCALAPPDATA%\Axx` (lectura, sin fabricar
consentimiento):

- `providers.json`: `gemini` migrado a `native_only=true`, `enabled=false`,
  `candidate_only=true`, `tasks=[]`, `capabilities=[]`; binding Vault intacto;
  backup `providers.json.pre-native-normalize.bak`. Vault resuelve `READY` para
  `gemini` y `axx1.1` (claves nunca impresas).
- Perfil LIVE real: `engine.experience_mode=automatic`,
  `auto_native_opt_in=true`, `native_live.enabled=false`,
  `native_live.model=gemini-live-1`, `native_live.vault_connection=gemini`,
  `thinking_level=medium` (el asistente lo pasa a `minimal` al habilitar
  Native), `privacy.consent_confirmed=false`, `send_camera=true` con
  `vision.enabled=false`, `paid_usage_authorized=false`,
  `owner_usage_authorized` ausente, `billing_plan=unverified`,
  `gdp_credit_eligibility=unverified`, `auto_purchase_credits=false`,
  `setup.completed=false` con `completed_steps=[1,2,3]` (el código
  `setup_completed()` ya lo considera completado).
- `UnifiedIntelligenceProfile` real: `preference=max`,
  `primary_provider=axx1.1`, `primary_model=deepseek-v4.1-flash:1214`,
  `budget_mode=authorized`, `onboarding_completed=true`.
- `AXX LIVE — PERSONAL`: sin aceptación explícita; no se activó ni se concedió
  nada automáticamente.

### 3.1 Pasos exactos del propietario cuando exista una instalación segura

1. Abrir **ONE TOUCH LIVE**. El asistente detecta la credencial Gemini en Vault
   (`READY`); **no hace falta pegar la API Key** de nuevo. Opcionalmente pulsar
   `Verificar credencial Gemini de Vault` para comprobar el catálogo real.
2. Marcar `Preparar Native Live` y `Autorizo usar Gemini Live con topes
   locales` (decisión explícita; sin compras automáticas).
3. Paso 2: revisar voz MOSS/Piper y marcar `Confirmo el consentimiento para
   enviar audio/video a Gemini Live cuando yo lo active` (y compartir pantalla
   solo si se desea). Guardar.
4. Paso 3: revisar autoridad/exclusiones y finalizar. PERSONAL puede aceptarse
   aparte en Autorizaciones; no bloquea el uso de Hybrid/REFLEX.
5. Pulsar **LIVE** y hablar. Con `auto_native_opt_in=true`, `native_live.enabled=true`,
   modelo `gemini-live-1`, consentimiento y autorización de uso, la ruta
   efectiva es Native; si falta cualquier requisito, se muestra la causa exacta
   y Hybrid continúa en la misma sesión sin bloquear el micrófono.

## 4. Procedimiento de aceptación física (SKYDIVE / FREEFALL)

Se ejecuta **solo** después de resolver Defender/obtener una candidata segura
instalada. Las pruebas inertes de fuente no sustituyen esta aceptación. Para
cada paso registrar: sesión `live_session_id`, hora, estado UI, eventos
relevantes (`speech_started`, `transcript_final`, `assistant_reply`,
`native.audio_start`, `action_verified`, `native.tool_result`, `tts_stop`,
`session.closed`), latencia de las etapas medidas en §1 y evidencia visual
(captura/vídeo) cuando aplique.

| # | Prueba física | Criterio de PASS | Evidencia mínima |
| --- | --- | --- | --- |
| 1 | Pulsar LIVE y comenzar a hablar | La sesión inicia sin pedir chat/API Key adicional; el micrófono captura y responde la ruta seleccionada (Native autorizado o Hybrid) | `live_session_id`, audio/timestamps, captura de HUD |
| 2 | Conversación continua | Varios turnos seguidos sin cerrar sesión ni pulsar de nuevo LIVE; sin transcripciones vacías repetidas | log de eventos de 3–5 turnos |
| 3 | Percepción de pantalla | Solo con consentimiento explícito de compartir pantalla; Gemini/grounding usa la imagen autorizada y no la almacena en claro | estado de permiso, `perception_status`, captura de evidencia |
| 4 | Abrir aplicaciones | «Abre la Calculadora» y «Abre Excel» ejecutan y verifican la app real (no solo recepción de texto) | `action_verified`/`native.tool_result` con `verified=true`, ventana abierta visible |
| 5 | Señalar con Magic Pen | «Señala el botón …» o «muéstrame …» mueve el puntero/overlay al elemento correcto; si no hay objetivo, pide aclaración y no inventa coordenadas | captura del puntero/overlay, evento de grounding |
| 6 | Ejecutar mientras hablo | La acción solicitada se ejecuta sin detener la escucha; la voz no se solapa de forma ininteligible | eventos de `speech_started` + `action_started` + `action_verified` concurrentes, audio |
| 7 | Interrumpir una respuesta | Decir «espera»/«interrumpe» mientras Gemini/MOSS habla detiene la reproducción local (y `input.audio.stop` en live-1); el turno siguiente funciona | `native.interrupted`/`tts_stop` con marca de tiempo, audio de la interrupción |
| 8 | Corregir instrucción | «No, mejor abre Excel» cancela trabajo incompatible, conserva efectos ya verificados y ejecuta la nueva app | `correction_applied`/`intent_revision`, `action_verified` de Excel |
| 9 | Cambiar de ventana automáticamente | «Cambia de ventana» enfoca la siguiente ventana autorizada y verifica foco | `switch_window` verificado + captura de ventana activa |
| 10 | Delegar tarea sin detener conversación | Pedir una tarea acotada («busca…», «analiza…») mientras se sigue hablando; `axx_reason`/Ollama solo se invoca si la tarea lo requiere; la conversación no se corta | eventos `native.tool_call`/`followup_requested` y respuesta, sin `session.closed` |
| 11 | Recuperar conexiones | Simular caída de red/WS o error de proveedor; la UI muestra causa sanitizada (HTTP/fase), Native reintenta/falla y Hybrid continúa en la misma sesión cuando corresponde | log de `native.error`/`native.fallback`, UI sin «API Error» genérico |
| 12 | Detener captura y liberar recursos | Pulsar Terminar: micrófono, worklet, WebSocket, Native, captura y TTS se detienen; sin procesos/hilos colgados; reabrir LIVE funciona | `session.closed`, procesos/recursos liberados, nueva sesión PASS |

### 4.1 Métricas a capturar en la aceptación física

- Inicio de voz (`speech_started` / primer frame de voz real), fin de voz
  (último frame o `speech_paused`), endpoint (`speech_ended` en Hybrid; en
  Native, `native.transcript_final` del usuario / `stream_end` local).
- Primer evento del proveedor, primer `native.audio.append`, primer
  `native.audio_start`, inicio real de reproducción en el altavoz (observación
  física/medición con `AudioContext.getOutputTimestamp()` si se instrumenta),
  y primera acción verificada (`action_verified`/`native.tool_result` con
  efecto real).
- Registrar por separado el coste estimado de sesión (el medidor local es
  estimado, no factura) y no asumir plan GDP/facturación.

## 5. Bloqueos vigentes

- **Instalación/relanzamiento:** bloqueados por Defender (`Trojan:Win32/Bearfoos.A!ml`,
  ThreatID `2147731250`); expediente Microsoft en
  `docs/security/DEFENDER-20261218-MICROSOFT-SUBMISSION.md` y artefactos en
  `docs/security/DEFENDER-20261218-ARTIFACTS.json`. No reinstalar la candidata
  cuestionada ni publicar 0.37.0 hasta veredicto/firma y nueva candidata
  integrada segura.
- **Physical acceptance:** pendiente de la instalación segura; no se declara
  PASS físico, AEC, barge-in humano, altavoz real ni Companion físico.
- **Laya:** sigue opcional y sin instalación/pesos locales; no bloquea LIVE.
- **GDP/facturación:** no verificable por API; no se compraron créditos.
