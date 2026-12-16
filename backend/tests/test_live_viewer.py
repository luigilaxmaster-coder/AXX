import base64
import io

import pytest
from PIL import Image

from backend.workspaces.live_viewer import LiveViewerService


class _DB:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        return None


class FakeSpaces:
    def __init__(self, kind):
        self.kind = kind
        self.db = _DB()
        self.events = []

    def _get(self, sid):
        return {'space_id': sid, 'space_type': 'DESKTOP' if self.kind == 'desktop' else 'BROWSER'}

    def _event(self, sid, kind, data):
        self.events.append((sid, kind, data))


class FakeDesktops:
    def __init__(self):
        self.calls = 0
        self.frame_sha = 'f' * 64
        self.frames = []

    def _binding(self, sid):
        return {'state': 'running'}

    def preview_frame(self, sid):
        self.calls += 1
        for index in range(1):
            out = io.BytesIO()
            Image.new('RGB', (100, 75), (10, 20, 30)).save(out, format='PNG')
            self.frames.append(out.getvalue())
        return {'png_base64': base64.b64encode(self.frames[-1]).decode(),
                'frame_sha256': self.frame_sha}

    def operation(self, sid, op, params):
        return {'operation': op, 'parameters': params}


class FakeBrowserManager:
    def is_running(self, session_id):
        return True


class FakeBrowsers:
    def __init__(self):
        self.browsers = FakeBrowserManager()
        self.calls = 0

    def _binding(self, sid):
        return {'session_id': 'b1'}

    def preview(self, sid):
        self.calls += 1
        out = io.BytesIO()
        Image.new('RGB', (80, 60), (1, 2, 3)).save(out, format='JPEG')
        return base64.b64encode(out.getvalue()).decode()


def make_viewer(kind='desktop'):
    spaces = FakeSpaces(kind)
    desktops = FakeDesktops() if kind == 'desktop' else None
    browsers = FakeBrowsers() if kind == 'browser' else None
    return LiveViewerService(spaces, desktops, browsers), spaces, desktops, browsers


def test_viewer_open_replaces_previous_and_capture_backpressure():
    viewer, _, desktops, _ = make_viewer('desktop')
    first = viewer.open('s1', {'mode': 'desktop', 'viewport': {'width': 200, 'height': 150}})
    second = viewer.open('s1', {'mode': 'desktop', 'viewport': {'width': 100, 'height': 75}})
    assert viewer.sessions[first['session_id']]['state'] == 'replaced'
    assert viewer.status('s1')['session_id'] == second['session_id']
    result = viewer.capture('s1', second['session_id'], since_frame_id=0)
    frame = result['frame']
    assert frame['frame_id'] == 1 and frame['mime'] == 'image/png'
    assert frame['width'] == 100 and frame['height'] == 75
    assert desktops.calls == 1
    assert viewer.capture('s1', second['session_id'], since_frame_id=1)['frame'] is None
    backed = viewer.capture('s1', second['session_id'], since_frame_id=0, ack_frame_id=0)
    assert backed['backpressure'] is True and backed['coalesced'] is True
    assert backed['frame']['frame_id'] == 1 and desktops.calls == 1
    advanced = viewer.capture('s1', second['session_id'], since_frame_id=1, ack_frame_id=1, force=True)
    assert advanced['frame']['frame_id'] == 2 and desktops.calls == 2


def test_viewer_adaptive_resolution_and_takeover_coordinate_mapping():
    viewer, spaces, desktops, _ = make_viewer('desktop')
    session = viewer.open('s1', {'mode': 'desktop', 'viewport': {'width': 200, 'height': 150}})
    frame = viewer.capture('s1', session['session_id'], since_frame_id=0, max_width=50)['frame']
    assert frame['width'] == 50 and frame['height'] == 38
    with pytest.raises(PermissionError, match='HUMAN_TAKEOVER_REQUIRED'):
        viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                            'action': 'click', 'x': 100, 'y': 75})
    taken = viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner', 'engaged': True})
    assert taken['state'] == 'human' and taken['control'] == 'human'
    token = taken['control_token']
    with pytest.raises(PermissionError, match='HUMAN_CONTROL_AUTHORIZATION_REQUIRED'):
        viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                            'action': 'click', 'x': 100, 'y': 75})
    mapped = viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                                 'action': 'click', 'x': 100, 'y': 75, 'control_token': token,
                                 'control_generation': taken['control_generation']})
    assert mapped['mapped'] == {'x': 50, 'y': 37}
    assert mapped['inputs']['operation'] == 'click'
    assert mapped['inputs']['parameters']['frame_sha256'] == desktops.frame_sha
    with pytest.raises(ValueError, match='RECONCILE_PENDING_HUMAN_ACTIONS'):
        viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner',
                               'engaged': False, 'control_token': token})
    assert viewer.consume_human_ticket('s1', mapped['inputs']) is True
    assert viewer.consume_human_ticket('s1', mapped['inputs']) is False
    returned = viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner',
                                      'engaged': False, 'control_token': token})
    assert returned['state'] == 'active' and returned['control'] == 'agent'
    assert returned['control_generation'] > taken['control_generation']
    with pytest.raises(PermissionError):
        viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                            'action': 'click', 'x': 100, 'y': 75, 'control_token': token})
    assert any(kind == 'viewer.human.takeover' for _, kind, _ in spaces.events)


def test_human_takeover_exclusive_token_and_generation():
    viewer, _, _, _ = make_viewer('desktop')
    session = viewer.open('s1', {'mode': 'desktop', 'viewport': {'width': 200, 'height': 150}})
    frame = viewer.capture('s1', session['session_id'], since_frame_id=0)['frame']
    taken = viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner1', 'engaged': True})
    token = taken['control_token']
    with pytest.raises(PermissionError, match='HUMAN_CONTROL_AUTHORIZATION_REQUIRED'):
        viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'act', 'engaged': False})
    with pytest.raises(PermissionError, match='HUMAN_CONTROL_AUTHORIZATION_REQUIRED'):
        viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner1',
                               'engaged': False, 'control_token': 'wrong'})
    second = viewer.takeover('s1', {'session_id': session['session_id'], 'actor': 'owner2',
                                    'engaged': True, 'control_token': token})
    assert second['control_generation'] > taken['control_generation']
    with pytest.raises(PermissionError, match='STALE_CONTROL_GENERATION'):
        viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                            'action': 'key', 'key': 'Tab', 'control_token': second['control_token'],
                            'control_generation': taken['control_generation']})
    with pytest.raises(PermissionError, match='HUMAN_CONTROL_AUTHORIZATION_REQUIRED'):
        viewer.input('s1', {'session_id': session['session_id'], 'frame_id': frame['frame_id'],
                            'action': 'key', 'key': 'Tab', 'control_token': token,
                            'control_generation': second['control_generation']})


def test_viewer_disconnect_reconnect_and_browser_mode():
    viewer, _, desktops, _ = make_viewer('desktop')
    session = viewer.open('s1', {'mode': 'desktop', 'viewport': {'width': 100, 'height': 75}})
    viewer.capture('s1', session['session_id'], since_frame_id=0)
    assert viewer.disconnect('s1', session['session_id'])['state'] == 'disconnected'
    with pytest.raises(ValueError, match='not active'):
        viewer.capture('s1', session['session_id'], since_frame_id=0)
    assert viewer.reconnect('s1', session['session_id'])['state'] == 'active'
    assert viewer.close_session('s1', session['session_id'])['state'] == 'closed'
    browser_viewer, _, _, browsers = make_viewer('browser')
    bsession = browser_viewer.open('b1', {'mode': 'browser', 'viewport': {'width': 80, 'height': 60}})
    bframe = browser_viewer.capture('b1', bsession['session_id'], since_frame_id=0)['frame']
    assert bframe['mime'] == 'image/jpeg' and bframe['width'] == 80 and browsers.calls == 1
    btaken = browser_viewer.takeover('b1', {'session_id': bsession['session_id'], 'actor': 'owner', 'engaged': True})
    with pytest.raises(ValueError, match='authorized browser operation'):
        browser_viewer.input('b1', {'session_id': bsession['session_id'], 'frame_id': bframe['frame_id'],
                                    'action': 'click', 'x': 1, 'y': 1, 'control_token': btaken['control_token']})
