"""Focused X03 + X04 + X05 tests: OpenEvolve MAP-Elites, AutoResearch/Rigor stats, real evaluators, crash recovery, ResourceGovernor, and HTTP API."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.agents.evaluation_statistics import evaluate_paired_rigor
from backend.agents.genesis_evolution_orchestrator import GenesisEvolutionOrchestrator


class X03X04X05EvolutionCenterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / 'evo.db'
        self.evo = GenesisEvolutionOrchestrator(self.db_path)

    def tearDown(self):
        self.evo.close()
        self.tmp.cleanup()

    def test_x04_rigor_single_sample_inconclusive_and_paired_improvement_kept(self):
        one = evaluate_paired_rigor([0.5], [0.95])
        self.assertEqual(one['verdict'], 'INCONCLUSIVE')
        self.assertFalse(one['auto_promoted'])

        better = evaluate_paired_rigor([0.50, 0.52, 0.48, 0.51, 0.49], [0.80, 0.82, 0.79, 0.81, 0.80])
        self.assertEqual(better['verdict'], 'KEEP_CANDIDATE')
        self.assertGreater(better['ci_low'], 0.2)

        worse = evaluate_paired_rigor([0.80, 0.82, 0.79, 0.81, 0.80], [0.40, 0.41, 0.39, 0.42, 0.40])
        self.assertEqual(worse['verdict'], 'REJECT')

    def test_x03_x07_magic_pen_real_experiment_rejects_inferior_keeps_improved_and_hash_bounds_promotion(self):
        exp = self.evo.create_experiment(
            title='Magic Pen Gear Recipe Optimization',
            scope='project:machinery',
            evaluator_id='magic_pen_gear_recipe',
            target_allowlist=['spatial.recipes.gear'],
            baseline_params={'teeth': 8, 'radius': 0.6, 'bore': 0.18, 'thickness': 0.16, 'material_key': 'steel_machined'},
            validation_cases=[{'target_teeth': 14, 'max_tris': 4000}],
            holdout_cases=[
                {'target_teeth': 14, 'max_tris': 4000},
                {'target_teeth': 15, 'max_tris': 4000},
                {'target_teeth': 13, 'max_tris': 4000},
                {'target_teeth': 14, 'max_tris': 4000},
            ],
            seed=7,
        )
        run = self.evo.evaluate_candidates(
            exp['experiment_id'],
            [
                # Inferior/invalid candidate (bore exceeds radius * 0.7) -> REJECT
                {'kind': 'declarative_params', 'params': {'teeth': 14, 'radius': 0.6, 'bore': 0.55, 'thickness': 0.16}},
                # Improved candidate matching target teeth -> KEEP_CANDIDATE
                {'kind': 'declarative_params', 'params': {'teeth': 14, 'radius': 0.6, 'bore': 0.18, 'thickness': 0.16, 'material_key': 'steel_machined'}},
                # Arbitrary code proposal -> BLOCKED / REVIEW_REQUIRED
                {'kind': 'code_patch', 'params': {'diff': '--- a/x.py\n+++ b/x.py'}},
            ],
        )
        self.assertFalse(run['auto_promoted'])
        verdicts = [r['verdict'] for r in run['results']]
        self.assertEqual(verdicts, ['REJECT', 'KEEP_CANDIDATE', 'BLOCKED'])

        # MAP-Elites archive contains valid candidate
        archive = self.evo.get_map_elites_archive(exp['experiment_id'])
        self.assertGreaterEqual(len(archive), 1)

        # Model self-promotion rejected; hash drift rejected; explicit owner approval succeeds
        kept = self.evo.get_experiment(exp['experiment_id'])['candidates'][1]
        with self.assertRaisesRegex(PermissionError, 'MODEL_CANNOT_SELF_PROMOTE'):
            self.evo.decide_promotion(
                exp['experiment_id'], kept['candidate_id'], verdict='PROMOTED',
                expected_candidate_sha256=kept['content_sha256'],
                expected_evaluator_sha256=exp['evaluator_sha256'],
                reviewer_id='model', approval_ref='app-1',
            )
        with self.assertRaisesRegex(PermissionError, 'PROMOTION_HASH_DRIFT'):
            self.evo.decide_promotion(
                exp['experiment_id'], kept['candidate_id'], verdict='PROMOTED',
                expected_candidate_sha256='0' * 64,
                expected_evaluator_sha256=exp['evaluator_sha256'],
                reviewer_id='owner-luigi', approval_ref='app-1',
            )
        prom = self.evo.decide_promotion(
            exp['experiment_id'], kept['candidate_id'], verdict='PROMOTED',
            expected_candidate_sha256=kept['content_sha256'],
            expected_evaluator_sha256=exp['evaluator_sha256'],
            reviewer_id='owner-luigi', approval_ref='app-owner-1', reason='Verified on holdout',
        )
        self.assertEqual(prom['verdict'], 'PROMOTED')

    def test_x08_diagram_and_planner_real_evaluators_security_and_restart_recovery(self):
        # Forbidden security target blocked
        with self.assertRaisesRegex(PermissionError, 'FORBIDDEN_EVOLUTION_TARGET'):
            self.evo.create_experiment(
                title='Bad', scope='default', evaluator_id='diagram_layout_params',
                target_allowlist=['guardian.admission'], baseline_params={},
                validation_cases=[{'node_count': 6}], holdout_cases=[{'node_count': 6}],
            )

        # Real Diagram Studio evaluator
        diag_exp = self.evo.create_experiment(
            title='Diagram Layout Compactness', scope='project:diagrams',
            evaluator_id='diagram_layout_params', target_allowlist=['spatial.diagram.layout'],
            baseline_params={'snap_grid': 0.04, 'algorithm': 'grid'},
            validation_cases=[{'node_count': 10}],
            holdout_cases=[{'node_count': 10}, {'node_count': 12}, {'node_count': 14}],
        )
        diag_run = self.evo.evaluate_candidates(
            diag_exp['experiment_id'],
            [{'kind': 'declarative_params', 'params': {'snap_grid': 0.02, 'algorithm': 'layered'}}],
        )
        self.assertEqual(diag_run['results'][0]['verdict'], 'KEEP_CANDIDATE')

        # Real Operational Planner evaluator
        plan_exp = self.evo.create_experiment(
            title='Planner Threshold Policy', scope='project:omnis',
            evaluator_id='planner_decision_policy', target_allowlist=['agents.anticipation.threshold'],
            baseline_params={'min_utility': 0.90, 'profile': 'Copiloto'},
            validation_cases=[{'signals': [], 'expected_kinds': []}],
            holdout_cases=[
                {'signals': [{'kind': 'recover_project', 'utility': 0.72}, {'kind': 'anticipate_error', 'utility': 0.2}], 'expected_kinds': ['recover_project']},
                {'signals': [{'kind': 'review_agent', 'utility': 0.75}, {'kind': 'avoid_conflict', 'utility': 0.3}], 'expected_kinds': ['review_agent']},
                {'signals': [{'kind': 'continue_mission', 'utility': 0.78}], 'expected_kinds': ['continue_mission']},
            ],
        )
        plan_run = self.evo.evaluate_candidates(
            plan_exp['experiment_id'],
            [{'kind': 'declarative_params', 'params': {'min_utility': 0.65, 'profile': 'Copiloto'}}],
        )
        self.assertEqual(plan_run['results'][0]['verdict'], 'KEEP_CANDIDATE')

        # ResourceGovernor spend gate ($0 default) + crash/restart recovery
        with self.assertRaisesRegex(PermissionError, 'SPEND_AUTHORIZATION_REQUIRED'):
            self.evo.reserve_budget(diag_exp['experiment_id'], estimated_usd=0.50)

        self.evo._conn.execute("UPDATE gen_experiments SET status='EVALUATING' WHERE experiment_id=?", (diag_exp['experiment_id'],))
        self.evo._conn.commit()
        self.evo.close()
        self.evo = GenesisEvolutionOrchestrator(self.db_path)
        rec = self.evo.reconcile_on_restart()
        self.assertIn(diag_exp['experiment_id'], rec['reconciled_experiments'])
        self.assertEqual(rec['redispatched_unknown'], 0)
        self.assertEqual(self.evo.get_experiment(diag_exp['experiment_id'])['status'], 'PAUSED')


if __name__ == '__main__':
    unittest.main()
