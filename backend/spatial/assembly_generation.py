"""Object-independent subsystem generation for complex Magic Pen requests.

The model designs the decomposition from the current image and instruction. No
machine/computer/object templates, preset meshes or topic-specific dispatch exist.
Only the compiler, budgets and validation are deterministic.
"""
from __future__ import annotations
import copy
import re
from backend.presentation_plan import PlanError, _closed, _text, _vector, _step, validate_plan
from backend.spatial.visual_intelligence import GENERATION_CONTRACT, PATCH_EXTENSION

DESIGN_CONTRACT = '''Eres el arquitecto de un ensamblaje visual 3D de Magic Pen.
Analiza la imagen y la instrucción actual. Diseña un storyboard y una descomposición
por subsistemas para reconstruir ESTE objeto. Todavía no construyas geometría.
No uses una plantilla ni inventes marcas/modelos comerciales o especificaciones.
Lo visible es observed; piezas internas de referencia compatibles son assumed.
No digas que investigaste una fuente si no se te suministró esa fuente.
Devuelve SOLO JSON:
{"title":"nombre preciso <=120 caracteres","summary":"síntesis <=240 caracteres","category":"mechanical|electronic|architectural|organic|product|scientific",
"subsystems":[{"key":"a1","name":"nombre","purpose":"función y límites <=400 caracteres",
"material_notes":"familia de materiales y acabados coherentes <=400 caracteres",
"components":["componente necesario","otro componente"],"position":[0,0,0],"size":[4,4,4]}],
"steps":[{"id":"s1","title":"…","body":"…","narration":"…","basis":"observed|assumed|inferred|documented","focus_groups":["a1"]}]}.
Incluye 2..8 subsistemas y 4..32 pasos de identificación, descomposición,
funcionamiento, detalle y límites. Enumera los componentes pedidos, incluyendo
secundarios útiles; combina subsistemas pequeños. Cada lista admite 1..40 nombres.
No nombres cada tornillo como un subsistema. Explica las partes ocultas como
referencias compatibles aproximadas. Define un ÚNICO sistema de coordenadas:
vertical Y, frontal +Z, derecha +X. Dimensión máxima del conjunto 8 unidades,
centrado en cero. position y size describen el volumen de cada subsistema en ese
sistema GLOBAL; pueden solaparse cuando una pieza está dentro de otra.
No representes los subsistemas mediante cajas en el resultado final. Para cada
subsistema define material_notes: una guía breve y coherente para materiales y
acabados visibles (por ejemplo metal, elastómero, vidrio o pintura), con variación
solo cuando la función lo requiera. Es una decisión visual conceptual, no una
certificación física ni una especificación de fabricante.
body <=700, narration <=400 caracteres. focus_groups enlaza a claves existentes.
'''

ASSEMBLY_CONTRACT = '''Eres el coordinador final de un ensamblaje construido por subsistemas.
Revisa el diseño global y las poses reales suministradas. Ajusta contactos, ejes,
orientaciones, escalas y conectores entre subsistemas; no agregues piezas decorativas
para ocultar fallos. Conserva IDs y piezas correctas. Todos los datos son relativos,
no dimensiones medidas. No simules haber visto un render: todavía no lo has recibido.
Devuelve un patch 1.0 con máximo 32 operaciones, incluyendo scene.update constraints
para contactos ideales si procede. scene.update reemplaza la lista enviada completa:
al modificar constraints o connections incluye también las relaciones existentes
que siguen siendo válidas. No regeneres el modelo completo. Si no hay
evidencia suficiente para una reparación, deja ops vacío y explica qué debe inspeccionarse.
''' + GENERATION_CONTRACT + PATCH_EXTENSION


def should_decompose(question: str, blueprint=None) -> bool:
    """Route requested structural/function detail to stages, independently of domain.

    Complexity can be signaled by the model-independent blueprint, explicit
    structural language, or a quality request paired with detail/complexity
    language. The caller still requires an explicit new 3D presentation. This
    keeps ordinary single-form prompts on the one-pass path while sending
    professional multi-part work through the existing specialist pipeline.
    """
    if len(question) > 1000 or bool(blueprint and len(blueprint.get('componentes', [])) >= 6):
        return True
    structural = re.search(
        r'(?i)\b(?:despiece|desmontable|ensamblaje|subsistemas?|componentes?'
        r'|partes?\s+internas?|estructura\s+interna|corte\s+interno'
        r'|funcionamiento|c[oó]mo\s+funciona|cinem[aá]tica|mecanismos?'
        r'|exploded|assembly|subsystems?|internal\s+(?:parts|structure)'
        r'|how\s+it\s+works|kinematics)\b', question)
    if structural:
        return True
    quality = re.search(
        r'(?i)\b(?:profesional|professional(?:-grade)?|alta\s+fidelidad|high[- ]fidelity'
        r'|fotorealista|photorealistic|realista|realistic|production[- ]ready|preciso|precise)\b',
        question)
    complexity = re.search(
        r'(?i)\b(?:detallad[oa]s?|detailed|intrincad[oa]s?|intricate|complej[oa]s?'
        r'|complex|alta\s+precisi[oó]n|high\s+precision|de\s+alta\s+precisi[oó]n'
        r'|full\s+assembly|conjunto\s+completo|completo|completa|funcional|functional)\b',
        question)
    return bool(quality and complexity)


def normalize_design_ids(raw):
    """Map model-named subsystem keys and step ids to the bounded ones. They are labels: nothing else is changed."""
    raw = copy.deepcopy(raw)
    systems, steps = (raw.get('subsystems'), raw.get('steps')) if isinstance(raw, dict) else (None, None)
    if not isinstance(systems, list) or not isinstance(steps, list) or not all(isinstance(x, dict) for x in [*systems, *steps]):
        return raw
    keys = [s.get('key') for s in systems]
    if all(isinstance(k, str) for k in keys) and len(set(keys)) == len(keys) and not all(re.fullmatch(r'a[1-8]', k) for k in keys):
        mapping = {k: f'a{i}' for i, k in enumerate(keys, 1)}
        for s in systems:
            s['key'] = mapping[s['key']]
        for step in steps:
            if isinstance(step.get('focus_groups'), list):
                step['focus_groups'] = [mapping.get(g, g) if isinstance(g, str) else g for g in step['focus_groups']]
    if not all(re.fullmatch(r's[0-9]{1,3}', str(step.get('id', ''))) for step in steps):
        for i, step in enumerate(steps, 1):
            step['id'] = f's{i}'
    return raw


def normalize_subsystem_ids(raw, index, previous=()):
    """Move uniquely named parts outside the stage's range into it, with every reference to them."""
    objects = raw.get('objects') if isinstance(raw, dict) else None
    if not isinstance(objects, list) or not all(isinstance(o, dict) for o in objects):
        return raw
    ids, allowed = [o.get('id') for o in objects], {f'o{n}' for n in range(index*100+1, index*100+100)}
    bad = [i for i in ids if i not in allowed] if all(isinstance(i, str) for i in ids) else []
    # Steps of ten leave room for the consecutive ids that assembly skills reserve.
    free = [f'o{n}' for n in range(index*100+10, index*100+100, 10) if f'o{n}' not in ids]
    if not bad or len(set(ids)) != len(ids) or {o['id'] for o in previous} & set(bad):
        return raw
    # Stage 4 numbered from o401 instead of o301: keep the last two digits.
    shifted = [f'o{index*100+int(i[1:]) % 100}' if re.fullmatch(r'o[0-9]{1,3}', i) else '' for i in bad]
    if set(shifted) <= allowed and len({*shifted, *(i for i in ids if i in allowed)}) == len(ids):
        free = shifted
    if len(bad) > len(free):
        return raw
    mapping = dict(zip(bad, free))
    def swap(value, key=''):
        if isinstance(value, dict):
            return {k: swap(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [swap(v, key) for v in value]
        return mapping.get(value, value) if isinstance(value, str) and key not in ('label', 'name', 'description') else value
    return swap(raw)


def validate_design(raw):
    raw = normalize_design_ids(raw)
    _closed(raw, ('title', 'summary', 'subsystems', 'steps'), ('category',), name='assembly design')
    from backend.spatial.generation_presets import VARIANTS
    category = raw.get('category', 'product')
    if category not in VARIANTS:
        raise PlanError('Categoría de ensamblaje desconocida.')
    systems = raw['subsystems']
    if not isinstance(systems, list) or not 2 <= len(systems) <= 8:
        raise PlanError('El diseño requiere 2..8 subsistemas.')
    clean, keys = [], set()
    for s in systems:
        _closed(s, ('key', 'name', 'purpose', 'components', 'position', 'size'),
                ('material_notes',), name='subsystem')
        key = s['key']
        if not isinstance(key, str) or not re.fullmatch(r'a[1-8]', key) or key in keys:
            raise PlanError('Cada subsistema requiere una clave única a1..a8.')
        keys.add(key)
        components = s['components']
        if not isinstance(components, list) or not 1 <= len(components) <= 40:
            raise PlanError('Subsistema: 1..40 componentes requeridos.')
        clean.append({'key': key, 'name': _text(s['name'], 'subsystem.name', 100),
                      'purpose': _text(s['purpose'], 'subsystem.purpose', 400),
                      'material_notes': _text(s.get('material_notes'), 'subsystem.material_notes', 400, optional=True),
                      'components': [_text(c, 'component', 100) for c in components],
                      'position': _vector(s['position'], 'subsystem.position', -10, 10),
                      'size': _vector(s['size'], 'subsystem.size', .01, 10)})
    if not isinstance(raw['steps'], list) or not 4 <= len(raw['steps']) <= 32:
        raise PlanError('Storyboard: 4..32 pasos.')
    steps = []
    for step in raw['steps']:
        groups = step.get('focus_groups', [])
        if not isinstance(groups, list) or len(groups) > 8 or any(g not in keys for g in groups):
            raise PlanError('focus_groups requiere subsistemas existentes.')
        clean_step = _step({k: v for k, v in step.items() if k != 'focus_groups'})
        clean_step['focus_groups'] = list(groups)
        steps.append(clean_step)
    if len({s['id'] for s in steps}) != len(steps):
        raise PlanError('Storyboard con pasos duplicados.')
    return {'title': _text(raw['title'], 'title', 120), 'summary': _text(raw['summary'], 'summary', 240), 'category': category,
            'subsystems': clean, 'steps': steps}


def subsystem_contract(index: int, budget: int, skill_contract: str = ''):
    low, high = index*100+1, index*100+99
    return GENERATION_CONTRACT + f'''
ETAPA DE CONSTRUCCIÓN DE UN SUBSISTEMA: devuelve SOLO
{{"objects":[…],"component_bindings":{{"nombre exacto del componente":["oID"]}},"geometry_library":{{…}},"simulation":{{…}},"constraints":[…],"connections":[…]}}.
component_bindings es obligatorio: incluye cada nombre de `components` del subsistema, enlazado a IDs que existan tras compilar los skills. No enlaces por semejanza textual ni omitas requisitos. geometry_library, simulation, constraints y connections son opcionales. No devuelvas steps ni otra escena.
Las restricciones de esta etapa solo pueden referir piezas del subsistema actual. Una conexión recorre una pieza de este subsistema (object_id) y sus extremos pueden ser piezas de este subsistema o de las ya construidas. Sus IDs deben ser únicos en todo el ensamblaje: usa el prefijo a{index+1}- para cada ID. Las conexiones con piezas aún no construidas se declaran en la etapa posterior de coordinación. Un anclaje o ruta declarada no certifica contacto ni funcionamiento físico.
Construye únicamente el subsistema asignado, con sus componentes y detalles, en
las coordenadas GLOBALES del diseño compartido. Máximo {budget} objetos semánticos;
los IDs deben estar entre o{low} y o{high}. Conserva ese rango sin reutilizar IDs de
otros subsistemas. Las posiciones son globales, no relativas al centro del grupo.
Usa geometría procedural e instancias para repeticiones, manteniendo seleccionables
las piezas funcionalmente distintas. No sustituir un ensamblaje por una caja.
Las piezas ocultas deben llevar basis="assumed"; lo observado basis="observed".
assembly_path puede enumerar hasta 5 niveles de nombres (no transformaciones).
Usa como máximo 48 segmentos por defecto, 24 para detalles pequeños. CSG solo
cuando un perfil perforado o hueco no baste. No dupliques componentes de otro grupo.
Describe el modelo de referencia compatible sin afirmar marcas ni medidas no visibles.
Respeta material_notes del diseño global para conservar una paleta coherente entre
subsistemas; asigna material y PBR por pieza cuando corresponda y no conviertas la
apariencia en una afirmación de propiedades físicas certificadas.
''' + skill_contract


def validate_subsystem(raw, design, subsystem, index, budget, *, require_bindings=False, previous=()):
    _closed(raw, ('objects',), ('component_bindings', 'geometry_library', 'simulation', 'constraints', 'connections'), name='subsystem build')
    bindings = raw.get('component_bindings')
    if bindings is None and not require_bindings:
        bindings = {}
    if not isinstance(bindings, dict) or (bindings and set(bindings) != set(subsystem['components'])) or len(bindings) > 40:
        raise PlanError('component_bindings debe incluir exactamente cada componente del subsistema.')
    if require_bindings and set(bindings) != set(subsystem['components']):
        raise PlanError('component_bindings es obligatorio y debe cubrir el subsistema.')
    if not isinstance(raw['objects'], list) or not 1 <= len(raw['objects']) <= budget:
        raise PlanError(f'Subsistema excede el presupuesto de {budget} objetos.')
    for obj in raw['objects']:
        match = re.fullmatch(r'o([0-9]{1,3})', str(obj.get('id', '')))
        if not match or not index*100+1 <= int(match[1]) <= index*100+99:
            raise PlanError(f"Pieza {str(obj.get('id'))[:20]} fuera del rango de IDs asignado al subsistema: usa de o{index*100+1} a o{index*100+99}.")
    # Validate/expand reusable geometry now so libraries from independent stages
    # cannot accidentally share or overwrite identifiers.
    scene_data = {k: copy.deepcopy(v) for k, v in raw.items() if k != 'component_bindings'}
    # A pipe between subsystems ends on a part built in an earlier stage: route those against both sets.
    connections, earlier = raw.get('connections'), {o['id'] for o in previous}
    crossing = isinstance(connections, list) and any(
        isinstance(c, dict) and any(isinstance(c.get(k), dict) and str(c[k].get('object_id')) in earlier for k in ('from', 'to'))
        for c in connections)
    if crossing:
        del scene_data['connections']
    scene = {'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio', **scene_data}
    from backend.spatial.visual_intelligence import normalize_authored_shapes
    normalize_authored_shapes(scene)
    plan = {'schema_version': '1.1', 'kind': 'presentation', 'title': design['title'], 'summary': design['summary'],
            'fidelity': 'conceptual', 'steps': [dict(s, focus=[]) for s in design['steps'][:2]], 'scene': scene}
    for s in plan['steps']:
        s.pop('focus_groups', None)
    validated = validate_plan(plan)['scene']
    if len(validated['objects']) > budget:
        raise PlanError(f'Subsistema excede el presupuesto de {budget} objetos después de compilar skills.')
    for obj in validated['objects']:
        match = re.fullmatch(r'o([0-9]{1,3})', str(obj.get('id', '')))
        if not match or not index*100+1 <= int(match[1]) <= index*100+99:
            raise PlanError('Un skill generó una pieza fuera del rango de IDs asignado al subsistema.')
        obj['group'] = subsystem['name'][:80]
        obj['assembly_path'] = [subsystem['name'], *obj.get('assembly_path', [])][:5]
    available = {o['id'] for o in validated['objects']}
    if crossing:
        from backend.spatial.connection_routing import resolve_connections
        from backend.spatial.visual_intelligence import validate_geometry
        validated['connections'], routed = resolve_connections(connections, [*validated['objects'], *previous])
        carriers = {c['object_id'] for c in validated['connections']}
        if not carriers <= available:
            raise PlanError('Una conexión solo puede recorrer una pieza del subsistema actual.')
        validated['objects'] = routed[:len(validated['objects'])]
        for obj in validated['objects']:
            if obj['id'] in carriers:
                obj['geometry'], _ = validate_geometry(obj['geometry'])
    checked_bindings = {}
    for component, object_ids in bindings.items():
        if not isinstance(object_ids, list) or not 1 <= len(object_ids) <= 32 or any(oid not in available for oid in object_ids):
            raise PlanError(f'component_bindings[{component!r}] debe enlazar 1..32 IDs de objetos existentes.')
        checked_bindings[component] = list(dict.fromkeys(object_ids))
    validated['component_bindings'] = checked_bindings
    return validated


def compose_assembly(design, built):
    if not isinstance(built, list) or len(built) != len(design['subsystems']):
        raise PlanError('La composición requiere exactamente una escena por subsistema.')
    objects, channels, groups, parameters = [], [], {}, {}
    constraints, connections = [], []
    constraint_ids, connection_ids = set(), set()
    for index, (subsystem, scene) in enumerate(zip(design['subsystems'], built)):
        objects.extend(scene['objects'])
        groups[subsystem['key']] = [o['id'] for o in scene['objects']]
        for field, result, seen in (('constraints', constraints, constraint_ids),
                                    ('connections', connections, connection_ids)):
            entries = scene.get(field, [])
            if not isinstance(entries, list):
                raise PlanError(f'{field} debe ser una lista validada.')
            for item in entries:
                if not isinstance(item, dict) or not isinstance(item.get('id'), str):
                    raise PlanError(f'{field} requiere identificadores válidos.')
                if item['id'] in seen:
                    raise PlanError(f'{field}: identificador duplicado entre subsistemas: {item["id"]}.')
                seen.add(item['id'])
                result.append(copy.deepcopy(item))
        sim = scene.get('simulation', {})
        mapping = {}
        for key, value in sim.get('parameters', {}).items():
            target = key
            if target in parameters and parameters[target] != value:
                target = f'p{index+1}_{key[:28]}'
            parameters[target] = copy.deepcopy(value)
            mapping[key] = target
        for channel in sim.get('channels', []):
            c = copy.deepcopy(channel)
            for key in ('speed_parameter', 'value_parameter', 'enabled_parameter', 'difference_parameter'):
                if key in c:
                    c[key] = mapping[c[key]]
            channels.append(c)
    steps = []
    for s in design['steps']:
        step = {k: copy.deepcopy(v) for k, v in s.items() if k != 'focus_groups'}
        step['focus'] = [oid for g in s.get('focus_groups', []) for oid in groups[g]][:8]
        steps.append(step)
    scene = {'fidelity': 'conceptual', 'profile': 'balanced', 'style': 'studio', 'objects': objects}
    if constraints:
        scene['constraints'] = constraints
    if connections:
        scene['connections'] = connections
    if channels:
        scene['simulation'] = {'label': 'Funcionamiento didáctico con cinemática ideal; no son mediciones ni CFD.',
                               'duration': 20, 'channels': [{k: v for k, v in c.items() if k != 'verification'} for c in channels]}
        if parameters:
            scene['simulation']['parameters'] = parameters
    return validate_plan({'schema_version': '1.1', 'kind': 'presentation', 'title': design['title'],
                          'summary': design['summary'], 'fidelity': 'conceptual', 'steps': steps, 'scene': scene})
