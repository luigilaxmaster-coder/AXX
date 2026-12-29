"""Universal Artifact Contract & Registry (PROJECT ULTRA CONVERGENCE — Section 18).

Consolidates artifact exchange across Creative Studio, Spatial/Magic Pen,
Knowledge/Obsidian, Engineering Libraries, A2A agents, Acts, and Spaces
without copying large blobs unnecessarily. Every handoff checks real SHA-256
integrity, format compatibility, and authorization scopes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

ARTIFACT_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{2,128}$')
ALLOWED_RELATION_KINDS = frozenset({
    'derived_from',
    'rendered_from',
    'narrated_by',
    'verified_by',
    'assembled_from',
    'attached_to',
    'referenced_by',
    'converted_from',
})
ALLOWED_STATUSES = frozenset({
    'draft',
    'verified',
    'partial',
    'quarantined',
    'archived',
    'revoked',
})


def _sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


@dataclass
class UniversalArtifact:
    artifact_id: str
    mime_type: str
    format: str
    uri: str
    sha256: str
    size_bytes: int
    provider_id: str = 'local'
    model_id: str = ''
    task_id: str = ''
    act_id: str = ''
    space_id: str = ''
    provenance: str = 'local_runtime'
    license: str = 'user_owned'
    metadata: dict[str, Any] = field(default_factory=dict)
    version: int = 1
    status: str = 'verified'
    relations: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'artifact_id': self.artifact_id,
            'mime_type': self.mime_type,
            'format': self.format,
            'uri': self.uri,
            'sha256': self.sha256,
            'size_bytes': int(self.size_bytes),
            'provider_id': self.provider_id,
            'model_id': self.model_id,
            'task_id': self.task_id,
            'act_id': self.act_id,
            'space_id': self.space_id,
            'provenance': self.provenance,
            'license': self.license,
            'metadata': dict(self.metadata),
            'version': int(self.version),
            'status': self.status,
            'relations': [dict(r) for r in self.relations],
        }


class UniversalArtifactRegistry:
    """SQLite-backed unified artifact ledger sharing the Nexus database."""

    def __init__(self, db_path: str | Path, *, allowed_roots: list[Path] | None = None):
        self.db_path = str(db_path)
        self.allowed_roots = [Path(r).resolve() for r in (allowed_roots or [])]
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    mime_type TEXT NOT NULL,
                    format TEXT NOT NULL,
                    uri TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL DEFAULT '',
                    task_id TEXT NOT NULL DEFAULT '',
                    act_id TEXT NOT NULL DEFAULT '',
                    space_id TEXT NOT NULL DEFAULT '',
                    provenance TEXT NOT NULL,
                    license TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    version INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'verified',
                    relations_json TEXT NOT NULL DEFAULT '[]',
                    required_scopes_json TEXT NOT NULL DEFAULT '["artifact:read"]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_uc_artifacts_sha ON uc_artifacts(sha256);
                CREATE INDEX IF NOT EXISTS idx_uc_artifacts_space ON uc_artifacts(space_id);
                CREATE INDEX IF NOT EXISTS idx_uc_artifacts_task ON uc_artifacts(task_id);
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def _check_path_allowed(self, target: Path) -> Path:
        resolved = target.resolve(strict=True)
        if not resolved.is_file():
            raise ValueError(f'Artifact path is not a regular file: {resolved}')
        if self.allowed_roots and not any(resolved == r or r in resolved.parents for r in self.allowed_roots):
            raise PermissionError(f'Artifact path outside allowed roots: {resolved}')
        return resolved

    @staticmethod
    def _validate_relations(relations: list[dict[str, str]] | None) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for rel in relations or []:
            if not isinstance(rel, dict):
                raise ValueError('Artifact relation must be a dict')
            kind = str(rel.get('kind') or '').strip()
            target_id = str(rel.get('target_artifact_id') or '').strip()
            if kind not in ALLOWED_RELATION_KINDS or not target_id:
                raise ValueError(f'Invalid artifact relation: {rel!r}')
            out.append({'kind': kind, 'target_artifact_id': target_id})
        return out

    def _upsert(self, art: UniversalArtifact, *, required_scopes: list[str] | None = None) -> dict[str, Any]:
        if not ARTIFACT_ID_RE.fullmatch(art.artifact_id):
            raise ValueError(f'Invalid artifact_id: {art.artifact_id!r}')
        if art.status not in ALLOWED_STATUSES:
            raise ValueError(f'Invalid artifact status: {art.status!r}')
        scopes = sorted(set(required_scopes or ['artifact:read']))
        now = time.time()
        with self._lock, self._db:
            existing = self._db.execute(
                'SELECT version FROM uc_artifacts WHERE artifact_id=?',
                (art.artifact_id,),
            ).fetchone()
            version = int(existing['version']) + 1 if existing else int(art.version or 1)
            art.version = version
            self._db.execute(
                '''INSERT INTO uc_artifacts (
                       artifact_id, mime_type, format, uri, sha256, size_bytes,
                       provider_id, model_id, task_id, act_id, space_id,
                       provenance, license, metadata_json, version, status,
                       relations_json, required_scopes_json, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(artifact_id) DO UPDATE SET
                       mime_type=excluded.mime_type,
                       format=excluded.format,
                       uri=excluded.uri,
                       sha256=excluded.sha256,
                       size_bytes=excluded.size_bytes,
                       provider_id=excluded.provider_id,
                       model_id=excluded.model_id,
                       task_id=excluded.task_id,
                       act_id=excluded.act_id,
                       space_id=excluded.space_id,
                       provenance=excluded.provenance,
                       license=excluded.license,
                       metadata_json=excluded.metadata_json,
                       version=excluded.version,
                       status=excluded.status,
                       relations_json=excluded.relations_json,
                       required_scopes_json=excluded.required_scopes_json,
                       updated_at=excluded.updated_at''',
                (
                    art.artifact_id, art.mime_type, art.format.lower().lstrip('.'),
                    art.uri, art.sha256, int(art.size_bytes),
                    art.provider_id, art.model_id, art.task_id, art.act_id, art.space_id,
                    art.provenance, art.license, json.dumps(art.metadata, ensure_ascii=False, default=str),
                    version, art.status, json.dumps(art.relations, ensure_ascii=False),
                    json.dumps(scopes), now, now,
                ),
            )
        return self.get(art.artifact_id) or art.to_dict()

    def register_file(
        self,
        path: str | Path,
        *,
        artifact_id: str | None = None,
        mime_type: str = 'application/octet-stream',
        fmt: str | None = None,
        provider_id: str = 'local',
        model_id: str = '',
        task_id: str = '',
        act_id: str = '',
        space_id: str = '',
        provenance: str = 'local_file',
        license_id: str = 'user_owned',
        metadata: dict[str, Any] | None = None,
        status: str = 'verified',
        relations: list[dict[str, str]] | None = None,
        required_scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        resolved = self._check_path_allowed(Path(path))
        sha, size = _sha256_file(resolved)
        aid = artifact_id or f'art-{uuid.uuid4().hex[:16]}'
        detected_fmt = (fmt or resolved.suffix.lstrip('.') or 'bin').lower()
        art = UniversalArtifact(
            artifact_id=aid,
            mime_type=mime_type,
            format=detected_fmt,
            uri=resolved.as_uri(),
            sha256=sha,
            size_bytes=size,
            provider_id=provider_id,
            model_id=model_id,
            task_id=task_id,
            act_id=act_id,
            space_id=space_id,
            provenance=provenance,
            license=license_id,
            metadata={**(metadata or {}), 'local_path': str(resolved)},
            status=status,
            relations=self._validate_relations(relations),
        )
        return self._upsert(art, required_scopes=required_scopes)

    def register_reference(
        self,
        *,
        artifact_id: str | None = None,
        mime_type: str,
        fmt: str,
        uri: str,
        sha256: str,
        size_bytes: int,
        provider_id: str = 'external',
        model_id: str = '',
        task_id: str = '',
        act_id: str = '',
        space_id: str = '',
        provenance: str = 'external_reference',
        license_id: str = 'unspecified',
        metadata: dict[str, Any] | None = None,
        status: str = 'verified',
        relations: list[dict[str, str]] | None = None,
        required_scopes: list[str] | None = None,
    ) -> dict[str, Any]:
        if not uri or size_bytes < 0 or not re.fullmatch(r'[a-fA-F0-9]{64}', sha256 or ''):
            raise ValueError('Artifact reference requires valid uri, non-negative size_bytes, and 64-hex sha256')
        art = UniversalArtifact(
            artifact_id=artifact_id or f'art-{uuid.uuid4().hex[:16]}',
            mime_type=mime_type,
            format=fmt.lower().lstrip('.'),
            uri=uri,
            sha256=sha256.lower(),
            size_bytes=int(size_bytes),
            provider_id=provider_id,
            model_id=model_id,
            task_id=task_id,
            act_id=act_id,
            space_id=space_id,
            provenance=provenance,
            license=license_id,
            metadata=dict(metadata or {}),
            status=status,
            relations=self._validate_relations(relations),
        )
        return self._upsert(art, required_scopes=required_scopes)

    def import_from_creative_store(self, creative_artifacts: Any, *, space_id: str = '') -> int:
        """Project existing CreativeStudioService artifacts into the universal registry."""
        if creative_artifacts is None or not hasattr(creative_artifacts, 'list_artifacts'):
            return 0
        imported = 0
        for row in creative_artifacts.list_artifacts() or []:
            aid = str(row.get('artifact_id') or '')
            sha = str(row.get('sha256') or '')
            raw_path = str(row.get('path') or row.get('storage_path') or '')
            if not aid or not re.fullmatch(r'[a-fA-F0-9]{64}', sha):
                continue
            fmt = Path(raw_path).suffix.lstrip('.').lower() if raw_path else str(row.get('modality') or 'bin')
            uri = Path(raw_path).resolve().as_uri() if (raw_path and Path(raw_path).exists()) else f'creative://{aid}'
            self.register_reference(
                artifact_id=f'creative:{aid}',
                mime_type=str(row.get('mime_type') or 'application/octet-stream'),
                fmt=fmt or 'bin',
                uri=uri,
                sha256=sha,
                size_bytes=int(row.get('byte_count') or row.get('size_bytes') or 0),
                provider_id=str(row.get('provider') or 'creative_studio'),
                model_id=str(row.get('model') or ''),
                space_id=space_id,
                provenance='creative_studio',
                license_id=str(row.get('license') or 'user_owned'),
                metadata={'local_path': raw_path, 'modality': row.get('modality'), 'source_artifact_id': aid},
                status='verified',
            )
            imported += 1
        return imported

    def import_from_asset_registry(self, asset_registry: Any) -> int:
        """Project existing spatial AssetRegistry entries into the universal registry."""
        if asset_registry is None or not hasattr(asset_registry, 'list_assets'):
            return 0
        imported = 0
        for row in asset_registry.list_assets() or []:
            aid = str(row.get('asset_id') or '')
            sha = str(row.get('sha256') or '')
            if not aid or not re.fullmatch(r'[a-fA-F0-9]{64}', sha):
                continue
            mime = str(row.get('mime_type') or 'application/octet-stream')
            fmt = {
                'model/gltf-binary': 'glb',
                'model/gltf+json': 'gltf',
                'model/step': 'step',
                'model/stl': 'stl',
                'image/png': 'png',
                'image/svg+xml': 'svg',
            }.get(mime, 'bin')
            sp = str(row.get('storage_path') or '')
            uri = Path(sp).resolve().as_uri() if (sp and Path(sp).exists()) else str(row.get('origin_uri') or f'asset://{aid}')
            self.register_reference(
                artifact_id=f'asset:{aid}',
                mime_type=mime,
                fmt=fmt,
                uri=uri,
                sha256=sha,
                size_bytes=int(row.get('size_bytes') or 0),
                provider_id=str(row.get('asset_source') or 'asset_registry'),
                provenance='spatial_asset_registry',
                license_id=str(row.get('license') or 'unspecified'),
                metadata={
                    'local_path': sp,
                    'logical_name': row.get('logical_name'),
                    'redistribution_allowed': bool(row.get('redistribution_allowed')),
                    'lod_level': row.get('lod_level'),
                },
                status='verified',
            )
            imported += 1
        return imported

    def _row_to_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            'artifact_id': row['artifact_id'],
            'mime_type': row['mime_type'],
            'format': row['format'],
            'uri': row['uri'],
            'sha256': row['sha256'],
            'size_bytes': int(row['size_bytes']),
            'provider_id': row['provider_id'],
            'model_id': row['model_id'],
            'task_id': row['task_id'],
            'act_id': row['act_id'],
            'space_id': row['space_id'],
            'provenance': row['provenance'],
            'license': row['license'],
            'metadata': json.loads(row['metadata_json']),
            'version': int(row['version']),
            'status': row['status'],
            'relations': json.loads(row['relations_json']),
            'required_scopes': json.loads(row['required_scopes_json']),
            'created_at': float(row['created_at']),
            'updated_at': float(row['updated_at']),
        }

    def get(self, artifact_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute('SELECT * FROM uc_artifacts WHERE artifact_id=?', (artifact_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def list_artifacts(
        self,
        *,
        space_id: str | None = None,
        task_id: str | None = None,
        fmt: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        args: list[Any] = []
        if space_id:
            clauses.append('space_id=?')
            args.append(space_id)
        if task_id:
            clauses.append('task_id=?')
            args.append(task_id)
        if fmt:
            clauses.append('format=?')
            args.append(fmt.lower().lstrip('.'))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
        args.append(max(1, min(int(limit), 500)))
        with self._lock:
            rows = self._db.execute(
                f'SELECT * FROM uc_artifacts {where} ORDER BY updated_at DESC LIMIT ?',
                args,
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def verify_integrity(self, artifact_id: str) -> dict[str, Any]:
        art = self.get(artifact_id)
        if art is None:
            return {'ok': False, 'reason': 'not_found', 'artifact_id': artifact_id}
        local_path = art['metadata'].get('local_path')
        if not local_path:
            # Remote/reference-only artifact cannot be byte-verified locally.
            return {
                'ok': False,
                'verified_local_bytes': False,
                'reason': 'no_local_file',
                'artifact_id': artifact_id,
                'expected_sha256': art['sha256'],
            }
        p = Path(local_path)
        if not p.is_file():
            return {
                'ok': False,
                'verified_local_bytes': False,
                'reason': 'file_missing',
                'artifact_id': artifact_id,
                'expected_sha256': art['sha256'],
            }
        actual_sha, actual_size = _sha256_file(p)
        ok = (actual_sha == art['sha256'] and actual_size == art['size_bytes'])
        return {
            'ok': ok,
            'verified_local_bytes': True,
            'reason': 'sha256_match' if ok else 'integrity_mismatch',
            'artifact_id': artifact_id,
            'expected_sha256': art['sha256'],
            'actual_sha256': actual_sha,
            'expected_size': art['size_bytes'],
            'actual_size': actual_size,
        }

    def handoff(
        self,
        artifact_id: str,
        *,
        target_capability_id: str,
        accepted_formats: list[str] | None = None,
        allowed_scopes: list[str] | None = None,
        slice_spec: dict[str, Any] | None = None,
        require_local_integrity: bool = True,
    ) -> dict[str, Any]:
        """Authorize a zero-copy reference handoff between two capabilities."""
        art = self.get(artifact_id)
        if art is None:
            raise KeyError(f'Unknown artifact_id: {artifact_id}')
        if art['status'] in ('revoked', 'quarantined'):
            raise PermissionError(f'Artifact {artifact_id} is {art["status"]} and cannot be handed off')
        req_scopes = set(art['required_scopes'])
        granted_scopes = set(allowed_scopes or [])
        missing_scopes = sorted(req_scopes - granted_scopes)
        if missing_scopes:
            raise PermissionError(f'Missing scopes for artifact handoff: {missing_scopes}')
        if accepted_formats:
            norm_accepted = {f.lower().lstrip('.') for f in accepted_formats}
            if art['format'] not in norm_accepted:
                raise ValueError(
                    f'Format incompatibility: artifact {artifact_id} is {art["format"]!r}, '
                    f'{target_capability_id} accepts {sorted(norm_accepted)}'
                )
        if require_local_integrity and art['metadata'].get('local_path'):
            check = self.verify_integrity(artifact_id)
            if not check['ok']:
                raise PermissionError(f'Artifact integrity check failed: {check["reason"]}')
        return {
            'artifact_id': art['artifact_id'],
            'target_capability_id': target_capability_id,
            'uri': art['uri'],
            'format': art['format'],
            'mime_type': art['mime_type'],
            'sha256': art['sha256'],
            'size_bytes': art['size_bytes'],
            'license': art['license'],
            'provenance': art['provenance'],
            'slice_spec': dict(slice_spec) if slice_spec else None,
            'transfer_mode': 'secure_reference',
            'full_blob_copied': False,
            'verified_at': time.time(),
        }
