"""Real user DPAPI, durable readback, endpoint binding and corruption failures."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from backend.auth.chatgpt_auth import _dpapi_encrypt
from backend.inference.vault import CredentialVault, connection_binding, MAGIC
from backend.inference.adapter import worker_environment


@unittest.skipUnless(os.name == 'nt', 'Real Windows DPAPI required')
class CredentialVaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'providers.json'
        self.vault = CredentialVault(self.path)
        self.entry = {'name': 'Fixture', 'kind': 'anthropic', 'base_url': 'https://api.anthropic.com/v1',
            'protocol': 'anthropic', 'api_key_env': 'AXX_API_VAULT_FIXTURE'}
        self.ref = self.entry['api_key_env']; self.binding = connection_binding(self.entry)

    def test_persistent_encryption_binding_and_model_change_without_secret_in_status(self):
        marker = 'SYNTHETIC_VAULT_ACCEPTANCE_SECRET'
        self.vault.put(self.ref, {'api_key': marker}, self.binding)
        raw = self.vault._path(self.ref).read_bytes()
        self.assertTrue(raw.startswith(MAGIC)); self.assertNotIn(marker.encode(), raw)
        restored = CredentialVault(self.path)
        self.assertEqual(restored.api_key(dict(self.entry, model='another-model')), marker)
        self.assertNotIn(marker, str(restored.status(self.entry)))
        self.assertFalse(restored.status(self.entry)['connection_verified'])
        with self.assertRaises(ValueError): restored.api_key(dict(self.entry, base_url='https://other.example/v1'))
        with self.assertRaises(ValueError): restored.get('AXX_API_other', self.binding)

    def test_legacy_read_is_inert_and_failed_write_preserves_previous_credential(self):
        self.vault.root.mkdir()
        encrypted = _dpapi_encrypt(b'SYNTHETIC_LEGACY_KEY')
        self.vault._path(self.ref).write_bytes(encrypted)
        self.assertEqual(self.vault.api_key(self.entry), 'SYNTHETIC_LEGACY_KEY')
        self.assertEqual(self.vault._path(self.ref).read_bytes(), encrypted)
        with patch.object(Path, 'replace', side_effect=OSError('Controlled replacement failure')):
            with self.assertRaises(OSError): self.vault.put(self.ref, {'api_key': 'SYNTHETIC_NEW_KEY'}, self.binding)
        self.assertEqual(self.vault.api_key(self.entry), 'SYNTHETIC_LEGACY_KEY')
        self.assertEqual(list(self.vault.root.glob('*.tmp')), [])

    def test_corruption_and_non_windows_fail_closed(self):
        self.vault.put(self.ref, {'api_key': 'SYNTHETIC_SECRET'}, self.binding)
        path = self.vault._path(self.ref); raw = bytearray(path.read_bytes()); raw[-10] ^= 1; path.write_bytes(raw)
        self.assertEqual(self.vault.status(self.entry)['state'], 'INVALID_CREDENTIAL')
        with self.assertRaises(ValueError): self.vault.api_key(self.entry)
        with patch('backend.inference.vault.os.name', 'posix'):
            with self.assertRaises(ValueError): self.vault._decode(bytes(raw), self.ref, self.binding)
        with self.assertRaises(ValueError): self.vault.get('../outside', self.binding)

    def test_provider_config_failure_preserves_previous_reference_and_secret(self):
        import json
        from backend.inference import provider_settings as settings
        from backend.inference.adapter import InferenceAdapter
        from backend.inference.router import profile_id
        adapter = InferenceAdapter({'allow_paid': False, 'providers': []}, self.path.parent / 'state.db')
        self.addCleanup(adapter.close)
        body = {'provider': 'anthropic', 'name': 'Owned fixture', 'model': 'fixture', 'api_key': 'SYNTHETIC_OLD'}
        settings.save(body, adapter, self.path)
        previous = json.loads(self.path.read_text())['providers'][0]
        replace = Path.replace
        def fail_configuration(path, target):
            if Path(target) == self.path: raise OSError('Controlled configuration publication failure')
            return replace(path, target)
        with patch.object(Path, 'replace', fail_configuration):
            with self.assertRaises(OSError): settings.save(dict(body, api_key='SYNTHETIC_NEW'), adapter, self.path)
        self.assertEqual(json.loads(self.path.read_text())['providers'][0], previous)
        self.assertEqual(self.vault.api_key(previous), 'SYNTHETIC_OLD')
        settings.save(dict(body, api_key='SYNTHETIC_NEW'), adapter, self.path)
        current = json.loads(self.path.read_text())['providers'][0]
        self.assertNotEqual(current['api_key_env'], previous['api_key_env'])
        self.assertNotEqual(profile_id(current), profile_id(previous))
        self.assertEqual(self.vault.api_key(current), 'SYNTHETIC_NEW')

    def test_revoke_quarantine_and_portable_encrypted_roundtrip(self):
        marker = 'SYNTHETIC_PORTABLE_SECRET_VALUE'
        self.vault.put(self.ref, {'api_key': marker}, self.binding)
        bundle = self.vault.export_portable([self.entry], 'strong-passphrase-1234')
        self.assertEqual(bundle['format'], 'AXXPORTABLE1')
        self.assertEqual(bundle['count'], 1)
        self.assertNotIn(marker, str(bundle))
        with self.assertRaises(ValueError):
            self.vault.export_portable([self.entry], 'short')

        revoked = self.vault.revoke(self.ref)
        self.assertTrue(revoked['revoked'])
        self.assertEqual(self.vault.status(self.entry)['state'], 'NOT_CONFIGURED')

        with self.assertRaises(ValueError):
            self.vault.import_portable(bundle, 'wrong-passphrase-9999', [self.entry])
        restored = self.vault.import_portable(bundle, 'strong-passphrase-1234', [self.entry])
        self.assertEqual(restored['imported'], ['Fixture'])
        self.assertEqual(self.vault.api_key(self.entry), marker)

        path = self.vault._path(self.ref)
        raw = bytearray(path.read_bytes())
        raw[-5] ^= 1
        path.write_bytes(raw)
        q = self.vault.quarantine_corrupt(self.entry)
        self.assertTrue(q['quarantined'])
        self.assertEqual(self.vault.status(self.entry)['state'], 'NOT_CONFIGURED')


class WorkerCredentialIsolationTests(unittest.TestCase):
    def test_manual_worker_gets_only_selected_profile_key_and_no_host_or_cloud_secrets(self):
        config = {'providers': [{'name': name, 'enabled': True, 'model': 'same', 'api_key_env': ref}
            for name, ref in (('selected', 'FIXTURE_SELECTED_KEY'), ('other', 'FIXTURE_OTHER_KEY'))]}
        with patch.dict(os.environ, {'FIXTURE_SELECTED_KEY': 'selected', 'FIXTURE_OTHER_KEY': 'other',
            'AXX_HOST_TOKEN': 'host', 'AWS_SECRET_ACCESS_KEY': 'aws', 'UNRELATED_AUTH': 'auth'}):
            result = worker_environment(config, {'provider_name': 'selected', 'model': 'same'})
        self.assertEqual(result['FIXTURE_SELECTED_KEY'], 'selected')
        for key in ('FIXTURE_OTHER_KEY', 'AXX_HOST_TOKEN', 'AWS_SECRET_ACCESS_KEY', 'UNRELATED_AUTH'):
            self.assertNotIn(key, result)


if __name__ == '__main__': unittest.main()
