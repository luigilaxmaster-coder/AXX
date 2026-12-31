"""The owner's own CMD and PowerShell, inside AXX: a real shell process that stays open and keeps its folder.

Only the desktop channel reaches it (phone and Telegram routes are an allow-list without it) and no model does: Acts
have their own isolated console in `act_shell`.
"""
from __future__ import annotations

import codecs
from collections import deque
import logging
import queue
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree

from .act_shell import SHELLS

MAX_CONSOLES, MAX_ITEMS, ITEM_CHARS = 6, 1500, 4000
PROMPT = re.compile(r'\x1b\]axx;([^\x1b]*)\x1b\\')
EXIT_MARK = re.compile(r'\x1b\]axx_ec;(-?\d+)\x1b\\')
CMD_INTERACTIVE_FOR = re.compile(r'(?:^|[&|(\s])for\s+(?:/\w+\s+)*%[a-zA-Z]\b', re.I)
CONTROL = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])|[\x00-\x08\x0b\x0c\x0e-\x1a\x1c-\x1f]')
PS_START = ("[Console]::InputEncoding=[Console]::OutputEncoding=$OutputEncoding=[Text.UTF8Encoding]::new($false); "
            "function prompt { $c = if ($LASTEXITCODE) { $LASTEXITCODE; $global:LASTEXITCODE = 0 } elseif (-not $?) { 1 } else { 0 }; "
            "[string][char]27+']axx;'+$c+';'+$PWD.ProviderPath+[char]27+'\\' }")


def owner_environment() -> dict[str, str]:
    """His usual variables, without the ones AXX uses to run itself."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('AXX_', '_PYI', '_MEI', 'PYTHONHOME', 'PYTHONPATH'))}
    env['PATH'] = ';'.join(p for p in env.get('PATH', '').split(';') if p and '_MEI' not in p)
    return env


def program(shell: str) -> str:
    if shell not in SHELLS:
        raise ValueError('Elige CMD o PowerShell.')
    path = Path(os.environ.get('SystemRoot', r'C:\Windows')) / SHELLS[shell]
    if os.name != 'nt' or not path.is_file():
        raise ValueError('Esa consola no está disponible en este equipo.')
    return str(path)


def folder(path) -> Path:
    if not isinstance(path, str) or not path.strip() or '\0' in path or len(path) > 400:
        raise ValueError('Elige una carpeta.')
    target = Path(os.path.expandvars(path.strip().strip('"'))).expanduser()
    if not target.is_absolute() or str(target).startswith('\\\\') or not target.is_dir():
        raise ValueError('No existe esa carpeta en este PC.')
    return target.resolve()


def folders(path='') -> dict:
    """What the folder picker shows: where it is, what is above and which folders are inside."""
    home = Path.home()
    if not path:
        starts = [home / n for n in ('Desktop', 'Documents', 'Downloads')] + [home] + [Path(f'{c}:\\') for c in 'CDEFGH']
        return {'path': '', 'parent': None, 'folders': [{'name': {'Desktop': 'Escritorio', 'Documents': 'Documentos', 'Downloads': 'Descargas'}.get(p.name)
                                                         or ('Tu carpeta' if p == home else str(p)), 'path': str(p)} for p in starts if p.is_dir()]}
    here, inside = folder(path), []
    try:
        with os.scandir(here) as rows:
            for row in rows:
                try:
                    if row.is_dir() and not row.name.startswith(('.', '$')) and not row.stat(follow_symlinks=False).st_file_attributes & 0x6:
                        inside.append({'name': row.name, 'path': row.path})
                except OSError:
                    continue
    except OSError:
        raise ValueError('Windows no deja ver esa carpeta.') from None
    return {'path': str(here), 'parent': '' if here.parent == here else str(here.parent), 'folders': sorted(inside, key=lambda r: r['name'].lower())[:400]}


class Console:
    def __init__(self, shell: str, where: Path, *, cols: int = 120, rows: int = 32):
        self.id, self.shell, self.cwd = uuid.uuid4().hex, shell, str(where)
        self.cols, self.rows = self._clamp_size(cols, rows)
        self.exit_code: int | None = None
        self.lock, self.items, self.rev, self.seq = threading.RLock(), [], 0, 0
        self.scratch = Path(os.environ.get('TEMP', '.')) / f'axx-consola-{self.id}.cmd'
        self.process = None
        self._start()

    @staticmethod
    def _clamp_size(cols, rows) -> tuple[int, int]:
        try:
            c, r = int(cols), int(rows)
        except (TypeError, ValueError):
            raise ValueError('Tamaño de consola inválido.') from None
        return max(20, min(400, c)), max(5, min(120, r))

    def resize(self, cols: int, rows: int) -> dict:
        c, r = self._clamp_size(cols, rows)
        with self.lock:
            if (self.cols, self.rows) != (c, r):
                self.cols, self.rows, self.rev = c, r, self.rev + 1
            return {'id': self.id, 'cols': self.cols, 'rows': self.rows}

    def _start(self):
        env = owner_environment()
        env['COLUMNS'], env['LINES'] = str(self.cols), str(self.rows)
        if self.shell == 'cmd':
            env['PROMPT'] = '$E]axx;$P$E\\'
            args = ['/D', '/Q', '/K', 'chcp 65001>nul']
        else:
            args = ['-NoLogo', '-NoProfile', '-NoExit', '-Command', PS_START]
        self.queue, self.started, self.ready, self.echo, self.tail, self.err_tail = [], False, False, None, '', ''
        self.process, self.job = spawn_managed_process([program(self.shell), *args], cwd=self.cwd, env=env, stdin=subprocess.PIPE,
                                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        threading.Thread(target=self._collect, args=(self.process,), name='axx-console', daemon=True).start()
        threading.Thread(target=self._collect_err, args=(self.process,), name='axx-console-err', daemon=True).start()

    def _collect(self, process):
        decode = codecs.getincrementaldecoder('utf-8')('replace')
        while chunk := os.read(process.stdout.fileno(), 16384):
            with self.lock:
                if process is self.process:
                    self._take(decode.decode(chunk))
        process.wait()
        with self.lock:
            if process is self.process:
                self.ready = False
                self._add('note', 'La consola se cerró.')

    def _collect_err(self, process):
        decode = codecs.getincrementaldecoder('utf-8')('replace')
        try:
            while chunk := os.read(process.stderr.fileno(), 16384):
                with self.lock:
                    if process is self.process:
                        self._take_err(decode.decode(chunk))
        except OSError:
            pass

    def _take_err(self, text):
        text, self.err_tail = self.err_tail + text, ''
        cut = text.rfind('\x1b')
        if cut >= 0 and len(text) - cut < 600 and not CONTROL.match(text, cut):
            text, self.err_tail = text[:cut], text[cut:]
        if text:
            self._write(text, stream='stderr')

    def _add(self, kind, text, **extra):
        self.seq, self.rev = self.seq + 1, self.rev + 1
        self.items.append({'seq': self.seq, 'rev': self.rev, 'kind': kind, 'text': text, **extra})
        del self.items[:-MAX_ITEMS]

    def _write(self, text, *, stream='stdout'):
        if not text:
            return
        last = (self.items[-1]
                if self.items and self.items[-1]['kind'] == 'output'
                and self.items[-1].get('stream', 'stdout') == stream
                and len(self.items[-1]['text']) < ITEM_CHARS else None)
        text = CONTROL.sub('', ((last['text'] if last else '') + text).replace('\r\n', '\n'))
        whole = re.sub(r'[^\n]*\r(?!$)', '', text)  # a progress bar rewrites its own line
        if last:
            self.rev += 1
            last.update(text=whole, rev=self.rev)
        elif whole.strip():
            self._add('output', whole, stream=stream)

    def _take(self, text):
        text, self.tail = self.tail + text, ''
        cut = text.rfind('\x1b')
        if cut >= 0 and len(text) - cut < 600 and not PROMPT.match(text, cut) and not EXIT_MARK.match(text, cut) and not CONTROL.match(text, cut):
            text, self.tail = text[:cut], text[cut:]  # half of a mark: the rest is on its way
        for m in EXIT_MARK.finditer(text):
            try:
                self.exit_code = int(m[1])
            except ValueError:
                pass
        text = EXIT_MARK.sub('', text)
        while text:
            if self.echo is not None:  # PowerShell repeats what it read
                if len(text) < len(self.echo) + 1 and self.echo.startswith(text):
                    self.tail = text + self.tail
                    return
                if text.startswith(self.echo):
                    text = text[len(self.echo):].removeprefix('\r').removeprefix('\n')
                self.echo = None
            mark = PROMPT.search(text)
            if not mark and self.queue and self.shell == 'powershell' and text.endswith('>> '):  # it wants the next line of the block
                text, self.ready = text[:-3], True
            self._write(text[:mark.start()] if mark else text, stream='stdout')
            if mark:
                payload = mark[1]
                if self.shell == 'powershell' and ';' in payload:
                    code_s, _, cwd_s = payload.partition(';')
                    if self.started:
                        try:
                            self.exit_code = int(code_s)
                        except ValueError:
                            pass
                    payload = cwd_s
                self.cwd, self.started, self.ready, self.rev = payload, True, True, self.rev + 1
                text = text[mark.end():]
            else:
                text = ''
            self._next()

    def _next(self):
        if self.ready and self.queue:
            line, self.ready = self.queue.pop(0), False
            if line.strip():
                self._add('command', line, cwd=self.cwd)
            if self.shell == 'powershell':
                self.echo = line
            elif not line.isascii() or (line.strip() and not CMD_INTERACTIVE_FOR.search(line) and not line.rstrip().endswith('^')):
                # A batch file keeps UTF-8 intact and reports %errorlevel% without interfering with stdin or cd.
                marker = '@<nul set /p "=\x1b]axx_ec;%errorlevel%\x1b\\"\r\n'
                self.scratch.write_bytes(('@' + line + '\r\n' + marker).encode('utf-8'))
                line = f'call "{self.scratch}"'
            self._send(line)

    def _send(self, line):
        try:
            self.process.stdin.write(line.encode('utf-8') + b'\r\n')
        except OSError:
            raise ValueError('Esta consola ya se cerró. Abre otra.') from None

    def send(self, text):
        if not isinstance(text, str) or len(text) > 20000 or '\0' in text:
            raise ValueError('Ese texto no se puede ejecutar.')
        with self.lock:
            if self.process.poll() is not None:
                raise ValueError('Esta consola ya se cerró. Abre otra.')
            lines = text.replace('\r\n', '\n').rstrip('\n').split('\n')
            if self.ready or self.queue or len(lines) > 1 or not self.started:
                self.queue += lines + ([''] if len(lines) > 1 and self.shell == 'powershell' else [])
                self._next()
            else:  # a program is waiting for an answer
                self._add('input', lines[0])
                self._send(lines[0])

    def stop(self):
        """Ends what is running and leaves the console open, like Ctrl+C."""
        import psutil
        with self.lock:
            self.queue.clear()
            if self.ready or self.process.poll() is not None:
                return
            try:
                running = [p for p in psutil.Process(self.process.pid).children(recursive=True) if p.name().lower() != 'conhost.exe']
            except psutil.Error:
                running = []
            for child in running:
                try:
                    child.kill()
                except psutil.Error:
                    pass
            self._add('note', 'Detenido.')
            if not running:  # a loop of the shell itself: only a new shell stops it
                old, job = self.process, self.job
                self._start()
                threading.Thread(target=terminate_process_tree, args=(old, job), daemon=True).start()

    def read(self, since=0):
        with self.lock:
            return {'id': self.id, 'pid': self.process.pid, 'shell': self.shell, 'cwd': self.cwd, 'busy': not self.ready,
                    'open': self.process.poll() is None, 'exit_code': self.exit_code, 'cols': self.cols, 'rows': self.rows,
                    'backend': 'pipes', 'rev': self.rev, 'first': self.items[0]['seq'] if self.items else 0,
                    'items': [dict(i) for i in self.items if i['rev'] > since]}

    def close(self):
        terminate_process_tree(self.process, self.job)
        self.scratch.unlink(missing_ok=True)


class Terminal:
    """An opt-in VT stream. Never synthesize echo, history, prompts or newlines."""
    def __init__(self, shell, where, cols, rows):
        self.id, self.shell, self.cwd = uuid.uuid4().hex, shell, str(where)
        self.cols, self.rows = Console._clamp_size(cols, rows)
        self.rev, self.exit_code, self.ended = 0, None, False
        self.changed = threading.Condition()
        self.pending = queue.Queue(maxsize=64)
        self.frames = deque()
        self.length = 0
        env = owner_environment()
        env.update(TERM='xterm-256color', COLORTERM='truecolor')
        if shell == 'cmd':
            args = ['/D', '/K', 'chcp 65001>nul']
        else:
            # A parent running PowerShell 7 can pass modules incompatible with Windows PowerShell.
            env = {k: v for k, v in env.items() if k.upper() != 'PSMODULEPATH'}
            args = ['-NoLogo', '-NoProfile', '-NoExit', '-Command',
                    'if (Get-Command Set-PSReadLineOption -ErrorAction SilentlyContinue) '
                    '{ Set-PSReadLineOption -HistorySaveStyle SaveNothing }']
        try:
            from .conpty import PtyProcess
            self.process = PtyProcess([program(shell), *args], self.cwd, env, self.cols, self.rows)
        except (ImportError, AttributeError, OSError) as error:
            logging.getLogger(__name__).warning('ConPTY startup failed: %s', type(error).__name__)
            raise ValueError('Windows no pudo iniciar ConPTY. Verifica que admita terminales interactivas.') from error
        self.drained = threading.Event()
        for worker in (self._collect, self._write, self._wait):
            threading.Thread(target=worker, name='axx-pty' + worker.__name__, daemon=True).start()

    def _collect(self):
        decode = codecs.getincrementaldecoder('utf-8')('replace')
        try:
            while True:
                try:
                    data = os.read(self.process.reader, 16384)
                except OSError:
                    data = b''
                text = decode.decode(data, final=not data)
                if text:
                    with self.changed:
                        self.rev += 1
                        self.frames.append((self.rev, text))
                        self.length += len(text)
                        while self.length > 1048576 or len(self.frames) > 4096:
                            self.length -= len(self.frames.popleft()[1])
                        self.changed.notify_all()
                if not data:
                    break
        finally:
            os.close(self.process.reader)
            self.drained.set()

    def _write(self):
        try:
            while not self.process.done.is_set():
                try:
                    data = self.pending.get(timeout=.5)
                except queue.Empty:
                    continue
                while data:
                    data = data[os.write(self.process.writer, data):]
        except OSError:
            self.process.close()
        finally:
            os.close(self.process.writer)

    def _wait(self):
        code = self.process.wait()
        self.drained.wait()
        with self.changed:
            self.exit_code, self.ended = code, True
            self.changed.notify_all()

    def send(self, text):
        if not isinstance(text, str) or not 0 < len(text) <= 20000:
            raise ValueError('Entrada de terminal inválida.')
        if self.process.done.is_set():
            raise ValueError('Esta consola ya se cerró. Abre otra.')
        try:
            self.pending.put(text.encode('utf-8'), timeout=.5)
        except queue.Full:
            raise ValueError('La terminal no está leyendo el teclado.') from None

    def stop(self):
        self.send('\x03')

    def resize(self, cols, rows):
        c, r = Console._clamp_size(cols, rows)
        self.process.resize(c, r)
        self.cols, self.rows = c, r
        return {'id': self.id, 'cols': c, 'rows': r}

    def read(self, since=0, *, follow=False):
        with self.changed:
            if follow and since == self.rev and not self.ended:
                self.changed.wait(.25)
            first = self.frames[0][0] if self.frames else 1
            chunks, length, rev = [], 0, since
            if since < self.rev:
                for seq, text in self.frames:
                    if seq > since:
                        chunks.append(text)
                        length += len(text)
                        rev = seq
                        if length >= 65536:
                            break
            return {'id': self.id, 'pid': self.process.pid, 'shell': self.shell, 'cwd': self.cwd,
                    'open': not self.ended or rev < self.rev, 'exit_code': self.exit_code,
                    'cols': self.cols, 'rows': self.rows, 'backend': 'conpty', 'rev': rev, 'first': first,
                    'data': ''.join(chunks)}

    def close(self):
        self.process.close()


class ConsoleService:
    def __init__(self):
        self.lock, self.consoles = threading.Lock(), {}

    def listing(self):
        with self.lock:
            rows = list(self.consoles.values())
        return {'consoles': [{k: v for k, v in c.read(c.rev).items() if k not in ('items', 'data')} for c in rows]}

    def open(self, shell, path, *, terminal=False, cols=100, rows=30):
        where = folder(path or str(Path.home()))
        program(shell)
        with self.lock:
            if len(self.consoles) >= MAX_CONSOLES:
                raise ValueError(f'Ya tienes {MAX_CONSOLES} consolas abiertas. Cierra una.')
            console = Terminal(shell, where, cols, rows) if terminal else Console(shell, where)
            self.consoles[console.id] = console
        return console.read()

    def get(self, key) -> Console | Terminal:
        with self.lock:
            console = self.consoles.get(key)
        if console is None:
            raise ValueError('Esa consola ya se cerró. Abre otra.')
        return console

    def end(self, key):
        console = self.get(key)
        with self.lock:
            self.consoles.pop(key, None)
        console.close()
        return {'id': key, 'open': False}

    def window(self, key):
        """The same shell and folder in a Windows window, for programs that draw the whole screen."""
        console = self.get(key)
        subprocess.Popen([program(console.shell)], cwd=console.cwd, env=owner_environment(), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return {'id': key, 'window': True}

    def close(self):
        with self.lock:
            rows, self.consoles = list(self.consoles.values()), {}
        for console in rows:
            console.close()
