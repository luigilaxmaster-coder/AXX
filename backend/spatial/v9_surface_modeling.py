"""AXX Magic Pen V9 — Advanced Surface Modeling & Professional Aerodynamic / Industrial Generators.

Uses the native geometry kernel's loft, blade (cambered twisted airfoil), bezier (double-curvature),
and nurbs operators — zero raw-triangle spamming, 100% parametric and deterministic.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from backend.spatial.v8_primitives import (
    Frame,
    Ids,
    Part,
    R,
    V8_MATERIALS,
    block,
    chamfer_profile,
    circle,
    g_sweep,
    inst,
    lathe,
    make_obj,
    rect,
    round_poly,
    rrect,
    screw_field,
    slab,
    slot,
)


def g_blade(
    root_radius: float,
    span: float,
    root_chord: float,
    tip_chord: float,
    thickness: float,
    *,
    root_twist: float = 42.0,
    tip_twist: float = 18.0,
    sweep: float = 0.06,
    camber: float = 0.11,
    segments: int = 16,
    span_segments: int = 8,
) -> dict[str, Any]:
    """Multi-section cambered, progressively twisted airfoil blade (native kernel op='blade')."""
    return {
        'op': 'blade',
        'root_radius': R(root_radius, 5),
        'span': R(span, 5),
        'root_chord': R(root_chord, 5),
        'tip_chord': R(tip_chord, 5),
        'thickness': R(thickness, 5),
        'root_twist': R(root_twist, 2),
        'tip_twist': R(tip_twist, 2),
        'sweep': R(sweep, 4),
        'camber': R(camber, 4),
        'segments': segments,
        'span_segments': span_segments,
        'fit': 'none',
    }


def g_loft(sections: Sequence[dict[str, Any]], *, closed: bool = True, fit: str = 'none') -> dict[str, Any]:
    """Multi-section loft with smooth interpolated normals (native kernel op='loft')."""
    return {
        'op': 'loft',
        'sections': [
            {'y': R(s['y'], 5), 'profile': [[R(p[0], 5), R(p[1], 5)] for p in s['profile']]}
            for s in sections
        ],
        'closed': closed,
        'fit': fit,
    }


def g_bezier(
    control_points: Sequence[Sequence[Sequence[float]]],
    *,
    segments: int = 18,
    v_segments: int = 18,
    thickness: float = 0.04,
    fit: str = 'none',
) -> dict[str, Any]:
    """Double-curvature Bézier surface shell (native kernel op='bezier')."""
    return {
        'op': 'bezier',
        'control_points': [[[R(c, 5) for c in pt] for pt in row] for row in control_points],
        'segments': segments,
        'v_segments': v_segments,
        'thickness': R(thickness, 5),
        'fit': fit,
    }


def octagonal_fan_outline(size: float, corner_cut: float = 0.13) -> list[list[float]]:
    """Chamfered octagonal UNI-FAN-style housing contour with filleted corners."""
    h = size / 2
    c = size * corner_cut
    pts = [
        [-h + c, -h], [h - c, -h], [h, -h + c], [h, h - c],
        [h - c, h], [-h + c, h], [-h, h - c], [-h, -h + c],
    ]
    return round_poly(pts, size * 0.032, seg=2)


# ------------------------------------------------------------------ Professional Aerodynamic Fan V9
def build_aerodynamic_fan_v9(
    ids: Ids,
    *,
    size: float = 1.20,
    depth: float = 0.25,
    group: str = 'Ventilador Axial V9',
    rgb: bool = True,
    rgb_gradient: str = 'rainbow_radial',
    edge_gradient: str = 'cyan_blue_linear',
    frame_mat: str = 'abs_satin',
    blade_count: int = 9,
    include_screws: bool = True,
    explode: Sequence[float] | None = None,
) -> Part:
    """Professional axial fan with true cambered/twisted airfoil blades (op='blade') and continuous RGB diffusion.
    Local plane: XY, intake faces +Z, exhaust faces -Z.
    """
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    bore_r = size * 0.448
    hub_r = size * 0.168
    mount_off = size * 0.425

    holes = [circle(0, 0, bore_r, 32, hole=True)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            holes.append(circle(sx * mount_off, sy * mount_off, size * 0.020, 8, hole=True))

    # 1. Chamfered octagonal industrial frame with circular bore
    part['objects'].append(
        slab(
            ids, f'{group} marco octogonal', group,
            octagonal_fan_outline(size, 0.12), depth * 0.88, (0, 0, 0),
            holes=holes, bevel=min(0.018, depth * 0.10), mat=frame_mat, explode=exp,
        )
    )

    # 2. Anti-vibration rubber pads + Phillips cross-recess screws
    pad_insts = [inst((sx * mount_off, sy * mount_off, sz * depth * 0.46)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    part['objects'].append(
        slab(
            ids, f'{group} gomas antivibracion', group,
            rrect(size * 0.13, size * 0.13, size * 0.03, 2), depth * 0.08, (0, 0, 0),
            holes=[circle(0, 0, size * 0.022, 8, hole=True)], mat='rubber', instances=pad_insts, explode=exp,
        )
    )
    if include_screws:
        corners = [(sx * mount_off, sy * mount_off) for sx in (-1, 1) for sy in (-1, 1)]
        part['objects'].extend(
            screw_field(ids, group, corners, radius=size * 0.026, mat='machined_steel', z=depth * 0.47, depth=depth * 0.055, explode=exp)
        )

    # 3. Rear stator hub + 4 swept stator struts
    part['objects'].append(
        lathe(
            ids, f'{group} motor estator', group,
            chamfer_profile(hub_r * 0.92, depth * 0.54, depth * 0.08),
            (0, 0, -depth * 0.14), axis='z', segments=24, mat='anodized_graphite', explode=exp,
        )
    )
    strut_len = bore_r - hub_r * 0.85
    strut_insts = []
    for i in range(4):
        ang = 45.0 + i * 90.0
        rad = math.radians(ang)
        strut_insts.append(inst(((hub_r * 0.85 + strut_len * 0.5) * math.cos(rad), (hub_r * 0.85 + strut_len * 0.5) * math.sin(rad), -depth * 0.37), (0, 0, ang)))
    part['objects'].append(
        block(ids, f'{group} brazos estator', group, strut_len, size * 0.024, depth * 0.12, (0, 0, 0), bevel=0.004, mat='abs_matte', instances=strut_insts, explode=exp)
    )

    # 4. Rotor hub + infinity-mirror front cap
    part['objects'].append(
        lathe(
            ids, f'{group} buje rotor', group,
            chamfer_profile(hub_r, depth * 0.56, depth * 0.10),
            (0, 0, depth * 0.05), axis='z', segments=28, mat='anodized_black', explode=exp,
        )
    )
    if rgb:
        # Physically separated Infinity Mirror Hub: dark smoked mirror disc + machined outer ring + thin concentric LED ring (ZERO pie-chart quadrants!)
        part['objects'].append(
            lathe(
                ids, f'{group} espejo oscuro central', group,
                chamfer_profile(hub_r * 0.62, depth * 0.06, 0.008),
                (0, 0, depth * 0.34), axis='z', segments=28, mat='glass_smoked',
                pbr={'roughness': 0.03, 'clearcoat': 1.0, 'opacity': 0.92}, explode=exp,
            )
        )
        part['objects'].append(
            slab(
                ids, f'{group} anillo LED buje infinito', group,
                circle(0, 0, hub_r * 0.88, 28), depth * 0.05, (0, 0, depth * 0.33),
                holes=[circle(0, 0, hub_r * 0.66, 24, hole=True)],
                bevel=0.005, mat='rgb', color='#ffffff',
                pbr={'emissive_intensity': 1.35, 'roughness': 0.16, 'clearcoat': 0.85, 'rgb_gradient': rgb_gradient},
                explode=exp,
            )
        )
        # Continuous glowing outer bore diffuser ring
        part['objects'].append(
            slab(
                ids, f'{group} anillo difusor continuo', group,
                circle(0, 0, bore_r + 0.024, 32), depth * 0.09, (0, 0, depth * 0.42),
                holes=[circle(0, 0, bore_r - 0.014, 32, hole=True)],
                bevel=0.008, mat='rgb', color='#ffffff',
                pbr={'emissive_intensity': 1.45, 'roughness': 0.20, 'rgb_gradient': rgb_gradient},
                explode=exp,
            )
        )
        # Lian Li UNI FAN style continuous cyan/blue frame-edge light strips (2 visible sides)
        strip_len = size * 0.62
        for sx in (-1, 1):
            part['objects'].append(
                block(
                    ids, f'{group} tira lateral RGB {"R" if sx > 0 else "L"}', group,
                    0.024, strip_len, depth * 0.42, (sx * (size / 2 + 0.004), 0, depth * 0.06),
                    radius=0.008, mat='rgb', color='#ffffff',
                    pbr={'emissive_intensity': 1.4, 'roughness': 0.2, 'rgb_gradient': edge_gradient},
                    explode=exp,
                )
            )
    else:
        part['objects'].append(
            lathe(
                ids, f'{group} insignia central', group,
                chamfer_profile(hub_r * 0.68, depth * 0.06, depth * 0.015),
                (0, 0, depth * 0.33), axis='z', segments=24, mat='brushed_aluminum', explode=exp,
            )
        )

    # 5. 9 TRUE AERODYNAMIC CAMBERED TWISTED AIRFOIL BLADES (op='blade', strictly inside bore_r!)
    root_r = hub_r * 0.86
    span = (bore_r - 0.026) - root_r
    blade_geom = g_blade(
        root_radius=root_r,
        span=span,
        root_chord=size * 0.145,
        tip_chord=size * 0.215,
        thickness=depth * 0.075,
        root_twist=42.0,
        tip_twist=18.0,
        sweep=size * 0.055,
        camber=0.11,
        segments=14,
        span_segments=7,
    )
    blade_insts = [inst((0, 0, 0), (0, i * (360.0 / blade_count), 0)) for i in range(blade_count)]
    if rgb:
        blades_obj = make_obj(
            ids, f'{group} aspas aerodinamicas difusoras', group, blade_geom,
            [bore_r * 2, depth * 0.72, bore_r * 2], (0, 0, depth * 0.05), rot=(90, 0, 0),
            mat='rgb', color='#ffffff',
            pbr={'emissive_intensity': 1.05, 'roughness': 0.24, 'clearcoat': 0.35, 'rgb_gradient': 'blade_soft'},
            instances=blade_insts, explode=exp,
        )
    else:
        blades_obj = make_obj(
            ids, f'{group} aspas aerodinamicas', group, blade_geom,
            [bore_r * 2, depth * 0.72, bore_r * 2], (0, 0, depth * 0.05), rot=(90, 0, 0),
            mat='abs_satin', instances=blade_insts, explode=exp,
        )
    part['objects'].append(blades_obj)

    part['channels'].append({'kind': 'rotate', 'object_id': blades_obj['id'], 'axis': 'y', 'speed': 3.5, 'speed_parameter': 'rpm_scale'})
    part['meta']['fan_envelope'] = {'blade_tip_r': R(root_r + span, 4), 'bore_r': R(bore_r, 4), 'blade_count': blade_count}
    return part


# ------------------------------------------------------------------ Sculpted Industrial GPU V9
def build_sculpted_gpu_v9(
    ids: Ids,
    *,
    length: float = 3.36,
    width: float = 1.34,
    thickness: float = 0.56,
    fans: int = 3,
    group: str = 'Tarjeta Grafica RTX V9',
    rgb_gradient: str = 'cyan_magenta_linear',
    include_support_bracket: bool = True,
    explode: Sequence[float] | None = None,
) -> Part:
    """Sculpted non-rectangular GeForce RTX-class triple-fan GPU with chamfered multi-section shroud,
    3 lofted-blade axial fans, 36 aluminum fins, 4 copper heatpipes, silkscreen PCB, brushed ventilated
    backplate, continuous RGB side accent, and lower silver/graphite support bracket.
    """
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    y_bot = -thickness / 2
    y_top = thickness / 2

    fan_size = min(width * 0.72, (length - 0.36) / max(1, fans) * 0.94)
    fan_r = fan_size * 0.45
    fan_xs = [(-length * 0.32 + i * (length * 0.64 / max(1, fans - 1))) if fans > 1 else 0.0 for i in range(fans)]

    # 1. Sculpted Chamfered Hex-Nose Shroud Plate (non-rectangular silhouette!) with 3 circular fan cutouts
    hl, hw = length / 2, width / 2
    shroud_outline = round_poly([
        [-hl, -hw * 0.96], [hl * 0.86, -hw * 0.96], [hl, -hw * 0.72],
        [hl, hw * 0.72], [hl * 0.86, hw * 0.96], [-hl, hw * 0.96],
    ], 0.06, seg=3)
    fan_holes = [circle(fx, 0.0, fan_r, 24, hole=True) for fx in fan_xs]
    part['objects'].append(
        slab(
            ids, f'{group} carenado esculpido inferior', group,
            shroud_outline, 0.055, (0, y_bot + 0.032, 0),
            plane='xz', holes=fan_holes, bevel=0.016, mat='anodized_black',
            explode=[0, -0.45, 0] if exp is None else exp,
        )
    )
    # Sculpted angular gunmetal ribs framing the fan bays
    rib_xs = [((fan_xs[i] + fan_xs[i + 1]) / 2) for i in range(len(fan_xs) - 1)]
    for idx, fx in enumerate(rib_xs):
        part['objects'].append(
            block(
                ids, f'{group} nervadura carenado {idx + 1}', group,
                0.09, 0.032, width * 0.86, (fx, y_bot + 0.008, 0),
                radius=0.015, bevel=0.006, mat='anodized_graphite',
                explode=[0, -0.50, 0] if exp is None else exp,
            )
        )

    # 2. Stepped Multi-Part Showcase Side Fascia (+Z) with beveled aluminum accent & continuous RGB bar
    part['objects'].append(
        block(
            ids, f'{group} fascia superior lateral', group,
            length * 0.92, thickness * 0.25, 0.048, (-0.04, y_top - thickness * 0.21, hw - 0.025),
            radius=0.022, bevel=0.010, mat='anodized_graphite', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} moldura metalica RTX', group,
            length * 0.56, thickness * 0.14, 0.022, (-0.34, y_top - thickness * 0.21, hw + 0.005),
            radius=0.012, bevel=0.004, mat='brushed_aluminum', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} faldilla inferior lateral', group,
            length * 0.90, thickness * 0.18, 0.044, (-0.04, y_bot + thickness * 0.12, hw - 0.025),
            radius=0.02, bevel=0.008, mat='anodized_black', explode=exp,
        )
    )
    # Continuous smooth RGB diffuser bar on +Z edge (NOT discrete dots!)
    part['objects'].append(
        block(
            ids, f'{group} barra RGB difusa continua', group,
            length * 0.34, 0.042, 0.026, (length * 0.24, y_top - thickness * 0.21, hw + 0.006),
            radius=0.014, bevel=0.006, mat='rgb', color='#ffffff',
            pbr={'emissive_intensity': 1.65, 'roughness': 0.18, 'rgb_gradient': rgb_gradient},
            explode=exp,
        )
    )

    # 3. 3 Professional Lofted-Blade Axial Fans recessed inside the 3 shroud apertures
    for idx, fx in enumerate(fan_xs):
        fan = build_aerodynamic_fan_v9(
            ids, size=fan_size, depth=0.14, group=f'{group} Ventilador {idx + 1}',
            rgb=False, frame_mat='abs_matte', blade_count=9, include_screws=False,
            explode=[0, -0.72, 0] if exp is None else exp,
        )
        part.merge(fan, Frame.for_axis('y-', origin=(fx, y_bot + 0.105, 0.0)))

    # 4. 36-Fin Aluminum Heatsink + 4 Copper Heatpipes
    fin_n = 36
    fin_insts = [inst((-length * 0.43 + i * (length * 0.86 / (fin_n - 1)), 0, 0)) for i in range(fin_n)]
    part['objects'].append(
        block(ids, f'{group} bloque aletas aluminio', group, 0.017, thickness * 0.48, width * 0.80, (0, 0.03, 0),
              mat='brushed_aluminum', instances=fin_insts, explode=[0, -0.15, 0] if exp is None else exp)
    )
    for idx, hz in enumerate((-0.32, -0.11, 0.11, 0.32)):
        hp_path = [[-length * 0.41, 0.02, hz * 0.65], [-length * 0.14, 0.09, hz * 0.55], [0.0, 0.07, hz], [length * 0.22, 0.03, hz], [length * 0.41, 0.02, hz * 0.72]]
        part['objects'].append(
            make_obj(ids, f'{group} heatpipe cobre {idx + 1}', group, g_sweep(hp_path, 0.026, segments=26, radial=10, corner_radius=0.06),
                     [length * 0.84, 0.16, abs(hz) * 1.6 + 0.10], (0, 0, 0), mat='copper', explode=[0, -0.10, 0] if exp is None else exp)
        )

    # 5. Multilayer Silkscreen PCB + Silicon Die + 12 VRAM + Gold PCIe Fingers + 12VHPWR
    pcb_y = y_top - 0.105
    pcb_len = length * 0.74
    pcb_x = -length * 0.10
    part['objects'].append(
        slab(ids, f'{group} PCB multicapa serigrafiado', group, rrect(pcb_len, width * 0.84, 0.03, 3), 0.024, (pcb_x, pcb_y, 0),
             plane='xz', bevel=0.004, mat='pcb_black', pbr={'finish': 'pcb_silkscreen'}, explode=[0, 0.22, 0] if exp is None else exp)
    )
    part['objects'].append(
        block(ids, f'{group} chip GPU silicio', group, 0.34, 0.04, 0.30, (pcb_x - 0.10, pcb_y - 0.025, 0), radius=0.015, mat='silicon', explode=[0, 0.18, 0] if exp is None else exp)
    )
    vram_insts = [inst((pcb_x - 0.10 + ox, pcb_y - 0.022, sz * 0.25)) for ox in (-0.28, -0.10, 0.08, 0.26) for sz in (-1, 1)]
    part['objects'].append(
        block(ids, f'{group} modulos VRAM GDDR6X', group, 0.12, 0.024, 0.10, (0, 0, 0), radius=0.008, mat='ic_black', instances=vram_insts, explode=[0, 0.20, 0] if exp is None else exp)
    )
    finger_insts = [inst((-length * 0.20 - 0.42 + i * 0.036, pcb_y, -hw * 0.96)) for i in range(24)]
    part['objects'].append(
        block(ids, f'{group} pines dorados PCIe', group, 0.018, 0.026, 0.08, (0, 0, 0), mat='gold', instances=finger_insts, explode=[0, 0.22, 0] if exp is None else exp)
    )
    pwr_x = pcb_x + pcb_len * 0.22
    part['objects'].append(
        block(ids, f'{group} conector 12VHPWR', group, 0.22, 0.10, 0.14, (pwr_x, pcb_y + 0.04, hw * 0.84), radius=0.012, bevel=0.005, mat='abs_matte', explode=[0, 0.22, 0] if exp is None else exp)
    )

    # 6. Ventilated Brushed Backplate with Stepped Sculpted Armor Accent + 6 Cross-Recess Screws
    bp_slots = [slot(length * 0.26 + (i - 2) * 0.15, 0.0, width * 0.54, 0.072, angle=70.0, hole=True) for i in range(5)]
    part['objects'].append(
        slab(ids, f'{group} backplate ventilado aluminio', group, shroud_outline, 0.028, (0, y_top - 0.016, 0),
             plane='xz', holes=bp_slots, bevel=0.008, mat='brushed_dark', explode=[0, 0.52, 0] if exp is None else exp)
    )
    # Sculpted stepped brushed-silver armor ridge plate on rear half of GPU backplate (breaks flat rectangle!)
    armor_poly = round_poly([
        [-hl * 0.88, -hw * 0.72], [-hl * 0.02, -hw * 0.72], [hl * 0.14, -hw * 0.20],
        [-hl * 0.06, hw * 0.72], [-hl * 0.88, hw * 0.72],
    ], 0.04, seg=2)
    part['objects'].append(
        slab(ids, f'{group} placa armadura esculpida', group, armor_poly, 0.022, (0, y_top + 0.006, 0),
             plane='xz', bevel=0.008, mat='anodized_graphite', explode=[0, 0.56, 0] if exp is None else exp)
    )
    bp_frame = Frame.for_axis('y+', origin=(0, y_top - 0.001, 0))
    bp_screws = [(-length * 0.42, -width * 0.36), (-length * 0.42, width * 0.36), (-length * 0.06, -width * 0.36), (-length * 0.06, width * 0.36), (length * 0.14, -width * 0.36), (length * 0.14, width * 0.36)]
    for sc in screw_field(ids, f'{group} backplate', bp_screws, radius=0.022, mat='machined_steel', z=0.0, depth=0.012, explode=[0, 0.58, 0] if exp is None else exp):
        part['objects'].append(bp_frame.apply(sc))

    # 7. Rear Dual-Slot Steel I/O Bracket + DP/HDMI Ports
    part['objects'].append(
        slab(ids, f'{group} bracket trasero acero', group, rrect(width * 0.90, thickness * 0.96, 0.03, 3), 0.024, (-hl - 0.012, 0, 0),
             plane='yz', holes=[slot(-0.18, -0.08, 0.24, 0.065, 0, hole=True), slot(0.18, -0.08, 0.24, 0.065, 0, hole=True)],
             bevel=0.005, mat='machined_steel', explode=[-0.4, 0, 0] if exp is None else exp)
    )

    # 8. Lower Silver/Graphite Anti-Sag GPU Support Bracket (matching the user's original black PC photo!)
    if include_support_bracket:
        brk_outline = round_poly([
            [-hl * 0.96, -0.14], [hl * 0.18, -0.14], [hl * 0.36, 0.06],
            [hl * 0.12, 0.14], [-hl * 0.96, 0.14],
        ], 0.03, seg=2)
        part['objects'].append(
            slab(
                ids, f'{group} soporte inferior antisag', group,
                brk_outline, 0.045, (0, y_bot - 0.16, hw * 0.72),
                plane='xy', bevel=0.008, mat='anodized_silver',
                explode=[0, -0.68, 0.35] if exp is None else exp,
            )
        )

    part['anchors']['pcie_center'] = [-length * 0.20, pcb_y, -hw * 0.96]
    part['anchors']['power_12vhpwr'] = [pwr_x, pcb_y + 0.04, hw * 0.96]
    return part
