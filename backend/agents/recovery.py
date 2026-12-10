"""Crash Reconciliation and Unknown-Effect Recovery Service (PR-17 / ORCH-02).

Enforces Invariants:
- I-03 / ORCH-02: Any side-effecting tool call that was in-flight ('dispatched') when a crash occurred
  transitions to 'unknown' and emits 'run.unknown' + 'approval.requested'. It is NEVER re-executed automatically.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Any

from backend.agents.events import EventHub, ID_RE, RuntimeEventValidationError
from backend.agents.task_graph import TaskGraphEngine


class MultiAgentRecoveryService:
    """Reconciles interrupted multi-agent runs after a crash and publishes audit events to EventHub."""

    def __init__(self, task_graph: TaskGraphEngine, event_hub: EventHub):
        self.task_graph = task_graph
        self.event_hub = event_hub

    def _shares_event_journal(self) -> bool:
        graph_db = self.task_graph.db_path
        return graph_db != ':memory:' and Path(graph_db).resolve() == Path(self.event_hub.db_path).resolve()

    def _stage_unknown_events(self, db: sqlite3.Connection, run: sqlite3.Row, tasks: list[sqlite3.Row]) -> None:
        unknown_tasks = [task['task_id'] for task in tasks]
        operation = {}
        if len(tasks) == 1:
            operation['task_id'] = tasks[0]['task_id']
            operation_id = tasks[0]['operation_id']
            if isinstance(operation_id, str) and ID_RE.fullmatch(operation_id):
                operation['operation_id'] = operation_id
        scope = {'conversation_id': run['conversation_id'], 'run_id': run['run_id'], 'agent_id': run['agent_id']}
        self.event_hub.enqueue_outbox(
            db, **scope, **operation, event_type='run.unknown',
            payload={'unknown_tasks': unknown_tasks, 'auto_retry_blocked': True},
        )
        self.event_hub.enqueue_outbox(
            db, **scope, **operation, event_type='approval.requested',
            payload={'unknown_tasks': unknown_tasks, 'reason': 'reconcile_unknown_side_effect'},
        )

    def reconcile_on_startup(self) -> dict[str, Any]:
        """Record recovery for admitted runs while preserving ambiguous effects after revocation."""
        if not self._shares_event_journal():
            raise ValueError('Startup recovery events require a shared context and task journal')

        def stage_admitted_run(db, run, tasks):
            if not run['conversation_id']:
                return
            try:
                self.event_hub.require_run_context(run['conversation_id'], run['run_id'], transaction=db)
            except RuntimeEventValidationError:
                # A revoked or unbound run may retain an uncertain effect without publishing its context.
                return
            self._stage_unknown_events(db, run, tasks)

        return self.task_graph.reconcile_after_crash(_stage_unknown=stage_admitted_run)

    def reconcile_interrupted_run(
        self,
        *,
        run_id: str,
        conversation_id: str,
        lead_agent_id: str,
        require_context: bool = False,
    ) -> dict[str, Any]:
        if require_context:
            if not self._shares_event_journal():
                raise ValueError('Scoped recovery requires a shared context and task journal')

            def validate_context(db):
                owner = db.execute('SELECT conversation_id, agent_id FROM task_graph_runs WHERE run_id=?',
                                   (run_id,)).fetchone()
                if owner is None or tuple(owner) != (conversation_id, lead_agent_id):
                    raise PermissionError('Run does not belong to this conversation and lead Act')
                self.event_hub.require_run_context(conversation_id, run_id, transaction=db)

            summary = self.task_graph.reconcile_after_crash(
                run_id, _validate_context=validate_context, _stage_unknown=self._stage_unknown_events,
            )
            if summary['reconciled_unknown']:
                self.event_hub.flush_outbox(conversation_id=conversation_id)
            return summary

        summary = self.task_graph.reconcile_after_crash(run_id)
        unknown_tasks = summary.get('reconciled_unknown', [])
        if unknown_tasks:
            self.event_hub.publish_event(
                conversation_id=conversation_id,
                run_id=run_id,
                agent_id=lead_agent_id,
                event_type='run.unknown',
                payload={
                    'unknown_tasks': unknown_tasks,
                    'auto_retry_blocked': True,
                },
            )
            self.event_hub.publish_event(
                conversation_id=conversation_id,
                run_id=run_id,
                agent_id=lead_agent_id,
                event_type='approval.requested',
                payload={
                    'reason': 'reconcile_unknown_side_effect',
                    'unknown_tasks': unknown_tasks,
                },
            )
        return summary
