"""Bounded input on the existing Windows owner, bound to a trusted observation.

SendInput delivery is not an application postcondition. Mutations retain an
unknown effect until another registered observation verifies their result.
"""
import ctypes as C
from ctypes import wintypes as W
import os
import re
import time
import unicodedata

from backend.mobile.control import checked_events
from . import windows_automation as windows

MAX_AGE = 15.0
MAX_TEXT = 4000
_FIELDS = {
    'move': {'x', 'y'}, 'click': {'x', 'y'}, 'double_click': {'x', 'y'},
    'right_click': {'x', 'y'}, 'drag': {'x', 'y', 'to_x', 'to_y'},
    'scroll': {'x', 'y', 'delta_x', 'delta_y'}, 'hotkey': {'keys'},
    'type_text': {'text'}, 'type_into': {'control_id', 'text', 'send'}, 'paste_into': {'control_id', 'send'},
}


def validate_action(inputs):
    if not isinstance(inputs, dict) or not isinstance(inputs.get('action'), str) or inputs['action'] not in _FIELDS:
        raise ValueError('Acción de entrada desconocida')
    action = inputs['action']
    fields = _FIELDS[action] | ({'control_id'} & set(inputs) if action == 'click' else set())
    if set(inputs) != {'observation_id', 'window_id', 'pid', 'action'} | fields:
        raise ValueError('La acción requiere sólo sus argumentos tipados y una observación')
    if not isinstance(inputs['observation_id'], str) or not 1 <= len(inputs['observation_id']) <= 80:
        raise ValueError('Observación requerida')
    for name in ('window_id', 'pid'):
        windows._positive_int(inputs[name], name)
    for name in _FIELDS[action] & {'x', 'y', 'to_x', 'to_y'}:
        if type(inputs[name]) is not int or abs(inputs[name]) > 1000000:
            raise ValueError('Coordenada física inválida')
    if action == 'scroll':
        checked_events([{'type': 'scroll', 'x': inputs['delta_x'], 'y': inputs['delta_y']}])
        if not inputs['delta_x'] and not inputs['delta_y']:
            raise ValueError('El desplazamiento no puede estar vacío')
    if action == 'type_text':
        checked_events([{'type': 'text', 'text': inputs['text']}])
    if action == 'type_into' and (not isinstance(inputs['text'], str) or not 1 <= len(inputs['text']) <= MAX_TEXT
                                  or any(unicodedata.category(c) in ('Cc', 'Cs') for c in inputs['text'])):
        raise ValueError('Texto vacío, demasiado largo o con caracteres de control')
    if 'send' in fields and type(inputs['send']) is not bool:
        raise ValueError('Indica si se envía o no')
    if action == 'hotkey':
        keys = inputs['keys']
        if not isinstance(keys, list) or not 1 <= len(keys) <= 4 or any(not isinstance(k, str) for k in keys) or len(set(keys)) != len(keys):
            raise ValueError('Combinación de teclas inválida')
        modifiers = {'Control', 'Alt', 'Shift'}
        if any(k not in modifiers for k in keys[:-1]) or keys[-1] in modifiers or 'Meta' in keys:
            raise ValueError('Usa modificadores y una tecla de aplicación; no atajos del sistema')
        if 'Alt' in keys and keys[-1] in ('Tab', 'Escape') or {'Control', 'Alt', 'Delete'} <= set(keys):
            raise ValueError('El atajo cambia de escritorio o destino')
        checked_events([{'type': 'key', 'key': k, 'down': True} for k in keys])


def _inside(point, bounds):
    x, y = point
    return bounds['x'] <= x < bounds['x'] + bounds['width'] and bounds['y'] <= y < bounds['y'] + bounds['height']


def _bind(dll, name, args, result):
    fn = getattr(dll, name); fn.argtypes = args; fn.restype = result
    return fn


def _interactive_session(user, kernel, pid):
    query_session = _bind(kernel, 'ProcessIdToSessionId', [W.DWORD, C.POINTER(W.DWORD)], W.BOOL)
    own, target = W.DWORD(), W.DWORD()
    if not query_session(os.getpid(), C.byref(own)) or not query_session(pid, C.byref(target)) or not own.value or own.value != target.value:
        raise ValueError('La sesión interactiva del destino no está disponible')
    wts = C.WinDLL('wtsapi32', use_last_error=True)
    query = _bind(wts, 'WTSQuerySessionInformationW', [W.HANDLE, W.DWORD, C.c_int, C.POINTER(C.c_void_p), C.POINTER(W.DWORD)], W.BOOL)
    free = _bind(wts, 'WTSFreeMemory', [C.c_void_p], None)
    data, size = C.c_void_p(), W.DWORD()
    if not query(None, own.value, 8, C.byref(data), C.byref(size)):
        raise ValueError('No se pudo verificar que la sesión esté conectada')
    try:
        if size.value < C.sizeof(C.c_int) or C.cast(data, C.POINTER(C.c_int)).contents.value != 0:
            raise ValueError('La sesión está desconectada o bloqueada')
    finally:
        free(data)
    desktop = _bind(user, 'OpenInputDesktop', [W.DWORD, W.BOOL, W.DWORD], W.HANDLE)(0, False, 1)
    if not desktop:
        raise ValueError('El escritorio está bloqueado, seguro o no observable')
    try:
        name, needed = C.create_unicode_buffer(256), W.DWORD()
        info = _bind(user, 'GetUserObjectInformationW', [W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.POINTER(W.DWORD)], W.BOOL)
        if not info(desktop, 2, name, C.sizeof(name), C.byref(needed)) or name.value.lower() != 'default':
            raise ValueError('Sólo se permite entrada en el escritorio interactivo normal')
    finally:
        _bind(user, 'CloseDesktop', [W.HANDLE], W.BOOL)(desktop)


def _process_identity(kernel, pid):
    handle = _bind(kernel, 'OpenProcess', [W.DWORD, W.BOOL, W.DWORD], W.HANDLE)(0x1000, False, pid)
    if not handle:
        raise ValueError('No se pudo verificar el proceso del destino')
    close = _bind(kernel, 'CloseHandle', [W.HANDLE], W.BOOL)
    try:
        created, ended, kt, ut = (W.FILETIME() for _ in range(4))
        times = _bind(kernel, 'GetProcessTimes', [W.HANDLE, *[C.POINTER(W.FILETIME)] * 4], W.BOOL)
        if not times(handle, C.byref(created), C.byref(ended), C.byref(kt), C.byref(ut)):
            raise ValueError('No se pudo verificar el inicio del proceso')
        advapi = C.WinDLL('advapi32', use_last_error=True)
        open_token = _bind(advapi, 'OpenProcessToken', [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)], W.BOOL)
        token_info = _bind(advapi, 'GetTokenInformation', [W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.POINTER(W.DWORD)], W.BOOL)
        sub_count = _bind(advapi, 'GetSidSubAuthorityCount', [C.c_void_p], C.POINTER(C.c_ubyte))
        sub_value = _bind(advapi, 'GetSidSubAuthority', [C.c_void_p, W.DWORD], C.POINTER(W.DWORD))
        def integrity(process):
            token, length = W.HANDLE(), W.DWORD()
            if not open_token(process, 8, C.byref(token)):
                raise ValueError('No se pudo verificar integridad del proceso')
            try:
                token_info(token, 25, None, 0, C.byref(length))
                if not 1 <= length.value <= 65536:
                    raise ValueError('Nivel de integridad inválido')
                buf = C.create_string_buffer(length.value)
                if not token_info(token, 25, buf, length.value, C.byref(length)):
                    raise ValueError('No se pudo leer integridad del proceso')
                sid = C.cast(buf, C.POINTER(C.c_void_p)).contents.value
                count = sub_count(sid).contents.value
                if not count: raise ValueError('SID de integridad inválido')
                return sub_value(sid, count - 1).contents.value
            finally:
                close(token)
        own = _bind(kernel, 'GetCurrentProcess', [], W.HANDLE)()
        if integrity(handle) > integrity(own):
            raise ValueError('UIPI: la ventana elevada requiere intervención del usuario')
        return str((created.dwHighDateTime << 32) | created.dwLowDateTime)
    finally:
        close(handle)


def verify_target(target, *, point=None, keyboard=False, cursor=False):
    """Called on the input owner thread immediately before each native packet."""
    observed = target['observation']
    age = time.monotonic() - observed['completed_monotonic']
    if not 0 <= age <= MAX_AGE:
        raise ValueError('La observación caducó; observa de nuevo antes de actuar')
    user, kernel = windows._windows_api()
    hwnd, pid = observed['window_id'], observed['pid']
    _interactive_session(user, kernel, pid)
    actual_pid = W.DWORD()
    user.GetWindowThreadProcessId(hwnd, C.byref(actual_pid))
    if not user.IsWindow(hwnd) or actual_pid.value != pid or _process_identity(kernel, pid) != observed['process_started']:
        raise ValueError('La identidad del proceso o ventana cambió')
    if not user.IsWindowVisible(hwnd) or _bind(user, 'IsIconic', [W.HWND], W.BOOL)(hwnd):
        raise ValueError('La ventana no está visible y restaurada')
    if int(user.GetForegroundWindow() or 0) != hwnd:
        raise ValueError('El destino perdió el foco; no se envió entrada')
    title = C.create_unicode_buffer(2049)
    user.GetWindowTextW(hwnd, title, len(title))
    if title.value != target['window_title']:
        raise ValueError('El título o documento cambió; observa de nuevo')
    rect = W.RECT()
    if not _bind(user, 'GetWindowRect', [W.HWND, C.POINTER(W.RECT)], W.BOOL)(hwnd, C.byref(rect)):
        raise ValueError('No se pudo verificar la geometría')
    bounds = dict(x=rect.left, y=rect.top, width=rect.right-rect.left, height=rect.bottom-rect.top)
    from backend.magic_pen import monitors
    if bounds != observed['window_bounds'] or monitors() != observed['monitors']:
        raise ValueError('Cambió la geometría o la topología; observa de nuevo')
    if keyboard:
        class GUIThreadInfo(C.Structure):
            _fields_ = [('cbSize', W.DWORD), ('flags', W.DWORD), *[(key, W.HWND) for key in ('active','focus','capture','menu','move','caret')], ('rect', W.RECT)]
        info = GUIThreadInfo(); info.cbSize = C.sizeof(info)
        query = _bind(user, 'GetGUIThreadInfo', [W.DWORD, C.POINTER(GUIThreadInfo)], W.BOOL)
        if not observed.get('focus_hwnd') or not query(0, C.byref(info)) or int(info.focus or 0) != observed['focus_hwnd']:
            raise ValueError('Cambió el control de texto o no se puede identificar su foco')
    if cursor:
        location = W.POINT()
        if not _bind(user, 'GetCursorPos', [C.POINTER(W.POINT)], W.BOOL)(C.byref(location)):
            raise ValueError('No se pudo verificar el cursor')
        point = (location.x, location.y)
    if point is not None:
        if len(point) != 2 or not _inside(point, bounds) or not any(_inside(point, m) for m in observed['monitors']):
            raise ValueError('El punto está fuera del destino observado')
        hit = _bind(user, 'WindowFromPoint', [W.POINT], W.HWND)(W.POINT(*point))
        root = _bind(user, 'GetAncestor', [W.HWND, W.UINT], W.HWND)(hit, 2)
        if int(root or 0) != hwnd:
            raise ValueError('El punto está cubierto por otra ventana')


def _change_after(target, row, control):
    """What visibly changed after pressing one control, or None."""
    from .smart_pointing import _clean_label
    user, _ = windows._windows_api()
    hwnd, pid = target['observation']['window_id'], target['observation']['pid']
    label = str(row.get('name') or '')
    # Without a whole name, the search after the press cannot say that this control is gone.
    findable = bool(_clean_label(label)) and len(label) < 200
    deadline = time.monotonic() + 2
    while True:
        if control.wait(.15): return None
        if not user.IsWindow(hwnd): return 'window_closed'
        if int(user.GetForegroundWindow() or 0) != hwnd: return 'foreground'
        title = C.create_unicode_buffer(2049)
        user.GetWindowTextW(hwnd, title, len(title))
        if title.value != target['window_title']: return 'title'
        try:
            now = windows.find_named(hwnd, pid, [_clean_label(label)], limit=80, cancelled=control)
        except ValueError:
            now = None
        if now:
            same = next((c for c in now['controls'] if c.get('control_id') == row['control_id']), None)
            if same is None and findable and not now.get('truncated'): return 'control_gone'
            # Another kind of reading may not carry all of this: only what was seen before can have changed.
            for key in ('state', 'enabled', 'offscreen', 'focused') if same else ():
                old, new = row.get(key), same.get(key)
                if key == 'state' and old: old = {name: value for name, value in old.items() if name in (new or {})}
                if old is not None and old != new: return key
            if None not in (now.get('tree'), target.get('tree')) and now['tree'] != target['tree']: return 'content'
        if time.monotonic() >= deadline: return None


def _ends_with(tail, text):
    """Word and the browsers curl quotes, capitalize and wrap: only the letters have to be there."""
    plain = lambda value: re.sub(r'\s+', '', str(value).translate(str.maketrans('“”‘’«»', '""\'\'""'))).casefold()[-300:]
    return bool(plain(text)) and plain(tail).endswith(plain(text))


def _write_into(target, row, inputs, control):
    """Add text at the end of one box, looking at the focused box again before every packet."""
    observed = target['observation']
    hwnd, pid, text = observed['window_id'], observed['pid'], inputs.get('text')
    touched = False

    def cursor():
        """The box as it is now, only if it has the cursor."""
        try:
            seen = windows.inspect_focused_control(hwnd, pid, cancelled=control)
        except windows.UncertainEffect: raise
        except ValueError: return None
        return seen if seen.get('focused_control_id') == row['control_id'] and seen['controls'][0].get('read_only') is False else None

    def wait_for(check, seconds):
        deadline = time.monotonic() + seconds
        while not (found := check()) and time.monotonic() < deadline:
            if control.wait(.1): raise ValueError('Entrada detenida por el usuario')
        return found

    def send(seen, *keys):
        if not seen: raise ValueError('El cuadro de texto perdió el cursor')
        control.targeted(seen, 'events', [{'type':'key','key':key,'down':True} for key in keys] + [{'type':'key','key':key,'down':False} for key in reversed(keys)])

    def tail(seen): return seen['controls'][0].get('value_tail') if seen else None

    try:
        result = {'method': 'focus'}
        try:
            result = windows.append_control_text(target, row, text or '', cancelled=control, focus_only=text is None)
        except windows.UncertainEffect as exc:
            touched = True
            raise ValueError(str(exc)) from exc
        if result['method'] == 'value':
            touched, written = True, result.get('matches') is True
        else:
            seen = wait_for(cursor, .6)
            if not seen:
                # Some boxes only take the cursor from the mouse.
                point = (row['bounds']['x'] + row['bounds']['width'] // 2, row['bounds']['y'] + row['bounds']['height'] // 2)
                control.targeted(target, 'move_absolute', point)
                for down in (True, False): control.targeted(target, 'events', [{'type':'button','button':'left','down':down}])
                seen = wait_for(cursor, .8)
            if not seen: raise ValueError('No pude poner el cursor en ese cuadro de texto; no escribí nada')
            before = tail(seen)
            send(seen, 'Control', 'End')
            touched = True
            if text is None:
                send(cursor(), 'Control', 'V')
                written = bool(wait_for(lambda: (now := cursor()) and tail(now) is not None and tail(now) != before, 1.5))
            else:
                piece = (' ' if before and not before[-1].isspace() else '') + text
                for offset in range(0, len(piece), 512):
                    if not (seen := cursor()): raise ValueError('El cuadro de texto perdió el cursor')
                    control.targeted(seen, 'events', [{'type':'text','text':piece[offset:offset+512]}])
                written = bool(wait_for(lambda: (now := tail(cursor())) is not None and now != before and _ends_with(now, text), 1.5))
        note, done = '' if written else 'No pude comprobar que quedara escrito.', written
        if inputs['send']:
            done = False
            seen = cursor() if written else None
            if not seen: note = 'No lo envié porque no pude comprobar el texto.'
            else:
                last = tail(seen)
                send(seen, 'Enter')
                # A chat empties its box when the message leaves.
                done = bool(wait_for(lambda: (now := tail(cursor())) is not None and (not now.strip() or last and not _ends_with(now, last)), 1.5))
                note = 'Y lo envié.' if done else 'Di Enter, pero no pude comprobar que se enviara.'
        return {'success': True,
                'output': {'action': inputs['action'], 'observation_id': inputs['observation_id'], 'window_id': hwnd, 'pid': pid, 'method': result['method'],
                           'written': written, 'dispatch_status': 'delivered', 'effect_status': 'confirmed' if done else 'unknown'},
                'evidence': {'accepted': True, 'verification': 'uia_text_readback' if done else 'input_delivery_only',
                             'effect_uncertain': not done, 'reconciliation_required': not done, **({'note': note} if note else {})}}
    except Exception as exc:
        if touched:
            unknown = windows.UncertainEffect('El texto pudo quedar escrito a medias; revísalo: ' + str(exc))
            unknown.target = {'window_id': hwnd, 'pid': pid, 'observation_id': inputs['observation_id']}
            raise unknown from exc
        raise


def execute_action(inputs, control):
    validate_action(inputs)
    if control is None or control.is_set():
        raise ValueError('Se requiere una concesión de entrada local vigente')
    target = windows.get_observation(inputs['observation_id'], inputs['window_id'], inputs['pid'], max_age=MAX_AGE)
    action = inputs['action']
    points = [(inputs['x'], inputs['y'])] if 'x' in inputs else []
    if action == 'drag': points.append((inputs['to_x'], inputs['to_y']))
    if any(not _inside(point, target['observation']['window_bounds']) for point in points):
        raise ValueError('El gesto sale del destino observado; requiere otra tarea con ambos destinos')
    if any(not any(_inside(point, monitor) for monitor in target['observation']['monitors']) for point in points):
        raise ValueError('Eso queda fuera de la pantalla. Mueve la ventana hasta que se vea y te lo pulso.')
    row = None
    if 'control_id' in inputs:
        row = next((c for c in target.get('controls') or [] if c.get('control_id') == inputs['control_id']), None)
        if row is None: raise ValueError('Ese control no está en la observación; observa de nuevo')
    control.targeted(target, 'check')
    if action in ('type_into', 'paste_into'):
        return _write_into(target, row, inputs, control)
    own = row and windows.press_pattern(row)
    dispatched = False
    def packet(kind, values):
        nonlocal dispatched
        if control.is_set(): raise ValueError('Entrada detenida por el usuario')
        dispatched = True
        return control.targeted(target, kind, values)
    def events(values): return packet('events', values)
    try:
        if own:
            dispatched = True
            try:
                windows.press_control(target, row, cancelled=control)
            except windows.UncertainEffect:
                # A button that opens a dialog may never answer: what the window shows next decides.
                if control.is_set(): raise
            except ValueError:
                dispatched = False
                raise
        elif action in ('move','click','double_click','right_click','drag','scroll'):
            moved = packet('move_absolute', (inputs['x'], inputs['y']))
            if not moved.get('confirmed'):
                raise ValueError('El cursor no alcanzó el punto solicitado')
        if not own and action in ('click','double_click','right_click','drag'):
            button = 'right' if action == 'right_click' else 'left'
            for _ in range(2 if action == 'double_click' else 1):
                events([{'type':'button','button':button,'down':True}])
                if action == 'drag':
                    for step in range(1, 13):
                        x = round(inputs['x'] + (inputs['to_x']-inputs['x'])*step/12)
                        y = round(inputs['y'] + (inputs['to_y']-inputs['y'])*step/12)
                        packet('move_absolute', (x,y))
                        if control.wait(.01): raise ValueError('Arrastre detenido por el usuario')
                events([{'type':'button','button':button,'down':False}])
        elif action == 'scroll':
            events([{'type':'scroll','x':inputs['delta_x'],'y':inputs['delta_y']}])
        elif action == 'hotkey':
            events([{'type':'key','key':key,'down':True} for key in inputs['keys']] +
                   [{'type':'key','key':key,'down':False} for key in reversed(inputs['keys'])])
        elif action == 'type_text':
            # Return to the owner's message loop between chunks so physical input wins.
            for offset in range(0, len(inputs['text']), 32):
                events([{'type':'text','text':inputs['text'][offset:offset+32]}])
        output = {'action':action, 'observation_id':inputs['observation_id'], 'window_id':inputs['window_id'],
                  'pid':inputs['pid'], 'dispatch_status':'delivered', 'effect_status':'confirmed' if action=='move' else 'unknown'}
        evidence = {'accepted':True, 'verification':'cursor_readback' if action=='move' else 'input_delivery_only',
                    'effect_uncertain':action!='move', 'reconciliation_required':action!='move'}
        if action == 'move': output.update(moved)
        if row:
            changed = _change_after(target, row, control)
            output.update(control=row.get('name', '')[:200], pressed_with=own or 'mouse', changed=changed)
            if changed:
                output['effect_status'] = 'confirmed'
                evidence.update(verification='uia_change_observed', effect_uncertain=False, reconciliation_required=False)
            else:
                evidence['note'] = 'No vi ningún cambio en la ventana.'
        return {'success':True, 'output':output, 'evidence':evidence}
    except Exception as exc:
        if dispatched:
            unknown = windows.UncertainEffect('Entrada enviada o parcial; requiere observación independiente: '+str(exc))
            unknown.target = {'window_id':inputs['window_id'], 'pid':inputs['pid'], 'observation_id':inputs['observation_id']}
            raise unknown from exc
        raise
