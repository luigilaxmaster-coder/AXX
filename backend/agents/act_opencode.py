"""Supervised delegation to the installed OpenCode. Its file policy is not an OS sandbox.

OpenCode runs with the owner's own user, so it never works on the Space folder itself: it gets a copy, with AXX's own
settings (files only, no shell, no web, nothing outside) and without whatever settings an Act may have left in the
Space. Only the files it wrote come back. It signs in with what the owner already configured in OpenCode.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree

from .console import owner_environment

MAX_FILE, MAX_FILES, TIMEOUT = 20_000_000, 2000, 600
PREFERRED = ('ollama-cloud/glm-5.3-flash', 'ollama-cloud/deepseek-v4.1-flash:1214', 'ollama-cloud/gemma4:31b')
SETTINGS = re.compile(r'opencode\.jsonc?', re.I)
RULES = [{'action': '*', 'resource': '*', 'effect': 'deny'},
         *({'action': a, 'resource': '*', 'effect': 'allow'} for a in ('read', 'edit', 'write', 'glob', 'grep', 'list')),
         *({'action': a, 'resource': r, 'effect': 'deny'} for a in ('edit', 'write') for r in ('.*', '.*/*', '**/.*', 'opencode.json*', '**/opencode.json*')),
         {'action': 'external_directory', 'resource': '*', 'effect': 'deny'}]
_models: tuple[float, list[str]] = (0.0, [])


class OpenCodeError(ValueError):
    pass


def executable() -> str:
    found = shutil.which('opencode')
    if not found:
        raise OpenCodeError('OpenCode no está instalado en este PC.')
    path = Path(found)
    if path.suffix.lower() == '.exe':
        return str(path)
    # Never through the .cmd launcher: cmd.exe would read the task text as commands.
    for inner in ('@opencode/cli/bin/opencode.exe', 'opencode-ai/bin/opencode.exe'):
        if (path.parent / 'node_modules' / inner).is_file():
            return str(path.parent / 'node_modules' / inner)
    raise OpenCodeError('No se encontró el programa de OpenCode.')


def _ask(*args) -> str:
    done = subprocess.run([executable(), *args], capture_output=True, timeout=60, env=_environment(), stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return done.stdout.decode('utf-8', 'replace')


def _environment():
    allowed = {'SYSTEMROOT', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA',
               'HOME', 'TEMP', 'TMP', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PATH', 'PATHEXT', 'PROCESSOR_ARCHITECTURE'}
    return {k: v for k, v in owner_environment().items() if k.upper() in allowed}


def models() -> list[str]:
    """Ollama Cloud and OpenCode's own free models. His ChatGPT and Claude plans, and Kimi, stay out: those are his to spend."""
    global _models
    if time.monotonic() - _models[0] > 600 or not _models[1]:
        rows = [m.strip() for m in _ask('models').splitlines()]
        _models = (time.monotonic(), [m for m in rows if re.fullmatch(r'ollama-cloud/[\w.:-]+|opencode/[\w.-]+-free', m) and 'kimi' not in m])
    return _models[1]


def _files(root: Path):
    for folder, inner, names in os.walk(root):
        here = Path(folder)
        inner[:] = [d for d in inner if not d.startswith('.') and d != 'node_modules' and not (here / d).is_symlink() and not (here / d).is_junction()]
        for name in names:
            path = here / name
            if (not name.startswith('.') and not SETTINGS.fullmatch(name) and not path.is_symlink()
                    and path.is_file() and path.stat().st_nlink == 1 and path.stat().st_size <= MAX_FILE):
                yield path.relative_to(root), path


def run(task: str, ws: Path, *, model: str = '', stopped=lambda: False, timeout: float = TIMEOUT, settings: dict | None = None) -> dict:
    if not isinstance(task, str) or not 1 <= len(task.strip()) <= 12000:
        raise OpenCodeError('Escribe en "task" lo que OpenCode debe hacer.')
    if not re.match(r'(opencode )?v?2\.', _ask('--version').strip()):
        raise OpenCodeError('AXX necesita OpenCode 2: actualízalo para que los Acts puedan usarlo.')
    if settings is None:
        available = models()
        model = model or next((m for m in PREFERRED if m in available), available[0] if available else '')
        if model not in available:
            raise OpenCodeError('Ese modelo no está disponible aquí. Usa helpers para ver la lista.')
    with tempfile.TemporaryDirectory(prefix='axx-opencode-', ignore_cleanup_errors=True) as folder:
        desk, before = Path(folder).resolve(), {}
        for count, (name, path) in enumerate(_files(ws)):
            if count >= MAX_FILES:
                break
            (desk / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, desk / name)
            before[name] = hashlib.sha256((desk / name).read_bytes()).hexdigest()
        (desk / 'opencode.json').write_text(json.dumps({'permissions': RULES, **(settings or {})}), encoding='utf-8')
        process, job = spawn_managed_process([executable(), 'run', '--standalone', '--archived', '--format', 'json', '-m', model, '--', task.strip()],
                                             cwd=str(desk), env=_environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        said, steps, cost, failed = [], [], [0.0], []

        def collect():
            for raw in process.stdout:
                try:
                    event = json.loads(raw)
                    part = event.get('part') or {}
                    if event['type'] == 'text':
                        said.append(str(part.get('text') or ''))
                    elif event['type'] == 'tool_use':
                        steps.append({'tool': str(part.get('tool'))[:40], 'ok': (part.get('state') or {}).get('status') == 'completed'})
                    elif event['type'] == 'step_finish':
                        cost[0] += float(part.get('cost') or 0)
                    elif event['type'] == 'error':
                        failed.append(json.dumps(event.get('error'), ensure_ascii=False)[:400])
                except (ValueError, KeyError, TypeError, AttributeError):
                    failed.append(raw.decode('utf-8', 'replace').strip()[:400])
        reader = threading.Thread(target=collect, daemon=True)
        reader.start()
        began, ended = time.monotonic(), 'exit'
        while process.poll() is None:
            if stopped() or time.monotonic() - began > timeout:
                ended = 'stopped' if stopped() else 'timeout'
                break
            time.sleep(.2)
        terminate_process_tree(process, job)
        reader.join(3)
        if ended == 'exit' and not said and not steps:
            raise OpenCodeError('OpenCode no respondió: ' + (' '.join(failed)[-400:] or f'código {process.returncode}'))
        if ended != 'exit' or process.returncode != 0 or failed:
            raise OpenCodeError('OpenCode no completó el trabajo. La copia se descartó.')
        changed = []
        for name, path in list(_files(desk))[:MAX_FILES]:
            data = path.read_bytes()
            target = (ws / name).resolve()
            if hashlib.sha256(data).hexdigest() != before.get(name):
                if target != ws.resolve() / name or not target.is_relative_to(ws.resolve()):
                    raise OpenCodeError('Destino de OpenCode fuera del Space.')
                if target.exists() and (not target.is_file() or target.stat().st_nlink != 1
                                        or target.stat().st_size > MAX_FILE or hashlib.sha256(target.read_bytes()).hexdigest() != before.get(name)):
                    raise OpenCodeError('El archivo cambió mientras OpenCode trabajaba.')
                if name in before and not target.exists():
                    raise OpenCodeError('El archivo ya no existe.')
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                changed.append(name.as_posix())
    return {'answer': '\n'.join(said)[-6000:], 'model': model, 'files': changed[:200], 'steps': steps[-30:], 'ended': ended, 'usd': round(cost[0], 6)}
