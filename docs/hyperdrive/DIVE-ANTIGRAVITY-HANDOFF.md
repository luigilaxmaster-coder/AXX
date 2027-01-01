# PROJECT DIVE — Antigravity Support & One-Touch Setup Handoff

**Fecha:** 2026-12-29
**Rama:** `antigravity/axx-dive-support`
**Worktree independiente:** `C:\Users\luigi\Desktop\axx2-dive-support`
**Autor Git:** `luigilaxmaster-coder <luigilaxmaster-coder@users.noreply.github.com>` (sin trailers de coautoría IA)

---

## 1. Rama y commits

- **Base DIVE:** `e4d029e5` (`codex/axx-dive-integration`, no tocado)
- **Merge Ultra Convergence:** `72925280` (`codex/axx-ultra-convergence`, no tocado) → merge limpio `e2a3991d` (`EXIT=0`, cero conflictos)
- **Commit de código, pruebas y scripts:** `3ce07ef4` (`3ce07ef454493af0b6618d0eac4847b94eb6f35c`) — *20 files changed, 6284 insertions(+), 24 deletions(-)*
- **Commit de este handoff:** commit inmediatamente posterior a `3ce07ef4` en `antigravity/axx-dive-support`
- **Aislamiento verificado:** NO se modificó el checkout raíz (`codex/magic-pen-vie`), NO se modificaron los worktrees activos de Claude (`.claude/worktrees/*`, `codex/axx-dive-integration`), NO se mató ningún proceso `Axx.exe` / `axx-backend.exe`, NO se tocó `main`, NO se cambió la versión `0.39.1`, NO se publicó ningún release y `mobile/design-baseline.json` permanece intacto.

---

## 2. Cambios implementados (mapa exclusivo de archivos)

| Subsistema | Archivos creados / editados | Resumen |
| --- | --- | --- |
| **CUA / Captura segura** | `backend/actions/native_capture.py`, `backend/computer_vision.py`, `backend/tests/test_cua_capture_ownership.py` | Guardia Win32 Z-order (`WindowFromPoint` + `GetAncestor(GA_ROOT)` + `DwmGetWindowAttribute` + `MonitorFromWindow` + `GetDpiForWindow`). Bloquea `BitBlt` desde `dib.screen` con `CAPTURE_OCCLUDED_BY_OTHER_WINDOW` cuando otra ventana (ej. Chrome) cubre el objetivo. Añade `capture_generation`, `surface_isolated`, `z_order_verified`, `execution_context` y `assert_capture_matches_target()`. |
| **LIVE Protocol fixes (4 de 6)** | `backend/live/protocol.py` | (1) `ToolCallBuffer` envenena/expulsa `call_id` tras `stream_diverged` (evita ejecución posterior); (2) `AdaptiveVad` corrige timestamps falsy `t=0.0` (`is None`); (3) `AX_ROLE_WORDS` limpia literales `?` corruptos y separa `button` de `tab`/`link`; (5) `Para un segundo` → `PAUSE` y `abre la otra pestaña` → `['Control', 'Tab']`. |
| **One-Touch «Configurar AXX DIVE»** | `backend/live/dive_setup.py`, `backend/live/dive_diagnostics.py`, `backend/live/http_api.py` | Autodetección de 16 subsistemas, 5 perfiles reales (`recommended`, `fast`, `quality`, `economy`, `custom`), `apply_dive_profile` sobre `live.profile` + `UnifiedIntelligenceProfile.save()` (sin store paralelo), `run_voice_self_test`, diagnóstico/reparación reversible de 12 categorías y 5 rutas `/axx-api/live/dive-setup/*`. |
| **UI «Configurar AXX DIVE»** | `1.AXX/scripts/live/dive-setup-ui.css`, `1.AXX/scripts/live/dive-setup-ui.js`, `1.AXX/Axx.html` (+2 tags) | Interfaz unificada Apple-inspired dark/light, cero `localStorage`, cero secretos, alerta explícita HTTP 401 (`axxx3`) con botón a Ajustes, 5 perfiles con controles inline en `Personalizado`, medidor RMS de micrófono, reproducción de muestra TTS y pestaña «Comprobar y reparar». |
| **Antigravity + Conexiones Universales** | `backend/convergence/antigravity_adapter.py`, `backend/convergence/local_discovery.py`, `backend/convergence/__init__.py`, `backend/convergence/http_routes.py` | Adaptador oficial `agy 1.5.20` (sin extracción de credenciales ni evasión de cuotas, entorno limpio sin `AXX_API_*`, guardia obligatoria de conflictos de archivos/worktree, lectura segura de artefactos sin traversal). Matriz honesta de 17 plataformas (`build_connections_matrix`), auditoría por conexión Ollama Cloud (`probe_ollama_cloud_connections`), rutas `/antigravity/*` y `/connections/matrix`. |
| **Spaces Workstations** | `backend/convergence/space_workstations.py` | Helper `bind_workstation_resources()` para vincular modelos, conexiones, apps, recursos, archivos y herramientas MCP por Space sin crear 12 VMs y preservando el broker existente. |
| **Suite y scripts de evidencia** | `backend/tests/test_dive_support_suite.py`, `scripts/bench_ollama_dive_models.py`, `scripts/bench_voice_pipeline.py`, `scripts/audit_universal_connections.py`, `scripts/verify_dive_support_e2e.py` | 14 escenarios + 4 regresiones de `protocol.py`, benchmarks reales de Ollama Cloud y voz, auditoría real de 17 plataformas y verificación E2E + 4 capturas Chromium. |

**Archivos activos de Claude NO modificados (cero conflictos garantizados):** `backend/live/service.py`, `backend/live/unified.py`, `backend/live/ws.py`, `backend/ollama_cloud.py`, `1.AXX/scripts/live/freefall-live.js`, `1.AXX/scripts/live/one-touch-live.js`, `1.AXX/scripts/test-native-music.cjs`, `backend/tests/test_model_arena_catalog.py`, `scripts/run_dive_ab.py`, `scripts/run_model_arena*.py`.

---

## 3. Configuración recomendada («Configurar AXX DIVE»)

Los 5 perfiles modifican realmente `live.profile` (`setup`, `tts`, `engine`) y `UnifiedIntelligenceProfile` (`preference`, `primary_model`, `budget_mode`) reutilizando el almacén SQLite existente, preservando `auto_grant=False`, `auto_purchase_credits=False`, reserva AX Connect del **30%**, Vault DPAPI, Guardian, SENTINEL y Defender:

| Perfil | `intelligence_preference` | `fast_model` | `reasoning_model` | `vision_model` | `fallback_model` | TTS / Respaldo |
| --- | --- | --- | --- | --- | --- | --- |
| **`recommended`** (Automático recomendado) | `auto` | `glm-5.3-flash` | `mimo-v2.6-pro` | `gemma4:31b` | `deepseek-v4.1-flash:1214` | `piper` / `moss` |
| **`fast`** (Máxima velocidad) | `fast` | `glm-5.3-flash` | `glm-5.3-flash` | `gemma4:31b` | `deepseek-v4.1-flash:1214` | `piper` / `none` |
| **`quality`** (Máxima calidad) | `max` | `mimo-v2.6-pro` | `deepseek-v4-pro:0813` | `mistral-large-4` | `gemma4:31b` | `moss` / `piper` |
| **`economy`** (Económico) | `economy` | `mimo-v2.6-flash` | `glm-5.3-flash` | `gemma4:31b` | `beam` | `piper` / `none` |
| **`custom`** (Personalizado) | `manual` | editable | editable | editable | `deepseek-v4.1-flash:1214` | editable |

**Enrutado por capacidad:** `R0` = REFLEX local determinista (<5 ms, $0) · `R1` = `glm-5.3-flash` (chat/herramientas) · `R1 visual` = `gemma4:31b` (interactivo) / `mistral-large-4` (OCR estricto de etiquetas) · `R2` = `mimo-v2.6-pro` · ASR/TTS independientes · Gemini Native opcional (no autorizado) · AX Connect reserva 30%.

---

## 4. Modelos seleccionados y evidencia real (`REAL_PROVIDER`)

### 4.1 Auditoría Ollama Cloud (DPAPI Vault, 0 secretos expuestos)

| Conexión | `/api/tags` (público) | `/v1/models` (público) | `/api/balance` (privado) | `/v1/chat/completions` | Estado real |
| --- | :---: | :---: | :---: | :---: | --- |
| **`axxx3`** (índice 3) | 200 (30) | 200 (30) | **401** | **401** | `AUTH_EXPIRED` — **causa raíz del 401** |
| **`axx1.1`** (índice 20) | 200 (30) | 200 (30) | **200** | **200** (363.0 ms) | `CONNECTED_VERIFIED` |
| **`AXX Ultra Geometry`** (índice 21) | 200 (30) | 200 (30) | **200** | **200** (435.2 ms) | `CONNECTED_VERIFIED` |

- Balance compartido: `included $0 / $60` (periodo hasta `2027-01-16T18:27:20Z`), `purchased $18.60316 → $18.58926`.
- **Gasto total real del benchmark de 16 modelos:** **`$0.0139`** (tope $0.50; `spend_aborted: false`).

### 4.2 Benchmark de 16 modelos Ollama Cloud vía `axx1.1` (`build/dive-support/ollama-cloud-benchmark.json`)

| Modelo | Categoría | Tool TTFT (ms) | Intent total (ms) | Visión TTFT (ms) | Grounding IoU / notas | Finalista p50/p95/p99 (ms) | Cancelación (ms) |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: |
| **`glm-5.3-flash`** ⭐ | fast_flash | **396.7** | 552.5 (OK) | — | — | **295.9 / 312.3 / 313.4** | **0.39** |
| `deepseek-v4.1-flash:1214` | fast_flash | 635.7 | 819.7 (OK) | — | — | — | — |
| `mimo-v2.6-flash` | fast_flash | 728.3 | 999.3 (OK) | — | — | — | — |
| `beam` | fast_flash | 887.9 | 1303.2 (OK) | — | Economía mínima | — | — |
| `minimax-m3.1-flash` | fast_flash | 400.5 | 665.5* | — | *Agotó `max_tokens=96` en reasoning | — | — |
| `gpt-oss:20b` | fast_flash | 537.7 | 895.5* | — | *Agotó `max_tokens=96` en reasoning | — | — |
| `inkling-2-small` | fast_flash | 1021.2 | 1409.0* | — | *Agotó `max_tokens=96` en reasoning | — | — |
| `ergo` | fast_flash | 2268.7 | 2278.3* | — | *Agotó `max_tokens=96` en reasoning | — | — |
| **`gemma4:31b`** ⭐ | vision_multimodal | **389.0** | **434.3** (OK) | **367.4** | **IoU 0.975** (6× más rápido) | **336.4 / 350.8 / 352.8** | **0.22** |
| `mistral-large-4` | vision_multimodal | 1467.3 | 1529.5 (OK) | 2205.5 | IoU 0.85, etiqueta `"Continuar"` OK | 1081.3 / 2152.9 | — |
| `glm-5.4` | vision_multimodal | 451.5 | 658.7 | 338.6* | *200 OK, agotó `max_tokens=128` en reasoning | 350.0 / 357.1 | — |
| `kimi-k3.1-pro` | vision_multimodal | 837.5 | 996.5* | 564.8* | *Filtró tokens `<\|open\|>tools<\|sep\|>` en content | — | — |
| **`mimo-v2.6-pro`** ⭐ | reasoning_code | **572.1** | **637.4** (OK) | — | — | **479.6 / 503.2 / 506.4** | — |
| `deepseek-v4-pro:0813` | reasoning_code | 1086.4 | 1035.1 (OK) | — | Runner-up R2 | — | — |
| `nemotron-3.5-super` | reasoning_code | 323.7 | 702.7* | — | *Agotó `max_tokens=96` en reasoning | — | — |
| `kimi-k2.7-code` | reasoning_code | 731.2 | 1160.8* | — | *Agotó `max_tokens=96` en reasoning | — | — |

### 4.3 Pipeline de voz (`build/dive-support/voice-pipeline-benchmark.json`, 0 descargas, $0)

- **Dispositivos reales (`LOCAL_REAL_EFFECT`):** 13 entradas (predet. idx 1 `Gruppo microfoni Intel`, 4 ch) · 18 salidas (predet. idx 3 `Samsung Soundbar J-Series`, 8 ch).
- **TTS `windows_sapi`:** **SIN voz española instalada** (solo `en-US` Zira e `it-IT` Elsa). Media 720.8 ms (691.6–767.9 ms, cold start PowerShell/llamada).
- **TTS `piper:es_MX-ald-medium` (venv aislado en caché):** frío 7343.3 ms (RTF 2.45); **caliente 137.7–583.0 ms (RTF 0.124–0.152)**.
- **ASR `faster-whisper-base` (`int8`, CPU, `local_files_only=True`):** carga **948.7 ms**.
  - Sobre audio **Piper `es-MX`**: media **1298.1 ms** (RTF 0.651), **WER 0.1875**, **CER 0.0682** (**0.0000 WER en 3/4 frases**).
  - Sobre audio **SAPI `en-US`**: media 1172.1 ms (RTF 0.394), **WER 0.4643**, **CER 0.1739**.
- **`AdaptiveVad` (`UNIT_SYNTHETIC`):** 4/4 PASS (pausa 140 ms, endpoint 300 ms, extensión 600 ms, `noise_escape` 940 ms, barge-in 60 ms). Coste 77.78 µs/frame vs `webrtcvad` 3.85 µs/frame.
- **No instalados (evaluados):** `parakeet`, `silero_vad`, `gemini_live` (`google.genai`), `livekit`, `pipecat`, `elevenlabs`. `moss` detectado en disco (no ejecutado para no cargar CPU).

---

## 5. Pruebas y niveles de evidencia

- **Suite focalizada de 10 archivos:** **`152 passed, 114 subtests passed in 72.86s`** (0 fallos):
  - `test_cua_capture_ownership.py` (5 passed — incluye smoke test Win32 real `NATIVE_HOST`)
  - `test_dive_support_suite.py` (18 passed — los 14 escenarios + 4 regresiones de `protocol.py`)
  - `test_live_parity_{audio,grounding,stream,language}.py`, `test_freefall_live.py`, `test_one_touch_live.py`, `test_ultra_convergence_workflows.py`, `test_application_tools.py`
- **Validación Companion (`build/dive-support/companion-validation.json`):** **PASS** (302 inputs: contract 16/16, renderer_build OK, backend 156/156 [1 skip], browser 90/90, file selector 8/8).
- **Verificación E2E + UI (`scripts/verify_dive_support_e2e.py`):** **PASS** (`REAL_HOST_READONLY + BROWSER_FIXTURE`), 0 console errors, 0 page errors. Capturas en `build/dive-support/screenshots/`: `dive-setup-dark.png`, `dive-setup-light.png`, `dive-custom-profile.png`, `dive-diagnostics.png`.
- **Higiene:** `git diff --check` = 0, `node --check 1.AXX/scripts/live/dive-setup-ui.js` = 0, `SECRET_HITS: []`, `mobile/design-baseline.json` sin cambios, Windows Defender activo (`AMServiceEnabled=true`, `AntivirusEnabled=true`, `RealTimeProtectionEnabled=true`).

### Matriz de los 14 escenarios (`backend/tests/test_dive_support_suite.py`)

| # | Escenario | Nivel de evidencia | Resultado |
| ---: | --- | --- | --- |
| 1 | Conversación por voz (VAD + ASR/TTS inventory) | `UNIT` + `LOCAL_REAL_EFFECT` (bench) | PASS (física humana pendiente) |
| 2 | Abrir Spotify | `UNIT` | PASS |
| 3 | Abrir Antigravity + guardia de autorización/traversal | `UNIT` + `NATIVE_HOST` (`agy 1.5.20`) | PASS |
| 4 | Abrir Chrome y navegar + conflict check | `UNIT` | PASS |
| 5 | Cambiar pestañas (`CHANGE_TARGET` + `['Control','Tab']`) | `UNIT` | PASS |
| 6 | Escribir en aplicación (bloqueo mismatch captura) | `UNIT` | PASS |
| 7 | Señalar un control (AX grounding + `point`) | `UNIT` | PASS |
| 8 | Ejecutar múltiples instrucciones / perfiles efectivos | `UNIT` + `INTEGRATION` | PASS |
| 9 | Interrumpir y corregir (dominicano `Ajá, sigue` / `Para un segundo`) | `UNIT` | PASS |
| 10 | Tomar control manual (bloqueo superficie no verificada) | `UNIT` | PASS |
| 11 | Conversar mientras un Act trabaja (12 Acts + Spaces sin VMs) | `UNIT` | PASS |
| 12 | Recuperarse ante fallo proveedor (`axxx3` 401 + auto-reparación segura) | `UNIT` + `REAL_PROVIDER` (bench) | PASS |
| 13 | Usar herramienta MCP y matriz de 17 plataformas | `INTEGRATION` + `REAL_HOST_READONLY` | PASS |
| 14 | Recuperar configuración tras reiniciar (SQLite real) | `INTEGRATION` | PASS |

---

## 6. Métricas clave medidas

- Descubrimiento DIVE completo en host real: **2058.1 ms** (13 mics, 18 salidas, 3 conexiones Ollama Cloud, 10 apps locales, `agy 1.5.20`).
- Diagnóstico 12 categorías (`apply_repairs=False`): `ok: 8, warn: 2, fail: 0, needs_owner: 2`.
- Conexiones reales auditadas (17 plataformas, `build/dive-support/connections-audit.json`): **3 `CONNECTED_VERIFIED`** (`ollama_cloud` parcial, `github` `gh 2.102.0`, `antigravity` `agy 1.5.20`), **8 `INSTALLED_LOCAL`** (`obsidian` 2 vaults, `blender` 4.5.5 LTS, `ffmpeg` 9.0.2, `codex` 0.178.0, `claude_code` 2.1.332, `voice_services`, `creative_providers`, `mcp_tools`), **1 `NEEDS_AUTH`** (`google_workspace`), **5 `NOT_INSTALLED`** (`figma`, `notion`, `freecad`, `comfyui`, `n8n`).

---

## 7. Defectos encontrados (causa raíz)

1. **Ollama Cloud HTTP 401 (`axxx3` shadowing):** `axxx3` (índice 3) devuelve 200 en endpoints públicos pero **401** en `/api/balance` y `/v1/chat/completions`, y precede a `axx1.1` (índice 20) y `AXX Ultra Geometry` (índice 21) que sí devuelven **200**.
2. **Captura CUA devolviendo Chrome en vez de AXX:** `backend/actions/native_capture.py` caía a `BitBlt` sobre `dib.screen` tras `PrintWindow` negro/fallido sin verificar qué proceso poseía realmente los píxeles visibles (`WindowFromPoint` / Z-order). (`uia_worker.ps1` verificado read-only: NO hace fallback a `CopyFromScreen`.)
3. **6 defectos LIVE reproducibles** (`build/dive-support/live-upstream-review.md`):
   - **D1 (HIGH — corregido en `protocol.py`):** `ToolCallBuffer` no envenenaba `call_id` tras `stream_diverged`.
   - **D2 (MEDIUM — corregido en `protocol.py`):** `AdaptiveVad` falsy `t=0.0` impedía `speech_ended`.
   - **D3 (MEDIUM — corregido en `protocol.py`):** `AX_ROLE_WORDS` contenía literales `?` corruptos y bleed `button`↔`tab`/`link`.
   - **D4 (HIGH — PENDIENTE en `service.py:5874-5882` para Claude):** `LiveService.ground` puntúa `ax_elements` antes de filtrar por `current_window.window_id`, permitiendo que una ventana obsoleta bloquee un match válido actual.
   - **D5 (LOW/MED — corregido en `protocol.py`):** `Para un segundo` → `CORRECTION` en vez de `PAUSE`; `abre la otra pestaña` → `open_app('otra pestana')` en vez de `['Control','Tab']`.
   - **D6 (HIGH — PENDIENTE en `service.py:860-878` para Claude):** `LiveService._ollama_cloud_key` devuelve la primera clave legible del Vault (`axxx3` 401 sombrea `axx1.1` 200).
4. **Windows SAPI sin voz española:** provoca 0.4643 WER frente a 0.1875 WER con `piper:es_MX-ald-medium`.
5. **Quirk de proveedor:** `kimi-k3.1-pro` filtró tokens `<|open|>tools<|sep|>` en content.
6. **Oportunidades upstream prioritarias (9 repos):** evaluar **Pipecat Smart Turn v3** (~8 MB int8 ONNX, español nativo) en `_complete_early_final`; añadir **deadband físico de takeover** estilo **DeskDive** en `capture.rs`/Tauri; reflexión System 2 asíncrona post-acción estilo **MiniSkydive**.

---

## 8. Correcciones aplicadas

- Guardia de propiedad Z-order + `assert_capture_matches_target()` + proveniencia completa en `native_capture.py` / `computer_vision.py`.
- 4 correcciones quirúrgicas + tests en `backend/live/protocol.py` (D1, D2, D3, D5).
- «Configurar AXX DIVE» backend + UI + «Comprobar y reparar AXX» (12 checks, nunca oculta 401 ni borra preferencias ni auto-concede).
- Adaptador oficial `AntigravityAdapter` (`agy 1.5.20`) + matriz honesta de 17 plataformas.
- `bind_workstation_resources()` para Spaces sin VMs.

---

## 9. Bloqueos honestos

- **Instalación / build Windows:** pospuesta intencionalmente para no interferir con `Axx.exe` activo ni el ciclo de reconstrucción de Claude 0.40.0.
- **`axxx3` HTTP 401:** requiere rotación/reautenticación por el propietario en Ajustes → Proveedores.
- **Aceptación física de voz/AEC/double-talk/teléfono:** no sustituida por fixtures; requiere micrófono humano y dispositivo físico tras integrar Claude.
- **Integraciones que requieren auth/instalación opcional:** Google Workspace OAuth PKCE, ElevenLabs, Gemini Native Live, Figma, Notion, FreeCAD, ComfyUI, n8n.

---

## 10. Archivos que Claude debe integrar

1. **Integrables directamente desde `antigravity/axx-dive-support` (`3ce07ef4`):**
   - `backend/actions/native_capture.py`, `backend/computer_vision.py`, `backend/tests/test_cua_capture_ownership.py`
   - `backend/live/protocol.py`, `backend/live/dive_setup.py`, `backend/live/dive_diagnostics.py`, `backend/live/http_api.py`
   - `backend/convergence/__init__.py`, `backend/convergence/antigravity_adapter.py`, `backend/convergence/http_routes.py`, `backend/convergence/local_discovery.py`, `backend/convergence/space_workstations.py`
   - `1.AXX/scripts/live/dive-setup-ui.css`, `1.AXX/scripts/live/dive-setup-ui.js`, `1.AXX/Axx.html` (+2 líneas)
   - `backend/tests/test_dive_support_suite.py`, `scripts/audit_universal_connections.py`, `scripts/bench_ollama_dive_models.py`, `scripts/bench_voice_pipeline.py`, `scripts/verify_dive_support_e2e.py`
2. **2 parches pendientes en `backend/live/service.py` (no tocado por Antigravity):**
   - **Defect 4 (`service.py:5874-5882`):** en `ground()`, filtrar `context['ax_elements']` por `current_window.window_id` *antes* de llamar a `proto.match_ax_element(...)`; emitir `ax_rejected='window_mismatch'` solo si no hubo match en la ventana actual.
   - **Defect 6 (`service.py:860-878`):** en `_ollama_cloud_key()`, priorizar la conexión activa elegida por el perfil (ej. `axx1.1`) o excluir conexiones marcadas `AUTH_EXPIRED` solo en descubrimiento de catálogo, devolviendo `auth_failed_entries` explícitamente (sin ocultar jamás un 401 del proveedor seleccionado).

---

## 11. Requisitos que necesitan intervención del propietario

1. **Reautenticar `axxx3` (HTTP 401)** en *Ajustes → Proveedores (Vault)* (o deshabilitarla si ya no se usa).
2. **Aceptar explícitamente `AXX LIVE — PERSONAL` (P6/I2)** en *Autorizaciones* después de revisar las exclusiones (AXX no auto-concede permisos).
3. **Activar consentimiento de pantalla/micrófono** cuando esté listo para uso real en voz.
4. **Autorizar explícitamente** Google Workspace OAuth PKCE / Gemini Native / ElevenLabs si desea activarlos (compras automáticas permanecen desactivadas; reserva AX Connect 30% intacta).
5. **Ejecutar aceptación física de voz/AEC/double-talk/teléfono** una vez Claude integre su motor 0.40.0 y esta rama.

---

## Actualización Fase 2 — Sincronización 0.40.0 (`bae5e17c`), Voz Piper real, Smoke Test 1-clic y Takeover Guard

**Fecha:** 2026-12-29
**Base sincronizada:** `bae5e17c` (`claude/axx-vertex`, fast-forward limpio sobre `46e2028c`, 0 conflictos). Claude ya integró nuestra Fase 1 en `d0492c25`, preservando `personal_status()`, `mcp_host`, `routing.R3.model` y la voz elegida por el propietario en `dive-setup-ui.js`.

### Cambios nuevos de Fase 2 (sin tocar `service.py`, `piper_tts.py`, `simplicity.py` ni `Axx.html`)

- **Piper-first en `run_voice_self_test` (`backend/live/dive_setup.py`):** ahora prioriza `PiperSpeechService` local con voces españolas ya instaladas (`piper:es_MX-ald-medium` → `es-MX`, 10 voces detectadas, `0` descargas, `external_calls: 0`), usando Windows SAPI solo como respaldo. Se corrigió el uso de la propiedad booleana `svc.available` (antes invocada como método).
- **Prueba rápida 1-clic (`run_dive_smoke_test` + `POST /axx-api/live/dive-setup/smoke-test` + botón «Probar DIVE ahora»):** mide REFLEX local, propiedad Win32 Z-order, voz local (ASR/TTS), `agy` CLI y (con `run_cloud=True`) un stream mínimo a `axx1.1 / gemma4:31b` sin filtrar secretos y mostrando explícitamente cualquier conexión `401` (`axxx3`).
- **Hallazgo real de reasoning en Ollama Cloud:** en el endpoint `/v1/chat/completions`, `glm-5.3-flash` consumió incluso `max_tokens=256` (y `think=false`/`reasoning_effort='none'`) dentro de `reasoning` con `content` vacío (`971.8 ms`). En cambio **`gemma4:31b`** respondió `'listo.'` en **`334.7 ms` TTFT** (`448.0 ms` total, `first_reasoning_ms: null`). Recomendación para Claude: priorizar `gemma4:31b` para respuestas directas cortas/visión interactiva sin overhead de reasoning.
- **Guardia física de takeover estilo DeskDive (`backend/live/takeover_guard.py` + `backend/tests/test_takeover_guard.py`):** `PhysicalTakeoverGuard` con deadband de puntero (`18 px`), ventana de gracia para entrada sintética (`250 ms`), detección de salto `GetLastInputInfo`, disparo **exactamente una vez** por ráfaga y liberación cercada por `epoch`. `Win32TakeoverWatcher` usa solo lectura Win32 (`GetCursorPos` + `GetLastInputInfo`, cero hooks globales, cero inyección DLL).

### Recibo real de aceptación 0.40.0 (`build/dive-support/acceptance-0400-receipt.json`, `REAL_HOST_PLUS_PROVIDER`)

| Chequeo | Estado | Métrica real |
| --- | :---: | --- |
| `REFLEX local` (20 iters) | `OK` | **p50 0.1929 ms / p95 0.3055 ms** (`['Control','Tab']`) |
| `Captura Z-order` | `OK` | **29.0 ms** (`visible_ratio=0.7545`, `dpi=120`) |
| `Voz Piper es-MX` (`piper:es_MX-ald-medium`) | `OK` | `172,062 bytes` · `3.901 s` · frío `10,399.5 ms` / caché **`22.9 ms`** (`external_calls: 0`) |
| `Antigravity CLI` (`agy 1.5.20`) | `OK` | **39.3 ms** (`INSTALLED_LOCAL`) |
| `Ollama Cloud TTFT` (`axx1.1 / gemma4:31b`) | `OK` | **TTFT 334.7 ms** · total `448.0 ms` · `reply_preview: "listo."` · `401 en axxx3` |
| `Takeover Guard Win32 probe` | `OK` | `GetCursorPos` + `GetLastInputInfo` lectura OK (`x=1450, y=21`) |

### Regresiones y estado de defectos en `service.py`

- **Suite focalizada (7 archivos):** **`139 passed, 57 subtests passed in 76.95s`** (0 fallos): `test_takeover_guard.py`, `test_cua_capture_ownership.py`, `test_dive_support_suite.py`, `test_one_touch_live.py`, `test_freefall_live.py`, `test_live_task.py`, `test_ultra_convergence_workflows.py`.
- **UI E2E (`verify_dive_support_e2e.py`):** **PASS** (0 errores consola/página, tira de resultados «Probar DIVE ahora» verificada visualmente en `build/dive-support/screenshots/dive-setup-dark.png`).
- **Higiene:** `git diff --check` = 0, `node --check dive-setup-ui.js` = 0, `mobile/design-baseline.json` intacto, Defender activo (`RealTimeProtectionEnabled=true`).
- **Defectos pendientes en `backend/live/service.py` (no tocado por Antigravity; verificación estática en `bae5e17c`):**
  - **Defect 4 (`ground()` pre-filtro `window_id`):** **ABIERTO** (`true`).
  - **Defect 6 (`_ollama_cloud_key()` shadowing de `axxx3`):** **ABIERTO** (`true`).

---

## Actualización Fases 3 y 4 — Rendimiento Piper, `gemma4:31b` Multi-Turno, ASR Dominicano, One-Touch DIVE + ULTRA CONVERGENCE y Suite Final 0.40.0

**Fecha:** 2026-12-29
**Base sincronizada:** `ee875601` (`claude/axx-vertex`). *(Nota de coordinación: Claude ya fusionó nuestra Fase 2 en `f1d70a16` y resolvió los Defectos 4 y 6 en `8003b636`; Antigravity no tocó `backend/live/service.py` ni ningún archivo del núcleo LIVE ni `Axx.html`.)*

### 1. Reducción de arranque frío de Piper sin procesos persistentes (`backend/speech/piper_tts.py`, `resources/piper_worker.py`)

- **Diagnóstico real del cuello de botella (`build/dive-support/piper-cold-start-bench.json`, `LOCAL_REAL_EFFECT`):**
  - La lectura de disco es despreciable (`es_MX-ald-medium.onnx` 60.3 MB: **111.1 ms**; `es_ES-carlfm-x_low.onnx` 26.8 MB: **29.2 ms**).
  - La inicialización de **`onnxruntime 1.31.1 InferenceSession`** domina el arranque frío (**7,485.4 ms** en `es_MX-ald-medium`, **8,946.8 ms** en `es_ES-carlfm-x_low`) independientemente de `GraphOptimizationLevel`, `enable_mem_pattern`, `enable_cpu_mem_arena` o hilos (`path_t1` 6.78 s, `path_t8` 6.67 s).
  - Por tanto `es_ES-carlfm-x_low` **NO** acelera el arranque frío frente a `es_MX-ald-medium` (12,415.8 ms vs 12,873.4 ms frío total); se mantiene `es_MX-ald-medium` con `ORT_ENABLE_ALL` + `ORT_SEQUENTIAL` + `log_severity_level=3`.
- **Optimización implementada (0 descargas, 0 procesos residuales):**
  - **Pre-calentamiento de caché en disco (`prewarm_phrases(..., close_after=True)`):** pre-sintetizó las 7 frases puente DIVE (`Listo.`, `Entendido.`, `Un momento.`, `Aquí estoy.`, `Abriendo.`, `Perfecto.`, `Listo, ya está.`) en 12.3 s y cerró el worker de inmediato (`worker_alive: false`).
  - **Respuesta fría instantánea desde disco:** una instancia nueva de `PiperSpeechService` respondió `"Listo."` en **`309.6 ms` con `worker_spawned: false`** (vs **`12,873.4 ms`** frío sin caché → **41.6× más rápido** y cero proceso lanzado).
  - **Auto-cierre por inactividad (`idle_timeout_seconds=180.0`, `AXX_PIPER_IDLE_SECONDS`):** temporizador daemon seguro que libera el worker tras 180 s de reposo. Validado en vivo con TTL=1.5 s (PID `34156` cerrado en `1,573.2 ms`, `lingering_worker_alive: false`).
- **Tests:** `backend/tests/test_piper_tts.py` (**12/12 PASS**, incluye `test_idle_auto_reap_stops_worker_and_respawns_cleanly` y `test_prewarm_phrases_caches_to_disk_and_stops_worker`).

### 2. Evaluación real multi-turno de `gemma4:31b` en español dominicano (`scripts/bench_gemma4_multiturn.py` → `build/dive-support/gemma4-multiturn-eval.json`)

- **Escenario (`REAL_PROVIDER`, conexión `axx1.1`, 6 turnos con historial completo y streaming):** T1 saludo dominicano (*"Klk Axx..."*), T2 3 pasos de audio aptos para voz, T3 tool calling `open_application("Spotify")`, T4 integración de resultado `role: "tool"` + recuerdo del paso 2, T5 pivote de tema (*"Espérate, olvídate de eso por un chin..."*) + explicación técnica, T6 restricción estricta de 1 oración limpia para voz alta.
- **Coste real facturado total (balance `$18.44885 → $18.44569`):** **`$0.00316`** para los 3 modelos × 6 turnos (18 turnos streaming).

| Modelo | TTFT medio (ms) | TTFT p50 (ms) | Turno medio (ms) | Tok/s medio | Chars `reasoning` | Bugs vacíos | Tool T3 | Recall T4 | 1 oración T6 | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | ---: |
| **`gemma4:31b`** ⭐ | **299.8** | **313.4** | **504.7** | 69.6 | **0** | **0** | ✅ (373.4 ms) | ✅ | ✅ | **$0.00051** |
| `mimo-v2.6-pro` | 605.2 | 611.3 | 1108.1 | 75.8 | 370 | 0 | ✅ (862.2 ms) | ✅ | ✅ | $0.00276 |
| `deepseek-v4.1-flash:1214` | 807.4 | 768.3 | 1139.0 | 115.7 | 1783 | 0 | ✅ (566.6 ms) | ✅ | ✅ | $0.00066 |

**Decisión respaldada por evidencia:** `gemma4:31b` es **2.0× más rápido** que `mimo-v2.6-pro`, **2.7× más rápido** que `deepseek-v4.1-flash:1214`, tiene **0 caracteres de `reasoning` bloat**, **5.4× menor coste** que `mimo-v2.6-pro` y 100% de acierto en los 6 turnos.

### 3. Español dominicano en ASR y matriz de alternativas a Faster Whisper (`backend/speech/dominican_asr_lexicon.py`, `backend/speech/offline_asr.py`, `scripts/bench_dominican_asr.py`)

- **Lexicón idempotente y seguro:** `DOMINICAN_VOICE_CONTEXT` + `normalize_dominican_transcript()` (corrige `abre MEST`, `espotifai`, `baja/sube/espera on tin`, `anti gravity`, `chorome`, `en obsidiana`, `git hub`, `free cad`, `ke lo ke`, `ta bien`, `habré Spotify`, sin romper `"habré terminado"` ni `"piedra de obsidiana"`).
- **Benchmark local 12 frases D01–D12 (`build/dive-support/dominican-asr-eval.json`, `LOCAL_REAL_EFFECT`, audio proxy `piper:es_MX-ald-medium`, 0 descargas, $0):**

| Configuración (`faster-whisper-base` int8 CPU) | WER medio | CER medio | Keywords | p50 (ms) |
| --- | ---: | ---: | :---: | ---: |
| `A_raw_baseline` (sin prompt ni lexicón) | 0.5812 | 0.2413 | 6/17 (35.3%) | 1156.7 |
| `B_previous_axx` (prompt y reglas anteriores) | 0.4913 | 0.2156 | 13/17 (76.5%) | 1203.6 |
| **`C_dominican_lexicon_b1`** (`beam_size=1`) | **0.3315** (−16.0 pp vs B) | **0.1631** | **14/17 (82.3%)** | 1270.7 |
| **`D_dominican_lexicon_b2`** (`beam_size=2`) | **0.2940** (−19.7 pp vs B) | **0.1410** | **14/17 (82.3%)** | 1280.4 |

- **Alternativas evaluadas (cero descargas automáticas):**
  - **Mejor mejora local recomendada:** `canary-180m-flash` (208 MB Q8_0 ya catalogado en `dictation-models.json`, botón opcional en *Ajustes → Voz*).
  - **Opción Whisper drop-in:** `faster-whisper-small` (465 MB).
  - **Pesadas / solo dictado:** `parakeet-tdt-0.6b-v3` (705 MB), `whisper-medium` (793 MB).
  - **No recomendada para `es-DO`:** `sensevoice` (enfocado CJK/EN).
  - **Cloud pago opcional (no activado):** `deepgram-nova-3` (~180 ms, requiere clave y autorización explícita).
- *Nota honesta:* `faster-whisper-base` aún falla puntualmente en pronunciaciones españolas de marcas inglesas (`Blender`→`bren de`, `GitHub`→`heat, un...`); validación con micrófono y hablante dominicano real pendiente en aceptación física.

### 4. One-Touch DIVE, persistencia y expansión ULTRA CONVERGENCE (7 dominios)

- **`backend/live/dive_setup.py` + `http_api.py` + `1.AXX/scripts/live/dive-setup-ui.{js,css}`:**
  - `evaluate_dive_stack()` + `auto_configure_test_and_save(..., prewarm_cache=False)` + rutas `GET /axx-api/live/dive-setup/evaluate` y `POST /axx-api/live/dive-setup/auto-configure` + botón **«Auto-configurar, probar y guardar»** (incluye métricas multi-turno de `gemma4:31b`, auto-reap Piper 180 s y `evaluate_asr_alternatives()`).
  - **Persistencia verificada tras reinicio simulado** (`test_auto_configure_and_act_voices_persist_across_restart`): SQLite real conserva `hybrid_duplex`, VAD/AEC/denoise, `intelligence_profile.preference='auto'` y las 12 voces de Acts (`piper`, `es-DO`).
- **`backend/convergence/ecosystem_bundle.py` + `http_routes.py` + `local_discovery.py` + `1.AXX/scripts/universal-connections.{js,css}`:**
  - Fachada unificada de 7 dominios (`connections`, `obsidian`, `libraries`, `creativity`, `spatial`, `acts`, `spaces`) + `ensure_default_act_voices()` idempotente para los 12 Acts (sin VMs simuladas: `simulated_vms_created: 0`).
  - Plantillas MCP ampliadas a **8** (`google_workspace_mcp`, `github_mcp`, `obsidian_mcp`, **`figma_mcp`**, **`notion_mcp`**, **`blender_mcp`**, `custom_http_mcp`, `custom_stdio_mcp`; herramientas inician desactivadas).
  - Matriz `build_connections_matrix()` ampliada con `local_ai_runtimes` (`ollama_local`, `lm_studio`), `libraries_runtime` (`numpy`, `PIL`, `trimesh`, `scipy`, `onnxruntime`, `faster_whisper`, `av`) y `dominican_asr_lexicon`.
  - Validado: **`UNIVERSAL_CONNECTIONS_UI_PASS`** (`node 1.AXX/scripts/test-universal-connections.cjs`) y `scripts/validate_dive_convergence_0400.py` (`build/dive-support/convergence-0400-validation.json`, cero gasto cloud).

### 5. Suite integral automatizada y protocolo físico final 0.40.0

- **Runner automatizado:** `scripts/run_final_0400_acceptance.py` → `build/dive-support/final-0400-acceptance.json` → **`automated_all_pass=True`**:
  - `UNIT_SOURCE`: pytest **56/56 PASS** (7 archivos), `node_ui=True`, `git diff --check=True`
  - `LOCAL_REAL_EFFECT`: `piper=True`, `asr=True`, `conv=True`, `agy=True`
  - `REAL_PROVIDER`: `bench16=True`, `multiturn=True`
  - `BROWSER_FIXTURE`: `True` (`build/dive-support/screenshots/dive-setup-auto.png`)
  - `SECURITY_INVARIANTS`: `True` (`protected_files_touched=[]`, `windows_defender_realtime=True`, `auto_grant=False`, `auto_purchase_credits=False`, `ax_connect_reserve_pct=30`)
  - `PHYSICAL_HUMAN`: **14 escenarios (`P01`–`P14`) registrados honestamente como `PENDING_PHYSICAL_ACCEPTANCE`**.
- **Protocolo físico para el propietario:** `docs/hyperdrive/FINAL-0400-ACCEPTANCE-PROTOCOL.md`.

### 6. Integración sugerida para Claude (`8003b636` → sin conflictos en voz/convergencia)

- **Archivos sin conflicto directo con Claude (`ee875601..8003b636`):**
  - `backend/speech/piper_tts.py`, `resources/piper_worker.py`, `backend/tests/test_piper_tts.py`
  - `backend/speech/dominican_asr_lexicon.py`, `backend/speech/offline_asr.py`, `backend/speech/universal_voice.py`, `backend/tests/test_dominican_asr_lexicon.py`
  - `backend/convergence/ecosystem_bundle.py`, `backend/convergence/__init__.py`, `backend/convergence/http_routes.py`, `backend/convergence/local_discovery.py`
  - `1.AXX/scripts/universal-connections.{js,css}`
  - `backend/tests/test_ultra_convergence_ecosystem.py`, `scripts/bench_piper_cold_start.py`, `scripts/bench_gemma4_multiturn.py`, `scripts/bench_dominican_asr.py`, `scripts/validate_dive_convergence_0400.py`, `scripts/run_final_0400_acceptance.py`, `docs/hyperdrive/FINAL-0400-ACCEPTANCE-PROTOCOL.md`
- **Archivos a reconciliar con cuidado al mergear (editados por ambos desde `ee875601`):** `backend/live/dive_setup.py`, `backend/live/http_api.py`, `1.AXX/scripts/live/dive-setup-ui.{js,css}`, `scripts/verify_dive_support_e2e.py`.
- **Pendientes del propietario:** reautenticar `axxx3` (HTTP 401), aceptar `AXX LIVE — PERSONAL` (P6/I2), Google OAuth PKCE opcional, descarga opcional de `canary-180m-flash` (208 MB), y ejecutar `docs/hyperdrive/FINAL-0400-ACCEPTANCE-PROTOCOL.md`.

## Revisión de integración en `claude/axx-vertex` (2026-12-29)

Las dos fases están incorporadas; no queda ningún commit de `antigravity/axx-dive-support` (`44ab2033`) fuera. Qué cambió al integrarlas:

| Aporte | Resultado |
| --- | --- |
| Configuración de DIVE en un botón y selección por medición | Integrado. Se corrigió para que se aplique al motor LIVE activo y conserve la voz elegida. |
| Léxico dominicano del ASR | Integrado y ampliado con errores reales del propietario. «chin de semana» ya no se altera. |
| Descanso de Piper a los 180 s | Sustituido por 20 min: con 180 s la voz volvía a arrancar en frío en mitad de una conversación. |
| `takeover_guard.py`, su prueba y `verify_dive_0400_acceptance.py` | Retirados. El gancho de `backend/mobile/windows_input.py` ya distingue ratón y teclado físicos de los inyectados y se comprueba antes de cada entrada; dos guardias podrían contradecirse. |
| `ecosystem_bundle` | Integrado. Se corrigió el import circular que impedía arrancar el ejecutable (`628c3f14`). |
| Defecto 4 (`ground()` sobre la ventana equivocada) | Corregido en `8003b636`. |
| Defecto 6 (reintentar una credencial 401) | La conexión rechazada se salta y se avisa; el resto sigue. |
| E2E de interfaz | Válido como `BROWSER_FIXTURE`: los datos son simulados. No es aceptación instalada. |
