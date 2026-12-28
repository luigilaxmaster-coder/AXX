"""Opensky-inspired zero-inference Fast Path router over AXX typed primitives."""
from __future__ import annotations

import re
from typing import Any

from .command_language import LocalFollowUpState, plain, resolve_zero_inference_intent
from .smart_pointing import resolve_semantic_target


def resolve_fast_path(
    text: str,
    source: str = 'text',
    *,
    observed_window: dict[str, Any] | None = None,
    followup_state: LocalFollowUpState | None = None,
    workspace_root: str | None = None,
    procedure_library: Any = None,
    learning: Any = None,
    project_id: str = '',
    ocr_lines: list[dict[str, Any]] | None = None,
    ocr_transform: dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Resolve deterministic local intents into typed AXX actions with 0 model calls.

    Returns None for complex or ambiguous requests so the normal model path handles them.
    """
    intent = resolve_zero_inference_intent(text, source, followup_state=followup_state, now=now)
    if intent is None:
        return None

    kind = intent['intent']
    if kind != 'scroll' and followup_state is not None:
        followup_state.clear()

    if kind == 'media_key':
        return {
            'match': 'exact',
            'tier': 'fast',
            'command_id': 'axx.desktop.media_key',
            'inputs': {'key': intent['key'], 'repeat': intent['repeat']},
            'model_calls': 0,
            'intent': intent,
        }

    if kind == 'system':
        return {'match': 'exact', 'tier': 'fast', 'command_id': intent['command_id'], 'inputs': dict(intent['inputs']),
                'model_calls': 0, 'intent': intent}

    if kind in ('unsupported', 'close_tabs'):
        return {'match': 'unsupported' if kind == 'unsupported' else 'needs_observation', 'tier': 'fast', 'intent': intent,
                'message': intent.get('message') or 'Observa la ventana del navegador antes de cerrar sus pestañas.', 'model_calls': 0}

    if kind == 'file_find':
        if not workspace_root:
            return {'match': 'needs_input', 'tier': 'fast', 'message': 'Indica una carpeta autorizada para buscar archivos.', 'model_calls': 0}
        pattern = intent['pattern']
        if '*' not in pattern and '?' not in pattern:
            pattern = f'*{pattern}*'
        return {
            'match': 'exact',
            'tier': 'fast',
            'command_id': 'axx.file.find',
            'inputs': {'directory': str(workspace_root), 'pattern': pattern, 'recursive': True, 'limit': 25},
            'model_calls': 0,
            'intent': intent,
        }

    if kind == 'run_skill':
        name = intent['name']
        if learning is not None:
            learned = learning.find(name, project_id)
            if learned:
                return {'match': 'learned', 'tier': 'fast', 'action_id': learned['id'], 'title': learned['title'], 'model_calls': 0}
        if procedure_library is not None and getattr(procedure_library, 'records', None):
            norm = plain(name)
            hits = [
                rec for rec in procedure_library.records.values()
                if plain(rec.get('id', '')) == norm or norm in plain(rec.get('title', ''))
            ]
            if len(hits) == 1:
                return {
                    'match': 'procedure_found',
                    'tier': 'fast',
                    'procedure_id': hits[0]['id'],
                    'title': hits[0]['title'],
                    'execution_enabled': False,
                    'model_calls': 0,
                }
            if len(hits) > 1:
                return {'match': 'ambiguous', 'tier': 'fast', 'candidates': [h['id'] for h in hits[:8]], 'model_calls': 0}
        return {'match': 'unsupported', 'tier': 'fast', 'message': f'No encontré una habilidad verificada llamada «{name}».', 'model_calls': 0}

    if kind == 'point_control':
        if observed_window is None:
            return {
                'match': 'needs_observation',
                'tier': 'fast',
                'intent': intent,
                'message': f'Observa una ventana autorizada para señalar «{intent["query"]}».',
                'model_calls': 0,
            }
        target = resolve_semantic_target(
            observed_window,
            intent['query'],
            ocr_lines=ocr_lines,
            ocr_transform=ocr_transform,
            allow_visual_grounding=True,
        )
        if target['status'] == 'found':
            return {
                'match': 'exact',
                'tier': 'fast',
                'command_id': 'axx.desktop.pointer.move',
                'inputs': {'x': target['point']['x'], 'y': target['point']['y']},
                'pointing': target,
                'overlay_annotation': target['overlay_annotation'],
                'model_calls': 0,
            }
        return {
            'match': target['status'],
            'tier': 'fast',
            'pointing': target,
            'model_calls': 0,
        }

    if kind == 'scroll':
        if observed_window is None or not observed_window.get('observation'):
            return {
                'match': 'needs_observation',
                'tier': 'fast',
                'intent': intent,
                'message': 'Observa y enfoca la ventana autorizada antes de desplazar.',
                'model_calls': 0,
            }
        obs = observed_window['observation']
        bounds = obs.get('window_bounds') or observed_window.get('bounds') or {}
        if not bounds or bounds.get('width', 0) < 2 or bounds.get('height', 0) < 2:
            return {'match': 'needs_observation', 'tier': 'fast', 'intent': intent, 'model_calls': 0}
        cx = int(bounds['x']) + int(bounds['width']) // 2
        cy = int(bounds['y']) + int(bounds['height']) // 2
        return {
            'match': 'exact',
            'tier': 'fast',
            'command_id': 'axx.desktop.input',
            'inputs': {
                'window_id': int(obs['window_id']),
                'pid': int(obs['pid']),
                'observation_id': str(obs['observation_id']),
                'action': 'scroll',
                'x': cx,
                'y': cy,
                'delta_x': 0,
                'delta_y': int(intent['delta_y']),
            },
            'model_calls': 0,
            'intent': intent,
        }

    if kind == 'window_state':
        if observed_window is None or not observed_window.get('observation'):
            return {
                'match': 'needs_observation',
                'tier': 'fast',
                'intent': intent,
                'message': 'Observa la ventana autorizada antes de cambiar su estado.',
                'model_calls': 0,
            }
        obs = observed_window['observation']
        action = intent['action']
        moved = None
        if action == 'other_monitor':
            monitors, wb = obs.get('monitors') or [], obs.get('window_bounds') or {}
            if len(monitors) < 2:
                return {'match': 'unsupported', 'tier': 'fast', 'message': 'Solo veo una pantalla conectada.', 'model_calls': 0}
            cx, cy = int(wb.get('x', 0)) + int(wb.get('width', 0)) // 2, int(wb.get('y', 0)) + int(wb.get('height', 0)) // 2
            here = next((i for i, m in enumerate(monitors) if m['x'] <= cx < m['x'] + m['width'] and m['y'] <= cy < m['y'] + m['height']), 0)
            mon = monitors[(here + 1) % len(monitors)]
            width, height = min(int(wb.get('width', 0)), int(mon['width'])), min(int(wb.get('height', 0)), int(mon['height']))
            moved = {'x': int(mon['x']) + (int(mon['width']) - width) // 2, 'y': int(mon['y']) + (int(mon['height']) - height) // 2,
                     'width': max(64, width), 'height': max(64, height)}
        inputs: dict[str, Any] = {
            'window_id': int(obs['window_id']),
            'pid': int(obs['pid']),
            'observation_id': str(obs['observation_id']),
        }
        if moved:
            inputs.update(action='move_resize', bounds=moved)
        elif action in ('snap_left', 'snap_right'):
            monitors = obs.get('monitors') or []
            wb = obs.get('window_bounds') or {}
            cx = int(wb.get('x', 0)) + max(1, int(wb.get('width', 0))) // 2
            cy = int(wb.get('y', 0)) + max(1, int(wb.get('height', 0))) // 2
            mon = next((m for m in monitors if m['x'] <= cx < m['x'] + m['width'] and m['y'] <= cy < m['y'] + m['height']), None)
            if not mon and monitors:
                mon = monitors[0]
            if not mon:
                return {'match': 'needs_observation', 'tier': 'fast', 'intent': intent, 'model_calls': 0}
            half_w = max(64, int(mon['width']) // 2)
            inputs['action'] = 'move_resize'
            inputs['bounds'] = {
                'x': int(mon['x']) if action == 'snap_left' else int(mon['x']) + half_w,
                'y': int(mon['y']),
                'width': half_w,
                'height': max(64, int(mon['height'])),
            }
        else:
            inputs['action'] = action
        return {
            'match': 'exact',
            'tier': 'fast',
            'command_id': 'axx.desktop.window.state',
            'inputs': inputs,
            'model_calls': 0,
            'intent': intent,
        }

    return None
