"""Exercise the template reparse regression using benign template expressions."""
import json
from pathlib import Path
import unittest

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class SanitizerTests(unittest.TestCase):
    def test_pinned_sanitizer_remains_safe_after_browser_reparse(self):
        expected = json.loads((ROOT / 'package.json').read_text())['overrides']['dompurify']
        lock = json.loads((ROOT / 'package-lock.json').read_text())
        self.assertEqual(lock['packages']['node_modules/dompurify']['version'], expected)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                page = browser.new_page()
                page.set_content('<main></main>')
                page.add_script_tag(path=str(ROOT / 'node_modules/dompurify/dist/purify.js'))
                result = page.evaluate('''() => {
                    const inputs = ['<form><div>{</form><form>{1+1}</form>}',
                        '<p>{{1+1}}</p>', '<p>Texto permitido</p>'];
                    return {version:DOMPurify.version, rows:inputs.map(input => {
                        const node=document.createElement('div');
                        node.innerHTML=DOMPurify.sanitize(input, {SAFE_FOR_TEMPLATES:true});
                        return node.textContent;
                    })};
                }''')
                self.assertEqual(result['version'], expected)
                self.assertTrue(all('{{' not in text and '}}' not in text for text in result['rows']))
                self.assertEqual(result['rows'][-1], 'Texto permitido')
            finally:
                browser.close()

    def test_shipped_editor_bundle_carries_only_the_pinned_sanitizer(self):
        """Monaco vendors its own DOMPurify; the npm override must replace it in the shipped editor."""
        import re
        package = json.loads((ROOT / 'package.json').read_text())
        expected = package['overrides']['dompurify']
        vendor = ROOT / '1.AXX/scripts/vendor' / ('monaco-' + package['dependencies']['monaco-editor'] + '-esm')
        scripts = sorted(p for p in vendor.glob('*.js')) if vendor.is_dir() else []
        if not scripts:
            self.skipTest('generated Monaco editor not present; run npm run prepare:renderer')
        versions = set()
        for path in scripts:
            versions.update(re.findall(r'version="(3\.\d+\.\d+)"', path.read_text(encoding='utf-8')))
        self.assertEqual(versions, {expected})


if __name__ == '__main__':
    unittest.main()
