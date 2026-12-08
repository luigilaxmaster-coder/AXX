# G0 y G1 · Contratos del candidato

## G0 · Base de trabajo

- Rama `codex/axx-nexus-core-convergence`. OMNIS `ec459ef5eafb95d0b14a1b9525e072bd08c9808c` y VIE `91208d0562d3ffc8862aec89fc044245e58ae9a3` son ancestros del candidato. El merge de código fue `97a70f3` y la primera corrección G1 fue `e458b996d450fbbefa89b42eb7269298f0bcbc29`.
- Paquete `C:\Users\luigi\Desktop\1212`: las 16 entradas de `MANIFEST.sha256` coinciden. SHA-256 del manifiesto `9ae6b1c158400013717732da25549a3bc6c9a0f6bb1b174b715e53ac445a8bd5`.
- Durante el cotejo, el checkout original reportó 47 entradas en `git status --porcelain`. Esa copia y las ramas laterales tienen trabajo sin incorporar. Usar el worktree de convergencia como base del incremento.
- Runtime observado el 5 de diciembre de 2026: `Axx.exe` 0.23.19, SHA-256 `007C25D7C33C60F684CD76562549EE2A7CC5B4D658FD1E3B116AF19A61A67587`. Backend SHA-256 `EDFEEDB4340B87A41315CDFD2F4599E7392FE406967872A7CA07A67A5AA6634F`. Falta un recibo que vincule esos binarios al candidato. Android fuente 0.2.32, código 53.
- El recibo companion anterior pasó la comprobación de 287 entradas sobre `ccefbd2`. El gate se repitió y pasó sobre `e458b99`. El [recibo nuevo](./evidence/companion-validation-g01.json) es idéntico en bytes porque el cambio de TaskGraph está fuera del inventario de entradas del gate. El ledger registra el log de la nueva ejecución y la suite que sí comprueba TaskGraph.

## G1 · Rutas observadas y autoridad

| Ruta | Admisión y ejecución observadas | Lo que falta para converger |
|---|---|---|
| `/axx-api/commands/*` | `backend/server.py` recibe el canal. `backend/commands.py` guarda preparación, modo, parámetros, caducidad y revisión. `CommandService.execute` verifica guardas al obtener el turno del ejecutor y llama `ActionExecutor.execute_action`. | Contrastar qué adaptadores y canales pueden entrar antes de unificar tipos. Mantener el diario y los IDs de operaciones existentes. |
| `/axx-api/agents/v1/runs/execute-task` | Desde `2fb5505`, la entrada usa `MultiAgentOrchestrator.dispatch_approved_task`. El modo se fija durante la revisión. La comprobación de contexto usa la transacción del lease cuando TaskGraph y EventHub comparten la base SQLite. El handler usa el verificador existente. | Faltan autoridad de capacidad/recurso, precondiciones compartidas, cancelación después del lease y replay durable de verificación. |
| `MultiAgentOrchestrator.dispatch_approved_tool` | `backend/agents/orchestrator.py` comprueba `EventHub.run_context` antes de tomar el lease y luego llama al callback admitido. | Revisar el contrato de cada callback y cómo se vincula la revisión al acto de despachar. Guardar decisiones duraderas antes de habilitar reanudación automática. |
| `/axx-api/actions/execute` | `backend/server.py` limita la ruta anterior a dos herramientas de lectura, `system_telemetry` y `process_state_inspector`. | Preservar el contrato de lectura legado y contabilizarlo en el inventario. |
| Android Work y misiones | TLS y credencial de dispositivo en `backend/mobile/`. El gateway guarda dueño y consulta permisos. El catálogo revalida la autorización remota antes de despachar. | Separar las pruebas de revocación del comando individual, el permiso `tools.control` y la sesión de misión. Falta medir el caso físico y definir cuándo se considera admitida una operación concurrente con revocación. |
| Connect / MCP | `backend/connect/registry.py` describe y valida herramientas. `backend/actions/tools.py` conserva el catálogo ejecutable. `backend/commands.py` materializa adaptadores del catálogo, MCP y capacidades generadas. | Inventariar equivalencias y permisos por adaptador. Los manifiestos de proveedor y los grants siguen siendo autoridades distintas. |
| Sentinel, guía, dictado, avatar y Notch | Observan o proyectan, con contratos propios. `AttentionGuardian` arbitra el foco. | Comprobar separación entre representación, propuesta y despacho mediante escenarios E01, E02 y E12. Mantener el modo de dictado por separado del canal de voz. |

## Primer incremento · Admisión de modo en TaskGraph

El TaskGraph registraba estado `running`, operación y número de intento antes de que el ejecutor rechazara un modo incompatible. La corrección usa `resolve_mode` antes de `lease_and_start_task`. El test comprueba que `isolated` deja intacto el nodo de escritura y que un segundo pedido válido usa el intento 1 y crea un solo archivo en un directorio temporal. La verificación de modo del ejecutor sigue activa y no se añadió fallback. El cambio no requiere migración ni cambia `/v1` del compañero. Para revertir el incremento, revertir `e458b99` como commit independiente y volver a ejecutar la prueba de TaskGraph.

## Siguiente incremento · Contrato de admisión

1. Usar una sola representación interna para la decisión de despacho. Identificar canal, principal, revisión de contexto, operación, capacidad, parámetros normalizados y modo. La interfaz de cada canal se adapta a ese contrato sin aceptar campos de autoridad de clientes o modelos.
2. Llevar a la entrada HTTP de Acts la validación de contexto que ya usa el orquestador. Verificar la decisión vigente junto con la preparación y antes del efecto. Probar revocación entre preparación y despacho, cambio de parámetros y modo, y repetición de un ID.
3. Conservar la secuencia decisión vigente → intención persistida → efecto → verificación → recibo. Un rechazo antes de intención no consume intento. Una interrupción con efecto incierto queda en `UNKNOWN` hasta conciliación. El test de modo cubre el primer caso y las pruebas de recuperación de TaskGraph y Continuity cubren casos locales del segundo.
4. Vincular al mismo ID los resultados de catálogo, TaskGraph, EventHub y Continuity dentro de un fixture de aceptación. Revisar la atomicidad antes de añadir callbacks de producción o reanudación externa.

## Segundo incremento · Revisión y contexto en Acts HTTP

`2fb5505` reutiliza aprobaciones del orquestador, espera las lecturas activas en `ActionExecutor` y después valida el contexto original junto al lease. La resolución repetida de una aprobación de tarea caducada se rechaza. Si ya existe un recibo del ejecutor o el ID pertenece a otro nodo, se pide consultar el diario sin registrar otro intento. Tras una ejecución verificada, `GET runs/status` y `GET actions/operations` devuelven el mismo ID en el fixture HTTP. El evento de aprobación muestra el modo y conserva los parámetros fuera de la proyección SSE.

| Dato | Autoridad observada | Límite |
|---|---|---|
| Canal y sesión del host | `AxxBridgeHandler` valida canal autorizado | La etiqueta `actor` de la solicitud es descriptiva. Falta identidad granular por persona/recurso |
| Conversación, Act y revisión de tarea | `TaskGraphEngine.get_graph` y `get_task` | El grafo conserva owner y versión de nodo. Falta unir el proyecto y la versión de capacidad del catálogo |
| Contexto y generación | `EventHub.require_run_context` y `backend/agents/context.py` | El runtime usa el binding original. El acceso aislado de ensayo con bases separadas no comparte transacción |
| Aprobación y expiración | `MultiAgentOrchestrator` | En memoria. Tras reinicio se necesita revisión vigente, junto con el estado del recibo antes de reintentar |
| Efecto y verificación | `ActionExecutor` y `IndependentVerifierService` | El ejecutor valida entradas y efectos, TaskGraph conserva la verificación separada. Falta autoridad y preflight común por adaptador |
| Pantallas y consultas | Activity de Acts, `runs/status`, `actions/operations`, EventHub SSE | Prueba local de correlación. Proyección de cancelación y replay después de reinicio pendiente |

La revisión independiente encontró dos casos abiertos tras la corrección. Las precondiciones de los adaptadores todavía pueden fallar después del lease. La ruta separada `/runs/cancel` todavía no comparte el token de cancelación del ejecutor. El incremento rechazó cambios de tarjeta después del lease y reutilización de IDs existentes. Queda pendiente comprobar resultado y estado para cancelación durante un efecto. G0 y G1 siguen abiertos.

## Tercer incremento · Cancelación y recuperación de Acts HTTP

En `12094f7`, `/runs/cancel` escribe la solicitud en TaskGraph y la comunica al ejecutor activo. Un lease pendiente de resultado conserva `running` con `cancel_requested: true`. `runs/status` mantiene el mismo ID del diario. La conciliación tras salida de proceso considera primero la cancelación y conserva la evidencia de un recibo real. Si falta recibo, `unknown` impide ejecutar de nuevo. Un veredicto tardío no reemplaza la cancelación que ya ganó la transición.

| Caso probado | Observación |
|---|---|
| Cancelación antes del lease | Cero intentos, sin recibo y sin archivo |
| Cancelación entre lease y efecto | Un intento administrativo, recibo `not_attempted` y sin archivo |
| Cancelación después del efecto confirmado | Un recibo, archivo intacto y `cancelled_with_effects` |
| Salida de proceso tras guardar efecto y solicitud | HTTP concilia el mismo ID sin volver a despachar |
| Reapertura con solicitud y sin recibo | `unknown`, sin reintento automático |

Revisión independiente de solo lectura: la respuesta de verificación negativa podía devolver un estado anterior. La corrección vuelve a leer el nodo y la suite HTTP cubre veredictos favorables y desfavorables. Los resultados están en `GENESIS-CANCEL-HTTP`. Permanece abierta la autoridad por recurso y versión, además del replay general de estados y eventos. El signal activo pertenece al TaskGraph del runtime del host. Los callbacks antiguos y otros workers requieren validación propia.

## Cuarto incremento · Autoridad de escritura de artefactos

| Punto de control | Contrato observado |
|---|---|
| Revisión HTTP | La tarjeta de `file_artifact_writer` toma el contrato `axx.artifact.write` del catálogo habilitado, incluyendo ruta relativa directa y máximo de 64 KiB de texto. El registro comprueba un Act habilitado, permiso `axx.computer/files` sobre el recurso y raíces de perfil. La emisión, revisión, destino y esquema quedan fijados por la huella de aprobación. |
| Antes del lease | El orquestador espera el turno del ejecutor y repite alcance, catálogo y precondiciones de archivo. Dentro de `BEGIN IMMEDIATE` se releen `team_chat_v1`, `agent_profiles_v1`, permisos y contexto original. Un fallo deja el intento y el recibo intactos. |
| Ejecución | ActionExecutor coteja el adaptador y destino canónico justo antes de registrar el recibo. La creación protegida por handles y la lectura posterior siguen en el escritor local. |
| Estado y compatibilidad | La respuesta añade metadatos de capacidad a la revisión del escritor. `CommandService` conserva su ruta de usuario y no crea un segundo registro para Acts. Las demás herramientas de Acts mantienen su política actual. |

La revisión independiente detectó que un flag comprobado solo al entrar a HTTP podía cambiar mientras la tarea esperaba. `b702c4c` incorpora esa comprobación al lease. La prueba usa la implementación real de precondiciones y desactiva uno de los flags antes de reclamar la tarea. Ninguno de los dos casos registra intento ni escribe. Se ensayó la reemisión idéntica de permisos y el préstamo de una raíz más amplia rechazada por el perfil. Los fixtures de aceptación ahora otorgan permisos explícitos en el runtime aislado. Los scripts de pruebas con proveedores y host nativo se revisaron sintácticamente y sus ensayos completos siguen pendientes.

## Quinto incremento · Readback, custodia de recibos y verificación en recuperación

| Punto de control | Contrato observado (`c8cb0d6`) |
|---|---|
| Custodia de recibo | `ActionExecutor` vincula cada despacho de `TaskGraphEngine` mediante `operations.task_owner` y `_operation_owner(node)` (`executor_delivery_mode` persistido en `task_graph_nodes`). Comandos ordinarios mantienen `task_owner IS NULL`; un recibo ajeno o sin dueño nunca se adopta en `reconcile_after_crash` ni en `IndependentVerifierService.verify_task` cuando `executor_managed=1`. |
| Readback sin replay | `GET /axx-api/agents/v1/runs/operation` exige `run_id`, `task_id`, `operation_id`, diario compartido con `ActionExecutor` y `EventHub.require_run_context` en la misma transacción; devuelve proyección sin parámetros ni bytes del artefacto y sin reintentar el adaptador. `GET /axx-api/agents/v1/runs/status` revalida igualmente `require_run_context` cuando existe `conversation_id`. |
| Verificación en recuperación | `reconcile_after_crash` pasa despachos vinculados con recibo `succeeded` a `verifying` (`verifying_from_journal`), y `POST /runs/reconcile` invoca `_verify_dispatched_task` (`observe_owned` sobre el artefacto en disco + `complete_verified_task` con `_expected_operation` y revalidación de contexto en `BEGIN IMMEDIATE`). Nodos inciertos marcados `is_pure` quedan `unknown` y no admiten reintentos ni siquiera con un `operation_id` nuevo. |
| Migración y rollback | Probado en SQLite aislado desde `2d0afd2` → `c8cb0d6` → `2d0afd2`: comandos legados conservan readback válido, despachos legados `executor_managed` sin propietario pasan a `unknown`, y el predecesor reabre la base migrada sin errores. |


## Sexto incremento · Autoridad de capacidad en todas las familias de adaptadores (`af7de4f`)

| Punto de control | Contrato observado |
|---|---|
| Revisión y perfil de Act | `CommandService.review_task_action` resuelve el comando tipado desde `ADAPTERS` y valida su esquema real antes del despacho; `ActInferenceService.task_action_authority` exige `enabled`, no `draining`, `foreground_policy != 'deny'`, runtime compatible (`isolated_vm` / `browser`), `allowed_roots` en archivos, `image_authorized` en `desktop.ground`, `axx.commands` para lectura/utilidades y scope explícito `axx.commands/system_command` para comandos de sistema. |
| Contrato esperado en ejecutor | `MultiAgentOrchestrator` fija `_expected_contract` sobre `(tool_name, version, canonical_inputs)` al aprobar y releer en `BEGIN IMMEDIATE`, y `ActionExecutor._execute_action` bloquea cualquier divergencia antes de registrar efectos o consumo de intento. |
| Orden terminal en `act_computer` | `act_computer.py` persiste `'run.completed'`, `'run.cancelled'` o `'run.failed'` antes de transicionar `run['state']`, eliminando la lectura transitoria sin evento terminal en polling HTTP. |
| Cobertura verificada | `test_g1_capability_authority` 4/4, regresión G1 119/119 (3 env-skipped), `backend/actions/tests` 41/41 y gate companion PASS sobre 287 entradas (`genesis-g1-authority-all-companion.json`). |
