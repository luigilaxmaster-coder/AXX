# Mapa de archivos y dependencias

| Área | Rutas/símbolos observados | Límite |
|---|---|---|
| Host/UI | src-tauri/src/lib.rs, main.rs, resident.rs; tauri.conf.json; 1.AXX/Axx.html; Three.js r162 | Fuente no prueba runtime |
| HTTP desktop | backend/server.py AxxBridgeHandler; GET línea 295, POST línea 695; localhost:4173 | No se probó endpoint live |
| Efectos | backend/commands.py CommandService.prepare/execute; backend/actions/executor.py ActionExecutor.execute_action | Entry points no completos |
| Acts/planificación | backend/agents/act_inference.py ActInferenceService; task_graph.py TaskGraphEngine; scheduler.py, superpowers.py, http_api.py | Fixtures no prueban aceptación real |
| Events/continuidad | backend/agents/events.py EventHub.publish_event; continuity.py en rama OMNIS; backend/workspaces/remote_protocol.py RemoteWorkerContinuityService | Ownership/atomicidad pendientes |
| Guardian | backend/workspaces/focus_guard.py AttentionGuardian; agents/http_api.py | Focus/input, no Guardian universal |
| Recursos | backend/agents/resource_governor.py; backend/workspaces/manager.py y leases.py | Runtime no medido |
| Connect/MCP | backend/connect/registry.py, service.py, mcp_server.py, provider.py; backend/mcp_host; backend/inference/router.py, vault.py, budget.py | Cuenta/scopes no inspeccionados |
| Memoria | backend/session_memory.py; backend/memory/task_memory.py, procedural_memory.py, skill_memory.py, ai_memory_adapter.py; action_learning.py | No se probó una graph memory unificada |
| OMNIS | Rama agrega backend/agents/context.py, continuity.py, live_guide.py, cua_reader.py, scene.py, overseer.py, reflex.py; sentinel.py, UIA/performance | Otra rama, no medido |
| Magic Pen | backend/magic_pen.py MagicPenService; backend/spatial/visual_intelligence.py, scene_document.py, assembly_generation.py; scripts/magic-pen geometry-engine/worker/client | Ledger VIE documenta source/browser; visual/native pendiente |
| Mobile | backend/mobile/gateway.py, http_api.py, control.py, transfer.py, trust_store.py, shared_state.py; mobile/*; scripts/mobile-gateway.js | /v1 protegido, no aceptación física |
| Code Studio | backend/code_studio/*; 1.AXX/scripts/code-studio/* | Mapear lifecycle/receipt por requisito |
| Voz | backend/speech/*, backend/mobile/voice.py, Tauri dictation/audio/realtime_chat y UI voice | Separar dictado/conversación/comando |
| Avatar/Notch | scripts/notch/*, scripts/agents/act-avatar.js, Rust tray/media | Dirty Notch no entra al staging |

Flujo por comprobar: canales → identidad/modo → contexto/consentimiento → plan → registry → TaskGraph → CommandService → ActionExecutor → adapter → verifier/receipt → persistence/events → proyecciones. No asumir convergencia.
