"""Universal Asset Library (PROJECT ULTRA CONVERGENCE — Section 11).

Shared across Magic Pen, Spaces, Acts, and Creative Engine. Connects Poly Haven,
ambientCG, Sketchfab (API/license gated), and local PBR/HDRI/textures/3D/fonts/
icons/music/SFX/video/image/template/document collections without bundling
gigabytes into the installer or redistributing commercial assets without consent.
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

ASSET_SOURCES: dict[str, dict[str, Any]] = {
    'polyhaven': {'title': 'Poly Haven (CC0 HDRI/PBR/3D)', 'default_license': 'CC0-1.0', 'redistributable': True, 'auth': 'none', 'auto_download': False},
    'ambientcg': {'title': 'ambientCG (CC0 PBR)', 'default_license': 'CC0-1.0', 'redistributable': True, 'auth': 'none', 'auto_download': False},
    'sketchfab': {'title': 'Sketchfab (API & License Gated)', 'default_license': 'varies_check_per_asset', 'redistributable': False, 'auth': 'api_key_vault', 'auto_download': False},
    'local_library': {'title': 'Biblioteca local del usuario', 'default_license': 'user_owned', 'redistributable': False, 'auth': 'none', 'auto_download': False},
}

ASSET_KINDS = frozenset({
    'pbr_material', 'hdri', 'texture', 'model_3d', 'font', 'icon',
    'music', 'sfx', 'video', 'image', 'template', 'document',
})


class UniversalAssetLibrary:
    """SQLite-backed metadata index for local and authorized external assets."""

    def __init__(self, db_path: str | Path, *, spatial_asset_registry: Any = None):
        self.db_path = str(db_path)
        self.spatial_registry = spatial_asset_registry
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_assets (
                    asset_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    origin_uri TEXT NOT NULL,
                    format TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL DEFAULT '',
                    author TEXT NOT NULL DEFAULT '',
                    license TEXT NOT NULL,
                    redistribution_allowed INTEGER NOT NULL DEFAULT 0,
                    collection_name TEXT NOT NULL DEFAULT 'default',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    version INTEGER NOT NULL DEFAULT 1,
                    preview_uri TEXT NOT NULL DEFAULT '',
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    downloaded INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_uc_assets_kind ON uc_assets(kind);
                CREATE INDEX IF NOT EXISTS idx_uc_assets_source ON uc_assets(source_id);
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def register_asset(
        self,
        *,
        name: str,
        kind: str,
        source_id: str,
        origin_uri: str,
        fmt: str,
        license_id: str,
        author: str = '',
        size_bytes: int = 0,
        sha256: str = '',
        collection_name: str = 'default',
        tags: list[str] | None = None,
        preview_uri: str = '',
        dependencies: list[str] | None = None,
        redistribution_allowed: bool = False,
        downloaded: bool = False,
        asset_id: str | None = None,
    ) -> dict[str, Any]:
        if kind not in ASSET_KINDS:
            raise ValueError(f'Unknown asset kind: {kind!r}')
        src = ASSET_SOURCES.get(source_id, {'redistributable': False})
        if redistribution_allowed and not src.get('redistributable') and license_id not in ('CC0-1.0', 'MIT', 'Apache-2.0'):
            raise PermissionError(f'Asset from {source_id!r} with license {license_id!r} cannot be marked redistributable')
        aid = asset_id or f'lib-{uuid.uuid4().hex[:14]}'
        now = time.time()
        with self._lock, self._db:
            prev = self._db.execute('SELECT version FROM uc_assets WHERE asset_id=?', (aid,)).fetchone()
            ver = int(prev['version']) + 1 if prev else 1
            self._db.execute(
                '''INSERT INTO uc_assets (
                       asset_id, name, kind, source_id, origin_uri, format, size_bytes, sha256,
                       author, license, redistribution_allowed, collection_name, favorite,
                       version, preview_uri, dependencies_json, tags_json, downloaded, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(asset_id) DO UPDATE SET
                       name=excluded.name,
                       kind=excluded.kind,
                       origin_uri=excluded.origin_uri,
                       format=excluded.format,
                       size_bytes=excluded.size_bytes,
                       sha256=excluded.sha256,
                       license=excluded.license,
                       collection_name=excluded.collection_name,
                       version=excluded.version,
                       preview_uri=excluded.preview_uri,
                       dependencies_json=excluded.dependencies_json,
                       tags_json=excluded.tags_json,
                       downloaded=excluded.downloaded,
                       updated_at=excluded.updated_at''',
                (
                    aid, name, kind, source_id, origin_uri, fmt.lower().lstrip('.'),
                    max(0, int(size_bytes)), sha256.lower(), author, license_id,
                    1 if redistribution_allowed else 0, collection_name, ver,
                    preview_uri, json.dumps(list(dependencies or [])),
                    json.dumps(list(tags or [])), 1 if downloaded else 0, now, now,
                ),
            )
        return self.get(aid) or {}

    def set_favorite(self, asset_id: str, favorite: bool) -> dict[str, Any]:
        with self._lock, self._db:
            self._db.execute('UPDATE uc_assets SET favorite=?, updated_at=? WHERE asset_id=?', (1 if favorite else 0, time.time(), asset_id))
        row = self.get(asset_id)
        if not row:
            raise KeyError(f'Unknown asset_id: {asset_id}')
        return row

    def get(self, asset_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_assets WHERE asset_id=?', (asset_id,)).fetchone()
        if not r:
            return None
        return {
            'asset_id': r['asset_id'],
            'name': r['name'],
            'kind': r['kind'],
            'source_id': r['source_id'],
            'origin_uri': r['origin_uri'],
            'format': r['format'],
            'size_bytes': int(r['size_bytes']),
            'sha256': r['sha256'],
            'author': r['author'],
            'license': r['license'],
            'redistribution_allowed': bool(r['redistribution_allowed']),
            'collection_name': r['collection_name'],
            'favorite': bool(r['favorite']),
            'version': int(r['version']),
            'preview_uri': r['preview_uri'],
            'dependencies': json.loads(r['dependencies_json']),
            'tags': json.loads(r['tags_json']),
            'downloaded': bool(r['downloaded']),
        }

    def search(
        self,
        query: str = '',
        *,
        kind: str | None = None,
        source_id: str | None = None,
        collection_name: str | None = None,
        favorites_only: bool = False,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        args: list[Any] = []
        if kind:
            clauses.append('kind=?')
            args.append(kind)
        if source_id:
            clauses.append('source_id=?')
            args.append(source_id)
        if collection_name:
            clauses.append('collection_name=?')
            args.append(collection_name)
        if favorites_only:
            clauses.append('favorite=1')
        if query:
            clauses.append('(LOWER(name) LIKE ? OR LOWER(tags_json) LIKE ?)')
            like = f'%{query.casefold()}%'
            args.extend([like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
        args.append(max(1, min(int(limit), 200)))
        with self._lock:
            rows = self._db.execute(f'SELECT asset_id FROM uc_assets {where} ORDER BY favorite DESC, updated_at DESC LIMIT ?', args).fetchall()
        return [self.get(r['asset_id']) for r in rows if self.get(r['asset_id'])]

    def list_sources(self) -> list[dict[str, Any]]:
        return [{'source_id': k, **v} for k, v in sorted(ASSET_SOURCES.items())]
