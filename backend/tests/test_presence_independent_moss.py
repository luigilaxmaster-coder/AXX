"""Independent cancellation and idle-admission races with inert process fixtures."""
from pathlib import Path
from types import SimpleNamespace
import io
import tempfile
import unittest
from unittest.mock import Mock, patch

from backend.speech.moss_tts import MossSpeechService
from backend.speech.windows_tts import SpeechError


class IndependentMossRaces(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.service = MossSpeechService(Path(temporary.name))
        self.service._idle_timeout = 0
        self.addCleanup(self.service.close)

    def test_prepare_cannot_erase_cancellation_of_active_synthesis(self):
        service = self.service
        service._busy.acquire()
        service._cancelled.set()
        try:
            with patch.object(service, '_voice_paths', return_value={'moss:axx-alba': (Path('voice.wav'), 'Alba')}), \
                    patch('backend.speech.moss_tts.threading.Thread') as thread:
                service.prepare({'voice': 'moss:axx-alba'})
                self.assertTrue(service._cancelled.is_set())
                thread.assert_not_called()
        finally:
            service._busy.release()

    def test_idle_release_keeps_synthesis_and_startup_admission_until_detached(self):
        service = self.service
        worker = (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None), None, None)
        service._worker, service._ready = worker, True
        service._last_activity = 0
        admission = []
        stop = service._stop_worker

        def inspect_admission():
            acquired = service._busy.acquire(blocking=False)
            admission.append((acquired, service._start_lock.locked()))
            if acquired:
                service._busy.release()
            stop()

        with patch.object(service, '_stop_worker', side_effect=inspect_admission), \
                patch('backend.speech.moss_tts.terminate_process_tree'):
            self.assertTrue(service.release_idle())
        self.assertEqual(admission, [(False, True)])
        self.assertIsNone(service._worker)

    def test_cancel_during_spawn_never_publishes_or_reads_the_late_worker(self):
        service = self.service
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), poll=lambda: None)
        responses = Mock()
        responses.get.return_value = {'ready': True}

        def spawn(*args, **kwargs):
            self.assertTrue(service._starting)
            self.assertIsNone(service._worker)
            self.assertEqual(service.cancel_active(), 1)
            return process, None

        with patch('backend.speech.moss_tts.spawn_managed_process', side_effect=spawn), \
                patch('backend.speech.moss_tts.terminate_process_tree') as terminate, \
                patch('backend.speech.moss_tts.threading.Thread'), \
                patch('backend.speech.moss_tts.queue.Queue', return_value=responses):
            with self.assertRaises(SpeechError) as caught:
                service._ensure_worker()
            self.assertEqual(caught.exception.code, 'CANCELLED')
            responses.get.assert_not_called()
            terminate.assert_called_once_with(process, None)
        self.assertIsNone(service._worker)
        self.assertFalse(service._starting)

    def test_keep_warm_defers_idle_release_without_touching_a_busy_service(self):
        service = self.service
        worker = (SimpleNamespace(stdin=io.BytesIO(), poll=lambda: None), None, None)
        service._worker, service._ready, service._idle_timeout = worker, True, 60
        service._last_activity = 0
        with patch('backend.speech.moss_tts.terminate_process_tree') as terminate:
            self.assertTrue(service.keep_warm())
            self.assertFalse(service.release_idle())
            self.assertTrue(service.release_idle(force=True))
            terminate.assert_called_once()
        self.assertFalse(service.keep_warm())

    def test_cancel_before_the_prepare_thread_runs_prevents_spawn(self):
        service = self.service
        with patch.object(service, '_voice_paths', return_value={'moss:axx-alba': (Path('voice.wav'), 'Alba')}), \
                patch('backend.speech.moss_tts.threading.Thread') as thread, \
                patch('backend.speech.moss_tts.spawn_managed_process') as spawn:
            service.prepare({'voice': 'moss:axx-alba'})
            self.assertIsNotNone(service._preparing)
            self.assertFalse(service._starting)
            self.assertEqual(service.cancel_active(), 1)
            thread.call_args.kwargs['target']()
            spawn.assert_not_called()
        self.assertIsNone(service._preparing)


if __name__ == '__main__':
    unittest.main()
