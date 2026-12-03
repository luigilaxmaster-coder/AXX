"""Bounded, executable geometric methods. No object-name routing or generated code.

Coordinates are unitless presentation coordinates; rotations are degrees. Structural
validation is evidence of a contract, never certification or visual acceptance.
"""
from __future__ import annotations

import copy
import hashlib
import inspect
import json
import math
import re
from typing import Any

from backend.spatial.geometry_intelligence import GENERATOR_CATALOG, MATERIAL_LIBRARY
from backend.spatial.v8_primitives import Frame, Ids, V8_MATERIALS, screw_field, smd_field, braided_cable
from backend.spatial.v9_surface_modeling import g_blade, g_loft, g_bezier
from backend.spatial.visual_intelligence import PROFILES, validate_geometry, validate_presentation

VERSION = '1.0'
_COMMON = {'oid', 'label', 'group', 'position', 'rotation'}
_META = {
    'spur_gear': ('mechanical', ['toothed_profile', 'bore'], ['extrude']),
    'bearing': ('mechanical', ['annular_race', 'bore'], ['revolve']),
    'shaft_stepped': ('mechanical', ['stepped_axis', 'journals'], ['revolve']),
    'coil_spring': ('mechanical', ['helical_wire'], ['helix']),
    'pcb_board': ('electronic', ['board_outline', 'mounting_holes'], ['extrude']),
    'heatsink_finned': ('mechanical', ['thermal_fins'], ['extrude']),
    'axial_fan_rotor': ('aerodynamic', ['twisted_blades', 'radial_instances'], ['blade']),
    'perforated_plate': ('hard_surface', ['perforations'], ['extrude']),
    'ribbed_housing': ('thin_shell', ['hollow_enclosure'], ['shell', 'extrude']),
    'bezier_shell': ('organic', ['double_curvature'], ['bezier']),
    'tapered_conduit': ('flexible', ['variable_radius_route'], ['sweep']),
    'airfoil': ('aerodynamic', ['twisted_blades', 'camber'], ['blade']),
    'loft_sections': ('hard_surface', ['section_transition'], ['loft']),
    'bezier_patch': ('organic', ['double_curvature', 'control_net'], ['bezier']),
    'fastener_field': ('repetitive', ['fasteners', 'recessed_heads'], ['extrude']),
    'smd_field': ('electronic', ['smd_components', 'metal_terminations'], ['extrude']),
    'braided_route': ('flexible', ['cable_route', 'parallel_strands'], ['sweep']),
}


def _number(v: Any, low: float, high: float, name: str, integer: bool = False) -> float | int:
    if type(v) not in (int, float) or not math.isfinite(v) or not low <= v <= high or (integer and type(v) is not int):
        raise ValueError(f'{name}: expected {"integer" if integer else "finite number"} in [{low}, {high}]')
    return v


def _vector(v: Any, name: str, dims: int = 3, low: float = -20, high: float = 20) -> list[float]:
    if not isinstance(v, list) or len(v) != dims:
        raise ValueError(f'{name}: expected {dims} coordinates')
    return [_number(x, low, high, name) for x in v]


def _points(v: Any, name: str, dims: int, low_count: int, high_count: int) -> list[list[float]]:
    if not isinstance(v, list) or not low_count <= len(v) <= high_count:
        raise ValueError(f'{name}: expected {low_count}..{high_count} points')
    return [_vector(p, name, dims) for p in v]


def _text(v: Any, name: str, limit: int = 100) -> str:
    if not isinstance(v, str) or not v.strip() or len(v) > limit or '\x00' in v:
        raise ValueError(f'{name}: invalid text')
    return v.strip()


def validate_objects(objects: list[dict], profile: str = 'professional') -> list[dict]:
    """Validate the complete emitted contract, including instance/triangle budgets."""
    steps = [dict(id=f's{i}', title='Geometry', body='Declarative geometry.', narration='Declarative geometry.', basis='assumed') for i in (1, 2)]
    return validate_presentation(dict(schema_version='1.1', kind='presentation', title='Geometric skill',
        summary='Bounded constructive method.', fidelity='conceptual', steps=steps,
        scene=dict(fidelity='conceptual', objects=objects, profile=profile)))['scene']['objects']


def _specs(name: str) -> dict[str, dict]:
    """Closed input descriptors, shared by the validator and planner catalog."""
    if name in GENERATOR_CATALOG:
        result = {}
        for key, p in inspect.signature(GENERATOR_CATALOG[name]).parameters.items():
            if key in _COMMON:
                continue
            spec: dict[str, Any] = {'type': 'number', 'minimum': .01, 'maximum': 8}
            if p.default is not inspect.Parameter.empty:
                spec['default'] = p.default
            if key == 'material_key':
                spec = {'type': 'string', 'enum': list(MATERIAL_LIBRARY), 'default': p.default}
            elif key == 'open_face':
                spec = {'type': 'string', 'enum': ['x+', 'x-', 'y+', 'y-', 'z+', 'z-'], 'default': p.default}
            elif key == 'path':
                spec = {'type': 'points3', 'minItems': 2, 'maxItems': 64}
            elif key in ('teeth', 'fins', 'blade_count', 'nx', 'ny'):
                bounds = {'teeth': (6, 16), 'fins': (3, 14), 'blade_count': (2, 32), 'nx': (1, 16), 'ny': (1, 16)}[key]
                spec.update(type='integer', minimum=bounds[0], maximum=bounds[1])
            elif key == 'turns':
                spec.update(minimum=.1, maximum=32)
            elif key in ('wire', 'thickness', 'mount_hole_r', 'hole_r', 'corner_r'):
                spec.update(minimum=.005, maximum=1)
            result[key] = spec
        return result
    if name == 'airfoil':
        result = {}
        for k, p in inspect.signature(g_blade).parameters.items():
            bounds = {'root_radius': (0, 8), 'span': (.01, 8), 'root_chord': (.01, 5), 'tip_chord': (.01, 5),
                      'thickness': (.001, 1), 'root_twist': (-85, 85), 'tip_twist': (-85, 85),
                      'sweep': (-5, 5), 'camber': (-.4, .4), 'segments': (8, 64), 'span_segments': (2, 16)}[k]
            result[k] = dict(type='integer' if k in ('segments', 'span_segments') else 'number', minimum=bounds[0], maximum=bounds[1])
            if p.default is not inspect.Parameter.empty:
                result[k]['default'] = p.default
        return result
    if name == 'loft_sections':
        return {'sections': {'type': 'sections', 'minItems': 2, 'maxItems': 16}}
    if name == 'bezier_patch':
        return {'control_points': {'type': 'control_net', 'minItems': 3, 'maxItems': 8},
                'thickness': dict(type='number', minimum=.001, maximum=1, default=.04),
                'segments': dict(type='integer', minimum=8, maximum=64, default=18),
                'v_segments': dict(type='integer', minimum=8, maximum=64, default=18)}
    if name in ('fastener_field', 'smd_field'):
        specs = {'positions': {'type': 'points2', 'minItems': 1, 'maxItems': 64},
                 'z': dict(type='number', minimum=-10, maximum=10, default=0)}
        if name == 'fastener_field':
            specs.update(radius=dict(type='number', minimum=.01, maximum=.5, default=.03),
                         depth=dict(type='number', minimum=.01, maximum=.5, default=.014))
        else:
            specs['size'] = dict(type='size3', default=[.12, .06, .04])
        return specs
    return {'path': {'type': 'points3', 'minItems': 2, 'maxItems': 64},
            'radius': dict(type='number', minimum=.005, maximum=1, default=.04),
            'strands': dict(type='integer', minimum=1, maximum=8, default=1),
            'spacing': dict(type='number', minimum=0, maximum=1, default=0)}


def _parameters(name: str, params: Any) -> dict:
    if not isinstance(params, dict):
        raise ValueError('params must be an object')
    specs = _specs(name)
    if set(params) - set(specs):
        raise ValueError(f'Unknown parameters: {sorted(set(params)-set(specs))}')
    out = {}
    for key, spec in specs.items():
        if key not in params and 'default' not in spec:
            raise ValueError(f'Missing parameter: {key}')
        v = copy.deepcopy(params.get(key, spec.get('default')))
        typ = spec['type']
        if typ in ('number', 'integer'):
            v = _number(v, spec['minimum'], spec['maximum'], key, typ == 'integer')
        elif typ == 'string':
            if not isinstance(v, str) or v not in spec['enum']:
                raise ValueError(f'{key}: unsupported value')
        elif typ.startswith('points'):
            v = _points(v, key, int(typ[-1]), spec['minItems'], spec['maxItems'])
        elif typ == 'size3':
            v = _vector(v, key, low=.01, high=5)
        elif typ == 'sections':
            if not isinstance(v, list) or not 2 <= len(v) <= 16:
                raise ValueError('sections: 2..16 required')
            for section in v:
                if not isinstance(section, dict) or set(section) != {'y', 'profile'}:
                    raise ValueError('section requires only y and profile')
                _number(section['y'], -10, 10, 'y')
                _points(section['profile'], 'profile', 2, 3, 64)
            if len({len(s['profile']) for s in v}) != 1 or any(a['y'] >= b['y'] for a, b in zip(v, v[1:])):
                raise ValueError('loft sections require equal contour lengths and increasing y')
        elif typ == 'control_net':
            if not isinstance(v, list) or not 3 <= len(v) <= 8:
                raise ValueError('control net: 3..8 rows required')
            v = [_points(row, 'control net row', 3, 3, 8) for row in v]
            if len({len(row) for row in v}) != 1:
                raise ValueError('control net must be rectangular')
        out[key] = v
    if 'path' in out and any(math.dist(a, b) < 1e-5 for a, b in zip(out['path'], out['path'][1:])):
        raise ValueError('Route has duplicate consecutive points')
    if name == 'bearing' and out['outer_r'] - out['inner_r'] <= .08:
        raise ValueError('bearing race requires radial clearance > .08')
    if name == 'spur_gear' and out['bore'] >= out['radius'] * .75:
        raise ValueError('gear bore intersects tooth roots')
    if name == 'shaft_stepped' and out['journal_r'] > out['base_r']:
        raise ValueError('journal must not exceed shaft radius')
    if name == 'coil_spring' and (out['wire'] >= out['radius'] or out['height']/out['turns'] <= out['wire']*2):
        raise ValueError('spring wire overlaps adjacent turns')
    if name == 'ribbed_housing' and out['wall']*2 >= min(out['width'], out['height'], out['depth']):
        raise ValueError('wall consumes cavity')
    if name == 'pcb_board' and (min(out['width'], out['height']) <= .28+out['mount_hole_r']*2 or out['mount_hole_r'] >= .14 or out['corner_r'] >= min(out['width'], out['height'])/2):
        raise ValueError('board holes or corners exceed outline')
    if name == 'perforated_plate':
        if out['nx']*out['ny'] > 128:
            raise ValueError('hole grid exceeds 128 holes')
        for dimension, count in ((out['width'], out['nx']), (out['height'], out['ny'])):
            if out['hole_r'] >= dimension*.13 or (count > 1 and out['hole_r']*2 >= dimension*.72/(count-1)):
                raise ValueError('hole grid overlaps or leaves outline')
    return out


class GeometricSkillRegistry:
    def catalog(self) -> list[dict]:
        return [dict(id=name, version=VERSION, state='candidate', surface_classes=[meta[0]],
            features=meta[1], operators=meta[2], input={'additionalProperties': False, 'properties': _specs(name)},
            output=['objects', 'ir', 'anchors', 'component_anchors', 'provenance', 'next_id', 'units'],
            restrictions=['unitless coordinates', 'degree rotations', 'no collision or engineering certification', 'visual approval pending'],
            evidence={'implementation': ('backend/spatial/geometry_intelligence.py:'+GENERATOR_CATALOG[name].__name__) if name in GENERATOR_CATALOG else 'backend/spatial/geometric_skill_registry.py:_build',
                      'tests': 'backend/tests/test_geometric_skill_registry.py', 'visual_approval': False})
            for name, meta in _META.items()]

    def select(self, requirements: dict) -> dict:
        if not isinstance(requirements, dict) or set(requirements)-{'features', 'surface_classes', 'operators'}:
            raise ValueError('Selection requires only features, surface_classes and operators')
        remaining = {}
        for k in ('features', 'surface_classes', 'operators'):
            values = requirements.get(k, [])
            if not isinstance(values, list) or len(values) > 64 or any(not isinstance(v, str) or not 1 <= len(v) <= 80 for v in values):
                raise ValueError(f'Invalid {k}')
            remaining[k] = set(values)
        selected = []
        pool = self.catalog()
        while pool:
            scores = [(sum(len(remaining[k]&set(d[k])) for k in remaining), d) for d in pool]
            score, chosen = max(scores, key=lambda x: x[0])
            if not score:
                break
            selected.append(chosen)
            pool.remove(chosen)
            for k in remaining:
                remaining[k] -= set(chosen[k])
        return {'skills': selected, **{f'unresolved_{k}': sorted(v) for k, v in remaining.items()}}

    def execute(self, skill_id: str, params: dict, context: dict | None = None) -> dict:
        if not isinstance(skill_id, str) or skill_id not in _META:
            raise ValueError('Unknown geometric skill')
        p = _parameters(skill_id, params)  # Validate bounded collections BEFORE invoking trusted builders.
        c = copy.deepcopy(context) if context is not None else {}
        if not isinstance(c, dict) or set(c)-{'start_id', 'position', 'rotation', 'group', 'label', 'profile', 'reserved_ids'}:
            raise ValueError('Unknown execution context field')
        start = _number(c.get('start_id', 1), 1, 999, 'start_id', True)
        position = _vector(c.get('position', [0, 0, 0]), 'position')
        rotation = _vector(c.get('rotation', [0, 0, 0]), 'rotation', low=-360, high=360)
        group = _text(c.get('group', 'Geometric component'), 'group')
        label = _text(c.get('label', skill_id), 'label', 100)
        profile = c.get('profile', 'professional')
        if profile not in PROFILES:
            raise ValueError('Unknown profile')
        reserved = c.get('reserved_ids', [])
        if not isinstance(reserved, list) or len(reserved) > 999 or any(not isinstance(v, str) or not re.fullmatch(r'o[1-9][0-9]{0,2}', v) for v in reserved):
            raise ValueError('Invalid reserved_ids')
        # Builders here emit at most eight objects. Reserve their complete upper bound first.
        count = p.get('strands', 1) if skill_id == 'braided_route' else 2 if skill_id in ('smd_field', 'fastener_field') else 1
        if start+count > 1000 or any(f'o{i}' in reserved for i in range(start, start+count)):
            raise ValueError('Object ID range exhausted or reserved')
        ids = Ids(start)
        objects, ir, anchors = self._build(skill_id, p, ids, label, group)
        frame = Frame(position, rotation)
        local_anchors = copy.deepcopy(anchors)
        world_anchors = {k: frame.point(v) for k, v in anchors.items()}
        objects = validate_objects([dict(frame.apply(o), basis='assumed') for o in objects], profile)
        object_anchors = {}
        for obj, item in zip(objects, ir):
            item['object_id'] = obj['id']
            object_anchors[obj['id']] = copy.deepcopy(item.get('attachments', {}))
        digest = hashlib.sha256(json.dumps(p, sort_keys=True, allow_nan=False).encode()).hexdigest()
        return dict(objects=objects, ir=ir, anchors=object_anchors,
            component_anchors={'local': local_anchors, 'world': world_anchors},
            provenance=dict(skill_id=skill_id, version=VERSION, state='candidate', params=p,
                params_sha256=digest, basis='assumed', structural_validation=True,
                visual_approval=False, engineering_certified=False), next_id=ids.n, units='unitless')

    @staticmethod
    def _build(name, p, ids, label, group):
        if name in GENERATOR_CATALOG:
            built = GENERATOR_CATALOG[name](ids.next(), label, group, [0, 0, 0], **p)
            return [built['object']], [built['ir']], built['ir']['attachments']
        if name == 'fastener_field':
            objects = screw_field(ids, group, **p)
            anchors = {f'mount_{i}': [v[0], v[1], p['z']] for i, v in enumerate(p['positions'])}
        elif name == 'smd_field':
            objects = smd_field(ids, group, label, **p, mat='ic_black')
            anchors = {f'mount_{i}': [v[0], v[1], p['z']] for i, v in enumerate(p['positions'])}
        elif name == 'braided_route':
            objects = braided_cable(ids, label, group, **p)
            anchors = {'inlet': p['path'][0], 'outlet': p['path'][-1]}
        else:
            if name == 'airfoil':
                g = g_blade(**p)
                pts = [[-p['sweep']-p['root_chord'], -p['root_chord'], -p['root_radius']-p['span']],
                       [p['sweep']+p['root_chord'], p['root_chord'], p['root_radius']+p['span']]]
            elif name == 'loft_sections':
                g = g_loft(**p)
                pts = [[x, s['y'], z] for s in p['sections'] for x, z in s['profile']]
            else:
                g = g_bezier(**p)
                pts = [pt for row in p['control_points'] for pt in row]
            g, _ = validate_geometry(g)
            # Preserve authored coordinates; do not rescale their anchors by implicit fit.
            size = [max(.01, max(pt[i] for pt in pts)-min(pt[i] for pt in pts)+p.get('thickness', 0)*2) for i in range(3)]
            mat = MATERIAL_LIBRARY['aluminum_brushed']
            objects = [dict(id=ids.next(), label=label, group=group, shape='procedural', geometry=g,
                size=size, position=[0, 0, 0], rotation=[0, 0, 0], **copy.deepcopy(mat))]
            anchors = {'origin': [0, 0, 0]}
        ir = [dict(surface_class=_META[name][0], semantic_type=name, attachments={},
                   editable_params=copy.deepcopy(p), bounding_dimensions=o['size']) for o in objects]
        return objects, ir, anchors


_REGISTRY = GeometricSkillRegistry()
catalog = _REGISTRY.catalog
select = _REGISTRY.select
execute = _REGISTRY.execute
LEGACY_FEATURE_SKILLS = {name: name for name in GENERATOR_CATALOG}


def execute_legacy_feature(name: str, params: dict, context: dict | None = None) -> dict:
    """Safe replacement for raw keyword expansion; retains IR and provenance."""
    if name not in LEGACY_FEATURE_SKILLS:
        raise ValueError('Unknown legacy feature')
    return execute(LEGACY_FEATURE_SKILLS[name], params, context)
