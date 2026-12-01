# 06 | Plan de ejecución, gates y entrega

## Orden por incrementos verificables
| Gate | Implementación | Condición de salida |
|---|---|---|
| G0 | Auditoría, baseline, ADR, riesgos | SHA y evidencia reproducible, restricciones existentes identificadas |
| G1 | Event envelope, outbox/proyección, memoria/requirements | dedup, gaps, generación, replay y crash tests |
| G2 | Sentinel local + pregunta fresca | captura nativa, exclusiones, bloqueo/revocación, presupuesto, chat/voz |
| G3 | CUA read, mutate acotado y Magic Pen | schemas reales, foco/ratón, DPI, postcondición y broker único |
| G4 | Overseer agentes | evento real por cada conector habilitado, sesiones parciales explícitas |
| G5 | Continuity/handoff | reinicio, ACK perdido, prefijo intacto, permisos y unknown |
| G6 | Guardian/verifier | detectar éxito falso, omisión y regresión; repair loop acotado |
| G7 | Swarm e isolated | worktree/lease, conflictos, recursos; aislamiento demostrado antes de VM productiva |
| G8 | Anticipation | M15 evaluado, perfiles, presupuestos, no rearmar cancelación |
| G9 | Evolution | candidato, evaluación independiente, canary y rollback |
| G10 | UX/Notch/mobile | avatar real, accesibilidad, pairing, sincronización y revocación |
| G11 | Resistencia y seguridad | 8 h soak local, 30 min concurrente, 1000 operaciones controladas, regresiones y Windows real |
| G12 | Release | revisión, firma si disponible, SBOM, instalador, pruebas del binario, rollback |

G1–G2 y G4 pueden avanzar en paralelo en worktrees separados tras contrato común; G5 requiere G4; G6 requiere G1/G5; G7 requiere G5/G6; G8 requiere G2/G6; G9 requiere G6/G8. G3 no bloquea supervisión read-only. No bloquear toda la entrega por capacidad experimental: desactivarla con estado explícito. Cada gate registra PASS_SOURCE, PASS_FIXTURE, PASS_NATIVE, BLOCKED, FAIL o NOT_RUN por criterio. Gate nativo no pasa con mocks. No mezclar resultados de SHAs distintos.

## Comandos de verificación conocidos (confirmar rutas y existencia G0)
Desde la raíz real del backend/monorepo según AGENTS.md. Ejecutar cada comando con exit code independiente, no ocultar fallos con uno posterior.
```powershell
python -m unittest backend.tests.test_unified_execution backend.tests.test_commands_http -q
python -m unittest backend.tests.test_anticipation backend.tests.test_anticipation_http backend.tests.test_anticipation_task_memory -q
python -m unittest backend.tests.test_task_memory backend.tests.test_capability_workshop backend.tests.test_computer_desktop backend.tests.test_desktop_observation -q
python -m unittest backend.connect.tests.test_codex_project backend.connect.tests.test_antigravity_transport backend.connect.tests.test_task_memory -q
python scripts/verify-unified-windows.py
python scripts/validate_companion.py --output build/omnis/companion-validation.json
node 1.AXX/scripts/test-magic-pen.cjs
node 1.AXX/scripts/test-anticipation.cjs
node 1.AXX/scripts/test-task-memory.cjs
cargo test --manifest-path src-tauri/Cargo.toml
```
Si ruta no existe, localizar equivalente e informar; no crear test vacío para pasar. Agregar suites nuevas por dominio (nombres sugeridos `test_omnis_events`, `test_omnis_sentinel`, `test_omnis_handoff`, `test_omnis_evolution`) a CI. Ejecutar baseline y regresión en flags apagados/encendidos. Tests de proveedor reales solo con cuenta autorizada y presupuesto. No usar credenciales de producción en fixtures.

## Pruebas de aceptación
`MATRIZ-ACEPTACION.csv` contiene criterios concretos. Añadir casos por aplicación y versión. Para Ghost Mode, medir focus/puntero/clipboard antes/durante/después con muestreo suficientemente frecuente; corroborar ausencia de interferencias en uso humano. Para captura, testear monitores negativos, DPI mixto, scroll, cambio de ventana y lock. Para memoria, revocar en mitad de cola e inferencia, probar restauración y omisión de derived refs. Para agentes, eventos duplicados/fuera de orden, pérdida de ACK, pausa humana, trabajo fuera de alcance y error real. Para automejora, baseline/holdout y escenarios negativos. CUA Bench: usar release fijada, oracle/evaluator propio, separar benchmark Linux/simulado de Windows real. Consultar guía oficial de Cua Bench en fuentes; no inferir que un benchmark acredita apps ajenas.

## Evidencia por gate
`build/omnis/Gx/acceptance.json` (propuesto): schema_version, gate_id, axx_sha, cua_sha/release, os/hardware redacted, flags, timestamps, checks [{id, mode, command, exit_code, verdict, evidence_ref, limitations}], regressions, blockers, rollback_ref. SHA256 de artefactos, logs sanitizados y manifest de dependencias. Capturas de prueba sintéticas rotuladas; no guardar escritorio privado. Evidencia independiente de binario instalado distinta de source. Los resultados de proveedor deben indicar versión, cuota conocida/desconocida y cobertura.

## Definition of Done
Código integrado y revisado, tests focales + regresión, evidencia reproducible, docs y matriz actualizadas, licencias y SBOM, fallback explícito, error handling, cancelación, métricas, compatibilidad, migración y rollback. No declarar feature lista por interfaz, mocks o texto del modelo. No publicar ni reemplazar binario estable sin aprobación de release. Presentar diferencias, bloqueos y siguientes gates al finalizar cada incremento, no prometer trabajo posterior no ejecutado.
