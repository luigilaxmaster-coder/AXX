# Protocolo Multi-Agente de Handoff y Failover (Codex ↔ Antigravity)

## Estados normalizados de agentes
`AVAILABLE`, `RUNNING`, `WAITING`, `RATE_LIMITED`, `QUOTA_EXHAUSTED`, `AUTH_REQUIRED`, `BLOCKED`, `INTERRUPTED`, `OFFLINE`, `UNKNOWN`.

## Reglas obligatorias de transferencia
1. **Propiedad verificable**: un recurso/worktree no puede transferirse mientras el propietario anterior mantenga un lease activo o siga escribiendo (`PRIOR_OWNER_STILL_MUTATING`).
2. **Fencing tokens monotónicos**: cada adquisición o transferencia incrementa el `fencing_token`, invalidando automáticamente escrituras tardías del agente previo.
3. **Protección de prefijo confirmado**: antes de transferir y antes de completar, se recalculan los SHA-256 de todos los artefactos confirmados (`CONFIRMED_ARTIFACT_DRIFT` bloquea la transferencia).
4. **Preservación de efectos `unknown`**: las operaciones inciertas se conservan sin reintento automático.
5. **No reactivación de canceladas**: una tarea `cancelled` nunca puede reanudarse ni transferirse automáticamente (`CANCELLED_TASK_BLOCKED`).
6. **Exclusividad física**: dos agentes no pueden controlar simultáneamente el cursor físico, el mismo worktree, el Samsung físico, la instalación estable ni dos monitores de soak.

## Verificación de failover (15 pasos)
Verificado en `scripts/verify-infinity-failover.py` → `build/omnis/increment-07/infinity-failover-receipt.json` (`PASS_15_STEP_INFINITY_FAILOVER`).
