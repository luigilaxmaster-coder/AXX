# Exclusive operation coordination for PowerShell delivery scripts.
# Guard files are opened with FileShare.None so they conflict with the Python
# coordinator's OS-level locks; metadata carries owner/run_id/pid/identity/
# revision/heartbeat/resources.

function Update-AxxCoordinationHeartbeat {
    param([Parameter(Mandatory=$true)]$Lock)
    $now = [double][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    foreach ($meta in $Lock.Metas) {
        $resource = [IO.Path]::GetFileNameWithoutExtension($meta)
        $record = [ordered]@{
            schema = 1; operation = $Lock.Operation; owner = $Lock.Owner; run_id = $Lock.RunId
            pid = $Lock.Identity.pid; identity = $Lock.Identity; revision = $Lock.Revision
            heartbeat = $now; acquired_at = $Lock.AcquiredAt; ttl_seconds = $Lock.TtlSeconds
            expires_at = $now + $Lock.TtlSeconds; resources = $Lock.Resources
            resource = $resource; root = $Lock.Root
        }
        $tmp = "$meta.$PID.tmp"
        $record | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $tmp -Encoding UTF8
        Move-Item -LiteralPath $tmp -Destination $meta -Force
    }
}

function Enter-AxxCoordination {
    param(
        [Parameter(Mandatory=$true)][string]$Root,
        [Parameter(Mandatory=$true)][ValidateSet('build','install','acceptance','recording','publish')][string]$Operation,
        [int]$TtlSeconds = 300
    )
    $map = @{
        build = @('delivery'); publish = @('delivery','release');
        install = @('installed-app','runtime'); acceptance = @('runtime'); recording = @('runtime')
    }
    $resources = $map[$Operation]
    $dir = Join-Path $Root 'build\coordination\resources'
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $owner = if ($env:AXX_COORDINATION_OWNER) { $env:AXX_COORDINATION_OWNER } else { "$env:USERNAME@$env:COMPUTERNAME" }
    $runId = [guid]::NewGuid().ToString('N')
    $revision = (& git -C $Root rev-parse HEAD 2>$null)
    if (-not $revision) { $revision = 'unknown' }
    $proc = Get-Process -Id $PID
    $start = [DateTimeOffset]$proc.StartTime
    $identity = [ordered]@{
        pid = $PID; name = $proc.ProcessName; exe = $proc.Path;
        cmdline_sha256 = $null; create_time = $start.ToUnixTimeSeconds()
    }
    $streams = @(); $metas = @()
    try {
        foreach ($resource in $resources) {
            $guardPath = Join-Path $dir ($resource + '.guard')
            try {
                $stream = [IO.File]::Open($guardPath, 'OpenOrCreate', 'ReadWrite', 'None')
            } catch {
                throw "Coordination resource '$resource' is held or unavailable: $($_.Exception.Message)"
            }
            $streams += $stream
        }
        foreach ($resource in $resources) { $metas += (Join-Path $dir ($resource + '.json')) }
        $lock = [pscustomobject]@{
            Root = $Root; Operation = $Operation; Resources = $resources; Directory = $dir
            Owner = $owner; RunId = $runId; Revision = $revision; Identity = $identity
            TtlSeconds = $TtlSeconds; Streams = $streams; Metas = $metas
            AcquiredAt = [double][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        }
        Update-AxxCoordinationHeartbeat -Lock $lock
        return $lock
    } catch {
        foreach ($stream in $streams) { try { $stream.Dispose() } catch {} }
        throw
    }
}

function Exit-AxxCoordination {
    param($Lock)
    if ($null -eq $Lock) { return }
    foreach ($meta in $Lock.Metas) {
        if (Test-Path -LiteralPath $meta) {
            $record = Get-Content -LiteralPath $meta -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json
            if ($record -and $record.run_id -eq $Lock.RunId) {
                Remove-Item -LiteralPath $meta -Force -ErrorAction SilentlyContinue
            }
        }
    }
    foreach ($stream in $Lock.Streams) { try { $stream.Dispose() } catch {} }
}
