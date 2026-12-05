"""AXX Magic Pen V9 — Black Panoramic Gaming PC Engine (Reference-Locked to original.png).

Faithfully reproduces the locked primary reference photo (assembled black panoramic dual-chamber
ATX tower with 45-degree chamfered corner glass, 10 octagonal infinity-mirror continuous-RGB
aerodynamic fans, white 360mm top radiator + 2 sweeping white braided AIO hoses, horizontal
black GeForce RTX triple-fan GPU with lower silver support bracket, high-density silkscreen
ATX motherboard with dark RAM, rear modular PSU, and black braided cables).
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from backend.spatial.v8_industrial_components import build_cable_harness_v8, build_psu_v8, wrap_single_component
from backend.spatial.v8_primitives import (
    Frame,
    Ids,
    Part,
    R,
    block,
    braided_cable,
    chamfer_profile,
    circle,
    grid_pattern,
    inst,
    lathe,
    pin_header,
    round_poly,
    rrect,
    screw_field,
    slab,
    slot,
    smd_field,
)
from backend.spatial.v9_surface_modeling import build_aerodynamic_fan_v9, build_sculpted_gpu_v9


# ------------------------------------------------------------------ V9 Electronic Microdetail Motherboard
def build_motherboard_v9(
    ids: Ids,
    *,
    width: float = 2.44,
    height: float = 3.05,
    group: str = 'Placa Base ATX V9',
    ram_rgb: bool = False,
    explode: Sequence[float] | None = None,
) -> Part:
    """High-density ATX motherboard with procedural silkscreen PCB (traces/pads/vias/markings)
    and dense functional-region SMD/through-hole microdetail (14-phase VRM, LGA socket,
    4 DDR5 DIMMs, steel PCIe x16 slots, M.2/PCH heatsinks, gold audio caps, QFP ICs, pin headers).
    """
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    pcb_t = 0.024
    z0 = pcb_t / 2

    # 1. Multilayer dark PCB with procedural traces, gold via pads & technical silkscreen
    screw_xy = [
        (-width * 0.46, height * 0.46), (0.0, height * 0.46), (width * 0.46, height * 0.46),
        (-width * 0.46, 0.02), (0.0, 0.02), (width * 0.46, 0.02),
        (-width * 0.46, -height * 0.46), (0.0, -height * 0.46), (width * 0.46, -height * 0.46),
    ]
    part['objects'].append(
        slab(
            ids, f'{group} PCB ATX serigrafiado', group,
            rrect(width, height, 0.04, 3), pcb_t, (0, 0, 0),
            bevel=0.004, mat='pcb_black', pbr={'finish': 'pcb_silkscreen'}, explode=exp,
        )
    )
    part['objects'].extend(screw_field(ids, group, screw_xy, radius=0.026, mat='machined_steel', z=z0, depth=0.014, explode=exp))

    # 2. Rear I/O Armor + Finned VRM Heatsinks + 14-Phase VRM Bank
    io_x, io_y = -width * 0.39, height * 0.24
    cpu_x, cpu_y = -0.10, height * 0.21
    part['objects'].append(
        block(ids, f'{group} cubierta I/O anodizada', group, 0.44, 1.32, 0.34, (io_x, io_y, z0 + 0.17), radius=0.03, bevel=0.015, mat='anodized_black', explode=exp)
    )
    part['objects'].append(
        block(ids, f'{group} placa cepillada I/O', group, 0.34, 0.56, 0.024, (io_x + 0.01, io_y + 0.12, z0 + 0.345), radius=0.02, bevel=0.005, mat='brushed_dark', explode=exp)
    )
    io_ports = [inst((-width * 0.49, io_y - 0.46 + i * 0.22, z0 + 0.14)) for i in range(5)]
    part['objects'].append(
        block(ids, f'{group} puertos traseros I/O', group, 0.14, 0.16, 0.16, (0, 0, 0), radius=0.01, mat='nickel', instances=io_ports, explode=exp)
    )
    part['objects'].append(
        block(ids, f'{group} disipador VRM superior', group, 1.02, 0.24, 0.26, (cpu_x + 0.06, height * 0.42, z0 + 0.13), radius=0.02, bevel=0.012, mat='anodized_graphite', explode=exp)
    )
    vrm_fins = [inst((cpu_x - 0.38 + i * 0.088, height * 0.42, z0 + 0.27)) for i in range(11)]
    part['objects'].append(
        block(ids, f'{group} aletas VRM superior', group, 0.024, 0.22, 0.08, (0, 0, 0), mat='brushed_aluminum', instances=vrm_fins, explode=exp)
    )
    part['objects'].append(
        block(ids, f'{group} disipador VRM izquierdo', group, 0.22, 0.84, 0.28, (cpu_x - 0.56, cpu_y, z0 + 0.14), radius=0.02, bevel=0.012, mat='anodized_graphite', explode=exp)
    )
    choke_pos = [(cpu_x - 0.41, cpu_y - 0.34 + i * 0.115) for i in range(7)] + [(cpu_x - 0.28 + i * 0.115, height * 0.335) for i in range(7)]
    part['objects'].extend(smd_field(ids, group, f'{group} bobinas ferrita VRM', choke_pos, size=(0.075, 0.075, 0.065), mat='ferrite', z=z0, terminals=False, explode=exp))
    mos_pos = [(cpu_x - 0.48, cpu_y - 0.34 + i * 0.115) for i in range(7)] + [(cpu_x - 0.28 + i * 0.115, height * 0.385) for i in range(7)]
    part['objects'].extend(smd_field(ids, group, f'{group} etapas MOSFET VRM', mos_pos, size=(0.052, 0.044, 0.022), mat='ic_black', z=z0, terminals=True, term_mat='nickel', explode=exp))
    cap_insts = [inst((cpu_x - 0.34, cpu_y - 0.34 + i * 0.105, z0 + 0.045)) for i in range(8)] + [inst((cpu_x - 0.30 + i * 0.105, height * 0.295, z0 + 0.045)) for i in range(8)]
    part['objects'].append(
        slab(ids, f'{group} condensadores solidos VRM', group, circle(0, 0, 0.028, 14), 0.085, (0, 0, 0), bevel=0.005, mat='nickel', instances=cap_insts, explode=exp)
    )

    # 3. LGA CPU Socket + IHS
    part['objects'].append(block(ids, f'{group} zocalo LGA CPU', group, 0.52, 0.56, 0.055, (cpu_x, cpu_y, z0 + 0.028), radius=0.02, bevel=0.008, mat='abs_matte', explode=exp))
    part['objects'].append(
        slab(ids, f'{group} marco retencion LGA', group, rrect(0.48, 0.52, 0.025, 3), 0.026, (cpu_x, cpu_y, z0 + 0.068),
             holes=[rrect(0.36, 0.40, 0.02, 2, hole=True)], bevel=0.005, mat='machined_steel', explode=exp)
    )
    part['objects'].append(block(ids, f'{group} procesador IHS', group, 0.35, 0.39, 0.036, (cpu_x, cpu_y, z0 + 0.062), radius=0.02, bevel=0.008, mat='nickel', explode=exp))

    # 4. 4 DDR5 DIMM Slots + 4 Stealth Black DDR5 RAM Modules (matching the original black PC photo!)
    dimm_x0 = cpu_x + 0.58
    dimm_y = cpu_y + 0.04
    dimm_pitch = 0.095
    slot_insts = [inst((dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.045)) for i in range(4)]
    part['objects'].append(block(ids, f'{group} ranuras DDR5 DIMM', group, 0.052, 1.32, 0.088, (0, 0, 0), radius=0.008, mat='abs_matte', instances=slot_insts, explode=exp))
    ram_insts = [inst((dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.25)) for i in range(4)]
    part['objects'].append(
        block(ids, f'{group} modulos RAM DDR5 negros', group, 0.058, 1.30, 0.38, (0, 0, 0), radius=0.01, bevel=0.008,
              mat='anodized_black', instances=ram_insts, explode=[0, 0, 0.45] if exp is None else exp)
    )
    ram_top_insts = [inst((dimm_x0 + i * dimm_pitch, dimm_y, z0 + 0.448)) for i in range(4)]
    if ram_rgb:
        part['objects'].append(
            block(ids, f'{group} difusores RGB RAM', group, 0.046, 1.24, 0.042, (0, 0, 0), radius=0.01,
                  mat='rgb', color='#ffffff', pbr={'emissive_intensity': 1.5, 'rgb_gradient': 'rainbow_linear'},
                  instances=ram_top_insts, explode=[0, 0, 0.48] if exp is None else exp)
        )
    else:
        part['objects'].append(
            block(ids, f'{group} lomo aluminio RAM', group, 0.044, 1.24, 0.024, (0, 0, 0), radius=0.008,
                  mat='brushed_dark', instances=ram_top_insts, explode=[0, 0, 0.48] if exp is None else exp)
        )

    # 5. 2 Steel-Reinforced PCIe x16 Slots + M.2 & PCH Heatsinks
    pcie_y0, pcie_y1 = -0.34, -1.02
    for idx, py in enumerate((pcie_y0, pcie_y1)):
        part['objects'].append(block(ids, f'{group} ranura PCIe x16 blindada {idx + 1}', group, 0.98, 0.11, 0.105, (-0.34, py, z0 + 0.052), radius=0.012, bevel=0.006, mat='machined_steel', explode=exp))
        part['objects'].append(block(ids, f'{group} nucleo ranura PCIe {idx + 1}', group, 0.92, 0.048, 0.095, (-0.34, py, z0 + 0.062), mat='ic_black', explode=exp))
    for idx, my in enumerate((-0.14, -0.68)):
        part['objects'].append(block(ids, f'{group} disipador M.2 NVMe {idx + 1}', group, 0.92, 0.22, 0.068, (-0.26, my, z0 + 0.036), radius=0.018, bevel=0.008, mat='anodized_graphite', explode=exp))
    pch_x, pch_y = width * 0.24, -height * 0.26
    part['objects'].append(block(ids, f'{group} disipador chipset PCH', group, 0.78, 0.68, 0.11, (pch_x, pch_y, z0 + 0.055), radius=0.035, bevel=0.014, mat='anodized_black', explode=exp))
    part['objects'].append(block(ids, f'{group} placa cepillada PCH', group, 0.64, 0.44, 0.022, (pch_x, pch_y, z0 + 0.115), radius=0.02, bevel=0.005, mat='brushed_aluminum', explode=exp))

    # 6. Dense Functional Electronic Regions (Audio Gold Caps + 60 MLCCs + Resistors + QFP ICs + Headers)
    audio_caps = [inst((-width * 0.42 + (i % 2) * 0.075, -height * 0.26 - (i // 2) * 0.095, z0 + 0.042)) for i in range(6)]
    part['objects'].append(slab(ids, f'{group} condensadores audio oro', group, circle(0, 0, 0.026, 14), 0.08, (0, 0, 0), bevel=0.004, mat='gold', instances=audio_caps, explode=exp))
    mlcc_pos = (
        [(cpu_x - 0.26 + (i % 6) * 0.09, cpu_y - 0.34 - (i // 6) * 0.052, 0.0) for i in range(18)]
        + [(-0.82 + (i % 7) * 0.14, pcie_y0 + 0.09 + (i // 7) * 0.044, 90.0) for i in range(14)]
        + [(pch_x - 0.34 + (i % 6) * 0.12, pch_y + 0.40 + (i // 6) * 0.044, 0.0) for i in range(18)]
        + [(dimm_x0 + 0.44, dimm_y - 0.48 + i * 0.11, 0.0) for i in range(10)]
    )
    part['objects'].extend(smd_field(ids, group, f'{group} capacitores MLCC SMD', mlcc_pos, size=(0.042, 0.022, 0.016), mat='mlcc_tan', z=z0, terminals=True, term_mat='nickel', explode=exp))
    qfp_pos = [(-0.78, -0.52), (-0.78, -0.84), (0.34, -0.18), (0.68, -0.56), (-0.86, -1.24), (0.04, -1.24)]
    part['objects'].extend(smd_field(ids, group, f'{group} circuitos integrados QFP', qfp_pos, size=(0.11, 0.11, 0.024), mat='ic_black', z=z0, terminals=True, term_mat='nickel', explode=exp))

    atx_pos = (width * 0.43, 0.32)
    eps_pos = (-width * 0.22, height * 0.455)
    part['objects'].extend(pin_header(ids, group, f'{group} conector ATX 24-pin', 2, 12, 0.042, atx_pos, z=z0, height=0.13, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} conector EPS 8-pin', 4, 2, 0.042, eps_pos, z=z0, height=0.12, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} pines panel frontal', 9, 2, 0.036, (0.38, -height * 0.45), z=z0, height=0.08, explode=exp))
    part['objects'].extend(pin_header(ids, group, f'{group} pines ventiladores', 4, 1, 0.038, (-0.18, -height * 0.45), z=z0, height=0.08, explode=exp))
    sata_insts = [inst((width * 0.44, -0.54 - i * 0.14, z0 + 0.055)) for i in range(4)]
    part['objects'].append(block(ids, f'{group} puertos SATA', group, 0.14, 0.095, 0.095, (0, 0, 0), radius=0.008, mat='abs_matte', instances=sata_insts, explode=exp))

    part['anchors']['cpu_center'] = [R(cpu_x), R(cpu_y), R(z0 + 0.08)]
    part['anchors']['pcie_x16_0'] = [-0.34, R(pcie_y0), R(z0 + 0.08)]
    part['anchors']['atx_24pin'] = [R(atx_pos[0]), R(atx_pos[1]), R(z0 + 0.13)]
    part['anchors']['eps_8pin'] = [R(eps_pos[0]), R(eps_pos[1]), R(z0 + 0.12)]
    return part


# ------------------------------------------------------------------ V9 White 360mm Radiator + Lofted RGB Fans
def build_radiator_v9(
    ids: Ids,
    *,
    length: float = 3.88,
    width: float = 1.18,
    thickness: float = 0.28,
    fans: int = 3,
    shell_mat: str = 'steel_white',
    group: str = 'Radiador 360mm Blanco V9',
    explode: Sequence[float] | None = None,
) -> Part:
    """White 360mm radiator (matching original.png) with 40 aluminum fins, nickel G1/4 fittings,
    and 3 aerodynamic continuous-RGB infinity fans mounted underneath."""
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    core_len = length - 0.34

    for sz in (-1, 1):
        part['objects'].append(block(ids, f'{group} perfil lateral {"F" if sz > 0 else "R"}', group, length, thickness, 0.055, (0, 0, sz * (width / 2 - 0.0275)), radius=0.015, bevel=0.006, mat=shell_mat, explode=exp))
    for sx, lbl in ((-1, 'trasero'), (1, 'frontal')):
        part['objects'].append(block(ids, f'{group} tanque refrigerante {lbl}', group, 0.19, thickness * 1.04, width, (sx * (length / 2 - 0.095), 0, 0), radius=0.025, bevel=0.010, mat=shell_mat, explode=exp))
    fit_x = length / 2 - 0.11
    fit_zs = (-0.22, 0.22)
    for idx, fz in enumerate(fit_zs):
        part['objects'].append(lathe(ids, f'{group} racor G1/4 #{idx + 1}', group, chamfer_profile(0.062, 0.12, 0.014, inner=0.032), (fit_x, -thickness / 2 - 0.06, fz), axis='y', segments=20, mat='nickel', explode=exp))

    fin_n = 40
    fin_insts = [inst((-core_len / 2 + i * (core_len / (fin_n - 1)), 0, 0)) for i in range(fin_n)]
    part['objects'].append(block(ids, f'{group} nucleo aletas aluminio', group, 0.016, thickness * 0.86, width * 0.88, (0, 0, 0), mat='brushed_aluminum', instances=fin_insts, explode=exp))

    fan_size = min(width * 0.98, core_len / max(1, fans) * 0.98)
    for i in range(fans):
        fx = -core_len / 2 + (i + 0.5) * (core_len / fans)
        fan = build_aerodynamic_fan_v9(ids, size=fan_size, depth=0.24, group=f'{group} Ventilador {i + 1}', rgb=True, frame_mat='abs_satin', explode=exp)
        part.merge(fan, Frame.for_axis('y-', origin=(fx, -thickness / 2 - 0.13, 0)))

    part['anchors']['fitting_in'] = [R(fit_x), R(-thickness / 2 - 0.12), R(fit_zs[0])]
    part['anchors']['fitting_out'] = [R(fit_x), R(-thickness / 2 - 0.12), R(fit_zs[1])]
    return part


# ------------------------------------------------------------------ V9 White-Tubed Infinity AIO Pump
def build_aio_v9(
    ids: Ids,
    *,
    pump_pos: Sequence[float] = (0.0, 0.0, 0.0),
    rad_fittings: Sequence[Sequence[float]] | None = None,
    tube_mat: str = 'braid_white',
    group: str = 'Bomba AIO Infinita V9',
    explode: Sequence[float] | None = None,
) -> Part:
    """White/silver circular infinity-mirror AIO pump with continuous rainbow halo and 2 sweeping white braided hoses."""
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    px, py, pz = pump_pos

    part['objects'].append(block(ids, f'{group} placa fria cobre', group, 0.54, 0.54, 0.048, (px, py, pz + 0.024), radius=0.06, bevel=0.008, mat='copper', explode=exp))
    mnt_pos = [(px + sx * 0.29, py + sy * 0.29) for sx in (-1, 1) for sy in (-1, 1)]
    part['objects'].extend(screw_field(ids, group, mnt_pos, radius=0.030, mat='machined_steel', z=pz + 0.048, depth=0.032, explode=exp))
    part['objects'].append(lathe(ids, f'{group} cuerpo bomba CNC', group, chamfer_profile(0.32, 0.34, 0.038), (px, py, pz + 0.22), axis='z', segments=32, mat='steel_white', explode=exp))
    part['objects'].append(lathe(ids, f'{group} bisel cromado bomba', group, chamfer_profile(0.30, 0.055, 0.012, inner=0.25), (px, py, pz + 0.39), axis='z', segments=32, mat='brushed_aluminum', explode=exp))
    # Continuous smooth rainbow infinity-mirror front face
    part['objects'].append(
        slab(ids, f'{group} anillo RGB infinito continuo', group, circle(0, 0, 0.255, 32), 0.035, (px, py, pz + 0.405),
             holes=[circle(0, 0, 0.145, 24, hole=True)], bevel=0.006, mat='rgb', color='#ffffff',
             pbr={'emissive_intensity': 1.75, 'roughness': 0.14, 'clearcoat': 0.9, 'rgb_gradient': 'rainbow_radial'}, explode=exp)
    )
    part['objects'].append(lathe(ids, f'{group} cristal espejo infinito', group, chamfer_profile(0.25, 0.024, 0.005), (px, py, pz + 0.422), axis='z', segments=32, mat='glass_clear', pbr={'thickness': 0.04, 'opacity': 0.26}, explode=exp))

    pump_ports = [(px + 0.32, py + 0.11, pz + 0.22), (px + 0.32, py - 0.11, pz + 0.22)]
    for idx, (fx, fy, fz) in enumerate(pump_ports):
        part['objects'].append(lathe(ids, f'{group} racor 90 grados #{idx + 1}', group, chamfer_profile(0.052, 0.10, 0.012), (fx, fy, fz), axis='x', segments=18, mat='nickel', explode=exp))

    targets = list(rad_fittings) if rad_fittings and len(rad_fittings) >= 2 else [(px + 1.25, py + 0.95, pz + 0.22), (px + 1.40, py + 0.82, pz + 0.10)]
    for idx in range(2):
        p0, p3 = pump_ports[idx], targets[idx]
        pts = []
        for k in range(8):
            t = k / 7.0
            # Graceful smooth S-curve sweep matching original.png white braided AIO hoses
            s = t * t * (3 - 2 * t)
            x = p0[0] + (p3[0] - p0[0]) * t + math.sin(t * math.pi) * (0.28 + 0.06 * idx)
            y = p0[1] + (p3[1] - p0[1]) * (s ** 1.15) - math.sin(t * math.pi) * (0.14 + 0.08 * idx)
            z = p0[2] + (p3[2] - p0[2]) * t + math.sin(t * math.pi) * (0.42 + 0.05 * idx)
            pts.append((x, y, z))
        part['objects'].extend(braided_cable(ids, f'{group} manguera trenzada blanca #{idx + 1}', group, pts, 0.056, mat=tube_mat, strands=1, explode=exp))
    return part


# ------------------------------------------------------------------ V9 Black Panoramic 45-Deg Corner Chassis
def build_black_panoramic_chassis_v9(
    ids: Ids,
    *,
    depth: float = 4.65,
    height: float = 4.55,
    width: float = 2.90,
    group: str = 'Chasis Panoramico Negro V9',
    explode: Sequence[float] | None = None,
) -> Part:
    """Black panoramic dual-chamber showcase ATX tower with 45-degree chamfered corner tempered glass
    (3-pane fish-tank: left glass + 45-deg beveled corner glass + front glass), matching original.png!
    """
    part = Part(group)
    exp = [R(x, 3) for x in explode] if explode is not None else None
    hx, hy, hz = depth / 2, height / 2, width / 2
    cham = 0.58  # 45-degree chamfered corner at (+hx, +hz)
    post = 0.14
    tray_z = -0.34

    # Chamfered top & bottom silhouette matching 45-degree corner glass!
    chassis_plan = round_poly([
        [-hx, -hz], [hx, -hz], [hx, hz - cham], [hx - cham, hz], [-hx, hz],
    ], 0.05, seg=2)

    # 1. Chamfered Black Powder-Coated Top Cap (with perforated mesh) & Bottom Plinth
    part['objects'].append(
        slab(ids, f'{group} techo negro perforado', group, chassis_plan, 0.16, (0, hy - 0.06, 0),
             plane='xz', hole_pattern=grid_pattern(12, 6, 0.26, 0.26, (-1.50, -0.65), 0.052, 10),
             bevel=0.016, mat='steel_black', explode=[0, 0.95, 0] if exp is None else exp)
    )
    part['objects'].append(
        slab(ids, f'{group} base negra ventilada', group, chassis_plan, 0.18, (0, -hy + 0.07, 0),
             plane='xz', hole_pattern=grid_pattern(10, 5, 0.30, 0.30, (-1.35, -0.60), 0.070, 10),
             bevel=0.016, mat='steel_black', explode=exp)
    )

    # 2. Structural Corner Posts (rear-left, rear-right, front-right — seamless panoramic glass on front-left!)
    for px, pz in ((-hx + post / 2, -hz + post / 2), (-hx + post / 2, hz - post / 2), (hx - post / 2, -hz + post / 2)):
        part['objects'].append(block(ids, f'{group} pilar estructural', group, post, height - 0.16, post, (px, 0, pz), radius=0.02, bevel=0.008, mat='steel_black', explode=exp))

    # 3. 4 Black Machined Feet with Rubber Pads
    for sx in (-1, 1):
        for sz in (-1, 1):
            fx, fz = sx * (hx - 0.56), sz * (hz - 0.44)
            part['objects'].append(lathe(ids, f'{group} pata negra', group, chamfer_profile(0.20, 0.16, 0.025), (fx, -hy - 0.08, fz), axis='y', segments=24, mat='anodized_black', explode=exp))
            part['objects'].append(lathe(ids, f'{group} goma pata', group, chamfer_profile(0.18, 0.04, 0.008), (fx, -hy - 0.17, fz), axis='y', segments=20, mat='rubber', explode=exp))

    # 4. Internal Black Motherboard Tray with Vertical Stadium Cable Grommets
    grommet_holes = [slot(0.84, 0.95 - i * 0.92, 0.54, 0.18, 90.0, hole=True) for i in range(3)]
    part['objects'].append(
        slab(ids, f'{group} bandeja placa base', group, rrect(depth - 0.30, height - 0.30, 0.05, 3), 0.042, (-0.06, 0, tray_z),
             plane='xy', holes=grommet_holes, bevel=0.006, mat='steel_black', explode=exp)
    )
    for i in range(3):
        part['objects'].append(
            slab(ids, f'{group} pasacables goma #{i + 1}', group, rrect(0.24, 0.58, 0.06, 3), 0.056, (0.78, 0.95 - i * 0.92, tray_z + 0.005),
                 plane='xy', holes=[slot(0, 0, 0.42, 0.10, 90.0, hole=True)], mat='rubber', explode=exp)
        )

    # 5. Rear Panel (-X) with I/O Cutout & 7 PCIe Brackets + Right Chamber Panel (-Z)
    rear_holes = [rrect(0.48, 1.48, 0.04, 2, cx=0.38, cy=0.72, hole=True), rrect(1.06, 1.06, 0.10, 2, cx=0.42, cy=-0.92, hole=True)]
    part['objects'].append(
        slab(ids, f'{group} panel trasero', group, rrect(width - 0.18, height - 0.24, 0.05, 3), 0.045, (-hx + 0.025, 0, 0),
             plane='yz', holes=rear_holes, bevel=0.006, mat='steel_black', explode=[-0.5, 0, 0] if exp is None else exp)
    )
    pcie_b = [inst((-hx + 0.02, -0.36 - i * 0.175, 0.42)) for i in range(7)]
    part['objects'].append(block(ids, f'{group} brackets PCIe traseros', group, 0.036, 0.135, 0.98, (0, 0, 0), radius=0.008, mat='anodized_graphite', instances=pcie_b, explode=[-0.55, 0, 0] if exp is None else exp))
    part['objects'].append(
        slab(ids, f'{group} panel lateral derecho', group, rrect(depth - 0.20, height - 0.24, 0.05, 3), 0.04, (0, 0, -hz + 0.02),
             plane='xy', hole_pattern=grid_pattern(6, 8, 0.22, 0.22, (-1.65, -0.82), 0.055, 10),
             bevel=0.006, mat='steel_black', explode=[0, 0, -0.95] if exp is None else exp)
    )

    # 6. 3-Pane Optical Tempered Glass: Left (+Z), 45-Deg Chamfered Corner, and Front (+X) + Crisp Corner Seam Rails
    glass_h = height - 0.34
    left_w = depth - cham - 0.16
    front_w = width - cham - 0.16
    corner_w = math.hypot(cham, cham) - 0.04
    glass_pbr = {'transmission': 0.90, 'roughness': 0.018, 'ior': 1.52, 'thickness': 0.09, 'opacity': 0.22, 'clearcoat': 1.0}

    # Left optical tempered glass (+Z)
    part['objects'].append(
        slab(ids, f'{group} cristal templado lateral', group, rrect(left_w, glass_h, 0.03, 2), 0.028, (-cham / 2, 0, hz - 0.02),
             plane='xy', bevel=0.005, mat='glass_clear', pbr=glass_pbr, explode=[0, 0, 1.35] if exp is None else exp)
    )
    # 45-degree chamfered corner optical tempered glass + thin vertical seam gaskets (makes 3-pane glass unmistakable!)
    part['objects'].append(
        slab(ids, f'{group} cristal templado esquina 45', group, rrect(corner_w, glass_h, 0.02, 2), 0.028, (hx - cham / 2, 0, hz - cham / 2),
             plane='xy', extra_rot=(0, 45, 0), bevel=0.005, mat='glass_clear', pbr=glass_pbr, explode=[0.95, 0, 0.95] if exp is None else exp)
    )
    for sx, sz, lbl in ((hx - cham, hz - 0.02, 'izq'), (hx - 0.02, hz - cham, 'der')):
        part['objects'].append(
            block(ids, f'{group} junta vertical cristal {lbl}', group, 0.032, glass_h, 0.032, (sx, 0, sz),
                  radius=0.008, mat='anodized_graphite', explode=[0.85, 0, 0.85] if exp is None else exp)
        )
    # Front optical tempered glass (+X)
    part['objects'].append(
        slab(ids, f'{group} cristal templado frontal', group, rrect(front_w, glass_h, 0.03, 2), 0.028, (hx - 0.02, 0, -cham / 2),
             plane='yz', bevel=0.005, mat='glass_clear', pbr=glass_pbr, explode=[1.35, 0, 0] if exp is None else exp)
    )

    part['anchors']['tray_z'] = R(tray_z)
    part['anchors']['grommet_mid'] = [0.78, 0.03, R(tray_z + 0.02)]
    part['anchors']['grommet_bot'] = [0.78, -0.89, R(tray_z + 0.02)]
    return part


# ------------------------------------------------------------------ Complete Gaming PC V9 Assembly
def assemble_gaming_pc_v9(spec: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble the complete Reference-Locked Gaming PC V9 (assembled black panoramic 45-deg glass,
    10 lofted-blade continuous-RGB infinity fans, white 360mm top radiator + white braided hoses,
    sculpted RTX GPU + silver support bracket, high-density silkscreen ATX motherboard)."""
    cfg = spec or {}
    ids = Ids()
    root = Part('Gaming PC V9')

    # 1. Black Panoramic 45-Deg Corner-Glass Chassis
    chassis = build_black_panoramic_chassis_v9(ids, group='Chasis Panoramico Negro V9')
    root.merge(chassis)
    tray_z = float(chassis['anchors']['tray_z'])

    # 2. High-Density Silkscreen ATX Motherboard (dark stealth RAM matching original.png)
    mb_origin = (-0.70, 0.14, tray_z + 0.085)
    mb = build_motherboard_v9(ids, group='Placa Base ATX V9', ram_rgb=bool(cfg.get('ram_rgb', False)), explode=[0, 0, 0.35])
    mb_frame = Frame(origin=mb_origin)
    root.merge(mb, mb_frame)

    cpu_world = mb_frame.point(mb['anchors']['cpu_center'])
    pcie_world = mb_frame.point(mb['anchors']['pcie_x16_0'])
    atx_world = mb_frame.point(mb['anchors']['atx_24pin'])
    eps_world = mb_frame.point(mb['anchors']['eps_8pin'])

    # 3. Sculpted GeForce RTX Triple-Fan GPU + Lower Silver Anti-Sag Support Bracket
    gpu_len, gpu_w, gpu_t = 3.22, 1.30, 0.54
    gpu_origin = (pcie_world[0] + gpu_len * 0.20, pcie_world[1] - (gpu_t / 2 - 0.105), pcie_world[2] + gpu_w * 0.48)
    gpu = build_sculpted_gpu_v9(ids, length=gpu_len, width=gpu_w, thickness=gpu_t, fans=3, group='Tarjeta Grafica RTX V9', include_support_bracket=True, explode=[0, -0.15, 1.05])
    gpu_frame = Frame(origin=gpu_origin)
    root.merge(gpu, gpu_frame)
    gpu_pwr_world = gpu_frame.point(gpu['anchors']['power_12vhpwr'])

    # 4. White 360mm Top Radiator + 3 Continuous-RGB Lofted Fans
    rad_origin = (-0.16, 1.94, 0.46)
    rad = build_radiator_v9(ids, length=3.84, width=1.16, thickness=0.26, fans=3, shell_mat='steel_white', group='Radiador 360mm Blanco V9', explode=[0, 0.85, 0])
    rad_frame = Frame(origin=rad_origin)
    root.merge(rad, rad_frame)
    rad_fittings = [rad_frame.point(rad['anchors']['fitting_in']), rad_frame.point(rad['anchors']['fitting_out'])]

    # 5. White/Silver Circular Infinity AIO Pump + 2 Sweeping White Braided Hoses
    aio = build_aio_v9(ids, pump_pos=cpu_world, rad_fittings=rad_fittings, tube_mat='braid_white', group='Bomba AIO Infinita V9', explode=[0, 0.25, 0.72])
    root.merge(aio)

    # 6. 3 Vertical Side Infinity RGB Fans (glowing toward viewer!)
    for i in range(3):
        fy = -1.24 + i * 1.22
        sfan = build_aerodynamic_fan_v9(ids, size=1.18, depth=0.24, group=f'Ventilador Lateral {i + 1}', rgb=True, frame_mat='abs_satin', explode=[0.55, 0, 0.45])
        root.merge(sfan, Frame.for_axis('z+', origin=(1.46, fy, tray_z + 0.16)))

    # 7. 3 Bottom-Intake Infinity RGB Fans (glowing upward into the GPU!)
    for i in range(3):
        fx = -1.16 + i * 1.22
        bfan = build_aerodynamic_fan_v9(ids, size=1.18, depth=0.24, group=f'Ventilador Inferior {i + 1}', rgb=True, frame_mat='abs_satin', explode=[0, -0.65, 0.35])
        root.merge(bfan, Frame.for_axis('y+', origin=(fx, -2.02, 0.46)))

    # 8. Rear 120mm Exhaust Infinity RGB Fan
    rfan = build_aerodynamic_fan_v9(ids, size=1.14, depth=0.24, group='Ventilador Trasero', rgb=True, frame_mat='abs_satin', explode=[-0.75, 0, 0])
    root.merge(rfan, Frame.for_axis('x+', origin=(-2.14, 0.82, 0.46)))

    # 9. Modular PSU in Rear Dual-Chamber Bay + Black Braided Cable Harness
    psu = build_psu_v8(ids, width=1.46, height=0.84, depth=1.56, group='Fuente Modular PSU', explode=[-0.45, -0.45, -1.15])
    root.merge(psu, Frame(origin=(-1.12, -1.52, -0.90), rot_deg=(0, 0, 90)))

    cables = build_cable_harness_v8(
        ids,
        atx_target=atx_world,
        atx_source=chassis['anchors']['grommet_mid'],
        gpu_target=gpu_pwr_world,
        gpu_source=chassis['anchors']['grommet_bot'],
        eps_target=eps_world,
        eps_source=(-1.12, 1.84, tray_z + 0.02),
        group='Cableado Trenzado',
        mat='braid_black',
        explode=[0.2, 0, 0.3],
    )
    root.merge(cables)

    group_ids: dict[str, list[str]] = {}
    for o in root['objects']:
        group_ids.setdefault(o['group'], []).append(o['id'])

    steps = [
        {
            'id': 's1', 'title': 'Chasis Panoramico Negro con Cristal en Esquina a 45 Grados',
            'body': 'Torre panoramica negra de doble camara con tres paneles de cristal templado optico (lateral, esquina a 45° y frontal).',
            'narration': 'El chasis panoramico negro reproduce la configuracion ensamblada de la fotografia original con cristal templado optico de tres paneles y esquina biselada a 45 grados.',
            'basis': 'observed', 'focus': (group_ids.get('Chasis Panoramico Negro V9') or [])[:6],
        },
        {
            'id': 's2', 'title': '10 Ventiladores Aerodinamicos con Difusion RGB Continua',
            'body': 'Aspas aerodinamicas curvas con torsion progresiva (op=blade), marco octogonal, espejo infinito central y tiras laterales continuas.',
            'narration': 'Diez ventiladores con aspas aerodinamicas de perfil curvo y difusion RGB continua generan el flujo de aire desde la base y el lateral hacia el radiador superior y el escape trasero.',
            'basis': 'observed', 'focus': (group_ids.get('Ventilador Lateral 1') or [])[:3] + (group_ids.get('Ventilador Inferior 1') or [])[:3],
        },
        {
            'id': 's3', 'title': 'Radiador Superior Blanco 360mm y Bomba AIO Infinita',
            'body': 'Radiador blanco de 360 mm con 40 aletas de aluminio conectado mediante dos mangueras trenzadas blancas a la bomba circular con espejo infinito.',
            'narration': 'El radiador superior blanco de 360 milimetros y sus dos mangueras trenzadas blancas en curva S enlazan directamente con la bomba circular sobre el procesador.',
            'basis': 'observed', 'focus': (group_ids.get('Radiador 360mm Blanco V9') or [])[:4] + (group_ids.get('Bomba AIO Infinita V9') or [])[:4],
        },
        {
            'id': 's4', 'title': 'Tarjeta Grafica RTX Esculpida y Soporte Inferior Antisag',
            'body': 'Carenado hexagonal esculpido con 3 ventiladores empotrados, 36 aletas, 4 heatpipes de cobre, barra RGB difusa y soporte inferior plateado.',
            'narration': 'La tarjeta grafica horizontal combina un carenado esculpido con tres ventiladores aerodinamicos, backplate cepillado ventilado y soporte inferior plateado.',
            'basis': 'observed', 'focus': (group_ids.get('Tarjeta Grafica RTX V9') or [])[:6],
        },
        {
            'id': 's5', 'title': 'Placa Base ATX Serigrafiada, Microdetalle SMD y Fuente Modular',
            'body': 'PCB con pistas y serigrafia tecnica, VRM de 14 fases, 60 capacitores MLCC SMD, 4 modulos DDR5 negros, PSU modular y cableado trenzado.',
            'narration': 'La placa base ATX incorpora microdetalle electronico por regiones funcionales, alimentada desde la camara trasera mediante fuente modular y mazos trenzados negros.',
            'basis': 'documented', 'focus': (group_ids.get('Placa Base ATX V9') or [])[:6],
        },
    ]

    return {
        'schema_version': '1.1',
        'kind': 'presentation',
        'title': cfg.get('title') or 'Gaming PC Panoramico Negro RGB — Magic Pen V9',
        'summary': cfg.get('subtitle') or 'Reconstruccion V9 fiel a la referencia original: chasis negro con esquina de cristal 45°, 10 ventiladores aerodinamicos RGB continuo, AIO blanco 360mm, RTX esculpida y PCB SMD.',
        'fidelity': 'technical',
        'steps': steps,
        'scene': {
            'fidelity': 'conceptual',
            'profile': 'maximum',
            'style': 'studio',
            'objects': root['objects'],
            'simulation': {
                'label': 'Rotacion aerodinamica de ventiladores y circuito termico',
                'channels': root['channels'],
                'parameters': {'rpm_scale': {'label': 'Velocidad ventiladores', 'min': 0.2, 'max': 2.0, 'value': 1.0, 'unit': 'x'}},
            },
            'view': {'theta': 0.65, 'phi': 1.15},
        },
    }
