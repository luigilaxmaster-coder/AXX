"""Adapter connecting the LIVE engine to AXX's existing CommandService.

No new executor, permission broker or action catalogue is created here: the
adapter resolves the deterministic order through ``backend.simplicity`` and
delegates prepare/execute/verification to the existing CommandService and
ActionExecutor.
"""
from __future__ import annotations

import base64
import copy
from pathlib import Path
import re
import tempfile
import time
import uuid
from typing import Any
from urllib.parse import urlsplit

from backend.actions.windows_system import ADAPTERS as SYSTEM_ADAPTERS, owner_question

# What a spoken or Gemini «order» may become. Everything else stays with the chat model and its approvals.
ORDER_COMMANDS = frozenset((
    'axx.desktop.open_app', 'axx.desktop.installed_app', 'axx.desktop.open_url', 'axx.desktop.search', 'axx.desktop.explorer.folder',
    'axx.app.browse', 'axx.app.youtube', 'axx.desktop.media_key', 'axx.desktop.spotify.play', 'axx.desktop.window.focus',
    'axx.desktop.window.state', 'axx.desktop.window.close', 'axx.desktop.pointer.move', 'axx.file.find', *SYSTEM_ADAPTERS))
# AXX's own sections: the chat already knows how to open them, so never look for a program with that name.
OWN_SECTIONS = re.compile(r'(?:los\s+|las\s+|el\s+|la\s+|mis?\s+)?(?:magic\s+pen|spaces?|acts?|chat|biblioteca|code\s+studio|companion|nexus|notch|design\s+(?:lab|studio)|'
                          r'(?:\w+\s+){1,3}de\s+axx)')
_GO_TO = re.compile(r'(?:ve|vete|pasa|pasame|pasate|cambia|cambiate|enfoca|muestrame|ensename|trae|traeme|regresa|vuelve|llevame)\s+(?:a\s+|al\s+|para\s+)?(?:la\s+ventana\s+de\s+|el\s+|la\s+)?(.+?)(?:\s+al\s+frente)?')
_TO_FRONT = re.compile(r'(?:pon|ponme|ponle|trae|traeme|manda|coloca|deja)(l[oa]s?)?(?:\s+(?:el\s+|la\s+)?(.+?))?\s+(?:al|pal|en\s+el|para\s+el)\s+frente')
_PLACE = re.compile(r'(?:pon|ponme|mueve|pasa|manda|lleva|tira|coloca|deja)\s+(?:el\s+|la\s+)?(.+?)\s+(?:(?:a|en|hacia)\s+la\s+(izquierda|derecha)|(?:a|en|para)?\s*(?:al|la|el)\s+(otr[oa]|segund[oa])\s+(?:pantalla|monitor)|(?:en\s+|a\s+)?(grande|pantalla\s+completa))')

from backend import simplicity
from backend.actions.desktop import APPS, plain
from backend.live.protocol import _ASKS, WRITE_FOR_ME, money_word, name_sound


# Names of boxes and buttons that hold secrets: their values are never read out and AXX never writes there.
SECRET = re.compile(r'contrasen|passw|\b(?:passcode|passphrase|(?<!palabra )clave|pin|cvv|cvc|token\w*|secret\w*|api ?key|otp|2fa|(?:codigo|code|numero|number)\s+(?:de\s+)?(?:seguridad|security|verificacion|verification|tarjeta|cuenta)|'
                    r'(?:card|account|routing|security|verification)\s*(?:number|code)|tarjeta|private key|one time code|seed phrase|recovery (?:key|phrase|code)|frase (?:semilla|de recuperacion)|iban|cedula|pasaporte|ssn)\b')
TERMINAL = re.compile(r'\b(?:terminal|consola|console|powershell|pwsh|cmd|bash|simbolo del sistema|command prompt)\b|xterm')
# The browser's own bar: words written there leave for the search engine, whatever page he named.
_ADDRESS_BAR = re.compile(r'\bdirecciones\b|address and search|address bar|omnibox')
# Next to these words a number on the screen is a code, a card or an account.
_NUMBERED = re.compile(r'\b(?:codigo|code|verific\w*|tarjeta|card|cuenta|iban|cedula)\b')
_MESSAGE_BOX = re.compile(r'\b(?:mensaje|message|prompt|chat|pregunta\w*|ask|reply|responde\w*|respuesta|escribe\w*|type a|compose\w*|prosemirror)\b')
_SEARCH_BOX = re.compile(r'\b(?:busca\w*|busqueda|search|direccion\w*|address|url|find|filtr\w*|filter)\b|omnibox')
_STATES = {'Toggle': {'On': 'activado', 'Off': 'desactivado', 'Indeterminate': 'a medias'}, 'SelectionItem': {True: 'seleccionado'},
           'ExpandCollapse': {'Expanded': 'abierto', 'Collapsed': 'cerrado'}}
_KINDS = {'Button': 'botón', 'Hyperlink': 'enlace', 'Edit': 'cuadro de texto', 'CheckBox': 'casilla', 'Image': 'imagen', 'TabItem': 'pestaña', 'MenuItem': 'menú'}
# «busca dónde se cambia el fondo»: something of the window in front, unless he names a place to search.
_IN_WINDOW = re.compile(r'(?:busca(?:r|me)?|encuentra(?:me)?|localiza(?:me)?)\s+(?!.*\b(?:google|youtube|internet|web)\b).*\bdonde\s+(?:'
                        r'se\s+(?:cambia|(?:des)?activa|pone|quita|configura)n?|(?:esta|queda)n?\s+(?:el|la|los|las)\s+(?:boton|opcion|menu|ajuste|icono)(?:es|s)?)\b.*')


def place(bounds: Any, window: Any) -> str:
    """Where something is in its window, in words: «arriba derecha», «abajo centro», «centro»."""
    if not bounds or not window or not window.get('width') or not window.get('height'):
        return ''
    third = lambda start, size: min(2, max(0, int(3 * (bounds[start] + bounds[size] / 2 - window[start]) / window[size])))
    return ' '.join(dict.fromkeys((('arriba', 'centro', 'abajo')[third('y', 'height')], ('izquierda', 'centro', 'derecha')[third('x', 'width')])))


def nameless(kind: str, where: str) -> str:
    return f"control sin nombre ({', '.join(filter(None, (_KINDS.get(kind, kind), where)))})"



class LiveActionRuntime:
    def __init__(self, commands: Any, chats: Any = None, runtime_getter=None,
                 computer_use: Any = None, sentinel: Any = None):
        self.commands = commands
        self.chats = chats
        self.runtime_getter = runtime_getter
        self.computer_use = computer_use
        self.sentinel = sentinel
        self._looked: dict[str, dict[str, Any]] = {}

    def _chat(self, conversation_id: str) -> dict[str, Any]:
        if self.chats is not None:
            try:
                chat = self.chats.get(conversation_id)
                if isinstance(chat, dict):
                    return chat
            except Exception:
                pass
        return {'id': conversation_id, 'connect_id': conversation_id}

    def _runtime(self) -> Any:
        runtime = self.runtime_getter() if self.runtime_getter else None
        if runtime is None:
            return None
        if getattr(runtime, 'computer_use', None) is None and self.computer_use is not None:
            runtime.computer_use = self.computer_use
        if getattr(runtime, 'sentinel', None) is None and self.sentinel is not None:
            runtime.sentinel = self.sentinel
        return runtime

    @staticmethod
    def _input(semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """Bind keys, dictation or scrolling to the window the owner is using, observed now."""
        window = LiveActionRuntime._window(conversation_id)
        observed = simplicity._observed_window(window) if window else None
        if not observed:
            return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True,
                    'error': 'No veo ninguna ventana abierta donde hacerlo.'}
        return {'command_id': 'axx.desktop.input', 'target_window': simplicity._window_identity_payload(window),
                'inputs': LiveActionRuntime._input_fields(semantic, observed['observation'])}

    @staticmethod
    def _input_fields(semantic: dict[str, Any], obs: dict[str, Any]) -> dict[str, Any]:
        given = semantic.get('inputs') or {}
        inputs: dict[str, Any] = {'window_id': int(obs['window_id']), 'pid': int(obs['pid']),
                                  'observation_id': str(obs['observation_id'])}
        if semantic.get('action') == 'scroll':
            bounds = obs['window_bounds']
            size = min(2000, max(60, abs(int(semantic.get('magnitude') or given.get('magnitude') or 300))))
            down = (semantic.get('direction') or given.get('direction')) != 'up'
            return {**inputs, 'action': 'scroll', 'x': int(bounds['x']) + int(bounds['width']) // 2,
                    'y': int(bounds['y']) + int(bounds['height']) // 2, 'delta_x': 0, 'delta_y': -size if down else size}
        if semantic.get('action') == 'type_text':
            return {**inputs, 'action': 'type_text', 'text': given['text']}
        arrows = {'Left': 'ArrowLeft', 'Right': 'ArrowRight', 'Up': 'ArrowUp', 'Down': 'ArrowDown'}
        return {**inputs, 'action': 'hotkey', 'keys': [arrows.get(key, key) for key in given['keys']]}

    @staticmethod
    def _placed(order: str, conversation_id: str = '') -> dict[str, Any] | None:
        """«ve a Chrome», «pon Word a la izquierda», «pasa Spotify al otro monitor»: orders about one open program."""
        from backend.actions.fast_path import resolve_fast_path
        from backend.workspaces import auto_window
        if (match := _PLACE.fullmatch(order)) and (windows := auto_window.app_windows(match[1])):
            wanted = f'mueve la ventana a la {match[2]}' if match[2] else 'mueve la ventana a la otra pantalla' if match[3] else 'maximiza la ventana'
            observed = simplicity._observed_window(windows[0])
            placed = observed and resolve_fast_path(wanted, 'voice', observed_window=observed)
            return placed and {**placed, 'target_window': simplicity._window_identity_payload(windows[0])}
        if match := _TO_FRONT.fullmatch(order):
            # «ponlo al frente»: the one he was just talking about.
            there = LiveActionRuntime._window(conversation_id) if match[1] and not match[2] else None
            windows = [there] if there else auto_window.app_windows(match[2] or '')
        else:
            windows = auto_window.app_windows(match[1]) if (match := _GO_TO.fullmatch(order)) else []
        if windows:
            return {'match': 'exact', 'command_id': 'axx.desktop.window.focus', 'inputs': simplicity._window_command_inputs(windows[0]),
                    'target_window': simplicity._window_identity_payload(windows[0])}
        return None

    @staticmethod
    def _window(conversation_id: str) -> dict[str, Any] | None:
        """The window the owner is using, or the last one AXX worked on."""
        from backend.workspaces import auto_window
        picked = auto_window.resolve_window('', conversation_id=conversation_id, last=auto_window.last_target(conversation_id))
        return picked.get('window') if picked.get('status') == 'FOUND' else None

    @staticmethod
    def _find(window: dict[str, Any] | None, names: Any = (), **options: Any) -> dict[str, Any] | None:
        from backend.actions import windows_automation as uia
        if not window:
            return None
        for attempt in range(3):
            try:
                found = uia.find_named(int(window['window_id']), int(window['pid']), names, **options)
            except (OSError, ValueError):
                return None
            # Chromium builds its tree only after somebody asks for it.
            if found['controls'] or found.get('searched', 99) > 8 or attempt == 2:
                return found
            time.sleep(.5)
        return None

    @staticmethod
    def _named(found: dict[str, Any], name: str, kind: str, *, exact: bool = True) -> tuple[dict[str, Any] | None, str]:
        """The one control whose name is what the owner said, or why not; never a guess between two."""
        from backend.actions.smart_pointing import resolve_semantic_target
        starts = re.compile(rf'{re.escape(plain(name).strip())}(?!\w)')
        label = lambda text: re.sub(r'\s+', ' ', plain(text)).strip()
        rows = found['controls']
        target = resolve_semantic_target({**found, 'controls': (exact and [row for row in rows if starts.match(label(row['name']))]) or rows}, name)
        if target['status'] != 'found':
            return None, (f'Veo varios que dicen «{name}». Dime cuál.' if target['status'] == 'ambiguous'
                          else f'No veo {kind} que diga «{name}» en esa ventana.')
        # The screen decides what a button does, not the word he used: «confirmar» may be «Confirmar pago».
        if exact and money_word(label(target['label'])):
            return None, f'Ese botón dice «{target["label"]}»; ese lo pulsas tú.'
        if exact and not starts.match(label(target['label'])):
            return None, f'No veo {kind} que diga «{name}»; el más parecido dice «{target["label"]}».'
        return next(row for row in rows if row['control_id'] == target['control_id']), ''

    @staticmethod
    def _words(row: dict[str, Any], keys: tuple[str, ...] = ('name', 'automation_id', 'class_name')) -> str:
        """Everything a control calls itself, with «login_password» and «cardNumber» read as words."""
        text = ' '.join(str(row.get(key) or '') for key in keys)
        return plain(re.sub(r'(?<=[a-z])(?=[A-Z])|[_-]', ' ', text))

    @staticmethod
    def _bound(found: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        obs = found['observation']
        return {'window_id': int(obs['window_id']), 'pid': int(obs['pid']), 'observation_id': str(obs['observation_id']), 'control_id': row['control_id']}

    def _click(self, semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """Press, or only point at, one visible control: the one that carries the name the owner said, or one exact row of the last look()."""
        from backend.actions.smart_pointing import _center_from_bounds, _query_variants
        points = semantic.get('action') == 'point_name'
        stop = {'command_id': 'axx.desktop.pointer.move' if points else 'axx.desktop.input', 'inputs': {}, 'needs_observation': True}
        control_id, listed, window = semantic.get('control_id'), None, None
        if control_id:
            looked = self._looked.get(conversation_id) or {}
            listed, window = (looked.get('controls') or {}).get(control_id), looked.get('window')
            if not listed or listed[0] != semantic.get('name'):
                return {**stop, 'error': 'Ese control no está en lo último que miré; hay que mirar la ventana otra vez.'}
        name = listed[0] if listed else semantic['target']
        window = window or self._window(conversation_id)
        drawn = bool(listed) and listed[1] == 'texto'
        also = None if listed else semantic.get('also')
        found = self._drawn_words(window)[0] if drawn else self._find(window, _query_variants(name) + ([also] if also else []), limit=80 if listed else 20)
        if not found:
            return {**stop, 'error': 'No pude mirar los botones de esa ventana.'}
        if listed:
            row = next((row for row in found['controls'] if row['control_id'] == control_id and (row['name'], row['control_type']) == listed
                        and row.get('enabled') is not False and not row.get('offscreen')), None)
            error = 'Ese control ya no está igual; hay que mirar la ventana otra vez.'
            words = self._words(row, ('name', 'automation_id')) if row else ''
            if not points and (money_word(words) or SECRET.search(words)):
                row, error = None, f'Ese control dice «{(row["name"].strip() or row["automation_id"])[:60]}»; ese lo pulsas tú.'
        elif semantic.get('tab'):
            row, error = self._named({**found, 'controls': [row for row in found['controls'] if row['control_type'] == 'ControlType.TabItem']}, name, 'una pestaña', exact=False)
        else:
            row, error = self._named(found, name, 'un botón')
            if also and not row:
                row = self._named(found, also, 'un botón')[0]
            if row and semantic.get('guess') and plain(row['name']).strip() not in (name, also):
                row, error = None, f'No veo un botón que diga «{name}».'
        point = row and _center_from_bounds(row.get('bounds'))
        if not point:
            # Nothing carries that name: whoever can look at the window may still know which one he means.
            return {**stop, 'error': error or 'Ese control no se ve en la ventana.', 'unseen': not listed and error.startswith('No veo ')}
        label = row['name'][:60] if row['name'].strip() else nameless(row['control_type'].removeprefix('ControlType.'), place(row['bounds'], found['observation'].get('window_bounds')))
        at = {'x': int(point['x']), 'y': int(point['y'])}
        if points:
            return {**stop, 'needs_observation': False, 'target_window': simplicity._window_identity_payload(window), 'label': label,
                    'speech': f'Es aquí: {label}.', 'question': f'¿Te señalo {label}?', 'inputs': at}
        inputs = {**self._bound(found, row), 'action': 'click', **at}
        if drawn:
            del inputs['control_id']  # Drawn words are no control of Windows: only their place can be clicked.
        return {'command_id': 'axx.desktop.input', 'target_window': simplicity._window_identity_payload(window), 'label': label, 'inputs': inputs}

    @staticmethod
    def _drawn_words(window: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """Words a program draws instead of having controls (games, canvas), read by this PC's own OCR; the picture never leaves it. Or why not."""
        from backend.actions import native_capture, windows_automation as uia
        from backend.actions.artifact_verification import run_inspector
        try:
            seen = native_capture.capture_window_fast(int(window['window_id']), int(window['pid']), str(uia.process_started(int(window['pid']))))
            with tempfile.TemporaryDirectory() as folder:
                picture = Path(folder) / 'window.jpg'
                picture.write_bytes(base64.b64decode(seen['jpeg']))
                lines = run_inspector('ocr', str(picture.resolve()))['lines']
            observed = simplicity._observed_window(window)
        except (OSError, RuntimeError, ValueError):
            return None, 'esa ventana casi no tiene controles, y el lector de letras de esta PC no está disponible o no pudo leerla.'
        finally:
            native_capture.release_thread_cache()
        if not observed or observed['observation'].get('window_bounds') != seen['window_bounds']:
            return None, 'esa ventana se movió mientras la leía.'
        if any(SECRET.search(plain(line['text'])) for line in lines):
            # A drawn password has no box of its own to hide: none of those words is passed on.
            return None, 'esa ventana muestra datos privados; no leí sus letras.'
        bounds, rows, times = seen['window_bounds'], [], {}
        wide, high = bounds['width'] / seen['width'], bounds['height'] / seen['height']
        for line in lines:
            name = ' '.join(line['text'].split())[:200]
            if not name or line['recognizer_score'] < .6:
                continue
            times[name] = times.get(name, 0) + 1
            xs, ys = zip(*line['box'])
            rows.append({'control_id': f'texto-{times[name]}-{name}', 'name': name, 'control_type': 'texto', 'enabled': True, 'bounds': {
                'x': round(bounds['x'] + min(xs) * wide), 'y': round(bounds['y'] + min(ys) * high),
                'width': round((max(xs) - min(xs)) * wide), 'height': round((max(ys) - min(ys)) * high)}})
        return {'controls': rows, 'observation': observed['observation']}, ''

    def _check(self, semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """«marca la casilla X»: reads how it is now and only changes what is not already right."""
        from backend.actions.smart_pointing import _query_variants
        name, wanted = semantic['target'], semantic['on'] is True
        stop = {'command_id': 'axx.desktop.state', 'inputs': {}, 'needs_observation': True}
        window = self._window(conversation_id)
        found = self._find(window, _query_variants(name))
        if not found:
            return {**stop, 'error': 'No pude mirar las casillas de esa ventana.'}
        rows = [row for row in found['controls'] if 'Toggle' in (row.get('state') or {}) or row['control_type'] == 'ControlType.RadioButton' and 'SelectionItem' in (row.get('state') or {})]
        row, error = self._named({**found, 'controls': rows}, name, 'una casilla')
        if not row:
            return {**stop, 'error': error}
        pattern = 'Toggle' if 'Toggle' in row['state'] else 'SelectionItem'
        label, now = row['name'][:60], row['state'][pattern]
        if now in (('On', True) if wanted else ('Off', False)):
            return {**stop, 'error': f'«{label}» ya está {"activado" if wanted else "desactivado"}; no toqué nada.'}
        if pattern == 'SelectionItem' and not wanted:
            return {**stop, 'error': f'«{label}» se quita eligiendo otra opción. Dime cuál.'}
        return {'command_id': 'axx.desktop.state', 'target_window': simplicity._window_identity_payload(window), 'label': label,
                'speech': f'{"Activé" if wanted else "Desactivé"} «{label}».', 'question': f'¿{"Activo" if wanted else "Desactivo"} «{label}»?',
                'inputs': {**self._bound(found, row), 'pattern': pattern, 'state': {'value': wanted}}}

    def _place_to_write(self, semantic: dict[str, Any], conversation_id: str) -> dict[str, Any]:
        """«escribe X en Y»: Y is an open program or a box of this window; if it is neither, those words were part of the text."""
        from backend.actions.command_language import target_name
        from backend.actions.desktop import SITES, known_names
        from backend.actions.windows_apps import listed
        from backend.workspaces import auto_window
        given, place, field = semantic['inputs'], semantic['place'], semantic.get('field')
        text, window = given.get('text'), None
        known = lambda name: TERMINAL.fullmatch(name) or name in known_names() or listed(name, plain) or simplicity._names_known_app(name)
        if field and SECRET.search(field):
            return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True, 'error': 'Ese campo lo llenas tú.'}
        if field is not None:
            here = self._window(conversation_id)
            boxes = self._boxes(self._find(here, editable=True), field)
            window = here if boxes else None
        elif semantic.get('place_first'):
            # «escribe en Word la lista de hoy»: the longest beginning that names a program is the place.
            words = place.split()
            for size in range(min(3, len(words) - 1), 0, -1):
                name = ' '.join(words[:size]).strip(' ,:')
                if not TERMINAL.search(plain(name)) and (found := auto_window.app_windows(name)):
                    window, place, text = found[0], name, ' '.join(words[size:])
                    break
            if window is not None and re.match(r'(?:del?|al?)\s', plain(text)):
                # «escribe en el WhatsApp de Pedro que ya llegué»: a chat inside it, which first has to be found.
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            if window is None or WRITE_FOR_ME.match(plain(text)):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
        elif not TERMINAL.search(place) and (found := auto_window.app_windows(place)):
            window = found[0]
        if window is None:
            # «escribe hola en ChatGPT»: with no program of that name, its page in the browser.
            if field is None and (window := self._site_window(place)):
                semantic = {**semantic, 'place': place}
            elif field is None and target_name(plain(place), 'voice') in SITES:
                return {'command_id': None, 'inputs': {}, 'unmatched': True}  # not open yet: the task opens it and then writes
            elif field is None and known(place):
                return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True,
                        'error': f'No veo ninguna ventana de {place} abierta donde pueda escribir.'}
        if window is None:
            words = place.split()
            # «en WhatsApp y mándaselo a Pedro», «en Word y abre Chrome»: more than a place, and not something to type either.
            if given.get('send') or not semantic.get('whole') or field is None and any(
                    known(name) or auto_window.app_windows(name) for name in (' '.join(words[:size]) for size in range(1, min(4, len(words))))):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            if SECRET.search(place):
                return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True, 'error': 'Ese campo lo llenas tú.'}
            return self._input({'action': 'type_text', 'inputs': {'text': semantic['whole']}}, conversation_id) | {'speech': 'Escrito.', 'question': '¿Lo escribo?'}
        observed = simplicity._observed_window(window)
        if not observed:
            return {'command_id': 'axx.desktop.input', 'inputs': {}, 'needs_observation': True, 'error': f'No pude mirar la ventana de {place}.'}
        obs, where = observed['observation'], 'ese cuadro' if field is not None else place[:1].upper() + place[1:]
        return {'command_id': 'axx.desktop.input', 'target_window': simplicity._window_identity_payload(window),
                'speech': f'Lo {"pegué" if text is None else "escribí"} en {where}.',
                'question': f'¿Lo {"pego" if text is None else "escribo"} en {where}{" y lo envío" if given["send"] else ""}?',
                # The box is chosen once that window is in front, where its cursor can be seen.
                'inputs': {'window_id': int(obs['window_id']), 'pid': int(obs['pid']), 'observation_id': str(obs['observation_id']), 'send': given['send'],
                           **({'action': 'paste_into'} if text is None else {'action': 'type_into', 'text': text})}}

    def _site_window(self, place: str) -> dict[str, Any] | None:
        """The browser window whose front tab is that site: told by its address, since a chat's title is the chat's name."""
        from backend.actions.command_language import target_name
        from backend.actions.desktop import SITES
        from backend.actions.windows_system import _BROWSER_PROCESS_NAMES
        from backend.workspaces import auto_window
        site = urlsplit(SITES.get(target_name(plain(place), 'voice'), '')).netloc.removeprefix('www.')
        for window in auto_window.list_candidates() if site else ():
            if str(window.get('process_name') or '').casefold() not in _BROWSER_PROCESS_NAMES:
                continue
            for row in (self._find(window, editable=True, values=True) or {}).get('controls', []):
                address = str(row.get('value') or '').strip()
                if _SEARCH_BOX.search(self._words(row)) and not re.search(r'\s', address) \
                        and urlsplit(address if '://' in address else '//' + address).netloc.removeprefix('www.') == site:
                    return window
        return None

    @staticmethod
    def _boxes(found: dict[str, Any] | None, field: str = '') -> list[dict[str, Any]]:
        """Boxes a person could write in, best first; never a password, a card number or a terminal."""
        words = LiveActionRuntime._words
        rows = [row for row in (found or {}).get('controls', []) if row.get('enabled') is not False and not row.get('offscreen') and row.get('read_only') is False
                and row['control_type'] in ('ControlType.Edit', 'ControlType.Document', 'ControlType.ComboBox') and not SECRET.search(words(row)) and not TERMINAL.search(words(row)) and not _ADDRESS_BAR.search(words(row))]
        if field:
            return [row for row in rows if re.search(rf'\b{re.escape(field)}\b', words(row))]
        for choose in (lambda row: row.get('focused'), lambda row: _MESSAGE_BOX.search(words(row)) and not _SEARCH_BOX.search(words(row)),
                       lambda row: row['control_type'] != 'ControlType.ComboBox' and not _SEARCH_BOX.search(words(row)), lambda row: True):
            if best := [row for row in rows if choose(row)]:
                return best
        return []

    def _box_fields(self, window: dict[str, Any], semantic: dict[str, Any]) -> dict[str, Any]:
        until = time.monotonic() + 4
        while True:  # a page opened a moment ago shows its box a little later
            found = self._find(window, editable=True)
            boxes = self._boxes(found, semantic.get('field') or '')
            if boxes or time.monotonic() > until:
                break
            time.sleep(.3)
        if len(boxes) != 1 or found.get('truncated') and not boxes[0].get('focused'):
            raise ValueError('Veo varios cuadros de texto ahí. Pon el cursor en el que quieres y dímelo otra vez.' if boxes
                             else 'No veo un cuadro de texto donde pueda escribir en esa ventana.')
        return {**{key: value for key, value in semantic['inputs'].items() if key in ('action', 'text', 'send')}, **self._bound(found, boxes[0])}

    @staticmethod
    def _readable(texts: list[str]) -> list[str]:
        """Static words of a page without what must not leave this PC: a label and its value are separate texts, so one secret hides them all."""
        everything = [plain(text) for text in texts]
        if any(SECRET.search(text) for text in everything):
            return []
        if any(_NUMBERED.search(text) for text in everything):
            texts = [re.sub(r'\d(?:[\s-]?\d){3,}', '…', text) for text in texts]
        return [re.sub(r'(?=\S*\d)(?=\S*[A-Za-z])[\w-]{20,}', '…', text)[:160] for text in texts][:40]

    def look(self, conversation_id: str) -> dict[str, Any]:
        """What the owner has in front, for reading only: up to 80 usable controls, and the open windows."""
        from backend.actions.smart_pointing import _GENERIC_SKIP_NAMES
        from backend.workspaces import auto_window
        windows = [{'title': str(row.get('title') or '')[:200], 'program': row.get('process_name') or ''} for row in auto_window.list_candidates()[:20]]
        window = self._window(conversation_id)
        found = self._find(window, values=True, limit=80)
        rows, note = found['controls'][:80] if found else [], ''
        words = ' '.join([str(window.get('title')), str(window.get('process_name')), *map(self._words, rows)]) if window else ''
        usable = [row for row in rows if row.get('enabled') is not False and self._words(row, ('name', 'automation_id')).strip() and plain(row['name']) not in _GENERIC_SKIP_NAMES]
        if window and len(usable) < 2 and not SECRET.search(plain(words)) and not TERMINAL.search(plain(words)):
            drawn, note = self._drawn_words(window)
            found, rows = found or drawn, (rows + (drawn['controls'] if drawn else []))[:80]
        around = found and found['observation'].get('window_bounds')
        self._looked[conversation_id] = {'window': window, 'controls': {row['control_id']: (row['name'], row['control_type']) for row in rows}}
        while len(self._looked) > 16:
            del self._looked[next(iter(self._looked))]
        focused = next((row for row in rows if row.get('focused')), None)
        texts = [] if TERMINAL.search(plain(words)) else self._readable([str(text) for text in (found or {}).get('texts') or []])
        return {'focus': f"«{focused['name'][:60]}»" if focused and focused['name'].strip() else '', 'texts': texts,
                'window': {'title': str(window.get('title') or '')[:200], 'program': window.get('process_name') or '',
                           'window_id': window['window_id'], 'pid': window['pid']} if window else {},
                'controls': [{'n': number, 'control_id': row['control_id'], 'type': row['control_type'].removeprefix('ControlType.'), 'name': row['name'],
                              'automation_id': row.get('automation_id') or '', 'place': place(row.get('bounds'), around),
                              'value': '' if SECRET.search(self._words(row)) else row.get('value') or '',
                              'state': ', '.join(_STATES[key][value] for key, value in (row.get('state') or {}).items() if value in _STATES.get(key, {})),
                              'enabled': row.get('enabled') is not False} for number, row in enumerate(rows, 1)],
                'windows': windows, 'truncated': found is None or bool(found.get('truncated')), 'note': note}

    def start_act(self, act: str, work: str) -> dict[str, Any] | None:
        """The same mission the chat's axx_autopilot_mission creates. None when that Act is not working today: then nobody was asked anything."""
        from backend.connect.chat_tools import start_mission
        from backend.workspaces.spaces import ACTS
        runtime = self._runtime()
        pilot = getattr(runtime, 'autopilot', None)
        if pilot is None:
            return None
        # Only an Act whose name the team picker knows ends up in the mission's team.
        name = act and next((row['name'] for row in runtime.registry.list_profiles(include_disabled=False)
                             if name_sound(row['name']) == name_sound(act) and row['name'].upper() in ACTS and not row.get('draining')), None)
        if name is None:
            return None
        mission_id = 'mission-' + uuid.uuid4().hex[:12]
        start_mission(pilot, mission_id, f'{name}: {work}' if name else work, work)
        return {'act': name, 'state': lambda: pilot.get_mission(mission_id)['state']}

    def _close(self, name: str, conversation_id: str) -> dict[str, Any]:
        """Close only a window whose own program carries the name the owner said."""
        from backend.workspaces import auto_window
        windows = auto_window.app_windows(name)
        label = simplicity._FRIENDLY_APPS.get(name) or (APPS[name][0] if name in APPS else name)
        if len(windows) == 1:
            return {'command_id': 'axx.desktop.window.close',
                    'inputs': simplicity._window_command_inputs(windows[0], expected_title=True),
                    'target_window': simplicity._window_identity_payload(windows[0])}
        if windows:
            simplicity._store_clarification(conversation_id, {'kind': 'close', 'text': f'cierra {name}', 'candidates': [
                {'window_id': w['window_id'], 'pid': w['pid'], 'title': w['title'],
                 'app': w.get('app_key') or w.get('process_name')} for w in windows[:6]]})
        return {'command_id': 'axx.desktop.window.close', 'inputs': {}, 'needs_observation': True,
                'candidates': [simplicity._window_identity_payload(w) for w in windows[:6]],
                'error': f'Tienes {len(windows)} ventanas de {label}. ¿La primera, la segunda…? Dime cuál cierro.' if windows
                else f'No veo ninguna ventana de {label} abierta.'}

    def resolve(self, snapshot: dict[str, Any], semantic: dict[str, Any], text: str) -> dict[str, Any]:
        """Resolve a REFLEX semantic into a typed existing command without side effects."""
        commands = self.commands
        conversation_id = str(snapshot.get('conversation_id') or '')
        action = semantic.get('action')
        command_id = semantic.get('command_id')
        inputs = copy.deepcopy(semantic.get('inputs') or {})
        if commands is None or not hasattr(commands, 'commands'):
            return {'command_id': command_id, 'inputs': inputs, 'resolved': None}
        known = getattr(commands, 'commands', {})
        result: dict[str, Any] | None = None
        # Prefer the existing natural resolver and its window/observation bindings.
        direct = action in ('hotkey', 'back', 'type_text', 'scroll', 'click_name', 'point_name', 'set_check', 'type_into')
        if action == 'order' and _IN_WINDOW.fullmatch(plain(semantic['order']).strip(' .!¡')):
            return {'command_id': None, 'inputs': {}, 'unmatched': True}
        if action == 'open_app' and OWN_SECTIONS.fullmatch(re.sub(r'^\w+\s+', '', plain(text).strip(' .!'))):
            return {'command_id': None, 'inputs': {}, 'unmatched': True}
        try:
            resolved = None if direct else simplicity.resolve_local(commands, text, 'voice', conversation_id)
            if action == 'order' and (placed := self._placed(semantic['order'], conversation_id)):
                resolved = placed
            if action == 'order' and (not resolved or resolved.get('match') != 'exact') and semantic['order'] != text:
                resolved = simplicity.resolve_local(commands, semantic['order'], 'voice', conversation_id) or resolved
        except Exception as exc:
            resolved = None
            resolve_error = str(exc)[:240]
        else:
            resolve_error = None
        if isinstance(resolved, dict) and resolved.get('match') == 'exact' and resolved.get('command_id') in known:
            result = resolved
        if result is None and action == 'order' and (found := re.fullmatch(r'(?:busca|buscar|buscame|búscame|googlea)\s+(?:en\s+(youtube|google|internet)\s+)?(.+)', text.strip(' .'), re.I)) and _ASKS.search(found[2]):
            # «busca cómo abrir y cerrar un PDF»: one question to look for, not two orders.
            result = {'command_id': 'axx.desktop.search', 'inputs': {'engine': 'youtube' if plain(found[1] or '') == 'youtube' else 'google', 'query': found[2][:500]}}
        if action == 'order':
            if result is None or result['command_id'] not in ORDER_COMMANDS and not (
                    result['command_id'] == 'axx.desktop.input' and result['inputs'].get('action') == 'scroll'):
                message = (resolved or {}).get('message') if result is None else None
                return {'command_id': None, 'inputs': {}, 'unmatched': not message,
                        'error': message or resolve_error or 'No es una orden que pueda hacer yo solo.'}
        elif direct:
            if {'set_check': 'axx.desktop.state', 'point_name': 'axx.desktop.pointer.move'}.get(action, 'axx.desktop.input') not in known:
                return {'command_id': None, 'inputs': {}, 'error': 'El control del teclado y el ratón no está disponible.'}
            result = {'click_name': self._click, 'point_name': self._click, 'set_check': self._check, 'type_into': self._place_to_write}.get(action, self._input)(semantic, conversation_id)
            if result.get('needs_observation') or result.get('unmatched'):
                return result
        if result is None and action == 'open_app':
            application = str(inputs.get('application') or '').strip()
            app_key = application.casefold()
            # Variants such as "Abri la calculadora." reach here when the chat
            # resolver did not match verbatim; retry through the same deterministic
            # resolver with a canonical imperative, then use the desktop commands
            # (never axx.app.open, which depends on the remote MCP bridge).
            try:
                picked = simplicity.resolve_local(commands, f'Abre {application}', 'voice', conversation_id)
            except Exception:
                picked = None
            if isinstance(picked, dict) and picked.get('match') == 'exact' and picked.get('command_id') in known:
                result = picked
            elif app_key in APPS and 'axx.desktop.open_app' in known:
                result = {'command_id': 'axx.desktop.open_app', 'inputs': {'app': app_key}}
            elif semantic.get('maybe_talk') and not (picked or {}).get('message'):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            else:
                resolved = picked or resolved
                resolve_error = (resolved or {}).get('message') or f'No encontré {application} instalado en esta PC.'
        elif result is None and action == 'close_app' and str(inputs.get('application') or '').strip():
            result = self._close(str(inputs['application']).strip(), conversation_id)
            if semantic.get('maybe_talk') and result.get('needs_observation') and not result['candidates'] and not simplicity._names_known_app(inputs['application']):
                return {'command_id': None, 'inputs': {}, 'unmatched': True}
            if result.get('needs_observation'):
                return result
        elif result is None and action in ('close_active', 'close_app'):
            target_app = str(inputs.get('application') or '').strip()
            from backend.workspaces import auto_window
            # Close requires a concrete observed window identity (window_id + pid);
            # never send an application-only axx.app.close that cannot be admitted.
            picked = auto_window.resolve_window(text, conversation_id=conversation_id,
                                                last=auto_window.last_target(conversation_id))
            if picked.get('status') != 'FOUND' and target_app:
                picked = auto_window.resolve_window(target_app, conversation_id=conversation_id,
                                                    last=auto_window.last_target(conversation_id))
            if picked.get('status') == 'FOUND':
                window = picked.get('window') or {}
                candidate = {'command_id': 'axx.desktop.window.close',
                             'inputs': simplicity._window_command_inputs(window, expected_title=True),
                             'target_window': simplicity._window_identity_payload(window)}
            elif picked.get('status') == 'AMBIGUOUS':
                return {'command_id': 'axx.desktop.window.close', 'inputs': {},
                        'needs_observation': True,
                        'candidates': [simplicity._window_identity_payload(c) for c in (picked.get('candidates') or [])[:6]],
                        'error': 'Hay varias ventanas equivalentes; elige una.'}
            else:
                return {'command_id': 'axx.desktop.window.close', 'inputs': {},
                        'needs_observation': True,
                        'error': 'No hay una ventana observada que coincida; enfoca o abre la aplicación antes de cerrarla.'}
            if candidate['command_id'] in known:
                result = candidate
        elif result is None and action == 'switch_window':
            window = semantic.get('window') if isinstance(semantic.get('window'), dict) else None
            if window is None:
                from backend.workspaces import auto_window
                # Windows lists windows front to back: the second one is where the owner was before.
                window = next(iter(auto_window.list_candidates()[1:]), None)
            if window and window.get('window_id') and window.get('pid') and 'axx.desktop.window.focus' in known:
                result = {'command_id': 'axx.desktop.window.focus',
                          'inputs': simplicity._window_command_inputs(window),
                          'target_window': simplicity._window_identity_payload(window)}
            else:
                return {'command_id': 'axx.desktop.window.focus', 'inputs': {},
                        'needs_observation': True, 'error': 'No hay otra ventana observada disponible.'}
        elif result is None and action in ('point', 'click_point'):
            point = semantic.get('point')
            if action == 'point' and isinstance(point, dict) and type(point.get('x')) is int and type(point.get('y')) is int \
                    and 'axx.desktop.pointer.move' in known:
                result = {'command_id': 'axx.desktop.pointer.move',
                          'inputs': {'x': point['x'], 'y': point['y']}}
            else:
                return {'command_id': command_id or 'axx.desktop.input', 'inputs': {},
                        'needs_observation': True,
                        'error': 'Necesito un punto o control observado con identidad verificada.'}
        if result is None:
            message = resolve_error or 'No encontré una acción tipada verificable para esa orden.'
            return {'command_id': command_id, 'inputs': inputs, 'error': message,
                    'resolved': resolved if isinstance(resolved, dict) else None}
        command = known.get(result.get('command_id'), {})
        result = {
            **result,
            'command_id': result['command_id'],
            'inputs': dict(result.get('inputs') or {}),
            'target_window': result.get('target_window'),
            'resolved': {'matched': True, 'command_id': result['command_id'],
                         'risk': command.get('risk'), 'title': command.get('title'), 'label': result.get('label'),
                         'speech': result.get('speech'), 'question': result.get('question')},
        }
        return result

    def execute(self, snapshot: dict[str, Any], action: dict[str, Any], text: str,
                plan: dict[str, Any]) -> dict[str, Any]:
        """Prepare and execute through CommandService; return its verified receipt."""
        commands = self.commands
        runtime = self._runtime()
        conversation_id = str(snapshot.get('conversation_id') or '')
        command_id = plan.get('command_id')
        known = getattr(commands, 'commands', {})
        binding = plan.get('resolved')
        if (not isinstance(binding, dict) or binding.get('matched') is not True
                or binding.get('command_id') != command_id or command_id not in known
                or not plan.get('operation_id') or not snapshot.get('live_session_id')
                or (plan.get('authorization') or {}).get('decision') != 'ALLOW'):
            return {'state': 'blocked', 'error': {'code': 'LIVE_BINDING_REQUIRED',
                                                 'message': 'Falta la acción autorizada de esta sesión.'}}
        resolved = {'command_id': command_id, 'inputs': dict(plan.get('inputs') or {}),
                    'pointing': copy.deepcopy(plan.get('pointing')),
                    'observation': copy.deepcopy(plan.get('observation')),
                    'overlay_annotation': copy.deepcopy(plan.get('overlay_annotation')),
                    'target_window': plan.get('target_window'),
                    'parameters': known[command_id].get('parameters', {})}
        if runtime is None:
            return {'state': 'failed', 'error': {'code': 'NO_RUNTIME',
                                                 'message': 'El runtime de permisos no está disponible.'}}
        chat = self._chat(conversation_id)
        window = plan.get('target_window')
        doing = 'type_text' if resolved['inputs'].get('action') == 'type_text' else action.get('action')
        if command_id in ('axx.desktop.input', 'axx.desktop.state', 'axx.desktop.pointer.move') and window and doing in (
                'hotkey', 'back', 'type_text', 'scroll', 'click_name', 'point_name', 'set_check', 'type_into'):
            # Pressing LIVE leaves AXX in front: bring the owner's window back before any key, and look again.
            observed = simplicity._observed_window(window)
            moved = observed and observed['observation'].get('foreground_window_id') not in (None, window['window_id'])
            if moved:
                front = simplicity.execute_local_command(
                    commands, runtime, conversation_id=conversation_id, chat=chat, source='voice',
                    resolved={'command_id': 'axx.desktop.window.focus', 'inputs': simplicity._window_command_inputs(window),
                              'target_window': window},
                    operation_id=plan['operation_id'] + '-focus', live_session_id=snapshot['live_session_id'],
                    expected_generation=plan['authorization'].get('permission_generation'))
                if not simplicity.verified_command_receipt(front.get('receipt')):
                    return {'state': 'failed', 'error': {'code': 'FOCUS_FAILED',
                                                         'message': 'No pude traer esa ventana al frente; no envié nada.'}}
                observed = simplicity._observed_window(window)
            if not observed:
                return {'state': 'failed', 'error': {'code': 'WINDOW_GONE', 'message': 'Esa ventana ya no está abierta.'}}
            if doing == 'type_into':
                try:
                    resolved['inputs'] = self._box_fields(window, {**action, 'inputs': resolved['inputs']})
                except ValueError as exc:
                    return {'state': 'failed', 'error': {'code': 'NO_TEXT_BOX', 'message': str(exc)}}
            elif doing not in ('click_name', 'point_name', 'set_check'):
                resolved['inputs'] = self._input_fields({**action, 'action': doing}, observed['observation'])
            elif moved:
                again = (self._check if doing == 'set_check' else self._click)(action, conversation_id)
                if again.get('label') != binding.get('label') or (again.get('target_window') or {}).get('window_id') != window['window_id']:
                    return {'state': 'failed', 'error': {'code': 'CONTROL_CHANGED', 'message': again.get('error') or 'La ventana cambió al traerla al frente; no toqué nada.'}}
                resolved['inputs'] = again['inputs']
        outcome = simplicity.execute_local_command(commands, runtime, conversation_id=conversation_id,
                                                   chat=chat, resolved=resolved, source='voice',
                                                   operation_id=plan['operation_id'],
                                                   live_session_id=snapshot['live_session_id'],
                                                   expected_generation=plan['authorization'].get('permission_generation'),
                                                   owner_spoken=plan.get('owner_order') is True,
                                                   owner_approved=plan.get('owner_said_yes') is True)
        waiting = outcome.get('receipt') if isinstance(outcome.get('receipt'), dict) else {}
        if waiting.get('state') == 'awaiting_approval' and known[command_id].get('risk') == 'local_state':
            # LIVE asks out loud and prepares it again on «sí»; left pending it would block the chat's next orders.
            commands.cancel(waiting['operation_id'])
            return {'state': 'awaiting_permission', 'needs_permission': True, 'approvable': True, 'command_id': command_id,
                    'question': owner_question(command_id, resolved['inputs']),
                    'inputs': resolved['inputs'], 'operation_id': waiting['operation_id']}
        if outcome.get('needs_permission') or (outcome.get('receipt') or {}).get('state') == 'awaiting_approval':
            return {'state': 'awaiting_permission', 'needs_permission': True,
                    'reason': outcome.get('reason') or outcome.get('content'),
                    'content': outcome.get('content'),
                    'command_id': resolved.get('command_id'), 'inputs': resolved.get('inputs'),
                    'operation_id': (outcome.get('receipt') or {}).get('operation_id') if isinstance(outcome.get('receipt'), dict) else None}
        receipt = outcome.get('receipt')
        if isinstance(receipt, dict):
            receipt = dict(receipt)
            receipt.setdefault('content', outcome.get('content'))
            extra = outcome.get('extra') if isinstance(outcome.get('extra'), dict) else None
            if extra:
                receipt['extra'] = extra
                if isinstance(extra.get('axx_pointing'), dict):
                    receipt['pointing'] = extra['axx_pointing']
            if receipt.get('operation_id'):
                receipt['live_operation_id'] = plan.get('operation_id')
            return receipt
        return {'state': 'failed', 'command_id': resolved.get('command_id'), 'inputs': resolved.get('inputs'),
                'error': {'code': 'NO_RECEIPT', 'message': outcome.get('error') or outcome.get('content') or 'Sin recibo del ejecutor.'}}

    def cancel(self, conversation_id: str, operation_id: str, reason: str = '') -> bool:
        commands = self.commands
        if commands is None:
            return False
        try:
            result = commands.cancel(operation_id)
            return isinstance(result, dict) and result.get('state') == 'cancelled'
        except Exception:
            return False
