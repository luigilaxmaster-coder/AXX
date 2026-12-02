param(
    [string]$Worktree = "C:\Users\luigi\.codex\worktrees\axx-omnis\axx2",
    [string]$CandidateExe = "C:\Users\luigi\.codex\worktrees\axx-omnis\axx2\build\omnis\increment-09\portable-0.23.16\Axx.exe",
    [string]$OutputDir = "C:\Users\luigi\.codex\worktrees\axx-omnis\axx2\build\omnis\increment-09"
)

$ErrorActionPreference = "Continue"
$env:NO_PROXY = "127.0.0.1,localhost"
$log = Join-Path $OutputDir "stage-de-chain.log"
"=== STAGE D (30m) + STAGE E (2h) CHAIN STARTED $(Get-Date -Format o) ===" | Out-File -FilePath $log -Append -Encoding utf8

# Stop any lingering Axx process so the single-instance mutex is free for 0.23.16 candidate testing
# (installed 0.23.15 files on disk are NEVER modified)
Get-Process -Name "Axx" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3

Remove-Item (Join-Path $OutputDir "stage-d-1800s-telemetry.jsonl") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $OutputDir "stage-d-1800s-probes.jsonl") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $OutputDir "stage-d-1800s-receipt.json") -ErrorAction SilentlyContinue

"--- Launching Stage D (1800s) on $CandidateExe ---" | Out-File -FilePath $log -Append -Encoding utf8
& python "$Worktree\scripts\run-omnis-stage-de.py" `
    --stage D `
    --duration-seconds 1800 `
    --sample-interval 10 `
    --probe-interval 300 `
    --candidate-exe "$CandidateExe" `
    --output-dir "$OutputDir" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8

$dExit = $LASTEXITCODE
"--- Stage D exited with code $dExit at $(Get-Date -Format o) ---" | Out-File -FilePath $log -Append -Encoding utf8

if ($dExit -eq 0) {
    Start-Sleep -Seconds 5
    "--- Launching Stage E (7200s) on $CandidateExe ---" | Out-File -FilePath $log -Append -Encoding utf8
    & python "$Worktree\scripts\run-omnis-stage-de.py" `
        --stage E `
        --duration-seconds 7200 `
        --sample-interval 10 `
        --probe-interval 600 `
        --candidate-exe "$CandidateExe" `
        --output-dir "$OutputDir" 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    $eExit = $LASTEXITCODE
    "--- Stage E exited with code $eExit at $(Get-Date -Format o) ---" | Out-File -FilePath $log -Append -Encoding utf8
} else {
    "--- Stage E skipped because Stage D did not pass (exit=$dExit) ---" | Out-File -FilePath $log -Append -Encoding utf8
}
"=== CHAIN COMPLETED $(Get-Date -Format o) ===" | Out-File -FilePath $log -Append -Encoding utf8
