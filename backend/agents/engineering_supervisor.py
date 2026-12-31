"""AXX Engineering Supervisor — Project Infinity persistent multi-agent coordinator.

Operates independently of Codex and Antigravity session lifecycles using SQLite
and existing OMNIS authorities (MutableHandoffCoordinator, EvolutionEngine,
SelfDevelopmentPipeline, Forgotten Work Guardian). Requires zero LLM calls to
remain active, monitor heartbeats, enforce leases, run watchdogs, and export
derived engineering memory views.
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

from backend.agents.evolution_engine import EvolutionEngine
from backend.agents.forgotten_work import audit_forgotten_work
from backend.agents.mutable_handoff import MutableHandoffCoordinator
from backend.agents.self_development import SelfDevelopmentPipeline

AGENT_STATES = frozenset({
    'AVAILABLE',
    'RUNNING',
    'WAITING',
    'RATE_LIMITED',
    'QUOTA_EXHAUSTED',
    'AUTH_REQUIRED',
    'BLOCKED',
    'INTERRUPTED',
    'OFFLINE',
    'UNKNOWN',
})

TASK_STATES = frozenset({
    'queued',
    'running',
    'paused',
    'blocked',
    'failed',
    'completed',
    'cancelled',
    'awaiting_integration',
})

PHYSICAL_EXCLUSIVE_RESOURCES = frozenset({
    'physical:cursor',
    'physical:stable_install',
    'physical:android_device',
    'physical:soak_monitor',
})


class EngineeringSupervisor:
    """SQLite-backed multi-agent coordinator for Project Infinity."""

    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.execute('PRAGMA journal_mode=WAL')
        self.handoffs = MutableHandoffCoordinator(self.state_path)
        self.evolution = EvolutionEngine(self.state_path)
        self.self_dev = SelfDevelopmentPipeline(self.state_path)
        self._init_schema()

    def _init_schema(self):
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS infinity_agents (
                    agent_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    state TEXT NOT NULL,
                    version TEXT,
                    capabilities_json TEXT NOT NULL DEFAULT '[]',
                    last_heartbeat REAL NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}'
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS infinity_tasks (
                    task_id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    requirements_json TEXT NOT NULL,
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    priority INTEGER NOT NULL DEFAULT 50,
                    state TEXT NOT NULL DEFAULT 'queued',
                    assigned_agent TEXT,
                    worktree_path TEXT,
                    branch_name TEXT,
                    resource_id TEXT,
                    fencing_token INTEGER,
                    confirmed_artifacts_json TEXT NOT NULL DEFAULT '{}',
                    unknown_operations_json TEXT NOT NULL DEFAULT '[]',
                    budget_usd REAL NOT NULL DEFAULT 0.25,
                    spent_usd REAL NOT NULL DEFAULT 0.0,
                    checkpoint_sha256 TEXT,
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    requires_llm INTEGER NOT NULL DEFAULT 1,
                    verified INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS infinity_incidents (
                    incident_id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    recoverable INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    recovery_action TEXT,
                    repair_task_id TEXT,
                    proposal_id TEXT,
                    created_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS infinity_decisions (
                    decision_id TEXT PRIMARY KEY,
                    summary TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    author TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS infinity_heartbeats (
                    supervisor_pid INTEGER PRIMARY KEY,
                    started_at REAL NOT NULL,
                    last_heartbeat REAL NOT NULL,
                    state TEXT NOT NULL,
                    restarts INTEGER NOT NULL DEFAULT 0
                )
            ''')

    def close(self):
        with self._lock:
            self.handoffs.close()
            self.evolution.close()
            self.self_dev.close()
            if self._db is not None:
                self._db.close()
                self._db = None

    # ---- Agents & Availability ----

    def register_agent(
        self,
        agent_id: str,
        kind: str,
        state: str,
        *,
        version: str | None = None,
        capabilities: list[str] | None = None,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if state not in AGENT_STATES:
            raise ValueError(f'Invalid normalized agent state: {state}')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO infinity_agents(agent_id, kind, state, version, capabilities_json, last_heartbeat, detail_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(agent_id) DO UPDATE SET
                   kind=excluded.kind, state=excluded.state, version=excluded.version,
                   capabilities_json=excluded.capabilities_json, last_heartbeat=excluded.last_heartbeat,
                   detail_json=excluded.detail_json''',
                (agent_id, kind, state, version, json.dumps(capabilities or []), now, json.dumps(detail or {})),
            )
        return self.get_agent(agent_id)

    def set_agent_state(self, agent_id: str, state: str, *, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        if state not in AGENT_STATES:
            raise ValueError(f'Invalid normalized agent state: {state}')
        now = time.time()
        with self._lock, self._db:
            row = self._db.execute('SELECT detail_json FROM infinity_agents WHERE agent_id=?', (agent_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown agent: {agent_id}')
            merged = json.loads(row[0])
            if detail:
                merged.update(detail)
            self._db.execute(
                'UPDATE infinity_agents SET state=?, last_heartbeat=?, detail_json=? WHERE agent_id=?',
                (state, now, json.dumps(merged), agent_id),
            )
        return self.get_agent(agent_id)

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM infinity_agents WHERE agent_id=?', (agent_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown agent: {agent_id}')
            cols = [d[0] for d in self._db.execute('SELECT * FROM infinity_agents LIMIT 0').description]
            raw = dict(zip(cols, row))
        raw['capabilities'] = json.loads(raw.pop('capabilities_json'))
        raw['detail'] = json.loads(raw.pop('detail_json'))
        return raw

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            ids = [r[0] for r in self._db.execute('SELECT agent_id FROM infinity_agents ORDER BY agent_id')]
        return [self.get_agent(aid) for aid in ids]

    def continuity_level(self, *, api_available: bool = False) -> dict[str, Any]:
        """Determine active 4-level continuity mode from live agent states."""
        agents = {a['agent_id']: a for a in self.list_agents()}
        codex_ok = agents.get('codex', {}).get('state') in ('AVAILABLE', 'RUNNING', 'WAITING')
        agy_ok = agents.get('antigravity', {}).get('state') in ('AVAILABLE', 'RUNNING', 'WAITING')
        if codex_ok and agy_ok:
            level, code = 1, 'LEVEL_1_PARALLEL_CODEX_ANTIGRAVITY'
        elif codex_ok or agy_ok:
            level, code = 2, 'LEVEL_2_SINGLE_AGENT'
        elif api_available:
            level, code = 3, 'LEVEL_3_API_ONLY'
        else:
            level, code = 4, 'LEVEL_4_OFFLINE_DETERMINISTIC'
        return {
            'level': level,
            'mode': code,
            'codex_available': codex_ok,
            'antigravity_available': agy_ok,
            'api_available': bool(api_available),
            'deterministic_operations_active': True,
        }

    # ---- Tasks, DAG, Parallel Safety & Leases ----

    def create_task(
        self,
        task_id: str,
        objective: str,
        requirements: list[dict[str, Any]],
        *,
        dependencies: list[str] | None = None,
        priority: int = 50,
        worktree_path: str | None = None,
        branch_name: str | None = None,
        resource_id: str | None = None,
        budget_usd: float = 0.25,
        requires_llm: bool = True,
    ) -> dict[str, Any]:
        now = time.time()
        res_id = resource_id or (f'worktree:{worktree_path}' if worktree_path else f'task:{task_id}')
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO infinity_tasks(
                    task_id, objective, requirements_json, dependencies_json, priority, state,
                    worktree_path, branch_name, resource_id, budget_usd, requires_llm, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?)''',
                (task_id, objective, json.dumps(requirements, sort_keys=True), json.dumps(dependencies or []),
                 int(priority), worktree_path, branch_name, res_id, float(budget_usd), 1 if requires_llm else 0, now, now),
            )
        return self.get_task(task_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM infinity_tasks WHERE task_id=?', (task_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown task: {task_id}')
            cols = [d[0] for d in self._db.execute('SELECT * FROM infinity_tasks LIMIT 0').description]
            raw = dict(zip(cols, row))
        for field in ('requirements', 'dependencies', 'confirmed_artifacts', 'unknown_operations', 'evidence'):
            raw[field] = json.loads(raw.pop(f'{field}_json'))
        raw['requires_llm'] = bool(raw['requires_llm'])
        raw['verified'] = bool(raw['verified'])
        return raw

    def list_tasks(self, states: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if states:
                ph = ','.join('?' for _ in states)
                ids = [r[0] for r in self._db.execute(
                    f'SELECT task_id FROM infinity_tasks WHERE state IN ({ph}) ORDER BY priority DESC, created_at ASC',
                    states,
                )]
            else:
                ids = [r[0] for r in self._db.execute(
                    'SELECT task_id FROM infinity_tasks ORDER BY priority DESC, created_at ASC'
                )]
        return [self.get_task(tid) for tid in ids]

    def _dependencies_met(self, deps: list[str]) -> bool:
        for dep in deps:
            try:
                if self.get_task(dep)['state'] != 'completed':
                    return False
            except KeyError:
                return False
        return True

    def detect_resource_conflict(self, task_id: str) -> str | None:
        task = self.get_task(task_id)
        res_id = task['resource_id']
        for other in self.list_tasks(states=('running',)):
            if other['task_id'] == task_id:
                continue
            if other['resource_id'] == res_id or (task['worktree_path'] and other['worktree_path'] == task['worktree_path']):
                return f'CONFLICT: resource {res_id} is actively owned by {other["task_id"]} ({other["assigned_agent"]})'
        return None

    def assign_task(self, task_id: str, agent_id: str, *, ttl_s: float = 600.0) -> dict[str, Any]:
        task = self.get_task(task_id)
        if task['state'] == 'cancelled':
            raise ValueError('CANCELLED_TASK_BLOCKED: cancelled tasks cannot be reactivated')
        if task['state'] == 'completed':
            raise ValueError('Task is already completed')
        if not self._dependencies_met(task['dependencies']):
            raise RuntimeError('DEPENDENCIES_UNMET: upstream DAG tasks must complete first')
        conflict = self.detect_resource_conflict(task_id)
        if conflict:
            raise RuntimeError(conflict)
        agent = self.get_agent(agent_id)
        if task['requires_llm'] and agent['state'] not in ('AVAILABLE', 'WAITING', 'RUNNING'):
            raise RuntimeError(f'AGENT_UNAVAILABLE: {agent_id} is in state {agent["state"]}')

        lease = self.handoffs.acquire_lease(task['resource_id'], agent_id, ttl_s=ttl_s)
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE infinity_tasks
                   SET state='running', assigned_agent=?, fencing_token=?, updated_at=?
                   WHERE task_id=?''',
                (agent_id, lease['fencing_token'], now, task_id),
            )
        self.set_agent_state(agent_id, 'RUNNING', detail={'active_task_id': task_id})
        return self.get_task(task_id)

    def save_checkpoint(
        self,
        task_id: str,
        *,
        confirmed_artifacts: dict[str, str] | None = None,
        unknown_operations: list[dict[str, Any]] | None = None,
        evidence_entry: dict[str, Any] | None = None,
        spent_delta_usd: float = 0.0,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        merged_artifacts = dict(task['confirmed_artifacts'])
        if confirmed_artifacts:
            merged_artifacts.update(confirmed_artifacts)
        merged_unknown = list(task['unknown_operations'])
        if unknown_operations:
            merged_unknown.extend(unknown_operations)
        merged_evidence = list(task['evidence'])
        if evidence_entry:
            merged_evidence.append(evidence_entry)
        digest = hashlib.sha256(json.dumps({
            'task_id': task_id,
            'confirmed_artifacts': merged_artifacts,
            'unknown_operations': merged_unknown,
            'evidence': merged_evidence,
        }, sort_keys=True).encode()).hexdigest()
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE infinity_tasks
                   SET confirmed_artifacts_json=?, unknown_operations_json=?, evidence_json=?,
                       spent_usd=spent_usd+?, checkpoint_sha256=?, updated_at=?
                   WHERE task_id=?''',
                (json.dumps(merged_artifacts, sort_keys=True), json.dumps(merged_unknown),
                 json.dumps(merged_evidence), float(spent_delta_usd), digest, time.time(), task_id),
            )
        return self.get_task(task_id)

    def failover_task(
        self,
        task_id: str,
        *,
        failure_state: str,
        target_agent: str | None,
        workspace: str | Path,
        base_sha: str,
        diff_sha256: str,
        remaining_requirements: list[str],
        prior_process_stopped: bool = True,
    ) -> dict[str, Any]:
        """Verifiable failover when Codex or Antigravity hits quota/rate-limit/interruption."""
        if failure_state not in ('RATE_LIMITED', 'QUOTA_EXHAUSTED', 'AUTH_REQUIRED', 'INTERRUPTED', 'OFFLINE'):
            raise ValueError(f'Invalid failover reason state: {failure_state}')
        if not prior_process_stopped:
            raise RuntimeError('PRIOR_OWNER_STILL_MUTATING: cannot transfer ownership until previous process stops')
        task = self.get_task(task_id)
        if task['state'] == 'cancelled':
            raise ValueError('CANCELLED_TASK_BLOCKED: cancelled tasks cannot fail over')
        from_agent = task['assigned_agent']
        if not from_agent:
            raise RuntimeError('Task has no active owner to fail over from')

        self.set_agent_state(from_agent, failure_state, detail={'interrupted_task_id': task_id})
        if task['fencing_token'] is not None:
            self.handoffs.release_lease(task['resource_id'], from_agent, task['fencing_token'])

        if target_agent is None:
            with self._lock, self._db:
                self._db.execute(
                    "UPDATE infinity_tasks SET state='queued', assigned_agent=NULL, fencing_token=NULL, updated_at=? WHERE task_id=?",
                    (time.time(), task_id),
                )
            return {'task_id': task_id, 'status': 'parked_awaiting_agent', 'from_agent': from_agent, 'reason': failure_state}

        handoff = self.handoffs.transfer_ownership(
            resource_id=task['resource_id'],
            from_agent=from_agent,
            to_agent=target_agent,
            workspace=workspace,
            base_sha=base_sha,
            diff_sha256=diff_sha256,
            confirmed_artifacts=task['confirmed_artifacts'],
            remaining_requirements=remaining_requirements,
            budget_remaining_usd=max(0.0, task['budget_usd'] - task['spent_usd']),
            unknown_operations=task['unknown_operations'],
        )
        ack = self.handoffs.confirm_receipt(handoff['handoff_id'], target_agent, handoff['fencing_token'])
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE infinity_tasks
                   SET state='running', assigned_agent=?, fencing_token=?, updated_at=?
                   WHERE task_id=?''',
                (target_agent, handoff['fencing_token'], time.time(), task_id),
            )
        self.set_agent_state(target_agent, 'RUNNING', detail={'active_task_id': task_id, 'handoff_id': handoff['handoff_id']})
        return {'handoff': handoff, 'receipt': ack, 'task': self.get_task(task_id)}

    def verify_and_complete_task(self, task_id: str, workspace: str | Path) -> dict[str, Any]:
        """Independently verify requirements & confirmed prefix via Forgotten Work Guardian before completing."""
        task = self.get_task(task_id)
        audit = audit_forgotten_work(
            workspace,
            task['requirements'],
            confirmed_artifacts=task['confirmed_artifacts'],
        )
        if audit['has_verified_omissions']:
            self.save_checkpoint(task_id, evidence_entry={'kind': 'guardian_audit_failed', 'findings': audit['verified_findings']})
            return {'verified': False, 'task_id': task_id, 'audit': audit}

        if task['assigned_agent'] and task['fencing_token'] is not None:
            try:
                self.handoffs.release_lease(task['resource_id'], task['assigned_agent'], task['fencing_token'])
            except RuntimeError:
                pass
            self.set_agent_state(task['assigned_agent'], 'AVAILABLE', detail={'last_completed_task': task_id})

        with self._lock, self._db:
            self._db.execute(
                "UPDATE infinity_tasks SET state='completed', verified=1, updated_at=? WHERE task_id=?",
                (time.time(), task_id),
            )
        self.evolution.collect_experience(
            agent_source=task['assigned_agent'] or 'supervisor',
            task_domain='infinity_task_completion',
            outcome='succeeded',
            procedure={'task_id': task_id, 'checkpoint_sha256': task['checkpoint_sha256']},
            latency_ms=0.0,
            verified=True,
        )
        return {'verified': True, 'task_id': task_id, 'task': self.get_task(task_id), 'audit': audit}

    def control_task(self, task_id: str, action: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if action == 'pause':
            if task['state'] in ('completed', 'cancelled'):
                raise ValueError(f'Cannot pause task in terminal state {task["state"]}')
            new_state = 'paused'
        elif action == 'resume':
            if task['state'] == 'cancelled':
                raise ValueError('CANCELLED_TASK_BLOCKED: cannot resume a cancelled task')
            new_state = 'queued'
        elif action == 'cancel':
            if task['assigned_agent'] and task['fencing_token'] is not None:
                try:
                    self.handoffs.release_lease(task['resource_id'], task['assigned_agent'], task['fencing_token'])
                except RuntimeError:
                    pass
            new_state = 'cancelled'
        else:
            raise ValueError(f'Unknown control action: {action}')
        with self._lock, self._db:
            self._db.execute('UPDATE infinity_tasks SET state=?, updated_at=? WHERE task_id=?', (new_state, time.time(), task_id))
        return self.get_task(task_id)

    # ---- Watchdog, Incidents & Self-Development ----

    def record_incident(
        self,
        *,
        source: str,
        severity: str,
        recoverable: bool,
        summary: str,
        evidence: dict[str, Any],
        recovery_action: str | None = None,
        create_repair_task: bool = True,
        target_files: list[str] | None = None,
    ) -> dict[str, Any]:
        """Preserve original failure evidence (never hide failures) and optionally create repair task + self-dev proposal."""
        inc_id = 'inc-' + uuid.uuid4().hex[:12]
        repair_task_id = None
        proposal_id = None
        if create_repair_task:
            repair_task_id = 'repair-' + inc_id
            self.create_task(
                repair_task_id,
                f'Repair incident {inc_id}: {summary}',
                [{'id': f'fix-{inc_id}', 'kind': 'artifact'}],
                priority=90 if severity in ('high', 'critical') else 60,
                requires_llm=True,
            )
            if target_files:
                try:
                    prop = self.self_dev.create_proposal(
                        incident_id=inc_id,
                        diagnosis=summary,
                        spec={'repair_task_id': repair_task_id, 'severity': severity},
                        target_files=target_files,
                    )
                    proposal_id = prop['proposal_id']
                except ValueError:
                    # Security-protected files remain blocked from autonomous self-dev proposals
                    proposal_id = 'BLOCKED_SECURITY_FILE'
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO infinity_incidents(
                    incident_id, source, severity, recoverable, summary, evidence_json,
                    recovery_action, repair_task_id, proposal_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (inc_id, source, severity, 1 if recoverable else 0, summary,
                 json.dumps(evidence, sort_keys=True), recovery_action, repair_task_id, proposal_id, now),
            )
        return {
            'incident_id': inc_id,
            'source': source,
            'severity': severity,
            'recoverable': recoverable,
            'summary': summary,
            'repair_task_id': repair_task_id,
            'proposal_id': proposal_id,
        }

    def record_decision(self, summary: str, rationale: str, author: str = 'supervisor') -> dict[str, Any]:
        did = 'dec-' + uuid.uuid4().hex[:10]
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO infinity_decisions(decision_id, summary, rationale, author, created_at) VALUES (?, ?, ?, ?, ?)',
                (did, summary, rationale, author, now),
            )
        return {'decision_id': did, 'summary': summary, 'rationale': rationale, 'author': author, 'created_at': now}

    def heartbeat(self, pid: int, state: str = 'RUNNING', restarts: int = 0) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO infinity_heartbeats(supervisor_pid, started_at, last_heartbeat, state, restarts)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(supervisor_pid) DO UPDATE SET last_heartbeat=excluded.last_heartbeat, state=excluded.state, restarts=excluded.restarts''',
                (int(pid), now, now, state, int(restarts)),
            )
        return {'supervisor_pid': int(pid), 'last_heartbeat': now, 'state': state, 'restarts': int(restarts)}

    def status(self, *, api_available: bool = False) -> dict[str, Any]:
        tasks = self.list_tasks()
        agents = self.list_agents()
        with self._lock:
            incidents = self._db.execute('SELECT COUNT(*) FROM infinity_incidents').fetchone()[0]
            hb_row = self._db.execute(
                'SELECT supervisor_pid, started_at, last_heartbeat, state, restarts FROM infinity_heartbeats ORDER BY last_heartbeat DESC LIMIT 1'
            ).fetchone()
        return {
            'schema_version': '1.0',
            'continuity': self.continuity_level(api_available=api_available),
            'agents': agents,
            'tasks_summary': {
                'total': len(tasks),
                'running': sum(1 for t in tasks if t['state'] == 'running'),
                'queued': sum(1 for t in tasks if t['state'] == 'queued'),
                'paused': sum(1 for t in tasks if t['state'] == 'paused'),
                'completed': sum(1 for t in tasks if t['state'] == 'completed'),
                'cancelled': sum(1 for t in tasks if t['state'] == 'cancelled'),
            },
            'incidents_recorded': incidents,
            'evolution': self.evolution.summary(),
            'last_supervisor_heartbeat': (
                {'pid': hb_row[0], 'started_at': hb_row[1], 'last_heartbeat': hb_row[2], 'state': hb_row[3], 'restarts': hb_row[4]}
                if hb_row else None
            ),
        }

    # ---- Derived Shared Engineering Memory Views ----

    def export_shared_views(self, output_dir: str | Path, *, api_available: bool = False) -> dict[str, str]:
        """Generate all 8 derived views from authoritative SQLite state (never parallel authorities)."""
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        st = self.status(api_available=api_available)
        tasks = self.list_tasks()
        agents = self.list_agents()
        with self._lock:
            decisions = [
                {'decision_id': r[0], 'summary': r[1], 'rationale': r[2], 'author': r[3], 'created_at': r[4]}
                for r in self._db.execute('SELECT decision_id, summary, rationale, author, created_at FROM infinity_decisions ORDER BY created_at DESC LIMIT 50')
            ]
            incidents = [
                {'incident_id': r[0], 'source': r[1], 'severity': r[2], 'summary': r[3], 'repair_task_id': r[4], 'created_at': r[5]}
                for r in self._db.execute('SELECT incident_id, source, severity, summary, repair_task_id, created_at FROM infinity_incidents ORDER BY created_at DESC LIMIT 50')
            ]

        files: dict[str, str] = {}

        def _write_json(name: str, payload: Any):
            p = out / name
            p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
            files[name] = str(p)

        _write_json('PROJECT-STATE.json', {'derived_from': str(self.state_path), 'status': st, 'decisions': decisions, 'incidents': incidents})
        _write_json('REQUIREMENTS.json', {'requirements_by_task': {t['task_id']: t['requirements'] for t in tasks}})
        _write_json('TASK-QUEUE.json', {'tasks': tasks})
        _write_json('AGENT-STATUS.json', {'continuity': st['continuity'], 'agents': agents})
        _write_json('CHECKPOINT.json', {
            'checkpoints': [
                {'task_id': t['task_id'], 'state': t['state'], 'assigned_agent': t['assigned_agent'],
                 'fencing_token': t['fencing_token'], 'checkpoint_sha256': t['checkpoint_sha256'],
                 'confirmed_artifacts': t['confirmed_artifacts'], 'unknown_operations': t['unknown_operations']}
                for t in tasks
            ]
        })
        _write_json('VERIFIED-RESULTS.json', {'verified_tasks': [t for t in tasks if t['verified']]})

        handoff_lines = [
            '# Project Infinity — Derived Multi-Agent Handoff',
            '',
            f'- **Continuity Mode**: `{st["continuity"]["mode"]}` (Level {st["continuity"]["level"]})',
            f'- **Authoritative DB**: `{self.state_path}`',
            '',
            '## Active & Pending Tasks',
        ]
        for t in tasks:
            if t['state'] in ('running', 'queued', 'paused', 'blocked'):
                handoff_lines.append(
                    f"- `{t['task_id']}` [{t['state']}] owner=`{t['assigned_agent']}` token=`{t['fencing_token']}`: {t['objective']}"
                )
        p_ho = out / 'HANDOFF.md'
        p_ho.write_text('\n'.join(handoff_lines) + '\n', encoding='utf-8')
        files['HANDOFF.md'] = str(p_ho)

        next_lines = ['# Next Actions (Derived from Engineering Supervisor)', '']
        pending = [t for t in tasks if t['state'] in ('queued', 'running')]
        if not pending:
            next_lines.append('- No pending tasks in queue; deterministic watchdog & soak monitoring active.')
        else:
            for t in pending:
                next_lines.append(f"- `{t['task_id']}` (priority {t['priority']}, state `{t['state']}`): {t['objective']}")
        p_na = out / 'NEXT-ACTIONS.md'
        p_na.write_text('\n'.join(next_lines) + '\n', encoding='utf-8')
        files['NEXT-ACTIONS.md'] = str(p_na)
        return files
