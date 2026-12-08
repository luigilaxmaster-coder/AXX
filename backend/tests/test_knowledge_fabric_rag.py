"""Tests for Section 6: Knowledge Fabric & Hybrid RAG Index."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np

from backend.memory import task_memory
from backend.memory.knowledge_fabric import (
    AUTHORIZED_SOURCE_KINDS,
    KnowledgeFabricIndex,
    compute_semantic_embedding,
    sync_from_neural_memory,
)
from backend.memory.procedural_memory import ProceduralMemory


class KnowledgeFabricRagTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / 'knowledge_fabric.db'
        self.fabric = KnowledgeFabricIndex(self.db_path, chunk_size=260, chunk_overlap=40)

    def tearDown(self) -> None:
        self.fabric.close()
        self.tmp.cleanup()

    def test_deterministic_embeddings_and_wal_mode(self) -> None:
        v1 = compute_semantic_embedding('Authentication token verification service')
        v2 = compute_semantic_embedding('Authentication token verification service')
        v_near = compute_semantic_embedding('Authenticate user tokens and verify JWT')
        v_far = compute_semantic_embedding('Blender 3D mesh topology subdivision modifier')

        self.assertEqual(v1.dtype, np.float32)
        self.assertTrue(np.allclose(v1, v2))
        self.assertAlmostEqual(float(np.linalg.norm(v1)), 1.0, places=5)
        self.assertGreater(float(v1 @ v_near), float(v1 @ v_far))

        mode_row = self.fabric.db.execute('PRAGMA journal_mode').fetchone()
        self.assertEqual(mode_row[0].lower(), 'wal')

    def test_hybrid_vector_and_lexical_precision_across_all_sources(self) -> None:
        self.assertEqual(
            AUTHORIZED_SOURCE_KINDS,
            frozenset({
                'neural_memory',
                'code_studio',
                'document',
                'obsidian_note',
                'conversation',
                'connector_item',
            }),
        )

        # Index across all 6 authorized source kinds
        self.fabric.index_document(
            doc_id='obs-auth-note',
            source_kind='obsidian_note',
            source_ref='vault/Architecture/AuthNote.md',
            project_id='proj-core',
            scope='workspace',
            title='Authentication Architecture Note',
            content='Use [[AuthService]] and backend/auth/token_guard.py for JWT rotation under ADR-42.',
        )
        self.fabric.index_document(
            doc_id='code-token-guard',
            source_kind='code_studio',
            source_ref='backend/auth/token_guard.py',
            project_id='proj-core',
            scope='workspace',
            title='token_guard.py',
            content=(
                'class AuthService:\n'
                '    def verify_jwt_token(self, token: str) -> bool:\n'
                '        """Authenticate user tokens with strict signature verification."""\n'
                '        return bool(token)\n'
            ),
        )
        self.fabric.index_document(
            doc_id='doc-security-spec',
            source_kind='document',
            source_ref='docs/security-spec.pdf',
            project_id='proj-core',
            scope='workspace',
            title='Security Specification ADR-42',
            content='All session credentials expire within 15 minutes unless refreshed via AuthService.',
        )
        self.fabric.index_document(
            doc_id='conv-triage-7',
            source_kind='conversation',
            source_ref='chat://conv-triage-7',
            project_id='proj-core',
            scope='workspace',
            title='Security Triage Thread',
            content='Ana confirmed verify_jwt_token fixed the token replay edge case in ADR-42.',
        )
        self.fabric.index_document(
            doc_id='nm-recipe-audit',
            source_kind='neural_memory',
            source_ref='recipe://audit-auth@v1',
            project_id='proj-core',
            scope='workspace',
            title='Recipe: audit_auth_tokens',
            content='Procedural check verifying AuthService and verify_jwt_token postconditions.',
        )
        self.fabric.index_document(
            doc_id='conn-jira-42',
            source_kind='connector_item',
            source_ref='jira://ENG-42',
            project_id='proj-core',
            scope='workspace',
            title='ENG-42 Token Hardening',
            content='Connector payload for ADR-42: roll out JWT key rotation to AuthService.',
        )
        # Unrelated distractor
        self.fabric.index_document(
            doc_id='doc-blender-render',
            source_kind='document',
            source_ref='docs/rendering.md',
            project_id='proj-core',
            scope='workspace',
            title='Blender Cycles Rendering Guide',
            content='Configure raytracing bounces, denoising, and GPU tile sizes for 3D scenes.',
        )

        # Hybrid search checks exact provenance fields and ranks auth docs above unrelated rendering doc
        hybrid_hits = self.fabric.search(
            'authenticate user tokens verify_jwt_token',
            project_id='proj-core',
            allowed_scopes=['workspace'],
            mode='hybrid',
            limit=6,
        )
        self.assertGreaterEqual(len(hybrid_hits), 3)
        required_keys = {
            'source_kind',
            'source_ref',
            'chunk_id',
            'doc_sha256',
            'project_id',
            'scope',
            'vector_score',
            'lexical_score',
            'hybrid_score',
        }
        for hit in hybrid_hits:
            self.assertTrue(required_keys.issubset(hit.keys()))
            self.assertEqual(hit['project_id'], 'proj-core')
            self.assertEqual(hit['scope'], 'workspace')
        self.assertEqual(hybrid_hits[0]['doc_id'], 'code-token-guard')
        self.assertNotIn('doc-blender-render', [h['doc_id'] for h in hybrid_hits[:3]])

        # Vector-only mode captures morphological/semantic match without exact keyword
        vec_hits = self.fabric.search(
            'authentication credential verifying',
            project_id='proj-core',
            allowed_scopes=['workspace'],
            mode='vector',
            limit=5,
        )
        self.assertGreaterEqual(len(vec_hits), 1)
        self.assertTrue(all(h['vector_score'] > 0.0 for h in vec_hits))
        self.assertIn('code-token-guard', [h['doc_id'] for h in vec_hits[:3]])

        # Lexical-only mode captures exact BM25/FTS5 matches across sources
        lex_hits = self.fabric.search(
            'ADR-42',
            project_id='proj-core',
            allowed_scopes=['workspace'],
            mode='lexical',
            limit=10,
        )
        lex_kinds = {h['source_kind'] for h in lex_hits}
        self.assertEqual(
            lex_kinds,
            {'obsidian_note', 'document', 'conversation', 'connector_item'},
        )
        self.assertTrue(all(h['lexical_score'] > 0.0 for h in lex_hits))

    def test_cross_source_entity_graph_linking(self) -> None:
        self.fabric.index_document(
            doc_id='note-1',
            source_kind='obsidian_note',
            source_ref='vault/OrderPipeline.md',
            project_id='proj-graph',
            scope='team',
            title='OrderPipeline Note',
            content='Links [[OrderProcessor]] to backend/orders/processor.py for JIRA-901.',
        )
        self.fabric.index_document(
            doc_id='code-1',
            source_kind='code_studio',
            source_ref='backend/orders/processor.py',
            project_id='proj-graph',
            scope='team',
            title='processor.py',
            content='class OrderProcessor:\n    def settle_invoice(self):\n        return True\n',
        )
        self.fabric.index_document(
            doc_id='conv-1',
            source_kind='conversation',
            source_ref='chat://conv-orders',
            project_id='proj-graph',
            scope='team',
            title='Orders Standup',
            content='Need settle_invoice telemetry tracked on JIRA-901 before release.',
        )
        self.fabric.index_document(
            doc_id='conn-1',
            source_kind='connector_item',
            source_ref='jira://JIRA-901',
            project_id='proj-graph',
            scope='team',
            title='JIRA-901 Invoice Settlement',
            content='Track OrderProcessor rollout in backend/orders/processor.py.',
        )

        ctx = self.fabric.get_related_context(
            query='OrderProcessor',
            project_id='proj-graph',
            allowed_scopes=['team'],
            depth=2,
        )
        related_doc_ids = {d['doc_id'] for d in ctx['related_documents']}
        related_kinds = {d['source_kind'] for d in ctx['related_documents']}
        entity_names = {e['canonical_name'] for e in ctx['entities']}

        self.assertIn('note-1', related_doc_ids)
        self.assertIn('code-1', related_doc_ids)
        self.assertIn('conn-1', related_doc_ids)
        self.assertTrue({'obsidian_note', 'code_studio', 'connector_item'}.issubset(related_kinds))
        self.assertIn('OrderProcessor', entity_names)
        self.assertGreaterEqual(len(ctx['edges']), 3)

        # Traversing from note-1 doc_id reaches code-1 and conv-1 via shared entities (depth=3)
        ctx_from_doc = self.fabric.get_related_context(
            doc_id='note-1',
            project_id='proj-graph',
            allowed_scopes=['team'],
            depth=3,
        )
        self.assertIn('conv-1', {d['doc_id'] for d in ctx_from_doc['related_documents']})

    def test_incremental_update_skips_unchanged_and_replaces_changed_atomically(self) -> None:
        v1_content = (
            'LegacyTokenValidator handles deprecated HMAC-SHA1 signatures.\n'
            + ('padding line for multi chunk verification.\n' * 12)
        )
        v1_sha = hashlib.sha256(v1_content.encode('utf-8')).hexdigest()

        r1 = self.fabric.index_document(
            doc_id='doc-inc',
            source_kind='code_studio',
            source_ref='backend/security/validator.py',
            project_id='proj-inc',
            scope='default',
            title='validator.py',
            content=v1_content,
        )
        self.assertEqual(r1['status'], 'indexed')
        self.assertTrue(r1['indexed'])
        self.assertEqual(r1['doc_sha256'], v1_sha)
        self.assertGreaterEqual(r1['chunk_count'], 2)

        # Same SHA-256 -> skipped
        r2 = self.fabric.index_document(
            doc_id='doc-inc',
            source_kind='code_studio',
            source_ref='backend/security/validator.py',
            project_id='proj-inc',
            scope='default',
            title='validator.py',
            content=v1_content,
        )
        self.assertEqual(r2['status'], 'skipped')
        self.assertFalse(r2['indexed'])

        # Changed SHA-256 -> atomic update & obsolete chunk/entity pruning
        v2_content = 'ModernEd25519Verifier handles deterministic EdDSA signatures.'
        v2_sha = hashlib.sha256(v2_content.encode('utf-8')).hexdigest()
        r3 = self.fabric.index_document(
            doc_id='doc-inc',
            source_kind='code_studio',
            source_ref='backend/security/validator.py',
            project_id='proj-inc',
            scope='default',
            title='validator.py',
            content=v2_content,
        )
        self.assertEqual(r3['status'], 'updated')
        self.assertTrue(r3['indexed'])
        self.assertEqual(r3['doc_sha256'], v2_sha)
        self.assertEqual(r3['chunk_count'], 1)
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_chunks WHERE doc_id='doc-inc'").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_vectors WHERE doc_id='doc-inc'").fetchone()[0],
            1,
        )

        # Obsolete v1 terms/chunks/entities must leave zero ghost hits
        ghost_hits = self.fabric.search(
            'LegacyTokenValidator',
            project_id='proj-inc',
            allowed_scopes=['default'],
            mode='lexical',
        )
        self.assertEqual(ghost_hits, [])
        ghost_ctx = self.fabric.get_related_context(
            query='LegacyTokenValidator',
            project_id='proj-inc',
            allowed_scopes=['default'],
        )
        self.assertEqual(ghost_ctx['entities'], [])

        # New v2 content is searchable with updated SHA
        new_hits = self.fabric.search(
            'ModernEd25519Verifier',
            project_id='proj-inc',
            allowed_scopes=['default'],
            mode='hybrid',
        )
        self.assertEqual(len(new_hits), 1)
        self.assertEqual(new_hits[0]['doc_sha256'], v2_sha)

    def test_tenant_isolation_revoke_scope_and_delete_document_purge(self) -> None:
        self.fabric.index_document(
            doc_id='alpha-secret',
            source_kind='document',
            source_ref='docs/secret.md',
            project_id='tenant-alpha',
            scope='confidential',
            title='Alpha Secret Plan',
            content='ProjectZephyr launch codes and SecretOnlySymbol in backend/zephyr.py.',
        )
        self.fabric.index_document(
            doc_id='alpha-public',
            source_kind='obsidian_note',
            source_ref='vault/Public.md',
            project_id='tenant-alpha',
            scope='public',
            title='Alpha Public Note',
            content='SharedConceptNote links public documentation.',
        )
        self.fabric.index_document(
            doc_id='alpha-shared-2',
            source_kind='document',
            source_ref='docs/shared2.md',
            project_id='tenant-alpha',
            scope='public',
            title='Alpha Second Note',
            content='SharedConceptNote also connects to this second document.',
        )
        self.fabric.index_document(
            doc_id='beta-doc',
            source_kind='document',
            source_ref='docs/beta.md',
            project_id='tenant-beta',
            scope='public',
            title='Beta Plan',
            content='ProjectZephyr beta confidential blueprint.',
        )

        # Tenant isolation: tenant-beta must never appear in tenant-alpha searches
        alpha_hits = self.fabric.search(
            'ProjectZephyr',
            project_id='tenant-alpha',
            allowed_scopes=['public'],
        )
        self.assertEqual(alpha_hits, [])

        beta_hits = self.fabric.search(
            'ProjectZephyr',
            project_id='tenant-beta',
            allowed_scopes=['public'],
        )
        self.assertEqual([h['doc_id'] for h in beta_hits], ['beta-doc'])

        # Cross-tenant overwrite / delete denied
        with self.assertRaises(PermissionError):
            self.fabric.delete_document('beta-doc', project_id='tenant-alpha')

        # Scope isolation on graph before revocation
        ctx_public = self.fabric.get_related_context(
            query='SecretOnlySymbol',
            project_id='tenant-alpha',
            allowed_scopes=['public'],
        )
        self.assertEqual(ctx_public['entities'], [])
        self.assertEqual(ctx_public['related_documents'], [])

        # Revoke 'confidential' on tenant-alpha -> blocks access + physically purges rows
        rev = self.fabric.revoke_scope('confidential', project_id='tenant-alpha', reason='policy_revoked')
        self.assertTrue(rev['revoked'])
        self.assertEqual(rev['documents_purged'], 1)
        self.assertGreaterEqual(rev['chunks_purged'], 1)
        self.assertGreaterEqual(rev['vectors_purged'], 1)

        self.assertEqual(
            self.fabric.search('ProjectZephyr', project_id='tenant-alpha', allowed_scopes=['confidential']),
            [],
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_chunks WHERE doc_id='alpha-secret'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_vectors WHERE doc_id='alpha-secret'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_chunks_fts WHERE doc_id='alpha-secret'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute(
                "SELECT COUNT(*) FROM kf_entities WHERE project_id='tenant-alpha' AND canonical_name='SecretOnlySymbol'"
            ).fetchone()[0],
            0,
        )

        # Re-indexing into a revoked scope is blocked
        with self.assertRaises(PermissionError):
            self.fabric.index_document(
                doc_id='alpha-secret-new',
                source_kind='document',
                source_ref='docs/secret2.md',
                project_id='tenant-alpha',
                scope='confidential',
                content='Should be blocked',
            )

        # Delete one document sharing SharedConceptNote -> entity survives on alpha-shared-2
        d1 = self.fabric.delete_document('alpha-public', project_id='tenant-alpha')
        self.assertTrue(d1['deleted'])
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_chunks WHERE doc_id='alpha-public'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute(
                "SELECT COUNT(*) FROM kf_entities WHERE project_id='tenant-alpha' AND canonical_name='SharedConceptNote'"
            ).fetchone()[0],
            1,
        )

        # Delete second document -> SharedConceptNote becomes orphan and is physically purged
        d2 = self.fabric.delete_document('alpha-shared-2', project_id='tenant-alpha')
        self.assertTrue(d2['deleted'])
        self.assertEqual(
            self.fabric.search('SharedConceptNote', project_id='tenant-alpha', allowed_scopes=['public']),
            [],
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_chunks WHERE project_id='tenant-alpha'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_vectors WHERE project_id='tenant-alpha'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_edges WHERE project_id='tenant-alpha'").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.fabric.db.execute("SELECT COUNT(*) FROM kf_entities WHERE project_id='tenant-alpha'").fetchone()[0],
            0,
        )

    def test_sync_from_neural_memory_without_ai_memory_exe(self) -> None:
        mem_db = Path(self.tmp.name) / 'procedural.db'
        proc = ProceduralMemory(mem_db, ai_memory=None)
        try:
            with proc._write():
                task_memory.ensure(proc.db)
                proc.db.execute(
                    '''INSERT INTO memory_task_scopes(task_id, generation, forgetting, operation_id, result_json)
                       VALUES(?,?,?,?,?)''',
                    ('task-active-1', 0, 0, 'op-1', json.dumps({'summary': 'Rotated API certificates'})),
                )
            proc.register_recipe(
                id='recipe-cert-rotate',
                intent_key='rotate_tls_certificates',
                steps=[{
                    'tool': 'file_artifact_writer',
                    'args': {'path': '$inputs.out', 'content': '$inputs.pem'},
                }],
                schema={
                    'out': {'type': 'string', 'required': True},
                    'pem': {'type': 'string', 'required': True},
                },
                preconditions=['tls store unlocked'],
                postconditions=['certificate sha256 verified'],
                status='verified',
                memory_scope={'task_id': 'task-active-1', 'generation': 0},
            )

            sync_res = sync_from_neural_memory(
                self.fabric,
                procedural_memory=proc,
                project_id='proj-nm',
                scope='neural_memory',
            )
            self.assertEqual(sync_res['synced'], 2)
            self.assertEqual(sync_res['removed'], 0)

            hits = self.fabric.search(
                'rotate_tls_certificates certificate sha256',
                project_id='proj-nm',
                allowed_scopes=['neural_memory'],
                source_kinds=['neural_memory'],
            )
            self.assertGreaterEqual(len(hits), 1)
            self.assertEqual(hits[0]['source_kind'], 'neural_memory')
            self.assertIn('recipe://recipe-cert-rotate', hits[0]['source_ref'])

            # Second sync with no changes skips re-indexing
            sync_again = self.fabric.sync_from_neural_memory(
                procedural_memory=proc,
                project_id='proj-nm',
                scope='neural_memory',
            )
            self.assertEqual(sync_again['synced'], 0)
            self.assertEqual(sync_again['skipped'], 2)

            # Forget task in ProceduralMemory and re-sync -> forgotten recipe/task pruned
            with proc._write():
                proc.db.execute(
                    'UPDATE memory_task_scopes SET forgetting=1 WHERE task_id=?',
                    ('task-active-1',),
                )
            proc.forget_task('task-active-1')

            sync_after_forget = self.fabric.sync_from_neural_memory(
                procedural_memory=proc,
                project_id='proj-nm',
                scope='neural_memory',
            )
            self.assertEqual(sync_after_forget['removed'], 2)
            self.assertEqual(
                self.fabric.search('rotate_tls_certificates', project_id='proj-nm', allowed_scopes=['neural_memory']),
                [],
            )
        finally:
            proc.close()

    def test_clean_close_releases_sqlite_handles(self) -> None:
        extra_tmp = tempfile.TemporaryDirectory()
        extra_db = Path(extra_tmp.name) / 'close_check.db'
        idx = KnowledgeFabricIndex(extra_db)
        idx.index_document(
            doc_id='close-doc',
            source_kind='document',
            source_ref='docs/close.md',
            content='Handle lifecycle verification.',
        )
        idx.close()
        # Idempotent second close and blocked operations after close
        idx.close()
        self.assertIsNone(idx.db)
        with self.assertRaises(RuntimeError):
            idx.search('Handle')
        # On Windows, an unclosed SQLite WAL handle prevents deleting the directory
        extra_tmp.cleanup()
        self.assertFalse(extra_db.exists())


if __name__ == '__main__':
    unittest.main()
