"""Optional Sculta component producer; AXX remains the scene and asset authority.

Only bounded declarative inputs are translated. No caller-supplied Sculta source,
paths, executable names, environment, or shell commands are accepted.
"""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from typing import Any

from backend.spatial.offline_glb import validate_offline_glb

UPSTREAM_REVISION = '00e82449f6bc806a746f0d839e329c84250fed1c'
_UNITS = {'mm', 'cm', 'm', 'in', 'ft'}
_PRIMITIVES = {'box': ('x', 'y', 'z'), 'cylinder': ('radius', 'height'),
               'pipe': ('outer_radius', 'inner_radius', 'height')}
_OPERATIONS = {'union': 'add', 'difference': 'cut', 'intersection': 'intersect'}


class ScultaUnavailable(RuntimeError):
    """No explicitly configured and hash-pinned local engine is available."""


class ScultaCancelled(RuntimeError):
    """The local worker stopped before a scene or asset was registered."""


def _number(value: Any, name: str, *, minimum: float, maximum: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f'{name} fuera del intervalo permitido')
    return float(value)


def _profile(raw: Any) -> list[list[float]]:
    """Use VIE's simple-contour checks while retaining the requested unit scale."""
    if not isinstance(raw, list) or not 3 <= len(raw) <= 64:
        raise ValueError('El perfil requiere entre 3 y 64 puntos')
    points = []
    for point in raw:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError('El perfil requiere puntos [x,z]')
        points.append([_number(v, 'profile', minimum=-1000, maximum=1000) for v in point])
    scale = max(1.0, max(abs(v) for p in points for v in p) / 10)
    from backend.spatial.visual_intelligence import contour
    normalized = contour([[v / scale for v in p] for p in points])
    return [[v * scale for v in p] for p in normalized]


def _profile_expr(profile: list[list[float]]) -> str:
    # VIE [x,z] to Sculta [x,-y] before Z-up -> glTF Y-up conversion.
    return '[' + ','.join('(' + format(x, '.12g') + ',' + format(-z if z else 0, '.12g') + ')'
                          for x, z in profile) + ']'


def _solid(raw: Any) -> str:
    if not isinstance(raw, dict) or not isinstance(raw.get('kind'), str):
        raise ValueError('Sólido Sculta no soportado')
    kind = raw['kind']
    if kind == 'extrude_profile':
        if set(raw) != {'kind', 'profile', 'holes', 'height'}:
            raise ValueError('Extrusión Sculta requiere profile, holes y height')
        outer = _profile(raw['profile'])
        if not isinstance(raw['holes'], list) or len(raw['holes']) > 12:
            raise ValueError('Máximo 12 perforaciones por perfil')
        holes = [_profile(hole) for hole in raw['holes']]
        height = _number(raw['height'], 'height', minimum=.001, maximum=1000)
        return ('extrude2d(' + _profile_expr(outer) + ',' + format(-height/2, '.12g') + ','
                + format(height/2, '.12g') + ',holes=[' + ','.join(_profile_expr(h) for h in holes) + '])')
    if kind == 'loft':
        if set(raw) != {'kind', 'sections'} or not isinstance(raw['sections'], list) or not 2 <= len(raw['sections']) <= 16:
            raise ValueError('Loft Sculta requiere entre 2 y 16 secciones')
        sections = []
        for section in raw['sections']:
            if not isinstance(section, dict) or set(section) != {'y', 'profile'}:
                raise ValueError('Sección de loft inválida')
            sections.append((_number(section['y'], 'y', minimum=-1000, maximum=1000), _profile(section['profile'])))
        if any(a[0] >= b[0] for a, b in zip(sections, sections[1:])):
            raise ValueError('Las secciones de loft deben crecer en Y')
        if len({len(profile) for _, profile in sections}) != 1:
            raise ValueError('Las secciones de loft requieren el mismo número de puntos')
        return 'loft([' + ','.join('(' + format(y, '.12g') + ',' + _profile_expr(p) + ')'
                                  for y, p in sections) + '])'
    if kind == 'tube_path':
        if set(raw) != {'kind', 'path', 'radius'} or not isinstance(raw['path'], list) or not 2 <= len(raw['path']) <= 64:
            raise ValueError('El tubo requiere una ruta de entre 2 y 64 puntos')
        route = []
        for point in raw['path']:
            if not isinstance(point, list) or len(point) != 3:
                raise ValueError('Cada punto de ruta requiere tres coordenadas')
            x, y, z = [_number(v, 'path', minimum=-1000, maximum=1000) for v in point]
            route.append([x, -z if z else 0, y])
        if any(math.dist(a, b) < 1e-6 for a, b in zip(route, route[1:])):
            raise ValueError('La ruta contiene puntos consecutivos duplicados')
        radius = _number(raw['radius'], 'radius', minimum=.001, maximum=100)
        coordinates = '[' + ','.join('(' + ','.join(format(v, '.12g') for v in point) + ')'
                                      for point in route) + ']'
        return 'tube(' + coordinates + ',r=' + format(radius, '.12g') + ')'
    if kind == 'thread':
        if set(raw) != {'kind', 'minor_radius', 'major_radius', 'pitch', 'turns'}:
            raise ValueError('Rosca requiere radios, paso y vueltas')
        minor = _number(raw['minor_radius'], 'minor_radius', minimum=.001, maximum=100)
        major = _number(raw['major_radius'], 'major_radius', minimum=.001, maximum=100)
        pitch = _number(raw['pitch'], 'pitch', minimum=.001, maximum=100)
        turns = _number(raw['turns'], 'turns', minimum=.1, maximum=32)
        if major <= minor:
            raise ValueError('El radio mayor de la rosca debe superar al menor')
        return 'thread(' + ','.join(format(v, '.12g') for v in (minor, major, pitch, turns)) + ')'
    if kind not in _PRIMITIVES:
        raise ValueError('Sólido Sculta no soportado')
    keys = _PRIMITIVES[kind]
    if set(raw) != {'kind', *keys}:
        raise ValueError('Campos de sólido Sculta inválidos')
    values = [_number(raw[key], key, minimum=.001, maximum=1000) for key in keys]
    if kind == 'pipe' and values[1] >= values[0]:
        raise ValueError('El radio interior debe ser menor que el exterior')
    if kind == 'box':
        # Sculta is Z-up; its glTF exporter maps (x, y, z) to (x, z, -y).
        # The declarative contract presented to AXX remains Y-up.
        values = [values[0], values[2], values[1]]
    fn = {'box': 'box', 'cylinder': 'cyl', 'pipe': 'pipe'}[kind]
    return fn + '(' + ','.join(format(value, '.12g') for value in values) + ')'


def compile_component(spec: Any) -> str:
    """Compile one component into the pinned upstream's Pipe language."""
    if (not isinstance(spec, dict) or not {'units', 'base', 'operations'} <= set(spec)
            or set(spec) - {'units', 'base', 'operations', 'material'}):
        raise ValueError('Componente Sculta requiere units, base y operations')
    if not isinstance(spec['units'], str) or spec['units'] not in _UNITS:
        raise ValueError('Unidad Sculta no soportada')
    operations = spec['operations']
    if not isinstance(operations, list) or len(operations) > 16:
        raise ValueError('Máximo 16 operaciones Sculta')
    expression = _solid(spec['base'])
    for operation in operations:
        if isinstance(operation, dict) and operation.get('kind') == 'bevel':
            if set(operation) != {'kind', 'width'}:
                raise ValueError('Bisel Sculta inválido')
            width = _number(operation['width'], 'width', minimum=.001, maximum=100)
            expression += ' | bevel(all,' + format(width, '.12g') + ',segs=1)'
            continue
        if isinstance(operation, dict) and operation.get('kind') == 'shell':
            if set(operation) != {'kind', 'thickness', 'open_top'} or type(operation['open_top']) is not bool:
                raise ValueError('Vaciado Sculta inválido')
            thickness = _number(operation['thickness'], 'thickness', minimum=.001, maximum=100)
            expression += ' | shell(' + format(thickness, '.12g') + ',open_top=' + str(operation['open_top']).lower() + ')'
            continue
        if (not isinstance(operation, dict) or not {'kind', 'solid'} <= set(operation)
                or set(operation) - {'kind', 'solid', 'at'} or not isinstance(operation['kind'], str)
                or operation['kind'] not in _OPERATIONS):
            raise ValueError('Operación Sculta inválida')
        offset = ''
        if 'at' in operation:
            if operation['kind'] == 'intersection' or not isinstance(operation['at'], list) or len(operation['at']) != 3:
                raise ValueError('Traslación de operación Sculta inválida')
            values = [_number(v, 'at', minimum=-1000, maximum=1000) for v in operation['at']]
            values = [values[0], -values[2], values[1]]
            values = [0.0 if v == 0 else v for v in values]
            offset = ',at=(' + ','.join(format(v, '.12g') for v in values) + ')'
        expression += ' | ' + _OPERATIONS[operation['kind']] + '(' + _solid(operation['solid']) + offset + ')'
    if 'material' in spec:
        from backend.spatial.geometry_intelligence import MATERIAL_LIBRARY
        key = spec['material']
        if not isinstance(key, str) or key not in MATERIAL_LIBRARY:
            raise ValueError('Material Sculta no disponible en la biblioteca AXX')
        preset = MATERIAL_LIBRARY[key]
        color = preset['color'].lstrip('#')
        rgb = [int(color[i:i+2], 16) / 255 for i in (0, 2, 4)]
        pbr = preset['pbr']
        expression += (' | mat("axx",color=(' + ','.join(format(v, '.8g') for v in rgb) + ')'
                       + ',metallic=' + format(pbr.get('metalness', 0), '.8g')
                       + ',roughness=' + format(pbr.get('roughness', .5), '.8g')
                       + ',alpha=' + format(pbr.get('opacity', 1), '.8g')
                       + ',transmission=' + format(pbr.get('transmission', 0), '.8g')
                       + ',ior=' + format(pbr.get('ior', 1.5), '.8g') + ')')
    return f'units("{spec["units"]}")\ncomponent = {expression}\n'


def run_component(spec: Any, *, timeout: float = 30, cancelled=None) -> dict[str, Any]:
    """Evaluate a component using a separately provisioned executable, returning validated bytes."""
    script = compile_component(spec)
    if cancelled is not None and cancelled.is_set():
        raise ScultaCancelled('Generación cancelada antes de iniciar Sculta.')
    binary = os.environ.get('AXX_SCULTA_PATH', '')
    expected = os.environ.get('AXX_SCULTA_SHA256', '').lower()
    if not binary or not re.fullmatch(r'[0-9a-f]{64}', expected):
        raise ScultaUnavailable('Sculta requiere un ejecutable local y su SHA-256 configurados.')
    path = Path(binary)
    if not path.is_absolute() or not path.is_file():
        raise ScultaUnavailable('El ejecutable Sculta configurado no está disponible.')
    if path.stat().st_size > 128 * 1024 * 1024:
        raise ScultaUnavailable('El ejecutable Sculta excede el límite de tamaño.')
    hasher = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    if digest != expected:
        raise ScultaUnavailable('El hash del ejecutable Sculta no coincide con la configuración.')
    with tempfile.TemporaryDirectory(prefix='axx-sculta-') as directory:
        output = Path(directory) / 'component.glb'
        process = None
        try:
            process = subprocess.Popen([str(path), 'eval', '--strict', '--out', str(output)],
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       cwd=directory, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            deadline = time.monotonic() + timeout
            pending = script.encode('utf-8')
            while True:
                if cancelled is not None and cancelled.is_set():
                    raise ScultaCancelled('Generación Sculta cancelada antes de modificar la escena.')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(process.args, timeout)
                try:
                    process.communicate(input=pending, timeout=min(.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    pending = None
            if cancelled is not None and cancelled.is_set():
                raise ScultaCancelled('Generación Sculta cancelada antes de modificar la escena.')
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ScultaUnavailable('No se pudo completar la ejecución local de Sculta.') from exc
        finally:
            if process is not None and process.poll() is None:
                try:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                except ProcessLookupError:
                    process.wait()
        if process.returncode != 0 or not output.is_file():
            raise ValueError('Sculta rechazó la geometría o no produjo un GLB.')
        if output.stat().st_size > 32 * 1024 * 1024:
            raise ValueError('El componente Sculta excede 32 MiB')
        raw = output.read_bytes()
        inspection = validate_offline_glb(raw)
        return {'bytes': raw, 'sha256': hashlib.sha256(raw).hexdigest(), 'inspection': inspection,
                'engine_sha256': digest, 'upstream_reference': UPSTREAM_REVISION,
                'script_sha256': hashlib.sha256(script.encode()).hexdigest(),
                'units': spec['units'], 'visual_quality_verified': False}


SCULTA_LICENSE = 'GPL-3.0-or-later'


def probe_sculta() -> dict[str, Any]:
    """Non-destructive probe reporting whether a hash-pinned local Sculta binary is configured."""
    binary = os.environ.get('AXX_SCULTA_PATH', '')
    expected = os.environ.get('AXX_SCULTA_SHA256', '').lower()
    base = {
        'provider': 'sculta',
        'upstream_reference': UPSTREAM_REVISION,
        'license': SCULTA_LICENSE,
        'distribution_policy': 'optional_external_process_only',
        'available': False,
        'status': 'DEPENDENCY_REQUIRED',
    }
    if not binary or not re.fullmatch(r'[0-9a-f]{64}', expected):
        return {**base, 'reason': 'AXX_SCULTA_PATH and 64-hex AXX_SCULTA_SHA256 not configured'}
    path = Path(binary)
    if not path.is_absolute() or not path.is_file():
        return {**base, 'reason': 'Configured Sculta binary path does not exist'}
    if path.stat().st_size > 128 * 1024 * 1024:
        return {**base, 'reason': 'Configured Sculta binary exceeds 128 MiB limit'}
    hasher = hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    if digest != expected:
        return {**base, 'reason': 'SHA-256 mismatch against AXX_SCULTA_SHA256', 'observed_sha256': digest}
    return {**base, 'available': True, 'status': 'AVAILABLE', 'engine_sha256': digest}


def sculta_capabilities() -> dict[str, Any]:
    """Declarative GeometryProvider capabilities supported by the AXX Sculta adapter."""
    return {
        'provider': 'sculta',
        'upstream_reference': UPSTREAM_REVISION,
        'license': SCULTA_LICENSE,
        'units': sorted(_UNITS),
        'solids': sorted(['extrude_profile', 'loft', 'tube_path', 'thread', *_PRIMITIVES.keys()]),
        'operations': sorted(['bevel', 'shell', *_OPERATIONS.keys()]),
        'export_formats': ['glb'],
        'preserves_scene_authority': True,
        'arbitrary_script_allowed': False,
    }


class ScultaGeometryProvider:
    """GeometryProvider facade (probe/capabilities/compile_component/inspect/export) with honest fallback metadata."""

    def probe(self) -> dict[str, Any]:
        return probe_sculta()

    def capabilities(self) -> dict[str, Any]:
        return sculta_capabilities()

    def compile_component(self, spec: Any) -> str:
        return compile_component(spec)

    def inspect(self, glb_bytes: bytes) -> dict[str, Any]:
        return validate_offline_glb(glb_bytes)

    def export(
        self,
        spec: Any,
        *,
        timeout: float = 30,
        cancelled=None,
        allow_native_fallback: bool = False,
        native_builder=None,
    ) -> dict[str, Any]:
        """Run Sculta if configured and hash-verified; optionally fall back explicitly without mislabeling provider."""
        try:
            result = run_component(spec, timeout=timeout, cancelled=cancelled)
            return {
                **result,
                'requested_provider': 'sculta',
                'effective_provider': 'sculta',
                'fallback_used': False,
                'status': 'PRODUCED',
            }
        except ScultaUnavailable as exc:
            if not allow_native_fallback or native_builder is None:
                return {
                    'requested_provider': 'sculta',
                    'effective_provider': None,
                    'fallback_used': False,
                    'status': 'DEPENDENCY_REQUIRED',
                    'reason': str(exc),
                    'upstream_reference': UPSTREAM_REVISION,
                    'license': SCULTA_LICENSE,
                }
            native_out = native_builder(spec)
            return {
                'requested_provider': 'sculta',
                'effective_provider': 'axx_native_geometry',
                'fallback_used': True,
                'fallback_reason': str(exc),
                'status': 'FALLBACK_PRODUCED',
                'native_result': native_out,
            }

