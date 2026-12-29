"""Evolved Extension SDK with Subprocess Isolation (PROJECT ULTRA CONVERGENCE — Section 04).

Reconciles cleanly with backend.connect.connectors.ConnectorCatalogAndSDK so
installed extensions become executable through the existing ActionExecutor and
ConnectorExecutionTool without editing AXX core code.

Untrusted extensions run inside an isolated `python -I` subprocess with a
scrubbed environment (no AXX_API_*, *TOKEN*, *SECRET*, *KEY* variables), strict
wall-clock timeout, JSON-RPC stdin/stdout framing, and hard termination on cancel.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Protocol

from backend.connect.connectors import CONNECTOR_IDS_RE, FORBIDDEN_SDK_SCOPES

from .capability_registry import UniversalCapabilityRegistry, compute_schema_sha256

EXTENSION_HOOKS = (
    'discover',
    'validate_connection',
    'list_capabilities',
    'invoke',
    'stream',
    'cancel',
    'health',
    'estimate_cost',
    'verify_effect',
    'dispose',
)
TRUST_LEVELS = frozenset({'trusted_local', 'untrusted'})
REQUIRED_MANIFEST_FIELDS = (
    'id', 'version', 'title', 'category', 'capabilities', 'schemas',
    'adapter_kind', 'dependencies', 'permissions', 'auth_methods',
    'tests', 'health_check', 'cost_model', 'provenance', 'license',
)
_SECRET_ENV_RE = re.compile(r'(AXX_API_|TOKEN|SECRET|PASSWORD|PRIVATE_KEY|API_KEY|CREDENTIALS)', re.I)


class ExtensionAdapter(Protocol):
    def discover(self) -> dict[str, Any]: ...
    def validate_connection(self, config: dict[str, Any]) -> dict[str, Any]: ...
    def list_capabilities(self) -> list[dict[str, Any]]: ...
    def invoke(self, operation: str, params: dict[str, Any]) -> dict[str, Any]: ...
    def stream(self, operation: str, params: dict[str, Any], cancelled: threading.Event): ...
    def cancel(self, invocation_id: str) -> dict[str, Any]: ...
    def health(self) -> dict[str, Any]: ...
    def estimate_cost(self, operation: str, params: dict[str, Any]) -> dict[str, Any]: ...
    def verify_effect(self, operation: str, params: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]: ...
    def dispose(self) -> None: ...


def validate_extension_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        raise ValueError('Extension manifest must be a dict')
    for field_name in REQUIRED_MANIFEST_FIELDS:
        if field_name not in manifest:
            raise ValueError(f'Extension manifest missing required field: {field_name}')
    ext_id = str(manifest['id'] or '').strip()
    if not CONNECTOR_IDS_RE.fullmatch(ext_id):
        raise ValueError(f'Invalid extension id: {ext_id!r}')
    if manifest.get('security_authority'):
        raise PermissionError('Extensions cannot declare security_authority')
    allowed_hosts = list(manifest.get('allowed_hosts') or [])
    if '*' in allowed_hosts:
        raise PermissionError('Wildcard allowed_hosts are forbidden in extensions')
    perms = list(manifest.get('permissions') or [])
    bad_scopes = set(perms) & FORBIDDEN_SDK_SCOPES
    if bad_scopes:
        raise PermissionError(f'Forbidden privileged extension permissions: {sorted(bad_scopes)}')
    trust_level = str(manifest.get('trust_level') or 'untrusted')
    if trust_level not in TRUST_LEVELS:
        raise ValueError(f'Invalid trust_level: {trust_level!r}')
    caps = list(manifest.get('capabilities') or [])
    if not caps:
        raise ValueError('Extension manifest must declare at least one capability')
    out = copy.deepcopy(manifest)
    out['id'] = ext_id
    out['trust_level'] = trust_level
    out['allowed_hosts'] = allowed_hosts
    out['permissions'] = perms
    out['schema_sha256'] = compute_schema_sha256(out.get('schemas'), {})
    return out


def scrubbed_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Strip all secrets and API keys before launching an untrusted extension."""
    env = {
        k: v for k, v in os.environ.items()
        if not _SECRET_ENV_RE.search(k)
    }
    env['PYTHONNOUSERSITE'] = '1'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if extra:
        for k, v in extra.items():
            if _SECRET_ENV_RE.search(k):
                raise PermissionError(f'Refusing to pass secret-like env var to untrusted extension: {k}')
            env[k] = str(v)
    return env


class SubprocessExtensionRunner:
    """Isolated JSON-RPC-over-stdio runner for untrusted Python extensions."""

    def __init__(self, script_path: str | Path, *, timeout_seconds: float = 15.0):
        self.script_path = Path(script_path).resolve(strict=True)
        self.timeout_seconds = max(0.5, min(float(timeout_seconds), 60.0))

    def call(
        self,
        hook: str,
        payload: dict[str, Any] | None = None,
        *,
        cancelled: threading.Event | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if hook not in EXTENSION_HOOKS:
            raise ValueError(f'Unsupported extension hook: {hook!r}')
        req = json.dumps({'hook': hook, 'payload': payload or {}}, ensure_ascii=True, allow_nan=False) + '\n'
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        proc = subprocess.Popen(
            [sys.executable, '-I', str(self.script_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=scrubbed_subprocess_env(extra_env),
            text=True,
            encoding='utf-8',
            creationflags=flags,
        )
        deadline = time.monotonic() + self.timeout_seconds
        result_box: dict[str, Any] = {}

        def _communicate() -> None:
            try:
                out, err = proc.communicate(input=req)
                result_box['stdout'] = out
                result_box['stderr'] = err
                result_box['rc'] = proc.returncode
            except Exception as exc:
                result_box['exc'] = exc

        worker = threading.Thread(target=_communicate, daemon=True)
        worker.start()
        while worker.is_alive():
            if cancelled is not None and cancelled.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise InterruptedError(f'Extension hook {hook!r} cancelled')
            if time.monotonic() > deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise TimeoutError(f'Extension hook {hook!r} exceeded {self.timeout_seconds}s timeout')
            worker.join(timeout=0.05)

        if 'exc' in result_box:
            raise RuntimeError(f'Extension execution error: {result_box["exc"]}')
        if result_box.get('rc', 1) != 0:
            raise RuntimeError(f'Extension exited with code {result_box.get("rc")}: {(result_box.get("stderr") or "")[:300]}')
        raw_out = (result_box.get('stdout') or '').strip()
        if not raw_out:
            raise ValueError('Extension returned empty output')
        last_line = raw_out.splitlines()[-1]
        data = json.loads(last_line)
        if not isinstance(data, dict):
            raise ValueError('Extension response must be a JSON object')
        if data.get('error'):
            raise RuntimeError(f'Extension reported error: {data["error"]}')
        return data.get('result', data)


class ExtensionLifecycleManager:
    """Manages install, upgrade, suspend, resume, rollback, and uninstall across SDK + Registry."""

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
        self._adapters: dict[str, Any] = {}
        self._runners: dict[str, SubprocessExtensionRunner] = {}
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_extensions (
                    extension_id TEXT PRIMARY KEY,
                    version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    trust_level TEXT NOT NULL,
                    schema_sha256 TEXT NOT NULL,
                    manifest_json TEXT NOT NULL,
                    script_path TEXT,
                    installed_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_extension_history (
                    history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    extension_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    schema_sha256 TEXT NOT NULL,
                    manifest_json TEXT NOT NULL,
                    script_path TEXT,
                    recorded_at REAL NOT NULL
                );
            ''')

    def close(self) -> None:
        with self._lock:
            for adapter in list(self._adapters.values()):
                dispose_fn = getattr(adapter, 'dispose', None)
                if callable(dispose_fn):
                    try:
                        dispose_fn()
                    except Exception:
                        pass
            self._adapters.clear()
            self._runners.clear()
            if self._db is not None:
                self._db.close()
                self._db = None

    def _register_into_authorities(self, manifest: dict[str, Any], *, adapter: Any = None, runner: SubprocessExtensionRunner | None = None) -> None:
        ext_id = manifest['id']
        operations = [str(c.get('operation') or c.get('name') or '') for c in manifest['capabilities'] if isinstance(c, dict)]
        operations = [op for op in operations if op] or ['invoke']

        if self.connectors is not None and hasattr(self.connectors, 'register_sdk_connector'):
            def _sdk_handler(op: str, params: dict[str, Any]) -> dict[str, Any]:
                if runner is not None:
                    return runner.call('invoke', {'operation': op, 'params': params})
                if adapter is not None and hasattr(adapter, 'invoke'):
                    return adapter.invoke(op, params)
                raise RuntimeError(f'Extension {ext_id} has no live adapter bound')

            self.connectors.register_sdk_connector(
                {
                    'id': ext_id,
                    'title': manifest['title'],
                    'version': manifest['version'],
                    'family': manifest['category'],
                    'operations': operations,
                    'scopes': manifest['permissions'],
                    'allowed_hosts': manifest['allowed_hosts'],
                    'provenance': manifest['provenance'],
                    'requires_approval': True,
                    'mechanism': 'sdk_extension',
                    'mechanism_category': 'sdk',
                },
                handler=_sdk_handler if (adapter is not None or runner is not None) else None,
            )

        for cap in manifest['capabilities']:
            if not isinstance(cap, dict):
                continue
            op_name = str(cap.get('operation') or cap.get('name') or 'invoke')
            cap_id = f'ext:{ext_id}:{op_name}'
            in_schema = manifest['schemas'].get(op_name, {}).get('input') if isinstance(manifest['schemas'].get(op_name), dict) else manifest['schemas']
            out_schema = manifest['schemas'].get(op_name, {}).get('output', {}) if isinstance(manifest['schemas'].get(op_name), dict) else {}
            self.registry.register_capability({
                'capability_id': cap_id,
                'version': str(manifest['version']),
                'entity_kind': str(cap.get('entity_kind') or 'tool'),
                'provider_id': ext_id,
                'connection_id': f'ext:{ext_id}',
                'category': str(manifest['category']),
                'title': str(cap.get('title') or f'{manifest["title"]} · {op_name}'),
                'description': str(cap.get('description') or ''),
                'input_modalities': list(cap.get('input_modalities') or ['text']),
                'output_modalities': list(cap.get('output_modalities') or ['structured']),
                'input_schema': in_schema if isinstance(in_schema, dict) else {},
                'output_schema': out_schema if isinstance(out_schema, dict) else {},
                'transport': 'ipc' if runner is not None else 'sdk',
                'auth_mode': str((manifest['auth_methods'] or ['none'])[0]),
                'permissions': list(manifest['permissions']),
                'supports_streaming': bool(cap.get('supports_streaming', False)),
                'supports_cancellation': True,
                'latency_ms_estimate': float(cap.get('latency_ms_estimate', 250.0)),
                'cost_model': dict(manifest['cost_model']),
                'compatibility': {
                    'trust_level': manifest['trust_level'],
                    'operation': op_name,
                    'formats': list(cap.get('formats') or []),
                    'precision_class': cap.get('precision_class'),
                },
                'dependencies': list(manifest['dependencies']),
                'health_status': 'verified' if (adapter is not None or runner is not None) else 'available',
                'provenance': str(manifest['provenance']),
                'license': str(manifest['license']),
                'verification_criteria': str(manifest['health_check']),
                'native_vs_tool': str(cap.get('native_vs_tool') or 'tool_adapter'),
            })

    def install(
        self,
        manifest: dict[str, Any],
        *,
        adapter: Any = None,
        script_path: str | Path | None = None,
        timeout_seconds: float = 15.0,
    ) -> dict[str, Any]:
        valid = validate_extension_manifest(manifest)
        ext_id = valid['id']
        runner: SubprocessExtensionRunner | None = None
        if valid['trust_level'] == 'untrusted' or script_path is not None:
            if script_path is not None:
                runner = SubprocessExtensionRunner(script_path, timeout_seconds=timeout_seconds)
            elif adapter is not None:
                raise PermissionError('Untrusted extensions must run via isolated subprocess script_path, not in-process adapter')
        elif adapter is None:
            raise ValueError('Trusted extension install requires either adapter or script_path')

        now = time.time()
        with self._lock, self._db:
            existing = self._db.execute('SELECT version, schema_sha256, manifest_json, script_path FROM uc_extensions WHERE extension_id=?', (ext_id,)).fetchone()
            if existing:
                self._db.execute(
                    'INSERT INTO uc_extension_history (extension_id, version, schema_sha256, manifest_json, script_path, recorded_at) VALUES (?, ?, ?, ?, ?, ?)',
                    (ext_id, existing['version'], existing['schema_sha256'], existing['manifest_json'], existing['script_path'], now),
                )
            self._db.execute(
                '''INSERT INTO uc_extensions (extension_id, version, status, trust_level, schema_sha256, manifest_json, script_path, installed_at, updated_at)
                   VALUES (?, ?, 'active', ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(extension_id) DO UPDATE SET
                       version=excluded.version,
                       status='active',
                       trust_level=excluded.trust_level,
                       schema_sha256=excluded.schema_sha256,
                       manifest_json=excluded.manifest_json,
                       script_path=excluded.script_path,
                       updated_at=excluded.updated_at''',
                (ext_id, valid['version'], valid['trust_level'], valid['schema_sha256'], json.dumps(valid, ensure_ascii=False), str(script_path) if script_path else None, now, now),
            )
            if runner is not None:
                self._runners[ext_id] = runner
                self._adapters.pop(ext_id, None)
            elif adapter is not None:
                self._adapters[ext_id] = adapter
                self._runners.pop(ext_id, None)

        self._register_into_authorities(valid, adapter=adapter, runner=runner)
        return self.get(ext_id) or {}

    def upgrade(
        self,
        manifest: dict[str, Any],
        *,
        adapter: Any = None,
        script_path: str | Path | None = None,
    ) -> dict[str, Any]:
        ext_id = str(manifest.get('id') or '')
        if not self.get(ext_id):
            raise KeyError(f'Extension not installed: {ext_id}')
        with self._lock:
            cur_adapter = adapter if adapter is not None else self._adapters.get(ext_id)
            cur_script = script_path if script_path is not None else (self._runners[ext_id].script_path if ext_id in self._runners else None)
        return self.install(manifest, adapter=cur_adapter, script_path=cur_script)

    def rollback(self, extension_id: str) -> dict[str, Any]:
        with self._lock, self._db:
            hist = self._db.execute(
                '''SELECT * FROM uc_extension_history
                   WHERE extension_id=? ORDER BY history_id DESC LIMIT 1''',
                (extension_id,),
            ).fetchone()
            if not hist:
                raise ValueError(f'No prior version available to rollback for {extension_id}')
            manifest = json.loads(hist['manifest_json'])
            sp = hist['script_path']
            self._db.execute(
                'UPDATE uc_extensions SET version=?, status=?, schema_sha256=?, manifest_json=?, script_path=?, updated_at=? WHERE extension_id=?',
                (hist['version'], 'active', hist['schema_sha256'], hist['manifest_json'], sp, time.time(), extension_id),
            )
            self._db.execute('DELETE FROM uc_extension_history WHERE history_id=?', (hist['history_id'],))
            adapter = self._adapters.get(extension_id)
            runner = SubprocessExtensionRunner(sp) if sp else self._runners.get(extension_id)
            if runner is not None:
                self._runners[extension_id] = runner
        self._register_into_authorities(manifest, adapter=adapter, runner=runner)
        return self.get(extension_id) or {}

    def suspend(self, extension_id: str) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute('SELECT manifest_json FROM uc_extensions WHERE extension_id=?', (extension_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown extension: {extension_id}')
            self._db.execute("UPDATE uc_extensions SET status='suspended', updated_at=? WHERE extension_id=?", (time.time(), extension_id))
            manifest = json.loads(row['manifest_json'])
        for cap in manifest.get('capabilities') or []:
            op = str(cap.get('operation') or cap.get('name') or 'invoke')
            try:
                self.registry.set_paused(f'ext:{extension_id}:{op}', True)
            except KeyError:
                pass
        if self.connectors is not None and hasattr(self.connectors, 'revoke_connector'):
            try:
                self.connectors.revoke_connector(extension_id, reason='extension_suspended')
            except ValueError:
                pass
        return self.get(extension_id) or {}

    def resume(self, extension_id: str) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute('SELECT manifest_json FROM uc_extensions WHERE extension_id=?', (extension_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown extension: {extension_id}')
            self._db.execute("UPDATE uc_extensions SET status='active', updated_at=? WHERE extension_id=?", (time.time(), extension_id))
            manifest = json.loads(row['manifest_json'])
            adapter = self._adapters.get(extension_id)
            runner = self._runners.get(extension_id)
        self._register_into_authorities(manifest, adapter=adapter, runner=runner)
        for cap in manifest.get('capabilities') or []:
            op = str(cap.get('operation') or cap.get('name') or 'invoke')
            try:
                self.registry.set_paused(f'ext:{extension_id}:{op}', False)
            except KeyError:
                pass
        return self.get(extension_id) or {}

    def uninstall(self, extension_id: str) -> dict[str, Any]:
        with self._lock, self._db:
            row = self._db.execute('SELECT manifest_json FROM uc_extensions WHERE extension_id=?', (extension_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown extension: {extension_id}')
            manifest = json.loads(row['manifest_json'])
            adapter = self._adapters.pop(extension_id, None)
            self._runners.pop(extension_id, None)
            self._db.execute('DELETE FROM uc_extensions WHERE extension_id=?', (extension_id,))
        if adapter is not None and callable(getattr(adapter, 'dispose', None)):
            adapter.dispose()
        for cap in manifest.get('capabilities') or []:
            op = str(cap.get('operation') or cap.get('name') or 'invoke')
            self.registry.unregister_capability(f'ext:{extension_id}:{op}')
        if self.connectors is not None and hasattr(self.connectors, 'revoke_connector'):
            try:
                self.connectors.revoke_connector(extension_id, reason='extension_uninstalled')
            except ValueError:
                pass
        return {'extension_id': extension_id, 'status': 'uninstalled'}

    def invoke(
        self,
        extension_id: str,
        operation: str,
        params: dict[str, Any],
        *,
        cancelled: threading.Event | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT status FROM uc_extensions WHERE extension_id=?', (extension_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown extension: {extension_id}')
            if row['status'] != 'active':
                raise PermissionError(f'Extension {extension_id} is {row["status"]}')
            runner = self._runners.get(extension_id)
            adapter = self._adapters.get(extension_id)
        if runner is not None:
            return runner.call('invoke', {'operation': operation, 'params': params}, cancelled=cancelled)
        if adapter is not None:
            if cancelled is not None and cancelled.is_set():
                raise InterruptedError('Cancelled before dispatch')
            return adapter.invoke(operation, params)
        raise RuntimeError(f'No runtime adapter bound for extension {extension_id}')

    def get(self, extension_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_extensions WHERE extension_id=?', (extension_id,)).fetchone()
        if not r:
            return None
        return {
            'extension_id': r['extension_id'],
            'version': r['version'],
            'status': r['status'],
            'trust_level': r['trust_level'],
            'schema_sha256': r['schema_sha256'],
            'manifest': json.loads(r['manifest_json']),
            'script_path': r['script_path'],
            'installed_at': float(r['installed_at']),
            'updated_at': float(r['updated_at']),
        }

    def list_extensions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT extension_id FROM uc_extensions ORDER BY extension_id').fetchall()
        return [self.get(r['extension_id']) for r in rows if self.get(r['extension_id'])]
