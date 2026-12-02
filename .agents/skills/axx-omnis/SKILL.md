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

## Mantenimiento del incremento 04
- Recuperar primero `RECOVERY-ACCEPTANCE-20261201.md`: c70cadc, recibos nativos finales sin drift y PC/móvil 198 fingerprints. Android conectado tiene 0.2.30/code 51, posterior a la rama 0.2.15/code 36; no degradarlo. Gateway instalado sin listener; no confundir host aislado aceptado con instalación estable funcional.
- `REQUIREMENT-INTELLIGENCE-20261201.md` conserva hallazgos tipados y leases de prefijo. No retransmitir una misión cuyo prefijo confirmado perdió evidencia; revisar primero. SOURCE_OBSERVATION_INVALIDATED permite relectura acotada en LiveGuide; SOURCE_CONTEXT_STALE por revocación sigue retirando la sesión. Nunca repetir el efecto unknown para recuperar una guía.
- `WINDOW-EVENTS-20261201.md` distingue avisos nativos de una fuente instrumentada y ausencia de avisos naturales WPF. Mantener sondeo acotado y no aceptar una escena source_dirty como fresca. Cerrar hooks al revocar, nunca recolectar contenido en callbacks.
- Recuperar también `RECOVERY-PERFORMANCE-PROVIDERS-20261201.md`: recibos REFLEX sin modelo, captura combinada y handoff Claude API real. Un catálogo no acredita una clave de inferencia; Ollama Cloud recibió 401 y conserva outbox/reserva sin reenvío.
- Vault reutiliza DPAPI existente; no migrar credenciales estables al ejecutar tests. No mostrar secretos. Presupuestos son límites de admisión con precios revisados y caducidad; no saldos bancarios. Unknown conserva coste/propietario. Reconciliar el error anidado del adaptador antes de liberar una reserva.
- Leer `docs/omnis/INCREMENT-04-ACTIVE-INTELLIGENCE.md` e `IMPLEMENTATION-STATUS.md` al recuperar contexto. No convertir recibos intermedios en aceptación del candidato final.
- Consultar `docs/omnis/RECOVERY-20261201.md` para conciliar estrés, handoffs y reinicio. No relanzar un ensayo activo ni repetir un efecto después de un FAIL de verificación del harness.
- Los turnos action-free de Connect usan identidades efímeras derivadas de propósito/request. Overseer valida su propietario original; nunca tratar el hilo de transporte como alias de chat ni relajar las generaciones.
- `scene.py` mantiene escenas en RAM; `intelligence.py` audita TaskGraph y solo continúa productores de requisitos tipados mediante CommandService. Objetivos sin criterio independiente conservan `goal_verified=False`.
- La selección de supervisión persiste 24 h con su generación original. Olvidar retira la selección; una restauración no recaptura permisos. Contexto de misiones hacia el modelo requiere autorización separada en Sentinel.
- `cua_reader.py` usa el transporte MCP existente con binarios, protocolo y schema fijados. `AXX_CUA_DRIVER_PATH` es explícito y `omnis_cua_read_v1` inicia OFF. No relajar el rechazo genérico de regex remotas ni activar herramientas brutas de input.
- CUA reporta marcos DWM; AXX captura GetWindowRect. Comparar ambos con sus APIs nativas. No corregir diferencias de coordenadas mediante tolerancias arbitrarias.
- LiveGuide reutiliza GuidePlan y guarda postcondiciones observadas. Un Invoke entregado puede permanecer `unknown` en su journal aunque una lectura UIA separada pruebe el estado de la guía. No reinterpretar esa prueba como reconciliación automática ni repetir el clic.
- Workshop permite incidentes con fallo/corrección comprobados y comparación de transformaciones puras con al menos tres casos nuevos. Esas pruebas no acreditan aprendizaje general, canary productivo o autodesarrollo instalado.
- `scripts/verify-omnis-native-host.py --operational-only` genera un recibo separado de guía/handoff local; no certifica VS01 en esa ejecución. El GuidePlan de aceptación está rotulado como fixture de configuración, con ventana, overlay, broker, postcondición y transporte ACT reales.

## Project Infinity y Ensayo Compartido de 8 Horas
- Consultar `docs/omnis/PROJECT-INFINITY.md`, `ENGINEERING-SUPERVISOR.md`, `MULTI-AGENT-HANDOFF.md`, `OFFLINE-OPERATION.md` y `CODEX-SOAK-HANDOFF.md`.
- Antes de iniciar un soak test de 8 h, comprobar SIEMPRE si ya existe un proceso `run-omnis-8h-soak.py` activo o `build/omnis/soak-8h/soak-status.json` (`active: true`); nunca duplicar ensayos ni modificar el candidato congelado durante la prueba.
- El supervisor residente `AXX-Engineering-Supervisor` (`scripts/supervisor-service.ps1`, `scripts/axx-supervisor.py`) sincroniza atómicamente `build/omnis/soak-8h/` y las 8 vistas derivadas en `build/omnis/infinity-views/` desde `%LOCALAPPDATA%\Axx\evolution3\infinity_supervisor.db` sin consumir créditos de pago.
