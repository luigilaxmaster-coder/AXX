"""Independent LIVE race regressions with inert ASR and action providers.

No microphone, network, model, application launch or desktop input is used.
"""
from __future__ import annotations

import tempfile
import threading
import unittest
import http.server
import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from backend.live import protocol as proto
from backend.live.service import LiveService


class InertBroker:
    def status(self, conversation_id, **kwargs):
        return {'active': True, 'level': 'P3', 'mode': 'assistant'}

    def evaluate(self, conversation_id, request, **kwargs):
        return {'decision': 'ALLOW', 'category': 'ALLOW_SCOPED',
                'reason_code': 'TEST_ONLY', 'level': 'P3'}


class HeldASR:
    """Model a provider that returns a late result after cancellation."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.cancelled = []

    def transcribe(self, body):
        self.entered.set()
        if not self.release.wait(3):
            raise TimeoutError('Test ASR was not released')
        return {'text': 'Abre Calculadora'}

    def cancel(self, request_id):
        self.cancelled.append(request_id)


class IndependentLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.events = []
        self.effects = []
        self.services = []
        self.brokers = []
        self.releases = []

    def tearDown(self):
        for event in self.releases:
            event.set()
        for service in self.services:
            service._asr_executor.submit(lambda: None).result(timeout=4)
            service.close()
        for broker in self.brokers:
            broker.close()
        self.tmp.cleanup()

    def service(self, *, asr=None, execute=None, cancel=None):
        def inert_effect(snapshot, action, text, plan):
            self.effects.append(plan['operation_id'])
            return {'state': 'succeeded', 'postconditions_passed': True,
                    'operation_id': plan['operation_id'], 'command_id': action['command_id']}

        directory = Path(self.tmp.name) / str(len(self.services))
        service = LiveService(directory, directory / 'state.db', transcription=asr,
                              broker_getter=InertBroker, action_executor=execute or inert_effect,
                              cancel_operation=cancel, config_getter=lambda: {'providers': []})
        self.services.append(service)
        session_id = service.create_session('independent')['session']['live_session_id']
        service.attach_socket(session_id, self.events.append)
        service.handle_control(session_id, {'type': 'audio.start'})
        return service, session_id

    def queue_final(self, service, session_id):
        """Schedule the public audio pipeline's final worker without live VAD input."""
        with service._lock:
            session = service.session(session_id)
            service._on_speech_started(session, {'during_tts': False},
                                       b'\x00' * proto.FRAME_BYTES, service.clock())
            service._schedule_final(session, service.clock())

    @contextmanager
    def socket_fixture(self, service, session_id):
        from websockets.sync.client import connect
        from backend.live.ws import serve_websocket

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                # Loopback-only fixture. Production ticket and host validation
                # remain separately exercised by LiveHttpWsTests.
                serve_websocket(self, service, session_id)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        runner = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': 0.02}, daemon=True)
        runner.start()
        try:
            with connect(f'ws://127.0.0.1:{server.server_port}/',
                         open_timeout=2, close_timeout=1) as socket:
                yield socket
        finally:
            server.shutdown()
            server.server_close()
            runner.join(2)

    def test_pause_resume_rejects_late_pre_pause_asr_and_allows_a_fresh_turn(self):
        asr = HeldASR()
        self.releases.append(asr.release)
        service, session_id = self.service(asr=asr)
        self.queue_final(service, session_id)
        self.assertTrue(asr.entered.wait(2), 'Final ASR never entered')
        service.handle_control(session_id, {'type': 'session.pause'})
        service.handle_control(session_id, {'type': 'session.resume'})
        asr.release.set()
        service._asr_executor.submit(lambda: None).result(timeout=3)
        self.assertEqual(self.effects, [], 'Pre-pause ASR performed a stale action')
        self.assertTrue(asr.cancelled, 'Pause never requested ASR cancellation')
        self.assertFalse(any(e['type'] == 'transcript_final' for e in self.events))
        service.handle_text(session_id, 'Abre Calculadora')
        self.assertEqual(len(self.effects), 1, 'Fresh intent must still be executable')

    def test_manual_interrupt_rejects_late_asr_without_replaying_the_instruction(self):
        asr = HeldASR()
        self.releases.append(asr.release)
        service, session_id = self.service(asr=asr)
        self.queue_final(service, session_id)
        self.assertTrue(asr.entered.wait(2))
        service.handle_control(session_id, {'type': 'barge_in.manual'})
        asr.release.set()
        service._asr_executor.submit(lambda: None).result(timeout=3)
        self.assertEqual(self.effects, [], 'Manual cancellation replayed the old ASR turn')
        self.assertTrue(asr.cancelled)

    def test_old_tts_events_do_not_clear_or_contaminate_a_new_generation(self):
        service, session_id = self.service()
        session = service.session(session_id)
        with service._lock:
            old = service._speak(session, 'Primera respuesta. Otra frase.')['tts_generation']
        service.handle_control(session_id, {'type': 'barge_in.manual'})
        with service._lock:
            current = service._speak(session, 'Respuesta a la nueva pregunta.')['tts_generation']
        for event in ('tts.played', 'tts.done', 'tts.error', 'tts.started'):
            with self.subTest(event=event):
                before = (session.tts_active, session.tts_text, session.tts_heard,
                          session.last_error, session.tts_generation)
                service.handle_control(session_id, {'type': event, 'tts_generation': old,
                                                    'text': 'Audio anterior.', 'message': 'Error anterior.',
                                                    'first_audio_ms': 1.0})
                self.assertEqual(before, (session.tts_active, session.tts_text, session.tts_heard,
                                          session.last_error, session.tts_generation))
        self.assertEqual(session.tts_generation, current)
        service.handle_control(session_id, {'type': 'tts.played', 'tts_generation': current,
                                            'text': 'Respuesta a la nueva pregunta.'})
        service.handle_control(session_id, {'type': 'tts.done', 'tts_generation': current})
        self.assertFalse(session.tts_active)
        self.assertEqual(session.tts_heard, 'Respuesta a la nueva pregunta.')

    def test_pause_requests_cancel_but_preserves_a_late_verified_effect(self):
        entered, release = threading.Event(), threading.Event()
        self.releases.append(release)
        cancellations = []

        def held_effect(snapshot, action, text, plan):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('Test effect was not released')
            # The effect happened before cancellation could be confirmed.
            return {'state': 'succeeded', 'postconditions_passed': True,
                    'operation_id': plan['operation_id'], 'command_id': action['command_id']}

        service, session_id = self.service(
            execute=held_effect, cancel=lambda cid, operation, reason: cancellations.append(operation) or False)
        runner = threading.Thread(target=service.handle_text, args=(session_id, 'Abre Calculadora'))
        runner.start()
        try:
            self.assertTrue(entered.wait(2))
            service.handle_control(session_id, {'type': 'session.pause'})
            self.assertEqual(len(cancellations), 1, 'Pause did not cancel the in-flight operation')
        finally:
            release.set()
            runner.join(3)
        self.assertFalse(runner.is_alive())
        self.assertEqual(len(service.session(session_id).verified_effects), 1)
        self.assertFalse(any(e['type'] == 'assistant_reply' for e in self.events),
                         'A late completion must not speak over the pause')
        self.assertTrue(any(e['type'] == 'action.cancel_unconfirmed' for e in self.events))

    def test_socket_interrupt_is_read_while_a_typed_action_waits_for_the_host(self):
        """Exercise the actual socket loop, including its control dispatch thread."""
        entered, release, cancelled = threading.Event(), threading.Event(), threading.Event()
        self.releases.append(release)

        def held_effect(snapshot, action, text, plan):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('Test effect was not released')
            return {'state': 'cancelled', 'postconditions_passed': False,
                    'operation_id': plan['operation_id'], 'command_id': action['command_id']}

        service, session_id = self.service(execute=held_effect,
                                           cancel=lambda *args: cancelled.set() or True)

        with self.socket_fixture(service, session_id) as socket:
            socket.send(json.dumps({'type': 'turn.text', 'text': 'Abre Calculadora'}))
            self.assertTrue(entered.wait(2))
            socket.send(json.dumps({'type': 'barge_in.manual'}))
            try:
                self.assertTrue(cancelled.wait(0.5),
                                'Socket could not process interruption while the host action waited')
            finally:
                release.set()

    def test_socket_queue_is_bounded_and_stop_discards_pending_effects(self):
        from backend.live.ws import MAX_PENDING_CONTROLS

        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        cancelled = threading.Event()
        self.releases.append(release)

        def held_effect(snapshot, action, text, plan):
            self.effects.append(plan['operation_id'])
            entered.set()
            if not release.wait(3):
                raise TimeoutError('Test effect was not released')
            finished.set()
            return {'state': 'cancelled', 'postconditions_passed': False,
                    'operation_id': plan['operation_id'], 'command_id': action['command_id']}

        service, session_id = self.service(execute=held_effect,
                                           cancel=lambda *args: cancelled.set() or True)
        with self.socket_fixture(service, session_id) as socket:
            try:
                socket.send(json.dumps({'type': 'turn.text', 'text': 'Abre Calculadora'}))
                self.assertTrue(entered.wait(2))
                for _ in range(MAX_PENDING_CONTROLS + 1):
                    socket.send(json.dumps({'type': 'turn.text', 'text': 'Abre Bloc de notas'}))
                # The actual transport must reject excess work before any effect
                # completes, while still allowing cancellation and WebSocket ping.
                for _ in range(30):
                    event = json.loads(socket.recv(timeout=1))
                    if event.get('code') == 'CONTROL_BUSY':
                        break
                else:
                    self.fail('No queue backpressure was reported')
                self.assertTrue(socket.ping().wait(0.5), 'Ping stalled behind an action')
                socket.send(json.dumps({'type': 'session.stop'}))
                self.assertTrue(cancelled.wait(0.5))
            finally:
                release.set()
        self.assertTrue(finished.wait(1))
        self.assertTrue(service.session(session_id).closed)
        self.assertEqual(len(self.effects), 1, 'Stop replayed queued effects')

    def test_internal_dispatch_token_rejects_reconnect_and_closed_transport(self):
        service, session_id = self.service()
        generation = service.session(session_id).generation
        service.handle_control(session_id, {'type': 'session.pause'})
        service.handle_control(session_id, {'type': 'session.resume'})
        result = service.handle_control(session_id, {'type': 'turn.text', 'text': 'Abre Calculadora'},
                                        _expected_generation=generation)
        self.assertEqual(result.get('ignored'), 'stale_control_generation')
        closed = threading.Event()
        closed.set()
        generation = service.session(session_id).generation
        result = service.handle_control(session_id,
                                        {'type': 'tool.fragment', 'call_id': 'late', 'tool': 'open_app',
                                         'arguments': {'application': 'calculator'}},
                                        _expected_generation=generation, _cancelled=closed)
        self.assertEqual(result.get('ignored'), 'stale_control_generation')
        self.assertEqual(self.effects, [])

    def test_initiative_uses_resolved_command_scope_instead_of_client_authority(self):
        from backend.permission_broker import UnifiedPermissionBroker

        broker = UnifiedPermissionBroker(str(Path(self.tmp.name) / 'initiative.db'))
        self.brokers.append(broker)
        broker.authorize_level('independent', {'level': 'P3', 'scope': 'desktop',
                                              'applications': ['chrome'], 'all_apps': False,
                                              'observe': False, 'computer_use': False,
                                              'live_context': False, 'duration_minutes': 15})
        service, _ = self.service()
        service.broker_getter = lambda: broker
        command = {'risk': 'desktop_open', 'execution_enabled': True}
        service.runtime_getter = lambda: SimpleNamespace(
            command_service=SimpleNamespace(commands={'axx.desktop.installed_app': command}))
        app = ['notepad']
        service.action_resolver = lambda *args: {
            'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': app[0]}}
        service.save_profile({'presence': {'initiative_level': 'I4'}})
        session_id = service.create_session('independent')['session']['live_session_id']
        proposal = {'effect': 'act', 'text': 'Abre Chrome', 'risk': 'low', 'authorized': True,
                    'authorization_request': {'effect': 'conversation', 'identity': {'app': 'chrome'}}}
        result = service.evaluate_initiative(session_id, proposal)
        self.assertEqual(result['decision'], 'ASK', 'A claimed grant admitted another application')
        app[0] = 'chrome'
        result = service.evaluate_initiative(session_id, proposal)
        self.assertEqual(result['decision'], 'ALLOW')
        self.assertEqual(self.effects, [], 'Evaluating initiative must never dispatch effects')

    def test_a_slow_socket_writer_does_not_block_another_live_session(self):
        from websockets.sync.client import connect
        from websockets.exceptions import ConnectionClosed
        from backend.live.ws import serve_websocket, MAX_PENDING_FRAMES

        service, slow_id = self.service()
        fast_id = service.create_session('responsive')['session']['live_session_id']
        stalled, release, detached = threading.Event(), threading.Event(), threading.Event()
        self.releases.append(release)

        class GateWriter:
            """Inject output backpressure after the HTTP handshake has been sent."""
            def __init__(self, original):
                self.original = original

            def write(self, data):
                if data[:1] != b'H':
                    stalled.set()
                    if not release.wait(3):
                        raise TimeoutError('Test socket writer was not released')
                return self.original.write(data)

            def __getattr__(self, name):
                return getattr(self.original, name)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == '/slow':
                    self.wfile = GateWriter(self.wfile)
                try:
                    serve_websocket(self, service, slow_id if self.path == '/slow' else fast_id)
                finally:
                    if self.path == '/slow':
                        detached.set()

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        runner = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': 0.02}, daemon=True)
        runner.start()
        try:
            with connect(f'ws://127.0.0.1:{server.server_port}/slow',
                         open_timeout=2, close_timeout=0.2) as slow_socket:
                self.assertTrue(stalled.wait(1), 'Slow output path did not enter')
                try:
                    with connect(f'ws://127.0.0.1:{server.server_port}/fast',
                                 open_timeout=2, close_timeout=0.2) as fast_socket:
                        self.assertTrue(fast_socket.ping().wait(0.5),
                                        'An unrelated LIVE session was blocked by a stalled writer')
                        for _ in range(MAX_PENDING_FRAMES + 2):
                            slow_socket.send(json.dumps({'type': 'ping'}))
                        with self.assertRaises(ConnectionClosed):
                            slow_socket.recv(timeout=1)
                        self.assertTrue(detached.wait(1), 'Saturated socket did not detach')
                        self.assertFalse(service.session(slow_id).socket_attached)
                        self.assertTrue(fast_socket.ping().wait(0.5), 'Saturation affected another session')
                finally:
                    release.set()
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            runner.join(2)

    def test_transport_loss_during_prepare_never_reaches_effect_dispatch(self):
        for event_type in ('transcript_final', 'action_preparing', 'action_started'):
            with self.subTest(event=event_type):
                service, session_id = self.service(cancel=lambda *args: True)

                def sender(event):
                    self.events.append(event)
                    if event['type'] == event_type:
                        service.detach_socket(session_id, sender)

                service.attach_socket(session_id, sender)
                service.handle_text(session_id, 'Abre Calculadora')
                self.assertEqual(self.effects, [])
                self.assertFalse(service.session(session_id).socket_attached)


if __name__ == '__main__':
    unittest.main()
