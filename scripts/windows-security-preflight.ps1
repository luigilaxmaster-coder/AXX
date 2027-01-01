function Assert-AxxDefenderInstallationReady {
    [CmdletBinding()]
    param()
    # Read-only checks. A clear current state does not resolve earlier detections.
    $status = Get-MpComputerStatus -ErrorAction Stop
    if ($status.AMServiceEnabled -ne $true -or $status.AntivirusEnabled -ne $true -or $status.RealTimeProtectionEnabled -ne $true) {
        throw 'Microsoft Defender protection is not active. Installation was not started.'
    }
    $threats = @(Get-MpThreat -ErrorAction Stop)
    $detections = @(Get-MpThreatDetection -ErrorAction Stop)
    $axxResource = '(?i)(?:^|[\\/])(?:Axx(?:-runtime)?\.exe|axx-backend\.exe|axx-dictation-asr\.exe)(?:$|[;\\/])'
    $history = @($detections | Where-Object {
        $_.ThreatID -eq 2147731250 -or @($_.Resources | Where-Object { $_ -match $axxResource }).Count -gt 0
    })
    $detectedIds = @($history | ForEach-Object { $_.ThreatID })
    $relevant = @($threats | Where-Object {
        $_.ThreatID -eq 2147731250 -or $_.ThreatName -eq 'Trojan:Win32/Bearfoos.A!ml' -or
        $_.ThreatID -in $detectedIds -or
        @($_.Resources | Where-Object { $_ -match $axxResource }).Count -gt 0
    })
    $active = @($relevant | Where-Object { $_.IsActive -ne $false })
    if ($active.Count -gt 0) {
        throw 'Microsoft Defender reports an active AXX or Bearfoos threat. Installation was not started. Review docs/security/PRESENCE-INDEPENDENT-SUPPLY-CHAIN.md.'
    }
    # Preserve useful history without treating an old, remediated detection as active.
    return [ordered]@{
        schema = 'axx.defender.install-preflight.v1'
        collected_at = [DateTimeOffset]::UtcNow.ToString('o')
        protection_active = $true
        active_axx_threats = $active.Count
        historical_axx_detections = $history.Count
        antivirus_signature_version = $status.AntivirusSignatureVersion
        signature_updated_at = $status.AntivirusSignatureLastUpdated
        microsoft_review = 'NOT_VERIFIED'
        limitation = 'Current protection and threat state only. This result does not clear a prior detection or establish artifact safety.'
    }
}
