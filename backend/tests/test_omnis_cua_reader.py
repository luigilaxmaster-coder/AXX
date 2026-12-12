"""Pinning/policy negatives; real Driver receipts are collected separately."""
from pathlib import Path
import tempfile
import threading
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

    def test_observation_binds_semantics_and_capture_to_authorized_window_identity(self):
        from backend import computer_vision
        from backend.actions import windows_automation as uia
        grant={'window_id':123,'pid':456,'birth':'987654321','cancel':threading.Event()}
        bounds={'x':10,'y':20,'width':300,'height':200}
        data={'window_id':123,'pid':456,'window_bounds':bounds,'window_title':'Authorized app',
              'app_name':'app.exe','elements':[],'observations':[],'elements_complete':True}
        geometry={'window_bounds':bounds,'foreground_window_id':123}
        image={'hash':'bound-image-hash'}
        reader=CuaReader(None,tempfile.gettempdir())
        with patch.object(reader,'verify'), patch.object(reader,'read',return_value=data), \
             patch.object(uia,'process_started',return_value='987654321'), \
             patch.object(uia,'observe_geometry',return_value=geometry), \
             patch.object(reader,'visible_bounds',return_value=bounds), \
             patch.object(computer_vision,'capture',return_value=image) as capture:
            result=reader.observe(grant)
        self.assertEqual(capture.call_args.args[0]['window_id'],123)
        self.assertEqual(result['window_id'],123)
        self.assertEqual(result['pid'],456)
        self.assertEqual(result['process_started'],'987654321')
        self.assertEqual(result['image_sha256'],'bound-image-hash')


if __name__ == '__main__': unittest.main()
