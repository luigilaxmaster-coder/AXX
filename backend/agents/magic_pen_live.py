"""Magic Pen Live Intelligence — LLM-generated GuidePlans with semantic re-anchoring.

Supports Smart Point, Smart Spotlight, Interactive Tutorial, Drawing Coach,
Error Inspector, Context Lens, Visual Compare, Assisted Execution, and Demonstration.
"""
from __future__ import annotations

import json
from typing import Any, Callable

MAGIC_PEN_MODALITIES = frozenset({
    'smart_point',
    'smart_spotlight',
    'interactive_tutorial',
    'drawing_coach',
    'error_inspector',
    'context_lens',
    'visual_compare',
    'assisted_execution',
    'demonstration',
})


def validate_guide_plan(plan: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise ValueError('GuidePlan must be a JSON object')
    modality = plan.get('modality')
    if modality not in MAGIC_PEN_MODALITIES:
        raise ValueError(f'Unsupported Magic Pen modality: {modality}')
    steps = plan.get('steps')
    if not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        raise ValueError('GuidePlan must contain between 1 and 20 steps')
    validated_steps = []
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f'Step {idx} must be an object')
        label = str(step.get('target_label') or '').strip()
        instruction = str(step.get('instruction') or '').strip()
        if not label or not instruction:
            raise ValueError(f'Step {idx} requires non-empty target_label and instruction')
        validated_steps.append({
            'step_id': str(step.get('step_id') or f'step-{idx + 1}'),
            'target_label': label,
            'instruction': instruction,
            'highlight': str(step.get('highlight') or 'ring'),
            'tentacle_cue': bool(step.get('tentacle_cue', True)),
        })
    return {
        'schema_version': '1.0',
        'modality': modality,
        'title': str(plan.get('title') or 'AXX Magic Pen Guide')[:140],
        'source': str(plan.get('source') or 'llm_live'),
        'steps': validated_steps,
    }


def generate_live_guide_plan(
    *,
    goal: str,
    modality: str,
    scene_controls: list[dict[str, Any]],
    model_call: Callable[[list[dict[str, Any]]], str],
) -> dict[str, Any]:
    """Generate a real GuidePlan via Ollama Cloud / Claude and validate its structure."""
    if modality not in MAGIC_PEN_MODALITIES:
        raise ValueError(f'Unsupported Magic Pen modality: {modality}')
    control_summary = [
        {'name': c.get('name', ''), 'type': c.get('control_type', ''), 'enabled': c.get('enabled', True)}
        for c in scene_controls[:40]
        if c.get('name')
    ]
    messages = [
        {
            'role': 'system',
            'content': (
                'Return ONLY compact JSON matching: '
                '{"modality":"<modality>","title":"<short title>","steps":[{"step_id":"s1","target_label":"<exact control name>","instruction":"<concise guidance>","highlight":"ring|spotlight|arrow"}]}'
            ),
        },
        {
            'role': 'user',
            'content': json.dumps({'goal': goal, 'modality': modality, 'visible_controls': control_summary}, ensure_ascii=False),
        },
    ]
    raw = model_call(messages).strip()
    if raw.startswith('```'):
        raw = raw.strip('`')
        if raw.lower().startswith('json'):
            raw = raw[4:].strip()
    parsed = json.loads(raw)
    parsed['modality'] = modality
    parsed['source'] = 'llm_live'
    return validate_guide_plan(parsed)


def reanchor_guide_step(
    step: dict[str, Any],
    scene_controls: list[dict[str, Any]],
    *,
    dpi_scale: float = 1.0,
) -> dict[str, Any]:
    """Re-resolve semantic target bounds after window move, scroll, or DPI change."""
    target = step['target_label'].casefold()
    matches = [
        c for c in scene_controls
        if isinstance(c.get('name'), str)
        and c['name'].casefold() == target
        and not c.get('offscreen', False)
        and isinstance(c.get('bounds'), dict)
    ]
    if len(matches) != 1:
        return {
            'step_id': step['step_id'],
            'anchored': False,
            'reason': 'TARGET_AMBIGUOUS_OR_MISSING',
            'overlay_visible': False,
        }
    b = matches[0]['bounds']
    scale = dpi_scale if dpi_scale > 0 else 1.0
    return {
        'step_id': step['step_id'],
        'anchored': True,
        'overlay_visible': True,
        'control_id': matches[0].get('control_id'),
        'bounds': {
            'x': int(round(b['x'] * scale)),
            'y': int(round(b['y'] * scale)),
            'width': int(round(b['width'] * scale)),
            'height': int(round(b['height'] * scale)),
        },
    }
