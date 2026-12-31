from pathlib import Path

import pytest

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces import window_spaces as ws_module
from backend.workspaces.focus_guard import AttentionGuardian
from backend.workspaces.leases import ResourceLeaseManager, WindowIdentityMismatchError
from backend.workspaces.manager import BackgroundInteractionRouter
from backend.workspaces.spaces import SpacesService
from backend.workspaces.window_spaces import WindowSpaceBindings


def _setup(tmp_path, monkeypatch):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    spaces = SpacesService(db, tmp_path / 'spaces', leases)
    windows = WindowSpaceBindings(spaces, leases)
    spaces.window_bindings = windows
    live = {'exists': True, 'hwnd': 123, 'pid': 456, 'process_start_ms': 789,
            'class_name': 'Fixture', 'process_name': 'fixture.exe'}
    monkeypatch.setattr(ws_module, 'read_window_identity', lambda hwnd: dict(live))
    import backend.workspaces.window_identity as identity_module
    monkeypatch.setattr(identity_module, 'read_window_identity', lambda hwnd: dict(live))
    return db, leases, spaces, windows, live


def test_window_space_bind_observe_invoke_and_release(tmp_path, monkeypatch):
    db, leases, spaces, windows, live = _setup(tmp_path, monkeypatch)
    space = spaces.create({'owner_act_id': 'FORGE', 'space_type': 'WINDOW'})
    sid = space['space_id']
    bound = windows.bind(sid, {'hwnd': 123, 'pid': 456})
    assert bound['fresh'] is True and bound['binding']['window_key'].startswith('hwnd:123:pid:456')
    assert windows.bind(sid, {'hwnd': 123, 'pid': 456})['fresh'] is False
    monkeypatch.setattr('backend.actions.windows_automation.inspect_controls',
                        lambda hwnd, pid: {'observation': {'observation_id': 'obs-1'},
                                           'controls': [{'control_id': 'c1', 'name': 'Guardar'}]})
    observed = windows.observe(sid)
    assert observed['observation']['observation']['observation_id'] == 'obs-1'
    inputs = windows.operation(sid, 'invoke', {
        'control_id': 'c1',
        'postcondition': {'automation_id': 'result', 'field': 'value', 'equals': 'done'}})
    assert inputs['hwnd'] == 123 and inputs['pid'] == 456
    assert inputs['fencing_token'] == bound['binding']['fencing_token']
    live['process_start_ms'] += 1
    with pytest.raises(WindowIdentityMismatchError):
        windows.operation(sid, 'invoke', {
            'control_id': 'c1',
            'postcondition': {'automation_id': 'result', 'field': 'value', 'equals': 'done'}})
    windows.release(sid)
    assert windows._binding(sid) is None
    _close(spaces, leases)


def test_window_space_blocks_agent_operation_during_human_takeover(tmp_path, monkeypatch):
    db, leases, spaces, windows, live = _setup(tmp_path, monkeypatch)
    space = spaces.create({'owner_act_id': 'FORGE', 'space_type': 'WINDOW'})
    sid = space['space_id']
    windows.bind(sid, {'hwnd': 123, 'pid': 456})
    spaces.viewers = type('V', (), {'agent_control_allowed': lambda self, space_id: False})()
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_ACTIVE'):
        windows.operation(sid, 'invoke', {
            'control_id': 'c1',
            'postcondition': {'automation_id': 'result', 'field': 'value', 'equals': 'done'}})
    spaces.viewers = None
    _close(spaces, leases)


def test_window_space_invoke_uses_command_approval_guardian_and_lease(tmp_path, monkeypatch):
    db, leases, spaces, windows, live = _setup(tmp_path, monkeypatch)
    space = spaces.create({'owner_act_id': 'FORGE', 'space_type': 'WINDOW'})
    sid = space['space_id']
    windows.bind(sid, {'hwnd': 123, 'pid': 456})
    inputs = windows.operation(sid, 'invoke', {
        'control_id': 'button',
        'postcondition': {'automation_id': 'result', 'field': 'label', 'equals': 'Done'}})
    router = BackgroundInteractionRouter(
        lease_manager=leases, focus_guard=AttentionGuardian(leases),
        browser_manager=None, vm_provider=None)
    calls = []
    def invoke(**kwargs):
        kwargs['validate']()
        calls.append(kwargs['operation_key'])
        return {'status': 'confirmed', 'verified': True, 'executed': True}
    monkeypatch.setattr(router.cua_driver, 'invoke', invoke)
    executor = ActionExecutor(db, tmp_path / 'artifacts')
    executor.runtime_services['spaces_interaction_router'] = router
    service = CommandService(executor)
    try:
        pending = service.prepare('axx.spaces.window.invoke', inputs)
        with pytest.raises(ValueError):
            service.execute(pending['operation_id'])
        assert service.execute(pending['operation_id'], approved=True)['state'] == 'succeeded'
        assert len(calls) == 1
        live['process_start_ms'] += 1
        pending = service.prepare('axx.spaces.window.invoke', inputs)
        assert service.execute(pending['operation_id'], approved=True)['state'] != 'succeeded'
        assert len(calls) == 1
    finally:
        service.close(); executor.close(); _close(spaces, leases)


def _close(spaces, leases):
    windows = getattr(spaces, 'window_bindings', None)
    if windows:
        windows.close()
    spaces.close()
    leases.close()
