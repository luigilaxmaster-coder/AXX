import base64

import pytest

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.browser_sessions import BrowserSessionManager
from backend.workspaces.leases import ResourceLeaseManager, StaleFencingTokenError
from backend.workspaces.space_browser import SpaceBrowserBindings
from backend.workspaces.spaces import SpacesService


def test_browser_space_preview_and_lease(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    spaces = SpacesService(db, tmp_path / 'spaces', leases)
    browsers = BrowserSessionManager(leases, profiles_root=tmp_path / 'profiles')
    bindings = SpaceBrowserBindings(spaces, browsers, leases)
    executor = ActionExecutor(db, tmp_path / 'artifacts')
    executor.runtime_services['spaces_browser_manager'] = browsers
    commands = CommandService(executor)
    try:
        space = spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'BROWSER', 'idempotency_key': 'browser-test'})
        sid = space['space_id']
        assert spaces.create({'owner_act_id': 'SCOUT', 'space_type': 'BROWSER', 'idempotency_key': 'browser-test'})['space_id'] == sid
        inputs = bindings.provision(sid)
        assert bindings.provision(sid) == inputs
        with pytest.raises(ValueError):
            bindings.preview(spaces.listing()['spaces'][0]['space_id'])
        pending = commands.prepare('axx.spaces.browser.control', inputs, delivery_mode='background')
        with pytest.raises(ValueError):
            commands.execute(pending['operation_id'])
        assert commands.execute(pending['operation_id'], approved=True)['state'] == 'succeeded'
        image = base64.b64decode(bindings.preview(sid), validate=True)
        assert image.startswith(bytes.fromhex('ffd8')) and len(image) > 100
        assert bindings.observe(sid)['state'] == 'observed'
        with pytest.raises(ValueError):
            bindings.release(sid)
        with pytest.raises(ValueError):
            spaces.lifecycle(sid, {'state': 'PAUSED', 'revision': space['revision']})
        stop = bindings.operation(sid, 'stop')
        pending = commands.prepare('axx.spaces.browser.control', stop, delivery_mode='background')
        assert commands.execute(pending['operation_id'], approved=True)['state'] == 'succeeded'
        bindings.release(sid)
        with pytest.raises(ValueError):
            bindings.preview(sid)
        with pytest.raises(StaleFencingTokenError):
            leases.verify_fencing_token(resource_type='browser_profile', resource_key='space-' + sid,
                owner_run_id=inputs['owner_run_id'], fencing_token=inputs['fencing_token'])
    finally:
        for session in list(browsers.sessions):
            browsers.retire(session)
        commands.close()
        executor.close()
        spaces.close()
        leases.close()
