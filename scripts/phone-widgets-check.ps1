# Installs the debug Axx Mobile build on a USB-connected phone, runs the on-device widget tests and pulls the widget previews.
# It never taps the screen, never pairs, never sends chat or input to the PC, and keeps the app's data (install -r).
# Prerequisite: build first (see docs/mobile/WIDGETS-20261129.md): gradlew --offline :app:assembleDebug :app:assembleDebugAndroidTest
param(
    [string]$Serial = '',
    [string]$Output = 'build/phone-widget-previews'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$adb = Join-Path $sdk 'platform-tools\adb.exe'
if (-not (Test-Path $adb)) { $adb = (Get-Command adb -ErrorAction Stop).Source }
$app = Join-Path $root 'mobile\android\app\build\outputs\apk\debug\app-debug.apk'
$tests = Join-Path $root 'mobile\android\app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk'
foreach ($apk in $app, $tests) { if (-not (Test-Path $apk)) { throw "Falta $apk. Compila primero." } }
$target = if ($Serial) { @('-s', $Serial) } else { @() }
$devices = & $adb devices | Select-String "`tdevice$"
if (-not $devices) { throw 'No hay ningún teléfono autorizado por USB. Conéctalo, activa la depuración USB y acepta la huella.' }
if (-not $Serial -and @($devices).Count -gt 1) { throw 'Hay varios dispositivos; pasa -Serial.' }
& $adb @target install -r $app
& $adb @target install -r -t $tests
& $adb @target shell am instrument -w com.axx.mobile.test/androidx.test.runner.AndroidJUnitRunner
$out = Join-Path $root $Output
New-Item -ItemType Directory -Force $out | Out-Null
& $adb @target pull /sdcard/Android/data/com.axx.mobile/files/previews/. $out
Write-Host "Vistas previas en $out"
