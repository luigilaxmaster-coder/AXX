"""Approved autonomous routine registration in the shared Nexus database."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sqlite3
import time
from contextlib import closing

from backend.agents.routines import FORBIDDEN_ROUTINE_CAPABILITIES, ID_RE, AutonomousRoutineService


FIELDS = {'routine_id', 'agent_id', 'conversation_id', 'schedule_spec', 'requested_capabilities',
          'enabled', 'requires_approval', 'prompt_text', 'max_retries', 'budget_usd', 'team_id'}


def validate(inputs):
    if not isinstance(inputs, dict) or set(inputs) - FIELDS:
        raise ValueError('Invalid routine registration inputs')
    for key in ('routine_id', 'agent_id', 'conversation_id'):
        if not isinstance(inputs.get(key), str) or not ID_RE.fullmatch(inputs[key]):
            raise ValueError(f'Invalid {key}')
    schedule = inputs.get('schedule_spec')
    if not isinstance(schedule, str) or len(schedule) > 120 or AutonomousRoutineService._compute_next_run_ms(schedule, int(time.time() * 1000)) is None:
        raise ValueError('Invalid routine schedule')
    capabilities = inputs.get('requested_capabilities', ['read_workspace'])
    if (not isinstance(capabilities, list) or len(capabilities) > 24
            or not all(isinstance(item, str) and 0 < len(item) <= 80 for item in capabilities)):
        raise ValueError('Invalid routine capability list')
    if {item.strip().lower() for item in capabilities} & FORBIDDEN_ROUTINE_CAPABILITIES:
        raise ValueError('Routine requests forbidden capabilities')
    if type(inputs.get('enabled', True)) is not bool or inputs.get('requires_approval', True) is not True:
        raise ValueError('Autonomous routines must preserve explicit per-run approval')
    prompt = inputs.get('prompt_text', '')
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        raise ValueError('Routine requires a bounded durable objective')
    retries = inputs.get('max_retries', 1)
    budget = inputs.get('budget_usd', 0.5)
    team = inputs.get('team_id', '')
    if type(retries) is not int or not 0 <= retries <= 5:
        raise ValueError('Invalid retry limit')
    if type(budget) not in (int, float) or not math.isfinite(budget) or not 0 <= budget <= 0.5:
        raise ValueError('Routine budget must be finite and at most USD 0.50')
    if not isinstance(team, str) or (team and not ID_RE.fullmatch(team)):
        raise ValueError('Invalid team id')


def _read_row(db_path, routine_id):
    with closing(sqlite3.connect(str(db_path), timeout=10.0)) as db:
        return db.execute('''SELECT routine_id,agent_id,conversation_id,schedule_spec,enabled,
            requires_approval,capabilities_json,status,prompt_text,max_retries,budget_usd,team_id
            FROM autonomous_routines WHERE routine_id=?''', (routine_id,)).fetchone()


def _matches(row, inputs):
    if not row:
        return False
    caps = json.loads(row[6])
    return tuple(row[:6]) == (
        inputs['routine_id'], inputs['agent_id'], inputs['conversation_id'], inputs['schedule_spec'],
        int(inputs.get('enabled', True)), 1) and caps == [str(c).strip().lower() for c in inputs.get('requested_capabilities', ['read_workspace'])] \
        and row[7] == ('scheduled' if inputs.get('enabled', True) else 'paused') \
        and row[8] == inputs['prompt_text'] and row[9] == inputs.get('max_retries', 1) \
        and row[10] == float(inputs.get('budget_usd', 0.5)) and row[11] == inputs.get('team_id', '')


class RoutineRegisterTool:
    name = 'routine_register'
    version = '1.0.0'
    description = 'Register one explicitly approved durable routine with a shared Nexus command receipt and independent database readback.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded routine with required per-run approval'
        except (ValueError, TypeError):
            return False, 'Invalid autonomous routine'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Routine registration requires the shared ActionExecutor journal')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        return self.execute(inputs)

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        try:
            validate(inputs)
            if cancelled.is_set():
                raise ValueError('Routine registration cancelled before dispatch')
            service = getattr(executor, 'routines', None)
            if service is None or Path(service.db_path).resolve() != Path(executor.db_path).resolve():
                raise RuntimeError('Routine service does not share the ActionExecutor database')
            if _read_row(executor.db_path, inputs['routine_id']):
                raise ValueError('Routine id already exists; update requires a separate reviewed command')
            outcome = service.register_routine(
                routine_id=inputs['routine_id'], agent_id=inputs['agent_id'],
                conversation_id=inputs['conversation_id'], schedule_spec=inputs['schedule_spec'],
                requested_capabilities=inputs.get('requested_capabilities', ['read_workspace']),
                enabled=inputs.get('enabled', True), requires_approval=True,
                prompt_text=inputs['prompt_text'], max_retries=inputs.get('max_retries', 1),
                budget_usd=float(inputs.get('budget_usd', 0.5)), team_id=inputs.get('team_id', ''))
            row = _read_row(executor.db_path, inputs['routine_id'])
            if not _matches(row, inputs):
                return ToolResult(False, error='Routine independent readback mismatch',
                    evidence={'effect_uncertain': True, 'operation_id': operation_id})
            return ToolResult(True, output={'routine_id': outcome['routine_id'], 'status': outcome['status'],
                'enabled': outcome['enabled'], 'requires_approval': outcome['requires_approval']}, evidence={
                'operation_id': operation_id, 'verification': 'independent_shared_routine_row_readback'})
        except (ValueError, TypeError, OSError, RuntimeError, sqlite3.Error) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': approved routine registration unavailable')

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Routine registration did not complete'
        try:
            validate(inputs)
            if not getattr(executor, 'routines', None):
                return False, 'Routine service unavailable'
            return _matches(_read_row(executor.db_path, inputs['routine_id']), inputs), 'Independent shared routine row readback'
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            return False, 'Routine readback unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Routine registration must be verified against the shared ActionExecutor database'
