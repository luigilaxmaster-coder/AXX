"""Typed desktop actions. Natural language is never evaluated as shell code."""
from __future__ import annotations

import base64
import ctypes
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import unicodedata
from urllib.parse import quote, urlencode, urlsplit

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree
from . import windows_system
from .command_language import PROGRAM_NAMES, command_text, target_name

APPS = {
    'calculator': ('Calculadora', 'System32/calc.exe', ['calculadora', 'calculator', 'calc']),
    'notepad': ('Bloc de notas', 'System32/notepad.exe', ['bloc de notas', 'notepad']),
    'paint': ('Paint', 'System32/mspaint.exe', ['paint']),
    'explorer': ('Explorador de archivos', 'explorer.exe', ['explorador', 'explorador de archivos', 'explorador de windows',
                                                             'file explorer', 'explorer', 'archivos', 'mis archivos', 'mi pc', 'este equipo']),
}
SITES = {'youtube': 'https://www.youtube.com/', 'google': 'https://www.google.com/',
         'gmail': 'https://mail.google.com/', 'github': 'https://github.com/',
         'chatgpt': 'https://chatgpt.com/', 'spotify': 'https://open.spotify.com/',
         'facebook': 'https://www.facebook.com/', 'instagram': 'https://www.instagram.com/',
         'whatsapp': 'https://web.whatsapp.com/', 'whatsapp web': 'https://web.whatsapp.com/',
         'messenger': 'https://www.messenger.com/', 'tiktok': 'https://www.tiktok.com/',
         'twitter': 'https://x.com/', 'x': 'https://x.com/', 'threads': 'https://www.threads.net/',
         'linkedin': 'https://www.linkedin.com/', 'reddit': 'https://www.reddit.com/',
         'pinterest': 'https://www.pinterest.com/', 'discord': 'https://discord.com/app',
         'telegram': 'https://web.telegram.org/', 'twitch': 'https://www.twitch.tv/', 'kick': 'https://kick.com/',
         'netflix': 'https://www.netflix.com/', 'disney plus': 'https://www.disneyplus.com/',
         'disney': 'https://www.disneyplus.com/', 'prime video': 'https://www.primevideo.com/',
         'hbo max': 'https://www.max.com/', 'max': 'https://www.max.com/', 'crunchyroll': 'https://www.crunchyroll.com/',
         'soundcloud': 'https://soundcloud.com/', 'youtube music': 'https://music.youtube.com/',
         'youtube studio': 'https://studio.youtube.com/', 'amazon': 'https://www.amazon.com/',
         'ebay': 'https://www.ebay.com/', 'mercado libre': 'https://www.mercadolibre.com.do/',
         'corotos': 'https://www.corotos.com.do/', 'shein': 'https://www.shein.com/', 'temu': 'https://www.temu.com/',
         'aliexpress': 'https://www.aliexpress.com/', 'wikipedia': 'https://es.wikipedia.org/',
         'google drive': 'https://drive.google.com/', 'drive': 'https://drive.google.com/',
         'google docs': 'https://docs.google.com/document/', 'google sheets': 'https://docs.google.com/spreadsheets/',
         'google slides': 'https://docs.google.com/presentation/', 'google calendar': 'https://calendar.google.com/',
         'google maps': 'https://www.google.com/maps', 'maps': 'https://www.google.com/maps',
         'google fotos': 'https://photos.google.com/', 'google meet': 'https://meet.google.com/',
         'google traductor': 'https://translate.google.com/', 'traductor': 'https://translate.google.com/',
         'traductor de google': 'https://translate.google.com/', 'google classroom': 'https://classroom.google.com/',
         'outlook': 'https://outlook.live.com/', 'hotmail': 'https://outlook.live.com/', 'yahoo': 'https://www.yahoo.com/',
         'icloud': 'https://www.icloud.com/', 'office': 'https://www.office.com/', 'zoom': 'https://zoom.us/',
         'canva': 'https://www.canva.com/', 'figma': 'https://www.figma.com/', 'notion': 'https://www.notion.so/',
         'trello': 'https://trello.com/', 'dropbox': 'https://www.dropbox.com/', 'wetransfer': 'https://wetransfer.com/',
         'claude': 'https://claude.ai/', 'gemini': 'https://gemini.google.com/', 'perplexity': 'https://www.perplexity.ai/',
         'copilot': 'https://copilot.microsoft.com/', 'google ai studio': 'https://aistudio.google.com/',
         'hugging face': 'https://huggingface.co/', 'stack overflow': 'https://stackoverflow.com/',
         'gitlab': 'https://gitlab.com/', 'vercel': 'https://vercel.com/', 'bing': 'https://www.bing.com/',
         'duckduckgo': 'https://duckduckgo.com/'}
# These are only ever a website here: never look for a program first.
# What a program's own name may add to the short name people say.
GENERIC_WORDS = ('workplace', 'google', 'microsoft', 'desktop', 'app', 'for', 'windows')
# «ponme en silencio», «pon pausa», «reproduce el error»: settings and talk, never a song to look for.
NOT_MUSIC = re.compile(r'(?:(?:el|la|los|las|una?|en|al|es[aeo]|mi)\s+)*(?:(?:musica|cancion|tema|video)\s+(?:en\s+)?)?(?:(?:mas|menos|es[ao]|esto|aquello|grande\s+(?:el|la)|lo\s+(?:de\s+(?:siempre|antes|ahorita|ayer)|mismo|otro|que)|otr[ao]|siguiente|anterior|play|ventana|pestana|programa|'
                       r'(?:(?:un\s+(?:poco|chin)|muy)\s+)?(?:oscuro|claro|bajit[ao]|alt[ao]|baj[ao]|suave|suavecit[ao]|duro|dur[ao])[.!?\s]*$|(?:otra\s+vez|de\s+nuevo)[.!?\s]*$)(?!\w)|silencio|mudo|volumen|brillo|pausa|pantalla|atencion|dia|tanto|error|fallo|modo|wifi|bluetooth|reloj|hora|calendario|alarma|temporizador|recordatorio|cita|molestar|no\s+molestar|notificaciones|letra|fondo|internet|que\s|a\s+\w+\s+a\s+\w+[aei]r\b|en\s+(?:el|la|mi)\s)|(?:el|la|los|las|un|una|unos|unas|mi|mis|de)[.!?\s]*$|.*\b(?:minutos?|segundos?|horas?)\b.*\b(?:reloj|alarma|temporizador)\b|.*\s(?:mas\s+(?:alto|bajo|fuerte|suave)|al\s+(?:maximo|minimo|frente|lado)|(?:mas\s+)?(?:grande|pequen[ao]))[.!?\s]*$')
SOUNDS_LIKE_MUSIC = re.compile(r'(?:(?:la|una|el|un|algo|de)\s+)*(?:(?:canci(?:on|ones)|musica|temas?|video|disco|album|playlist)\b|(?:bachata|merengue|salsa|dembow|reggaeton|regueton|tipico|bolero|balada|rock|pop|trap|rap|jazz|reggae|cumbia|vallenato|perico\s+ripiao|lofi|lo-fi|electronica)s?\b(?!\s+(?:en\s+(?!youtube|spotify)|al?\s|del\s|mas\s|que\s)))')
# «ponme la mesa», «ponme un café», «ponme algo de comer»: a thing, unless the model says it is a song.
THING = re.compile(r'(?:el|la|los|las|un|una|unos|unas|al|en|mi|tu|su|otr[ao])\s|algo\s+(?:de|para|pa)\s+\w+[aei]r\b')
WEB_ONLY = ('youtube', 'google', 'gmail', 'github')
ENGINES = {'youtube': ('https://www.youtube.com/results', 'search_query'),
           'google': ('https://www.google.com/search', 'q'),
           'bing': ('https://www.bing.com/search', 'q'),
           'duckduckgo': ('https://duckduckgo.com/', 'q')}
SHELL_TIMEOUT = 30
MAX_OUTPUT = 64 * 1024


def known_names():
    """Every name AXX knows for a program or a site, without asking Windows."""
    from backend.workspaces.auto_window import APP_ALIASES
    from .command_language import PROGRAM_NAMES, TARGETS, VOICE_TARGETS
    return {*SITES, *TARGETS, *VOICE_TARGETS, *PROGRAM_NAMES, *(alias for row in APPS.values() for alias in row[2]),
            *(alias for aliases in APP_ALIASES.values() for alias in aliases)}


def plain(text):
    return ''.join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))


FOLDERS = {'descargas': '{374DE290-123F-4565-9164-39C4925E467B}', 'downloads': '{374DE290-123F-4565-9164-39C4925E467B}',
           'documentos': 'Personal', 'imagenes': 'My Pictures', 'videos': 'My Video', 'escritorio': 'Desktop'}


def user_folder(name):
    """Where Windows really keeps the owner's folder (OneDrive may have moved it); None when it is not there."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            path = os.path.expandvars(winreg.QueryValueEx(key, FOLDERS[name])[0])
    except (ImportError, OSError):
        return None
    return path if os.path.isdir(path) else None


def validate_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 2048 or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError('La dirección web no es válida.')
    url = urlsplit(value)
    if url.scheme not in ('https', 'http') or not url.hostname or url.username is not None or url.password is not None or '\\' in value:
        raise ValueError('Usa una dirección http o https sin credenciales.')
    try:
        url.port
    except ValueError as exc:
        raise ValueError('El puerto de la dirección no es válido.') from exc
    return value


def validate_inputs(kind, inputs):
    if kind in windows_system.KINDS:
        windows_system.validate(kind, inputs)
    elif kind in ('notepad_text', 'explorer_folder'):
        from .application_flows import validate_flow
        validate_flow(kind, inputs)
    elif kind == 'open_url':
        validate_url(inputs.get('url'))
    elif kind == 'open_app':
        if inputs.get('app') not in APPS:
            raise ValueError('Aplicación no disponible. Puedes abrir calculadora, bloc de notas, Paint o explorador.')
    elif kind == 'installed_app':
        if not isinstance(inputs.get('app_id'), str) or not 1 <= len(inputs['app_id']) <= 1024:
            raise ValueError('Selecciona una aplicación instalada.')
    elif kind == 'list_apps':
        if inputs:
            raise ValueError('La lista de aplicaciones no admite parámetros.')
    elif kind == 'list_windows':
        if inputs:
            raise ValueError('La lista de ventanas no admite parámetros.')
    elif kind == 'spotify_play':
        if inputs not in ({}, {'liked': True}):
            raise ValueError('Reproducir Spotify solo admite «liked».')
    elif kind == 'close_window':
        if not {'window_id', 'pid'} <= set(inputs) <= {'window_id', 'pid', 'expected_title', 'expected_process_started'}:
            raise ValueError('Indica la ventana observada y su proceso.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if 'expected_title' in inputs and (not isinstance(inputs['expected_title'], str)
                or not inputs['expected_title'].strip() or len(inputs['expected_title']) > 2048):
            raise ValueError('Indica el título observado de la ventana.')
        if 'expected_process_started' in inputs and (not isinstance(inputs['expected_process_started'], str)
                or not inputs['expected_process_started'].strip() or len(inputs['expected_process_started']) > 80
                or '\x00' in inputs['expected_process_started']):
            raise ValueError('Indica la instancia observada del proceso.')
    elif kind == 'move_pointer':
        if set(inputs) != {'x','y'} or any(type(inputs[k]) is not int or not -32768 <= inputs[k] <= 32767 for k in ('x','y')):
            raise ValueError('Indica coordenadas enteras x e y dentro del escritorio.')
    elif kind == 'media_key':
        if (set(inputs) != {'key', 'repeat'}
                or inputs['key'] not in ('VolumeUp', 'VolumeDown', 'VolumeMute', 'MediaPlayPause', 'MediaNext', 'MediaPrevious')
                or type(inputs['repeat']) is not int or not 1 <= inputs['repeat'] <= (50 if inputs['key'] in ('VolumeUp', 'VolumeDown') else 8)):
            raise ValueError('Tecla multimedia o repetición inválida.')
    elif kind == 'first_video_pointer':
        if set(inputs) != {'window_id','pid','expected_title'}:
            raise ValueError('Indica la ventana de YouTube observada.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if not isinstance(inputs['expected_title'],str) or 'YouTube' not in inputs['expected_title'] or 'Chrome' not in inputs['expected_title'] or len(inputs['expected_title']) > 2048:
            raise ValueError('La ventana observada debe ser YouTube en Chrome.')
    elif kind in ('inspect_window', 'read_window', 'focus_window'):
        required = {'window_id', 'pid', 'expected_title'} if kind == 'read_window' else {'window_id', 'pid'}
        allowed = required | ({'expected_process_started'} if kind == 'focus_window' else set())
        if not required <= set(inputs) <= allowed:
            raise ValueError('Indica la ventana observada y su proceso.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if kind == 'read_window' and (not isinstance(inputs['expected_title'], str) or not 1 <= len(inputs['expected_title']) <= 2048):
            raise ValueError('Indica el título observado de la ventana.')
        if 'expected_process_started' in inputs and (not isinstance(inputs['expected_process_started'], str)
                or not inputs['expected_process_started'].strip() or len(inputs['expected_process_started']) > 80):
            raise ValueError('Indica la instancia observada del proceso.')
    elif kind == 'set_window_value':
        if set(inputs) not in ({'window_id', 'pid', 'control_id', 'value'}, {'window_id', 'pid', 'control_id', 'value', 'expected_title'}):
            raise ValueError('Indica ventana, proceso, control y texto.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if not isinstance(inputs['control_id'], str) or len(inputs['control_id']) != 64 or any(c not in '0123456789abcdef' for c in inputs['control_id']):
            raise ValueError('control_id debe proceder de una observación UIA reciente.')
        if not isinstance(inputs['value'], str) or len(inputs['value']) > 8192 or '\x00' in inputs['value']:
            raise ValueError('El texto debe tener hasta 8.192 caracteres y no contener NUL.')
        inputs['value'].encode('utf-16-le')
        if 'expected_title' in inputs and (not isinstance(inputs['expected_title'],str) or not 1 <= len(inputs['expected_title']) <= 2048):
            raise ValueError('Indica el título observado de la ventana.')
    elif kind == 'invoke_window_button':
        if set(inputs) != {'window_id','pid','control_id','expected_title','expected_name'}:
            raise ValueError('Indica la ventana y el botón observados.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
        if not isinstance(inputs['control_id'],str) or not re.fullmatch(r'[a-f0-9]{64}',inputs['control_id']):
            raise ValueError('control_id debe proceder de una observación UIA reciente.')
        if any(not isinstance(inputs[key],str) or not 1 <= len(inputs[key]) <= 2048 for key in ('expected_title','expected_name')):
            raise ValueError('Indica el título y el nombre exactos observados.')
    elif kind == 'cli_anything_scan':
        if set(inputs) != {'window_id', 'pid'}:
            raise ValueError('Indica ventana y proceso observados.')
        _validate_window_ref(inputs['window_id'], inputs['pid'])
    elif kind == 'search':
        if inputs.get('engine') not in ENGINES or not isinstance(inputs.get('query'), str) or not 1 <= len(inputs['query'].strip()) <= 500:
            raise ValueError('Indica una búsqueda y un buscador compatible.')
    elif kind in ('powershell', 'cmd'):
        if not isinstance(inputs.get('script'), str) or not 1 <= len(inputs['script'].strip()) <= 8000 or '\x00' in inputs['script']:
            raise ValueError('Escribe un comando de hasta 8.000 caracteres.')
    else:
        raise ValueError('Acción desconocida.')


def _validate_window_ref(window_id, pid):
    if not isinstance(window_id, str) or not re.fullmatch(r'(?:0x)?[0-9a-fA-F]{1,16}', window_id):
        raise ValueError('window_id debe ser un identificador hexadecimal observado.')
    if type(pid) is not int or not 1 <= pid <= 0xFFFFFFFF:
        raise ValueError('pid debe ser un entero Windows válido.')


def resolve_desktop(text, source, context=None):
    context = {} if context is None else context
    if not isinstance(context, dict) or set(context)-{'engine','query','url','application'}:
        raise ValueError('Contexto de acción inválido.')
    if any(not isinstance(v,str) or len(v)>2048 for v in context.values()):
        raise ValueError('Contexto de acción inválido.')
    def search_result(engine, query):
        engine = 'google' if engine == 'internet' else engine
        inputs = {'engine':engine,'query':query.strip()}
        validate_inputs('search', inputs)
        if context.get('application') == 'chrome':
            base, param = ENGINES[engine]
            return browse_result(base + '?' + urlencode({param: inputs['query']}))
        return {'match':'exact','command_id':'axx.desktop.search','inputs':inputs}
    def browse_result(url):
        return {'match':'exact','command_id':'axx.app.browse','inputs':{'application':'chrome','url':validate_url(url)}}
    def music_query(query):
        query = re.sub(r'^(?:(?:una|un|la|el)\s+)?(?:canci[oó]n|cncion|m[uú]sica|tema|v[ií]deo)\s+', '', query.strip(), flags=re.I)
        query = re.sub(r'^(?:la\s+(?:canci[oó]n|m[uo]sica)\s+(?:de\s+)?|algo\s+(?:de\s+)?|de\s+)', '', query, flags=re.I)
        return re.sub(r'(?:[\s,]+(?:ah[ií]|aqu[ií]|porfa|por\s+favor))+[.!?]*$', '', query, flags=re.I).strip(' .!?')
    def play_result(query):
        query = music_query(query or '')
        if not query or plain(query) in ('la cancion','cancion','esa cancion','esa','ese video','el video'):
            query = context.get('query', '') if context.get('engine') == 'youtube' else ''
        if not query:
            return {'match':'needs_input','message':'¿Qué canción o vídeo quieres reproducir? No hay una búsqueda de YouTube en esta conversación.'}
        validate_inputs('search', {'engine':'youtube','query':query})
        return {'match':'exact','command_id':'axx.app.youtube','inputs':{'application':'chrome','query':query}}
    missing = {'match':'needs_input','message':'¿Qué quieres buscar? Puedes decir «busca gatitos en YouTube».'}
    shell = re.fullmatch(r'(?:/powershell\s+|ejecuta\s+en\s+powershell:\s*)(.+)', text.strip(), re.I | re.S)
    if shell:
        if source != 'text':
            return {'match': 'unsupported', 'message': 'Escribe el comando PowerShell y revisa su aprobación; no se ejecutan scripts dictados.'}
        return {'match': 'exact', 'command_id': 'axx.shell.powershell', 'inputs': {'script': shell[1]}}
    cmd = re.fullmatch(r'(?:/cmd\s+|ejecuta\s+en\s+cmd:\s*)(.+)', text.strip(), re.I | re.S)
    if cmd:
        return {'match': 'exact', 'command_id': 'axx.shell.cmd', 'inputs': {'script': cmd[1]}}
    raw = command_text(text, source)
    linked_video = re.fullmatch(r'(https?://\S+)\s+(?:ponme|pon|abre|reproduce)\s+(?:este|el|ese)\s+v[ií]deo[.!?]*', raw, re.I)
    if linked_video:
        return {'match':'exact','command_id':'axx.desktop.open_url','inputs':{'url':validate_url(linked_video[1])}}
    followup = plain(raw).strip(' .!?')
    if followup in ('reproducela', 'reproducelo', 'reproduce la cancion', 'reproduce esa cancion', 'reproduce el video', 'reproduce ese video'):
        return play_result(None)
    hover = re.fullmatch(r'(?:mueve|mover|pon|poner|coloca|colocar)\s+(?:el\s+)?(?:mouse|rat[oó]n|cursor|puntero)\s+(?:sobre|en)\s+(.+?)\s+en\s+([\w .-]{2,100})[.!?]*', raw, re.I)
    if hover:
        return {'match':'exact','command_id':'axx.app.hover','inputs':{'application':target_name(hover[2],source),'name':hover[1]}}
    desktop_app = re.fullmatch(r'(?:busca|encuentra|localiza)\s+(.+?)\s+en (?:mi|el) escritorio y (?:abrelo|ábrelo|abrela|ábrela)[.!?]*', raw, re.I)
    if desktop_app:
        if not re.fullmatch(r'[\w\s-]{2,100}', desktop_app[1], re.UNICODE):
            return {'match': 'unsupported', 'message': 'Para abrir un archivo del escritorio, indica su nombre exacto en la biblioteca de archivos.'}
        raw = 'abre ' + desktop_app[1]
    if plain(raw).strip(' .!?') in ('mis aplicaciones', 'aplicaciones instaladas', 'lista de aplicaciones', 'muestra mis aplicaciones'):
        return {'match': 'exact', 'command_id': 'axx.desktop.list_apps', 'inputs': {}}
    window_request = re.fullmatch(r'(observa|inspecciona|lee|leer|enfoca|enfocar)\s+(?:(?:(?:los\s+)?controles\s+de|la\s+ventana(?:\s+del?)?)\s+)?([\w .-]{2,100})[.!?]*', raw, re.I)
    if window_request:
        from .windows_automation import list_windows, process_name
        verb, app = plain(window_request[1]), plain(target_name(window_request[2], source)).strip(' .!?')
        windows = [row for row in list_windows() if app in plain(row['title']) or app in plain(process_name(row['pid']))]
        if len(windows) != 1:
            return {'match': 'ambiguous' if windows else 'unsupported',
                    'message': 'Indica el título de una única ventana abierta. Di «mis ventanas» para verlas.'}
        window = windows[0]
        command = 'read' if verb in ('lee', 'leer') else 'focus' if verb in ('enfoca', 'enfocar') else 'inspect'
        inputs = {'window_id': format(window['window_id'], 'x'), 'pid': window['pid']}
        if command == 'read': inputs['expected_title'] = window['title']
        return {'match': 'exact', 'command_id': 'axx.desktop.window.' + command, 'inputs': inputs}
    button_request = re.fullmatch(r'(?:pulsa|presiona|haz clic en|clic en)\s+(?:(?:el|la)\s+)?(?:bot[oó]n\s+)?(.+?)\s+en\s+(?:la\s+ventana\s+(?:de\s+)?)?([\w .-]{2,100})[.!?]*',raw,re.I)
    if button_request:
        from .windows_automation import inspect_controls, list_windows, process_name
        label=plain(button_request[1].strip(' "“”\''))
        app=re.sub(r'^(?:el|la|los|las)\s+','',plain(button_request[2])).strip(' .!?')
        windows=[row for row in list_windows() if app in plain(row['title']) or app in plain(process_name(row['pid']))]
        if len(windows)!=1:
            return {'match':'ambiguous' if windows else 'unsupported','message':'Indica una única ventana abierta de '+button_request[2]+'.'}
        window=windows[0]
        observed=inspect_controls(window['window_id'],window['pid'])
        buttons=[row for row in observed['controls'] if row['control_type']=='ControlType.Button' and row['enabled'] and not row['offscreen'] and plain(row['name'])==label]
        if len(buttons)!=1:
            return {'match':'ambiguous' if buttons else 'unsupported','message':'No encuentro un botón visible y único llamado «'+button_request[1]+'».'}
        return {'match':'exact','command_id':'axx.desktop.window.invoke','inputs':{
            'window_id':format(window['window_id'],'x'),'pid':window['pid'],'control_id':buttons[0]['control_id'],
            'expected_title':window['title'],'expected_name':buttons[0]['name']}}
    writing = (re.fullmatch(r'(?:escribe|pega)\s+en\s+(chatgpt|antigravity)\s+(.+)',raw,re.I | re.S)
               or re.fullmatch(r'(?:escribe|pega)\s+en\s+(?:la\s+ventana\s+(?:de\s+)?)?([\w .-]{2,100}):\s*(.+)',raw,re.I | re.S)
               or re.fullmatch(r'(?:escribe|pega)\s+(.+?)\s+en\s+(?:la\s+ventana\s+(?:de\s+)?)?([\w .-]{2,100})[.!?]*',raw,re.I | re.S))
    if writing:
        first,second=writing[1],writing[2]
        app,text=(first,second) if plain(first) in ('chatgpt','antigravity') or raw.lower().startswith(('escribe en ', 'pega en ')) else (second,first)
        from .windows_automation import list_windows, locate_edit_controls, process_name
        app=re.sub(r'^(?:el|la|los|las)\s+','',app,flags=re.I).strip(' .!?')
        windows=[row for row in list_windows() if plain(app) in plain(row['title']) or plain(app) in plain(process_name(row['pid']))]
        if len(windows)!=1:
            return {'match':'ambiguous' if windows else 'unsupported','message':'Indica una única ventana abierta de '+app+'.'}
        window=windows[0]; observed=locate_edit_controls(window['window_id'],window['pid'])
        if observed.get('truncated') or observed.get('window_title')!=window['title'] or len(observed['controls'])!=1:
            return {'match':'ambiguous','message':'No encuentro un único editor visible en '+app+'. Inspecciona la ventana y elige el control.'}
        return {'match':'exact','command_id':'axx.desktop.window.set_value','inputs':{
            'window_id':format(window['window_id'],'x'),'pid':window['pid'],'control_id':observed['controls'][0]['control_id'],
            'expected_title':window['title'],'value':text}}
    closing = re.fullmatch(r'(?:cierra|cerrar|cierrame|ciérrame|sal de|salir de)\s+(?:(?:la|el)\s+)?(.+?)[.!?]*', raw, re.I)
    if closing:
        from .windows_automation import list_windows, process_name, process_started, read_window_title
        from backend.workspaces import auto_window
        name = re.sub(r'^(?:aplicacion|programa|mi)\s+', '', plain(closing[1]).strip(' .!?'))
        name = plain(target_name(name, source))
        if not re.fullmatch(r'[\w .-]{2,100}', name, re.UNICODE):
            return {'match': 'unsupported', 'message': 'Indica el nombre de una aplicación abierta.'}
        matches = auto_window.app_windows(name, [{**row, 'process_name': process_name(row['pid'])} for row in list_windows()])
        if len(matches) == 1:
            row = matches[0]
            try:
                birth = process_started(row['pid'])
                title = read_window_title(row['window_id'], row['pid'], birth)
            except (OSError, ValueError):
                return {'match': 'unsupported', 'message': 'La ventana cambió; solicita el cierre de nuevo.'}
            inputs = {'window_id': format(row['window_id'], 'x'), 'pid': row['pid'], 'expected_process_started': birth}
            if title.strip():
                inputs['expected_title'] = title
            return {'match': 'exact', 'command_id': 'axx.desktop.window.close', 'inputs': inputs}
        return {'match': 'ambiguous' if matches else 'unsupported',
                'candidates': matches[:6],
                'message': 'Hay varias ventanas de ese programa abiertas; dime cuál cierro.' if matches else 'No veo una ventana abierta con ese nombre. Di «mis ventanas» para ver las disponibles.'}
    engine_pattern = r'(youtube|google|bing|duckduckgo|internet)'
    chrome_search = re.fullmatch(r'(?:en\s+(?:google\s+)?chrome\s+busca|busca\s+en\s+(?:google\s+)?chrome)\s+(.+?)[.!?]*', raw, re.I)
    if chrome_search:
        return browse_result(ENGINES['google'][0] + '?' + urlencode({'q':chrome_search[1]}))
    if re.fullmatch(r'en\s+chrome\s+busca\s*', raw, re.I):return missing
    chrome_compound = re.fullmatch(r'abre\s+(?:google\s+)?chrome\s*(?:,|y)\s*(?:busca|abre|entra\s+a)\s+(.+?)[.!?]*',raw,re.I)
    if chrome_compound:
        rest = chrome_compound[1]
        site = plain(target_name(rest, source))
        if site in SITES:
            return browse_result(SITES[site])
        resolved = resolve_desktop('busca '+rest, source, dict(context, application='chrome'))
        return resolved
    # Compound open+search is a single typed URL action, not two unrelated effects.
    compound = re.fullmatch(r'(?:abre|abrir|abreme|ábreme)\s+'+engine_pattern+r'\s+y\s+(?:busca|buscar|buscame|búscame)(?:\s+(.+))?',raw,re.I)
    if compound:return search_result(compound[1].lower(),compound[2]) if compound[2] else missing
    slash = re.fullmatch(r'/(?:search|buscar)\s+'+engine_pattern+r'(?:\s+(.+))?',raw,re.I)
    if slash:return search_result(slash[1].lower(),slash[2]) if slash[2] else missing
    if re.fullmatch(r'(?:busca|buscar|buscame|búscame)\s+en\s+'+engine_pattern,raw,re.I):return missing
    if re.fullmatch(r'(?:abrela|ábrela|abrelo|ábrelo|abrirlo|abre(?:\s+la)?\s+busqueda)(?:\s+en\s+(?:el\s+)?navegador)?[.!?]*',raw,re.I):
        if context.get('query') and context.get('engine') in ENGINES:return search_result(context['engine'],context['query'])
        if context.get('url'):
            return {'match':'exact','command_id':'axx.desktop.open_url','inputs':{'url':validate_url(context['url'])}}
        return {'match':'needs_input','message':'Indica el enlace o la búsqueda que quieres abrir.'}
    if plain(raw).strip(' .!?') in ('si','confirmar','confirmo'):
        return {'match':'needs_input','message':'No hay una acción pendiente de esa confirmación. Indica qué quieres abrir o buscar.'}
    if re.fullmatch(r'(?:mueve|mover|pon|poner|coloca|colocar|con)\s+(?:el\s+)?(?:mouse|rat[oó]n|cursor|puntero)\s+(?:sobre|en|al|a)\s+(?:el\s+)?primer\s+v[ií]deo[.!?]*',raw,re.I):
        from .windows_automation import list_windows
        matches=[row for row in list_windows() if 'YouTube' in row['title'] and 'Chrome' in row['title']]
        if len(matches)!=1:
            return {'match':'ambiguous' if matches else 'unsupported', 'message':'Necesito una sola ventana de YouTube en Chrome para identificar el primer video.'}
        row=matches[0]
        return {'match':'exact','command_id':'axx.desktop.pointer.first_video','inputs':{'window_id':format(row['window_id'],'x'),'pid':row['pid'],'expected_title':row['title']}}
    pointer = re.fullmatch(r'(?:mueve|mover|pon|poner|coloca|colocar)\s+(?:el\s+)?(?:mouse|rat[oó]n|cursor|puntero)\s+(?:a|en|hasta)\s+(?:x\s*)?(-?\d{1,5})\s*(?:,|y|;|\s)\s*(?:y\s*)?(-?\d{1,5})[.!?]*',raw,re.I)
    if pointer:
        inputs={'x':int(pointer[1]),'y':int(pointer[2])};validate_inputs('move_pointer',inputs)
        return {'match':'exact','command_id':'axx.desktop.pointer.move','inputs':inputs}
    profile = (re.fullmatch(r'(?:abre(?:me)?|abrir|entra(?:me)?|metete)\s+(?:(?:el|al?|en)\s+)*(?:google\s+)?(?:chrome|navegador)\s+(?:con|en|de)\s+(?:el\s+|mi\s+)?(?:perfil|cuenta)\s+(?:de\s+|del?\s+)?(.+?)', plain(raw).strip(' .!?'))
               or re.fullmatch(r'(?:abre(?:me)?|abrir|entra(?:me)?|metete|cambia(?:me)?|usa|pon(?:me)?|ve)\s+(?:(?:al?|en|con)\s+)?(?:el\s+|mi\s+)?perfil\s+(?:de\s+)?(.+?)\s+(?:en|de)\s+(?:el\s+)?(?:google\s+)?(?:chrome|navegador)', plain(raw).strip(' .!?')))
    if profile:
        profiles = windows_system.chrome_profiles()
        # A whole name first; one of its words is enough when only one profile has it.
        for same in (lambda name: name == profile[1], lambda name: profile[1] in name.split()):
            found = [directory for directory, names in profiles.items() if any(same(plain(name)) for name in names)]
            if len(found) == 1:
                return {'match':'exact','command_id':'axx.desktop.chrome_profile','inputs':{'directory':found[0]}}
        if profiles:
            return {'match':'needs_input','message':'En Chrome tienes estos perfiles: ' + ', '.join(names[0] for names in profiles.values() if names) + '. ¿Cuál abro?'}
    spotify_control = re.fullmatch(r'(ponme|pon|reproduce|reproducir|reanuda|pausa|pausar|siguiente|anterior)(?:\s+(?:(?:la|el)\s+)?(?:musica|música|cancion|canción|tema))?(?:\s+(?:de|en))?(?:\s+(?:mi|el))?\s+spotify[.!?]*',raw,re.I)
    if spotify_control:
        if plain(spotify_control[1]) in ('ponme','pon','reproduce','reproducir','reanuda'):
            return {'match':'exact','command_id':'axx.desktop.spotify.play','inputs':{}}
        return {'match':'unsupported','message':'Controla pausa y pistas desde la sesión multimedia de Spotify en Axx.'}
    # «mis favoritos» alone may be the browser's: it needs the music or Spotify next to it.
    if (liked := re.fullmatch(r'(?:busca|buscar|buscame|abre|abreme|ponme|pon|reproduce|reproducir)\s+(?:mas\s+)?(?:(?:mis?|la|las|el|los)\s+)*((?:canciones?|musica|lista|playlist)\s+(?:de\s+)?(?:(?:canciones|musica)\s+)?(?:(?:mis?|la|las|que|lo\s+que)\s+)*)?(me\s+gustan?|favorit[oa]s)(\s+(?:en|de)\s+(?:mi\s+)?spotify)?[.!?\s]*', plain(raw))) \
            and (liked[3] or liked[1] and not liked[1].strip().startswith('lista') or liked[2].startswith('me')):
        from .windows_apps import listed
        if listed('spotify', plain) and not plain(raw).startswith('abre'):
            return {'match':'exact','command_id':'axx.desktop.spotify.play','inputs':{'liked':True}}
        return {'match':'exact','command_id':'axx.desktop.open_url','inputs':{'url':'https://open.spotify.com/collection/tracks'}}
    spotify_query = (re.fullmatch(r'(?:busca|buscar|buscame|búscame|encuentra|ponme|pon|reproduce|reproducir)\s+(.+?)\s+en\s+spotify[.!?]*',raw,re.I)
                     or re.fullmatch(r'(?:busca|buscar|buscame|búscame|encuentra|ponme|pon|reproduce|reproducir)\s+en\s+spotify\s+(.+?)[.!?]*',raw,re.I))
    if spotify_query:
        query=re.sub(r'^a\s+','',spotify_query[1].strip())
        if not 1<=len(query)<=500: return missing
        return {'match':'exact','command_id':'axx.desktop.open_url',
                'inputs':{'url':validate_url('https://open.spotify.com/search/'+quote(query,safe=''))}}
    if re.match(r'^(?:ponme|pon|reproduce|reproducir|escuchar|busca|buscar|buscame|búscame)\b', raw, re.I) and 'spotify' in plain(raw):
        return {'match':'needs_input','message':'¿Qué canción o artista quieres en Spotify? Indica el título para abrir su búsqueda.'}
    media_search = re.fullmatch(r'busca\s+en\s+youtube\s+(.+)', raw, re.I)
    if media_search:
        return search_result('youtube', music_query(media_search[1]))
    music = re.fullmatch(r'(ponme|pon|reproduce|reproducir|escuchar)(?:\s+(.+))?',raw,re.I)
    if music:
        query = music[2] or ''
        if re.match(r'(?:(?:un|una|el|la)\s+)?(?:timer|temporizador|alarma|cron[oó]metro|recordatorio|nota|tarea)\b', query, re.I):
            return None
        media_slot = re.fullmatch(r'(?:en\s+youtube\s+(.+)|(.+?)\s+en\s+youtube)[.!?]*', query, re.I)
        if media_slot:
            return play_result(media_slot[1] or media_slot[2])
        if not query:return missing
        if NOT_MUSIC.match(plain(query)):return None
        named = re.sub(r'^(?:el|la|los|las|mi)\s+', '', plain(query).strip(' .!?'))
        if plain(music[1]) in ('pon', 'ponme'):
            from .windows_apps import listed
            if named in known_names() or listed(named, plain, exact=True):
                # «ponme la calculadora»: he wants it in front of him, not a song called that.
                return resolve_desktop('abre ' + named, source, context)
        if context.get('engine') == 'youtube':
            return play_result(query)
        if SOUNDS_LIKE_MUSIC.match(plain(query)) or plain(music[1]) in ('reproduce','reproducir','escuchar') or plain(music[1])=='ponme' and not THING.match(plain(query)):
            return play_result(query)
        return None
    music_search = re.fullmatch(r'(?:busca|buscar|buscame|búscame)\s+(?:(?:una|un|la|el)\s+)?(?:musica|música|cancion|canción|tema)\s+(?:de\s+)?(.+)', raw, re.I)
    if music_search:return search_result('youtube', music_search[1])
    # «entra a / ve a / llévame a X» opens X only when X is a site or a program; «ve a dormir» stays conversation.
    going = re.fullmatch(r'(?:entra|entrar|entrame|éntrame|ve|vete|ir|m[eé]tete|m[eé]teme|ll[eé]vame|navega|accede)\s+(?:hacia\s+|hasta\s+)?(?:al?|en|para)\s+(.+)', raw, re.I)
    if going:
        # «ve a la tienda», «quiero ir a Disney»: a place, not a program.
        if re.match(r'(?:ve|vete|ir|llevame)\b', plain(raw)) and re.fullmatch(r'(?:(?:la|el)\s+)?(?:tienda|correo|internet|terminal|galeria|consola)[.!?\s]*|disney', plain(going[1])) and not re.match(r've\s+a\s+disney\b', plain(raw)):
            return None
        opened = resolve_desktop('abre ' + going[1], source, context)
        return opened if opened and opened.get('match') == 'exact' else None
    # Preserve URL case and query punctuation. Only trim sentence marks for named targets.
    opening = re.fullmatch(r'(?:abre|abrir|abrirme|abras|abreme|ábreme|inicia|ejecuta)\s+(?:(?:la|el)\s+)?(.+)', raw, re.I)
    if opening:
        target = opening[1].strip()
        folder = re.fullmatch(r'(?:(?:la|el|mi|mis|las|los)\s+)?(?:carpeta\s+(?:de\s+)?(?:(?:las|los|mis?)\s+)?)?(' + '|'.join(FOLDERS) + r')', plain(target).rstrip(' .!?'))
        if folder and (path := user_folder(folder[1])):
            return {'match': 'exact', 'command_id': 'axx.desktop.explorer.folder', 'inputs': {'path': path}}
        name = re.sub(r'^(?:(?:la|el|mi)\s+)?(?:aplicacion|app|programa)(?:\s+de)?\s+|^(?:mi|la|el)\s+', '', plain(target).rstrip('.!?'))
        # «la calculadora de Windows», «el bloc de notas en mi PC»: where it lives is not part of the name.
        name = re.sub(r'\s+(?:de|en|del)\s+(?:(?:mi|el|la)\s+)?(?:windows|sistema|pc|computadora|ordenador|equipo)$', '', name)
        web = re.fullmatch(r'(?:(?:la\s+)?(?:pagina|web|sitio)(?:\s+web)?\s+(?:de\s+)?)?(.+?)(\s+en\s+(?:(?:el\s+)?navegador|internet|la\s+web|(?:una|otra)\s+(?:nueva\s+)?pestana(?:\s+nueva)?|(?:google\s+)?chrome))?', name)
        on_web, in_chrome = web[1] != name, 'chrome' in (web[2] or '')
        name = plain(target_name(web[1], source))
        if name == 'yotube': name = 'youtube'
        if name in SITES and (on_web or name in WEB_ONLY):
            return browse_result(SITES[name]) if in_chrome else {'match': 'exact', 'command_id': 'axx.desktop.open_url', 'inputs': {'url': SITES[name]}}
        for key, (_, relative, aliases) in APPS.items():
            # Paint has no System32 program on current Windows: its Start entry opens it.
            if name in aliases and (key != 'paint' or (Path(os.environ.get('SystemRoot', r'C:\Windows')) / relative).is_file()):
                return {'match': 'exact', 'command_id': 'axx.desktop.open_app', 'inputs': {'app': key}}
        if name in SITES:
            from .windows_apps import find_app
            try:
                # «Zoom Workplace» and «Google Drive» are what he calls Zoom and Drive; «YouTube Music» is not YouTube.
                installed = [row for row in find_app(name, plain) if re.sub(r'\W', '', plain(row['name'])) == re.sub(r'\W', '', name)
                             or name in plain(row['name']).split() and not set(plain(row['name']).split()) - {name, *GENERIC_WORDS}]
            except (OSError, ValueError, subprocess.TimeoutExpired):
                installed = []
            if installed:
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': installed[0]['app_id']}}
            return {'match': 'exact', 'command_id': 'axx.desktop.open_url', 'inputs': {'url': SITES[name]}}
        said_page = re.match(r'(?:la\s+)?(?:pagina|web|sitio)\b', plain(target))
        target = re.sub(r'\s+(?:punto|dot)\s+', '.', web[1] if said_page and not re.search(r'https?://', target, re.I) else target, flags=re.I)
        if re.match(r'https?://', target, re.I) or re.fullmatch(r'(?:[\w-]+\.)+[A-Za-z]{2,}(?:[/?:#].*)?', target):
            url = target if re.match(r'https?://', target, re.I) else 'https://' + target
            validate_url(url)
            return {'match': 'exact', 'command_id': 'axx.desktop.open_url', 'inputs': {'url': url}}
        if said_page and re.fullmatch(r'(?:siguiente|anterior|\d+|un[oa]|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|primera|segunda|tercera|ultima|principal|de\s+(?:arriba|abajo))', name):
            return None
        if said_page:
            return search_result('google', web[1])
        if not re.search(r'[;&|\n\r]', target):
            from .windows_apps import find_app
            try:
                candidates = next((rows for known in PROGRAM_NAMES.get(name, (name,)) if (rows := [
                    row for row in find_app(known, plain) if known == name or re.sub(r'\W', '', known) in re.sub(r'\W', '', plain(row['name']))])), [])
            except (OSError, ValueError, subprocess.TimeoutExpired):
                return {'match': 'unsupported', 'message': 'No pude consultar las aplicaciones de Windows. Prueba «mis aplicaciones» para reintentar.'}
            if name == 'chrome':
                # A substring match may only be Chrome Remote Desktop or a PWA.
                candidates = [row for row in candidates if plain(row['name']) in ('chrome', 'google chrome')]
            if len(candidates) == 1:
                return {'match': 'exact', 'command_id': 'axx.desktop.installed_app', 'inputs': {'app_id': candidates[0]['app_id']}}
            if candidates:
                return {'match': 'ambiguous', 'message': 'Hay varias aplicaciones. Usa «abre» y el nombre completo: ' + ', '.join(c['name'] for c in candidates[:12]), 'candidates': candidates[:12]}
        if name in APPS['paint'][2]:
            return {'match': 'exact', 'command_id': 'axx.desktop.open_app', 'inputs': {'app': 'paint'}}
        return {'match': 'unsupported', 'message': 'No encontré una aplicación instalada con ese nombre. Consulta «mis aplicaciones» o indica una dirección web.'}
    search = re.fullmatch(r'(?:busca|buscar|buscame|búscame)\s+en\s+(youtube|google|bing|duckduckgo|internet)\s+(.+)', raw, re.I)
    if search:
        engine, query = search[1].lower(), search[2]
    else:
        search = re.fullmatch(r'(?:busca|buscar|buscame|búscame)\s+(.+?)\s+en\s+(youtube|google|bing|duckduckgo|internet)[.!?]*', raw, re.I)
        if not search:
            bare = re.fullmatch(r'(?:busca|buscar|buscame|búscame)(?:\s+(.+))?',raw,re.I)
            if bare and re.match(r'(?:al?\s+(?!como\b)|(?:(?:el|la|un|una|mi)\s+)?(?:archivo|documento|programa|carpeta|app|aplicaci[oó]n)\b|(?:un|una|el|la)[.!?\s]*$)', bare[1] or '', re.I):
                return None  # a file, a program, somebody at home, or half a sentence: not something for Google
            if bare:
                return search_result(context.get('engine') if context.get('engine') in ENGINES else 'google',bare[1]) if bare[1] else missing
            if raw.startswith(('/search','/buscar')):return missing
            return None
        query, engine = search[1], search[2].lower()
    return search_result(engine, query)


def _audio_output_state(level=None, muted=None):
    """Read the default playback endpoint master volume and mute state, after setting the ones given (COM)."""
    if os.name != 'nt':
        return None
    import uuid
    from ctypes import POINTER, byref, c_char, c_float, c_int, c_uint, c_void_p, WINFUNCTYPE

    class _Vtable:
        def __init__(self, pointer):
            self.pointer = pointer
            self.table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents

        def method(self, index, restype, *argtypes):
            return WINFUNCTYPE(restype, c_void_p, *argtypes)(self.table[index])

    def guid(text):
        buffer = (c_char * 16)()
        buffer.raw = uuid.UUID(text).bytes_le
        return buffer

    try:
        ole32 = ctypes.WinDLL('ole32', use_last_error=True)
        ole32.CoInitializeEx.argtypes = [c_void_p, c_uint]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoCreateInstance.argtypes = [c_void_p, c_void_p, c_uint, c_void_p, POINTER(c_void_p)]
        ole32.CoCreateInstance.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []
        ole32.CoUninitialize.restype = None
    except Exception:
        return None
    initialized = False
    pointers = []
    try:
        initialized = ole32.CoInitializeEx(None, 0) in (0, 1)
        enumerator = c_void_p()
        clsid = guid('{BCDE0395-E52F-467C-8E3D-C4579291692E}')
        iid_enum = guid('{A95664D2-9614-4F35-A746-DE8DB63617E6}')
        if ole32.CoCreateInstance(ctypes.addressof(clsid), None, 23,
                                   ctypes.addressof(iid_enum), byref(enumerator)) != 0 or not enumerator:
            return None
        pointers.append(enumerator)
        device = c_void_p()
        if _Vtable(enumerator).method(4, ctypes.c_long, c_uint, c_uint, POINTER(c_void_p))(
                enumerator, 0, 0, byref(device)) != 0 or not device:
            return None
        pointers.append(device)
        endpoint = c_void_p()
        iid_endpoint = guid('{5CDF2C82-841E-4546-9722-0CF74078229A}')
        if _Vtable(device).method(3, ctypes.c_long, c_void_p, c_uint, c_void_p, POINTER(c_void_p))(
                device, ctypes.addressof(iid_endpoint), 23, None, byref(endpoint)) != 0 or not endpoint:
            return None
        pointers.append(endpoint)
        endpoint_vt = _Vtable(endpoint)
        if level is not None and endpoint_vt.method(7, ctypes.c_long, c_float, c_void_p)(endpoint, level / 100, None) < 0:
            return None
        if muted is not None and endpoint_vt.method(14, ctypes.c_long, c_int, c_void_p)(endpoint, muted, None) < 0:
            return None
        volume, silent = c_float(), c_int()
        hr_volume = endpoint_vt.method(9, ctypes.c_long, POINTER(c_float))(endpoint, byref(volume))
        hr_mute = endpoint_vt.method(15, ctypes.c_long, POINTER(c_int))(endpoint, byref(silent))
        if hr_volume != 0:
            return None
        return {'volume': round(max(0.0, min(1.0, float(volume.value))), 4),
                'muted': bool(silent.value) if hr_mute == 0 else None}
    except Exception:
        return None
    finally:
        for pointer in reversed(pointers):
            try:
                _Vtable(pointer).method(2, ctypes.c_ulong)(pointer)
            except Exception:
                pass
        if initialized:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def _program_files(label, app_id):
    """Executables that prove this program opened: its own file, the documented ones and the known aliases."""
    from backend.application_catalog import profile_for
    from backend.workspaces.auto_window import _PROCESS_HINTS, APP_ALIASES
    found = {re.sub(r'[^a-z0-9]', '', plain(label)) + '.exe'}
    if executable := re.search(r'([^\\/!]+\.exe)$', app_id, re.I):
        found.add(executable[1].casefold())
    try:
        profile = profile_for(label)
        found.update(name.casefold() for name in (profile or {}).get('process_names', []))
    except (OSError, ValueError):
        pass
    for key, aliases in APP_ALIASES.items():
        if plain(label) in aliases:
            found.update(_PROCESS_HINTS.get(key, ()))
    return tuple(found - {'explorer.exe', 'cmd.exe', 'powershell.exe', 'applicationframehost.exe'})


def opens_at_once(text):
    """True when «abre X» names exactly one known thing, from memory only: safe to start before the owner finishes talking."""
    from . import windows_apps
    said = re.fullmatch(r'(?:abre|abreme|abrir)\s+(?:(?:el|la|mi)\s+)?(.+)', plain(command_text(text, 'voice')).strip(' .,!'))
    if not said:
        return False
    name = plain(target_name(said[1], 'voice'))
    if name in SITES or any(name in row[2] for row in APPS.values()):
        return True
    names = {re.sub(r'\W', '', known) for known in PROGRAM_NAMES.get(name, (name,))}
    return bool({re.sub(r'\W', '', plain(row['name'])) for row in windows_apps._cache} & names)


def open_target(kind, inputs, cancelled=None, control=None):
    validate_inputs(kind, inputs)
    if kind == 'close_window' and 'expected_process_started' not in inputs:
        return {'success': False, 'output': {'closed': False},
                'error': 'Cierre bloqueado: falta la instancia observada del proceso. Observa la ventana de nuevo.',
                'evidence': {'verification': 'observed_window_identity_required',
                             'accepted': False, 'effect_executed': False}}
    if os.name != 'nt':
        raise ValueError('Esta acción requiere Axx para Windows.')
    # The owner moving the mouse takes the input lease back; that stops clicks and keys, not opening an app.
    stop = getattr(control, 'cancelled', cancelled) if kind in ('installed_app', 'open_app', 'settings_page') else cancelled
    if stop is not None and stop.is_set(): raise ValueError('Acción cancelada antes de abrir.')
    if kind in windows_system.KINDS and kind != 'settings_page':
        return windows_system.run(kind, inputs, control)
    if kind in ('notepad_text', 'explorer_folder'):
        from .application_flows import execute_flow
        return execute_flow(kind, inputs, control)
    if kind in ('installed_app', 'list_apps'):
        from .windows_apps import capability_status, installed_apps
        rows = installed_apps()
        if kind == 'list_apps':
            applications = [capability_status(row) for row in rows]
            return {'success': True, 'output': {'applications': applications},
                    'evidence': {'verification': 'windows_inventory', 'count': len(applications)}}
        app = next((row for row in rows if row['app_id'] == inputs['app_id']), None)
        if not app:
            raise ValueError('La aplicación no aparece en el inventario de Windows. Actualiza la lista.')
        target, label = 'shell:AppsFolder\\' + app['app_id'], app['name']
        app_aliases = ()
    elif kind == 'list_windows':
        from .windows_automation import list_windows
        rows = list_windows()
        return {'success': True, 'output': {'windows': rows},
                'evidence': {'verification': 'visible_windows_inventory', 'accepted': True, 'count': len(rows)}}
    elif kind == 'close_window':
        from .windows_automation import close_window
        output = close_window(int(inputs['window_id'], 16), inputs['pid'], cancelled=cancelled,
                              **{key: inputs[key] for key in ('expected_title', 'expected_process_started') if key in inputs})
        return {'success': output['closed'], 'output': output,
                'evidence': {'verification': 'window_disappeared' if output['closed'] else 'close_requested',
                             'accepted': output['closed'], 'window_id': output['window_id'], 'pid': output['pid']}}
    elif kind == 'move_pointer':
        if control is None: raise ValueError('El dueño de entrada de Windows no está conectado.')
        output=control.move_absolute(inputs['x'],inputs['y'])
        return {'success':bool(output['confirmed']),'output':output,
                'evidence':{'verification':'cursor_readback','accepted':bool(output['confirmed'])}}
    elif kind == 'media_key':
        if control is None: raise ValueError('El dueño de entrada de Windows no está conectado.')
        key, repeat = inputs['key'], inputs['repeat']
        events = []
        for _ in range(repeat):
            events.append({'type': 'key', 'key': key, 'down': True})
            events.append({'type': 'key', 'key': key, 'down': False})
        before = _audio_output_state() if key in ('VolumeUp', 'VolumeDown', 'VolumeMute') else None
        control.events(events)
        if before is not None:
            deadline = time.monotonic() + 1.0
            after, observed = before, False
            while time.monotonic() < deadline:
                time.sleep(0.05)
                current = _audio_output_state()
                if current is None:
                    break
                after = current
                if key == 'VolumeUp' and after['volume'] > before['volume'] + 0.0005:
                    observed = True
                    break
                if key == 'VolumeDown' and after['volume'] < before['volume'] - 0.0005:
                    observed = True
                    break
                if key == 'VolumeMute' and after.get('muted') is not None and before.get('muted') is not None \
                        and after['muted'] != before['muted']:
                    observed = True
                    break
            at_limit = ((key == 'VolumeUp' and before['volume'] >= 0.999)
                        or (key == 'VolumeDown' and before['volume'] <= 0.001))
            if observed or at_limit:
                output = {'key': key, 'repeat': repeat, 'before': before, 'after': after}
                if at_limit and not observed:
                    output['at_limit'] = True
                return {'success': True, 'output': output,
                        'evidence': {'verification': 'audio_endpoint_readback', 'accepted': True,
                                     'effect_uncertain': False, 'observed_change': observed,
                                     'at_limit': at_limit and not observed, 'before': before, 'after': after}}
        return {'success': True, 'output': {'key': key, 'repeat': repeat},
                'evidence': {'verification': 'input_delivery_only', 'accepted': True, 'effect_uncertain': True}}
    elif kind == 'spotify_play':
        if control is None: raise ValueError('El dueño de entrada de Windows no está conectado.')
        from .windows_automation import UncertainEffect, find_named, focus_window, inspect_controls, invoke_control, list_windows, process_name
        spotify=lambda:[row for row in list_windows() if process_name(row['pid']).casefold()=='spotify.exe' and row['title']]
        if inputs.get('liked'):
            os.startfile('spotify:collection:tracks')
            until=time.monotonic()+12
            while not spotify() and time.monotonic()<until and not control.is_set(): time.sleep(.3)
        windows=spotify()
        if len(windows)!=1: raise ValueError('Abre una única ventana de Spotify antes de reproducir.')
        window=windows[0]; hwnd=window['window_id']; pid=window['pid']
        focus_window(hwnd,pid,control=control)
        def playback_button():
            observed=inspect_controls(hwnd,pid,cancelled=control)
            buttons=[row for row in observed['controls'] if row['control_type']=='ControlType.Button' and row['enabled'] and not row['offscreen']]
            previous=next((row for row in buttons if plain(row['name']) in ('anterior','previous')),None)
            following=next((row for row in buttons if plain(row['name']) in ('siguiente','next')),None)
            if not previous or not following: raise ValueError('Spotify no expone su barra de reproducción.')
            left=previous['bounds']; right=following['bounds']
            candidates=[row for row in buttons if plain(row['name']) in ('reproducir','play','pausar','pausa','pause')
                        and left['x']+left['width'] <= row['bounds']['x']
                        and row['bounds']['x']+row['bounds']['width'] <= right['x']
                        and abs(row['bounds']['y']-left['y']) <= max(20,left['height'])]
            if len(candidates)!=1: raise ValueError('No hay un botón único de reproducción en Spotify.')
            return candidates[0]
        def liked_button():
            found=find_named(hwnd,pid,['me gusta','te gustan','liked songs'],limit=40,cancelled=control)
            rows=[row for row in found['controls'] if row['control_type']=='ControlType.Button' and row['enabled'] and not row['offscreen']
                  and re.match(r'(?:reproducir|play|pausar|pausa|pause)\b.*(?:me gusta|te gustan|liked songs)',plain(row['name']))]
            if not rows: raise ValueError('Spotify no expone su barra de reproducción.')
            return rows[0]
        # The bar below may be playing another song: the list's own button is what tells.
        wanted=liked_button if inputs.get('liked') else playback_button
        deadline=time.monotonic()+12
        while True:
            try:
                button=wanted()
                break
            except ValueError as exc:
                if str(exc)!='Spotify no expone su barra de reproducción.' or time.monotonic()>=deadline or control.is_set():
                    raise
                time.sleep(.5)
        if plain(button['name']).split()[0] in ('pausar','pausa','pause'):
            return {'success':True,'output':{'playing':True,'already_playing':True},'evidence':{'verification':'spotify_uia_playback_state','accepted':True}}
        invoke_control(hwnd,pid,button['control_id'],window['title'],button['name'],cancelled=control)
        for _ in range(8):
            time.sleep(.25)
            try: name=plain(wanted()['name'])
            except ValueError: continue
            if name.split()[0] in ('pausar','pausa','pause'):
                return {'success':True,'output':{'playing':True,'already_playing':False},'evidence':{'verification':'spotify_uia_playback_state','accepted':True}}
        raise UncertainEffect('Spotify recibió la pulsación, pero no confirmó que esté reproduciendo.')
    elif kind == 'invoke_window_button':
        if control is None: raise ValueError('El dueño de entrada de Windows no está conectado.')
        from .windows_automation import focus_window, invoke_control
        hwnd=int(inputs['window_id'],16); pid=inputs['pid']
        focus_window(hwnd,pid,control=control)
        output=invoke_control(hwnd,pid,inputs['control_id'],inputs['expected_title'],inputs['expected_name'],cancelled=control)
        where={k:output[k] for k in ('x','y') if type(output.get(k)) is int}  # pressed control centre, for the visible cursor
        return {'success':True,'output':{'button_sent':True,'effect_verified':False,'button':inputs['expected_name'],
                                         'window':inputs['expected_title'],**where},
                'evidence':{'verification':output['verification'],'accepted':True,'window_id':hwnd,'pid':pid,
                            'control_id':inputs['control_id']}}
    elif kind == 'first_video_pointer':
        if control is None: raise ValueError('El dueño de entrada de Windows no está conectado.')
        from .windows_automation import focus_window, read_window_content
        window_id=int(inputs['window_id'],16)
        observed=read_window_content(window_id,inputs['pid'],inputs['expected_title'],cancelled=control)
        if observed.get('truncated'): raise ValueError('La lista de controles está incompleta; no puedo identificar el primer video.')
        video=next((row for row in observed['links'] if row.get('video_id')),None)
        item=next((row for row in observed['controls'] if video and row['control_id']==video['control_id']),None)
        if not item or item.get('offscreen') or item['bounds']['width']<1 or item['bounds']['height']<1:
            raise ValueError('No hay un primer video visible y verificable en YouTube.')
        focus_window(window_id,inputs['pid'],control=control)
        bounds=item['bounds']; output=control.move_absolute(bounds['x']+bounds['width']//2,bounds['y']+bounds['height']//2)
        output.update(video_title=video['title'],video_id=video['video_id'])
        return {'success':bool(output['confirmed']),'output':output,
                'evidence':{'verification':'cursor_readback','accepted':bool(output['confirmed']),'window_id':window_id,'pid':inputs['pid']}}
    elif kind == 'cli_anything_scan':
        from .cli_anything_engine import ENGINE
        app = ENGINE.scan_window(int(inputs['window_id'], 16), inputs['pid'], cancelled=cancelled)
        return {'success': True, 'output': app.to_dict(),
                'evidence': {'verification': 'uia_capabilities_observed', 'accepted': True,
                            'window_id': app.window_id, 'pid': app.pid, 'count': len(app.controls)}}
    elif kind in ('inspect_window', 'read_window', 'focus_window', 'set_window_value'):
        from .windows_automation import focus_window, inspect_controls, read_window_content, set_control_value
        window_id = int(inputs['window_id'], 16)
        if kind in ('inspect_window', 'read_window'):
            output = (read_window_content(window_id, inputs['pid'], inputs['expected_title'], cancelled=cancelled)
                      if kind == 'read_window' else inspect_controls(window_id, inputs['pid'], cancelled=cancelled))
            evidence = {'verification': output['verification'], 'accepted': True,
                        'window_id': window_id, 'pid': inputs['pid']}
        elif kind == 'focus_window':
            options = {'control': control}
            if 'expected_process_started' in inputs:
                options['expected_process_started'] = inputs['expected_process_started']
            output = focus_window(window_id, inputs['pid'], **options)
            evidence = {'verification': output['verification'], 'accepted': True,
                        'window_id': window_id, 'pid': inputs['pid']}
        else:
            options={'cancelled':cancelled}
            if 'expected_title' in inputs: options['expected_title']=inputs['expected_title']
            output = set_control_value(window_id, inputs['pid'], inputs['control_id'], inputs['value'], **options)
            evidence = {'verification': output['verification'], 'accepted': True,
                        'window_id': window_id, 'pid': inputs['pid'],
                        'control_id': inputs['control_id'],
                        'value_sha256': output['value_sha256'], 'value_length': output['value_length']}
            output = {key: value for key, value in output.items() if key != 'success'}
        return {'success': True, 'output': output, 'evidence': evidence}
    elif kind == 'open_app':
        label, relative, app_aliases = APPS[inputs['app']]
        target = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / relative)
        if not Path(target).is_file():
            raise ValueError(f'{label} no está instalado en este equipo.')
    elif kind == 'settings_page':
        target, label, app_aliases = windows_system.SETTINGS_PAGES[inputs['page']], 'Configuración', ('Settings',)
    elif kind == 'search':
        base, param = ENGINES[inputs['engine']]
        target = base + '?' + urlencode({param: inputs['query']})
        label = target
    else:
        target = validate_url(inputs['url'])
        label = target
    before = []
    if kind in ('installed_app', 'open_app', 'settings_page'):
        from .windows_automation import list_windows
        before = list_windows()
        if stop is not None and stop.is_set():
            raise ValueError('Acción cancelada antes de abrir.')
    launcher = 'os.startfile'
    try:
        os.startfile(target)
    except OSError:
        # Shell namespace resolution (shell:AppsFolder\...) depends on the
        # process owner's LOCALAPPDATA. A redirected profile (isolated tests,
        # portable hosts) makes ShellExecute report "file not found"; delegate
        # the same shell target to the interactive explorer.exe, which owns
        # the real user shell namespace.
        if not target.startswith('shell:'):
            raise
        explorer = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'explorer.exe'
        if not explorer.is_file():
            raise
        # The delegated shell must resolve the signed-in user's real known
        # folders, not the redirected profile inherited by this process.
        shell_env = os.environ.copy()
        real_local = Path(os.environ.get('USERPROFILE') or str(Path.home())) / 'AppData' / 'Local'
        if real_local.is_dir():
            shell_env['LOCALAPPDATA'] = str(real_local)
        subprocess.Popen([str(explorer), target], env=shell_env, close_fds=True)
        launcher = 'explorer.exe shell handoff'
    # A shell handoff proves only that Windows accepted the launch request.
    # UI actions remain blocked until a matching foreground window is observed.
    evidence = {'verification': 'os_handoff', 'target': target, 'accepted': True,
                'launch_requested': True, 'launcher': launcher, 'window_observed': False,
                'foreground_verified': False, 'ready_for_action': False}
    if kind in ('installed_app', 'open_app', 'settings_page'):
        from .windows_automation import observe_foreground
        expected_process = None
        if kind == 'open_app' and inputs['app'] in ('notepad', 'explorer'):
            expected_process = Path(target).name.lower()
        elif kind == 'installed_app' and plain(label) in ('chrome', 'google chrome'):
            expected_process = 'chrome.exe'
        look = {'timeout': 10.0 if kind == 'installed_app' else 4.0, 'before': before,
                'aliases': app_aliases, 'expected_process': expected_process}
        if kind == 'installed_app' and not expected_process:
            look['processes'] = _program_files(label, app['app_id'])
        try:
            try:
                observed = observe_foreground(label, cancelled=cancelled, control=control, **look)
            except ValueError:
                # The owner touching the mouse takes the input lease back, which is right, but it does
                # not undo the launch: keep looking without ever moving the focus.
                request = getattr(control, 'cancelled', None)
                if request is None or request.is_set() or not control.is_set():
                    raise
                observed = observe_foreground(label, cancelled=request, passive=True, **look)
        except (OSError, ValueError):
            # Dispatch already happened. A cancelled or lost observation cannot
            # establish that the launch was cancelled before taking effect.
            evidence['window_verification'] = 'observation_interrupted'
        else:
            evidence.update({key: observed[key] for key in
                             ('window_observed', 'foreground_verified', 'ready_for_action')})
            evidence['window_verification'] = observed['verification']
            evidence['window'] = observed.get('window')
        if not evidence['ready_for_action']:
            evidence.update(effect_uncertain=True, reconciliation_required=True)
            return {'success': False, 'output': {'target': target, 'label': label, 'ready_for_action': False},
                    'error': 'Windows recibió la solicitud, pero no pude verificar la aplicación en primer plano.',
                    'evidence': evidence}
        evidence['verification'] = evidence['window_verification']
    return {'success': True, 'output': {'target': target, 'label': label,
                                        'ready_for_action': evidence['ready_for_action']},
            'evidence': evidence}


def run_shell(kind, inputs, workspace, cancelled):
    validate_inputs(kind, inputs)
    executable = Path(os.environ.get('SystemRoot', r'C:\Windows')) / ('System32/cmd.exe' if kind == 'cmd' else 'System32/WindowsPowerShell/v1.0/powershell.exe')
    if os.name != 'nt' or not executable.is_file():
        raise ValueError('El intérprete de comandos de Windows no está disponible.')
    # Fixed launcher and exact reviewed text. Never accept model output here.
    if kind == 'cmd':
        command = [str(executable), '/d', '/s', '/c', inputs['script']]
    else:
        script = "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); $OutputEncoding = [Console]::OutputEncoding; $ErrorActionPreference = 'Stop';\n" + inputs['script']
        encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')
        command = [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-OutputFormat', 'Text', '-EncodedCommand', encoded]
    runtime_names = {'systemroot', 'windir', 'path', 'temp', 'tmp', 'userprofile', 'appdata', 'localappdata',
                     'programdata', 'programfiles', 'programfiles(x86)', 'commonprogramfiles', 'comspec',
                     'number_of_processors', 'processor_architecture', 'username', 'computername'}
    env = {key: value for key, value in os.environ.items() if key.lower() in runtime_names}
    if cancelled.is_set():
        return {'success': False, 'error': 'Comando cancelado antes de ejecutar.', 'evidence': {'cancelled': True}}
    process, job = spawn_managed_process(command,
                                        cwd=str(workspace), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()
    def collect(pipe, target):
        try:
            while chunk := pipe.read(4096):
                remaining = MAX_OUTPUT - len(target)
                target.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    overflow.set()
                    break
        finally:
            pipe.close()
    readers = [threading.Thread(target=collect, args=(pipe, target), daemon=True) for pipe, target in zip((process.stdout, process.stderr), buffers)]
    for reader in readers:
        reader.start()
    reason = None
    status = 'exited'
    try:
        deadline = time.monotonic() + SHELL_TIMEOUT
        while process.poll() is None:
            if cancelled.is_set():
                status = 'cancelled'
                reason = 'Comando cancelado. Los cambios que ya haya realizado no se deshacen.'
            elif overflow.is_set():
                status = 'output_limit'
                reason = 'Comando detenido: la salida superó el límite de 64 KiB.'
            elif time.monotonic() >= deadline:
                status = 'timeout'
                reason = 'Comando detenido: superó el límite de 30 segundos.'
            if reason:
                break
            time.sleep(.02)
    finally:
        # Also clean up child processes after the reviewed command exits.
        terminate_process_tree(process, job)
        for reader in readers:
            reader.join(2)
    if cancelled.is_set():
        status = 'cancelled'
        reason = 'Comando cancelado. Los cambios que ya haya realizado no se deshacen.'
    elif overflow.is_set():
        status = 'output_limit'
        reason = 'Comando detenido: la salida superó el límite de 64 KiB.'
    # cmd.exe writes in the Windows OEM code page when launched without a console.
    # PowerShell explicitly uses UTF-8 above.
    encoding = f'cp{ctypes.windll.kernel32.GetOEMCP()}' if kind == 'cmd' else 'utf-8'
    output = {'stdout': bytes(buffers[0]).decode(encoding, errors='replace'),
              'stderr': bytes(buffers[1]).decode(encoding, errors='replace'),
              'exit_code': process.returncode, 'status': status,
              'output_truncated': overflow.is_set()}
    return {'success': reason is None and process.returncode == 0, 'output': output,
            'error': reason or (f'{"CMD" if kind == "cmd" else "PowerShell"} terminó con código {process.returncode}.' if process.returncode else None),
            'evidence': {'exit_code': process.returncode, 'cancelled': cancelled.is_set(), 'verification': 'process_exit', 'cwd': str(workspace),
                         'process_status': status, 'output_truncated': overflow.is_set(), 'application_effect_verified': False}}


def run_powershell(inputs, workspace, cancelled):
    return run_shell('powershell', inputs, workspace, cancelled)
