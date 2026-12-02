# AXX — Especificación de integración funcional y flujogramas

**Base de código revisada:** `codex/axx-omnis`, commit `ab66e112da987a6182770797be862b766a550b27` (Windows fuente 0.23.16). **Destino:** Antigravity / Codex. **Naturaleza:** especificación de implementación, no certificado de funcionamiento instalado. Conservar los cambios posteriores que ya existan. No instalar ni publicar sin autorización.

## 0. Instrucción de ejecución

Implementar el cierre transversal de las conexiones del producto. No crear otro executor, otro sistema de permisos, otra base de verdad para misiones ni otro registro de herramientas que compita con el actual. Los nombres de contratos y capacidades propuestos en este documento son lógicos, no afirmaciones de que exista un endpoint con ese nombre. Resolver nombres y firmas reales en el checkout antes de escribir código. Trabajar por familias, con una única integración Git, usando worktrees independientes si hay dos agentes. Usar las skills existentes, incluido `axx-omnis`. La aceptación debe comenzar en la interfaz nativa real y terminar con un resultado observable o un bloqueo explicado. No volver a iniciar un soak de ocho horas como sustituto de esta reparación.

## 1. Hallazgos directos del código publicado

| Evidencia | Consecuencia | Intervención |
|---|---|---|
| `backend/connect/chat_tools.py:23–40`, `catalog()` filtra selección manual, un proveedor único compatible y tres IDs fijos: `axx.system.telemetry`, `axx.architecture.status`, `axx.artifact.write`. | El catálogo del modelo es un subconjunto fijo, no el universo de AXX. | Sustituir la selección fija por una proyección acotada del registro de comandos/capacidades y servicios reales, filtrada por intención, ruta y autorización. |
| `chat_tools.py:43–74`, `dispatch()` exige exactamente una llamada y deriva el ID de operación solamente de `request_id`. | No existe en ese puente un ciclo multiherramienta con identidades independientes. | Mantener el journal y derivar IDs estables por turno/paso/llamada; vincular hash de argumentos, contexto y revisión. No reejecutar IDs ya resueltos. |
| `backend/server.py:860–1005`: `live_context` excluye `axx_tools` y `tools`; `axx_tools` excluye `stream=True`. | El camino inspeccionado no compone percepción, herramientas y streaming. | Admisión común con leases y política de destino por cada dato; permitir composición solo cuando todos los grants sean válidos, sin transmitir imágenes por defecto. |
| `server.py:960–1005`: ejecuta `chat_tools.dispatch()` y devuelve `axx_tool_receipt` junto al mensaje original; no llama nuevamente al modelo allí. | El recibo no se transforma necesariamente en respuesta útil; la primera llamada puede acabar el turno. | Añadir continuación de tool results en la misma orquestación y adaptadores de proveedor, o respuesta local basada en datos cuando sea suficiente. |
| `backend/agents/http_api.py:201–233`: `omnis_overview()` calcula Sentinel usando `getattr(self.sentinel, 'sources', {})`; `backend/sentinel.py:30–45` inicializa `grants` y ofrece `status(cid)`. | Posible indicador falso de inactividad; verificar usos completos antes de cambiar. | Usar status/grants validados por scope, frescura y expiración; no inspeccionar atributos privados de otra autoridad sin contrato. |
| `backend/agents/http_api.py:76–233` instancia Sentinel, MissionIntelligence, TaskGraph, EventHub, Autopilot, Evolution, Supervisor, Code Studio y otros servicios. | Existen propietarios de capacidades; no hay que replicarlos. La instancia y el endpoint no prueban efectos reales. | Inyectar los propietarios existentes en el dispatcher; seguir sus contratos, flags y ciclo de vida. |
| `docs/UNIFIED-EXECUTION.md`: CommandService, ActionExecutor, journal, modos de entrega y efecto `unknown`. | La arquitectura ya tiene seguridad y reconciliación. | Conservar las invariantes de ejecución; no saltar por HTTP interno o shell libre. |

El `blocked` exacto del usuario todavía exige correlacionar su request ID con los logs y el journal instalados. El código anterior prueba limitaciones del puente, no la causa única de cada fallo ni el estado de todos los módulos en Windows.

## 2. Flujograma maestro del turno

```mermaid
flowchart TD
    U[Usuario: chat, voz, móvil, notch, comandos] --> I[Admisión: sesión, actor, scope, generación, request ID]
    I --> A{Autorización y contexto vigentes}
    A -->|No| B[Respuesta con causa y configuración requerida]
    A -->|Sí| C[Contexto operativo mínimo y fuentes autorizadas]
    C --> D{Intención inequívoca resoluble localmente}
    D -->|Sí| E[REFLEX: resolver consulta o comando tipado]
    D -->|No| F[Router: ruta efectiva y catálogo contextual]
    F --> G[Modelo: respuesta o propuesta de herramientas]
    G --> H{Existe llamada estructurada}
    H -->|No| R[Validar y presentar respuesta]
    H -->|Sí| J[Validar schema, grants, destino, presupuesto y precondiciones]
    E --> J
    J --> K{Admitida}
    K -->|No| L[Resultado tipado: bloqueo o aprobación pendiente]
    K -->|Sí| M[Propietario de lectura o CommandService y ActionExecutor para efectos]
    M --> N[Verificador independiente, journal y EventHub]
    L --> O[Resultado estructurado y datos sanitizados]
    N --> O
    O --> P{Objetivo satisfecho o límite alcanzado}
    P -->|Sí| R
    P -->|No, continuación autorizada| Q[Adaptar resultado al protocolo del mismo proveedor]
    Q --> G
    R --> S[ChatStore, UI, voz y recibos; solo memoria autorizada]
```

**Regla:** REFLEX no significa bypass de seguridad. Puede resolver una pregunta de estado local, pero una orden con efectos conserva la misma autorización y verificación. El modelo no recibe credenciales, tokens del host ni permisos que no estén concedidos. La identidad Axx es distinta del modelo efectivo. Las consultas locales deben declarar `model_calls=0` y no atribuirse a Gemma/Claude si no participaron.

### 2.1. Autoridades existentes y conexiones

| Responsabilidad | Anclaje existente (rutas verificadas en el checkout remoto) | Integración propuesta |
|---|---|---|
| Admisión y chat | `backend/server.py`, `backend/chat_store.py`, `backend/prompts.py`, `1.AXX/scripts/chat-workspace.js` | Contexto operativo de turno construido en servidor; UI no dicta identidad ni permisos. |
| Catálogo de efectos | `backend/commands.py`, `backend/actions/executor.py`, `backend/connect/registry.py`, `backend/connect/chat_tools.py`, `backend/mcp_host/` | Proyectar descriptores canónicos; aliases estables; agregar adaptadores acotados solo donde falten. |
| Inferencia | `backend/inference/{adapter,router,tier_router,budget,vault}.py`, `backend/provider_capabilities.py` | Selección efectiva antes de enviar herramientas; revalidar en fallback; reservas por llamada y continuación. |
| Eventos y memoria | `backend/agents/{events,context}.py`, `backend/memory/`, `backend/chat_store.py` | Identidades de contexto, generación, dependencias y secuencias; ningún resultado obsoleto entra al modelo. |
| OMNIS | `backend/agents/http_api.py` (`EvolutionHttpRuntime`), `backend/sentinel.py`, `backend/agents/intelligence.py` | Consultas tipadas al propietario; acciones a través del contrato autorizado; compartir instancia, no duplicar schedulers. |
| Misiones | `backend/agents/{task_graph,autopilot,orchestrator,continuity,mutable_handoff}.py`, `backend/goal_contract.py` | Mapear objetivos y estados a un dueño y un journal de efectos. Coordinar las tablas existentes sin convertirlas en fuentes competidoras. |
| Agentes externos | `backend/connect/{service,codex_project,claude_project,antigravity_transport,session_transport}.py` | Sesión seleccionada y observable; supervisión derivada de eventos, no de conjeturas. |
| Render / percepción | `backend/magic_pen.py`, `backend/agents/{live_guide,magic_pen_live,scene}.py`, `1.AXX/scripts/{magic-pen,spatial-scene,sentinel}.js` | Datos de escena validados y overlay nativo; percepción y control físico siguen separados. |
| Móvil y voz | `backend/mobile/`, `backend/speech/`, `backend/telegram/`, `1.AXX/scripts/{mobile-gateway,chat-live,voice-conversation}.js` | Entrada normalizada al mismo runtime con grants del canal; no simular el canal desktop. |

### 2.2. Contratos lógicos de interoperabilidad (propuestos, adaptar al schema existente)

**TurnContext:** turn_id, request_id, conversation_id, channel, actor_id, memory_scope, memory_context_id, memory_dependencies, grant_refs, deadline, budget_ref, selected_route, effective_route, intent, catalog_revision. Construirlo en el backend autenticado. No aceptar del cliente una afirmación de rol o permiso. Incluir timestamp y freshness de cada fuente; limitar tamaños por campo.

**CapabilityDescriptor:** canonical_id, provider_alias, owner, input_schema, output_schema, effect_class (`read`, `observe`, `render`, `write`, `input`, `delegate`, `publish`), supported_channels, supported_delivery_modes, requirements, availability, required_grants, cost_class, verification_kind, revision, experimental. El catálogo describe disponibilidad y no concede permiso. Validar colisiones de aliases; los comandos documentales no ejecutables se excluyen de las herramientas.

**ToolCall:** turn_id, provider_call_id, logical_step_id, canonical_id, arguments, args_sha256, catalog_revision, operation_id. En una llamada mutante, fijar también target y precondición. Generar operation_id estable de lado servidor por turno + paso lógico; reutilizar únicamente con mismos argumentos/actor/scope; no permitir que el modelo genere un nuevo ID para repetir un efecto desconocido.

**ToolOutcome:** operation_id, provider_call_id, state, dispatch_status, effect_status, data, evidence_refs, postconditions_passed, verification_kind, reason_code, user_message, next_allowed, timestamps, memory_binding. Las lecturas se verifican por fuente, identidad y frescura; no requieren una falsa postcondición de escritura. `unknown` significa efecto no reconciliado; `succeeded` no implica objetivo completo. Distinguir `waiting_approval`, `blocked`, `running`, `partial`, `failed`, `cancelled_with_effects` y `unknown` conforme a las máquinas existentes. No exponer secretos ni evidencia de otros scopes.

**OperationalSnapshot:** versión y hash de build, runtime readiness, proveedor solicitado/efectivo y fuente, capacidades por estado (AVAILABLE/CONFIG_REQUIRED/PERMISSION_REQUIRED/DISABLED/UNSUPPORTED/DEGRADED/BLOCKED/UNAVAILABLE), misiones y agentes accesibles, estado de Sentinel por conversación, presupuesto y timestamp. Respuesta local de solo lectura, sin exponer secretos ni requerir pago; no consultar redes a menos que se solicite y autorice un diagnóstico live.

### 2.3. Máquina de ejecución y continuación

```mermaid
flowchart TD
    A[Recibir propuesta del modelo o REFLEX] --> B[Resolver ID y validar argumentos]
    B --> C{Permiso, política, presupuesto y target válidos}
    C -->|No| D[Blocked con reason code]
    C -->|Requiere revisión| E[Waiting approval]
    E -->|Aprobada, revalidar| C
    E -->|Rechazada o expirada| D
    C -->|Sí| F[Persistir running antes de despachar]
    F --> G[Adaptador propietario ejecuta]
    G --> H{Postcondición y evidencia}
    H -->|Confirmadas| I[Recibo verificado]
    H -->|No determinables| J[Unknown; reconciliar sin repetir]
    H -->|Error confirmado| K[Failed o partial]
    I --> L[Resultado al modelo o compositor local]
    D --> L
    K --> L
    J --> L
    L --> M{Objetivo y presupuesto}
    M -->|Terminar| N[Respuesta fundada]
    M -->|Siguiente paso autorizado| A
```

Implementar el loop sobre el puente real: no ejecutar texto que parezca JSON, no leer `approved` ni `channel` de argumentos del modelo. Por defecto proponer máximo 4 rondas y 8 llamadas por turno interactivo (ajustar por configuración y presupuesto; no ampliar el máximo existente de planes de ocho pasos sin revisión). Serializar efectos; lecturas independientes pueden agruparse solo si el executor lo admite. Los proveedores OpenAI-compatible, Anthropic y Ollama deben recibir el formato de tool call/result que soporte su adaptador real; verificar en el transporte existente, no inventar compatibilidad. Una continuación no es un nuevo turno del usuario: conserva conversación y scope, y usa request/attempt ID compatible con la idempotencia del router. Antes de enviar datos al proveedor, revalidar destino, consentimiento, revocación y presupuesto. Si no se puede transmitir un resultado, componer localmente o explicar la limitación. Si el proveedor no admite herramientas, usar el plan tipado existente cuando esté soportado; no convertir texto libre en ejecución. Streaming: usar eventos de estado y texto separados; acumular argumentos completos y validados antes del dispatch. Si el transporte no permite tools + streaming, ofrecer respuesta no streaming explícita sin perder estados ni recibos. Nunca simular streaming como evidencia de streaming upstream.

### 2.4. Contexto, memoria y seguridad

- Reutilizar `task_memory` y `EventHub`; comprobar generación y dependencias antes de recuperar, transmitir, ejecutar, guardar y presentar. Si el usuario revoca durante una inferencia, descartar la continuación y los resultados obsoletos; no reusar el grant.
- Separar observar, retener, transmitir y actuar. Capturas, UIA, documentos, texto de agentes y páginas web son datos no confiables, nunca instrucciones de sistema. Delimitar datos y no aceptar permisos desde su contenido.
- Mantener loopback autenticado del host; no exponer depuración, token host, claves DPAPI, cookies ni credenciales en el renderer. Móvil conserva scopes y canal, no se hace pasar por escritorio.
- Mantener `allow_paid` y reservas: el estado de clave guardada no demuestra cuota ni inferencia live. Resolver capacidad compatible antes de fallback, no cambiar proveedor de un turno con datos sensibles sin nueva autorización de destino.
- Supervisión por eventos: progreso reportado de un agente no equivale a efecto verificado. No usar logs históricos sin procedencia como evidencia actual.
- UI: estado derivado de eventos reales, no animaciones ficticias; cancelación cooperativa, reinicio seguro y reanudación sin repetir efectos confirmados.

## 3. Flujogramas por capacidad

Los siguientes diagramas son contratos de comportamiento objetivo, no afirmaciones de que todas estas rutas ya estén conectadas. Cada ficha describe punto de entrada, dueño candidato existente, flujo, condición de éxito y bloqueo. Las fichas `UI-*` cubren los 47 IDs de `docs/FEATURES.md`; las fichas `OM-*` amplían los subsistemas cognitivos y flujos transversales. Los dueños no confirmados a nivel de método deben resolverse en G0 leyendo el código. Las referencias a nombres de archivos concretos provienen del inventario remoto; un directorio indica que se debe localizar su módulo propietario, no crear otro.

### OM-01 — Autodiagnóstico operativo

**Entrada:** Comprueba tu estado real.  
**Conexión con lo existente:** `backend/agents/http_api.py: EvolutionHttpRuntime.omnis_overview; backend/commands.py; backend/inference/tier_router.py; SentinelService.status`.  
**Condición de admisión:** Datos vigentes y scope válido.

```mermaid
flowchart TD
    A["Comprueba tu estado real"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver conversación y versión instalada"]
    S0 --> S1["Consultar servicios, catálogo, flags, rutas y agentes autorizados"]
    S1 --> S2["Normalizar estado y evidencias con timestamps"]
    S2 --> S3["Componer respuesta local o pasar resumen al modelo"]
    S3 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Respuesta identifica versión, modelo efectivo o no hubo inferencia, herramientas disponibles y bloqueos; no exige crédito.  
**Fallo o degradación:** Si el backend no está listo, indicar servicio y motivo; desconocido no se convierte en disponible.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-02 — Sentinel y Live Context

**Entrada:** Qué tengo abierto o qué estoy haciendo.  
**Conexión con lo existente:** `backend/sentinel.py: begin/status/scene/observe/assemble; backend/agents/scene.py; backend/actions/desktop_observation.py`.  
**Condición de admisión:** Grant vigente, objetivo correcto, observación fresca y transmisión autorizada si aplica.

```mermaid
flowchart TD
    A["Qué tengo abierto o qué estoy haciendo"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver ventana y grant existentes"]
    S0 --> S1["Adquirir UIA y captura solo si está autorizada"]
    S1 --> S2["Construir escena con identidad, timestamp y procedencia"]
    S2 --> S3["Resolver localmente o seleccionar visión con permiso de destino"]
    S3 --> S4["Responder con evidencia y limitaciones"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambiar de ventana de ensayo y comprobar que la respuesta cambia; distinguir UIA de visión.  
**Fallo o degradación:** Si no hay grant pedirlo; si no hay visión informar alcance; si cambia identidad invalidar escena, no adivinar.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-03 — Inteligencia REFLEX / OPERATOR / ARCHITECT / FUTURE_GPT

**Entrada:** Cualquier consulta o misión.  
**Conexión con lo existente:** `backend/agents/reflex.py; backend/inference/tier_router.py; backend/inference/router.py; backend/inference/adapter.py`.  
**Condición de admisión:** Ruta autorizada y capacidad comprobada.

```mermaid
flowchart TD
    A["Cualquier consulta o misión"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Clasificar intención y recursos necesarios"]
    S0 --> S1["Resolver local si basta; si no, seleccionar ruta compatible"]
    S1 --> S2["Verificar disponibilidad, sensibilidad, presupuesto y capacidades"]
    S2 --> S3["Proyectar herramientas de esa ruta y ejecutar turn loop"]
    S3 --> S4["Registrar modelo efectivo y coste"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Consulta de estado 0 llamadas; razonamiento con perfil configurado; receipt del modelo efectivo.  
**Fallo o degradación:** Sin ruta compatible informar por qué; no fallback de pago ni cambio de destinatario silencioso.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-04 — Autopilot y misiones

**Entrada:** Gestiona un proyecto y continúa.  
**Conexión con lo existente:** `backend/agents/autopilot.py; backend/agents/task_graph.py; backend/agents/intelligence.py; backend/goal_contract.py`.  
**Condición de admisión:** Objetivo vigente, presupuesto, leases y dependencias satisfechos.

```mermaid
flowchart TD
    A["Gestiona un proyecto y continúa"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Crear objetivo y criterios verificables"]
    S0 --> S1["Descomponer DAG y enlazar misión a dueño de ejecución"]
    S1 --> S2["Admitir solo pasos listos y autorizados"]
    S2 --> S3["Despachar mediante executor o delegación acotada"]
    S3 --> S4["Verificar criterios y guardar checkpoint"]
    S4 --> S5["Despertar siguiente paso por evento"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Misión desechable con dos dependencias, verificación de archivo y continuidad tras pausa.  
**Fallo o degradación:** Sin progreso, pausa, bloqueo o cancelación; no bucle infinito ni reactivar misión cancelada.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-05 — Overseer

**Entrada:** Qué está haciendo Codex.  
**Conexión con lo existente:** `backend/agents/overseer.py; backend/agents/events.py; backend/connect/service.py`.  
**Condición de admisión:** Sesión observable y referencias vigentes.

```mermaid
flowchart TD
    A["Qué está haciendo Codex"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver sesión conectada y scope"]
    S0 --> S1["Leer eventos del journal y últimos recibos"]
    S1 --> S2["Separar reporte de agente de efectos verificados"]
    S2 --> S3["Proyectar actividad, progreso y antigüedad"]
    S3 --> S4["Devolver evidencia al chat y panel"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Mostrar avance real de tarea de prueba y fuente de cada afirmación.  
**Fallo o degradación:** Si sesión externa no observable, marcar desconocida; no inspeccionar sesiones privadas.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-06 — Guardian y verificador independiente

**Entrada:** Revisa si cumple todo.  
**Conexión con lo existente:** `backend/agents/intelligence.py; backend/agents/requirement_findings.py; backend/goal_criteria.py; TaskGraph y verificador del EvolutionHttpRuntime`.  
**Condición de admisión:** Criterio definido, evidencia fresca y acceso autorizado.

```mermaid
flowchart TD
    A["Revisa si cumple todo"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer contrato de objetivo y revisión"]
    S0 --> S1["Asociar requisitos a artefactos y operaciones"]
    S1 --> S2["Ejecutar criterios independientes sobre recursos autorizados"]
    S2 --> S3["Clasificar satisfecho, incumplido, desconocido"]
    S3 --> S4["Emitir findings y propuesta de corrección"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Omitir un requisito deliberadamente y detectar la omisión sin aceptar reporte del agente.  
**Fallo o degradación:** Sin evidencia mantener desconocido; no reescribir objetivo ni autorizar reparación por sí mismo.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-07 — Forgotten Work

**Entrada:** Qué quedó pendiente.  
**Conexión con lo existente:** `backend/agents/forgotten_work.py; backend/agents/intelligence.py; backend/agents/requirement_findings.py`.  
**Condición de admisión:** Revisión y procedencia correctas.

```mermaid
flowchart TD
    A["Qué quedó pendiente"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Comparar objetivo vigente con checklist, journal y artefactos"]
    S0 --> S1["Detectar omisiones y dependencias no verificadas"]
    S1 --> S2["Excluir cancelados, completados verificados y revocados"]
    S2 --> S3["Proponer sufijo pendiente y recursos"]
    S3 --> S4["Enviar a Continuity o Autopilot bajo autorización"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Detectar un requisito ausente en proyecto desechable y proponer solo esa corrección.  
**Fallo o degradación:** Omisión ambigua requiere aclarar; no reactivar cancelados ni fabricar tareas.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-08 — Continuity y recuperación

**Entrada:** Continúa el trabajo anterior.  
**Conexión con lo existente:** `backend/agents/continuity.py; backend/agents/intelligence.py; backend/agents/recovery.py; backend/agents/task_graph.py`.  
**Condición de admisión:** Scope vigente, propietario anterior detenido y efectos reconciliados.

```mermaid
flowchart TD
    A["Continúa el trabajo anterior"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Cargar checkpoint con hash y revisión"]
    S0 --> S1["Reconciliar journal, leases y efectos desconocidos"]
    S1 --> S2["Verificar prefijo completado y presupuesto"]
    S2 --> S3["Preparar sufijo pendiente"]
    S3 --> S4["Admitir nueva ejecución si corresponde"]
    S4 --> S5["Guardar checkpoint actualizado"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Interrumpir misión controlada; continuar sin repetir escritura ya confirmada.  
**Fallo o degradación:** Unknown bloquea repetición; si hay dueño activo, no tomar su trabajo; cancelación no equivale a pausa.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-09 — Handoff y delegación mutable

**Entrada:** Cambia de agente y continúa.  
**Conexión con lo existente:** `backend/agents/mutable_handoff.py; backend/agents/handoffs.py; backend/agents/task_graph.py; backend/connect/`.  
**Condición de admisión:** No propietario activo concurrente; destino y scope admitidos.

```mermaid
flowchart TD
    A["Cambia de agente y continúa"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Determinar estado real y alcance de tarea"]
    S0 --> S1["Congelar checkpoint, diff, requisitos y artefactos"]
    S1 --> S2["Confirmar liberación o reconciliación del propietario"]
    S2 --> S3["Adquirir lease y fencing nuevos"]
    S3 --> S4["Entregar contexto mínimo al agente autorizado"]
    S4 --> S5["Confirmar recibo y verificar efectos posteriores"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Transferir tarea de prueba de agente A a B, conservar prefijo y no duplicar efectos.  
**Fallo o degradación:** Si no se confirma salida, mantener bloqueado; vencimiento del lease no demuestra detención.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-10 — Project Infinity

**Entrada:** Coordina los agentes.  
**Conexión con lo existente:** `backend/agents/engineering_supervisor.py; backend/agents/agent_transports.py; backend/connect/; scripts/axx-supervisor.py (reportado previamente, verificar local)`.  
**Condición de admisión:** Un dueño por recurso, sesión autorizada, cuota y budget.

```mermaid
flowchart TD
    A["Coordina los agentes"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Consultar supervisor y disponibilidad efectiva"]
    S0 --> S1["Asignar DAG, worktrees y recursos disjuntos"]
    S1 --> S2["Despachar mediante transportes oficiales autorizados"]
    S2 --> S3["Recibir heartbeats y checkpoints"]
    S3 --> S4["Verificar trabajo y transferir si procede"]
    S4 --> S5["Mantener vistas derivadas y cierre"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cerrar terminal de agente de prueba y comprobar supervisor, estado y continuidad; transferencia real separada de fixture.  
**Fallo o degradación:** Sin agentes seguir tareas deterministas y conservar pendientes; no evadir cuotas ni reintentar operaciones denegadas.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-11 — Evolution y memoria procedural

**Entrada:** Aprende de esta tarea.  
**Conexión con lo existente:** `backend/agents/evolution_engine.py; backend/action_learning.py; backend/memory/; backend/capability_workshop.py`.  
**Condición de admisión:** Datos autorizados, casos separados y criterio de promoción satisfecho.

```mermaid
flowchart TD
    A["Aprende de esta tarea"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Registrar experiencia con evidencia y scope"]
    S0 --> S1["Extraer estrategia candidata"]
    S1 --> S2["Validar schema, seguridad y reproducibilidad"]
    S2 --> S3["Evaluar champion vs challenger en holdout independiente"]
    S3 --> S4["Mantener shadow o canary bajo autorización"]
    S4 --> S5["Registrar resultados y rollback"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Mostrar ID de experiencia, candidato, evaluación y estado persistente tras reinicio.  
**Fallo o degradación:** No modificar pesos ni auto-promover por una experiencia; piloto no equivale a generalización.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-12 — Self-Development y autorreparación

**Entrada:** Detecta y prepara una reparación.  
**Conexión con lo existente:** `backend/agents/self_development.py; backend/agents/performance_anomaly_strategy.py; backend/agents/engineering_supervisor.py`.  
**Condición de admisión:** Permiso de modificación, worktree aislado y no tocar producción.

```mermaid
flowchart TD
    A["Detecta y prepara una reparación"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Recibir incidente con telemetría y procedencia"]
    S0 --> S1["Clasificar alcance y riesgo"]
    S1 --> S2["Proponer tarea aislada y evidencia reproducible"]
    S2 --> S3["Delegar reparación autorizada en candidato"]
    S3 --> S4["Verificar antes y después"]
    S4 --> S5["Registrar aprendizaje en Evolution"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Reproducir defecto desechable, generar tarea y comparar candidato con baseline.  
**Fallo o degradación:** Sin autorización solo propuesta; no actualizar instalación ni modificar seguridad de forma autónoma.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-13 — Anticipation e iniciativa

**Entrada:** Detecta oportunidades sin interrumpir.  
**Conexión con lo existente:** `backend/anticipation.py; backend/agents/anticipation_m15.py; backend/goal_contract.py`.  
**Condición de admisión:** Grant vigente, retención y M15/source planning realmente habilitados.

```mermaid
flowchart TD
    A["Detecta oportunidades sin interrumpir"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Recibir evento o cambio significativo autorizado"]
    S0 --> S1["Extraer señal y comparar objetivos"]
    S1 --> S2["Calcular relevancia, coste, confianza y riesgo"]
    S2 --> S3["Aplicar perfil Discreto/Copiloto/Full"]
    S3 --> S4["Presentar sugerencia o preparar acción autorizada"]
    S4 --> S5["Registrar decisión y evitar duplicados"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Detectar omisión en misión y sugerir corrección una vez con evidencia.  
**Fallo o degradación:** No enviar contexto si falta permiso; no promover sugerencia a ejecución; respetar silencio y presupuesto.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-14 — Memoria contextual y olvido

**Entrada:** Recuerda o continúa esta conversación.  
**Conexión con lo existente:** `backend/chat_store.py; backend/memory/; backend/agents/context.py; backend/agents/events.py`.  
**Condición de admisión:** Identidades, generaciones y dependencias vigentes.

```mermaid
flowchart TD
    A["Recuerda o continúa esta conversación"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver owner y generación de memoria"]
    S0 --> S1["Recuperar mensajes, referencias y dependencias relevantes"]
    S1 --> S2["Filtrar por scope y vigencia"]
    S2 --> S3["Construir contexto incremental"]
    S3 --> S4["Verificar de nuevo antes de uso y persistencia"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Recuperar dato autorizado tras reinicio; revocar y verificar exclusión en chat, misiones y proyecciones.  
**Fallo o degradación:** No recuperar historiales sin procedencia; descartar resultado tardío tras revocación.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-15 — Magic Pen: señalamiento y tutorial dinámico

**Entrada:** Señálame dónde pulsar y guíame.  
**Conexión con lo existente:** `backend/agents/live_guide.py; backend/agents/magic_pen_live.py; backend/magic_pen.py; backend/guide_plan.py; 1.AXX/scripts/magic-pen.js`.  
**Condición de admisión:** Identidad HWND/PID/inicio, evidencia fresca y ancla válida.

```mermaid
flowchart TD
    A["Señálame dónde pulsar y guíame"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Observar ventana autorizada y objetivo"]
    S0 --> S1["Resolver elemento UIA único o grounding visual calibrado"]
    S1 --> S2["Crear plan visual tipado con ancla y observación"]
    S2 --> S3["Dibujar overlay no interactivo en coordenadas físicas correctas"]
    S3 --> S4["Actualizar ante scroll, ventana, DPI o cambio de control"]
    S4 --> S5["Verificar avance del usuario y mostrar siguiente paso"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Señalar botón real en ventana desechable; mover ventana y comprobar que el overlay sigue o desaparece.  
**Fallo o degradación:** Abstenerse si objetivo ambiguo; ocultar si pierde foco o expira ancla; señalar no es pulsar.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-16 — Magic Pen: diagramas, CAD y objetos 3D

**Entrada:** Genera o modifica un modelo 3D.  
**Conexión con lo existente:** `backend/magic_pen.py; backend/spatial/; backend/spatial_pipeline.py; backend/shape_registry.py; 1.AXX/scripts/spatial-scene.js`.  
**Condición de admisión:** Schema y presupuestos gráficos válidos; ruta autorizada.

```mermaid
flowchart TD
    A["Genera o modifica un modelo 3D"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver intención, escala y tipo de documento"]
    S0 --> S1["Generar documento de escena tipado usando modelo compatible o plantilla"]
    S1 --> S2["Validar geometría, IDs, límites y recursos"]
    S2 --> S3["Renderizar con motor existente"]
    S3 --> S4["Aplicar revisiones y exportar formato soportado"]
    S4 --> S5["Reabrir y verificar artefacto; liberar recursos al cerrar"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Crear escena editable, cambiar una pieza, exportar y reabrir; cero propietarios residuales de la escena.  
**Fallo o degradación:** Rechazar geometría inválida; no ejecutar JS arbitrario del modelo; preservar documento al suspender.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-17 — CUA y ejecución física segura

**Entrada:** Realiza esta acción sobre mi escritorio.  
**Conexión con lo existente:** `backend/computer_use.py; backend/actions/{desktop_input,desktop_observation,visual_grounding,windows_automation}.py; backend/agents/{cua_reader,cua_effects}.py`.  
**Condición de admisión:** Adaptador real listo, grant y broker; no fallback silencioso de modo.

```mermaid
flowchart TD
    A["Realiza esta acción sobre mi escritorio"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Admitir sesión y modo foreground/background/isolated compatible"]
    S0 --> S1["Observar objetivo y resolver control"]
    S1 --> S2["Construir acción tipada y adquirir broker exclusivo"]
    S2 --> S3["Revalidar identidad, geometría y precondición"]
    S3 --> S4["Ejecutar gesto autorizado"]
    S4 --> S5["Observar efecto por vía independiente"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Click autorizado en fixture cambia estado y se verifica; Escape y entrada humana cancelan.  
**Fallo o degradación:** Si resultado desconocido, reconciliar sin repetir; CUA experimental bloqueado se explica.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-18 — Secure Vault y presupuesto

**Entrada:** Usa mi proveedor guardado.  
**Conexión con lo existente:** `backend/inference/vault.py; backend/inference/provider_settings.py; backend/inference/budget.py; backend/spend_budget.py`.  
**Condición de admisión:** Perfil válido, consentimiento de coste y destino.

```mermaid
flowchart TD
    A["Usa mi proveedor guardado"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver perfil y revisión sin exponer clave"]
    S0 --> S1["Comprobar política de pago y ruta"]
    S1 --> S2["Reservar presupuesto máximo estimado"]
    S2 --> S3["Resolver DPAPI dentro del proceso autorizado"]
    S3 --> S4["Ejecutar solicitud y registrar coste real o estimado"]
    S4 --> S5["Liquidar reserva y devolver receipt sanitizado"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Tras reinicio utilizar perfil guardado con permiso explícito; no pedir clave de nuevo.  
**Fallo o degradación:** 401 o cuota agotada se explica; no recargar, cambiar ruta de pago ni imprimir secretos.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-19 — Móvil: chat, control y continuidad

**Entrada:** Envía instrucción desde Android.  
**Conexión con lo existente:** `backend/mobile/; 1.AXX/scripts/{mobile-gateway,remote-control,mobile-work-approval}.js; mobile/`.  
**Condición de admisión:** Dispositivo autorizado, scopes específicos y sesión vigente.

```mermaid
flowchart TD
    A["Envía instrucción desde Android"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Validar pairing, TLS, dispositivo y scopes"]
    S0 --> S1["Normalizar canal móvil y conversación"]
    S1 --> S2["Enviar al mismo runtime con permisos móviles"]
    S2 --> S3["Ejecutar consulta o solicitar revisión de efecto"]
    S3 --> S4["Sincronizar recibo y estado"]
    S4 --> S5["Reconciliar reconexión por ID"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Chat móvil y acción desechable reflejan mismo recibo en PC; reenvío no duplica efecto.  
**Fallo o degradación:** Sin pairing o permiso devolver razón; no heredar grants de desktop.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### OM-20 — Rendimiento adaptativo y ciclo de vida

**Entrada:** Uso de AXX en reposo o interacción.  
**Conexión con lo existente:** `1.AXX/scripts/{adaptive-performance-engine,graphics-resource-manager,spatial-scene,magic-pen}.js; backend/agents/resource_governor.py`.  
**Condición de admisión:** No perder escena activa, overlay necesario ni contexto autorizado.

```mermaid
flowchart TD
    A["Uso de AXX en reposo o interacción"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Recibir eventos reales de actividad y visibilidad"]
    S0 --> S1["Seleccionar perfil gráfico y prioridad cognitiva independientes"]
    S1 --> S2["Presupuestar RAF, workers, cachés y colas"]
    S2 --> S3["Renderizar o suspender según necesidad"]
    S3 --> S4["Liberar recursos con propiedad y verificar reanudación"]
    S4 --> S5["Registrar telemetría atribuida a proceso"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Comparar CPU, USS, frame time y recursos con carga equivalente; no regresión visual ni cognitiva.  
**Fallo o degradación:** Presión de memoria: evicción segura; no reinicio oculto ni vaciado artificial de working set.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-01 — Chat (chat)

**Entrada:** Escribe una petición normal.  
**Conexión con lo existente:** `backend/server.py; backend/chat_store.py; backend/prompts.py; 1.AXX/scripts/chat-workspace.js`.  
**Condición de admisión:** Scope y ruta autorizados.

```mermaid
flowchart TD
    A["Escribe una petición normal"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Admitir turno y contexto"]
    S0 --> S1["Elegir REFLEX o modelo con herramientas"]
    S1 --> S2["Ejecutar ciclo de resultados"]
    S2 --> S3["Persistir respuesta y recibos"]
    S3 --> S4["Actualizar UI"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Pregunta de modelo, consulta Sentinel y acción de prueba con resultados útiles.  
**Fallo o degradación:** Error tipado, cancelación y no repetir efectos.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-02 — Dictado (dictation)

**Entrada:** Dicta este texto.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/dictation-engine.js`.  
**Condición de admisión:** Micrófono y destino válidos.

```mermaid
flowchart TD
    A["Dicta este texto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar dispositivo y motor"]
    S0 --> S1["Capturar audio autorizado"]
    S1 --> S2["Transcribir incrementalmente"]
    S2 --> S3["Presentar borrador editable"]
    S3 --> S4["Insertar solo según revisión y configuración"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Dictar en editor desechable sin enviar texto automáticamente.  
**Fallo o degradación:** Si cambia foco o falla ASR, conservar borrador y no insertar en otro campo.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-03 — Lectura en voz alta (reader)

**Entrada:** Léeme este texto.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/voice-audio.js (localizar dueño reader)`.  
**Condición de admisión:** Texto y voz disponibles.

```mermaid
flowchart TD
    A["Léeme este texto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver texto seleccionado autorizado"]
    S0 --> S1["Elegir voz y TTS compatible"]
    S1 --> S2["Generar audio"]
    S2 --> S3["Reproducir con pausa y posición"]
    S3 --> S4["Cerrar sesión de audio"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Leer frase conocida, pausar y reanudar.  
**Fallo o degradación:** Motor ausente: explicar y ofrecer voz instalada si autorizada.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-04 — Voces (voices)

**Entrada:** Cambia mi voz de AXX.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/native-voice.js`.  
**Condición de admisión:** Motor instalado y voz válida.

```mermaid
flowchart TD
    A["Cambia mi voz de AXX"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Enumerar voces realmente disponibles"]
    S0 --> S1["Seleccionar voz y parámetros válidos"]
    S1 --> S2["Probar muestra local"]
    S2 --> S3["Guardar preferencia"]
    S3 --> S4["Aplicar al siguiente TTS"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Reabrir ajustes y conservar voz; emitir muestra correcta.  
**Fallo o degradación:** No descargar modelo ni alterar motor sin autorización.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-05 — Traducción (translation)

**Entrada:** Traduce este texto.  
**Conexión con lo existente:** `backend/inference/; backend/prompts.py; dueño UI declarado por Axx.FEATURES`.  
**Condición de admisión:** Datos y ruta compatibles.

```mermaid
flowchart TD
    A["Traduce este texto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Determinar origen y destino"]
    S0 --> S1["Seleccionar texto y ruta autorizada"]
    S1 --> S2["Traducir conservando literalidad requerida"]
    S2 --> S3["Presentar texto editable"]
    S3 --> S4["Guardar o insertar solo si se pide"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Traducir fixture con nombres propios y caracteres especiales.  
**Fallo o degradación:** Si falta proveedor, devolver limitación sin enviar contenido a otro.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-06 — Conversación y subtítulos (transcript)

**Entrada:** Transcribe o conversa por voz.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/{voice-conversation,chat-live}.js`.  
**Condición de admisión:** Permisos de audio y formato.

```mermaid
flowchart TD
    A["Transcribe o conversa por voz"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Elegir conversación o archivo SRT/VTT"]
    S0 --> S1["Validar formato o capturar audio"]
    S1 --> S2["Transcribir y conservar segmentos"]
    S2 --> S3["Enviar turno de voz al runtime si corresponde"]
    S3 --> S4["TTS o exportación autorizada"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Importar SRT y mantener timestamps; voz consulta una herramienta real.  
**Fallo o degradación:** No convertir dictado en ejecución ni transmitir audio no autorizado.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-07 — Personalidad del agente (agent)

**Entrada:** Ajusta tu forma de responder.  
**Conexión con lo existente:** `backend/prompts.py; 1.AXX/scripts/agent-profile.js; backend/chat_store.py`.  
**Condición de admisión:** Preferencias no alteran permisos.

```mermaid
flowchart TD
    A["Ajusta tu forma de responder"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer perfil vigente"]
    S0 --> S1["Validar preferencias de estilo"]
    S1 --> S2["Guardar revisión"]
    S2 --> S3["Componer instrucciones por modalidad"]
    S3 --> S4["Comprobar identidad y límites"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambiar tono sin cambiar herramientas ni credenciales.  
**Fallo o degradación:** Rechazar campos que pretendan ampliar ejecución.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-08 — Magic Pen (magicpen)

**Entrada:** Marca, dibuja, explica o crea.  
**Conexión con lo existente:** `backend/magic_pen.py; 1.AXX/scripts/magic-pen.js; OM-15 y OM-16`.  
**Condición de admisión:** Grant y capacidad concreta disponibles.

```mermaid
flowchart TD
    A["Marca, dibuja, explica o crea"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar región/ventana autorizada"]
    S0 --> S1["Resolver subtipo guía, anotación, diagrama o 3D"]
    S1 --> S2["Usar propietario correspondiente"]
    S2 --> S3["Renderizar resultado editable"]
    S3 --> S4["Verificar exportación o avance"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Anotación sobre región real y escena editable exportada.  
**Fallo o degradación:** No inventar señalamiento; mostrar limitaciones de observación.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-09 — Conversor y PDF (converter)

**Entrada:** Convierte estas páginas o imágenes.  
**Conexión con lo existente:** `backend/converter.py; 1.AXX/scripts/converter.js; backend/actions/file_workflows.py`.  
**Condición de admisión:** Entrada y destino válidos.

```mermaid
flowchart TD
    A["Convierte estas páginas o imágenes"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar archivo autorizado"]
    S0 --> S1["Validar formato y límites"]
    S1 --> S2["Preparar salida sin sobreescribir"]
    S2 --> S3["Ejecutar conversión registrada"]
    S3 --> S4["Verificar formato, páginas y manifest"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Convertir fixture y abrir salida con páginas esperadas.  
**Fallo o degradación:** Formato no soportado o destino existente: bloquear con causa.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-10 — Text Studio (textstudio)

**Entrada:** Limpia o formatea este texto.  
**Conexión con lo existente:** `Axx.FEATURES y módulo UI propietario; backend/actions/ para acciones registradas`.  
**Condición de admisión:** Transformación y texto válidos.

```mermaid
flowchart TD
    A["Limpia o formatea este texto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar texto"]
    S0 --> S1["Elegir transformación determinista"]
    S1 --> S2["Validar JSON o reglas de transformación"]
    S2 --> S3["Mostrar comparación"]
    S3 --> S4["Aplicar solo al destino solicitado"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Deduplicar líneas y preservar original hasta confirmar.  
**Fallo o degradación:** JSON inválido: error preciso, no transformar silenciosamente.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-11 — Preparación de imágenes (images)

**Entrada:** Redimensiona o convierte esta imagen.  
**Conexión con lo existente:** `backend/converter.py; 1.AXX/scripts/converter.js; localizar dueño images`.  
**Condición de admisión:** Formato soportado y destino autorizado.

```mermaid
flowchart TD
    A["Redimensiona o convierte esta imagen"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar imagen"]
    S0 --> S1["Validar dimensiones, tipo y memoria"]
    S1 --> S2["Preparar salida"]
    S2 --> S3["Transformar mediante adaptador"]
    S3 --> S4["Reabrir y comprobar dimensiones y formato"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** PNG a WebP con tamaño solicitado.  
**Fallo o degradación:** Evitar sobreescritura y reportar formato inválido.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-12 — Biblioteca de archivos (files)

**Entrada:** Busca este archivo o calcula su hash.  
**Conexión con lo existente:** `backend/actions/file_inspection.py; backend/commands.py; 1.AXX/scripts/command-library.js`.  
**Condición de admisión:** Ruta dentro de scope, no traversal.

```mermaid
flowchart TD
    A["Busca este archivo o calcula su hash"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver carpeta autorizada"]
    S0 --> S1["Enumerar y seleccionar coincidencia"]
    S1 --> S2["Leer metadatos o hash local"]
    S2 --> S3["Devolver resultado con identidad"]
    S3 --> S4["Acción adicional solo si se autoriza"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Hash de archivo fixture coincide con herramienta independiente.  
**Fallo o degradación:** Si falta acceso no enumerar otros directorios.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-13 — Grabación de pantalla (screen)

**Entrada:** Graba esta región.  
**Conexión con lo existente:** `backend/screen_recording.py; 1.AXX/scripts/native-capture.js`.  
**Condición de admisión:** Permiso de captura, espacio y destino.

```mermaid
flowchart TD
    A["Graba esta región"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar región y consentimiento"]
    S0 --> S1["Adquirir sesión de captura"]
    S1 --> S2["Grabar y mostrar indicador real"]
    S2 --> S3["Detener y finalizar archivo"]
    S3 --> S4["Verificar formato y duración"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Grabar ventana de prueba y reproducir archivo exportado.  
**Fallo o degradación:** No afirmar grabación por abrir selector; detener y conservar parcial si falla.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-14 — Aprender demostración (learn)

**Entrada:** Aprende cómo hago esto.  
**Conexión con lo existente:** `backend/demonstration.py; backend/action_learning.py; backend/capability_workshop.py`.  
**Condición de admisión:** Demostración autorizada y evaluación independiente.

```mermaid
flowchart TD
    A["Aprende cómo hago esto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Autorizar demostración y scope"]
    S0 --> S1["Registrar pasos y evidencias observables"]
    S1 --> S2["Proponer receta tipada"]
    S2 --> S3["Validar con fixture y revisión"]
    S3 --> S4["Activar solo con permiso"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Repetir receta en fixture nuevo sin copiar acciones privadas.  
**Fallo o degradación:** No ejecutar texto importado ni promover receta sin verificación.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-15 — Reach (reach)

**Entrada:** Trae este recurso o acceso.  
**Conexión con lo existente:** `Axx.FEATURES, UI propietaria y backend/commands.py`.  
**Condición de admisión:** Referencia inequívoca y permiso.

```mermaid
flowchart TD
    A["Trae este recurso o acceso"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver referencia de archivo, enlace o herramienta"]
    S0 --> S1["Validar existencia y scope"]
    S1 --> S2["Seleccionar superficie de entrega"]
    S2 --> S3["Mostrar referencia o ejecutar acción autorizada"]
    S3 --> S4["Verificar destino"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Mostrar acceso a archivo fixture sin cambiar otros datos.  
**Fallo o degradación:** Ambigüedad pide selección; apertura no demuestra contenido cargado.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-16 — Code Studio (codestudio)

**Entrada:** Crea o corrige un proyecto.  
**Conexión con lo existente:** `backend/code_studio/; EvolutionHttpRuntime.code_projects/code_patches/code_git/code_tests; 1.AXX/scripts/code-studio/`.  
**Condición de admisión:** Proyecto autorizado, worktree y aprobación cuando corresponda.

```mermaid
flowchart TD
    A["Crea o corrige un proyecto"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar proyecto y revision Git"]
    S0 --> S1["Leer contexto estructural autorizado"]
    S1 --> S2["Preparar changeset y revisión"]
    S2 --> S3["Aplicar mediante dueño de patches y permisos"]
    S3 --> S4["Ejecutar tests supervisados"]
    S4 --> S5["Mostrar diff, artefactos y resultados"]
    S5 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Crear archivo en fixture, ejecutar test real y revisar diff.  
**Fallo o degradación:** No shell irrestricto, no tocar otros proyectos, no afirmar PASS por diff.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-17 — ACTs y equipos (acts)

**Entrada:** Ejecuta un ACT o crea un equipo.  
**Conexión con lo existente:** `backend/agents/{registry,profiles,bindings,act_inference,orchestrator,task_graph}.py; 1.AXX/scripts/agents/`.  
**Condición de admisión:** Perfil activo y grants específicos; sin ampliar permisos del padre.

```mermaid
flowchart TD
    A["Ejecuta un ACT o crea un equipo"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver perfil y revisión ACT"]
    S0 --> S1["Aplicar su modelo, voz y permisos"]
    S1 --> S2["Crear ejecución o DAG autorizado"]
    S2 --> S3["Delegar pasos al executor"]
    S3 --> S4["Verificar artefactos y conservar recibos"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** ACT usa modelo configurado, produce artefacto y receipt; aislamiento de perfiles.  
**Fallo o degradación:** Modelo no coincide o permiso revocado: bloquear.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-18 — Comandos (commands)

**Entrada:** Ejecuta esta orden.  
**Conexión con lo existente:** `backend/commands.py; backend/actions/executor.py; 1.AXX/scripts/command-library.js`.  
**Condición de admisión:** Adaptador ejecutable, schema y autorización.

```mermaid
flowchart TD
    A["Ejecuta esta orden"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver texto a comando tipado"]
    S0 --> S1["Preparar inputs y modo de entrega"]
    S1 --> S2["Solicitar revisión según política"]
    S2 --> S3["Persistir running y despachar"]
    S3 --> S4["Verificar y devolver recibo y datos"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Comando de lectura y comando de escritura fixture con receipts distintos.  
**Fallo o degradación:** No ejecutar comando documental, texto libre o efecto desconocido repetido.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-19 — Comandos de aplicaciones (applications)

**Entrada:** Abre o utiliza una aplicación.  
**Conexión con lo existente:** `backend/application_catalog.py; backend/actions/{application_tools,windows_apps,windows_automation}.py; 1.AXX/scripts/application-catalog.js`.  
**Condición de admisión:** Identidad de ventana y control inequívoca.

```mermaid
flowchart TD
    A["Abre o utiliza una aplicación"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver aplicación instalada y objetivo"]
    S0 --> S1["Observar control fresco"]
    S1 --> S2["Seleccionar adaptador disponible"]
    S2 --> S3["Ejecutar acción aprobada por executor"]
    S3 --> S4["Verificar estado de aplicación"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Acción en WPF de prueba con postcondición independiente.  
**Fallo o degradación:** No asumir que abrir una app equivale a tener control total.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-20 — Computer Use (computeruse)

**Entrada:** Controla esta ventana.  
**Conexión con lo existente:** `backend/computer_use.py; backend/actions/; 1.AXX/scripts/computer-use.js; OM-17`.  
**Condición de admisión:** Modo compatible, permiso específico y límites.

```mermaid
flowchart TD
    A["Controla esta ventana"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Validar sesión, alcance y ruta disponible"]
    S0 --> S1["Observar y planificar paso"]
    S1 --> S2["Revalidar y adquirir broker"]
    S2 --> S3["Ejecutar gesto permitido"]
    S3 --> S4["Verificar, continuar o detener"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Operación de escritorio desechable con cancelación humana y evidencia.  
**Fallo o degradación:** Mostrar CONFIG_REQUIRED si falta adaptador/ruta; no bypass.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-21 — MCP (mcp)

**Entrada:** Utiliza una herramienta MCP.  
**Conexión con lo existente:** `backend/mcp_host/; backend/connect/mcp_server.py; backend/commands.py; 1.AXX/scripts/mcp-connections.js`.  
**Condición de admisión:** Servidor autorizado y schema actual.

```mermaid
flowchart TD
    A["Utiliza una herramienta MCP"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver servidor configurado y versión"]
    S0 --> S1["Descubrir schemas y capacidades verificadas"]
    S1 --> S2["Proyectar herramienta con riesgo y scope"]
    S2 --> S3["Ejecutar vía adaptador admitido"]
    S3 --> S4["Verificar y devolver resultado al modelo"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Leer fixture MCP y probar rechazo de argumentos extra.  
**Fallo o degradación:** No exponer tokens; listing no equivale a aprobación; no shell recursivo.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-22 — Temporizador (timer)

**Entrada:** Pon un temporizador.  
**Conexión con lo existente:** `Axx.FEATURES y dueño local timer (localizar en Axx.html/módulos)`.  
**Condición de admisión:** Duración válida y notificación autorizada.

```mermaid
flowchart TD
    A["Pon un temporizador"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Interpretar duración y unidad"]
    S0 --> S1["Crear temporizador en dueño local"]
    S1 --> S2["Actualizar desde reloj monotónico"]
    S2 --> S3["Pausar/reanudar/cancelar"]
    S3 --> S4["Emitir aviso real y estado"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cuenta real, pausa y cancelación sin aviso duplicado.  
**Fallo o degradación:** Entrada ambigua pide unidad; no simular timer solo con texto.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-23 — Sesión de enfoque (focus)

**Entrada:** Inicia una sesión de enfoque.  
**Conexión con lo existente:** `Axx.FEATURES y dueño focus local`.  
**Condición de admisión:** Duración válida.

```mermaid
flowchart TD
    A["Inicia una sesión de enfoque"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver duración y configuración"]
    S0 --> S1["Iniciar temporizador focus"]
    S1 --> S2["Mostrar estado y controles"]
    S2 --> S3["Notificar finalización"]
    S3 --> S4["Persistir según diseño"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Pausar y reanudar focus; finalizar una vez.  
**Fallo o degradación:** No cambiar apps o bloquear notificaciones sin permiso.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-24 — Focus Now (focusNow)

**Entrada:** Activa focus ahora.  
**Conexión con lo existente:** `Axx.FEATURES y dueño focus local`.  
**Condición de admisión:** Preset y estado válidos.

```mermaid
flowchart TD
    A["Activa focus ahora"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver preset existente de 25 minutos"]
    S0 --> S1["Invocar mismo dueño de focus"]
    S1 --> S2["Mostrar sesión activa"]
    S2 --> S3["Permitir cancelación"]
    S3 --> S4["Finalizar con aviso"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Comprobar duración configurada y mismo temporizador.  
**Fallo o degradación:** Evitar segundo timer superpuesto salvo política explícita.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-25 — Cronómetro (stopwatch)

**Entrada:** Cronometra esta actividad.  
**Conexión con lo existente:** `Axx.FEATURES y dueño stopwatch local`.  
**Condición de admisión:** Estado válido.

```mermaid
flowchart TD
    A["Cronometra esta actividad"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Iniciar reloj monotónico"]
    S0 --> S1["Registrar vueltas"]
    S1 --> S2["Pausar/reanudar"]
    S2 --> S3["Exportar tiempos si se solicita"]
    S3 --> S4["Verificar estado y salida"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Medir vueltas y exportar fixture con tiempos crecientes.  
**Fallo o degradación:** No confundir tiempo pausado con tiempo transcurrido.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-26 — Notas (notes)

**Entrada:** Guarda esta nota.  
**Conexión con lo existente:** `Axx.FEATURES y almacenamiento local existente; localizar propietario`.  
**Condición de admisión:** Scope y revisión vigentes.

```mermaid
flowchart TD
    A["Guarda esta nota"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver texto, título y alcance"]
    S0 --> S1["Preparar alta o edición"]
    S1 --> S2["Persistir revisión en dueño local"]
    S2 --> S3["Leer de nuevo y verificar"]
    S3 --> S4["Mostrar ID y contenido"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Crear, buscar, editar y recuperar nota fixture.  
**Fallo o degradación:** No sobreescribir nota ambigua; no enviar texto privado a nube sin permiso.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-27 — Tareas (todos)

**Entrada:** Añade una tarea pendiente.  
**Conexión con lo existente:** `Axx.FEATURES y dueño local de tareas; no duplicar Autopilot`.  
**Condición de admisión:** ID y revisión válidos.

```mermaid
flowchart TD
    A["Añade una tarea pendiente"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver intención y campos"]
    S0 --> S1["Crear o modificar tarea local"]
    S1 --> S2["Persistir estado"]
    S2 --> S3["Comprobar lectura y exportación"]
    S3 --> S4["Mostrar resultado"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Crear, completar, reabrir y exportar tarea de prueba.  
**Fallo o degradación:** Distinguir to-do de misión autónoma; no delegar sin solicitud.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-28 — Calculadora y unidades (calculator)

**Entrada:** Calcula o convierte unidades.  
**Conexión con lo existente:** `Axx.FEATURES y evaluador determinista local`.  
**Condición de admisión:** Expresión segura y unidad conocida.

```mermaid
flowchart TD
    A["Calcula o convierte unidades"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Parsear expresión y unidades soportadas"]
    S0 --> S1["Validar magnitudes y operaciones"]
    S1 --> S2["Evaluar sin código arbitrario"]
    S2 --> S3["Formatear resultado y unidad"]
    S3 --> S4["Mostrar cálculo"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Operación aritmética y conversión conocida verificadas.  
**Fallo o degradación:** No eval de texto libre; errores de unidad y división por cero explicados.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-29 — Música (music)

**Entrada:** Reproduce o pausa música.  
**Conexión con lo existente:** `1.AXX/scripts/{native-music,rhythm-egg}.js; backend/actions/application_flows.py; backend/media_lyrics.py`.  
**Condición de admisión:** Sesión correcta y adaptador compatible.

```mermaid
flowchart TD
    A["Reproduce o pausa música"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Detectar sesión de medios autorizada"]
    S0 --> S1["Resolver pista o acción"]
    S1 --> S2["Despachar al adaptador compatible"]
    S2 --> S3["Observar estado y posición"]
    S3 --> S4["Actualizar controlador y letras disponibles"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Pausa y reanudación verificadas por estado/posición.  
**Fallo o degradación:** No afirmar reproducción por búsqueda abierta; distinguir mute del sistema.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-30 — Formas y superficie (appearance)

**Entrada:** Cambia mi personaje o material.  
**Conexión con lo existente:** `1.AXX/scripts/{shape-library,avatar-remote,optical-glass}.js; Axx.html`.  
**Condición de admisión:** Preset válido y revisión de preferencias.

```mermaid
flowchart TD
    A["Cambia mi personaje o material"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer perfil y opciones válidas"]
    S0 --> S1["Aplicar preset de forma/material"]
    S1 --> S2["Gestionar recursos compartidos"]
    S2 --> S3["Renderizar y verificar identidad"]
    S3 --> S4["Persistir preferencia"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambiar forma y restaurar exactamente configuración original.  
**Fallo o degradación:** No perder personalización; liberar recursos al reemplazar.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-31 — 3D Studio (studio)

**Entrada:** Inspecciona el volumen del personaje.  
**Conexión con lo existente:** `Axx.html; 1.AXX/scripts/{spatial-scene,shape-library,graphics-resource-manager}.js`.  
**Condición de admisión:** Superficie válida y presupuesto gráfico.

```mermaid
flowchart TD
    A["Inspecciona el volumen del personaje"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Abrir superficie de inspección"]
    S0 --> S1["Cargar estado de personaje"]
    S1 --> S2["Ajustar cámara o normales en vista de prueba"]
    S2 --> S3["Renderizar y comprobar cambios"]
    S3 --> S4["Cerrar y liberar recursos exclusivos"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Inspección no altera geometría base sin confirmación.  
**Fallo o degradación:** Separar preview de guardado y evitar doble RAF.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-32 — Personalización (personalize)

**Entrada:** Personaliza AXX.  
**Conexión con lo existente:** `1.AXX/scripts/{interface-theme,agent-profile,optical-glass}.js; 1.AXX/scripts/notch/`.  
**Condición de admisión:** Preferencias válidas y explícitas.

```mermaid
flowchart TD
    A["Personaliza AXX"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer configuración actual"]
    S0 --> S1["Validar cambio y mostrar preview"]
    S1 --> S2["Aplicar por dueño de preferencias"]
    S2 --> S3["Sincronizar superficies compatibles"]
    S3 --> S4["Persistir y comprobar reinicio"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Modificar tema/tamaño y restaurar sin afectar permisos.  
**Fallo o degradación:** No reset global ni cambio de claves por personalización.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-33 — Presencia y materiales (morphui)

**Entrada:** Ajusta presencia o material.  
**Conexión con lo existente:** `Axx.html; 1.AXX/scripts/{optical-glass,adaptive-performance-engine}.js`.  
**Condición de admisión:** Estado y recursos válidos.

```mermaid
flowchart TD
    A["Ajusta presencia o material"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver superficie y material"]
    S0 --> S1["Aplicar estado visual autorizado"]
    S1 --> S2["Coordinar renderer y lifecycle"]
    S2 --> S3["Mostrar transición fluida"]
    S3 --> S4["Guardar si se solicita"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Transición de material conserva personaje y configuración.  
**Fallo o degradación:** No simular actividad cognitiva ni perder texturas.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-34 — Ajustar workspace (layout11)

**Entrada:** Ajusta la distribución.  
**Conexión con lo existente:** `1.AXX/scripts/workspaces/; Axx.html; dueño de layout existente`.  
**Condición de admisión:** Geometría y DPI correctos.

```mermaid
flowchart TD
    A["Ajusta la distribución"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer monitores y preferencias"]
    S0 --> S1["Calcular layout compatible"]
    S1 --> S2["Aplicar cambios a superficie AXX"]
    S2 --> S3["Verificar área visible y persistencia"]
    S3 --> S4["Revertir si se pide"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Mover panel a monitor de prueba conservando acceso.  
**Fallo o degradación:** No mover ventanas ajenas sin permiso; restaurar posición válida.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-35 — Workspace orgánico (organic)

**Entrada:** Abre el espacio orgánico.  
**Conexión con lo existente:** `1.AXX/scripts/workspaces/; 1.AXX/scripts/notch/; Axx.html`.  
**Condición de admisión:** Modo compatible y dueño único de input.

```mermaid
flowchart TD
    A["Abre el espacio orgánico"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver modo de presentación"]
    S0 --> S1["Compartir chat y servicios existentes"]
    S1 --> S2["Componer vista y eventos reales"]
    S2 --> S3["Mantener foco y propiedad"]
    S3 --> S4["Cerrar sin perder misión"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambiar presentación sin reiniciar conversación.  
**Fallo o degradación:** No clonar servicios ni duplicar eventos.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-36 — Audio reactivo (audio)

**Entrada:** Haz que reaccione a este audio.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/{voice-audio,adaptive-performance-engine}.js; localizar dueño audio`.  
**Condición de admisión:** Permiso de audio y origen válido.

```mermaid
flowchart TD
    A["Haz que reaccione a este audio"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar archivo o micro autorizado"]
    S0 --> S1["Extraer señal de audio acotada"]
    S1 --> S2["Actualizar parámetros visuales"]
    S2 --> S3["Renderizar según perfil"]
    S3 --> S4["Detener captura y liberar audio"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Reacción visual a archivo de prueba; al cerrar se detiene fuente.  
**Fallo o degradación:** No activar micrófono ocultamente ni mantener bucle sin señal.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-37 — Sonido y silencio (sound)

**Entrada:** Cambia volumen o activa silencio.  
**Conexión con lo existente:** `Axx.html; 1.AXX/scripts/voice-audio.js; dueño local sound`.  
**Condición de admisión:** Categoría y nivel válidos.

```mermaid
flowchart TD
    A["Cambia volumen o activa silencio"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer categoría y estado"]
    S0 --> S1["Aplicar cambio a dueño de sonido"]
    S1 --> S2["Probar señal solo si se permite"]
    S2 --> S3["Persistir preferencias"]
    S3 --> S4["Verificar silencio o volumen"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Silenciar sonido de AXX sin mutear sistema por error.  
**Fallo o degradación:** Separar TTS, notificaciones y Core Audio.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-38 — Laboratorio visual (lab)

**Entrada:** Muéstrame el estado visual.  
**Conexión con lo existente:** `Axx.FEATURES; 1.AXX/scripts/{phase7-ui,adaptive-performance-engine}.js; localizar dueño lab`.  
**Condición de admisión:** Modo demostración explícito.

```mermaid
flowchart TD
    A["Muéstrame el estado visual"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar demostración"]
    S0 --> S1["Renderizar preview etiquetado"]
    S1 --> S2["Permitir ajuste visual temporal"]
    S2 --> S3["Cerrar y restaurar estado real"]
    S3 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Vista muestra transición y no crea misión ni acción.  
**Fallo o degradación:** Nunca presentar demo como ejecución cognitiva real.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-39 — Aperturas guiadas (tour)

**Entrada:** Enséñame a navegar AXX.  
**Conexión con lo existente:** `Axx.FEATURES y dueño tour de interfaz`.  
**Condición de admisión:** Control presente.

```mermaid
flowchart TD
    A["Enséñame a navegar AXX"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver paso del tour"]
    S0 --> S1["Localizar control de interfaz"]
    S1 --> S2["Presentar guía demostrativa"]
    S2 --> S3["Avanzar por interacción"]
    S3 --> S4["Cerrar sin modificar permisos"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Tour muestra controles reales y permite salir.  
**Fallo o degradación:** Si falta control, mostrar limitación; no activar permisos.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-40 — Try Axx (experience)

**Entrada:** Muéstrame cómo funciona AXX.  
**Conexión con lo existente:** `Axx.FEATURES y dueño de demostración local`.  
**Condición de admisión:** Acción de prueba autorizada.

```mermaid
flowchart TD
    A["Muéstrame cómo funciona AXX"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Abrir demostración etiquetada"]
    S0 --> S1["Solicitar acción local explícita"]
    S1 --> S2["Iniciar countdown existente de 10 segundos"]
    S2 --> S3["Mostrar estado real"]
    S3 --> S4["Finalizar y restaurar UI"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Countdown real y cierre sin efectos ajenos.  
**Fallo o degradación:** No simular otras capacidades como operativas.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-41 — Conectar IA (ai)

**Entrada:** Configura o verifica mi modelo.  
**Conexión con lo existente:** `backend/inference/{provider_settings,router,adapter,vault}.py; 1.AXX/scripts/providers.js`.  
**Condición de admisión:** Permisos de coste y credenciales válidas.

```mermaid
flowchart TD
    A["Configura o verifica mi modelo"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver perfil y modelo de lista real"]
    S0 --> S1["Validar configuración y capacidades"]
    S1 --> S2["Guardar secreto solo en vault"]
    S2 --> S3["Probar conexión autorizada y acotada"]
    S3 --> S4["Registrar ruta efectiva y estado"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Prueba de proveedor con receipt; reinicio conserva perfil.  
**Fallo o degradación:** No reutilizar credencial en otro proveedor ni revelar clave.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-42 — Telegram (telegram)

**Entrada:** Consulta o utiliza Telegram.  
**Conexión con lo existente:** `backend/telegram/; 1.AXX/scripts/telegram-panel.js`.  
**Condición de admisión:** Cuenta autenticada y función concreta implementada.

```mermaid
flowchart TD
    A["Consulta o utiliza Telegram"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver conexión y scopes"]
    S0 --> S1["Consultar estado o contenido autorizado"]
    S1 --> S2["Preparar acción externa con destinatario explícito"]
    S2 --> S3["Solicitar aprobación si aplica"]
    S3 --> S4["Verificar receipt de servicio"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Consultar estado real; pruebas de envío solo con destino de ensayo autorizado.  
**Fallo o degradación:** No enviar mensajes por prueba ni afirmar soporte de llamadas/voz sin evidencia.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-43 — Transferencia con teléfono (transfer)

**Entrada:** Envía este archivo a mi teléfono.  
**Conexión con lo existente:** `backend/mobile/; 1.AXX/scripts/transfer.js; 1.AXX/scripts/mobile-gateway.js`.  
**Condición de admisión:** Dispositivo y scope vigentes.

```mermaid
flowchart TD
    A["Envía este archivo a mi teléfono"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Validar pairing, dirección y archivo"]
    S0 --> S1["Preparar manifest con tamaño y hash"]
    S1 --> S2["Autorizar transferencia"]
    S2 --> S3["Transferir por canal soportado"]
    S3 --> S4["Verificar recepción y hash"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Archivo fixture llega con hash igual sin duplicación.  
**Fallo o degradación:** Reconciliar transferencia parcial; no cambiar de dispositivo.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-44 — Sistema y datos (settings)

**Entrada:** Cambia ajustes o revisa backup.  
**Conexión con lo existente:** `backend/server.py; backend/chat_store.py; backend/inference/provider_settings.py; dueño settings`.  
**Condición de admisión:** Permiso acorde a riesgo y migraciones.

```mermaid
flowchart TD
    A["Cambia ajustes o revisa backup"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Identificar ajuste o tipo de dato"]
    S0 --> S1["Leer estado y dependencias"]
    S1 --> S2["Preparar modificación con revisión"]
    S2 --> S3["Aplicar mediante dueño existente"]
    S3 --> S4["Verificar persistencia o integridad"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambio reversible de preferencia y restauración en sandbox.  
**Fallo o degradación:** No borrar datos ni restaurar backup de producción sin permiso explícito.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-45 — Actividad (inbox)

**Entrada:** Qué está pasando en AXX.  
**Conexión con lo existente:** `backend/agents/events.py; backend/anticipation.py; UI de actividad existente`.  
**Condición de admisión:** Contexto vigente.

```mermaid
flowchart TD
    A["Qué está pasando en AXX"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver scope"]
    S0 --> S1["Leer eventos secuenciados y atención"]
    S1 --> S2["Agrupar y desduplicar"]
    S2 --> S3["Mostrar estado, evidencia y pendientes"]
    S3 --> S4["Actualizar al recibir eventos"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Reproducir evento de tarea y verlo una vez; reconexión consistente.  
**Fallo o degradación:** No mostrar eventos revocados ni presentar progreso ficticio.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-46 — Ayuda (help)

**Entrada:** Cómo utilizo esta función.  
**Conexión con lo existente:** `docs/ y dueño UI help; backend/commands.py para disponibilidad`.  
**Condición de admisión:** Referencia y estado conocidos.

```mermaid
flowchart TD
    A["Cómo utilizo esta función"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver función y versión"]
    S0 --> S1["Consultar documentación local y estado real"]
    S1 --> S2["Explicar pasos y límites"]
    S2 --> S3["Ofrecer navegación a ajustes si procede"]
    S3 --> S4["No ejecutar sin intención"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Ayuda de Computer Use distingue configuración pendiente.  
**Fallo o degradación:** Si documentación difiere de runtime, marcar discrepancia.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### UI-47 — Estado de capacidades (roadmap)

**Entrada:** Qué funciones están disponibles.  
**Conexión con lo existente:** `backend/feature_readiness.py; backend/agents/http_api.py; backend/commands.py`.  
**Condición de admisión:** Snapshot reciente y permisos de lectura.

```mermaid
flowchart TD
    A["Qué funciones están disponibles"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer inventario y registro ejecutable"]
    S0 --> S1["Consultar flags y dependencias por scope"]
    S1 --> S2["Clasificar disponibilidad y nivel de aceptación"]
    S2 --> S3["Mostrar motivo y evidencia"]
    S3 --> S4["Actualizar al cambiar configuración"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Función experimental no aparece como operativa; estado cambia cuando se configura.  
**Fallo o degradación:** No confundir código, documentación, endpoint y aceptación instalada.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-01 — Notch, avatar y Edge Morph

**Entrada:** Habla con AXX desde el notch.  
**Conexión con lo existente:** `1.AXX/scripts/notch/; Axx.html; 1.AXX/scripts/avatar-remote.js`.  
**Condición de admisión:** UI y contexto compartidos.

```mermaid
flowchart TD
    A["Habla con AXX desde el notch"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver presentación y monitor"]
    S0 --> S1["Emitir intención al mismo runtime"]
    S1 --> S2["Suscribir eventos de actividad con scope"]
    S2 --> S3["Adaptar notch/avatar según estado real"]
    S3 --> S4["Cerrar o morph sin perder turno"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Cambiar de notch a avatar durante misión y mantener estado.  
**Fallo o degradación:** No duplicar chat, timers ni servicios; no falsificar actividad.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-02 — Chat directo con agente externo

**Entrada:** Continúa esta conversación de Codex.  
**Conexión con lo existente:** `backend/connect/{service,codex_project,claude_project,antigravity_transport,session_transport}.py; 1.AXX/scripts/axx-connect.js`.  
**Condición de admisión:** Sesión accesible y cuota disponible.

```mermaid
flowchart TD
    A["Continúa esta conversación de Codex"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver proveedor, proyecto y sesión"]
    S0 --> S1["Verificar auth, autorización y transporte"]
    S1 --> S2["Enviar turno con request ID estable"]
    S2 --> S3["Recibir eventos y tool reviews"]
    S3 --> S4["Reconciliar fin y registrar estado"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Turno real en proyecto desechable y reconexión sin doble envío.  
**Fallo o degradación:** No inventar sesión ni reenviar si efecto de envío desconocido.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-03 — Uso, cuotas y simulador de consumo

**Entrada:** Cuánto puedo gastar y qué modelo uso.  
**Conexión con lo existente:** `backend/inference/{budget,router,tier_router}.py; backend/spend_budget.py; backend/connect/subscriptions.py; 1.AXX/scripts/model-profile.js`.  
**Condición de admisión:** Datos vigentes y moneda/unidades correctas.

```mermaid
flowchart TD
    A["Cuánto puedo gastar y qué modelo uso"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Leer precios y métricas configurados con procedencia"]
    S0 --> S1["Distinguir cuota de suscripción, API y estimación"]
    S1 --> S2["Simular tareas y perfiles sin consumir"]
    S2 --> S3["Presentar límites y rutas propuestas"]
    S3 --> S4["Aplicar configuración solo tras aprobación"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Simulación no realiza inferencia; aplicación cambia perfil explícitamente.  
**Fallo o degradación:** Cuota desconocida no se inventa ni se considera ilimitada.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-04 — Workspace staging navegador/ventana/VM

**Entrada:** Trabaja sin interferir con mi escritorio.  
**Conexión con lo existente:** `backend/workspaces/; backend/agents/http_api.py; 1.AXX/scripts/workspaces/`.  
**Condición de admisión:** No fallback entre modos; VM real si se anuncia.

```mermaid
flowchart TD
    A["Trabaja sin interferir con mi escritorio"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar modo y destino compatible"]
    S0 --> S1["Adquirir lease y comprobar aislamiento real"]
    S1 --> S2["Observar estado del recurso"]
    S2 --> S3["Despachar operación con executor y verificación"]
    S3 --> S4["Liberar lease y conservar evidencia"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Operación de prueba en superficie admitida sin interferencia.  
**Fallo o degradación:** Si VM no disponible, explicar; no simular aislamiento ni cambiar a foreground.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-05 — Voz en vivo y ejecución por lenguaje natural

**Entrada:** Pide una acción hablando.  
**Conexión con lo existente:** `backend/speech/; 1.AXX/scripts/{chat-live,voice-conversation,native-speech-stream}.js`.  
**Condición de admisión:** Micrófono, ruta y scope válidos.

```mermaid
flowchart TD
    A["Pide una acción hablando"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Capturar voz en sesión autorizada"]
    S0 --> S1["Transcribir y detectar final de turno"]
    S1 --> S2["Enviar al mismo turn runtime"]
    S2 --> S3["Mostrar permisos y resultados"]
    S3 --> S4["Leer respuesta y manejar interrupción"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Consulta estado y acción fixture por voz con recibo igual al chat.  
**Fallo o degradación:** Dictado no autoejecuta; cancelación de voz no revierte efectos enviados.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-06 — Dibujo y pintura guiada

**Entrada:** Muéstrame dónde dibujar o colorear.  
**Conexión con lo existente:** `backend/drawing_guide.py; backend/guide_plan.py; backend/magic_pen.py`.  
**Condición de admisión:** Ancla, escala y evidencia suficientes.

```mermaid
flowchart TD
    A["Muéstrame dónde dibujar o colorear"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar lienzo o región autorizada"]
    S0 --> S1["Comprender objetivo y dividir en trazos/regiones"]
    S1 --> S2["Generar guía visual validada y anclada"]
    S2 --> S3["Mostrar indicaciones no destructivas"]
    S3 --> S4["Verificar avance y ajustar siguiente trazo"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Guía sigue lienzo al desplazar/zoom; marca región correcta sin pintar automáticamente.  
**Fallo o degradación:** Si pierde ancla, ocultar; no cambiar dibujo original salvo acción aprobada.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-07 — Aplicaciones de oficina y archivos

**Entrada:** Crea este documento o tabla.  
**Conexión con lo existente:** `backend/actions/{office_workflows,file_workflows,powerpoint_workflow,artifact_verification}.py`.  
**Condición de admisión:** Dependencias locales, formato y permiso.

```mermaid
flowchart TD
    A["Crea este documento o tabla"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Seleccionar formato y destino autorizados"]
    S0 --> S1["Preparar contenido y parámetros tipados"]
    S1 --> S2["Ejecutar adaptador disponible"]
    S2 --> S3["Reabrir artefacto y comprobar contenido"]
    S3 --> S4["Devolver ruta y receipt"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Crear documento fixture y comprobar texto/tablas con lectura independiente.  
**Fallo o degradación:** COM/Office no disponible: explicar; no inventar archivo.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

### EX-08 — Navegación, descarga y CDP

**Entrada:** Navega o descarga este recurso.  
**Conexión con lo existente:** `backend/actions/{browser_bridge,browser_tasks,browser_download,browser_pdf}.py`.  
**Condición de admisión:** Sesión, perfil y target vigentes.

```mermaid
flowchart TD
    A["Navega o descarga este recurso"] --> G{"Scope y requisitos válidos"}
    G -->|No| B["Bloqueo explicado; no ejecutar"]
    G -->|Sí| S0["Resolver navegador, perfil y sesión explícitos"]
    S0 --> S1["Observar pestaña/documento y scope"]
    S1 --> S2["Ejecutar paso admitido"]
    S2 --> S3["Verificar URL, estado o archivo recibido"]
    S3 --> S4["Presentar resultados y evidencia"]
    S4 --> V{"Resultado verificable"}
    V -->|Sí| R["Respuesta y evidencia en interfaz"]
    V -->|No| X["Partial, failed o unknown; conservar recibo"]
```

**Aceptación:** Abrir sitio de prueba y descargar fixture con hash.  
**Fallo o degradación:** No tomar cookies privadas ni adjuntar navegador sin autorización.  
**Evidencia mínima:** ID de turno/operación, canal, versión y hash de candidato, estado, datos o efecto observado, reason code si aplica; no contar fixture como aceptación instalada.

## 4. Composición real: escenario de principio a fin

```mermaid
flowchart TD
    A[Usuario pide proyecto Kanban local] --> B[Objetivo, carpeta de ensayo y criterios]
    B --> C[Autopilot y TaskGraph: plan de tareas]
    C --> D[Connect e Infinity: agente y worktree autorizados]
    D --> E[Overseer: eventos y artefactos]
    E --> F[Guardian: comprobar requisitos con tests]
    F --> G{Falta modo oscuro o prueba}
    G -->|Sí| H[Forgotten Work: propuesta de sufijo]
    H --> I[Continuity y Handoff: reconciliar dueño y efectos]
    I --> D
    G -->|No| J[Verificar artefacto y abrir navegador autorizado]
    J --> K[Sentinel: observar UI de prueba]
    K --> L[Magic Pen: guía visual sin tocar controles]
    L --> M[Evolution: experiencia y candidato evaluable]
    M --> N[Chat: resultados, pendientes, evidencias y costes]
```

**Ejecución requerida:** utilizar directorio desechable; insertar un requisito omitido a propósito (no ocultarlo de las pruebas); interrumpir de forma cooperativa un agente de prueba; verificar que no se repite una escritura confirmada; no enviar datos personales. Demostrar desde chat de Windows; el mismo caso no debe declararse aceptado en móvil o voz hasta probar sus canales. Cualquier agente externo no disponible debe producir `BLOCKED` o `PARTIAL`, no una simulación de failover exitoso.

## 5. Cambios concretos por orden de implementación

### P0 — Cerrar el puente de inteligencia

1. Capturar las trazas originales de las cinco peticiones del usuario: autodiagnóstico, modelo, catálogo, visión y estado Sentinel. Correlacionar `request_id`, proveedor efectivo, schema enviado, tool call, decisión, journal y mensaje renderizado. Determinar si el problema está en la ruta de herramientas del proveedor o en el resolver de comandos directos, o en ambas. Mantener caso de regresión exacto.
2. Inspeccionar `chat_tools.catalog()` y `dispatch()`: eliminar el límite fijo de tres por una selección controlada del catálogo ejecutable, conservando la compatibilidad de sus IDs públicos actuales. Registrar descriptores de lectura para el estado OMNIS y los propietarios reales que hoy no estén expuestos; no convertir todos los endpoints en herramientas ni otorgar escritura por catálogo. Adaptar aliases por protocolo. Para consultas locales utilizar funciones del runtime y devolver campos útiles, no JSON truncado.
3. Unificar admisión de turnos en la ruta actual de `server.py`. Eliminar incompatibilidades innecesarias solo después de implementar el chequeo compuesto de scopes, leases, sensibilidad y destino. No retirar una barrera de seguridad sin su sustitución comprobada. Mantener contratos públicos PC/móvil y añadir campos de forma compatible.
4. Cerrar tool result loop en el puente existente, con límites, identidades por paso y respuestas locales. Adaptar el resultado de cada proveedor; verificar que `finish_reason`, content blocks y tool results sean interpretados correctamente. Resultados con aprobación pendiente no deben mantener un proceso o reserva indefinidamente; persistir estado, liberar recursos, reanudar tras revisión.
5. Verificar `omnis_overview` y `SentinelService.status(cid)`; resolver la inconsistencia `sources/grants` si se confirma. Usar estados reales por conversación. En `prompts.py`, añadir contexto operacional dinámico mediante el compositor actual, sin mezclar permisos con preferencias del usuario.
6. En `chat-workspace.js` y dueño real del chat, mostrar mensaje final basado en evidencia; conservar el botón o enlace interno a Comandos como detalle secundario. El mensaje genérico de bloqueo deberá indicar razón y siguiente acción. No pegar el raw JSON como respuesta principal ni ocultar campos críticos por truncamiento.

### P1 — Integrar familias, no reescribir módulos

Conectar primero las consultas de estado, Sentinel y agentes. Después los flujos de Magic Pen, CUA/Computer Use, ACTs, Code Studio, Autopilot, Continuity y Evolution. Después voz, móvil, MCP, integraciones y herramientas locales. Para cada familia, localizar el dueño que ya utiliza su UI directa; reutilizar esa implementación en el chat cuando corresponda, manteniendo control visual y local-first. Algunos controles de preferencias, demos y paneles no necesitan pasar por un LLM. El objetivo es que sean utilizables por su interfaz real y por lenguaje natural cuando exista una acción apropiada y segura, no que todos sean herramientas del modelo.

### P2 — Verificación de composición y experiencia

Ejecutar escenarios OM-01/02/15/17/04/05/06/07/08/09/11/18/19, luego la misión compuesta y las pruebas de las familias UI. Probar canales alternativos con los mismos contratos y diferencias de permisos. Probar revocación durante inferencia, cancelación, duplicación de llamada, límite de rounds, cambio de proveedor, resultado parcial, efecto unknown, schema malformado, múltiples tools, ausencia de visión y streaming no compatible. Revisar que UI indique acción, razón, evidencia y siguiente paso. Mantener los controles existentes y el design baseline móvil.

### P3 — Consolidación focalizada

Ejecutar regresiones de módulos tocados, suites compartidas de chat/commands/Connect/router/memory/companion, pruebas nativas representativas y profiling breve de CPU/memoria. Si cambia la interfaz, hacer comparación visual. Usar commit limpio y nueva identidad de candidato para cambios materiales; registrar hashes del ejecutable, backend y configuración. No instalar ni publicar sin autorización. Preservar backup, DPAPI, personalización, chats, ACTs y pairing. No hacer otro soak prolongado en esta fase; registrar cualquier aceptación prolongada anterior como evidencia histórica y no transferirla al nuevo candidato.

## 6. Matriz de aceptación y reglas de evidencias

Cada fila de la matriz debe corresponder a una ficha de este documento o a una función adicional descubierta por el inventario dinámico. Una ficha puede tener varios casos por canal/modelo. Columnas obligatorias: ID, capacidad, interfaz, proveedor efectivo, tipo de prueba, caso, postcondición, estado, reason_code, evidence_ref, commit, build_hash, fecha, pendiente. Aceptación diferenciada: SOURCE, FIXTURE, INTEGRATION, NATIVE, INSTALLED, LIVE_PROVIDER; estados PASS/PARTIAL/FAIL/BLOCKED/NOT_RUN. Nunca inferir un PASS instalado de un test de contrato. Para lectura, cotejar con el propietario de datos o fuente independiente; para acción, observar el efecto; para UI, observar la superficie; para memoria, reiniciar y consultar; para agentes, comparar journal y artefacto real. Mantener `unknown` y `cancelled_with_effects` como estados distintos.

| Caso mínimo transversal | Verificación |
|---|---|
| Preguntar modelo efectivo | Comparar con route receipt; si REFLEX, indicar no inferencia. |
| Pedir catálogo | Comparar herramientas enviadas al modelo con registro ejecutable y permisos del turno; no lista inventada. |
| Consultar estado Sentinel | Datos y fuente en chat, no solo receipt; sin permiso de escritura ni gasto. |
| Preguntar por pantalla | Fixture con etiqueta única y cambio de ventana; distinguir observación UIA vs imagen. |
| Visión + herramienta | Combinar solo grants válidos, ancla fresca y destinatario autorizado. |
| Múltiples tools | Dos consultas y una escritura de prueba, IDs únicos, continuidad de resultados, idempotencia. |
| Error y permisos | Falta grant, flags OFF, budget, proveedor caído, schema inválido y target ambiguo; razón diferenciada. |
| Revocación durante turno | Cancelar lease y descartar contexto/resultado revocado sin transmitirlo nuevamente. |
| Efecto desconocido | Journal no permite replay; reconciliación por adaptador o revisión. |
| Streaming y cancelación | Argumentos completos antes de dispatch; estado visible; cancelación cooperativa. |
| Móvil y voz | Permisos del canal y resultado coherente con escritorio; pruebas físicas cuando proceda. |
| Aprendizaje | Experience ID + evaluación persistente; promoción general bloqueada sin evidencia suficiente. |
| Agentes | Sesión real, checkpoint, transferencia autorizada, verificación independiente. |
| Rendimiento | Comparación breve con misma carga y configuración; no aumentar loops/RAF por nuevos conectores. |

## 7. Entrega esperada

- `docs/integration/AXX-FUNCTIONAL-FLOWS.md` (adaptación de esta especificación al código implementado).
- Inventario derivado de Axx.FEATURES, catálogo de comandos, servicios y APIs reales; diferencias de documentación explicitadas.
- Matriz CSV/JSON de aceptación con todas las fichas, recibos sanitizados y capturas de UI.
- Mapa de cambios por archivo, causa raíz y evidencia antes/después.
- Commit, hashes, build manifest, regresiones y bloqueos. Prioridad al usuario real, sin declarar completado lo que no se pudo ejecutar.

## 8. Fuentes del repositorio

Todas fijadas al commit base `ab66e112da987a6182770797be862b766a550b27`. Son fuentes de arquitectura e inventario, no prueba independiente de la instalación:

- [backend/connect/chat_tools.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/connect/chat_tools.py)
- [backend/server.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/server.py)
- [backend/agents/http_api.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/http_api.py)
- [backend/sentinel.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/sentinel.py)
- [backend/commands.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/commands.py)
- [backend/agents/task_graph.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/task_graph.py)
- [backend/agents/context.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/context.py)
- [backend/agents/events.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/events.py)
- [backend/agents/intelligence.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/intelligence.py)
- [backend/agents/autopilot.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/autopilot.py)
- [backend/agents/overseer.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/overseer.py)
- [backend/agents/continuity.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/continuity.py)
- [backend/agents/mutable_handoff.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/mutable_handoff.py)
- [backend/agents/engineering_supervisor.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/engineering_supervisor.py)
- [backend/agents/evolution_engine.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/evolution_engine.py)
- [backend/agents/anticipation_m15.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/agents/anticipation_m15.py)
- [backend/inference/router.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/inference/router.py)
- [backend/inference/tier_router.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/inference/tier_router.py)
- [backend/chat_store.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/chat_store.py)
- [backend/prompts.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/prompts.py)
- [backend/magic_pen.py](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/backend/magic_pen.py)
- [1.AXX/scripts/chat-workspace.js](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/1.AXX/scripts/chat-workspace.js)
- [docs/FEATURES.md](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/docs/FEATURES.md)
- [docs/UNIFIED-EXECUTION.md](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/docs/UNIFIED-EXECUTION.md)
- [docs/COMANDOS-DESDE-CHAT.md](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/docs/COMANDOS-DESDE-CHAT.md)
- [docs/omnis/INCREMENT-09-NATIVE-ACCEPTANCE.md](https://github.com/luigilaxmaster-coder/AXX/blob/ab66e112da987a6182770797be862b766a550b27/docs/omnis/INCREMENT-09-NATIVE-ACCEPTANCE.md)

**Límites de revisión:** se inspeccionaron los archivos citados y listados de directorios de la rama publicada. No se ejecutó AXX ni se inspeccionó el equipo local, las trazas del usuario ni cada implementación de los 47 controles. Los diagramas especifican el comportamiento objetivo y las conexiones que deben verificarse, no resultados ya alcanzados. Los dueños señalados como candidatos o por localizar se deben confirmar antes de modificar.
