"""Bounded tree of trusted geometry and skill invocations; never executes model code."""
from __future__ import annotations

import copy
import math
import re

from backend.spatial.v8_primitives import Frame

MAX_DEPTH = 3
MAX_NODES = 32
MAX_OUTPUTS = 64


def _vector(value, name, bound):
    if (not isinstance(value, list) or len(value) != 3 or
            any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > bound for v in value)):
        raise ValueError(f'{name}: expected three finite coordinates within {bound}')
    return value


def compile_construction(target):
    """Compile a declarative tree to normal selectable Presentation objects.

    Input coordinates are relative to the containing node. Geometry and skill
    validation remain delegated to the existing bounded validators. Output is
    temporary until the entire plan passes its existing scene budgets.
    """
    from backend.spatial.geometric_skill_registry import _REGISTRY
    from backend.spatial.visual_intelligence import validate_geometry

    if not isinstance(target, dict) or not re.fullmatch(r'o[1-9][0-9]{0,2}', str(target.get('id', ''))):
        raise ValueError('construction requires an object ID o1..o999')
    graph = target.get('construction')
    start = int(target['id'][1:])
    root = Frame(_vector(target.get('position', [0, 0, 0]), 'position', 20),
                 _vector(target.get('rotation', [0, 0, 0]), 'rotation', 360))
    output, executed, active = [], [], set()
    counter = 0
    group = target.get('group', target.get('label', 'Construction'))
    if not isinstance(group, str) or not group.strip() or len(group) > 100:
        raise ValueError('construction group must be non-empty text')

    def walk(node, frames, names, depth):
        nonlocal start, counter
        if not isinstance(node, dict) or depth > MAX_DEPTH or id(node) in active:
            raise ValueError('invalid construction node, recursion or cycle')
        counter += 1
        if counter > MAX_NODES:
            raise ValueError('construction node budget exceeded')
        active.add(id(node))
        try:
            kind = node.get('kind')
            common = {'kind', 'label', 'position', 'rotation'}
            allowed = common | ({'children'} if kind == 'group' else {'name', 'params'} if kind == 'skill'
                                else {'geometry', 'size', 'color', 'material', 'pbr'} if kind == 'geometry' else set())
            if kind not in ('group', 'skill', 'geometry') or set(node) - allowed:
                raise ValueError('unknown construction node or field')
            label = node.get('label', kind)
            if not isinstance(label, str) or not label.strip() or len(label) > 100:
                raise ValueError('invalid construction label')
            local = Frame(_vector(node.get('position', [0, 0, 0]), 'position', 20),
                          _vector(node.get('rotation', [0, 0, 0]), 'rotation', 360))
            chain = [local, *frames]
            path = [*names, label][:5]
            if kind == 'group':
                children = node.get('children')
                if not isinstance(children, list) or not 1 <= len(children) <= MAX_NODES:
                    raise ValueError('group requires bounded children')
                for child in children:
                    walk(child, chain, path, depth + 1)
                return
            if kind == 'skill':
                built = _REGISTRY.execute(node.get('name'), node.get('params'),
                    {'start_id': start, 'label': label, 'group': group, 'profile': target.get('profile', 'professional')})
                objects, start = built['objects'], built['next_id']
                entry = copy.deepcopy(built['provenance'])
                entry['generated_ids'] = [obj['id'] for obj in objects]
                executed.append(entry)
            else:
                geometry, _ = validate_geometry(node.get('geometry'))
                size = _vector(node.get('size'), 'size', 20)
                if any(v <= 0 for v in size):
                    raise ValueError('geometry size must be positive')
                if start > 999:
                    raise ValueError('construction object IDs exhausted')
                obj = {'id': f'o{start}', 'label': label, 'group': group, 'shape': 'procedural',
                       'size': size, 'position': [0, 0, 0], 'rotation': [0, 0, 0],
                       'geometry': geometry, 'color': node.get('color', '#8899aa')}
                for key in ('material', 'pbr'):
                    if key in node:
                        obj[key] = copy.deepcopy(node[key])
                objects, start = [obj], start + 1
            if len(output) + len(objects) > MAX_OUTPUTS:
                raise ValueError('construction output budget exceeded')
            for obj in objects:
                for frame in chain:
                    obj = frame.apply(obj)
                obj['assembly_path'] = path
                output.append(obj)
        finally:
            active.remove(id(node))

    walk(graph, [root], [], 0)
    mode = target.get('enrichment', 'none')
    if mode not in ('none', 'functional'):
        raise ValueError('unknown construction enrichment mode')
    if mode == 'functional':
        from backend.spatial.semantic_enrichment import enrich_bearing_raceways
        for entry in executed:
            if entry['skill_id'] == 'bearing_assembly':
                output, trace = enrich_bearing_raceways(output, entry)
                entry['enrichment'] = trace
    return output, executed
