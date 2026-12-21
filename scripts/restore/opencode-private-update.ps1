param(
    [ValidateSet('Check', 'Install', 'Rollback')][string]$Mode = 'Check',
    [string]$Branch = 'claude/axx-project-restore-u6yrr5',
    [string]$ExpectedCommit,
    [string]$Repo = (Join-Path $HOME 'Desktop\axx2'),
    [string]$Worktree = (Join-Path $HOME 'Desktop\axx-restore-build'),
    [switch]$RestoreData,
    [switch]$WithInference,
    [switch]$WithSuites,
    [switch]$PublishEvidence
)
# PROJECT RESTORE - private update handoff for OpenCode/Codex on the owner's PC.
# Wraps scripts\actualizar-mi-pc.ps1 (build, backup, install, verify, program rollback) and adds:
# exact-commit pinning, a clean dedicated worktree, pre/post read-only diagnostics, automatic
# program rollback when installation fails, optional data rollback, and an evidence bundle.
# It never publishes a release, never uploads an installer, never elevates and never changes
# Defender, SENTINEL or Guardian. Real inference (quota) runs only with -WithInference.
# -WithSuites runs the Acts/Spaces/LIVE/Connect/inference suites and Node contracts on Windows
# (no model calls) and records counts and failing test ids only.
#
#   Check     fetch + pin + clean worktree + requirements and Defender preflight (no build)
#   Install   Check, baseline diagnostics, build/backup/install/verify, post diagnostics
#   Rollback  restore the previous program; with -RestoreData also the backed-up data folders
$ErrorActionPreference = 'Stop'
function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Must([string]$what, [scriptblock]$cmd) { & $cmd; if ($LASTEXITCODE -ne 0) { throw "$what (exit $LASTEXITCODE)" } }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$summary = [ordered]@{ schema = 'axx.restore.private-update/v1'; mode = $Mode; started_at = (Get-Date).ToString('o'); branch = $Branch }

if ($Mode -eq 'Rollback') {
    if (-not (Test-Path -LiteralPath (Join-Path $Worktree 'scripts\actualizar-mi-pc.ps1'))) { throw "No worktree at $Worktree" }
    Step 'Restoring the previous program'
    Must 'Program rollback failed' { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Worktree 'scripts\actualizar-mi-pc.ps1') -Restaurar }
    if ($RestoreData) {
        # Data is restored only on explicit request: it replaces anything written since the backup.
        $backupRoot = Join-Path $env:LOCALAPPDATA 'Axx-respaldo'
        $latest = Get-ChildItem -LiteralPath $backupRoot -Directory | Sort-Object Name | Select-Object -Last 1
        if (-not $latest) { throw "No backup in $backupRoot" }
        if (@(Get-Process -Name 'Axx', 'axx-backend' -ErrorAction SilentlyContinue).Count) { throw 'Close Axx (tray icon > Salir) first.' }
        foreach ($pair in @(@{from = 'datos-local'; to = (Join-Path $env:LOCALAPPDATA 'Axx')}, @{from = 'datos-roaming'; to = (Join-Path $env:APPDATA 'Axx')}, @{from = 'interfaz'; to = (Join-Path $env:LOCALAPPDATA 'com.axx.desktop')})) {
            $src = Join-Path $latest.FullName $pair.from
            if (-not (Test-Path -LiteralPath $src)) { continue }
            # Keep a copy of the current state before overwriting it, so the rollback is itself reversible.
            $keep = Join-Path $backupRoot ("antes-de-restaurar-$stamp\" + $pair.from)
            if (Test-Path -LiteralPath $pair.to) { & robocopy $pair.to $keep /E /R:1 /W:1 /XJ /NFL /NDL /NP /NJH | Out-Null; if ($LASTEXITCODE -ge 8) { throw "Could not save $($pair.to)" } }
            & robocopy $src $pair.to /E /R:1 /W:1 /XJ /NFL /NDL /NP /NJH | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Could not restore $($pair.to)" }
        }
        $summary.data_restored_from = $latest.Name
    }
    $summary.result = 'ROLLED_BACK'
    $summary | ConvertTo-Json -Depth 5
    return
}

Step 'Fetching and pinning the commit'
if (-not (Test-Path -LiteralPath (Join-Path $Repo '.git'))) { throw "No git repository at $Repo" }
Must 'git fetch failed' { git -C $Repo fetch origin $Branch }
$remoteHead = (git -C $Repo rev-parse "origin/$Branch").Trim()
if ($Mode -eq 'Install' -and -not $ExpectedCommit) { throw 'Install needs -ExpectedCommit (the commit named in the PR or handoff).' }
if ($ExpectedCommit -and -not $remoteHead.StartsWith($ExpectedCommit)) { throw "origin/$Branch is $remoteHead, not $ExpectedCommit. Nothing was built." }
$summary.commit = $remoteHead

# A dedicated worktree never touches the owner's own checkouts or uncommitted work.
if (Test-Path -LiteralPath $Worktree) {
    if (git -C $Worktree status --porcelain) { throw "$Worktree has uncommitted changes; move them away first." }
    Must 'checkout failed' { git -C $Worktree checkout --detach $remoteHead }
} else {
    Must 'worktree failed' { git -C $Repo worktree add --detach $Worktree $remoteHead }
}
Set-Location $Worktree
if ((git rev-parse HEAD).Trim() -ne $remoteHead) { throw 'Worktree is not at the pinned commit.' }
if (git status --porcelain) { throw 'Worktree is not clean.' }
$update = Join-Path $Worktree 'scripts\actualizar-mi-pc.ps1'
$summary.update_script = [ordered]@{ sha256 = (Get-FileHash -LiteralPath $update -Algorithm SHA256).Hash.ToLower(); last_commit = (git log -1 --format='%h %s' -- scripts/actualizar-mi-pc.ps1) }

$evidence = Join-Path $Worktree "build\restore\private-update-$stamp"
New-Item -ItemType Directory -Force -Path $evidence | Out-Null

Step 'Requirements and Defender preflight (read-only)'
Must 'Preflight failed' { & powershell -NoProfile -ExecutionPolicy Bypass -File $update -SoloComprobar }
$summary.preflight = 'PASS'
if ($Mode -eq 'Check') { $summary.result = 'CHECKED'; $summary | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 (Join-Path $evidence 'summary.json'); Get-Content (Join-Path $evidence 'summary.json'); return }

$python = $null
try { $python = (& py -3.12 -c 'import sys; print(sys.executable)' 2>$null) } catch { }
if (-not $python) { $python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe' }
Step 'Baseline diagnostics of the installed app (read-only)'
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-g1-windows.ps1 -Python $python -OutDir "build\restore\private-update-$stamp\pre-g1" -SkipTests | Out-Null
& $python scripts\diagnose-functional-runtime.py --output (Join-Path $evidence 'pre-runtime.json') 2>&1 | Out-Null
$summary.pre_runtime = $(if (Test-Path (Join-Path $evidence 'pre-runtime.json')) { 'captured' } else { 'not_available' })

Step 'Build, backup, install and verify'
& powershell -NoProfile -ExecutionPolicy Bypass -File $update
if ($LASTEXITCODE -ne 0) {
    $summary.install = "FAIL (exit $LASTEXITCODE)"
    Step 'Installation failed: restoring the previous program'
    & powershell -NoProfile -ExecutionPolicy Bypass -File $update -Restaurar
    $summary.rollback = $(if ($LASTEXITCODE -eq 0) { 'PROGRAM_RESTORED' } else { "ROLLBACK_FAILED (exit $LASTEXITCODE)" })
    $summary.result = 'FAIL'
} else {
    $summary.install = 'PASS'
    $buildPython = Join-Path $Worktree 'build\python-locked-build\Scripts\python.exe'
    Step 'Post-install diagnostics (read-only)'
    & $buildPython scripts\diagnose-functional-runtime.py --output (Join-Path $evidence 'post-runtime.json') 2>&1 | Out-Null
    & powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-g1-windows.ps1 -Python $buildPython -OutDir "build\restore\private-update-$stamp\post-g1" | Out-Null
    if ($WithSuites) {
        Step 'Recovery suites on Windows (no model calls)'
        & $buildPython scripts\restore\run-windows-suites.py --output (Join-Path $evidence 'suites.json') 2>&1 | Out-Null
        $summary.suites = $(if (Test-Path (Join-Path $evidence 'suites.json')) { (Get-Content (Join-Path $evidence 'suites.json') -Raw | ConvertFrom-Json).verdict } else { 'not_available' })
    }
    if ($WithInference) {
        # Uses provider quota: Ollama Cloud first; AX Connect stays behind its 30 % reserve.
        & $buildPython scripts\verify-recovery-providers.py --config (Join-Path $env:LOCALAPPDATA 'Axx\providers.json') --output (Join-Path $evidence 'providers.json') 2>&1 | Out-Null
    }
    $summary.result = 'INSTALLED'
}
$summary.finished_at = (Get-Date).ToString('o')
$summary | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 (Join-Path $evidence 'summary.json')

if ($PublishEvidence) {
    # Only sanitized JSON summaries leave the PC; logs, installers, data and backups never do.
    Step 'Publishing sanitized evidence to a separate branch'
    $short = $remoteHead.Substring(0, 8)
    $target = Join-Path $Worktree "evidence\restore\windows\$short-$stamp"
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Get-ChildItem -LiteralPath $evidence -Recurse -Filter '*.json' | ForEach-Object {
        $text = Get-Content -LiteralPath $_.FullName -Raw
        if ($text -match '@[A-Za-z0-9-]+\.[A-Za-z]{2,}' -or $text -match '(?i)(token|bearer|api[_-]?key|password)"\s*:\s*"[^"]{8,}') { Write-Warning "Skipped $($_.Name): looks like it holds private data"; return }
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $target ($_.Directory.Name + '-' + $_.Name))
    }
    $evidenceBranch = "opencode/restore-evidence-$short"
    Must 'branch failed' { git switch -c $evidenceBranch }
    Must 'add failed' { git add -- "evidence/restore/windows/$short-$stamp" }
    Must 'commit failed' { git commit -m "evidence(restore): private update $($summary.result) on the owner's PC at $short" }
    Must 'push failed' { git push -u origin $evidenceBranch }
    Write-Host "Evidence pushed to $evidenceBranch. Link it in a comment on PR #12."
}
Get-Content (Join-Path $evidence 'summary.json')
