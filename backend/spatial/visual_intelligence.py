"""Magic Pen VIE 1.1: bounded, declarative geometry and teaching plans.

LLMs describe parts; no model-authored code is evaluated. Presentation 1.0 stays
unchanged. A 1.1 plan is also losslessly importable into the canonical SceneDocument
2.0. Geometry tessellation runs in a disposable browser worker, not on the UI thread.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from typing import Any

from backend.presentation_plan import (
    PlanError, _closed, _text, _vector, _step, _diagram, _overlays, _object,
    SHAPES, MATERIALS, OBJECT_ID,
)

VERSION = '1.1'
CODEX_ENVELOPE_SCHEMA = {'type': 'object', 'additionalProperties': False,
                         'properties': {'plan_json': {'type': 'string'}}, 'required': ['plan_json']}


def normalize_authored_shapes(scene):
    """Keep a model's explicit geometry when it also supplied a primitive tag."""
    normalized = []
    if not isinstance(scene, dict) or not isinstance(scene.get('objects'), list):
        return normalized
    for obj in scene['objects']:
        if not isinstance(obj, dict) or any(key in obj for key in ('component', 'construction', 'feature')):
            continue
        if (obj.get('shape') in ('box', 'cylinder', 'cone', 'sphere', 'ellipsoid', 'torus', 'tube', 'plane')
                and ('geometry' in obj) != ('geometry_id' in obj)):
            obj['shape'] = 'procedural'
            normalized.append(obj.get('id'))
    return normalized
# Design budgets, not hardware/FPS claims. The master recipe is never decimated.
PROFILES = {
    'light': {'triangles': 75000, 'parts': 96, 'instances': 256, 'segments': 24, 'pixel_ratio': 1.0},
    'balanced': {'triangles': 250000, 'parts': 192, 'instances': 512, 'segments': 48, 'pixel_ratio': 1.5},
    'professional': {'triangles': 500000, 'parts': 256, 'instances': 768, 'segments': 64, 'pixel_ratio': 1.75},
    'maximum': {'triangles': 3000000, 'parts': 768, 'instances': 6144, 'segments': 96, 'pixel_ratio': 2.0},
}
STYLES = ('studio', 'obsidian', 'photoreal', 'blueprint', 'xray', 'cutaway')
# Procedural surface finishes rendered as bump/roughness/albedo maps (no extra triangles).
PBR_FINISHES = (
    'anodized', 'brushed', 'braided', 'pcb', 'pcb_silkscreen', 'abs_matte', 'abs_satin',
    'painted', 'knurl', 'silicon', 'wood', 'organic', 'ceramic', 'translucent_diffuser',
)
RGB_GRADIENTS = ('rainbow_radial', 'rainbow_linear', 'cyan_magenta_linear', 'cyan_blue_linear', 'blade_soft')
OPS = ('extrude', 'revolve', 'loft', 'sweep', 'mesh', 'surface', 'helix', 'blade', 'bezier', 'nurbs', 'csg', 'shell', 'pattern', 'section')

GENERATION_CONTRACT = '''Eres el diseñador técnico y profesor visual de Magic Pen de AXX.
Devuelve SOLO JSON válido, sin código, HTML, shaders ni Markdown. Diseña el objeto
solicitado por el usuario; la captura es una referencia cuando contiene ese objeto,
no una orden de ignorar la pregunta. No uses un motor de combustión como sustituto
de un motor eléctrico. No inventes cotas ni precisión CAD. Separa observación,
conocimiento documentado, inferencias y suposiciones. Sin fuentes accesibles no
afirmes haber investigado. Las referencias internas ocultas se marcan assumed.

CONTRATO (todos los tamaños y posiciones en unidades relativas, eje vertical Y):
{"schema_version":"1.1","kind":"presentation","title":"…","summary":"…",
"fidelity":"conceptual","steps":[{"id":"s1","title":"…","body":"…",
"narration":"…","basis":"assumed","focus":["o1"]}],
"scene":{"fidelity":"conceptual","profile":"balanced","style":"studio",
"objects":[{"id":"o1","label":"nombre técnico","shape":"procedural",
"size":[2,3,2],"position":[0,0,0],"rotation":[0,0,0],"color":"#8899aa",
"material":"metal_brushed","group":"subsistema","geometry":{"op":"revolve",
"profile":[[0.25,-1],[0.8,-1],[1,-0.8],[1,0.8],[0.8,1],[0.25,1],[0.25,-1]],"segments":48}}]}}

PLANIFICA antes de generar: identidad, silueta, subsistemas, piezas funcionales,
uniones, materiales, explicación y límites. Construye por subsistemas con group.
title máximo 120 caracteres; summary máximo 240 caracteres.
Mantén identidad o1..o999 estable para foco y edición incremental. Cada pieza es
independiente y reconocible. Ajusta el conjunto a unas 8 unidades, centrado en cero.
size es la caja envolvente antes de rotation (grados); geometry se ajusta a esa caja.
position/explode son vectores [-20,20], size [.01,20]. Conserva contactos, espesores,
Todas las coordenadas de geometry son LOCALES a la pieza, nunca globales: la
transformación position/rotation se aplica después. No sumes dos veces el centro
del subsistema. Los tubos/cables deben usar coordenadas locales y fit="bounds"
salvo que necesiten un pivote explícito para animación.
simetrías y alineación. No apiles cubos para imitar piezas curvas. Usa perfiles con
orificios, biseles, cambios de sección y barridos cuando describan mejor la pieza.

GEOMETRÍA tipada, sin expresiones ejecutables:
extrude: {"op":"extrude","profile":[[x,y],…],"holes":[[[x,y],…]],"hole_pattern":{"radius":0.06,"grid":{"nx":4,"ny":4,"dx":0.2,"dy":0.2,"origin":[-0.3,-0.3]}},"corner_radius":0.08,"depth":1,"bevel":0.03,"bevel_segments":3,"segments":24}.
  Perfil 2D cerrado (3..64 puntos); agujeros o patrones de agujeros (grid/radial); bevel_segments=1 para chaflán, >=3 para fillet; extruye sobre Z.
revolve: {"op":"revolve","profile":[[radio,y],…],"segments":48,"angle":360,"tolerance":0.002}.
  Radio >=0; perfil incluye cambios de sección y pared interna; gira sobre Y.
loft: {"op":"loft","sections":[{"y":-1,"profile":[[x,z],…]},{"y":1,"profile":[[x,z],…]}],"closed":true}.
  2..16 secciones, igual número de puntos por contorno (3..64); y creciente.
sweep: {"op":"sweep","path":[[x,y,z],…],"radius":0.12,"segments":48,"radial_segments":12,"closed":false,"caps":true}.
  Conductos/cables de sección circular siguiendo 2..64 puntos; no uses cilindros desconectados.
helix: {"op":"helix","radius":1,"wire":0.08,"turns":5,"height":2,"segments":96,"radial_segments":8}.
mesh: {"op":"mesh","vertices":[[x,y,z],…],"faces":[[a,b,c],…]}.
  Índices enteros desde cero, caras no degeneradas, máximo 512 vértices/1024 caras.
blade: {"op":"blade","root_radius":0.3,"span":1,"root_chord":0.6,"tip_chord":0.3,
"thickness":0.06,"root_twist":35,"tip_twist":12,"sweep":0.3,"camber":0.08,"segments":24,"span_segments":8}.
  Aspa curva maciza de referencia: radio sobre +X, eje del rotor Y, cuerda sobre Z.
  Conserva pivote en cero (fit="none" por defecto); patrón radial con instancias
  giradas sobre Y. No es un perfil aerodinámico certificado. No representes aspas
  curvas mediante discos lisos o rectángulos. Un rotor puede compartir la receta
  de aspa y tener su cubo, marco y apoyos como piezas independientes.
surface: {"op":"surface","rows":[[[x,y,z],…],…],"thickness":0.05}.
  Rejilla rectangular 2..32 filas/columnas, sin fórmulas ni código; thickness opcional para espesor sólido.
bezier: {"op":"bezier","control_points":[[[x,y,z],…],…],"segments":32,"v_segments":32,"thickness":0.05}.
  Red rectangular de 2..8 filas × 2..8 columnas de controles (grado n-1); thickness opcional cierra la lámina.
nurbs: {"op":"nurbs","control_points":[[[x,y,z],…],…],"weights":[[1,1,…],…],
"degree_u":2,"degree_v":1,"knots_u":[0,0,0,1,1,1],"knots_v":[0,0,1,1],"segments":32,"v_segments":24,"thickness":0.05}.
  2..12 filas/columnas, grados 1..3 menores al número de controles del eje.
  U recorre columnas y V filas. Pesos positivos; nudos no decrecientes y clamped,
  longitud controles+grado+1. thickness opcional genera pared sólida.
shell: {"op":"shell","child":{geometría},"thickness":0.08,"open":"z+"}.
  Ahueca un sólido manteniendo espesor real; open opcional (x+|x-|y+|y-|z+|z-) abre una cara.
pattern lineal: {"op":"pattern","mode":"linear","count":6,"step":[0.4,0,0],"child":{geometría}}.
pattern radial: {"op":"pattern","mode":"radial","count":6,"axis":"y","angle":360,"center":[0,0,0],"child":{geometría}}.
  En radial axis es una cadena "x", "y" o "z", nunca un vector; no incluyas step. En linear usa step y omite axis, angle y center.
section: {"op":"section","axis":"x|y|z","offset":0,"keep":"below|above","child":{geometría}}.
  Corte booleano con tapa sólida en el plano de sección.
csg: {"op":"csg","operation":"difference|union|intersection","left":{geometría},"right":{geometría},"right_position":[x,y,z]}.
  Sólidos cerrados, profundidad <=3; reserva CSG para cavidades y uniones necesarias.
Todas las geometrías pueden incluir "mirror":"x|y|z" y "crease":0..89 (grados de suavizado). No nombres operaciones no soportadas.
Opcional "fit":"none" conserva las coordenadas y el pivote de la receta sin centrar ni
normalizar: úsalo para sectores de revolución o aspas en patrones radiales. El
valor por defecto "bounds" centra la geometría y la ajusta a size.
Puedes reutilizar una receta con "geometry_id":"g1" en lugar de geometry y
"geometry_library":{"g1":{geometría}} dentro de scene (máximo 64 recetas).
Para tornillos/aletas/patrones añade a la pieza "instances":[{"position":[x,y,z],"rotation":[0,0,0],"scale":[1,1,1]},…].
Cada instancia puede incluir color="#rrggbb" para variación cromática como iluminación RGB.
  Son transformaciones locales adicionales (incluye la instancia inicial); un solo componente seleccionable.
Alternativa para formas sencillas: shape box/sphere/cylinder/cone/torus/tube/ellipsoid/gear/flange/heatsink/piston/connecting_rod/crankshaft/engine_cylinder,
size, position, color, material y opcional param, sin geometry. No conviertas formas desconocidas en cajas.
Materiales: metal_brushed,metal_polished,metal_anodized,plastic,rubber,glass,ceramic,wood,fabric,stone,paint,emissive.
Cada pieza admite "pbr":{"roughness":0.35,"metalness":0.9,"opacity":1,"clearcoat":0.1,"transmission":0,"ior":1.5,"emissive_intensity":0}.
Estilos: studio,obsidian,photoreal,blueprint,xray,cutaway. No prometas fotorrealismo medido.
Presupuesto balanced: <=192 piezas, <=512 instancias totales, <=250000 triángulos estimados.
La complejidad útil tiene prioridad: usa de 12 a 40 piezas semánticas para un mecanismo
complejo, con detalles procedurales e instancias; no gastes tokens en cientos de cubos.

EXPLICACIÓN: 2..32 pasos según la pregunta, no hay límite artificial de ocho.
Identificación → descomposición → funcionamiento → detalle → interacción → límites.
body 1..700 caracteres, narration 1..400; explica causa y efecto y funciones de piezas.
basis=observed|documented|inferred|assumed. focus hasta 8 IDs existentes por paso.
Opcional por paso: "view":{"theta":0.7,"phi":1.1,"distance":10,"explode":0,"section":"none|x|y|z","section_offset":0}.
view.explode es una fracción entre 0 y 1, nunca una distancia. Unir=0, despiece=1.

SIMULACIÓN opcional dentro de scene:
"simulation":{"label":"Cinemática ideal ilustrativa; no CFD ni validación de ingeniería",
"duration":12,"channels":[{"kind":"rotate","object_id":"o2","axis":"y","speed":1,"phase":0}]}
kind rotate: ángulo=phase+speed*t (radianes). kind slide: desplazamiento=amplitude*sin(speed*t+phase), eje x/y/z.
kind gear: como rotate con "ratio":-0.5 y speed de la entrada; ratio debe reflejar los dientes.
kind slider_crank: objeto pistón, eje y, "radius":0.5,"rod_length":2,"speed":1,"phase":0;
kind open_differential: canales separados para carrier, left y right con el mismo speed_parameter y difference_parameter, axis alineado con cada eje. La velocidad del portador es la media de las velocidades de los semiejes. Es una cinemática ideal, no verifica contacto entre dientes.
desplazamiento desde PMS=r+L-r*cos(a)-sqrt(L²-r²*sin(a)²). rod_length>radius.
No inventes presión/temperatura/potencia a partir de la animación. No uses animaciones sin relación física.
simulation puede incluir "parameters":{"rpm":{"label":"Velocidad","min":0,"max":2000,"value":600,"unit":"rpm"}}.
Máximo 12 parámetros. Un canal puede usar speed_parameter="rpm" y gain=0.104719755
para convertir rpm a rad/s; enabled_parameter puede enlazar un parámetro 0..1 de
encendido. kind="flow" admite path=[[x,y,z],…] y mueve partículas sobre ese camino;
kind="thermal" usa value_parameter para una intensidad cromática 0..1; kind="signal"
produce un pulso de luz. Flujos y colores térmicos son exclusivamente ilustrativos,
no temperaturas ni consumos medidos. Etiqueta esa limitación en simulation.label.

DIAGRAMAS: Para software, procesos, algoritmos o matemáticas usa diagram 2D y omite scene
si 3D no ayuda. Hasta 32 nodos/48 enlaces, sin superposición:
"diagram":{"nodes":[{"id":"d1","label":"…","step_id":"s1","bounds":[0.05,0.1,0.25,0.2]}],
"edges":[{"from":"d1","to":"d2","label":"dato/relación"}]}.
Un nodo puede tener object_id para enlazar una pieza 3D. Los enlaces deben explicar
el proceso real, no flechas decorativas. Responde a la petición, no a una plantilla fija.
'''

PATCH_EXTENSION = ''' Para una presentación 1.1 conserva schema_version del patch "1.0" y las operaciones
existentes. object.update y object.add admiten geometry, geometry_id, instances y pbr.
Para reconstruir UNA pieza con un skill parametrizado, object.update admite
feature={"name":"skill_id","params":{...}}. Incluye todos los parámetros necesarios;
se acepta solo si el skill genera una pieza. Conserva ID, posición, orientación,
material y demás piezas; no afirmes que conexiones o contacto quedan verificados.
Para corregir orientación inconsistente de caras de UNA malla indexada usa
{"op":"mesh.orient","object_id":"o1"}. Alinea caras adyacentes sin modificar
vértices; no garantiza normales exteriores ni repara intersecciones.
step.update admite view. No cambies IDs ni piezas no afectadas. Puedes modificar
scene con {"op":"scene.update","style":"studio","simulation":{…}} y reemplazar
diagram con {"op":"diagram.replace","diagram":{…}}. Nunca devuelvas código.
ESTA ES UNA EDICIÓN: devuelve exclusivamente {"schema_version":"1.0","kind":"patch",
"answer":"…","ops":[…]}, nunca otra presentación. Máximo 32 operaciones; conserva
identidad, geometría, materiales y animaciones de toda pieza no afectada.'''

PATCH_EXTENSION += ''' Para coordinar el montaje, scene.update admite constraints y view.
constraints es una lista de {"id":"c1","kind":"attach","object_id":"o2","target_id":"o1",
"self_anchor":[0,0,0],"target_anchor":[1,0,0],"offset":[0,0,0]}.
Los anchors están en coordenadas LOCALES de cada pieza y offset en coordenadas
globales. El motor resuelve el contacto conservando rotaciones y escala. Un anclaje
por pieza, sin ciclos; no cambia las piezas sin anclaje. Son contactos ideales,
no verificación CAD. Para cámaras usa view con theta/phi en radianes, distance y
target=[x,y,z]. Corrige por objeto tanto el montaje como los perfiles; no introduzcas
una escena prefabricada. En geometry todos los puntos son locales: no dupliques
la traslación global de la pieza en un path con fit=none.'''

CONNECTION_CONTRACT = '''
CONEXIONES ANCLADAS, independientes del tipo de objeto: scene.connections admite
[{"id":"wire1","object_id":"o3","kind":"cable","from":{"object_id":"o1","anchor":[0,0,0],"connector_type":"power"},
"to":{"object_id":"o2","anchor":[0,0,0],"connector_type":"power"},"radius":0.03,"bend_radius":0.1,
"waypoints":[[0,1,0]],"avoid":[],"clearance":0.02}].
Máximo 48 rutas; object_id debe ser una pieza procedural sweep sin instancias y
escala uniforme. Sus anchors son LOCALES a cada pieza fuente/destino. waypoints
son GLOBALES y opcionales; el motor construye los extremos desde las poses reales.
Los tipos de conector deben ser compatibles. kind=cable|tube|signal.
avoid enumera hasta 12 obstáculos sólidos de envolvente size centrada sin instancias;
no uses una carcasa hueca entera como obstáculo sólido. El router busca caminos
alrededor de esas envolventes con holgura y curvas redondeadas; no certifica colisiones
CAD. Los tramos deben admitir bend_radius. Las rutas no pueden terminar en el aire.
scene.update admite connections; una actualización conserva las rutas no afectadas.
'''
GENERATION_CONTRACT += CONNECTION_CONTRACT
PATCH_EXTENSION += CONNECTION_CONTRACT
PATCH_EXTENSION += ''' Para mover un subsistema coherente usa una sola operación
{"op":"assembly.transform","object_ids":["o1","o2"],"translation":[0,0,0],
"rotation":[0,0,0],"pivot":[0,0,0],"scale":1}. La rotación en grados se aplica
en coordenadas globales alrededor del pivote; scale es uniforme. Se componen las
rotaciones, se conservan las recetas locales y los anclajes dentro del grupo.
No alteres geometry para trasladar un ensamblaje. Todas las piezas enumeradas
deben existir; no selecciones piezas de otro subsistema por conveniencia.'''


def _int(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise PlanError(f'{name}: entero de {low} a {high}.')
    return value


def scalar(value: Any, name: str, low: float, high: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise PlanError(f'{name}: número finito entre {low} y {high}.')
    return float(value)


def points(value, name, dimensions, minimum, maximum):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise PlanError(f'{name}: {minimum}..{maximum} puntos.')
    out = []
    for row in value:
        if not isinstance(row, list) or len(row) != dimensions:
            raise PlanError(f'{name}: puntos de {dimensions} coordenadas.')
        out.append([scalar(x, name, -20, 20) for x in row])
    return out


def contour(value, name='profile'):
    out = points(value, name, 2, 3, 64)
    # Closed contours from CAD and model output often repeat their first point.
    # Extrusion closes the path itself; keeping that point breaks rounded corners.
    if len(out) > 3 and out[0] == out[-1]:
        out.pop()
    # Only exact explicit closure is repaired. Near-coincident vertices could
    # represent intentional details, so reject rather than silently moving them.
    scale = max(max(p[i] for p in out) - min(p[i] for p in out) for i in (0, 1))
    tolerance = max(1e-10, scale * 1e-9)
    edges = list(zip(out, out[1:] + out[:1]))
    if any(math.dist(a, b) <= tolerance for a, b in edges):
        raise PlanError(f'{name}: vértices consecutivos duplicados o segmento degenerado.')
    area = sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(out, out[1:]+out[:1]))
    if abs(area) < 1e-8:
        raise PlanError(f'{name}: contorno sin área.')
    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def intersects(a, b, c, d):
        # Expanded bounding boxes plus signed orientations also catch touching
        # and overlapping non-adjacent segments; adjacent vertices are allowed.
        if (max(a[0], b[0]) + tolerance < min(c[0], d[0]) or
            max(c[0], d[0]) + tolerance < min(a[0], b[0]) or
            max(a[1], b[1]) + tolerance < min(c[1], d[1]) or
            max(c[1], d[1]) + tolerance < min(a[1], b[1])):
            return False
        eps = tolerance * max(math.dist(a, b), math.dist(c, d), tolerance)
        ab_c, ab_d = orientation(a, b, c), orientation(a, b, d)
        cd_a, cd_b = orientation(c, d, a), orientation(c, d, b)
        return ((ab_c <= eps and ab_d >= -eps or ab_d <= eps and ab_c >= -eps) and
                (cd_a <= eps and cd_b >= -eps or cd_b <= eps and cd_a >= -eps))

    for i, (a, b) in enumerate(edges):
        for j in range(i + 1, len(edges)):
            if j == i + 1 or (i == 0 and j == len(edges) - 1):
                continue
            if intersects(a, b, *edges[j]):
                raise PlanError(f'{name}: contorno autointersectado.')
    return out


def validate_geometry(raw, depth=0):
    """Closed recipe and conservative upper-bound triangle estimate (incl. CSG)."""
    if not isinstance(raw, dict) or raw.get('op') not in OPS or depth > 3:
        op = raw.get('op') if isinstance(raw, dict) else raw
        raise PlanError(f"Geometría no soportada ({str(op)[:30]}) o profundidad CSG >3. op admite: {', '.join(sorted(OPS))}.")
    op = raw['op']
    common = ('mirror', 'fit', 'crease')
    fields = {
        'extrude': (('profile', 'depth'), ('holes', 'bevel', 'bevel_thickness', 'segments', 'corner_radius', 'corner_segments', 'bevel_segments', 'hole_pattern')),
        'revolve': (('profile',), ('segments', 'angle', 'tolerance')),
        'loft': (('sections',), ('closed',)),
        'sweep': (('path', 'radius'), ('segments', 'radial_segments', 'closed', 'corner_radius', 'caps', 'tolerance', 'radius_end')),
        'helix': (('radius', 'wire', 'turns', 'height'), ('segments', 'radial_segments')),
        'mesh': (('vertices', 'faces'), ()),
        'blade': (('root_radius', 'span', 'root_chord', 'tip_chord', 'thickness'), ('root_twist', 'tip_twist', 'sweep', 'camber', 'segments', 'span_segments')),
        'surface': (('rows',), ('thickness',)),
        'bezier': (('control_points',), ('segments', 'v_segments', 'thickness')),
        'nurbs': (('control_points', 'degree_u', 'degree_v', 'knots_u', 'knots_v'), ('weights', 'segments', 'v_segments', 'thickness')),
        'csg': (('operation', 'left', 'right'), ('right_position',)),
        'shell': (('child', 'thickness'), ('open',)),
        'pattern': (('mode', 'count', 'child'), ('step', 'axis', 'angle', 'center')),
        'section': (('axis', 'offset', 'child'), ('keep',)),
    }
    required, optional = fields[op]
    _closed(raw, ('op', *required), (*optional, *common), name='geometry')
    g = copy.deepcopy(raw)
    if 'mirror' in g and g['mirror'] not in ('x', 'y', 'z'):
        raise PlanError('mirror requiere x, y o z.')
    if g.get('fit', 'bounds') not in ('bounds', 'none'):
        raise PlanError('geometry.fit requiere bounds o none.')
    for key in ('segments', 'radial_segments'):
        if key in optional:
            default = 96 if op == 'helix' and key == 'segments' else 48 if key == 'segments' else 12
            value = g.get(key, default)
            if type(value) is not int or not 4 <= value <= (192 if op == 'helix' else 96):
                raise PlanError(f'{key}: entero de 4 a {192 if op == "helix" else 96}.')
            g[key] = value
    if 'crease' in g:
        g['crease'] = scalar(g['crease'], 'crease', 0, 89)
    if 'tolerance' in g:
        g['tolerance'] = scalar(g['tolerance'], 'tolerance', 1e-4, 1)
    if 'caps' in g and type(g['caps']) is not bool:
        raise PlanError('caps debe ser booleano.')
    if 'closed' in g and type(g['closed']) is not bool:
        raise PlanError('closed debe ser booleano.')
    if op == 'extrude':
        g['profile'] = contour(g['profile'])
        holes = g.get('holes', [])
        if not isinstance(holes, list) or len(holes) > 12:
            raise PlanError('holes: máximo 12 contornos.')
        g['holes'] = [contour(h, 'hole') for h in holes]
        g['depth'] = scalar(g['depth'], 'depth', .001, 20)
        # Lateral radius and axial thickness are independent on a thin plate.
        # A large edge radius need not create an equally thick extrusion.
        g['bevel'] = scalar(g.get('bevel', 0), 'bevel', 0, 1)
        g['bevel_thickness'] = scalar(g.get('bevel_thickness', min(g['bevel'], g['depth']/3)), 'bevel_thickness', 0, g['depth']/2)
        if 'corner_radius' in g:
            g['corner_radius'] = scalar(g['corner_radius'], 'corner_radius', .001, 10)
        g['corner_segments'] = _int(g.get('corner_segments', 6), 'corner_segments', 1, 24)
        g['bevel_segments'] = _int(g.get('bevel_segments', 3), 'bevel_segments', 1, 12)
        extra = 0
        if 'hole_pattern' in g:
            hp = g['hole_pattern']
            _closed(hp, ('radius',), ('segments', 'grid', 'radial'), name='hole_pattern')
            hp['radius'] = scalar(hp['radius'], 'hole_pattern.radius', .001, 10)
            hp['segments'] = _int(hp.get('segments', 16), 'hole_pattern.segments', 6, 48)
            if not ('grid' in hp or 'radial' in hp):
                raise PlanError('hole_pattern requiere grid o radial.')
            holes_total = 0
            if 'grid' in hp:
                gr = hp['grid']
                _closed(gr, ('nx', 'ny', 'dx', 'dy', 'origin'), name='hole_pattern.grid')
                gr['nx'], gr['ny'] = _int(gr['nx'], 'grid.nx', 1, 16), _int(gr['ny'], 'grid.ny', 1, 16)
                gr['dx'], gr['dy'] = scalar(gr['dx'], 'grid.dx', .001, 20), scalar(gr['dy'], 'grid.dy', .001, 20)
                gr['origin'] = points([gr['origin']], 'grid.origin', 2, 1, 1)[0]
                holes_total += gr['nx'] * gr['ny']
            if 'radial' in hp:
                rd = hp['radial']
                _closed(rd, ('count', 'radius', 'center'), ('start_angle',), name='hole_pattern.radial')
                rd['count'] = _int(rd['count'], 'radial.count', 2, 64)
                rd['radius'] = scalar(rd['radius'], 'radial.radius', 0, 20)
                rd['center'] = points([rd['center']], 'radial.center', 2, 1, 1)[0]
                rd['start_angle'] = scalar(rd.get('start_angle', 0), 'radial.start_angle', -360, 360)
                holes_total += rd['count']
            if holes_total > 128 or len(g['holes']) + holes_total > 140:
                raise PlanError('hole_pattern: máximo 128 perforaciones.')
            extra = holes_total * hp['segments']
        count = len(g['profile']) + sum(map(len, g['holes'])) + extra
        triangles = count * (32 if g['bevel'] else 6)
    elif op == 'revolve':
        g['profile'] = points(g['profile'], 'profile', 2, 2, 64)
        if any(p[0] < 0 for p in g['profile']) or max(p[0] for p in g['profile']) <= 0:
            raise PlanError('revolve necesita radios no negativos y uno positivo.')
        g['angle'] = scalar(g.get('angle', 360), 'angle', 5, 360)
        triangles = len(g['profile']) * g['segments'] * 2
    elif op == 'loft':
        sections = g['sections']
        if not isinstance(sections, list) or not 2 <= len(sections) <= 16:
            raise PlanError('loft: 2..16 secciones.')
        for s in sections:
            _closed(s, ('y', 'profile'), name='section')
            s['y'] = scalar(s['y'], 'section.y', -20, 20)
            s['profile'] = contour(s['profile'])
        if len({len(s['profile']) for s in sections}) != 1 or any(a['y'] >= b['y'] for a, b in zip(sections, sections[1:])):
            raise PlanError('loft: contornos del mismo tamaño y secciones y crecientes.')
        triangles = len(sections) * len(sections[0]['profile']) * 4
    elif op in ('sweep', 'helix'):
        if op == 'sweep':
            g['path'] = points(g['path'], 'path', 3, 2, 64)
            if all(sum((a-b)**2 for a, b in zip(g['path'][0], p)) < 1e-10 for p in g['path']):
                raise PlanError('sweep: trayectoria sin longitud.')
            g['radius'] = scalar(g['radius'], 'radius', .001, 10)
            if 'radius_end' in g:
                g['radius_end'] = scalar(g['radius_end'], 'radius_end', .001, 10)
            if 'corner_radius' in g:
                g['corner_radius'] = scalar(g['corner_radius'], 'corner_radius', .001, 10)
                if g.get('closed'):
                    raise PlanError('El barrido de conexión redondeada debe ser abierto.')
                for a, b, c in zip(g['path'], g['path'][1:], g['path'][2:]):
                    u, v = [b[i]-a[i] for i in range(3)], [c[i]-b[i] for i in range(3)]
                    la, lb = math.sqrt(sum(x*x for x in u)), math.sqrt(sum(x*x for x in v))
                    if min(la, lb) < 1e-8:
                        raise PlanError('Conexión con puntos consecutivos duplicados.')
                    angle = math.acos(max(-1, min(1, sum(x*y for x,y in zip(u,v))/(la*lb))))
                    if angle > math.pi-1e-5 or g['corner_radius']*math.tan(angle/2) > .49*min(la, lb):
                        raise PlanError('El tramo no admite el radio de curvatura solicitado.')
        else:
            for key, low, high in (('radius', .001, 10), ('wire', .001, 2), ('turns', .1, 32), ('height', .001, 20)):
                g[key] = scalar(g[key], key, low, high)
            if g['wire'] >= g['radius']:
                raise PlanError('helix: wire debe ser menor que radius.')
        triangles = g['segments'] * g['radial_segments'] * 2 + g['radial_segments'] * 2
    elif op == 'blade':
        for key, lo, hi in (('root_radius', 0, 10), ('span', .01, 10), ('root_chord', .01, 5), ('tip_chord', .01, 5), ('thickness', .001, 1)):
            g[key] = scalar(g[key], 'blade.'+key, lo, hi)
        for key, default, lo, hi in (('root_twist', 35, -85, 85), ('tip_twist', 12, -85, 85), ('sweep', .2, -5, 5), ('camber', .08, -.4, .4)):
            g[key] = scalar(g.get(key, default), 'blade.'+key, lo, hi)
        g['span_segments'] = g.get('span_segments', 8)
        if type(g['span_segments']) is not int or not 2 <= g['span_segments'] <= 16:
            raise PlanError('blade.span_segments: entero 2..16.')
        g['fit'] = g.get('fit', 'none')
        triangles = (g['span_segments']+1)*g['segments']*2
    elif op == 'mesh':
        g['vertices'] = points(g['vertices'], 'vertices', 3, 3, 512)
        faces = g['faces']
        if not isinstance(faces, list) or not 1 <= len(faces) <= 1024:
            raise PlanError('mesh: 1..1024 caras.')
        for f in faces:
            if not isinstance(f, list) or len(f) != 3 or any(type(i) is not int or not 0 <= i < len(g['vertices']) for i in f) or len(set(f)) != 3:
                raise PlanError('mesh: índices triangulares inválidos.')
            a, b, c = (g['vertices'][i] for i in f)
            u, v = [b[i]-a[i] for i in range(3)], [c[i]-a[i] for i in range(3)]
            if sum((u[(i+1)%3]*v[(i+2)%3]-u[(i+2)%3]*v[(i+1)%3])**2 for i in range(3)) < 1e-16:
                raise PlanError('mesh: cara degenerada.')
        triangles = len(faces)
    elif op in ('bezier', 'nurbs'):
        control = g['control_points']
        if not isinstance(control, list) or not 2 <= len(control) <= 12:
            raise PlanError('Superficie: 2..12 filas de control.')
        g['control_points'] = [points(row, 'control_points.row', 3, 2, 12) for row in control]
        width = len(g['control_points'][0])
        if any(len(row) != width for row in g['control_points']):
            raise PlanError('Superficie requiere controles rectangulares.')
        if op == 'bezier':
            if len(control) > 8 or width > 8:
                raise PlanError('Bézier admite redes rectangulares de hasta 8 × 8 controles (grado ≤ 7).')
        else:
            for axis, count in (('u', width), ('v', len(control))):
                degree, knots = g['degree_'+axis], g['knots_'+axis]
                if type(degree) is not int or not 1 <= degree <= min(3, count-1):
                    raise PlanError('NURBS grado inválido.')
                if not isinstance(knots,list) or len(knots) != count+degree+1:
                    raise PlanError('NURBS longitud de nudos inválida.')
                knots = [scalar(n, 'knot', 0, 100) for n in knots]
                if any(a>b for a,b in zip(knots,knots[1:])) or knots[degree] >= knots[count]:
                    raise PlanError('NURBS dominio de nudos vacío o no ordenado.')
                if any(v!=knots[0] for v in knots[:degree+1]) or any(v!=knots[-1] for v in knots[-degree-1:]):
                    raise PlanError('NURBS requiere nudos extremos clamped.')
                if any(knots[i] == knots[i+degree] for i in range(degree+1, count)):
                    raise PlanError('NURBS multiplicidad interior superior al grado.')
                g['knots_'+axis] = knots
            weights = g.get('weights', [[1.]*width for _ in control])
            if not isinstance(weights,list) or len(weights)!=len(control) or any(not isinstance(row,list) or len(row)!=width for row in weights):
                raise PlanError('NURBS requiere un peso por control.')
            g['weights'] = [[scalar(w, 'weight', .001, 100) for w in row] for row in weights]
        g['v_segments'] = g.get('v_segments', 32)
        if type(g['v_segments']) is not int or not 4 <= g['v_segments'] <= 96:
            raise PlanError('v_segments requiere 4..96.')
        triangles = g['segments']*g['v_segments']*2
        if 'thickness' in g:
            g['thickness'] = scalar(g['thickness'], 'thickness', .001, 5)
            triangles = triangles*2 + (g['segments']+g['v_segments'])*8
    elif op == 'surface':
        rows = g['rows']
        if not isinstance(rows, list) or not 2 <= len(rows) <= 32:
            raise PlanError('surface: 2..32 filas.')
        g['rows'] = [points(row, 'surface.row', 3, 2, 32) for row in rows]
        if len({len(r) for r in g['rows']}) != 1:
            raise PlanError('surface: rejilla rectangular requerida.')
        triangles = (len(rows)-1)*(len(rows[0])-1)*2
        if 'thickness' in g:
            g['thickness'] = scalar(g['thickness'], 'thickness', .001, 5)
            triangles = triangles*2 + (len(rows)+len(rows[0]))*8
    elif op == 'shell':
        g['thickness'] = scalar(g['thickness'], 'thickness', .001, 5)
        if 'open' in g and g['open'] not in ('x+', 'x-', 'y+', 'y-', 'z+', 'z-'):
            raise PlanError('shell.open requiere x+, x-, y+, y-, z+ o z-.')
        g['child'], inner = validate_geometry(g['child'], depth+1)
        triangles = inner*2 + 256
    elif op == 'pattern':
        if g['mode'] not in ('linear', 'radial'):
            raise PlanError('pattern.mode requiere linear o radial.')
        g['count'] = _int(g['count'], 'pattern.count', 2, 64)
        if g['mode'] == 'linear':
            if 'step' not in g or any(k in g for k in ('axis', 'angle', 'center')):
                raise PlanError('pattern linear requiere step y no axis/angle/center.')
            g['step'] = _vector(g['step'], 'pattern.step', -20, 20)
            if all(abs(v) < 1e-9 for v in g['step']):
                raise PlanError('pattern.step no puede ser nulo.')
        else:
            if 'step' in g:
                raise PlanError('pattern radial no admite step.')
            g['axis'] = g.get('axis', 'y')
            if g['axis'] not in ('x', 'y', 'z'):
                raise PlanError('pattern.axis requiere x, y o z.')
            g['angle'] = scalar(g.get('angle', 360), 'pattern.angle', 1, 360)
            g['center'] = _vector(g.get('center', [0, 0, 0]), 'pattern.center', -20, 20)
        g['child'], inner = validate_geometry(g['child'], depth+1)
        triangles = inner * g['count']
        if triangles > 400000:
            raise PlanError('pattern excede el presupuesto de 400000 triángulos.')
    elif op == 'section':
        if g['axis'] not in ('x', 'y', 'z'):
            raise PlanError('section.axis requiere x, y o z.')
        g['offset'] = scalar(g['offset'], 'section.offset', -20, 20)
        g['keep'] = g.get('keep', 'below')
        if g['keep'] not in ('below', 'above'):
            raise PlanError('section.keep requiere below o above.')
        g['child'], inner = validate_geometry(g['child'], depth+1)
        triangles = inner * 4 + 64
        if triangles > 50000:
            raise PlanError('section excede el presupuesto CSG de 50000 triángulos.')
    else:
        if g['operation'] not in ('union', 'difference', 'intersection'):
            raise PlanError('CSG: operación no soportada.')
        g['left'], a = validate_geometry(g['left'], depth+1)
        g['right'], b = validate_geometry(g['right'], depth+1)
        g['right_position'] = _vector(g.get('right_position', [0, 0, 0]), 'right_position', -20, 20)
        triangles = (a+b)*8
        if triangles > 50000:
            raise PlanError('CSG excede el presupuesto de 50000 triángulos; simplifica los perfiles.')
    return g, triangles


def validate_pbr(raw):
    ranges = {'roughness': (0, 1), 'metalness': (0, 1), 'opacity': (.03, 1), 'clearcoat': (0, 1),
              'transmission': (0, 1), 'ior': (1, 2.5), 'emissive_intensity': (0, 3), 'thickness': (0, 2)}
    _closed(raw, (), (*ranges, 'finish', 'rgb_gradient'), name='pbr')
    out = {k: scalar(v, 'pbr.'+k, *ranges[k]) for k, v in raw.items() if k not in ('finish', 'rgb_gradient')}
    if 'finish' in raw:
        if raw['finish'] not in PBR_FINISHES:
            raise PlanError('pbr.finish no válido.')
        out['finish'] = raw['finish']
    if 'rgb_gradient' in raw:
        if raw['rgb_gradient'] not in RGB_GRADIENTS:
            raise PlanError('pbr.rgb_gradient no válido.')
        out['rgb_gradient'] = raw['rgb_gradient']
    return out


def validate_instances(inst):
    if not isinstance(inst, list) or len(inst) > 128:
        raise PlanError('Pieza: máximo 128 instancias.')
    clean = []
    for i in inst:
        _closed(i, (), ('position', 'rotation', 'scale', 'color'), name='instance')
        entry = {'position': _vector(i.get('position', [0, 0, 0]), 'instance.position', -20, 20),
                      'rotation': _vector(i.get('rotation', [0, 0, 0]), 'instance.rotation', -360, 360),
                      'scale': _vector(i.get('scale', [1, 1, 1]), 'instance.scale', .01, 10)}
        if 'color' in i:
            if not isinstance(i['color'], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', i['color']):
                raise PlanError('instance.color debe ser #rrggbb.')
            entry['color'] = i['color']
        clean.append(entry)
    return clean


def validate_simulation(raw, ids):
    _closed(raw, ('label', 'channels'), ('duration', 'parameters'), name='simulation')
    result = {'label': _text(raw['label'], 'simulation.label', 240),
              'duration': scalar(raw.get('duration', 12), 'simulation.duration', .1, 600), 'channels': []}
    params = raw.get('parameters', {})
    if not isinstance(params, dict) or len(params) > 12:
        raise PlanError('simulation.parameters: máximo 12 controles.')
    clean_params = {}
    for key, p in params.items():
        if not isinstance(key, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,31}', key):
            raise PlanError('Identificador de parámetro no válido.')
        _closed(p, ('label', 'min', 'max', 'value'), ('unit',), name='simulation parameter')
        lo, hi = scalar(p['min'], key+'.min', -100000, 100000), scalar(p['max'], key+'.max', -100000, 100000)
        if lo >= hi:
            raise PlanError('Rango de parámetro vacío.')
        clean_params[key] = {'label': _text(p['label'], 'parameter.label', 80), 'min': lo, 'max': hi,
                             'value': scalar(p['value'], key+'.value', lo, hi), 'unit': _text(p.get('unit', 'relativo'), 'parameter.unit', 24)}
    if clean_params:
        result['parameters'] = clean_params
    if not isinstance(raw['channels'], list) or len(raw['channels']) > 128:
        raise PlanError('simulation: máximo 128 canales.')
    seen = set()
    for ch in raw['channels']:
        _closed(ch, ('kind', 'object_id'), ('axis', 'speed', 'phase', 'ratio', 'amplitude', 'radius', 'rod_length', 'path',
                'speed_parameter', 'value_parameter', 'enabled_parameter', 'gain', 'differential_role', 'difference_parameter'), name='channel')
        ch = {**ch, 'axis': ch.get('axis', 'y')}
        if ch['kind'] not in ('rotate', 'slide', 'gear', 'slider_crank', 'flow', 'thermal', 'signal', 'open_differential') or ch['object_id'] not in ids or ch['axis'] not in ('x', 'y', 'z'):
            raise PlanError('Canal de simulación o referencia no válido.')
        kind_group = 'rotation' if ch['kind'] in ('rotate', 'gear', 'open_differential') else ch['kind'] if ch['kind'] in ('thermal', 'signal') else 'position'
        key = (ch['object_id'], kind_group, 'all' if ch['kind'] == 'flow' else ch['axis'])
        if key in seen or kind_group == 'position' and (('all' == key[2] and any(k[:2] == key[:2] for k in seen)) or (ch['object_id'], 'position', 'all') in seen):
            raise PlanError('Dos canales no pueden controlar la misma transformación.')
        seen.add(key)
        c = {k: ch[k] for k in ('kind', 'object_id', 'axis')}
        for k, default, lo, hi in (('speed', 1, -100, 100), ('phase', 0, -100, 100), ('ratio', 1, -100, 100),
                                   ('amplitude', 1, 0, 10), ('radius', .5, .001, 10), ('rod_length', 2, .002, 20)):
            c[k] = scalar(ch.get(k, default), 'channel.'+k, lo, hi)
        if c['kind'] == 'slider_crank' and c['rod_length'] <= c['radius']:
            raise PlanError('slider_crank: rod_length debe ser mayor que radius.')
        if c['kind'] == 'open_differential':
            if ch.get('differential_role') not in ('carrier', 'left', 'right'):
                raise PlanError('open_differential requiere differential_role carrier, left o right.')
            if ch.get('speed_parameter') not in clean_params or ch.get('difference_parameter') not in clean_params:
                raise PlanError('open_differential requiere controles de velocidad y diferencia válidos.')
            c['differential_role'] = ch['differential_role']
            c['difference_parameter'] = ch['difference_parameter']
        elif 'differential_role' in ch or 'difference_parameter' in ch:
            raise PlanError('Los controles del diferencial requieren open_differential.')
        for k in ('speed_parameter', 'value_parameter', 'enabled_parameter'):
            if k in ch:
                if ch[k] not in clean_params:
                    raise PlanError('Canal con referencia a parámetro inexistente.')
                c[k] = ch[k]
        if 'gain' in ch:
            c['gain'] = scalar(ch['gain'], 'channel.gain', -1000, 1000)
        if c['kind'] == 'flow':
            c['path'] = points(ch.get('path'), 'flow.path', 3, 2, 64)
            if all(p == c['path'][0] for p in c['path']):
                raise PlanError('flow.path necesita longitud distinta de cero.')
        result['channels'].append(c)
    result['verification'] = 'ideal-kinematics-only; engineering-unverified'
    return result


def validate_view(raw):
    _closed(raw, (), ('theta', 'phi', 'distance', 'explode', 'section', 'section_offset', 'target'), name='view')
    ranges = {'theta': (-20, 20), 'phi': (.1, 3.04), 'distance': (.1, 150), 'explode': (0, 1), 'section_offset': (-20, 20)}
    out = {k: scalar(v, 'view.'+k, *ranges[k]) for k, v in raw.items() if k in ranges}
    if 'target' in raw:
        out['target'] = _vector(raw['target'], 'view.target', -20, 20)
    if 'section' in raw:
        if raw['section'] not in ('none', 'x', 'y', 'z'):
            raise PlanError('view.section no válido.')
        out['section'] = raw['section']
    return out


def validate_presentation(raw, *, min_steps=2):
    _closed(raw, ('schema_version', 'kind', 'title', 'summary', 'fidelity', 'steps'), ('scene', 'diagram', 'overlays'), name='VIE plan')
    if raw['schema_version'] != VERSION or raw['kind'] != 'presentation' or raw['fidelity'] not in ('illustrative', 'conceptual', 'technical'):
        raise PlanError('Versión, tipo o fidelidad VIE no válido.')
    profile_hint = (raw.get('scene') or {}).get('profile', 'balanced') if isinstance(raw.get('scene'), dict) else 'balanced'
    max_doc_bytes = 8000000 if profile_hint == 'maximum' else 1200000 if profile_hint == 'professional' else 360000
    if len(json.dumps(raw, allow_nan=False)) > max_doc_bytes:
        raise PlanError(f'VIE: documento superior a {max_doc_bytes // 1000} kB.')
    steps = raw['steps']
    if not isinstance(steps, list) or not min_steps <= len(steps) <= 32:
        raise PlanError('VIE: 2..32 pasos explicativos.')
    result = {k: raw[k] for k in ('schema_version', 'kind', 'fidelity')}
    result.update(title=_text(raw['title'], 'title', 120), summary=_text(raw['summary'], 'summary', 240), steps=[])
    for s in steps:
        raw_focus = s.get('focus') if isinstance(s, dict) else None
        step_in = {k: v for k, v in s.items() if k not in ('view', 'focus')} if isinstance(s, dict) else s
        clean = _step(step_in)
        if raw_focus is not None:
            if not isinstance(raw_focus, list) or len(raw_focus) > 32 or len(set(raw_focus)) != len(raw_focus) or any(not isinstance(i, str) or not re.fullmatch(r'o[1-9][0-9]{0,3}', i) for i in raw_focus):
                raise PlanError('focus debe ser una lista de hasta 32 ids únicos.')
            clean['focus'] = list(raw_focus)
        if 'view' in s:
            clean['view'] = validate_view(s['view'])
        result['steps'].append(clean)
    step_ids = {s['id'] for s in result['steps']}
    if len(step_ids) != len(steps):
        raise PlanError('IDs de pasos duplicados.')
    ids = set()
    if raw.get('scene') is not None:
        scene = raw['scene']
        _closed(scene, ('fidelity', 'objects'), ('profile', 'style', 'geometry_library', 'simulation', 'arrows', 'view', 'constraints', 'connections'), name='VIE scene')
        if scene['fidelity'] not in ('conceptual', 'illustrative'):
            raise PlanError('VIE no certifica geometría CAD.')
        profile, style = scene.get('profile', 'balanced'), scene.get('style', 'studio')
        if profile not in PROFILES or style not in STYLES:
            raise PlanError('Perfil o estilo VIE desconocido.')
        budget = PROFILES[profile]
        library = scene.get('geometry_library', {})
        if not isinstance(library, dict) or len(library) > 64 or any(not isinstance(k, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.:-]{0,79}', k) for k in library):
            raise PlanError('geometry_library: máximo 64 recetas con identificadores alfanuméricos de 1..80 caracteres.')
        recipes = {}
        recipe_meta = {}
        for k, g in library.items():
            if isinstance(g, dict) and 'feature' in g:
                from backend.spatial.geometry_intelligence import expand_feature_generator
                expanded = expand_feature_generator({'id': k, 'label': k, 'position': [0, 0, 0], 'feature': g['feature']})
                recipes[k] = validate_geometry(expanded['geometry'])
                recipe_meta[k] = {mk: expanded[mk] for mk in ('size', 'color', 'material', 'pbr') if mk in expanded}
            else:
                recipes[k] = validate_geometry(g)
        objects = scene['objects']
        if not isinstance(objects, list) or not 1 <= len(objects) <= budget['parts']:
            raise PlanError(f'VIE: presupuesto de {budget["parts"]} piezas excedido.')
        # Execute model-authored feature calls through Part Factory before the
        # ordinary closed PresentationPlan validator sees the resulting objects.
        expanded_objects = []
        for raw_obj in objects:
            if isinstance(raw_obj, dict) and 'construction' in raw_obj:
                from backend.spatial.construction_compiler import compile_construction
                _closed(raw_obj, ('id', 'label', 'construction'), ('position', 'rotation', 'group', 'profile', 'basis', 'enrichment'), name='construction object')
                try:
                    generated, _executed = compile_construction(raw_obj)
                except (TypeError, ValueError) as exc:
                    raise PlanError(f'construction no válida: {exc}') from exc
                for generated_obj in generated:
                    if 'basis' in raw_obj:
                        generated_obj['basis'] = raw_obj['basis']
                    expanded_objects.append(generated_obj)
            elif isinstance(raw_obj, dict) and 'feature' in raw_obj:
                from backend.spatial.part_factory import compile_feature
                try:
                    generated, _record = compile_feature(raw_obj)
                except (TypeError, ValueError) as exc:
                    raise PlanError(f'feature no válida: {exc}') from exc
                for generated_obj in generated:
                    generated_obj = dict(generated_obj)
                    for key in ('color', 'material', 'pbr', 'basis', 'explode', 'assembly_path', 'scale'):
                        if key in raw_obj:
                            generated_obj[key] = copy.deepcopy(raw_obj[key])
                    expanded_objects.append(generated_obj)
            else:
                expanded_objects.append(raw_obj)
        objects = expanded_objects
        if not 1 <= len(objects) <= budget['parts']:
            raise PlanError(f'Los skills geométricos exceden el presupuesto de {budget["parts"]} piezas.')
        out = {'fidelity': scene['fidelity'], 'profile': profile, 'style': style, 'objects': []}
        if 'view' in scene:
            out['view'] = validate_view(scene['view'])
        triangles = instances = 0
        part_triangles = {}
        for obj in objects:
            if isinstance(obj, dict) and isinstance(obj.get('geometry'), dict) and 'geometry_id' in obj['geometry'] and 'geometry_id' not in obj:
                obj = {**obj, 'geometry_id': obj['geometry']['geometry_id']}
                obj.pop('geometry', None)
            if isinstance(obj, dict) and 'geometry_id' in obj:
                meta = recipe_meta.get(obj['geometry_id'], {})
                merged = dict(obj)
                merged.setdefault('shape', 'procedural')
                for mk in ('size', 'color', 'material'):
                    if mk not in merged and mk in meta:
                        merged[mk] = copy.deepcopy(meta[mk])
                if 'pbr' in meta:
                    merged['pbr'] = {**meta['pbr'], **(merged.get('pbr') or {})}
                obj = merged
            if isinstance(obj, dict) and isinstance(obj.get('material'), str):
                from backend.spatial.geometry_intelligence import MATERIAL_LIBRARY
                if obj['material'] in MATERIAL_LIBRARY:
                    preset = MATERIAL_LIBRARY[obj['material']]
                    obj = {**obj, 'material': preset['material'], 'color': obj.get('color') or preset['color'],
                           'pbr': {**preset['pbr'], **(obj.get('pbr') or {})}}
            if isinstance(obj, dict) and 'color' not in obj:
                obj = {**obj, 'color': '#b0b8c4'}
            if isinstance(obj, dict) and 'shape' not in obj and isinstance(obj.get('geometry'), dict):
                obj = {**obj, 'shape': 'procedural'}
            extra = ('geometry', 'geometry_id', 'instances', 'pbr', 'basis', 'assembly_path', 'scale', 'fit')
            _closed(obj, ('id', 'label', 'shape', 'size', 'position', 'color'), ('rotation', 'explode', 'material', 'param', 'group', *extra), name='VIE object')
            # Reuse the legacy validator for labels, IDs, materials and simple shapes.
            simple = {k: v for k, v in obj.items() if k not in (*extra, 'explode')}
            simple.update(shape='box' if obj['shape'] == 'procedural' else obj['shape'], size=[1, 1, 1], position=[0, 0, 0])
            clean = _object(simple)
            clean.update(shape=obj['shape'], size=_vector(obj['size'], 'size', .01, 20), position=_vector(obj['position'], 'position', -20, 20))
            if 'scale' in obj:
                clean['scale'] = _vector(obj['scale'], 'scale', .01, 100)
            if obj.get('basis', 'assumed') not in ('observed', 'inferred', 'documented', 'assumed'):
                raise PlanError('object.basis no válido.')
            if 'basis' in obj:
                clean['basis'] = obj['basis']
            if 'assembly_path' in obj:
                path = obj['assembly_path']
                if not isinstance(path, list) or len(path) > 5:
                    raise PlanError('assembly_path: máximo 5 niveles.')
                clean['assembly_path'] = [_text(s, 'assembly_path', 100) for s in path]
            if 'explode' in obj:
                clean['explode'] = _vector(obj['explode'], 'explode', -20, 20)
            if clean['id'] in ids:
                raise PlanError(f'VIE: ID de pieza duplicado: {clean['id']}. Cada pieza necesita su propio ID.')
            ids.add(clean['id'])
            count = {'box': 256, 'cylinder': 384, 'cone': 192, 'sphere': 1800, 'ellipsoid': 1800,
                     'torus': 1536, 'tube': 1024, 'plane': 2}.get(obj['shape'], 3000)
            if obj['shape'] == 'procedural':
                if ('geometry' in obj) == ('geometry_id' in obj):
                    raise PlanError('Pieza procedural requiere geometry o geometry_id, exclusivamente.')
                if 'geometry_id' in obj:
                    if not isinstance(obj['geometry_id'], str) or obj['geometry_id'] not in recipes:
                        raise PlanError('geometry_id no existe.')
                    clean['geometry'], count = copy.deepcopy(recipes[obj['geometry_id']])
                else:
                    clean['geometry'], count = validate_geometry(obj['geometry'])
                if 'fit' in obj:
                    if obj['fit'] not in ('none', 'bounds'):
                        raise PlanError('object.fit requiere none o bounds.')
                    clean['geometry']['fit'] = obj['fit']
                elif clean['geometry'].get('op') == 'revolve' and float(clean['geometry'].get('angle', 360)) < 359.5 and 'fit' not in clean['geometry']:
                    # Partial-angle cutaway revolves are asymmetric around the Y axis; preserve their true axis of revolution.
                    clean['geometry']['fit'] = 'none'
            elif 'geometry' in obj or 'geometry_id' in obj:
                raise PlanError('geometry requiere shape=procedural.')
            inst = obj.get('instances', [])
            inst = validate_instances(inst)
            if inst and obj['shape'] in ('piston', 'connecting_rod', 'crankshaft', 'engine_cylinder'):
                raise PlanError('Las piezas compuestas se instancian mediante recetas procedurales.')
            if inst:
                clean['instances'] = inst
            if 'pbr' in obj:
                clean['pbr'] = validate_pbr(obj['pbr'])
            if len(json.dumps({k: clean[k] for k in ('geometry', 'instances', 'pbr') if k in clean})) > 30000:
                raise PlanError('Receta de pieza superior a 30 kB; simplifica el perfil o divide por subsistemas.')
            n = max(1, len(inst))
            part_triangles[clean['id']] = count*n
            instances += n
            triangles += count*n
            out['objects'].append(clean)
        if instances > budget['instances'] or triangles > budget['triangles']:
            raise PlanError(f'VIE: {triangles} triángulos estimados/{instances} instancias exceden perfil {profile}. Reduce segmentos o reutiliza subsistemas.')
        if 'constraints' in scene:
            from backend.spatial.assembly_constraints import validate_attachments, solve_attachments
            out['constraints'] = validate_attachments(scene['constraints'], ids)
            out['objects'] = solve_attachments(out['objects'], out['constraints'])
            if any(abs(x) > 20 for o in out['objects'] for x in o['position']):
                raise PlanError('Los anclajes desplazan una pieza fuera del volumen permitido.')
        if 'connections' in scene:
            from backend.spatial.connection_routing import resolve_connections
            out['connections'], out['objects'] = resolve_connections(scene['connections'], out['objects'])
            for connection in out['connections']:
                obj = next(o for o in out['objects'] if o['id'] == connection['object_id'])
                obj['geometry'], count = validate_geometry(obj['geometry'])
                triangles += count-part_triangles[obj['id']]
            if triangles > budget['triangles']:
                raise PlanError('Las conexiones exceden el presupuesto geométrico.')
        if scene.get('simulation'):
            # Strip only our derived verification field on revalidation.
            sim = {k: v for k, v in scene['simulation'].items() if k != 'verification'}
            out['simulation'] = validate_simulation(sim, ids)
        if scene.get('arrows'):
            arrows = scene['arrows']
            if not isinstance(arrows, list) or len(arrows) > 24:
                raise PlanError('VIE: máximo 24 flechas.')
            out['arrows'] = []
            for a in arrows:
                _closed(a, ('from', 'to', 'label'), name='arrow')
                if a['from'] not in ids or a['to'] not in ids or a['from'] == a['to']:
                    raise PlanError('Flecha sin dos piezas existentes.')
                out['arrows'].append({**a, 'label': _text(a['label'], 'arrow.label', 80)})
        result['scene'] = out
    if any(not set(s.get('focus', [])) <= ids for s in result['steps']):
        raise PlanError('Foco de paso sin pieza existente.')
    if raw.get('diagram') is not None:
        # Preserve the proven layout/references validator; extended 1.1 diagram
        # budgets are applied by its explicit arguments, never global mutation.
        result['diagram'] = _diagram(raw['diagram'], step_ids, ids, max_nodes=32, max_edges=48, auto_layout=True)
    if raw.get('overlays') is not None:
        result['overlays'] = _overlays(raw['overlays'], step_ids)
    return result


def plan_hash(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def quality_manifest(plan):
    """Compact evidence for fresh reviewers; large vertex arrays add cost, not pixels.

    Omitted topology is explicitly unavailable, never replaced by invented detail.
    The full immutable master remains in the canonical document and edit history.
    """
    result = {k: copy.deepcopy(plan[k]) for k in ('schema_version', 'title', 'summary', 'fidelity')}
    result['steps'] = [{k: s[k] for k in ('id', 'title', 'body', 'focus', 'basis') if k in s} for s in plan['steps']]
    scene = plan.get('scene', {})
    out = {k: copy.deepcopy(scene[k]) for k in ('profile', 'style', 'simulation', 'view', 'constraints', 'connections') if k in scene}
    out['objects'] = []
    for o in scene.get('objects', []):
        p = {k: copy.deepcopy(o[k]) for k in ('id', 'label', 'shape', 'size', 'position', 'rotation', 'scale', 'color', 'material', 'group', 'basis', 'pbr') if k in o}
        if 'geometry' in o:
            g = o['geometry']
            p['geometry_summary'] = {k: v for k, v in g.items() if k not in ('profile', 'holes', 'sections', 'vertices', 'faces', 'rows', 'left', 'right')}
            for key in ('profile', 'holes', 'sections', 'vertices', 'faces', 'rows'):
                if key in g:
                    p['geometry_summary'][key+'_count'] = len(g[key])
        if o.get('instances'):
            inst = o['instances']
            # Repeating every screw/fin transform consumed most of the review
            # context. Keep the extent and representative transforms, explicitly
            # identifying omissions rather than letting a reviewer certify them.
            p['instance_summary'] = {'count': len(inst), 'examples': copy.deepcopy(inst[:2]),
                'position_min': [min(i['position'][a] for i in inst) for a in range(3)],
                'position_max': [max(i['position'][a] for i in inst) for a in range(3)]}
        out['objects'].append(p)
    result['scene'] = out
    result['evidence_limit'] = 'Topology arrays are summarized. Use renders; do not certify omitted geometry or measured performance.'
    return result


def structural_audit(plan):
    """Evidence only: structural validation is never called visual approval."""
    from backend.spatial.assembly_constraints import analyze_assembly
    from backend.spatial.geometry_intelligence import detect_oversimplified_parts
    scene = plan.get('scene', {})
    parts = scene.get('objects', [])
    asm = analyze_assembly(scene) if parts else {'contact_graph_components': 0, 'floating_parts': [], 'collisions': [], 'disconnected_connections': [], 'out_of_bounds': [], 'passed': True}
    oversimplified = detect_oversimplified_parts(plan)
    return {'scene_sha256': plan_hash(plan), 'structural': 'passed', 'visual': 'not_reviewed',
            'engineering': 'unverified', 'parts': len(parts),
            'procedural_parts': sum(o.get('shape') == 'procedural' for o in parts),
            'oversimplified_parts': oversimplified,
            'assembly': {'declared_anchors': len(scene.get('constraints', [])),
                         'bound_connections': len(scene.get('connections', [])),
                         'solid_collision_check': 'obb_sat_passed' if not asm['collisions'] else 'obb_sat_collisions_found',
                         'contact_graph_components': asm['contact_graph_components'],
                         'floating_parts': asm['floating_parts'],
                         'collisions': asm['collisions'],
                         'overlap_summary': asm.get('overlap_summary', {}),
                         'disconnected_connections': asm['disconnected_connections'],
                         'out_of_bounds': asm['out_of_bounds'],
                         'assembly_passed': asm['passed'],
                         'physical_function': 'not_verified'},
            'simulation': 'ideal-kinematics' if scene.get('simulation') else 'none',
            'status': 'requires_render_review', 'score': None}


QUALITY_WEIGHTS = {'identity': 25, 'geometry': 20, 'technical': 20, 'materials': 10,
                   'explanation': 10, 'interaction': 10, 'performance': 5}
QUALITY_CONTRACT = '''Eres un revisor independiente de una escena educativa de Magic Pen.
No eres el generador. Evalúa solo la evidencia suministrada: identidad solicitada,
componentes ausentes, contactos, proporciones, silueta, perforaciones, legibilidad
y exactitud de la explicación. La segunda imagen es un montaje de renders reales.
No infieras FPS, precisión CAD, CFD o exactitud anatómica de una captura. Si no
puedes verificar un criterio, usa null; no inventes nota.
Devuelve SOLO JSON: {"scores":{"identity":80,"geometry":80,"technical":80,
"materials":80,"explanation":80,"interaction":null,"performance":null},
"critical":["defecto crítico, si existe"],"findings":["o2: corrección concreta"]}.
Notas 0..100. Hasta 8 defectos y 12 hallazgos, cada texto <=240 caracteres.
No apruebes por tener JSON válido; detecta piezas genéricas que no representen su
función, orientaciones erróneas y modelos cuyo objeto no se reconoce.'''


DEFECT_CATEGORIES = ('geometry', 'assembly', 'connection', 'material', 'proportion', 'lighting', 'composition', 'missing_component', 'simulation', 'explanation')
DEFECT_SEVERITIES = ('critical', 'major', 'minor')
DEFECT_STATUSES = ('open', 'patched', 'verified', 'wont_fix')


def validate_defect(raw):
    _closed(raw, ('defect_id', 'object_id', 'category', 'severity', 'observed_evidence', 'expected_result', 'proposed_repair', 'verification_method'), ('status', 'revision'), name='structured defect')
    if raw['category'] not in DEFECT_CATEGORIES:
        raise PlanError('defect.category inválido.')
    if raw['severity'] not in DEFECT_SEVERITIES:
        raise PlanError('defect.severity requiere critical, major o minor.')
    status = raw.get('status', 'open')
    if status not in DEFECT_STATUSES:
        raise PlanError('defect.status inválido.')
    out = {
        'defect_id': _text(raw['defect_id'], 'defect_id', 64),
        'object_id': _text(raw['object_id'], 'object_id', 64),
        'category': raw['category'],
        'severity': raw['severity'],
        'observed_evidence': _text(raw['observed_evidence'], 'observed_evidence', 240),
        'expected_result': _text(raw['expected_result'], 'expected_result', 240),
        'proposed_repair': _text(raw['proposed_repair'], 'proposed_repair', 240),
        'verification_method': _text(raw['verification_method'], 'verification_method', 160),
        'status': status,
    }
    if 'revision' in raw and raw['revision'] is not None:
        out['revision'] = _text(str(raw['revision']), 'revision', 64)
    return out


def deterministic_defects(plan):
    """Produce structured defects from deterministic assembly/geometry checks (no LLM required)."""
    audit = structural_audit(plan)
    rev = audit['scene_sha256'][:12]
    asm = audit['assembly']
    defects = []
    idx = 0
    for f in asm.get('floating_parts', []):
        idx += 1
        defects.append(validate_defect({
            'defect_id': f'DET-FLOAT-{idx:03d}', 'object_id': f['object_id'], 'category': 'assembly',
            'severity': 'critical' if f['nearest_gap'] > 0.25 else 'major',
            'observed_evidence': f"Pieza desconectada del ensamblaje principal (hueco mínimo {f['nearest_gap']}).",
            'expected_result': 'Pieza apoyada o vinculada mediante constraint attach o contacto físico.',
            'proposed_repair': f"Ajustar position o añadir constraint attach para {f['object_id']}.",
            'verification_method': 'analyze_assembly(scene) -> floating_parts vacío',
            'status': 'open', 'revision': rev,
        }))
    for col in asm.get('collisions', []):
        idx += 1
        a, b = col['pair']
        defects.append(validate_defect({
            'defect_id': f'DET-COLL-{idx:03d}', 'object_id': a, 'category': 'assembly',
            'severity': 'critical' if col['penetration'] > 0.15 else 'major',
            'observed_evidence': f"Interpenetración OBB con {b} (penetración {col['penetration']}).",
            'expected_result': 'Piezas sin solapamiento sólido o vinculadas explícitamente.',
            'proposed_repair': f"Separar {a} y {b} o declarar su interfaz/anclaje.",
            'verification_method': 'analyze_assembly(scene) -> collisions vacío',
            'status': 'open', 'revision': rev,
        }))
    for dc in asm.get('disconnected_connections', []):
        idx += 1
        defects.append(validate_defect({
            'defect_id': f'DET-CONN-{idx:03d}', 'object_id': dc['object_id'], 'category': 'connection',
            'severity': 'critical',
            'observed_evidence': f"Conexión {dc['connection_id']} separada de sus anclajes ({dc['start_gap']}/{dc['end_gap']}).",
            'expected_result': 'Extremos del barrido coinciden exactamente con los puertos origen y destino.',
            'proposed_repair': f"Recalcular ruta de {dc['connection_id']} mediante resolve_connections.",
            'verification_method': 'analyze_assembly(scene) -> disconnected_connections vacío',
            'status': 'open', 'revision': rev,
        }))
    return defects


def validate_quality_review(raw):
    _closed(raw, ('scores', 'critical', 'findings'), ('defects', 'revision', 'render_sha256'), name='quality review')
    _closed(raw['scores'], tuple(QUALITY_WEIGHTS), name='quality scores')
    scores = {k: None if v is None else scalar(v, 'quality.'+k, 0, 100) for k, v in raw['scores'].items()}
    out = {'scores': scores}
    for key, limit in (('critical', 8), ('findings', 12)):
        if not isinstance(raw[key], list) or len(raw[key]) > limit:
            raise PlanError('Quality findings excede el presupuesto.')
        out[key] = [_text(s, key, 240) for s in raw[key]]
    raw_defects = raw.get('defects', [])
    if not isinstance(raw_defects, list) or len(raw_defects) > 24:
        raise PlanError('defects: máximo 24 defectos estructurados.')
    out['defects'] = [validate_defect(d) for d in raw_defects]
    if 'revision' in raw and raw['revision'] is not None:
        out['revision'] = _text(str(raw['revision']), 'revision', 64)
    if 'render_sha256' in raw and raw['render_sha256'] is not None:
        out['render_sha256'] = _text(str(raw['render_sha256']), 'render_sha256', 64)
    out['score'] = sum(scores[k]*w/100 for k, w in QUALITY_WEIGHTS.items()) if all(v is not None for v in scores.values()) else None
    open_critical = bool(out['critical']) or any(d['severity'] == 'critical' and d['status'] == 'open' for d in out['defects'])
    core = ('identity', 'geometry', 'technical', 'materials', 'explanation')
    out['core_passed'] = not open_critical and all(scores[k] is not None and scores[k] >= 80 for k in core)
    out['ultra_fidelity_passed'] = (not open_critical and out['score'] is not None and out['score'] >= 90
                                    and all(scores[k] is not None and scores[k] >= 80 for k in QUALITY_WEIGHTS))
    out['status'] = 'core_passed_partial_evidence' if out['core_passed'] else 'requires_corrections'
    return out


def apply_vie_patch(plan, patch):
    """Atomic bounded edits. Unaffected recipes and IDs survive byte-for-byte."""
    _closed(patch, ('schema_version', 'kind', 'answer', 'ops'), name='VIE patch')
    if patch['kind'] != 'patch' or patch['schema_version'] != '1.0' or not isinstance(patch['ops'], list) or len(patch['ops']) > 32:
        raise PlanError('VIE patch: máximo 32 operaciones del contrato 1.0.')
    answer = _text(patch['answer'], 'answer', 600)
    result = copy.deepcopy(plan)
    for op in patch['ops']:
        if not isinstance(op, dict):
            raise PlanError('Operación no válida.')
        kind = op.get('op')
        if kind == 'assembly.transform':
            if 'scene' not in result:
                raise PlanError('No hay escena para transformar.')
            from backend.spatial.assembly_constraints import transform_assembly
            transform_assembly(result['scene'], op)
        elif kind == 'mesh.orient':
            _closed(op, ('op', 'object_id'), name=kind)
            obj = next((item for item in (result.get('scene') or {}).get('objects', [])
                        if item['id'] == op['object_id']), None)
            if obj is None:
                raise PlanError('Pieza de patch inexistente.')
            from backend.spatial.deterministic_gate import orient_mesh_faces
            try:
                obj['geometry'] = orient_mesh_faces(obj.get('geometry'))
            except ValueError as exc:
                raise PlanError(str(exc)) from exc
        elif kind == 'scene.update':
            _closed(op, ('op',), ('style', 'simulation', 'profile', 'view', 'constraints', 'connections'), name=kind)
            if 'scene' not in result:
                raise PlanError('No hay escena para scene.update.')
            result['scene'].update({k: v for k, v in op.items() if k != 'op'})
        elif kind == 'diagram.replace':
            _closed(op, ('op', 'diagram'), name=kind)
            result['diagram'] = copy.deepcopy(op['diagram'])
        elif kind in ('object.update', 'object.add', 'object.remove'):
            if 'scene' not in result:
                raise PlanError('No hay escena.')
            objects = result['scene']['objects']
            if kind == 'object.add':
                _closed(op, ('op', 'object'), name=kind)
                objects.append(copy.deepcopy(op['object']))
                continue
            oid = op.get('object_id')
            obj = next((o for o in objects if o['id'] == oid), None)
            if obj is None:
                raise PlanError('Pieza de patch inexistente.')
            if kind == 'object.remove':
                _closed(op, ('op', 'object_id'), name=kind)
                objects.remove(obj)
                if 'constraints' in result['scene']:
                    result['scene']['constraints'] = [c for c in result['scene']['constraints'] if oid not in (c['object_id'], c['target_id'])]
                if 'connections' in result['scene']:
                    result['scene']['connections'] = [c for c in result['scene']['connections'] if oid not in (c['object_id'], c['from']['object_id'], c['to']['object_id'], *c.get('avoid', []))]
                for s in result['steps']:
                    if 'focus' in s:
                        s['focus'] = [i for i in s['focus'] if i != oid]
                result['scene']['arrows'] = [a for a in result['scene'].get('arrows', []) if oid not in (a['from'], a['to'])]
                if result['scene'].get('simulation'):
                    result['scene']['simulation']['channels'] = [c for c in result['scene']['simulation']['channels'] if c['object_id'] != oid]
                for n in result.get('diagram', {}).get('nodes', []):
                    if n.get('object_id') == oid:
                        n.pop('object_id')
            else:
                _closed(op, ('op', 'object_id'), ('label', 'shape', 'size', 'position', 'rotation', 'scale', 'color', 'material', 'param', 'group', 'explode', 'geometry', 'feature', 'pbr', 'instances', 'basis', 'assembly_path'), name=kind)
                if 'feature' in op:
                    if any(key in op for key in ('geometry', 'shape', 'size', 'instances')):
                        raise PlanError('feature no admite geometry, shape, size o instances simultáneos en una edición.')
                    from backend.spatial.part_factory import compile_feature
                    try:
                        generated, _ = compile_feature({'id': oid, 'label': obj['label'], 'feature': op['feature']})
                    except (TypeError, ValueError) as exc:
                        raise PlanError(f'feature no válida: {exc}') from exc
                    if len(generated) != 1 or generated[0]['id'] != oid:
                        raise PlanError('Una edición localizada requiere un skill que produzca exactamente una pieza.')
                    obj['shape'] = generated[0]['shape']
                    obj['size'] = generated[0]['size']
                    for field in ('geometry', 'param', 'instances'):
                        if field in generated[0]:
                            obj[field] = copy.deepcopy(generated[0][field])
                        else:
                            obj.pop(field, None)
                if 'shape' in op and op['shape'] != 'procedural' and 'geometry' not in op:
                    obj.pop('geometry', None)
                elif 'geometry' in op and 'shape' not in op:
                    # A recipe is an explicit procedural edit, not a shape alias.
                    obj['shape'] = 'procedural'
                obj.update({k: copy.deepcopy(v) for k, v in op.items() if k not in ('op', 'object_id', 'feature')})
                if 'position' in op and 'constraints' in result['scene']:
                    result['scene']['constraints'] = [c for c in result['scene']['constraints'] if c['object_id'] != oid]
        elif kind in ('step.update', 'step.insert_after', 'step.remove'):
            step = next((s for s in result['steps'] if s['id'] == op.get('step_id')), None)
            if step is None:
                raise PlanError('Paso inexistente.')
            if kind == 'step.update':
                _closed(op, ('op', 'step_id'), ('title', 'body', 'narration', 'basis', 'focus', 'view'), name=kind)
                step.update({k: copy.deepcopy(v) for k, v in op.items() if k not in ('op', 'step_id')})
            elif kind == 'step.remove':
                _closed(op, ('op', 'step_id'), name=kind)
                result['steps'].remove(step)
            else:
                _closed(op, ('op', 'step_id', 'step'), name=kind)
                result['steps'].insert(result['steps'].index(step)+1, copy.deepcopy(op['step']))
        else:
            raise PlanError('Operación VIE no soportada.')
    return validate_presentation(result), answer


def project_scene_document(plan, doc):
    """Use current canonical parts for natural-language edits, never a stale preview."""
    result = copy.deepcopy(plan)
    parts = []
    fields = ('shape', 'size', 'color', 'material', 'param', 'group', 'explode', 'geometry', 'instances', 'pbr', 'basis', 'assembly_path')
    for obj in doc['objects']:
        if obj['representation'] == 'svg_node':
            continue
        if obj['representation'] != 'primitive' or obj['properties'].get('preview_glb_asset_id'):
            raise PlanError('La escena contiene assets externos/CAD. Conserva su edición mediante el documento V2; no se degradarán a primitivas.')
        p = obj['properties']
        part = {k: copy.deepcopy(p[k]) for k in fields if k in p and p[k] is not None}
        part.update(id=obj['id'], label=obj['name'], position=obj['transform']['position'],
                    rotation=obj['transform']['rotation'], scale=obj['transform']['scale'])
        parts.append(part)
    if result.get('scene'):
        result['scene']['objects'] = parts
    if doc.get('diagram', {}).get('nodes'):
        result['diagram'] = copy.deepcopy(doc['diagram'])
    return validate_presentation(result)
