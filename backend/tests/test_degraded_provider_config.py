"""Regressions for degraded provider configuration and invalid provider entries."""
from __future__ import annotations
import os
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch
import unittest

from backend.connect import chat_tools


class DegradedProviderConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': self.temp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_operational_context_tolerates_missing_or_malformed_config(self):
        envelope = {'provider_name': 'synthetic', 'model': 'm', 'messages': []}
        for config in (None, [], 'bad', Mock(), {'providers': ['invalid', None, 42, {}]}):
            text = chat_tools.build_operational_context(config, envelope)
            self.assertIn('[CONTEXTO OPERATIVO REAL DE AXX OMNIS]', text)
            self.assertIn('synthetic', text)

    def test_vault_summary_ignores_invalid_provider_entries(self):
        summary = chat_tools._vault_profiles_summary({'providers': ['bad', None, 7, {}, {'name': 'ok', 'model': 'm'}]})
        self.assertEqual(summary.get('ok'), {'model': 'm', 'enabled': True})
        self.assertEqual(chat_tools._vault_profiles_summary(Mock()), {})

    def test_catalog_tolerates_non_dict_config_and_invalid_entries(self):
        envelope = {'model': 'm', 'provider_name': 'p', 'selection_mode': 'manual'}
        for config in (None, [], 'bad', Mock(), {'providers': ['bad', None, 3, {'name': 'p', 'enabled': True, 'model': 'm', 'capabilities': []}]}):
            name, tools = chat_tools.catalog(None, config, envelope, include_omnis=False)
            self.assertIsNone(name)
            self.assertEqual(tools, {})

    def test_catalog_selects_valid_provider_when_mixed_with_invalid_entries(self):
        config = {'providers': ['bad', None, {'name': 'p', 'enabled': True, 'model': 'm', 'capabilities': ['tools']}]}
        name, tools = chat_tools.catalog(None, config, {'model': 'm', 'provider_name': 'p'}, include_omnis=False)
        self.assertEqual(name, 'p')
        self.assertIsInstance(tools, dict)


if __name__ == '__main__':
    unittest.main()
