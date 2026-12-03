import os
import subprocess
from unittest import mock

from backend.agents.agent_transports import _probe_process


def test_probe_uses_a_bounded_noninteractive_process():
    with mock.patch('backend.agents.agent_transports.subprocess.run') as run:
        _probe_process(['example', '--version'])

    args, kwargs = run.call_args
    assert args == (['example', '--version'],)
    assert kwargs['capture_output'] is True
    assert kwargs['text'] is True
    assert kwargs['timeout'] == 10
    if os.name == 'nt':
        assert kwargs['creationflags'] & subprocess.CREATE_NO_WINDOW
        assert kwargs['startupinfo'].dwFlags & subprocess.STARTF_USESHOWWINDOW
        assert kwargs['startupinfo'].wShowWindow == subprocess.SW_HIDE
