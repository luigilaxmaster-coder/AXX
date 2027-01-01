"""Connection limits use monotonic time, independently of provider billing events."""
import tempfile
import unittest

from backend.tests.test_freefall_live import create_attached, wait_for
from backend.tests.test_native_live_integration import make_native_service, native_profile_patch


class NativeConnectionLimitTests(unittest.TestCase):
    def test_terminal_fallback_closes_detached_socket_without_stopping_hybrid(self):
        for event in ('interaction.completed', 'interaction.cancelled'):
            with self.subTest(event=event), tempfile.TemporaryDirectory() as tmp:
                svc, _, events, _, transports, _ = make_native_service(tmp)
                try:
                    svc.save_profile(native_profile_patch())
                    sid = create_attached(svc, events)
                    wait_for(lambda: bool(transports))
                    bridge = svc.session(sid).native_bridge
                    wait_for(lambda: bridge.started_at is not None)
                    transports[0].emit({'event_type': 'interaction.created', 'interaction': {'id': 'terminal-test'}})
                    transports[0].emit({'event_type': event})
                    self.assertIsNone(svc.session(sid).native_bridge)
                    self.assertTrue(transports[0].closed)
                    self.assertFalse(svc.session(sid).closed)
                finally:
                    svc.close()

    def test_silent_connection_expires_without_usage_even_during_output(self):
        for plan in ('paid_credits', 'free_tier'):
            with self.subTest(plan=plan), tempfile.TemporaryDirectory() as tmp:
                svc, _, events, _, transports, clock = make_native_service(tmp)
                try:
                    svc.save_profile(native_profile_patch(budget={
                        'billing_plan': plan, 'free_tier_verified': True,
                        'max_session_minutes': 1, 'idle_timeout_seconds': 600}))
                    sid = create_attached(svc, events)
                    wait_for(lambda: bool(transports))
                    bridge = svc.session(sid).native_bridge
                    wait_for(lambda: bridge.started_at is not None)
                    transports[0].emit({'event_type': 'interaction.created', 'interaction': {'id': 'limit-test'}})
                    bridge.output_active = True
                    clock.advance(60)
                    result = svc.sweep_native_live()
                    self.assertEqual(result, [{'live_session_id': sid, 'closed': 'SESSION_DURATION_EXCEEDED'}])
                    self.assertTrue(transports[0].closed)
                    self.assertIsNone(svc.session(sid).native_bridge)
                    self.assertFalse(svc.session(sid).closed)  # Hybrid session survives.
                    self.assertTrue(any(e['type'] == 'native.fallback' and
                                        e['reason'] == 'SESSION_DURATION_EXCEEDED' for e in events))
                finally:
                    svc.close()

    def test_duplex_keepalive_does_not_extend_user_idle_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _, events, _, transports, clock = make_native_service(tmp)
            try:
                svc.save_profile(native_profile_patch('gemini-live-duplex-1', 'duplex_experimental',
                                                     budget={'idle_timeout_seconds': 10}))
                sid = create_attached(svc, events)
                wait_for(lambda: bool(transports))
                bridge = svc.session(sid).native_bridge
                wait_for(lambda: bridge.started_at is not None)
                transports[0].emit({'event_type': 'interaction.created', 'interaction': {'id': 'idle-test'}})
                clock.advance(9)
                self.assertTrue(svc.sweep_native_live()[0]['keepalive'])
                self.assertIsNone(bridge.last_user_audio_at)
                before = bridge.keepalive_chunks
                clock.advance(1)
                self.assertEqual(svc.sweep_native_live(), [{'live_session_id': sid, 'closed': 'idle_timeout'}])
                self.assertEqual(bridge.keepalive_chunks, before)  # Close before another chargeable keepalive.
                self.assertTrue(transports[0].closed)
            finally:
                svc.close()
