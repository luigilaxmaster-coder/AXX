"""AXX Magic Pen V7 — Deterministic Math & Geometry Audit Gate (0 AI Tokens).

Runs BEFORE any paid multimodal visual audit to catch mathematically verifiable defects:
- Fan/rotor blade tips exceeding frame/shroud bore radius (protrusion),
- Internal components escaping chassis/enclosure interior bounds,
- Glass/panel coplanarity violations,
- Floating/disconnected parts,
- Primitive placeholders for complex components.
"""
from __future__ import annotations

from collections import defaultdict, deque
import copy
from typing import Any

from backend.spatial.assembly_constraints import analyze_assembly
from backend.spatial.geometry_intelligence import detect_oversimplified_parts


def inspect_mesh_topology(geometry: dict[str, Any]) -> dict[str, int]:
    """Count indexed edge defects; this does not test intersections or coincident seams."""
    edges: dict[tuple[int, int], list[int]] = defaultdict(list)
    seen_faces: set[tuple[int, int, int]] = set()
    duplicates = 0
    for face in geometry['faces']:
        key = tuple(sorted(face))
        if key in seen_faces:
            duplicates += 1
        seen_faces.add(key)
        for a, b in zip(face, face[1:] + face[:1]):
            edges[(min(a, b), max(a, b))].append(1 if a < b else -1)
    return {'boundary_edges': sum(len(v) == 1 for v in edges.values()),
            'nonmanifold_edges': sum(len(v) > 2 for v in edges.values()),
            'inconsistent_edges': sum(len(v) == 2 and v[0] == v[1] for v in edges.values()),
            'duplicate_faces': duplicates}


def orient_mesh_faces(geometry: dict[str, Any]) -> dict[str, Any]:
    """Make adjacent indexed faces consistent without claiming an outward direction."""
    if not isinstance(geometry, dict) or geometry.get('op') != 'mesh':
        raise ValueError('La reparación requiere una malla indexada.')
    faces = geometry.get('faces')
    if not isinstance(faces, list) or not 1 <= len(faces) <= 1024 or any(
            not isinstance(f, list) or len(f) != 3 or
            any(type(i) is not int or i < 0 for i in f) or len(set(f)) != 3 for f in faces):
        raise ValueError('Caras triangulares inválidas.')
    topology = inspect_mesh_topology(geometry)
    if topology['nonmanifold_edges'] or topology['duplicate_faces']:
        raise ValueError('No se orienta automáticamente una malla no manifold o con caras duplicadas.')
    edges = defaultdict(list)
    for index, face in enumerate(faces):
        for a, b in zip(face, face[1:] + face[:1]):
            edges[(min(a, b), max(a, b))].append((index, 1 if a < b else -1))
    graph = [[] for _ in faces]
    for incidence in edges.values():
        if len(incidence) == 2:
            (a, sa), (b, sb) = incidence
            flip = sa == sb
            graph[a].append((b, flip)); graph[b].append((a, flip))
    flips = {}
    for root in range(len(faces)):
        if root in flips:
            continue
        flips[root] = False
        queue = deque([root])
        while queue:
            current = queue.popleft()
            for neighbor, must_differ in graph[current]:
                required = flips[current] ^ must_differ
                if neighbor in flips and flips[neighbor] != required:
                    raise ValueError('La malla no admite una orientación consistente.')
                if neighbor not in flips:
                    flips[neighbor] = required
                    queue.append(neighbor)
    result = copy.deepcopy(geometry)
    result['faces'] = [[f[0], f[2], f[1]] if flips[i] else list(f) for i, f in enumerate(faces)]
    return result


def check_closed_mesh_orientation(geometry: dict[str, Any]) -> dict[str, Any]:
    """Evaluate signed volume outward orientation ONLY for closed, manifold, consistently oriented meshes.

    Open surfaces, non-manifold meshes, or meshes without finite vertex coordinates return NOT_SUPPORTED
    instead of fabricating an orientation verdict.
    """
    if not isinstance(geometry, dict) or geometry.get('op') != 'mesh':
        return {'status': 'NOT_SUPPORTED', 'reason': 'Geometry is not an indexed mesh'}
    vertices = geometry.get('vertices')
    faces = geometry.get('faces')
    if (not isinstance(vertices, list) or not isinstance(faces, list) or not vertices or not faces
            or any(not isinstance(v, list) or len(v) != 3 or any(type(c) not in (int, float) for c in v) for v in vertices)):
        return {'status': 'NOT_SUPPORTED', 'reason': 'Missing valid 3D vertices or triangular faces'}
    topo = inspect_mesh_topology(geometry)
    if topo['boundary_edges'] > 0:
        return {'status': 'NOT_SUPPORTED', 'reason': 'Open mesh surface; outward orientation applies only to closed solids', 'topology': topo}
    if topo['nonmanifold_edges'] > 0 or topo['duplicate_faces'] > 0 or topo['inconsistent_edges'] > 0:
        return {'status': 'NOT_SUPPORTED', 'reason': 'Non-manifold or inconsistently oriented mesh', 'topology': topo}
    signed_vol6 = 0.0
    degenerate = 0
    for f in faces:
        if max(f) >= len(vertices):
            return {'status': 'NOT_SUPPORTED', 'reason': 'Face index out of bounds'}
        ax, ay, az = vertices[f[0]]
        bx, by, bz = vertices[f[1]]
        cx, cy, cz = vertices[f[2]]
        # 6 * signed tetrahedron volume = dot(a, cross(b, c))
        cpx = by * cz - bz * cy
        cpy = bz * cx - bx * cz
        cpz = bx * cy - by * cx
        signed_vol6 += ax * cpx + ay * cpy + az * cpz
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx - ax, cy - ay, cz - az
        area2 = ((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2) ** 0.5
        if area2 < 1e-12:
            degenerate += 1
    volume = signed_vol6 / 6.0
    if abs(volume) < 1e-12:
        return {'status': 'NOT_SUPPORTED', 'reason': 'Degenerate zero-volume mesh', 'signed_volume': volume, 'degenerate_faces': degenerate}
    return {
        'status': 'OUTWARD' if volume > 0 else 'INVERTED',
        'outward': volume > 0,
        'signed_volume': round(volume, 8),
        'degenerate_faces': degenerate,
        'topology': topo,
    }


def run_deterministic_gate(
    plan: dict[str, Any],
    *,
    fan_envelopes: list[dict[str, Any]] | None = None,
    interior_bounds: dict[str, list[float]] | None = None,
    glass_plane_z: float | None = None,
    required_groups: list[str] | None = None,
    min_industrial_finishes: int = 0,
    min_instance_total: int = 0,
) -> dict[str, Any]:
    scene = plan.get('scene') or {}
    objs = scene.get('objects') or []
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Rotor sweep containment check (blades MUST stay strictly inside bore/aperture)
    for idx, env in enumerate(fan_envelopes or []):
        tip = float(env.get('blade_tip_r', 0.0))
        bore = float(env.get('aperture_r') or env.get('bore_r') or 0.0)
        if bore > 0 and tip >= bore:
            blockers.append({
                'kind': 'rotor_protrusion',
                'index': idx,
                'blade_tip_r': tip,
                'bore_r': bore,
                'reason': f'Aspas del rotor #{idx + 1} (r={tip:.4f}) atraviesan el marco/apertura (r={bore:.4f}).',
            })

    # 2. Also scan raw blade recipes in the scene against their declared size
    for o in objs:
        g = o.get('geometry') or {}
        if g.get('op') == 'blade':
            tip = float(g.get('root_radius', 0)) + float(g.get('span', 0))
            max_r = max(float(o['size'][0]), float(o['size'][2])) * 0.52
            if tip > max_r + 0.05:
                warnings.append({
                    'kind': 'blade_exceeds_declared_size',
                    'object_id': o['id'],
                    'reason': f"{o['id']} ({o.get('label')}): tip_r={tip:.3f} > declared half-size {max_r:.3f}",
                })

    # 3. Enclosure interior containment check (ignoring chassis/feet/glass themselves)
    if interior_bounds and 'min' in interior_bounds and 'max' in interior_bounds:
        bmin, bmax = interior_bounds['min'], interior_bounds['max']
        tol = 0.25
        for o in objs:
            grp = (o.get('group') or '').lower()
            lbl = (o.get('label') or '').lower()
            if any(k in grp or k in lbl for k in ('gabinete', 'chasis', 'patas', 'cristal', 'panel', 'bracket')):
                continue
            px, py, pz = o.get('position', [0, 0, 0])
            if (px < bmin[0] - tol or px > bmax[0] + tol
                    or py < bmin[1] - tol or py > bmax[1] + tol
                    or pz < bmin[2] - tol or pz > bmax[2] + tol):
                blockers.append({
                    'kind': 'out_of_enclosure_bounds',
                    'object_id': o['id'],
                    'label': o.get('label'),
                    'position': [px, py, pz],
                    'reason': f"Pieza interna {o['id']} ({o.get('label')}) fuera del volumen interior del gabinete.",
                })

    # 4. Glass coplanarity check
    if glass_plane_z is not None:
        for o in objs:
            if o.get('material') == 'glass':
                gz = float(o.get('position', [0, 0, 0])[2])
                if abs(gz - glass_plane_z) > 0.12:
                    blockers.append({
                        'kind': 'glass_misaligned',
                        'object_id': o['id'],
                        'reason': f"Cristal {o['id']} en z={gz:.3f} desalineado respecto al plano del marco z={glass_plane_z:.3f}.",
                    })

    # 5. Required subsystem groups presence
    present_groups = {(o.get('group') or '').lower() for o in objs}
    for req in (required_groups or []):
        if not any(req.lower() in g for g in present_groups):
            blockers.append({
                'kind': 'missing_required_group',
                'group': req,
                'reason': f"Subsistema obligatorio ausente: '{req}'.",
            })

    # 6. Floating parts & oversimplified parts
    asm = analyze_assembly(scene)
    floating = asm.get('floating_parts', [])
    if floating:
        warnings.append({
            'kind': 'floating_parts',
            'count': len(floating),
            'object_ids': floating[:10],
            'reason': f'{len(floating)} piezas sin contacto AABB directo detectadas.',
        })
    oversimplified = detect_oversimplified_parts(plan)
    for ov in oversimplified:
        blockers.append({'kind': 'oversimplified_part', **ov})

    mesh_topology = []
    for obj in objs:
        geometry = obj.get('geometry') or {}
        if geometry.get('op') != 'mesh':
            continue
        if not isinstance(geometry.get('faces'), list) or any(
                not isinstance(face, list) or len(face) != 3 or
                any(type(index) is not int or index < 0 for index in face)
                for face in geometry['faces']):
            warnings.append({'kind': 'mesh_topology_unavailable', 'object_id': obj.get('id'),
                             'reason': 'La malla no tiene caras triangulares indexadas válidas.'})
            continue
        inspection = {'object_id': obj['id'], **inspect_mesh_topology(geometry)}
        mesh_topology.append(inspection)
        if any(inspection[k] for k in ('boundary_edges', 'nonmanifold_edges', 'inconsistent_edges', 'duplicate_faces')):
            warnings.append({'kind': 'mesh_topology', **inspection,
                             'reason': 'Topología indexada requiere revisión; bordes abiertos pueden ser intencionales.'})

    procedural_count = sum(1 for o in objs if o.get('shape') == 'procedural')
    finishes = {(o.get('pbr') or {}).get('finish') for o in objs if (o.get('pbr') or {}).get('finish')}
    total_instances = sum(len(o.get('instances') or []) for o in objs)
    beveled_count = sum(1 for o in objs if ((o.get('geometry') or {}).get('bevel') or 0) > 0)
    microdetail_count = sum(
        1 for o in objs
        if any(k in (o.get('label') or '').lower() for k in ('tornillo', 'mlcc', 'bobina', 'mosfet', 'condensador', 'aletas', 'pines', 'manguera', 'mazo'))
    )
    if min_industrial_finishes and len(finishes) < min_industrial_finishes:
        blockers.append({
            'kind': 'insufficient_industrial_finishes',
            'found': sorted(finishes),
            'required': min_industrial_finishes,
            'reason': f'Acabados PBR industriales insuficientes ({len(finishes)} < {min_industrial_finishes}).',
        })
    if min_instance_total and total_instances < min_instance_total:
        warnings.append({
            'kind': 'low_instance_density',
            'total_instances': total_instances,
            'target': min_instance_total,
            'reason': f'Densidad de microdetalle instanciado baja ({total_instances} < {min_instance_total}).',
        })

    return {
        'passed': len(blockers) == 0,
        'blockers': blockers,
        'warnings': warnings,
        'mesh_topology': mesh_topology,
        'total_objects': len(objs),
        'procedural_objects': procedural_count,
        'procedural_ratio': round(procedural_count / max(1, len(objs)), 3),
        'industrial_finishes': sorted(finishes),
        'total_instances': total_instances,
        'beveled_objects': beveled_count,
        'microdetail_objects': microdetail_count,
        'floating_parts_count': len(floating),
        'oversimplified_count': len(oversimplified),
        'ai_tokens_used': 0,
    }
