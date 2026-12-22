"""Tests for operational SYNDICATE provisioning, scoped grants, and 10-team DAGs."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.agents.registry import AgentRegistry
from backend.agents.syndicate import agent_id, authorize_operational_syndicate, provision
from backend.agents.syndicate_catalog import PACKS, TEAMS


class OperationalSyndicateTests(unittest.TestCase):
    def _config(self):
        return {
            'providers': [
                {'name': 'ollama-small', 'kind': 'ollama', 'model': 'llama3.2:1b', 'enabled': True},
                {'name': 'ollama-qwen', 'kind': 'ollama', 'model': 'qwen2.5:latest', 'enabled': True},
                {'name': 'ollama-cloud', 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True},
            ]
        }

    def test_provision_preserves_safe_defaults(self):
        with TemporaryDirectory() as tmp:
            reg = AgentRegistry(Path(tmp) / 'agents.db')
            provision(reg, self._config())
            atlas = reg.get_profile(agent_id('ATLAS'))
            self.assertEqual(atlas['intelligence']['fallback'], 'none')
            self.assertEqual(atlas['permissions']['tool_grant_refs'], [])
            self.assertFalse(atlas['permissions']['delegation_enabled'])
            self.assertEqual(reg.list_permissions(atlas['agent_id']), [])

    def test_authorize_operational_syndicate_configures_12_acts_and_10_team_dags(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'omega_ws'
            root.mkdir()
            reg = AgentRegistry(Path(tmp) / 'agents.db')

            # Personal Act must survive untouched.
            personal = reg.create_profile({
                'schema_version': '1.0',
                'revision': 1,
                'agent_id': 'personal-luna',
                'name': 'Luna',
                'role': 'Personal Helper',
                'description': 'Personal profile',
                'instructions': 'Stay private.',
                'enabled': True,
                'appearance': {'form_id': 1, 'palette_id': 2, 'material_preset': 'obsidian'},
                'intelligence': {'route': 'manual', 'fallback': 'none', 'provider_profile_ref': 'ollama-qwen', 'model_id': 'qwen2.5:latest'},
                'workspace': {'runtime': 'none', 'foreground_policy': 'deny'},
                'memory_scope': 'agent',
                'permissions': {'tool_grant_refs': [], 'delegation_enabled': False},
                'limits': {'max_concurrent_jobs': 1, 'max_retries': 0, 'max_cost_usd': 0.25},
            })

            res = authorize_operational_syndicate(reg, self._config(), root)
            self.assertEqual(res['acts_configured'], len(PACKS))
            self.assertEqual(res['teams_configured'], len(TEAMS))

            # Acts never bind to a model that runs on this computer, even when some are configured.
            for act_summary in res['acts']:
                self.assertEqual(act_summary['model'], 'mimo-v2.6-flash')
                p = reg.get_profile(act_summary['agent_id'])
                self.assertTrue(p['enabled'])
                self.assertEqual(p['intelligence']['fallback'], 'authorized_profiles')
                self.assertEqual(p['workspace']['allowed_roots'], [str(root.resolve())])
                self.assertTrue(p['permissions']['tool_grant_refs'])
                grants = reg.list_permissions(act_summary['agent_id'])
                self.assertGreaterEqual(len(grants), 1)
                # Ensure no broad C:\* or /* grant leaked for filesystem tool.
                for g in grants:
                    if g['tool_id'] in ('axx.computer', 'axx.code'):
                        self.assertTrue(g['resource_pattern'].startswith(str(root.resolve())))

            # Only ATLAS and FLOW enable controlled delegation.
            self.assertTrue(reg.get_profile(agent_id('ATLAS'))['permissions']['delegation_enabled'])
            self.assertTrue(reg.get_profile(agent_id('FLOW'))['permissions']['delegation_enabled'])
            self.assertFalse(reg.get_profile(agent_id('FORGE'))['permissions']['delegation_enabled'])
            self.assertFalse(reg.get_profile(agent_id('SENTINEL'))['permissions']['delegation_enabled'])

            # All 10 teams carry validated acyclic DAG graphs and workspace scope.
            teams = [t for t in reg.list_teams() if t['team_id'].startswith('syndicate-team-')]
            self.assertEqual(len(teams), 10)
            for team in teams:
                self.assertIn('graph', team)
                self.assertEqual(len(team['graph']['nodes']), len(team['members']))
                self.assertGreaterEqual(len(team['graph']['edges']), 1)
                self.assertEqual(team['workspace_scope'], str(root.resolve()))

            # Personal Act preserved untouched.
            reloaded_personal = reg.get_profile('personal-luna')
            self.assertEqual(reloaded_personal['revision'], personal['revision'])
            self.assertEqual(reloaded_personal['permissions']['tool_grant_refs'], [])

            # Persistence across reopen.
            reg2 = AgentRegistry(Path(tmp) / 'agents.db')
            self.assertEqual(len([p for p in reg2.list_profiles() if p['agent_id'].startswith('syndicate-')]), 12)

    def test_no_act_leads_with_an_expensive_model_and_the_cap_uses_real_prices(self):
        from backend.agents.syndicate_catalog import CLOUD_USD_PER_MILLION, PACKS, cloud_cost_usd
        for act, pack in PACKS.items():
            self.assertLessEqual(CLOUD_USD_PER_MILLION[pack['primary']][1], 0.87, act)
            # The fallback also runs on a merely empty reply, so it must be cheap too: Kimi is only for tasks the owner picks it for.
            self.assertLessEqual(CLOUD_USD_PER_MILLION[pack['secondary']][1], 1.20, act)
        self.assertAlmostEqual(cloud_cost_usd('kimi-k2.7-code', 1_000_000, 1_000_000), 4.95)
        self.assertAlmostEqual(cloud_cost_usd('deepseek-v4.1-flash:1214', 0, 1_000_000), 1.20)
        self.assertAlmostEqual(cloud_cost_usd('modelo-nuevo', 0, 1_000_000), 10.0)

    def test_cloud_first_specialist_model_bindings_when_cloud_catalog_available(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'cloud_ws'
            root.mkdir()
            reg = AgentRegistry(Path(tmp) / 'agents.db')
            cfg = {
                'providers': [
                    {'name': 'ollama-local', 'kind': 'ollama', 'model': 'qwen2.5:latest', 'enabled': True},
                    {'name': 'ollama-cloud-primary', 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True},
                ]
            }
            cloud_catalog = list(dict.fromkeys([
                'mimo-v2.6-flash', 'mimo-v2.6-pro', 'deepseek-v4.1-flash',
                'deepseek-v4-pro:0813', 'kimi-k2.7-code', 'kimi-k3.1-pro',
                'glm-5.3-flash', 'glm-5.4', 'minimax-m3.1-flash',
            ]))
            res = authorize_operational_syndicate(reg, cfg, root, cloud_catalog=cloud_catalog)
            by_id = {a['agent_id']: a for a in res['acts']}
            self.assertEqual(by_id[agent_id('ATLAS')]['model'], 'mimo-v2.6-flash')
            self.assertEqual(by_id[agent_id('FORGE')]['model'], 'mimo-v2.6-pro')
            self.assertEqual(by_id[agent_id('PRISM')]['model'], 'glm-5.3-flash')
            self.assertEqual(by_id[agent_id('SENTINEL')]['model'], 'minimax-m3.1-flash')
            self.assertEqual(by_id[agent_id('MUSE')]['model'], 'mimo-v2.6-flash')
            for a in res['acts']:
                self.assertEqual(a['provider'], 'ollama-cloud-primary')

    def test_spaced_provider_name_sanitized_for_profile_ref(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'spaced_ws'
            root.mkdir()
            reg = AgentRegistry(Path(tmp) / 'agents.db')
            cfg = {
                'providers': [
                    {'name': 'axx 11', 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True},
                ]
            }
            res = authorize_operational_syndicate(reg, cfg, root, cloud_catalog=['mimo-v2.6-flash', 'deepseek-v4.1-flash'])
            self.assertEqual(res['acts_configured'], 12)
            self.assertTrue(all(a['provider'] == 'axx-11' for a in res['acts']))


if __name__ == '__main__':
    unittest.main()
