"""The public LIVE catalog never needs a connection's Authorization header."""
import unittest
from unittest.mock import Mock, patch

from backend.inference.router import NoRedirect
from backend.live.service import LiveService


class LiveCatalogOriginTests(unittest.TestCase):
    def test_only_one_public_official_request_without_credentials(self):
        svc = Mock()
        svc.wall_clock.return_value = 1
        providers = [
            {'kind': 'ollama_cloud', 'base_url': 'https://ollama.com.invalid/v1', 'enabled': True},
            {'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1/', 'enabled': True},
            {'kind': 'ollama_cloud', 'enabled': True},
        ]
        with patch('urllib.request.build_opener') as build:
            opener = build.return_value
            opener.open.return_value.__enter__.return_value.read.return_value = b'{"data":[{"id":"m"}]}'
            result = LiveService._probe_ollama_models(svc, providers)
        self.assertEqual(result['models'], ['m'])
        svc._ollama_cloud_key.assert_not_called()
        self.assertIsInstance(build.call_args.args[0], NoRedirect)
        opener.open.assert_called_once()
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, 'https://ollama.com/v1/models')
        self.assertEqual(request.get_method(), 'GET')
        self.assertIsNone(request.get_header('Authorization'))

    def test_nonofficial_disabled_or_candidate_never_probed(self):
        providers = [
            {'kind': 'ollama_cloud', 'base_url': 'https://ollama.com.invalid/v1', 'enabled': True},
            {'kind': 'custom', 'base_url': 'https://example.org/ollama.com/v1', 'enabled': True},
            {'kind': 'ollama_cloud', 'base_url': 'http://ollama.com/v1', 'enabled': True},
            {'kind': 'ollama_cloud', 'enabled': False},
            {'kind': 'ollama_cloud', 'enabled': True, 'candidate_only': True},
        ]
        with patch('urllib.request.build_opener') as build:
            self.assertFalse(LiveService._probe_ollama_models(Mock(), providers)['attempted'])
        build.assert_not_called()
