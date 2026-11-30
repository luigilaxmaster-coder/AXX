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
         'available': True, 'windows': [{'label': '5 horas', 'remaining_percent': 62.5, 'remaining_amount': None, 'resets_at': 1_900_003_600, 'expired': False, 'disabled': False}]},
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
window.board=%s;window.boardCalls=[];window.nativeCalls=[];window.failBoard=false;window.pinRequested=true;
snapshot.capabilities={avatar_customization:true,widgets:true};
const beforeWidgets=Capacitor.Plugins.AxxTransport.request;
Capacitor.Plugins.AxxTransport.request=async args=>{
 if(!args.path.startsWith('/v1/widgets'))return beforeWidgets(args);
 boardCalls.push(args);
 if(args.expected_device_id!=='device'||args.expected_fingerprint!=='test')throw Error('Unbound widgets request');
 if(failBoard)throw Error('PC offline');
 return {data:structuredClone(board)};
};
Capacitor.Plugins.AxxTransport.updateWidgets=async args=>{nativeCalls.push(structuredClone(args));};
Capacitor.Plugins.AxxTransport.pinWidget=async args=>{nativeCalls.push({pin:args});return {requested:pinRequested};};
''' % json.dumps(BOARD)

COLORS = {'claude': '#D97757', 'codex': '#10A37F', 'antigravity': '#4285F4'}


class WidgetsUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def open(self, width=390, fixture=FIXTURE, wait_data=True):
        page = self.browser.new_page(viewport={'width': width, 'height': 844}, reduced_motion='reduce')
        self.addCleanup(page.close)
        page.set_default_timeout(7000)
        page.route('https://axx.test/**', lambda route: route.fulfill(path=str(ROOT / (route.request.url.split('https://axx.test/', 1)[1] or 'index.html'))))
        page.add_init_script(fixture)
        page.goto('https://axx.test/')
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        if wait_data:
            page.locator('.widgets-board meter').first.wait_for()
        return page

    def test_default_board_shows_each_agent_in_its_own_colour_with_bound_requests(self):
        page = self.open()
        self.assertEqual(page.locator('.widgets-board > .widget').evaluate_all('(items)=>items.map(x=>x.dataset.kind)'), ['agents', 'telegram', 'approvals'])
        for provider, color in COLORS.items():
            self.assertEqual(page.locator(f'.widget-cell[data-provider={provider}]').evaluate('(n)=>getComputedStyle(n).getPropertyValue("--widget-color").trim().toUpperCase()'), color)
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())
        self.assertIn('Dato anterior', page.locator('.widget-cell[data-provider=antigravity]').inner_text())
        self.assertIn('Cuenta activa · Bot inactivo', page.locator('.widget-telegram').inner_text())
        self.assertEqual(page.locator('.widget-approvals .widget-big').inner_text(), '2')
        self.assertEqual({call['path'] for call in page.evaluate('boardCalls')}, {'/v1/widgets'})
        self.assertEqual(page.locator('#widgets-status').inner_text(), '')

    def test_add_reorder_and_remove_widgets_persist_locally(self):
        page = self.open()
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Añadir widget Claude Code').click()
        self.assertEqual(page.evaluate('document.activeElement.getAttribute("aria-label")'), 'Quitar widget Claude Code')
        page.get_by_role('button', name='Añadir widget Mi PC').click()
        page.get_by_role('button', name='Quitar widget Telegram').click()
        page.get_by_role('button', name='Subir widget Claude Code').click()
        page.get_by_role('button', name='Cerrar widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.v1"])'), ['agents', 'agent:claude', 'approvals', 'pc'])
        claude = page.locator('.widget-agent[data-provider=claude]')
        self.assertIn('62.5% · disponible', claude.inner_text())
        self.assertEqual(claude.locator('meter').evaluate('(m)=>m.value'), 62.5)
        self.assertEqual(claude.evaluate('(n)=>getComputedStyle(n).borderLeftColor'), 'rgb(217, 119, 87)')
        page.reload()
        page.locator('#sync-status[data-state=complete]').wait_for()
        page.locator('[data-pane=pc]').click()
        page.locator('.widget-agent[data-provider=claude]').wait_for()
        self.assertEqual(page.locator('.widgets-board > .widget').evaluate_all('(items)=>items.map(x=>x.dataset.kind)'), ['agents', 'agent', 'approvals', 'pc'])
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Restablecer widgets').click()
        self.assertEqual(page.evaluate('JSON.parse(localStorage["axx.mobile.widgets.v1"])'), ['agents', 'telegram', 'approvals'])

    def test_music_widget_shows_the_notch_track_and_honest_non_playing_states(self):
        page = self.open()
        page.locator('#widgets-edit').click()
        page.get_by_role('button', name='Añadir widget Música').click()
        page.get_by_role('button', name='Cerrar widgets').click()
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
        page.wait_for_function('()=>nativeCalls.length>0')
        payload = page.evaluate('nativeCalls[0].snapshot')
        self.assertEqual([agent['provider'] for agent in payload['agents']], ['claude', 'codex', 'antigravity'])
        self.assertEqual(payload['agents'][0]['color'], '#D97757')
        self.assertFalse(payload['hidden'])
        self.assertNotIn('telegram', json.dumps(payload))
        self.assertNotIn('approvals', json.dumps(payload))
        page.locator('#widgets-edit').click()
        page.get_by_label('Ocultar saldos en el widget de inicio').check()
        page.wait_for_function('()=>nativeCalls.at(-1).snapshot?.hidden===true')
        page.get_by_role('button', name='Añadir widget de agentes al inicio').click()
        page.wait_for_function('()=>nativeCalls.some(c=>c.pin?.kind==="agents")')
        self.assertIn('Confirma el widget', page.locator('.widgets-home .hint').inner_text())

    def test_offline_and_failed_refresh_keep_last_real_data_without_inventing(self):
        page = self.open()
        page.evaluate('failBoard=true')
        page.locator('#widgets-refresh').click()
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.includes("No se pudo actualizar")')
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())
        page.evaluate('window.dispatchEvent(new Event("axxOffline"))')
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.startsWith("Sin conexión")')
        self.assertIn('62.5%', page.locator('.widget-cell[data-provider=claude]').inner_text())

    def test_forgetting_the_pc_clears_cached_data_and_the_home_widget(self):
        page = self.open()
        self.assertIsNotNone(page.evaluate('localStorage.getItem("axx.mobile.widgets.cache.v1")'))
        page.locator('#forget').evaluate('(n)=>{n.closest("details").open=true}')
        page.locator('#forget').click()
        page.wait_for_function('()=>nativeCalls.some(c=>c.clear===true)')
        self.assertIsNone(page.evaluate('localStorage.getItem("axx.mobile.widgets.cache.v1")'))

    def test_older_pc_without_widgets_makes_no_request_and_explains_the_update(self):
        page = self.open(fixture=FIXTURE + 'snapshot.capabilities={avatar_customization:true};', wait_data=False)
        page.wait_for_function('()=>document.querySelector("#widgets-status").textContent.includes("Actualiza Axx")')
        self.assertEqual(page.evaluate('boardCalls.length'), 0)

    def test_board_fits_narrow_screens_and_large_text_without_horizontal_overflow(self):
        for width in (280, 339, 390):
            page = self.open(width)
            page.locator('#widgets-edit').click()
            for name in ('Añadir widget Claude Code', 'Añadir widget Codex', 'Añadir widget Antigravity', 'Añadir widget Mi PC'):
                page.get_by_role('button', name=name).click()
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
