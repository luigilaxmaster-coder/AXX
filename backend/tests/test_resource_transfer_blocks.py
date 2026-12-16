import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.workspaces import resource_manifest as rm


def _project(root: Path):
    root.mkdir()
    (root / 'a.txt').write_text('abcdefghij', encoding='utf-8')
    (root / 'nested').mkdir()
    (root / 'nested' / 'b.txt').write_text('0123456789ABCDEF', encoding='utf-8')
    return root


def test_snapshot_block_manifest_and_legacy_digest(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    assert manifest['schema_version'] == '2'
    assert manifest['block_size'] == 4
    a = next(e for e in manifest['entries'] if e['path'] == 'a.txt')
    assert a['size'] == 10
    assert len(a['blocks']) == 3
    assert [b['length'] for b in a['blocks']] == [4, 4, 2]
    for block in a['blocks']:
        data = (source / 'a.txt').read_bytes()[block['offset']:block['offset'] + block['length']]
        assert hashlib.sha256(data).hexdigest() == block['sha256']
    # Digest remains the original path/kind/sha256 formula for stored resources.
    legacy_entries = []
    for entry in manifest['entries']:
        item = {'path': entry['path'], 'kind': entry['kind']}
        if entry['kind'] == 'file':
            item['sha256'] = entry['sha256']
        legacy_entries.append(item)
    expected_digest = hashlib.sha256(json.dumps(
        legacy_entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    assert manifest['sha256'] == expected_digest


def test_copy_progress_blocks_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    destination = tmp_path / 'copy'
    progress = []
    rm.copy_snapshot(source, destination, manifest, progress=lambda copied, total: progress.append((copied, total)))
    assert (destination / 'a.txt').read_text(encoding='utf-8') == 'abcdefghij'
    assert (destination / 'nested' / 'b.txt').read_text(encoding='utf-8') == '0123456789ABCDEF'
    assert progress[-1][0] == progress[-1][1] == manifest['bytes']

    # Simulate interruption: pre-create the destination with a verified block prefix.
    resumed = tmp_path / 'resumed'
    resumed.mkdir()
    (resumed / 'a.txt').write_bytes(b'abcd')
    progress2 = []
    rm.copy_snapshot(source, resumed, manifest, progress=lambda c, t: progress2.append(c), resume=True)
    assert (resumed / 'a.txt').read_text(encoding='utf-8') == 'abcdefghij'
    assert (resumed / 'nested' / 'b.txt').read_text(encoding='utf-8') == '0123456789ABCDEF'
    # Prefix block was reused rather than recopied.
    assert progress2 and progress2[0] == 4


def test_copy_rejects_corrupted_block_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    target = next(e for e in manifest['entries'] if e['path'] == 'a.txt')
    target['blocks'][1]['sha256'] = '0' * 64
    with pytest.raises(ValueError, match='block verification failed'):
        rm.copy_snapshot(source, tmp_path / 'copy', manifest)


def test_disk_space_admission_blocks_copy_before_creating_destination(tmp_path, monkeypatch):
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    monkeypatch.setattr(rm.shutil, 'disk_usage', lambda _path: SimpleNamespace(free=1024))
    destination = tmp_path / 'copy'
    with pytest.raises(ValueError, match='Insufficient free space'):
        rm.copy_snapshot(source, destination, manifest)
    assert not destination.exists()


def test_project_limits_are_bounded(tmp_path, monkeypatch):
    source = tmp_path / 'project'
    source.mkdir()
    for index in range(5):
        (source / f'f{index}.txt').write_text('x', encoding='utf-8')
    monkeypatch.setattr(rm, 'MAX_ENTRIES', 4)
    with pytest.raises(ValueError, match='entry limit'):
        rm.snapshot(source)
    monkeypatch.setattr(rm, 'MAX_ENTRIES', 4096)
    monkeypatch.setattr(rm, 'MAX_FILE_BYTES', 0)
    with pytest.raises(ValueError, match='file exceeds byte limit'):
        rm.snapshot(source)


def test_large_entry_count_above_legacy_limit_is_supported(tmp_path):
    source = tmp_path / 'many'
    source.mkdir()
    for index in range(513):
        (source / f'f{index:04d}.txt').write_text('x', encoding='utf-8')
    manifest = rm.snapshot(source)
    assert len(manifest['entries']) == 513
    destination = tmp_path / 'copy'
    rm.copy_snapshot(source, destination, manifest)
    assert (destination / 'f0512.txt').read_text(encoding='utf-8') == 'x'


def test_legacy_manifest_without_blocks_still_copies(tmp_path):
    source = _project(tmp_path / 'project')
    current = rm.snapshot(source)
    legacy_entries = []
    for entry in current['entries']:
        item = {'path': entry['path'], 'kind': entry['kind']}
        if entry['kind'] == 'file':
            item['sha256'] = entry['sha256']
        legacy_entries.append(item)
    legacy = {'entries': legacy_entries,
              'sha256': hashlib.sha256(json.dumps(legacy_entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
              'bytes': current['bytes'], 'excluded_count': current['excluded_count']}
    destination = tmp_path / 'copy'
    rm.copy_snapshot(source, destination, legacy)
    assert (destination / 'nested' / 'b.txt').read_text(encoding='utf-8') == '0123456789ABCDEF'
