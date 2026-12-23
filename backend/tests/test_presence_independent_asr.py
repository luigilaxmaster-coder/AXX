"""Independent races of the idle ASR worker with inert process fixtures.

Covers the convergence change 9ba70837 (offline_asr.py idle release): cancel
during spawn, idle release against freshly admitted work, and close with an
armed idle timer. No model, audio or real worker process is used.
"""
from __future__ import annotations
import io
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.speech.offline_asr import OfflineTranscriptionService, _ASRRequest
from backend.speech.windows_tts import SpeechError


class IndependentAsrRaces(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.service = OfflineTranscriptionService(Path(temporary.name))
        self.addCleanup(self.service.close)
        self.service._idle_timeout = 0

    def worker(self):
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), poll=lambda: None, pid=4321)
        return (process, SimpleNamespace(close=Mock()), None, Mock())

    def test_cancel_during_spawn_never_reuses_or_leaves_the_worker(self):
        service = self.service
        process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), poll=lambda: None, pid=4321)
        context = _ASRRequest('req-inert')
        service._requests['req-inert'] = context

        def spawn(*args, **kwargs):
            if sys.platform == 'win32':  # a background render must not double the wait for a voice order
                self.assertEqual(kwargs['creationflags'], subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
            # The owner pauses or interrupts while the worker process is starting.
            self.assertEqual(service.cancel_active(), 1)
            return process, None

        with patch('backend.speech.offline_asr.spawn_managed_process', side_effect=spawn), \
                patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            with self.assertRaises(SpeechError) as caught:
                service._execute({'engine': 'faster-whisper'}, _context=context)
        self.assertEqual(caught.exception.code, 'CANCELLED')
        terminate.assert_called_once()
        self.assertIsNone(service._worker)
        self.assertIsNone(service._active)
        self.assertFalse(service._io_lock.locked())

    def test_idle_release_keeps_worker_for_freshly_admitted_request(self):
        service = self.service
        worker = self.worker()
        service._worker = worker
        service._last_activity = 0
        with patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            service._busy.acquire()
            try:
                self.assertFalse(service.release_idle())
            finally:
                service._busy.release()
            terminate.assert_not_called()
        self.assertIs(service._worker, worker)

    def test_idle_release_without_new_work_releases_and_is_idempotent(self):
        service = self.service
        worker = self.worker()
        service._worker = worker
        service._last_activity = 0
        with patch('backend.speech.offline_asr.terminate_process_tree') as terminate:
            self.assertTrue(service.release_idle())
            self.assertFalse(service.release_idle())
            terminate.assert_called_once_with(worker[0], worker[1])
        self.assertIsNone(service._worker)

    def test_keep_warm_defers_idle_release_without_starting_work(self):
        service = self.service
        worker = self.worker()
        service._worker, service._idle_timeout = worker, 60
        service._last_activity = 0
        with patch('backend.speech.offline_asr.terminate_process_tree') as terminate, \
                patch.object(service, '_arm_idle_timer') as arm:
            self.assertTrue(service.keep_warm())
            self.assertFalse(service.release_idle())
            terminate.assert_not_called()
            arm.assert_not_called()
        self.assertIs(service._worker, worker)
        # With no worker it only records activity and never spawns one.
        service._worker = None
        with patch('backend.speech.offline_asr.spawn_managed_process') as spawn:
            self.assertFalse(service.keep_warm())
            spawn.assert_not_called()

    def test_close_with_armed_idle_timer_does_not_resurrect_or_fail(self):
        service = self.service
        service._worker = self.worker()
        service._idle_timeout = 0.02
        service._last_activity = time.monotonic() - 1
        with patch('backend.speech.offline_asr.terminate_process_tree'):
            service._arm_idle_timer()
            service.close()
            time.sleep(0.08)
        self.assertIsNone(service._worker)
        self.assertIsNone(service._idle_timer)
        self.assertFalse(service._io_lock.locked())
        with self.assertRaises(SpeechError) as caught:
            service._execute({'engine': 'faster-whisper'})
        self.assertEqual(caught.exception.code, 'CANCELLED')


class LiveFirstResponseWarmTests(unittest.TestCase):
    """A LIVE session warms ASR at audio start and keeps both workers warm while listening."""

    def test_audio_start_warms_once_and_listening_keeps_workers_warm(self):
        import tempfile
        from pathlib import Path
        from backend.tests.test_freefall_live import FakeASR, make_service

        class WarmASR(FakeASR):
            def __init__(self):
                super().__init__(final='')
                self.warms, self.keeps, self.active = 0, 0, False

            def status(self):
                return {'worker_active': self.active}

            def warm(self):
                self.warms += 1
                self.active = True

            def keep_warm(self):
                self.keeps += 1
                return True

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        asr = WarmASR()
        speech = []
        svc, _, _, _, clock = make_service(temporary.name, asr=asr)
        self.addCleanup(svc.close)
        svc.speech_keepalive = lambda: speech.append(clock())
        sid = svc.create_session('c1')['session']['live_session_id']
        svc.handle_control(sid, {'type': 'audio.start'})
        self.assertEqual(asr.warms, 1)
        svc.handle_control(sid, {'type': 'audio.start'})
        self.assertEqual(asr.warms, 1, 'an alive worker must not be warmed again')
        svc._keep_asr_warm(clock())
        self.assertEqual((asr.keeps, len(speech)), (1, 1))
        svc._keep_asr_warm(clock() + 0.2)
        self.assertEqual((asr.keeps, len(speech)), (1, 1), 'keepalive is throttled to once per second')
        svc._keep_asr_warm(clock() + 1.0)
        self.assertEqual((asr.keeps, len(speech)), (2, 2))

    def test_stale_asr_job_is_discarded_before_calling_the_engine(self):
        import tempfile
        import threading
        from backend.tests.test_freefall_live import FakeASR, make_service

        class SlowASR(FakeASR):
            def __init__(self):
                super().__init__(final='')
                self.gate = threading.Event()
                self.started = threading.Event()

            def transcribe(self, body):
                self.calls.append(body.get('request_id'))
                self.started.set()
                self.gate.wait(5)
                return {'text': '', 'timings_ms': {}}

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        asr = SlowASR()
        svc, _, _, _, clock = make_service(temporary.name, asr=asr)
        self.addCleanup(svc.close)
        sid = svc.create_session('c1')['session']['live_session_id']
        svc.handle_control(sid, {'type': 'audio.start'})
        generation = svc.session(sid).generation
        # A first decode occupies the single ASR executor thread.
        with svc._lock:
            svc.session(sid).asr_request_id = 'live-f-busy'
        svc._asr_executor.submit(svc._run_asr, sid, 'u0', generation, b'\x00\x00', 'final', 'live-f-busy', clock(), clock())
        self.assertTrue(asr.started.wait(5))
        # The owner interrupts; the queued job belongs to the invalidated order.
        svc.handle_control(sid, {'type': 'barge_in.manual'})
        svc._asr_executor.submit(svc._run_asr, sid, 'u1', generation, b'\x00\x00', 'final', 'live-f-stale', clock(), clock())
        asr.gate.set()
        svc._asr_executor.shutdown(wait=True)
        from concurrent.futures import ThreadPoolExecutor
        svc._asr_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='axx-live-asr')
        self.assertEqual(asr.calls, ['live-f-busy'])
        self.assertFalse(svc.session(sid).asr_inflight)

    def test_transcription_without_warm_support_is_untouched(self):
        import tempfile
        from backend.tests.test_freefall_live import FakeASR, make_service
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        asr = FakeASR(final='')
        svc, _, _, _, clock = make_service(temporary.name, asr=asr)
        self.addCleanup(svc.close)
        sid = svc.create_session('c1')['session']['live_session_id']
        self.assertTrue(svc.handle_control(sid, {'type': 'audio.start'})['ok'])
        self.assertFalse(svc._warm_asr())
        svc._keep_asr_warm(clock())
        self.assertEqual(asr.calls, [])


if __name__ == '__main__':
    unittest.main()
