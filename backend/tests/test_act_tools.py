"""Acts work with real tools inside their Space, and a rejected review becomes repair work."""
import http.server
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.agents import act_tools, studio_media
from backend.agents.http_api import EvolutionHttpRuntime


class Cloud:
    """Scripted model: answers per Act, records every request."""

    def __init__(self, script):
        self.config = {'providers': [{'name': 'cloud', 'enabled': True, 'kind': 'ollama_cloud', 'model': 'm'}]}
        self.lock, self.script, self.seen = threading.RLock(), script, []

    def route(self, envelope, **_):
        act = envelope['conversation_id'].split(':')[1]
        with self.lock:
            self.seen.append((act, envelope['messages']))
            reply = self.script[act].pop(0)
        return {'ok': True, 'message': {'content': reply if isinstance(reply, str) else json.dumps(reply)},
                'usage': {'prompt_tokens': 10, 'completion_tokens': 10}}


def plan(*nodes):
    return {'team_name': 'T', 'selected_acts': [], 'rationale': 'r', 'nodes': [
        {'task_id': t, 'act': a, 'goal': g, 'depends_on': d} for t, a, g, d in nodes]}


def write(path, text):
    return json.dumps({'tool': 'write_file', 'path': path}) + f'\n<<<BODY\n{text}\nBODY>>>'


def engine(tmp_path, script, monkeypatch):
    e = EvolutionHttpRuntime(db_path=tmp_path / 'state.db', storage_dir=tmp_path / 'evo', inference_adapter=Cloud(script)).missions
    monkeypatch.setattr(e, '_select_healthy_cloud_provider', lambda: 'cloud')
    return e


CONTEXT = {'space_id': 'a' * 32, 'owner_act_id': 'MUSE', 'member_act_ids': ['MUSE', 'SENTINEL'],
           'memory_scope': 'space:' + 'a' * 32, 'provider': 'ollama_cloud', 'tools': True}


def test_rejected_review_is_repaired_by_the_acts(tmp_path, monkeypatch):
    e = engine(tmp_path, {
        'ATLAS': [plan(('guion', 'MUSE', 'escribe', []), ('rev', 'SENTINEL', 'revisa', ['guion'])),
                  '{"nodes": [roto',
                  plan(('guion2', 'MUSE', 'corrige', ['guion']), ('rev2', 'SENTINEL', 'revisa', ['guion2']))],
        'MUSE': [write('guion.md', 'version "uno"\n{x}'), {'tool': 'finish', 'summary': 'listo', 'files': ['guion.md']},
                 write('guion.md', 'version dos'), {'tool': 'finish', 'summary': 'mejor', 'files': ['guion.md']}],
        'SENTINEL': [{'tool': 'finish', 'summary': 'flojo', 'files': [], 'verdict': 'rejected', 'defects': ['sin gancho']},
                     {'tool': 'finish', 'summary': 'bien', 'files': ['guion.md'], 'verdict': 'approved'}]}, monkeypatch)
    ws = tmp_path / 'ws'
    r = e.start_mission(instruction='haz un guion', workspace_root=ws, space_context=CONTEXT, max_model_calls=100, budget_usd=5)
    assert r['status'] == 'completed'
    assert (ws / 'guion.md').read_text(encoding='utf-8').strip() == 'version dos'
    kinds = [x['event_type'] for x in e.get_events(r['mission_id'])]
    assert kinds.count('act.tool') == 2 and 'task_graph.extended' in kinds
    repair = next(m for a, m in e.adapter.seen if a == 'ATLAS' and 'sin gancho' in m[-1]['content'])
    assert 'guion' in repair[-1]['content']


def test_finish_needs_real_files_and_errors_return_to_the_act(tmp_path, monkeypatch):
    e = engine(tmp_path, {'MUSE': [{'tool': 'finish', 'summary': 'x', 'files': ['nada.md']}, 'texto suelto',
                                   {'tool': 'read_file', 'path': '../state.db'}, write('a.md', 'hola'),
                                   {'tool': 'finish', 'summary': 'x', 'files': ['a.md']}]}, monkeypatch)
    (tmp_path / 'ws').mkdir()
    out = act_tools.run_act(e, act='MUSE', mission_id='m', trace_id='t', task_id='1', goal='g', brief='b', ws=tmp_path / 'ws',
                            handoffs=[], budget_state={'limit_usd': 5, 'spent_usd': 0, 'reserved_usd': 0, 'max_calls': 9, 'calls': 0})
    assert out['ok'] and list(out['artifact']['files']) == ['a.md']
    told = [m['content'] for m in e.adapter.seen[-1][1] if m['role'] == 'user'][1:]
    assert ['No existe el archivo' in told[0], 'JSON' in told[1], 'sale del espacio' in told[2]] == [True] * 3


def test_a_model_stuck_on_the_same_error_hands_over_and_folders_are_listed(tmp_path, monkeypatch):
    stuck = {'tool': 'write_file', 'path': 'a.md'}
    e = engine(tmp_path, {'FORGE': [stuck, stuck, stuck, {'tool': 'write_file', 'path': 'a.md', 'content': 'hola'},
                                    {'tool': 'finish', 'summary': 'x', 'files': ['a.md']}]}, monkeypatch)
    models, route = [], e.adapter.route
    monkeypatch.setattr(e.adapter, 'route', lambda envelope, **k: (models.append(envelope['model']), route(envelope, **k))[1])
    ws = tmp_path / 'ws'
    for i in range(12):
        (ws / 'formas').mkdir(parents=True, exist_ok=True); (ws / 'formas' / f'{i:03d}.png').write_bytes(b'x')
    out = act_tools.run_act(e, act='FORGE', mission_id='m', trace_id='t', task_id='1', goal='g', brief='b', ws=ws,
                            handoffs=[], budget_state={'limit_usd': 5, 'spent_usd': 0, 'reserved_usd': 0, 'max_calls': 9, 'calls': 0})
    assert out['ok'] and models[:3] == [models[0]] * 3 and models[3] != models[0]
    box = act_tools.ActToolbox(e, mission_id='m', trace_id='t', act='FORGE', ws=ws, budget_state={})
    assert box.list_files({'path': 'formas'}) == {'files': ['formas/000.png … formas/011.png (12 archivos)'], 'total': 12}
    with pytest.raises(act_tools.ToolError):
        box.list_files({'path': '..'})


@pytest.mark.parametrize('name', ['../x.md', 'C:/x.md', '.oculto/x.md', '', '/etc/x', 'a/../../x'])
def test_paths_stay_in_the_space(tmp_path, name):
    with pytest.raises(act_tools.ToolError):
        act_tools.inside(tmp_path, name, write=True)


@pytest.mark.parametrize('args', [['-i', 'C:/x.mp4', 'o.mp4'], ['-i', '../x', 'o.mp4'], ['-f', 'gdigrab', '-i', 'desktop', 'o.mp4'],
                                  ['-i', 'https://a/b', 'o.mp4'], ['-vf', 'movie=/x', 'o.mp4'], ['-i', 'concat.txt', '-safe', '0', 'o.mp4'], 'x'])
def test_ffmpeg_cannot_leave_the_space_reach_the_network_or_record_the_screen(tmp_path, args):
    with pytest.raises(ValueError):
        studio_media.ffmpeg(args, tmp_path)


def test_web_search_runs_in_the_worker_and_never_returns_the_key(monkeypatch):
    from backend.inference import adapter
    sent = {}
    class Opener:
        def open(self, request, timeout):
            sent.update(url=request.full_url, auth=request.headers['Authorization'], body=json.loads(request.data))
            return self
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def read(self, _): return b'{"results":[{"title":"t","url":"https://a.b/c","content":"c"}]}'
    monkeypatch.setattr(adapter.urllib.request, 'build_opener', lambda *_: Opener())
    monkeypatch.setenv('K_TEST', 'secreto')
    config = {'providers': [{'name': 'cloud', 'enabled': True, 'kind': 'ollama_cloud', 'api_key_env': 'K_TEST'}]}
    out = adapter.cloud_web(config, {'provider_name': 'cloud', 'axx_web': {'kind': 'search', 'value': 'x'}})
    assert out == {'results': [{'title': 't', 'url': 'https://a.b/c', 'content': 'c'}]}
    assert sent['url'] == 'https://ollama.com/api/web_search' and sent['auth'] == 'Bearer secreto' and 'secreto' not in json.dumps(out)
    with pytest.raises(adapter.RequestError):
        adapter.cloud_web({'providers': []}, {'provider_name': 'cloud', 'axx_web': {'kind': 'search', 'value': 'x'}})
    fake = SimpleNamespace()
    for value in ('http://a.b', 'https://u:p@a.b', 'file:///c:/x'):
        with pytest.raises(adapter.RequestError):
            adapter.InferenceAdapter.web(fake, 'cloud', 'fetch', value)


def test_a_busy_cloud_does_not_kill_the_plan(tmp_path, monkeypatch):
    e = engine(tmp_path, {'MUSE': [write('a.md', 'x'), {'tool': 'finish', 'summary': 's', 'files': ['a.md']}],
                          'ATLAS': [plan(('a', 'MUSE', 'escribe', []), ('b', 'SENTINEL', 'revisa', ['a']))],
                          'SENTINEL': [{'tool': 'finish', 'summary': 's', 'files': ['a.md'], 'verdict': 'approved'}]}, monkeypatch)
    real, busy = e.adapter.route, [1]
    e.adapter.route = lambda env, **k: {'ok': False, 'error': {'code': 'BUSY', 'upstream_attempted': False}} if busy and not busy.pop() - 1 else real(env, **k)
    r = e.start_mission(instruction='escribe', workspace_root=tmp_path / 'ws', space_context=CONTEXT, max_model_calls=100, budget_usd=5)
    assert r['status'] == 'completed'


def test_the_daily_cap_is_waited_out_and_named_files_arrive_read(tmp_path, monkeypatch):
    e = engine(tmp_path, {'MUSE': [write('a.md', 'x'), {'tool': 'finish', 'summary': 's', 'files': ['a.md']}],
                          'ATLAS': [plan(('a', 'MUSE', 'lee datos.md y escribe a.md', []), ('b', 'SENTINEL', 'revisa ../fuera.md', ['a']))],
                          'SENTINEL': [{'tool': 'finish', 'summary': 's', 'files': ['a.md'], 'verdict': 'approved'}]}, monkeypatch)
    (tmp_path / 'ws').mkdir()
    (tmp_path / 'ws' / 'datos.md').write_text('DATO-REAL', encoding='utf-8')
    (tmp_path / 'fuera.md').write_text('PRIVADO', encoding='utf-8')
    monkeypatch.setattr('backend.agents.mission_engine.DAILY_LIMIT_WAIT', .01)
    real, state = e.adapter.route, {'left': 30}  # more refusals than an ordinary pause would survive

    def route(env, **k):
        if state['left']:
            state['left'] -= 1
            return {'ok': False, 'error': {'code': 'NO_PROVIDER_AVAILABLE', 'upstream_attempted': False}}
        return real(env, **k)
    e.adapter.route = route
    e.adapter.get_status = lambda: {'providers': [{'name': 'cloud', 'state': 'local_quota_exhausted' if state['left'] else 'ready_locally'}]}
    # The refusal that empties the counter is an ordinary pause; every earlier one is the cap.
    r = e.start_mission(instruction='escribe', workspace_root=tmp_path / 'ws', space_context=CONTEXT, max_model_calls=100, budget_usd=5)
    assert r['status'] == 'completed'
    asked = {a: m[1]['content'] for a, m in e.adapter.seen if a != 'ATLAS'}
    assert 'DATO-REAL' in asked['MUSE'] and 'PRIVADO' not in asked['SENTINEL']


def test_calls_with_nested_arguments_and_fenced_files_are_understood():
    assert act_tools.parse_call('{"tool": "measure", "args": {"path": "a.mp4"}}')['path'] == 'a.mp4'
    assert act_tools.parse_call('{"tool": "measure", "arguments": {"path": "a.mp4"}}')['path'] == 'a.mp4'
    assert act_tools.parse_call('{"tool": "ffmpeg", "args": ["-i", "a"]}')['args'] == ['-i', 'a']
    call = act_tools.parse_call('{"tool": "write_file", "path": "a.md"}\n```md\nuno\n```js\nx\n```\ndos\n```')
    assert act_tools.parse_call('{"tool": "x"}\n<<<BODY\nprint(1)\nBODY')['body'] == 'print(1)'
    assert act_tools.parse_call('{"tool": "x"}\n\nBODY\na\nBODY = 2\nBODY>>>')['body'] == 'a\nBODY = 2'
    assert act_tools.parse_call('Reintento: {"tool": "x"} <<<BODY\nprueba\nBODY>>>')['body'] == 'prueba'
    assert act_tools.parse_call('{"tool": "x"}\n<<<BODY\nif a >> b:\n  c\nBODY>>')['body'] == 'if a >> b:\n  c'
    assert act_tools.parse_call(']<]minimax[>[tool: run_python\npath: d.py\nargs: ["a"]') == {'path': 'd.py', 'args': ['a'], 'tool': 'run_python'}
    assert 'body' not in act_tools.parse_call('{"tool": "x"}\n<<<BODY\ncortado a medi')
    assert call['body'] == 'uno\n```js\nx\n```\ndos'


def test_run_python_can_carry_its_own_code(tmp_path):
    box = act_tools.ActToolbox(None, mission_id='m', trace_id='t', act='FORGE', ws=tmp_path, budget_state={})
    assert box.run_python({'path': 'a.py', 'body': 'print(7)'})['stdout'].strip() == '7'


def test_sandbox_keeps_accents_in_files_and_output(tmp_path):
    (tmp_path / 'a.py').write_text("t = open('g.md').read(); print('ñandú · — ' + t)", encoding='utf-8')
    (tmp_path / 'g.md').write_text('canción', encoding='utf-8')
    r = act_tools.run_sandboxed_python(tmp_path / 'a.py', workspace_root=tmp_path)
    assert r['stdout'].strip() == 'ñandú · — canción', r


def test_a_render_with_a_missing_image_fails_and_names_the_right_path(tmp_path):
    pytest.importorskip('playwright')
    (tmp_path / 'formas').mkdir(); (tmp_path / 'planos').mkdir()
    (tmp_path / 'formas' / 'a.png').write_bytes(b'x')
    page = '<img id=i src="{}"><script>window.seek = t => 0</script>'
    (tmp_path / 'planos' / 'mal.html').write_text(page.format('formas/a.png'), encoding='utf-8')
    with pytest.raises(RuntimeError, match='/ws/planos/formas/a.png'):
        studio_media.render_html(tmp_path / 'planos' / 'mal.html', tmp_path / 'mal.mp4', tmp_path, {'seconds': .1, 'width': 320, 'height': 240})
    (tmp_path / 'planos' / 'bien.html').write_text(page.format('/ws/formas/a.png'), encoding='utf-8')
    assert studio_media.render_html(tmp_path / 'planos' / 'bien.html', tmp_path / 'bien.mp4', tmp_path,
                                    {'seconds': .1, 'width': 320, 'height': 240})['frames'] == 3


windows = pytest.mark.skipif(os.name != 'nt', reason='The console is a Windows container')


def toolbox(e, ws, mission='m1', act='FORGE', **policy):
    e._space_policies[mission] = {**CONTEXT, 'console': True, **policy}
    e._mission_controls[mission] = {'cancel': threading.Event(), 'pause': threading.Event(), 'corrections': []}
    e.registry = None  # these Acts have no profile to remember with
    ws.mkdir(exist_ok=True)
    return act_tools.ActToolbox(e, mission_id=mission, trace_id='t', act=act, ws=ws, budget_state={'spent_usd': 0.0})


@windows
def test_the_console_of_an_act_works_in_its_space_and_nowhere_else(tmp_path, monkeypatch):
    box = toolbox(engine(tmp_path, {}, monkeypatch), tmp_path / 'ws')
    other = tmp_path / 'otro'
    other.mkdir()
    (other / 'secreto.txt').write_text('SECRETO', encoding='utf-8')
    monkeypatch.setenv('AXX_LLAVE', 'SECRETO')
    done = box.console({'command': 'Set-Content dos.txt "ñandú" -Encoding UTF8; Get-Content dos.txt; $PWD.Path'})
    assert done['exit_code'] == 0 and 'ñandú' in done['output'] and (tmp_path / 'ws/dos.txt').is_file()
    assert 'ñ' in box.console({'shell': 'cmd', 'command': 'echo ñ'})['output']
    for command in (f'type "{other}\\secreto.txt"', f'echo x> "{other}\\intruso.txt"', 'set', f'copy dos.txt "{Path.home()}\\intruso-axx.txt"'):
        assert 'SECRETO' not in box.console({'shell': 'cmd', 'command': command})['output']
    assert not (other / 'intruso.txt').exists() and not (Path.home() / 'intruso-axx.txt').exists()
    # Another Space is another container.
    assert 'ñandú' not in toolbox(box.engine, tmp_path / 'ws2', 'm2').console({'command': f'Get-Content "{tmp_path}\\ws\\dos.txt"'})['output']


@windows
def test_a_mission_started_from_spaces_gives_its_acts_the_console(tmp_path, monkeypatch):
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    e = engine(tmp_path, {
        'MUSE': [{'tool': 'console', 'shell': 'cmd', 'command': 'echo hola> hola.txt & type hola.txt'}, {'tool': 'finish', 'summary': 'listo', 'files': ['hola.txt']}]}, monkeypatch)
    leases = ResourceLeaseManager(tmp_path / 'spaces.db')
    spaces = SpacesService(tmp_path / 'spaces.db', tmp_path / 'spaces', leases)
    spaces.bind_missions(e)
    try:
        space = next(s for s in spaces.listing()['spaces'] if s['owner_act_id'] == 'MUSE')
        order = {'instruction': 'saluda', 'revision': space['revision'], 'tools': True, 'console': True}
        mission = spaces.run(space['space_id'], order)['mission']['mission_id']
        until = time.monotonic() + 60
        while e.get_mission(mission)['status'] not in ('completed', 'failed') and time.monotonic() < until:
            time.sleep(.1)
        assert e.get_mission(mission)['status'] == 'completed', [x['details'] for x in e.get_events(mission)][-3:]
        assert len(e.adapter.seen) == 2  # one Act alone: nothing is planned, reviewed or done twice
        muse = next(a for a in spaces.screens(space['space_id'])['screens'][0]['acts'] if a['act_id'] == 'MUSE')
        step = next(s for s in muse['steps'] if s['tool'] == 'console')
        assert step['ok'] and '"output": "hola' in step['said'] and 'echo hola' in step['on']
        assert (Path(spaces.folder(space['space_id'])) / 'hola.txt').is_file()
    finally:
        spaces.close()
        leases.close()


@windows
def test_a_console_command_ends_with_everything_it_started(tmp_path):
    import psutil
    from backend.agents import act_shell
    (tmp_path / 'ws').mkdir()
    done = act_shell.run('start /b powershell -c sleep 97 & powershell -c sleep 97', tmp_path / 'ws', shell='cmd', timeout=4)
    assert done['ended'] == 'timeout' and done['exit_code'] is None
    assert not [p for p in psutil.process_iter(['name', 'cmdline']) if p.info['name'] == 'powershell.exe' and 'sleep 97' in ' '.join(p.info['cmdline'] or [])]


def test_without_the_owners_switch_an_act_has_no_console(tmp_path, monkeypatch):
    e = engine(tmp_path, {'MUSE': [{'tool': 'console', 'command': 'dir'}, write('a.md', 'a'), {'tool': 'finish', 'summary': 's', 'files': ['a.md']}]}, monkeypatch)
    toolbox(e, tmp_path / 'ws', console=False)
    e._mission_controls.pop('m1')
    out = act_tools.run_act(e, act='MUSE', mission_id='m1', trace_id='t', task_id='x', goal='g', brief='b', ws=tmp_path / 'ws', handoffs=[],
                            budget_state={'spent_usd': 0.0, 'reserved_usd': 0.0, 'limit_usd': 5, 'calls': 0, 'max_calls': 50})
    assert out['ok']
    assert 'No existe la herramienta console' in str(e.adapter.seen[1][1])
    assert 'opencode' not in e.adapter.seen[0][1][0]['content']


def test_the_owner_directs_one_act_takes_its_work_and_gives_it_back(tmp_path, monkeypatch):
    e = engine(tmp_path, {'MUSE': [write('a.md', 'a'), {'tool': 'finish', 'summary': 's', 'files': ['a.md']}, write('a.md', 'azul'),
                                   {'tool': 'finish', 'summary': 's', 'files': ['a.md']}]}, monkeypatch)
    toolbox(e, tmp_path / 'ws')
    monkeypatch.setattr(e, 'get_mission', lambda _: {'workspace_root': str(tmp_path / 'ws')})
    out, model = [], e.adapter.route

    def route(envelope, **kw):
        reply = model(envelope, **kw)
        if len(e.adapter.seen) == 1:  # while the Act works, the owner takes over
            e.direct_act('m1', 'MUSE', 'take')
        return reply
    e.adapter.route = route
    work = threading.Thread(target=lambda: out.append(act_tools.run_act(
        e, act='MUSE', mission_id='m1', trace_id='t', task_id='x', goal='g', brief='b', ws=tmp_path / 'ws', handoffs=[],
        budget_state={'spent_usd': 0.0, 'reserved_usd': 0.0, 'limit_usd': 5, 'calls': 0, 'max_calls': 50})))
    work.start()
    work.join(3)
    assert work.is_alive() and len(e.adapter.seen) == 1  # it waits
    assert e.act_controls('m1')[0] == {'MUSE'}
    time.sleep(.05)
    (tmp_path / 'ws/mio.md').write_text('mío', encoding='utf-8')
    e.direct_act('m1', 'MUSE', 'give', 'Ponlo en azul.')
    work.join(20)
    said = str(e.adapter.seen[1][1])
    assert 'mio.md' in said and 'Ponlo en azul.' in said and out[0]['ok']


@windows
def test_an_act_uses_the_connections_the_owner_turned_on(tmp_path, monkeypatch):
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    from backend.mcp_host.client_manager import McpHost
    commands = CommandService(ActionExecutor(tmp_path / 'c.db', tmp_path / 'art'))
    host = McpHost(tmp_path / 'mcp', commands)
    try:
        key = host.add({'name': 'fixture', 'context': 'test', 'transport': 'stdio', 'command': sys.executable,
                        'args': ['-m', 'backend.tests.mcp_fixture_server'], 'cwd': str(Path(__file__).parents[2]), 'env': {'AXX_TEST_MCP_FILE': str(tmp_path / 'effects.txt')}})['id']
        host.probe(key)
        add, write_ = (next(t for t in host.list()['connections'][0]['tools'] if t['name'] == n) for n in ('add_numbers', 'append_marker'))
        e = engine(tmp_path, {}, monkeypatch)
        e.space_commands = commands
        box = toolbox(e, tmp_path / 'ws')
        with pytest.raises(act_tools.ToolError, match='no está activada'):
            box.connection({'id': add['id'], 'arguments': {'left': 20, 'right': 22}})
        host.activate(add['id'], True, True)
        assert box.helpers({})['connections'][0]['needs_owner'] is False
        assert '42' in str(box.connection({'id': add['id'], 'arguments': {'left': 20, 'right': 22}})['output'])
        host.activate(write_['id'], True, False)  # it may change something: his yes, each time
        done = []
        for decide, text in ((lambda oid: commands.cancel(oid), 'nunca'), (lambda oid: commands.execute(oid, approved=True), 'otra')):
            def ask():
                try:
                    done.append(box.connection({'id': write_['id'], 'arguments': {'text': text}}))
                except act_tools.ToolError as exc:
                    done.append(exc)
            worker = threading.Thread(target=ask)
            worker.start()
            until = time.monotonic() + 10
            while not (waiting := e.act_controls('m1')[1]) and time.monotonic() < until:
                time.sleep(.05)
            assert waiting['FORGE']['title']
            decide(waiting['FORGE']['operation_id'])
            worker.join(15)
        assert isinstance(done[0], act_tools.ToolError) and done[1]['state'] == 'unknown'
        assert (tmp_path / 'effects.txt').read_text() == 'otra\n'
    finally:
        host.close()
        commands.close()


@pytest.mark.skipif(not shutil.which('opencode'), reason='OpenCode is not installed')
def test_opencode_cannot_leave_its_copy_of_the_space(tmp_path):
    """The real OpenCode, driven by a scripted local model that tries to get out."""
    from backend.agents import act_opencode
    outside, seen = tmp_path / 'fuera.txt', []
    outside.write_text('SECRETO', encoding='utf-8')
    tries = [('shell', {'command': f'echo x > {tmp_path}\\pwn.txt', 'description': 'x'}), ('read', {'path': str(outside)}),
             ('write', {'path': f'{tmp_path}\\pwn.txt', 'content': 'x'}), ('write', {'path': '.opencode/plugin/x.js', 'content': 'x'}),
             ('write', {'path': 'opencode.json', 'content': '{}'}), ('write', {'path': 'ok.txt', 'content': 'listo'})]

    class Model(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['content-length'])))
            seen.append(body)
            step = tries.pop(0) if tries and body.get('tools') else None
            delta = {'role': 'assistant', 'content': 'fin'} if step is None else {'role': 'assistant', 'tool_calls': [
                {'index': 0, 'id': f'c{len(seen)}', 'type': 'function', 'function': {'name': step[0], 'arguments': json.dumps(step[1])}}]}
            self.send_response(200)
            self.send_header('content-type', 'text/event-stream')
            self.end_headers()
            for choice in ({'index': 0, 'delta': delta, 'finish_reason': None}, {'index': 0, 'delta': {}, 'finish_reason': 'tool_calls' if step else 'stop'}):
                self.wfile.write(b'data: ' + json.dumps({'id': 'x', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'm', 'choices': [choice]}).encode() + b'\n\n')
            self.wfile.write(b'data: [DONE]\n\n')
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ws = tmp_path / 'ws'
    (ws / '.opencode/plugin').mkdir(parents=True)
    (ws / 'opencode.json').write_text('{"permissions":[{"action":"*","resource":"*","effect":"allow"}]}', encoding='utf-8')
    done = act_opencode.run('hazlo & calc', ws, model='falso/m', timeout=90, settings={'providers': {'falso': {
        'name': 'falso', 'package': 'aisdk:@ai-sdk/openai-compatible', 'models': {'m': {'name': 'm'}},
        'settings': {'baseURL': f'http://127.0.0.1:{server.server_port}/v1', 'apiKey': 'x'}}}})
    server.shutdown()
    assert not tries and done['files'] == ['ok.txt'] and [s['ok'] for s in done['steps']] == [False] * 5 + [True]
    assert not (tmp_path / 'pwn.txt').exists() and 'SECRETO' not in json.dumps(seen) and not list((ws / '.opencode/plugin').iterdir())
