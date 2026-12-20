"""Capture admission/fencing using temporary SQLite and inert capture/transports."""
import asyncio
import base64
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.live import http_api, native_live
from backend.permission_broker import UnifiedPermissionBroker
from backend.tests.test_freefall_live import make_service, create_attached


WINDOW = {'window_id': 10, 'pid': 20, 'process_started': 'fixture-birth',
          'process_name': 'notepad.exe', 'app_key': 'notepad', 'blocked': False}


class CaptureAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.broker = UnifiedPermissionBroker(str(Path(self.temp.name) / 'broker.db'))
        self.addCleanup(self.broker.close)
        self.identity = patch('backend.workspaces.auto_window.current_identity', return_value=copy.deepcopy(WINDOW))
        self.identity.start()
        self.addCleanup(self.identity.stop)
        self.resolve = patch('backend.workspaces.auto_window.resolve_window',
                             return_value={'status': 'FOUND', 'window': copy.deepcopy(WINDOW)})
        self.resolve.start()
        self.addCleanup(self.resolve.stop)
        self.no_capture = patch('backend.actions.native_capture.capture_window_fast',
                                side_effect=AssertionError('Real capture forbidden in this test'))
        self.native_capture = self.no_capture.start()
        self.addCleanup(self.no_capture.stop)
        self.authorize()
        self.svc, _, self.events, _, _ = make_service(self.temp.name, broker=self.broker)
        self.addCleanup(self.svc.close)
        self.sid = create_attached(self.svc, self.events)
        self.session = self.svc.session(self.sid)
        self.session.context['current_window'] = copy.deepcopy(WINDOW)
        self.session.profile['native_live']['privacy'].update(consent_confirmed=True, send_screen=True)
        self.svc.set_screen_share(self.sid, True)

    def authorize(self, **overrides):
        body = {'level': 'P3', 'scope': 'desktop', 'all_apps': True, 'observe': True,
                'input': False, 'computer_use': False, 'live_context': False,
                'auto_window': False, 'duration_minutes': 5}
        body.update(overrides)
        return self.broker.authorize('c1', body)

    def sample(self, **kwargs):
        return {'identity': copy.deepcopy(WINDOW), 'frame_sha256': 'synthetic-frame',
                'native_jpeg_base64': base64.b64encode(b'\xff\xd8' + b'x' * 80).decode(),
                'source': 'inert-test'}

    def test_capture_bool_is_strict_at_service_and_http(self):
        handler = SimpleNamespace(live=self.svc, _send_json=Mock())
        for value in (1, 0, 'true', 'false', [], {}):
            with self.subTest(value=value):
                sampler = Mock()
                with self.assertRaises(ValueError):
                    self.svc.perceive(self.sid, capture=value, sampler=sampler)
                with self.assertRaises(ValueError):
                    http_api.post(handler, '/axx-api/live/perceive', {'live_session_id': self.sid, 'capture': value})
                sampler.assert_not_called()

    def test_action_capture_none_obeys_consent_and_share(self):
        self.svc.set_screen_share(self.sid, False)
        sampler = Mock()
        result = self.svc.perceive(self.sid, mode='action', capture=None, sampler=sampler)
        self.assertFalse(result['sampled'])
        sampler.assert_not_called()
        self.session.profile['native_live']['privacy']['consent_confirmed'] = False
        result = self.svc.perceive(self.sid, capture=None, sampler=sampler)
        self.assertEqual(result['reason'], 'screen_consent_required')
        sampler.assert_not_called()

    def test_authorized_hybrid_capture_does_not_need_native_budget(self):
        self.assertIsNone(self.session.native_bridge)
        self.session.profile['native_live']['budget']['billing_plan'] = 'unverified'
        sampler = Mock(side_effect=self.sample)
        result = self.svc.perceive(self.sid, capture=True, sampler=sampler)
        self.assertTrue(result['sampled'], result)
        sampler.assert_called_once()
        self.native_capture.assert_not_called()

    def test_exclusion_scope_and_broker_denial_prevent_sampler(self):
        for overrides in ({'excluded_apps': ['notepad']},
                          {'all_apps': False, 'applications': ['calculator']},
                          {'observe': False}, {'level': 'P0', 'scope': 'conversation'}):
            with self.subTest(overrides=overrides):
                self.authorize(**overrides)
                sampler = Mock()
                self.assertFalse(self.svc.perceive(self.sid, capture=True, sampler=sampler)['sampled'])
                sampler.assert_not_called()

    def test_server_identity_and_protected_window_are_required(self):
        for window in (None, {**WINDOW, 'blocked': True}, {**WINDOW, 'is_self': True},
                       {**WINDOW, 'process_started': 'replaced-process'}):
            with self.subTest(window=window), patch('backend.workspaces.auto_window.current_identity', return_value=window):
                sampler = Mock()
                self.assertFalse(self.svc.perceive(self.sid, capture=True, sampler=sampler)['sampled'])
                sampler.assert_not_called()

    def run_inflight(self, revoke):
        entered, release = threading.Event(), threading.Event()
        result = []
        def sample(**kwargs):
            entered.set()
            if not release.wait(3):
                raise AssertionError('test sampler release timed out')
            return self.sample(**kwargs)
        thread = threading.Thread(target=lambda: result.append(self.svc.perceive(
            self.sid, capture=True, sampler=sample)))
        thread.start()
        try:
            self.assertTrue(entered.wait(3))
            revoke()
        finally:
            release.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(result[0]['sampled'], result)
        self.assertFalse(any(e['type'] == 'perception.changed' for e in self.events))

    def test_share_off_on_revokes_inflight_capture(self):
        self.run_inflight(lambda: (self.svc.set_screen_share(self.sid, False), self.svc.set_screen_share(self.sid, True)))

    def test_pause_revokes_inflight_capture(self):
        self.run_inflight(lambda: self.svc.handle_control(self.sid, {'type': 'session.pause'}))

    def test_stop_revokes_inflight_capture(self):
        self.run_inflight(lambda: self.svc.stop_session(self.sid))

    def test_generation_change_revokes_inflight_capture(self):
        def bump():
            with self.svc._lock:
                self.session.generation += 1
        self.run_inflight(bump)

    def test_presence_fence_change_revokes_inflight_capture(self):
        old = self.svc._presence_fence(self.session)
        with patch.object(self.svc, '_presence_fence', side_effect=lambda session: self.session.presence_fence):
            self.session.presence_fence = old
            self.run_inflight(lambda: setattr(self.session, 'presence_fence', old + 1))

    def test_broker_revoke_regrant_fences_old_capture(self):
        self.run_inflight(lambda: (self.broker.revoke('c1'), self.authorize()))

    def test_privacy_revoke_restore_fences_old_capture(self):
        def revoke():
            self.svc.update_profile({'native_live': {'privacy': {'send_screen': False}}}, live_session_id=self.sid)
            self.svc.update_profile({'native_live': {'privacy': {'send_screen': True}}}, live_session_id=self.sid)
            self.svc.set_screen_share(self.sid, True)
        self.run_inflight(revoke)

    def test_client_frame_never_forwards_untrusted_pixels(self):
        bridge = SimpleNamespace(state='connected', send_video=Mock(), model='gemini-live-1')
        self.session.native_bridge = bridge
        self.addCleanup(setattr, self.session, 'native_bridge', None)
        self.session.profile['native_live']['vision']['enabled'] = True
        self.svc.handle_control(self.sid, {'type': 'perception.frame', 'frame': self.sample()})
        bridge.send_video.assert_not_called()

    def test_model_destination_requires_existing_broker_authority(self):
        token = self.svc._capture_authority(self.session, context=self.session.context)
        self.assertFalse(self.svc._capture_dispatch_allowed(self.session, token))

    def test_window_bound_authority_cannot_capture_other_window(self):
        row = self.broker._row('c1')
        scope = {**row['scope'], 'scope': 'window', 'target': {**WINDOW, 'window_id': 99}}
        self.broker._store('c1', mode=row['mode'], scope=scope, destination=row['destination'],
                           pending_intent=None, granted_at=row['granted_at'], expires_at=row['expires_at'])
        sampler = Mock()
        self.assertFalse(self.svc.perceive(self.sid, capture=True, sampler=sampler)['sampled'])
        sampler.assert_not_called()

    def test_reconnect_ticket_is_same_session_and_never_reopens_audio_or_native(self):
        self.svc.detach_socket(self.sid)
        self.session.paused = True
        generation = self.session.generation
        handler = SimpleNamespace(live=self.svc, _send_json=Mock())
        with patch.object(self.svc, 'create_session', side_effect=AssertionError('no new session')), \
             patch.object(self.svc, 'start_native_session', side_effect=AssertionError('no Native start')):
            self.assertTrue(http_api.post(handler, '/axx-api/live/ticket', {'live_session_id': self.sid}))
        code, result = handler._send_json.call_args.args
        self.assertEqual(code, 200)
        snapshot = result['session']
        self.assertEqual(snapshot['live_session_id'], self.sid)
        self.assertEqual(snapshot['generation'], generation)
        self.assertTrue(snapshot['paused'])
        self.assertFalse(snapshot['screen_shared'])
        self.assertEqual(snapshot['screen_share_epoch'], self.session.screen_share_epoch)
        self.assertFalse(self.session.audio_active)
        self.assertIsNone(self.session.native_bridge)
        self.assertEqual(len(self.svc._sessions), 1)
        self.assertIsNotNone(self.svc.consume_ticket(result['ticket']))
        self.assertIsNone(self.svc.consume_ticket(result['ticket']))

    def test_ticket_generation_and_share_epoch_are_fenced(self):
        ticket = self.svc.issue_ticket(self.sid)['ticket']
        self.svc.set_screen_share(self.sid, False)
        self.assertIsNone(self.svc.consume_ticket(ticket))
        ticket = self.svc.issue_ticket(self.sid)['ticket']
        self.session.generation += 1
        self.assertIsNone(self.svc.consume_ticket(ticket))
        self.svc.stop_session(self.sid)
        with self.assertRaises(ValueError):
            self.svc.issue_ticket(self.sid)


class VideoQueueFenceTests(unittest.TestCase):
    def setUp(self):
        self.transport = native_live.GeminiLiveWebSocketTransport(
            api_key='synthetic-inert-test-key', on_event=lambda event: None, auto_start=False)
        self.addCleanup(self.transport.close)
        self.loop = self.transport._loop
        self.payload = {'event_type': 'input.video.append', 'data': 'synthetic'}

    def flush_callbacks(self):
        self.loop.run_until_complete(asyncio.sleep(0))

    def test_revoke_fences_callbacks_not_yet_enqueued(self):
        self.transport.send_guarded_json(self.payload, authorize=lambda: True)
        self.transport.revoke_video()
        self.flush_callbacks()
        self.assertFalse(self.transport._realtime)

    def test_revoke_purges_video_keeps_audio(self):
        self.transport.send_json({'event_type': 'input.audio.append', 'data': 'audio'})
        self.transport.send_guarded_json(self.payload, authorize=lambda: True)
        self.flush_callbacks()
        self.assertEqual(len(self.transport._realtime), 2)
        self.transport.revoke_video()
        self.flush_callbacks()
        self.assertEqual(len(self.transport._realtime), 1)
        self.assertEqual(json.loads(self.transport._realtime[0])['event_type'], 'input.audio.append')

    def test_dispatch_rechecks_generation_callback(self):
        allowed = threading.Event()
        allowed.set()
        self.transport.send_guarded_json(self.payload, authorize=allowed.is_set)
        self.flush_callbacks()
        allowed.clear()
        sent = []
        async def run():
            self.transport._connected = asyncio.Event()
            self.transport._connected.set()
            self.transport._wake = asyncio.Event()
            async def send(encoded):
                sent.append(encoded)
            task = asyncio.create_task(self.transport._send_loop(SimpleNamespace(send=send)))
            await asyncio.sleep(0)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.loop.run_until_complete(run())
        self.assertFalse(sent)
        self.assertFalse(self.transport._realtime)

    def test_video_cannot_enter_unguarded_transport(self):
        with self.assertRaises(native_live.NativeLiveError):
            self.transport.send_json(self.payload)


if __name__ == '__main__':
    unittest.main()
