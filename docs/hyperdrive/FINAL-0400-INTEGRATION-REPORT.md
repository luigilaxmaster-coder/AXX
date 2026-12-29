# PROJECT DIVE — Final Convergence & Release Candidate 0.40.0 Integration Report

**Fecha:** 2026-12-29
**Rama de integración:** `claude/axx-vertex`
**Commit de código compilado (candidato Windows x64 0.40.0):** `628c3f14` (sobre merge `18e26870` = `8003b636` + `44ab2033`)
**Versión unificada (backend + frontend + manifiestos):** `0.40.0` (`python scripts/release.py check` → `PASS`)
**Estado de entrega:** **CANDIDATO CONSTRUIDO Y VERIFICADO EN AUTOMÁTICO — PUBLICACIÓN ESTABLE E INSTALACIÓN EN ESPERA DE ACEPTACIÓN FÍSICA HUMANA Y AUTORIZACIÓN DEL PROPIETARIO**

> **Superado.** La candidata `628c3f14` de este informe nunca se instaló. Las candidatas instaladas, sus hashes y las mediciones vigentes están en [PROJECT_INFINITY](PROJECT_INFINITY.md). Dos correcciones: la voz sale de la memoria a los **20 minutos** sin uso (no a los 180 s) y el E2E de interfaz usa **datos simulados**, así que es `BROWSER_FIXTURE`.

---

## 1. Gate 0 — Reconciliación del repositorio (discrepancia resuelta)

- **Discrepancia reportada:** GitHub mostraba `origin/claude/axx-vertex` en `5aeff060` (54 commits por detrás de `claude/axx-vertex` local en `8003b636`), por lo que la comparación remota no ubicaba `8003b636`.
- **Causa comprobada:** los 54 commits locales de Claude (`5aeff060..8003b636`) existían íntegros en el worktree limpio `C:\Users\luigi\Desktop\axx2\.claude\worktrees\axx-product-refinement-277992` sin haber sido empujados todavía a `origin`.
- **Ascendencia verificada:**
  - `merge-base(claude/axx-vertex [8003b636], antigravity/axx-dive-support [44ab2033])` = `ee875601`.
  - `f1d70a16` (en `claude/axx-vertex`) ya había fusionado la Fase 2 (`e3d0889c`) y `8003b636` ya había corregido los Defectos 4 (`ground()` frente) y 6 (saltar conexión 401 `REJECTED`).
- **Aislamiento y preservación:**
  - Checkout raíz `C:\Users\luigi\Desktop\axx2` (`codex/magic-pen-vie`, con cambios no commiteados del propietario/Magic Pen): **intacto**.
  - Worktree `C:\Users\luigi\Desktop\axx2-dive-support`: **intacto**.
  - `main`, `mobile/design-baseline.json`, versión de Android y la instalación activa `Axx.exe` (PID `21008`, `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe`, SHA-256 `C62315B6D5683C866193D8F45AD09B4297458473CFBBC9C9DF0597E037FB4274`): **intactos** (no se terminó ningún proceso ni se sobrescribió la app instalada sin autorización).
  - Cero `reset --hard`, cero `push --force`, autoría Git exclusivamente humana (`luigilaxmaster-coder <luigilaxmaster-coder@users.noreply.github.com>`, cero trailers `Co-authored-by`).

---

## 2. Gate 1 — Integración y defecto real detectado en binario empaquetado

- **Merge semántico (`18e26870` = `8003b636` + `44ab2033`):**
  - Se conservaron el enrutador único de LIVE (`_ask_live_model` en `backend/live/dive_setup.py`), el paso de `speech` en `backend/live/http_api.py`, las frases contextuales dominicanas (`46c9d246`) y las correcciones de `service.py` y `task.py` (`8003b636`).
  - Se integraron `evaluate_dive_stack`, `auto_configure_test_and_save` (con propagación de `speech`), `backend/speech/piper_tts.py` (auto-reap 180 s + `prewarm_phrases`), `backend/speech/dominican_asr_lexicon.py` (conectado a `offline_asr.py`, con preservación de mayúscula inicial), `backend/convergence/ecosystem_bundle.py`, las 8 plantillas MCP rápidas y la suite de aceptación.
  - Único conflicto textual resuelto quirúrgicamente: `scripts/verify_dive_support_e2e.py` (conservando el mock honesto `MOCK` de Claude + el flujo `/auto-configure` y captura `dive-setup-auto.png`).
- **Defecto crítico real capturado al probar el ejecutable empaquetado (`628c3f14`):**
  - Al ejecutar `dist\axx-backend\axx-backend.exe --verify-mobile-qr` en la primera compilación de `18e26870`, `server.py` falló con `ImportError` circular: `server.py → backend.live.http_api → backend.live.dive_setup → backend.convergence.__init__ → backend.convergence.ecosystem_bundle → KNOWN_CLOUD_CATALOG`.
  - **Corrección (`628c3f14`):** import diferido de `KNOWN_CLOUD_CATALOG` dentro de `build_ecosystem_snapshot()` + prueba de regresión en intérprete frío `test_cold_import_backend_server_has_no_circular_import`. Tras el parche, `axx-backend.exe --verify-mobile-qr`, `--configure-native-gateway --help` y `scripts/verify-backend-starts.py` pasaron con exit `0`.

---

## 3. Gates 2, 3, 4 y 6 — LIVE Realtime, Voz Dominicana, Router e Infraestructura

| Dominio | Evidencia real / métrica | Tier | Estado |
| --- | --- | --- | :---: |
| **LIVE streaming / barge-in / fencing** | Reloj monotónico (`clock=time.monotonic`), `tts_generation` con descarte `stale_tts_generation`, separación `tts_text_to_audio_ms` vs `voice_to_transcript_ms`, `barge_in_stop_target_ms=150`, frases contextuales (`quick/why/look/find/compare/count/write/correct/still_lead`) pre-cacheadas en Piper (`prepareLeads`). | `UNIT_SOURCE` + `BROWSER_FIXTURE` | PASS *(físico pendiente)* |
| **Piper frío / auto-reap** | `onnxruntime 1.31.1 InferenceSession` domina frío (`7.49 s` en `es_MX-ald-medium`, `8.95 s` en `es_ES-carlfm-x_low`). Prewarm en disco (7 frases puente) → **`309.6 ms` con `worker_spawned=false`** (vs `12,873.4 ms` frío sin caché). Auto-reap `180 s` validado en vivo (TTL 1.5 s → PID `34156` cerrado en `1,573.2 ms`, `lingering_piper_workers=0`). | `LOCAL_REAL_EFFECT` (`piper-cold-start-bench.json`) | PASS |
| **ASR español dominicano** | `faster-whisper-base` int8 CPU + `dominican_asr_lexicon.py` (12 frases proxy `piper:es_MX-ald-medium`): WER `0.5812` (raw) → `0.4913` (AXX previo) → **`0.3315`** (`beam=1`, KW `14/17`) / **`0.2940`** (`beam=2`, p50 `1280.4 ms`). `canary-180m-flash` (208 MB) permanece opt-in sin descarga automática. | `LOCAL_REAL_EFFECT` (`dominican-asr-eval.json`) | PASS *(hablante humano pendiente)* |
| **Intelligence Router / Ollama Cloud** | Benchmark 16 modelos (`$0.0139`) + evaluación multi-turno 6 turnos en español dominicano (`$0.00316` facturados en `axx1.1`, `$18.44885 → $18.44569`): **`gemma4:31b`** TTFT medio **`299.8 ms`** (p50 `313.4 ms`), turno medio `504.7 ms`, **0** chars `reasoning`, tool T3 `373.4 ms` ✅, recall T4 ✅, 1 oración T6 ✅ (2.0× más rápido que `mimo-v2.6-pro` `605.2 ms` y 2.7× más rápido que `deepseek-v4.1-flash:1214` `807.4 ms`). AX Connect reserva `30%`, `auto_purchase_credits=False`, `axxx3` HTTP 401 visible sin ocultar. | `REAL_PROVIDER` (`ollama-cloud-benchmark.json`, `gemma4-multiturn-eval.json`) | PASS |
| **Recursos host** | 12 CPUs, 15.71 GB RAM, `lingering_piper_workers: 0`, Defender en tiempo real activo (`True`). | `LOCAL_REAL_EFFECT` | PASS |

---

## 4. Gate 5 y Gate 7 — Matriz de regresiones y artefactos construidos (`628c3f14`)

### 4.1 Artefactos Windows x64 construidos (`build/release-0400-final/build-result.json`, `source_tree_clean: true`, 7/7 pasos exit 0)

| Artefacto | Tamaño (bytes) | SHA-256 |
| --- | ---: | --- |
| `src-tauri/target/release/bundle/nsis/Axx_0.40.0_x64-setup.exe` | `512,699,355` | `E910BA1A9D8175329B4EED310F4527424B13D6490E916BEBDCDE62AACC83BF6F` |
| `src-tauri/target/release/Axx.exe` | `22,334,464` | `B879B201DF2B8DAEB2BA564399AE924224AB25C378E59C5ACAFFFFCA08A6B544` |
| `dist/axx-backend/axx-backend.exe` | `36,555,703` | `7F647937462F89188D1FD50D858C5FCA0F19F18A3F21519218A4F8F03C7DB05B` |
| `workers/dictation-asr/target/release/axx-dictation-asr.exe` | `3,707,392` | `B172825958DD72C6AC7DB93C73915993F59171D9DFD011E35FF511D089F881B7` |

- Entorno Python de build aislado y bloqueado por hashes: `build/python-locked-build-0386/Scripts/python.exe`, 118 paquetes (`lock_sha256: 7346ca147348245efad475ba18139bfff1778ee327bdb5efab33bbc9bf95783a`), `pip check` PASS.
- Verificación real del ejecutable empaquetado: `axx-backend.exe --verify-mobile-qr` PASS, `axx-backend.exe --configure-native-gateway --help` PASS, `scripts/verify-backend-starts.py` → `{"result": "PASS", "check": "backend_starts"}`, `Backend onedir bundle verified` × 4, `cargo test --release --locked` (`dictation-asr`) PASS.

### 4.2 Matriz de pruebas ejecutadas

| Suite / Gate | Resultado | Detalle |
| --- | :---: | --- |
| Suite integrada 0.40.0 (`run_final_0400_acceptance.py`, 13 archivos pytest) | **PASS** | **178 passed, 83 subtests passed** (incluye `test_cold_import_backend_server_has_no_circular_import`, Piper 12/12, Dominican ASR, CUA capture ownership, LIVE parity/task/one-touch/freefall, Ultra Convergence) |
| Regresiones Gate 5/8 (`test_authorization_exhaustive`, `test_g7_acceptance_scenario`, `test_speech_text`, `test_project_permissions`) | **PASS** | **239 passed, 21 subtests passed** |
| Companion paired gate (`build/companion-validation.json`, 302 inputs) | **PASS** | Contract 16/16, `renderer_build`, backend 156/156 (1 skip), browser 90/90, desktop file selector 8/8; `mobile/design-baseline.json` intacto |
| JS UI harnesses | **PASS** | `test-universal-connections.cjs` (`UNIVERSAL_CONNECTIONS_UI_PASS`), `test-conversational-filler.cjs` (`PASS`) |
| Playwright E2E (`verify_dive_support_e2e.py`) | **PASS** | 5 capturas (`dive-setup-dark/light/auto`, `custom`, `diagnostics`), 0 errores consola/página |
| Convergencia 7 dominios (`validate_dive_convergence_0400.py`) | **PASS** | 17 plataformas, 12 Acts compatibles + 12 voces Piper vinculadas, 4 Spaces (`simulated_vms_created=0`), 8 plantillas MCP |
| `scripts/release.py check` + `git diff --check` | **PASS** | v0.40.0 coherente en manifiestos y README |
| Instalación del candidato `628c3f14` sobre `AppData\Local\Programs\Axx` | **BLOCKED (protegido)** | `Axx.exe` PID `21008` activo; requiere cierre autorizado y estrategia de respaldo/rollback |
| Publicación release estable en GitHub | **BLOCKED (regla Gate 9)** | Pendiente aceptación física humana (`P01`–`P14`) e instalación verificada |
| 14 escenarios físicos humanos (`P01`–`P14`) + Android físico | **PENDING** | Ver `docs/hyperdrive/FINAL-0400-ACCEPTANCE-PROTOCOL.md` |

---

## 5. Checklist breve de intervención del propietario

1. **Instalación del candidato (cuando decidas actualizar):** cierra normalmente `Axx.exe` (PID `21008`) y ejecuta:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-verified-windows.ps1 `
     -BuildResult build/release-0400-final/build-result.json `
     -EvidenceDirectory build/release-0400-final
   ```
   *(Rollback inmediato: reinstalar el instalador previo verificado `build/release-0400-sixth` o v0.30.1 publicado; Vault/preferencias del usuario no se borran).*
2. **Credenciales y autorizaciones:**
   - Reautenticar o desactivar **`axxx3` (HTTP 401)** en *Ajustes → Proveedores (Vault)* (`axx1.1` ya opera HTTP 200).
   - Aceptar explícitamente **`AXX LIVE — PERSONAL` (P6/I2)** en *Autorizaciones*.
   - *(Opcional)* Autorizar **Google OAuth PKCE** en *Centro Universal de Conexiones* y/o descargar **`canary-180m-flash` (208 MB)** en *Ajustes → Voz*.
3. **One-Touch DIVE:** abrir AXX → **«Configurar AXX DIVE»** → **«Auto-configurar, probar y guardar»**.
4. **Aceptación física (`P01`–`P14` + AEC + Android):** completar [FINAL-0400-ACCEPTANCE-PROTOCOL.md](FINAL-0400-ACCEPTANCE-PROTOCOL.md) antes de autorizar `scripts/release.py publish` sobre `main`.
