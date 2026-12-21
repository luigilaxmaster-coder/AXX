<#
.SYNOPSIS
Prepara en este PC el paquete para pedir a Microsoft que revise una detección
de AXX. Solo lee: no cambia Defender, SmartScreen, Smart App Control,
SENTINEL ni Guardian; no añade exclusiones; no restaura la cuarentena; no
quita marcas de descarga; no sube nada a Internet.

.DESCRIPTION
Lee el build-result.json de una compilación (por defecto la más reciente de
build\pc-*), verifica cada artefacto contra su recibo, anota firma, metadatos
de versión y marca de descarga, copia las muestras que caben en el límite del
portal (50 MB) y vuelve a comprobar sus hashes después de copiarlas. Añade el
estado de Defender y las detecciones relacionadas con AXX, con rutas, usuario
y nombre del equipo sustituidos.

El envío lo hace el propietario con su propia sesión. Ver
docs/security/ENVIO-MICROSOFT.md.

Salida (por defecto build\microsoft-submission\<versión>-<commit8>\):
  samples\              muestras copiadas (no van a Git)
  SHA256SUMS.txt        hashes de las muestras copiadas
  MANIFEST.json         artefactos, firmas, Defender y detecciones (anonimizado)
  SUBMISSION-TEXT-en.txt texto para el campo de información adicional
  FORM-VALUES-es.txt    valor de cada campo del formulario
  repo-evidence\        lo que se puede devolver al repositorio (sin binarios)

Códigos de salida: 0 PASS (todos los artefactos coinciden con su recibo y
Axx.exe se copió y verificó), 2 PARTIAL (falta, no se lee o no coincide alguno),
1 error. Un archivo que supera el límite del portal solo se anota con su hash.
#>
[CmdletBinding()]
param(
    [string]$BuildResult,
    [string]$OutputDirectory,
    [switch]$IncludeInstalledHost,
    [long]$PortalLimitBytes = 52428800
)
$ErrorActionPreference = 'Stop'

$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$repositoryUrl = 'https://github.com/luigilaxmaster-coder/AXX'
$bearfoosThreatId = 2147731250
$axxResource = '(?i)(?:^|[\\/:_])(?:Axx(?:-runtime)?|axx-backend|axx-dictation-asr|ai-memory)(?:-[0-9.]+)?(?:-[a-z-]+)?\.exe(?:$|[;\\/])'

# Paths and names that identify the owner or the PC are replaced before anything is written.
$redactions = New-Object System.Collections.ArrayList
foreach ($pair in @(
        @($env:LOCALAPPDATA, '%LOCALAPPDATA%'),
        @($env:APPDATA, '%APPDATA%'),
        @($root, '<repo>'),
        @($env:USERPROFILE, '%USERPROFILE%'))) {
    if ($pair[0]) { [void]$redactions.Add(@([regex]::Escape($pair[0].TrimEnd('\')), $pair[1])) }
}
foreach ($pair in @(@($env:COMPUTERNAME, '<pc>'), @($env:USERNAME, '<user>'))) {
    if ($pair[0]) { [void]$redactions.Add(@(('(?<![A-Za-z0-9])' + [regex]::Escape($pair[0]) + '(?![A-Za-z0-9])'), $pair[1])) }
}
function Protect-Text([object]$value) {
    if ($null -eq $value) { return $null }
    $text = [string]$value
    foreach ($rule in $redactions) { $text = [regex]::Replace($text, $rule[0], $rule[1], 'IgnoreCase') }
    return $text
}
function Get-Sha256([string]$path) { return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToUpperInvariant() }
function Get-Role([string]$name) {
    if ($name -like '*-setup.exe') { return 'installer' }
    switch -Regex ($name) {
        '^(?i)Axx\.exe$' { return 'host' }
        '^(?i)axx-backend\.exe$' { return 'backend' }
        '^(?i)axx-dictation-asr\.exe$' { return 'dictation-worker' }
        default { return 'other' }
    }
}
function Get-FileObservation([string]$path, [string]$role, [string]$expectedHash, [object]$expectedBytes) {
    $row = [ordered]@{
        role = $role
        file = [IO.Path]::GetFileName($path)
        location = Protect-Text $path
        receipt_sha256 = if ($expectedHash) { $expectedHash.ToUpperInvariant() } else { $null }
        receipt_bytes = $expectedBytes
        sha256 = $null
        bytes = $null
        matches_receipt = $null
        status = 'OK'
    }
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        # Defender may have removed it. Nothing here restores it.
        $row.status = 'MISSING'
        return $row
    }
    try {
        $item = Get-Item -LiteralPath $path
        $row.bytes = $item.Length
        $row.sha256 = Get-Sha256 $path
    } catch {
        $row.status = 'UNREADABLE'
        $row.error = Protect-Text $_.Exception.Message
        return $row
    }
    if ($row.receipt_sha256) { $row.matches_receipt = ($row.sha256 -eq $row.receipt_sha256) }
    if ($row.matches_receipt -eq $false) { $row.status = 'RECEIPT_MISMATCH' }
    try {
        $signature = Get-AuthenticodeSignature -LiteralPath $path
        $row.authenticode = [ordered]@{
            status = [string]$signature.Status
            signer = if ($signature.SignerCertificate) { Protect-Text $signature.SignerCertificate.Subject } else { $null }
            timestamped = [bool]$signature.TimeStamperCertificate
        }
    } catch { $row.authenticode = [ordered]@{ status = 'UNKNOWN'; error = Protect-Text $_.Exception.Message } }
    try {
        $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($path)
        $row.version_info = [ordered]@{
            CompanyName = $info.CompanyName; ProductName = $info.ProductName; FileDescription = $info.FileDescription
            FileVersion = $info.FileVersion; ProductVersion = $info.ProductVersion
            LegalCopyright = $info.LegalCopyright; OriginalFilename = $info.OriginalFilename
        }
    } catch { $row.version_info = $null }
    # A download mark means SmartScreen would check this copy; a local build normally has none.
    $mark = Get-Item -LiteralPath $path -Stream 'Zone.Identifier' -ErrorAction SilentlyContinue
    $row.has_download_mark = [bool]$mark
    $row.fits_portal_limit = ($row.bytes -le $PortalLimitBytes)
    return $row
}

if (-not $BuildResult) {
    $latest = Get-ChildItem -Path (Join-Path $root 'build') -Directory -Filter 'pc-*' -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName 'build-result.json' } | Where-Object { Test-Path -LiteralPath $_ } |
        ForEach-Object { Get-Item -LiteralPath $_ } | Sort-Object LastWriteTime | Select-Object -Last 1
    if (-not $latest) { throw 'No hay build\pc-*\build-result.json. Compila primero con scripts\actualizar-mi-pc.ps1 o pasa -BuildResult.' }
    $BuildResult = $latest.FullName
}
$BuildResult = (Resolve-Path -LiteralPath $BuildResult).Path
$build = Get-Content -LiteralPath $BuildResult -Raw | ConvertFrom-Json
if (-not $build.artifacts) { throw 'El recibo no tiene artefactos.' }
$version = [string]@($build.artifacts)[0].version
$commit = [string]$build.source_commit
$shortCommit = if ($commit.Length -ge 8) { $commit.Substring(0, 8) } else { 'unknown' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root "build\microsoft-submission\$version-$shortCommit" }
$samplesDirectory = Join-Path $OutputDirectory 'samples'
$repoEvidence = Join-Path $OutputDirectory 'repo-evidence'
foreach ($dir in $OutputDirectory, $samplesDirectory, $repoEvidence) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

Write-Host "Recibo: $(Protect-Text $BuildResult)"
Write-Host "Versión $version, commit $shortCommit. Salida: $(Protect-Text $OutputDirectory)"

$artifacts = New-Object System.Collections.ArrayList
foreach ($artifact in @($build.artifacts)) {
    $path = [string]$artifact.path
    if (-not [IO.Path]::IsPathRooted($path)) { $path = Join-Path $root $path }
    $row = Get-FileObservation $path (Get-Role ([IO.Path]::GetFileName($path))) ([string]$artifact.sha256) $artifact.bytes
    $row.sample = $null
    if ($row.status -eq 'OK' -and $row.role -ne 'installer' -and $row.fits_portal_limit) {
        $sampleName = '{0}-{1}{2}' -f [IO.Path]::GetFileNameWithoutExtension($path), $version, [IO.Path]::GetExtension($path)
        $target = Join-Path $samplesDirectory $sampleName
        try {
            Copy-Item -LiteralPath $path -Destination $target -Force
            $copied = Get-Sha256 $target
            $row.sample = [ordered]@{ file = $sampleName; sha256 = $copied; verified = ($copied -eq $row.sha256) }
            if (-not $row.sample.verified) { $row.status = 'COPY_MISMATCH' }
        } catch {
            # Defender can block the read or the copy. The block is evidence; it is not bypassed.
            $row.status = 'COPY_BLOCKED'
            $row.error = Protect-Text $_.Exception.Message
        }
    } elseif ($row.status -eq 'OK') {
        $row.sample_note = if ($row.role -eq 'installer') { 'Installer is above the portal limit; hash only.' } else { 'Above the portal limit; hash only.' }
    }
    [void]$artifacts.Add($row)
}

$installed = $null
$installedHost = Join-Path $env:LOCALAPPDATA 'Programs\Axx\Axx.exe'
if (Test-Path -LiteralPath $installedHost) {
    $installed = Get-FileObservation $installedHost 'installed-host' $null $null
    $installed.note = 'The installer patches three bytes of Axx.exe (Tauri NSIS bundle marker), so the installed hash differs from the release hash.'
    if ($IncludeInstalledHost -and $installed.status -eq 'OK' -and $installed.fits_portal_limit) {
        $target = Join-Path $samplesDirectory "Axx-$version-installed.exe"
        try {
            Copy-Item -LiteralPath $installedHost -Destination $target -Force
            $copied = Get-Sha256 $target
            $installed.sample = [ordered]@{ file = [IO.Path]::GetFileName($target); sha256 = $copied; verified = ($copied -eq $installed.sha256) }
        } catch { $installed.status = 'COPY_BLOCKED'; $installed.error = Protect-Text $_.Exception.Message }
    }
}

# Defender: read-only observation.
$defender = [ordered]@{}
try {
    $status = Get-MpComputerStatus
    $defender.antivirus_enabled = [bool]$status.AntivirusEnabled
    $defender.realtime_protection = [bool]$status.RealTimeProtectionEnabled
    $defender.engine_version = [string]$status.AMEngineVersion
    $defender.platform_version = [string]$status.AMProductVersion
    $defender.security_intelligence_version = [string]$status.AntivirusSignatureVersion
    $defender.security_intelligence_updated = [string]$status.AntivirusSignatureLastUpdated
} catch { $defender.error = Protect-Text $_.Exception.Message }

$detections = New-Object System.Collections.ArrayList
try {
    $names = @{}
    foreach ($threat in @(Get-MpThreat -ErrorAction Stop)) { if ($threat) { $names[[string]$threat.ThreatID] = [string]$threat.ThreatName } }
    foreach ($d in @(Get-MpThreatDetection -ErrorAction Stop)) {
        if (-not $d) { continue }
        $resources = @($d.Resources | Where-Object { $_ })
        $related = ($d.ThreatID -eq $bearfoosThreatId) -or (@($resources | Where-Object { $_ -match $axxResource }).Count -gt 0)
        if (-not $related) { continue }
        [void]$detections.Add([ordered]@{
                threat_id = $d.ThreatID
                threat_name = $names[[string]$d.ThreatID]
                detected_at = [string]$d.InitialDetectionTime
                status_changed_at = [string]$d.LastThreatStatusChangeTime
                action_success = $d.ActionSuccess
                detection_source_type = $d.DetectionSourceTypeID
                process = Protect-Text $d.ProcessName
                resources = @($resources | ForEach-Object { Protect-Text $_ })
            })
    }
} catch { $defender.detections_error = Protect-Text $_.Exception.Message }
$sortedDetections = @($detections | Sort-Object { $_.detected_at })

# Smart App Control (0 off, 1 on, 2 evaluation). Read only.
$smartAppControl = 'UNKNOWN'
try {
    $state = (Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -Name 'VerifiedAndReputablePolicyState' -ErrorAction Stop).VerifiedAndReputablePolicyState
    $smartAppControl = switch ([int]$state) { 0 { 'OFF' } 1 { 'ON' } 2 { 'EVALUATION' } default { "VALUE_$state" } }
} catch { }

$os = $null
try { $osInfo = Get-CimInstance -ClassName Win32_OperatingSystem; $os = "$($osInfo.Caption) $($osInfo.Version) $($osInfo.OSArchitecture)" } catch { $os = [Environment]::OSVersion.VersionString }

$hostRow = @($artifacts | Where-Object { $_.role -eq 'host' }) | Select-Object -First 1
$copiedSamples = @($artifacts | Where-Object { $_.sample -and $_.sample.verified })
if ($installed -and $installed.Contains('sample') -and $installed.sample.verified) { $copiedSamples += $installed }
$missing = @($artifacts | Where-Object { $_.status -ne 'OK' })
$verdict = if ($hostRow -and $hostRow.sample -and $hostRow.sample.verified -and -not $missing) { 'PASS' } else { 'PARTIAL' }
$latestDetection = if ($sortedDetections.Count) { $sortedDetections[-1] } else { $null }

$manifest = [ordered]@{
    schema = 'axx.microsoft-submission-pack.v1'
    generated_utc = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    verdict = $verdict
    scope = 'Read-only. No Defender, SmartScreen or Smart App Control setting, exclusion, quarantine item or download mark was changed. Nothing was uploaded.'
    microsoft_review = 'NOT_SUBMITTED'
    repository = $repositoryUrl
    source_commit = $commit
    source_tree_clean = $build.source_tree_clean
    analysis_only = $build.analysis_only
    version = $version
    build_result = Protect-Text $BuildResult
    build_result_sha256 = Get-Sha256 $BuildResult
    os = $os
    smart_app_control = $smartAppControl
    portal_limit_bytes = $PortalLimitBytes
    artifacts = $artifacts
    installed_host = $installed
    defender = $defender
    axx_detections = $sortedDetections
}
$manifestPath = Join-Path $OutputDirectory 'MANIFEST.json'
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestPath -Encoding UTF8

$sumLines = @($copiedSamples | ForEach-Object { '{0}  {1}' -f $_.sample.sha256, $_.sample.file } | Sort-Object)
[IO.File]::WriteAllLines((Join-Path $OutputDirectory 'SHA256SUMS.txt'), [string[]]$sumLines, [Text.Encoding]::ASCII)

function Get-ArtifactLine($row) {
    if (-not $row) { return $null }
    if ($row.sha256) { return '{0} {1}, SHA-256 {2}, {3} bytes, Authenticode {4}' -f $row.file, $version, $row.sha256, $row.bytes, $row.authenticode.status }
    return '{0} {1}: {2}' -f $row.file, $version, $row.status
}
$detectionName = if ($latestDetection -and $latestDetection.threat_name) { $latestDetection.threat_name } elseif ($latestDetection) { "ThreatID $($latestDetection.threat_id)" } else { $null }
$detectionSentence = if ($latestDetection) {
    "Microsoft Defender Antivirus detected it as $detectionName (ThreatID $($latestDetection.threat_id)) on $($latestDetection.detected_at)."
} else {
    'No Defender detection of this build is recorded on this PC at the time of writing.'
}
$text = @(
    ('AXX is a Windows desktop assistant that I develop and build from source (Tauri 2 / Rust host, WebView2 interface, NSIS installer, local Python backend packaged with PyInstaller). Source: ' + $repositoryUrl + ', commit ' + $commit + '.'),
    '',
    ($detectionSentence + ' Security intelligence ' + $defender.security_intelligence_version + ', engine ' + $defender.engine_version + ', ' + $os + '.'),
    'Please analyze the attached file and correct the detection if it is wrong. If it is right, please tell me which behavior triggers it so I can remove it. I am not asking for an exclusion.',
    '',
    'Files (unsigned; I do not have a code signing certificate yet):'
) + @($artifacts | ForEach-Object { '- ' + (Get-ArtifactLine $_) })
if ($installed) { $text += '- installed ' + (Get-ArtifactLine $installed) + ' (differs from the release only by the three-byte Tauri NSIS bundle marker)' }
$text += @(
    '',
    'At the user''s request the program sends keyboard and mouse input, identifies windows, captures the screen, uses the microphone for voice commands, runs PowerShell helpers for Windows automation, serves its local backend on 127.0.0.1 only, and starts bundled helper processes. Starting with Windows and phone access through Tailscale are optional and controlled by the user. It installs no Windows service and no scheduled task.'
)
Set-Content -LiteralPath (Join-Path $OutputDirectory 'SUBMISSION-TEXT-en.txt') -Value $text -Encoding UTF8

$primary = if ($hostRow -and $hostRow.sample) { Join-Path $samplesDirectory $hostRow.sample.file } else { '(no disponible: ver MANIFEST.json)' }
$form = @(
    'Valores para https://www.microsoft.com/en-us/wdsi/filesubmission (ver docs/security/ENVIO-MICROSOFT.md)',
    '',
    'Tipo de remitente: Software developer',
    'Producto: Microsoft Defender Antivirus (Windows 10 and Windows 11)',
    'Company name: AXX (proyecto personal de código abierto)',
    ('Archivo: ' + (Protect-Text $primary)),
    ('SHA-256 esperado: ' + $(if ($hostRow -and $hostRow.sample) { $hostRow.sample.sha256 } else { '' })),
    ('Detection name: ' + $(if ($detectionName) { $detectionName } else { '(sin detección registrada: no hay nada que pedir para esta versión)' })),
    ('Definition version: ' + $defender.security_intelligence_version),
    '¿Crees que el archivo contiene malware?: No',
    'Additional information: pegar SUBMISSION-TEXT-en.txt',
    '',
    'Verificación: ' + $verdict + '. Smart App Control: ' + $smartAppControl + '.'
)
Set-Content -LiteralPath (Join-Path $OutputDirectory 'FORM-VALUES-es.txt') -Value $form -Encoding UTF8

foreach ($name in 'MANIFEST.json', 'SHA256SUMS.txt', 'SUBMISSION-TEXT-en.txt') {
    Copy-Item -LiteralPath (Join-Path $OutputDirectory $name) -Destination (Join-Path $repoEvidence $name) -Force
}

Write-Host ''
foreach ($row in $artifacts) { Write-Host ('{0,-17} {1,-16} {2}' -f $row.role, $row.status, $row.sha256) }
if ($installed) { Write-Host ('{0,-17} {1,-16} {2}' -f 'installed-host', $installed.status, $installed.sha256) }
Write-Host "Detecciones de AXX registradas: $($sortedDetections.Count). Smart App Control: $smartAppControl."
Write-Host "Resultado: $verdict. Paquete: $(Protect-Text $OutputDirectory)"
if ($verdict -eq 'PASS') { exit 0 } else { exit 2 }
