"""Agent2Agent (A2A) Protocol Bridge & External Agent Discovery (Section 16).

Enforces:
- SSRF-guarded agent card discovery (`/.well-known/agent.json`).
- Strict permission ceilings per delegation (external agents NEVER inherit AXX's
  full permissions, secrets, or unrestricted filesystem/network access).
- Uses TaskGraph as the single mission authority (no parallel multi-agent orchestrator).
- Supports task status inspection, cancellation, and artifact normalization.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable

from backend.inference.router import NoRedirect
from .capability_registry import UniversalCapabilityRegistry

FORBIDDEN_HOSTS = frozenset({'169.254.169.254', 'metadata.google.internal', 'metadata.azure.internal'})
FORBIDDEN_DELEGATION_SCOPES = frozenset({'security_authority', 'bypass_guardian', 'vault_read', 'shell_unrestricted', 'system_admin'})


def _check_a2a_url(url: str, allowed_hosts: list[str] | None = None) -> str:
    parsed = urllib.parse.urlsplit(str(url or '').strip())
    host = (parsed.hostname or '').casefold()
    if parsed.scheme not in ('https', 'http') or not host or parsed.username or parsed.password:
        raise PermissionError(f'Invalid A2A URL: {url!r}')
    if host in FORBIDDEN_HOSTS:
        raise PermissionError(f'SSRF blocked metadata host: {host}')
    is_loopback = host in ('127.0.0.1', 'localhost', '::1')
    try:
        ip = ipaddress.ip_address(host)
        if (ip.is_private or ip.is_link_local or ip.is_reserved) and not ip.is_loopback:
            raise PermissionError(f'SSRF blocked private IP: {host}')
        is_loopback = is_loopback or ip.is_loopback
    except ValueError:
        pass
    if parsed.scheme == 'http' and not is_loopback:
        raise PermissionError(f'Remote A2A agent requires HTTPS: {url!r}')
    if allowed_hosts and host not in [h.casefold() for h in allowed_hosts]:
        raise PermissionError(f'A2A host {host!r} not in allowlist {allowed_hosts}')
    return parsed.geturl()


class A2ABridge:
    """Discovers and delegates scoped tasks to A2A-compatible external agents."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        registry: UniversalCapabilityRegistry,
        task_graph: Any = None,
    ):
        self.db_path = str(db_path)
        self.registry = registry
        self.task_graph = task_graph
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_a2a_agents (
                    agent_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    endpoint_url TEXT NOT NULL,
                    allowed_hosts_json TEXT NOT NULL,
                    card_json TEXT NOT NULL,
                    skills_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'discovered',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_a2a_delegations (
                    delegation_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    skill_id TEXT NOT NULL,
                    task_graph_node_id TEXT,
                    instruction TEXT NOT NULL,
                    granted_scopes_json TEXT NOT NULL,
                    budget_usd REAL NOT NULL DEFAULT 0.0,
                    remote_task_id TEXT,
                    status TEXT NOT NULL,
                    output_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def discover_agent(
        self,
        agent_url_or_card: str | dict[str, Any],
        *,
        allowed_hosts: list[str] | None = None,
        transport: Callable[[str], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if isinstance(agent_url_or_card, dict):
            card = dict(agent_url_or_card)
            base_url = _check_a2a_url(str(card.get('url') or ''), allowed_hosts=allowed_hosts)
        else:
            raw_url = str(agent_url_or_card).strip().rstrip('/')
            card_url = raw_url if raw_url.endswith('/.well-known/agent.json') else f'{raw_url}/.well-known/agent.json'
            _check_a2a_url(card_url, allowed_hosts=allowed_hosts)
            if transport is not None:
                card = transport(card_url)
            else:
                opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
                req = urllib.request.Request(card_url, headers={'Accept': 'application/json', 'User-Agent': 'AXX-A2A-Bridge/1.0'})
                with opener.open(req, timeout=10.0) as resp:
                    card = json.loads(resp.read(524288).decode('utf-8', errors='replace'))
            base_url = _check_a2a_url(str(card.get('url') or raw_url.removesuffix('/.well-known/agent.json')), allowed_hosts=allowed_hosts)

        name = str(card.get('name') or '').strip()
        if not name:
            raise ValueError('A2A agent card missing required name')
        raw_id = str(card.get('id') or name.lower())
        agent_id = re.sub(r'[^a-z0-9_.-]+', '-', raw_id.lower()).strip('-')[:80]
        skills = [s for s in (card.get('skills') or []) if isinstance(s, dict) and s.get('id')]
        parsed = urllib.parse.urlsplit(base_url)
        host_allow = sorted({parsed.hostname.casefold(), *[h.casefold() for h in (allowed_hosts or [])]})
        now = time.time()

        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_a2a_agents (agent_id, name, endpoint_url, allowed_hosts_json, card_json, skills_json, status, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'connected', ?)
                   ON CONFLICT(agent_id) DO UPDATE SET
                       name=excluded.name,
                       endpoint_url=excluded.endpoint_url,
                       allowed_hosts_json=excluded.allowed_hosts_json,
                       card_json=excluded.card_json,
                       skills_json=excluded.skills_json,
                       status='connected',
                       updated_at=excluded.updated_at''',
                (agent_id, name, base_url, json.dumps(host_allow), json.dumps(card), json.dumps(skills), now),
            )

        self.registry.register_entity(
            entity_id=f'a2a:{agent_id}',
            entity_kind='agent',
            name=name,
            provider_id=f'a2a:{agent_id}',
            category='agents',
            health_status='connected',
            metadata={'url': base_url, 'skill_count': len(skills)},
        )
        for skill in skills:
            sid = str(skill['id'])
            self.registry.register_capability({
                'capability_id': f'a2a:{agent_id}:{sid}',
                'version': str(card.get('version') or '1.0.0'),
                'entity_kind': 'agent',
                'provider_id': f'a2a:{agent_id}',
                'connection_id': f'a2a:{agent_id}',
                'category': 'agents',
                'title': f'{name} · {skill.get("name") or sid}',
                'description': str(skill.get('description') or ''),
                'input_modalities': list(skill.get('inputModes') or ['text']),
                'output_modalities': list(skill.get('outputModes') or ['text', 'structured']),
                'transport': 'a2a',
                'auth_mode': 'scoped_delegation',
                'permissions': list(skill.get('required_scopes') or ['a2a:delegate']),
                'supports_streaming': bool((card.get('capabilities') or {}).get('streaming')),
                'supports_cancellation': True,
                'compatibility': {'allowed_hosts': host_allow, 'skill_id': sid, 'agent_id': agent_id},
                'health_status': 'connected',
                'provenance': f'a2a:{base_url}',
                'license': 'external_agent',
                'verification_criteria': 'a2a_agent_card_verified',
                'native_vs_tool': 'tool_adapter',
            })
        return {'agent_id': agent_id, 'name': name, 'url': base_url, 'skills': skills, 'status': 'connected'}

    def delegate_task(
        self,
        *,
        agent_id: str,
        skill_id: str,
        instruction: str,
        granted_scopes: list[str],
        budget_usd: float = 0.0,
        artifact_refs: list[dict[str, Any]] | None = None,
        transport: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        clean_scopes = sorted({str(s).strip() for s in granted_scopes if str(s).strip()})
        forbidden = set(clean_scopes) & FORBIDDEN_DELEGATION_SCOPES
        if forbidden:
            raise PermissionError(f'External agent cannot inherit forbidden scopes: {sorted(forbidden)}')
        if not clean_scopes:
            raise PermissionError('A2A delegation requires explicit minimal scopes')

        with self._lock:
            row = self._db.execute('SELECT * FROM uc_a2a_agents WHERE agent_id=?', (agent_id,)).fetchone()
        if not row:
            raise KeyError(f'Unknown A2A agent: {agent_id}')
        skills = json.loads(row['skills_json'])
        skill = next((s for s in skills if s.get('id') == skill_id), None)
        if not skill:
            raise ValueError(f'Skill {skill_id!r} not declared by A2A agent {agent_id!r}')
        required = set(skill.get('required_scopes') or ['a2a:delegate'])
        if not required.issubset(set(clean_scopes)):
            raise PermissionError(f'Delegation missing required scopes for {skill_id}: {sorted(required - set(clean_scopes))}')

        delegation_id = f'a2a-del-{uuid.uuid4().hex[:14]}'
        tg_node_id = delegation_id
        # Register with TaskGraph when available so TaskGraph remains the single mission authority.
        if self.task_graph is not None and hasattr(self.task_graph, 'add_node'):
            try:
                self.task_graph.add_node(node_id=tg_node_id, owner=f'a2a:{agent_id}', objective=instruction[:240])
            except Exception:
                pass

        payload = {
            'jsonrpc': '2.0',
            'id': delegation_id,
            'method': 'tasks/send',
            'params': {
                'id': delegation_id,
                'skill_id': skill_id,
                'message': {'role': 'user', 'parts': [{'type': 'text', 'text': instruction}]},
                'constraints': {
                    'granted_scopes': clean_scopes,
                    'allow_external_write': False,
                    'budget_usd': max(0.0, float(budget_usd)),
                    'inherits_host_secrets': False,
                },
                'artifact_refs': list(artifact_refs or []),
            },
        }
        url = _check_a2a_url(str(row['endpoint_url']), allowed_hosts=json.loads(row['allowed_hosts_json']))
        if transport is not None:
            resp = transport(url, payload)
        else:
            opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode('utf-8'),
                headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'AXX-A2A-Bridge/1.0'},
                method='POST',
            )
            with opener.open(req, timeout=20.0) as r:
                resp = json.loads(r.read(1024 * 1024).decode('utf-8', errors='replace'))

        result = resp.get('result', resp) if isinstance(resp, dict) else {'raw': str(resp)}
        status = str(result.get('status') or 'submitted')
        remote_id = str(result.get('id') or delegation_id)
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_a2a_delegations (
                       delegation_id, agent_id, skill_id, task_graph_node_id, instruction,
                       granted_scopes_json, budget_usd, remote_task_id, status, output_json, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    delegation_id, agent_id, skill_id, tg_node_id, instruction,
                    json.dumps(clean_scopes), max(0.0, float(budget_usd)), remote_id, status,
                    json.dumps(result, ensure_ascii=False, default=str), now, now,
                ),
            )
        return self.get_delegation(delegation_id) or {}

    def cancel_task(
        self,
        delegation_id: str,
        *,
        transport: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            d = self._db.execute('SELECT * FROM uc_a2a_delegations WHERE delegation_id=?', (delegation_id,)).fetchone()
            if not d:
                raise KeyError(f'Unknown A2A delegation: {delegation_id}')
            ag = self._db.execute('SELECT * FROM uc_a2a_agents WHERE agent_id=?', (d['agent_id'],)).fetchone()
        payload = {'jsonrpc': '2.0', 'id': f'cancel-{delegation_id}', 'method': 'tasks/cancel', 'params': {'id': d['remote_task_id']}}
        if ag is not None:
            url = _check_a2a_url(str(ag['endpoint_url']), allowed_hosts=json.loads(ag['allowed_hosts_json']))
            try:
                if transport is not None:
                    transport(url, payload)
                else:
                    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
                    req = urllib.request.Request(
                        url,
                        data=json.dumps(payload).encode('utf-8'),
                        headers={'Content-Type': 'application/json'},
                        method='POST',
                    )
                    opener.open(req, timeout=5.0).close()
            except Exception:
                pass
        with self._lock, self._db:
            self._db.execute(
                "UPDATE uc_a2a_delegations SET status='cancelled', updated_at=? WHERE delegation_id=?",
                (time.time(), delegation_id),
            )
        return self.get_delegation(delegation_id) or {}

    def get_delegation(self, delegation_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_a2a_delegations WHERE delegation_id=?', (delegation_id,)).fetchone()
        if not r:
            return None
        return {
            'delegation_id': r['delegation_id'],
            'agent_id': r['agent_id'],
            'skill_id': r['skill_id'],
            'task_graph_node_id': r['task_graph_node_id'],
            'granted_scopes': json.loads(r['granted_scopes_json']),
            'budget_usd': float(r['budget_usd']),
            'remote_task_id': r['remote_task_id'],
            'status': r['status'],
            'output': json.loads(r['output_json']),
            'inherits_host_secrets': False,
            'created_at': float(r['created_at']),
            'updated_at': float(r['updated_at']),
        }

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT * FROM uc_a2a_agents ORDER BY agent_id').fetchall()
        return [
            {
                'agent_id': r['agent_id'],
                'name': r['name'],
                'endpoint_url': r['endpoint_url'],
                'skills': json.loads(r['skills_json']),
                'status': r['status'],
                'updated_at': float(r['updated_at']),
            }
            for r in rows
        ]
