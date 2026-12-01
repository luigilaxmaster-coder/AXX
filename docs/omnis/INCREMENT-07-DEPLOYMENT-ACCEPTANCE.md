# Incremento 07 — Despliegue Local Controlado y Aceptación Física (Windows 0.23.15 + Android 0.2.31 / code 52)

Rama `codex/axx-omnis`, worktree `C:/Users/luigi/.codex/worktrees/axx-omnis/axx2`.
**No se publicó ninguna release pública ni se ejecutó el soak test de 8 horas (reservado para Codex en `docs/omnis/CODEX-SOAK-HANDOFF.md`).**

## 1. Quality Gate previo y Backup completo
- **Windows Authenticode**: `Axx_0.23.15_x64-setup.exe` → `NotSigned` (compilación local sin firma comercial, documentado explícitamente).
- **Firma Android verificada antes de actualizar**: coincidencia exacta `d1ae05895e7e8f43e8e7007028b3a27f84e802c309be13a4be04563e7c5361a8` entre el `0.2.30-companion/51` instalado en el Samsung SM-A217M (`R58NA1YYWRV`, `arm64-v8a`, Android 12 / API 31) y el candidato `0.2.31-companion/52`.
- **Backup consistente (`build/omnis/increment-07/pre-install-full-backup.json`)**: 11 bases SQLite copiadas con `sqlite3.backup()` y verificadas con `PRAGMA integrity_check = ok` (`state.db`, `cli_learning.db`, `model-candidates.db`, `telegram/*.db`, etc.) + `providers.json`, `connection.json`, `freellmapi.json`, `mobile/`, `gateways/` en `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-full-20261201\`. Credenciales DPAPI excluidas del backup general y conservadas intactas en `%LOCALAPPDATA%\Axx\credentials\`. Carpeta binaria previa preservada en `%LOCALAPPDATA%\Programs\Axx.pre-0.23.15-20261201\`.

## 2. Instalación Windows 0.23.15 y verificación de runtime congelado
- Instalado `Axx_0.23.15_x64-setup.exe` (SHA-256 `A115F9F17957F9522A3097E502E2B1F26EC6B3E1B73F3AD77D355AEDEA2D460A`).
- `verify-installed-files.py`: **PASS** (`2.723` archivos en layout `onedir`, `36` avisos de licencia, `DisplayVersion=0.23.15`, `ProductVersion=0.23.15`).
- Lanzado `C:\Users\luigi\AppData\Local\Programs\Axx\Axx.exe` aislado (sin `PYTHONPATH`/`PYTHONHOME`/`VIRTUAL_ENV`/`AXX_DEV_SOURCE_BACKEND`):
  - `backendReady: true`, `windowVisible: true`, `resources\axx-backend.exe` verificado como descendiente real, `/axx-api/status` sin token rechazado con `HTTP 401`.
  - Flags centrales de OMNIS activados progresivamente: `omnis_core_v1`, `omnis_sentinel_v1`, `omnis_active_v1`, `omnis_overseer_v1`, `omnis_continuity_v1` (`omnis_cua_read_v1=False` conservado).
  - Credenciales DPAPI `axx 11` (Ollama Cloud) y `axx1` (Claude Console) verificadas `STORED_PROTECTED` tras la actualización sin reintroducir claves.

## 3. Actualización física Samsung SM-A217M (Android 0.2.31 / code 52) y Gateway
- `adb -s R58NA1YYWRV install -r app-debug.apk` → **`Success`**:
  - `versionCode=52`, `versionName=0.2.31-companion`, `firstInstallTime=2026-10-23 01:06:35` (datos, pairing y widgets preservados sin `pm clear`).
- **Gateway móvil activo en el PC instalado**: `192.168.7.218:51598` escuchando en `axx-backend.exe` (resuelve el `PC_TIMEOUT` anterior causado por ausencia de listener en la instalación previa).
- Capturas físicas tomadas directamente del teléfono: `build/omnis/increment-07/samsung-0.2.31-live.png` y `samsung-0.2.31-connected.png`.
