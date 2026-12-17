"""One real cloud vision mission on a disposable WSL desktop with narrowly reviewed test effects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from spaces_evidence import source_evidence

TEXT = 'AXX desktop mission fixture'
NAME = 'report.txt'
DIGEST = hashlib.sha256(TEXT.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--provider', required=True)
    parser.add_argument('--desktop-config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    from backend.inference.provider_settings import load_credentials
    from backend.inference.adapter import InferenceAdapter
    from backend.agents.ambient_state import AmbientStateManager
    from backend.agents.mission_engine import AutonomousMissionEngine
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService
    from backend.workspaces.desktop_spaces import DesktopSpaces
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))
    matches = [p for p in config.get('providers', []) if p.get('name') == args.provider and p.get('enabled')
               and p.get('kind') == 'ollama_cloud' and 'vision' in (p.get('capabilities') or [])]
    if len(matches) != 1: parser.error('Select one enabled cloud profile with vision capability')
    load_credentials(args.config)
    if not os.environ.get(matches[0].get('api_key_env', '')): parser.error('Cloud credential unavailable')
    config = {**config, 'providers':matches, 'allow_paid':False}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp); db = root/'state.db'; leases = ResourceLeaseManager(db)
        spaces = SpacesService(db, root/'spaces', leases, mission_budget_usd=0.75, mission_max_calls=8)
        desktop = DesktopSpaces(spaces, leases, args.desktop_config); spaces.desktop_bindings = desktop
        executor = ActionExecutor(db, root/'artifacts'); executor.runtime_services['spaces_desktop_manager'] = desktop
        commands = CommandService(executor)
        adapter = InferenceAdapter(config, state_path=db)
        ambient = AmbientStateManager(db)
        engine = AutonomousMissionEngine(db_path=db, registry=None, routines=None,
            ambient=ambient, nexus_skills=None, adapter=adapter)
        engine.space_desktops, engine.space_commands = desktop, commands
        spaces.bind_missions(engine)
        sid = spaces.create({'owner_act_id':'FORGE','space_type':'DESKTOP'})['space_id']
        def host_approval(inputs):
            pending = commands.prepare('axx.spaces.desktop.control', inputs, delivery_mode='background')
            result = commands.execute(pending['operation_id'], approved=True)
            if result['state'] != 'succeeded': raise RuntimeError('Desktop lifecycle failed')
        mid = None; approved = []; deadline = time.monotonic()+600
        try:
            host_approval(desktop.bind(sid))
            space = spaces._get(sid)
            receipt = spaces.run(sid, {'revision':space['revision'], 'provider':'ollama_cloud',
                'instruction':f'Usa el editor gráfico para crear {NAME} cuyo contenido exacto es "{TEXT}" '
                              '(sin añadir punto final ni comillas al archivo). '
                              'Abre el editor con filename report.txt, escribe el texto, guarda con Ctrl+S y exporta el archivo.',
                'desktop_goal':{'export_name':NAME}})
            mid = receipt['mission']['mission_id']
            while time.monotonic() < deadline:
                mission = engine.get_mission(mid)
                if mission['status'] != 'running': break
                pending_id = next((e['details']['operation_id'] for e in reversed(mission['events'])
                    if e['event_type'] == 'desktop.step_pending'), None)
                if pending_id and pending_id not in approved:
                    pending = commands.get(pending_id)
                    if pending and pending['state'] == 'awaiting_approval':
                        inputs = pending['inputs']; op, params = inputs['operation'], inputs['parameters']
                        expected = [('launch',{'app':'editor','filename':NAME}), ('type',{'text':TEXT}),
                                    ('key',{'key':'ctrl+s'}), ('export',{'name':NAME,'sha256':DIGEST})]
                        if len(approved)>=len(expected): raise PermissionError('Unexpected extra step')
                        want_op, want = expected[len(approved)]
                        if op != want_op or {k:v for k,v in params.items() if k != 'frame_sha256'} != want:
                            raise PermissionError(f'Step {len(approved)+1}: {op} ' +
                                repr({k:v for k,v in params.items() if k != 'frame_sha256'})[:300] +
                                f'; expected {want_op} ' + repr(want))
                        approved.append(pending_id)
                        commands.execute(pending_id, approved=True)
                time.sleep(.5)
            else: raise TimeoutError('Desktop cloud mission timed out')
            if mission['status'] != 'completed': raise RuntimeError('Mission ended: '+mission['status'])
            exported = next((Path(space['workspace_root'])/'exports').glob('*-'+NAME))
            if hashlib.sha256(exported.read_bytes()).hexdigest() != DIGEST: raise ValueError('Export hash mismatch')
            events = [{k:e.get(k) for k in ('event_type','provider','model_id','input_tokens','output_tokens','estimated_usd')}
                      for e in mission['events'] if e['event_type']=='act.model_called']
            if not events or any(e['provider']!='ollama_cloud' for e in events): raise ValueError('Cloud inference unverified')
            report = {'result':'PASS','scope':'source runtime, real Ollama vision, synthetic WSL editor workflow',
                      'source':source_evidence(),'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      'export_sha256':DIGEST,'approved_steps':len(approved),'model_events':events}
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
            print('PASS: real cloud desktop mission')
        finally:
            if mid and engine.get_mission(mid)['status'] == 'running':
                engine.cancel_mission(mid)
                until = time.monotonic()+75
                while time.monotonic()<until and engine.get_mission(mid)['status']=='running': time.sleep(.25)
            try:
                if desktop._binding(sid) and desktop._binding(sid)['state']=='running': host_approval(desktop.operation(sid,'stop'))
                desktop.release(sid)
            finally:
                engine.close(); ambient.close(); adapter.close(); commands.close(); executor.close(); spaces.close(); leases.close()


if __name__ == '__main__': main()
