"""Bounded, verified project snapshots for explicit Space transfers.

Large projects use block manifests (per-block SHA-256) with bounded size and
entry limits, disk-space admission checks, and resumable verified copies.
The manifest digest stays compatible with the original schema so previously
stored resources continue to verify.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil

MAX_BYTES = 512 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 4096
BLOCK_SIZE = 4 * 1024 * 1024
RESERVED_FREE_BYTES = 256 * 1024 * 1024
EXCLUDED = {'.git', 'node_modules', '__pycache__', 'credentials', 'secrets', 'venv', 'target'}
SECRET_SUFFIXES = ('.pem', '.key', '.pfx', '.p12', '.kdbx')


def _safe_entry(path):
    stat = path.lstat()
    if path.is_symlink() or getattr(stat, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Linked project entries are prohibited')


def _digest_entries(entries):
    minimal = []
    for entry in entries:
        item = {'path': entry['path'], 'kind': entry['kind']}
        if entry['kind'] == 'file':
            item['sha256'] = entry['sha256']
        minimal.append(item)
    return hashlib.sha256(json.dumps(minimal, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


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
                blocks = []
                file_size = 0
                with path.open('rb') as stream:
                    while True:
                        chunk = stream.read(BLOCK_SIZE)
                        if not chunk:
                            break
                        file_size += len(chunk)
                        total += len(chunk)
                        if file_size > MAX_FILE_BYTES:
                            raise ValueError('Project file exceeds byte limit')
                        if total > MAX_BYTES:
                            raise ValueError('Project exceeds byte limit')
                        h.update(chunk)
                        blocks.append({'offset': file_size - len(chunk), 'length': len(chunk),
                                       'sha256': hashlib.sha256(chunk).hexdigest()})
                entries.append({'path': rel, 'kind': 'file', 'sha256': h.hexdigest(),
                                'size': file_size, 'blocks': blocks})
            else:
                raise ValueError('Unsupported project entry')
    visit(root)
    return {'schema_version': '2', 'block_size': BLOCK_SIZE, 'entries': entries,
            'sha256': _digest_entries(entries), 'bytes': total, 'excluded_count': excluded}


def ensure_free_space(destination_parent, required_bytes):
    probe = Path(destination_parent).absolute()
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < int(required_bytes) + RESERVED_FREE_BYTES:
        raise ValueError('Insufficient free space for project transfer')


def copy_snapshot(source, destination, expected, *, progress=None, resume=False):
    source, destination = Path(source).resolve(), Path(destination).absolute()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Overlapping project paths are prohibited')
    if snapshot(source)['sha256'] != expected['sha256']:
        raise ValueError('Source project changed')
    ensure_free_space(destination.parent, expected.get('bytes', 0))
    created = False
    if destination.exists():
        if not resume or not destination.is_dir() or destination.is_symlink():
            raise ValueError('Destination already exists')
    else:
        destination.mkdir(exist_ok=False)
        created = True
    try:
        total_bytes = int(expected.get('bytes', 0))
        copied = 0
        for entry in expected['entries']:
            rel = Path(entry['path'])
            if rel.is_absolute() or '..' in rel.parts:
                raise ValueError('Invalid project entry')
            origin = source / rel
            for parent in (origin, *origin.parents):
                _safe_entry(parent)
                if parent == source:
                    break
            out = destination / rel
            if entry['kind'] == 'directory':
                if resume:
                    out.mkdir(exist_ok=True)
                else:
                    out.mkdir()
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            expected_sha = entry['sha256']
            expected_size = entry.get('size')
            blocks = entry.get('blocks')
            if resume and out.is_file() and not out.is_symlink() and out.stat().st_size == expected_size:
                if hashlib.sha256(out.read_bytes()).hexdigest() == expected_sha:
                    copied += out.stat().st_size
                    if progress:
                        progress(copied, total_bytes)
                    continue
            start_offset = 0
            if resume and out.is_file() and not out.is_symlink() and blocks:
                current_size = out.stat().st_size
                if current_size <= (expected_size if expected_size is not None else current_size):
                    prefix_ok = True
                    offset = 0
                    with out.open('rb') as existing:
                        for block in blocks:
                            if offset + block['length'] > current_size:
                                break
                            chunk = existing.read(block['length'])
                            if len(chunk) != block['length'] or hashlib.sha256(chunk).hexdigest() != block['sha256']:
                                prefix_ok = False
                                break
                            offset += len(chunk)
                    if prefix_ok:
                        start_offset = offset
                    else:
                        out.unlink()
                else:
                    out.unlink()
            elif out.exists():
                if out.is_symlink() or not out.is_file():
                    raise ValueError('Invalid project destination')
                out.unlink()
            if start_offset == 0 and out.exists():
                out.unlink()
            if blocks:
                with origin.open('rb') as inp, out.open('ab' if start_offset else 'xb') as output:
                    inp.seek(start_offset)
                    written = start_offset
                    for block in blocks:
                        if block['offset'] + block['length'] <= start_offset:
                            continue
                        chunk = inp.read(block['length'])
                        if len(chunk) != block['length'] or hashlib.sha256(chunk).hexdigest() != block['sha256']:
                            raise ValueError('Project block verification failed')
                        output.write(chunk)
                        written += len(chunk)
                        copied += len(chunk)
                        if written > MAX_FILE_BYTES:
                            raise ValueError('Project file exceeds byte limit')
                        if copied > MAX_BYTES:
                            raise ValueError('Project exceeds byte limit')
                        if progress:
                            progress(copied, total_bytes)
            else:
                with origin.open('rb') as inp, out.open('ab' if start_offset else 'xb') as output:
                    written = start_offset
                    while True:
                        chunk = inp.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        copied += len(chunk)
                        if written > MAX_FILE_BYTES or copied > MAX_BYTES:
                            raise ValueError('Project exceeds byte limit')
                        output.write(chunk)
                        if progress:
                            progress(copied, total_bytes)
            if hashlib.sha256(out.read_bytes()).hexdigest() != expected_sha:
                raise ValueError('Project file hash mismatch')
        copied_snapshot = snapshot(destination)
        if copied_snapshot['sha256'] != expected['sha256'] or snapshot(source)['sha256'] != expected['sha256']:
            raise ValueError('Project changed during copy')
    except Exception:
        if created:
            shutil.rmtree(destination, ignore_errors=True)
        raise


def remove_created_directory(path, root):
    path, root = Path(path).absolute(), Path(root).resolve()
    if path.parent.resolve() != root or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ValueError('Invalid generated directory')
    shutil.rmtree(path)
