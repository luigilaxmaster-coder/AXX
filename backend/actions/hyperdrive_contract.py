"""Unified multi-tier Hyperdrive action contract across Fast, Intelligent, and Advanced paths."""
from __future__ import annotations

import math
from typing import Any

TIERS = ('fast', 'intelligent', 'advanced')
MOTOR_SOURCES = ('reflex', 'uia', 'ocr', 'local_motor', 'llm_planner')
REQUIRED_FIELDS = frozenset({
    'tier',
    'goal',
    'observation_id',
    'window_identity',
    'preconditions',
    'target',
    'action',
    'expected_effect',
    'motor_source',
    'evidence',
})


def build_action_spec(
    *,
    tier: str,
    goal: str,
    observation_id: str,
    window_identity: dict[str, Any],
    preconditions: list[str] | dict[str, Any],
    target: dict[str, Any],
    action: dict[str, Any],
    expected_effect: dict[str, Any],
    motor_source: str,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = {
        'tier': tier,
        'goal': goal,
        'observation_id': observation_id,
        'window_identity': dict(window_identity),
        'preconditions': preconditions,
        'target': dict(target),
        'action': dict(action),
        'expected_effect': dict(expected_effect),
        'motor_source': motor_source,
        'evidence': dict(evidence or {'model_calls': 0 if tier == 'fast' else 1, 'guard_path': 'Guardian->REFLEX->ActionExecutor'}),
    }
    return validate_action_spec(spec)


def validate_action_spec(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict) or set(spec) != REQUIRED_FIELDS:
        raise ValueError('Contrato Hyperdrive incompleto o con campos no permitidos.')
    if spec['tier'] not in TIERS:
        raise ValueError(f"Nivel Hyperdrive inválido: {spec['tier']!r}")
    if spec['motor_source'] not in MOTOR_SOURCES:
        raise ValueError(f"Origen motor inválido: {spec['motor_source']!r}")
    if not isinstance(spec['goal'], str) or not 1 <= len(spec['goal'].strip()) <= 2000:
        raise ValueError('Objetivo de acción inválido.')
    if not isinstance(spec['observation_id'], str) or not 1 <= len(spec['observation_id']) <= 128:
        raise ValueError('observation_id requerido.')
    win = spec['window_identity']
    if not isinstance(win, dict) or type(win.get('window_id')) is not int or type(win.get('pid')) is not int:
        raise ValueError('window_identity requiere window_id y pid enteros.')
    if not isinstance(spec['target'], dict) or not isinstance(spec['action'], dict) or not isinstance(spec['expected_effect'], dict):
        raise ValueError('target, action y expected_effect deben ser objetos.')
    if not isinstance(spec['evidence'], dict) or spec['evidence'].get('bypass_executor') is True:
        raise ValueError('Ningún nivel puede omitir Guardian / ActionExecutor.')
    if spec['tier'] == 'fast' and spec['evidence'].get('model_calls', 0) != 0:
        raise ValueError('El nivel fast debe ejecutarse con 0 llamadas a modelos.')
    for coord in ('x', 'y'):
        if coord in spec['target'] and spec['target'][coord] is not None:
            val = spec['target'][coord]
            if type(val) not in (int, float) or not math.isfinite(val):
                raise ValueError('Coordenada objetivo inválida.')
    return spec
