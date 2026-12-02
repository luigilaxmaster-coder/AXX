# AXX OMNIS — Incremento 09: Native Performance Acceptance, Cognitive Integration & Final Consolidation

> **Rama integrada:** `codex/axx-omnis`
> **Commit de integración (`antigravity/omnis-inc08` → `codex/axx-omnis`):** `e12186a` (merge limpio `--no-ff` de `e0650e9` sobre `cabede1`)
> **Commit de mejoras Incremento 09:** `2245da1`
> **Candidato Windows compilado:** **`0.23.16`** (`24fc9f4`, Android intacto en `0.2.31-companion` / `versionCode 52`)
> **Evidencia histórica preservada sin modificación:** `PASS_8H_HOST_MONITOR` (`build/omnis/increment-07/codex-soak-8h-native.jsonl`)

---

## 1. Integración segura de ramas y control de cambios

- **Pre-integración:** `codex/axx-omnis` (`cabede1`) y `antigravity/omnis-inc08` (`e0650e9`) compartían `merge-base = cabede1` sin conflictos simultáneos.
- **Integración:** Merge `--no-ff` (`e12186a`) preservando el historial de ambos agentes.
- **Mejoras Incremento 09 (`2245da1`):**
  - `1.AXX/scripts/adaptive-performance-engine.js` (**Adaptive Performance Engine 2.0**): histéresis de bajada (`downgradeHysteresisMs = 1500 ms`), visibilidad nativa efectiva (`setNativeWindowVisible`, `setGuidanceOverlayActive` para proteger Magic Pen / guías visuales), complejidad de escena y latencia de interacción.
  - `backend/agents/performance_anomaly_strategy.py` (**Evolution Candidate Strategy**): estrategia aprendida del incidente `inc-a1a944fdd545` que detecta picos GPU (`≥892 MB`), retención USS (`≥400 MB`), saturación CPU (`≥80%`), CPU en reposo excesiva (`≥18%`), saltos de handles (`+400`), violaciones de presupuesto gráfico y logging excesivo (`≥5,000 líneas/h`), manteniendo `promotion_stage = "pilot_candidate"` (sin promoción general prematura).
  - `scripts/run-omnis-acceptance-v3.py` (**Acceptance Functional 3.0**): 18 subsistemas clasificados explícitamente por alcance (`FUNCTIONAL_OP`, `NATIVE_EXEC`, `INDEPENDENT_POSTCONDITION`, `STRUCTURAL`), incluyendo transferencia real de tarea en Project Infinity (`codex → antigravity`) con reconciliación de propiedad.
  - `scripts/repro-magic-pen-3d-9-artifacts.py`: reproducción WebGL real en Chromium con Three.js r162 sobre 9 artefactos 3D geométricos (ciclo de 11 pasos).
  - `scripts/run-omnis-stage-de.py` + `scripts/run-omnis-stage-de-chain.ps1`: harness local independiente para Etapa D (30 min = `1,800 s`) encadenado automáticamente a Etapa E (2 h = `7,200 s`) con muestreo cada 10 s (RSS, USS, PrivateBytes, CPU %, handles, threads por proceso exclusivo AXX) y probes Acceptance 3.0 periódicos.

---

## 2. Reproducción WebGL real de 9 artefactos Magic Pen 3D

Fuente: `build/omnis/increment-09/magic-pen-3d-9-artifact-repro.json`

- **Veredicto:** **`PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO`**
- **Recorrido ejecutado (×9 artefactos: `piston`, `connecting_rod`, `crankshaft`, `engine_cylinder`, `gear`, `coil`, `heatsink`, `flange`, `dna_helix`):**
  1. Montar escena Three.js r162 (`mountScene`)
  2. Actualizar geometría y cambiar materiales (`metal_polished`, `glass`, `emissive`)
  3. Explosión, foco y plano de sección (`setExploded`, `focus`, `setSection`)
  4. Anotaciones guiadas y movimiento ilustrativo (`setGuide`, `animateObject`)
  5. Exportar snapshot (`snapshot({maxWidth: 640})`)
  6. Disponer escena (`dispose()`) y evicción de caché (`Axx.graphics.evictStaleCache(0)`)
- **Resultados medidos:**
  - `all_webgl_qa_ok`: **`true`** (`0` errores de consola, `0` pérdidas de contexto WebGL)
  - `final_live_scenes`: **`0`** | `final_live_owners`: **`0`** | `final_live_resources`: **`0`**
  - **Chromium JS Heap:** inicio `10.32 MB` → pico intermedio `18.55 MB` → **final `7.77 MB` (`-2.55 MB`)**
  - **Capturas verificadas:** `build/omnis/increment-09/magic-pen-3d-artifact-1.png` y `magic-pen-3d-artifact-9.png` (sin pantallas negras ni pérdida de materiales).

---

## 3. Candidato Windows `0.23.16` compilado (Etapa F — sin instalar ni publicar)

| Artefacto | Tamaño (bytes) | SHA-256 |
| --- | ---: | --- |
| `Axx_0.23.16_x64-setup.exe` | `574,436,650` | `496F4F3B53A2755F46E0B9F3EFEB6352466CDA0FDF31BD52859A1C6C3C026FCA` |
| `Axx.exe` | `17,208,832` | `830070981EA8F8D0612F66BED41919CF39ED533A2300F36D7291D45A59E52FF3` |
| `axx-backend.exe` | `45,540,014` | `8CC896A70BCEE9227E154307DC5A7407EB2309029F301942BD6B1FA80D1D6A5D` |
| `axx-dictation-asr.exe` | `3,707,392` | `9CEA2B461E676D44D39CF7CF54F5F5A47D863D5F6EDB0E6A86F047DD4DD1BF30` |

- **Instalación estable `0.23.15`:** preservada intacta en `%LOCALAPPDATA%\Programs\Axx` (no sobrescrita).
- **Backup & Rollback existentes verificados:** `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-full-20261201\` (11 bases SQLite íntegras) + `%LOCALAPPDATA%\Programs\Axx.pre-0.23.15-20261201\`.
- **Android:** sin cambios innecesarios (`0.2.31-companion` / `versionCode 52` intacto).

---

## 4. Ejecución nativa en curso: Etapa D (30 min) → Etapa E (2 h)

- **Proceso local independiente:** `PID 11968` (`scripts/run-omnis-stage-de-chain.ps1`) ejecutando sobre el candidato portable `0.23.16` (`build/omnis/increment-09/portable-0.23.16/Axx.exe`).
- **Inicio Etapa D (`1,800 s`):** `2026-12-02 10:39:21-04:00` → fin estimado `~11:09:30`.
- **Encadenamiento automático Etapa E (`7,200 s`):** se iniciará automáticamente solo si Etapa D cierra con `PASS_STAGE_D` → fin estimado `~13:10`.
- **Primera muestra nativa en vivo (`0.23.16`):**
  - `host_rss_mb`: `56.77 MB` (`399` handles)
  - `backend_rss_mb`: `63.94 MB` (`44.96 MB` USS, `240` handles)
  - `webview_total_uss_mb`: **`315.57 MB`** (`renderer_uss_mb`: **`106.80 MB`**, `gpu_uss_mb`: **`120.62 MB`**)
- **Recibos esperados al finalizar:**
  - `build/omnis/increment-09/stage-d-1800s-receipt.json`
  - `build/omnis/increment-09/stage-e-7200s-receipt.json`

---

## 5. Matriz de Gates G0–G12 (Estado honesto al cierre de la preparación Inc 09)

| Gate | Estado actual | Evidencia |
| --- | --- | --- |
| **G0** Contratos, seguridad y DPAPI Vault | `PASS_INSTALLED` | `axx1` y `axx 11` `STORED_PROTECTED` |
| **G1** Proveedores live (Ollama Cloud + Claude) | `PASS_PROVIDER_LIVE` | Sin consumo adicional en Inc 09 (`paid_inference_calls=0`) |
| **G2** Streaming SSE + 4-Tier Router | `PASS_INTEGRATION` | Acceptance 3.0 `18/18` |
| **G3** Sentinel + Live Context + REFLEX | `PASS_INTEGRATION` | Acceptance 3.0 `18/18` (`FUNCTIONAL_OP+INDEPENDENT_POSTCONDITION`) |
| **G4** Magic Pen 3D + CAD + Motion | `PASS_NATIVE` | `PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO` (`js_heap: 10.32 -> 7.77 MB`, `liveScenes=0`) |
| **G5** CUA + Guardian + Overseer | `PASS_INTEGRATION` | Acceptance 3.0 `18/18` |
| **G6** Autopilot + Continuity + Recovery | `PASS_INTEGRATION` | Recuperación SQLite verificada |
| **G7** Forgotten Work + Mutable Handoffs | `PASS_INTEGRATION` | Verificados en Acceptance 3.0 |
| **G8** Evolution + Self-Development | `PASS_INTEGRATION` | `test_performance_anomaly_strategy.py` (`3/3`) + `pilot_candidate` sin promoción prematura |
| **G9** Anticipation M15 | `PASS_INTEGRATION` | Acceptance 3.0 `18/18` |
| **G10** Mobile Companion + Android 0.2.31 | `PASS_INSTALLED` | `validate_companion.py` (`contract 15/15`, `renderer_build`, `backend_tests` + `browser_tests`) |
| **G11** Soak prolongado (Etapas D/E/8h) | `PASS_8H_HOST_MONITOR` (0.23.15) · Etapa D **EN CURSO** (`PID 11968`) · Etapa E **ENCADENADA** · 8h Funcional **`NOT_RUN`** | No se declara PASS de D/E ni de 8h funcional hasta completar duración real |
| **G12** Project Infinity (Codex ↔ Antigravity) | `PASS_NATIVE` | Transferencia real reconciliada `codex -> antigravity` verificada + supervisor residente `PID 14408` |
