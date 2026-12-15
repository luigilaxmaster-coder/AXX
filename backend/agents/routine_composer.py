"""Routine Composer: natural-language authoring, validation, dry-run simulation, and skill promotion.

All created routines start paused (enabled=False, requires_approval=True), use the
existing AutonomousRoutineService scheduler as authority, reject forbidden
capabilities or arbitrary unvalidated code, and promote only verified completed runs.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from backend.actions import skill_forge
from backend.agents.routines import FORBIDDEN_ROUTINE_CAPABILITIES
from backend.agents.syndicate import agent_id as syndicate_agent_id, compose as syndicate_compose, identity, literal_code
from backend.agents.syndicate_catalog import PACKS

VALID_TRIGGER_KINDS = frozenset({
    'schedule',
    'app_event',
    'file_change',
    'system_condition',
    'provider_available',
})

_UNSAFE_CODE_RE = re.compile(
    r'(?:__import__\s*\(|\beval\s*\(|\bexec\s*\(|powershell\s+-enc|invoke-expression|\biex\b)',
    re.I,
)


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


def compose_routine_draft(runtime, text_or_spec: str | dict[str, Any], conversation_id: str) -> dict[str, Any]:
    """Compose a paused routine from natural language (schedule or event trigger) or typed spec."""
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
        if spec.get('team_title'):
            want = identity(spec['team_title'])
            team = next((t for t in runtime.registry.list_teams() if identity(t.get('title')) == want and not t.get('disabled')), None)
            if not team or not team.get('members'):
                raise ValueError('El equipo solicitado no existe.')
            team_id = team['team_id']
            owner_id = team.get('coordinator_agent_id') or team['members'][0]['agent_id']
        else:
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
        return {'routine': routine}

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

    # Delegate standard schedule/team syntax to SYNDICATE compose, then validate
    result = syndicate_compose(runtime, raw, conversation_id)
    if 'routine' in result:
        validate_routine_draft(result['routine'])
    return result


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
