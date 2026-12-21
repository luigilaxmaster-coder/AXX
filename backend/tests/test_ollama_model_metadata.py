"""Official metadata is bounded, cached and never receives an account credential."""
import json
import threading
import unittest
from unittest.mock import MagicMock, patch

from backend.inference import ollama_capabilities as metadata
from backend.inference.intelligence_profile import _provider_models


class OllamaMetadataTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(metadata._CACHE, {}, clear=True))
        self.enterContext(patch.object(metadata, '_CATALOG', (0.0, {})))
        self.enterContext(patch.object(metadata, '_CATALOG_INFLIGHT', False))
        self.enterContext(patch.object(metadata, '_INFLIGHT', set()))
        self.provider = {'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
                         'model': 'fast-model:current', 'api_key_env': 'NEVER_SENT'}

    def opener(self, value):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(value).encode()
        opener = MagicMock()
        opener.open.return_value = response
        self.enterContext(patch.object(metadata.urllib.request, 'build_opener', return_value=opener))
        return opener

    def test_bulk_catalogue_caches_modalities_and_has_no_authorization_header(self):
        opener = self.opener({'models': [
            {'name': 'fast-model:current', 'capabilities': ['completion', 'tools']},
            {'name': 'visual-model', 'capabilities': ['completion', 'vision']}]})
        catalog = metadata.available_models(self.provider)
        self.assertEqual(set(catalog), {'fast-model:current', 'visual-model'})
        self.assertIn('vision', metadata.declared_capabilities(self.provider, 'visual-model'))
        self.assertEqual(metadata.canonical_model(self.provider, 'fast-model'), 'fast-model:current')
        self.assertEqual(opener.open.call_count, 1)
        self.assertEqual(opener.open.call_args.args[0], 'https://ollama.com/api/tags')

    def test_only_current_completion_models_are_ranked_not_historical_preferences(self):
        self.opener({'models': [
            {'name': 'fast-model:current', 'capabilities': ['completion', 'tools']},
            {'name': 'decision-model', 'capabilities': ['decision']}]})
        values = _provider_models(self.provider, 'max')
        self.assertEqual(values, ['fast-model:current'])

    def test_ambiguous_or_unavailable_alias_is_not_guessed(self):
        self.opener({'models': [{'name': name, 'capabilities': ['completion']}
                                for name in ('family:one', 'family:two')]})
        self.assertEqual(metadata.canonical_model(self.provider, 'family'), 'family')
        self.assertEqual(metadata.canonical_model(self.provider, 'not-in-catalog'), 'not-in-catalog')

    def test_nonofficial_endpoint_credentials_and_expired_deadline_never_send(self):
        with patch.object(metadata.urllib.request, 'build_opener') as create:
            for url in ('http://ollama.com/v1', 'https://user:secret@ollama.com/v1',
                        'https://ollama.com.attacker.example/v1', 'https://127.0.0.1/v1'):
                provider = {**self.provider, 'base_url': url}
                self.assertIsNone(metadata.available_models(provider))
                self.assertIsNone(metadata.declared_capabilities(provider, 'visual-model'))
            self.assertIsNone(metadata.available_models(self.provider, deadline=0))
            create.assert_not_called()

    def test_fetch_failure_is_unknown_and_is_not_retried_each_status_read(self):
        opener = MagicMock()
        opener.open.side_effect = OSError('Offline fixture')
        with patch.object(metadata.urllib.request, 'build_opener', return_value=opener):
            self.assertIsNone(metadata.available_models(self.provider))
            self.assertIsNone(metadata.available_models(self.provider))
        self.assertEqual(opener.open.call_count, 1)

    def test_single_flight_never_blocks_another_catalogue_reader(self):
        opener = self.opener({'models': [{'name': 'visual-model', 'capabilities': ['completion', 'vision']}]})
        entered, release = threading.Event(), threading.Event()
        original = opener.open.return_value
        def fetch(*_args, **_kwargs):
            entered.set()
            if not release.wait(2):
                raise OSError('Fixture release timeout')
            return original
        opener.open.side_effect = fetch
        worker = threading.Thread(target=lambda: metadata.available_models(self.provider))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertIsNone(metadata.available_models(self.provider))
        finally:
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(opener.open.call_count, 1)
