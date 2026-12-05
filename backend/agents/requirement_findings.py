"""Evidence-derived attention on original typed requirements, never silence.

Findings are a projection of TaskGraph plus independent artifact readback, not
a second mission registry. They confer no authority to repair, retry or delegate.
"""
from __future__ import annotations
import hashlib
import json

CANCELLED = frozenset(('cancelled', 'cancelled_with_effects'))
UNCERTAIN = frozenset(('unknown', 'interrupted', 'reconcile'))
ACTIVE = frozenset(('running', 'leased', 'verifying'))


def project(graph, outcomes):
    nodes = graph['nodes']
    if graph['status'] in CANCELLED: return []
    result = []
    for outcome in outcomes:
        if outcome['status'] == 'satisfied': continue
        producers = [n for n in nodes if n['action_spec'].get('criterion_id') == outcome['id']]
        if producers and all(n['state'] in CANCELLED for n in producers): continue
        states = {n['state'] for n in producers}
        category, priority, continuation = 'pending_requirement', 'normal', 'review_original_checkpoint'
        if states & UNCERTAIN:
            category, priority, continuation = 'owner_reconciliation_required', 'high', 'observe_original_owner_and_journal'
        elif states & ACTIVE:
            category, continuation = 'in_progress_requirement', 'wait_for_original_owner_and_verifier'
        elif 'completed' in states or graph['status'] == 'completed':
            category, priority, continuation = 'reported_completion_gap', 'high', 'review_changed_artifact_without_replaying_confirmed_prefix'
        elif outcome['status'] == 'indeterminate':
            category, priority, continuation = 'verification_unavailable', 'high', 'restore_independent_verification'
        elif outcome['reason_code'] == 'OUTPUT_MISMATCH':
            category, priority, continuation = 'artifact_conflict', 'high', 'review_existing_artifact_without_overwriting'
        elif not producers:
            category, priority, continuation = 'unmapped_original_requirement', 'high', 'review_original_requirement_producer'
        elif states & {'failed', 'blocked'}:
            category, priority, continuation = 'interrupted_requirement', 'high', 'review_failure_and_original_checkpoint'
        # Stable identity belongs to the requirement/category, not conversation,
        # wall-clock age or a model's opinion. New evidence updates its digest.
        identity = {k: graph[k] for k in ('run_id', 'goal_hash')}
        identity.update(requirement_id=outcome['id'], category=category)
        digest = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        result.append({'finding_id': 'requirement-' + digest(identity)[:40], **identity,
            'graph_version': graph['graph_version'], 'priority': priority,
            'impact': 'original_goal_not_independently_satisfied',
            'source': 'TaskGraph_and_independent_artifact_readback',
            'evidence': {'requirement_status': outcome['status'], 'reason_code': outcome['reason_code'],
                'producer_task_ids': [n['task_id'] for n in producers], 'producer_states': sorted(states),
                'readback_record_sha256': digest(outcome)},
            'continuation': continuation, 'authority': 'review_only',
            'abandonment_inferred_from_silence': False})
    return result
