"""Local acceptance: no external providers, personal data or network services."""
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler

import pytest

from backend.agents.http_api import EvolutionHttpRuntime
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


def until(fn, seconds=35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(.03)
    raise AssertionError('Condition did not become true')


def test_archives_atomic_selection_and_no_file_deletion(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'state.db')
    spaces = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', leases)
    try:
        rows = []
        for name in ['a', 'b']:
            s = spaces.create({'owner_act_id': 'FORGE', 'display_name': name})
            sid = s['space_id']
            if name == 'b':
                link = tmp_path / 'external.txt'
                link.write_text('keep')
                s, _ = spaces.intake(sid, str(link))
            s = spaces.lifecycle(sid, {'state': 'ARCHIVED', 'revision': s['revision']})
            rows.append(dict(space_id=sid, revision=s['revision']))
        folder = spaces.folder(rows[0]['space_id'])
        (folder / 'owned.txt').write_text('keep')
        def manage(action, items):
            return spaces.manage_archives(dict(action=action, items=items))['items']
        assert manage('inspect', rows)[1]['external'] == 1
        with pytest.raises(ValueError):
            manage('delete_records', rows)
        with pytest.raises(ValueError):
            manage('restore', [rows[0], dict(rows[1], revision=1)])
        assert manage('inspect', rows)[0]['removable']
        manage('restore', rows[1:])
        assert spaces.detail(rows[1]['space_id'])['space']['lifecycle_state'] == 'READY'
        manage('delete_records', rows[:1])
        assert link.read_text() == (folder / 'owned.txt').read_text() == 'keep'
        assert rows[0]['space_id'] not in [s['space_id'] for s in spaces.listing()['spaces']]
    finally:
        spaces.close()
        leases.close()


def test_backpressure_recovers_and_workers_exit():
    from backend.server import ThreadedHTTPServer
    release = threading.Event()

    class TestServer(ThreadedHTTPServer):
        worker_limit = 2
        waiting_limit = 1

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/slow':
                release.wait(12)
            self.send_response(204)
            self.end_headers()

    server = TestServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    clients = []
    def request(path):
        c = HTTPConnection(*server.server_address, timeout=8)
        clients.append(c)
        c.request('GET', path)
        return c
    try:
        for n in [1, 2]:
            request('/slow')
            until(lambda: server.worker_status()['active'] == n, 5)
        request('/queued')
        until(lambda: server.worker_status()['queued'] == 1, 4)
        assert request('/overflow').getresponse().status == 503
        release.set()
        assert all(c.getresponse().status == 204 for c in clients[:3])
        assert request('/health').getresponse().status == 204
        until(lambda: not server.worker_status()['active'])
        assert server.worker_status() == dict(active=0, peak=2, rejected=1, queued=0, limit=2)
    finally:
        release.set()
        for c in clients:
            c.close()
        server.shutdown()
        server.server_close()
        thread.join(5)
    until(lambda: not any(t.name.startswith('axx-http-') for t in threading.enumerate()), 3)


@pytest.mark.skipif(os.name != 'nt', reason='Requires Windows AppContainer')
def test_two_real_acts_takeover_and_restart(tmp_path):
    db, store = tmp_path / 'state.db', tmp_path / 'evo'
    rt = EvolutionHttpRuntime(db_path=db, storage_dir=store, inference_adapter=None)
    spaces = rt.spaces
    runs = []
    try:
        for act in ['FORGE', 'SCOUT']:
            s = spaces.create(dict(owner_act_id=act, display_name='Local ' + act))
            sid = s['space_id']
            root = spaces.folder(sid)
            (root / (act + '.txt')).write_text(act)
            order = dict(instruction='Genera un inventario de archivos con PowerShell', revision=s['revision'], tools=True, console=True)
            mid = spaces.run(sid, order)['mission']['mission_id']
            assert spaces.run(sid, order)['mission']['mission_id'] == mid
            runs.append((sid, mid, act, root))
        sid, mid, act, root = runs[0]
        def on_screen(sid):
            return next((a for row in spaces.screens(sid)['screens'] for a in row['acts'] if a.get('console')), None)
        frame = until(lambda: on_screen(sid))
        assert frame['console']['pid'] > 0
        direct = dict(mission_id=mid, act_id=act)
        spaces.direct_run(sid, dict(direct, action='take'))
        until(lambda: act in rt.missions.act_controls(mid)[0])
        (root / 'nuevo.txt').write_text('actualizado')
        spaces.direct_run(sid, dict(direct, action='give', text='Lista de archivos con CMD'))
        def finished(mid):
            mission = rt.missions.get_mission(mid)
            return mission if mission['status'] != 'running' else None
        for sid, mid, act, folder in runs:
            mission = until(lambda: finished(mid))
            assert mission['status'] == 'completed', mission['result']['node_results']['space-owner']
            assert not any(e['event_type'] == 'act.model_called' for e in mission['events'])
            result = next(folder.glob('resultado-*.json'))
            proof = mission['artifacts'][act.lower()]['files'][result.name]
            assert hashlib.sha256(result.read_bytes()).hexdigest() == proof
            data = json.loads(spaces.open_file(sid, result.name)['text'])
            assert act + '.txt' in data['output'] and data['exit_code'] == 0
            if act == 'FORGE':
                assert 'nuevo.txt' in data['output'] and 'SCOUT' not in data['output']
            else:
                assert 'FORGE' not in data['output'] and frame['console']['pid'] != data['pid']
            print(act, mid, data['pid'], data['shell'], proof, flush=True)
            spaces.detail(sid)
        a, b = runs
        _, resource = spaces.intake(a[0], str(next(a[3].glob('resultado-*.json'))))
        receipt = spaces.handoff(a[0], dict(target_space_id=b[0], resource_id=resource['resource_id'],
                                             revision=spaces.detail(a[0])['space']['revision']))
        assert receipt['verified_sha256'] == resource['sha256']
    finally:
        rt.close()
    restored = EvolutionHttpRuntime(db_path=db, storage_dir=store, inference_adapter=None)
    try:
        for sid, mid, act, folder in runs:
            assert restored.spaces.detail(sid)['missions'][0]['mission_id'] == mid
            assert restored.spaces.folder(sid) == folder
    finally:
        restored.close()
