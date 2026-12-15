"""Bounded, ephemeral semantic scenes from the authorized existing observer.

Geometry is physical desktop pixels. An accessible label is evidence of what an
application exposes, not proof of a file, process outcome or mission completion.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from typing import Any

MAX_NODES = 128
MAX_SCENE_BYTES = 64 * 1024
MAX_PROMPT_BYTES = 24 * 1024
ERROR = re.compile(r'(?i)(?:^|\n)\s*(?:error\b|exception\b|fall[oó]\b|fallido\b|failed\b|traceback\b)')
DOCUMENT = re.compile(r'(?i)\b([^<>:"/\\|?*\n]{1,100}\.(?:py|rs|js|ts|md|pdf|docx|xlsx|blend|skp|dwg|txt))\b')


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def box(value):
    if (not isinstance(value, dict) or not {'x', 'y', 'width', 'height'} <= set(value)
            or any(type(value[k]) not in (int, float) or not math.isfinite(value[k]) or abs(value[k]) > 1000000
                   for k in ('x', 'y', 'width', 'height')) or value['width'] <= 0 or value['height'] <= 0):
        return None
    return {k: round(value[k], 2) for k in ('x', 'y', 'width', 'height')}


def _inside(a, b):
    return (b['x'] <= a['x'] and b['y'] <= a['y'] and a['x'] + a['width'] <= b['x'] + b['width']
            and a['y'] + a['height'] <= b['y'] + b['height'])


def _clip(a, b):
    left, top = max(a['x'], b['x']), max(a['y'], b['y'])
    right = min(a['x'] + a['width'], b['x'] + b['width'])
    bottom = min(a['y'] + a['height'], b['y'] + b['height'])
    if right > left and bottom > top:
        return {'x': left, 'y': top, 'width': right - left, 'height': bottom - top}


def visible_regions(bounds, monitors):
    """Expose only intersections with the granted window, never monitor identities."""
    if monitors is None:
        return None
    if not bounds or not isinstance(monitors, list) or len(monitors) > 32:
        return []
    regions = []
    for monitor in monitors:
        screen = box(monitor)
        if not screen:
            return []
        clipped = _clip(bounds, screen)
        if clipped and clipped not in regions:
            regions.append(clipped)
    return sorted(regions, key=lambda r: (r['x'], r['y'], r['width'], r['height']))


def _covered(target, regions):
    """Check union coverage, including adjacent displays, mirrored areas and gaps."""
    if any(_inside(target, r) for r in regions):
        return True
    if len(regions) < 2:
        return False
    parts = [part for region in regions if (part := _clip(target, region))]
    edges = {target['x'], target['x'] + target['width']}
    for part in parts:
        edges.update((part['x'], part['x'] + part['width']))
    for x in sorted(edges)[:-1]:
        bottom = target['y']
        for start, end in sorted((p['y'], p['y'] + p['height']) for p in parts
                                 if p['x'] <= x < p['x'] + p['width']):
            if start > bottom:
                return False
            bottom = max(bottom, end)
        if bottom < target['y'] + target['height']:
            return False
    return True


def _relations(nodes, previous):
    # Reuse only complete geometry. Labels, states and identities are freshly observed.
    if (previous and not previous['coverage']['truncated'] and len(nodes) == len(previous['nodes'])
            and all(n['node_id'] == old['node_id'] and n['bounds'] == old['bounds']
                    for n, old in zip(nodes, previous['nodes']))):
        return [r.copy() for r in previous['relations']]
    relations = []
    for node in nodes:
        a = node['bounds']
        if not a:
            continue
        parents = [n for n in nodes if n is not node and n['bounds'] and _inside(a, n['bounds'])
                   and n['bounds']['width'] * n['bounds']['height'] > a['width'] * a['height']]
        if parents:
            parent = min(parents, key=lambda n: n['bounds']['width'] * n['bounds']['height'])
            relations.append({'type': 'geometric_containment', 'from': node['node_id'], 'to': parent['node_id']})
    return relations


def build(observed: dict, grant: dict, previous: dict | None, observed_at_ms: int) -> dict:
    """Build a scene without reading any additional window or calling a model."""
    bounds = box(observed.get('window_bounds'))
    regions = visible_regions(bounds, observed.get('monitors'))
    if previous and (previous['window']['window_id'], previous['window']['pid'], previous['window']['process_started']) != (
            grant['window_id'], grant['pid'], grant['birth']):
        previous = None
    nodes, identifiers, used = [], set(), 0
    truncated = bool(observed.get('truncated'))
    for item in observed.get('controls', []):
        if item.get('is_password') or item.get('offscreen') or not isinstance(item.get('control_id'), str):
            continue
        identity = item['control_id']
        if not identity or len(identity) > 160 or identity in identifiers:
            truncated = True
            continue
        node_bounds = box(item.get('bounds'))
        if node_bounds and (not bounds or not _inside(node_bounds, bounds)
                            or (regions is not None and not _covered(node_bounds, regions))):
            # Cross-window/offscreen geometry cannot become an interaction target.
            node_bounds = None
        node = {'node_id': identity, 'role': str(item.get('control_type') or '')[:80],
                'automation_id': str(item.get('automation_id') or '')[:160],
                'name': str(item.get('name') or '')[:256], 'text': str(item.get('text') or '')[:512],
                'value': str(item.get('value') or '')[:512], 'bounds': node_bounds,
                'enabled': item.get('enabled') is True, 'read_only': item.get('read_only') is True,
                'patterns': [v for v in (item.get('patterns') or []) if isinstance(v, str)][:16],
                'state': {k: v for k, v in (item.get('state') or {}).items()
                          if k in ('Toggle', 'ExpandCollapse', 'SelectionItem') and type(v) in (str, int, bool)},
                'provenance': observed.get('semantic_source', 'windows_uia'), 'confidence': 'direct_observation',
                'identity_scope': observed.get('identity_scope', 'native_uia_runtime_id'),
                'interaction_candidate': bool(node_bounds and item.get('enabled') is True)}
        size = len(json.dumps(node, ensure_ascii=False).encode())
        if len(nodes) >= MAX_NODES or used + size > MAX_SCENE_BYTES - 12000:
            truncated = True
            break
        nodes.append(node); identifiers.add(identity); used += size
    relations = _relations(nodes, previous)
    focused = observed.get('focused_control_id')
    if not isinstance(focused, str) or focused not in identifiers:
        focused = None
    old = {n['node_id']: n for n in (previous or {}).get('nodes', [])}
    current = {n['node_id']: n for n in nodes}
    added, removed, changed = sorted(current.keys() - old.keys()), sorted(old.keys() - current.keys()), []
    for key in sorted(current.keys() & old.keys()):
        fields = [k for k in ('name', 'text', 'value', 'state', 'enabled', 'bounds', 'role', 'automation_id',
                              'patterns', 'read_only') if current[key][k] != old[key][k]]
        if fields:
            changed.append({'node_id': key, 'fields': fields})
    error_nodes = [n['node_id'] for n in nodes if ERROR.search('\n'.join(n[k] for k in ('name', 'text', 'value')))]
    before_errors = set((previous or {}).get('visible_error_indicators', []))
    title = str(observed.get('title') or '')[:512]
    document = DOCUMENT.search(title)
    front = observed.get('foreground_window_id')
    foreground = front == grant['window_id'] if type(front) is int else None
    scene = {'schema_version': '1.0', 'scene_id': observed['observation_id'], 'observed_at_ms': observed_at_ms,
             'source': 'sentinel', 'window': {'window_id': grant['window_id'], 'pid': grant['pid'],
                'process_started': grant['birth'], 'application': str(observed.get('process_name') or '')[:128], 'title': title,
                'bounds': bounds, 'visible_regions': regions, 'foreground': foreground},
             'focused_node_id': focused, 'nodes': nodes, 'relations': relations,
             'coverage': {'truncated': truncated, 'semantic': 'accessibility_only',
                          'visual': 'captured_change_hash_only', 'nodes': len(nodes)},
             'visible_error_indicators': error_nodes,
             'document_hint': {'name': document[1].strip(), 'provenance': 'window_title', 'confidence': 'inferred_unverified'} if document else None,
             'transition': {'previous_scene_id': (previous or {}).get('scene_id'), 'baseline': previous is None,
                'added': added[:128], 'removed': removed[:128], 'changed': changed[:128],
                'new_error_indicators': sorted(set(error_nodes) - before_errors),
                'title_changed': previous is not None and title != previous['window']['title'],
                'focus_changed': previous is not None and focused != previous.get('focused_node_id'),
                'foreground_changed': previous is not None and previous['window'].get('foreground') != foreground,
                'visible_regions_changed': previous is not None and regions != previous['window'].get('visible_regions'),
                'geometry_changed': previous is not None and bounds != previous['window']['bounds']},
             'proves_mission_completion': False}
    scene['transition']['counts'] = {'added': len(added), 'removed': len(removed), 'changed': len(changed)}
    # Relation endpoints and deltas also consume bytes, not just control rows.
    while len(json.dumps(scene, ensure_ascii=False, allow_nan=False).encode()) > MAX_SCENE_BYTES - 256:
        lists = [scene['relations'], scene['transition']['added'], scene['transition']['removed'], scene['transition']['changed'],
                 scene['visible_error_indicators'], scene['transition']['new_error_indicators']]
        selected = max(lists, key=lambda rows: len(json.dumps(rows, ensure_ascii=False).encode()))
        if not selected: raise ValueError('Scene metadata exceeds its byte budget')
        del selected[len(selected) // 2:]
        scene['coverage']['truncated'] = True
    scene['semantic_sha256'] = digest({'nodes': nodes, 'relations': relations, 'window': scene['window'],
                                      'focus': focused, 'truncated': scene['coverage']['truncated']})
    return scene


def resolve(scene: dict, selector: dict) -> dict:
    """Exact semantic identity; ambiguity and partial coverage abstain."""
    keys = {'name', 'role', 'automation_id', 'node_id'}
    if (not isinstance(selector, dict) or not selector or set(selector) - keys
            or any(not isinstance(v, str) or not 0 < len(v) <= 256 for v in selector.values())):
        raise ValueError('A bounded semantic selector is required; coordinates are not an identity')
    candidates = [n for n in scene['nodes'] if all(n[k] == v for k, v in selector.items())]
    status = ('incomplete' if scene['coverage']['truncated'] else 'ambiguous' if len(candidates) > 1 else
              'not_found' if not candidates else 'unavailable' if not candidates[0]['interaction_candidate'] else 'found')
    return {'status': status, 'candidate_count': len(candidates), 'node': copy.deepcopy(candidates[0]) if status == 'found' else None,
            'scene_id': scene['scene_id'], 'observed_at_ms': scene['observed_at_ms'], 'effect_executed': False}


def prompt(scene: dict) -> dict:
    """Minimal bounded provider context, not the full observation tree."""
    nodes = [{k: n[k] for k in ('node_id', 'role', 'name', 'text', 'value', 'bounds', 'enabled', 'state')}
             for n in scene['nodes'][:24]]
    while len(json.dumps(nodes, ensure_ascii=False).encode()) > 14000:
        nodes.pop()
    identities = {n['node_id'] for n in nodes}
    result = {'scene_id': scene['scene_id'], 'window': copy.deepcopy(scene['window']), 'nodes': nodes,
            'relations': [copy.deepcopy(r) for r in scene['relations'] if r['from'] in identities and r['to'] in identities][:32],
            'transition': copy.deepcopy(scene['transition']),
            'visible_error_indicators': list(scene['visible_error_indicators']), 'document_hint': copy.deepcopy(scene['document_hint']),
            'coverage': {**scene['coverage'], 'prompt_nodes': len(nodes), 'omitted_from_prompt': len(scene['nodes']) - len(nodes)},
            'proves_mission_completion': False}
    while len(json.dumps(result, ensure_ascii=False, allow_nan=False).encode()) > MAX_PROMPT_BYTES:
        lists = [result['relations'], result['transition']['added'], result['transition']['removed'],
                 result['transition']['changed'], result['visible_error_indicators'], result['transition']['new_error_indicators'], nodes]
        selected = max(lists, key=lambda rows: len(json.dumps(rows, ensure_ascii=False).encode()))
        if not selected: raise ValueError('Prompt metadata exceeds its byte budget')
        del selected[len(selected) // 2:]
        result['coverage']['prompt_metadata_truncated'] = True
        result['coverage'].update(prompt_nodes=len(nodes), omitted_from_prompt=len(scene['nodes']) - len(nodes))
    # Later node trimming must never leave dangling relation endpoints.
    identities = {n['node_id'] for n in nodes}
    result['relations'] = [r for r in result['relations'] if r['from'] in identities and r['to'] in identities]
    return result
