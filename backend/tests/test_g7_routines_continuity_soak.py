"""G7 durable routines, failure/interruption EventHub telemetry, cross-device continuity, and restart soak tests."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from backend.agents.events import EventHub
from backend.agents.orchestrator import MultiAgentOrchestrator
from backend.agents.resource_governor import ResourceGovernor
from backend.agents.routines import AutonomousRoutineService
from backend.agents.superpowers import IndependentVerifierService
from backend.agents.task_graph import TaskGraphEngine
from backend.chat_store import ChatStore
from backend.workspaces.remote_protocol import RemoteScopeEscalationError, RemoteWorkerContinuityService


class G7RoutinesContinuitySoakTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / 'g7_soak.db'

    def test_routine_scheduler_retry_exhaustion_and_crash_recovery_soak(self) -> None:
        now_ms = 1_700_000_000_000
        chats = ChatStore(self.db_path)
        self.addCleanup(chats.close)
        conv_id = chats.mutate('create', {'title': 'G7 Soak'})['id']
        hub = EventHub(self.db_path)
        self.addCleanup(hub.close)
        gov = ResourceGovernor(self.db_path, profile_name='Balanceado')
        self.addCleanup(gov.close)

        attempts = {'r-flaky': 0, 'r-steady': 0}

        def dispatch(routine: dict, run_id: str) -> dict:
            rid = routine['routine_id']
            attempts[rid] = attempts.get(rid, 0) + 1
            if rid == 'r-flaky' and attempts[rid] == 1:
                raise RuntimeError('transient upstream timeout')
            return {'summary': f'{rid} ok ({run_id})'}

        svc = AutonomousRoutineService(
            self.db_path,
            clock=lambda: now_ms,
            dispatcher=dispatch,
            event_hub=hub,
            governor=gov,
        )
        self.addCleanup(svc.close)

        svc.register_routine(
            routine_id='r-steady',
            agent_id='axx-ops',
            conversation_id=conv_id,
            schedule_spec='every:1m',
            requested_capabilities=['read_workspace'],
            enabled=True,
            requires_approval=False,
        )
        svc.register_routine(
            routine_id='r-flaky',
            agent_id='axx-ops',
            conversation_id=conv_id,
            schedule_spec='every:1m',
            requested_capabilities=['read_workspace'],
            enabled=True,
            requires_approval=False,
            max_retries=2,
        )
        svc.register_routine(
            routine_id='r-crash',
            agent_id='axx-ops',
            conversation_id=conv_id,
            schedule_spec='every:5m',
            requested_capabilities=['read_workspace'],
            enabled=True,
            requires_approval=False,
        )

        # Soak 10 minutes across multiple scheduler ticks (1-minute slots).
        for step in range(1, 12):
            now_ms += 60_000
            svc.tick_due_routines(now_ms=now_ms)
            # Duplicate same-timestamp tick must never double-execute same slot.
            dup = svc.tick_due_routines(now_ms=now_ms)
            self.assertEqual(dup, [])

        self.assertGreaterEqual(attempts['r-steady'], 10)
        self.assertGreaterEqual(attempts['r-flaky'], 2)

        # Verify retry failure event & successful completions reached EventHub.
        trace = hub.export_flight_recorder(conv_id)
        kinds = [e['payload'].get('kind') for e in trace['events']]
        self.assertIn('routine', kinds)
        self.assertTrue(any(e['payload'].get('status') == 'retry_pending' for e in trace['events']))

        # Simulate process crash mid-flight on r-crash, then recover cleanly across service restart.
        with svc._connect() as db, db:
            db.execute("UPDATE autonomous_routines SET status='running', enabled=1 WHERE routine_id='r-crash'")
            db.execute(
                "INSERT INTO routine_runs (run_id, routine_id, agent_id, status, started_at_ms) VALUES (?, ?, ?, ?, ?)",
                ('r-crash-inflight', 'r-crash', 'axx-ops', 'running', now_ms),
            )
        svc.close()

        reopened = AutonomousRoutineService(self.db_path, clock=lambda: now_ms + 5000, dispatcher=dispatch, event_hub=hub)
        self.addCleanup(reopened.close)
        summary = reopened.reconcile_on_startup(recover_running=True)
        self.assertEqual(summary['interrupted'], ['r-crash'])
        crashed_state = reopened.get_routine('r-crash')
        self.assertFalse(crashed_state['enabled'])
        self.assertEqual(crashed_state['status'], 'interrupted')

        after_trace = hub.export_flight_recorder(conv_id, run_id='r-crash-inflight')
        self.assertEqual(after_trace['event_count'], 1)
        self.assertEqual(after_trace['events'][0]['type'], 'run.unknown')
        self.assertEqual(after_trace['events'][0]['channel'], 'routine')

    def test_cross_device_continuity_checkpoint_reconcile_and_restart_soak(self) -> None:
        chats = ChatStore(self.db_path)
        self.addCleanup(chats.close)
        conv_id = chats.mutate('create', {'title': 'G7 Continuity'})['id']
        hub = EventHub(self.db_path)
        self.addCleanup(hub.close)
        tg = TaskGraphEngine(self.db_path)
        self.addCleanup(tg.close)
        orch = MultiAgentOrchestrator(task_graph=tg, event_hub=hub, verifier=IndependentVerifierService())

        orch.start_run(
            run_id='run-g7-cont',
            conversation_id=conv_id,
            lead_agent_id='lead',
            goal_spec={'objective': 'Cross-device G7 continuity soak'},
            nodes=[
                {'task_id': 'step-1', 'agent_id': 'dev', 'is_pure': True},
                {'task_id': 'step-2', 'agent_id': 'qa', 'depends_on': ['step-1'], 'is_pure': True},
            ],
        )
        tg.lease_and_start_task('step-1', lease_id='l-1', operation_id='op-1')
        tg.submit_for_verification('step-1', result={'ok': True}, evidence={'verified': True})
        tg.complete_verified_task('step-1', verifier_evidence={'verified': True, 'verifier': 'qa'})

        binding = hub.capture_context(conv_id)
        graph = tg.get_graph('run-g7-cont')
        ckpt = hub.save_checkpoint(
            conv_id,
            event_context=binding,
            checkpoint_id='ckpt-g7-1',
            run_id='run-g7-cont',
            expected_goal_hash=graph['goal_hash'],
            expected_graph_version=graph['graph_version'],
        )
        hub.close()
        tg.close()

        # Reopen fresh instances simulating host restart & mobile companion scope check.
        hub2 = EventHub(self.db_path)
        self.addCleanup(hub2.close)
        tg2 = TaskGraphEngine(self.db_path)
        self.addCleanup(tg2.close)
        proposal = hub2.reconcile_checkpoint(
            conv_id,
            event_context=binding,
            checkpoint_id='ckpt-g7-1',
            expected_checkpoint_sha256=ckpt['checkpoint_sha256'],
        )
        self.assertTrue(proposal['resume_eligible'])
        self.assertFalse(proposal['can_resume_automatically'])
        self.assertEqual(proposal['verified_task_ids'], ['step-1'])
        self.assertEqual(proposal['pending_task_ids'], ['step-2'])
        self.assertEqual(tg2.get_task('step-1')['attempt'], 1)
        self.assertEqual(tg2.get_task('step-2')['attempt'], 0)

        remote = RemoteWorkerContinuityService()
        remote.register_paired_device(
            device_id='mobile-g7',
            device_token='tok-g7-secret',
            granted_scopes=['companion.read'],
        )
        with self.assertRaises(RemoteScopeEscalationError):
            remote.authorize_remote_command(
                device_id='mobile-g7',
                presented_token='tok-g7-secret',
                required_scope='companion.approvals',
                agent_allowed_scopes=['companion.read', 'companion.approvals'],
            )


if __name__ == '__main__':
    unittest.main()
