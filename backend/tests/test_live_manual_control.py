"""Manual takeover composes the existing broker/command/Guardian authorities.

Temporary SQLite, inert Guardian and cancellation callbacks only. No Windows
input, capture, provider request or native transport is exercised.
"""
import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.live import http_api
from backend.live.runtime_adapter import LiveActionRuntime
from backend.permission_broker import UnifiedPermissionBroker
from backend.tests.test_freefall_live import make_service, create_attached


class FakeGuardian:
    def __init__(self):
        self.fence = 10
        self.calls = 0

    def trigger_emergency_hotkey_revocation(self):
        self.fence += 1
        self.calls += 1
        return {'status': 'revoked', 'resource_type': 'host_input',
                'resource_key': 'host-input-fixture', 'new_fencing_token': self.fence}


class ManualControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = UnifiedPermissionBroker(str(Path(self.temp.name) / 'broker.db'))
        self.addCleanup(self.broker.close)
        self.authorize()
        self.svc, _, self.events, self.actions, self.clock = make_service(self.temp.name, broker=self.broker)
        self.addCleanup(self.svc.close)
        self.sid = create_attached(self.svc, self.events)
        self.session = self.svc.session(self.sid)
        self.guardian = FakeGuardian()
        self.svc.host_input_revoker = self.guardian.trigger_emergency_hotkey_revocation
        self.commands = SimpleNamespace(cancel=Mock(return_value={'state': 'cancelled'}))
        self.svc.cancel_operation = LiveActionRuntime(self.commands).cancel

    def authorize(self, persistent=False):
        body = {'level': 'P3', 'scope': 'desktop', 'all_apps': True, 'observe': True,
                'input': True, 'computer_use': False, 'live_context': False,
                'auto_window': False, 'duration_minutes': 5}
        if persistent:
            self.broker.activate_profile('personal', owner_confirmed=True, acceptance_ref='inert-owner-fixture')
            body.update(level='P6', profile_id='personal', persistent=True)
        return self.broker.authorize('c1', body)

    def takeover(self):
        return self.svc.handle_control(self.sid, {'type': 'control.takeover'})

    def release_message(self):
        return {'type': 'control.release', 'owner_confirmed': True,
                'takeover_epoch': self.session.takeover_epoch, 'generation': self.session.generation}

    def test_takeover_pauses_real_broker_revokes_host_and_keeps_text(self):
        before = self.broker._row('c1')
        result = self.takeover()
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.guardian.calls, 1)
        self.assertTrue(self.broker.status('c1')['paused'])
        self.assertTrue(self.session.manual_mode)
        self.assertEqual(self.session.control_owner, 'user')
        self.assertFalse(self.session.audio_active)
        after = self.broker._row('c1')
        for key in ('mode', 'expires_at', 'granted_at', 'destination'):
            self.assertEqual(before[key], after[key])
        self.assertEqual(self.broker.evaluate('c1', {'effect': 'conversation'})['decision'], 'ALLOW')
        response = self.svc.handle_text(self.sid, '¿Qué hora es?')
        self.assertTrue(response['ok'])
        self.assertTrue(any(e['type'] == 'text_turn' for e in self.events))
        self.svc.handle_text(self.sid, 'Abre Chrome')
        self.assertFalse(self.actions)
        self.assertEqual(self.session.snapshot()['control']['physical_control'], 'NOT_VERIFIED')

    def test_release_preserves_delegation_ttl_and_never_restarts_commands_or_audio(self):
        before = self.broker._row('c1')
        self.assertTrue(self.takeover()['ok'])
        with patch.object(self.svc, 'start_native_session', side_effect=AssertionError('no Native restart')):
            result = self.svc.handle_control(self.sid, self.release_message())
        self.assertTrue(result['ok'], result)
        self.assertFalse(self.session.manual_mode)
        self.assertFalse(result['commands_resumed'])
        self.assertEqual(result['control_owner'], 'waiting_approval')
        self.assertFalse(self.session.audio_active)
        self.assertFalse(self.broker.status('c1')['paused'])
        after = self.broker._row('c1')
        self.assertEqual(before['expires_at'], after['expires_at'])
        self.assertEqual(before['granted_at'], after['granted_at'])
        self.assertFalse(self.actions)

    def test_manual_latch_is_durable_before_authority_callbacks(self):
        pause = self.broker.pause
        def inspect_then_pause(*args, **kwargs):
            with closing(sqlite3.connect(str(Path(self.temp.name) / 'state.db'))) as db:
                row = db.execute('SELECT snapshot_json FROM axx_live_sessions WHERE live_session_id=?',
                                 (self.sid,)).fetchone()
            snapshot = json.loads(row[0])
            self.assertTrue(snapshot['manual_mode'])
            self.assertTrue(snapshot['paused'])
            self.assertEqual(snapshot['control']['state'], 'taking_over')
            self.assertFalse(snapshot['control']['receipt']['host_input_revoked'])
            return pause(*args, **kwargs)
        with patch.object(self.broker, 'pause', side_effect=inspect_then_pause):
            self.assertTrue(self.takeover()['ok'])

    def test_storage_failure_still_revokes_but_never_claims_manual_success(self):
        persist = self.svc._persist_session
        def fail_required(session, *, required=False):
            if required:
                raise sqlite3.OperationalError('inert storage failure')
            return persist(session)
        with patch.object(self.svc, '_persist_session', side_effect=fail_required):
            result = self.takeover()
        self.assertFalse(result['ok'])
        self.assertEqual(result['state'], 'attention_required')
        self.assertIn('manual_latch_persistence_failed', result['receipt']['errors'])
        self.assertEqual(self.guardian.calls, 1)
        self.assertTrue(self.broker.status('c1')['paused'])
        self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])

    def test_recovered_hold_requires_fresh_authority_reconciliation(self):
        self.assertTrue(self.takeover()['ok'])
        recovered, _, _, _, _ = make_service(self.temp.name, broker=self.broker)
        self.addCleanup(recovered.close)
        result = recovered.create_session('c1', resume_session_id=self.sid)
        snapshot = result['session']
        self.assertTrue(snapshot['manual_mode'])
        self.assertTrue(snapshot['paused'])
        message = {'type': 'control.release', 'owner_confirmed': True,
                   'takeover_epoch': snapshot['control']['epoch'], 'generation': snapshot['generation']}
        self.assertEqual(recovered.handle_control(self.sid, message)['reason'],
                         'takeover_reconciliation_required')
        recovered.host_input_revoker = self.guardian.trigger_emergency_hotkey_revocation
        self.assertTrue(recovered.handle_control(self.sid, {'type': 'control.takeover'})['ok'])

    def test_new_takeover_invalidates_previously_confirmed_release(self):
        self.assertTrue(self.takeover()['ok'])
        stale = self.release_message()
        self.assertTrue(self.takeover()['ok'])
        with patch.object(self.broker, 'resume', wraps=self.broker.resume) as resume:
            self.assertEqual(self.svc.handle_control(self.sid, stale)['reason'], 'stale_owner_release')
            resume.assert_not_called()

    def test_persistent_profile_acceptance_and_grants_are_not_revoked(self):
        self.authorize(persistent=True)
        before = self.broker.get_profile('personal')
        row = self.broker._row('c1')
        grants = [tuple(r) for r in self.broker._db.execute('SELECT * FROM axx_authorization_grants')]
        self.assertTrue(self.takeover()['ok'])
        after = self.broker.get_profile('personal')
        for key in ('status', 'accepted_at', 'acceptance_ref', 'revision', 'limits'):
            self.assertEqual(before[key], after[key])
        self.assertEqual(grants, [tuple(r) for r in self.broker._db.execute('SELECT * FROM axx_authorization_grants')])
        self.assertIsNone(self.broker._row('c1')['expires_at'])
        self.assertEqual(row['scope']['persistent_profile_id'], self.broker._row('c1')['scope']['persistent_profile_id'])

    def test_continue_generic_resume_and_external_resume_do_not_remove_manual_hold(self):
        self.takeover()
        self.broker.resume('c1')  # Another owner route must not clear LIVE's hold.
        self.svc.handle_text(self.sid, 'Continúa')
        result = self.svc.handle_control(self.sid, {'type': 'session.resume'})
        self.assertFalse(result['ok'])
        self.svc.handle_text(self.sid, 'Abre Chrome')
        self.assertTrue(self.session.manual_mode)
        self.assertTrue(self.session.paused)
        self.assertFalse(self.actions)
        self.assertEqual(self.svc._evaluate_authorization(self.session, {'effect': 'navigate'})['reason_code'],
                         'MANUAL_CONTROL_ACTIVE')

    def test_native_tools_audio_start_and_new_native_session_are_blocked(self):
        self.takeover()
        for name in ('axx_control', 'axx_ground', 'axx_reason'):
            result = self.svc._native_tool_call(self.session, name, {'tool': 'open_app',
                'arguments': {'application': 'Chrome'}}, 'inert-' + name)
            self.assertEqual(result['error'], 'MANUAL_CONTROL_ACTIVE')
        self.assertFalse(self.svc.handle_control(self.sid, {'type': 'audio.start'})['ok'])
        with patch.object(self.svc, 'native_transport_factory', side_effect=AssertionError('no transport')):
            result = self.svc.start_native_session(self.sid)
        self.assertEqual(result['reason'], 'MANUAL_CONTROL_ACTIVE')
        self.assertFalse(self.actions)

    def test_ws_reconnect_and_guardian_quiet_time_do_not_resume(self):
        self.takeover()
        self.svc.detach_socket(self.sid)
        ticket = self.svc.issue_ticket(self.sid)
        self.assertTrue(ticket['session']['manual_mode'])
        self.assertIsNotNone(self.svc.consume_ticket(ticket['ticket']))
        self.svc.attach_socket(self.sid, self.events.append)
        self.clock.t += 60
        self.assertTrue(self.session.manual_mode)
        self.assertTrue(self.session.paused)
        self.assertFalse(self.session.audio_active)
        self.assertTrue(self.broker.status('c1')['paused'])

    def test_release_checks_owner_epoch_generation_without_bool_coercion(self):
        self.takeover()
        with patch.object(self.broker, 'resume', wraps=self.broker.resume) as resume:
            for key, value in (('owner_confirmed', False), ('owner_confirmed', 1),
                               ('generation', True), ('generation', '1'), ('takeover_epoch', True)):
                with self.subTest(key=key, value=value):
                    message = {**self.release_message(), key: value}
                    with self.assertRaises(ValueError):
                        self.svc.handle_control(self.sid, message)
            stale = self.release_message()
            stale['generation'] -= 1
            self.assertFalse(self.svc.handle_control(self.sid, stale)['ok'])
            stale = self.release_message()
            stale['takeover_epoch'] -= 1
            self.assertFalse(self.svc.handle_control(self.sid, stale)['ok'])
            resume.assert_not_called()
        self.assertTrue(self.session.manual_mode)

    def test_expired_or_edited_profile_requires_new_authorization(self):
        self.takeover()
        expires = self.broker._row('c1')['expires_at']
        with patch('backend.permission_broker.time.time', return_value=expires + 1):
            self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])
        self.assertTrue(self.session.manual_mode)
        self.authorize(persistent=True)
        self.takeover()
        self.broker.save_profile('personal', {'initiative': 'I1'})
        self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])
        self.assertTrue(self.session.manual_mode)

    def test_guardian_or_broker_failure_is_attention_not_recovered(self):
        for owner in ('guardian', 'broker'):
            with self.subTest(owner=owner):
                target = (patch.object(self.svc, 'host_input_revoker', side_effect=RuntimeError('inert failure'))
                          if owner == 'guardian' else patch.object(self.broker, 'pause', side_effect=RuntimeError('inert failure')))
                with target:
                    result = self.takeover()
                self.assertFalse(result['ok'])
                self.assertEqual(result['state'], 'attention_required')
                self.assertEqual(result['control_owner'], 'unknown')
                self.assertTrue(self.session.manual_mode)
                self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])
                self.authorize()

    def test_cancellation_request_without_receipt_is_preserved_and_release_denied(self):
        self.commands.cancel.return_value = {'state': 'cancel_requested'}
        active = {'operation_id': 'inert-live-operation', 'command_id': 'axx.desktop.input'}
        self.session.active_operation = copy.deepcopy(active)
        with patch.object(self.broker, 'resume', wraps=self.broker.resume) as resume:
            result = self.takeover()
            self.commands.cancel.assert_called_once_with(active['operation_id'])
            self.assertFalse(result['ok'])
            self.assertTrue(result['cancellation_pending'])
            self.assertEqual(self.session.active_operation, active)
            self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])
            resume.assert_not_called()
        self.commands.cancel.return_value = {'state': 'cancelled'}
        self.assertTrue(self.takeover()['ok'])
        self.assertIsNone(self.session.active_operation)

    def test_late_unknown_executor_receipt_does_not_erase_pending_cancellation(self):
        self._assert_late_receipt_stays_pending(lambda action, plan: {
            'state': 'unknown', 'operation_id': plan['operation_id'],
            'command_id': action['command_id'], 'postconditions_passed': False,
            'evidence': {'effect_uncertain': True}})

    def test_late_unidentified_cancelled_receipt_does_not_erase_pending_cancellation(self):
        self._assert_late_receipt_stays_pending(lambda action, plan: {'state': 'cancelled'})

    def _assert_late_receipt_stays_pending(self, receipt_factory):
        entered, release = threading.Event(), threading.Event()
        errors = []
        self.commands.cancel.return_value = {'state': 'cancel_requested'}
        def execute(snapshot, action, text, plan):
            entered.set()
            if not release.wait(3):
                raise AssertionError('test executor timed out')
            return receipt_factory(action, plan)
        self.svc.action_executor = execute
        def run():
            try:
                self.svc.handle_text(self.sid, 'Abre Chrome')
            except Exception as exc:
                errors.append(exc)
        thread = threading.Thread(target=run)
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            result = self.takeover()
            self.assertTrue(result['cancellation_pending'])
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(errors, errors)
        self.assertIsNotNone(self.session.active_operation)
        self.assertEqual(self.session.control_state, 'attention_required')
        self.assertFalse(self.svc.handle_control(self.sid, self.release_message())['ok'])

    def test_http_outer_ok_does_not_claim_failed_takeover_succeeded(self):
        self.svc.host_input_revoker = None
        handler = SimpleNamespace(live=self.svc, _send_json=Mock(), _simplicity_runtime=lambda: None)
        http_api.post(handler, '/axx-api/live/control', {'live_session_id': self.sid,
                                                       'message': {'type': 'control.takeover'}})
        self.assertFalse(handler._send_json.call_args.args[1]['ok'])

    def test_http_runtime_initialization_failure_still_applies_manual_hold(self):
        self.svc.host_input_revoker = None
        handler = SimpleNamespace(live=self.svc, _send_json=Mock(),
            _simplicity_runtime=Mock(side_effect=ValueError('inert runtime failure')))
        http_api.post(handler, '/axx-api/live/control', {'live_session_id': self.sid,
                                                       'message': {'type': 'control.takeover'}})
        self.assertTrue(self.session.manual_mode)
        self.assertEqual(self.session.control_state, 'attention_required')
        self.assertFalse(handler._send_json.call_args.args[1]['ok'])


class ManualControlWiringTests(unittest.TestCase):
    def test_server_callbacks_use_runtime_guardian_and_conversation_authorities(self):
        from backend.server import _live_permission_context, _live_revoke_host_input
        guardian = FakeGuardian()
        computer, sentinel, permissions = object(), object(), object()
        server = SimpleNamespace(evolution_runtime=SimpleNamespace(
            focus_guard=guardian, computer_use=computer, sentinel=sentinel, permissions=permissions))
        chats = SimpleNamespace(get=Mock(return_value={'id': 'c1', 'connect_id': 'connect-fixture'}))
        adapter = SimpleNamespace(config={'providers': []})
        options = _live_permission_context(server, chats, None, adapter, 'c1')
        self.assertIs(options['computer_use'], computer)
        self.assertIs(options['sentinel'], sentinel)
        self.assertIs(options['config'], adapter.config)
        self.assertEqual(options['connect_id'], 'connect-fixture')
        self.assertEqual(_live_revoke_host_input(server)['new_fencing_token'], 11)
        chats.get.return_value = None
        with self.assertRaises(ValueError):
            _live_permission_context(server, chats, None, adapter, 'missing')
        with self.assertRaises(ValueError):
            _live_revoke_host_input(SimpleNamespace(evolution_runtime=None))


if __name__ == '__main__':
    unittest.main()
