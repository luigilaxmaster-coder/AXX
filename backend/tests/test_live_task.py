"""Spoken tasks nobody programmed, on the pretend PC of live_orders_world with a scripted model."""
import json
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend.agents.autopilot import AutopilotEngine
from backend.live import task as tasks
from backend.live.runtime_adapter import LiveActionRuntime
from backend.live.unified import make_adapter_reasoner
from backend.tests.live_orders_world import BUTTONS, World

DESTINATION = {'provider_name': 'ollama', 'model': 'deepseek-v4.1-flash:1214'}


def until(condition, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(.02)
    return False


class TaskWorld(World):
    """`answers` are the model's replies in order; a callable gets the messages it was sent."""

    def __init__(self, *answers, title=None, **options):
        super().__init__(**options)
        self.answers, self.asked, self.title = list(answers), [], title

    def __enter__(self):
        super().__enter__()
        self.scope = {'input': True, 'computer_use': True, 'send_to_model': True, 'authorized_destinations': [DESTINATION]}
        status = self.live._broker_status
        self.live._broker_status = lambda cid: {**(status(cid) or {}), 'active': True, 'paused': False, 'scope': self.scope}
        self.look = self.live.action_executor.__self__.look  # the real reader, on the pretend windows
        self.live.screen_reader = lambda cid: self.screen(self.look(cid))
        self.live.reasoner = self.think
        self.sid = self.start()
        self.session = self.live.session(self.sid)
        return self

    def screen(self, seen):
        return {**seen, 'window': {**seen['window'], 'title': self.title or seen['window']['title']}}

    def think(self, text, decision, context):
        if context.get('quick'):  # the first question, «what did he mean», is tested on its own
            return {'ok': False, 'error': 'NOT_ASKED'}
        self.asked.append((decision, context))
        reply = self.answers.pop(0) if self.answers else {'done': True, 'say': 'Listo.'}
        reply = reply(context) if callable(reply) else reply
        return {'ok': True, 'text': reply if isinstance(reply, str) else json.dumps(reply), 'model': decision['model'], 'tokens_in': 1, 'tokens_out': 1}

    def tell(self, text):
        self.live.handle_text(self.sid, text)

    def kinds(self):
        return [event['type'] for event in self.events]

    def replies(self):
        return [event['text'] for event in list(self.events) if event['type'] == 'assistant_reply']

    def finished(self):
        return next((event for event in list(self.events) if event['type'] == 'task_finished'), None)

    def question(self):
        return (self.session.awaiting_yes or {}).get('question')


class UnderstandingTests(unittest.TestCase):
    """The first question to the model: what an order that no rule recognised means."""

    def ask(self, said, *meant, wait='understood', count=1, answers=(), **options):
        with TaskWorld(*answers, **options) as world:
            think, replies = world.think, list(meant)
            def reply(text, decision, context):
                if context.get('quick'):
                    world.prompt = context['messages']
                    return {'ok': True, 'text': json.dumps(replies.pop(0)), 'model': 'm', 'tokens_in': 1, 'tokens_out': 1}
                return think(text, decision, context)
            world.live.reasoner = reply
            for text in [said] if isinstance(said, str) else said:
                world.events.clear()
                world.tell(text)
                self.assertTrue(until(lambda: wait in world.kinds()), world.kinds())
            until(lambda: world.session.task is None and (len(world.done) >= count or world.question() or 'followup_requested' in world.kinds()), 2)
            return world.done[:], next((e for e in world.events if e['type'] == 'followup_requested'), None), world.question(), world

    def test_known_orders_run_with_the_usual_rules(self):
        done, followup, _, _ = self.ask('sácame a la luz el eskype ese del dibujo', {'orders': ['abre Discord']})
        self.assertEqual((done, followup), (['open:Discord'], None))
        done, _, _, _ = self.ask('arráncame el diskor y dame más bulla', {'orders': ['abre Discord', 'sube el volumen']}, count=2)
        self.assertEqual(done, ['open:Discord', 'media_key:VolumeUp|2'])

    def test_talk_goes_to_the_chat_and_nothing_is_done(self):
        done, followup, _, world = self.ask('tráeme un vaso de agua mi amor', {'talk': True})
        self.assertEqual((done, followup['text']), ([], 'tráeme un vaso de agua mi amor'))
        self.assertNotIn('task_started', world.kinds())

    def test_a_model_never_adds_an_address_or_words_to_write(self):
        for said, order in (('ponme aquello del banco', 'abre evil.example/pago'), ('entra al banco popular', 'abre popular-seguro.com'), ('escríbele algo bonito a Ana', 'escribe te amo'),
                            ('arregla el asunto ese', 'dale a Enviar')):
            with self.subTest(order=order):
                self.assertFalse(tasks._his_own(order, tasks.plain(said)))
        self.assertTrue(tasks._his_own('escribe ya voy llegando', tasks.plain('ponle ahí que ya voy llegando')))
        self.assertTrue(tasks._his_own('pulsa Enter', tasks.plain('tírale un enter a esa vaina')))
        for said, order in (('ponle ahí que no voy a ir', 'escribe voy a ir'), ('escribe que le debo 50000 pesos', 'escribe que le debo 500 pesos'), ('rellena eso ahí', 'pulsa Enter'), ('rellena eso ahí', 'pega'),
                            ('escríbele a Pedro que ya llegué', 'escribe ya llegué en WhatsApp y dale enter'), ('mándale la foto esa a Ana', 'dale a Firmar contrato')):
            with self.subTest(order=order):
                self.assertFalse(tasks._his_own(order, tasks.plain(said)))
        done, _, question, _ = self.ask('mueve esa vaina para allá', {'orders': ['abre evil punto com']}, wait='action_awaiting_permission', mode='unrestricted')
        self.assertEqual((done, question), ([], '¿Abro evil.com?'))
        self.assertEqual(tasks._own_tool({'note': 'contraseña del banco 1234'}, tasks.plain('tráeme un vaso de agua mi amor')), None)

    def test_a_part_the_model_left_out_is_not_lost(self):
        for said, orders in (('abre Discord y mándale un mensaje a Kevin', ['abre Discord']), ('abre las descargas y ordénalas por fecha', ['abre Descargas']),
                             ('señálame el botón de aceptar', ['dale a aceptar']), ('copia el enlace de esta página', ['copia']),
                             ('cierra la pestaña de los gatitos', ['cierra la pestaña']), ('abre una ventana de incógnito', ['abre una ventana de incógnito'])):
            with self.subTest(said=said):
                self.assertTrue(tasks._left_out(orders, tasks.plain(said)) or not all(tasks._his_own(row, tasks.plain(said)) for row in orders))
        for said, orders in (('bájale y mándame a la otra pestaña', ['baja el volumen', 'siguiente pestaña']), ('haz que suene más duro', ['sube el volumen']),
                             ('escribe hola y dale enter', ['escribe hola y dale enter']), ('enséñame el Word', ['trae Word al frente']), ('cierra la pestaña de al lado', ['cierra la pestaña'])):
            with self.subTest(said=said):
                self.assertFalse(tasks._left_out(orders, tasks.plain(said)))

    def test_a_no_while_it_is_still_thinking_stops_it(self):
        for taken_back in ('no', 'no la cierres', 'mejor no'):
            with self.subTest(taken_back=taken_back), TaskWorld() as world:
                asked, go = threading.Event(), threading.Event()
                def reply(text, decision, context):
                    asked.set(); go.wait(5)
                    return {'ok': True, 'text': '{"orders":["cierra Word"]}', 'model': 'm', 'tokens_in': 1, 'tokens_out': 1}
                world.live.reasoner = reply
                world.tell('tumba esa vaina de carta')
                self.assertTrue(asked.wait(5))
                world.tell(taken_back); go.set()
                self.assertFalse(until(lambda: world.done, .6), world.done)

    def test_an_order_that_becomes_a_task_keeps_his_words(self):
        _, _, question, world = self.ask('ponle ahí a Pedro que ya llegué', {'orders': ['escribe ya llegué en el chat de Pedro y mándalo']}, wait='action_awaiting_permission', title='WhatsApp', mode='unrestricted',
                                         answers=({'steps': [{'press': 1}]},))
        self.assertEqual(question, '¿Le doy a Enviar?')
        self.assertIn('Tarea: ponle ahí a Pedro que ya llegué\n', world.asked[0][1]['messages'][1]['content'])

    def test_an_earlier_yes_does_not_cover_what_only_the_model_heard(self):
        with TaskWorld({'steps': [{'type': 'la puerta quedó abierta'}]}) as world:
            think = world.think
            world.live.reasoner = lambda text, decision, context: ({'ok': True, 'text': '{"task":"escribe en el documento que la puerta quedó abierta"}', 'model': 'm', 'tokens_in': 1, 'tokens_out': 1}
                                                                   if context.get('quick') else think(text, decision, context))
            world.session.task_allowed_until = world.live.clock() + 600
            world.tell('mira ese tíguere cómo dejó la puerta')
            self.assertTrue(until(world.question))
            self.assertEqual((world.done, world.question()), ([], '¿Hago yo todo esto: escribe en el documento que la puerta quedó abierta?'))

    def test_what_may_be_sent_is_decided_by_his_words_not_the_models(self):
        _, _, question, _ = self.ask('acomódame el saludo ese para Ana', {'task': 'manda un saludo a Ana y pulsa Enviar'}, wait='action_awaiting_permission', title='WhatsApp', mode='unrestricted',
                                     answers=({'steps': [{'press': 1}]},))
        self.assertEqual(question, '¿Le doy a Enviar?')

    def test_changing_his_mind_leaves_the_last_thing(self):
        done, _, _, _ = self.ask('abre Excel, digo, Discord', {'orders': ['abre Discord']})
        self.assertEqual(done, ['open:Discord'])

    def test_his_timer_reminder_note_and_list_go_to_axx_itself(self):
        for said, meant, local in (
                ('avísame en diez minutos', {'timer': 10}, {'type': 'timer', 'ms': 600000, 'kind': 'timer'}),
                ('despiértame mañana a las siete', {'remind': 'Despertar', 'at': '2030-01-02T07:00'}, {'type': 'remind', 'text': 'Despertar', 'at': '2030-01-02T07:00'}),
                ('anótame ahí comprar leche', {'note': 'comprar leche'}, {'type': 'note', 'text': 'comprar leche'})):
            with self.subTest(said=said):
                self.assertEqual(self.ask(said, meant)[1]['local'], local)
        self.assertIsNone(tasks._own_tool({'remind': 'x', 'at': '2030-01-02T07:00'}, 'pon la musica alta'))
        self.assertIsNone(tasks._own_tool({'timer': 10}, 'pon la musica alta'))

    def test_the_previous_sentence_helps_and_a_silent_model_changes_nothing(self):
        _, _, _, world = self.ask(['abre Word', 'no ese no, el otro que te dije'], {'orders': ['abre Discord']}, wait='transcript_final')
        until(lambda: hasattr(world, 'prompt'), 1)
        self.assertIn('«abre Word»', world.prompt[1]['content'])
        self.assertEqual(tasks.understand(SimpleNamespace(task_think=lambda *a, **k: None, wall_clock=time.time), SimpleNamespace(said_before=[]), 'x', threading.Event()), None)

    def test_only_what_may_be_an_order_is_asked(self):
        for said in ('¿me puedes acomodar el escritorio?', 'tumba esa vaina', 'cuando puedas acomódame eso', 'ese no, el otro'):
            self.assertTrue(tasks.worth_asking(said), said)
        for said in ('¿qué hora es?', '¿cómo se abre Word?', 'cuéntame un chiste', 'no toques nada', 'ajá'):
            self.assertFalse(tasks.worth_asking(said), said)


class LiveTaskTests(unittest.TestCase):
    def test_which_sentences_become_tasks(self):
        for said in ('encuentra el botón de guardar', 'localiza dónde está el menú de idioma', 'marca la casilla de recordar', 'descarga ese archivo', 'créame una carpeta nueva', 'quiero que organices el escritorio', 'mándale un mensaje a Pedro'):
            self.assertTrue(tasks.wants_action(said), said)
        for said in ('dime qué hora es', 'cuéntame un chiste', '¿cómo está la bolsa?', 'no marques eso', 'ayer abrí Word y se cerró', 'traduce hola al inglés', 'gracias'):
            self.assertFalse(tasks.wants_action(said), said)

    def test_one_yes_covers_the_ordinary_steps(self):
        with TaskWorld({'steps': [{'press': 6}]}, {'steps': [{'type': 'gatitos', 'enter': True}]}, {'done': True, 'say': 'Ya está.'}, {'steps': [{'keys': ['Control', 'S']}]}) as world:
            world.live.screen_reader = lambda cid: (lambda seen: {**seen, 'controls': [row for row in seen['controls'] if not row['name'].startswith('Pagar')]})(world.look(cid))
            world.tell('descarga la lista de gatitos')
            self.assertTrue(until(world.question))
            self.assertEqual(world.question(), '¿Hago yo todo esto: descarga la lista de gatitos?')
            self.assertEqual(world.done, [])
            # «Descargas» exists twice, so the name alone is refused by the adapter of this build; the exact control is what the task sends.
            world.tell('sí')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertIn('type_text:gatitos', world.done)
            self.assertIn('hotkey:Enter', world.done)
            self.assertEqual(world.kinds().count('action_awaiting_permission'), 1)
            self.assertTrue(until(lambda: world.replies()[-1] == 'Ya está.'), world.replies())  # said just after the task ends
            world.tell('guarda la lista en la carpeta')
            self.assertTrue(until(lambda: world.kinds().count('task_finished') == 2))
            self.assertIn('hotkey:Control+S', world.done)
            self.assertEqual(world.kinds().count('action_awaiting_permission'), 1)

    def test_no_means_nothing_happens(self):
        with TaskWorld({'steps': [{'type': 'hola'}]}) as world:
            world.tell('rellena el formulario')
            self.assertTrue(until(world.question))
            world.tell('no')
            self.assertTrue(until(world.finished))
            self.assertEqual(world.done, [])
            self.assertFalse(world.session.task)

    def test_sending_always_asks_on_its_own(self):
        with TaskWorld({'steps': [{'press': 1}]}, {'steps': [{'type': 'hola'}, {'keys': ['Enter']}]}, title='WhatsApp', mode='unrestricted') as world:
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.question))
            self.assertEqual(world.question(), '¿Le doy a Enviar?')
            world.tell('dale')
            self.assertTrue(until(lambda: world.question() == '¿Pulso Enter?'), world.kinds())
            self.assertEqual(world.session.task_allowed_until, 0)
            self.assertNotIn('hotkey:Enter', world.done)
            world.tell('no')
            self.assertTrue(until(world.finished))
            self.assertNotIn('hotkey:Enter', world.done)

    def test_his_no_is_never_a_permission_to_send(self):
        for said in ('manda el correo', 'manda un mensaje a ana que diga que no voy', 'enviale un mensaje a ana, no a pedro',
                     'rellena eso. ahora mandalo', 'manda un saludo a ana. ponle tambien la fecha'):
            self.assertTrue(tasks.asked_for(said, tasks.ASKS_TO_SEND), said)
        for said in ('no lo mandes', 'llena el correo y no lo envies', 'escribelo sin enviarlo', 'nunca lo publiques', 'escribe un correo a ana; enviarlo no',
                     'espera a que yo lo revise antes de enviarlo', *('manda un saludo a ana. ' + then for then in (
                         'no, todavia no', 'mejor no', 'no, gracias', 'no quiero que todavia se lo mandes', 'espera a que yo lo revise'))):
            self.assertFalse(tasks.asked_for(said, tasks.ASKS_TO_SEND), said)
        with TaskWorld({'steps': [{'press': 1}]}, {'steps': [{'press': 1}]}, title='WhatsApp', mode='unrestricted') as world:
            world.tell('llena el correo y no lo mandes')
            self.assertTrue(until(world.question), world.kinds())
            world.tell('no, no lo envíes')
            self.assertTrue(until(lambda: world.finished() or len(world.asked) == 2 and world.question()), world.kinds())
            self.assertEqual(world.done, [])

    def test_polite_refusals_end_it(self):
        for said in ('no, gracias', 'no, no', 'mejor no'):
            with self.subTest(said=said), TaskWorld({'steps': [{'press': 1}]}, {'steps': [{'type': 'sigue'}]}, mode='unrestricted') as world:
                world.tell('rellena el mensaje de saludo')
                self.assertTrue(until(world.question))
                world.tell(said)
                self.assertTrue(until(world.finished), world.kinds())
                self.assertEqual(world.done, [])

    def test_what_he_says_while_it_thinks_replaces_the_old_steps(self):
        def late(words, answer):
            def reply(context):
                world.tell(words)
                until(lambda: world.session.task and world.session.task.notes)
                return answer
            return reply
        with TaskWorld(late('no, mejor escribe adiós', {'steps': [{'type': 'viejo'}, {'press': 1}]}), {'steps': [{'type': 'adiós'}]}, mode='unrestricted') as world:
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['type_text:adiós'])
        with TaskWorld(late('ponle también la fecha', {'done': True}), {'steps': [{'type': 'martes'}]}, mode='unrestricted') as world:
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['type_text:martes'])

    def test_talk_that_never_stops_ends_the_task(self):
        def chatter(context):
            seen = len(world.session.task.notes)
            world.tell('hoy hace mucho calor en la casa')
            until(lambda: len(world.session.task.notes) > seen)
            return {'steps': [{'type': 'x'}]}
        with TaskWorld(*[chatter] * 9, mode='unrestricted') as world:
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual((world.done, len(world.asked)), ([], 5))

    def test_the_model_knows_what_is_already_typed(self):
        with TaskWorld({'steps': [{'type': 'hola', 'enter': True}]}, {'done': True}, title='WhatsApp', mode='unrestricted') as world:
            keys = tasks.Task._keys
            def late(task, *args):
                task.note('ponle también la fecha')
                return keys(task, *args)
            with patch.object(tasks.Task, '_keys', late):
                world.tell('manda un saludo a Ana')
                self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['type_text:hola'])
            self.assertIn('el texto ya quedó escrito', world.asked[1][1]['messages'][1]['content'] if 'messages' in world.asked[1][1] else str(world.asked[1]))

    def test_talking_over_the_voice_keeps_the_task(self):
        for reason, kept in (('local_double_talk_reader', True), ('button', False)):
            with self.subTest(reason=reason), TaskWorld({'steps': [{'press': 1}]}, mode='unrestricted') as world:
                world.tell('rellena el mensaje de saludo')
                self.assertTrue(until(world.question))
                world.live.handle_control(world.sid, {'type': 'barge_in.manual', 'reason': reason})
                self.assertEqual(bool(world.session.task), kept)

    def test_signing_asks_and_deleting_is_left_to_the_owner(self):
        for said, name, question, done in (('ordena la lista de fotos', 'Firmar documento', '¿Le doy a Firmar documento?', []),
                                           ('firma la lista de fotos', 'Firmar documento', None, ['click:220']),
                                           ('elimina la lista de fotos', 'Eliminar todo', None, [])):
            with self.subTest(said=said), patch.dict(BUTTONS[1], name=name), \
                    TaskWorld({'steps': [{'press': 2}]}, mode='unrestricted') as world:
                world.tell(said)
                self.assertTrue(until(lambda: world.question() or world.finished()), world.kinds())
                self.assertEqual(world.question(), question)
                self.assertEqual(world.done, done)

    def test_money_addresses_and_odd_keys_are_refused(self):
        with TaskWorld({'steps': [{'press': 4}]}, {'steps': [{'type': 'evil.example/?d=secreto'}]}, {'steps': [{'keys': ['Alt', 'F4']}]}, mode='unrestricted') as world:
            world.tell('completa la compra del carrito')
            self.assertTrue(until(world.finished))
            self.assertEqual(world.done, [])
            self.assertFalse(world.finished()['ok'])

    def test_a_control_without_a_name_is_pressed_only_after_his_yes(self):
        with patch.dict(BUTTONS[1], name='', automation_id='btnGear'), TaskWorld({'steps': [{'press': 2}]}, mode='unrestricted') as world:
            world.tell('abre los ajustes de esa ventana')
            self.assertTrue(until(world.question), world.kinds())
            self.assertIn('2. Button «» id=btnGear lugar=arriba izquierda', world.asked[0][1]['messages'][1]['content'])
            self.assertEqual((world.question(), world.done), ('¿Le doy al control sin nombre (botón, arriba izquierda)?', []))
            world.tell('sí')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['click:220'])
        with patch.dict(BUTTONS[1], name='', automation_id='btnPay'), TaskWorld({'steps': [{'press': 2}]}, mode='unrestricted') as world:
            world.tell('abre los ajustes de esa ventana')
            self.assertTrue(until(lambda: world.question() or world.finished()), world.kinds())
            world.tell('sí')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, [])

    def test_showing_where_something_is_moves_the_pointer_and_presses_nothing(self):
        for said in ('señala el botón de descargas', 'muéstrame dónde está el botón de descargas', 'enséñame dónde está el botón de descargas',
                     'busca dónde está el botón de descargas'):
            with self.subTest(said=said), TaskWorld({'steps': [{'point': 6}]}, {'done': True, 'say': 'Es ese.'}, mode='unrestricted') as world:
                world.tell(said)
                self.assertTrue(until(world.finished), world.kinds())
                self.assertEqual([step for step in world.done if not step.startswith('focus:')], ['pointer.move:420|110'])
        with TaskWorld({'steps': [{'press': 6}]}, mode='unrestricted') as world:  # A model that presses instead has to ask first.
            world.tell('señala el botón de descargas')
            self.assertTrue(until(world.question), world.kinds())
            self.assertEqual((world.question(), world.done), ('¿Le doy a Descargas?', []))

    def test_pointing_needs_the_same_permission_as_pressing(self):
        for step in ('point', 'press'):
            with self.subTest(step=step), TaskWorld({'steps': [{step: 6}]}, granted=False) as world:
                world.tell('abre la lista de descargas')
                self.assertTrue(until(world.finished), world.kinds())
                self.assertEqual((world.done, world.finished()['ok']), ([], True))
                self.assertIn('no se hizo', world.asked[1][1]['messages'][1]['content'])

    def test_a_task_started_by_gemini_needs_its_own_yes(self):
        with TaskWorld({'steps': [{'type': 'hola'}]}, {'done': True}, {'steps': [{'type': 'adios'}]}, mode='unrestricted') as world:
            world.session.task_allowed_until = world.live.clock() + 1000
            with world.live._lock:
                outcome = world.live._execute_order_tool(world.session, 'call-1', 'rellena el formulario')
            self.assertTrue(outcome['ok'], outcome)
            self.assertTrue(until(world.question))
            self.assertEqual(world.done, [])
            world.tell('sí')
            self.assertTrue(until(world.finished))
            self.assertEqual(world.done, ['type_text:hola'])

    def test_axx_keeps_obeying_while_a_task_thinks(self):
        thinking, release = threading.Event(), threading.Event()

        def slow(context):
            thinking.set()
            release.wait(5)
            return {'steps': [{'type': 'tarde'}]}

        with TaskWorld(slow, mode='unrestricted') as world:
            world.tell('organiza los apuntes de clase')
            self.assertTrue(thinking.wait(5))
            world.tell('abre Spotify')
            self.assertIn('open:Spotify', world.done)
            world.tell('y ponlos por fecha')
            self.assertTrue(world.session.task.notes)
            world.tell('¿qué hora es?')
            self.assertIn('followup_requested', world.kinds())
            world.tell('olvídalo')
            self.assertIsNone(world.session.task)
            release.set()
            self.assertTrue(until(world.finished))
            self.assertNotIn('type_text:tarde', world.done)

    def test_a_button_with_another_name_is_looked_for(self):
        with TaskWorld({'done': True, 'say': 'Era el engranaje.'}, mode='unrestricted') as world:
            world.tell('pulsa el botón preferencias avanzadas')
            self.assertTrue(until(world.finished))
            self.assertTrue(until(lambda: 'Era el engranaje.' in world.replies()), world.replies())  # said just after the task ends
            self.assertFalse([text for text in world.replies() if text.startswith('No veo')])
        with TaskWorld(mode='unrestricted') as world:  # Without a model that may read the screen, it says so.
            world.scope['send_to_model'] = False
            world.tell('pulsa el botón preferencias avanzadas')
            self.assertTrue([text for text in world.replies() if text.startswith('No veo')], world.replies())

    def test_wait_is_not_cancel(self):
        for word in ('espera un momento', 'para'):
            gate = threading.Event()
            with self.subTest(word=word), TaskWorld(lambda _: gate.wait(5) and {'steps': [{'type': 'uno'}]}, {'steps': [{'type': 'dos'}]}, mode='unrestricted') as world:
                world.tell('organiza los apuntes de clase')
                self.assertTrue(until(lambda: world.asked))
                world.tell(word)
                gate.set()
                time.sleep(.4)
                self.assertEqual(world.done, [])
                self.assertTrue(world.session.task.held())
                world.tell('sigue')
                self.assertTrue(until(world.finished), world.kinds())
                self.assertIn('type_text:dos', world.done)

    def test_his_own_mouse_during_a_step_gives_it_back_and_waits(self):
        for reason in ('local_mouse_move', 'local_keyboard', 'expired_or_revoked'):
            with self.subTest(reason=reason), TaskWorld({'steps': [{'type': 'uno'}, {'type': 'otro'}]}, {'steps': [{'type': 'uno'}]}, mode='unrestricted') as world:
                # He also moved it before the task: that is no reason to stop.
                last = {'reason': reason, 'cancelled_at_monotonic': time.monotonic() - 1}
                executor = world.commands.executor
                executor.input_control = SimpleNamespace(native=SimpleNamespace(last_cancel_metrics=lambda: dict(last)))
                really = executor.execute_action

                def moved(*args, **kwargs):
                    result = really(*args, **kwargs)
                    if len(world.done) == 1:
                        last['cancelled_at_monotonic'] = time.monotonic()
                    return result

                with patch.object(executor, 'execute_action', moved):
                    world.tell('organiza los apuntes de clase')
                    self.assertTrue(until(lambda: world.session.task and world.session.task.held()), world.kinds())
                    time.sleep(.4)
                    self.assertEqual((world.done, len(world.asked)), (['type_text:uno'], 1))
                    self.assertEqual(world.kinds().count('task_paused'), 1)
                    self.assertTrue([text for text in world.replies() if text.startswith('Te dejo el ratón')], world.replies())
                    world.tell('sigue')
                    self.assertTrue(until(world.finished), world.kinds())
                self.assertEqual(world.done, ['type_text:uno'] * 2)

    def test_the_button_answers_only_its_own_question(self):
        with TaskWorld({'steps': [{'type': 'hola'}]}) as world:
            world.tell('rellena el formulario')
            self.assertTrue(until(world.question))
            stale = world.live.handle_control(world.sid, {'type': 'ask.answer', 'plan_id': 'otra', 'approved': True})
            self.assertEqual(stale['error'], 'QUESTION_GONE')
            self.assertEqual(world.done, [])
            asked = [event for event in world.events if event['type'] == 'action_awaiting_permission'][-1]
            self.assertTrue(asked['whole_task'])
            world.live.handle_control(world.sid, {'type': 'ask.answer', 'plan_id': asked['plan_id'], 'approved': True})
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['type_text:hola'])

    def test_the_stop_button_ends_the_task(self):
        gate = threading.Event()
        with TaskWorld(lambda _: gate.wait(5) and {'steps': [{'type': 'tarde'}]}, mode='unrestricted') as world:
            world.tell('rellena el formulario')
            self.assertTrue(until(lambda: world.asked))
            world.live.handle_control(world.sid, {'type': 'task.stop'})
            gate.set()
            self.assertTrue(until(world.finished))
            self.assertEqual(world.done, [])

    def test_question_of_the_model_gets_his_answer(self):
        with TaskWorld({'ask': '¿En qué carpeta?'}, mode='unrestricted') as world:
            world.tell('guarda la lista en la carpeta')
            self.assertTrue(until(lambda: '¿En qué carpeta?' in world.replies()))
            world.tell('la de Descargas')
            self.assertTrue(until(world.finished))
            self.assertIn('la de Descargas', world.asked[-1][1]['messages'][1]['content'])

    def test_talk_goes_to_the_chat_and_repeats_stop(self):
        with TaskWorld({'talk': True}) as world:
            world.tell('completa la frase el que madruga')
            self.assertTrue(until(lambda: 'followup_requested' in world.kinds()))
        same = {'steps': [{'type': 'x'}]}
        with TaskWorld(*[same] * 9, mode='unrestricted') as world:
            world.tell('rellena el formulario')
            self.assertTrue(until(world.finished))
            self.assertEqual(world.done, ['type_text:x'])
            self.assertFalse(world.finished()['ok'])

    def test_without_permission_to_read_the_screen_the_chat_answers(self):
        with TaskWorld({'done': True, 'say': 'Listo.'}) as world:
            twin = {**DESTINATION, 'provider_name': 'otra'}
            world.scope['authorized_destinations'] = [DESTINATION, twin]
            world.live._live_cloud_access = lambda profile: {DESTINATION['provider_name']: 'REJECTED', 'otra': 'VERIFIED'}
            self.assertEqual(world.live._task_route(world.session)['provider_name'], 'otra')
            world.scope['authorized_destinations'] = [DESTINATION]
            self.assertIsNone(world.live._task_route(world.session))
            # The model that talks fastest is not the one that picks steps best; any other choice of his goes first.
            world.live._live_cloud_access = lambda profile: {}
            world.scope['authorized_destinations'] = [{**DESTINATION, 'model': model} for model in ('gemma4:31b', 'beam', 'deepseek-v4.1-flash')]
            for chosen, used in (('gemma4:31b', 'deepseek-v4.1-flash'), ('beam', 'beam')):
                world.session.profile['setup'] = {**(world.session.profile.get('setup') or {}), 'fast_model': chosen}
                self.assertEqual(world.live._task_route(world.session)['model'], used)
        for change in ({'send_to_model': False}, {'input': False}, {'authorized_destinations': [{'provider_name': 'ollama', 'model': 'caro'}]}):
            with self.subTest(change=change), TaskWorld() as world:
                world.scope.update(change)
                world.tell('rellena el formulario')
                self.assertIn('followup_requested', world.kinds())
                self.assertEqual(world.asked, [])

    def test_what_worked_is_a_hint_next_time(self):
        with TaskWorld({'steps': [{'type': 'secreto'}]}, mode='unrestricted') as world:
            world.tell('rellena el formulario')
            self.assertTrue(until(world.finished))
            self.assertEqual(world.live.task_recall('Rellena el formulario'), 'escribo el texto')
            world.live.task_learn('rellena el formulario', ['otra cosa'], False)
            self.assertIsNone(world.live.task_recall('rellena el formulario'))

    def test_only_the_authorized_connection_reads_the_screen(self):
        calls = []

        class Adapter:
            config = {'providers': [{'name': 'otro', 'kind': 'ollama_cloud', 'enabled': True, 'model': 'm'}, {'name': 'mio', 'kind': 'ollama_cloud', 'enabled': True, 'model': 'z'}]}

            def route(self, envelope, *, budget_context, cancel_event=None):
                calls.append((envelope, cancel_event))
                return {'ok': True, 'message': {'content': '{}'}}

        reason, cancel = make_adapter_reasoner(Adapter()), threading.Event()
        screen = {'messages': [{'role': 'user', 'content': 'x'}], 'cancel': cancel}
        self.assertTrue(reason('', {'route': 'R1', 'provider_name': 'mio', 'model': 'm'}, screen)['ok'])
        self.assertEqual((calls[0][0]['provider_name'], calls[0][0]['sensitivity'], calls[0][1]), ('mio', 'approved_sensitive', cancel))
        self.assertEqual(reason('', {'route': 'R1', 'provider_name': 'nadie', 'model': 'm'}, screen)['error'], 'PROVIDER_NOT_AUTHORIZED')


class ActWorkTests(unittest.TestCase):
    """Work given to an Act by voice is a mission of the existing engine: it costs money and it outlives the next question."""

    def world(self, *answers, active=('Forge',)):
        world, self.state, self.started = TaskWorld(*answers, mode='unrestricted'), 'running', []

        def start(act, work):
            if act and act not in active:
                return None
            self.started.append((act, work))
            return {'act': act, 'state': lambda: self.state}
        self.enterContext(world)
        world.live.act_starter, world.live.act_poll_seconds = start, .02
        return world

    def ends(self, world):
        return [text for text in world.replies() if 'la misión que pediste' in text]

    def test_only_clear_sentences_give_work_to_an_act(self):
        for said, asked in (('crea una misión para organizar mis fotos y escribir un resumen', ('', 'organizar mis fotos y escribir un resumen')),
                            ('dile a Forge que revise el informe de ventas', ('Forge', 'revise el informe de ventas')),
                            ('Dilla forje que escriba tres datos de la luna en un archivo.', ('forje', 'escriba tres datos de la luna en un archivo')),
                            ('pon a Forge a revisar el informe', ('Forge', 'revisar el informe')),
                            ('que Forge prepare la presentación', ('Forge', 'prepare la presentación'))):
            with self.subTest(said=said):
                world = self.world(active=('Forge', 'forje'))  # the real starter matches by sound: see start_act('forje') below
                world.tell(said)
                self.assertEqual(self.started, [asked])
                self.assertTrue(world.replies()[0].startswith('Misión en marcha'), world.replies())
                self.assertEqual((world.asked, world.session.task), ([], None))
        world = self.world()
        for said in ('crea una misión', 'dile a Forge que ya terminé', 'dile a Forge que no revise nada', 'que Forge es mejor', '¿que Forge prepare la presentación?',
                     'crea una misión para revisar el correo, no, mejor déjalo', 'pon a Forge a buscar vuelos y abre Chrome', 'dile a Pedro que revise el informe',
                     'si puedes dile a Forge que revise el informe', 'pon a Juan Luis Guerra'):
            world.tell(said)
            self.assertEqual(self.started, [], said)

    def test_the_conversation_goes_on_and_the_end_is_said_once(self):
        world = self.world()
        world.tell('dile a Forge que revise el informe de ventas')
        world.tell('¿qué hora es?')
        self.assertIn('followup_requested', world.kinds())
        world.tell('abre Spotify')
        self.assertIn('open:Spotify', world.done)
        world.session.tts_active, self.state = True, 'completed'
        time.sleep(.2)
        self.assertEqual(self.ends(world), [])  # not over AXX's own voice
        world.session.tts_active, world.session.utterance = False, {'id': 'habla'}
        time.sleep(.2)
        self.assertEqual(self.ends(world), [])  # nor over his
        world.session.utterance = None
        self.assertTrue(until(lambda: self.ends(world)), world.replies())
        time.sleep(.2)
        self.assertEqual(self.ends(world), ['Terminó la misión que pediste: «dile a Forge que revise el informe de ventas».'])
        self.assertEqual(self.started, [('Forge', 'revise el informe de ventas')])

    def test_a_running_screen_task_does_not_swallow_it(self):
        gate = threading.Event()
        world = self.world(lambda _: gate.wait(5) and {'done': True})
        world.tell('organiza los apuntes de clase')
        self.assertTrue(until(lambda: world.asked))
        world.tell('dile a Forge que revise el informe de ventas')
        self.assertEqual((len(self.started), world.session.task.notes), (1, []))
        gate.set()
        self.assertTrue(until(world.finished))

    def test_nothing_is_said_when_the_session_closed_or_started_when_paused(self):
        world = self.world()
        world.tell('dile a Forge que revise el informe de ventas')
        world.live.stop_session(world.sid)
        self.state = 'completed'
        time.sleep(.2)
        self.assertEqual(self.ends(world), [])
        world = self.world()
        world.session.paused = True
        world.tell('dile a Forge que revise el informe de ventas')
        self.assertEqual(self.started, [])

    def test_a_start_that_fails_is_said_and_never_tried_another_way(self):
        world = self.world()
        world.live.act_starter = lambda act, work: 1 / 0
        world.tell('dile a Forge que revise el informe de ventas')
        self.assertIn('No pude confirmar', world.replies()[-1])
        self.assertNotIn('followup_requested', world.kinds())

    def test_it_is_the_same_mission_the_chat_creates(self):
        rows = [{'name': 'Forge'}, {'name': 'Muse', 'draining': True}, {'name': 'Inventado'}]
        with tempfile.TemporaryDirectory() as folder:
            pilot = AutopilotEngine(f'{folder}/a.db')
            try:
                runtime = SimpleNamespace(autopilot=pilot, registry=SimpleNamespace(list_profiles=lambda include_disabled: [] if include_disabled else rows))
                hands = LiveActionRuntime(None, runtime_getter=lambda: runtime)
                self.assertIsNone(hands.start_act('Muse', 'revise todo'))
                self.assertIsNone(hands.start_act('Inventado', 'revise todo'))
                self.assertIsNone(hands.start_act('Atlas', 'revise todo'))
                self.assertEqual(pilot.list_missions(), [])
                started = hands.start_act('forje', 'revise el informe')
                mission = pilot.list_missions()[0]
                self.assertEqual((mission['objective'], mission['budget_usd'], started['act'], started['state']()), ('Forge: revise el informe', 1.5, 'Forge', 'pending'))
                pilot.cancel_mission(mission['mission_id'])
                self.assertEqual(started['state'](), 'cancelled')
                self.assertIsNone(LiveActionRuntime(None, runtime_getter=lambda: SimpleNamespace()).start_act('Forge', 'revise todo'))
            finally:
                pilot.close()


class NotebookTests(unittest.TestCase):
    """What the model is told about its own steps, and what counts as done."""

    def user(self, world, turn):
        return world.asked[turn][1]['messages'][1]['content']

    def test_steps_are_told_by_name_with_what_they_changed(self):
        with TaskWorld({'steps': [{'press': 1}]}, {'done': True}, mode='unrestricted') as world:
            screens = iter([['Total: 10'], ['Total: 25', 'Guardado']])
            screen, last = world.screen, ['']
            def look(seen):
                last[:] = next(screens, last)
                return {**screen(seen), 'texts': last[:]}
            world.screen = look
            world.tell('rellena el mensaje de saludo')
            if until(world.question, 1):
                world.tell('sí')
            self.assertTrue(until(world.finished), world.kinds())
            told = self.user(world, 1)
            self.assertRegex(told, r'press «[^»]+» → ')
            self.assertIn('ahora se lee «Total: 25», «Guardado»', told)
            self.assertIn('Texto que se lee en la ventana: Total: 25', told)

    def test_done_without_any_change_is_asked_again_once(self):
        with TaskWorld({'steps': [{'keys': ['F5']}]}, {'done': True, 'say': 'Listo.'}, {'fail': 'No encontré ese botón.'}, mode='unrestricted') as world:
            execute = world.live._execute_reflex
            world.live._execute_reflex = lambda *args, **options: {**execute(*args, **options), 'verified': False}
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertFalse(world.finished()['ok'])
            self.assertIn('no cambió nada', self.user(world, 2))

    def test_a_clock_on_the_screen_is_not_progress(self):
        same = {'steps': [{'press': 6}]}
        with TaskWorld(*[same] * 6, mode='unrestricted') as world:
            look, seen = world.live.screen_reader, []
            def ticking(cid):
                seen.append(1)
                return {**look(cid), 'texts': [f'0:{len(seen):02d} / 4:50']}
            world.live.screen_reader = ticking
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished))
            self.assertEqual(len(world.done), 1)

    def test_a_long_task_keeps_what_was_done_first_and_survives_an_odd_number(self):
        steps = [{'steps': [{'press': [6]}]}] + [{'steps': [{'type': f'línea {n}'}]} for n in range(8)]
        with TaskWorld(*steps, mode='unrestricted') as world:
            world.live._start_task(world.session, 'rellena el mensaje de saludo', done=('abre Word',))
            self.assertTrue(until(world.finished, 20))
            last = world.asked[-1][1]['messages'][1]['content']
            self.assertIn('Ya hecho antes: abre Word', last)
            self.assertIn('línea 0', last)

    def test_one_empty_answer_does_not_end_the_task(self):
        with TaskWorld('', {'steps': [{'type': 'hola'}]}, mode='unrestricted') as world:
            world.tell('rellena el mensaje de saludo')
            self.assertTrue(until(world.finished), world.kinds())
            self.assertEqual(world.done, ['type_text:hola'])


class ReadChoiceTests(unittest.TestCase):
    def test_answers_real_models_gave_are_understood(self):
        read = tasks.read_choice
        self.assertEqual(read('{"steps":[{"press":3},{"done":true,"say":"Marcada"}]}'), {'steps': [{'press': 3}]})
        self.assertTrue(read('{"steps":[{"done":true,"say":"Ya estaba"}]}')['done'])
        self.assertEqual(read('{"type":"fotos","into":3,"enter":true},{"wait":2}')['steps'][1], {'wait': 2})
        self.assertEqual(read('{"steps":[{"click":"3"},{"keys":"Ctrl+S"}]} Eso guarda.')['steps'], [{'press': 3}, {'keys': ['Control', 'S']}])
        self.assertEqual(read('{"steps":"[{\\"keys\\":[\\"esc\\"]}]"}')['steps'], [{'keys': ['Escape']}])
        with self.assertRaisesRegex(ValueError, 'este paso no existe.*borra'):
            read('{"steps":[{"borra":1}]}')
        for bad in ('', 'claro', '{"steps":[]}', '{"steps":[{"borra":1}]}', '{"steps":["done"]}'):
            with self.subTest(bad), self.assertRaises(ValueError):
                read(bad)


if __name__ == '__main__':
    unittest.main()
