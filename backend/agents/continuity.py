"""Durable checkpoint indexes over TaskGraph and the existing runtime journal.

Reconciliation produces proposals only. It does not retry tools, transfer leases,
launch providers, broaden grants or turn a provider report into goal acceptance.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3

from . import context

SHA_RE = re.compile(r'^[a-f0-9]{64}$')


class ContinuityConflict(ValueError):
    """The requested identity or source revision no longer matches."""


def digest(value) -> str:
    return hashlib.sha256(context.canonical(value).encode('utf-8')).hexdigest()


def initialize(db: sqlite3.Connection) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS runtime_mission_checkpoints (
        checkpoint_id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL,run_id TEXT NOT NULL,
        revision INTEGER NOT NULL,memory_scope_json TEXT NOT NULL,memory_context_id TEXT,
        memory_dependencies_json TEXT NOT NULL,request_sha256 TEXT NOT NULL,
        checkpoint_sha256 TEXT NOT NULL,checkpoint_json TEXT NOT NULL,
        invalidated INTEGER NOT NULL DEFAULT 0,created_at_ms INTEGER NOT NULL,
        UNIQUE(run_id,revision))''')


def _source(db, conversation_id, binding, run_id):
    current = context.validate(db, conversation_id, binding)
    context.identifier(run_id)
    if not context.table_exists(db, 'task_graph_runs'):
        raise ValueError('TaskGraph is unavailable')
    run = db.execute('SELECT * FROM task_graph_runs WHERE run_id=?', (run_id,)).fetchone()
    if not run:
        raise ValueError('Mission is unavailable')
    admission = db.execute('SELECT * FROM runtime_run_bindings WHERE conversation_id=? AND run_id=?',
                           (run['conversation_id'], run_id)).fetchone()
    if not admission or admission['retired']:
        raise ValueError('Mission has no reusable admission; reconcile its original owner')
    original = context.validate(db, run['conversation_id'], context.row_binding(admission))
    if original['memory_scope'] != current['memory_scope']:
        raise ValueError('Mission belongs to another scope')
    count = db.execute('SELECT COUNT(*) FROM task_graph_nodes WHERE run_id=?', (run_id,)).fetchone()[0]
    if count > 256:
        raise ValueError('Checkpoint exceeds the 256-task budget')
    tasks = []
    for row in db.execute('SELECT * FROM task_graph_nodes WHERE run_id=? ORDER BY task_id', (run_id,)):
        if len(row['result_json'].encode()) + len(row['evidence_json'].encode()) > 2 * 1024 * 1024:
            raise ValueError('Task receipt exceeds the checkpoint parsing budget')
        # Store identities and fingerprints, never effect arguments or responses.
        unverified = json.loads(row['unverified_items_json'])
        if not isinstance(unverified, list):
            raise ValueError('Task verification metadata is invalid')
        tasks.append({'task_id': row['task_id'], 'state': row['state'], 'operation_id': row['operation_id'],
                      'attempt': row['attempt'], 'dispatched': bool(row['dispatched']),
                      'graph_version': row['graph_version'],
                      'unverified_items_count': len(unverified),
                      'receipt_sha256': digest({'result': json.loads(row['result_json']),
                                               'evidence': json.loads(row['evidence_json']),
                                               'unverified_items': unverified})})
    return run, original, tasks


def _budget(run):
    maximum, spent = float(run['max_cost_usd']), float(run['spent_cost_usd'])
    if not math.isfinite(maximum) or not math.isfinite(spent) or maximum < 0 or spent < 0:
        raise ValueError('Mission budget is invalid')
    return {'max_cost_usd': maximum, 'spent_cost_usd': spent,
            'remaining_cost_usd': max(0.0, maximum - spent), 'max_workers': run['max_workers']}


def save(db, conversation_id, binding, *, checkpoint_id, run_id, expected_goal_hash,
         expected_graph_version, now_ms):
    context.identifier(checkpoint_id)
    if not isinstance(expected_goal_hash, str) or not SHA_RE.fullmatch(expected_goal_hash):
        raise ValueError('A current goal SHA-256 is required')
    if type(expected_graph_version) is not int or expected_graph_version < 1:
        raise ValueError('A positive graph revision is required')
    run, original, tasks = _source(db, conversation_id, binding, run_id)
    request_hash = digest({'conversation_id': conversation_id, 'run_id': run_id, 'binding': original,
                           'expected_goal_hash': expected_goal_hash, 'expected_graph_version': expected_graph_version})
    existing = db.execute('SELECT * FROM runtime_mission_checkpoints WHERE checkpoint_id=?', (checkpoint_id,)).fetchone()
    if existing:
        if existing['invalidated'] or existing['request_sha256'] != request_hash:
            raise ContinuityConflict('CHECKPOINT_ID_CONFLICT')
        return json.loads(existing['checkpoint_json'])
    if run['goal_hash'] != expected_goal_hash or run['graph_version'] != expected_graph_version:
        raise ContinuityConflict('CHECKPOINT_SOURCE_CHANGED')
    revision = db.execute('SELECT COALESCE(MAX(revision),0)+1 FROM runtime_mission_checkpoints WHERE run_id=?',
                          (run_id,)).fetchone()[0]
    watermark = db.execute('SELECT last_seq FROM runtime_event_counters WHERE conversation_id=?',
                           (run['conversation_id'],)).fetchone()
    checkpoint = {'schema_version': '1.0', 'checkpoint_id': checkpoint_id, 'revision': revision,
                  'conversation_id': conversation_id, 'run_id': run_id, **original,
                  'goal_ref': {'journal': 'task_graph_runs', 'goal_hash': run['goal_hash'],
                               'graph_version': run['graph_version']},
                  'run_status': run['status'], 'tasks': tasks, 'created_at_ms': now_ms,
                  'budget': _budget(run),
                  'event_watermark': watermark[0] if watermark else 0,
                  'effects_dispatched': 0, 'contains_effect_parameters': False, 'goal_verified': False}
    checkpoint['checkpoint_sha256'] = digest(checkpoint)
    if len(context.canonical(checkpoint).encode()) > 256 * 1024:
        raise ValueError('Checkpoint exceeds the byte budget')
    db.execute('INSERT INTO runtime_mission_checkpoints VALUES(?,?,?,?,?,?,?,?,?,?,0,?)',
               (checkpoint_id, conversation_id, run_id, revision, context.canonical(original['memory_scope']),
                original['memory_context_id'], context.canonical(original['memory_dependencies']), request_hash,
                checkpoint['checkpoint_sha256'], context.canonical(checkpoint), now_ms))
    return checkpoint


def load(db, conversation_id, binding, checkpoint_id):
    context.identifier(checkpoint_id)
    current = context.validate(db, conversation_id, binding)
    row = db.execute('SELECT * FROM runtime_mission_checkpoints WHERE checkpoint_id=?', (checkpoint_id,)).fetchone()
    if not row or row['invalidated']:
        raise ValueError('Checkpoint is unavailable or revoked')
    original = context.validate(db, row['conversation_id'], context.row_binding(row))
    if current['memory_scope'] != original['memory_scope']:
        raise ValueError('Checkpoint belongs to another scope')
    checkpoint = json.loads(row['checkpoint_json'])
    expected = checkpoint.pop('checkpoint_sha256', None)
    actual = digest(checkpoint)
    checkpoint['checkpoint_sha256'] = expected
    if actual != expected or actual != row['checkpoint_sha256']:
        raise ContinuityConflict('CHECKPOINT_INTEGRITY_FAILED')
    return checkpoint


def reconcile(db, conversation_id, binding, *, checkpoint_id, expected_checkpoint_sha256):
    if not isinstance(expected_checkpoint_sha256, str) or not SHA_RE.fullmatch(expected_checkpoint_sha256):
        raise ValueError('A current checkpoint SHA-256 is required')
    checkpoint = load(db, conversation_id, binding, checkpoint_id)
    if checkpoint['checkpoint_sha256'] != expected_checkpoint_sha256:
        raise ContinuityConflict('CHECKPOINT_REVISION_CHANGED')
    run, original, tasks = _source(db, conversation_id, binding, checkpoint['run_id'])
    reasons, unknown, pending, verified = [], [], [], []
    budget = _budget(run)
    if budget['remaining_cost_usd'] <= 0:
        reasons.append('budget_exhausted')
    if (run['goal_hash'], run['graph_version']) != (checkpoint['goal_ref']['goal_hash'], checkpoint['goal_ref']['graph_version']):
        reasons.append('goal_revision_changed')
    if run['status'] in {'cancelled', 'failed', 'blocked', 'unknown'}:
        reasons.append('mission_' + run['status'])
    old_tasks = {task['task_id']: task for task in checkpoint['tasks']}
    if set(old_tasks) != {task['task_id'] for task in tasks}:
        reasons.append('task_set_changed')
    for task in tasks:
        old = old_tasks.get(task['task_id'])
        if old and old['state'] == 'completed' and (
                task['state'] != 'completed' or task['receipt_sha256'] != old['receipt_sha256']):
            reasons.append('verified_prefix_changed')
        if task['state'] == 'completed' and task['unverified_items_count'] == 0:
            verified.append(task['task_id'])
        else:
            pending.append(task['task_id'])
            if task['unverified_items_count']:
                reasons.append('task_has_unverified_items')
        if task['state'] in {'unknown', 'cancelled_with_effects', 'interrupted', 'reconcile'}:
            unknown.append(task['operation_id'] or task['task_id'])
        if task['state'] in {'leased', 'running', 'verifying'}:
            reasons.append('active_owner_not_reconciled')
        if task['state'] in {'waiting_input', 'waiting_approval', 'cancelled'}:
            reasons.append('human_or_cancelled_state')
    if unknown:
        reasons.append('unknown_effects_require_reconciliation')
    return {'schema_version': '1.0', 'checkpoint_id': checkpoint_id,
            'checkpoint_sha256': checkpoint['checkpoint_sha256'], 'run_id': checkpoint['run_id'], **original,
            'goal_ref': checkpoint['goal_ref'], 'run_status': run['status'],
            'budget': budget,
            'verified_task_ids': verified, 'pending_task_ids': pending,
            'operation_ids_to_reconcile': unknown, 'blocking_reasons': sorted(set(reasons)),
            'resume_eligible': bool(pending) and not reasons,
            'all_tasks_completed': not pending, 'goal_verification_pending': True,
            'proposal_only': True, 'requires_authorization': True, 'can_resume_automatically': False,
            'effects_dispatched': 0, 'grants_added': []}


def prepare_handoff(db, conversation_id, binding, *, checkpoint_id, expected_checkpoint_sha256, target):
    if not isinstance(target, dict) or set(target) != {'provider', 'session_id'}:
        raise ValueError('An exact handoff target is required')
    if not isinstance(target['provider'], str) or target['provider'] not in {'codex', 'claude', 'antigravity', 'act'}:
        raise ValueError('Unsupported handoff provider')
    session = target['session_id']
    if not isinstance(session, str) or not 1 <= len(session) <= 160 or not session.strip() or any(ord(char) < 32 for char in session):
        raise ValueError('Invalid handoff session')
    proposal = reconcile(db, conversation_id, binding, checkpoint_id=checkpoint_id,
                         expected_checkpoint_sha256=expected_checkpoint_sha256)
    return {**proposal, 'target': dict(target), 'dispatch_status': 'not_dispatched',
            'packet_kind': 'authorized_context_index_required_before_send',
            'requires_context_transfer_authorization': True}
