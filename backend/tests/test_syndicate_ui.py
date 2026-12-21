"""Browser and backend acceptance for the existing Acts workspace with isolated data."""
import functools
import http.server
from pathlib import Path
import tempfile
import unittest

from playwright.sync_api import sync_playwright
from backend.tests.test_acts_ui import ROOT, _Server, open_axx, serve, provider


class SyndicateUiTests(unittest.TestCase):
    def test_composer(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        with sync_playwright() as pw:
            server = _Server(Path(tmp), [{**provider('ollama-cloud','https://ollama.com/v1','mimo-v2.6-flash'),'kind':'ollama_cloud','route_kind':'proxy'}])
            self.addCleanup(server.close)
            server.rt.flags.set_flag('agent_profiles_v1',True,reason='browser acceptance')
            web = serve(functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(ROOT/'1.AXX')))
            self.addCleanup(web.server_close)
            self.addCleanup(web.shutdown)
            browser = pw.chromium.launch(headless=True)
            try:
                page = open_axx(browser,server,web)
                page.set_default_timeout(12000)
                page.evaluate("Axx.companion.openFeature('agent')")
                page.get_by_role('button',name='Abrir Acts',exact=True).click()
                page.get_by_text('Equipos (Teams)',exact=True).click()
                page.get_by_text('Organizar especialistas con AXX',exact=True).click()
                page.get_by_text('Añadir especialistas y equipos ausentes',exact=True).click()
                page.wait_for_function('Axx.acts.acts.length===12')
                self.assertEqual(len(server.rt.registry.list_teams()),10)
                page.get_by_text('Organizar especialistas con AXX',exact=True).click()
                page.locator('input[aria-label="Instrucción de organización"]:visible').fill('Crea un equipo Sierra con PRISM y MUSE')
                page.get_by_role('button',name='Crear equipo',exact=True).click()
                page.get_by_text('Sierra',exact=True).first.wait_for()
                self.assertEqual(len(server.rt.registry.list_teams()),11)
                page.get_by_text('Rutinas',exact=True).first.click()
                page.get_by_text('Crear rutina con FLOW',exact=True).click()
                presets=page.locator('select[aria-label="Biblioteca de rutinas"]')
                self.assertEqual(presets.locator('option').count(),17)
                presets.select_option(index=1)
                page.get_by_text('Guardar para revisión',exact=True).click()
                page.get_by_text('Rutina guardada',exact=False).first.wait_for()
                self.assertFalse(server.rt.routines.list_routines()[0]['enabled'])
            finally:
                browser.close()
