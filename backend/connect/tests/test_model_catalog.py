"""Catalog refresh regression tests; no network, credentials or inference."""
import tempfile
import threading
import time
import unittest
from pathlib import Path

from backend.connect.provider import CodexProvider, ProviderError


class ModelCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.provider = CodexProvider(None, Path(self.tmp.name) / 'state.db', self.tmp.name)

    def tearDown(self):
        self.provider.close()
        self.tmp.cleanup()

    def test_refresh_includes_new_models_and_all_pages_without_changing_selection(self):
        calls = []
        def rpc(method, params):
            self.assertEqual(method, 'model/list')
            calls.append(params)
            if 'cursor' not in params:
                return {'data': [{'id': 'new', 'model': 'new-model', 'inputModalities': ['text', 'image']}],
                        'nextCursor': 'page-2'}
            return {'data': [{'id': 'old', 'model': 'old-model'}], 'nextCursor': None}
        self.provider._rpc = rpc
        self.provider._refresh_model_catalog(force=True)
        self.assertEqual([r['model'] for r in self.provider.model_catalog], ['new-model', 'old-model'])
        self.assertEqual(self.provider.selected_model, 'gpt-6.1-sol')
        self.assertEqual(calls[1]['cursor'], 'page-2')

    def test_failure_keeps_last_complete_catalog_and_reports_stale_data(self):
        self.provider.model_catalog = [{'model': 'previous'}]
        def rpc(*args):
            raise ProviderError('RPC_TIMEOUT', 'No model response')
        self.provider._rpc = rpc
        self.provider._refresh_model_catalog(force=True)
        self.assertEqual(self.provider.model_catalog, [{'model': 'previous'}])
        self.assertEqual(self.provider.model_catalog_error['code'], 'RPC_TIMEOUT')

    def test_repeated_page_does_not_publish_an_incomplete_catalog(self):
        self.provider.model_catalog = [{'model': 'previous'}]
        self.provider._rpc = lambda *args: {'data': [{'model': 'partial'}], 'nextCursor': 'same'}
        self.provider._refresh_model_catalog(force=True)
        self.assertEqual(self.provider.model_catalog, [{'model': 'previous'}])
        self.assertEqual(self.provider.model_catalog_error['code'], 'MODEL_CATALOG_INVALID')

    def test_simultaneous_status_readers_do_not_duplicate_refresh(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def rpc(*args):
            calls.append(args)
            entered.set()
            release.wait(2)
            return {'data': [{'model': 'available'}]}
        self.provider._rpc = rpc
        worker = threading.Thread(target=self.provider._refresh_model_catalog, kwargs={'force': True})
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            self.provider._refresh_model_catalog(force=True)
            self.assertEqual(len(calls), 1)
        finally:
            release.set()
            worker.join(2)
        self.provider._refresh_model_catalog()
        self.assertEqual(len(calls), 1)

    def test_expired_catalog_is_refreshed_without_restart(self):
        self.provider.model_catalog_checked_at = time.monotonic() - 31
        self.provider._rpc = lambda *args: {'data': [{'model': 'newly-available'}]}
        self.provider._refresh_model_catalog()
        self.assertEqual(self.provider.model_catalog[0]['model'], 'newly-available')


if __name__ == '__main__':
    unittest.main()
