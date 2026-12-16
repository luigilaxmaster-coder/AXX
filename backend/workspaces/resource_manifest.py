"""Bounded, verified project snapshots for explicit Space transfers."""
import hashlib
import json
import os
from pathlib import Path
import shutil

MAX_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 512
EXCLUDED = {'.git', 'node_modules', '__pycache__', 'credentials', 'secrets', 'venv', 'target'}
SECRET_SUFFIXES = ('.pem', '.key', '.pfx', '.p12', '.kdbx')


def _safe_entry(path):
    stat = path.lstat()
    if path.is_symlink() or getattr(stat, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Linked project entries are prohibited')


def snapshot(root):
    root = Path(root)
    _safe_entry(root)
    if not root.is_dir():
        raise ValueError('Project directory required')
    entries, excluded, total, visited = [], 0, 0, 0
    def visit(folder):
        nonlocal excluded, total, visited
        for path in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
            visited += 1
            if visited > MAX_ENTRIES:
                raise ValueError('Project exceeds entry limit')
            name = path.name.casefold()
            if name.startswith('.') or name in EXCLUDED or name.endswith(SECRET_SUFFIXES):
                excluded += 1
                continue
            _safe_entry(path)
            rel = path.relative_to(root).as_posix()
            if path.is_dir():
                entries.append({'path': rel, 'kind': 'directory'})
                visit(path)
            elif path.is_file():
                h = hashlib.sha256()
                with path.open('rb') as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise ValueError('Project exceeds byte limit')
                        h.update(chunk)
                entries.append({'path': rel, 'kind': 'file', 'sha256': h.hexdigest()})
            else:
                raise ValueError('Unsupported project entry')
    visit(root)
    digest = hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'entries': entries, 'sha256': digest, 'bytes': total, 'excluded_count': excluded}


def copy_snapshot(source, destination, expected):
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Overlapping project paths are prohibited')
    if snapshot(source)['sha256'] != expected['sha256']:
        raise ValueError('Source project changed')
    destination.mkdir(exist_ok=False)
    try:
        for entry in expected['entries']:
            rel = Path(entry['path'])
            origin = source / rel
            for parent in (origin, *origin.parents):
                _safe_entry(parent)
                if parent == source:
                    break
            out = destination / rel
            if entry['kind'] == 'directory':
                out.mkdir()
            else:
                with origin.open('rb') as inp, out.open('xb') as output:
                    size = 0
                    for chunk in iter(lambda: inp.read(1024 * 1024), b''):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise ValueError('Project file exceeds byte limit')
                        output.write(chunk)
        copied = snapshot(destination)
        if copied['sha256'] != expected['sha256'] or snapshot(source)['sha256'] != expected['sha256']:
            raise ValueError('Project changed during copy')
    except Exception:
        shutil.rmtree(destination)
        raise


def remove_created_directory(path, root):
    path, root = Path(path).absolute(), Path(root).resolve()
    if path.parent.resolve() != root or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ValueError('Invalid generated directory')
    shutil.rmtree(path)
