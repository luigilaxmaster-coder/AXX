param(
    [string]$Python,
    [string]$OutDir = 'build\restore\test-reconcile',
    [int]$Jobs = 2,
    [int]$Timeout = 600
)
# PROJECT RESTORE - test reconciliation on the owner's Windows PC (section 9).
# Runs every Python test file once, one per process, with the same tool used in the cloud
# (scripts\restore\reconcile_tests.py), then reruns the files that did not pass one at a time
# to separate real failures from parallel-run noise. Read-only for the installed app: it installs
# nothing, changes no setting, starts no inference with real quota and never touches Defender,
# SENTINEL or Guardian. Tests that need a native window or Edge skip themselves unless their own
# opt-in variables are set; this script sets none.
#
# Run it from the clean worktree that scripts\restore\opencode-private-update.ps1 -Mode Check pins:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore\run-test-reconcile-windows.ps1
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
Set-Location $root
if (git status --porcelain) { throw 'Worktree is not clean; run this from the pinned worktree.' }

if (-not $Python) {
    # Prefer the locked build environment: it has the pinned dependencies CI and the installer use.
    $locked = Join-Path $root 'build\python-locked-build\Scripts\python.exe'
    if (Test-Path -LiteralPath $locked) { $Python = $locked }
    else { try { $Python = (& py -3.12 -c 'import sys; print(sys.executable)' 2>$null) } catch { } }
}
if (-not $Python) { throw 'No Python 3.12 found. Pass -Python <path>.' }
& $Python -c "import pytest" 2>$null
if ($LASTEXITCODE -ne 0) { throw "pytest is missing in $Python. Use the locked build environment or pass -Python." }

$out = Join-Path $root $OutDir
New-Item -ItemType Directory -Force -Path $out | Out-Null
$first = Join-Path $out 'run.json'
$retry = Join-Path $out 'retry-serial.json'

Write-Host "`n== Full run ($Jobs parallel)" -ForegroundColor Cyan
& $Python scripts\restore\reconcile_tests.py run --jobs $Jobs --timeout $Timeout --output $first
if ($LASTEXITCODE -ne 0) { throw "Full run failed to complete (exit $LASTEXITCODE)" }

Write-Host "`n== Files that did not pass, one at a time" -ForegroundColor Cyan
& $Python scripts\restore\reconcile_tests.py run --jobs 1 --timeout $Timeout --only-failed $first --output $retry
if ($LASTEXITCODE -ne 0) { throw "Serial retry failed to complete (exit $LASTEXITCODE)" }

foreach ($pair in @(@{in = $first; out = 'summary.json'}, @{in = $retry; out = 'summary-retry-serial.json'})) {
    & $Python scripts\restore\reconcile_tests.py summarize $pair.in --overrides docs\recovery\test-reconcile-overrides.json --output (Join-Path $out $pair.out)
}
Write-Host "`nSummaries in $out. Share summary.json and summary-retry-serial.json (no logs, no data) as described in docs\recovery\TEST-RECONCILIATION-20261221.md."
