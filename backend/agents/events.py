"""Transactional EventHub with Per-Conversation Monotonic Sequence, SSE Last-Event-ID Replay & Flight Recorder (PR-17 / ORCH-03 / E2E-11).

Enforces Invariants:
- ORCH-03: Every RuntimeEvent v1 has a strictly monotonic per-conversation integer seq (1, 2, 3...).
  SSE reconnection via Last-Event-ID replays exact gapless events or falls back to a consistent snapshot
  when the requested seq was pruned.
- E2E-11: Flight Recorder exports the full causal trace of events and receipts with automatic secret redaction.
"""
from __future__ import annotations

from contextlib import closing
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any
import uuid

from . import context as runtime_context
from . import overseer
from . import continuity

ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,160}$')
CHANNEL_RE = re.compile(r'^[a-z0-9_.:-]{1,64}$')
MAX_PAYLOAD_BYTES = 256 * 1024
MAX_PAYLOAD_NODES = 4096
MAX_PAYLOAD_DEPTH = 32
VALID_EVENT_TYPES = frozenset({
    'nexus.plan.completed',
    'reminder.due',
    'agent.created',
    'agent.updated',
    'run.queued',
    'run.started',
    'task.started',
    'task.progress',
    'task.completed',
    'task.failed',
    'task.cancelled',
    'task.unknown',
    'operation.prepared',
    'operation.reconciled',
    'tool.prepared',
    'approval.requested',
    'approval.resolved',
    'tool.dispatched',
    'tool.verified',
    'artifact.created',
    'handoff.created',
    'handoff.completed',
    'budget.exceeded',
    'guardian.blocked',
    'run.failed',
    'run.unknown',
    'run.completed',
    'run.cancelled',
})
SECRET_KEY_SUBSTRINGS = ('api_key', 'secret', 'token', 'password', 'authorization', 'dpapi', 'private_key')
SECRET_VALUE_RE = re.compile(r'(sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{12,}|AIzaSy[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._-]{12,})')


class RuntimeEventValidationError(ValueError):
    """Raised when a RuntimeEvent payload violates schemas/runtime-event.schema.json."""


def _canonical_payload(value: Any) -> str:
    """Bound untrusted JSON before recursive copying, redaction or persistence."""
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if nodes > MAX_PAYLOAD_NODES or depth > MAX_PAYLOAD_DEPTH:
            raise RuntimeEventValidationError('RuntimeEvent payload exceeds structural limits')
        if isinstance(item, (dict, list)):
            if len(item) > MAX_PAYLOAD_NODES:
                raise RuntimeEventValidationError('RuntimeEvent payload exceeds structural limits')
            if isinstance(item, dict):
                if any(not isinstance(key, str) for key in item):
                    raise RuntimeEventValidationError('RuntimeEvent payload keys must be strings')
                pending.extend((key, depth + 1) for key in item)
                pending.extend((child, depth + 1) for child in item.values())
            else:
                pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            if len(item) > MAX_PAYLOAD_BYTES:
                raise RuntimeEventValidationError('RuntimeEvent payload exceeds byte limit')
        elif item is None or type(item) in (bool, int):
            pass
        elif type(item) is float and math.isfinite(item):
            pass
        else:
            raise RuntimeEventValidationError('RuntimeEvent payload must contain finite JSON values')
    try:
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        if len(encoded.encode('utf-8')) > MAX_PAYLOAD_BYTES:
            raise RuntimeEventValidationError('RuntimeEvent payload exceeds byte limit')
        return encoded
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise RuntimeEventValidationError('RuntimeEvent payload is not bounded JSON') from exc


class _NullClosing:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


def redact_secrets(value: Any) -> Any:
    """Recursively redact sensitive keys and raw credential tokens from event payloads (E2E-11)."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            k_lower = str(k).lower()
            if any(sub in k_lower for sub in SECRET_KEY_SUBSTRINGS):
                cleaned[k] = '[REDACTED_SECRET]'
            else:
                cleaned[k] = redact_secrets(v)
        return cleaned
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, str):
        return SECRET_VALUE_RE.sub('[REDACTED_TOKEN]', value)
    return value


def validate_runtime_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Strictly validate a RuntimeEvent v1 against schemas/runtime-event.schema.json."""
    if not isinstance(payload, dict):
        raise RuntimeEventValidationError('RuntimeEvent must be a JSON object')

    required = {
        'schema_version',
        'event_id',
        'seq',
        'conversation_id',
        'run_id',
        'agent_id',
        'type',
        'timestamp',
        'payload',
    }
    optional = {'correlation_id', 'causation_id', 'operation_id', 'task_id', 'channel'}
    missing = required - set(payload.keys())
    if missing:
        raise RuntimeEventValidationError(f'Missing required RuntimeEvent fields: {sorted(missing)}')
    unknown = set(payload.keys()) - (required | optional)
    if unknown:
        raise RuntimeEventValidationError(f'Unknown RuntimeEvent fields: {sorted(unknown)}')

    if payload.get('schema_version') != '1.0':
        raise RuntimeEventValidationError("schema_version must be '1.0'")

    for field in ('event_id', 'conversation_id', 'run_id', 'agent_id'):
        val = payload.get(field)
        if not isinstance(val, str) or not ID_RE.fullmatch(val):
            raise RuntimeEventValidationError(f'Invalid {field}: {val!r}')
    for field in ('correlation_id', 'causation_id', 'operation_id', 'task_id'):
        if field in payload and payload[field] is not None:
            val = payload[field]
            if not isinstance(val, str) or not ID_RE.fullmatch(val):
                raise RuntimeEventValidationError(f'Invalid {field}: {val!r}')
    if 'channel' in payload and payload['channel'] is not None:
        ch = payload['channel']
        if not isinstance(ch, str) or not CHANNEL_RE.fullmatch(ch):
            raise RuntimeEventValidationError(f'Invalid channel: {ch!r}')

    seq = payload.get('seq')
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise RuntimeEventValidationError('seq must be an integer >= 1')

    if not isinstance(payload.get('type'), str) or payload['type'] not in VALID_EVENT_TYPES:
        raise RuntimeEventValidationError(f"Invalid event type: {payload.get('type')!r}")

    ts = payload.get('timestamp')
    if not isinstance(ts, str) or len(ts) > 64:
        raise RuntimeEventValidationError('timestamp must be an ISO-8601 string')
    try:
        parsed = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        if 'T' not in ts or parsed.tzinfo is None:
            raise ValueError('Missing time or UTC offset')
    except ValueError as exc:
        raise RuntimeEventValidationError('timestamp must include ISO-8601 time and UTC offset') from exc

    ev_payload = payload.get('payload')
    if not isinstance(ev_payload, dict) or len(ev_payload) > 48:
        raise RuntimeEventValidationError('payload must be a JSON object with <= 48 properties')
    _canonical_payload(ev_payload)

    return copy.deepcopy(payload)


class EventHub:
    """SQLite-backed transactional event hub with per-conversation monotonic sequence & SSE replay (ORCH-03)."""

    def __init__(self, db_path: str | Path = ':memory:', *, clock=None):
        self.db_path = str(db_path)
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.lock = threading.RLock()
        self._persistent_conn: sqlite3.Connection | None = None
        if self.db_path == ':memory:':
            self._persistent_conn = sqlite3.connect(':memory:', check_same_thread=False, cached_statements=0)
            self._persistent_conn.row_factory = sqlite3.Row
        self._init_schema()

    def _connect(self):
        if self._persistent_conn is not None:
            return _NullClosing(self._persistent_conn)
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        conn.row_factory = sqlite3.Row
        return closing(conn)

    def _init_schema(self) -> None:
        with self.lock, self._connect() as db:
            with db:
                db.executescript(
                    '''
                    CREATE TABLE IF NOT EXISTS runtime_events (
                        event_id TEXT PRIMARY KEY,
                        conversation_id TEXT NOT NULL,
                        seq INTEGER NOT NULL CHECK(seq >= 1),
                        run_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        type TEXT NOT NULL,
                        event_json TEXT NOT NULL,
                        created_at_ms INTEGER NOT NULL,
                        UNIQUE(conversation_id, seq)
                    );
                    CREATE INDEX IF NOT EXISTS idx_runtime_events_conv_seq
                        ON runtime_events(conversation_id, seq);

                    CREATE TABLE IF NOT EXISTS runtime_event_counters (
                        conversation_id TEXT PRIMARY KEY,
                        last_seq INTEGER NOT NULL DEFAULT 0,
                        min_retained_seq INTEGER NOT NULL DEFAULT 1
                    );

                    CREATE TABLE IF NOT EXISTS runtime_event_outbox (
                        outbox_id TEXT PRIMARY KEY,
                        conversation_id TEXT NOT NULL,
                        run_id TEXT NOT NULL,
                        agent_id TEXT NOT NULL,
                        type TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        event_id TEXT,
                        correlation_id TEXT,
                        causation_id TEXT,
                        operation_id TEXT,
                        task_id TEXT,
                        channel TEXT,
                        memory_scope_json TEXT,
                        memory_context_id TEXT,
                        memory_dependencies_json TEXT,
                        context_source TEXT,
                        created_at_ms INTEGER NOT NULL,
                        published_seq INTEGER
                    );
                    CREATE INDEX IF NOT EXISTS idx_runtime_event_outbox_pending
                        ON runtime_event_outbox(published_seq, created_at_ms);
                    '''
                )
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE INDEX IF NOT EXISTS runtime_event_run_seq '
                           'ON runtime_events(conversation_id,run_id,seq)')
                ev_cols = {row['name'] for row in db.execute('PRAGMA table_info(runtime_events)')}
                for col in ('correlation_id', 'causation_id', 'operation_id', 'task_id', 'channel'):
                    if col not in ev_cols:
                        db.execute(f'ALTER TABLE runtime_events ADD COLUMN {col} TEXT')
                runtime_context.initialize(db)
                continuity.initialize(db)

    def close(self) -> None:
        with self.lock:
            if self._persistent_conn is not None:
                self._persistent_conn.close()
                self._persistent_conn = None

    def capture_context(self, conversation_id: str) -> dict[str, Any]:
        """Capture server-owned memory references at admission, without effects."""
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return runtime_context.capture(db, conversation_id)

    def validate_context(self, conversation_id: str, binding: dict[str, Any]) -> None:
        """Call immediately before using captured context; never replace it silently."""
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            runtime_context.validate(db, conversation_id, binding)

    def run_context(self, conversation_id: str, run_id: str) -> dict[str, Any]:
        """Recover a run's original binding; capture only genuinely new admission."""
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return self._read_run_context(db, conversation_id, run_id, require_binding=False)

    def require_run_context(self, conversation_id: str, run_id: str, *, transaction=None) -> dict[str, Any]:
        """Validate an admitted run, optionally inside the shared journal's write transaction."""
        if transaction is not None:
            return self._read_run_context(transaction, conversation_id, run_id, require_binding=True)
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return self._read_run_context(db, conversation_id, run_id, require_binding=True)

    @staticmethod
    def _validate_event_context(db, conversation_id: str, binding: dict[str, Any]) -> dict[str, Any]:
        try:
            return runtime_context.validate(db, conversation_id, binding)
        except json.JSONDecodeError:
            raise
        except ValueError as exc:
            raise RuntimeEventValidationError(str(exc)) from exc

    @staticmethod
    def _read_run_context(db, conversation_id: str, run_id: str, *, require_binding: bool) -> dict[str, Any]:
        runtime_context.identifier(run_id)
        row = db.execute('SELECT * FROM runtime_run_bindings WHERE conversation_id=? AND run_id=?',
                         (conversation_id, run_id)).fetchone()
        if row:
            if row['retired']:
                raise RuntimeEventValidationError('MEMORY_REVOKED: run content was retired')
            return EventHub._validate_event_context(db, conversation_id, runtime_context.row_binding(row))
        if require_binding or db.execute(
                'SELECT 1 FROM runtime_events WHERE conversation_id=? AND run_id=? LIMIT 1',
                (conversation_id, run_id)).fetchone():
            raise RuntimeEventValidationError('LEGACY_CONTEXT_UNATTRIBUTED: existing run requires manual reconciliation')
        return runtime_context.capture(db, conversation_id)

    def context_snapshot(self, conversation_id: str, *, event_context: dict[str, Any],
                         limit: int = 32) -> dict[str, Any]:
        """Return bounded metadata for the exact owner, with explicit partial coverage."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise RuntimeEventValidationError('Context limit must be between 1 and 100')
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            binding = runtime_context.validate(db, conversation_id, event_context)
            owner = binding['memory_scope']['task_id']
            rows = db.execute("SELECT * FROM runtime_context_runs WHERE json_extract(memory_scope_json,'$.task_id')=? "
                              'ORDER BY updated_at_ms DESC,conversation_id,run_id LIMIT ?', (owner, limit + 1)).fetchall()
            runs, lineage_limited = [], False
            for row in rows[:limit]:
                try:
                    captured = runtime_context.validate(db, row['conversation_id'], runtime_context.row_binding(row))
                except ValueError:
                    continue
                try:
                    combined = runtime_context.merge_bindings(binding, captured)
                except ValueError:
                    lineage_limited = True
                    continue
                runs.append({key: row[key] for key in ('conversation_id', 'run_id', 'context_source', 'last_seq',
                                                      'last_event_id', 'last_type', 'reported_state', 'updated_at_ms')} |
                            {'verification_status': 'unverified', 'coverage': 'partial',
                             'memory_dependencies': captured['memory_dependencies']})
                binding = combined
            return {'schema_version': '1.0', 'conversation_id': conversation_id, **binding,
                    'generated_at_ms': self.clock(), 'runs': runs, 'limit_reached': len(rows) > limit or lineage_limited,
                    'coverage': 'partial', 'contains_frames': False, 'grants_permissions': False}

    def supervision_snapshot(self, conversation_id: str, *, event_context: dict[str, Any],
                             limit: int = 32, stall_after_ms: int = 300000) -> dict[str, Any]:
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return overseer.snapshot(db, conversation_id, event_context, now_ms=self.clock(),
                                     limit=limit, stall_after_ms=stall_after_ms)

    def save_checkpoint(self, conversation_id: str, *, event_context: dict[str, Any], checkpoint_id: str,
                        run_id: str, expected_goal_hash: str, expected_graph_version: int) -> dict[str, Any]:
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN IMMEDIATE')
            return continuity.save(db, conversation_id, event_context, checkpoint_id=checkpoint_id, run_id=run_id,
                                   expected_goal_hash=expected_goal_hash, expected_graph_version=expected_graph_version,
                                   now_ms=self.clock())

    def load_checkpoint(self, conversation_id: str, *, event_context: dict[str, Any], checkpoint_id: str) -> dict[str, Any]:
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return continuity.load(db, conversation_id, event_context, checkpoint_id)

    def reconcile_checkpoint(self, conversation_id: str, *, event_context: dict[str, Any], checkpoint_id: str,
                             expected_checkpoint_sha256: str) -> dict[str, Any]:
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return continuity.reconcile(db, conversation_id, event_context, checkpoint_id=checkpoint_id,
                                         expected_checkpoint_sha256=expected_checkpoint_sha256)

    def prepare_context_handoff(self, conversation_id: str, *, event_context: dict[str, Any], checkpoint_id: str,
                                expected_checkpoint_sha256: str, target: dict[str, Any]) -> dict[str, Any]:
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            return continuity.prepare_handoff(db, conversation_id, event_context, checkpoint_id=checkpoint_id,
                                               expected_checkpoint_sha256=expected_checkpoint_sha256, target=target)

    def context_events_page(self, conversation_id: str, *, event_context: dict[str, Any],
                            cursor: str | None = None, limit: int = 50,
                            max_bytes: int = 512 * 1024) -> dict[str, Any]:
        """Bounded replay for scoped consumers. A cursor is never an authorization."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise RuntimeEventValidationError('Context page limit must be between 1 and 100')
        if type(max_bytes) is not int or not 64 * 1024 <= max_bytes <= 1024 * 1024:
            raise RuntimeEventValidationError('Context page byte budget is invalid')
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN')
            binding = runtime_context.validate(db, conversation_id, event_context)
            fingerprint = hashlib.sha256(runtime_context.canonical({'conversation_id': conversation_id, **binding}).encode()).hexdigest()
            counter = db.execute('SELECT * FROM runtime_event_counters WHERE conversation_id=?', (conversation_id,)).fetchone()
            latest = int(counter['last_seq']) if counter else 0
            minimum = int(counter['min_retained_seq']) if counter else 1
            after, through = 0, latest
            if cursor is not None:
                decoded = runtime_context.decode_cursor(cursor)
                if decoded['binding'] != fingerprint or decoded['through'] > latest:
                    raise RuntimeEventValidationError('CONTEXT_CURSOR_STALE: scope or stream changed')
                after, through = decoded['after'], decoded['through']
            events, size, scanned = [], 0, after
            selected_binding = binding
            cache: dict = {}
            rows = db.execute('SELECT * FROM runtime_events WHERE conversation_id=? AND seq>? AND seq<=? '
                              'ORDER BY seq LIMIT ?', (conversation_id, after, through, limit * 4))
            for row in rows:
                if row['context_source'] is None or not runtime_context.visible(db, row, cache):
                    scanned = row['seq']
                    continue
                event = json.loads(row['event_json'])
                combined = runtime_context.merge_bindings(selected_binding, runtime_context.row_binding(row))
                event_size = len(json.dumps(event, ensure_ascii=False).encode('utf-8'))
                if size + event_size > max_bytes:
                    if not events:
                        raise RuntimeEventValidationError('CONTEXT_EVENT_TOO_LARGE: increase the page byte budget')
                    break
                events.append(event)
                selected_binding = combined
                size += event_size
                scanned = row['seq']
                if len(events) == limit:
                    break
            more = db.execute('SELECT 1 FROM runtime_events WHERE conversation_id=? AND seq>? AND seq<=? LIMIT 1',
                              (conversation_id, scanned, through)).fetchone() is not None
            next_cursor = runtime_context.encode_cursor({'v': 1, 'binding': fingerprint, 'after': scanned,
                                                          'through': through}) if more else None
            return {'schema_version': '1.0', 'conversation_id': conversation_id, 'events': events,
                    **selected_binding,
                    'next_cursor': next_cursor, 'has_more': more, 'through_seq': through,
                    'snapshot_required': after + 1 < minimum, 'coverage': 'partial', 'payload_bytes': size}

    def rebuild_context(self, conversation_id: str, *, event_context: dict[str, Any],
                        max_events: int = 10000) -> dict[str, Any]:
        """Rebuild only a projection from retained evidence; never redispatch tools."""
        if type(max_events) is not int or not 1 <= max_events <= 10000:
            raise RuntimeEventValidationError('Invalid context recovery budget')
        with self.lock, self._connect() as db, db:
            db.execute('BEGIN IMMEDIATE')
            binding = runtime_context.validate(db, conversation_id, event_context)
            owner = binding['memory_scope']['task_id']
            total = db.execute("SELECT COUNT(*) FROM runtime_events WHERE json_extract(memory_scope_json,'$.task_id')=? "
                               'AND context_source IS NOT NULL AND invalidated=0', (owner,)).fetchone()[0]
            if total > max_events:
                raise RuntimeEventValidationError('CONTEXT_RECOVERY_BUDGET: retained history needs a bounded migration')
            db.execute("DELETE FROM runtime_context_runs WHERE json_extract(memory_scope_json,'$.task_id')=?", (owner,))
            count, cache = 0, {}
            rows = db.execute("SELECT * FROM runtime_events WHERE json_extract(memory_scope_json,'$.task_id')=? "
                              'AND context_source IS NOT NULL AND invalidated=0 ORDER BY conversation_id,seq', (owner,))
            for row in rows:
                if runtime_context.visible(db, row, cache):
                    runtime_context.project(db, json.loads(row['event_json']), runtime_context.row_binding(row),
                                            row['context_source'], row['created_at_ms'])
                    count += 1
            return {'replayed_events': count, 'effects_dispatched': 0, 'coverage': 'partial'}

    def _resolve_event_binding(
        self,
        db: sqlite3.Connection,
        conversation_id: str,
        run_id: str,
        event_context: dict[str, Any] | None,
        context_source: str | None,
    ) -> tuple[dict[str, Any], str | None]:
        bound_row = db.execute('SELECT * FROM runtime_run_bindings WHERE conversation_id=? AND run_id=?',
                               (conversation_id, run_id)).fetchone()
        if bound_row and bound_row['retired']:
            raise RuntimeEventValidationError('MEMORY_REVOKED: original run admission was retired')
        if not bound_row and db.execute('SELECT 1 FROM runtime_events WHERE conversation_id=? AND run_id=? LIMIT 1',
                                         (conversation_id, run_id)).fetchone():
            raise RuntimeEventValidationError('LEGACY_CONTEXT_UNATTRIBUTED: existing run requires manual reconciliation')
        if event_context is None and bound_row:
            event_context = runtime_context.row_binding(bound_row)
            if context_source is None:
                context_source = bound_row['context_source']
        if event_context is None:
            event_context = runtime_context.capture(db, conversation_id)
            if event_context['memory_scope']['generation'] != 0:
                raise RuntimeEventValidationError('MEMORY_CONTEXT_REQUIRED: capture new work explicitly')
        binding = self._validate_event_context(db, conversation_id, event_context)
        if context_source is not None and context_source not in runtime_context.SOURCES:
            raise RuntimeEventValidationError('Invalid context source')
        runtime_context.bind_run(db, conversation_id, run_id, binding, context_source)
        return binding, context_source

    def _insert_event_in_tx(
        self,
        db: sqlite3.Connection,
        *,
        conversation_id: str,
        run_id: str,
        agent_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        event_id: str | None = None,
        event_context: dict[str, Any] | None = None,
        context_source: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        operation_id: str | None = None,
        task_id: str | None = None,
        channel: str | None = None,
        now_ms: int | None = None,
    ) -> dict[str, Any]:
        ts_ms = self.clock() if now_ms is None else int(now_ms)
        ts_iso = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        causal_fields = {
            k: v for k, v in (
                ('correlation_id', correlation_id),
                ('causation_id', causation_id),
                ('operation_id', operation_id),
                ('task_id', task_id),
                ('channel', channel),
            ) if v is not None
        }
        validated = validate_runtime_event({
            'schema_version': '1.0', 'event_id': event_id if event_id is not None else 'pending',
            'seq': 1, 'conversation_id': conversation_id, 'run_id': run_id,
            'agent_id': agent_id, 'type': event_type, 'timestamp': ts_iso,
            'payload': {} if payload is None else payload,
            **causal_fields,
        })
        safe_payload = redact_secrets(validated['payload'])
        binding, context_source = self._resolve_event_binding(
            db, conversation_id, run_id, event_context, context_source
        )
        if event_id is not None:
            existing = db.execute('SELECT * FROM runtime_events WHERE event_id=?', (event_id,)).fetchone()
            if existing:
                if not runtime_context.visible(db, existing):
                    raise RuntimeEventValidationError('MEMORY_REVOKED: original event is no longer reusable')
                if existing['memory_scope_json'] and (
                    runtime_context.canonical(runtime_context.row_binding(existing)) != runtime_context.canonical(binding)
                    or existing['context_source'] != context_source
                ):
                    raise RuntimeEventValidationError('EVENT_ID_CONFLICT: event context differs')
                original = json.loads(existing['event_json'])
                fields = ('conversation_id', 'run_id', 'agent_id', 'type', 'payload')
                incoming = dict(validated, payload=safe_payload)
                old = json.dumps({key: original[key] for key in fields}, sort_keys=True,
                                 ensure_ascii=False, separators=(',', ':'))
                new = json.dumps({key: incoming[key] for key in fields}, sort_keys=True,
                                 ensure_ascii=False, separators=(',', ':'))
                if old != new:
                    raise RuntimeEventValidationError('EVENT_ID_CONFLICT: retained event content differs')
                return original
        row = db.execute(
            'SELECT last_seq, min_retained_seq FROM runtime_event_counters WHERE conversation_id=?',
            (conversation_id,),
        ).fetchone()
        next_seq = (int(row['last_seq']) + 1) if row else 1
        min_retained = int(row['min_retained_seq']) if row else 1
        db.execute(
            'INSERT OR REPLACE INTO runtime_event_counters (conversation_id, last_seq, min_retained_seq) VALUES (?, ?, ?)',
            (conversation_id, next_seq, min_retained),
        )
        ev_id = event_id if event_id is not None else f'evt-{conversation_id}-{next_seq}'
        if event_id is None and len(ev_id) > 160:
            ev_id = f'evt-{hashlib.sha256(conversation_id.encode()).hexdigest()}-{next_seq}'
        if event_id is None and db.execute('SELECT 1 FROM runtime_events WHERE event_id=?', (ev_id,)).fetchone():
            ev_id = f'evt-{uuid.uuid4().hex}'
        event_obj = validate_runtime_event(
            {
                'schema_version': '1.0',
                'event_id': ev_id,
                'seq': next_seq,
                'conversation_id': conversation_id,
                'run_id': run_id,
                'agent_id': agent_id,
                'type': event_type,
                'timestamp': ts_iso,
                'payload': safe_payload,
                **causal_fields,
            }
        )
        db.execute(
            '''
            INSERT INTO runtime_events
                (event_id, conversation_id, seq, run_id, agent_id, type, event_json, created_at_ms,
                 memory_scope_json, memory_context_id, memory_dependencies_json, context_source,
                 correlation_id, causation_id, operation_id, task_id, channel)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                ev_id,
                conversation_id,
                next_seq,
                run_id,
                agent_id,
                event_type,
                json.dumps(event_obj, ensure_ascii=False),
                ts_ms,
                runtime_context.canonical(binding['memory_scope']),
                binding['memory_context_id'],
                runtime_context.canonical(binding['memory_dependencies']),
                context_source,
                correlation_id,
                causation_id,
                operation_id,
                task_id,
                channel,
            ),
        )
        if context_source is not None:
            runtime_context.project(db, event_obj, binding, context_source, ts_ms)
        return event_obj

    def enqueue_outbox(
        self,
        db: sqlite3.Connection,
        *,
        outbox_id: str | None = None,
        conversation_id: str,
        run_id: str,
        agent_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        event_id: str | None = None,
        event_context: dict[str, Any] | None = None,
        context_source: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        operation_id: str | None = None,
        task_id: str | None = None,
        channel: str | None = None,
    ) -> str:
        """Persist a validated, redacted outbox entry inside the caller's write transaction."""
        now_ms = self.clock()
        ts_iso = datetime.fromtimestamp(now_ms / 1000.0, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        causal_fields = {
            k: v for k, v in (
                ('correlation_id', correlation_id),
                ('causation_id', causation_id),
                ('operation_id', operation_id),
                ('task_id', task_id),
                ('channel', channel),
            ) if v is not None
        }
        validated = validate_runtime_event({
            'schema_version': '1.0', 'event_id': event_id if event_id is not None else 'pending',
            'seq': 1, 'conversation_id': conversation_id, 'run_id': run_id,
            'agent_id': agent_id, 'type': event_type, 'timestamp': ts_iso,
            'payload': {} if payload is None else payload,
            **causal_fields,
        })
        safe_payload = redact_secrets(validated['payload'])
        binding, context_source = self._resolve_event_binding(
            db, conversation_id, run_id, event_context, context_source
        )
        oid = outbox_id or f'outbox-{uuid.uuid4().hex}'
        db.execute(
            '''
            INSERT INTO runtime_event_outbox (
                outbox_id, conversation_id, run_id, agent_id, type, payload_json, event_id,
                correlation_id, causation_id, operation_id, task_id, channel,
                memory_scope_json, memory_context_id, memory_dependencies_json, context_source,
                created_at_ms, published_seq
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            ''',
            (
                oid, conversation_id, run_id, agent_id, event_type,
                json.dumps(safe_payload, ensure_ascii=False), event_id,
                correlation_id, causation_id, operation_id, task_id, channel,
                runtime_context.canonical(binding['memory_scope']),
                binding['memory_context_id'],
                runtime_context.canonical(binding['memory_dependencies']),
                context_source,
                now_ms,
            ),
        )
        return oid

    def _flush_outbox_in_tx(
        self,
        db: sqlite3.Connection,
        *,
        conversation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if conversation_id is not None:
            pending = db.execute(
                'SELECT * FROM runtime_event_outbox WHERE published_seq IS NULL AND conversation_id=? '
                'ORDER BY created_at_ms ASC, rowid ASC',
                (conversation_id,),
            ).fetchall()
        else:
            pending = db.execute(
                'SELECT * FROM runtime_event_outbox WHERE published_seq IS NULL '
                'ORDER BY created_at_ms ASC, rowid ASC'
            ).fetchall()
        flushed: list[dict[str, Any]] = []
        for row in pending:
            binding = runtime_context.row_binding(row) if row['memory_scope_json'] else None
            try:
                ev = self._insert_event_in_tx(
                    db,
                    conversation_id=row['conversation_id'],
                    run_id=row['run_id'],
                    agent_id=row['agent_id'],
                    event_type=row['type'],
                    payload=json.loads(row['payload_json']),
                    event_id=row['event_id'],
                    event_context=binding,
                    context_source=row['context_source'],
                    correlation_id=row['correlation_id'],
                    causation_id=row['causation_id'],
                    operation_id=row['operation_id'],
                    task_id=row['task_id'],
                    channel=row['channel'],
                    now_ms=row['created_at_ms'],
                )
                db.execute(
                    'UPDATE runtime_event_outbox SET published_seq=? WHERE outbox_id=?',
                    (ev['seq'], row['outbox_id']),
                )
                flushed.append(ev)
            except RuntimeEventValidationError:
                db.execute(
                    'UPDATE runtime_event_outbox SET published_seq=-1 WHERE outbox_id=?',
                    (row['outbox_id'],),
                )
        return flushed

    def flush_outbox(self, *, conversation_id: str | None = None) -> list[dict[str, Any]]:
        """Flush committed outbox rows into runtime_events with monotonic sequence numbers."""
        with self.lock, self._connect() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                return self._flush_outbox_in_tx(db, conversation_id=conversation_id)

    def publish_event(
        self,
        *,
        conversation_id: str,
        run_id: str,
        agent_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
        event_id: str | None = None,
        event_context: dict[str, Any] | None = None,
        context_source: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        operation_id: str | None = None,
        task_id: str | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        """Atomically publish, or return an identical retained event's original receipt.

        Explicit IDs are compared after redaction, excluding server sequence/time.
        Deduplication covers retained events only; pruning ends that guarantee.
        This journal is not an authority to retry an external effect.
        """
        with self.lock, self._connect() as db:
            with db:
                # RLock protects one hub only. Acquire the database write lock
                # before reading counters so separate hubs/processes serialize.
                db.execute('BEGIN IMMEDIATE')
                self._flush_outbox_in_tx(db, conversation_id=conversation_id)
                return self._insert_event_in_tx(
                    db,
                    conversation_id=conversation_id,
                    run_id=run_id,
                    agent_id=agent_id,
                    event_type=event_type,
                    payload=payload,
                    event_id=event_id,
                    event_context=event_context,
                    context_source=context_source,
                    correlation_id=correlation_id,
                    causation_id=causation_id,
                    operation_id=operation_id,
                    task_id=task_id,
                    channel=channel,
                )

    def prune_events_before(self, conversation_id: str, min_retained_seq: int) -> None:
        """Advance retention atomically; never advertise history that no longer exists."""
        if type(min_retained_seq) is not int or min_retained_seq < 1:
            raise RuntimeEventValidationError('min_retained_seq must be an integer >= 1')
        with self.lock, self._connect() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                counter = db.execute('SELECT last_seq, min_retained_seq FROM runtime_event_counters '
                                     'WHERE conversation_id=?', (conversation_id,)).fetchone()
                if not counter:
                    if min_retained_seq != 1:
                        raise RuntimeEventValidationError('Cannot prune an unknown event stream')
                    return
                if not int(counter['min_retained_seq']) <= min_retained_seq <= int(counter['last_seq']) + 1:
                    raise RuntimeEventValidationError('Retention watermark cannot move backward or beyond the stream')
                db.execute(
                    'DELETE FROM runtime_events WHERE conversation_id=? AND seq < ?',
                    (conversation_id, int(min_retained_seq)),
                )
                db.execute(
                    'UPDATE runtime_event_counters SET min_retained_seq=? WHERE conversation_id=?',
                    (int(min_retained_seq), conversation_id),
                )

    def replay_sse(
        self,
        conversation_id: str,
        *,
        last_event_id: int | str | None = None,
    ) -> dict[str, Any]:
        """Replay gapless events after Last-Event-ID, or return a snapshot fallback if pruned (ORCH-03)."""
        with self.lock, self._connect() as db:
            has_pending = db.execute(
                'SELECT 1 FROM runtime_event_outbox WHERE published_seq IS NULL AND conversation_id=? LIMIT 1',
                (conversation_id,),
            ).fetchone() is not None
            if has_pending:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    self._flush_outbox_in_tx(db, conversation_id=conversation_id)
            with db:
                # A read transaction binds cursor, watermark and rows to one
                # SQLite snapshot, including when another process prunes.
                db.execute('BEGIN')
                last_seq = 0
                unknown_cursor = False
                if last_event_id is not None:
                    s_val = str(last_event_id).strip()
                    if s_val.isascii() and s_val.isdigit() and len(s_val) <= 19:
                        last_seq = int(s_val)
                    else:
                        ev_row = db.execute(
                            'SELECT seq FROM runtime_events WHERE conversation_id=? AND event_id=?',
                            (conversation_id, s_val),
                        ).fetchone()
                        unknown_cursor = ev_row is None
                        last_seq = int(ev_row['seq']) if ev_row else 0

                counter = db.execute(
                    'SELECT last_seq, min_retained_seq FROM runtime_event_counters WHERE conversation_id=?',
                    (conversation_id,),
                ).fetchone()
                if not counter:
                    return {'snapshot_required': last_event_id not in (None, 0, '0'),
                            'events': [], 'sse_frames': []}

                min_retained = int(counter['min_retained_seq'])
                latest_seq = int(counter['last_seq'])
                reason = None
                if unknown_cursor:
                    reason = 'requested_last_event_id_unknown'
                elif last_seq > latest_seq:
                    reason = 'requested_last_event_id_ahead_of_stream'
                elif (last_seq + 1) < min_retained:
                    reason = 'requested_last_event_id_was_pruned'
                snapshot_required = reason is not None

                # Numeric cursors may exceed SQLite's signed integer range.
                query_seq = min(last_seq, latest_seq)
                rows = db.execute(
                    '''
                    SELECT * FROM runtime_events
                    WHERE conversation_id=? AND seq > ?
                    ORDER BY seq ASC
                    ''',
                    (conversation_id, query_seq),
                ).fetchall()
                visibility_cache: dict = {}
                events = [json.loads(r['event_json']) for r in rows if runtime_context.visible(db, r, visibility_cache)]
                if reason is None and (
                    len(events) != latest_seq - query_seq
                    or any(event['seq'] != query_seq + index + 1 for index, event in enumerate(events))
                ):
                    reason = 'event_stream_gap'
                    snapshot_required = True

        sse_frames = [
            f"id: {ev['seq']}\nevent: {ev['type']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
            for ev in events
        ]
        result: dict[str, Any] = {
            'conversation_id': conversation_id,
            'last_seq_requested': last_seq,
            'latest_seq': latest_seq,
            'snapshot_required': snapshot_required,
            'events': events,
            'sse_frames': sse_frames,
        }
        if snapshot_required:
            result['snapshot'] = {
                'conversation_id': conversation_id,
                'min_retained_seq': min_retained,
                'latest_seq': latest_seq,
                'reason': reason,
            }
        return result

    def export_flight_recorder(self, conversation_id: str, *, run_id: str | None = None) -> dict[str, Any]:
        """Export a complete, secret-redacted Flight Recorder trace for a conversation/run (E2E-11)."""
        with self.lock, self._connect() as db:
            has_pending = db.execute(
                'SELECT 1 FROM runtime_event_outbox WHERE published_seq IS NULL AND conversation_id=? LIMIT 1',
                (conversation_id,),
            ).fetchone() is not None
            if has_pending:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    self._flush_outbox_in_tx(db, conversation_id=conversation_id)
            with db:
                db.execute('BEGIN')
                if run_id:
                    rows = db.execute(
                        'SELECT * FROM runtime_events WHERE conversation_id=? AND run_id=? ORDER BY seq ASC',
                        (conversation_id, run_id),
                    ).fetchall()
                else:
                    rows = db.execute(
                        'SELECT * FROM runtime_events WHERE conversation_id=? ORDER BY seq ASC',
                        (conversation_id,),
                    ).fetchall()
                visibility_cache: dict = {}
                events = [redact_secrets(json.loads(r['event_json'])) for r in rows if runtime_context.visible(db, r, visibility_cache)]

        return {
            'schema_version': '1.0',
            'conversation_id': conversation_id,
            'run_id': run_id,
            'event_count': len(events),
            'events': events,
            'secrets_redacted': True,
        }

    def retire_task_contexts(
        self,
        task_ids: list[str],
        *,
        legacy_dependents: list[str] | None = None,
    ) -> dict[str, int]:
        """Retire EventHub context projections and pending outbox payloads for forgotten tasks."""
        identifiers = [runtime_context.identifier(value) for value in task_ids if value]
        if not identifiers:
            return {'events_retired': 0, 'projections_removed': 0, 'checkpoints_retired': 0, 'outbox_retired': 0}
        encoded = runtime_context.canonical(identifiers)
        with self.lock, self._connect() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                summary = runtime_context.retire(db, identifiers, legacy_dependents=legacy_dependents)
                outbox_retired = db.execute(
                    '''
                    DELETE FROM runtime_event_outbox
                    WHERE published_seq IS NULL
                      AND (
                          conversation_id IN (SELECT value FROM json_each(?))
                          OR json_extract(memory_scope_json, '$.task_id') IN (SELECT value FROM json_each(?))
                      )
                    ''',
                    (encoded, encoded),
                ).rowcount
        return {**summary, 'outbox_retired': outbox_retired}
