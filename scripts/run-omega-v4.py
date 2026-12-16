"""Parallel Spaces Challenge. Distinguishes fixture checks from live acceptance."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class FixtureMissions:
    def __init__(self):
        self.rows = {}
        self.lock = threading.Lock()

    def start_mission(self, **kwargs):
        assert kwargs['async_run'] and kwargs['enforce_reserve']
        with self.lock:
            mid = 'fixture-' + str(len(self.rows))
            self.rows[mid] = {'status': 'running', 'events': []}
            return {'mission_id': mid}

    def get_mission(self, mid):
        return self.rows[mid]

    def pause_mission(self, mid):
        return {'paused': True}


def exercise_spaces(root):
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    db = root / 'state.db'
    leases = ResourceLeaseManager(db)
    service = SpacesService(db, root / 'spaces', leases)
    missions = FixtureMissions()
    service.bind_missions(missions)
    try:
        spaces = service.listing()['spaces']
        assert len(spaces) == 12 and len({s['owner_act_id'] for s in spaces}) == 12
        def run(space):
            return service.run(space['space_id'], {'instruction': 'Prepare a fixture report', 'revision': space['revision']})
        with ThreadPoolExecutor(max_workers=12) as pool:
            runs = list(pool.map(run, spaces))
        assert len(missions.rows) == 12
        assert run(spaces[0])['mission']['mission_id'] == runs[0]['mission']['mission_id']
        sid, mid = spaces[0]['space_id'], runs[0]['mission']['mission_id']
        assert service.control_run(sid, {'mission_id': mid, 'action': 'pause'})['receipt']['paused']
        missions.rows[mid]['status'] = 'completed'
        detail = service.detail(sid)
        assert detail['missions'][0]['status'] == 'COMPLETED'
        project = root / 'project'; project.mkdir()
        (project / 'readme.txt').write_text('fixture', encoding='utf-8')
        (project / '.env').write_text('excluded fixture', encoding='utf-8')
        space, resource = service.intake(sid, str(project))
        space, prepared = service.prepare_resource(sid, {'resource_id': resource['resource_id'], 'revision': space['revision']})
        copied = service.handoff(sid, {'resource_id': prepared['resource_id'], 'revision': space['revision'],
                                      'target_space_id': spaces[1]['space_id']})
        assert (Path(copied['path']) / 'readme.txt').read_text(encoding='utf-8') == 'fixture'
        assert not (Path(copied['path']) / '.env').exists() and (project / '.env').exists()
        assert copied['verified_sha256'] == resource['sha256']
    finally:
        service.close(); leases.close()
    leases = ResourceLeaseManager(db); service = SpacesService(db, root / 'spaces', leases)
    try:
        assert len(service.listing()['spaces']) == 12
        service.bind_missions(missions)
        assert any(m['status'] == 'UNCERTAIN' for m in service.detail(spaces[1]['space_id'])['missions'])
    finally:
        service.close(); leases.close()
    return {'spaces': 12, 'mission_engine': 'fixture', 'deduplication': True, 'project_handoff': True,
            'restart_uncertainty_preserved': True}


def exercise_browser(root):
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.browser_sessions import BrowserSessionManager
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    db = root / 'browser.db'; leases = ResourceLeaseManager(db)
    manager = BrowserSessionManager(leases, profiles_root=root / 'profiles')
    manager.create_isolated_session(session_id='fixture', profile_id='fixture', agent_id='SCOUT')
    lease = leases.acquire_lease(lease_id='fixture', owner_run_id='fixture', resource_type='browser_profile', resource_key='fixture')
    executor = ActionExecutor(db, root / 'artifacts'); executor.runtime_services['spaces_browser_manager'] = manager
    service = CommandService(executor)
    try:
        for operation in ('start', 'observe', 'stop'):
            inputs = dict(session_id='fixture', owner_run_id='fixture', fencing_token=lease['fencing_token'], operation=operation)
            pending = service.prepare('axx.spaces.browser.control', inputs)
            result = service.execute(pending['operation_id'], approved=True)
            if result['state'] != 'succeeded':
                raise RuntimeError('Browser fixture failed at ' + operation)
    finally:
        service.close(); executor.close(); leases.close()
    return 'PASS_NATIVE_FIXTURE'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--driver', type=Path)
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    gates = {f'SPC-{n:02}': 'BLOCKED' for n in range(1, 30)}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); spaces = exercise_spaces(root)
        for n in (1, 2, 3, 12, 15, 16, 17, 21, 22, 23, 25):
            gates[f'SPC-{n:02}'] = 'PASS_SOURCE_FIXTURE'
        browser = exercise_browser(root) if args.browser else 'NOT_RUN'
        cua = 'NOT_RUN'
        if args.driver:
            receipt = root / 'cua.json'
            proc = subprocess.run([sys.executable, str(ROOT / 'scripts/test-spaces-cua-native.py'),
                                   '--driver', str(args.driver.resolve()), '--output', str(receipt)], capture_output=True, text=True)
            cua = json.loads(receipt.read_text(encoding='utf-8')) if receipt.is_file() else {'result': 'FAIL', 'exit_code': proc.returncode}
            if cua.get('result') == 'PASS': gates['SPC-10'] = 'PASS_NATIVE_FIXTURE'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    report = {'challenge': 'PROJECT OMEGA IV', 'verdict': 'PARTIAL', 'source_commit': commit,
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'spaces_fixture': spaces, 'browser': browser, 'cua': cua, 'gates': gates,
              'limitations': ['Real cloud missions, installed UI drag and visual viewer, remote and desktop spaces remain unverified.']}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'verdict': report['verdict'], 'output': str(args.output), 'browser': browser, 'cua': cua if isinstance(cua, str) else cua.get('result')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
