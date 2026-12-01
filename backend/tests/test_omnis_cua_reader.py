"""Pinning/policy negatives; real Driver receipts are collected separately."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from backend.agents.cua_reader import CuaReader, BINARIES, VERSION


class CuaReaderTests(unittest.TestCase):
    def test_absent_driver_is_reported_without_transport_or_implicit_install(self):
        with tempfile.TemporaryDirectory() as temporary, patch('backend.agents.cua_reader.Transport') as transport:
            reader = CuaReader(None, temporary)
            self.assertFalse(reader.status()['available'])
            self.assertEqual(reader.status()['version'], VERSION)
            self.assertFalse(reader.status()['input_allowed'])
            transport.assert_not_called()

    def test_changed_executable_cannot_start_mcp(self):
        with tempfile.TemporaryDirectory() as temporary, patch('backend.agents.cua_reader.Transport') as transport:
            binary = Path(temporary) / 'cua-driver.exe'; binary.write_bytes(b'not the pinned artifact')
            reader = CuaReader(binary, temporary)
            with self.assertRaises(ValueError): reader.read({'window_id': 1, 'pid': 2})
            transport.assert_not_called()

    def test_scope_policy_advertises_only_bounded_window_read(self):
        policy = CuaReader.policy(123, 456)
        self.assertIn('tool: get_window_state', policy)
        self.assertIn('pid: { allowed: [456] }', policy)
        self.assertIn('window_id: { allowed: [123] }', policy)
        self.assertIn('include_screenshot: { allowed: [false] }', policy)
        self.assertNotIn('tool: click', policy)
        self.assertIn('max_elements: { min: 1, max: 128 }', policy)
        for hwnd, pid in ((True, 1), (1, 0), ('123', 1)):
            with self.assertRaises(ValueError): CuaReader.policy(hwnd, pid)


if __name__ == '__main__': unittest.main()
