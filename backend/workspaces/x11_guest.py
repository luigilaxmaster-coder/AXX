"""WSL guest program, sent to Python as source without installing an agent."""

SOURCE = r'''
import base64, hashlib, json, os, pathlib, re, secrets, socket, stat, struct, subprocess, sys, time, zlib

op, runtime, sid = sys.argv[1:4]
if not re.fullmatch(r'/var/tmp/axx-spaces-x11-[A-Za-z0-9]{8}', runtime) or not re.fullmatch(r'[a-f0-9]{32}', sid):
    raise ValueError('Invalid runtime or session')
root = pathlib.Path(runtime) / 'root'
directory = pathlib.Path('/var/tmp/axx-space-desktop-' + sid)
sockpath = str(directory / 'control.sock')
encoded_payload = sys.argv[4] if len(sys.argv) > 4 else sys.stdin.buffer.readline(12 * 1024 * 1024).decode().strip()
payload = json.loads(base64.b64decode(encoded_payload)) if encoded_payload else {}

def reply(value):
    print(json.dumps(value, separators=(',', ':')), flush=True)

def request(data):
    if not directory.is_dir() or directory.is_symlink() or directory.stat().st_uid != os.getuid():
        raise RuntimeError('Desktop session unavailable')
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(12); s.connect(sockpath)
        s.sendall(json.dumps(data).encode() + b'\n')
        stream = s.makefile('rb')
        result = json.loads(stream.readline(12 * 1024 * 1024))
        if 'error' in result: raise RuntimeError(result['error'])
        return result

def png_frame(path):
    data = path.read_bytes()
    header = struct.unpack('>25I', data[:100])
    offset, version, fmt, depth, width, height, _, byte_order = header[:8]
    bpp, stride, colors = header[11], header[12], header[19]
    if version != 7 or fmt != 2 or depth != 24 or bpp != 32 or byte_order != 0 or width > 1920 or height > 1080:
        raise ValueError('Unsupported framebuffer format')
    offset += colors * 12
    if len(data) < offset + stride * height: raise ValueError('Incomplete framebuffer')
    rows = []
    for y in range(height):
        row = data[offset+y*stride:offset+y*stride+width*4]
        rgb = bytearray(width*3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows.append(b'\0' + rgb)
    def chunk(tag, value):
        return struct.pack('>I', len(value)) + tag + value + struct.pack('>I', zlib.crc32(tag+value)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width,height,8,2,0,0,0)) + chunk(b'IDAT',zlib.compress(b''.join(rows),3)) + chunk(b'IEND',b'')

def frame_pixels(png):
    # png_frame emits RGB8, non-interlaced rows with filter 0.
    pos, compressed = 8, bytearray()
    while pos < len(png):
        size = struct.unpack_from('>I', png, pos)[0]; tag = png[pos+4:pos+8]
        if tag == b'IDAT': compressed.extend(png[pos+8:pos+8+size])
        pos += size + 12
    raw = zlib.decompress(compressed)
    stride = 1024*3 + 1
    if len(raw) != stride*768 or any(raw[y*stride] for y in range(768)): raise ValueError('Invalid frame')
    return raw, stride

def caret_only(before, after, point=None):
    a, stride = frame_pixels(before); b, _ = frame_pixels(after)
    changed = []
    for y in range(768):
        start = y*stride + 1
        if a[start:start+3072] == b[start:start+3072]: continue
        for x in range(1024):
            i = start+x*3
            if a[i:i+3] != b[i:i+3]:
                if point and abs(x-point[0]) <= 12 and abs(y-point[1]) <= 12: return False
                changed.append((x,y))
                if len(changed)>128: return False
    return bool(changed) and max(x for x,y in changed)-min(x for x,y in changed)<=3 and max(y for x,y in changed)-min(y for x,y in changed)<=32

def serve():
    import signal
    def terminate(signum, frame): raise SystemExit(1)
    signal.signal(signal.SIGTERM, terminate)
    env = {'PATH':'/usr/bin:/bin:/usr/sbin:/sbin', 'LANG':'C.UTF-8', 'LC_ALL':'C.UTF-8', 'SHELL':'/bin/sh'}
    env['LD_LIBRARY_PATH'] = str(root / 'usr/lib/x86_64-linux-gnu')
    env['PATH'] = str(root / 'usr/bin') + ':' + env['PATH']
    env['XDG_CONFIG_HOME'] = str(directory / 'config')
    env['XDG_DATA_DIRS'] = str(root / 'usr/share') + ':/usr/local/share:/usr/share'
    env['XDG_CONFIG_DIRS'] = str(root / 'etc/xdg') + ':/etc/xdg'
    schemas = root / 'usr/share/glib-2.0/schemas'
    if (schemas / 'gschemas.compiled').is_file(): env['GSETTINGS_SCHEMA_DIR'] = str(schemas)
    env['GSETTINGS_BACKEND'] = 'memory'
    env['HOME'] = str(directory / 'home')
    for name in ('upper','work','config','home','workspace'): (directory / name).mkdir(exist_ok=True)
    env['AXX_SPACE_WORKSPACE'] = str(directory / 'workspace')
    # Hide host-mounted drives and other home directories in this private namespace.
    for target in ('/mnt','/home'):
        if pathlib.Path(target).is_dir():
            subprocess.run(['mount','-t','tmpfs','-o','size=1m,nosuid,nodev,noexec','tmpfs',target],check=True)
    # Ubuntu Xvfb uses a compiled-in /usr/bin/xkbcomp path. The overlay is private
    # to this mount namespace and disappears when the supervisor exits.
    if not pathlib.Path('/usr/bin/xkbcomp').exists():
        subprocess.run(['mount','-t','overlay','overlay','-o',
            f'lowerdir=/usr/bin,upperdir={directory}/upper,workdir={directory}/work','/usr/bin'], check=True)
        pathlib.Path('/usr/bin/xkbcomp').symlink_to(root / 'usr/bin/xkbcomp')
    processes = []
    frames = {}
    MAX_BLOCK = 4*1024*1024
    MAX_TRANSFER = 512*1024*1024
    def digest_fd(fd):
        h = hashlib.sha256(); size = 0
        with os.fdopen(fd, 'rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                size += len(chunk)
                if size > MAX_TRANSFER: raise ValueError('File too large')
                h.update(chunk)
        return size, h.hexdigest()
    def active_window():
        return run(['xprop','-root','_NET_ACTIVE_WINDOW']).strip()
    expires = time.monotonic() + json.loads((directory/'session.json').read_text())['ttl_seconds']
    log = (directory / 'session.log').open('ab', buffering=0)
    def launch(args):
        p = subprocess.Popen(args, env=env, cwd=directory/'workspace', stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        processes.append(p); return p
    def run(args):
        return subprocess.run(args, env=env, capture_output=True, text=True, timeout=6, check=True).stdout
    def windows():
        clients = run(['xprop','-root','_NET_CLIENT_LIST'])
        result = []
        for wid in re.findall(r'0x[0-9a-fA-F]+', clients)[:20]:
            try:
                title = run(['xdotool','getwindowname',wid]).strip()[:300]
                try: pid = run(['xdotool','getwindowpid',wid]).strip()
                except subprocess.SubprocessError: pid = ''
                if title: result.append({'id':wid,'title':title,'pid':int(pid) if pid.isdigit() else None})
            except (subprocess.SubprocessError, OSError):
                continue
        return result
    try:
        server = None
        for number in range(100, 600):
            if pathlib.Path(f'/tmp/.X{number}-lock').exists() or pathlib.Path(f'/tmp/.X11-unix/X{number}').exists(): continue
            display = ':' + str(number)
            auth = directory / 'auth'
            run(['xauth','-f',str(auth),'add',display,'.',secrets.token_hex(16)])
            env.update(DISPLAY=display, XAUTHORITY=str(auth))
            server = launch(['Xvfb',display,'-screen','0','1024x768x24','-nolisten','tcp','-auth',str(auth),
                             '-fbdir',str(directory),'-fp',str(root/'usr/share/fonts/X11/misc')])
            for _ in range(40):
                if server.poll() is not None: break
                if subprocess.run(['xdpyinfo'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode == 0: break
                time.sleep(.1)
            else: raise RuntimeError('Xvfb readiness timeout')
            if server.poll() is None: break
        if server is None or server.poll() is not None: raise RuntimeError('Xvfb failed')
        config = root / 'etc/xdg/openbox/rc.xml'
        wm = launch(['openbox','--sm-disable'] + (['--config-file',str(config)] if config.exists() else []))
        for _ in range(40):
            if wm.poll() is not None: raise RuntimeError('Openbox failed to start')
            if 'window id #' in run(['xprop','-root','_NET_SUPPORTING_WM_CHECK']): break
            time.sleep(.1)
        else: raise RuntimeError('Openbox readiness timeout')
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(sockpath); os.chmod(sockpath,0o600); listener.listen(4); listener.settimeout(1)
            while True:
                if time.monotonic() >= expires: break
                try: conn,_ = listener.accept()
                except socket.timeout: continue
                with conn:
                    conn.settimeout(10)
                    try:
                        raw = conn.makefile('rb').readline(12*1024*1024)
                        if len(raw)>12*1024*1024: raise ValueError('Request too large')
                        msg=json.loads(raw); action=msg.get('action')
                        if server.poll() is not None: raise RuntimeError('Xvfb stopped')
                        if action in ('click','type','key'):
                            current = png_frame(directory/'Xvfb_screen0'); actual=hashlib.sha256(current).hexdigest()
                            requested = msg.get('frame_sha256')
                            if requested != actual:
                                old = frames.get(requested)
                                point = (msg.get('x'),msg.get('y')) if action == 'click' else None
                                if (not old or time.monotonic()-old[2]>120 or old[1]!=active_window()
                                        or not caret_only(old[0],current,point)):
                                    raise ValueError('Desktop view changed; refresh before input')
                        if action == 'status': result={'running':True,'width':1024,'height':768,'windows':windows(),
                            'window_tree':run(['xwininfo','-root','-tree'])[-12000:],
                            'pointer':run(['xdotool','getmouselocation','--shell'])[:500]}
                        elif action == 'preview':
                            frame = png_frame(directory/'Xvfb_screen0'); digest=hashlib.sha256(frame).hexdigest()
                            frames[digest] = (frame,active_window(),time.monotonic())
                            while len(frames)>32: frames.pop(next(iter(frames)))
                            result={'png_base64':base64.b64encode(frame).decode()}
                        elif action == 'launch':
                            app=msg.get('app')
                            previous = {w['id'] for w in windows()}
                            if app == 'terminal': p=launch(['xterm','-title','AXX Space Terminal'])
                            elif app == 'message': p=launch(['xmessage','-title','AXX Space Message','-buttons','OK:0','-default','OK','AXX Space ready'])
                            elif app == 'editor':
                                filename = msg.get('filename')
                                if filename is not None and (not isinstance(filename,str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}',filename)):
                                    raise ValueError('Invalid editor filename')
                                target = directory/'workspace'/filename if filename else None
                                if target and target.is_symlink(): raise ValueError('Invalid editor target')
                                p=launch(['mousepad','--disable-server'] + ([str(target)] if target else []))
                            else: raise ValueError('Unsupported application')
                            time.sleep(.4)
                            if p.poll() is not None: raise RuntimeError('Application exited')
                            title = {'terminal':'AXX Space Terminal','message':'AXX Space Message','editor':'Mousepad'}[app]
                            found = []
                            for _ in range(20):
                                found = [w for w in windows() if title in w['title'] and w['id'] not in previous
                                         and w.get('pid') in (None,p.pid)]
                                if found or p.poll() is not None: break
                                time.sleep(.1)
                            if not found: raise RuntimeError('Window not observed')
                            window = found[-1]
                            run(['xdotool','windowactivate','--sync',window['id']])
                            result={'state':'confirmed','launched':app,'pid':p.pid,'window_title':window['title']}
                        elif action == 'click':
                            x,y=msg.get('x'),msg.get('y')
                            if type(x) is not int or type(y) is not int or not (0<=x<1024 and 0<=y<768): raise ValueError('Invalid coordinates')
                            run(['xdotool','mousemove',str(x),str(y),'click','1']); result={'state':'uncertain','dispatched':True}
                        elif action == 'type':
                            text=msg.get('text')
                            if not isinstance(text,str) or not 1<=len(text)<=2000 or any(ord(c)<32 for c in text): raise ValueError('Invalid text')
                            run(['xdotool','type','--clearmodifiers','--',text]); result={'state':'uncertain','dispatched':True}
                        elif action == 'key':
                            key=msg.get('key')
                            if key not in ('Return','Tab','Escape','BackSpace','Up','Down','Left','Right','ctrl+c','ctrl+d','ctrl+a','ctrl+s','ctrl+l'): raise ValueError('Invalid key')
                            run(['xdotool','key','--clearmodifiers',key]); result={'state':'uncertain','dispatched':True}
                        elif action == 'transfer':
                            rid, name, digest = msg.get('resource_id'), msg.get('filename'), msg.get('sha256')
                            if (not isinstance(rid,str) or not re.fullmatch(r'[a-f0-9]{32}',rid)
                                    or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',name)
                                    or name in ('.','..') or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest)):
                                raise ValueError('Invalid resource identity')
                            data=base64.b64decode(msg.get('data_base64',''),validate=True)
                            if len(data)>4*1024*1024 or hashlib.sha256(data).hexdigest()!=digest: raise ValueError('Resource hash mismatch')
                            filename=rid+'-'+name
                            fd=os.open(directory/'workspace',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                            try:
                                try:
                                    target=os.open(filename,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
                                    with os.fdopen(target,'wb') as f: f.write(data)
                                except FileExistsError: pass
                                target=os.open(filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
                                with os.fdopen(target,'rb') as f:
                                    if hashlib.sha256(f.read(4*1024*1024+1)).hexdigest()!=digest: raise ValueError('Resource destination conflict')
                            finally: os.close(fd)
                            result={'state':'confirmed','sha256':digest,'path':'workspace/'+filename}
                        elif action == 'transfer-block':
                            rid, name = msg.get('resource_id'), msg.get('filename')
                            digest, block_digest = msg.get('sha256'), msg.get('block_sha256')
                            offset, length = msg.get('offset'), msg.get('length')
                            total_size, last = msg.get('total_size'), msg.get('last')
                            if (not isinstance(rid,str) or not re.fullmatch(r'[a-f0-9]{32}',rid)
                                    or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',name)
                                    or name in ('.','..') or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest)
                                    or not isinstance(block_digest,str) or not re.fullmatch(r'[a-f0-9]{64}',block_digest)
                                    or type(offset) is not int or type(length) is not int or offset < 0
                                    or not 1 <= length <= MAX_BLOCK or type(total_size) is not int
                                    or not 0 <= total_size <= MAX_TRANSFER or not isinstance(last,bool)
                                    or offset + length > total_size):
                                raise ValueError('Invalid transfer block')
                            data = base64.b64decode(msg.get('data_base64',''), validate=True)
                            if len(data) != length or hashlib.sha256(data).hexdigest() != block_digest:
                                raise ValueError('Transfer block mismatch')
                            filename = rid + '-' + name
                            part = '.' + filename + '.axxpart'
                            wfd = os.open(directory/'workspace', os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                            try:
                                target_fd = os.open(part, os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW, 0o600, dir_fd=wfd)
                                try:
                                    current = os.fstat(target_fd).st_size
                                    if offset == 0:
                                        if current: os.ftruncate(target_fd, 0)
                                    elif current != offset:
                                        raise ValueError('Transfer offset mismatch')
                                    os.lseek(target_fd, offset, os.SEEK_SET)
                                    view = memoryview(data); written = 0
                                    while written < len(view):
                                        step = os.write(target_fd, view[written:])
                                        if step <= 0: raise OSError('Short block write')
                                        written += step
                                finally:
                                    os.close(target_fd)
                                if not last:
                                    result = {'state':'continued','next_offset': offset + length}
                                else:
                                    size, whole = digest_fd(os.open(part, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=wfd))
                                    if size != total_size or whole != digest:
                                        try: os.unlink(part, dir_fd=wfd)
                                        except OSError: pass
                                        raise ValueError('Resource hash mismatch')
                                    try:
                                        existing_fd = os.open(filename, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=wfd)
                                    except FileNotFoundError:
                                        existing_fd = None
                                    if existing_fd is not None:
                                        size2, whole2 = digest_fd(existing_fd)
                                        if size2 != total_size or whole2 != digest:
                                            raise ValueError('Resource destination conflict')
                                        os.unlink(part, dir_fd=wfd)
                                    else:
                                        os.replace(part, filename, src_dir_fd=wfd, dst_dir_fd=wfd)
                                    result = {'state':'confirmed','sha256':digest,'path':'workspace/'+filename,
                                              'next_offset': size}
                            finally:
                                os.close(wfd)
                        elif action == 'export-block':
                            name, offset, length = msg.get('name'), msg.get('offset'), msg.get('length')
                            if (not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}',name)
                                    or name in ('.','..') or type(offset) is not int or type(length) is not int
                                    or offset < 0 or not 1 <= length <= MAX_BLOCK):
                                raise ValueError('Invalid export block')
                            wfd = os.open(directory/'workspace', os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                            try:
                                f = os.open(name, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=wfd)
                                try:
                                    info = os.fstat(f)
                                    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_TRANSFER:
                                        raise ValueError('Unsupported file')
                                    if offset > info.st_size:
                                        raise ValueError('Invalid export offset')
                                    want = min(length, info.st_size - offset)
                                    try:
                                        chunk = os.pread(f, want, offset)
                                    except AttributeError:
                                        os.lseek(f, offset, os.SEEK_SET)
                                        chunk = os.read(f, want)
                                    if len(chunk) > length: raise ValueError('Export block too large')
                                    size = info.st_size
                                finally:
                                    os.close(f)
                            finally:
                                os.close(wfd)
                            result = {'state':'confirmed' if offset + len(chunk) >= size else 'continued',
                                      'offset': offset, 'length': len(chunk), 'size': size,
                                      'eof': offset + len(chunk) >= size,
                                      'data_base64': base64.b64encode(chunk).decode()}
                        elif action in ('files','export'):
                            fd=os.open(directory/'workspace',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                            def read_file(name):
                                if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}',name) or name in ('.','..'):
                                    raise ValueError('Invalid file name')
                                f=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
                                with os.fdopen(f,'rb') as stream:
                                    info=os.fstat(stream.fileno())
                                    if not stat.S_ISREG(info.st_mode) or info.st_size>4*1024*1024: raise ValueError('Unsupported file')
                                    data=stream.read(4*1024*1024+1)
                                if len(data)>4*1024*1024: raise ValueError('File too large')
                                return data
                            try:
                                if action == 'files':
                                    entries=[]
                                    for name in sorted(os.listdir(fd))[:100]:
                                        try:
                                            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}',name) or name in ('.','..'):
                                                continue
                                            f = os.open(name, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=fd)
                                            try:
                                                info = os.fstat(f)
                                                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_TRANSFER:
                                                    continue
                                                with os.fdopen(f, 'rb') as stream:
                                                    f = None
                                                    h = hashlib.sha256(); size = 0
                                                    for chunk in iter(lambda: stream.read(1024*1024), b''):
                                                        size += len(chunk)
                                                        if size > MAX_TRANSFER: raise ValueError('File too large')
                                                        h.update(chunk)
                                                if size != info.st_size: continue
                                                entries.append({'name':name,'size':size,'sha256':h.hexdigest()})
                                            finally:
                                                if f is not None:
                                                    os.close(f)
                                        except (OSError,ValueError): continue
                                    result={'files':entries}
                                else:
                                    name=msg.get('name'); data=read_file(name); digest=hashlib.sha256(data).hexdigest()
                                    if digest!=msg.get('sha256'): raise ValueError('Export hash mismatch')
                                    result={'state':'confirmed','sha256':digest,'data_base64':base64.b64encode(data).decode()}
                            finally: os.close(fd)
                        elif action == 'stop': result={'state':'stopped','stopped':True}
                        else: raise ValueError('Unsupported operation')
                    except Exception as exc: result={'error':str(exc)[:500]}
                    try: conn.sendall(json.dumps(result,separators=(',',':')).encode()+b'\n')
                    except OSError: pass
                    if 'result' in locals() and result.get('stopped'): break
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                try: os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError: pass
                try: p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    try: os.killpg(p.pid, signal.SIGKILL)
                    except ProcessLookupError: pass
                    p.wait()
        log.close()

if op == 'serve':
    serve()
elif op == 'start':
    if os.getuid() == 0: raise PermissionError('Use a non-root WSL account for desktop sessions')
    directory.mkdir(mode=0o700, exist_ok=False)
    ttl=payload.get('ttl_seconds')
    if type(ttl) is not int or not 1 <= ttl <= 3600: raise ValueError('Invalid session lifetime')
    (directory/'session.json').write_text(json.dumps({'ttl_seconds':ttl}))
    log = (directory / 'supervisor.log').open('ab',buffering=0)
    p = subprocess.Popen(['unshare','--user','--map-root-user','--mount','--propagation','private',sys.executable,'-c',sys.orig_argv[2],
        'serve',runtime,sid], stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    ticks = pathlib.Path(f'/proc/{p.pid}/stat').read_text().rsplit(')',1)[1].split()[19]
    (directory / 'supervisor.json').write_text(json.dumps({'pid':p.pid,'ticks':ticks}))
    for _ in range(100):
        if pathlib.Path(sockpath).exists(): break
        if p.poll() is not None: raise RuntimeError('Desktop supervisor failed: ' + (directory/'supervisor.log').read_text()[-1500:])
        time.sleep(.1)
    try: reply(dict(request({'action':'status'}), state='confirmed'))
    except Exception:
        if p.poll() is None: p.terminate(); p.wait(timeout=8)
        raise
elif op == 'inspect':
    if not directory.is_dir() or directory.is_symlink() or directory.stat().st_uid != os.getuid():
        raise RuntimeError('No owned session record')
    record=json.loads((directory/'supervisor.json').read_text())
    try:
        fields=pathlib.Path(f"/proc/{int(record['pid'])}/stat").read_text().rsplit(')',1)[1].split()
        ticks=None if fields[0]=='Z' else fields[19]
    except FileNotFoundError: ticks=None
    if ticks != record['ticks']: reply({'state':'stopped'})
    else:
        try: reply({'state':'running','status':request({'action':'status'})})
        except (OSError, RuntimeError): reply({'state':'uncertain'})
else:
    reply(request(dict(payload,action=op)))
'''
