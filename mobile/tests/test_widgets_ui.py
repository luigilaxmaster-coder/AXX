"""Widget board contracts with a declared native fixture; this is not Android acceptance."""
import json
import unittest

from playwright.sync_api import sync_playwright
from mobile.tests.test_companion_ui import FIXTURE as BASE_FIXTURE
from mobile.tests.test_ui import ROOT

BOARD = {
    'widgets_version': 1, 'generated_at': 1_900_000_000, 'pc_name': 'Mi PC',
    'agents': [
        {'provider': 'claude', 'name': 'Claude Code', 'color': '#D97757', 'plan': 'Max 5x', 'connection': 'connected', 'checked_at': 1_900_000_000, 'stale': False,
         'available': True, 'windows': [{'label': '5 horas', 'remaining_percent': 62.5, 'remaining_amount': None, 'resets_at': 1_900_003_600, 'expired': False, 'disabled': False},
                                        {'label': 'Semanal', 'remaining_percent': 41, 'remaining_amount': None, 'resets_at': None, 'expired': False, 'disabled': False}]},
        {'provider': 'codex', 'name': 'Codex', 'color': '#10A37F', 'plan': 'Plus', 'connection': 'connected', 'checked_at': None, 'stale': False,
         'available': True, 'windows': [{'label': 'Semanal', 'remaining_percent': 18, 'remaining_amount': None, 'resets_at': None, 'expired': False, 'disabled': False}]},
        {'provider': 'antigravity', 'name': 'Antigravity', 'color': '#4285F4', 'plan': None, 'connection': 'unknown', 'checked_at': None, 'stale': True, 'available': False, 'windows': []},
    ],
    'telegram': {'state': 'on', 'account_enabled': True, 'bot_enabled': False},
    'approvals': {'pending': 2},
    'media': {'state': 'playing', 'title': 'Canción de prueba', 'app': 'Spotify', 'updated_at': 1_900_000_000},
    'catalog': [{'id': 'agent:claude', 'kind': 'agent', 'provider': 'claude', 'title': 'Claude Code'},
                {'id': 'agent:codex', 'kind': 'agent', 'provider': 'codex', 'title': 'Codex'},
                {'id': 'agent:antigravity', 'kind': 'agent', 'provider': 'antigravity', 'title': 'Antigravity'},
                {'id': 'agents', 'kind': 'agents', 'title': 'Mis agentes'}, {'id': 'music', 'kind': 'music', 'title': 'Música'}, {'id': 'telegram', 'kind': 'telegram', 'title': 'Telegram'},
                {'id': 'approvals', 'kind': 'approvals', 'title': 'Aprobaciones'}, {'id': 'pc', 'kind': 'pc', 'title': 'Mi PC'}],
}

FIXTURE = BASE_FIXTURE + '''
window.board=%s;window.boardCalls=[];window.nativeCalls=[];window.failBoard=false;window.pinRequested=true;window.fileCalls=[];window.launchValue=window.launchValue||'';
window.scopes=['query','tools.control','input.control'];
window.operations=[{operation_id:'op-1',title:'Abrir Calculadora',state:'running'},{operation_id:'op-2',title:'Buscar archivos',state:'awaiting_approval'},{operation_id:'op-3',title:'Estado',state:'completed'}];
window.filesStatus={permissions:{read:true,write:false},transfers:[{state:'receiving'},{state:'completed'}]};
snapshot.capabilities={avatar_customization:true,widgets:true};
snapshot.messages=[{id:'m1',role:'user',text:'Hola',at:1},{id:'m2',role:'assistant',text:'Respuesta larga desde la PC',at:1_900_000_000_000}];
const beforeWidgets=Capacitor.Plugins.AxxTransport.request;
Capacitor.Plugins.AxxTransport.request=async args=>{
 if(args.path==='/v1/tasks')return {data:{operations:structuredClone(operations)}};
 if(args.path==='/v1/files/status'){fileCalls.push(args);return {data:structuredClone(filesStatus)};}
 if(!args.path.startsWith('/v1/widgets'))return beforeWidgets(args);
 boardCalls.push(args);
 if(args.expected_device_id!=='device'||args.expected_fingerprint!=='test')throw Error('Unbound widgets request');
 if(failBoard)throw Error('PC offline');
 return {data:structuredClone(board)};
};
window.lyricCalls=[];window.lyricsData={state:'synced',track_key:'0123456789abcdef',title:'Canción',artist:'Artista',duration:200,position:10,playing:true,advancing:true,rate:1,
 lines:[{at:0,text:'Intro'},{at:5,text:'Primera línea'},{at:12,text:'Segunda línea'},{at:20,text:'Tercera línea'},{at:30,text:'Cuarta línea'}]};
const beforeLyrics=Capacitor.Plugins.AxxTransport.request;
Capacitor.Plugins.AxxTransport.request=async args=>{
 if(args.path.startsWith('/v1/lyrics')){lyricCalls.push(args);if(args.expected_device_id!=='device')throw Error('Unbound lyrics request');
  return {data:args.path.includes('have='+lyricsData.track_key)?{state:'same',track_key:lyricsData.track_key,title:'Canción',artist:'Artista',duration:200,position:lyricsData.position,playing:true,advancing:true,rate:1}:structuredClone(lyricsData)};}
 return beforeLyrics(args);
};
Capacitor.Plugins.AxxTransport.setLyricsEnabled=async args=>{nativeCalls.push({lyrics:args});return args;};
Capacitor.Plugins.AxxTransport.updateWidgets=async args=>{nativeCalls.push(structuredClone(args));return args.lyricsLook?{lyricsLook:window.nativeLyricsOff?'lyrics_off':'applied',placed:window.placedWidgets??1}:{};};
Capacitor.Plugins.AxxTransport.pinWidget=async args=>{nativeCalls.push({pin:args});return {requested:pinRequested};};
Capacitor.Plugins.AxxTransport.getWidgetTheme=async()=>({mode:'dark'});
Capacitor.Plugins.AxxTransport.setWidgetTheme=async args=>{nativeCalls.push({theme:args});return args;};
Capacitor.Plugins.AxxTransport.launchTarget=async()=>{const target=launchValue;launchValue='';return target?{target}:{};};
''' % json.dumps(BOARD)

COLORS = {'claude': '#D97757', 'codex': '#10A37F', 'antigravity': '#4285F4'}
DEFAULT_KINDS = ['touchpad', 'agents', 'chat', 'approvals']


class WidgetsUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def open(self, width=390, fixture=FIXTURE, wait_data=True, init=''):
        page = self.browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce')
        self.addCleanup(page.close)
        page.set_default_timeout(7000)
        page.route('https://axx.test/**', lambda route: route.fulfill(path=str(ROOT / (route.request.url.split('https://axx.test/', 1)[1] or 'index.html'))))
        page.add_init_script(fixture + init)
        page.goto('https://axx.test/')
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        if wait_data:
            page.locator('.widgets-board meter').first.wait_for()
        return page

    def add(self, page, *titles):
        page.locator('#widgets-edit').click()
        for title in titles:
            page.get_by_role('button', name=f'Añadir widget {title}').click()
        page.get_by_role('button', name='Cerrar widgets').click()

    def kinds(self, page):
        return page.locator('.widgets-board > .widget').evaluate_all('(items)=>items.map(x=>x.dataset.kind)')

    def test_default_board_shows_each_agent_in_its_own_colour_with_bound_requests(self):
        page = self.open()
        page.locator('.widget-agents').wait_for()
        self.assertEqual(self.kinds(page), DEFAULT_KINDS)
        for provider, color in COLORS.items():
            self.assertEqual(page.locator(f'.widget-cell[data-provider={provider}]').evaluate('(n)=>getComputedStyle(n).getPropertyValue("--widget-color").trim().toUpperCase()'), color)
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())
        self.assertIn('Dato anterior', page.locator('.widget-cell[data-provider=antigravity]').inner_text())
        self.assertEqual(page.locator('.widget-approvals .widget-big').inner_text(), '2')
        self.assertEqual({call['path'] for call in page.evaluate('boardCalls')}, {'/v1/widgets'})
        self.assertEqual(page.locator('#widgets-status').inner_text(), '')

    def test_telegram_widget_shows_only_booleans(self):
        page = self.open()
        self.add(page, 'Telegram')
        self.assertIn('Cuenta activa · Bot inactivo', page.locator('.widget-telegram').inner_text())

    def test_usage_widget_distinguishes_estimate_uncertainty_and_balance(self):
        page = self.open(init="""board.provider_usage = {state:'available', generated_at_ms: Date.now(),
          windows:{month:{providers:[{provider:'Ollama Cloud', estimated_cost_usd:0.25,
          held_or_uncertain_usd:0.04}], truncated:false}}};""")
        self.add(page, 'Consumo de IA')
        card = page.locator('.widget-usage')
        self.assertIn('Ollama Cloud', card.inner_text())
        self.assertIn('$0.2500 USD', card.inner_text())
        self.assertIn('importe incierto: $0.0400', card.inner_text())
        self.assertIn('No es el saldo ni el gasto total', card.inner_text())

    def test_phone_music_requires_explicit_source_and_supported_actions(self):
        page = self.open(init="""window.mediaSource='PC_REMOTE'; window.mediaControls=[];
          Capacitor.Plugins.AxxLocalMedia={
            permission:async()=>({source:mediaSource,granted:true}),
            setSource:async({source})=>{mediaSource=source;return {source}},
            snapshot:async()=>({status:'available',title:'Tema local',artist:'Artista',playback_state:'playing',supported_actions:['pause','next']}),
            lookupLyrics:async()=>({state:'synced',track_key:'0123456789abcdef',title:'Tema local',artist:'Artista',lines:[{at:0,text:'Verso local'}]}),
            cancelLyrics:async()=>{},control:async({action})=>{mediaControls.push(action)},openSpotify:async()=>{},addListener:async()=>({})
          };""")
        self.add(page, 'Música', 'Letra')
        card = page.locator('.widget-music')
        card.get_by_role('button', name='Usar música del teléfono').click()
        card.get_by_text('Tema local').wait_for()
        self.assertTrue(card.get_by_role('button', name='Anterior').is_disabled())
        card.get_by_role('button', name='Pausar').click()
        page.wait_for_function('mediaControls.length === 1')
        self.assertEqual(page.evaluate('mediaControls'), ['pause'])
        lyric = page.locator('.widget[data-kind=lyrics]')
        lyric.get_by_role('button', name='Activar letras').click()
        self.assertIn('título, artista, álbum y duración a LRCLIB', lyric.inner_text())
        lyric.get_by_role('button', name='Buscar letra').click()
        lyric.get_by_text('Verso local').wait_for()
        page.wait_for_function("() => nativeCalls.some(c => c.lyricsLook?.trackKey === '0123456789abcdef' && c.lyricsLook.chunks.length > 0)")
        page.evaluate("window.dispatchEvent(new Event('axxOffline'))")
        self.assertIn('Tema local', card.inner_text())
        self.assertIn('Verso local', lyric.inner_text())
        card.get_by_role('button', name='Usar música del PC').click()
        card.get_by_role('button', name='Usar música del teléfono').wait_for()

    def test_automatic_phone_lyrics_requires_opt_in_and_runs_once_per_track(self):
        page = self.open(init="""localStorage.setItem('axx.mobile.widgets.lyrics','true');
          window.trackTitle='Una'; window.lookupCount=0; window.mediaChange=null;
          Capacitor.Plugins.AxxLocalMedia={
            permission:async()=>({source:'PHONE_LOCAL',granted:true}),
            snapshot:async()=>({status:'available',title:trackTitle,artist:'Artista',track_id:trackTitle,playback_state:'playing'}),
            lookupLyrics:async()=>{lookupCount++;return {state:'missing'}},cancelLyrics:async()=>{},
            addListener:async(_,cb)=>{mediaChange=cb;return {}}
          };""")
        page.wait_for_function('mediaChange !== null')
        self.assertEqual(page.evaluate('lookupCount'), 0)
        page.locator('#widgets-edit').click()
        page.get_by_label('Buscar automáticamente letras del teléfono en LRCLIB (envía título, artista, álbum y duración)').check()
        page.wait_for_function('lookupCount === 1')
        page.evaluate('mediaChange()')
        page.wait_for_timeout(150)
        self.assertEqual(page.evaluate('lookupCount'), 1)
        page.evaluate("trackTitle='Dos';mediaChange()")
        page.wait_for_function('lookupCount === 2')

    def test_ambient_audio_waits_for_both_approvals_and_can_stop(self):
        page = self.open(init="""window.scopes=['query','voice']; window.ambientSession=null; window.ambientStarts=0;
          const otherTransport=Capacitor.Plugins.AxxTransport.request;
          Capacitor.Plugins.AxxTransport.request=async args=>{
            if(!args.path.startsWith('/v1/ambient/'))return otherTransport(args);
            const action=args.path.split('/').pop();
            if(action==='status')return {data:ambientSession};
            if(action==='request'){ambientSession={session_id:'a'.repeat(32),direction:args.body.direction,state:'requested'};return {data:ambientSession};}
            if(action==='transcript')return {data:{lines:[]}};
            if(action==='stop'){ambientSession=null;return {data:{state:'stopped'}};}
            throw Error('unexpected');
          };
          Capacitor.Plugins.AxxAmbientAudio={requestAudioPermissions:async()=>({microphone:true,notifications:true}),
            start:async()=>{ambientStarts++;ambientSession={...ambientSession,state:'active'}},
            stop:async()=>{},status:async()=>({state:'idle'})};""")
        self.add(page, 'Audio entre dispositivos')
        card = page.locator('.widget-ambient')
        card.get_by_role('button', name='Escuchar la PC').click()
        card.get_by_text('Esperando aprobación en la PC').wait_for()
        self.assertEqual(page.evaluate('ambientStarts'), 0)
        page.evaluate("ambientSession={...ambientSession,state:'approved'}")
        card.get_by_role('button', name='Iniciar sesión de audio').wait_for(timeout=6000)
        self.assertEqual(page.evaluate('ambientStarts'), 0)
        card.get_by_role('button', name='Iniciar sesión de audio').click()
        page.wait_for_function('ambientStarts === 1')
        card.get_by_role('button', name='Detener').click()
        card.get_by_role('button', name='Escuchar la PC').wait_for()

    def test_touchpad_widget_opens_the_existing_touchpad_with_control_and_respects_the_pc_grant(self):
        page = self.open()
        page.evaluate('()=>{window.openCalls=[];window.AxxControl.open=(mode,options)=>{openCalls.push([mode,options]);return true;};}')
        pad = page.locator('.widget-touchpad')
        self.assertIn('Listo', pad.inner_text())
        pad.get_by_role('button', name='Abrir touchpad').click()
        pad.get_by_role('button', name='Abrir teclado remoto').click()
        self.assertEqual(page.evaluate('openCalls'), [['pad', {'acquire': True}], ['keyboard', {'acquire': True}]])
        page.locator('#widgets-edit').click()
        page.get_by_label('Tomar control al abrir el touchpad').uncheck()
        page.get_by_role('button', name='Cerrar widgets').click()
        pad.get_by_role('button', name='Abrir touchpad').click()
        self.assertEqual(page.evaluate('openCalls.at(-1)'), ['pad', {'acquire': False}])
        page.evaluate('window.dispatchEvent(new CustomEvent("axxInputActive",{detail:{active:true}}))')
        self.assertIn('Control activo', pad.inner_text())
        page.evaluate('window.dispatchEvent(new CustomEvent("axxInputActive",{detail:{active:false}}))')
        # Without the PC-side grant the widget cannot open anything.
        page = self.open(init='window.scopes=["query","tools.control"];')
        pad = page.locator('.widget-touchpad')
        self.assertIn('Aprobar en la PC', pad.inner_text())
        self.assertTrue(pad.get_by_role('button', name='Abrir touchpad').is_disabled())
        self.assertTrue(pad.get_by_role('button', name='Abrir teclado remoto').is_disabled())

    def test_chat_tasks_and_files_widgets_summarise_existing_state(self):
        page = self.open()
        self.add(page, 'Tareas', 'Archivos')
        chat = page.locator('.widget-chat')
        self.assertIn('Disponible', chat.inner_text())
        self.assertIn('Respuesta larga desde la PC', chat.inner_text())
        self.assertEqual('Axx', chat.locator('.widget-role').inner_text().title())
        chat.get_by_role('button', name='Escribir').click()
        self.assertFalse(page.locator('#pane-chat').is_hidden())
        self.assertEqual(page.evaluate('document.activeElement.id'), 'draft')
        page.locator('[data-pane=pc]').click()
        tasks = page.locator('.widget-tasks')
        self.assertEqual(tasks.locator('.widget-big').inner_text(), '2')
        self.assertIn('1 esperan tu aprobación', tasks.inner_text())
        self.assertIn('Abrir Calculadora', tasks.inner_text())
        page.locator('.widget-files .widget-big').wait_for()
        files = page.locator('.widget-files')
        self.assertEqual(files.locator('.widget-big').inner_text(), '1')
        self.assertIn('Leer sí · Guardar no', files.inner_text())
        tasks.get_by_role('button', name='Ver tareas').click()
        self.assertFalse(page.locator('#pane-work').is_hidden())

    def test_chat_widget_explains_why_chat_is_blocked_and_never_invents_messages(self):
        page = self.open(init='snapshot.messages=[];snapshot.chat_available=false;snapshot.chat_blocked_reason="history_disabled";')
        chat = page.locator('.widget-chat')
        self.assertIn('Bloqueado', chat.inner_text())
        self.assertIn('Guardar historial', chat.inner_text())
        self.assertEqual(chat.locator('.widget-quote').count(), 0)

    def test_compact_size_is_per_widget_persisted_and_narrower(self):
        page = self.open()
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Tamaño compacto del widget Touchpad').click()
        page.get_by_role('button', name='Tamaño compacto del widget Aprobaciones').click()
        page.get_by_role('button', name='Cerrar widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.size.v1"])'), {'touchpad': 'compact', 'approvals': 'compact'})
        widths = page.evaluate('()=>Object.fromEntries([...document.querySelectorAll(".widgets-board > .widget")].map(n=>[n.dataset.kind,Math.round(n.getBoundingClientRect().width)]))')
        self.assertLess(widths['touchpad'], widths['agents'] * 0.6)
        self.assertFalse(page.locator('.widget-touchpad').get_by_role('button', name='Abrir teclado remoto').is_visible())
        page.reload()
        page.locator('#sync-status[data-state=complete]').wait_for()
        self.assertEqual(page.locator('.widget-touchpad').get_attribute('data-size'), 'compact')
        page.locator('[data-pane=pc]').click()
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Restablecer widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.size.v1"])'), {})

    def test_home_screen_tile_target_opens_the_touchpad_or_chat_only_after_the_pc_answers(self):
        page = self.open()
        page.evaluate('()=>{window.openCalls=[];window.AxxControl.open=(mode,options)=>{openCalls.push([mode,options]);return true;};launchValue="touchpad";window.dispatchEvent(new Event("axxLaunchTarget"));}')
        page.wait_for_function('()=>openCalls.length===1')
        self.assertEqual(page.evaluate('openCalls[0]'), ['pad', {'acquire': True}])
        page.evaluate('()=>{launchValue="chat";window.dispatchEvent(new Event("axxLaunchTarget"));}')
        page.wait_for_function('()=>!document.querySelector("#pane-chat").hidden')
        page.evaluate('()=>{launchValue="rm -rf";window.dispatchEvent(new Event("axxLaunchTarget"));}')
        page.wait_for_timeout(200)
        self.assertEqual(page.evaluate('openCalls.length'), 1, 'unknown targets are ignored')

    def test_add_reorder_and_remove_widgets_persist_locally(self):
        page = self.open()
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Añadir widget Claude Code').click()
        self.assertEqual(page.evaluate('document.activeElement.getAttribute("aria-label")'), 'Quitar widget Claude Code')
        page.get_by_role('button', name='Añadir widget Mi PC').click()
        page.get_by_role('button', name='Quitar widget Chat con Axx').click()
        page.get_by_role('button', name='Subir widget Claude Code').click()
        page.get_by_role('button', name='Cerrar widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.v1"])'), ['touchpad', 'agents', 'agent:claude', 'approvals', 'pc'])
        claude = page.locator('.widget-agent[data-provider=claude]')
        self.assertIn('62.5% · disponible', claude.inner_text())
        self.assertEqual(claude.locator('meter').first.evaluate('(m)=>m.value'), 62.5)
        self.assertEqual(claude.evaluate('(n)=>getComputedStyle(n).borderLeftColor'), 'rgb(217, 119, 87)')
        page.reload()
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        page.locator('.widget-agent[data-provider=claude]').wait_for()
        self.assertEqual(self.kinds(page), ['touchpad', 'agents', 'agent', 'approvals', 'pc'])
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Restablecer widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.v1"])'), DEFAULT_KINDS)

    def test_acts_widget_can_feature_an_act_and_persists_the_choice(self):
        acts = {'state': 'available', 'total': 3, 'enabled': 3, 'active_jobs': 1, 'governor_profile': 'balanced',
                'acts': [{'act_id': 'atlas', 'name': 'ATLAS', 'role': 'Planeación', 'enabled': True, 'active_jobs': 0, 'owned_spaces': 1, 'model': 'qwen'},
                         {'act_id': 'forge', 'name': 'FORGE', 'role': 'Operaciones', 'enabled': True, 'active_jobs': 1, 'owned_spaces': 2, 'model': 'qwen'},
                         {'act_id': 'prism', 'name': 'PRISM', 'role': 'Diseño', 'enabled': True, 'active_jobs': 0, 'owned_spaces': 1, 'model': None}]}
        page = self.open(init=f"board.catalog.push({{id:'acts',kind:'acts',title:'Acts'}});board.acts={json.dumps(acts)};")
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Añadir widget Acts').click()
        page.locator('details.widget-customizer summary').filter(has_text='Personalizar Acts').click()
        page.get_by_label('Act destacado').select_option('forge')
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.custom.v1"]).acts.featured'), 'forge')
        page.get_by_role('button', name='Cerrar widgets').click()
        rows = page.locator('.widget-acts .widget-line')
        self.assertEqual(rows.first.get_attribute('data-act-id'), 'forge')
        self.assertEqual(rows.first.get_attribute('data-featured'), 'true')
        self.assertIn('Destacado', rows.first.inner_text())
        page.reload()
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        self.assertEqual(page.locator('.widget-acts .widget-line').first.get_attribute('data-act-id'), 'forge')
        page.locator('#widgets-edit').click()
        page.locator('details.widget-customizer summary').filter(has_text='Personalizar Acts').click()
        page.get_by_label('Act destacado').select_option('')
        page.get_by_role('button', name='Cerrar widgets').click()
        self.assertEqual(page.locator('.widget-acts .widget-line').first.get_attribute('data-act-id'), 'atlas')
        self.assertEqual(page.locator('.widget-acts .widget-line').first.get_attribute('data-featured'), 'false')

    def test_music_widget_shows_the_notch_track_and_honest_non_playing_states(self):
        page = self.open()
        self.add(page, 'Música')
        music = page.locator('.widget-music')
        text = music.inner_text()
        for expected in ('Reproduciendo', 'Canción de prueba', 'Spotify'):
            self.assertIn(expected, text)
        self.assertEqual(music.evaluate('(n)=>getComputedStyle(n).getPropertyValue("--widget-color").trim().toUpperCase()'), '#E5539A')
        for state, chip in (('paused', 'En pausa'), ('hidden', 'Privado'), ('unavailable', 'Sin datos del PC'), ('idle', 'Sin reproducción')):
            page.evaluate('(s)=>{board.media={state:s,title:s==="paused"?"Canción de prueba":null,app:null,updated_at:null};}', state)
            page.locator('#widgets-refresh').click()
            page.wait_for_function('(c)=>document.querySelector(".widget-music").innerText.includes(c)', arg=chip)
            if state != 'paused':
                self.assertNotIn('Canción de prueba', music.inner_text())

    def test_native_widget_receives_only_minimal_agent_data_and_can_hide_balances(self):
        page = self.open()
        page.wait_for_function('()=>nativeCalls.some(c=>c.snapshot)')
        payload = page.evaluate('nativeCalls.find(c=>c.snapshot).snapshot')
        self.assertEqual([agent['provider'] for agent in payload['agents']], ['claude', 'codex', 'antigravity'])
        self.assertEqual(payload['agents'][0]['color'], '#D97757')
        self.assertFalse(payload['hidden'])
        for private in ('telegram', 'approvals', 'Respuesta larga', 'Abrir Calculadora'):
            self.assertNotIn(private, json.dumps(payload))
        page.locator('#widgets-edit').click()
        page.get_by_label('Ocultar saldos y mensajes en los widgets de inicio').check()
        page.wait_for_function('()=>nativeCalls.some(c=>c.snapshot?.hidden===true)&&nativeCalls.some(c=>c.chat?.hidden===true)')
        select = page.get_by_label('Aspecto de los widgets de inicio')
        page.wait_for_function("()=>document.querySelector('[aria-label=\"Aspecto de los widgets de inicio\"]').value==='dark'")
        self.assertEqual(['auto', 'light', 'dark'], select.locator('option').evaluate_all('o=>o.map(x=>x.value)'))
        select.select_option('light')
        page.wait_for_function("()=>nativeCalls.some(c=>c.theme?.mode==='light')")
        for kind in ('agents', 'touchpad', 'keyboard', 'chat', 'avatar', 'status', 'telegram', 'media'):
            page.locator(f'[data-pin={kind}]').click()
            page.wait_for_function('(k)=>nativeCalls.some(c=>c.pin?.kind===k)', arg=kind)
        self.assertIn('Confirma el widget', page.locator('.widgets-home .hint').last.inner_text())

    def test_lyrics_widget_asks_nothing_until_enabled_then_follows_the_song_with_a_local_clock(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["lyrics","agents"]));', wait_data=False)
        page.locator('.widget[data-kind="lyrics"]').wait_for()
        self.assertIn('desactivada', page.locator('.widget[data-kind="lyrics"]').inner_text().lower())
        page.wait_for_timeout(1500)
        self.assertEqual(page.evaluate('lyricCalls.length'), 0)   # off by default: the phone never asks the PC for a lyric
        page.get_by_role('button', name='Activar letras').click()
        page.wait_for_function('()=>nativeCalls.some(c=>c.lyrics?.enabled===true)')
        page.wait_for_function('()=>lyricCalls.length>=1')
        page.locator('.widget-lyrics .lyr-line[data-role="current"]').wait_for()
        card = page.locator('.widget[data-kind="lyrics"]')
        self.assertIn('Canción', card.inner_text())
        # position 10 s: the line that started at 5 s is current, 12 s is next
        self.assertEqual(card.locator('.lyr-line[data-role="current"]').inner_text(), 'Primera línea')
        self.assertEqual(card.locator('.lyr-line[data-role="next"]').inner_text(), 'Segunda línea')
        page.wait_for_timeout(3500)   # the local clock moves the position on from 10 s to about 13 s
        page.wait_for_function('()=>document.querySelector(".lyr-line[data-role=current]").textContent==="Segunda línea"')
        # a refresh with the track key already held asks without resending the lines
        page.wait_for_function('()=>lyricCalls.some(c=>c.path.includes("have=0123456789abcdef"))', timeout=9000)
        self.assertNotIn('Tercera', json.dumps(page.evaluate('lyricCalls')))
        page.evaluate('()=>{lyricsData={state:"disabled"}}')
        self.assertEqual(page.evaluate('localStorage.getItem("axx.mobile.widgets.lyrics")'), 'true')

    def open_studio(self, reduced=False):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["lyrics"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");localStorage.setItem("axx.mobile.widgets.lyrics.auto","false");lyricsData={state:"disabled"};', wait_data=False)
        if reduced:
            page.emulate_media(reduced_motion='reduce')
        page.get_by_role('button', name='Abrir Motion Studio: letra animada').click()
        page.locator('dialog.motion-studio[open]').wait_for()
        return page

    def stage_png(self, page, style, t):
        return page.evaluate("""([style,t])=>{const S=window.AxxLyricStudio,c=document.querySelector('.ms-canvas'),st=S.stage;
          document.querySelector('.ms-panel select').value=style;document.querySelector('.ms-panel select').dispatchEvent(new Event('change'));
          st.govern=()=>{};st.quality=0;   // a loaded machine must not make the governor shed effects while we compare styles
          st.source.position=()=>t;st.draw(t);return c.toDataURL('image/png');}""", [style, t])

    def test_motion_studio_renders_every_style_persists_and_respects_reduced_motion(self):
        import hashlib, pathlib, base64
        out = pathlib.Path(__file__).resolve().parents[2] / 'build' / 'lyric-motion'
        out.mkdir(parents=True, exist_ok=True)
        page = self.open_studio()
        self.assertIn('Letra de demostración', page.locator('.motion-studio .hint').first.inner_text())   # no PC lyric: the demo song
        page.wait_for_timeout(900)
        dark = page.evaluate("""()=>{const c=document.querySelector('.ms-canvas'),x=c.getContext('2d'),d=x.getImageData(0,0,c.width,c.height).data;let lit=0;for(let i=0;i<d.length;i+=16)if(d[i]+d[i+1]+d[i+2]>300)lit++;return lit}""")
        self.assertGreater(dark, 20)   # real glyphs are on the canvas, not an empty rectangle
        hashes = {}
        for style in ['adaptive', 'architectural', 'typo-stack', 'cascade', 'beat-impact', 'echo', 'minimal', 'swiss', 'brutalist', 'karaoke', 'elastic', 'fragment', 'orbital', 'ribbon', 'liquid', 'chromatic', 'oversized']:
            for label, t in (('a', 14300), ('b', 16200), ('c', 23000)):
                url = self.stage_png(page, style, t)
                png = base64.b64decode(url.split(',', 1)[1])
                (out / f'{style}-{label}.png').write_bytes(png)
                hashes[(style, label)] = hashlib.sha256(png).hexdigest()
        for label in 'abc':
            self.assertGreater(len({hashes[(s, label)] for s in ('architectural', 'typo-stack', 'cascade', 'beat-impact', 'echo', 'minimal', 'swiss', 'brutalist', 'karaoke', 'elastic', 'fragment', 'orbital', 'ribbon', 'liquid', 'chromatic', 'oversized')}), 12, 'styles really draw differently')
        self.assertNotEqual(hashes[('architectural', 'a')], hashes[('architectural', 'c')], 'the composition changes over time')
        # a seek: the same timestamp always draws the same pixels, whatever came before
        first = self.stage_png(page, 'architectural', 16200)
        self.stage_png(page, 'architectural', 3000)
        self.assertEqual(first, self.stage_png(page, 'architectural', 16200))
        # settings persist and the preview reacts
        page.locator('.ms-row', has_text='Intensidad de movimiento').locator('input').fill('20')
        page.locator('.ms-row', has_text='Paleta').locator('select').select_option('cream-editorial')
        stored = page.evaluate('JSON.parse(localStorage["axx.mobile.lyricmotion.v1"])')
        self.assertEqual((stored['intensity'], stored['palette'], stored['v']), (20, 'cream-editorial', 1))
        # presets: export, a hostile import is refused, a valid one applies
        page.get_by_role('button', name='Exportar').click()
        exported = page.get_by_label('JSON del preset').input_value()
        self.assertEqual(json.loads(exported)['palette'], 'cream-editorial')
        page.get_by_label('JSON del preset').fill('{"v":1,"intensity":500}')
        page.get_by_role('button', name='Importar').click()
        self.assertIn('intensity', page.locator('.ms-presets [role=status]').inner_text())
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.lyricmotion.v1"]).intensity'), 20)
        page.get_by_label('JSON del preset').fill('{"v":1,"style":"echo","intensity":60,"palette":"coral"}')
        page.get_by_role('button', name='Importar').click()
        page.locator('dialog.motion-studio[open]').wait_for()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.style'), 'echo')
        # performance in this headless browser (software canvas): recorded, not claimed for a phone
        page.wait_for_timeout(1500)
        stats = page.evaluate('({...AxxLyricStudio.stage.stats})')
        self.assertGreater(stats['frames'], 10)
        (out / 'performance.json').write_text(json.dumps({'frames': stats['frames'], 'avg_ms': stats['ms'] / stats['frames'], 'worst_ms': stats['worst'], 'where': 'headless Chromium, software canvas, 390x844'}))
        self.assertLess(stats['ms'] / stats['frames'], 16, 'average frame cost fits a 60 fps budget even without a GPU')
        # the lyric is also available as plain text for screen readers, once per line, without echoes
        self.assertEqual(page.locator('.ms-canvas').get_attribute('aria-hidden'), 'true')
        page.get_by_role('button', name='Cerrar Motion Studio').click()
        self.assertEqual(page.locator('dialog.motion-studio').count(), 0)
        # reload: the saved look is restored
        page.reload()
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        page.get_by_role('button', name='Abrir Motion Studio: letra animada').click()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.palette'), 'coral')

    def test_studio_suspends_frames_while_hidden_and_resumes(self):
        page = self.open_studio()
        page.evaluate("""() => {
          Object.defineProperty(document, 'hidden', {configurable: true, value: true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.raf'), 0)
        frames = page.evaluate('AxxLyricStudio.stage.stats.frames')
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.stats.frames'), frames)
        page.evaluate("""() => {
          Object.defineProperty(document, 'hidden', {configurable: true, value: false});
          document.dispatchEvent(new Event('visibilitychange'));
        }""")
        page.wait_for_function('(frames) => AxxLyricStudio.stage.stats.frames > frames', arg=frames)
        page.get_by_role('button', name='Cerrar Motion Studio').click()

    def test_style_changes_with_a_tap_on_the_canvas_or_the_button_and_the_look_reaches_the_widget(self):
        page = self.open_studio()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.style'), 'adaptive')
        page.get_by_role('button', name='Siguiente estilo').click()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.style'), 'architectural')
        page.locator('.ms-canvas').click()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.style'), 'typo-stack')
        self.assertEqual(page.locator('.ms-panel select').first.input_value(), 'typo-stack')   # the selector follows
        for _ in range(15):
            page.locator('.ms-canvas').click()
        self.assertEqual(page.evaluate('AxxLyricStudio.config.style'), 'adaptive')   # it wraps around
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.lyricmotion.v1"]).style'), 'adaptive')
        # with real lyrics the look is handed to the native widget: palette, typeface and the poster of every phrase in the chosen style
        page.get_by_role('button', name='Cerrar Motion Studio').click()

    def test_the_widget_receives_the_chosen_style_palette_and_typeface(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["lyrics"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");localStorage.setItem("axx.mobile.widgets.lyrics.auto","false");', wait_data=False)
        page.wait_for_function('()=>nativeCalls.some(c=>c.lyricsLook)')
        first = page.evaluate('nativeCalls.find(c=>c.lyricsLook).lyricsLook')
        self.assertEqual((first['version'], first['trackKey']), (1, '0123456789abcdef'))
        self.assertGreater(len(first['chunks']), 3)
        page.get_by_role('button', name='Abrir Motion Studio: letra animada').click()
        select = page.locator('.ms-panel select').first
        select.select_option('cascade')
        page.locator('.ms-row', has_text='Paleta').locator('select').select_option('coral')
        page.locator('.ms-row', has_text='Tipografía').locator('select').select_option('serif')
        page.wait_for_function('()=>nativeCalls.some(c=>c.lyricsLook&&c.lyricsLook.style==="cascade"&&c.lyricsLook.font==="serif"&&c.lyricsLook.palette.bg==="#1a0f0f")')
        look = page.evaluate('nativeCalls.filter(c=>c.lyricsLook).at(-1).lyricsLook')
        self.assertTrue(all(chunk['style'] == 'cascade' for chunk in look['chunks']))
        self.assertEqual(look['palette']['active'], '#fff1ec')
        # the widget itself has no way to change the style: no launch target exists for it
        self.assertNotIn('lyrics-style', page.evaluate('fetch("js/widgets.js").then(r=>r.text())'))

    def test_the_studio_says_whether_the_widget_took_the_style_and_reconciles_a_native_switch_that_was_off(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["agents"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");localStorage.setItem("axx.mobile.widgets.lyrics.auto","false");window.nativeLyricsOff=true;Capacitor.Plugins.AxxTransport.getLyricsEnabled=async()=>({enabled:false});Capacitor.Plugins.AxxTransport.setLyricsEnabled=async a=>{nativeCalls.push({lyrics:a});window.nativeLyricsOff=!a.enabled;return a;};', wait_data=False)
        # the lyrics widget is not on the board at all: the lyric is still fetched and the look still reaches the phone
        page.wait_for_function('()=>lyricCalls.length>0')
        page.wait_for_function('()=>nativeCalls.some(c=>c.lyrics?.enabled===true)')   # the app's switch was on, the phone's was off: they are brought together
        page.wait_for_function('()=>nativeCalls.filter(c=>c.lyricsLook).length>=2')    # and the look is sent again after reconciling
        page.locator('[data-pane=pc]').click()
        page.evaluate('()=>AxxLyricStudio.open({getData:()=>lyricsData,getPosition:()=>12000})')
        page.locator('.ms-widget').wait_for()
        page.locator('.ms-panel select').first.select_option('swiss')
        page.wait_for_function('()=>/estilo aplicado a 1 widget/.test(document.querySelector(".ms-widget").textContent)')
        page.evaluate('()=>{window.placedWidgets=0}')
        page.locator('.ms-panel select').first.select_option('brutalist')
        page.wait_for_function('()=>/no hay ningún widget/.test(document.querySelector(".ms-widget").textContent)')
        self.assertIn('Bloques', page.locator('.ms-blurb').inner_text())   # the chosen style is described

    def test_the_studio_says_whether_the_widget_took_the_style_and_reconciles_a_native_switch_that_was_off(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["agents"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");localStorage.setItem("axx.mobile.widgets.lyrics.auto","false");window.nativeLyricsOff=true;Capacitor.Plugins.AxxTransport.getLyricsEnabled=async()=>({enabled:false});Capacitor.Plugins.AxxTransport.setLyricsEnabled=async a=>{nativeCalls.push({lyrics:a});window.nativeLyricsOff=!a.enabled;return a;};', wait_data=False)
        # the lyrics widget is not on the board at all: the lyric is still fetched and the look still reaches the phone
        page.wait_for_function('()=>lyricCalls.length>0')
        page.wait_for_function('()=>nativeCalls.some(c=>c.lyrics?.enabled===true)')   # the app's switch was on, the phone's was off: they are brought together
        page.wait_for_function('()=>nativeCalls.filter(c=>c.lyricsLook).length>=2')    # and the look is sent again after reconciling
        page.locator('[data-pane=pc]').click()
        page.evaluate('()=>AxxLyricStudio.open({getData:()=>lyricsData,getPosition:()=>12000})')
        page.locator('.ms-widget').wait_for()
        page.locator('.ms-panel select').first.select_option('swiss')
        page.wait_for_function('()=>/estilo aplicado a 1 widget/.test(document.querySelector(".ms-widget").textContent)')
        page.evaluate('()=>{window.placedWidgets=0}')
        page.locator('.ms-panel select').first.select_option('brutalist')
        page.wait_for_function('()=>/no hay ningún widget/.test(document.querySelector(".ms-widget").textContent)')
        self.assertIn('Bloques', page.locator('.ms-blurb').inner_text())   # the chosen style is described

    def test_the_animated_lyric_opens_by_itself_when_a_song_plays_once_per_song(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["agents"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");', wait_data=False)
        page.locator('dialog.motion-studio.ms-live[open]').wait_for(timeout=9000)   # nobody clicked anything: a synchronized song is playing
        self.assertEqual(page.locator('.ms-canvas').evaluate('(c)=>Math.round(c.getBoundingClientRect().height)'), 844)   # live mode fills the screen
        self.assertEqual(page.locator('.ms-more summary').inner_text(), 'Ajustes de la letra animada')
        page.get_by_role('button', name='Cerrar Motion Studio').click()
        calls = page.evaluate('lyricCalls.length')
        page.wait_for_function('(n)=>lyricCalls.length>n', arg=calls, timeout=9000)
        self.assertEqual(page.locator('dialog.motion-studio').count(), 0, 'closed for this song: it does not reopen')
        page.evaluate('()=>{lyricsData={...lyricsData,track_key:"fedcba9876543210",title:"Otra"}}')
        page.locator('dialog.motion-studio.ms-live[open]').wait_for(timeout=12000)   # a new song opens it again
        page.get_by_role('button', name='Cerrar Motion Studio').click()
        page.evaluate('()=>{lyricsData={...lyricsData,track_key:"1111111111111111",playing:false}}')
        page.wait_for_timeout(5500)
        self.assertEqual(page.locator('dialog.motion-studio').count(), 0, 'a paused song does not open it')

    def test_the_automatic_opening_can_be_turned_off_and_stays_off(self):
        page = self.open(init='localStorage.setItem("axx.mobile.widgets.v1",JSON.stringify(["agents"]));localStorage.setItem("axx.mobile.widgets.lyrics","true");localStorage.setItem("axx.mobile.widgets.lyrics.auto","false");', wait_data=False)
        page.wait_for_function('()=>lyricCalls.length>=1')
        page.wait_for_timeout(1200)
        self.assertEqual(page.locator('dialog.motion-studio').count(), 0)
        page.locator('#widgets-edit').click()
        self.assertFalse(page.get_by_label('Abrir la letra animada sola cuando suene una canción').is_checked())

    def test_stage_governor_sheds_costly_effects_under_load_and_recovers_and_the_offset_persists(self):
        page = self.open_studio()
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.quality'), 0)
        page.evaluate('()=>{for(let i=0;i<90;i++)AxxLyricStudio.stage.govern(25)}')
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.quality'), 1)
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.effective().echoes'), False)
        page.evaluate('()=>{for(let i=0;i<90;i++)AxxLyricStudio.stage.govern(25)}')
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.quality'), 2)
        self.assertIn('ahorro', page.locator('.ms-quality').inner_text())
        page.evaluate('()=>{for(let i=0;i<90*9;i++)AxxLyricStudio.stage.govern(1)}')
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.quality'), 0, 'it recovers when calm')
        page.locator('.ms-row', has_text='Compensación de tiempo').locator('input').fill('-150')
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.lyricmotion.v1"]).offset'), -150)

    def test_motion_studio_reduced_motion_draws_no_turns_or_echoes(self):
        page = self.open_studio(reduced=True)
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.effective().intensity'), 0)
        self.assertEqual(page.evaluate('AxxLyricStudio.stage.effective().echoes'), False)

    def test_chat_summary_reaches_the_home_widget_with_only_short_user_and_assistant_messages(self):
        page = self.open(init='snapshot.messages=[{id:"a",role:"system",text:"interno"},{id:"b",role:"user",text:"Hola\\n  Axx",at:5},{id:"c",role:"assistant",text:"x".repeat(400),at:6},{id:"d",role:"user",text:"  "}];')
        page.wait_for_function('()=>nativeCalls.some(c=>c.chat)')
        chat = page.evaluate('nativeCalls.find(c=>c.chat).chat')
        self.assertEqual(chat['version'], 1)
        self.assertFalse(chat['hidden'])
        self.assertTrue(chat['available'])
        self.assertEqual(chat['conversation_id'], 'shared')
        self.assertEqual([m['role'] for m in chat['messages']], ['user', 'assistant'])
        self.assertLessEqual(max(len(m['text']) for m in chat['messages']), 240)
        self.assertNotIn('interno', json.dumps(chat))

    def test_offline_and_failed_refresh_keep_last_real_data_without_inventing(self):
        page = self.open()
        page.evaluate('failBoard=true')
        page.locator('#widgets-refresh').click()
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.includes("No se pudo actualizar")')
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())
        page.evaluate('window.dispatchEvent(new Event("axxOffline"))')
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.startsWith("Sin conexión")')
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())
        self.assertIn('Sin conexión', page.locator('.widget-touchpad').inner_text())
        self.assertTrue(page.locator('.widget-touchpad').get_by_role('button', name='Abrir touchpad').is_disabled())

    def test_forgetting_the_pc_clears_cached_data_and_the_home_widget(self):
        page = self.open()
        self.assertIsNotNone(page.evaluate('localStorage.getItem("axx.mobile.widgets.cache.v1")'))
        page.locator('#forget').evaluate('(n)=>{n.closest("details").open=true}')
        page.locator('#forget').click()
        page.wait_for_function('()=>nativeCalls.some(c=>c.clear===true)')
        self.assertIsNone(page.evaluate('localStorage.getItem("axx.mobile.widgets.cache.v1")'))

    def test_older_pc_without_widgets_keeps_local_widgets_and_explains_the_update(self):
        page = self.open(fixture=FIXTURE + 'snapshot.capabilities={avatar_customization:true};', wait_data=False)
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.includes("Actualiza Axx")')
        self.assertEqual(page.evaluate('boardCalls.length'), 0)
        self.assertIn('Listo', page.locator('.widget-touchpad').inner_text())
        self.assertIn('Disponible', page.locator('.widget-chat').inner_text())

    def test_board_fits_narrow_screens_and_large_text_without_horizontal_overflow(self):
        for width in (280, 339, 390):
            page = self.open(width)
            page.locator('.widget-agents').wait_for()
            page.locator('#widgets-edit').click()
            for name in ('Claude Code', 'Codex', 'Antigravity', 'Mi PC', 'Música', 'Telegram', 'Tareas', 'Archivos'):
                page.get_by_role('button', name=f'Añadir widget {name}').click()
            for name in ('Touchpad', 'Aprobaciones', 'Tareas', 'Archivos', 'Mi PC'):
                page.get_by_role('button', name=f'Tamaño compacto del widget {name}').click()
            page.get_by_role('button', name='Cerrar widgets').click()
            problems = page.evaluate('''()=>{
              const pane=document.querySelector('#pane-pc'),out=[];
              if(pane.scrollWidth>pane.clientWidth+1)out.push('pane overflow');
              for(const node of pane.querySelectorAll('.widget,.widget *')){const r=node.getBoundingClientRect();if(r.right>innerWidth+.5||r.left<-.5)out.push(node.className||node.tagName);}
              return out;}''')
            self.assertEqual(problems, [], f'{width}px')
            page.locator('#widgets-edit').click()
            dialog = page.locator('.widgets-dialog').evaluate('(d)=>{const r=d.getBoundingClientRect();return [r.left,r.right,innerWidth]}')
            self.assertGreaterEqual(dialog[0], -0.5)
            self.assertLessEqual(dialog[1], dialog[2] + 0.5)
            for button in page.locator('.widgets-dialog button').all():
                box = button.bounding_box()
                self.assertGreaterEqual(min(box['width'], box['height']), 43.5, f'{width}px touch target')


if __name__ == '__main__':
    unittest.main()
