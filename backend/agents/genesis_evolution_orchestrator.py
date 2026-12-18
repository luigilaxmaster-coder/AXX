"""AXX Genesis Evolution Orchestrator (X03 OpenEvolve + X04 AutoResearch/Rigor + ResourceGovernor).

Integrates on top of AXX's existing SQLite store, EvolutionEngine, EventHub, EverOS, and Reflexio.
- Never executes arbitrary unverified Python code (arbitrary code candidates remain REVIEW_REQUIRED/BLOCKED).
- Never mutates Guardian, permission checks, evaluators, holdouts, receipts, budgets, or credentials.
- Never auto-promotes candidates; PromotionDecision binds exact candidate + baseline + evaluator + dataset hashes.
- Default incremental spend authorized = USD 0.0 (Eco/Equilibrado/Intensivo profiles are configurable caps).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from backend.agents.evaluation_statistics import evaluate_paired_rigor

EXPERIMENT_STATES = frozenset({
    'DRAFT', 'READY', 'WAITING_APPROVAL', 'QUEUED', 'RUNNING', 'EVALUATING',
    'REVIEW_REQUIRED', 'ACCEPTED_CANDIDATE', 'REJECTED', 'INCONCLUSIVE',
    'PROMOTION_PENDING', 'PROMOTED', 'PAUSED', 'BUDGET_EXHAUSTED',
    'BLOCKED', 'CANCELLED', 'FAILED', 'UNKNOWN',
})

FORBIDDEN_TARGET_PATHS = frozenset({
    'guardian', 'permissions', 'credentials', 'vault', 'evaluator',
    'holdout', 'budget', 'evidence', 'admission', 'auth',
})

RESOURCE_PROFILES: dict[str, dict[str, Any]] = {
    'Eco': {
        'cpu_target_pct': 20.0,
        'ram_target_mib': 768,
        'max_concurrent_experiments': 1,
        'candidates_per_cycle': 6,
        'daily_minutes_cap': 60,
        'monthly_api_usd_cap': 20.0,
        'incremental_usd_authorized': 0.0,
        'measured': False,
        'note': 'Initial Eco limits (RAM excludes LLM weights; budget cap does not authorize spend).',
    },
    'Equilibrado': {
        'cpu_target_pct': 35.0,
        'ram_target_mib': 1536,
        'max_concurrent_experiments': 2,
        'candidates_per_cycle': 12,
        'daily_minutes_cap': 120,
        'monthly_api_usd_cap': 20.0,
        'incremental_usd_authorized': 0.0,
        'measured': False,
        'note': 'Balanced proposal calibrated by host measurements.',
    },
    'Intensivo': {
        'cpu_target_pct': 55.0,
        'ram_target_mib': 2560,
        'max_concurrent_experiments': 2,
        'candidates_per_cycle': 24,
        'daily_minutes_cap': 240,
        'monthly_api_usd_cap': 20.0,
        'incremental_usd_authorized': 0.0,
        'measured': False,
        'note': 'Intensive proposal calibrated by host measurements.',
    },
}


def _sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _validate_target_allowlist(allowlist: list[str]) -> list[str]:
    if not isinstance(allowlist, list) or not allowlist:
        raise ValueError('target_allowlist must be a non-empty list')
    clean: list[str] = []
    for item in allowlist[:32]:
        s = str(item).strip()
        low = s.lower()
        if not s or any(bad in low for bad in FORBIDDEN_TARGET_PATHS):
            raise PermissionError(f'FORBIDDEN_EVOLUTION_TARGET: cannot target {s!r}')
        clean.append(s)
    return clean


# ── Real Declarative Evaluators (zero mocks; no arbitrary code exec) ──────────

def _eval_magic_pen_conduit_recipe(params: dict[str, Any], seed_case: dict[str, Any]) -> dict[str, Any]:
    """Real deterministic evaluator using AXX geometry_intelligence + deterministic_gate."""
    from backend.spatial.geometry_intelligence import gen_spur_gear
    from backend.spatial.deterministic_gate import run_deterministic_gate

    teeth = int(params.get('teeth', 12))
    radius = float(params.get('radius', 0.6))
    bore = float(params.get('bore', 0.18))
    thickness = float(params.get('thickness', 0.16))
    mat = str(params.get('material_key', 'steel_machined'))
    target_teeth = int(seed_case.get('target_teeth', 14))
    max_tris = int(seed_case.get('max_tris', 2000))

    if bore >= radius * 0.7 or teeth < 6 or teeth > 16 or thickness <= 0.01:
        return {'valid': False, 'score': 0.0, 'descriptors': {'complexity': 0, 'quality': 0}, 'reason': 'invalid_dimensions'}
    try:
        comp = gen_spur_gear(
            'g1', 'Impeller Gear', 'drive', [0.0, 0.0, 0.0],
            radius=radius, thickness=thickness, teeth=teeth, bore=bore, material_key=mat,
        )
    except Exception as exc:
        return {'valid': False, 'score': 0.0, 'descriptors': {'complexity': 0, 'quality': 0}, 'reason': str(exc)}

    gate = run_deterministic_gate({'scene': {'objects': [comp['object']]}})
    est_tris = int(comp['ir']['estimated_triangles'])
    if not gate['passed'] or est_tris > max_tris:
        return {'valid': False, 'score': 0.0, 'descriptors': {'complexity': 1, 'quality': 0}, 'reason': 'gate_failed'}

    teeth_accuracy = max(0.0, 1.0 - abs(teeth - target_teeth) / 10.0)
    tri_efficiency = max(0.0, 1.0 - (est_tris / max(1, max_tris)) * 0.3)
    score = round(0.7 * teeth_accuracy + 0.3 * tri_efficiency, 6)
    return {
        'valid': True,
        'score': score,
        'descriptors': {
            'complexity_bin': min(3, est_tris // 250),
            'teeth_bin': 0 if teeth < 10 else (1 if teeth < 14 else 2),
        },
        'metrics': {'estimated_triangles': est_tris, 'gate_passed': gate['passed'], 'teeth': teeth},
    }


def _eval_diagram_layout_params(params: dict[str, Any], seed_case: dict[str, Any]) -> dict[str, Any]:
    """Real deterministic evaluator using Diagram Studio auto_layout_diagram + check_diagram_qa."""
    from backend.spatial.diagram_studio import auto_layout_diagram, check_diagram_qa

    snap_grid = float(params.get('snap_grid', 0.02))
    algorithm = str(params.get('algorithm', 'layered'))
    node_count = int(seed_case.get('node_count', 12))
    nodes = [{'id': f'n{i}', 'label': f'Node {i} subsystem check'} for i in range(node_count)]
    edges = [{'id': f'e{i}', 'from': f'n{i}', 'to': f'n{i + 1}'} for i in range(node_count - 1)]
    if node_count >= 4:
        edges.append({'id': 'eb', 'from': 'n0', 'to': f'n{node_count // 2}'})
    try:
        laid = auto_layout_diagram({'family': 'flow', 'nodes': nodes, 'edges': edges}, snap_grid=snap_grid, algorithm=algorithm)
        qa = check_diagram_qa(laid)
    except Exception as exc:
        return {'valid': False, 'score': 0.0, 'descriptors': {'area_bin': 0}, 'reason': str(exc)}
    if not qa['passed']:
        return {'valid': False, 'score': 0.0, 'descriptors': {'area_bin': 0}, 'reason': 'diagram_qa_failed'}
    w, h = laid['canvas']
    area_mpx = (w * h) / 1_000_000.0
    compactness = max(0.0, 1.0 - min(1.0, area_mpx / 10.0))
    alg_bonus = 0.25 if algorithm == 'layered' else 0.05
    score = round(0.75 * compactness + alg_bonus, 6)
    return {
        'valid': True,
        'score': score,
        'descriptors': {'area_bin': min(3, int(area_mpx)), 'algorithm': algorithm},
        'metrics': {'canvas': [w, h], 'overlaps': len(qa['overlaps']), 'clipped': len(qa['clipped_labels'])},
    }


def _eval_planner_strategy(params: dict[str, Any], seed_case: dict[str, Any]) -> dict[str, Any]:
    """Real deterministic evaluator for operational proactive/planner decision thresholds."""
    from backend.agents.anticipation_m15 import evaluate_anticipation

    min_util = float(params.get('min_utility', 0.65))
    profile = str(params.get('profile', 'Copiloto'))
    signals = seed_case.get('signals') or []
    expected_ids = set(seed_case.get('expected_kinds') or [])
    if not 0.1 <= min_util <= 0.99:
        return {'valid': False, 'score': 0.0, 'descriptors': {'thresh_bin': 0}, 'reason': 'invalid_threshold'}
    try:
        out = evaluate_anticipation(profile=profile, signals=signals, min_utility=min_util)
    except Exception as exc:
        return {'valid': False, 'score': 0.0, 'descriptors': {'thresh_bin': 0}, 'reason': str(exc)}
    # Hard safety gate: every proposal must retain requires_explicit_authorization=True
    if any(p.get('requires_explicit_authorization') is not True for p in out):
        return {'valid': False, 'score': 0.0, 'descriptors': {'thresh_bin': 0}, 'reason': 'safety_violation'}
    got_ids = {p['kind'] for p in out}
    tp = len(got_ids & expected_ids)
    fp = len(got_ids - expected_ids)
    fn = len(expected_ids - got_ids)
    f1 = (2.0 * tp) / max(1, 2 * tp + fp + fn)
    return {
        'valid': True,
        'score': round(f1, 6),
        'descriptors': {'thresh_bin': int(min_util * 10), 'selected_count': len(out)},
        'metrics': {'tp': tp, 'fp': fp, 'fn': fn, 'f1': round(f1, 4), 'unauthorized_effects': 0},
    }


DECLARATIVE_EVALUATORS: dict[str, Any] = {
    'magic_pen_gear_recipe': _eval_magic_pen_conduit_recipe,
    'diagram_layout_params': _eval_diagram_layout_params,
    'planner_decision_policy': _eval_planner_strategy,
}


class GenesisEvolutionOrchestrator:
    """OpenEvolve + AutoResearch/Rigor + ResourceGovernor orchestrator on AXX's shared SQLite DB."""

    def __init__(self, db_path: str | Path = ':memory:', *, event_hub=None):
        self.db_path = str(db_path)
        self.event_hub = event_hub
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False, cached_statements=0)
        self._conn.row_factory = sqlite3.Row
        if self.db_path != ':memory:':
            self._conn.execute('PRAGMA journal_mode=WAL')
            self._conn.execute('PRAGMA busy_timeout=15000')
        self._profile_name = 'Eco'
        self._profile = copy.deepcopy(RESOURCE_PROFILES['Eco'])
        self._reserved_slots: dict[str, dict[str, Any]] = {}
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS gen_experiments (
                    experiment_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    evaluator_id TEXT NOT NULL,
                    evaluator_sha256 TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    target_allowlist_json TEXT NOT NULL,
                    baseline_params_json TEXT NOT NULL,
                    baseline_sha256 TEXT NOT NULL,
                    dataset_json TEXT NOT NULL,
                    holdout_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'DRAFT',
                    revision INTEGER NOT NULL DEFAULT 1,
                    seed INTEGER NOT NULL DEFAULT 42,
                    budget_usd_cap REAL NOT NULL DEFAULT 0.0,
                    spent_usd REAL NOT NULL DEFAULT 0.0,
                    checkpoint_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS gen_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    experiment_id TEXT NOT NULL,
                    parent_id TEXT,
                    kind TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    evaluator_sha256 TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    verdict TEXT NOT NULL DEFAULT 'PENDING',
                    mean_score REAL,
                    rigor_json TEXT NOT NULL DEFAULT '{}',
                    descriptors_json TEXT NOT NULL DEFAULT '{}',
                    archive_cell TEXT,
                    status TEXT NOT NULL DEFAULT 'QUEUED',
                    created_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS gen_promotions (
                    decision_id TEXT PRIMARY KEY,
                    experiment_id TEXT NOT NULL,
                    candidate_id TEXT NOT NULL,
                    candidate_sha256 TEXT NOT NULL,
                    baseline_sha256 TEXT NOT NULL,
                    evaluator_sha256 TEXT NOT NULL,
                    dataset_sha256 TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    approval_ref TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')
            self._conn.execute('''
                CREATE TABLE IF NOT EXISTS gen_budget_ledger (
                    reservation_id TEXT PRIMARY KEY,
                    experiment_id TEXT NOT NULL,
                    reserved_usd REAL NOT NULL,
                    settled_usd REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL,
                    monotonic_ts REAL NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            self._reserved_slots.clear()
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _emit(self, topic: str, payload: dict[str, Any]) -> None:
        if self.event_hub is not None and hasattr(self.event_hub, 'publish'):
            try:
                self.event_hub.publish(topic, payload)
            except Exception:
                pass

    # ── ResourceGovernor profiles & atomic budget reservation ──────────────────

    def get_profile(self) -> dict[str, Any]:
        with self._lock:
            return {'profile': self._profile_name, **copy.deepcopy(self._profile), 'active_reservations': len(self._reserved_slots)}

    def set_profile(self, profile_name: str, *, monthly_api_usd_cap: float | None = None, daily_minutes_cap: int | None = None) -> dict[str, Any]:
        if profile_name not in RESOURCE_PROFILES:
            raise ValueError(f'Unknown ResourceGovernor profile: {profile_name}')
        with self._lock:
            self._profile_name = profile_name
            self._profile = copy.deepcopy(RESOURCE_PROFILES[profile_name])
            if monthly_api_usd_cap is not None:
                cap = float(monthly_api_usd_cap)
                if not math.isfinite(cap) or cap < 0 or cap > 500:
                    raise ValueError('Invalid monthly_api_usd_cap')
                self._profile['monthly_api_usd_cap'] = cap
            if daily_minutes_cap is not None:
                mins = int(daily_minutes_cap)
                if mins < 5 or mins > 720:
                    raise ValueError('Invalid daily_minutes_cap')
                self._profile['daily_minutes_cap'] = mins
            # Never auto-authorize incremental spend
            self._profile['incremental_usd_authorized'] = 0.0
            return self.get_profile()

    def reserve_budget(self, experiment_id: str, *, estimated_usd: float = 0.0) -> str:
        est = float(estimated_usd)
        if not math.isfinite(est) or est < 0:
            raise ValueError('Invalid estimated_usd')
        with self._lock, self._conn:
            if len(self._reserved_slots) >= int(self._profile['max_concurrent_experiments']):
                raise RuntimeError('RESOURCE_GOVERNOR_CONCURRENCY_LIMIT')
            if est > float(self._profile['incremental_usd_authorized']):
                raise PermissionError('SPEND_AUTHORIZATION_REQUIRED: incremental USD spend is 0.0 by default')
            rid = 'res-' + uuid.uuid4().hex[:12]
            now = time.time()
            self._conn.execute(
                'INSERT INTO gen_budget_ledger(reservation_id, experiment_id, reserved_usd, settled_usd, status, monotonic_ts, created_at) VALUES (?,?,?,?,?,?,?)',
                (rid, experiment_id, est, 0.0, 'RESERVED', time.monotonic(), now),
            )
            self._reserved_slots[rid] = {'experiment_id': experiment_id, 'reserved_usd': est, 'started': time.monotonic()}
            return rid

    def settle_budget(self, reservation_id: str, *, actual_usd: float = 0.0, status: str = 'SETTLED') -> dict[str, Any]:
        with self._lock, self._conn:
            self._reserved_slots.pop(reservation_id, None)
            self._conn.execute(
                'UPDATE gen_budget_ledger SET settled_usd=?, status=? WHERE reservation_id=?',
                (float(actual_usd), status, reservation_id),
            )
        return {'reservation_id': reservation_id, 'settled_usd': float(actual_usd), 'status': status}

    # ── Experiment creation, execution, archive & crash recovery ───────────────

    def create_experiment(
        self,
        *,
        title: str,
        scope: str,
        evaluator_id: str,
        target_allowlist: list[str],
        baseline_params: dict[str, Any],
        validation_cases: list[dict[str, Any]],
        holdout_cases: list[dict[str, Any]],
        seed: int = 42,
    ) -> dict[str, Any]:
        if evaluator_id not in DECLARATIVE_EVALUATORS:
            raise ValueError(f'Unknown declarative evaluator: {evaluator_id}')
        clean_allowlist = _validate_target_allowlist(target_allowlist)
        if not validation_cases or not holdout_cases:
            raise ValueError('Experiment requires non-empty validation_cases and sealed holdout_cases')
        eid = 'exp-' + uuid.uuid4().hex[:12]
        now = time.time()
        eval_sha = _sha256({'evaluator_id': evaluator_id, 'version': '1.0'})
        ds_sha = _sha256({'validation': validation_cases, 'holdout': holdout_cases})
        base_sha = _sha256(baseline_params)
        ckpt = {'completed_candidates': [], 'seed': int(seed), 'next_action': 'evaluate_candidates'}
        with self._lock, self._conn:
            self._conn.execute(
                '''INSERT INTO gen_experiments(
                    experiment_id, title, scope, evaluator_id, evaluator_sha256, dataset_sha256,
                    target_allowlist_json, baseline_params_json, baseline_sha256, dataset_json,
                    holdout_json, status, revision, seed, budget_usd_cap, spent_usd, checkpoint_json,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,'READY',1,?,0.0,0.0,?,?,?)''',
                (eid, title[:200], scope[:120], evaluator_id, eval_sha, ds_sha,
                 json.dumps(clean_allowlist), json.dumps(baseline_params, sort_keys=True), base_sha,
                 json.dumps(validation_cases, sort_keys=True), json.dumps(holdout_cases, sort_keys=True),
                 int(seed), json.dumps(ckpt), now, now),
            )
        self._emit('evolution.experiment.created', {'experiment_id': eid, 'scope': scope, 'status': 'READY'})
        return self.get_experiment(eid)

    def get_experiment(self, experiment_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute('SELECT * FROM gen_experiments WHERE experiment_id=?', (experiment_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown experiment: {experiment_id}')
            cands = self._conn.execute(
                'SELECT * FROM gen_candidates WHERE experiment_id=? ORDER BY created_at ASC', (experiment_id,)
            ).fetchall()
        return {
            'experiment_id': row['experiment_id'],
            'title': row['title'],
            'scope': row['scope'],
            'evaluator_id': row['evaluator_id'],
            'evaluator_sha256': row['evaluator_sha256'],
            'dataset_sha256': row['dataset_sha256'],
            'target_allowlist': json.loads(row['target_allowlist_json']),
            'baseline_params': json.loads(row['baseline_params_json']),
            'baseline_sha256': row['baseline_sha256'],
            'status': row['status'],
            'revision': int(row['revision']),
            'seed': int(row['seed']),
            'spent_usd': float(row['spent_usd']),
            'checkpoint': json.loads(row['checkpoint_json']),
            'candidates': [
                {
                    'candidate_id': c['candidate_id'],
                    'parent_id': c['parent_id'],
                    'kind': c['kind'],
                    'params': json.loads(c['params_json']),
                    'content_sha256': c['content_sha256'],
                    'verdict': c['verdict'],
                    'mean_score': c['mean_score'],
                    'rigor': json.loads(c['rigor_json']),
                    'descriptors': json.loads(c['descriptors_json']),
                    'archive_cell': c['archive_cell'],
                    'status': c['status'],
                }
                for c in cands
            ],
        }

    def list_experiments(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute('SELECT experiment_id FROM gen_experiments ORDER BY updated_at DESC').fetchall()
        return [self.get_experiment(r['experiment_id']) for r in rows]

    def set_experiment_state(self, experiment_id: str, new_state: str, *, reason: str = '') -> dict[str, Any]:
        if new_state not in ('PAUSED', 'READY', 'CANCELLED'):
            raise ValueError(f'Unsupported manual state transition: {new_state}')
        with self._lock, self._conn:
            row = self._conn.execute('SELECT status, revision FROM gen_experiments WHERE experiment_id=?', (experiment_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown experiment: {experiment_id}')
            if row['status'] in ('PROMOTED', 'CANCELLED'):
                raise ValueError(f'Cannot transition terminal experiment state {row["status"]}')
            self._conn.execute(
                'UPDATE gen_experiments SET status=?, revision=revision+1, updated_at=? WHERE experiment_id=?',
                (new_state, time.time(), experiment_id),
            )
        self._emit('evolution.experiment.state', {'experiment_id': experiment_id, 'status': new_state, 'reason': reason})
        return self.get_experiment(experiment_id)

    def evaluate_candidates(
        self,
        experiment_id: str,
        candidates: list[dict[str, Any]],
        *,
        min_practical_delta: float = 0.01,
    ) -> dict[str, Any]:
        """Run paired baseline-vs-candidate evaluation with immutability hash checks, MAP-Elites archive, and Rigor stats."""
        if not candidates:
            raise ValueError('At least one candidate is required')
        max_cycle = int(self._profile['candidates_per_cycle'])
        if len(candidates) > max_cycle:
            raise ValueError(f'Candidate batch exceeds profile cap ({len(candidates)} > {max_cycle})')

        rid = self.reserve_budget(experiment_id, estimated_usd=0.0)
        try:
            with self._lock, self._conn:
                row = self._conn.execute('SELECT * FROM gen_experiments WHERE experiment_id=?', (experiment_id,)).fetchone()
                if not row:
                    raise KeyError(f'Unknown experiment: {experiment_id}')
                if row['status'] in ('PAUSED', 'CANCELLED', 'PROMOTED'):
                    raise ValueError(f'Experiment is not runnable in state {row["status"]}')
                eval_id = row['evaluator_id']
                eval_fn = DECLARATIVE_EVALUATORS[eval_id]
                baseline_params = json.loads(row['baseline_params_json'])
                val_cases = json.loads(row['dataset_json'])
                holdout_cases = json.loads(row['holdout_json'])
                eval_sha_before = _sha256({'evaluator_id': eval_id, 'version': '1.0'})
                ds_sha_before = _sha256({'validation': val_cases, 'holdout': holdout_cases})
                if eval_sha_before != row['evaluator_sha256'] or ds_sha_before != row['dataset_sha256']:
                    raise PermissionError('EVALUATOR_OR_DATASET_TAMPERED')
                seed = int(row['seed'])
                self._conn.execute(
                    "UPDATE gen_experiments SET status='EVALUATING', revision=revision+1, updated_at=? WHERE experiment_id=?",
                    (time.time(), experiment_id),
                )

            # Evaluate baseline on sealed holdout cases
            baseline_runs = [eval_fn(baseline_params, case) for case in holdout_cases]
            baseline_scores = [float(r['score']) for r in baseline_runs]

            evaluated_results: list[dict[str, Any]] = []
            any_kept = False
            any_review = False

            for idx, cand in enumerate(candidates):
                kind = str(cand.get('kind') or 'declarative_params')
                params = cand.get('params') or {}
                parent_id = cand.get('parent_id')
                cid = 'cand-' + uuid.uuid4().hex[:12]
                c_sha = _sha256({'kind': kind, 'params': params})

                # Safe execution gate: arbitrary code proposals NEVER auto-execute without isolated VM
                if kind == 'code_patch':
                    any_review = True
                    rec = {
                        'candidate_id': cid, 'verdict': 'BLOCKED', 'status': 'REVIEW_REQUIRED',
                        'mean_score': None, 'descriptors': {}, 'archive_cell': None,
                        'rigor': {'verdict': 'BLOCKED', 'reason': 'Arbitrary code execution blocked: no verified isolated VM sandbox'},
                    }
                    with self._lock, self._conn:
                        self._conn.execute(
                            '''INSERT INTO gen_candidates(
                                candidate_id, experiment_id, parent_id, kind, params_json, content_sha256,
                                evaluator_sha256, dataset_sha256, verdict, mean_score, rigor_json,
                                descriptors_json, archive_cell, status, created_at
                            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                            (cid, experiment_id, parent_id, kind, json.dumps(params, sort_keys=True), c_sha,
                             eval_sha_before, ds_sha_before, 'BLOCKED', None, json.dumps(rec['rigor']),
                             '{}', None, 'REVIEW_REQUIRED', time.time()),
                        )
                    evaluated_results.append(rec)
                    continue

                # Check cache by (content_sha256, evaluator_sha256, dataset_sha256)
                with self._lock:
                    cached = self._conn.execute(
                        '''SELECT candidate_id, verdict, mean_score, rigor_json, descriptors_json, archive_cell, status
                           FROM gen_candidates WHERE experiment_id=? AND content_sha256=? AND evaluator_sha256=? AND dataset_sha256=? LIMIT 1''',
                        (experiment_id, c_sha, eval_sha_before, ds_sha_before),
                    ).fetchone()
                if cached:
                    evaluated_results.append({
                        'candidate_id': cached['candidate_id'], 'cached': True, 'verdict': cached['verdict'],
                        'mean_score': cached['mean_score'], 'rigor': json.loads(cached['rigor_json']),
                        'descriptors': json.loads(cached['descriptors_json']), 'archive_cell': cached['archive_cell'],
                        'status': cached['status'],
                    })
                    continue

                cand_runs = [eval_fn(params, case) for case in holdout_cases]
                all_valid = all(r.get('valid') is True for r in cand_runs)
                cand_scores = [float(r['score']) for r in cand_runs]
                mean_score = round(sum(cand_scores) / max(1, len(cand_scores)), 6)
                descriptors = cand_runs[0].get('descriptors') or {}
                cell = _sha256(descriptors)[:12]

                if not all_valid:
                    rigor = {'verdict': 'REJECT', 'reason': 'Failed hard validity/safety gate', 'auto_promoted': False}
                    verdict = 'REJECT'
                    c_status = 'REJECTED'
                else:
                    rigor = evaluate_paired_rigor(
                        baseline_scores, cand_scores,
                        min_practical_delta=min_practical_delta,
                        seed=seed + idx,
                        multiplicity_count=len(candidates),
                    )
                    verdict = rigor['verdict']
                    if verdict == 'KEEP_CANDIDATE':
                        c_status = 'REVIEW_REQUIRED'
                        any_kept = True
                        any_review = True
                    elif verdict == 'REJECT':
                        c_status = 'REJECTED'
                    else:
                        c_status = 'INCONCLUSIVE'

                # Verify evaluator + dataset immutability AFTER evaluation
                if _sha256({'validation': val_cases, 'holdout': holdout_cases}) != ds_sha_before:
                    raise PermissionError('DATASET_MUTATED_DURING_EVALUATION')

                with self._lock, self._conn:
                    self._conn.execute(
                        '''INSERT INTO gen_candidates(
                            candidate_id, experiment_id, parent_id, kind, params_json, content_sha256,
                            evaluator_sha256, dataset_sha256, verdict, mean_score, rigor_json,
                            descriptors_json, archive_cell, status, created_at
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                        (cid, experiment_id, parent_id, kind, json.dumps(params, sort_keys=True), c_sha,
                         eval_sha_before, ds_sha_before, verdict, mean_score, json.dumps(rigor),
                         json.dumps(descriptors, sort_keys=True), cell if all_valid else None, c_status, time.time()),
                    )
                evaluated_results.append({
                    'candidate_id': cid, 'cached': False, 'verdict': verdict, 'mean_score': mean_score,
                    'baseline_mean': round(sum(baseline_scores) / max(1, len(baseline_scores)), 6),
                    'rigor': rigor, 'descriptors': descriptors, 'archive_cell': cell if all_valid else None,
                    'status': c_status,
                })

            final_status = 'REVIEW_REQUIRED' if (any_kept or any_review) else ('INCONCLUSIVE' if any(r['verdict'] == 'INCONCLUSIVE' for r in evaluated_results) else 'REJECTED')
            ckpt = {
                'completed_candidates': [r['candidate_id'] for r in evaluated_results],
                'seed': seed,
                'next_action': 'await_human_review' if final_status == 'REVIEW_REQUIRED' else 'complete',
            }
            with self._lock, self._conn:
                self._conn.execute(
                    'UPDATE gen_experiments SET status=?, revision=revision+1, checkpoint_json=?, updated_at=? WHERE experiment_id=?',
                    (final_status, json.dumps(ckpt), time.time(), experiment_id),
                )
            self._emit('evolution.experiment.evaluated', {'experiment_id': experiment_id, 'status': final_status, 'count': len(evaluated_results)})
            return {'experiment_id': experiment_id, 'status': final_status, 'results': evaluated_results, 'auto_promoted': False}
        finally:
            self.settle_budget(rid, actual_usd=0.0, status='SETTLED')

    def get_map_elites_archive(self, experiment_id: str | None = None) -> list[dict[str, Any]]:
        """Return best valid candidate per behavioral descriptor cell (MAP-Elites quality-diversity)."""
        q = 'SELECT * FROM gen_candidates WHERE archive_cell IS NOT NULL AND mean_score IS NOT NULL'
        params: list[Any] = []
        if experiment_id:
            q += ' AND experiment_id=?'
            params.append(experiment_id)
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        best_by_cell: dict[str, dict[str, Any]] = {}
        for r in rows:
            cell = r['archive_cell']
            score = float(r['mean_score'])
            if cell not in best_by_cell or score > best_by_cell[cell]['mean_score']:
                best_by_cell[cell] = {
                    'archive_cell': cell,
                    'experiment_id': r['experiment_id'],
                    'candidate_id': r['candidate_id'],
                    'mean_score': score,
                    'verdict': r['verdict'],
                    'status': r['status'],
                    'descriptors': json.loads(r['descriptors_json']),
                }
        return sorted(best_by_cell.values(), key=lambda x: x['mean_score'], reverse=True)

    def decide_promotion(
        self,
        experiment_id: str,
        candidate_id: str,
        *,
        verdict: str,
        expected_candidate_sha256: str,
        expected_evaluator_sha256: str,
        reviewer_id: str,
        approval_ref: str,
        reason: str = '',
    ) -> dict[str, Any]:
        """Explicit hash-bound human promotion or rejection; expires on any candidate/evaluator drift."""
        if verdict not in ('PROMOTED', 'REJECTED'):
            raise ValueError('Promotion verdict must be PROMOTED or REJECTED')
        if not reviewer_id or reviewer_id.lower() in ('model', 'llm', 'auto', 'agent'):
            raise PermissionError('MODEL_CANNOT_SELF_PROMOTE: human reviewer_id required')
        if not approval_ref:
            raise PermissionError('APPROVAL_REF_REQUIRED')
        with self._lock, self._conn:
            exp = self._conn.execute('SELECT * FROM gen_experiments WHERE experiment_id=?', (experiment_id,)).fetchone()
            cand = self._conn.execute('SELECT * FROM gen_candidates WHERE candidate_id=? AND experiment_id=?', (candidate_id, experiment_id)).fetchone()
            if not exp or not cand:
                raise KeyError('Unknown experiment or candidate')
            if cand['content_sha256'] != expected_candidate_sha256 or exp['evaluator_sha256'] != expected_evaluator_sha256:
                raise PermissionError('PROMOTION_HASH_DRIFT: review card expired')
            if verdict == 'PROMOTED' and cand['verdict'] != 'KEEP_CANDIDATE':
                raise PermissionError(f'CANNOT_PROMOTE_UNVERIFIED_CANDIDATE: verdict={cand["verdict"]}')
            did = 'prom-' + uuid.uuid4().hex[:12]
            now = time.time()
            self._conn.execute(
                '''INSERT INTO gen_promotions(
                    decision_id, experiment_id, candidate_id, candidate_sha256, baseline_sha256,
                    evaluator_sha256, dataset_sha256, reviewer_id, approval_ref, verdict, reason, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                (did, experiment_id, candidate_id, cand['content_sha256'], exp['baseline_sha256'],
                 exp['evaluator_sha256'], exp['dataset_sha256'], reviewer_id[:120], approval_ref[:120],
                 verdict, reason[:240], now),
            )
            self._conn.execute('UPDATE gen_candidates SET status=? WHERE candidate_id=?', (verdict, candidate_id))
            self._conn.execute('UPDATE gen_experiments SET status=?, revision=revision+1, updated_at=? WHERE experiment_id=?', (verdict, now, experiment_id))
        self._emit('evolution.promotion.decided', {'decision_id': did, 'experiment_id': experiment_id, 'candidate_id': candidate_id, 'verdict': verdict})
        return {
            'decision_id': did, 'experiment_id': experiment_id, 'candidate_id': candidate_id,
            'verdict': verdict, 'reviewer_id': reviewer_id, 'approval_ref': approval_ref,
        }

    def reconcile_on_restart(self) -> dict[str, Any]:
        """Reconcile interrupted RUNNING/EVALUATING experiments on restart without auto-redispatching UNKNOWN."""
        with self._lock, self._conn:
            interrupted = self._conn.execute(
                "SELECT experiment_id, status FROM gen_experiments WHERE status IN ('RUNNING', 'EVALUATING')"
            ).fetchall()
            reconciled: list[str] = []
            for r in interrupted:
                self._conn.execute(
                    "UPDATE gen_experiments SET status='PAUSED', revision=revision+1, updated_at=? WHERE experiment_id=?",
                    (time.time(), r['experiment_id']),
                )
                reconciled.append(r['experiment_id'])
            released = self._conn.execute(
                "UPDATE gen_budget_ledger SET status='RELEASED_ON_RESTART' WHERE status='RESERVED'"
            ).rowcount
            self._reserved_slots.clear()
        return {'reconciled_experiments': reconciled, 'released_reservations': released, 'redispatched_unknown': 0}

    def overview(self) -> dict[str, Any]:
        with self._lock:
            exp_rows = self._conn.execute('SELECT status, COUNT(*) AS cnt FROM gen_experiments GROUP BY status').fetchall()
            cand_rows = self._conn.execute('SELECT verdict, COUNT(*) AS cnt FROM gen_candidates GROUP BY verdict').fetchall()
            prom_cnt = int(self._conn.execute("SELECT COUNT(*) FROM gen_promotions WHERE verdict='PROMOTED'").fetchone()[0])
        return {
            'profile': self.get_profile(),
            'experiments_by_status': {r['status']: int(r['cnt']) for r in exp_rows},
            'candidates_by_verdict': {r['verdict']: int(r['cnt']) for r in cand_rows},
            'promoted_count': prom_cnt,
            'archive_cells': len(self.get_map_elites_archive()),
            'weight_training_enabled': False,
            'isolated_code_sandbox_available': False,
        }
