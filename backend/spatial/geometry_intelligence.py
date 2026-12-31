"""Geometry Intelligence Layer, Adaptive Detail Synthesis (D0..D6), and Reusable Parametric Feature Generators.

No object-specific benchmark layout (e.g. PC dimensions) belongs here. Every generator produces
declarative Presentation 1.1 objects + attachment anchors + editable metadata validated by
visual_intelligence.py and compiled to real meshes by geometry-engine.js.
"""
from __future__ import annotations

import math
from typing import Any

from backend.spatial.visual_intelligence import validate_geometry

SURFACE_CLASSES = (
    'hard_surface', 'thin_shell', 'mechanical', 'electronic', 'flexible',
    'organic', 'architectural', 'transparent', 'repetitive', 'aerodynamic',
)
DETAIL_STAGES = ('D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6')

# Physically coherent reusable material library (no arbitrary debug colors).
MATERIAL_LIBRARY: dict[str, dict[str, Any]] = {
    'steel_machined': {'material': 'metal_brushed', 'color': '#8f98a3', 'pbr': {'roughness': 0.28, 'metalness': 0.92}},
    'aluminum_brushed': {'material': 'metal_brushed', 'color': '#c4cbd4', 'pbr': {'roughness': 0.34, 'metalness': 0.88}},
    'aluminum_anodized_dark': {'material': 'metal_anodized', 'color': '#1d222b', 'pbr': {'roughness': 0.36, 'metalness': 0.78}},
    'copper_polished': {'material': 'metal_polished', 'color': '#c87544', 'pbr': {'roughness': 0.18, 'metalness': 0.96}},
    'chrome_polished': {'material': 'metal_polished', 'color': '#d7dbe0', 'pbr': {'roughness': 0.12, 'metalness': 1.0}},
    'bronze_cast': {'material': 'metal_brushed', 'color': '#9b7046', 'pbr': {'roughness': 0.43, 'metalness': 0.9}},
    'brass_turned': {'material': 'metal_polished', 'color': '#c9a64b', 'pbr': {'roughness': 0.22, 'metalness': 0.92}},
    'tempered_glass': {'material': 'glass', 'color': '#c6d9e8', 'pbr': {'roughness': 0.05, 'metalness': 0.0, 'opacity': 0.32, 'transmission': 0.82, 'ior': 1.52, 'clearcoat': 0.6}},
    'abs_matte_dark': {'material': 'plastic', 'color': '#1a1d22', 'pbr': {'roughness': 0.52, 'metalness': 0.04}},
    'rubber_gasket': {'material': 'rubber', 'color': '#141518', 'pbr': {'roughness': 0.92, 'metalness': 0.0}},
    'silicon_die': {'material': 'metal_polished', 'color': '#2e3440', 'pbr': {'roughness': 0.12, 'metalness': 0.65, 'clearcoat': 0.8}},
    'pcb_fr4_dark': {'material': 'plastic', 'color': '#12261c', 'pbr': {'roughness': 0.38, 'metalness': 0.18, 'clearcoat': 0.3}},
    'nylon_braid': {'material': 'fabric', 'color': '#1b1d21', 'pbr': {'roughness': 0.86, 'metalness': 0.02}},
    'ceramic_white': {'material': 'ceramic', 'color': '#e4e7ec', 'pbr': {'roughness': 0.18, 'metalness': 0.0, 'clearcoat': 0.45}},
    'wood_oak': {'material': 'wood', 'color': '#9a7148', 'pbr': {'roughness': 0.68, 'metalness': 0.0}},
    'concrete_cast': {'material': 'stone', 'color': '#a6a39b', 'pbr': {'roughness': 0.9, 'metalness': 0.0}},
    'translucent_polymer': {'material': 'plastic', 'color': '#d7e4e7', 'pbr': {'roughness': 0.3, 'metalness': 0.0, 'opacity': 0.7, 'transmission': 0.55, 'ior': 1.47}},
    'organic_tissue': {'material': 'ceramic', 'color': '#c77d6e', 'pbr': {'roughness': 0.48, 'metalness': 0.0, 'clearcoat': 0.22}},
}


def synthesize_detail_budget(
    *,
    surface_class: str,
    bounding_size: list[float],
    importance: str = 'primary',
    hardware_profile: str = 'balanced',
    distance_factor: float = 1.0,
) -> dict[str, Any]:
    """Compute adaptive D0..D6 stage and geometric chord tolerance from size, curvature and hardware budget."""
    if surface_class not in SURFACE_CLASSES:
        raise ValueError(f'Unknown surface_class: {surface_class}')
    span = max(bounding_size) if bounding_size else 1.0
    prof_scale = {'light': 2.0, 'balanced': 1.0, 'professional': 0.6, 'maximum': 0.35}.get(hardware_profile, 1.0)
    imp_scale = {'hero': 0.6, 'primary': 1.0, 'secondary': 1.5, 'micro': 2.2}.get(importance, 1.0)
    base_tol = max(0.0005, min(0.05, 0.004 * span * prof_scale * imp_scale * max(0.3, distance_factor)))
    stage_idx = {'light': 3, 'balanced': 4, 'professional': 5, 'maximum': 6}.get(hardware_profile, 4)
    if importance == 'hero':
        stage_idx = min(6, stage_idx + 1)
    elif importance == 'micro':
        stage_idx = max(2, stage_idx - 1)
    curved = surface_class in ('mechanical', 'aerodynamic', 'organic', 'flexible', 'transparent')
    segments = max(12, min(96, int(round(32 / (prof_scale * imp_scale))) if curved else 16))
    return {
        'surface_class': surface_class,
        'target_stage': DETAIL_STAGES[stage_idx],
        'chord_tolerance': round(base_tol, 5),
        'recommended_segments': segments,
        'use_instancing': surface_class == 'repetitive',
        'subdivide_flat_surfaces': False,
    }


def _mat(name: str) -> dict[str, Any]:
    m = MATERIAL_LIBRARY.get(name, MATERIAL_LIBRARY['steel_machined'])
    return {'material': m['material'], 'color': m['color'], 'pbr': dict(m['pbr'])}


def _component(
    oid: str,
    label: str,
    group: str,
    size: list[float],
    position: list[float],
    geometry: dict[str, Any],
    material_key: str,
    *,
    rotation: list[float] | None = None,
    instances: list[dict[str, Any]] | None = None,
    surface_class: str = 'mechanical',
    anchors: dict[str, list[float]] | None = None,
    editable_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    clean_geom, est_tris = validate_geometry(geometry)
    obj: dict[str, Any] = {
        'id': oid, 'label': label, 'shape': 'procedural', 'size': [float(v) for v in size],
        'position': [float(v) for v in position], 'rotation': [float(v) for v in (rotation or [0, 0, 0])],
        'group': group, 'geometry': clean_geom, **_mat(material_key),
    }
    if instances:
        obj['instances'] = instances
    return {
        'object': obj,
        'ir': {
            'semantic_type': label, 'surface_class': surface_class, 'bounding_dimensions': size,
            'attachments': anchors or {'center': [0.0, 0.0, 0.0]},
            'editable_params': editable_params or {},
            'estimated_triangles': est_tris * max(1, len(instances or [])),
            'detail': synthesize_detail_budget(surface_class=surface_class, bounding_size=size),
        },
    }


# ---- Mechanical Feature Generators ----
def gen_spur_gear(oid: str, label: str, group: str, position: list[float], *,
                  radius: float = 0.6, thickness: float = 0.16, teeth: int = 16, bore: float = 0.18,
                  rotation: list[float] | None = None, material_key: str = 'steel_machined') -> dict[str, Any]:
    teeth = max(6, min(16, teeth))  # <= 64 contour points (4 pts/tooth)
    r_root = radius * 0.82
    profile = []
    for i in range(teeth):
        a0 = (i / teeth) * math.tau
        da = math.tau / teeth
        profile.append([round(math.cos(a0) * r_root, 5), round(math.sin(a0) * r_root, 5)])
        profile.append([round(math.cos(a0 + da * 0.22) * radius, 5), round(math.sin(a0 + da * 0.22) * radius, 5)])
        profile.append([round(math.cos(a0 + da * 0.52) * radius, 5), round(math.sin(a0 + da * 0.52) * radius, 5)])
        profile.append([round(math.cos(a0 + da * 0.74) * r_root, 5), round(math.sin(a0 + da * 0.74) * r_root, 5)])
    hole = [[round(math.cos(i / 16 * math.tau) * bore, 5), round(math.sin(i / 16 * math.tau) * bore, 5)] for i in range(16)]
    geom = {'op': 'extrude', 'profile': profile, 'holes': [hole], 'depth': thickness, 'bevel': min(0.012, thickness * 0.1), 'bevel_segments': 2}
    return _component(oid, label, group, [radius * 2, radius * 2, thickness], position, geom, material_key,
                      rotation=rotation, surface_class='mechanical',
                      anchors={'bore_front': [0, 0, thickness / 2], 'bore_rear': [0, 0, -thickness / 2]},
                      editable_params={'radius': radius, 'thickness': thickness, 'teeth': teeth, 'bore': bore})


def gen_bearing(oid: str, label: str, group: str, position: list[float], *,
                outer_r: float = 0.45, inner_r: float = 0.22, width: float = 0.18,
                rotation: list[float] | None = None, material_key: str = 'steel_machined') -> dict[str, Any]:
    mid = (outer_r + inner_r) * 0.5
    h = width * 0.5
    prof = [[inner_r, -h], [outer_r, -h], [outer_r, h], [mid + 0.03, h], [mid + 0.03, h * 0.65],
            [mid - 0.03, h * 0.65], [mid - 0.03, h], [inner_r, h], [inner_r, -h]]
    geom = {'op': 'revolve', 'profile': prof, 'segments': 48}
    return _component(oid, label, group, [outer_r * 2, width, outer_r * 2], position, geom, material_key,
                      rotation=rotation, surface_class='mechanical',
                      anchors={'axis_top': [0, h, 0], 'axis_bottom': [0, -h, 0]},
                      editable_params={'outer_r': outer_r, 'inner_r': inner_r, 'width': width})


def gen_shaft_stepped(oid: str, label: str, group: str, position: list[float], *,
                      length: float = 2.0, base_r: float = 0.18, journal_r: float = 0.12,
                      rotation: list[float] | None = None, material_key: str = 'steel_machined') -> dict[str, Any]:
    h = length * 0.5
    prof = [[0.0, -h], [journal_r, -h], [journal_r, -h * 0.55], [base_r, -h * 0.5],
            [base_r, h * 0.5], [journal_r, h * 0.55], [journal_r, h], [0.0, h]]
    geom = {'op': 'revolve', 'profile': prof, 'segments': 36}
    return _component(oid, label, group, [base_r * 2, length, base_r * 2], position, geom, material_key,
                      rotation=rotation, surface_class='mechanical',
                      anchors={'end_a': [0, -h, 0], 'end_b': [0, h, 0]},
                      editable_params={'length': length, 'base_r': base_r, 'journal_r': journal_r})


def gen_coil_spring(oid: str, label: str, group: str, position: list[float], *,
                    radius: float = 0.25, wire: float = 0.04, turns: float = 6.0, height: float = 1.0,
                    rotation: list[float] | None = None, material_key: str = 'steel_machined') -> dict[str, Any]:
    geom = {'op': 'helix', 'radius': radius, 'wire': wire, 'turns': turns, 'height': height, 'segments': 96, 'radial_segments': 10}
    return _component(oid, label, group, [radius * 2 + wire * 2, height, radius * 2 + wire * 2], position, geom, material_key,
                      rotation=rotation, surface_class='mechanical',
                      anchors={'bottom': [0, -height / 2, 0], 'top': [0, height / 2, 0]},
                      editable_params={'radius': radius, 'wire': wire, 'turns': turns, 'height': height})


# ---- Electronic Feature Generators ----
def gen_pcb_board(oid: str, label: str, group: str, position: list[float], *,
                  width: float = 2.4, height: float = 1.6, thickness: float = 0.06,
                  corner_r: float = 0.08, mount_hole_r: float = 0.05,
                  rotation: list[float] | None = None, material_key: str = 'pcb_fr4_dark') -> dict[str, Any]:
    hw, hh = width * 0.5, height * 0.5
    mx, my = hw - 0.14, hh - 0.14
    hole = lambda cx, cy: [[round(cx + math.cos(i / 10 * math.tau) * mount_hole_r, 5),
                            round(cy + math.sin(i / 10 * math.tau) * mount_hole_r, 5)] for i in range(10)]
    geom = {'op': 'extrude', 'profile': [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]],
            'holes': [hole(-mx, -my), hole(mx, -my), hole(mx, my), hole(-mx, my)],
            'depth': thickness, 'corner_radius': corner_r, 'bevel': 0.004, 'bevel_segments': 1}
    return _component(oid, label, group, [width, height, thickness], position, geom, material_key,
                      rotation=rotation, surface_class='electronic',
                      anchors={'front_center': [0, 0, thickness / 2], 'back_center': [0, 0, -thickness / 2]},
                      editable_params={'width': width, 'height': height, 'thickness': thickness})


def gen_heatsink_finned(oid: str, label: str, group: str, position: list[float], *,
                        width: float = 1.2, height: float = 0.45, depth: float = 0.8, fins: int = 8,
                        rotation: list[float] | None = None, material_key: str = 'aluminum_brushed') -> dict[str, Any]:
    fins = max(3, min(14, fins))
    hw, hh = width * 0.5, height * 0.5
    base_y = -hh + height * 0.24
    span = width / fins
    fin_w = span * 0.38
    profile = [[-hw, -hh], [hw, -hh], [hw, base_y]]
    for i in range(fins - 1, -1, -1):
        xr = -hw + i * span + fin_w
        xl = -hw + i * span
        profile.extend([[round(xr, 5), round(base_y, 5)], [round(xr, 5), round(hh, 5)],
                        [round(xl, 5), round(hh, 5)], [round(xl, 5), round(base_y, 5)]])
    geom = {'op': 'extrude', 'profile': profile, 'depth': depth, 'bevel': 0.005, 'bevel_segments': 1}
    return _component(oid, label, group, [width, height, depth], position, geom, material_key,
                      rotation=rotation, surface_class='mechanical',
                      anchors={'thermal_base': [0, -hh, 0]},
                      editable_params={'width': width, 'height': height, 'depth': depth, 'fins': fins})


# ---- Thermal / Aerodynamic Feature Generators ----
def gen_axial_fan_rotor(oid: str, label: str, group: str, position: list[float], *,
                        blade_count: int = 7, root_r: float = 0.16, span: float = 0.42,
                        rotation: list[float] | None = None, material_key: str = 'abs_matte_dark') -> dict[str, Any]:
    geom = {'op': 'blade', 'root_radius': root_r, 'span': span, 'root_chord': span * 0.52,
            'tip_chord': span * 0.38, 'thickness': max(0.015, span * 0.06),
            'root_twist': 40, 'tip_twist': 16, 'sweep': span * 0.18, 'camber': 0.09,
            'segments': 20, 'span_segments': 8, 'fit': 'none'}
    instances = [{'position': [0.0, 0.0, 0.0], 'rotation': [0.0, round(i * 360.0 / blade_count, 3), 0.0], 'scale': [1.0, 1.0, 1.0]}
                 for i in range(blade_count)]
    dia = (root_r + span) * 2
    return _component(oid, label, group, [dia, span * 0.4, dia], position, geom, material_key,
                      rotation=rotation, instances=instances, surface_class='aerodynamic',
                      anchors={'hub_axis': [0, 0, 0]},
                      editable_params={'blade_count': blade_count, 'root_r': root_r, 'span': span})


# ---- Structural / Architectural Feature Generators ----
def gen_perforated_plate(oid: str, label: str, group: str, position: list[float], *,
                         width: float = 2.0, height: float = 1.2, thickness: float = 0.08,
                         nx: int = 5, ny: int = 3, hole_r: float = 0.09,
                         rotation: list[float] | None = None, material_key: str = 'aluminum_anodized_dark') -> dict[str, Any]:
    hw, hh = width * 0.5, height * 0.5
    dx = (width * 0.72) / max(1, nx - 1) if nx > 1 else 0.2
    dy = (height * 0.72) / max(1, ny - 1) if ny > 1 else 0.2
    ox = -(nx - 1) * dx * 0.5
    oy = -(ny - 1) * dy * 0.5
    geom = {'op': 'extrude', 'profile': [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]], 'depth': thickness,
            'corner_radius': min(0.08, min(width, height) * 0.1), 'bevel': 0.008, 'bevel_segments': 2,
            'hole_pattern': {'radius': hole_r, 'segments': 12, 'grid': {'nx': nx, 'ny': ny, 'dx': round(dx, 5), 'dy': round(dy, 5), 'origin': [round(ox, 5), round(oy, 5)]}}}
    return _component(oid, label, group, [width, height, thickness], position, geom, material_key,
                      rotation=rotation, surface_class='hard_surface',
                      anchors={'center': [0, 0, 0]},
                      editable_params={'width': width, 'height': height, 'nx': nx, 'ny': ny, 'hole_r': hole_r})


def gen_ribbed_housing(oid: str, label: str, group: str, position: list[float], *,
                       width: float = 1.8, height: float = 1.4, depth: float = 1.2, wall: float = 0.1,
                       open_face: str = 'z+', rotation: list[float] | None = None,
                       material_key: str = 'aluminum_anodized_dark') -> dict[str, Any]:
    hw, hh = width * 0.5, height * 0.5
    child = {'op': 'extrude', 'profile': [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]], 'depth': depth, 'corner_radius': min(0.12, min(width, height) * 0.12)}
    geom = {'op': 'shell', 'child': child, 'thickness': wall, 'open': open_face}
    return _component(oid, label, group, [width, height, depth], position, geom, material_key,
                      rotation=rotation, surface_class='thin_shell',
                      anchors={'cavity_center': [0, 0, 0]},
                      editable_params={'width': width, 'height': height, 'depth': depth, 'wall': wall, 'open_face': open_face})


# ---- Complex Surface / Organic Feature Generators ----
def gen_bezier_shell(oid: str, label: str, group: str, position: list[float], *,
                     width: float = 2.0, depth: float = 1.6, dome_h: float = 0.45, thickness: float = 0.08,
                     rotation: list[float] | None = None, material_key: str = 'organic_tissue') -> dict[str, Any]:
    cp = []
    for j in range(4):
        v = j / 3.0 - 0.5
        row = []
        for i in range(4):
            u = i / 3.0 - 0.5
            bulge = dome_h * math.cos(u * math.pi) * math.cos(v * math.pi)
            row.append([round(u * width, 5), round(bulge, 5), round(v * depth, 5)])
        cp.append(row)
    geom = {'op': 'bezier', 'control_points': cp, 'segments': 24, 'v_segments': 24, 'thickness': thickness}
    return _component(oid, label, group, [width, max(dome_h, thickness), depth], position, geom, material_key,
                      rotation=rotation, surface_class='organic',
                      anchors={'base': [0, -dome_h * 0.4, 0]},
                      editable_params={'width': width, 'depth': depth, 'dome_h': dome_h, 'thickness': thickness})


def gen_tapered_conduit(oid: str, label: str, group: str, position: list[float], *,
                        path: list[list[float]], r_start: float = 0.22, r_end: float = 0.10,
                        rotation: list[float] | None = None,
                        material_key: str = 'copper_polished') -> dict[str, Any]:
    geom = {'op': 'sweep', 'path': path, 'radius': r_start, 'radius_end': r_end, 'segments': 36, 'radial_segments': 20, 'fit': 'none'}
    xs = [p[0] for p in path]; ys = [p[1] for p in path]; zs = [p[2] for p in path]
    # A widening conduit can extend beyond the starting radius.  Its bounds
    # must include both ends for camera framing and scene inspection.
    diameter = 2 * max(r_start, r_end)
    sz = [max(0.1, max(axis) - min(axis) + diameter) for axis in (xs, ys, zs)]
    return _component(oid, label, group, sz, position, geom, material_key,
                      rotation=rotation, surface_class='flexible',
                      anchors={'inlet': path[0], 'outlet': path[-1]},
                      editable_params={'r_start': r_start, 'r_end': r_end})


def gen_hollow_conduit(oid: str, label: str, group: str, position: list[float], *,
                       path: list[list[float]], radius: float = .3, wall: float = .06,
                       taper: float = 1.0,
                       rotation: list[float] | None = None,
                       material_key: str = 'steel_machined') -> dict[str, Any]:
    """Build a tapered hollow swept component with open bores and annular end faces."""
    radius_end = radius * taper
    if not 2 <= len(path) <= 12 or not 0 < wall < min(radius, radius_end):
        raise ValueError(f'Hollow conduit requires 2..12 points and wall ({wall}) below both radii ({radius} start, {radius_end:.4g} end = radius*taper; taper 1 keeps the radius)')
    def norm(v):
        length = math.sqrt(sum(x*x for x in v))
        if length < 1e-7:
            raise ValueError('Conduit path has duplicate points or a 180-degree reversal')
        return [x/length for x in v]
    def cross(a, b):
        return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
    directions = [norm([b[i]-a[i] for i in range(3)]) for a, b in zip(path, path[1:])]
    lengths = [math.dist(a, b) for a, b in zip(path, path[1:])]
    total_length = sum(lengths)
    tangents = [directions[0]] + [norm([a[i]+b[i] for i in range(3)])
                                  for a, b in zip(directions, directions[1:])] + [directions[-1]]
    vertices, faces, sides = [], [], 16
    previous = None
    distance = 0.0
    for index, (point, tangent) in enumerate(zip(path, tangents)):
        if index:
            distance += lengths[index-1]
        outer_radius = radius + (radius_end-radius)*distance/total_length
        if previous is None:
            reference = min(([1.,0.,0.], [0.,1.,0.], [0.,0.,1.]), key=lambda v: abs(sum(x*y for x,y in zip(v,tangent))))
            normal = norm(cross(reference, tangent))
        else:
            # Project the previous frame into the new normal plane to avoid
            # sudden independent frame rotations along a curved route.
            dot = sum(x*y for x,y in zip(previous, tangent))
            projected = [previous[i]-dot*tangent[i] for i in range(3)]
            if sum(x*x for x in projected) < 1e-10:
                raise ValueError('Conduit bend is too sharp for a stable frame')
            normal = norm(projected)
        binormal = cross(tangent, normal)
        previous = normal
        for r in (outer_radius, outer_radius-wall):
            for j in range(sides):
                angle = 2*math.pi*j/sides
                vertices.append([round(point[k] + r*(math.cos(angle)*normal[k] + math.sin(angle)*binormal[k]), 5)
                                 for k in range(3)])
    def quad(a, b, c, d):
        faces.extend([[a,b,c], [a,c,d]])
    for i in range(len(path)-1):
        base, nxt = i*2*sides, (i+1)*2*sides
        for j in range(sides):
            k = (j+1)%sides
            quad(base+j, base+k, nxt+k, nxt+j)
            quad(base+sides+k, base+sides+j, nxt+sides+j, nxt+sides+k)
    last = (len(path)-1)*2*sides
    for j in range(sides):
        k = (j+1)%sides
        quad(k, j, sides+j, sides+k)
        quad(last+j, last+k, last+sides+k, last+sides+j)
    size = [max(p[i] for p in vertices)-min(p[i] for p in vertices) for i in range(3)]
    return _component(oid, label, group, size, position,
                      {'op': 'mesh', 'vertices': vertices, 'faces': faces, 'fit': 'none'}, material_key,
                      rotation=rotation, surface_class='flexible',
                      anchors={'inlet': path[0], 'outlet': path[-1]},
                      editable_params={'path': path, 'radius': radius, 'taper': taper, 'wall': wall})


GENERATOR_CATALOG = {
    'spur_gear': gen_spur_gear,
    'bearing': gen_bearing,
    'shaft_stepped': gen_shaft_stepped,
    'coil_spring': gen_coil_spring,
    'pcb_board': gen_pcb_board,
    'heatsink_finned': gen_heatsink_finned,
    'axial_fan_rotor': gen_axial_fan_rotor,
    'perforated_plate': gen_perforated_plate,
    'ribbed_housing': gen_ribbed_housing,
    'bezier_shell': gen_bezier_shell,
    'tapered_conduit': gen_tapered_conduit,
    'hollow_conduit': gen_hollow_conduit,
}

# Domain-scoped contextual feature discovery (never dumps every generator into every prompt).
CONTEXTUAL_FEATURES = {
    'mechanical': ('spur_gear', 'bearing', 'shaft_stepped', 'coil_spring', 'ribbed_housing', 'tapered_conduit', 'hollow_conduit', 'axial_fan_rotor'),
    'electronic': ('pcb_board', 'heatsink_finned', 'axial_fan_rotor', 'perforated_plate', 'ribbed_housing'),
    'architectural': ('perforated_plate', 'ribbed_housing', 'bezier_shell', 'shaft_stepped'),
    'organic': ('bezier_shell', 'tapered_conduit', 'hollow_conduit'),
    'scientific': ('bearing', 'shaft_stepped', 'bezier_shell', 'perforated_plate', 'ribbed_housing', 'tapered_conduit'),
    'product': ('ribbed_housing', 'perforated_plate', 'bezier_shell', 'tapered_conduit', 'heatsink_finned'),
}

FEATURE_SIGNATURES = {
    'spur_gear': 'radius,thickness,teeth(6..16),bore,material_key',
    'bearing': 'outer_r,inner_r,width,material_key',
    'shaft_stepped': 'length,base_r,journal_r,material_key',
    'coil_spring': 'radius,wire,turns,height,material_key',
    'pcb_board': 'width,height,thickness,corner_r,mount_hole_r',
    'heatsink_finned': 'width,height,depth,fins(3..14),material_key',
    'axial_fan_rotor': 'blade_count,root_r,span,material_key',
    'perforated_plate': 'width,height,thickness,nx,ny,hole_r,material_key',
    'ribbed_housing': 'width,height,depth,wall,open_face(x+|x-|y+|y-|z+|z-),material_key',
    'bezier_shell': 'width,depth,dome_h,thickness,material_key',
    'tapered_conduit': 'path([[x,y,z],...]),r_start,r_end,material_key',
    'hollow_conduit': 'path([[x,y,z],...],2..12),radius,taper,wall,material_key',
}

# Keywords that require real procedural/feature geometry rather than a single primitive placeholder.
COMPLEX_PART_HINTS = (
    'gpu', 'gráfica', 'turbina', 'turbofán', 'engranaje', 'gear', 'ventilador', 'fan', 'aspa', 'blade',
    'radiador', 'disipador', 'heatsink', 'rodamiento', 'bearing', 'resorte', 'spring', 'pcb', 'placa base',
    'motherboard', 'lente', 'lens', 'bomba', 'pump', 'corazón', 'heart', 'motor', 'pistón', 'válvula',
)


def contextual_geometry_contract(question: str) -> str:
    """Select only the parametric feature generators & reasoning rules relevant to the user's request."""
    from backend.spatial.generation_presets import select_variant
    variant = select_variant(question)
    feats = CONTEXTUAL_FEATURES.get(variant, CONTEXTUAL_FEATURES['product'])
    lines = [f'  {name}({FEATURE_SIGNATURES[name]})' for name in feats]
    return (
        f'\nRAZONAMIENTO GEOMÉTRICO (perfil contextual={variant}): antes de emitir cada pieza decide función, silueta, '
        'estructura interna, anclajes y operadores. Prohibido sustituir piezas complejas (GPU, turbina, ventilador, '
        'engranaje, disipador, PCB, lente, órgano) por un solo cubo/cilindro/esfera.\n'
        'SISTEMA DE COORDENADAS Y ENSAMBLAJE: +Y es ARRIBA, +X es DERECHA, +Z es FRENTE (hacia cámara). '
        '`revolve` gira alrededor de Y (para cuerpos horizontales como turbinas/lentes aplica rotation:[0,0,-90] o [90,0,0], '
        'y deja abiertos los extremos con perfil hueco sin cerrar en r=0). Los bancos en V a lo largo de Z se inclinan en Z '
        '(rotation:[0,0,45] / [0,0,-45]), NO en Y. Todas las piezas deben conectar físicamente (0 piezas flotando).\n'
        'GENERADORES PARAMÉTRICOS DISPONIBLES (en cualquier pieza procedural usa "feature":{"name":"...","params":{...}} '
        'en lugar de "geometry", y el backend expande la receta compilable y sus PBR):\n'
        + '\n'.join(lines)
        + '\nMateriales recomendados (material_key): ' + ', '.join(sorted(MATERIAL_LIBRARY.keys())) + '.'
    )


def expand_feature_generator(raw_obj: dict[str, Any]) -> dict[str, Any]:
    """Expand an AI-authored feature through the bounded Part Factory registry."""
    if not isinstance(raw_obj, dict) or 'feature' not in raw_obj:
        return raw_obj
    from backend.presentation_plan import PlanError
    feat = raw_obj['feature']
    try:
        from backend.spatial.part_factory import compile_feature
        objects, _record = compile_feature(raw_obj)
    except (TypeError, ValueError) as exc:
        raise PlanError(f'feature no válida: {exc}') from exc
    if len(objects) != 1:
        raise PlanError('Este skill produce varios objetos; úsalo directamente en scene.objects y no en geometry_library.')
    out = dict(objects[0])
    # Preserve explicit caller overrides (color, material, pbr, basis, explode, assembly_path) while dropping 'feature'.
    for k in ('color', 'material', 'pbr', 'basis', 'explode', 'assembly_path', 'scale'):
        if k in raw_obj:
            out[k] = raw_obj[k]
    return out


def detect_oversimplified_parts(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Semantic recipe validator: flags complex named components lazily represented as plain primitives."""
    simple_shapes = {'box', 'cylinder', 'sphere', 'cone', 'ellipsoid', 'plane'}
    findings = []
    for o in plan.get('scene', {}).get('objects', []):
        if o.get('shape') not in simple_shapes:
            continue
        if o.get('instances') and len(o['instances']) >= 6:
            continue  # instanced fastener/fin array is acceptable
        label = (o.get('label') or '').lower()
        hit = next((kw for kw in COMPLEX_PART_HINTS if kw in label), None)
        if hit:
            findings.append({
                'object_id': o['id'], 'label': o.get('label', ''), 'shape': o['shape'],
                'matched_hint': hit,
                'reason': f'Componente complejo ({hit}) representado como primitiva simple ({o["shape"]}).',
            })
    return findings
