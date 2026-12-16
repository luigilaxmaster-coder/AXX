import json
import time

import pytest

from backend.workspaces import coordination as coord


def test_lock_records_full_metadata_and_releases(tmp_path):
    with coord.OperationLock(tmp_path, 'acceptance', owner='tester', run_id='run-1',
                             revision='abc123', ttl_seconds=30) as lock:
        record = lock.record
        for field in ('owner', 'run_id', 'pid', 'identity', 'revision', 'heartbeat',
                      'acquired_at', 'resources', 'ttl_seconds'):
            assert field in record
        assert record['owner'] == 'tester'
        assert record['run_id'] == 'run-1'
        assert record['revision'] == 'abc123'
        assert record['resources'] == ['runtime']
        assert record['identity']['pid'] == record['pid']
        report = coord.status(tmp_path)
        assert len(report['resources']) == 1
        entry = report['resources'][0]
        assert entry['resource'] == 'runtime'
        assert entry['owner_alive'] is True
        assert entry['busy'] is True
    assert coord.status(tmp_path)['resources'] == []


def test_runtime_and_delivery_resources_are_mutually_exclusive(tmp_path):
    with coord.OperationLock(tmp_path, 'acceptance'):
        with pytest.raises(coord.LockBusy):
            coord.OperationLock(tmp_path, 'recording').acquire()
        with pytest.raises(coord.LockBusy):
            coord.OperationLock(tmp_path, 'install').acquire()
    with coord.OperationLock(tmp_path, 'recording'):
        pass
    with coord.OperationLock(tmp_path, 'build'):
        with pytest.raises(coord.LockBusy):
            coord.OperationLock(tmp_path, 'publish').acquire()
    with coord.OperationLock(tmp_path, 'publish'):
        pass


def test_expired_heartbeat_never_steals_a_live_owner(tmp_path):
    lock = coord.OperationLock(tmp_path, 'acceptance', owner='live', run_id='live-run',
                               ttl_seconds=300)
    lock.acquire()
    meta_dir = tmp_path / 'build' / 'coordination' / 'resources'
    meta_path = meta_dir / 'runtime.json'
    record = json.loads(meta_path.read_text(encoding='utf-8'))
    record['heartbeat'] = time.time() - 9999
    record['ttl_seconds'] = 1
    meta_path.write_text(json.dumps(record), encoding='utf-8')
    # Stop the heartbeat and release only the OS guard while the recorded
    # owner process identity stays alive: acquisition must still be refused.
    lock._heartbeat_stop.set()
    lock._heartbeat_thread.join(timeout=2)
    lock._release_partial()
    report = coord.status(tmp_path)
    assert report['resources'][0]['stale'] is True
    assert report['resources'][0]['owner_alive'] is True
    assert report['resources'][0]['stealable'] is False
    with pytest.raises(coord.LockBusy, match='still alive'):
        coord.OperationLock(tmp_path, 'acceptance').acquire()


def test_dead_owner_metadata_is_reclaimed_after_guard_is_free(tmp_path):
    lock = coord.OperationLock(tmp_path, 'acceptance', owner='dead', run_id='dead-run')
    lock.acquire()
    meta_path = tmp_path / 'build' / 'coordination' / 'resources' / 'runtime.json'
    record = json.loads(meta_path.read_text(encoding='utf-8'))
    record['identity'] = {'pid': 999999, 'name': 'gone', 'exe': str(tmp_path / 'gone.exe'),
                          'cmdline_sha256': '0' * 64, 'create_time': 1.0}
    record['pid'] = 999999
    meta_path.write_text(json.dumps(record), encoding='utf-8')
    lock._heartbeat_stop.set()
    lock._heartbeat_thread.join(timeout=2)
    lock._release_partial()
    with coord.OperationLock(tmp_path, 'acceptance', owner='new', run_id='new-run') as fresh:
        assert fresh.record['owner'] == 'new'
        assert fresh.record['run_id'] == 'new-run'


def test_heartbeat_refreshes_metadata(tmp_path):
    with coord.OperationLock(tmp_path, 'recording', ttl_seconds=1) as lock:
        meta_path = tmp_path / 'build' / 'coordination' / 'resources' / 'runtime.json'
        first = json.loads(meta_path.read_text(encoding='utf-8'))['heartbeat']
        time.sleep(0.55)
        second = json.loads(meta_path.read_text(encoding='utf-8'))['heartbeat']
        assert second > first
        assert lock.heartbeat() >= second
