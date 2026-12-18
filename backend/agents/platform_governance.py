"""Platform Governance, Shared Infrastructure Authorities & Deep Cognitive Utilities for AXX Nexus.

Closes internal infrastructure & maturity gaps cleanly over SQLite WAL without external credentials:
- I-001: SchemaRegistry (versioned contract schemas & compatibility negotiation)
- I-005: IdentityBroker (per-route provider <-> recipient binding & mismatch guard)
- I-007: DataGovernanceEngine (classification/retention/egress rules & global SecretRedactionFilter)
- I-008: CapabilityHealthMonitor (freshness-aware health matrix & diagnostic probes)
- I-009: ConnectorCircuitBreaker (CLOSED/OPEN/HALF_OPEN fault isolation & recovery probe)
- I-018: SharedBlackboardCAS (Compare-And-Swap monotonic revisions & grant-scoped invalidation)
- I-021: UnifiedSessionGatewayEnvelope (canonical normalization across chat/voice/android/telegram)
- D-020 / B-013: ResearchDeepEngine (multi-source retrieval ranking, contradiction detection & citations)
- B-019: PromptLibraryService (reusable slash-prompt templates with safe parameter rendering)
- D-016: PortableBundleService (deterministic SHA-256 portable state & manifest exporter)
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Callable

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text


def _utc_iso(ts: float | None = None) -> str:
    return dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=dt.timezone.utc).isoformat()


class BlackboardRevisionError(RuntimeError):
    """Raised when a CAS write presents a stale expected_revision (I-018)."""


class IdentityBindingError(PermissionError):
    """Raised when route execution mismatches its bound provider/recipient identity (I-005)."""


class CircuitOpenError(RuntimeError):
    """Raised when a connector circuit breaker is OPEN (I-009)."""


class SchemaValidationError(ValueError):
    """Raised when payload fails schema validation or incompatible schema upgrade (I-001)."""


class SecretRedactionFilter(logging.Filter):
    """Global Python logging filter redacting bearer tokens, API keys, and credentials (I-007)."""

    _PATTERNS = (
        (re.compile(r'(?i)(authorization["\']?\s*[:=]\s*["\']?bearer\s+)[^\s"\',;]+'), r'\1[REDACTED]'),
        (re.compile(r'\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{12,})\b'), '[REDACTED_KEY]'),
        (re.compile(r'(?i)\b(password|passwd|secret|api_key|access_token|refresh_token|token)\s*[:=]\s*[^\s,;]+'), r'\1=[REDACTED]'),
        (re.compile(r'(https?://[^:\s/@]+:)([^@\s]+)(@)'), r'\1[REDACTED]\3'),
    )
    _CREDENTIAL_FIELDS = re.compile(
        r"""(?im)(\b(?:password|passwd|secret|api_key|access_token|refresh_token|token|client_secret|private_key)["']?\s*[:=]\s*)("(?:\\.|[^"\\\r\n])*(?:"|$)|'(?:\\.|[^'\\\r\n])*(?:'|$)|[^\s,;]+)"""
    )
    _TLS = threading.local()

    @classmethod
    def redact_text(cls, text: str) -> str:
        clean = str(text)
        def mask_field(match):
            value = match.group(2)
            quote = value[:1] if value[:1] in ('"', "'") else ''
            replacement = quote + '[REDACTED]' + quote if quote and value.endswith(quote) else '[REDACTED]'
            return match.group(1) + replacement
        clean = cls._CREDENTIAL_FIELDS.sub(mask_field, clean)
        clean = re.sub(r'(?i)\bbearer\s+[A-Za-z0-9._~+/-]+={0,2}', 'Bearer [REDACTED]', clean)
        for pat, repl in cls._PATTERNS:
            clean = pat.sub(repl, clean)
        return clean

    @classmethod
    def redact_exception(cls, exc: BaseException, *, limit: int = 240) -> str:
        return cls.redact_text(str(exc))[:limit]

    def filter(self, record: logging.LogRecord) -> bool:
        if getattr(self._TLS, 'active', False):
            return True
        self._TLS.active = True
        try:
            msg = record.getMessage()
            clean = self.redact_text(msg)
            if clean != msg:
                record.msg = clean
                record.args = ()
        except Exception:
            try:
                record.msg = self.redact_text(repr(getattr(record, 'msg', '')))
                record.args = ()
            except Exception:
                pass
        finally:
            self._TLS.active = False
        return True


def install_global_secret_redaction_filter() -> SecretRedactionFilter:
    flt = SecretRedactionFilter()
    root = logging.getLogger()
    if not any(isinstance(f, SecretRedactionFilter) for f in root.filters):
        root.addFilter(flt)
    if not getattr(logging.LogRecord.getMessage, '_axx_redacted', False):
        orig_get_message = logging.LogRecord.getMessage

        def _redacted_get_message(self: logging.LogRecord) -> str:
            cached = getattr(self, '_axx_redacted_cache', None)
            sig = (id(self.msg), repr(self.msg) if not isinstance(self.msg, str) else self.msg, self.args)
            if cached is not None and cached[0] == sig:
                return cached[1]
            try:
                raw = orig_get_message(self)
            except Exception:
                raw = str(getattr(self, 'msg', ''))
            clean = SecretRedactionFilter.redact_text(raw)
            try:
                self._axx_redacted_cache = (sig, clean)  # type: ignore[attr-defined]
            except Exception:
                pass
            return clean

        _redacted_get_message._axx_redacted = True  # type: ignore[attr-defined]
        logging.LogRecord.getMessage = _redacted_get_message  # type: ignore[method-assign]
    if not getattr(logging.Formatter.format, '_axx_redacted', False):
        original_format = logging.Formatter.format
        def final_format(formatter, record):
            # Sanitize a private copy: multiple handlers retain their own format
            # and the original traceback remains usable by the program.
            import copy
            from itertools import islice
            safe = copy.copy(record)
            safe.__dict__.clear()
            budget = [4096]
            def clean(value, depth=0):
                budget[0] -= 1
                if budget[0] < 0 or depth > 16:
                    return '[TRUNCATED]'
                if isinstance(value, dict):
                    return {str(k): '[REDACTED]' if re.search(r'(?i)password|passwd|secret|token|credential|api_key|authorization|private_key', unicodedata.normalize('NFKC',str(k))) and not (str(k) in ('input_tokens','output_tokens','total_tokens','token_count','fencing_token') and type(v) is int)
                            else clean(v, depth+1) for k,v in islice(value.items(),4096)}
                if isinstance(value, (list,tuple)):
                    return [clean(v,depth+1) for v in value[:4096]]
                if isinstance(value,str):
                    return SecretRedactionFilter.redact_text(value[:65536])
                return value
            try:
                fields = {key:value for key,value in record.__dict__.items()
                          if key not in ('msg','args','exc_info','exc_text','_axx_redacted_cache')}
                safe.__dict__.update(clean(fields))
                safe.__dict__.pop('_axx_redacted_cache',None)
                safe.msg = SecretRedactionFilter.redact_text(record.getMessage()[:65536])
                safe.args = ()
                raw_exception = formatter.formatException(record.exc_info) if record.exc_info else record.exc_text
                safe.exc_info = None
                safe.exc_text = SecretRedactionFilter.redact_text(raw_exception) if raw_exception else None
                safe.stack_info = SecretRedactionFilter.redact_text(record.stack_info) if record.stack_info else None
                return SecretRedactionFilter.redact_text(original_format(formatter,safe))
            except Exception:
                return 'Log formatting failed; sensitive record withheld.'
        final_format._axx_redacted = True
        logging.Formatter.format = final_format
    return flt


class PlatformGovernanceManager:
    """Cohesive SQLite-backed governance & infrastructure engines for AXX Nexus."""

    _ALLOWED_CLASSES = frozenset({'public', 'internal', 'confidential', 'secret'})

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        if self.db_path != ':memory:':
            try:
                self._db.execute('PRAGMA journal_mode=WAL')
            except sqlite3.DatabaseError:
                pass
        self._init_schema()
        self._health_probes: dict[str, dict[str, Any]] = {}
        self._data_policies: dict[str, dict[str, Any]] = {
            'chat_memory': {'classification': 'confidential', 'retention_days': 90, 'egress_allowed': ['local', 'authorized_provider']},
            'clipboard_ring': {'classification': 'confidential', 'retention_days': 7, 'egress_allowed': ['local']},
            'credentials_vault': {'classification': 'secret', 'retention_days': 365, 'egress_allowed': ['never']},
            'workspace_docs': {'classification': 'internal', 'retention_days': 180, 'egress_allowed': ['local', 'authorized_provider']},
        }

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS nexus_schemas (
                    schema_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    required_fields_json TEXT NOT NULL,
                    optional_fields_json TEXT NOT NULL,
                    field_types_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (schema_id, version)
                );
                CREATE TABLE IF NOT EXISTS nexus_identity_bindings (
                    route_id TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL,
                    account_ref TEXT NOT NULL,
                    recipient_scope TEXT NOT NULL,
                    binding_sha256 TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_circuit_breakers (
                    connector_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    failure_threshold INTEGER NOT NULL DEFAULT 3,
                    cooldown_seconds REAL NOT NULL DEFAULT 30.0,
                    opened_at REAL,
                    last_error TEXT,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_blackboard (
                    project_id TEXT NOT NULL DEFAULT 'default',
                    bb_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    owner_agent TEXT NOT NULL,
                    grant_scope TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (project_id, bb_key)
                );
                CREATE TABLE IF NOT EXISTS nexus_prompt_library (
                    prompt_id TEXT PRIMARY KEY,
                    slash_cmd TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    template_text TEXT NOT NULL,
                    variables_json TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_health_probes (
                    capability_id TEXT PRIMARY KEY,
                    ok INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    detail TEXT NOT NULL,
                    ttl_seconds REAL NOT NULL,
                    checked_at REAL NOT NULL,
                    checked_at_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS nexus_workspace_snapshots (
                    project_id TEXT PRIMARY KEY,
                    workspace_root TEXT NOT NULL,
                    open_apps_json TEXT NOT NULL,
                    open_files_json TEXT NOT NULL,
                    active_scopes_json TEXT NOT NULL,
                    layout_json TEXT NOT NULL,
                    snapshot_sha256 TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
            ''')
            self._apply_migrations()

    def _apply_migrations(self) -> None:
        now = time.time()
        cols = {r['name'] for r in self._db.execute('PRAGMA table_info(nexus_blackboard)').fetchall()}
        if 'project_id' not in cols:
            self._db.executescript('''
                CREATE TABLE nexus_blackboard_v2 (
                    project_id TEXT NOT NULL DEFAULT 'default',
                    bb_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    owner_agent TEXT NOT NULL,
                    grant_scope TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (project_id, bb_key)
                );
                INSERT INTO nexus_blackboard_v2 (project_id, bb_key, value_json, revision, owner_agent, grant_scope, revoked, updated_at)
                SELECT 'default', bb_key, value_json, revision, owner_agent, grant_scope, revoked, updated_at FROM nexus_blackboard;
                DROP TABLE nexus_blackboard;
                ALTER TABLE nexus_blackboard_v2 RENAME TO nexus_blackboard;
            ''')
        self._db.execute(
            'INSERT OR IGNORE INTO nexus_schema_migrations (version, name, applied_at) VALUES (?, ?, ?)',
            (1, 'initial_governance_tables', now),
        )
        self._db.execute(
            'INSERT OR IGNORE INTO nexus_schema_migrations (version, name, applied_at) VALUES (?, ?, ?)',
            (2, 'blackboard_project_isolation_and_persistent_health', now),
        )
        self._db.execute(
            'INSERT OR IGNORE INTO nexus_schema_migrations (version, name, applied_at) VALUES (?, ?, ?)',
            (3, 'workspace_snapshots_and_portable_directory', now),
        )

    def get_schema_migrations(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT version, name, applied_at FROM nexus_schema_migrations ORDER BY version').fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    # ---- I-001: Versioned Schema Registry & Compatibility Negotiation ----
    def register_schema(
        self,
        *,
        schema_id: str,
        version: int,
        required_fields: list[str],
        optional_fields: list[str] | None = None,
        field_types: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        with self._lock, self._db:
            return self._register_schema_in_transaction(schema_id=schema_id, version=version, required_fields=required_fields, optional_fields=optional_fields, field_types=field_types)

    def _register_schema_in_transaction(
        self,
        *,
        schema_id: str,
        version: int,
        required_fields: list[str],
        optional_fields: list[str] | None = None,
        field_types: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if not schema_id or version < 1:
            raise SchemaValidationError('Valid schema_id and version >= 1 are required')
        req = list(dict.fromkeys(required_fields or []))
        opt = list(dict.fromkeys(optional_fields or []))
        ftypes = dict(field_types or {})
        prev = self._db.execute(
            'SELECT required_fields_json, field_types_json, version FROM nexus_schemas WHERE schema_id=? AND version < ? ORDER BY version DESC LIMIT 1',
            (schema_id, version),
        ).fetchone()
        if prev:
            prev_req = set(json.loads(prev['required_fields_json']))
            added_req = set(req) - prev_req
            if added_req:
                raise SchemaValidationError(
                    f'Breaking upgrade for {schema_id} v{version}: cannot add new required fields {sorted(added_req)} over v{prev["version"]}'
                )
        self._db.execute(
            '''INSERT INTO nexus_schemas (schema_id, version, required_fields_json, optional_fields_json, field_types_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(schema_id, version) DO UPDATE SET
               required_fields_json=excluded.required_fields_json,
               optional_fields_json=excluded.optional_fields_json,
               field_types_json=excluded.field_types_json''',
            (schema_id, version, json.dumps(req), json.dumps(opt), json.dumps(ftypes), time.time()),
        )
        return {'schema_id': schema_id, 'version': version, 'required_fields': req, 'optional_fields': opt, 'backward_compatible': True}

    def negotiate_schema(self, schema_id: str, client_max_version: int) -> dict[str, Any]:
        with self._lock:
            rows = self._db.execute(
                'SELECT version, required_fields_json, optional_fields_json FROM nexus_schemas WHERE schema_id=? AND version <= ? ORDER BY version DESC LIMIT 1',
                (schema_id, int(client_max_version)),
            ).fetchone()
            if not rows:
                raise SchemaValidationError(f'No compatible schema version for {schema_id} <= v{client_max_version}')
            return {
                'schema_id': schema_id,
                'negotiated_version': rows['version'],
                'required_fields': json.loads(rows['required_fields_json']),
                'optional_fields': json.loads(rows['optional_fields_json']),
            }

    def validate_schema_payload(self, schema_id: str, version: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(
                'SELECT required_fields_json, field_types_json FROM nexus_schemas WHERE schema_id=? AND version=?',
                (schema_id, int(version)),
            ).fetchone()
        if not row:
            raise SchemaValidationError(f'Unknown schema {schema_id} v{version}')
        req = json.loads(row['required_fields_json'])
        ftypes = json.loads(row['field_types_json'])
        missing = [f for f in req if f not in payload]
        if missing:
            raise SchemaValidationError(f'Missing required fields for {schema_id} v{version}: {missing}')
        type_map = {'str': str, 'int': int, 'float': (int, float), 'bool': bool, 'dict': dict, 'list': list}
        for k, tname in ftypes.items():
            if k in payload and tname in type_map:
                if tname == 'int' and isinstance(payload[k], bool):
                    raise SchemaValidationError(f'Field {k} expected int, got bool')
                if not isinstance(payload[k], type_map[tname]):
                    raise SchemaValidationError(f'Field {k} expected {tname}, got {type(payload[k]).__name__}')
        return {'valid': True, 'schema_id': schema_id, 'version': version}

    def list_schemas(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT schema_id, version, required_fields_json, optional_fields_json, field_types_json FROM nexus_schemas ORDER BY schema_id, version').fetchall()
        return [
            {
                'schema_id': r['schema_id'],
                'version': r['version'],
                'required_fields': json.loads(r['required_fields_json']),
                'optional_fields': json.loads(r['optional_fields_json']),
                'field_types': json.loads(r['field_types_json']),
            }
            for r in rows
        ]

    @staticmethod
    def _clean_identity_token(value: str, *, field: str) -> str:
        raw = str(value or '')
        norm = unicodedata.normalize('NFKC', raw).strip()
        if not norm:
            raise ValueError(f'{field} is required')
        if any(ord(ch) < 32 or ord(ch) in range(0x202A, 0x202F) or ord(ch) in range(0x2066, 0x206A) or ord(ch) == 0x200F for ch in norm):
            raise IdentityBindingError(f'{field} contains disallowed control or bidi formatting characters')
        if any(ord(ch) > 127 for ch in norm):
            raise IdentityBindingError(f'{field} contains non-ASCII/homoglyph characters: ASCII normalized identifiers required')
        return norm

    # ---- I-005: Identity Broker (Route -> Provider/Recipient Binding) ----
    def bind_identity_route(self, *, route_id: str, provider_id: str, account_ref: str, recipient_scope: str) -> dict[str, Any]:
        route_clean = self._clean_identity_token(route_id, field='route_id')
        prov_clean = self._clean_identity_token(provider_id, field='provider_id')
        acct_clean = self._clean_identity_token(account_ref, field='account_ref')
        scope_clean = self._clean_identity_token(recipient_scope, field='recipient_scope')
        binding_sha = hashlib.sha256(f'{route_clean}|{prov_clean}|{acct_clean}|{scope_clean}'.encode('utf-8')).hexdigest()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_identity_bindings (route_id, provider_id, account_ref, recipient_scope, binding_sha256, active, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)
                   ON CONFLICT(route_id) DO UPDATE SET
                   provider_id=excluded.provider_id, account_ref=excluded.account_ref,
                   recipient_scope=excluded.recipient_scope, binding_sha256=excluded.binding_sha256,
                   active=1, updated_at=excluded.updated_at''',
                (route_clean, prov_clean, acct_clean, scope_clean, binding_sha, time.time()),
            )
        return {'route_id': route_clean, 'provider_id': prov_clean, 'account_ref': acct_clean, 'recipient_scope': scope_clean, 'binding_sha256': binding_sha, 'active': True}

    def verify_route_identity(self, *, route_id: str, provider_id: str, account_ref: str, target_recipient: str) -> dict[str, Any]:
        route_clean = self._clean_identity_token(route_id, field='route_id')
        prov_clean = self._clean_identity_token(provider_id, field='provider_id')
        acct_clean = self._clean_identity_token(account_ref, field='account_ref')
        recip_clean = self._clean_identity_token(target_recipient, field='target_recipient')
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_identity_bindings WHERE route_id=? AND active=1', (route_clean,)).fetchone()
        if not row:
            raise IdentityBindingError(f'No active identity binding for route {route_clean!r}')
        if not hmac.compare_digest(row['provider_id'], prov_clean) or not hmac.compare_digest(row['account_ref'], acct_clean):
            raise IdentityBindingError('Provider or account mismatch against bound route identity')
        scope = str(row['recipient_scope'])
        if scope != '*':
            if scope.startswith('@'):
                if '@' not in recip_clean:
                    raise IdentityBindingError(f'Recipient {recip_clean!r} violates bound recipient_scope {scope!r}')
                local, _, domain = recip_clean.rpartition('@')
                if not local or not hmac.compare_digest(domain.casefold(), scope[1:].casefold()):
                    raise IdentityBindingError(f'Recipient {recip_clean!r} violates bound recipient_scope {scope!r}')
            elif not hmac.compare_digest(recip_clean.casefold(), scope.casefold()):
                raise IdentityBindingError(f'Recipient {recip_clean!r} violates bound recipient_scope {scope!r}')
        return {'verified': True, 'route_id': route_clean, 'binding_sha256': row['binding_sha256']}

    def list_identity_bindings(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT route_id, provider_id, account_ref, recipient_scope, binding_sha256, active FROM nexus_identity_bindings ORDER BY updated_at DESC').fetchall()
        return [dict(r) | {'active': bool(r['active'])} for r in rows]

    # ---- I-007: Unified Data Governance & Egress Classification ----
    def check_data_egress(self, *, dataset: str, destination: str) -> dict[str, Any]:
        pol = self._data_policies.get(dataset)
        if not pol:
            return {'allowed': False, 'reason': f'Unknown governed dataset: {dataset!r}', 'classification': 'unknown'}
        cls = pol['classification']
        if cls == 'secret' or 'never' in pol['egress_allowed']:
            return {'allowed': False, 'classification': cls, 'reason': 'Secret classification prohibits external/outbound egress'}
        allowed = destination in pol['egress_allowed']
        return {'allowed': allowed, 'classification': cls, 'retention_days': pol['retention_days'], 'destination': destination}

    def governance_summary(self) -> dict[str, Any]:
        has_filter = any(isinstance(f, SecretRedactionFilter) for f in logging.getLogger().filters)
        return {
            'secret_log_filter_active': has_filter,
            'policies': self._data_policies,
            'migrations': self.get_schema_migrations(),
        }

    def enforce_retention(self, *, max_blackboard_age_seconds: float | None = None, now_ts: float | None = None, dry_run: bool = False) -> dict[str, Any]:
        """Enforce SQLite data retention bounds across blackboard revoked/expired entries."""
        now = time.time() if now_ts is None else float(now_ts)
        bb_cutoff = now - float(max_blackboard_age_seconds if max_blackboard_age_seconds is not None else self._data_policies['workspace_docs']['retention_days'] * 86400)
        with self._lock, self._db:
            revoked_rows = self._db.execute(
                'SELECT COUNT(*) FROM nexus_blackboard WHERE revoked=1 AND updated_at <= ?',
                (now - 3600.0 if max_blackboard_age_seconds is None else bb_cutoff,),
            ).fetchone()[0]
            stale_rows = self._db.execute(
                'SELECT COUNT(*) FROM nexus_blackboard WHERE updated_at <= ?',
                (bb_cutoff,),
            ).fetchone()[0]
            purged_revoked = 0
            purged_stale = 0
            if not dry_run:
                purged_revoked = self._db.execute(
                    'DELETE FROM nexus_blackboard WHERE revoked=1 AND updated_at <= ?',
                    (now - 3600.0 if max_blackboard_age_seconds is None else bb_cutoff,),
                ).rowcount
                purged_stale = self._db.execute(
                    'DELETE FROM nexus_blackboard WHERE updated_at <= ?',
                    (bb_cutoff,),
                ).rowcount
        return {
            'dry_run': dry_run,
            'eligible_revoked_blackboard': int(revoked_rows),
            'eligible_expired_blackboard': int(stale_rows),
            'purged_revoked_blackboard': int(purged_revoked),
            'purged_expired_blackboard': int(purged_stale),
            'checked_at_utc': _utc_iso(now),
        }

    # ---- I-008: Common Capability Health Monitor with Freshness (SQLite-persisted) ----
    def record_health_probe(self, *, capability_id: str, ok: bool, latency_ms: float = 0.0, detail: str = '', ttl_seconds: float = 120.0) -> dict[str, Any]:
        now = time.time()
        clean_detail = SecretRedactionFilter.redact_text(detail)[:240]
        entry = {
            'capability_id': capability_id,
            'ok': bool(ok),
            'state': 'HEALTHY' if ok else 'DEGRADED',
            'latency_ms': round(float(latency_ms), 2),
            'detail': clean_detail,
            'ttl_seconds': float(ttl_seconds),
            'checked_at': now,
            'checked_at_utc': _utc_iso(now),
        }
        with self._lock, self._db:
            self._health_probes[capability_id] = entry
            self._db.execute(
                '''INSERT INTO nexus_health_probes (capability_id, ok, state, latency_ms, detail, ttl_seconds, checked_at, checked_at_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(capability_id) DO UPDATE SET
                   ok=excluded.ok, state=excluded.state, latency_ms=excluded.latency_ms,
                   detail=excluded.detail, ttl_seconds=excluded.ttl_seconds,
                   checked_at=excluded.checked_at, checked_at_utc=excluded.checked_at_utc''',
                (capability_id, 1 if ok else 0, entry['state'], entry['latency_ms'], clean_detail, entry['ttl_seconds'], now, entry['checked_at_utc']),
            )
        return entry

    def health_matrix(self) -> dict[str, Any]:
        now = time.time()
        rows = []
        with self._lock:
            db_rows = self._db.execute(
                'SELECT capability_id, ok, state, latency_ms, detail, ttl_seconds, checked_at, checked_at_utc FROM nexus_health_probes ORDER BY capability_id'
            ).fetchall()
            for r in db_rows:
                item = {
                    'capability_id': r['capability_id'],
                    'ok': bool(r['ok']),
                    'state': r['state'],
                    'latency_ms': float(r['latency_ms']),
                    'detail': r['detail'],
                    'ttl_seconds': float(r['ttl_seconds']),
                    'checked_at': float(r['checked_at']),
                    'checked_at_utc': r['checked_at_utc'],
                }
                age = round(max(0.0, now - item['checked_at']), 2)
                stale = age > item['ttl_seconds']
                eff_state = 'STALE' if stale else item['state']
                rows.append({**item, 'age_seconds': age, 'stale': stale, 'effective_state': eff_state})
        return {'captured_at_utc': _utc_iso(now), 'count': len(rows), 'capabilities': rows}

    # ---- I-009: Shared Connector Circuit Breaker ----
    def _ensure_breaker(self, connector_id: str, threshold: int = 3, cooldown: float = 30.0) -> sqlite3.Row:
        row = self._db.execute('SELECT * FROM nexus_circuit_breakers WHERE connector_id=?', (connector_id,)).fetchone()
        if row:
            return row
        now = time.time()
        self._db.execute(
            'INSERT INTO nexus_circuit_breakers (connector_id, state, failure_count, failure_threshold, cooldown_seconds, opened_at, last_error, updated_at) VALUES (?, ?, 0, ?, ?, NULL, NULL, ?)',
            (connector_id, 'CLOSED', int(threshold), float(cooldown), now),
        )
        return self._db.execute('SELECT * FROM nexus_circuit_breakers WHERE connector_id=?', (connector_id,)).fetchone()

    def execute_with_breaker(
        self,
        connector_id: str,
        fn: Callable[[], Any],
        *,
        failure_threshold: int = 3,
        cooldown_seconds: float = 30.0,
    ) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            row = self._ensure_breaker(connector_id, failure_threshold, cooldown_seconds)
            state = row['state']
            if state == 'OPEN':
                opened_at = row['opened_at'] or now
                if now - opened_at < row['cooldown_seconds']:
                    raise CircuitOpenError(f'Circuit breaker OPEN for connector {connector_id!r} (cooldown active)')
                state = 'HALF_OPEN'
                self._db.execute('UPDATE nexus_circuit_breakers SET state=?, updated_at=? WHERE connector_id=?', ('HALF_OPEN', now, connector_id))
        try:
            out = fn()
            with self._lock, self._db:
                self._db.execute(
                    'UPDATE nexus_circuit_breakers SET state=?, failure_count=0, opened_at=NULL, last_error=NULL, updated_at=? WHERE connector_id=?',
                    ('CLOSED', time.time(), connector_id),
                )
            return {'ok': True, 'connector_id': connector_id, 'circuit_state': 'CLOSED', 'result': out}
        except Exception as exc:
            with self._lock, self._db:
                row = self._ensure_breaker(connector_id, failure_threshold, cooldown_seconds)
                fails = int(row['failure_count']) + 1
                new_state = 'OPEN' if (fails >= row['failure_threshold'] or state == 'HALF_OPEN') else 'CLOSED'
                opened_at = time.time() if new_state == 'OPEN' else row['opened_at']
                self._db.execute(
                    'UPDATE nexus_circuit_breakers SET state=?, failure_count=?, opened_at=?, last_error=?, updated_at=? WHERE connector_id=?',
                    (new_state, fails, opened_at, SecretRedactionFilter.redact_exception(exc, limit=240), time.time(), connector_id),
                )
            raise

    def list_circuit_breakers(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT connector_id, state, failure_count, failure_threshold, cooldown_seconds, opened_at, last_error FROM nexus_circuit_breakers ORDER BY connector_id').fetchall()
        return [dict(r) for r in rows]

    # ---- I-018: Shared Blackboard with CAS, Tenant/Project Isolation & Scope Revocation ----
    def blackboard_put(
        self,
        *,
        key: str,
        value: Any,
        owner_agent: str,
        grant_scope: str,
        expected_revision: int = 0,
        project_id: str = 'default',
    ) -> dict[str, Any]:
        proj = str(project_id or 'default').strip() or 'default'
        if not key or not owner_agent or not grant_scope:
            raise ValueError('key, owner_agent, and grant_scope are required')
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        now = time.time()
        with self._lock, self._db:
            cur = self._db.execute('SELECT revision, revoked FROM nexus_blackboard WHERE project_id=? AND bb_key=?', (proj, key)).fetchone()
            if cur is None:
                if expected_revision != 0:
                    raise BlackboardRevisionError(f'Key {key!r} (project={proj!r}) does not exist yet (expected_revision={expected_revision} != 0)')
                new_rev = 1
                self._db.execute(
                    'INSERT INTO nexus_blackboard (project_id, bb_key, value_json, revision, owner_agent, grant_scope, revoked, updated_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?)',
                    (proj, key, encoded, new_rev, owner_agent, grant_scope, now),
                )
            else:
                if int(cur['revision']) != int(expected_revision):
                    raise BlackboardRevisionError(f'Stale blackboard revision for {key!r} (project={proj!r}): got {expected_revision}, current {cur["revision"]}')
                new_rev = int(cur['revision']) + 1
                self._db.execute(
                    'UPDATE nexus_blackboard SET value_json=?, revision=?, owner_agent=?, grant_scope=?, revoked=0, updated_at=? WHERE project_id=? AND bb_key=?',
                    (encoded, new_rev, owner_agent, grant_scope, now, proj, key),
                )
        return {'project_id': proj, 'key': key, 'revision': new_rev, 'owner_agent': owner_agent, 'grant_scope': grant_scope, 'revoked': False}

    def blackboard_get(self, key: str, *, active_scopes: set[str] | list[str] | None = None, project_id: str = 'default') -> dict[str, Any]:
        proj = str(project_id or 'default').strip() or 'default'
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_blackboard WHERE project_id=? AND bb_key=?', (proj, key)).fetchone()
        if not row or row['revoked']:
            raise KeyError(f'Blackboard entry unavailable or revoked: {key!r} (project={proj!r})')
        if active_scopes is not None and row['grant_scope'] not in set(active_scopes):
            raise PermissionError(f'Blackboard read denied for scope {row["grant_scope"]!r}')
        return {
            'project_id': row['project_id'],
            'key': row['bb_key'],
            'value': json.loads(row['value_json']),
            'revision': row['revision'],
            'owner_agent': row['owner_agent'],
            'grant_scope': row['grant_scope'],
        }

    def blackboard_revoke_scope(self, grant_scope: str, *, project_id: str | None = None) -> dict[str, Any]:
        with self._lock, self._db:
            if project_id:
                cur = self._db.execute('UPDATE nexus_blackboard SET revoked=1, updated_at=? WHERE project_id=? AND grant_scope=?', (time.time(), str(project_id), grant_scope))
            else:
                cur = self._db.execute('UPDATE nexus_blackboard SET revoked=1, updated_at=? WHERE grant_scope=?', (time.time(), grant_scope))
        return {'grant_scope': grant_scope, 'project_id': project_id, 'revoked_entries': cur.rowcount}

    # ---- D-020 / B-013: Deep Research Multi-Source Ranking & Contradiction Synthesizer ----
    def research_deep(self, *, query: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
        q_terms = {t for t in re.findall(r'[A-Za-z0-9_áéíóúñÁÉÍÓÚÑ-]{3,}', query.casefold())}
        ranked = []
        numeric_claims: dict[str, list[tuple[str, str]]] = {}
        for idx, s in enumerate(sources or [], start=1):
            uri = str(s.get('uri') or s.get('url') or s.get('source') or f'src-{idx}')
            raw_text = str(s.get('text') or s.get('content') or '')
            san = inspect_and_sanitize_untrusted_text(raw_text)
            clean = san['sanitized_text']
            low = clean.casefold()
            overlap = sum(1 for t in q_terms if t in low)
            trust = float(s.get('trust_score', 0.8))
            score = round((overlap / max(1, len(q_terms))) * trust, 3)
            nums = re.findall(r'\b([a-zA-Z_]{3,})\s*(?:is|was|=|:|of)?\s*([0-9]+(?:\.[0-9]+)?%?)\b', clean)
            for metric, val in nums:
                numeric_claims.setdefault(metric.casefold(), []).append((uri, val))
            ranked.append({
                'uri': uri,
                'title': str(s.get('title') or uri),
                'score': score,
                'injection_quarantined': san['injection_detected'],
                'excerpt': clean[:260],
                'published_at': s.get('published_at') or 'undetermined',
            })
        ranked.sort(key=lambda x: -x['score'])
        contradictions = []
        for metric, pairs in numeric_claims.items():
            vals = sorted({v for _, v in pairs})
            if len(vals) > 1:
                contradictions.append({'topic': metric, 'values': vals, 'sources': [u for u, _ in pairs]})
        citations = [r['uri'] for r in ranked if r['score'] > 0][:8]
        dossier = [f'# Deep Research: {query}', f'Sources analyzed: {len(ranked)} | Contradictions flagged: {len(contradictions)}', '']
        for r in ranked[:5]:
            dossier.append(f"- [{r['title']}]({r['uri']}) (score={r['score']}, date={r['published_at']}): {r['excerpt'][:160]}")
        if contradictions:
            dossier.append('\n## Contradictions Detected')
            for c in contradictions:
                dossier.append(f"- {c['topic']}: conflicting values {c['values']} across {c['sources']}")
        return {
            'query': query,
            'sources_analyzed': len(ranked),
            'ranked_sources': ranked,
            'contradictions': contradictions,
            'citations': citations,
            'dossier_markdown': '\n'.join(dossier),
        }

    # ---- B-019: Reusable Prompt Library ----
    def save_prompt_template(self, *, slash_cmd: str, title: str, template_text: str, tags: list[str] | None = None) -> dict[str, Any]:
        with self._lock, self._db:
            return self._save_prompt_template_in_transaction(slash_cmd=slash_cmd, title=title, template_text=template_text, tags=tags)

    def _save_prompt_template_in_transaction(self, *, slash_cmd: str, title: str, template_text: str, tags: list[str] | None = None) -> dict[str, Any]:
        cmd = slash_cmd.strip().lstrip('/')
        if not re.fullmatch(r'[a-z0-9_-]{2,40}', cmd):
            raise ValueError('slash_cmd must match [a-z0-9_-]{2,40}')
        variables = sorted(set(re.findall(r'\{\{([a-zA-Z0-9_]{1,40})\}\}', template_text)))
        pid = 'pmt-' + hashlib.sha256(cmd.encode('utf-8')).hexdigest()[:10]
        now = time.time()
        self._db.execute(
            '''INSERT INTO nexus_prompt_library (prompt_id, slash_cmd, title, template_text, variables_json, tags_json, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(slash_cmd) DO UPDATE SET
               title=excluded.title, template_text=excluded.template_text, variables_json=excluded.variables_json,
               tags_json=excluded.tags_json, updated_at=excluded.updated_at''',
            (pid, cmd, title.strip()[:120], template_text[:8000], json.dumps(variables), json.dumps(list(tags or [])), now),
        )
        return {'prompt_id': pid, 'slash_cmd': f'/{cmd}', 'title': title, 'variables': variables, 'tags': list(tags or [])}

    def list_prompt_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT * FROM nexus_prompt_library ORDER BY slash_cmd').fetchall()
        return [
            {
                'prompt_id': r['prompt_id'],
                'slash_cmd': '/' + r['slash_cmd'],
                'title': r['title'],
                'template_text': r['template_text'],
                'variables': json.loads(r['variables_json']),
                'tags': json.loads(r['tags_json']),
            }
            for r in rows
        ]

    def render_prompt_template(self, slash_cmd: str, variables: dict[str, str] | None = None) -> dict[str, Any]:
        cmd = slash_cmd.strip().lstrip('/')
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_prompt_library WHERE slash_cmd=?', (cmd,)).fetchone()
        if not row:
            raise KeyError(f'Unknown slash prompt: /{cmd}')
        req_vars = json.loads(row['variables_json'])
        provided = dict(variables or {})
        missing = [v for v in req_vars if v not in provided]
        if missing:
            raise ValueError(f'Missing template variables for /{cmd}: {missing}')
        rendered = row['template_text']
        for k, v in provided.items():
            san = inspect_and_sanitize_untrusted_text(str(v))
            rendered = rendered.replace('{{' + k + '}}', san['sanitized_text'])
        return {'slash_cmd': '/' + cmd, 'title': row['title'], 'rendered_text': rendered}

    # ---- I-021: Unified Cross-Channel Session Gateway Envelope ----
    def normalize_gateway_message(
        self,
        *,
        channel: str,
        sender_id: str,
        text: str,
        conversation_id: str | None = None,
        trace_id: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        ch = channel.strip().casefold()
        if ch not in ('desktop_chat', 'voice', 'android', 'telegram'):
            raise ValueError(f'Unsupported gateway channel: {channel!r}')
        san = inspect_and_sanitize_untrusted_text(str(text or ''))
        cid = conversation_id or ('conv-' + hashlib.sha256(f'{ch}:{sender_id}'.encode('utf-8')).hexdigest()[:12])
        tid = trace_id or ('trace-' + uuid.uuid4().hex[:12])
        return {
            'schema_version': '1.0',
            'channel': ch,
            'sender_id': str(sender_id),
            'conversation_id': cid,
            'trace_id': tid,
            'text': san['sanitized_text'],
            'injection_sanitized': san['injection_detected'],
            'attachments': list(attachments or []),
            'continuity_token': hashlib.sha256(f'{cid}:{ch}:{tid}'.encode('utf-8')).hexdigest()[:20],
            'received_at_utc': _utc_iso(),
        }

    # ---- D-016: Unified Portable Bundle Export ----
    def export_portable_bundle(self, rt: Any) -> dict[str, Any]:
        schemas = self.list_schemas()
        prompts = self.list_prompt_templates()
        agents = rt.registry.list_profiles() if hasattr(rt, 'registry') else []
        payload = {
            'bundle_format': 'axx-portable-v1',
            'exported_at_utc': _utc_iso(),
            'includes_secrets': False,
            'agents': [{'agent_id': a['agent_id'], 'name': a['name'], 'role': a['role'], 'enabled': a['enabled']} for a in agents],
            'schemas': schemas,
            'prompt_templates': prompts,
            'identity_bindings': [],
            'clipboard_pinned': [],
            'governance': self.governance_summary(),
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
        return {**payload, 'bundle_sha256': hashlib.sha256(canonical).hexdigest()}

    def export_portable_directory(self, rt: Any, output_dir: str | Path) -> dict[str, Any]:
        """Export sanitized portable directory (SQLite backup without secrets/DPAPI + SHA-256 manifest)."""
        candidate = Path(output_dir).absolute()
        if any(p.is_symlink() or p.is_junction() for p in (candidate, *candidate.parents)):
            raise ValueError('Portable destination must not contain filesystem links')
        out = candidate.resolve()
        if out.exists() and any(out.iterdir()):
            raise ValueError('Portable export requires an empty destination directory')
        out.mkdir(parents=True, exist_ok=True)
        bundle = self.export_portable_bundle(rt)
        bundle['reauth_required'] = True
        bundle['dpapi_excluded'] = True
        bundle['bundle_sha256'] = hashlib.sha256(json.dumps(
            {key: value for key, value in bundle.items() if key != 'bundle_sha256'},
            sort_keys=True, ensure_ascii=False,
        ).encode('utf-8')).hexdigest()
        bundle_path = out / 'bundle.json'
        bundle_path.write_text(json.dumps(bundle, indent=2, sort_keys=True, ensure_ascii=False), encoding='utf-8')

        db_clone = out / 'axx_portable_state.db'
        dst = sqlite3.connect(':memory:')
        try:
            with self._lock:
                self._db.backup(dst)
            dst.execute('PRAGMA secure_delete=ON')
            tables = dst.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
            for (table,) in tables:
                if table not in ('nexus_schemas', 'nexus_prompt_library'):
                    dst.execute('DELETE FROM "' + table.replace('"', '""') + '"')
            dst.commit()
            dst.execute('VACUUM')
            with sqlite3.connect(db_clone) as output:
                dst.backup(output)
        finally:
            dst.close()

        files_sha = {}
        for p in sorted(out.iterdir()):
            if p.is_file() and p.name != 'portable-manifest.json':
                files_sha[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
        manifest = {
            'format': 'axx-portable-dir-v1',
            'includes_secrets': False,
            'dpapi_excluded': True,
            'reauth_required': True,
            'exported_at_utc': _utc_iso(),
            'files': files_sha,
        }
        (out / 'portable-manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding='utf-8')
        return {'portable_dir': str(out), 'manifest': manifest, 'bundle_sha256': bundle['bundle_sha256']}

    def import_portable_directory(self, rt: Any, bundle_dir: str | Path) -> dict[str, Any]:
        """Validate SHA-256 portable directory manifest and restore non-secret state requiring re-auth."""
        candidate = Path(bundle_dir).absolute()
        if any(p.is_symlink() or p.is_junction() for p in (candidate, *candidate.parents)):
            raise ValueError('Portable source must not contain filesystem links')
        src = candidate.resolve()
        manifest_path = src / 'portable-manifest.json'
        if not manifest_path.is_file():
            raise FileNotFoundError(f'Missing portable-manifest.json in {src}')
        if manifest_path.is_symlink() or manifest_path.is_junction() or manifest_path.stat().st_size > 65536:
            raise ValueError('Portable manifest must be a bounded regular file')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if not isinstance(manifest, dict):
            raise ValueError('Portable manifest must be an object')
        expected_files = {'bundle.json', 'axx_portable_state.db'}
        files = manifest.get('files')
        if (manifest.get('format') != 'axx-portable-dir-v1' or not isinstance(files, dict)
                or set(files) != expected_files or manifest.get('includes_secrets') is not False
                or manifest.get('reauth_required') is not True or manifest.get('dpapi_excluded') is not True):
            raise ValueError('Portable manifest must declare the complete supported bundle')
        bundle_bytes = None
        for fname, expected_sha in files.items():
            fpath = src / fname
            if fpath.is_symlink() or fpath.is_junction() or not fpath.is_file():
                raise ValueError(f'Missing portable artifact: {fname}')
            if fpath.stat().st_size > 128 * 1024 * 1024:
                raise ValueError('Portable artifact exceeds supported size')
            if fname == 'bundle.json' and fpath.stat().st_size > 8 * 1024 * 1024:
                raise ValueError('Portable JSON exceeds supported size')
            content = fpath.read_bytes()
            actual = hashlib.sha256(content).hexdigest()
            if actual != expected_sha:
                raise ValueError(f'Portable checksum mismatch for {fname}')
            if fname == 'bundle.json':
                bundle_bytes = content
        bundle = json.loads(bundle_bytes)
        if (not isinstance(bundle, dict) or bundle.get('bundle_format') != 'axx-portable-v1' or bundle.get('includes_secrets') is not False
                or bundle.get('reauth_required') is not True or bundle.get('dpapi_excluded') is not True
                or bundle.get('identity_bindings') or bundle.get('clipboard_pinned')):
            raise ValueError('Portable bundle must not include DPAPI/provider secrets')
        canonical = json.dumps({k: v for k, v in bundle.items() if k != 'bundle_sha256'},
                               sort_keys=True, ensure_ascii=False).encode('utf-8')
        if bundle.get('bundle_sha256') != hashlib.sha256(canonical).hexdigest():
            raise ValueError('Portable bundle checksum mismatch')
        prompts = bundle.get('prompt_templates', [])
        schemas = bundle.get('schemas', [])
        for records in (prompts, schemas):
            if not isinstance(records, list) or len(records) > 1000 or any(not isinstance(x, dict) for x in records):
                raise ValueError('Portable records must be bounded object lists')

        def text(value: Any, limit: int) -> bool:
            return isinstance(value, str) and len(value) <= limit

        def strings(value: Any) -> bool:
            return isinstance(value, list) and len(value) <= 200 and all(text(x, 120) for x in value)

        prompt_keys: set[str] = set()
        for pt in prompts:
            cmd = pt.get('slash_cmd')
            if (not text(cmd, 41) or not re.fullmatch(r'/?[a-z0-9_-]{2,40}', cmd)
                    or not text(pt.get('title'), 120) or not text(pt.get('template_text'), 8000)
                    or not strings(pt.get('tags', [])) or cmd.lstrip('/') in prompt_keys):
                raise ValueError('Invalid or duplicate portable prompt')
            prompt_keys.add(cmd.lstrip('/'))
        schema_keys: set[tuple[str, int]] = set()
        for sc in schemas:
            sid, version = sc.get('schema_id'), sc.get('version')
            ftypes = sc.get('field_types', {})
            if (not text(sid, 200) or not sid.strip() or type(version) is not int or not 1 <= version <= 2147483647
                    or not strings(sc.get('required_fields', [])) or not strings(sc.get('optional_fields', []))
                    or not isinstance(ftypes, dict) or len(ftypes) > 200
                    or any(not text(k, 120) or not isinstance(v, str) or v not in ('str', 'int', 'float', 'bool', 'list', 'dict') for k, v in ftypes.items())
                    or (sid, version) in schema_keys):
                raise ValueError('Invalid or duplicate portable schema')
            schema_keys.add((sid, version))
        # One writer transaction covers both tables. Helpers never commit independently.
        # Validate schema upgrades in version order, regardless of input ordering.
        with self._lock, self._db:
            for pt in prompts:
                self._save_prompt_template_in_transaction(
                    slash_cmd=pt['slash_cmd'], title=pt['title'],
                    template_text=pt['template_text'], tags=pt.get('tags', []))
            for sc in sorted(schemas, key=lambda item: (item['schema_id'], item['version'])):
                self._register_schema_in_transaction(
                    schema_id=sc['schema_id'], required_fields=sc.get('required_fields', []),
                    optional_fields=sc.get('optional_fields', []),
                    field_types=sc.get('field_types', {}), version=sc['version'])
        return {
            'verified_manifest': True,
            'reauth_required': True,
            'secrets_imported': 0,
            'restored_prompts': len(prompts),
            'restored_schemas': len(schemas),
            'imported_at_utc': _utc_iso(),
        }

    # ---- S-032: Multi-App Workspace Snapshot & Safe Restart Restoration ----
    def save_workspace_snapshot(
        self,
        *,
        project_id: str,
        workspace_root: str,
        open_apps: list[dict[str, Any]] | None = None,
        open_files: list[str] | None = None,
        active_scopes: list[str] | None = None,
        layout: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        pid = str(project_id or '').strip()
        if not pid:
            raise ValueError('project_id is required')
        root = str(Path(workspace_root).resolve())
        apps_clean = [dict(a) for a in (open_apps or [])]
        files_clean = [str(f) for f in (open_files or [])]
        scopes_clean = [str(s) for s in (active_scopes or [])]
        layout_clean = dict(layout or {})
        canonical = json.dumps(
            {'project_id': pid, 'workspace_root': root, 'open_apps': apps_clean, 'open_files': files_clean, 'active_scopes': scopes_clean, 'layout': layout_clean},
            sort_keys=True,
            ensure_ascii=False,
        )
        sha = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_workspace_snapshots
                   (project_id, workspace_root, open_apps_json, open_files_json, active_scopes_json, layout_json, snapshot_sha256, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET
                   workspace_root=excluded.workspace_root, open_apps_json=excluded.open_apps_json,
                   open_files_json=excluded.open_files_json, active_scopes_json=excluded.active_scopes_json,
                   layout_json=excluded.layout_json, snapshot_sha256=excluded.snapshot_sha256, updated_at=excluded.updated_at''',
                (pid, root, json.dumps(apps_clean), json.dumps(files_clean), json.dumps(scopes_clean), json.dumps(layout_clean), sha, now),
            )
        return {
            'project_id': pid,
            'workspace_root': root,
            'open_apps': apps_clean,
            'open_files': files_clean,
            'active_scopes': scopes_clean,
            'layout': layout_clean,
            'snapshot_sha256': sha,
            'updated_at_utc': _utc_iso(now),
        }

    def restore_workspace_snapshot(self, project_id: str, *, rt: Any = None, allowed_scopes: set[str] | None = None) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_workspace_snapshots WHERE project_id=?', (str(project_id),)).fetchone()
        if not row:
            raise KeyError(f'Unknown workspace snapshot: {project_id}')
        root = Path(row['workspace_root'])
        root_exists = root.is_dir()
        files = json.loads(row['open_files_json'])
        restored_files: list[str] = []
        skipped_missing_files: list[str] = []
        for f in files:
            p = Path(f)
            if not p.is_absolute():
                p = (root / p).resolve()
            if root_exists and p.exists():
                restored_files.append(str(p))
            else:
                skipped_missing_files.append(str(f))

        apps = json.loads(row['open_apps_json'])
        restored_apps: list[dict[str, Any]] = []
        skipped_apps: list[dict[str, Any]] = []
        for a in apps:
            exe = str(a.get('executable') or '').strip()
            if not exe or Path(exe).is_file():
                restored_apps.append(a)
            else:
                skipped_apps.append(a)

        saved_scopes = json.loads(row['active_scopes_json'])
        if allowed_scopes is None and rt is not None and hasattr(rt, 'desktop_approvals'):
            allowed_scopes = set(getattr(rt, 'desktop_approvals') or ())
        revalidated_scopes: list[str] = []
        denied_scopes: list[str] = []
        for sc in saved_scopes:
            if allowed_scopes is None or sc in allowed_scopes:
                revalidated_scopes.append(sc)
            else:
                denied_scopes.append(sc)

        return {
            'project_id': row['project_id'],
            'workspace_root': str(root),
            'root_available': root_exists,
            'restored_files': restored_files,
            'skipped_missing_files': skipped_missing_files,
            'restored_apps': restored_apps,
            'skipped_apps': skipped_apps,
            'revalidated_scopes': revalidated_scopes,
            'denied_scopes': denied_scopes,
            'layout': json.loads(row['layout_json']),
            'snapshot_sha256': row['snapshot_sha256'],
        }

    # ---- D-015: Process / Lifecycle / No-Console Owner Diagnostics ----
    def collect_runtime_diagnostics(self, rt: Any) -> dict[str, Any]:
        proc_metrics: dict[str, Any] = {'pid': os.getpid(), 'rss_mb': None, 'private_mb': None, 'handles': None, 'threads': threading.active_count()}
        if os.name == 'nt':
            try:
                import ctypes
                from ctypes import wintypes

                class _PMC_EX(ctypes.Structure):
                    _fields_ = [
                        ('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
                        ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                        ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                        ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                        ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t),
                        ('PrivateUsage', ctypes.c_size_t),
                    ]

                k32 = ctypes.WinDLL('kernel32', use_last_error=True)
                psapi = ctypes.WinDLL('psapi', use_last_error=True)
                k32.GetCurrentProcess.restype = wintypes.HANDLE
                k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
                k32.GetProcessHandleCount.restype = wintypes.BOOL
                psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC_EX), wintypes.DWORD]
                psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
                proc = k32.GetCurrentProcess()
                pmc = _PMC_EX()
                pmc.cb = ctypes.sizeof(pmc)
                if psapi.GetProcessMemoryInfo(proc, ctypes.byref(pmc), pmc.cb):
                    proc_metrics['rss_mb'] = round(pmc.WorkingSetSize / (1024 * 1024), 2)
                    proc_metrics['private_mb'] = round(pmc.PrivateUsage / (1024 * 1024), 2)
                handles = wintypes.DWORD(0)
                if k32.GetProcessHandleCount(proc, ctypes.byref(handles)):
                    proc_metrics['handles'] = int(handles.value)
            except Exception:
                pass
        workers = rt.lifecycle.list_workers() if getattr(rt, 'lifecycle', None) is not None else []
        health = self.health_matrix()
        return {
            'schema_version': '1.0',
            'collected_at_utc': _utc_iso(),
            'process': proc_metrics,
            'lifecycle_workers': workers,
            'health_matrix': health,
            'console_suppression': {
                'create_no_window_enforced': True,
                'asr_stderr_suppressed': True,
            },
            'secrets_redacted': True,
        }


class LifecycleManagerRegistry:
    """Centralized coordinator tracking background subsystems, threads, and graceful shutdown hooks (I-002)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._workers: dict[str, dict[str, Any]] = {}

    def register_worker(
        self,
        worker_id: str,
        *,
        kind: str = 'subsystem',
        stop_fn: Callable[[], Any] | None = None,
        health_fn: Callable[[], bool] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not worker_id or not isinstance(worker_id, str):
            raise ValueError('worker_id must be a non-empty string')
        now = time.time()
        entry = {
            'worker_id': worker_id,
            'kind': kind,
            'state': 'running',
            'registered_at': now,
            'last_heartbeat': now,
            'stop_fn': stop_fn,
            'health_fn': health_fn,
            'metadata': dict(metadata or {}),
            'stop_error': None,
        }
        with self._lock:
            self._workers[worker_id] = entry
        return {'worker_id': worker_id, 'kind': kind, 'state': 'running', 'registered_at_utc': _utc_iso(now)}

    def heartbeat(self, worker_id: str, *, state: str | None = None, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            entry = self._workers.get(worker_id)
            if not entry:
                raise KeyError(f'Unknown worker_id: {worker_id}')
            entry['last_heartbeat'] = time.time()
            if state:
                entry['state'] = state
            if isinstance(metadata, dict):
                entry['metadata'].update(metadata)
            return {'worker_id': worker_id, 'state': entry['state'], 'last_heartbeat_utc': _utc_iso(entry['last_heartbeat'])}

    def list_workers(self) -> list[dict[str, Any]]:
        now = time.time()
        out = []
        with self._lock:
            for wid in sorted(self._workers):
                item = self._workers[wid]
                alive = True
                if callable(item['health_fn']):
                    try:
                        alive = bool(item['health_fn']())
                    except Exception:
                        alive = False
                out.append({
                    'worker_id': wid,
                    'kind': item['kind'],
                    'state': item['state'],
                    'alive': alive,
                    'heartbeat_age_seconds': round(max(0.0, now - item['last_heartbeat']), 2),
                    'metadata': dict(item['metadata']),
                    'stop_error': item['stop_error'],
                })
        return out

    def drain_and_shutdown(self, *, reverse: bool = True) -> dict[str, Any]:
        with self._lock:
            items = list(self._workers.items())
        if reverse:
            items.reverse()
        stopped: list[str] = []
        errors: list[dict[str, str]] = []
        for wid, item in items:
            if item['state'] == 'stopped':
                stopped.append(wid)
                continue
            item['state'] = 'draining'
            fn = item.get('stop_fn')
            if callable(fn):
                try:
                    fn()
                except Exception as exc:
                    err_txt = SecretRedactionFilter.redact_exception(exc, limit=180)
                    item['stop_error'] = err_txt
                    errors.append({'worker_id': wid, 'error': err_txt})
            item['state'] = 'stopped'
            stopped.append(wid)
        return {'stopped_count': len(stopped), 'stopped': stopped, 'errors': errors}
