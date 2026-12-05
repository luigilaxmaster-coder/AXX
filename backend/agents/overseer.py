"""Read-only supervision of selected turns already owned by AXX Connect.

No session discovery, provider polling, resubmission, file attribution or new
telemetry store. All facts retain their original journal reference and scope.
"""
from __future__ import annotations

import json
import hashlib
import math
import sqlite3
from typing import Any

from . import context

PROGRESS_EVENTS = frozenset({'item/agentMessage/delta', 'item/started', 'item/completed',
                             'turn/started', 'turn/completed', 'session/dispatched',
                             'tool/completed', 'tool/started'})
STATES = frozenset({'queued', 'starting', 'processing', 'awaiting_approval', 'waiting_approval',
                    'completed', 'failed', 'cancelled', 'unknown', 'limit_reached', 'disconnected', 'authenticating'})


def _time(value: Any) -> float | None:
    return float(value) if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def snapshot(db: sqlite3.Connection, conversation_id: str, binding: dict, *, now_ms: int,
             limit: int = 32, stall_after_ms: int = 300000) -> dict:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Supervision limit must be between 1 and 100')
    if type(stall_after_ms) is not int or not 30000 <= stall_after_ms <= 3600000:
        raise ValueError('Invalid supervision inspection threshold')
    current = context.validate(db, conversation_id, binding)
    result = {'schema_version': '1.0', 'conversation_id': conversation_id, **current,
              'generated_at_ms': now_ms, 'coverage': 'selected_connected_turns_only',
              'runs': [], 'limit_reached': False, 'effects_dispatched': 0,
              'can_resume_automatically': False, 'partial_sources': [], 'invalid_rows_skipped': 0}
    if not context.table_exists(db, 'connect_runs'):
        result['partial_sources'] = ['connect_journal_unavailable']
        return result
    owner = current['memory_scope']['task_id']
    # Select metadata only: responses, prompts, tool arguments and raw paths do
    # not leave the Connect journal. Legacy rows without lineage stay excluded.
    fields = ('request_id', 'conversation_id', 'memory_scope', 'memory_context_id', 'memory_dependencies',
              'state', 'updated_at', 'created_at', 'last_event', 'external_target.provider', 'inference_verified', 'purpose')
    expressions = ','.join(f"json_extract(body_json,'$.{field}') AS f{index}" for index, field in enumerate(fields))
    rows = db.execute(f'SELECT {expressions} FROM connect_runs WHERE '
                      "CASE WHEN json_valid(body_json) THEN json_extract(body_json,'$.memory_scope.task_id') END=? "
                      'ORDER BY updated_at DESC,request_id LIMIT ?', (owner, limit + 1)).fetchall()
    result['limit_reached'] = len(rows) > limit
    has_events = context.table_exists(db, 'connect_events')
    if not has_events:
        result['partial_sources'].append('connect_events_unavailable')
    for row in rows[:limit]:
        try:
            request_id, wire_id = context.identifier(row[0]), context.identifier(row[1])
            scope = json.loads(row[2])
            dependencies = json.loads(row[4] or '[]')
            # Existing Connect separates its owner reference from dependencies.
            if not any(ref.get('task_id') == scope['task_id'] and ref.get('generation') == scope['generation']
                       for ref in dependencies):
                dependencies = [scope, *dependencies]
            owner_id = wire_id
            # Official Connect isolates action-free inference in an ephemeral
            # transport thread. Its identity is not a reusable chat alias. Only
            # the exact locally generated purpose/request digest maps back to
            # the original captured owner; normal context validation stays strict.
            if row[11] in ('capability', 'planning', 'act_inference') and row[9] is None:
                expected = 'axx-' + row[11] + '-' + hashlib.sha256(request_id.encode()).hexdigest()[:32]
                if wire_id == expected: owner_id = context.identifier(scope['task_id'])
            captured = context.validate(db, owner_id, {'memory_scope': scope, 'memory_context_id': row[3],
                                                     'memory_dependencies': dependencies})
            state = row[5]
            if state not in STATES:
                raise ValueError('Unknown provider state')
        except (ValueError, TypeError, KeyError, AttributeError):
            result['invalid_rows_skipped'] += 1
            continue
        try:
            combined = context.merge_bindings(current, captured)
        except ValueError:
            if 'context_dependency_budget' not in result['partial_sources']:
                result['partial_sources'].append('context_dependency_budget')
            continue
        provider = row[9] if row[9] in {'codex', 'claude', 'antigravity'} else 'codex' if row[9] is None else 'unknown'
        last_progress, progress_ref, scanned, first_retained = None, None, 0, None
        if has_events:
            first = db.execute('SELECT MIN(seq) FROM connect_events WHERE request_id=?', (request_id,)).fetchone()
            first_retained = first[0] if first else None
            for event_row in db.execute('SELECT seq,event_json FROM connect_events WHERE request_id=? ORDER BY seq DESC LIMIT 128',
                                        (request_id,)):
                scanned += 1
                try:
                    event = json.loads(event_row[1])
                    timestamp = _time(event.get('at'))
                    if event.get('type') in PROGRESS_EVENTS and timestamp is not None:
                        last_progress = timestamp * 1000
                        progress_ref = {'journal': 'connect_events', 'request_id': request_id, 'seq': event_row[0]}
                        break
                except (ValueError, AttributeError):
                    continue
        updated = _time(row[6])
        updated_ms = updated * 1000 if updated is not None else None
        reference_ms = last_progress if last_progress is not None else updated_ms
        age_ms = max(0, now_ms - reference_ms) if reference_ms is not None else None
        reason = None
        if state == 'cancelled':
            health = 'cancelled'
        elif state in {'awaiting_approval', 'waiting_approval'}:
            health = 'waiting_for_user'
        elif state in {'unknown', 'disconnected'}:
            health, reason = 'unknown', 'reconcile_original_operation'
        elif state == 'failed':
            health, reason = 'failed', 'inspect_failure'
        elif state == 'limit_reached':
            health, reason = 'blocked', 'provider_limit_reported'
        elif state == 'completed':
            health, reason = 'reported_complete', 'goal_verification_pending'
        elif age_ms is not None and age_ms >= stall_after_ms:
            health, reason = 'running_silent', 'inspect_progress_without_resubmission'
        else:
            health = 'running'
        result['runs'].append({
            'request_id': request_id, 'provider': provider, 'runtime_state': state,
            'health': health, 'attention_reason': reason, 'last_progress_at_ms': last_progress,
            'journal_updated_at_ms': updated_ms, 'progress_evidence': progress_ref,
            'connection_coverage': 'partial', 'history_window': 'last_128_events',
            'history_pruned': first_retained is not None and first_retained > 1,
            'scanned_events': scanned, 'verification_status': 'unverified',
            'inference_identity_verified': row[10] == 1, 'can_resume_automatically': False,
            'memory_dependencies': captured['memory_dependencies'],
        })
        current = combined
        result['memory_dependencies'] = current['memory_dependencies']
    return result
