# AXX OMNIS — Incremento 09: Native Performance Acceptance, Cognitive Integration & Final Consolidation

> **Rama integrada:** `codex/axx-omnis` (`8ca976e` + cierre documental)
> **Integración previa:** `antigravity/omnis-inc08` (`e0650e9`) → `codex/axx-omnis` (`e12186a`)
> **Candidato Windows compilado:** **`0.23.16`** (sin sobrescribir `0.23.15` ni publicar; Android intacto en `0.2.31-companion` / `versionCode 52`)
> **Evidencia histórica preservada sin modificación:** `PASS_8H_HOST_MONITOR` (`build/omnis/increment-07/codex-soak-8h-native.jsonl`)

---

## 1. Artefactos compilados `0.23.16` (Etapa F — Commit `8ca976e`)

| Artefacto | Tamaño (bytes) | SHA-256 |
| --- | ---: | --- |
| `Axx_0.23.16_x64-setup.exe` | `574,437,xxx` (`547.83 MiB`) | `F4869EB9A3B62E7AAB9B1A5130D191FEA73B167BF75AE1FBA5F9B94F64756043` |
| `Axx.exe` | `17,208,832` | `33DF8E95F88EC8358DD4C5652B2CDFD53C676BA88E69F4135E21D608EC9B92A4` |
| `axx-backend.exe` | `45,540,014` | `8CC896A70BCEE9227E154307DC5A7407EB2309029F301942BD6B1FA80D1D6A5D` |
| `axx-dictation-asr.exe` | `3,707,392` | `9CEA2B461E676D44D39CF7CF54F5F5A47D863D5F6EDB0E6A86F047DD4DD1BF30` |

- **Instalación estable `0.23.15`:** intacta en `%LOCALAPPDATA%\Programs\Axx`.
- **Backup y Rollback verificados:** `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-full-20261201\` (11 bases SQLite íntegras) y `%LOCALAPPDATA%\Programs\Axx.pre-0.23.15-20261201\`.
- **`validate_companion.py` (`build/companion-validation.json`):** **100% PASS** (`contract 15/15` con `mobile/design-baseline.json` intacto, `renderer_build OK`, `backend_tests 147/147`, `browser_tests 84/84`, `desktop file selector 8/8`).

---

## 2. Comparativa medida Antes (`0.23.15`) vs Después (`0.23.16` · `8ca976e`)

| Métrica | Antes (`0.23.15` · 8h) | Etapa D (`0.23.16` · 30 min) | Etapa E (`0.23.16` · 90 min reales*) | Objetivo | Estado |
| --- | ---: | ---: | ---: | ---: | --- |
| **Pico GPU RSS** | `1,486.45 MB` | **`192.59 MB`** (`-87.0%`) | **`163.68 MB`** (`-89.0%`) | `≤ 892 MB` | **SUPERADO** |
| **WebView2 Private WS (`USS`) mediana** | `595.80 MB` | **`385.95 MB`** (`-35.2%`) | **`226.90 MB`** (`-61.9%`) | `< 400 MB` | **SUPERADO** |
| **Renderer Private WS (`USS`) mediana** | `449.60 MB` | **`276.56 MB`** (`-38.5%`) | **`153.84 MB`** (`-65.8%`) | Eliminar retención | **CONFIRMADO** |
| **Renderer CPU mediana / pico** | `24.2%` idle / `98.5%` post-inc. | `99.38%` / `108.38%` | **`39.16%` / `72.65%`** | Reducir / sin saturación | **PARCIAL (sin saturación ≥80% en E; aún optimizable en reposo)** |
| **Host `Axx.exe` RSS mediana** | `44.10 MB` | **`28.44 MB`** | **`20.52 MB`** | Estable | **CONFIRMADO** |
| **Logging `/v1/lyrics` (`backend-stderr.log`)** | `273,011` líneas (`12.95 MB`) | **`0` líneas `INFO`** | **`0` líneas `INFO`** | Acotado | **RESUELTO** |
| **Magic Pen 3D (9 artefactos WebGL r162)** | Retención + pico 1.48 GB | **`PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO`** (`js_heap: 10.32→7.77 MB`, `liveScenes=0`) | — | Calidad visual intacta | **CONFIRMADO** |

> \* **Nota honesta sobre Etapa E:** Etapa E completó **90 minutos reales (`5,393.7 s` / `7,200 s`)**, `528` muestras cada `10 s`, **`0` errores** y **`9 / 9` probes Acceptance Functional 3.0 PASS (`18/18` subsistemas)** antes de recibir una terminación externa de consola (`LastTaskResult = 3221225786` / `0xC000013A`, `STATUS_CONTROL_C_EXIT`). Al no haber completado los `7,200 s` completos, **NO se declara `PASS_STAGE_E`**; queda clasificada honestamente como **`PARTIAL_INTERRUPTED_AT_90M`**.

---

## 3. Veredictos por etapa (Etapas A–F)

- **Etapa A (Forense 481 muestras + USS/PrivateBytes):** `PASS` (`build/omnis/increment-08/soak-8h-statistical-audit.json`)
- **Etapa B (Reproducción WebGL 9 artefactos Magic Pen 3D):** **`PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO`** (`build/omnis/increment-09/magic-pen-3d-9-artifact-repro.json`, capturas `artifact-1.png` y `artifact-9.png`)
- **Etapa C (Ciclo de vida 100 y 1,000 ciclos):** **`PASS_LIFECYCLE_STRESS`** (`liveResources=0`, `liveOwners=0`, `managedIntervals=0`)
- **Etapa D (30 min nativos reales, `1,800.59 s`):** **`PASS_STAGE_D`** (`175` muestras, `6/6` probes `18/18`, `0` errores → `build/omnis/increment-09/stage-d-1800s-receipt.json`)
- **Etapa E (2 h funcionales, `7,200 s`):** **`PARTIAL_INTERRUPTED_AT_90M`** (`5,393.7 s`, `528` muestras, `9/9` probes `18/18`, `0` errores; interrupción externa `0xC000013A`)
- **Etapa F (Candidato `0.23.16`, `validate_companion.py`, hashes, backup/rollback):** **`PASS_BUILD_AND_COMPANION`** (listo para repetir Etapa E completa de 2 h antes de autorizar el ensayo de 8 h)

---

## 4. Matriz de Gates G0–G12 Actualizada

| Gate | Estado actual | Evidencia |
| --- | --- | --- |
| **G0** Contratos, seguridad y DPAPI Vault | `PASS_INSTALLED` | `axx1` y `axx 11` `STORED_PROTECTED` verificados en todos los ciclos de D y E |
| **G1** Proveedores live (Ollama Cloud + Claude) | `PASS_PROVIDER_LIVE` | Sin gasto adicional (`paid_inference_calls=0` en Inc 08–09) |
| **G2** Streaming SSE + 4-Tier Router | `PASS_INTEGRATION` | Verificado en Acceptance 3.0 (`15` ciclos acumulados en D+E) |
| **G3** Sentinel + Live Context + REFLEX | `PASS_INTEGRATION` | `FUNCTIONAL_OP+INDEPENDENT_POSTCONDITION` en D+E |
| **G4** Magic Pen 3D + CAD + Motion | `PASS_NATIVE` | `PASS_NATIVE_WEBGL_9_ARTIFACT_REPRO` + GPU `-89%` + Renderer USS `-66%` |
| **G5** CUA + Guardian + Overseer | `PASS_INTEGRATION` | `15/15` ciclos D+E PASS |
| **G6** Autopilot + Continuity + Recovery | `PASS_INTEGRATION` | Recuperación SQLite verificada en `15/15` ciclos D+E |
| **G7** Forgotten Work + Mutable Handoffs | `PASS_INTEGRATION` | `15/15` ciclos D+E PASS |
| **G8** Evolution + Self-Development | `PASS_INTEGRATION` | Estrategia `candidate_perf_anomaly_detector_v1` (`pilot_candidate`) probada en vivo en Etapa D |
| **G9** Anticipation M15 | `PASS_INTEGRATION` | `15/15` ciclos D+E PASS |
| **G10** Mobile Companion + Android 0.2.31 | `PASS_INSTALLED` | `validate_companion.py` 100% PASS (`build/companion-validation.json`) |
| **G11** Soak prolongado (D / E / 8h) | `PASS_8H_HOST_MONITOR` (0.23.15) · **`PASS_STAGE_D`** (0.23.16) · **`PARTIAL`** Etapa E (90/120 min) · 8h Funcional **`NOT_RUN`** | Pendiente completar Etapa E 120 min sin interrupción antes de iniciar 8h funcional |
| **G12** Project Infinity (Codex ↔ Antigravity) | `PASS_NATIVE` | Supervisor residente (`PID 14408`), incidente `inc-a1a944fdd545`, DAG y transferencia `codex → antigravity` verificada |

---

## 5. Pendientes claros antes de autorizar las 8 horas funcionales

1. Completar una ejecución limpia de **Etapa E (120 min completos = `7,200 s`)** sin interrupción de sesión/consola (`0xC000013A`).
2. Perfilar el CPU residual del renderer (`~39%` en Etapa E) para bajarlo por debajo del `15%` en reposo puro.
3. Con Etapa E aprobada, solicitar confirmación para sustituir `0.23.15` por `0.23.16` y lanzar la aceptación funcional de 8 horas (`PASS_8H_FUNCTIONAL`).
