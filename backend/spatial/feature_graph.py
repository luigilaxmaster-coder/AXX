"""AXX Magic Pen V5 — Constructive Feature Graph with Incremental Dependency Rebuilds.

Allows models and engineers to compose arbitrary multi-stage constructive recipes
(base -> extrude/revolve/loft/sweep -> shell -> perforation -> cavity -> boolean ->
fillet -> rib -> pattern -> thread -> bezier/nurbs -> multilayer -> material/anchor)
instead of being limited to fixed generators. Editing a parameter invalidates and
recompiles ONLY the modified node and its transitive dependents.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any

from backend.spatial.geometry_intelligence import MATERIAL_LIBRARY, expand_feature_generator

FEATURE_OPS = (
    'base_structure',
    'extrude',
    'revolve',
    'loft',
    'sweep',
    'shell',
    'perforation',
    'cavity',
    'boolean',
    'fillet',
    'rib',
    'pattern',
    'thread',
    'bezier',
    'nurbs',
    'blade',
    'helix',
    'multilayer',
    'generator',
    'material',
    'anchor',
)


def _hash_params(op: str, params: dict[str, Any], dep_hashes: list[str]) -> str:
    blob = json.dumps({'op': op, 'params': params, 'deps': dep_hashes}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()[:16]


@dataclass
class FeatureNode:
    id: str
    op: str
    label: str = ''
    params: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    material_key: str | None = None
    anchors: dict[str, list[float]] = field(default_factory=dict)
    position_offset: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation_offset: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    emit_object: bool = True
    # Runtime incremental cache
    dirty: bool = True
    compiled_hash: str | None = None
    compiled_recipe: dict[str, Any] | None = None
    compiled_size: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'op': self.op,
            'label': self.label or self.id,
            'params': copy.deepcopy(self.params),
            'depends_on': list(self.depends_on),
            'material_key': self.material_key,
            'anchors': copy.deepcopy(self.anchors),
            'position_offset': list(self.position_offset),
            'rotation_offset': list(self.rotation_offset),
            'emit_object': self.emit_object,
        }


class FeatureGraph:
    """Directed Acyclic Graph of constructive CAD-like features for one component."""

    def __init__(self, component_id: str, name: str, *, default_material: str = 'metal_brushed') -> None:
        self.component_id = component_id
        self.name = name
        self.default_material = default_material
        self.nodes: dict[str, FeatureNode] = {}
        self.compile_count = 0

    def add_node(self, node: FeatureNode) -> FeatureNode:
        if node.op not in FEATURE_OPS:
            raise ValueError(f'Unsupported FeatureGraph op: {node.op}')
        for dep in node.depends_on:
            if dep not in self.nodes:
                raise ValueError(f'FeatureNode {node.id} depends on unknown node {dep}')
        self.nodes[node.id] = node
        self._mark_dependents_dirty(node.id)
        return node

    def update_param(self, node_id: str, **updates: Any) -> list[str]:
        """Edit parameters on one feature and invalidate ONLY its transitive dependents."""
        if node_id not in self.nodes:
            raise KeyError(f'Unknown feature node: {node_id}')
        node = self.nodes[node_id]
        node.params.update(updates)
        return self._mark_dependents_dirty(node_id)

    def _mark_dependents_dirty(self, root_id: str) -> list[str]:
        dirty_ids = []
        queue = [root_id]
        seen = set()
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            self.nodes[cur].dirty = True
            dirty_ids.append(cur)
            for nid, nd in self.nodes.items():
                if cur in nd.depends_on and nid not in seen:
                    queue.append(nid)
        return dirty_ids

    def topological_order(self) -> list[FeatureNode]:
        order, visiting, visited = [], set(), set()

        def dfs(nid: str):
            if nid in visited:
                return
            if nid in visiting:
                raise ValueError(f'Cycle detected in FeatureGraph at {nid}')
            visiting.add(nid)
            for dep in self.nodes[nid].depends_on:
                dfs(dep)
            visiting.remove(nid)
            visited.add(nid)
            order.append(self.nodes[nid])

        for nid in self.nodes:
            dfs(nid)
        return order

    def _compile_node(self, node: FeatureNode) -> tuple[dict[str, Any] | None, list[float]]:
        p = node.params
        op = node.op
        dep_recipe = None
        dep_size = [1.0, 1.0, 1.0]
        if node.depends_on:
            first_dep = self.nodes[node.depends_on[0]]
            dep_recipe = copy.deepcopy(first_dep.compiled_recipe)
            if first_dep.compiled_size:
                dep_size = list(first_dep.compiled_size)

        if op == 'base_structure':
            w = float(p.get('width', 1.0))
            h = float(p.get('height', 1.0))
            d = float(p.get('depth', 1.0))
            r = float(p.get('corner_radius', 0.0))
            hw, hh = w / 2.0, h / 2.0
            geom: dict[str, Any] = {
                'op': 'extrude',
                'profile': [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]],
                'depth': d,
                'bevel': float(p.get('bevel', 0.0)),
                'bevel_segments': int(p.get('bevel_segments', 3)),
                'segments': int(p.get('segments', 16)),
            }
            if r > 0:
                geom['corner_radius'] = min(r, min(w, h) * 0.45)
            return geom, [w, h, d]

        if op in ('extrude', 'revolve', 'loft', 'sweep', 'bezier', 'nurbs', 'blade', 'helix'):
            geom = {'op': op, **copy.deepcopy(p)}
            sz = [float(x) for x in p.get('size', dep_size)]
            geom.pop('size', None)
            return geom, sz

        if op == 'shell':
            if not dep_recipe:
                raise ValueError(f'shell node {node.id} requires a dependency geometry')
            geom = {'op': 'shell', 'child': dep_recipe, 'thickness': float(p.get('thickness', 0.06))}
            if p.get('open'):
                geom['open'] = p['open']
            return geom, dep_size

        if op == 'perforation':
            if not dep_recipe or dep_recipe.get('op') != 'extrude':
                raise ValueError(f'perforation node {node.id} requires an extrude dependency')
            geom = copy.deepcopy(dep_recipe)
            geom['hole_pattern'] = copy.deepcopy(p['hole_pattern'])
            return geom, dep_size

        if op == 'fillet':
            if not dep_recipe or dep_recipe.get('op') != 'extrude':
                raise ValueError(f'fillet node {node.id} requires an extrude dependency')
            geom = copy.deepcopy(dep_recipe)
            if 'corner_radius' in p:
                geom['corner_radius'] = float(p['corner_radius'])
            if 'bevel' in p:
                geom['bevel'] = float(p['bevel'])
                geom['bevel_segments'] = int(p.get('bevel_segments', 3))
            return geom, dep_size

        if op in ('cavity', 'boolean'):
            if len(node.depends_on) < 2:
                raise ValueError(f'{op} node {node.id} requires 2 dependencies (left, right)')
            left = copy.deepcopy(self.nodes[node.depends_on[0]].compiled_recipe)
            right = copy.deepcopy(self.nodes[node.depends_on[1]].compiled_recipe)
            geom = {
                'op': 'csg',
                'operation': 'difference' if op == 'cavity' else p.get('operation', 'union'),
                'left': left,
                'right': right,
                'right_position': list(p.get('right_position', [0.0, 0.0, 0.0])),
            }
            return geom, dep_size

        if op == 'pattern':
            if not dep_recipe:
                raise ValueError(f'pattern node {node.id} requires a dependency geometry')
            geom = {'op': 'pattern', 'child': dep_recipe, **{k: copy.deepcopy(v) for k, v in p.items() if k != 'size'}}
            sz = [float(x) for x in p.get('size', dep_size)]
            return geom, sz

        if op == 'rib':
            count = max(2, int(p.get('count', 4)))
            w = float(p.get('width', 0.04))
            h = float(p.get('height', 0.4))
            d = float(p.get('depth', 0.6))
            step = list(p.get('step', [0.15, 0.0, 0.0]))
            single = {'op': 'extrude', 'profile': [[-w/2, -h/2], [w/2, -h/2], [w/2, h/2], [-w/2, h/2]], 'depth': d}
            geom = {'op': 'pattern', 'mode': 'linear', 'count': count, 'step': step, 'child': single}
            span = [w + abs(step[0]) * (count - 1), h + abs(step[1]) * (count - 1), d + abs(step[2]) * (count - 1)]
            return geom, span

        if op == 'thread':
            r = float(p.get('radius', 0.15))
            pitch = float(p.get('pitch', 0.05))
            turns = int(p.get('turns', 6))
            geom = {'op': 'helix', 'radius': r, 'wire': pitch * 0.35, 'turns': turns,
                    'height': pitch * turns, 'segments': min(128, turns * 16), 'radial_segments': 8}
            return geom, [r * 2.2, pitch * turns, r * 2.2]

        if op == 'generator':
            exp = expand_feature_generator({
                'id': node.id, 'label': node.label or node.id, 'position': [0, 0, 0],
                'feature': {'name': p['name'], 'params': p.get('params', {})},
            })
            return exp['geometry'], list(exp['size'])

        if op in ('material', 'anchor', 'multilayer'):
            return dep_recipe, dep_size

        raise ValueError(f'Unhandled op: {op}')

    def compile_dirty(self) -> list[str]:
        """Recompile ONLY dirty nodes in topological order; return list of recompiled node IDs."""
        recompiled = []
        for node in self.topological_order():
            dep_hashes = [self.nodes[d].compiled_hash or '' for d in node.depends_on]
            h = _hash_params(node.op, node.params, dep_hashes)
            if not node.dirty and node.compiled_hash == h and node.compiled_recipe is not None:
                continue
            recipe, size = self._compile_node(node)
            node.compiled_recipe = recipe
            node.compiled_size = size
            node.compiled_hash = h
            node.dirty = False
            self.compile_count += 1
            recompiled.append(node.id)
        return recompiled

    def emit_objects(self, *, start_id: int, base_position: list[float],
                     group: str, base_rotation: list[float] | None = None) -> list[dict[str, Any]]:
        """Compile any dirty nodes and emit Presentation 1.1 procedural objects."""
        self.compile_dirty()
        # Any node consumed as an intermediate dependency by another modifying node is skipped unless emit_object=True
        consumed = set()
        for nd in self.nodes.values():
            if nd.op in ('shell', 'perforation', 'fillet', 'cavity', 'boolean', 'pattern'):
                consumed.update(nd.depends_on)
        objs = []
        idx = start_id
        for nd in self.topological_order():
            if not nd.emit_object or nd.id in consumed or nd.compiled_recipe is None:
                continue
            mat_key = nd.material_key or self.default_material
            preset = MATERIAL_LIBRARY.get(mat_key, {})
            pos = [round(base_position[i] + nd.position_offset[i], 5) for i in range(3)]
            rot = [round((base_rotation[i] if base_rotation else 0.0) + nd.rotation_offset[i], 3) for i in range(3)]
            obj: dict[str, Any] = {
                'id': f'o{idx}',
                'label': (nd.label or f'{self.name} — {nd.id}')[:80],
                'shape': 'procedural',
                'size': [max(0.01, round(v, 5)) for v in (nd.compiled_size or [1.0, 1.0, 1.0])],
                'position': pos,
                'rotation': rot,
                'color': preset.get('color', '#9aa6b4'),
                'material': preset.get('material', mat_key if mat_key in (
                    'metal_brushed', 'metal_polished', 'metal_anodized', 'plastic', 'rubber',
                    'glass', 'ceramic', 'wood', 'fabric', 'stone', 'paint', 'emissive'
                ) else 'metal_brushed'),
                'group': group[:80],
                'geometry': copy.deepcopy(nd.compiled_recipe),
            }
            if preset.get('pbr'):
                obj['pbr'] = copy.deepcopy(preset['pbr'])
            objs.append(obj)
            idx += 1
        return objs
