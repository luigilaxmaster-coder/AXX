"""Browser contract checks for the production Spaces portal. Backend responses are fixtures."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.set_content('<main id="portal"></main>')
    page.evaluate("""() => {
      window.calls = [];
      let delegated = false;
      if (!crypto.randomUUID) crypto.randomUUID = () => 'fixture-operation';
      const space = {space_id:'s1', owner_act_id:'FORGE', display_name:'FORGE', lifecycle_state:'READY', revision:1};
      window.Axx = {backendRequest: async (method, path, body) => {
        calls.push({method,path,body});
        if (path.endsWith('/profiles')) return {profiles:[]};
        if (path.endsWith('/resources')) return {space:{...space,revision:2},resource:{resource_id:'r1',preview:{kind:'text',text:'Contenido de prueba'}}};
        if (path.endsWith('/transfers')) return {transfer:{transfer_id:'t1',space_id:'s1',kind:body.kind,state:'RUNNING',progress:{done:0,total:10,reused:0,copied:0}}};
        if (path.includes('/transfers/t1')) return {transfer_id:'t1',space_id:'s1',kind:body?.kind || 'prepare',state:'COMPLETED',progress:{done:10,total:10,reused:4,copied:6},result:{path:'C:/space/copy.txt',prepared:true,resource_id:'r1',sha256:'a'.repeat(64)}};
        if (path.endsWith('/spaces/s1')) return {space:{...space,revision:3}};
        if (path.endsWith('/run')) { delegated = !!body.desktop_goal; return {mission:{mission_id:'m1'}}; }
        if (path.includes('/commands/operations?')) return {operation:{operation_id:'step1',state:'awaiting_approval',
          inputs:{operation:'launch',parameters:{app:'message'}}}};
        if (path.endsWith('/spaces/s3')) return {space:{...space,space_id:'s3'}, missions:delegated ? [{mission_id:'m1',status:'RUNNING',desktop_pending:'step1'}] : []};
        if (path.endsWith('/browser-bind')) return {inputs:{session_id:'s',owner_run_id:'r',fencing_token:1,operation:'start'}};
        if (path.endsWith('/commands/prepare')) return {operation_id:'op'};
        if (path.endsWith('/commands/execute')) return {state:'succeeded'};
        if (path.endsWith('/browser-preview')) return {jpeg_base64:'AA=='};
        if (path.endsWith('/desktop-bind')) return {inputs:{session_id:'s',owner_run_id:'r',fencing_token:1,operation:'start',parameters:{}}};
        if (path.endsWith('/desktop-operation')) return {inputs:{session_id:'s',owner_run_id:'r',fencing_token:1,
          operation:body.operation,parameters:body.parameters}};
        if (path.endsWith('/desktop-preview')) return {png_base64:'AA==',frame_sha256:'a'.repeat(64)};
        if (path.endsWith('/viewer-open')) return {viewer:{session_id:'v1',space_id:'s3',mode:'desktop',state:'active',control:'agent',owner:'notch',viewport:{width:1024,height:768},frame_id:0,control_generation:0,pending_human_actions:0,ack_frame_id:0,dropped_frames:0}};
        if (path.includes('/viewer-frame?')) return {session:{session_id:'v1',space_id:'s3',mode:'desktop',state:'active',control:'agent',owner:'notch',viewport:{width:1024,height:768},frame_id:1,control_generation:0,pending_human_actions:0,ack_frame_id:1,dropped_frames:0},frame:{frame_id:1,timestamp_ms:Date.now(),mime:'image/png',width:1024,height:768,base64:'AA==',frame_sha256:'a'.repeat(64),source:'desktop',session_id:'v1'}};
        if (path.endsWith('/viewer-disconnect')) return {viewer:{session_id:'v1',space_id:'s3',mode:'desktop',state:'disconnected',control:'agent',owner:'notch',viewport:{width:1024,height:768},frame_id:1,control_generation:0,pending_human_actions:0,ack_frame_id:1,dropped_frames:0}};
        if (path.endsWith('/viewer-reconnect')) return {viewer:{session_id:'v1',space_id:'s3',mode:'desktop',state:'active',control:'agent',owner:'notch',viewport:{width:1024,height:768},frame_id:1,control_generation:0,pending_human_actions:0,ack_frame_id:1,dropped_frames:0}};
        if (path.endsWith('/viewer-takeover')) return {viewer:{session_id:'v1',space_id:'s3',mode:'desktop',state:body.engaged?'human':'active',control:body.engaged?'human':'agent',owner:'notch',viewport:{width:1024,height:768},frame_id:1,control_generation:body.engaged?1:1,pending_human_actions:0,ack_frame_id:1,dropped_frames:0,control_token:body.engaged?'tok':'missing'}};
        if (path.endsWith('/viewer-input')) return {session_id:'v1',frame_id:body.frame_id,action:body.action,mapped:{},coordinate_space:'source_native',control_generation:body.control_generation,inputs:{session_id:'s',owner_run_id:'r',fencing_token:1,operation:body.action,parameters:{frame_sha256:'a'.repeat(64)}}};
        if (path.endsWith('/spaces')) return {spaces:[space, {...space,space_id:'s2',space_type:'BROWSER',display_name:'SCOUT'},
          {...space,space_id:'s3',space_type:'DESKTOP',display_name:'Desktop'}]};
        throw Error('Unexpected request');
      }};
    }""")
    page.add_script_tag(path=str(ROOT / '1.AXX/scripts/notch/spaces-portal.js'))
    page.evaluate("""() => Axx.spacesPortal.render(document.querySelector('#portal'), [{name:'file.txt',path:'C:/file.txt'}])""")
    page.get_by_role('button', name='Spaces · Galería').click()
    page.get_by_label('Objetivo de la misión').fill('Revisar archivo')
    assert page.evaluate('calls.every(c => c.method === "GET")')
    page.get_by_role('button', name='Vista previa del recurso').click()
    page.get_by_text('Contenido de prueba').wait_for()
    page.evaluate('calls.length = 0')
    page.get_by_role('button', name='Iniciar misión').click()
    page.get_by_role('status').get_by_text('Misión · m1').wait_for()
    calls = page.evaluate('calls')
    assert [c['path'].split('/')[-1] for c in calls if c['method'] == 'POST'] == ['resources','transfers','run']
    run_call = next(c for c in reversed(calls) if c['path'].endswith('/run'))
    assert run_call['body']['revision'] == 3
    assert 'C:/space/copy.txt' in run_call['body']['instruction']
    page.get_by_label('Espacio y especialista').select_option('s2')
    page.get_by_text('Controles del navegador', exact=True).click()  # folded by default; stays open for the desktop below
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Iniciar navegador').click()
    try:
        page.get_by_alt_text('Vista del navegador aislado').wait_for(timeout=5000)
    except Exception:
        print(page.locator('body').inner_text(), page.evaluate('calls'))
        raise
    calls = page.evaluate('calls')
    assert any(c['path'].endswith('/commands/execute') and c['body']['approved'] is True for c in calls)
    page.get_by_label('Espacio y especialista').select_option('s3')
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Iniciar escritorio').click()
    page.get_by_alt_text('Vista del escritorio de Space').wait_for()
    page.get_by_role('button', name='Tomar control').click()
    page.get_by_role('button', name='Devolver control').wait_for(timeout=5000)
    page.get_by_role('button', name='Devolver control').click()
    page.get_by_role('button', name='Tomar control').wait_for(timeout=5000)
    assert sum(1 for c in page.evaluate('calls') if c['path'].endswith('/viewer-takeover')) >= 2
    page.get_by_label('Tecla del escritorio').select_option('Tab')
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Pulsar tecla').click()
    page.wait_for_function("calls.some(c => c.path.endsWith('/desktop-operation') && c.body.parameters.key === 'Tab')")
    page.get_by_label(' Guardar y compartir la lista de ventanas con el proveedor de la misión').check()
    page.get_by_label('Objetivo de la misión').fill('Revisar ventanas')
    page.get_by_role('button', name='Iniciar misión').click()
    page.get_by_role('status').get_by_text('Misión · m1').wait_for()
    calls = page.evaluate('calls')
    assert any(c.get('body', {}).get('command_id') == 'axx.spaces.desktop.control' for c in calls if c.get('body'))
    assert next(c['body'] for c in reversed(calls) if c['path'].endswith('/run'))['include_desktop_context'] is True
    page.get_by_label(' Delegar control del escritorio al Act y compartir su estado con el proveedor. Cada acción requiere aprobación.').check()
    page.get_by_label('Resultado esperado del escritorio').fill('AXX Space Message')
    page.get_by_label('Objetivo de la misión').fill('Abrir el mensaje')
    page.get_by_role('button', name='Iniciar misión').click()
    page.get_by_role('button', name='Revisar paso del Act').wait_for()
    assert next(c['body'] for c in reversed(page.evaluate('calls')) if c['path'].endswith('/run'))['desktop_goal'] == {'window_title':'AXX Space Message'}
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Revisar paso del Act').click()
    page.wait_for_function("calls.some(c => c.path.endsWith('/commands/execute') && c.body.operation_id === 'step1')")
    # The small Notch panel stays itself after an action, links only real files and opens the Space that was pressed.
    page.evaluate("""() => {
      calls.length = 0; Axx.spacesStudio = {open: (view, id) => { window.opened = [view, id]; }};
      const quick = document.body.appendChild(document.createElement('main')); quick.id = 'quick';
      Axx.spacesPortal.renderQuick(quick, [{name:'enlace', text:'https://example.com'}, {name:'file.txt', path:'C:/file.txt'}], {});
    }""")
    quick = page.locator('#quick')
    quick.get_by_text('Soltar 1 archivo: file.txt').wait_for()
    quick.get_by_role('button', name='→ SCOUT').click()
    quick.get_by_text('Vinculado en SCOUT').wait_for()
    assert [c['body']['path'] for c in page.evaluate('calls') if c['path'].endswith('/resources')] == ['C:/file.txt']
    assert quick.locator('.axx-quick-spaces').count() == 1 and quick.locator('.axx-space-portal').count() == 0
    quick.get_by_role('listitem').filter(has_text='SCOUT').click()
    assert page.evaluate('opened') == ['focus', 's2']
    browser.close()
print('PASS: portal browser contract with fixture backend')
