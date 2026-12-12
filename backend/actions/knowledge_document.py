"""Approved document indexing into the configured Knowledge Fabric store."""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing

from backend.memory.knowledge_fabric import AUTHORIZED_SOURCE_KINDS


def validate(inputs):
    allowed = {'doc_id', 'source_kind', 'source_ref', 'content', 'project_id', 'scope', 'title'}
    if not isinstance(inputs, dict) or set(inputs) - allowed:
        raise ValueError('Invalid Knowledge Fabric document inputs')
    for key, maximum in (('doc_id', 200), ('source_ref', 1024), ('project_id', 160), ('scope', 160)):
        value = inputs.get(key, 'default' if key in ('project_id', 'scope') else None)
        if not isinstance(value, str) or not value.strip() or len(value) > maximum or '\x00' in value:
            raise ValueError(f'Invalid {key}')
    if inputs.get('source_kind') not in AUTHORIZED_SOURCE_KINDS:
        raise ValueError('Unsupported Knowledge Fabric source kind')
    content = inputs.get('content')
    if not isinstance(content, str) or len(content.encode('utf-8')) > 1024 * 1024:
        raise ValueError('Knowledge Fabric content must be UTF-8 text up to 1 MiB')
    title = inputs.get('title', '')
    if not isinstance(title, str) or len(title) > 512 or '\x00' in title:
        raise ValueError('Invalid title')


def _read_independent(store, doc_id):
    if getattr(store, '_is_memory', False):
        raise RuntimeError('Independent Knowledge Fabric readback requires a persistent configured store')
    with closing(sqlite3.connect(str(store.db_path), timeout=10.0)) as db:
        return db.execute('''SELECT project_id,scope,source_kind,source_ref,title,doc_sha256,chunk_count
            FROM kf_documents WHERE doc_id=?''', (doc_id,)).fetchone()


class KnowledgeDocumentTool:
    name = 'knowledge_document_index'
    version = '1.0.0'
    description = 'Index one approved, bounded document into the configured Knowledge Fabric store with independent row readback.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded attributed Knowledge Fabric document'
        except (ValueError, TypeError, UnicodeError):
            return False, 'Invalid Knowledge Fabric document'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Knowledge indexing requires the shared ActionExecutor journal')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        return self.execute(inputs)

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        try:
            validate(inputs)
            if cancelled.is_set():
                raise ValueError('Knowledge indexing cancelled before admission')
            store = getattr(executor, 'knowledge_fabric', None)
            if store is None:
                raise RuntimeError('Configured Knowledge Fabric store unavailable')
            digest = hashlib.sha256(inputs['content'].encode('utf-8')).hexdigest()
            result = store.index_document(
                doc_id=inputs['doc_id'], source_kind=inputs['source_kind'], source_ref=inputs['source_ref'],
                content=inputs['content'], project_id=inputs.get('project_id', 'default'),
                scope=inputs.get('scope', 'default'), title=inputs.get('title', ''), doc_sha256=digest)
            if cancelled.is_set():
                return ToolResult(False, error='Knowledge indexing interrupted after persistence',
                    evidence={'effect_uncertain': True, 'operation_id': operation_id, 'doc_id': inputs['doc_id']})
            row = _read_independent(store, inputs['doc_id'])
            expected = (inputs.get('project_id', 'default'), inputs.get('scope', 'default'),
                inputs['source_kind'], inputs['source_ref'], inputs.get('title', ''), digest, int(result['chunk_count']))
            if not row or tuple(row) != expected:
                return ToolResult(False, error='Knowledge index row readback mismatch',
                    evidence={'effect_uncertain': True, 'operation_id': operation_id, 'doc_id': inputs['doc_id']})
            return ToolResult(True, output={'doc_id': inputs['doc_id'], 'doc_sha256': digest,
                'chunk_count': int(result['chunk_count']), 'status': result['status']}, evidence={
                'operation_id': operation_id, 'verification': 'independent_knowledge_fabric_sqlite_readback'})
        except (ValueError, TypeError, UnicodeError, OSError, RuntimeError, sqlite3.Error, PermissionError) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': approved Knowledge Fabric indexing unavailable')

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Knowledge index operation did not complete'
        try:
            validate(inputs)
            store = getattr(executor, 'knowledge_fabric', None)
            if store is None:
                return False, 'Configured Knowledge Fabric store unavailable'
            digest = hashlib.sha256(inputs['content'].encode('utf-8')).hexdigest()
            row = _read_independent(store, inputs['doc_id'])
            if not row:
                return False, 'Knowledge index row is missing'
            matches = (row[0] == inputs.get('project_id', 'default') and row[1] == inputs.get('scope', 'default')
                and row[2] == inputs['source_kind'] and row[3] == inputs['source_ref']
                and row[4] == inputs.get('title', '') and row[5] == digest
                and row[6] == result.output.get('chunk_count'))
            return matches, 'Independent Knowledge Fabric document hash and metadata readback'
        except (ValueError, TypeError, KeyError, UnicodeError, OSError, RuntimeError, sqlite3.Error):
            return False, 'Independent Knowledge Fabric readback unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Knowledge indexing must be verified against the configured independent store'
