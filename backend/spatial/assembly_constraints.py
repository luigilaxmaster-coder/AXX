"""Bounded declarative attachment anchors, independent of object category.

This solves declared ideal point contacts. It does not certify collision-free CAD,
manufacturing tolerances, structural strength or a photographic reconstruction.
"""
from __future__ import annotations
import copy
import math
from backend.presentation_plan import PlanError, _closed, _text, _vector, _rotation_matrix


def validate_attachments(raw, ids):
    if not isinstance(raw, list) or len(raw) > 384:
        raise PlanError('constraints: máximo 384 anclajes.')
    clean, names, children = [], set(), set()
    for c in raw:
        _closed(c, ('id', 'kind', 'object_id', 'target_id'), ('self_anchor', 'target_anchor', 'offset'), name='attachment')
        name = _text(c['id'], 'constraint.id', 80)
        if name in names or c['kind'] != 'attach':
            raise PlanError(f'El anclaje {name} requiere un id único y kind=attach.')
        if c['object_id'] in children:
            raise PlanError(f"La pieza {str(c['object_id'])[:20]} ya está anclada y solo admite un anclaje como object_id: quita {name}, o ancla la otra pieza a ella.")
        if c['object_id'] not in ids or c['target_id'] not in ids or c['object_id'] == c['target_id']:
            raise PlanError('Anclaje con referencia inexistente o a sí mismo.')
        names.add(name); children.add(c['object_id'])
        clean.append({k: c[k] for k in ('id', 'kind', 'object_id', 'target_id')})
        for key in ('self_anchor', 'target_anchor', 'offset'):
            clean[-1][key] = _vector(c.get(key, [0, 0, 0]), 'attachment.'+key, -20, 20)
    return clean


def solve_attachments(objects, constraints):
    result = copy.deepcopy(objects)
    objects_by_id = {o['id']: o for o in result}
    edges = {c['object_id']: c for c in constraints}
    visiting, done = set(), set()
    def rotate(obj, anchor):
        r = _rotation_matrix(obj.get('rotation'))
        a = [x*s for x, s in zip(anchor, obj.get('scale', [1, 1, 1]))]
        return [sum(row[j]*a[j] for j in range(3)) for row in r]
    def solve(oid, depth=0):
        if depth > 32 or oid in visiting:
            raise PlanError('Ciclo o profundidad >32 en anclajes de ensamblaje.')
        if oid in done:
            return
        visiting.add(oid)
        c = edges.get(oid)
        if c:
            solve(c['target_id'], depth+1)
            obj, target = objects_by_id[oid], objects_by_id[c['target_id']]
            start, end = rotate(obj, c['self_anchor']), rotate(target, c['target_anchor'])
            obj['position'] = [round(target['position'][i]+end[i]+c['offset'][i]-start[i], 6) for i in range(3)]
        visiting.remove(oid); done.add(oid)
    for oid in edges:
        solve(oid)
    return result


def transform_assembly(scene, op):
    """Apply a declared rigid/uniform transform to selected parts atomically.

    Recipe coordinates remain local. Rotations compose as matrices (Three XYZ),
    not by adding Euler angles. Existing ideal contacts within the group survive.
    """
    _closed(op, ('op', 'object_ids'), ('translation', 'rotation', 'pivot', 'scale'), name='assembly.transform')
    ids = op['object_ids']
    objects = {o['id']: o for o in scene['objects']}
    if not isinstance(ids, list) or not 1 <= len(ids) <= 384 or any(not isinstance(oid, str) or oid not in objects for oid in ids) or len(set(ids)) != len(ids):
        raise PlanError('assembly.transform requiere piezas existentes únicas.')
    delta = _vector(op.get('translation', [0,0,0]), 'translation', -20, 20)
    pivot = _vector(op.get('pivot', [0,0,0]), 'pivot', -20, 20)
    rotation = _rotation_matrix(_vector(op.get('rotation', [0,0,0]), 'rotation', -360, 360))
    scale = op.get('scale', 1)
    if type(scale) not in (int, float) or not math.isfinite(scale) or not .1 <= scale <= 10:
        raise PlanError('assembly.transform.scale requiere .1..10.')
    rotate = lambda p: [sum(rotation[i][j]*p[j] for j in range(3)) for i in range(3)]
    def point(p):
        v = rotate([(p[i]-pivot[i])*scale for i in range(3)])
        return [v[i]+pivot[i]+delta[i] for i in range(3)]
    for oid in ids:
        obj = objects[oid]
        obj['position'] = point(obj['position'])
        previous = _rotation_matrix(obj.get('rotation'))
        m = [[sum(rotation[i][k]*previous[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        y = math.asin(max(-1, min(1, m[0][2])))
        if abs(m[0][2]) < .9999999:
            x, z = math.atan2(-m[1][2], m[2][2]), math.atan2(-m[0][1], m[0][0])
        else:
            x, z = math.atan2(m[2][1], m[1][1]), 0
        obj['rotation'] = [math.degrees(v) for v in (x,y,z)]
        if scale != 1:
            obj['scale'] = [s*scale for s in obj.get('scale', [1,1,1])]
    if 'constraints' in scene:
        kept = []
        for c in scene['constraints']:
            if c['object_id'] in ids:
                if c['target_id'] not in ids:
                    continue  # explicit movement detaches this child from its stationary parent
                c['offset'] = rotate([v*scale for v in c.get('offset', [0,0,0])])
            kept.append(c)
        scene['constraints'] = kept
    for c in scene.get('connections', []):
        if c['object_id'] in ids:
            if c.get('waypoints'):
                c['waypoints'] = [point(p) for p in c['waypoints']]
            for key in ('radius', 'clearance', 'bend_radius'):
                if key in c:
                    c[key] *= scale


def _obb(obj):
    """World-space oriented bounding box: center, 3 orthonormal axes, 3 half-extents."""
    geom = obj.get('geometry') or {}
    if geom.get('fit') == 'none' and geom.get('op') == 'sweep' and geom.get('path'):
        from backend.spatial.connection_routing import local_to_world
        pts = [local_to_world(obj, p) for p in geom['path']]
        rad = float(geom.get('radius', 0.02)) * max(obj.get('scale', [1, 1, 1]))
        lo = [min(p[i] for p in pts) - rad for i in range(3)]
        hi = [max(p[i] for p in pts) + rad for i in range(3)]
        c = [(lo[i] + hi[i]) * 0.5 for i in range(3)]
        half = [(hi[i] - lo[i]) * 0.5 for i in range(3)]
        return {'center': c, 'axes': [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 'half': half,
                'lo': lo, 'hi': hi, 'vol': max(1e-12, 8.0 * half[0] * half[1] * half[2])}
    r = _rotation_matrix(obj.get('rotation'))
    s = obj.get('scale', [1, 1, 1])
    size = obj.get('size', [1, 1, 1])
    half = [abs(size[i] * s[i]) * 0.5 for i in range(3)]
    axes = [[r[row][col] for row in range(3)] for col in range(3)]
    c = obj.get('position', [0, 0, 0])
    aabb_half = [sum(abs(axes[k][i]) * half[k] for k in range(3)) for i in range(3)]
    return {'center': c, 'axes': axes, 'half': half,
            'lo': [c[i] - aabb_half[i] for i in range(3)],
            'hi': [c[i] + aabb_half[i] for i in range(3)],
            'vol': max(1e-12, 8.0 * half[0] * half[1] * half[2])}


def _obb_penetration(a, b):
    """Separating Axis Theorem (15 axes). Returns minimum penetration depth (>0 if overlapping) or <=0 if separated."""
    if any(a['hi'][i] < b['lo'][i] or b['hi'][i] < a['lo'][i] for i in range(3)):
        return -1.0
    t = [b['center'][i] - a['center'][i] for i in range(3)]
    axes = list(a['axes']) + list(b['axes'])
    for ua in a['axes']:
        for ub in b['axes']:
            c = [ua[1]*ub[2] - ua[2]*ub[1], ua[2]*ub[0] - ua[0]*ub[2], ua[0]*ub[1] - ua[1]*ub[0]]
            l = math.hypot(*c)
            if l > 1e-6:
                axes.append([c[0]/l, c[1]/l, c[2]/l])
    min_pen = math.inf
    for axis in axes:
        dist = abs(sum(t[i] * axis[i] for i in range(3)))
        ra = sum(a['half'][k] * abs(sum(a['axes'][k][i] * axis[i] for i in range(3))) for k in range(3))
        rb = sum(b['half'][k] * abs(sum(b['axes'][k][i] * axis[i] for i in range(3))) for k in range(3))
        pen = (ra + rb) - dist
        if pen <= 0.0:
            return pen
        if pen < min_pen:
            min_pen = pen
    return min_pen


def _aabb_gap(a, b):
    gaps = [max(0.0, max(a['lo'][i] - b['hi'][i], b['lo'][i] - a['hi'][i])) for i in range(3)]
    return math.hypot(*gaps)


def _point_in_poly2d(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1):
            inside = not inside
    return inside


def _fits_in_extrude_hole(host, guest, guest_obb):
    """Narrow-phase check: does guest's center & footprint sit inside a declared 2D hole of an extruded host?"""
    geom = host.get('geometry') or {}
    if geom.get('op') != 'extrude' or not geom.get('holes'):
        return False
    prof = geom.get('profile') or []
    if not prof:
        return False
    px = [p[0] for p in prof]; py = [p[1] for p in prof]
    p_cx, p_cy = (min(px) + max(px)) * 0.5, (min(py) + max(py)) * 0.5
    p_w, p_h = max(max(px) - min(px), 1e-6), max(max(py) - min(py), 1e-6)
    size = host.get('size', [1, 1, 1])
    sx, sy = (size[0] / p_w, size[1] / p_h) if geom.get('fit', 'bounds') != 'none' else (1.0, 1.0)
    from backend.spatial.connection_routing import world_to_local
    lc = world_to_local(host, guest_obb['center'])
    # Map host local (x,y) back to profile space
    hx = lc[0] / sx + p_cx if geom.get('fit', 'bounds') != 'none' else lc[0]
    hy = lc[1] / sy + p_cy if geom.get('fit', 'bounds') != 'none' else lc[1]
    for hole in geom['holes']:
        if _point_in_poly2d(hx, hy, hole):
            return True
    return False


def _instanced_aabbs(obj):
    """Return list of world AABBs for an object (one per instance if instanced, else one)."""
    insts = obj.get('instances') or []
    if not insts:
        b = _obb(obj)
        return [{'lo': b['lo'], 'hi': b['hi']}]
    from backend.spatial.connection_routing import local_to_world
    size = obj.get('size', [1, 1, 1])
    out = []
    for inst in insts:
        c = local_to_world(obj, inst.get('position', [0, 0, 0]))
        sc = inst.get('scale', [1, 1, 1])
        os_ = obj.get('scale', [1, 1, 1])
        rad = max(abs(size[i] * sc[i] * os_[i]) * 0.5 for i in range(3))
        out.append({'lo': [c[i] - rad for i in range(3)], 'hi': [c[i] + rad for i in range(3)]})
    return out


def analyze_assembly(scene):
    """Multi-stage deterministic assembly audit:
    1) AABB broad-phase (instance-aware), 2) OBB SAT 15-axis, 3) narrow-phase hole/cutout check,
    4) containment & functional seating classification, 5) contact-graph floating detection, 6) connection endpoints.
    """
    objects = scene.get('objects', [])
    by_id = {o['id']: o for o in objects}
    obbs = {o['id']: _obb(o) for o in objects}
    inst_boxes = {o['id']: _instanced_aabbs(o) for o in objects}
    constraints = scene.get('constraints', [])
    connections = scene.get('connections', [])
    allowed_pairs = set()
    adj = {o['id']: set() for o in objects}
    for c in constraints:
        u, v = c.get('object_id'), c.get('target_id')
        if u in adj and v in adj:
            adj[u].add(v); adj[v].add(u)
            allowed_pairs.add((min(u, v), max(u, v)))
    disconnected_connections = []
    from backend.spatial.connection_routing import local_to_world
    for c in connections:
        cid, oid = c.get('id'), c.get('object_id')
        f_id, t_id = c.get('from', {}).get('object_id'), c.get('to', {}).get('object_id')
        for end_id in (f_id, t_id):
            if oid in adj and end_id in adj:
                adj[oid].add(end_id); adj[end_id].add(oid)
                allowed_pairs.add((min(oid, end_id), max(oid, end_id)))
        if oid in by_id and f_id in by_id and t_id in by_id:
            wire = by_id[oid]
            path = wire.get('geometry', {}).get('path', [])
            if len(path) >= 2:
                w0, w1 = local_to_world(wire, path[0]), local_to_world(wire, path[-1])
                e0 = local_to_world(by_id[f_id], c['from']['anchor'])
                e1 = local_to_world(by_id[t_id], c['to']['anchor'])
                if math.dist(w0, e0) > 1e-4 or math.dist(w1, e1) > 1e-4:
                    disconnected_connections.append({'connection_id': cid, 'object_id': oid,
                                                     'start_gap': round(math.dist(w0, e0), 5),
                                                     'end_gap': round(math.dist(w1, e1), 5)})
    wire_ids = {c.get('object_id') for c in connections}
    ids = [o['id'] for o in objects]
    collisions = []
    classified_overlaps = []
    hollow_ops = {'shell', 'csg', 'section'}
    for i in range(len(ids)):
        oi = by_id[ids[i]]
        bi = obbs[ids[i]]
        for j in range(i + 1, len(ids)):
            oj = by_id[ids[j]]
            bj = obbs[ids[j]]
            if ids[i] not in wire_ids and ids[j] not in wire_ids:
                gap = min(_aabb_gap(a, b) for a in inst_boxes[ids[i]] for b in inst_boxes[ids[j]])
                tol = 0.05 * min(sum(bi['half']), sum(bj['half'])) + 0.03
                if gap <= tol:
                    adj[ids[i]].add(ids[j]); adj[ids[j]].add(ids[i])
            if oi.get('instances') or oj.get('instances'):
                continue
            if oi.get('geometry', {}).get('op') in hollow_ops or oj.get('geometry', {}).get('op') in hollow_ops:
                continue
            if oi.get('material') == 'glass' or oj.get('material') == 'glass':
                continue
            if oi.get('geometry', {}).get('fit') == 'none' or oj.get('geometry', {}).get('fit') == 'none':
                continue
            pen = _obb_penetration(bi, bj)
            if pen <= 0.02:
                continue
            pair = [ids[i], ids[j]]
            key = (min(ids[i], ids[j]), max(ids[i], ids[j]))
            if key in allowed_pairs:
                classified_overlaps.append({'pair': pair, 'penetration': round(pen, 4), 'classification': 'declared_contact'})
                continue
            # Narrow-phase: check if one sits inside an extruded cutout/hole of the other
            if _fits_in_extrude_hole(oi, oj, bj) or _fits_in_extrude_hole(oj, oi, bi):
                classified_overlaps.append({'pair': pair, 'penetration': round(pen, 4), 'classification': 'obb_only_overlap', 'reason': 'inside_extrude_hole'})
                continue
            # Containment check (e.g. enclosure housing smaller solid)
            big, small = (bi, bj) if bi['vol'] >= bj['vol'] else (bj, bi)
            contained = all(small['lo'][k] >= big['lo'][k] - 0.05 and small['hi'][k] <= big['hi'][k] + 0.05 for k in range(3))
            if contained and big['vol'] > 4.0 * small['vol']:
                classified_overlaps.append({'pair': pair, 'penetration': round(pen, 4), 'classification': 'valid_containment'})
                continue
            min_dim = min(min(bi['half']), min(bj['half'])) * 2.0
            if pen <= 0.055 and pen <= 0.65 * max(min_dim, 0.05) and oi.get('group') == oj.get('group'):
                classified_overlaps.append({'pair': pair, 'penetration': round(pen, 4), 'classification': 'surface_seating', 'reason': 'shallow_same_group_mount'})
                continue
            if pen > 0.15 * max(min_dim, 0.05):
                rec = {'pair': pair, 'penetration': round(pen, 4), 'classification': 'real_collision'}
                collisions.append(rec)
                classified_overlaps.append(rec)
    # Connected components for floating/disconnected part detection
    visited, components = set(), []
    for oid in ids:
        if oid in visited:
            continue
        comp, stack = [], [oid]
        visited.add(oid)
        while stack:
            cur = stack.pop(); comp.append(cur)
            for nb in adj[cur]:
                if nb not in visited:
                    visited.add(nb); stack.append(nb)
        components.append(comp)
    components.sort(key=len, reverse=True)
    floating = []
    if len(components) > 1:
        main = set(components[0])
        for comp in components[1:]:
            for oid in comp:
                nearest = min((_aabb_gap(a, b) for m in main for a in inst_boxes[oid] for b in inst_boxes[m]), default=0.0)
                floating.append({'object_id': oid, 'nearest_gap': round(nearest, 4)})
    out_of_bounds = [o['id'] for o in objects if any(not math.isfinite(v) or abs(v) > 20 for v in o.get('position', [0, 0, 0]))
                     or any(not math.isfinite(s) or s <= 0 for s in o.get('scale', [1, 1, 1]))]
    by_class = {}
    for ov in classified_overlaps:
        by_class[ov['classification']] = by_class.get(ov['classification'], 0) + 1
    return {
        'contact_graph_components': len(components),
        'floating_parts': floating,
        'collisions': collisions,
        'classified_overlaps': classified_overlaps,
        'overlap_summary': by_class,
        'disconnected_connections': disconnected_connections,
        'out_of_bounds': out_of_bounds,
        'passed': not floating and not collisions and not disconnected_connections and not out_of_bounds,
    }
