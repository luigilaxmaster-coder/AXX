"""Cold gateway readiness without admitting desktop input or weakening transport."""
import threading
import unittest
from unittest.mock import patch

from backend.mcp_host.native_bridge import NativeMcpBridge
from backend.mcp_host.native_gateway import GatewayUnavailable


class NativeGatewayWarmupTests(unittest.TestCase):
    def bridge(self, gateway=None, invalid=False):
        with patch('backend.mcp_host.native_bridge.load_gateway_config',
                   side_effect=ValueError('invalid') if invalid else None, return_value=gateway):
            result = NativeMcpBridge(None)
        self.addCleanup(result.close)
        return result

    def test_no_gateway_or_invalid_configuration_never_starts_any_service(self):
        with patch('backend.mcp_host.native_bridge.ensure_gateway') as ensure:
            self.assertFalse(self.bridge().warmup())
            self.assertFalse(self.bridge(invalid=True).warmup())
            ensure.assert_not_called()

    def test_warmup_prepares_only_existing_gateway_and_is_single_flight(self):
        bridge = self.bridge({'gateway_url': 'http://127.0.0.1:4000/mcp/test', 'native_token': 'owned-fixture'})
        entered, release = threading.Event(), threading.Event()
        def prepare(*_args):
            entered.set()
            self.assertTrue(release.wait(2))
        with patch('backend.mcp_host.native_bridge.ensure_gateway', side_effect=prepare) as ensure:
            self.assertTrue(bridge.warmup())
            self.assertTrue(entered.wait(2))
            self.assertFalse(bridge.warmup())
            self.assertTrue(bridge.status()['startup_pending'])
            self.assertIsNone(bridge.active)
            self.assertIsNone(bridge.transport)
            self.assertIsNone(bridge.server)
            release.set()
            self.assertTrue(bridge.warmup_done.wait(2))
            self.assertEqual(bridge.status()['state'], 'configured')
            ensure.assert_called_once()

    def test_cancel_during_warmup_admits_no_primitive_or_ticket(self):
        bridge = self.bridge({'gateway_url': 'http://127.0.0.1:4000/mcp/test', 'native_token': 'owned-fixture'})
        def prepare(_config, _state_dir, cancelled):
            cancelled.wait(3)
        with patch('backend.mcp_host.native_bridge.ensure_gateway', side_effect=prepare):
            bridge.warmup()
            cancelled = threading.Event()
            cancelled.set()
            calls = []
            result = bridge.execute('desktop_list_windows', lambda: calls.append(True), cancelled, 'owned-operation')
            self.assertFalse(result.success)
            self.assertFalse(result.evidence['effect_uncertain'])
            self.assertEqual(calls, [])
            self.assertIsNone(bridge.active)
            bridge.close()
            self.assertTrue(bridge.warmup_done.is_set())

    def test_startup_failure_stays_visible_and_never_selects_direct_transport(self):
        bridge = self.bridge({'gateway_url': 'http://127.0.0.1:4000/mcp/test', 'native_token': 'owned-fixture'})
        with patch('backend.mcp_host.native_bridge.ensure_gateway', side_effect=GatewayUnavailable('Owned gateway unavailable')):
            bridge.warmup()
            self.assertTrue(bridge.warmup_done.wait(2))
            self.assertEqual(bridge.status()['mode'], 'gateway')
            self.assertEqual(bridge.status()['state'], 'error')
            self.assertEqual(bridge.status()['startup_error'], 'Owned gateway unavailable')
            self.assertIsNone(bridge.transport)
