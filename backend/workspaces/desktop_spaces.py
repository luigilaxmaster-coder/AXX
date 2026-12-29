"""Explicitly configured WSL X11 sessions, fenced by the existing lease authority."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import threading
import time
import uuid
import zlib

from .x11_guest import SOURCE
from .resource_manifest import BLOCK_SIZE as TRANSFER_BLOCK_BYTES, MAX_FILE_BYTES as MAX_TRANSFER_BYTES, describe_file

OPERATIONS = ('start', 'stop', 'launch', 'click', 'type', 'key', 'transfer', 'export')
MAX_INLINE_TRANSFER_BYTES = 4 * 1024 * 1024
MAX_TRANSFER_BLOCKS = MAX_TRANSFER_BYTES // TRANSFER_BLOCK_BYTES + 1


def guest_program() -> str:
    encoded = base64.b64encode(zlib.compress(SOURCE.encode('utf-8'), 9)).decode('ascii')
    return "import base64,zlib;exec(zlib.decompress(base64.b64decode('" + encoded + "')))"


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def run_bounded(args, payload, timeout):
    """Bound both streams even if a configured SSH host misbehaves."""
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    output, errors, overflow = bytearray(), bytearray(), threading.Event()
    def read(stream, target, limit):
        try:
            while chunk := stream.read(65536):
                if len(target)+len(chunk)>limit:
                    overflow.set(); proc.kill(); return
                target.extend(chunk)
        finally: stream.close()
    def write():
        try: proc.stdin.write(payload); proc.stdin.flush()
        except (BrokenPipeError, OSError): pass
        finally:
            try: proc.stdin.close()
            except OSError: pass
    threads = [threading.Thread(target=read,args=(proc.stdout,output,12*1024*1024),daemon=True),
               threading.Thread(target=read,args=(proc.stderr,errors,65536),daemon=True),
               threading.Thread(target=write,daemon=True)]
    for thread in threads: thread.start()
    try: proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill(); proc.wait(); raise
    finally:
        for thread in threads: thread.join(timeout=3)
    if overflow.is_set(): raise RuntimeError('Respuesta de escritorio demasiado grande')
    return subprocess.CompletedProcess(args,proc.returncode,bytes(output),bytes(errors))


def validate_operation(operation, parameters, *, surface_width=1024, surface_height=768):
    if operation not in OPERATIONS or not isinstance(parameters, dict):
        raise ValueError('Operación de escritorio inválida')
    if operation in ('start', 'stop') and parameters: raise ValueError('Parámetros inesperados')
    if operation == 'launch':
        if (set(parameters) not in ({'app'}, {'app','filename'}) or parameters['app'] not in ('terminal','message','editor')
                or ('filename' in parameters and (parameters['app'] != 'editor' or not isinstance(parameters['filename'],str)
                    or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}',parameters['filename'])))):
            raise ValueError('Aplicación o archivo no admitido')
    if operation in ('click','type','key') and (not isinstance(parameters.get('frame_sha256'),str)
            or not re.fullmatch(r'[0-9a-f]{64}',parameters['frame_sha256'])):
        raise ValueError('Se requiere el hash de la vista actual')
    if operation == 'click':
        allowed_keys = {'x', 'y', 'frame_sha256', 'surface_width', 'surface_height'}
        required_keys = {'x', 'y', 'frame_sha256'}
        if not required_keys.issubset(parameters) or not set(parameters).issubset(allowed_keys):
            raise ValueError('Coordenadas inválidas')
        sw = parameters.get('surface_width', surface_width)
        sh = parameters.get('surface_height', surface_height)
        if type(sw) is not int or type(sh) is not int or not 320 <= sw <= 7680 or not 240 <= sh <= 4320:
            raise ValueError('Dimensiones de superficie inválidas')
        if (type(parameters['x']) is not int or type(parameters['y']) is not int
                or not 0 <= parameters['x'] < sw or not 0 <= parameters['y'] < sh):
            raise ValueError('Coordenadas inválidas')
    if operation == 'type' and (set(parameters) != {'text','frame_sha256'} or not isinstance(parameters['text'],str)
            or not 1 <= len(parameters['text']) <= 2000 or any(ord(c)<32 for c in parameters['text'])):
        raise ValueError('Texto inválido')
    if operation == 'key' and (set(parameters) != {'key','frame_sha256'} or parameters['key'] not in
            ('Return','Tab','Escape','BackSpace','Up','Down','Left','Right','ctrl+c','ctrl+d','ctrl+a','ctrl+s','ctrl+l')):
        raise ValueError('Tecla inválida')
    if operation == 'transfer' and (set(parameters) != {'resource_id','sha256'}
            or not isinstance(parameters['resource_id'],str) or not re.fullmatch(r'[0-9a-f]{32}',parameters['resource_id'])
            or not isinstance(parameters['sha256'],str) or not re.fullmatch(r'[0-9a-f]{64}',parameters['sha256'])):
        raise ValueError('Identidad de recurso inválida')
    if operation == 'export' and (set(parameters) != {'name','sha256'} or not isinstance(parameters['name'],str)
            or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}',parameters['name']) or parameters['name'] in ('.','..')
            or not isinstance(parameters['sha256'],str) or not re.fullmatch(r'[0-9a-f]{64}',parameters['sha256'])):
        raise ValueError('Identidad de exportación inválida')


class DesktopSpaces:
    def __init__(self, spaces, leases, config_path, remote_config_path=None):
        self.spaces, self.leases = spaces, leases
        self.config_path = Path(config_path)
        self.remote_config_path = Path(remote_config_path) if remote_config_path else None
        self.remote_authority = None
        with spaces.lock, spaces.db:
            spaces.db.execute('CREATE TABLE IF NOT EXISTS space_desktop_v1 (space_id TEXT PRIMARY KEY, binding TEXT NOT NULL)')

    def config(self):
        if not self.config_path.is_file():
            raise RuntimeError('Configure un runtime X11 de WSL antes de iniciar un Desktop Space')
        data = json.loads(self.config_path.read_text(encoding='utf-8'))
        if (set(data) != {'runtime', 'distro', 'user'}
                or not re.fullmatch(r'/var/tmp/axx-spaces-x11-[A-Za-z0-9]{8}', data['runtime'])
                or not re.fullmatch(r'[A-Za-z0-9_. -]{1,100}', data['distro'])
                or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', data['user']) or data['user'] == 'root'):
            raise ValueError('Configuración de escritorio WSL inválida')
        return data

    def remote_config(self, device_id):
        if not self.remote_config_path or not self.remote_config_path.is_file() or not self.remote_authority:
            raise ValueError('No hay hosts remotos configurados')
        configs = json.loads(self.remote_config_path.read_text(encoding='utf-8'))
        data = configs.get(device_id)
        fields = {'host','port','user','identity_file','known_hosts','runtime','epoch'}
        if not isinstance(data,dict) or set(data) != fields: raise ValueError('Host remoto sin configurar')
        if (not isinstance(data['host'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}',data['host'])
                or type(data['port']) is not int or not 1 <= data['port'] <= 65535
                or not isinstance(data['user'],str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',data['user'])
                or data['user'] == 'root' or not isinstance(data['runtime'],str)
                or not re.fullmatch(r'/var/tmp/axx-spaces-x11-[A-Za-z0-9]{8}',data['runtime'])):
            raise ValueError('Configuración SSH inválida')
        for key in ('identity_file','known_hosts'):
            path = Path(data[key])
            if not path.is_absolute() or str(path).startswith(('\\\\','//')) or '"' in str(path) or not path.is_file():
                raise ValueError('Se requiere un archivo SSH local explícito')
        self.remote_authority.authorize_paired_space_host(device_id, data['epoch'])
        return {'transport':'ssh','device_id':device_id, **data,
                'known_hosts_sha256':hashlib.sha256(Path(data['known_hosts']).read_bytes()).hexdigest()}

    def remote_hosts(self):
        if not self.remote_config_path or not self.remote_config_path.is_file(): return []
        try: configs = json.loads(self.remote_config_path.read_text(encoding='utf-8'))
        except (OSError, ValueError): return []
        if not isinstance(configs, dict): return []
        result = []
        for device_id in configs:
            try: self.remote_config(device_id); result.append(device_id)
            except (ValueError, TypeError, PermissionError, OSError): pass
        return result

    def dispatch(self, config, operation, session, parameters=None):
        if config.get('transport') != 'ssh': return self._call(config, operation, session, parameters)
        # Revalidate pairing and pinning on every operation, including reads.
        current = self.remote_config(config['device_id'])
        if current != config: raise PermissionError('La configuración del host remoto cambió')
        ssh = shutil.which('ssh.exe')
        if not ssh: raise RuntimeError('OpenSSH no está disponible')
        program = guest_program()
        remote = ' '.join(shlex.quote(x) for x in ('python3','-c',program,operation,config['runtime'],session))
        known = str(Path(config['known_hosts'])).replace('\\','/')
        args = [ssh,'-F','NUL','-T','-p',str(config['port']),'-i',config['identity_file'],
                '-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','IdentitiesOnly=yes',
                '-o','PasswordAuthentication=no','-o','KbdInteractiveAuthentication=no',
                '-o','ClearAllForwardings=yes','-o','PermitLocalCommand=no','-o','GlobalKnownHostsFile=NUL',
                '-o',f'UserKnownHostsFile="{known}"',f"{config['user']}@{config['host']}",remote]
        payload = base64.b64encode(json.dumps(parameters or {}).encode()) + b'\n'
        proc = run_bounded(args, payload, 45)
        if proc.returncode: raise RuntimeError('Falló SSH del host autorizado: ' + proc.stderr.decode('utf-8','replace')[-1500:])
        return json.loads(proc.stdout)

    @staticmethod
    def _call(config, operation, session, parameters=None):
        command = guest_program()
        payload = base64.b64encode(json.dumps(parameters or {}).encode()) + b'\n'
        proc = run_bounded(['wsl.exe','-d',config['distro'],'-u',config['user'],'--exec','python3','-c',
                               command,operation,config['runtime'],session],
                              payload, 30)
        if proc.returncode:
            raise RuntimeError('Falló el escritorio WSL: ' + proc.stderr.decode('utf-8','replace')[-1500:])
        return json.loads(proc.stdout)

    def _binding(self, sid):
        row = self.spaces.db.execute('SELECT binding FROM space_desktop_v1 WHERE space_id=?', (sid,)).fetchone()
        return json.loads(row[0]) if row else None

    def _verify(self, binding):
        self.leases.verify_fencing_token(resource_type=binding.get('resource_type','vm_instance'), resource_key=binding['session_id'],
            owner_run_id=binding['owner_run_id'], fencing_token=binding['fencing_token'])

    @staticmethod
    def inputs(binding, operation, parameters=None):
        return {k: binding[k] for k in ('session_id','owner_run_id','fencing_token')} | {
            'operation': operation, 'parameters': parameters or {}}

    def bind(self, sid):
        with self.spaces.lock:
            space = self.spaces._get(sid)
            if space['space_type'] not in ('DESKTOP','REMOTE') or space['lifecycle_state'] != 'READY':
                raise ValueError('Se requiere un Desktop Space listo')
            config = self.remote_config(space['host_device_id']) if space['space_type'] == 'REMOTE' else self.config()
            resource_type = 'remote_worker' if space['space_type'] == 'REMOTE' else 'vm_instance'
            old = self._binding(sid)
            if old:
                self._verify(old)
                return self.inputs(old, 'start')
            identity = uuid.uuid4().hex
            lease = self.leases.acquire_lease(lease_id=identity, owner_run_id=identity,
                resource_type=resource_type, resource_key=identity, ttl_ms=3600000)
            binding = dict(session_id=identity, owner_run_id=identity, lease_id=identity, fencing_token=lease['fencing_token'],
                           config=config, state='bound', resource_type=resource_type, expires_at=time.time()+3600)
            try:
                with self.spaces.db:
                    self.spaces.db.execute('INSERT INTO space_desktop_v1 VALUES(?,?)', (sid,json.dumps(binding)))
                    self.spaces._event(sid, 'desktop.bound', {})
            except Exception:
                self.leases.release_lease(identity)
                raise
            return self.inputs(binding, 'start')

    @staticmethod
    def _human_takeover_allows(space, sid, operation, parameters, *, inputs=None, consume=False):
        viewers = getattr(space, 'viewers', None)
        if viewers is None or viewers.agent_control_allowed(sid):
            return
        if consume:
            if inputs is not None and viewers.consume_human_ticket(sid, inputs):
                return
            raise PermissionError('HUMAN_TAKEOVER_ACTIVE')
        params = parameters or {}
        if (operation in ('click', 'type', 'key')
                and params.get('frame_sha256') == viewers.current_frame_sha(sid)):
            return
        raise PermissionError('HUMAN_TAKEOVER_ACTIVE')

    def operation(self, sid, operation, parameters=None):
        validate_operation(operation, parameters or {})
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding: raise ValueError('Escritorio sin vincular')
            self._verify(binding)
            self._human_takeover_allows(self.spaces, sid, operation, parameters)
            return self.inputs(binding, operation, parameters)

    def cursor_binding(self, session_id, *, owner_run_id=None, fencing_token=None):
        """Return a unique, current Space/Act binding for a cursor event.

        Cursor telemetry is observational, but it must not project a delayed or
        stale desktop result into a Space after its lease has been revoked.
        Requiring the action's run and fence also prevents a reused session ID
        from borrowing another run's actor label.
        """
        if (not isinstance(session_id, str) or not session_id
                or not isinstance(owner_run_id, str) or not owner_run_id
                or type(fencing_token) is not int or fencing_token < 1):
            return None
        with self.spaces.lock:
            matches = []
            for row in self.spaces.db.execute('SELECT space_id,binding FROM space_desktop_v1').fetchall():
                try:
                    binding = json.loads(row['binding'])
                except (TypeError, ValueError):
                    continue
                if isinstance(binding, dict) and binding.get('session_id') == session_id:
                    matches.append((row['space_id'], binding))
            if len(matches) != 1:
                return None
            space_id, binding = matches[0]
            if (binding.get('owner_run_id') != owner_run_id
                    or binding.get('fencing_token') != fencing_token
                    or binding.get('state') != 'running'):
                return None
            try:
                self._verify(binding)
                space = self.spaces._get(space_id)
            except (PermissionError, ValueError, LookupError, KeyError, TypeError):
                return None
            act_id = space.get('owner_act_id')
            if space.get('lifecycle_state') != 'READY' or not isinstance(act_id, str) or not act_id.strip():
                return None
            return {'space_id': space_id, 'act_id': act_id}

    def execute(self, inputs):
        with self.spaces.lock:
            rows = self.spaces.db.execute('SELECT space_id,binding FROM space_desktop_v1').fetchall()
            for row in rows:
                binding = json.loads(row['binding'])
                if binding['session_id'] != inputs.get('session_id'): continue
                if any(inputs.get(k) != binding[k] for k in ('owner_run_id','fencing_token')):
                    raise PermissionError('Arrendamiento de escritorio inválido')
                self._verify(binding)
                op, params = inputs['operation'], inputs.get('parameters', {})
                validate_operation(op, params)
                if op not in ('start', 'stop'):
                    self._human_takeover_allows(self.spaces, row['space_id'], op, params,
                                                inputs=inputs, consume=True)
                if op == 'start' and binding['state'] != 'bound': raise ValueError('Sesión ya iniciada o pendiente de revisión')
                if op != 'start' and binding['state'] != 'running': raise ValueError('Sesión no activa')
                ttl = min(3600,int(binding['expires_at']-time.time())) if op == 'start' else None
                if op == 'start' and ttl < 1: raise ValueError('El arrendamiento venció')
                if op in ('start','stop'):
                    binding['state'] = 'uncertain'
                    with self.spaces.db:
                        self.spaces.db.execute('UPDATE space_desktop_v1 SET binding=? WHERE space_id=?', (json.dumps(binding),row['space_id']))
                transport_params = params
                result = None
                if op == 'start':
                    transport_params = {'ttl_seconds':ttl}
                if op == 'transfer':
                    from .spaces import checked_path
                    space = self.spaces._get(row['space_id'])
                    resource = self.spaces.db.execute('SELECT data FROM space_resources_v1 WHERE id=? AND space_id=?',
                        (params['resource_id'],row['space_id'])).fetchone()
                    if not resource: raise ValueError('Recurso ajeno al espacio')
                    resource = json.loads(resource[0]); path = checked_path(resource['path'])
                    root = Path(space['workspace_root']).resolve(strict=True)
                    size = path.stat().st_size if path.is_file() else -1
                    if (not resource.get('prepared') or not path.is_file() or not path.is_relative_to(root)
                            or resource['sha256'] != params['sha256'] or size > MAX_TRANSFER_BYTES
                            or int(resource.get('size', -1)) != size):
                        raise ValueError('Se requiere un archivo preparado del espacio')
                    if size > MAX_INLINE_TRANSFER_BYTES:
                        result = self._transfer_blocks(binding['config'], binding['session_id'],
                                                       params, resource, path, size)
                    else:
                        data = path.read_bytes()
                        if len(data) > MAX_INLINE_TRANSFER_BYTES or hashlib.sha256(data).hexdigest() != params['sha256']:
                            raise ValueError('El recurso cambió')
                        name = re.sub(r'[^A-Za-z0-9_.-]','_',Path(resource.get('original_path',path)).name)[:120]
                        transport_params = dict(params, filename=name or 'resource', data_base64=base64.b64encode(data).decode())
                if op == 'export':
                    result = {}
                if result is None:
                    result = self.dispatch(binding['config'], op, binding['session_id'], transport_params)
                if op == 'export':
                    space = self.spaces._get(row['space_id'])
                    root = Path(space['workspace_root']).resolve(strict=True)
                    if root.parent != self.spaces.root: raise ValueError('Raíz de espacio inválida')
                    target = self._write_export_blocks(binding['config'], binding['session_id'], params, root)
                    self._verify(binding)
                    _, resource = self.spaces.intake(row['space_id'],str(target))
                    result = {'state':'confirmed','sha256':params['sha256'],'resource_id':resource['resource_id'],
                              'path':str(target.relative_to(root))}
                if op == 'transfer' and result.get('sha256') == params['sha256']:
                    self._verify(binding)
                    with self.spaces.db:
                        self.spaces._event(row['space_id'],'desktop.resource_transferred',params)
                if op in ('start','stop'):
                    binding['state'] = 'running' if op == 'start' and result.get('running') else 'stopped' if op == 'stop' and result.get('stopped') else 'uncertain'
                    with self.spaces.db:
                        self.spaces.db.execute('UPDATE space_desktop_v1 SET binding=? WHERE space_id=?', (json.dumps(binding),row['space_id']))
                return result
            raise ValueError('Sesión de escritorio desconocida')

    def _transfer_blocks(self, config, session, params, resource, path, size):
        entry = resource.get('file_entry')
        entry = dict(entry) if entry is not None else describe_file(path, path.name)
        if entry.get('sha256') != params['sha256'] or int(entry.get('size', -1)) != size:
            raise ValueError('El recurso cambió')
        blocks = entry.get('blocks') or []
        if not blocks or sum(block['length'] for block in blocks) != size:
            raise ValueError('Manifiesto de bloques requerido')
        filename = re.sub(r'[^A-Za-z0-9_.-]', '_',
                          Path(resource.get('original_path', path)).name)[:120] or 'resource'
        last_result = None
        with path.open('rb') as stream:
            for index, block in enumerate(blocks):
                if block['offset'] + block['length'] > size or block['length'] > TRANSFER_BLOCK_BYTES:
                    raise ValueError('Bloque de recurso inválido')
                stream.seek(block['offset'])
                data = stream.read(block['length'])
                if len(data) != block['length'] or hashlib.sha256(data).hexdigest() != block['sha256']:
                    raise ValueError('El recurso cambió')
                chunk_params = {
                    'resource_id': params['resource_id'], 'filename': filename,
                    'sha256': params['sha256'], 'offset': block['offset'],
                    'length': block['length'], 'block_sha256': block['sha256'],
                    'data_base64': base64.b64encode(data).decode('ascii'),
                    'total_size': size, 'last': index == len(blocks) - 1,
                }
                response = self.dispatch(config, 'transfer-block', session, chunk_params)
                if not isinstance(response, dict) or response.get('error'):
                    raise RuntimeError('Transferencia por bloques fallida: ' +
                                       str((response or {}).get('error', 'respuesta inválida')))
                if index < len(blocks) - 1:
                    if response.get('state') != 'continued' or int(response.get('next_offset', -1)) != block['offset'] + block['length']:
                        raise RuntimeError('El escritorio no confirmó el bloque')
                else:
                    last_result = response
        if not last_result or last_result.get('sha256') != params['sha256']:
            raise ValueError('Transferencia por bloques sin verificación final')
        return {'state': 'confirmed', 'sha256': params['sha256'],
                'path': last_result.get('path', 'workspace/' + params['resource_id'] + '-' + filename)}

    def _write_export_blocks(self, config, session, params, root):
        folder = root / 'exports'
        if folder.exists() or folder.is_symlink():
            if folder.is_symlink() or not folder.is_dir():
                raise ValueError('Destino de exportación inválido')
        else:
            folder.mkdir()
        if folder.resolve() != folder:
            raise ValueError('Destino de exportación inválido')
        target = folder / (params['sha256'][:16] + '-' + params['name'])
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError('Conflicto de exportación')
        if target.exists():
            if _file_sha256(target) != params['sha256']:
                raise ValueError('Conflicto de exportación')
            return target
        part = target.with_name(target.name + '.axxpart')
        if part.is_symlink() or (part.exists() and not part.is_file()):
            raise ValueError('Destino de exportación inválido')
        try:
            if part.exists():
                part.unlink()
        except OSError as exc:
            raise ValueError('Destino de exportación inválido') from exc
        hasher = hashlib.sha256()
        offset = 0
        expected_size = None
        created = False
        try:
            for _ in range(MAX_TRANSFER_BLOCKS):
                request_length = min(MAX_INLINE_TRANSFER_BYTES, MAX_TRANSFER_BYTES - offset)
                if request_length <= 0:
                    raise ValueError('Exportación excede el límite')
                response = self.dispatch(config, 'export-block', session, {
                    'name': params['name'], 'offset': offset, 'length': request_length})
                if not isinstance(response, dict) or 'data_base64' not in response:
                    raise RuntimeError('Exportación por bloques inválida')
                chunk = base64.b64decode(response['data_base64'], validate=True)
                if len(chunk) > MAX_INLINE_TRANSFER_BYTES:
                    raise ValueError('Bloque de exportación demasiado grande')
                if int(response.get('offset', -1)) != offset or len(chunk) != int(response.get('length', len(chunk))):
                    raise ValueError('Bloque de exportación inconsistente')
                size = response.get('size')
                if type(size) is not int or not 0 <= size <= MAX_TRANSFER_BYTES:
                    raise ValueError('Tamaño de exportación inválido')
                if expected_size is None:
                    expected_size = size
                elif expected_size != size:
                    raise ValueError('El archivo remoto cambió')
                if offset + len(chunk) > expected_size:
                    raise ValueError('Bloque de exportación excede el archivo')
                if not chunk and not response.get('eof'):
                    raise ValueError('Bloque de exportación vacío')
                with part.open('ab' if created else 'xb') as stream:
                    created = True
                    stream.write(chunk)
                hasher.update(chunk)
                offset += len(chunk)
                if response.get('eof'):
                    break
                if not chunk:
                    raise ValueError('Exportación incompleta')
            else:
                raise ValueError('Exportación excede el límite de bloques')
            if expected_size is None or offset != expected_size:
                raise ValueError('Exportación incompleta')
            if hasher.hexdigest() != params['sha256']:
                raise ValueError('La exportación no coincide')
            os.replace(part, target)
            if target.is_symlink() or not target.is_file() or _file_sha256(target) != params['sha256']:
                raise ValueError('Lectura de exportación inválida')
            return target
        except Exception:
            try:
                if part.exists() and not part.is_symlink():
                    part.unlink()
            except OSError:
                pass
            raise

    def preview(self, sid):
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding: raise ValueError('Escritorio sin vincular')
            self._verify(binding)
            if binding['state'] != 'running': raise ValueError('Sesión no activa')
            return self.dispatch(binding['config'], 'preview', binding['session_id'])['png_base64']

    def preview_frame(self, sid):
        image = self.preview(sid)
        return {'png_base64':image, 'frame_sha256':hashlib.sha256(base64.b64decode(image,validate=True)).hexdigest()}

    def observe(self, sid):
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding or binding['state'] != 'running': raise ValueError('Escritorio no activo')
            self._verify(binding)
            return self.dispatch(binding['config'], 'status', binding['session_id'])

    def files(self, sid):
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding or binding['state'] != 'running': raise ValueError('Escritorio no activo')
            self._verify(binding)
            return self.dispatch(binding['config'], 'files', binding['session_id'])

    def reconcile(self, sid):
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding: raise ValueError('Escritorio sin vincular')
            from backend.workspaces.leases import StaleFencingTokenError
            try: self._verify(binding)
            except StaleFencingTokenError:
                result = self.dispatch(binding['config'], 'inspect', binding['session_id'])
                if result.get('state') != 'stopped': raise
                binding['state'] = 'stopped'
                with self.spaces.db:
                    self.spaces.db.execute('UPDATE space_desktop_v1 SET binding=? WHERE space_id=?',(json.dumps(binding),sid))
                return result
            result = self.dispatch(binding['config'], 'inspect', binding['session_id'])
            if result['state'] in ('running','stopped'):
                binding['state'] = result['state']
                with self.spaces.db:
                    self.spaces.db.execute('UPDATE space_desktop_v1 SET binding=? WHERE space_id=?', (json.dumps(binding),sid))
                    self.spaces._event(sid, 'desktop.reconciled', {'state':result['state']})
            return result

    def release(self, sid):
        with self.spaces.lock:
            binding = self._binding(sid)
            if not binding: return
            if binding['state'] not in ('bound','stopped'):
                raise ValueError('Detén la sesión con aprobación o reconcilia su estado antes de liberar')
            self.leases.release_lease(binding['lease_id'])
            with self.spaces.db:
                self.spaces.db.execute('DELETE FROM space_desktop_v1 WHERE space_id=?', (sid,))
                self.spaces._event(sid, 'desktop.released', {})

    def close(self):
        # Bindings are retained across restarts for explicit reconciliation.
        pass
