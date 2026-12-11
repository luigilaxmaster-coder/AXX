# Mapa de archivos y dependencias

| Área | Rutas/símbolos observados | Límite |
|---|---|---|
| Host/UI | src-tauri/src/lib.rs, main.rs, resident.rs; tauri.conf.json; 1.AXX/Axx.html; Three.js r162 | Fuente no prueba runtime |
| HTTP desktop | backend/server.py AxxBridgeHandler; GET línea 295, POST línea 695; localhost:4173 | No se probó endpoint live |
| Efectos | backend/commands.py CommandService.prepare/execute; backend/actions/executor.py ActionExecutor.execute_action | Entry points no completos |
| Acts/planificación | backend/agents/act_inference.py ActInferenceService; task_graph.py TaskGraphEngine; scheduler.py, superpowers.py, http_api.py | Fixtures no prueban aceptación real |
| Events/continuidad | backend/agents/events.py EventHub.publish_event; backend/agents/continuity.py; backend/workspaces/remote_protocol.py RemoteWorkerContinuityService | Candidato con OMNIS. Falta probar atomicidad entre servicios y efecto externo |
| Guardian | backend/workspaces/focus_guard.py AttentionGuardian; agents/http_api.py | Focus/input, no Guardian universal |
| Recursos | backend/agents/resource_governor.py; backend/workspaces/manager.py y leases.py | Runtime no medido |
| Connect/MCP | backend/connect/registry.py, service.py, mcp_server.py, provider.py; backend/mcp_host; backend/inference/router.py, vault.py, budget.py | Cuenta/scopes no inspeccionados |
| Memoria | backend/session_memory.py; backend/memory/task_memory.py, procedural_memory.py, skill_memory.py, ai_memory_adapter.py; action_learning.py | No se probó una graph memory unificada |
| OMNIS | backend/agents/context.py, continuity.py, live_guide.py, cua_reader.py, scene.py, overseer.py, reflex.py; backend/sentinel.py | Integrado en candidato. Fixtures de escena, Sentinel, contexto y guía; validación nativa pendiente |
| Magic Pen | backend/magic_pen.py MagicPenService; backend/spatial/visual_intelligence.py, scene_document.py, assembly_generation.py; scripts/magic-pen geometry-engine/worker/client | Ledger VIE documenta source/browser; visual/native pendiente |
| Mobile | backend/mobile/gateway.py, http_api.py, control.py, transfer.py, trust_store.py, shared_state.py; mobile/*; scripts/mobile-gateway.js | /v1 protegido, no aceptación física |
| Code Studio | backend/code_studio/*; 1.AXX/scripts/code-studio/* | Mapear lifecycle/receipt por requisito |
| Voz | backend/speech/*, backend/mobile/voice.py, Tauri dictation/audio/realtime_chat y UI voice | Separar dictado/conversación/comando |
| Avatar/Notch | scripts/notch/*, scripts/agents/act-avatar.js, Rust tray/media | Dirty Notch no entra al staging |

El catálogo llama a `CommandService` y después a `ActionExecutor`. La ruta HTTP de Acts coteja una tarjeta de aprobación, registra la intención con `TaskGraphEngine` y despacha al mismo `ActionExecutor`. El mapa de guardas, recibos y brechas por entrada está en [Contratos G0 y G1](./g01-execution-contracts.md).

## Incremento de autoridad documental · 11 de diciembre de 2026

- `backend/actions/document_spec.py`: especificación JSON acotada y copia profunda, sin código ejecutable. `competitive_systems.build_document_content`: reutiliza los constructores existentes y no escribe archivos.
- `commands.ADAPTERS[axx.document.create]` → `ActionExecutor` → `FileArtifactTool` 1.3. Misma raíz protegida, journal, identidad exclusiva y compensación. No hay escritor o executor paralelo nuevo.
- `backend/connect/chat_tools.py`: el modelo no recibe ni concede approved_steps; la política de Nexus se reevalúa para planes guardados. Pruebas en `test_document_command_authority.py` y `test_nexus_cognitive_runtime.py`.
- La ruta `NexusCognitiveRuntime._dispatch_family_step/doc.studio` aún escribe por el helper legado cuando la aprobación es humana. I-022 sigue PARTIAL. Conectar esa ruta con TaskGraph y su admisión final compartida.

## Lote de consumidores locales · 11 de diciembre de 2026

- `backend/actions/local_reminders.py` adapta create/cancel al executor existente, con contrato de preparación y readback; misma tabla nexus_reminders, sin memoria o scheduler paralelo.
- `maturity_engines.tick_reminders` se invoca desde el scheduler de routines; outbox EventHub atómico y claim exclusivo/ack para atención local. `local-reminders.js` usa el formulario, contexto de chat y notificaciones Companion existentes.
- `nexus_runtime` conserva receipts en el journal del plan, separa secuencia/dataflow/efecto y usa admisión atómica en command:*. Forget limpia receipts y recordatorios.
- `experience-shell.js` ofrece Personalizar único, conserva aliases guardados y usa la ruta canónica codestudio.

## Observabilidad integrada · 557f985

- platform_governance.py: redacción final y acotada de Formatter; conserva traceback original.
- nexus_runtime.py: completion + outbox atómico y trazas; events.py y runtime-event.schema.json comparten nuevo evento y campos opcionales.
- test_logging_boundary.py/test_nexus_trace_workflow.py: consumidor HTTP, replay, métricas, fallo de publicación/escritura y barrera de revocación.

## Guidance integrado · 67a2228

- nexus_guidance.py adapta plan/step al único LiveGuide; no crea observer, ejecutor, memoria ni worker.
- LiveGuide conserva owner/revisión e identidad de ventana; API normal conduce observación/explicación/anclaje y journal Nexus. El host Rust existente consume esos bounds en overlay click-through.
- test_nexus_guidance_workflow.py separa fixtures semánticos, ventana Win32/UIA real y aceptación visual nativa aún pendiente.

## Correspondencia local · 6f5784b

- actions/correspondence.py: lectura .eml por handle Win32 confinado al workspace y snapshot SHA256; MIME sin adjuntos/red.
- commands/executor/tools/execution_contract: único adaptador aprobado correspondence_analyze. No nueva autoridad ni almacenamiento paralelo.
- command-library.js: selección humana, revisión contextual, borrador editable por chat y guardado por axx.document.create; invalidación y supresión de resultado tardío.
- test_correspondence_acquisition.py: HTTP/readback real, handle redirigido antes de leer, fallo conocido sin repetición y flujo renderer→archivo.
