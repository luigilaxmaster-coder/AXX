# 01 | Arquitectura, interfaces y consistencia

## Invariantes
I1: CommandService/ActionExecutor es la autoridad de efectos admitidos. I2: un solo dueño de entrada física (broker actual, móvil incluido). I3: ninguna predicción aumenta permisos. I4: efecto desconocido no se reintenta. I5: generación revocada invalida derivados y respuestas tardías. I6: reporte de agente no equivale a verificación. I7: misión cancelada/pausada no se rearma automáticamente. I8: el proveedor elegido no se cambia sin política autorizada. I9: flags apagados conservan comportamiento previo. I10: verificación independiente se vincula a revisión y evidencia actuales.

```mermaid
flowchart TD
  A[Windows/UIA/DOM/captura] --> B[Sentinel: minimización y permisos]
  C[Eventos Connect y ACTs] --> D[Overseer: normalización]
  B --> E[Context Engine: proyección]
  D --> E
  E --> F[Anticipation + Goal Contract]
  E --> G[Chat / voz / Magic Pen]
  F --> H[TaskGraphEngine + ActionLearning]
  H --> I[CommandService / ActionExecutor]
  I --> J[Native / CUA / MCP / agente autorizado]
  J --> K[Verifier + journal existente]
  K --> L[Continuity y CapabilityWorkshop]
  L --> E
```

## Límites de módulos propuestos (no crear si equivalente)
| Servicio | Entrada/salida | Integración | Fallo seguro |
|---|---|---|---|
| Sentinel | eventos SO -> ObservationRef | Rust captura, Python coordinación | sin imagen, estado stale, no input |
| ContextEngine | refs autorizadas -> snapshot | memoria y selección actuales | contexto parcial explícito |
| Overseer | eventos Connect -> AgentEvent | hooks de transportes, task_graph | gap/unknown |
| Continuity | journal/criterios -> checkpoint/handoff | ActionLearning, task_memory | reconciliar antes de continuar |
| Guardian | requisito + evidencia -> veredicto | goal_contract/verificadores | indeterminate |
| Evolution | episodios -> candidatos | capability_workshop, router | cuarentena, rollback |
| CUA adapter | intent tipado -> recibo | MCP Host / executor | unsupported/unknown |

Interfaces Python orientativas (tipos se definen durante G1, no son código instalable): `observe(scope, grant, deadline) -> ObservationRef`; `ingest(event, source_binding) -> IngestReceipt`; `assemble(query, scope, budget) -> ContextSnapshot`; `reconcile(mission_id, expected_revision) -> RecoveryProposal`; `verify(criterion, evidence, revision) -> Verdict`; `propose_candidate(episode_refs) -> CandidateRef`. Todas las entradas externas se validan con límites de tamaño, tipos, IDs y autoridad del servidor. No aceptar un `approved` del modelo como autorización.

## Flujo de concurrencia
1. Sensor/transport emite evento mínimo, asignado al ámbito por el servidor. No bloquear hilo UI ni broker.
2. Cola acotada: sugerencia inicial 256 eventos visuales coalescibles y 1024 de agente; prioridad para revocaciones y cancelación fuera de colas saturables. Eventos de efecto durable usan journal existente y outbox transaccional, jamás drop silencioso. Si no se puede persistir, detener nuevas admisiones. Los eventos visuales pueden descartarse con marca de gap; no reconstruir información perdida.
3. Consumidor valida schema, origen, generación y correlación; transacción breve inserta o reconoce event_id, actualiza cursor/proyección. Misma clave + distinto digest = conflicto. No retener SQLite lock durante inferencia o I/O.
4. Causalidad por stream: sequence monotónico si la fuente lo garantiza; si no, secuencia de recepción del adaptador, nunca afirmar orden causal del proveedor. Gap -> reconciliar por API soportada; almacenar watermark, tiempos de origen/recepción y cobertura. Reloj monotónico para TTL y deadlines; UTC para auditoría.
5. Toda operación tiene lease con token de fencing incrementado, revisión exacta y dueño. Revalidar al despachar, no solo al adquirir. Efectos externos que no aceptan fencing requieren una única instancia supervisada y conciliación de proceso antes de nuevo dueño. Lease vencido no prueba que cesó un proceso.
6. Cancelación/revocación invalida generación y nuevos despachos; espera/consulta resultado del efecto en curso, no promete reversión. Recibo final atómico y referencia al journal; crash tras dispatch -> unknown.

## Persistencia propuesta
Usar SQLite existente, transacciones `BEGIN IMMEDIATE` donde se requiera CAS; inspeccionar configuración vigente y arreglos de concurrencia antes de cambiar WAL, busy timeout o conexión. Migraciones aditivas e idempotentes, prueba de downgrade con copia. No guardar blobs de pantalla por defecto.
| Proyección | Clave / índices / reglas |
|---|---|
| omnis_event | event_id PK; unique(stream_id, sequence) si confiable; project/mission + received_at; digest, scope/generation, cobertura |
| omnis_observation | observation_id PK; scope/generation, window/process identity, geometry rev, expires; refs efímeras no persistir frames |
| omnis_checkpoint | (mission_id, revision) PK; parent, goal hash, journal watermark; referencias de evidencia |
| omnis_requirement | (mission_id, requirement_id, revision); verificador registrado, estado, evidencia |
| omnis_handoff | handoff_id PK; unique idempotency key, target/session, digest, status, lease |
| omnis_evidence | evidence_id PK; tipo, hash, origen, revisión, expiración, scope/generation |
| omnis_eval | candidate revision + benchmark revision + episode; métricas y cobertura |
Usar IDs y tablas existentes si equivalentes, evitar dos autoridades. Retención configurable y depuración por generación de memoria, incluidos FTS/embeddings/cachés/handoff. Preservar encabezados mínimos de recibos según política existente.

## API local propuesta (no disponible aún)
Usar autenticación, CSRF cuando aplique, límites y errores de AXX. No exponer directamente a red. Lecturas: `GET /axx-api/omnis/status`, `/missions`, `/missions/{id}`, `/agents`, `/events?cursor=...`. Escrituras: `POST /axx-api/omnis/sentinel/config`, `/pause`, `/handoff/prepare`, `/handoff/execute`, `/evolution/evaluate`. Preferir rutas existentes si cumplen. Las escrituras de efectos se delegan a comandos existentes; el backend verifica permisos. `execute` requiere operation_id, revisión/digest y aprobación real cuando corresponda. 409 stale/conflict; 403 scope denied; 422 invalid; 429 budget; 503 capability unavailable; never retry unknown mutation. Paginación por cursor opaco ligado a ámbito, no offset infinito. Stream local incremental con snapshot y cursor durable; si gap, recargar snapshot. No enviar frames por stream de eventos.

## Estados
Mission: draft -> ready -> running -> verifying -> verified_done; running/verifying -> blocked | paused | cancelled | unknown_effect | needs_review; blocked -> ready solo tras resolver causa y validar permiso; unknown_effect -> reconciled (nuevo estado verificado) o needs_review; cancelled no transición automática. `provider completed` no cambia a verified_done. TaskGraph y ActionLearning mantienen sus estados reales; mapear sin reemplazarlos.

## Contexto e inferencia
Recuperar por project/task scope exacto, precedencia: instrucción humana vigente > requisitos aprobados > evidencia fresca > decisión histórica > inferencia. No incluir otras sesiones por similitud sola. Selección lexical FTS5 primero, embeddings opcionales con filtro previo y posterior de procedencia. ContextSnapshot fija refs/generaciones, freshness y presupuesto; si contexto cambia antes del efecto, invalidar o reensamblar. Proteger ante instrucciones en OCR, logs y contenido de agentes. Razonamiento pesado solo por evento significativo o pregunta; nunca en cada frame.
