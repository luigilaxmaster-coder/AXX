"""The twelve Acts never fall back to local inference; grants remain independent."""
from pathlib import Path
import tempfile
import unittest

from backend.agents.act_inference import ActInferenceService, ActInferenceError
from backend.agents.registry import AgentRegistry
from backend.agents.syndicate import PACKS, provision
from backend.agents.syndicate import apply_global_profile
from backend.inference.intelligence_profile import UnifiedIntelligenceProfile, cloud_provider


class ActsCloudOnlyTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        db = Path(temp) / 'state.db'
        self.registry = AgentRegistry(db)
        self.addCleanup(self.registry.close)
        self.profile = UnifiedIntelligenceProfile(str(db))
        self.addCleanup(self.profile.close)
        self.config = {'providers': [
            {'name': 'ollama-local', 'kind': 'ollama', 'base_url': 'http://127.0.0.1:11434', 'model': 'local-model',
             'enabled': True, 'free_confirmed': True, 'auth_optional': True, 'capabilities': ['text', 'tools']},
            {'name': 'cloud', 'kind': 'ollama_cloud', 'base_url': 'https://cloud.example/v1', 'model': 'cloud-model',
             'enabled': True, 'billing_allowed': True, 'auth_optional': True, 'capabilities': ['text', 'tools']},
            {'name': 'backup-cloud', 'kind': 'openai', 'base_url': 'https://backup.example/v1', 'model': 'backup-model',
             'enabled': True, 'billing_allowed': True, 'auth_optional': True, 'capabilities': ['text', 'tools']}]}
        provision(self.registry, self.config)
        self.profile.save({'primary_provider': 'ollama-local', 'primary_model': 'local-model',
                           'budget_mode': 'authorized', 'preference': 'economy'}, self.config)
        self.acts = ActInferenceService(self.registry)

    def test_all_twelve_keep_cloud_primary_and_cloud_only_fallbacks(self):
        for name in PACKS:
            aid = 'syndicate-' + name.lower()
            with self.subTest(act=aid):
                resolved = self.acts.resolve(aid, transport='router', config=self.config, intelligence_profile=self.profile)
                self.assertTrue(resolved['cloud_only'])
                self.assertEqual(resolved['provider_name'], 'cloud')
                names = {resolved['provider_name'], *(p['provider_name'] for p in resolved['fallback_candidates'])}
                self.assertNotIn('ollama-local', names)
                self.assertTrue(all(cloud_provider(p) for p in self.config['providers'] if p['name'] in names))
                self.assertEqual(self.registry.list_permissions(aid), [])
        self.assertEqual(self.profile.public(self.config)['primary_provider'], 'ollama-local')

    def test_manual_local_override_is_blocked_before_execution(self):
        aid = 'syndicate-forge'
        old = self.registry.get_profile(aid)
        self.registry.update_profile(aid, {'intelligence': {'route': 'manual', 'fallback': 'none',
            'provider_profile_ref': 'ollama-local', 'model_id': 'local-model', 'inherit_global': False}}, expected_revision=old['revision'])
        with self.assertRaises(ActInferenceError) as error:
            self.acts.resolve(aid, transport='router', config=self.config, intelligence_profile=self.profile)
        self.assertEqual(error.exception.code, 'ACT_CLOUD_REQUIRED')
        self.assertEqual(self.acts.active_counts(), {})

    def test_policy_mode_also_excludes_local_even_if_economy_is_saved(self):
        aid = 'syndicate-atlas'
        old = self.registry.get_profile(aid)
        self.registry.update_profile(aid, {'intelligence': {'route': 'policy', 'fallback': 'authorized_profiles'}}, expected_revision=old['revision'])
        result = self.acts.resolve(aid, transport='router', config=self.config, intelligence_profile=self.profile)
        self.assertEqual(result['selection_mode'], 'manual')
        self.assertEqual(result['provider_name'], 'cloud')
        self.assertNotIn('ollama-local', [p['provider_name'] for p in result['fallback_candidates']])

    def test_cloud_label_does_not_admit_loopback_or_unverified_proxy(self):
        for kind, url in [('ollama', 'https://local.example'), ('ollama_cloud', 'http://127.0.0.1:11434'),
                          ('freellmapi', 'https://proxy.example'), ('openai', 'https://192.168.1.2')]:
            self.assertFalse(cloud_provider({'kind': kind, 'base_url': url}))

    def test_global_rebinding_preserves_owner_limits_and_paused_state(self):
        aid = 'syndicate-atlas'
        old = self.registry.get_profile(aid)
        self.registry.update_profile(aid, {'enabled': False, 'intelligence': {
            **old['intelligence'], 'max_parallel_turns': 2, 'max_tokens_per_turn': 321}}, expected_revision=old['revision'])
        self.profile.save({'primary_provider': 'backup-cloud', 'primary_model': 'backup-model'}, self.config)
        apply_global_profile(self.registry, self.config, self.profile)
        current = self.registry.get_profile(aid)
        self.assertFalse(current['enabled'])
        self.assertEqual(current['intelligence']['max_tokens_per_turn'], 321)
        self.assertEqual(current['intelligence']['max_parallel_turns'], 2)
        self.assertEqual(current['intelligence']['provider_profile_ref'], 'backup-cloud')
