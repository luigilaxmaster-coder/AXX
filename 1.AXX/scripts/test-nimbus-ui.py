"""Atmósfera panel contract against a fake native service. Browser evidence, not native acceptance."""
from pathlib import Path
import json
import os
import unittest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = os.environ.get('NIMBUS_SHOTS')
FIXTURE = r'''
window.nb={calls:[],listeners:[],settings:{schema_version:1,enabled:false,mode:'periodic',interval_minutes:60,duration_seconds:22,fetch_minutes:15,stale_minutes:45,change_trigger:true,change_cooldown_minutes:10,pending_ttl_minutes:10,intensity:.75,quality:'auto',monitor_policy:'active',location:null,capture_desktop:false,audio:false,voice:false,reduced_motion:'system',flashes:false,geometry_interaction:true,history_opt_in:false,history_days:7,suspend_fullscreen:true,suspend_locked:true,suspend_focus:true,suspend_battery_low:true,quiet_hours:null,quiet_apps:[],layers:{cloud:1,rain:1,wind:.42,fog:0,light:0,particle:1},presets:[]},
 status:{state:'disabled',generation:0,scene:null,source:null,reason:null,error:null,next_in_s:null,weather:null,weather_scene:null,weather_stale:false,weather_error:null,fetching:false,stats:null,attribution:'Datos: Open-Meteo.com (CC BY 4.0).'},
 emit(patch){Object.assign(nb.status,patch);for(const f of nb.listeners)f({payload:structuredClone(nb.status)});}};
window.__TAURI__={core:{invoke:async(name,args)=>{
  if(name==='native_status')return {native:true,backendReady:false,shortcut:'Alt+Shift+A',desktop:{screenX:600,screenY:400,workWidth:1440,workHeight:960,spaceLeft:600,spaceRight:840,spaceAbove:400,spaceBelow:560}};
  if(!name.startsWith('nimbus_'))return null;
  nb.calls.push([name,structuredClone(args||null)]);
  const all=()=>structuredClone({settings:nb.settings,status:nb.status,history:[]});
  if(name==='nimbus_get')return all();
  if(name==='nimbus_configure'){await new Promise(r=>setTimeout(r,20));if(args.settings.duration_seconds>120)throw 'duration_seconds debe estar entre 5 y 120';nb.settings=args.settings;nb.status.state=nb.settings.enabled?'idle':'disabled';return all();}
  if(name==='nimbus_play'){nb.emit({state:'playing',generation:nb.status.generation+1,scene:args.request.scene||'rain',source:'manual'});return nb.status.generation;}
  if(name==='nimbus_stop'){nb.emit({state:'idle',reason:'detenida'});return null;}
  if(name==='nimbus_places')return [{name:'<img src=x onerror=nb.xss=1>',region:'',country:'RD',lat:18.4861,lon:-69.9312,timezone:'America/Santo_Domingo'}];
  return null;}},event:{listen:async(n,f)=>{if(n==='axx-nimbus')nb.listeners.push(f);return()=>{}}}};
'''


class AtmospherePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()

    def open(self):
        page = self.browser.new_page(viewport={'width': 1440, 'height': 960}, reduced_motion='reduce')
        self.addCleanup(page.close)
        self.errors = []
        page.on('pageerror', lambda e: self.errors.append(str(e)))

        def serve(route):
            path = (ROOT / (route.request.url.split('https://axx.test/', 1)[1] or 'Axx.html')).resolve()
            route.fulfill(path=str(path)) if path.is_relative_to(ROOT) and path.is_file() else route.abort()
        page.route('https://axx.test/**', serve)
        page.add_init_script(FIXTURE)
        page.goto('https://axx.test/')
        page.wait_for_function('()=>window.Axx?.atmosphere?.settings && Axx.resident?.firstFrame')
        page.evaluate('Axx.atmosphere.open()')
        page.locator('#view-nimbus').wait_for(state='visible')
        return page

    def shot(self, page, name):
        if SHOTS:
            page.screenshot(path=str(Path(SHOTS) / (name + '.png')))

    def enable(self, page):
        page.locator('#nb-enabled').check()
        page.wait_for_function('()=>nb.settings.enabled && !document.querySelector(".nb-scene").disabled')

    def test_off_and_private_until_the_user_turns_it_on(self):
        page = self.open()
        self.assertTrue(page.locator('.nb-scene').first.is_disabled())
        self.assertEqual(page.locator('.nb-scene').count(), 20)
        self.assertEqual(page.evaluate("nb.calls.filter(c=>c[0]!=='nimbus_get').length"), 0)
        for key in ('enabled', 'capture_desktop', 'audio', 'voice', 'flashes', 'history_opt_in'):
            self.assertFalse(page.locator(f'[data-set={key}]').is_checked(), key)
        self.shot(page, 'panel-off')
        self.enable(page)
        page.locator('[data-scene=storm]').click()
        page.wait_for_function("()=>document.querySelector('[data-scene=storm]').getAttribute('aria-pressed')==='true'")
        self.assertIn('Tormenta', page.locator('#nb-state').inner_text())
        self.shot(page, 'panel-playing')
        projection = page.evaluate('Axx.notchProjections.collectAtmosphereProjection(Axx,Date.now())')
        self.assertEqual((projection['title'], projection['status']), ('Atmósfera · Tormenta', 'running'))
        page.locator('#nb-stop').click()
        page.wait_for_function("()=>nb.status.state==='idle' && document.querySelector('#nb-stop').disabled")
        self.assertIsNone(page.evaluate('Axx.notchProjections.collectAtmosphereProjection(Axx,Date.now())'))
        self.assertEqual(self.errors, [])

    def test_quick_changes_never_overwrite_each_other_and_errors_restore_the_form(self):
        page = self.open()
        self.enable(page)
        page.evaluate("""()=>{for(const [k,v] of [['quality','eco'],['mode','reactive']]){const n=document.querySelector(`[data-set=${k}]`);n.value=v;n.dispatchEvent(new Event('change',{bubbles:true}));}}""")
        page.wait_for_function("()=>nb.settings.quality==='eco' && nb.settings.mode==='reactive'")
        field = page.locator('[data-set=duration_seconds]')
        field.fill('500')
        field.press('Tab')
        page.locator('#nb-error').wait_for(state='visible')
        self.assertIn('entre 5 y 120', page.locator('#nb-error').inner_text())
        self.assertEqual(field.input_value(), '22')

    def test_city_search_is_explicit_escaped_and_coarse(self):
        page = self.open()
        self.enable(page)
        page.locator('#nb-place').fill('Santo')
        page.locator('#nb-place').press('Enter')
        page.locator('#nb-places button').click()
        page.wait_for_function('()=>nb.settings.location')
        self.assertEqual(page.evaluate('[nb.settings.location.lat,nb.settings.location.lon,nb.xss]'), [18.49, -69.93, None])
        page.evaluate("""()=>nb.emit({weather_scene:'rain',weather:{valid_at_utc:1780000000,timezone:'America/Santo_Domingo',temperature_c:0,humidity_pct:null,wind_ms:null,weather_code:61,hourly:[{at_utc:1780000000,temperature_c:28,weather_code:61,precipitation_probability:70}]}})""")
        text = page.locator('#nb-weather').inner_text()
        self.assertIn('0 °C', text)
        self.assertNotIn('humedad', text, 'missing data is not shown as zero')
        self.shot(page, 'panel-weather')
        page.evaluate('nb.emit({weather_stale:true})')
        self.assertIn('no se usa', page.locator('#nb-weather').inner_text())
        self.assertTrue(page.locator('#nb-hours').is_hidden())

    def test_presets_round_trip_and_reject_foreign_files(self):
        page = self.open()
        self.enable(page)
        page.locator('#nb-studio summary').click()
        page.locator('#nb-preset-name').fill('Suave')
        page.locator('#nb-preset-save').click()
        page.wait_for_function('()=>nb.settings.presets.length===1')
        with page.expect_download() as saved:
            page.locator('#nb-export').click()
        data = json.loads(Path(saved.value.path()).read_text(encoding='utf-8'))
        data['presets'][0]['name'] = 'Otra'
        data['presets'][0]['command'] = 'calc'
        load = lambda body: page.locator('#nb-import-file').set_input_files({'name': 'p.json', 'mimeType': 'application/json', 'buffer': body})
        load(json.dumps(data).encode())
        page.wait_for_function('()=>nb.settings.presets.length===2')
        self.assertNotIn('command', page.evaluate('nb.settings.presets[1]'))
        load(b'{"presets":[]}')
        page.locator('#nb-error').wait_for(state='visible')
        self.assertEqual(page.evaluate('nb.settings.presets.length'), 2)
        self.shot(page, 'panel-studio')

    def test_chat_commands_only_answer_to_atmosphere(self):
        page = self.open()
        run = lambda text: page.evaluate('async t=>{const c=Axx.companion.externalCommand(t);return c?await c():null}', text)
        self.assertIn('apagada', run('atmósfera de nieve'))
        self.enable(page)
        self.assertIn('Nieve', run('pon la atmósfera de nieve'))
        self.assertIn('detenida', run('detén la atmósfera'))
        self.assertEqual(page.evaluate("['nieve','qué es la atmósfera terrestre'].map(t=>Axx.companion.externalCommand(t)).filter(Boolean).length"), 0)

    def test_sound_and_voice_only_when_asked(self):
        page = self.open()
        self.enable(page)
        page.evaluate("""()=>{nb.audio=[];const C=AudioContext;window.AudioContext=class extends C{constructor(){super();nb.audio.push(this)}};nb.said=[];Axx.companion.read=t=>nb.said.push(t);}""")
        weather = "{valid_at_utc:1780000000,timezone:'America/Santo_Domingo',temperature_c:28,weather_code:61,hourly:[]}"
        page.evaluate("nb.emit({state:'playing',generation:50,scene:'rain',source:'schedule',weather:%s})" % weather)
        self.assertEqual(page.evaluate('[nb.audio.length,nb.said.length]'), [0, 0])
        page.evaluate("""()=>{for(const k of ['audio','voice']){const n=document.querySelector(`[data-set=${k}]`);n.checked=true;n.dispatchEvent(new Event('change',{bubbles:true}));}}""")
        page.wait_for_function('()=>nb.settings.audio && nb.settings.voice')
        page.evaluate("nb.emit({state:'playing',generation:51})")
        page.evaluate("nb.emit({state:'playing',generation:51})")
        self.assertEqual(page.evaluate('nb.said.length'), 1, 'said once per scene')
        self.assertIn('28 grados', page.evaluate('nb.said[0]'))
        page.evaluate("nb.emit({state:'playing',generation:52,source:'manual'})")
        self.assertEqual(page.evaluate('nb.said.length'), 1, 'a scene the user asked for is not narrated')
        self.assertEqual(page.evaluate('nb.audio.length'), 1)
        page.evaluate("nb.emit({state:'idle'})")
        page.wait_for_function("()=>nb.audio[0].state==='closed'")

    def test_narrow_window_keeps_every_control_reachable(self):
        page = self.open()
        self.enable(page)
        page.evaluate("document.querySelector('#view-nimbus').style.width='300px'")
        self.assertLessEqual(page.evaluate("(()=>{const v=document.querySelector('#view-nimbus');return v.scrollWidth-v.clientWidth})()"), 1)
        for summary in page.locator('#view-nimbus summary').all():
            summary.click()
        page.locator('#nb-history-clear').scroll_into_view_if_needed()
        small = page.evaluate("""()=>[...document.querySelectorAll('#view-nimbus button,#view-nimbus select')].filter(n=>n.offsetParent&&n.getBoundingClientRect().height<39.5).map(n=>n.textContent)""")
        self.assertEqual(small, [])
        page.locator('#nb-enabled').scroll_into_view_if_needed()
        self.shot(page, 'panel-300')


if __name__ == '__main__':
    unittest.main()
