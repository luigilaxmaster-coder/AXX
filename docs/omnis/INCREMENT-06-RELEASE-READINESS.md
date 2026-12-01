# Incremento 06 — Deep Intelligence, Hardening y Candidatos Release (Windows 0.23.15 + Android 0.2.31 / code 52)

Rama `codex/axx-omnis`, worktree `C:/Users/luigi/.codex/worktrees/axx-omnis/axx2`.
Continúa desde `ee8ccf1`. **No sustituyó la instalación estable de Windows ni instaló el APK en el Samsung SM-A217M; pendiente de confirmación explícita del usuario.**

## 1. Auditoría de Incremento 05 y cableado al runtime real

- **Hallazgo auditado**: en Incremento 05, los servicios cognitivos (`autopilot.py`, `forgotten_work.py`, `mutable_handoff.py`, `evolution_engine.py`, `self_development.py`, `tier_router.py`, `anticipation_m15.py`) tenían tests unitarios propios pero aún no estaban cableados dentro de `EvolutionHttpRuntime` ni expuestos en `server.py` / `MobileGateway`.
- **Corrección integrada**:
  - `backend/agents/http_api.py`: todos los servicios cognitivos OMNIS instanciados en `EvolutionHttpRuntime` con SQLite compartido (`omnis_cognitive.db`), cierre ordenado en `close()` y rutas HTTP en vivo bajo `/axx-api/agents/v1/omnis/*` (`overview`, `tiers`, `tiers/bind`, `autopilot/missions`, `autopilot/missions/create`, `autopilot/missions/control`, `guardian/audit`, `handoff/lease`, `evolution/status`, `evolution/experience`, `anticipation/evaluate`, `m15/evaluate`, `self-dev/propose`).
  - `backend/server.py`: `server.evolution_runtime.autopilot.start_resident()` arrancado en el proceso real del backend (consumo cero de inferencia sin misiones ejecutables) y `/axx-api/agents/v1/omnis/overview` añadido a `SCOPED_ROUTES[('mobile', 'GET')]`.
  - `backend/mobile/gateway.py`: añadido `GET /v1/omnis/overview` (aditivo, solo lectura, protegido por TLS y scope `query`).

## 2. Evolution 2.0 (120 episodios pareados) y Forgotten Work 2.0

- `backend/agents/evolution_engine.py`: separa explícitamente `eval_tier='pilot_smoke'` (≥ 3 casos, `general_promotion_eligible: False`) de `eval_tier='general_promotion'` (**≥ 100 episodios pareados** incluyendo casos negativos, OOD, latencia, coste, violaciones de seguridad y efectos secundarios). `advance_stage(..., 'promoted', pilot_only=False)` bloquea la promoción general sobre un 3/3.
- `backend/agents/forgotten_work.py`: añadidos verificadores `route_wired` (rutas HTTP no registradas) y `runtime_checks` (fallos de comportamiento en ejecución).
- Verificado en `backend/tests/test_omnis_increment06_integration.py`: **3/3 aprobados** (bloqueo de promoción general en 3/3, aprobación con 120 episodios — 80 ID + 20 negativos + 20 OOD, 0 violaciones de seguridad — y rutas HTTP reales en `EvolutionHttpRuntime`).

## 3. Benchmark separado por etapa de Sentinel

Recibo: `build/omnis/increment-06/sentinel-e2e-stage-benchmark.json` (`SEPARATED_STAGE_BENCHMARK_NOT_FULL_DESKTOP_CAPTURE`):
- Arranque frío del worker residente (`PowerShell + Add-Type + UIA`): **`1540.75 ms`** (pagado una sola vez).
- IPC `ping` caliente (30 muestras, **sin recorrido UIA**): **P50 `0.334 ms` / P95 `0.429 ms` / P99 `0.548 ms`**.
- Construcción de escena semántica (`scene.build`, 60 controles, 30 muestras): **P50 `1.266 ms` / P95 `2.334 ms` / P99 `2.498 ms`**.
- Referencia nativa histórica UIA (`370.606 ms`) + `PrintWindow` (`342.977 ms`): total cálido proyectado **`~715.18 ms`** frente a `3872.432 ms` previos (5.4× más rápido; nunca se presenta `0.33 ms` como comprensión completa del escritorio).

## 4. Compatibilidad PC/Móvil (`build/companion-validation.json`)

- **`validate_companion.py`: PASS 100%** (15 contratos, `renderer_build`, 147 backend tests con 1 omisión, 84 tests navegador Playwright, 8 selector escritorio; cero drift de `mobile/design-baseline.json`).

## 5. Candidatos congelados verificados (sin instalar aún)

### Windows Release Candidate (`v0.23.15` — superior a `v0.23.10` publicado, sin degradación)
- **Instalador NSIS**: `src-tauri/target/release/bundle/nsis/Axx_0.23.15_x64-setup.exe`
  - Bytes: `574,367,308`
  - SHA-256: `A115F9F17957F9522A3097E502E2B1F26EC6B3E1B73F3AD77D355AEDEA2D460A`
- **Host Tauri (`Axx.exe`)**: `17,202,176 B` · SHA-256 `FA527926464866EAF69A597AFA1ED58366899A62ED49216C03E29E0D9F9A7270`
- **Backend congelado (`axx-backend.exe`)**: `45,512,069 B` · SHA-256 `E4FB70A7BD1315EA1ED65ACC370D0F765A8F38F45DCAD443140BE240783C7EC4` (QR empaquetado verificado: `6711 B` SVG)
- **Dictation ASR (`axx-dictation-asr.exe`)**: `3,707,392 B` · SHA-256 `9CEA2B461E676D44D39CF7CF54F5F5A47D863D5F6EDB0E6A86F047DD4DD1BF30`

### Android Candidate (`0.2.31-companion` / `versionCode 52` — conserva todos los widgets 0.2.30 + OMNIS)
- **APK**: `mobile/android/app/build/outputs/apk/debug/app-debug.apk`
  - Package: `com.axx.mobile` · `versionCode=52` · `versionName=0.2.31-companion` · `targetSdkVersion=36` (compatible Android 12 / API 31+)
  - Bytes: `15,338,608`
  - SHA-256: `08f4f88cd7529128aa1b17b24298a5bbf9d48c68002f2edf2e369f41674369ef`
  - Firma verificada (`apksigner`): `C=US, O=Android, CN=Android Debug` · Cert SHA-256 `d1ae05895e7e8f43e8e7007028b3a27f84e802c309be13a4be04563e7c5361a8`

## 6. Backup, Rollback y Soak Test 8 h para Codex

- **Backup previo creado**: `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-20261201\` (`state.db` mediante `sqlite3.backup()` + `providers.json`; credenciales DPAPI excluidas de backups generales y conservadas en `%LOCALAPPDATA%\Axx\credentials\`).
- **Rollback Windows**: reinstalar `v0.23.10` y restaurar `state.db` desde el backup previo; las claves DPAPI (`axx 11` y `axx1`) permanecen intactas.
- **Rollback Android**: Android **no** permite degradar `versionCode 52` → `51` conservando datos; actualizar `51` → `52` con la misma firma preserva pairing, certificados y widgets. En caso de incidencia grave en Android, desinstalar y re-emparejar por QR desde el PC.
- **Soak Test de 8 horas para Codex**: listo en `scripts/run-omnis-8h-soak.py` (telemetría durable JSONL sin consumir créditos de pago).
