"""Anticipation engine (Discreto / Copiloto / Full) and M15 / SOURCE_PLANNING_READY gate."""
from __future__ import annotations

from typing import Any

PROFILES = ('Discreto', 'Copiloto', 'Full')

OPPORTUNITY_KINDS = frozenset({
    'recover_project',
    'continue_mission',
    'review_agent',
    'forgotten_requirement',
    'prepare_verification',
    'avoid_conflict',
    'reuse_learned_strategy',
    'anticipate_error',
})


def evaluate_anticipation(
    *,
    profile: str,
    signals: list[dict[str, Any]],
    min_utility: float = 0.65,
) -> list[dict[str, Any]]:
    """Filter and rank proactive opportunities according to profile and utility policy.

    Note: 'Full' permits preparing authorized continuations, NEVER bypassing authorizations.
    """
    if profile not in PROFILES:
        raise ValueError(f'Unknown anticipation profile: {profile}')
    threshold = {'Discreto': 0.85, 'Copiloto': max(0.65, min_utility), 'Full': min_utility}[profile]
    proposals = []
    for sig in signals:
        kind = sig.get('kind')
        if kind not in OPPORTUNITY_KINDS:
            continue
        utility = float(sig.get('utility', 0.0) or 0.0)
        if utility < threshold:
            continue
        mode = 'notify_only' if profile == 'Discreto' else ('suggest_plan' if profile == 'Copiloto' else 'prepare_authorized')
        proposals.append({
            'kind': kind,
            'utility': round(utility, 3),
            'profile': profile,
            'action_mode': mode,
            'requires_explicit_authorization': True,
            'summary': str(sig.get('summary') or '')[:240],
            'evidence_ref': sig.get('evidence_ref'),
        })
    proposals.sort(key=lambda item: item['utility'], reverse=True)
    return proposals[:10]


def evaluate_m15_source_planning_ready(state: dict[str, Any]) -> dict[str, Any]:
    """Strict M15 gate evaluator: never opens SOURCE_PLANNING_READY artificially."""
    checks = {
        'sentinel_observation_fresh': bool(state.get('sentinel_observation_fresh')),
        'source_grant_active': bool(state.get('source_grant_active')),
        'guardian_verified_prefix': bool(state.get('guardian_verified_prefix')),
        'budget_within_cap': bool(state.get('budget_within_cap')),
        'no_unresolved_unknown_effects': int(state.get('unresolved_unknown_effects', 1)) == 0,
        'preparation_and_execution_separated': bool(state.get('preparation_and_execution_separated')),
    }
    blocking = [name for name, ok in checks.items() if not ok]
    return {
        'm15_ready': len(blocking) == 0,
        'source_planning_ready': len(blocking) == 0,
        'checks': checks,
        'blocking_reasons': blocking,
    }


import hashlib
import json
import math
import sqlite3
import threading
import time
import uuid
from pathlib import Path

DECISION_ACTIONS = frozenset({
    'IGNORE',
    'REMEMBER',
    'SUGGEST',
    'NOTIFY',
    'PREPARE',
    'ASK_APPROVAL',
    'EXECUTE_ALLOWED',
})

PROFILE_ALIASES = {
    'Quiet': 'Discreto',
    'Copilot': 'Copiloto',
    'Full': 'Full',
    'Discreto': 'Discreto',
    'Copiloto': 'Copiloto',
}


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _signal_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError('Expected a non-empty scope or signal key up to 120 characters')
    return value


class ProactiveCoordinator:
    """Hi Harness + Atlas-patterned proactive coordinator backed by AXX's shared SQLite DB.

    - Event batching, deduplication, cooldowns, quiet hours, attention caps.
    - Persistent versioned goals with dependencies.
    - Atlas-style 'Needs You' review inbox bound to exact payload SHA-256 (approve/edit/dismiss).
    - Permission-scoped contextual Rolodex with transactional forget.
    - Never grants permissions or executes mutations directly; delegates to Nexus/Guardian.
    """

    def __init__(self, db_path: str | Path = ':memory:', *, event_hub=None):
        self.db_path = str(db_path)
        self.event_hub = event_hub
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._conn.row_factory = sqlite3.Row
        if self.db_path != ':memory:':
            self._conn.execute('PRAGMA journal_mode=WAL')
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS proactive_goals (
                    goal_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    depends_on_json TEXT NOT NULL DEFAULT '[]',
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS proactive_needs_you (
                    item_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    revision INTEGER NOT NULL DEFAULT 1,
                    decision_reason TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS proactive_rolodex (
                    entity_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    consent_granted INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS proactive_dedupe (
                    dedupe_key TEXT PRIMARY KEY,
                    last_seen_at REAL NOT NULL,
                    notified_at REAL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def upsert_goal(
        self,
        *,
        title: str,
        scope: str,
        depends_on: list[str] | None = None,
        goal_id: str | None = None,
        status: str = 'active',
    ) -> dict[str, Any]:
        scope = _signal_id(scope)
        gid = goal_id or ('goal-' + uuid.uuid4().hex[:12])
        now = time.time()
        deps = [str(d) for d in (depends_on or [])[:32]]
        with self._lock, self._conn:
            row = self._conn.execute('SELECT revision,scope FROM proactive_goals WHERE goal_id=?', (gid,)).fetchone()
            if row and row['scope'] != scope:
                raise PermissionError('GOAL_SCOPE_MISMATCH')
            rev = (int(row['revision']) + 1) if row else 1
            if row:
                self._conn.execute(
                    'UPDATE proactive_goals SET title=?, scope=?, status=?, depends_on_json=?, revision=?, updated_at=? WHERE goal_id=?',
                    (title[:200], scope[:120], status, json.dumps(deps), rev, now, gid),
                )
            else:
                self._conn.execute(
                    'INSERT INTO proactive_goals(goal_id,title,scope,status,depends_on_json,revision,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                    (gid, title[:200], scope[:120], status, json.dumps(deps), rev, now, now),
                )
        return {'goal_id': gid, 'title': title[:200], 'scope': scope[:120], 'status': status, 'depends_on': deps, 'revision': rev}

    def list_goals(self, *, scope: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if scope:
                rows = self._conn.execute('SELECT * FROM proactive_goals WHERE scope=? ORDER BY updated_at DESC', (scope,)).fetchall()
            else:
                rows = self._conn.execute('SELECT * FROM proactive_goals ORDER BY updated_at DESC').fetchall()
        return [
            {
                'goal_id': r['goal_id'], 'title': r['title'], 'scope': r['scope'], 'status': r['status'],
                'depends_on': json.loads(r['depends_on_json']), 'revision': r['revision'],
            }
            for r in rows
        ]

    def evaluate_signal_batch(
        self,
        signals: list[dict[str, Any]],
        *,
        profile: str = 'Copilot',
        quiet_hours: bool = False,
        cooldown_s: float = 300.0,
        max_notifications: int = 3,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """Deterministic Hi Harness decision gate with dedupe, cooldown, quiet hours, and attention cap."""
        norm_profile = PROFILE_ALIASES.get(profile)
        if not norm_profile:
            raise ValueError(f'Unknown proactive profile: {profile}')
        ts = float(now if now is not None else time.time())
        if (not isinstance(signals, list) or len(signals) > 256 or type(quiet_hours) is not bool
                or type(max_notifications) is not int or not 0 <= max_notifications <= 256
                or type(cooldown_s) not in (float, int) or not math.isfinite(cooldown_s) or cooldown_s < 0
                or not math.isfinite(ts)):
            raise ValueError('Invalid signal batch or interruption budget')
        # Validate the whole batch before the first durable notification.
        for sig in signals:
            if not isinstance(sig, dict):
                raise ValueError('Invalid signal')
            _signal_id(sig.get('scope', 'default'))
            _signal_id(sig.get('key', sig.get('kind', 'unknown')))
            utility = sig.get('utility', 0.0)
            if (type(utility) not in (int, float) or not 0 <= utility <= 1
                    or type(sig.get('requires_approval', True)) is not bool):
                raise ValueError('Invalid signal utility or approval requirement')
        json.dumps(signals, allow_nan=False)
        decisions: list[dict[str, Any]] = []
        notified_count = 0

        with self._lock, self._conn:
            for sig in signals:
                scope = sig.get('scope', 'default')
                sig_key = sig.get('key', sig.get('kind', 'unknown'))
                dedupe_key = 'v2:' + _canonical_sha256(scope) + ':' + _canonical_sha256(sig_key)
                utility = float(sig.get('utility', 0.0) or 0.0)
                requires_approval = bool(sig.get('requires_approval', True))

                prev = self._conn.execute('SELECT last_seen_at, notified_at FROM proactive_dedupe WHERE dedupe_key=?', (dedupe_key,)).fetchone()
                in_cooldown = bool(prev and prev['notified_at'] is not None and (ts - float(prev['notified_at'])) < cooldown_s)

                if utility < 0.35:
                    action = 'IGNORE'
                elif utility < 0.65:
                    action = 'REMEMBER'
                elif quiet_hours or in_cooldown or notified_count >= max_notifications:
                    action = 'REMEMBER' if in_cooldown else 'PREPARE'
                elif norm_profile == 'Discreto':
                    action = 'NOTIFY' if utility >= 0.85 else 'REMEMBER'
                elif norm_profile == 'Copiloto':
                    action = 'ASK_APPROVAL' if requires_approval else 'SUGGEST'
                else:  # Full — NEVER bypasses permissions
                    # Caller-provided grant_active cannot confer an AnticipationService grant.
                    action = 'ASK_APPROVAL' if requires_approval else 'PREPARE'

                did_notify = action in ('NOTIFY', 'SUGGEST', 'ASK_APPROVAL')
                if did_notify:
                    notified_count += 1
                self._conn.execute(
                    '''INSERT INTO proactive_dedupe(dedupe_key, last_seen_at, notified_at) VALUES (?, ?, ?)
                       ON CONFLICT(dedupe_key) DO UPDATE SET last_seen_at=excluded.last_seen_at,
                       notified_at=COALESCE(excluded.notified_at, proactive_dedupe.notified_at)''',
                    (dedupe_key, ts, ts if did_notify else None),
                )
                item_id = None
                if action == 'ASK_APPROVAL':
                    card = self.enqueue_needs_you(
                        kind=str(sig.get('kind') or 'proactive_action'),
                        title=str(sig.get('title') or sig_key),
                        summary=str(sig.get('summary') or ''),
                        scope=scope,
                        payload={'signal_key': sig_key, 'utility': utility, 'params': sig.get('params') or {}},
                    )
                    item_id = card['item_id']
                decisions.append({
                    'dedupe_key': dedupe_key,
                    'action': action,
                    'profile': norm_profile,
                    'utility': round(utility, 3),
                    'in_cooldown': in_cooldown,
                    'quiet_hours': quiet_hours,
                    'needs_you_item_id': item_id,
                    'permission_granted_by_decision': False,
                })
        return decisions

    def enqueue_needs_you(
        self,
        *,
        kind: str,
        title: str,
        summary: str,
        scope: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        scope = _signal_id(scope)
        iid = 'ny-' + uuid.uuid4().hex[:12]
        now = time.time()
        digest = _canonical_sha256(payload)
        with self._lock, self._conn:
            self._conn.execute(
                '''INSERT INTO proactive_needs_you(
                    item_id, kind, title, summary, scope, payload_json, payload_sha256, status, revision, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 1, ?, ?)''',
                (iid, kind[:80], title[:200], summary[:400], scope[:120],
                 json.dumps(payload, sort_keys=True, ensure_ascii=False), digest, now, now),
            )
        if self.event_hub is not None and hasattr(self.event_hub, 'publish'):
            try:
                self.event_hub.publish('proactive.needs_you.created', {'item_id': iid, 'scope': scope, 'payload_sha256': digest})
            except Exception:
                pass
        return {
            'item_id': iid, 'kind': kind[:80], 'title': title[:200], 'summary': summary[:400],
            'scope': scope[:120], 'payload': payload, 'payload_sha256': digest, 'status': 'pending', 'revision': 1,
        }

    def list_needs_you(self, *, status: str | None = None, scope: str | None = None) -> list[dict[str, Any]]:
        query = 'SELECT * FROM proactive_needs_you WHERE 1=1'
        params: list[Any] = []
        if status:
            query += ' AND status=?'
            params.append(status)
        if scope:
            query += ' AND scope=?'
            params.append(scope)
        query += ' ORDER BY created_at DESC'
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [
            {
                'item_id': r['item_id'], 'kind': r['kind'], 'title': r['title'], 'summary': r['summary'],
                'scope': r['scope'], 'payload': json.loads(r['payload_json']), 'payload_sha256': r['payload_sha256'],
                'status': r['status'], 'revision': r['revision'], 'decision_reason': r['decision_reason'],
            }
            for r in rows
        ]

    def resolve_needs_you(
        self,
        item_id: str,
        *,
        verdict: str,
        expected_sha256: str,
        edited_payload: dict[str, Any] | None = None,
        reason: str = '',
    ) -> dict[str, Any]:
        if verdict not in ('approved', 'edited', 'dismissed'):
            raise ValueError(f'Invalid Needs You verdict: {verdict}')
        now = time.time()
        with self._lock, self._conn:
            row = self._conn.execute('SELECT * FROM proactive_needs_you WHERE item_id=?', (item_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown Needs You item: {item_id}')
            if row['status'] != 'pending':
                raise ValueError(f'Needs You item already resolved: {row["status"]}')
            if row['payload_sha256'] != expected_sha256:
                raise PermissionError('NEEDS_YOU_HASH_MISMATCH: review card payload drifted')
            new_payload = edited_payload if (verdict == 'edited' and isinstance(edited_payload, dict)) else json.loads(row['payload_json'])
            new_sha = _canonical_sha256(new_payload)
            new_rev = int(row['revision']) + 1
            self._conn.execute(
                '''UPDATE proactive_needs_you
                   SET status=?, payload_json=?, payload_sha256=?, revision=?, decision_reason=?, updated_at=?
                   WHERE item_id=?''',
                (verdict, json.dumps(new_payload, sort_keys=True, ensure_ascii=False), new_sha, new_rev, reason[:240], now, item_id),
            )
        return {
            'item_id': item_id, 'status': verdict, 'payload': new_payload, 'payload_sha256': new_sha,
            'revision': new_rev, 'decision_reason': reason[:240],
        }

    def upsert_rolodex_entry(
        self,
        *,
        name: str,
        relation: str,
        scope: str,
        metadata: dict[str, Any] | None = None,
        entity_id: str | None = None,
        consent_granted: bool = True,
    ) -> dict[str, Any]:
        if type(consent_granted) is not bool or not consent_granted:
            raise PermissionError('ROLODEX_CONSENT_REQUIRED')
        scope = _signal_id(scope)
        eid = entity_id or ('ent-' + uuid.uuid4().hex[:12])
        now = time.time()
        meta = dict(metadata or {})
        with self._lock, self._conn:
            change = self._conn.execute(
                '''INSERT INTO proactive_rolodex(entity_id, name, relation, scope, metadata_json, consent_granted, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)
                   ON CONFLICT(entity_id) DO UPDATE SET name=excluded.name, relation=excluded.relation,
                   metadata_json=excluded.metadata_json, updated_at=excluded.updated_at
                   WHERE proactive_rolodex.scope=excluded.scope''',
                (eid, name[:160], relation[:120], scope[:120], json.dumps(meta, sort_keys=True), now),
            )
            if not change.rowcount:
                raise PermissionError('ROLODEX_SCOPE_MISMATCH')
        return {'entity_id': eid, 'name': name[:160], 'relation': relation[:120], 'scope': scope[:120], 'metadata': meta}

    def query_rolodex(self, *, scope: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                'SELECT * FROM proactive_rolodex WHERE scope=? AND consent_granted=1 ORDER BY name ASC', (scope,)
            ).fetchall()
        return [
            {'entity_id': r['entity_id'], 'name': r['name'], 'relation': r['relation'], 'scope': r['scope'],
             'metadata': json.loads(r['metadata_json'])}
            for r in rows
        ]

    def forget_scope(self, scope: str) -> dict[str, int]:
        prefix = 'v2:' + _canonical_sha256(_signal_id(scope)) + ':'
        with self._lock, self._conn:
            c1 = self._conn.execute('DELETE FROM proactive_rolodex WHERE scope=?', (scope,)).rowcount
            c2 = self._conn.execute("UPDATE proactive_needs_you SET status='expired', updated_at=? WHERE scope=? AND status='pending'", (time.time(), scope)).rowcount
            self._conn.execute("""UPDATE proactive_needs_you SET title='', summary='', payload_json='{}',
                decision_reason=NULL WHERE scope=?""", (scope,))
            goals = self._conn.execute('DELETE FROM proactive_goals WHERE scope=?', (scope,)).rowcount
            c3 = self._conn.execute('DELETE FROM proactive_dedupe WHERE substr(dedupe_key,1,?)=?',
                                    (len(prefix), prefix)).rowcount
            # Only unambiguous legacy rows have exactly one delimiter.
            c3 += self._conn.execute("""DELETE FROM proactive_dedupe
                WHERE substr(dedupe_key,1,instr(dedupe_key,':')-1)=?
                AND instr(dedupe_key,':')>0 AND instr(substr(dedupe_key,instr(dedupe_key,':')+1),':')=0""", (scope,)).rowcount
        return {'rolodex_deleted': c1, 'needs_you_expired': c2, 'dedupe_cleared': c3, 'goals_deleted': goals}

