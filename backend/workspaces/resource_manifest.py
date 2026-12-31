"""Bounded, verified project snapshots for explicit Space transfers.

Large projects use block manifests (per-block SHA-256) with bounded size and
entry limits, disk-space admission checks, and resumable verified copies.
The manifest digest stays compatible with the original schema so previously
stored resources continue to verify.

Resumable copies never write into the final destination path directly: each
file is written to an owned ``.axxpart`` temporary sibling, verified block by
block and whole-file incrementally, then published with ``os.replace``. Only
owned temporary files are truncated back to the last verified block boundary.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

MAX_BYTES = 512 * 1024 * 1024
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 4096
BLOCK_SIZE = 4 * 1024 * 1024
RESERVED_FREE_BYTES = 256 * 1024 * 1024
EXCLUDED = {'.git', 'node_modules', '__pycache__', 'credentials', 'secrets', 'venv', 'target'}
SECRET_SUFFIXES = ('.pem', '.key', '.pfx', '.p12', '.kdbx')
PARTIAL_SUFFIX = '.axxpart'
_READ_CHUNK = 1024 * 1024
_REPARSE_POINT = 0x400
_HEX = frozenset('0123456789abcdef')


class TransferCancelled(Exception):
    """Raised when an authorized transfer cancellation is requested."""


def _is_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    if getattr(info, 'st_file_attributes', 0) & _REPARSE_POINT:
        return True
    try:
        return bool(path.is_junction())
    except (OSError, AttributeError):
        return False


def _safe_entry(path: Path) -> None:
    if _is_link(path):
        raise ValueError('Linked project entries are prohibited')


def _is_hex64(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(ch in _HEX for ch in value)


def _validate_rel_path(raw) -> list[str]:
    if not isinstance(raw, str) or not raw or len(raw) > 1024:
        raise ValueError('Invalid project entry')
    if raw.startswith('/') or '\\' in raw or ':' in raw or '\x00' in raw:
        raise ValueError('Invalid project entry')
    parts = raw.split('/')
    if any(not part or part in ('.', '..') for part in parts):
        raise ValueError('Invalid project entry')
    return parts


def _digest_entries(entries):
    minimal = []
    for entry in entries:
        item = {'path': entry['path'], 'kind': entry['kind']}
        if entry['kind'] == 'file':
            item['sha256'] = entry['sha256']
        minimal.append(item)
    return hashlib.sha256(json.dumps(minimal, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _describe_file(path: Path, rel: str) -> dict:
    _safe_entry(path)
    if not path.is_file():
        raise ValueError('Project file required')
    digest = hashlib.sha256()
    blocks = []
    size = 0
    with path.open('rb') as stream:
        while True:
            chunk = stream.read(BLOCK_SIZE)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise ValueError('Project file exceeds byte limit')
            digest.update(chunk)
            blocks.append({'offset': size - len(chunk), 'length': len(chunk),
                           'sha256': hashlib.sha256(chunk).hexdigest()})
    return {'path': rel, 'kind': 'file', 'sha256': digest.hexdigest(), 'size': size,
            'block_size': BLOCK_SIZE, 'blocks': blocks}


def describe_file(path, rel=None) -> dict:
    """Return a bounded block-manifest entry for a single regular file."""
    path = Path(path)
    return _describe_file(path, rel if rel is not None else path.name)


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
                entry = _describe_file(path, rel)
                total += entry['size']
                if total > MAX_BYTES:
                    raise ValueError('Project exceeds byte limit')
                entries.append(entry)
            else:
                raise ValueError('Unsupported project entry')

    visit(root)
    return {'schema_version': '2', 'block_size': BLOCK_SIZE, 'entries': entries,
            'sha256': _digest_entries(entries), 'bytes': total, 'excluded_count': excluded}


def ensure_free_space(destination_parent, required_bytes):
    if type(required_bytes) is not int or required_bytes < 0:
        raise ValueError('Invalid required free space')
    probe = Path(destination_parent).absolute()
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    if free < required_bytes + RESERVED_FREE_BYTES:
        raise ValueError('Insufficient free space for project transfer')


def _validate_entry(entry, seen, total, block_size):
    if not isinstance(entry, dict):
        raise ValueError('Invalid project manifest entry')
    rel = entry.get('path')
    _validate_rel_path(rel)
    key = rel.casefold()
    if key in seen:
        raise ValueError('Duplicate project entry')
    seen.add(key)
    kind = entry.get('kind')
    if kind == 'directory':
        return total, False
    if kind != 'file':
        raise ValueError('Invalid project entry kind')
    if not _is_hex64(entry.get('sha256')):
        raise ValueError('Invalid project file digest')
    has_size = 'size' in entry and entry['size'] is not None
    if not has_size:
        if entry.get('blocks') is not None:
            raise ValueError('Invalid project block manifest')
        return total, False
    size = entry.get('size')
    if type(size) is not int or size < 0 or size > MAX_FILE_BYTES:
        raise ValueError('Invalid project file size')
    total += size
    if total > MAX_BYTES:
        raise ValueError('Project exceeds byte limit')
    blocks = entry.get('blocks')
    if blocks is not None:
        if not isinstance(blocks, list):
            raise ValueError('Invalid project block manifest')
        if size == 0:
            if blocks:
                raise ValueError('Invalid project block manifest')
            return total, True
        if not blocks or len(blocks) > (size + block_size - 1) // block_size:
            raise ValueError('Invalid project block manifest')
        offset = 0
        for block in blocks:
            if not isinstance(block, dict):
                raise ValueError('Invalid project block manifest')
            b_offset, b_length = block.get('offset'), block.get('length')
            if type(b_offset) is not int or type(b_length) is not int:
                raise ValueError('Invalid project block manifest')
            if b_offset != offset or b_length <= 0 or b_length > block_size:
                raise ValueError('Invalid project block manifest')
            if b_offset + b_length > size or not _is_hex64(block.get('sha256')):
                raise ValueError('Invalid project block manifest')
            offset += b_length
        if offset != size:
            raise ValueError('Invalid project block manifest')
    return total, True


def validate_manifest(expected):
    """Validate manifest structure, limits, offsets, lengths and digest."""
    if not isinstance(expected, dict):
        raise ValueError('Invalid project manifest')
    entries = expected.get('entries')
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise ValueError('Invalid project manifest entries')
    block_size = expected.get('block_size', BLOCK_SIZE)
    if type(block_size) is not int or block_size <= 0 or block_size > MAX_FILE_BYTES:
        raise ValueError('Invalid project block size')
    total, complete_sizes, seen = 0, True, set()
    for entry in entries:
        total, has_size = _validate_entry(entry, seen, total, block_size)
        complete_sizes = complete_sizes and has_size
    declared_sha = expected.get('sha256')
    if not _is_hex64(declared_sha) or declared_sha != _digest_entries(entries):
        raise ValueError('Project manifest digest mismatch')
    declared_bytes = expected.get('bytes')
    if type(declared_bytes) is not int or declared_bytes < 0 or declared_bytes > MAX_BYTES:
        raise ValueError('Invalid project manifest bytes')
    if complete_sizes and declared_bytes != total:
        raise ValueError('Project manifest bytes mismatch')
    return expected


def _validate_no_links(path: Path) -> None:
    absolute = Path(os.path.abspath(path))
    resolved = absolute.resolve()
    if os.path.normcase(str(absolute)) != os.path.normcase(str(resolved)):
        raise ValueError('Linked destination path is prohibited')
    if absolute.exists() or _is_link(absolute):
        _safe_entry(absolute)


def _assert_safe_components(root: Path, target: Path) -> None:
    root = Path(os.path.abspath(root))
    target = Path(os.path.abspath(target))
    if not target.is_relative_to(root):
        raise ValueError('Destination outside authorized root')
    _validate_no_links(root)
    if not root.is_dir():
        raise ValueError('Invalid destination root')
    cur = root
    for part in target.relative_to(root).parts:
        cur = cur / part
        if cur.exists() or _is_link(cur):
            _safe_entry(cur)


def _ensure_parent_dirs(root, path: Path) -> None:
    if root is not None:
        rel = path.relative_to(root)
        cur = root
        for part in rel.parts:
            cur = cur / part
            if cur.exists() or _is_link(cur):
                _safe_entry(cur)
                if not cur.is_dir():
                    raise ValueError('Invalid project destination')
            else:
                cur.mkdir()
                _safe_entry(cur)
    else:
        if path.exists() or _is_link(path):
            _validate_no_links(path)
            if _is_link(path) or not path.is_dir():
                raise ValueError('Invalid project destination')
        else:
            path.mkdir(parents=True, exist_ok=True)
            _validate_no_links(path)


def _hash_file(path: Path):
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(_READ_CHUNK), b''):
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _scan_partial(partial: Path, entry: dict):
    """Verify the owned temporary prefix and truncate to the last valid block."""
    blocks = entry.get('blocks') or []
    expected_size = entry.get('size')
    hasher = hashlib.sha256()
    valid_end = 0
    with partial.open('r+b') as stream:
        current_size = os.fstat(stream.fileno()).st_size
        if expected_size is not None and current_size > expected_size:
            stream.truncate(expected_size)
            current_size = expected_size
        for block in blocks:
            end = block['offset'] + block['length']
            if end > current_size:
                break
            chunk = stream.read(block['length'])
            if len(chunk) != block['length'] or hashlib.sha256(chunk).hexdigest() != block['sha256']:
                break
            hasher.update(chunk)
            valid_end = end
        if current_size != valid_end:
            stream.truncate(valid_end)
        stream.flush()
    return valid_end, hasher


def _copy_file(source_file, out, entry, *, destination_root=None, resume=False,
               cancel=None, on_reused=None, on_copied=None):
    _safe_entry(source_file)
    if not source_file.is_file():
        raise ValueError('Invalid project source')
    root = Path(os.path.abspath(destination_root)) if destination_root is not None else None
    if root is not None:
        _assert_safe_components(root, out)
    else:
        _validate_no_links(out.parent) if out.parent.exists() else None
    _ensure_parent_dirs(root, out.parent)
    expected_size = entry.get('size')
    expected_sha = entry['sha256']
    blocks = entry.get('blocks') or []

    if out.exists() or _is_link(out):
        if not resume:
            raise ValueError('Destination already exists')
        if _is_link(out) or not out.is_file():
            raise ValueError('Invalid project destination')
        size, digest = _hash_file(out)
        if digest == expected_sha and (expected_size is None or size == expected_size):
            if on_reused:
                on_reused(size)
            return size, 0, True
        raise ValueError('Destination file conflict')

    part = out.with_name(out.name + PARTIAL_SUFFIX)
    if _is_link(part) or (part.exists() and not part.is_file()):
        raise ValueError('Invalid project temporary file')
    if not resume and part.exists():
        part.unlink()

    file_hasher = hashlib.sha256()
    start_offset = 0
    reused = 0
    if resume and part.exists() and blocks:
        start_offset, file_hasher = _scan_partial(part, entry)
        reused = start_offset
        if on_reused and reused:
            on_reused(reused)
    elif part.exists():
        with part.open('r+b') as stream:
            stream.truncate(0)
        start_offset = 0

    written = start_offset
    try:
        with source_file.open('rb') as source_stream:
            output = part.open('r+b') if part.exists() else part.open('xb')
            with output:
                output.seek(start_offset)
                output.truncate(start_offset)
                if blocks:
                    source_stream.seek(start_offset)
                    for block in blocks:
                        if block['offset'] + block['length'] <= start_offset:
                            continue
                        if cancel and cancel():
                            raise TransferCancelled('Project transfer cancelled')
                        if block['offset'] != written:
                            raise ValueError('Invalid project block manifest')
                        chunk = source_stream.read(block['length'])
                        if len(chunk) != block['length'] or hashlib.sha256(chunk).hexdigest() != block['sha256']:
                            raise ValueError('Project block verification failed')
                        if written + len(chunk) > MAX_FILE_BYTES:
                            raise ValueError('Project file exceeds byte limit')
                        output.write(chunk)
                        file_hasher.update(chunk)
                        written += len(chunk)
                        if on_copied:
                            on_copied(len(chunk))
                else:
                    while True:
                        if cancel and cancel():
                            raise TransferCancelled('Project transfer cancelled')
                        chunk = source_stream.read(_READ_CHUNK)
                        if not chunk:
                            break
                        if written + len(chunk) > MAX_FILE_BYTES:
                            raise ValueError('Project file exceeds byte limit')
                        output.write(chunk)
                        file_hasher.update(chunk)
                        written += len(chunk)
                        if on_copied:
                            on_copied(len(chunk))
                output.flush()
        copied = written - start_offset
        if expected_size is not None and written != expected_size:
            raise ValueError('Project file hash mismatch')
        if file_hasher.hexdigest() != expected_sha:
            raise ValueError('Project file hash mismatch')
        if root is not None:
            _assert_safe_components(root, out)
        elif out.parent.exists():
            _validate_no_links(out.parent)
        if out.exists() or _is_link(out):
            raise ValueError('Destination file conflict')
        os.replace(part, out)
        if _is_link(out) or not out.is_file():
            raise ValueError('Invalid project destination')
        return reused, copied, False
    except TransferCancelled:
        raise
    except Exception:
        try:
            if part.exists() and not _is_link(part):
                part.unlink()
        except OSError:
            pass
        raise


def copy_snapshot(source, destination, expected, *, progress=None, progress_detail=None,
                  resume=False, destination_root=None, cancel=None):
    """Copy a project using verified blocks, resumable temp files and atomic publish."""
    validate_manifest(expected)
    source, destination = Path(source), Path(destination)
    _safe_entry(source)
    if not source.is_dir():
        raise ValueError('Project directory required')
    abs_source = Path(os.path.abspath(source))
    abs_dest = Path(os.path.abspath(destination))
    if abs_dest.is_relative_to(abs_source) or abs_source.is_relative_to(abs_dest):
        raise ValueError('Overlapping project paths are prohibited')
    root = None
    if destination_root is not None:
        root = Path(os.path.abspath(destination_root))
        _assert_safe_components(root, abs_dest)
    elif abs_dest.parent.exists():
        _validate_no_links(abs_dest.parent)
    if snapshot(source)['sha256'] != expected['sha256']:
        raise ValueError('Source project changed')
    ensure_free_space(abs_dest.parent if abs_dest.parent.exists() else source.parent,
                      expected.get('bytes', 0))
    created = False
    if destination.exists() or _is_link(destination):
        if _is_link(destination) or not destination.is_dir():
            raise ValueError('Invalid project destination')
        if not resume:
            raise ValueError('Destination already exists')
    else:
        _ensure_parent_dirs(root, destination.parent)
        destination.mkdir(exist_ok=False)
        created = True

    state = {'done': 0, 'reused': 0, 'copied': 0, 'total': int(expected.get('bytes', 0))}

    def emit():
        if progress:
            progress(state['done'], state['total'])
        if progress_detail:
            progress_detail(dict(state))

    def add_reused(count):
        state['reused'] += count
        state['done'] += count
        emit()

    def add_copied(count):
        state['copied'] += count
        state['done'] += count
        emit()

    emit()
    try:
        for entry in expected['entries']:
            rel = Path(*entry['path'].split('/'))
            out = destination / rel
            if root is not None:
                _assert_safe_components(root, out)
            if entry['kind'] == 'directory':
                if out.exists() or _is_link(out):
                    _safe_entry(out)
                    if not out.is_dir():
                        raise ValueError('Invalid project destination')
                    if not resume:
                        raise ValueError('Destination already exists')
                else:
                    _ensure_parent_dirs(root, out.parent)
                    out.mkdir()
                    _safe_entry(out)
                continue
            _copy_file(source / rel, out, entry, destination_root=root, resume=resume,
                       cancel=cancel, on_reused=add_reused, on_copied=add_copied)
        if snapshot(destination)['sha256'] != expected['sha256']:
            raise ValueError('Project changed during copy')
        if snapshot(source)['sha256'] != expected['sha256']:
            raise ValueError('Project changed during copy')
    except TransferCancelled:
        raise
    except Exception:
        if created:
            shutil.rmtree(destination, ignore_errors=True)
        raise
    return {'bytes_total': state['total'], 'bytes_reused': state['reused'],
            'bytes_copied': state['copied']}


def copy_file_verified(source_file, destination_file, entry, *, progress=None,
                       progress_detail=None, resume=False, destination_root=None, cancel=None):
    """Copy a single regular file with the same verified/resumable semantics."""
    if not isinstance(entry, dict) or entry.get('kind') != 'file':
        raise ValueError('Invalid project file entry')
    _validate_entry(entry, set(), 0, block_size_for(entry))
    source_file, destination_file = Path(source_file), Path(destination_file)
    abs_source = Path(os.path.abspath(source_file))
    abs_dest = Path(os.path.abspath(destination_file))
    if abs_dest.is_relative_to(abs_source) or abs_source.is_relative_to(abs_dest):
        raise ValueError('Overlapping project paths are prohibited')
    state = {'done': 0, 'reused': 0, 'copied': 0, 'total': int(entry.get('size') or 0)}

    def emit():
        if progress:
            progress(state['done'], state['total'])
        if progress_detail:
            progress_detail(dict(state))

    def add_reused(count):
        state['reused'] += count
        state['done'] += count
        emit()

    def add_copied(count):
        state['copied'] += count
        state['done'] += count
        emit()

    emit()
    root = Path(os.path.abspath(destination_root)) if destination_root is not None else None
    _copy_file(source_file, abs_dest, entry, destination_root=root, resume=resume,
               cancel=cancel, on_reused=add_reused, on_copied=add_copied)
    return {'bytes_total': state['total'], 'bytes_reused': state['reused'],
            'bytes_copied': state['copied']}


def block_size_for(entry):
    declared = entry.get('block_size') if isinstance(entry, dict) else None
    if type(declared) is int and 0 < declared <= MAX_FILE_BYTES:
        return declared
    return BLOCK_SIZE


def remove_created_directory(path, root):
    path, root = Path(path).absolute(), Path(root).resolve()
    if path.parent.resolve() != root or _is_link(path):
        raise ValueError('Invalid generated directory')
    shutil.rmtree(path)
