"""3D, CAD & Spatial Intelligence Hub (PROJECT ULTRA CONVERGENCE — Section 10).

Unifies artistic mesh/render engines, parametric/dimensional CAD, BIM, and AI 3D
generators while enforcing a strict precision barrier:
  Artistic 3D generators (Meshy, Tripo, Hunyuan3D, TRELLIS, InstantMesh) are
  NEVER silently treated as dimensionally exact CAD/BIM parts.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import struct
from pathlib import Path
from typing import Any

SPATIAL_ENGINES: dict[str, dict[str, Any]] = {
    # Artistic / Mesh / Render
    'blender': {'precision_class': 'mesh_retopology_render', 'formats': ['glb', 'gltf', 'obj', 'stl', 'usd', 'fbx', 'blend'], 'local': True, 'probe_bin': 'blender'},
    'threejs': {'precision_class': 'mesh_retopology_render', 'formats': ['glb', 'gltf', 'obj'], 'local': True, 'builtin': True},
    'open3d': {'precision_class': 'mesh_retopology_render', 'formats': ['obj', 'stl', 'ply'], 'local': True, 'probe_mod': 'open3d'},
    'trimesh': {'precision_class': 'mesh_retopology_render', 'formats': ['glb', 'gltf', 'obj', 'stl', 'ply'], 'local': True, 'probe_mod': 'trimesh'},
    'pyvista': {'precision_class': 'mesh_retopology_render', 'formats': ['vtk', 'stl', 'obj'], 'local': True, 'probe_mod': 'pyvista'},
    'openusd': {'precision_class': 'mesh_retopology_render', 'formats': ['usd', 'usda', 'usdc', 'usdz'], 'local': True, 'probe_mod': 'pxr'},
    'unreal_engine': {'precision_class': 'mesh_retopology_render', 'formats': ['usd', 'glb', 'fbx'], 'local': True, 'probe_bin': 'UnrealEditor'},
    'unity': {'precision_class': 'mesh_retopology_render', 'formats': ['glb', 'fbx', 'usd'], 'local': True, 'probe_bin': 'Unity'},
    # Parametric / Dimensional CAD
    'freecad': {'precision_class': 'cad_parametric', 'formats': ['step', 'iges', 'stl', 'dxf', 'obj'], 'local': True, 'probe_bin': 'freecad'},
    'cadquery': {'precision_class': 'cad_parametric', 'formats': ['step', 'stl', 'dxf', 'svg'], 'local': True, 'probe_mod': 'cadquery'},
    'opencascade': {'precision_class': 'cad_parametric', 'formats': ['step', 'iges', 'brep'], 'local': True, 'probe_mod': 'OCP'},
    'autocad': {'precision_class': 'cad_parametric', 'formats': ['dxf', 'dwg'], 'local': True, 'probe_bin': 'acad'},
    'rhino_grasshopper': {'precision_class': 'cad_parametric', 'formats': ['3dm', 'step', 'dxf', 'obj'], 'local': True, 'probe_bin': 'Rhino'},
    'sketchup': {'precision_class': 'cad_parametric', 'formats': ['skp', 'glb', 'obj', 'dxf'], 'local': True, 'probe_bin': 'SketchUp'},
    # BIM
    'revit': {'precision_class': 'bim', 'formats': ['ifc', 'rvt', 'dxf'], 'local': True, 'probe_bin': 'Revit'},
    'autodesk_platform_services': {'precision_class': 'bim', 'formats': ['ifc', 'dwg', 'step', 'rvt'], 'local': False, 'paid': True},
    # AI 3D Generators (STRICTLY artistic_mesh!)
    'meshy': {'precision_class': 'artistic_mesh', 'formats': ['glb', 'obj', 'fbx'], 'local': False, 'paid': True},
    'tripo': {'precision_class': 'artistic_mesh', 'formats': ['glb', 'obj'], 'local': False, 'paid': True},
    'hunyuan3d': {'precision_class': 'artistic_mesh', 'formats': ['glb', 'obj'], 'local': False, 'paid': False},
    'trellis': {'precision_class': 'artistic_mesh', 'formats': ['glb', 'ply'], 'local': True, 'paid': False},
    'instantmesh': {'precision_class': 'artistic_mesh', 'formats': ['obj', 'glb'], 'local': True, 'paid': False},
}


def _probe_engine(meta: dict[str, Any]) -> bool:
    if meta.get('builtin'):
        return True
    if meta.get('probe_mod'):
        return importlib.util.find_spec(str(meta['probe_mod'])) is not None
    if meta.get('probe_bin'):
        return shutil.which(str(meta['probe_bin'])) is not None
    return False


class SpatialEngineHub:
    """Selects appropriate 3D/CAD/BIM engines and verifies exchange file contracts."""

    def list_engines(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for eid, meta in sorted(SPATIAL_ENGINES.items()):
            installed = _probe_engine(meta)
            rows.append({
                'engine_id': eid,
                'precision_class': meta['precision_class'],
                'formats': list(meta['formats']),
                'local': bool(meta.get('local')),
                'paid': bool(meta.get('paid', False)),
                'installed': installed,
                'health_status': 'available' if installed else ('needs_config' if not meta.get('local') else 'partial'),
            })
        return rows

    def select_spatial_engine(
        self,
        *,
        discipline: str,
        required_format: str,
        precision_required: bool = False,
        allow_paid: bool = False,
    ) -> dict[str, Any]:
        fmt = str(required_format or '').lower().lstrip('.')
        disc = str(discipline or '').lower()
        must_be_precise = precision_required or disc in ('cad', 'cad_dimensional', 'parametric', 'bim')
        candidates: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []

        for eid, meta in SPATIAL_ENGINES.items():
            if fmt and fmt not in meta['formats']:
                continue
            if must_be_precise and meta['precision_class'] == 'artistic_mesh':
                blocked.append({'engine_id': eid, 'reason': 'artistic_mesh_cannot_satisfy_precision_cad_or_bim'})
                continue
            if meta.get('paid') and not allow_paid:
                blocked.append({'engine_id': eid, 'reason': 'paid_provider_not_authorized'})
                continue
            installed = _probe_engine(meta)
            score = (30 if installed else 0) + (20 if meta['precision_class'] == ('cad_parametric' if must_be_precise else 'mesh_retopology_render') else 5)
            candidates.append({'engine_id': eid, 'score': score, 'installed': installed, 'precision_class': meta['precision_class'], 'formats': list(meta['formats'])})

        candidates.sort(key=lambda r: r['score'], reverse=True)
        return {
            'discipline': discipline,
            'required_format': fmt,
            'precision_required': must_be_precise,
            'selected': candidates[0] if candidates else None,
            'alternatives': candidates[1:],
            'blocked': blocked,
        }

    def verify_spatial_exchange(
        self,
        file_path: str | Path,
        *,
        declared_format: str,
        expected_units: str = 'meters',
    ) -> dict[str, Any]:
        p = Path(file_path).resolve(strict=True)
        fmt = str(declared_format or p.suffix).lower().lstrip('.')
        raw = p.read_bytes()
        valid = False
        details: dict[str, Any] = {'units': expected_units, 'size_bytes': len(raw)}

        if fmt == 'glb':
            if len(raw) >= 12:
                magic, version, length = struct.unpack('<4sII', raw[:12])
                valid = (magic == b'glTF' and version == 2 and length == len(raw))
                details.update({'magic': magic.decode('ascii', errors='replace'), 'glb_version': version, 'declared_length': length})
        elif fmt == 'gltf':
            try:
                obj = json.loads(raw.decode('utf-8'))
                valid = isinstance(obj, dict) and 'asset' in obj and 'version' in obj['asset']
                details.update({'asset_version': (obj.get('asset') or {}).get('version'), 'nodes': len(obj.get('nodes') or [])})
            except Exception:
                valid = False
        elif fmt == 'obj':
            txt = raw.decode('utf-8', errors='replace')
            verts = sum(1 for ln in txt.splitlines() if ln.startswith('v '))
            faces = sum(1 for ln in txt.splitlines() if ln.startswith('f '))
            valid = verts > 0
            details.update({'vertices': verts, 'faces': faces})
        elif fmt == 'stl':
            if raw[:5].lower() == b'solid' and b'endsolid' in raw.lower():
                valid = True
                details.update({'encoding': 'ascii'})
            elif len(raw) >= 84:
                tri_count = struct.unpack('<I', raw[80:84])[0]
                valid = (len(raw) == 84 + tri_count * 50)
                details.update({'encoding': 'binary', 'triangles': tri_count})
        elif fmt in ('step', 'stp'):
            txt = raw.decode('utf-8', errors='replace')
            valid = 'ISO-10303-21;' in txt and 'END-ISO-10303-21;' in txt
        elif fmt == 'ifc':
            txt = raw.decode('utf-8', errors='replace')
            m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", txt, re.I)
            valid = 'ISO-10303-21;' in txt and bool(m)
            details.update({'schema': m.group(1) if m else ''})
        elif fmt == 'dxf':
            txt = raw.decode('utf-8', errors='replace')
            valid = 'SECTION' in txt and 'ENTITIES' in txt and 'EOF' in txt
        elif fmt in ('usd', 'usda'):
            txt = raw.decode('utf-8', errors='replace')
            valid = txt.startswith('#usda ') or txt.startswith('PXR-USDC')

        return {
            'path': str(p),
            'format': fmt,
            'valid': valid,
            'expected_units': expected_units,
            'details': details,
        }

    def export_capabilities(self) -> list[dict[str, Any]]:
        caps: list[dict[str, Any]] = []
        for eid, meta in SPATIAL_ENGINES.items():
            installed = _probe_engine(meta)
            caps.append({
                'capability_id': f'spatial:{eid}',
                'version': '1.0.0',
                'entity_kind': 'application' if meta.get('probe_bin') else 'library',
                'provider_id': eid,
                'category': 'spatial',
                'title': f'{eid} ({meta["precision_class"]})',
                'input_modalities': ['image', 'structured'] if meta['precision_class'] == 'artistic_mesh' else ['structured', '3d'],
                'output_modalities': ['3d'],
                'transport': 'cli' if meta.get('probe_bin') else ('local_library' if meta.get('local') else 'native_api'),
                'auth_mode': 'api_key_vault' if meta.get('paid') else 'none',
                'permissions': ['spatial:generate'],
                'supports_streaming': False,
                'supports_cancellation': True,
                'cost_model': {'unit': 'models_3d', 'usd_per_unit': 0.1 if meta.get('paid') else 0.0, 'billable': bool(meta.get('paid'))},
                'compatibility': {'precision_class': meta['precision_class'], 'formats': list(meta['formats']), 'local': bool(meta.get('local'))},
                'health_status': 'available' if installed else ('needs_config' if not meta.get('local') else 'partial'),
                'provenance': 'spatial_engine_hub',
                'license': 'provider_terms',
                'verification_criteria': 'exchange_header_verified',
                'native_vs_tool': 'tool_adapter',
            })
        return caps
