"""Sentinel visual/interaction fixtures. Native IPC, capture and models are tested separately."""
import json
from pathlib import Path
import unittest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'build/omnis/increment-03/design'
FIXTURE = r'''
window.calls=[];window.fixtureEnabled=true;window.fixtureGrant=null;
window.Axx={isNative:()=>true,companion:{},chatWorkspace:{active:{id:'design-chat'}},backendRequest:async(method,path,body)=>{
 calls.push({method,path,body});
 if(path.endsWith('/capabilities'))return {enabled:fixtureEnabled,destinations:[{provider_name:'Ollama local',model:'llama3.2:1b',available:true}]};
 if(path.endsWith('/targets'))return {windows:[{window_id:44,pid:55,title:'Proyecto OMNIS — Revisión de ingeniería'}]};
 if(path.endsWith('/begin')){fixtureGrant={active:true,grant_id:'design-grant',state:'READY',retain:body.retain,send_to_provider:body.send_to_provider,destination:body.destination,mode:body.mode,observation_count:3,change_count:1,expires_in:880,evidence:{observation_id:'fixture-observation-42',event_id:'fixture-event',age_ms:820,truncated:false}};return fixtureGrant;}
 if(path.endsWith('/stop')){fixtureGrant=null;return {active:false};}
 if(path.includes('/status'))return fixtureGrant||{active:false};
 throw Error('Unexpected fixture request');
}};
'''


class SentinelDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)
        OUTPUT.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.playwright.stop()

    def open(self, width=1080, height=800, theme='light'):
        page = self.browser.new_page(viewport={'width':width,'height':height},reduced_motion='reduce')
        self.addCleanup(page.close)
        page.set_content(f'''<html><body class="native axx-resident" data-ui-theme="{theme}"><div id="panel" data-view="chat"><section id="view-chat" data-layout="messages"><div id="cw-main"><div id="test-history">La conversación permanece en su lugar.</div><form id="chat-form"><textarea aria-label="Mensaje para Axx"></textarea></form></div></section></div></body></html>''')
        for name in ('interface-theme.css','chat-workspace.css','sentinel.css'):
            page.add_style_tag(path=str(ROOT/'1.AXX/scripts'/name))
        page.add_style_tag(content='body{margin:0;background:var(--surface-raised)}#panel{position:absolute;inset:24px;display:flex}#view-chat{width:100%}#cw-main{padding-top:20px}#test-history{flex:1;padding:20px;color:var(--secondary)}#chat-form{height:80px;flex:none}#chat-form textarea{width:100%;height:60px;border:0;background:transparent}')
        page.evaluate(FIXTURE)
        page.add_script_tag(path=str(ROOT/'1.AXX/scripts/sentinel.js'))
        page.wait_for_function('()=>Axx.sentinel')
        return page

    def select_source(self,page):
        page.locator('#slc-open').click()
        page.locator('#slc-refresh').click()
        page.locator('#slc-window').select_option('0')

    def authorize(self,page):
        self.select_source(page)
        page.locator('#slc-next').click()
        for name in ('observe','retain','send'): page.locator('#slc-'+name).check()
        page.locator('#slc-destination').select_option('0')
        page.locator('#slc-start').click()

    def test_source_permissions_evidence_and_one_click_revoke(self):
        page=self.open()
        self.select_source(page)
        page.screenshot(path=str(OUTPUT/'source-light.png'))
        page.locator('#slc-next').click()
        self.assertTrue(page.locator('#slc-start').is_disabled())
        page.locator('#slc-send').check()
        self.assertFalse(page.locator('#slc-retain').is_checked(),'Send must never grant retention implicitly')
        self.assertTrue(page.locator('#slc-start').is_disabled())
        page.locator('#slc-observe').check();page.locator('#slc-retain').check()
        page.locator('#slc-destination').select_option('0')
        page.screenshot(path=str(OUTPUT/'permissions-light.png'))
        page.locator('#slc-start').click()
        self.assertTrue(page.locator('#slc-inspector').is_hidden())
        self.assertTrue(page.locator('#slc-stop').is_visible())
        page.locator('#slc-use').check()
        self.assertEqual(page.evaluate("Axx.sentinel.contextFor('design-chat')"),{'grant_id':'design-grant'})
        page.locator('#slc-open').click()
        self.assertTrue(page.locator('#slc-evidence-page').is_visible())
        page.screenshot(path=str(OUTPUT/'evidence-light.png'))
        page.locator('#slc-tab-permissions').click()
        for name in ('observe','retain','send'):
            self.assertTrue(page.locator('#slc-'+name).is_checked())
            self.assertTrue(page.locator('#slc-'+name).is_disabled())
        page.locator('#slc-close').click()
        page.locator('#slc-stop').click()
        self.assertIsNone(page.evaluate("Axx.sentinel.contextFor('design-chat')"))
        self.assertTrue(page.locator('#slc-use-label').is_hidden())
        calls=page.evaluate('calls')
        self.assertEqual(len([c for c in calls if c['path'].endswith('/begin')]),1)
        self.assertFalse(any('/commands/' in c['path'] for c in calls))

    def test_inspector_contains_scroll_and_keeps_bar_compact_at_three_sizes(self):
        for width,height in ((1080,800),(700,640),(390,640)):
            page=self.open(width,height)
            self.select_source(page)
            for tab in ('source','permissions','evidence'):
                page.locator('#slc-tab-'+tab).click()
                geometry=page.evaluate('''()=>{const a=document.getElementById('slc-inspector').getBoundingClientRect(),b=document.getElementById('cw-main').getBoundingClientRect();return {left:a.left>=b.left,right:a.right<=b.right,bottom:a.bottom<=b.bottom,width:document.getElementById('slc-inspector').scrollWidth<=a.width};}''')
                self.assertTrue(all(geometry.values()),(width,tab,geometry))
            page.locator('#slc-close').click()
            self.assertLessEqual(page.locator('#sentinel-panel').bounding_box()['height'],66)
            self.assertTrue(page.locator('#test-history').is_visible())
            if width==390:
                page.locator('#slc-open').click();page.screenshot(path=str(OUTPUT/'compact-light.png'))

    def test_keyboard_tabs_escape_and_dark_theme(self):
        page=self.open(theme='dark')
        self.select_source(page)
        page.locator('#slc-tab-source').focus();page.keyboard.press('ArrowRight')
        self.assertEqual(page.locator('#slc-tab-permissions').get_attribute('aria-selected'),'true')
        page.keyboard.press('End')
        self.assertEqual(page.locator('#slc-tab-evidence').get_attribute('aria-selected'),'true')
        page.keyboard.press('Escape')
        self.assertTrue(page.locator('#slc-inspector').is_hidden())
        self.assertEqual(page.locator('#slc-open').get_attribute('aria-expanded'),'false')
        self.select_source(page);page.screenshot(path=str(OUTPUT/'source-dark.png'))
        self.assertNotEqual(page.locator('#slc-inspector').evaluate('(n)=>getComputedStyle(n).backgroundColor'),'rgb(255, 255, 255)')

    def test_new_answer_closes_inspector_and_records_exact_provenance(self):
        page=self.open();self.authorize(page)
        page.locator('#slc-open').click()
        page.evaluate("Axx.sentinel.received({observation_id:'answer-source-23'})")
        self.assertTrue(page.locator('#slc-inspector').is_hidden())
        page.locator('#slc-open').click();page.locator('.slc-technical:has(#slc-answer-source) > summary').click()
        self.assertEqual(page.locator('#slc-answer-source').text_content(),'answer-source-23')


if __name__=='__main__':unittest.main()
