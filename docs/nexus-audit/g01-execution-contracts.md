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
| `/axx-api/agents/v1/runs/execute-task` | `backend/agents/http_api.py` coteja la aprobación en memoria con operación, tarea, herramienta y parámetros. `TaskGraphEngine` registra la intención duradera y llama al ejecutor; el handler invoca el verificador para la finalización. | El modo lo proporciona el handler por separado. Cotejar vigencia de contexto y aprobación antes del despacho con las mismas invariantes que la ruta del orquestador. |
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

G0 queda documentado para trabajo candidato. G1 y la promoción general siguen abiertos. La matriz distingue trazabilidad parcial de aceptación completa.
