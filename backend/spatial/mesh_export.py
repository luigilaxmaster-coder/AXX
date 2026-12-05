"""Export actual renderer mesh buffers as glTF, retaining piece IDs and PBR factors.

This validates geometry bytes, not engineering dimensions or asset ownership.
Conceptual, unitless scenes remain explicitly conceptual in the artifact.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import struct
from typing import Any

from backend.spatial.cad_contracts import validate_glb_bytes


def export_renderer_glb(scene: dict, parts: list[dict[str, Any]]) -> tuple[bytes, dict]:
    if not isinstance(parts, list) or not 1 <= len(parts) <= 4096:
        raise ValueError('Export requires 1..4096 renderer meshes')
    object_ids = {o['id'] for o in scene['objects']}
    buffer, views, accessors, meshes, nodes, materials = bytearray(), [], [], [], [], []
    triangles = 0
    units = scene['units']
    scale = {'mm': .001, 'cm': .01, 'm': 1., 'in': .0254, 'ft': .3048, 'unitless': 1.}.get(units)
    if scale is None:
        raise ValueError('Unsupported scene units for GLB export')

    def attribute(values, kind, target, *, integer=False):
        raw = struct.pack(f'<{len(values)}{"I" if integer else "f"}', *values)
        views.append({'buffer': 0, 'byteOffset': len(buffer), 'byteLength': len(raw), 'target': target})
        buffer.extend(raw)
        width = 1 if integer or kind == 'SCALAR' else 2 if kind == 'VEC2' else 3
        acc = {'bufferView': len(views) - 1, 'componentType': 5125 if integer else 5126,
               'count': len(values) // width, 'type': kind}
        if kind == 'VEC3' and target == 34962:
            acc.update(min=[min(values[i::3]) for i in range(3)], max=[max(values[i::3]) for i in range(3)])
        accessors.append(acc)
        return len(accessors) - 1

    for part in parts:
        if not isinstance(part, dict) or part.get('object_id') not in object_ids:
            raise ValueError('Renderer mesh must reference an existing scene piece')
        pos_raw = base64.b64decode(part['positions_b64'], validate=True)
        idx_raw = base64.b64decode(part['indices_b64'], validate=True)
        if (not pos_raw or len(pos_raw) % 12 or len(pos_raw) > 6000000
                or not idx_raw or len(idx_raw) % 12 or len(idx_raw) > 3000000):
            raise ValueError('Malformed or oversized mesh buffers')
        vertices = [v * scale for v in struct.unpack(f'<{len(pos_raw)//4}f', pos_raw)]
        indices = list(struct.unpack(f'<{len(idx_raw)//4}I', idx_raw))
        if any(not math.isfinite(v) or abs(v) > 1e8 for v in vertices):
            raise ValueError('Non-finite or out-of-range mesh vertices')
        if max(indices) >= len(vertices) // 3:
            raise ValueError('Mesh indices exceed the position buffer')
        triangles += len(indices) // 3
        if triangles > 250000:
            raise ValueError('Export exceeds 250000 triangles')
        normals = [0.] * len(vertices)
        for n in range(0, len(indices), 3):
            a, b, c = [i * 3 for i in indices[n:n + 3]]
            u, v = [vertices[b+j] - vertices[a+j] for j in range(3)], [vertices[c+j] - vertices[a+j] for j in range(3)]
            normal = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
            for i in (a, b, c):
                for j in range(3):
                    normals[i+j] += normal[j]
        for n in range(0, len(normals), 3):
            length = math.sqrt(sum(x*x for x in normals[n:n+3])) or 1.
            normals[n:n+3] = [x / length for x in normals[n:n+3]]
        if part.get('normals_b64') is not None:
            raw_normals = base64.b64decode(part['normals_b64'], validate=True)
            if len(raw_normals) != len(pos_raw):
                raise ValueError('Normal buffer must match positions')
            normals = list(struct.unpack(f'<{len(raw_normals)//4}f', raw_normals))
            if any(not math.isfinite(n) or abs(n) > 1.001 for n in normals):
                raise ValueError('Invalid renderer normals')
            for n in range(0, len(normals), 3):
                length = math.sqrt(sum(v*v for v in normals[n:n+3]))
                if length < 1e-8:
                    raise ValueError('Zero renderer normal')
                normals[n:n+3] = [v/length for v in normals[n:n+3]]
        material = part.get('material') or {}
        if not isinstance(material, dict):
            raise ValueError('Invalid material')
        color = material.get('color', [1., 1., 1.])
        if not isinstance(color, list) or len(color) != 3:
            raise ValueError('Invalid material color')
        values = [*color, material.get('opacity', 1.), material.get('roughness', .5), material.get('metalness', 0.)]
        if len(color) != 3 or any(type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= 1 for x in values):
            raise ValueError('Invalid PBR material factors')
        materials.append({'name': part['object_id'], 'doubleSided': True,
                          'alphaMode': 'BLEND' if values[3] < 1 else 'OPAQUE',
                          'pbrMetallicRoughness': {'baseColorFactor': values[:4],
                                                   'roughnessFactor': values[4], 'metallicFactor': values[5]}})
        extensions = {}
        def factor(key, low, high, default):
            value = material.get(key, default)
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('Invalid material '+key)
            return float(value)
        transmission = factor('transmission', 0, 1, 0)
        clearcoat = factor('clearcoat', 0, 1, 0)
        ior = factor('ior', 1, 2.5, 1.5)
        emission = material.get('emissive', [0., 0., 0.])
        if not isinstance(emission, list) or len(emission) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in emission):
            raise ValueError('Invalid emissive color')
        strength = factor('emissive_intensity', 0, 20, 0)
        materials[-1]['emissiveFactor'] = emission if strength > 0 else [0., 0., 0.]
        if transmission:
            extensions['KHR_materials_transmission'] = {'transmissionFactor': transmission}
        if clearcoat:
            extensions['KHR_materials_clearcoat'] = {'clearcoatFactor': clearcoat}
        if ior != 1.5:
            extensions['KHR_materials_ior'] = {'ior': ior}
        if strength > 0 and strength != 1 and any(emission):
            extensions['KHR_materials_emissive_strength'] = {'emissiveStrength': strength}
        if extensions:
            materials[-1]['extensions'] = extensions
        attrs = {'POSITION': attribute(vertices, 'VEC3', 34962), 'NORMAL': attribute(normals, 'VEC3', 34962)}
        if part.get('uvs_b64') is not None:
            raw_uvs = base64.b64decode(part['uvs_b64'], validate=True)
            if len(raw_uvs) != (len(vertices) // 3) * 8:
                raise ValueError('UV buffer must match positions')
            uvs = list(struct.unpack(f'<{len(raw_uvs)//4}f', raw_uvs))
            if any(not math.isfinite(u) or abs(u) > 1e6 for u in uvs):
                raise ValueError('Invalid renderer UVs')
            attrs['TEXCOORD_0'] = attribute(uvs, 'VEC2', 34962)
        primitive = {'attributes': attrs, 'indices': attribute(indices, 'SCALAR', 34963, integer=True),
                     'material': len(materials) - 1}
        meshes.append({'name': part['object_id'], 'primitives': [primitive]})
        meta = next((o for o in scene['objects'] if o['id'] == part['object_id']), {})
        nodes.append({'name': part['object_id'], 'mesh': len(meshes) - 1,
                      'extras': {'object_id': part['object_id'], 'scene_revision': scene['revision'],
                                 **({'label': meta['name']} if meta.get('name') else {}),
                                 **({'group': meta['properties']['group']} if (meta.get('properties') or {}).get('group') else {})}})
    gltf = {'asset': {'version': '2.0', 'generator': 'AXX Magic Pen renderer mesh export'}, 'scene': 0,
            'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes, 'meshes': meshes, 'materials': materials,
            'accessors': accessors, 'bufferViews': views, 'buffers': [{'byteLength': len(buffer)}],
            'extras': {'document_id': scene['document_id'], 'revision': scene['revision'], 'source_units': units,
                       'fidelity': 'conceptual', 'engineering_verified': False}}
    used = sorted({key for material in materials for key in material.get('extensions', {})})
    if used:
        gltf['extensionsUsed'] = used
    header = json.dumps(gltf, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    header += b' ' * (-len(header) % 4)
    raw = (struct.pack('<III', 0x46546C67, 2, 28 + len(header) + len(buffer))
           + struct.pack('<II', len(header), 0x4E4F534A) + header
           + struct.pack('<II', len(buffer), 0x004E4942) + buffer)
    validated = validate_glb_bytes(raw)
    return raw, {'valid': validated['valid'], 'triangle_count': triangles, 'mesh_count': len(meshes),
                 'sha256': hashlib.sha256(raw).hexdigest(), 'fidelity': 'conceptual', 'engineering_verified': False}
