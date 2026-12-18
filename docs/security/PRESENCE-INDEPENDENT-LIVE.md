# Auditoría independiente de LIVE

Base revisada `4861d2b3d01c5aa9555cf945c6e6e1d750119186`. Trabajo aislado en `codex/presence-independent-audit`. Las modificaciones activas de MOSS y `native-voice.js` del checkout de convergencia quedaron fuera de esta intervención.

## Resultado verificado

Se corrigieron carreras de cancelación, recepción de controles y salida WebSocket sobre las autoridades actuales de AXX. No se incorporó otro ASR, ejecutor, broker ni sistema de preferencias.

La suite integrada de fuente terminó con **80 pruebas y 44 subpruebas aprobadas** en 11,71 segundos. Incluye Freefall, perfiles, autoridad independiente y diez pruebas nuevas de LIVE. `git diff --check` de los archivos modificados pasó. Estas pruebas usan transcripción y acciones inertes, SQLite temporal y WebSockets reales sobre loopback. No abren aplicaciones ni usan micrófono, nube o binarios AXX.

```powershell
python -m pytest backend/tests/test_freefall_live.py backend/tests/test_presence_independent_live.py backend/tests/test_presence_profiles.py backend/tests/test_presence_independent_authority.py -q --tb=short
```

Los registros están en `build/presence-independent/live-before.log`, `live-transport-before.log`, `live-egress-before.log` y `live-after.log`. Son evidencia local de esta revisión y no sustituyen recibos instalados.

## Defectos reproducidos y correcciones

| Hallazgo | Reproducción independiente | Corrección |
| --- | --- | --- |
| Una orden ASR anterior podía ejecutarse después de pausar y reanudar | Se retuvo un resultado ASR, se pausó/reanudó y se liberó la respuesta antigua. El ejecutor inerte recibió la orden sobre la base | Pausa e interrupción descartan la locución y cancelan el request. El callback también comprueba la generación vigente de la sesión. Un turno nuevo sigue funcionando |
| El botón Interrumpir permitía el mismo replay ASR | La transcripción retornó después de la interrupción manual y produjo una acción | El botón invalida ASR y locución, además de preparaciones y operaciones pendientes |
| Pausar no solicitaba cancelar una operación activa | Un ejecutor inerte quedó retenido y el callback de cancelación nunca se llamó | Pausa solicita cancelación. Si el efecto ya ocurrió y llega un recibo verificado tardío, se conserva sin emitir voz sobre la pausa. Una cancelación sin confirmar permanece identificada |
| Eventos TTS antiguos alteraban una respuesta nueva | `tts.played` antiguo contaminaba memoria y `tts.done`/`tts.error` antiguos limpiaban la nueva voz | Se valida `tts_generation` dentro del lock que modifica reproducción/memoria. Los eventos obsoletos se ignoran |
| Una acción tipada bloqueaba su propio canal de interrupción | Un `turn.text` por WebSocket quedó esperando al host. El siguiente `barge_in.manual` del mismo socket no llegó al servicio | Una cola FIFO de hasta ocho controles que pueden esperar a CommandService permite seguir leyendo audio, ping, pausa, cancelación y Stop |
| Un escritor lento bloqueaba otras sesiones | Se bloqueó la escritura de un socket después del handshake. Un segundo socket no respondió a ping en 500 ms | El emisor encola hasta 32 frames. Un escritor dedicado realiza la E/S. El lock global de LIVE deja de esperar la escritura de red |
| La pérdida de transporte podía permitir un despacho ya preparado | Se desconectó el emisor durante `transcript_final`, `action_preparing` y `action_started` | Las generaciones se contrastan antes de admitir y despachar. El cierre cancela la operación registrada. Las tres posiciones de fallo se prueban sin efectos |
| El gobernador de iniciativa carecía de autorización efectiva | La propuesta decía estar autorizada para Chrome, mientras el resolver devolvía otra app | El puente de servicio resuelve REFLEX con el catálogo real y evalúa el efecto derivado mediante el broker. Las sugerencias conservan su política I0–I4. Evaluar no ejecuta ni consume una concesión |

Los cuatro casos originales reprodujeron siete fallos contando subpruebas sobre la base. El bloqueo de controles y el bloqueo de salida se reprodujeron por separado antes de corregirse. Todos esos casos pasan con los cambios actuales.

## Concurrencia y cierre

- `handle_control`, `handle_text` y el receptor de fragmentos aceptan un token interno de generación y un evento interno de cierre. Se comprueban bajo el lock que inicia el turno. No se agregaron campos de autorización a los mensajes JSON del cliente.
- Los controles tipados conservan FIFO. Los controles urgentes siguen entrando por el lector. Una pausa, interrupción, reconexión o cierre invalida el trabajo encolado de la generación anterior.
- La cola de salida mantiene el orden de frames, incluyendo ping/pong y cierre. Saturarse cierra y desadjunta el socket. No elimina silenciosamente un recibo para mantener abierta una conexión saturada.
- El cierre despierta las lecturas/escrituras con `socket.shutdown`. No se establece un timeout compartido que pueda corromper el lector con buffer.
- El cierre normal concede hasta 100 ms para vaciar el cierre WebSocket. No espera indefinidamente a un receptor lento.
- La prueba de saturación verifica que otra sesión continúa respondiendo. La prueba de Stop verifica que los controles pendientes no producen efectos.
- La locución que inicia un barge-in adopta la generación creada por su propia interrupción. Las cancelaciones posteriores invalidan sus callbacks.

La prueba histórica de backchannel esperaba el primer evento de clasificación y leía inmediatamente eventos posteriores del mismo callback. Esa lectura tenía una carrera. Ahora espera `tts_resume` y conserva todas las comprobaciones de clasificación, continuidad y efectos verificados.

## Arquitectura y rendimiento pendientes de aceptación

| Área | Hecho observado | Siguiente comprobación concreta |
| --- | --- | --- |
| ASR incremental | El runtime declara `incremental_redecode_single_warm_worker`. Cada parcial vuelve a decodificar el prefijo acumulado. El worker LIVE tiene concurrencia uno | Medir audio procesado por segundo y cola ASR con locuciones largas y varias sesiones. Comparar ventanas acotadas y prefijo estable antes de cambiar el algoritmo |
| Framing WebSocket | `_read_message` conservaba fragmentos dentro de una llamada. Un ping intercalado devolvía el control sin conservar esos fragmentos para la llamada siguiente | Corregido en la continuación: el estado de framing persiste entre llamadas y el límite de tamaño se acumula entre controles. `test_presence_independent_framing.py` reproduce el cierre 1002 y verifica el arreglo |
| Espera ASR (resuelto) | `_cancel_asr` invalidaba la entrega y solicita cancelación por ID, pero un trabajo ya encolado en el executor único gastaba una decodificación completa | Corregido en la continuación: el trabajo comprueba bajo el lock del servicio que su request siga vigente antes de llamar al motor; si no, reporta `CANCELLED` sin decodificar. El precalentamiento al iniciar audio y el mantenimiento durante la escucha evitan el arranque en frío |
| Persistencia | `_emit` conserva escritura JSONL y SQLite síncrona bajo el lock de servicio. Se eliminó la espera de red de ese camino | Instrumentar tiempo de persistencia y del lock con varias sesiones y almacenamiento ocupado, manteniendo auditoría y orden durable |
| AEC y atención | La declaración del cliente activa o degrada el barge-in automático. Una preferencia de captura no acredita supresión acústica efectiva ni identidad del hablante | Medir voz humana superpuesta, altavoces, auriculares, audio de terceros, eco residual, falsos cortes y falsas acciones. Sin resultado físico esta dimensión permanece pendiente |
| TTS | La generación explícita queda protegida. Se tolera omisión legacy del campo para conservar compatibilidad. El frontend tiene un callback de error global cuya procedencia antigua no puede deducirse retroactivamente | Mantener generación en los callbacks por reproducción y comprobar el lector seleccionado en WebView2 con cancelaciones consecutivas |
| Dive y grounding | `ground` puede presentar una coordenada de contexto cliente como `FOUND`. Eso no acredita una observación actual del control ni un permiso de clic | Verificar UIA/observación, PID/HWND, origen, revisión, DPI y validación final de CommandService antes de asociar ese estado a aceptación de acción |
| Framing WebSocket | `_read_message` conserva fragmentos dentro de una llamada. Un ping intercalado devuelve el control sin conservar esos fragmentos para la llamada siguiente | Probar control intercalado en mensajes fragmentados y corregir la máquina de framing en una intervención separada |

La revisión de persistencia y la de framing eran hallazgos estáticos. El de framing se reprodujo y corrigió en la continuación; no se les asigna un resultado de explotación ni una medición que no se realizó.

## Latencia histórica disponible

Se leyó el recibo existente `build/presence-0.36.0-live/PRESENCE_LIVE_E2E.json` del checkout de convergencia. Describe una instalación anterior con voz sintética y no incluye los cambios de esta auditoría.

| Métrica del recibo histórico | n | Mediana | Máximo | Límite de interpretación |
| --- | --- | --- | --- | --- |
| ASR final | 3 | 844 ms | 922 ms | Muestra insuficiente para aceptación p95 |
| ASR parcial | 6 | 820,5 ms | 875 ms | Muestra insuficiente para aceptación p95 |
| Primer parcial desde voz | 3 | 1.754 ms | 1.817 ms | Muestra insuficiente y fixture sintético |
| Acción simple verificada | 2 | 1.812,5 ms | 3.453 ms | Muestra insuficiente y aperturas concretas |
| Ingesta de frame | 393 | 0 ms | 1.671 ms | La mediana cuantizada no excluye bloqueos largos |

No se presenta el tiempo de las pruebas unitarias como latencia del producto. La aceptación final debe comparar baseline y candidata en el mismo equipo, voz, modelo, perfil y carga, con timestamps desde captura hasta efecto/voz audible. Debe separar cold/warm, cola, decode, VAD, preparación, admisión, efecto y reproducción.

## Trazabilidad y límites de entrega

Estos cambios aportan pruebas de fuente y de transporte para R10–R17, R24, R29, R32–R36 y R81. No elevan por sí solos las filas que exigen `NATIVE_UI`, `INSTALLED_RUNTIME`, `PHYSICAL_HUMAN` o dispositivo físico.

No se realizó build, instalación, relanzamiento ni aceptación nativa durante esta auditoría de LIVE. La investigación Bearfoos y la revisión final integrada condicionan esos pasos conforme a la instrucción del propietario. Los datos, credenciales y modelos reales quedaron fuera de las pruebas. No se consumió Ollama Cloud ni AX Connect.
