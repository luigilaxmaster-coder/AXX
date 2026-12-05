$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

# Pre-compile native interop and load UIA assemblies ONCE per resident worker.
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; using System.Text; public static class AxxUiNative { [DllImport("kernel32.dll")] public static extern ulong GetTickCount64(); [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context); [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out Rect rect); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextLengthW(IntPtr hwnd); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr hwnd, StringBuilder text, int count); [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; } }'
if ([AxxUiNative]::SetThreadDpiAwarenessContext([IntPtr]::new(-4)) -eq [IntPtr]::Zero) {
    throw 'No se pudo establecer geometría física en el worker UIA residente.'
}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class AxxWindowCapture { [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags); [DllImport("user32.dll")] public static extern IntPtr GetWindowDpiAwarenessContext(IntPtr hwnd); }'

function Get-BoundedNativeTitle([IntPtr]$hwnd) {
    $length = [AxxUiNative]::GetWindowTextLengthW($hwnd)
    if ($length -lt 0 -or $length -gt 2048) { throw 'Título nativo fuera del límite.' }
    $buffer = [Text.StringBuilder]::new($length + 1)
    $copied = [AxxUiNative]::GetWindowTextW($hwnd, $buffer, $length + 1)
    if ($copied -ne $length -or [AxxUiNative]::GetWindowTextLengthW($hwnd) -ne $copied) { throw 'El título nativo cambió durante la lectura.' }
    return $buffer.ToString()
}

function Get-AuthorizedWindowCapture([IntPtr]$hwnd, [string]$processStarted) {
    $rect = [AxxUiNative+Rect]::new()
    if (-not [AxxUiNative]::GetWindowRect($hwnd, [ref]$rect)) { throw 'Geometría de captura no disponible.' }
    $physical = @{x=$rect.Left; y=$rect.Top; width=$rect.Right-$rect.Left; height=$rect.Bottom-$rect.Top}
    $previousDpi = [AxxUiNative]::SetThreadDpiAwarenessContext([AxxWindowCapture]::GetWindowDpiAwarenessContext($hwnd))
    if ($previousDpi -eq [IntPtr]::Zero) { throw 'Contexto DPI de captura no disponible.' }
    try {
        if (-not [AxxUiNative]::GetWindowRect($hwnd, [ref]$rect)) { throw 'Geometría de aplicación no disponible.' }
        $width = $rect.Right - $rect.Left; $height = $rect.Bottom - $rect.Top
        if ($width -le 0 -or $height -le 0 -or [long]$width * $height -gt 34000000) { throw 'Tamaño de captura no permitido.' }
        $bitmap = [Drawing.Bitmap]::new($width, $height)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $small = $null
        $memory = [IO.MemoryStream]::new()
        try {
            $dc = $graphics.GetHdc()
            try { if (-not [AxxWindowCapture]::PrintWindow($hwnd, $dc, 2)) { throw 'La aplicación no admite captura de ventana.' } }
            finally { $graphics.ReleaseHdc($dc) }
            $scale = [Math]::Min(1, [Math]::Min(1280.0 / $width, 1280.0 / $height))
            $small = [Drawing.Bitmap]::new($bitmap, [int][Math]::Round($width * $scale), [int][Math]::Round($height * $scale))
            $small.Save($memory, [Drawing.Imaging.ImageFormat]::Jpeg)
            if ($memory.Length -gt 350000) { throw 'La imagen excede el límite de envío.' }
            return @{success=$true; process_started=$processStarted; window_bounds=$physical; jpeg=[Convert]::ToBase64String($memory.ToArray())}
        } finally {
            if ($small) { $small.Dispose() }
            $memory.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
        }
    } finally { [void][AxxUiNative]::SetThreadDpiAwarenessContext($previousDpi) }
}

function Convert-BoundedCoord([double]$value) {
    if ([double]::IsNaN($value) -or [double]::IsInfinity($value)) { return 0 }
    return [int][Math]::Round([Math]::Max(-1000000, [Math]::Min(1000000, $value)))
}

function Get-ControlToken($element, [long]$windowId, [int]$processId, [string]$processStarted) {
    $runtimeId = $element.GetRuntimeId()
    $identity = "$windowId`:$processId`:$processStarted`:$($runtimeId -join ',')"
    $bytes = [System.Text.UTF8Encoding]::new($false).GetBytes($identity)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Handle-ReadContent($request) {
    $uiaTimer = [Diagnostics.Stopwatch]::StartNew()
    $hwnd = [IntPtr]::new([long]$request.window_id)
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if ($null -eq $root -or $root.Current.ProcessId -ne [int]$request.pid) {
        throw 'La ventana observada ya no existe o pertenece a otro proceso.'
    }
    $processStarted = [Diagnostics.Process]::GetProcessById([int]$request.pid).StartTime.ToFileTimeUtc().ToString()
    if ($request.expected_process_started -and $request.expected_process_started -cne $processStarted) {
        throw 'Cambió la instancia del proceso observado.'
    }
    $nativeTitle = Get-BoundedNativeTitle $hwnd
    if ($request.expected_native_title -and $nativeTitle -cne $request.expected_native_title) {
        throw 'Cambió el título antes de leer.'
    }

    $maxNodes = if ($request.max_nodes -gt 0 -and $request.max_nodes -le 250) { [int]$request.max_nodes } else { 120 }
    $controls = [System.Collections.Generic.List[object]]::new()
    $texts = [System.Collections.Generic.List[string]]::new()
    $queue = [System.Collections.Generic.Queue[object]]::new()
    $queue.Enqueue($root)
    $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
    $truncated = $false

    while ($queue.Count -gt 0 -and $controls.Count -lt $maxNodes) {
        $el = $queue.Dequeue()
        try {
            $cur = $el.Current
            $rect = $cur.BoundingRectangle
            $name = if ($cur.Name) { [string]$cur.Name } else { '' }
            if ($name.Length -gt 240) { $name = $name.Substring(0, 240) }
            $ctype = if ($cur.ControlType) { ($cur.ControlType.ProgrammaticName -replace '^ControlType\.', '') } else { 'Custom' }
            $controls.Add(@{
                control_id = (Get-ControlToken $el ([long]$request.window_id) ([int]$request.pid) $processStarted)
                name = $name
                control_type = $ctype
                automation_id = [string]$cur.AutomationId
                enabled = [bool]$cur.IsEnabled
                offscreen = [bool]$cur.IsOffscreen
                bounds = @{
                    x = (Convert-BoundedCoord $rect.X)
                    y = (Convert-BoundedCoord $rect.Y)
                    width = (Convert-BoundedCoord $rect.Width)
                    height = (Convert-BoundedCoord $rect.Height)
                }
            })
            if ($name -and $texts.Count -lt 80) { $texts.Add($name) }
            $child = $walker.GetFirstChild($el)
            while ($null -ne $child) {
                if ($controls.Count + $queue.Count -ge $maxNodes) { $truncated = $true; break }
                $queue.Enqueue($child)
                $child = $walker.GetNextSibling($child)
            }
        } catch { continue }
    }
    $uiaMs = [Math]::Round($uiaTimer.Elapsed.TotalMilliseconds, 3)

    $answer = [ordered]@{
        success = $true
        window_id = [long]$request.window_id
        pid = [int]$request.pid
        window_title = $nativeTitle
        process_started = $processStarted
        controls = @($controls)
        text_fragments = @($texts)
        truncated = $truncated
        worker_reused = $true
        worker_timings_ms = [ordered]@{ uia_tree_ms = $uiaMs }
    }

    if ($request.include_capture -eq $true) {
        $capTimer = [Diagnostics.Stopwatch]::StartNew()
        $answer['native_capture'] = Get-AuthorizedWindowCapture $hwnd $processStarted
        $answer['worker_timings_ms']['native_capture_ms'] = [Math]::Round($capTimer.Elapsed.TotalMilliseconds, 3)
    }
    return $answer
}

# Signal ready
[Console]::Out.WriteLine('{"ready":true}')
[Console]::Out.Flush()

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $line = $line.Trim()
    if (-not $line) { continue }
    try {
        $req = $line | ConvertFrom-Json -ErrorAction Stop
        if ($req.operation -eq 'ping') {
            [Console]::Out.WriteLine('{"success":true,"pong":true}')
        } elseif ($req.operation -eq 'capture') {
            $hwnd = [IntPtr]::new([long]$req.window_id)
            $ps = [Diagnostics.Process]::GetProcessById([int]$req.pid).StartTime.ToFileTimeUtc().ToString()
            $cap = Get-AuthorizedWindowCapture $hwnd $ps
            $cap['worker_reused'] = $true
            [Console]::Out.WriteLine(($cap | ConvertTo-Json -Depth 6 -Compress))
        } elseif ($req.operation -eq 'read_content') {
            $res = Handle-ReadContent $req
            [Console]::Out.WriteLine(($res | ConvertTo-Json -Depth 8 -Compress))
        } else {
            throw "Operación no soportada en worker residente: $($req.operation)"
        }
    } catch {
        [Console]::Out.WriteLine((@{success=$false; error=$_.Exception.Message; effect_started=$false} | ConvertTo-Json -Compress))
    }
    [Console]::Out.Flush()
}
