from pathlib import Path
import re
import pytest
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService, ACTS


def test_persistent_spaces_and_handoff(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    initial = service.listing()['spaces']
    assert len(initial) == len(ACTS) == 12
    source, target = initial[:2]
    file = tmp_path / 'example.txt'
    file.write_text('verified', encoding='utf-8')
    source, resource = service.intake(source['space_id'], str(file))
    body = dict(target_space_id=target['space_id'], resource_id=resource['resource_id'], revision=source['revision'])
    copied = service.handoff(source['space_id'], body)
    assert Path(copied['path']).read_text(encoding='utf-8') == 'verified'
    assert copied['verified_sha256'] == resource['sha256']
    assert service.handoff(source['space_id'], body) == copied
    service.close()
    service = SpacesService(db, tmp_path / 'spaces', leases)
    assert [s['space_id'] for s in service.listing()['spaces']] == [s['space_id'] for s in initial]
    service.close()
    leases.close()


def test_revision_and_changed_source_rejected(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    source, target = service.listing()['spaces'][:2]
    file = tmp_path / 'a.txt'
    file.write_text('first')
    source, resource = service.intake(source['space_id'], str(file))
    with pytest.raises(ValueError):
        service.lifecycle(source['space_id'], dict(state='PAUSED', revision=1))
    file.write_text('changed')
    with pytest.raises(ValueError, match='changed'):
        service.handoff(source['space_id'], dict(target_space_id=target['space_id'],
            resource_id=resource['resource_id'], revision=source['revision']))
    with pytest.raises(ValueError):
        service.create(dict(owner_act_id='FORGE', space_type='DESKTOP'))
    service.close()
    leases.close()


def test_create_idempotency(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    request = dict(owner_act_id='FORGE', display_name='Project', idempotency_key='request-1')
    assert service.create(request) == service.create(request)
    with pytest.raises(ValueError):
        service.create({**request, 'owner_act_id': 'PRISM'})
    service.close()
    leases.close()

def test_prepare_resource_preserves_original_and_is_idempotent(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = service.listing()['spaces'][0]
    source = tmp_path / 'original.txt'
    source.write_text('original')
    space, resource = service.intake(space['space_id'], str(source))
    body = dict(resource_id=resource['resource_id'], revision=space['revision'])
    updated, prepared = service.prepare_resource(space['space_id'], body)
    assert source.read_text() == Path(prepared['path']).read_text() == 'original'
    assert Path(prepared['path']).parent == Path(space['workspace_root'])
    assert service.prepare_resource(space['space_id'], body) == (updated, prepared)
    service.close()
    leases.close()

def test_project_snapshot_handoff_and_secret_exclusion(tmp_path):
    db = tmp_path / 'state.db'; leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    source, target = service.listing()['spaces'][:2]
    project = tmp_path / 'project'; (project / 'src').mkdir(parents=True)
    (project / 'src' / 'main.py').write_text('print(1)')
    (project / '.env').write_text('private')
    source, resource = service.intake(source['space_id'], str(project))
    assert resource['manifest']['excluded_count'] == 1
    source, prepared = service.prepare_resource(source['space_id'],
        dict(resource_id=resource['resource_id'], revision=source['revision']))
    copied = service.handoff(source['space_id'], dict(target_space_id=target['space_id'],
        resource_id=prepared['resource_id'], revision=source['revision']))
    assert (Path(copied['path']) / 'src' / 'main.py').read_text() == 'print(1)'
    assert not (Path(copied['path']) / '.env').exists()
    assert copied['verified_sha256'] == resource['sha256']
    service.close(); leases.close()


def test_project_changed_after_intake_rejected(tmp_path):
    db = tmp_path / 'state.db'; leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = service.listing()['spaces'][0]
    project = tmp_path / 'project'; project.mkdir(); (project / 'a.txt').write_text('a')
    space, resource = service.intake(space['space_id'], str(project))
    (project / 'a.txt').write_text('b')
    with pytest.raises(ValueError, match='changed'):
        service.prepare_resource(space['space_id'], dict(resource_id=resource['resource_id'], revision=space['revision']))
    service.close(); leases.close()

def test_parallel_spaces_and_cooperative_controls(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    class Missions:
        def __init__(self):
            self.rows = {}; self.lock = threading.Lock()
        def start_mission(self, **kwargs):
            assert kwargs['enforce_reserve'] and kwargs['async_run']
            with self.lock:
                mid = 'mission-' + str(len(self.rows))
                self.rows[mid] = {'status': 'running', 'events': []}
            return {'mission_id': mid}
        def get_mission(self, mid): return self.rows[mid]
        def pause_mission(self, mid): return {'paused': True}
    db = tmp_path / 'state.db'; leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases); missions = Missions(); service.bind_missions(missions)
    spaces = service.listing()['spaces']
    def run(space):
        return service.run(space['space_id'], dict(instruction='Prepare report', revision=space['revision']))
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(run, spaces))
    assert len({r['mission']['mission_id'] for r in results}) == 12
    assert run(spaces[0])['mission']['mission_id'] == results[0]['mission']['mission_id']
    sid = spaces[0]['space_id']; mid = results[0]['mission']['mission_id']
    assert service.control_run(sid, dict(mission_id=mid, action='pause'))['receipt']['paused']
    missions.rows[mid]['status'] = 'blocked_provider_quota'
    assert service.detail(sid)['missions'][0]['status'] == 'BLOCKED_PROVIDER_QUOTA'
    service.close(); leases.close()


def test_occupancy_matches_hibernation_guards(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = service.listing()['spaces'][0]
    sid = space['space_id']
    assert space['occupancy'] == {'browser_bound': False, 'desktop_bound': False, 'window_bound': False, 'active_runs': 0, 'last_run_status': None}
    with service.lock, service.db:
        service.db.execute('INSERT INTO space_browser_v1 VALUES (?, ?)', (sid, '{}'))
    space = next(s for s in service.listing()['spaces'] if s['space_id'] == sid)
    assert space['occupancy']['browser_bound'] is True
    with pytest.raises(ValueError, match='browser'):
        service.lifecycle(sid, dict(state='SUSPENDED', revision=space['revision']))
    with service.lock, service.db:
        service.db.execute('DELETE FROM space_browser_v1 WHERE space_id=?', (sid,))
    hibernated = service.lifecycle(sid, dict(state='SUSPENDED', revision=space['revision']))
    assert hibernated['lifecycle_state'] == 'SUSPENDED'
    # Hibernation persists across a restart and resumes without inventing a binding.
    service.close()
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = next(s for s in service.listing()['spaces'] if s['space_id'] == sid)
    assert (space['lifecycle_state'], space['occupancy']['browser_bound']) == ('SUSPENDED', False)
    assert service.lifecycle(sid, dict(state='READY', revision=space['revision']))['lifecycle_state'] == 'READY'
    # The stored record never carries the derived occupancy.
    assert 'occupancy' not in service._get(sid)
    service.close()
    leases.close()


def test_members_assignment_is_validated_fenced_and_audited(tmp_path):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    space = service.listing()['spaces'][0]
    sid, owner = space['space_id'], space['owner_act_id']
    other = next(a for a in ACTS if a != owner)
    updated = service.members(sid, {'member_act_ids': [owner, other], 'revision': space['revision']})
    assert updated['member_act_ids'] == [owner, other] and updated['revision'] == space['revision'] + 1
    with pytest.raises(ValueError, match='revision'):
        service.members(sid, {'member_act_ids': [owner], 'revision': space['revision']})
    with pytest.raises(ValueError, match='responsible'):
        service.members(sid, {'member_act_ids': [other], 'revision': updated['revision']})
    with pytest.raises(ValueError, match='members'):
        service.members(sid, {'member_act_ids': [owner, 'NOBODY'], 'revision': updated['revision']})
    with pytest.raises(ValueError):
        service.members(sid, {'member_act_ids': [owner], 'revision': updated['revision'], 'grant': 'admin'})
    events = service.detail(sid)['events']
    assert events[0]['kind'] == 'space.members' and events[0]['data']['after'] == [owner, other]
    service.close()
    service = SpacesService(db, tmp_path / 'spaces', leases)
    assert service._get(sid)['member_act_ids'] == [owner, other]
    service.close()
    leases.close()



def test_restart_releases_space_whose_mission_died_with_the_process(tmp_path):
    import sqlite3
    from backend.agents.mission_engine import AutonomousMissionEngine
    db = tmp_path / 'state.db'
    service = SpacesService(db, tmp_path / 'spaces', ResourceLeaseManager(db))
    sid = service.listing()['spaces'][0]['space_id']
    # A previous process left one dispatched mission and one dispatch that never got an identity.
    engine_db = tmp_path / 'missions.db'
    AutonomousMissionEngine(db_path=engine_db, registry=None, routines=None, ambient=None, nexus_skills=None)
    with sqlite3.connect(engine_db) as conn:
        conn.execute("INSERT INTO autonomous_missions VALUES ('m-dead','t','running','x','w','{}','{}','{}','{}',1,NULL)")
    with service.db:
        service.db.execute("INSERT INTO space_runs_v1 VALUES('k1',?,'m-dead','RUNNING',NULL,'x')", (sid,))
        service.db.execute("INSERT INTO space_runs_v1 VALUES('k2',?,NULL,'STARTING',NULL,'y')", (sid,))
        space = service._get(sid); space['active_missions'].append('m-dead'); service._save(space)
    engine = AutonomousMissionEngine(db_path=engine_db, registry=None, routines=None, ambient=None, nexus_skills=None)
    assert engine.get_mission('m-dead')['status'] == 'interrupted'
    service.bind_missions(engine)
    with service.lock:
        assert service.listing()['spaces'][0]['active_missions'] == []  # the list itself notices, no detail call
    rows = dict(service.db.execute('SELECT request_key, status FROM space_runs_v1 WHERE space_id=?', (sid,)).fetchall())
    assert rows == {'k1': 'INTERRUPTED', 'k2': 'INTERRUPTED'}
    assert service._get(sid)['active_missions'] == []
    # Nothing is re-dispatched, and the space can be suspended again.
    assert service.lifecycle(sid, {'state': 'SUSPENDED', 'revision': service._get(sid)['revision']})['lifecycle_state'] == 'SUSPENDED'


def test_mission_graph_is_the_real_taskgraph_with_event_states():
    """G3.5: Mission Flow shows real nodes, edges and states; blocked follows failures like the scheduler."""
    mission = {'task_graph': {'nodes': [
        {'task_id': 'review', 'act': 'SENTINEL', 'goal': 'Revisa', 'depends_on': ['build']},  # listed before its dependency
        {'task_id': 'build', 'act': 'FORGE', 'goal': 'Construye', 'depends_on': ['spec']},
        {'task_id': 'spec', 'act': 'ATLAS', 'goal': 'Define', 'depends_on': []},
        {'task_id': 'docs', 'act': 'MUSE', 'goal': 'Documenta', 'depends_on': ['spec', 'ghost']},
    ]}, 'events': [
        {'event_type': 'act.started', 'details': {'task_id': 'spec'}},
        {'event_type': 'act.failed', 'details': {'task_id': 'spec'}},
        {'event_type': 'task_graph.generated', 'details': {}},
    ]}
    graph = {n['task_id']: n for n in SpacesService._mission_graph(mission)}
    assert graph['spec']['state'] == 'failed'
    assert graph['build']['state'] == 'blocked' and graph['review']['state'] == 'blocked'
    assert graph['docs']['depends_on'] == ['spec']  # an edge to an unknown node is never drawn
    assert SpacesService._mission_graph({'task_graph': {}, 'events': []}) == []
    running = SpacesService._mission_graph({'task_graph': mission['task_graph'], 'events': [
        {'event_type': 'act.started', 'details': {'task_id': 'spec'}}, {'event_type': 'act.completed', 'details': {'task_id': 'spec'}},
        {'event_type': 'act.started', 'details': {'task_id': 'build'}}]})
    assert [n['state'] for n in running] == ['waiting', 'running', 'done', 'waiting']


def test_assign_specialist_by_text_or_voice_goes_through_typed_command(tmp_path):
    """G4: «asigna a SCOUT al space de FORGE» resolves to a typed command and changes membership with readback."""
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    executor = ActionExecutor(tmp_path / 'ops.db', tmp_path / 'artifacts')
    executor.runtime_services['spaces_service'] = service
    commands = CommandService(executor)
    forge = next(s for s in service.listing()['spaces'] if s['owner_act_id'] == 'FORGE')
    for source in ('text', 'voice'):
        resolved = commands.resolve('Asigna a SCOUT al Space de ' + forge['display_name'], source)
        assert resolved['match'] == 'exact' and resolved['command_id'] == 'axx.spaces.members.add', resolved
        assert resolved['inputs'] == {'act': 'SCOUT', 'space': forge['display_name'].lower()}, resolved
    assert commands.resolve('asigna a NADIE al space de FORGE').get('command_id') != 'axx.spaces.members.add'
    prepared = commands.prepare('axx.spaces.members.add', resolved['inputs'], 'voice')
    result = commands.execute(prepared['operation_id'])
    assert result['state'] == 'succeeded' and result['postconditions_passed'] is True, result
    assert 'SCOUT' in service.detail(forge['space_id'])['space']['member_act_ids']
    # Repeating it is idempotent; an unknown Space never guesses.
    again = commands.execute(commands.prepare('axx.spaces.members.add', resolved['inputs'], 'text')['operation_id'])
    assert again['state'] == 'succeeded' and again['output']['already_member'] is True, again
    missing = commands.execute(commands.prepare('axx.spaces.members.add', {'act': 'SCOUT', 'space': 'no existe'}, 'text')['operation_id'])
    assert missing['state'] != 'succeeded' and 'No encuentro' in str(missing.get('error')), missing
    service.close(); leases.close()


def test_listing_reports_latest_run_status_for_cards(tmp_path):
    class Missions:
        def __init__(self): self.rows = {}
        def start_mission(self, **kwargs):
            mid = 'mission-' + str(len(self.rows)); self.rows[mid] = {'status': 'running', 'events': []}; return {'mission_id': mid}
        def get_mission(self, mid): return self.rows[mid]
    db = tmp_path / 'state.db'; leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases); missions = Missions(); service.bind_missions(missions)
    card = lambda sid: next(s for s in service.listing()['spaces'] if s['space_id'] == sid)['occupancy']
    space = service.listing()['spaces'][0]; sid = space['space_id']
    first = service.run(sid, dict(instruction='Primera', revision=space['revision']))['mission']['mission_id']
    assert card(sid)['last_run_status'] in ('STARTING', 'RUNNING') and card(sid)['active_runs'] == 1
    missions.rows[first]['status'] = 'failed'
    service.detail(sid)  # reconciliation happens where it already does
    assert (card(sid)['last_run_status'], card(sid)['active_runs']) == ('FAILED', 0)
    second = service.run(sid, dict(instruction='Segunda', revision=service._get(sid)['revision']))['mission']['mission_id']
    missions.rows[second]['status'] = 'completed'; service.detail(sid)
    # The newest run wins, so an old failure no longer marks the Space as needing attention.
    assert card(sid)['last_run_status'] == 'COMPLETED'
    other = service.listing()['spaces'][1]['space_id']
    assert card(other)['last_run_status'] is None
    service.close(); leases.close()

def test_every_space_event_has_words_for_the_owner_and_live_frames_do_not_bury_them(tmp_path):
    root = Path(__file__).parents[2]
    ui = (root / '1.AXX/scripts/spaces/spaces-studio.js').read_text(encoding='utf-8')
    kinds = {kind for source in (root / 'backend/workspaces').glob('*.py')
             for kind in re.findall(r"'((?:space|mission|resource|desktop|browser|window|viewer)\.[a-z_.]+)'(?=,| if)", source.read_text(encoding='utf-8')) if '._event(' in source.read_text(encoding='utf-8')}
    assert len(kinds) > 25
    assert not sorted(kind for kind in kinds - {'viewer.frame.captured'} if f"'{kind}': '" not in ui)
    service = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', ResourceLeaseManager(tmp_path / 'state.db'))
    sid = service.listing()['spaces'][0]['space_id']
    before = service.detail(sid)['events']
    for _ in range(120):
        service._event(sid, 'viewer.frame.captured', {})
    assert before and service.detail(sid)['events'] == before


def test_the_screen_of_each_act_is_its_real_work(tmp_path):
    from types import SimpleNamespace
    leases = ResourceLeaseManager(tmp_path / 'state.db')
    service = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', leases)
    space = service.create(dict(owner_act_id='FORGE', display_name='Luna', idempotency_key='k'))
    sid, root = space['space_id'], Path(space['workspace_root'])
    root.mkdir(parents=True, exist_ok=True)
    (root / 'luna.txt').write_bytes(b'1. La Luna\n' * 400)
    (root / 'portada.svg').write_text('<svg/>', encoding='utf-8')
    (tmp_path / 'secreto.txt').write_text('fuera del Space', encoding='utf-8')
    tool = lambda act, name, ok=True, result='{}', **args: {'act_id': act, 'event_type': 'act.tool', 'ts_utc': 't', 'details': {'tool': name, 'ok': ok, 'args': args, 'result': result}}
    state = lambda act, kind, task: {'act_id': act, 'event_type': kind, 'details': {'task_id': task}}
    mission = {'mission_id': 'm1', 'instruction': 'Tres datos\nmás', 'status': 'running', 'workspace_root': str(root), 'artifacts': {'MUSE': {'svg': str(root / 'portada.svg')}},
               'task_graph': {'nodes': [{'task_id': f'T{n}', 'act': act, 'goal': 'g'} for n, act in enumerate(('FORGE', 'MUSE', 'SCOUT', 'ATLAS', 'PULSE'))]},
               'events': [state('FORGE', 'act.started', 'T0'), tool('FORGE', 'read_file', path='nada.txt'), tool('FORGE', 'write_file', path='luna.txt'), tool('FORGE', 'reply', False),
                          state('MUSE', 'act.completed', 'T1'), state('SCOUT', 'act.started', 'T2'), tool('SCOUT', 'web_search', query='luna', result='{"results": []}'),
                          state('ATLAS', 'act.started', 'T3'), tool('ATLAS', 'read_file', path='../../secreto.txt', result='rechazado')]}
    service.missions = SimpleNamespace(get_mission=lambda mid: mission)
    assert service.screens() == {'screens': []}
    with service.db:
        service.db.execute("INSERT INTO space_runs_v1(request_key,space_id,mission_id,status,instruction) VALUES('r',?,'m1','RUNNING','x')", (sid,))
    small, = service.screens()['screens']
    acts = {a['act_id']: a for a in small['acts']}
    assert (small['space_id'], small['instruction']) == (sid, 'Tres datos')
    assert (acts['FORGE']['screen']['title'], acts['FORGE']['state'], len(acts['FORGE']['screen']['text'])) == ('luna.txt', 'running', 900)
    assert [s['tool'] for s in acts['FORGE']['steps']] == ['read_file', 'write_file']
    assert acts['MUSE']['screen']['mime'] == 'image/svg+xml'
    assert acts['SCOUT']['screen'] == {'kind': 'web_search', 'title': 'luna', 'text': '{"results": []}', 'ok': True}
    assert 'fuera del Space' not in str(small)
    assert (acts['PULSE']['screen'], acts['PULSE']['state']) == (None, 'waiting')
    assert len({a['act_id']: a for a in service.screens(sid)['screens'][0]['acts']}['FORGE']['screen']['text']) == 4400
    service.close()
    leases.close()


def _space(tmp_path, missions=None):
    db = tmp_path / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, tmp_path / 'spaces', leases)
    if missions:
        service.bind_missions(missions)
    return service, leases, service.listing()['spaces'][0]


def test_a_file_of_the_space_opens_and_nothing_else_does(tmp_path, monkeypatch):
    service, leases, space = _space(tmp_path)
    sid, root = space['space_id'], Path(space['workspace_root'])
    (root / 'artifacts').mkdir(); (root / 'artifacts' / 'nota.md').write_text('# Hola', encoding='utf-8')
    (root / 'foto.png').write_bytes(b'\x89PNG' + b'0' * 300_000)  # larger than the small preview of an intake
    (root / 'peli.mp4').write_bytes(b'\0' * 50)
    (tmp_path / 'secreto.txt').write_text('privado')
    assert service.open_file(sid, 'artifacts/nota.md')['text'] == '# Hola'
    assert service.open_file(sid, 'foto.png')['mime'] == 'image/png'
    assert service.open_file(sid, 'peli.mp4')['kind'] == 'metadata'
    own = tmp_path / 'mis notas.txt'; own.write_text('mango')
    space, resource = service.intake(sid, str(own))
    assert service.open_file(sid, str(own))['text'] == 'mango'  # linked by the owner
    _, prepared = service.prepare_resource(sid, dict(resource_id=resource['resource_id'], revision=space['revision']))
    assert service.open_file(sid, prepared['path'])['name'] == 'mis notas.txt'
    for name in ('../../secreto.txt', str(tmp_path / 'secreto.txt'), 'falta.md', '', None):
        with pytest.raises(ValueError):
            service.open_file(sid, name)
    ran = []
    monkeypatch.setattr('backend.workspaces.spaces.subprocess.Popen', ran.append)
    service.reveal_file(sid, 'artifacts/nota.md'); service.reveal_file(sid)
    assert ran == [f'explorer.exe /select,"{root / "artifacts" / "nota.md"}"', ['explorer.exe', str(root)]]
    with pytest.raises(ValueError):
        service.reveal_file(sid, str(tmp_path / 'secreto.txt'))
    service.close(); leases.close()


def test_a_mission_is_told_the_owners_files_and_shows_only_what_he_wrote(tmp_path):
    class Missions:
        _space_policies = {'m': {'tools': True}}
        _mission_controls = {}
        said = []
        def start_mission(self, **kwargs):
            self.instruction = kwargs['instruction']; return {'mission_id': 'm'}
        def get_mission(self, mid):
            return {'mission_id': 'm', 'status': 'running', 'instruction': self.instruction, 'artifacts': {}, 'events': [],
                    'task_graph': {'nodes': [{'task_id': 'a', 'act': 'ATLAS', 'goal': 'x', 'depends_on': []}]}}
        def correct_mission(self, mid, text): return {}
        def direct_act(self, mid, act, action, text=''): self.said.append((act, action, text))
    missions = Missions()
    service, leases, space = _space(tmp_path, missions)
    service._mission_graph = lambda mission: [{'task_id': 'a', 'act': 'ATLAS', 'state': 'running'}, {'task_id': 'b', 'act': 'MUSE', 'state': 'waiting'}]
    sid = space['space_id']; own = tmp_path / 'mis notas.txt'; own.write_text('mango')
    space, resource = service.intake(sid, str(own))
    space, prepared = service.prepare_resource(sid, dict(resource_id=resource['resource_id'], revision=space['revision']))
    service.run(sid, {'instruction': 'Resume\nmis notas', 'revision': space['revision']})
    assert missions.instruction.endswith(Path(prepared['path']).name) and str(tmp_path) not in missions.instruction
    assert service.detail(sid)['missions'][0]['instruction'] == 'Resume\nmis notas'
    service.correct_run(sid, {'mission_id': 'm', 'instruction': 'en verso'})
    assert missions.said == [('ATLAS', 'tell', 'en verso')]  # who works now hears it now
    service.close(); leases.close()


def test_the_owner_frees_a_space_from_a_mission_nobody_can_confirm(tmp_path):
    class Missions:
        _mission_controls = {}
        def start_mission(self, **_): raise RuntimeError('cortado')
    service, leases, space = _space(tmp_path, Missions())
    sid = space['space_id']
    with pytest.raises(RuntimeError):
        service.run(sid, {'instruction': 'a', 'revision': space['revision']})
    run = service.detail(sid)['missions'][0]; assert run['status'] == 'UNCERTAIN'
    with pytest.raises(ValueError, match='reconciliation'):
        service.run(sid, {'instruction': 'b', 'revision': service._get(sid)['revision']})
    service.control_run(sid, {'request_key': run['request_key'], 'action': 'close'})
    assert service.detail(sid)['missions'][0]['status'] == 'INTERRUPTED'
    assert service.lifecycle(sid, {'state': 'SUSPENDED', 'revision': service._get(sid)['revision']})['lifecycle_state'] == 'SUSPENDED'
    with pytest.raises(ValueError):
        service.control_run(sid, {'request_key': run['request_key'], 'action': 'close'})
    service.close(); leases.close()
