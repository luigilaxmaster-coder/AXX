"""Official Antigravity ACP stdio; no IDE token reuse or automatic tool grants."""
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit, unquote
from .session_transport import claude_environment


def executable():
    for value in (shutil.which('agy'), Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))/'agy/bin/agy.exe', Path.home()/'AppData/Local/agy/bin/agy.exe'):
        if value and Path(value).suffix.lower()=='.exe' and Path(value).is_file():
            return str(Path(value).resolve())
    return None


def local_cwd(value):
    """ACP uses URI-style /C:/ paths even when its agent runs on Windows."""
    if not isinstance(value,str) or not value or '\0' in value:return None
    if value.startswith('file:'):
        uri=urlsplit(value)
        if uri.netloc not in ('','localhost'):return None
        value=unquote(uri.path)
    if re.match(r'^/[A-Za-z]:[/\\]',value):value=value[1:]
    return value


class ACP:
    def __init__(self, cwd=None, cancel=None, deadline=None):
        cli=executable()
        if not cli: raise RuntimeError('Instala Antigravity CLI oficial (agy) para conectar estas conversaciones.')
        self.cancel=cancel or threading.Event();self.deadline=deadline or time.monotonic()+25
        self.closed=threading.Event();self.messages=queue.Queue(maxsize=256);self.serial=0;self.stderr=bytearray();self.read_error=None
        self.process=subprocess.Popen([cli,'acp','--stdio','--disable-telemetry'],cwd=cwd,env=claude_environment(),shell=False,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        def read():
            try:
                while not self.closed.is_set():
                    line=self.process.stdout.readline(2*1024*1024+1)
                    if not line:break
                    if len(line)>2*1024*1024:self.read_error='ACP metadata exceeded the bounded message size';break
                    try:message=json.loads(line)
                    except (ValueError,UnicodeError):continue
                    if not isinstance(message,dict):continue
                    while not self.closed.is_set():
                        try:self.messages.put(message,timeout=.1);break
                        except queue.Full:pass
            finally:
                try:self.messages.put(None,timeout=.1)
                except queue.Full:pass
        def drain_errors():
            while not self.closed.is_set():
                chunk=self.process.stderr.read(1024)
                if not chunk:break
                if len(self.stderr)<8192:self.stderr.extend(chunk[:8192-len(self.stderr)])
        threading.Thread(target=read,daemon=True,name='axx-agy-acp').start()
        threading.Thread(target=drain_errors,daemon=True,name='axx-agy-errors').start()

    def write(self, message):
        self.process.stdin.write((json.dumps(message,ensure_ascii=False)+'\n').encode('utf8'));self.process.stdin.flush()

    def rpc(self, method, params, notify=None):
        self.serial+=1;rid=self.serial
        self.write({'jsonrpc':'2.0','id':rid,'method':method,'params':params})
        while time.monotonic()<self.deadline:
            if self.cancel.is_set():raise RuntimeError('Solicitud detenida. No se repetirá automáticamente.')
            try:message=self.messages.get(timeout=.1)
            except queue.Empty:continue
            if message is None:raise RuntimeError(self.read_error or 'Antigravity cerró la conexión. Revisa su autenticación y vuelve a conectar.')
            if message.get('id')==rid and not message.get('method'):
                if message.get('error'):
                    code=message['error'].get('code')
                    if code in (-32000,-32001,-32002):raise RuntimeError('Antigravity no aceptó la operación. Comprueba la sesión y la autenticación de agy.')
                    raise RuntimeError('Antigravity rechazó la operación ACP: '+str(message['error'].get('message','error'))[:240])
                return message.get('result') or {}
            if message.get('method') and 'id' in message:
                # External tool requests stay unapproved. This is a chat transport,
                # never a second filesystem/terminal executor hidden behind AXX.
                reply={'result':{'outcome':{'outcome':'cancelled'}}} if message['method']=='session/request_permission' else {'error':{'code':-32601,'message':'AXX did not authorize this client capability'}}
                self.write({'jsonrpc':'2.0','id':message['id'],**reply})
            elif notify:notify(message)
        raise TimeoutError('Antigravity agotó el plazo. Consulta la conversación antes de reenviar.')

    def initialize(self):
        result=self.rpc('initialize',{'protocolVersion':1,'clientCapabilities':{},'clientInfo':{'name':'AXX','version':'1'}})
        caps=result.get('agentCapabilities',{}).get('sessionCapabilities',{})
        if result.get('protocolVersion')!=1 or 'list' not in caps or 'resume' not in caps:
            raise RuntimeError('Actualiza Antigravity CLI: se requieren sesiones ACP list/resume.')
        return result

    def close(self):
        self.closed.set()
        if self.process.poll() is None:
            if os.name=='nt':
                subprocess.run(['taskkill.exe','/T','/F','/PID',str(self.process.pid)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,timeout=8)
            else:self.process.terminate()
        try:self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=3)
        for stream in (self.process.stdin,self.process.stdout,self.process.stderr):
            try:stream.close()
            except OSError:pass


def sessions(cursor=None):
    if not executable():return {'provider':'antigravity','available':False,'sessions':[],'reason':'Antigravity CLI oficial (agy) no está instalado. La app y el IDE no son el transporte ACP.'}
    client=ACP()
    try:
        client.initialize();data=client.rpc('session/list',{'cursor':cursor} if cursor else {})
        rows=[]
        for row in data.get('sessions',[])[:500]:
            sid,cwd=row.get('sessionId'),local_cwd(row.get('cwd'))
            if not isinstance(sid,str) or not cwd or not Path(cwd).is_absolute() or not Path(cwd).is_dir():continue
            rows.append({'id':sid,'provider':'antigravity','project':str(Path(cwd).resolve()),'title':str(row.get('title') or 'Conversación de Antigravity')[:120],'active':False})
        return {'provider':'antigravity','available':True,'sessions':rows,'next_cursor':data.get('nextCursor'),'scope':'Conversaciones confirmadas por Antigravity ACP; no se importan chats ni credenciales de otros clientes.'}
    finally:client.close()


def run(target,message,cancel,deadline,emit):
    client=ACP(cwd=target['cwd'],cancel=cancel,deadline=deadline);response=''
    try:
        client.initialize()
        loaded=client.rpc('session/resume',{'sessionId':target['session_id'],'cwd':target['cwd'],'mcpServers':[]})
        if loaded.get('sessionId',target['session_id'])!=target['session_id']:raise RuntimeError('Antigravity devolvió otra conversación; no se envió el mensaje.')
        def notify(event):
            nonlocal response
            params=event.get('params') or {};update=params.get('update') or {}
            if params.get('sessionId')==target['session_id'] and update.get('sessionUpdate')=='agent_message_chunk':
                content=update.get('content') or {}
                if content.get('type')=='text':
                    text=str(content.get('text',''))
                    if len(response)+len(text)>512*1024:raise RuntimeError('Respuesta de Antigravity demasiado grande.')
                    response+=text;emit(text)
        result=client.rpc('session/prompt',{'sessionId':target['session_id'],'prompt':[{'type':'text','text':message}]},notify)
        if result.get('stopReason')!='end_turn':raise RuntimeError('Antigravity no confirmó el final del turno. Comprueba la conversación antes de reenviar.')
        return response
    finally:client.close()
