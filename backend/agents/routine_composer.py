"""Routine Composer: natural-language authoring, validation, dry-run simulation, and skill promotion.

All created routines start paused (enabled=False, requires_approval=True), use the
existing AutonomousRoutineService scheduler as authority, reject forbidden
capabilities or arbitrary unvalidated code, and promote only verified completed runs.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Callable

from backend.actions import skill_forge
from backend.agents.routines import FORBIDDEN_ROUTINE_CAPABILITIES
from backend.agents.syndicate import agent_id as syndicate_agent_id, compose as syndicate_compose, identity, literal_code
from backend.agents.syndicate_catalog import PACKS

VALID_TRIGGER_KINDS = frozenset({
    'schedule',
    'app_event',
    'file_change',
    'folder_watch',
    'system_condition',
    'provider_available',
})

REGISTERED_ROUTINE_TOOLS = frozenset({
    'axx.commands',
    'axx.computer',
    'axx.code',
    'axx.spatial',
    'ledger.budget',
    'sentinel.verify',
    'archive.backup',
    'flow.routine',
})

_UNSAFE_CODE_RE = re.compile(
    r'(?:__import__\s*\(|\beval\s*\(|\bexec\s*\(|powershell\s+-enc|invoke-expression|\biex\b)',
    re.I,
)


def _ensure_file_trigger_table(db_path: str | Path) -> None:
    conn = sqlite3.connect(str(db_path), timeout=10, cached_statements=0)
    try:
        with conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS routine_file_triggers (
                routine_id TEXT PRIMARY KEY,
                watch_path TEXT NOT NULL,
                last_sha256 TEXT NOT NULL,
                run_count INTEGER NOT NULL DEFAULT 0,
                updated_at_ms INTEGER NOT NULL
            )''')
    finally:
        conn.close()


def _validate_compiled_spec(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise ValueError('La especificación compilada debe ser un objeto JSON.')
    trigger_kind = str(spec.get('trigger_kind') or 'schedule')
    if trigger_kind not in VALID_TRIGGER_KINDS:
        raise ValueError(f'Tipo de disparador inválido: {trigger_kind!r}')
    agent_name = str(spec.get('agent_name') or 'FLOW').strip().upper()
    if agent_name not in PACKS:
        raise ValueError(f'Especialista no registrado en rutina: {agent_name!r}')
    prompt = str(spec.get('prompt') or '').strip()
    if not 1 <= len(prompt) <= 4000 or _UNSAFE_CODE_RE.search(prompt):
        raise ValueError('La tarea compilada es inválida o contiene código arbitrario no permitido.')
    caps = [str(c).strip().lower() for c in (spec.get('capabilities') or [])]
    forbidden = [c for c in caps if c in FORBIDDEN_ROUTINE_CAPABILITIES]
    if forbidden:
        raise ValueError(f'Capacidades prohibidas en rutina autónoma: {forbidden}')
    raw_graph = spec.get('task_graph') or []
    if not isinstance(raw_graph, list):
        raise ValueError('task_graph debe ser una lista de nodos.')
    clean_graph = []
    seen_nodes: set[str] = set()
    for idx, node in enumerate(raw_graph[:16]):
        if not isinstance(node, dict):
            raise ValueError('Cada nodo de task_graph debe ser un objeto.')
        nid = str(node.get('id') or f'step-{idx + 1}').strip()
        n_act = str(node.get('act') or agent_name).strip().upper()
        n_tool = str(node.get('tool') or 'flow.routine').strip()
        n_action = str(node.get('action') or '').strip()
        if n_act not in PACKS:
            raise ValueError(f'Especialista inválido en task_graph: {n_act!r}')
        if n_tool not in REGISTERED_ROUTINE_TOOLS:
            raise ValueError(f'Herramienta no registrada en task_graph: {n_tool!r}')
        if not n_action or _UNSAFE_CODE_RE.search(n_action):
            raise ValueError('Acción inválida o insegura en task_graph.')
        deps = [str(d) for d in (node.get('depends_on') or []) if str(d) in seen_nodes]
        seen_nodes.add(nid)
        clean_graph.append({
            'id': nid,
            'act': n_act,
            'tool': n_tool,
            'action': n_action[:400],
            'depends_on': deps,
        })
    budget = float(spec.get('budget_usd', 0.25))
    if not 0.0 <= budget <= 5.0:
        raise ValueError('Presupuesto de rutina fuera de rango (0 a 5 USD).')
    out = dict(spec)
    out['trigger_kind'] = trigger_kind
    out['agent_name'] = agent_name
    out['prompt'] = prompt
    out['capabilities'] = caps
    out['task_graph'] = clean_graph
    out['budget_usd'] = round(budget, 4)
    return out


def compile_routine_spec_intelligent(
    runtime,
    instruction: str,
    *,
    model_call: Callable[[list[dict[str, Any]]], str] | None = None,
) -> dict[str, Any]:
    """Compile free-form natural language into a validated typed routine spec (Model Router -> deterministic NL)."""
    text = str(instruction or '').strip()
    if not 1 <= len(text) <= 2048:
        raise ValueError('Indica una instrucción válida.')
    if _UNSAFE_CODE_RE.search(text):
        raise ValueError('No se admite código arbitrario sin validación en una rutina.')

    # 1. Optional intelligent compilation via caller-provided model_call or runtime inference adapter
    effective_call = model_call
    if effective_call is None:
        adapter = getattr(runtime, 'inference_adapter', None)
        if adapter is not None and callable(getattr(adapter, 'route', None)):
            def _adapter_call(msgs):
                res = adapter.route({'task': 'parameters', 'selection_mode': 'automatic_free', 'messages': msgs,
                                     'generation': {'max_tokens': 350, 'temperature': 0}})
                if not isinstance(res, dict) or not res.get('ok'):
                    raise RuntimeError('router_unavailable')
                return (res.get('message') or {}).get('content') or ''
            effective_call = _adapter_call

    if effective_call is not None:
        try:
            sys_prompt = (
                'Return ONLY compact JSON matching {"trigger_kind":"schedule|app_event|file_change|system_condition|provider_available",'
                '"schedule_spec":"every:5m","agent_name":"FLOW","team_title":null,"prompt":"...",'
                '"conditions":{},"variables":{},"dependencies":[],"capabilities":[],"budget_usd":0.5,'
                '"task_graph":[{"id":"s1","act":"LEDGER","tool":"ledger.budget","action":"...","depends_on":[]}]}'
            )
            raw = effective_call([{'role': 'system', 'content': sys_prompt}, {'role': 'user', 'content': text}]).strip()
            if raw.startswith('```'):
                raw = raw.strip('`')
                if raw.lower().startswith('json'):
                    raw = raw[4:].strip()
            parsed = json.loads(raw)
            parsed['compilation_mode'] = 'intelligent_router'
            return _validate_compiled_spec(parsed)
        except Exception as exc:
            if isinstance(exc, ValueError) and ('código arbitrario' in str(exc) or 'Capacidades prohibidas' in str(exc) or 'Herramienta no registrada' in str(exc)):
                raise

    # 2. Deterministic natural-language compiler (no arbitrary code; typed TaskGraph)
    low = text.casefold()
    trigger_kind = 'schedule'
    conditions: dict[str, Any] = {}
    schedule_spec = 'every:15m'
    if any(k in low for k in ('archivo', 'materiales', 'guarde', 'carpeta', 'watch', 'cambie el', 'nuevo material', 'nuevos materiales')):
        trigger_kind = 'file_change'
        schedule_spec = 'every:5m'
        path_m = re.search(r'(?:archivo|carpeta|ruta)\s+([^\s,;]+)', text, re.I)
        conditions = {'watch_path': path_m[1] if path_m else 'materials_input.json'}
    elif any(k in low for k in ('sketchup', 'autocad', 'abra ', 'inicie ', 'aplicación')):
        trigger_kind = 'app_event'
        schedule_spec = 'every:5m'
        app_m = re.search(r'(sketchup|autocad|blender|explorer|code)', low)
        conditions = {'app_target': app_m[1] if app_m else 'application'}
    elif any(k in low for k in ('si chatgpt', 'si ollama', 'proveedor disponible')):
        trigger_kind = 'provider_available'
        conditions = {'provider_requirement': 'any_authorized'}

    if any(k in low for k in ('lunes', 'monday')):
        schedule_spec = '0 9 * * 1'

    nodes: list[dict[str, Any]] = []
    deps: list[str] = []

    def add_node(nid: str, act: str, tool: str, action: str) -> None:
        nodes.append({'id': nid, 'act': act, 'tool': tool, 'action': action, 'depends_on': list(deps)})
        deps.clear()
        deps.append(nid)

    if any(k in low for k in ('detect', 'lee', 'leer', 'material', 'guarde')):
        add_node('detect_input', 'FLOW', 'axx.computer', 'Detectar y leer entradas modificadas del workspace')
    if any(k in low for k in ('presupuesto', 'budget', 'cálculo', 'calculo')):
        add_node('update_budget', 'LEDGER', 'ledger.budget', 'Recalcular partidas, subtotal, contingencia y total')
    if any(k in low for k in ('verifi', 'comprueba', 'sentinel', 'revisión', 'revision')):
        add_node('verify_results', 'SENTINEL', 'sentinel.verify', 'Verificar cálculos y entregables generados')
    if any(k in low for k in ('copia', 'respaldo', 'backup', 'organice', 'reporte', 'informe', 'archive')):
        add_node('archive_backup', 'ARCHIVE', 'archive.backup', 'Organizar informe y crear copia de respaldo con hash')
    if not nodes:
        add_node('execute_flow', 'FLOW', 'flow.routine', text[:320])

    team_title = 'Architectural Atelier' if any(k in low for k in ('material', 'presupuesto', 'sketchup', '3d')) else None
    spec = {
        'trigger_kind': trigger_kind,
        'schedule_spec': schedule_spec,
        'agent_name': 'FLOW',
        'team_title': team_title,
        'prompt': text,
        'conditions': conditions,
        'variables': {'contingency_rate': 0.10} if 'presupuesto' in low else {},
        'dependencies': [],
        'capabilities': ['workspace_read', 'workspace_write'],
        'budget_usd': 0.50,
        'task_graph': nodes,
        'compilation_mode': 'deterministic_nl',
    }
    return _validate_compiled_spec(spec)


def validate_routine_draft(draft: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(draft, dict):
        raise ValueError('El borrador de rutina debe ser un objeto.')
    prompt = str(draft.get('prompt_text') or '').strip()
    if not 1 <= len(prompt) <= 4000:
        raise ValueError('La rutina requiere una tarea válida.')
    if _UNSAFE_CODE_RE.search(prompt):
        raise ValueError('No se admite código arbitrario sin validación en una rutina.')
    caps = [str(c).strip().lower() for c in (draft.get('capabilities') or [])]
    forbidden = [c for c in caps if c in FORBIDDEN_ROUTINE_CAPABILITIES]
    if forbidden:
        raise ValueError(f'Capacidades prohibidas en rutina autónoma: {forbidden}')
    meta = draft.get('trigger_meta') or {'kind': 'schedule'}
    if not isinstance(meta, dict) or meta.get('kind', 'schedule') not in VALID_TRIGGER_KINDS:
        raise ValueError('Tipo de disparador de rutina no permitido.')
    budget = float(draft.get('budget_usd', 0.25))
    if not 0.0 <= budget <= 5.0:
        raise ValueError('Presupuesto de rutina fuera de rango (0 a 5 USD).')
    return draft


def compose_routine_draft(
    runtime,
    text_or_spec: str | dict[str, Any],
    conversation_id: str,
    *,
    allow_intelligent: bool = True,
    model_call: Callable[[list[dict[str, Any]]], str] | None = None,
) -> dict[str, Any]:
    """Compose a paused routine from Fast Path syntax, free natural language, or typed spec."""
    if not runtime.chat_store or not conversation_id:
        raise ValueError('Abre el chat del proyecto para crear la rutina.')
    chat = runtime.chat_store.get(conversation_id)
    if not chat or chat['id'] != conversation_id:
        raise ValueError('El chat ya no está disponible.')

    if isinstance(text_or_spec, dict):
        spec = dict(text_or_spec)
        trigger_kind = str(spec.get('trigger_kind') or 'schedule')
        if trigger_kind not in VALID_TRIGGER_KINDS:
            raise ValueError('Tipo de disparador no soportado.')
        schedule_spec = str(spec.get('schedule_spec') or 'every:15m').strip()
        prompt = str(spec.get('prompt') or '').strip()
        caps = list(spec.get('capabilities') or [])
        budget = float(spec.get('budget_usd', 0.25))
        team_id = ''
        owner_id = ''
        if spec.get('team_title'):
            want = identity(spec['team_title'])
            team = next((t for t in runtime.registry.list_teams() if identity(t.get('title')) == want and not t.get('disabled')), None)
            if team and team.get('members'):
                team_id = team['team_id']
                owner_id = team.get('coordinator_agent_id') or team['members'][0]['agent_id']
            elif spec.get('compilation_mode') not in ('intelligent_router', 'deterministic_nl'):
                raise ValueError('El equipo solicitado no existe.')
        if not owner_id:
            name = str(spec.get('agent_name') or 'FLOW').strip().upper()
            if name not in PACKS:
                raise ValueError('Usa un especialista válido del catálogo.')
            owner_id = syndicate_agent_id(name)
        owner = runtime.registry.get_profile(owner_id)
        if not owner['enabled']:
            raise ValueError('El especialista no está disponible.')
        meta = {
            'kind': trigger_kind,
            'conditions': dict(spec.get('conditions') or {}),
            'dependencies': list(spec.get('dependencies') or []),
            'variables': dict(spec.get('variables') or {}),
            'task_graph': list(spec.get('task_graph') or []),
            'compilation_mode': str(spec.get('compilation_mode') or 'spec'),
            'provider_requirement': spec.get('provider_requirement'),
        }
        validate_routine_draft({'prompt_text': prompt, 'capabilities': caps, 'trigger_meta': meta, 'budget_usd': budget})
        key = hashlib.sha256('\0'.join([conversation_id, owner_id, team_id, schedule_spec, prompt, trigger_kind]).encode()).hexdigest()[:24]
        routine = runtime.routines.register_routine(
            routine_id='flow-' + key,
            agent_id=owner_id,
            team_id=team_id,
            conversation_id=conversation_id,
            schedule_spec=schedule_spec,
            requested_capabilities=caps,
            enabled=False,
            requires_approval=True,
            prompt_text=prompt,
            max_retries=0,
            budget_usd=budget,
            trigger_meta=meta,
            create_only=True,
        )
        return {'routine': routine, 'compilation_mode': meta['compilation_mode'], 'task_graph': meta['task_graph']}

    if not isinstance(text_or_spec, str) or not 1 <= len(text_or_spec.strip()) <= 1024:
        raise ValueError('Indica una instrucción válida.')
    raw = text_or_spec.strip()

    # Event-triggered natural language routines (file_change, app_event, provider_available)
    file_m = re.fullmatch(
        r'crea (?:una )?rutina cuando cambie (?:el archivo|la carpeta) ([^:\r\n]{1,160}?) con ([a-z]+)\s*[:,-]\s*(.{1,800})',
        raw, re.I,
    )
    if file_m:
        return compose_routine_draft(runtime, {
            'trigger_kind': 'file_change',
            'schedule_spec': 'every:5m',
            'agent_name': file_m[2],
            'prompt': file_m[3].strip(),
            'conditions': {'watch_path': file_m[1].strip()},
        }, conversation_id)

    app_m = re.fullmatch(
        r'crea (?:una )?rutina cuando (?:abra|inicie|cambie) ([^:\r\n]{1,120}?) con ([a-z]+)\s*[:,-]\s*(.{1,800})',
        raw, re.I,
    )
    if app_m:
        return compose_routine_draft(runtime, {
            'trigger_kind': 'app_event',
            'schedule_spec': 'every:5m',
            'agent_name': app_m[2],
            'prompt': app_m[3].strip(),
            'conditions': {'app_target': app_m[1].strip()},
        }, conversation_id)

    prov_m = re.fullmatch(
        r'crea (?:una )?rutina si hay proveedor disponible cada (\d{1,3}) (minutos?|horas?) con ([a-z]+)\s*[:,-]\s*(.{1,800})',
        raw, re.I,
    )
    if prov_m:
        count = int(prov_m[1])
        if count < 1:
            raise ValueError('El intervalo debe ser positivo.')
        return compose_routine_draft(runtime, {
            'trigger_kind': 'provider_available',
            'schedule_spec': f'every:{count}{prov_m[2][0].lower()}',
            'agent_name': prov_m[3],
            'prompt': prov_m[4].strip(),
            'provider_requirement': 'any_authorized',
        }, conversation_id)

    # Delegate standard schedule/team syntax to SYNDICATE Fast Path compose, then validate
    try:
        result = syndicate_compose(runtime, raw, conversation_id)
        if 'routine' in result:
            validate_routine_draft(result['routine'])
            result['compilation_mode'] = 'fast_path'
        return result
    except ValueError:
        if not allow_intelligent:
            raise
        spec = compile_routine_spec_intelligent(runtime, raw, model_call=model_call)
        return compose_routine_draft(runtime, spec, conversation_id)


def check_file_trigger_and_dispatch(
    runtime,
    routine_id: str,
    watch_file: str | Path,
    *,
    executor_fn: Callable[[dict[str, Any], Path, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Trigger an active file_change routine only when file SHA-256 actually changes; deduplicates repeats."""
    routine = runtime.routines.get_routine(routine_id)
    if not routine.get('enabled'):
        return {'triggered': False, 'reason': 'routine_paused', 'routine_id': routine_id}
    if routine.get('requires_approval') and routine.get('status') in ('awaiting_approval', 'paused_budget_exceeded'):
        return {'triggered': False, 'reason': routine.get('status'), 'routine_id': routine_id}
    path = Path(watch_file).resolve()
    if not path.is_file():
        return {'triggered': False, 'reason': 'watch_file_missing', 'routine_id': routine_id}
    current_hash = hashlib.sha256(path.read_bytes()).hexdigest()

    db_path = getattr(runtime.routines, 'db_path', None) or Path(runtime.base_dir) / 'state.db'
    _ensure_file_trigger_table(db_path)
    conn = sqlite3.connect(str(db_path), timeout=10, cached_statements=0)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute('SELECT last_sha256, run_count FROM routine_file_triggers WHERE routine_id=?', (routine_id,)).fetchone()
        if row and row['last_sha256'] == current_hash:
            return {
                'triggered': False,
                'reason': 'unchanged_sha256',
                'sha256': current_hash,
                'run_count': int(row['run_count']),
                'routine_id': routine_id,
            }
    finally:
        conn.close()

    if executor_fn is not None:
        exec_result = executor_fn(routine, path, current_hash)
    else:
        exec_result = runtime.routines.trigger_routine(routine_id, trigger_source='file_change')

    completed = bool(exec_result.get('executed') or exec_result.get('status') == 'completed')
    if completed:
        now_ms = int(time.time() * 1000)
        conn = sqlite3.connect(str(db_path), timeout=10, cached_statements=0)
        try:
            with conn:
                conn.execute(
                    '''INSERT INTO routine_file_triggers (routine_id, watch_path, last_sha256, run_count, updated_at_ms)
                       VALUES (?, ?, ?, 1, ?)
                       ON CONFLICT(routine_id) DO UPDATE SET
                         watch_path=excluded.watch_path,
                         last_sha256=excluded.last_sha256,
                         run_count=routine_file_triggers.run_count + 1,
                         updated_at_ms=excluded.updated_at_ms''',
                    (routine_id, str(path), current_hash, now_ms),
                )
        finally:
            conn.close()
    return {
        'triggered': completed,
        'routine_id': routine_id,
        'sha256': current_hash,
        'result': exec_result,
    }


def simulate_routine(runtime, draft_or_id: dict[str, Any] | str) -> dict[str, Any]:
    """Dry-run simulation of a routine without executing or mutating state."""
    routine = runtime.routines.get_routine(draft_or_id) if isinstance(draft_or_id, str) else draft_or_id
    validate_routine_draft(routine)
    next_runs = runtime.routines.preview_schedule(routine['schedule_spec'], count=3)
    owner = runtime.registry.get_profile(routine['agent_id'])
    grants = runtime.registry.list_permissions(routine['agent_id'])
    prompt = str(routine.get('prompt_text') or '')
    is_deterministic = False
    try:
        is_deterministic = literal_code(prompt) is not None
    except ValueError:
        is_deterministic = False
    return {
        'routine_id': routine['routine_id'],
        'owner_agent_id': owner['agent_id'],
        'owner_enabled': owner['enabled'],
        'team_id': routine.get('team_id') or '',
        'trigger_meta': routine.get('trigger_meta') or {'kind': 'schedule'},
        'schedule_spec': routine['schedule_spec'],
        'next_runs_ms': next_runs,
        'requires_approval': bool(routine.get('requires_approval', True)),
        'budget_usd': float(routine.get('budget_usd', 0.25)),
        'granted_tools': [g['tool_id'] for g in grants if g['approval_mode'] != 'deny'],
        'estimated_tier': 'fast' if is_deterministic else 'intelligent',
        'side_effects': 0,
    }


def promote_routine_to_skill(
    runtime,
    routine_id: str,
    *,
    skill_name: str,
    parameters_schema: dict[str, Any] | None = None,
    steps: list[dict[str, Any]] | None = None,
    holdout_inputs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convert a routine with verified completed runs into a reviewable skill candidate."""
    routine = runtime.routines.get_routine(routine_id)
    runs = runtime.routines.list_runs(routine_id=routine_id, limit=20)
    completed = [r for r in runs if r.get('status') == 'completed']
    if not completed:
        raise ValueError('Solo se pueden promover rutinas con al menos una ejecución completada y verificada.')

    schema = parameters_schema or {'type': 'object', 'properties': {'input': {'type': 'string'}}, 'required': ['input']}
    skill_steps = steps if steps is not None else [{'tool': 'system_telemetry', 'args': {}}]
    payload = {
        'name': str(skill_name).strip(),
        'parameters_schema': schema,
        'steps': skill_steps,
        'source_ref': f'nexus_plan:routine:{routine["routine_id"]}',
        'holdout_inputs': holdout_inputs or [{'input': 'sample'}],
    }
    skill_forge.validate(payload)
    forged = runtime.nexus.competitive.forge_skill(**payload)
    return {
        **forged,
        'source_routine_id': routine['routine_id'],
        'verified_runs': len(completed),
    }
