"""G2-CONVERGENCE-GUARDIAN-BUDGET tests: AttentionGuardian foreground gates, persistent Act budget, TierRouter chat, and correlation_id."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.actions.executor import ActionExecutor
from backend.agents.act_inference import ActInferenceError, ActInferenceService
from backend.agents.orchestrator import ApprovalRequiredPendingError
from backend.workspaces.focus_guard import PhysicalFocusProhibitedError
from backend.tests.test_acts_inference import act_spec
from backend.tests.test_evolution3_full_functional_audit import (
    _HttpTestClient,
    _start_bound_server,
    _stop_bound_server,
)


class G2ConvergenceTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.services = _start_bound_server(self.root / 'state.db', self.root)
        self.addCleanup(self._close)
        server, self.chats, _, self.executor, self.commands, self.adapter = self.services
        self.server = server
        self.runtime = server.evolution_runtime
        self.client = _HttpTestClient(server.server_port, server.host_token)
        self.runtime.flags.set_flag('team_chat_v1', True, reason='g2 convergence test')
        self.runtime.flags.set_flag('agent_profiles_v1', True, reason='g2 convergence test')

    def _close(self) -> None:
        if self.services is not None:
            services, self.services = self.services, None
            _stop_bound_server(*services)

    def test_attention_guardian_gates_foreground_for_commands_and_orchestrator(self) -> None:
        self.assertIs(self.commands.focus_guard, self.runtime.focus_guard)
        self.assertIs(self.runtime.orchestrator.focus_guard, self.runtime.focus_guard)

        # 1. CommandService foreground blocked while human is active, zero executor attempt.
        prep = self.client.request('POST', '/axx-api/commands/prepare', {
            'command_id': 'axx.system.telemetry',
            'inputs': {},
            'source': 'text',
            'delivery_mode': 'foreground',
            'correlation_id': 'corr-cmd-fg-1',
        })
        self.assertEqual(prep[0], 200)
        op_id = prep[1]['operation_id']
        self.assertEqual(prep[1].get('correlation_id'), 'corr-cmd-fg-1')

        self.runtime.focus_guard.record_human_activity()
        blocked = self.client.request('POST', '/axx-api/commands/execute', {
            'operation_id': op_id,
            'approved': True,
        })
        self.assertEqual(blocked[0], 200)
        self.assertEqual(blocked[1]['state'], 'failed')
        self.assertEqual(blocked[1]['error']['code'], 'DISPATCH_REJECTED')
        self.assertIn('FOREGROUND_BUSY', blocked[1]['error']['message'])

        # 2. Orchestrator foreground blocked under isolated_only or busy human, allowed when idle + approved.
        self.runtime.registry.create_profile(act_spec(
            'act-fg', 'Foreground', 'Core', 'fixture-local', 'fixture-model',
            workspace={'runtime': 'none', 'foreground_policy': 'isolated_only', 'allowed_roots': [str(self.root)]},
        ))
        self.runtime.registry.grant_permission(
            grant_id='g-fg-cmd', agent_id='act-fg', tool_id='axx.commands',
            resource_pattern='*', operation_kinds=['read'],
        )
        self.runtime.orchestrator.start_run(
            run_id='run-fg-1',
            conversation_id='conv-fg-1',
            lead_agent_id='act-fg',
            goal_spec={'objective': 'fg check'},
            nodes=[{'task_id': 'task-fg-1', 'agent_id': 'act-fg', 'action_spec': {'tool_name': 'system_telemetry', 'inputs': {}}}],
        )
        card = self.runtime.orchestrator.request_task_approval(
            conversation_id='conv-fg-1',
            run_id='run-fg-1',
            task_id='task-fg-1',
            agent_id='act-fg',
            operation_id='op-fg-1',
            tool_name='system_telemetry',
            risk_class='read',
            delivery_mode='foreground',
        )
        self.runtime.orchestrator.resolve_human_approval(operation_id=card['operation_id'], approved=True, actor='user')
        with self.assertRaises(PhysicalFocusProhibitedError):
            self.runtime.orchestrator.dispatch_approved_task(
                'task-fg-1', operation_id='op-fg-1', lease_id='lease-fg-1', delivery_mode='foreground',
            )
        self.assertEqual(self.runtime.task_graph.get_task('task-fg-1')['attempt'], 0)

        # Switch to 'ask' while human is busy -> paused, then idle -> dispatches cleanly with host_input lease!
        profile = self.runtime.registry.get_profile('act-fg')
        self.runtime.registry.update_profile(
            'act-fg',
            {'workspace': {'runtime': 'none', 'foreground_policy': 'ask', 'allowed_roots': [str(self.root)]}},
            expected_revision=profile['revision'],
        )
        self.runtime.orchestrator.start_run(
            run_id='run-fg-2',
            conversation_id='conv-fg-1',
            lead_agent_id='act-fg',
            goal_spec={'objective': 'fg ask'},
            nodes=[{'task_id': 'task-fg-2', 'agent_id': 'act-fg', 'action_spec': {'tool_name': 'system_telemetry', 'inputs': {}}}],
        )
        card2 = self.runtime.orchestrator.request_task_approval(
            conversation_id='conv-fg-1',
            run_id='run-fg-2',
            task_id='task-fg-2',
            agent_id='act-fg',
            operation_id='op-fg-2',
            tool_name='system_telemetry',
            risk_class='read',
            delivery_mode='foreground',
        )
        self.runtime.orchestrator.resolve_human_approval(operation_id=card2['operation_id'], approved=True, actor='user')
        self.runtime.focus_guard.record_human_activity()
        with self.assertRaises(ApprovalRequiredPendingError):
            self.runtime.orchestrator.dispatch_approved_task(
                'task-fg-2', operation_id='op-fg-2', lease_id='lease-fg-2', delivery_mode='foreground',
            )
        self.assertEqual(self.runtime.task_graph.get_task('task-fg-2')['attempt'], 0)

        # Simulate idle human -> succeeds end-to-end.
        self.runtime.focus_guard.last_human_input_ms = -1_000_000
        done = self.runtime.orchestrator.dispatch_approved_task(
            'task-fg-2', operation_id='op-fg-2', lease_id='lease-fg-2', delivery_mode='foreground',
        )
        self.assertEqual(done['state'], 'verifying')
        self.assertEqual(done['attempt'], 1)

    def test_act_budget_persists_in_sqlite_cost_ledger_across_restart(self) -> None:
        self.runtime.registry.create_profile(act_spec(
            'act-budget', 'Budget', 'Core', 'fixture-local', 'fixture-model',
            limits={'max_concurrent_jobs': 1, 'max_cost_usd': 0.50, 'max_steps': 8, 'max_seconds': 60, 'max_retries': 1},
        ))
        self.runtime.acts.begin_execution('act-budget', 'run-b1')
        usage = ActInferenceService.usage_from_result({
            'usage': {'prompt_tokens': 120, 'completion_tokens': 30},
            'budget': {'charged_micro_usd': 600_000},
            'route': {'provider': 'fixture-local', 'configured_model': 'fixture-model'},
        })
        self.assertEqual(usage['input_tokens'], 120)
        self.assertEqual(usage['output_tokens'], 30)
        self.assertAlmostEqual(usage['cost_usd'], 0.60)
        self.runtime.acts.end_execution('act-budget', 'run-b1', **usage)

        # Fresh ActInferenceService with empty RAM _spend_by_act enforces persisted cost_ledger limit.
        restarted_acts = ActInferenceService(self.runtime.registry, self.runtime.event_hub, governor=self.runtime.governor)
        with self.assertRaises(ActInferenceError) as ctx:
            restarted_acts.begin_execution('act-budget', 'run-b2')
        self.assertEqual(ctx.exception.code, 'ACT_BUDGET_EXCEEDED')

    def test_chat_selection_mode_tier_reflex_and_configured_tier_no_silent_fallback(self) -> None:
        # 1. REFLEX tier runs locally with zero remote model calls.
        reflex_resp = self.client.request('POST', '/axx-api/chat', {
            'messages': [{'role': 'user', 'content': 'ping'}],
            'selection_mode': 'tier',
            'tier_override': 'REFLEX',
            'request_id': 'req-tier-reflex-1',
        })
        self.assertEqual(reflex_resp[0], 200)
        self.assertEqual(reflex_resp[1]['axx_router']['cognitive_level'], 'REFLEX')
        self.assertEqual(reflex_resp[1]['axx_router']['model_calls'], 0)
        self.assertFalse(reflex_resp[1]['axx_router']['remote_inference'])

        # 2. Unconfigured tier without enabled provider rejects cleanly (never silent paid fallback).
        missing_resp = self.client.request('POST', '/axx-api/chat', {
            'messages': [{'role': 'user', 'content': 'hello'}],
            'selection_mode': 'tier',
            'tier_override': 'ARCHITECT',
            'request_id': 'req-tier-arch-1',
        })
        self.assertGreaterEqual(missing_resp[0], 400)


if __name__ == '__main__':
    unittest.main()
