import threading
from pathlib import Path
import pytest

from backend.workspaces.browser_sessions import BrowserSessionManager, BrowserSpaceTool, css_id, public_origin
from backend.workspaces.leases import ResourceLeaseManager


def test_rejects_unapproved_and_invalid_selectors(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'db')
    manager = BrowserSessionManager(leases, profiles_root=tmp_path / 'profiles')
    tool = BrowserSpaceTool(manager)
    inputs = dict(session_id='s', owner_run_id='run', fencing_token=1, operation='start')
    class Unadmitted:
        def get_operation(self, op):
            return None
    with pytest.raises(PermissionError):
        tool.execute_admitted(inputs, tmp_path, threading.Event(), Unadmitted(), 'op')
    assert not manager._actors
    with pytest.raises(ValueError):
        css_id('body >> text=anything')
    with pytest.raises(ValueError):
        public_origin('file:///C:/private')
    with pytest.raises(ValueError):
        public_origin('https://127.0.0.1')
    leases.close()


def test_fencing_prevents_worker_creation(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'db')
    manager = BrowserSessionManager(leases, profiles_root=tmp_path / 'profiles')
    manager.create_isolated_session(session_id='s', profile_id='p', agent_id='SCOUT')
    tool = BrowserSpaceTool(manager)
    inputs = dict(session_id='s', owner_run_id='run', fencing_token=1, operation='start')
    class Admission:
        def get_operation(self, op):
            return dict(state='running', tool_name=tool.name, inputs=inputs, delivery_mode='background')
    result = tool.execute_admitted(inputs, tmp_path, threading.Event(), Admission(), 'op')
    assert not result.success and not manager._actors
    leases.close()

def test_command_approval_and_real_lease(tmp_path, monkeypatch):
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    manager = BrowserSessionManager(leases, profiles_root=tmp_path / 'profiles')
    manager.create_isolated_session(session_id='s', profile_id='p', agent_id='SCOUT')
    lease = leases.acquire_lease(lease_id='lease', owner_run_id='run', resource_type='browser_profile', resource_key='p')
    executor = ActionExecutor(db, tmp_path / 'artifacts')
    executor.runtime_services['spaces_browser_manager'] = manager
    service = CommandService(executor)
    calls = []
    def dispatch(inputs, cancelled):
        leases.verify_fencing_token(resource_type='browser_profile', resource_key='p',
            owner_run_id=inputs['owner_run_id'], fencing_token=inputs['fencing_token'])
        calls.append(inputs)
        return {'state': 'ready'}
    monkeypatch.setattr(manager, '_run_admitted', dispatch)
    try:
        inputs = dict(session_id='s', owner_run_id='run', fencing_token=lease['fencing_token'], operation='start')
        pending = service.prepare('axx.spaces.browser.control', inputs, delivery_mode='background')
        with pytest.raises(ValueError):
            service.execute(pending['operation_id'])
        assert not calls
        result = service.execute(pending['operation_id'], approved=True)
        assert result['state'] == 'succeeded', str(result)
        assert len(calls) == 1
        leases.release_lease('lease')
        pending = service.prepare('axx.spaces.browser.control', inputs, delivery_mode='background')
        assert service.execute(pending['operation_id'], approved=True)['state'] != 'succeeded'
        assert len(calls) == 1
    finally:
        service.close()
        executor.close()
        leases.close()

