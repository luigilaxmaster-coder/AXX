# Exercise the production command loop with a fake Cargo; never compile or run AXX.
$ErrorActionPreference = 'Stop'
$parseTokens = $null; $parseErrors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot 'build-windows.ps1'), [ref]$parseTokens, [ref]$parseErrors)
if ($parseErrors.Count) { throw 'Build script syntax is invalid' }
$loop = $ast.Find({ param($node) $node -is [System.Management.Automation.Language.ForEachStatementAst] -and $node.Variable.VariablePath.UserPath -eq 'workerAction' }, $true)
if (-not $loop) { throw 'Production worker command loop not found' }
$production = [ScriptBlock]::Create($loop.Extent.Text)
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('axx-analysis-worker-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temporary | Out-Null
$workerManifest = 'C:\fixture with spaces\Cargo.toml'
$workerBuildTarget = 'C:\fixture with spaces\target'
$evidencePath = $temporary
$script:fakeCargoExit = 0
$script:calls = [Collections.Generic.List[object]]::new()
function cargo { $script:calls.Add([string[]]$args); $global:LASTEXITCODE = $script:fakeCargoExit }
try {
    foreach ($AnalysisBuild in @($true, $false)) {
        $script:calls.Clear(); $steps = @()
        . $production
        $expected = @('build')
        if (-not $AnalysisBuild) { $expected = @('test', 'build') }
        if ($script:calls.Count -ne $expected.Count -or $steps.Count -ne 2) { throw 'Incorrect command/receipt count' }
        for ($i=0; $i -lt $expected.Count; $i++) {
            $call = $script:calls[$i]
            if ($call[0] -ne $expected[$i] -or $call[4] -ne $workerManifest -or $call[6] -ne $workerBuildTarget) { throw 'Incorrect worker action/path arguments' }
        }
        if ($AnalysisBuild -and $steps[0].skipped -ne $true) { throw 'Analysis receipt failed to disclose skipped tests' }
    }
    $AnalysisBuild = $true; $script:fakeCargoExit = 17; $steps = @(); $failed = $false
    try { . $production } catch { if ($_.Exception.Message -match 'worker build or test failed') { $failed = $true } else { throw } }
    if (-not $failed) { throw 'Failed Cargo command did not block the build' }
    'PASS: analysis only compiles; normal mode tests then compiles; failures block'
} finally {
    Remove-Item Function:cargo
    Remove-Item -LiteralPath (Join-Path $temporary 'dictation-worker-build.log') -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $temporary -Force
}
$global:LASTEXITCODE = 0
