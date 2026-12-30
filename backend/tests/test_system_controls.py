"""Brightness, volume, radios, lock, power, Settings pages and tabs with a pretend Windows: nothing here touches this PC (FIXTURE)."""
from contextlib import contextmanager
from pathlib import Path
import json
import subprocess
import threading
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.action_learning import ALLOWED
from backend.actions import desktop, windows_automation, windows_system as system
from backend.actions.executor import ActionExecutor
from backend.actions.tools import get_tool
from backend.commands import ADAPTERS, ALWAYS_CONFIRM, CommandService, always_confirm
from backend.live.runtime_adapter import ORDER_COMMANDS
from backend.tests.live_orders_world import World


class RulesTests(unittest.TestCase):
    def test_what_always_asks(self):
        for command, inputs, asks in (
                ('axx.desktop.power', {'action': 'shutdown'}, True), ('axx.desktop.power', {'action': 'restart'}, True), ('axx.desktop.power', {'action': 'sleep'}, True),
                ('axx.desktop.power', {}, True), ('axx.desktop.power', None, True), ('axx.desktop.power', {'action': 'cancel'}, False),
                ('axx.desktop.radio', {'radio': 'wifi', 'on': False}, True), ('axx.desktop.radio', {'radio': 'wifi', 'on': 1}, True),
                ('axx.desktop.radio', {'radio': 'wifi', 'on': True}, False), ('axx.desktop.tabs.close', {}, True),
                ('axx.desktop.lock', {}, False), ('axx.desktop.brightness', {'percent': 10}, False)):
            with self.subTest(command=command, inputs=inputs):
                self.assertIs(always_confirm(command, inputs), asks)

    def test_no_shortcut_can_run_them(self):
        self.assertFalse(set(ALLOWED) & ALWAYS_CONFIRM)
        self.assertTrue(set(system.ADAPTERS) <= ORDER_COMMANDS)
        self.assertFalse([name for name in ADAPTERS if 'unlock' in name])
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, ActionExecutor(Path(tmp) / 'state.db', Path(tmp) / 'files') as executor:
            commands = CommandService(executor)
            self.addCleanup(commands.close)
            guarded = (
                ('axx.desktop.power', {'action': 'shutdown'}),
                ('axx.desktop.power', {'action': 'restart'}),
                ('axx.desktop.power', {'action': 'sleep'}),
                ('axx.desktop.radio', {'radio': 'bluetooth', 'on': False}),
            )
            for index, (command, inputs) in enumerate(guarded):
                for channel in ('desktop', 'model'):
                    prepared = commands.prepare(command, inputs, 'text', conversation_id=f'test-{channel}-{index}', command_mode='auto_safe', channel=channel)
                    self.assertEqual(prepared['state'], 'awaiting_approval')
                    commands.cancel(prepared['operation_id'])
            self.assertEqual(commands.prepare('axx.desktop.radio', {'radio': 'wifi', 'on': True}, 'text', conversation_id='test-radio-on', command_mode='auto_safe')['state'], 'prepared')

    def test_a_mission_approval_is_not_his_yes(self):
        from backend.agents.nexus_runtime import NexusCognitiveRuntime
        runtime = NexusCognitiveRuntime.__new__(NexusCognitiveRuntime)
        runtime.rt, runtime.db_path = SimpleNamespace(command_service=Mock()), 'x'
        source = Path(__import__('backend.agents.nexus_runtime', fromlist=['x']).__file__).read_text('utf-8')
        # The command family approves in the mission's name: the refusal has to come before it prepares anything.
        family = source[source.index("commands = self.rt.command_service\n"):]
        self.assertLess(family.index('always_confirm(cmd_id'), family.index('self.rt.command_service.prepare('))

    def test_a_mission_cannot_approve_owner_only_command(self):
        from backend.agents.nexus_runtime import NexusCognitiveRuntime
        runtime = NexusCognitiveRuntime.__new__(NexusCognitiveRuntime)
        runtime.rt, runtime.db_path = SimpleNamespace(command_service=Mock()), 'x'
        guarded = (
            ('axx.desktop.power', {'action': 'shutdown'}),
            ('axx.desktop.power', {'action': 'restart'}),
            ('axx.desktop.power', {'action': 'sleep'}),
            ('axx.desktop.radio', {'radio': 'wifi', 'on': False}),
            ('axx.desktop.tabs.close', {}),
        )
        for command, inputs in guarded:
            with self.subTest(command=command, inputs=inputs), self.assertRaisesRegex(PermissionError, 'COMMAND_NEEDS_THE_OWNERS_OWN_YES'):
                runtime._dispatch_family_step(plan_id='p', step_id='s', family=f'command:{command}', instruction='', conversation_id='c',
                                              bindings={'inputs': inputs}, prior_results={}, allowed_roots=[], refs={})
        runtime.rt.command_service.prepare.assert_not_called()

    def test_inputs_are_closed(self):
        for kind, good in (('brightness', {'percent': 0}), ('brightness', {'delta': -20}), ('volume', {'level': 30}), ('volume', {'muted': False}),
                           ('radio', {'radio': 'wifi', 'on': False}), ('lock', {}), ('power', {'action': 'restart', 'delay_s': 600}), ('settings_page', {'page': 'sonido'}),
                           ('close_tabs', {'window_id': 'c', 'pid': 5, 'keep_active': True, 'count': 2, 'total': 3})):
            desktop.validate_inputs(kind, good)
        for kind, bad in (('brightness', {}), ('brightness', {'percent': 5, 'delta': 5}), ('brightness', {'percent': True}), ('brightness', {'percent': 101}),
                          ('volume', {'level': 30, 'muted': False}), ('volume', {'muted': 1}), ('radio', {'radio': 'wifi; calc', 'on': False}), ('radio', {'radio': 'wifi'}),
                          ('lock', {'x': 1}), ('power', {'action': 'shutdown', 'delay_s': 5}), ('power', {'action': 'sleep', 'delay_s': 60}), ('power', {'action': 'unlock'}),
                          ('settings_page', {'page': 'ms-settings:sound'}), ('close_tabs', {'window_id': 'c', 'pid': 5, 'keep_active': True, 'count': 3, 'total': 3})):
            with self.subTest(kind=kind, bad=bad), self.assertRaises(ValueError):
                desktop.validate_inputs(kind, bad)
        with self.assertRaises(ValueError):
            desktop.validate_url('ms-settings:sound')

    def test_wifi_question_names_what_is_lost_unless_there_is_a_cable(self):
        off = ('axx.desktop.radio', {'radio': 'wifi', 'on': False})
        with patch.object(system, '_wired', return_value=False):
            question = system.owner_question(*off)
            for word in ('LIVE', 'Acts', 'teléfono'):
                self.assertIn(word, question)
        with patch.object(system, '_wired', return_value=True):
            self.assertEqual(system.owner_question(*off), '¿Apago el Wi-Fi?')


class WindowsTests(unittest.TestCase):
    def run_tool(self, kind, inputs, control=None):
        return get_tool('desktop_' + kind).execute_with_control(inputs, None, threading.Event(), control).to_dict()

    def screens(self, *levels, stuck=()):
        state = list(levels)

        @contextmanager
        def fake():
            def screen(index):
                def write(percent):
                    if index not in stuck:
                        state[index] = percent
                    return percent
                return (lambda: state[index]), write
            yield [screen(index) for index in range(len(state))]
        return state, patch.object(system, '_screens', fake)

    def test_brightness_floor_delta_and_unsupported(self):
        for start, inputs, end in ((50, {'percent': 3}, 5), (50, {'percent': 0}, 0), (50, {'percent': 100}, 100), (50, {'delta': 20}, 70),
                                   (90, {'delta': 40}, 100), (10, {'delta': -20}, 5), (0, {'delta': -20}, 0), (0, {'delta': 20}, 20)):
            state, fake = self.screens(start)
            with self.subTest(start=start, inputs=inputs), fake:
                result = self.run_tool('brightness', inputs)
                self.assertEqual((result['success'], state[0], result['output']['message']), (True, end, f'Brillo al {end} %.'))
        with self.screens()[1]:
            result = self.run_tool('brightness', {'percent': 40})
            self.assertFalse(result['success'])
            self.assertIn('no deja cambiar el brillo', result['error'])
        with patch.object(system.time, 'monotonic', side_effect=range(0, 1000, 5)):
            state, fake = self.screens(50, 50, stuck=(1,))
            with fake:
                self.assertIn('Una pantalla no lo permitió', self.run_tool('brightness', {'percent': 40})['output']['message'])
            with self.screens(50, stuck=(0,))[1]:
                self.assertFalse(self.run_tool('brightness', {'percent': 40})['success'])

    def test_a_windows_without_the_monitor_library_says_so(self):
        import pythoncom
        import win32com.client
        with patch.object(system.ctypes, 'WinDLL', side_effect=FileNotFoundError('dxva2')), \
                patch.object(win32com.client, 'GetObject', side_effect=pythoncom.com_error(-1, 'x', None, None)):
            result = self.run_tool('brightness', {'percent': 40})
        self.assertFalse(result['success'])
        self.assertIn('no deja cambiar el brillo', result['error'])

    def test_volume_is_exact_and_mute_never_toggles(self):
        state = {'volume': .5, 'muted': True}

        def endpoint(level=None, muted=None):
            if level is not None:
                state['volume'] = level / 100
            if muted is not None:
                state['muted'] = muted
            return dict(state)
        with patch.object(desktop, '_audio_output_state', endpoint):
            self.assertEqual(self.run_tool('volume', {'level': 30})['output']['message'], 'Volumen al 30 %.')
            self.assertEqual(state, {'volume': .3, 'muted': False})
            for muted in (True, True, False, False):
                self.assertTrue(self.run_tool('volume', {'muted': muted})['success'])
                self.assertEqual(state, {'volume': .3, 'muted': muted})
        with patch.object(desktop, '_audio_output_state', return_value=None):
            self.assertFalse(self.run_tool('volume', {'level': 30})['success'])
        with patch.object(desktop, '_audio_output_state', return_value={'volume': .5, 'muted': False}):
            self.assertFalse(self.run_tool('volume', {'level': 30})['success'])

    def test_radio_uses_one_fixed_script_and_reads_the_state_back(self):
        def answer(before, after, access='Allowed', code=0):
            return subprocess.CompletedProcess([], code, json.dumps({'access': access, 'before': before, 'after': after}).encode(), b'')
        for inputs, reply, success, words in (
                ({'radio': 'wifi', 'on': True}, answer(['Off'], ['On']), True, 'el Wi-Fi quedó encendido'),
                ({'radio': 'bluetooth', 'on': False}, answer(['On'], ['Off']), True, 'el Bluetooth quedó apagado'),
                ({'radio': 'wifi', 'on': True}, answer(['On'], ['On']), True, 'ya estaba encendido'),
                ({'radio': 'wifi', 'on': True}, answer(['Off'], ['Off']), False, 'sigue apagado'),
                ({'radio': 'wifi', 'on': True}, answer(['Disabled'], ['Disabled']), False, 'sigue apagado'),
                ({'radio': 'wifi', 'on': False}, answer(['On'], ['Disabled']), True, 'quedó apagado'),
                ({'radio': 'bluetooth', 'on': False}, answer(['On'], []), True, 'quedó apagado'),
                ({'radio': 'bluetooth', 'on': False}, answer(['On'], ['Unknown']), False, 'sigue encendido'),
                ({'radio': 'wifi', 'on': False}, answer(['On'], ['On'], 'DeniedByUser'), False, 'no me deja'),
                ({'radio': 'bluetooth', 'on': True}, answer([], []), False, 'No encontré Bluetooth')):
            with self.subTest(inputs=inputs, words=words), patch.object(system.subprocess, 'run', return_value=reply) as run:
                result = self.run_tool('radio', inputs)
                self.assertEqual(result['success'], success)
                self.assertIn(words, result['output']['message'] if success else result['error'])
                self.assertEqual(run.call_args.args[0][-1], system._RADIO_SCRIPT)
                self.assertIn(run.call_args.kwargs['env']['AXX_RADIO_STATE'], ('On', 'Off'))
        with patch.object(system.subprocess, 'run', side_effect=subprocess.TimeoutExpired('x', 1)):
            result = self.run_tool('radio', {'radio': 'wifi', 'on': False})
            self.assertTrue(result['evidence']['effect_uncertain'])
        with patch.object(system.subprocess, 'run') as run, self.assertRaises(ValueError):
            system._radio_state('WiFi', "On'; calc")
        run.assert_not_called()

    def test_lock_waits_until_windows_shows_it(self):
        with patch.object(system.ctypes, 'WinDLL') as api, patch.object(system, '_session_locked', side_effect=[False, True]):
            self.assertTrue(self.run_tool('lock', {})['success'])
            api.return_value.LockWorkStation.assert_called_once_with()
        with patch.object(system.ctypes, 'WinDLL'), patch.object(system, '_session_locked', return_value=False), patch.object(system.time, 'sleep'), \
                patch.object(system.time, 'monotonic', side_effect=range(100)):
            self.assertTrue(self.run_tool('lock', {})['evidence']['effect_uncertain'])

    def test_power_reports_what_windows_accepted(self):
        with patch.object(system, '_allow_shutdown'), patch.object(system, '_start_countdown', return_value=0) as start, \
                patch.object(system, '_stop_countdown', return_value=0) as stop, patch.object(system, '_suspend', return_value=True) as suspend:
            said = self.run_tool('power', {'action': 'shutdown'})['output']['message']
            self.assertIn('Windows aceptó', said)
            self.assertIn('cancela el apagado', said)
            self.assertNotIn('apagada', said)
            self.assertEqual(start.call_args.args[1:], (60, False))
            self.run_tool('power', {'action': 'restart', 'delay_s': 300})
            self.assertEqual(start.call_args.args[1:], (300, True))
            stop.assert_not_called(); suspend.assert_not_called()
            self.assertTrue(self.run_tool('power', {'action': 'cancel'})['success'])
            self.assertTrue(self.run_tool('power', {'action': 'sleep'})['success'])
            suspend.assert_called_once_with()
            self.assertEqual(start.call_count, 2)
            for fake, code, action, words in ((start, 1190, 'shutdown', 'Ya hay un apagado'), (start, 5, 'shutdown', 'código 5'), (stop, 1116, 'cancel', 'No hay ningún apagado')):
                fake.return_value = code
                result = self.run_tool('power', {'action': action})
                self.assertFalse(result['success'])
                self.assertIn(words, result['error'])

    def test_a_refused_sleep_is_read_as_one_byte(self):
        with patch.object(system.ctypes, 'WinDLL') as api:
            call = api.return_value.SetSuspendState
            call.return_value = 0
            self.assertFalse(system._suspend())
            self.assertIs(call.restype, system.wintypes.BOOLEAN)

    def test_countdown_never_forces_programs_to_close(self):
        with patch.object(system.ctypes, 'WinDLL') as api:
            api.return_value.InitiateSystemShutdownExW.return_value = 1
            self.assertEqual(system._start_countdown('AXX', 60, True), 0)
            self.assertEqual(api.return_value.InitiateSystemShutdownExW.call_args.args, (None, 'AXX', 60, False, True, 0x80000000))

    def test_settings_page_comes_from_the_table(self):
        seen = {'verified': True, 'window_observed': True, 'foreground_verified': True, 'ready_for_action': True, 'window_id': 5, 'pid': 6, 'process_name': 'systemsettings.exe', 'verification': 'foreground_window_observed'}
        with patch.object(desktop.os, 'startfile', create=True) as start, patch.object(windows_automation, 'list_windows', return_value=[]), \
                patch.object(windows_automation, 'observe_foreground', return_value=seen):
            self.assertTrue(self.run_tool('settings_page', {'page': 'microfono'})['success'])
            start.assert_called_once_with('ms-settings:privacy-microphone')


class Browser:
    """A browser window with tabs; `breaks` maps a number of presses to what goes wrong then."""

    def __init__(self, tabs, active=0, breaks=None, process='chrome.exe', started='1001'):
        self.tabs, self.active, self.breaks, self.presses, self.front = list(range(tabs)), active, breaks or {}, 0, True
        self.process, self.started = process, started
        self.taken = False

    @contextmanager
    def automation(self, cancelled):
        yield self

    def is_set(self):
        return False

    def renew(self):
        pass

    def events(self, rows):
        key = next(row['key'] for row in rows if row['key'] != 'Control')
        self.presses += 1
        if key == 'Tab':
            self.active = (self.active + 1) % len(self.tabs)
        elif self.breaks.get(self.presses) != 'stuck':
            del self.tabs[self.active]
            self.active = min(self.active, len(self.tabs) - 1)
        if self.breaks.get(self.presses) == 'mouse':
            self.taken = True
        if self.breaks.get(self.presses) == 'away':
            self.front = False

    def locate(self, window_id, pid, cancelled=None):
        if cancelled is not None and self.taken:
            raise ValueError('UI Automation cancelada durante la observación.')
        return {'window_id': window_id, 'pid': pid, 'process_started': self.started,
                'tabs': [{'control_id': f'tab{tab}', 'selected': index == self.active} for index, tab in enumerate(self.tabs)]}

    def close(self, count, total, keep_active, process_starts=None, **more):
        inputs = {'window_id': 'c', 'pid': 5, 'keep_active': keep_active, 'count': count, 'total': total, **more}
        starts = iter(process_starts or ())
        next_start = lambda _pid: next(starts, self.started)
        with patch.object(windows_automation, 'focus_window') as focus, patch.object(windows_automation, 'locate_tabs', self.locate), \
                patch.object(windows_automation, 'list_windows', lambda: [{'window_id': 12, 'pid': 5, 'foreground': self.front}]), \
                patch.object(windows_automation, 'process_name', return_value=self.process), \
                patch.object(windows_automation, 'process_started', side_effect=next_start), \
                patch.object(system.time, 'sleep'), patch.object(system.time, 'monotonic', side_effect=range(10000)):
            result = get_tool('desktop_close_tabs').execute_with_control(inputs, None, threading.Event(), self).to_dict()
            if self.process.casefold() not in system._BROWSER_PROCESS_NAMES:
                focus.assert_not_called()
            elif self.started:
                focus.assert_called_once_with(12, 5, control=self, expected_process_started=self.started)
            return result


class TabsTests(unittest.TestCase):
    def test_generic_tabbed_app_is_not_sent_browser_shortcuts(self):
        app = Browser(4, process='notepad.exe')
        result = app.close(1, 4, False)
        self.assertFalse(result['success'])
        self.assertIn('no pertenece a un navegador compatible', result['error'])
        self.assertEqual(app.presses, 0)

    def test_missing_process_birth_token_fails_closed(self):
        app = Browser(4, started='')
        result = app.close(1, 4, False)
        self.assertFalse(result['success'])
        self.assertIn('no pude confirmar la instancia', result['error'].casefold())
        self.assertEqual(app.presses, 0)

    def test_replaced_browser_process_fails_before_the_next_shortcut(self):
        app = Browser(4)
        result = app.close(1, 4, False, process_starts=['1001', '1002'])
        self.assertFalse(result['success'])
        self.assertIn('cambió la instancia del navegador', result['error'])
        self.assertEqual(app.presses, 0)

    def test_all_but_the_front_one(self):
        for active in range(5):
            browser = Browser(5, active)
            with self.subTest(active=active):
                result = browser.close(4, 5, True)
                self.assertEqual((result['success'], browser.tabs, result['output']['message']), (True, [active], 'Cerré 4 pestañas.'))

    def test_the_one_he_names_stays_wherever_it_is(self):
        for active in range(5):
            for keep in range(5):
                browser = Browser(5, active)
                with self.subTest(active=active, keep=keep):
                    self.assertTrue(browser.close(4, 5, True, keep=f'tab{keep}', keep_name='youtube')['success'])
                    self.assertEqual(browser.tabs, [keep])
        self.assertFalse(Browser(5, 0).close(4, 5, True, keep='gone', keep_name='youtube')['success'])

    def test_a_number_closes_the_front_one_first(self):
        browser = Browser(5, 1)
        self.assertTrue(browser.close(3, 5, False)['success'])
        self.assertEqual(browser.tabs, [0, 4])

    def test_it_stops_and_says_how_many(self):
        for breaks, left, words in (({2: 'away'}, 3, 'Cerré 2 de 3 pestañas y paré: cambió la ventana de delante.'),
                                    ({2: 'mouse'}, 3, 'Cerré 2 de 3 pestañas y paré: UI Automation cancelada durante la observación.'),
                                    ({2: 'stuck'}, 4, 'Cerré 1 de 3 pestañas y paré: el navegador no mostró el cambio esperado.')):
            browser = Browser(5, 0, breaks)
            with self.subTest(breaks=breaks):
                result = browser.close(3, 5, False)
                self.assertEqual((result['success'], len(browser.tabs), result['error']), (False, left, words))
        browser = Browser(4)
        self.assertIn('no cerré ninguna', browser.close(3, 5, False)['error'])
        self.assertEqual(browser.presses, 0)


class LiveTests(unittest.TestCase):
    def test_even_without_restrictions_he_is_asked(self):
        with World(mode='unrestricted') as world:
            for text, done in (('apaga la computadora', 'power:shutdown|60'), ('apaga el wifi', 'radio:wifi|False'), ('cierra tres pestañas', 'tabs.close:c|1012|False|3|5')):
                with self.subTest(text=text):
                    self.assertEqual(world.say(text, answer=None), [])
                    self.assertEqual(world.say(text, answer='no'), [])
                    self.assertEqual(world.say(text), [done])
                    self.assertEqual(world.asked, 1)
            for text, done in (('enciende el wifi', 'radio:wifi|True'), ('bloquea la pantalla', 'lock:'), ('cancela el apagado', 'power:cancel')):
                self.assertEqual(world.say(text, answer=None), [done])

    def test_a_model_order_waits_for_his_own_yes(self):
        for mode in ('auto_safe', 'unrestricted'):
            with World(mode=mode) as world:
                session = world.live.session(world.start())
                for text in ('apaga la computadora', 'apaga el wifi', 'enciende el wifi', 'bloquea la pantalla', 'pon el brillo al cinco', 'cierra tres pestañas', 'abre la configuración de sonido'):
                    with self.subTest(mode=mode, text=text), world.live._lock:
                        session.awaiting_yes = None
                        self.assertFalse(world.live._execute_order_tool(session, 'c1', text)['ok'])
                        self.assertTrue(session.awaiting_yes)
                        self.assertEqual(world.done, [])


if __name__ == '__main__':
    unittest.main()
