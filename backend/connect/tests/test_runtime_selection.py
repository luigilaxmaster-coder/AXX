"""Runtime upgrades preserve custom overrides and reject changed managed bytes."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.connect.provider import discover_codex, ProviderError
from backend.connect.runtime_selection import sha256_file


class RuntimeSelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = Path(self.tmp.name)
        self.environ = patch.dict(os.environ, {'LOCALAPPDATA': str(self.local)})
        self.environ.start()
        self.addCleanup(self.environ.stop)
        self.path = self.local / 'Axx/runtime/codex-0.178.0/codex.exe'
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b'owned-runtime-fixture')
        self.manifest = self.local / 'Axx/connect/codex-runtime.json'
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text(json.dumps({'schema_version': 1, 'version': '0.178.0',
            'executable': str(self.path.resolve()), 'sha256': sha256_file(self.path)}), encoding='utf-8')

    def test_updated_selection_supersedes_only_the_old_axx_managed_environment(self):
        with patch.dict(os.environ, {'AXX_CODEX_PATH': str(self.local / 'Axx/runtime/codex-0.160.0/codex.exe')}):
            self.assertEqual(discover_codex(), self.path.resolve())

    def test_custom_explicit_executable_is_preserved(self):
        custom = self.local / 'custom/codex.exe'
        custom.parent.mkdir()
        custom.write_bytes(b'custom-owned-runtime-fixture')
        with patch.dict(os.environ, {'AXX_CODEX_PATH': str(custom)}):
            self.assertEqual(discover_codex(), custom.resolve())

    def test_modified_runtime_is_not_replaced_by_another_runtime(self):
        self.path.write_bytes(b'changed-fixture')
        with patch.dict(os.environ, {'AXX_CODEX_PATH': str(self.local / 'Axx/runtime/codex-0.160.0/codex.exe')}):
            with self.assertRaises(ProviderError) as caught:
                discover_codex()
        self.assertEqual(caught.exception.code, 'RUNTIME_SELECTION_INVALID')

    def test_invalid_selection_does_not_crash_with_an_unclassified_error(self):
        self.manifest.write_text('[]', encoding='utf-8')
        with patch.dict(os.environ, {'AXX_CODEX_PATH': str(self.local / 'Axx/runtime/codex-0.160.0/codex.exe')}):
            with self.assertRaises(ProviderError) as caught:
                discover_codex()
        self.assertEqual(caught.exception.code, 'RUNTIME_SELECTION_INVALID')

    def test_selection_of_an_unverified_version_is_ignored_and_never_admitted(self):
        # A manifest written by another build must not leave Connect unusable.
        self.manifest.write_text(json.dumps({'schema_version': 1, 'version': '0.179.0-alpha.5.1',
            'executable': str(self.path.resolve()), 'sha256': sha256_file(self.path)}), encoding='utf-8')
        pinned = self.local / 'Axx/runtime/codex-0.160.0/codex.exe'
        pinned.parent.mkdir(parents=True)
        pinned.write_bytes(b'baseline-fixture')
        with patch.dict(os.environ, {'AXX_CODEX_PATH': str(pinned)}):
            self.assertEqual(discover_codex(), pinned.resolve())


if __name__ == '__main__':
    unittest.main()
