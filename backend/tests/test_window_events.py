"""Hook callback contract without injecting input or accessing other windows."""
import ctypes
from ctypes import wintypes
from unittest.mock import Mock
import threading
import unittest
from backend.actions.window_events import ScopedWindowEvents


class WindowEventTests(unittest.TestCase):
    def source(self):
        watcher = ScopedWindowEvents.__new__(ScopedWindowEvents)
        watcher.window_id, watcher.pid = 123, 456
        watcher.wakeup, watcher.stopping = threading.Event(), threading.Event()
        watcher.lock = threading.Lock(); watcher.state, watcher.revision, watcher.at = 'active', 0, None
        user = Mock(); user.GetAncestor.return_value = 123
        user.GetWindowThreadProcessId.side_effect = lambda w, p: setattr(p._obj, 'value', 456) or 1
        return watcher, user

    def test_only_exact_root_and_process_changes_are_collected_without_content(self):
        watcher, user = self.source()
        watcher._notify(0x800C, 123, user)
        watcher._notify(0x800E, 124, user)
        self.assertEqual(watcher.snapshot()['revision'], 2)
        self.assertTrue(watcher.wakeup.is_set())
        user.GetWindowTextW.assert_not_called(); user.SetForegroundWindow.assert_not_called()
        user.GetAncestor.return_value = 999
        watcher._notify(0x800C, 999, user)
        watcher._notify(0x9999, 123, user)
        user.GetWindowThreadProcessId.side_effect = lambda w, p: setattr(p._obj, 'value', 999) or 1
        watcher._notify(0x800C, 123, user)
        self.assertEqual(watcher.snapshot()['revision'], 2)
        watcher.stopping.set(); watcher._notify(0x800E, 124, user)
        self.assertEqual(watcher.snapshot()['revision'], 2)

    def test_event_storm_keeps_one_metadata_slot(self):
        watcher, user = self.source()
        for _ in range(5000): watcher._notify(0x800B, 123, user)
        snapshot = watcher.snapshot()
        self.assertEqual(snapshot['revision'], 5000)
        self.assertEqual(set(snapshot), {'state', 'revision', 'last_event_monotonic', 'content_collected', 'scope'})
        self.assertFalse(snapshot['content_collected'])
