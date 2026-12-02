# Operación Sin Suscripción y Modo Offline Determinista (Level 4)

Cuando Codex y Antigravity están simultáneamente no disponibles (`OFFLINE`, `QUOTA_EXHAUSTED`, `RATE_LIMITED` o sin sesión) y no se autoriza consumo de APIs de pago, AXX Engineering Supervisor entra en **`LEVEL_4_OFFLINE_DETERMINISTIC`**:

- **Continúa activo sin coste de tokens**:
  - Monitor independiente de 8 horas (`scripts/run-omnis-8h-soak.py`, `PID 14456`).
  - Watchdog, registro de incidentes, heartbeats y rotación atómica de vistas compartidas (`build/omnis/soak-8h/` y `build/omnis/infinity-views/`).
  - Sentinel local autorizado y consultas deterministas REFLEX.
  - Pruebas unitarias/integración deterministas, verificación de hashes SHA-256, `PRAGMA quick_check` de SQLite y gestión de checkpoints.
- **Tareas que requieren razonamiento LLM**: permanecen en cola (`queued`) preservando requisitos, presupuesto y checkpoints hasta que se recupere un agente (Level 1/2) o una ruta API autorizada (Level 3: `axx 11` / `axx1` vía Secure Vault DPAPI).
- **Ollama Local opcional**: `OllamaLocalProbe` detecta `ollama` local (`0.32.4`) cuando el daemon está activo; los modelos cuantizados locales son opcionales para tareas ligeras y no sustituyen a Codex, Claude ni Antigravity.
