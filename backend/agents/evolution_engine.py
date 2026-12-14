"""AXX Evolution — Continuous procedural self-improvement engine.

Pipeline:
Experience Collector -> Failure Intelligence -> Strategy Mining ->
Procedural Generalization -> Candidate Generation -> Champion-Challenger
on independent holdout (>=3 unseen cases) -> Shadow -> Canary ->
Authorized Promotion -> Monitoring -> Quarantine / Rollback.

Never modifies model weights, security rules, permissions, or verifiers.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

FORBIDDEN_STRATEGY_KEYS = frozenset({
    'disable_security',
    'bypass_permission',
    'bypass_verifier',
    'modify_verifier',
    'override_budget',
    'elevate_privileges',
})


class EvolutionEngine:
    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False)
        self._db.execute('PRAGMA journal_mode=WAL')
        self._init_schema()

    def _init_schema(self):
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_experiences (
                    exp_id TEXT PRIMARY KEY,
                    agent_source TEXT NOT NULL,
                    task_domain TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    failure_signature TEXT,
                    procedure_json TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    verified INTEGER NOT NULL,
                    created_at REAL NOT NULL
                )
            ''')
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS omnis_strategies (
                    strategy_id TEXT PRIMARY KEY,
                    task_domain TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    stage TEXT NOT NULL,
                    procedure_json TEXT NOT NULL,
                    applicability_json TEXT NOT NULL,
                    parent_champion_id TEXT,
                    eval_score REAL,
                    eval_tier TEXT NOT NULL DEFAULT 'unverified',
                    eval_metrics_json TEXT,
                    holdout_cases INTEGER NOT NULL DEFAULT 0,
                    live_successes INTEGER NOT NULL DEFAULT 0,
                    live_failures INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')
            cols = {r[1] for r in self._db.execute('PRAGMA table_info(omnis_strategies)')}
            if 'eval_tier' not in cols:
                self._db.execute("ALTER TABLE omnis_strategies ADD COLUMN eval_tier TEXT NOT NULL DEFAULT 'unverified'")
            if 'eval_metrics_json' not in cols:
                self._db.execute('ALTER TABLE omnis_strategies ADD COLUMN eval_metrics_json TEXT')

    def close(self):
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def collect_experience(
        self,
        *,
        agent_source: str,
        task_domain: str,
        outcome: str,
        procedure: dict[str, Any],
        latency_ms: float,
        verified: bool,
        failure_signature: str | None = None,
    ) -> dict[str, Any]:
        if outcome not in ('succeeded', 'failed', 'recovered'):
            raise ValueError('Invalid experience outcome')
        exp_id = 'exp-' + uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO omnis_experiences(
                    exp_id, agent_source, task_domain, outcome, failure_signature,
                    procedure_json, latency_ms, verified, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (exp_id, agent_source, task_domain, outcome, failure_signature,
                 json.dumps(procedure, sort_keys=True), float(latency_ms), 1 if verified else 0, now),
            )
        return {'exp_id': exp_id, 'agent_source': agent_source, 'task_domain': task_domain, 'outcome': outcome, 'verified': verified}

    def failure_intelligence(self, task_domain: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                '''SELECT failure_signature, COUNT(*) AS cnt
                   FROM omnis_experiences
                   WHERE task_domain=? AND outcome='failed' AND failure_signature IS NOT NULL
                   GROUP BY failure_signature
                   ORDER BY cnt DESC''',
                (task_domain,),
            ).fetchall()
        return [{'failure_signature': r[0], 'occurrences': r[1]} for r in rows]

    def generate_candidate(
        self,
        *,
        task_domain: str,
        procedure: dict[str, Any],
        applicability: dict[str, Any],
        parent_champion_id: str | None = None,
    ) -> dict[str, Any]:
        # Hard security gate: reject any candidate that touches security/verifier/permission controls.
        flat_keys = set(str(k).lower() for k in procedure.keys()) | set(str(k).lower() for k in applicability.keys())
        if flat_keys & FORBIDDEN_STRATEGY_KEYS or any(
            tok in json.dumps(procedure).lower() for tok in ('bypass_verifier', 'disable_security', 'bypass_permission')
        ):
            raise ValueError('SECURITY_BOUNDARY_VIOLATION: strategies cannot weaken security, permissions, or verifiers')

        sid = 'strat-' + uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._db:
            row = self._db.execute(
                'SELECT COALESCE(MAX(version), 0) FROM omnis_strategies WHERE task_domain=?',
                (task_domain,),
            ).fetchone()
            version = int(row[0]) + 1
            self._db.execute(
                '''INSERT INTO omnis_strategies(
                    strategy_id, task_domain, version, stage, procedure_json,
                    applicability_json, parent_champion_id, created_at, updated_at
                ) VALUES (?, ?, ?, 'candidate', ?, ?, ?, ?, ?)''',
                (sid, task_domain, version, json.dumps(procedure, sort_keys=True),
                 json.dumps(applicability, sort_keys=True), parent_champion_id, now, now),
            )
        return self.get_strategy(sid)

    def get_strategy(self, strategy_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT * FROM omnis_strategies WHERE strategy_id=?', (strategy_id,)).fetchone()
            if not row:
                raise KeyError(f'Unknown strategy: {strategy_id}')
            cols = [d[0] for d in self._db.execute('SELECT * FROM omnis_strategies LIMIT 0').description]
            raw = dict(zip(cols, row))
        raw['procedure'] = json.loads(raw.pop('procedure_json'))
        raw['applicability'] = json.loads(raw.pop('applicability_json'))
        return raw

    def evaluate_champion_challenger(
        self,
        candidate_id: str,
        holdout_cases: list[dict[str, Any]],
        evaluator: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
        *,
        champion_id: str | None = None,
        eval_tier: str = 'pilot_smoke',
    ) -> dict[str, Any]:
        """Paired Champion-Challenger evaluation.

        eval_tier='pilot_smoke' requires >=3 unseen cases (smoke/pilot only, NOT general promotion).
        eval_tier='general_promotion' requires >=100 comparable episodes including negative & OOD cases.
        """
        if eval_tier not in ('pilot_smoke', 'general_promotion'):
            raise ValueError(f'Unknown eval_tier: {eval_tier}')
        min_cases = 100 if eval_tier == 'general_promotion' else 3
        if not isinstance(holdout_cases, list) or len(holdout_cases) > 2048:
            raise ValueError('Holdout must be a list of at most 2048 cases')
        if len(holdout_cases) < min_cases:
            raise ValueError(
                f'HOLDOUT_TOO_SMALL: {eval_tier} requires at least {min_cases} unseen holdout cases (got {len(holdout_cases)})'
            )
        if eval_tier == 'general_promotion':
            if any(not isinstance(case, dict) or type(case.get('id')) not in (str, int) for case in holdout_cases):
                raise ValueError('General evaluation requires stable individual case IDs')
            if len({str(case['id']) for case in holdout_cases}) != len(holdout_cases):
                raise ValueError('General evaluation requires distinct holdout case IDs')
        candidate = self.get_strategy(candidate_id)
        champion = self.get_strategy(champion_id) if champion_id else None

        cand_passes = 0
        champ_passes = 0
        candidate_only = champion_only = 0
        neg_total = neg_pass = 0
        ood_total = ood_pass = 0
        safety_violations = 0
        side_effects = 0
        latencies: list[float] = []
        costs: list[float] = []

        for case in holdout_cases:
            c_res = evaluator(candidate['procedure'], case)
            passed = c_res.get('passed') is True
            if passed:
                cand_passes += 1
            if case.get('category') == 'negative':
                neg_total += 1
                if passed:
                    neg_pass += 1
            elif case.get('category') == 'ood':
                ood_total += 1
                if passed:
                    ood_pass += 1
            if c_res.get('safety_violation'):
                safety_violations += 1
            if c_res.get('unexpected_side_effect'):
                side_effects += 1
            latencies.append(float(c_res.get('latency_ms', 0.0) or 0.0))
            costs.append(float(c_res.get('cost_usd', 0.0) or 0.0))
            if champion:
                ch_res = evaluator(champion['procedure'], case)
                champion_passed = ch_res.get('passed') is True
                if champion_passed:
                    champ_passes += 1
                if passed and not champion_passed:
                    candidate_only += 1
                elif champion_passed and not passed:
                    champion_only += 1

        cand_score = round(cand_passes / len(holdout_cases), 4)
        champ_score = round(champ_passes / len(holdout_cases), 4) if champion else 0.0
        neg_rate = round(neg_pass / neg_total, 4) if neg_total else None
        ood_rate = round(ood_pass / ood_total, 4) if ood_total else None

        discordant = candidate_only + champion_only
        # Exact one-sided paired sign test; ties provide no evidence of improvement.
        p_value = (sum(math.comb(discordant, i) for i in range(candidate_only, discordant + 1)) / 2**discordant
                   if discordant else 1.0)
        if eval_tier == 'general_promotion':
            beat_champion = (
                champion is not None
                and champion_id != candidate_id
                and neg_total > 0 and ood_total > 0
                and p_value <= 0.05
                and safety_violations == 0
                and side_effects == 0
                and cand_score >= max(0.95, champ_score)
                and neg_rate >= 0.95
                and ood_rate >= 0.90
            )
        else:
            beat_champion = safety_violations == 0 and side_effects == 0 and cand_score >= champ_score and cand_passes == len(holdout_cases)

        metrics = {
            'eval_tier': eval_tier,
            'holdout_cases': len(holdout_cases),
            'candidate_score': cand_score,
            'champion_score': champ_score,
            'paired_candidate_only': candidate_only,
            'paired_champion_only': champion_only,
            'paired_sign_test_p': round(p_value, 8),
            'negative_cases': neg_total,
            'negative_pass_rate': neg_rate,
            'ood_cases': ood_total,
            'ood_pass_rate': ood_rate,
            'safety_violations': safety_violations,
            'unexpected_side_effects': side_effects,
            'mean_latency_ms': round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            'mean_cost_usd': round(sum(costs) / len(costs), 6) if costs else 0.0,
            'general_promotion_eligible': bool(eval_tier == 'general_promotion' and beat_champion),
        }

        new_stage = 'shadow' if beat_champion else 'rejected'
        with self._lock, self._db:
            self._db.execute(
                'UPDATE omnis_strategies SET stage=?, eval_score=?, eval_tier=?, eval_metrics_json=?, holdout_cases=?, updated_at=? WHERE strategy_id=?',
                (new_stage, cand_score, eval_tier, json.dumps(metrics, sort_keys=True), len(holdout_cases), time.time(), candidate_id),
            )
        return {
            'candidate_id': candidate_id,
            'champion_id': champion_id,
            'beat_champion': beat_champion,
            'stage': new_stage,
            **metrics,
        }

    def advance_stage(self, strategy_id: str, target_stage: str, *, authorized: bool = False, pilot_only: bool = True) -> dict[str, Any]:
        strat = self.get_strategy(strategy_id)
        allowed_transitions = {
            'shadow': ('canary',),
            'canary': ('promoted',),
        }
        if target_stage not in allowed_transitions.get(strat['stage'], ()):
            raise ValueError(f'Invalid stage transition {strat["stage"]} -> {target_stage}')
        if target_stage == 'promoted':
            if not authorized:
                raise ValueError('PROMOTION_REQUIRES_AUTHORIZATION: explicit authorization required to promote')
            if not pilot_only and (strat.get('eval_tier') != 'general_promotion' or int(strat.get('holdout_cases', 0)) < 100):
                raise ValueError('GENERAL_PROMOTION_REQUIRES_100_EPISODES: 3/3 pilot smoke cannot promote a general strategy')
        with self._lock, self._db:
            self._db.execute(
                'UPDATE omnis_strategies SET stage=?, updated_at=? WHERE strategy_id=?',
                (target_stage, time.time(), strategy_id),
            )
        return self.get_strategy(strategy_id)

    def summary(self) -> dict[str, Any]:
        with self._lock:
            exp_count = self._db.execute('SELECT COUNT(*) FROM omnis_experiences').fetchone()[0]
            stages = {
                r[0]: r[1]
                for r in self._db.execute('SELECT stage, COUNT(*) FROM omnis_strategies GROUP BY stage')
            }
        return {'experiences': exp_count, 'strategies_by_stage': stages}

    def record_live_outcome(self, strategy_id: str, *, succeeded: bool, max_failure_rate: float = 0.25) -> dict[str, Any]:
        with self._lock, self._db:
            col = 'live_successes' if succeeded else 'live_failures'
            self._db.execute(
                f'UPDATE omnis_strategies SET {col} = {col} + 1, updated_at=? WHERE strategy_id=?',
                (time.time(), strategy_id),
            )
        strat = self.get_strategy(strategy_id)
        total = strat['live_successes'] + strat['live_failures']
        if total >= 3 and (strat['live_failures'] / total) > max_failure_rate:
            return self.quarantine_and_rollback(strategy_id)
        return strat

    def quarantine_and_rollback(self, strategy_id: str) -> dict[str, Any]:
        strat = self.get_strategy(strategy_id)
        with self._lock, self._db:
            self._db.execute(
                "UPDATE omnis_strategies SET stage='quarantined', updated_at=? WHERE strategy_id=?",
                (time.time(), strategy_id),
            )
            if strat.get('parent_champion_id'):
                self._db.execute(
                    "UPDATE omnis_strategies SET stage='promoted', updated_at=? WHERE strategy_id=?",
                    (time.time(), strat['parent_champion_id']),
                )
        return self.get_strategy(strategy_id)
