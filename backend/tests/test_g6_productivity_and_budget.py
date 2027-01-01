"""G6 productivity, dictation post-processing, and D-017 four-tier budget mode tests."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from backend.inference.budget import BudgetError, InferenceCostGate
from backend.inference.router import profile_id
from backend.spend_budget import budget_mode_for, set_budget_mode


def _paid_provider(**extra) -> dict:
    p = {
        'name': 'paid-g6',
        'base_url': 'https://paid.example/v1',
        'model': 'fixture-model',
        'protocol': 'openai',
        'route_kind': 'direct',
        'api_key_env': 'G6_KEY',
        'enabled': True,
        'billing_allowed': True,
        'free_confirmed': False,
        'cost_evidence': 'paid',
        'daily_attempt_limit': 100,
        'capabilities': ['text'],
        'max_output_tokens': 64,
    }
    p.update(extra)
    return p


def _tight_policy(p: dict, *, limit_usd: float = 0.001) -> dict:
    return {
        'version': 1,
        'max_autonomous_concurrency': 1,
        'scopes': {
            'global': {'limit_usd': limit_usd, 'human_reserve_usd': 0.0},
            'daily': {'limit_usd': limit_usd},
            'provider:' + p['name']: {'limit_usd': limit_usd},
        },
        'providers': {
            p['name']: {
                'profile_id': profile_id(p),
                'rates': {k: 1.0 for k in ('input', 'output', 'cache_read', 'cache_write')},
                'price_source': 'https://paid.example/pricing',
                'expires_at': time.time() + 3600,
                'max_input_tokens': 4096,
                'max_output_tokens': 64,
            },
        },
    }


class G6ProductivityAndBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / 'budget.db'
        self.req = {'messages': [{'role': 'user', 'content': 'hello'}], 'max_tokens': 64}

    def test_four_budget_modes_enforced_in_inference_cost_gate(self) -> None:
        paid = _paid_provider()
        pol = _tight_policy(paid, limit_usd=0.0001)
        gate = InferenceCostGate(self.db_path, pol)
        self.addCleanup(gate.close)

        # 1. fixed_budget rejects when daily/global cap would be exceeded.
        with self.assertRaises(BudgetError):
            gate.reserve('r-fixed', {**paid, 'budget_mode': 'fixed_budget'}, self.req, {'priority': 'human', 'subsystem': 'chat'})

        # 2. free_only blocks metered providers cleanly even with zero usage.
        with self.assertRaises(BudgetError):
            gate.reserve('r-free-paid', {**paid, 'budget_mode': 'free_only'}, self.req, {'priority': 'human', 'subsystem': 'chat'})
        free_local = {
            'name': 'local-ollama',
            'base_url': 'http://127.0.0.1:11434/v1',
            'model': 'qwen3:4b',
            'protocol': 'ollama',
            'kind': 'ollama',
            'route_kind': 'direct',
            'cost_evidence': 'direct_local',
            'free_confirmed': True,
            'billing_allowed': False,
        }
        self.assertIsNone(gate.reserve('r-free-local', {**free_local, 'budget_mode': 'free_only'}, self.req, {'priority': 'human', 'subsystem': 'chat'}))

        # 3. subscription allows @codex / codex protocol without API billing, blocks unconfirmed paid API.
        with self.assertRaises(BudgetError):
            gate.reserve('r-sub-paid', {**paid, 'budget_mode': 'subscription'}, self.req, {'priority': 'human', 'subsystem': 'chat'})
        codex = {'name': '@codex', 'protocol': 'codex', 'budget_mode': 'subscription'}
        self.assertIsNone(gate.reserve('r-sub-codex', codex, self.req, {'priority': 'human', 'subsystem': 'chat'}))
        self.assertEqual(budget_mode_for(codex), 'subscription')

        # 4. pay_as_you_go without the owner's grant keeps the local cap (fail-safe, not an error mode).
        with self.assertRaises(BudgetError):
            gate.reserve('r-payg-ungranted', {**paid, 'budget_mode': 'pay_as_you_go'}, self.req, {'priority': 'human', 'subsystem': 'chat'})
        self.assertEqual(budget_mode_for({**paid, 'budget_mode': 'pay_as_you_go'}), 'fixed_budget')
        # A grant issued for another credential revision is stale.
        stale = {**paid, 'credential_revision': 1}
        set_budget_mode(stale, 'pay_as_you_go', authorize_uncapped=True)
        with self.assertRaises(BudgetError):
            gate.reserve('r-payg-stale', {**stale, 'credential_revision': 2}, self.req, {'priority': 'human', 'subsystem': 'chat'})

        # 5. With the grant, pay_as_you_go bypasses the fixed USD ceiling while still reserving and settling actual spend.
        granted = dict(paid)
        set_budget_mode(granted, 'pay_as_you_go', authorize_uncapped=True)
        self.assertEqual(budget_mode_for(granted), 'pay_as_you_go')
        self.assertFalse(granted['uncapped_authorization']['auto_purchase_credits'])
        res = gate.reserve('r-payg', granted, self.req, {'priority': 'human', 'subsystem': 'chat'})
        self.assertIsNotNone(res)
        self.assertEqual(res['local_cap'], 'none_owner_authorized')
        # Re-saving without a new authorization keeps a valid grant; any other mode drops it.
        set_budget_mode(granted, 'pay_as_you_go')
        self.assertIn('uncapped_authorization', granted)
        set_budget_mode(granted, 'fixed_budget')
        self.assertNotIn('uncapped_authorization', granted)
        with self.assertRaises(ValueError):
            set_budget_mode(granted, 'unlimited')
        receipt = gate.settle(res, {'ok': True, 'usage': {'input_tokens': 10, 'output_tokens': 5}})
        self.assertEqual(receipt['state'], 'settled')
        self.assertGreater(receipt['accounted_usd'], 0)

    def test_dictation_post_processing_profiles_preserve_literal_and_code_and_clean_conversation(self) -> None:
        script = Path(__file__).resolve().parents[2] / '1.AXX' / 'scripts' / 'dictation-engine.js'
        js = f"""
const assert = require('node:assert/strict');
const {{ processText, settings }} = require({json.dumps(str(script))});

assert.equal(processText('  foo_bar ( ) ; ', settings({{ profile: 'code' }})), '  foo_bar ( ) ; ');
assert.equal(processText('texto   literal , ya', settings({{ profile: 'literal' }})), 'texto   literal , ya');

const tech = processText('usar   axx   para api , ahora .', settings({{
  profile: 'technical',
  dictionary: [['api', 'API']],
}}));
assert.equal(tech, 'usar axx para API, ahora.');

const conv = processText('hola   equipo .  todo listo !', settings({{
  profile: 'conversation',
}}));
assert.equal(conv, 'Hola equipo. Todo listo!');
console.log('DICTATION_POST_OK');
"""
        proc = subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True)
        self.assertIn('DICTATION_POST_OK', proc.stdout)


if __name__ == '__main__':
    unittest.main()
