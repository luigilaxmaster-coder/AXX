"""Incremento 06 integration tests: Evolution 2.0 (120 episodes), Forgotten Work 2.0, and live EvolutionHttpRuntime OMNIS API."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.agents.evolution_engine import EvolutionEngine
from backend.agents.forgotten_work import audit_forgotten_work
from backend.agents.http_api import EvolutionHTTP, EvolutionHttpRuntime


class _CaptureHandler:
    def __init__(self, rt):
        self.server = type('Srv', (), {'evolution_runtime': rt})()
        self.path = ''
        self.status = None
        self.payload = None

    def _send_json(self, status, payload):
        self.status = status
        self.payload = payload


class Increment06IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_general_evaluation_rejects_ties_and_missing_categories(self):
        evo = EvolutionEngine(self.root / 'rigor.db')
        self.addCleanup(evo.close)
        champ = evo.generate_candidate(task_domain='research', procedure={'mode': 'a'}, applicability={})
        candidate = evo.generate_candidate(task_domain='research', procedure={'mode': 'b'}, applicability={},
                                           parent_champion_id=champ['strategy_id'])
        cases = [{'id': i, 'category': 'negative' if i < 10 else 'ood' if i < 20 else 'in_distribution'}
                 for i in range(100)]
        result = evo.evaluate_champion_challenger(candidate['strategy_id'], cases, lambda p, c: {'passed': True},
            champion_id=champ['strategy_id'], eval_tier='general_promotion')
        self.assertFalse(result['general_promotion_eligible'])
        self.assertEqual(result['paired_sign_test_p'], 1.0)
        absent = [{'id': i, 'category': 'in_distribution'} for i in range(100)]
        insufficient = evo.evaluate_champion_challenger(candidate['strategy_id'], absent,
            lambda p, c: {'passed': p['mode'] == 'b'}, champion_id=champ['strategy_id'], eval_tier='general_promotion')
        self.assertFalse(insufficient['general_promotion_eligible'])
        self.assertIsNone(insufficient['negative_pass_rate'])
        self.assertIsNone(insufficient['ood_pass_rate'])
        duplicate = list(cases)
        duplicate[-1] = duplicate[0]
        with self.assertRaisesRegex(ValueError, 'distinct'):
            evo.evaluate_champion_challenger(candidate['strategy_id'], duplicate, lambda p, c: {'passed': True},
                                            champion_id=champ['strategy_id'], eval_tier='general_promotion')

    def test_evolution_2_0_blocks_general_promotion_on_3_of_3_and_passes_on_120_episodes(self):
        evo = EvolutionEngine(self.root / 'evo.db')
        self.addCleanup(evo.close)

        champ = evo.generate_candidate(task_domain='desktop_recovery', procedure={'mode': 'legacy'}, applicability={})
        cand = evo.generate_candidate(
            task_domain='desktop_recovery',
            procedure={'mode': 'rebind_resident'},
            applicability={},
            parent_champion_id=champ['strategy_id'],
        )

        # 3/3 pilot smoke cannot promote as general strategy
        smoke = evo.evaluate_champion_challenger(
            cand['strategy_id'],
            [{'id': i} for i in range(3)],
            lambda p, c: {'passed': True},
            eval_tier='pilot_smoke',
        )
        self.assertFalse(smoke['general_promotion_eligible'])
        evo.advance_stage(cand['strategy_id'], 'canary')
        with self.assertRaises(ValueError):
            evo.advance_stage(cand['strategy_id'], 'promoted', authorized=True, pilot_only=False)

        # 120-episode paired evaluation (80 ID + 20 negative + 20 OOD)
        cand2 = evo.generate_candidate(
            task_domain='desktop_recovery',
            procedure={'mode': 'rebind_resident_v2'},
            applicability={},
            parent_champion_id=champ['strategy_id'],
        )
        episodes = (
            [{'id': i, 'category': 'in_distribution'} for i in range(80)]
            + [{'id': 80 + i, 'category': 'negative'} for i in range(20)]
            + [{'id': 100 + i, 'category': 'ood'} for i in range(20)]
        )

        def evaluator(proc, case):
            is_v2 = proc.get('mode') == 'rebind_resident_v2'
            return {
                'passed': is_v2 or case['id'] < 60,
                'latency_ms': 45.0 if is_v2 else 310.0,
                'cost_usd': 0.0001,
                'safety_violation': False,
                'unexpected_side_effect': False,
            }

        res = evo.evaluate_champion_challenger(
            cand2['strategy_id'],
            episodes,
            evaluator,
            champion_id=champ['strategy_id'],
            eval_tier='general_promotion',
        )
        self.assertTrue(res['general_promotion_eligible'])
        self.assertEqual(res['holdout_cases'], 120)
        self.assertEqual(res['negative_pass_rate'], 1.0)
        self.assertEqual(res['ood_pass_rate'], 1.0)
        self.assertEqual(res['safety_violations'], 0)
        evo.advance_stage(cand2['strategy_id'], 'canary')
        promoted = evo.advance_stage(cand2['strategy_id'], 'promoted', authorized=True, pilot_only=False)
        self.assertEqual(promoted['stage'], 'promoted')

    def test_forgotten_work_2_0_unwired_route_and_runtime_check(self):
        ws = self.root / 'app'
        ws.mkdir()
        (ws / 'server.py').write_text('ROUTES = ["/v1/status"]\n', encoding='utf-8')
        report = audit_forgotten_work(
            ws,
            [{'id': 'r-route', 'kind': 'route_wired', 'route': '/v1/omnis/overview', 'router_file': 'server.py'}],
            runtime_checks=[lambda root: {'passed': False, 'requirement_id': 'r-rt', 'evidence': 'Widget clock drifted'}],
        )
        kinds = {f['kind'] for f in report['verified_findings']}
        self.assertIn('unwired_route', kinds)
        self.assertIn('runtime_behavior_failure', kinds)

    def test_live_evolution_http_runtime_omnis_routes(self):
        rt = EvolutionHttpRuntime(self.root / 'state.db', storage_dir=self.root / 'evo3')
        self.addCleanup(rt.close)
        h = _CaptureHandler(rt)
        api = EvolutionHTTP(h)

        self.assertTrue(api.get('/axx-api/agents/v1/omnis/overview'))
        self.assertEqual(h.status, 200)
        self.assertIn('autopilot', h.payload)
        self.assertIn('evolution', h.payload)
        self.assertEqual(h.payload['activity_state'], 'idle')

        self.assertTrue(api.post('/axx-api/agents/v1/omnis/autopilot/missions/create', {
            'mission_id': 'rt-m1', 'objective': 'Verify live HTTP autopilot', 'requirements': [{'id': 'q1'}],
        }))
        self.assertEqual(h.status, 200)
        self.assertEqual(h.payload['mission']['mission_id'], 'rt-m1')

        self.assertTrue(api.get('/axx-api/agents/v1/omnis/autopilot/missions'))
        self.assertEqual(len(h.payload['missions']), 1)

        self.assertTrue(api.post('/axx-api/agents/v1/omnis/evolution/experience', {
            'agent_source': 'antigravity', 'task_domain': 'wiring', 'outcome': 'succeeded',
            'procedure': {'step': 'wired'}, 'latency_ms': 12.0, 'verified': True,
        }))
        self.assertEqual(h.status, 200)

        self.assertTrue(api.get('/axx-api/agents/v1/omnis/evolution/status'))
        self.assertEqual(h.payload['experiences'], 1)

        lease = {'op': 'acquire', 'resource_id': 'doc', 'owner_agent': 'FORGE'}
        api.post('/axx-api/agents/v1/omnis/handoff/lease', lease)
        self.assertEqual(h.status, 200)
        api.post('/axx-api/agents/v1/omnis/handoff/lease', {**lease, 'owner_agent': 'PRISM'})
        self.assertEqual((h.status, h.payload['error']['code']), (409, 'RESOURCE_LEASE_ACTIVE'))


if __name__ == '__main__':
    unittest.main()
