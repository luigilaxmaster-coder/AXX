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
