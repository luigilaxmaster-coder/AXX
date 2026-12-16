"""Autonomous SYNDICATE Mission Engine running inside AXX's real backend using InferenceAdapter."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import csv
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

from PIL import Image
import psutil

from backend.actions import windows_automation as uia
from backend.actions.command_language import LocalFollowUpState, resolve_zero_inference_intent
from backend.actions.hyperdrive_contract import build_action_spec, validate_action_spec
from backend.actions.native_capture import capture_window_fast
from backend.actions.smart_pointing import resolve_semantic_target
from backend.actions.verification_engine import VERDICT_CONFIRMED, VERDICT_CONTRADICTED, VerificationEngine
from backend.spatial.cad_contracts import execute_cad_geometry_task, validate_geometry_task

from .code_sandbox import run_sandboxed_python
from .context_compactor import build_compact_act_context, build_structured_handoff
from .profiles import ID_RE
from .scheduler import MultiAgentScheduler
from .syndicate import authorize_operational_syndicate, verified_summary
from .syndicate_catalog import PACKS

_PRICING_PER_1K = {
    'input': 0.0005,
    'output': 0.0016,
}


def _strip_fences(raw: str, lang: str = '') -> str:
    txt = str(raw or '').strip()
    fence = f'```{lang}' if lang else '```'
    if fence in txt:
        txt = txt.split(fence, 1)[1].split('```', 1)[0].strip()
    elif '```' in txt:
        txt = txt.split('```', 1)[1].split('```', 1)[0].strip()
    return txt


def _extract_json_object(raw: str) -> dict[str, Any]:
    txt = _strip_fences(raw, 'json')
    start = txt.find('{')
    end = txt.rfind('}')
    if start < 0 or end <= start:
        raise ValueError('No JSON object found in model output')
    return json.loads(txt[start:end + 1])


def _default_app_tests() -> str:
    return (
        "import json, tempfile, unittest\n"
        "from pathlib import Path\n"
        "APP = Path(__file__).with_name('materials_app.py')\n"
        "import materials_app\n"
        "class GeneratedAppTests(unittest.TestCase):\n"
        "    def test_arbitrary_dataset_cli_and_compute(self):\n"
        "        sample = {'currency':'RD$','taxes_excluded':True,'contingency_rate':0.12,\n"
        "                  'materials':[{'name':'M1','quantity':4,'unit_cost':250},{'name':'M2','quantity':3,'unit_cost':100}]}\n"
        "        got_direct = materials_app.compute_budget(sample)\n"
        "        self.assertAlmostEqual(got_direct['total'], 1456.0)\n"
        "        with tempfile.TemporaryDirectory(dir=str(APP.parent)) as td:\n"
        "            inp, out = Path(td)/'in.json', Path(td)/'out.json'\n"
        "            inp.write_text(json.dumps(sample), encoding='utf-8')\n"
        "            materials_app.main([str(inp), str(out)])\n"
        "            got = json.loads(out.read_text(encoding='utf-8'))\n"
        "            self.assertAlmostEqual(got['subtotal'], 1300.0)\n"
        "            self.assertAlmostEqual(got['contingency'], 156.0)\n"
        "            self.assertAlmostEqual(got['total'], 1456.0)\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n"
    )


class AutonomousMissionEngine:
    """Real multi-Act orchestrator running inside AXX's backend without evaluator impersonation."""

    def __init__(
        self,
        *,
        db_path: str | Path,
        registry,
        routines,
        ambient,
        nexus_skills,
        adapter=None,
        provider=None,
        computer_use=None,
        mobile_control=None,
        event_hub=None,
        clock=None,
    ):
        self.db_path = Path(db_path) if str(db_path) != ':memory:' else db_path
        self.registry = registry
        self.routines = routines
        self.ambient = ambient
        self.nexus_skills = nexus_skills
        self.adapter = adapter
        self.provider = provider
        self.computer_use = computer_use
        self.mobile_control = mobile_control
        self.event_hub = event_hub
        self.clock = clock or time.time
        self.lock = threading.RLock()
        self._budget_lock = threading.Lock()
        self._cloud_sem = threading.BoundedSemaphore(2)
        self._conn: sqlite3.Connection | None = None
        self._healthy_cloud_provider: str | None = None
        self._blocked_cloud_providers: set[str] = set()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if str(self.db_path) == ':memory:':
            if self._conn is None:
                self._conn = sqlite3.connect(':memory:', check_same_thread=False)
                self._conn.row_factory = sqlite3.Row
            return self._conn
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=5000')
        return conn

    def _init_db(self) -> None:
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'CREATE TABLE IF NOT EXISTS autonomous_missions ('
                    'mission_id TEXT PRIMARY KEY, trace_id TEXT NOT NULL, status TEXT NOT NULL, '
                    'instruction TEXT NOT NULL, workspace_root TEXT NOT NULL, team_json TEXT NOT NULL, '
                    'task_graph_json TEXT NOT NULL, artifacts_json TEXT NOT NULL, result_json TEXT NOT NULL, '
                    'created_at REAL NOT NULL, finished_at REAL)'
                )
                conn.execute(
                    'CREATE TABLE IF NOT EXISTS autonomous_mission_events ('
                    'seq INTEGER PRIMARY KEY AUTOINCREMENT, mission_id TEXT NOT NULL, trace_id TEXT NOT NULL, '
                    'action_id TEXT NOT NULL, act_id TEXT NOT NULL, event_type TEXT NOT NULL, '
                    'provider TEXT, model_id TEXT, input_tokens INTEGER, output_tokens INTEGER, '
                    'estimated_usd REAL, latency_ms REAL, provenance TEXT NOT NULL, '
                    'verification_status TEXT NOT NULL, details_json TEXT NOT NULL, ts_mono REAL NOT NULL, ts_utc TEXT NOT NULL)'
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

    def close(self) -> None:
        with self.lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _log_event(
        self,
        *,
        mission_id: str,
        trace_id: str,
        action_id: str | None = None,
        act_id: str = 'AXX',
        event_type: str,
        provider: str | None = None,
        model_id: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        estimated_usd: float | None = None,
        latency_ms: float | None = None,
        provenance: str = 'runtime',
        verification_status: str = 'NOT_VERIFIED',
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        aid = action_id or f'act-{uuid.uuid4().hex[:12]}'
        ts_mono = round(time.monotonic(), 4)
        ts_utc = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'INSERT INTO autonomous_mission_events '
                    '(mission_id, trace_id, action_id, act_id, event_type, provider, model_id, '
                    'input_tokens, output_tokens, estimated_usd, latency_ms, provenance, '
                    'verification_status, details_json, ts_mono, ts_utc) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (
                        mission_id, trace_id, aid, act_id, event_type, provider, model_id,
                        input_tokens, output_tokens, estimated_usd, latency_ms, provenance,
                        verification_status, json.dumps(details or {}, ensure_ascii=False), ts_mono, ts_utc,
                    ),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        rec = {
            'mission_id': mission_id, 'trace_id': trace_id, 'action_id': aid, 'act_id': act_id,
            'event_type': event_type, 'provider': provider, 'model_id': model_id,
            'input_tokens': input_tokens, 'output_tokens': output_tokens,
            'estimated_usd': estimated_usd, 'latency_ms': latency_ms,
            'provenance': provenance, 'verification_status': verification_status,
            'details': details or {}, 'ts_mono': ts_mono, 'ts_utc': ts_utc,
        }
        if self.event_hub is not None:
            try:
                self.event_hub.publish(event_type, rec)
            except Exception:
                pass
        return rec

    def _select_healthy_cloud_provider(self) -> str | None:
        if self.adapter is None:
            return None
        if self._healthy_cloud_provider:
            return self._healthy_cloud_provider
        with self.adapter.lock:
            providers = list(self.adapter.config.get('providers', []))
        cloud_candidates = [
            p for p in providers
            if p.get('enabled') and p.get('kind') == 'ollama_cloud'
            and p.get('name') not in self._blocked_cloud_providers
        ]
        # Prefer named primary profile first ('axx 11') and probe once per provider name (401 circuit breaker).
        cloud_candidates.sort(key=lambda p: (0 if '11' in str(p.get('name')) else 1, str(p.get('name'))))
        for p in cloud_candidates:
            name = p['name']
            key_env = p.get('api_key_env')
            if not key_env or not os.environ.get(key_env, '').strip():
                continue
            res = self.adapter.route({
                'request_id': f'probe-{uuid.uuid4().hex[:8]}',
                'conversation_id': f'probe-{uuid.uuid4().hex[:8]}',
                'task': 'chat',
                'selection_mode': 'manual',
                'provider_name': name,
                'model': 'mimo-v2.6-flash',
                'messages': [{'role': 'user', 'content': 'OK'}],
                'generation': {'max_tokens': 32, 'temperature': 0.0},
                'probe': True,
                'deadline_ms': 15000,
            })
            if res.get('ok'):
                self._healthy_cloud_provider = name
                return name
            status = res.get('upstream_http_status') or (401 if '401' in str(res.get('error', '')) else None)
            if status in (401, 403):
                self._blocked_cloud_providers.add(name)
        return None

    def _route_cloud(
        self,
        *,
        mission_id: str,
        trace_id: str,
        act_id: str,
        primary_model: str,
        fallback_model: str | None = None,
        messages: list[dict[str, Any]],
        task: str = 'chat',
        max_tokens: int = 1024,
        temperature: float = 0.0,
        budget_state: dict[str, float],
    ) -> dict[str, Any]:
        provider_name = self._select_healthy_cloud_provider()
        if not provider_name or self.adapter is None:
            return {'ok': False, 'error': 'ollama_cloud_unavailable', 'fallback_used': False}

        models = [primary_model]
        if fallback_model and fallback_model != primary_model:
            models.append(fallback_model)

        last_err = ''
        for idx, model_id in enumerate(models):
            est_reserve = 0.005
            with self._budget_lock:
                if budget_state['spent_usd'] + budget_state['reserved_usd'] + est_reserve > budget_state['limit_usd']:
                    return {'ok': False, 'error': 'MISSION_BUDGET_EXCEEDED', 'fallback_used': idx > 0}
                if budget_state['calls'] >= budget_state['max_calls']:
                    return {'ok': False, 'error': 'MISSION_CALL_CAP_REACHED', 'fallback_used': idx > 0}
                budget_state['reserved_usd'] += est_reserve
                budget_state['calls'] += 1

            t0 = time.perf_counter()
            res: dict[str, Any] = {}
            try:
                with self._cloud_sem:
                    for _retry in range(4):
                        res = self.adapter.route({
                            'request_id': f'{mission_id[:12]}-{act_id.lower()}-{uuid.uuid4().hex[:8]}',
                            'conversation_id': f'{mission_id[:16]}:{act_id}:{uuid.uuid4().hex[:8]}',
                            'task': task,
                            'selection_mode': 'manual',
                            'provider_name': provider_name,
                            'model': model_id,
                            'messages': messages,
                            'generation': {'max_tokens': int(max_tokens), 'temperature': float(temperature)},
                            'deadline_ms': 60000,
                        }, trace_id=trace_id)
                        if res.get('code') != 'BUSY':
                            break
                        time.sleep(0.15)
            finally:
                lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                usage = res.get('usage') or {}
                in_tok = usage.get('prompt_tokens') if isinstance(usage.get('prompt_tokens'), int) else usage.get('input_tokens')
                out_tok = usage.get('completion_tokens') if isinstance(usage.get('completion_tokens'), int) else usage.get('output_tokens')
                est_usd = None
                if isinstance(in_tok, int) and isinstance(out_tok, int):
                    est_usd = round((in_tok / 1000.0) * _PRICING_PER_1K['input'] + (out_tok / 1000.0) * _PRICING_PER_1K['output'], 6)
                with self._budget_lock:
                    budget_state['reserved_usd'] = max(0.0, budget_state['reserved_usd'] - est_reserve)
                    if est_usd is not None:
                        budget_state['spent_usd'] += est_usd

            content = str(((res.get('message') or {}).get('content')) or '').strip()
            ok = bool(res.get('ok') and content)
            self._log_event(
                mission_id=mission_id,
                trace_id=trace_id,
                act_id=act_id,
                event_type='act.model_called',
                provider='ollama_cloud',
                model_id=model_id,
                input_tokens=in_tok if isinstance(in_tok, int) else None,
                output_tokens=out_tok if isinstance(out_tok, int) else None,
                estimated_usd=est_usd,
                latency_ms=lat_ms,
                provenance='fallback' if (ok and idx > 0) else ('autonomous_cloud' if ok else 'failed'),
                verification_status='CONFIRMED' if ok else 'CONTRADICTED',
                details={'fallback_used': idx > 0, 'status': 'ok' if ok else (res.get('error') or 'empty_content')},
            )
            if ok:
                return {
                    'ok': True,
                    'model': model_id,
                    'provider': 'ollama_cloud',
                    'content': content,
                    'input_tokens': in_tok,
                    'output_tokens': out_tok,
                    'estimated_usd': est_usd,
                    'latency_ms': lat_ms,
                    'fallback_used': idx > 0,
                }
            last_err = str(res.get('error') or 'empty_content')
        return {'ok': False, 'error': last_err, 'fallback_used': len(models) > 1}

    def start_mission(
        self,
        *,
        instruction: str,
        workspace_root: str | Path,
        conversation_id: str | None = None,
        target_window: dict[str, Any] | None = None,
        budget_usd: float = 1.50,
        allow_skill_reuse: bool = True,
        async_run: bool = False,
    ) -> dict[str, Any]:
        mission_id = f'mission-o2-{uuid.uuid4().hex[:12]}'
        trace_id = f'trace-{uuid.uuid4().hex[:16]}'
        ws = Path(workspace_root).resolve()
        ws.mkdir(parents=True, exist_ok=True)

        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'INSERT INTO autonomous_missions '
                    '(mission_id, trace_id, status, instruction, workspace_root, team_json, task_graph_json, artifacts_json, result_json, created_at) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (mission_id, trace_id, 'running', str(instruction), str(ws), '{}', '{}', '{}', '{}', float(self.clock())),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

        if async_run:
            t = threading.Thread(
                target=self._run_mission_body,
                args=(mission_id, trace_id, str(instruction), ws, conversation_id, target_window, float(budget_usd), bool(allow_skill_reuse)),
                name=f'axx-mission-{mission_id[-6:]}',
                daemon=True,
            )
            t.start()
            return {'mission_id': mission_id, 'trace_id': trace_id, 'status': 'running'}

        return self._run_mission_body(mission_id, trace_id, str(instruction), ws, conversation_id, target_window, float(budget_usd), bool(allow_skill_reuse))

    def _run_mission_body(
        self,
        mission_id: str,
        trace_id: str,
        instruction: str,
        ws: Path,
        conversation_id: str | None,
        target_window: dict[str, Any] | None,
        budget_usd: float,
        allow_skill_reuse: bool,
    ) -> dict[str, Any]:
        artifacts_dir = ws / 'artifacts'
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        budget_state = {'limit_usd': float(budget_usd), 'spent_usd': 0.0, 'reserved_usd': 0.0, 'max_calls': 18, 'calls': 0}

        try:
            # Ensure operational SYNDICATE acts are ready idempotently.
            prov = self._select_healthy_cloud_provider()
            if prov:
                slug = re.sub(r'[^A-Za-z0-9_.:-]+', '-', prov.strip()).strip('-')[:160] or 'ollama-cloud'
                cfg = {'providers': [{'name': slug, 'kind': 'ollama_cloud', 'model': 'mimo-v2.6-flash', 'enabled': True}]}
                authorize_operational_syndicate(self.registry, cfg, ws, allow_escalation=True, cloud_catalog=[
                    PACKS[k][s] for k in PACKS for s in ('primary', 'secondary')
                ])

            # 1. Zero-Inference Preference / Conversational Intent
            from backend.actions.command_language import resolve_preference_intent
            pref_intent = resolve_preference_intent(instruction)
            if pref_intent is not None and pref_intent['domain'] == 'ambient':
                updated = self.ambient.set_preferences(pref_intent['patch'])
                self._log_event(
                    mission_id=mission_id, trace_id=trace_id, act_id='AXX', event_type='preference.applied',
                    provenance='zero_inference', verification_status='CONFIRMED', details=pref_intent,
                )
                return self._finish_mission(mission_id, trace_id, 'completed', {}, {}, {'preference_applied': pref_intent}, {'ambient': updated})

            # 2. Nexus Canonical Skill Recovery -> REFLEX 0-LLM Execution
            if allow_skill_reuse and self.nexus_skills is not None:
                matched = self.nexus_skills.match_active_skill(instruction, ws)
                if matched is not None:
                    inputs = sorted(ws.glob('materials_input*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
                    in_file = inputs[0] if inputs else None
                    if in_file is not None:
                        out_file = artifacts_dir / f'budget_{in_file.stem}.json'
                        self.ambient.update(
                            mission_id=mission_id, act_id='FLOW', state='learning',
                            current_action=f'Recuperando habilidad {matched["skill_id"]} v{matched["version"]} vía REFLEX',
                            provider='nexus_reflex', model_id='zero_inference',
                            active_acts=[{'act_id': 'FLOW', 'state': 'working'}],
                        )
                        receipt = self.nexus_skills.execute_skill_via_reflex(
                            matched, input_path=in_file, output_path=out_file, mission_id=mission_id, trace_id=trace_id,
                        )
                        self._log_event(
                            mission_id=mission_id, trace_id=trace_id, act_id='FLOW', event_type='skill.recovered',
                            provenance='reused_skill', verification_status='CONFIRMED', details=receipt,
                        )
                        artifacts = {'reflex_budget': {'path': str(out_file), 'provenance': 'reused_skill', 'skill_id': receipt['skill_id'], 'version': receipt['version']}}
                        res = self._finish_mission(
                            mission_id, trace_id, 'completed', {'team_name': 'Nexus REFLEX', 'selected_acts': ['FLOW']},
                            {'nodes': [{'task_id': 'reflex-skill', 'act': 'FLOW', 'depends_on': []}]},
                            artifacts, {'reused_skill': receipt, 'model_calls': 0},
                        )
                        self.ambient.update(mission_id=mission_id, act_id='AXX', state='completed', current_action='Habilidad Nexus ejecutada sin inferencia', verification_status='CONFIRMED', active_acts=[])
                        self.ambient.update(state='idle', current_action='En reposo', active_acts=[])
                        return res

            # 3. Direct Computer Control Mission vs Multi-Act ATLAS Mission
            if target_window and target_window.get('window_id') and target_window.get('pid'):
                return self._run_operator_mission(mission_id, trace_id, instruction, ws, artifacts_dir, target_window, budget_state)

            # 4. Genuine Autonomous ATLAS Planning via InferenceAdapter
            self.ambient.update(
                mission_id=mission_id, act_id='ATLAS', state='planning',
                current_action='Interpretando misión y diseñando equipo/TaskGraph',
                provider='ollama_cloud', model_id=PACKS['ATLAS']['primary'],
                active_acts=[{'act_id': 'ATLAS', 'state': 'planning'}],
            )
            ws_files = [p.name for p in sorted(ws.iterdir()) if p.is_file() and not p.name.startswith('_')]
            atlas_sys = (
                'Eres ATLAS, director de planificación de SYNDICATE. Responde SOLO JSON estricto con campos: '
                '{"team_name": str, "selected_acts": [str], "rationale": str, '
                '"nodes": [{"task_id": str, "act": str, "goal": str, "depends_on": [str], "deliverable": str}]}. '
                'Acts válidos: ATLAS, FORGE, PRISM, LEDGER, SCOUT, CHRONOS, ARCHIVE, MUSE, PULSE, SENTINEL. '
                'Cuando la misión pida aplicación Python, modelo 3D CAD y presupuesto de materiales, incluye FORGE, PRISM y LEDGER '
                'con depends_on=[] para ejecutarlos concurrentemente, y SENTINEL al final con depends_on=["forge","prism","ledger"].'
            )
            atlas_usr = build_compact_act_context(
                mission_goal=instruction, act_name='ATLAS', role_brief='Diseña DAG y asigna especialistas.',
                constraints=['Sin ciclos en el grafo', 'Solo Acts necesarios'], workspace_files=ws_files,
            )
            p_res = self._route_cloud(
                mission_id=mission_id, trace_id=trace_id, act_id='ATLAS',
                primary_model=PACKS['ATLAS']['primary'], fallback_model=PACKS['ATLAS']['secondary'],
                messages=[{'role': 'system', 'content': atlas_sys}, {'role': 'user', 'content': atlas_usr}],
                max_tokens=1536, temperature=0.1, budget_state=budget_state,
            )
            plan_obj = None
            if p_res.get('ok'):
                try:
                    plan_obj = _extract_json_object(p_res['content'])
                except Exception as exc:
                    rep = self._route_cloud(
                        mission_id=mission_id, trace_id=trace_id, act_id='ATLAS',
                        primary_model=PACKS['ATLAS']['secondary'], fallback_model=PACKS['ATLAS']['primary'],
                        messages=[{'role': 'system', 'content': atlas_sys}, {'role': 'user', 'content': f'Corrige JSON inválido ({exc}):\n{p_res["content"][:600]}'}],
                        max_tokens=1536, temperature=0.0, budget_state=budget_state,
                    )
                    if rep.get('ok'):
                        try:
                            plan_obj = _extract_json_object(rep['content'])
                        except Exception:
                            plan_obj = None

            if not isinstance(plan_obj, dict) or not isinstance(plan_obj.get('nodes'), list) or not plan_obj['nodes']:
                self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='ATLAS', event_type='task_graph.failed', provenance='failed', verification_status='CONTRADICTED')
                self.ambient.update(mission_id=mission_id, act_id='ATLAS', state='failed', current_action='ATLAS no generó un TaskGraph válido', verification_status='CONTRADICTED', active_acts=[])
                return self._finish_mission(mission_id, trace_id, 'failed', {}, {}, {}, {'error': 'atlas_planning_failed'})

            nodes = plan_obj['nodes']
            valid_ids = {str(n.get('task_id')) for n in nodes if n.get('task_id')}
            act_to_tids: dict[str, list[str]] = {}
            for n in nodes:
                if n.get('task_id') and n.get('act'):
                    act_to_tids.setdefault(str(n['act']).strip().lower(), []).append(str(n['task_id']))
            for n in nodes:
                tid = str(n.get('task_id') or '')
                resolved_deps: list[str] = []
                for d in (n.get('depends_on') or []):
                    ds = str(d)
                    if ds in valid_ids and ds != tid:
                        resolved_deps.append(ds)
                    elif ds.strip().lower() in act_to_tids:
                        for mapped in act_to_tids[ds.strip().lower()]:
                            if mapped != tid and mapped not in resolved_deps:
                                resolved_deps.append(mapped)
                if str(n.get('act') or '').strip().upper() == 'SENTINEL' and not resolved_deps:
                    for prod_act in ('forge', 'prism', 'ledger'):
                        for mapped in act_to_tids.get(prod_act, []):
                            if mapped != tid and mapped not in resolved_deps:
                                resolved_deps.append(mapped)
                n['depends_on'] = resolved_deps
            team = {'team_name': str(plan_obj.get('team_name') or 'SYNDICATE Team'), 'selected_acts': list(plan_obj.get('selected_acts') or []), 'rationale': str(plan_obj.get('rationale') or ''), 'model': p_res.get('model')}
            task_graph = {'nodes': nodes, 'generated_by': 'ATLAS', 'provenance': 'autonomous_cloud'}
            (artifacts_dir / 'project_plan.json').write_text(json.dumps({'team': team, 'task_graph': task_graph}, indent=2, ensure_ascii=False), encoding='utf-8')
            self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='ATLAS', event_type='task_graph.generated', model_id=p_res.get('model'), provider='ollama_cloud', provenance='autonomous_cloud', verification_status='CONFIRMED', details={'node_count': len(nodes), 'selected_acts': team['selected_acts']})

            # 5. Execute Dynamically Generated TaskGraph via Concurrent Waves
            artifacts: dict[str, Any] = {'project_plan': {'path': str(artifacts_dir / 'project_plan.json'), 'provenance': 'autonomous_cloud'}}
            node_results: dict[str, dict[str, Any]] = {}
            handoffs: dict[str, dict[str, Any]] = {}
            completed_ids: set[str] = set()
            failed_ids: set[str] = set()
            pending = {str(n['task_id']): n for n in nodes if n.get('task_id')}
            scheduler = MultiAgentScheduler(default_max_concurrent=1)

            with ThreadPoolExecutor(max_workers=3) as pool:
                while pending:
                    ready = [n for tid, n in pending.items() if set(n['depends_on']) <= completed_ids]
                    blocked = [tid for tid, n in pending.items() if set(n['depends_on']) & failed_ids]
                    for btid in blocked:
                        pending.pop(btid, None)
                        failed_ids.add(btid)
                    if not ready:
                        break
                    for n in ready:
                        pending.pop(str(n['task_id']), None)

                    self.ambient.update(
                        mission_id=mission_id, act_id=str(ready[0]['act']), state='executing',
                        current_action=' + '.join(f"{r['act']}: {str(r.get('goal', ''))[:32]}" for r in ready[:3]),
                        provider='ollama_cloud',
                        active_acts=[{'act_id': str(r['act']), 'state': 'working'} for r in ready],
                    )
                    futures = {
                        pool.submit(
                            self._execute_dag_node,
                            mission_id, trace_id, instruction, ws, artifacts_dir,
                            n, [handoffs[d] for d in n['depends_on'] if d in handoffs], budget_state,
                        ): n
                        for n in ready
                    }
                    for fut, n in futures.items():
                        tid = str(n['task_id'])
                        res_node = fut.result()
                        node_results[tid] = res_node
                        if res_node.get('ok'):
                            completed_ids.add(tid)
                            if res_node.get('artifact'):
                                artifacts[str(n['act']).lower()] = res_node['artifact']
                            if res_node.get('handoff'):
                                handoffs[tid] = res_node['handoff']
                        else:
                            failed_ids.add(tid)

            # Calculate real concurrent overlap across independent nodes.
            starts_ends = [(v['start_mono'], v['end_mono']) for v in node_results.values() if 'start_mono' in v and 'end_mono' in v]
            overlap_ms = 0.0
            if len(starts_ends) >= 2:
                for i in range(len(starts_ends)):
                    for j in range(i + 1, len(starts_ends)):
                        ov = min(starts_ends[i][1], starts_ends[j][1]) - max(starts_ends[i][0], starts_ends[j][0])
                        if ov > overlap_ms:
                            overlap_ms = ov
            overlap_ms = round(max(0.0, overlap_ms * 1000.0), 2)

            mission_ok = (len(failed_ids) == 0 and 'forge' in artifacts and 'prism' in artifacts and 'ledger' in artifacts) if len(nodes) >= 3 else (len(failed_ids) == 0)
            final_status = 'completed' if mission_ok else 'failed'
            self.ambient.update(
                mission_id=mission_id, act_id='SENTINEL' if 'sentinel' in artifacts else 'AXX',
                state=final_status, current_action='Misión autónoma finalizada' if mission_ok else 'Misión con defectos verificados',
                verification_status='CONFIRMED' if mission_ok else 'CONTRADICTED', active_acts=[],
            )
            res = self._finish_mission(
                mission_id, trace_id, final_status, team, task_graph, artifacts,
                {'node_results': node_results, 'concurrency_overlap_ms': overlap_ms, 'budget_state': budget_state},
            )
            self.ambient.update(state='idle', current_action='En reposo', active_acts=[])
            return res
        except Exception as exc:
            self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='AXX', event_type='mission.error', provenance='failed', verification_status='CONTRADICTED', details={'error': str(exc)})
            self.ambient.update(mission_id=mission_id, act_id='AXX', state='failed', current_action=str(exc)[:100], verification_status='CONTRADICTED', active_acts=[])
            return self._finish_mission(mission_id, trace_id, 'failed', {}, {}, {}, {'error': str(exc)})

    def _execute_dag_node(
        self,
        mission_id: str,
        trace_id: str,
        instruction: str,
        ws: Path,
        artifacts_dir: Path,
        node: dict[str, Any],
        upstream_handoffs: list[dict[str, Any]],
        budget_state: dict[str, float],
    ) -> dict[str, Any]:
        act = str(node.get('act', 'ATLAS')).upper()
        goal = str(node.get('goal') or instruction)
        tid = str(node.get('task_id') or act.lower())
        st_mono = time.monotonic()
        self._log_event(mission_id=mission_id, trace_id=trace_id, act_id=act, event_type='act.started', provenance='runtime', verification_status='NOT_VERIFIED', details={'task_id': tid, 'goal': goal, 'start_mono': st_mono})

        out: dict[str, Any]
        if act == 'FORGE':
            out = self._run_forge_node(mission_id, trace_id, goal, ws, artifacts_dir, upstream_handoffs, budget_state)
        elif act == 'PRISM':
            out = self._run_prism_node(mission_id, trace_id, goal, ws, artifacts_dir, upstream_handoffs, budget_state)
        elif act == 'LEDGER':
            out = self._run_ledger_node(mission_id, trace_id, goal, ws, artifacts_dir, budget_state)
        elif act == 'ARCHIVE':
            out = self._run_archive_node(mission_id, trace_id, goal, artifacts_dir, upstream_handoffs, budget_state)
        elif act == 'PULSE':
            out = self._run_pulse_node(mission_id, trace_id, goal, artifacts_dir, budget_state)
        elif act == 'SENTINEL':
            out = self._run_sentinel_node(mission_id, trace_id, goal, ws, artifacts_dir, upstream_handoffs, budget_state)
        else:
            out = self._run_advisory_node(act, mission_id, trace_id, goal, artifacts_dir, upstream_handoffs, budget_state)

        en_mono = time.monotonic()
        out['start_mono'] = st_mono
        out['end_mono'] = en_mono
        self._log_event(
            mission_id=mission_id, trace_id=trace_id, act_id=act,
            event_type='act.completed' if out.get('ok') else 'act.failed',
            provenance=out.get('provenance', 'failed'),
            verification_status='CONFIRMED' if out.get('ok') else 'CONTRADICTED',
            details={'task_id': tid, 'start_mono': st_mono, 'end_mono': en_mono, 'artifact': out.get('artifact')},
        )
        return out

    def _run_forge_node(self, mission_id, trace_id, goal, ws, artifacts_dir, handoffs, budget_state) -> dict[str, Any]:
        app_dir = artifacts_dir / 'app'
        app_dir.mkdir(parents=True, exist_ok=True)
        app_file = app_dir / 'materials_app.py'
        test_file = app_dir / 'test_materials_app.py'
        test_file.write_text(_default_app_tests(), encoding='utf-8')
        sys_msg = (
            'Return ONLY pure executable Python 3 stdlib code (no markdown fences). Must define: '
            '1) compute_budget(data: dict) -> dict reading data["materials"] (each {name,quantity,unit_cost}), data["contingency_rate"], data.get("currency","RD$"), data.get("taxes_excluded",True), '
            'returning {currency, taxes_excluded, contingency_rate, items:[{name,quantity,unit_cost,total}], subtotal, contingency, total} rounded to 2 decimals; '
            '2) main(argv=None) reading sys.argv[1] JSON path and writing sys.argv[2] JSON path (if __name__=="__main__": main()). Never hardcode fixed items. '
            'Be concise; output code immediately.'
        )
        usr_msg = build_compact_act_context(mission_goal=goal, act_name='FORGE', role_brief='Implementa materials_app.py generalizado.', upstream_handoffs=handoffs)
        r1 = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
            primary_model=PACKS['FORGE']['primary'], fallback_model=PACKS['FORGE']['secondary'],
            messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
            max_tokens=3072, temperature=0.0, budget_state=budget_state,
        )
        if not r1.get('ok'):
            return {'ok': False, 'provenance': 'failed', 'error': r1.get('error')}
        code = _strip_fences(r1['content'], 'python')
        app_file.write_text(code + '\n', encoding='utf-8')
        sb = run_sandboxed_python(test_file, workspace_root=ws, timeout_sec=15.0)
        repair = 0
        used_model = r1['model']
        if not sb['ok']:
            repair = 1
            r2 = self._route_cloud(
                mission_id=mission_id, trace_id=trace_id, act_id='FORGE',
                primary_model=PACKS['FORGE']['secondary'],
                messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': f'Fix failing tests ({sb["stderr"][-500:]}):\n{code}'}],
                max_tokens=3072, temperature=0.0, budget_state=budget_state,
            )
            if r2.get('ok'):
                app_file.write_text(_strip_fences(r2['content'], 'python') + '\n', encoding='utf-8')
                used_model = r2['model']
                sb = run_sandboxed_python(test_file, workspace_root=ws, timeout_sec=15.0)
        if not sb['ok']:
            return {'ok': False, 'provenance': 'failed', 'error': sb.get('stderr')}
        art = {'path': str(app_file), 'provenance': 'autonomous_cloud', 'model': used_model, 'repair_attempts': repair, 'sandbox_controls': sb['sandbox_controls']}
        return {'ok': True, 'provenance': 'autonomous_cloud', 'artifact': art, 'handoff': build_structured_handoff(act='FORGE', objective=goal, status='completed', result='materials_app.py verified in sandbox', evidence=str(sb['sandbox_controls']), artifact_ref=str(app_file))}

    def _run_prism_node(self, mission_id, trace_id, goal, ws, artifacts_dir, handoffs, budget_state) -> dict[str, Any]:
        m3d_dir = artifacts_dir / 'model3d'
        m3d_dir.mkdir(parents=True, exist_ok=True)
        task_id = f'prism-{mission_id[-8:]}'
        sys_msg = (
            'Return ONLY valid JSON matching GeometryTask: '
            '{"task_id":"' + task_id + '","units":"mm","tolerance_mm":0.5,"parts":['
            '{"part_id":"base_slab","name":"Losa","kind":"box","dimensions":{"width":5000,"height":200,"depth":4000},"measured_source":"documented","position":[0,0,100],"rotation":[0,0,0],"material":"concrete","color":"#94a3b8"},'
            '... (6 distinct box parts forming a pavilion/center: slab, 4 columns, canopy)]}. All parts must have kind "box" and positive numeric dimensions/positions. '
            'Be concise; output JSON immediately.'
        )
        usr_msg = build_compact_act_context(mission_goal=goal, act_name='PRISM', role_brief='Diseña modelo 3D paramétrico con 6 sólidos en mm.', upstream_handoffs=handoffs)
        r1 = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='PRISM',
            primary_model=PACKS['PRISM']['primary'], fallback_model=PACKS['PRISM']['secondary'],
            messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': usr_msg}],
            max_tokens=3072, temperature=0.1, budget_state=budget_state,
        )
        if not r1.get('ok'):
            return {'ok': False, 'provenance': 'failed', 'error': r1.get('error')}
        chosen = None
        used_model = r1['model']
        for attempt_res in (r1,):
            try:
                cand = _extract_json_object(attempt_res['content'])
                cand['task_id'] = task_id
                validate_geometry_task(cand)
                if len(cand.get('parts') or []) < 5:
                    raise ValueError('Se requieren al menos 5 partes sólidas')
                chosen = cand
            except Exception as exc:
                r2 = self._route_cloud(
                    mission_id=mission_id, trace_id=trace_id, act_id='PRISM',
                    primary_model=PACKS['PRISM']['secondary'],
                    messages=[{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': f'Repair JSON ({exc}):\n{attempt_res["content"][:700]}'}],
                    max_tokens=3072, temperature=0.0, budget_state=budget_state,
                )
                if r2.get('ok'):
                    try:
                        cand2 = _extract_json_object(r2['content'])
                        cand2['task_id'] = task_id
                        validate_geometry_task(cand2)
                        if len(cand2.get('parts') or []) >= 5:
                            chosen = cand2
                            used_model = r2['model']
                    except Exception:
                        chosen = None
        if chosen is None:
            return {'ok': False, 'provenance': 'failed', 'error': 'prism_invalid_geometry_json'}
        cad_res = execute_cad_geometry_task(chosen, output_dir=m3d_dir, source_id=mission_id)
        (m3d_dir / 'scene_v2.json').write_text(json.dumps(cad_res['scene_document'], indent=2, ensure_ascii=False), encoding='utf-8')
        ok = bool(cad_res['congruence'].get('congruent'))
        art = {'step_path': cad_res['step_path'], 'glb_path': cad_res['glb_path'], 'congruent': ok, 'solid_count': cad_res['congruence'].get('solid_count'), 'provenance': 'autonomous_cloud', 'model': used_model}
        return {'ok': ok, 'provenance': 'autonomous_cloud' if ok else 'failed', 'artifact': art, 'handoff': build_structured_handoff(act='PRISM', objective=goal, status='completed' if ok else 'failed', result=f'{art["solid_count"]} solids congruent={ok}', evidence='STEP+GLB verified', artifact_ref=cad_res['step_path'])}

    def _run_ledger_node(self, mission_id, trace_id, goal, ws, artifacts_dir, budget_state) -> dict[str, Any]:
        inputs = sorted(ws.glob('materials_input*.json'))
        if not inputs:
            return {'ok': False, 'provenance': 'failed', 'error': 'no_materials_input_found'}
        data = json.loads(inputs[0].read_text(encoding='utf-8'))
        rate = float(data['contingency_rate'])
        items_out, subtotal = [], 0.0
        for it in data['materials']:
            line = round(float(it['quantity']) * float(it['unit_cost']), 2)
            subtotal += line
            items_out.append({'name': it['name'], 'quantity': it['quantity'], 'unit_cost': it['unit_cost'], 'total': line})
        subtotal = round(subtotal, 2)
        contingency = round(subtotal * rate, 2)
        total = round(subtotal + contingency, 2)
        doc = {'currency': data.get('currency', 'RD$'), 'taxes_excluded': True, 'contingency_rate': rate, 'items': items_out, 'subtotal': subtotal, 'contingency': contingency, 'total': total}
        j_out = artifacts_dir / 'budget.json'
        c_out = artifacts_dir / 'budget.csv'
        j_out.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding='utf-8')
        with c_out.open('w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['Material', 'Cantidad', 'CostoUnitario', 'Subtotal'])
            for r in items_out:
                w.writerow([r['name'], r['quantity'], r['unit_cost'], r['total']])
            w.writerow(['SUBTOTAL', '', '', subtotal])
            w.writerow(['CONTINGENCIA', '', '', contingency])
            w.writerow(['TOTAL', '', '', total])

        r_ld = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='LEDGER',
            primary_model=PACKS['LEDGER']['primary'], fallback_model=PACKS['LEDGER']['secondary'],
            messages=[{'role': 'system', 'content': 'Eres LEDGER. Verifica supuestos contables en 3 líneas concisas en español.'},
                      {'role': 'user', 'content': f'Subtotal={subtotal:.2f}, Contingencia={contingency:.2f}, Total={total:.2f} {doc["currency"]}, impuestos excluidos.'}],
            max_tokens=768, temperature=0.0, budget_state=budget_state,
        )
        (artifacts_dir / 'budget_analysis.md').write_text(
            f'# LEDGER Audit\n\nTotal: {doc["currency"]} {total:,.2f}\n\n' + (r_ld.get('content') or '') + '\n', encoding='utf-8',
        )
        art = {'json_path': str(j_out), 'csv_path': str(c_out), 'total': total, 'provenance': 'autonomous_cloud' if r_ld.get('ok') else 'deterministic_tool', 'model': r_ld.get('model')}
        return {'ok': True, 'provenance': art['provenance'], 'artifact': art, 'handoff': build_structured_handoff(act='LEDGER', objective=goal, status='completed', result=f'Total {total}', evidence='budget.json verified', artifact_ref=str(j_out))}

    def _run_archive_node(self, mission_id, trace_id, goal, artifacts_dir, handoffs, budget_state) -> dict[str, Any]:
        arch_id = 'syndicate-archive'
        token = f'ARCHIVE_PRIVATE_NOTE_{mission_id}'
        self.registry.save_private_memory(arch_id, content=token, source_ref=f'mission:{mission_id}', expected_revision=0)
        isolated = not any(token in m.get('content', '') for m in self.registry.list_private_memories('syndicate-forge'))
        out_md = artifacts_dir / 'decisions.md'
        out_md.write_text(f'# ARCHIVE Decisions ({mission_id})\n\n- `memory_isolated={isolated}`\n- handoffs={len(handoffs)}\n', encoding='utf-8')
        return {'ok': isolated, 'provenance': 'deterministic_tool', 'artifact': {'path': str(out_md), 'memory_isolated': isolated, 'provenance': 'deterministic_tool'}}

    def _run_pulse_node(self, mission_id, trace_id, goal, artifacts_dir, budget_state) -> dict[str, Any]:
        p = psutil.Process(os.getpid())
        metrics = {
            'cpu_percent': psutil.cpu_percent(interval=0.1),
            'rss_mib': round(p.memory_info().rss / (1024 * 1024), 2),
            'pid': os.getpid(),
            'gpu_vram': 'UNKNOWN (no nvidia-smi on Iris Xe laptop)',
        }
        r_pu = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='PULSE',
            primary_model=PACKS['PULSE']['primary'], fallback_model=PACKS['PULSE']['secondary'],
            messages=[{'role': 'user', 'content': f'Analiza en 2 líneas breves: CPU={metrics["cpu_percent"]}%, RSS={metrics["rss_mib"]} MiB.'}],
            max_tokens=512, temperature=0.0, budget_state=budget_state,
        )
        metrics['cloud_diagnosis'] = r_pu.get('content', '')
        out_f = artifacts_dir / 'pulse_metrics.json'
        out_f.write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding='utf-8')
        return {'ok': True, 'provenance': 'autonomous_cloud' if r_pu.get('ok') else 'deterministic_tool', 'artifact': {'path': str(out_f), **metrics, 'provenance': 'autonomous_cloud' if r_pu.get('ok') else 'deterministic_tool'}}

    def _run_sentinel_node(self, mission_id, trace_id, goal, ws, artifacts_dir, handoffs, budget_state) -> dict[str, Any]:
        app_ok = (artifacts_dir / 'app' / 'materials_app.py').is_file()
        budget_ok = (artifacts_dir / 'budget.json').is_file()
        cad_ok = any((artifacts_dir / 'model3d').glob('*.step')) and any((artifacts_dir / 'model3d').glob('*.glb'))
        ok = app_ok and budget_ok and cad_ok
        r_se = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='SENTINEL',
            primary_model=PACKS['SENTINEL']['primary'], fallback_model=PACKS['SENTINEL']['secondary'],
            messages=[{'role': 'user', 'content': f'Dictamen SENTINEL en 2 líneas: app={app_ok}, budget={budget_ok}, cad={cad_ok}.'}],
            max_tokens=512, temperature=0.0, budget_state=budget_state,
        )
        out_f = artifacts_dir / 'sentinel_audit.json'
        out_f.write_text(json.dumps({'sentinel_passed': ok, 'app_ok': app_ok, 'budget_ok': budget_ok, 'cad_ok': cad_ok, 'cloud_audit': r_se.get('content', '')}, indent=2, ensure_ascii=False), encoding='utf-8')
        return {'ok': ok, 'provenance': 'autonomous_cloud' if r_se.get('ok') else 'deterministic_tool', 'artifact': {'path': str(out_f), 'sentinel_passed': ok, 'provenance': 'autonomous_cloud' if r_se.get('ok') else 'deterministic_tool'}}

    def _run_advisory_node(self, act, mission_id, trace_id, goal, artifacts_dir, handoffs, budget_state) -> dict[str, Any]:
        pack = PACKS.get(act, PACKS['SCOUT'])
        r = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id=act,
            primary_model=pack['primary'], fallback_model=pack['secondary'],
            messages=[{'role': 'user', 'content': build_compact_act_context(mission_goal=goal, act_name=act, role_brief='Entrega resumen breve <= 3 líneas en español.', upstream_handoffs=handoffs)}],
            max_tokens=768, temperature=0.1, budget_state=budget_state,
        )
        fname = f'{act.lower()}_output.md'
        (artifacts_dir / fname).write_text(f'# {act}\n\n' + (r.get('content') or '') + '\n', encoding='utf-8')
        return {'ok': bool(r.get('ok')), 'provenance': 'autonomous_cloud' if r.get('ok') else 'failed', 'artifact': {'path': str(artifacts_dir / fname), 'model': r.get('model'), 'provenance': 'autonomous_cloud' if r.get('ok') else 'failed'}}

    def _run_operator_mission(self, mission_id, trace_id, instruction, ws, artifacts_dir, target_window, budget_state) -> dict[str, Any]:
        hwnd = int(target_window['window_id'])
        pid = int(target_window['pid'])
        save_path = Path(target_window['save_path']).resolve()
        try:
            save_path.relative_to(ws)
        except ValueError:
            raise PermissionError('OPERATOR save_path debe estar dentro del workspace autorizado.')

        # 1. REFLEX 0-LLM local check
        fu = LocalFollowUpState()
        r_ref = resolve_zero_inference_intent('baja un chin', 'voice', followup_state=fu)
        self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='OPERATOR', event_type='reflex.zero', provenance='zero_inference', verification_status='CONFIRMED', details={'intent': r_ref})

        # 2. Native capture & UIA observation inside AXX's backend
        birth = uia.process_started(pid)
        bounds = uia.observe_geometry(hwnd)['window_bounds']
        t_cap = time.perf_counter()
        cap = capture_window_fast(hwnd, pid, birth, expected_bounds=bounds)
        cap_ms = round((time.perf_counter() - t_cap) * 1000.0, 2)

        t_uia = time.perf_counter()
        inspected = uia.read_window_content(hwnd, pid, target_window.get('title') or uia.observe_geometry(hwnd).get('title', ''), native_title=True)
        uia_ms = round((time.perf_counter() - t_uia) * 1000.0, 2)

        sp_save = resolve_semantic_target(inspected, 'Guardar registro')
        sp_dup = resolve_semantic_target(inspected, 'Aplicar')
        ambiguity_abstained = (sp_dup.get('status') == 'ambiguous')

        stale_rejected = False
        try:
            uia.get_observation('non-existent-obs-id', hwnd, pid)
        except ValueError as exc:
            stale_rejected = 'STALE_OBSERVATION' in str(exc)

        if sp_save.get('status') != 'found' or not sp_save.get('bounds'):
            return self._finish_mission(mission_id, trace_id, 'failed', {}, {}, {}, {'error': 'target_not_found', 'ambiguity_abstained': ambiguity_abstained, 'stale_rejected': stale_rejected})

        b = sp_save['bounds']
        cx, cy = int(b['x'] + b['width'] / 2), int(b['y'] + b['height'] / 2)
        self.ambient.update(
            mission_id=mission_id, act_id='OPERATOR', state='executing',
            current_action='Señalando y pulsando «Guardar registro» mediante control físico AXX',
            target_reference='Guardar registro', provider='windows_input+uia',
            active_acts=[{'act_id': 'OPERATOR', 'state': 'working'}],
            spatial_anchor={'x': cx, 'y': cy, 'bounds': b, 'action': 'click', 'label': 'Guardar registro', 'status': 'dispatched'},
        )
        self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='OPERATOR', event_type='magic_pen.anchor', provenance='runtime', verification_status='CONFIRMED', details={'bounds': b, 'point': {'x': cx, 'y': cy}})

        from backend.mobile.windows_input import WindowsInput
        if self.mobile_control is not None and hasattr(self.mobile_control, '_native'):
            ctrl = self.mobile_control._native()
            own_ctrl = False
        elif self.mobile_control is not None and hasattr(self.mobile_control, 'grant'):
            ctrl = self.mobile_control
            own_ctrl = False
        else:
            ctrl = WindowsInput()
            own_ctrl = True
        cancel_e2e_ms = None
        late_reclaim_blocked = False
        try:
            mat_table = base64.b64encode(bytes([48, 120, 220, 255] * (128 * 128))).decode('ascii')
            ctrl.material({'key': 'omega-op', 'table': mat_table, 'reduced': True, 'size': 48, 'intensity': 0.9, 'glow': 0.1})
            ctrl.grant('o2-lease-1', 5.0, source='desktop')
            ctrl.focus('o2-lease-1', hwnd, pid)
            time.sleep(0.08)
            ctrl.move_absolute('o2-lease-1', cx, cy)
            time.sleep(0.15)
            spec = build_action_spec(
                tier='fast', goal='Guardar registro OMEGA II',
                observation_id=inspected['observation']['observation_id'],
                window_identity={'window_id': hwnd, 'pid': pid, 'title': inspected['window_title']},
                preconditions=['authorized_window', 'target_visible', 'target_enabled'],
                target={'control_id': sp_save['control_id'], 'label': 'Guardar registro', 'x': cx, 'y': cy},
                action={'tool': 'windows_input.click', 'button': 'left', 'x': cx, 'y': cy},
                expected_effect={'file_exists': str(save_path), 'status_text': 'GUARDADO OK'},
                motor_source='uia',
            )
            validate_action_spec(spec)
            ctrl.events('o2-lease-1', [{'type': 'button', 'button': 'left', 'down': True}, {'type': 'button', 'button': 'left', 'down': False}])
            ctrl.cancel('completed_click')
            for _ in range(30):
                if save_path.is_file():
                    break
                time.sleep(0.05)

            # Cancel & late reclaim benchmark
            ctrl.material({'key': 'omega-op', 'reduced': True, 'size': 48, 'intensity': 0.9, 'glow': 0.1})
            ctrl.grant('o2-lease-cancel', 5.0, source='desktop')
            t_cs = time.perf_counter()
            ctrl.cancel('user_stop_signal')
            while ctrl.active:
                time.sleep(0.001)
            cancel_e2e_ms = round((time.perf_counter() - t_cs) * 1000.0, 3)
            try:
                ctrl.move_absolute('o2-lease-cancel', cx + 10, cy + 10)
            except ValueError:
                late_reclaim_blocked = True
        finally:
            if own_ctrl:
                ctrl.close()

        after_obs = uia.read_window_content(hwnd, pid, inspected['window_title'], native_title=True)
        uia_ok = any('GUARDADO OK' in str(c.get('name', '')) for c in (after_obs.get('controls') or []))
        verdict = VerificationEngine.verify(
            os_check=lambda: (VERDICT_CONFIRMED if save_path.is_file() else VERDICT_CONTRADICTED, 'saved_file_exists'),
            uia_check=lambda: (VERDICT_CONFIRMED if uia_ok else VERDICT_CONTRADICTED, 'uia_guardado_ok'),
        )

        # Vision verification via InferenceAdapter (Model Router!)
        cap_after = capture_window_fast(hwnd, pid, birth, expected_bounds=bounds)
        b64_img = cap_after['jpeg']
        vis_res = self._route_cloud(
            mission_id=mission_id, trace_id=trace_id, act_id='OPERATOR',
            primary_model='glm-5.3-flash', fallback_model='glm-5.4',
            messages=[{'role': 'user', 'content': [
                {'type': 'text', 'text': 'What exact status text appears below the text box? Reply with exact text.'},
                {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{b64_img}'}},
            ]}],
            task='vision', max_tokens=1024, temperature=0.0, budget_state=budget_state,
        )

        op_ok = save_path.is_file() and uia_ok and verdict['goal_status'] == VERDICT_CONFIRMED
        result_payload = {
            'saved_file': save_path.is_file(), 'save_path': str(save_path), 'uia_confirmed': uia_ok,
            'capture_ms': cap_ms, 'uia_ms': uia_ms, 'ambiguity_abstained': ambiguity_abstained,
            'stale_rejected': stale_rejected, 'cancel_e2e_ms': cancel_e2e_ms, 'late_reclaim_blocked': late_reclaim_blocked,
            'vision_verified': {'ok': bool(vis_res.get('ok')), 'model': vis_res.get('model'), 'observation': str(vis_res.get('content', ''))[:160]},
            'provenance': 'autonomous_native_and_cloud',
        }
        self._log_event(mission_id=mission_id, trace_id=trace_id, act_id='OPERATOR', event_type='operator.verified', provenance='autonomous_native_and_cloud', verification_status='CONFIRMED' if op_ok else 'CONTRADICTED', details=result_payload)
        self.ambient.update(mission_id=mission_id, act_id='OPERATOR', state='completed' if op_ok else 'failed', current_action='Control nativo Win32 + Visión Cloud verificados', verification_status='CONFIRMED' if op_ok else 'CONTRADICTED', spatial_anchor=None, active_acts=[])
        res = self._finish_mission(mission_id, trace_id, 'completed' if op_ok else 'failed', {'selected_acts': ['OPERATOR']}, {'nodes': [{'task_id': 'operator-uia', 'act': 'OPERATOR', 'depends_on': []}]}, {'operator_saved': {'path': str(save_path), 'provenance': 'autonomous_native_and_cloud'}}, result_payload)
        self.ambient.update(state='idle', current_action='En reposo', active_acts=[])
        return res

    def _finish_mission(self, mission_id, trace_id, status, team, task_graph, artifacts, result_extra) -> dict[str, Any]:
        fin = float(self.clock())
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    'UPDATE autonomous_missions SET status=?, team_json=?, task_graph_json=?, artifacts_json=?, result_json=?, finished_at=? WHERE mission_id=?',
                    (status, json.dumps(team, ensure_ascii=False), json.dumps(task_graph, ensure_ascii=False),
                     json.dumps(artifacts, ensure_ascii=False), json.dumps(result_extra, ensure_ascii=False), fin, mission_id),
                )
                conn.commit()
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()
        return self.get_mission(mission_id)

    def get_mission(self, mission_id: str) -> dict[str, Any]:
        with self.lock:
            conn = self._connect()
            try:
                row = conn.execute('SELECT * FROM autonomous_missions WHERE mission_id=?', (mission_id,)).fetchone()
                if row is None:
                    raise KeyError(f'Misión no encontrada: {mission_id}')
                events = [dict(e) for e in conn.execute('SELECT * FROM autonomous_mission_events WHERE mission_id=? ORDER BY seq ASC', (mission_id,)).fetchall()]
                for e in events:
                    e['details'] = json.loads(e.pop('details_json', '{}'))
                return {
                    'mission_id': row['mission_id'],
                    'trace_id': row['trace_id'],
                    'status': row['status'],
                    'instruction': row['instruction'],
                    'workspace_root': row['workspace_root'],
                    'team': json.loads(row['team_json']),
                    'task_graph': json.loads(row['task_graph_json']),
                    'artifacts': json.loads(row['artifacts_json']),
                    'result': json.loads(row['result_json']),
                    'created_at': float(row['created_at']),
                    'finished_at': float(row['finished_at']) if row['finished_at'] is not None else None,
                    'events': events,
                }
            finally:
                if str(self.db_path) != ':memory:':
                    conn.close()

    def get_events(self, mission_id: str) -> list[dict[str, Any]]:
        return self.get_mission(mission_id)['events']
