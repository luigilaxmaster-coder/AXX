# AXX Engineering Supervisor — Operación y Contratos

## Comandos verificados

### Ciclo de vida residente (Windows Task Scheduler interactivo, privilegios mínimos)
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/supervisor-service.ps1 -Action install
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/supervisor-service.ps1 -Action start
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/supervisor-service.ps1 -Action status
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/supervisor-service.ps1 -Action stop
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/supervisor-service.ps1 -Action uninstall
```

### Operaciones CLI del supervisor (`scripts/axx-supervisor.py`)
```powershell
python scripts/axx-supervisor.py probe-agents
python scripts/axx-supervisor.py status
python scripts/axx-supervisor.py soak-status
python scripts/axx-supervisor.py soak-stop
python scripts/axx-supervisor.py checkpoints
python scripts/axx-supervisor.py create-task --task-id T-1 --objective "Objetivo" --worktree C:/wt/rama
python scripts/axx-supervisor.py assign --task-id T-1 --agent codex
python scripts/axx-supervisor.py control --task-id T-1 --action pause
python scripts/axx-supervisor.py control --task-id T-1 --action resume
python scripts/axx-supervisor.py control --task-id T-1 --action cancel
python scripts/axx-supervisor.py transfer --task-id T-1 --reason QUOTA_EXHAUSTED --to-agent antigravity
python scripts/axx-supervisor.py export-views
python scripts/axx-supervisor.py report
```

## Vistas derivadas de memoria compartida
Generadas únicamente desde el SQLite autoritativo (nunca autoridades paralelas contradictorias) en `build/omnis/infinity-views/`:
`PROJECT-STATE.json`, `REQUIREMENTS.json`, `TASK-QUEUE.json`, `AGENT-STATUS.json`, `CHECKPOINT.json`, `VERIFIED-RESULTS.json`, `HANDOFF.md`, `NEXT-ACTIONS.md`.

Registro compartido del ensayo de 8 h en `build/omnis/soak-8h/`:
`run-manifest.json`, `heartbeat.json`, `agent-status.json`, `task-queue.json`, `checkpoints.json`, `metrics.jsonl`, `metrics.csv`, `incidents.jsonl`, `phase-results.json`, `handoff.md`, `soak-status.json`, `SOAK-REPORT.md` (y `soak-final-receipt.json` al completar las 8 h reales).
