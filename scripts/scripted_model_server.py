"""The real AXX backend with one thing replaced: the model's words come from here, so a mission can be followed step by step."""
import json,re,runpy,sys,time
from backend.agents import mission_engine as e
def say(self,**kw):
    text='\n'.join(str(m['content']) for m in kw['messages']); act=kw['act_id']; ok=lambda c:{'ok':True,'content':c,'provider':'ollama-cloud','model':'guion','finish_reason':'stop'}
    if 'planificas el trabajo real' in text or 'director de planificaci' in text:
        return ok(json.dumps({'team_name':'Equipo','selected_acts':['ATLAS','FORGE'],'rationale':'x','nodes':[{'task_id':'a','act':'ATLAS','goal':'Escribe el plan','depends_on':[],'deliverable':'plan.md'},{'task_id':'b','act':'FORGE','goal':'Escribe la nota'+(' NOTA' if 'NOTA' in text else ''),'depends_on':[],'deliverable':'nota.md'}]}))
    if 'Responde SIEMPRE con un único objeto JSON {"tool"' not in text:
        if act=='FORGE' and 'NOTA' in text: return ok('=== nota.md ===\nnota de FORGE')
        return ok('Resumen. '+' '.join(re.findall(r'CLAVE-\w+',text)))
    time.sleep(2.5 if 'Otra más' in text else .7); last=str(kw['messages'][-1]['content']); told=re.findall(r'El dueño te dice ahora, y manda sobre lo anterior:\n(.+)',text)
    name=act.lower()+'.md'
    if 'Resultado de write_file' in last: return ok(json.dumps({'tool':'finish','files':[name],'summary':'Hecho','verdict':'approved'}))
    if act=='SENTINEL': return ok(json.dumps({'tool':'finish','files':[],'summary':'Bien','verdict':'approved'}))
    if any('termina' in t for t in told): return ok(json.dumps({'tool':'write_file','path':name})+'\n<<<BODY\n'+' | '.join(told)+' '.join(sorted(set(re.findall(r'CLAVE-\w+',text))))+'\nBODY>>>')
    f=re.search(r'[0-9a-f]{32}-[^,\n"]+?\.txt',text)
    if f and 'Resultado de read_file' not in text:
        if act=='FORGE' and 'NOTA' in text: return ok('=== nota.md ===\nnota de FORGE')
        return ok(json.dumps({'tool':'read_file','path':f[0]}))
    return ok(json.dumps({'tool':'list_files'}))
e.AutonomousMissionEngine._route_inference=say; e.AutonomousMissionEngine._route_cloud=say
sys.argv=['backend.server',*sys.argv[1:]]; runpy.run_module('backend.server',run_name='__main__')
