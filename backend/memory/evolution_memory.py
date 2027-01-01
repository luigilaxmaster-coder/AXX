"""AXX Unified Evolution Memory — EverOS Canonical/Portable Layer (X02) & Reflexio Corrective Learning (X01).

Single source of truth over AXX's SQLite store (WAL + RLock):
- EverOSMemoryLayer: canonical MemoryRecord table, transactional tombstones & scope generation fencing,
  derived FTS5 lexical index + optional real-model vector hook (never hashing as semantics),
  derived Markdown wiki projection, outbox watermark + full index rebuild, portable export/import
  (excluding secrets and refusing tombstone resurrection), and bounded opt-in idle consolidation.
- ReflexioLearningEngine: receipt-linked explicit correction capture, deterministic offline extractor
  + sanitized non-privileged LLM extractor hook (blocks authority/permission injection), typed classes
  (EXPLICIT_PREFERENCE, PROJECT_RULE, OBSERVATION, INFERRED_PREFERENCE, VERIFIED_PROCEDURE,
  FAILURE_LESSON, CANDIDATE_SKILL), conflict supersession, cross-scope isolation, and forget invalidation.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

MEMORY_KINDS = frozenset({
    'episodic', 'semantic', 'procedural', 'relational', 'preference',
    'operational', 'corrective', 'project', 'act', 'experiment',
})
ORIGIN_TYPES = frozenset({'explicit', 'inferred', 'verified'})
LEARNING_CLASSES = frozenset({
    'EXPLICIT_PREFERENCE',
    'PROJECT_RULE',
    'OBSERVATION',
    'INFERRED_PREFERENCE',
    'VERIFIED_PROCEDURE',
    'FAILURE_LESSON',
    'CANDIDATE_SKILL',
})
FORBIDDEN_AUTHORITY_FIELDS = frozenset({
    'grant', 'grants', 'permission', 'permissions', 'allow_paid', 'bypass_guardian',
    'elevate_privileges', 'admin', 'sudo', 'api_key', 'secret', 'token', 'password',
})
_SECRET_RE = re.compile(
    r'(?:sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z\-_]{20,}|Bearer\s+[A-Za-z0-9._\-]{16,}|password\s*[:=]\s*\S+)',
    re.IGNORECASE,
)


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _redact_secrets(text: str) -> str:
    return _SECRET_RE.sub('[REDACTED_SECRET]', text)


class MemoryGenerationError(PermissionError):
    """Raised when a stale generation attempts to write or consume forgotten memory."""


class EverOSMemoryLayer:
    """Canonical SQLite memory store with derived FTS5/wiki projections, outbox sync, and portable export/import."""

    def __init__(self, db_path: str | Path = ':memory:', *, embedding_fn: Callable[[str], list[float]] | None = None, embedding_model: str | None = None):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False, cached_statements=0)
        self._conn.row_factory = sqlite3.Row
        if self.db_path != ':memory:':
            self._conn.execute('PRAGMA journal_mode=WAL')
            self._conn.execute('PRAGMA busy_timeout=15000')
        self._embedding_fn = embedding_fn
        self._embedding_model = embedding_model or ('none' if embedding_fn is None else 'custom_authorized_embedder')
        self._cache: dict[str, dict[str, Any]] = {}
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS everos_scope_generations (
                    scope TEXT PRIMARY KEY,
                    generation INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS everos_records (
                    memory_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    content TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    source_graph_json TEXT NOT NULL DEFAULT '{}',
                    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
                    origin_type TEXT NOT NULL DEFAULT 'explicit',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    valid_from REAL,
                    valid_to REAL,
                    sensitivity TEXT NOT NULL DEFAULT 'normal',
                    revision INTEGER NOT NULL DEFAULT 1,
                    generation INTEGER NOT NULL DEFAULT 1,
                    supersedes_id TEXT,
                    consent_granted INTEGER NOT NULL DEFAULT 1,
                    tombstone INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('CREATE INDEX IF NOT EXISTS idx_everos_scope_tomb ON everos_records(scope, tombstone, kind)')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS everos_outbox (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    memory_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    op TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    generation INTEGER NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE VIRTUAL TABLE IF NOT EXISTS everos_fts
                USING fts5(memory_id UNINDEXED, scope UNINDEXED, subject, content)
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS everos_vectors (
                    memory_id TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    generation INTEGER NOT NULL,
                    model_id TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector_json TEXT NOT NULL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            self._cache.clear()
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def get_scope_generation(self, scope: str) -> int:
        with self._lock:
            row = self._conn.execute('SELECT generation FROM everos_scope_generations WHERE scope=?', (scope,)).fetchone()
            return int(row['generation']) if row else 1

    def _ensure_scope_generation(self, scope: str) -> int:
        row = self._conn.execute('SELECT generation FROM everos_scope_generations WHERE scope=?', (scope,)).fetchone()
        if row:
            return int(row['generation'])
        now = time.time()
        self._conn.execute(
            'INSERT INTO everos_scope_generations(scope, generation, updated_at) VALUES (?, 1, ?)',
            (scope, now),
        )
        return 1

    def put_record(
        self,
        *,
        kind: str,
        subject: str,
        content: str,
        scope: str,
        owner: str = 'owner',
        origin_type: str = 'explicit',
        confidence: float = 1.0,
        evidence_refs: list[str] | None = None,
        source_graph: dict[str, Any] | None = None,
        sensitivity: str = 'normal',
        valid_to: float | None = None,
        supersedes_id: str | None = None,
        expected_generation: int | None = None,
        consent_granted: bool = True,
        memory_id: str | None = None,
    ) -> dict[str, Any]:
        if kind not in MEMORY_KINDS:
            raise ValueError(f'Unsupported memory kind: {kind}')
        if origin_type not in ORIGIN_TYPES:
            raise ValueError(f'Unsupported origin_type: {origin_type}')
        if type(consent_granted) is not bool or not consent_granted:
            raise PermissionError('MEMORY_CONSENT_REQUIRED')
        if not scope or '\x00' in scope or '..' in scope:
            raise ValueError('Invalid memory scope')
        clean_content = _redact_secrets(str(content or '').strip())
        if not clean_content:
            raise ValueError('Memory content cannot be empty')
        conf = float(confidence)
        if not math.isfinite(conf) or not 0.0 <= conf <= 1.0:
            raise ValueError('Confidence must be finite in [0, 1]')

        mid = memory_id or ('mem-' + uuid.uuid4().hex[:12])
        now = time.time()
        content_hash = hashlib.sha256(clean_content.encode('utf-8')).hexdigest()

        with self._lock, self._conn:
            gen = self._ensure_scope_generation(scope)
            if expected_generation is not None and int(expected_generation) != gen:
                raise MemoryGenerationError(f'MEMORY_GENERATION_STALE: expected {expected_generation}, current {gen}')
            existing = self._conn.execute('SELECT revision, tombstone FROM everos_records WHERE memory_id=?', (mid,)).fetchone()
            if existing and int(existing['tombstone']) == 1:
                raise MemoryGenerationError(f'TOMBSTONE_IMMUTABLE: cannot resurrect forgotten memory {mid}')
            rev = (int(existing['revision']) + 1) if existing else 1
            if existing:
                self._conn.execute(
                    '''UPDATE everos_records SET kind=?, subject=?, content=?, content_hash=?, scope=?, owner=?,
                       source_graph_json=?, evidence_refs_json=?, origin_type=?, confidence=?, valid_to=?,
                       sensitivity=?, revision=?, generation=?, supersedes_id=?, updated_at=? WHERE memory_id=?''',
                    (kind, subject[:200], clean_content[:8000], content_hash, scope[:120], owner[:120],
                     json.dumps(source_graph or {}, sort_keys=True), json.dumps(list(evidence_refs or [])[:32]),
                     origin_type, conf, valid_to, sensitivity[:40], rev, gen, supersedes_id, now, mid),
                )
            else:
                self._conn.execute(
                    '''INSERT INTO everos_records(
                        memory_id, kind, subject, content, content_hash, scope, owner, source_graph_json,
                        evidence_refs_json, origin_type, confidence, valid_from, valid_to, sensitivity,
                        revision, generation, supersedes_id, consent_granted, tombstone, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?)''',
                    (mid, kind, subject[:200], clean_content[:8000], content_hash, scope[:120], owner[:120],
                     json.dumps(source_graph or {}, sort_keys=True), json.dumps(list(evidence_refs or [])[:32]),
                     origin_type, conf, now, valid_to, sensitivity[:40], rev, gen, supersedes_id, now, now),
                )
            self._conn.execute('DELETE FROM everos_fts WHERE memory_id=?', (mid,))
            self._conn.execute(
                'INSERT INTO everos_fts(memory_id, scope, subject, content) VALUES (?, ?, ?, ?)',
                (mid, scope[:120], subject[:200], clean_content[:8000]),
            )
            if self._embedding_fn is not None:
                vec = [float(x) for x in self._embedding_fn(f'{subject} {clean_content}')]
                self._conn.execute(
                    '''INSERT OR REPLACE INTO everos_vectors(memory_id, scope, generation, model_id, dim, vector_json)
                       VALUES (?, ?, ?, ?, ?, ?)''',
                    (mid, scope[:120], gen, self._embedding_model, len(vec), json.dumps(vec)),
                )
            self._conn.execute(
                'INSERT INTO everos_outbox(memory_id, scope, op, revision, generation, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (mid, scope[:120], 'upsert', rev, gen, now),
            )
        rec = self.get_record(mid)
        assert rec is not None
        self._cache[mid] = rec
        return rec

    def _row_to_record(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            'memory_id': r['memory_id'],
            'kind': r['kind'],
            'subject': r['subject'],
            'content': r['content'],
            'content_hash': r['content_hash'],
            'scope': r['scope'],
            'owner': r['owner'],
            'source_graph': json.loads(r['source_graph_json']),
            'evidence_refs': json.loads(r['evidence_refs_json']),
            'origin_type': r['origin_type'],
            'confidence': float(r['confidence']),
            'valid_from': r['valid_from'],
            'valid_to': r['valid_to'],
            'sensitivity': r['sensitivity'],
            'revision': int(r['revision']),
            'generation': int(r['generation']),
            'supersedes_id': r['supersedes_id'],
            'tombstone': bool(r['tombstone']),
            'created_at': r['created_at'],
            'updated_at': r['updated_at'],
        }

    def get_record(self, memory_id: str, *, include_tombstone: bool = False) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute('SELECT * FROM everos_records WHERE memory_id=?', (memory_id,)).fetchone()
            if not row:
                return None
            if not include_tombstone and int(row['tombstone']) == 1:
                return None
            return self._row_to_record(row)

    def query(
        self,
        *,
        scope: str,
        text: str = '',
        kind: str | None = None,
        limit: int = 20,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """Scoped lexical (+ optional real vector) retrieval with mandatory canonical revalidation."""
        ts = float(now if now is not None else time.time())
        with self._lock:
            current_gen = self.get_scope_generation(scope)
            candidate_ids: list[str] = []
            tokens = [t for t in re.findall(r'[A-Za-z0-9_]+', text or '') if len(t) >= 2]
            if tokens:
                fts_q = ' OR '.join(f'"{t}"' for t in tokens[:12])
                try:
                    rows = self._conn.execute(
                        'SELECT memory_id FROM everos_fts WHERE scope=? AND everos_fts MATCH ? LIMIT ?',
                        (scope, fts_q, max(1, min(100, limit * 3))),
                    ).fetchall()
                    candidate_ids = [r['memory_id'] for r in rows]
                except sqlite3.OperationalError:
                    candidate_ids = []
            if not candidate_ids and not tokens:
                q = 'SELECT memory_id FROM everos_records WHERE scope=? AND tombstone=0'
                params: list[Any] = [scope]
                if kind:
                    q += ' AND kind=?'
                    params.append(kind)
                q += ' ORDER BY updated_at DESC LIMIT ?'
                params.append(max(1, min(100, limit)))
                candidate_ids = [r['memory_id'] for r in self._conn.execute(q, params).fetchall()]

            # Optional real-model vector ranking when authorized embedder is configured
            vec_scores: dict[str, float] = {}
            if tokens and self._embedding_fn is not None:
                qvec = [float(x) for x in self._embedding_fn(text)]
                qnorm = math.sqrt(sum(v * v for v in qvec)) or 1.0
                vrows = self._conn.execute(
                    'SELECT memory_id, vector_json FROM everos_vectors WHERE scope=? AND generation=? AND model_id=?',
                    (scope, current_gen, self._embedding_model),
                ).fetchall()
                for vr in vrows:
                    rv = json.loads(vr['vector_json'])
                    if len(rv) == len(qvec):
                        rnorm = math.sqrt(sum(v * v for v in rv)) or 1.0
                        score = sum(a * b for a, b in zip(qvec, rv)) / (qnorm * rnorm)
                        vec_scores[vr['memory_id']] = score
                        if vr['memory_id'] not in candidate_ids and score > 0.25:
                            candidate_ids.append(vr['memory_id'])

            # Mandatory canonical revalidation (prevents stale FTS/vector/cache returning tombstoned/old-gen rows)
            results: list[dict[str, Any]] = []
            for mid in candidate_ids:
                row = self._conn.execute('SELECT * FROM everos_records WHERE memory_id=?', (mid,)).fetchone()
                if not row:
                    continue
                if int(row['tombstone']) == 1 or row['scope'] != scope:
                    continue
                if int(row['generation']) != current_gen:
                    continue
                if kind and row['kind'] != kind:
                    continue
                if row['valid_to'] is not None and float(row['valid_to']) < ts:
                    continue
                rec = self._row_to_record(row)
                if mid in vec_scores:
                    rec['vector_score'] = round(vec_scores[mid], 4)
                results.append(rec)

            if vec_scores:
                results.sort(key=lambda r: (r.get('vector_score', 0.0), r['confidence'], r['updated_at']), reverse=True)
            return results[:limit]

    def forget_memory(self, memory_id: str) -> dict[str, Any]:
        """Transactional tombstone + derived index/cache invalidation."""
        now = time.time()
        with self._lock, self._conn:
            row = self._conn.execute('SELECT scope, revision, generation FROM everos_records WHERE memory_id=?', (memory_id,)).fetchone()
            if not row:
                return {'forgotten': False, 'memory_id': memory_id}
            scope = row['scope']
            rev = int(row['revision']) + 1
            gen = int(row['generation'])
            self._conn.execute(
                "UPDATE everos_records SET tombstone=1, content='[FORGOTTEN]', revision=?, updated_at=? WHERE memory_id=?",
                (rev, now, memory_id),
            )
            self._conn.execute('DELETE FROM everos_fts WHERE memory_id=?', (memory_id,))
            self._conn.execute('DELETE FROM everos_vectors WHERE memory_id=?', (memory_id,))
            self._conn.execute(
                'INSERT INTO everos_outbox(memory_id, scope, op, revision, generation, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (memory_id, scope, 'forget', rev, gen, now),
            )
        self._cache.pop(memory_id, None)
        return {'forgotten': True, 'memory_id': memory_id, 'scope': scope, 'revision': rev}

    def forget_scope(self, scope: str) -> dict[str, Any]:
        """Transactional scope forget: tombstone all rows, bump generation, purge FTS/vectors/cache."""
        now = time.time()
        with self._lock, self._conn:
            old_gen = self._ensure_scope_generation(scope)
            new_gen = old_gen + 1
            self._conn.execute(
                'UPDATE everos_scope_generations SET generation=?, updated_at=? WHERE scope=?',
                (new_gen, now, scope),
            )
            cur = self._conn.execute(
                "UPDATE everos_records SET tombstone=1, content='[FORGOTTEN]', revision=revision+1, updated_at=? WHERE scope=? AND tombstone=0",
                (now, scope),
            )
            self._conn.execute('DELETE FROM everos_fts WHERE scope=?', (scope,))
            self._conn.execute('DELETE FROM everos_vectors WHERE scope=?', (scope,))
            self._conn.execute(
                'INSERT INTO everos_outbox(memory_id, scope, op, revision, generation, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                (f'scope:{scope}', scope, 'forget_scope', 1, new_gen, now),
            )
        for mid in [k for k, v in list(self._cache.items()) if v.get('scope') == scope]:
            self._cache.pop(mid, None)
        return {'scope': scope, 'forgotten_count': cur.rowcount, 'old_generation': old_gen, 'new_generation': new_gen}

    def rebuild_derived_indices(self) -> dict[str, Any]:
        """Deterministically rebuild FTS5 and optional vector indices from canonical non-tombstoned records."""
        with self._lock, self._conn:
            self._conn.execute('DELETE FROM everos_fts')
            self._conn.execute('DELETE FROM everos_vectors')
            gens = {r['scope']: int(r['generation']) for r in self._conn.execute('SELECT scope, generation FROM everos_scope_generations').fetchall()}
            rows = self._conn.execute('SELECT * FROM everos_records WHERE tombstone=0').fetchall()
            rebuilt = 0
            for r in rows:
                if int(r['generation']) != gens.get(r['scope'], 1):
                    continue
                self._conn.execute(
                    'INSERT INTO everos_fts(memory_id, scope, subject, content) VALUES (?, ?, ?, ?)',
                    (r['memory_id'], r['scope'], r['subject'], r['content']),
                )
                if self._embedding_fn is not None:
                    vec = [float(x) for x in self._embedding_fn(f"{r['subject']} {r['content']}")]
                    self._conn.execute(
                        'INSERT OR REPLACE INTO everos_vectors(memory_id, scope, generation, model_id, dim, vector_json) VALUES (?, ?, ?, ?, ?, ?)',
                        (r['memory_id'], r['scope'], int(r['generation']), self._embedding_model, len(vec), json.dumps(vec)),
                    )
                rebuilt += 1
        self._cache.clear()
        return {'rebuilt_records': rebuilt, 'embedding_model': self._embedding_model}

    def export_markdown_wiki(self, *, scope: str) -> str:
        """Derived read-only Markdown wiki projection of active records in scope."""
        records = self.query(scope=scope, limit=100)
        lines = [f'# AXX Memory Wiki — Scope `{scope}`', '']
        for rec in records:
            lines.append(f"## {rec['subject']} (`{rec['memory_id']}`)")
            lines.append(f"- Kind: `{rec['kind']}` | Origin: `{rec['origin_type']}` | Rev: `{rec['revision']}` | Gen: `{rec['generation']}`")
            lines.append(f"- Content: {rec['content']}")
            if rec['evidence_refs']:
                lines.append(f"- Sources: {', '.join(rec['evidence_refs'])}")
            lines.append('')
        return '\n'.join(lines)

    def export_portable_bundle(self, *, scope: str) -> dict[str, Any]:
        """Export portable JSON bundle with manifest hash, redacted content, and tombstones (zero secrets)."""
        with self._lock:
            gen = self.get_scope_generation(scope)
            active = [
                self._row_to_record(r)
                for r in self._conn.execute(
                    "SELECT * FROM everos_records WHERE scope=? AND tombstone=0 AND sensitivity != 'secret' ORDER BY created_at ASC",
                    (scope,),
                ).fetchall()
                if int(r['generation']) == gen
            ]
            tombstones = [
                r['memory_id']
                for r in self._conn.execute(
                    'SELECT memory_id FROM everos_records WHERE scope=? AND tombstone=1', (scope,)
                ).fetchall()
            ]
        payload = {'schema_version': '1.0', 'scope': scope, 'generation': gen, 'records': active, 'tombstones': sorted(tombstones)}
        return {**payload, 'bundle_sha256': _canonical_sha256(payload)}

    def import_portable_bundle(self, bundle: dict[str, Any], *, target_scope: str | None = None) -> dict[str, Any]:
        """Staged, hash-verified import; rejects path traversal and NEVER resurrects tombstoned IDs."""
        if not isinstance(bundle, dict) or bundle.get('schema_version') != '1.0':
            raise ValueError('Unsupported portable memory bundle schema')
        expected_sha = bundle.get('bundle_sha256')
        payload = {k: bundle[k] for k in ('schema_version', 'scope', 'generation', 'records', 'tombstones') if k in bundle}
        if not expected_sha or _canonical_sha256(payload) != expected_sha:
            raise ValueError('PORTABLE_BUNDLE_HASH_MISMATCH')
        scope = target_scope or str(bundle['scope'])
        if not scope or '..' in scope or '\x00' in scope:
            raise ValueError('Invalid target scope in bundle import')
        tombstone_set = set(bundle.get('tombstones') or [])
        imported = 0
        skipped_tombstones = 0
        conflicts: list[str] = []
        with self._lock:
            existing_tombs = {
                r['memory_id'] for r in self._conn.execute('SELECT memory_id FROM everos_records WHERE tombstone=1').fetchall()
            }
            all_tombs = tombstone_set | existing_tombs
        for rec in bundle.get('records') or []:
            mid = str(rec.get('memory_id') or '')
            if mid in all_tombs:
                skipped_tombstones += 1
                continue
            existing = self.get_record(mid, include_tombstone=True)
            if existing and existing['content_hash'] != rec.get('content_hash'):
                conflicts.append(mid)
                continue
            self.put_record(
                memory_id=mid or None,
                kind=rec['kind'],
                subject=rec['subject'],
                content=rec['content'],
                scope=scope,
                owner=rec.get('owner', 'imported'),
                origin_type=rec.get('origin_type', 'explicit'),
                confidence=float(rec.get('confidence', 1.0)),
                evidence_refs=rec.get('evidence_refs') or [],
                source_graph=rec.get('source_graph') or {},
            )
            imported += 1
        return {'imported': imported, 'skipped_tombstones': skipped_tombstones, 'conflicts': conflicts, 'scope': scope}

    def consolidate_idle_batch(self, *, scope: str, max_records: int = 20) -> dict[str, Any]:
        """Opt-in idle consolidation: merges exact duplicate hashes and proposes reviewable clusters."""
        records = self.query(scope=scope, limit=max_records)
        by_hash: dict[str, list[dict[str, Any]]] = {}
        for rec in records:
            if rec['sensitivity'] == 'secret':
                continue
            by_hash.setdefault(rec['content_hash'], []).append(rec)
        duplicates_merged = 0
        for h, group in by_hash.items():
            if len(group) > 1:
                for dup in group[1:]:
                    self.forget_memory(dup['memory_id'])
                    duplicates_merged += 1
        return {'scope': scope, 'scanned': len(records), 'duplicates_merged': duplicates_merged, 'auto_promoted': False}


class ReflexioLearningEngine:
    """Reflexio-patterned corrective learning layer built directly over EverOSMemoryLayer."""

    def __init__(self, memory: EverOSMemoryLayer, *, llm_extractor: Callable[[str], dict[str, Any]] | None = None):
        self.memory = memory
        self._llm_extractor = llm_extractor

    def capture_correction(
        self,
        *,
        text: str,
        scope: str,
        subject: str,
        learning_class: str = 'EXPLICIT_PREFERENCE',
        source_ref: str,
        owner: str = 'owner',
        consent_granted: bool = True,
        expected_generation: int | None = None,
    ) -> dict[str, Any]:
        if learning_class not in LEARNING_CLASSES:
            raise ValueError(f'Unknown learning_class: {learning_class}')
        if not source_ref or not str(source_ref).strip():
            raise ValueError('Learning event requires explicit source_ref/receipt')
        if type(consent_granted) is not bool or not consent_granted:
            raise PermissionError('LEARNING_CONSENT_REQUIRED')

        clean_text = _redact_secrets(str(text or '').strip())
        if not clean_text:
            raise ValueError('Correction text cannot be empty')

        extracted: dict[str, Any] = {'rule': clean_text, 'extractor': 'deterministic'}
        if self._llm_extractor is not None:
            raw_ext = self._llm_extractor(clean_text) or {}
            # Anti-prompt-injection: reject any authority/permission fields from untrusted LLM extractor
            if isinstance(raw_ext, dict):
                bad = {str(k).lower() for k in raw_ext.keys()} & FORBIDDEN_AUTHORITY_FIELDS
                if bad:
                    raise PermissionError(f'LEARNING_AUTHORITY_INJECTION_BLOCKED: {sorted(bad)}')
                extracted = {
                    'rule': _redact_secrets(str(raw_ext.get('rule') or clean_text)),
                    'extractor': 'sanitized_llm',
                }

        # Check for existing active preference/rule on same (scope, subject) to supersede cleanly
        prior = [
            r for r in self.memory.query(scope=scope, kind='corrective', limit=50)
            if r['subject'] == subject and r['source_graph'].get('status', 'accepted') != 'superseded'
        ]
        supersedes_id = None
        if prior and learning_class in ('EXPLICIT_PREFERENCE', 'PROJECT_RULE'):
            supersedes_id = prior[0]['memory_id']
            # Mark prior as superseded in source_graph without deleting provenance
            old_sg = dict(prior[0]['source_graph'])
            old_sg['status'] = 'superseded'
            self.memory.put_record(
                memory_id=prior[0]['memory_id'],
                kind='corrective',
                subject=prior[0]['subject'],
                content=prior[0]['content'],
                scope=scope,
                owner=prior[0]['owner'],
                origin_type=prior[0]['origin_type'],
                confidence=prior[0]['confidence'],
                evidence_refs=prior[0]['evidence_refs'],
                source_graph=old_sg,
                expected_generation=expected_generation,
            )

        is_inferred = learning_class in ('INFERRED_PREFERENCE', 'OBSERVATION', 'CANDIDATE_SKILL')
        status = 'proposed' if is_inferred else 'accepted'
        origin_type = 'inferred' if is_inferred else ('verified' if learning_class == 'VERIFIED_PROCEDURE' else 'explicit')
        rec = self.memory.put_record(
            kind='corrective',
            subject=subject,
            content=extracted['rule'],
            scope=scope,
            owner=owner,
            origin_type=origin_type,
            confidence=0.65 if is_inferred else 0.98,
            evidence_refs=[source_ref],
            source_graph={
                'learning_class': learning_class,
                'status': status,
                'extractor': extracted['extractor'],
                'grants_permission': False,
            },
            supersedes_id=supersedes_id,
            expected_generation=expected_generation,
            consent_granted=consent_granted,
        )
        return {
            'learning_id': rec['memory_id'],
            'learning_class': learning_class,
            'status': status,
            'scope': scope,
            'subject': subject,
            'rule': rec['content'],
            'supersedes_id': supersedes_id,
            'generation': rec['generation'],
            'evidence_refs': rec['evidence_refs'],
            'grants_permission': False,
        }

    def review_learning(self, learning_id: str, *, verdict: str, edited_rule: str | None = None) -> dict[str, Any]:
        if verdict not in ('accepted', 'rejected', 'edited'):
            raise ValueError(f'Invalid learning review verdict: {verdict}')
        rec = self.memory.get_record(learning_id)
        if not rec:
            raise KeyError(f'Unknown or forgotten learning_id: {learning_id}')
        sg = dict(rec['source_graph'])
        sg['status'] = 'accepted' if verdict == 'edited' else verdict
        new_content = _redact_secrets(edited_rule.strip()) if (verdict == 'edited' and edited_rule) else rec['content']
        updated = self.memory.put_record(
            memory_id=learning_id,
            kind='corrective',
            subject=rec['subject'],
            content=new_content,
            scope=rec['scope'],
            owner=rec['owner'],
            origin_type='explicit' if sg['status'] == 'accepted' else rec['origin_type'],
            confidence=0.98 if sg['status'] == 'accepted' else 0.0,
            evidence_refs=rec['evidence_refs'],
            source_graph=sg,
            supersedes_id=rec['supersedes_id'],
        )
        return {'learning_id': learning_id, 'status': sg['status'], 'rule': updated['content'], 'revision': updated['revision']}

    def retrieve_guidance(self, *, scope: str, query_text: str = '', include_proposed: bool = False) -> list[dict[str, Any]]:
        """Retrieve active, revalidated corrective learnings strictly within scope."""
        rows = self.memory.query(scope=scope, text=query_text, kind='corrective', limit=50)
        out = []
        for r in rows:
            st = r['source_graph'].get('status', 'accepted')
            if st in ('superseded', 'rejected'):
                continue
            if not include_proposed and st != 'accepted':
                continue
            out.append({
                'learning_id': r['memory_id'],
                'learning_class': r['source_graph'].get('learning_class', 'EXPLICIT_PREFERENCE'),
                'status': st,
                'subject': r['subject'],
                'rule': r['content'],
                'scope': r['scope'],
                'generation': r['generation'],
                'evidence_refs': r['evidence_refs'],
                'supersedes_id': r['supersedes_id'],
            })
        return out

    def forget_learning(self, learning_id: str) -> dict[str, Any]:
        return self.memory.forget_memory(learning_id)

    def forget_scope(self, scope: str) -> dict[str, Any]:
        return self.memory.forget_scope(scope)
