from pathlib import Path

import pytest

from backend.workspaces import resource_manifest as rm
from backend.workspaces import spaces as spaces_module
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService, TransferCancelled


def _project(root: Path):
    root.mkdir()
    payload_a = bytes(range(256)) * 1024  # 256 KiB
    payload_b = bytes(reversed(range(256))) * 512  # 128 KiB
    (root / 'a.bin').write_bytes(payload_a)
    (root / 'nested').mkdir()
    (root / 'nested' / 'b.bin').write_bytes(payload_b)
    return root, payload_a, payload_b


def test_cancelled_transfer_survives_restart_and_resumes_from_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 64 * 1024)
    db = tmp_path / 'state.db'
    state_root = tmp_path / 'spaces'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, state_root, leases)
    source, target = service.listing()['spaces'][:2]
    project, payload_a, payload_b = _project(tmp_path / 'project')
    source, resource = service.intake(source['space_id'], str(project))
    real_copy = spaces_module.copy_snapshot
    cancelled = {'done': False}

    def cancelling_copy(src, dst, manifest, *, progress=None, progress_detail=None, **kwargs):
        def callback(detail):
            if progress_detail:
                progress_detail(detail)
            if detail['copied'] >= 64 * 1024 and not cancelled['done']:
                cancelled['done'] = True
                tid = service.list_transfers(source['space_id'])[0]['transfer_id']
                service.cancel_transfer(tid)
        return real_copy(src, dst, manifest, progress=progress, progress_detail=callback, **kwargs)

    monkeypatch.setattr(spaces_module, 'copy_snapshot', cancelling_copy)
    with pytest.raises(TransferCancelled):
        service.start_transfer(source['space_id'], {
            'kind': 'prepare', 'resource_id': resource['resource_id'],
            'revision': source['revision']}, background=False)
    transfers = service.list_transfers(source['space_id'])
    assert transfers and transfers[0]['state'] == 'CANCELLED'
    assert transfers[0]['progress']['copied'] >= 64 * 1024
    tid = transfers[0]['transfer_id']
    assert list(state_root.rglob('*.axxpart'))
    service.close()
    leases.close()

    monkeypatch.setattr(spaces_module, 'copy_snapshot', real_copy)
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, state_root, leases)
    detail = service.resume_transfer(tid)
    assert detail['state'] == 'COMPLETED'
    assert detail['progress']['done'] == detail['progress']['total']
    assert detail['progress']['reused'] >= 64 * 1024
    assert detail['result']['prepared'] is True
    prepared = Path(detail['result']['path'])
    assert (prepared / 'a.bin').read_bytes() == payload_a
    assert (prepared / 'nested' / 'b.bin').read_bytes() == payload_b
    assert not list(state_root.rglob('*.axxpart'))
    space, again = service.prepare_resource(source['space_id'], {
        'resource_id': resource['resource_id'], 'revision': source['revision']})
    assert again['prepared'] is True
    assert again['sha256'] == resource['sha256']
    service.close()
    leases.close()


def test_persistent_handoff_progress_and_idempotency(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 64 * 1024)
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    source, target = service.listing()['spaces'][:2]
    project, payload_a, _ = _project(tmp_path / 'project')
    source, resource = service.intake(source['space_id'], str(project))
    source, prepared = service.prepare_resource(source['space_id'], {
        'resource_id': resource['resource_id'], 'revision': source['revision']})
    transfer = service.start_transfer(source['space_id'], {
        'kind': 'handoff', 'resource_id': prepared['resource_id'],
        'revision': source['revision'], 'target_space_id': target['space_id']}, background=False)
    assert transfer['state'] == 'COMPLETED'
    assert transfer['progress']['done'] == transfer['progress']['total']
    detail = service.transfer_detail(transfer['transfer_id'])
    copied = detail['result']
    assert copied['space_id'] == target['space_id']
    assert (Path(copied['path']) / 'a.bin').read_bytes() == payload_a
    space = service.handoff(source['space_id'], {
        'target_space_id': target['space_id'], 'resource_id': prepared['resource_id'],
        'revision': source['revision']})
    assert space == copied
    listing = service.list_transfers(source['space_id'])
    assert any(item['transfer_id'] == transfer['transfer_id'] for item in listing)
    assert any(item['resource_id'] == copied['resource_id']
               for item in service.detail(target['space_id'])['resources'])
    service.close()
    leases.close()


def test_single_file_transfer_uses_blocks_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, 'BLOCK_SIZE', 64 * 1024)
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = service.listing()['spaces'][0]
    file = tmp_path / 'payload.bin'
    payload = bytes(range(256)) * 1024  # 256 KiB
    file.write_bytes(payload)
    space, resource = service.intake(space['space_id'], str(file))
    assert resource['file_entry']['blocks']
    space, prepared = service.prepare_resource(space['space_id'], {
        'resource_id': resource['resource_id'], 'revision': space['revision']})
    assert Path(prepared['path']).read_bytes() == payload
    assert file.read_bytes() == payload
    service.close()
    leases.close()
