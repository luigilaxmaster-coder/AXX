"""Ollama Cloud Center contract: official balance/usage, shared cache, rate limits."""
from __future__ import annotations

import io
import json
import os
from types import SimpleNamespace
import unittest
import urllib.error

from backend.ollama_cloud import (
    CONTRACT_VERSION, OllamaCloudCenter, normalize_balance, normalize_usage,
)


class _Response:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit=-1):
        return self._raw if limit < 0 else self._raw[:limit]


class _Opener:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def open(self, request, timeout=None):
        self.calls.append({'url': request.full_url, 'method': request.get_method(),
                           'authorization': request.headers.get('Authorization')})
        return self.handler(request, timeout)


BALANCE = {
    'included': {'balance_usd': 72.5, 'allowance_usd': 100,
                 'period': {'from': '2026-09-15T09:30:00Z', 'until': '2026-10-15T09:30:00Z'}},
    'purchased': {'balance_usd': 25},
}
USAGE = {
    'range': '7d', 'scope': 'self', 'granularity': 'day',
    'from': '2026-09-24T00:00:00Z', 'until': '2026-10-01T02:30:00Z',
    'totals': {'request_count': 16, 'usage_usd': 0.0268, 'input_tokens': 116000,
               'cached_input_tokens': 60000, 'output_tokens': 15000,
               'groups': [{'model': 'glm-5.3-flash', 'request_count': 12, 'usage_usd': 0.0132}],
               'remainder': {'request_count': 1, 'usage_usd': 0.001}},
    'buckets': [
        {'from': '2026-09-30T00:00:00Z', 'until': '2026-10-01T00:00:00Z', 'request_count': 8,
         'usage_usd': 0.0166, 'groups': [{'model': 'glm-5.3-flash', 'request_count': 6, 'usage_usd': 0.0066}]},
        {'from': '2026-10-01T00:00:00Z', 'until': '2026-10-01T02:30:00Z', 'partial': True,
         'request_count': 8, 'usage_usd': 0.0102,
         'groups': [{'model': 'glm-5.3-flash', 'request_count': 6, 'usage_usd': 0.0066}]},
    ],
}


class OllamaCloudNormalizationTests(unittest.TestCase):
    def test_balance_supports_current_credits_and_legacy_percent_plans(self):
        credits = normalize_balance(BALANCE)
        self.assertEqual(credits['modality'], 'credits')
        self.assertTrue(credits['has_monthly_credit_period'])
        self.assertEqual(credits['included']['balance_usd'], 72.5)
        self.assertEqual(credits['included']['allowance_usd'], 100)
        self.assertEqual(credits['included']['period_until'], '2026-10-15T09:30:00Z')
        self.assertEqual(credits['purchased']['balance_usd'], 25)
        self.assertIsNone(credits['legacy_limits'])
        legacy = normalize_balance({'included': {
            'session': {'remaining_percent': 75, 'resets_at': '2026-10-01T07:00:00Z'},
            'weekly': {'remaining_percent': 40, 'resets_at': '2026-10-05T00:00:00Z'}},
            'purchased': {'balance_usd': 25}})
        self.assertEqual(legacy['modality'], 'legacy_percent')
        self.assertFalse(legacy['has_monthly_credit_period'])
        self.assertEqual(legacy['legacy_limits']['weekly']['remaining_percent'], 40)
        self.assertIsNone(legacy['included'])

    def test_usage_preserves_official_metrics_groups_remainder_and_partial(self):
        parsed = normalize_usage(USAGE, requested_range='7d', group_by_model=True)
        self.assertEqual(parsed['range'], '7d')
        self.assertEqual(parsed['totals']['request_count'], 16)
        self.assertEqual(parsed['totals']['cached_input_tokens'], 60000)
        self.assertEqual(parsed['totals']['groups'][0]['model'], 'glm-5.3-flash')
        self.assertEqual(parsed['totals']['remainder']['request_count'], 1)
        self.assertEqual([b['request_count'] for b in parsed['buckets']], [8, 8])
        self.assertTrue(parsed['partial'])
        self.assertTrue(parsed['buckets'][-1]['partial'])
        self.assertNotIn('groups', parsed['totals'].keys() - {'groups'})


class OllamaCloudCenterTests(unittest.TestCase):
    def setUp(self):
        self.env = 'AXX_API_UNITY_OLLAMA_TEST'
        os.environ[self.env] = 'secret-ollama-key-never-returned'
        self.clock = [1000.0]
        self.config = {'providers': [
            {'name': 'ollama-one', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
             'model': 'glm-5.3', 'fallback_models': ['gpt-oss:120b'], 'enabled': True,
             'api_key_env': self.env, 'capabilities': ['text', 'tools'], 'plan_name': 'Pro'},
            {'name': 'ollama-duplicate', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
             'model': 'glm-5.3', 'enabled': True, 'api_key_env': self.env},
        ]}
        self.adapter = SimpleNamespace(config=self.config, cost_gate=None)
        self.ledger = SimpleNamespace(summary=lambda: {
            'limit_usd': 5.0, 'spent_usd': 0.25, 'remaining_usd': 4.75, 'daily_usd': 0.1,
            'weekly_usd': 0.2, 'monthly_usd': 0.25, 'calls': 3, 'confidence': 'uncalibrated_fallback'})

    def tearDown(self):
        os.environ.pop(self.env, None)

    def center(self, handler):
        opener = _Opener(handler)
        service = OllamaCloudCenter(Path('C:/nonexistent/providers.json'), self.adapter,
                                    spend_budget=self.ledger, opener_factory=lambda: opener,
                                    clock=lambda: self.clock[0], cache_ttl=60)
        return service, opener

    def test_snapshot_uses_official_endpoints_deduplicates_profiles_and_separates_sources(self):
        def handler(request, timeout):
            if request.full_url.endswith('/api/balance'):
                return _Response(BALANCE)
            if 'group_by=model' in request.full_url:
                return _Response(USAGE)
            return _Response({**USAGE, 'range': request.full_url.split('range=')[1]})

        service, opener = self.center(handler)
        snap = service.snapshot()
        self.assertEqual(snap['schema_version'], CONTRACT_VERSION)
        self.assertEqual(snap['connection']['state'], 'CONNECTED')
        self.assertEqual(snap['connection']['profiles'], ['ollama-one', 'ollama-duplicate'])
        self.assertEqual(snap['plan'], {'name': 'Pro', 'source': 'user_configured'})
        self.assertEqual(snap['balance']['included']['balance_usd'], 72.5)
        self.assertEqual(set(snap['usage']), {'24h', '7d', '30d'})
        self.assertEqual(snap['model_usage']['group_by'], 'model')
        self.assertEqual(snap['axx_recorded']['source'], 'axx_local_records')
        self.assertTrue(snap['axx_recorded']['estimate'])
        self.assertEqual(snap['axx_recorded']['ledger']['spent_usd'], 0.25)
        self.assertFalse(snap['external']['available'])
        self.assertEqual(snap['models']['connected_count'], 2)
        self.assertFalse(snap['sync']['stale'])
        # Only one account group is queried even though two profiles share the credential.
        self.assertEqual(len(opener.calls), 5)
        self.assertTrue(all(c['url'].startswith('https://ollama.com/api/') for c in opener.calls))
        self.assertTrue(all(c['method'] == 'GET' for c in opener.calls))
        self.assertTrue(all(c['authorization'] == 'Bearer secret-ollama-key-never-returned' for c in opener.calls))
        dumped = json.dumps(snap, ensure_ascii=False)
        self.assertNotIn('secret-ollama-key-never-returned', dumped)
        # Shared 60s cache: no second network burst.
        service.snapshot()
        self.assertEqual(len(opener.calls), 5)
        self.assertTrue(service.snapshot()['sync']['cached'])

    def test_429_honors_retry_after_and_keeps_last_valid_snapshot(self):
        state = {'fail': False}

        def handler(request, timeout):
            if state['fail']:
                raise urllib.error.HTTPError(request.full_url, 429, 'Too Many Requests',
                                             {'Retry-After': '120'}, io.BytesIO(b'{}'))
            if request.full_url.endswith('/api/balance'):
                return _Response(BALANCE)
            return _Response(USAGE)

        service, opener = self.center(handler)
        first = service.snapshot()
        self.assertEqual(first['balance']['included']['balance_usd'], 72.5)
        state['fail'] = True
        self.clock[0] += 61
        stale = service.snapshot(refresh=True)
        self.assertTrue(stale['sync']['stale'])
        self.assertEqual(stale['sync']['error']['code'], 'RATE_LIMITED')
        self.assertEqual(stale['sync']['error']['retry_after_seconds'], 120)
        self.assertEqual(stale['balance']['included']['balance_usd'], 72.5)
        self.assertIsNotNone(stale['sync']['retry_at'])
        calls_after_failure = len(opener.calls)
        # While the cooldown is active no retry storm is generated.
        self.clock[0] += 5
        cooled = service.snapshot(refresh=True)
        self.assertEqual(cooled['sync']['error']['code'], 'RATE_LIMITED')
        self.assertEqual(len(opener.calls), calls_after_failure)

    def test_auth_failure_is_explicit_and_never_returns_zero_balance(self):
        def handler(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 401, 'Unauthorized', {}, io.BytesIO(b'{}'))

        service, opener = self.center(handler)
        snap = service.snapshot()
        self.assertEqual(snap['sync']['error']['code'], 'AUTH_FAILED')
        self.assertIsNone(snap['balance'])
        self.assertIsNone(snap['external']['usage_usd'])

    def test_unconfigured_or_missing_credential_does_not_call_network(self):
        self.config['providers'] = []
        service, opener = self.center(lambda *_: _Response(BALANCE))
        snap = service.snapshot()
        self.assertEqual(snap['connection']['state'], 'NOT_CONFIGURED')
        self.assertEqual(opener.calls, [])
        self.config['providers'] = [{'name': 'no-key', 'kind': 'ollama_cloud',
                                     'base_url': 'https://ollama.com/v1', 'model': 'glm-5.3',
                                     'enabled': True, 'api_key_env': 'AXX_API_MISSING_TEST'}]
        os.environ.pop('AXX_API_UNITY_OLLAMA_TEST', None)
        snap2 = service.snapshot()
        self.assertIn(snap2['connection']['state'], ('CREDENTIAL_UNAVAILABLE', 'NOT_CONFIGURED'))
        self.assertEqual(opener.calls, [])


from pathlib import Path


if __name__ == '__main__':
    unittest.main()
