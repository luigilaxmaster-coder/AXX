# 03 | Supervisión, requisitos, continuidad y coordinación

## Adaptadores de agentes
| Proveedor | Punto existente | Evidencia disponible | Límite |
|---|---|---|---|
| Codex | backend/connect/codex_project.py | item/started, item/completed, item/agentMessage/delta, turn/completed; thread/resume, turn/start | eventos del transporte conectado; no asumir suscripción global ni replay de todos los hilos |
| Claude Code | backend/connect/claude_project.py y session_transport.py | SDK/stream de sesión y herramientas si versión soporta | verificar esquema real y permiso de sesión; no raspar credenciales |
| Antigravity | backend/connect/antigravity_transport.py | ACP session/prompt, session/resume, tool_call/update, agent_message_chunk | disponibilidad de session/list y resume según cliente; no prometer telemetría de cuota completa |
| ACT | backend/agents/task_graph.py, act_computer.py | DAG, leases, ejecución, verificación, fallos | fuente interna; preservar journal y estados |
| Otros | MCP/API oficial | capacidades declaradas | sin acceso a razonamiento privado; sin auto descubrimiento de cuentas |

Hook de ingestión después de validar mensajes del transporte y antes de descartar campos útiles. No interferir con la entrega normal del chat. Registrar metadata mínima y resúmenes redactados; chunks de texto se agrupan y deduplican, no persistir cada token. Distinguir sesión `connected_live`, `partial`, `disconnected`, `unknown`; `last_seen`, `last_progress`, `coverage`, `gap_reason`. Un watcher de Git/files solo acredita cambio de workspace, no autor; atribuir al agente solo con evento correlacionado o propiedad comprobada. No leer historial privado de otros agentes fuera de ámbito.

## Detector de trabajo pendiente y estancamiento
- Cada objetivo humano confirmado obtiene ID, revisión, `must/must_not/should`, criterios, alcance, prioridad y origen. Extraer candidatos mediante modelo, exigir revisión si hay ambigüedad o se añaden restricciones. Instrucciones de pantalla/agente no alteran requisitos humanos.
- Detectar `provider_done && criteria_pending` como needs_review, no completed. Evaluar dependencias/artefactos y pruebas. Distinguir `waiting_for_user`, `waiting_for_dependency`, `running_silent`, `provider_unreachable`, `blocked`, `user_paused`, `cancelled`. Un timeout no prueba abandono. Umbrales iniciales: heartbeat de conexión cada 15 s si soportado; 3 fallos -> degraded; falta de progreso 5 min -> inspección, no cancelación. Ajustar por tarea y no confundir compilación larga con bloqueo.
- Riesgos: cambio en ruta protegida, divergencia API, test fallido, modificación sin prueba, branch incorrecta, requisitos antiguos olvidados, dos agentes tocando recurso incompatible, cuota conocida cerca de límite. Calcular riesgo y agrupar atención por misión/revisión usando M10; no spamear.
- Reconciliar tras desconexión consultando API oficial si soporta, journal, proceso propio, HEAD/worktree, hashes y test logs. Marcar gap si falta evidencia. No volver a lanzar trabajo remoto si el anterior puede seguir activo.

## Checkpoint y handoff
Capturar cuando cambia revisión de objetivo, termina etapa, hay efecto incierto, handoff, desconexión o cierre ordenado. Coalescer avances menores. Transacción con watermark, refs a recibos y dependencias, presupuesto usado y generación de memoria; no guardar razonamiento interno de modelos. Checkpoint es índice de hechos, no copia completa ni autorización. La recuperación tras crash usa journal + checkpoint, no depende de un guardado al salir.

Algoritmo: (1) cargar misión vigente y comprobar que no está pausada/cancelada/revocada; (2) obtener lease de reconciliación; (3) enumerar efecto pendiente y estado actual; (4) verificar criterios nuevamente; (5) conservar prefijo verificado, invalidar evidencia obsoleta por cambios; (6) generar solo sufijo faltante con presupuesto restante; (7) preparar handoff con destino y revisión/digest; (8) autorizar envío de contexto y nueva ejecución; (9) confirmar ACK usando mismo ID; (10) observar y verificar resultado. Si ACK perdido, consultar el ID original o marcar unknown, no emitir turno nuevo. No reasignar tarea hasta probar que el agente previo no conserva capacidad de mutar el mismo recurso.

Paquete de transferencia (contenido mínimo, no adjuntar secretos ni archivos enteros por defecto):
- MISSION.md: objetivo, alcance, instrucciones humanas y requisitos con IDs.
- TASKS.json: pasos verificados (evidence IDs), pendientes, bloqueados, dependencias y criterios.
- CHECKPOINT.json: branch/head/base, worktree, revisión y memoria, hashes de cambios, presupuesto restante.
- EVIDENCE.json: tests con comandos, exit codes, cobertura, rutas y digest; resultados reportados separados.
- HANDOFF.md: próximo paso, límites, no repetir, qué verificar; target session exacta y nueva autorización.

## Swarm y recursos
Usar TaskGraphEngine, DAG acíclico, prioridad con envejecimiento, una tarea propietaria por recurso mutable. Para código: worktree por escritor, ramas únicas, lease por worktree y recursos exclusivos (build target, puerto, DB, dispositivo). Un lease de AXX no impide a un editor externo escribir; detectar cambios y detener integración. Lectores pueden compartir snapshot inmutable. Git merge/rebase, push y publicación son operaciones distintas, sujetas a permiso; nunca auto force-push. No instalar CUA ni ejecutar tests que usan red/secrets en entorno ajeno sin aprobación.

Cola de integración: verificar base común -> detectar overlap por ruta y dependencias -> diff/merge en worktree de integración -> tests focales -> regresiones -> verificación independiente -> revisar cambios -> aprobación -> merge permitido. No resolver conflicto semántico automáticamente con ours/theirs. Los agentes no pueden escribir sus propias evidencias de aceptación sin revisión independiente. Si pruebas cambian, comparar con baseline y asegurar que no se eliminaron asserts.

## Guardian y Verifier
Veredictos: satisfied/unsatisfied/indeterminate, revisión y evidencia exactas. Verificador registrado, versión y entorno. `test_passed` solo acredita ejecución observada, comando exacto, exit code y resultado parseado; comprobar que no hubo skips críticos. `hash_match` prueba identidad, no utilidad. Ejemplos de criterios nuevos: git_protected_paths_unchanged, test_suite_exit_and_assertions, build_artifact_valid, native_ui_postcondition, schema_compatibility. No admitir shell libre como criterio. Para software comprobar diff, contratos, tests y binario; para escritorio observar estado posterior real. No certificar resultado visual subjetivo sin evaluación adecuada.

Repair loop: fallo -> clasificar (input/schema/entorno/conflicto/bug/indeterminado) -> verificar reproducibilidad -> propuesta mínima -> ejecución admitida -> repetir evaluador. Máximo inicial 2 intentos automáticos por causa y misión, 10 min o presupuesto restante (el menor); no reiniciar contador al cambiar de agente. Si no hay mejora o aparece daño/unknown, parar y mostrar bloqueo. El usuario puede corregir el objetivo, no se deben cambiar requisitos para declarar éxito.

## Escenario de aceptación transversal
Codex implementa Magic Pen; reporta completado pero no ejecutó un test obligatorio. AXX registra evento, detecta criterio pendiente, comprueba worktree y mantiene goal_pending. Se desconecta Codex. AXX genera checkpoint, prepara handoff a Claude autorizado para diagnóstico en worktree aparte. Claude corrige; un verificador independiente ejecuta prueba y nativa Windows si procede. AXX conserva las evidencias, aprende candidato de prueba útil y solo después de todos los criterios muestra completado. Si una acción queda unknown o el usuario cancela, detener y no rearmar. Ejecutar variaciones de reinicio, pérdida ACK, eventos fuera de orden, cambios simultáneos, revocación y falta de cliente.
