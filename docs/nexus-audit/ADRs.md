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
