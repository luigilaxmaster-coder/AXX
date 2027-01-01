"""Interruptions use a real loopback LIVE socket and inert host actions."""
from __future__ import annotations

import json
import threading
import unittest

from backend.live import protocol as proto
from backend.live.ws import MAX_PENDING_CONTROLS
from backend.tests import test_presence_independent_live as fixtures


class PriorityTurnTests(unittest.TestCase):
    setUp = fixtures.IndependentLiveTests.setUp
    tearDown = fixtures.IndependentLiveTests.tearDown
    service = fixtures.IndependentLiveTests.service
    socket_fixture = fixtures.IndependentLiveTests.socket_fixture

    def held_action(self, *, confirmed=True):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.cancelled = threading.Event()
        self.replacement = threading.Event()
        self.cancellations = []
        self.releases.append(self.release)

        def execute(snapshot, action, text, plan):
            self.effects.append(text)
            if len(self.effects) == 1:
                self.entered.set()
                if not self.release.wait(5):
                    raise TimeoutError('Host effect not released')
            else:
                self.replacement.set()
            # Simulate a host that reports a verified effect after cancel.
            return {'state': 'succeeded', 'postconditions_passed': True,
                    'operation_id': plan['operation_id'], 'command_id': action['command_id']}

        def cancel(cid, operation, reason):
            self.cancellations.append(operation)
            self.cancelled.set()
            return confirmed

        return self.service(execute=execute, cancel=cancel)

    @staticmethod
    def send(ws, text):
        ws.send(json.dumps({'type': 'turn.text', 'text': text}))

    def read_until(self, ws, predicate):
        events = []
        for _ in range(80):
            event = json.loads(ws.recv(timeout=1))
            events.append(event)
            if predicate(event):
                return events
        self.fail('Missing expected event')

    def test_ack_tracks_admission_not_completion_and_stop_bypasses_full_queue(self):
        service, sid = self.held_action()
        with self.socket_fixture(service, sid) as ws:
            def admitted(n, text):
                ws.send(json.dumps({'type': 'turn.text', 'client_turn_id': n, 'text': text}))
                event = self.read_until(ws, lambda e: e['type'] == 'turn.ack')[-1]
                self.assertEqual((event['client_turn_id'], event['live_session_id']), (n, sid))
                return event['accepted']

            try:
                self.assertFalse(admitted(1, ' '))
                self.assertTrue(admitted(2, 'Abre Calculadora'))
                self.assertTrue(self.entered.wait(2))
                for index in range(MAX_PENDING_CONTROLS):
                    self.assertTrue(admitted(index + 3, 'Abre Excel'))
                self.assertFalse(admitted(99, 'Abre Spotify'))
                self.assertTrue(admitted(100, 'Detente'))
                self.assertTrue(self.cancelled.is_set())
                self.assertEqual(len(self.effects), 1)
            finally:
                self.release.set()

    def test_stop_preempts_full_socket_queue_and_keeps_late_receipt_silent(self):
        service, sid = self.held_action()
        with self.socket_fixture(service, sid) as ws:
            self.send(ws, 'Abre Calculadora')
            self.assertTrue(self.entered.wait(2))
            for _ in range(MAX_PENDING_CONTROLS + 1):
                self.send(ws, 'Abre Excel')
            self.read_until(ws, lambda e: e.get('code') == 'CONTROL_BUSY')
            try:
                self.send(ws, 'Detente')
                self.assertTrue(self.cancelled.wait(.75), 'Stop blocked by the ordinary queue')
                self.read_until(ws, lambda e: e['type'] == 'paused')
                self.assertTrue(ws.ping().wait(.5))
            finally:
                self.release.set()
            events = self.read_until(ws, lambda e: e['type'] == 'action_verified' and e.get('stale'))
            self.assertTrue(events[-1]['verified_effect_preserved'])
            self.assertFalse(any(e['type'] == 'assistant_reply' for e in events))
            self.assertTrue(service.session(sid).paused)
            self.assertEqual(len(self.effects), 1)

    def test_correction_is_authorized_and_dispatched_before_stalled_host_returns(self):
        service, sid = self.held_action()
        with self.socket_fixture(service, sid) as ws:
            self.send(ws, 'Abre Calculadora')
            self.assertTrue(self.entered.wait(2))
            self.send(ws, 'Abre Spotify')
            try:
                self.send(ws, 'No, mejor abre Excel')
                self.assertTrue(self.cancelled.wait(.75))
                self.assertTrue(self.replacement.wait(1))
                self.read_until(ws, lambda e: e['type'] == 'assistant_reply')
                self.assertTrue(ws.ping().wait(.5))
            finally:
                self.release.set()
            events = self.read_until(ws, lambda e: e['type'] == 'action_verified' and e.get('stale'))
            self.assertFalse(any(e['type'] == 'assistant_reply' for e in events))
            self.assertEqual(len(self.cancellations), 1)
            self.assertEqual(len(self.effects), 2)
            self.assertIn('excel', self.effects[1].lower())

    def test_interrupt_during_silent_action_does_not_double_cancel_unconfirmed_effect(self):
        service, sid = self.held_action(confirmed=False)
        runner = threading.Thread(target=service.handle_text, args=(sid, 'Abre Calculadora'))
        runner.start()
        try:
            self.assertTrue(self.entered.wait(2))
            with service._lock:
                session = service.session(sid)
                service._on_speech_started(session, {'during_tts': False},
                                           b'\x00' * proto.FRAME_BYTES, service.clock())
                utterance = session.utterance
                for text in ('ajá', 'abre Chrome', 'escribe detente', 'para atrás'):
                    service._process_partial(session, utterance, text, 10., service.clock())
                    self.assertFalse(self.cancelled.is_set(), text)
                for _ in range(2):
                    service._process_partial(session, utterance, 'Detente', 10., service.clock())
                self.assertTrue(self.cancelled.is_set())
                self.assertEqual(utterance['generation_at_start'], session.generation)
                self.assertIsNotNone(session.active_operation)
                service._process_final(session, utterance, 'Detente', 20., service.clock())
                self.assertEqual(len(self.cancellations), 1)
                self.assertTrue(session.paused)
                self.assertEqual(len(self.effects), 1)
        finally:
            self.release.set()
            runner.join(2)
        self.assertFalse(runner.is_alive())
        self.assertEqual(len(session.verified_effects), 1)
        self.assertFalse(any(e['type'] == 'assistant_reply' for e in self.events))

    def test_http_text_correction_does_not_bypass_authorization(self):
        service, sid = self.held_action()
        runner = threading.Thread(target=service.handle_text, args=(sid, 'Abre Calculadora'))
        runner.start()
        try:
            self.assertTrue(self.entered.wait(2))
            class Deny(fixtures.InertBroker):
                def evaluate(self, conversation_id, request, **kwargs):
                    return {'decision': 'DENY', 'category': 'DENY', 'reason_code': 'REVOKED'}
            service.broker_getter = Deny
            service.handle_text(sid, 'No, mejor abre Excel')
            self.assertTrue(self.cancelled.is_set())
            self.assertEqual(len(self.effects), 1)
            self.assertTrue(any(e['type'] == 'action_denied' for e in self.events))
        finally:
            self.release.set()
            runner.join(2)

    def test_late_resolver_cannot_publish_preparation_or_start_a_stale_action(self):
        service, sid = self.service()
        entered, release = threading.Event(), threading.Event()
        self.releases.append(release)

        def resolve(snapshot, semantic, clause):
            entered.set()
            release.wait(3)
            return {'command_id': semantic['command_id'], 'inputs': semantic['inputs']}

        service.action_resolver = resolve
        runner = threading.Thread(target=service.handle_text, args=(sid, 'Abre Calculadora'))
        runner.start()
        try:
            self.assertTrue(entered.wait(2))
            service.handle_text(sid, 'Detente')
        finally:
            release.set()
            runner.join(2)
        self.assertFalse(runner.is_alive())
        self.assertFalse(self.effects)
        self.assertFalse(any(e['type'] == 'action_prepared' for e in self.events))
        self.assertTrue(service.session(sid).paused)

    def test_mixed_stop_does_not_release_a_preexisting_pause(self):
        service, sid = self.service()
        service.handle_control(sid, {'type': 'session.pause'})
        service.handle_text(sid, 'Para y abre Excel')
        self.assertTrue(service.session(sid).paused)
        self.assertFalse(self.effects)

    def test_unconfirmed_host_cancel_blocks_replacement_without_claiming_success(self):
        service, sid = self.held_action(confirmed=False)
        with self.socket_fixture(service, sid) as ws:
            self.send(ws, 'Abre Calculadora')
            self.assertTrue(self.entered.wait(2))
            try:
                self.send(ws, 'No, abre Excel')
                self.assertTrue(self.cancelled.wait(.75))
                events = self.read_until(ws, lambda e: e['type'] == 'action_deferred')
                self.assertEqual(events[-1]['reason'], 'operation_pending')
                self.assertTrue(any(e['type'] == 'action.cancel_unconfirmed' for e in events))
                self.assertEqual(len(self.effects), 1)
            finally:
                self.release.set()
            self.read_until(ws, lambda e: e['type'] == 'action_verified' and e.get('stale'))
            self.assertEqual(len(self.effects), 1)

    def test_a_new_socket_invalidates_even_a_deferred_correction(self):
        service, sid = self.service()
        release = threading.Event()
        self.releases.append(release)
        held = service._native_executor.submit(release.wait, 3)
        with self.socket_fixture(service, sid) as ws:
            self.send(ws, 'No, abre Excel')
            self.read_until(ws, lambda e: e['type'] == 'planning_cancelled')
            try:
                service.attach_socket(sid, self.events.append)
                self.assertIsNotNone(service.session(sid).pending_redirect)
            finally:
                release.set()
            held.result(timeout=1)
            service._native_executor.submit(lambda: None).result(timeout=1)
            self.assertEqual(self.effects, [])
            self.assertIsNone(service.session(sid).pending_redirect)

    def test_reader_remains_available_while_corrected_host_action_is_running(self):
        service, sid = self.held_action()
        with self.socket_fixture(service, sid) as ws:
            self.send(ws, 'Para y abre Excel')
            self.assertTrue(self.entered.wait(2))
            try:
                self.send(ws, 'Detente')
                self.assertTrue(self.cancelled.wait(.75))
                self.read_until(ws, lambda e: e['type'] == 'paused')
            finally:
                self.release.set()
            self.read_until(ws, lambda e: e['type'] == 'action_verified' and e.get('stale'))
            self.assertEqual(len(self.effects), 1)

    def test_only_unambiguous_priority_markers_preempt(self):
        service, _ = self.service()
        for text in ('¿Qué significa detente?', 'ajá', 'abre Excel', 'escribe detente',
                     'Busca no, mejor abre Excel', 'para atrás', 'no abras Chrome', '«detente»',
                     'corrige este documento', 'era un chiste', '', 'x' * 4001, None, ['cancel']):
            self.assertIsNone(service.priority_text(text), text)
        for text in ('Detente', 'cancela', 'pausa', 'espera un chin', 'para y abre Chrome',
                     'No, haz otra cosa', 'No, mejor abre Excel'):
            self.assertIsNotNone(service.priority_text(text), text)
