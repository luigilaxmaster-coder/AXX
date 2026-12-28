# PROJECT DIVE — recuperación de LIVE para Skydive / Freefall

**Estado:** integración de fuente 0.39.1 en curso; la aceptación instalada y física sigue pendiente.

**Base integrada:** `3dcf546f1ff2623738a9dcc92fe68d7a19b1dc1b`, descendiente directo de `6ee1d2615470079acdd8fc3977899ddac0fedbba`. El HEAD de trabajo está en `build/dive/handoff.json`.
**Fuente de integración:** snapshot auditado de las ramas activas de Claude 0.40. Sus worktrees no se editaron.

## Objetivo y contrato de trabajo

AXX recupera su propósito de Skydive/Freefall: una interfaz LIVE que oye en streaming, identifica la intención, actúa sobre el escritorio observado y acepta parar o corregir la tarea en cualquier momento. La voz no debe esperar a que termine una misión de Acts.

- **Audio y percepción:** ASR incremental y señales de turno separadas de la decisión final; UIA/DOM primero cuando dan identidad y estado, visión cuando falta estructura o la petición requiere mirar.
- **Control:** REFLEX determinista para órdenes inmediatas. Una orden de parada/corrección tiene prioridad local y cancela la generación, el habla y la acción pendiente.
- **Intención y conversación:** Ollama Cloud es la ruta principal para R1 (tareas rápidas, conversación, herramientas) y R2 (razonamiento complejo). R3 resuelve visión y herramientas según capacidad comprobada. No se fija modelo por aparecer en `/models`.
- **Ejecución:** Guardian + ActionExecutor autorizan por alcance y verifican precondiciones y postcondiciones. Una aprobación de alcance cubre el plan delimitado; no se repite por cada clic.
- **Concurrencia:** LIVE sigue atendiendo voz mientras Acts/Spaces ejecutan. Cada Act conserva contexto, objetivo, escritorio y permiso propios; compartir el host no crea aislamiento de VM.
- **Nexus:** su automejora sigue sujeta a evaluación, autorización, versión de respaldo y rollback. No se aprende de un resultado que no haya sido verificado.

## Enrutamiento de producto

| Entrada | Ruta prevista | Límite de ejecución |
|---|---|---|
| «Abre Spotify» | REFLEX + inventario de aplicaciones | Resolver un launcher verificado; no ejecutar texto de shell libre. |
| «Baja un chin» | REFLEX + contexto de ventana | Scroll sobre la ventana observada. |
| «¿Qué estoy viendo?» | UIA, DOM o visión Ollama | Elegir una fuente que exista; la visión no inventa controles accionables. |
| «Pulsa ese botón» | Grounding + ActionExecutor | Identidad de ventana, proceso, observación y control vigentes; verificación posterior. |
| «Explícame este documento» | Ollama Cloud | Texto acotado al documento que el usuario entregó o autorizó. |
| «Diseña una pieza 3D» | Magic Pen + modelo apropiado | Mantener geometría maestra, IDs, referencias y recibos de calidad por revisión. |
| «Programa esta aplicación» | FORGE + Space | Act con espacio/estado propios y permiso acotado. |
| «Revisa el trabajo de FORGE» | SENTINEL | Verificación independiente contra el objetivo y el estado del archivo. |
| «Detente» | Control prioritario local | Cancelar trabajo activo; confirmar estado de cancelación y no reenviar una acción. |
| «No, haz otra cosa» | Cancelación + nueva intención | Marcar el objetivo viejo como cancelado y construir un plan nuevo. |

## Hallazgos de código y patrones de referencia

La lectura de repositorios sirve para extraer arquitectura y diseñar pruebas; sus números publicados no son evidencia de AXX.

| Referencia | Patrón observado | Aplicación y límite en AXX |
|---|---|---|
| [Freefall](https://github.com/walidboulanouar/freefall) | CLI y loop separan captura, reconocimiento y observación de latencia. | Mantener marcas temporales por etapa; comparar sólo definiciones y mismo hardware. |
| [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) | Audio incremental, salida parcial y rutas local/cloud separadas. | Mantener parciales para detectar intención temprana; el ASR local no autoriza ni ejecuta acciones. |
| [DeskDive](https://github.com/lymvista/DeskDive) | Motor de escritorio por un lado y autorización/verificación fuera del modelo por otro. | El modelo propone; Guardian y el executor local validan identidad, alcance y postcondición. Sus cifras son auto-reportadas y dependen del sistema. |
| [OpenSky](https://github.com/saadkamal/opensky) | Pruebas publicadas ligan tarea, modelo y condición medida. | Reportar cada caso con tarea y latencias propias; no promediar cifras de hardware ajeno con AXX. |
| [SpaceDive](https://github.com/abuzar0013/spacedive) | Accesibilidad y observación visual complementarias, con takeover de usuario. | Preferir estructura semántica y conservar una salida manual inmediata; la compatibilidad Mac no prueba Windows. |
| [OpenSkydive](https://github.com/approximatelabs/OpenSkydive) | Planeador y controlador motor operan en horizontes distintos y cortos. | Usar pasos motores acotados y cancelables. Sus pesos locales y requisitos de GPU no entran al producto AXX. |
| [CUA](https://github.com/trycua/cua) | Driver/daemon de captura e input separados del agente que decide. | Mantener el adaptador de escritorio debajo del planner. Un Space lógico de AXX no se describe como sandbox CUA. |
| [Microsoft UFO](https://github.com/microsoft/UFO) | Observación de GUI/API y orquestación asíncrona de tareas. | Mantener contratos de herramienta tipados, dependencias explícitas y tareas recuperables. |
| [LiveKit Agents](https://github.com/livekit/agents) | STT, detección de turno, LLM y TTS son componentes medibles y reemplazables. | Medir ASR parcial, decisión, primera voz y barge-in por separado; AXX conserva su runtime actual. |
| [Laya](https://github.com/NandhaKishorM/laya) | Decisiones tipadas con abstención y salida estructurada; no reemplaza una acción verificada. | El adaptador AXX `/v1/systemone` es asesor opcional, acotado y fail-open. El benchmark y la tarjeta de Laya son de sus autores, no una aceptación de español dominicano en AXX. |

## Mapa del código integrado

- `backend/live/service.py`: sesiones LIVE, ASR/turnos, coordinación, ejecución concurrente, cancelación y snapshots de métricas.
- `backend/live/protocol.py`: clasificación de intención/interrupción y `LatencyRecorder`; percentiles p50/p95/p99 con muestras acotadas.
- `backend/actions/fast_path.py`: REFLEX de cero inferencias para órdenes deterministas.
- `backend/actions/windows_automation.py`, `uia_resident_pool.py` y workers `.ps1`: observación, grounding, UIA residente de lectura y operaciones UIA con identidad de proceso/ventana.
- `backend/actions/windows_system.py`: adaptadores de inventario/estado de Windows incorporados desde la rama activa de sistema.
- `backend/actions/executor.py`, `permission_broker.py` y `verification_engine.py`: autorización, deduplicación, recibos y verificación fuera del modelo.
- `backend/inference/systemone.py` y `backend/live/unified.py`: Laya opcional y selección R0–R3. Laya no descarga pesos ni sustituye REFLEX.
- `backend/actions/local_motor.py`: movimientos motores locales separados del razonamiento de alto nivel.

### Deltas de esta recuperación

1. Se reconciliaron los cambios de sistema y apps de los dos worktrees activos de Claude mediante snapshot y resolución explícita de conflictos. Las listas permitidas UIA quedaron unidas; el pool residente conserva sólo lecturas permitidas, y la ejecución con efecto pasa por el worker/executor correspondiente.
2. Se corrigió el dictado literal con negación: «escribe no apagues la computadora» llega como texto, mientras «no apagues la computadora» sin verbo de dictado no se convierte en orden ejecutable.
3. Los runners de arena eligen proveedor por GET `/models`. `--catalog-only` ya no manda el prompt de prueba «OK» a `/chat/completions`.
4. El agregador de arena conserva `domain` en filas de error y distingue `BLOCKED_PROVIDER_AUTH` de una respuesta incorrecta del modelo.
5. `bench_native_live.py` produce p50/p95/p99 para ambos caminos y etiqueta el benchmark como source/fixture.

## Evidencia disponible

| Evidencia | Resultado | Qué demuestra |
|---|---|---|
| LIVE/desktop y controles del sistema, batería focalizada | 128 tests y 1.724 subtests PASS | Contratos fuente, fixtures, concurrencia/cancelación de prueba. No instala AXX ni prueba un micrófono real. |
| Arena Ollama Cloud, GET catálogo | HTTP 200; 30 modelos y 5 candidatos conocidos | Descubrimiento del catálogo. No acredita que chat esté autorizado. |
| Arena Ollama Cloud, chat Kimi K2.7 | Las 3 solicitudes recibieron HTTP 401 | Bloqueo de autenticación; cero casos evaluados, cero tokens reportados. No es fallo de calidad del modelo. |
| `build/dive/native-live-benchmark/BENCH_NATIVE_LIVE.json` | PASS, 30 ejecuciones × 12 escenarios; 7/7 checks de robustez | Camino local/fixture. Ejemplo `open_app` Hybrid p50/p95/p99 15.078/17.949/23.851 ms. Con 30 muestras, p99 es el máximo muestral. |
| `build/dive/companion-validation.json` | PASS: contrato 16, backend 156 (1 skip), navegador 90 y selector de archivos 8 | Recibo Companion ligado a los hashes de entrada de esta fuente. No certifica instalación Android ni teléfono físico. |
| Pruebas físicas, instalación y publicación | No ejecutadas | No se declara aceptación, cumplimiento de objetivos de latencia, ni release. |

Los objetivos `<100 ms` feedback, `<50 ms` REFLEX, `<150 ms` barge-in, `<500 ms` acción simple y `<1.5 s` primera voz requieren instrumentación y recorrido físico end-to-end; no se infieren de `handle_text`, el parser o el transporte falso.

## Gates y continuidad

- AXX Cloud principal y reserva AX Connect 30 % se mantienen; no hay compras automáticas. El benchmark de chat quedó bloqueado por HTTP 401; no se cambió la matriz de modelos.
- Defender debe permanecer activo. Revalidar su estado y revisar amenazas activas justo antes de construir/instalar; una consulta local no resuelve un veredicto externo previo.
- El recibo Companion final pasa sobre esta fuente; regenerarlo si cambia uno de sus inputs. Los assets Android y su aceptación física se mantienen independientes.
- Construir y validar el instalador sólo después de Companion, revisión de seguridad y pruebas nativas aplicables. No instalar/publicar con evidencia faltante ni atribuir una aceptación física.
- El worktree antiguo de Skyline y el checkout raíz sucio permanecen preservados. Su trabajo local se inventaría en el handoff; no se copia ni se sobrescribe sin cotejo de archivos y revisión visual.
- Continuación exacta y checkpoint: [`DIVE-CLAUDIA-HANDOFF.md`](DIVE-CLAUDIA-HANDOFF.md).
