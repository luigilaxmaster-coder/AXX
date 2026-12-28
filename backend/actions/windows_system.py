"""Fixed Windows controls: brightness, volume, radios, session lock, power, Settings pages and browser tabs."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import threading
import time

BRIGHTNESS_FLOOR = 5
SHUTDOWN_DELAY = (30, 600, 60)  # shortest, longest and usual warning, in seconds
SETTINGS_PAGES = {
    'sonido': 'ms-settings:sound', 'pantalla': 'ms-settings:display', 'wifi': 'ms-settings:network-wifi',
    'bluetooth': 'ms-settings:bluetooth', 'energia': 'ms-settings:powersleep', 'aplicaciones': 'ms-settings:appsfeatures',
    'actualizaciones': 'ms-settings:windowsupdate', 'notificaciones': 'ms-settings:notifications',
    'microfono': 'ms-settings:privacy-microphone', 'camara': 'ms-settings:privacy-webcam', 'teclado': 'ms-settings:typing',
    'mouse': 'ms-settings:mousetouchpad', 'fondo': 'ms-settings:personalization-background',
    'red': 'ms-settings:network-status', 'impresoras': 'ms-settings:printers', 'sistema': 'ms-settings:about'}
_RADIOS = {'wifi': ('WiFi', 'el Wi-Fi'), 'bluetooth': ('Bluetooth', 'el Bluetooth')}
_POWER = {'shutdown': ('apago', 'apagará'), 'restart': ('reinicio', 'reiniciará')}
_BROWSER_PROCESS_NAMES = frozenset({'chrome.exe', 'msedge.exe', 'brave.exe', 'firefox.exe', 'opera.exe', 'vivaldi.exe'})


def _adapter(title, tool, description, parameters, **extra):
    return {'title': title, 'tool': 'desktop_' + tool, 'risk': 'local_state', 'requires_approval': False,
            'description': description, 'aliases': [], 'parameters': parameters, **extra}


ADAPTERS = {
    'axx.desktop.brightness': _adapter('Cambiar el brillo de la pantalla', 'brightness',
        'Pone el brillo en un porcentaje (percent) o lo sube o baja (delta); 0 solo cuando se pide el mínimo. Lee el resultado de la pantalla.', {
            'percent': {'type': 'integer', 'required': False, 'minimum': 0, 'maximum': 100},
            'delta': {'type': 'integer', 'required': False, 'minimum': -100, 'maximum': 100}}),
    'axx.desktop.volume': _adapter('Poner el volumen exacto o silenciar', 'volume',
        'Pone el volumen en un porcentaje exacto (level), silencia o devuelve el sonido (muted), sin alternar. Lee el resultado de Windows.', {
            'level': {'type': 'integer', 'required': False, 'minimum': 0, 'maximum': 100},
            'muted': {'type': 'boolean', 'required': False}}),
    'axx.desktop.radio': _adapter('Encender o apagar Wi-Fi o Bluetooth', 'radio',
        'Enciende o apaga el Wi-Fi o el Bluetooth y vuelve a leer su estado. Apagar siempre se le pregunta al usuario.', {
            'radio': {'type': 'string', 'required': True, 'enum': list(_RADIOS)},
            'on': {'type': 'boolean', 'required': True}}),
    'axx.desktop.lock': _adapter('Bloquear la sesión', 'lock',
        'Bloquea la sesión de Windows. No existe una orden para desbloquearla.', {}),
    'axx.desktop.power': _adapter('Apagar, reiniciar o suspender la computadora', 'power',
        'Pide a Windows apagar o reiniciar con cuenta atrás visible, suspender ahora, o cancelar la cuenta atrás. Siempre se le pregunta al usuario, menos cancelar.', {
            'action': {'type': 'string', 'required': True, 'enum': [*_POWER, 'sleep', 'cancel']},
            'delay_s': {'type': 'integer', 'required': False, 'minimum': SHUTDOWN_DELAY[0], 'maximum': SHUTDOWN_DELAY[1]}}),
    'axx.desktop.settings': _adapter('Abrir una página de Configuración', 'settings_page',
        'Abre una página fija de la Configuración de Windows.',
        {'page': {'type': 'string', 'required': True, 'enum': list(SETTINGS_PAGES)}}),
    'axx.desktop.tabs.close': _adapter('Cerrar varias pestañas', 'close_tabs',
        'Cierra varias pestañas de una ventana observada del navegador, contando entre cada una, y siempre deja al menos una.', {
            'window_id': {'type': 'string', 'required': True, 'maxLength': 18},
            'pid': {'type': 'integer', 'required': True, 'minimum': 1, 'maximum': 4294967295},
            'keep_active': {'type': 'boolean', 'required': True},
            'count': {'type': 'integer', 'required': True, 'minimum': 1, 'maximum': 199},
            'total': {'type': 'integer', 'required': True, 'minimum': 2, 'maximum': 200}}, requires_approval=True)}
KINDS = frozenset(row['tool'].removeprefix('desktop_') for row in ADAPTERS.values())


def validate(kind, inputs):
    parameters = next(row['parameters'] for row in ADAPTERS.values() if row['tool'] == 'desktop_' + kind)
    if set(inputs) - set(parameters) or any(rule['required'] and key not in inputs for key, rule in parameters.items()):
        raise ValueError('Los datos de la orden no son válidos.')
    for key, value in inputs.items():
        rule = parameters[key]
        wanted = {'integer': int, 'boolean': bool, 'string': str}[rule['type']]
        if (type(value) is not wanted or 'enum' in rule and value not in rule['enum']
                or wanted is int and not rule['minimum'] <= value <= rule['maximum']):
            raise ValueError(f'{key} no tiene un valor permitido.')
    if kind in ('brightness', 'volume') and len(inputs) != 1:
        raise ValueError('Indica un solo cambio.')
    if kind == 'power' and 'delay_s' in inputs and inputs['action'] not in _POWER:
        raise ValueError('Solo apagar y reiniciar llevan cuenta atrás.')
    if kind == 'close_tabs':
        from .desktop import _validate_window_ref
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if inputs['count'] >= inputs['total']:
            raise ValueError('Siempre dejo al menos una pestaña abierta.')


def _span(seconds):
    return f'{seconds // 60} minutos' if seconds > 60 and not seconds % 60 else f'{seconds} segundos'


def _wired():
    """True when Windows would reach the internet through a network cable right now."""
    import socket
    import psutil
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))  # UDP connect only asks Windows for the route: nothing is sent
            address = probe.getsockname()[0]
    except OSError:
        return False
    return any(name.casefold().startswith('ethernet') and any(row.address == address for row in rows)
               for name, rows in psutil.net_if_addrs().items())


def owner_question(command_id, inputs):
    """What the owner hears before this order; empty for the ones that never need his word."""
    if command_id == 'axx.desktop.radio':
        name = _RADIOS[inputs['radio']][1]
        if inputs['on']:
            return f'¿Enciendo {name}?'
        if inputs['radio'] == 'bluetooth':
            return 'Si apago el Bluetooth se desconectan los audífonos, el teclado o el mouse que lo usen. ¿Lo apago?'
        return '¿Apago el Wi-Fi?' if _wired() else ('Si apago el Wi-Fi, LIVE, los Acts en la nube y el teléfono se quedan sin conexión. ¿Lo apago?')
    if command_id == 'axx.desktop.power' and inputs['action'] != 'cancel':
        if inputs['action'] == 'sleep':
            return 'Se detienen LIVE y las tareas. ¿Suspendo la computadora ahora?'
        return (f'¿{_POWER[inputs["action"]][0].capitalize()} la computadora? Tendrás {_span(inputs.get("delay_s", SHUTDOWN_DELAY[2]))} '
                'para guardar o decir «cancela el apagado».')
    if command_id == 'axx.desktop.tabs.close':
        many = 'una pestaña' if inputs['count'] == 1 else f'{inputs["count"]} pestañas'
        return f'¿Cierro {many}{" y dejo la que está delante" if inputs["keep_active"] else ""}?'
    if command_id == 'axx.desktop.brightness':
        return f'¿Pongo el brillo al {inputs["percent"]} %?' if 'percent' in inputs else f'¿{"Subo" if inputs["delta"] > 0 else "Bajo"} el brillo?'
    if command_id == 'axx.desktop.lock':
        return '¿Bloqueo la sesión?'
    if command_id == 'axx.desktop.settings':
        page = {'energia': 'energía', 'microfono': 'micrófono', 'camara': 'cámara'}.get(inputs['page'], inputs['page'])
        return f'¿Abro la configuración de {page}?'
    return ''


def _done(message, verification, **output):
    return {'success': True, 'output': {'message': message, **output}, 'evidence': {'verification': verification, 'accepted': True}}


@contextmanager
def _screens():
    """Every screen whose brightness Windows can change, as (read, write); write returns the level it asked for."""
    import pythoncom
    import win32com.client
    screens, handles = [], []
    with suppress(pythoncom.com_error):  # never closed: releasing these objects on a thread without COM would crash
        pythoncom.CoInitialize()
    try:
        try:
            wmi = win32com.client.GetObject(r'winmgmts:\\.\root\WMI')
            panels = {row.InstanceName: row for row in wmi.ExecQuery('SELECT * FROM WmiMonitorBrightness WHERE Active=TRUE')}
            methods = [row for row in wmi.ExecQuery('SELECT * FROM WmiMonitorBrightnessMethods WHERE Active=TRUE') if row.InstanceName in panels]
        except pythoncom.com_error:
            methods = []  # a PC without a built-in panel answers «not supported»
        for method in methods:
            def read(name=method.InstanceName):
                return next(int(row.CurrentBrightness) for row in wmi.ExecQuery('SELECT * FROM WmiMonitorBrightness') if row.InstanceName == name)

            def write(percent, method=method, levels=tuple(panels[method.InstanceName].Level or ())):
                level = min(levels, key=lambda value: abs(value - percent), default=percent)
                given = method.Methods_('WmiSetBrightness').InParameters.SpawnInstance_()
                given.Properties_('Timeout').Value, given.Properties_('Brightness').Value = 0, int(level)
                method.ExecMethod_('WmiSetBrightness', given)
                return int(level)
            screens.append((read, write))

        class PhysicalMonitor(ctypes.Structure):
            _pack_ = 1
            _fields_ = [('handle', wintypes.HANDLE), ('description', wintypes.WCHAR * 128)]

        monitors = []
        found = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)(
            lambda monitor, *_: monitors.append(monitor) or True)
        with suppress(OSError):  # some Windows editions come without it, and then there is no monitor to ask
            dxva = ctypes.WinDLL('dxva2', use_last_error=True)
            ctypes.WinDLL('user32').EnumDisplayMonitors(None, None, found, 0)
        for monitor in monitors:
            count = wintypes.DWORD()
            if not dxva.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(monitor), ctypes.byref(count)) or not count.value:
                continue
            rows = (PhysicalMonitor * count.value)()
            if not dxva.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(monitor), count, rows):
                continue
            for row in rows:
                handle = wintypes.HANDLE(row.handle)
                handles.append(handle)

                def limits(handle=handle):
                    low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
                    for _ in range(3):  # a monitor often misses the first question over its cable
                        if dxva.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) and high.value > low.value:
                            return low.value, now.value, high.value
                        time.sleep(.05)
                    return None

                def read(limits=limits):
                    if not (seen := limits()):
                        raise OSError('El monitor dejó de responder.')
                    return round(100 * (seen[1] - seen[0]) / (seen[2] - seen[0]))

                def write(percent, handle=handle, limits=limits):
                    if not (seen := limits()) or not dxva.SetMonitorBrightness(handle, seen[0] + round((seen[2] - seen[0]) * percent / 100)):
                        raise OSError('El monitor no aceptó el cambio.')
                    return percent
                if limits():
                    screens.append((read, write))
        yield screens
    finally:
        for handle in handles:
            dxva.DestroyPhysicalMonitor(handle)


def _brightness(inputs):
    import pywintypes
    levels, refused = [], 0
    with _screens() as screens:
        if not screens:
            raise ValueError('Esta pantalla no deja cambiar el brillo desde Windows; usa los botones del monitor.')
        for read, write in screens:
            try:
                before = read()
                if 'percent' in inputs:
                    target = inputs['percent'] and max(BRIGHTNESS_FLOOR, inputs['percent'])
                else:
                    target = min(100, max(min(before, BRIGHTNESS_FLOOR), before + inputs['delta']))
                asked, deadline = write(target), time.monotonic() + 1.5
                while abs((after := read()) - asked) > 2 and time.monotonic() < deadline:
                    time.sleep(.1)
            except (OSError, StopIteration, pywintypes.com_error):
                refused += 1
                continue
            if abs(after - asked) > 2:
                refused += 1
            else:
                levels.append(after)
    if not levels:
        raise ValueError('La pantalla no aceptó el cambio de brillo.')
    return _done(f'Brillo al {levels[0]} %.' + (' Una pantalla no lo permitió.' if refused == 1 else f' {refused} pantallas no lo permitieron.' if refused else ''),
                 'display_brightness_readback', percent=levels[0], screens=len(levels), refused=refused)


def _volume(inputs):
    from .desktop import _audio_output_state
    level = inputs.get('level')
    after = _audio_output_state(level=level, muted=inputs['muted'] if level is None else False if level else None)
    if after is None:
        raise ValueError('No encontré una salida de sonido para cambiar el volumen.')
    percent = round(after['volume'] * 100)
    if level is not None and abs(percent - level) > 1 or level is None and after['muted'] is not inputs['muted']:
        raise ValueError('Windows no aplicó el cambio de volumen.')
    return _done(f'Volumen al {percent} %.' if level is not None else 'Silencié el sonido.' if inputs['muted'] else f'Volvió el sonido, al {percent} %.',
                 'audio_endpoint_readback', volume=percent, muted=after['muted'])


# Windows only hands its radios to its own runtime. The text never changes: which radio and what to do arrive as enum names.
_RADIO_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime]
$asTask = @([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Radio($operation, [type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    if (-not $task.Wait(8000)) { throw 'timeout' }
    $task.Result
}
function Get-Radio {
    @(Wait-Radio ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) | Where-Object { $_.Kind -eq $kind })
}
$kind = [Windows.Devices.Radios.RadioKind]$env:AXX_RADIO_KIND
$access = 'Allowed'
$before = @(Get-Radio | ForEach-Object { $_.State.ToString() })
if ($env:AXX_RADIO_STATE -and $before.Count) {
    $state = [Windows.Devices.Radios.RadioState]$env:AXX_RADIO_STATE
    $access = (Wait-Radio ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])).ToString()
    if ($access -eq 'Allowed') {
        foreach ($radio in Get-Radio) {
            if ($radio.State -ne $state) { $access = (Wait-Radio ($radio.SetStateAsync($state)) ([Windows.Devices.Radios.RadioAccessStatus])).ToString() }
        }
    }
    for ($i = 0; $i -lt 20 -and @(Get-Radio | Where-Object { $_.State -ne $state }).Count; $i++) { Start-Sleep -Milliseconds 150 }
}
@{ access = $access; before = $before; after = @(Get-Radio | ForEach-Object { $_.State.ToString() }) } | ConvertTo-Json -Compress
'''


def _radio_state(kind, state=''):
    """Run the fixed script; an empty ``state`` only reads."""
    import json
    if kind not in {row[0] for row in _RADIOS.values()} or state not in ('', 'On', 'Off'):
        raise ValueError('Radio desconocida.')
    powershell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        done = subprocess.run([str(powershell), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _RADIO_SCRIPT],
                              env={**os.environ, 'AXX_RADIO_KIND': kind, 'AXX_RADIO_STATE': state}, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        seen = json.loads(done.stdout.decode('utf-8', 'replace')) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        seen = None
    if not isinstance(seen, dict) or not isinstance(seen.get('before'), list) or not isinstance(seen.get('after'), list):
        return None
    return seen


def _radio(inputs):
    from .windows_automation import UncertainEffect
    (kind, name), state = _RADIOS[inputs['radio']], 'On' if inputs['on'] else 'Off'
    seen = _radio_state(kind, state)
    if seen is None:
        raise UncertainEffect(f'Windows no me dijo cómo quedó {name}. Míralo en la barra de tareas.')
    if not seen['before']:
        raise ValueError(f'No encontré {name[3:]} en esta computadora.')
    if seen['access'].startswith('Denied'):
        raise ValueError(f'Windows no me deja cambiar {name}. Permítelo en Configuración, Privacidad y seguridad, Radios.')
    # A radio the machine itself disabled, or that vanished once off, is off too.
    if set(seen['after']) - {'Off', 'Disabled'} if state == 'Off' else set(seen['after']) != {state}:
        raise ValueError(f'{name[0].upper() + name[1:]} sigue {"apagado" if inputs["on"] else "encendido"}; revisa el modo avión o el interruptor del equipo.')
    word = 'encendido' if inputs['on'] else 'apagado'
    return _done(f'{name[0].upper() + name[1:]} ya estaba {word}.' if set(seen['before']) == {state} else f'Listo, {name} quedó {word}.',
                 'radio_state_readback', radio=inputs['radio'], on=inputs['on'])


def _session_locked():
    from .desktop_input import _interactive_session
    from .windows_automation import _windows_api
    try:
        _interactive_session(*_windows_api(), os.getpid())
    except ValueError:
        return True
    return False


def _lock():
    from .windows_automation import UncertainEffect
    if not ctypes.WinDLL('user32', use_last_error=True).LockWorkStation():
        raise ValueError('Windows no aceptó bloquear la sesión.')
    deadline = time.monotonic() + 3
    while not _session_locked():
        if time.monotonic() >= deadline:
            raise UncertainEffect('Le pedí a Windows bloquear la sesión, pero no vi que se bloqueara.')
        time.sleep(.1)
    return _done('Bloqueé la sesión.', 'session_locked_readback')


def _allow_shutdown():
    """Switch on the shutdown right every signed-in owner already has; never administrator rights."""
    import win32api
    import win32con
    import win32security
    with suppress(win32security.error):  # without it Windows refuses the order itself, and that is what he hears
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_ADJUST_PRIVILEGES | win32con.TOKEN_QUERY)
        win32security.AdjustTokenPrivileges(token, False, [(win32security.LookupPrivilegeValue(None, 'SeShutdownPrivilege'), win32con.SE_PRIVILEGE_ENABLED)])


def _start_countdown(message, seconds, restart):
    """0 when Windows accepted, else its error code. Never forces programs to close."""
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    call = api.InitiateSystemShutdownExW
    call.argtypes = [wintypes.LPWSTR, wintypes.LPWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.BOOL, wintypes.DWORD]
    return 0 if call(None, message, seconds, False, restart, 0x80000000) else ctypes.get_last_error() or -1


def _stop_countdown():
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    api.AbortSystemShutdownW.argtypes = [wintypes.LPWSTR]
    return 0 if api.AbortSystemShutdownW(None) else ctypes.get_last_error() or -1


def _suspend():
    call = ctypes.WinDLL('powrprof', use_last_error=True).SetSuspendState
    call.argtypes, call.restype = [wintypes.BOOLEAN] * 3, wintypes.BOOLEAN  # one byte: read as an int, a «no» can look like a «yes»
    return bool(call(False, False, False))


def _power(inputs):
    action = inputs['action']
    _allow_shutdown()
    if action == 'cancel':
        if (code := _stop_countdown()) == 1116:
            raise ValueError('No hay ningún apagado en marcha.')
        if code:
            raise ValueError(f'Windows no canceló el apagado (código {code}).')
        return _done('Cancelé la cuenta atrás; la computadora sigue encendida.', 'windows_accepted', action=action)
    if action == 'sleep':
        answer = []
        # shortcut: Windows has no sleep countdown and answers only after waking up; add one of our own if he asks for it.
        waiting = threading.Thread(target=lambda: answer.append(_suspend()), daemon=True, name='axx-suspend')
        waiting.start()
        waiting.join(2)
        if answer == [False]:
            raise ValueError('Windows no aceptó suspender la computadora.')
        return _done('Windows aceptó suspender la computadora.', 'windows_accepted', action=action)
    seconds, will = inputs.get('delay_s', SHUTDOWN_DELAY[2]), _POWER[action][1]
    code = _start_countdown(f'AXX: esta computadora se {will} en {_span(seconds)}. Guarda tu trabajo.', seconds, action == 'restart')
    if code == 1190:
        raise ValueError('Ya hay un apagado en marcha. Di «cancela el apagado» si no lo quieres.')
    if code:
        raise ValueError(f'Windows no aceptó la orden (código {code}).')
    return _done(f'Windows aceptó: se {will} en {_span(seconds)}. Di «cancela el apagado» para pararlo.', 'windows_accepted',
                 action=action, delay_s=seconds)


def _close_tabs(inputs, control):
    from .windows_automation import focus_window, list_windows, locate_tabs, process_name, process_started
    if control is None:
        raise ValueError('El dueño de entrada de Windows no está conectado.')
    window_id, pid, count = int(inputs['window_id'], 16), inputs['pid'], inputs['count']
    browser_process = process_name(pid).casefold()
    if browser_process not in _BROWSER_PROCESS_NAMES:
        raise ValueError('La ventana observada no pertenece a un navegador compatible; no cerré ninguna pestaña.')
    birth = process_started(pid)
    if not isinstance(birth, str) or not birth.isdecimal() or len(birth) > 24:
        raise ValueError('No pude confirmar la instancia observada del navegador; no cerré ninguna pestaña.')
    focus_window(window_id, pid, control=control, expected_process_started=birth)

    def look(left):
        control.renew()
        observed = locate_tabs(window_id, pid, cancelled=control)
        if (observed.get('window_id') != window_id or observed.get('pid') != pid
                or observed.get('process_started') != birth):
            raise ValueError('Cambió la instancia de la ventana; no cerré más pestañas.')
        rows = observed.get('tabs')
        if (not isinstance(rows, list) or any(not isinstance(row, dict)
                or not isinstance(row.get('control_id'), str) or type(row.get('selected')) is not bool for row in rows)):
            raise ValueError('La observación de pestañas no es válida; no cerré más pestañas.')
        active = [row['control_id'] for row in rows if row['selected']]
        return active[0] if len(rows) == left and len(active) == 1 else None

    def press(key, settled):
        if process_name(pid).casefold() != browser_process or process_started(pid) != birth:
            raise ValueError('cambió la instancia del navegador')
        if not any(row['foreground'] and row['window_id'] == window_id and row['pid'] == pid for row in list_windows()):
            raise ValueError('cambió la ventana de delante')
        control.events([{'type': 'key', 'key': name, 'down': down} for name, down in (('Control', True), (key, True), (key, False), ('Control', False))])
        deadline = time.monotonic() + 3
        while not (active := settled()):
            if time.monotonic() >= deadline:
                raise ValueError('el navegador no mostró el cambio esperado')
            time.sleep(.1)
        return active

    closed, why = 0, ''
    active = keep = look(inputs['total'])
    if not active:
        raise ValueError('Cambiaron las pestañas desde que te pregunté; no cerré ninguna.')
    try:
        while closed < count:
            left = inputs['total'] - closed
            if inputs['keep_active'] and active == keep:
                press('Tab', lambda: (seen := look(left)) != keep and seen)
            active = press('W', lambda: look(left - 1))
            closed += 1
    except (OSError, ValueError) as exc:
        why = str(exc).rstrip('.')
        with suppress(OSError, ValueError):  # the last press may have landed after he took the mouse back
            closed = max(closed, min(count, inputs['total'] - len(locate_tabs(window_id, pid)['tabs'])))
    output = {'closed': closed, 'requested': count}
    if why:
        return {'success': False, 'output': output, 'error': f'Cerré {closed} de {count} pestañas y paré: {why}.',
                'evidence': {'verification': 'browser_tab_count_readback', 'accepted': False}}
    return _done('Cerré una pestaña.' if closed == 1 else f'Cerré {closed} pestañas.', 'browser_tab_count_readback', **output)


def run(kind, inputs, control=None):
    if kind == 'close_tabs':
        return _close_tabs(inputs, control)
    if kind in ('lock', 'power'):
        return _lock() if kind == 'lock' else _power(inputs)
    return {'brightness': _brightness, 'volume': _volume, 'radio': _radio}[kind](inputs)
