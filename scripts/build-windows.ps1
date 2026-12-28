param([string]$PythonExecutable = 'python', [switch]$SkipBackend, [switch]$BackendOnly,
      # Security-analysis build: package every artifact without ever starting the
      # candidate backend. The receipt is marked analysis_only; installation and
      # publication reject it, because its packaged checks were not run.
      [switch]$AnalysisBuild,
      # A complete transitive wheel lock and the clean --require-hashes install
      # report are required. The helper rejects shared/global build environments.
      [string]$PythonDependencyLock = '', [string]$PythonInstallReport = '',
      [string]$CargoTargetDirectory = '', [string]$WorkerTargetDirectory = '',
      [string]$EvidenceDirectory = 'evidence\resident-20261019')
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Utility
. (Join-Path $PSScriptRoot 'coordination.ps1')
$projectRoot = Split-Path $PSScriptRoot -Parent
$evidencePath = Join-Path $projectRoot $EvidenceDirectory
New-Item -ItemType Directory -Path $evidencePath -Force | Out-Null
$buildLockPath = Join-Path $projectRoot 'build\.windows-delivery.lock'
New-Item -ItemType Directory -Path (Split-Path $buildLockPath) -Force | Out-Null
$buildLock = [IO.File]::Open($buildLockPath, 'OpenOrCreate', 'ReadWrite', 'None')
$coordination = $null
Push-Location $projectRoot
try {
    $coordination = Enter-AxxCoordination -Root $projectRoot -Operation 'build' -TtlSeconds 3600
    Update-AxxCoordinationHeartbeat -Lock $coordination
    & $PythonExecutable (Join-Path $PSScriptRoot 'release.py') check
    if ($LASTEXITCODE -ne 0) { throw 'Desktop version or README is inconsistent; run scripts/release.py sync' }
    $sourceCommit = git rev-parse HEAD
    if ($LASTEXITCODE -or $sourceCommit -notmatch '^[0-9a-f]{40}$') { throw 'Cannot identify build source commit' }
    $sourceTreeClean = -not (git status --porcelain --untracked-files=normal)
    if ($LASTEXITCODE) { throw 'Cannot identify build source status' }
    if (-not $sourceTreeClean) { throw 'Commit the complete build source before creating a delivery receipt' }
    if (-not $PythonDependencyLock -or -not $PythonInstallReport) { throw 'Supply -PythonDependencyLock and -PythonInstallReport from a clean hash-verified venv; see python_build_lock.py --help' }
    $pythonEnvironment = @{schema=1; result='PASS'; files=@{}}
    foreach ($role in @('lock', 'manifest', 'install_report')) {
        $file = switch ($role) { 'lock' { $PythonDependencyLock } 'manifest' { "$PythonDependencyLock.json" } 'install_report' { $PythonInstallReport } }
        $absolute = [IO.Path]::GetFullPath($file)
        $prefix = $projectRoot.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
        if (-not $absolute.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'Python environment evidence must stay inside this checkout' }
        $relative = $absolute.Substring($prefix.Length).Replace('\','/')
        $pythonEnvironment.files[$role] = @{path=$relative; sha256=(Get-FileHash -LiteralPath $absolute -Algorithm SHA256).Hash.ToLowerInvariant()}
    }
    $pythonRequirementFiles = @('requirements-build.txt', 'requirements-converter.txt', 'requirements-mobile.txt', 'requirements-cad.txt', 'requirements-speech.txt', 'requirements-computer-use.txt', 'requirements-telegram.txt', 'requirements-coding-agents.txt', 'requirements-axx-connect.txt')
    $pythonLockArgs = @('verify', '--lock', $PythonDependencyLock, '--report', $PythonInstallReport)
    foreach ($requirement in $pythonRequirementFiles) { $pythonLockArgs += @('--input', $requirement) }
    & $PythonExecutable (Join-Path $PSScriptRoot 'python_build_lock.py') @pythonLockArgs
    if ($LASTEXITCODE -ne 0) { throw 'Python build environment is not isolated and locked to verified wheel hashes' }
    & $PythonExecutable -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Python build environment has incompatible dependencies' }
    & $PythonExecutable -c "import importlib.metadata as m; assert m.version('pyinstaller') == '6.22.3'; assert m.version('cryptography') == '50.0.0'"
    if ($LASTEXITCODE -ne 0) { throw 'Install exact requirements-build.txt and requirements-mobile.txt before packaging' }
    $dependency = Get-Content -LiteralPath 'resources\dependency-manifest.json' -Raw | ConvertFrom-Json
    # Windows PowerShell 5.1 drops inner double quotes from native arguments, so the Python code uses single quotes.
    & $PythonExecutable -c "import PIL, pypdf, importlib.metadata as m, pathlib; requirements=[line.strip().split('==') for line in pathlib.Path('requirements-converter.txt').read_text(encoding='utf-8').splitlines() if line.strip() and not line.lstrip().startswith('#')]; assert requirements and all(len(x)==2 and m.version(x[0])==x[1] for x in requirements)"
    if ($LASTEXITCODE -ne 0) { throw 'Install exact requirements-converter.txt before building the Axx backend' }
    & $PythonExecutable -c "import cadquery, importlib.metadata as m; assert m.version('cadquery') == '2.8.0'"
    if ($LASTEXITCODE -ne 0) { throw 'Install requirements-cad.txt in the selected build Python before packaging the CAD worker' }
    & $PythonExecutable -c "import importlib.metadata as m, pathlib, faster_whisper, ctranslate2, tokenizers; requirements=[line.strip().split('==') for line in pathlib.Path('requirements-speech.txt').read_text().splitlines() if line.strip() and not line.lstrip().startswith('#')]; assert all(len(x)==2 and m.version(x[0])==x[1] for x in requirements)"
    if ($LASTEXITCODE -ne 0) { throw 'Install exact requirements-speech.txt before building the Axx backend' }
    & $PythonExecutable -c "import websocket, win32com.client, pythoncom, playwright.async_api, mcp, uvicorn, psutil, jsonschema, ifcopenshell, rapidocr_onnxruntime, onnxruntime, importlib.metadata as m; assert all(m.version(k) == v for k,v in {'websocket-client':'1.9.2','pywin32':'311','playwright':'1.64.1','mcp':'1.30.0','psutil':'7.2.2','jsonschema':'4.26.0','ifcopenshell':'0.9.0.post1','rapidocr-onnxruntime':'1.4.4','onnxruntime':'1.31.0'}.items())"
    if ($LASTEXITCODE -ne 0) { throw 'Install requirements-computer-use.txt before building the Axx backend' }
    if (-not $SkipBackend) {
        & $PythonExecutable -c "import importlib.metadata as m, pathlib, telethon, pytgcalls, ntgcalls, tkinter; requirements=[line.strip().split('==') for line in pathlib.Path('requirements-telegram.txt').read_text().splitlines() if line.strip() and not line.lstrip().startswith('#')]; assert requirements and all(len(x)==2 and m.version(x[0])==x[1] for x in requirements)"
        if ($LASTEXITCODE -ne 0) { throw 'Install exact requirements-telegram.txt in the selected build Python and ensure tkinter is available before building the Axx backend' }
    }
    & $PythonExecutable -c "import claude_agent_sdk, importlib.metadata as m; assert m.version('claude-agent-sdk') == '0.2.189'"
    if ($LASTEXITCODE -ne 0) { throw 'Install requirements-coding-agents.txt before packaging project-agent support' }
    & $PythonExecutable -m backend.mobile.pairing_qr
    if ($LASTEXITCODE -ne 0) { throw 'QR generation failed. Install the qrcode version pinned in requirements-mobile.txt before building' }
    if ((Get-FileHash -LiteralPath 'src-tauri\resources\ai-memory.exe' -Algorithm SHA256).Hash -ne $dependency.exe_sha256) {
        throw 'ai-memory executable differs from the verified official dependency manifest'
    }
    & node mobile/build.mjs
    if ($LASTEXITCODE -ne 0) { throw 'Desktop avatar extraction failed; see mobile/build.mjs' }
    & node scripts/prepare-monaco.cjs
    if ($LASTEXITCODE -ne 0) { throw 'Install the pinned npm dependencies before bundling Code Studio' }
    $telegramAssets = @('backend\telegram\webapp.html', 'backend\telegram\webapp.css', 'backend\telegram\webapp.js', 'mobile\www\js\desktop-avatar.js', 'mobile\js\avatar-renderer.js')
    $sourceFiles = @(Get-ChildItem -LiteralPath '1.AXX' -File -Recurse | Where-Object { $_.Extension -in '.html','.js','.mjs','.css','.json','.png','.ico','.svg','.woff','.woff2','.ttf','.txt' -or $_.Name -like '*LICENSE' } | ForEach-Object FullName) + @('axx-backend.spec', 'scripts\setup-freellmapi.ps1', 'src-tauri\tauri.conf.json', 'src-tauri\Cargo.toml', 'src-tauri\resources\ai-memory.exe') + $telegramAssets
    $sourceFiles += @(Get-ChildItem backend,src-tauri\src,resources,vendor -File -Recurse | Where-Object { $_.Extension -in '.ps1','.py','.rs','.json','.bin','.txt','.zip' -and $_.FullName -notmatch '\\(__pycache__|tests)\\' -and $_.Name -notlike 'test_*.py' } | ForEach-Object FullName)
    $sourceFiles += @('src-tauri\nimbus\Cargo.toml', 'src-tauri\nimbus\build.rs') + @(Get-ChildItem -LiteralPath 'src-tauri\nimbus\src' -File -Recurse | ForEach-Object FullName)
    $sourceFiles += @(Get-ChildItem -LiteralPath 'src-tauri\resources\license-notices' -File -Recurse | ForEach-Object FullName)
    $sourceFiles += @('workers\dictation-asr\Cargo.toml', 'workers\dictation-asr\Cargo.lock', 'workers\dictation-asr\src\main.rs') + @(Get-ChildItem -LiteralPath 'docs\phase-8\licenses' -File -Recurse | ForEach-Object FullName)
    $sourceFiles += @('LICENSE', 'scripts\configure-native-gateway.py', 'scripts\anythingmcp-local.py', 'scripts\backend_bundle.py', 'scripts\build-windows.ps1', 'src-tauri\windows\backend-bundle.nsh', 'requirements-telegram.txt', 'requirements-speech.txt', 'requirements-cad.txt', 'requirements-coding-agents.txt', 'scripts\prepare-monaco.cjs', 'package-lock.json')
    $sourceFiles += @('src-tauri\Cargo.lock', 'src-tauri\build.rs', 'requirements-computer-use.txt', 'requirements-mobile.txt', 'requirements-converter.txt', 'requirements-axx-connect.txt', 'scripts\install-verified-windows.ps1', 'scripts\windows-security-preflight.ps1', 'scripts\verify-installed-files.py', 'scripts\release.py')
    $sourceFiles += @('requirements-build.txt', 'scripts\python_build_lock.py')
    $before = @{}
    foreach ($file in $sourceFiles) { $before[$file] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash }
    $steps = @()
    $started = [DateTimeOffset]::Now
    $backendInputs = @{}
    foreach ($file in @(Get-ChildItem backend,resources,vendor -File -Recurse | Where-Object { $_.Extension -in '.ps1','.py','.json','.bin','.txt','.zip' -and $_.FullName -notmatch '\\(__pycache__|tests)\\' -and $_.Name -notlike 'test_*.py' } | ForEach-Object FullName) + @('axx-backend.spec', 'scripts\setup-freellmapi.ps1', 'scripts\configure-native-gateway.py', 'scripts\anythingmcp-local.py', 'scripts\backend_bundle.py', 'scripts\build-windows.ps1', 'requirements-telegram.txt', 'requirements-speech.txt', 'requirements-cad.txt', 'requirements-coding-agents.txt', 'scripts\prepare-monaco.cjs', 'package-lock.json') + $telegramAssets) {
        $backendInputs[$file] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    }
    $backendReceiptPath = Join-Path $projectRoot 'build\backend-build-receipt.json'
    foreach ($file in @('requirements-computer-use.txt', 'requirements-mobile.txt', 'requirements-converter.txt', 'requirements-axx-connect.txt')) {
        $backendInputs[$file] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    }
    foreach ($file in @('requirements-build.txt', 'scripts\python_build_lock.py')) {
        $backendInputs[$file] = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    }
    $backendRoot = Join-Path $projectRoot 'dist\axx-backend'
    $backendExecutable = Join-Path $backendRoot 'axx-backend.exe'
    $bundleHelper = Join-Path $PSScriptRoot 'backend_bundle.py'
    $bundleManifestPath = Join-Path $evidencePath 'backend-bundle.json'
    if ($SkipBackend) {
        $receipt = Get-Content -LiteralPath $backendReceiptPath -Raw | ConvertFrom-Json
        if (-not $receipt.python_environment) { throw 'Backend receipt lacks Python environment evidence; rebuild without -SkipBackend' }
        foreach ($role in @('lock', 'manifest', 'install_report')) {
            if ($receipt.python_environment.files.$role.path -ne $pythonEnvironment.files[$role].path -or $receipt.python_environment.files.$role.sha256 -ne $pythonEnvironment.files[$role].sha256) { throw 'Backend Python environment evidence changed; rebuild without -SkipBackend' }
        }
        if (-not $receipt.bundle) { throw 'Backend receipt has no onedir bundle inventory; rebuild without -SkipBackend' }
        if ((Get-FileHash -LiteralPath $backendExecutable -Algorithm SHA256).Hash -ne $receipt.sha256) { throw 'Packaged backend hash differs from its build receipt' }
        if (@($receipt.inputs.PSObject.Properties).Count -ne $backendInputs.Count) { throw 'Backend source inventory changed; rebuild without -SkipBackend' }
        foreach ($file in $backendInputs.Keys) {
            if ($receipt.inputs.$file -ne $backendInputs[$file]) { throw "Backend source changed: $file; rebuild without -SkipBackend" }
        }
        $receipt.bundle | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $bundleManifestPath -Encoding UTF8
        & $PythonExecutable $bundleHelper verify $backendRoot $bundleManifestPath
        if ($LASTEXITCODE -ne 0) { throw 'Packaged backend bundle differs from its build receipt; rebuild without -SkipBackend' }
        $steps += @{command='Reuse backend with verified source and complete onedir bundle hashes'; exit_code=0}
    } else {
        $ErrorActionPreference = 'Continue'
        & $PythonExecutable -m PyInstaller --noconfirm --clean axx-backend.spec *> (Join-Path $evidencePath 'pyinstaller-build.log')
        $ErrorActionPreference = 'Stop'
        $steps += @{command="$PythonExecutable -m PyInstaller --noconfirm --clean axx-backend.spec"; exit_code=$LASTEXITCODE}
        if ($LASTEXITCODE -ne 0) { throw 'Backend packaging failed; see pyinstaller-build.log' }
        foreach ($file in $backendInputs.Keys) {
            if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $backendInputs[$file]) { throw "Backend source changed during packaging: $file" }
        }
        & $PythonExecutable $bundleHelper inventory $backendRoot --output $bundleManifestPath
        if ($LASTEXITCODE -ne 0) { throw 'Backend onedir bundle inventory failed' }
        $backendBundle = Get-Content -LiteralPath $bundleManifestPath -Raw | ConvertFrom-Json
        @{inputs=$backendInputs; python_environment=$pythonEnvironment; sha256=(Get-FileHash -LiteralPath $backendExecutable -Algorithm SHA256).Hash; bundle=$backendBundle} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $backendReceiptPath -Encoding UTF8
    }
    $backendBundle = Get-Content -LiteralPath $bundleManifestPath -Raw | ConvertFrom-Json
    if ($AnalysisBuild) {
        # Operator choice for an unresolved antivirus incident: never run the
        # packaged backend. These two checks stay unexecuted and the receipt says so.
        $steps += @{command='NOT RUN (analysis build): axx-backend.exe --verify-mobile-qr'; exit_code=0; skipped=$true}
        $steps += @{command='NOT RUN (analysis build): axx-backend.exe --configure-native-gateway --help'; exit_code=0; skipped=$true}
        $steps += @{command='NOT RUN (analysis build): scripts\verify-backend-starts.py axx-backend.exe'; exit_code=0; skipped=$true}
    } else {
    & $backendExecutable --verify-mobile-qr *> (Join-Path $evidencePath 'packaged-mobile-qr.json')
    $steps += @{command='axx-backend.exe --verify-mobile-qr'; exit_code=$LASTEXITCODE}
    if ($LASTEXITCODE -ne 0) { throw 'Packaged QR rendering failed; see packaged-mobile-qr.json' }
    & $backendExecutable --configure-native-gateway --help *> (Join-Path $evidencePath 'packaged-native-gateway-help.txt')
    $steps += @{command='axx-backend.exe --configure-native-gateway --help'; exit_code=$LASTEXITCODE}
    if ($LASTEXITCODE -ne 0) { throw 'Packaged gateway configuration command failed' }
    & $PythonExecutable (Join-Path $PSScriptRoot 'verify-backend-starts.py') $backendExecutable *> (Join-Path $evidencePath 'packaged-backend-start.txt')
    $steps += @{command='scripts\verify-backend-starts.py axx-backend.exe'; exit_code=$LASTEXITCODE}
    if ($LASTEXITCODE -ne 0) { throw 'Packaged backend does not start; see packaged-backend-start.txt' }
    }
    & $PythonExecutable $bundleHelper verify $backendRoot $bundleManifestPath
    if ($LASTEXITCODE -ne 0) { throw 'Backend bundle changed during packaged checks' }
    $resourceRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot 'src-tauri\resources'))
    $targetInternal = [IO.Path]::GetFullPath((Join-Path $resourceRoot '_internal'))
    if ((Split-Path $targetInternal -Parent) -ne $resourceRoot -or (Split-Path $targetInternal -Leaf) -ne '_internal') { throw 'Invalid generated backend resource target' }
    if ((Get-Item -LiteralPath $resourceRoot -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Backend resource directory must not be a link' }
    if (Test-Path -LiteralPath $targetInternal) {
        $existing = @(Get-Item -LiteralPath $targetInternal -Force) + @(Get-ChildItem -LiteralPath $targetInternal -Force -Recurse)
        if (@($existing | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count) { throw 'Generated backend directory contains a link; refusing recursive removal' }
        Remove-Item -LiteralPath $targetInternal -Recurse -Force
    }
    Copy-Item -LiteralPath (Join-Path $backendRoot '_internal') -Destination $targetInternal -Recurse -Force
    Copy-Item -LiteralPath $backendExecutable -Destination (Join-Path $resourceRoot 'axx-backend.exe') -Force
    & $PythonExecutable $bundleHelper verify $resourceRoot $bundleManifestPath
    if ($LASTEXITCODE -ne 0) { throw 'Staged Tauri backend resources differ from the verified onedir bundle' }
    foreach ($entry in $pythonEnvironment.files.Values) {
        if ((Get-FileHash -LiteralPath (Join-Path $projectRoot $entry.path) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.sha256) { throw 'Python environment evidence changed during backend packaging' }
    }
    if ($BackendOnly) {
        Get-Item -LiteralPath $backendExecutable | Select-Object FullName,Length
        Get-FileHash -LiteralPath $backendExecutable -Algorithm SHA256
        return
    }
    $workerManifest = Join-Path $projectRoot 'workers\dictation-asr\Cargo.toml'
    $workerTarget = Join-Path $projectRoot 'workers\dictation-asr\target'
    $workerExecutable = Join-Path $workerTarget 'release\axx-dictation-asr.exe'
    # CMake's native build under a long checkout path exceeds MAX_PATH; a short target is copied back and the receipt hashes the copied file.
    $workerBuildTarget = if ($WorkerTargetDirectory) { [IO.Path]::GetFullPath($WorkerTargetDirectory) } else { $workerTarget }
    # transcribe-cpp-sys otherwise builds through a %LOCALAPPDATA%\tcs junction, which breaks CMake's compiler check with this MSBuild (MSB1009).
    # Without LOCALAPPDATA/TEMP it builds in OUT_DIR, so the target path must stay short (see WorkerTargetDirectory).
    $savedLocalAppData = $env:LOCALAPPDATA; $savedTemp = $env:TEMP
    Remove-Item Env:LOCALAPPDATA -ErrorAction SilentlyContinue; Remove-Item Env:TEMP -ErrorAction SilentlyContinue
    try {
    foreach ($workerAction in @('test', 'build')) {
        if ($AnalysisBuild -and $workerAction -eq 'test') {
            $steps += @{command='NOT RUN (analysis build): cargo test dictation worker'; exit_code=0; skipped=$true}
            continue
        }
        $workerCommand = @($workerAction, '--release', '--locked', '--manifest-path', $workerManifest, '--target-dir', $workerBuildTarget)
        $ErrorActionPreference = 'Continue'
        & cargo @workerCommand *>> (Join-Path $evidencePath 'dictation-worker-build.log')
        $ErrorActionPreference = 'Stop'
        $steps += @{command="cargo $($workerCommand -join ' ')"; exit_code=$LASTEXITCODE}
        if ($LASTEXITCODE -ne 0) { throw 'Dictation ASR worker build or test failed; see dictation-worker-build.log' }
    }
    } finally { $env:LOCALAPPDATA = $savedLocalAppData; $env:TEMP = $savedTemp }
    if ($workerBuildTarget -ne $workerTarget) {
        New-Item -ItemType Directory -Path (Split-Path $workerExecutable) -Force | Out-Null
        Copy-Item -LiteralPath (Join-Path $workerBuildTarget 'release\axx-dictation-asr.exe') -Destination $workerExecutable -Force
    }
    $tauri = Join-Path $projectRoot 'node_modules\.bin\tauri.cmd'
    if (-not (Test-Path -LiteralPath $tauri)) { throw 'Tauri CLI missing; run npm ci before building Windows' }
    $targetRoot = Join-Path $projectRoot 'src-tauri\target'
    if ($CargoTargetDirectory) {
        $buildRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot 'build'))
        $targetRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot $CargoTargetDirectory))
        if (-not $targetRoot.StartsWith($buildRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Cargo target directory must be inside build' }
        New-Item -ItemType Directory -Path $targetRoot -Force | Out-Null
        $env:CARGO_TARGET_DIR = $targetRoot
    }
    $ErrorActionPreference = 'Continue'
    & $tauri build --bundles nsis -- --locked *> (Join-Path $evidencePath 'tauri-nsis-build.log')
    $ErrorActionPreference = 'Stop'
    $steps += @{command='node_modules\.bin\tauri.cmd build --bundles nsis -- --locked'; exit_code=$LASTEXITCODE}
    if ($LASTEXITCODE -ne 0) { throw 'Tauri NSIS build failed; see tauri-nsis-build.log' }
    foreach ($file in $sourceFiles) {
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $before[$file]) { throw "Source changed during build: $file" }
    }
    foreach ($entry in $pythonEnvironment.files.Values) {
        if ((Get-FileHash -LiteralPath (Join-Path $projectRoot $entry.path) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.sha256) { throw 'Python environment evidence changed during packaging' }
    }
    & $PythonExecutable $bundleHelper verify $backendRoot $bundleManifestPath
    if ($LASTEXITCODE -ne 0) { throw 'Backend bundle changed during Tauri packaging' }
    & $PythonExecutable $bundleHelper verify $resourceRoot $bundleManifestPath
    if ($LASTEXITCODE -ne 0) { throw 'Staged backend bundle changed during Tauri packaging' }
    $version = (Get-Content 'src-tauri\tauri.conf.json' -Raw | ConvertFrom-Json).version
    $artifacts = @((Join-Path $targetRoot "release\bundle\nsis\Axx_${version}_x64-setup.exe"), (Join-Path $targetRoot 'release\Axx.exe'), 'dist\axx-backend\axx-backend.exe', $workerExecutable) | ForEach-Object {
        $item=Get-Item -LiteralPath $_
        @{path=$item.FullName; bytes=$item.Length; sha256=(Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash; architecture='x86_64'; version=$version}
    }
    if ((git rev-parse HEAD) -ne $sourceCommit) { throw 'Build source commit changed during packaging' }
    $finalSourceStatus = git status --porcelain --untracked-files=normal
    if ($LASTEXITCODE) { throw 'Cannot verify final build source status' }
    if ($finalSourceStatus) { throw 'Build source became dirty during packaging' }
    @{source_commit=$sourceCommit; source_tree_clean=$sourceTreeClean; analysis_only=[bool]$AnalysisBuild; started=$started.ToString('o'); completed=[DateTimeOffset]::Now.ToString('o'); steps=$steps; artifacts=$artifacts; backend_bundle=$backendBundle; source_hashes=$before; python_environment=$pythonEnvironment} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $evidencePath 'build-result.json') -Encoding UTF8
    $artifacts | ConvertTo-Json -Depth 4
} finally {
    Exit-AxxCoordination -Lock $coordination
    Pop-Location
    $buildLock.Dispose()
}
