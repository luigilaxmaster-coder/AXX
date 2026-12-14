"""AXX Magic Pen — Domain PBR Materiality, Studio Framing & Optional Blender 4.5 Headless Probe.

Adapts domain-director and headless PBR/QA methodologies (arjun988/blender-skills MIT,
EL4CTEO/blender-skills MIT) natively into AXX without requiring external MCP servers,
paid cloud generators, or upgrading the host's installed Blender 4.5 LTS.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

from backend.spatial.geometry_intelligence import MATERIAL_LIBRARY

DOMAIN_DIRECTOR_PROFILES: dict[str, dict[str, Any]] = {
    'machinery': {
        'primary_materials': ['steel_machined', 'aluminum_brushed', 'bronze_cast', 'rubber_gasket'],
        'accent_materials': ['brass_turned', 'copper_polished', 'abs_matte_dark'],
        'camera_views': ['hero', 'front', 'side', 'top', 'exploded', 'section'],
        'lighting': {'key_intensity': 1.25, 'fill_intensity': 0.45, 'rim_intensity': 0.75, 'ambient': 0.22},
        'qa_checks': ['finite_bounds', 'closed_solid_orientation', 'clearance_interference', 'pbr_contrast'],
    },
    'optics_electronics': {
        'primary_materials': ['aluminum_anodized_dark', 'pcb_fr4_dark', 'tempered_glass', 'silicon_die'],
        'accent_materials': ['copper_polished', 'chrome_polished', 'abs_matte_dark'],
        'camera_views': ['hero', 'front', 'top', 'exploded', 'section'],
        'lighting': {'key_intensity': 1.1, 'fill_intensity': 0.55, 'rim_intensity': 0.85, 'ambient': 0.2},
        'qa_checks': ['finite_bounds', 'transparent_ior_valid', 'pcb_clearance', 'pbr_contrast'],
    },
    'anatomy': {
        'primary_materials': ['organic_tissue', 'translucent_polymer', 'ceramic_white'],
        'accent_materials': ['rubber_gasket', 'tempered_glass'],
        'camera_views': ['hero', 'front', 'side', 'section'],
        'lighting': {'key_intensity': 1.05, 'fill_intensity': 0.65, 'rim_intensity': 0.55, 'ambient': 0.28},
        'qa_checks': ['finite_bounds', 'smooth_silhouette', 'section_readability', 'pbr_contrast'],
    },
    'architecture': {
        'primary_materials': ['concrete_cast', 'wood_oak', 'tempered_glass', 'aluminum_brushed'],
        'accent_materials': ['steel_machined', 'ceramic_white', 'bronze_cast'],
        'camera_views': ['hero', 'front', 'side', 'top', 'section'],
        'lighting': {'key_intensity': 1.35, 'fill_intensity': 0.5, 'rim_intensity': 0.4, 'ambient': 0.3},
        'qa_checks': ['finite_bounds', 'ground_contact', 'scale_units_metric', 'pbr_contrast'],
    },
    'robotics': {
        'primary_materials': ['aluminum_anodized_dark', 'steel_machined', 'abs_matte_dark', 'rubber_gasket'],
        'accent_materials': ['copper_polished', 'nylon_braid', 'chrome_polished'],
        'camera_views': ['hero', 'front', 'side', 'top', 'exploded'],
        'lighting': {'key_intensity': 1.2, 'fill_intensity': 0.5, 'rim_intensity': 0.8, 'ambient': 0.24},
        'qa_checks': ['finite_bounds', 'joint_clearance', 'anchor_continuity', 'pbr_contrast'],
    },
    'everyday': {
        'primary_materials': ['ceramic_white', 'wood_oak', 'abs_matte_dark', 'tempered_glass'],
        'accent_materials': ['aluminum_brushed', 'rubber_gasket', 'nylon_braid'],
        'camera_views': ['hero', 'front', 'side', 'top'],
        'lighting': {'key_intensity': 1.15, 'fill_intensity': 0.6, 'rim_intensity': 0.5, 'ambient': 0.28},
        'qa_checks': ['finite_bounds', 'ground_contact', 'pbr_contrast'],
    },
}


def plan_domain_materiality(domain: str, subsystem_names: list[str]) -> dict[str, Any]:
    """Assign distinct physically coherent PBR presets across subsystems (never flat single-color)."""
    key = domain if domain in DOMAIN_DIRECTOR_PROFILES else 'machinery'
    profile = DOMAIN_DIRECTOR_PROFILES[key]
    palette = profile['primary_materials'] + profile['accent_materials']
    assignments: dict[str, dict[str, Any]] = {}
    for idx, sub in enumerate(subsystem_names or ['primary']):
        mat_key = palette[idx % len(palette)]
        spec = MATERIAL_LIBRARY[mat_key]
        assignments[sub] = {
            'material_key': mat_key,
            'material': spec['material'],
            'color': spec['color'],
            'pbr': dict(spec['pbr']),
            'uv_scale': round(1.0 + (idx % 3) * 0.15, 2),
        }
    return {
        'domain': key,
        'assignments': assignments,
        'lighting': dict(profile['lighting']),
        'camera_views': list(profile['camera_views']),
        'qa_checks': list(profile['qa_checks']),
        'distinct_materials': len({a['material_key'] for a in assignments.values()}),
    }


def probe_local_blender() -> dict[str, Any]:
    """Read-only probe for an already-installed Blender binary (supports 4.5 LTS without imposing 5.2+)."""
    candidates: list[Path] = []
    env_path = os.environ.get('AXX_BLENDER_PATH', '').strip()
    if env_path:
        candidates.append(Path(env_path))
    which_path = shutil.which('blender')
    if which_path:
        candidates.append(Path(which_path))
    for base in (Path(r'C:\Program Files\Blender Foundation'),):
        if base.is_dir():
            for child in sorted(base.iterdir(), reverse=True):
                exe = child / 'blender.exe'
                if exe.is_file():
                    candidates.append(exe)
    for exe in candidates:
        if exe.is_file():
            try:
                proc = subprocess.run(
                    [str(exe), '--version'],
                    capture_output=True, text=True, timeout=8,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                )
                first_line = (proc.stdout or '').splitlines()[0].strip() if proc.stdout else ''
                return {
                    'available': proc.returncode == 0,
                    'executable': str(exe),
                    'version_line': first_line,
                    'status': 'AVAILABLE' if proc.returncode == 0 else 'RECOVERABLE_ERROR',
                }
            except (OSError, subprocess.SubprocessError) as exc:
                return {'available': False, 'executable': str(exe), 'status': 'RECOVERABLE_ERROR', 'reason': str(exc)}
    return {'available': False, 'executable': None, 'status': 'DEPENDENCY_REQUIRED', 'reason': 'Blender not found'}
