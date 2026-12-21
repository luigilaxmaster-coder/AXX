param(
    [string]$Python = 'python',
    [string]$OutDir = 'build\restore\g1',
    [switch]$SkipTests
)
# PROJECT RESTORE G0/G1 on the owner's Windows host. Read-only for the installed app and for Codex:
# it installs nothing, changes no setting, sends no model turn and prints no account e-mail or token.
# Receipts go to build\restore\g1 (ignored by git). Copy the sanitized JSON files you want to share
# into evidence\restore\g1\windows\ and commit them, as described in docs\recovery\PROJECT_RESTORE.md.
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
Set-Location $root
$out = Join-Path $root $OutDir
New-Item -ItemType Directory -Force -Path $out | Out-Null
$summary = [ordered]@{ generated_at = (Get-Date).ToString('o'); host = 'windows' }

# G0: source identity
$summary.git_head = (git rev-parse HEAD).Trim()
$summary.git_branch = (git rev-parse --abbrev-ref HEAD).Trim()
$summary.git_dirty_files = @(git status --short).Count
$summary.source_version = (Get-Content package.json -Raw | ConvertFrom-Json).version

# G0: installed app identity (uninstall registry entries only)
$installed = @()
foreach ($key in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*') {
    Get-ItemProperty $key -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like 'Axx*' } | ForEach-Object {
        $exe = $null
        if ($_.InstallLocation -and (Test-Path -LiteralPath $_.InstallLocation)) {
            $candidate = Get-ChildItem -LiteralPath $_.InstallLocation -Filter '*.exe' -ErrorAction SilentlyContinue | Where-Object { $_.Name -notlike 'unins*' } | Select-Object -First 1
            if ($candidate) { $exe = [ordered]@{ name = $candidate.Name; sha256 = (Get-FileHash -LiteralPath $candidate.FullName -Algorithm SHA256).Hash.ToLower() } }
        }
        $installed += [ordered]@{ name = $_.DisplayName; version = $_.DisplayVersion; exe = $exe }
    }
}
$summary.installed_apps = $installed

# G1: every Codex executable the app or the shell could pick
$candidates = New-Object System.Collections.Generic.List[string]
if ($env:AXX_CODEX_PATH) { $candidates.Add($env:AXX_CODEX_PATH) }
foreach ($base in @($env:APPDATA, (Join-Path $HOME 'AppData\Roaming')) | Select-Object -Unique) {
    if (-not $base) { continue }
    Get-ChildItem -Path (Join-Path $base 'npm\node_modules\@openai\codex\node_modules\@openai') -Directory -Filter 'codex-win32-*' -ErrorAction SilentlyContinue |
        ForEach-Object { Get-ChildItem -Path (Join-Path $_.FullName 'vendor\*\bin\codex.exe') -ErrorAction SilentlyContinue } |
        ForEach-Object { $candidates.Add($_.FullName) }
}
$onPath = Get-Command codex -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }
$summary.codex_on_path = @($onPath)
$codex = @()
foreach ($path in ($candidates | Select-Object -Unique)) {
    $entry = [ordered]@{ path_kind = $(if ($path -eq $env:AXX_CODEX_PATH) { 'AXX_CODEX_PATH' } else { 'npm-global' }); exists = (Test-Path -LiteralPath $path) }
    if ($entry.exists) {
        $entry.version = (& $path --version 2>$null | Out-String).Trim()
        $name = ($entry.version -replace '[^0-9A-Za-z.\-]', '_')
        $receipt = Join-Path $out "contract-$name.json"
        & $Python -I scripts\restore\check-codex-app-server-contract.py --codex $path --output $receipt | Out-Null
        $entry.contract = (Get-Content $receipt -Raw | ConvertFrom-Json).result
    }
    $codex += $entry
}
$summary.codex_candidates = $codex

# G1: the real provider status, with the same discovery the installed app uses
& $Python scripts\restore\axx-connect-transport-smoke.py --output (Join-Path $out 'transport-default-discovery.json') | Out-Null
$transport = Get-Content (Join-Path $out 'transport-default-discovery.json') -Raw | ConvertFrom-Json
$summary.transport = [ordered]@{ result = $transport.result; runtime = $transport.runtime.version; state = $transport.state; authenticated = $transport.authenticated; catalog_state = $transport.catalog_state; catalog_size = $transport.catalog_size; error = $transport.error.code; diagnostic = $transport.diagnostic }

if (-not $SkipTests) {
    & $Python -m pytest backend\connect\tests -q -p no:cacheprovider *> (Join-Path $out 'connect-tests.log')
    $summary.connect_tests = (Get-Content (Join-Path $out 'connect-tests.log') | Select-Object -Last 1)
    node scripts\restore\test-axx-connect-diagnostics.cjs *> (Join-Path $out 'ui-diagnostics.log')
    $summary.ui_diagnostics = (Get-Content (Join-Path $out 'ui-diagnostics.log') | Select-Object -Last 1)
}

$summary | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 (Join-Path $out 'g1-summary.json')
Get-Content (Join-Path $out 'g1-summary.json')
