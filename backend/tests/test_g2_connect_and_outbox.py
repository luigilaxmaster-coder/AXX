"""Tests for G2-CONNECT-AND-OUTBOX: ConnectHTTP provider=None guards, EventHub outbox/correlation, and durable task_approvals."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from backend.actions.executor import ActionExecutor
from backend.agents.events import EventHub, RuntimeEventValidationError, validate_runtime_event
from backend.agents.http_api import EvolutionHttpRuntime
from backend.agents.orchestrator import ApprovalRequiredPendingError, MultiAgentOrchestrator
from backend.agents.superpowers import IndependentVerifierService
from backend.agents.task_graph import TaskGraphEngine
from backend.commands import CommandService
from backend.connect.http_api import ConnectHTTP


class _FakeHandler:
    def __init__(self, *, connect=None, provider=None, commands=None, request_channel='desktop'):
        self.connect = connect
        self.provider = provider
        self.commands = commands
        self.request_channel = request_channel
        self.server = SimpleNamespace(instance_id='inst-test')
        self.path = '/'
        self.sent = []

    def _send_json(self, code, payload):
        self.sent.append((code, payload))


class _FakeConnectService:
    def __init__(self):
        import sqlite3
        import threading

        self.lock = threading.RLock()
        self.db = sqlite3.connect(':memory:', check_same_thread=False)
        self.db.execute('CREATE TABLE connect_tasks (operation_id TEXT PRIMARY KEY, created_at REAL, result_json TEXT)')

    def _task_projection(self, item):
        return item


class _FakeCommands:
    def operations(self):
        return []


class G2ConnectAndOutboxTests(unittest.TestCase):
    def test_connect_http_handles_none_provider_without_attribute_error(self) -> None:
        handler = _FakeHandler(connect=_FakeConnectService(), provider=None, commands=_FakeCommands())
        api = ConnectHTTP(handler)
        handler.path = '/axx-api/connect/history'
        self.assertTrue(api.get('/axx-api/connect/history'))
        self.assertEqual(handler.sent[-1], (200, {'operations': [], 'tasks': [], 'runs': []}))
        for route in (
            '/axx-api/connect/sessions',
            '/axx-api/connect/usage',
            '/axx-api/connect/subscriptions?provider=codex',
            '/axx-api/connect/subscriptions/setup?provider=codex',
            '/axx-api/connect/run?request_id=req-1',
        ):
            handler.path = route
            with self.assertRaises(ValueError):
                api.get(route.split('?', 1)[0])

    def test_event_hub_transactional_outbox_flushes_causally_and_redacts_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'state.db'
            hub1 = EventHub(db_path)
            task_graph = TaskGraphEngine(db_path, event_hub=hub1)
            task_graph.create_graph(
                run_id='run-outbox-1',
                conversation_id='conv-outbox-1',
                agent_id='axx-lead',
                goal_spec={'objective': 'Outbox atomicity'},
                nodes=[{'task_id': 't1', 'agent_id': 'axx-lead'}],
            )
            with task_graph.lock, task_graph._connect() as db, db:
                db.execute('BEGIN IMMEDIATE')
                task_graph.upsert_approval_in_tx(
                    db,
                    {
                        'operation_id': 'op-outbox-1',
                        'task_id': 't1',
                        'run_id': 'run-outbox-1',
                        'conversation_id': 'conv-outbox-1',
                        'agent_id': 'axx-lead',
                        'tool_name': 'file_artifact_writer',
                        'risk_class': 'write',
                        'status': 'pending',
                        'correlation_id': 'corr-abc-123',
                    },
                )
                hub1.enqueue_outbox(
                    db,
                    conversation_id='conv-outbox-1',
                    run_id='run-outbox-1',
                    agent_id='axx-lead',
                    event_type='operation.prepared',
                    payload={'api_key': 'sk-1234567890abcdef', 'note': 'Bearer secret_token_value_12345'},
                    correlation_id='corr-abc-123',
                    causation_id='cause-root-1',
                    operation_id='op-outbox-1',
                    task_id='t1',
                    channel='mobile',
                )
            hub1.close()
            task_graph.close()

            # Fresh EventHub after simulated crash before flush: replay & flight recorder auto-flush once.
            hub2 = EventHub(db_path)
            try:
                replay = hub2.replay_sse('conv-outbox-1', last_event_id=0)
                self.assertEqual(len(replay['events']), 1)
                ev = replay['events'][0]
                validate_runtime_event(ev)
                self.assertEqual(ev['seq'], 1)
                self.assertEqual(ev['correlation_id'], 'corr-abc-123')
                self.assertEqual(ev['causation_id'], 'cause-root-1')
                self.assertEqual(ev['operation_id'], 'op-outbox-1')
                self.assertEqual(ev['task_id'], 't1')
                self.assertEqual(ev['channel'], 'mobile')
                self.assertEqual(ev['payload']['api_key'], '[REDACTED_SECRET]')
                self.assertIn('[REDACTED_TOKEN]', ev['payload']['note'])

                # Second flush/read never duplicates events.
                self.assertEqual(hub2.flush_outbox(conversation_id='conv-outbox-1'), [])
                trace = hub2.export_flight_recorder('conv-outbox-1', run_id='run-outbox-1')
                self.assertEqual(trace['event_count'], 1)

                with self.assertRaises(RuntimeEventValidationError):
                    validate_runtime_event(dict(ev, unexpected_key='nope'))
            finally:
                hub2.close()

    def test_orchestrator_approvals_survive_restart_and_runtime_wires_command_service(self) -> None:
        from backend.tests.test_acts_inference import act_spec

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        tmp = directory.name
        db_path = Path(tmp) / 'state.db'
        executor = ActionExecutor(db_path)
        commands = CommandService(executor)
        runtime = EvolutionHttpRuntime(db_path, action_executor=executor, command_service=commands)
        self.addCleanup(executor.close)
        self.addCleanup(commands.close)
        self.addCleanup(runtime.close)
        self.assertIs(runtime.task_graph.command_service, commands)
        self.assertIs(runtime.task_graph.event_hub, runtime.event_hub)

        runtime.registry.create_profile(act_spec('act-writer', 'Writer', 'Core', 'ollama', 'qwen3:4b'))
        runtime.task_graph.create_graph(
            run_id='run-restart-1',
            conversation_id='conv-restart-1',
            agent_id='act-writer',
            goal_spec={'objective': 'Durable approvals'},
            nodes=[{'task_id': 'task-r1', 'agent_id': 'act-writer', 'action_spec': {'tool_name': 'system_telemetry', 'inputs': {}}}],
        )
        verifier = IndependentVerifierService(action_executor=executor)
        orch1 = MultiAgentOrchestrator(
            task_graph=runtime.task_graph,
            event_hub=runtime.event_hub,
            verifier=verifier,
            bindings=runtime.bindings,
            command_service=commands,
        )
        card = orch1.request_human_approval(
            conversation_id='conv-restart-1',
            run_id='run-restart-1',
            task_id='task-r1',
            agent_id='act-writer',
            operation_id='op-restart-1',
            tool_name='system_telemetry',
            risk_class='read',
            correlation_id='corr-restart-1',
        )
        self.assertEqual(card['status'], 'pending')
        orch1.resolve_human_approval(operation_id='op-restart-1', approved=True, actor='owner')

        # Simulate orchestrator restart (empty RAM pending_approvals).
        orch2 = MultiAgentOrchestrator(
            task_graph=runtime.task_graph,
            event_hub=runtime.event_hub,
            verifier=verifier,
            bindings=runtime.bindings,
            command_service=commands,
        )
        self.assertEqual(orch2.pending_approvals, {})
        with self.assertRaises(ApprovalRequiredPendingError):
            orch2.request_human_approval(
                conversation_id='conv-restart-1',
                run_id='run-restart-1',
                task_id='task-r1',
                agent_id='act-writer',
                operation_id='op-restart-1',
                tool_name='file_artifact_writer',
                risk_class='write',
            )
        dispatched = orch2.dispatch_approved_tool(
            operation_id='op-restart-1',
            lease_id='lease-restart-1',
            verifier_agent_id='act-verifier',
            execute_fn=lambda: executor.execute_action('system_telemetry', {}, operation_id='op-restart-1'),
        )
        self.assertEqual(dispatched['state'], 'completed')
        events = runtime.event_hub.export_flight_recorder('conv-restart-1')['events']
        self.assertEqual(
            [e['type'] for e in events],
            ['tool.prepared', 'approval.requested', 'approval.resolved', 'tool.dispatched', 'tool.verified'],
        )
        self.assertTrue(all(e.get('correlation_id') == 'corr-restart-1' for e in events))
        self.assertTrue(all(e.get('operation_id') == 'op-restart-1' for e in events))


if __name__ == '__main__':
    unittest.main()
