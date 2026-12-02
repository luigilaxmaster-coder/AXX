<#
.SYNOPSIS
  Manage AXX Engineering Supervisor in the interactive Windows user session
  (least privilege, no administrator rights required, never a hidden service).
#>
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('install', 'start', 'status', 'stop', 'uninstall')]
    [string]$Action,
    [string]$TaskName = 'AXX-Engineering-Supervisor'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$script = Join-Path $PSScriptRoot 'axx-supervisor.py'
$python = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = (Get-Command python.exe).Source }
$dbPath = Join-Path $env:LOCALAPPDATA 'Axx\evolution3\infinity_supervisor.db'
$stopFile = [IO.Path]::ChangeExtension($dbPath, '.stop')

switch ($Action) {
    'install' {
        $act = New-ScheduledTaskAction -Execute $python -Argument "`"$script`" run-daemon --interval-seconds 60" -WorkingDirectory $root
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 2)
        $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $act -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
        Write-Output "INSTALLED_TASK=$TaskName (LogonType=Interactive, RunLevel=Limited)"
    }
    'start' {
        if (Test-Path $stopFile) { Remove-Item -LiteralPath $stopFile -Force }
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Start-ScheduledTask -TaskName $TaskName
            Write-Output "STARTED_SCHEDULED_TASK=$TaskName"
        } else {
            $p = Start-Process -FilePath $python -ArgumentList "`"$script`"","run-daemon","--interval-seconds","60" -WorkingDirectory $root -WindowStyle Hidden -PassThru
            Write-Output "STARTED_DIRECT_PID=$($p.Id)"
        }
    }
    'status' {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($task) { Write-Output "TASK_STATE=$($task.State)" } else { Write-Output "TASK_STATE=NOT_INSTALLED" }
        $procs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'axx-supervisor\.py' }
        if ($procs) { $procs | Select-Object ProcessId, Name, CreationDate | Format-Table -AutoSize } else { Write-Output "RUNNING_PROCS=NONE" }
    }
    'stop' {
        New-Item -ItemType File -Path $stopFile -Force | Out-Null
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        }
        Write-Output "STOP_SIGNALLED=$stopFile"
    }
    'uninstall' {
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Output "UNINSTALLED_TASK=$TaskName"
        } else {
            Write-Output "TASK_NOT_INSTALLED=$TaskName"
        }
    }
}
