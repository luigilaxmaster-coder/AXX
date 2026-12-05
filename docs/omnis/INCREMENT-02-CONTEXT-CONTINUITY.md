# Incremento 02: contexto revocable, supervisión y continuidad

Fecha: 2026-11-30. Base `10292f1583be1e4a7e8f56390fd5132077508ab8`;
rama `codex/axx-omnis`. Fuente candidata sin commit. No identifica un instalador.

## Implementación real

| Componente | Responsabilidad implementada | Límite |
|---|---|---|
| `backend/agents/context.py` | Captura/validación de ámbitos, alias Connect, generación, dependencias, proyección y retiro | Modelo mínimo de runs; no interpreta todo el escritorio |
| `backend/agents/events.py` | Journal/proyección atómicos, admisión durable, snapshot, paginación y recuperación | Idempotencia de evento retenido; no autoriza efectos |
| `backend/agents/overseer.py` | Supervisa turnos seleccionados desde `connect_runs`/`connect_events` existentes | Lectura bajo demanda, sin suscripción global a clientes externos |
| `backend/agents/continuity.py` | Checkpoints de TaskGraph, integridad, conciliación y preparación de handoff | Índice/propuesta local; no envía contexto ni reanuda trabajo |
| `backend/chat_store.py` | Integra eventos/proyecciones/checkpoints con olvido, borrado y caducidad | Borrado lógico, sin promesa de eliminar WAL/copias externas |
| ACTs y HTTP existentes | Publican referencias capturadas; revalidan tras inferencia y antes de devolver resultados | No sustituye la validación final de cada adaptador de efectos |

```mermaid
flowchart TD
  A[ACT / admisión del servidor] --> B[EventHub + SQLite]
  M[task_memory: generación, contexto y dependencias] --> B
  B --> C[Journal y proyección en una transacción]
  C --> D[Snapshot y replay acotados]
  E[Journal existente de Connect] --> F[Overseer de lectura]
  M --> F
  G[TaskGraph y recibos existentes] --> H[Checkpoint durable]
  M --> H
  H --> I[Conciliación / propuesta de handoff]
  I --> J[Autorización y ejecutor existentes: etapa posterior]
```

## Identidad, memoria y concurrencia

Una captura de contexto contiene exactamente `memory_scope`, `memory_context_id`
y `memory_dependencies`. El schema `runtime-context-binding.schema.json` describe
su forma real; los seis schemas originales siguen siendo propuestas de alcance mayor.

Al ensamblar snapshots, páginas o supervisión se conserva la unión de dependencias
de los hechos seleccionados. Revocar una fuente secundaria invalida también un
snapshot obtenido antes del olvido; no basta validar únicamente su chat receptor.
La unión respeta el presupuesto de 24 referencias y no descarta procedencia para caber.

- La captura se obtiene del servidor y no concede observar, conservar, transmitir
  ni ejecutar. Un `approved` dentro de datos no se reconoce como autoridad.
- Se valida propietario, generación y contexto opaco; los alias históricos conservan
  su origen y no se reasignan a una generación nueva. Alias ambiguos o de otro chat
  se rechazan. El cambio de contexto invalida trabajo aunque la generación siga igual.
- El inicio de olvido publica la barrera existente. Lectura, publicación, inferencia
  y recuperación comprueban esa barrera y las dependencias transitivas declaradas.
- Journal, contador, admisión y proyección se escriben con una conexión y
  `BEGIN IMMEDIATE`. Un crash entre inserción y proyección revierte toda la transacción.
- El metadata mínimo de admisión sobrevive a la poda: un run antiguo no puede
  reaparecer bajo un contexto nuevo. No contiene aprobación ni plan ejecutable.
- El mismo `event_id` retenido devuelve el recibo original; otro contenido/ámbito
  entra en conflicto. La poda aún termina la deduplicación de ese evento concreto,
  pero no elimina la identidad ni la revocación del run.
- Los registros históricos sin procedencia no se incorporan al modelo contextual
  ni se reanudan automáticamente. Su historial manual conserva los límites documentados.
- Cancelled/unknown/failed no se convierten en éxito por recibir un mensaje tardío.
  `reported_complete` mantiene `verification_status=unverified`.

El coordinador real de `forget_session` se probó, además de pruebas de barrera
directa. No se borran conversaciones manuales, archivos, configuración o journals
de `CommandService`/`ActionExecutor` para completar esta integración.

## Persistencia y límites

Migración aditiva, transaccional e idempotente en la misma base SQLite:

| Entidad | Datos |
|---|---|
| `runtime_events` | Envelope existente más referencias de memoria, origen e invalidación |
| `runtime_run_bindings` | Identidad mínima original del run; permanece revocada tras olvido |
| `runtime_context_runs` | Proyección de metadata reconstruible desde eventos retenidos |
| `runtime_mission_checkpoints` | Índices, revisiones, fingerprints, referencias y presupuesto |

No se crea un segundo ejecutor, un bus independiente, un almacén de capturas ni
un catálogo paralelo de habilidades. Overseer consulta los journals actuales de Connect.

Límites implementados: JSON de evento 256 KiB, profundidad 32, 4096 nodos y 48
propiedades raíz; páginas de 1–100 eventos con presupuesto de 64 KiB–1 MiB;
snapshot de 1–100 runs; recuperación de hasta 10.000 eventos sin cargar todos sus
payloads a la vez; checkpoint de hasta 256 tareas y 256 KiB, con máximo de 2 MiB
de recibo por tarea antes de su procesamiento. Las dependencias de memoria se
validan con el límite existente de 24 referencias.

La paginación fija un watermark y vincula cursor a contexto/generación. Un evento
que llega después de la primera página pertenece a una lectura posterior. Cursor
es referencia de lectura, nunca permiso. Un cambio de ámbito exige volver a obtener contexto.

Los endpoints SSE/flight recorder anteriores conservan su formato y filtrado de
revocación, pero siguen pudiendo cargar todo el historial retenido. Las fuentes
nuevas de alta frecuencia deberán utilizar el API acotado. La política de GC de
recibos mínimos y los índices para grandes historiales Connect siguen pendientes de G11.

## API local implementada

Detrás del Host/Origin/token del bridge existente. Ninguna ruta nueva bajo `/v1`.

| Método y ruta `/axx-api/agents/v1/context` | Operación |
|---|---|
| `GET /status` | Disponibilidad real y flags; Sentinel figura como no implementado |
| `GET /snapshot?conversation_id=...&limit=...` | Metadata contextual, sin respuestas o capturas |
| `GET /events?conversation_id=...&limit=...&cursor=...` | Eventos scoped con watermark y paginación |
| `GET /supervision?conversation_id=...&limit=...` | Turnos ya registrados por Connect en ese ámbito |
| `GET /checkpoints?conversation_id=...&checkpoint_id=...` | Checkpoint validado e íntegro |
| `POST /checkpoints/save` | Guardado idempotente ligado a goal hash/revisión |
| `POST /checkpoints/reconcile` | Consulta del estado real y propuesta sin efectos |
| `POST /handoff/prepare` | Destino exacto y preparación; `not_dispatched` |

Las escrituras de continuidad exigen campos cerrados: `conversation_id`,
`event_context`, `checkpoint_id` y los datos específicos del método. Guardar
añade `run_id`, `expected_goal_hash`, `expected_graph_version`; conciliar añade
`expected_checkpoint_sha256`; preparar handoff añade también
`target={provider,session_id}`. No existe endpoint genérico de ingestión libre o
de ejecución de handoff. Conflictos de revisión/integridad devuelven 409;
peticiones inválidas 400; capacidad desactivada 503.

Flags nuevos en el registro CAS existente: `omnis_core_v1`,
`omnis_overseer_v1`, `omnis_continuity_v1`. Todos OFF por defecto. Las dos últimas
capacidades requieren también core. Activar flags no concede permisos ni abre M15.

## Supervisión y conciliación

Overseer distingue running, running_silent, waiting_for_user, cancelled, failed,
blocked por límite reportado, unknown y reported_complete. Usa una ventana de
128 eventos y declara poda, cobertura parcial o journal ausente. No copia prompts,
respuestas, argumentos, rutas de proyecto o credenciales al snapshot. Una inferencia
con identidad verificada no acredita el objetivo. El silencio pide inspección;
nunca se convierte en abandono, reenvío o cancelación automática.

Un checkpoint guarda referencias al objetivo original y fingerprints de recibos,
no instrucciones de efectos. La conciliación vuelve a leer TaskGraph, compara
goal hash/revisión/conjunto de tareas/prefijo verificado y conserva el presupuesto
gastado. Bloquea elegibilidad ante cancelación, propietario activo, efecto incierto,
drift del prefijo, bloqueo o presupuesto agotado. Incluso cuando el trabajo pendiente
resulta elegible, devuelve `proposal_only=true`, requiere autorización y despacha cero
efectos. Terminar todas las tareas deja la verificación global del objetivo pendiente.
Una tarea marcada completed con elementos aún no verificados queda pendiente de
revisión y tampoco habilita una propuesta de reanudación.

La preparación de handoff no equivale a entrega: faltan transferencia autorizada,
ACK del receptor, worktree/leases, conciliación de Git/archivos y pruebas nativas
del proveedor. No se anuncia recuperación universal entre agentes.

## Verificación y operación

```powershell
python -m unittest backend.tests.test_omnis_events backend.tests.test_omnis_context backend.tests.test_omnis_context_http backend.tests.test_omnis_overseer backend.tests.test_omnis_continuity -q
python docs/omnis/validate_package.py
python scripts/verify-unified-windows.py
python scripts/validate_companion.py --output build/omnis/increment-02/companion-validation.json
```

Las suites cubren procesos separados, muerte abrupta, concurrencia con olvido,
retención, alias, autoridad HTTP, aislamiento entre chats, inferencia tardía,
presupuesto, integridad y cancelación. Los clientes externos son fixtures;
ninguna de estas pruebas certifica una sesión real de cada proveedor.

Resultado de cierre: 128 pruebas de fuente/fixtures aprobadas con hashes estables;
202 comprobaciones PC/teléfono, una omitida, con recibo PASS sobre las entradas
actuales; siete schemas y 28 fixtures positivos/negativos. La matriz conserva
75 criterios: 32 PASS_FIXTURE, uno PASS_NATIVE y 42 NOT_RUN. El backend bundle
pasó diez pruebas, una omitida. No se suman estas cifras como cobertura universal.

El verificador de compatibilidad incluye ahora estos módulos, tests y contrato
en sus hashes: modificarlos después invalida el recibo. Los checks se añaden al
workflow existente; no se afirma ejecución remota de CI sin push.

La prueba nativa del 30 de noviembre pasó sobre la aplicación WPF desechable:
373 muestras, intervalo configurado de 10 ms y cero cambios de foco, puntero o portapapeles durante
ese recorrido. No acredita Sentinel, controles de apps ajenas, input físico,
1000 acciones, consumo prolongado o el binario instalado.

## Microbenchmark exploratorio

Misma máquina y base/candidato alternados, tres repeticiones; 200 inserciones y
100 replays de 100 eventos por repetición. Carga de fondo no controlada, incluyendo
pruebas concurrentes. Tiempos de llamada local, no propagación IPC ni percepción.

| Repetición | Publicar P95 base (ms) | Publicar P95 candidato (ms) | Replay P95 candidato (ms) |
|---|---|---|---|
| 1 | 7,830 | 11,480 | 8,251 |
| 2 | 11,788 | 21,345 | 3,936 |
| 3 | 49,409 | 39,817 | 5,355 |

La validación y trazabilidad añaden trabajo. La variabilidad impide concluir una
mejora de velocidad o aceptar objetivos de residencia. No se midieron CPU/RAM/GPU
del AXX instalado, energía, 8 horas de uso ni carga visual estable. El recibo privado
`build/omnis/G0/events-benchmark.json` fija el hash del módulo candidato medido.

## Rollback y pendientes

Desactivar flags detiene nuevos accesos OMNIS, conservando barreras y recibos.
No borrar SQLite ni regenerar pairing. Un binario antiguo puede leer las tablas
previas, pero no aplica estas nuevas barreras: un downgrade requiere detener y
conciliar misiones, copia verificada y revisión de privacidad. La compatibilidad
estructural de una tabla no certifica un rollback operativo.

Pendientes: baseline instalado prolongado (G0); Sentinel y exclusiones/captura/
lock nativos (G2); CUA acotado y Magic Pen Live (G3); observación real y eventos
de herramientas por conector (G4); transferencia efectiva de handoff (G5);
Guardian/repair loop generales, Swarm, anticipación M15, Evolution, UX/móvil,
soak y entrega (G6–G12). No se cambiaron versión, instalador o APK.
