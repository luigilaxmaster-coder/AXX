# PROJECT RESTORE ∞ — estado y backlog

Documento de control de la recuperación integral de AXX. Complementa, sin sustituir, el estado
canónico de [PROJECT INFINITY](../hyperdrive/PROJECT_INFINITY.md): allí sigue la historia de SKYLINE;
aquí se registran los gates G0–G10 de esta recuperación, su evidencia y lo que falta.

Estados de la matriz: `PASS_REAL` · `PASS_FIXTURE` · `PARTIAL` · `FAIL` · `BLOCKED` · `NOT_TESTED`.
Un fixture, un test de backend o una compilación verde no prueban la función real en el host.

## Dónde se trabaja

- Rama de trabajo: `claude/axx-project-restore-u6yrr5`, creada desde `codex/axx-skyline-final@df3eaf0`.
  PR en borrador hacia `codex/axx-skyline-final`. Nunca se escribe en `codex/axx-skyline-final`, `main`
  ni ramas protegidas, ni se hace force push ni release.
- Entorno de esta sesión: contenedor Linux en la nube. No tiene acceso al Windows del propietario:
  todo lo que depende de la instalación real queda `BLOCKED` con su procedimiento en
  [WINDOWS-HANDOFF.md](WINDOWS-HANDOFF.md).
- Autoría: identidad Git del propietario, sin trailers de coautoría (AGENTS.md).

## Gates

| Gate | Estado | Evidencia / pendiente |
| --- | --- | --- |
| G0 · Identidad del repo y la instalación | **PARTIAL** | Repo verificado (abajo). Instalación real: `BLOCKED`, requiere `scripts/restore/run-g1-windows.ps1` en el host. |
| G1 · AX Connect y catálogo | **PARTIAL** | Transporte real y contrato verificados con Codex 0.160.0 / 0.178.0 en Linux; diagnóstico corregido. Login, turno real e instalación Windows: `BLOCKED`. |
| G2 · Proveedores y selección de modelos | **PARTIAL** | RC-006 corregido en el router; el resto de proveedores está pendiente. |
| G3 · Chat, Magic Pen, LIVE | NOT_TESTED | |
| G4 · Acts, Spaces, Dive, OMNIS, Computer Use | NOT_TESTED | |
| G5 · Inventario de funciones | NOT_TESTED | `PRODUCT_FUNCTION_MATRIX.json` iniciado con AX Connect. |
| G6 · Flujos integrados | NOT_TESTED | |
| G7 · Experiencia visual y sonido | NOT_TESTED | Solo tras estabilizar G1–G4. |
| G8 · Rendimiento y seguridad | NOT_TESTED | |
| G9 · Build candidata | NOT_TESTED | Sin cambio de versión (0.37.1). |
| G10 · Instalación autorizada | NOT_TESTED | Requiere autorización del propietario. |

## G0 · Identidad verificada (2026-12-21)

- `codex/axx-skyline-final` = `df3eaf0b` (remoto). El commit de referencia `95c27153` es ancestro; HEAD
  está 24 commits por delante. `claude/axx-vertex` apunta al mismo commit.
- La instalación declarada `0.37.1@7462e926` es ancestro de HEAD y está **44 commits por detrás**; entre
  ambos entran, entre otros, `bbe0595` (admisión de Codex 0.178.0 y lectura completa del catálogo) y los
  cambios de Acts/OMNIS de hoy. La app instalada no contiene esas correcciones.
- `package.json` declara 0.37.1. No se cambió la versión.
- Las carpetas locales `axx2-*` y `axx-audit-sentinel` no son visibles desde aquí; las ramas remotas
  equivalentes (`feature/axx-freefall-parity`, `codex/axx-graphics-evolution`, `audit/axx-sentinel-*`,
  `codex/axx-nexus-core-convergence`) se usan solo como contexto.

## G1 · AX Connect

Hecho en esta sesión:

1. **Contrato del protocolo** contra el esquema que publica cada binario real
   (`codex app-server generate-json-schema --experimental`): 14 métodos, sus parámetros, 7 tipos de
   respuesta, 6 notificaciones y 5 solicitudes del servidor. **PASS** en 0.160.0, 0.178.0 y 0.179.0
   (`evidence/restore/g1/contract-linux-*.json`). Nivel CONTRACT: no prueba login ni inferencia.
2. **Transporte real** con `CodexProvider.status()` sin autenticación: arranque, `initialize`,
   `config/read`, `account/read` y `model/list` completos. 0.160.0 → 8 modelos, 0.178.0 → 12 modelos,
   0.179.0 → rechazado por versión no verificada (`evidence/restore/g1/transport-linux-*.json`).
   Nivel TRANSPORT en Linux; el catálogo sin sesión es el que publica el runtime, no la habilitación de la cuenta.
3. **Defectos corregidos** (detalle en [ROOT_CAUSE_REGISTRY.md](ROOT_CAUSE_REGISTRY.md)): RC-001 a RC-005.

Pendiente en G1 (todo requiere el host):

- Ejecutar `scripts/restore/run-g1-windows.ps1` y devolver el resumen.
- Login ChatGPT real, `model/list` autenticado y un turno real con «Probar respuesta» en la app.
- Decidir con evidencia autenticada si 0.179.0 entra en `VERIFIED_CODEX_VERSIONS`.
- Instalar una build con estas correcciones (G10, requiere autorización).

## Backlog vivo (prioridad)

1. G1 host: resultados de `run-g1-windows.ps1` → cerrar RC-001/RC-002 en el host.
2. G2: Ollama Cloud (principal), Gemini Native, Hybrid, REFLEX; un único catálogo para Chat, Magic Pen,
   LIVE y Acts; reserva AX Connect 30 % (ya aplicada a Acts por `escalation_capacity`).
3. G3: Chat (historial, streaming, cancelación), Magic Pen, LIVE.
4. G4: Acts, Spaces, Dive.
5. G5: inventario de los 48 accesos.

## Cómo reanudar

`git log --oneline codex/axx-skyline-final..HEAD` muestra el trabajo de esta recuperación. Las pruebas
de G1 en Linux se repiten con:

```
python scripts/restore/check-codex-app-server-contract.py --codex <codex>
python scripts/restore/axx-connect-transport-smoke.py --codex <codex.exe>
python -m pytest backend/connect/tests -q
node scripts/restore/test-axx-connect-diagnostics.cjs
```
