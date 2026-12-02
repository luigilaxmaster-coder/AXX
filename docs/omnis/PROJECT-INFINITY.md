# AXX OMNIS — Project Infinity

Sistema permanente de continuidad técnica multi-agente para AXX (`codex/axx-omnis`), diseñado para coordinar **Codex** (`codex-cli 0.160.0`) y **Antigravity** (`agy 1.5.20`), transferir trabajo de forma verificable ante límites de uso y mantener las operaciones deterministas (soak test de 8 horas, telemetría, watchdog, pruebas, compilaciones y checkpoints) activas sin depender de ninguna conversación, suscripción ni proveedor concreto.

## Arquitectura integrada

- **Autoridad de estado**: `backend/agents/engineering_supervisor.py` (SQLite WAL en `%LOCALAPPDATA%\Axx\evolution3\infinity_supervisor.db`), reutilizando `MutableHandoffCoordinator`, `EvolutionEngine`, `SelfDevelopmentPipeline`, `audit_forgotten_work` y `IntelligenceTierRouter`.
- **Transportes oficiales**: `backend/agents/agent_transports.py`:
  - `CodexTransportAdapter` (`codex exec --json`, `codex-cli 0.160.0`).
  - `AntigravityTransportAdapter` (`agy -p ... --output-format json`, `1.5.20`).
  - `OllamaLocalProbe` (`ollama 0.32.4` local opcional, sin asumir paridad con agentes completos).
- **Runtime HTTP en vivo**: montado en `EvolutionHttpRuntime` (`backend/agents/http_api.py`) bajo `/axx-api/agents/v1/supervisor/*` (`status`, `tasks`, `agents`, `tasks/create`, `tasks/assign`, `tasks/control`).
- **Proceso residente independiente**: `scripts/axx-supervisor.py` + `scripts/supervisor-service.ps1` (Programador de tareas de Windows con `LogonType=Interactive` y `RunLevel=Limited`, sin privilegios de administrador y nunca como servicio oculto).
- **Ensayo compartido de 8 horas**: enlazado cooperativamente a `scripts/run-omnis-8h-soak.py` (instancia única activa `PID 14456`, espejo atómico en `build/omnis/soak-8h/`).

## Niveles de continuidad

1. **LEVEL_1_PARALLEL_CODEX_ANTIGRAVITY**: desarrollo paralelo sobre worktrees/ramas aislados con leases y detección previa de conflictos.
2. **LEVEL_2_SINGLE_AGENT**: el agente disponible continúa únicamente el sufijo pendiente tras reconciliar el lease del agente interrumpido.
3. **LEVEL_3_API_ONLY**: Ollama Cloud (`axx 11`) y Claude Console (`axx1`) vía Secure Vault DPAPI dentro de los presupuestos autorizados.
4. **LEVEL_4_OFFLINE_DETERMINISTIC**: soak test, watchdog, telemetría, REFLEX, pruebas deterministas, verificación de hashes, checkpoints y vistas compartidas sin gasto de créditos.

## Evidencia verificada
- `backend/tests/test_project_infinity.py`: 3/3 aprobados (failover 15 pasos, conflicto de worktree paralelo, bloqueo de reactivación de canceladas, rutas HTTP y reparación de incidentes).
- `scripts/verify-infinity-failover.py` → `build/omnis/increment-07/infinity-failover-receipt.json` (`PASS_15_STEP_INFINITY_FAILOVER`).
