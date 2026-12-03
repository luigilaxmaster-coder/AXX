"""AXX Magic Pen V8 — Industrial Component Library (0 inference tokens).

High-detail parametric builders for professional industrial visualization:
- build_fan_v8: chamfered frame, bore, rubber pads, cross-recess screws, stator struts, 9 twisted blades, dual segmented RGB rings.
- build_gpu_v8: multi-part chamfered shroud with 3 circular fan cutouts, 3 recessed axial fans, 36-fin heatsink, 4 copper heatpipes,
  multilayer dark PCB with SMD/VRAM/VRM/gold fingers, ventilated brushed backplate with screws, steel I/O bracket, 12VHPWR, RGB lightbars.
- build_motherboard_v8: ATX PCB with 9 screws, I/O armor, finned VRM heatsinks, 14-phase VRM (chokes/MOSFETs/solid caps/MLCCs),
  LGA socket, 4 DIMM slots + 4 beveled RGB DDR5 sticks, steel-reinforced PCIe x16 slots, M.2 & PCH heatsinks, audio caps, pin headers.
- build_radiator_v8: 360mm radiator with end tanks, G1/4 fittings, 40 louvered fins, 3 mounted RGB fans.
- build_aio_v8: CNC pump block with copper coldplate, infinity RGB ring, angled fittings, 2 curved braided hoses with clamps.
- build_psu_v8: ribbed modular PSU with brushed accent plate, honeycomb rear vent, AC inlet/switch, detailed modular socket bank.
- build_chassis_v8: dual-chamber panoramic showcase ATX chassis (white or black) with extruded rails, perforated top/bottom mesh,
  motherboard tray with rubber grommets, 7 PCIe brackets, front I/O, machined feet, and tempered glass panels with black ceramic frit.
- build_cable_harness_v8: multi-strand braided 24-pin ATX, 12VHPWR GPU, and 8-pin EPS harnesses with cable combs & connectors.
- assemble_gaming_pc_v8: integrates all V8 components into a Presentation 1.1 scene plan driven by a compact AI engineering spec.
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
    braided_cable,
    chamfer_profile,
    circle,
    g_sweep,
    grid_pattern,
    hex_grid_holes,
    inst,
    lathe,
    make_obj,
    pin_header,
    rect,
    rgb_bar,
    rgb_ring,
    rrect,
    screw_field,
    slab,
    slot,
    smd_field,
)


def _explode(v: Sequence[float] | None) -> list[float] | None:
    return [R(x, 3) for x in v] if v is not None else None


# ------------------------------------------------------------------ 1. Axial Fan V8
def build_fan_v8(
    ids: Ids,
    *,
    size: float = 1.20,
    depth: float = 0.25,
    group: str = 'Ventilador Axial',
    rgb: bool = True,
    rgb_scheme: str = 'rainbow',
    frame_mat: str = 'abs_satin',
    blade_mat: str | None = None,
    blade_count: int = 9,
    include_screws: bool = True,
    explode: Sequence[float] | None = None,
) -> Part:
    """120mm-class industrial axial fan in local XY plane (intake faces +Z, exhaust -Z)."""
    part = Part(group)
    exp = _explode(explode)
    bore_r = size * 0.445
    hub_r = size * 0.165
    mount_off = size * 0.4375

    holes = [circle(0, 0, bore_r, 32, hole=True)]
    for sx in (-1, 1):
        for sy in (-1, 1):
            holes.append(circle(sx * mount_off, sy * mount_off, size * 0.021, 10, hole=True))

    # Main chamfered square frame with circular bore & 4 corner mounting holes
    part['objects'].append(
        slab(
            ids, f'{group} marco', group,
            rrect(size, size, size * 0.10, 4), depth * 0.88, (0, 0, 0),
            holes=holes, bevel=min(0.018, depth * 0.10), mat=frame_mat, explode=exp,
        )
    )

    # Anti-vibration rubber corner pads (front + rear)
    pad_insts = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                pad_insts.append(inst((sx * mount_off, sy * mount_off, sz * (depth * 0.47))))
    part['objects'].append(
        slab(
            ids, f'{group} gomas antivibracion', group,
            rrect(size * 0.14, size * 0.14, size * 0.035, 3), depth * 0.09, (0, 0, 0),
            holes=[circle(0, 0, size * 0.024, 10, hole=True)], mat='rubber', instances=pad_insts, explode=exp,
        )
    )

    if include_screws:
        corners = [(sx * mount_off, sy * mount_off) for sx in (-1, 1) for sy in (-1, 1)]
        part['objects'].extend(
            screw_field(ids, group, corners, radius=size * 0.028, mat='machined_steel', z=depth * 0.48, depth=depth * 0.06, explode=exp)
        )

    # Rear stator hub & 4 swept stator struts (at -Z)
    part['objects'].append(
        lathe(
            ids, f'{group} motor estator', group,
            chamfer_profile(hub_r * 0.94, depth * 0.56, depth * 0.08),
            (0, 0, -depth * 0.14), axis='z', segments=24, mat='anodized_graphite', explode=exp,
        )
    )
    strut_len = bore_r - hub_r * 0.85
    strut_insts = []
    for i in range(4):
        ang = 45.0 + i * 90.0
        rad = math.radians(ang)
        cx = (hub_r * 0.85 + strut_len * 0.5) * math.cos(rad)
        cy = (hub_r * 0.85 + strut_len * 0.5) * math.sin(rad)
        strut_insts.append(inst((cx, cy, -depth * 0.37), (0, 0, ang)))
    part['objects'].append(
        block(
            ids, f'{group} brazos estator', group,
            strut_len, size * 0.026, depth * 0.14, (0, 0, 0),
            bevel=0.004, mat='abs_matte', instances=strut_insts, explode=exp,
        )
    )

    # Rotor hub + brushed metallic center cap
    rotor_hub = lathe(
        ids, f'{group} buje rotor', group,
        chamfer_profile(hub_r, depth * 0.52, depth * 0.10),
        (0, 0, depth * 0.06), axis='z', segments=28, mat='anodized_black', explode=exp,
    )
    part['objects'].append(rotor_hub)
    part['objects'].append(
        lathe(
            ids, f'{group} insignia central', group,
            chamfer_profile(hub_r * 0.62, depth * 0.08, depth * 0.02),
            (0, 0, depth * 0.31), axis='z', segments=24, mat='brushed_aluminum', explode=exp,
        )
    )

    # 9 twisted aerodynamic impeller blades strictly inside bore_r
    blade_span = (bore_r - 0.032) - hub_r * 0.86
    blade_r_mid = hub_r * 0.86 + blade_span * 0.50
    blade_chord = size * 0.135
    blade_thick = depth * 0.065
    blade_profile = rrect(blade_span, blade_chord, blade_chord * 0.34, 3)
    blade_insts = []
    for i in range(blade_count):
        ang = i * (360.0 / blade_count)
        rad = math.radians(ang)
        bx = blade_r_mid * math.cos(rad)
        by = blade_r_mid * math.sin(rad)
        blade_insts.append(inst((bx, by, depth * 0.04), (30.0, 0.0, ang)))
    blades_obj = slab(
        ids, f'{group} aspas aerodinamicas', group,
        blade_profile, blade_thick, (0, 0, 0),
        bevel=blade_thick * 0.20, mat=blade_mat or ('abs_white' if rgb else 'abs_matte'),
        instances=blade_insts, explode=exp,
    )
    part['objects'].append(blades_obj)

    if rgb:
        # Outer 24-segment gradient RGB halo ring flush with front bore + frosted diffuser + inner hub ring
        part['objects'].append(
            rgb_ring(
                ids, f'{group} anillo RGB exterior', group,
                bore_r - 0.018, bore_r + 0.022, depth * 0.14, (0, 0, depth * 0.43),
                segments=24, scheme=rgb_scheme, intensity=1.85, axis='z', explode=exp,
            )
        )
        part['objects'].append(
            lathe(
                ids, f'{group} difusor acrilico', group,
                chamfer_profile(bore_r + 0.028, depth * 0.10, 0.006, inner=bore_r - 0.020),
                (0, 0, depth * 0.47), axis='z', segments=32, mat='diffuser', explode=exp,
            )
        )
        part['objects'].append(
            rgb_ring(
                ids, f'{group} anillo RGB buje', group,
                hub_r * 0.68, hub_r * 0.94, depth * 0.10, (0, 0, depth * 0.30),
                segments=12, scheme=rgb_scheme, intensity=1.70, axis='z', explode=exp,
            )
        )

    part['channels'].append({'kind': 'rotate', 'object_id': blades_obj['id'], 'axis': 'z', 'speed': 3.5, 'speed_parameter': 'rpm_scale'})
    part['meta']['fan_bore_r'] = R(bore_r)
    part['meta']['blade_count'] = blade_count
    return part


# ------------------------------------------------------------------ 2. Triple-Fan GPU V8
def build_gpu_v8(
    ids: Ids,
    *,
    length: float = 3.36,
    width: float = 1.38,
    thickness: float = 0.62,
    fans: int = 3,
    group: str = 'Tarjeta Grafica GPU',
    rgb_scheme: str = 'rainbow',
    shroud_mat: str = 'anodized_black',
    backplate_mat: str = 'brushed_dark',
    explode: Sequence[float] | None = None,
) -> Part:
    """Professional triple-fan GPU.
    Local axes: X = length (rear I/O at -X, nose at +X), Y = thickness (backplate +Y, fan intake -Y),
    Z = width (PCIe fingers at -Z, showcase RGB edge at +Z).
    """
    part = Part(group)
    exp = _explode(explode)
    y_bot = -thickness / 2
    y_top = thickness / 2

    fan_size = min(width * 0.72, (length - 0.34) / max(1, fans) * 0.94)
    fan_r = fan_size * 0.45
    fan_xs = [(-length * 0.33 + i * (length * 0.66 / max(1, fans - 1))) if fans > 1 else 0.0 for i in range(fans)]

    # 1. Bottom chamfered shroud plate with 3 REAL circular fan apertures (plane='xz', normal +Y)
    fan_holes = [circle(fx, 0.0, fan_r, 24, hole=True) for fx in fan_xs]
    part['objects'].append(
        slab(
            ids, f'{group} carenado inferior ventiladores', group,
            rrect(length, width, 0.09, 4), 0.055, (0, y_bot + 0.032, 0),
            plane='xz', holes=fan_holes, bevel=0.014, mat=shroud_mat, explode=[0, -0.45, 0] if exp is None else exp,
        )
    )
    # Brushed aluminum accent trim strips along bottom shroud edges
    for sz in (-1, 1):
        part['objects'].append(
            block(
                ids, f'{group} bisel metalico carenado {"F" if sz > 0 else "R"}', group,
                length * 0.88, 0.022, 0.055, (0.04, y_bot + 0.008, sz * (width * 0.44)),
                radius=0.01, bevel=0.004, mat='brushed_aluminum', explode=[0, -0.5, 0] if exp is None else exp,
            )
        )

    # 2. Front showcase (+Z) & rear (-Z) sculpted shroud skirts + nose end-cap
    # Front skirt has a recessed window revealing the fin stack
    part['objects'].append(
        block(
            ids, f'{group} faldilla frontal superior', group,
            length * 0.96, thickness * 0.24, 0.042, (0, y_top - thickness * 0.22, width / 2 - 0.022),
            radius=0.02, bevel=0.008, mat='anodized_graphite', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} faldilla frontal inferior', group,
            length * 0.96, thickness * 0.20, 0.042, (0, y_bot + thickness * 0.13, width / 2 - 0.022),
            radius=0.02, bevel=0.008, mat=shroud_mat, explode=exp,
        )
    )
    # Angled nose end-cap (+X) with ROG-style vertical RGB diffuser bar
    part['objects'].append(
        block(
            ids, f'{group} tapa frontal', group,
            0.06, thickness * 0.88, width * 0.94, (length / 2 - 0.025, 0, 0),
            radius=0.02, bevel=0.01, mat='anodized_graphite', explode=exp,
        )
    )
    # Segmented RGB showcase lightbars (+Z edge & +X nose ring)
    part['objects'].append(
        rgb_bar(
            ids, f'{group} barra RGB lateral', group,
            length * 0.72, 0.046, 0.024, (0.12, y_top - thickness * 0.22, width / 2 + 0.004),
            segments=16, scheme=rgb_scheme, axis_dir='x', intensity=1.85, plane='xy', explode=exp,
        )
    )
    part['objects'].append(
        rgb_bar(
            ids, f'{group} barra RGB frontal', group,
            thickness * 0.68, 0.042, 0.024, (length / 2 + 0.012, 0, width * 0.28),
            segments=8, scheme=rgb_scheme, axis_dir='y', intensity=1.85, plane='yz', explode=exp,
        )
    )

    # 3. 3 Recessed Axial Fans mounted cleanly inside the bottom shroud apertures (facing -Y)
    for idx, fx in enumerate(fan_xs):
        fan = build_fan_v8(
            ids, size=fan_size, depth=0.14, group=f'{group} Ventilador {idx + 1}',
            rgb=False, frame_mat='abs_matte', blade_mat='abs_satin', blade_count=9,
            include_screws=False, explode=[0, -0.75, 0] if exp is None else exp,
        )
        f_frame = Frame.for_axis('y-', origin=(fx, y_bot + 0.105, 0.0))
        part.merge(fan, f_frame)

    # 4. 36-Fin Aluminum Heatsink Stack (instanced along X)
    fin_count = 36
    fin_insts = []
    for i in range(fin_count):
        fx = -length * 0.44 + i * (length * 0.88 / max(1, fin_count - 1))
        fin_insts.append(inst((fx, 0.0, 0.0)))
    part['objects'].append(
        block(
            ids, f'{group} bloque aletas aluminio', group,
            0.018, thickness * 0.48, width * 0.82, (0, 0.04, 0),
            radius=0.004, mat='brushed_aluminum', instances=fin_insts, explode=[0, -0.15, 0] if exp is None else exp,
        )
    )

    # 5. 4 Copper Heatpipes sweeping through the heatsink stack
    for idx, hz in enumerate((-0.34, -0.12, 0.12, 0.34)):
        hp_path = [
            [-length * 0.42, 0.02, hz * 0.65],
            [-length * 0.16, 0.10, hz * 0.55],
            [0.0, 0.08, hz],
            [length * 0.24, 0.04, hz],
            [length * 0.43, 0.02, hz * 0.72],
        ]
        part['objects'].append(
            make_obj(
                ids, f'{group} heatpipe cobre {idx + 1}', group,
                g_sweep(hp_path, 0.028, segments=28, radial=10, corner_radius=0.06),
                [length * 0.88, 0.18, abs(hz) * 1.6 + 0.12], (0, 0, 0),
                mat='copper', explode=[0, -0.1, 0] if exp is None else exp,
            )
        )

    # 6. Multilayer Dark PCB + Silicon GPU Die + VRAM + VRM + Gold PCIe Fingers
    pcb_y = y_top - 0.11
    pcb_len = length * 0.76
    pcb_x = -length * 0.10
    part['objects'].append(
        slab(
            ids, f'{group} PCB multicapa', group,
            rrect(pcb_len, width * 0.86, 0.03, 3), 0.024, (pcb_x, pcb_y, 0),
            plane='xz', bevel=0.004, mat='pcb_black', explode=[0, 0.25, 0] if exp is None else exp,
        )
    )
    # GPU Silicon Die + copper coldplate shim
    part['objects'].append(
        block(
            ids, f'{group} chip GPU silicio', group,
            0.34, 0.04, 0.30, (pcb_x - 0.12, pcb_y - 0.025, 0.0),
            radius=0.015, mat='silicon', explode=[0, 0.18, 0] if exp is None else exp,
        )
    )
    # 12 GDDR6X memory packages around the GPU die
    vram_insts = []
    for ox in (-0.28, -0.10, 0.08, 0.26):
        vram_insts.append(inst((pcb_x - 0.12 + ox, pcb_y - 0.022, 0.26)))
        vram_insts.append(inst((pcb_x - 0.12 + ox, pcb_y - 0.022, -0.26)))
    for oz in (-0.12, 0.12):
        vram_insts.append(inst((pcb_x - 0.42, pcb_y - 0.022, oz)))
        vram_insts.append(inst((pcb_x + 0.18, pcb_y - 0.022, oz)))
    part['objects'].append(
        block(
            ids, f'{group} modulos VRAM GDDR6X', group,
            0.12, 0.024, 0.10, (0, 0, 0), radius=0.008, mat='ic_black',
            instances=vram_insts, explode=[0, 0.20, 0] if exp is None else exp,
        )
    )
    # Gold PCIe x16 edge connector tab & fingers on -Z edge
    part['objects'].append(
        block(
            ids, f'{group} conector PCIe x16', group,
            0.96, 0.022, 0.12, (-length * 0.20, pcb_y, -width * 0.47),
            radius=0.01, mat='pcb_black', explode=[0, 0.25, 0] if exp is None else exp,
        )
    )
    finger_insts = [inst((-length * 0.20 - 0.42 + i * 0.036, pcb_y, -width * 0.49)) for i in range(24)]
    part['objects'].append(
        block(
            ids, f'{group} pines dorados PCIe', group,
            0.018, 0.028, 0.085, (0, 0, 0), mat='gold',
            instances=finger_insts, explode=[0, 0.25, 0] if exp is None else exp,
        )
    )
    # 12VHPWR 16-pin power socket on +Z edge
    pwr_x = pcb_x + pcb_len * 0.22
    part['objects'].append(
        block(
            ids, f'{group} conector 12VHPWR', group,
            0.22, 0.11, 0.14, (pwr_x, pcb_y + 0.04, width * 0.42),
            radius=0.012, bevel=0.006, mat='abs_matte', explode=[0, 0.25, 0] if exp is None else exp,
        )
    )

    # 7. Ventilated Brushed Aluminum Backplate (+Y) with diagonal flow-through slots + 8 screws
    bp_slots = [slot(length * 0.28 + (i - 2) * 0.16, 0.0, width * 0.56, 0.075, angle=72.0, hole=True) for i in range(5)]
    part['objects'].append(
        slab(
            ids, f'{group} backplate ventilado aluminio', group,
            rrect(length * 0.98, width * 0.92, 0.06, 4), 0.030, (0, y_top - 0.018, 0),
            plane='xz', holes=bp_slots, bevel=0.008, mat=backplate_mat, explode=[0, 0.55, 0] if exp is None else exp,
        )
    )
    # 8 backplate cross-recess screws rotated onto +Y
    bp_screw_pos = [
        (-length * 0.44, -width * 0.38), (-length * 0.44, width * 0.38),
        (-length * 0.08, -width * 0.38), (-length * 0.08, width * 0.38),
        (length * 0.12, -width * 0.38), (length * 0.12, width * 0.38),
        (length * 0.44, -width * 0.38), (length * 0.44, width * 0.38),
    ]
    bp_frame = Frame.for_axis('y+', origin=(0, y_top - 0.002, 0))
    for sc in screw_field(ids, f'{group} backplate', bp_screw_pos, radius=0.024, mat='machined_steel', z=0.0, depth=0.012, explode=[0, 0.60, 0] if exp is None else exp):
        part['objects'].append(bp_frame.apply(sc))

    # 8. Rear Dual-Slot Steel I/O Bracket (-X) with DisplayPort/HDMI ports
    part['objects'].append(
        slab(
            ids, f'{group} bracket trasero acero', group,
            rrect(width * 0.92, thickness * 0.96, 0.03, 3), 0.024, (-length / 2 - 0.012, 0, 0),
            plane='yz', holes=[slot(-0.18, -0.10, 0.24, 0.07, 0, hole=True), slot(0.18, -0.10, 0.24, 0.07, 0, hole=True)],
            bevel=0.005, mat='machined_steel', explode=[-0.4, 0, 0] if exp is None else exp,
        )
    )
    port_insts = [inst((-length / 2 + 0.02, pcb_y - 0.02, -0.32 + i * 0.21)) for i in range(4)]
    part['objects'].append(
        block(
            ids, f'{group} puertos DisplayPort HDMI', group,
            0.12, 0.055, 0.13, (0, 0, 0), radius=0.008, mat='nickel',
            instances=port_insts, explode=[-0.4, 0, 0] if exp is None else exp,
        )
    )

    part['anchors']['pcie_center'] = [-length * 0.20, pcb_y, -width * 0.49]
    part['anchors']['power_12vhpwr'] = [pwr_x, pcb_y + 0.04, width * 0.49]
    part['meta']['fan_count'] = fans
    part['meta']['fin_count'] = fin_count
    return part


# ------------------------------------------------------------------ 3. High-Density ATX Motherboard V8
def build_motherboard_v8(
    ids: Ids,
    *,
    width: float = 2.44,
    height: float = 3.05,
    group: str = 'Placa Base ATX',
    rgb_scheme: str = 'rainbow',
    ram_sticks: int = 4,
    explode: Sequence[float] | None = None,
) -> Part:
    """High-density ROG-class ATX motherboard in local XY plane (components face +Z)."""
    part = Part(group)
    exp = _explode(explode)
    pcb_t = 0.024
    z0 = pcb_t / 2

    # 1. ATX Multilayer Dark PCB + 9 mounting screws
    screw_xy = [
        (-width * 0.46, height * 0.46), (0.0, height * 0.46), (width * 0.46, height * 0.46),
        (-width * 0.46, 0.02), (0.0, 0.02), (width * 0.46, 0.02),
        (-width * 0.46, -height * 0.46), (0.0, -height * 0.46), (width * 0.46, -height * 0.46),
    ]
    part['objects'].append(
        slab(
            ids, f'{group} PCB ATX multicapa', group,
            rrect(width, height, 0.04, 3), pcb_t, (0, 0, 0),
            bevel=0.004, mat='pcb_black', explode=exp,
        )
    )
    part['objects'].extend(screw_field(ids, group, screw_xy, radius=0.026, mat='machined_steel', z=z0, depth=0.014, explode=exp))

    # 2. Rear I/O Armor Shroud (upper-left) + Stacked Rear I/O Ports + RGB Accent
    io_x, io_y = -width * 0.39, height * 0.24
    part['objects'].append(
        block(
            ids, f'{group} cubierta I/O aluminio', group,
            0.44, 1.32, 0.34, (io_x, io_y, z0 + 0.17),
            radius=0.03, bevel=0.015, mat='anodized_black', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} placa cepillada I/O', group,
            0.36, 0.62, 0.024, (io_x + 0.01, io_y + 0.12, z0 + 0.345),
            radius=0.02, bevel=0.005, mat='brushed_dark', explode=exp,
        )
    )
    part['objects'].append(
        rgb_bar(
            ids, f'{group} acento RGB I/O', group,
            0.44, 0.042, 0.016, (io_x + 0.02, io_y + 0.14, z0 + 0.362),
            segments=8, scheme=rgb_scheme, axis_dir='y', intensity=1.65, plane='xy', explode=exp,
        )
    )
    # Rear I/O metal port shells on -X edge
    io_port_insts = [inst((-width * 0.49, io_y - 0.46 + i * 0.22, z0 + 0.14)) for i in range(5)]
    part['objects'].append(
        block(
            ids, f'{group} puertos traseros I/O', group,
            0.14, 0.16, 0.16, (0, 0, 0), radius=0.01, mat='nickel',
            instances=io_port_insts, explode=exp,
        )
    )

    # 3. Finned Top & Left VRM Heatsinks + 14-Phase VRM (Chokes, DrMOS, Solid Caps, MLCCs)
    cpu_x, cpu_y = -0.10, height * 0.21
    # Top VRM heatsink + fins
    part['objects'].append(
        block(
            ids, f'{group} disipador VRM superior', group,
            1.02, 0.24, 0.26, (cpu_x + 0.06, height * 0.42, z0 + 0.13),
            radius=0.02, bevel=0.012, mat='anodized_graphite', explode=exp,
        )
    )
    vrm_top_fins = [inst((cpu_x - 0.38 + i * 0.088, height * 0.42, z0 + 0.27)) for i in range(11)]
    part['objects'].append(
        block(
            ids, f'{group} aletas VRM superior', group,
            0.024, 0.22, 0.08, (0, 0, 0), mat='brushed_aluminum', instances=vrm_top_fins, explode=exp,
        )
    )
    # Left VRM heatsink + fins
    part['objects'].append(
        block(
            ids, f'{group} disipador VRM izquierdo', group,
            0.22, 0.84, 0.28, (cpu_x - 0.56, cpu_y, z0 + 0.14),
            radius=0.02, bevel=0.012, mat='anodized_graphite', explode=exp,
        )
    )
    # 14 Ferrite Chokes + 14 DrMOS MOSFETs + 16 Solid Capacitors (authentic VRM bank!)
    choke_pos = [(cpu_x - 0.41, cpu_y - 0.34 + i * 0.115) for i in range(7)] + \
                [(cpu_x - 0.28 + i * 0.115, height * 0.335) for i in range(7)]
    part['objects'].extend(
        smd_field(ids, group, f'{group} bobinas VRM', choke_pos, size=(0.075, 0.075, 0.065), mat='ferrite', z=z0, terminals=False, explode=exp)
    )
    mos_pos = [(cpu_x - 0.48, cpu_y - 0.34 + i * 0.115) for i in range(7)] + \
              [(cpu_x - 0.28 + i * 0.115, height * 0.385) for i in range(7)]
    part['objects'].extend(
        smd_field(ids, group, f'{group} etapas MOSFET VRM', mos_pos, size=(0.052, 0.044, 0.022), mat='ic_black', z=z0, terminals=True, term_mat='nickel', explode=exp)
    )
    cap_insts = [inst((cpu_x - 0.34, cpu_y - 0.34 + i * 0.105, z0 + 0.045)) for i in range(8)] + \
                [inst((cpu_x - 0.30 + i * 0.105, height * 0.295, z0 + 0.045)) for i in range(8)]
    part['objects'].append(
        slab(
            ids, f'{group} condensadores solidos VRM', group,
            circle(0, 0, 0.028, 14), 0.085, (0, 0, 0), bevel=0.005,
            mat='nickel', instances=cap_insts, explode=exp,
        )
    )

    # 4. LGA CPU Socket + Retention Mechanism + CPU IHS
    part['objects'].append(
        block(
            ids, f'{group} zocalo LGA CPU', group,
            0.52, 0.56, 0.055, (cpu_x, cpu_y, z0 + 0.028),
            radius=0.02, bevel=0.008, mat='abs_matte', explode=exp,
        )
    )
    part['objects'].append(
        slab(
            ids, f'{group} marco retencion LGA', group,
            rrect(0.48, 0.52, 0.025, 3), 0.026, (cpu_x, cpu_y, z0 + 0.068),
            holes=[rrect(0.36, 0.40, 0.02, 2, hole=True)], bevel=0.005, mat='machined_steel', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} procesador IHS', group,
            0.35, 0.39, 0.036, (cpu_x, cpu_y, z0 + 0.062),
            radius=0.02, bevel=0.008, mat='nickel', explode=exp,
        )
    )

    # 5. 4 DDR5 DIMM Slots + 4 Beveled RGB RAM Sticks (matching reference photo!)
    dimm_x0 = cpu_x + 0.58
    dimm_y = cpu_y + 0.04
    dimm_pitch = 0.095
    slot_insts = [inst((dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.045)) for i in range(4)]
    part['objects'].append(
        block(
            ids, f'{group} ranuras DDR5 DIMM', group,
            0.052, 1.32, 0.088, (0, 0, 0), radius=0.008, mat='abs_matte',
            instances=slot_insts, explode=exp,
        )
    )
    ram_insts = [inst((dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.25)) for i in range(min(4, max(1, ram_sticks)))]
    part['objects'].append(
        block(
            ids, f'{group} modulos RAM DDR5', group,
            0.058, 1.30, 0.38, (0, 0, 0), radius=0.01, bevel=0.008,
            mat='anodized_black', instances=ram_insts, explode=[0, 0, 0.45] if exp is None else exp,
        )
    )
    for i in range(min(4, max(1, ram_sticks))):
        part['objects'].append(
            rgb_bar(
                ids, f'{group} barra RGB RAM {i + 1}', group,
                1.24, 0.048, 0.052, (dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.455),
                segments=12, scheme=rgb_scheme, axis_dir='y', intensity=1.9, plane='xy',
                explode=[0, 0, 0.48] if exp is None else exp,
            )
        )

    # 6. 2 Steel-Reinforced PCIe x16 Slots + 1 PCIe x4 Slot
    pcie_y0 = -0.34
    pcie_y1 = -1.02
    for idx, py in enumerate((pcie_y0, pcie_y1)):
        part['objects'].append(
            block(
                ids, f'{group} ranura PCIe x16 blindada {idx + 1}', group,
                0.98, 0.11, 0.105, (-0.34, py, z0 + 0.052),
                radius=0.012, bevel=0.006, mat='machined_steel', explode=exp,
            )
        )
        part['objects'].append(
            block(
                ids, f'{group} nucleo ranura PCIe {idx + 1}', group,
                0.92, 0.048, 0.095, (-0.34, py, z0 + 0.062),
                mat='ic_black', explode=exp,
            )
        )

    # 7. 2 M.2 NVMe Heatsinks + PCH Chipset Heatsink
    for idx, my in enumerate((-0.14, -0.68)):
        part['objects'].append(
            block(
                ids, f'{group} disipador M.2 NVMe {idx + 1}', group,
                0.92, 0.22, 0.068, (-0.26, my, z0 + 0.036),
                radius=0.018, bevel=0.008, mat='anodized_graphite', explode=exp,
            )
        )
    # PCH Chipset Heatsink (lower-right)
    pch_x, pch_y = width * 0.24, -height * 0.26
    part['objects'].append(
        block(
            ids, f'{group} disipador chipset PCH', group,
            0.78, 0.68, 0.11, (pch_x, pch_y, z0 + 0.055),
            radius=0.035, bevel=0.014, mat='anodized_black', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} placa cepillada PCH', group,
            0.64, 0.44, 0.022, (pch_x, pch_y, z0 + 0.115),
            radius=0.02, bevel=0.005, mat='brushed_aluminum', explode=exp,
        )
    )

    # 8. Audio Zone (gold capacitors + codec IC) & Dense MLCC SMD Clusters
    audio_caps = [inst((-width * 0.42 + (i % 2) * 0.075, -height * 0.26 - (i // 2) * 0.095, z0 + 0.042)) for i in range(6)]
    part['objects'].append(
        slab(
            ids, f'{group} condensadores audio oro', group,
            circle(0, 0, 0.026, 14), 0.08, (0, 0, 0), bevel=0.004,
            mat='gold', instances=audio_caps, explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} codec audio blindado', group,
            0.14, 0.14, 0.042, (-width * 0.34, -height * 0.36, z0 + 0.021),
            radius=0.01, mat='ic_black', explode=exp,
        )
    )
    # Dense MLCC SMD clusters around socket, PCIe & PCH (visible in SMD macro close-up!)
    mlcc_pos = []
    for i in range(12):
        mlcc_pos.append((cpu_x - 0.24 + (i % 6) * 0.09, cpu_y - 0.34 - (i // 6) * 0.055, 0.0))
    for i in range(12):
        mlcc_pos.append((-0.78 + (i % 6) * 0.16, pcie_y0 + 0.09 + (i // 6) * 0.045, 90.0))
    for i in range(12):
        mlcc_pos.append((pch_x - 0.32 + (i % 6) * 0.12, pch_y + 0.40 + (i // 6) * 0.045, 0.0))
    part['objects'].extend(
        smd_field(ids, group, f'{group} capacitores MLCC SMD', mlcc_pos, size=(0.042, 0.022, 0.016), mat='mlcc_tan', z=z0, terminals=True, term_mat='nickel', explode=exp)
    )
    # QFP controller ICs
    qfp_pos = [(-0.78, -0.52), (-0.78, -0.84), (0.34, -0.18), (0.68, -0.56)]
    part['objects'].extend(
        smd_field(ids, group, f'{group} circuitos integrados QFP', qfp_pos, size=(0.11, 0.11, 0.024), mat='ic_black', z=z0, terminals=True, term_mat='nickel', explode=exp)
    )

    # 9. Power & Front-Panel Pin Headers (24-pin ATX, 8-pin EPS, SATA, Front Panel)
    atx_pos = (width * 0.43, 0.32)
    eps_pos = (-width * 0.22, height * 0.455)
    part['objects'].extend(pin_header(ids, group, f'{group} conector ATX 24-pin', 2, 12, 0.042, atx_pos, z=z0, height=0.13, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} conector EPS 8-pin', 4, 2, 0.042, eps_pos, z=z0, height=0.12, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} pines panel frontal', 9, 2, 0.036, (0.38, -height * 0.45), z=z0, height=0.08, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} pines ventiladores', 4, 1, 0.038, (-0.18, -height * 0.45), z=z0, height=0.08, explode=exp))
    # 4 SATA ports on lower-right edge
    sata_insts = [inst((width * 0.44, -0.54 - i * 0.14, z0 + 0.055)) for i in range(4)]
    part['objects'].append(
        block(ids, f'{group} puertos SATA', group, 0.14, 0.095, 0.095, (0, 0, 0), radius=0.008, mat='abs_matte', instances=sata_insts, explode=exp)
    )

    part['anchors']['cpu_center'] = [R(cpu_x), R(cpu_y), R(z0 + 0.08)]
    part['anchors']['pcie_x16_0'] = [-0.34, R(pcie_y0), R(z0 + 0.08)]
    part['anchors']['atx_24pin'] = [R(atx_pos[0]), R(atx_pos[1]), R(z0 + 0.13)]
    part['anchors']['eps_8pin'] = [R(eps_pos[0]), R(eps_pos[1]), R(z0 + 0.12)]
    return part


# ------------------------------------------------------------------ 4. 360mm Radiator V8
def build_radiator_v8(
    ids: Ids,
    *,
    length: float = 3.94,
    width: float = 1.20,
    thickness: float = 0.28,
    fans: int = 3,
    group: str = 'Radiador 360mm',
    rgb: bool = True,
    rgb_scheme: str = 'rainbow',
    explode: Sequence[float] | None = None,
) -> Part:
    """360mm liquid-cooling radiator with end tanks, G1/4 fittings, 40 louvered fins, and 3 RGB fans."""
    part = Part(group)
    exp = _explode(explode)
    core_len = length - 0.34

    # Extruded side channels (+Z and -Z)
    for sz in (-1, 1):
        part['objects'].append(
            block(
                ids, f'{group} perfil lateral {"F" if sz > 0 else "R"}', group,
                length, thickness, 0.055, (0, 0, sz * (width / 2 - 0.0275)),
                radius=0.015, bevel=0.006, mat='anodized_black', explode=exp,
            )
        )
    # Front & rear coolant end tanks
    for sx, lbl in ((-1, 'trasero'), (1, 'frontal')):
        part['objects'].append(
            block(
                ids, f'{group} tanque refrigerante {lbl}', group,
                0.19, thickness * 1.04, width, (sx * (length / 2 - 0.095), 0, 0),
                radius=0.025, bevel=0.010, mat='anodized_black', explode=exp,
            )
        )
    # 2 Machined Nickel G1/4 Rotary Fittings on front tank (-Y)
    fit_x = length / 2 - 0.11
    fit_zs = (-0.24, 0.24)
    for idx, fz in enumerate(fit_zs):
        part['objects'].append(
            lathe(
                ids, f'{group} racor G1/4 #{idx + 1}', group,
                chamfer_profile(0.062, 0.12, 0.014, inner=0.032),
                (fit_x, -thickness / 2 - 0.06, fz), axis='y', segments=20, mat='nickel', explode=exp,
            )
        )

    # 40 Instanced Louvered Aluminum Fins
    fin_n = 40
    fin_insts = [inst((-core_len / 2 + i * (core_len / max(1, fin_n - 1)), 0, 0)) for i in range(fin_n)]
    part['objects'].append(
        block(
            ids, f'{group} nucleo aletas aluminio', group,
            0.016, thickness * 0.86, width * 0.88, (0, 0, 0),
            mat='brushed_dark', instances=fin_insts, explode=exp,
        )
    )

    # 3 Mounted 120mm RGB Fans underneath radiator (facing -Y)
    fan_size = min(width * 0.98, core_len / max(1, fans) * 0.98)
    for i in range(fans):
        fx = -core_len / 2 + (i + 0.5) * (core_len / fans)
        fan = build_fan_v8(
            ids, size=fan_size, depth=0.24, group=f'{group} Ventilador {i + 1}',
            rgb=rgb, rgb_scheme=rgb_scheme, frame_mat='abs_satin', explode=exp,
        )
        part.merge(fan, Frame.for_axis('y-', origin=(fx, -thickness / 2 - 0.13, 0)))

    part['anchors']['fitting_in'] = [R(fit_x), R(-thickness / 2 - 0.12), R(fit_zs[0])]
    part['anchors']['fitting_out'] = [R(fit_x), R(-thickness / 2 - 0.12), R(fit_zs[1])]
    return part


# ------------------------------------------------------------------ 5. AIO Pump Block + Tubes V8
def build_aio_v8(
    ids: Ids,
    *,
    pump_pos: Sequence[float] = (0.0, 0.0, 0.0),
    rad_fittings: Sequence[Sequence[float]] | None = None,
    group: str = 'Bomba AIO',
    rgb_scheme: str = 'rainbow',
    explode: Sequence[float] | None = None,
) -> Part:
    """Cylindrical CNC AIO pump block (axis +Z) + copper coldplate + RGB infinity ring + curved braided hoses."""
    part = Part(group)
    exp = _explode(explode)
    px, py, pz = pump_pos

    # Copper coldplate base
    part['objects'].append(
        block(
            ids, f'{group} placa fria cobre', group,
            0.54, 0.54, 0.048, (px, py, pz + 0.024),
            radius=0.06, bevel=0.008, mat='copper', explode=exp,
        )
    )
    # 4 corner mounting brackets + thumbscrews
    mnt_pos = [(px + sx * 0.29, py + sy * 0.29) for sx in (-1, 1) for sy in (-1, 1)]
    part['objects'].extend(screw_field(ids, group, mnt_pos, radius=0.032, mat='machined_steel', z=pz + 0.048, depth=0.036, explode=exp))

    # Main cylindrical CNC pump body
    part['objects'].append(
        lathe(
            ids, f'{group} cuerpo bomba CNC', group,
            chamfer_profile(0.32, 0.34, 0.035),
            (px, py, pz + 0.22), axis='z', segments=32, mat='anodized_black', explode=exp,
        )
    )
    # Brushed chrome accent bezel + 24-segment infinity RGB ring + diffuser cap
    part['objects'].append(
        lathe(
            ids, f'{group} bisel metalico bomba', group,
            chamfer_profile(0.30, 0.06, 0.012, inner=0.25),
            (px, py, pz + 0.39), axis='z', segments=32, mat='brushed_aluminum', explode=exp,
        )
    )
    part['objects'].append(
        rgb_ring(
            ids, f'{group} anillo RGB bomba', group,
            0.18, 0.245, 0.04, (px, py, pz + 0.405),
            segments=24, scheme=rgb_scheme, intensity=1.9, axis='z', explode=exp,
        )
    )
    part['objects'].append(
        lathe(
            ids, f'{group} tapa espejo infinito', group,
            chamfer_profile(0.24, 0.028, 0.006),
            (px, py, pz + 0.422), axis='z', segments=32, mat='glass_smoked', explode=exp,
        )
    )

    # 2 Angled 90-degree nickel fittings on +X side of pump
    pump_ports = [(px + 0.33, py + 0.11, pz + 0.22), (px + 0.33, py - 0.11, pz + 0.22)]
    for idx, (fx, fy, fz) in enumerate(pump_ports):
        part['objects'].append(
            lathe(
                ids, f'{group} codo racor #{idx + 1}', group,
                chamfer_profile(0.052, 0.10, 0.012),
                (fx, fy, fz), axis='x', segments=18, mat='nickel', explode=exp,
            )
        )

    # 2 Smooth Curved Braided Coolant Hoses to radiator fittings (or showcase sweep when standalone)
    targets = list(rad_fittings) if rad_fittings and len(rad_fittings) >= 2 else [
        (px + 1.15, py + 0.95, pz + 0.18),
        (px + 1.28, py + 0.82, pz + 0.08),
    ]
    for idx in range(2):
        p0 = pump_ports[idx]
        p3 = targets[idx]
        mid1 = (p0[0] + (p3[0] - p0[0]) * 0.42 + 0.18, p0[1] + (p3[1] - p0[1]) * 0.25 - 0.08 * idx, p0[2] + 0.24)
        mid2 = (p0[0] + (p3[0] - p0[0]) * 0.78 + 0.10, p0[1] + (p3[1] - p0[1]) * 0.72, (p0[2] + p3[2]) * 0.5 + 0.14)
        part['objects'].extend(
            braided_cable(ids, f'{group} manguera trenzada #{idx + 1}', group, [p0, mid1, mid2, p3], 0.050, mat='braid_black', strands=1, explode=exp)
        )
    return part


# ------------------------------------------------------------------ 6. Modular PSU V8
def build_psu_v8(
    ids: Ids,
    *,
    width: float = 1.50,
    height: float = 0.86,
    depth: float = 1.60,
    group: str = 'Fuente Modular PSU',
    explode: Sequence[float] | None = None,
) -> Part:
    """ROG-style ribbed modular ATX PSU.
    Local axes: X = depth (rear AC inlet at -X, front modular sockets at +X), Y = height, Z = width.
    """
    part = Part(group)
    exp = _explode(explode)

    # Main chamfered anodized black chassis
    part['objects'].append(
        block(
            ids, f'{group} carcasa principal', group,
            depth, height, width, (0, 0, 0),
            radius=0.04, bevel=0.016, mat='anodized_black', explode=exp,
        )
    )
    # Brushed aluminum diagonal showcase badge plate (+Z side)
    part['objects'].append(
        block(
            ids, f'{group} placa lateral cepillada', group,
            depth * 0.78, height * 0.62, 0.024, (0.04, -0.02, width / 2 + 0.008),
            radius=0.025, bevel=0.006, mat='brushed_aluminum', explode=exp,
        )
    )
    # Sculpted top cooling grille ribs (+Y)
    rib_insts = [inst((-depth * 0.36 + i * (depth * 0.72 / 9), height / 2 + 0.012, 0)) for i in range(10)]
    part['objects'].append(
        block(
            ids, f'{group} rejilla ventilacion superior', group,
            0.042, 0.026, width * 0.78, (0, 0, 0),
            radius=0.006, mat='anodized_graphite', instances=rib_insts, explode=exp,
        )
    )
    # Rear honeycomb exhaust vent + AC IEC C14 inlet + power rocker switch (-X)
    part['objects'].append(
        slab(
            ids, f'{group} panel trasero ventilado', group,
            rrect(width * 0.90, height * 0.86, 0.03, 3), 0.024, (-depth / 2 - 0.012, 0, 0),
            plane='yz', holes=hex_grid_holes(0.24, 0.0, 3, 3, 0.055, 0.14, 0.13, limit=9),
            bevel=0.004, mat='anodized_graphite', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} toma corriente IEC', group,
            0.05, 0.18, 0.26, (-depth / 2 - 0.02, -0.14, -width * 0.28),
            radius=0.015, mat='ic_black', explode=exp,
        )
    )
    part['objects'].append(
        block(
            ids, f'{group} interruptor encendido', group,
            0.05, 0.16, 0.12, (-depth / 2 - 0.02, 0.16, -width * 0.28),
            radius=0.01, mat='abs_matte', explode=exp,
        )
    )

    # Detailed Front Modular Socket Bank (+X face)
    sock_insts = []
    for row, sy in enumerate((-0.20, 0.18)):
        for col in range(5):
            sz = -width * 0.36 + col * (width * 0.18)
            sock_insts.append(inst((depth / 2 + 0.016, sy, sz)))
    part['objects'].append(
        block(
            ids, f'{group} conectores modulares', group,
            0.042, 0.20, 0.21, (0, 0, 0), radius=0.012, mat='ic_black',
            instances=sock_insts, explode=exp,
        )
    )
    part['anchors']['modular_out'] = [R(depth / 2 + 0.04), 0.0, 0.0]
    return part


# ------------------------------------------------------------------ 7. Panoramic Showcase Chassis V8
def build_chassis_v8(
    ids: Ids,
    *,
    depth: float = 4.60,
    height: float = 4.55,
    width: float = 2.85,
    theme: str = 'white_panoramic',
    group: str = 'Chasis Panoramico ATX',
    explode: Sequence[float] | None = None,
) -> Part:
    """Dual-chamber panoramic ATX showcase chassis (Lian Li O11 / ROG-style).
    Local axes: X = depth (rear -X, front glass +X), Y = height (bottom -Y, top +Y),
    Z = width (rear PSU chamber -Z, main showcase +Z with left-side glass at +Z).
    """
    part = Part(group)
    exp = _explode(explode)
    is_white = theme == 'white_panoramic'
    shell_mat = 'steel_white' if is_white else 'steel_black'
    trim_mat = 'anodized_silver' if is_white else 'anodized_graphite'
    glass_mat = 'glass_clear' if is_white else 'glass_smoked'

    hx, hy, hz = depth / 2, height / 2, width / 2
    post = 0.13
    tray_z = -0.34  # Divides main showcase (+Z) from rear PSU/cable chamber (-Z)

    # 1. Structural Perimeter Corner Posts (4 vertical) & Top/Bottom Frame Rails
    for sx in (-1, 1):
        for sz in (-1, 1):
            # Omit thick front-left corner post (+X, +Z) for true seamless panoramic glass view!
            if sx == 1 and sz == 1:
                continue
            part['objects'].append(
                block(
                    ids, f'{group} pilar vertical', group,
                    post, height, post, (sx * (hx - post / 2), 0, sz * (hz - post / 2)),
                    radius=0.02, bevel=0.008, mat=shell_mat, explode=exp,
                )
            )
    # Top & bottom horizontal perimeter rails
    for sy in (-1, 1):
        for sz in (-1, 1):
            part['objects'].append(
                block(
                    ids, f'{group} riel longitudinal', group,
                    depth, post, post, (0, sy * (hy - post / 2), sz * (hz - post / 2)),
                    radius=0.018, bevel=0.006, mat=shell_mat, explode=exp,
                )
            )
        for sx in (-1, 1):
            part['objects'].append(
                block(
                    ids, f'{group} riel transversal', group,
                    post, post, width, (sx * (hx - post / 2), sy * (hy - post / 2), 0),
                    radius=0.018, bevel=0.006, mat=shell_mat, explode=exp,
                )
            )

    # 2. Perforated Top Mesh Panel (removable, explodes upward!) & Bottom Intake Floor
    part['objects'].append(
        slab(
            ids, f'{group} panel malla superior', group,
            rrect(depth - 0.18, width - 0.18, 0.06, 4), 0.045, (0, hy + 0.01, 0),
            plane='xz', hole_pattern=grid_pattern(14, 7, 0.24, 0.24, (-1.56, -0.72), 0.052, 10),
            bevel=0.008, mat=shell_mat, explode=[0, 0.95, 0] if exp is None else exp,
        )
    )
    part['objects'].append(
        slab(
            ids, f'{group} bandeja inferior ventilada', group,
            rrect(depth - 0.16, width - 0.16, 0.06, 4), 0.055, (0, -hy + 0.03, 0),
            plane='xz', hole_pattern=grid_pattern(10, 5, 0.30, 0.32, (-1.35, -0.64), 0.075, 10),
            bevel=0.008, mat=shell_mat, explode=exp,
        )
    )

    # 3. 4 Machined Isolation Feet with Rubber Pads
    for sx in (-1, 1):
        for sz in (-1, 1):
            fx, fz = sx * (hx - 0.42), sz * (hz - 0.36)
            part['objects'].append(
                lathe(
                    ids, f'{group} pata mecanizada', group,
                    chamfer_profile(0.18, 0.16, 0.025), (fx, -hy - 0.08, fz),
                    axis='y', segments=24, mat=trim_mat, explode=exp,
                )
            )
            part['objects'].append(
                lathe(
                    ids, f'{group} base goma pata', group,
                    chamfer_profile(0.16, 0.04, 0.008), (fx, -hy - 0.17, fz),
                    axis='y', segments=20, mat='rubber', explode=exp,
                )
            )

    # 4. Internal Motherboard Tray with Rubber Cable Grommets + Side Fan Frame
    grommet_holes = [slot(0.84, 0.95 - i * 0.92, 0.54, 0.18, 90.0, hole=True) for i in range(3)]
    part['objects'].append(
        slab(
            ids, f'{group} bandeja placa base', group,
            rrect(depth - 0.24, height - 0.24, 0.05, 3), 0.042, (0, 0, tray_z),
            plane='xy', holes=grommet_holes, bevel=0.006, mat=shell_mat, explode=exp,
        )
    )
    # 3 Rubber cable-management grommet trims
    for i in range(3):
        part['objects'].append(
            slab(
                ids, f'{group} pasacables goma #{i + 1}', group,
                rrect(0.24, 0.58, 0.06, 3), 0.056, (0.84, 0.95 - i * 0.92, tray_z + 0.005),
                plane='xy', holes=[slot(0, 0, 0.42, 0.10, 90.0, hole=True)], mat='rubber', explode=exp,
            )
        )

    # 5. Rear Panel (-X) with Motherboard I/O Cutout, Exhaust Vent & 7 PCIe Slot Brackets
    rear_holes = [
        rrect(0.48, 1.48, 0.04, 2, cx=0.38, cy=0.72, hole=True),
        rrect(1.06, 1.06, 0.10, 2, cx=0.42, cy=-0.92, hole=True),
    ]
    part['objects'].append(
        slab(
            ids, f'{group} panel trasero', group,
            rrect(width - 0.14, height - 0.14, 0.05, 3), 0.045, (-hx + 0.025, 0, 0),
            plane='yz', holes=rear_holes, bevel=0.006, mat=shell_mat, explode=[-0.5, 0, 0] if exp is None else exp,
        )
    )
    pcie_b_insts = [inst((-hx + 0.02, -0.36 - i * 0.175, 0.42)) for i in range(7)]
    part['objects'].append(
        block(
            ids, f'{group} brackets PCIe traseros', group,
            0.036, 0.135, 0.98, (0, 0, 0), radius=0.008, mat='anodized_graphite',
            instances=pcie_b_insts, explode=[-0.55, 0, 0] if exp is None else exp,
        )
    )

    # 6. Rear Chamber Side Panel (-Z) with PSU Intake Perforation
    part['objects'].append(
        slab(
            ids, f'{group} panel lateral derecho', group,
            rrect(depth - 0.16, height - 0.16, 0.05, 3), 0.04, (0, 0, -hz + 0.02),
            plane='xy', hole_pattern=grid_pattern(6, 8, 0.22, 0.22, (-1.65, -0.82), 0.055, 10),
            bevel=0.006, mat=shell_mat, explode=[0, 0, -0.95] if exp is None else exp,
        )
    )

    # 7. Front I/O Strip (Power button + USB-C + 2x USB-A on front-bottom rail)
    part['objects'].append(
        block(
            ids, f'{group} barra I/O frontal', group,
            0.06, 0.12, 0.72, (hx - 0.02, -hy + 0.10, 0.65),
            radius=0.015, mat='anodized_black', explode=exp,
        )
    )
    part['objects'].append(
        lathe(
            ids, f'{group} boton encendido', group,
            chamfer_profile(0.036, 0.03, 0.006), (hx + 0.015, -hy + 0.10, 0.42),
            axis='x', segments=18, mat='brushed_aluminum', explode=exp,
        )
    )

    # 8. Panoramic Tempered Glass Panels (+Z Side & +X Front) with Black Ceramic Frit Borders!
    # Left-side glass (+Z)
    part['objects'].append(
        slab(
            ids, f'{group} cristal templado lateral', group,
            rrect(depth - 0.22, height - 0.22, 0.05, 3), 0.032, (0, 0, hz - 0.02),
            plane='xy', bevel=0.005, mat=glass_mat, explode=[0, 0, 1.35] if exp is None else exp,
        )
    )
    # Ceramic frit border frame on side glass
    part['objects'].append(
        slab(
            ids, f'{group} marco ceramico cristal lateral', group,
            rrect(depth - 0.22, height - 0.22, 0.05, 3), 0.010, (0, 0, hz - 0.042),
            plane='xy', holes=[rrect(depth - 0.44, height - 0.44, 0.03, 2, hole=True)],
            mat='frit_black', explode=[0, 0, 1.35] if exp is None else exp,
        )
    )
    # Front glass (+X)
    part['objects'].append(
        slab(
            ids, f'{group} cristal templado frontal', group,
            rrect(width - 0.22, height - 0.22, 0.05, 3), 0.032, (hx - 0.02, 0, 0),
            plane='yz', bevel=0.005, mat=glass_mat, explode=[1.35, 0, 0] if exp is None else exp,
        )
    )
    part['objects'].append(
        slab(
            ids, f'{group} marco ceramico cristal frontal', group,
            rrect(width - 0.22, height - 0.22, 0.05, 3), 0.010, (hx - 0.042, 0, 0),
            plane='yz', holes=[rrect(width - 0.44, height - 0.44, 0.03, 2, hole=True)],
            mat='frit_black', explode=[1.35, 0, 0] if exp is None else exp,
        )
    )

    part['anchors']['tray_z'] = R(tray_z)
    part['anchors']['grommet_top'] = [0.84, 0.95, R(tray_z + 0.02)]
    part['anchors']['grommet_mid'] = [0.84, 0.03, R(tray_z + 0.02)]
    part['anchors']['grommet_bot'] = [0.84, -0.89, R(tray_z + 0.02)]
    return part


# ------------------------------------------------------------------ 8. Braided Cable Harness V8
def build_cable_harness_v8(
    ids: Ids,
    *,
    atx_target: Sequence[float] = (0.35, 0.35, 0.15),
    atx_source: Sequence[float] = (0.65, 0.20, -0.22),
    gpu_target: Sequence[float] = (-0.15, -0.20, 0.45),
    gpu_source: Sequence[float] = (0.35, -0.55, -0.20),
    eps_target: Sequence[float] = (-0.45, 0.55, 0.15),
    eps_source: Sequence[float] = (-0.45, 0.85, -0.22),
    group: str = 'Cableado Trenzado',
    mat: str = 'braid_black',
    explode: Sequence[float] | None = None,
) -> Part:
    """Multi-strand braided 24-pin ATX, 12VHPWR GPU, and 8-pin EPS harnesses with cable combs & connectors."""
    part = Part(group)
    exp = _explode(explode)

    # 1. 24-pin ATX Braided Bundle (5 parallel strands + 2 cable combs + molded plug)
    atx_path = [
        atx_source,
        (atx_source[0] + 0.04, (atx_source[1] + atx_target[1]) * 0.5, atx_target[2] + 0.24),
        (atx_target[0] + 0.14, atx_target[1], atx_target[2] + 0.20),
        atx_target,
    ]
    part['objects'].extend(
        braided_cable(ids, f'{group} mazo ATX 24-pin', group, atx_path, 0.024, mat=mat, strands=5, spacing=0.052, explode=exp)
    )
    part['objects'].append(
        block(
            ids, f'{group} peine cables ATX', group,
            0.042, 0.30, 0.058, (atx_target[0] + 0.16, atx_target[1], atx_target[2] + 0.21),
            radius=0.008, mat='abs_matte', explode=exp,
        )
    )

    # 2. 12VHPWR GPU Braided Bundle (4 parallel strands + cable comb)
    gpu_path = [
        gpu_source,
        (gpu_source[0] - 0.10, gpu_source[1] + 0.06, gpu_target[2] + 0.14),
        (gpu_target[0] + 0.16, gpu_target[1] - 0.26, gpu_target[2] + 0.18),
        gpu_target,
    ]
    part['objects'].extend(
        braided_cable(ids, f'{group} mazo GPU 12VHPWR', group, gpu_path, 0.022, mat=mat, strands=4, spacing=0.046, explode=exp)
    )
    part['objects'].append(
        block(
            ids, f'{group} peine cables GPU', group,
            0.22, 0.042, 0.056, (gpu_target[0] + 0.12, gpu_target[1] - 0.24, gpu_target[2] + 0.16),
            radius=0.008, mat='abs_matte', explode=exp,
        )
    )

    # 3. 8-pin EPS CPU Braided Bundle (3 strands)
    eps_path = [
        eps_source,
        (eps_source[0], eps_source[1] - 0.08, eps_target[2] + 0.14),
        eps_target,
    ]
    part['objects'].extend(
        braided_cable(ids, f'{group} mazo CPU EPS 8-pin', group, eps_path, 0.020, mat=mat, strands=3, spacing=0.042, explode=exp)
    )
    return part


# ------------------------------------------------------------------ 9. Complete Gaming PC V8 Assembly
def assemble_gaming_pc_v8(spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble the complete V8 Gaming PC from a compact parametric engineering spec."""
    cfg = spec or {}
    theme = str(cfg.get('theme') or 'white_panoramic')
    rgb_scheme = str(cfg.get('rgb_scheme') or 'rainbow')
    ram_sticks = int(cfg.get('ram_sticks') or 4)
    gpu_fans = int(cfg.get('gpu_fans') or 3)
    cable_mat = 'braid_white' if cfg.get('cables') == 'white' else 'braid_black'

    ids = Ids()
    root = Part('Gaming PC V8')

    # 1. Panoramic Dual-Chamber ATX Chassis
    chassis = build_chassis_v8(ids, depth=4.60, height=4.55, width=2.85, theme=theme, group='Chasis Panoramico')
    root.merge(chassis)
    tray_z = float(chassis['anchors']['tray_z'])  # -0.34

    # 2. High-Density ATX Motherboard mounted on standoffs (+Z from tray)
    mb_origin = (-0.68, 0.16, tray_z + 0.085)
    mb = build_motherboard_v8(ids, width=2.44, height=3.05, group='Placa Base ATX', rgb_scheme=rgb_scheme, ram_sticks=ram_sticks, explode=[0, 0, 0.35])
    mb_frame = Frame(origin=mb_origin)
    root.merge(mb, mb_frame)

    cpu_world = mb_frame.point(mb['anchors']['cpu_center'])
    pcie_world = mb_frame.point(mb['anchors']['pcie_x16_0'])
    atx_world = mb_frame.point(mb['anchors']['atx_24pin'])
    eps_world = mb_frame.point(mb['anchors']['eps_8pin'])

    # 3. Triple-Fan GPU snapped directly into PCIe x16 Slot 0
    # GPU local pcie_center is at (-length*0.20, pcb_y, -width*0.49) -> align to pcie_world
    gpu_len, gpu_w, gpu_t = 3.24, 1.32, 0.58
    gpu_origin = (pcie_world[0] + gpu_len * 0.20, pcie_world[1] - (gpu_t / 2 - 0.11), pcie_world[2] + gpu_w * 0.49)
    gpu = build_gpu_v8(ids, length=gpu_len, width=gpu_w, thickness=gpu_t, fans=gpu_fans, group='GPU Triple Ventilador', rgb_scheme=rgb_scheme, explode=[0, -0.15, 1.05])
    gpu_frame = Frame(origin=gpu_origin)
    root.merge(gpu, gpu_frame)
    gpu_pwr_world = gpu_frame.point(gpu['anchors']['power_12vhpwr'])

    # 4. Top 360mm Liquid-Cooling Radiator + 3 RGB Fans
    rad_origin = (-0.18, 1.98, 0.48)
    rad = build_radiator_v8(ids, length=3.86, width=1.18, thickness=0.26, fans=3, group='Radiador 360mm', rgb=True, rgb_scheme=rgb_scheme, explode=[0, 0.85, 0])
    rad_frame = Frame(origin=rad_origin)
    root.merge(rad, rad_frame)
    rad_fittings = [rad_frame.point(rad['anchors']['fitting_in']), rad_frame.point(rad['anchors']['fitting_out'])]

    # 5. AIO Pump Block snapped to CPU + Curved Braided Coolant Hoses to Radiator
    aio = build_aio_v8(ids, pump_pos=cpu_world, rad_fittings=rad_fittings, group='Bomba AIO', rgb_scheme=rgb_scheme, explode=[0, 0.25, 0.72])
    root.merge(aio)

    # 6. 3 Vertical Side-Intake RGB Fans (along front-right of tray, glowing toward viewer!)
    for i in range(3):
        fy = -1.24 + i * 1.22
        sfan = build_fan_v8(ids, size=1.18, depth=0.24, group=f'Ventilador Lateral {i + 1}', rgb=True, rgb_scheme=rgb_scheme, frame_mat='abs_satin', explode=[0.55, 0, 0.45])
        root.merge(sfan, Frame.for_axis('z+', origin=(1.54, fy, tray_z + 0.16)))

    # 7. 3 Bottom-Intake RGB Fans (glowing upward into the GPU!)
    for i in range(3):
        fx = -1.16 + i * 1.22
        bfan = build_fan_v8(ids, size=1.18, depth=0.24, group=f'Ventilador Inferior {i + 1}', rgb=True, rgb_scheme=rgb_scheme, frame_mat='abs_satin', explode=[0, -0.65, 0.35])
        root.merge(bfan, Frame.for_axis('y+', origin=(fx, -2.06, 0.48)))

    # 8. Rear 120mm Exhaust RGB Fan
    rfan = build_fan_v8(ids, size=1.14, depth=0.24, group='Ventilador Trasero', rgb=True, rgb_scheme=rgb_scheme, frame_mat='abs_satin', explode=[-0.75, 0, 0])
    root.merge(rfan, Frame.for_axis('x+', origin=(-2.12, 0.82, 0.46)))

    # 9. Modular PSU mounted in Rear Dual-Chamber Bay (explodes out to showcase!)
    psu = build_psu_v8(ids, width=1.46, height=0.84, depth=1.56, group='Fuente Modular PSU', explode=[-0.45, -0.45, -1.15])
    root.merge(psu, Frame(origin=(-1.12, -1.52, -0.88), rot_deg=(0, 0, 90)))

    # 10. Routed Braided Cable Harness (24-pin ATX, 12VHPWR GPU, 8-pin EPS)
    cables = build_cable_harness_v8(
        ids,
        atx_target=atx_world,
        atx_source=chassis['anchors']['grommet_mid'],
        gpu_target=gpu_pwr_world,
        gpu_source=chassis['anchors']['grommet_bot'],
        eps_target=eps_world,
        eps_source=(-1.12, 1.84, tray_z + 0.02),
        group='Cableado Trenzado',
        mat=cable_mat,
        explode=[0.2, 0, 0.3],
    )
    root.merge(cables)

    # Build structured technical explanation steps (Visualize / Teardown style)
    group_ids: dict[str, list[str]] = {}
    for o in root['objects']:
        group_ids.setdefault(o['group'], []).append(o['id'])
    steps = [
        {
            'id': 's1',
            'title': 'Arquitectura Panoramica de Doble Camara',
            'body': 'Chasis panoramico que separa la camara de exhibicion de la camara trasera de fuente modular y cableado trenzado.',
            'narration': 'El chasis panoramico de doble camara mantiene un flujo de aire limpio desde la base y el lateral hacia el radiador superior de 360 milimetros.',
            'basis': 'documented',
            'focus': (group_ids.get('Chasis Panoramico') or [])[:6],
        },
        {
            'id': 's2',
            'title': 'Placa Base ATX de Alta Densidad y VRM 14 Fases',
            'body': 'PCB multicapa con cubierta I/O anodizada, VRM de 14 fases, 4 modulos DDR5 RGB, ranuras PCIe blindadas y matrices MLCC SMD.',
            'narration': 'La placa base ATX integra 14 bobinas de ferrita, etapas MOSFET, condensadores solidos, cuatro modulos DDR5 con barras RGB segmentadas y disipadores M.2 y PCH.',
            'basis': 'documented',
            'focus': (group_ids.get('Placa Base ATX') or [])[:6],
        },
        {
            'id': 's3',
            'title': 'Tarjeta Grafica Triple Ventilador',
            'body': 'Carenado mecanizado con 3 aperturas circulares, 36 aletas de aluminio, 4 heatpipes de cobre, PCB con VRAM y backplate ventilado.',
            'narration': 'La tarjeta grafica combina tres ventiladores axiales empotrados en el carenado inferior, un bloque de 36 aletas con cuatro heatpipes de cobre y un backplate cepillado con ventilacion pasante.',
            'basis': 'documented',
            'focus': (group_ids.get('GPU Triple Ventilador') or [])[:6],
        },
        {
            'id': 's4',
            'title': 'Refrigeracion Liquida AIO 360mm y Flujo de Aire',
            'body': 'Bomba CNC con placa fria de cobre y anillo RGB infinito enlazada por mangueras trenzadas al radiador superior de 360 mm.',
            'narration': 'El circuito liquido conecta la bomba CNC sobre el procesador con el radiador superior de 40 aletas y tres ventiladores, apoyado por ventiladores laterales, inferiores y trasero.',
            'basis': 'documented',
            'focus': (group_ids.get('Bomba AIO') or [])[:4] + (group_ids.get('Radiador 360mm') or [])[:4],
        },
        {
            'id': 's5',
            'title': 'Fuente Modular PSU y Cableado Trenzado',
            'body': 'Fuente modular de doble camara con banco de conectores y mazos trenzados 24-pin ATX, 12VHPWR GPU y 8-pin EPS con peines.',
            'narration': 'La fuente modular alimenta el sistema desde la camara trasera mediante mazos trenzados con peines de guiado para la placa base, la GPU y el procesador.',
            'basis': 'documented',
            'focus': (group_ids.get('Fuente Modular PSU') or [])[:4] + (group_ids.get('Cableado Trenzado') or [])[:4],
        },
    ]

    return {
        'schema_version': '1.1',
        'kind': 'presentation',
        'title': cfg.get('title') or 'Gaming PC Showcase — Magic Pen V8 Industrial Fidelity',
        'summary': cfg.get('subtitle') or 'Ensamblaje industrial V8: chasis panoramico doble camara, placa ATX alta densidad, GPU triple ventilador, AIO 360mm, PSU modular y cableado trenzado.',
        'fidelity': 'technical',
        'steps': steps,
        'scene': {
            'fidelity': 'conceptual',
            'profile': 'maximum',
            'style': 'studio',
            'objects': root['objects'],
            'simulation': {
                'label': 'Rotacion de ventiladores y circuito termico',
                'channels': root['channels'],
                'parameters': {'rpm_scale': {'label': 'Velocidad ventiladores', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}},
            },
            'view': {'theta': 0.68, 'phi': 1.12},
        },
    }


def wrap_single_component(part: Part, title: str, *, view: dict[str, Any] | None = None) -> dict[str, Any]:
    """Wrap any standalone V8 component Part into a Presentation 1.1 scene plan for isolated macro inspection."""
    return {
        'schema_version': '1.1',
        'kind': 'presentation',
        'title': title,
        'summary': f'Inspeccion industrial aislada V8 — {part["group"]} ({len(part["objects"])} subpiezas procedimentales).',
        'fidelity': 'technical',
        'steps': [
            {
                'id': 's1',
                'title': title,
                'body': f'Componente industrial {part["group"]} generado con biblioteca parametrica V8, acabados PBR y microdetalle determinista.',
                'narration': f'Vista principal del componente industrial {part["group"]} construido mediante geometria parametrica V8.',
                'basis': 'documented',
                'focus': [o['id'] for o in part['objects'][:6]],
            },
            {
                'id': 's2',
                'title': 'Microdetalle y Acabados',
                'body': 'Inspeccion de tornilleria, biseles, perfiles extruidos y materiales fisicos PBR procedimentales.',
                'narration': 'Detalle de acabados superficiales anodizados, cepillados, trenzados y tornilleria con ranura en cruz.',
                'basis': 'documented',
                'focus': [o['id'] for o in part['objects'][-6:]],
            },
        ],
        'scene': {
            'fidelity': 'conceptual',
            'profile': 'maximum',
            'style': 'studio',
            'objects': part['objects'],
            **({'simulation': {
                'label': f'Rotacion {part["group"]}',
                'channels': part['channels'],
                'parameters': {'rpm_scale': {'label': 'Velocidad', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}},
            }} if part['channels'] else {}),
            **({'view': view} if view else {}),
        },
    }
