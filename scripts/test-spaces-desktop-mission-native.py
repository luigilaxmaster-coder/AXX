"""Native WSL desktop mission with a deterministic visual planner and explicit test approvals."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spaces_evidence import source_evidence
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.desktop_mission import run
from backend.workspaces.desktop_spaces import DesktopSpaces
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp); leases = ResourceLeaseManager(root/'db')
        spaces = SpacesService(root/'db', root/'spaces', leases)
        desktop = DesktopSpaces(spaces, leases, args.config); spaces.desktop_bindings = desktop
        executor = ActionExecutor(root/'db', root/'artifacts'); executor.runtime_services['spaces_desktop_manager'] = desktop
        commands = CommandService(executor)
        sid = spaces.create({'owner_act_id':'FORGE','space_type':'DESKTOP','idempotency_key':'mission-native'})['space_id']
        def approved(inputs):
            pending = commands.prepare('axx.spaces.desktop.control', inputs, delivery_mode='background')
            assert pending['requires_approval'] and pending['state'] == 'awaiting_approval'
            result = commands.execute(pending['operation_id'], approved=True)
            assert result['state'] == 'succeeded', result
        events = []
        def emit(kind, data):
            events.append(kind)
            if kind == 'desktop.step_pending':
                pending = commands.get(data['operation_id'])
                assert pending['state'] == 'awaiting_approval'
                result = commands.execute(data['operation_id'], approved=True)
                assert result['state'] == 'succeeded' or ((result.get('output') or {}).get('dispatched') is True), result
        planned = []
        def fixture_planner(prompt, image):
            assert image.startswith('data:image/jpeg;base64,') and 'ventanas' in prompt
            observed = json.loads(prompt.split('\n', 1)[1])
            if not planned: step = {'operation':'launch','parameters':{'app':'editor','filename':'report.txt'}}
            elif len(planned) == 1: step = {'operation':'type','parameters':{'text':'AXX desktop mission fixture'}}
            elif len(planned) == 2: step = {'operation':'key','parameters':{'key':'ctrl+s'}}
            elif len(planned) == 3:
                file = next(f for f in observed['archivos'] if f['name'] == 'report.txt')
                step = {'operation':'export','parameters':{'name':file['name'],'sha256':file['sha256']}}
            else: raise AssertionError('Unexpected additional step')
            planned.append(step)
            return {'ok':True,'content':json.dumps(step)}
        try:
            approved(desktop.bind(sid))
            result = run(sid=sid, instruction='Escribir y exportar report.txt', goal={'export_name':'report.txt'},
                         desktop=desktop, commands=commands, infer=fixture_planner, emit=emit,
                         control={'cancel':threading.Event(),'pause':threading.Event()})
            assert result['verified'] and len(result['steps']) == 4
            assert events == ['desktop.step_pending','desktop.step_resolved'] * 4
            exported = next((Path(spaces._get(sid)['workspace_root'])/'exports').glob('*-report.txt'))
            assert exported.read_text(encoding='utf-8') == 'AXX desktop mission fixture'
        finally:
            try:
                if desktop._binding(sid) and desktop._binding(sid)['state'] == 'running': approved(desktop.operation(sid,'stop'))
                desktop.release(sid)
            finally: commands.close(); executor.close(); spaces.close(); leases.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'result':'PASS','scope':'native WSL, deterministic planner and test approval',
        'verified':True,'editor_observed':True,'steps':len(result['steps']),
        'export_sha256':hashlib.sha256(b'AXX desktop mission fixture').hexdigest(),'source':source_evidence()}, indent=2)+'\n', encoding='utf-8')
    print('PASS: native desktop mission with test planner')


if __name__ == '__main__': main()
