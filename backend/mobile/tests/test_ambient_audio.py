import unittest
import base64
import json
import ssl
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from backend.mobile.ambient_audio import AmbientAudioRelay
from backend.mobile.gateway import MobileGateway
from backend.mobile.http_api import MobileHTTP


class Store:
    def __init__(self):
        self.scopes = ['voice']
        self.revoked = False

    def devices(self):
        return [{'device_id': 'phone', 'revoked': self.revoked, 'scopes': self.scopes}]


class AmbientAudioTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.store = Store()
        self.relay = AmbientAudioRelay(self.store, clock=lambda: self.now)

    def start(self, direction):
        session = self.relay.request('phone', direction)['session_id']
        self.relay.approve_on_pc(session)
        self.relay.activate_from_phone(session, 'phone')
        return session

    def test_both_sides_must_explicitly_activate_and_direction_is_enforced(self):
        session = self.relay.request('phone', 'pc_to_phone')['session_id']
        with self.assertRaises(ValueError):
            self.relay.activate_from_phone(session, 'phone')
        self.relay.approve_on_pc(session)
        with self.assertRaises(ValueError):
            self.relay.write(session, 'pc', 0, b'\0\0')
        self.relay.activate_from_phone(session, 'phone')
        with self.assertRaises(ValueError):
            self.relay.read(session, 'phone', 'other')
        with self.assertRaises(ValueError):
            self.relay.write(session, 'phone', 0, b'\0\0', 'phone')
        self.relay.write(session, 'pc', 0, b'\x01\x00')
        self.assertEqual(self.relay.read(session, 'phone', 'phone'), (0, b'\x01\x00'))
        self.assertIsNone(self.relay.read(session, 'phone', 'phone'))

    def test_revocation_expiry_and_stop_erase_buffer_and_reject_new_data(self):
        session = self.start('phone_to_pc')
        self.relay.write(session, 'phone', 0, b'\x01\x00', 'phone')
        self.store.scopes = []
        with self.assertRaises(ValueError):
            self.relay.read(session, 'pc')
        self.assertEqual(self.relay.status()['reason'], 'permission_revoked')
        self.assertEqual(self.relay.session['bytes'], 0)
        self.store.scopes = ['voice']
        session = self.start('phone_to_pc')
        self.now += 16
        with self.assertRaises(ValueError):
            self.relay.write(session, 'phone', 0, b'\0\0', 'phone')
        self.assertEqual(self.relay.status()['reason'], 'expired')
        session = self.start('phone_to_pc')
        self.relay.stop(session, 'phone')
        self.assertEqual(self.relay.stop(session)['reason'], 'user_stopped')
        self.assertEqual(self.relay.session['bytes'], 0)

    def test_queue_is_bounded_and_never_reorders_or_replays_chunks(self):
        session = self.start('phone_to_pc')
        chunk = b'\0\0' * (self.relay.MAX_CHUNK // 2)
        for sequence in range(8):
            self.relay.write(session, 'phone', sequence, chunk, 'phone')
        self.assertEqual(self.relay.status()['dropped_chunks'], 3)
        self.assertEqual(self.relay.read(session, 'pc')[0], 3)
        with self.assertRaises(ValueError):
            self.relay.write(session, 'phone', 7, chunk, 'phone')

    def test_phone_heartbeat_alone_cannot_keep_an_unattended_pc_session_alive(self):
        session = self.start('pc_to_phone')
        self.now += 10
        self.relay.heartbeat(session, 'phone', 'phone')
        self.now += 6
        with self.assertRaises(ValueError):
            self.relay.heartbeat(session, 'phone', 'phone')
        self.assertEqual(self.relay.status()['reason'], 'expired')

    def test_transcripts_are_bound_to_phone_short_lived_and_erased_on_stop(self):
        session = self.start('pc_to_phone')
        self.relay.publish_transcript(session, 'Hola')
        self.assertEqual(self.relay.transcript(session, 'phone'), [{'sequence': 0, 'text': 'Hola'}])
        with self.assertRaises(ValueError):
            self.relay.transcript(session, 'other')
        self.assertEqual(self.relay.transcript(session, 'phone', 0), [])
        self.relay.stop(session, 'phone')
        self.assertEqual(len(self.relay.session['lines']), 0)

    def test_delayed_audio_is_discarded_instead_of_played_as_live(self):
        session = self.start('phone_to_pc')
        self.relay.write(session, 'phone', 0, b'\x01\0', 'phone')
        self.now += 6
        self.assertIsNone(self.relay.read(session, 'pc'))
        self.assertEqual(self.relay.status()['dropped_chunks'], 1)

    def test_tls_route_needs_bound_device_and_separate_desktop_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = MobileGateway(Path(tmp) / 'state.db', tmp, lambda *args: {}, host_resolver=lambda: '127.0.0.1')
            try:
                info = gateway.start()
                device = gateway.store.consume_pairing(info['pairing_code'], 'Phone')
                context = ssl.create_default_context(cafile=str(gateway._identity[0]))
                def post(path, body, credential=None):
                    headers = {'Content-Type': 'application/json'}
                    if credential: headers['Authorization'] = 'Bearer ' + credential
                    request = urllib.request.Request(info['endpoint'] + path, data=json.dumps(body).encode(), headers=headers)
                    with urllib.request.urlopen(request, context=context, timeout=3) as response:
                        return json.load(response)['data']
                with self.assertRaises(urllib.error.HTTPError) as denied:
                    post('/v1/ambient/request', {'direction': 'phone_to_pc'})
                self.assertEqual(denied.exception.code, 403); denied.exception.close()
                session = post('/v1/ambient/request', {'direction': 'phone_to_pc'}, device['credential'])['session_id']
                with self.assertRaises(urllib.error.HTTPError) as pending:
                    post('/v1/ambient/activate', {'session_id': session}, device['credential'])
                self.assertEqual(pending.exception.code, 400); pending.exception.close()
                sent = []
                desktop = MobileHTTP(SimpleNamespace(server=SimpleNamespace(mobile=gateway, host_owned=True),
                    _send_json=lambda status, body: sent.append((status, body))))
                desktop.post('/axx-api/mobile/ambient/approve', {'session_id': session})
                post('/v1/ambient/activate', {'session_id': session}, device['credential'])
                post('/v1/ambient/audio', {'session_id': session, 'sequence': 0, 'pcm': base64.b64encode(b'\x01\0').decode()}, device['credential'])
                desktop.post('/axx-api/mobile/ambient/read', {'session_id': session})
                self.assertEqual(base64.b64decode(sent[-1][1]['pcm']), b'\x01\0')
                gateway.revoke(device['device_id'])
                self.assertEqual(gateway.ambient_audio.status()['reason'], 'disconnected')
            finally:
                gateway.close()


if __name__ == '__main__':
    unittest.main()
