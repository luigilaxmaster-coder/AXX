# Runbook de la skill axx-omnis

Las rutas `docs/omnis/` se resuelven desde la raíz Git, no desde el directorio de la skill.

| Caso | Lecturas y primera acción |
|---|---|
| Sentinel no responde | 02 y 05: comprobar flag, grant, lock, fuente, freshness, queue depth; no activar otra fuente silenciosamente |
| Lectura invalidada durante guía | Releer hasta el límite existente solo ante SOURCE_OBSERVATION_INVALIDATED; ocultar anchor. Revocación real retira sesión. No repetir input |
| Archivo confirmado desaparece | REQUIREMENT-INTELLIGENCE-20261201: bloquear handoff y sufijo; preservar journal original y revisar artefacto sin replay |
| Proveedor devuelve 401 | Conservar identidad y recibo; distinguir catálogo de inferencia. No cambiar cuenta ni repetir automáticamente. Revisar conexión en UI sin mostrar clave |
| Señalamiento incorrecto | 02: reproducir DPI/rect/transform, validar token/identidad/observación, ocultar anchor stale |
| CUA roba foco | 02 y 05: deshabilitar ruta mutate, certificar modo y broker; no cambiar a foreground |
| Agente pierde conexión | 03: estado partial, checkpoint, reconciliación de operación original, handoff preparado |
| Agente dice terminado | 03: comparar objetivo/revisión y evidencias, ejecutar verificador permitido, conservar goal_pending |
| Tarea abandonada | 03: diferenciar cancelación/pausa/bloqueo; no reasignar hasta reconciliar propietario |
| Candidato de mejora | 04: baseline pareado, holdout, pruebas negativas, aprobación y rollback |
| Memoria revocada | 01 y 05: invalidar generación y derivados, comprobar respuesta tardía, no rehidratar backup |
| Release | 06 y 08: SHA, dependencias, licencias, QA nativa, binario y rollback separado |

Checklist al revisar cambios: fuente y scope válidos; schema cerrado; TTL/identidad; permiso en dispatch; idempotency; cancel; unknown; verificación independiente; privacidad; presupuesto; flags; pruebas negativas; migración y rollback. Rechazar si falta un gate obligatorio. En incidentes no borrar evidencia ni archivos de usuario. Reconciliar antes de reintentar.
