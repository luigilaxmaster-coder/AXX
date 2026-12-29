"""Axx Knowledge Fabric & Hybrid RAG Index.

Provides a local-first, zero-network, SQLite WAL + NumPy hybrid vector/lexical
retrieval fabric and cross-source entity knowledge graph across:
  - neural_memory
  - code_studio
  - document
  - obsidian_note
  - conversation
  - connector_item
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import datetime as dt
from functools import wraps
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
from typing import TYPE_CHECKING, Any, Iterable, Sequence
import unicodedata

from . import task_memory

if TYPE_CHECKING:
    import numpy as np

AUTHORIZED_SOURCE_KINDS = frozenset({
    'neural_memory',
    'code_studio',
    'document',
    'obsidian_note',
    'conversation',
    'connector_item',
})

EXTENDED_SOURCE_KINDS = AUTHORIZED_SOURCE_KINDS | frozenset({
    'notion_page',
    'logseq_page',
    'zotero_item',
    'readwise_highlight',
    'notebooklm_export',
    'google_drive_doc',
    'onedrive_doc',
    'local_document',
    'pdf_document',
    'email_message',
    'space_context',
})

MEMORY_PARTITIONS = frozenset({
    'personal_memory',
    'document_knowledge',
    'procedural_memory',
})

VECTOR_STORE_BACKENDS: dict[str, dict[str, Any]] = {
    'sqlite_fts5_numpy': {'default': True, 'local': True, 'bundled': True, 'description': 'Default zero-server SQLite FTS5 + NumPy hybrid engine'},
    'qdrant': {'default': False, 'local': False, 'bundled': False, 'description': 'Optional external Qdrant vector store (opt-in)'},
    'pgvector': {'default': False, 'local': False, 'bundled': False, 'description': 'Optional PostgreSQL pgvector extension (opt-in)'},
    'chroma': {'default': False, 'local': False, 'bundled': False, 'description': 'Optional Chroma store (opt-in)'},
    'lancedb': {'default': False, 'local': True, 'bundled': False, 'description': 'Optional LanceDB multimodal store (opt-in)'},
}

DEFAULT_VECTOR_DIM = 256
DEFAULT_CHUNK_SIZE = 600
DEFAULT_CHUNK_OVERLAP = 100

_STOPWORDS = frozenset({
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'has',
    'have', 'in', 'is', 'it', 'of', 'on', 'or', 'that', 'the', 'this', 'to',
    'was', 'were', 'will', 'with',
})

_WIKILINK_RE = re.compile(r'\[\[([^\]|#\n]+)(?:#[^\]|\n]+)?(?:\|[^\]\n]+)?\]\]')
_FILE_PATH_RE = re.compile(
    r'(?<![A-Za-z0-9_])((?:[A-Za-z0-9_.-]+[/\\])+[A-Za-z0-9_.-]+\.[A-Za-z0-9]{1,8}'
    r'|[A-Za-z0-9_.-]+\.(?:py|ts|tsx|js|jsx|md|json|yaml|yml|toml|sql|rs|go|txt|csv|pdf|docx))\b'
)
_DEF_SYMBOL_RE = re.compile(
    r'\b(?:class|def|async\s+def|function|interface|type|struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]{2,80})\b'
)
_CAMEL_SYMBOL_RE = re.compile(r'\b([A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+)\b')
_SNAKE_SYMBOL_RE = re.compile(r'\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b')
_TICKET_ID_RE = re.compile(r'\b([A-Z]{2,10}-\d{1,6}(?:-\d{1,6})?)\b')
_PREFIX_ID_RE = re.compile(r'\b((?:recipe|task|doc|msg|conv|evt|node)[_-][A-Za-z0-9_.-]{2,64})\b')


def _locked(method):
    """Serialize SQLite operations using the instance reentrant lock."""
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return wrapper


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _validate_identifier(value: str, name: str, *, max_len: int = 256) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_len or '\x00' in value:
        raise ValueError(f'Invalid {name}')
    return value.strip()


def _normalize_text(text: str) -> str:
    return ''.join(
        ch for ch in unicodedata.normalize('NFKD', text.casefold())
        if not unicodedata.combining(ch)
    )


def _split_identifier_tokens(text: str) -> list[str]:
    """Extract normalized tokens while splitting CamelCase and snake_case identifiers."""
    if not text:
        return []
    raw_words = re.findall(r'[A-Za-z0-9_.-]+', text)
    tokens: list[str] = []
    for word in raw_words:
        norm_full = _normalize_text(word.strip('._-'))
        if len(norm_full) >= 2:
            tokens.append(norm_full)
        # Split CamelCase then snake/kebab/dot segments
        camel_split = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', word)
        camel_split = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', camel_split)
        for part in re.split(r'[_\-./\s]+', camel_split):
            norm_part = _normalize_text(part)
            if len(norm_part) >= 2 and norm_part != norm_full:
                tokens.append(norm_part)
    return tokens


def compute_semantic_embedding(text: str, dim: int = DEFAULT_VECTOR_DIM) -> np.ndarray:
    """Compute a deterministic L2-normalized float32 semantic vector using numpy.

    Combines signed feature hashing over full tokens, split identifier sub-tokens,
    token bigrams, and character 3/4-grams so zero network or external provider
    is required.
    """
    if dim <= 0:
        raise ValueError('Vector dimension must be positive')
    import numpy as np

    vec = np.zeros(dim, dtype=np.float32)
    if not text or not text.strip():
        return vec

    tokens = _split_identifier_tokens(text)
    features: list[tuple[str, float]] = []

    for tok in tokens:
        weight = 1.0 if tok in _STOPWORDS else 2.2
        features.append((f'tok:{tok}', weight))

    for i in range(len(tokens) - 1):
        features.append((f'bg:{tokens[i]}_{tokens[i + 1]}', 1.4))

    norm_text = re.sub(r'\s+', ' ', _normalize_text(text)).strip()
    if norm_text:
        padded = f' {norm_text} '
        for n in (3, 4):
            if len(padded) >= n:
                for i in range(len(padded) - n + 1):
                    gram = padded[i:i + n]
                    if gram.strip():
                        features.append((f'c{n}:{gram}', 0.55))

    if not features:
        return vec

    indices = np.empty(len(features), dtype=np.int64)
    weights = np.empty(len(features), dtype=np.float32)
    for i, (feat, w) in enumerate(features):
        digest = hashlib.blake2b(feat.encode('utf-8'), digest_size=8).digest()
        hv = int.from_bytes(digest, 'little')
        indices[i] = hv % dim
        sign = 1.0 if ((hv >> 17) & 1) == 0 else -1.0
        weights[i] = sign * w

    np.add.at(vec, indices, weights)
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec /= np.float32(norm)
    return vec.astype(np.float32)


def _chunk_text(text: str, chunk_size: int = DEFAULT_CHUNK_SIZE, chunk_overlap: int = DEFAULT_CHUNK_OVERLAP) -> list[str]:
    """Split text deterministically into overlapping chunks along natural boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    step = max(1, chunk_size - max(0, min(chunk_overlap, chunk_size - 1)))
    chunks: list[str] = []
    start = 0
    total = len(cleaned)
    while start < total:
        end = min(total, start + chunk_size)
        if end < total:
            # Prefer breaking on paragraph, newline, or whitespace near the end
            window_start = start + max(1, chunk_size // 2)
            split_at = -1
            for sep in ('\n\n', '\n', '. ', ' '):
                pos = cleaned.rfind(sep, window_start, end)
                if pos > start:
                    split_at = pos + len(sep)
                    break
            if split_at > start:
                end = split_at
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= total:
            break
        next_start = max(start + 1, end - chunk_overlap)
        if next_start <= start:
            next_start = start + step
        start = next_start
    return chunks


def _extract_entities(
    *,
    source_kind: str,
    source_ref: str,
    title: str,
    content: str,
    metadata: dict[str, Any],
) -> list[dict[str, str]]:
    """Extract normalized entities (wikilinks, file paths, code symbols, identifiers)."""
    combined = f'{title}\n{source_ref}\n{content}'
    found: dict[str, dict[str, str]] = {}

    def add(kind: str, raw_name: str, relation: str = 'mentions') -> None:
        name = raw_name.strip().replace('\\', '/')
        if not name or len(name) < 2 or len(name) > 200:
            return
        norm = _normalize_text(name)
        if kind == 'wikilink' and norm.endswith('.md'):
            norm = norm[:-3]
            name = name[:-3] if name.lower().endswith('.md') else name
        if not norm or norm in _STOPWORDS:
            return
        key = f'{kind}:{norm}' if kind == 'file_path' else f'ent:{norm}'
        existing = found.get(key)
        priority = {'symbol': 4, 'file_path': 3, 'wikilink': 2, 'identifier': 1}
        if existing is None:
            found[key] = {
                'key': key,
                'kind': kind,
                'canonical_name': name,
                'normalized_name': norm,
                'relation': relation,
            }
        else:
            if priority.get(kind, 0) > priority.get(existing['kind'], 0):
                existing['kind'] = kind
                existing['canonical_name'] = name
            if relation == 'defines':
                existing['relation'] = 'defines'

    # 1. Source reference as file_path / wikilink stem
    if source_ref and ('/' in source_ref or '\\' in source_ref or '.' in source_ref):
        add('file_path', source_ref, relation='defines')
        stem = Path(source_ref.replace('\\', '/')).stem
        if stem and len(stem) >= 3 and stem not in _STOPWORDS:
            add('wikilink' if source_kind == 'obsidian_note' else 'identifier', stem, relation='defines')

    # 2. Markdown [[wikilinks]]
    for match in _WIKILINK_RE.finditer(combined):
        add('wikilink', match.group(1), relation='links_to')

    # 3. File paths
    for match in _FILE_PATH_RE.finditer(combined):
        add('file_path', match.group(1), relation='references_file')

    # 4. Code definitions and symbols
    for match in _DEF_SYMBOL_RE.finditer(combined):
        add('symbol', match.group(1), relation='defines')
    for match in _CAMEL_SYMBOL_RE.finditer(combined):
        add('symbol', match.group(1), relation='mentions')
    for match in _SNAKE_SYMBOL_RE.finditer(combined):
        tok = match.group(1)
        if len(tok) >= 4:
            add('symbol', tok, relation='mentions')

    # 5. Structured identifiers (ADRs, tickets, recipe/task IDs)
    for match in _TICKET_ID_RE.finditer(combined):
        add('identifier', match.group(1), relation='mentions')
    for match in _PREFIX_ID_RE.finditer(combined):
        add('identifier', match.group(1), relation='mentions')

    # 6. Explicit entities from metadata if provided
    explicit = metadata.get('entities')
    if isinstance(explicit, list):
        for item in explicit:
            if isinstance(item, str):
                add('identifier', item, relation='mentions')
            elif isinstance(item, dict) and isinstance(item.get('name'), str):
                add(str(item.get('kind') or 'identifier'), item['name'], relation=str(item.get('relation') or 'mentions'))

    return list(found.values())


class KnowledgeFabricIndex:
    """SQLite WAL + NumPy hybrid vector/lexical RAG and cross-source entity fabric."""

    def __init__(
        self,
        db_path: str | Path = 'knowledge_fabric.db',
        *,
        vector_dim: int = DEFAULT_VECTOR_DIM,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    ):
        self._is_memory = str(db_path) == ':memory:'
        self.db_path = Path(db_path) if not self._is_memory else Path(':memory:')
        if not self._is_memory:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.vector_dim = int(vector_dim)
        self.chunk_size = int(chunk_size)
        self.chunk_overlap = int(chunk_overlap)
        if self.vector_dim <= 0 or self.chunk_size <= 0 or self.chunk_overlap < 0:
            raise ValueError('Invalid KnowledgeFabricIndex configuration')

        self.lock = threading.RLock()
        self.db: sqlite3.Connection | None = sqlite3.connect(
            ':memory:' if self._is_memory else str(self.db_path),
            timeout=10.0,
            check_same_thread=False,
            cached_statements=0,
        )
        self.db.row_factory = sqlite3.Row
        try:
            self._init_schema()
        except Exception:
            self.close()
            raise

    def _require_db(self) -> sqlite3.Connection:
        if self.db is None:
            raise RuntimeError('KnowledgeFabricIndex is closed')
        return self.db

    @contextmanager
    def _write(self):
        with self.lock:
            db = self._require_db()
            if db.in_transaction:
                yield db
            else:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    yield db

    @_locked
    def _init_schema(self) -> None:
        db = self._require_db()
        if not self._is_memory:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_documents (
                    doc_id TEXT PRIMARY KEY,
                    source_kind TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    doc_sha256 TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            ''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_docs_tenant ON kf_documents(project_id, scope)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_docs_source ON kf_documents(source_kind, source_ref)')

            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL REFERENCES kf_documents(doc_id) ON DELETE CASCADE,
                    chunk_index INTEGER NOT NULL,
                    source_kind TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    doc_sha256 TEXT NOT NULL,
                    content TEXT NOT NULL,
                    token_count INTEGER NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                )
            ''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_chunks_doc ON kf_chunks(doc_id)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_chunks_tenant ON kf_chunks(project_id, scope)')

            db.execute('''
                CREATE VIRTUAL TABLE IF NOT EXISTS kf_chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    doc_id UNINDEXED,
                    project_id UNINDEXED,
                    scope UNINDEXED,
                    title,
                    content,
                    tokenize='unicode61 remove_diacritics 2'
                )
            ''')

            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_vectors (
                    chunk_id TEXT PRIMARY KEY REFERENCES kf_chunks(chunk_id) ON DELETE CASCADE,
                    doc_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    norm REAL NOT NULL,
                    vector_blob BLOB NOT NULL
                )
            ''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_vectors_doc ON kf_vectors(doc_id)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_vectors_tenant ON kf_vectors(project_id, scope)')

            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_entities (
                    entity_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                )
            ''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_entities_tenant ON kf_entities(project_id, normalized_name)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_entities_doc ON kf_entities(doc_id)')

            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_edges (
                    edge_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    source_kind TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    from_entity TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    to_entity TEXT NOT NULL,
                    weight REAL NOT NULL DEFAULT 1.0
                )
            ''')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_edges_doc ON kf_edges(doc_id)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_edges_from ON kf_edges(project_id, from_entity)')
            db.execute('CREATE INDEX IF NOT EXISTS idx_kf_edges_to ON kf_edges(project_id, to_entity)')

            db.execute('''
                CREATE TABLE IF NOT EXISTS kf_revocations (
                    project_id TEXT NOT NULL DEFAULT '',
                    scope TEXT NOT NULL,
                    revoked_at TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (project_id, scope)
                )
            ''')
            # Additive migration for memory_partition and account_id isolation (no auto-merge across accounts).
            doc_cols = {r[1] for r in db.execute('PRAGMA table_info(kf_documents)')}
            if 'memory_partition' not in doc_cols:
                db.execute("ALTER TABLE kf_documents ADD COLUMN memory_partition TEXT NOT NULL DEFAULT 'document_knowledge'")
            if 'account_id' not in doc_cols:
                db.execute("ALTER TABLE kf_documents ADD COLUMN account_id TEXT NOT NULL DEFAULT 'default'")

    def close(self) -> None:
        """Close the underlying SQLite connection cleanly."""
        with self.lock:
            if getattr(self, 'db', None) is not None:
                try:
                    self.db.close()
                finally:
                    self.db = None

    def __enter__(self) -> KnowledgeFabricIndex:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    @_locked
    def is_scope_revoked(self, scope: str, *, project_id: str | None = None) -> bool:
        db = self._require_db()
        scope_val = _validate_identifier(scope, 'scope')
        if project_id is None:
            row = db.execute(
                "SELECT 1 FROM kf_revocations WHERE scope=? AND project_id='' LIMIT 1",
                (scope_val,),
            ).fetchone()
            return row is not None
        proj_val = _validate_identifier(project_id, 'project_id')
        row = db.execute(
            "SELECT 1 FROM kf_revocations WHERE scope=? AND project_id IN ('', ?) LIMIT 1",
            (scope_val, proj_val),
        ).fetchone()
        return row is not None

    def _revoked_scopes_for_project(self, db: sqlite3.Connection, project_id: str) -> set[str]:
        rows = db.execute(
            "SELECT scope FROM kf_revocations WHERE project_id IN ('', ?)",
            (project_id,),
        ).fetchall()
        return {row['scope'] for row in rows}

    def _purge_document_locked(self, db: sqlite3.Connection, doc_id: str) -> dict[str, int]:
        """Physically remove a document and all dependent chunks, vectors, edges, and orphan entities."""
        doc_row = db.execute('SELECT project_id FROM kf_documents WHERE doc_id=?', (doc_id,)).fetchone()
        project_id = doc_row['project_id'] if doc_row else None

        vectors_purged = db.execute('DELETE FROM kf_vectors WHERE doc_id=?', (doc_id,)).rowcount
        db.execute('DELETE FROM kf_chunks_fts WHERE doc_id=?', (doc_id,))
        chunks_purged = db.execute('DELETE FROM kf_chunks WHERE doc_id=?', (doc_id,)).rowcount

        doc_node_id = f'{project_id}::doc::{doc_id}' if project_id else None
        if doc_node_id:
            edges_purged = db.execute(
                'DELETE FROM kf_edges WHERE doc_id=? OR from_entity=? OR to_entity=?',
                (doc_id, doc_node_id, doc_node_id),
            ).rowcount
            entities_purged = db.execute(
                'DELETE FROM kf_entities WHERE entity_id=?',
                (doc_node_id,),
            ).rowcount
        else:
            edges_purged = db.execute('DELETE FROM kf_edges WHERE doc_id=?', (doc_id,)).rowcount
            entities_purged = 0

        docs_purged = db.execute('DELETE FROM kf_documents WHERE doc_id=?', (doc_id,)).rowcount

        # Prune entities orphaned by this deletion and reassign shared entities that still have edges
        orphan_rows = db.execute(
            '''SELECT e.entity_id, e.doc_id FROM kf_entities e
               WHERE (e.doc_id=? OR e.kind='document_node')
                 AND NOT EXISTS (
                     SELECT 1 FROM kf_edges ed
                     WHERE ed.from_entity=e.entity_id OR ed.to_entity=e.entity_id
                 )''',
            (doc_id,),
        ).fetchall()
        for row in orphan_rows:
            entities_purged += db.execute('DELETE FROM kf_entities WHERE entity_id=?', (row['entity_id'],)).rowcount

        # Re-anchor any shared entity whose primary doc_id was the deleted document
        surviving = db.execute(
            '''SELECT e.entity_id, ed.doc_id, ed.scope, ed.source_kind, ed.source_ref
               FROM kf_entities e
               JOIN kf_edges ed ON ed.to_entity=e.entity_id OR ed.from_entity=e.entity_id
               WHERE e.doc_id=?
               GROUP BY e.entity_id''',
            (doc_id,),
        ).fetchall()
        for row in surviving:
            db.execute(
                '''UPDATE kf_entities SET doc_id=?, scope=?, source_kind=?, source_ref=?
                   WHERE entity_id=?''',
                (row['doc_id'], row['scope'], row['source_kind'], row['source_ref'], row['entity_id']),
            )

        return {
            'documents_purged': docs_purged,
            'chunks_purged': chunks_purged,
            'vectors_purged': vectors_purged,
            'edges_purged': edges_purged,
            'entities_purged': entities_purged,
        }

    def revoke_source(self, source_ref: str, *, project_id: str = 'default') -> dict[str, int]:
        """Purge every indexed document, chunk, FTS5 entry, vector, and edge for a revoked source."""
        source_ref_val = _validate_identifier(source_ref, 'source_ref', max_len=1024)
        project_val = _validate_identifier(project_id, 'project_id')
        totals = {
            'documents_purged': 0,
            'chunks_purged': 0,
            'vectors_purged': 0,
            'edges_purged': 0,
            'entities_purged': 0,
        }
        with self._write() as db:
            rows = db.execute(
                'SELECT doc_id FROM kf_documents WHERE project_id=? AND source_ref=?',
                (project_val, source_ref_val),
            ).fetchall()
            for r in rows:
                res = self._purge_document_locked(db, r['doc_id'])
                for k, v in res.items():
                    totals[k] = totals.get(k, 0) + int(v)
        return totals

    def index_document(
        self,
        *,
        doc_id: str,
        source_kind: str,
        source_ref: str,
        content: str,
        project_id: str = 'default',
        scope: str = 'default',
        title: str = '',
        doc_sha256: str | None = None,
        metadata: dict[str, Any] | None = None,
        force: bool = False,
        memory_partition: str = 'document_knowledge',
        account_id: str = 'default',
    ) -> dict[str, Any]:
        """Index or incrementally update a document across chunks, vectors, FTS5, and entities."""
        import numpy as np

        doc_id_val = _validate_identifier(doc_id, 'doc_id')
        if source_kind not in EXTENDED_SOURCE_KINDS:
            raise ValueError(f'Unsupported source_kind: {source_kind}')
        if memory_partition not in MEMORY_PARTITIONS:
            raise ValueError(f'Unsupported memory_partition: {memory_partition}')
        account_val = _validate_identifier(account_id, 'account_id')
        source_ref_val = _validate_identifier(source_ref, 'source_ref', max_len=1024)
        project_val = _validate_identifier(project_id, 'project_id')
        scope_val = _validate_identifier(scope, 'scope')
        if not isinstance(content, str):
            raise ValueError('content must be a string')
        title_val = str(title or '')
        meta = dict(metadata or {})
        meta_json = json.dumps(meta, sort_keys=True, ensure_ascii=False, allow_nan=False)

        computed_sha = doc_sha256 or hashlib.sha256(content.encode('utf-8')).hexdigest()
        if not isinstance(computed_sha, str) or not computed_sha:
            raise ValueError('Invalid doc_sha256')

        with self._write() as db:
            if self.is_scope_revoked(scope_val, project_id=project_val):
                raise PermissionError(f'Scope "{scope_val}" is revoked for project "{project_val}"')

            existing = db.execute(
                '''SELECT doc_id, project_id, scope, source_kind, source_ref, title, doc_sha256, chunk_count, created_at
                   FROM kf_documents WHERE doc_id=?''',
                (doc_id_val,),
            ).fetchone()
            if existing is not None:
                if existing['project_id'] != project_val:
                    raise PermissionError(f'doc_id "{doc_id_val}" belongs to a different project_id')
                if (
                    not force
                    and existing['doc_sha256'] == computed_sha
                    and existing['scope'] == scope_val
                    and existing['source_kind'] == source_kind
                    and existing['source_ref'] == source_ref_val
                    and existing['title'] == title_val
                ):
                    return {
                        'doc_id': doc_id_val,
                        'doc_sha256': computed_sha,
                        'status': 'skipped',
                        'indexed': False,
                        'chunk_count': int(existing['chunk_count']),
                        'entity_count': 0,
                    }
                self._purge_document_locked(db, doc_id_val)

            now_iso = _utc_now_iso()
            created_at = existing['created_at'] if existing is not None else now_iso
            chunks = _chunk_text(content, self.chunk_size, self.chunk_overlap)

            db.execute(
                '''INSERT INTO kf_documents(
                       doc_id, source_kind, source_ref, project_id, scope, title,
                       doc_sha256, metadata_json, chunk_count, created_at, updated_at,
                       memory_partition, account_id
                   ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (
                    doc_id_val, source_kind, source_ref_val, project_val, scope_val, title_val,
                    computed_sha, meta_json, len(chunks), created_at, now_iso,
                    memory_partition, account_val,
                ),
            )

            for idx, chunk_text in enumerate(chunks):
                chunk_id = f'{doc_id_val}::c{idx}'
                tokens = _split_identifier_tokens(chunk_text)
                db.execute(
                    '''INSERT INTO kf_chunks(
                           chunk_id, doc_id, chunk_index, source_kind, source_ref,
                           project_id, scope, doc_sha256, content, token_count, metadata_json
                       ) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                    (
                        chunk_id, doc_id_val, idx, source_kind, source_ref_val,
                        project_val, scope_val, computed_sha, chunk_text, len(tokens), meta_json,
                    ),
                )
                db.execute(
                    '''INSERT INTO kf_chunks_fts(chunk_id, doc_id, project_id, scope, title, content)
                       VALUES(?,?,?,?,?,?)''',
                    (chunk_id, doc_id_val, project_val, scope_val, title_val if idx == 0 else '', chunk_text),
                )
                embed_input = f'{title_val}\n{chunk_text}' if (idx == 0 and title_val) else chunk_text
                vec = compute_semantic_embedding(embed_input, dim=self.vector_dim)
                norm = float(np.linalg.norm(vec))
                db.execute(
                    '''INSERT INTO kf_vectors(chunk_id, doc_id, project_id, scope, dim, norm, vector_blob)
                       VALUES(?,?,?,?,?,?,?)''',
                    (chunk_id, doc_id_val, project_val, scope_val, self.vector_dim, norm, vec.tobytes()),
                )

            # Extract and link entities for this document
            doc_node_id = f'{project_val}::doc::{doc_id_val}'
            doc_label = title_val or Path(source_ref_val.replace('\\', '/')).name or doc_id_val
            db.execute(
                '''INSERT INTO kf_entities(
                       entity_id, project_id, kind, canonical_name, normalized_name,
                       doc_id, scope, source_kind, source_ref, metadata_json
                   ) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                (
                    doc_node_id, project_val, 'document_node', doc_label, _normalize_text(doc_label),
                    doc_id_val, scope_val, source_kind, source_ref_val, meta_json,
                ),
            )

            extracted = _extract_entities(
                source_kind=source_kind,
                source_ref=source_ref_val,
                title=title_val,
                content=content,
                metadata=meta,
            )
            for ent in extracted:
                entity_id = f"{project_val}::{ent['key']}"
                db.execute(
                    '''INSERT INTO kf_entities(
                           entity_id, project_id, kind, canonical_name, normalized_name,
                           doc_id, scope, source_kind, source_ref, metadata_json
                       ) VALUES(?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(entity_id) DO UPDATE SET
                           kind=CASE
                               WHEN excluded.kind='symbol' THEN 'symbol'
                               WHEN kf_entities.kind='symbol' THEN 'symbol'
                               ELSE excluded.kind
                           END,
                           canonical_name=excluded.canonical_name''',
                    (
                        entity_id, project_val, ent['kind'], ent['canonical_name'], ent['normalized_name'],
                        doc_id_val, scope_val, source_kind, source_ref_val, '{}',
                    ),
                )
                edge_id = hashlib.blake2b(
                    f"{doc_node_id}|{ent['relation']}|{entity_id}".encode('utf-8'),
                    digest_size=16,
                ).hexdigest()
                db.execute(
                    '''INSERT OR REPLACE INTO kf_edges(
                           edge_id, project_id, doc_id, scope, source_kind, source_ref,
                           from_entity, relation, to_entity, weight
                       ) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (
                        edge_id, project_val, doc_id_val, scope_val, source_kind, source_ref_val,
                        doc_node_id, ent['relation'], entity_id,
                        1.5 if ent['relation'] == 'defines' else 1.0,
                    ),
                )

            return {
                'doc_id': doc_id_val,
                'doc_sha256': computed_sha,
                'status': 'updated' if existing is not None else 'indexed',
                'indexed': True,
                'chunk_count': len(chunks),
                'entity_count': len(extracted),
            }

    def delete_document(self, doc_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Physically purge a document and all of its chunks, vectors, edges, and orphan entities."""
        doc_id_val = _validate_identifier(doc_id, 'doc_id')
        with self._write() as db:
            row = db.execute('SELECT project_id FROM kf_documents WHERE doc_id=?', (doc_id_val,)).fetchone()
            if row is None:
                return {
                    'deleted': False,
                    'doc_id': doc_id_val,
                    'documents_purged': 0,
                    'chunks_purged': 0,
                    'vectors_purged': 0,
                    'edges_purged': 0,
                    'entities_purged': 0,
                }
            if project_id is not None and row['project_id'] != _validate_identifier(project_id, 'project_id'):
                raise PermissionError(f'doc_id "{doc_id_val}" belongs to a different project_id')
            counts = self._purge_document_locked(db, doc_id_val)
            return {'deleted': True, 'doc_id': doc_id_val, **counts}

    def revoke_scope(
        self,
        scope: str,
        *,
        project_id: str | None = None,
        reason: str = 'revoked',
    ) -> dict[str, Any]:
        """Record scope revocation and physically purge all matching documents, vectors, and edges."""
        scope_val = _validate_identifier(scope, 'scope')
        proj_key = _validate_identifier(project_id, 'project_id') if project_id is not None else ''
        with self._write() as db:
            db.execute(
                '''INSERT INTO kf_revocations(project_id, scope, revoked_at, reason)
                   VALUES(?,?,?,?)
                   ON CONFLICT(project_id, scope) DO UPDATE SET
                       revoked_at=excluded.revoked_at,
                       reason=excluded.reason''',
                (proj_key, scope_val, _utc_now_iso(), str(reason or '')[:240]),
            )
            if project_id is not None:
                doc_rows = db.execute(
                    'SELECT doc_id FROM kf_documents WHERE project_id=? AND scope=?',
                    (proj_key, scope_val),
                ).fetchall()
            else:
                doc_rows = db.execute(
                    'SELECT doc_id FROM kf_documents WHERE scope=?',
                    (scope_val,),
                ).fetchall()

            totals = {
                'documents_purged': 0,
                'chunks_purged': 0,
                'vectors_purged': 0,
                'edges_purged': 0,
                'entities_purged': 0,
            }
            for row in doc_rows:
                counts = self._purge_document_locked(db, row['doc_id'])
                for k, v in counts.items():
                    totals[k] += v

            return {'revoked': True, 'scope': scope_val, 'project_id': project_id, **totals}

    def restore_scope(self, scope: str, *, project_id: str | None = None) -> bool:
        """Remove a scope revocation entry."""
        scope_val = _validate_identifier(scope, 'scope')
        proj_key = _validate_identifier(project_id, 'project_id') if project_id is not None else ''
        with self._write() as db:
            removed = db.execute(
                'DELETE FROM kf_revocations WHERE project_id=? AND scope=?',
                (proj_key, scope_val),
            ).rowcount
            return removed > 0

    def _compute_lexical_scores(
        self,
        db: sqlite3.Connection,
        query: str,
        candidate_chunks: Sequence[sqlite3.Row],
        *,
        project_id: str,
        active_scopes: Sequence[str],
    ) -> dict[str, float]:
        """Compute normalized BM25 + FTS5 lexical scores across candidate chunks."""
        if not candidate_chunks:
            return {}
        raw_query_words = [
            _normalize_text(w.strip('._-'))
            for w in re.findall(r'[A-Za-z0-9_.-]+', query)
        ]
        query_terms = list(dict.fromkeys(w for w in raw_query_words if len(w) >= 2))
        if not query_terms:
            return {}

        # 1. Query SQLite FTS5 for inverted-index rank & diacritic-insensitive matches
        fts_terms = [f'"{term.replace(chr(34), "")}"' for term in query_terms if term]
        fts_scores: dict[str, float] = {}
        if fts_terms:
            fts_expr = ' OR '.join(fts_terms)
            scope_placeholders = ','.join('?' for _ in active_scopes)
            try:
                fts_rows = db.execute(
                    f'''SELECT chunk_id, bm25(kf_chunks_fts) AS rank
                        FROM kf_chunks_fts
                        WHERE project_id=? AND scope IN ({scope_placeholders})
                          AND kf_chunks_fts MATCH ?''',
                    (project_id, *active_scopes, fts_expr),
                ).fetchall()
                for row in fts_rows:
                    raw_bm25 = max(0.0, -float(row['rank']))
                    fts_scores[row['chunk_id']] = raw_bm25 / (raw_bm25 + 1.0)
            except sqlite3.OperationalError:
                fts_scores = {}

        # 2. Smoothed BM25 scoring over candidate corpus (handles small N=1..2 corpora cleanly)
        n_docs = len(candidate_chunks)
        doc_tokens: dict[str, list[str]] = {}
        df: dict[str, int] = {t: 0 for t in query_terms}
        total_len = 0
        for row in candidate_chunks:
            toks = _split_identifier_tokens(f"{row['title']} {row['content']}")
            doc_tokens[row['chunk_id']] = toks
            total_len += len(toks)
            tok_set = set(toks)
            for term in query_terms:
                if term in tok_set:
                    df[term] += 1

        avg_dl = max(1.0, total_len / max(1, n_docs))
        k1 = 1.5
        b = 0.75
        norm_query = _normalize_text(query).strip()

        raw_scores: dict[str, float] = {}
        max_possible = 0.0
        for term in query_terms:
            idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            max_possible += idf * (k1 + 1.0)
        max_possible = max(1e-6, max_possible)

        for row in candidate_chunks:
            cid = row['chunk_id']
            toks = doc_tokens[cid]
            dl = max(1, len(toks))
            tf_map: dict[str, int] = {}
            for t in toks:
                tf_map[t] = tf_map.get(t, 0) + 1

            bm25_sum = 0.0
            matched_terms = 0
            for term in query_terms:
                tf = tf_map.get(term, 0)
                if tf > 0:
                    matched_terms += 1
                    idf = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
                    denom = tf + k1 * (1.0 - b + b * (dl / avg_dl))
                    bm25_sum += idf * ((tf * (k1 + 1.0)) / denom)

            coverage = matched_terms / len(query_terms)
            bm25_norm = min(1.0, bm25_sum / max_possible)
            fts_part = fts_scores.get(cid, 0.0)

            phrase_bonus = 0.0
            if norm_query and norm_query in _normalize_text(f"{row['title']} {row['content']}"):
                phrase_bonus = 0.25

            combined = min(1.0, 0.55 * bm25_norm + 0.25 * coverage + 0.20 * fts_part + phrase_bonus)
            if matched_terms == 0 and fts_part == 0.0 and phrase_bonus == 0.0:
                combined = 0.0
            raw_scores[cid] = combined

        return raw_scores

    @_locked
    def search(
        self,
        query: str,
        *,
        project_id: str = 'default',
        allowed_scopes: Sequence[str] | None = None,
        source_kinds: Sequence[str] | None = None,
        mode: str = 'hybrid',
        limit: int = 10,
        vector_weight: float = 0.55,
        lexical_weight: float = 0.45,
        min_score: float = 0.0,
        include_content: bool = True,
    ) -> list[dict[str, Any]]:
        """Hybrid vector + BM25/FTS5 search with strict tenant and scope isolation."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError('query must be a non-empty string')
        if mode not in ('hybrid', 'vector', 'lexical'):
            raise ValueError(f'Unsupported search mode: {mode}')
        if type(limit) is not int or limit <= 0 or limit > 200:
            raise ValueError('limit must be an integer between 1 and 200')

        project_val = _validate_identifier(project_id, 'project_id')
        db = self._require_db()
        revoked = self._revoked_scopes_for_project(db, project_val)

        if allowed_scopes is not None:
            requested = [_validate_identifier(s, 'scope') for s in allowed_scopes]
            active_scopes = [s for s in dict.fromkeys(requested) if s not in revoked]
        else:
            rows = db.execute(
                'SELECT DISTINCT scope FROM kf_chunks WHERE project_id=?',
                (project_val,),
            ).fetchall()
            active_scopes = [row['scope'] for row in rows if row['scope'] not in revoked]

        if not active_scopes:
            return []

        valid_kinds: list[str] | None = None
        if source_kinds is not None:
            valid_kinds = []
            for kind in source_kinds:
                if kind not in AUTHORIZED_SOURCE_KINDS:
                    raise ValueError(f'Unsupported source_kind filter: {kind}')
                valid_kinds.append(kind)
            if not valid_kinds:
                return []

        scope_ph = ','.join('?' for _ in active_scopes)
        params: list[Any] = [project_val, *active_scopes]
        kind_clause = ''
        if valid_kinds is not None:
            kind_ph = ','.join('?' for _ in valid_kinds)
            kind_clause = f' AND c.source_kind IN ({kind_ph})'
            params.extend(valid_kinds)

        rows = db.execute(
            f'''SELECT c.chunk_id, c.doc_id, c.chunk_index, c.source_kind, c.source_ref,
                       c.project_id, c.scope, c.doc_sha256, c.content, c.metadata_json,
                       d.title, v.vector_blob, v.dim
                FROM kf_chunks c
                JOIN kf_documents d ON d.doc_id = c.doc_id
                JOIN kf_vectors v ON v.chunk_id = c.chunk_id
                WHERE c.project_id=? AND c.scope IN ({scope_ph}){kind_clause}
                ORDER BY c.doc_id ASC, c.chunk_index ASC''',
            params,
        ).fetchall()
        if not rows:
            return []

        # Vector cosine similarities (NumPy matrix dot product)
        import numpy as np

        q_vec = compute_semantic_embedding(query, dim=self.vector_dim)
        matrix = np.vstack([
            np.frombuffer(row['vector_blob'], dtype=np.float32, count=row['dim'])
            for row in rows
        ])
        raw_sims = matrix @ q_vec

        # BM25/FTS5 lexical scores
        lexical_map = self._compute_lexical_scores(
            db, query, rows, project_id=project_val, active_scopes=active_scopes,
        )

        total_weight = vector_weight + lexical_weight
        vw = (vector_weight / total_weight) if total_weight > 0 else 0.5
        lw = (lexical_weight / total_weight) if total_weight > 0 else 0.5

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, row in enumerate(rows):
            cid = row['chunk_id']
            v_score = float(max(0.0, min(1.0, float(raw_sims[idx]))))
            l_score = float(lexical_map.get(cid, 0.0))

            if mode == 'vector':
                h_score = v_score
                if h_score <= 0.0:
                    continue
            elif mode == 'lexical':
                h_score = l_score
                if h_score <= 0.0:
                    continue
            else:
                h_score = vw * v_score + lw * l_score
                if v_score <= 0.0 and l_score <= 0.0:
                    continue

            if h_score < min_score:
                continue

            item: dict[str, Any] = {
                'chunk_id': cid,
                'doc_id': row['doc_id'],
                'chunk_index': int(row['chunk_index']),
                'source_kind': row['source_kind'],
                'source_ref': row['source_ref'],
                'title': row['title'],
                'doc_sha256': row['doc_sha256'],
                'project_id': row['project_id'],
                'scope': row['scope'],
                'vector_score': round(v_score, 6),
                'lexical_score': round(l_score, 6),
                'hybrid_score': round(h_score, 6),
                'metadata': json.loads(row['metadata_json']),
            }
            if include_content:
                item['content'] = row['content']
            scored.append((h_score, item))

        scored.sort(key=lambda pair: (-pair[0], -pair[1]['lexical_score'], -pair[1]['vector_score'], pair[1]['chunk_id']))
        return [pair[1] for pair in scored[:limit]]

    @_locked
    def get_related_context(
        self,
        *,
        query: str | None = None,
        doc_id: str | None = None,
        project_id: str = 'default',
        allowed_scopes: Sequence[str] | None = None,
        depth: int = 2,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Traverse cross-source entity & edge graph to surface linked entities and documents."""
        if not query and not doc_id:
            raise ValueError('Either query or doc_id must be provided')
        if type(depth) is not int or depth < 1 or depth > 4:
            raise ValueError('depth must be between 1 and 4')

        project_val = _validate_identifier(project_id, 'project_id')
        db = self._require_db()
        revoked = self._revoked_scopes_for_project(db, project_val)

        if allowed_scopes is not None:
            requested = [_validate_identifier(s, 'scope') for s in allowed_scopes]
            active_scopes = {s for s in requested if s not in revoked}
        else:
            rows = db.execute(
                'SELECT DISTINCT scope FROM kf_documents WHERE project_id=?',
                (project_val,),
            ).fetchall()
            active_scopes = {row['scope'] for row in rows if row['scope'] not in revoked}

        if not active_scopes:
            return {'entities': [], 'edges': [], 'related_documents': [], 'chunks': []}

        seed_entities: set[str] = set()
        if doc_id is not None:
            doc_val = _validate_identifier(doc_id, 'doc_id')
            doc_row = db.execute(
                'SELECT scope FROM kf_documents WHERE doc_id=? AND project_id=?',
                (doc_val, project_val),
            ).fetchone()
            if doc_row and doc_row['scope'] in active_scopes:
                seed_entities.add(f'{project_val}::doc::{doc_val}')

        if query:
            raw_words = [
                _normalize_text(w.strip('._-'))
                for w in re.findall(r'[A-Za-z0-9_.-]+', query)
            ]
            norm_q = _normalize_text(query).strip()
            candidates = list(dict.fromkeys([norm_q, *(w for w in raw_words if len(w) >= 2)]))
            for cand in candidates:
                if len(cand) < 2:
                    continue
                like = f'%{cand}%'
                ent_rows = db.execute(
                    '''SELECT entity_id FROM kf_entities
                       WHERE project_id=? AND (normalized_name LIKE ? OR canonical_name LIKE ?)''',
                    (project_val, like, like),
                ).fetchall()
                for row in ent_rows:
                    seed_entities.add(row['entity_id'])

        if not seed_entities:
            return {'entities': [], 'edges': [], 'related_documents': [], 'chunks': []}

        visited_entities: set[str] = set()
        collected_edges: dict[str, dict[str, Any]] = {}
        queue: deque[tuple[str, int]] = deque((eid, 0) for eid in sorted(seed_entities))

        while queue:
            curr_eid, hop = queue.popleft()
            if curr_eid in visited_entities:
                continue
            visited_entities.add(curr_eid)
            if hop >= depth:
                continue

            edge_rows = db.execute(
                '''SELECT edge_id, doc_id, scope, source_kind, source_ref, from_entity, relation, to_entity, weight
                   FROM kf_edges
                   WHERE project_id=? AND (from_entity=? OR to_entity=?)''',
                (project_val, curr_eid, curr_eid),
            ).fetchall()
            for erow in edge_rows:
                if erow['scope'] not in active_scopes:
                    continue
                collected_edges[erow['edge_id']] = {
                    'edge_id': erow['edge_id'],
                    'doc_id': erow['doc_id'],
                    'scope': erow['scope'],
                    'source_kind': erow['source_kind'],
                    'source_ref': erow['source_ref'],
                    'from_entity': erow['from_entity'],
                    'relation': erow['relation'],
                    'to_entity': erow['to_entity'],
                    'weight': float(erow['weight']),
                }
                neighbor = erow['to_entity'] if erow['from_entity'] == curr_eid else erow['from_entity']
                if neighbor not in visited_entities:
                    queue.append((neighbor, hop + 1))

        if not visited_entities:
            return {'entities': [], 'edges': [], 'related_documents': [], 'chunks': []}

        edge_entity_ids: set[str] = set()
        related_doc_ids: set[str] = set()
        for edge in collected_edges.values():
            edge_entity_ids.add(edge['from_entity'])
            edge_entity_ids.add(edge['to_entity'])
            related_doc_ids.add(edge['doc_id'])
        if doc_id is not None and f'{project_val}::doc::{doc_id}' in visited_entities:
            related_doc_ids.add(doc_id)

        entities_out: list[dict[str, Any]] = []
        if edge_entity_ids:
            ent_ph = ','.join('?' for _ in edge_entity_ids)
            ent_rows = db.execute(
                f'''SELECT entity_id, kind, canonical_name, normalized_name, doc_id, scope, source_kind, source_ref
                    FROM kf_entities
                    WHERE project_id=? AND entity_id IN ({ent_ph})
                    ORDER BY kind ASC, canonical_name ASC''',
                (project_val, *sorted(edge_entity_ids)),
            ).fetchall()
            for row in ent_rows:
                if row['kind'] != 'document_node':
                    entities_out.append({
                        'entity_id': row['entity_id'],
                        'kind': row['kind'],
                        'canonical_name': row['canonical_name'],
                        'normalized_name': row['normalized_name'],
                        'doc_id': row['doc_id'],
                        'scope': row['scope'],
                        'source_kind': row['source_kind'],
                        'source_ref': row['source_ref'],
                    })

        related_docs: list[dict[str, Any]] = []
        chunks_out: list[dict[str, Any]] = []
        if related_doc_ids:
            doc_ph = ','.join('?' for _ in related_doc_ids)
            doc_rows = db.execute(
                f'''SELECT doc_id, source_kind, source_ref, project_id, scope, title, doc_sha256, chunk_count
                    FROM kf_documents
                    WHERE project_id=? AND doc_id IN ({doc_ph})
                    ORDER BY source_kind ASC, doc_id ASC''',
                (project_val, *sorted(related_doc_ids)),
            ).fetchall()
            for drow in doc_rows:
                if drow['scope'] not in active_scopes:
                    continue
                related_docs.append({
                    'doc_id': drow['doc_id'],
                    'source_kind': drow['source_kind'],
                    'source_ref': drow['source_ref'],
                    'project_id': drow['project_id'],
                    'scope': drow['scope'],
                    'title': drow['title'],
                    'doc_sha256': drow['doc_sha256'],
                    'chunk_count': int(drow['chunk_count']),
                })

            chunk_rows = db.execute(
                f'''SELECT chunk_id, doc_id, chunk_index, source_kind, source_ref,
                           project_id, scope, doc_sha256, content
                    FROM kf_chunks
                    WHERE project_id=? AND doc_id IN ({doc_ph})
                    ORDER BY doc_id ASC, chunk_index ASC
                    LIMIT ?''',
                (project_val, *sorted(related_doc_ids), limit),
            ).fetchall()
            for crow in chunk_rows:
                if crow['scope'] not in active_scopes:
                    continue
                chunks_out.append({
                    'chunk_id': crow['chunk_id'],
                    'doc_id': crow['doc_id'],
                    'chunk_index': int(crow['chunk_index']),
                    'source_kind': crow['source_kind'],
                    'source_ref': crow['source_ref'],
                    'project_id': crow['project_id'],
                    'scope': crow['scope'],
                    'doc_sha256': crow['doc_sha256'],
                    'content': crow['content'],
                })

        return {
            'entities': entities_out[:limit],
            'edges': list(collected_edges.values())[:limit * 2],
            'related_documents': related_docs[:limit],
            'chunks': chunks_out[:limit],
        }

    @_locked
    def stats(self, *, project_id: str | None = None) -> dict[str, int]:
        db = self._require_db()
        if project_id is not None:
            proj = _validate_identifier(project_id, 'project_id')
            return {
                'documents': db.execute('SELECT COUNT(*) FROM kf_documents WHERE project_id=?', (proj,)).fetchone()[0],
                'chunks': db.execute('SELECT COUNT(*) FROM kf_chunks WHERE project_id=?', (proj,)).fetchone()[0],
                'vectors': db.execute('SELECT COUNT(*) FROM kf_vectors WHERE project_id=?', (proj,)).fetchone()[0],
                'entities': db.execute('SELECT COUNT(*) FROM kf_entities WHERE project_id=?', (proj,)).fetchone()[0],
                'edges': db.execute('SELECT COUNT(*) FROM kf_edges WHERE project_id=?', (proj,)).fetchone()[0],
            }
        return {
            'documents': db.execute('SELECT COUNT(*) FROM kf_documents').fetchone()[0],
            'chunks': db.execute('SELECT COUNT(*) FROM kf_chunks').fetchone()[0],
            'vectors': db.execute('SELECT COUNT(*) FROM kf_vectors').fetchone()[0],
            'entities': db.execute('SELECT COUNT(*) FROM kf_entities').fetchone()[0],
            'edges': db.execute('SELECT COUNT(*) FROM kf_edges').fetchone()[0],
            'revocations': db.execute('SELECT COUNT(*) FROM kf_revocations').fetchone()[0],
        }

    def sync_from_neural_memory(
        self,
        *,
        procedural_memory: Any = None,
        db_path: str | Path | None = None,
        project_id: str = 'default',
        scope: str = 'neural_memory',
        prune_missing: bool = True,
    ) -> dict[str, int]:
        """Synchronize verified recipes and active TaskMemory scopes directly from SQLite.

        Never requires or launches ``ai-memory.exe``.
        """
        project_val = _validate_identifier(project_id, 'project_id')
        scope_val = _validate_identifier(scope, 'scope')

        own_conn: sqlite3.Connection | None = None
        src_db: sqlite3.Connection | None = None
        try:
            if procedural_memory is not None and getattr(procedural_memory, 'db', None) is not None:
                src_db = procedural_memory.db
            elif db_path is not None:
                own_conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False, cached_statements=0)
                src_db = own_conn
            elif procedural_memory is not None and getattr(procedural_memory, 'db_path', None) is not None:
                own_conn = sqlite3.connect(str(procedural_memory.db_path), timeout=10.0, check_same_thread=False, cached_statements=0)
                src_db = own_conn
            else:
                raise ValueError('Either procedural_memory or db_path must be provided')

            lock = getattr(procedural_memory, 'lock', None)
            active_doc_ids: set[str] = set()
            synced = 0
            skipped = 0

            def _read_source_rows():
                tables = {
                    row[0] for row in src_db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                recipes_data: list[dict[str, Any]] = []
                if 'recipes' in tables:
                    rows = src_db.execute(
                        '''SELECT id, intent_key, version, status, env_fingerprint,
                                  schema_json, steps_json, preconditions_json,
                                  postconditions_json, verified_at
                           FROM recipes ORDER BY id ASC'''
                    ).fetchall()
                    for row in rows:
                        rid, ver, status = row[0], row[2], row[3]
                        if status != 'verified':
                            continue
                        scope_obj = None
                        deps_obj: list[dict[str, Any]] = []
                        requires_review = False
                        if 'recipe_memory_scopes' in tables:
                            srow = src_db.execute(
                                '''SELECT memory_scope_json, requires_review, memory_dependencies_json
                                   FROM recipe_memory_scopes WHERE recipe_id=? AND version=?''',
                                (rid, ver),
                            ).fetchone()
                            if srow:
                                requires_review = bool(srow[1])
                                scope_obj = json.loads(srow[0]) if srow[0] else None
                                deps_obj = json.loads(srow[2]) if srow[2] else []
                        if requires_review:
                            continue
                        try:
                            if 'memory_task_scopes' in tables:
                                task_memory.assert_dependencies(src_db, deps_obj)
                                if scope_obj is not None:
                                    task_memory.assert_current(src_db, scope_obj)
                        except ValueError:
                            continue
                        recipes_data.append({
                            'id': rid,
                            'intent_key': row[1],
                            'version': ver,
                            'status': status,
                            'env_fingerprint': row[4],
                            'schema': json.loads(row[5] or '{}'),
                            'steps': json.loads(row[6] or '[]'),
                            'preconditions': json.loads(row[7] or '[]'),
                            'postconditions': json.loads(row[8] or '[]'),
                            'verified_at': row[9],
                            'memory_scope': scope_obj,
                        })

                task_rows: list[dict[str, Any]] = []
                if 'memory_task_scopes' in tables:
                    for row in src_db.execute(
                        '''SELECT task_id, generation, forgetting, operation_id, result_json
                           FROM memory_task_scopes ORDER BY task_id ASC'''
                    ).fetchall():
                        if bool(row[2]):
                            continue
                        if row[4] is None:
                            continue
                        task_rows.append({
                            'task_id': row[0],
                            'generation': int(row[1]),
                            'operation_id': row[3],
                            'result': json.loads(row[4]),
                        })
                return recipes_data, task_rows

            if lock is not None:
                with lock:
                    recipes_data, task_rows = _read_source_rows()
            else:
                recipes_data, task_rows = _read_source_rows()

            for recipe in recipes_data:
                doc_id = f"neural_memory::recipe::{recipe['id']}"
                active_doc_ids.add(doc_id)
                steps_lines = [
                    f"step {i + 1}: tool={s.get('tool')} args={json.dumps(s.get('args', {}), sort_keys=True)}"
                    for i, s in enumerate(recipe['steps'])
                ]
                content = '\n'.join([
                    f"Recipe {recipe['id']} | intent_key: {recipe['intent_key']} | version: {recipe['version']}",
                    f"Status: {recipe['status']} | env: {recipe['env_fingerprint']}",
                    f"Preconditions: {'; '.join(recipe['preconditions'])}",
                    f"Postconditions: {'; '.join(recipe['postconditions'])}",
                    f"Schema keys: {', '.join(sorted(recipe['schema'].keys()))}",
                    *steps_lines,
                ])
                res = self.index_document(
                    doc_id=doc_id,
                    source_kind='neural_memory',
                    source_ref=f"recipe://{recipe['id']}@v{recipe['version']}",
                    project_id=project_val,
                    scope=scope_val,
                    title=f"Recipe: {recipe['intent_key']} ({recipe['id']})",
                    content=content,
                    metadata={
                        'memory_type': 'procedural_recipe',
                        'recipe_id': recipe['id'],
                        'intent_key': recipe['intent_key'],
                        'version': recipe['version'],
                        'entities': [recipe['id'], recipe['intent_key']],
                    },
                )
                if res['indexed']:
                    synced += 1
                else:
                    skipped += 1

            for tmem in task_rows:
                doc_id = f"neural_memory::task::{tmem['task_id']}"
                active_doc_ids.add(doc_id)
                content = (
                    f"TaskMemory {tmem['task_id']} generation={tmem['generation']} "
                    f"operation_id={tmem['operation_id']}\n"
                    f"Result: {json.dumps(tmem['result'], sort_keys=True, ensure_ascii=False)}"
                )
                res = self.index_document(
                    doc_id=doc_id,
                    source_kind='neural_memory',
                    source_ref=f"task://{tmem['task_id']}@g{tmem['generation']}",
                    project_id=project_val,
                    scope=scope_val,
                    title=f"TaskMemory: {tmem['task_id']}",
                    content=content,
                    metadata={
                        'memory_type': 'task_memory',
                        'task_id': tmem['task_id'],
                        'generation': tmem['generation'],
                        'entities': [tmem['task_id']],
                    },
                )
                if res['indexed']:
                    synced += 1
                else:
                    skipped += 1

            removed = 0
            if prune_missing:
                with self.lock:
                    db = self._require_db()
                    existing_nm = db.execute(
                        '''SELECT doc_id FROM kf_documents
                           WHERE project_id=? AND scope=? AND source_kind='neural_memory' ''',
                        (project_val, scope_val),
                    ).fetchall()
                for row in existing_nm:
                    if row['doc_id'] not in active_doc_ids:
                        del_res = self.delete_document(row['doc_id'], project_id=project_val)
                        if del_res['deleted']:
                            removed += 1

            return {
                'synced': synced,
                'skipped': skipped,
                'removed': removed,
                'total_active': len(active_doc_ids),
            }
        finally:
            if own_conn is not None:
                own_conn.close()


def sync_from_neural_memory(
    fabric: KnowledgeFabricIndex,
    *,
    procedural_memory: Any = None,
    db_path: str | Path | None = None,
    project_id: str = 'default',
    scope: str = 'neural_memory',
    prune_missing: bool = True,
) -> dict[str, int]:
    """Module-level convenience wrapper for ``KnowledgeFabricIndex.sync_from_neural_memory``."""
    return fabric.sync_from_neural_memory(
        procedural_memory=procedural_memory,
        db_path=db_path,
        project_id=project_id,
        scope=scope,
        prune_missing=prune_missing,
    )
