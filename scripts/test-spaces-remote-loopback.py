"""Real SSH loopback test. Requires optional Paramiko test dependencies and WSL X11."""
import argparse
import base64
import csv
import hashlib
import json
from pathlib import Path
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from spaces_evidence import source_evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', required=True)
    parser.add_argument('--distro', default='Ubuntu-24.04')
    parser.add_argument('--user', default='nobody')
    parser.add_argument('--dependencies', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    sys.path.insert(0, str(args.dependencies.resolve()))
    import paramiko
    from backend.workspaces.x11_guest import SOURCE
    from backend.workspaces.desktop_spaces import DesktopSpaces
    from backend.workspaces.remote_protocol import RemoteWorkerContinuityService
    from backend.workspaces.leases import ResourceLeaseManager
    from backend.workspaces.spaces import SpacesService
    from backend.actions.executor import ActionExecutor
    from backend.commands import CommandService

    host_key, client_key = paramiko.RSAKey.generate(2048), paramiko.RSAKey.generate(2048)
    listener = socket.socket(); listener.bind(('127.0.0.1',0)); listener.listen(8); listener.settimeout(.3)
    port = listener.getsockname()[1]; finished = threading.Event()
    import zlib
    program = ("import base64,zlib;exec(zlib.decompress(base64.b64decode('" +
               base64.b64encode(zlib.compress(SOURCE.encode('utf-8'), 9)).decode('ascii') + "')))")

    class Server(paramiko.ServerInterface):
        def __init__(self): self.command = None; self.ready = threading.Event()
        def get_allowed_auths(self, username): return 'publickey'
        def check_auth_publickey(self, username, key):
            return paramiko.AUTH_SUCCESSFUL if username == 'fixture' and key == client_key else paramiko.AUTH_FAILED
        def check_channel_request(self, kind, chanid):
            return paramiko.OPEN_SUCCEEDED if kind == 'session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
        def check_channel_exec_request(self, channel, command):
            self.command = command.decode(); self.ready.set(); return True

    def connection(sock):
        transport = paramiko.Transport(sock)
        try:
            transport.add_server_key(host_key); server = Server(); transport.start_server(server=server)
            channel = transport.accept(10)
            if channel is None or not server.ready.wait(10): return
            words = shlex.split(server.command)
            if (len(words)!=6 or words[:3]!=['python3','-c',program]
                    or words[3] not in ('start','stop','launch','click','type','key','transfer','export','files','preview','status','inspect','transfer-block','export-block')
                    or words[4] != args.runtime or len(words[5]) != 32):
                channel.send_exit_status(1); return
            channel.settimeout(15); data = bytearray()
            while True:
                part = channel.recv(16384)
                if not part: break
                data.extend(part)
                if len(data)>12*1024*1024: raise ValueError('Oversized fixture input')
            proc = subprocess.run(['wsl.exe','-d',args.distro,'-u',args.user,'--exec',*words],
                                  input=bytes(data),capture_output=True,timeout=35)
            if proc.stdout: channel.sendall(proc.stdout)
            if proc.stderr: channel.sendall_stderr(proc.stderr)
            channel.send_exit_status(proc.returncode); channel.shutdown_write()
        finally: transport.close()

    def serve():
        while not finished.is_set():
            try: sock,_ = listener.accept()
            except socket.timeout: continue
            except OSError: break
            threading.Thread(target=connection,args=(sock,),daemon=True).start()
    thread = threading.Thread(target=serve,daemon=True); thread.start()
    try:
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); key=root/'identity'; client_key.write_private_key_file(str(key))
            sid = next(csv.reader(subprocess.check_output(['whoami','/user','/fo','csv','/nh'],text=True).splitlines()))[1]
            subprocess.run(['icacls',str(key),'/inheritance:r','/grant:r','*'+sid+':(R)'],check=True,capture_output=True)
            known=root/'known_hosts'; known.write_text(f'[127.0.0.1]:{port} {host_key.get_name()} {host_key.get_base64()}\n')
            config=root/'remote.json'; config.write_text(json.dumps({'fixture-host':{'host':'127.0.0.1','port':port,
                'user':'fixture','identity_file':str(key),'known_hosts':str(known),'runtime':args.runtime,'epoch':1}}))
            authority=RemoteWorkerContinuityService()
            authority.register_paired_device(device_id='fixture-host',device_token=secrets.token_hex(32),
                granted_scopes=['spaces.desktop'],device_kind='remote_worker')
            leases=ResourceLeaseManager(root/'state.db'); spaces=SpacesService(root/'state.db',root/'spaces',leases)
            desktop=DesktopSpaces(spaces,leases,root/'unused.json',config); desktop.remote_authority=authority
            spaces.desktop_bindings=desktop
            executor=ActionExecutor(root/'state.db',root/'artifacts'); executor.runtime_services['spaces_desktop_manager']=desktop
            commands=CommandService(executor)
            sid=spaces.create({'owner_act_id':'FORGE','space_type':'REMOTE','host_device_id':'fixture-host'})['space_id']
            def approved(inputs):
                pending=commands.prepare('axx.spaces.desktop.control',inputs,delivery_mode='background')
                result=commands.execute(pending['operation_id'],approved=True)
                if result['state']!='succeeded': raise RuntimeError(str(result))
                return result
            try:
                approved(desktop.bind(sid)); approved(desktop.operation(sid,'launch',{'app':'message'}))
                fixture=root/'sample.txt'; fixture.write_text('AXX remote transfer fixture',encoding='utf-8')
                space,resource=spaces.intake(sid,str(fixture))
                _,resource=spaces.prepare_resource(sid,{'resource_id':resource['resource_id'],'revision':space['revision']})
                transferred=approved(desktop.operation(sid,'transfer',{'resource_id':resource['resource_id'],'sha256':resource['sha256']}))
                assert transferred['output']['sha256']==resource['sha256']
                remote_file=next(f for f in desktop.files(sid)['files'] if f['sha256']==resource['sha256'])
                exported=approved(desktop.operation(sid,'export',{'name':remote_file['name'],'sha256':remote_file['sha256']}))
                assert (Path(spaces._get(sid)['workspace_root'])/exported['output']['path']).read_bytes()==fixture.read_bytes()
                frame=base64.b64decode(desktop.preview(sid),validate=True)
                assert frame.startswith(b'\x89PNG\r\n\x1a\n')
                receipt={'result':'PASS','scope':'pinned SSH loopback, paired authority and WSL X11',
                         'frame_sha256':hashlib.sha256(frame).hexdigest(),'transfer_sha256':resource['sha256'],
                         'external_host_verified':False}
            finally:
                try:
                    binding=desktop._binding(sid)
                    if binding and binding['state']=='running': approved(desktop.operation(sid,'stop'))
                    desktop.release(sid)
                finally: commands.close(); executor.close(); spaces.close(); leases.close(); authority.close()
    finally:
        finished.set(); listener.close(); thread.join(timeout=2)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    receipt['source']=source_evidence()
    args.output.write_text(json.dumps(receipt,indent=2)+'\n'); print('PASS: pinned SSH loopback')

if __name__ == '__main__': main()
