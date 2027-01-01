"""Part Factory: compile bounded geometric skills and persist reviewable recipes.

The model may select a declarative skill and parameters. Trusted local builders
produce geometry; generated Python, shader code, and arbitrary operators are never run.
New recipes remain candidates until exact-revision checks and human visual approval.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Any


def _registry():
    from backend.spatial.geometric_skill_registry import _REGISTRY
    return _REGISTRY


def _skill_ids() -> set[str]:
    return {entry['id'] for entry in _registry().catalog()}


def compile_feature(raw_obj: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Execute one bounded `feature` object and return geometry plus its audit record."""
    if not isinstance(raw_obj, dict):
        raise ValueError('Feature target must be an object')
    feature = raw_obj.get('feature')
    if not isinstance(feature, dict) or set(feature) != {'name', 'params'}:
        raise ValueError('feature requires only name and params')
    skill_id = feature.get('name')
    if not isinstance(skill_id, str) or skill_id not in _skill_ids():
        raise ValueError(f"feature.name {str(skill_id)[:40]!r} is not an available bounded skill. Use one of: {', '.join(sorted(_skill_ids()))}; or describe the part with geometry and no feature")
    match = re.fullmatch(r'o([1-9][0-9]{0,2})', str(raw_obj.get('id', '')))
    start_id = int(match.group(1)) if match else 1
    context = {
        'start_id': start_id,
        'position': raw_obj.get('position', [0, 0, 0]),
        'rotation': raw_obj.get('rotation', [0, 0, 0]),
        'group': raw_obj.get('group', 'General'),
        'label': raw_obj.get('label', skill_id),
        'profile': raw_obj.get('profile', 'professional'),
    }
    result = _registry().execute(skill_id, feature.get('params'), context)
    if not result.get('objects'):
        raise ValueError('Skill produced no geometry')
    emitted = copy.deepcopy(result['objects'])
    if match:
        # The registry reserves a contiguous range before running a pattern skill.
        # Preserve every generated id so callers can detect collisions explicitly.
        emitted[0]['id'] = raw_obj['id']
    record = {
        'skill_id': skill_id,
        'params': copy.deepcopy(result['provenance']['params']),
        'params_sha256': result['provenance']['params_sha256'],
        'version': result['provenance']['version'],
        'state': 'candidate',
        'visual_approval': False,
    }
    return emitted, record


class PartFactory:
    def __init__(self, knowledge_library):
        self.knowledge = knowledge_library

    @staticmethod
    def retained_constructions(sources, scene):
        """Return graph sources whose emitted parts match the final plan."""
        from backend.spatial.construction_compiler import compile_construction
        from backend.spatial.geometric_skill_registry import validate_objects

        final_objects = {obj['id']: obj for obj in scene.get('objects', [])}
        fields = ('shape', 'geometry', 'geometry_id', 'instances', 'size', 'position',
                  'rotation', 'material', 'pbr', 'color')
        checked = []
        for candidate in sources:
            if not isinstance(candidate, dict) or not isinstance(candidate.get('construction'), dict):
                continue
            try:
                objects, _ = compile_construction(candidate)
                objects = validate_objects(objects, scene.get('profile', 'balanced'))
            except (ValueError, TypeError):
                continue
            # Subsystem composition prepends its display path. Compare actual
            # geometry and placement independently of that parent label.
            if objects and all(obj['id'] in final_objects and all(
                    obj.get(key) == final_objects[obj['id']].get(key) for key in fields) for obj in objects):
                checked.append(candidate)
                if len(checked) == 16:
                    break
        return checked

    @staticmethod
    def _validated_construction(target):
        """Compile a construction in an isolated frame using normal scene budgets."""
        from backend.presentation_plan import validate_plan
        from backend.spatial.construction_compiler import compile_construction

        if not isinstance(target, dict) or not isinstance(target.get('construction'), dict):
            raise ValueError('A construction target and declarative tree are required')
        allowed = {'id', 'label', 'position', 'rotation', 'group', 'profile', 'basis', 'enrichment', 'construction'}
        if set(target) - allowed:
            raise ValueError('Unknown construction target field')
        local = copy.deepcopy(target)
        local.update(id='o1', position=[0, 0, 0], rotation=[0, 0, 0])
        profile = local.get('profile', 'balanced')
        source = {'schema_version': '1.1', 'kind': 'presentation', 'title': 'Construction candidate',
                  'summary': 'Unapproved reusable construction.', 'fidelity': 'conceptual',
                  'steps': [{'id': 's1', 'title': 'Component', 'body': 'Candidate component.',
                             'narration': 'Candidate component.', 'basis': 'assumed'},
                            {'id': 's2', 'title': 'Inspection', 'body': 'Visual inspection pending.',
                             'narration': 'Visual inspection pending.', 'basis': 'assumed'}],
                  'scene': {'fidelity': 'conceptual', 'profile': profile, 'objects': [local]}}
        validated = validate_plan(source)
        _, execution = compile_construction(local)
        return local, validated['scene'], execution

    def remember_construction(self, target: dict[str, Any], *, provenance: dict[str, Any], domain: str) -> dict[str, Any]:
        """Persist a validated local graph as a candidate, never as approved knowledge."""
        if not isinstance(provenance, dict) or not isinstance(domain, str) or not 1 <= len(domain) <= 80:
            raise ValueError('Invalid construction provenance or domain')
        local, scene, execution = self._validated_construction(target)
        encoded = json.dumps(local, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if len(encoded.encode('utf-8')) > 100_000:
            raise ValueError('Construction recipe exceeds 100 KiB')
        digest = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
        operators, materials = set(), set()

        def collect(node):
            if node['kind'] == 'group':
                for child in node['children']:
                    collect(child)
            elif node['kind'] == 'geometry':
                def visit_geometry(g):
                    if not isinstance(g, dict):
                        return
                    if isinstance(g.get('op'), str):
                        operators.add(g['op'])
                    for key in ('child', 'left', 'right'):
                        visit_geometry(g.get(key))
                visit_geometry(node['geometry'])
                if isinstance(node.get('material'), str):
                    materials.add(node['material'])
            else:
                item = next((s for s in _registry().catalog() if s['id'] == node['name']), None)
                if item:
                    operators.update(item['operators'])
        collect(local['construction'])
        record = self.knowledge.register_candidate(
            recipe_id='construction-' + digest[:16], family=domain, parameters={},
            operators=sorted(operators), materials=sorted(materials), anchors=[],
            provenance=json.dumps({**provenance, 'construction_sha256': digest}, ensure_ascii=False, sort_keys=True),
            skill_id='construction_graph', skill_version='1.0', quality_level='candidate_pending_visual_review',
            construction=local)
        return {'recipe_id': record['id'], 'recipe_sha256': record['sha256'],
                'construction_sha256': record['construction_sha256'], 'state': record['state'],
                'version': record['version'], 'object_ids': [o['id'] for o in scene['objects']],
                'skills_executed': [e['skill_id'] for e in execution]}

    def rebuild_construction(self, recipe_id: str, overrides: list[dict[str, Any]] | None = None,
                             *, allow_candidate: bool = False) -> dict[str, Any]:
        """Rebuild a graph with bounded numeric-leaf overrides; source is immutable."""
        if (not isinstance(recipe_id, str) or not re.fullmatch(r'construction-[a-f0-9]{16}', recipe_id)
                or type(allow_candidate) is not bool):
            raise ValueError('Invalid construction recipe request')
        recipe = self.knowledge.list_recipes('candidates' if allow_candidate else 'approved').get(recipe_id)
        if not recipe or recipe.get('skill_id') != 'construction_graph' or recipe.get('skill_version') != '1.0':
            raise ValueError('Construction recipe is unavailable in the selected review state')
        target = copy.deepcopy(recipe.get('construction'))
        encoded = json.dumps(target, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if hashlib.sha256(encoded.encode('utf-8')).hexdigest() != recipe.get('construction_sha256'):
            raise ValueError('Construction recipe content hash mismatch')
        changes = [] if overrides is None else overrides
        if not isinstance(changes, list) or len(changes) > 32:
            raise ValueError('Overrides require at most 32 numeric changes')
        seen = set()
        for change in changes:
            if not isinstance(change, dict) or set(change) != {'path', 'value'}:
                raise ValueError('Override requires path and value')
            path, value = change['path'], change['value']
            if (not isinstance(path, list) or not 2 <= len(path) <= 20 or path[0] != 'construction'
                    or any(not isinstance(part, str) and type(part) is not int for part in path)
                    or type(value) not in (int, float)):
                raise ValueError('Override requires a construction path and finite number')
            import math
            if not math.isfinite(value) or tuple(path) in seen:
                raise ValueError('Duplicate or non-finite override')
            seen.add(tuple(path))
            current = target
            try:
                for part in path[:-1]:
                    if isinstance(current, dict) and isinstance(part, str):
                        current = current[part]
                    elif isinstance(current, list) and type(part) is int and 0 <= part < len(current):
                        current = current[part]
                    else:
                        raise KeyError(part)
                key = path[-1]
                old = current[key] if ((isinstance(current, dict) and isinstance(key, str)) or
                                       (isinstance(current, list) and type(key) is int and 0 <= key < len(current))) else None
                if type(old) not in (int, float):
                    raise ValueError('Only existing numeric parameters may be overridden')
                current[key] = value
            except (KeyError, IndexError, TypeError) as exc:
                raise ValueError('Unknown construction override path') from exc
        local, scene, execution = self._validated_construction(target)
        variant_hash = hashlib.sha256(json.dumps(local, sort_keys=True, ensure_ascii=False,
                                      separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()
        return {'recipe_id': recipe['id'], 'recipe_sha256': recipe['sha256'], 'recipe_version': recipe['version'],
                'construction_sha256': recipe['construction_sha256'], 'variant_sha256': variant_hash,
                'state': recipe['state'], 'construction': local, 'overrides': copy.deepcopy(changes),
                'skills_executed': execution, 'scene': scene}

    def rebuild_recipe(self, recipe_id, overrides, *, allow_candidate=False):
        """Rebuild trusted parameters without editing the saved recipe revision."""
        if (not isinstance(recipe_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,120}', recipe_id)
                or not isinstance(overrides, dict) or type(allow_candidate) is not bool):
            raise ValueError('Invalid geometric recipe request')
        recipes = self.knowledge.list_recipes('candidates' if allow_candidate else 'approved')
        recipe = recipes.get(recipe_id)
        if not recipe:
            raise ValueError('Recipe is unavailable in the selected review state')
        row = next((skill for skill in _registry().catalog() if skill['id'] == recipe.get('skill_id')), None)
        if row is None or recipe.get('skill_version') != row['version']:
            raise ValueError('The stored recipe requires a different geometric skill version')
        parameters = {**recipe['parameters'], **overrides}
        built = _registry().execute(row['id'], parameters, {'label': row['id'], 'profile': 'balanced'})
        return {'recipe_id': recipe['id'], 'recipe_sha256': recipe['sha256'], 'recipe_version': recipe['version'],
                'state': recipe['state'], 'skill_id': row['id'], 'skill_version': row['version'],
                'parameters': built['provenance']['params'], 'anchors': built['anchors'],
                'component_anchors': built['component_anchors'],
                'scene': {'profile': 'balanced', 'style': 'studio', 'fidelity': 'conceptual',
                          'objects': built['objects']}}

    def model_contract(self, domain: str = 'general', limit: int = 6) -> str:
        """Return compact verified recipe metadata; never serializes the entire library."""
        try:
            recipes = self.knowledge.search_approved(family=domain, limit=limit)
            if not recipes and domain != 'general':
                recipes = self.knowledge.search_approved(family='general', limit=limit)
        except (OSError, ValueError, TypeError):
            recipes = []
        skills = _registry().catalog()
        lines = []
        for item in skills:
            props = item['input']['properties']
            rendered = []
            for key, spec in props.items():
                required = '!' if 'default' not in spec else ''
                kind = spec['type']
                if kind in ('number', 'integer'):
                    detail = f"{kind}[{spec.get('minimum')},{spec.get('maximum')}]"
                elif kind == 'string':
                    detail = '/'.join(spec.get('enum', []))
                elif kind.startswith('points') or kind in ('sections', 'control_net'):
                    detail = f"{kind}[{spec.get('minItems')},{spec.get('maxItems')}]"
                else:
                    detail = kind
                rendered.append(f'{key}{required}:{detail}')
            lines.append(f"- {item['id']}: {','.join(item['features'])}; params {{{'; '.join(rendered)}}}")
        contract = (
            '\nPART FACTORY / SKILLS GEOMÉTRICAS EJECUTABLES (solo entradas declarativas validadas):\n'
            'Para un componente que necesite geometría procedural usa en el objeto '
            'feature={"name":"<skill_id>","params":{...}}. El compilador local ejecuta el skill '
            'con límites y rechaza parámetros desconocidos; no escribas código. Los campos listados son '
            'permitidos, no garantizan que sean opcionales: respeta los parámetros requeridos y cotas '
            'del operador; ! significa obligatorio. Si usas geometry o geometry_id sin feature, incluye size, position, label e id en cada objeto. '
            'size tiene tres dimensiones positivas; shape=procedural. Nunca confundas número real de dientes con el límite del operador; '
            'declara una aproximación didáctica cuando proceda. bearing_assembly genera cinco objetos: reserva '
            'el ID indicado y los cuatro IDs consecutivos siguientes, sin asignarlos a otras piezas. '
            'aerodynamic_rotor_assembly genera nueve objetos: reserva el ID indicado y los ocho siguientes. '
            'finned_heat_exchanger_assembly genera siete objetos: reserva el ID indicado y los seis siguientes. '
            'Para un conducto curvo de ancho variable usa curved_channel: gira en XZ alrededor de Y, '
            'con dos bocas abiertas en 0 y turn grados. Una revolución completa produce simetría radial, '
            'así que no sirve para una voluta. En mounting_panel cada agujero es [x,y,radio] en el perfil XY convexo. '
            'Mantén identidad, dimensiones, material y conexiones de cada pieza.\n'
            'Para componer varias piezas en un mismo marco usa construction en lugar de feature: '
            '{"id":"o10","label":"conjunto","position":[0,0,0],"construction":'
            '{"kind":"group","label":"subconjunto","children":['
            '{"kind":"skill","label":"pieza","name":"bearing_assembly","params":{},"position":[0,0,0]},'
            '{"kind":"geometry","label":"placa","size":[2,2,0.2],"color":"#8899aa",'
            '"geometry":{"op":"extrude","profile":[[-1,-1],[1,-1],[1,1],[-1,1]],"depth":0.2}}]}}. '
            'Nodos group pueden contener group, skill o geometry; las posiciones y rotaciones son locales. '
            'Máximo 32 nodos, profundidad 3, 64 piezas; IDs consecutivos desde el ID inicial: '
            'reserva todo el rango. No declara contactos ni simulación verificada.\n'
            + '\n'.join(lines)
        )
        if recipes:
            compact = [{k: item.get(k) for k in ('id', 'family', 'version', 'skill_id', 'skill_version', 'parameters', 'operators', 'materials', 'anchors', 'units', 'license')}
                       for item in recipes]
            contract += '\nRECETAS APROBADAS RELEVANTES (metadatos parametrizables; adaptar solo si las interfaces coinciden):\n'
            contract += json.dumps(compact, ensure_ascii=False, separators=(',', ':'))
            contract += '\nNo reutilices una receta si su función o interfaces no coinciden.\n'
        return contract

    @staticmethod
    def recipe_ids(calls: list[dict[str, Any]]) -> list[str]:
        """Derive stable family IDs for persisted recipe candidates without writing state."""
        ids = []
        versions = {item['id']: item['version'] for item in _registry().catalog()}
        for call in calls[:64]:
            skill_id = call.get('skill_id')
            params = call.get('params', {})
            if not isinstance(skill_id, str) or skill_id not in versions or not isinstance(params, dict):
                continue
            digest = hashlib.sha256(json.dumps(
                {'skill_id': skill_id, 'skill_version': versions[skill_id], 'params': params}, sort_keys=True,
                ensure_ascii=False, separators=(',', ':'), allow_nan=False,
            ).encode('utf-8')).hexdigest()
            recipe_id = f'{skill_id}-{digest[:16]}'
            if recipe_id not in ids:
                ids.append(recipe_id)
        return ids

    def remember_candidates(self, calls: list[dict[str, Any]], *, provenance: dict[str, Any], domain: str) -> list[str]:
        """Store validated skill calls as immutable, non-approved recipe candidates."""
        ids: list[str] = []
        catalog = {item['id']: item for item in _registry().catalog()}
        for call in calls[:64]:
            skill_id = call.get('skill_id')
            if skill_id not in catalog:
                continue
            params = copy.deepcopy(call.get('params', {}))
            recipe_id = self.recipe_ids([call])[0]
            params_digest = hashlib.sha256(json.dumps(
                params, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False,
            ).encode('utf-8')).hexdigest()
            item = self.knowledge.register_candidate(
                recipe_id=recipe_id,
                family=domain if isinstance(domain, str) else 'general',
                parameters=params,
                operators=list(catalog[skill_id]['operators']),
                materials=[call.get('material')] if isinstance(call.get('material'), str) else [],
                anchors=list(call.get('anchors', []))[:32],
                provenance=json.dumps({**provenance, 'skill_id': skill_id, 'params_sha256': params_digest},
                                      ensure_ascii=False, sort_keys=True),
                units='unitless',
                quality_level='candidate_pending_visual_review',
                skill_id=skill_id,
                skill_version=catalog[skill_id]['version'],
            )
            if item['id'] not in ids:
                ids.append(item['id'])
        return ids


def collect_retained_patch_features(patch: dict[str, Any], scene: dict[str, Any]) -> list[dict[str, Any]]:
    """Record only feature edits whose compiled geometry survives in the final scene."""
    if not isinstance(patch, dict) or not isinstance(scene, dict):
        return []
    objects = {o['id']: o for o in scene.get('objects', []) if isinstance(o, dict) and 'id' in o}
    last = {}
    for op in patch.get('ops', []):
        if isinstance(op, dict) and op.get('op') == 'object.update' and isinstance(op.get('feature'), dict):
            last[op.get('object_id')] = op['feature']
    calls = []
    for oid, feature in last.items():
        obj = objects.get(oid)
        if obj is None:
            continue
        try:
            generated, record = compile_feature({'id': oid, 'label': obj['label'], 'feature': feature})
        except (TypeError, ValueError):
            continue
        if len(generated) != 1:
            continue
        fields = ('shape', 'size', 'geometry', 'param', 'instances')
        if not all(generated[0].get(k) == obj.get(k) for k in fields):
            continue
        calls.append({'skill_id': record['skill_id'], 'params': record['params'],
                      'source_object_id': oid, 'label': obj['label'], 'material': obj.get('material')})
    return calls[:64]


def collect_feature_calls(raw_plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract only explicit model-authored skill invocations, before validation strips them."""
    scene = raw_plan.get('scene') if isinstance(raw_plan, dict) else None
    if not isinstance(scene, dict):
        return []
    calls: list[dict[str, Any]] = []
    library = scene.get('geometry_library')
    objects = scene.get('objects')
    used_recipes = set()
    if isinstance(objects, list):
        for obj in objects:
            if isinstance(obj, dict):
                ref = obj.get('geometry_id')
                if isinstance(ref, str):
                    used_recipes.add(ref)
                geometry = obj.get('geometry')
                if isinstance(geometry, dict) and isinstance(geometry.get('geometry_id'), str):
                    used_recipes.add(geometry['geometry_id'])
    if isinstance(library, dict):
        for key, recipe in library.items():
            feature = recipe.get('feature') if isinstance(recipe, dict) else None
            if isinstance(feature, dict) and key in used_recipes:
                calls.append({'skill_id': feature.get('name'), 'params': feature.get('params', {}),
                              'label': str(key)[:100]})
    if isinstance(objects, list):
        for obj in objects:
            feature = obj.get('feature') if isinstance(obj, dict) else None
            if isinstance(feature, dict):
                calls.append({'skill_id': feature.get('name'), 'params': feature.get('params', {}),
                              'source_object_id': obj.get('id'),
                              'label': str(obj.get('label', ''))[:100],
                              'material': obj.get('material'),
                              'anchors': obj.get('attachments', []) if isinstance(obj.get('attachments'), list) else []})
            if isinstance(obj, dict) and 'construction' in obj:
                # Record only builders that actually compiled successfully. The
                # source ID and emitted IDs allow staged assembly to verify that
                # their geometry survived its final patch.
                from backend.spatial.construction_compiler import compile_construction
                try:
                    _, executed = compile_construction(obj)
                except (TypeError, ValueError):
                    continue  # The ordinary plan validator will reject the graph.
                calls.extend({'skill_id': entry['skill_id'], 'params': entry['params'],
                              'source_object_id': obj.get('id'), 'generated_ids': entry['generated_ids'],
                              'construction': True, 'label': str(obj.get('label', ''))[:100],
                              **({'enrichment': copy.deepcopy(entry['enrichment'])} if 'enrichment' in entry else {})}
                             for entry in executed)
    return calls[:64]
