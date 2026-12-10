# AXX NEXUS — GENESIS ADVANCED CAPABILITY INTEGRATION

## SCULTA × CUA × JARVIS × OPENDOTS/OPENBOT × HI HARNESS × ATLAS

### 1. MISIÓN

Continúa el Goal maestro GENESIS_GPT62_MASTER_GOAL.md.

Incorpora una evaluación técnica profunda y una integración selectiva de los siguientes proyectos:

- https://github.com/wrong-nebula/sculta
- https://github.com/trycua/cua
- https://www.getjarvis.eu/
- https://www.getjarvis.eu/use-cases
- https://github.com/CopilotKit/OpenDots
- https://github.com/CopilotKit/OpenBot
- https://github.com/hi-harness/hi-harness
- https://github.com/esoteria-hq/atlas

El objetivo no es instalar seis aplicaciones completas dentro de AXX.

El objetivo es aprovechar las capacidades técnicas, algoritmos, contratos, interfaces y patrones arquitectónicos que mejoren los sistemas existentes de Genesis.

Preservar Nexus como única autoridad operacional.

Recuperar el HEAD vigente de:

C:\Users\luigi\Desktop\axx2-nexus-convergence

Rama:

codex/axx-nexus-core-convergence

Último HEAD remoto observado:

bf5ea1e6971c6f32ae9e535dedddafddce1c5e2a

Inventario remoto observado:

- 128 VERIFIED_INTEGRATION.
- 125 PARTIAL.
- 3 UNSUPPORTED.
- 256 requisitos originales.
- Handoff BLOCKED.

Verificar el estado local real antes de actuar.

### 2. INGENIERÍA DE DEPENDENCIAS EXTERNAS

Crear un inventario de componentes externos que incluya:

- Repository.
- Commit SHA.
- Release.
- License.
- Supported platforms.
- Runtime dependencies.
- Build dependencies.
- API contracts.
- Security boundaries.
- Integration strategy.
- Resource footprint.
- Maintenance status.
- Existing AXX equivalent.
- Acceptance tests.
- Rollback procedure.

No utilizar automáticamente HEAD de main como dependencia productiva.

Seleccionar revisiones concretas después de verificar compatibilidad.

Generar SBOM y registrar las obligaciones de licencia correspondientes.

No copiar código propietario de Jarvis.

No asumir que una licencia de repositorio cubre automáticamente todos sus subcomponentes, modelos y assets.

Sculta utiliza GPL-3.0-or-later. Revisar compatibilidad con la licencia y estrategia comercial de AXX antes de incorporarlo o distribuirlo.

CUA contiene componentes con diferentes condiciones de licencia; revisar cada componente individualmente.

OpenDots ya no recibe mantenimiento independiente. Priorizar OpenBot para referencias actuales.

### 3. MAGIC PEN SCULTA GEOMETRY ADAPTER

Inspeccionar primero el motor existente:

- Magic Pen VIE.
- Spatial v2.
- SceneDocument.
- AssetRegistry.
- Geometry Engine.
- Geometry Worker.
- Assembly generation.
- Presentation layer.
- Three.js.
- GLB exporter.
- Presets.
- OMNI PROFESSIONAL.

Implementar una arquitectura de selección de motores compatible con la infraestructura existente.

No crear otro SceneDocument ni otro Magic Pen independiente.

Diseñar un adaptador opcional Sculta capaz de recibir operaciones geométricas tipadas.

Evaluar integración mediante:

- CLI nativo.
- MCP.
- WASM.
- SDK disponible.

Seleccionar el transporte según seguridad, licencia, rendimiento y compatibilidad.

No utilizar npx con resolución dinámica de dependencias en producción.

Fijar versiones y verificar integridad.

Utilizar un proceso o contexto de ejecución delimitado, con:

- Working directory autorizado.
- Límites de memoria.
- Timeout.
- Cancelación.
- Límites de geometría.
- Validación de entradas.
- Validación de archivos.
- Captura de errores.
- Cierre limpio.

El motor debe admitir, cuando esté verificado:

- Boolean union, subtraction e intersection.
- Semantic edge selectors.
- Chamfer.
- Bevel.
- Shell.
- Extrusion.
- Revolve.
- Loft.
- Sweep.
- Pipe.
- Thread.
- Pattern linear.
- Pattern radial.
- Clearance.
- Section.
- Feature inspection.
- Mesh lint.
- STEP export.
- STL export.
- GLB export.
- SVG blueprint.

No sustituir la lógica semántica de VIE.

La representación declarativa de Sculta debe generarse a partir del modelo de componentes de Magic Pen.

Conservar IDs, jerarquías y transformaciones.

Importar geometrías por componente.

No realizar round-trip global de escenas que contengan texturas, animaciones, esqueletos, morph targets, cámaras o luces que Sculta no preserve.

Mantener esos datos en SceneDocument y AssetRegistry.

Reasociar materiales y recursos después de operaciones geométricas mediante correspondencia verificable.

Implementar snapshots y patches CAS.

### 4. SELECCIÓN INTELIGENTE DE MOTOR 3D

El planificador debe seleccionar capacidades según la necesidad:

- Motor existente para escenas interactivas y objetos rápidos.
- Sculta para geometría sólida, CSG, precisión constructiva y CAD.
- Blender para tareas que requieran sus capacidades específicas.
- Motor científico existente para FEM/CFD dentro de dominios validados.
- Three.js para presentación, interacción y visualización.

Permitir composición de motores dentro de una misma misión.

Evitar conversiones innecesarias.

Conservar unidades explícitas y sistemas de coordenadas.

Verificar cambios Y-up/Z-up y escalado métrico.

No perder componentes, materiales ni metadatos.

### 5. MAGIC PEN QUALITY GATE

Ejecutar comparativas:

A: motor actual.

B: motor actual + Sculta.

C: composición con Blender cuando corresponda.

Utilizar objetos inéditos.

Evaluar:

- Calidad geométrica.
- Complejidad.
- Fidelidad semántica.
- Piezas.
- Anclajes.
- Materiales.
- Intersecciones.
- Tolerancias.
- Editabilidad.
- Exportación.
- Tiempo.
- RAM.
- Tokens.
- Fallos.
- Recuperación.

Utilizar PC V10 como referencia histórica.

No aceptar la integración solamente porque Sculta sea más pequeño o rápido en benchmarks externos.

Medir en AXX.

No activar OMNI PROFESSIONAL sin autorización correspondiente.

### 6. CUA COMPUTER USE ADAPTER

Inspeccionar Computer Use, WindowsInput, ActionExecutor, OMNIS, REFLEX, Guardian, Journal y ResourceGovernor.

Evaluar Cua Driver como adaptador especializado.

No permitir que CUA obtenga autoridad directa sobre efectos fuera de CommandService.

Integrar el flujo:

Nexus Intent
→ Capability Registry
→ Guardian
→ CommandService
→ ActionExecutor
→ Cua Driver Adapter
→ Independent Verification
→ Receipt
→ Journal

Normalizar observaciones:

- Window ID.
- Process ID.
- Window generation.
- Element token.
- Accessibility role.
- Element state.
- Bounding box.
- Display.
- DPI.
- Timestamp.
- Confidence.

Utilizar primero rutas estructuradas.

Utilizar visión cuando sea necesaria.

No utilizar tokens o coordenadas obsoletas.

Distinguir ejecución:

BACKGROUND:

Sin tomar foco ni cursor físico, solamente cuando la ruta esté soportada y probada.

FOREGROUND:

Adquisición de recurso físico y ejecución expresamente autorizada.

ISOLATED:

Dentro de un entorno realmente independiente y autorizado.

No simular aislamiento.

No escalar automáticamente background a foreground sin verificar autorización.

No utilizar permission mode unrestricted ni bypass de aprobaciones.

Evaluar modos bounded y manifest de capacidades cuando estén disponibles.

No ejecutar scripts arbitrarios proporcionados por modelos o páginas.

Todo script compuesto debe estar limitado a herramientas admitidas, parámetros validados y recursos autorizados.

### 7. CUA BENCH Y APRENDIZAJE

Evaluar Cua Bench para ampliar el harness de Computer Use existente.

Reutilizar el sistema actual de evaluación, memoria procedural y Skill Forge.

Crear escenarios de:

- Navegación.
- Formularios.
- Configuración.
- Archivos.
- Hojas de cálculo.
- Edición.
- Aplicaciones desconocidas.
- Selección de controles.
- Recuperación.
- Interrupciones.
- Ambigüedad.
- Cambios de ventana.

Separar desarrollo, validación y holdout por familias.

Registrar trayectorias sanitizadas:

- Observación.
- Intención.
- Acción.
- Resultado.
- Verificación.
- Error.
- Corrección.

No almacenar credenciales ni información sensible de pantalla.

No declarar entrenamiento de pesos si únicamente se realizó aprendizaje procedural.

Evaluar CUA-S1 para decisiones acotadas, sin convertirlo en autoridad de ejecución.

### 8. ACTS PERSISTENTES — OPENDOTS Y OPENBOT

Estudiar la arquitectura vigente de OpenBot y la referencia histórica de OpenDots.

Incorporar selectivamente patrones equivalentes a:

- Persistent agent identity.
- Persistent goal.
- Agent workspace.
- Durable thread.
- Artifact ownership.
- Individual permissions.
- Human-in-the-loop.
- Human takeover.
- Live activity.
- Background jobs.
- Computer session.
- Shared spaces.
- Structured tool events.

Utilizar ActInferenceService, TaskGraph, Shared Blackboard, EventHub y ArtifactStore existentes.

No crear una segunda plataforma de agentes.

Cada Act debe disponer de:

- Agent ID.
- Goal ID.
- Session ID.
- Workspace ID.
- Model.
- Granted capabilities.
- Budget.
- Context scope.
- Resource leases.
- Checkpoints.
- Result artifacts.

Preparar contratos de eventos compatibles con las necesidades de una interfaz agentic, tomando AG-UI como referencia.

No exigir migración a React o al stack completo de OpenBot si las interfaces actuales pueden consumir eventos tipados.

Implementar una experiencia donde el usuario pueda observar:

- Qué está haciendo cada Act.
- Qué herramienta utiliza.
- En qué aplicación trabaja.
- Qué resultados obtuvo.
- Qué está pendiente.
- Qué necesita aprobación.

Permitir pausa, cancelación y toma de control.

Garantizar que detener una misión no implique prometer reversión de efectos ya enviados.

### 9. PROACTIVE ENGINE — HI HARNESS

Consolidar un flujo de decisiones proactivas basado en eventos.

Reutilizar:

- EventHub.
- Chronos.
- Goal Manager.
- Neural Memory.
- OMNIS.
- Attention arbitration.
- Automation Engine.
- Guardian.

Arquitectura objetivo:

Authorized event
→ Event normalization
→ Deduplication
→ Context retrieval
→ Goal relevance
→ Risk assessment
→ Decision model
→ Authorized proposal
→ Execution or preparation
→ Verification
→ Notification review
→ Delivery policy

El Decision Model debe poder seleccionarse independientemente del modelo ejecutor.

Utilizar rutas deterministas para eventos simples.

No enviar capturas o contexto completo a un modelo por cada evento.

Aplicar agrupación, debounce y filtros.

Las decisiones deben clasificarse en:

- IGNORE.
- RECORD_ONLY.
- WAIT.
- PREPARE.
- SUGGEST.
- REQUEST_APPROVAL.
- EXECUTE_AUTHORIZED.
- RESUME_GOAL.

La decisión no concede permisos nuevos.

Guardian conserva autoridad final.

Cada decisión debe mantener:

- Trigger.
- Source.
- Goal.
- Relevance.
- Urgency.
- Risk.
- Confidence.
- Required capabilities.
- Estimated cost.
- Deadline.
- Expiration.
- Policy decision.
- Trace ID.

### 10. GOALS Y CONTINUIDAD

Conservar objetivos durables separados de conversaciones.

Cada objetivo debe mantener:

- Objective.
- Constraints.
- Acceptance criteria.
- Open tasks.
- Completed tasks.
- Current progress.
- Blockers.
- Dependencies.
- Next action.
- Evidence.
- Budget.
- Deadline.
- Notification policy.

Permitir reactivación mediante:

- Mensaje del usuario.
- Evento externo autorizado.
- Resultado de otra tarea.
- Trigger programado.
- Recuperación tras reinicio.

No reejecutar una misión completa si existe un prefijo verificado.

No duplicar efectos tras cambio de proveedor.

### 11. NOTIFICATION GATING

Separar trabajo en segundo plano de interrupciones al usuario.

Implementar revisión de:

- Relevancia.
- Urgencia.
- Duplicación.
- Antigüedad.
- Estado actual.
- Trabajo ya completado.
- Actividad del usuario.
- Horarios de silencio.
- Presupuesto de notificaciones.

Opciones de entrega:

- NOW.
- DEFER.
- IN_APP.
- SUMMARY.
- SUPPRESS.

Una notificación no debe contener secretos o contexto sensible en una pantalla bloqueada.

Integrar entrega con avatar, Notch, chat y móvil.

### 12. ATLAS — NEEDS YOU Y RUTINAS

Implementar un centro de decisiones reutilizando Mission Control y Activation Center.

No crear otro sistema de aprobación.

Presentar:

- Borradores preparados.
- Acciones pendientes.
- Cambios de código.
- Informes.
- Preguntas bloqueantes.
- Decisiones.
- Misiones interrumpidas.

Permitir:

- Aprobar.
- Editar.
- Rechazar.
- Posponer.
- Cancelar.
- Inspeccionar evidencia.

La aprobación debe vincularse a los parámetros exactos, cuenta, destino, identidad, operación y artefacto.

Si cambia el borrador o la operación, invalidar la aprobación correspondiente.

Implementar Routines mediante lenguaje natural sobre el scheduler y EventHub existentes.

No crear otro scheduler.

Ejemplos:

- Preparar un brief antes de una reunión.
- Resumir cambios relevantes de un proyecto.
- Revisar PR pendientes.
- Preparar respuestas de correo.
- Detectar tareas atrasadas.
- Recuperar el estado después de una ausencia.

No activar rutinas con efectos externos sin permisos adecuados.

### 13. KNOWLEDGE FABRIC Y ROLODEX

Tomar Atlas como referencia para una memoria organizada por personas, organizaciones y proyectos.

Reutilizar Neural Memory y Knowledge Fabric.

Representar:

- Person.
- Organization.
- Project.
- Account.
- Meeting.
- Conversation.
- Decision.
- Commitment.
- Artifact.
- Task.
- Relationship.

Mantener procedencia, recencia y confianza.

No recopilar información privada innecesaria.

No mezclar identidades ambiguas.

No convertir inferencias en hechos.

Permitir consultar, corregir y eliminar memorias.

No utilizar relaciones revocadas.

### 14. SKILL FORGE Y PLAYBOOKS

Atlas contiene un catálogo amplio de habilidades escritas.

No copiar indiscriminadamente todas ellas.

Auditar su licencia, estructura y correspondencia con las capacidades de AXX.

Crear o adaptar playbooks reutilizables.

Cada skill debe contener:

- ID.
- Description.
- Trigger.
- Input schema.
- Required capabilities.
- Required permissions.
- Preconditions.
- Workflow.
- Verification.
- Recovery.
- Resource limits.
- Version.
- Provenance.
- Acceptance tests.

Una skill escrita no equivale a una capacidad operativa.

No promoverla hasta demostrar comportamiento.

Mantener candidatos en cuarentena hasta revisión.

Priorizar habilidades de:

- Desarrollo.
- Arquitectura.
- Investigación.
- Productividad.
- Documentos.
- Diseño.
- Educación.
- Gestión de proyectos.
- Multimedia.

Utilizar el catálogo original Genesis antes de ampliar el número de requisitos.

### 15. JARVIS — FUNCTIONAL PARITY MATRIX

Recuperar las 36 integraciones Jarvis ya incluidas en el inventario original.

No duplicar sus IDs.

Convertir todos los casos de uso originales en escenarios E2E.

Incluir:

- Preguntas sobre pantalla.
- Navegación guiada.
- Investigación desde la página actual.
- Preguntas durante vídeos.
- Comparación de modelos.
- Privacidad y memoria.
- Voz contextual.
- Dictado.
- Explicación de código.
- Triaje de correo recibido y enviado.
- Respuestas con tono personal.
- Brief de urgencias.
- Traducción y mejora del inglés.
- Respuestas a clientes.
- Renovación de clientes.
- Preparación de reuniones.
- Planificación diaria.
- Calendario y recordatorios.
- Recuperación de sesiones.
- Reuniones 1:1.
- Resumen de llamadas.
- Hilos de Slack.
- Conversaciones a tareas.
- Seguimiento de proyectos.
- Revisión GitHub.
- Recuperación después de ausencias.
- Onboarding.
- Actualizaciones CRM.
- Revisión Figma.
- Feedback a acciones.
- Release notes.
- Explicación de hojas de cálculo.
- Investigación de métricas.
- Churn.
- Comparación de cotizaciones.
- Reconciliación de gastos.
- Búsqueda semántica de archivos.
- Búsqueda federada.
- Resúmenes PDF.
- Estudio.
- Explicación de conceptos.
- Gestión de notas.
- Recuperación de decisiones.
- Investigación de prospectos.
- Verificación de afirmaciones.
- Quiz.
- Reescritura con tono personal.
- Creación de publicaciones.
- Feedback de entrevistas.
- Board updates.

Mapear cada flujo a los requisitos F, C, K, S, I, D y B existentes.

No declarar paridad por la existencia de un endpoint.

Verificar entrada natural, planificación, herramientas, evidencia y presentación de resultados.

### 16. SEGURIDAD DE CONECTORES Y PRIVACIDAD

Revisar el Vault DPAPI existente.

Evaluar cifrado autenticado AES-256-GCM como parte del diseño de protección de secretos cuando resulte compatible con la arquitectura.

No reemplazar DPAPI innecesariamente.

Evaluar una arquitectura donde DPAPI proteja las claves de cifrado y los secretos se almacenen mediante mecanismos autenticados, con nonce único y rotación apropiada, si existe una necesidad real.

No exportar tokens a:

- Logs.
- Checkpoints.
- Backups portables.
- Worktrees.
- Artefactos.
- Memoria de agentes.
- Prompts.

Conservar permisos separados para observación, retención, inferencia y ejecución.

AXX no debe utilizar conversaciones, capturas ni datos de conectores para entrenamiento sin consentimiento específico.

Verificar también las políticas de tratamiento de datos de los proveedores utilizados. No garantizar que un proveedor externo nunca entrene con datos si esa condición no ha sido acreditada.

### 17. EXPERIENCIA VISUAL

Integrar las nuevas capacidades dentro de la identidad existente.

Preservar:

- Obsidian.
- Avatar líquido.
- Tentáculos.
- Optical Glass.
- Radial.
- Notch.
- Materiales.
- Formas personalizadas.

Añadir de forma orgánica:

- Estado de objetivos.
- Act activity.
- Preparación de tareas.
- Solicitudes de aprobación.
- Resultados.
- Artefactos.
- Estado de Computer Use.
- Conexiones.
- Capacidad disponible.
- Explicaciones visuales.

El usuario no debe sentirse obligado a abrir un dashboard para saber qué ocurre.

Utilizar el avatar como indicador ambiental.

Utilizar Notch para información contextual.

Utilizar Mission Control para supervisión detallada.

Conservar Apple-inspired Design.

### 18. RENDIMIENTO

No añadir cinco runtimes permanentes nuevos.

Aplicar:

- Lazy initialization.
- On-demand workers.
- Idle shutdown.
- Resource leases.
- Process supervision.
- Memory limits.
- Cancellation.
- Artifact caching.
- Incremental observation.
- Event batching.
- Adaptive refresh.

Medir impacto en:

- CPU.
- RAM.
- GPU.
- Handles.
- Threads.
- Startup.
- Latencia.
- Consumo de tokens.
- Tamaño del instalador.

Comparar AXX baseline contra candidato.

No aceptar una dependencia externa si empeora significativamente el producto sin beneficio funcional acreditado.

### 19. ORDEN DE IMPLEMENTACIÓN

Primero: auditoría diferencial de capacidades y licencias.

Segundo: candidato Sculta Geometry Adapter.

Tercero: CUA Computer Use Adapter y evaluación.

Cuarto: Proactive Decision Engine y Notification Gate.

Quinto: persistencia de Acts, workspaces y Goals.

Sexto: workflows Jarvis y Activation Center.

Séptimo: Skill Forge y patrones Atlas.

Octavo: integración visual, seguridad y rendimiento.

Noveno: pruebas E2E.

Décimo: compilación y entrega candidata.

Paralelizar únicamente unidades independientes.

### 20. CRITERIO DE ACEPTACIÓN

Cada integración externa debe terminar con una decisión:

- ADOPTED.
- ADAPTED.
- REFERENCE_ONLY.
- EXISTING_EQUIVALENT_VERIFIED.
- DEFERRED_WITH_EVIDENCE.
- REJECTED_WITH_REASON.

No añadir dependencias únicamente para aumentar el número de componentes.

No confundir disponibilidad de código abierto con compatibilidad técnica o legal.

Mantener intacto el inventario original de 256 requisitos.

Registrar mejoras nuevas en un inventario complementario trazable cuando no correspondan al alcance original.

No utilizar esta ampliación como excusa para retrasar indefinidamente el cierre de Genesis.

### 21. ENTREGA

Generar:

- GENESIS_EXTERNAL_CAPABILITY_AUDIT.md.
- GENESIS_UPSTREAM_LOCK.json.
- GENESIS_CAPABILITY_DELTA.json.
- MAGIC_PEN_SCULTA_BENCHMARK.json.
- CUA_INTEGRATION_REPORT.md.
- PROACTIVE_ENGINE_EVAL.json.
- JARVIS_WORKFLOW_MATRIX.json.
- LICENSE_COMPLIANCE.md.
- SBOM.
- Evidencias de seguridad.
- Evidencias funcionales.
- Capturas y comparativas.
- Artefactos candidatos.

Actualizar el Goal maestro, backlog y checkpoints sin alterar el objetivo protegido.

No exigir ensayos obligatorios de 2/8 horas ni acceso a múltiples PC.

No modificar instalación productiva, baselines protegidos ni activar OMNI sin autorización.

No instalar software nuevo, descargar modelos, utilizar servicios pagados, publicar ni hacer push remoto sin autorización aplicable.

Ejecuta todas las unidades técnicamente viables.

No responder únicamente con otro informe conceptual.

AUDIT.
SELECT.
IMPLEMENT.
INTEGRATE.
BENCHMARK.
VERIFY.
FIX.
COMMIT.
CONTINUE UNTIL FUNCTIONAL CLOSURE.