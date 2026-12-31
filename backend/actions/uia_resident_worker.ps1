$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

# Load the bundled observer once. Never interpolate request data into source.
$path = Join-Path ([IO.Path]::GetDirectoryName($env:AXX_UIA_RESIDENT_WORKER)) 'uia_worker.ps1'
$reader = [scriptblock]::Create([IO.File]::ReadAllText($path, [Text.Encoding]::UTF8))
$warmup = & $reader -ResidentRequest @{operation='ping'}
if (-not $warmup.pong) { throw 'No se pudo inicializar el lector UIA.' }
[Console]::Out.WriteLine('{"ready":true}')
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    try {
        $request = $line | ConvertFrom-Json -ErrorAction Stop
        if ($null -eq $request -or $request.operation -isnot [string] -or
            $request.operation -cnotin @('ping','capture','read_content','inspect','locate_tabs','find_named','focused_edit')) {
            throw 'Operación no permitida en el lector residente.'
        }
        $response = & $reader -ResidentRequest $request
        [Console]::Out.WriteLine(($response | ConvertTo-Json -Depth 8 -Compress))
    } catch {
        [Console]::Out.WriteLine((@{success=$false;error=$_.Exception.Message;effect_started=$false} | ConvertTo-Json -Compress))
    } finally {
        [Console]::Out.Flush()
        $response = $request = $line = $null
        $Error.Clear()
    }
}
