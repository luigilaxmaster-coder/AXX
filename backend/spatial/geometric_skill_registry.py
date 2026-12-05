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
from backend.spatial.v8_primitives import (Frame, Ids, V8_MATERIALS, screw_field, smd_field,
                                            braided_cable, block, lathe, chamfer_profile, inst)
from backend.spatial.v9_surface_modeling import g_blade, g_loft, g_bezier, build_aerodynamic_fan_v9
from backend.spatial.visual_intelligence import PROFILES, validate_geometry, validate_presentation

VERSION = '1.0'
_COMMON = {'oid', 'label', 'group', 'position', 'rotation'}
_META = {
    'spur_gear': ('mechanical', ['toothed_profile', 'bore'], ['extrude']),
    'bearing': ('mechanical', ['annular_race', 'bore'], ['revolve']),
    'bearing_assembly': ('mechanical', ['annular_race', 'bore', 'rolling_elements', 'cage'], ['revolve', 'radial_instances']),
    'shaft_stepped': ('mechanical', ['stepped_axis', 'journals'], ['revolve']),
    'coil_spring': ('mechanical', ['helical_wire'], ['helix']),
    'pcb_board': ('electronic', ['board_outline', 'mounting_holes'], ['extrude']),
    'heatsink_finned': ('mechanical', ['thermal_fins'], ['extrude']),
    'finned_heat_exchanger_assembly': ('mechanical', ['thermal_fins', 'headers', 'inlet_outlet_ports', 'mounting_rails'], ['extrude', 'revolve', 'linear_instances']),
    'axial_fan_rotor': ('aerodynamic', ['twisted_blades', 'radial_instances'], ['blade']),
    'aerodynamic_rotor_assembly': ('aerodynamic', ['twisted_blades', 'camber', 'rotor_hub', 'stator', 'mounting_frame', 'fasteners'], ['blade', 'revolve', 'extrude', 'radial_instances']),
    'perforated_plate': ('hard_surface', ['perforations'], ['extrude']),
    'mounting_panel': ('hard_surface', ['panel_outline', 'mounting_holes'], ['extrude']),
    'ribbed_housing': ('thin_shell', ['hollow_enclosure'], ['shell', 'extrude']),
    'curved_channel': ('thin_shell', ['curved_passage', 'variable_width', 'open_ports'], ['mesh']),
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
    if name == 'mounting_panel':
        return {'outline': dict(type='points2', minItems=3, maxItems=32),
                'holes': dict(type='points3', minItems=1, maxItems=12),
                'depth': dict(type='number', minimum=.01, maximum=2),
                'bevel': dict(type='number', minimum=0, maximum=.1, default=.01),
                'material_key': dict(type='string', enum=list(MATERIAL_LIBRARY), default='aluminum_brushed')}
    if name == 'curved_channel':
        return {'bore': dict(type='number', minimum=.15, maximum=4),
                'start_width': dict(type='number', minimum=.10, maximum=3),
                'end_width': dict(type='number', minimum=.10, maximum=3),
                'height': dict(type='number', minimum=.10, maximum=3),
                'wall': dict(type='number', minimum=.01, maximum=.7),
                'turn': dict(type='number', minimum=30, maximum=350, default=270),
                'segments': dict(type='integer', minimum=16, maximum=48, default=36),
                'material_key': dict(type='string', enum=list(MATERIAL_LIBRARY), default='aluminum_brushed')}
    if name == 'finned_heat_exchanger_assembly':
        return {'length': dict(type='number', minimum=.8, maximum=8, default=3.2),
                'width': dict(type='number', minimum=.5, maximum=4, default=1.1),
                'thickness': dict(type='number', minimum=.12, maximum=1.5, default=.3),
                'fin_count': dict(type='integer', minimum=8, maximum=96, default=36),
                'housing_finish': dict(type='string', enum=['anodized_graphite', 'steel_white'], default='anodized_graphite')}
    if name == 'aerodynamic_rotor_assembly':
        return {'size': dict(type='number', minimum=.5, maximum=4, default=1.2),
                'depth': dict(type='number', minimum=.1, maximum=1, default=.25),
                'blade_count': dict(type='integer', minimum=3, maximum=16, default=9)}
    if name == 'bearing_assembly':
        return {'outer_r': dict(type='number', minimum=.12, maximum=5, default=.6),
                'inner_r': dict(type='number', minimum=.04, maximum=4, default=.3),
                'width': dict(type='number', minimum=.08, maximum=3, default=.25),
                'ball_count': dict(type='integer', minimum=6, maximum=24, default=10),
                'material_key': dict(type='string', enum=list(MATERIAL_LIBRARY), default='steel_machined')}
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
    if name == 'bearing_assembly':
        gap = out['outer_r'] - out['inner_r']
        if gap < .14:
            raise ValueError('bearing assembly requires radial thickness >= .14')
        ball_r = min(gap * .22, out['width'] * .28)
        pitch_radius = (out['outer_r'] + out['inner_r']) / 2
        if 2 * ball_r >= 2 * pitch_radius * math.sin(math.pi / out['ball_count']):
            raise ValueError('bearing rolling elements overlap at the selected count')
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
        # Reserve the full contiguous range before invoking a multi-object builder.
        count = (9 if skill_id == 'aerodynamic_rotor_assembly' else 7 if skill_id == 'finned_heat_exchanger_assembly' else 5 if skill_id == 'bearing_assembly' else p.get('strands', 1) if skill_id == 'braided_route'
                 else 2 if skill_id in ('smd_field', 'fastener_field') else 1)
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
        provenance = dict(skill_id=skill_id, version=VERSION, state='candidate', params=p,
                          params_sha256=digest, basis='assumed', structural_validation=True,
                          visual_approval=False, engineering_certified=False)
        if skill_id == 'mounting_panel':
            provenance['enrichment'] = copy.deepcopy(ir[0]['enrichment'])
        return dict(objects=objects, ir=ir, anchors=object_anchors,
                    component_anchors={'local': local_anchors, 'world': world_anchors},
                    provenance=provenance, next_id=ids.n, units='unitless')

    @staticmethod
    def _build(name, p, ids, label, group):
        if name == 'mounting_panel':
            from backend.spatial.semantic_enrichment import enrich_mounting_holes

            if p['bevel'] >= p['depth'] / 2:
                raise ValueError('bevel must be less than half the panel depth')
            outline = p['outline']
            size = [max(v[i] for v in outline) - min(v[i] for v in outline) for i in (0, 1)] + [p['depth']]
            obj = dict(id=ids.next(), label=label, group=group, shape='procedural', size=size,
                       position=[0, 0, 0], rotation=[0, 0, 0],
                       geometry=dict(op='extrude', profile=outline, depth=p['depth'], bevel=p['bevel'], fit='none'),
                       **copy.deepcopy(MATERIAL_LIBRARY[p['material_key']]))
            holes = [{'center': [x, y], 'radius': r} for x, y, r in p['holes']]
            objects, trace = enrich_mounting_holes([obj], {'feature': 'mounting_holes', 'object_id': obj['id'], 'holes': holes})
            if trace['status'] != 'applied':
                raise ValueError(trace.get('reason', 'mounting_panel requires a strictly convex outline'))
            anchors = {f'mount_{i + 1}': [x, y, 0] for i, (x, y, _) in enumerate(p['holes'])}
            ir = dict(surface_class='hard_surface', semantic_type=name, attachments=copy.deepcopy(anchors),
                      editable_params=copy.deepcopy(p), bounding_dimensions=size, enrichment=trace)
            return objects, [ir], anchors
        if name == 'curved_channel':
            from backend.spatial.curved_channel import build_channel

            dimensions = {key: value for key, value in p.items() if key != 'material_key'}
            geometry, size, anchors = build_channel(**dimensions)
            obj = dict(id=ids.next(), label=label, group=group, shape='procedural', geometry=geometry,
                       size=size, position=[0, 0, 0], rotation=[0, 0, 0],
                       **copy.deepcopy(MATERIAL_LIBRARY[p['material_key']]))
            ir = dict(surface_class='thin_shell', semantic_type=name, attachments=copy.deepcopy(anchors),
                      editable_params=copy.deepcopy(p), bounding_dimensions=size)
            return [obj], [ir], anchors
        if name == 'finned_heat_exchanger_assembly':
            length, width, thickness = p['length'], p['width'], p['thickness']
            tank_length = length * .075
            core_length = length - tank_length * 2
            spacing = core_length / (p['fin_count'] - 1)
            if spacing < .022:
                raise ValueError('fin_count is too large for the specified length and minimum fin spacing')
            rail_width = width * .04
            shell_mat = p['housing_finish']
            objects = []
            for sign, suffix in ((-1, 'posterior'), (1, 'frontal')):
                objects.append(block(ids, f'{label} riel {suffix}'[:100], group,
                                     length, thickness, rail_width,
                                     (0, 0, sign * (width / 2 - rail_width / 2)),
                                     radius=min(.015, thickness * .08), bevel=min(.006, thickness * .03), mat=shell_mat))
            for sign, suffix in ((-1, 'retorno'), (1, 'entrada y salida')):
                objects.append(block(ids, f'{label} colector {suffix}'[:100], group,
                                     tank_length, thickness, width,
                                     (sign * (length / 2 - tank_length / 2), 0, 0),
                                     radius=min(.025, thickness * .1, tank_length * .1),
                                     bevel=min(.01, thickness * .03, tank_length * .03), mat=shell_mat))
            port_radius = min(width * .055, thickness * .3)
            port_height = max(.06, thickness * .45)
            port_x = length / 2 - tank_length / 2
            port_y = -thickness / 2 - port_height / 2
            port_z = width * .22
            for sign, suffix in ((-1, 'entrada'), (1, 'salida')):
                objects.append(lathe(ids, f'{label} puerto {suffix}'[:100], group,
                                     chamfer_profile(port_radius, port_height, port_radius * .18, inner=port_radius * .45),
                                     (port_x, port_y, sign * port_z), axis='y', segments=24, mat='nickel'))
            fin_width = max(.01, min(.02, spacing * .35))
            first_fin = -(core_length - fin_width) / 2
            fin_spacing = (core_length - fin_width) / (p['fin_count'] - 1)
            fins = [inst((first_fin + i * fin_spacing, 0, 0)) for i in range(p['fin_count'])]
            objects.append(block(ids, f'{label} núcleo de aletas'[:100], group,
                                 fin_width, thickness * .86, width - rail_width * 2.1,
                                 (0, 0, 0), mat='brushed_aluminum', instances=fins))
            anchors = {'center': [0, 0, 0],
                       'inlet': [port_x, port_y - port_height / 2, -port_z],
                       'outlet': [port_x, port_y - port_height / 2, port_z]}
            ir = [dict(surface_class='mechanical', semantic_type=obj['label'], attachments={},
                       editable_params=copy.deepcopy(p), bounding_dimensions=obj['size']) for obj in objects]
            return objects, ir, anchors
        if name == 'aerodynamic_rotor_assembly':
            if not .1 <= p['depth'] / p['size'] <= .4:
                raise ValueError('depth must be between 10% and 40% of size')
            part = build_aerodynamic_fan_v9(ids, size=p['size'], depth=p['depth'], group=group,
                                            blade_count=p['blade_count'], rgb=False, include_screws=True)
            objects = part['objects']
            if len(objects) != 9:
                raise ValueError('Unexpected aerodynamic assembly object count')
            for part_obj in objects:
                suffix = part_obj['label'].removeprefix(group).strip()
                part_obj['label'] = f'{label} {suffix}'.strip()[:100]
            # Geometry is kept in the V9 local XY plane, with shaft axis along Z.
            # Channels are intentionally excluded because a parent Frame may rotate
            # them; the caller can define simulation after choosing the world axis.
            offset = p['size'] * .425
            anchors = {'center': [0, 0, 0], 'axis_front': [0, 0, p['depth'] / 2],
                       'axis_back': [0, 0, -p['depth'] / 2]}
            for x, side in ((-offset, 'left'), (offset, 'right')):
                for y, height in ((-offset, 'bottom'), (offset, 'top')):
                    anchors[f'mount_{side}_{height}'] = [x, y, 0]
            ir = [dict(surface_class='aerodynamic', semantic_type=part_obj['label'], attachments={},
                       editable_params=copy.deepcopy(p), bounding_dimensions=part_obj['size'])
                  for part_obj in objects]
            return objects, ir, anchors
        if name == 'bearing_assembly':
            inner, outer, width = p['inner_r'], p['outer_r'], p['width']
            pitch = (inner + outer) / 2
            ball_r = min((outer - inner) * .22, width * .28)
            clearance = ball_r * .025
            half = width / 2
            mat = copy.deepcopy(MATERIAL_LIBRARY[p['material_key']])

            def ring(part_label, inside, outside, height, y, material):
                profile = [[inside, -height / 2], [outside, -height / 2],
                           [outside, height / 2], [inside, height / 2], [inside, -height / 2]]
                return dict(id=ids.next(), label=f'{label} {part_label}'[:100], group=group,
                            shape='procedural', size=[2 * outside, height, 2 * outside],
                            position=[0, y, 0], rotation=[0, 0, 0],
                            geometry={'op': 'revolve', 'profile': profile, 'segments': 48}, **material)

            objects = [ring('pista exterior', pitch + ball_r + clearance, outer, width, 0, copy.deepcopy(mat)),
                       ring('pista interior', inner, pitch - ball_r - clearance, width, 0, copy.deepcopy(mat))]
            balls = []
            for i in range(p['ball_count']):
                angle = math.tau * i / p['ball_count']
                balls.append({'position': [pitch * math.cos(angle), 0, pitch * math.sin(angle)],
                              'rotation': [0, 0, 0], 'scale': [1, 1, 1]})
            objects.append(dict(id=ids.next(), label=f'{label} elementos rodantes'[:100], group=group,
                                shape='sphere', size=[ball_r * 2] * 3, position=[0, 0, 0],
                                rotation=[0, 0, 0], instances=balls, **copy.deepcopy(mat)))
            cage_material = copy.deepcopy(MATERIAL_LIBRARY['brass_turned'])
            cage_height = width * .08
            for side, sign in (('jaula frontal', 1), ('jaula posterior', -1)):
                objects.append(ring(side, pitch - ball_r * .55, pitch + ball_r * .55,
                                    cage_height, sign * (half - cage_height / 2), copy.deepcopy(cage_material)))
            anchors = {'axis_top': [0, half, 0], 'axis_bottom': [0, -half, 0], 'center': [0, 0, 0]}
            ir = [dict(surface_class='mechanical', semantic_type=part['label'], attachments={},
                       editable_params=copy.deepcopy(p), bounding_dimensions=part['size']) for part in objects]
            return objects, ir, anchors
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
