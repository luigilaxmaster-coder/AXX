<#
Compila e instala Axx solo en este PC. No publica releases, no sube archivos,
no eleva permisos y no cambia Defender. Usa los scripts de entrega existentes.

  -SoloComprobar  revisa requisitos y Defender; no compila ni instala.
  -Restaurar      vuelve al programa guardado antes de la última instalación.
                  No toca datos ni ajustes.
#>
param([switch]$SoloComprobar, [switch]$Restaurar)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$program = Join-Path $env:LOCALAPPDATA 'Programs\Axx'
$backupRoot = Join-Path $env:LOCALAPPDATA 'Axx-respaldo'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Run([string]$what, [scriptblock]$command) {
    & $command
    if ($LASTEXITCODE -ne 0) { throw "$what (código $LASTEXITCODE)" }
}
function Copy-Tree([string]$from, [string]$to, [string[]]$options) {
    & robocopy $from $to /R:1 /W:1 /XJ /NFL /NDL /NP /NJH @options | Out-Host
    # robocopy uses 0-7 for success and 8 or more for failure.
    if ($LASTEXITCODE -ge 8) { throw "No se pudo copiar $from (robocopy $LASTEXITCODE)" }
}
function Wait-AxxClosed {
    while (@(Get-Process -Name 'Axx','axx-backend' -ErrorAction SilentlyContinue).Count) {
        Read-Host 'Cierra Axx (icono de la bandeja > Salir) y pulsa Intro' | Out-Null
    }
}

Push-Location $root
try {
    if ($Restaurar) {
        $latest = Get-ChildItem -LiteralPath $backupRoot -Directory -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'programa\Axx.exe') } |
            Sort-Object Name | Select-Object -Last 1
        if (-not $latest) { throw "No hay respaldo en $backupRoot" }
        Wait-AxxClosed
        Step "Restaurando el programa de $($latest.FullName)"
        Copy-Tree (Join-Path $latest.FullName 'programa') $program @('/MIR')
        Write-Host 'Programa anterior restaurado. Windows puede seguir mostrando la versión nueva en Aplicaciones.'
        return
    }

    Step 'Requisitos'
    $missing = @()
    foreach ($tool in 'git','node','npm','cargo','cmake') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { $missing += $tool }
    }
    $python = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $ErrorActionPreference = 'Continue'
        $python = & py -3.12 -c 'import sys; print(sys.executable)' 2>$null
        $ErrorActionPreference = 'Stop'
    }
    if (-not $python) {
        $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
        if (Test-Path -LiteralPath $candidate) { $python = $candidate } else { $missing += 'Python 3.12 de 64 bits' }
    }
    # Previous builds used the CMake that Visual Studio puts outside PATH.
    if ($missing -contains 'cmake') {
        $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
        $found = if (Test-Path -LiteralPath $vswhere) { & $vswhere -latest -products * -find 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe' | Select-Object -First 1 }
        if ($found) { $env:PATH = "$(Split-Path $found);$env:PATH"; $missing = @($missing | Where-Object { $_ -ne 'cmake' }) }
    }
    if ($missing.Count) { throw "Falta instalar: $($missing -join ', ')" }
    $freeGB = [math]::Round((Get-Item -LiteralPath $root).PSDrive.Free / 1GB, 1)
    Write-Host "Python: $python | Espacio libre: $freeGB GB"
    if ($freeGB -lt 25) { Write-Warning 'Menos de 25 GB libres; la compilación puede quedarse sin espacio.' }
    if (git status --porcelain) { throw 'Este checkout tiene cambios sin guardar. Usa una copia limpia de la rama.' }
    Run 'Versión incoherente' { & $python scripts/release.py check }

    Step 'Microsoft Defender (solo lectura)'
    . (Join-Path $PSScriptRoot 'windows-security-preflight.ps1')
    Assert-AxxDefenderInstallationReady | ConvertTo-Json | Out-Host
    if ($SoloComprobar) { Write-Host "`nTodo listo para compilar."; return }

    $commit = git rev-parse HEAD
    $version = (Get-Content -LiteralPath package.json -Raw | ConvertFrom-Json).version
    $evidence = "build\pc-$version-$($commit.Substring(0,8))"
    $result = Join-Path $root "$evidence\build-result.json"
    $lock = 'requirements-windows-cp312.lock.txt'
    $report = 'build/python-install-report.json'
    $venv = Join-Path $root 'build\python-locked-build'
    $buildPython = Join-Path $venv 'Scripts\python.exe'

    if (Test-Path -LiteralPath $result) {
        Step "La versión $version ya está compilada desde este commit; se reutiliza"
    } else {
        Step 'Dependencias de Node'
        Run 'npm ci falló' { & npm ci --no-audit --no-fund }

        Step 'Dependencias de Python (bloqueadas por hash)'
        # A half-installed environment cannot be trusted; it only holds generated files.
        if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
        Run 'No se creó el entorno de Python' { & $python -m venv $venv }
        $bootstrap = @(Get-Content -LiteralPath $lock | Where-Object { $_ -match '^setuptools==81\.0\.0 --hash=sha256:[0-9a-f]{64}$' })
        if ($bootstrap.Count -ne 1) { throw 'El lock no contiene setuptools 81.0.0 con un único hash' }
        $bootstrap | Set-Content -LiteralPath 'build\python-setuptools-bootstrap.lock.txt' -Encoding Ascii
        Run 'Falló setuptools' { & $buildPython -m pip install --disable-pip-version-check --require-hashes --no-deps --only-binary=:all: -r build/python-setuptools-bootstrap.lock.txt }
        Run 'Falló la instalación verificada' { & $buildPython -m pip install --disable-pip-version-check --ignore-installed --require-hashes --no-deps --only-binary=:all: --no-binary=pyaes --no-build-isolation --no-cache-dir -r $lock --report $report }

        Step "Compilando $version ($($commit.Substring(0,8))). Registros en $evidence"
        # A short worker path avoids MAX_PATH failures in its native build.
        Run "Falló la compilación; revisa los .log de $evidence" {
            & powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-windows.ps1 -PythonExecutable $buildPython -PythonDependencyLock $lock -PythonInstallReport $report -WorkerTargetDirectory (Join-Path $env:SystemDrive '\axt\dict') -EvidenceDirectory $evidence
        }
    }

    Step 'Defender analiza el instalador'
    $installer = (Get-Content -LiteralPath $result -Raw | ConvertFrom-Json).artifacts[0].path
    Start-MpScan -ScanType CustomScan -ScanPath $installer
    if (-not (Test-Path -LiteralPath $installer)) { throw 'Defender retiró el instalador. No se instaló nada.' }
    $null = Assert-AxxDefenderInstallationReady

    Step 'Respaldo'
    Wait-AxxClosed
    $backup = Join-Path $backupRoot (Get-Date -Format 'yyyyMMdd-HHmmss')
    # Repeating this version must not replace the previous program as the way back.
    $exe = Join-Path $program 'Axx.exe'
    if ((Test-Path -LiteralPath $exe) -and [Diagnostics.FileVersionInfo]::GetVersionInfo($exe).ProductVersion -ne $version) { Copy-Tree $program (Join-Path $backup 'programa') @('/E') }
    foreach ($data in @(@{from=(Join-Path $env:LOCALAPPDATA 'Axx'); to='datos-local'}, @{from=(Join-Path $env:APPDATA 'Axx'); to='datos-roaming'}, @{from=(Join-Path $env:LOCALAPPDATA 'com.axx.desktop'); to='interfaz'})) {
        if (Test-Path -LiteralPath $data.from) {
            # Reinstallable or regenerated content stays out of the copy.
            Copy-Tree $data.from (Join-Path $backup $data.to) @('/E', '/XD', 'runtime', 'logs', 'models', 'gateways', 'Cache', 'Code Cache', 'GPUCache')
        }
    }
    Write-Host "Respaldo local: $backup"

    Step 'Instalando y verificando'
    $env:PATH = "$(Split-Path $buildPython);$env:PATH"  # the installer script calls "python"
    Run "La instalación o su verificación falló. Para volver atrás: scripts\actualizar-mi-pc.ps1 -Restaurar" {
        & powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-verified-windows.ps1 -BuildResult $result -EvidenceDirectory $evidence
    }
    Write-Host "`nAxx $version instalado y en marcha. Recibo: $evidence\installed-runtime.json" -ForegroundColor Green
} finally {
    Pop-Location
}
