"""AXX Magic Pen V8 — industrial modeling primitives (local, 0 inference tokens).

Concrete techniques implemented here (see docs in build/magic-pen-vie/v8-upstream-techniques.json):
- Filleted polygon outlines (round_poly) so every extruded panel has real corner arcs, not sharp boxes.
- Slab/lathe builders that compute exact bounding sizes including bevel growth, for any panel plane.
- Frame transforms (rotation-matrix composition in three.js XYZ Euler convention) so a part built once
  in a local frame can be mounted on any surface/axis without re-authoring coordinates.
- Industrial finishes (anodized, brushed, braided, pcb, abs, painted, knurl) as procedural PBR maps.
- Instanced micro-detail fields: slotted screws, SMD arrays, headers, segmented RGB rings, braided cables.
"""
from __future__ import annotations

import colorsys
import math
from typing import Any, Iterable, Sequence

Vec = Sequence[float]


def R(v: float, n: int = 4) -> float:
    return round(float(v), n)


# ---------------------------------------------------------------- materials
V8_MATERIALS: dict[str, dict[str, Any]] = {
    'anodized_black': {'material': 'metal_anodized', 'color': '#17191e', 'pbr': {'roughness': .40, 'metalness': .86, 'finish': 'anodized'}},
    'anodized_graphite': {'material': 'metal_anodized', 'color': '#2b2f37', 'pbr': {'roughness': .36, 'metalness': .88, 'finish': 'anodized'}},
    'anodized_silver': {'material': 'metal_anodized', 'color': '#b9bfc8', 'pbr': {'roughness': .32, 'metalness': .92, 'finish': 'anodized'}},
    'brushed_aluminum': {'material': 'metal_brushed', 'color': '#c4c9d0', 'pbr': {'finish': 'brushed'}},
    'brushed_dark': {'material': 'metal_brushed', 'color': '#4a4f58', 'pbr': {'finish': 'brushed'}},
    'steel_black': {'material': 'paint', 'color': '#121418', 'pbr': {'roughness': .46, 'metalness': .55, 'clearcoat': .25, 'finish': 'painted'}},
    'steel_white': {'material': 'paint', 'color': '#e8ebef', 'pbr': {'roughness': .42, 'metalness': .50, 'clearcoat': .30, 'finish': 'painted'}},
    'machined_steel': {'material': 'metal_polished', 'color': '#a8aeb6', 'pbr': {'roughness': .30, 'metalness': 1}},
    'nickel': {'material': 'metal_polished', 'color': '#b7bac0', 'pbr': {'roughness': .20, 'metalness': 1}},
    'copper': {'material': 'metal_polished', 'color': '#c46f38', 'pbr': {'roughness': .22, 'metalness': 1}},
    'gold': {'material': 'metal_polished', 'color': '#d6a83c', 'pbr': {'roughness': .18, 'metalness': 1}},
    'abs_matte': {'material': 'plastic', 'color': '#14161a', 'pbr': {'roughness': .64, 'metalness': 0, 'finish': 'abs_matte'}},
    'abs_satin': {'material': 'plastic', 'color': '#1d2026', 'pbr': {'roughness': .38, 'metalness': 0, 'finish': 'abs_satin'}},
    'abs_white': {'material': 'plastic', 'color': '#e4e7ea', 'pbr': {'roughness': .45, 'metalness': 0, 'finish': 'abs_satin'}},
    'pcb_black': {'material': 'plastic', 'color': '#0d1014', 'pbr': {'roughness': .46, 'metalness': 0, 'clearcoat': .3, 'finish': 'pcb'}},
    'pcb_trace': {'material': 'plastic', 'color': '#252f2b', 'pbr': {'roughness': .55, 'metalness': .1}},
    'silicon': {'material': 'ceramic', 'color': '#262b36', 'pbr': {'roughness': .22, 'metalness': .25, 'finish': 'silicon'}},
    'ic_black': {'material': 'plastic', 'color': '#0a0b0d', 'pbr': {'roughness': .52, 'metalness': 0}},
    'ferrite': {'material': 'ceramic', 'color': '#2d2f33', 'pbr': {'roughness': .4, 'metalness': .35}},
    'mlcc_tan': {'material': 'ceramic', 'color': '#9a7a45', 'pbr': {'roughness': .5, 'metalness': 0}},
    'rubber': {'material': 'rubber', 'color': '#101114', 'pbr': {'roughness': .86, 'metalness': 0}},
    'braid_black': {'material': 'fabric', 'color': '#1a1b1f', 'pbr': {'roughness': .92, 'metalness': 0, 'finish': 'braided'}},
    'braid_white': {'material': 'fabric', 'color': '#dfe2e6', 'pbr': {'roughness': .92, 'metalness': 0, 'finish': 'braided'}},
    'glass_clear': {'material': 'glass', 'color': '#e1ebf3', 'pbr': {'transmission': .9, 'roughness': .03, 'ior': 1.52, 'opacity': .20}},
    'glass_smoked': {'material': 'glass', 'color': '#222831', 'pbr': {'transmission': .6, 'roughness': .05, 'ior': 1.52, 'opacity': .42}},
    'frit_black': {'material': 'paint', 'color': '#07080a', 'pbr': {'roughness': .35, 'metalness': 0.1}},
    'diffuser': {'material': 'glass', 'color': '#eef3f8', 'pbr': {'transmission': .55, 'roughness': .28, 'ior': 1.45, 'opacity': .34}},
    'wood': {'material': 'wood', 'color': '#a97142', 'pbr': {'roughness': .58, 'metalness': 0, 'finish': 'wood'}},
    'ceramic': {'material': 'ceramic', 'color': '#e8e2d8', 'pbr': {'roughness': .32, 'metalness': 0, 'clearcoat': .25, 'finish': 'ceramic'}},
    'organic': {'material': 'ceramic', 'color': '#efe9df', 'pbr': {'roughness': .38, 'metalness': 0, 'clearcoat': .18, 'finish': 'organic'}},
    'rgb': {'material': 'emissive', 'color': '#ffffff', 'pbr': {'emissive_intensity': 1.75, 'roughness': .25}},
}


# ---------------------------------------------------------------- outlines
def circle(cx: float, cy: float, r: float, n: int = 24, hole: bool = False) -> list[list[float]]:
    pts = [[R(cx + r * math.cos(2 * math.pi * i / n)), R(cy + r * math.sin(2 * math.pi * i / n))] for i in range(n)]
    return pts[::-1] if hole else pts


def rect(w: float, h: float, cx: float = 0.0, cy: float = 0.0, hole: bool = False) -> list[list[float]]:
    pts = [[R(cx - w / 2), R(cy - h / 2)], [R(cx + w / 2), R(cy - h / 2)], [R(cx + w / 2), R(cy + h / 2)], [R(cx - w / 2), R(cy + h / 2)]]
    return pts[::-1] if hole else pts


def round_poly(pts: Sequence[Vec], radius: float, seg: int = 4, hole: bool = False) -> list[list[float]]:
    """Fillet every corner of a polygon with an arc (same construction as the JS roundContour)."""
    n = len(pts)
    out: list[list[float]] = []
    for i in range(n):
        p, a, b = pts[i], pts[(i - 1) % n], pts[(i + 1) % n]
        u = (a[0] - p[0], a[1] - p[1])
        v = (b[0] - p[0], b[1] - p[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-9 or lv < 1e-9:
            out.append([R(p[0]), R(p[1])])
            continue
        cu, cv = (u[0] / lu, u[1] / lu), (v[0] / lv, v[1] / lv)
        ang = math.acos(max(-1.0, min(1.0, cu[0] * cv[0] + cu[1] * cv[1])))
        if ang > math.pi - 1e-3 or ang < 1e-3:
            out.append([R(p[0]), R(p[1])])
            continue
        r = min(radius, 0.45 * min(lu, lv) * math.tan(ang / 2))
        t = r / math.tan(ang / 2)
        s = (p[0] + cu[0] * t, p[1] + cu[1] * t)
        e = (p[0] + cv[0] * t, p[1] + cv[1] * t)
        bis = (cu[0] + cv[0], cu[1] + cv[1])
        lb = math.hypot(*bis)
        d = r / math.sin(ang / 2)
        c = (p[0] + bis[0] / lb * d, p[1] + bis[1] / lb * d)
        a0 = math.atan2(s[1] - c[1], s[0] - c[0])
        da = math.atan2(e[1] - c[1], e[0] - c[0]) - a0
        while da > math.pi:
            da -= 2 * math.pi
        while da < -math.pi:
            da += 2 * math.pi
        for k in range(seg + 1):
            f = a0 + da * k / seg
            out.append([R(c[0] + r * math.cos(f)), R(c[1] + r * math.sin(f))])
    return out[::-1] if hole else out


def rrect(w: float, h: float, r: float, seg: int = 4, cx: float = 0.0, cy: float = 0.0, hole: bool = False) -> list[list[float]]:
    return round_poly(rect(w, h, cx, cy), min(r, 0.45 * min(w, h)), seg, hole)


def slot(cx: float, cy: float, length: float, width: float, angle: float = 0.0, n: int = 4, hole: bool = True) -> list[list[float]]:
    """Stadium-shaped slot (ventilation slit) of overall `length` x `width`, rotated by `angle` degrees."""
    r = width / 2
    half = max(0.0, length / 2 - r)
    pts: list[tuple[float, float]] = []
    for k in range(n + 1):
        f = -math.pi / 2 + math.pi * k / n
        pts.append((half + r * math.cos(f), r * math.sin(f)))
    for k in range(n + 1):
        f = math.pi / 2 + math.pi * k / n
        pts.append((-half + r * math.cos(f), r * math.sin(f)))
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    out = [[R(cx + x * ca - y * sa), R(cy + x * sa + y * ca)] for x, y in pts]
    return out[::-1] if hole else out


def hexagon(cx: float, cy: float, r: float, hole: bool = False, rot: float = 0.0) -> list[list[float]]:
    pts = [[R(cx + r * math.cos(math.radians(rot + 60 * i))), R(cy + r * math.sin(math.radians(rot + 60 * i)))] for i in range(6)]
    return pts[::-1] if hole else pts


def cross_hole(size: float, arm: float) -> list[list[float]]:
    s, a = size / 2, arm / 2
    pts = [[a, a], [s, a], [s, -a], [a, -a], [a, -s], [-a, -s], [-a, -a], [-s, -a], [-s, a], [-a, a], [-a, s], [a, s]]
    return [[R(x), R(y)] for x, y in pts][::-1]


def bbox(pts: Iterable[Vec]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def hsv_hex(h: float, s: float = 1.0, v: float = 1.0) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return '#%02x%02x%02x' % (int(r * 255), int(g * 255), int(b * 255))


def gradient_color(i: int, n: int, scheme: str) -> str:
    if scheme == 'rainbow':
        return hsv_hex(i / max(1, n))
    if scheme == 'cyan_magenta':
        return hsv_hex(0.5 + 0.33 * (0.5 - 0.5 * math.cos(2 * math.pi * i / max(1, n))))
    if scheme.startswith('#') and len(scheme) == 7:
        return scheme
    return hsv_hex(i / max(1, n))


# ---------------------------------------------------------------- 3x3 frame math (three.js XYZ Euler)
def _rx(a: float):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [[1, 0, 0], [0, c, -s], [0, s, c]]


def _ry(a: float):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def _rz(a: float):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]]


def _mm(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _mv(A, v):
    return [sum(A[i][k] * v[k] for k in range(3)) for i in range(3)]


def euler_matrix(rot_deg: Vec):
    return _mm(_mm(_rx(rot_deg[0]), _ry(rot_deg[1])), _rz(rot_deg[2]))


def matrix_euler(M) -> list[float]:
    m13 = max(-1.0, min(1.0, M[0][2]))
    y = math.asin(m13)
    if abs(m13) < 0.9999999:
        x = math.atan2(-M[1][2], M[2][2])
        z = math.atan2(-M[0][1], M[0][0])
    else:
        x = math.atan2(M[2][1], M[1][1])
        z = 0.0
    return [R(math.degrees(x), 3), R(math.degrees(y), 3), R(math.degrees(z), 3)]


AXIS_ROT = {'z+': (0, 0, 0), 'z-': (0, 180, 0), 'x+': (0, 90, 0), 'x-': (0, -90, 0), 'y+': (-90, 0, 0), 'y-': (90, 0, 0)}


class Frame:
    """Rigid transform: world = origin + M * local. Built once, applied to any local-space component."""

    def __init__(self, origin: Vec = (0, 0, 0), rot_deg: Vec = (0, 0, 0), roll: float = 0.0):
        self.origin = [float(v) for v in origin]
        self.M = _mm(euler_matrix(rot_deg), _rz(roll))

    @classmethod
    def for_axis(cls, axis: str, origin: Vec = (0, 0, 0), roll: float = 0.0) -> 'Frame':
        return cls(origin, AXIS_ROT[axis], roll)

    def point(self, v: Vec) -> list[float]:
        w = _mv(self.M, v)
        return [R(self.origin[i] + w[i]) for i in range(3)]

    def vector(self, v: Vec) -> list[float]:
        return [R(x) for x in _mv(self.M, v)]

    def apply(self, o: dict[str, Any]) -> dict[str, Any]:
        n = dict(o)
        n['position'] = self.point(o['position'])
        n['rotation'] = matrix_euler(_mm(self.M, euler_matrix(o.get('rotation', (0, 0, 0)))))
        if 'explode' in o:
            n['explode'] = self.vector(o['explode'])
        return n


class Ids:
    def __init__(self, start: int = 1):
        self.n = start

    def next(self) -> str:
        v = self.n
        self.n += 1
        if v > 999:
            raise ValueError('object id space (o1..o999) exhausted')
        return f'o{v}'


class Part(dict):
    """Result of a component builder: objects + simulation channels + anchors + metadata."""

    def __init__(self, group: str):
        super().__init__(objects=[], channels=[], anchors={}, meta={}, group=group)

    def merge(self, other: dict[str, Any], frame: Frame | None = None) -> None:
        objs = other['objects']
        self['objects'].extend(frame.apply(o) for o in objs) if frame else self['objects'].extend(objs)
        self['channels'].extend(other.get('channels', []))
        for k, v in other.get('anchors', {}).items():
            self['anchors'][k] = frame.point(v) if frame and isinstance(v, (list, tuple)) and len(v) == 3 and not isinstance(v[0], (list, dict)) else v
        for k, v in other.get('meta', {}).items():
            if isinstance(v, list):
                self['meta'].setdefault(k, []).extend(v)
            else:
                self['meta'][k] = v


# ---------------------------------------------------------------- geometry recipes
def g_extrude(outline, depth, holes=None, bevel=0.0, bevel_segments=3, hole_pattern=None, fit=None, corner_radius=None) -> dict[str, Any]:
    if len(outline) > 64:
        raise ValueError(f'outline has {len(outline)} points (max 64)')
    g: dict[str, Any] = {'op': 'extrude', 'profile': outline, 'depth': R(depth, 5)}
    if holes:
        g['holes'] = holes
    if bevel > 0:
        g['bevel'] = R(bevel, 5)
        g['bevel_segments'] = bevel_segments
    if hole_pattern:
        g['hole_pattern'] = hole_pattern
    if corner_radius:
        g['corner_radius'] = R(corner_radius, 5)
    if fit:
        g['fit'] = fit
    return g


def g_revolve(profile, segments=32, angle=360, fit=None) -> dict[str, Any]:
    g: dict[str, Any] = {'op': 'revolve', 'profile': [[R(a, 5), R(b, 5)] for a, b in profile], 'segments': segments}
    if angle != 360:
        g['angle'] = angle
    if fit:
        g['fit'] = fit
    return g


def g_sweep(path, radius, segments=40, radial=10, radius_end=None, corner_radius=None) -> dict[str, Any]:
    g: dict[str, Any] = {'op': 'sweep', 'path': [[R(c, 5) for c in p] for p in path], 'radius': R(radius, 5),
                         'segments': segments, 'radial_segments': radial, 'caps': True, 'fit': 'none'}
    if radius_end:
        g['radius_end'] = R(radius_end, 5)
    if corner_radius:
        g['corner_radius'] = R(corner_radius, 5)
    return g


def inst(pos: Vec, rot: Vec = (0, 0, 0), scale: Vec = (1, 1, 1), color: str | None = None) -> dict[str, Any]:
    d = {'position': [R(v) for v in pos], 'rotation': [R(v, 2) for v in rot], 'scale': [R(v, 3) for v in scale]}
    if color:
        d['color'] = color
    return d


# ---------------------------------------------------------------- object builders
def make_obj(ids: Ids, label: str, group: str, geometry: dict[str, Any] | None, size: Vec, pos: Vec, *,
             rot: Vec | None = None, mat: str = 'anodized_black', color: str | None = None,
             pbr: dict[str, Any] | None = None, instances: list[dict[str, Any]] | None = None,
             explode: Vec | None = None, basis: str = 'documented') -> dict[str, Any]:
    m = V8_MATERIALS[mat]
    pb = dict(m['pbr'])
    if pbr:
        pb.update(pbr)
    if instances is not None and len(instances) > 128:
        raise ValueError(f'{label}: {len(instances)} instances (max 128 per object)')
    o: dict[str, Any] = {
        'id': ids.next(), 'label': label[:80], 'shape': 'procedural',
        'size': [max(.01, R(s)) for s in size], 'position': [R(p) for p in pos],
        'rotation': [R(r, 2) for r in (rot or (0, 0, 0))], 'color': color or m['color'],
        'material': m['material'], 'group': group[:80], 'basis': basis,
    }
    if pb:
        o['pbr'] = pb
    if geometry is not None:
        o['geometry'] = geometry
    if instances:
        o['instances'] = instances
    if explode is not None:
        o['explode'] = [R(v, 3) for v in explode]
    return o


_PLANE_ROT = {'xy': (0, 0, 0), 'xz': (90, 0, 0), 'yz': (0, -90, 0)}


def slab(ids: Ids, label: str, group: str, outline, thickness: float, center: Vec, *, plane: str = 'xy',
         holes=None, bevel: float = 0.0, bevel_segments: int = 3, hole_pattern=None, mat: str = 'anodized_black',
         color: str | None = None, pbr=None, instances=None, explode=None, extra_rot: Vec | None = None,
         basis: str = 'documented') -> dict[str, Any]:
    """Extruded panel. `plane` is the panel plane; thickness runs along its normal.
    xy -> normal +Z (profile x->X, y->Y); xz -> normal +Y (x->X, y->Z); yz -> normal +X (x->Z, y->Y)."""
    x0, x1, y0, y1 = bbox(outline)
    w, h = x1 - x0, y1 - y0
    bt = min(bevel, thickness / 3) if bevel > 0 else 0.0
    geom = g_extrude(outline, thickness, holes, bevel, bevel_segments, hole_pattern)
    size = [w + 2 * bevel, h + 2 * bevel, thickness + 2 * bt]
    rot = _PLANE_ROT[plane]
    if extra_rot:
        rot = matrix_euler(_mm(euler_matrix(rot), euler_matrix(extra_rot)))
    return make_obj(ids, label, group, geom, size, center, rot=rot, mat=mat, color=color, pbr=pbr,
                    instances=instances, explode=explode, basis=basis)


def block(ids: Ids, label: str, group: str, w: float, h: float, d: float, center: Vec, *, radius: float = 0.0,
          bevel: float = 0.0, mat: str = 'ic_black', color: str | None = None, pbr=None, instances=None,
          explode=None, plane: str = 'xy', basis: str = 'documented', rot: Vec | None = None) -> dict[str, Any]:
    """Filleted box: w (x) x h (y) x d (z) before rotation."""
    outline = rrect(w, h, radius, 3) if radius > 0 else rect(w, h)
    return slab(ids, label, group, outline, d, center, plane='xy', bevel=bevel, mat=mat, color=color, pbr=pbr,
                instances=instances, explode=explode, extra_rot=rot, basis=basis)


def lathe(ids: Ids, label: str, group: str, profile, center: Vec, *, axis: str = 'y', segments: int = 32,
          mat: str = 'anodized_black', color: str | None = None, pbr=None, instances=None, explode=None,
          angle: float = 360, fit: str | None = None, size: Vec | None = None, basis: str = 'documented') -> dict[str, Any]:
    """Solid of revolution. profile = [(radius, y), ...] around local Y; `axis` re-orients Y to x/y/z."""
    xs = [p[0] for p in profile]
    ys = [p[1] for p in profile]
    rmax, h = max(xs), max(ys) - min(ys)
    sz = size or [2 * rmax, h, 2 * rmax]
    rot = {'y': (0, 0, 0), 'z': (90, 0, 0), 'x': (0, 0, -90)}[axis]
    return make_obj(ids, label, group, g_revolve(profile, segments, angle, fit), sz, center, rot=rot, mat=mat,
                    color=color, pbr=pbr, instances=instances, explode=explode, basis=basis)


def chamfer_profile(r: float, h: float, c: float, inner: float = 0.0) -> list[list[float]]:
    """Cylinder/ring half-section with chamfered outer edges (radius r, height h, chamfer c)."""
    c = min(c, r * .5, h * .45)
    return [[inner, -h / 2], [r - c, -h / 2], [r, -h / 2 + c], [r, h / 2 - c], [r - c, h / 2], [inner, h / 2]]


# ---------------------------------------------------------------- micro-detail synthesis
def chunks(seq: Sequence[Any], n: int = 128) -> list[list[Any]]:
    return [list(seq[i:i + n]) for i in range(0, len(seq), n)]


def screw_field(ids: Ids, group: str, positions: Sequence[Vec], *, radius: float = 0.03, mat: str = 'machined_steel',
                z: float = 0.0, depth: float = 0.014, explode: Vec | None = None) -> list[dict[str, Any]]:
    """Cross-recess screws on a plane with normal +Z (positions are x,y). Head = filleted disc with a real cross
    recess through it, over a dark seat disc so the recess reads in macro views."""
    out: list[dict[str, Any]] = []
    for part in chunks(list(positions), 128):
        seat = slab(ids, f'{group} asiento tornillo', group, circle(0, 0, radius * 1.12, 14),
                    depth * .55, (0, 0, 0), bevel=depth * .12, mat='ic_black',
                    instances=[inst((p[0], p[1], z + depth * .15)) for p in part], explode=explode)
        head = slab(ids, f'{group} cabeza tornillo cruz', group, circle(0, 0, radius, 14),
                    depth, (0, 0, 0), holes=[cross_hole(radius * 1.35, radius * .34)], bevel=radius * .10,
                    mat=mat, instances=[inst((p[0], p[1], z + depth * .45)) for p in part], explode=explode)
        out.extend([seat, head])
    return out


def smd_field(ids: Ids, group: str, label: str, positions: Sequence[Vec], *, size: Vec, mat: str,
              z: float, terminals: bool = True, term_mat: str = 'nickel', angle_default: float = 0.0,
              explode: Vec | None = None) -> list[dict[str, Any]]:
    """Chip components (resistor / MLCC / inductor). positions = (x, y[, angle]) on a +Z facing plane.
    Body + two end terminations, all instanced (zero extra inference)."""
    l, w, h = size
    out: list[dict[str, Any]] = []
    for part in chunks(list(positions), 64 if terminals else 128):
        body = block(ids, f'{label} (cuerpo)', group, l * .8, w, h, (0, 0, 0), radius=min(l, w) * .12, bevel=min(l, w, h) * .06,
                     mat=mat, explode=explode,
                     instances=[inst((p[0], p[1], z + h / 2), (0, 0, p[2] if len(p) > 2 else angle_default)) for p in part])
        out.append(body)
        if terminals:
            ti: list[dict[str, Any]] = []
            for p in part:
                a = math.radians(p[2] if len(p) > 2 else angle_default)
                for s in (-1, 1):
                    off = s * l * .4
                    ti.append(inst((p[0] + off * math.cos(a), p[1] + off * math.sin(a), z + h / 2), (0, 0, p[2] if len(p) > 2 else angle_default)))
            term = block(ids, f'{label} (terminales)', group, l * .22, w * 1.02, h * 1.04, (0, 0, 0), bevel=min(l, w, h) * .05,
                         mat=term_mat, instances=ti, explode=explode)
            out.append(term)
    return out


def pin_header(ids: Ids, group: str, label: str, cols: int, rows: int, pitch: float, center: Vec, *,
               z: float, height: float = 0.1, explode: Vec | None = None) -> list[dict[str, Any]]:
    """Through-hole pin header: black housing with filleted body + gold square pins (instanced)."""
    w, h = cols * pitch, rows * pitch
    housing = block(ids, f'{label} (carcasa)', group, w + pitch * .3, h + pitch * .3, height * .55,
                    (center[0], center[1], z + height * .275), radius=pitch * .15, bevel=pitch * .05, mat='abs_matte', explode=explode)
    pins = []
    for c in range(cols):
        for r in range(rows):
            pins.append(inst(((c - (cols - 1) / 2) * pitch, (r - (rows - 1) / 2) * pitch, 0)))
    pin = block(ids, f'{label} (pines)', group, pitch * .24, pitch * .24, height, (center[0], center[1], z + height / 2),
                mat='gold', instances=pins, explode=explode)
    return [housing, pin]


def rgb_ring(ids: Ids, label: str, group: str, r_in: float, r_out: float, height: float, center: Vec, *,
             segments: int = 24, scheme: str = 'rainbow', intensity: float = 1.7, fill: float = 0.82,
             axis: str = 'z', explode: Vec | None = None) -> dict[str, Any]:
    """Segmented LED ring: `segments` arc-shaped emitters with a per-segment hue gradient (instanced)."""
    arc = 360.0 / segments * fill
    prof = [[r_in, -height / 2], [r_out, -height / 2], [r_out, height / 2], [r_in, height / 2]]
    instances = [inst((0, 0, 0), (0, i * 360.0 / segments, 0), color=gradient_color(i, segments, scheme)) for i in range(segments)]
    rot = {'y': (0, 0, 0), 'z': (90, 0, 0), 'x': (0, 0, -90)}[axis]
    return make_obj(ids, label, group, g_revolve(prof, 8, arc, fit='none'), [r_out * 2, height, r_out * 2], center, rot=rot,
                    mat='rgb', pbr={'emissive_intensity': intensity}, instances=instances, explode=explode)


def rgb_bar(ids: Ids, label: str, group: str, length: float, width: float, depth: float, center: Vec, *,
            segments: int = 12, scheme: str = 'rainbow', axis_dir: str = 'x', intensity: float = 1.8,
            plane: str = 'xy', explode: Vec | None = None) -> dict[str, Any]:
    pitch = length / segments
    seg_len = pitch * .84
    insts = []
    for i in range(segments):
        off = (i - (segments - 1) / 2) * pitch
        pos = (off, 0, 0) if axis_dir == 'x' else (0, off, 0)
        insts.append(inst(pos, color=gradient_color(i, segments, scheme)))
    outline = rrect(seg_len if axis_dir == 'x' else width, width if axis_dir == 'x' else seg_len, width * .3, 2)
    return slab(ids, label, group, outline, depth, center, plane=plane, mat='rgb', pbr={'emissive_intensity': intensity},
                instances=insts, explode=explode)


def braided_cable(ids: Ids, label: str, group: str, path: Sequence[Vec], radius: float, *, mat: str = 'braid_black',
                  strands: int = 1, spacing: float = 0.0, explode: Vec | None = None) -> list[dict[str, Any]]:
    """Sleeved cable following a smooth path (sweep with rounded corners). Multi-strand = parallel offset sweeps.
    Path points are WORLD/FRAME coordinates; the object pivots at path[0] (fit none)."""
    out = []
    p0 = path[0]
    local = [[p[0] - p0[0], p[1] - p0[1], p[2] - p0[2]] for p in path]
    for s in range(strands):
        off = (s - (strands - 1) / 2) * spacing
        lp = [[p[0], p[1] + off, p[2]] for p in local]
        lp[0] = [lp[0][0], lp[0][1], lp[0][2]]
        seg_lens = [math.dist(lp[i], lp[i + 1]) for i in range(len(lp) - 1)]
        min_seg = min(seg_lens) if seg_lens else 0.0
        cr = min(0.28, radius * 6, min_seg * 0.32) if min_seg > 0.02 else None
        geom = g_sweep(lp, radius, segments=min(64, max(16, len(path) * 10)), radial=10, corner_radius=cr)
        xs = [p[0] for p in lp]; ys = [p[1] for p in lp]; zs = [p[2] for p in lp]
        size = [max(.05, max(xs) - min(xs) + radius * 2), max(.05, max(ys) - min(ys) + radius * 2), max(.05, max(zs) - min(zs) + radius * 2)]
        out.append(make_obj(ids, f'{label}' + (f' #{s + 1}' if strands > 1 else ''), group, geom, size, p0, mat=mat, explode=explode))
    return out


def hex_grid_holes(cx: float, cy: float, cols: int, rows: int, r: float, pitch_x: float, pitch_y: float, limit: int = 12) -> list[list[list[float]]]:
    """Honeycomb-like staggered hexagon perforations as explicit hole contours (limit = validator maximum 12)."""
    holes = []
    for j in range(rows):
        for i in range(cols):
            x = cx + (i - (cols - 1) / 2) * pitch_x + (pitch_x / 2 if j % 2 else 0)
            y = cy + (j - (rows - 1) / 2) * pitch_y
            holes.append(hexagon(x, y, r, hole=True, rot=30))
    return holes[:limit]


def grid_pattern(nx: int, ny: int, dx: float, dy: float, origin: Vec, radius: float, segments: int = 12) -> dict[str, Any]:
    return {'radius': R(radius, 5), 'segments': segments,
            'grid': {'nx': nx, 'ny': ny, 'dx': R(dx, 5), 'dy': R(dy, 5), 'origin': [R(origin[0], 5), R(origin[1], 5)]}}
