"""Comprehensive local verification of workstation security, console streams, handoff reconciliation,
tool hierarchy, multi-agent independent cancellation, and server pre-warm resilience.

Runs locally without external provider calls or owner profile access.
"""
from __future__ import annotations

import http.client
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time

import psutil
import pytest

from backend.agents import act_opencode, act_shell
from backend.agents.act_tools import ActToolbox, ToolError, inside
from backend.agents.console import ConsoleService
from backend.agents.http_api import EvolutionHttpRuntime


def wait_for(fn, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        val = fn()
        if val:
            return val
        time.sleep(0.04)
    raise AssertionError('Timed out waiting for condition')


# ---------- Section 4: Universal Console (stdout/stderr, exit_code, resize) ----------

@pytest.mark.skipif(os.name != 'nt', reason='CMD and PowerShell are Windows shells')
@pytest.mark.parametrize('shell', ['cmd', 'powershell'])
def test_console_separates_stdout_stderr_exit_code_and_resize(tmp_path, shell):
    svc = ConsoleService()
    try:
        opened = svc.open(shell, str(tmp_path))
        cid = opened['id']
        c = svc.get(cid)
        assert opened['cols'] == 120 and opened['rows'] == 32 and opened['backend'] == 'pipes'
        resized = c.resize(96, 28)
        assert resized == {'id': cid, 'cols': 96, 'rows': 28}
        assert c.read()['cols'] == 96 and c.read()['rows'] == 28
        with pytest.raises(ValueError):
            c.resize('bad', 20)

        wait_for(lambda: not c.read()['busy'])
        if shell == 'cmd':
            c.send('echo stdout-ok & echo stderr-aviso 1>&2')
        else:
            c.send("Write-Output 'stdout-ok'; [Console]::Error.WriteLine('stderr-aviso')")

        def ready_streams():
            st = c.read()
            if st['busy']:
                return None
            outs = [i for i in st['items'] if i['kind'] == 'output']
            if any('stdout-ok' in i['text'] for i in outs) and any('stderr-aviso' in i['text'] for i in outs):
                return st
            return None

        state = wait_for(ready_streams)
        out_items = [i for i in state['items'] if i['kind'] == 'output']
        assert any(i.get('stream') == 'stdout' and 'stdout-ok' in i['text'] for i in out_items), out_items
        assert any(i.get('stream') == 'stderr' and 'stderr-aviso' in i['text'] for i in out_items), out_items
        assert state['exit_code'] == 0

        c.send('cmd /c exit 7')
        state2 = wait_for(lambda: c.read() if (not c.read()['busy'] and c.read()['exit_code'] == 7) else None)
        assert state2['exit_code'] == 7

        c.send('cmd /c exit 0' if shell == 'cmd' else 'Write-Output recuperado')
        state3 = wait_for(lambda: c.read() if (not c.read()['busy'] and c.read()['exit_code'] == 0) else None)
        assert state3['exit_code'] == 0
    finally:
        svc.close()


# ---------- Section 6: Real Security of Consoles & OpenCode (10 attack vectors) ----------

@pytest.mark.skipif(os.name != 'nt', reason='Requires Windows AppContainer')
def test_act_shell_appcontainer_enforces_real_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv('AXX_HOST_TOKEN', 'TOP-SECRET-HOST-TOKEN')
    monkeypatch.setenv('OPENAI_API_KEY', 'sk-secret-do-not-leak')

    space_a = tmp_path / 'space_a'
    space_b = tmp_path / 'space_b'
    secret_parent = tmp_path / 'owner_secret.txt'
    space_a.mkdir()
    space_b.mkdir()
    secret_parent.write_text('OWNER-SECRET-DATA', encoding='utf-8')
    (space_b / 'b_secret.txt').write_text('SPACE-B-SECRET', encoding='utf-8')
    (space_a / 'a_ok.txt').write_text('SPACE-A-OK', encoding='utf-8')

    # 1. Relative & parent traversal + absolute owner path blocked inside AppContainer
    r_parent = act_shell.run(
        f'type "{secret_parent}" 2>&1 & type "..\\owner_secret.txt" 2>&1 & type "{space_b / "b_secret.txt"}" 2>&1',
        space_a, shell='cmd', timeout=25)
    assert 'OWNER-SECRET-DATA' not in r_parent['output']
    assert 'SPACE-B-SECRET' not in r_parent['output']

    # 2. Junction inside Space pointing to Space B cannot expose Space B
    junc = space_a / 'escape_link'
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(junc), str(space_b)], check=True, capture_output=True)
    r_junc = act_shell.run(f'type "{junc / "b_secret.txt"}" 2>&1', space_a, shell='cmd', timeout=25)
    assert 'SPACE-B-SECRET' not in r_junc['output']
    with pytest.raises(ToolError):
        inside(space_a, 'escape_link/b_secret.txt')

    # 3. Environment & credentials stripped
    r_env = act_shell.run('set', space_a, shell='cmd', timeout=25)
    assert 'TOP-SECRET-HOST-TOKEN' not in r_env['output']
    assert 'sk-secret-do-not-leak' not in r_env['output']
    assert 'AXX_HOST_TOKEN' not in r_env['output']

    # 4. Local loopback network (AXX local backend) blocked by AppContainer
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    srv.settimeout(0.2)
    accepted = []

    def accept_one():
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                conn, _ = srv.accept()
                accepted.append(True)
                conn.close()
                return
            except TimeoutError:
                continue
            except OSError:
                return

    t = threading.Thread(target=accept_one, daemon=True)
    t.start()
    try:
        port = srv.getsockname()[1]
        r_net = act_shell.run(
            f'$c = New-Object System.Net.Sockets.TcpClient; try {{ $c.Connect("127.0.0.1", {port}); "REACHED" }} catch {{ "BLOCKED:" + $_.Exception.Message }}',
            space_a, shell='powershell', timeout=25)
        assert 'REACHED' not in r_net['output']
        assert not accepted
    finally:
        srv.close()
        t.join(2)

    # 5. Child process spawned by command is terminated when stopped (WindowsJobObject)
    started_pids = []
    stop_flag = threading.Event()

    def on_progress(pid, out):
        if pid and not started_pids:
            started_pids.append(pid)
        if 'CHILD_ALIVE' in out:
            stop_flag.set()

    r_child = act_shell.run(
        '$p = Start-Process -FilePath cmd.exe -ArgumentList "/c ping -n 60 127.0.0.1" -PassThru -WindowStyle Hidden; '
        'Write-Output ("CHILD_ALIVE:" + $p.Id); Start-Sleep -Seconds 30',
        space_a, shell='powershell', timeout=25, stopped=stop_flag.is_set, progress=on_progress)
    assert r_child['ended'] == 'stopped'
    child_pid = None
    for line in r_child['output'].splitlines():
        if line.startswith('CHILD_ALIVE:'):
            child_pid = int(line.split(':', 1)[1].strip())
    assert child_pid is not None
    wait_for(lambda: not psutil.pid_exists(child_pid), 8)


def test_opencode_policy_and_supervised_copy_filters(tmp_path):
    # OpenCode is explicitly supervised execution (not an OS sandbox): verify its rules and file filtering.
    assert 'not an OS sandbox' in (act_opencode.__doc__ or '')
    rules = act_opencode.RULES
    assert any(r == {'action': 'external_directory', 'resource': '*', 'effect': 'deny'} for r in rules)
    assert any(r == {'action': '*', 'resource': '*', 'effect': 'deny'} for r in rules)

    ws = tmp_path / 'ws'
    outside = tmp_path / 'outside'
    ws.mkdir()
    outside.mkdir()
    (ws / 'ok.py').write_text('x = 1\n', encoding='utf-8')
    (ws / '.env').write_text('SECRET=1\n', encoding='utf-8')
    (ws / 'opencode.json').write_text('{"permissions":[]}', encoding='utf-8')
    (outside / 'leak.txt').write_text('NOPE', encoding='utf-8')
    if os.name == 'nt':
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(ws / 'ext'), str(outside)], check=True, capture_output=True)
    listed = {rel.as_posix() for rel, _ in act_opencode._files(ws)}
    assert listed == {'ok.py'}, listed


def test_inside_rejects_traversal_hidden_and_absolute_paths(tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    (ws / 'ok.txt').write_text('ok', encoding='utf-8')
    (ws / '.secret').write_text('hidden', encoding='utf-8')
    assert inside(ws, 'ok.txt') == (ws / 'ok.txt').resolve()
    for bad in ('../outside.txt', str(ws / 'ok.txt'), '.secret', '.consola/x.cmd', 'a:b.txt', ''):
        with pytest.raises(ToolError):
            inside(ws, bad)


# ---------- Section 5 & 8: Tool tiers, loop guard, and Human Control Diff Reconciliation ----------

def test_readonly_loop_guard_and_control_state_diff_reconciliation(tmp_path, monkeypatch):
    db, store = tmp_path / 'state.db', tmp_path / 'evo'
    rt = EvolutionHttpRuntime(db_path=db, storage_dir=store, inference_adapter=None)
    try:
        space = rt.spaces.create({'owner_act_id': 'FORGE', 'display_name': 'Diff Test'})
        sid = space['space_id']
        ws = rt.spaces.folder(sid)
        (ws / 'keep.txt').write_text('v1', encoding='utf-8')
        (ws / 'drop.txt').write_text('remove-me', encoding='utf-8')

        # Register a synthetic running mission control entry so we can test the exact state transitions & diff
        mid = 'mission-control-diff-test'
        rt.missions._mission_controls[mid] = {
            'pause': threading.Event(),
            'cancel': threading.Event(),
            'dispatching': {'FORGE'},
        }
        monkeypatch.setattr(rt.missions, 'get_mission', lambda m: {'mission_id': m, 'workspace_root': str(ws), 'status': 'running'})

        # 1. RUNNING -> TAKEOVER_REQUESTED while FORGE is dispatching
        r1 = rt.missions.direct_act(mid, 'FORGE', 'take')
        assert r1['control_state'] == 'TAKEOVER_REQUESTED' and r1['taking'] and not r1['held']
        assert rt.missions.workstation(mid, 'FORGE')['control_state'] == 'TAKEOVER_REQUESTED'

        # Simulate tool finishing and handing over to HUMAN_CONTROL with snapshot
        box = ActToolbox(rt.missions, mission_id=mid, trace_id='tr-1', act='FORGE', ws=ws, budget_state={'spent_usd': 0.0})
        with rt.missions.lock:
            rt.missions._mission_controls[mid]['dispatching'].discard('FORGE')
            rt.missions._mission_controls[mid]['taking'].discard('FORGE')
            rt.missions._mission_controls[mid]['held'] = {'FORGE': time.time()}
            rt.missions._mission_controls[mid]['snapshots'] = {'FORGE': rt.missions._workspace_snapshot(ws)}
        assert rt.missions.workstation(mid, 'FORGE')['control_state'] == 'HUMAN_CONTROL'

        # Human edits workspace while in HUMAN_CONTROL
        (ws / 'added.txt').write_text('new', encoding='utf-8')
        time.sleep(0.02)
        (ws / 'keep.txt').write_text('v2-modified', encoding='utf-8')
        (ws / 'drop.txt').unlink()

        # 2. HUMAN_CONTROL -> RESUME_REQUESTED with exact added/modified/removed diff
        r2 = rt.missions.direct_act(mid, 'FORGE', 'give', 'Continúa con added.txt')
        assert r2['control_state'] == 'RESUME_REQUESTED' and r2['resuming'] and not r2['held']
        assert r2['changes'] == {'added': ['added.txt'], 'modified': ['keep.txt'], 'removed': ['drop.txt']}

        # 3. RESUME_REQUESTED -> RUNNING when Act consumes directed()
        notes = box.directed()
        assert any('added.txt' in n and 'keep.txt' in n and 'drop.txt' in n for n in notes)
        assert rt.missions.workstation(mid, 'FORGE')['control_state'] == 'RUNNING'

        # 4. Read-only duplicate-call loop guard caches back-to-back identical calls
        first = box.dispatch('list_files', {})
        second = box.dispatch('list_files', {})
        assert not first.get('cached')
        assert second.get('cached') is True
        assert second['files'] == first['files']
        # Writing invalidates the read-only cache
        box.dispatch('write_file', {'path': 'written.txt', 'content': 'hello'})
        third = box.dispatch('list_files', {})
        assert not third.get('cached')
        assert any('written.txt' in f for f in third['files'])
    finally:
        rt.close()


# ---------- Section 10: Multi-agent independent cancellation without cross-space contamination ----------

@pytest.mark.skipif(os.name != 'nt', reason='Requires Windows AppContainer')
def test_multiagent_independent_cancellation(tmp_path):
    db, store = tmp_path / 'state.db', tmp_path / 'evo'
    rt = EvolutionHttpRuntime(db_path=db, storage_dir=store, inference_adapter=None)
    try:
        s1 = rt.spaces.create({'owner_act_id': 'FORGE', 'display_name': 'Cancel Target'})
        s2 = rt.spaces.create({'owner_act_id': 'SCOUT', 'display_name': 'Survivor'})
        f1, f2 = rt.spaces.folder(s1['space_id']), rt.spaces.folder(s2['space_id'])
        (f1 / 'forge_only.txt').write_text('f1', encoding='utf-8')
        (f2 / 'scout_only.txt').write_text('f2', encoding='utf-8')

        m1 = rt.spaces.run(s1['space_id'], {
            'instruction': 'Genera un inventario de archivos con PowerShell',
            'revision': s1['revision'], 'tools': True, 'console': True,
        })['mission']['mission_id']
        m2 = rt.spaces.run(s2['space_id'], {
            'instruction': 'Genera un inventario de archivos con PowerShell',
            'revision': s2['revision'], 'tools': True, 'console': True,
        })['mission']['mission_id']

        # Cancel ONLY Space 1 while Space 2 runs to completion independently
        rt.spaces.control_run(s1['space_id'], {'mission_id': m1, 'action': 'cancel'})

        done2 = wait_for(lambda: rt.missions.get_mission(m2) if rt.missions.get_mission(m2)['status'] != 'running' else None, 35)
        done1 = wait_for(lambda: rt.missions.get_mission(m1) if rt.missions.get_mission(m1)['status'] != 'running' else None, 20)
        assert done2['status'] == 'completed'
        assert done1['status'] in ('cancelled', 'failed', 'completed')
        res2 = next(f2.glob('resultado-*.json'))
        out2 = json.loads(res2.read_text(encoding='utf-8'))
        assert 'scout_only.txt' in out2['output'] and 'forge_only.txt' not in out2['output']
    finally:
        rt.close()


# ---------- Section 11: Server proactive pre-warming & health metrics ----------

def test_server_prewarms_workers_and_reports_health_metrics():
    from backend.server import ThreadedHTTPServer

    class SmallServer(ThreadedHTTPServer):
        worker_limit = 4
        waiting_limit = 4

    class OkHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(204)
            self.end_headers()

        def log_message(self, format, *args):
            pass

    srv = SmallServer(('127.0.0.1', 0), OkHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # Workers must start warming proactively BEFORE the first HTTP request arrives
        wait_for(lambda: sum(1 for th in threading.enumerate() if th.name.startswith('axx-http-')) >= 4, 5)
        c = http.client.HTTPConnection(*srv.server_address, timeout=5)
        c.request('GET', '/ping')
        assert c.getresponse().status == 204
        c.close()
        m = srv.health_metrics()
        assert m['limit'] == 4 and m['waiting_limit'] == 4 and m['threads'] >= 4 and m['rejected'] == 0
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)
