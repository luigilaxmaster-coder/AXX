"""Exercise a configured WSL X11 desktop through approved AXX commands."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spaces_evidence import source_evidence
from backend.workspaces.desktop_spaces import DesktopSpaces
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.output.exists(): p.error('Output already exists')
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        leases = ResourceLeaseManager(root/'state.db')
        spaces = SpacesService(root/'state.db', root/'spaces', leases)
        desktop = DesktopSpaces(spaces, leases, args.config)
        executor = ActionExecutor(root/'state.db', root/'artifacts')
        executor.runtime_services['spaces_desktop_manager'] = desktop
        commands = CommandService(executor)
        spaces.desktop_bindings = desktop
        sid = spaces.create({'owner_act_id':'FORGE','space_type':'DESKTOP','idempotency_key':'native-test'})['space_id']
        inputs = desktop.bind(sid)
        def approved(data):
            pending = commands.prepare('axx.spaces.desktop.control', data, delivery_mode='background')
            result = commands.execute(pending['operation_id'], approved=True)
            if result['state'] != 'succeeded': raise RuntimeError(str(result))
            return result
        try:
            approved(inputs)
            approved(desktop.operation(sid,'launch',{'app':'message'}))
            fixture=root/'sample.txt'; fixture.write_text('AXX transfer fixture',encoding='utf-8')
            space,resource=spaces.intake(sid,str(fixture))
            _,resource=spaces.prepare_resource(sid,{'resource_id':resource['resource_id'],'revision':space['revision']})
            transfer=approved(desktop.operation(sid,'transfer',{'resource_id':resource['resource_id'],'sha256':resource['sha256']}))
            assert transfer['output']['sha256']==resource['sha256']
            remote_file=next(f for f in desktop.files(sid)['files'] if f['sha256']==resource['sha256'])
            exported=approved(desktop.operation(sid,'export',{'name':remote_file['name'],'sha256':remote_file['sha256']}))
            assert (Path(spaces._get(sid)['workspace_root']) / exported['output']['path']).read_bytes()==fixture.read_bytes()
            status = desktop._call(desktop.config(),'status',inputs['session_id'])
            frame = base64.b64decode(desktop.preview(sid), validate=True)
            assert frame[:8] == b'\x89PNG\r\n\x1a\n'
            width,height = struct.unpack('>II',frame[16:24])
            assert (width,height) == (1024,768) and 'AXX Space Message' in status['window_tree']
            pending = commands.prepare('axx.spaces.desktop.control', desktop.operation(sid,'click',
                {'x':5,'y':5,'frame_sha256':hashlib.sha256(frame).hexdigest()}), delivery_mode='background')
            click_result = commands.execute(pending['operation_id'], approved=True)
            assert click_result.get('output', {}).get('dispatched') is True, str(click_result)
            after = desktop._call(desktop.config(),'status',inputs['session_id'])
            assert 'X=5' in after['pointer'] and 'Y=5' in after['pointer'], after['pointer']
            receipt = {'result':'PASS','scope':'native WSL X11 adapter probe', 'width':width,'height':height,
                       'frame_sha256':hashlib.sha256(frame).hexdigest(),'window_found':True,
                       'click_dispatch_state':click_result['state'],'pointer_readback':True,
                       'transfer_sha256':resource['sha256'],
                       'scope':'native WSL X11 via CommandService and ActionExecutor'}
        finally:
            try:
                if desktop._binding(sid)['state'] == 'running': approved(desktop.operation(sid,'stop'))
                desktop.release(sid)
            finally:
                commands.close(); executor.close(); spaces.close(); leases.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    receipt['scope']='native WSL X11 via CommandService and ActionExecutor'
    receipt['source']=source_evidence()
    args.output.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print('PASS: native WSL desktop adapter')


if __name__ == '__main__': main()
