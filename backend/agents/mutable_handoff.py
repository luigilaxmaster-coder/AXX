"""Mutable worktree/resource handoff with leases, fencing tokens, and receipt confirmation.

Prevents concurrent uncoordinated writes across Codex, Claude, Antigravity, and ACTs,
protects confirmed prefix artifacts, and preserves unknown operations without replay.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any


class MutableHandoffCoordinator:
    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.execute('PRAGMA journal_mode=WAL')
        self._init_schema()

    def _init_schema(self):
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_resource_leases (
                    resource_id TEXT PRIMARY KEY,
                    owner_agent TEXT,
                    fencing_token INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 0,
                    expires_at REAL NOT NULL DEFAULT 0,
                    released_at REAL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_mutable_handoffs (
                    handoff_id TEXT PRIMARY KEY,
                    resource_id TEXT NOT NULL,
                    from_agent TEXT NOT NULL,
                    to_agent TEXT NOT NULL,
                    fencing_token INTEGER NOT NULL,
                    base_sha TEXT NOT NULL,
                    diff_sha256 TEXT NOT NULL,
                    confirmed_artifacts_json TEXT NOT NULL,
                    remaining_requirements_json TEXT NOT NULL,
                    unknown_operations_json TEXT NOT NULL,
                    budget_remaining_usd REAL NOT NULL,
                    status TEXT NOT NULL,
                    receipt_confirmed_at REAL,
                    created_at REAL NOT NULL
                )
            ''')

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def acquire_lease(self, resource_id: str, owner_agent: str, ttl_s: float = 300.0) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            row = self._db.execute(
                'SELECT owner_agent, fencing_token, active, expires_at FROM omnis_resource_leases WHERE resource_id=?',
                (resource_id,),
            ).fetchone()
            if row:
                cur_owner, cur_token, active, expires_at = row
                if active and expires_at > now and cur_owner != owner_agent:
                    raise RuntimeError(f'RESOURCE_LEASE_ACTIVE: {resource_id} is still owned by {cur_owner}')
                new_token = int(cur_token) + 1
                self._db.execute(
                    '''UPDATE omnis_resource_leases
                       SET owner_agent=?, fencing_token=?, active=1, expires_at=?, released_at=NULL, updated_at=?
                       WHERE resource_id=?''',
                    (owner_agent, new_token, now + ttl_s, now, resource_id),
                )
            else:
                new_token = 1
                self._db.execute(
                    '''INSERT INTO omnis_resource_leases(resource_id, owner_agent, fencing_token, active, expires_at, updated_at)
                       VALUES (?, ?, ?, 1, ?, ?)''',
                    (resource_id, owner_agent, new_token, now + ttl_s, now),
                )
        return {'resource_id': resource_id, 'owner_agent': owner_agent, 'fencing_token': new_token, 'expires_at': now + ttl_s}

    def release_lease(self, resource_id: str, owner_agent: str, fencing_token: int) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            cur = self._db.execute(
                '''UPDATE omnis_resource_leases
                   SET active=0, released_at=?, updated_at=?
                   WHERE resource_id=? AND owner_agent=? AND fencing_token=? AND active=1''',
                (now, now, resource_id, owner_agent, int(fencing_token)),
            )
            if cur.rowcount != 1:
                raise RuntimeError('LEASE_RELEASE_MISMATCH: active lease/token does not match owner')
        return {'resource_id': resource_id, 'released_by': owner_agent, 'fencing_token': int(fencing_token), 'released_at': now}

    def verify_fencing_token(self, resource_id: str, owner_agent: str, fencing_token: int) -> bool:
        now = time.time()
        with self._lock:
            row = self._db.execute(
                'SELECT owner_agent, fencing_token, active, expires_at FROM omnis_resource_leases WHERE resource_id=?',
                (resource_id,),
            ).fetchone()
        return bool(row and row[0] == owner_agent and row[1] == int(fencing_token) and row[2] == 1 and row[3] > now)

    def transfer_ownership(
        self,
        *,
        resource_id: str,
        from_agent: str,
        to_agent: str,
        workspace: str | Path,
        base_sha: str,
        diff_sha256: str,
        confirmed_artifacts: dict[str, str],
        remaining_requirements: list[str],
        budget_remaining_usd: float,
        unknown_operations: list[dict[str, Any]] | None = None,
        ttl_s: float = 300.0,
    ) -> dict[str, Any]:
        """Transfer mutable worktree ownership only after previous owner released lease and prefix is intact."""
        now = time.time()
        root = Path(workspace).resolve()
        for rel, expected_sha in confirmed_artifacts.items():
            p = root / rel
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != expected_sha:
                raise RuntimeError(f'CONFIRMED_ARTIFACT_DRIFT: {rel} missing or altered before handoff')

        with self._lock, self._db:
            self._db.execute('BEGIN IMMEDIATE')
            row = self._db.execute(
                'SELECT owner_agent, fencing_token, active, expires_at FROM omnis_resource_leases WHERE resource_id=?',
                (resource_id,),
            ).fetchone()
            if row and row[2] == 1 and row[3] > now:
                raise RuntimeError(f'PREVIOUS_OWNER_STILL_ACTIVE: {row[0]} must release lease before transfer')
            new_token = (int(row[1]) + 1) if row else 1
            if row:
                self._db.execute(
                    '''UPDATE omnis_resource_leases
                       SET owner_agent=?, fencing_token=?, active=1, expires_at=?, released_at=NULL, updated_at=?
                       WHERE resource_id=?''',
                    (to_agent, new_token, now + ttl_s, now, resource_id),
                )
            else:
                self._db.execute(
                    '''INSERT INTO omnis_resource_leases(resource_id, owner_agent, fencing_token, active, expires_at, updated_at)
                       VALUES (?, ?, ?, 1, ?, ?)''',
                    (resource_id, to_agent, new_token, now + ttl_s, now),
                )
            handoff_id = 'mh-' + uuid.uuid4().hex[:16]
            self._db.execute(
                '''INSERT INTO omnis_mutable_handoffs(
                    handoff_id, resource_id, from_agent, to_agent, fencing_token,
                    base_sha, diff_sha256, confirmed_artifacts_json, remaining_requirements_json,
                    unknown_operations_json, budget_remaining_usd, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_receipt', ?)''',
                (
                    handoff_id,
                    resource_id,
                    from_agent,
                    to_agent,
                    new_token,
                    base_sha,
                    diff_sha256,
                    json.dumps(confirmed_artifacts, sort_keys=True),
                    json.dumps(remaining_requirements),
                    json.dumps(unknown_operations or []),
                    float(budget_remaining_usd),
                    now,
                ),
            )
        return {
            'handoff_id': handoff_id,
            'resource_id': resource_id,
            'from_agent': from_agent,
            'to_agent': to_agent,
            'fencing_token': new_token,
            'base_sha': base_sha,
            'diff_sha256': diff_sha256,
            'remaining_requirements': remaining_requirements,
            'unknown_operations_preserved': len(unknown_operations or []),
            'status': 'pending_receipt',
        }

    def confirm_receipt(self, handoff_id: str, to_agent: str, fencing_token: int) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            cur = self._db.execute(
                '''UPDATE omnis_mutable_handoffs
                   SET status='accepted', receipt_confirmed_at=?
                   WHERE handoff_id=? AND to_agent=? AND fencing_token=? AND status='pending_receipt' ''',
                (now, handoff_id, to_agent, int(fencing_token)),
            )
            if cur.rowcount != 1:
                raise RuntimeError('HANDOFF_RECEIPT_MISMATCH: invalid handoff, recipient, or fencing token')
        return {'handoff_id': handoff_id, 'to_agent': to_agent, 'fencing_token': int(fencing_token), 'status': 'accepted', 'receipt_confirmed_at': now}
