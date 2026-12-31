"""AXX Self-Development proposal pipeline.

Flow:
Incident -> Root-Cause Diagnosis -> Specification -> Isolated Branch Proposal ->
Agent Assignment -> Test Verification -> Independent Audit -> Update Candidate.

Never modifies security/vault/verifier code autonomously and never auto-installs.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

PROTECTED_SECURITY_PATHS = (
    'backend/inference/vault.py',
    'backend/inference/budget.py',
    'backend/evolution_flags.py',
    'backend/auth/',
)


class SelfDevelopmentPipeline:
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
                CREATE TABLE IF NOT EXISTS omnis_self_dev_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    incident_id TEXT NOT NULL,
                    diagnosis TEXT NOT NULL,
                    spec_json TEXT NOT NULL,
                    target_files_json TEXT NOT NULL,
                    branch_name TEXT NOT NULL,
                    assigned_agent TEXT,
                    stage TEXT NOT NULL,
                    test_receipt_json TEXT,
                    audit_receipt_json TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def create_proposal(
        self,
        *,
        incident_id: str,
        diagnosis: str,
        spec: dict[str, Any],
        target_files: list[str],
        assigned_agent: str | None = None,
    ) -> dict[str, Any]:
        for path in target_files:
            norm = path.replace('\\', '/')
            if any(norm == p or norm.startswith(p) for p in PROTECTED_SECURITY_PATHS):
                raise ValueError(f'SELF_DEV_SECURITY_BLOCK: cannot autonomously propose changes to {norm}')
        pid = 'sdev-' + uuid.uuid4().hex[:12]
        branch = f'omnis-selfdev/{pid}'
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO omnis_self_dev_proposals(
                    proposal_id, incident_id, diagnosis, spec_json, target_files_json,
                    branch_name, assigned_agent, stage, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?)''',
                (pid, incident_id, diagnosis, json.dumps(spec, sort_keys=True),
                 json.dumps(target_files), branch, assigned_agent, now, now),
            )
        return self.get_proposal(pid)

    def get_proposal(self, proposal_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM omnis_self_dev_proposals WHERE proposal_id=?', (proposal_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown proposal: {proposal_id}')
            cols = [d[0] for d in self._db.execute('SELECT * FROM omnis_self_dev_proposals LIMIT 0').description]
            raw = dict(zip(cols, row))
        raw['spec'] = json.loads(raw.pop('spec_json'))
        raw['target_files'] = json.loads(raw.pop('target_files_json'))
        raw['test_receipt'] = json.loads(raw.pop('test_receipt_json')) if raw['test_receipt_json'] else None
        raw['audit_receipt'] = json.loads(raw.pop('audit_receipt_json')) if raw['audit_receipt_json'] else None
        return raw

    def record_verification_and_audit(
        self,
        proposal_id: str,
        *,
        test_receipt: dict[str, Any],
        audit_receipt: dict[str, Any],
    ) -> dict[str, Any]:
        passed = bool(test_receipt.get('passed')) and bool(audit_receipt.get('approved'))
        stage = 'update_candidate' if passed else 'rejected'
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE omnis_self_dev_proposals
                   SET stage=?, test_receipt_json=?, audit_receipt_json=?, updated_at=?
                   WHERE proposal_id=?''',
                (stage, json.dumps(test_receipt), json.dumps(audit_receipt), time.time(), proposal_id),
            )
        return self.get_proposal(proposal_id)
