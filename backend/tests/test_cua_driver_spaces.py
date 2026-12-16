import threading
import pytest
from backend.workspaces import cua_driver


class FakeTransport:
    def __init__(self, config, cancelled, call_timeout):
        self.ready = {'protocol': '2025-06-18', 'server': {'version': '1.2.3'}}
        self.calls = []
        self.clicked = False

    def request(self, method, cancelled, **kwargs):
        self.calls.append(kwargs)
        if method == 'tools/list':
            return {'tools': [
                {'name': name, 'inputSchema': {'properties': dict.fromkeys(keys, {})}}
                for name, keys in {
                    'get_window_state': ['pid','window_id','include_screenshot','include_accessibility_tree','tree_format'],
                    'click': ['pid','window_id','element_token','delivery_mode']}.items()]}
        if kwargs['name'] == 'click':
            assert kwargs['arguments']['delivery_mode'] == 'background'
            self.clicked = True
            return {'isError': False}
        return {'structuredContent': {'pid': 12, 'window_id': 34, 'elements': [
            {'automation_id': 'button', 'element_token': 'snap:1', 'actions': ['press']},
            {'automation_id': 'result', 'value': 'done' if self.clicked else 'pending'}]}}

    def close(self):
        pass


def test_background_invoke_verifies_postcondition(monkeypatch):
    driver = cua_driver.CuaDriver(version="1.2.3")
    monkeypatch.setattr(driver, 'verify', lambda: None)
    monkeypatch.setattr(cua_driver, 'checked_config', lambda config: config)
    monkeypatch.setattr(cua_driver, 'Transport', FakeTransport)
    checks = []
    args = dict(hwnd=34, pid=12, control_id='button', postcondition={
        'automation_id':'result', 'field':'value', 'equals':'done'},
        operation_key=('run', 1), validate=lambda: checks.append(True), cancelled=threading.Event())
    assert driver.invoke(**args)['status'] == 'confirmed'
    assert len(checks) >= 3
    assert driver.invoke(**args)['status'] == 'uncertain'


def test_postcondition_required_before_transport(monkeypatch):
    driver = cua_driver.CuaDriver(version="1.2.3")
    monkeypatch.setattr(driver, 'verify', lambda: None)
    with pytest.raises(ValueError, match='postcondition'):
        driver.invoke(hwnd=34, pid=12, control_id='button', postcondition=None,
                      operation_key=('run', 1), validate=lambda: None, cancelled=threading.Event())


def test_policy_is_window_scoped_and_background_only():
    policy = cua_driver.CuaDriver._policy(34, 12)
    assert 'window_id: { allowed: [34] }' in policy
    assert 'delivery_mode: { allowed: [background] }' in policy
    assert 'foreground' not in policy
    with pytest.raises(ValueError):
        cua_driver.CuaDriver._policy(0, 12)

def test_reviewed_cua_command_uses_guardian_and_lease(tmp_path, monkeypatch):
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    from backend.workspaces.focus_guard import AttentionGuardian
    from backend.workspaces.leases import ResourceLeaseManager, build_window_identity_key
    from backend.workspaces.manager import BackgroundInteractionRouter
    import backend.workspaces.window_identity as identity
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    live = dict(exists=True, hwnd=123, pid=456, process_start_ms=789, class_name='Fixture', process_name='fixture.exe')
    key = build_window_identity_key(**{k:v for k,v in live.items() if k != 'exists'})
    lease = leases.acquire_lease(lease_id='lease', owner_run_id='run', resource_type='window', resource_key=key)
    router = BackgroundInteractionRouter(lease_manager=leases, focus_guard=AttentionGuardian(leases),
        browser_manager=None, vm_provider=None)
    monkeypatch.setattr(identity, 'read_window_identity', lambda hwnd: dict(live))
    calls = []
    def invoke(**kwargs):
        kwargs['validate']()
        calls.append(kwargs['operation_key'])
        return dict(status='confirmed', verified=True, executed=True)
    monkeypatch.setattr(router.cua_driver, 'invoke', invoke)
    executor = ActionExecutor(db, tmp_path / 'artifacts')
    executor.runtime_services['spaces_interaction_router'] = router
    service = CommandService(executor)
    try:
        inputs = dict(owner_run_id='run', fencing_token=lease['fencing_token'], window_key=key,
            hwnd=123, pid=456, control_id='button', postcondition=dict(automation_id='result',field='label',equals='Done'))
        pending = service.prepare('axx.spaces.window.invoke', inputs)
        with pytest.raises(ValueError):
            service.execute(pending['operation_id'])
        assert service.execute(pending['operation_id'], approved=True)['state'] == 'succeeded'
        live['process_start_ms'] += 1
        pending = service.prepare('axx.spaces.window.invoke', inputs)
        assert service.execute(pending['operation_id'], approved=True)['state'] != 'succeeded'
        assert len(calls) == 1
    finally:
        service.close(); executor.close(); leases.close()
