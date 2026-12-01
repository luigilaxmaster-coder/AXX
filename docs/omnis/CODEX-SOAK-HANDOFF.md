# Handoff a Codex — Soak Test de 8 Horas (AXX OMNIS)

## 1. Estado congelado de entrada
- **Rama**: `codex/axx-omnis`
- **Worktree**: `C:/Users/luigi/.codex/worktrees/axx-omnis/axx2`
- **Instalación Windows verificada**: `v0.23.15` en `C:\Users\luigi\AppData\Local\Programs\Axx\`
  - Instalador `Axx_0.23.15_x64-setup.exe` SHA-256: `A115F9F17957F9522A3097E502E2B1F26EC6B3E1B73F3AD77D355AEDEA2D460A` (`NotSigned`)
  - `Axx.exe` instalado SHA-256: `2bf992fb8ef753ed39c8bfced310c4ac3d4de44fa933cb53adaf9519cbd0c0ad`
  - `resources/axx-backend.exe` SHA-256: `e4fb70a7bd1315ea1ed65acc370d0f765a8f38f45dcad443140be240783c7ec4`
- **Android instalado en Samsung SM-A217M (`R58NA1YYWRV`)**: `com.axx.mobile` `0.2.31-companion` (`versionCode=52`, SHA-256 `08f4f88cd7529128aa1b17b24298a5bbf9d48c68002f2edf2e369f41674369ef`, firma `d1ae05895e7e8f43e8e7007028b3a27f84e802c309be13a4be04563e7c5361a8`).
- **Flags OMNIS activos en `%LOCALAPPDATA%\Axx\state.db`**: `omnis_core_v1`, `omnis_sentinel_v1`, `omnis_active_v1`, `omnis_overseer_v1`, `omnis_continuity_v1` (`omnis_cua_read_v1=False`).
- **Credenciales DPAPI**: `axx 11` (Ollama Cloud `gemma4:31b`) y `axx1` (Claude Console `claude-sonnet-5-5`) en `STORED_PROTECTED`.

## 2. Comandos exactos para Codex (ejecución desatendida)
- **Iniciar soak test de 8 horas reales** (con `Axx.exe` instalado en ejecución):
  ```powershell
  Start-Process pythonw -ArgumentList "C:\Users\luigi\.codex\worktrees\axx-omnis\axx2\scripts\run-omnis-8h-soak.py", "--hours", "8", "--interval-seconds", "60", "--mobile-host", "192.168.7.218", "--mobile-port", "51598"
  ```
- **Consultar progreso en vivo**:
  ```powershell
  Get-Content C:\Users\luigi\.codex\worktrees\axx-omnis\axx2\build\omnis\increment-07\soak-8h-native.jsonl -Tail 5
  ```
- **Detener limpiamente**:
  ```powershell
  Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run-omnis-8h-soak\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId }
  ```

## 3. Presupuesto, criterios de aceptación y evidencia
- **Consumo de créditos de pago durante las 8 h**: `$0.00` (solo monitoreo del host nativo, backend, Mobile Gateway y cargas deterministas). Presupuestos de aceptación conservados: Ollama `$0.25` (gastado `$0.000077` + reserva `axxx3` `$0.000413`), Claude `$0.50` (gastado `$0.001874` + previo `$0.003456`).
- **Ruta de evidencia durable**: `build/omnis/increment-07/soak-8h-native.jsonl`.
- **Criterios de aprobación**: `elapsed_hours >= 8.0`, `cumulative_errors == 0`, `host_alive == true`, `backend_alive == true`, `backend_tcp_ok == true`, sin fuga sostenida de RAM/handles ni corrupción de `state.db` / `omnis_cognitive.db`.

## 4. Recuperación y pendientes G0–G12
- **Backup completo**: `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-full-20261201\` (11 bases SQLite con `PRAGMA integrity_check = ok`) + binarios previos en `%LOCALAPPDATA%\Programs\Axx.pre-0.23.15-20261201\`.
- **Pendientes para cerrar G0–G12**: completar el soak test de 8 h (G11), aceptación CUA mutante real sobre apps externas (G3), firma Authenticode de distribución y publicación oficial autorizada (G12).
