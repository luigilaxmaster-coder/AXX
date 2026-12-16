import threading
import base64
import io
import pytest
from PIL import Image

from backend.workspaces.desktop_mission import parse_step, run, validate_goal


class Desktop:
    def __init__(self): self.opened = False
    def observe(self, sid):
        return {'running':True, 'windows':[{'title':'Editor'}] if self.opened else [], 'pointer':'X=0\nY=0'}
    def preview_frame(self, sid):
        out = io.BytesIO(); Image.new('RGB', (1024,768)).save(out, format='PNG')
        return {'frame_sha256':'a'*64, 'png_base64':base64.b64encode(out.getvalue()).decode()}
    def files(self, sid): return {'files':[]}
    def operation(self, sid, op, params): return {'operation':op, 'parameters':params}


class Commands:
    def __init__(self): self.receipt = None; self.cancelled = False
    def prepare(self, command, inputs, **kwargs):
        assert command == 'axx.spaces.desktop.control' and kwargs['channel'] == 'model'
        self.receipt = {'operation_id':'op', 'state':'awaiting_approval', 'requires_approval':True, 'inputs':inputs}
        return self.receipt
    def get(self, oid): return self.receipt
    def cancel(self, oid): self.cancelled = True; self.receipt['state'] = 'cancelled'


def test_step_validation_and_bound_frame():
    op, params = parse_step('{"operation":"click","parameters":{"x":5,"y":7}}', 'a'*64, [])
    assert op == 'click' and params['frame_sha256'] == 'a'*64
    for raw in ('{"operation":"stop","parameters":{}}',
                '{"operation":"click","parameters":{"x":5,"y":7,"frame_sha256":"x"}}',
                '{"operation":"export","parameters":{"name":"x","sha256":"a"}}'):
        with pytest.raises(ValueError): parse_step(raw, 'a'*64, [])
    with pytest.raises(ValueError): validate_goal({'export_name':'../x'})


def test_owner_approval_and_independent_window_readback():
    desktop, commands = Desktop(), Commands()
    events = []
    def emit(kind, data):
        events.append(kind)
        if kind == 'desktop.step_pending':
            assert commands.receipt['state'] == 'awaiting_approval' and not desktop.opened
            desktop.opened = True  # Simulate the owner's execution and the observed effect.
            commands.receipt.update(state='succeeded', output={'state':'confirmed'})
    result = run(sid='s', instruction='Abrir editor', goal={'window_title':'Editor'}, desktop=desktop,
                 commands=commands, infer=lambda _, image: {'ok':image.startswith('data:image/jpeg;'),'content':'{"operation":"launch","parameters":{"app":"message"}}'},
                 control={'cancel':threading.Event(),'pause':threading.Event()}, emit=emit)
    assert result['verified'] and len(result['steps']) == 1
    assert events == ['desktop.step_pending','desktop.step_resolved'] and not commands.cancelled


def test_rejected_step_without_effect_replans_with_error_context():
    desktop, commands = Desktop(), Commands()
    prompts, steps = [], []
    def emit(kind, data):
        steps.append(kind)
        if kind == 'desktop.step_pending':
            if steps.count('desktop.step_pending') == 1:
                commands.receipt.update(state='failed', evidence={'effect_uncertain': False}, output=None)
            else:
                desktop.opened = True
                commands.receipt.update(state='succeeded', output={'state': 'confirmed'}, evidence={})
    def infer(prompt, image):
        prompts.append(prompt)
        return {'ok': True, 'content': '{"operation":"launch","parameters":{"app":"message"}}'}
    result = run(sid='s', instruction='Abrir editor', goal={'window_title': 'Editor'}, desktop=desktop,
                 commands=commands, infer=infer,
                 control={'cancel': threading.Event(), 'pause': threading.Event()}, emit=emit)
    assert result['verified'] and len(result['steps']) == 2
    assert result['steps'][0].get('replanned') is True
    assert 'errores' in prompts[1] and 'launch' in prompts[1]


def test_cancellation_revokes_unapproved_step():
    desktop, commands = Desktop(), Commands()
    control = {'cancel':threading.Event(),'pause':threading.Event()}
    def emit(kind, data):
        if kind == 'desktop.step_pending': control['cancel'].set()
    with pytest.raises(InterruptedError):
        run(sid='s', instruction='Abrir', goal={'window_title':'Editor'}, desktop=desktop, commands=commands,
            infer=lambda _, image: {'ok':True,'content':'{"operation":"launch","parameters":{"app":"message"}}'},
            control=control, emit=emit)
    assert commands.cancelled and not desktop.opened
