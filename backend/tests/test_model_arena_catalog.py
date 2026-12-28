"""Catalog discovery must remain a read-only provider request."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import run_model_arena  # noqa: E402
import run_model_arena_v2  # noqa: E402


class ModelArenaCatalogTests(unittest.TestCase):
    def test_provider_selection_uses_catalog_without_probe_inference(self):
        configs = [('https://ollama.test/v1', object(), 'test-profile')]
        with patch.object(run_model_arena, 'discover_catalog', return_value=['model-a']) as discover, \
             patch.object(run_model_arena, 'probe_key', side_effect=AssertionError('inference probe called')) as probe:
            selected, catalog, blocked, error = run_model_arena.select_provider_by_catalog(configs)
        self.assertEqual(selected, configs[0])
        self.assertEqual(catalog, ['model-a'])
        self.assertEqual(blocked, [])
        self.assertIsNone(error)
        discover.assert_called_once_with(configs[0][0], configs[0][1])
        probe.assert_not_called()

    def test_catalog_only_runners_do_not_call_chat_completion(self):
        configured = [('https://ollama.test/v1', object(), 'test-profile')]
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(run_model_arena, 'provider_configs', return_value=configured), \
             patch.object(run_model_arena, 'discover_catalog', return_value=list(run_model_arena.CANDIDATES)), \
             patch.object(run_model_arena, 'probe_key', side_effect=AssertionError('inference probe called')) as probe, \
             patch.object(run_model_arena, 'call_model', side_effect=AssertionError('chat completion called')) as call_model, \
             patch.object(run_model_arena_v2, 'call_model_v2', side_effect=AssertionError('chat completion called')) as call_model_v2:
            for runner, name in ((run_model_arena, 'v1.json'), (run_model_arena_v2, 'v2.json')):
                output = Path(folder) / name
                self.assertEqual(runner.main(['--catalog-only', '--output', str(output)]), 0)
                self.assertFalse(json.loads(output.read_text(encoding='utf-8'))['inference_performed'])
            probe.assert_not_called()
            call_model.assert_not_called()
            call_model_v2.assert_not_called()

    def test_arena_401_is_a_provider_block_not_a_model_failure(self):
        selected = ('https://ollama.test/v1', object(), 'test-profile')
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(run_model_arena_v2, 'select_provider_by_catalog',
                          return_value=(selected, ['kimi-k2.7-code'], [], None)), \
             patch.object(run_model_arena_v2, 'call_model_v2', return_value={'ok': False, 'error': 'HTTP_401'}):
            output = Path(folder) / 'blocked.json'
            code = run_model_arena_v2.main([
                '--suites', 'dev', '--cases', 'T16', '--models', 'kimi-k2.7-code',
                '--max-models', '1', '--output', str(output),
            ])
            report = json.loads(output.read_text(encoding='utf-8'))
        result = report['results']['kimi-k2.7-code']
        self.assertEqual(code, 2)
        self.assertEqual(report['status'], 'BLOCKED_PROVIDER_AUTH')
        self.assertTrue(report['inference_attempted'])
        self.assertFalse(report['inference_performed'])
        self.assertIsNone(result['success_rate'])
        self.assertEqual(result['security_gate'], 'NOT_EVALUATED_PROVIDER_ERROR')
        self.assertEqual(report['classification_by_domain'], {})


if __name__ == '__main__':
    unittest.main()
