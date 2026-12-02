"""Comprehensive tests for Project Infinity: Engineering Supervisor, 15-step failover,
parallel worktree conflict prevention, 4-level continuity, derived views, and HTTP routes.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from backend.agents.engineering_supervisor import EngineeringSupervisor
from backend.agents.http_api import EvolutionHTTP, EvolutionHttpRuntime


class _MockHandler:
    def __init__(self, rt):
        self.server = type('Srv', (), {'evolution_runtime': rt})()
        self.path = ''
        self.status = None
        self.payload = None

    def _send_json(self, status, payload):
        self.status = status
        self.payload = payload


class ProjectInfinityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = self.root / 'infinity.db'
        self.ws = self.root / 'ws'
        self.ws.mkdir()

    def test_mandatory_15_step_failover_and_offline_recovery(self):
        sup = EngineeringSupervisor(self.db)
        sup.register_agent('codex', 'codex_cli', 'AVAILABLE', version='0.160.0')
        sup.register_agent('antigravity', 'antigravity_cli', 'AVAILABLE', version='1.5.20')
        self.assertEqual(sup.continuity_level()['level'], 1)

        # 1-3. Codex starts controlled task, saves objective & checkpoint with confirmed prefix
        reqs = [
            {'id': 'req-a', 'path': 'part_a.py', 'required_symbols': ['alpha']},
            {'id': 'req-b', 'path': 'part_b.py', 'required_symbols': ['beta']},
        ]
        sup.create_task('inf-1', 'Deliver part_a and part_b', reqs, worktree_path=str(self.ws), branch_name='codex/inf-1')
        t = sup.assign_task('inf-1', 'codex')
        self.assertEqual(t['fencing_token'], 1)

        (self.ws / 'part_a.py').write_text('def alpha():\n    return 1\n', encoding='utf-8')
        sha_a = hashlib.sha256((self.ws / 'part_a.py').read_bytes()).hexdigest()
        sup.save_checkpoint(
            'inf-1',
            confirmed_artifacts={'part_a.py': sha_a},
            unknown_operations=[{'op': 'uncertain-op-0', 'state': 'unknown'}],
            evidence_entry={'step': 'codex_prefix_done'},
        )

        # 4-7. Simulate Codex QUOTA_EXHAUSTED -> Supervisor reconciles lease -> Antigravity recovers
        # Refuses failover if prior owner hasn't stopped
        with self.assertRaises(RuntimeError):
            sup.failover_task('inf-1', failure_state='QUOTA_EXHAUSTED', target_agent='antigravity',
                              workspace=self.ws, base_sha='bbc977d', diff_sha256=sha_a,
                              remaining_requirements=['req-b'], prior_process_stopped=False)

        fo = sup.failover_task(
            'inf-1',
            failure_state='QUOTA_EXHAUSTED',
            target_agent='antigravity',
            workspace=self.ws,
            base_sha='bbc977d',
            diff_sha256=sha_a,
            remaining_requirements=['req-b'],
            prior_process_stopped=True,
        )
        self.assertEqual(fo['task']['assigned_agent'], 'antigravity')
        self.assertEqual(fo['task']['fencing_token'], 2)
        self.assertEqual(fo['handoff']['unknown_operations_preserved'], 1)
        self.assertEqual(sup.continuity_level()['level'], 2)

        # 8-9. Antigravity completes ONLY pending suffix (part_b.py), leaving part_a.py untouched
        (self.ws / 'part_b.py').write_text('def beta():\n    return 2\n', encoding='utf-8')
        ver = sup.verify_and_complete_task('inf-1', self.ws)
        self.assertTrue(ver['verified'])
        self.assertEqual(ver['task']['state'], 'completed')
        self.assertEqual(hashlib.sha256((self.ws / 'part_a.py').read_bytes()).hexdigest(), sha_a)

        # 10-11. Both agents offline -> Level 4 Offline Deterministic continues local work
        sup.set_agent_state('antigravity', 'OFFLINE')
        c4 = sup.continuity_level(api_available=False)
        self.assertEqual(c4['level'], 4)
        self.assertEqual(c4['mode'], 'LEVEL_4_OFFLINE_DETERMINISTIC')
        self.assertTrue(c4['deterministic_operations_active'])

        # 12-15. Restart Supervisor -> recover state -> zero replayed effects -> export all 8 views
        sup.close()
        sup2 = EngineeringSupervisor(self.db)
        self.addCleanup(sup2.close)
        recovered = sup2.get_task('inf-1')
        self.assertEqual(recovered['state'], 'completed')
        self.assertTrue(recovered['verified'])
        with self.assertRaises(ValueError):
            sup2.assign_task('inf-1', 'codex')  # completed cannot be replayed

        views = sup2.export_shared_views(self.root / 'views')
        expected_views = {
            'PROJECT-STATE.json', 'REQUIREMENTS.json', 'TASK-QUEUE.json', 'AGENT-STATUS.json',
            'CHECKPOINT.json', 'VERIFIED-RESULTS.json', 'HANDOFF.md', 'NEXT-ACTIONS.md',
        }
        self.assertEqual(set(views.keys()), expected_views)
        for p in views.values():
            self.assertTrue(Path(p).is_file())

    def test_parallel_worktree_conflict_and_cancelled_task_protection(self):
        sup = EngineeringSupervisor(self.db)
        self.addCleanup(sup.close)
        sup.register_agent('codex', 'codex_cli', 'AVAILABLE')
        sup.register_agent('antigravity', 'antigravity_cli', 'AVAILABLE')

        sup.create_task('p1', 'Task 1', [], worktree_path='C:/wt/shared')
        sup.create_task('p2', 'Task 2 same worktree', [], worktree_path='C:/wt/shared')
        sup.create_task('p3', 'Task 3 isolated worktree', [], worktree_path='C:/wt/isolated')

        sup.assign_task('p1', 'codex')
        # Same worktree MUST be blocked
        with self.assertRaises(RuntimeError):
            sup.assign_task('p2', 'antigravity')
        # Independent worktree runs safely in parallel!
        t3 = sup.assign_task('p3', 'antigravity')
        self.assertEqual(t3['state'], 'running')

        # Cancelled task cannot be resumed
        sup.control_task('p2', 'cancel')
        with self.assertRaises(ValueError):
            sup.control_task('p2', 'resume')

    def test_supervisor_http_routes_and_incident_repair(self):
        rt = EvolutionHttpRuntime(self.root / 'state.db', storage_dir=self.root / 'evo3')
        self.addCleanup(rt.close)
        h = _MockHandler(rt)
        api = EvolutionHTTP(h)

        self.assertTrue(api.get('/axx-api/agents/v1/supervisor/status'))
        self.assertEqual(h.status, 200)
        self.assertIn('continuity', h.payload)

        self.assertTrue(api.post('/axx-api/agents/v1/supervisor/tasks/create', {
            'task_id': 'http-t1', 'objective': 'Verify live HTTP supervisor', 'requirements': [],
        }))
        self.assertEqual(h.status, 200)
        self.assertEqual(h.payload['task']['task_id'], 'http-t1')

        inc = rt.supervisor.record_incident(
            source='watchdog',
            severity='high',
            recoverable=True,
            summary='Detected transient backend timeout',
            evidence={'port': 61891},
            target_files=['backend/agents/engineering_supervisor.py'],
        )
        self.assertIsNotNone(inc['repair_task_id'])
        self.assertTrue(str(inc['proposal_id']).startswith('sdev-'))


if __name__ == '__main__':
    unittest.main()
