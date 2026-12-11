"""Local reminders in the existing command/state journal; no independent scheduler."""
from contextlib import closing
import datetime as dt
import hashlib
import json
import sqlite3
import time
import uuid
from zoneinfo import ZoneInfo

from backend.agents.context import validate as validate_context


def initialize(db):
    db.execute('''CREATE TABLE IF NOT EXISTS nexus_reminders(reminder_id TEXT PRIMARY KEY,title TEXT NOT NULL,
        due_utc TEXT NOT NULL,timezone TEXT NOT NULL,done INTEGER NOT NULL DEFAULT 0,created_at REAL NOT NULL)''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(nexus_reminders)')}
    for key, kind in {'state': "TEXT NOT NULL DEFAULT 'legacy_unscoped'", 'conversation_id': 'TEXT',
                      'binding_json': 'TEXT', 'action_operation_id': 'TEXT', 'due_at': 'REAL',
                      'delivery_outbox_id': 'TEXT', 'acknowledged_at': 'REAL'}.items():
        if key not in columns:
            db.execute(f'ALTER TABLE nexus_reminders ADD COLUMN {key} {kind}')
    db.execute('CREATE INDEX IF NOT EXISTS nexus_reminders_due ON nexus_reminders(state,due_at,reminder_id)')
    db.execute('CREATE INDEX IF NOT EXISTS nexus_reminders_owner ON nexus_reminders(conversation_id,state,due_at)')


def validate_inputs(inputs, action):
    rid = inputs.get('reminder_id')
    if not isinstance(rid, str) or str(uuid.UUID(rid)) != rid:
        raise ValueError('reminder_id must be a canonical UUID')
    if action == 'cancel':
        if set(inputs) != {'reminder_id'}:
            raise ValueError('Invalid cancellation parameters')
        return
    if set(inputs) != {'reminder_id', 'title', 'due_iso', 'timezone'}:
        raise ValueError('Invalid reminder parameters')
    title = inputs['title']
    if not isinstance(title, str) or not title.strip() or len(title) > 240 or any(ord(c) < 32 for c in title):
        raise ValueError('Reminder title must be 1-240 printable characters')
    zone = ZoneInfo(inputs['timezone'])
    due = dt.datetime.fromisoformat(inputs['due_iso'])
    if due.tzinfo is None:
        raise ValueError('Due time requires an explicit UTC offset; ambiguous wall times are not inferred')
    local = due.astimezone(zone)
    if due.utcoffset() != local.utcoffset() or due.replace(tzinfo=None) != local.replace(tzinfo=None):
        raise ValueError('Due offset and wall time must match the selected timezone')
    if not -5 <= due.timestamp() - time.time() <= 366 * 5 * 86400:
        raise ValueError('Due time must be current or within five years')


def public(row):
    return {key: row[key] for key in ('reminder_id', 'title', 'due_utc', 'timezone', 'state', 'delivery_outbox_id')}


class LocalReminderTool:
    version = '1.0.0'
    description = 'Schedule or cancel a scoped local reminder through the existing command journal.'

    def __init__(self, action):
        self.action, self.name = action, 'local_reminder_' + action

    def verify_preconditions(self, inputs):
        try:
            validate_inputs(inputs, self.action)
            return True, 'Typed local reminder'
        except (ValueError, KeyError, TypeError):
            return False, 'Invalid reminder, time or timezone'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Reminder requires an admitted command')

    def execute_admitted(self, inputs, workspace_root, cancelled, runtime, operation_id):
        from .tools import ToolResult
        validate_inputs(inputs, self.action)
        with closing(sqlite3.connect(runtime.db_path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            initialize(db)
            candidates = db.execute("SELECT operation_id,result_json,expires_at FROM command_runs WHERE state='running'").fetchall()
            rows = [row for row in candidates if 'cmd-' + hashlib.sha256(row['operation_id'].encode()).hexdigest() == operation_id]
            if len(rows) != 1:
                raise PermissionError('REMINDER_COMMAND_ADMISSION_REQUIRED')
            command = json.loads(rows[0]['result_json'])
            if (cancelled.is_set() or command.get('cancel_requested') or time.time() >= rows[0]['expires_at']
                    or command['command_id'] != 'axx.reminder.' + self.action or command['inputs'] != inputs):
                raise PermissionError('REMINDER_COMMAND_CHANGED')
            cid = command.get('conversation_id')
            binding = {key: command.get(key, [] if key == 'memory_dependencies' else None)
                       for key in ('memory_scope', 'memory_context_id', 'memory_dependencies')}
            validate_context(db, cid, binding)
            previous = db.execute('SELECT * FROM nexus_reminders WHERE reminder_id=?', (inputs['reminder_id'],)).fetchone()
            if self.action == 'create':
                if previous:
                    if previous['action_operation_id'] != operation_id:
                        raise PermissionError('REMINDER_ID_ALREADY_OWNED')
                else:
                    due = dt.datetime.fromisoformat(inputs['due_iso']).astimezone(dt.timezone.utc)
                    db.execute('''INSERT INTO nexus_reminders(reminder_id,title,due_utc,timezone,done,created_at,
                        state,conversation_id,binding_json,action_operation_id,due_at) VALUES(?,?,?,?,0,?,'scheduled',?,?,?,?)''',
                        (inputs['reminder_id'], inputs['title'], due.isoformat(), inputs['timezone'], time.time(),
                         cid, json.dumps(binding), operation_id, due.timestamp()))
            else:
                if not previous or previous['conversation_id'] != cid:
                    raise PermissionError('REMINDER_OWNER_MISMATCH')
                validate_context(db, cid, json.loads(previous['binding_json']))
                db.execute("UPDATE nexus_reminders SET state='cancelled',done=1 WHERE reminder_id=?", (inputs['reminder_id'],))
            row = db.execute('SELECT * FROM nexus_reminders WHERE reminder_id=?', (inputs['reminder_id'],)).fetchone()
            return ToolResult(True, output=public(row), evidence={'journal': str(runtime.db_path),
                'reminder_id': inputs['reminder_id'], 'state': row['state'], 'operation_id': operation_id})

    def verify_postconditions(self, inputs, result):
        if not result.success:
            return False, 'Reminder mutation failed'
        with closing(sqlite3.connect(result.evidence['journal'])) as db:
            db.row_factory = sqlite3.Row
            row = db.execute('SELECT * FROM nexus_reminders WHERE reminder_id=?', (inputs['reminder_id'],)).fetchone()
            good = bool(row and (row['action_operation_id'] == result.evidence['operation_id'] if self.action == 'create' else row['state'] == 'cancelled'))
            return good, 'Independent persisted reminder readback' if good else 'Reminder receipt changed'
