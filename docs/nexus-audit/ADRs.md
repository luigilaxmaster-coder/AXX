# ADRs iniciales

## ADR-001 — Reutilizar la autoridad de ejecución (propuesto)
Alternativas: adaptar CommandService→ActionExecutor; crear segundo executor; migrar todo primero. Decisión: adaptar autoridad existente para evitar duplicidad de grants, receipts, cancelación y estado UNKNOWN. Mapear handlers que evaden circuito. Rollback: apagar flag/adaptador y preservar API/receipts.

## ADR-002 — Convergencia revisada por commits (propuesto)
main 10292f1; VIE 91208d0 (+5); OMNIS ec459ef (+61), base común main. Alternativas: merge, rebase, cherry-pick, integración manual. Candidato aislado; elegir tras inspección semántica de contratos, migraciones, flags y pruebas. No merge ciego. Preservar refs/worktrees.

## ADR-003 — Autoridad por estado (propuesto)
CommandService/ActionExecutor efectúan; TaskGraph agenda; EventHub distribuye; registry cataloga; Mobile Gateway sincroniza; UI proyecta. AttentionGuardian gobierna foco, no es Guardian universal. Definir composición antes de añadir un servicio.

## ADR-004 — Compatibilidad companion (restricción vigente)
Preservar /v1, identidad TLS/device, scopes, IDs, drafts y receipts; versión Android independiente; migración aditiva y design baseline protegido.

## ADR-005 — Validar modo antes de registrar intención de despacho

Decisión aplicada en `e458b99`. TaskGraph valida el modo usando la política de `ActionExecutor` antes de tomar el lease. El ejecutor mantiene su propia validación al entrar. Un modo no disponible devuelve error de admisión y conserva el intento disponible. La prueba usa una escritura de ensayo y demuestra que el modo válido posterior verifica el artefacto con intento 1. Cambios revertibles con `git revert e458b99`, sin migración.

## ADR-006 — Reclamar una tarea con el contexto de la revisión

Decisión aplicada en `2fb5505`. La entrada HTTP pide una tarjeta al orquestador con la identidad del grafo, la tarea, el Act asignado, los parámetros y el modo normalizado. Omitir el modo al despachar usa el modo mostrado en la revisión. La tarjeta tiene una ventana de cinco minutos, como el catálogo, y no se reemplaza al repetir el ID. El orquestador espera el turno del ejecutor antes de reclamar la tarea. TaskGraph valida el contexto original de EventHub dentro de la transacción SQLite que registra el lease en el runtime con base compartida. El verificador y los diarios existentes conservan sus responsabilidades.

El alcance de la decisión termina en la admisión. La aprobación sigue siendo volátil, la disponibilidad de la herramienta se comprueba sin un grant unificado por recurso y la cancelación tras el lease requiere otro incremento. La validación de parámetros del ejecutor sigue operando por separado. Para revertir, usar `git revert 2fb5505`. El cambio no agrega migraciones ni borra recibos.

## ADR-007 — La cancelación conserva el resultado del efecto

Decisión aplicada en `12094f7`. Para tareas de Acts que despacha ActionExecutor, TaskGraph persiste la solicitud y envía una señal de cancelación al lease activo, sin esperar a que se libere el ejecutor. La respuesta en vuelo muestra `running` con `cancel_requested: true`. El nodo pasa a `cancelled` si el recibo acredita que el efecto no se intentó, a `cancelled_with_effects` si hay efecto observado, o a `unknown` si la evidencia es insuficiente. La misma decisión aplica al reabrir SQLite tras una salida de proceso. El probe escribió un solo archivo y recuperó un solo recibo. La rama mantiene el comportamiento anterior de los callbacks que no ejecuta ActionExecutor.

La migración añade columnas con valores iniciales en cero y conserva filas y recibos. Antes de volver a `1032215` o revertir `12094f7`, detener nuevos despachos en el candidato y conciliar las solicitudes pendientes. La versión anterior puede leer la base en reposo, como demostró el ensayo con copia temporal. No interpreta los nuevos campos como una orden para impedir un retry. Las señales pertenecen a la instancia propietaria de TaskGraph. La cancelación entre procesos concurrentes y la respuesta de herramientas no cooperativas siguen limitadas por sus contratos.

## ADR-008 — Vincular la escritura de Acts al catálogo y al permiso de recurso

Aplicado en `9dc0bdc` y `b702c4c`. La ruta HTTP de Acts reutiliza el contrato `axx.artifact.write` de CommandService. La aprobación fija esquema, versión de la herramienta, destino canónico, parámetros y emisión del permiso. El registro conserva los permisos existentes y asigna una identidad nueva al reemplazar o reemitir un grant. Los dos flags y el permiso del Act se leen en la transacción del lease. ActionExecutor vuelve a comprobar el destino y el adaptador al recibir el despacho. La protección nativa de creación de archivos sigue a cargo del escritor existente.

El alcance cubre el escritor de texto. Los demás adaptadores requieren un mapeo explícito de su contrato, recurso, permiso y versión. El ensayo de rollback abrió una copia migrada con el registro anterior y conservó la vista de permisos. Revertir con el candidato en reposo y preservar la columna aditiva y los diarios. Las tarjetas de aprobación son volátiles y requieren preparación vigente ante reinicio.

## ADR-009 — Custodia de recibos, readback con contexto y verificación en recuperación

Aplicado en `c8cb0d64eb25c80aa2a71ac9ab7e8be65ac28f95`. `ActionExecutor` incorpora la columna aditiva `task_owner` en `operations` y vincula cada despacho de `TaskGraphEngine` mediante `_operation_owner(node)` (hash canónico de `run_id`, `task_id`, `graph_version`, `operation_id`, `delivery_mode`, `attempt` y `action_spec`). Un comando ordinario conserva `task_owner` nulo y ningún comando ni tarea puede adoptar o reejecutar el recibo de otro propietario.

`GET /axx-api/agents/v1/runs/operation` ofrece readback acotado por `run_id`, `task_id`, `operation_id` y `require_run_context` en la misma base SQLite compartida, sin exponer parámetros ni contenido del artefacto y sin reintentar efectos. `GET /axx-api/agents/v1/runs/status` valida también `require_run_context` en transacción compartida cuando la misión pertenece a una conversación. En `runs/reconcile` y `reconcile_after_crash`, un recibo confirmado de despacho vinculado transiciona a `verifying` y exige una verificación independiente fresca (`observe_owned` en `file_artifact_writer`, `_expected_operation` y revalidación de contexto antes de completar o exponer resultado); los recibos legados sin propietario en nodos `executor_managed` y los nodos inciertos marcados `is_pure` pasan a `unknown` sin reabrir reintentos automáticos.

Rollback compatible: la migración añade solo columnas anulables (`task_owner`, `executor_delivery_mode`); `2d0afd2` lee la base migrada sin adoptar recibos de otro propietario tras conciliar estados pendientes.


## ADR-010 — Autoridad tipada en todas las familias de adaptadores y orden terminal determinista

Decisión aplicada en `af7de4f8712c23ef1d211573aff4f2d22ffc8245`. Extiende la autoridad de `G1-CAPABILITY-AUTHORITY` a todas las familias registradas en `ADAPTERS` (`files`, `browser`, `uia`, `commands`, `system_command`) mediante `CommandService.review_task_action` y `ActInferenceService.task_action_authority`, verificando catálogo habilitado, versión, destino canónico, raíces de perfil, runtime (`isolated_vm` / `browser`), autorización visual (`image_authorized`) y scope específico (`axx.computer/*` vs `axx.commands` vs `axx.commands/system_command`). `ActionExecutor` valida `_expected_contract = (tool_name, version, canonical_inputs)` justo antes de efectuar y registrar recibo, y `workspace_authority(..., include_commands=False)` mantiene intacta la huella histórica de solo-`axx.computer`. Además se corrigió la carrera de orden en `backend/agents/act_computer.py` registrando el evento terminal (`run.completed` / `run.failed` / `run.cancelled`) antes de publicar el cambio `run['state']`. Para revertir, usar `git revert af7de4f`; no modifica migraciones ni recibos previos.

## ADR-011 — Outbox transaccional, aprobaciones durables y convergencia Guardian/Budget/Tier

Decisión aplicada en `4d60cbf`, `ca84065` y `10be887`.

1. **`ConnectHTTP` sin proveedor (`backend/connect/http_api.py`)**: `/axx-api/connect/history` devuelve `runs: []` cuando `self.provider` es `None`, y las rutas exclusivas del proveedor lanzan `ValueError` uniforme (`400`) en vez de `AttributeError`.
2. **Outbox transaccional y correlación causal (`backend/agents/events.py`)**: `runtime_event_outbox` y los campos opcionales `correlation_id`, `causation_id`, `operation_id`, `task_id` y `channel` permiten comprometer estado y evento en la misma transacción `BEGIN IMMEDIATE` (con drenaje automático e idempotente en `publish_event`, `replay_sse` y `export_flight_recorder`), preservando los snapshots de lectura `BEGIN` cuando no hay filas pendientes.
3. **Aprobaciones durables (`backend/agents/task_graph.py`, `backend/agents/orchestrator.py`)**: `task_approvals` persiste tarjetas de aprobación en SQLite junto a `EvolutionHttpRuntime.task_graph` conectado al `CommandService` del host, sobreviviendo reinicios de proceso sin permitir reutilizar aprobaciones denegadas o expiradas.
4. **Convergencia Guardian / Presupuesto / Tiers (`backend/commands.py`, `backend/agents/act_inference.py`, `backend/agents/http_api.py`, `backend/server.py`)**: `AttentionGuardian` bloquea despachos `foreground` cuando el usuario está activo o bajo políticas `isolated_only`/`deny` antes de consumir intentos del ejecutor; `ActInferenceService.begin_execution` lee gasto persistido en `cost_ledger` entre reinicios y los cuatro puntos de cierre (`server.py`, `act_computer.py`, `_review_changeset`, `_run_team_pipeline`) reportan uso/coste real; `/axx-api/chat` soporta `selection_mode='tier'` delegando en `IntelligenceTierRouter` (con `REFLEX` determinista sin llamadas remotas y sin fallback silencioso a pago).
5. **Contraste `G8` (`1.AXX/scripts/phase7-ui.css`)**: cierra las 25 brechas WCAG (`light settings`, `light appearance`, `light voices`, `dark chat`) sobre `phase7-ui.css` dejando intactos los 10 artefactos protegidos de `mobile/design-baseline.json`.

## ADR-012 — Convergencia G4–G8: memoria/Sentinel, Mobile/Telegram/EventHub, modos de presupuesto/dictado, soak G7 y Axx.graphics

Decisión aplicada en `01992c9`, `6157826`, `aae10ac`, `38831ea` y `4b91a5f`.

1. **Ciclo WebGL `G8` (`1.AXX/scripts/spatial-scene.js`)**: `mountScene` registra entorno, banco de texturas, geometrías, materiales y activos GLB en `Axx.graphics` (`INITIALIZE -> ACTIVE -> DISPOSED`) e informa `webglcontextlost`, verificando 0 propietarios ni recursos activos tras `dispose()` sin modificar `mobile/design-baseline.json`.
2. **Olvido transversal y búsqueda con ámbito `G4` (`backend/session_memory.py`, `backend/agents/events.py`, `backend/sentinel.py`, `backend/memory/procedural_memory.py`, `backend/agents/registry.py`, `backend/agents/http_api.py`, `backend/server.py`)**: `forget_session` purga en cascada concesiones RAM de `SentinelService` (`forget_contexts`) y proyecciones/outbox pendiente en `EventHub` (`retire_task_contexts`) conservando diarios de efectos; `ProceduralMemory.search_recipes` consulta `AiMemoryAdapter` con fallback SQLite con ámbito, y `AgentRegistry.search_private_memory` + `/axx-api/agents/v1/profiles/memory/search` aíslan memorias por Act. Además `server.py` restringe `budget_context=` a instancias reales de `InferenceCostGate`.
3. **Conectividad `G5` (`backend/mobile/control.py`, `backend/mobile/gateway.py`, `backend/telegram/service.py`, `backend/server.py`)**: `POST /v1/media/control` reutiliza `RemoteControl.media_tap` bajo scope `input.control` y anuncia capacidad opcional `media_control` en `/v1/snapshot` sin romper compatibilidad `/v1`; `MobileGateway.emit_event` y `TelegramService.decide_operation` puentean eventos sanitizados y correlacionados a `EventHub` (`channel='mobile'|'telegram'`).
4. **Productividad y presupuesto `G6` (`backend/inference/budget.py`, `1.AXX/scripts/dictation-engine.js`)**: `InferenceCostGate.reserve` aplica las cuatro modalidades de `D-017` (`fixed_budget`, `pay_as_you_go`, `free_only`, `subscription`), y `dictation-engine.js` limpia puntuación y mayúsculas en perfiles `technical`/`conversation` dejando intactos `literal` y `code`.
5. **Estabilidad `G7` (`backend/agents/routines.py`)**: `trigger_routine` y `reconcile_on_startup` registran eventos correlacionados (`run.failed`, `task.progress`, `run.unknown`) en `EventHub` manteniendo fail-closed (`enabled=0`, `status='interrupted'`) sin reintento automático tras caída.

## ADR-013 — Runtime Cognitivo Unificado Nexus, Sistemas Competitivos, Catálogo de 54 Conectores + SDK y Evolución Visual No Protegida

Decisión aplicada sobre la rama `codex/axx-nexus-core-convergence` tras reabrir el backlog de alcance completo (`G4`–`G9`).

1. **Runtime Cognitivo Nexus (`backend/agents/nexus_runtime.py`, `backend/agents/http_api.py`)**: Compilación de intención multimodal (`dictation`, `query`, `guide`, `command`, `mission`, `automation` con prohibición estricta de despacho para dictado), resolución conservadora de entidades (`K-005`) con bloqueo ante ambigüedad en mutaciones, descubrimiento vivo de capacidades, planificación dinámica multi-herramienta sobre `TaskGraph`/`CommandService`/`CompetitiveSystems`/`Connectors`, y trazabilidad causal (`nexus_causal_edges`, `K-007`) diferenciando `observed_sequence` de `verified_effect`.
2. **Sistemas Competitivos Integrados (`backend/agents/competitive_systems.py`)**: Chronos y recuperación tras ausencia con respeto estricto al olvido por conversación (`F-031`, `K-006`), Búsqueda Universal y Knowledge Fabric con citación y grafo conservador, Meeting Intelligence con compuerta de consentimiento e incógnitas honestas, Research Engine con sanitización anti-inyección y análisis PDF, Data Intelligence para conciliación CSV/presupuestos y comparativa de cotizaciones, Document Studio generador y verificador por lectura independiente de `.md`/`.html`/`.csv`/`.pdf`/`.docx`/`.xlsx`/`.pptx`, Control Ejecutivo jerárquico, Skill Forge en cuarentena (`candidate` sin autopromoción), Time Machine CAS y Digital Twin.
3. **Catálogo de 54 Conectores y Extension SDK (`backend/connect/connectors.py`)**: Matriz integral `C-001`..`C-054` separando adaptadores locales operativos (`PDF`, `Files`, `Word/Excel/PowerPoint` OpenXML, `Obsidian`, `VS Code`, `Docker`, `Ollama`, `Telegram`), integraciones OAuth en espera de credenciales reales (`CREDENTIAL_REQUIRED` / controles SSRF sin falsificar cuentas) y entradas Apple explícitamente `UNSUPPORTED` en Windows (`C-018`..`C-020`), más SDK extensible con descubrimiento dinámico sin modificar el planificador y revocación inmediata en vuelo.
4. **Evolución Visual Apple-Inspired en Capas No Protegidas (`1.AXX/scripts/phase7-ui.css`, `magic-pen.css`, `acts-studio.css`, `code-ui.css`)**: Mejora de jerarquía, vidrio óptico, separación de profundidad, espaciado y microanimaciones con respeto a `prefers-reduced-motion` verificada mediante capturas reales antes/después, preservando al 100 % los 10 hashes protegidos de `mobile/design-baseline.json` y el avatar/tentáculos/sistema radial.
