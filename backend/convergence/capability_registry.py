"""Universal Capability Registry & Capability Graph (PROJECT ULTRA CONVERGENCE — Sections 02, 17).

Projects AXX's existing authoritative subsystems (54+ connectors, MCP Host,
inference providers, CapabilityTable, Voice Engine, Creative Studio, Spatial/CAD,
Obsidian Vault, Engineering Tools, A2A agents, and Spaces) into one extensible
SQLite-backed capability registry with scope-based authorization invalidation
and format/precision-class transition checks.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import threading
import time
from typing import Any

ENTITY_KINDS = frozenset({
    'provider',
    'connection',
    'account',
    'model',
    'tool',
    'capability',
    'library',
    'resource',
    'application',
    'device',
    'workflow',
    'agent',
    'artifact',
})

TRANSPORT_KINDS = frozenset({
    'openai_compat',
    'native_api',
    'rest_openapi',
    'mcp_local',
    'mcp_remote',
    'a2a',
    'websocket',
    'webrtc',
    'sse',
    'grpc',
    'sdk',
    'cli',
    'ipc',
    'plugin',
    'webhook',
    'local_library',
    'local_files',
    'database',
    'cua_driver',
})

HEALTH_STATES = frozenset({
    'available',
    'needs_config',
    'connected',
    'verified',
    'partial',
    'degraded',
    'blocked',
    'incompatible',
})

# Precision classes prevent artistic mesh generators from masquerading as exact CAD.
PRECISION_COMPATIBILITY: dict[tuple[str, str], dict[str, Any]] = {
    ('artistic_mesh', 'mesh_retopology_render'): {
        'allowed': True,
        'verification_required': False,
        'note': 'Artistic mesh (e.g. Tripo/Meshy/Hunyuan3D) may pass to Blender/Three.js for retopology, PBR, and render.',
    },
    ('artistic_mesh', 'cad_precision'): {
        'allowed': False,
        'verification_required': True,
        'note': 'Artistic mesh cannot be treated directly as exact parametric CAD without dimensional verification and reconstruction.',
    },
    ('artistic_mesh', 'bim'): {
        'allowed': False,
        'verification_required': True,
        'note': 'Artistic mesh cannot enter BIM workflows as dimensional geometry without explicit verification.',
    },
    ('cad_parametric', 'cad_precision'): {
        'allowed': True,
        'verification_required': False,
        'note': 'Parametric CAD geometry (FreeCAD/CadQuery/OpenCascade) preserves dimensional contracts.',
    },
    ('cad_parametric', 'mesh_retopology_render'): {
        'allowed': True,
        'verification_required': False,
        'note': 'Parametric CAD may be tessellated into GLB/OBJ/STL for visualization and rendering.',
    },
    ('bim', 'mesh_retopology_render'): {
        'allowed': True,
        'verification_required': False,
        'note': 'BIM/IFC scenes may export visualization geometry for Blender/Three.js/OpenUSD.',
    },
}

FORMAT_CONVERSION_ROUTES: dict[tuple[str, str], str] = {
    ('glb', 'obj'): 'trimesh_or_blender',
    ('glb', 'gltf'): 'gltf_unpack',
    ('glb', 'usd'): 'blender_or_openusd',
    ('glb', 'stl'): 'trimesh_or_blender',
    ('gltf', 'glb'): 'gltf_pack',
    ('obj', 'glb'): 'trimesh_or_blender',
    ('step', 'glb'): 'cad_tessellate',
    ('step', 'stl'): 'cad_tessellate',
    ('dxf', 'svg'): 'cad_projection',
    ('ifc', 'glb'): 'bim_tessellate',
    ('png', 'webp'): 'pillow',
    ('png', 'jpg'): 'pillow',
    ('wav', 'mp3'): 'ffmpeg',
    ('wav', 'flac'): 'ffmpeg',
    ('mp4', 'webm'): 'ffmpeg',
    ('md', 'html'): 'markdown_render',
    ('md', 'pdf'): 'doc_studio',
    ('csv', 'xlsx'): 'openpyxl',
    ('csv', 'parquet'): 'duckdb_or_polars',
}


def compute_schema_sha256(input_schema: Any, output_schema: Any = None) -> str:
    payload = json.dumps(
        {'input': input_schema or {}, 'output': output_schema or {}},
        sort_keys=True,
        ensure_ascii=True,
        allow_nan=False,
        separators=(',', ':'),
    )
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _map_connector_health(availability: str) -> str:
    return {
        'operational': 'verified',
        'connected': 'connected',
        'configured': 'connected',
        'authorization_required': 'needs_config',
        'degraded': 'degraded',
        'revoked': 'blocked',
        'unsupported': 'incompatible',
    }.get(str(availability or '').lower(), 'available')


def _map_connector_transport(category: str) -> str:
    return {
        'api_cloud': 'native_api',
        'oauth': 'rest_openapi',
        'api_local': 'rest_openapi',
        'cli': 'cli',
        'ipc': 'ipc',
        'native_messaging': 'ipc',
        'extension': 'plugin',
        'plugin': 'plugin',
        'native_automation': 'cua_driver',
        'sdk': 'sdk',
        'local_files': 'local_files',
        'inference_provider': 'openai_compat',
    }.get(str(category or '').lower(), 'sdk')


class UniversalCapabilityRegistry:
    """Single authoritative extensible registry for entities, capabilities, and scoped grants."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_entities (
                    entity_id TEXT PRIMARY KEY,
                    entity_kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    provider_id TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'custom',
                    health_status TEXT NOT NULL DEFAULT 'available',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_capabilities (
                    capability_id TEXT PRIMARY KEY,
                    version TEXT NOT NULL,
                    entity_kind TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    connection_id TEXT NOT NULL DEFAULT '',
                    account_id TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'custom',
                    title TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    input_modalities_json TEXT NOT NULL DEFAULT '["text"]',
                    output_modalities_json TEXT NOT NULL DEFAULT '["text"]',
                    input_schema_json TEXT NOT NULL DEFAULT '{}',
                    output_schema_json TEXT NOT NULL DEFAULT '{}',
                    schema_sha256 TEXT NOT NULL,
                    transport TEXT NOT NULL,
                    auth_mode TEXT NOT NULL DEFAULT 'none',
                    permissions_json TEXT NOT NULL DEFAULT '[]',
                    supports_streaming INTEGER NOT NULL DEFAULT 0,
                    supports_cancellation INTEGER NOT NULL DEFAULT 1,
                    latency_ms_estimate REAL NOT NULL DEFAULT 500.0,
                    cost_model_json TEXT NOT NULL DEFAULT '{}',
                    quota_policy_json TEXT NOT NULL DEFAULT '{}',
                    compatibility_json TEXT NOT NULL DEFAULT '{}',
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    health_status TEXT NOT NULL DEFAULT 'available',
                    provenance TEXT NOT NULL,
                    license TEXT NOT NULL DEFAULT 'unspecified',
                    verification_criteria TEXT NOT NULL DEFAULT 'contract_verified',
                    native_vs_tool TEXT NOT NULL DEFAULT 'tool_adapter',
                    paused INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_authorizations (
                    grant_id TEXT PRIMARY KEY,
                    capability_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    account_id TEXT NOT NULL DEFAULT '',
                    schema_sha256 TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    expires_at REAL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    revoked_reason TEXT,
                    granted_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_uc_caps_provider ON uc_capabilities(provider_id);
                CREATE INDEX IF NOT EXISTS idx_uc_caps_category ON uc_capabilities(category);
                CREATE INDEX IF NOT EXISTS idx_uc_auth_cap ON uc_authorizations(capability_id);
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def register_entity(
        self,
        *,
        entity_id: str,
        entity_kind: str,
        name: str,
        provider_id: str = '',
        category: str = 'custom',
        health_status: str = 'available',
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if entity_kind not in ENTITY_KINDS:
            raise ValueError(f'Unknown entity_kind: {entity_kind!r}')
        if health_status not in HEALTH_STATES:
            raise ValueError(f'Unknown health_status: {health_status!r}')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_entities (entity_id, entity_kind, name, provider_id, category, health_status, metadata_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(entity_id) DO UPDATE SET
                       entity_kind=excluded.entity_kind,
                       name=excluded.name,
                       provider_id=excluded.provider_id,
                       category=excluded.category,
                       health_status=excluded.health_status,
                       metadata_json=excluded.metadata_json,
                       updated_at=excluded.updated_at''',
                (entity_id, entity_kind, name, provider_id, category, health_status, json.dumps(metadata or {}, ensure_ascii=False, default=str), now),
            )
        return {'entity_id': entity_id, 'entity_kind': entity_kind, 'name': name, 'provider_id': provider_id, 'category': category, 'health_status': health_status}

    def list_entities(self, *, entity_kind: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if entity_kind:
                rows = self._db.execute('SELECT * FROM uc_entities WHERE entity_kind=? ORDER BY entity_id', (entity_kind,)).fetchall()
            else:
                rows = self._db.execute('SELECT * FROM uc_entities ORDER BY entity_kind, entity_id').fetchall()
        return [
            {
                'entity_id': r['entity_id'],
                'entity_kind': r['entity_kind'],
                'name': r['name'],
                'provider_id': r['provider_id'],
                'category': r['category'],
                'health_status': r['health_status'],
                'metadata': json.loads(r['metadata_json']),
                'updated_at': float(r['updated_at']),
            }
            for r in rows
        ]

    def register_capability(self, cap: dict[str, Any]) -> dict[str, Any]:
        cid = str(cap.get('capability_id') or '').strip()
        if not cid:
            raise ValueError('capability_id is required')
        entity_kind = str(cap.get('entity_kind') or 'capability')
        if entity_kind not in ENTITY_KINDS:
            raise ValueError(f'Unknown entity_kind: {entity_kind!r}')
        transport = str(cap.get('transport') or 'sdk')
        if transport not in TRANSPORT_KINDS:
            raise ValueError(f'Unknown transport: {transport!r}')
        health = str(cap.get('health_status') or 'available')
        if health not in HEALTH_STATES:
            raise ValueError(f'Unknown health_status: {health!r}')
        native_vs_tool = str(cap.get('native_vs_tool') or 'tool_adapter')
        if native_vs_tool not in ('native_model', 'tool_adapter'):
            raise ValueError('native_vs_tool must be native_model or tool_adapter')

        provider_id = str(cap.get('provider_id') or 'local')
        account_id = str(cap.get('account_id') or '')
        input_schema = cap.get('input_schema') if isinstance(cap.get('input_schema'), dict) else {}
        output_schema = cap.get('output_schema') if isinstance(cap.get('output_schema'), dict) else {}
        schema_sha = str(cap.get('schema_sha256') or compute_schema_sha256(input_schema, output_schema))
        now = time.time()

        with self._lock, self._db:
            prev = self._db.execute(
                'SELECT provider_id, account_id, schema_sha256, paused FROM uc_capabilities WHERE capability_id=?',
                (cid,),
            ).fetchone()
            paused = int(cap.get('paused')) if 'paused' in cap else (int(prev['paused']) if prev else 0)
            self._db.execute(
                '''INSERT INTO uc_capabilities (
                       capability_id, version, entity_kind, provider_id, connection_id, account_id,
                       category, title, description,
                       input_modalities_json, output_modalities_json,
                       input_schema_json, output_schema_json, schema_sha256,
                       transport, auth_mode, permissions_json,
                       supports_streaming, supports_cancellation, latency_ms_estimate,
                       cost_model_json, quota_policy_json, compatibility_json, dependencies_json,
                       health_status, provenance, license, verification_criteria,
                       native_vs_tool, paused, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(capability_id) DO UPDATE SET
                       version=excluded.version,
                       entity_kind=excluded.entity_kind,
                       provider_id=excluded.provider_id,
                       connection_id=excluded.connection_id,
                       account_id=excluded.account_id,
                       category=excluded.category,
                       title=excluded.title,
                       description=excluded.description,
                       input_modalities_json=excluded.input_modalities_json,
                       output_modalities_json=excluded.output_modalities_json,
                       input_schema_json=excluded.input_schema_json,
                       output_schema_json=excluded.output_schema_json,
                       schema_sha256=excluded.schema_sha256,
                       transport=excluded.transport,
                       auth_mode=excluded.auth_mode,
                       permissions_json=excluded.permissions_json,
                       supports_streaming=excluded.supports_streaming,
                       supports_cancellation=excluded.supports_cancellation,
                       latency_ms_estimate=excluded.latency_ms_estimate,
                       cost_model_json=excluded.cost_model_json,
                       quota_policy_json=excluded.quota_policy_json,
                       compatibility_json=excluded.compatibility_json,
                       dependencies_json=excluded.dependencies_json,
                       health_status=excluded.health_status,
                       provenance=excluded.provenance,
                       license=excluded.license,
                       verification_criteria=excluded.verification_criteria,
                       native_vs_tool=excluded.native_vs_tool,
                       paused=excluded.paused,
                       updated_at=excluded.updated_at''',
                (
                    cid,
                    str(cap.get('version') or '1.0.0'),
                    entity_kind,
                    provider_id,
                    str(cap.get('connection_id') or provider_id),
                    account_id,
                    str(cap.get('category') or 'custom'),
                    str(cap.get('title') or cid),
                    str(cap.get('description') or ''),
                    json.dumps(list(cap.get('input_modalities') or ['text'])),
                    json.dumps(list(cap.get('output_modalities') or ['text'])),
                    json.dumps(input_schema, ensure_ascii=False, default=str),
                    json.dumps(output_schema, ensure_ascii=False, default=str),
                    schema_sha,
                    transport,
                    str(cap.get('auth_mode') or 'none'),
                    json.dumps(list(cap.get('permissions') or [])),
                    1 if cap.get('supports_streaming') else 0,
                    1 if cap.get('supports_cancellation', True) else 0,
                    float(cap.get('latency_ms_estimate', 500.0)),
                    json.dumps(dict(cap.get('cost_model') or {'unit': 'none', 'usd_per_unit': 0.0, 'billable': False})),
                    json.dumps(dict(cap.get('quota_policy') or {'auto_purchase_credits': False})),
                    json.dumps(dict(cap.get('compatibility') or {})),
                    json.dumps(list(cap.get('dependencies') or [])),
                    health,
                    str(cap.get('provenance') or 'runtime'),
                    str(cap.get('license') or 'unspecified'),
                    str(cap.get('verification_criteria') or 'contract_verified'),
                    native_vs_tool,
                    paused,
                    now,
                ),
            )
            # Invalidate incompatible prior grants whenever schema, provider, or account changes.
            if prev is not None and (
                prev['schema_sha256'] != schema_sha
                or prev['provider_id'] != provider_id
                or prev['account_id'] != account_id
            ):
                self._db.execute(
                    '''UPDATE uc_authorizations
                       SET revoked=1, revoked_reason='binding_changed', updated_at=?
                       WHERE capability_id=? AND revoked=0''',
                    (now, cid),
                )
        return self.get_capability(cid) or {}

    def unregister_capability(self, capability_id: str) -> None:
        with self._lock, self._db:
            self._db.execute('DELETE FROM uc_capabilities WHERE capability_id=?', (capability_id,))
            self._db.execute(
                "UPDATE uc_authorizations SET revoked=1, revoked_reason='unregistered', updated_at=? WHERE capability_id=?",
                (time.time(), capability_id),
            )

    def set_paused(self, capability_id: str, paused: bool) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute('SELECT capability_id FROM uc_capabilities WHERE capability_id=?', (capability_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown capability_id: {capability_id}')
            self._db.execute(
                'UPDATE uc_capabilities SET paused=?, updated_at=? WHERE capability_id=?',
                (1 if paused else 0, time.time(), capability_id),
            )
        return self.get_capability(capability_id) or {}

    def update_capability_meta(
        self,
        capability_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        category: str | None = None,
        icon_id: str | None = None,
        icon_color: str | None = None,
        endpoint_url: str | None = None,
        health_status: str | None = None,
        latency_ms_estimate: float | None = None,
    ) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute('SELECT * FROM uc_capabilities WHERE capability_id=?', (capability_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown capability_id: {capability_id}')
            compat = json.loads(row['compatibility_json']) if row['compatibility_json'] else {}
            if icon_id is not None:
                compat['icon_id'] = str(icon_id).strip()[:48]
            if icon_color is not None:
                compat['icon_color'] = str(icon_color).strip()[:32]
            if endpoint_url is not None:
                compat['endpoint_url'] = str(endpoint_url).strip()[:512]
            new_title = str(title).strip()[:120] if title is not None else row['title']
            new_desc = str(description).strip()[:500] if description is not None else row['description']
            new_cat = str(category).strip().lower()[:48] if category is not None else row['category']
            new_health = str(health_status).strip() if health_status is not None else row['health_status']
            if new_health not in HEALTH_STATES:
                raise ValueError(f'Unknown health_status: {new_health!r}')
            new_latency = max(0.0, float(latency_ms_estimate)) if latency_ms_estimate is not None else float(row['latency_ms_estimate'])
            now = time.time()
            self._db.execute(
                '''UPDATE uc_capabilities
                   SET title=?, description=?, category=?, compatibility_json=?,
                       health_status=?, latency_ms_estimate=?, updated_at=?
                   WHERE capability_id=?''',
                (new_title, new_desc, new_cat, json.dumps(compat, ensure_ascii=False), new_health, new_latency, now, capability_id),
            )
            self._db.execute(
                'UPDATE uc_entities SET name=?, category=?, health_status=?, updated_at=? WHERE entity_id=?',
                (new_title, new_cat, new_health, now, row['connection_id']),
            )
        return self.get_capability(capability_id) or {}

    def _row_to_cap(self, r: sqlite3.Row) -> dict[str, Any]:
        compat = json.loads(r['compatibility_json'])
        icon_id = str(compat.get('icon_id') or '')
        icon_color = str(compat.get('icon_color') or '')
        endpoint_url = str(compat.get('endpoint_url') or '')
        return {
            'capability_id': r['capability_id'],
            'version': r['version'],
            'entity_kind': r['entity_kind'],
            'provider_id': r['provider_id'],
            'connection_id': r['connection_id'],
            'account_id': r['account_id'],
            'category': r['category'],
            'title': r['title'],
            'description': r['description'],
            'icon': {'id': icon_id, 'color': icon_color} if (icon_id or icon_color) else None,
            'endpoint_url': endpoint_url,
            'input_modalities': json.loads(r['input_modalities_json']),
            'output_modalities': json.loads(r['output_modalities_json']),
            'input_schema': json.loads(r['input_schema_json']),
            'output_schema': json.loads(r['output_schema_json']),
            'schema_sha256': r['schema_sha256'],
            'transport': r['transport'],
            'auth_mode': r['auth_mode'],
            'permissions': json.loads(r['permissions_json']),
            'supports_streaming': bool(r['supports_streaming']),
            'supports_cancellation': bool(r['supports_cancellation']),
            'latency_ms_estimate': float(r['latency_ms_estimate']),
            'cost_model': json.loads(r['cost_model_json']),
            'quota_policy': json.loads(r['quota_policy_json']),
            'compatibility': compat,
            'dependencies': json.loads(r['dependencies_json']),
            'health_status': r['health_status'],
            'provenance': r['provenance'],
            'license': r['license'],
            'verification_criteria': r['verification_criteria'],
            'native_vs_tool': r['native_vs_tool'],
            'paused': bool(r['paused']),
            'updated_at': float(r['updated_at']),
        }

    def get_capability(self, capability_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_capabilities WHERE capability_id=?', (capability_id,)).fetchone()
        return self._row_to_cap(r) if r else None

    def list_capabilities(
        self,
        *,
        category: str | None = None,
        provider_id: str | None = None,
        entity_kind: str | None = None,
        health_status: str | None = None,
        include_paused: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        args: list[Any] = []
        if category:
            clauses.append('category=?')
            args.append(category)
        if provider_id:
            clauses.append('provider_id=?')
            args.append(provider_id)
        if entity_kind:
            clauses.append('entity_kind=?')
            args.append(entity_kind)
        if health_status:
            clauses.append('health_status=?')
            args.append(health_status)
        if not include_paused:
            clauses.append('paused=0')
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
        with self._lock:
            rows = self._db.execute(f'SELECT * FROM uc_capabilities {where} ORDER BY category, capability_id', args).fetchall()
        return [self._row_to_cap(r) for r in rows]

    def authorize_capability(
        self,
        capability_id: str,
        *,
        scopes: list[str],
        account_id: str = '',
        expires_at: float | None = None,
    ) -> dict[str, Any]:
        cap = self.get_capability(capability_id)
        if cap is None:
            raise KeyError(f'Unknown capability_id: {capability_id}')
        clean_scopes = sorted({str(s).strip() for s in scopes if str(s).strip()})
        if not clean_scopes:
            raise ValueError('At least one scope is required for authorization')
        grant_id = f'grant:{capability_id}:{account_id or "default"}'
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_authorizations (
                       grant_id, capability_id, provider_id, account_id, schema_sha256,
                       scopes_json, expires_at, revoked, revoked_reason, granted_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
                   ON CONFLICT(grant_id) DO UPDATE SET
                       provider_id=excluded.provider_id,
                       account_id=excluded.account_id,
                       schema_sha256=excluded.schema_sha256,
                       scopes_json=excluded.scopes_json,
                       expires_at=excluded.expires_at,
                       revoked=0,
                       revoked_reason=NULL,
                       updated_at=excluded.updated_at''',
                (grant_id, capability_id, cap['provider_id'], account_id or cap['account_id'], cap['schema_sha256'], json.dumps(clean_scopes), expires_at, now, now),
            )
        return self.check_authorization(capability_id, required_scopes=clean_scopes, account_id=account_id or cap['account_id'])

    def revoke_authorization(self, capability_id: str, *, reason: str = 'user_revoked') -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                'UPDATE uc_authorizations SET revoked=1, revoked_reason=?, updated_at=? WHERE capability_id=? AND revoked=0',
                (reason, time.time(), capability_id),
            )
            return int(cur.rowcount or 0)

    def check_authorization(
        self,
        capability_id: str,
        *,
        required_scopes: list[str] | None = None,
        account_id: str = '',
    ) -> dict[str, Any]:
        cap = self.get_capability(capability_id)
        if cap is None:
            return {'authorized': False, 'reason': 'unknown_capability'}
        if cap['paused']:
            return {'authorized': False, 'reason': 'capability_paused'}
        target_account = account_id or cap['account_id']
        with self._lock:
            row = self._db.execute(
                '''SELECT * FROM uc_authorizations
                   WHERE capability_id=? AND revoked=0
                   ORDER BY updated_at DESC LIMIT 1''',
                (capability_id,),
            ).fetchone()
        if not row:
            return {'authorized': False, 'reason': 'no_active_grant'}
        if row['expires_at'] is not None and float(row['expires_at']) <= time.time():
            return {'authorized': False, 'reason': 'grant_expired'}
        if row['schema_sha256'] != cap['schema_sha256']:
            return {'authorized': False, 'reason': 'schema_changed_reauth_required'}
        if row['provider_id'] != cap['provider_id']:
            return {'authorized': False, 'reason': 'provider_changed_reauth_required'}
        if target_account and row['account_id'] != target_account:
            return {'authorized': False, 'reason': 'account_changed_reauth_required'}
        granted = set(json.loads(row['scopes_json']))
        needed = set(required_scopes or cap['permissions'])
        missing = sorted(needed - granted)
        if missing:
            return {'authorized': False, 'reason': 'insufficient_scopes', 'missing_scopes': missing}
        return {
            'authorized': True,
            'grant_id': row['grant_id'],
            'scopes': sorted(granted),
            'provider_id': row['provider_id'],
            'account_id': row['account_id'],
            'schema_sha256': row['schema_sha256'],
        }

    def sync_from_runtime(
        self,
        *,
        connectors: Any = None,
        mcp_host: Any = None,
        providers_config: dict[str, Any] | None = None,
        capability_table: Any = None,
        creative_studio: Any = None,
        voice_engine: Any = None,
        spatial_hub: Any = None,
        obsidian_vault: Any = None,
        engineering_tools: Any = None,
        a2a_bridge: Any = None,
        spaces_service: Any = None,
    ) -> dict[str, int]:
        """Project all existing AXX authorities into the single capability registry without duplicating stores."""
        counts: dict[str, int] = {}

        # 1. Existing 54+ built-in + custom SDK connectors
        c_count = 0
        if connectors is not None and hasattr(connectors, 'list_connectors'):
            for cid, spec in connectors.list_connectors().items():
                health = _map_connector_health(spec.get('availability', 'available'))
                transport = _map_connector_transport(spec.get('mechanism_category', 'sdk'))
                self.register_entity(
                    entity_id=f'conn:{cid}',
                    entity_kind='connection',
                    name=str(spec.get('title') or cid),
                    provider_id=cid,
                    category=str(spec.get('family') or 'applications'),
                    health_status=health,
                    metadata={'requirement_id': spec.get('requirement_id'), 'mechanism': spec.get('mechanism')},
                )
                self.register_capability({
                    'capability_id': f'connector:{cid}',
                    'version': str(spec.get('version') or '1.0.0'),
                    'entity_kind': 'tool',
                    'provider_id': cid,
                    'connection_id': f'conn:{cid}',
                    'category': str(spec.get('family') or 'applications'),
                    'title': str(spec.get('title') or cid),
                    'description': str(spec.get('notes') or f'Connector operations: {spec.get("operations") or []}'),
                    'input_modalities': ['text', 'structured'],
                    'output_modalities': ['structured', 'text'],
                    'input_schema': {'type': 'object', 'properties': {'operation': {'type': 'string', 'enum': list(spec.get('operations') or [])}}},
                    'output_schema': {'type': 'object'},
                    'transport': transport,
                    'auth_mode': 'oauth' if spec.get('requires_oauth') else 'none',
                    'permissions': list(spec.get('scopes') or []),
                    'supports_streaming': False,
                    'supports_cancellation': True,
                    'latency_ms_estimate': 400.0 if transport == 'local_files' else 1200.0,
                    'cost_model': {'unit': 'request', 'usd_per_unit': 0.0, 'billable': False},
                    'compatibility': {'operations': list(spec.get('operations') or []), 'allowed_hosts': list(spec.get('allowed_hosts') or [])},
                    'health_status': health,
                    'provenance': str(spec.get('provenance') or 'builtin_catalog'),
                    'license': 'axx_builtin',
                    'verification_criteria': str(spec.get('maturity_stage') or 'CONTRACT_READY'),
                    'native_vs_tool': 'tool_adapter',
                })
                c_count += 1
        counts['connectors'] = c_count

        # 2. MCP Host tools
        m_count = 0
        if mcp_host is not None and hasattr(mcp_host, 'list'):
            listing = mcp_host.list() or {}
            for conn in listing.get('connections') or []:
                conn_id = str(conn.get('id') or '')
                conn_transport = 'mcp_local' if conn.get('transport') == 'stdio' else 'mcp_remote'
                conn_health = 'connected' if conn.get('status') == 'connected' else 'needs_config'
                self.register_entity(
                    entity_id=f'mcp:{conn_id}',
                    entity_kind='connection',
                    name=str(conn.get('name') or conn_id),
                    provider_id=f'mcp:{conn_id}',
                    category='automation',
                    health_status=conn_health,
                    metadata={'context': conn.get('context'), 'protocol': conn.get('protocol')},
                )
                for tool in conn.get('tools') or []:
                    self.register_capability({
                        'capability_id': f'mcp_tool:{tool.get("id")}',
                        'version': '1.0.0',
                        'entity_kind': 'tool',
                        'provider_id': f'mcp:{conn_id}',
                        'connection_id': f'mcp:{conn_id}',
                        'account_id': str(conn.get('context') or ''),
                        'category': 'automation',
                        'title': str(tool.get('title') or tool.get('name') or ''),
                        'description': str(tool.get('description') or ''),
                        'input_modalities': ['structured'],
                        'output_modalities': ['structured', 'text'],
                        'input_schema': tool.get('input_schema') or {},
                        'output_schema': tool.get('output_schema') or {},
                        'schema_sha256': tool.get('schema_digest'),
                        'transport': conn_transport,
                        'auth_mode': 'bearer_vault',
                        'permissions': ['mcp:read'] if tool.get('read_only') else ['mcp:invoke'],
                        'supports_streaming': False,
                        'supports_cancellation': True,
                        'health_status': 'verified' if tool.get('enabled') else ('connected' if conn_health == 'connected' else 'needs_config'),
                        'provenance': f'mcp:{conn.get("name")}',
                        'license': 'external_mcp',
                        'verification_criteria': 'mcp_schema_checked',
                        'native_vs_tool': 'tool_adapter',
                    })
                    m_count += 1
        counts['mcp_tools'] = m_count

        # 3. Inference providers & models (preserving Ollama Cloud primary & CapabilityTable truth)
        p_count = 0
        if isinstance(providers_config, dict):
            for entry in providers_config.get('providers') or []:
                if not isinstance(entry, dict):
                    continue
                pname = str(entry.get('name') or '')
                model = str(entry.get('model') or '')
                if not pname:
                    continue
                is_local = entry.get('kind') in ('ollama', 'lmstudio', 'vllm', 'llamacpp') or str(entry.get('base_url') or '').startswith(('http://127.0.0.1', 'http://localhost'))
                health = 'connected' if entry.get('enabled') else 'degraded'
                self.register_entity(
                    entity_id=f'provider:{pname}',
                    entity_kind='provider',
                    name=pname,
                    provider_id=pname,
                    category='intelligence',
                    health_status=health,
                    metadata={'kind': entry.get('kind'), 'base_url': entry.get('base_url'), 'local': is_local},
                )
                caps = list(entry.get('capabilities') or [])
                in_mod = ['text', 'image'] if ('vision' in caps) else ['text']
                self.register_capability({
                    'capability_id': f'model:{pname}:{model or "default"}',
                    'version': '1.0.0',
                    'entity_kind': 'model',
                    'provider_id': pname,
                    'connection_id': f'provider:{pname}',
                    'category': 'intelligence',
                    'title': f'{pname} · {model or "unconfigured"}',
                    'input_modalities': in_mod,
                    'output_modalities': ['text', 'structured'] if 'json_estricto' in caps else ['text'],
                    'transport': 'native_api' if entry.get('protocol') == 'anthropic' else 'openai_compat',
                    'auth_mode': 'none' if is_local else 'api_key_vault',
                    'permissions': ['inference:chat'],
                    'supports_streaming': True,
                    'supports_cancellation': True,
                    'latency_ms_estimate': 600.0 if is_local else 1500.0,
                    'cost_model': {
                        'unit': 'tokens',
                        'usd_per_unit': 0.0 if (is_local or entry.get('free_confirmed')) else 0.001,
                        'billable': bool(entry.get('billing_allowed') and not entry.get('free_confirmed') and not is_local),
                    },
                    'compatibility': {'model': model, 'kind': entry.get('kind'), 'local': is_local, 'tasks': list(entry.get('tasks') or [])},
                    'health_status': health,
                    'provenance': 'providers_config',
                    'license': 'provider_terms',
                    'verification_criteria': 'live_probe_required' if capability_table is None else 'capability_table_tracked',
                    'native_vs_tool': 'native_model',
                })
                p_count += 1
        counts['models'] = p_count

        # 4. Subsystem descriptor hooks (voice, creative, spatial, obsidian, engineering, a2a, spaces)
        for key, svc in (
            ('voice', voice_engine),
            ('creative', creative_studio),
            ('spatial', spatial_hub),
            ('obsidian', obsidian_vault),
            ('engineering', engineering_tools),
            ('a2a', a2a_bridge),
        ):
            sub_count = 0
            if svc is not None and hasattr(svc, 'export_capabilities'):
                for cap in svc.export_capabilities() or []:
                    self.register_capability(cap)
                    sub_count += 1
            counts[key] = sub_count

        s_count = 0
        if spaces_service is not None and hasattr(spaces_service, 'list_spaces'):
            try:
                for sp in spaces_service.list_spaces() or []:
                    sid = str(sp.get('space_id') or sp.get('id') or '')
                    if sid:
                        self.register_entity(
                            entity_id=f'space:{sid}',
                            entity_kind='workflow',
                            name=str(sp.get('name') or sid),
                            provider_id='axx.spaces',
                            category='spaces',
                            health_status='available',
                            metadata={'status': sp.get('status')},
                        )
                        s_count += 1
            except Exception:
                s_count = 0
        counts['spaces'] = s_count
        return counts


class CapabilityGraph:
    """Lightweight capability resolver built directly over UniversalCapabilityRegistry + TaskGraph."""

    def __init__(self, registry: UniversalCapabilityRegistry):
        self.registry = registry

    def check_format_transition(
        self,
        src_format: str,
        dst_format: str,
        *,
        src_precision_class: str | None = None,
        dst_precision_class: str | None = None,
    ) -> dict[str, Any]:
        sf = str(src_format or '').lower().lstrip('.')
        df = str(dst_format or '').lower().lstrip('.')
        if src_precision_class and dst_precision_class and src_precision_class != dst_precision_class:
            rule = PRECISION_COMPATIBILITY.get((src_precision_class, dst_precision_class))
            if rule is not None:
                return {
                    'compatible': bool(rule['allowed']),
                    'verification_required': bool(rule['verification_required']),
                    'route': FORMAT_CONVERSION_ROUTES.get((sf, df), 'precision_gate'),
                    'reason': rule['note'],
                }
        if sf == df:
            return {'compatible': True, 'verification_required': False, 'route': 'direct', 'reason': 'Identical format.'}
        route = FORMAT_CONVERSION_ROUTES.get((sf, df))
        if route:
            return {'compatible': True, 'verification_required': False, 'route': route, 'reason': f'Convertible via {route}.'}
        return {'compatible': False, 'verification_required': True, 'route': None, 'reason': f'No verified converter from {sf!r} to {df!r}.'}

    def resolve(
        self,
        *,
        category: str | None = None,
        input_modality: str | None = None,
        output_modality: str | None = None,
        required_format: str | None = None,
        precision_required: bool = False,
        authorized_only: bool = False,
        allow_paid: bool = False,
        profile: str = 'auto',
        native_only: bool = False,
        limit: int = 10,
    ) -> dict[str, Any]:
        candidates = self.registry.list_capabilities(category=category, include_paused=False)
        scored: list[tuple[float, dict[str, Any]]] = []
        for cap in candidates:
            if cap['health_status'] in ('incompatible', 'blocked'):
                continue
            if native_only and cap['native_vs_tool'] != 'native_model':
                continue
            if input_modality and input_modality not in cap['input_modalities']:
                continue
            if output_modality and output_modality not in cap['output_modalities']:
                continue
            if required_format:
                fmts = {f.lower().lstrip('.') for f in (cap['compatibility'].get('formats') or [])}
                if fmts and required_format.lower().lstrip('.') not in fmts:
                    continue
            if precision_required and cap['compatibility'].get('precision_class') == 'artistic_mesh':
                continue
            billable = bool(cap['cost_model'].get('billable'))
            if billable and not allow_paid:
                continue
            if profile == 'private_local':
                is_local = cap['transport'] in ('local_files', 'local_library', 'ipc', 'cli', 'cua_driver') or bool(cap['compatibility'].get('local'))
                if not is_local:
                    continue
            auth = self.registry.check_authorization(cap['capability_id'])
            if authorized_only and not auth['authorized']:
                continue

            # Deterministic multi-factor score respecting profile.
            score = 0.0
            if auth['authorized']:
                score += 20.0
            score += {'verified': 30.0, 'connected': 20.0, 'available': 10.0, 'partial': 5.0, 'degraded': -10.0, 'needs_config': -15.0}.get(cap['health_status'], 0.0)
            cost = float(cap['cost_model'].get('usd_per_unit') or 0.0)
            latency = float(cap['latency_ms_estimate'] or 500.0)
            if profile == 'fast':
                score += max(0.0, 40.0 - latency / 100.0)
            elif profile == 'economy':
                score += 40.0 if cost == 0.0 else max(0.0, 20.0 - cost * 100.0)
            elif profile == 'max':
                score += float(cap['compatibility'].get('quality_tier', 1)) * 15.0
            else:
                score += max(0.0, 20.0 - latency / 200.0) + (10.0 if cost == 0.0 else 0.0)
            entry = copy.deepcopy(cap)
            entry['authorization'] = auth
            entry['score'] = round(score, 2)
            scored.append((score, entry))

        scored.sort(key=lambda item: item[0], reverse=True)
        ranked = [item[1] for item in scored[:max(1, min(int(limit), 50))]]
        return {
            'profile': profile,
            'primary': ranked[0] if ranked else None,
            'alternatives': ranked[1:],
            'total_candidates': len(scored),
        }

    @staticmethod
    def plan_parallel_stages(steps: list[dict[str, Any]]) -> list[list[str]]:
        """Topologically group TaskGraph steps into parallelizable execution waves."""
        remaining = {str(s['id']): set(str(d) for d in (s.get('depends_on') or [])) for s in steps}
        completed: set[str] = set()
        waves: list[list[str]] = []
        while remaining:
            ready = sorted(sid for sid, deps in remaining.items() if deps <= completed)
            if not ready:
                raise ValueError('Cycle or unresolved dependency detected in capability plan')
            waves.append(ready)
            for sid in ready:
                completed.add(sid)
                remaining.pop(sid, None)
        return waves
