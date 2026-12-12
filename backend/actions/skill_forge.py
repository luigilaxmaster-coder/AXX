"""Create unpromoted Nexus skill candidates through the shared action journal."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def validate(inputs: dict) -> None:
    allowed = {'name', 'parameters_schema', 'steps', 'source_ref', 'holdout_inputs'}
    if not isinstance(inputs, dict) or set(inputs) - allowed:
        raise ValueError('Invalid skill forge inputs')
    name = inputs.get('name')
    schema = inputs.get('parameters_schema')
    steps = inputs.get('steps')
    source_ref = inputs.get('source_ref')
    holdouts = inputs.get('holdout_inputs', [])
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 128 or '\x00' in name:
        raise ValueError('Invalid skill name')
    if not isinstance(schema, dict) or not isinstance(schema.get('required', []), list):
        raise ValueError('Invalid skill parameters schema')
    required = schema.get('required', [])
    if len(required) > 64 or not all(isinstance(x, str) and 1 <= len(x) <= 128 for x in required):
        raise ValueError('Invalid required skill parameters')
    if not isinstance(steps, list) or len(steps) > 32:
        raise ValueError('Invalid skill steps')
    from .tools import get_tool
    for step in steps:
        if (not isinstance(step, dict) or set(step) - {'tool', 'args'}
                or not isinstance(step.get('tool'), str) or not get_tool(step['tool'])
                or not isinstance(step.get('args', {}), dict)):
            raise ValueError('Skill steps must reference registered tools with object arguments')
    if not isinstance(source_ref, str) or not source_ref.startswith('nexus_plan:') or len(source_ref) > 160:
        raise ValueError('Invalid skill provenance')
    if not isinstance(holdouts, list) or len(holdouts) > 50 or not all(isinstance(x, dict) for x in holdouts):
        raise ValueError('Invalid skill holdout inputs')
    payload = json.dumps({'name': name, 'schema': schema, 'steps': steps,
                          'holdouts': holdouts}, ensure_ascii=False, allow_nan=False)
    if len(payload.encode('utf-8')) > 128 * 1024:
        raise ValueError('Skill candidate exceeds the supported size')


def _expected(inputs: dict) -> tuple[str, str, str, str, float | None, int, str]:
    payload = json.dumps({'name': inputs['name'], 'schema': inputs['parameters_schema'],
                          'steps': inputs['steps']}, sort_keys=True)
    fingerprint = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    skill_id = 'skf-' + fingerprint[:12]
    required = set(inputs['parameters_schema'].get('required', []))
    holdouts = inputs.get('holdout_inputs') or []
    passed = sum(1 for case in holdouts if required.issubset(case))
    score = round(passed / len(holdouts), 3) if holdouts else None
    return (skill_id, inputs['name'], fingerprint,
            json.dumps(inputs['parameters_schema']), score, len(holdouts), inputs['source_ref'])


def _read_independent(db_path: str, skill_id: str):
    if db_path == ':memory:':
        return None
    with closing(sqlite3.connect(str(Path(db_path).resolve()), timeout=5)) as db:
        return db.execute('''SELECT skill_id,name,fingerprint,parameters_schema_json,holdout_score,
            holdout_cases,source_ref,version,stage FROM nexus_skill_forge WHERE skill_id=?''',
            (skill_id,)).fetchone()


def _matches(inputs: dict, row) -> bool:
    if not row:
        return False
    expected = _expected(inputs)
    return (tuple(row[:7]) == expected and row[7] == 1 and row[8] == 'candidate')


class SkillForgeCandidateTool:
    name = 'skill_forge_candidate'
    version = '1.0.0'
    description = 'Persist one approved, unpromoted skill candidate and independently verify its shared Nexus row.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded unpromoted skill candidate'
        except (ValueError, TypeError):
            return False, 'Invalid skill candidate'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Skill candidate mutation requires the shared ActionExecutor journal')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        from .tools import ToolResult
        return ToolResult(False, error='Skill candidate mutation requires admitted ActionExecutor context')

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        try:
            validate(inputs)
            if cancelled.is_set():
                return ToolResult(False, error='Skill candidate cancelled before persistence')
            provider = getattr(executor, 'runtime_services', {}).get('skill_forge_provider')
            manager = provider() if callable(provider) else None
            if (manager is None or Path(manager.db_path).resolve() != Path(executor.db_path).resolve()):
                return ToolResult(False, error='Skill forge shared database authority unavailable')
            result = manager.forge_skill(name=inputs['name'], parameters_schema=inputs['parameters_schema'],
                steps=inputs['steps'], source_ref=inputs['source_ref'],
                holdout_inputs=inputs.get('holdout_inputs'))
            if cancelled.is_set():
                return ToolResult(False, error='Skill candidate persisted but cancellation arrived before readback',
                    evidence={'effect_uncertain': True, 'operation_id': operation_id,
                              'skill_id': result.get('skill_id')})
            if not _matches(inputs, _read_independent(executor.db_path, result.get('skill_id', ''))):
                return ToolResult(False, error='Skill candidate independent readback mismatch',
                    evidence={'effect_uncertain': True, 'operation_id': operation_id,
                              'skill_id': result.get('skill_id')})
            output = {key: result[key] for key in ('skill_id', 'name', 'stage', 'fingerprint',
                'holdout_cases', 'holdout_score', 'auto_promoted')}
            return ToolResult(True, output=output, evidence={'operation_id': operation_id,
                'verification': 'independent_shared_nexus_skill_forge_readback'})
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, sqlite3.Error) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': approved skill forge unavailable',
                evidence={'effect_uncertain': True, 'operation_id': operation_id})

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Skill candidate operation did not complete'
        try:
            validate(inputs)
            row = _read_independent(executor.db_path, _expected(inputs)[0])
            return _matches(inputs, row), 'Independent shared Nexus skill candidate readback'
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
            return False, 'Skill candidate readback unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Skill candidate must be independently verified against shared Nexus storage'
