param($ResidentRequest = $null)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($null -eq $ResidentRequest) {
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
}
$effectStarted = $false

try {
    if (-not ('AxxUiNative' -as [type])) {
    Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; using System.Text; public static class AxxUiNative { [DllImport("kernel32.dll")] public static extern ulong GetTickCount64(); [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context); [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out Rect rect); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextLengthW(IntPtr hwnd); [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr hwnd, StringBuilder text, int count); [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; } }'
    }
    if ([AxxUiNative]::SetThreadDpiAwarenessContext([IntPtr]::new(-4)) -eq [IntPtr]::Zero) { throw 'No se pudo establecer geometría física en el worker UIA.' }
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    if (-not ('UIAutomationClientsideProviders.UIAutomationClientSideProviders' -as [type])) {
        # Without these, classic Win32 and WinForms controls look like nameless panes that nobody can write to or press.
        $providers = Add-Type -AssemblyName UIAutomationClientsideProviders -PassThru | Select-Object -First 1
        $null = [System.Windows.Automation.AutomationElement]::RootElement  # the client must be initialised before it accepts providers
        [System.Windows.Automation.ClientSettings]::RegisterClientSideProviderAssembly($providers.Assembly.GetName())
    }
    if ($null -ne $ResidentRequest) {
        # Resident processes may only execute the exact same read-only code paths as one-shot workers.
        if ($ResidentRequest.operation -isnot [string] -or $ResidentRequest.operation -cnotin @('ping','read_content','capture','inspect','locate_tabs','find_named','focused_edit')) {
            throw 'Operación no permitida en el lector residente.'
        }
        if ($ResidentRequest.operation -ceq 'ping') { return @{success=$true;pong=$true} }
        $request = $ResidentRequest
    } else {
        $request = [Console]::In.ReadToEnd() | ConvertFrom-Json -ErrorAction Stop
    }
    if ($null -eq $request -or $request.operation -isnot [string] -or $request.operation -cnotin @('clipboard', 'focused_edit', 'capture', 'inspect', 'inspect_browser', 'locate_tabs', 'read_content', 'locate_edit', 'set_value', 'invoke', 'check_value', 'locate_folder', 'scrape_app', 'set_state', 'read_grid', 'read_value', 'find_named', 'press', 'append_text')) {
        throw 'Operación UI Automation desconocida.'
    }
    if ($request.operation -eq 'clipboard') {
        if ($request.max_characters -isnot [int] -or $request.max_characters -lt 1 -or $request.max_characters -gt 100000) { throw 'Límite de portapapeles inválido.' }
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class AxxClipboardRead {
    [DllImport("user32.dll")] static extern bool OpenClipboard(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool CloseClipboard();
    [DllImport("user32.dll")] static extern uint GetClipboardSequenceNumber();
    [DllImport("user32.dll")] static extern bool IsClipboardFormatAvailable(uint format);
    [DllImport("user32.dll")] static extern IntPtr GetClipboardData(uint format);
    [DllImport("kernel32.dll")] static extern UIntPtr GlobalSize(IntPtr handle);
    [DllImport("kernel32.dll")] static extern IntPtr GlobalLock(IntPtr handle);
    [DllImport("kernel32.dll")] static extern bool GlobalUnlock(IntPtr handle);
    public static string Decode(byte[] bytes, int maximum) {
        if (maximum < 1 || maximum > 100000 || bytes == null || bytes.Length < 2 || bytes.Length > (maximum+1)*2 || bytes.Length%2 != 0)
            throw new ArgumentException("El texto del portapapeles supera el límite o no está disponible.");
        for (int i=0; i<bytes.Length; i+=2) if (bytes[i]==0 && bytes[i+1]==0) {
            try { return new UnicodeEncoding(false,false,true).GetString(bytes,0,i); }
            catch (DecoderFallbackException) { throw new ArgumentException("El texto del portapapeles no tiene una codificación válida."); }
        }
        throw new ArgumentException("El texto del portapapeles no tiene un terminador válido.");
    }
    public static object[] Read(int maximum) {
        uint sequence = GetClipboardSequenceNumber();
        if (!OpenClipboard(IntPtr.Zero)) throw new InvalidOperationException("El portapapeles está ocupado; no se leyó su contenido.");
        try {
            string text = null;
            if (IsClipboardFormatAvailable(13)) {
                IntPtr handle = GetClipboardData(13);
                ulong size = handle==IntPtr.Zero ? 0 : GlobalSize(handle).ToUInt64();
                if (size<2 || size>(ulong)(maximum+1)*2 || size%2!=0) throw new ArgumentException("El texto del portapapeles supera el límite o no está disponible.");
                IntPtr pointer = GlobalLock(handle);
                if (pointer==IntPtr.Zero) throw new InvalidOperationException("No se pudo leer el portapapeles.");
                byte[] bytes = new byte[(int)size];
                try { Marshal.Copy(pointer,bytes,0,bytes.Length); }
                finally { GlobalUnlock(handle); }
                text = Decode(bytes,maximum);
            }
            if (GetClipboardSequenceNumber()!=sequence) throw new InvalidOperationException("El portapapeles cambió durante la lectura.");
            return new object[] {sequence,text};
        } finally { CloseClipboard(); }
    }
}
'@
        $snapshot = [AxxClipboardRead]::Read([int]$request.max_characters)
        [Console]::Out.Write((@{success=$true;sequence_number=[long]$snapshot[0];text=$snapshot[1];available=($null -ne $snapshot[1])} | ConvertTo-Json -Compress))
        exit 0
    }
    if ($request.operation -eq 'locate_folder') {
        $shell = New-Object -ComObject Shell.Application
        $found = @()
        foreach ($window in $shell.Windows()) {
            try {
                if ([IO.Path]::GetFileName($window.FullName) -ine 'explorer.exe') { continue }
                $actual = [string]$window.Document.Folder.Self.Path
                if ([IO.Path]::GetFullPath($actual).TrimEnd('\') -ine [IO.Path]::GetFullPath([string]$request.path).TrimEnd('\')) { continue }
                $element = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]::new([long]$window.HWND))
                $found += @{window_id=[long]$window.HWND;pid=$element.Current.ProcessId;path=$actual}
            } catch { continue }
        }
        [Console]::Out.Write((@{success=$true;windows=@($found);verification='shell_folder_observed'} | ConvertTo-Json -Depth 4 -Compress))
        exit 0
    }
    if ($request.window_id -le 0 -or $request.pid -le 0) { throw 'Identidad de ventana inválida.' }

    $hwnd = [IntPtr]::new([long]$request.window_id)
    function Get-BoundedNativeTitle {
        $length = [AxxUiNative]::GetWindowTextLengthW($hwnd)
        if ($length -lt 0 -or $length -gt 2048) { throw 'Título nativo fuera del límite.' }
        $buffer = [Text.StringBuilder]::new($length + 1)
        $copied = [AxxUiNative]::GetWindowTextW($hwnd, $buffer, $length + 1)
        if ($copied -ne $length -or [AxxUiNative]::GetWindowTextLengthW($hwnd) -ne $copied) { throw 'El título nativo cambió durante la lectura.' }
        return $buffer.ToString()
    }
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if ($null -eq $root -or $root.Current.ProcessId -ne [int]$request.pid) {
        throw 'La ventana observada ya no existe o pertenece a otro proceso.'
    }
    $processStarted = [Diagnostics.Process]::GetProcessById([int]$request.pid).StartTime.ToFileTimeUtc().ToString()
    if ($request.expected_process_started -and $request.expected_process_started -cne $processStarted) { throw 'Cambió la instancia del proceso observado.' }

    function Get-AuthorizedWindowCapture {
        Add-Type -AssemblyName System.Drawing
        if (-not ('AxxWindowCapture' -as [type])) {
        Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class AxxWindowCapture { [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags); [DllImport("user32.dll")] public static extern IntPtr GetWindowDpiAwarenessContext(IntPtr hwnd); }'
        }
        $rect=[AxxUiNative+Rect]::new()
        if (-not [AxxUiNative]::GetWindowRect($hwnd,[ref]$rect)) { throw 'Geometría de captura no disponible.' }
        $physical=@{x=$rect.Left;y=$rect.Top;width=$rect.Right-$rect.Left;height=$rect.Bottom-$rect.Top}
        $previousDpi = [AxxUiNative]::SetThreadDpiAwarenessContext([AxxWindowCapture]::GetWindowDpiAwarenessContext($hwnd))
        if ($previousDpi -eq [IntPtr]::Zero) { throw 'Contexto DPI de captura no disponible.' }
        try {
        if (-not [AxxUiNative]::GetWindowRect($hwnd,[ref]$rect)) { throw 'Geometría de aplicación no disponible.' }
        $width=$rect.Right-$rect.Left; $height=$rect.Bottom-$rect.Top
        if ($width -le 0 -or $height -le 0 -or [long]$width*$height -gt 34000000) { throw 'Tamaño de captura no permitido.' }
        $bitmap=[Drawing.Bitmap]::new($width,$height);$graphics=[Drawing.Graphics]::FromImage($bitmap)
        $small=$null;$memory=[IO.MemoryStream]::new()
        try {
            $dc=$graphics.GetHdc()
            try { if (-not [AxxWindowCapture]::PrintWindow($hwnd,$dc,2)) { throw 'La aplicación no admite captura de ventana.' } }
            finally { $graphics.ReleaseHdc($dc) }
            $scale=[Math]::Min(1,[Math]::Min(1280.0/$width,1280.0/$height))
            $small=[Drawing.Bitmap]::new($bitmap,[int][Math]::Round($width*$scale),[int][Math]::Round($height*$scale))
            $small.Save($memory,[Drawing.Imaging.ImageFormat]::Jpeg)
            if ($memory.Length -gt 350000) { throw 'La imagen excede el límite de envío.' }
            $owner = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
            if ($null -eq $owner -or $owner.Current.ProcessId -ne [int]$request.pid -or
                [Diagnostics.Process]::GetProcessById([int]$request.pid).StartTime.ToFileTimeUtc().ToString() -cne $processStarted) {
                throw 'Cambió la ventana o la instancia del proceso durante la captura.'
            }
            return @{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;process_started=$processStarted;window_bounds=$physical;jpeg=[Convert]::ToBase64String($memory.ToArray())}
        } finally { if ($small) {$small.Dispose()};$memory.Dispose();$graphics.Dispose();$bitmap.Dispose() }
        } finally { [void][AxxUiNative]::SetThreadDpiAwarenessContext($previousDpi) }
    }
    if ($request.operation -eq 'capture') {
        if ($null -ne $ResidentRequest) {
            if ($request.expected_process_started -cne $processStarted) { throw 'Instancia de captura no válida.' }
            return Get-AuthorizedWindowCapture
        }
        [Console]::Out.Write(((Get-AuthorizedWindowCapture) | ConvertTo-Json -Compress))
        exit 0
    }

    function Get-ControlToken($element, [long]$windowId, [int]$processId) {
        $runtimeId = $element.GetRuntimeId()
        $identity = "$windowId`:$processId`:$processStarted`:$($runtimeId -join ',')"
        $bytes = [System.Text.UTF8Encoding]::new($false).GetBytes($identity)
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try { return [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant() }
        finally { $sha.Dispose() }
    }

    function Convert-BoundedCoordinate([double]$value) {
        if ([double]::IsNaN($value) -or [double]::IsInfinity($value)) { return 0 }
        return [int][Math]::Round([Math]::Max(-1000000, [Math]::Min(1000000, $value)))
    }

    function Get-SupportedPatterns($element) {
        $patterns = [System.Collections.Generic.List[string]]::new()
        foreach ($pattern in $element.GetSupportedPatterns()) {
            $name = $pattern.ProgrammaticName -replace 'PatternIdentifiers\.Pattern$',''
            if ($name -in @('Invoke','Value','Toggle','SelectionItem','ExpandCollapse','Scroll','Text','RangeValue','Grid','Table','Selection')) { $patterns.Add($name) }
        }
        return @($patterns)
    }

    function Get-PatternState($element, $supported=$null) {
        if ($null -eq $supported) { $supported=Get-SupportedPatterns $element }
        $state = @{}; $p = $null
        if ($supported -contains 'Toggle' -and $element.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) { $state.Toggle = $p.Current.ToggleState.ToString() }
        if ($supported -contains 'ExpandCollapse' -and $element.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) { $state.ExpandCollapse = $p.Current.ExpandCollapseState.ToString() }
        if ($supported -contains 'SelectionItem' -and $element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) { $state.SelectionItem = [bool]$p.Current.IsSelected }
        if ($supported -contains 'RangeValue' -and $element.TryGetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern, [ref]$p)) {
            $state.RangeValue = @{value=$p.Current.Value; minimum=$p.Current.Minimum; maximum=$p.Current.Maximum; read_only=$p.Current.IsReadOnly}
        }
        if ($supported -contains 'Scroll' -and $element.TryGetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern, [ref]$p)) {
            $state.Scroll = @{horizontal=$p.Current.HorizontalScrollPercent; vertical=$p.Current.VerticalScrollPercent}
        }
        if ($supported -contains 'Grid' -and $element.TryGetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern, [ref]$p)) {
            $state.Grid = @{rows=$p.Current.RowCount; columns=$p.Current.ColumnCount}
        }
        return $state
    }

    function Get-ControlReadOnly($item,$hasValuePattern,$valuePattern,$controlType,$supportedPatterns) {
                    if ($hasValuePattern) { [bool]$valuePattern.Current.IsReadOnly }
                    elseif ($controlType -in @('ControlType.Edit','ControlType.Document') -and $supportedPatterns -contains 'Text') {
                        try {
                            $editableText=$null
                            if ($item.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern,[ref]$editableText)) {
                                $readOnly=$editableText.DocumentRange.GetAttributeValue([System.Windows.Automation.TextPattern]::IsReadOnlyAttribute)
                                if ($readOnly -is [bool]) { $readOnly } else { $true }
                            } else { $true }
                        } catch { $true }
                    } else { $true }
    }

    function Assert-StateTarget($element, [bool]$requireFocus=$true) {
        if (-not $request.expected_tick_deadline -or [AxxUiNative]::GetTickCount64() -ge [UInt64]$request.expected_tick_deadline) { throw 'STALE_OBSERVATION: la observación caducó antes de verificar el estado.' }
        if ($root.Current.Name -cne $request.expected_title -or $element.Current.Name -cne $request.expected_name -or
            $root.Current.ProcessId -ne [int]$request.pid -or
            [Diagnostics.Process]::GetProcessById([int]$request.pid).StartTime.ToFileTimeUtc().ToString() -cne $request.expected_process_started) { throw 'Cambió el objetivo de la observación.' }
        if ($requireFocus -and [AxxUiNative]::GetForegroundWindow() -ne $hwnd) { throw 'La aplicación perdió el foco antes del efecto.' }
        $rect = [AxxUiNative+Rect]::new()
        if (-not [AxxUiNative]::GetWindowRect($hwnd, [ref]$rect) -or $rect.Left -ne $request.expected_bounds.x -or $rect.Top -ne $request.expected_bounds.y -or
            ($rect.Right-$rect.Left) -ne $request.expected_bounds.width -or ($rect.Bottom-$rect.Top) -ne $request.expected_bounds.height) { throw 'La geometría observada cambió.' }
        if (-not $element.Current.IsEnabled -or $element.Current.IsOffscreen -or $element.Current.IsPassword) { throw 'El control no está disponible para esta acción.' }
    }

    if ($request.operation -eq 'locate_edit') {
        $edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Edit))
        $found = [System.Collections.Generic.List[object]]::new()
        for ($i = 0; $i -lt [Math]::Min($edits.Count, 64); $i++) {
            $item = $edits.Item($i)
            if (-not $item.Current.IsEnabled -or $item.Current.IsOffscreen -or $item.Current.IsPassword) { continue }
            $pattern = $null
            if (-not $item.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern) -or $pattern.Current.IsReadOnly) { continue }
            $bounds = $item.Current.BoundingRectangle
            if ($bounds.Width -lt 1 -or $bounds.Height -lt 1) { continue }
            $found.Add(@{ control_id = Get-ControlToken $item ([long]$request.window_id) ([int]$request.pid);
                name = [string]$item.Current.Name })
        }
        [Console]::Out.Write((@{success=$true;window_title=[string]$root.Current.Name;controls=@($found);
            process_started=$processStarted;truncated=($edits.Count -gt 64);verification='visible_edit_controls_observed'} | ConvertTo-Json -Depth 4 -Compress))
        exit 0
    }

    if ($request.operation -eq 'locate_tabs') {
        # A page draws tabs of its own: only the ones outside every document belong to the browser.
        $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
        $found = [System.Collections.Generic.List[object]]::new()
        foreach ($item in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::TabItem))) {
            $parent = $walker.GetParent($item)
            while ($null -ne $parent -and $parent.Current.ControlType -ne [System.Windows.Automation.ControlType]::Document -and
                -not [System.Windows.Automation.Automation]::Compare($parent, $root)) { $parent = $walker.GetParent($parent) }
            if ($null -ne $parent -and $parent.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) { continue }
            $pattern = $null
            $selected = $item.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern) -and $pattern.Current.IsSelected
            $found.Add(@{ control_id = (Get-ControlToken $item ([long]$request.window_id) ([int]$request.pid)); selected = [bool]$selected })
        }
        $answer = @{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;process_started=$processStarted;
            tabs=@($found);verification='uia_browser_tabs_observed'}
        if ($null -ne $ResidentRequest) { return $answer }
        [Console]::Out.Write(($answer | ConvertTo-Json -Depth 4 -Compress)); exit 0
    }

    if ($request.operation -eq 'focused_edit') {
        $focused=[System.Windows.Automation.AutomationElement]::FocusedElement
        if ($null -eq $focused) { throw 'No se pudo identificar el foco de la aplicación.' }
        $rootId=$root.GetRuntimeId() -join ','; $parent=$focused; $inside=$false
        for ($depth=0; $depth -lt 64 -and $null -ne $parent; $depth++) {
            if (($parent.GetRuntimeId() -join ',') -ceq $rootId) { $inside=$true; break }
            $parent=[System.Windows.Automation.TreeWalker]::RawViewWalker.GetParent($parent)
        }
        if (-not $inside) { throw 'El foco pertenece a otra ventana.' }
        $info=$focused.Current
        if ($info.IsPassword) { throw 'No se escriben controles protegidos.' }
        $controlType=$info.ControlType.ProgrammaticName
        $valuePattern=$null
        $hasValuePattern=$focused.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$valuePattern)
        $patterns=Get-SupportedPatterns $focused
        $readonly=Get-ControlReadOnly $focused $hasValuePattern $valuePattern $controlType $patterns
        $value=$null; $valueTruncated=$false; $valueLength=$null; $valueTail=$null
        if ($controlType -in @('ControlType.Edit','ControlType.Document','ControlType.ComboBox') -and $readonly -eq $false) {
            if ($hasValuePattern) { $value=[string]$valuePattern.Current.Value; $valueLength=$value.Length; $valueTail=$value.Substring([Math]::Max(0,$value.Length-512)); $valueTruncated=$value.Length -gt 512; $value=$value.Substring(0,[Math]::Min(512,$value.Length)) }
            elseif ($patterns -contains 'Text') {
                $whole=$focused.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern).DocumentRange; $end=$whole.Clone()
                $end.MoveEndpointByRange([System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start,$whole,[System.Windows.Automation.Text.TextPatternRangeEndpoint]::End)
                $null=$end.MoveEndpointByUnit([System.Windows.Automation.Text.TextPatternRangeEndpoint]::Start,[System.Windows.Automation.Text.TextUnit]::Character,-512)
                $valueTail=[string]$end.GetText(512)
            }
        }
        $id=Get-ControlToken $focused ([long]$request.window_id) ([int]$request.pid)
        $name=[string]$info.Name; $name=$name.Substring(0,[Math]::Min(200,$name.Length))
        $entry=@{control_id=$id;name=$name;value=$value;value_truncated=$valueTruncated;value_length=$valueLength;value_tail=$valueTail;control_type=$controlType;read_only=[bool]$readonly;
            enabled=[bool]$info.IsEnabled;offscreen=[bool]$info.IsOffscreen;patterns=$patterns}
        $answer=@{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;
            window_title=[string]$root.Current.Name;process_started=$processStarted;focused_control_id=$id;
            controls=@($entry);truncated=$true;focused_only=$true;verification='uia_focused_control_observed'}
        if ($null -ne $ResidentRequest) { return $answer }
        [Console]::Out.Write(($answer | ConvertTo-Json -Depth 6 -Compress))
        exit 0
    }

    if ($request.operation -eq 'find_named') {
        # One cross-process search for the kinds of control a person can use, so large trees need no 250-node walk.
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $automation = [System.Windows.Automation.AutomationElement]
        $limit = [Math]::Max(1, [Math]::Min(80, [int]$request.limit))
        $names = @($request.names | Where-Object { $_ })
        $kinds = @('Edit','Document','ComboBox')
        if (-not $request.editable) { $kinds += @('Button','SplitButton','CheckBox','RadioButton','MenuItem','TabItem','ListItem','TreeItem','DataItem','Hyperlink','Slider','Spinner') }
        $conditions = [System.Collections.Generic.List[System.Windows.Automation.Condition]]::new()
        foreach ($kind in $kinds) { $conditions.Add([System.Windows.Automation.PropertyCondition]::new($automation::ControlTypeProperty, [System.Windows.Automation.ControlType]::$kind)) }
        if (-not $request.editable) { $conditions.Add([System.Windows.Automation.PropertyCondition]::new($automation::IsInvokePatternAvailableProperty, $true)) }
        $metadata = [System.Windows.Automation.CacheRequest]::new()
        foreach ($property in @('IsPassword','ControlType','IsOffscreen','Name','BoundingRectangle','AutomationId','ClassName','IsEnabled','HasKeyboardFocus')) { $metadata.Add($automation::("${property}Property")) }
        $active = $metadata.Activate()
        try { $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.OrCondition]::new($conditions.ToArray())) } finally { $active.Dispose() }
        $searchMs = $timer.Elapsed.TotalMilliseconds
        # What the window says (errors, results, prices), only for whoever asked for the whole window.
        $texts = [System.Collections.Generic.List[string]]::new(); $textLength = 0
        if ($request.values -and $searchMs -lt 1500) {
            $active = $metadata.Activate()
            try { $labels = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.PropertyCondition]::new($automation::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)) } finally { $active.Dispose() }
            foreach ($label in $labels) {
                if ($texts.Count -ge 60 -or $textLength -ge 3000) { break }
                $said = ([string]$label.Cached.Name).Trim()
                if ($label.Cached.IsOffscreen -or $label.Cached.IsPassword -or $said.Length -lt 2 -or $texts.Contains($said)) { continue }
                $said = $said.Substring(0, [Math]::Min(200, $said.Length)); $texts.Add($said); $textLength += $said.Length
            }
        }
        $exact = [System.Collections.Generic.List[object]]::new(); $partial = [System.Collections.Generic.List[object]]::new()
        $tree = [Text.StringBuilder]::new(); $cut = $false; $order = 0
        foreach ($item in $all) {
            if ($timer.ElapsedMilliseconds -gt 5000) { $cut = $true; break }
            $info = $item.Cached
            if ($info.IsPassword) { continue }
            $kind = $info.ControlType.ProgrammaticName; $name = [string]$info.Name
            # Clocks and counters change by themselves: only words tell that the window changed.
            [void]$tree.Append($kind).Append('|').Append(($name -replace '\d+','#')).Append("`n")
            $order++
            if ($names.Count) {
                if (-not $name -or $name.Length -gt 400) { continue }
                $clean = ([regex]::Replace($name.ToLowerInvariant().Normalize([Text.NormalizationForm]::FormKD), '\p{M}+', '') -replace '[^\p{L}\p{N}]+', ' ').Trim()
                if ($clean -cin $names) { $exact.Add(@{element=$item;rank=0;order=$order}) }
                elseif ($partial.Count -le 200 -and @($names | Where-Object { $_.Length -ge 3 -and $clean.Contains($_) }).Count) { $partial.Add(@{element=$item;rank=1;order=$order}) }
            } else {
                $rect = $info.BoundingRectangle
                if ($rect.IsEmpty -or $rect.Width -lt 1 -or $rect.Height -lt 1) { continue }
                $exact.Add(@{element=$item;order=$order;rank=(8*[int]$info.IsOffscreen + 4*[int](-not $info.IsEnabled) + 2*[int](-not $name) + [int]($kind -in @('ControlType.ListItem','ControlType.DataItem','ControlType.TreeItem','ControlType.Document')))})
            }
        }
        $more = $(if ($exact.Count) { $exact.Count } else { $partial.Count }) -gt $limit
        $chosen = @(@($exact) + @($partial) | Sort-Object { $_.rank }, { $_.order } | Select-Object -First $limit)
        # One bulk read per chosen control instead of a dozen.
        $details = [System.Windows.Automation.CacheRequest]::new()
        $offered = @('Invoke','Value','Toggle','SelectionItem','ExpandCollapse','Scroll','Text','RangeValue','Grid','Table','Selection')
        foreach ($offer in $offered) { $details.Add($automation::("Is${offer}PatternAvailableProperty")) }
        $states = @{Toggle=[System.Windows.Automation.TogglePattern]::ToggleStateProperty; ExpandCollapse=[System.Windows.Automation.ExpandCollapsePattern]::ExpandCollapseStateProperty; SelectionItem=[System.Windows.Automation.SelectionItemPattern]::IsSelectedProperty}
        foreach ($property in $states.Values) { $details.Add($property) }
        $details.Add([System.Windows.Automation.ValuePattern]::IsReadOnlyProperty)
        if ($request.values) { $details.Add([System.Windows.Automation.ValuePattern]::ValueProperty) }
        $items = [System.Collections.Generic.List[object]]::new()
        foreach ($row in $chosen) {
            $item = $row.element; $info = $item.Cached; $kind = $info.ControlType.ProgrammaticName
            $name = [string]$info.Name; $rect = $info.BoundingRectangle; $value = $null; $state = @{}
            try { $now = $item.GetUpdatedCache($details) } catch [System.Windows.Automation.ElementNotAvailableException] { continue }
            $supported = @($offered | Where-Object { $now.GetCachedPropertyValue($automation::("Is${_}PatternAvailableProperty")) -eq $true })
            foreach ($key in $states.Keys) { if ($supported -contains $key) { $read = $now.GetCachedPropertyValue($states[$key]); $state[$key] = $(if ($read -is [bool]) { $read } else { $read.ToString() }) } }
            $hasValue = $supported -contains 'Value'
            $readOnly = if ($hasValue) { $now.GetCachedPropertyValue([System.Windows.Automation.ValuePattern]::IsReadOnlyProperty) -ne $false } else { Get-ControlReadOnly $item $false $null $kind $supported }
            if ($request.values -and $hasValue) { $value = [string]$now.GetCachedPropertyValue([System.Windows.Automation.ValuePattern]::ValueProperty); $value = $value.Substring(0, [Math]::Min(200, $value.Length)) }
            $items.Add([ordered]@{
                control_id = (Get-ControlToken $item ([long]$request.window_id) ([int]$request.pid)); automation_id = [string]$info.AutomationId
                control_type = $kind; name = $name.Substring(0, [Math]::Min(200, $name.Length)); class_name = [string]$info.ClassName
                enabled = [bool]$info.IsEnabled; offscreen = [bool]$info.IsOffscreen; focused = [bool]$info.HasKeyboardFocus
                supports_value_pattern = $hasValue; supports_invoke_pattern = ($supported -contains 'Invoke'); patterns = $supported
                state = $state; read_only = [bool]$readOnly; value = $value
                bounds = [ordered]@{ x = (Convert-BoundedCoordinate $rect.X); y = (Convert-BoundedCoordinate $rect.Y); width = (Convert-BoundedCoordinate $rect.Width); height = (Convert-BoundedCoordinate $rect.Height) } })
        }
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $digest = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($tree.ToString()))).Replace('-', '').ToLowerInvariant() } finally { $sha.Dispose() }
        $answer = [ordered]@{ success = $true; window_id = [long]$request.window_id; pid = [int]$request.pid; window_title = [string]$root.Current.Name
            texts = @($texts); controls = @($items); truncated = ($cut -or $more); searched = $all.Count; tree = $(if ($cut) { $null } else { $digest }); verification = 'uia_named_controls_observed'
            worker_timings_ms = @{ search_ms = [Math]::Round($searchMs, 1); total_ms = [Math]::Round($timer.Elapsed.TotalMilliseconds, 1) } }
    } elseif ($request.operation -in @('inspect', 'inspect_browser', 'read_content', 'scrape_app')) {
        $accessibilityTimer = [Diagnostics.Stopwatch]::StartNew()
        $reading = $request.operation -eq 'read_content'
        $scraping = $request.operation -eq 'scrape_app'
        $remaining = 24000
        $contentLimited = $false
        $windowTitle = $root.Current.Name
        # A WPF UIA Window.Name may come from its content, independently of its
        # Win32 title. Native title callers retain exact before/after checks.
        if ($reading) {
            if ($null -ne $request.expected_native_title) {
                if ((Get-BoundedNativeTitle) -cne $request.expected_native_title) { throw 'Cambió el título nativo autorizado.' }
            } elseif ($windowTitle -cne $request.expected_title) {
                throw 'Cambió la ventana o página desde la preparación. Vuelve a seleccionarla y aprobar la lectura.'
            }
        }
        $scope = $root
        $browserProcess = [Diagnostics.Process]::GetProcessById([int]$request.pid).ProcessName -in @('chrome','msedge','brave','firefox','opera','vivaldi')
        if ($reading -and $browserProcess -and -not $request.include_browser_chrome) {
            $documents = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document))
            $matching = @($documents | Where-Object { -not $_.Current.IsOffscreen -and $_.Current.Name -and
                ($windowTitle -ceq $_.Current.Name -or $windowTitle.StartsWith($_.Current.Name + ' - ', [StringComparison]::Ordinal) -or
                 $windowTitle.StartsWith($_.Current.Name + ' — ', [StringComparison]::Ordinal)) })
            if ($matching.Count -ne 1) { throw 'No se pudo identificar una única página activa. Activa la pestaña que quieres leer y vuelve a intentarlo.' }
            $scope = $matching[0]
        }
        $items = [System.Collections.Generic.List[object]]::new()
        if ($request.operation -eq 'inspect_browser') {
            $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                [System.Windows.Automation.OrCondition]::new(
                    [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Edit),
                    [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::ComboBox)))
        } else {
            $all = $scope.FindAll([System.Windows.Automation.TreeScope]::Subtree,
                [System.Windows.Automation.Condition]::TrueCondition)
        }
        $protected = $scope.FindFirst([System.Windows.Automation.TreeScope]::Subtree,
            [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::IsPasswordProperty, $true))
        $maxAllowed = if ($scraping) { 1000 } elseif ($reading) { 1000 } else { 250 }
        $count = [Math]::Min($all.Count, $maxAllowed)
        # Batch metadata across the provider boundary instead of fetching each property repeatedly.
        $metadata = [System.Windows.Automation.CacheRequest]::new()
        $metadata.TreeScope = [System.Windows.Automation.TreeScope]::Element
        foreach ($property in @('IsPassword','ControlType','IsOffscreen','Name','BoundingRectangle','AutomationId','ClassName','IsEnabled')) {
            $metadata.Add([System.Windows.Automation.AutomationElement]::("${property}Property"))
        }
        for ($i = 0; $i -lt $count; $i++) {
            $item = $all.Item($i)
            $info = $item.GetUpdatedCache($metadata).Cached
            if ($info.IsPassword) { continue }
            $controlType = $info.ControlType.ProgrammaticName
            $name = ''
            if (($reading -and -not $info.IsOffscreen) -or $controlType -in @('ControlType.Button', 'ControlType.CheckBox', 'ControlType.RadioButton',
                'ControlType.MenuItem', 'ControlType.ComboBox', 'ControlType.TabItem', 'ControlType.ToolBar',
                'ControlType.ListItem', 'ControlType.TreeItem', 'ControlType.Slider', 'ControlType.Spinner')) {
                $name = [string]$info.Name
                if ($name.Length -gt 200) { $name = $name.Substring(0, 200) }
            }
            $valuePattern = $null
            $invokePattern = $null
            $hasInvokePattern = $item.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$invokePattern)
            $hasValuePattern = $item.TryGetCurrentPattern(
                [System.Windows.Automation.ValuePattern]::Pattern, [ref]$valuePattern)
            $supportedPatterns = Get-SupportedPatterns $item
            if (@($supportedPatterns | Where-Object { $_ -in @('Toggle','ExpandCollapse','SelectionItem','RangeValue','Scroll','Value','Grid','Table') }).Count) {
                $name = [string]$info.Name
                if ($name.Length -gt 200) { $name = $name.Substring(0, 200) }
            }
            $text = ''; $value = ''
            if ($reading -and -not $info.IsOffscreen -and $remaining -gt 0) {
                if ($hasValuePattern) {
                    $value = [string]$valuePattern.Current.Value
                    if ($value.Length -gt [Math]::Min(8192, $remaining)) { $contentLimited = $true }
                    $value = $value.Substring(0, [Math]::Min($value.Length, [Math]::Min(8192, $remaining)))
                    $remaining -= $value.Length
                }
                if ($controlType -in @('ControlType.Text', 'ControlType.Hyperlink') -and $remaining -gt 0) {
                    $text = [string]$info.Name
                    if ($text.Length -gt [Math]::Min(2000, $remaining)) { $contentLimited = $true }
                    $text = $text.Substring(0, [Math]::Min($text.Length, [Math]::Min(2000, $remaining)))
                    $remaining -= $text.Length
                }
                if ($null -eq $protected -and $controlType -in @('ControlType.Edit', 'ControlType.Document') -and $remaining -gt 0) {
                    $textPattern = $null
                    if ($item.TryGetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern, [ref]$textPattern)) {
                        $text = $textPattern.DocumentRange.GetText([Math]::Min(8192, $remaining))
                        if ($text.Length -ge [Math]::Min(8192, $remaining)) { $contentLimited = $true }
                        $remaining -= $text.Length
                    }
                }
            }
            $rect = $info.BoundingRectangle
            $controlEntry = [ordered]@{
                control_id = (Get-ControlToken $item ([long]$request.window_id) ([int]$request.pid))
                automation_id = [string]$info.AutomationId
                control_type = $controlType
                name = $name
                class_name = [string]$info.ClassName
                enabled = [bool]$info.IsEnabled
                offscreen = [bool]$info.IsOffscreen
                supports_value_pattern = [bool]$hasValuePattern
                supports_invoke_pattern = [bool]$hasInvokePattern
                patterns = $supportedPatterns
                state = (Get-PatternState $item $supportedPatterns)
                read_only = (Get-ControlReadOnly $item $hasValuePattern $valuePattern $controlType $supportedPatterns)
                text = $text
                value = $value
                bounds = [ordered]@{ x = (Convert-BoundedCoordinate $rect.X); y = (Convert-BoundedCoordinate $rect.Y);
                    width = (Convert-BoundedCoordinate $rect.Width); height = (Convert-BoundedCoordinate $rect.Height) }
            }
            if ($scraping) {
                $controlEntry['accelerator_key'] = [string]$item.Current.AcceleratorKey
                $controlEntry['access_key'] = [string]$item.Current.AccessKey
                # HelpText can contain document content; discovery exports metadata only.
                if ($controlType -in @('ControlType.Button', 'ControlType.MenuItem', 'ControlType.SplitButton',
                    'ControlType.CheckBox', 'ControlType.RadioButton', 'ControlType.ComboBox', 'ControlType.TabItem',
                    'ControlType.Edit', 'ControlType.Document')) {
                    $controlEntry['patterns'] = (Get-SupportedPatterns $item)
                } else {
                    $controlEntry['patterns'] = @()
                }
            }
            $items.Add($controlEntry)
        }
        $answer = [ordered]@{ success = $true; window_id = [long]$request.window_id; pid = [int]$request.pid;
            process_name = [Diagnostics.Process]::GetProcessById([int]$request.pid).ProcessName;
            window_title = $windowTitle; controls = @($items); truncated = ($all.Count -gt $count); count = $count;
            verification = $(if ($scraping) { 'uia_app_tree_scraped' } else { 'uia_control_tree_observed' }) }
        $answer['worker_timings_ms'] = @{accessibility_tree_ms=[Math]::Round($accessibilityTimer.Elapsed.TotalMilliseconds,3)}
        if ($reading) {
            if ($null -ne $request.expected_native_title -and (Get-BoundedNativeTitle) -cne $request.expected_native_title) { throw 'Cambió el título nativo durante la lectura.' }
            if ($root.Current.Name -ne $windowTitle) { throw 'La ventana cambió durante la lectura. Vuelve a leerla.' }
            $answer.verification = 'uia_window_content_observed'
            $answer.truncated = $answer.truncated -or $remaining -le 0 -or $contentLimited
            $answer['source'] = 'windows_accessibility'
            $answer['content_status'] = $(if (@($items | Where-Object { $_.text -or $_.value }).Count) { 'observed' } else { 'unavailable' })
            $answer['limitation'] = 'Solo contenido expuesto por la aplicación; puede faltar texto, enlaces o elementos fuera de pantalla. No es acceso al DOM.'
        }
    } else {
        if ($request.operation -in @('set_value','invoke','set_state','press','append_text') -and [AxxUiNative]::GetForegroundWindow().ToInt64() -ne [long]$request.window_id) {
            throw 'La aplicación perdió el foco antes de escribir.'
        }
        if ($request.control_id -notmatch '^[a-f0-9]{64}$') { throw 'control_id observado inválido.' }
        # Let the application filter by the observed name: hashing every node of a large tree takes many seconds.
        $sameName = if ($request.expected_name -and $request.expected_name.Length -lt 200) {
            [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, [string]$request.expected_name)
        } elseif ($request.operation -eq 'append_text') {
            [System.Windows.Automation.OrCondition]::new(@('Edit','Document','ComboBox' | ForEach-Object {
                [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::$_) }))
        } else { [System.Windows.Automation.Condition]::TrueCondition }
        $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $sameName)
        $matches = @()
        for ($i = 0; $i -lt $all.Count; $i++) {
            $candidate = $all.Item($i)
            if ((Get-ControlToken $candidate ([long]$request.window_id) ([int]$request.pid)) -eq $request.control_id) {
                $matches += $candidate
            }
        }
        if ($matches.Count -ne 1) { throw 'El selector observado expiró o dejó de ser único; vuelve a inspeccionar.' }
        $element = $matches[0]
        if (-not $element.Current.IsEnabled -or $element.Current.IsOffscreen) { throw 'El control no está habilitado o visible.' }
        if ($request.operation -eq 'read_value') {
            Assert-StateTarget $element $false
            $pattern = $null
            if (-not $element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
                throw 'El control observado no ofrece ValuePattern.'
            }
            $actual = [string]$pattern.Current.Value
            if ($actual.Length -gt 2048) { throw 'El valor del control excede el límite de lectura.' }
            Assert-StateTarget $element $false
            $answer = @{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;
                process_started=$processStarted;control_id=[string]$request.control_id;value=$actual;
                verification='uia_control_value_observed';effect_executed=$false}
            [Console]::Out.Write(($answer | ConvertTo-Json -Depth 4 -Compress)); exit 0
        }
        if ($request.operation -eq 'read_grid') {
            Assert-StateTarget $element $false
            $grid=$null
            if (-not $element.TryGetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern,[ref]$grid)) { throw 'GridPattern no disponible.' }
            if ($request.row -gt $grid.Current.RowCount -or $request.column -gt $grid.Current.ColumnCount) { throw 'Inicio fuera de la tabla.' }
            $rowEnd=[Math]::Min($grid.Current.RowCount,$request.row+$request.rows)
            $columnEnd=[Math]::Min($grid.Current.ColumnCount,$request.column+$request.columns)
            $cells=[System.Collections.Generic.List[object]]::new(); $remaining=24000; $contentLimited=$false
            for ($r=[int]$request.row; $r -lt $rowEnd -and $remaining -gt 0; $r++) {
                for ($c=[int]$request.column; $c -lt $columnEnd -and $remaining -gt 0; $c++) {
                    $cell=$grid.GetItem($r,$c); $text=''; $value=$null
                    if (-not $cell.Current.IsPassword) {
                        $text=[string]$cell.Current.Name
                        if ($cell.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value)) { $text=[string]$value.Current.Value }
                    }
                    if ($text.Length -gt [Math]::Min($remaining,8192)) { $contentLimited=$true }
                    $text=$text.Substring(0,[Math]::Min($text.Length,[Math]::Min($remaining,8192))); $remaining-=$text.Length
                    $cells.Add(@{row=$r;column=$c;text=$text;redacted=[bool]$cell.Current.IsPassword;control_id=(Get-ControlToken $cell ([long]$request.window_id) ([int]$request.pid))})
                }
            }
            Assert-StateTarget $element $false
            $answer=@{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;process_started=$processStarted;
                rows=$grid.Current.RowCount;columns=$grid.Current.ColumnCount;cells=@($cells);truncated=($rowEnd -lt $grid.Current.RowCount -or $columnEnd -lt $grid.Current.ColumnCount -or $remaining -le 0 -or $contentLimited);
                verification='uia_grid_readback';effect_executed=$false}
            [Console]::Out.Write(($answer | ConvertTo-Json -Depth 6 -Compress)); exit 0
        }
        if ($request.operation -eq 'set_state') {
            Assert-StateTarget $element
            $before = Get-PatternState $element
            $pattern = $null
            switch -CaseSensitive ($request.pattern) {
                'Value' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$pattern) -or $pattern.Current.IsReadOnly) { throw 'ValuePattern no permite escritura.' }
                    if (-not [String]::Equals($pattern.Current.Value,[string]$request.state,[StringComparison]::Ordinal)) { Assert-StateTarget $element; $effectStarted=$true; $pattern.SetValue([string]$request.state) }
                    $actual=[string]$pattern.Current.Value
                    $matchesState=[String]::Equals($actual,[string]$request.state,[StringComparison]::Ordinal)
                    $sha=[Security.Cryptography.SHA256]::Create()
                    try { $valueHash=[BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($actual))).Replace('-','').ToLowerInvariant() } finally { $sha.Dispose() }
                }
                'Toggle' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$pattern)) { throw 'TogglePattern no disponible.' }
                    $desired = if ($request.state) { 'On' } else { 'Off' }
                    # TogglePattern has no SetState; bound tri-state cycling and read each transition.
                    for ($attempt=0; $pattern.Current.ToggleState.ToString() -cne $desired -and $attempt -lt 3; $attempt++) {
                        Assert-StateTarget $element; $effectStarted=$true; $pattern.Toggle()
                    }
                    $matchesState = $pattern.Current.ToggleState.ToString() -ceq $desired
                }
                'ExpandCollapse' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$pattern)) { throw 'ExpandCollapsePattern no disponible.' }
                    $desired = if ($request.state -eq 'expanded') { 'Expanded' } else { 'Collapsed' }
                    if ($pattern.Current.ExpandCollapseState.ToString() -cne $desired) {
                        Assert-StateTarget $element; $effectStarted=$true
                        if ($request.state -eq 'expanded') { $pattern.Expand() } else { $pattern.Collapse() }
                    }
                    $matchesState = $pattern.Current.ExpandCollapseState.ToString() -ceq $desired
                }
                'SelectionItem' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) { throw 'SelectionItemPattern no disponible.' }
                    if ($pattern.Current.IsSelected -ne [bool]$request.state) {
                        Assert-StateTarget $element; $effectStarted=$true
                        if ($request.state) { $pattern.Select() } else { $pattern.RemoveFromSelection() }
                    }
                    $matchesState = $pattern.Current.IsSelected -eq [bool]$request.state
                }
                'RangeValue' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern, [ref]$pattern) -or $pattern.Current.IsReadOnly) { throw 'RangeValuePattern no permite escritura.' }
                    $desired=[double]$request.state
                    if ($desired -lt $pattern.Current.Minimum -or $desired -gt $pattern.Current.Maximum) { throw 'Valor fuera del rango observado.' }
                    if ($pattern.Current.Value -ne $desired) { Assert-StateTarget $element; $effectStarted=$true; $pattern.SetValue($desired) }
                    $matchesState = $pattern.Current.Value -eq $desired
                }
                'Scroll' {
                    if (-not $element.TryGetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern, [ref]$pattern)) { throw 'ScrollPattern no disponible.' }
                    Assert-StateTarget $element; $effectStarted=$true
                    $pattern.SetScrollPercent([double]$request.state.horizontal,[double]$request.state.vertical)
                    $matchesState = ($request.state.horizontal -eq -1 -or [Math]::Abs($pattern.Current.HorizontalScrollPercent-$request.state.horizontal) -le 0.01) -and
                                    ($request.state.vertical -eq -1 -or [Math]::Abs($pattern.Current.VerticalScrollPercent-$request.state.vertical) -le 0.01)
                }
                default { throw 'Patrón UIA no permitido.' }
            }
            Assert-StateTarget $element
            if (-not $matchesState) { throw 'El estado leído no coincide con el objetivo solicitado.' }
            $answer = @{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;control_id=$request.control_id;
                process_started=$processStarted;pattern=$request.pattern;before=$before;after=(Get-PatternState $element);
                effect_executed=$effectStarted;verification='uia_state_readback';postconditions_passed=$true}
            if ($request.pattern -eq 'Value') { $answer.value_sha256=$valueHash; $answer.value_length=$actual.Length; $answer.verification='uia_value_readback' }
            [Console]::Out.Write(($answer | ConvertTo-Json -Depth 8 -Compress)); exit 0
        }
        if ($request.operation -eq 'press') {
            Assert-StateTarget $element
            $pattern = $null
            $id = switch -CaseSensitive ($request.pattern) {
                'Invoke' { [System.Windows.Automation.InvokePattern]::Pattern }
                'Toggle' { [System.Windows.Automation.TogglePattern]::Pattern }
                'SelectionItem' { [System.Windows.Automation.SelectionItemPattern]::Pattern }
                'ExpandCollapse' { [System.Windows.Automation.ExpandCollapsePattern]::Pattern }
                default { throw 'Patrón UIA no permitido.' }
            }
            if (-not $element.TryGetCurrentPattern($id, [ref]$pattern)) { throw 'El control ya no ofrece esa acción.' }
            $before = Get-PatternState $element
            $effectStarted = $true
            switch -CaseSensitive ($request.pattern) {
                'Invoke' { $pattern.Invoke() }
                'Toggle' { $pattern.Toggle() }
                'SelectionItem' { $pattern.Select() }
                'ExpandCollapse' { if ($pattern.Current.ExpandCollapseState.ToString() -ceq 'Expanded') { $pattern.Collapse() } else { $pattern.Expand() } }
            }
            # The control may be gone once it did its work.
            $after = try { Get-PatternState $element } catch { $null }
            [Console]::Out.Write((@{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;control_id=[string]$request.control_id;
                pattern=[string]$request.pattern;before=$before;after=$after;verification='uia_press_acknowledged'} | ConvertTo-Json -Depth 6 -Compress))
            exit 0
        }
        if ($request.operation -eq 'append_text') {
            Assert-StateTarget $element
            $kind = $element.Current.ControlType.ProgrammaticName; $pattern = $null
            if ($kind -notin @('ControlType.Edit','ControlType.Document','ControlType.ComboBox')) { throw 'Ese control no es un cuadro de texto.' }
            $hasValue = $element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)
            if (Get-ControlReadOnly $element $hasValue $pattern $kind (Get-SupportedPatterns $element)) { throw 'Ese cuadro de texto es de solo lectura.' }
            $old = if ($hasValue) { [string]$pattern.Current.Value } else { '' }
            # SetValue replaces everything: in documents and web editors that loses format, so those are typed at the end instead.
            if (-not $request.focus_only -and $hasValue -and $kind -ne 'ControlType.Document' -and $element.Current.FrameworkId -notin @('Chrome','Gecko') -and $old.Length -le 8192) {
                $wanted = $old + $(if ($old -and $old -notmatch '\s$') { ' ' }) + [string]$request.text
                Assert-StateTarget $element
                $effectStarted = $true
                $pattern.SetValue($wanted)
                $matchesText = [String]::Equals(([string]$pattern.Current.Value -replace "`r`n|`r", "`n"), ($wanted -replace "`r`n|`r", "`n"), [StringComparison]::Ordinal)
                if ($matchesText) { try { $element.SetFocus() } catch { } }
                $answer = @{method='value';matches=$matchesText;verification='uia_value_readback'}
            } else {
                $element.SetFocus()
                $answer = @{method='focus';verification='uia_focus_requested'}
            }
            $answer += @{success=$true;window_id=[long]$request.window_id;pid=[int]$request.pid;control_id=[string]$request.control_id}
            [Console]::Out.Write(($answer | ConvertTo-Json -Depth 4 -Compress))
            exit 0
        }
        if ($request.operation -eq 'invoke') {
            if ($root.Current.Name -cne $request.expected_title -or $element.Current.Name -cne $request.expected_name) { throw 'La ventana o el control cambió antes de la acción.' }
            if ($element.Current.ControlType -ne [System.Windows.Automation.ControlType]::Button) { throw 'El control observado ya no es un botón.' }
            if ([AxxUiNative]::GetForegroundWindow().ToInt64() -ne [long]$request.window_id) { throw 'La aplicación perdió el foco antes de pulsar.' }
            $pattern = $null
            if (-not $element.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) { throw 'El botón no ofrece InvokePattern.' }
            # Button centre in physical desktop pixels, read before the press (the control may vanish after it).
            $pressed = $element.Current.BoundingRectangle
            $effectStarted = $true
            $pattern.Invoke()
            $answer = [ordered]@{ success = $true; window_id = [long]$request.window_id; pid = [int]$request.pid;
                control_id = [string]$request.control_id; verification = 'uia_invoke_acknowledged' }
            if (-not $pressed.IsEmpty -and $pressed.Width -gt 0 -and $pressed.Height -gt 0) {
                $answer['x'] = (Convert-BoundedCoordinate ($pressed.X + $pressed.Width / 2))
                $answer['y'] = (Convert-BoundedCoordinate ($pressed.Y + $pressed.Height / 2))
            }
            [Console]::Out.Write(($answer | ConvertTo-Json -Depth 4 -Compress))
            exit 0
        }
        $pattern = $null
        if (-not $element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
            throw 'El control no ofrece ValuePattern; la acción no se ejecutó.'
        }
        if ($pattern.Current.IsReadOnly) { throw 'El control es de solo lectura.' }
        if ($element.Current.IsPassword) { throw 'No se escriben controles protegidos.' }
        if ($request.expected_title -and $root.Current.Name -cne $request.expected_title) { throw 'Cambió la pestaña o el título aprobado.' }
        if (($request.operation -eq 'set_value' -and [AxxUiNative]::GetForegroundWindow().ToInt64() -ne [long]$request.window_id) -or
            $root.Current.ProcessId -ne [int]$request.pid) { throw 'La ventana perdió el foco o cambió antes del efecto.' }
        if ($request.operation -eq 'set_value') { $effectStarted = $true; $pattern.SetValue([string]$request.value) }
        $actual = [string]$pattern.Current.Value
        $expectedBytes = [System.Text.UTF8Encoding]::new($false).GetBytes([string]$request.value)
        $actualBytes = [System.Text.UTF8Encoding]::new($false).GetBytes($actual)
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $expectedHash = [BitConverter]::ToString($sha.ComputeHash($expectedBytes)).Replace('-', '').ToLowerInvariant()
            $actualHash = [BitConverter]::ToString($sha.ComputeHash($actualBytes)).Replace('-', '').ToLowerInvariant()
        } finally { $sha.Dispose() }
        $answer = [ordered]@{ success = ($expectedHash -eq $actualHash); window_id = [long]$request.window_id;
            pid = [int]$request.pid; control_id = [string]$request.control_id;
            value_sha256 = $actualHash; value_length = $actual.Length; verification = 'uia_value_readback' }
        if (-not $answer.success) { throw 'La lectura posterior no coincide con el texto solicitado.' }
    }
    $answer['process_started'] = $processStarted
    $focusedElement = [System.Windows.Automation.AutomationElement]::FocusedElement
    $answer['focused_control_id'] = if ($focusedElement -and $focusedElement.Current.ProcessId -eq [int]$request.pid -and -not $focusedElement.Current.IsPassword) { Get-ControlToken $focusedElement ([long]$request.window_id) ([int]$request.pid) } else { $null }
    if ($null -ne $request.include_capture) {
        if ($request.include_capture -isnot [bool] -or $request.operation -ne 'read_content' -or -not $request.expected_native_title -or -not $request.expected_process_started) {
            throw 'La captura combinada requiere lectura nativa e identidad exactas.'
        }
        if ($request.include_capture) {
            $captureTimer = [Diagnostics.Stopwatch]::StartNew()
            if ((Get-BoundedNativeTitle) -cne $request.expected_native_title) { throw 'Cambió el título antes de capturar.' }
            $answer['native_capture'] = Get-AuthorizedWindowCapture
            $answer['worker_timings_ms']['native_capture_ms'] = [Math]::Round($captureTimer.Elapsed.TotalMilliseconds,3)
            if ([Diagnostics.Process]::GetProcessById([int]$request.pid).StartTime.ToFileTimeUtc().ToString() -cne $request.expected_process_started -or
                (Get-BoundedNativeTitle) -cne $request.expected_native_title) { throw 'Cambió la instancia o el título durante la captura.' }
        }
    }
    if ($null -ne $ResidentRequest) { return $answer }
    [Console]::Out.Write(($answer | ConvertTo-Json -Depth 8 -Compress))
} catch {
    if ($null -ne $ResidentRequest) { throw }
    [Console]::Out.Write((@{success=$false;error=$_.Exception.Message;effect_started=$effectStarted} | ConvertTo-Json -Compress))
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 2
}
