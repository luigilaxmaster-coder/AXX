[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$OutputDirectory
)
# Read-only investigation. Never launches samples or changes Defender settings.
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $SourceRoot).Path
$output = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $output) { throw 'Choose a new evidence directory to preserve earlier evidence.' }
New-Item -ItemType Directory -Path $output | Out-Null
$errors = [Collections.Generic.List[object]]::new()
function Save-IncidentJson([string]$Name, [scriptblock]$Read) {
    try {
        $value = & $Read
        ConvertTo-Json -InputObject $value -Depth 12 | Set-Content -LiteralPath (Join-Path $output $Name) -Encoding utf8
    } catch {
        $errors.Add(@{component=$Name;error=$_.Exception.Message})
    }
}
Save-IncidentJson 'defender-status.json' {
    Get-MpComputerStatus | Select-Object AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,
        IsTamperProtected,AntivirusSignatureVersion,AntivirusSignatureLastUpdated,
        AMEngineVersion,AMProductVersion,QuickScanStartTime,QuickScanEndTime,FullScanEndTime
}
Save-IncidentJson 'defender-threats.json' {
    @(Get-MpThreat | Select-Object ThreatID,ThreatName,IsActive,DidThreatExecute,SeverityID,CategoryID)
}
Save-IncidentJson 'defender-detections.json' {
    @(Get-MpThreatDetection | Select-Object DetectionID,ThreatID,InitialDetectionTime,
        LastThreatStatusChangeTime,ActionSuccess,ThreatStatusID,CurrentThreatExecutionStatusID,
        ProcessName,Resources,RemediationTime)
}
Save-IncidentJson 'defender-events.json' {
    @(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Windows Defender/Operational';
        Id=1116,1117,1118,1119,5007;StartTime=(Get-Date).AddDays(-3)} -MaxEvents 300 |
        ForEach-Object { @{id=$_.Id;time=$_.TimeCreated;record=$_.RecordId;xml=$_.ToXml()} })
}
Save-IncidentJson 'processes.json' {
    @(Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,ExecutablePath,CreationDate)
}
Save-IncidentJson 'connections.json' {
    @(Get-NetTCPConnection -State Established | Select-Object OwningProcess,LocalAddress,LocalPort,RemoteAddress,RemotePort)
}
Save-IncidentJson 'source.json' {
    $head = & git -C $source rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read source revision.' }
    @{head=$head;status=@(& git -C $source status --short);worktrees=@(& git -C $source worktree list --porcelain)}
}
Save-IncidentJson 'build-receipts.json' {
    @(Get-ChildItem -LiteralPath (Join-Path $source 'build') -Filter 'release-*' -Directory |
        ForEach-Object {
            $path = Join-Path $_.FullName 'build-result.json'
            if (Test-Path -LiteralPath $path) {
                $receipt = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
                @{path=$path;sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash;receipt=$receipt}
            }
        })
}
Save-IncidentJson 'file-identities.json' {
    $paths = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($name in @('Axx.exe','Axx-runtime.exe','resources/axx-backend.exe','resources/axx-dictation-asr.exe')) {
        [void]$paths.Add((Join-Path (Join-Path $env:LOCALAPPDATA 'Programs/Axx') $name))
    }
    foreach ($name in @('Axx.exe','axx-backend.exe','axx-dictation-asr.exe')) {
        [void]$paths.Add((Join-Path (Join-Path $source 'src-tauri/target/release') $name))
    }
    foreach ($name in @('cargo','rustc','python','node','npm')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command -and $command.Source) { [void]$paths.Add($command.Source) }
    }
    @($paths | Sort-Object | ForEach-Object {
        $path = $_
        try {
            $file = Get-Item -LiteralPath $path
            $sig = Get-AuthenticodeSignature -LiteralPath $path
            @{path=$path;size=$file.Length;sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash;
              signature=[string]$sig.Status;signer=$sig.SignerCertificate.Subject;
              timestamp_signer=$sig.TimeStamperCertificate.Subject;state='READ'}
        } catch { @{path=$path;state='UNAVAILABLE';error=$_.Exception.Message} }
    })
}
Save-IncidentJson 'collection.json' {
    @{schema='axx.security.collection.v1';collected_at=[DateTimeOffset]::Now.ToString('o');source=$source;
      scope='local read-only snapshot';errors=@($errors.ToArray());
      microsoft_submission='NOT_SUBMITTED';verdict='UNRESOLVED';
      limitations=@('Snapshot cannot establish prior network activity or binary benignity.',
        'Private evidence may contain local paths and addresses. Review before sharing.')}
}
Get-ChildItem -LiteralPath $output -File | Sort-Object Name | ForEach-Object {
    '{0}  {1}' -f (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash,$_.Name
} | Set-Content -LiteralPath (Join-Path $output 'SHA256SUMS.txt') -Encoding ascii
Write-Output "Saved private evidence to $output"
if ($errors.Count) { Write-Warning "$($errors.Count) components could not be collected. See collection.json." }
