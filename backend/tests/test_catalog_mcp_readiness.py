"""Grouped catalog readiness reads existing MCP state without probing or secrets."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from backend.agents.http_api import _catalog_mcp_readiness


class CatalogMcpReadinessTests(unittest.TestCase):
    def snapshot(self, data):
        host = Mock()
        host.list.return_value = data
        result = _catalog_mcp_readiness(SimpleNamespace(mcp_host=host))
        host.list.assert_called_once_with()
        host.probe.assert_not_called()
        host.execute.assert_not_called()
        host.add.assert_not_called()
        self.assertEqual(set(result), {'state'})
        return result['state']

    def test_missing_host_or_broken_snapshot_is_unavailable(self):
        self.assertEqual(_catalog_mcp_readiness(SimpleNamespace()), {'state': 'temporarily_unavailable'})
        for data in ({'connections': {}, 'storage_error': None}, {'connections': [], 'storage_error': 'fixture failure'}):
            with self.subTest(data=data):
                self.assertEqual(self.snapshot(data), 'temporarily_unavailable')

    def test_empty_host_requires_configuration(self):
        self.assertEqual(self.snapshot({'connections': []}), 'configuration_required')

    def test_disconnected_or_unverified_host_requires_connection(self):
        for row in ({'status': 'disconnected'}, {'status': 'connected', 'protocol': None}):
            with self.subTest(row=row):
                self.assertEqual(self.snapshot({'connections': [row]}), 'connection_required')

    def test_connected_without_enabled_tool_requires_configuration(self):
        row = {'status': 'connected', 'protocol': '2025-11-25', 'tools': [{'enabled': False}]}
        self.assertEqual(self.snapshot({'connections': [row]}), 'configuration_required')

    def test_connected_enabled_tool_is_available_without_exposing_metadata(self):
        row = {'status': 'connected', 'protocol': '2025-11-25', 'tools': [{'enabled': True}],
               'endpoint': 'private endpoint metadata', 'diagnostic': 'private runtime information'}
        self.assertEqual(self.snapshot({'connections': [row]}), 'available')


if __name__ == '__main__':
    unittest.main()
