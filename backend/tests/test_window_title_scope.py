"""Targeted window metadata uses fake Win32 functions, never the real desktop."""
import copy
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

from backend import computer_vision as vision
from backend.actions import windows_automation as uia


class WindowTitleScopeTests(unittest.TestCase):
    def setUp(self):
        self.user = Mock()
        self.user.IsWindow.return_value = True
        def identity(hwnd, pointer):
            pointer._obj.value = 20
            return 30
        self.user.GetWindowThreadProcessId.side_effect = identity
        self.user.GetWindowTextLengthW.return_value = len('Selected title')
        def title(hwnd, buffer, maximum):
            buffer.value = 'Selected title'
            return len(buffer.value)
        self.user.GetWindowTextW.side_effect = title
        self.api = patch.object(uia, '_windows_api', return_value=(self.user, Mock()))
        self.birth = patch.object(uia, 'process_started', return_value='birth')
        self.api.start(); self.birth.start()
        self.addCleanup(self.api.stop); self.addCleanup(self.birth.stop)

    def test_title_reads_only_the_selected_hwnd_after_identity_checks(self):
        self.assertEqual(uia.read_window_title(10, 20, 'birth'), 'Selected title')
        self.assertEqual(self.user.GetWindowTextW.call_args.args[0], 10)
        self.assertTrue(all(call.args[0] == 10 for call in self.user.GetWindowTextLengthW.call_args_list))
        self.assertEqual(self.user.GetWindowThreadProcessId.call_count, 2)
        self.user.EnumWindows.assert_not_called()
        self.user.SetForegroundWindow.assert_not_called()

    def test_foreign_pid_or_process_birth_never_reads_title(self):
        def foreign(hwnd, pointer):
            pointer._obj.value = 99
            return 30
        self.user.GetWindowThreadProcessId.side_effect = foreign
        with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth')
        self.user.GetWindowTextW.assert_not_called()
        self.user.GetWindowTextLengthW.assert_not_called()
        self.user.GetWindowThreadProcessId.side_effect = lambda hwnd, pointer: setattr(pointer._obj, 'value', 20) or 30
        with patch.object(uia, 'process_started', return_value='replacement'):
            with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth')
        self.user.GetWindowTextW.assert_not_called()

    def test_cancelled_or_changed_window_cannot_publish_title(self):
        event = threading.Event(); event.set()
        with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth', event)
        self.user.GetWindowTextW.assert_not_called()
        event.clear()
        read = self.user.GetWindowTextW.side_effect
        def cancel(*args):
            value = read(*args); event.set()
            return value
        self.user.GetWindowTextW.side_effect = cancel
        with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth', event)
        self.user.GetWindowTextW.side_effect = read
        with patch.object(uia, 'process_started', side_effect=['birth', 'replacement']):
            with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth')

    def test_title_bounds_and_change_are_rejected(self):
        self.user.GetWindowTextLengthW.return_value = 2049
        with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth')
        self.user.GetWindowTextW.assert_not_called()
        self.user.GetWindowTextLengthW.side_effect = [len('Selected title'), len('Selected title') + 1]
        with self.assertRaises(ValueError): uia.read_window_title(10, 20, 'birth')

    def test_close_rechecks_title_before_posting_close(self):
        def changed_title(hwnd, buffer, maximum):
            buffer.value = 'Different title'
            return len(buffer.value)
        self.user.GetWindowTextW.side_effect = changed_title
        with patch.object(uia, 'list_windows', return_value=[{'window_id': 10, 'pid': 20, 'title': 'Selected title'}]), \
             patch.object(uia, 'process_name', return_value='fixture.exe'):
            with self.assertRaises(ValueError):
                uia.close_window(10, 20, expected_title='Selected title', expected_process_started='birth')
        self.user.PostMessageW.assert_not_called()

    def test_close_rejects_oversized_title_even_when_prefix_matches(self):
        prefix = 'A' * 2048
        self.user.GetWindowTextLengthW.return_value = 2049
        def truncated_title(hwnd, buffer, maximum):
            buffer.value = prefix[:maximum - 1]
            return len(buffer.value)
        self.user.GetWindowTextW.side_effect = truncated_title
        with patch.object(uia, 'list_windows', return_value=[{'window_id': 10, 'pid': 20, 'title': prefix}]), \
             patch.object(uia, 'process_name', return_value='fixture.exe'):
            with self.assertRaises(ValueError):
                uia.close_window(10, 20, expected_title=prefix, expected_process_started='birth')
        self.user.PostMessageW.assert_not_called()

    def test_close_rejects_pid_replacement_during_title_read(self):
        changed = {'value': False}
        def identity(hwnd, pointer):
            pointer._obj.value = 99 if changed['value'] else 20
            return 30
        def title(hwnd, buffer, maximum):
            buffer.value = 'Selected title'
            changed['value'] = True
            return len(buffer.value)
        self.user.GetWindowThreadProcessId.side_effect = identity
        self.user.GetWindowTextW.side_effect = title
        self.user.PostMessageW.return_value = True
        with patch.object(uia, 'list_windows', side_effect=[[{'window_id': 10, 'pid': 20, 'title': 'Selected title'}], []]), \
             patch.object(uia, 'process_name', return_value='fixture.exe'):
            with self.assertRaises(ValueError):
                uia.close_window(10, 20, expected_title='Selected title', expected_process_started='birth')
        self.user.PostMessageW.assert_not_called()

    def test_close_rejects_reused_pid_and_hwnd_with_different_birth(self):
        self.user.PostMessageW.return_value = True
        with patch.object(uia, 'list_windows', side_effect=[[{'window_id': 10, 'pid': 20, 'title': 'Selected title'}], []]), \
             patch.object(uia, 'process_name', return_value='fixture.exe'), \
             patch.object(uia, 'process_started', return_value='new-birth'):
            with self.assertRaises(ValueError):
                uia.close_window(10, 20, expected_title='Selected title', expected_process_started='birth')
        self.user.PostMessageW.assert_not_called()

    def test_close_rejects_title_changed_during_process_name_check(self):
        current_title = {'value': 'Selected title'}
        self.user.GetWindowTextLengthW.side_effect = lambda _hwnd: len(current_title['value'])
        def title(_hwnd, buffer, _maximum):
            buffer.value = current_title['value']
            return len(buffer.value)
        self.user.GetWindowTextW.side_effect = title
        def process_name(_pid):
            current_title['value'] = 'Different title'
            return 'fixture.exe'
        self.user.PostMessageW.return_value = True
        with patch.object(uia, 'list_windows', side_effect=[[{'window_id': 10, 'pid': 20, 'title': 'Selected title'}], []]), \
             patch.object(uia, 'process_name', side_effect=process_name):
            with self.assertRaises(ValueError):
                uia.close_window(10, 20, expected_title='Selected title', expected_process_started='birth')
        self.user.PostMessageW.assert_not_called()

    def test_close_rejects_missing_or_malformed_process_identity_without_sampling(self):
        with patch.object(uia, 'process_started') as sample_birth:
            with self.assertRaisesRegex(ValueError, 'requiere la instancia observada'):
                uia.close_window(10, 20, expected_title='Selected title')
            sample_birth.assert_not_called()
        for token in ('', ' ', 'x' * 81, 123, 'bad\x00token'):
            with self.subTest(token=repr(token)):
                with self.assertRaises(ValueError):
                    uia.close_window(10, 20, expected_title='Selected title', expected_process_started=token)
        self.user.PostMessageW.assert_not_called()

    def test_close_allows_missing_title_with_a_valid_process_identity(self):
        self.user.PostMessageW.return_value = True
        with patch.object(uia, 'list_windows', side_effect=[
                [{'window_id': 10, 'pid': 20, 'title': ''}], []]), \
             patch.object(uia, 'process_name', return_value='fixture.exe'), \
             patch.object(uia, 'process_started', return_value='birth'):
            result = uia.close_window(10, 20, expected_process_started='birth')
        self.assertTrue(result['closed'])
        self.user.PostMessageW.assert_called_once()


class TargetedVisionTests(unittest.TestCase):
    def test_combined_capture_is_not_repeated_and_raw_frame_is_not_returned_as_evidence(self):
        geometry, observed, shot = self.frame()
        bundled = {'window_id': 10, 'pid': 20, 'process_started': 'birth',
            'window_bounds': geometry['window_bounds'], 'jpeg': 'ephemeral'}
        observed['native_capture'] = bundled
        with patch.object(uia, 'list_windows', return_value=[{'window_id': 10, 'pid': 20}]), \
                patch.object(uia, 'observe_geometry', return_value=geometry), \
                patch.object(uia, 'process_started', return_value='birth'), \
                patch.object(uia, 'read_window_title', return_value='Selected title'), \
                patch.object(uia, 'read_window_content', return_value=observed) as read, \
                patch.object(vision, 'capture', return_value=shot) as capture:
            _, output = vision.observe({'window_id': 10, 'pid': 20, 'birth': 'birth'}, threading.Event())
        self.assertTrue(read.call_args.kwargs['include_capture'])
        self.assertEqual(read.call_args.kwargs['expected_process_started'], 'birth')
        self.assertIs(capture.call_args.kwargs['captured'], bundled)
        self.assertNotIn('native_capture', observed); self.assertNotIn('jpeg', json.dumps(output))

    def test_combined_capture_rejects_foreign_birth_geometry_black_frame_and_late_change(self):
        import base64, io
        from PIL import Image
        geometry, observed, _ = self.frame(); event = threading.Event()
        grant = {'window_id': 10, 'pid': 20, 'birth': 'birth'}
        def frame(color):
            stream = io.BytesIO(); Image.new('RGB', (30, 20), color).save(stream, format='JPEG')
            return {'window_id': 10, 'pid': 20, 'process_started': 'birth', 'window_bounds': geometry['window_bounds'],
                'jpeg': base64.b64encode(stream.getvalue()).decode()}
        valid = frame('white')
        changed = copy.deepcopy(geometry); changed['window_bounds']['width'] += 1
        with patch.object(uia, '_windows_api', return_value=(None, None)), \
                patch.object(vision, '_interactive_session'), \
                patch.object(uia, 'observe_geometry', return_value=geometry) as after, \
                patch.object(uia, 'process_started', return_value='birth'), patch.object(uia, 'capture_window') as legacy:
            for invalid in (dict(valid, window_id=11), dict(valid, pid=21), dict(valid, process_started='other'),
                    dict(valid, window_bounds=changed['window_bounds']), frame('black')):
                with self.assertRaises(ValueError): vision.capture(grant, observed['observation'], event, captured=invalid)
            after.return_value = changed
            with self.assertRaises(ValueError): vision.capture(grant, observed['observation'], event, captured=valid)
            legacy.assert_not_called()

    def test_wpf_accessibility_name_does_not_replace_verified_native_window_title(self):
        geometry, observed, shot = self.frame()
        observed['window_title'] = 'Pendiente: lote 17'
        with patch.object(uia, 'list_windows', return_value=[{'window_id': 10, 'pid': 20}]), \
                patch.object(uia, 'observe_geometry', return_value=geometry), \
                patch.object(uia, 'process_started', return_value='birth'), \
                patch.object(uia, 'read_window_title', return_value='Selected title'), \
                patch.object(uia, 'read_window_content', return_value=observed), patch.object(vision, 'capture', return_value=shot):
            _, output = vision.observe({'window_id': 10, 'pid': 20, 'birth': 'birth'}, threading.Event())
        self.assertEqual(output['title'], 'Selected title')
        self.assertEqual(output['accessible_window_name'], 'Pendiente: lote 17')

    def frame(self):
        geometry = {'window_bounds': {'x': 0, 'y': 0, 'width': 300, 'height': 200}, 'monitors': []}
        observed = {'window_title': 'Selected title', 'controls': [], 'observation': geometry | {
            'observation_id': 'selected-snapshot', 'window_id': 10, 'pid': 20, 'process_started': 'birth'}}
        shot = {'jpeg': b'synthetic-frame', 'width': 300, 'height': 200, 'image_bounds': geometry['window_bounds'],
                'hash': 'synthetic-hash', 'at': time.monotonic()}
        return geometry, observed, shot

    def test_vision_inventory_never_requests_foreign_window_titles(self):
        geometry, observed, shot = self.frame()
        grant = {'window_id': 10, 'pid': 20, 'birth': 'birth'}
        rows = [{'window_id': 11, 'pid': 21, 'title': 'FOREIGN_PRIVATE_TITLE'},
                {'window_id': 10, 'pid': 20, 'title': 'IGNORED_INVENTORY_TITLE'}]
        emitted = []
        with patch.object(uia, 'list_windows', return_value=rows) as inventory, \
                patch.object(uia, 'observe_geometry', return_value=geometry), \
                patch.object(uia, 'process_started', return_value='birth'), \
                patch.object(uia, 'read_window_title', return_value='Selected title') as title, \
                patch.object(uia, 'read_window_content', return_value=observed) as content, \
                patch.object(vision, 'capture', return_value=shot), patch.object(uia, 'focus_window') as focus:
            _, output = vision.observe(grant, threading.Event(), on_observation=lambda value: emitted.append(value['observation']['observation_id']))
        inventory.assert_called_once_with(include_untitled=True, include_titles=False)
        self.assertEqual(title.call_args.args, (10, 20, 'birth'))
        self.assertEqual(content.call_args.args, (10, 20, 'Selected title'))
        self.assertIs(content.call_args.kwargs['native_title'], True)
        self.assertEqual(emitted, ['selected-snapshot'])
        self.assertNotIn('FOREIGN_PRIVATE_TITLE', json.dumps(output))
        self.assertNotIn('IGNORED_INVENTORY_TITLE', json.dumps(output))
        focus.assert_not_called()

    def test_hook_identifies_owned_uia_snapshot_before_geometry_failure(self):
        geometry, observed, _ = self.frame()
        observed = copy.deepcopy(observed)
        observed['observation']['window_bounds']['width'] += 1
        owned = []
        with patch.object(uia, 'list_windows', return_value=[{'window_id': 10, 'pid': 20}]), \
                patch.object(uia, 'observe_geometry', return_value=geometry), \
                patch.object(uia, 'process_started', return_value='birth'), \
                patch.object(uia, 'read_window_title', return_value='Selected title'), \
                patch.object(uia, 'read_window_content', return_value=observed), patch.object(vision, 'capture') as capture:
            with self.assertRaisesRegex(ValueError, 'geometría'):
                vision.observe({'window_id': 10, 'pid': 20, 'birth': 'birth'}, threading.Event(),
                    on_observation=lambda value: owned.append(value['observation']['observation_id']))
        self.assertEqual(owned, ['selected-snapshot'])
        capture.assert_not_called()


if __name__ == '__main__': unittest.main()
