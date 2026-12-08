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
import re
import sqlite3
import threading
import time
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
        (re.compile(r'(?i)\b(password|passwd|secret|api_key|token)\s*[:=]\s*[^\s,;]+'), r'\1=[REDACTED]'),
    )

    @classmethod
    def redact_text(cls, text: str) -> str:
        clean = text
        for pat, repl in cls._PATTERNS:
            clean = pat.sub(repl, clean)
        return clean

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            clean = self.redact_text(msg)
            if clean != msg:
                record.msg = clean
                record.args = ()
        except Exception:
            pass
        return True


def install_global_secret_redaction_filter() -> SecretRedactionFilter:
    flt = SecretRedactionFilter()
    root = logging.getLogger()
    if not any(isinstance(f, SecretRedactionFilter) for f in root.filters):
        root.addFilter(flt)
    if not getattr(logging.LogRecord.getMessage, '_axx_redacted', False):
        orig_get_message = logging.LogRecord.getMessage

        def _redacted_get_message(self: logging.LogRecord) -> str:
            return SecretRedactionFilter.redact_text(orig_get_message(self))

        _redacted_get_message._axx_redacted = True  # type: ignore[attr-defined]
        logging.LogRecord.getMessage = _redacted_get_message  # type: ignore[method-assign]
    return flt


class PlatformGovernanceManager:
    """Cohesive SQLite-backed governance & infrastructure engines for AXX Nexus."""

    _ALLOWED_CLASSES = frozenset({'public', 'internal', 'confidential', 'secret'})

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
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
                    bb_key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    owner_agent TEXT NOT NULL,
                    grant_scope TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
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
            ''')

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
        if not schema_id or version < 1:
            raise SchemaValidationError('Valid schema_id and version >= 1 are required')
        req = list(dict.fromkeys(required_fields or []))
        opt = list(dict.fromkeys(optional_fields or []))
        ftypes = dict(field_types or {})
        with self._lock, self._db:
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
            rows = self._db.execute('SELECT schema_id, version, required_fields_json, optional_fields_json FROM nexus_schemas ORDER BY schema_id, version').fetchall()
        return [
            {
                'schema_id': r['schema_id'],
                'version': r['version'],
                'required_fields': json.loads(r['required_fields_json']),
                'optional_fields': json.loads(r['optional_fields_json']),
            }
            for r in rows
        ]

    # ---- I-005: Identity Broker (Route -> Provider/Recipient Binding) ----
    def bind_identity_route(self, *, route_id: str, provider_id: str, account_ref: str, recipient_scope: str) -> dict[str, Any]:
        if not route_id or not provider_id or not account_ref or not recipient_scope:
            raise ValueError('route_id, provider_id, account_ref, and recipient_scope are required')
        binding_sha = hashlib.sha256(f'{route_id}|{provider_id}|{account_ref}|{recipient_scope}'.encode('utf-8')).hexdigest()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO nexus_identity_bindings (route_id, provider_id, account_ref, recipient_scope, binding_sha256, active, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?)
                   ON CONFLICT(route_id) DO UPDATE SET
                   provider_id=excluded.provider_id, account_ref=excluded.account_ref,
                   recipient_scope=excluded.recipient_scope, binding_sha256=excluded.binding_sha256,
                   active=1, updated_at=excluded.updated_at''',
                (route_id, provider_id, account_ref, recipient_scope, binding_sha, time.time()),
            )
        return {'route_id': route_id, 'provider_id': provider_id, 'account_ref': account_ref, 'recipient_scope': recipient_scope, 'binding_sha256': binding_sha, 'active': True}

    def verify_route_identity(self, *, route_id: str, provider_id: str, account_ref: str, target_recipient: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_identity_bindings WHERE route_id=? AND active=1', (route_id,)).fetchone()
        if not row:
            raise IdentityBindingError(f'No active identity binding for route {route_id!r}')
        if not hmac.compare_digest(row['provider_id'], provider_id) or not hmac.compare_digest(row['account_ref'], account_ref):
            raise IdentityBindingError('Provider or account mismatch against bound route identity')
        scope = row['recipient_scope']
        if scope != '*' and scope not in target_recipient and not target_recipient.endswith(scope):
            raise IdentityBindingError(f'Recipient {target_recipient!r} violates bound recipient_scope {scope!r}')
        return {'verified': True, 'route_id': route_id, 'binding_sha256': row['binding_sha256']}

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
        return {'secret_log_filter_active': has_filter, 'policies': self._data_policies}

    # ---- I-008: Common Capability Health Monitor with Freshness ----
    def record_health_probe(self, *, capability_id: str, ok: bool, latency_ms: float = 0.0, detail: str = '', ttl_seconds: float = 120.0) -> dict[str, Any]:
        now = time.time()
        entry = {
            'capability_id': capability_id,
            'ok': bool(ok),
            'state': 'HEALTHY' if ok else 'DEGRADED',
            'latency_ms': round(float(latency_ms), 2),
            'detail': detail[:240],
            'ttl_seconds': float(ttl_seconds),
            'checked_at': now,
            'checked_at_utc': _utc_iso(now),
        }
        with self._lock:
            self._health_probes[capability_id] = entry
        return entry

    def health_matrix(self) -> dict[str, Any]:
        now = time.time()
        rows = []
        with self._lock:
            for cid, item in sorted(self._health_probes.items()):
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
                    (new_state, fails, opened_at, str(exc)[:240], time.time(), connector_id),
                )
            raise

    def list_circuit_breakers(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT connector_id, state, failure_count, failure_threshold, cooldown_seconds, opened_at, last_error FROM nexus_circuit_breakers ORDER BY connector_id').fetchall()
        return [dict(r) for r in rows]

    # ---- I-018: Shared Blackboard with CAS & Scope Revocation ----
    def blackboard_put(
        self,
        *,
        key: str,
        value: Any,
        owner_agent: str,
        grant_scope: str,
        expected_revision: int = 0,
    ) -> dict[str, Any]:
        if not key or not owner_agent or not grant_scope:
            raise ValueError('key, owner_agent, and grant_scope are required')
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        now = time.time()
        with self._lock, self._db:
            cur = self._db.execute('SELECT revision, revoked FROM nexus_blackboard WHERE bb_key=?', (key,)).fetchone()
            if cur is None:
                if expected_revision != 0:
                    raise BlackboardRevisionError(f'Key {key!r} does not exist yet (expected_revision={expected_revision} != 0)')
                new_rev = 1
                self._db.execute(
                    'INSERT INTO nexus_blackboard (bb_key, value_json, revision, owner_agent, grant_scope, revoked, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?)',
                    (key, encoded, new_rev, owner_agent, grant_scope, now),
                )
            else:
                if int(cur['revision']) != int(expected_revision):
                    raise BlackboardRevisionError(f'Stale blackboard revision for {key!r}: got {expected_revision}, current {cur["revision"]}')
                new_rev = int(cur['revision']) + 1
                self._db.execute(
                    'UPDATE nexus_blackboard SET value_json=?, revision=?, owner_agent=?, grant_scope=?, revoked=0, updated_at=? WHERE bb_key=?',
                    (encoded, new_rev, owner_agent, grant_scope, now, key),
                )
        return {'key': key, 'revision': new_rev, 'owner_agent': owner_agent, 'grant_scope': grant_scope, 'revoked': False}

    def blackboard_get(self, key: str, *, active_scopes: set[str] | list[str] | None = None) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM nexus_blackboard WHERE bb_key=?', (key,)).fetchone()
        if not row or row['revoked']:
            raise KeyError(f'Blackboard entry unavailable or revoked: {key!r}')
        if active_scopes is not None and row['grant_scope'] not in set(active_scopes):
            raise PermissionError(f'Blackboard read denied for scope {row["grant_scope"]!r}')
        return {
            'key': row['bb_key'],
            'value': json.loads(row['value_json']),
            'revision': row['revision'],
            'owner_agent': row['owner_agent'],
            'grant_scope': row['grant_scope'],
        }

    def blackboard_revoke_scope(self, grant_scope: str) -> dict[str, Any]:
        with self._lock, self._db:
            cur = self._db.execute('UPDATE nexus_blackboard SET revoked=1, updated_at=? WHERE grant_scope=?', (time.time(), grant_scope))
        return {'grant_scope': grant_scope, 'revoked_entries': cur.rowcount}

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
        cmd = slash_cmd.strip().lstrip('/')
        if not re.fullmatch(r'[a-z0-9_-]{2,40}', cmd):
            raise ValueError('slash_cmd must match [a-z0-9_-]{2,40}')
        variables = sorted(set(re.findall(r'\{\{([a-zA-Z0-9_]{1,40})\}\}', template_text)))
        pid = 'pmt-' + hashlib.sha256(cmd.encode('utf-8')).hexdigest()[:10]
        now = time.time()
        with self._lock, self._db:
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
        bindings = self.list_identity_bindings()
        agents = rt.registry.list_profiles() if hasattr(rt, 'registry') else []
        clipboard = rt.nexus.maturity.clipboard_search('', limit=100)['entries'] if hasattr(rt, 'nexus') else []
        payload = {
            'bundle_format': 'axx-portable-v1',
            'exported_at_utc': _utc_iso(),
            'includes_secrets': False,
            'agents': [{'agent_id': a['agent_id'], 'name': a['name'], 'role': a['role'], 'enabled': a['enabled']} for a in agents],
            'schemas': schemas,
            'prompt_templates': prompts,
            'identity_bindings': bindings,
            'clipboard_pinned': [c for c in clipboard if c.get('pinned')],
            'governance': self.governance_summary(),
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode('utf-8')
        return {**payload, 'bundle_sha256': hashlib.sha256(canonical).hexdigest()}
