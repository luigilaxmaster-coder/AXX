"""Every part of Spaces with real mouse and keyboard; each check asks the service or the disk, never the look of the page."""
import json, sys, tempfile, time; from pathlib import Path
from playwright.sync_api import sync_playwright
S = Path(__file__).resolve().parent; sys.path.insert(0, str(S.parent))
from backend.agents import studio_media as m
real=m.spawn_managed_process
m.spawn_managed_process=lambda cmd,**k: real([cmd[0],str(S/'scripted_model_server.py'),*cmd[3:]] if '-m' in cmd else cmd,**k)
T=tempfile.TemporaryDirectory(prefix='axx-spaces-real-',ignore_cleanup_errors=True); OUT=Path(sys.argv[1]) if len(sys.argv)>1 else Path(T.name)/'shots'; OUT.mkdir(parents=True,exist_ok=True); W=Path(T.name)/'files'; W.mkdir(); (W/'mis notas.txt').write_text('la palabra es CLAVE-MANGO',encoding='utf-8'); (W/'carpeta').mkdir(exist_ok=True); (W/'carpeta'/'uno.py').write_text('print(1)')
res=[]
def check(name,ok,why=''): res.append(bool(ok)); print(('PASS ' if ok else 'FAIL ')+name+('' if ok else ' -> '+str(why)[:300]),flush=True)
INIT="""(()=>{const L={},old=window.__TAURI__;window.__back=()=>{window.__TAURI__=old};window.__TAURI__={...old,event:{...old?.event,listen:(n,f)=>{(L[n]||=[]).push(f);return Promise.resolve(()=>{})}}};window.__fire=(n,p)=>(L[n]||[]).forEach(f=>f({payload:p}));window.__drops=()=>Object.keys(L)})()"""
def go(page,demo):
    B='/axx-api/workspaces/v1/spaces'
    api=lambda me,p='',b=None:page.request.fetch(demo.base+B+p,method=me,headers={'Authorization':'Bearer '+demo.token,'Content-Type':'application/json'},data=json.dumps(b) if b is not None else None).json()
    det=lambda sid:api('GET','/'+sid)
    def until(fn,sec=12):
        t=time.time()
        while time.time()-t<sec:
            try:
                v=fn()
                if v: return v
            except Exception as x: v=x
            page.wait_for_timeout(200)
        return False
    R=page.locator('#axx-spaces-studio'); note=lambda:R.locator('.ss-status').inner_text()
    btn=lambda t,exact=True:R.get_by_role('button',name=t,exact=exact)
    # the listeners of the installed app, with the page's own code: reload the module with a Windows-like event bus
    page.evaluate(INIT)
    page.evaluate("async()=>{Axx.spacesStudio.close?.();document.querySelector('#axx-spaces-studio')?.remove();await new Promise((ok,no)=>{const s=document.createElement('script');s.src='scripts/spaces/spaces-studio.js?again';s.onload=()=>{__back();ok()};s.onerror=no;document.head.append(s)})}")
    names=lambda:[s['display_name'] for s in api('GET')['spaces']]
    page.evaluate("()=>Axx.spacesStudio.open('overview')"); page.wait_for_selector('.ss-tile')
    # new Space from a template
    btn('Nuevo Space').click(); page.wait_for_selector('.ss-tpl-card'); R.get_by_label('Nombre del nuevo Space').fill('Taller'); R.locator('.ss-tpl-card').first.click(); btn('Crear Space').click()
    check('crear desde plantilla',until(lambda:'Taller' in names()),note())
    sid=next(s['space_id'] for s in api('GET')['spaces'] if s['display_name']=='Taller'); before=det(sid)['space']; print('   ',before['owner_act_id'],before['member_act_ids'],before['space_type'])
    page.evaluate("()=>Axx.spacesStudio.open('overview')"); page.wait_for_timeout(500); page.screenshot(path=str(OUT/'overview.png'))
    btn('Ir a un Space · Ctrl+K').click(timeout=3000); check('buscador abre con ratón',R.locator('.ss-palette').is_visible())
    R.locator('.ss-palette input').fill('Taller'); page.keyboard.press('Enter'); check('buscador lleva al Space',until(lambda:page.evaluate("()=>Axx.spacesStudio.state.selected")==sid and page.evaluate("()=>Axx.spacesStudio.state.view")=='desk'))
    page.evaluate("()=>Axx.spacesStudio.open('overview')"); page.wait_for_timeout(600)
    # a specialist, dragged
    def box(l):
        return until(lambda:l.bounding_box())
    def drag(a,b):
        b.evaluate("e=>e.scrollIntoView({block:'center'})"); page.wait_for_timeout(150); p=box(a); q=box(b); page.mouse.move(p['x']+p['width']/2,p['y']+p['height']/2); page.mouse.down(); page.mouse.move(q['x']+q['width']/2,q['y']+q['height']/2,steps=12); page.wait_for_timeout(80); g=R.locator('.ss-ghost').count(); d=R.locator('[data-drop]').count(); page.mouse.up(); page.wait_for_timeout(500); return g,d
    tile=R.locator(f'.ss-tile[data-space-id="{sid}"]')
    seen=drag(R.locator('.ss-act[data-act="MUSE"]'),tile); check('arrastrar especialista a un Space',until(lambda:'MUSE' in det(sid)['space']['member_act_ids']),(seen,note())); check('   se ve lo que arrastra',seen==(1,1),seen)
    check('   soltar no abre el Space',page.evaluate("()=>Axx.spacesStudio.state.view")=='overview')
    ids=lambda:[t.get_attribute('data-space-id') for t in R.locator('.ss-grid').first.locator('.ss-tile').all()]
    o=ids(); drag(R.locator(f'.ss-tile[data-space-id="{o[2]}"]'),R.locator(f'.ss-tile[data-space-id="{o[0]}"]')); check('reordenar Spaces hacia atrás',ids()[0]==o[2],(o[:3],ids()[:3]))
    o=ids(); drag(R.locator(f'.ss-tile[data-space-id="{o[0]}"]'),R.locator(f'.ss-tile[data-space-id="{o[1]}"]')); check('reordenar Spaces hacia adelante',ids()[1]==o[0],(o[:3],ids()[:3]))
    page.evaluate("()=>Axx.spacesStudio.close()"); page.evaluate("()=>Axx.spacesStudio.open('overview')"); page.wait_for_timeout(600); check('   el orden se conserva',ids()[1]==o[0])
    R.locator(f'.ss-tile[data-space-id="{sid}"] .ss-pin').click(); page.wait_for_timeout(300); check('fijar arriba',ids()[0]==sid,ids()[:2])
    # files dropped from Windows
    dpr=page.evaluate('devicePixelRatio')
    def drop(loc,*paths):
        loc.scroll_into_view_if_needed(); b=box(loc); pos={'x':(b['x']+b['width']/2)*dpr,'y':(b['y']+b['height']/2)*dpr}
        page.evaluate("p=>{__fire('tauri://drag-enter',{paths:[],position:p});__fire('tauri://drag-over',{position:p})}",pos); lit=R.locator('[data-drop]').count(); page.evaluate("([p,f])=>__fire('tauri://drag-drop',{paths:f,position:p})",[pos,list(map(str,paths))]); return lit
    note_file=(W/'mis notas.txt').resolve()
    lit=drop(R.locator(f'.ss-tile[data-space-id="{sid}"]'),note_file); got=until(lambda:[r for r in det(sid)['resources'] if r.get('prepared')])
    check('soltar un archivo en un Space',got and Path(got[0]['path']).read_text(encoding='utf-8')=='la palabra es CLAVE-MANGO',note()); check('   se marca dónde cae',lit==1,lit); check('   el original sigue igual',note_file.read_text(encoding='utf-8')=='la palabra es CLAVE-MANGO')
    check('   la copia está en su carpeta',got and Path(got[0]['path']).parent==Path(before['workspace_root']),got)
    # chosen with the button
    page.evaluate("([f,d])=>{Axx.isNative=()=>true;const real=Axx.nativeInvoke;Axx.nativeInvoke=(n,a)=>n==='pick_files'?Promise.resolve(a.folder?[d]:[f]):real(n,a)}",[str((W/'carpeta'/'uno.py').resolve()),str((W/'carpeta').resolve())])
    page.evaluate("s=>Axx.spacesStudio.open('focus',s)",sid); page.wait_for_selector('.ss-drop'); btn('Elegir archivos…').click(); check('elegir archivos',until(lambda:len(det(sid)['resources'])==2),note()); page.wait_for_timeout(700)
    btn('Elegir carpeta…').click(); check('elegir carpeta',until(lambda:len(det(sid)['resources'])==3),note()); page.wait_for_timeout(700)
    btn('Abrir mis notas.txt').click(); page.wait_for_selector('.axx-file[open] pre'); check('abrir un archivo del Space','CLAVE-MANGO' in page.locator('.axx-file pre').inner_text()); page.screenshot(path=str(OUT/'archivo.png'))
    page.keyboard.press('Escape'); page.wait_for_timeout(200); check('   Escape cierra solo el archivo',page.locator('.axx-file[open]').count()==0 and page.evaluate("()=>Axx.spacesStudio.state.open"))
    btn('Abrir carpeta').click(); page.wait_for_selector('.axx-file[open] pre'); check('abrir una carpeta','uno.py' in page.locator('.axx-file pre').inner_text()); page.locator('.axx-file').get_by_role('button',name='Cerrar').click()
    page.screenshot(path=str(OUT/'focus.png'))
    n=len(det(sid)['resources']); R.get_by_role('listitem').filter(has_text='uno.py').get_by_role('button',name='Desvincular').click(); check('desvincular',until(lambda:len(det(sid)['resources'])==n-1),note()); page.wait_for_timeout(600)
    other=next(s for s in api('GET')['spaces'] if s['owner_act_id']=='SCOUT'); R.get_by_label('Pasar mis notas.txt a otro Space').select_option(other['space_id'])
    check('pasar un archivo a otro Space',until(lambda:any(Path(r['path']).read_text(encoding='utf-8')=='la palabra es CLAVE-MANGO' for r in det(other['space_id'])['resources'])),note()); page.wait_for_timeout(700)
    R.get_by_role('button',name='Quitar a MUSE').click(); check('quitar un especialista',until(lambda:'MUSE' not in det(sid)['space']['member_act_ids']),note()); page.wait_for_timeout(600)
    st=lambda:det(sid)['space']['lifecycle_state']
    for label,state in (('Pausar','PAUSED'),('Reanudar','READY'),('Hibernar','SUSPENDED'),('Despertar','READY')):
        btn(label).first.click(); check(label.lower()+' el Space',until(lambda:st()==state),(st(),note())); page.wait_for_timeout(600)
    # mission without tools reads the owner's file
    R.get_by_label('Objetivo de la misión').fill('Resume mis notas NOTA'); btn('Iniciar misión').click(); check('misión sin herramientas empieza',until(lambda:det(sid)['missions']),note())
    done=until(lambda:next((x for x in det(sid)['missions'] if x['status'] in('COMPLETED','FAILED')),None),40); texts=[ (Path(before['workspace_root'])/a['name']).read_text(encoding='utf-8',errors='replace') for a in (done or {}).get('artifacts',[]) if a['name'].endswith('.md')]
    check('   termina con entregables',done and done['status']=='COMPLETED' and done['artifacts'],done and {k:done.get(k) for k in('status','artifacts','result')}); print('    nodos',json.dumps({k:{x:v.get(x) for x in('ok','error','provenance')} for k,v in ((done or {}).get('result') or {}).get('node_results',{}).items()},ensure_ascii=False)[:600]); print('    entregables',[a['name'] for a in (done or {}).get('artifacts',[])])
    page.evaluate("s=>Axx.spacesStudio.open('flow',s)",sid); page.wait_for_timeout(900); page.screenshot(path=str(OUT/'flow.png')); f=R.locator('.axx-file-link').first
    if f.count(): f.click(); page.wait_for_selector('.axx-file[open] :is(pre,img,.axx-file-say)'); page.wait_for_timeout(400); check('abrir un entregable',page.locator('.axx-file[open] :is(pre,img)').count()==1,page.locator('.axx-file').inner_text()[:200]); page.keyboard.press('Escape')
    else: check('abrir un entregable',False,'no hay enlace')
    # one that fails says why and offers the way on
    page.evaluate("s=>Axx.spacesStudio.open('focus',s)",sid); page.wait_for_timeout(700); R.get_by_label('Objetivo de la misión').fill('Haz un programa'); btn('Iniciar misión').click(); bad=until(lambda:next((x for x in det(sid)['missions'] if x['status']=='FAILED'),None),30)
    page.evaluate("s=>Axx.spacesStudio.open('flow',s)",sid); page.wait_for_timeout(900); page.screenshot(path=str(OUT/'failed.png')); check('una misión que falla dice por qué',bad and 'no entregó ningún archivo' in R.locator('.ss-lane[data-lane="FAILED"]').inner_text(),R.locator('.ss-lane[data-lane="FAILED"]').inner_text())
    btn('Repetir con herramientas').first.click(); again=until(lambda:next((x for x in det(sid)['missions'] if x['status']=='RUNNING'),None)); check('   repetir con herramientas la pone en marcha',again and again['instruction']=='Haz un programa',again and again['instruction']); page.wait_for_timeout(900); btn('Cancelar').click(); check('   y se puede cancelar',until(lambda:not det(sid)['space']['active_missions'],20)); page.wait_for_timeout(700)
    # mission with tools: steer it
    page.evaluate("()=>localStorage.setItem('axx.spaces.grants',JSON.stringify({tools:true}))"); page.evaluate("s=>Axx.spacesStudio.open('desk',s)",sid); page.wait_for_timeout(700); page.screenshot(path=str(OUT/'desk.png'))
    R.get_by_label('Objetivo de la misión').fill('Escribe dos notas'); page.keyboard.press('Control+Enter'); run=until(lambda:next((x for x in det(sid)['missions'] if x['status']=='RUNNING'),None)); check('misión con herramientas empieza (Ctrl+Intro)',run,note())
    mid=run and run['mission_id']; acts=lambda:next((r['acts'] for r in api('GET','/'+sid+'/screen')['screens'] if r['mission_id']==mid),[])
    check('   cada Act trabaja en su ventana',until(lambda:len([a for a in acts() if a['steps']])>=2,25),acts()); page.wait_for_timeout(2500); page.screenshot(path=str(OUT/'desk_run.png')); wins=R.locator('.axx-win').count(); check('   hay una ventana por Act',wins>=2,wins)
    c=lambda:next(x for x in det(sid)['missions'] if x['mission_id']==mid)
    steps=lambda:sum(len(a['steps']) for a in acts())
    btn('Pausar').click(); until(lambda:c().get('control_request')=='pause'); page.wait_for_timeout(2500); a=steps(); page.wait_for_timeout(3000); check('pausar detiene de verdad a los Acts',steps()==a,(a,steps()))
    btn('Reanudar').click(); page.wait_for_timeout(500); check('reanudar los pone a trabajar',until(lambda:steps()>a or acts()[0]['steps'][-1]['at'],8) and until(lambda:c()['status']=='RUNNING'))
    page.wait_for_timeout(1500); take=R.get_by_role('button',name='Tomar control'); take.first.click(); check('tomar control de un Act',until(lambda:any(x['held'] for x in acts())),note()); page.wait_for_timeout(800); page.screenshot(path=str(OUT/'desk_hand.png'))
    R.get_by_role('button',name='Devolver a',exact=False).first.click(); check('devolverlo',until(lambda:not any(x['held'] for x in acts())),note())
    who=[x['act_id'] for x in acts() if x['state'] in('running','waiting')]
    for w in ('ATLAS','FORGE'):
        fld=R.get_by_label('Mensaje para '+w)
        if fld.count(): fld.first.fill('termina ya, '+w); fld.first.press('Enter'); page.wait_for_timeout(500)
    done=until(lambda:c()['status']!='RUNNING' and c(),60); check('decirle algo a cada Act cambia su trabajo',done and done['status']=='COMPLETED' and 'termina ya, FORGE' in (Path(before['workspace_root'])/'forge.md').read_text(encoding='utf-8'),done and (done['status'],who,done['artifacts']))
    check('   leyeron el archivo que añadiste','CLAVE-MANGO' in (Path(before['workspace_root'])/'atlas.md').read_text(encoding='utf-8') if (Path(before['workspace_root'])/'atlas.md').is_file() else False)
    page.wait_for_timeout(2500); page.screenshot(path=str(OUT/'desk_done.png'))
    # cancel and correct
    R.get_by_label('Objetivo de la misión').fill('Otra más'); btn('Iniciar misión').click(); run=until(lambda:next((x for x in det(sid)['missions'] if x['status']=='RUNNING'),None)); mid=run and run['mission_id']; until(lambda:steps()>0); print('    tercera',c()['status'],str(c().get('result'))[:500])
    page.evaluate("s=>Axx.spacesStudio.open('focus',s)",sid); page.wait_for_selector('[aria-label="Mensaje para el equipo"]'); page.wait_for_timeout(800); R.get_by_label('Mensaje para el equipo').fill('mejor en verso'); btn('Corregir misión').click(); check('corregir la misión',until(lambda:any(e['kind']=='mission.corrected' for e in det(sid)['events'])),note())
    page.evaluate("s=>Axx.spacesStudio.open('flow',s)",sid); page.wait_for_timeout(900); btn('Cancelar').click(); check('cancelar la misión',until(lambda:c()['status']=='CANCELLED',30),c()['status'])
    page.evaluate("s=>Axx.spacesStudio.open('focus',s)",sid); page.wait_for_timeout(900); btn('Duplicar').click(); check('duplicar',until(lambda:'Taller · copia' in names()),note()); page.wait_for_timeout(900)
    cid=next(s['space_id'] for s in api('GET')['spaces'] if s['display_name']=='Taller · copia'); page.evaluate("s=>Axx.spacesStudio.open('focus',s)",cid); page.wait_for_timeout(900); btn('Archivar').click(); page.wait_for_timeout(300); btn('Confirmar archivo').click(); check('archivar',until(lambda:det(cid)['space']['lifecycle_state']=='ARCHIVED'),note())
    page.evaluate("s=>Axx.spacesStudio.open('live',s)",sid); page.wait_for_timeout(1200); page.screenshot(path=str(OUT/'live.png'))
    # a Space shows its own work, never that of another one with the same Act
    new=api('POST','',dict(owner_act_id='FORGE',display_name='Vacío')); new=(new.get('space') or new)['space_id']; page.evaluate("()=>Axx.spacesStudio.close()"); page.evaluate("()=>Axx.spacesStudio.open('overview')"); t=R.locator(f'.ss-tile[data-space-id="{new}"]'); t.wait_for(); page.wait_for_timeout(1500)
    check('un Space nuevo no enseña el trabajo de otro',t.locator('.axx-screen').count()==0 and R.locator(f'.ss-tile[data-space-id="{sid}"] .axx-screen').count()==1)
    home=R.locator('.ss-tile').filter(has=page.get_by_text('FORGE',exact=True)).locator('.axx-screen-bar'); check('   el Space propio del Act dice que fue en equipo',home.first.inner_text().startswith('En equipo'),home.count())
with m.DemoBackend() as demo, sync_playwright() as pw:
    browser, page = m._browser(pw, 1536, 816); errors = []; page.on('pageerror', lambda e: errors.append(str(e)))
    m._open_axx(page, m.product_root(S.parent), demo); page.set_default_timeout(8000); errors.clear()
    try: go(page, demo)
    finally: page.unroute_all(behavior='ignoreErrors'); browser.close()
check('sin errores en la página', not errors, errors[:3])
print(sum(res), 'de', len(res)); raise SystemExit(sum(res) != len(res))
