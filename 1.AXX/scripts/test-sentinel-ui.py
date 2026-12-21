"""Sentinel status bar contracts over the grouped permission broker.

Capture, native input and inference are inert here. Authorization controls
themselves are exercised by scripts/test-simplicity-ui.py.
"""
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'build/omnis/increment-03/design'
FIXTURE = r'''
window.calls=[];window.opened=0;window.closedReply=0;
window.fixturePermission={conversation_id:'design-chat',active:false,mode:'conversation'};
window.Axx={isNative:()=>true,chatWorkspace:{active:{id:'design-chat'}},
 simplicity:{open(){opened++;},refresh(){}},quickReply:{close(){closedReply++;}},
 backendRequest:async(method,path,body)=>{
  calls.push({method,path,body});
  if(method==='GET'&&path.startsWith('/axx-api/permission/status?'))return fixturePermission;
  if(path==='/axx-api/permission/revoke'){
   fixturePermission={conversation_id:body.conversation_id,active:false,mode:'conversation'};
   return {permission:fixturePermission};
  }
  if(path==='/axx-api/permission/pause'||path==='/axx-api/permission/resume'){
   const paused=path.endsWith('/pause');
   fixturePermission={...fixturePermission,paused,
    live_context:{...fixturePermission.live_context,active:!paused,state:paused?'PAUSED':'READY'}};
   return {permission:fixturePermission};
  }
  throw Error('Unexpected fixture request '+method+' '+path);
 }};
window.acceptFixture=()=>{
 fixturePermission={conversation_id:'design-chat',active:true,mode:'assistant',paused:false,
  scope:{tools:true},stop_available:true,live_context:{enabled:true,active:true,state:'READY',
   observation_count:3,grant_id:'design-grant',target:{application:'editor.exe',title:'Proyecto de ingeniería'}}};
 window.dispatchEvent(new CustomEvent('axx-permission-update',{detail:fixturePermission}));
};
void 0;
'''


class SentinelDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)
        OUTPUT.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def open(self, width=1080, height=800, theme='light'):
        page = self.browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
        self.addCleanup(page.close)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        self.addCleanup(lambda: self.assertEqual(errors, []))
        page.set_content(f'''<html><body class="native axx-resident" data-ui-theme="{theme}">
          <div id="panel" data-view="chat"><section id="view-chat" data-layout="messages"><div id="cw-main">
          <div id="test-history">La conversación permanece en su lugar.</div>
          <form id="chat-form"><textarea aria-label="Mensaje para Axx"></textarea></form>
          </div></section></div></body></html>''')
        for name in ('interface-theme.css', 'chat-workspace.css', 'sentinel.css'):
            page.add_style_tag(path=str(ROOT / '1.AXX/scripts' / name))
        page.add_style_tag(content='body{margin:0;background:var(--surface-raised)}#panel{position:absolute;inset:24px;display:flex}#view-chat{width:100%}#cw-main{padding-top:20px}#test-history{flex:1;padding:20px;color:var(--secondary)}#chat-form{height:80px;flex:none}#chat-form textarea{width:100%;height:60px;border:0;background:transparent}')
        page.evaluate(FIXTURE)
        page.add_script_tag(path=str(ROOT / '1.AXX/scripts/sentinel.js'))
        page.wait_for_function("()=>Axx.sentinel?.state()?.conversation_id==='design-chat'")
        return page

    def test_configuration_opens_grouped_hub_without_granting_permissions(self):
        page = self.open()
        self.assertIsNone(page.evaluate("Axx.sentinel.contextFor('design-chat')"))
        self.assertTrue(page.locator('#slc-stop').is_hidden())
        page.locator('#slc-open').focus()
        page.keyboard.press('Enter')
        page.locator('#slc-settings').click()
        self.assertEqual(page.evaluate('opened'), 2)
        self.assertEqual(page.evaluate('closedReply'), 2)
        self.assertFalse(any(call['method'] != 'GET' for call in page.evaluate('calls')))
        self.assertEqual(page.locator('#slc-inspector').count(), 0)

    def test_pause_resume_and_one_click_revoke_keep_conversation_scope(self):
        page = self.open()
        page.evaluate('acceptFixture()')
        self.assertEqual(page.evaluate("Axx.sentinel.contextFor('design-chat')"),
                         {'auto': True, 'mode': 'assistant', 'live_context': True})
        self.assertIsNone(page.evaluate("Axx.sentinel.contextFor('another-chat')"))
        page.get_by_role('button', name='Pausar asistencia', exact=True).click()
        page.wait_for_function("Axx.sentinel.state().paused===true")
        self.assertIsNone(page.evaluate("Axx.sentinel.contextFor('design-chat')"))
        self.assertEqual(page.locator('#sentinel-panel').get_attribute('data-state'), 'PAUSED')
        page.get_by_role('button', name='Reanudar asistencia', exact=True).click()
        page.wait_for_function("Axx.sentinel.state().paused===false")
        self.assertIsNotNone(page.evaluate("Axx.sentinel.contextFor('design-chat')"))
        page.get_by_role('button', name='Detener ahora y revocar permisos', exact=True).click()
        page.wait_for_function("Axx.sentinel.state().active===false")
        self.assertIsNone(page.evaluate("Axx.sentinel.contextFor('design-chat')"))
        self.assertIsNone(page.evaluate('Axx.sentinel.snapshot()'))
        writes = [call for call in page.evaluate('calls') if call['method'] == 'POST']
        self.assertEqual([call['path'] for call in writes], [
            '/axx-api/permission/pause', '/axx-api/permission/resume', '/axx-api/permission/revoke'])
        self.assertTrue(all(call['body'] == {'conversation_id': 'design-chat'} for call in writes))

    def test_compact_bar_and_keyboard_controls_at_three_sizes_and_two_themes(self):
        for theme in ('light', 'dark'):
            for width, height in ((1080, 800), (700, 640), (390, 640)):
                with self.subTest(theme=theme, width=width):
                    page = self.open(width, height, theme)
                    page.evaluate('acceptFixture()')
                    geometry = page.locator('#sentinel-panel').evaluate('''bar=>{
                      const a=bar.getBoundingClientRect(),b=document.getElementById('cw-main').getBoundingClientRect();
                      return {height:a.height,left:a.left>=b.left,right:a.right<=b.right,
                        overflow:bar.scrollWidth<=Math.ceil(a.width)};
                    }''')
                    # The current two-line launch label wraps at phone width.
                    self.assertLessEqual(geometry.pop('height'), 80 if width == 390 else 66)
                    self.assertTrue(all(geometry.values()), geometry)
                    self.assertTrue(page.locator('#test-history').is_visible())
                    page.locator('#slc-open').focus()
                    page.keyboard.press('Enter')
                    self.assertEqual(page.evaluate('opened'), 1)
                    self.assertIn('Editor', page.locator('#slc-bar-source').text_content())
                    page.screenshot(path=str(OUTPUT / f'bar-{theme}-{width}.png'))

    def test_answer_evidence_and_tool_preparation_require_accepted_scope(self):
        page = self.open()
        page.evaluate('acceptFixture()')
        page.evaluate("Axx.sentinel.received({observation_id:'answer-source-23',event_id:'event-23'})")
        page.wait_for_function("Axx.sentinel.snapshot()?.evidence?.observation_id==='answer-source-23'")
        snapshot = page.evaluate('Axx.sentinel.snapshot()')
        self.assertEqual(snapshot['grant_id'], 'design-grant')
        self.assertEqual(snapshot['observation_count'], 3)
        self.assertEqual(snapshot['evidence'], {'observation_id': 'answer-source-23', 'event_id': 'event-23'})
        prepare = "cid=>{const p={live_context:{grant_id:'obsolete'}};Axx.sentinel.prepare(p,cid);return p}"
        self.assertEqual(page.evaluate(prepare, 'design-chat'), {'axx_tools': True})
        self.assertEqual(page.evaluate(prepare, 'another-chat'), {})
        page.evaluate("fixturePermission={...fixturePermission,scope:{tools:false}};window.dispatchEvent(new CustomEvent('axx-permission-update',{detail:fixturePermission}))")
        self.assertEqual(page.evaluate(prepare, 'design-chat'), {})
        self.assertIsNone(page.evaluate('Axx.sentinel.sourceForGuidance()'))
        self.assertFalse(any(call['method'] != 'GET' for call in page.evaluate('calls')))


if __name__ == '__main__':
    unittest.main()
