"""Real SQLite reservations, independent connections, restart and routing tests."""
import copy
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from backend.inference.budget import InferenceCostGate, BudgetError
from backend.inference.adapter import InferenceAdapter
from backend.inference.router import profile_id


def provider():
    return {'name': 'paid-fixture', 'base_url': 'https://paid.example/v1', 'model': 'fixture-model',
        'protocol': 'openai', 'route_kind': 'direct', 'api_key_env': 'BUDGET_FIXTURE_KEY',
        'enabled': True, 'billing_allowed': True, 'free_confirmed': False, 'cost_evidence': 'paid',
        'daily_attempt_limit': 100, 'capabilities': ['text'], 'max_output_tokens': 64}


def policy(p):
    return {'version': 1, 'max_autonomous_concurrency': 1,
        'scopes': {'global': {'limit_usd': 1, 'human_reserve_usd': .01}, 'daily': {'limit_usd': 1},
            'provider:' + p['name']: {'limit_usd': 1}},
        'providers': {p['name']: {'profile_id': profile_id(p), 'rates': {k: 1 for k in ('input', 'output', 'cache_read', 'cache_write')},
            'price_source': 'https://paid.example/pricing', 'expires_at': time.time() + 3600,
            'max_input_tokens': 4096, 'max_output_tokens': 64}}}


class InferenceBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'state.db'; self.p = provider(); self.policy = policy(self.p)
        self.gate = InferenceCostGate(self.path, self.policy); self.addCleanup(self.gate.close)
        self.request = {'messages': [{'role': 'user', 'content': 'hi'}], 'max_tokens': 64}

    def reserve(self, key, priority='autonomous'):
        return self.gate.reserve(key, self.p, self.request, {'priority': priority, 'subsystem': 'fixture'})

    def test_uncertain_delivery_retains_money_and_owner_across_restart_but_preserves_human_capacity(self):
        reservation = self.reserve('lost'); self.gate.delivered(reservation)
        receipt = self.gate.settle(reservation, {'ok': False, 'upstream_attempted': True})
        self.assertEqual(receipt['state'], 'uncertain')
        self.assertGreater(receipt['accounted_usd'], 0)
        self.gate.close(); self.gate = InferenceCostGate(self.path, self.policy)
        with self.assertRaises(BudgetError): self.reserve('autonomous-again')
        self.assertIsNotNone(self.reserve('human', priority='human'))
        with self.assertRaises(BudgetError): self.reserve('lost', priority='human')

    def test_known_usage_settles_existing_cost_ledger_and_pre_dispatch_failure_releases(self):
        reservation = self.reserve('known')
        receipt = self.gate.settle(reservation, {'ok': True, 'usage': {'input_tokens': 3, 'output_tokens': 2}})
        self.assertEqual(receipt['state'], 'settled'); self.assertEqual(receipt['accounted_usd'], .000005)
        with self.gate.governor._connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM cost_ledger').fetchone()[0], 1)
        blocked = self.reserve('not-delivered')
        self.assertEqual(self.gate.settle(blocked, {'ok': False, 'upstream_attempted': False})['accounted_usd'], 0)
        self.assertIsNotNone(self.reserve('next'))

    def test_provider_usage_counts_each_reservation_once_and_labels_uncertain_amounts(self):
        known = self.reserve('known', priority='human')
        self.gate.settle(known, {'ok': True, 'usage': {'input_tokens': 3, 'output_tokens': 2}})
        unknown = self.reserve('unknown', priority='human')
        self.gate.delivered(unknown)
        self.gate.settle(unknown, {'ok': False, 'upstream_attempted': True})
        released = self.reserve('released', priority='human')
        self.gate.settle(released, {'ok': False, 'upstream_attempted': False})
        data = self.gate.snapshot()['provider_usage']
        self.assertEqual(data['coverage'], 'budgeted_inference_router_only')
        self.assertIsNone(data['account_balance'])
        row, = data['windows']['day']['providers']
        self.assertEqual((row['requests'], row['settled_requests'], row['released_requests']), (3, 1, 1))
        self.assertEqual((row['reported_input_tokens'], row['reported_output_tokens']), (3, 2))
        self.assertEqual(row['estimated_cost_usd'], .000005)
        self.assertEqual(row['held_or_uncertain_usd'], unknown['reserved_micro_usd'] / 1000000)
        with self.gate.governor._connect() as db, db:
            db.execute("UPDATE inference_cost_reservations SET created_at_ms=? WHERE request_id='known'", (int(time.time() * 1000) - 2 * 86400000,))
        updated = self.gate.provider_usage()['windows']
        self.assertEqual(updated['day']['providers'][0]['reported_input_tokens'], 0)
        self.assertEqual(updated['week']['providers'][0]['reported_input_tokens'], 3)

    def test_concurrent_connections_cannot_overspend(self):
        self.gate.close(); self.policy['scopes']['global'] = {'limit_usd': .0015}
        self.gate = InferenceCostGate(self.path, self.policy)
        def attempt(index):
            try: self.reserve('parallel-' + str(index), priority='human'); return True
            except BudgetError: return False
        with ThreadPoolExecutor(8) as pool: admitted = list(pool.map(attempt, range(8)))
        self.assertEqual(sum(admitted), 1)

    def test_expiry_changed_identity_and_unbounded_images_do_not_dispatch(self):
        for changed in (dict(self.p, model='different'), dict(self.p, credential_revision=2)):
            with self.assertRaises(BudgetError): self.gate.reserve('changed', changed, self.request, {})
        with self.assertRaises(BudgetError):
            self.gate.reserve('image', self.p, dict(self.request, messages=[{'role': 'user', 'content': [{'type': 'image_url'}]}]), {})
        self.policy['providers'][self.p['name']]['expires_at'] = time.time() - 1
        expired = InferenceCostGate(self.path, self.policy); self.addCleanup(expired.close)
        with self.assertRaises(BudgetError): expired.reserve('expired', self.p, self.request, {})

    def test_common_adapter_bounds_attempts_and_reconciles_actual_usage(self):
        config = {'allow_paid': False, 'max_attempts': 3, 'providers': [self.p], 'inference_budgets': self.policy}
        adapter = InferenceAdapter(config, self.path); self.addCleanup(adapter.close)
        observed = []
        def transport(p, body, timeout):
            observed.append(p['name'])
            return {'model': p['model'], 'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 2}}
        adapter.router.transport = transport
        request = {'request_id': 'paid-once', 'provider_name': self.p['name'], 'model': self.p['model'],
            'messages': self.request['messages'], 'generation': {'max_tokens': 64}}
        with patch.dict(os.environ, {'BUDGET_FIXTURE_KEY': 'fixture'}):
            result = adapter.route(request, budget_context={'priority': 'human', 'subsystem': 'acceptance'})
            self.assertTrue(result['ok'], result)
            self.assertEqual(result['budget']['state'], 'settled')
            duplicate = adapter.route(request, budget_context={'priority': 'human'})
        self.assertFalse(duplicate['ok']); self.assertEqual(observed, [self.p['name']])

    def test_adapter_pre_dispatch_rejection_releases_nested_error_accounting(self):
        config = {'allow_paid': False, 'providers': [self.p], 'inference_budgets': self.policy}
        adapter = InferenceAdapter(config, self.path); self.addCleanup(adapter.close)
        request = {'request_id': 'invalid-before-dispatch', 'provider_name': self.p['name'], 'model': self.p['model'],
            'messages': self.request['messages'], 'generation': {'max_tokens': 64}, 'deadline_ms': -1}
        result = adapter.route(request)
        self.assertFalse(result['ok']); self.assertFalse(result['error']['upstream_attempted'])
        self.assertEqual(result['budget']['state'], 'released')
        self.assertEqual(result['budget']['accounted_usd'], 0)

    def test_terminal_auth_rejection_retains_estimate_and_never_retries(self):
        from backend.inference.router import UpstreamError
        adapter = InferenceAdapter({'allow_paid': False, 'providers': [self.p], 'inference_budgets': self.policy}, self.path)
        self.addCleanup(adapter.close)
        calls = []
        def reject(*args, **kwargs):
            calls.append(1); raise UpstreamError(401, message='Controlled authentication rejection')
        adapter.router.transport = reject
        request = {'request_id': 'rejected-once', 'provider_name': self.p['name'], 'model': self.p['model'],
            'messages': self.request['messages'], 'generation': {'max_tokens': 64}}
        with patch.dict(os.environ, {'BUDGET_FIXTURE_KEY': 'fixture'}): result = adapter.route(request)
        self.assertFalse(result['ok']); self.assertEqual(result['error']['upstream_http_status'], 401)
        self.assertEqual(result['budget']['state'], 'rejected')
        self.assertGreater(result['budget']['accounted_usd'], 0)
        self.assertIsNotNone(self.reserve('new-authorized-request'))
        self.assertFalse(adapter.route(request)['ok']); self.assertEqual(calls, [1])


if __name__ == '__main__': unittest.main()
