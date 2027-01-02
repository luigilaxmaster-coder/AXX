"""Focused tests for LIVE readiness deduplication and MobileGateway TLS handshake hygiene."""
from __future__ import annotations

import io
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.live.service import LiveService
from backend.mobile.gateway import MobileGateway


class ReadinessDeduplicationTests(unittest.TestCase):
    def test_emit_readiness_deduplicates_unchanged_snapshots_and_respects_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = LiveService(Path(tmp), start_background=False)
            try:
                created = runtime.create_session('conv-readiness')
                sid = created.get('live_session_id') or created['session']['live_session_id']
                session = runtime._sessions[sid]
                received: list[dict] = []
                runtime.attach_socket(sid, received.append)

                initial_events = [e for e in received if e.get('type') == 'readiness.updated']
                self.assertEqual(len(initial_events), 1)
                self.assertEqual(initial_events[0].get('reason'), 'socket_attached')

                # Repeating the same readiness snapshot must NOT flood events.
                runtime._emit_readiness(session, 'tts_warmed')
                runtime._emit_readiness(session, 'tts_warmed')
                after_dup = [e for e in received if e.get('type') == 'readiness.updated']
                self.assertEqual(len(after_dup), 1)

                # Changing a readiness component MUST emit immediately.
                session.audio_active = True
                session.audio_capture_frames = 1
                runtime._emit_readiness(session, 'mic_first_frame')
                after_change = [e for e in received if e.get('type') == 'readiness.updated']
                self.assertEqual(len(after_change), 2)
                self.assertTrue(after_change[-1]['readiness_states']['MIC_READY'])

                # Explicit force=True (e.g. socket re-attach) emits even if unchanged.
                runtime._emit_readiness(session, 'socket_attached', force=True)
                after_force = [e for e in received if e.get('type') == 'readiness.updated']
                self.assertEqual(len(after_force), 3)
            finally:
                runtime.close()


class MobileGatewayTlsHygieneTests(unittest.TestCase):
    def test_plain_http_probe_against_tls_gateway_produces_no_stderr_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gateway = MobileGateway(root / 'state.db', root, MagicMock())
            gateway.network = MagicMock()
            gateway.network.resolve.return_value = '127.0.0.1'
            gateway.network.validate_mode.return_value = 'local_wifi'
            buf = io.StringIO()
            try:
                gateway.start(create_pairing=False)
                host, port = gateway.httpd.server_address
                with patch('sys.stderr', buf):
                    with socket.create_connection((host, port), timeout=3) as sock:
                        sock.sendall(b'GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
                        try:
                            sock.recv(128)
                        except OSError:
                            pass
                    # Also test immediate client disconnect before ClientHello
                    with socket.create_connection((host, port), timeout=3):
                        pass
                # Give server worker thread a moment to finish closing
                import time
                time.sleep(0.15)
                stderr_text = buf.getvalue()
                self.assertNotIn('Traceback', stderr_text)
                self.assertNotIn('SSLError', stderr_text)
            finally:
                gateway.stop()


if __name__ == '__main__':
    unittest.main()
