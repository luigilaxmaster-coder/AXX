"""Ephemeral visual evidence; the existing Windows owner remains the only input path."""
import base64
import hashlib
import io
import time
import uuid

from PIL import Image, ImageDraw, ImageGrab
from .actions import windows_automation as uia
from .actions.desktop_input import _interactive_session
from .magic_pen import physical_dpi_context

TARGETED_WINDOW_OBSERVATION = True


def region(shot, box):
    if (not isinstance(box,list) or len(box)!=4 or any(type(n) is not int for n in box)
            or not 0<=box[0]<box[2]<=shot['width'] or not 0<=box[1]<box[3]<=shot['height']):
        raise ValueError('La región de comprobación debe ser [izquierda, arriba, derecha, abajo] dentro de la imagen.')
    with Image.open(io.BytesIO(shot['jpeg'])) as im:return im.crop(tuple(box)).tobytes()


def assert_capture_matches_target(
    shot,
    expected_window_id,
    expected_pid,
    expected_birth,
    *,
    require_verified_surface: bool = True,
):
    """Fail closed before any click/action if a capture does not prove target ownership."""
    if not isinstance(shot, dict):
        raise ValueError('CAPTURE_TARGET_MISMATCH: captura inválida o ausente.')
    if shot.get('window_id') is not None and int(shot['window_id']) != int(expected_window_id):
        raise ValueError(
            f'CAPTURE_TARGET_MISMATCH: window_id={shot["window_id"]} != expected={expected_window_id}'
        )
    if shot.get('pid') is not None and int(shot['pid']) != int(expected_pid):
        raise ValueError(f'CAPTURE_TARGET_MISMATCH: pid={shot["pid"]} != expected={expected_pid}')
    if shot.get('process_started') is not None and str(shot['process_started']) != str(expected_birth):
        raise ValueError('CAPTURE_TARGET_MISMATCH: la instancia del proceso no coincide.')
    if require_verified_surface and shot.get('z_order_verified') is False:
        raise ValueError('CAPTURE_SURFACE_UNVERIFIED: la captura no verificó la propiedad de la superficie.')
    return {
        'verified': True,
        'window_id': int(expected_window_id),
        'pid': int(expected_pid),
        'process_started': str(expected_birth),
        'capture_generation': shot.get('capture_generation'),
        'z_order_verified': shot.get('z_order_verified'),
        'surface_isolated': shot.get('surface_isolated'),
    }


def same_target(old, new, x, y):
    if (old['width'],old['height'],old.get('image_bounds'))!=(new['width'],new['height'],new.get('image_bounds')):return False
    if type(x) is not int or type(y) is not int or not 0<=x<old['width'] or not 0<=y<old['height']:
        raise ValueError('Punto fuera de la imagen autorizada.')
    box=[max(0,x-8),max(0,y-8),min(old['width'],x+9),min(old['height'],y+9)]
    return region(old,box)==region(new,box)


def _coerce_image(frame):
    if isinstance(frame, Image.Image):
        return frame
    if isinstance(frame, dict) and 'jpeg' in frame:
        return Image.open(io.BytesIO(frame['jpeg']))
    if isinstance(frame, (bytes, bytearray)):
        return Image.open(io.BytesIO(bytes(frame)))
    raise ValueError('Formato de imagen no compatible para comparación visual.')


def frame_fingerprint(frame, size=(48, 30)):
    """Compact grayscale fingerprint (Spacedive-style) for fast stabilization checks."""
    img = _coerce_image(frame)
    own = not isinstance(frame, Image.Image)
    try:
        small = img.convert('L').resize(size, Image.Resampling.BILINEAR)
        return small.tobytes()
    finally:
        if own:
            img.close()


def compare_frames(prev_frame, curr_frame, *, grid=(8, 6), pixel_delta=12, min_changed_pixels=4):
    """Detect visual changes and localized changed grid regions without full pixel diffs."""
    im_a = _coerce_image(prev_frame)
    im_b = _coerce_image(curr_frame)
    own_a = not isinstance(prev_frame, Image.Image)
    own_b = not isinstance(curr_frame, Image.Image)
    try:
        if im_a.size != im_b.size:
            w, h = im_b.size
            return {'changed': True, 'change_ratio': 1.0, 'changed_boxes': [[0, 0, w, h]], 'size_changed': True}
        w, h = im_b.size
        cols, rows = max(1, int(grid[0])), max(1, int(grid[1]))
        gw, gh = 48, 30
        a_bytes = im_a.convert('L').resize((gw, gh), Image.Resampling.BILINEAR).tobytes()
        b_bytes = im_b.convert('L').resize((gw, gh), Image.Resampling.BILINEAR).tobytes()
        changed_px = 0
        tile_w = gw / cols
        tile_h = gh / rows
        dirty_tiles = set()
        for idx, (pa, pb) in enumerate(zip(a_bytes, b_bytes)):
            if abs(pa - pb) > pixel_delta:
                changed_px += 1
                gx, gy = idx % gw, idx // gw
                dirty_tiles.add((min(cols - 1, int(gx / tile_w)), min(rows - 1, int(gy / tile_h))))
        changed = changed_px >= min_changed_pixels
        ratio = round(changed_px / (gw * gh), 4)
        boxes = []
        if changed:
            for tx, ty in sorted(dirty_tiles):
                x0 = int(round(tx * w / cols))
                y0 = int(round(ty * h / rows))
                x1 = int(round((tx + 1) * w / cols))
                y1 = int(round((ty + 1) * h / rows))
                boxes.append([x0, y0, x1, y1])
        return {'changed': changed, 'change_ratio': ratio, 'changed_boxes': boxes, 'size_changed': False}
    finally:
        if own_a:
            im_a.close()
        if own_b:
            im_b.close()


def wait_for_visual_stabilization(
    capture_fn,
    *,
    baseline_frame=None,
    quiet_s=0.12,
    timeout_s=2.0,
    poll_s=0.04,
    cancel_event=None,
    clock=time.monotonic,
):
    """Adaptive react-then-settle loop (Spacedive Settling pattern) with instant cancel abort."""
    start = clock()
    before_fp = frame_fingerprint(baseline_frame) if baseline_frame is not None else None
    last_fp = before_fp
    last_change_at = start
    reacted = baseline_frame is None
    samples = 0
    latest_frame = baseline_frame
    while True:
        if cancel_event is not None and cancel_event.is_set():
            raise ValueError('Estabilización visual cancelada.')
        frame = capture_fn()
        samples += 1
        latest_frame = frame
        now = clock()
        fp = frame_fingerprint(frame)
        if last_fp is None or sum(abs(a - b) > 10 for a, b in zip(fp, last_fp)) >= 4:
            last_fp = fp
            last_change_at = now
        if before_fp is not None and sum(abs(a - b) > 10 for a, b in zip(fp, before_fp)) >= 4:
            reacted = True
        elapsed = now - start
        if reacted and (now - last_change_at) >= quiet_s:
            return {'stabilized': True, 'reacted': reacted, 'elapsed_ms': round(elapsed * 1000, 2), 'samples': samples, 'frame': latest_frame}
        if elapsed >= timeout_s:
            return {'stabilized': False, 'reacted': reacted, 'elapsed_ms': round(elapsed * 1000, 2), 'samples': samples, 'frame': latest_frame}
        if cancel_event is not None:
            if cancel_event.wait(poll_s):
                raise ValueError('Estabilización visual cancelada.')
        else:
            time.sleep(poll_s)


def capture(grant, identity, event, *, overview=False, hidden=(), captured=None):
    if event.is_set():raise ValueError('Captura cancelada.')
    user,kernel=uia._windows_api();_interactive_session(user,kernel,grant['pid'])
    bounds=identity['window_bounds']
    if overview:
        screens=identity['monitors']
        if not screens:raise ValueError('No hay pantallas observables.')
        x,y=min(m['x'] for m in screens),min(m['y'] for m in screens)
        right=max(m['x']+m['width'] for m in screens);bottom=max(m['y']+m['height'] for m in screens)
        bounds={'x':x,'y':y,'width':right-x,'height':bottom-y}
        if bounds['width']*bounds['height']>34000000:raise ValueError('El escritorio supera el tamaño de captura permitido; enfoca una aplicación.')
        masks=[uia.observe_geometry(w['window_id'])['window_bounds'] for w in hidden]
        with physical_dpi_context():im=ImageGrab.grab(bbox=(x,y,right,bottom),all_screens=True)
        if im.size!=(bounds['width'],bounds['height']):raise ValueError('Cambió el tamaño del escritorio durante la captura.')
        for w,box in zip(hidden,masks):
            if uia.observe_geometry(w['window_id'])['window_bounds']!=box:raise ValueError('Cambió una superficie protegida durante la captura.')
            ImageDraw.Draw(im).rectangle((box['x']-x,box['y']-y,box['x']+box['width']-x,box['y']+box['height']-y),fill='black')
        im.thumbnail((1280,1280),Image.Resampling.LANCZOS);buffer=io.BytesIO();im.convert('RGB').save(buffer,format='JPEG',quality=80);jpeg=buffer.getvalue()
    else:
        if captured is None:
            try:
                from .actions.native_capture import capture_window_fast
                captured = capture_window_fast(
                    grant['window_id'], grant['pid'], grant['birth'], expected_bounds=bounds, cancelled=event
                )
            except Exception as exc:
                if event.is_set():
                    raise ValueError('Captura cancelada.') from exc
                captured = uia.capture_window(grant['window_id'], grant['pid'], grant['birth'], cancelled=event)
                if isinstance(captured, dict):
                    captured.setdefault('capture_engine', 'uia_worker_fallback')
        if (not isinstance(captured, dict)
                or type(captured.get('window_id')) is not int
                or type(captured.get('pid')) is not int
                or captured.get('window_id') != grant['window_id']
                or captured.get('pid') != grant['pid']
                or captured.get('process_started') != grant['birth']):
            raise ValueError('La imagen no pertenece a la ventana autorizada y su instancia de proceso.')
        if captured['window_bounds']!=bounds:raise ValueError('La geometría cambió durante la captura; observa de nuevo.')
        jpeg=base64.b64decode(captured['jpeg'],validate=True)
    after=uia.observe_geometry(grant['window_id'])
    if (any(after[k]!=identity[k] for k in ('window_bounds','monitors')) or event.is_set()
            or uia.process_started(grant['pid'])!=grant['birth']):
        raise ValueError('La geometría o el proceso cambió durante la captura; observa de nuevo.')
    with Image.open(io.BytesIO(jpeg)) as frame:
        frame.load();width,height=frame.size
        if frame.convert('L').getextrema()==(0,0):raise ValueError('La captura está negra; no se enviará como una pantalla observable.')
        needs_fit = len(jpeg)>350000 or max(width,height)>1280
        fitted = frame.convert('RGB') if needs_fit else None
    if fitted is not None:
        # Live Context must work on maximized/high-DPI windows too. Keep the
        # exact authorized window identity and image_bounds, but fit the
        # ephemeral transport image into the bounded JPEG envelope.
        image = fitted
        if max(image.size) > 1280:
            image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        bounded = None
        for _ in range(6):
            for quality in (82, 74, 66, 58, 50, 42, 34):
                buffer = io.BytesIO()
                image.save(buffer, format='JPEG', quality=quality, optimize=True)
                candidate = buffer.getvalue()
                if len(candidate) <= 350000:
                    bounded = candidate
                    break
            if bounded is not None:
                break
            w, h = image.size
            if max(w, h) <= 160:
                break
            image = image.resize((max(64, int(w * .8)), max(64, int(h * .8))), Image.Resampling.LANCZOS)
        if bounded is None:
            raise ValueError('La captura excede el límite de envío; enfoca una aplicación.')
        jpeg = bounded
        width, height = image.size
    if len(jpeg)>350000 or max(width,height)>1280:raise ValueError('La captura excede el límite de envío; enfoca una aplicación.')
    cap_meta = captured if not overview and isinstance(captured, dict) else {}
    surface_isolated = bool(overview is False and cap_meta.get('surface_isolated', cap_meta.get('capture_method') != 'bitblt'))
    z_order_verified = bool(cap_meta.get('z_order_verified', surface_isolated)) if not overview else True
    return {
        'jpeg': jpeg,
        'width': width,
        'height': height,
        'image_bounds': bounds,
        'hash': hashlib.sha256(jpeg).hexdigest(),
        'at': time.monotonic(),
        'window_id': grant['window_id'],
        'pid': grant['pid'],
        'process_started': grant['birth'],
        'capture_engine': 'desktop_overview' if overview else (cap_meta.get('capture_engine') or 'uia_worker'),
        'capture_method': 'desktop_overview' if overview else (cap_meta.get('capture_method') or 'print_window'),
        'capture_generation': cap_meta.get('capture_generation'),
        'surface_isolated': surface_isolated if not overview else False,
        'z_order_verified': z_order_verified,
        'dpi': cap_meta.get('dpi'),
        'monitor_id': cap_meta.get('monitor_id'),
        'foreground_window_id': cap_meta.get('foreground_window_id', after.get('foreground_window_id')),
        'visible_bounds': cap_meta.get('visible_bounds', bounds),
        'execution_context': cap_meta.get('execution_context'),
        'surface_ownership': cap_meta.get('surface_ownership'),
    }


def button_role(row):
    # Some legacy Win32 BUTTON children are reported as Panes by the UIA proxy.
    return (row.get('control_type') == 'ControlType.Button'
            or (row.get('control_type') == 'ControlType.Pane'
                and str(row.get('class_name') or '').casefold() == 'button'))


def unique_button(observed, name, *, projected=False):
    from .guide_plan import resolve
    candidates = []
    for row in observed.get('controls', []):
        if button_role(row) or (projected and row.get('native_button') is True):
            candidates.append(dict(row, control_type='ControlType.Button'))
    status, control = resolve({'controls': candidates, 'truncated': observed.get('truncated')},
                              {'name': name, 'control_type': 'Button'})
    if (status != 'found' or control.get('enabled') is not True or control.get('is_password')
            or control.get('name') != name or not control.get('control_id')):
        raise ValueError('El botón solicitado no es único, visible y habilitado. Revisa la ventana.')
    return control


def observe(grant,event,*,overview=False,hidden=(),on_observation=None):
    started = stage = time.perf_counter(); timings = {}
    if on_observation is not None and not callable(on_observation):raise ValueError('Registro de observación inválido.')
    rows=[w for w in uia.list_windows(include_untitled=True,include_titles=False) if w['window_id']==grant['window_id'] and w['pid']==grant['pid']]
    if len(rows)!=1:raise ValueError('La ventana observada ya no existe.')
    geometry=uia.observe_geometry(grant['window_id'])
    if geometry.get('minimized') or uia.process_started(grant['pid'])!=grant['birth']:raise ValueError('La ventana no está disponible para observar.')
    title=uia.read_window_title(grant['window_id'],grant['pid'],grant['birth'],cancelled=event)
    timings['identity_geometry_title_ms'] = round((time.perf_counter()-stage)*1000,3);stage=time.perf_counter()
    warning=None
    try:
        if title:observed=uia.read_window_content(grant['window_id'],grant['pid'],title,cancelled=event,full_window=True,timeout=5,native_title=True,
            **({'include_capture': True, 'expected_process_started': grant['birth']} if not overview else {}))
        else:observed=uia._uia({'operation':'inspect','window_id':grant['window_id'],'pid':grant['pid']},cancelled=event,timeout=5)
    except ValueError as exc:
        if 'UI Automation excedió el límite' not in str(exc) or event.is_set():raise
        warning='Accesibilidad lenta: se conserva la imagen real; no se inventan controles.'
        observed={'window_title':title,'controls':[],'truncated':True,'focused_control_id':None,'observation':{
            **geometry,'window_id':grant['window_id'],'pid':grant['pid'],'process_started':grant['birth'],
            'observation_id':uuid.uuid4().hex,'session_id':uia.OBSERVATION_SESSION_ID,'completed_monotonic':time.monotonic(),'source':'windows_visual'}}
        uia._remember_observation(observed)
    uia.redact_protected_controls(observed)
    if on_observation is not None:on_observation(observed)
    timings['accessibility_capture_worker_ms' if 'native_capture' in observed else 'accessibility_ms'] = round((time.perf_counter()-stage)*1000,3)
    if isinstance(observed.get('worker_timings_ms'), dict): timings['worker_stages'] = observed['worker_timings_ms']
    stage=time.perf_counter()
    identity=observed['observation']
    if any(identity[k]!=geometry[k] for k in ('window_bounds','monitors')):raise ValueError('La geometría cambió durante la observación.')
    bundled = observed.pop('native_capture', None)
    shot=capture(grant,identity,event,overview=overview,hidden=hidden, **({'captured': bundled} if bundled is not None else {}))
    timings['capture_validation_ms'] = round((time.perf_counter()-stage)*1000,3);stage=time.perf_counter()
    shot.update(id=identity['observation_id'],observed=observed,overview=overview)
    output={'observation_id':shot['id'],'window_id':grant['window_id'],'pid':grant['pid'],'title':title,
        'accessible_window_name':observed['window_title'],
        'image_width':shot['width'],'image_height':shot['height'],'image_bounds':shot['image_bounds'],'image_scope':'desktop' if overview else 'window',
        'window_bounds':identity['window_bounds'],'truncated':bool(observed.get('truncated')),'focused_control_id':observed.get('focused_control_id'),
        'controls':[{k:r.get(k) for k in ('control_id','automation_id','name','value','text','control_type','bounds','enabled','offscreen','patterns','state','read_only')}
                    | ({'native_button':True} if r.get('control_type') == 'ControlType.Pane' and button_role(r) else {})
                    for r in observed['controls']],
        'foreground_window_id':identity.get('foreground_window_id'), 'process_name':observed.get('process_name'),
        'image_sha256':shot['hash'],'accessibility_warning':warning,
        'capture_generation':shot.get('capture_generation'),
        'surface_isolated':shot.get('surface_isolated'),
        'z_order_verified':shot.get('z_order_verified'),
        'dpi':shot.get('dpi'),
        'monitor_id':shot.get('monitor_id'),
        'capture_method':shot.get('capture_method')}
    timings['normalization_ms'] = round((time.perf_counter()-stage)*1000,3)
    timings['total_ms'] = round((time.perf_counter()-started)*1000,3)
    output['timings_ms'] = timings
    return shot,output
