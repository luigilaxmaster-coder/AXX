"""Spanish command carriers and slot aliases; never rewrite arbitrary payloads."""
import re
import time
import unicodedata
from difflib import SequenceMatcher

from backend.speech.speech_text import spanish_integer


def plain(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.casefold()) if not unicodedata.combining(c))


VERBS = {
    'abre': ('abre', 'abrir', 'abrirme', 'abreme', 'abras', 'abrirnos', 'lanza', 'lanzar', 'arranca', 'inicia', 'iniciar'),
    'cierra': ('cierra', 'cerrar', 'cerrarme', 'cierrame', 'cierres'),
    'busca': ('busca', 'buscar', 'buscarme', 'buscame', 'busques'),
    'reproduce': ('reproduce', 'reproducir', 'reproduceme', 'reproduzcas', 'escucha', 'escuchar'),
    'mueve': ('mueve', 'mover', 'moverme', 'mueveme', 'muevas', 'coloca', 'colocar', 'colocame'),
    'enfoca': ('enfoca', 'enfocar', 'enfoques'),
    'lee': ('lee', 'leer', 'leeme', 'leas'),
    'pulsa': ('pulsa', 'pulsar', 'pulses'),
}
FORM = {word: verb for verb, words in VERBS.items() for word in words}
VOICE_VERBS = {'habre': 'abre', 'avre': 'abre', 'bosca': 'busca', 'vusca': 'busca',
               'reprogoce': 'reproduce', 'reprodose': 'reproduce'}
TARGETS = {'you tube': 'youtube', 'yotube': 'youtube', 'yotune': 'youtube', 'google chrome': 'chrome', 'chat gpt': 'chatgpt'}
VOICE_TARGETS = {'yotube': 'youtube', 'yutube': 'youtube', 'yu tube': 'youtube',
                 'crom': 'chrome', 'gugle': 'google', 'espotifai': 'spotify',
                 'espotify': 'spotify', 'spatifi': 'spotify', 'obsedia': 'obsidian',
                 'potifi': 'spotify', 'potify': 'spotify', 'espotifi': 'spotify', 'spotifai': 'spotify', 'es potifai': 'spotify',
                 'guasap': 'whatsapp', 'wasap': 'whatsapp', 'wasa': 'whatsapp', 'watsap': 'whatsapp', 'whatsap': 'whatsapp',
                 'feisbuk': 'facebook', 'feisbu': 'facebook', 'face': 'facebook', 'fibu': 'facebook', 'insta': 'instagram',
                 'tik tok': 'tiktok', 'netflis': 'netflix', 'nefli': 'netflix', 'yimeil': 'gmail', 'jimeil': 'gmail', 'g mail': 'gmail',
                 'anti gravity': 'antigravity', 'antigraviti': 'antigravity', 'yutu': 'youtube', 'llutub': 'youtube', 'youtu': 'youtube'}
# How people name a program -> the names Windows may list it under (Spanish, English).
PROGRAM_NAMES = {
    **dict.fromkeys(('ajustes', 'settings', 'configuracion', 'configuraciones'), ('configuracion', 'settings')),
    **dict.fromkeys(('tienda', 'store', 'windows store', 'tienda de microsoft'), ('microsoft store',)),
    **dict.fromkeys(('cmd', 'consola', 'linea de comandos', 'simbolo del sistema', 'command prompt'), ('simbolo del sistema', 'command prompt')),
    **dict.fromkeys(('powershell', 'power shell'), ('windows powershell',)),
    **dict.fromkeys(('vs code', 'vscode', 'code', 'visual studio', 'visual code'), ('visual studio code',)),
    **dict.fromkeys(('recortes', 'herramienta de recortes', 'snipping tool', 'recortador'), ('herramienta recortes', 'snipping tool')),
    **dict.fromkeys(('task manager', 'administrador de tarea', 'administrador de tareas'), ('administrador de tareas', 'task manager')),
    **dict.fromkeys(('edge', 'msedge', 'microsoft edge'), ('microsoft edge',)),
    **dict.fromkeys(('navegador', 'browser', 'internet'), ('google chrome', 'microsoft edge', 'brave', 'firefox')),
    **dict.fromkeys(('teams', 'microsoft teams'), ('microsoft teams',)), 'opera': ('opera', 'browser opera', 'opera browser'),
    **dict.fromkeys(('camara', 'camera', 'webcam'), ('camara', 'camera')), **dict.fromkeys(('fotos', 'photos', 'galeria'), ('fotos', 'photos')),
    **dict.fromkeys(('correo', 'mail'), ('correo', 'mail', 'outlook')), **dict.fromkeys(('epic', 'epic games'), ('epic games launcher',)),
    **dict.fromkeys(('winword', 'microsoft word'), ('word',)), 'microsoft excel': ('excel',), **dict.fromkeys(('power point', 'microsoft powerpoint'), ('powerpoint',)),
    'obs': ('obs studio', 'obs'), 'clipchamp': ('microsoft clipchamp',), 'to do': ('microsoft to do',),
    **dict.fromkeys(('escritorio remoto', 'remote desktop'), ('conexion a escritorio remoto', 'remote desktop connection')),
    **dict.fromkeys(('notas', 'notas rapidas', 'sticky notes'), ('notas rapidas', 'sticky notes')), 'phone link': ('enlace movil', 'phone link'),
    # AI desktop clients are resolved to the exact observed Windows Start AppID.
    # These aliases never imply a CLI invocation or permit arbitrary commands.
    **dict.fromkeys(('antigravity', 'anti gravity'), ('antigravity',)),
    'codex': ('codex',), 'codex desktop': ('codex desktop', 'codex'),
    'claude': ('claude',), 'claude desktop': ('claude desktop', 'claude'),
    'claude code': ('claude code', 'claude'),
}
CARRIER = re.compile(
    r'^(?:(?:(?:oye|hola|hey|ok|ey|escucha)[,\s]+)?axx\b[\s,.:!-]*|(?:oye|hola|hey)[,\s]+|'
    r'por\s+favor[,\s]+|(?:(?:me|nos)\s+)?(?:puedes|podr[ií]as|pod[ií]as)[,:\s]+|'
    r'(?:quiero|necesito|quisiera|me\s+gustar[ií]a)\s+que\s+(?:me\s+)?|primero[,\s]+|pero\s+)', re.I)
SEARCH_TARGETS = {'chrome', 'youtube', 'google', 'bing', 'duckduckgo', 'internet', 'spotify'}
SEARCH_NAMES = '|'.join(re.escape(name) for name in sorted(SEARCH_TARGETS | TARGETS.keys() | VOICE_TARGETS.keys(), key=len, reverse=True))


def command_sequence(text, source):
    raw = command_carrier(text)
    if raw.startswith('/'):
        return None
    forms = set(FORM) | {'pon','ponme','poner','observa','encuentra','encontrar','localiza','lista','muestra','consulta','pausa','reanuda','inspecciona','crea','crear','copia','renombra','calcula','guarda','borra','elimina','envia','organiza','convierte','descarga','instala'}
    head = re.match(r'\w+', raw)
    leading_search = re.match(r'^(?:en|and)\s+(?:'+SEARCH_NAMES+r')[.,:]?\s+(?:busca|buscar|buscame|búscame|encuentra|encontrar|localiza)\b',raw,re.I)
    if not head or not leading_search and plain(head[0]) not in forms | (set(VOICE_VERBS) if source == 'voice' else set()): return None
    # Mask quoted payloads before finding separators; preserve original offsets and text.
    masked = list(raw); quote = None; escaped = False
    for index, char in enumerate(raw):
        if quote:
            # Whitespace here would let the separator consume a quoted final argument.
            masked[index] = '#'
            if char == quote and not escaped: quote = None
            escaped = char == '\\' and not escaped
        elif char in ('"', '«', '“') or char == "'" and (index == 0 or not raw[index-1].isalnum()):
            quote = {'«':'»','“':'”'}.get(char,char); masked[index] = '#'; escaped = False
    verbs = r'(?:' + '|'.join(sorted(forms | {'envía','escribe','pega','teclea'}, key=len, reverse=True)) + r')\b'
    separator = r'\s*(?:;|\n+|\s+(?:y\s+)?(?:luego|despu[eé]s)\s*,?\s+|,\s*(?:y\s+)?(?='+verbs+r')|\s+y\s+(?='+verbs+r'))\s*'
    cuts = list(re.finditer(separator, ''.join(masked), re.I))
    if not cuts: return None
    starts = [0] + [cut.end() for cut in cuts]
    ends = [cut.start() for cut in cuts] + [len(raw)]
    for index, start in enumerate(starts):
        if re.match(r'(?:escribe|pega|teclea)\b',raw[start:],re.I):
            # Free-form typing owns its entire remaining payload, including command-like words.
            return [raw[a:b].strip() for a,b in zip(starts[:index],ends[:index])] + [raw[start:].strip()]
    return [raw[start:end].strip() for start,end in zip(starts,ends)]


_QUOTED_CONTROL = r'(?:"([^"\r\n]{1,200})"|«([^»\r\n]{1,200})»|“([^”\r\n]{1,200})”)'
_OBSERVABLE_CLICK = re.compile(r'pulsa\s+' + _QUOTED_CONTROL + r'\s+hasta ver\s+' + _QUOTED_CONTROL + r'\.?', re.I)


def observable_clicks(instruction, limit):
    """Closed text grammar for explicitly requested buttons with positive UIA readback."""
    parts = command_sequence(instruction, 'text') or [instruction]
    matches = [_OBSERVABLE_CLICK.fullmatch(part.strip()) for part in parts]
    if not any(matches):
        return ()
    if not all(matches) or len(parts) > min(5, limit):
        raise ValueError('Usa hasta cinco pasos con botón y resultado explícitos dentro del límite de la tarea.')
    clicks = []
    for match in matches:
        button, target = (name.strip() for name in match.groups() if name is not None)
        if not button or not target or button.casefold() == target.casefold():
            raise ValueError('El botón y el resultado visible deben ser distintos.')
        clicks.append((button, target))
    return tuple(clicks)


def target_name(value, source):
    key = ' '.join(plain(value).strip(' .!?').split())
    return (VOICE_TARGETS.get(key) if source == 'voice' else None) or TARGETS.get(key) or value


def command_carrier(text):
    """Strip only the request prefix, before interpreting any argument slots."""
    raw = text.strip()
    if raw.startswith('/') or re.match(r'^ejecuta\s+en\s+(?:cmd|powershell):', raw, re.I):
        return raw
    raw = re.sub(r'^[¡¿\s]+', '', raw)
    for _ in range(6):
        stripped = CARRIER.sub('', raw, count=1).lstrip('¿¡ ,')
        if stripped == raw: break
        raw = stripped
    if re.match(r'^(?:escribe|pega|teclea)\b', raw, re.I):
        return raw
    raw = re.sub(r',\s*por favor[?.!]*$', '', raw, flags=re.I)
    desire = re.match(r'^(?:quiero|necesito|quisiera|me gustar[ií]a)\s+(\w+)\b', raw, re.I)
    if desire and plain(desire[1]) in FORM:
        raw = raw[desire.start(1):]
    return raw


def command_text(text, source):
    """Return canonical command syntax while keeping every argument literal."""
    raw = command_carrier(text)
    if raw.startswith('/') or re.match(r'^(?:escribe|pega|teclea|ejecuta\s+en\s+(?:cmd|powershell):)\b', raw, re.I):
        return raw
    # Only an explicit imperative carrier is removed. Negation, quotes and
    # informational requests keep their leading words and cannot match a verb.
    def verb(word):
        key = plain(word)
        return FORM.get(key) or (VOICE_VERBS.get(key) if source == 'voice' else None)
    leading_target = re.fullmatch(r'(?:en|and)\s+('+SEARCH_NAMES+r')[.,:]?\s+(\w+)\b(?:\s+([\s\S]+))?', raw, re.I)
    if leading_target and (source == 'voice' or not raw.lower().startswith('and ')):
        target = plain(target_name(leading_target[1], source))
        if target in SEARCH_TARGETS and (verb(leading_target[2]) == 'busca' or plain(leading_target[2]) in {'encuentra','encontrar','localiza'}):
            query = leading_target[3] or ''
            return ('en Chrome busca ' if target == 'chrome' else 'busca en '+target+' ')+query
    head = re.match(r'^(\w+)\b', raw)
    if head and (canonical := verb(head[1])):
        tail = raw[head.end():]
        if source == 'voice':tail = re.sub(r'^[.,:]\s+', ' ', tail)
        if canonical in {'abre','cierra','enfoca','lee','mueve','pulsa'}:
            tail = re.sub(r'\s+por favor[?.!]*$', '', tail, flags=re.I)
        raw = canonical+tail
    explicit_search = re.fullmatch(r'(?:encuentra|encontrar|localiza)\s+([\s\S]+?)\s+(?:en|usando|con)\s+('+SEARCH_NAMES+r')[.!?]*', raw, re.I)
    if explicit_search and plain(target_name(explicit_search[2],source)) in SEARCH_TARGETS:
        raw = 'busca '+explicit_search[1]+' en '+plain(target_name(explicit_search[2],source))
    leading_slot = re.fullmatch(r'(busca|reproduce|ponme|pon)\s+en\s+('+SEARCH_NAMES+r')(\s+[\s\S]+)?', raw, re.I)
    if leading_slot:
        target = plain(target_name(leading_slot[2], source))
        if target in SEARCH_TARGETS:
            raw = leading_slot[1]+' en '+target+(leading_slot[3] or '')
    trailing_slot = re.fullmatch(r'(busca|reproduce|ponme|pon)\s+([\s\S]+?)\s+en\s+('+SEARCH_NAMES+r')[.!?]*', raw, re.I)
    if trailing_slot:
        target = plain(target_name(trailing_slot[3], source))
        if target in SEARCH_TARGETS:
            raw = trailing_slot[1]+' '+trailing_slot[2]+' en '+target
    media = re.fullmatch(r'(reproduce|reanuda|pausa)\s+([\w ]{2,30})[.!?]*', raw, re.I)
    if media and plain(target_name(media[2], source)) == 'spotify':
        raw = media[1]+' Spotify'
    search = re.fullmatch(r'busca\s+([\s\S]+?)\s+(?:usando|con|en)\s+([\w ]{2,30})[.!?]*', raw, re.I)
    if search:
        target = plain(target_name(search[2], source)).strip(' .!?')
        if target in SEARCH_TARGETS:
            return ('en Chrome busca '+search[1] if target == 'chrome' else 'busca '+search[1]+' en '+target)
    return raw


def voice_suggestion(text):
    """A close unknown verb is a question, never execution authorization."""
    head = re.match(r'^(\w{5,14})\s+(.{2,200})$', text)
    if not head or plain(head[1]) in FORM or plain(head[1]) in {'nunca','explica','explicame','quisiera','quiero','necesito'}:
        return None
    scores = {}
    for form, canonical in FORM.items():
        score = SequenceMatcher(None, plain(head[1]), form).ratio()
        scores[canonical] = max(scores.get(canonical,0),score)
    ranked = sorted(scores.items(),key=lambda item:item[1],reverse=True)
    if ranked[0][1] < .85 or ranked[0][1]-ranked[1][1] < .12:return None
    return ranked[0][0]+' '+head[2]


class LocalFollowUpState:
    """Bounded follow-up context for zero-inference local commands (e.g. 'otro chin')."""

    def __init__(self, ttl_s: float = 8.0, clock=time.monotonic):
        self.ttl_s = float(ttl_s)
        self.clock = clock
        self._last: dict | None = None

    def record_scroll(self, direction: str, delta_y: int) -> None:
        self._last = {
            'kind': 'scroll',
            'direction': direction,
            'delta_y': int(delta_y),
            'expires': self.clock() + self.ttl_s,
        }

    def clear(self) -> None:
        self._last = None

    def active_scroll(self, now: float | None = None) -> dict | None:
        if not self._last or self._last.get('kind') != 'scroll':
            return None
        current = self.clock() if now is None else float(now)
        if current > self._last['expires']:
            self._last = None
            return None
        return dict(self._last)


_SCROLL_DOWN_RE = re.compile(
    r'^(?:baja|bajar|desplaza(?:te)?(?:\s+hacia)?\s+abajo|scrollea(?:\s+hacia)?\s+abajo)'
    r'(?:\s+(?:la\s+pantalla|la\s+p[aá]gina|el\s+contenido))?'
    r'(?:\s+(un\s+chin|un\s+poco|un\s+poquito|bastante|mucho|m[aá]s))?$'
)
_SCROLL_UP_RE = re.compile(
    r'^(?:sube|subir|desplaza(?:te)?(?:\s+hacia)?\s+arriba|scrollea(?:\s+hacia)?\s+arriba)'
    r'(?:\s+(?:la\s+pantalla|la\s+p[aá]gina|el\s+contenido))?'
    r'(?:\s+(un\s+chin|un\s+poco|un\s+poquito|bastante|mucho|m[aá]s))?$'
)
_SCROLL_FOLLOWUP_RE = re.compile(
    r'^(?:(m[aá]s\s+abajo|otro\s+chin(?:\s+(?:m[aá]s|abajo|arriba))?|un\s+chin\s+m[aá]s|un\s+poco\s+m[aá]s|dale\s+m[aá]s|sigue\s+(?:bajando|subiendo))|(m[aá]s\s+arriba))$'
)


def _scroll_amount(modifier: str | None) -> tuple[str, int]:
    mod = plain(modifier or '').strip()
    if mod in ('un chin', 'un poco', 'un poquito'):
        return 'small', 240
    if mod in ('bastante', 'mucho'):
        return 'large', 720
    return 'normal', 480


_NUMBERS = {**{plain(spanish_integer(value)): value for value in range(101)}, 'un': 1, 'una': 1, 'la mitad': 50}
_NUM = r'(\d{1,3}|' + '|'.join(sorted(_NUMBERS, key=len, reverse=True)) + ')'
_PERCENT = rf'(?:al?|en|hasta)\s+(?:el\s+|un\s+)?{_NUM}(?:\s*%|\s+por\s*ciento)?'
_AMOUNT = r'(?:\s+(?:un\s+(?:chin(?:ito)?|poc(?:o|ito)|poquito)|bastante|mucho|mas))*'
_PC = r'(?:la\s+|el\s+|mi\s+|esta\s+|este\s+)?(?:computadora|compu|pc|laptop|ordenador|equipo|maquina)'
_NOW = r'(?:\s+(?:ahora(?:\s+mismo)?|ya|por\s+favor|porfa))*'
_BRIGHTNESS = rf'(?:el\s+|al\s+)?brillo(?:\s+(?:de\s+la\s+pantalla|de\s+{_PC}|del\s+(?:monitor|equipo)))?'
_SET = r'(?:(?:pon|ponme|ponle|poner|sube|subir|subele|subeme|baja|bajar|bajale|bajame|deja|dejame|cambia|ajusta)\s+)'
_RADIO = r'(?:el\s+|la\s+)?(?:(wi[\s-]?fi|wai[\s-]?fai|gu?ai[\s-]?fai)|blue\s?tooth|blu\s?tu(?:th|t|s)?)(?:\s+(?:de|en)\s+' + _PC + ')?'
_TABS = r'(?:pestan(?:a|ita)s|tabs)'
_OPEN_PAGE = re.compile(r'(?:(?:abre|abreme|abrir|abras|muestra|muestrame|ensename|(?:entra|metete)\s+(?:a|en)|ve\s+a|vete\s+a|llevame\s+a|ir\s+a|pon|ponme)\s+)(?:la\s+|las\s+|los\s+|el\s+)?'
                        r'(?:configuracion(?:es)?|ajustes|opciones)\s+(?:de|del)\s+(?:la\s+|el\s+|las\s+|los\s+)?(.+?)(?:\s+(?:de|en)\s+(?:windows|' + _PC + '))?')
_PAGE_NAMES = {name: page for page, names in (
    ('sonido', 'sonido|audio|volumen|altavoces'), ('pantalla', 'pantalla|pantallas|brillo|monitor'), ('wifi', 'wifi|wi-fi|wi fi'), ('bluetooth', 'bluetooth'),
    ('energia', 'energia|bateria|suspension'), ('aplicaciones', 'aplicaciones|apps|programas'), ('actualizaciones', 'actualizaciones|actualizacion|windows update'),
    ('notificaciones', 'notificaciones'), ('microfono', 'microfono'), ('camara', 'camara'), ('teclado', 'teclado|escritura'), ('mouse', 'mouse|raton|touchpad'),
    ('fondo', 'fondo|fondo de pantalla|fondo de escritorio'), ('red', 'red|redes|internet'), ('impresoras', 'impresora|impresoras'), ('sistema', 'sistema'),
) for name in names.split('|')}


def spoken_number(text):
    return int(text) if text.isdigit() else _NUMBERS[text]


def tabs_wanted(cleaned):
    """«cierra tres pestañas» is 3, «todas menos esta» is 0 (all but the front one); None when it is something else."""
    if re.fullmatch(rf'(?:cierra|cierrame|cerrar|quita|quitame)\s+(?:(?:todas\s+)?las(?:\s+(?:demas|otras))?|todas|(?:las\s+)?(?:demas|otras))\s+{_TABS}'
                    r'(?:\s+(?:menos|excepto|salvo)\s+(?:esta|la\s+(?:actual|activa|de\s+(?:ahora|delante)|que\s+(?:estoy|tengo)(?:\s+(?:viendo|usando|abierta|delante))?)|en\s+la\s+que\s+estoy)|\s+abiertas)?', cleaned):
        return 0
    if (match := re.fullmatch(rf'(?:cierra|cierrame|cerrar|quita|quitame)\s+(?:las\s+|estas\s+)?{_NUM}\s+{_TABS}', cleaned)) and spoken_number(match[1]) > 1:
        return spoken_number(match[1])
    return None


def tabs_kept(cleaned):
    """«cierra todas las pestañas y déjame solo YouTube»: the name of the one that stays, or None."""
    close, only = r'(?:cierra|cierrame|cerrar|quita|quitame)', r'(?:solo|solamente|nada\s+mas|unicamente)'
    name = r'(?:(?:la|el|los|las)\s+)?(?:(?:pestana\s+)?(?:de|del|que\s+dice)\s+)?(?!(?:esta|actual|activa)\b)(\w[\w .-]{1,40})'
    every = rf'(?:todas(?:\s+las)?|las(?:\s+(?:demas|otras))?|todas\s+las\s+demas)\s+{_TABS}(?:\s+abiertas)?'
    match = re.fullmatch(rf'{close}\s+(?:{every}|todas)[\s,]+(?:(?:y\s+)?(?:deja(?:me)?|dejando)\s+(?:{only}\s+)?|menos\s+|excepto\s+|salvo\s+|que\s+no\s+sean?\s+){name}(?:\s+(?:abiert[oa]|{only}))?', cleaned) \
        or re.fullmatch(rf'deja(?:me)?\s+{only}\s+(?:abiert[oa]\s+)?(?:la\s+)?pestana\s+(?:de|del)\s+(\w[\w .-]{{1,40}})', cleaned)
    # «y déjame trabajar», «menos la primera», «menos YouTube y Gmail»: not the name of one tab.
    return match[1].strip(' .') if match and not re.match(r'(?:\w+[aei]r|que|la\s+que|primer[oa]?|segund[oa]|tercer[oa]?|ultim[oa]|un[oa]?|mi[oa]|eso|tranquil\w+|volumen|sonido|musica|computadora|pc|' + _NUM + r')\b|.*\s[ye]\s', match[1]) else None


def resolve_system_intent(cleaned):
    """Whole sentences about this computer itself; anything around them (a question, a «no», a song) leaves no match."""
    def order(command, **inputs):
        return {'intent': 'system', 'command_id': 'axx.desktop.' + command, 'inputs': inputs, 'model_calls': 0}
    # Brightness.
    if re.fullmatch(rf'{_SET}?{_BRIGHTNESS}\s+(?:al?\s+)?(?:maximo|tope|todo|full)', cleaned):
        return order('brightness', percent=100)
    if re.fullmatch(rf'{_SET}?{_BRIGHTNESS}\s+al?\s+minimo', cleaned):
        return order('brightness', percent=0)
    # «súbelo en un 10 por ciento» is 10 more, not 10.
    by = re.match(r'(?:sub|baj)\w*\s.*\sen\s', cleaned)
    if not by and (match := re.fullmatch(rf'{_SET}?{_BRIGHTNESS}\s+{_PERCENT}', cleaned)) and (level := spoken_number(match[1])) <= 100:
        return order('brightness', percent=max(5, level))
    if match := re.fullmatch(rf'(sube|subir|subele|subeme|aumenta|aumentar|mas|ponme\s+mas|dame\s+mas|baja|bajar|bajale|bajame|reduce|reducir|menos|ponme\s+menos)({_AMOUNT})\s+{_BRIGHTNESS}'
                             rf'({_AMOUNT})(?:\s+(?:en\s+)?(?:un\s+)?{_NUM}(?:\s*%|\s+por\s*ciento))?', cleaned):
        said = match[2] + match[3]
        size = min(100, spoken_number(match[4])) if match[4] else 10 if re.search(r'chin|poc|poq', said) else 40 if re.search(r'bastante|mucho', said) else 20
        return order('brightness', delta=size if match[1].startswith(('su', 'au', 'mas', 'ponme mas', 'dame')) else -size)
    if match := re.fullmatch(rf'(?:pon|ponme|deja)\s+{_BRIGHTNESS}{_AMOUNT}\s+(alto|fuerte|bajo|bajito|suave)', cleaned):
        return order('brightness', delta=20 if match[1] in ('alto', 'fuerte') else -20)
    # Exact volume and mute; louder and quieter stay with the media keys.
    if not by and (match := re.fullmatch(rf'{_SET}?(?:el\s+|la\s+)?(?:volumen|sonido|audio|musica)(?:\s+de\s+{_PC})?\s+{_PERCENT}', cleaned)) and (level := spoken_number(match[1])) <= 100:
        return order('volume', level=level)
    if re.fullmatch(r'(?:(?:quita|quitar|quitale|desactiva)\s+(?:el\s+)?(?:silencio|mute)|desmutea|desmutealo|desmutear|(?:activa|reactiva|devuelve|devuelveme|prende|enciende)\s+el\s+(?:sonido|audio)|(?:pon|ponme)\s+el\s+sonido|vuelve\s+a\s+poner\s+el\s+(?:sonido|audio))', cleaned):
        return order('volume', muted=False)
    if re.fullmatch(rf'(?:(?:silencia|silenciar|mutea|mutear)(?:\s+(?:el\s+(?:audio|sonido|volumen)|la\s+musica|{_PC}))?|mutealo|pon(?:me|lo)?\s+en\s+silencio|(?:quita|apaga|desactiva)\s+el\s+(?:sonido|audio))', cleaned):
        return order('volume', muted=True)
    # Wi-Fi and Bluetooth.
    if match := re.fullmatch(rf'(prende|prender|prendeme|enciende|encender|enciendeme|activa|activar|activame|conecta|conectar|conectame|habilita|pon|ponme|(apaga|apagar|apagame|desactiva|desactivar|desconecta|desconectar|desconectame|deshabilita|quita|quitar|quitame))\s+{_RADIO}{_NOW}', cleaned):
        return order('radio', radio='wifi' if match[3] else 'bluetooth', on=not match[2])
    # Session and power.
    if re.fullmatch(rf'(?:bloquea|bloquear|bloqueame|tranca)\s+(?:{_PC}|(?:la\s+|mi\s+)?(?:pantalla|sesion)(?:\s+de\s+(?:{_PC}|windows))?|windows){_NOW}', cleaned):
        return order('lock')
    if re.fullmatch(r'(?:minimiza(?:me|lo)?|minimizar|esconde(?:me)?)\s+(?:todo|todas(?:\s+las\s+ventanas)?|todas\s+las\s+(?:ventanas|aplicaciones))(?:\s+(?:abiertas|del\s+medio))?|(?:muestra(?:me)?|ensena(?:me)?|dejame\s+ver)\s+el\s+escritorio', cleaned):
        return order('minimize_all')
    if re.fullmatch(r'(?:cancela|cancelar|cancelame|anula|aborta|deten|detener|para|quita)\s+(?:el\s+)?(?:apagado|reinicio)(?:\s+de\s+' + _PC + rf')?{_NOW}', cleaned):
        return order('power', action='cancel')
    if re.fullmatch(rf'(?:(?:suspende|suspender|suspendeme|duerme|dormir)\s+{_PC}|(?:pon|poner|ponme)\s+(?:a\s+dormir\s+{_PC}|{_PC}\s+(?:a\s+dormir|en\s+(?:suspension|reposo)))){_NOW}', cleaned):
        return order('power', action='sleep')
    if match := re.fullmatch(rf'(?:(apaga|apagar|apagame)|reinicia|reiniciar|reiniciame)\s+(?:{_PC}|windows){_NOW}(?:\s+(?:en|dentro\s+de)\s+(?:(media\s+hora)|{_NUM}\s+(segundos?|minutos?|horas?)))?{_NOW}', cleaned):
        unit = {'s': 1, 'm': 60, 'h': 3600}[match[4][0]] if match[4] else 0
        seconds = 1800 if match[2] else spoken_number(match[3]) * unit if unit else 60
        if seconds > 600:
            return {'intent': 'unsupported', 'message': 'La cuenta atrás puede ser de 30 segundos a 10 minutos.', 'model_calls': 0}
        return order('power', action='shutdown' if match[1] else 'restart', delay_s=max(30, seconds))
    if (match := _OPEN_PAGE.fullmatch(cleaned)) and (page := _PAGE_NAMES.get(match[1])):
        return order('settings', page=page)
    if name := tabs_kept(cleaned):
        return {'intent': 'close_tabs', 'count': 0, 'keep_name': name, 'model_calls': 0}
    if (count := tabs_wanted(cleaned)) is not None:
        return {'intent': 'close_tabs', 'count': count, 'model_calls': 0}
    return None


def resolve_zero_inference_intent(
    text: str,
    source: str = 'text',
    *,
    followup_state: LocalFollowUpState | None = None,
    now: float | None = None,
) -> dict | None:
    """Resolve unambiguous local OS/UI commands without model inference.

    Complex or ambiguous instructions return None so they escalate cleanly.
    """
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 240:
        return None
    cleaned = plain(command_carrier(text)).strip(' .!?')
    if not cleaned:
        return None

    # 1. Scroll & Dominican / short follow-up expressions
    if m := _SCROLL_DOWN_RE.fullmatch(cleaned):
        amount, mag = _scroll_amount(m.group(1))
        if followup_state is not None:
            followup_state.record_scroll('down', -mag)
        return {'intent': 'scroll', 'direction': 'down', 'amount': amount, 'delta_y': -mag, 'model_calls': 0}
    if m := _SCROLL_UP_RE.fullmatch(cleaned):
        amount, mag = _scroll_amount(m.group(1))
        if followup_state is not None:
            followup_state.record_scroll('up', mag)
        return {'intent': 'scroll', 'direction': 'up', 'amount': amount, 'delta_y': mag, 'model_calls': 0}

    if followup_state is not None and (active := followup_state.active_scroll(now=now)):
        if m := _SCROLL_FOLLOWUP_RE.fullmatch(cleaned):
            if m.group(2) or 'arriba' in cleaned or 'subiendo' in cleaned:
                direction = 'up'
            elif 'abajo' in cleaned or 'bajando' in cleaned:
                direction = 'down'
            else:
                direction = active['direction']
            mag = 240 if 'chin' in cleaned else 480
            delta_y = mag if direction == 'up' else -mag
            followup_state.record_scroll(direction, delta_y)
            return {'intent': 'scroll', 'direction': direction, 'amount': 'followup', 'delta_y': delta_y, 'model_calls': 0}

    # 2. Volume & playback media keys (including Dominican variants)
    size, sound = r'(?:\s+(?:un\s+chin(?:ito)?|un\s+poc(?:o|ito)|bastante|mucho|mas))*', r'(?:al\s+|el\s+|la\s+|a\s+la\s+)?(?:volumen|sonido|audio|musica)'
    for key, verb, limit in (('VolumeUp', r'(?:sube|subir|aumenta|aumentar|subele|sube\s*me|mas)', r'(?:pon|sube)(?:le)?\s+(?:el\s+)?volumen\s+(?:al?\s+)?(?:maximo|tope|cien|100|todo)'),
                             ('VolumeDown', r'(?:baja|bajar|reduce|reducir|bajale|baja\s*me|menos)', r'(?:pon|baja)(?:le)?\s+(?:el\s+)?volumen\s+(?:al?\s+)?(?:minimo|cero)')):
        if re.fullmatch(verb + size + r'\s+' + sound + size, cleaned):
            repeat = 1 if re.search(r'chin|poc', cleaned) else 5 if re.search(r'bastante|mucho', cleaned) else 2
            return {'intent': 'media_key', 'key': key, 'repeat': repeat, 'model_calls': 0}
        if re.fullmatch(limit, cleaned):
            # Windows moves the volume 2 points a press: 50 presses reach either end from anywhere.
            return {'intent': 'media_key', 'key': key, 'repeat': 50, 'model_calls': 0}
    if louder := re.fullmatch(r'(?:pon|ponme|ponle)\s+(?:el\s+volumen|la\s+musica|la\s+cancion|el\s+sonido|el\s+audio|el\s+video)\s+(?:(?:un\s+(?:poco|poquito|chin)\s+)?mas\s+)?(alt[ao]|fuerte|dur[ao]|baj[ao]|bajit[ao]|suave|suavecit[ao])', cleaned):
        return {'intent': 'media_key', 'key': 'VolumeUp' if louder[1][:3] in ('alt', 'fue', 'dur') else 'VolumeDown', 'repeat': 1 if re.search(r'chin|poc', cleaned) else 3, 'model_calls': 0}
    if re.fullmatch(r'(?:pon|ponme)\s+(?:la\s+musica|la\s+cancion|el\s+video|spotify)\s+en\s+pausa|(?:pon|dale)\s+(?:en\s+)?(?:play|pausa)', cleaned):
        return {'intent': 'media_key', 'key': 'MediaPlayPause', 'repeat': 1, 'model_calls': 0}
    if cleaned in ('subele', 'bajale'):
        return {'intent': 'media_key', 'key': 'VolumeUp' if cleaned == 'subele' else 'VolumeDown', 'repeat': 2, 'model_calls': 0}
    if re.fullmatch(r'(?:(?:pon|ponme|pasa|cambia|salta|dale|ve)\s+)?(?:a\s+)?(?:la\s+|el\s+)?(?:siguiente|proxim[ao])\s+(?:cancion|pista|tema)|(?:pasa|cambia|salta|quita)(?:\s+de|\s+esta|\s+la)?\s+(?:cancion|pista)|(?:cancion|pista|tema)\s+siguiente', cleaned):
        return {'intent': 'media_key', 'key': 'MediaNext', 'repeat': 1, 'model_calls': 0}
    if re.fullmatch(r'(?:(?:pon|ponme|ve|vuelve|regresa)\s+)?(?:a\s+)?(?:la\s+|el\s+)?(?:cancion|pista|tema)\s+(?:anterior|de\s+antes)|(?:la\s+)?anterior\s+(?:cancion|pista)', cleaned):
        return {'intent': 'media_key', 'key': 'MediaPrevious', 'repeat': 1, 'model_calls': 0}
    if system := resolve_system_intent(cleaned):
        return system
    if re.fullmatch(r'(?:pausa|reanuda)(?:\s+(?:la\s+musica|el\s+audio|la\s+cancion|el\s+video|la\s+pelicula))?|(?:para|deten|quita|continua|dale\s+play\s+a|sigue\s+con)\s+(?:la\s+(?:musica|cancion|pelicula)|el\s+video)|dale\s+play', cleaned):
        return {'intent': 'media_key', 'key': 'MediaPlayPause', 'repeat': 1, 'model_calls': 0}

    # 3. Window management (explicitly bounded to window targets, never abstract words like "minimiza riesgos")
    if re.fullmatch(r'(?:minimiza|minimizar|minimizame|minimizala|minimizalo|esconde|achica)(?:\s+(?:(?:la|esta|esa)\s+)?ventana|\s+(?:esto|eso))?|(?:esconde|baja)\s+(?:la|esta|esa)\s+ventana', cleaned) and cleaned not in ('esconde', 'achica'):
        return {'intent': 'window_state', 'action': 'minimize', 'model_calls': 0}
    if re.fullmatch(r'(?:maximiza|maximizar|maximizame|maximizala|maximizalo|agranda)(?:\s+(?:(?:la|esta|esa)\s+)?ventana|\s+(?:esto|eso))?', cleaned) and cleaned != 'agranda':
        return {'intent': 'window_state', 'action': 'maximize', 'model_calls': 0}
    if re.fullmatch(r'(?:restaura|restaurar)(?:\s+(?:(?:la|esta|esa)\s+)?ventana)?', cleaned):
        return {'intent': 'window_state', 'action': 'restore', 'model_calls': 0}
    if re.fullmatch(r'(?:(?:mueve|pon|pasa|lleva|manda|cambia|tira)(?:la|me|mela|lo)?\s+)(?:(?:la|esta|esa)\s+ventana\s+|esto\s+|eso\s+)?(?:a|para|en)\s+(?:la\s+otra|el\s+otro|la\s+segunda|el\s+segundo)\s+(?:pantalla|monitor)', cleaned):
        return {'intent': 'window_state', 'action': 'other_monitor', 'model_calls': 0}
    if m := re.fullmatch(r'(?:mueve|pon|coloca|lleva|pasa|ponme)(?:la|lo)?\s+(?:(?:la|esta|esa)\s+ventana\s+)?a\s+la\s+(izquierda|derecha)', cleaned):
        return {'intent': 'window_state', 'action': 'snap_left' if m.group(1) == 'izquierda' else 'snap_right', 'model_calls': 0}

    # 4. Smart pointing (bounded single target; rejects conjunctions like "y corrígelos")
    if m := re.fullmatch(r'(?:senala|senalame|muestra|muestrame|donde esta|apunta a)\s+(?:(?:el|la)\s+)?(?:boton\s+|enlace\s+|campo\s+)?([^,;\n]{2,80})', cleaned):
        target = m.group(1).strip()
        if not re.search(r'\b(?:y|luego|despues)\b', target):
            return {'intent': 'point_control', 'query': target, 'model_calls': 0}

    # 5. Local file search
    if m := re.fullmatch(r'(?:busca|encuentra|localiza)\s+(?:el\s+)?archivo\s+([^\n]{1,100})', cleaned):
        pattern = m.group(1).strip(' "\'«»')
        if pattern and not re.search(r'\b(?:en\s+internet|en\s+google|en\s+youtube)\b', pattern):
            return {'intent': 'file_find', 'pattern': pattern, 'model_calls': 0}

    # 6. Verified skill execution
    if m := re.fullmatch(r'(?:ejecuta|usa|corre)\s+(?:la\s+)?habilidad\s+([a-z0-9_.-]{2,120})', cleaned):
        return {'intent': 'run_skill', 'name': m.group(1), 'model_calls': 0}

    return None


def resolve_preference_intent(text: str) -> dict | None:
    """Resolve conversational UI/performance/provider/quiet-app settings with zero LLM calls."""
    if not isinstance(text, str) or not 2 <= len(text.strip()) <= 240:
        return None
    cleaned = plain(text).strip(' .!?')
    if not cleaned:
        return None

    # Animation / reduced-motion adjustment
    if re.fullmatch(r'(?:reduce|baja|disminuye|suaviza|quita)\s+(?:las\s+)?animaciones', cleaned):
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'reduced_motion': True, 'transition_ms': 0}, 'summary': 'Animaciones reducidas', 'model_calls': 0}
    if re.fullmatch(r'(?:activa|restaura|sube)\s+(?:las\s+)?animaciones', cleaned):
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'reduced_motion': False, 'transition_ms': 200}, 'summary': 'Animaciones restauradas', 'model_calls': 0}

    # Perimeter dimming / intensity
    if re.fullmatch(r'(?:pon|haz|baja|deja)\s+(?:el\s+)?perimetro\s+(?:mas\s+)?(?:tenue|suave|sutil|bajo)', cleaned):
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'perimeter_opacity': 0.18, 'perimeter_thickness_px': 2}, 'summary': 'Perímetro ambiental atenuado al 18%', 'model_calls': 0}
    if re.fullmatch(r'(?:sube|aumenta|pon)\s+(?:el\s+)?perimetro\s+(?:mas\s+)?(?:visible|alto|fuerte)', cleaned):
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'perimeter_opacity': 0.42}, 'summary': 'Perímetro ambiental al 42%', 'model_calls': 0}

    # Five visual modes
    if m := re.fullmatch(r'(?:cambia(?:\s+a)?|pon|activa|usa)(?:\s+el)?\s+modo\s+(minimal|ambient|immersive|focus|diagnostic|minimalista|ambiental|inmersivo|enfoque|diagnostico)', cleaned):
        mode_map = {'minimalista': 'minimal', 'ambiental': 'ambient', 'inmersivo': 'immersive', 'enfoque': 'focus', 'diagnostico': 'diagnostic'}
        target_mode = mode_map.get(m.group(1), m.group(1))
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'visual_mode': target_mode}, 'summary': f'Modo visual cambiado a {target_mode}', 'model_calls': 0}

    # Unify Act materials ("Haz que todos los Acts utilicen el mismo material" / "Cambia todos los Acts a este material")
    if re.fullmatch(r'(?:(?:haz\s+que\s+)?todos\s+los\s+acts\s+(?:utilicen|usen|tengan)\s+(?:el\s+)?mismo\s+material(?:\s+([a-z0-9_-]{3,40}))?|cambia\s+todos\s+los\s+acts\s+(?:a\s+este\s+material|al\s+material\s+([a-z0-9_-]{3,40}))(?:\s+([a-z0-9_-]{3,40}))?)', cleaned):
        m_mat = re.search(r'material\s+([a-z0-9_-]{3,40})$', cleaned)
        material = m_mat.group(1) if m_mat else 'optical_glass'
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'same_act_material': material}, 'summary': f'Material unificado para Acts: {material}', 'model_calls': 0}

    # Preserve individual Act config ("Deja a PRISM con su configuración individual")
    if m := re.fullmatch(r'deja\s+a\s+([a-z0-9_-]{2,32})\s+con\s+su\s+configuracion\s+individual', cleaned):
        act_name = m.group(1).strip().upper()
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'preserve_act_individual': act_name}, 'summary': f'{act_name} mantiene su configuración individual', 'model_calls': 0}

    # Undo / Redo visual preset ("Vuelve al preset anterior", "Deshaz el cambio visual")
    if re.fullmatch(r'(?:vuelve\s+al\s+preset\s+anterior|deshaz(?:\s+el)?(?:\s+ultimo)?\s+cambio\s+visual|restaura\s+el\s+preset\s+anterior)', cleaned):
        return {'intent': 'undo_preference', 'domain': 'ambient', 'action': 'undo', 'patch': {}, 'summary': 'Preset anterior restaurado', 'model_calls': 0}
    if re.fullmatch(r'(?:rehaz(?:\s+el)?\s+cambio\s+visual|vuelve\s+al\s+preset\s+siguiente)', cleaned):
        return {'intent': 'redo_preference', 'domain': 'ambient', 'action': 'redo', 'patch': {}, 'summary': 'Cambio visual rehecho', 'model_calls': 0}

    # Ollama-first routing preference
    if re.fullmatch(r'usa\s+ollama\s+para\s+todo\s+excepto\s+problemas\s+complejos', cleaned):
        return {'intent': 'set_preference', 'domain': 'routing', 'patch': {'prefer_ollama_except_complex': True}, 'summary': 'Política activa: Ollama Cloud prioritario, escalamiento ChatGPT solo en alta complejidad', 'model_calls': 0}

    # Quiet app exclusion ("no me interrumpas mientras estoy en SketchUp")
    if m := re.fullmatch(r'no\s+me\s+interrumpas\s+(?:mientras\s+estoy|cuando\s+uso|en)\s+(?:en\s+)?([a-z0-9_ .-]{2,60})', cleaned):
        app_name = m.group(1).strip()
        return {'intent': 'set_preference', 'domain': 'ambient', 'patch': {'add_quiet_app': app_name}, 'summary': f'Modo silencioso añadido para {app_name}', 'model_calls': 0}

    return None
