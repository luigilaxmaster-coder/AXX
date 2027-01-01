import json
from pathlib import Path
import secrets
import sys

import pytest

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.desktop_spaces import DesktopSpaces, run_bounded, validate_operation
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.remote_protocol import RemoteWorkerContinuityService, RemoteScopeEscalationError
from backend.workspaces.spaces import SpacesService


def test_control_validation_rejects_unbound_and_extra_inputs():
    with pytest.raises(ValueError): validate_operation('click', {'x':1,'y':2})
    with pytest.raises(ValueError): validate_operation('type', {'text':'hello\n','frame_sha256':'a'*64})
    with pytest.raises(ValueError): validate_operation('launch', {'app':'shell','args':['x']})
    validate_operation('click', {'x':1,'y':2,'frame_sha256':'a'*64})
    with pytest.raises(ValueError): validate_operation('export', {'name':'../file','sha256':'a'*64})
    with pytest.raises(ValueError): validate_operation('transfer', {'resource_id':'a'*32,'sha256':'bad'})


def test_transport_bounds_output():
    result=run_bounded([sys.executable,'-c','import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())'], b'hello', 10)
    assert result.stdout==b'hello'
    with pytest.raises(RuntimeError,match='demasiado grande'):
        run_bounded([sys.executable,'-c','import sys; sys.stdout.buffer.write(b"x"*(13*1024*1024))'], b'', 10)


def test_remote_pairing_scope_fencing_and_approval(tmp_path, monkeypatch):
    key=tmp_path/'key'; key.write_text('fixture')
    known=tmp_path/'known'; known.write_text('fixture')
    config=tmp_path/'remote.json'
    config.write_text(json.dumps({'host1':{'host':'example.invalid','port':22,'user':'worker',
        'identity_file':str(key),'known_hosts':str(known),'runtime':'/var/tmp/axx-spaces-x11-Ab123456','epoch':1}}))
    authority=RemoteWorkerContinuityService()
    authority.register_paired_device(device_id='host1',device_token=secrets.token_hex(32),
        granted_scopes=['spaces.desktop'],device_kind='remote_worker')
    leases=ResourceLeaseManager(tmp_path/'db'); spaces=SpacesService(tmp_path/'db',tmp_path/'spaces',leases)
    desktop=DesktopSpaces(spaces,leases,tmp_path/'local.json',config); desktop.remote_authority=authority
    spaces.desktop_bindings=desktop
    executor=ActionExecutor(tmp_path/'db',tmp_path/'artifacts'); executor.runtime_services['spaces_desktop_manager']=desktop
    commands=CommandService(executor); calls=[]
    def dispatch(cfg,op,sid,params=None):
        calls.append(op)
        return {'running':True,'state':'confirmed'} if op=='start' else {'state':'stopped','stopped':True}
    monkeypatch.setattr(desktop,'dispatch',dispatch)
    try:
        assert desktop.remote_hosts()==['host1']
        sid=spaces.create({'owner_act_id':'FORGE','space_type':'REMOTE','host_device_id':'host1'})['space_id']
        inputs=desktop.bind(sid)
        pending=commands.prepare('axx.spaces.desktop.control',inputs,delivery_mode='background')
        with pytest.raises(ValueError): commands.execute(pending['operation_id'])
        assert not calls
        assert commands.execute(pending['operation_id'],approved=True)['state']=='succeeded'
        with pytest.raises(ValueError): desktop.release(sid)
        pending=commands.prepare('axx.spaces.desktop.control',desktop.operation(sid,'stop'),delivery_mode='background')
        assert commands.execute(pending['operation_id'],approved=True)['state']=='succeeded'
        desktop.release(sid)
        authority.fence_device('host1')
        assert desktop.remote_hosts()==[]
        with pytest.raises(RemoteScopeEscalationError): authority.authorize_paired_space_host('host1',1)
        with pytest.raises(ValueError): spaces.create({'owner_act_id':'FORGE','space_type':'REMOTE','host_device_id':'host1'})
    finally:
        commands.close(); executor.close(); spaces.close(); leases.close(); authority.close()


def test_remote_host_key_change_is_detected(tmp_path):
    key=tmp_path/'key'; key.write_text('fixture')
    known=tmp_path/'known'; known.write_text('first')
    cfg=tmp_path/'remote.json'; cfg.write_text(json.dumps({'h':{'host':'example.invalid','port':22,'user':'worker',
        'identity_file':str(key),'known_hosts':str(known),'runtime':'/var/tmp/axx-spaces-x11-Ab123456','epoch':1}}))
    authority=RemoteWorkerContinuityService()
    authority.register_paired_device(device_id='h',device_token=secrets.token_hex(32),granted_scopes=['spaces.desktop'],device_kind='remote_worker')
    leases=ResourceLeaseManager(tmp_path/'db'); spaces=SpacesService(tmp_path/'db',tmp_path/'spaces',leases)
    desktop=DesktopSpaces(spaces,leases,tmp_path/'unused',cfg); desktop.remote_authority=authority
    try:
        bound=desktop.remote_config('h'); known.write_text('changed')
        with pytest.raises(PermissionError): desktop.dispatch(bound,'status','a'*32)
    finally: spaces.close(); leases.close(); authority.close()


def _desktop_fixture(tmp_path):
    key = tmp_path / 'key'; key.write_text('fixture')
    known = tmp_path / 'known'; known.write_text('fixture')
    config = tmp_path / 'local.json'
    config.write_text(json.dumps({'runtime': '/var/tmp/axx-spaces-x11-Ab123456',
                                  'distro': 'Ubuntu-24.04', 'user': 'worker'}))
    leases = ResourceLeaseManager(tmp_path / 'db')
    spaces = SpacesService(tmp_path / 'db', tmp_path / 'spaces', leases)
    desktop = DesktopSpaces(spaces, leases, config)
    spaces.desktop_bindings = desktop
    sid = spaces.create({'owner_act_id': 'FORGE', 'space_type': 'DESKTOP'})['space_id']
    return spaces, leases, desktop, sid


def test_guest_source_compiles():
    from backend.workspaces.x11_guest import SOURCE
    compile(SOURCE, 'x11_guest.py', 'exec')


def test_large_transfer_uses_verified_blocks(tmp_path, monkeypatch):
    spaces, leases, desktop, sid = _desktop_fixture(tmp_path)
    payload = bytes(range(256)) * (9 * 4096)  # 9 MiB
    source = tmp_path / 'big.bin'
    source.write_bytes(payload)
    space, resource = spaces.intake(sid, str(source))
    space, prepared = spaces.prepare_resource(sid, {
        'resource_id': resource['resource_id'], 'revision': space['revision']})
    remote = {'data': bytearray(), 'chunks': []}

    def dispatch(config, operation, session, params=None):
        if operation == 'start':
            return {'running': True, 'state': 'confirmed'}
        if operation == 'transfer-block':
            data = __import__('base64').b64decode(params['data_base64'], validate=True)
            import hashlib as _h
            assert len(data) == params['length'] <= 4 * 1024 * 1024
            assert _h.sha256(data).hexdigest() == params['block_sha256']
            if params['offset'] == 0:
                remote['data'] = bytearray()
            assert params['offset'] == len(remote['data'])
            remote['data'].extend(data)
            remote['chunks'].append(len(data))
            if params['last']:
                assert len(remote['data']) == params['total_size']
                assert _h.sha256(remote['data']).hexdigest() == params['sha256']
                return {'state': 'confirmed', 'sha256': params['sha256'],
                        'path': 'workspace/' + params['resource_id'] + '-' + params['filename']}
            return {'state': 'continued', 'next_offset': len(remote['data'])}
        raise AssertionError('Unexpected operation: ' + operation)

    monkeypatch.setattr(desktop, 'dispatch', dispatch)
    start = desktop.bind(sid)
    assert desktop.execute(start)['running'] is True
    monkeypatch.setattr(Path, 'read_bytes', lambda self: (_ for _ in ()).throw(AssertionError('read_bytes')))
    inputs = desktop.operation(sid, 'transfer', {
        'resource_id': prepared['resource_id'], 'sha256': prepared['sha256']})
    result = desktop.execute(inputs)
    assert result['state'] == 'confirmed'
    assert result['sha256'] == prepared['sha256']
    assert remote['chunks'] == [4 * 1024 * 1024, 4 * 1024 * 1024, 1024 * 1024]
    assert bytes(remote['data']) == payload
    spaces.close(); leases.close()


def test_human_takeover_blocks_agent_desktop_actions_at_dispatch(tmp_path, monkeypatch):
    spaces, leases, desktop, sid = _desktop_fixture(tmp_path)
    monkeypatch.setattr(desktop, 'dispatch',
                        lambda config, op, session, params=None:
                        {'running': True, 'state': 'confirmed'} if op == 'start' else {'state': 'stopped', 'stopped': True})
    desktop.execute(desktop.bind(sid))
    pending_inputs = desktop.operation(sid, 'launch', {'app': 'message'})
    spaces.viewers = type('V', (), {
        'agent_control_allowed': lambda self, space_id: False,
        'current_frame_sha': lambda self, space_id: 'a' * 64,
        'consume_human_ticket': lambda self, space_id, inputs: False,
    })()
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_ACTIVE'):
        desktop.operation(sid, 'launch', {'app': 'message'})
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_ACTIVE'):
        desktop.execute(pending_inputs)
    allowed = desktop.operation(sid, 'click', {'x': 5, 'y': 6, 'frame_sha256': 'a' * 64})
    assert allowed['parameters']['frame_sha256'] == 'a' * 64
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_ACTIVE'):
        desktop.execute(allowed)
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_ACTIVE'):
        desktop.operation(sid, 'click', {'x': 5, 'y': 6, 'frame_sha256': 'b' * 64})
    spaces.viewers = None
    desktop.execute(desktop.operation(sid, 'stop'))
    desktop.release(sid)
    spaces.close(); leases.close()


def test_space_cursor_binding_isolated_and_fenced_against_stale_sessions(tmp_path, monkeypatch):
    from backend.workspaces.manager import VirtualCursorTelemetryService

    spaces, leases, desktop, first_sid = _desktop_fixture(tmp_path)
    second_sid = spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'DESKTOP'})['space_id']
    monkeypatch.setattr(desktop, 'dispatch', lambda config, op, session, params=None:
                        {'running': True, 'state': 'confirmed'} if op == 'start' else {'state': 'confirmed'})
    first = desktop.bind(first_sid)
    second = desktop.bind(second_sid)
    assert desktop.execute(first)['running'] is True
    assert desktop.execute(second)['running'] is True

    assert desktop.cursor_binding(first['session_id'], owner_run_id=first['owner_run_id'],
                                  fencing_token=first['fencing_token']) == {'space_id': first_sid, 'act_id': 'FORGE'}
    assert desktop.cursor_binding(second['session_id'], owner_run_id=second['owner_run_id'],
                                  fencing_token=second['fencing_token']) == {'space_id': second_sid, 'act_id': 'SCOUT'}
    assert desktop.cursor_binding(first['session_id'], owner_run_id=second['owner_run_id'],
                                  fencing_token=second['fencing_token']) is None

    executor = ActionExecutor(tmp_path / 'cursor.db')
    telemetry = VirtualCursorTelemetryService()
    executor.runtime_services.update(cursor_telemetry=telemetry, spaces_desktop_manager=desktop)
    first_click = desktop.operation(first_sid, 'click', {'x': 100, 'y': 120, 'frame_sha256': 'a' * 64})
    second_click = desktop.operation(second_sid, 'click', {'x': 300, 'y': 320, 'frame_sha256': 'b' * 64})
    executor._record_cursor_telemetry('desktop_space_control', first_click,
                                      {'state': 'succeeded', 'output': {}}, 'op-space-forge')
    executor._record_cursor_telemetry('desktop_space_control', second_click,
                                      {'state': 'succeeded', 'output': {}}, 'op-space-nova')
    first_frame, second_frame = telemetry.poll()['frames']
    assert (first_frame['workspace_id'], first_frame['agent_id'], first_frame['fencing_token'], first_frame['x'], first_frame['y']) == (
        'space:' + first_sid, 'FORGE', first['fencing_token'], 100, 120)
    assert (second_frame['workspace_id'], second_frame['agent_id'], second_frame['fencing_token'], second_frame['x'], second_frame['y']) == (
        'space:' + second_sid, 'SCOUT', second['fencing_token'], 300, 320)
    assert telemetry.recent_host() == []  # Space guest cursors never leak into the host overlay.

    # Simulate a late completion after the first Space lease was revoked: it must not draw a stale frame.
    leases.release_lease(first['session_id'])
    with pytest.raises(PermissionError):
        desktop.execute(first_click)
    assert desktop.cursor_binding(first['session_id'], owner_run_id=first['owner_run_id'],
                                  fencing_token=first['fencing_token']) is None
    executor._record_cursor_telemetry('desktop_space_control', first_click,
                                      {'state': 'succeeded', 'output': {}}, 'op-space-stale')
    frames = telemetry.poll(since_seq=second_frame['seq'])['frames']
    assert frames == []
    executor.close(); spaces.close(); leases.close()


def test_large_export_uses_verified_blocks(tmp_path, monkeypatch):
    spaces, leases, desktop, sid = _desktop_fixture(tmp_path)
    payload = bytes(range(256)) * (9 * 4096)  # 9 MiB
    import hashlib as _h
    digest = _h.sha256(payload).hexdigest()
    calls = []

    def dispatch(config, operation, session, params=None):
        if operation == 'start':
            return {'running': True, 'state': 'confirmed'}
        if operation == 'export-block':
            calls.append((params['offset'], params['length']))
            offset, length = params['offset'], params['length']
            chunk = payload[offset:offset + min(length, 4 * 1024 * 1024)]
            return {'state': 'confirmed' if offset + len(chunk) >= len(payload) else 'continued',
                    'offset': offset, 'length': len(chunk), 'size': len(payload),
                    'eof': offset + len(chunk) >= len(payload),
                    'data_base64': __import__('base64').b64encode(chunk).decode()}
        raise AssertionError('Unexpected operation: ' + operation)

    monkeypatch.setattr(desktop, 'dispatch', dispatch)
    start = desktop.bind(sid)
    assert desktop.execute(start)['running'] is True
    inputs = desktop.operation(sid, 'export', {'name': 'big.bin', 'sha256': digest})
    result = desktop.execute(inputs)
    assert result['state'] == 'confirmed'
    assert result['sha256'] == digest
    assert result['path'].startswith('exports\\') or result['path'].startswith('exports/')
    target = Path(spaces._get(sid)['workspace_root']) / result['path']
    assert target.read_bytes() == payload
    assert len(calls) == 3
    assert [length for _, length in calls] == [4 * 1024 * 1024] * 3
    assert not list(target.parent.glob('*.axxpart'))
    spaces.close(); leases.close()


def test_desktop_context_is_shared_only_with_consent(tmp_path):
    leases=ResourceLeaseManager(tmp_path/'db'); spaces=SpacesService(tmp_path/'db',tmp_path/'spaces',leases)
    class Desktop:
        calls=0
        def observe(self,sid):
            self.calls+=1
            return {'running':True,'window_tree':'AXX Space Message'}
    class Missions:
        def start_mission(self,**kwargs):
            self.kwargs=kwargs
            return {'mission_id':'mission-'+str(kwargs['space_context']['space_id'])}
    desktop=Desktop(); missions=Missions(); spaces.desktop_bindings=desktop; spaces.bind_missions(missions)
    try:
        space=spaces.create({'owner_act_id':'FORGE','space_type':'DESKTOP'})
        spaces.run(space['space_id'],{'instruction':'Inspect','revision':space['revision'],'include_desktop_context':True})
        assert desktop.calls==1
        assert 'sources/desktop-' in missions.kwargs['instruction']
        assert list((Path(space['workspace_root'])/'sources').glob('desktop-*.txt'))
    finally: spaces.close(); leases.close()
