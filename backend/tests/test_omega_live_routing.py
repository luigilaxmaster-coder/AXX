"""Disabled providers and closed LIVE instances must not regain authority via cache."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from backend.tests.test_native_live_integration import make_native_service, native_profile_patch


class LiveCatalogLifecycleTests(unittest.TestCase):
    def test_broken_native_ledger_does_not_break_independent_hybrid_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, _, events, *_ = make_native_service(tmp)
            try:
                sid = svc.create_session('c1')['session']['live_session_id']
                svc.native_meter.close()
                budget = svc.budget(sid)
                self.assertIsNone(budget['native_live']['session_usage'])
                self.assertFalse(budget['native_live']['meter']['available'])
                self.assertIsNone(budget['native_live']['meter']['daily'])
                readiness = svc.live_readiness('c1')
                self.assertTrue(readiness['can_start'])
                parts = {c['id']: c for c in readiness['components']}
                self.assertEqual(parts['budget']['status'], 'NEEDS_ACTION')
                self.assertIn('Native bloqueado', parts['budget']['detail'])
            finally:
                svc.close()

    def test_readiness_does_not_promote_candidates_or_failed_audio_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.config_getter = lambda: {'providers': [
                {'name': 'candidate', 'kind': 'ollama_cloud', 'enabled': True,
                 'candidate_only': True, 'model': 'fixture', 'auth_optional': True},
                {'name': 'native', 'kind': 'gemini', 'enabled': True,
                 'native_only': True, 'model': 'fixture', 'auth_optional': True}]}
            def unavailable():
                raise RuntimeError('ASR status unavailable')
            svc.transcription.status = unavailable
            try:
                readiness = svc.live_readiness()
                self.assertFalse(readiness['conversation_ready'])
                self.assertFalse(readiness['local_ready'])
                self.assertEqual(readiness['overall'], 'DEGRADED')
                self.assertTrue(all(not p['ready'] for p in readiness['providers']))
            finally:
                svc.close()

    def test_native_readiness_is_independent_of_unavailable_local_audio_engines(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.transcription.status = lambda: {'available': False, 'installed': True, 'worker_active': True}
            svc._monitor_info = lambda: {'state': 'UNKNOWN', 'count': None, 'monitors': []}
            try:
                hybrid = svc.live_readiness()
                self.assertFalse(hybrid['local_ready'])
                self.assertEqual(hybrid['overall'], 'DEGRADED')
                parts = {c['id']: c for c in hybrid['components']}
                self.assertEqual(parts['asr']['status'], 'NEEDS_ACTION')
                self.assertNotEqual(parts['screen_capture']['status'], 'READY')
                svc.save_profile(native_profile_patch())
                native = svc.live_readiness()
                self.assertTrue(native['native_live']['admission']['allowed'])
                self.assertFalse(native['local_ready'])
                self.assertEqual(native['overall'], 'READY')
            finally:
                svc.close()

    def test_disabled_or_removed_provider_is_not_selected_from_cached_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            config = {'providers': [{'name': 'cloud', 'kind': 'ollama_cloud', 'enabled': True,
                                     'model': 'deepseek-v4.1-flash:1214', 'capabilities': ['text']}]}
            svc.config_getter = lambda: config
            svc._schedule_catalog_probe = Mock()
            try:
                self.assertTrue(svc.route_model('R1')['inference'])
                config['providers'][0]['enabled'] = False
                self.assertFalse(svc.route_model('R1')['inference'])
                config['providers'][0]['enabled'] = True
                config['providers'][0]['candidate_only'] = True
                self.assertFalse(svc.route_model('R1')['inference'])
                config['providers'] = []
                self.assertIsNone(svc.route_model('R1')['model'])
                self.assertFalse(svc.route_model('R1')['inference'])
            finally:
                svc.close()

    def test_missing_required_capability_blocks_inference_instead_of_guessing(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.config_getter = lambda: {'providers': [
                {'name': 'cloud', 'kind': 'ollama_cloud', 'enabled': True,
                 'model': 'deepseek-v4.1-flash:1214', 'capabilities': ['text']}]}
            svc._schedule_catalog_probe = Mock()
            try:
                self.assertFalse(svc.route_model('R1', needs_vision=True)['inference'])
                self.assertIsNone(svc.route_model('R1', needs_tools=True)['model'])
                self.assertFalse(svc.route_model('R0')['inference'])
            finally:
                svc.close()

    def test_late_catalog_probe_does_not_write_after_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            svc, *_ = make_native_service(tmp)
            svc.config_getter = lambda: {'providers': [
                {'name': 'cloud', 'kind': 'ollama_cloud', 'enabled': True,
                 'model': 'deepseek-v4.1-flash:1214'}]}
            svc._schedule_catalog_probe = Mock()
            svc._ollama_cloud_key = lambda _: 'fixture-only'
            entered, release = threading.Event(), threading.Event()
            errors = []

            def probe(_):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError('test did not release probe')
                return {'attempted': True, 'ok': True, 'models': ['deepseek-v4.1-flash:1214']}

            def run():
                try:
                    svc.provider_matrix(probe=True)
                except Exception as exc:
                    errors.append(exc)

            svc._probe_ollama_models = probe
            cache = Path(tmp) / 'live' / 'provider_matrix.json'
            svc.provider_matrix()
            before = cache.read_bytes()
            worker = threading.Thread(target=run)
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                svc.close()
            finally:
                release.set()
                worker.join(5)
                svc.close()
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(cache.read_bytes(), before)
            self.assertFalse(json.loads(before)['api_probe']['attempted'])
