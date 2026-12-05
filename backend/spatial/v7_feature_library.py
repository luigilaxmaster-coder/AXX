"""AXX Magic Pen V7 — Professional Hybrid Feature Library & Automatic Detail Synthesis.

AI acts as Chief Engineer (choosing architecture, dimensions, mounts, palette, and
component specs). This local deterministic engine synthesizes industrial-grade
procedural + instanced geometry with exact clearances, anchors, and PBR finishes
at ZERO inference token cost.
"""
from __future__ import annotations

import math
from typing import Any

from backend.spatial.geometry_intelligence import MATERIAL_LIBRARY


def _circle_pts(cx: float, cy: float, r: float, n: int = 24, reverse: bool = False) -> list[list[float]]:
    pts = [
        [round(cx + r * math.cos(i / n * math.tau), 5), round(cy + r * math.sin(i / n * math.tau), 5)]
        for i in range(n)
    ]
    return list(reversed(pts)) if reverse else pts


def _rect_pts(w: float, h: float, cx: float = 0.0, cy: float = 0.0) -> list[list[float]]:
    hw, hh = w * 0.5, h * 0.5
    return [
        [round(cx - hw, 5), round(cy - hh, 5)],
        [round(cx + hw, 5), round(cy - hh, 5)],
        [round(cx + hw, 5), round(cy + hh, 5)],
        [round(cx - hw, 5), round(cy + hh, 5)],
    ]


def _mat(key: str, *, color: str | None = None, pbr_override: dict[str, Any] | None = None) -> tuple[str, str, dict[str, Any]]:
    preset = MATERIAL_LIBRARY.get(key)
    if preset:
        c = color or preset['color']
        p = {**preset['pbr'], **(pbr_override or {})}
        return preset['material'], c, p
    return 'metal_brushed', color or '#9aa6b4', dict(pbr_override or {})


def _obj(
    oid: int, label: str, group: str, size: list[float], pos: list[float],
    geometry: dict[str, Any] | None = None, *, shape: str = 'procedural',
    rot: list[float] | None = None, mat_key: str = 'aluminum_brushed',
    color: str | None = None, pbr: dict[str, Any] | None = None,
    instances: list[dict[str, Any]] | None = None, basis: str = 'documented',
) -> dict[str, Any]:
    mat, col, pbr_clean = _mat(mat_key, color=color, pbr_override=pbr)
    o: dict[str, Any] = {
        'id': f'o{oid}',
        'label': label[:80],
        'shape': shape,
        'size': [max(0.01, round(float(v), 5)) for v in size],
        'position': [round(float(v), 5) for v in pos],
        'rotation': [round(float(v), 3) for v in (rot or [0.0, 0.0, 0.0])],
        'color': col,
        'material': mat,
        'group': group[:80],
        'basis': basis,
    }
    if pbr_clean:
        o['pbr'] = pbr_clean
    if shape == 'procedural' and geometry is not None:
        o['geometry'] = geometry
    if instances:
        o['instances'] = instances
    return o


def _axis_rotation(axis: str) -> list[float]:
    """Rotation aligning a local +Z extrude / +Y blade rotor to the requested world normal axis."""
    # For extrude (local Z depth)
    return {
        'z+': [0.0, 0.0, 0.0],
        'z-': [0.0, 180.0, 0.0],
        'x+': [0.0, 90.0, 0.0],
        'x-': [0.0, -90.0, 0.0],
        'y+': [-90.0, 0.0, 0.0],
        'y-': [90.0, 0.0, 0.0],
    }.get(axis, [0.0, 0.0, 0.0])


def _blade_rotation(axis: str) -> list[float]:
    """Rotation aligning a local +Y blade/revolve rotor axis to the requested world normal axis."""
    return {
        'y+': [0.0, 0.0, 0.0],
        'y-': [180.0, 0.0, 0.0],
        'z+': [90.0, 0.0, 0.0],
        'z-': [-90.0, 0.0, 0.0],
        'x+': [0.0, 0.0, -90.0],
        'x-': [0.0, 0.0, 90.0],
    }.get(axis, [90.0, 0.0, 0.0])


# =============================================================================
# 1. INDUSTRIAL AXIAL FAN ASSEMBLY (mathematically guaranteed blade clearance!)
# =============================================================================
def build_fan_assembly(
    oid: int, center: list[float], *, diameter: float = 1.0, thickness: float = 0.22,
    axis: str = 'z+', blade_count: int = 9, group: str = 'Ventilador',
    frame_mat: str = 'aluminum_anodized_dark', blade_mat: str = 'abs_matte_dark',
    rgb_color: str | None = '#00e5ff', include_frame: bool = True,
) -> dict[str, Any]:
    """Build a complete axial fan: chamfered bored frame, 4 mount holes & screws,
    stator hub, 4 rear struts, twisted 3D blades strictly inside bore_r, optional RGB halo."""
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []

    bore_r = diameter * 0.455
    clearance = max(0.018, diameter * 0.025)
    hub_r = bore_r * 0.34
    blade_root_r = hub_r * 0.92
    blade_span = max(0.05, bore_r - clearance - blade_root_r)
    blade_tip_r = blade_root_r + blade_span  # Strictly < bore_r!

    ext_rot = _axis_rotation(axis)
    rot_rot = _blade_rotation(axis)
    # Normal vector for front/rear offsets
    nvec = {'z+': (0, 0, 1), 'z-': (0, 0, -1), 'x+': (1, 0, 0), 'x-': (-1, 0, 0), 'y+': (0, 1, 0), 'y-': (0, -1, 0)}.get(axis, (0, 0, 1))
    off = lambda d: [cx + nvec[0] * d, cy + nvec[1] * d, cz + nvec[2] * d]

    if include_frame:
        m_off = diameter * 0.415
        m_r = diameter * 0.036
        holes = [
            _circle_pts(0, 0, bore_r, 32, reverse=True),
            _circle_pts(-m_off, -m_off, m_r, 12, reverse=True),
            _circle_pts(m_off, -m_off, m_r, 12, reverse=True),
            _circle_pts(m_off, m_off, m_r, 12, reverse=True),
            _circle_pts(-m_off, m_off, m_r, 12, reverse=True),
        ]
        frame_geom = {
            'op': 'extrude', 'profile': _rect_pts(diameter, diameter), 'holes': holes,
            'depth': thickness, 'corner_radius': diameter * 0.08, 'bevel': thickness * 0.07,
            'bevel_segments': 3, 'segments': 24,
        }
        objs.append(_obj(oid, f'{group} Marco', group, [diameter, diameter, thickness], center,
                         frame_geom, rot=ext_rot, mat_key=frame_mat))
        oid += 1

        # 4 corner mounting screws (recessed flush on front face)
        screw_geom = {'op': 'revolve', 'profile': [[0.0, -0.02], [m_r * 1.45, -0.02], [m_r * 1.45, 0.02], [0.0, 0.02]], 'segments': 16}
        screw_inst = [
            {'position': [sx, sy, 0.0], 'rotation': [90.0, 0.0, 0.0], 'scale': [1, 1, 1]}
            for sx in (-m_off, m_off) for sy in (-m_off, m_off)
        ]
        objs.append(_obj(oid, f'{group} Tornillos', group, [m_r * 2.9, 0.04, m_r * 2.9], off(thickness * 0.46),
                         screw_geom, rot=ext_rot, mat_key='steel_machined', instances=screw_inst))
        oid += 1

    # Central stator motor hub
    hub_h = thickness * 0.72
    hub_geom = {
        'op': 'revolve',
        'profile': [[0.0, -hub_h * 0.5], [hub_r, -hub_h * 0.5], [hub_r, hub_h * 0.35],
                    [hub_r * 0.86, hub_h * 0.5], [0.0, hub_h * 0.5]],
        'segments': 32,
    }
    objs.append(_obj(oid, f'{group} Motor Central', group, [hub_r * 2, hub_h, hub_r * 2], center,
                     hub_geom, rot=rot_rot, mat_key='aluminum_brushed'))
    oid += 1

    # 4 rear radial stator struts connecting hub to outer frame (zero floating parts!)
    strut_len = bore_r - hub_r * 0.85
    strut_w = diameter * 0.032
    strut_t = thickness * 0.16
    strut_geom = {
        'op': 'extrude', 'profile': [[hub_r * 0.8, -strut_w * 0.5], [bore_r + 0.01, -strut_w * 0.5],
                                     [bore_r + 0.01, strut_w * 0.5], [hub_r * 0.8, strut_w * 0.5]],
        'depth': strut_t, 'bevel': 0.004, 'bevel_segments': 1, 'fit': 'none',
    }
    strut_inst = [{'position': [0, 0, 0], 'rotation': [0, 0, i * 90.0 + 45.0], 'scale': [1, 1, 1]} for i in range(4)]
    objs.append(_obj(oid, f'{group} Soportes Estator', group, [bore_r * 2, bore_r * 2, strut_t], off(-thickness * 0.36),
                     strut_geom, rot=ext_rot, mat_key=frame_mat, instances=strut_inst))
    oid += 1

    # Twisted 3D aerodynamic blades strictly inside bore_r - clearance
    blade_geom = {
        'op': 'blade', 'root_radius': round(blade_root_r, 5), 'span': round(blade_span, 5),
        'root_chord': round(thickness * 0.72, 5), 'tip_chord': round(thickness * 0.58, 5),
        'thickness': round(max(0.012, thickness * 0.09), 5),
        'root_twist': 38, 'tip_twist': 18, 'sweep': round(blade_span * 0.16, 5), 'camber': 0.08,
        'segments': 16, 'span_segments': 6, 'fit': 'none',
    }
    blade_inst = [
        {'position': [0, 0, 0], 'rotation': [0, round(i * 360.0 / blade_count, 3), 0], 'scale': [1, 1, 1]}
        for i in range(blade_count)
    ]
    rotor_oid = f'o{oid}'
    objs.append(_obj(oid, f'{group} Rotor ({blade_count} aspas)', group,
                     [blade_tip_r * 2, thickness * 0.76, blade_tip_r * 2], off(thickness * 0.04),
                     blade_geom, rot=rot_rot, mat_key=blade_mat, instances=blade_inst))
    # Renderer applies `rotate` about the object's LOCAL axes; the blade rotor revolves around local Y.
    spin_axis = 'y'
    channels.append({'kind': 'rotate', 'object_id': rotor_oid, 'axis': spin_axis, 'speed': 4.5, 'phase': 0.0})
    oid += 1

    # Optional recessed RGB diffuser halo ring (flush with front bezel)
    if rgb_color:
        r_in, r_out = bore_r * 0.99, min(diameter * 0.485, bore_r + diameter * 0.032)
        ring_h = thickness * 0.12
        ring_geom = {
            'op': 'revolve',
            'profile': [[r_in, -ring_h * 0.5], [r_out, -ring_h * 0.5], [r_out, ring_h * 0.5],
                        [r_in, ring_h * 0.5], [r_in, -ring_h * 0.5]],
            'segments': 36, 'fit': 'none',
        }
        objs.append(_obj(oid, f'{group} Anillo RGB', group, [r_out * 2, ring_h, r_out * 2], off(thickness * 0.43),
                         ring_geom, rot=rot_rot, mat_key='emissive_led', color=rgb_color,
                         pbr={'emissive_intensity': 1.8, 'roughness': 0.25}))
        oid += 1

    return {
        'next_oid': oid,
        'objects': objs,
        'channels': channels,
        'envelope': {
            'diameter': diameter, 'thickness': thickness, 'bore_r': round(bore_r, 5),
            'blade_tip_r': round(blade_tip_r, 5), 'clearance': round(bore_r - blade_tip_r, 5),
            'blade_within_bore': blade_tip_r < bore_r,
        },
        'anchors': {'center': list(center), 'front': off(thickness * 0.5), 'rear': off(-thickness * 0.5)},
    }


# =============================================================================
# 2. INDUSTRIAL HEATPIPE HEATSINK ASSEMBLY
# =============================================================================
def build_heatsink_assembly(
    oid: int, center: list[float], *, width: float = 1.6, height: float = 1.4, depth: float = 1.0,
    fin_count: int = 24, heatpipes: int = 4, group: str = 'Disipador',
    fin_mat: str = 'aluminum_brushed', top_mat: str = 'aluminum_anodized_dark',
) -> dict[str, Any]:
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    base_h = max(0.08, height * 0.12)
    base_y = cy - height * 0.5 + base_h * 0.5

    # Copper thermal coldplate base
    base_geom = {'op': 'extrude', 'profile': _rect_pts(width * 0.62, base_h), 'depth': depth * 0.62,
                 'corner_radius': 0.03, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Base Térmica Cobre', group, [width * 0.62, base_h, depth * 0.62],
                     [cx, base_y, cz], base_geom, mat_key='copper_polished'))
    oid += 1

    # High-density instanced aluminum fin stack (horizontal fins stacked along Y)
    stack_bot = cy - height * 0.5 + base_h + 0.06
    stack_top = cy + height * 0.5 - 0.05
    stack_h = max(0.2, stack_top - stack_bot)
    fin_t = min(0.025, (stack_h / fin_count) * 0.42)
    fin_geom = {'op': 'extrude', 'profile': _rect_pts(width, fin_t), 'depth': depth,
                'corner_radius': 0.01, 'bevel': 0.002, 'bevel_segments': 1}
    fin_inst = [
        {'position': [0.0, round((i / max(1, fin_count - 1) - 0.5) * stack_h, 5), 0.0], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}
        for i in range(fin_count)
    ]
    objs.append(_obj(oid, f'{group} Bloque de {fin_count} Aletas', group, [width, fin_t, depth],
                     [cx, (stack_bot + stack_top) * 0.5, cz], fin_geom, mat_key=fin_mat, instances=fin_inst))
    oid += 1

    # Curved copper U-bend heatpipes piercing base and fin stack
    pipe_r = max(0.026, min(width, depth) * 0.032)
    for idx in range(heatpipes):
        frac = (idx / max(1, heatpipes - 1) - 0.5) if heatpipes > 1 else 0.0
        pz = cz + frac * depth * 0.64
        hx = width * 0.34
        path = [
            [-hx, stack_top - cy + 0.03, pz - cz],
            [-hx, base_y - cy + 0.06, pz - cz],
            [-hx * 0.55, base_y - cy, pz - cz],
            [hx * 0.55, base_y - cy, pz - cz],
            [hx, base_y - cy + 0.06, pz - cz],
            [hx, stack_top - cy + 0.03, pz - cz],
        ]
        p_geom = {'op': 'sweep', 'path': path, 'radius': pipe_r, 'segments': 28, 'radial_segments': 12, 'caps': True, 'fit': 'none'}
        objs.append(_obj(oid, f'{group} Heatpipe Cobre #{idx + 1}', group, [width * 0.8, height, pipe_r * 2.5],
                         [cx, cy, cz], p_geom, mat_key='copper_polished'))
        oid += 1

    # Anodized top cover plate
    cap_h = 0.045
    cap_geom = {'op': 'extrude', 'profile': _rect_pts(width * 1.01, cap_h), 'depth': depth * 1.01,
                'corner_radius': 0.02, 'bevel': 0.008, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Tapa Superior', group, [width * 1.01, cap_h, depth * 1.01],
                     [cx, stack_top + cap_h * 0.5, cz], cap_geom, mat_key=top_mat))
    oid += 1

    return {
        'next_oid': oid, 'objects': objs, 'channels': [],
        'anchors': {'thermal_base': [cx, cy - height * 0.5, cz], 'top': [cx, cy + height * 0.5, cz]},
    }


# =============================================================================
# 3. LIQUID-COOLING RADIATOR ASSEMBLY (240mm / 360mm + G1/4 fittings + fans)
# =============================================================================
def build_radiator_assembly(
    oid: int, center: list[float], *, length: float = 3.2, thickness: float = 0.28, depth: float = 1.08,
    fan_count: int = 3, with_fans: bool = True, fan_rgb: str | None = '#00e5ff',
    group: str = 'Radiador 360mm', mat_key: str = 'aluminum_anodized_dark',
) -> dict[str, Any]:
    """Horizontal radiator along X, width along Z, thickness along Y, optional fans mounted on -Y."""
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []
    tank_w = 0.24
    core_len = max(0.6, length - tank_w * 2)

    # Left & Right end tanks
    tank_geom = {'op': 'extrude', 'profile': _rect_pts(tank_w, thickness), 'depth': depth,
                 'corner_radius': 0.03, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Tanque Entrada/Salida', group, [tank_w, thickness, depth],
                     [cx + length * 0.5 - tank_w * 0.5, cy, cz], tank_geom, mat_key=mat_key))
    oid += 1
    objs.append(_obj(oid, f'{group} Tanque Retorno', group, [tank_w, thickness, depth],
                     [cx - length * 0.5 + tank_w * 0.5, cy, cz], tank_geom, mat_key=mat_key))
    oid += 1

    # Front & Rear side mounting rails
    rail_t = 0.055
    rail_geom = {'op': 'extrude', 'profile': _rect_pts(core_len, thickness), 'depth': rail_t,
                 'bevel': 0.008, 'bevel_segments': 2}
    for sgn, lbl in ((1, 'Frontal'), (-1, 'Trasero')):
        objs.append(_obj(oid, f'{group} Riel {lbl}', group, [core_len, thickness, rail_t],
                         [cx, cy, cz + sgn * (depth * 0.5 - rail_t * 0.5)], rail_geom, mat_key=mat_key))
        oid += 1

    # Dense instanced aluminum fin core
    fin_n = 34
    fin_w = min(0.022, (core_len / fin_n) * 0.45)
    fin_geom = {'op': 'extrude', 'profile': _rect_pts(fin_w, thickness * 0.86), 'depth': depth - rail_t * 2.1}
    fin_inst = [
        {'position': [round((i / (fin_n - 1) - 0.5) * (core_len - 0.06), 5), 0.0, 0.0], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}
        for i in range(fin_n)
    ]
    objs.append(_obj(oid, f'{group} Núcleo de Aletas ({fin_n})', group, [fin_w, thickness * 0.86, depth - rail_t * 2.1],
                     [cx, cy, cz], fin_geom, mat_key='aluminum_brushed', instances=fin_inst))
    oid += 1

    # 2 machined G1/4 fittings pointing downward (-Y) on +X end tank
    port_x = cx + length * 0.5 - tank_w * 0.5
    port_y = cy - thickness * 0.5 - 0.07
    port_in = [port_x, port_y, cz + depth * 0.22]
    port_out = [port_x, port_y, cz - depth * 0.22]
    fit_geom = {'op': 'revolve', 'profile': [[0.04, -0.07], [0.085, -0.07], [0.085, 0.07], [0.04, 0.07], [0.04, -0.07]], 'segments': 20}
    for p, lbl in ((port_in, 'Racor G1/4 Entrada'), (port_out, 'Racor G1/4 Salida')):
        objs.append(_obj(oid, f'{group} {lbl}', group, [0.17, 0.14, 0.17], p, fit_geom, mat_key='steel_machined'))
        oid += 1

    # Optional mounted axial fans along -Y face of radiator
    fan_dia = min(depth * 0.94, core_len / max(1, fan_count) * 0.96)
    fan_t = 0.20
    if with_fans and fan_count > 0:
        for i in range(fan_count):
            fx = cx + (i - (fan_count - 1) * 0.5) * (core_len / fan_count)
            fy = cy - thickness * 0.5 - fan_t * 0.5 - 0.005
            f_res = build_fan_assembly(oid, [fx, fy, cz], diameter=fan_dia, thickness=fan_t, axis='y-',
                                       blade_count=9, group=f'{group} Fan {i + 1}', rgb_color=fan_rgb)
            oid = f_res['next_oid']
            objs.extend(f_res['objects'])
            channels.extend(f_res['channels'])

    return {
        'next_oid': oid, 'objects': objs, 'channels': channels,
        'anchors': {'inlet_port': port_in, 'outlet_port': port_out, 'top': [cx, cy + thickness * 0.5, cz]},
    }


# =============================================================================
# 4. INDUSTRIAL TRIPLE-FAN GPU ASSEMBLY (ZERO BLADE OVERHANG!)
# =============================================================================
def build_gpu_assembly(
    oid: int, center: list[float], *, length: float = 2.65, height: float = 0.44, depth: float = 1.05,
    fan_count: int = 3, group: str = 'Tarjeta Gráfica GPU',
    shroud_mat: str = 'aluminum_anodized_dark', rgb_color: str = '#ff2a85',
) -> dict[str, Any]:
    """Horizontal GPU along X, thickness along Y (backplate +Y, fans -Y), depth along Z (+Z showcase edge, -Z PCIe slot)."""
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    channels: list[dict[str, Any]] = []

    top_y = cy + height * 0.5
    bot_y = cy - height * 0.5

    # 1. Brushed metal backplate (+Y) with ventilation slots
    bp_t = 0.028
    bp_geom = {
        'op': 'extrude', 'profile': _rect_pts(length, depth),
        'hole_pattern': {'radius': 0.04, 'grid': {'nx': 4, 'ny': 3, 'dx': 0.16, 'dy': 0.18, 'origin': [length * 0.12, -0.18]}},
        'depth': bp_t, 'corner_radius': 0.04, 'bevel': 0.006, 'bevel_segments': 2,
    }
    objs.append(_obj(oid, f'{group} Backplate Metálico', group, [length, depth, bp_t],
                     [cx, top_y - bp_t * 0.5, cz], bp_geom, rot=[90.0, 0.0, 0.0], mat_key='aluminum_brushed'))
    oid += 1

    # 2. Matte black FR4 PCB underneath backplate + Gold PCIe edge fingers (-Z)
    pcb_t = 0.035
    pcb_y = top_y - bp_t - pcb_t * 0.5 - 0.015
    pcb_geom = {'op': 'extrude', 'profile': _rect_pts(length * 0.96, depth * 0.94), 'depth': pcb_t, 'corner_radius': 0.02}
    objs.append(_obj(oid, f'{group} PCB Multicapa', group, [length * 0.96, depth * 0.94, pcb_t],
                     [cx, pcb_y, cz], pcb_geom, rot=[90.0, 0.0, 0.0], mat_key='pcb_fr4_dark'))
    oid += 1

    pcie_geom = {'op': 'extrude', 'profile': _rect_pts(0.85, 0.04), 'depth': 0.08}
    objs.append(_obj(oid, f'{group} Conector PCIe x16', group, [0.85, 0.04, 0.08],
                     [cx - length * 0.18, pcb_y, cz - depth * 0.5 - 0.03], pcie_geom, mat_key='brass_turned'))
    oid += 1

    # 3. Rear steel I/O bracket (-X)
    io_geom = {'op': 'extrude', 'profile': _rect_pts(0.04, height * 1.12), 'depth': depth * 1.02, 'bevel': 0.005, 'bevel_segments': 1}
    objs.append(_obj(oid, f'{group} Bracket I/O HDMI/DP', group, [0.04, height * 1.12, depth * 1.02],
                     [cx - length * 0.5 - 0.02, cy, cz], io_geom, mat_key='steel_machined'))
    oid += 1

    # 4. Full-length finned aluminum heatsink core
    hs_h = height * 0.44
    hs_y = pcb_y - pcb_t * 0.5 - hs_h * 0.5 - 0.01
    fin_n = 30
    fin_w = min(0.02, (length * 0.90 / fin_n) * 0.44)
    fin_geom = {'op': 'extrude', 'profile': _rect_pts(fin_w, hs_h), 'depth': depth * 0.86}
    fin_inst = [
        {'position': [round((i / (fin_n - 1) - 0.5) * length * 0.88, 5), 0.0, 0.0], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}
        for i in range(fin_n)
    ]
    objs.append(_obj(oid, f'{group} Bloque Aletas Aluminio ({fin_n})', group, [fin_w, hs_h, depth * 0.86],
                     [cx, hs_y, cz], fin_geom, mat_key='aluminum_brushed', instances=fin_inst))
    oid += 1

    # 5. 3 Longitudinal copper heatpipes running through heatsink core
    for idx in range(3):
        hy = hs_y + (idx - 1) * hs_h * 0.28
        hz = cz + depth * 0.40
        p_geom = {'op': 'sweep', 'path': [[-length * 0.44, 0, 0], [length * 0.44, 0, 0]],
                  'radius': 0.024, 'segments': 16, 'radial_segments': 10, 'caps': True, 'fit': 'none'}
        objs.append(_obj(oid, f'{group} Heatpipe Cobre #{idx + 1}', group, [length * 0.88, 0.05, 0.05],
                         [cx, hy, hz], p_geom, mat_key='copper_polished'))
        oid += 1

    # 6. Precision chamfered front/side shroud with REAL circular fan apertures (zero blade overhang!)
    shroud_t = 0.06
    fan_pitch = (length * 0.86) / fan_count
    fan_dia = min(depth * 0.82, fan_pitch * 0.92)
    aperture_r = fan_dia * 0.47  # Slightly larger than fan's bore_r (0.455 * fan_dia)!
    shroud_holes = [
        _circle_pts((i - (fan_count - 1) * 0.5) * fan_pitch, 0.0, aperture_r, 28, reverse=True)
        for i in range(fan_count)
    ]
    shroud_bot_geom = {
        'op': 'extrude', 'profile': _rect_pts(length, depth), 'holes': shroud_holes,
        'depth': shroud_t, 'corner_radius': 0.05, 'bevel': 0.012, 'bevel_segments': 3, 'segments': 24,
    }
    objs.append(_obj(oid, f'{group} Carcasa Inferior con Aperturas', group, [length, depth, shroud_t],
                     [cx, bot_y + shroud_t * 0.5, cz], shroud_bot_geom, rot=[90.0, 0.0, 0.0], mat_key=shroud_mat))
    oid += 1

    # Showcase front edge bezel (+Z) with beveled profile + RGB lightbar + 12VHPWR power header
    bezel_h = height * 0.88
    bezel_geom = {'op': 'extrude', 'profile': _rect_pts(length * 0.98, bezel_h * 0.55), 'depth': 0.045,
                  'corner_radius': 0.03, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Bisel Frontal', group, [length * 0.98, bezel_h * 0.55, 0.045],
                     [cx, cy - height * 0.14, cz + depth * 0.5 - 0.02], bezel_geom, mat_key=shroud_mat))
    oid += 1

    rgb_geom = {'op': 'extrude', 'profile': _rect_pts(length * 0.72, 0.04), 'depth': 0.03, 'corner_radius': 0.012}
    objs.append(_obj(oid, f'{group} Barra RGB', group, [length * 0.72, 0.04, 0.03],
                     [cx - length * 0.06, top_y - 0.09, cz + depth * 0.5 + 0.005], rgb_geom,
                     mat_key='emissive_led', color=rgb_color, pbr={'emissive_intensity': 2.0}))
    oid += 1

    pwr_pos = [cx + length * 0.34, top_y - 0.09, cz + depth * 0.5 + 0.01]
    pwr_geom = {'op': 'extrude', 'profile': _rect_pts(0.18, 0.09), 'depth': 0.08, 'corner_radius': 0.01}
    objs.append(_obj(oid, f'{group} Conector 12VHPWR', group, [0.18, 0.09, 0.08], pwr_pos, pwr_geom, mat_key='abs_matte_dark'))
    oid += 1

    # 7. Triple axial fans strictly recessed INSIDE the shroud apertures (blade_tip_r < aperture_r!)
    fan_envelopes = []
    for i in range(fan_count):
        fx = cx + (i - (fan_count - 1) * 0.5) * fan_pitch
        fy = bot_y + shroud_t + 0.055
        f_res = build_fan_assembly(oid, [fx, fy, cz], diameter=fan_dia, thickness=0.11, axis='y-',
                                   blade_count=9, group=f'{group} Fan {i + 1}',
                                   frame_mat=shroud_mat, blade_mat='abs_matte_dark',
                                   rgb_color=None, include_frame=False)
        oid = f_res['next_oid']
        objs.extend(f_res['objects'])
        channels.extend(f_res['channels'])
        fan_envelopes.append({**f_res['envelope'], 'aperture_r': round(aperture_r, 5),
                              'fits_inside_shroud': f_res['envelope']['blade_tip_r'] < aperture_r})

    return {
        'next_oid': oid, 'objects': objs, 'channels': channels,
        'fan_envelopes': fan_envelopes,
        'anchors': {
            'pcie_edge': [cx - length * 0.18, pcb_y, cz - depth * 0.5],
            'power_header': pwr_pos,
            'rear_io': [cx - length * 0.5, cy, cz],
        },
    }


# =============================================================================
# 5. ATX MOTHERBOARD ASSEMBLY (PCB, VRM, Socket, 4x RGB RAM, PCIe, M.2, Caps)
# =============================================================================
def build_motherboard_assembly(
    oid: int, center: list[float], *, width: float = 2.35, height: float = 2.95,
    ram_count: int = 4, ram_rgb: str = '#38bdf8', group: str = 'Placa Base ATX',
) -> dict[str, Any]:
    """ATX motherboard in XY plane facing +Z."""
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    pcb_t = 0.045
    front_z = cz + pcb_t * 0.5

    # 1. ATX PCB with 9 corner/edge mounting holes
    mx, my = width * 0.45, height * 0.46
    holes = [_circle_pts(sx, sy, 0.032, 10, reverse=True) for sx in (-mx, 0.0, mx) for sy in (-my, 0.0, my)]
    pcb_geom = {'op': 'extrude', 'profile': _rect_pts(width, height), 'holes': holes,
                'depth': pcb_t, 'corner_radius': 0.04, 'bevel': 0.005, 'bevel_segments': 1}
    objs.append(_obj(oid, f'{group} PCB ATX', group, [width, height, pcb_t], center, pcb_geom, mat_key='pcb_fr4_dark'))
    oid += 1

    # 2. Rear I/O metallic armor shroud (-X, +Y)
    io_w, io_h, io_d = 0.36, 1.15, 0.34
    io_geom = {'op': 'extrude', 'profile': _rect_pts(io_w, io_h), 'depth': io_d, 'corner_radius': 0.03, 'bevel': 0.012, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Cubierta I/O Trasera', group, [io_w, io_h, io_d],
                     [cx - width * 0.5 + io_w * 0.5 + 0.04, cy + height * 0.24, front_z + io_d * 0.5], io_geom, mat_key='aluminum_anodized_dark'))
    oid += 1

    # 3. Top & Left finned VRM heatsinks
    vrm_top_geom = {'op': 'extrude', 'profile': _rect_pts(0.88, 0.24), 'depth': 0.24, 'corner_radius': 0.02, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Disipador VRM Superior', group, [0.88, 0.24, 0.24],
                     [cx - 0.14, cy + height * 0.41, front_z + 0.12], vrm_top_geom, mat_key='aluminum_brushed'))
    oid += 1

    # VRM solid capacitors (instanced metallic cylinders)
    cap_geom = {'op': 'revolve', 'profile': [[0.0, -0.05], [0.032, -0.05], [0.032, 0.05], [0.0, 0.05]], 'segments': 14}
    cap_inst = [{'position': [round((i - 3.5) * 0.10, 4), 0.0, 0.0], 'rotation': [90.0, 0.0, 0.0], 'scale': [1, 1, 1]} for i in range(8)]
    objs.append(_obj(oid, f'{group} Condensadores VRM', group, [0.064, 0.10, 0.064],
                     [cx - 0.14, cy + height * 0.32, front_z + 0.05], cap_geom, mat_key='steel_machined', instances=cap_inst))
    oid += 1

    # 4. LGA CPU Socket + steel retention frame
    cpu_pos = [cx - 0.18, cy + height * 0.15, front_z + 0.03]
    sock_geom = {'op': 'extrude', 'profile': _rect_pts(0.56, 0.58), 'holes': [_rect_pts(0.40, 0.42)[::-1]],
                 'depth': 0.06, 'corner_radius': 0.02, 'bevel': 0.006, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Zócalo CPU LGA', group, [0.56, 0.58, 0.06], cpu_pos, sock_geom, mat_key='steel_machined'))
    oid += 1

    # 5. 4x DDR5 RAM modules with beveled heatspreaders + RGB lightbars
    ram_h, ram_d, ram_t = 1.05, 0.34, 0.055
    ram_x0 = cx + 0.42
    ram_y = cy + height * 0.15
    for i in range(ram_count):
        rx = ram_x0 + i * 0.115
        r_geom = {'op': 'extrude', 'profile': _rect_pts(ram_t, ram_h), 'depth': ram_d, 'corner_radius': 0.008, 'bevel': 0.004, 'bevel_segments': 1}
        objs.append(_obj(oid, f'{group} Módulo RAM #{i + 1}', group, [ram_t, ram_h, ram_d],
                         [rx, ram_y, front_z + ram_d * 0.5], r_geom, mat_key='aluminum_anodized_dark'))
        oid += 1
        rgb_geom = {'op': 'extrude', 'profile': _rect_pts(ram_t * 0.72, ram_h * 0.94), 'depth': 0.045, 'corner_radius': 0.006}
        objs.append(_obj(oid, f'{group} RAM RGB #{i + 1}', group, [ram_t * 0.72, ram_h * 0.94, 0.045],
                         [rx, ram_y, front_z + ram_d + 0.02], rgb_geom, mat_key='emissive_led', color=ram_rgb,
                         pbr={'emissive_intensity': 1.9}))
        oid += 1

    # 6. 2x Steel-reinforced PCIe x16 slots + M.2 NVMe heatsink + PCH chipset heatsink
    pcie_y1 = cy - height * 0.12
    pcie_y2 = cy - height * 0.34
    for idx, py in enumerate((pcie_y1, pcie_y2), 1):
        sl_geom = {'op': 'extrude', 'profile': _rect_pts(0.92, 0.085), 'depth': 0.10, 'bevel': 0.006, 'bevel_segments': 1}
        objs.append(_obj(oid, f'{group} Ranura PCIe x16 #{idx}', group, [0.92, 0.085, 0.10],
                         [cx - 0.34, py, front_z + 0.05], sl_geom, mat_key='steel_machined'))
        oid += 1

    m2_geom = {'op': 'extrude', 'profile': _rect_pts(0.84, 0.18), 'depth': 0.08, 'corner_radius': 0.015, 'bevel': 0.006, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Disipador SSD M.2 NVMe', group, [0.84, 0.18, 0.08],
                     [cx - 0.32, (pcie_y1 + pcie_y2) * 0.5, front_z + 0.04], m2_geom, mat_key='aluminum_brushed'))
    oid += 1

    pch_geom = {'op': 'extrude', 'profile': _rect_pts(0.68, 0.62), 'depth': 0.11, 'corner_radius': 0.03, 'bevel': 0.012, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Disipador Chipset PCH', group, [0.68, 0.62, 0.11],
                     [cx + width * 0.25, cy - height * 0.26, front_z + 0.055], pch_geom, mat_key='aluminum_anodized_dark'))
    oid += 1

    # 7. 24-pin ATX power header
    atx_pos = [cx + width * 0.44, cy + height * 0.12, front_z + 0.07]
    atx_geom = {'op': 'extrude', 'profile': _rect_pts(0.11, 0.56), 'depth': 0.14, 'corner_radius': 0.01}
    objs.append(_obj(oid, f'{group} Conector ATX 24-pin', group, [0.11, 0.56, 0.14], atx_pos, atx_geom, mat_key='abs_matte_dark'))
    oid += 1

    return {
        'next_oid': oid, 'objects': objs, 'channels': [],
        'anchors': {
            'cpu_center': cpu_pos,
            'pcie_primary': [cx - 0.34, pcie_y1, front_z + 0.06],
            'atx_24pin': atx_pos,
        },
    }


# =============================================================================
# 6. OPEN-SHOWCASE ATX CHASSIS ASSEMBLY (Extruded Frame + Glass + PSU + Grommets)
# =============================================================================
def build_chassis_assembly(
    oid: int, center: list[float], *, width: float = 4.6, height: float = 4.6, depth: float = 2.2,
    frame_mat: str = 'aluminum_brushed', accent_mat: str = 'aluminum_anodized_dark',
    group: str = 'Gabinete ATX', include_glass: bool = True,
) -> dict[str, Any]:
    """Open-showcase ATX tower (inspired by Lian Li / O11 panoramic showcase):
    extruded corner posts, perforated top mesh, recessed mobo tray, ventilated PSU shroud,
    machined feet, and coplanar tempered-glass front/side panel with corner thumbscrews."""
    cx, cy, cz = center
    objs: list[dict[str, Any]] = []
    hw, hh, hd = width * 0.5, height * 0.5, depth * 0.5
    post = 0.11

    # 1. 4 vertical corner posts (instanced!)
    post_geom = {'op': 'extrude', 'profile': _rect_pts(post, height), 'depth': post, 'corner_radius': 0.018, 'bevel': 0.005, 'bevel_segments': 2}
    post_inst = [
        {'position': [sx * (hw - post * 0.5), 0.0, sz * (hd - post * 0.5)], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}
        for sx in (-1, 1) for sz in (-1, 1)
    ]
    objs.append(_obj(oid, f'{group} Columnas Estructurales', group, [post, height, post], center,
                     post_geom, mat_key=frame_mat, instances=post_inst))
    oid += 1

    # 2. Top & Bottom perimeter frames + perforated top mesh
    rail_h = 0.10
    top_geom = {
        'op': 'extrude', 'profile': _rect_pts(width, depth),
        'hole_pattern': {'radius': 0.05, 'grid': {'nx': 10, 'ny': 5, 'dx': width * 0.08, 'dy': depth * 0.14, 'origin': [-width * 0.36, -depth * 0.28]}},
        'depth': rail_h, 'corner_radius': 0.04, 'bevel': 0.01, 'bevel_segments': 2,
    }
    objs.append(_obj(oid, f'{group} Techo Perforado', group, [width, depth, rail_h],
                     [cx, cy + hh - rail_h * 0.5, cz], top_geom, rot=[90.0, 0.0, 0.0], mat_key=frame_mat))
    oid += 1

    bot_geom = {'op': 'extrude', 'profile': _rect_pts(width, depth), 'depth': rail_h, 'corner_radius': 0.04, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Base Estructural', group, [width, depth, rail_h],
                     [cx, cy - hh + rail_h * 0.5, cz], bot_geom, rot=[90.0, 0.0, 0.0], mat_key=frame_mat))
    oid += 1

    # 3. 4 Machined rubber-padded feet
    foot_h, foot_r = 0.14, 0.16
    foot_geom = {'op': 'revolve', 'profile': [[0.0, -foot_h * 0.5], [foot_r, -foot_h * 0.5], [foot_r * 0.88, foot_h * 0.5], [0.0, foot_h * 0.5]], 'segments': 20}
    foot_inst = [
        {'position': [sx * (hw - 0.36), 0.0, sz * (hd - 0.30)], 'rotation': [0, 0, 0], 'scale': [1, 1, 1]}
        for sx in (-1, 1) for sz in (-1, 1)
    ]
    objs.append(_obj(oid, f'{group} Patas Antivibración', group, [foot_r * 2, foot_h, foot_r * 2],
                     [cx, cy - hh - foot_h * 0.5, cz], foot_geom, mat_key='rubber_matte', instances=foot_inst))
    oid += 1

    # 4. Rear motherboard tray (-Z wall) with cable routing grommets
    tray_t = 0.06
    tray_z = cz - hd + tray_t * 0.5 + 0.04
    grommets = [_rect_pts(0.18, 0.48, cx=width * 0.14, cy=gy)[::-1] for gy in (0.75, -0.05, -0.85)]
    tray_geom = {'op': 'extrude', 'profile': _rect_pts(width - post * 2, height - rail_h * 2), 'holes': grommets,
                 'depth': tray_t, 'bevel': 0.005, 'bevel_segments': 1}
    objs.append(_obj(oid, f'{group} Bandeja Placa Base', group, [width - post * 2, height - rail_h * 2, tray_t],
                     [cx, cy, tray_z], tray_geom, mat_key=frame_mat))
    oid += 1

    # 5. Rear I/O & PCIe bay wall (-X) with ventilated grille
    rear_t = 0.06
    rear_geom = {
        'op': 'extrude', 'profile': _rect_pts(depth - post * 2, height - rail_h * 2),
        'hole_pattern': {'radius': 0.045, 'grid': {'nx': 4, 'ny': 5, 'dx': 0.14, 'dy': 0.14, 'origin': [-0.21, 0.55]}},
        'depth': rear_t, 'bevel': 0.005, 'bevel_segments': 1,
    }
    objs.append(_obj(oid, f'{group} Panel Trasero I/O', group, [depth - post * 2, height - rail_h * 2, rear_t],
                     [cx - hw + rear_t * 0.5 + 0.04, cy, cz], rear_geom, rot=[0.0, 90.0, 0.0], mat_key=frame_mat))
    oid += 1

    # 6. Ventilated lower PSU shroud + modular PSU unit inside
    shroud_h = 0.88
    shroud_w = width * 0.62
    shroud_y = cy - hh + rail_h + shroud_h * 0.5
    shroud_x = cx - hw + post + shroud_w * 0.5 + 0.04
    psu_shroud_geom = {'op': 'extrude', 'profile': _rect_pts(shroud_w, shroud_h), 'depth': depth * 0.86,
                       'corner_radius': 0.03, 'bevel': 0.01, 'bevel_segments': 2}
    objs.append(_obj(oid, f'{group} Fuente Modular PSU', group, [shroud_w, shroud_h, depth * 0.86],
                     [shroud_x, shroud_y, cz - 0.05], psu_shroud_geom, mat_key=accent_mat))
    oid += 1

    # PSU decorative side accent & modular socket panel
    psu_badge_geom = {'op': 'extrude', 'profile': _rect_pts(shroud_w * 0.55, shroud_h * 0.34), 'depth': 0.03, 'corner_radius': 0.015}
    objs.append(_obj(oid, f'{group} Placa PSU Modular', group, [shroud_w * 0.55, shroud_h * 0.34, 0.03],
                     [shroud_x - shroud_w * 0.1, shroud_y, cz + depth * 0.39], psu_badge_geom, mat_key='aluminum_brushed'))
    oid += 1

    # 7. Coplanar tempered-glass showcase side panel (+Z) + 4 knurled corner thumbscrews
    glass_z = cz + hd - 0.025
    if include_glass:
        glass_geom = {'op': 'extrude', 'profile': _rect_pts(width - post * 1.4, height - rail_h * 1.6),
                      'depth': 0.03, 'corner_radius': 0.03}
        objs.append(_obj(oid, f'{group} Panel Cristal Templado', group, [width - post * 1.4, height - rail_h * 1.6, 0.03],
                         [cx, cy, glass_z], glass_geom, mat_key='glass_tempered',
                         pbr={'transmission': 0.90, 'roughness': 0.04, 'ior': 1.52, 'opacity': 0.22}))
        oid += 1
        th_geom = {'op': 'revolve', 'profile': [[0.0, -0.025], [0.055, -0.025], [0.055, 0.025], [0.0, 0.025]], 'segments': 16}
        th_inst = [
            {'position': [sx * (hw - 0.24), sy * (hh - 0.24), 0.0], 'rotation': [90.0, 0.0, 0.0], 'scale': [1, 1, 1]}
            for sx in (-1, 1) for sy in (-1, 1)
        ]
        objs.append(_obj(oid, f'{group} Tornillos Cristal', group, [0.11, 0.05, 0.11],
                         [cx, cy, glass_z + 0.025], th_geom, mat_key='steel_machined', instances=th_inst))
        oid += 1

    return {
        'next_oid': oid, 'objects': objs, 'channels': [],
        'anchors': {
            'mobo_mount': [cx - 0.55, cy + 0.28, tray_z + 0.08],
            'radiator_top_mount': [cx - 0.25, cy + hh - rail_h - 0.16, cz - 0.05],
            'front_fans_x': cx + hw - 0.55,
            'front_fans_z': tray_z + 0.18,
            'bottom_fans_y': cy - hh + rail_h + 0.12,
            'psu_cable_exit': [shroud_x + shroud_w * 0.45, shroud_y + shroud_h * 0.35, cz - 0.15],
            'glass_plane_z': glass_z,
            'interior_bounds': {'min': [cx - hw + 0.1, cy - hh + 0.1, cz - hd + 0.1],
                                'max': [cx + hw - 0.1, cy + hh - 0.1, cz + hd - 0.05]},
        },
    }


# =============================================================================
# 7. AIO LIQUID PUMP BLOCK + ROUTED BRAIDED TUBES & SLEEVED CABLE HARNESS
# =============================================================================
def build_aio_cooler_assembly(
    oid: int, cpu_center: list[float], rad_inlet: list[float], rad_outlet: list[float], *,
    rgb_color: str = '#38bdf8', group: str = 'Refrigeración Líquida AIO',
) -> dict[str, Any]:
    cx, cy, cz = cpu_center
    objs: list[dict[str, Any]] = []

    # Copper coldplate
    cp_geom = {'op': 'extrude', 'profile': _rect_pts(0.46, 0.46), 'depth': 0.04, 'corner_radius': 0.04}
    objs.append(_obj(oid, f'{group} Coldplate Cobre', group, [0.46, 0.46, 0.04],
                     [cx, cy, cz + 0.03], cp_geom, mat_key='copper_polished'))
    oid += 1

    # Cylindrical pump block housing
    blk_d = 0.30
    blk_geom = {'op': 'revolve', 'profile': [[0.0, -blk_d * 0.5], [0.28, -blk_d * 0.5], [0.28, blk_d * 0.36],
                                             [0.24, blk_d * 0.5], [0.0, blk_d * 0.5]], 'segments': 32}
    objs.append(_obj(oid, f'{group} Bloque Bomba AIO', group, [0.56, blk_d, 0.56],
                     [cx, cy, cz + 0.05 + blk_d * 0.5], blk_geom, rot=[90.0, 0.0, 0.0], mat_key='aluminum_anodized_dark'))
    oid += 1

    # Glowing RGB pump halo ring
    ring_geom = {'op': 'revolve', 'profile': [[0.18, -0.02], [0.24, -0.02], [0.24, 0.02], [0.18, 0.02], [0.18, -0.02]], 'segments': 32}
    objs.append(_obj(oid, f'{group} Anillo RGB Bomba', group, [0.48, 0.04, 0.48],
                     [cx, cy, cz + 0.05 + blk_d + 0.01], ring_geom, rot=[90.0, 0.0, 0.0],
                     mat_key='emissive_led', color=rgb_color, pbr={'emissive_intensity': 2.1}))
    oid += 1

    # 2 smooth curved braided coolant tubes from pump side to radiator G1/4 ports!
    for idx, (port, y_off, z_bow) in enumerate(((rad_inlet, 0.06, 0.48), (rad_outlet, -0.06, 0.34)), 1):
        p0 = [cx + 0.25, cy + y_off, cz + 0.20]
        p1 = [cx + 0.58, cy + y_off + 0.22, cz + z_bow]
        p2 = [(cx + port[0]) * 0.55 + 0.25, (cy + port[1]) * 0.55 + 0.28, max(cz + z_bow, port[2] + 0.18)]
        p3 = [port[0], port[1] - 0.18, port[2]]
        p4 = list(port)
        # Localize path around p0
        lpath = [[round(pt[k] - p0[k], 5) for k in range(3)] for pt in (p0, p1, p2, p3, p4)]
        t_geom = {'op': 'sweep', 'path': lpath, 'radius': 0.042, 'segments': 36, 'radial_segments': 12, 'caps': True, 'fit': 'none'}
        objs.append(_obj(oid, f'{group} Tubo Trenzado #{idx}', group, [2.0, 2.0, 1.0], p0, t_geom, mat_key='rubber_matte'))
        oid += 1

    return {'next_oid': oid, 'objects': objs, 'channels': []}


def build_cable_harness(
    oid: int, start: list[float], end: list[float], *, mid_bow: list[float] | None = None,
    radius: float = 0.045, label: str = 'Cable Trenzado', group: str = 'Cableado',
) -> dict[str, Any]:
    mid = mid_bow or [(start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5 - 0.15, (start[2] + end[2]) * 0.5 + 0.12]
    pts = [start, mid, end]
    lpath = [[round(p[k] - start[k], 5) for k in range(3)] for p in pts]
    c_geom = {'op': 'sweep', 'path': lpath, 'radius': radius, 'segments': 28, 'radial_segments': 10, 'caps': True, 'fit': 'none'}
    return {
        'next_oid': oid + 1,
        'objects': [_obj(oid, label, group, [1.5, 1.5, 1.0], start, c_geom, mat_key='rubber_matte')],
        'channels': [],
    }
