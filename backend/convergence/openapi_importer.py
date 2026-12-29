"""OpenAPI 3.0/3.1 Safe Importer & Selective Tool Adapter (PROJECT ULTRA CONVERGENCE — Section 15).

Guarantees:
- Only resolves INTERNAL `#/components/...` JSON pointer `$ref`s (cycle-safe, max depth 12).
- HARD-REJECTS any external/remote `$ref` to block SSRF & schema-poisoning.
- Validates server URLs via SSRF guard (HTTPS required for remote; loopback allowed for local).
- Every imported operation starts DISABLED (`enabled=False`) — never auto-enables an entire API.
- Re-importing with a changed operation schema hash automatically revokes prior authorization.
"""
from __future__ import annotations

import copy
import hashlib
import ipaddress
import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from backend.inference.router import NoRedirect
from .capability_registry import UniversalCapabilityRegistry, compute_schema_sha256

FORBIDDEN_HOSTS = frozenset({'169.254.169.254', 'metadata.google.internal', 'metadata.azure.internal'})
SUPPORTED_METHODS = frozenset({'get', 'post', 'put', 'patch', 'delete'})
MAX_REF_DEPTH = 12


def _validate_server_url(url: str, *, allowed_hosts: list[str] | None = None) -> urllib.parse.SplitResult:
    parsed = urllib.parse.urlsplit(str(url or '').strip())
    host = (parsed.hostname or '').casefold()
    if parsed.scheme not in ('https', 'http') or not host:
        raise PermissionError(f'Invalid OpenAPI server URL: {url!r}')
    if parsed.username or parsed.password:
        raise PermissionError('OpenAPI server URL cannot contain userinfo credentials')
    if host in FORBIDDEN_HOSTS:
        raise PermissionError(f'SSRF blocked metadata host: {host}')
    is_loopback = host in ('127.0.0.1', 'localhost', '::1')
    try:
        ip = ipaddress.ip_address(host)
        if (ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_multicast) and not ip.is_loopback:
            if not allowed_hosts or host not in [h.casefold() for h in allowed_hosts]:
                raise PermissionError(f'SSRF blocked private/reserved IP in OpenAPI server URL: {host}')
        is_loopback = is_loopback or ip.is_loopback
    except ValueError:
        pass
    if parsed.scheme == 'http' and not is_loopback:
        raise PermissionError(f'Remote OpenAPI server requires HTTPS: {url!r}')
    if allowed_hosts and host not in [h.casefold() for h in allowed_hosts]:
        raise PermissionError(f'OpenAPI host {host!r} not in allowlist {allowed_hosts}')
    return parsed


def _resolve_internal_refs(node: Any, root: dict[str, Any], *, depth: int = 0, seen: frozenset[str] = frozenset()) -> Any:
    if depth > MAX_REF_DEPTH:
        raise ValueError('OpenAPI $ref nesting depth exceeded limit')
    if isinstance(node, list):
        return [_resolve_internal_refs(x, root, depth=depth + 1, seen=seen) for x in node]
    if isinstance(node, dict):
        if '$ref' in node:
            ref = str(node['$ref'] or '')
            if not ref.startswith('#/'):
                raise PermissionError(f'Blocked external/remote OpenAPI $ref: {ref!r}')
            if ref in seen:
                raise ValueError(f'Cyclic OpenAPI $ref detected: {ref!r}')
            parts = ref[2:].split('/')
            target: Any = root
            for part in parts:
                unescaped = part.replace('~1', '/').replace('~0', '~')
                if not isinstance(target, dict) or unescaped not in target:
                    raise ValueError(f'Unresolvable internal OpenAPI $ref: {ref!r}')
                target = target[unescaped]
            return _resolve_internal_refs(target, root, depth=depth + 1, seen=seen | {ref})
        return {k: _resolve_internal_refs(v, root, depth=depth + 1, seen=seen) for k, v in node.items()}
    return node


def _parse_spec_text(raw: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or '').strip()
    if not text:
        raise ValueError('OpenAPI specification is empty')
    if len(text) > 2 * 1024 * 1024:
        raise ValueError('OpenAPI specification exceeds 2 MiB limit')
    if text.startswith('{'):
        return json.loads(text)
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(text)
        if not isinstance(data, dict):
            raise ValueError('OpenAPI YAML root must be an object')
        return data
    except ImportError as exc:
        raise ValueError('YAML parser not installed; provide OpenAPI JSON') from exc


class OpenAPIImporter:
    """Safely imports OpenAPI specs into disabled-by-default candidate capabilities."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        registry: UniversalCapabilityRegistry,
        connector_catalog: Any = None,
    ):
        self.db_path = str(db_path)
        self.registry = registry
        self.connectors = connector_catalog
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_openapi_specs (
                    spec_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    version TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    allowed_hosts_json TEXT NOT NULL,
                    spec_sha256 TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_openapi_operations (
                    spec_id TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    method TEXT NOT NULL,
                    path_template TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    input_schema_json TEXT NOT NULL,
                    output_schema_json TEXT NOT NULL,
                    schema_sha256 TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    read_only INTEGER NOT NULL DEFAULT 1,
                    approved_scopes_json TEXT NOT NULL DEFAULT '[]',
                    PRIMARY KEY (spec_id, operation_id)
                );
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def import_spec(
        self,
        *,
        spec_id: str,
        spec: str | dict[str, Any],
        allowed_hosts: list[str] | None = None,
        override_base_url: str | None = None,
    ) -> dict[str, Any]:
        clean_id = re.sub(r'[^A-Za-z0-9_.-]+', '-', str(spec_id or '').strip()).strip('-')
        if not clean_id or len(clean_id) > 80:
            raise ValueError('Invalid spec_id')
        doc = _parse_spec_text(spec)
        version_str = str(doc.get('openapi') or doc.get('swagger') or '')
        if not version_str.startswith(('3.0', '3.1')):
            raise ValueError(f'Only OpenAPI 3.0/3.1 specs are supported (got {version_str!r})')

        servers = doc.get('servers') or []
        raw_base = override_base_url or (servers[0].get('url') if servers and isinstance(servers[0], dict) else '')
        parsed_base = _validate_server_url(raw_base, allowed_hosts=allowed_hosts)
        base_url = raw_base.rstrip('/')
        host_allow = sorted({parsed_base.hostname.casefold(), *[h.casefold() for h in (allowed_hosts or [])]})

        paths = doc.get('paths') or {}
        if not isinstance(paths, dict):
            raise ValueError('OpenAPI paths must be an object')

        candidates: list[dict[str, Any]] = []
        for path_tmpl, path_item in paths.items():
            if not isinstance(path_item, dict):
                continue
            for method, op_obj in path_item.items():
                m_low = str(method).lower()
                if m_low not in SUPPORTED_METHODS or not isinstance(op_obj, dict):
                    continue
                resolved_op = _resolve_internal_refs(op_obj, doc)
                op_id = str(resolved_op.get('operationId') or f'{m_low}_{re.sub(r"[^A-Za-z0-9]+", "_", path_tmpl).strip("_")}')
                props: dict[str, Any] = {}
                required: list[str] = []
                for p in resolved_op.get('parameters') or []:
                    if isinstance(p, dict) and p.get('name'):
                        pname = str(p['name'])
                        props[pname] = p.get('schema') if isinstance(p.get('schema'), dict) else {'type': 'string'}
                        if p.get('required'):
                            required.append(pname)
                req_body = resolved_op.get('requestBody') or {}
                if isinstance(req_body, dict):
                    json_schema = ((req_body.get('content') or {}).get('application/json') or {}).get('schema')
                    if isinstance(json_schema, dict):
                        props['body'] = json_schema
                        if req_body.get('required'):
                            required.append('body')
                in_schema = {'type': 'object', 'properties': props, 'required': sorted(set(required))}
                responses = resolved_op.get('responses') or {}
                ok_resp = responses.get('200') or responses.get('201') or {}
                out_schema = (((ok_resp.get('content') or {}).get('application/json') or {}).get('schema') or {}) if isinstance(ok_resp, dict) else {}
                s_sha = compute_schema_sha256(in_schema, out_schema)
                candidates.append({
                    'operation_id': op_id,
                    'method': m_low,
                    'path_template': str(path_tmpl),
                    'summary': str(resolved_op.get('summary') or op_id),
                    'input_schema': in_schema,
                    'output_schema': out_schema if isinstance(out_schema, dict) else {},
                    'schema_sha256': s_sha,
                })

        info = doc.get('info') or {}
        title = str(info.get('title') or clean_id)
        api_version = str(info.get('version') or '1.0.0')
        spec_sha = hashlib.sha256(json.dumps(doc, sort_keys=True, default=str).encode('utf-8')).hexdigest()
        now = time.time()
        invalidated_ops: list[str] = []
        pending_caps: list[dict[str, Any]] = []
        revoke_ids: list[str] = []

        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_openapi_specs (spec_id, title, version, base_url, allowed_hosts_json, spec_sha256, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(spec_id) DO UPDATE SET
                       title=excluded.title,
                       version=excluded.version,
                       base_url=excluded.base_url,
                       allowed_hosts_json=excluded.allowed_hosts_json,
                       spec_sha256=excluded.spec_sha256,
                       updated_at=excluded.updated_at''',
                (clean_id, title, api_version, base_url, json.dumps(host_allow), spec_sha, now),
            )
            for c in candidates:
                prev = self._db.execute(
                    'SELECT schema_sha256, enabled FROM uc_openapi_operations WHERE spec_id=? AND operation_id=?',
                    (clean_id, c['operation_id']),
                ).fetchone()
                if prev is not None and prev['schema_sha256'] != c['schema_sha256']:
                    # Schema change invalidates prior enablement and registry grants!
                    invalidated_ops.append(c['operation_id'])
                    enabled = 0
                    revoke_ids.append(f'openapi:{clean_id}:{c["operation_id"]}')
                elif prev is not None:
                    enabled = int(prev['enabled'])
                else:
                    # Newly imported operations ALWAYS start disabled.
                    enabled = 0
                self._db.execute(
                    '''INSERT INTO uc_openapi_operations (
                           spec_id, operation_id, method, path_template, summary,
                           input_schema_json, output_schema_json, schema_sha256, enabled, read_only, approved_scopes_json
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]')
                       ON CONFLICT(spec_id, operation_id) DO UPDATE SET
                           method=excluded.method,
                           path_template=excluded.path_template,
                           summary=excluded.summary,
                           input_schema_json=excluded.input_schema_json,
                           output_schema_json=excluded.output_schema_json,
                           schema_sha256=excluded.schema_sha256,
                           enabled=excluded.enabled''',
                    (
                        clean_id, c['operation_id'], c['method'], c['path_template'], c['summary'],
                        json.dumps(c['input_schema']), json.dumps(c['output_schema']), c['schema_sha256'],
                        enabled, 1 if c['method'] == 'get' else 0,
                    ),
                )
                pending_caps.append({
                    'capability_id': f'openapi:{clean_id}:{c["operation_id"]}',
                    'version': api_version,
                    'entity_kind': 'tool',
                    'provider_id': f'openapi:{clean_id}',
                    'connection_id': f'openapi:{clean_id}',
                    'category': 'automation',
                    'title': f'{title} · {c["operation_id"]}',
                    'description': c['summary'],
                    'input_modalities': ['structured'],
                    'output_modalities': ['structured'],
                    'input_schema': c['input_schema'],
                    'output_schema': c['output_schema'],
                    'schema_sha256': c['schema_sha256'],
                    'transport': 'rest_openapi',
                    'auth_mode': 'bearer_vault',
                    'permissions': [f'openapi:{clean_id}:{c["operation_id"]}'],
                    'supports_streaming': False,
                    'supports_cancellation': True,
                    'compatibility': {'allowed_hosts': host_allow, 'method': c['method'], 'path_template': c['path_template'], 'enabled': bool(enabled)},
                    'health_status': 'connected' if enabled else 'needs_config',
                    'provenance': f'openapi:{clean_id}',
                    'license': 'external_api',
                    'verification_criteria': 'explicit_enable_required',
                    'native_vs_tool': 'tool_adapter',
                    'paused': not bool(enabled),
                })

        for cap_id in revoke_ids:
            self.registry.revoke_authorization(cap_id, reason='openapi_schema_changed')
        for cap_dict in pending_caps:
            self.registry.register_capability(cap_dict)

        return {
            'spec_id': clean_id,
            'title': title,
            'version': api_version,
            'base_url': base_url,
            'allowed_hosts': host_allow,
            'operations_discovered': len(candidates),
            'operations_enabled_by_default': 0,
            'invalidated_operations': invalidated_ops,
        }

    def enable_operation(
        self,
        spec_id: str,
        operation_id: str,
        *,
        approved_scopes: list[str] | None = None,
        read_only: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute(
                'SELECT * FROM uc_openapi_operations WHERE spec_id=? AND operation_id=?',
                (spec_id, operation_id),
            ).fetchone()
            if not row:
                raise KeyError(f'Unknown OpenAPI operation: {spec_id}.{operation_id}')
            ro = int(row['read_only']) if read_only is None else (1 if read_only else 0)
            scopes = sorted(set(approved_scopes or [f'openapi:{spec_id}:{operation_id}']))
            self._db.execute(
                'UPDATE uc_openapi_operations SET enabled=1, read_only=?, approved_scopes_json=? WHERE spec_id=? AND operation_id=?',
                (ro, json.dumps(scopes), spec_id, operation_id),
            )
        cap_id = f'openapi:{spec_id}:{operation_id}'
        self.registry.set_paused(cap_id, False)
        self.registry.authorize_capability(cap_id, scopes=scopes)
        return {'spec_id': spec_id, 'operation_id': operation_id, 'enabled': True, 'read_only': bool(ro), 'scopes': scopes}

    def invoke(
        self,
        spec_id: str,
        operation_id: str,
        params: dict[str, Any] | None = None,
        *,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        transport: Callable[[str, str, dict[str, Any] | None, dict[str, str]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            spec = self._db.execute('SELECT * FROM uc_openapi_specs WHERE spec_id=?', (spec_id,)).fetchone()
            op = self._db.execute(
                'SELECT * FROM uc_openapi_operations WHERE spec_id=? AND operation_id=?',
                (spec_id, operation_id),
            ).fetchone()
        if not spec or not op:
            raise KeyError(f'Unknown OpenAPI operation: {spec_id}.{operation_id}')
        if not op['enabled']:
            raise PermissionError(f'OpenAPI operation {spec_id}.{operation_id} is not enabled')
        cap_id = f'openapi:{spec_id}:{operation_id}'
        auth = self.registry.check_authorization(cap_id, required_scopes=json.loads(op['approved_scopes_json']))
        if not auth['authorized']:
            raise PermissionError(f'OpenAPI operation {cap_id} authorization failed: {auth["reason"]}')

        data = dict(params or {})
        path_tmpl = str(op['path_template'])
        for k, v in list(data.items()):
            token = '{' + k + '}'
            if token in path_tmpl:
                path_tmpl = path_tmpl.replace(token, urllib.parse.quote(str(v), safe=''))
                data.pop(k, None)
        body = data.pop('body', None)
        url = f"{spec['base_url'].rstrip('/')}{path_tmpl}"
        if data:
            url = f"{url}?{urllib.parse.urlencode(data)}"
        allowed_hosts = json.loads(spec['allowed_hosts_json'])
        _validate_server_url(url, allowed_hosts=allowed_hosts)
        method = str(op['method']).upper()
        req_headers = {'Accept': 'application/json', 'User-Agent': 'AXX-OpenAPI-Adapter/1.0', **(headers or {})}

        if transport is not None:
            return transport(method, url, body, req_headers)

        encoded_body = None
        if body is not None:
            encoded_body = json.dumps(body).encode('utf-8')
            req_headers['Content-Type'] = 'application/json'
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        req = urllib.request.Request(url, data=encoded_body, headers=req_headers, method=method)
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(1024 * 1024)
            return {
                'status': int(getattr(resp, 'status', 200)),
                'data': json.loads(raw.decode('utf-8', errors='replace')) if raw.strip() else {},
            }

    def list_specs(self) -> list[dict[str, Any]]:
        with self._lock:
            specs = self._db.execute('SELECT * FROM uc_openapi_specs ORDER BY spec_id').fetchall()
            out: list[dict[str, Any]] = []
            for s in specs:
                ops = self._db.execute(
                    'SELECT operation_id, method, path_template, summary, enabled, read_only, schema_sha256 FROM uc_openapi_operations WHERE spec_id=? ORDER BY operation_id',
                    (s['spec_id'],),
                ).fetchall()
                out.append({
                    'spec_id': s['spec_id'],
                    'title': s['title'],
                    'version': s['version'],
                    'base_url': s['base_url'],
                    'allowed_hosts': json.loads(s['allowed_hosts_json']),
                    'operations': [
                        {
                            'operation_id': o['operation_id'],
                            'method': o['method'],
                            'path_template': o['path_template'],
                            'summary': o['summary'],
                            'enabled': bool(o['enabled']),
                            'read_only': bool(o['read_only']),
                            'status': 'enabled' if o['enabled'] else 'blocked',
                            'schema_sha256': o['schema_sha256'],
                        }
                        for o in ops
                    ],
                })
            return out
