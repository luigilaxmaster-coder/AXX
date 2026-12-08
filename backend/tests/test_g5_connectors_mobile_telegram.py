"""G5 integration tests: MobileGateway /v1/media/control + EventHub correlation (Mobile/Telegram) + MCP contracts."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import ssl
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request
import uuid

from backend.agents.events import EventHub
from backend.chat_store import ChatStore
from backend.mcp_host.client_manager import checked_config
from backend.mobile.gateway import MobileGateway
from backend.mobile.tests.test_control import Native
from backend.telegram.service import TelegramService


class G5ConnectorsMobileTelegramTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.state_db = self.root / 'state.db'

    @staticmethod
    def _tls_request(url: str, *, method: str = 'GET', token: str = '', body: dict | None = None) -> tuple[int, dict]:
        ctx = ssl._create_unverified_context()
        data = json.dumps(body).encode('utf-8') if body is not None else None
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode('utf-8'))

    def test_mobile_media_control_scope_capabilities_and_event_hub_bridge(self) -> None:
        hub = EventHub(self.state_db)
        self.addCleanup(hub.close)
        gw = MobileGateway(self.state_db, self.root, lambda *args: {'ok': True}, host_resolver=lambda: '127.0.0.1')
        gw.event_hub = hub
        native = Native()
        gw.control.native = native
        self.addCleanup(gw.close)

        status = gw.start(create_pairing=False)
        endpoint = status['endpoint']
        code = gw.store.create_pairing()
        paired = gw.store.consume_pairing(code, 'G5 Pixel')
        device_id = paired['device_id']
        token = paired['credential']

        # 1. /v1/snapshot retains backward compatibility and exposes additive media_control capability.
        sc, snap = self._tls_request(f'{endpoint}/v1/snapshot', token=token)
        self.assertEqual(sc, 200, snap)
        self.assertTrue(snap['data']['capabilities']['media_control'])
        self.assertTrue(snap['data']['capabilities']['events_stream'])

        # 2. Without input.control scope, /v1/media/control is denied cleanly.
        denied_code, denied_body = self._tls_request(
            f'{endpoint}/v1/media/control', method='POST', token=token, body={'action': 'play_pause'},
        )
        self.assertEqual(denied_code, 403, denied_body)
        self.assertEqual(native.sent, [])

        # 3. Grant input.control: reject unknown actions, execute valid media taps with short ephemeral lease.
        gw.store.set_input_permission(device_id, True)
        bad_code, _ = self._tls_request(
            f'{endpoint}/v1/media/control', method='POST', token=token, body={'action': 'stop'},
        )
        self.assertEqual(bad_code, 400)

        for action, expected_key in (
            ('play_pause', 'MediaPlayPause'),
            ('next', 'MediaNext'),
            ('previous', 'MediaPrevious'),
            ('volume_up', 'VolumeUp'),
            ('volume_down', 'VolumeDown'),
            ('mute', 'VolumeMute'),
        ):
            ok_code, ok_body = self._tls_request(
                f'{endpoint}/v1/media/control', method='POST', token=token, body={'action': action},
            )
            self.assertEqual(ok_code, 200, ok_body)
            self.assertEqual(ok_body['data']['key'], expected_key)
        self.assertEqual(len(native.sent), 12)
        self.assertFalse(native.active)

        # 4. EventHub records correlated channel='mobile' events without leaking device_id.
        gw.emit_event('operation.changed', {
            '_device_id': device_id,
            'conversation_id': 'conv-g5-mobile',
            'operation_id': 'op-g5-mob-1',
            'correlation_id': 'corr-g5-mob-1',
            'state': 'succeeded',
            'phase': 'succeeded',
        })
        mob_trace = hub.export_flight_recorder('conv-g5-mobile')
        self.assertEqual(mob_trace['event_count'], 1)
        evt = mob_trace['events'][0]
        self.assertEqual(evt['channel'], 'mobile')
        self.assertEqual(evt['correlation_id'], 'corr-g5-mob-1')
        self.assertNotIn(device_id, json.dumps(evt))

    def test_telegram_decision_bridges_correlated_event_to_event_hub(self) -> None:
        hub = EventHub(self.state_db)
        self.addCleanup(hub.close)
        chats = ChatStore(self.state_db)
        self.addCleanup(chats.close)
        conv_id = chats.mutate('create', {'title': 'G5 Telegram'})['id']
        connect_id = chats.get(conv_id)['connect_id']

        account = {
            'account_id': 10, 'owner_id': 20, 'session': 'sess-g5', 'enabled': True,
            'grants': {'conversation': True, 'pc_commands': True},
        }
        for name, fn in (
            ('load_account', lambda _: copy.deepcopy(account)),
            ('confirmation_policy', lambda _: {'enabled': True}),
            ('confirmation_fingerprint', lambda _: 'fp-g5'),
        ):
            p = patch(f'backend.telegram.service.{name}', side_effect=fn, create=True)
            p.start()
            self.addCleanup(p.stop)

        commands = Mock()
        adapter = Mock()
        op_id = str(uuid.uuid4())
        preview = {
            'operation_id': op_id, 'title': 'G5 Cmd', 'description': 'Verify G5 Telegram event',
            'risk': 'low', 'inputs': {'x': 1}, 'plan_hash': 'c' * 64,
            'expires_at': time.time() + 120, 'state': 'awaiting_approval', 'eligible': True, 'reason': None,
        }
        commands.remote_review.side_effect = lambda _id: copy.deepcopy(preview)
        commands.confirm_remote.side_effect = lambda _id, _ph, authorization_check: (
            authorization_check() or {'state': 'succeeded', 'operation_id': op_id, 'output': 'ok', 'postconditions_passed': True}
        )

        svc = TelegramService(self.root, chats, commands, adapter, lambda: {}, event_hub=hub)
        with svc._db() as db:
            db.execute(
                'INSERT INTO inbox(id,state,response,operation_id,created,account,peer,memory_context_id) VALUES(?,?,?,?,?,?,?,?)',
                (op_id, 'awaiting_approval', None, op_id, time.time(), 10, 20, connect_id),
            )
        review = svc.review_operation(20, op_id)
        self.assertTrue(review['can_confirm'])
        decision = svc.decide_operation(20, review['token'], 'confirm')
        self.assertEqual(decision['state'], 'succeeded')

        trace = hub.export_flight_recorder(connect_id)
        self.assertEqual(trace['event_count'], 1)
        ev = trace['events'][0]
        self.assertEqual(ev['type'], 'approval.resolved')
        self.assertEqual(ev['channel'], 'telegram')
        self.assertEqual(ev['correlation_id'], op_id)
        self.assertEqual(ev['operation_id'], op_id)

    def test_mcp_connector_admission_boundaries(self) -> None:
        with self.assertRaises(ValueError):
            checked_config({'name': 'Bad HTTP', 'context': 'ops', 'transport': 'streamable_http', 'url': 'http://example.com/mcp'})
        with self.assertRaises(ValueError):
            checked_config({'name': 'Shell', 'context': 'ops', 'transport': 'stdio', 'command': 'C:\\Windows\\System32\\cmd.exe'})
        cfg = checked_config({'name': 'Local Loopback', 'context': 'ops', 'transport': 'streamable_http', 'url': 'http://127.0.0.1:9000/mcp'})
        self.assertEqual(cfg['transport'], 'streamable_http')


if __name__ == '__main__':
    unittest.main()
