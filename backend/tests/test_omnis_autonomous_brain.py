"""Tests for Autopilot, General Forgotten Work, Mutable Handoff, Evolution, and Self-Development."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from backend.agents.autopilot import AutopilotEngine
from backend.agents.evolution_engine import EvolutionEngine
from backend.agents.forgotten_work import audit_forgotten_work
from backend.agents.mutable_handoff import MutableHandoffCoordinator
from backend.agents.self_development import SelfDevelopmentPipeline


class OmnisAutonomousBrainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / 'omnis.db'

    def test_autopilot_lifecycle_stall_budget_and_cancel_invariants(self):
        ap = AutopilotEngine(self.db, poll_interval_s=0.1)
        self.addCleanup(ap.close)

        ap.create_mission('m1', 'Complete widget', [{'id': 'r1'}], priority=90, budget_usd=0.10, authorizations=['write_file'], stall_threshold=2)
        ap.create_mission('m2', 'Cancelled task', [{'id': 'r2'}], priority=100)
        ap.cancel_mission('m2')

        # Cancelled mission cannot be resumed and is skipped by scheduler
        with self.assertRaises(ValueError):
            ap.resume_mission('m2')

        # Human busy pauses autonomous ticks
        ap.set_human_busy(True)
        self.assertEqual(ap.step_once()['reason'], 'human_priority')
        ap.set_human_busy(False)

        # Missing authorization pauses mission instead of bypassing
        r_block = ap.step_once(
            planner=lambda m, o: {'id': 'a1', 'required_authorization': 'shell_exec', 'estimated_cost_usd': 0.01},
        )
        self.assertEqual(r_block['state'], 'paused')
        self.assertEqual(r_block['blocked_authorization'], 'shell_exec')

        ap.resume_mission('m1')
        # Execute authorized step and verify completion + learning callback
        learned = []
        done = False

        def exec_fn(m, a):
            nonlocal done
            done = True
            return {'progressed': True, 'cost_usd': 0.02}

        res = ap.step_once(
            planner=lambda m, o: {'id': 'a2', 'required_authorization': 'write_file', 'estimated_cost_usd': 0.02},
            executor=exec_fn,
            verifier=lambda m: {'goal_verified': done},
            learner=lambda m, v: learned.append(m['mission_id']),
        )
        self.assertEqual(res['state'], 'completed')
        self.assertEqual(learned, ['m1'])

        # Stall detection prevents infinite loops
        ap.create_mission('m3', 'Stuck mission', [{'id': 'r3'}], stall_threshold=2)
        ap.step_once(planner=lambda m, o: None)
        r_stall = ap.step_once(planner=lambda m, o: None)
        self.assertEqual(r_stall['state'], 'stalled')

    def test_forgotten_work_detects_stubs_disconnected_and_prefix_drift_without_todo_spam(self):
        ws = self.root / 'proj'
        ws.mkdir()
        (ws / 'prefix.txt').write_text('confirmed-v1', encoding='utf-8')
        prefix_sha = hashlib.sha256((ws / 'prefix.txt').read_bytes()).hexdigest()
        (ws / 'feature.py').write_text(
            '# TODO: maybe refactor someday\n'
            'def real_fn():\n    return 42\n'
            'def half_done():\n    raise NotImplementedError()\n',
            encoding='utf-8',
        )
        (ws / 'app.py').write_text('print("no wiring yet")\n', encoding='utf-8')

        report = audit_forgotten_work(
            ws,
            [
                {'id': 'req-1', 'path': 'feature.py', 'required_symbols': ['real_fn', 'missing_fn'], 'must_be_referenced_in': 'app.py'},
                {'id': 'req-2', 'kind': 'test_required', 'test_path': 'test_feature.py'},
            ],
            confirmed_artifacts={'prefix.txt': prefix_sha},
            model_auditor=lambda reqs, found: [{'kind': 'semantic_gap', 'requirement_id': 'req-1', 'evidence': 'Edge case hypothesis'}],
        )
        kinds = {f['kind'] for f in report['verified_findings']}
        self.assertIn('partial_implementation', kinds)
        self.assertIn('missing_symbol', kinds)
        self.assertIn('disconnected_symbol', kinds)
        self.assertIn('missing_tests', kinds)
        self.assertEqual(report['todo_comments_converted_to_obligations'], 0)
        self.assertEqual(report['hypotheses'][0]['classification'], 'hypothesis')
        self.assertTrue(report['hypotheses'][0]['pending_review'])

        # Corrupt confirmed prefix -> critical finding
        (ws / 'prefix.txt').write_text('tampered', encoding='utf-8')
        report2 = audit_forgotten_work(ws, [], confirmed_artifacts={'prefix.txt': prefix_sha})
        self.assertEqual(report2['verified_findings'][0]['kind'], 'protected_file_regression')

    def test_mutable_handoff_leases_fencing_and_prefix_protection(self):
        ws = self.root / 'wt'
        ws.mkdir()
        (ws / 'deliverable_a.txt').write_text('done-by-codex', encoding='utf-8')
        sha_a = hashlib.sha256((ws / 'deliverable_a.txt').read_bytes()).hexdigest()

        coord = MutableHandoffCoordinator(self.db)
        self.addCleanup(coord.close)
        lease = coord.acquire_lease('worktree:axx-omnis', 'codex')
        self.assertEqual(lease['fencing_token'], 1)

        # Cannot transfer while codex still holds active lease
        with self.assertRaises(RuntimeError):
            coord.transfer_ownership(
                resource_id='worktree:axx-omnis',
                from_agent='codex',
                to_agent='antigravity',
                workspace=ws,
                base_sha='e3bd828',
                diff_sha256='abc',
                confirmed_artifacts={'deliverable_a.txt': sha_a},
                remaining_requirements=['req-b'],
                budget_remaining_usd=0.45,
                unknown_operations=[{'op': 'omnis-handoff-paid-0', 'state': 'unknown'}],
            )

        coord.release_lease('worktree:axx-omnis', 'codex', lease['fencing_token'])
        handoff = coord.transfer_ownership(
            resource_id='worktree:axx-omnis',
            from_agent='codex',
            to_agent='antigravity',
            workspace=ws,
            base_sha='e3bd828',
            diff_sha256='abc',
            confirmed_artifacts={'deliverable_a.txt': sha_a},
            remaining_requirements=['req-b'],
            budget_remaining_usd=0.45,
            unknown_operations=[{'op': 'omnis-handoff-paid-0', 'state': 'unknown'}],
        )
        self.assertEqual(handoff['fencing_token'], 2)
        self.assertEqual(handoff['unknown_operations_preserved'], 1)
        self.assertFalse(coord.verify_fencing_token('worktree:axx-omnis', 'codex', 1))
        self.assertTrue(coord.verify_fencing_token('worktree:axx-omnis', 'antigravity', 2))
        ack = coord.confirm_receipt(handoff['handoff_id'], 'antigravity', 2)
        self.assertEqual(ack['status'], 'accepted')

    def test_evolution_champion_challenger_security_and_quarantine(self):
        evo = EvolutionEngine(self.db)
        self.addCleanup(evo.close)

        evo.collect_experience(agent_source='claude', task_domain='uia_recovery', outcome='failed', procedure={'step': 'old'}, latency_ms=900, verified=True, failure_signature='stale_hwnd')
        evo.collect_experience(agent_source='claude', task_domain='uia_recovery', outcome='succeeded', procedure={'step': 'rebind_and_retry_read'}, latency_ms=250, verified=True)
        self.assertEqual(evo.failure_intelligence('uia_recovery')[0]['failure_signature'], 'stale_hwnd')

        # Reject security-weakening candidates
        with self.assertRaises(ValueError):
            evo.generate_candidate(task_domain='uia_recovery', procedure={'bypass_verifier': True}, applicability={'os': 'win'})

        cand = evo.generate_candidate(task_domain='uia_recovery', procedure={'step': 'rebind_and_retry_read'}, applicability={'os': 'win'})
        # Holdout < 3 rejected
        with self.assertRaises(ValueError):
            evo.evaluate_champion_challenger(cand['strategy_id'], [{'id': 1}, {'id': 2}], lambda p, c: {'passed': True})

        ev = evo.evaluate_champion_challenger(cand['strategy_id'], [{'id': 1}, {'id': 2}, {'id': 3}], lambda p, c: {'passed': True})
        self.assertEqual(ev['stage'], 'shadow')
        evo.advance_stage(cand['strategy_id'], 'canary')
        with self.assertRaises(ValueError):
            evo.advance_stage(cand['strategy_id'], 'promoted', authorized=False)
        promoted = evo.advance_stage(cand['strategy_id'], 'promoted', authorized=True)
        self.assertEqual(promoted['stage'], 'promoted')

        # Trigger automatic quarantine on live failures
        evo.record_live_outcome(cand['strategy_id'], succeeded=False)
        evo.record_live_outcome(cand['strategy_id'], succeeded=False)
        q = evo.record_live_outcome(cand['strategy_id'], succeeded=False)
        self.assertEqual(q['stage'], 'quarantined')

    def test_self_development_blocks_security_files_and_produces_update_candidate(self):
        sd = SelfDevelopmentPipeline(self.db)
        self.addCleanup(sd.close)

        with self.assertRaises(ValueError):
            sd.create_proposal(incident_id='inc-1', diagnosis='bad', spec={}, target_files=['backend/inference/vault.py'])

        prop = sd.create_proposal(
            incident_id='inc-perf-1',
            diagnosis='High P95 in Sentinel cold worker',
            spec={'goal': 'Reuse resident UIA worker'},
            target_files=['backend/actions/uia_resident_pool.py'],
            assigned_agent='claude-architect',
        )
        self.assertEqual(prop['stage'], 'proposed')
        cand = sd.record_verification_and_audit(
            prop['proposal_id'],
            test_receipt={'passed': True, 'tests': 12},
            audit_receipt={'approved': True, 'reviewer': 'independent-guardian'},
        )
        self.assertEqual(cand['stage'], 'update_candidate')


if __name__ == '__main__':
    unittest.main()
