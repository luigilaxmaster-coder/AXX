"""Closed local answers over already authorized scene facts, without inference.

No intent classifier, tools, extra observation or interpretation of screen text
as instructions. Unrecognized questions remain with the explicitly chosen model.
"""
import json
import re
import unicodedata


def normalized(question):
    if not isinstance(question, str) or not 1 <= len(question) <= 180: return ''
    value = ''.join(c for c in unicodedata.normalize('NFD', question.lower()) if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9\s]', '', value)).strip()


QUESTIONS = {
    'que ventana estoy viendo': 'window', 'cual es la ventana autorizada': 'window',
    'que aplicacion estoy usando': 'window', 'que estoy haciendo': 'activity',
    'que esta pasando': 'activity', 'que cambio': 'changes', 'que ha cambiado': 'changes',
    'que cambio en la ventana': 'changes', 'que errores hay': 'errors', 'hay errores en pantalla': 'errors',
}


# Every window has these; naming them says nothing about what he is doing.
FRAME = {'barra de menus del sistema', 'sistema', 'minimizar', 'maximizar', 'restaurar', 'cerrar',
         'system menu bar', 'system', 'minimize', 'maximize', 'restore', 'close'}


def answer(scene, question):
    kind = QUESTIONS.get(normalized(question))
    if kind is None: return None
    quote = lambda value: json.dumps(str(value)[:180], ensure_ascii=False)
    window = scene['window']
    heading = 'Ventana autorizada: ' + quote(window['title'])
    if window.get('application'): heading += ' · ' + quote(window['application'])
    lines = [heading + '.']
    if kind == 'activity':
        labels = list(dict.fromkeys(n.get('name') or n.get('value') or n.get('text') for n in scene['nodes']))
        labels = [label for label in labels if label and label != window['title'] and normalized(str(label)[:180]) not in FRAME][:4]
        if labels: lines.append('La interfaz muestra: ' + ', '.join(map(quote, labels)) + '.')
        else: lines.append('Esta observación no contiene controles accesibles para describir la actividad.')
    elif kind == 'changes':
        transition = scene['transition']; counts = transition['counts']
        if transition['baseline']: lines.append('Es la primera observación; todavía no hay una escena anterior para comparar.')
        else:
            lines.append(f"Desde la escena anterior: {counts['added']} elementos añadidos, {counts['removed']} retirados y {counts['changed']} modificados.")
            if transition['geometry_changed']: lines.append('Cambió la geometría de la ventana.')
            if transition['title_changed']: lines.append('Cambió el título de la ventana.')
            changed = {row['node_id'] for row in transition['changed']}
            labels = [n.get('value') or n.get('text') or n.get('name') for n in scene['nodes'] if n['node_id'] in changed][:3]
            if labels: lines.append('Contenido actual de los elementos modificados: ' + ', '.join(map(quote, labels)) + '.')
    elif kind == 'errors':
        ids = set(scene['visible_error_indicators'])
        labels = [n.get('name') or n.get('text') or n.get('value') for n in scene['nodes'] if n['node_id'] in ids][:4]
        lines.append('Indicadores de error visibles: ' + ', '.join(map(quote, labels)) + '.' if labels else
            'No hay indicadores de error entre los controles accesibles observados.')
    if scene['coverage']['truncated']: lines.append('Cobertura de accesibilidad parcial; los elementos omitidos no se han comprobado.')
    lines.append('Fuente: ' + scene['scene_id'] + ' · observación UIA autorizada.')
    return {'content': '\n\n'.join(lines), 'kind': kind, 'source': 'authorized_scene_facts',
            'model_calls': 0, 'effects_dispatched': 0, 'provider_changed': False}
