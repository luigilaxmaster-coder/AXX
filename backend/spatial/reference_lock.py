"""AXX Magic Pen V9 — Immutable Reference Lock & Automatic Reference Matching Support.

Prevents silent substitution of the user's primary reference image with another image
(e.g. replacing an assembled black panoramic PC photo with an exploded white PC sheet).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


class ReferenceLockError(ValueError):
    """Raised when a generation or comparison violates the locked primary reference."""


def create_reference_lock(
    image_path: str | Path,
    *,
    object_id: str,
    identity: str,
    assembly_state: str,
    primary_colors: list[str],
    materials: list[str],
    proportions: dict[str, float],
    visible_components: list[str],
    layout: str,
    orientation: str,
    mounting_config: str,
    distinctive_features: list[str],
    supplementary_references: list[str] | None = None,
) -> dict[str, Any]:
    """Create a cryptographically hashed Reference Lock record for the primary reference image."""
    p = Path(image_path).resolve()
    if not p.exists():
        raise ReferenceLockError(f'Primary reference image not found: {p}')
    if assembly_state not in ('assembled', 'exploded', 'cutaway', 'partial'):
        raise ReferenceLockError(f'Invalid assembly_state: {assembly_state}')
    digest = sha256_file(p)
    return {
        'schema': 'axx.reference_lock.v1',
        'primary_image_path': str(p),
        'primary_image_sha256': digest,
        'primary_image_bytes': p.stat().st_size,
        'object_id': object_id,
        'identity': identity,
        'assembly_state': assembly_state,
        'primary_colors': list(primary_colors),
        'materials': list(materials),
        'proportions': dict(proportions),
        'visible_components': list(visible_components),
        'layout': layout,
        'orientation': orientation,
        'mounting_config': mounting_config,
        'distinctive_features': list(distinctive_features),
        'supplementary_references': list(supplementary_references or []),
    }


def verify_reference_lock(
    lock: dict[str, Any],
    *,
    image_path: str | Path,
    comparison_assembly_state: str | None = None,
) -> dict[str, Any]:
    """Verify that the image being used matches the locked SHA-256 and assembly state."""
    p = Path(image_path).resolve()
    if not p.exists():
        raise ReferenceLockError(f'Reference image missing during verification: {p}')
    actual_sha = sha256_file(p)
    expected_sha = str(lock.get('primary_image_sha256') or '')
    if actual_sha != expected_sha:
        raise ReferenceLockError(
            f'Reference substitution blocked! Expected primary sha256={expected_sha[:16]}... '
            f'but got {actual_sha[:16]}... ({p.name}).'
        )
    if comparison_assembly_state is not None and comparison_assembly_state != lock.get('assembly_state'):
        raise ReferenceLockError(
            f'Assembly state mismatch! Primary reference is {lock.get("assembly_state")!r}, '
            f'cannot compare against {comparison_assembly_state!r} view.'
        )
    return {
        'verified': True,
        'sha256': actual_sha,
        'object_id': lock.get('object_id'),
        'assembly_state': lock.get('assembly_state'),
    }


def save_reference_lock(lock: dict[str, Any], out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(lock, indent=2, ensure_ascii=False), encoding='utf-8')
    return p


def load_reference_lock(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def lock_original_gaming_pc_reference(
    original_image: str | Path = r'C:\Users\luigi\Desktop\axx2\build\magic-pen-vie\pc-coordinated-runtime\magic-pen\2379262fdce8464894cdb15bfd864c50\original.png',
    out_path: str | Path = r'C:\Users\luigi\Desktop\axx2\build\magic-pen-vie\v9-gaming-pc-reference-lock.json',
) -> dict[str, Any]:
    """Create and persist the Reference Lock for the user's original black panoramic Gaming PC photo."""
    lock = create_reference_lock(
        original_image,
        object_id='gaming_pc_black_panoramic_rgb',
        identity='Black panoramic dual-chamber RGB Gaming PC tower (fully assembled)',
        assembly_state='assembled',
        primary_colors=['matte_black_chassis', 'dark_gunmetal_interior', 'white_360mm_aio_radiator_and_tubes', 'vivid_rainbow_continuous_rgb', 'cyan_magenta_infinity_edges'],
        materials=['painted_black_steel', 'tempered_glass_clear_3panel', 'anodized_black_aluminum', 'white_braided_hoses', 'translucent_rgb_diffuser', 'dark_matte_pcb'],
        proportions={'depth_to_height': 1.02, 'width_to_height': 0.64, 'corner_bevel_deg': 45.0},
        visible_components=[
            'black_panoramic_chassis_45deg_chamfered_glass',
            '3_vertical_side_infinity_rgb_fans',
            '3_bottom_intake_infinity_rgb_fans',
            '1_rear_exhaust_infinity_rgb_fan',
            'white_360mm_top_radiator_with_3_rgb_fans',
            'circular_infinity_rgb_aio_pump_with_2_white_curved_braided_tubes',
            'horizontal_black_triple_fan_rtx_gpu_with_lower_silver_support_bracket',
            'dark_atx_motherboard_with_dark_ram_and_vrm_heatsinks',
            'rear_chamber_modular_psu_and_black_braided_cables',
        ],
        layout='dual_chamber_panoramic_assembled',
        orientation='front_left_three_quarter_hero',
        mounting_config='standard_horizontal_gpu_top_360_aio_side_and_bottom_intake',
        distinctive_features=[
            '45-degree chamfered corner tempered glass pane bridging front and left glass',
            '10 octagonal infinity-mirror RGB fans with continuous rainbow-glowing translucent blades and cyan/blue edge strips',
            'White 360mm top radiator paired with two sweeping white braided AIO coolant hoses',
            'Horizontal dark GeForce RTX triple-fan GPU with chamfered silver/graphite under-bracket',
            'Completely assembled enclosure sitting on black feet',
        ],
    )
    save_reference_lock(lock, out_path)
    return lock
