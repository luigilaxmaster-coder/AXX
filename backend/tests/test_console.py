"""The owner's CMD and PowerShell inside AXX: real shells, his folder, accents, answers, stop and close."""
import os
import time

import pytest

from backend.agents.console import ConsoleService, folders

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='CMD and PowerShell are Windows shells')


def wait(console, ready, seconds=25):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        state = console.read()
        if ready(state):
            return state
        time.sleep(.05)
    raise AssertionError(state)


def shown(state):
    return [(i['kind'], i['text'].strip()) for i in state['items']]


@pytest.fixture
def service():
    s = ConsoleService()
    yield s
    s.close()


@pytest.mark.parametrize('shell', ['cmd', 'powershell'])
def test_a_shell_stays_open_keeps_its_folder_and_shows_accents(service, tmp_path, monkeypatch, shell):
    monkeypatch.setenv('AXX_LLAVE', 'SECRETO')
    (tmp_path / 'dentro').mkdir()
    c = service.get(service.open(shell, str(tmp_path))['id'])
    c.send('echo "hola ñandú"\ncd dentro')  # typed before the prompt appears: nothing is lost
    state = wait(c, lambda s: s['cwd'].endswith('dentro') and not s['busy'])
    assert [t for k, t in shown(state) if k == 'command'] == ['echo "hola ñandú"', 'cd dentro']
    assert 'hola ñandú' in str(shown(state)[1]) and '\x1b' not in str(state) and 'axx;' not in str(state)
    c.send('set' if shell == 'cmd' else 'Get-ChildItem env: | Out-String')
    assert 'SECRETO' not in str(wait(c, lambda s: not s['busy'] and len(s['items']) > 3))
    before = c.read()['rev']
    c.send('echo b')
    assert [i['kind'] for i in wait(c, lambda s: not s['busy'] and s['rev'] > before + 2) and c.read(before)['items']] == ['command', 'output']


def test_a_program_gets_its_answer_and_stop_leaves_the_console_open(service, tmp_path):
    c = service.get(service.open('cmd', str(tmp_path))['id'])
    c.send('set /p x=nombre: ')
    wait(c, lambda s: 'nombre:' in str(s))
    c.send('luis')
    wait(c, lambda s: not s['busy'])
    c.send('echo [%x%]')
    wait(c, lambda s: '[luis]' in str(s) and not s['busy'])
    c.send('ping -n 60 127.0.0.1')
    wait(c, lambda s: '127.0.0.1' in str(s['items'][-1]['text']) and s['items'][-1]['kind'] == 'output')
    c.stop()
    wait(c, lambda s: not s['busy'])
    c.send('echo sigue')
    assert ('output', 'sigue') in shown(wait(c, lambda s: 'sigue' in str(s) and not s['busy']))


def test_a_loop_of_the_shell_itself_can_be_stopped(service, tmp_path):
    c = service.get(service.open('powershell', str(tmp_path))['id'])
    wait(c, lambda s: not s['busy'])
    c.send('while($true){}')
    time.sleep(.5)
    c.stop()
    c.send('echo sigue')
    assert ('output', 'sigue') in shown(wait(c, lambda s: ('output', 'sigue') in shown(s)))


def test_closing_ends_the_shell_and_wrong_folders_are_refused(service, tmp_path):
    opened = service.open('cmd', str(tmp_path))
    process = service.get(opened['id']).process
    service.end(opened['id'])
    assert process.wait(5) is not None and service.listing() == {'consoles': []}
    for path in (r'\\equipo\carpeta', 'relativa', str(tmp_path / 'no'), '\0'):
        with pytest.raises(ValueError):
            service.open('cmd', path)
    with pytest.raises(ValueError):
        service.open('bash', str(tmp_path))


def test_the_folder_picker_goes_down_and_up(tmp_path):
    (tmp_path / 'b').mkdir()
    (tmp_path / 'A').mkdir()
    (tmp_path / '.git').mkdir()
    (tmp_path / 'f.txt').write_text('x')
    here = folders(str(tmp_path))
    assert [f['name'] for f in here['folders']] == ['A', 'b'] and here['parent'] == str(tmp_path.resolve().parent)
    assert folders()['folders'] and folders(tmp_path.anchor)['parent'] == ''
