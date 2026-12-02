# AXX Global Functional Recovery — Integración Consolidada y Matriz de Aceptación (v0.23.18)

- **Fecha**: 2026-12-02
- **Rama consolidada**: `codex/axx-omnis` (base `ab66e11` + `e1cdeae` + `0c3b90b` + `4827769` + `51d1692` + `d858a98` + `5b999f8`)
- **Especificación técnica integrada**: `docs/integration/AXX-INTEGRACION-FUNCIONAL-Y-FLUJOGRAMAS.md` (75 fichas funcionales, 78 flujogramas Mermaid)
- **Publicación**: **NO PUBLICADO** (entrega local controlada instalada; publicación en GitHub pendiente de autorización explícita).

---

## 1. Integración Semántica sin Pérdidas

Se conservaron intactas todas las mejoras previas de `codex/axx-omnis` (`e1cdeae`, `0c3b90b`, `4827769`, `51d1692`) y se consolidaron únicamente las piezas no duplicadas de `antigravity/axx-global-recovery` (`b2ced2c`):

| Componente | Autoridad consolidada | Mejora integrada |
| --- | --- | --- |
| **12 herramientas OMNIS + Loop multi-ronda** | `backend/connect/chat_tools.py`, `backend/server.py` | Conservadas las 12 herramientas OMNIS (`axx_omnis_status`, `axx_sentinel_observe`, `axx_missions_status`, `axx_autopilot_mission`, `axx_agents_overseer`, `axx_evolution_learnings`, `axx_anticipation_opportunities`, `axx_magic_pen_guide`, `axx_computer_use_status`, `axx_discover_capabilities`, `axx_execute_capability`), loop hasta 4 rondas / 8 llamadas, composición con `live_context` y transferencia de misiones complejas a Autopilot/Continuity. Añadida guarda explícita para no reintentar nunca `unknown`, `awaiting_approval` ni `cancelled`. |
| **Protocolo Anthropic multi-turno** | `backend/inference/router.py`, `backend/inference/provider_settings.py` | Traducción OpenAI -> Anthropic de `assistant.tool_calls` a `tool_use` y de `role: tool` a bloques `user/tool_result` coalescidos. `provider_settings.py` garantiza `'tools'` en `capabilities` para proveedores `anthropic`, y se actualizó el perfil local `axx1` (`claude-sonnet-5-5`) en `%LOCALAPPDATA%\Axx\providers.json` sin tocar credenciales DPAPI. |
| **Magic Pen como capacidad UI** | `backend/connect/registry.py`, `1.AXX/scripts/axx-connect.js` | Registro de `axx.ui.magic_pen` (`open`, `close`, `status`, `explain`, `diagram`, `scene_3d`, `guide`) con readback sobre `Axx.magicPen`. |
| **Continuación limpia en Móvil** | `backend/mobile/gateway.py` | Cuando `axx_tool_continuation === true`, conserva la respuesta sintetizada sin volcar JSON crudo adicional, manteniendo el evento `operation.changed`. |

---

## 2. Identidad de Binarios y Recibos (v0.23.18)

### Artefactos compilados (`codex/axx-omnis` @ `5b999f8`)
| Artefacto | Tamaño (bytes) | SHA256 |
| --- | --- | --- |
| `Axx_0.23.18_x64-setup.exe` | `574,457,209` | `CEFE93999F4C43BA2F3D1BF9D9BEED71E8FD0DCCA7AECAB63B55298F7DA56EFE` |
| `src-tauri/target/release/Axx.exe` | `17,209,856` | `EB603EFC6EE95D9F9160E3E7ECA2014735A96CCD46FC9D5312272BEE38A5D8F4` |
| `dist/axx-backend/axx-backend.exe` | `45,562,214` | `7D3DFA8DDD2BF624164ACA93667F15347839B8F5F393290CB60E7EA2F4D4D408` |
| `workers/dictation-asr/target/release/axx-dictation-asr.exe` | `3,707,392` | `9CEA2B461E676D44D39CF7CF54F5F5A47D863D5F6EDB0E6A86F047DD4DD1BF30` |

### Instalación local controlada (`C:\Users\luigi\AppData\Local\Programs\Axx`)
- **Versión registrada en Windows**: `Axx 0.23.18`
- **Backup previo verificado**: `build/release-0.23.18/user-data-backup/` (**125,776 archivos** preservados: DBs SQLite, DPAPI, ACTs, proyectos, emparejamiento móvil y personalización)
- **`Axx.exe` instalado**: `17,209,856` bytes (`SHA256=0D7C412BF73E4D4A12B08DC3364A887E11DB38FC015EDF5D0988B9558BF9B639`)
- **`resources/axx-backend.exe` instalado**: `45,552,743` bytes (`SHA256=CFFB59613E1775B9B685C8E5266927BB03A65EDBB698C3D26AF1C2660555A59E`)
- **Arranque real verificado**: `Axx.exe` (PID `20404`, `46.9 MB` RAM, `0.55 s` CPU) + `axx-backend.exe` (PID `11324`, `68.9 MB` RAM, `2.13 s` CPU).

---

## 3. Verificaciones Ejecutadas y Matriz de Aceptación

| Bloque / Capacidad | Evidencia | Estado | Notas / Pendientes |
| --- | --- | --- | --- |
| **Regresión consolidada OMNIS + Global Recovery** (`test_omnis_chat_integration.py`, `test_global_recovery_consolidated.py`, `test_phase6_tools.py`, `test_prompts.py`, `test_omnis_sentinel_http.py`, `test_magic_pen.py`, `test_mobile3_upgrades.py`, `test_service.py`) | `86 passed, 40 subtests passed, 0 failed` | `PASS_INTEGRATION` | Cubre 12 herramientas OMNIS, descubrimiento ejecutable, loop multi-ronda, Anthropic `tool_use`/`tool_result`, `axx.ui.magic_pen`, Sentinel, Magic Pen, Mobile y Connect. |
| **Compatibilidad PC/Móvil + Baseline Visual (`validate_companion.py`)** | `build/companion-validation.json`: `contract` PASS, `renderer_build` 15/15 PASS, `backend_tests` 147 OK (1 skipped), `browser_tests` 84/84 PASS, `desktop file selector` 8/8 PASS | `PASS_INTEGRATION` | `mobile/design-baseline.json` y `/v1` intactos. Validación física en Android separada (`NOT_RUN`). |
| **Consistencia de versiones (`release.py check`)** | `PASS: desktop versions and README agree (v0.23.18)` | `PASS_SOURCE` | Sin publicación automática. |
| **Instalación y arranque nativo Windows `0.23.18`** | `Axx.exe` + `axx-backend.exe` activos con consumo base normal (`46.9 MB` / `68.9 MB`) | `PASS_INSTALLED` | Backup de 125,776 archivos disponible para rollback inmediato. |
| **Proveedores reales (`axx 11` / `gemma4:31b` y `axx1` / `claude-sonnet-5-5`) y 13 pruebas conversacionales interactivas en chat nativo** | `axx 11` y `axx1` confirmados en `%LOCALAPPDATA%\Axx\providers.json` con `capabilities` incluyendo `tools` | `NOT_RUN` | Requiere ejecución interactiva con inferencia live en la ventana abierta de AXX `0.23.18` (no se consumió cuota de pago automáticamente). |
| **Magic Pen visual completo (diagramas, 3D, edición, exportación, seguimiento en vivo)** | Contrato `axx.ui.magic_pen` + backend `test_magic_pen.py` PASS | `PARTIAL` | El readback de apertura/lanzamiento está conectado; la generación visual 2D/3D/guía en vivo requiere prueba interactiva con proveedor visual en `0.23.18`. |
| **Capacidades experimentales (`Anticipation M15`, `Computer Use` con `allow_input: true`, `CUA`)** | Clasificadas explícitamente como `experimental: true` / `PERMISSION_REQUIRED` | `PARTIAL` | Mantienen barreras de autorización independientes; no habilitadas por defecto. |
