"""Exercise the opt-in ConPTY path with real Windows processes, not the line adapter."""
import os
from pathlib import Path
import sys
import time

import psutil
import pytest

from backend.agents.console import ConsoleService

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows pseudoconsole')


@pytest.fixture
def service():
    service = ConsoleService()
    yield service
    service.close()


def until(c, text, since=0):
    end = time.monotonic() + 12
    output = ''
    while time.monotonic() < end:
        state = c.read(since, follow=True)
        output += state['data']
        since = state['rev']
        if text in output:
            return state, output
        if not state['open']:
            break
    pytest.fail(f'Missing terminal output {text!r}')


@pytest.mark.parametrize('shell', ['cmd', 'powershell'])
def test_terminal_real_shell(service, tmp_path, shell):
    opened = service.open(shell, str(tmp_path), terminal=True, cols=100, rows=27)
    c = service.get(opened['id'])
    state, output = until(c, '>')
    assert state['backend'] == 'conpty' and '\x1b[' in output
    assert 'data' not in service.listing()['consoles'][0]
    c.send('echo "ABCD"')
    state, _ = until(c, 'ABCD', state['rev'])
    c.send('\r')
    state, _ = until(c, 'ABCD', state['rev'])
    assert c.read(state['rev'])['data'].find('ABCD') < 0
    for bad in [None, '', 1, 'a'*20001]:
        with pytest.raises(ValueError):
            c.send(bad)
    service.end(c.id)
    assert not psutil.pid_exists(state['pid'])


def test_terminal_non_line_input_dimensions_and_job(service, tmp_path):
    probe = tmp_path / 'probe.py'
    probe.write_text(
        'import os, msvcrt, time\n'
        'print("READING", flush=True)\n'
        'key = msvcrt.getwch()\n'
        'size = os.get_terminal_size()\n'
        'print(f"key={ord(key)} size={size.columns}x{size.lines}", flush=True)\n'
        'time.sleep(60)\n', encoding='utf-8')
    c = service.get(service.open('cmd', str(tmp_path), terminal=True)['id'])
    c.send(f'"{Path(sys.executable)}" probe.py\r')
    state, _ = until(c, 'READING')
    c.resize(93, 21)
    c.send('k')
    state, _ = until(c, 'key=107 size=93x21', state['rev'])
    children = psutil.Process(state['pid']).children(recursive=True)
    assert children
    service.end(c.id)
    assert not psutil.wait_procs(children, timeout=3)[1]
