"""Endpoint-bound cable/tube paths with bounded routing around declared envelopes.

This is a conservative rectangular-clearance router, not a solid collision solver
or a hose stress analysis. Endpoints are transformed from actual component poses.
"""
from __future__ import annotations
import copy
import heapq
import math
import re
from backend.presentation_plan import PlanError, UnbuiltConnection, _closed, _vector, _rotation_matrix


def local_to_world(obj, point):
    r = _rotation_matrix(obj.get('rotation'))
    p = [v*s for v, s in zip(point, obj.get('scale', [1, 1, 1]))]
    return [obj['position'][i]+sum(r[i][j]*p[j] for j in range(3)) for i in range(3)]


def world_to_local(obj, point):
    r = _rotation_matrix(obj.get('rotation'))
    p = [point[i]-obj['position'][i] for i in range(3)]
    return [sum(r[j][i]*p[j] for j in range(3))/obj.get('scale', [1, 1, 1])[i] for i in range(3)]


def _blocked(a, b, obstacles):
    """Slab segment test. Touching an expanded boundary is allowed."""
    for lo, hi in obstacles:
        low, high = 0., 1.
        for i in range(3):
            delta = b[i]-a[i]
            if abs(delta) < 1e-10:
                if a[i] <= lo[i]+1e-8 or a[i] >= hi[i]-1e-8:
                    break
            else:
                t1, t2 = (lo[i]-a[i])/delta, (hi[i]-a[i])/delta
                low, high = max(low, min(t1, t2)), min(high, max(t1, t2))
                if low >= high-1e-8:
                    break
        else:
            return True
    return False


def route_segment(start, end, obstacles, bounds=None):
    if bounds is not None:
        lo_b, hi_b = bounds
        for pt in (start, end):
            if any(pt[i] < lo_b[i] - 1e-6 or pt[i] > hi_b[i] + 1e-6 for i in range(3)):
                raise PlanError('Extremo o waypoint de conexión fuera del volumen bounds permitido.')
    if not _blocked(start, end, obstacles):
        return [start, end]
    axes = []
    for i in range(3):
        vals = [start[i], end[i], *[v[i] for bnd in obstacles for v in bnd]]
        if bounds is not None:
            vals = [v for v in vals if bounds[0][i] - 1e-6 <= v <= bounds[1][i] + 1e-6]
            vals.extend([bounds[0][i], bounds[1][i]])
        axes.append(sorted(set(vals)))
    origin = tuple(axes[i].index(start[i]) for i in range(3))
    goal = tuple(axes[i].index(end[i]) for i in range(3))
    position = lambda index: [axes[i][index[i]] for i in range(3)]
    queue, costs, parents = [(0., origin)], {origin: 0.}, {}
    visits = 0
    while queue:
        _, node = heapq.heappop(queue)
        visits += 1
        if visits > 32768:
            raise PlanError('Enrutamiento excede 32768 expansiones; simplifica obstáculos.')
        if node == goal:
            path = [end]
            while node in parents:
                node = parents[node]
                path.append(position(node))
            path.reverse()
            simplified = []
            for p in path:
                while len(simplified) >= 2:
                    a, b = simplified[-2:]
                    ab, bc = [b[i]-a[i] for i in range(3)], [p[i]-b[i] for i in range(3)]
                    if sum((ab[(i+1)%3]*bc[(i+2)%3]-ab[(i+2)%3]*bc[(i+1)%3])**2 for i in range(3)) > 1e-16:
                        break
                    simplified.pop()
                simplified.append(p)
            return simplified
        a = position(node)
        for axis in range(3):
            for delta in (-1, 1):
                neighbor = list(node); neighbor[axis] += delta
                if not 0 <= neighbor[axis] < len(axes[axis]):
                    continue
                neighbor = tuple(neighbor); b = position(neighbor)
                if _blocked(a, b, obstacles):
                    continue
                cost = costs[node]+math.dist(a, b)
                if cost >= costs.get(neighbor, math.inf):
                    continue
                costs[neighbor], parents[neighbor] = cost, node
                heapq.heappush(queue, (cost+math.dist(b, end), neighbor))
    raise PlanError('No existe ruta libre entre los conectores y obstáculos declarados.')


def resolve_connections(raw, objects):
    if not isinstance(raw, list) or len(raw) > 48:
        raise PlanError('connections: máximo 48 rutas.')
    result = copy.deepcopy(objects)
    by_id = {o['id']: o for o in result}
    clean, names, routed = [], set(), set()
    for c in raw:
        _closed(c, ('id', 'object_id', 'from', 'to', 'radius'), ('waypoints', 'avoid', 'clearance', 'bend_radius', 'kind', 'bounds'), name='connection')
        name, oid = c['id'], c['object_id']
        if not isinstance(name, str) or not 1 <= len(name) <= 80 or name in names:
            raise PlanError(f'La conexión {str(name)[:80]} necesita un id propio y único.')
        if not isinstance(oid, str) or oid not in by_id:
            raise UnbuiltConnection(f'La conexión {name} recorre la pieza {str(oid)[:20]}, que no está en objects: añade ese tubo a objects (procedural, op sweep) o quita la conexión.', name, str(oid))
        if oid in routed:
            raise PlanError(f'La pieza {oid} ya lleva otra conexión: crea en objects un tubo distinto para {name}, o quita esa conexión.')
        obj = by_id[oid]
        # The route below replaces this geometry, so a pipe authored as a straight extrusion is as good as a sweep.
        if obj.get('instances') or obj.get('shape') != 'procedural' or obj.get('geometry', {}).get('op') not in ('sweep', 'extrude'):
            raise PlanError(f'La pieza de conexión {oid} debe ser un tubo o cable propio (barrido o extrusión) sin instancias.')
        scale = obj.get('scale', [1, 1, 1])
        if max(scale) - min(scale) > 1e-6:
            raise PlanError('Una conexión circular requiere escala uniforme.')
        names.add(name); routed.add(oid)
        endpoints = []  # an end anchored on the pipe itself is a free end: the anchor is relative to the pipe's own position
        for key in ('from', 'to'):
            ep = c[key]
            _closed(ep, ('object_id', 'anchor'), ('connector_type',), name='connection endpoint')
            if ep['object_id'] not in by_id:
                raise UnbuiltConnection(f"Extremo de conexión inexistente: {name[:80]} → {str(ep['object_id'])[:20]}.", name, str(ep['object_id']))
            anchor = _vector(ep['anchor'], 'connector anchor', -20, 20)
            if 'connector_type' in ep and (not isinstance(ep['connector_type'], str) or not 1 <= len(ep['connector_type']) <= 80):
                raise PlanError('Tipo de conector inválido.')
            endpoints.append(local_to_world(by_id[ep['object_id']], anchor))
        if c['from']['object_id'] == oid == c['to']['object_id']:
            raise PlanError(f'La conexión {name[:80]} debe unir al menos una pieza distinta de {oid}.')
        # fluid_out → fluid_in is a matching pair: the direction is not part of the type.
        types = [re.sub(r'(^|[ _-])(in|out|input|output|inlet|outlet|suction|discharge|entrada|salida|succi[oó]n|descarga)$', '', c[k].get('connector_type', '').strip().lower())
                 for k in ('from', 'to')]
        if all(types) and types[0] != types[1]:
            raise PlanError(f'La conexión {name[:80]} une conectores de tipos distintos: {types[0]} y {types[1]}. Usa el mismo connector_type en ambos extremos.')
        radius, clearance, bend = c['radius'], c.get('clearance', .02), c.get('bend_radius', .1)
        for value, lo, hi in ((radius, .001, 1), (clearance, 0, 2), (bend, .001, 2)):
            if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
                raise PlanError('Radio/holgura de ruta fuera de límites.')
        kind = c.get('kind', 'cable')
        if kind not in ('cable', 'tube', 'signal', 'hose', 'pipe', 'bus', 'hydraulic', 'pneumatic'):
            raise PlanError('Tipo de conexión desconocido.')
        bounds = None
        if 'bounds' in c:
            b = c['bounds']
            if not isinstance(b, list) or len(b) != 2:
                raise PlanError('connection.bounds requiere [min3, max3].')
            lo_b, hi_b = _vector(b[0], 'bounds.min', -20, 20), _vector(b[1], 'bounds.max', -20, 20)
            if any(lo_b[i] >= hi_b[i] for i in range(3)):
                raise PlanError('connection.bounds requiere min < max en los tres ejes.')
            bounds = (lo_b, hi_b)
        avoid = c.get('avoid', [])
        if not isinstance(avoid, list) or len(avoid) > 12 or any(a not in by_id or a == oid for a in avoid):
            raise PlanError('avoid requiere hasta 12 piezas existentes.')
        obstacles = []
        for aid in avoid:
            part = by_id[aid]
            if part.get('instances') or part.get('geometry', {}).get('fit') == 'none':
                raise PlanError('Obstáculos requieren una envolvente size centrada y sin instancias.')
            corners = [local_to_world(part, [part['size'][i]*signs[i]/2 for i in range(3)])
                for signs in ((x,y,z) for x in (-1,1) for y in (-1,1) for z in (-1,1))]
            # Reserve additional space for a rounded corner. This routing volume
            # intentionally overestimates the component's solid geometry.
            margin = radius+clearance+bend
            obstacles.append(([min(p[i] for p in corners)-margin for i in range(3)],
                              [max(p[i] for p in corners)+margin for i in range(3)]))
        points = c.get('waypoints', [])
        if not isinstance(points, list) or len(points) > 16:
            raise PlanError('waypoints: máximo 16 puntos globales.')
        points = [endpoints[0], *[_vector(p, 'waypoint', -20, 20) for p in points], endpoints[1]]
        path = [points[0]]
        for a, b in zip(points, points[1:]):
            if math.dist(a,b) < 1e-8:
                continue
            path.extend(route_segment(a, b, obstacles, bounds=bounds)[1:])
        if len(path) < 2:
            raise PlanError(f"La conexión {name[:80]} empieza y termina en el mismo punto global {[round(v, 3) for v in points[0]]}: separa los anchors de {c['from']['object_id']} y {c['to']['object_id']}, o quita la conexión si las piezas ya se tocan.")
        if len(path) > 64:
            raise PlanError(f'La conexión {name[:80]} supera 64 puntos; usa menos waypoints u obstáculos.')
        local = [world_to_local(obj, p) for p in path]
        if any(abs(v) > 20 for p in local for v in p):
            raise PlanError('La ruta requiere coordenadas locales fuera de límites.')
        eff_bend = bend
        for a, b, d in zip(path, path[1:], path[2:]):
            u, v = [b[i]-a[i] for i in range(3)], [d[i]-b[i] for i in range(3)]
            la, lb = math.sqrt(sum(x*x for x in u)), math.sqrt(sum(x*x for x in v))
            if min(la, lb) > 1e-8:
                ang = math.acos(max(-1.0, min(1.0, sum(x*y for x, y in zip(u, v)) / (la*lb))))
                if 1e-5 < ang < math.pi - 1e-5:
                    eff_bend = min(eff_bend, 0.48 * min(la, lb) / math.tan(ang / 2.0))
        eff_bend = max(0.001, eff_bend)
        inv_s = 1.0 / min(scale)
        obj['geometry'] = {'op': 'sweep', 'path': local, 'radius': radius * inv_s,
            'segments': min(96, max(24, len(path)*8)), 'radial_segments': 12,
            'fit': 'none', 'corner_radius': eff_bend * inv_s}
        clean.append({**copy.deepcopy(c), 'kind': kind, 'clearance': clearance, 'bend_radius': bend})
    return clean, result
