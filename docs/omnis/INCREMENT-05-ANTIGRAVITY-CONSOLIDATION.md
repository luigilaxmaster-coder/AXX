# Incremento 05 — Consolidación Antigravity, Proveedores Reales y Reconciliación Android 0.2.30

Rama `codex/axx-omnis`, worktree `C:/Users/luigi/.codex/worktrees/axx-omnis/axx2`.
Relevo técnico desde el checkpoint de Codex `e3bd828` (fuente aceptada `c70cadc81c5a0e1e9c401757d5bf767e2f66637c`).
Ninguna instalación estable fue reemplazada ni publicada sin autorización.

## 1. Diagnóstico Ollama Cloud (HTTP 401), Secure Vault y Proveedores Reales

- **Causa raíz de `axxx3` HTTP 401**: `GET https://ollama.com/api/tags` y `GET https://ollama.com/v1/models` son endpoints públicos (devuelven HTTP 200 sin autenticación). La comprobación contra `/v1/chat/completions` confirmó que la clave previa de `axxx3` estaba rechazada; su outbox (`omnis-handoff-paid-0`), reserva (`0,000413 USD`) y recibo histórico se preservaron intactos sin reenvío.
- **Nueva conexión `axx 11` (`ollama_cloud`, `https://ollama.com/v1`, `gemma4:31b`)** introducida mediante la superficie local protegida `scripts/axx-vault-entry.py` (campo enmascarado `type="password"` sobre `127.0.0.1` con token de un solo uso, nunca en chat ni logs) y cifrada con Windows DPAPI (`AXXVAULT1`).
- **Secure Vault (`backend/inference/vault.py`)**: añadidos `revoke`, `quarantine_corrupt` y exportación/importación portátil cifrada (`AXXPORTABLE1`, AES-256-GCM + PBKDF2-HMAC-SHA256) manteniendo DPAPI por usuario, ACL restrictivas y escrituras atómicas.
- **Recibo real `build/omnis/increment-05/providers-live-receipt.json` (`PASS_LIVE_OLLAMA_AND_CLAUDE`)**:
  - **Ollama Cloud (`axx 11` / `gemma4:31b`)**: 24 modelos descubiertos, inferencia (`575.4 ms`), **streaming SSE real** (13 deltas, `TTFT 375.0 ms`, `total 485.0 ms`), **tool calling real** (`get_omnis_status`), **visión real** (`Blue` sobre PNG 8×8). Coste estimado acumulado: `0,000077 USD` (límite `0,25 USD`).
  - **Claude Console (`axx1` / `claude-sonnet-5-5`)**: 14 modelos descubiertos, inferencia (`591.9 ms`), **streaming SSE real** (`TTFT 516.0 ms`, `total 578.0 ms`), **tool calling real**, **visión real**. Coste estimado acumulado: `0,001874 USD` (límite `0,50 USD`).
  - **Persistencia tras reinicio**: subproceso Python limpio sin variables `AXX_API_*` cargó ambas claves DPAPI y obtuvo `RESTART_OK` de `axx 11` y `axx1` sin reintroducir credenciales.

## 2. Streaming Real, Intelligence Router y Optimización Sentinel

- **Streaming SSE real (`backend/inference/router.py`)**: `http_stream_transport` + `Router.chat_stream` soportan OpenAI/Ollama Cloud y Anthropic SSE con `ttft_ms`, cancelación por línea, límite de 7 MiB y buffering estricto de `tool_calls` (rechaza JSON parcial para no ejecutar argumentos incompletos).
- **Intelligence Tier Router (`backend/inference/tier_router.py`)**: niveles `REFLEX` (local determinista), `OPERATOR` (`axx 11`), `ARCHITECT` (`axx1`) y `FUTURE_GPT`, configurables por subsistema en SQLite sin perder memoria ni misiones al cambiar de proveedor/modelo.
- **Pool residente UIA/Captura (`backend/actions/uia_resident_pool.py` + `uia_resident_worker.ps1`)**: elimina la compilación C# `Add-Type` y arranque de PowerShell por llamada para lecturas (`read_content`, `capture`) manteniendo procesos aislados para mutaciones.
  - Benchmark (`build/omnis/increment-05/sentinel-resident-pool-benchmark.json`): arranque frío `1447.43 ms` → 20 llamadas calientes **P50 `0.23 ms` / P95 `0.34 ms` / P99 `0.50 ms`**.

## 3. Cerebro Operativo OMNIS

- `backend/agents/autopilot.py`: scheduler residente con ciclo completo, prioridades, dependencias, presupuestos, límites de iteraciones, detección de estancamiento, prioridad humana y barrera de no reactivación de misiones canceladas.
- `backend/agents/forgotten_work.py`: detector general de implementaciones parciales (`NotImplementedError`/`pass`), símbolos faltantes o desconectados, tests ausentes y regresiones de prefijo confirmado; hallazgos del modelo etiquetados como `hypothesis` (`pending_review`), sin convertir TODOs arbitrarios en obligaciones.
- `backend/agents/mutable_handoff.py`: leases y fencing tokens monotónicos para transferencia de propiedad de worktrees/recursos con verificación de artefactos confirmados y preservación de operaciones `unknown`.
- `backend/agents/evolution_engine.py`: ciclo continuo (Experience Collector, Failure Intelligence, Candidate Generation, Champion-Challenger con holdout >= 3 casos nuevos, Shadow, Canary, Promoción autorizada, Cuarentena y Rollback automático) con bloqueo de modificaciones a seguridad/verificadores.
- `backend/agents/self_development.py`: pipeline Incidente → Diagnóstico → Especificación → Rama aislada → Tests → Auditoría independiente → Candidato de actualización (bloqueando archivos de seguridad/vault).
- `backend/agents/cua_effects.py`: adaptador de efectos CUA mediante `ActionExecutor` + broker único, matriz de compatibilidad explícita, prohibición de fallback silencioso background→foreground y retorno de foco acotado.
- `backend/agents/magic_pen_live.py`: generación real de `GuidePlan` por LLM + reanclaje semántico ante movimiento/DPI.
- `backend/agents/anticipation_m15.py`: perfiles Discreto/Copiloto/Full + compuerta estricta `M15` / `SOURCE_PLANNING_READY`.

## 4. Reconciliación Android 0.2.30 (Widgets de Claude)

- Recuperada e integrada la rama `claude/phone-custom-widgets-d8d89d` (`bcfd0e3`, Android `0.2.30` / `versionCode 51`) mediante merge limpio (`4615de6`), reconciliando la divergencia `0.2.15/36` vs `0.2.30/51` detectada en el Samsung físico:
  - Widgets nativos Android (`AxxLyricsWidget`, `AxxAgentsWidget`, `AxxAvatarWidget`, `AxxChatWidget`, `AxxMediaWidget`, `AxxStatusWidget`, `AxxTelegramWidget`, `AxxRemoteWidget`, `AxxShortcutWidget`, `AxxKeyboardWidget`, `AxxTouchpadWidget`), Lyric Motion Engine (16 estilos, 224 layouts, Motion Studio, living backdrop & glow, paletas) y backend `media_lyrics.py` + `mobile/widgets.py`.
  - Contrato compartido preservado con `omnis_status`, `widgets`, `lyrics` y `mission_continuity`.
  - Verificación: `39 passed` (`test_widgets.py` + `test_media_lyrics.py`) y `PASS: lyric motion engine (224 layouts, 16 styles)`.

## 5. Prueba Maestra OMNIS (`PASS_MASTER_OMNIS_ACCEPTANCE`)

- `scripts/verify-omnis-master-acceptance.py` → `build/omnis/increment-05/master-acceptance-receipt.json`:
  - Misión compuesta → prefijo confirmado por agente 1 → omisiones detectadas por Guardian (`disconnected_symbol`, `missing_tests`, `partial_implementation`) → handoff mutable con fencing token 2 → **Ollama Cloud (`axx 11`)** genera `GuidePlan` en vivo y ancla objetivo → **Claude Console (`axx1`)** confirma sufijo → Autopilot completa solo el sufijo sin tocar prefijo confirmado → Evolution evalúa en 3 casos holdout y promociona estrategia → M15 ready → reinicio en subproceso limpio recupera misión sin repetir efectos y conserva claves DPAPI (`STORED_PROTECTED`).

## 6. Pendientes explícitos para autorización / hardware físico

- **Soak test de 8 horas reales del host Tauri completo** (requiere ventana de ejecución continua de 8 h).
- **Compilación de instalador Windows release + APK Android 0.2.31+/code 52+ y validación física sobre el Samsung SM-A217M** (requiere autorización explícita antes de sustituir la instalación estable o instalar APK).
- **Listener del gateway instalado** (diagnóstico previo: el servicio estable no tenía listener activo en el puerto configurado; requiere arrancar/actualizar la instalación estable autorizada).
