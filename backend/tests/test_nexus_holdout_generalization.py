"""Independent Holdout Generalization & Runtime Authority Audit Suite (Unit M1-COGNITIVE-MATURITY)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ.setdefault('NO_PROXY', '127.0.0.1,localhost')
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.actions.executor import ActionExecutor
from backend.agents.http_api import EvolutionHttpRuntime
from backend.commands import CommandService


class NexusHoldoutGeneralizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.work = Path(self.tmp.name)
        self.executor = ActionExecutor(self.work / 'holdout.db', workspace_root=self.work)
        self.commands = CommandService(self.executor)
        self.rt = EvolutionHttpRuntime(
            self.work / 'holdout.db',
            storage_dir=self.work / 'evo',
            action_executor=self.executor,
            command_service=self.commands,
        )
        self.rt.nexus.competitive.allowed_roots = [self.work, self.rt.base_dir]

    def tearDown(self) -> None:
        self.rt.close()
        self.commands.close()
        self.executor.close()
        self.tmp.cleanup()

    def test_unseen_holdout_natural_phrasing_without_module_selection(self) -> None:
        """Holdout cases written without fixture keywords still resolve multi-tool capabilities via semantic ranker."""
        ledger = self.work / 'q1_vendors.csv'
        ledger.write_text('item,amount,currency\nHosting,180,USD\nCDN,70,USD\n', encoding='utf-8')
        sheet_out = self.work / 'holdout_vendors.xlsx'

        # Unseen semantic phrasing: "analyze vendor costs, export spreadsheet, protect backup"
        res = self.rt.nexus.execute(
            instruction='Please analyze recent vendor costs, export a clean spreadsheet, and protect a rollback backup.',
            conversation_id='holdout-semantic-1',
            mode='command',
            confirm_sensitive=True,
            context_refs={
                'allowed_roots': [str(self.work)],
                'data.reconcile': {'csv_path': str(ledger), 'expected_total': 250.0, 'currency': 'USD'},
                'doc.studio': {'output_path': str(sheet_out), 'kind': 'xlsx', 'title': 'Vendor Audit', 'rows': [['Item', 'Amount'], ['Hosting', 180], ['CDN', 70]]},
            },
        )
        self.assertEqual(res['status'], 'completed')
        fams = {v['family'] for v in res['step_results'].values()}
        self.assertIn('data.reconcile', fams)
        self.assertIn('doc.studio', fams)
        self.assertIn('time_machine.snapshot', fams)
        self.assertTrue(sheet_out.exists())

    def test_goal_revision_preserves_verified_prefix_and_blocks_duplicate_writes(self) -> None:
        csv_path = self.work / 'spend.csv'
        csv_path.write_text('item,amount,currency\nNode,100,USD\n', encoding='utf-8')
        doc_path = self.work / 'rev_doc.md'

        first = self.rt.nexus.execute(
            instruction='Concilia gastos csv y prepara informe markdown',
            conversation_id='conv-rev-1',
            mode='mission',
            confirm_sensitive=True,
            context_refs={
                'allowed_roots': [str(self.work)],
                'data.reconcile': {'csv_path': str(csv_path), 'expected_total': 100.0, 'currency': 'USD'},
                'doc.studio': {'output_path': str(doc_path), 'kind': 'md', 'title': 'Initial Doc'},
            },
        )
        self.assertEqual(first['status'], 'completed')
        pid = first['plan_id']

        # Goal changes mid-flight: user now adds a Time Machine backup without re-running doc.studio or data.reconcile!
        revised = self.rt.nexus.revise_plan(
            plan_id=pid,
            new_instruction='Concilia gastos csv, prepara informe markdown y guarda snapshot time machine',
            context_refs={'allowed_roots': [str(self.work)]},
        )
        self.assertEqual(revised['revision'], 2)
        self.assertIn('data.reconcile', revised['preserved_verified_families'])
        self.assertIn('doc.studio', revised['preserved_verified_families'])

        re_exec = self.rt.nexus.execute(
            plan_id=pid,
            confirm_sensitive=True,
            context_refs={
                'allowed_roots': [str(self.work)],
                'time_machine.snapshot': {'target_path': str(doc_path)},
            },
        )
        self.assertEqual(re_exec['status'], 'completed')
        skipped = [v for v in re_exec['step_results'].values() if v.get('skipped_preserved_prefix')]
        self.assertEqual(len(skipped), 2)

    def test_mid_flight_revocation_and_untrusted_model_tool_injection_rejection(self) -> None:
        # 1. Model planner callback tries to inject unregistered privileged tool -> filtered cleanly
        plan = self.rt.nexus.plan(
            instruction='Busca estado runtime',
            conversation_id='conv-inj-1',
            mode='command',
            hints={
                'planner_callback': lambda _inst, _caps: {
                    'families': ['shell.exec_unrestricted', 'digital_twin.inspect'],
                },
            },
        )
        fams = [s['family'] for s in plan['steps']]
        self.assertNotIn('shell.exec_unrestricted', fams)
        self.assertEqual(fams, ['digital_twin.inspect'])

        # 2. Plan revocation prevents execution before dispatch
        self.rt.nexus.revoke_plan(plan['plan_id'], reason='user_cancelled')
        stopped = self.rt.nexus.execute(plan_id=plan['plan_id'], confirm_sensitive=True)
        self.assertEqual(stopped['status'], 'revoked')
        self.assertEqual(stopped['dispatched_operations'], 0)

    def test_command_service_authority_dispatch_sha256(self) -> None:
        target = self.work / 'sample_payload.txt'
        target.write_bytes(b'axx-nexus-authoritative-dispatch')
        expected_sha = hashlib.sha256(b'axx-nexus-authoritative-dispatch').hexdigest()

        paused = self.rt.nexus.execute(
            instruction='Verifica archivo local via CommandService',
            conversation_id='conv-cmd-auth',
            mode='command',
            hints={'required_families': ['command:axx.file.sha256']},
            context_refs={
                'command:axx.file.sha256': {
                    'inputs': {'path': str(target)},
                },
            },
        )
        self.assertEqual(paused['status'], 'waiting_approval')

        res = self.rt.nexus.execute(
            plan_id=paused['plan_id'],
            confirm_sensitive=True,
            context_refs={
                'command:axx.file.sha256': {
                    'inputs': {'path': str(target)},
                    'approved': True,
                },
            },
        )
        self.assertEqual(res['status'], 'completed')
        cmd_step = next(v for v in res['step_results'].values() if v['family'] == 'command:axx.file.sha256')
        self.assertTrue(cmd_step['dispatched'])
        self.assertTrue(cmd_step['verified'])
        self.assertEqual(cmd_step['data']['output']['files'][0]['sha256'], expected_sha)

    def test_projection_rejects_proxy_cloud_tags_and_unconfirmed_locality(self) -> None:
        base = dict(name='Ollama', model='qwen3:4b', base_url='http://127.0.0.1:11434/v1',
                    enabled=True, free_confirmed=True, route_kind='direct', cost_evidence='direct_local')
        providers = [
            dict(base, kind='ollama', route_kind='proxy'),
            dict(base, model='gemma4:cloud'),
            dict(base, model='model:7b-cloud'),
            dict(base, kind='ollama_cloud'),
            dict(base, kind='local', base_url='https://localhost.example/v1'),
            dict(base, base_url='https://example.org/127.0.0.1'),
            dict(base, cost_evidence='unknown', subscription_active=True),
            dict(base, cost_evidence='paid', billing_allowed=True),
        ]
        for profile in ('balanced', 'economic', 'local', 'max_capability'):
            self.assertEqual(self.rt.nexus.select_authorized_route(providers, profile=profile)['fallback_chain'], [])
        self.assertIsNone(self.rt.nexus.select_authorized_route(providers, profile='local', allow_paid=True)['selected'])
        self.assertIsNone(self.rt.nexus.select_authorized_route(providers, allow_paid='false')['selected'])
        self.assertEqual(self.rt.nexus.select_authorized_route([base])['selected']['kind'], 'custom')

    def test_planning_context_cannot_grant_billing(self) -> None:
        plan = self.rt.nexus.plan(
            instruction='Search indexed project decisions cleanly',
            conversation_id='billing-context', mode='query',
            context_refs={'allowed_roots': [str(self.work)], 'budget_profile': 'max_capability',
                          'providers_config': {'allow_paid': True, 'providers': [
                              dict(name='paid', model='model', base_url='https://api.example.org',
                                   enabled=True, billing_allowed=True, cost_evidence='paid')]}})
        self.assertIsNone(plan['model_route']['selected'])

    def test_model_router_profile_fallback_and_strategy_selection(self) -> None:
        providers = [
            {'name': 'Local GGUF', 'kind': 'local', 'model': 'qwen2.5-7b', 'base_url': 'http://127.0.0.1:8080/v1', 'enabled': True, 'free_confirmed': True, 'route_kind': 'direct', 'cost_evidence': 'direct_local'},
            {'name': 'Ollama local', 'kind': 'ollama', 'model': 'qwen3:4b', 'base_url': 'http://127.0.0.1:11434/v1', 'enabled': True, 'free_confirmed': True, 'route_kind': 'direct', 'cost_evidence': 'direct_local'},
            {'name': 'Claude API', 'kind': 'claude', 'model': 'claude-sonnet', 'base_url': 'https://api.anthropic.com', 'enabled': True, 'billing_allowed': True},
            {'name': 'ChatGPT API', 'kind': 'chatgpt', 'model': 'gpt-5', 'base_url': 'https://api.openai.com', 'enabled': True, 'billing_allowed': True},
        ]
        local_only = self.rt.nexus.select_authorized_route(providers, profile='local', allow_paid=True)
        self.assertEqual(local_only['selected']['kind'], 'ollama')
        self.assertTrue(all(x['is_local'] for x in local_only['fallback_chain']))

        max_cap = self.rt.nexus.select_authorized_route(providers, profile='max_capability', allow_paid=True)
        self.assertEqual(max_cap['selected']['kind'], 'claude')
        self.assertEqual([x['kind'] for x in max_cap['fallback_chain']], ['claude', 'chatgpt', 'ollama', 'local'])

        plan = self.rt.nexus.plan(
            instruction='Search indexed project decisions cleanly',
            conversation_id='conv-router-1',
            mode='query',
            context_refs={'allowed_roots': [str(self.work)], 'providers_config': {'providers': providers, 'allow_paid': False}, 'budget_profile': 'economic'},
        )
        self.assertEqual(plan['reasoning_strategy'], 'model_router_cognitive')
        self.assertEqual(plan['model_route']['selected']['kind'], 'ollama')


if __name__ == '__main__':
    unittest.main()
