"""Approved snapshot acquisition through ActionExecutor into the existing Nexus store."""
import hashlib
import json
from pathlib import Path
import threading
import time
import uuid

from .file_inspection import read_workspace_snapshot


def validate(inputs):
    if not isinstance(inputs, dict) or set(inputs)-{'source_path','label'}:
        raise ValueError('Invalid Time Machine snapshot inputs')
    path=inputs.get('source_path'); label=inputs.get('label','manual')
    if not isinstance(path,str) or len(path)>240 or not Path(path).is_absolute():
        raise ValueError('Select an absolute source file in the managed workspace')
    if Path(path).suffix.casefold() in ('.db','.sqlite','.sqlite3'):
        raise ValueError('Live databases must use a coordinated SQLite backup')
    if not isinstance(label,str) or not 1<=len(label)<=160:
        raise ValueError('Snapshot label must contain 1-160 characters')


class TimeMachineSnapshotTool:
    name='time_machine_snapshot'; version='1.0.0'
    description='Create a protected snapshot of a stable workspace file in the existing Nexus Time Machine store.'

    def verify_preconditions(self,inputs):
        try:validate(inputs);return True,'Bounded workspace source and snapshot label'
        except (ValueError,TypeError):return False,'Invalid snapshot source'

    def execute(self,inputs):
        from .tools import ToolResult
        return ToolResult(False,error='Time Machine snapshot requires the shared ActionExecutor journal')

    def execute_cancellable(self,inputs,workspace,cancelled):
        return self.execute(inputs)

    def execute_admitted(self,inputs,workspace,cancelled,executor,operation_id):
        from .tools import ToolResult,artifact_path_error
        try:
            validate(inputs)
            if artifact_path_error(str(workspace)) or artifact_path_error(inputs['source_path']):
                raise ValueError('Snapshot source traverses a reparse point or reserved namespace')
            raw,source=read_workspace_snapshot(inputs['source_path'],workspace,cancelled,max_bytes=32*1024*1024)
            if cancelled.is_set():raise ValueError('Snapshot cancelled before persistence')
            sid='tm-'+uuid.uuid4().hex[:12]; now=time.time(); digest=hashlib.sha256(raw).hexdigest()
            with executor.lock, executor.db:
                exists=executor.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nexus_time_machine'").fetchone()
                if not exists:raise RuntimeError('Shared Nexus Time Machine schema unavailable')
                executor.db.execute('INSERT INTO nexus_time_machine(snapshot_id,target_path,content_sha256,content_blob,label,created_at) VALUES(?,?,?,?,?,?)',
                    (sid,source['path'],digest,raw,inputs.get('label','manual'),now))
                stored=executor.db.execute('SELECT content_sha256,length(content_blob),label,target_path FROM nexus_time_machine WHERE snapshot_id=?',(sid,)).fetchone()
            if not stored or tuple(stored)!=(digest,len(raw),inputs.get('label','manual'),source['path']):
                return ToolResult(False,error='Snapshot storage readback did not match the approved source',evidence={'effect_uncertain':True})
            return ToolResult(True,output={'snapshot_id':sid,'target_path':source['path'],'content_sha256':digest,
                'label':inputs.get('label','manual'),'created_at':now,'source_fingerprint':source},
                evidence={'source_fingerprint':source,'snapshot_id':sid,'content_sha256':digest,
                    'bytes':len(raw),'operation_id':operation_id,'storage':'shared_nexus_time_machine',
                    'verification':'atomic_shared_db_receipt_readback'})
        except (ValueError,OSError,TypeError,RuntimeError) as exc:
            return ToolResult(False,error=type(exc).__name__+': approved snapshot unavailable')

    def verify_admitted(self,inputs,result,executor,operation_id):
        if not result.success:return False,'Snapshot did not complete'
        try:
            sid=result.evidence['snapshot_id'];sha=result.evidence['content_sha256'];source=result.evidence['source_fingerprint']
            with executor.lock:
                row=executor.db.execute('SELECT target_path,content_sha256,content_blob,label FROM nexus_time_machine WHERE snapshot_id=?',(sid,)).fetchone()
            if not row or row[0]!=source['path'] or row[1]!=sha or row[3]!=inputs.get('label','manual'):
                return False,'Time Machine row identity mismatch'
            blob=bytes(row[2])
            return hashlib.sha256(blob).hexdigest()==sha and len(blob)==source['bytes'], 'Shared Time Machine blob hash and length readback'
        except (KeyError,TypeError,ValueError,OSError):return False,'Time Machine readback unavailable'

    def verify_postconditions(self,inputs,result):
        return False,'Snapshot must be verified against the shared ActionExecutor database'
