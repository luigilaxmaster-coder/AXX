"""Model Benchmarking, 6-Profile Selection, Composition & Ecosystem Telemetry (Sections 05, 06, 23, 25).

Enforces:
- Small reproducible micro-benchmarks (never downloads heavy local models without authorization).
- All 6 selection profiles: auto, fast, max, economy, private_local, manual.
- Precision-critical tasks (geometry, cad, verification, code) never trade accuracy for speed.
- Never silently switches to unauthorized billable services.
- Clear distinction between native_model capabilities and tool_adapter capabilities.
- Nexus telemetry advisor proposes upgrades with rollback plans — never auto-activates.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .capability_registry import UniversalCapabilityRegistry

SELECTION_PROFILES = ('auto', 'fast', 'max', 'economy', 'private_local', 'manual')
PRECISION_CRITICAL_TASKS = frozenset({'geometry', 'cad', 'verification', 'code'})

# Small, deterministic benchmark cases requiring zero external downloads.
MICRO_BENCHMARKS: list[dict[str, Any]] = [
    {
        'id': 'bm-json-strict',
        'capability': 'json_estricto',
        'prompt': 'Return strictly valid JSON: {"ok": true, "sum": 19}',
        'check': lambda text: _check_json_eq(text, {'ok': True, 'sum': 19}),
    },
    {
        'id': 'bm-reasoning-short',
        'capability': 'reasoning',
        'prompt': 'A bolt costs 3 units and a nut costs 2 units. What is the total for 4 bolts and 5 nuts? Answer with just the number.',
        'check': lambda text: '22' in str(text),
    },
    {
        'id': 'bm-code-short',
        'capability': 'code',
        'prompt': 'Write a Python expression that reverses string s using slicing.',
        'check': lambda text: '[::-1]' in str(text),
    },
]


def _check_json_eq(raw: str, expected: dict[str, Any]) -> bool:
    try:
        data = json.loads(str(raw).strip())
        return data == expected
    except (ValueError, TypeError):
        return False


class ModelBenchmarkEvaluator:
    """Runs lightweight deterministic aptitude checks and records truth in CapabilityTable."""

    def __init__(self, capability_table: Any = None):
        self.capability_table = capability_table

    def evaluate(
        self,
        *,
        provider: str,
        model: str,
        invoker: Callable[[str], str],
        cases: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        selected = cases if cases is not None else MICRO_BENCHMARKS
        results: list[dict[str, Any]] = []
        passed = 0
        for case in selected:
            t0 = time.perf_counter()
            ok = False
            err = None
            raw = ''
            try:
                raw = str(invoker(case['prompt']) or '')
                ok = bool(case['check'](raw))
            except Exception as exc:
                err = f'{type(exc).__name__}: {exc}'
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if ok:
                passed += 1
            results.append({
                'case_id': case['id'],
                'capability': case['capability'],
                'passed': ok,
                'latency_ms': dt_ms,
                'error': err,
            })
            if self.capability_table is not None:
                cap = case['capability']
                try:
                    if ok and hasattr(self.capability_table, 'verify'):
                        self.capability_table.verify(provider, model, cap, f'micro_benchmark:{case["id"]}')
                    elif not ok and hasattr(self.capability_table, 'reject'):
                        self.capability_table.reject(provider, model, cap, err or 'benchmark_mismatch')
                except Exception:
                    pass
        avg_ms = round(sum(r['latency_ms'] for r in results) / max(1, len(results)), 2)
        return {
            'provider': provider,
            'model': model,
            'total_cases': len(selected),
            'passed': passed,
            'accuracy': round(passed / max(1, len(selected)), 4),
            'avg_latency_ms': avg_ms,
            'results': results,
            'heavy_local_download_performed': False,
        }


class UniversalEngineSelector:
    """Multi-factor selector across the 6 canonical profiles with strict safety & precision guards."""

    def __init__(self, registry: UniversalCapabilityRegistry, telemetry: EcosystemTelemetryAdvisor | None = None):
        self.registry = registry
        self.telemetry = telemetry

    def select(
        self,
        *,
        task: str,
        category: str = 'intelligence',
        profile: str = 'auto',
        required_modalities: list[str] | None = None,
        allow_paid: bool = False,
        pin_provider: str | None = None,
        device_load_pct: float = 0.0,
        limit: int = 5,
    ) -> dict[str, Any]:
        if profile not in SELECTION_PROFILES:
            raise ValueError(f'Unknown selection profile: {profile!r}. Expected one of {SELECTION_PROFILES}')
        if pin_provider and profile != 'manual':
            effective_profile = 'manual'
        else:
            effective_profile = profile

        precision_task = task.lower() in PRECISION_CRITICAL_TASKS
        req_mods = set(required_modalities or [])
        candidates = self.registry.list_capabilities(category=category, include_paused=False)
        tel_stats = self.telemetry.stats_by_capability() if self.telemetry is not None else {}

        ranked: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        for cap in candidates:
            cid = cap['capability_id']
            if cap['health_status'] in ('blocked', 'incompatible'):
                blocked.append({'capability_id': cid, 'reason': f'health_{cap["health_status"]}'})
                continue
            if pin_provider and cap['provider_id'] != pin_provider:
                continue
            billable = bool(cap['cost_model'].get('billable'))
            if billable and not allow_paid:
                blocked.append({'capability_id': cid, 'reason': 'billable_not_authorized'})
                continue
            is_local = bool(cap['compatibility'].get('local')) or cap['transport'] in ('local_files', 'local_library', 'ipc', 'cli')
            if effective_profile == 'private_local' and not is_local:
                blocked.append({'capability_id': cid, 'reason': 'non_local_blocked_by_private_profile'})
                continue
            cap_mods = set(cap['input_modalities']) | set(cap['output_modalities'])
            if req_mods and not req_mods.issubset(cap_mods):
                blocked.append({'capability_id': cid, 'reason': 'missing_modalities'})
                continue
            if precision_task and cap['compatibility'].get('precision_class') == 'artistic_mesh':
                blocked.append({'capability_id': cid, 'reason': 'artistic_engine_blocked_for_precision_task'})
                continue

            st = tel_stats.get(cid, {})
            success_rate = float(st.get('success_rate', 0.8))
            latency = float(st.get('avg_latency_ms', cap['latency_ms_estimate'] or 500.0))
            cost = float(cap['cost_model'].get('usd_per_unit') or 0.0)
            quality = float(cap['compatibility'].get('quality_tier', 2 if 'pro' in cid.lower() else 1))

            # Score weights shift by profile, but precision tasks ALWAYS prioritize accuracy.
            if precision_task:
                score = quality * 35.0 + success_rate * 40.0 - min(latency / 500.0, 10.0)
            elif effective_profile == 'fast':
                score = max(0.0, 50.0 - latency / 100.0) + success_rate * 25.0
            elif effective_profile == 'max':
                score = quality * 35.0 + success_rate * 35.0 - cost * 10.0
            elif effective_profile == 'economy':
                score = (50.0 if cost == 0.0 else max(0.0, 30.0 - cost * 200.0)) + success_rate * 20.0
            elif effective_profile == 'private_local':
                score = (40.0 if is_local else 0.0) + success_rate * 30.0 - (latency / 400.0 if device_load_pct > 75.0 else latency / 800.0)
            elif effective_profile == 'manual':
                score = 100.0 + success_rate * 10.0 if pin_provider else quality * 20.0 + success_rate * 20.0
            else:  # auto
                score = quality * 20.0 + success_rate * 30.0 + (15.0 if cost == 0.0 else 0.0) - min(latency / 400.0, 15.0)
            if device_load_pct > 80.0 and is_local:
                score -= 10.0

            ranked.append({
                'capability_id': cid,
                'provider_id': cap['provider_id'],
                'native_vs_tool': cap['native_vs_tool'],
                'billable': billable,
                'local': is_local,
                'latency_ms_estimate': latency,
                'success_rate': round(success_rate, 3),
                'score': round(score, 2),
                'health_status': cap['health_status'],
            })

        ranked.sort(key=lambda r: r['score'], reverse=True)
        limited = ranked[:max(1, min(int(limit), 25))]
        return {
            'task': task,
            'profile': profile,
            'effective_profile': effective_profile,
            'precision_task': precision_task,
            'allow_paid': allow_paid,
            'selected': limited[0] if limited else None,
            'fallbacks': limited[1:],
            'blocked': blocked[:20],
        }


class CapabilityComposer:
    """Builds multi-engine composite pipelines preserving native_model vs tool_adapter clarity."""

    CANONICAL_RECIPES: dict[str, list[dict[str, str]]] = {
        'voice_reflex': [
            {'stage': 'intent', 'category': 'intelligence', 'role': 'reasoning', 'native_vs_tool': 'native_model'},
            {'stage': 'voice_out', 'category': 'voice', 'role': 'tts', 'native_vs_tool': 'tool_adapter'},
        ],
        'obsidian_research': [
            {'stage': 'knowledge', 'category': 'knowledge', 'role': 'search_notes', 'native_vs_tool': 'tool_adapter'},
            {'stage': 'synthesis', 'category': 'intelligence', 'role': 'research', 'native_vs_tool': 'native_model'},
        ],
        'spatial_design': [
            {'stage': 'visual_analysis', 'category': 'intelligence', 'role': 'vision', 'native_vs_tool': 'native_model'},
            {'stage': 'spatial_build', 'category': 'spatial', 'role': 'magic_pen_or_blender', 'native_vs_tool': 'tool_adapter'},
        ],
        'code_engineering': [
            {'stage': 'plan', 'category': 'intelligence', 'role': 'code', 'native_vs_tool': 'native_model'},
            {'stage': 'repo', 'category': 'development', 'role': 'github_or_codex', 'native_vs_tool': 'tool_adapter'},
        ],
        'cad_precision': [
            {'stage': 'math_check', 'category': 'engineering', 'role': 'symbolic_math', 'native_vs_tool': 'tool_adapter'},
            {'stage': 'cad_model', 'category': 'spatial', 'role': 'parametric_cad', 'native_vs_tool': 'tool_adapter'},
            {'stage': 'review', 'category': 'intelligence', 'role': 'reasoning', 'native_vs_tool': 'native_model'},
        ],
        'creative_pipeline': [
            {'stage': 'script', 'category': 'intelligence', 'role': 'creative_text', 'native_vs_tool': 'native_model'},
            {'stage': 'media_gen', 'category': 'creative', 'role': 'image_or_video', 'native_vs_tool': 'tool_adapter'},
            {'stage': 'assembly', 'category': 'engineering', 'role': 'ffmpeg_mux', 'native_vs_tool': 'tool_adapter'},
        ],
    }

    def __init__(self, registry: UniversalCapabilityRegistry, selector: UniversalEngineSelector):
        self.registry = registry
        self.selector = selector

    def compose(self, recipe_name: str, *, profile: str = 'auto', allow_paid: bool = False) -> dict[str, Any]:
        template = self.CANONICAL_RECIPES.get(recipe_name)
        if not template:
            raise KeyError(f'Unknown composition recipe: {recipe_name!r}')
        stages: list[dict[str, Any]] = []
        for idx, spec in enumerate(template):
            picked = self.selector.select(
                task=spec['role'],
                category=spec['category'],
                profile=profile,
                allow_paid=allow_paid,
                limit=3,
            )
            selected = picked['selected']
            # Never claim a text model natively produces non-text media.
            claimed_native = bool(selected and selected.get('native_vs_tool') == 'native_model' and spec['native_vs_tool'] == 'native_model')
            stages.append({
                'stage_id': f'{idx + 1}:{spec["stage"]}',
                'role': spec['role'],
                'category': spec['category'],
                'execution_kind': 'native_model' if claimed_native else 'tool_adapter',
                'selected': selected,
                'fallbacks': picked['fallbacks'],
                'resolved': selected is not None,
            })
        return {
            'recipe': recipe_name,
            'profile': profile,
            'stages': stages,
            'fully_resolved': all(s['resolved'] for s in stages),
            'model_claims_only_native_modalities': True,
        }


class EcosystemTelemetryAdvisor:
    """Learns from real execution outcomes and proposes safe, reversible upgrades."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_telemetry_runs (
                    run_id TEXT PRIMARY KEY,
                    capability_id TEXT NOT NULL,
                    provider_id TEXT NOT NULL,
                    model_id TEXT NOT NULL DEFAULT '',
                    ok INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    quality_score REAL,
                    error_kind TEXT,
                    recovered INTEGER NOT NULL DEFAULT 0,
                    recorded_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_upgrade_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    current_ref TEXT NOT NULL,
                    candidate_ref TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    rollback_plan TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'proposed',
                    created_at REAL NOT NULL
                );
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def record_run(
        self,
        *,
        capability_id: str,
        provider_id: str,
        ok: bool,
        latency_ms: float,
        model_id: str = '',
        cost_usd: float = 0.0,
        quality_score: float | None = None,
        error_kind: str | None = None,
        recovered: bool = False,
    ) -> str:
        rid = f'tel-{uuid.uuid4().hex[:14]}'
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_telemetry_runs (
                       run_id, capability_id, provider_id, model_id, ok,
                       latency_ms, cost_usd, quality_score, error_kind, recovered, recorded_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    rid, capability_id, provider_id, model_id, 1 if ok else 0,
                    max(0.0, float(latency_ms)), max(0.0, float(cost_usd)),
                    float(quality_score) if quality_score is not None else None,
                    error_kind, 1 if recovered else 0, time.time(),
                ),
            )
        return rid

    def stats_by_capability(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                '''SELECT capability_id,
                          COUNT(*) AS total,
                          SUM(ok) AS ok_count,
                          AVG(latency_ms) AS avg_latency,
                          AVG(cost_usd) AS avg_cost,
                          AVG(quality_score) AS avg_quality
                   FROM uc_telemetry_runs
                   GROUP BY capability_id'''
            ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            total = int(r['total'] or 1)
            out[r['capability_id']] = {
                'runs': total,
                'success_rate': round(int(r['ok_count'] or 0) / total, 4),
                'avg_latency_ms': round(float(r['avg_latency'] or 0.0), 2),
                'avg_cost_usd': round(float(r['avg_cost'] or 0.0), 6),
                'avg_quality': round(float(r['avg_quality']), 3) if r['avg_quality'] is not None else None,
            }
        return out

    def propose_upgrades(self, *, failure_threshold: float = 0.5, min_runs: int = 3) -> list[dict[str, Any]]:
        """Detect degraded integrations and emit non-auto-activating upgrade proposals."""
        stats = self.stats_by_capability()
        created: list[dict[str, Any]] = []
        now = time.time()
        with self._lock, self._db:
            for cid, st in stats.items():
                if st['runs'] >= min_runs and st['success_rate'] < failure_threshold:
                    pid = f'prop:{cid}:degraded'
                    reason = f'Success rate {st["success_rate"]:.0%} over {st["runs"]} runs is below {failure_threshold:.0%}'
                    rollback = f'Keep previous active binding for {cid} and restore last known good config revision.'
                    self._db.execute(
                        '''INSERT INTO uc_upgrade_proposals (
                               proposal_id, kind, current_ref, candidate_ref, reason, rollback_plan, status, created_at
                           ) VALUES (?, 'replacement_review', ?, 'authorized_alternative', ?, ?, 'proposed', ?)
                           ON CONFLICT(proposal_id) DO UPDATE SET reason=excluded.reason''',
                        (pid, cid, reason, rollback, now),
                    )
                    created.append({
                        'proposal_id': pid,
                        'current_ref': cid,
                        'reason': reason,
                        'rollback_plan': rollback,
                        'status': 'proposed',
                        'auto_activated': False,
                        'security_rules_modified': False,
                    })
        return created

    def list_proposals(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT * FROM uc_upgrade_proposals ORDER BY created_at DESC').fetchall()
        return [
            {
                'proposal_id': r['proposal_id'],
                'kind': r['kind'],
                'current_ref': r['current_ref'],
                'candidate_ref': r['candidate_ref'],
                'reason': r['reason'],
                'rollback_plan': r['rollback_plan'],
                'status': r['status'],
                'auto_activated': False,
                'created_at': float(r['created_at']),
            }
            for r in rows
        ]
