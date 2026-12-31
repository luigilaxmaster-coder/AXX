"""Local media work for Acts: deterministic page rendering, real AXX captures, FFmpeg and measurements.

Everything reads and writes inside the Space folder. Pages load without network. AXX captures use the real interface and
a separate backend with its own empty data folder, so the owner's chats, files and screen never appear.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import unquote, urlsplit

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = 'https://axx.local'
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
FORBIDDEN = re.compile(r'(?:^|[^A-Za-z0-9])[A-Za-z]:[\\/]|\.\.|^[\\/]|[=\'][\\/]|://|\\\\|\b(?:https?|tcp|udp|rtmp|ftp|file|pipe|data|subfile|crypto):'
                       r'|^(?:gdigrab|ddagrab|dshow|vfwcap|-safe|-filter_script|-filter_complex_script|-report|-init_hw_device)$', re.I)


def tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f'Falta {name} en este equipo.')
    return found


def number(call, key, default, low, high):
    value = call.get(key, default)
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f'{key} debe estar entre {low} y {high}.')
    return value


def product_root(ws: Path) -> Path:
    """The interface ships inside Axx.exe; a source checkout or the copy handed to the Space is needed to load it."""
    for root in (ROOT / '1.AXX', ws / 'axx'):
        if (root / 'Axx.html').is_file():
            return root.resolve()
    raise RuntimeError('Entrega la carpeta 1.AXX al espacio como «axx» para grabar o usar recursos reales de AXX.')


def ffmpeg(args, ws: Path, *, stopped=lambda: False, limit=1800):
    if not isinstance(args, list) or not 1 <= len(args) <= 200 or not all(isinstance(a, str) and len(a) <= 8000 for a in args):
        raise ValueError('args debe ser una lista de textos.')
    bad = next((a for a in args if FORBIDDEN.search(a)), None)
    if bad:
        raise ValueError(f'Argumento no permitido (solo archivos del espacio, sin red ni captura): {bad[:80]}')
    process, job = spawn_managed_process([tool('ffmpeg'), '-y', '-nostdin', '-hide_banner', '-loglevel', 'error', *args],
                                         cwd=str(ws), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    end = time.monotonic() + limit
    try:
        while True:
            try:
                errors = process.communicate(timeout=1)[1].decode('utf-8', 'replace')
                break
            except subprocess.TimeoutExpired:
                if stopped() or time.monotonic() > end:
                    raise RuntimeError('FFmpeg se detuvo antes de terminar.') from None
    finally:
        if process.poll() is None:
            terminate_process_tree(process, job)
        if job:
            job.close()
    if process.returncode:
        raise RuntimeError('FFmpeg: ' + errors[-900:])
    return {'ok': True, 'warnings': errors[-300:]}


def measure(path: Path):
    """Facts for reviewers: container, streams, black frames, scene cuts and loudness."""
    probe = json.loads(subprocess.run([tool('ffprobe'), '-v', 'error', '-show_entries',
        'format=duration,size,format_name:stream=codec_type,codec_name,width,height,avg_frame_rate,nb_frames,sample_rate,channels',
        '-of', 'json', str(path)], capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout or '{}')
    kinds = {s.get('codec_type') for s in probe.get('streams', [])}
    out = {'format': probe.get('format'), 'streams': probe.get('streams')}
    def scan(args):
        return subprocess.run([tool('ffmpeg'), '-nostdin', '-hide_banner', '-i', str(path), *args, '-f', 'null', '-'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900, creationflags=NO_WINDOW).stderr
    if 'video' in kinds:
        text = scan(['-an', '-vf', "scale=480:-2,blackdetect=d=0.4,freezedetect=d=1.5,select='gt(scene,0.25)',showinfo"])
        out['cuts'] = [round(float(t), 2) for t in re.findall(r'pts_time:([\d.]+)', text)][:200]
        out['black'] = re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', text)[:20]
        out['frozen'] = re.findall(r'freeze_start: ([\d.]+)', text)[:20]
    if 'audio' in kinds:
        text = scan(['-vn', '-af', 'ebur128=peak=true'])[-1500:]
        out['loudness'] = {name: float(value[1]) for name, value in
                           (('integrated_lufs', re.search(r'I:\s+(-?[\d.]+) LUFS', text)),
                            ('true_peak_db', re.search(r'Peak:\s+(-?[\d.]+) dBFS', text))) if value}
    return out


def still(path: Path) -> bytes:
    """One JPEG to look at: the image itself, or a 3x3 sheet across a video."""
    source = ['-i', str(path)]
    scale = "scale='min(1280,iw)':-2"
    if path.suffix.lower() in ('.mp4', '.mov', '.webm', '.mkv'):
        seconds = float((measure_duration(path)) or 1)
        scale = f'fps={9 / max(.5, seconds):.6f},scale=480:-2,tile=3x3'
    run = subprocess.run([tool('ffmpeg'), '-nostdin', '-loglevel', 'error', *source, '-vf', scale, '-frames:v', '1', '-q:v', '5',
                          '-f', 'image2pipe', '-c:v', 'mjpeg', '-'], capture_output=True, timeout=300, creationflags=NO_WINDOW)
    if run.returncode or not run.stdout:
        raise RuntimeError('No se pudo abrir la imagen: ' + run.stderr.decode('utf-8', 'replace')[-300:])
    return run.stdout


def measure_duration(path: Path):
    return subprocess.run([tool('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                          capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout.strip()


class Encoder:
    """JPEG frames in, H.264 out; a failed or cancelled job never leaves a half-written file."""

    def __init__(self, out: Path, fps):
        if out.suffix.lower() != '.mp4':
            raise ValueError('La salida debe ser .mp4.')
        self.out, self.part, self.frames = out, out.with_name(out.stem + '.part.mp4'), 0
        self.errors = tempfile.TemporaryFile()
        self.process, self.job = spawn_managed_process(
            [tool('ffmpeg'), '-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', str(fps), '-c:v', 'mjpeg', '-i', '-',
             '-c:v', 'libx264', '-preset', 'medium', '-crf', '15', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(self.part)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self.errors)

    def add(self, jpeg: bytes):
        self.process.stdin.write(jpeg)
        self.frames += 1

    def __enter__(self):
        return self

    def __exit__(self, kind, *_):
        try:
            self.process.stdin.close()
            if kind is None and self.process.wait(timeout=600) == 0:
                self.part.replace(self.out)
            elif kind is None:
                self.errors.seek(0)
                raise RuntimeError('Codificación fallida: ' + self.errors.read().decode('utf-8', 'replace')[-400:])
        finally:
            if self.process.poll() is None:
                terminate_process_tree(self.process, self.job)
                self.process.wait(timeout=10)
            if self.job:
                self.job.close()
            self.errors.close()
            try:
                self.part.unlink(missing_ok=True)
            except OSError:
                pass  # never hide the original failure behind a leftover temporary file


def _browser(pw, width, height, scale=1):
    from backend.workspaces.browser_sessions import configure_playwright_browsers
    configure_playwright_browsers()
    options = dict(headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--hide-scrollbars'])
    try:
        browser = pw.chromium.launch(**options)
    except Exception:
        browser = pw.chromium.launch(channel='msedge', **options)
    return browser, browser.new_page(viewport={'width': width, 'height': height}, device_scale_factor=scale, locale='es-ES')


def _serve(page, folders, api=None, missing=None):
    """Answer every request from local folders (or the demo backend); nothing reaches the network."""
    def handle(route):
        url = urlsplit(route.request.url)
        if f'{url.scheme}://{url.netloc}' != ORIGIN:
            return route.abort() if url.scheme not in ('data', 'blob') else route.continue_()
        if api and url.path.startswith('/axx-api/'):
            return api(route, url)
        for prefix, folder in folders:
            if url.path.startswith(prefix):
                target = (folder / unquote(url.path[len(prefix):])).resolve()
                if folder in target.parents and target.is_file():
                    kind = {'.js': 'application/javascript', '.mjs': 'application/javascript'}.get(target.suffix, mimetypes.guess_type(target.name)[0])
                    return route.fulfill(status=200, body=target.read_bytes(), content_type=kind or 'application/octet-stream')
        if missing is not None and url.path not in missing:
            missing.append(url.path)
        return route.fulfill(status=404, body='')
    page.route('**/*', handle)


def _shot(session, width=0, height=0, scale=1):
    # Without an explicit clip this command ignores the page's device scale and returns a low resolution frame.
    clip = {'clip': {'x': 0, 'y': 0, 'width': width, 'height': height, 'scale': scale}} if scale != 1 else {}
    return base64.b64decode(session.send('Page.captureScreenshot', {'format': 'jpeg', 'quality': 94, 'optimizeForSpeed': True, **clip})['data'])


def render_html(source: Path, out: Path, ws: Path, call, *, stopped=lambda: False):
    """Frame-exact video from a page whose window.seek(seconds) draws any instant."""
    from playwright.sync_api import Error, sync_playwright
    width, height = int(number(call, 'width', 1920, 240, 3840)), int(number(call, 'height', 1080, 240, 3840))
    fps, seconds = number(call, 'fps', 30, 1, 60), number(call, 'seconds', 5, .04, 95)
    folders = [('/ws/', ws)]
    try:
        folders.append(('/axx/', product_root(ws)))
    except RuntimeError:
        pass
    problems, missing = [], []
    try:
        with sync_playwright() as pw:
            browser, page = _browser(pw, width, height)
            try:
                page.on('pageerror', lambda e: problems.append(str(e)[:300]))
                _serve(page, folders, missing=missing)
                page.goto(f'{ORIGIN}/ws/{source.relative_to(ws).as_posix()}', wait_until='load', timeout=60000)
                page.evaluate('document.fonts.ready')
                if not page.evaluate("typeof window.seek === 'function'"):
                    raise RuntimeError('La página debe definir window.seek(segundos). ' + ' | '.join(problems[:3]))
                session = page.context.new_cdp_session(page)
                with Encoder(out, fps) as video:
                    for index in range(max(1, round(seconds * fps))):
                        if stopped():
                            raise RuntimeError('Render cancelado.')
                        page.evaluate('t => Promise.resolve(window.seek(t)).then(() => 0)', index / fps)
                        video.add(_shot(session))
            finally:
                page.unroute_all(behavior='ignoreErrors')
                browser.close()
    except Error as exc:
        raise RuntimeError('Render: ' + str(exc)[:600]) from None
    missing = [m for m in missing if not m.endswith('/favicon.ico')]
    if missing:  # an image that never loaded leaves an empty frame that looks finished
        page_dir = '/ws/' + source.parent.relative_to(ws).as_posix().strip('.').strip('/')
        raise RuntimeError(f'La página pidió archivos que no existen: {", ".join(missing[:5])}. La página está en {page_dir.rstrip("/")}/; '
                           'una ruta relativa parte de ahí. Usa rutas que empiecen por /ws/ (los archivos del espacio, por ejemplo '
                           '/ws/formas/axx/000.png) o ../ desde la carpeta de la página.')
    return {'path': out.name, 'frames': video.frames, 'page_errors': problems[:5]}


class DemoBackend:
    """A real AXX backend with a new, empty data folder: no owner chats, keys, memory or files."""

    def __init__(self, chat=None):
        self.chat = chat

    def __enter__(self):
        import sys
        self.folder = tempfile.TemporaryDirectory(prefix='axx-demo-', ignore_cleanup_errors=True)
        home, ready = Path(self.folder.name), Path(self.folder.name) / 'ready.json'
        self.token = secrets.token_hex(32)
        env = {k: v for k, v in os.environ.items() if not re.search(r'KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH|^AXX_', k, re.I)}
        env.update(AXX_HOST_TOKEN=self.token, AXX_HOST_INSTANCE=str(uuid.uuid4()))
        command = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'backend.server']
        self.log = (home / 'demo.log').open('wb')
        self.process, self.job = spawn_managed_process([*command, '--port', '0', '--data-dir', str(home), '--ready-file', str(ready)],
            cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log)
        end = time.monotonic() + 60
        while time.monotonic() < end and self.process.poll() is None:
            try:
                self.base = f"http://127.0.0.1:{json.loads(ready.read_text())['port']}"
                self._turn_on_acts()
                return self
            except (OSError, ValueError, KeyError):
                time.sleep(.1)
        self.__exit__()
        raise RuntimeError('La copia de demostración de AXX no arrancó.')

    def _call(self, path, body=None):
        request = urllib.request.Request(self.base + path, method='GET' if body is None else 'POST',
            data=None if body is None else json.dumps(body).encode(),
            headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def _turn_on_acts(self):
        """Acts start switched off; a recording of Acts and Spaces needs the owner's switch, here only in the throwaway copy."""
        for flag in self._call('/axx-api/agents/v1/flags')['flags']:
            if flag['flag_id'] in ('agent_profiles_v1', 'team_chat_v1') and not flag['enabled']:
                self._call('/axx-api/agents/v1/flags/set', {'flag_id': flag['flag_id'], 'enabled': True,
                           'expected_revision': flag['revision'], 'reason': 'demo_copy'})

    def __exit__(self, *_):
        if self.process.poll() is None:
            terminate_process_tree(self.process, self.job)
        if self.job:
            self.job.close()
        self.log.close()
        for _ in range(20):  # Windows releases a stopped process's files a moment later
            self.folder.cleanup()
            if not Path(self.folder.name).exists():
                break
            time.sleep(.25)

    def answer(self, route, url):
        if self.chat and url.path == '/axx-api/chat' and route.request.method == 'POST':
            body = route.request.post_data_json or {}
            reply = self.chat(body.get('messages') or [])  # a real model answers; the capture skips its waiting time
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'request_id': body.get('request_id'), **reply}))
        request = urllib.request.Request(self.base + url.path + ('?' + url.query if url.query else ''), method=route.request.method,
            data=route.request.post_data_buffer, headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                route.fulfill(status=response.status, body=response.read(), content_type=response.headers.get('Content-Type', 'application/json'))
        except urllib.error.HTTPError as exc:
            route.fulfill(status=exc.code, body=exc.read(), content_type='application/json')
        except OSError:
            route.abort()


ADVANCE = """dt => { for (const a of document.getAnimations()) {
  if (!a.__axx) { a.__axx = true; a.pause(); }
  const end = a.effect?.getComputedTiming().endTime ?? Infinity, next = Number(a.currentTime || 0) + dt;
  if (next >= end) a.finish(); else a.currentTime = next; } }"""


# The interface normally talks to its backend through the Windows host. Here that one bridge goes to the demo backend;
# every other native command is refused, so the interface shows its real "not available" state instead of a fake result.
BRIDGE = """window.__TAURI__ = { event: { listen: async () => () => {} }, core: { invoke: async (name, args = {}) => {
  if (name !== 'backend_request') throw new Error('No disponible en la copia de demostración');
  const r = await fetch(args.path, { method: args.method, body: args.body === undefined || args.body === null ? undefined : JSON.stringify(args.body) });
  const data = await r.json(); if (!r.ok) throw new Error(data?.error?.message || data?.error || 'HTTP ' + r.status); return data; } } };"""


def _open_axx(page, root, demo):
    page.on('dialog', lambda d: d.accept())  # a throwaway copy: first-use questions must not close the section being recorded
    page.add_init_script(BRIDGE)
    page.add_init_script("try { localStorage.setItem('axx.voice.read.explicit', 'false'); } catch {}")  # the reading panel would cover the answer
    _serve(page, [('/', root)], demo.answer)
    page.goto(ORIGIN + '/Axx.html', wait_until='load', timeout=90000)
    page.wait_for_function('window.Axx && Axx.FEATURES && Axx.actAvatar', timeout=60000)
    page.wait_for_timeout(1500)


def act_forms(folder: Path, ws: Path, call, *, stopped=lambda: False):
    """The product's own 3D forms (AXX and its Acts) as transparent PNG, still or as one full turn."""
    from playwright.sync_api import Error, sync_playwright
    size, frames = int(number(call, 'size', 1024, 256, 1440)), int(number(call, 'frames', 1, 1, 120))
    root, made = product_root(ws), {}
    try:
        with DemoBackend() as demo, sync_playwright() as pw:
            browser, page = _browser(pw, 1280, 720)
            try:
                _open_axx(page, root, demo)
                looks = page.evaluate("""async () => { const s = {...Axx.DEFAULT_SETTINGS, ...(Axx.app?.store?.data?.settings || {})};
                    const r = await Axx.nativeInvoke('backend_request', {method: 'GET', path: '/axx-api/agents/v1/profiles', body: null});
                    const out = {AXX: {form_id: s.form, palette_id: s.palette, material_preset: 'obsidian'}};
                    for (const p of r.profiles || r.agents || []) if (String(p.agent_id).startsWith('syndicate-') && p.appearance) out[p.agent_id.slice(10).toUpperCase()] = p.appearance;
                    return out; }""")
                wanted = [str(a).upper() for a in call.get('acts') or list(looks)]
                if any(a not in looks for a in wanted) or len(wanted) * frames > 480:
                    raise ValueError('Actores disponibles: ' + ', '.join(looks) + '. Máximo 480 imágenes por llamada.')
                for act in wanted:
                    for index in range(frames):
                        if stopped():
                            raise RuntimeError('Cancelado.')
                        data = page.evaluate('([l, s, i, n]) => Axx.actAvatar.turn(l, s, i, n)', [looks[act], size, index, frames])
                        target = folder / (f'{act.lower()}.png' if frames == 1 else f'{act.lower()}/{index:03d}.png')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(base64.b64decode(data.split(',', 1)[1]))
                    made[act] = frames
            finally:
                page.unroute_all(behavior='ignoreErrors')
                browser.close()
    except Error as exc:
        raise RuntimeError('Formas: ' + str(exc)[:500]) from None
    pattern = '{act}.png' if frames == 1 else '{act}/000.png …'
    return {'folder': folder.name, 'made': made, 'size': size, 'files': pattern}


KEYS = {**{k.lower(): k for k in ('Enter', 'Escape', 'Tab', 'Backspace', 'Delete', 'Home', 'End', 'PageUp', 'PageDown', 'ArrowUp', 'ArrowDown',
                                'ArrowLeft', 'ArrowRight')}, 'up': 'ArrowUp', 'down': 'ArrowDown', 'left': 'ArrowLeft', 'right': 'ArrowRight', 'esc': 'Escape'}


def capture_axx(out: Path, ws: Path, call, *, stopped=lambda: False, chat=None):
    """Record the real interface being used, one exact frame at a time, with demonstration data."""
    from playwright.sync_api import Error, sync_playwright
    width, height = int(number(call, 'width', 1920, 360, 2560)), int(number(call, 'height', 1080, 360, 2560))
    fps, steps, scale = number(call, 'fps', 30, 10, 60), call.get('steps'), number(call, 'scale', 1, 1, 4)
    if not isinstance(steps, list) or not 1 <= len(steps) <= 60 or not all(isinstance(s, dict) and len(s) == 1 for s in steps):
        raise ValueError('steps debe ser una lista de pasos con una sola acción cada uno.')
    done, problems, dt = [], [], 1000 / fps
    root = product_root(ws)
    try:
        with DemoBackend(chat) as demo, sync_playwright() as pw:
            browser, page = _browser(pw, round(width / scale), round(height / scale), scale)
            try:
                page.on('pageerror', lambda e: problems.append(str(e)[:300]))
                _open_axx(page, root, demo)
                page.clock.install()
                page.clock.pause_at(page.evaluate('Date.now()') + 1000)
                session = page.context.new_cdp_session(page)
                with Encoder(out, fps) as video:
                    def roll(seconds):
                        for _ in range(max(1, round(seconds * fps))):
                            if stopped():
                                raise RuntimeError('Captura cancelada.')
                            if video.frames >= 90 * fps:
                                raise RuntimeError('La captura supera 90 segundos.')
                            page.clock.run_for(max(1, round(dt)))
                            page.evaluate(ADVANCE, dt)
                            video.add(_shot(session, round(width / scale), round(height / scale), scale))
                    for step in steps:
                        (action, value), at = next(iter(step.items())), round(video.frames / fps, 2)
                        if action == 'wait':
                            roll(number(step, 'wait', 1, .05, 20))
                        elif action == 'open':
                            if not page.evaluate("""name => { const n = s => String(s).normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase();
                                const f = Axx.FEATURES.find(f => [f.id, f.title, f.label, f.name].some(v => v && n(v) === n(name)));
                                if (!f) return false; Axx.companion.openFeature(f.id); return true; }""", str(value)):
                                raise RuntimeError(f'No existe el apartado {value}. Existen: ' + page.evaluate("Axx.FEATURES.map(f => f.id).join(', ')"))
                            roll(.6)
                        elif action == 'click':
                            text = str(value)
                            target = page.get_by_role('button', name=text).or_(page.get_by_text(text, exact=True)).filter(visible=True).first
                            target.click(timeout=4000)
                            roll(.4)
                        elif action == 'type':
                            for letter in str(value)[:300]:
                                page.keyboard.type(letter)
                                roll(.05)
                        elif action == 'key':
                            name = str(value)[:30].replace('_', '').replace(' ', '').lower()
                            page.keyboard.press(KEYS.get(name, str(value)[:30]))
                            roll(.3)
                        elif action == 'scroll':
                            page.mouse.move(width / scale / 2, height / scale / 2)
                            for _ in range(15):
                                page.mouse.wheel(0, number(step, 'scroll', 300, -5000, 5000) / 15)
                                roll(1 / fps)
                        else:
                            raise ValueError(f'Paso desconocido: {action}')
                        done.append({'at': at, 'step': step})
            finally:
                page.unroute_all(behavior='ignoreErrors')
                browser.close()
    except Error as exc:
        raise RuntimeError(f'Captura (tras {len(done)} pasos): ' + str(exc)[:500]) from None
    return {'path': out.name, 'frames': video.frames, 'steps': done, 'page_errors': problems[:5], 'data': 'demostración'}
