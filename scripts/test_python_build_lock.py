"""Hermetic lock gate tests; never install packages or launch a backend."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import python_build_lock as helper


class PythonBuildLockTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report = self.root / 'report.json'
        self.lock = self.root / 'lock.txt'
        self.requirements = self.root / 'requirements.txt'
        self.requirements.write_text('Pillow==13.0.0\n', encoding='utf-8')
        self.data = {'install': [{'metadata': {'name': 'Pillow', 'version': '13.0.0'},
                                 'download_info': {'url': 'https://files.pythonhosted.org/pillow.whl',
                                                   'archive_info': {'hashes': {'sha256': 'a' * 64}}}}]}
        self.report.write_text(json.dumps(self.data), encoding='utf-8')
        (self.root / 'pyvenv.cfg').write_text('include-system-site-packages = false\n', encoding='utf-8')
        for target, value in (('ROOT', self.root),):
            patcher = patch.object(helper, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def create(self):
        helper.create(self.report, self.lock, [self.requirements])

    def verify(self, installed=None):
        installed = installed if installed is not None else [SimpleNamespace(metadata={'Name': 'Pillow'}, version='13.0.0')]
        with patch.object(helper.sys, 'prefix', str(self.root)), \
             patch.object(helper.metadata, 'distributions', return_value=installed):
            return helper.verify(self.lock, self.report, [self.requirements])

    def test_create_and_verify(self):
        self.create()
        self.assertIn('--hash=sha256:' + 'a' * 64, self.lock.read_text())
        self.assertEqual(self.verify()['result'], 'PASS')

    def test_lock_and_manifest_use_portable_lf_bytes(self):
        self.create()
        for path in (self.lock, Path(str(self.lock) + '.json')):
            self.assertNotIn(b'\r\n', path.read_bytes())

    def test_altered_lock_is_blocked(self):
        self.create()
        self.lock.write_text(self.lock.read_text() + '# changed\n')
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            self.verify()

    def test_altered_source_is_blocked(self):
        self.create()
        self.requirements.write_text('Pillow==12.1.1\n')
        with self.assertRaisesRegex(ValueError, 'source hashes'):
            self.verify()

    def test_missing_direct_pin_is_blocked(self):
        self.requirements.write_text('Pillow==12.1.1\n')
        with self.assertRaisesRegex(ValueError, 'exact requirement'):
            self.create()

    def test_report_hash_drift_is_blocked(self):
        self.create()
        self.data['install'][0]['download_info']['archive_info']['hashes']['sha256'] = 'b' * 64
        self.report.write_text(json.dumps(self.data))
        with self.assertRaisesRegex(ValueError, 'wheel hashes'):
            self.verify()

    def test_unlocked_extra_or_wrong_installed_version_is_blocked(self):
        self.create()
        for installed in ([], [SimpleNamespace(metadata={'Name': 'Pillow'}, version='12.1.1')],
                          [SimpleNamespace(metadata={'Name': 'Pillow'}, version='13.0.0'),
                           SimpleNamespace(metadata={'Name': 'surprise'}, version='1.0')]):
            with self.subTest(installed=installed), self.assertRaisesRegex(ValueError, 'inventory differs'):
                self.verify(installed)

    def test_global_or_shared_venv_is_blocked(self):
        self.create()
        with patch.object(helper.sys, 'prefix', helper.sys.base_prefix):
            with self.assertRaisesRegex(ValueError, 'isolated venv'):
                helper.verify(self.lock, self.report, [self.requirements])
        (self.root / 'pyvenv.cfg').write_text('include-system-site-packages = true\n')
        with self.assertRaisesRegex(ValueError, 'Shared system'):
            self.verify()

    def test_evidence_outside_checkout_is_blocked(self):
        self.create()
        with self.assertRaisesRegex(ValueError, 'inside the checkout'):
            helper.verify(self.root.parent / 'outside.lock', self.report, [self.requirements])

    def test_untrusted_sources_missing_hash_empty_and_duplicates_block(self):
        for url in ('http://files.pythonhosted.org/a.whl', 'https://example.com/a.whl',
                    'https://files.pythonhosted.org/a.tar.gz'):
            report = copy.deepcopy(self.data)
            report['install'][0]['download_info']['url'] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                helper.packages(report)
        for report in ({'install': []}, {'install': self.data['install'] * 2}):
            with self.assertRaises(ValueError):
                helper.packages(report)
        self.data['install'][0]['download_info']['archive_info']['hashes'] = {}
        with self.assertRaises(ValueError):
            helper.packages(self.data)

    def pyaes_entry(self):
        return {'metadata': {'name': 'pyaes', 'version': '1.6.1'},
                'download_info': {'url': helper.REVIEWED_PYAES_URL,
                                  'archive_info': {'hashes': {'sha256': helper.REVIEWED_PYAES_SHA256}}}}

    def test_exact_reviewed_pyaes_sdist_is_allowed(self):
        entry = self.pyaes_entry()
        self.assertEqual(helper.packages({'install': [entry]}), {
            'pyaes': {'version': '1.6.1', 'sha256': helper.REVIEWED_PYAES_SHA256}})

    def test_reviewed_pyaes_sdist_roundtrip_keeps_input_and_inventory_checks(self):
        self.requirements.write_text('pyaes==1.6.1\n', encoding='utf-8')
        self.report.write_text(json.dumps({'install': [self.pyaes_entry()]}), encoding='utf-8')
        self.create()
        installed = [SimpleNamespace(metadata={'Name': 'pyaes'}, version='1.6.1')]
        self.assertEqual(self.verify(installed)['result'], 'PASS')
        self.assertIn('pyaes==1.6.1 --hash=sha256:' + helper.REVIEWED_PYAES_SHA256,
                      self.lock.read_text())
        with self.assertRaisesRegex(ValueError, 'inventory differs'):
            self.verify([])
        before = (self.lock.read_bytes(), Path(str(self.lock) + '.json').read_bytes())
        self.requirements.write_text('pyaes==1.6.2\n')
        with self.assertRaisesRegex(ValueError, 'exact requirement'):
            self.create()
        self.assertEqual(before, (self.lock.read_bytes(), Path(str(self.lock) + '.json').read_bytes()))

    def test_pyaes_sdist_whitelist_has_no_host_path_hash_or_version_fallback(self):
        for field, replacement in (
                ('name', 'other'), ('name', 'PyAES'), ('version', '1.6.2'),
                ('sha256', 'b' * 64), ('sha256', ''),
                ('url', helper.REVIEWED_PYAES_URL.replace('https:', 'http:')),
                ('url', helper.REVIEWED_PYAES_URL.replace('files.pythonhosted.org', 'example.org')),
                ('url', helper.REVIEWED_PYAES_URL.replace('/44/66/', '/44/67/')),
                ('url', helper.REVIEWED_PYAES_URL + '?download=1'),
                ('url', helper.REVIEWED_PYAES_URL + '#fragment'),
                ('url', helper.REVIEWED_PYAES_URL.replace('.tar.gz', '.zip'))):
            with self.subTest(field=field, replacement=replacement):
                entry = self.pyaes_entry()
                if field in ('name', 'version'):
                    entry['metadata'][field] = replacement
                elif field == 'sha256':
                    entry['download_info']['archive_info']['hashes'][field] = replacement
                else:
                    entry['download_info'][field] = replacement
                with self.assertRaises(ValueError):
                    helper.packages({'install': [entry]})


if __name__ == '__main__':
    unittest.main()
