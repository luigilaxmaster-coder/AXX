"""A pretend PC for LIVE orders: real language, resolver, LIVE service, permission broker and command approvals; fake windows, programs and effects."""
from contextlib import ExitStack
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from backend.actions import desktop, desktop_window_state, windows_apps, windows_automation, windows_system
from backend.actions.executor import ActionExecutor
from backend.chat_store import ChatStore
from backend.commands import CommandService
from backend.live.runtime_adapter import LiveActionRuntime
from backend.live.service import LiveService
from backend.permission_broker import UnifiedPermissionBroker
from backend.tests.test_freefall_live import FakeASR, FakeClock, create_attached
from backend.tests.test_project_simplicity import _FakeComputer, _FakeSentinel
from backend.workspaces import auto_window

PROGRAMS = '''Administrador de tareas;Antigravity;Antigravity IDE;AutoCAD 2025;Bloc de notas;Blender 4.5;Brave;Calculadora;ChatGPT;Claude;
Configuración;Correo;Cámara;Discord;Epic Games Launcher;Excel;Explorador de archivos;Fotos;Google Chrome;Google Drive;Grabadora de sonido;
Herramienta Recortes;Microsoft Clipchamp;Microsoft Edge;Microsoft Store;Microsoft Teams;OBS Studio;Obsidian;Outlook;Paint;Photoshop;
PowerPoint;Reloj;SketchUp 2024;Spotify;Steam;Símbolo del sistema;Telegram;Terminal;Uninstall Blender;Visual Studio Code;Visual Studio Installer;
WhatsApp;Windows PowerShell;Word;WSL Settings;Git CMD;Zoom Workplace'''.replace('\n', '').split(';')
# The browser title names other programs on purpose: closing «Spotify» must never close it.
WINDOWS = [(11, 'notepad.exe', 'Lista de Spotify y Word - Bloc de notas'), (12, 'chrome.exe', 'Antigravity, Spotify y Excel - YouTube - Google Chrome'),
           (13, 'spotify.exe', 'Juan Luis Guerra - Ojalá que llueva café'), (14, 'winword.exe', 'Carta a Discord.docx - Word'),
           (15, 'whatsapp.exe', 'WhatsApp'), (16, 'calculatorapp.exe', 'Calculadora'), (17, 'antigravity.exe', 'chrome - Antigravity')]
NAMES = {number + 1000: process for number, process, _ in WINDOWS}
BUTTONS = [{'control_id': str(number) * 64, 'name': name, 'control_type': 'ControlType.' + kind, 'enabled': True, 'offscreen': False,
            'bounds': {'x': 100 + 50 * number, 'y': 100, 'width': 40, 'height': 20}}
           for number, (name, kind) in enumerate((('Enviar', 'Button'), ('Aceptar', 'Button'), ('Iniciar sesión', 'Hyperlink'), ('Pagar', 'Button'),
                                                  ('Gatitos - YouTube', 'TabItem'), ('Descargas', 'Button'), ('Descargas', 'Hyperlink')), 1)]
BUTTONS += [{'control_id': letter * 64, 'name': name, 'control_type': 'ControlType.' + kind, 'enabled': True, 'offscreen': False, 'state': state,
             'bounds': {'x': 700, 'y': 100 + 40 * number, 'width': 40, 'height': 20}}
            for number, (letter, name, kind, state) in enumerate((('a', 'Recordarme', 'CheckBox', {'Toggle': 'Off'}), ('b', 'Sonido', 'CheckBox', {'Toggle': 'On'}),
                                                                  ('c', 'Pagar automáticamente', 'CheckBox', {'Toggle': 'Off'}), ('d', 'Modo oscuro', 'RadioButton', {'SelectionItem': False})))]

BUTTONS += [{'control_id': letter * 64, 'name': name, 'control_type': 'ControlType.Button', 'enabled': True, 'offscreen': False,
             'bounds': {'x': x, 'y': 700, 'width': 40, 'height': 20}} for letter, name, x in (('8', 'Siete', 1000), ('9', 'Más', 1100), ('0', 'Es igual a', 1200))]


def box(letter, name, **more):
    return {'control_id': letter * 64, 'name': name, 'control_type': 'ControlType.Edit', 'enabled': True, 'offscreen': False, 'read_only': False,
            'focused': False, 'bounds': {'x': 200, 'y': 500, 'width': 300, 'height': 30}, **more}


# The code editor beside the chat, the address bar beside nothing, and a window whose only box is a password.
BOXES = {11: [box('e', 'Editor de texto', control_type='ControlType.Document')], 12: [box('f', 'Barra de direcciones y de búsqueda'), box('0', 'Nombre')],
         14: [box('1', 'Carta a Discord', control_type='ControlType.Document')], 15: [box('2', 'Buscar un chat o iniciar uno nuevo'), box('3', 'Escribe un mensaje')],
         13: [box('4', 'Contraseña')], 17: [box('5', 'main.py'), box('6', 'Terminal 1, PowerShell', focused=True), box('7', 'Message input')]}
MONITORS = [{'x': 0, 'y': 0, 'width': 1920, 'height': 1080}, {'x': 1920, 'y': 0, 'width': 1920, 'height': 1080}]


def observe(hwnd, pid, cancelled=None):
    title = next(title for number, _, title in WINDOWS if number == hwnd)
    return {'window_title': title, 'observation': {
        'observation_id': f'obs-{hwnd}', 'window_id': hwnd, 'pid': pid, 'foreground_window_id': 11, 'focus_hwnd': 5,
        'window_bounds': {'x': 100, 'y': 100, 'width': 800, 'height': 600}, 'monitors': MONITORS, 'minimized': False}}


def find(hwnd, pid, names=(), *, editable=False, **_):
    from backend.actions.smart_pointing import _clean_label
    rows = BOXES.get(hwnd, []) if editable else [row for row in BUTTONS if not names or any(name in _clean_label(row['name']) for name in names)]
    return {**observe(hwnd, pid), 'controls': rows, 'truncated': False, 'searched': 50, 'tree': 'same'}


class World:
    """`say(text)` returns what AXX would really do: a list of short effects, then «model» if the rest goes to the chat."""

    def __init__(self, mode='auto_safe', granted=True):
        self.mode, self.granted = mode, granted

    def __enter__(self):
        self.stack = ExitStack().__enter__()
        tmp = self.stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        rows = [{'window_id': n, 'pid': n + 1000, 'title': title, 'foreground': n == 11, 'class_name': 'App'} for n, _, title in WINDOWS]
        info = lambda pid: {'process_name': NAMES.get(pid, ''), 'executable': '', 'process_started': 'birth'}
        apps = [{'name': name, 'app_id': 'app!' + name} for name in PROGRAMS]
        for target, name, value in (
                (windows_apps, 'installed_apps', lambda refresh=False: list(apps)), (windows_apps, '_cache', apps),
                # The service renews the list in the background: here it must never become this PC's own programs.
                (windows_apps, 'warm', lambda: None), (windows_apps, '_read_inventory', lambda refresh: list(apps)),
                (windows_automation, 'list_windows', lambda *a, **k: [dict(row) for row in rows]),
                (windows_automation, 'process_name', lambda pid: NAMES.get(pid, '')),
                (windows_automation, 'process_started', lambda pid: 'birth'),
                (windows_automation, 'locate_tabs', lambda hwnd, pid, **k: {'tabs': [{'control_id': str(n) * 64, 'selected': n == 2} for n in range(1, 6)]}),
                (windows_system, '_wired', lambda: False),
                (windows_automation, 'read_window_title', lambda hwnd: next(t for n, _, t in WINDOWS if n == hwnd)),
                (windows_automation, 'inspect_controls', lambda hwnd, pid, **k: {**observe(hwnd, pid), 'controls': BUTTONS}),
                (windows_automation, 'find_named', find),
                (desktop_window_state, 'observe_window_state', observe), (auto_window, '_process_info', info),
                (desktop, 'user_folder', lambda name: 'C:\\Users\\demo\\' + name)):
            self.stack.enter_context(patch.object(target, name, value))
        state = str(Path(tmp) / 'state.db')
        executor = ActionExecutor(state, Path(tmp) / 'artifacts')
        commands = CommandService(executor)
        self.commands, self.done, self.events = commands, [], []

        chats = ChatStore(state)
        self.chat = chats.mutate('create', {})['id']
        if self.mode != 'auto_safe':
            row = chats.get(self.chat)
            chats.mutate('update', {'id': self.chat, 'memory_scope': row['memory_scope'], 'command_mode': self.mode, 'confirm_unrestricted': True})
        broker, computer, sentinel = UnifiedPermissionBroker(state), _FakeComputer(), _FakeSentinel()
        if self.granted:
            broker.authorize(self.chat, {'mode': 'assistant', 'scope': 'desktop', 'all_apps': True, 'duration_minutes': 60},
                             computer_use=computer, sentinel=sentinel, connect_id=self.chat)
        tools = {adapter['tool']: command for command, adapter in commands.adapters.items()}

        def act(tool, inputs, action_id, **_admission):
            """The last inch, where Windows would act."""
            self.done.append(effect(tools[tool], inputs))
            return {'state': 'succeeded', 'postconditions_passed': True, 'output': {}, 'evidence': {'ready_for_action': True}, 'duration_ms': 1,
                    'dispatch_status': 'delivered', 'effect_status': 'confirmed'}

        self.stack.enter_context(patch.object(executor, 'execute_action', act))
        runtime = SimpleNamespace(permissions=broker, computer_use=computer, sentinel=sentinel)
        hands = LiveActionRuntime(commands, chats, runtime_getter=lambda: runtime)
        clock = FakeClock()
        self.live = LiveService(tmp, state, transcription=FakeASR(final=''), action_executor=hands.execute,
                                action_resolver=hands.resolve, broker_getter=lambda: broker, clock=clock,
                                config_getter=lambda: {'providers': []}, wall_clock=clock.wall)
        for service in (chats, executor, commands, broker, self.live):
            self.stack.callback(service.close)
        return self

    def __exit__(self, *error):
        return self.stack.__exit__(*error)

    def start(self):
        return create_attached(self.live, self.events, self.chat)

    def say(self, text, answer='sí'):
        self.done.clear(); self.events.clear()
        auto_window.clear_targets() if hasattr(auto_window, 'clear_targets') else None
        sid = self.start()
        self.live.handle_text(sid, text)
        self.asked = 0
        while answer and self.live.session(sid).awaiting_yes:
            self.asked += 1
            self.live.handle_text(sid, answer)
        heard = {event['type']: event for event in self.events}
        self.spoken = [event.get('text') for event in self.events if event['type'] == 'assistant_reply']
        self.live.stop_session(sid)
        out = list(self.done)
        if 'followup_requested' in heard:
            out.append('go_on' if any(e['type'] == 'followup_requested' and e.get('source') == 'continue' for e in self.events) else 'model')
        if 'paused' in heard or 'work_cancelled' in heard:
            out.append('pause')
        if 'clarification_required' in heard:
            out.append('ask')
        if any(kind in heard for kind in ('action_failed', 'needs_observation')):
            out.append('explain')
        return out


def effect(command, inputs):
    name = command.removeprefix('axx.desktop.').removeprefix('axx.')
    if command == 'axx.desktop.input':
        detail = {'scroll': 'down' if inputs.get('delta_y', 0) < 0 else 'up', 'hotkey': '+'.join(inputs.get('keys', [])),
                  'type_text': inputs.get('text', ''), 'click': inputs.get('x')}.get(inputs['action'])
        if inputs['action'] in ('type_into', 'paste_into'):
            place = next(row['name'] for row in BOXES[inputs['window_id']] if row['control_id'] == inputs['control_id'])
            detail = f"{place}:{inputs.get('text', '')}" + (':enviar' if inputs['send'] else '')
        return f"{inputs['action']}:{detail}"
    if command == 'axx.desktop.state':
        return f"check:{next(row['name'] for row in BUTTONS if row['control_id'] == inputs['control_id'])}:{inputs['state']['value']}"
    if name in ('installed_app', 'open_app'):
        return 'open:' + (inputs.get('app') or inputs['app_id'].removeprefix('app!'))
    if name in ('window.close', 'window.focus', 'window.state'):
        process = NAMES.get(inputs['pid'], '?').removesuffix('.exe')
        return f"{name.removeprefix('window.')}:{process}" + (':' + inputs['action'] if name == 'window.state' else '')
    if name == 'tabs.close' and 'keep_name' in inputs:
        return f"tabs.close:{inputs['count']}:dejo {inputs['keep_name']}"
    if name == 'file.find':
        return 'file.find:' + inputs['pattern']
    return f"{name}:" + '|'.join(str(value) for value in inputs.values())
