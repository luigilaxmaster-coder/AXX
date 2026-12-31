import copy
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from backend.workspaces import resource_manifest as rm


def _project(root: Path):
    root.mkdir()
    (root / 'a.txt').write_text('abcdefghij', encoding='utf-8')
    (root / 'nested').mkdir()
    (root / 'nested' / 'b.txt').write_text('0123456789ABCDEF', encoding='utf-8')
    return root


def _partial(path: Path) -> Path:
    return path.with_name(path.name + rm.PARTIAL_SUFFIX)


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
    legacy_entries = []
    for entry in manifest['entries']:
        item = {'path': entry['path'], 'kind': entry['kind']}
        if entry['kind'] == 'file':
            item['sha256'] = entry['sha256']
        legacy_entries.append(item)
    expected_digest = hashlib.sha256(json.dumps(
        legacy_entries, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    assert manifest['sha256'] == expected_digest


def test_copy_progress_blocks_and_resume_uses_owned_partial(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    destination = tmp_path / 'copy'
    progress, details = [], []
    rm.copy_snapshot(source, destination, manifest,
                     progress=lambda copied, total: progress.append((copied, total)),
                     progress_detail=lambda detail: details.append(detail))
    assert (destination / 'a.txt').read_text(encoding='utf-8') == 'abcdefghij'
    assert (destination / 'nested' / 'b.txt').read_text(encoding='utf-8') == '0123456789ABCDEF'
    assert progress[-1][0] == progress[-1][1] == manifest['bytes']
    assert details[-1]['reused'] == 0
    assert details[-1]['copied'] == manifest['bytes']

    # Simulate a real interruption: only the owned .axxpart has a verified
    # prefix plus a partial second block that must be truncated.
    resumed = tmp_path / 'resumed'
    resumed.mkdir()
    _partial(resumed / 'a.txt').write_bytes(b'abcd' + b'ef')
    progress2, details2 = [], []
    report = rm.copy_snapshot(
        source, resumed, manifest,
        progress=lambda c, t: progress2.append(c),
        progress_detail=lambda detail: details2.append(detail), resume=True)
    assert (resumed / 'a.txt').read_text(encoding='utf-8') == 'abcdefghij'
    assert (resumed / 'nested' / 'b.txt').read_text(encoding='utf-8') == '0123456789ABCDEF'
    assert not list(resumed.rglob('*.axxpart'))
    assert report['bytes_reused'] == 4
    assert report['bytes_copied'] == manifest['bytes'] - 4
    assert details2[-1]['reused'] == 4
    assert details2[-1]['copied'] == manifest['bytes'] - 4


def test_copy_rejects_corrupted_block_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    target = next(e for e in manifest['entries'] if e['path'] == 'a.txt')
    target['blocks'][1]['sha256'] = '0' * 64
    with pytest.raises(ValueError, match='block verification failed'):
        rm.copy_snapshot(source, tmp_path / 'copy', manifest)


def test_manifest_validation_rejects_bad_offsets_lengths_and_structure(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    base = rm.snapshot(source)
    index = next(i for i, e in enumerate(base['entries']) if e['path'] == 'a.txt')

    bad_offset = copy.deepcopy(base)
    bad_offset['entries'][index]['blocks'][1]['offset'] = 5
    with pytest.raises(ValueError, match='block manifest'):
        rm.copy_snapshot(source, tmp_path / 'bad1', bad_offset)

    bad_length = copy.deepcopy(base)
    bad_length['entries'][index]['blocks'][0]['length'] = 5
    with pytest.raises(ValueError, match='block manifest'):
        rm.copy_snapshot(source, tmp_path / 'bad2', bad_length)

    bad_size = copy.deepcopy(base)
    bad_size['entries'][index]['size'] = 9
    with pytest.raises(ValueError, match='block manifest'):
        rm.copy_snapshot(source, tmp_path / 'bad3', bad_size)

    bad_digest = copy.deepcopy(base)
    bad_digest['sha256'] = 'f' * 64
    with pytest.raises(ValueError, match='digest mismatch'):
        rm.copy_snapshot(source, tmp_path / 'bad4', bad_digest)

    duplicate = copy.deepcopy(base)
    duplicate['entries'].append(copy.deepcopy(duplicate['entries'][index]))
    duplicate['sha256'] = rm._digest_entries(duplicate['entries'])
    with pytest.raises(ValueError, match='Duplicate'):
        rm.copy_snapshot(source, tmp_path / 'bad5', duplicate)


def test_destination_manipulation_rejected_without_deleting_user_data(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    destination = tmp_path / 'resumed'
    destination.mkdir()
    (destination / 'a.txt').write_text('tampered', encoding='utf-8')
    with pytest.raises(ValueError, match='Destination file conflict'):
        rm.copy_snapshot(source, destination, manifest, resume=True)
    assert (destination / 'a.txt').read_text(encoding='utf-8') == 'tampered'


def test_junction_destination_component_rejected(tmp_path, monkeypatch):
    source = _project(tmp_path / 'project')
    manifest = rm.snapshot(source)
    outside = tmp_path / 'outside'
    outside.mkdir()
    destination = tmp_path / 'resumed'
    destination.mkdir()
    link = destination / 'nested'
    result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                            capture_output=True, text=True)
    if result.returncode != 0:
        pytest.skip('Directory junctions are not available in this environment')
    with pytest.raises(ValueError, match='Linked'):
        rm.copy_snapshot(source, destination, manifest, resume=True, destination_root=tmp_path)
    assert not (outside / 'b.txt').exists()


def test_concurrent_source_change_detected(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 4)
    source = tmp_path / 'project'
    source.mkdir()
    (source / 'a.txt').write_text('abcdefghij', encoding='utf-8')
    manifest = rm.snapshot(source)
    changed = [False]

    def tamper(detail):
        if detail['copied'] >= 4 and not changed[0]:
            changed[0] = True
            (source / 'a.txt').write_text('zzzzzzzzzz', encoding='utf-8')

    with pytest.raises(ValueError):
        rm.copy_snapshot(source, tmp_path / 'copy', manifest, progress_detail=tamper)
    assert not (tmp_path / 'copy').exists()


def test_large_file_copy_is_incremental_without_read_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 64 * 1024)
    source = tmp_path / 'project'
    source.mkdir()
    payload = bytes(range(256)) * (16 * 1024)  # 4 MiB
    (source / 'large.bin').write_bytes(payload)
    manifest = rm.snapshot(source)
    original = Path.read_bytes
    calls = []

    def forbidden(self):
        calls.append(self)
        raise AssertionError('Path.read_bytes must not be used for verification')

    monkeypatch.setattr(Path, 'read_bytes', forbidden)
    destination = tmp_path / 'copy'
    report = rm.copy_snapshot(source, destination, manifest)
    monkeypatch.setattr(Path, 'read_bytes', original)
    assert not calls
    assert (destination / 'large.bin').stat().st_size == len(payload)
    assert report['bytes_copied'] == len(payload)
    checksum = hashlib.sha256()
    with (destination / 'large.bin').open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    assert checksum.hexdigest() == manifest['entries'][0]['sha256']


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
