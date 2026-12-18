# PROJECT INFINITY · Referencias de PRESENCE

Revisión de código del 17 de diciembre de 2026. Se contrastaron las ocho revisiones de `09_REFERENCIAS.md` con el árbol de trabajo de AXX sobre `80caf40d`, incluidos los cambios de Live en curso. Los enlaces fijan las revisiones observadas. Los identificadores R corresponden a la matriz de aceptación de PRESENCE.

**Alcance.** Se revisaron fuentes, pruebas disponibles, manifiestos y avisos sin ejecutar instaladores ni incorporar código, pesos, recursos o dependencias de terceros. «Conservar» identifica una solución ya presente en AXX. «Adaptar» identifica una diferencia que requiere evidencia de integración. «Descartar» excluye una ruta de implementación. Ninguna decisión de esta revisión otorga PASS en la matriz.

## Sesión, voz y control

### [Freefall](https://github.com/walidboulanouar/freefall/tree/2a563a4d4ed8cb9bc462d7e97de3753e4363d534) · MIT · R11–R17, R81, R89

- En `src/freefall/audio/early.py`, `EarlyTranscriber.feed/take` invalida la decodificación anticipada si vuelve la voz. En `src/freefall/brain/stream_guard.py`, `StreamGuard.feed` controla la salida incremental. Véanse también `src/freefall/live/agent.py` y `tests/test_live_duplex.py`. El socket simulado comprueba el protocolo.
- **Conservar** en `backend/live/service.py` la separación entre pausa, resultado ASR e invalidación de preparativos (`_on_speech_paused`, `_on_asr_done`, `_invalidate_prepared`). Cuando el motor local siga calculando, desechar su resultado obsoleto. En `1.AXX/scripts/live/freefall-live.js` distinguir atenuación, corte TTS y confirmación de AEC por dispositivo. Un fragmento de herramienta incompleto nunca autoriza una acción.
- **Descartar** el cambio automático de proveedor. El [release v0.3.0](https://github.com/walidboulanouar/freefall/releases/tag/v0.3.0) distingue voz por turnos y dúplex opcional, advierte latencia de acciones y marca Windows como preview. El tag apunta a `8fc22dd0255aebf05d1aa777dd2920ebdcdd472a`. No hubo diferencias respecto al SHA de estudio en `src/freefall/live/`, `src/freefall/audio/` ni `clients/windows/`. AXX conserva Ollama Cloud como opción principal.
- Pruebas locales pertinentes en `backend/tests/test_freefall_live.py` incluyen `test_negation_invalidates_partial_preparation_and_never_executes`, `test_tool_fragments_are_buffered_and_never_executed_until_valid` y `test_aec_not_confirmed_degrades_duplex_and_disables_auto_voice_barge_in`. Falta comparar el corte audible durante doble habla con altavoz y auriculares, registrando dispositivo, frecuencia efectiva, latencia y falsos cortes.

### [OpenSky](https://github.com/saadkamal/opensky/tree/e94a0f1e2f2aa6c7d9f093c74700654db13e12df) · MIT · R01, R06–R08, R29, R72

- `app/commands.js` resuelve comandos locales. `app/input-guard.js` traduce coordenadas lógicas a físicas en `alignWindowsPointer`, vuelve a leer el puntero y espera su liberación en `waitForRelease`. Véase `test/input-guard.test.js`.
- **Conservar** `backend/live/protocol.py::resolve_reflex` y `backend/live/runtime_adapter.py::LiveActionRuntime.resolve` para preparar un comando tipado sin efectos. Mantener la ejecución en CommandService y Guardian. **Descartar** un segundo cliente Electron o el arranque paralelo de `app/whisper.js::WhisperServer`.
- **Adaptar** la comprobación del puntero a la ruta física de Windows. Probar apertura de Chrome desde SENTINEL con Live Context y herramientas activas, comprobar la ventana de forma independiente y contar llamadas al proveedor. En dos monitores con escalas distintas, mover el ratón entre preparación y clic debe detener el gesto pendiente.

### [SpaceDive](https://github.com/abuzar0013/spacedive/tree/01903331d21f0cc3815e046718e47863a84d8f06) · MIT · R14, R19, R36, R59, R64

- `Sources/Spacedive/LiveClient.swift` distingue `interrupted`, `toolCallsCancelled`, `goAway` y `resumeHandle`. `setupMessage` prepara la reanudación. El transporte Swift para macOS depende de Gemini Live.
- **Conservar** en `backend/live/service.py` la diferencia entre `_apply_interruption` y `_cancel_active_work`. **Adaptar** la reanudación al control de vigencia de `backend/live/presence.py::PresenceCoordinator.check_fence`. Reanudar la conexión debe preservar los efectos verificados y rechazar eventos del propietario anterior.
- Correlacionar `test_session_persistence_resume_fencing_and_revocation` y `test_barge_in_stops_tts_and_cancel_task_preserves_verified_effects` con una caída de red tras el efecto y antes del recibo. Verificar una sola operación tras reconexión y tras transferencia al teléfono.

### [Valen Open Skydive](https://github.com/Valen-Team/open-skydive/tree/9d4fcc3f278af9ead422ca8507f4866eee8a7f69) · Apache-2.0 · R12, R15, R17, R28

- `desktop/incremental.mjs` separa detección de voz (`VoiceOnset`) y preparación cancelable (`IncrementalPlan`). Comprueba vigencia del trabajo y ventana activa. `desktop/duplex.mjs::localControl` reconoce órdenes completas. `desktop/goal-check.mjs::requiresSave` distingue objetivos que exigen guardar. Véanse `tests/incremental.test.mjs` y `tests/duplex-execution.test.mjs`.
- **Conservar** `StableTranscriptTracker` y `classify_interruption` de `backend/live/protocol.py` junto con `_process_partial` en el servicio. **Adaptar** la revalidación del destino al recibir el texto final. Evitar dependencias duplicadas de Electron, OCR y ASR.
- Extender la cobertura de `test_stable_prefix_and_negation_invalidates_preparation` y `test_interruption_classification` con un cambio de ventana antes del final de frase. Distinguir «para», «para mañana» y «ajá». Para guardar un archivo, comprobar contenido y ruta fuera de la herramienta que lo escribió.

## Percepción y ejecución

### [DeskDive](https://github.com/lymvista/DeskDive/tree/75aff0b9a1c6b59b391aae12839881ed974a10f8) · MIT OR Apache-2.0 · R23, R27–R28, R72

- La declaración de `Cargo.toml` admite ambas opciones. Revisar también `LICENSE-MIT`, `LICENSE-APACHE` y `NOTICE` antes de redistribuir. `src/models/motor/grounding.rs::locate/parse` convierte una detección relativa a la región observada. `src/models/verify/visual.rs::assess_visual` compara antes y después y conserva el resultado incierto. Véase `tests/verify_suite.rs`.
- **Adaptar** a `backend/live/service.py::ground`. En el árbol revisado, una posición de `client_context` puede figurar como `FOUND` antes de obtener una observación de SENTINEL. El estado por sí solo no acredita identidad, permiso ni vigencia del destino. Para actuar, comprobar ventana, escala, región y observación en el ejecutor existente.
- Complementar `test_context_deictic_grounding_and_click_requires_verified_point` con dos controles homónimos, cambio de DPI y desaparición del destino. Exigir cero clics ante ambigüedad y comprobar el efecto por un canal independiente. No se midió el rendimiento de DeskDive.

### [Cua](https://github.com/trycua/cua/tree/81d16a230002b5e1b7c9c57c4b3ee5fd87e8b56c) · licencias por componente · R26, R29, R55, R58

- La raíz y el controlador Rust declaran MIT. Las aplicaciones [cua-spaces](https://github.com/trycua/cua/blob/81d16a230002b5e1b7c9c57c4b3ee5fd87e8b56c/apps/cua-spaces/LICENSE) y [cua-spaces-desktop](https://github.com/trycua/cua/blob/81d16a230002b5e1b7c9c57c4b3ee5fd87e8b56c/apps/cua-spaces-desktop/LICENSE) declaran FSL-1.1-MIT. **Descartar** la copia de esas aplicaciones. El SHA de fuentes tampoco identifica el binario instalado.
- Bajo `libs/cua-driver/rust/crates/`, `cua-driver-core/src/window_target.rs::resolve_pid_window_target` diferencia cero, una o varias ventanas por PID. `cua-driver-e2e/tests/installed_app_notepad_windows_test.rs` comprueba escritura en primer plano y rechazo de combinaciones en segundo plano sin introducir la tecla suelta.
- **Conservar** `backend/workspaces/manager.py::invoke_cua_admitted` y `backend/tests/test_cua_driver_spaces.py::test_reviewed_cua_command_uses_guardian_and_lease`. Probar dos ventanas de un PID y denegación de atajo en segundo plano. Comprobar foco, contenido de ambas ventanas y ausencia de entrada física de respaldo. Registrar versión y hash del controlador realmente usado.

### [Rikinshah Open Skydive](https://github.com/Rikinshah787/open-skydive/tree/d3ef452ad0248b5a934334bb3e7adc7c4c110af5) · MIT OR Apache-2.0 · R21, R24, R29

- El manifiesto Rust y los dos archivos de licencia permiten elegir. `src/reflex.rs::region_clip` acota la región. El bucle limita duración con `MAX_SECONDS`, fragmenta la espera y consulta `interrupted` alrededor de la acción.
- **Adaptar** cancelación y caducidad a la generación de Live y al presupuesto de percepción de `backend/live/service.py`. **Descartar** disparar acciones solo por coincidencia de color o trasladar una frecuencia fija de sondeo a todos los equipos.
- Usar `test_perception_dedupe_backpressure_rates_and_no_raw_image_leak` y repetir en el producto con una ventana que se mueve durante la observación. Medir fotogramas descartados, carga y tiempo de parada. Confirmar que la revocación impide el efecto siguiente.

### [Parachuting](https://github.com/pesach/parachuting/tree/979f24f956bc1ff3a039a66e16fc63320fc5c341) · MIT · R20–R22, R35, R41

- `windows/LiveSession.cs::DescribeFrame` mantiene la descripción visual fuera del ejecutor. `AskMedia` distingue compartir una vez. `windows/CaptureSafety.cs::MaskPasswords` y `windows/LiveMedia.cs::StartLiveMedia` cubren protección y captura en Windows. Conservar los avisos de los colaboradores de Freefall si se reutiliza material.
- **Conservar** la separación de observación y herramientas de `backend/live/service.py` y `backend/live/runtime_adapter.py::execute_tool`. **Adaptar** cualquier futura ruta de píxeles al permiso de ventana y destino. Los campos `no_authorized_window_identity` e `image_sent_to_model` describen la ruta observada y requieren contraste con el tráfico real.
- Probar una vista previa con un campo protegido y una respuesta que proponga una herramienta. Comprobar redacción previa, cero efectos, caducidad del permiso puntual y ausencia de desvío a otro proveedor.

## Skydive como referencia de uso

La [presentación de Skydive](https://openai.com/index/meet-skydive/) y la [guía de uso en Mac](https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac) orientan una prueba continua en Windows. Los dos repositorios llamados Open Skydive corresponden a proyectos independientes. Las fuentes públicas no acreditan acceso de AXX a un protocolo privado.

1. Iniciar Live, describir una ventana autorizada y alternar voz y teclado conservando conversación y objetivo. Comprobar la indicación de escucha y el estado real de captura.
2. Señalar un elemento y corregir «ese, el de la derecha» mientras se reproduce la respuesta. Registrar fin audible de TTS, revisión de destino y primera acción verificada. Repetir con un asentimiento que no deba cancelar.
3. Intervenir con el ratón. Verificar cesión de control antes del siguiente efecto. Silenciar, minimizar y detener por separado, comprobando el estado de micrófono, percepción y trabajo en cada transición.
4. Reconectar después de una acción y contrastar el resultado con TaskGraph y el estado de la aplicación destino. Confirmar que las tareas completadas no se repiten.

Para R80–R82 y R85, conservar versión y hash de AXX, proveedor real, ruta de audio, recuento de muestras y fallos, p50/p95, marcas de tiempo monotónicas y grabación saneada. Falta una comparación controlada entre productos. Las pruebas enumeradas arriba son referencias para verificación y carecen de resultados de ejecución en este informe.

## Reproducción del análisis

Cada enlace de repositorio identifica el origen y el SHA solicitado. En una carpeta temporal por origen, usar Git sin checkout, obtener el SHA con `git fetch --no-tags --depth=1 --filter=blob:limit=100k origin <SHA>`, comprobar `git rev-parse FETCH_HEAD` y leer los archivos mediante `git show <SHA>:<ruta>`. En el análisis local se guardó la referencia `pinned` antes de consultar el tag de Freefall. Para repetir la comparación, ejecutar `git diff --name-only pinned v0.3.0 -- src/freefall/live/ src/freefall/audio/ clients/windows/` en ese repositorio. El filtro inicial limita las descargas. La revisión cubre los archivos citados y deja pendiente la comprobación de dependencias transitivas si se incorpora material externo.
