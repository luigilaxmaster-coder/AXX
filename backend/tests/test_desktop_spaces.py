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
