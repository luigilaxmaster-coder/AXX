"""Resident Autopilot scheduler for AXX OMNIS.

Executes authorized missions across the unified cycle:
OBSERVE -> UNDERSTAND -> RECONCILE -> PRIORITIZE -> PLAN -> AUTHORIZE ->
EXECUTE/DELEGATE -> VERIFY -> LEARN -> CHECKPOINT.

Safety invariants:
- Deliberately cancelled missions are never auto-reactivated.
- Full autonomy never equates to unlimited permissions or bypassed budgets.
- Stall detection halts non-progressing missions to prevent infinite inference loops.
- Human interactions take priority over autonomous ticks.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

VALID_STATES = (
    'pending',
    'running',
    'paused',
    'stalled',
    'completed',
    'cancelled',
    'budget_exhausted',
)


class AutopilotEngine:
    def __init__(self, state_path: str | Path, *, poll_interval_s: float = 2.0):
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.poll_interval_s = max(0.05, float(poll_interval_s))
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._human_busy = threading.Event()
        self._step_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.execute('PRAGMA journal_mode=WAL')
        self._init_schema()

    def _init_schema(self):
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_autopilot_missions (
                    mission_id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    requirements_json TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 50,
                    state TEXT NOT NULL DEFAULT 'pending',
                    budget_usd REAL NOT NULL DEFAULT 0.25,
                    spent_usd REAL NOT NULL DEFAULT 0.0,
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    owner_agent TEXT,
                    authorizations_json TEXT NOT NULL DEFAULT '[]',
                    max_iterations INTEGER NOT NULL DEFAULT 10,
                    iterations INTEGER NOT NULL DEFAULT 0,
                    stall_threshold INTEGER NOT NULL DEFAULT 3,
                    no_progress_streak INTEGER NOT NULL DEFAULT 0,
                    stop_conditions_json TEXT NOT NULL DEFAULT '{}',
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    next_action_json TEXT,
                    checkpoint_sha256 TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_autopilot_ticks (
                    tick_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mission_id TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')

    def close(self):
        self.stop_resident()
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def set_human_busy(self, busy: bool):
        if busy:
            self._human_busy.set()
        else:
            self._human_busy.clear()

    def create_mission(
        self,
        mission_id: str,
        objective: str,
        requirements: list[dict[str, Any]],
        *,
        priority: int = 50,
        budget_usd: float = 0.25,
        dependencies: list[str] | None = None,
        owner_agent: str | None = None,
        authorizations: list[str] | None = None,
        max_iterations: int = 10,
        stall_threshold: int = 3,
        stop_conditions: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not mission_id or not objective:
            raise ValueError('mission_id and objective are required')
        if budget_usd < 0 or max_iterations < 1 or stall_threshold < 1:
            raise ValueError('Invalid mission budget or iteration bounds')
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO omnis_autopilot_missions(
                    mission_id, objective, requirements_json, priority, state,
                    budget_usd, spent_usd, dependencies_json, owner_agent,
                    authorizations_json, max_iterations, iterations,
                    stall_threshold, no_progress_streak, stop_conditions_json,
                    evidence_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, 0.0, ?, ?, ?, ?, 0, ?, 0, ?, '[]', ?, ?)''',
                (
                    mission_id,
                    objective,
                    json.dumps(requirements, sort_keys=True),
                    int(priority),
                    float(budget_usd),
                    json.dumps(dependencies or []),
                    owner_agent,
                    json.dumps(sorted(set(authorizations or []))),
                    int(max_iterations),
                    int(stall_threshold),
                    json.dumps(stop_conditions or {}),
                    now,
                    now,
                ),
            )
        return self.get_mission(mission_id)

    def get_mission(self, mission_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(
                'SELECT * FROM omnis_autopilot_missions WHERE mission_id=?',
                (mission_id,),
            ).fetchone()
            if not row:
                raise KeyError(f'Unknown mission: {mission_id}')
            cols = [d[0] for d in self._db.execute('SELECT * FROM omnis_autopilot_missions LIMIT 0').description]
            raw = dict(zip(cols, row))
        return {
            'mission_id': raw['mission_id'],
            'objective': raw['objective'],
            'requirements': json.loads(raw['requirements_json']),
            'priority': raw['priority'],
            'state': raw['state'],
            'budget_usd': raw['budget_usd'],
            'spent_usd': raw['spent_usd'],
            'dependencies': json.loads(raw['dependencies_json']),
            'owner_agent': raw['owner_agent'],
            'authorizations': json.loads(raw['authorizations_json']),
            'max_iterations': raw['max_iterations'],
            'iterations': raw['iterations'],
            'stall_threshold': raw['stall_threshold'],
            'no_progress_streak': raw['no_progress_streak'],
            'stop_conditions': json.loads(raw['stop_conditions_json']),
            'evidence': json.loads(raw['evidence_json']),
            'next_action': json.loads(raw['next_action_json']) if raw['next_action_json'] else None,
            'checkpoint_sha256': raw['checkpoint_sha256'],
            'created_at': raw['created_at'],
            'updated_at': raw['updated_at'],
        }

    def list_missions(self, states: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if states:
                ph = ','.join('?' for _ in states)
                ids = [r[0] for r in self._db.execute(
                    f'SELECT mission_id FROM omnis_autopilot_missions WHERE state IN ({ph}) ORDER BY priority DESC, created_at ASC',
                    states,
                )]
            else:
                ids = [r[0] for r in self._db.execute(
                    'SELECT mission_id FROM omnis_autopilot_missions ORDER BY priority DESC, created_at ASC'
                )]
        return [self.get_mission(mid) for mid in ids]

    def pause_mission(self, mission_id: str) -> dict[str, Any]:
        m = self.get_mission(mission_id)
        if m['state'] in ('completed', 'cancelled'):
            raise ValueError(f'Cannot pause mission in terminal state {m["state"]}')
        return self._set_state(mission_id, 'paused')

    def resume_mission(self, mission_id: str) -> dict[str, Any]:
        m = self.get_mission(mission_id)
        if m['state'] == 'cancelled':
            raise ValueError('Cancelled missions cannot be reactivated automatically')
        if m['state'] not in ('paused', 'stalled'):
            raise ValueError(f'Mission in state {m["state"]} cannot be resumed')
        with self._lock, self._db:
            self._db.execute(
                'UPDATE omnis_autopilot_missions SET state=?, no_progress_streak=0, updated_at=? WHERE mission_id=?',
                ('pending', time.time(), mission_id),
            )
        self._record_tick(mission_id, 'AUTHORIZE', 'resumed', {})
        return self.get_mission(mission_id)

    def cancel_mission(self, mission_id: str) -> dict[str, Any]:
        return self._set_state(mission_id, 'cancelled')

    def _set_state(self, mission_id: str, state: str) -> dict[str, Any]:
        if state not in VALID_STATES:
            raise ValueError(f'Invalid mission state: {state}')
        with self._lock, self._db:
            self._db.execute(
                'UPDATE omnis_autopilot_missions SET state=?, updated_at=? WHERE mission_id=?',
                (state, time.time(), mission_id),
            )
        return self.get_mission(mission_id)

    def _dependencies_satisfied(self, deps: list[str]) -> bool:
        for dep_id in deps:
            try:
                if self.get_mission(dep_id)['state'] != 'completed':
                    return False
            except KeyError:
                return False
        return True

    def _record_tick(self, mission_id: str, phase: str, outcome: str, detail: dict[str, Any]):
        with self._lock, self._db:
            self._db.execute(
                'INSERT INTO omnis_autopilot_ticks(mission_id, phase, outcome, detail_json, created_at) VALUES (?, ?, ?, ?, ?)',
                (mission_id, phase, outcome, json.dumps(detail, sort_keys=True), time.time()),
            )

    def step_once(self, **callbacks) -> dict[str, Any]:
        """Run one bounded cycle; a mission can take minutes, so a second caller never steps over it."""
        if not self._step_lock.acquire(blocking=False):
            return {'acted': False, 'reason': 'busy'}
        try:
            return self._step(**callbacks)
        finally:
            self._step_lock.release()

    def space_callbacks(self, spaces, missions) -> dict[str, Callable]:
        """Run each mission once as a real Space mission: its own folder, a team of Acts, visible in Spaces."""
        def planner(mission, _observed):
            with self._lock:
                last = self._db.execute(
                    "SELECT outcome FROM omnis_autopilot_ticks WHERE mission_id=? AND outcome IN ('delegated', 'finished', 'resumed') "
                    'ORDER BY tick_id DESC LIMIT 1', (mission['mission_id'],)).fetchone()
            # A run that ended, or that a restart cut short, is repeated only when the owner resumes it.
            return {'id': 'space-mission'} if last is None or last[0] == 'resumed' else None

        def executor(mission, _action):
            mid, objective = mission['mission_id'], mission['objective']
            wanted = '; '.join(str(r.get('description') or r.get('path') or '') for r in mission['requirements'] if isinstance(r, dict))
            instruction = objective + (f'\nDebe quedar cumplido: {wanted}' if wanted and wanted != objective else '')
            suggested = spaces.suggest({'instruction': objective[:8000]})
            members = list(dict.fromkeys(['ATLAS', *suggested['member_act_ids'], 'FORGE', 'MUSE', 'SCOUT', 'SENTINEL']))
            spaces.listing()  # settles a previous run, which changes the Space's revision
            space = spaces.create({'owner_act_id': 'ATLAS', 'member_act_ids': members, 'space_type': 'TEAM',
                                   'display_name': suggested['display_name'], 'idempotency_key': ('autopilot:' + mid)[:160]})
            self._record_tick(mid, 'EXECUTE', 'delegated', {'space_id': space['space_id']})
            try:
                run_id = spaces.run(space['space_id'], {'instruction': instruction[:8000], 'revision': space['revision'], 'tools': True},
                                    budget_usd=mission['budget_usd'] - mission['spent_usd'])['mission']['mission_id']
            except ValueError as exc:
                return {'progressed': False, 'status': 'failed', 'space_id': space['space_id'], 'error': str(exc)[:300], 'cost_usd': 0.0}
            paused = False
            while (run := missions.get_mission(run_id))['status'] == 'running':
                state = self.get_mission(mid)['state']
                if self._stop_event.is_set() or state == 'cancelled':
                    missions.cancel_mission(run_id)
                    if self._stop_event.is_set():
                        break
                elif (state == 'paused') != paused:
                    paused = not paused
                    (missions.pause_mission if paused else missions.resume_mission)(run_id)
                self._stop_event.wait(min(self.poll_interval_s, .5))
            result = run['result'] or {}
            self._record_tick(mid, 'EXECUTE', 'finished', {'run_id': run_id, 'status': run['status']})
            return {'progressed': run['status'] == 'completed', 'status': run['status'], 'run_id': run_id,
                    'space_id': space['space_id'], 'folder': space['workspace_root'], 'error': result.get('error'),
                    'cost_usd': (result.get('budget_state') or {}).get('spent_usd', 0.0)}

        def verifier(mission):
            last = (mission['evidence'] or [{}])[-1].get('result') or {}
            # The mission engine only reports 'completed' once every Act, SENTINEL included, has passed.
            return {'goal_verified': last.get('status') == 'completed' and mission['state'] != 'cancelled', **last}

        return {'planner': planner, 'executor': executor, 'verifier': verifier}

    def _step(
        self,
        *,
        observer: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        planner: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None] | None = None,
        executor: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
        verifier: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        learner: Callable[[dict[str, Any], dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Run one bounded Autopilot cycle across the highest-priority eligible mission."""
        if self._human_busy.is_set():
            return {'acted': False, 'reason': 'human_priority'}

        candidates = self.list_missions(states=('pending', 'running'))
        mission = next((m for m in candidates if self._dependencies_satisfied(m['dependencies'])), None)
        if not mission:
            return {'acted': False, 'reason': 'no_runnable_mission'}

        mid = mission['mission_id']
        if mission['spent_usd'] >= mission['budget_usd']:
            self._set_state(mid, 'budget_exhausted')
            self._record_tick(mid, 'AUTHORIZE', 'budget_exhausted', {'spent_usd': mission['spent_usd']})
            return {'acted': True, 'mission_id': mid, 'state': 'budget_exhausted'}
        if mission['iterations'] >= mission['max_iterations']:
            self._set_state(mid, 'stalled')
            self._record_tick(mid, 'RECONCILE', 'max_iterations_reached', {'iterations': mission['iterations']})
            return {'acted': True, 'mission_id': mid, 'state': 'stalled'}

        self._set_state(mid, 'running')
        obs = observer(mission) if observer else {'status': 'nominal'}
        self._record_tick(mid, 'OBSERVE', 'ok', obs)

        # Pre-check verifier: if already satisfied, complete immediately without unnecessary work.
        if verifier:
            pre_v = verifier(mission)
            if pre_v.get('goal_verified') is True:
                return self._complete_mission(mid, pre_v, learner)

        action = planner(mission, obs) if planner else None
        if not action:
            return self._record_no_progress(mid, 'PLAN', {'reason': 'no_action_planned'})

        # Authorization gate: required_scope must be explicitly present in mission authorizations.
        req_scope = action.get('required_authorization')
        if req_scope and req_scope not in mission['authorizations']:
            self._set_state(mid, 'paused')
            self._record_tick(mid, 'AUTHORIZE', 'blocked_missing_authorization', {'required': req_scope})
            return {'acted': True, 'mission_id': mid, 'state': 'paused', 'blocked_authorization': req_scope}

        est_cost = float(action.get('estimated_cost_usd', 0.0) or 0.0)
        if mission['spent_usd'] + est_cost > mission['budget_usd']:
            self._set_state(mid, 'budget_exhausted')
            self._record_tick(mid, 'AUTHORIZE', 'budget_cap_exceeded', {'estimated_cost_usd': est_cost})
            return {'acted': True, 'mission_id': mid, 'state': 'budget_exhausted'}

        exec_res = executor(mission, action) if executor else {'progressed': False, 'cost_usd': 0.0}
        cost_usd = float(exec_res.get('cost_usd', est_cost) or 0.0)
        progressed = bool(exec_res.get('progressed', False))
        new_evidence = [*mission['evidence'], {'iteration': mission['iterations'] + 1, 'action': action.get('id'), 'result': exec_res}]
        checkpoint_sha = hashlib.sha256(json.dumps(new_evidence, sort_keys=True).encode()).hexdigest()

        with self._lock, self._db:
            self._db.execute(
                '''UPDATE omnis_autopilot_missions
                   SET iterations = iterations + 1,
                       spent_usd = spent_usd + ?,
                       no_progress_streak = CASE WHEN ? THEN 0 ELSE no_progress_streak + 1 END,
                       evidence_json = ?,
                       next_action_json = ?,
                       checkpoint_sha256 = ?,
                       updated_at = ?
                   WHERE mission_id = ?''',
                (cost_usd, 1 if progressed else 0, json.dumps(new_evidence), json.dumps(action), checkpoint_sha, time.time(), mid),
            )
        self._record_tick(mid, 'EXECUTE', 'progressed' if progressed else 'no_progress', exec_res)

        updated = self.get_mission(mid)
        if verifier:
            v_res = verifier(updated)
            self._record_tick(mid, 'VERIFY', 'verified' if v_res.get('goal_verified') else 'pending', v_res)
            if v_res.get('goal_verified') is True:
                return self._complete_mission(mid, v_res, learner)

        if updated['no_progress_streak'] >= updated['stall_threshold']:
            self._set_state(mid, 'stalled')
            self._record_tick(mid, 'CHECKPOINT', 'stalled', {'no_progress_streak': updated['no_progress_streak']})
            return {'acted': True, 'mission_id': mid, 'state': 'stalled', 'checkpoint_sha256': checkpoint_sha}

        return {'acted': True, 'mission_id': mid, 'state': 'running', 'progressed': progressed, 'checkpoint_sha256': checkpoint_sha}

    def _record_no_progress(self, mission_id: str, phase: str, detail: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE omnis_autopilot_missions
                   SET iterations = iterations + 1,
                       no_progress_streak = no_progress_streak + 1,
                       updated_at = ?
                   WHERE mission_id = ?''',
                (time.time(), mission_id),
            )
        m = self.get_mission(mission_id)
        if m['no_progress_streak'] >= m['stall_threshold']:
            self._set_state(mission_id, 'stalled')
        self._record_tick(mission_id, phase, 'no_progress', detail)
        return {'acted': True, 'mission_id': mission_id, 'state': self.get_mission(mission_id)['state']}

    def _complete_mission(self, mission_id: str, verification: dict[str, Any], learner: Callable | None) -> dict[str, Any]:
        self._set_state(mission_id, 'completed')
        m = self.get_mission(mission_id)
        if learner:
            learner(m, verification)
            self._record_tick(mission_id, 'LEARN', 'recorded', {'checkpoint_sha256': m['checkpoint_sha256']})
        self._record_tick(mission_id, 'CHECKPOINT', 'completed', verification)
        return {'acted': True, 'mission_id': mission_id, 'state': 'completed', 'verification': verification}

    def start_resident(self, **callbacks):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop_event.clear()

            def _loop():
                while not self._stop_event.is_set():
                    try:
                        self.step_once(**callbacks)
                    except Exception:
                        pass
                    self._stop_event.wait(self.poll_interval_s)

            self._thread = threading.Thread(target=_loop, name='axx-omnis-autopilot', daemon=True)
            self._thread.start()

    def stop_resident(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
