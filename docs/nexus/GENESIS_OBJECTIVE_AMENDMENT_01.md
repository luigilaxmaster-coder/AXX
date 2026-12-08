# GENESIS_OBJECTIVE_AMENDMENT_01 — Actualización Autorizada del Alcance (2026-12-08)

> **Estado normativo**: Anexo autorizado explícitamente por el propietario sobre la rama `codex/axx-nexus-core-convergence` para complementar [GENESIS_OBJECTIVE.md](./GENESIS_OBJECTIVE.md) **sin alterar ni reescribir** el archivo maestro original (`SHA-256 F889E94D49659BA57946A7C8F78EB37D9F6E4F39847901D0377E1AAB1E1DF361`).

## 1. Criterios eliminados como requisitos obligatorios de aceptación

Por instrucción directa del propietario (`2026-12-08`), dejan de ser condiciones obligatorias de aceptación para el cierre de Project Genesis:

1. **Ensayos prolongados continuos de 2 horas y 8 horas**.
2. **Validación física dual obligatoria en ambas configuraciones Intel Iris Xe y NVIDIA RTX 4060 Ti**.
3. **Acceso o pruebas en otros ordenadores externos** para completar la misión.

## 2. Criterios sustitutos exigibles en el entorno disponible

Estas condiciones se sustituyen por verificación automatizada y reproducible en la estación actual (`codex/axx-nexus-core-convergence`):

1. **Estabilidad y resistencia automatizada**: Soak multi-subsistema continuo de duración razonable (`>= 330 s`) con carga funcional representativa concurrente (SQLite WAL + contención CAS multi-hilo + idempotencia/sincronización de conectores + generación documental verificada PDF/XLSX/DOCX + ejecución `NexusCognitiveRuntime` + heartbeats mesh + recuperación de circuit breakers + reaperturas SQLite `PRAGMA integrity_check`).
2. **Medición de recursos y detección/corrección de fugas**: Registro explícito de RSS, memoria privada, conteo de handles Win32 (`GetProcessHandleCount`) y latencias `p50`/`p95`/`max`, verificando ausencia de crecimiento sostenido tras corregir fugas identificadas (p. ej. limpieza en `finally` de `self._revocation_events` en `backend/agents/nexus_runtime.py`).
3. **Compatibilidad, UI y Runtime Nativo**: Validación completa `validate_companion.py`, Playwright UI/contraste/WebGL/Notch, Ollama local real CPU (`llama3.2:1b` + `qwen2.5:7b-instruct`), compilación limpia Windows (`scripts/build-windows.ps1`) y aceptación UIA Win32 aislada de `Axx.exe` (`consoleWindowCount == 0`, `backendReady: true`).

## 3. Reglas de trazabilidad y honestidad

- Se conservan íntegros los **256 IDs originales** (`F-001..F-065`, `C-001..C-054`, `K-001..K-020`, `S-001..S-038`, `I-001..I-024`, `D-001..D-024`, `B-001..B-031`).
- Ningún requisito puede clasificarse como `PARTIAL` o `BLOCKED` **exclusivamente** por la ausencia de ensayos de 2h/8h o de acceso a ambas PC (`Intel Iris Xe` y `RTX 4060 Ti`).
- Las condiciones suprimidas se registran explícitamente como **limitaciones expresamente aceptadas por el propietario**, nunca como ensayos ejecutados.
- No se reducen los demás criterios funcionales, visuales, de seguridad, ni las puertas vigentes de `AGENTS.md` (créditos `luigilaxmaster-coder`, `mobile/design-baseline.json`, `OMNI` inactivo hasta aprobación visual, OAuth externos reales, pesos `.gguf` no presentes en disco ni hardware móvil físico ausente).

## 4. Decisión arquitectónica vinculada

Ver [ADR-019](../nexus-audit/ADRs.md#adr-019--actualizaci%C3%B3n-autorizada-de-alcance-supresi%C3%B3n-de-soaks-2h8h-y-hardware-dual-correcci%C3%B3n-de-fuga-de-handles-y-reevaluaci%C3%B3n-de-177-requisitos).
