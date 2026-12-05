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

## 2. Comandos del monitor independiente

Desde la raíz del worktree, con el candidato instalado abierto. Para cada ensayo use un nombre de archivo nuevo.

```powershell
$script = (Resolve-Path scripts/run-omnis-8h-soak.py).Path
$out = Join-Path (Get-Location).Path 'build/omnis/increment-07/codex-soak-8h-native.jsonl'
$argList = @('"' + $script + '"','--hours','8','--interval-seconds','60',
  '--expected-host-sha256','2bf992fb8ef753ed39c8bfced310c4ac3d4de44fa933cb53adaf9519cbd0c0ad',
  '--expected-backend-sha256','e4fb70a7bd1315ea1ed65acc370d0f765a8f38f45dcad443140be240783c7ec4',
  '--out','"' + $out + '"')
Start-Process -FilePath (Get-Command python).Source -ArgumentList $argList -WindowStyle Hidden `
  -RedirectStandardOutput "$out.stdout" -RedirectStandardError "$out.stderr" -PassThru
```

Consulta y detención cooperativa del ensayo actual.

```powershell
Get-Content -LiteralPath $out -Tail 3
$monitor = (Get-Content -LiteralPath $out -TotalCount 1 | ConvertFrom-Json).monitor_pid
Get-CimInstance Win32_Process -Filter "ProcessId=$monitor" | Select-Object ProcessId,CreationDate,CommandLine
New-Item -ItemType File -Path ([IO.Path]::ChangeExtension($out, '.stop'))
```

El marcador solicita detener solo el monitor. Un archivo sin evento terminal requiere
comprobar su PID y stderr. Conserve el recibo y use otro nombre al iniciar un ensayo nuevo.

## 3. Evidencia y alcance

El monitor verifica ambos hashes al iniciar, exige los dueños reales de los listeners
del backend y gateway, comprueba PID, fecha de creación y UUID de backend, detecta
huecos de muestreo y comprueba las dos bases SQLite al principio y al cierre.
Registra CPU acumulada, RSS, hilos y handles de host, backend y WebView.
`PASS_8H_HOST_MONITOR` exige 28.800 segundos medidos y cero fallos del monitor.
Las cargas funcionales, el tráfico autenticado del teléfono, GPU y el análisis
de tendencia de memoria/handles requieren evidencia adicional. El monitor genera
cero llamadas de inferencia y cero efectos de aplicación.

## Vista compartida del ensayo activo

El PID 14456 inició el ensayo del candidato `c1a53cc` el 1 de diciembre de
2026 a las 20:33:49 (Santo Domingo). El journal original es la autoridad de
muestreo. El checkpoint de Antigravity apunta al mismo journal. La vista Codex
se actualiza en `build/omnis/soak-8h/codex-monitor/` con su propio bloqueo de
escritura. La vista Codex y los registros de coordinación de Antigravity tienen
directorios de escritura separados.

```powershell
Get-Content build/omnis/soak-8h/codex-monitor/heartbeat.json
Get-Content build/omnis/soak-8h/codex-monitor/metrics.csv -Tail 5
```

Para recuperar la vista, compruebe que su publicador anterior terminó y vuelva
a ejecutar el mismo script en proceso independiente con `--supervise-existing`,
el journal original, `--candidate-revision c1a53cc` y los dos hashes de inicio.
La interrupción de la vista no detiene el muestreo. Pausar tareas funcionales
deja el monitor activo. Pausar la medición requiere una detención cooperativa
con el marcador `.stop`; después hace falta un ensayo nuevo de 28.800 segundos.

La prueba física del Samsung sigue pendiente. El host instalado sirvió TLS 1.3
con el certificado público esperado y rechazó solicitudes sin autorización
(401 en el backend y 403 SCOPE_DENIED en Mobile Gateway). Esto cubre el límite
de acceso, no la reconexión autenticada del dispositivo.

## 4. Recuperación y pendientes G0–G12
- **Backup completo**: `%LOCALAPPDATA%\Axx\backups\pre-omnis-0.23.15-full-20261201\` (11 bases SQLite con `PRAGMA integrity_check = ok`) + binarios previos en `%LOCALAPPDATA%\Programs\Axx.pre-0.23.15-20261201\`.
- **Pendientes para cerrar G0–G12**: completar el soak test de 8 h (G11), aceptación CUA mutante real sobre apps externas (G3), firma Authenticode de distribución y publicación oficial autorizada (G12).
