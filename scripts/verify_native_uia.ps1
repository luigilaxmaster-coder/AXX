param([string]$OutDir = "build\native-uia")
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
Push-Location $projectRoot
try {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
    $absOut = (Resolve-Path $OutDir).Path
    $isoRoot = Join-Path $projectRoot "build\isolated-native-qa"
    $isoLocal = Join-Path $isoRoot "localappdata"
    $isoApp = Join-Path $isoRoot "appdata"
    $isoWv2 = Join-Path $isoRoot "webview2"
    Remove-Item -Recurse -Force $isoRoot -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Path $isoLocal,$isoApp,$isoWv2 -Force | Out-Null

    $env:LOCALAPPDATA = $isoLocal
    $env:APPDATA = $isoApp
    $env:WEBVIEW2_USER_DATA_FOLDER = $isoWv2

    $exe = (Resolve-Path "build\tauri-target\release\Axx.exe").Path
    $proc = Start-Process -FilePath $exe -PassThru
    $rtPath = Join-Path $isoLocal "Axx\logs\native-runtime.json"
    $rt = $null
    $t0 = Get-Date

    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing

    $uia = @{ windowFound = $false; windows = @(); childCount = 0; sampleControls = @(); errors = @() }
    try {
        $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ProcessIdProperty, [int]$proc.Id)
        for ($i = 0; $i -lt 70; $i++) {
            Start-Sleep -Milliseconds 300
            $proc.Refresh()
            if (Test-Path $rtPath) {
                try {
                    $tmp = Get-Content $rtPath -Raw | ConvertFrom-Json
                    if ($tmp.backendReady) { $rt = $tmp }
                } catch {}
            }
            $wins = $null
            try { $wins = [System.Windows.Automation.AutomationElement]::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $cond) } catch {}
            if ($rt -and $wins -and $wins.Count -gt 0) {
                Start-Sleep -Milliseconds 800
                break
            }
        }
        $elapsedMs = [math]::Round(((Get-Date) - $t0).TotalMilliseconds, 1)
        $wins = [System.Windows.Automation.AutomationElement]::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)
        $uia.windowFound = ($wins.Count -gt 0)
        $capturedShot = $false

        for ($w = 0; $w -lt $wins.Count; $w++) {
            try {
                $win = $wins.Item($w)
                $r = $win.Current.BoundingRectangle
                $rw = if ([double]::IsInfinity($r.Width) -or [double]::IsNaN($r.Width)) { 0 } else { [int]$r.Width }
                $rh = if ([double]::IsInfinity($r.Height) -or [double]::IsNaN($r.Height)) { 0 } else { [int]$r.Height }
                $rx = if ([double]::IsInfinity($r.X) -or [double]::IsNaN($r.X)) { 0 } else { [int]$r.X }
                $ry = if ([double]::IsInfinity($r.Y) -or [double]::IsNaN($r.Y)) { 0 } else { [int]$r.Y }
                $desc = $win.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
                $uia.childCount += $desc.Count
                $uia.windows += @{
                    name = $win.Current.Name
                    className = $win.Current.ClassName
                    frameworkId = $win.Current.FrameworkId
                    descendants = $desc.Count
                    bounds = @{ x=$rx; y=$ry; w=$rw; h=$rh }
                }
                if ($uia.sampleControls.Count -eq 0) {
                    for ($j = 0; $j -lt [math]::Min(25, $desc.Count); $j++) {
                        try {
                            $c = $desc.Item($j).Current
                            $uia.sampleControls += @{ type=$c.ControlType.ProgrammaticName; name=$c.Name; className=$c.ClassName }
                        } catch {}
                    }
                }
                if (-not $capturedShot -and $rw -ge 64 -and $rh -ge 64 -and $rw -le 4096 -and $rh -le 4096) {
                    $bmp = New-Object System.Drawing.Bitmap($rw, $rh)
                    $g = [System.Drawing.Graphics]::FromImage($bmp)
                    $g.CopyFromScreen([Math]::Max(0, $rx), [Math]::Max(0, $ry), 0, 0, $bmp.Size)
                    $bmp.Save((Join-Path $absOut "axx-window.png"), [System.Drawing.Imaging.ImageFormat]::Png)
                    $g.Dispose(); $bmp.Dispose()
                    $capturedShot = $true
                }
            } catch {
                $uia.errors += $_.Exception.Message
            }
        }

        $proc.Refresh()
        $rssMb = [math]::Round($proc.WorkingSet64 / 1MB, 2)
        $descendantsPids = @($proc.Id) + @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.ParentProcessId -eq $proc.Id } | ForEach-Object { [int]$_.ProcessId })
        $consoleWindows = 0
        try {
            $conCond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, "ConsoleWindowClass")
            $conWins = [System.Windows.Automation.AutomationElement]::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $conCond)
            for ($ci = 0; $ci -lt $conWins.Count; $ci++) {
                if ($descendantsPids -contains [int]$conWins.Item($ci).Current.ProcessId) {
                    $consoleWindows++
                }
            }
        } catch {}
        $summary = @{
            executable = $exe
            startupMs = $elapsedMs
            pid = $proc.Id
            childPids = $descendantsPids
            consoleWindowCount = $consoleWindows
            rssMb = $rssMb
            handleCount = $proc.HandleCount
            runtime = $rt
            uia = $uia
            screenshotSaved = $capturedShot
        }
        $summary | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $absOut "native-uia-report.json") -Encoding UTF8
        $summary | ConvertTo-Json -Depth 6
    } finally {
        $ErrorActionPreference = 'Continue'
        if ($proc -and -not $proc.HasExited) {
            & taskkill /F /T /PID $proc.Id 2>&1 | Out-Null
        }
    }
} finally {
    Pop-Location
}
