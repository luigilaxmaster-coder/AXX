"""Record a private, synthetic WSL desktop session through approved AXX commands."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from spaces_evidence import FILES, source_evidence
from backend.actions.executor import ActionExecutor
from backend.commands import CommandService
from backend.workspaces.desktop_spaces import DesktopSpaces
from backend.workspaces.leases import ResourceLeaseManager
from backend.workspaces.spaces import SpacesService


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--encode-existing',action='store_true')
    parser.add_argument('--capture-commit')
    args=parser.parse_args()
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg: parser.error('ffmpeg is required')
    if args.encode_existing:
        if not args.capture_commit: parser.error('Capture commit is required for existing frames')
        subprocess.run(['git','merge-base','--is-ancestor',args.capture_commit,'HEAD'],cwd=ROOT,check=True)
        subprocess.run(['git','diff','--exit-code',args.capture_commit,'--',*FILES],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        encode(args.output,ffmpeg,args.capture_commit)
        return
    if args.output.exists(): parser.error('Output must be a new directory')
    args.output.mkdir(parents=True)
    frames=args.output/'frames'; frames.mkdir()
    timestamps=[]; errors=[]; stop=threading.Event()
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp); leases=ResourceLeaseManager(root/'db'); spaces=SpacesService(root/'db',root/'spaces',leases)
        desktop=DesktopSpaces(spaces,leases,args.config); spaces.desktop_bindings=desktop
        executor=ActionExecutor(root/'db',root/'artifacts'); executor.runtime_services['spaces_desktop_manager']=desktop
        commands=CommandService(executor)
        sid=spaces.create({'owner_act_id':'FORGE','space_type':'DESKTOP'})['space_id']
        def approved(inputs):
            pending=commands.prepare('axx.spaces.desktop.control',inputs,delivery_mode='background')
            result=commands.execute(pending['operation_id'],approved=True)
            if result['state']!='succeeded': raise RuntimeError(str(result.get('error')))
            return result
        def capture():
            try:
                while not stop.is_set() and len(timestamps)<60:
                    data=base64.b64decode(desktop.preview(sid),validate=True)
                    (frames/f'{len(timestamps):04}.png').write_bytes(data)
                    timestamps.append(time.monotonic())
                    stop.wait(.4)
            except Exception as exc: errors.append(str(exc))
        worker=None
        try:
            approved(desktop.bind(sid))
            worker=threading.Thread(target=capture); worker.start()
            time.sleep(1)
            approved(desktop.operation(sid,'launch',{'app':'message'}))
            fixture=root/'sample.txt'; fixture.write_text('AXX recording fixture',encoding='utf-8')
            space,resource=spaces.intake(sid,str(fixture))
            _,resource=spaces.prepare_resource(sid,{'resource_id':resource['resource_id'],'revision':space['revision']})
            approved(desktop.operation(sid,'transfer',{'resource_id':resource['resource_id'],'sha256':resource['sha256']}))
            time.sleep(1)
        finally:
            stop.set()
            if worker: worker.join(timeout=35)
            try:
                if desktop._binding(sid) and desktop._binding(sid)['state']=='running': approved(desktop.operation(sid,'stop'))
                desktop.release(sid)
            finally: commands.close(); executor.close(); spaces.close(); leases.close()
    if errors or len(timestamps)<2: raise RuntimeError('Frame capture incomplete: '+str(errors))
    manifest=frames/'concat.txt'; lines=[]
    for i,stamp in enumerate(timestamps):
        lines.append(f"file '{i:04}.png'")
        if i+1<len(timestamps): lines.append(f'duration {max(.04,timestamps[i+1]-stamp):.3f}')
    lines.append(f"file '{len(timestamps)-1:04}.png'")
    manifest.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    encode(args.output,ffmpeg,source_evidence()['commit'])


def encode(output,ffmpeg,capture_commit):
    frames=output/'frames'; manifest=frames/'concat.txt'; video=output/'desktop-fixture.mp4'
    if not manifest.is_file() or video.exists() or (output/'recording.json').exists():
        raise ValueError('Missing frame manifest or output already exists')
    subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-f','concat','-safe','0','-i',str(manifest.resolve()),
                    '-vf','format=yuv420p','-c:v','libx264','-fps_mode','vfr',str(video.resolve())],check=True)
    receipt={'scope':'Synthetic WSL desktop recording, source runtime','source':source_evidence(),'capture_commit':capture_commit,
             'frames':len(list(frames.glob('*.png'))),'video_sha256':hashlib.sha256(video.read_bytes()).hexdigest(),
             'frame_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(frames.glob('*.png'))}}
    (output/'recording.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print('PASS: synthetic desktop recording')

if __name__=='__main__': main()
