"""Native-shaped snapshots use owned byte buffers, never the user's clipboard.

Barriers exercise revocation at persistence admission and purge/re-enable races.
"""
from __future__ import annotations

import ctypes
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from backend.actions.clipboard_listener import MAX_CLIPBOARD_CHARS, Win32ClipboardListener
from backend.agents.maturity_engines import FunctionalMaturityManager


class ClipboardFixture:
    def __init__(self, listener, text='Owned note fixture'):
        self.sequence = 2
        self.owner = self.foreground = 100
        self.identity = {'hwnd': 100, 'pid': 19, 'app': 'notepad.exe',
                         'title': 'Notes fixture', 'class': 'Notepad'}
        self.buffer = ctypes.create_string_buffer(text.encode('utf-16-le') + b'\x00\x00')
        self.size = len(self.buffer.raw) - 1
        self.data_hook = lambda: None
        self.opened = self.closed = self.locked = self.unlocked = self.reads = 0
        self.open_success = True
        self.lock_success = True
        self.api = SimpleNamespace(
            user32=SimpleNamespace(
                GetClipboardSequenceNumber=lambda: self.sequence,
                GetClipboardOwner=lambda: self.owner,
                GetForegroundWindow=lambda: self.foreground,
                GetAncestor=lambda h, _: h,
                OpenClipboard=self.open,
                CloseClipboard=self.close,
                GetClipboardData=self.data,
            ),
            kernel32=SimpleNamespace(
                GlobalSize=lambda _: self.size, GlobalLock=self.lock, GlobalUnlock=self.unlock,
            ),
        )
        listener._api = self.api
        listener._window_identity = lambda hwnd: {**self.identity, 'hwnd': hwnd}
        listener._last_sequence = 1

    def open(self, _):
        self.opened += 1
        return self.open_success

    def close(self):
        self.closed += 1
        return True

    def data(self, _):
        self.reads += 1
        self.data_hook()
        return 9

    def lock(self, _):
        self.locked += 1
        return ctypes.addressof(self.buffer) if self.lock_success else 0

    def unlock(self, _):
        self.unlocked += 1
        return True


class ClipboardOriginTests(unittest.TestCase):
    def listener(self, **kwargs):
        listener = Win32ClipboardListener(opt_in=True, **kwargs)
        return listener, ClipboardFixture(listener)

    def test_owned_snapshot_filters_deduplicates_and_purges_real_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = FunctionalMaturityManager(Path(tmp) / 'state.db')
            try:
                listener, fixture = self.listener(manager=manager)
                self.assertTrue(listener.poll_once()['captured'])
                entry = listener.list_entries()[0]
                self.assertEqual(entry['source_verification'], 'win32_owner_snapshot')
                self.assertEqual(entry['source_app'], 'notepad.exe')
                fixture.sequence += 1
                self.assertTrue(listener.poll_once()['deduplicated'])
                self.assertEqual(manager.clipboard_search('Owned note')['count'], 1)
                listener.disable_and_purge()
                self.assertEqual(manager.clipboard_search('')['count'], 0)
                self.assertEqual(listener.list_entries(), [])
                self.assertEqual(fixture.closed, fixture.opened)
                self.assertEqual(fixture.unlocked, fixture.locked)
            finally:
                manager.close()

    def test_unrelated_unknown_sensitive_and_browser_producers_abstain_before_read(self):
        for mode in ('other_owner', 'no_owner', 'no_foreground', 'no_title', 'no_pid',
                     'no_class', 'secret', 'browser', 'electron_class'):
            with self.subTest(mode=mode):
                listener, f = self.listener()
                if mode == 'other_owner': f.owner = 200
                if mode == 'no_owner': f.owner = 0
                if mode == 'no_foreground': f.foreground = 0
                if mode == 'no_title': f.identity['title'] = ''
                if mode == 'no_pid': f.identity['pid'] = 0
                if mode == 'no_class': f.identity['class'] = ''
                if mode == 'secret': f.identity['app'] = 'KeePassXC.exe'
                if mode == 'browser': f.identity['app'] = 'msedge.exe'
                if mode == 'electron_class': f.identity['class'] = 'Chrome_WidgetWin_1'
                self.assertIsNone(listener.poll_once())
                self.assertEqual(f.reads, 0)
                self.assertEqual(f.closed, 1)
                self.assertEqual(listener.list_entries(), [])

    def test_sequence_focus_owner_and_identity_change_during_read_reject(self):
        for field, value in [('sequence', 3), ('foreground', 101), ('owner', 101),
                             ('title', 'Different document'), ('pid', 20)]:
            with self.subTest(field=field):
                listener, f = self.listener()
                def change():
                    if field in f.identity: f.identity[field] = value
                    else: setattr(f, field, value)
                f.data_hook = change
                self.assertIsNone(listener.poll_once())
                self.assertEqual(listener.list_entries(), [])
                self.assertEqual(f.closed, 1)
                self.assertEqual(f.unlocked, 1)

    def test_memory_is_bounded_before_read_and_utf16_requires_termination(self):
        for size in (0, 1, 3, (MAX_CLIPBOARD_CHARS + 2) * 2):
            listener, f = self.listener()
            f.size = size
            with patch('backend.actions.clipboard_listener.ctypes.string_at') as read:
                self.assertIsNone(listener.poll_once())
                read.assert_not_called()
            self.assertEqual(f.locked, 0)
            self.assertEqual(f.closed, 1)
        for raw in (b'a\x00b\x00', b'\x00\xd8\x00\x00'):
            listener, f = self.listener()
            f.buffer = ctypes.create_string_buffer(raw)
            f.size = len(raw)
            self.assertIsNone(listener.poll_once())
            self.assertEqual(f.unlocked, 1)
            self.assertEqual(f.closed, 1)

    def test_transient_busy_recovers_same_sequence_and_exception_closes_handles(self):
        listener, f = self.listener()
        f.open_success = False
        self.assertIsNone(listener.poll_once())
        self.assertEqual(f.closed, 0)
        f.open_success = True
        self.assertTrue(listener.poll_once()['captured'])
        f.sequence += 1
        with patch('backend.actions.clipboard_listener.ctypes.string_at', side_effect=OSError('fixture read')):
            with self.assertRaises(OSError): listener.poll_once()
        self.assertEqual(f.closed, 2)
        self.assertEqual(f.unlocked, 2)

    def test_revoke_and_reenable_cannot_admit_old_observation(self):
        listener, f = self.listener()
        entered, release = threading.Event(), threading.Event()
        results = []
        original = listener._read_verified_snapshot
        def blocked(seq):
            sample = original(seq)
            entered.set()
            self.assertTrue(release.wait(3))
            return sample
        with patch.object(listener, '_read_verified_snapshot', side_effect=blocked):
            thread = threading.Thread(target=lambda: results.append(listener.poll_once()))
            thread.start()
            self.assertTrue(entered.wait(3))
            listener.disable_and_purge()
            # Exercise the public start transition without adding a poller to this barrier.
            with patch('backend.actions.clipboard_listener.threading.Thread') as ctor:
                ctor.return_value.is_alive.return_value = False
                listener.start(opt_in=True)
            release.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())
        self.assertEqual(results[0]['reason'], 'consent_generation_changed')
        self.assertEqual(listener.list_entries(), [])
        listener.stop()

    def test_stop_fences_read_before_commit_and_pending_worker_cannot_restart(self):
        listener, f = self.listener()
        entered, release = threading.Event(), threading.Event()
        result = []
        def block():
            entered.set()
            release.wait(3)
        f.data_hook = block
        listener._thread = threading.Thread(target=lambda: result.append(listener.poll_once()))
        listener._thread.start()
        self.assertTrue(entered.wait(3))
        listener.stop(timeout=0.1)
        self.assertTrue(listener.is_running)
        with self.assertRaisesRegex(RuntimeError, 'stopping'): listener.start(opt_in=True)
        worker = listener._thread
        release.set()
        worker.join(3)
        self.assertEqual(result[0]['reason'], 'consent_generation_changed')
        self.assertEqual(listener.list_entries(), [])
        listener.stop()
        self.assertFalse(listener.is_running)

    def test_purge_blocks_reenable_and_failure_requires_successful_retry(self):
        listener, _ = self.listener()
        entered, release = threading.Event(), threading.Event()
        def purge():
            entered.set()
            release.wait(3)
        listener._manager = Mock(clipboard_purge=Mock(side_effect=purge))
        thread = threading.Thread(target=listener.disable_and_purge)
        thread.start()
        self.assertTrue(entered.wait(3))
        with self.assertRaisesRegex(RuntimeError, 'purge'): listener.start(opt_in=True)
        self.assertFalse(listener.opt_in)
        release.set()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        listener._manager.clipboard_purge.side_effect = OSError('fixture purge failure')
        with self.assertRaises(OSError): listener.disable_and_purge()
        with self.assertRaisesRegex(RuntimeError, 'purge'): listener.start(opt_in=True)
        listener._manager.clipboard_purge.side_effect = None
        listener.disable_and_purge()
        self.assertFalse(listener._purge_failed)

    def test_callback_can_stop_own_thread_and_consent_types_are_strict(self):
        for value in ('true', 1, [], None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError): Win32ClipboardListener(opt_in=value)
        listener, _ = self.listener()
        with self.assertRaises(ValueError): listener.start(opt_in='true')
        listener._on_capture = lambda _: listener.stop()
        thread = threading.Thread(target=listener.poll_once)
        listener._thread = thread
        thread.start()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(listener.list_entries()), 1)  # admitted before callback's stop
        listener.disable_and_purge()
        self.assertEqual(listener.list_entries(), [])


class ClipboardHttpWorkflowTests(unittest.TestCase):
    # Existing authenticated runtime and existing persistence; no alternate executor.
    from backend.tests.test_local_reminder_workflow import LocalReminderWorkflowTests as _fixture
    setUp = _fixture.setUp
    tearDown = _fixture.tearDown
    _req = _fixture._req

    def test_normal_http_enable_observe_search_revoke_and_purge(self):
        listener = self.rt.clipboard_listener
        fixture = ClipboardFixture(listener)
        prefix = '/axx-api/agents/v1/nexus/maturity/clipboard'
        self.assertEqual(self._req('POST', prefix + '/listener/start', {'opt_in': 'true'})[0], 400)
        self.assertFalse(listener.opt_in)
        fixture.sequence = 1
        self.assertEqual(self._req('POST', prefix + '/listener/start', {'opt_in': True})[0], 200)
        fixture.sequence = 2
        # Force this cycle deterministically; the listener thread uses the same method.
        listener.poll_once()
        code, search = self._req('GET', prefix + '?q=Owned')
        self.assertEqual(code, 200)
        self.assertEqual(search['count'], 1, search)
        entered, release = threading.Event(), threading.Event()
        def purge():
            entered.set()
            release.wait(3)
        with patch.object(listener, '_on_purge', side_effect=purge):
            thread = threading.Thread(target=lambda: listener.disable_and_purge())
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self._req('POST', prefix + '/listener/start', {'opt_in': True})[0], 409)
                self.assertFalse(listener.opt_in)
            finally:
                release.set()
                thread.join(3)
        code, revoked = self._req('POST', prefix + '/listener/purge', {})
        self.assertEqual(code, 200, revoked)
        self.assertFalse(revoked['running'])
        self.assertFalse(revoked['opt_in'])
        self.assertEqual(self._req('GET', prefix)[1]['count'], 0)
        self.assertEqual(listener.list_entries(), [])
        self.assertIsNone(listener.poll_once())

    def test_prior_native_retention_regression_without_reading_user_clipboard(self):
        from backend.tests.test_browser_ext_and_clipboard import BrowserExtensionAndClipboardTests
        case = BrowserExtensionAndClipboardTests('test_win32_clipboard_listener_opt_in_exclusions_dedup_and_clean_teardown')
        # Real Win32 metadata/handles/thread lifecycle, but native clipboard contents abstain.
        with patch.object(Win32ClipboardListener, '_read_verified_snapshot', return_value=None):
            result = unittest.TestResult()
            case.run(result)
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
        self.assertEqual(result.testsRun, 1)


if __name__ == '__main__':
    unittest.main()
