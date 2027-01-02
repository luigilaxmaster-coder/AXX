"""The owner's explicit LIVE model on a local or API connection: used as chosen, never swapped."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend.live.service import LiveService, default_profile

PROVIDERS = [
    {'name': 'axx1.1', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1', 'model': 'deepseek-v4.1-flash:1214',
     'enabled': True, 'api_key_env': 'T_OLLAMA', 'billing_allowed': True},
    {'name': 'ollama-local', 'kind': 'ollama', 'base_url': 'http://127.0.0.1:11434', 'model': 'qwen2.5:3b', 'enabled': True},
    {'name': 'paid-api', 'kind': 'anthropic', 'base_url': 'https://api.example.test', 'model': 'model-a',
     'enabled': True, 'api_key_env': 'T_PAID', 'billing_allowed': True},
    {'name': 'off-api', 'kind': 'gemini', 'base_url': 'https://api.example.test', 'model': 'model-b',
     'enabled': False, 'api_key_env': 'T_PAID', 'billing_allowed': True},
]


def manual(connection, model):
    profile = default_profile()
    profile['provider'].update(connection=connection, manual_model=model, auto_model=False)
    return profile


class LiveManualModelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.svc = LiveService(self.tmp.name, str(Path(self.tmp.name) / 'state.db'),
                               config_getter=lambda: {'providers': PROVIDERS})

    def tearDown(self):
        self.svc.close()
        self.tmp.cleanup()

    def test_automatic_and_ollama_cloud_keep_the_catalogue_path(self):
        self.assertIsNone(self.svc.manual_connection_route(default_profile(), 'R1'))
        self.assertIsNone(self.svc.manual_connection_route(manual('axx1.1', 'mimo-v2.6-pro'), 'R1'))

    def test_local_model_is_used_as_chosen(self):
        route = self.svc.manual_connection_route(manual('ollama-local', 'llama3.2:1b'), 'R2')
        self.assertEqual((route['available'], route['provider_name'], route['model']), (True, 'ollama-local', 'llama3.2:1b'))

    def test_api_model_needs_its_key_and_its_own_catalogue(self):
        with mock.patch.dict(os.environ, {'T_PAID': 'x'}):
            ok = self.svc.manual_connection_route(manual('paid-api', 'model-a'), 'R1')
            wrong = self.svc.manual_connection_route(manual('paid-api', 'gpt-other'), 'R1')
        self.assertTrue(ok['available'])
        self.assertFalse(wrong['available'])
        with mock.patch.dict(os.environ, {'T_PAID': ''}):
            nokey = self.svc.manual_connection_route(manual('paid-api', 'model-a'), 'R1')
        self.assertFalse(nokey['available'])
        self.assertIsNone(nokey['provider_name'])  # no other provider is substituted
        self.assertIn('no se cambia de proveedor', nokey['reason'])

    def test_disabled_or_missing_connection_is_reported_not_replaced(self):
        for profile in (manual('off-api', 'model-b'), manual('gone', 'm')):
            route = self.svc.manual_connection_route(profile, 'R1')
            self.assertFalse(route['available'])
            self.assertIsNone(route['model'])

    def test_full_catalog_is_manual_only_and_never_implies_vision(self):
        self.svc._ollama_cloud_key = mock.Mock(return_value=object())
        names = ['model-' + str(i) for i in range(90)] + ['deepseek-v4.1-flash:1214']
        self.svc._probe_ollama_models = mock.Mock(return_value={'attempted': True, 'ok': True, 'models': names})
        matrix = self.svc.provider_matrix(probe=True)
        self.assertEqual(sum(1 for item in matrix['candidates'] if item['manual_text']), len(names))
        self.assertNotEqual(matrix['routes']['R1']['model'], 'model-89')
        self.assertFalse(self.svc.route_model('R3', preferred_model='model-89', needs_vision=True)['inference'])
        session = mock.Mock(profile=manual('axx1.1', 'model-89'))
        route = self.svc._followup_routing(session, 'Dime algo breve')
        self.assertTrue(route['available'], route)
        self.assertEqual((route['model'], route['provider_name']), ('model-89', 'axx1.1'))
        session.profile = manual('axx1.1', 'not-listed')
        self.assertFalse(self.svc._followup_routing(session, 'Dime algo breve')['available'])

    def test_local_cloud_alias_does_not_advertise_offline_inference(self):
        route = self.svc.manual_connection_route(manual('ollama-local', 'remote:cloud'), 'R1')
        self.assertFalse(route['available'])
        self.assertIn('remoto', route['reason'])

    def test_local_variant_requires_installed_tag_and_non_remote_metadata(self):
        from backend.inference.router import _installed_ollama_variant
        entry = {**PROVIDERS[1], 'base_url': 'http://127.0.0.1:11434/v1'}
        tags = {'models': [{'name': 'small'}]}
        with mock.patch('backend.ollama_models._get', side_effect=[tags, {'remote_model': 'actual'}]):
            self.assertFalse(_installed_ollama_variant(entry, 'small'))
        with mock.patch('backend.ollama_models._get', side_effect=[tags, {'capabilities': ['completion']}, tags]):
            self.assertTrue(_installed_ollama_variant(entry, 'small'))
            self.assertFalse(_installed_ollama_variant(entry, 'missing'))

    def test_api_variants_stay_on_their_own_connection(self):
        from backend.inference.router import declared_text_variant
        entry = {**PROVIDERS[2], 'fallback_models': ['model-b']}
        request = {'provider_name': 'paid-api', 'model': 'model-b'}
        self.assertTrue(declared_text_variant(entry, request))
        self.assertFalse(declared_text_variant(entry, {**request, 'provider_name': 'other'}))
        self.assertFalse(declared_text_variant({**entry, 'candidate_only': True}, request))

    def test_vision_route_keeps_its_capability_path(self):
        self.assertIsNone(self.svc.manual_connection_route(manual('ollama-local', 'qwen2.5:3b'), 'R3'))


if __name__ == '__main__':
    unittest.main()
