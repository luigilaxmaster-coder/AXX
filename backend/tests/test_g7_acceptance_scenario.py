"""G7 integrated acceptance: one Space lives through create, assignment by voice,
resources, a mission with corrections and controls, a crash/restart, hibernation
and a verified handoff — every step through the real services, with each effect
counted so a retry, restart or repeat can never run it twice."""
import pytest

from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


class Missions:
    """Mission engine boundary. Records every effect so duplicates are visible."""

    def __init__(self):
        self.started, self.controls, self.corrections, self.status = [], [], [], {}

    def start_mission(self, **kwargs):
        mid = 'mission-%d' % (len(self.started) + 1)
        self.started.append(kwargs)
        self.status[mid] = 'running'
        return {'mission_id': mid}

    def get_mission(self, mid):
        return {'mission_id': mid, 'status': self.status[mid]}

    def pause_mission(self, mid):
        self.controls.append(('pause', mid)); return {'ok': True}

    def resume_mission(self, mid):
        self.controls.append(('resume', mid)); return {'ok': True}

    def cancel_mission(self, mid):
        self.controls.append(('cancel', mid)); return {'ok': True}

    def correct_mission(self, mid, text):
        self.corrections.append((mid, text)); return {'ok': True}


def test_one_space_lives_through_the_whole_day_without_duplicate_effects(tmp_path):
    db, root = tmp_path / 'state.db', tmp_path / 'spaces'
    leases = ResourceLeaseManager(db)
    missions = Missions()
    spaces = SpacesService(db, root, leases); spaces.bind_missions(missions)
    executor = ActionExecutor(tmp_path / 'ops.db', tmp_path / 'artifacts')
    executor.runtime_services['spaces_service'] = spaces
    commands = CommandService(executor)

    # 1. Create a team Space; the same idempotency key never creates a second one.
    body = {'owner_act_id': 'FORGE', 'display_name': 'Pagos G7', 'space_type': 'TEAM', 'idempotency_key': 'g7-pagos'}
    space = spaces.create(dict(body))
    assert spaces.create(dict(body))['space_id'] == space['space_id']
    sid = space['space_id']
    assert sum(s['display_name'] == 'Pagos G7' for s in spaces.listing()['spaces']) == 1

    # 2. Assign a specialist by voice through the typed command and the executor.
    said = commands.resolve('Asigna a SCOUT al Space de Pagos G7', 'voice')
    assert said['command_id'] == 'axx.spaces.members.add', said
    done = commands.execute(commands.prepare(said['command_id'], said['inputs'], 'voice')['operation_id'])
    assert done['state'] == 'succeeded' and done['postconditions_passed'] is True, done
    space = spaces.detail(sid)['space']
    assert space['member_act_ids'] == ['FORGE', 'SCOUT']

    # 3. A resource enters the Space with its hash recorded.
    source = tmp_path / 'facturas.csv'; source.write_text('id,total\n1,10\n', encoding='utf-8')
    space, resource = spaces.intake(sid, str(source))

    # 4. A mission starts once; repeating the same request returns the same mission.
    request = {'instruction': 'Concilia las facturas', 'revision': space['revision']}
    first = spaces.run(sid, dict(request))
    assert first['mission']['status'] == 'RUNNING'
    assert spaces.run(sid, dict(request))['mission']['mission_id'] == first['mission']['mission_id']
    assert len(missions.started) == 1
    assert missions.started[0]['space_context']['member_act_ids'] == ['FORGE', 'SCOUT']
    mid = first['mission']['mission_id']

    # 5. The user corrects, pauses and resumes; a running Space cannot be hibernated.
    spaces.correct_run(sid, {'mission_id': mid, 'instruction': 'Solo el mes de noviembre'})
    spaces.control_run(sid, {'mission_id': mid, 'action': 'pause'})
    spaces.control_run(sid, {'mission_id': mid, 'action': 'resume'})
    assert missions.corrections == [(mid, 'Solo el mes de noviembre')]
    assert missions.controls == [('pause', mid), ('resume', mid)]
    with pytest.raises(ValueError, match='active missions'):
        spaces.lifecycle(sid, {'state': 'SUSPENDED', 'revision': spaces.detail(sid)['space']['revision']})

    # 6. Crash and restart: nothing is replayed and the run is not claimed alive.
    #    It stays UNCERTAIN (no new mission, no controls) until the engine reports
    #    a final state; the real engine marks orphaned missions 'interrupted'.
    spaces.close()
    spaces = SpacesService(db, root, leases); spaces.bind_missions(missions)
    executor.runtime_services['spaces_service'] = spaces
    run = spaces.detail(sid)['missions'][0]
    assert (run['mission_id'], run['status'], run['control_request']) == (mid, 'UNCERTAIN', 'resume')
    with pytest.raises(ValueError, match='reconciliation'):
        spaces.run(sid, {'instruction': 'Otra tarea', 'revision': spaces.detail(sid)['space']['revision']})
    with pytest.raises(ValueError, match='not live'):
        spaces.control_run(sid, {'mission_id': mid, 'action': 'pause'})
    assert len(missions.started) == 1 and len(missions.controls) == 2

    # 7. The engine reports the outcome; the Space reconciles it and frees the slot.
    missions.status[mid] = 'completed'
    detail = spaces.detail(sid)
    assert detail['missions'][0]['status'] == 'COMPLETED' and detail['space']['active_missions'] == []

    # 8. Hibernate, refuse work while asleep, wake up.
    space = spaces.lifecycle(sid, {'state': 'SUSPENDED', 'revision': detail['space']['revision']})
    with pytest.raises(ValueError, match='lifecycle'):
        spaces.run(sid, {'instruction': 'Otra tarea', 'revision': space['revision']})
    space = spaces.lifecycle(sid, {'state': 'READY', 'revision': space['revision']})
    assert len(missions.started) == 1

    # 9. Hand the verified resource to another Space; repeating it copies nothing new.
    target = next(s for s in spaces.listing()['spaces'] if s['owner_act_id'] == 'LEDGER' or s['space_id'] != sid)
    hand = {'target_space_id': target['space_id'], 'resource_id': resource['resource_id'], 'revision': space['revision']}
    copied = spaces.handoff(sid, dict(hand))
    assert copied['verified_sha256'] == resource['sha256']
    assert spaces.handoff(sid, dict(hand)) == copied

    # 10. Repeating the assignment is idempotent, and the history tells the day in order.
    again = commands.execute(commands.prepare(said['command_id'], said['inputs'], 'text')['operation_id'])
    assert again['output']['already_member'] is True
    kinds = [e['kind'] for e in reversed(spaces.detail(sid)['events'])]
    order = ['mission.dispatched', 'mission.corrected', 'mission.control_requested', 'mission.finished', 'space.lifecycle']
    positions = [kinds.index(k) for k in order]
    assert positions == sorted(positions), kinds
    spaces.close(); leases.close()


def test_real_engine_restart_reconciles_the_space_instead_of_blocking_it(tmp_path, monkeypatch):
    """The mission thread dies with the process; after restart the real engine reports it
    'interrupted' and the Space turns UNCERTAIN into INTERRUPTED and accepts new work."""
    import threading
    from backend.agents.mission_engine import AutonomousMissionEngine

    class Ambient:
        def update(self, **kwargs): pass

    gate = threading.Event()
    def engine():
        e = AutonomousMissionEngine(db_path=tmp_path / 'missions.db', registry=None, routines=None,
                                    ambient=Ambient(), nexus_skills=None)
        monkeypatch.setattr(e, '_select_healthy_cloud_provider', lambda: None)
        monkeypatch.setattr(e, '_execute_dag_node', lambda *a, **k: (gate.wait(10), {'ok': True, 'provenance': 'test_fixture'})[1])
        return e
    db, root = tmp_path / 'state.db', tmp_path / 'spaces'
    leases = ResourceLeaseManager(db)
    first = engine()
    spaces = SpacesService(db, root, leases); spaces.bind_missions(first)
    space = spaces.listing()['spaces'][0]
    mid = spaces.run(space['space_id'], {'instruction': 'Revisa las fuentes', 'revision': space['revision']})['mission']['mission_id']
    spaces.close()
    try:
        second = engine()  # restart: the first process's mission thread is considered dead
        spaces = SpacesService(db, root, leases); spaces.bind_missions(second)
        assert second.get_mission(mid)['status'] == 'interrupted'
        detail = spaces.detail(space['space_id'])
        assert detail['missions'][0]['status'] == 'INTERRUPTED' and detail['space']['active_missions'] == []
        again = spaces.run(space['space_id'], {'instruction': 'Revisa las fuentes otra vez', 'revision': detail['space']['revision']})
        assert again['mission']['mission_id'] != mid
    finally:
        gate.set(); spaces.close(); first.close(); second.close(); leases.close()
