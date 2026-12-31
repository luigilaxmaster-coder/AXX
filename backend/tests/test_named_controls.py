"""Pressing, ticking and writing in programs AXX has never seen: fakes at the Windows boundary, no real window is touched (FIXTURE)."""
import time
import unittest
from unittest.mock import MagicMock, patch

import base64
from backend.actions import artifact_verification, desktop_input, native_capture, windows_automation as uia
from backend.actions.computer_tools import ComputerTool
from backend.actions.windows_automation import UncertainEffect
from backend import simplicity
from backend.live.runtime_adapter import LiveActionRuntime, place
from backend.live.task import describe
from backend.tests import live_orders_world as fixture
from backend.workspaces import auto_window

BUTTON = {'control_id': 'a' * 64, 'name': 'Enviar', 'control_type': 'ControlType.Button', 'enabled': True, 'offscreen': False, 'focused': False,
          'patterns': ['Invoke'], 'state': {}, 'bounds': {'x': 10, 'y': 10, 'width': 40, 'height': 20}}
BOX = {'control_id': 'b' * 64, 'name': 'Mensaje', 'control_type': 'ControlType.Edit', 'enabled': True, 'offscreen': False, 'focused': False, 'read_only': False,
       'patterns': ['Value', 'Text'], 'state': {}, 'bounds': {'x': 10, 'y': 50, 'width': 200, 'height': 20}}


def observed(*controls, tree='before', title='Ventana'):
    return {'window_title': title, 'tree': tree, 'controls': list(controls), 'truncated': False, 'searched': 50, 'observation': {
        'observation_id': 'seen', 'window_id': 42, 'pid': 7, 'process_started': '1', 'completed_monotonic': time.monotonic(), 'focus_hwnd': 9,
        'foreground_window_id': 42, 'window_bounds': {'x': 0, 'y': 0, 'width': 400, 'height': 300}, 'monitors': [{'x': 0, 'y': 0, 'width': 800, 'height': 600}]}}


class Lease:
    def __init__(self, on_packet=lambda kind, values: None): self.sent, self.on_packet = [], on_packet
    def is_set(self): return False
    def wait(self, seconds): time.sleep(min(seconds, .001)); return False

    def targeted(self, target, kind, values=()):
        self.sent.append((kind, values))
        self.on_packet(kind, values)
        return {'confirmed': True, 'x': 0, 'y': 0}

    def typed(self): return [event['text'] for kind, values in self.sent if kind == 'events' for event in values if event['type'] == 'text']
    def keys(self): return [event['key'] for kind, values in self.sent if kind == 'events' for event in values if event['type'] == 'key' and event['down']]


class PressTests(unittest.TestCase):
    def press(self, row, after, press=None, before=None):
        user = MagicMock()
        user.IsWindow.return_value, user.GetForegroundWindow.return_value = True, 42
        user.GetWindowTextW.side_effect = lambda _, out, n: setattr(out, 'value', 'Ventana')
        lease = Lease()
        inputs = {'observation_id': 'seen', 'window_id': 42, 'pid': 7, 'action': 'click', 'x': 30, 'y': 20, 'control_id': row['control_id']}
        clock = iter(range(0, 10000))
        with patch.object(uia, 'get_observation', return_value=before or observed(row)), patch.object(uia, '_windows_api', return_value=(user, None)), \
                patch.object(uia, 'press_control', side_effect=press) as own, patch.object(uia, 'find_named', return_value=after), \
                patch.object(desktop_input.time, 'monotonic', side_effect=lambda: next(clock)):
            result = desktop_input.execute_action(inputs, lease)
        self.assertEqual(own.called, bool(uia.press_pattern(row)))
        return result, lease

    def test_uses_the_controls_own_pattern_and_reports_what_changed(self):
        for after, changed in ((observed(BUTTON, tree='after'), 'content'), (observed(tree='before'), 'control_gone'),
                               (observed({**BUTTON, 'state': {'Toggle': 'On'}}), 'state'), (observed({**BUTTON, 'focused': True}), 'focused')):
            with self.subTest(changed=changed):
                result, lease = self.press(BUTTON, after)
                self.assertEqual([kind for kind, _ in lease.sent], ['check'])
                self.assertEqual((result['output']['changed'], result['evidence']['effect_uncertain']), (changed, False))
                self.assertTrue(ComputerTool('input').verify_postconditions({'action': 'click'}, MagicMock(success=True, output=result['output'], evidence=result['evidence']))[0])

    def test_no_visible_change_is_unconfirmed_not_success_nor_error(self):
        for press in (None, UncertainEffect('no contestó')):
            with self.subTest(press=press):
                result, _ = self.press(BUTTON, observed(BUTTON), press)
                self.assertEqual((result['success'], result['evidence']['effect_uncertain'], result['evidence']['accepted'], result['evidence']['verification']),
                                 (True, True, True, 'input_delivery_only'))
                self.assertIn('No vi ningún cambio', result['evidence']['note'])

    def test_a_reading_that_cannot_be_compared_never_counts_as_a_change(self):
        # An observation of the older kind has no tree nor focus, and reports more kinds of state.
        inspected = {key: value for key, value in BUTTON.items() if key != 'focused'} | {'state': {'Scroll': {'vertical': 0}}}
        old = observed(inspected)
        del old['tree']
        many = {**observed(), 'truncated': True}
        for name, row, before, after in (('inspect', inspected, old, observed(BUTTON)), ('unnamed', {**BUTTON, 'name': ''}, None, observed()),
                                         ('long name', {**BUTTON, 'name': 'a' * 200}, None, observed()), ('too many alike', BUTTON, None, many),
                                         ('search cut short', BUTTON, None, observed(BUTTON, tree=None))):
            with self.subTest(name):
                result, _ = self.press(row, after, before=before)
                self.assertEqual((result['output']['changed'], result['evidence']['effect_uncertain']), (None, True))

    def test_refused_press_is_a_clean_failure_and_the_mouse_is_only_the_fallback(self):
        with self.assertRaises(ValueError) as stopped:
            self.press(BUTTON, observed(BUTTON), ValueError('El control no está disponible'))
        self.assertNotIsInstance(stopped.exception, UncertainEffect)
        _, lease = self.press({**BUTTON, 'patterns': []}, observed(BUTTON, tree='after'))
        self.assertEqual([kind for kind, _ in lease.sent], ['check', 'move_absolute', 'events', 'events'])

    def test_a_button_beyond_the_edge_of_the_screen_is_told_in_plain_words_and_nothing_is_sent(self):
        seen = observed(BUTTON); seen['observation']['monitors'] = [{'x': 0, 'y': 0, 'width': 800, 'height': 15}]
        with self.assertRaisesRegex(ValueError, 'fuera de la pantalla'):
            self.press(BUTTON, seen, before=seen)

    def test_each_kind_of_control_uses_its_own_pattern(self):
        everything = ['Invoke', 'Toggle', 'ExpandCollapse', 'SelectionItem', 'Value']
        for kind, pattern in (('Button', 'Invoke'), ('Hyperlink', 'Invoke'), ('CheckBox', 'Toggle'), ('TabItem', 'SelectionItem'), ('ListItem', 'SelectionItem'), ('Edit', None)):
            self.assertEqual(uia.press_pattern({'control_type': 'ControlType.' + kind, 'patterns': everything, 'state': {}}), pattern)
        self.assertEqual(uia.press_pattern({'control_type': 'ControlType.MenuItem', 'patterns': ['ExpandCollapse'], 'state': {'ExpandCollapse': 'Collapsed'}}), 'ExpandCollapse')
        self.assertIsNone(uia.press_pattern({'control_type': 'ControlType.Pane', 'patterns': [], 'state': {}}))


class WriteTests(unittest.TestCase):
    def write(self, text='hola', send=False, value='', method='focus', reads=True, action='type_into', lost_after=None, deaf=False, blind_after_enter=False):
        box = {'value': value}

        def packet(kind, values):
            for event in values if kind == 'events' else ():
                if event['type'] == 'text' and not deaf: box['value'] += event['text']
                if event == {'type': 'key', 'key': 'V', 'down': True}: box['value'] += 'pegado'
                if event == {'type': 'key', 'key': 'Enter', 'down': True}: box['value'] = None if blind_after_enter else ''

        def focused(*_, **__):
            row = {**BOX, 'value_tail': box['value'][-512:] if reads and box['value'] is not None else None}
            here = lost_after is None or len(lease.typed()) < lost_after
            return {**observed(row), 'focused_control_id': row['control_id'] if here else 'c' * 64}

        lease = Lease(packet)
        inputs = {'observation_id': 'seen', 'window_id': 42, 'pid': 7, 'action': action, 'control_id': BOX['control_id'], 'send': send, **({'text': text} if action == 'type_into' else {})}
        clock = iter(n / 10 for n in range(0, 10 ** 6))

        def append(target, row, text, cancelled=None, focus_only=False):
            if method == 'value': box['value'] += text
            return {'method': method, 'matches': True}
        with patch.object(uia, 'get_observation', return_value=observed(BOX)), patch.object(uia, 'append_control_text', side_effect=append), \
                patch.object(uia, 'inspect_focused_control', side_effect=focused), patch.object(desktop_input.time, 'monotonic', side_effect=lambda: next(clock)):
            try:
                return desktop_input.execute_action(inputs, lease), lease, box
            except ValueError as exc:
                return exc, lease, box

    def test_adds_at_the_end_reads_it_back_and_never_sends_by_itself(self):
        result, lease, box = self.write('qué tal', value='hola')
        self.assertEqual(box['value'], 'hola qué tal')
        self.assertEqual((result['evidence']['verification'], result['evidence']['effect_uncertain'], lease.keys()), ('uia_text_readback', False, ['Control', 'End']))
        result, lease, _ = self.write(method='value')
        self.assertEqual((result['output']['effect_status'], lease.typed(), lease.keys()), ('confirmed', [], []))

    def test_long_text_goes_in_pieces_and_stops_when_the_cursor_leaves(self):
        result, lease, box = self.write('palabra ' * 150)
        self.assertTrue(result['output']['written'])
        self.assertEqual((len(lease.typed()), max(map(len, lease.typed()))), (3, 512))
        stopped, lease, _ = self.write('palabra ' * 150, lost_after=1)
        self.assertIsInstance(stopped, UncertainEffect)
        self.assertEqual(len(lease.typed()), 1)
        stopped, lease, _ = self.write(lost_after=0)
        self.assertNotIsInstance(stopped, UncertainEffect)
        self.assertEqual((lease.typed(), lease.keys()), ([], []))

    def test_enter_only_when_asked_and_only_after_reading_the_text(self):
        result, lease, _ = self.write(send=True)
        self.assertEqual((lease.keys()[-1], result['evidence']['note'], result['evidence']['effect_uncertain']), ('Enter', 'Y lo envié.', False))
        result, lease, _ = self.write(send=True, reads=False)
        self.assertNotIn('Enter', lease.keys())
        self.assertTrue(result['evidence']['effect_uncertain'])
        self.assertIn('No lo envié', result['evidence']['note'])

    def test_text_that_was_already_there_is_not_proof_of_writing(self):
        result, lease, _ = self.write('hola', value='hola', deaf=True, send=True)
        self.assertEqual((result['output']['written'], result['evidence']['effect_uncertain']), (False, True))
        self.assertNotIn('Enter', lease.keys())

    def test_a_box_that_cannot_be_read_after_enter_is_not_proof_of_sending(self):
        result, _, _ = self.write(send=True, blind_after_enter=True)
        self.assertEqual((result['evidence']['effect_uncertain'], result['evidence']['note']), (True, 'Di Enter, pero no pude comprobar que se enviara.'))

    def test_paste_checks_that_the_box_changed(self):
        result, lease, box = self.write(action='paste_into')
        self.assertEqual((box['value'], lease.keys(), result['evidence']['effect_uncertain']), ('pegado', ['Control', 'End', 'Control', 'V'], False))

    def test_line_breaks_and_loose_arguments_are_refused(self):
        good = {'observation_id': 'seen', 'window_id': 42, 'pid': 7, 'action': 'type_into', 'control_id': 'b' * 64, 'send': False, 'text': 'hola'}
        self.assertTrue(ComputerTool('input').verify_preconditions(good)[0])
        for bad in ({'text': 'hola\n'}, {'text': 'hola\r'}, {'text': ''}, {'text': 'x' * 4001}, {'send': 'sí'}, {'control_id': 'b'}, {'x': 1}):
            self.assertFalse(ComputerTool('input').verify_preconditions({**good, **bad})[0], bad)


class OneWindow(unittest.TestCase):
    """LiveActionRuntime over one pretend window."""
    def setUp(self):
        self.rows = [dict(BUTTON), dict(BOX)]
        self.window = {'window_id': 42, 'pid': 7, 'title': 'Ventana', 'process_name': 'rara.exe', 'app_key': ''}
        self.hands = LiveActionRuntime(None)
        for target, name, value in ((auto_window, 'resolve_window', lambda *a, **k: {'status': 'FOUND', 'window': self.window}),
                                    (auto_window, 'list_candidates', lambda *a, **k: [self.window] * 25),
                                    (native_capture, 'capture_window_fast', MagicMock(side_effect=ValueError('sin captura'))),
                                    (uia, 'find_named', lambda *a, **k: observed(*self.rows))):
            mock = patch.object(target, name, value); mock.start(); self.addCleanup(mock.stop)

    def test_look_lists_for_reading_and_hides_secrets(self):
        self.rows += [{**BOX, 'control_id': 'd' * 64, 'name': 'Código de seguridad', 'value': '123'}, {**BOX, 'control_id': 'e' * 64, 'name': 'Ciudad', 'value': 'Santiago'},
                      {**BUTTON, 'control_id': 'f' * 64, 'name': 'Silencio', 'state': {'Toggle': 'On'}}]
        seen = self.hands.look('chat')
        self.assertEqual([row['value'] for row in seen['controls']], ['', '', '', 'Santiago', ''])
        self.assertEqual(seen['controls'][0], {'n': 1, 'control_id': 'a' * 64, 'type': 'Button', 'name': 'Enviar', 'automation_id': '', 'place': 'arriba izquierda',
                                                'value': '', 'state': '', 'enabled': True})
        self.assertEqual((seen['controls'][4]['state'], len(seen['windows']), seen['truncated'], seen['window']['program']), ('activado', 20, False, 'rara.exe'))
        self.assertNotIn('123', str(seen))

    def test_exact_row_from_the_last_look_is_pressed_only_if_it_is_still_the_same(self):
        press = lambda name='Enviar', control='a' * 64: self.hands._click({'control_id': control, 'name': name}, 'chat')
        self.assertTrue(press()['error'])
        self.hands.look('chat')
        self.assertEqual((press()['inputs']['control_id'], press()['label']), ('a' * 64, 'Enviar'))
        for other in (press('Aceptar'), press(control='9' * 64), self.hands._click({'control_id': 'a' * 64, 'name': 'Enviar'}, 'otro chat')):
            self.assertTrue(other['needs_observation'])
        for change in ({'name': 'Pagar'}, {'control_type': 'ControlType.Hyperlink'}, {'enabled': False}, {'offscreen': True}):
            with self.subTest(change=change):
                self.rows[0] = {**BUTTON, **change}
                self.assertFalse(press()['inputs'])

    def test_listed_rows_that_cost_money_delete_publish_or_hold_secrets_stay_refused(self):
        for name in ('Comprar ahora', 'Eliminar cuenta', 'Publicar', 'Mostrar contraseña', 'Copy API key',
                     'Confirm payment', 'Send money', 'Transferencia', 'Withdraw', 'Empty trash', 'Borra todo', 'Post', 'Sell'):
            with self.subTest(name=name):
                self.rows[0] = {**BUTTON, 'name': name}
                self.hands.look('chat')
                self.assertIn('ese lo pulsas tú', self.hands._click({'control_id': 'a' * 64, 'name': name}, 'chat')['error'])

        for name, inner in (('', 'btnPay'), ('', 'delete-account'), ('Continuar', 'checkoutButton'), ('', 'showPassword')):
            with self.subTest(inner=inner):
                self.rows[0] = {**BUTTON, 'name': name, 'automation_id': inner}
                self.hands.look('chat')
                self.assertIn('ese lo pulsas tú', self.hands._click({'control_id': 'a' * 64, 'name': name}, 'chat')['error'])

    def test_a_control_without_a_name_is_known_by_its_kind_place_and_id(self):
        self.rows[0] = {**BUTTON, 'name': '', 'automation_id': 'btnGear', 'bounds': {'x': 350, 'y': 10, 'width': 40, 'height': 20}}
        row = self.hands.look('chat')['controls'][0]
        self.assertEqual((row['name'], row['automation_id'], row['place']), ('', 'btnGear', 'arriba derecha'))
        self.assertEqual(self.hands._click({'control_id': 'a' * 64, 'name': ''}, 'chat')['label'], 'control sin nombre (botón, arriba derecha)')
        window = {'x': 0, 'y': 0, 'width': 300, 'height': 300}
        self.assertEqual([place({'x': x, 'y': y, 'width': 0, 'height': 0}, window) for x, y in ((150, 290), (150, 150), (10, 150), (300, 300), (-9, -9))],
                         ['abajo centro', 'centro', 'centro izquierda', 'abajo derecha', 'arriba izquierda'])

    def drawn(self, *texts, error=None):
        """A game: no controls, and these words in a picture half the size of the window."""
        self.rows = [{**BUTTON, 'name': 'Cerrar'}]
        lines = [{'text': text, 'box': [[100, 50 + 20 * n], [140, 50 + 20 * n], [140, 60 + 20 * n], [100, 60 + 20 * n]], 'recognizer_score': .9} for n, text in enumerate(texts)]
        picture = {'jpeg': base64.b64encode(b'x').decode(), 'width': 200, 'height': 150, 'window_bounds': observed()['observation']['window_bounds']}
        for target, name, value in ((native_capture, 'capture_window_fast', lambda *a, **k: picture), (uia, 'process_started', lambda pid: '1'),
                                    (simplicity, '_observed_window', lambda window: observed()),
                                    (artifact_verification, 'run_inspector', MagicMock(side_effect=error, return_value={'lines': lines}))):
            mock = patch.object(target, name, value); mock.start(); self.addCleanup(mock.stop)

    def test_a_window_without_controls_is_read_by_the_local_ocr(self):
        self.drawn('Jugar', 'Comprar monedas', 'Jugar')
        seen = self.hands.look('chat')
        self.assertEqual([(row['n'], row['type'], row['name'], row['place']) for row in seen['controls'][1:]],
                         [(2, 'texto', 'Jugar', 'centro'), (3, 'texto', 'Comprar monedas', 'centro'), (4, 'texto', 'Jugar', 'centro')])
        self.assertNotIn('jpeg', str(seen))
        press = lambda n: self.hands._click({'control_id': seen['controls'][n]['control_id'], 'name': seen['controls'][n]['name']}, 'chat')
        self.assertEqual(press(3)['inputs'], {'window_id': 42, 'pid': 7, 'observation_id': 'seen', 'action': 'click', 'x': 240, 'y': 190})
        self.assertIn('ese lo pulsas tú', press(2)['error'])
        self.drawn('Pausa')
        self.assertIn('ya no está igual', press(1)['error'])

    def test_drawn_secrets_and_a_missing_reader_are_said_and_nothing_is_passed_on(self):
        self.drawn('Contraseña', 'hunter2')
        seen = self.hands.look('chat')
        self.assertIn('datos privados', seen['note'])
        self.assertNotIn('hunter2', str(seen))
        self.drawn(error=ValueError('OCR_UNAVAILABLE'))
        seen = self.hands.look('chat')
        self.assertIn('no está disponible', describe(seen))
        self.assertEqual(len(seen['controls']), 1)

    def test_a_terminal_or_a_password_box_is_never_read_as_a_picture(self):
        for title, row in (('Windows PowerShell', None), ('Ventana', {**BOX, 'name': 'Contraseña'})):
            with self.subTest(title=title):
                self.drawn('Jugar')
                self.rows, self.window['title'] = [row] if row else [], title
                self.assertNotIn('Jugar', str(self.hands.look('chat')))

    def test_secret_boxes_are_known_by_their_inner_names_too(self):
        for inner in ('login_password', 'txtPassword', 'cardNumber', 'card-number', 'recovery_phrase'):
            with self.subTest(inner=inner):
                self.rows = [{**BOX, 'name': '', 'automation_id': inner, 'value': 'abc123'}]
                self.assertEqual(self.hands.look('chat')['controls'][0]['value'], '')
                self.assertEqual(self.hands._boxes({'controls': self.rows}), [])

    def test_only_labels_that_start_with_what_he_said_compete(self):
        self.rows = [{**BUTTON, 'name': 'Reenviar', 'control_id': 'c' * 64}, {**BUTTON, 'name': 'Enviar mensaje'}]
        self.assertEqual(self.hands._click({'target': 'enviar'}, 'chat')['label'], 'Enviar mensaje')
        self.rows.append({**BUTTON, 'name': 'Enviar todo', 'control_id': 'd' * 64})
        self.assertIn('varios', self.hands._click({'target': 'enviar'}, 'chat')['error'])

    def test_a_site_is_known_by_its_address_not_by_its_title(self):
        chrome = {'window_id': 5, 'pid': 8, 'title': 'Recetas - Google Chrome', 'process_name': 'chrome.exe'}
        address = {**BOX, 'name': 'Barra de direcciones y de búsqueda'}
        for value, found in (('chatgpt.com/c/123', True), ('https://chatgpt.com/', True), ('chatgpt.com.evil.example/', False), ('busca chatgpt.com', False)):
            with self.subTest(value), patch.object(auto_window, 'list_candidates', return_value=[self.window, chrome]), \
                    patch.object(self.hands, '_find', return_value={'controls': [{**address, 'value': value}]}):
                self.assertEqual(self.hands._site_window('chat gpt') is chrome, found)

    def test_box_choice(self):
        box = lambda letter, name, **more: {**BOX, 'control_id': letter * 64, 'name': name, **more}
        chosen = lambda *rows, field='': [row['name'] for row in self.hands._boxes({'controls': list(rows)}, field)]
        editor, chat, search, terminal = box('1', 'main.py'), box('2', 'Type a message'), box('3', 'Buscar mensaje'), box('4', 'Terminal 1', focused=True)
        self.assertEqual(chosen(editor, chat, search, terminal), ['Type a message'])
        self.assertEqual(chosen({**editor, 'focused': True}, chat, search), ['main.py'])
        self.assertEqual(chosen(editor, search), ['main.py'])
        self.assertEqual(chosen(editor, box('5', 'otro.py')), ['main.py', 'otro.py'])
        self.assertEqual(chosen(terminal, box('6', 'Contraseña', focused=True), box('7', 'Card number'), box('8', 'Nota', read_only=True), box('9', 'Nota', enabled=False)), [])
        self.assertEqual(chosen(box('5', 'Nombre'), box('6', 'Apellido'), field='nombre'), ['Nombre'])
        self.assertEqual(chosen(box('5', 'Barra de direcciones y de búsqueda', focused=True)), [])  # what is written there leaves for the search engine

    def test_window_words_never_carry_codes_or_passwords(self):
        read = self.hands._readable
        self.assertEqual(read(['Contraseña', 'Tr0ub4dor&3', 'luigi']), [])
        self.assertEqual(read(['Tu código es 482913', 'G-482913 vence', '482 913', 'Pedido 12']), ['Tu código es …', 'G-… vence', '…', 'Pedido 12'])
        self.assertEqual(read(['ghp_16C7e42F292c6912E7710c838347Ae17', 'Total 1500']), ['…', 'Total 1500'])


class GuardTests(unittest.TestCase):
    def test_unconfirmed_press_blocks_only_the_same_press(self):
        press = lambda commands, chat, control, source='voice', at=170: commands.prepare('axx.desktop.input', {
            'window_id': 11, 'pid': 1011, 'observation_id': 'obs-11', 'action': 'click', 'x': at, 'y': 110, 'control_id': control * 64}, source,
            conversation_id=chat, command_mode='auto_safe', channel='desktop')
        with fixture.World() as world:
            first = press(world.commands, None, '1')
            with world.commands.db:
                world.commands.db.execute("UPDATE command_runs SET state='unknown' WHERE operation_id=?", (first['operation_id'],))
            with self.assertRaisesRegex(ValueError, 'desconocido|incierta'):
                press(world.commands, None, '1')
            with self.assertRaisesRegex(ValueError, 'incierta'):
                press(world.commands, None, '1', at=171)
            with self.assertRaisesRegex(ValueError, 'incierta'):
                press(world.commands, None, '2', source='text')
            self.assertIn(press(world.commands, None, '2')['state'], ('prepared', 'awaiting_approval'))

    def test_an_unconfirmed_key_does_not_lock_the_window_but_the_same_spot_waits(self):
        def spoken(commands, seen=iter(range(100)), **inputs):
            run = commands.prepare('axx.desktop.input', {'window_id': 11, 'pid': 1011, 'observation_id': f'obs-{next(seen)}', **inputs}, 'voice', command_mode='auto_safe', channel='desktop')
            with commands.db:
                commands.db.execute("UPDATE command_runs SET state='unknown' WHERE operation_id=?", (run['operation_id'],))
        with fixture.World() as world:
            spoken(world.commands, action='hotkey', keys=['Enter'])
            spoken(world.commands, action='click', x=170, y=110, control_id='1' * 64)
            spoken(world.commands, action='click', x=20, y=30)
            with self.assertRaisesRegex(ValueError, 'incierta'):
                spoken(world.commands, action='click', x=26, y=30)  # drawn words move a little between readings
            spoken(world.commands, action='click', x=200, y=300)

    def test_an_unconfirmed_sending_blocks_the_same_words_but_not_other_words(self):
        with fixture.World() as world:
            seen = iter(range(100))

            def write(text, send):
                run = world.commands.prepare('axx.desktop.input', {
                    'window_id': 15, 'pid': 1015, 'observation_id': f'obs-{next(seen)}', 'action': 'type_into', 'control_id': '3' * 64, 'text': text, 'send': send},
                    'voice', command_mode='auto_safe', channel='desktop')
                with world.commands.db:
                    world.commands.db.execute("UPDATE command_runs SET state='unknown' WHERE operation_id=?", (run['operation_id'],))
            write('llego ya', True)
            with self.assertRaisesRegex(ValueError, 'incierta'):
                write('llego ya', True)
            write('otra cosa', True)
            write('hola', False)
            write('hola', False)

    def test_live_says_it_was_not_confirmed_and_goes_on(self):
        with fixture.World() as world:
            def act(tool, inputs, action_id, **_):
                world.done.append(f"{inputs['action']}:{inputs['x']}")
                return {'state': 'unknown', 'postconditions_passed': False, 'output': {}, 'error': 'sin verificar', 'duration_ms': 1, 'dispatch_status': 'delivered',
                        'effect_status': 'unknown', 'evidence': {'accepted': True, 'verification': 'input_delivery_only', 'effect_uncertain': True, 'note': 'No vi ningún cambio en la ventana.'}}
            with patch.object(world.commands.executor, 'execute_action', act):
                self.assertEqual(world.say('haz clic en enviar'), ['click:170'])
                self.assertEqual(world.spoken[-1], 'Le di a Enviar. No vi ningún cambio en la ventana.')
                self.assertEqual(world.say('haz clic en aceptar'), ['click:220'])
                self.assertEqual(world.say('haz clic en enviar'), ['explain'])


if __name__ == '__main__':
    unittest.main()
