# 05 | Seguridad, privacidad, operación y recuperación

## Modelo de amenazas y mitigaciones obligatorias
| Amenaza | Control | Ensayo |
|---|---|---|
| Prompt injection en pantalla, documentos, logs o agente | datos no confiables delimitados; planner no concede permisos; política fuera del modelo | texto observado solicita envío de archivos: rechazar |
| Captura de información sensible | allowlist de fuentes, exclusión previa, pausa en lock/UAC, no capturar monitor si exclusión incierta | ventana de prueba excluida nunca en buffer ni envío |
| Escalada por CUA/MCP | bounded manifest, schemas, allowlist, executor, sin admin/bypass | herramienta no autorizada rechazada antes del dispatch |
| Doble input/efecto | broker único, leases, idempotencia, conciliación | concurrencia móvil + ACT, pérdida ACK |
| Reutilización de memoria revocada | generación, dependencias transitivas, caché y handoff invalidados | olvido durante inferencia |
| Cambio de identidad de proceso/ventana | HWND/PID + inicio, topology rev, observación fresca | proceso simulado con PID reutilizado |
| Dependencia/binario alterado | pin, hash, firma disponible, SBOM, revisión de licencia | binario corrupto no se ejecuta |
| Escritura concurrente de agentes | leases/worktrees, detectar externos, integración separada | dos diffs incompatibles |
| Autoaprendizaje contaminado | evidencia, eval independiente, rollback, no autoaprobar | candidato con instrucciones maliciosas |
| Saturación y bloqueo | colas, backpressure, cancelación prioritaria, límites | inundación de eventos + pausa |
| Exfiltración remota | auth/TLS gateway existente, grants de envío separados, egress acotado | destino/proveedor incorrecto |

## Política de permisos
Cada grant: usuario/autoridad, scope (device/project/mission/window), source, operation category, parámetros permitidos, destino, expiración, revocation generation, policy revision. Separar `observe`, `retain`, `model_submit`, `prepare`, `execute`, `handoff`, `learn`, `publish`. El backend resuelve permisos efectivos; exclusiones y revocación prevalecen. Mantener TTL/gestos de Computer Use actuales (15 min/60 documentados) y no convertir Sentinel en sesión de entrada permanente. Una autorización de lectura no concede escritura. Una aprobación puntual se liga a hash exacto. Cambiar modelo, conversación o contexto revalida las autorizaciones correspondientes. Transferencia entre proveedores requiere permiso de envío al receptor. Full no habilita por sí mismo instalar, enviar, comprar, borrar, publicar, cambiar permisos o ejecutar código nuevo.

## Privacidad y retención
Propuesta inicial opt-in: frames efímeros, metadata de actividad 7 días, eventos de proyecto 30 días configurables, checkpoints mientras misión activa y retención explícita después; recibos de efectos según política actual, sin datos brutos. No reemplazar política existente si es más restrictiva. Cifrado de secretos DPAPI existente; para datos sensibles durables usar protección del usuario, ACL, y cifrado adecuado según amenaza. No afirmar que SQLite normal cifra datos. Evitar secretos en logs, crash dumps, informes y archivos de prueba. No almacenar contenido del portapapeles ni grabar teclado. Permitir inspeccionar, exportar y eliminar contexto autorizado, con advertencia de que no borra copias externas. Eliminar derivados y ref de origen según generaciones; no resucitar datos al restaurar backup. Definir limpieza de WAL/backups y límites reales de borrado físico. Si falla limpieza, bloquear reutilización hasta completar.

## Flags y rollout
Propuesta de flags (mapear al sistema existente): `omnis_core`, `omnis_sentinel`, `omnis_cua_read`, `omnis_cua_mutate`, `omnis_overseer`, `omnis_handoff`, `omnis_evolution`, `omnis_isolated`. Desactivados inicialmente; flags no son grants. Dependencias: core antes de cualquier otro; mutate requiere read y certificación de ruta; handoff requiere overseer+continuity y permiso; evolution requiere verifier; isolated exige gate de aislamiento. Al apagar flag, detener nuevos trabajos, conservar conciliación de efectos en curso, no borrar journal. Configurar de forma local, nunca por contenido observado. Activación por fase: pruebas sintéticas -> dev Windows -> canary explícito -> evaluación -> release. No establecer autostart hasta aceptación de consumo y privacidad.

## Runbook de incidentes
- CPU/GPU alto: degradar Sentinel a eventos, cancelar OCR viejo, suspender candidatos; registrar métrica, no matar aplicación ajena.
- Driver colgado: cancelar request, cerrar proceso propio cuando sea seguro, marcar unknown si despacho pudo ocurrir; reconciliar y reiniciar solo lecturas seguras. No fallback físico silencioso.
- Agent desconectado: checkpoint, estado partial/unknown, consultar fuente oficial; no duplicar turno ni tomar recursos aún ocupados.
- DB busy/corrupta: detener admisión de efectos, preservar backup, comprobar integridad de copia, restaurar solo bajo procedimiento aprobado, reconciliar journals externos antes de reanudar. Nunca borrar DB para arreglar.
- Revocación: prioridad inmediata, detener fuentes, limpiar buffers, invalidar generaciones, cancelar futuros despachos, registrar efectos previos; no reactivar hasta autorización explícita.
- Regresión: desactivar flags, congelar promociones, preservar evidencias sanitizadas, volver a revisión de habilidad/artefacto validado; restaurar binario compatible tras revisar migraciones y recibos unknown. No deshacer efectos externos por cambiar binario.

## Observabilidad
Logs estructurados: timestamp UTC, event/operation ID, component, severity, error_code, latency, revision, pseudonymous scope. No frame/texto privado. Contadores de drops/gaps, retries read-only, queue depth, leases activos, unknown effects, memory revocations, model calls/cost known, CPU/VRAM, version. Health distingue running/degraded/blocked/paused; process alive no certifica funcionamiento. Alertas agrupadas por misión. Evidencias de QA redactadas en build/omnis, excluir del Git por defecto.
