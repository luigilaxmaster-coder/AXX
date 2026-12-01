---
name: axx-omnis
description: Implementa, audita y mantiene AXX OMNIS, percepción continua Sentinel, CUA Driver, supervisión de Codex/Claude/Antigravity/ACTs, continuidad de misiones, anticipación, Magic Pen contextual y automejora verificable. Úsala para cambios, fallos, recuperación, tests, integraciones o revisión de estas capacidades en AXX.
---

# AXX OMNIS Engineering Skill

## Activación
Usar para tareas del dominio indicado. La skill orienta la ingeniería; no concede permisos de observación, envío, input, shell, publicación ni acceso a agentes. Respetar instrucciones explícitas y AGENTS.md vigente. Si falta el paquete de documentos, informar y trabajar con contratos reales disponibles, sin inventar APIs.

## Procedimiento
1. Identificar repositorio, SHA, worktree, cambios locales y alcance. Leer `docs/omnis/00-PREPARACION.md`, `01-ARQUITECTURA.md`, `05-SEGURIDAD-OPERACION.md` y `06-PLAN-GATES.md` desde raíz del repo. Seleccionar referencia por dominio en `references/RUNBOOK.md`.
2. Clasificar cada requisito como existente, parcial, pendiente, bloqueado o no aplicable con evidencia. Revisar tests y documentación del módulo; comprobar si existe API/tabla equivalente antes de añadir una nueva.
3. Preservar autoridad: CommandService/ActionExecutor para efectos, broker para input, TaskGraph para DAG, ActionLearning para misiones, CapabilityWorkshop para habilidades, task_memory para generaciones/olvido. CUA es adaptador opcional, no dueño de permisos.
4. Planificar incremento pequeño y trazable. Escribir tests de contrato, negativos, concurrencia y recuperación antes o junto al cambio. Mantener flags off hasta aceptación. Aplicar validación estricta, cancelación y error handling; no ampliar permisos.
5. Implementar servicio y UI real donde aplique. Mantener identidad visual, memoria, permisos y compatibilidad. No fabricar porcentajes, sesiones, efectos ni resultados.
6. Ejecutar tests focales y regresiones; en Windows real validar ruta nativa si disponible. Si no, marcar BLOCKED_NATIVE. Comparar contra baseline. No reutilizar evidencia de otro SHA/binario.
7. Actualizar matriz, documentación, esquema y fixtures. Generar recibo de gate y rollback; exponer riesgos y bloqueos. No publicar sin autorización.

## Reglas no negociables
- Observar, retener, enviar, ejecutar y aprender son capacidades independientes. Full no es permiso global.
- Un reporte de agente no es verificación. Un clic entregado no prueba el objetivo. Unknown no se reintenta.
- No iniciar otro agente sobre recurso mutable hasta reconciliar propietario anterior. Una misión cancelada no se recupera automáticamente.
- No guardar capturas crudas por defecto, secretos ni razonamiento privado. Revalidar generaciones y dependencias antes de persistir, transmitir y ejecutar.
- No abrir gates con mocks ni autoaprobar código, dependencias, permisos, modelos o release. No desactivar verificadores para pasar pruebas.
- No usar paquetes obsoletos/inseguros; comprobar licencia, digest y versiones de CUA.

## Salida
Informe conciso: objetivo, SHA, cambios, evidencias, PASS_SOURCE/PASS_FIXTURE/PASS_NATIVE/BLOCKED/FAIL/NOT_RUN, regresiones, riesgos, rollback y trabajo restante. Consultar `references/RUNBOOK.md` para recuperación y criterios.
