"""Autopilot missions must actually run: each one becomes a real Space mission, never a row that quietly stalls."""
import time

import pytest

from backend.agents.autopilot import AutopilotEngine
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


class Missions:
    """The mission engine's public contract; the outcome is scripted."""

    def __init__(self):
        self.started, self.controls, self.outcome = [], [], 'completed'

    def start_mission(self, **kwargs):
        run_id = f'mission-o2-{len(self.started)}'
        self.started.append({**kwargs, 'mission_id': run_id, 'status': 'running'})
        if self.outcome:
            self.started[-1]['status'] = self.outcome
        return {'mission_id': run_id}

    def get_mission(self, run_id):
        row = next(r for r in self.started if r['mission_id'] == run_id)
        return {**row, 'result': {'budget_state': {'spent_usd': .01}}, 'events': []}

    def cancel_mission(self, run_id):
        self.controls.append('cancel')
        next(r for r in self.started if r['mission_id'] == run_id)['status'] = 'cancelled'

    def pause_mission(self, run_id): self.controls.append('pause')
    def resume_mission(self, run_id): self.controls.append('resume')


@pytest.fixture
def autopilot(tmp_path):
    leases = ResourceLeaseManager(tmp_path / 'state.db')
    spaces, missions = SpacesService(tmp_path / 'state.db', tmp_path / 'spaces', leases), Missions()
    spaces.bind_missions(missions)
    engine = AutopilotEngine(tmp_path / 'omnis.db', poll_interval_s=.05)
    yield engine, spaces, missions, engine.space_callbacks(spaces, missions)
    engine.close(); spaces.close(); leases.close()


def wait(check):
    end = time.monotonic() + 10
    while not check():
        assert time.monotonic() < end
        time.sleep(.02)


def test_a_created_mission_runs_in_its_own_space_and_completes(autopilot):
    engine, spaces, missions, callbacks = autopilot
    engine.create_mission('m1', 'Resume mis notas', [{'id': 'r', 'description': 'un resumen.md'}], budget_usd=1.5)
    engine.start_resident(**callbacks)
    wait(lambda: engine.get_mission('m1')['state'] == 'completed')
    run = missions.started[0]
    assert 'Resume mis notas' in run['instruction'] and 'resumen.md' in run['instruction']
    assert run['budget_usd'] == 1.5 and run['space_context']['tools'] is True
    result = engine.get_mission('m1')['evidence'][-1]['result']
    assert result['space_id'] in {s['space_id'] for s in spaces.listing()['spaces']}


def test_a_failed_mission_is_not_repeated_until_the_owner_resumes_it(autopilot):
    engine, _, missions, callbacks = autopilot
    missions.outcome = 'failed'
    engine.create_mission('m1', 'Tarea', [], budget_usd=1.5)
    engine.start_resident(**callbacks)
    wait(lambda: engine.get_mission('m1')['state'] == 'stalled')
    assert len(missions.started) == 1
    missions.outcome = 'completed'
    engine.resume_mission('m1')
    wait(lambda: engine.get_mission('m1')['state'] == 'completed')
    assert len(missions.started) == 2


def test_pause_resume_and_cancel_reach_the_running_mission(autopilot):
    engine, _, missions, callbacks = autopilot
    missions.outcome = None
    engine.create_mission('m1', 'Tarea larga', [], budget_usd=1.5)
    engine.start_resident(**callbacks)
    wait(lambda: missions.started)
    assert engine.step_once() == {'acted': False, 'reason': 'busy'}
    engine.pause_mission('m1'); wait(lambda: missions.controls == ['pause'])
    engine.resume_mission('m1'); wait(lambda: missions.controls == ['pause', 'resume'])
    engine.cancel_mission('m1'); wait(lambda: 'cancel' in missions.controls)
    time.sleep(.3)
    assert engine.get_mission('m1')['state'] == 'cancelled' and len(missions.started) == 1
