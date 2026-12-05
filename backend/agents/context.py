"""Scoped projections of the existing runtime journal, in its SQLite transaction.

This module grants no observation, transmission or execution permission. Provider
completion remains reported information; it never proves a mission succeeded.
"""
from __future__ import annotations

import base64
import json
import re
import sqlite3
from typing import Any

from backend.memory import task_memory

ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,160}$')
SOURCES = frozenset({'act', 'codex', 'claude', 'antigravity', 'sentinel', 'overseer', 'continuity', 'evolution'})
BINDING_KEYS = frozenset({'memory_scope', 'memory_context_id', 'memory_dependencies'})


def identifier(value: Any) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ValueError('Invalid context identifier')
    return value


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def table_exists(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def initialize(db: sqlite3.Connection) -> None:
    """Add metadata to the current journal; historical rows remain unprojected."""
    task_memory.ensure(db)
    columns = {row[1] for row in db.execute('PRAGMA table_info(runtime_events)')}
    additions = {
        'memory_scope_json': 'TEXT', 'memory_context_id': 'TEXT',
        'memory_dependencies_json': "TEXT NOT NULL DEFAULT '[]'",
        'context_source': 'TEXT', 'invalidated': 'INTEGER NOT NULL DEFAULT 0',
    }
    for name, definition in additions.items():
        if name not in columns:
            db.execute(f'ALTER TABLE runtime_events ADD COLUMN {name} {definition}')
    db.execute('''CREATE TABLE IF NOT EXISTS runtime_context_runs (
        conversation_id TEXT NOT NULL, run_id TEXT NOT NULL,
        memory_scope_json TEXT NOT NULL, memory_context_id TEXT,
        memory_dependencies_json TEXT NOT NULL, context_source TEXT NOT NULL,
        last_seq INTEGER NOT NULL, last_event_id TEXT NOT NULL, last_type TEXT NOT NULL,
        reported_state TEXT NOT NULL, updated_at_ms INTEGER NOT NULL,
        PRIMARY KEY(conversation_id,run_id))''')
    db.execute('CREATE INDEX IF NOT EXISTS runtime_context_owner '
               "ON runtime_context_runs(json_extract(memory_scope_json,'$.task_id'),last_seq)")
    # Minimal admission identity survives event retention. It stores no prompt,
    # result, approval or executable plan, and cannot authorize a tool retry.
    db.execute('''CREATE TABLE IF NOT EXISTS runtime_run_bindings (
        conversation_id TEXT NOT NULL,run_id TEXT NOT NULL,memory_scope_json TEXT NOT NULL,
        memory_context_id TEXT,memory_dependencies_json TEXT NOT NULL,context_source TEXT,
        retired INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(conversation_id,run_id))''')
    db.execute('CREATE INDEX IF NOT EXISTS runtime_binding_owner '
               "ON runtime_run_bindings(json_extract(memory_scope_json,'$.task_id'))")
    db.execute('''INSERT OR IGNORE INTO runtime_run_bindings
        SELECT conversation_id,run_id,memory_scope_json,memory_context_id,memory_dependencies_json,context_source,invalidated
        FROM runtime_events e WHERE memory_scope_json IS NOT NULL AND seq=(
            SELECT MIN(seq) FROM runtime_events first WHERE first.conversation_id=e.conversation_id
            AND first.run_id=e.run_id AND first.memory_scope_json IS NOT NULL)''')


def bind_run(db: sqlite3.Connection, conversation_id: str, run_id: str, binding: dict, source: str | None) -> None:
    old = db.execute('SELECT * FROM runtime_run_bindings WHERE conversation_id=? AND run_id=?',
                     (conversation_id, run_id)).fetchone()
    if old:
        if old['retired']:
            raise ValueError('MEMORY_REVOKED: run admission was retired')
        if canonical(row_binding(old)) != canonical(binding):
            raise ValueError('CONTEXT_RUN_CONFLICT: original run admission changed')
        if old['context_source'] is not None and source is not None and old['context_source'] != source:
            raise ValueError('CONTEXT_RUN_CONFLICT: original source changed')
        return
    db.execute('INSERT INTO runtime_run_bindings VALUES(?,?,?,?,?,?,0)',
               (conversation_id, run_id, canonical(binding['memory_scope']), binding['memory_context_id'],
                canonical(binding['memory_dependencies']), source))


def capture(db: sqlite3.Connection, conversation_id: str) -> dict[str, Any]:
    """Resolve a current chat or its original Connect ID at server admission.

    Historical aliases retain their original generation and cannot be rebound to
    a new context. Standalone runtime IDs are supported without inventing a chat.
    """
    conversation_id = identifier(conversation_id)
    owner, context_id, scope = conversation_id, None, None
    if table_exists(db, 'chat_conversations'):
        row = db.execute('SELECT id,connect_id FROM chat_conversations WHERE id=?', (conversation_id,)).fetchone()
        if row:
            owner, context_id = row[0], row[1]
            if table_exists(db, 'chat_context_ids'):
                alias = db.execute('SELECT task_id FROM chat_context_ids WHERE context_id=?', (conversation_id,)).fetchone()
                if alias and alias[0] != owner:
                    raise ValueError('Ambiguous context identifier')
        elif table_exists(db, 'chat_context_ids'):
            alias = db.execute('SELECT task_id,generation FROM chat_context_ids WHERE context_id=?',
                               (conversation_id,)).fetchone()
            if alias:
                owner, context_id = alias[0], conversation_id
                scope = {'task_id': owner, 'generation': alias[1]}
                if not db.execute('SELECT 1 FROM chat_conversations WHERE id=?', (owner,)).fetchone():
                    raise ValueError('Context owner was deleted or expired')
            elif db.execute('SELECT 1 FROM chat_context_ids WHERE task_id=? LIMIT 1', (conversation_id,)).fetchone():
                raise ValueError('Context owner was deleted or expired')
    scope = scope or task_memory.snapshot(db, owner)
    task_memory.assert_context(db, scope, context_id)
    dependencies = task_memory.chat_dependencies(db, owner, scope['generation']) if context_id else [scope]
    dependencies = task_memory.assert_dependencies(db, dependencies)
    return validate(db, conversation_id, {'memory_scope': scope, 'memory_context_id': context_id,
                                          'memory_dependencies': dependencies})


def validate(db: sqlite3.Connection, conversation_id: str, binding: Any) -> dict[str, Any]:
    """Revalidate a captured reference; never recapture stale work at dispatch."""
    identifier(conversation_id)
    if not isinstance(binding, dict) or set(binding) != BINDING_KEYS:
        raise ValueError('Invalid captured context binding')
    scope = binding['memory_scope']
    if not isinstance(scope, dict) or set(scope) != {'task_id', 'generation'}:
        raise ValueError('Invalid captured memory scope')
    scope = task_memory.assert_context(db, scope, binding['memory_context_id'])
    if table_exists(db, 'chat_conversations'):
        chat = db.execute('SELECT connect_id FROM chat_conversations WHERE id=?', (scope['task_id'],)).fetchone()
        if chat and binding['memory_context_id'] != chat[0]:
            raise ValueError('Captured chat context is required')
    if scope['task_id'] != conversation_id:
        if table_exists(db, 'chat_conversations') and db.execute('SELECT 1 FROM chat_conversations WHERE id=?', (conversation_id,)).fetchone():
            raise ValueError('Ambiguous context identifier')
        if not table_exists(db, 'chat_context_ids'):
            raise ValueError('Context belongs to a different conversation')
        alias = db.execute('SELECT task_id,generation FROM chat_context_ids WHERE context_id=?',
                           (conversation_id,)).fetchone()
        if not alias or alias[0] != scope['task_id'] or alias[1] != scope['generation'] or binding['memory_context_id'] != conversation_id:
            raise ValueError('Context belongs to a different conversation')
    if table_exists(db, 'chat_context_ids'):
        if binding['memory_context_id'] is not None:
            original = db.execute('SELECT task_id,generation FROM chat_context_ids WHERE context_id=?',
                                  (binding['memory_context_id'],)).fetchone()
            if original and (original[0] != scope['task_id'] or original[1] != scope['generation']):
                raise ValueError('Context alias belongs to another memory origin')
        known = db.execute('SELECT 1 FROM chat_context_ids WHERE task_id=? LIMIT 1', (scope['task_id'],)).fetchone()
        if known and not db.execute('SELECT 1 FROM chat_conversations WHERE id=?', (scope['task_id'],)).fetchone():
            raise ValueError('Context owner was deleted or expired')
    dependencies = task_memory.assert_dependencies(db, binding['memory_dependencies'])
    if not any(ref['task_id'] == scope['task_id'] and ref['generation'] == scope['generation'] for ref in dependencies):
        raise ValueError('Context dependencies must include the owner')
    return {'memory_scope': scope, 'memory_context_id': binding['memory_context_id'],
            'memory_dependencies': dependencies}


def row_binding(row: sqlite3.Row) -> dict[str, Any]:
    return {'memory_scope': json.loads(row['memory_scope_json']),
            'memory_context_id': row['memory_context_id'],
            'memory_dependencies': json.loads(row['memory_dependencies_json'])}


def merge_bindings(base: dict, derived: dict) -> dict:
    """Carry every selected fact's lineage into the assembled snapshot."""
    references = {}
    for ref in [*base['memory_dependencies'], *derived['memory_dependencies']]:
        key = (ref['task_id'], ref['generation'])
        previous = references.get(key)
        if previous is None or 'context_id' in ref:
            references[key] = dict(ref)
    if len(references) > 24:
        raise ValueError('CONTEXT_DEPENDENCY_BUDGET: selected facts exceed 24 references')
    return {**base, 'memory_dependencies': [references[key] for key in sorted(references)]}


def visible(db: sqlite3.Connection, row: sqlite3.Row, cache: dict | None = None) -> bool:
    if row['invalidated']:
        return False
    if not row['memory_scope_json']:
        # Legacy events have unknown lineage. They are manual history only and
        # disappear from runtime replay after a generation/context revocation.
        try:
            binding = capture(db, row['conversation_id'])
            if binding['memory_scope']['generation'] != 0:
                return False
            if table_exists(db, 'chat_context_ids'):
                contexts = db.execute('SELECT COUNT(*) FROM chat_context_ids WHERE task_id=?',
                                      (binding['memory_scope']['task_id'],)).fetchone()[0]
                if contexts > 1:
                    return False  # Unknown legacy lineage cannot survive a rotation.
            return True
        except ValueError:
            return False
    key = (row['conversation_id'], row['memory_scope_json'], row['memory_context_id'], row['memory_dependencies_json'])
    if cache is not None and key in cache:
        return cache[key]
    try:
        validate(db, row['conversation_id'], row_binding(row))
        result = True
    except (ValueError, TypeError):
        result = False
    if cache is not None:
        cache[key] = result
    return result


def project(db: sqlite3.Connection, event: dict, binding: dict, source: str, received_at_ms: int) -> None:
    """Apply one event alongside its journal insert. No I/O or effects here."""
    if source not in SOURCES:
        raise ValueError('Invalid context source')
    old = db.execute('SELECT * FROM runtime_context_runs WHERE conversation_id=? AND run_id=?',
                     (event['conversation_id'], event['run_id'])).fetchone()
    scope_json = canonical(binding['memory_scope'])
    dependencies_json = canonical(binding['memory_dependencies'])
    if old:
        if (old['memory_scope_json'], old['memory_context_id'], old['memory_dependencies_json'], old['context_source']) != (
                scope_json, binding['memory_context_id'], dependencies_json, source):
            raise ValueError('CONTEXT_RUN_CONFLICT: run binding changed')
        if event['seq'] <= old['last_seq']:
            return
    states = {'run.queued': 'queued', 'run.started': 'running', 'run.completed': 'reported_complete',
              'run.failed': 'failed', 'run.unknown': 'unknown', 'run.cancelled': 'cancelled'}
    state = states.get(event['type'], old['reported_state'] if old else 'observed')
    if old and old['reported_state'] in {'cancelled', 'unknown', 'failed'}:
        state = old['reported_state']  # Late success cannot rearm or clear uncertainty.
    db.execute('''INSERT INTO runtime_context_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(conversation_id,run_id) DO UPDATE SET last_seq=excluded.last_seq,
        last_event_id=excluded.last_event_id,last_type=excluded.last_type,
        reported_state=excluded.reported_state,updated_at_ms=excluded.updated_at_ms''',
        (event['conversation_id'], event['run_id'], scope_json, binding['memory_context_id'],
         dependencies_json, source, event['seq'], event['event_id'], event['type'], state, received_at_ms))


def retire(db: sqlite3.Connection, task_ids: list[str], *, legacy_dependents: list[str] | None = None) -> dict[str, int]:
    """Remove reusable event content within ChatStore's existing transaction.

    Minimal envelopes/counters remain as tombstones; effect journals are untouched.
    This is logical erasure, not a claim about SQLite pages, WAL or external copies.
    """
    if not table_exists(db, 'runtime_events'):
        return {'events_retired': 0, 'projections_removed': 0}
    identifiers = [identifier(value) for value in task_ids]
    if not identifiers:
        return {'events_retired': 0, 'projections_removed': 0}
    columns = {row[1] for row in db.execute('PRAGMA table_info(runtime_events)')}
    if 'invalidated' not in columns:
        # A ChatStore may open a database before EventHub's additive migration.
        count = db.execute('DELETE FROM runtime_events WHERE conversation_id IN (SELECT value FROM json_each(?))',
                           (canonical(identifiers),)).rowcount
        return {'events_retired': count, 'projections_removed': 0}
    legacy = [identifier(value) for value in (legacy_dependents or [])]
    where = '''conversation_id IN (SELECT value FROM json_each(?))
        OR json_extract(memory_scope_json,'$.task_id') IN (SELECT value FROM json_each(?))
        OR EXISTS (SELECT 1 FROM json_each(memory_dependencies_json) d
            WHERE json_extract(d.value,'$.task_id') IN (SELECT value FROM json_each(?)))
        OR (context_source IS NULL AND conversation_id IN (SELECT value FROM json_each(?)))'''
    params = (canonical(identifiers),) * 3 + (canonical(legacy),)
    count = db.execute('UPDATE runtime_events SET invalidated=1, '
                       "event_json=json_set(event_json,'$.payload',json('{}')) WHERE invalidated=0 AND (" + where + ')', params).rowcount
    removed = 0
    if table_exists(db, 'runtime_context_runs'):
        removed = db.execute('DELETE FROM runtime_context_runs WHERE ' + where, params).rowcount
    if table_exists(db, 'runtime_run_bindings'):
        db.execute('UPDATE runtime_run_bindings SET retired=1 WHERE retired=0 AND (' + where + ')', params)
    checkpoints = 0
    if table_exists(db, 'runtime_mission_watches'):
        db.execute('DELETE FROM runtime_mission_watches WHERE conversation_id IN (SELECT value FROM json_each(?)) '
            "OR json_extract(binding_json,'$.memory_scope.task_id') IN (SELECT value FROM json_each(?)) "
            "OR EXISTS (SELECT 1 FROM json_each(json_extract(binding_json,'$.memory_dependencies')) d "
            "WHERE json_extract(d.value,'$.task_id') IN (SELECT value FROM json_each(?)))", params[:3])
    if table_exists(db, 'runtime_mission_checkpoints'):
        checkpoint_where = where.split('OR (context_source IS NULL')[0]
        checkpoints = db.execute("UPDATE runtime_mission_checkpoints SET invalidated=1,checkpoint_json='{}',checkpoint_sha256='' "
                                 'WHERE invalidated=0 AND (' + checkpoint_where + ')', params[:3]).rowcount
    return {'events_retired': count, 'projections_removed': removed, 'checkpoints_retired': checkpoints}


def encode_cursor(value: dict) -> str:
    return base64.urlsafe_b64encode(canonical(value).encode()).decode().rstrip('=')


def decode_cursor(value: Any) -> dict:
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError('Invalid context cursor')
    try:
        decoded = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
        result = json.loads(decoded)
    except (ValueError, UnicodeError) as exc:
        raise ValueError('Invalid context cursor') from exc
    if not isinstance(result, dict) or set(result) != {'v', 'binding', 'after', 'through'} or type(result['v']) is not int or result['v'] != 1:
        raise ValueError('Invalid context cursor')
    if type(result['after']) is not int or type(result['through']) is not int or not 0 <= result['after'] <= result['through']:
        raise ValueError('Invalid context cursor range')
    return result
