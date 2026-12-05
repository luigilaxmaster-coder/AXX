# AXX — Flujos Funcionales Implementados (`AXX-FUNCTIONAL-FLOWS.md`)

> Adaptación al código implementado de `AXX-INTEGRACION-FUNCIONAL-Y-FLUJOGRAMAS.md` sobre `codex/axx-omnis`.
> Inventario estructurado de las 75 fichas: `build/omnis/integration-acceptance-matrix.json`.

## 1. Arquitectura transversal implementada (P0 + P1)

1. **Contexto operativo dinámico sin fugas de privacidad (`backend/connect/chat_tools.py:build_operational_context`):**
   - Inyectado en el servidor (`backend/server.py:/axx-api/chat`) con versión instalada, proveedor/modelo activos, `allow_paid`, perfiles Secure Vault DPAPI (sin secretos), estado real de Project Infinity Supervisor, agentes conectados, grants activos de Sentinel y herramientas invocables.
   - **Barrera de privacidad:** nunca adjunta observaciones de pantalla ni títulos de ventana automáticamente al proveedor externo; solo se observan mediante `axx_sentinel_observe` bajo demanda o mediante `live_context` con concesión vigente (`grant_id`).
2. **Catálogo unificado y descubrimiento ejecutable (`backend/connect/chat_tools.py:catalog` + `axx_discover_capabilities` + `axx_execute_capability`):**
   - Expone 14 herramientas en el chat (`3` originales de registro + `11` herramientas OMNIS diferenciadas entre consultivas `[LECTURA]/[OBSERVACIÓN]` y ejecutivas `[EJECUTIVA]`).
   - `axx_discover_capabilities` proyecta en vivo los comandos ejecutables de `CommandService` (`execution_enabled=True`) con su `command_id` canónico y `input_schema`.
   - `axx_execute_capability` ejecuta cualquier `command_id` descubierto pasando estrictamente por `CommandService` → `ActionExecutor` → journal y puerta de permisos.
   - `axx_autopilot_mission` (ejecutiva: `create|pause|resume|list`) queda diferenciada de `axx_missions_status` (solo lectura).
3. **Bucle multironda con identidades por paso y composición con Live Context / Streaming (`backend/server.py:/axx-api/chat`):**
   - Hasta **4 rondas** y **8 llamadas por turno** (`MAX_TOOL_ROUNDS=4`, `MAX_TOOL_CALLS_PER_TURN=8`), con `step_operation_id(request_id, round_index, call_index, canonical_id, args_sha256)` único por paso.
   - `live_context` y `axx_tools` pueden componerse cuando `grant_id` es válido, revalidando `context_lease['validate']()` antes de cada ronda de continuación.
   - Compatible con `selection_mode` (`manual`, `automatic_free`, `auto`) y con `stream=True` (respuesta SSE de compatibilidad con `axx_tool_receipt`, `axx_tool_receipts`, `axx_tool_rounds` y `axx_tool_continuation`).
4. **Corrección de `omnis_overview()` (`backend/agents/http_api.py:201`):**
   - Sustituyó el atributo inexistente `sentinel.sources` por `self.sentinel.grants` bajo `self.sentinel.lock`, exponiendo `active_grants_count` y `omnis_sentinel_enabled` reales.
5. **Presentación directa en el chat (`1.AXX/Axx.html:6868`):**
   - Cuando `axx_tool_continuation === true`, muestra la respuesta interpretada por el modelo directamente en el chat (sin sustituirla por `"Acción verificada en Axx. Consulta sus detalles en Comandos."`).
   - Ante bloqueos muestra `receipt.error.message` y `receipt.error.alternative`.

## 2. Mapa de archivos modificados

- `backend/connect/chat_tools.py`: registro unificado, descubrimiento ejecutable, herramienta ejecutiva Autopilot, `dispatch_batch` con IDs por paso y contexto operativo sin fugas de pantalla.
- `backend/server.py`: admisión compuesta `live_context` + `axx_tools` + `stream=True`, bucle de continuación multironda (`4` rondas / `8` llamadas).
- `backend/agents/http_api.py`: corrección de `SentinelService.grants` en `omnis_overview()`.
- `1.AXX/Axx.html`: renderizado de continuación natural y explicaciones claras de bloqueos (`#inline-styles` protegido intacto).
- `backend/tests/test_omnis_chat_integration.py`: regresión automatizada del puente completo.
