"""Scoped official app-server transport for user-selected external project tools.

The parent provider retains durable admission, account/memory fences and approvals.
This worker owns only its stdio client; it never creates another Axx executor.
"""
import json
import queue
import time
from .antigravity_transport import ACP


def run(target,message,cancel,deadline,emit,request_permission,disabled_mcp,disabled_plugins):
    from .provider import select_codex, REQUESTED_DISABLED_FEATURES, _runtime_environment
    # Same version admission as the main provider: an unverified runtime never runs project tools.
    executable,_version=select_codex()
    args=[str(executable),'app-server','--listen','stdio://','-c','model_provider="openai"',
          '-c','forced_login_method="chatgpt"','-c','web_search="disabled"',
          '-c','mcp_servers={}','-c','plugins={}']
    # This isolated project worker needs native project tools; inference-only
    # Axx threads keep their existing process-level feature restrictions.
    for feature in REQUESTED_DISABLED_FEATURES:
        args+=['-c','features.'+feature+'='+('true' if feature in {'shell_tool','unified_exec','code_mode_host'} else 'false')]
    response='';completed=False;failed=None;turn_id=None;items={};buffer=[]

    def notice(event):
        nonlocal response,completed,failed
        params=event.get('params') or {}
        if params.get('threadId')!=target['session_id']:return
        if turn_id is None:
            if len(buffer)<128:buffer.append(event)
            return
        incoming=params.get('turnId') or (params.get('turn') or {}).get('id')
        if incoming and incoming!=turn_id:return
        method=event.get('method')
        if method in {'item/started','item/completed'}:
            item=params.get('item') or {}
            if item.get('type') in {'commandExecution','fileChange'} and isinstance(item.get('id'),str):
                detail={key:item[key] for key in ('id','type','command','cwd','changes','status') if key in item}
                if len(items)<128 and len(json.dumps(detail))<=64000:items[item['id']]=detail
        elif method=='item/agentMessage/delta':
            delta=str(params.get('delta',''))
            if len(response)+len(delta)>512*1024:raise RuntimeError('Respuesta de Codex demasiado grande.')
            response+=delta;emit(delta)
        elif method=='turn/completed':
            completed=True
            if params.get('turn',{}).get('status')!='completed':failed='Codex no confirmó la terminación del trabajo. Revisa sus efectos antes de repetir.'

    def permission(event):
        method=event.get('method');params=event.get('params') or {}
        if params.get('threadId')!=target['session_id'] or params.get('turnId')!=turn_id:
            return {'error':{'code':-32000,'message':'Unverified project turn'}}
        if method in {'item/commandExecution/requestApproval','item/fileChange/requestApproval'}:
            item=items.get(params.get('itemId')) or {}
            reviewable=bool(params.get('command') or item.get('command')) if 'commandExecution' in method else bool(item.get('changes'))
            preview={'request':params,'tool':item}
            allowed=bool(reviewable and len(json.dumps(preview))<=8000 and request_permission('Codex project tool',preview))
            return {'result':{'decision':'accept' if allowed else 'decline'}}
        if method=='item/permissions/requestApproval':return {'result':{'permissions':{},'scope':'turn'}}
        if method=='mcpServer/elicitation/request':return {'result':{'action':'decline','content':None}}
        return {'error':{'code':-32601,'message':'Unsupported project request'}}

    client=ACP(cwd=target['cwd'],cancel=cancel,deadline=deadline,_command=args,_request_handler=permission,
               _environment=_runtime_environment(),_label='Codex')
    try:
        client.rpc('initialize',{'clientInfo':{'name':'axx_project','title':'Axx project review','version':'1'},'capabilities':{'experimentalApi':True}})
        client.write({'method':'initialized'})
        try:
            resumed=client.rpc('thread/resume',{'threadId':target['session_id'],
                'config':{'mcp_servers':disabled_mcp,'plugins':disabled_plugins}})
        except RuntimeError as exc:
            if 'active writer' in str(exc):raise RuntimeError('Otra instancia conserva esta conversación de Codex. Libera esa conversación o elige otra; no se ha enviado el trabajo.') from exc
            raise
        if resumed.get('thread',{}).get('id')!=target['session_id']:raise RuntimeError('Codex devolvió otra conversación; no se envió el trabajo.')
        if resumed.get('modelProvider')!='openai' or resumed.get('model')!=target.get('expected_model'):
            raise RuntimeError('Codex no confirmó el modelo y proveedor elegidos; no se envió el trabajo.')
        started=client.rpc('turn/start',{'threadId':target['session_id'],'cwd':target['cwd'],
            'input':[{'type':'text','text':message}],'approvalPolicy':'on-request','approvalsReviewer':'user',
            'model':target['expected_model'],'serviceTier':'default',
            'sandboxPolicy':{'type':'readOnly','networkAccess':False}},notice)
        turn_id=(started.get('turn') or {}).get('id')
        if not turn_id:raise RuntimeError('Codex no confirmó el turno; no se repetirá el trabajo.')
        for event in buffer:notice(event)
        buffer.clear()
        while not completed and time.monotonic()<deadline and not cancel.is_set():
            try:event=client.messages.get(timeout=.1)
            except queue.Empty:continue
            if event is None:raise RuntimeError('Codex cerró el transporte antes de confirmar el resultado.')
            if event.get('method') and 'id' in event:client.write({'id':event['id'],**permission(event)})
            else:notice(event)
        if cancel.is_set():raise RuntimeError('Trabajo detenido; no se repetirá automáticamente.')
        if not completed:raise TimeoutError('El trabajo agotó su plazo; comprueba sus efectos antes de reenviar.')
        if failed:raise RuntimeError(failed)
        return response or 'Codex confirmó el final del turno. Revisa los resultados del proyecto.'
    finally:client.close()
