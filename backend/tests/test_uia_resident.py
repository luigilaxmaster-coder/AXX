"""Resident transport checks. Real UIA parity runs in verify-hyperdrive-perception.py."""
import json
import os
import threading
import time
import unittest
from unittest.mock import Mock, patch

from backend.actions import uia_resident_pool as pool
from backend.actions import windows_automation as uia


@unittest.skipUnless(os.name == 'nt', 'Windows UI Automation')
class ResidentTransportTests(unittest.TestCase):
    def setUp(self):
        self.reader = pool.ResidentUIAPool(max_workers=1)
        self.addCleanup(self.reader.shutdown)
        env = patch.dict(os.environ, AXX_UIA_RESIDENT_POOL='1')
        env.start()
        self.addCleanup(env.stop)

    def test_dispatch_denies_mutation_cancelled_and_unbounded_requests_before_startup(self):
        cancel = threading.Event()
        cancel.set()
        with patch.object(pool, '_ResidentWorker') as worker:
            for op in ('invoke', 'set_value', 'set_state', 'clipboard'):
                with self.assertRaises(ValueError):
                    self.reader.execute({'operation': op})
            for limit in (float('nan'), float('inf'), 0, -1, True):
                with self.assertRaises(ValueError):
                    self.reader.execute({'operation': 'ping'}, timeout_s=limit)
            with self.assertRaisesRegex(ValueError, 'cancelada'):
                self.reader.execute({'operation': 'ping'}, cancelled=cancel)
            worker.assert_not_called()

    def test_cancellation_while_queued_does_not_invoke_or_capture(self):
        self.reader._slots.acquire()
        self.addCleanup(self.reader._slots.release)
        cancel = threading.Event()
        timer = threading.Timer(.04, cancel.set)
        self.addCleanup(timer.cancel)
        with patch.object(pool, '_ResidentWorker') as worker:
            timer.start()
            with self.assertRaisesRegex(ValueError, 'cancelada'):
                self.reader.execute({'operation': 'ping'}, timeout_s=1, cancelled=cancel)
            worker.assert_not_called()

    def test_cancelled_result_kills_worker_and_does_not_retry(self):
        cancel = threading.Event()
        worker = Mock()
        worker.execute.side_effect = lambda *a, **kw: cancel.set() or {'success': True}
        with patch.object(self.reader, '_acquire', return_value=(worker, False)), \
                patch.object(pool, 'get_resident_uia_pool', return_value=self.reader), \
                patch.object(uia.subprocess, 'Popen') as one_shot:
            with self.assertRaisesRegex(ValueError, 'cancelada'):
                uia.capture_window(1, 2, '123', cancelled=cancel)
            worker.kill.assert_called_once()
            one_shot.assert_not_called()
            self.assertTrue(self.reader._pool.empty())

    def test_idle_worker_reaped_without_new_request(self):
        killed = threading.Event()
        worker = Mock()
        worker.is_healthy.side_effect = [True, False]
        worker.kill.side_effect = killed.set
        with patch.object(pool, 'IDLE_TTL_SECONDS', .03):
            self.reader._release(worker)
            self.assertTrue(killed.wait(2))
        self.assertTrue(self.reader._pool.empty())

    def test_worker_rejection_identity_and_timeout_never_fall_back(self):
        with patch.object(pool, 'get_resident_uia_pool', return_value=self.reader), \
                patch.object(uia.subprocess, 'Popen') as one_shot:
            for reply in ({'success': False, 'error': 'Rejected'},
                          {'success': True, 'window_id': 1, 'pid': 2, 'process_started': 'wrong'}):
                with patch.object(self.reader, 'execute', return_value=reply), self.assertRaises(ValueError):
                    uia.capture_window(1, 2, '123')
            with patch.object(self.reader, 'execute', side_effect=TimeoutError), self.assertRaisesRegex(ValueError, 'límite'):
                uia.capture_window(1, 2, '123')
            one_shot.assert_not_called()

    def test_transport_failure_falls_back_to_same_target_once(self):
        reply = {'success': True, 'window_id': 1, 'pid': 2, 'process_started': '123'}
        with patch.object(pool, 'get_resident_uia_pool', return_value=self.reader), \
                patch.object(self.reader, 'execute', side_effect=OSError('Pipe closed')), \
                patch.object(uia.subprocess, 'Popen') as one_shot:
            process = one_shot.return_value
            process.communicate.return_value = json.dumps(reply).encode(), b''
            process.returncode = 0
            self.assertEqual(uia.capture_window(1, 2, '123'), reply)
            one_shot.assert_called_once()
            self.assertEqual(json.loads(process.communicate.call_args.args[0]), dict(operation='capture',
                             window_id=1, pid=2, expected_process_started='123'))

    def test_retired_reader_releases_both_pipe_handles(self):
        worker = pool._ResidentWorker.__new__(pool._ResidentWorker)
        worker.proc = Mock()
        worker.proc.poll.return_value = 0
        worker.kill()
        worker.proc.stdin.close.assert_called_once()
        worker.proc.stdout.close.assert_called_once()

    def test_cancel_during_stalled_pipe_read_is_observed(self):
        worker = pool._ResidentWorker.__new__(pool._ResidentWorker)
        worker.proc = Mock()
        cancel, release = threading.Event(), threading.Event()
        worker.proc.stdout.readline.side_effect = lambda *_: (cancel.set(), release.wait(2), b'{}\n')[-1]
        try:
            with self.assertRaisesRegex(ValueError, 'cancelada'):
                worker._exchange(time.perf_counter()+1, cancel)
        finally:
            release.set()
