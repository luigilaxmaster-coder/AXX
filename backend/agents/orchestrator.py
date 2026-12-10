"""Multi-Agent Orchestrator — Lead/Subagent Delegation, Draining Agent Switch & Approval Gate (PR-17 / Gate G11).

Enforces Invariants:
- AGENT-03: Changing a conversation's active agent while a run is active puts the previous binding into
  'draining' mode so the in-flight run finishes under its original agent_id while new turns route to
  the newly bound agent.
- SEC-02 / SEC-04 / E2E-10: Every Handoff v1 enforces scope attenuation, DLP context filtering, and
  prompt-injection sanitization.
- E2E-09: Lead agent coordinates Builder + Independent Verifier with real receipts.
- E2E-14: Sensitive operations pause in 'awaiting_approval', emit 'tool.prepared' + 'approval.requested',
  and only dispatch after explicit human approval ('approval.resolved').
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import threading
from typing import Any
from uuid import uuid4

from backend.actions.execution_contract import resolve_mode
from backend.actions.tools import get_tool
from backend.agents.bindings import ConversationBindingService
from backend.agents.context import canonical, identifier
from backend.agents.events import EventHub
from backend.agents.handoffs import (
    attenuate_handoff_grants,
    filter_dlp_context_items,
    inspect_and_sanitize_untrusted_text,
    validate_handoff,
)
from backend.agents.superpowers import IndependentVerifierService
from backend.agents.task_graph import TaskGraphEngine


class ApprovalRequiredPendingError(PermissionError):
    """Raised when attempting to dispatch a sensitive operation before its approval card is resolved (E2E-14)."""


TASK_APPROVAL_TTL_MS = 300_000  # Match the catalog review window.


class MultiAgentOrchestrator:
    """Coordinates Lead -> Subagent handoffs, EventHub streaming, approval gates, and draining transitions."""

    def __init__(
        self,
        *,
        task_graph: TaskGraphEngine,
        event_hub: EventHub,
        verifier: IndependentVerifierService,
        bindings: ConversationBindingService | None = None,
        context_enabled=None,
        command_service=None,
        act_authority=None,
        feature_flags=None,
        focus_guard=None,
    ):
        self.task_graph = task_graph
        self.event_hub = event_hub
        self.verifier = verifier
        self.bindings = bindings
        self.context_enabled = context_enabled or (lambda: False)
        self.command_service = command_service
        self.act_authority = act_authority
        self.feature_flags = feature_flags
        self.focus_guard = focus_guard
        self.handoffs: dict[str, dict[str, Any]] = {}
        self.pending_approvals: dict[str, dict[str, Any]] = {}
        self._approval_lock = threading.RLock()
        self.active_runs: dict[str, dict[str, Any]] = {}

    def start_run(
        self,
        *,
        run_id: str,
        conversation_id: str,
        lead_agent_id: str,
        nodes: list[dict[str, Any]],
        goal_spec: dict[str, Any] | None = None,
        budget_usd: float = 5.0,
    ) -> dict[str, Any]:
        event_context = self.event_hub.run_context(conversation_id, run_id)
        graph = self.task_graph.create_graph(
            run_id=run_id,
            conversation_id=conversation_id,
            agent_id=lead_agent_id,
            goal_spec=goal_spec or {'objective': 'Multi-agent run'},
            nodes=nodes,
            max_cost_usd=budget_usd,
        )
        self.active_runs[run_id] = {
            'run_id': run_id,
            'conversation_id': conversation_id,
            'bound_agent_id': lead_agent_id,
            'draining': False,
            'status': 'running',
            'graph': graph,
            'event_context': event_context,
        }
        self.event_hub.publish_event(
            conversation_id=conversation_id,
            run_id=run_id,
            agent_id=lead_agent_id,
            event_type='run.started',
            payload={'lead_agent_id': lead_agent_id, 'budget_usd': budget_usd},
            event_context=event_context,
            context_source='act' if self.context_enabled() else None,
        )
        return self.active_runs[run_id]

    def switch_conversation_agent_mid_run(
        self,
        *,
        conversation_id: str,
        active_run_id: str,
        new_agent_id: str,
    ) -> dict[str, Any]:
        """Switch conversation agent mid-run: mark active run as draining under old agent and bind new turns to new_agent_id (AGENT-03)."""
        if active_run_id not in self.active_runs:
            raise LookupError(f'Active run not found: {active_run_id}')
        run_state = self.active_runs[active_run_id]
        old_agent_id = run_state['bound_agent_id']
        run_state['draining'] = True

        binding_result = None
        if self.bindings is not None:
            binding_result = self.bindings.switch_agent(
                conversation_id,
                new_agent_id,
                has_active_run=True,
                actor='user',
            )

        self.event_hub.publish_event(
            conversation_id=conversation_id,
            run_id=active_run_id,
            agent_id=old_agent_id,
            event_type='agent.updated',
            payload={
                'previous_agent_id': old_agent_id,
                'new_agent_id': new_agent_id,
                'draining_run_id': active_run_id,
            },
        )
        return {
            'conversation_id': conversation_id,
            'draining_run_id': active_run_id,
            'in_flight_run_agent_id': old_agent_id,
            'next_turn_agent_id': new_agent_id,
            'draining': True,
            'binding': binding_result,
        }

    def delegate_handoff(
        self,
        *,
        handoff_payload: dict[str, Any],
        parent_grants: list[str],
        context_items: list[dict[str, Any]] | None = None,
        recipient_allowed_classifications: set[str] | None = None,
        untrusted_notes: str = '',
    ) -> dict[str, Any]:
        """Validate Handoff v1, enforce scope attenuation (SEC-02), DLP filtering (E2E-10), and prompt-injection sanitization (SEC-04)."""
        attenuated_grants = attenuate_handoff_grants(
            parent_grants,
            list(handoff_payload.get('tool_grant_refs', [])),
        )
        candidate = dict(handoff_payload, tool_grant_refs=attenuated_grants)

        safe_context = filter_dlp_context_items(
            list(context_items or []),
            recipient_allowed_classifications=recipient_allowed_classifications,
            strict_raise=True,
        )

        injection_report = inspect_and_sanitize_untrusted_text(untrusted_notes)

        validated = validate_handoff(candidate)
        self.handoffs[validated['handoff_id']] = {
            'handoff': validated,
            'safe_context': safe_context,
            'sanitized_notes': injection_report,
        }

        self.event_hub.publish_event(
            conversation_id=validated['conversation_id'],
            run_id=validated['run_id'],
            agent_id=validated['from_agent_id'],
            event_type='handoff.created',
            payload={
                'handoff_id': validated['handoff_id'],
                'to_agent_id': validated['to_agent_id'],
                'task_id': validated['task_id'],
                'injection_detected': injection_report['injection_detected'],
            },
        )
        return self.handoffs[validated['handoff_id']]

    def _task_action_review(self, agent_id, tool_name, inputs, mode, *, command_id=None):
        if self.command_service is None or self.act_authority is None:
            raise ApprovalRequiredPendingError('Task review requires the catalog and the Act registry')
        contract = self.command_service.review_task_action(tool_name, inputs, command_id=command_id)
        authority = self.act_authority.task_action_authority(agent_id, contract, mode)
        fingerprint = sha256(canonical({'catalog': contract, 'authority': authority}).encode('utf-8')).hexdigest()
        return contract, authority, fingerprint

    def request_task_approval(self, *, conversation_id: str, run_id: str, task_id: str,
                              agent_id: str, operation_id: str, tool_name: str, risk_class: str,
                              parameters: dict[str, Any] | None = None,
                              delivery_mode: str | None = None) -> dict[str, Any]:
        """Bind a desktop review to the task stored by the server."""
        if len(identifier(operation_id)) > 128:
            raise ValueError('Operation ID exceeds the ActionExecutor limit')
        node = self.task_graph.get_task(task_id)
        graph = self.task_graph.get_graph(node['run_id'])
        inputs = node['action_spec'].get('inputs', {})
        if (run_id != node['run_id'] or conversation_id != graph['conversation_id']
                or agent_id != node['agent_id'] or tool_name != node['action_spec'].get('tool_name')
                or not isinstance(tool_name, str) or tool_name == 'routine.execute'
                or not isinstance(inputs, dict) or canonical(inputs) != canonical({} if parameters is None else parameters)):
            raise ApprovalRequiredPendingError('Approval must match the task, owner, run and registered action')
        mode = resolve_mode(tool_name, delivery_mode)
        self.event_hub.require_run_context(conversation_id, run_id)
        binding = {'delivery_mode': mode, 'graph_version': node['graph_version'],
                   'expires_at_ms': self.event_hub.clock() + TASK_APPROVAL_TTL_MS}
        if self.feature_flags is not None:
            self.feature_flags.require_enabled_for_new_dispatch('team_chat_v1')
            self.feature_flags.require_enabled_for_new_dispatch('agent_profiles_v1')
        contract, _, fingerprint = self._task_action_review(
            agent_id, tool_name, inputs, mode, command_id=node['action_spec'].get('command_id'),
        )
        risk_class = contract.get('risk', risk_class)
        binding.update(capability_id=contract['id'], capability_version=contract['version'],
                       capability_fingerprint=fingerprint)
        return self.request_human_approval(
            conversation_id=conversation_id, run_id=run_id, task_id=task_id, agent_id=agent_id,
            operation_id=operation_id, tool_name=tool_name, risk_class=risk_class, parameters=inputs,
            _task_binding=binding,
        )

    def _shared_event_journal(self) -> bool:
        return (
            self.task_graph.db_path != ':memory:'
            and Path(self.task_graph.db_path).resolve() == Path(self.event_hub.db_path).resolve()
        )

    def _get_approval_card(self, operation_id: str) -> dict[str, Any] | None:
        card = self.pending_approvals.get(operation_id)
        if card is not None:
            return card
        persisted = self.task_graph.get_approval(operation_id)
        if persisted is not None:
            self.pending_approvals[operation_id] = persisted
        return persisted

    def request_human_approval(
        self,
        *,
        conversation_id: str,
        run_id: str,
        task_id: str,
        agent_id: str,
        operation_id: str,
        tool_name: str,
        risk_class: str,
        parameters: dict[str, Any] | None = None,
        correlation_id: str | None = None,
        _task_binding: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Pause a sensitive tool invocation and emit tool.prepared + approval.requested (E2E-14)."""
        card = {
            'operation_id': operation_id,
            'conversation_id': conversation_id,
            'run_id': run_id,
            'task_id': task_id,
            'agent_id': agent_id,
            'tool_name': tool_name,
            'risk_class': risk_class,
            'parameters': deepcopy(parameters or {}),
            'status': 'pending',
        }
        if correlation_id is not None:
            card['correlation_id'] = correlation_id
        if _task_binding is not None:
            card.update(_task_binding)
        with self._approval_lock:
            previous = self._get_approval_card(operation_id)
            intent_keys = card.keys() - {'status', 'expires_at_ms', 'resolved_by'}
            if previous:
                if any(canonical(previous.get(key)) != canonical(card.get(key)) for key in intent_keys):
                    raise ApprovalRequiredPendingError('Operation already has a different approval')
                return deepcopy(previous)
            review = {'operation_id': operation_id, 'tool_name': tool_name, 'risk_class': risk_class}
            if _task_binding is not None:
                review.update(delivery_mode=card['delivery_mode'], expires_at_ms=card['expires_at_ms'])
            if self._shared_event_journal():
                with self.task_graph.lock, self.task_graph._connect() as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    self.task_graph.upsert_approval_in_tx(db, card)
                    self.event_hub.enqueue_outbox(
                        db,
                        conversation_id=conversation_id, run_id=run_id, agent_id=agent_id,
                        event_type='tool.prepared',
                        payload={'operation_id': operation_id, 'tool_name': tool_name, 'task_id': task_id},
                        correlation_id=correlation_id, operation_id=operation_id, task_id=task_id,
                    )
                    self.event_hub.enqueue_outbox(
                        db,
                        conversation_id=conversation_id, run_id=run_id, agent_id=agent_id,
                        event_type='approval.requested',
                        payload=review,
                        correlation_id=correlation_id, operation_id=operation_id, task_id=task_id,
                    )
                self.event_hub.flush_outbox(conversation_id=conversation_id)
            else:
                self.event_hub.publish_event(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    agent_id=agent_id,
                    event_type='tool.prepared',
                    payload={'operation_id': operation_id, 'tool_name': tool_name, 'task_id': task_id},
                    correlation_id=correlation_id, operation_id=operation_id, task_id=task_id,
                )
                self.event_hub.publish_event(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    agent_id=agent_id,
                    event_type='approval.requested',
                    payload=review,
                    correlation_id=correlation_id, operation_id=operation_id, task_id=task_id,
                )
                with self.task_graph.lock, self.task_graph._connect() as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    self.task_graph.upsert_approval_in_tx(db, card)
            self.pending_approvals[operation_id] = card
            return deepcopy(card)

    def resolve_human_approval(
        self,
        *,
        operation_id: str,
        approved: bool,
        actor: str = 'user',
    ) -> dict[str, Any]:
        with self._approval_lock:
            card = self._get_approval_card(operation_id)
            if not card:
                raise LookupError(f'Pending approval not found: {operation_id}')
            status = 'approved' if approved else 'denied'
            if approved:
                self._check_approval_expiry(card)
            if 'delivery_mode' in card:
                if card['status'] == status:
                    return deepcopy(card)
                if card['status'] == 'denied' and approved:
                    raise ApprovalRequiredPendingError('A denied task approval cannot be reused')
                if not approved and self.task_graph.get_task(card['task_id'])['dispatched']:
                    raise ApprovalRequiredPendingError('Task already dispatched; inspect its operation before changing it')
            updated = deepcopy(card)
            updated.update(status=status, resolved_by=actor)
            corr_id = updated.get('correlation_id')
            if self._shared_event_journal():
                with self.task_graph.lock, self.task_graph._connect() as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    self.task_graph.upsert_approval_in_tx(db, updated)
                    self.event_hub.enqueue_outbox(
                        db,
                        conversation_id=updated['conversation_id'],
                        run_id=updated['run_id'],
                        agent_id=updated['agent_id'],
                        event_type='approval.resolved',
                        payload={'operation_id': operation_id, 'approved': approved, 'actor': actor},
                        correlation_id=corr_id, operation_id=operation_id, task_id=updated['task_id'],
                    )
                self.event_hub.flush_outbox(conversation_id=updated['conversation_id'])
            else:
                self.event_hub.publish_event(
                    conversation_id=updated['conversation_id'],
                    run_id=updated['run_id'],
                    agent_id=updated['agent_id'],
                    event_type='approval.resolved',
                    payload={'operation_id': operation_id, 'approved': approved, 'actor': actor},
                    correlation_id=corr_id, operation_id=operation_id, task_id=updated['task_id'],
                )
                with self.task_graph.lock, self.task_graph._connect() as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    self.task_graph.upsert_approval_in_tx(db, updated)
            card.update(status=status, resolved_by=actor)
            if not approved and card['tool_name'] != 'routine.execute':
                self.task_graph.cancel_task(card['task_id'], reason=f'Denied by {actor}')
            return deepcopy(card)

    def _check_approval_expiry(self, card: dict[str, Any]) -> None:
        expires_at = card.get('expires_at_ms')
        if expires_at is not None and self.event_hub.clock() >= expires_at:
            raise ApprovalRequiredPendingError('Task approval has expired')

    def dispatch_approved_task(self, task_id: str, *, operation_id: str | None, lease_id: str,
                               delivery_mode: str | None) -> dict[str, Any]:
        """Use the same approval owner and executor for an HTTP TaskGraph dispatch."""
        node = self.task_graph.get_task(task_id)
        if operation_id is not None:
            identifier(operation_id)
        operation_id = node['operation_id'] if operation_id is None else operation_id
        with self._approval_lock:
            card = self._get_approval_card(operation_id)
            if not card or card['status'] != 'approved' or card['task_id'] != task_id or 'delivery_mode' not in card:
                raise ApprovalRequiredPendingError('Task requires an explicit approval for its stored action')
            mode = card['delivery_mode'] if delivery_mode is None else resolve_mode(card['tool_name'], delivery_mode)
            if mode != card['delivery_mode']:
                raise ApprovalRequiredPendingError('Task requires approval for this delivery mode')

        host_lease = None
        focus_guard = self.focus_guard
        foreground_policy = None

        def validate_admission(db):
            current_card = self.task_graph.get_approval(operation_id, transaction=db)
            if (current_card != card or card['status'] != 'approved' or card['run_id'] != node['run_id']
                    or card['agent_id'] != node['agent_id'] or card['graph_version'] != node['graph_version']
                    or card['tool_name'] != node['action_spec'].get('tool_name')
                    or canonical(card['parameters']) != canonical(node['action_spec'].get('inputs', {}))):
                raise ApprovalRequiredPendingError('Task no longer matches its approval')
            self._check_approval_expiry(card)
            self.event_hub.require_run_context(card['conversation_id'], card['run_id'], transaction=db)
            if self.feature_flags is not None:
                self.feature_flags.require_enabled_for_new_dispatch('team_chat_v1', transaction=db)
                self.feature_flags.require_enabled_for_new_dispatch('agent_profiles_v1', transaction=db)
            if contract is not None:
                live_authority = self.act_authority.task_action_authority(
                    card['agent_id'], contract, mode, transaction=db,
                )
                if live_authority != authority:
                    raise ApprovalRequiredPendingError('Act authority changed after the capability review')
            if host_lease is not None:
                decision = focus_guard.evaluate_foreground_request(
                    foreground_policy=foreground_policy, owner_run_id=node['run_id'],
                    fencing_token=host_lease['fencing_token'], approval_token=operation_id, transaction=db,
                )
                if not decision['allowed'] or decision['lease_id'] != host_lease['lease_id']:
                    raise ApprovalRequiredPendingError('Foreground host lease is no longer authorized')

        executor = self.task_graph.action_executor
        if executor is None:
            raise ValueError('ActionExecutor is required for approved task dispatch')
        graph_db = self.task_graph.db_path
        contract = authority = expected_artifact = expected_contract = None
        with executor.lock:
            executor.wait_for_reads()
            if not (executor.dynamic_tools.get(card['tool_name']) or get_tool(card['tool_name'])):
                raise ApprovalRequiredPendingError('Approved tool is currently unavailable')
            if executor.get_operation(operation_id) is not None:
                raise ApprovalRequiredPendingError('Operation already exists; inspect its receipt')
            contract, authority, fingerprint = self._task_action_review(
                card['agent_id'], card['tool_name'], card['parameters'], mode,
                command_id=node['action_spec'].get('command_id'),
            )
            if (not self._shared_event_journal() or not self.task_graph._shares_executor_journal()
                    or Path(graph_db).resolve() != Path(self.act_authority.registry.db_path).resolve()
                    or (self.feature_flags is not None and Path(graph_db).resolve() != Path(self.feature_flags.db_path).resolve())):
                raise ApprovalRequiredPendingError('Task approval requires a shared context, permission and task journal')
            if fingerprint != card.get('capability_fingerprint'):
                raise ApprovalRequiredPendingError('Capability contract or Act authority changed; prepare a new review')
            tool = get_tool(card['tool_name'])
            check_inputs = (contract['inputs'] | {'path': contract['target']}) if card['tool_name'] == 'file_artifact_writer' else contract['inputs']
            verified, reason = tool.verify_preconditions(check_inputs)
            if not verified:
                raise ValueError(reason)
            if card['tool_name'] == 'file_artifact_writer':
                expected_artifact = (contract['target'], contract['version'])
            expected_contract = (card['tool_name'], contract['version'], canonical(contract['inputs']))
            try:
                if mode == 'foreground':
                    if focus_guard is None or Path(graph_db).resolve() != Path(focus_guard.lease_manager.db_path).resolve():
                        raise ApprovalRequiredPendingError('Foreground requires a shared host lease journal')
                    workspace = self.act_authority.registry.get_profile(card['agent_id']).get('workspace') or {}
                    foreground_policy = workspace.get('foreground_policy') or 'ask'
                    if foreground_policy in ('isolated_only', 'deny'):
                        focus_guard.evaluate_foreground_request(
                            foreground_policy=foreground_policy, owner_run_id=node['run_id'],
                        )
                    busy, busy_reason = focus_guard.is_human_busy()
                    if busy:
                        raise ApprovalRequiredPendingError(f'Foreground host busy ({busy_reason}); dispatch paused')
                    host_lease = focus_guard.lease_manager.acquire_lease(
                        lease_id=f'host-fg-{uuid4().hex}',
                        owner_run_id=node['run_id'],
                        resource_type='host_input',
                        resource_key=focus_guard.host_resource_key,
                    )
                    if foreground_policy == 'ask':
                        focus_guard.grant_explicit_foreground_approval(operation_id)
                return self.task_graph.dispatch_task_via_executor(
                    task_id, lease_id=lease_id, operation_id=operation_id, delivery_mode=mode,
                    _approval_gate=self._approval_lock, _validate_admission=validate_admission,
                    _expected_artifact=expected_artifact, _expected_contract=expected_contract,
                )
            finally:
                if host_lease is not None:
                    focus_guard.approved_tokens.discard(operation_id)
                    focus_guard.lease_manager.release_lease(host_lease['lease_id'])

    def dispatch_approved_tool(
        self,
        *,
        operation_id: str,
        lease_id: str,
        verifier_agent_id: str,
        execute_fn,
    ) -> dict[str, Any]:
        """Dispatch a sensitive tool ONLY if its approval card was explicitly approved, then verify via IndependentVerifier (E2E-14 / ORCH-04)."""
        with self._approval_lock:
            card = self._get_approval_card(operation_id)
        if card is None:
            raise ApprovalRequiredPendingError(f'No approval card exists for operation_id={operation_id!r}')
        if card['status'] != 'approved':
            raise ApprovalRequiredPendingError(
                f"Cannot dispatch operation {operation_id!r}: approval status is {card['status']!r}"
            )

        # Reject revoked admission before even leasing or recording dispatch
        # intent. A historical approval cannot refresh its original memory.
        self.event_hub.run_context(card['conversation_id'], card['run_id'])

        self.task_graph.lease_and_start_task(
            card['task_id'],
            lease_id=lease_id,
            operation_id=operation_id,
        )
        self.event_hub.publish_event(
            conversation_id=card['conversation_id'],
            run_id=card['run_id'],
            agent_id=card['agent_id'],
            event_type='tool.dispatched',
            payload={'operation_id': operation_id, 'tool_name': card['tool_name']},
            correlation_id=card.get('correlation_id'),
            operation_id=operation_id,
            task_id=card['task_id'],
        )

        result = execute_fn()
        evidence = {
            'operation_id': operation_id,
            'tool_name': card['tool_name'],
            'receipt': result,
        }
        task_node = self.task_graph.submit_for_verification(
            card['task_id'],
            result=result if isinstance(result, dict) else {'value': result},
            evidence=evidence,
        )
        verdict = self.verifier.verify_task(
            task_node,
            verifier_agent_id=verifier_agent_id,
        )
        verified_task = self.task_graph.complete_verified_task(
            card['task_id'],
            verifier_evidence=verdict,
        )
        self.event_hub.publish_event(
            conversation_id=card['conversation_id'],
            run_id=card['run_id'],
            agent_id=verifier_agent_id,
            event_type='tool.verified',
            payload={'operation_id': operation_id, 'task_id': card['task_id'], 'state': verified_task['state']},
            correlation_id=card.get('correlation_id'),
            operation_id=operation_id,
            task_id=card['task_id'],
        )
        return verified_task
