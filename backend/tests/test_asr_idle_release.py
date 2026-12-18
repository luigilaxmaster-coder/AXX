"""Idle worker release and status for local ASR without loading a real model."""
from __future__ import annotations
import io
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.speech.offline_asr import OfflineTranscriptionService


class AsrIdleReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = OfflineTranscriptionService(Path(self.temp.name))
        self.addCleanup(self.service.close)
        self.service._idle_timeout = 0

    @staticmethod
    def fake_worker():
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), poll=lambda: None, pid=4321)
        job = SimpleNamespace(close=Mock())
        reader = Mock()
        reader.join = Mock(return_value=None)
        return (process, job, None, reader)

    def test_status_reports_lazy_worker_fields(self):
        status = self.service.status()
        self.assertFalse(status['worker_active'])
        self.assertIsNone(status['worker_pid'])
        self.assertEqual(status['idle_release_seconds'], 0)

    def test_idle_worker_released_and_recent_worker_kept(self):
        worker = self.fake_worker()
        self.service._worker = worker
        self.service._last_activity = time.monotonic() - 100
        with patch.object(self.service, '_idle_timeout', 60), \
                patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            self.assertTrue(self.service.release_idle())
            terminate.assert_called_once_with(worker[0], worker[1])
        self.assertIsNone(self.service._worker)
        self.assertTrue(worker[0].stdin.closed)

        recent = self.fake_worker()
        self.service._worker = recent
        self.service._last_activity = time.monotonic()
        with patch.object(self.service, '_idle_timeout', 60), \
                patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            self.assertFalse(self.service.release_idle())
            terminate.assert_not_called()
        self.assertIs(self.service._worker, recent)

    def test_active_request_prevents_idle_release(self):
        worker = self.fake_worker()
        self.service._worker = worker
        self.service._last_activity = time.monotonic() - 999
        self.service._io_lock.acquire()
        try:
            self.service._idle_timeout = 1
            self.assertFalse(self.service.release_idle())
            self.assertIs(self.service._worker, worker)
        finally:
            self.service._io_lock.release()

    def test_idle_timer_releases_worker(self):
        worker = self.fake_worker()
        self.service._worker = worker
        self.service._idle_timeout = 0.05
        self.service._last_activity = time.monotonic() - 1
        with patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            self.service._arm_idle_timer()
            deadline = time.monotonic() + 2
            while self.service._worker is not None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertIsNone(self.service._worker)
            terminate.assert_called_once()


if __name__ == '__main__':
    unittest.main()
