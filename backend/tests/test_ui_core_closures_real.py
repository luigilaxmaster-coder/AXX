"""Real Windows UIA + Sentinel + LiveGuide + ComputerUse + Multi-Domain Workshop closures.

Exercises native compiled WPF desktop windows (no mocked UIA trees) alongside
CapabilityWorkshop multi-domain execution and quarantine enforcement.
"""
from __future__ import annotations

import ctypes
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

from backend.action_learning import ActionLearning
from backend.actions import windows_automation as uia
from backend.actions.executor import ActionExecutor
from backend.agents import reflex
from backend.agents.events import EventHub
from backend.agents.live_guide import LiveGuide
from backend.capability_workshop import CapabilityWorkshop
from backend.chat_store import ChatStore
from backend.commands import CommandService
from backend.computer_use import ComputerUse, ComputerUseTool
from backend.evolution_flags import EvolutionFeatureFlags
from backend.magic_pen import monitors, physical_dpi_context
from backend.sentinel import SentinelService

_WPF_CS = r"""
using System;
using System.IO;
using System.Threading;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;

public class ProbeHostWindow {
    [STAThread]
    public static void Main(string[] args) {
        string title = args.Length > 0 ? args[0] : "AXX_WPF_ALPHA";
        var win = new Window { Title = title, Width = 460, Height = 290, Left = 120, Top = 120 };
        var panel = new StackPanel { Margin = new Thickness(16) };
        var status = new TextBlock { Name = "EstadoTexto", Text = "Estado inicial" };
        var input = new TextBox { Name = "EntradaPrincipal", Text = "Valor Inicial" };
        AutomationProperties.SetName(input, "EntradaPrincipal");
        var toggle = new CheckBox { Name = "CheckConfirmar", Content = "Confirmar" };
        var apply = new Button { Name = "BotonAplicar", Content = "Aplicar" };
        apply.Click += (s, e) => {
            status.Text = string.IsNullOrWhiteSpace(input.Text) ? "Error: entrada vacia" : ("Aplicado: " + input.Text);
        };
        panel.Children.Add(status);
        panel.Children.Add(input);
        panel.Children.Add(toggle);
        panel.Children.Add(apply);
        win.Content = panel;

        var readerThread = new Thread(() => {
            string line;
            while ((line = Console.In.ReadLine()) != null) {
                string cmd = line;
                win.Dispatcher.Invoke(() => {
                    if (cmd.StartsWith("SET_TEXT:")) {
                        input.Text = cmd.Substring("SET_TEXT:".Length);
                    } else if (cmd == "CLICK_APPLY") {
                        status.Text = string.IsNullOrWhiteSpace(input.Text) ? "Error: entrada vacia" : ("Aplicado: " + input.Text);
                    } else if (cmd == "TOGGLE_CHECK") {
                        toggle.IsChecked = !(toggle.IsChecked ?? false);
                    } else if (cmd == "FOCUS_WINDOW") {
                        win.Activate(); input.Focus();
                    } else if (cmd == "CLOSE") {
                        win.Close();
                    }
                });
                if (cmd == "CLOSE") break;
            }
        });
        readerThread.IsBackground = true;
        readerThread.Start();

        var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(30) };
        timer.Tick += (s, e) => win.Close();
        timer.Start();
        new Application().Run(win);
    }
}
"""


def _compile_wpf_host(target_dir: Path) -> Path:
    exe = target_dir / 'axx_wpf_probe_host.exe'
    src = target_dir / 'ProbeHostWindow.cs'
    src.write_text(_WPF_CS, encoding='utf-8')
    csc = r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    wpf = r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\WPF'
    subprocess.check_call(
        [
            csc, '/nologo', '/target:winexe', f'/out:{exe}',
            '/reference:System.dll', '/reference:System.Xaml.dll',
            f'/reference:{wpf}\\PresentationFramework.dll',
            f'/reference:{wpf}\\PresentationCore.dll',
            f'/reference:{wpf}\\WindowsBase.dll',
            f'/reference:{wpf}\\UIAutomationTypes.dll',
            str(src),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    return exe


def _spawn_window(exe: Path, title: str) -> tuple[subprocess.Popen, dict]:
    proc = subprocess.Popen(
        [str(exe), title],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            windows = uia.list_windows()
        except OSError:
            time.sleep(0.1)
            continue
        matches = [row for row in windows if row['pid'] == proc.pid and title in row['title']]
        if matches:
            return proc, matches[0]
        time.sleep(0.1)
    proc.terminate()
    proc.wait(timeout=5)
    raise AssertionError(f'No apareció la ventana nativa {title}')


def _send_ui_cmd(proc: subprocess.Popen, cmd: str) -> None:
    assert proc.stdin is not None
    proc.stdin.write(cmd + '\n')
    proc.stdin.flush()
    time.sleep(0.15)


@unittest.skipUnless(
    Path(r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe').is_file(),
    'Requiere Windows .NET Framework csc.exe',
)
class RealWin32UiClosuresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._bin_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.exe = _compile_wpf_host(Path(cls._bin_dir.name))

    @classmethod
    def tearDownClass(cls) -> None:
        time.sleep(0.25)
        cls._bin_dir.cleanup()

    def setUp(self) -> None:
        self.procs: list[subprocess.Popen] = []
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / 'state.db'
        self.chats = ChatStore(self.db_path)
        self.hub = EventHub(self.db_path)
        self.flags = EvolutionFeatureFlags(self.db_path)
        for flag in ('omnis_core_v1', 'omnis_sentinel_v1', 'omnis_active_v1'):
            self.flags.set_flag(flag, True, reason='real_uia_closure_suite')
        self.cid = self.chats.mutate('create', {})['id']
        self.sentinel = SentinelService(self.hub, self.flags, SimpleNamespace(config={'providers': []}))

    def tearDown(self) -> None:
        self.sentinel.close()
        self.flags.close()
        self.hub.close()
        self.chats.close()
        for proc in self.procs:
            if proc.poll() is None:
                try:
                    if proc.stdin:
                        proc.stdin.write('CLOSE\n')
                        proc.stdin.flush()
                except OSError:
                    pass
                proc.terminate()
            if proc.stdin:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    def _start_host(self, title: str) -> tuple[subprocess.Popen, dict]:
        proc, win = _spawn_window(self.exe, title)
        self.procs.append(proc)
        return proc, win

    def test_f001_s002_sentinel_real_wpf_observation_and_reflex_answers(self) -> None:
        proc, win = self._start_host('AXX_WPF_ALPHA')
        grant = self.sentinel.begin({
            'conversation_id': self.cid,
            'window_id': win['window_id'],
            'pid': win['pid'],
            'mode': 'ON_DEMAND',
            'observe': True,
            'retain': False,
            'send_to_provider': False,
        })
        gid = grant['grant_id']
        scene1 = self.sentinel.scene(self.cid, gid, fresh=True)
        ans_win = reflex.answer(scene1, '¿Qué ventana estoy viendo?')
        self.assertIsNotNone(ans_win)
        self.assertEqual(ans_win['model_calls'], 0)
        self.assertIn('AXX_WPF_ALPHA', ans_win['content'])
        ans_act = reflex.answer(scene1, '¿Qué estoy haciendo?')
        self.assertIn('Confirmar', ans_act['content'])
        self.assertEqual(reflex.answer(scene1, '¿Qué cambió?')['kind'], 'changes')

        _send_ui_cmd(proc, 'SET_TEXT:')
        _send_ui_cmd(proc, 'CLICK_APPLY')

        self.sentinel.observe(self.cid, gid)
        scene2 = self.sentinel.scene(self.cid, gid, fresh=False)
        ans_diff = reflex.answer(scene2, '¿Qué cambió?')
        ans_err = reflex.answer(scene2, '¿Qué errores hay?')
        self.assertGreater(scene2['transition']['counts']['changed'] + scene2['transition']['counts']['added'], 0)
        self.assertIn('Desde la escena anterior', ans_diff['content'])
        self.assertTrue(scene2['visible_error_indicators'])
        self.assertIn('Error: entrada vacia', ans_err['content'])

    def test_f003_d004_live_guide_multi_window_dpi_and_minimize_guard(self) -> None:
        proc_a, win_a = self._start_host('AXX_WPF_ALPHA')
        _, win_b = self._start_host('AXX_WPF_BETA')
        targets = self.sentinel.targets()
        seen_ids = {row['window_id'] for row in targets['windows']}
        self.assertIn(win_a['window_id'], seen_ids)
        self.assertIn(win_b['window_id'], seen_ids)

        # The second fixture owns focus after launch. LiveGuide deliberately
        # refuses to confirm the user's steps in a background window.
        _send_ui_cmd(proc_a, 'FOCUS_WINDOW')
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if uia.observe_geometry(win_a['window_id'])['foreground_window_id'] == win_a['window_id']:
                break
            time.sleep(0.05)
        self.assertEqual(uia.observe_geometry(win_a['window_id'])['foreground_window_id'], win_a['window_id'],
                         'The owned fixture must gain focus; never bypass the production foreground guard')

        mons = monitors()
        self.assertTrue(mons and all(m['width'] > 0 and m['height'] > 0 for m in mons))
        with physical_dpi_context():
            pass

        grant = self.sentinel.begin({
            'conversation_id': self.cid,
            'window_id': win_a['window_id'],
            'pid': win_a['pid'],
            'mode': 'ON_DEMAND',
            'observe': True,
            'retain': False,
            'send_to_provider': False,
        })
        gid = grant['grant_id']
        guide = LiveGuide(self.sentinel, self.flags)
        plan = {
            'schema_version': '1.0',
            'kind': 'guide',
            'goal': 'Completar entrada y aplicar en ventana nativa',
            'steps': [
                {
                    'id': 'g1',
                    'instruction': 'Introduce AXX_LIVE_99 en EntradaPrincipal',
                    'target': {'name': 'EntradaPrincipal', 'automation_id': 'EntradaPrincipal', 'control_type': 'Edit'},
                    'postcondition': {'kind': 'value_changed'},
                },
                {
                    'id': 'g2',
                    'instruction': 'Pulsa Aplicar',
                    'target': {'name': 'Aplicar', 'control_type': 'Button'},
                    'postcondition': {'kind': 'exists', 'target': {'name': 'Aplicado: AXX_LIVE_99', 'control_type': 'Text'}},
                },
            ],
        }
        started = guide.start(self.cid, gid, plan)
        self.assertFalse(started['input_allowed'])
        t1 = guide.tick(self.cid, started['guide_id'])
        self.assertEqual(t1['state'], 'WAITING_USER')
        if not t1['window']['foreground']:
            self.assertIsNone(t1['bounds'])

        _send_ui_cmd(proc_a, 'SET_TEXT:AXX_LIVE_99')
        self.sentinel.observe(self.cid, gid)
        t2 = guide.tick(self.cid, started['guide_id'])
        self.assertEqual(t2['state'], 'STEP_VERIFIED')
        self.assertEqual(t2['verified_step_ids'], ['g1'])

        t2b = guide.tick(self.cid, started['guide_id'])
        self.assertEqual(t2b['state'], 'WAITING_USER')
        _send_ui_cmd(proc_a, 'CLICK_APPLY')
        self.sentinel.observe(self.cid, gid)
        t3 = guide.tick(self.cid, started['guide_id'])
        self.assertEqual(t3['state'], 'STEP_VERIFIED')
        t4 = guide.tick(self.cid, started['guide_id'])
        self.assertEqual(t4['state'], 'VERIFIED')
        self.assertEqual(t4['verified_step_ids'], ['g1', 'g2'])

        ctypes.WinDLL('user32', use_last_error=True).ShowWindow(win_a['window_id'], 6)
        time.sleep(0.2)
        self.assertTrue(uia.observe_geometry(win_a['window_id'])['minimized'])
        with self.assertRaises(ValueError):
            self.sentinel.begin({
                'conversation_id': self.chats.mutate('create', {})['id'],
                'window_id': win_a['window_id'],
                'pid': win_a['pid'],
                'mode': 'ON_DEMAND',
                'observe': True,
                'retain': False,
                'send_to_provider': False,
            })

    def test_s005_computer_use_observe_and_uia_postconditions(self) -> None:
        proc, win = self._start_host('AXX_WPF_CUA')
        executor = ActionExecutor(Path(self.tmp.name) / 'cua_exec.db', Path(self.tmp.name) / 'cua_art')
        commands = CommandService(executor)
        cu = ComputerUse(commands)
        self.addCleanup(executor.close)
        self.addCleanup(commands.close)
        self.addCleanup(cu.close)

        status = cu.begin(self.cid, win['window_id'], win['pid'], scope='window', image_authorized=True, allow_input=False)
        self.assertTrue(status['active'])
        self.assertFalse(status['allow_input'])

        run = {'conversation_id': self.cid, 'request_id': 'req-cua-1', '_cancel': threading.Event(), '_deadline': time.monotonic() + 30}
        with self.assertRaises(ValueError):
            cu.admit('axx_computer_act', {'operation_id': 'op-act-denied', 'action': 'click', 'x': 10, 'y': 10}, run)

        admit = cu.admit('axx_computer_observe', {'operation_id': 'op-obs-1'}, run)
        ticket = admit['inputs']['ticket']
        op_id = admit['operation_id']
        cancel_ev = threading.Event()
        commands.cancel_events[op_id] = cancel_ev
        obs_tool = ComputerUseTool('observe')
        result = obs_tool.execute_with_runtime({'ticket': ticket}, Path(self.tmp.name), cancel_ev, SimpleNamespace(computer_use=cu))
        self.assertTrue(result.success, result.error)
        self.assertTrue(obs_tool.verify_postconditions({'ticket': ticket}, result)[0])
        self.assertGreater(result.output.get('image_width', 0), 0)

        # Validate live control state contracts & native readback postconditions
        inspected = uia.inspect_controls(win['window_id'], win['pid'])
        obs_id = inspected['observation']['observation_id']
        chk = next(c for c in inspected['controls'] if c.get('control_type') == 'ControlType.CheckBox')
        validated_req = uia.validate_control_state(win['window_id'], win['pid'], chk['control_id'], obs_id, 'Toggle', True)
        self.assertEqual(validated_req['pattern'], 'Toggle')
        _send_ui_cmd(proc, 'TOGGLE_CHECK')
        after_chk = next(c for c in uia.inspect_controls(win['window_id'], win['pid'])['controls'] if c.get('control_type') == 'ControlType.CheckBox')
        self.assertEqual((after_chk.get('state') or {}).get('Toggle'), 'On')

        _send_ui_cmd(proc, 'SET_TEXT:POST_CHECK_42')
        inspected2 = uia.inspect_controls(win['window_id'], win['pid'])
        edit_ctrl = next(c for c in inspected2['controls'] if c.get('automation_id') == 'EntradaPrincipal')
        readback = uia.read_control_value(win['window_id'], win['pid'], edit_ctrl['control_id'], inspected2['observation']['observation_id'])
        self.assertEqual(readback['value'], 'POST_CHECK_42')

    def test_f064_s031_workshop_and_skill_memory_two_unseen_domains_with_quarantine(self) -> None:
        executor = ActionExecutor(Path(self.tmp.name) / 'ws_exec.db', Path(self.tmp.name) / 'ws_art')
        commands = CommandService(executor)
        learning = ActionLearning(commands, SimpleNamespace(config={'allow_paid': False}))
        commands.learning = learning
        workshop = CapabilityWorkshop(learning)
        self.addCleanup(executor.close)
        self.addCleanup(commands.close)
        self.addCleanup(learning.close)
        self.addCleanup(workshop.close)

        with self.assertRaises(ValueError):
            workshop.create({
                'kind': 'workflow',
                'title': 'Intento inseguro',
                'objective': 'No debe aceptarse',
                'schema': {'type': 'object', 'properties': {}, 'required': []},
                'templates': [{'command_id': 'axx.shell.powershell', 'inputs': {'command': 'echo hi'}}],
                'sample_inputs': {},
            })

        d1_item = workshop.create({
            'kind': 'python_transform',
            'title': 'Calculador de margen neto',
            'objective': 'Calcula margen bruto y neto determinista sin red ni I/O',
            'schema': {'type': 'object', 'properties': {'revenue': {'type': 'number'}, 'cost': {'type': 'number'}}, 'required': ['revenue', 'cost']},
            'output_schema': {'type': 'object', 'properties': {'margin': {'type': 'number'}, 'margin_pct': {'type': 'number'}}, 'required': ['margin', 'margin_pct']},
            'readme': 'Transformación pura verificada con dos casos límite.',
            'source': (
                "def run(inputs):\n"
                "    rev = float(inputs['revenue'])\n"
                "    cost = float(inputs['cost'])\n"
                "    margin = round(rev - cost, 4)\n"
                "    pct = round((margin / rev) * 100.0, 2) if rev > 0 else 0.0\n"
                "    return {'margin': margin, 'margin_pct': pct}\n"
            ),
            'tests': [
                {'inputs': {'revenue': 250.0, 'cost': 175.0}, 'expected': {'margin': 75.0, 'margin_pct': 30.0}},
                {'inputs': {'revenue': 0.0, 'cost': 50.0}, 'expected': {'margin': -50.0, 'margin_pct': 0.0}},
            ],
        })
        val1 = workshop.validate(d1_item['id'], d1_item['revision'], d1_item['digest'])
        self.assertTrue(val1['self_tests_passed'], val1)
        d1_item = workshop.approve(d1_item['id'], d1_item['revision'], d1_item['digest'], confirmed=True)
        d1_active = workshop.activate(d1_item['id'], d1_item['revision'], d1_item['digest'])
        self.assertEqual(d1_active['state'], 'active')
        prep1 = commands.prepare(d1_active['generated_command_id'], {'revenue': 1200.0, 'cost': 900.0})
        out1 = commands.execute(prep1['operation_id'], approved=True)
        self.assertEqual(out1['state'], 'succeeded')
        self.assertEqual(out1['output']['result'], {'margin': 300.0, 'margin_pct': 25.0})

        d2_item = workshop.create({
            'kind': 'workflow',
            'title': 'Generador de nota técnica',
            'objective': 'Escribe artefacto Markdown con contenido parametrizado',
            'schema': {'type': 'object', 'properties': {'note_path': {'type': 'string'}, 'summary': {'type': 'string'}}, 'required': ['note_path', 'summary']},
            'templates': [{'command_id': 'axx.artifact.write', 'inputs': {'path': '{{note_path}}', 'content': '{{summary}}'}}],
            'sample_inputs': {'note_path': 'closure/sample_a.md', 'summary': '# Prueba Validacion'},
        })
        d2_item = workshop.approve(d2_item['id'], d2_item['revision'], d2_item['digest'], confirmed=True)
        val_plan = workshop.prepare_validation(d2_item['id'], d2_item['revision'], d2_item['digest'], conversation_id='ws-domain-2')
        val_res = learning.execute(val_plan['operation_id'], approved=True)
        self.assertEqual(val_res['state'], 'succeeded')
        d2_active = workshop.activate(d2_item['id'], d2_item['revision'], d2_item['digest'])
        self.assertEqual(d2_active['state'], 'active')
        prep2 = commands.prepare(val_plan['steps'][0]['command_id'], {'path': 'closure/sample_b.md', 'content': '# Reproduccion Real'})
        replay = commands.execute(prep2['operation_id'], approved=True)
        self.assertEqual(replay['state'], 'succeeded')
        self.assertIn('# Reproduccion Real', (Path(self.tmp.name) / 'ws_art' / 'closure' / 'sample_b.md').read_text(encoding='utf-8'))

        revoked = workshop.revoke(d2_active['id'], d2_active['revision'], d2_active['digest'])
        self.assertEqual(revoked['state'], 'revoked')
        with self.assertRaises(ValueError):
            workshop.assert_skill_available(learning.skills.get(d2_active['skill_id'], d2_active['published_skill_version']))
