"""Approved local EML acquisition through the existing ActionExecutor only."""
import ctypes
from email import policy
from email.parser import BytesParser
import hashlib
from html.parser import HTMLParser
import os
from pathlib import Path
import threading

from backend.agents.correspondence import analyze

MAX_BYTES=1024*1024


def validate(inputs):
    if not isinstance(inputs,dict) or set(inputs)-{'files','reply_brief'}:
        raise ValueError('Invalid correspondence inputs')
    files=inputs.get('files')
    if not isinstance(files,list) or not 1<=len(files)<=10:
        raise ValueError('Select 1-10 local EML files')
    for item in files:
        if not isinstance(item,dict) or set(item)!={'path','direction','account_id'}:
            raise ValueError('Each EML needs path, direction and local account label')
        if not isinstance(item['path'],str) or len(item['path'])>240 or not Path(item['path']).is_absolute() or Path(item['path']).suffix.lower()!='.eml':
            raise ValueError('Select an absolute .eml path')
        if item['direction'] not in ('inbound','outbound') or not isinstance(item['account_id'],str) or not 1<=len(item['account_id'])<=128:
            raise ValueError('Invalid message direction or local account label')
    brief=inputs.get('reply_brief','')
    if not isinstance(brief,str) or len(brief)>4096:
        raise ValueError('Reply brief exceeds 4096 characters')


def read_snapshot(raw,workspace,cancelled):
    """Check the opened Win32 handle before reading; path prechecks alone race."""
    from .tools import artifact_path_error
    from .file_inspection import fingerprint
    if os.name!='nt':
        raise ValueError('Protected local EML reader currently requires Windows')
    path=Path(raw)
    root=Path(os.path.abspath(workspace))
    if artifact_path_error(str(root)) or artifact_path_error(raw) or not path.is_relative_to(root):
        raise ValueError('EML must be a direct file in the executor workspace without linked parents')
    if cancelled.is_set():raise ValueError('EML read cancelled')
    with path.open('rb') as stream:
        import msvcrt
        from ctypes import wintypes
        k32=ctypes.WinDLL('kernel32',use_last_error=True)
        final=k32.GetFinalPathNameByHandleW
        final.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
        final.restype=wintypes.DWORD
        buf=ctypes.create_unicode_buffer(32768)
        size=final(wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno())),buf,len(buf),0)
        if not 0<size<len(buf):raise OSError('Cannot establish opened EML identity')
        opened=buf.value
        if opened.startswith('\\\\?\\'):opened=opened[4:]
        if os.path.normcase(opened)!=os.path.normcase(os.path.abspath(path)) or not Path(opened).is_relative_to(root):
            raise PermissionError('Opened EML escaped its approved workspace path')
        before=os.fstat(stream.fileno())
        if before.st_size>MAX_BYTES:raise ValueError('EML exceeds 1 MiB')
        data=stream.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES or fingerprint(os.fstat(stream.fileno()))!=fingerprint(before):
            raise ValueError('EML changed during read')
    if cancelled.is_set() or fingerprint(path.stat())!=fingerprint(before):
        raise ValueError('EML cancelled or replaced')
    return data,{'path':str(path),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}


class _HTMLText(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.hidden+=1
        elif tag in ('br','p','div','li'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)


def decode(data,item,snapshot):
    message=BytesParser(policy=policy.default).parsebytes(data)
    # No attachments, message/rfc822 recursion, remote images or URLs are opened.
    candidates=[]
    pending=[message];count=0
    while pending:
        part=pending.pop();count+=1
        if count>64:raise ValueError('EML MIME structure exceeds budget')
        if part.get_content_disposition()=='attachment' or part.get_content_type()=='message/rfc822':continue
        if part.is_multipart():pending.extend(reversed(part.get_payload()))
        elif part.get_content_type() in ('text/plain','text/html'):candidates.append(part)
    if not candidates:raise ValueError('EML has no supported text body')
    part=next((p for p in candidates if p.get_content_type()=='text/plain'),candidates[0])
    body=part.get_content()
    if not isinstance(body,str):raise ValueError('EML body is not text')
    if part.get_content_type()=='text/html':
        html=_HTMLText();html.feed(body);body=''.join(html.parts)
    return {'id':str(message.get('Message-ID') or snapshot['sha256'])[:256],
            'account_id':item['account_id'],'direction':item['direction'],
            'folder':'sent' if item['direction']=='outbound' else 'inbox',
            'from':str(message.get('From') or ''),'to':str(message.get('To') or ''),
            'subject':str(message.get('Subject') or ''),'date':str(message.get('Date') or ''),
            'in_reply_to':str(message.get('In-Reply-To') or ''),
            'references':str(message.get('References') or '').split()[:32],
            'body':body,'source_ref':'eml:'+snapshot['sha256']}


class CorrespondenceTool:
    name='correspondence_analyze'
    version='1.0.0'
    description='Read explicitly approved workspace EML snapshots and return attributed threads/review drafts; never sends.'

    def verify_preconditions(self,inputs):
        try:validate(inputs);return True,'Bounded local EML selection'
        except (ValueError,TypeError):return False,'Invalid local EML selection'

    def execute(self,inputs):
        from .tools import ToolResult
        return ToolResult(False,error='EML acquisition requires the executor workspace')

    def execute_cancellable(self,inputs,workspace_root,cancelled):
        from .tools import ToolResult
        try:
            validate(inputs);messages=[];snapshots=[]
            for item in inputs['files']:
                data,snapshot=read_snapshot(item['path'],workspace_root,cancelled)
                snapshots.append(snapshot);messages.append(decode(data,item,snapshot))
            result=analyze(messages,reply_brief=inputs.get('reply_brief'))
            result.update(acquisition='approved_local_eml_snapshots',source_files=snapshots)
            return ToolResult(True,output=result,evidence={'workspace':str(workspace_root),'source_files':snapshots,
                'verification':'opened_handle_identity_and_stable_eml_sha256','send_attempted':False})
        except (ValueError,OSError,TypeError,RecursionError) as exc:
            return ToolResult(False,error=type(exc).__name__+': local EML acquisition unavailable')

    def verify_postconditions(self,inputs,result):
        if not result.success:return False,'EML acquisition failed'
        try:
            files=result.evidence['source_files']
            if len(files)!=len(inputs['files']):return False,'EML receipt count mismatch'
            for item,expected in zip(inputs['files'],files):
                _,current=read_snapshot(item['path'],result.evidence['workspace'],threading.Event())
                if current!=expected:return False,'EML source changed after analysis'
            return True,'Independent stable EML readback; no sending effect'
        except (ValueError,OSError,KeyError):return False,'EML source readback unavailable'
