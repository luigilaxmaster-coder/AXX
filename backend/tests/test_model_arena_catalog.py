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


    def test_auth_only_skips_first_rejected_connection_without_chat(self):
        configs = [(run_model_arena.OFFICIAL_BASE, object(), 'ollama-1'),
                   (run_model_arena.OFFICIAL_BASE, object(), 'ollama-2')]
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(run_model_arena, 'provider_configs', return_value=configs), \
             patch.object(run_model_arena, 'verify_auth', side_effect=[
                 ValueError('rejected (HTTP 401)'), {'auth_verified': True}]) as verify, \
             patch.object(run_model_arena, 'discover_catalog', return_value=['model']) as catalog, \
             patch.object(run_model_arena_v2, 'call_model_v2', side_effect=AssertionError('chat called')):
            output = Path(folder) / 'verify.json'
            self.assertEqual(run_model_arena_v2.main(['--auth-only', '--output', str(output)]), 0)
            report = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(verify.call_count, 2)
        catalog.assert_called_once_with(configs[1][0], configs[1][1])
        self.assertEqual(report['status'], 'AUTH_VERIFIED')
        self.assertTrue(report['auth_verified'])
        self.assertFalse(report['inference_attempted'])
        self.assertEqual(report['profile'], 'ollama-2')
        self.assertEqual(report['blocked_profiles'], ['ollama-1'])

    def test_no_auth_bypass_on_catalog_access_or_rate_limit(self):
        configs = [(run_model_arena.OFFICIAL_BASE, object(), name) for name in ('a', 'b')]
        for result, attempts, code in [('HTTP 403', 2, 'HTTP_403'), ('HTTP 429', 1, 'HTTP_429'),
                                       ('network', 1, 'AUTH_UNAVAILABLE')]:
            with self.subTest(result=result), \
                 patch.object(run_model_arena, 'verify_auth', side_effect=ValueError(result)) as verify, \
                 patch.object(run_model_arena, 'discover_catalog', side_effect=AssertionError('catalog called')):
                selected, catalog, blocked, error = run_model_arena.select_provider_by_catalog(
                    configs, require_auth=True)
                self.assertIsNone(selected)
                self.assertEqual(catalog, [])
                self.assertEqual(error, code)
                self.assertEqual(len(blocked), attempts)
                self.assertEqual(verify.call_count, attempts)

    def test_untrusted_endpoint_denied_before_any_request(self):
        with patch.object(run_model_arena, 'verify_auth', side_effect=AssertionError('sent credential')):
            self.assertEqual(run_model_arena.probe_key('https://ollama.com.example/v1', object()),
                             'INVALID_ENDPOINT')

    def test_unauthorized_chat_stops_entire_run_and_cannot_rank(self):
        configs = [(run_model_arena.OFFICIAL_BASE, object(), 'a')]
        for runner, method, ranking in [(run_model_arena, 'call_model', 'ranking'),
                                        (run_model_arena_v2, 'call_model_v2', 'classification_by_domain')]:
            with self.subTest(runner=method), tempfile.TemporaryDirectory() as folder, \
                 patch.object(run_model_arena, 'provider_configs', return_value=configs), \
                 patch.object(run_model_arena, 'verify_auth', return_value={'auth_verified': True}) as verify, \
                 patch.object(run_model_arena, 'discover_catalog', return_value=run_model_arena.CANDIDATES), \
                 patch.object(runner, method, return_value={'ok': False, 'error': 'HTTP_403'}) as chat:
                output = Path(folder) / 'unavailable.json'
                self.assertEqual(runner.main(['--output', str(output)]), 2)
                report = json.loads(output.read_text(encoding='utf-8'))
                self.assertEqual(report['status'], 'BLOCKED_PROVIDER_AUTH')
                self.assertFalse(report['inference_performed'])
                self.assertTrue(report['inference_attempted'])
                self.assertFalse(report[ranking])
                verify.assert_called_once()
                chat.assert_called_once()

    def test_partial_auth_rejection_preserves_evidence_without_ranking(self):
        selected = (run_model_arena.OFFICIAL_BASE, object(), 'a')
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(run_model_arena_v2, 'select_provider_by_catalog',
                          return_value=(selected, run_model_arena.CANDIDATES, [], None)), \
             patch.object(run_model_arena_v2, 'call_model_v2', side_effect=[
                 {'ok': True, 'content': '{}', 'latency_ms': 125, 'prompt_tokens': 3},
                 {'ok': False, 'error': 'HTTP_401', 'latency_ms': 486}]) as chat:
            output = Path(folder) / 'partial.json'
            self.assertEqual(run_model_arena_v2.main(['--output', str(output)]), 2)
            report = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(chat.call_count, 2)
        self.assertEqual(len(report['cases_run']), 2)
        self.assertTrue(report['inference_performed'])
        self.assertEqual(report['status'], 'BLOCKED_PROVIDER_AUTH')
        self.assertFalse(report['classification_by_domain'])
        result = next(iter(report['results'].values()))
        self.assertEqual(result['evaluated_cases'], 1)
        self.assertEqual(result['tokens_total'], 3)
        self.assertEqual(result['latency_samples'], 1)
        self.assertEqual(result['latency_ms'], {'p50': 125, 'p95': 125, 'p99': 125})

    def test_dive_planning_auth_rejection_cannot_be_measured_as_baseline(self):
        from run_dive_ab import llm_planning_baseline
        selected = (run_model_arena.OFFICIAL_BASE, object(), 'a')
        with patch.object(run_model_arena, 'select_provider_by_catalog',
                          return_value=(selected, ['model'], [], None)) as select, \
             patch.object(run_model_arena_v2, 'call_model_v2',
                          return_value={'ok': False, 'error': 'HTTP_401'}) as chat:
            with self.assertRaisesRegex(RuntimeError, 'BLOCKED_PROVIDER_AUTH'):
                llm_planning_baseline('model')
        select.assert_called_once_with(require_auth=True)
        chat.assert_called_once()


if __name__ == '__main__':
    unittest.main()
