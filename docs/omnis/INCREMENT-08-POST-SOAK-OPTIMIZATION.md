# AXX OMNIS — Incremento 08: Post-Soak Intelligence & Performance Optimization

> **Worktree aislado:** `C:/Users/luigi/.codex/worktrees/axx-omnis-inc08/axx2` (`antigravity/omnis-inc08`)
> **Base:** `codex/axx-omnis` (`cabede1`)
> **Evidencia histórica preservada sin modificación:** `PASS_8H_HOST_MONITOR` (`build/omnis/increment-07/codex-soak-8h-native.jsonl`)

---

## 1. Conservación de evidencias y procedencia binaria

- Todos los artefactos del ensayo de 8 horas (`codex-soak-8h-native.jsonl`, `soak-final-receipt.json`, `SOAK-REPORT.md`, `PROJECT-STATE.json`, `functional-probes.jsonl`) se conservan íntegros sin alterar su veredicto histórico **`PASS_8H_HOST_MONITOR`**.
- **Procedencia exacta del binario instalado (`Axx.exe`):**
  - Tamaño idéntico (`17,202,176` bytes) entre `src-tauri/target/release/Axx.exe` y `%LOCALAPPDATA%\Programs\Axx\Axx.exe`.
  - Diferencia exacta de **3 bytes** en offsets `[14191496..14191498]`: `YPE_VAR_UNK` → `YPE_VAR_NSS` (parche oficial del empaquetador Tauri NSIS).

---

## 2. Auditoría estadística de las 481 muestras y WebView2 Memory Forensics

Fuente: `build/omnis/increment-08/soak-8h-statistical-audit.json` (generado en solo lectura desde las 481 muestras).

### 2.1 Estadísticas globales (8.0002 h, 481 muestras, 0 errores)
- **Cadencia de muestreo:** min `58.83 s`, P50 `60.0 s`, max `60.23 s`.
- **SQLite:** `state.db` (`+73.7 KB`), `omnis_cognitive.db` (`4 KB`), ambos `PRAGMA quick_check = ok`.
- **Pendiente pre-interacción (H0–H4.2):**
  - Renderer (`PID 28224`): **`-1.17 MB/h`** (sin fuga pasiva).
  - GPU (`PID 30504`): **`-3.09 MB/h`** (sin fuga pasiva).
  - CPU Renderer en reposo H0–H4: **`22.0% – 26.9%`** de 1 núcleo (renderizado continuo a 30 FPS).
- **Ventana anómala (`00:48:51` – `01:24:11`, `+4.25h .. +4.85h`):**
  - Correlacionada directamente con **9 artefactos de Magic Pen 3D** escritos entre `00:57:18` y `01:24:11` (`artifacts/magic-pen/`).
  - **9 cambios abruptos (≥150 MB)** concentrados en esa ventana.
  - **Pico GPU (`PID 30504`, `--type=gpu-process`):** **`1,486.45 MB` RSS** a las **`01:08:51` (`+4.58h`)**, descendiendo después a `~147 MB` RSS (`97.4 MB` USS).
  - **Pico Renderer (`PID 28224`, `--type=renderer`):** **`872.22 MB` RSS** a las **`01:22:51` (`+4.82h`)**, reteniendo **`~710 MB` RSS (`449.6 MB` USS)** durante las 3.2 horas posteriores.
  - **Bloqueo de CPU post-sesión:** El Renderer pasó de `22%` a **`98.5%` de 1 núcleo** en H5–H8 (y medido en vivo en `93.8%` CPU horas después).
  - **Correlación handles WebView2 vs RSS:** `r = 0.9733` (`3,341 → 4,079 → 3,935` handles).

### 2.2 Forense en vivo exclusivo de AXX (`WebView2 Runtime 158.0.4370.45`)
| Proceso AXX WebView2 | PID | RSS | USS (Private WS) | Private Bytes | Threads | Handles |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `browser` | 23064 | `117.8 MB` | `36.8 MB` | `61.2 MB` | 54 | 1382 |
| `renderer` | 28224 | `535.3 MB` | `449.6 MB` | `778.7 MB` | 30 | 428 |
| `gpu-process` | 30504 | `141.6 MB` | `97.4 MB` | `263.1 MB` | 21 | 1111 |
| `utility` (×3) + `crashpad` | — | `76.6 MB` | `12.0 MB` | `36.3 MB` | 54 | 1012 |
| **Total AXX WebView2** | — | **`871.3 MB`** | **`595.8 MB`** | **`1,139.3 MB`** | 159 | 3933 |

> **Nota forense:** La suma de RSS sobreestima la memoria física privada en **`~275.5 MB`** por páginas compartidas entre subprocesos Chromium; la métrica física privada real de AXX WebView2 es **USS = `595.8 MB`**.

### 2.3 Auditoría del Backend y Host
- `Axx.exe` (`PID 1848`): RSS `55.7 MB`, USS `15.5 MB`, handles `431 → 493` (estabilización normal tras abrir Magic Pen/gateway).
- `axx-backend.exe` (`PID 15776`): RSS `119.1 MB`, USS `102.9 MB`, handles `583 → 612`.
- **Hallazgo real en backend:** `backend-stderr.log` creció a **`12.95 MB` (`273,011` líneas)** porque `backend/mobile/gateway.py` registraba cada poll keep-alive de `GET /v1/lyrics` y `/v1/status` en nivel `INFO`.

---

## 3. Causas raíz identificadas y reparaciones implementadas

1. **AXX Graphics Resource Manager (`1.AXX/scripts/graphics-resource-manager.js`, `Axx.graphics`):**
   - Ciclo de vida explícito `INITIALIZE → ACTIVE → SUSPENDED → DISPOSED`, contabilidad de referencias para recursos compartidos, caché LRU acotada con evicción segura, hooks de recuperación de contexto WebGL y presupuestos verificables.
2. **AXX Adaptive Performance Engine (`1.AXX/scripts/adaptive-performance-engine.js`, `Axx.performance`):**
   - Perfiles `ACTIVE` (60 FPS), `AMBIENT` (30 FPS), `IDLE` (12 FPS tras 45s sin interacción), `BACKGROUND` (0 FPS cuando la ventana está oculta, manteniendo activos Sentinel/Autopilot/Gateway) y `RECOVERY` (evicción segura de caché obsoleta bajo presión de memoria).
   - Preserva íntegramente Optical Glass, tentáculos, materiales y calidad 3D.
3. **Reparación de `1.AXX/scripts/spatial-scene.js` (Three.js r162):**
   - `motionTick` ahora detiene el RAF cuando `document.hidden` o el canvas está desconectado y lo reanuda vía `visibilitychange` (eliminando el bucle infinito de 60 FPS en segundo plano).
   - `dispose()` ahora libera `renderer.renderLists`, limpia `world.environment`, `labels`, `annotations`, `guideLayer.innerHTML`, pone `canvas.width = canvas.height = 0` para liberar el backing store GPU en Chromium/WebView2 y marca el propietario como `DISPOSED` en `Axx.graphics`.
   - `snapshot()` libera el `<canvas>` temporal 2D (`out.width = out.height = 0`) tras `toDataURL`, evitando retener 50 canvases offscreen durante exportaciones MP4.
   - Expone `getResourceStats()` con `renderer.info.memory.geometries`, `textures`, `programs`, `calls`, `triangles`.
4. **Reparación de `1.AXX/scripts/magic-pen.js`:**
   - `suspend()` ahora libera `this.doc = null`, `this.image = null`, limpia el canvas y dispara `A.graphics?.evictStaleCache?.(0)` al cerrar Magic Pen.
5. **Adaptación de `1.AXX/Axx.html` (solo JS; `#inline-styles` protegido intacto):**
   - Carga `graphics-resource-manager.js` y `adaptive-performance-engine.js` y conecta los bucles WebGL y Canvas2D a `Axx.performance.getTargetFps(...)` → **-60% fotogramas en `IDLE` (30→12 FPS)**, **-80% respecto al estado bloqueado a 60 FPS** y **-100% en `BACKGROUND`**.
6. **Optimización de polling y logs:**
   - `1.AXX/scripts/mobile-gateway.js`: omite polls redundantes cuando `document.hidden` y registra limpieza en `beforeunload`.
   - `backend/mobile/gateway.py`: degrada polls keep-alive de alta frecuencia (`/v1/lyrics`, `/v1/status`, `/v1/widgets`, `/v1/control/events`, `/v1/voice/poll`) de `LOG.info` a `LOG.debug`.

---

## 4. Verificación progresiva (Etapas A–C) y Evolution

| Verificación | Resultado | Evidencia |
| --- | --- | --- |
| **Etapa A:** Auditoría estadística 481 muestras + forense USS/PrivateBytes | `PASS` | `build/omnis/increment-08/soak-8h-statistical-audit.json` |
| **Etapa B:** Comparación antes/después (cadencia, retención, caché) | `PASS` | `-60%` frames IDLE, `-80%` vs 60fps stuck, `0` recursos retenidos |
| **Etapa C (100 ciclos):** 13 superficies × 100 ciclos (`1,300` ciclos, `2,700` disposals) | `PASS_LIFECYCLE_STRESS` | `liveResources=0`, `liveOwners=0`, `managedIntervals=0` |
| **Etapa C (1,000 ciclos):** 13 superficies × 1,000 ciclos (`13,000` ciclos, `27,000` disposals) | `PASS_LIFECYCLE_STRESS` | `liveResources=0`, `liveOwners=0`, `managedIntervals=0` |
| **Acceptance Functional 2.0:** 18/18 subsistemas OMNIS (0 llamadas pagadas) | `PASS_INTEGRATION` | `build/omnis/increment-08/acceptance-v2.jsonl` (`18/18`, `105.73 ms`) |
| **Evolution (Sección 15):** Incidente WebView2 registrado; promoción prematura bloqueada | `PASS_INTEGRATION` | `inc-a1a944fdd545` + `premature_promotion_blocked: true` |
| **Regresión backend OMNIS + Project Infinity:** | `PASS_SOURCE` | `11 passed in 3.32s` |
| **Regresión visual / Companion (`validate_companion.py` + `design-baseline.json`):** | Ver recibo | `build/omnis/increment-08/companion-validation-inc08.json` |

---

## 5. Matriz de Gates G0–G12 Actualizada

| Gate | Estado anterior | Estado actual (Incremento 08) | Notas honestas |
| --- | --- | --- | --- |
| **G0** Contratos, seguridad y DPAPI Vault | `PASS_INSTALLED` | **`PASS_INSTALLED`** | `axx1` y `axx 11` `STORED_PROTECTED`, 0 secretos expuestos |
| **G1** Proveedores live (Ollama Cloud + Claude) | `PASS_PROVIDER_LIVE` | **`PASS_PROVIDER_LIVE`** | Verificados sin gastar cuota adicional en Inc 08 |
| **G2** Streaming real SSE + 4-Tier Router | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Router verificado en Acceptance v2 (`18/18`) |
| **G3** Sentinel + Live Context + REFLEX | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Pendiente ejecución prolongada 8h en candidato corregido |
| **G4** Magic Pen 3D + CAD + Motion | `PASS_NATIVE` | **`PASS_INTEGRATION`** (fix en rama aislada) | Corregidos RAF oculto, retención `image/doc` y GPU backing store; pendiente rebuild/install |
| **G5** CUA + Guardian + Overseer | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Bloqueo de mutaciones no autorizadas verificado |
| **G6** Autopilot + Continuity + Recovery | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Recuperación SQLite verificada en Acceptance v2 |
| **G7** Forgotten Work + Mutable Handoffs | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Verificados en Acceptance v2 |
| **G8** Evolution + Self-Development | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Incidente WebView2 aprendido sin promoción prematura |
| **G9** Anticipation M15 | `PASS_INTEGRATION` | **`PASS_INTEGRATION`** | Abstención verificada |
| **G10** Mobile Companion + Android 0.2.31 | `PASS_INSTALLED` | **`PASS_INSTALLED`** | `design-baseline.json` intacto; log flood `/v1/lyrics` corregido en rama |
| **G11** Soak 8h (Host vs Funcional) | `PASS_8H_HOST_MONITOR` | **`PASS_8H_HOST_MONITOR`** / Funcional: **`NOT_RUN` (sobre candidato corregido)** | 8h host completado con 0 errores; falta Etapa D (30m) → E (2h) → F (8h funcional) sobre candidato compilado |
| **G12** Project Infinity (Codex ↔ Antigravity) | `PASS_NATIVE` | **`PASS_NATIVE`** | Supervisor residente (`PID 14408`), incidente y DAG activos |

---

## 6. Plan de siguiente aceptación progresiva (Etapas D → E → F)

1. Revisar e integrar `antigravity/omnis-inc08` en `codex/axx-omnis` (tras confirmación).
2. Compilar candidato Windows corregido e instalarlo localmente bajo autorización.
3. **Etapa D (30 min):** `python scripts/run-omnis-acceptance-v2.py --periodic-minutes 30 --interval-seconds 60` + monitor WebView2 USS/PrivateBytes.
4. **Etapa E (2 h):** Validación periódica 2h + escenario Magic Pen 3D repetido confirmando pico GPU `< 890 MB` (-40%) y mediana WebView2 `< 400 MB`.
5. **Etapa F (8 h funcional):** Nuevo ensayo congelado de 8 horas combinando `run-omnis-8h-soak.py` + `run-omnis-acceptance-v2.py --periodic-minutes 480 --interval-seconds 300` para elevar G11 a `PASS_8H_FUNCTIONAL`.
