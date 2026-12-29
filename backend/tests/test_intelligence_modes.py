"""Intelligence modes order real configured candidates; 'auto' escalates only deep work."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.inference.intelligence_profile import UnifiedIntelligenceProfile, effective_preference

CLOUD = {'name': 'cloud', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1', 'model': 'mimo-v2.6-flash',
         'enabled': True, 'api_key_env': 'MODES_KEY', 'capabilities': ['text', 'tools'], 'billing_allowed': True}
LOCAL = {'name': 'local', 'kind': 'ollama', 'base_url': 'http://127.0.0.1:11434/v1', 'model': 'qwen3:4b',
         'enabled': True, 'capabilities': ['text'], 'free_confirmed': True}


class IntelligenceModesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.profile = UnifiedIntelligenceProfile(Path(self.tmp.name) / 'state.db')
        self.addCleanup(self.profile.close)
        env = patch.dict(os.environ, {'MODES_KEY': 'k'}); env.start(); self.addCleanup(env.stop)
        self.config = {'providers': [LOCAL, CLOUD]}

    def first(self, preference, task='chat'):
        return self.profile.candidates(self.config, task=task, preference=preference)[0]

    def test_effective_preference(self):
        self.assertEqual((effective_preference('auto', 'code'), effective_preference('auto', 'chat')), ('max', 'fast'))
        self.assertEqual(effective_preference('economy', 'code'), 'economy')
        self.assertEqual(effective_preference(None), 'balanced')

    def test_new_profile_defaults_to_auto_and_saved_choice_is_kept(self):
        self.assertEqual(self.profile.public(self.config)['preference'], 'auto')
        self.profile.save({'preference': 'economy'}, self.config)
        self.assertEqual(self.profile.public(self.config)['preference'], 'economy')
        ids = [p['id'] for p in self.profile.public(self.config)['preferences']]
        self.assertEqual(ids[:1] + ids[-3:], ['auto', 'economy', 'private_local', 'manual'])

    def test_economy_puts_the_free_local_route_first(self):
        self.assertEqual(self.first('economy')['provider_name'], 'local')

    def test_auto_escalates_code_to_a_pro_tier_and_keeps_chat_light(self):
        code = self.first('auto', task='code')
        chat = self.first('auto', task='chat')
        self.assertEqual(code['provider_name'], 'cloud')
        self.assertTrue(code['model'].endswith('pro') or 'pro' in code['model'], code)
        self.assertIn('flash', self.first('fast')['model'] if self.first('fast')['provider_name'] == 'cloud' else 'flash')
        self.assertNotIn('pro', chat['model'])

    def test_owner_preferences_lead_fast_and_max(self):
        cloud = {**CLOUD, 'model': 'glm-5.4'}
        config = {'providers': [cloud]}
        fast = self.profile.candidates(config, task='chat', preference='fast')[0]['model']
        deep = self.profile.candidates(config, task='code', preference='max')[0]['model']
        self.assertEqual((fast, deep), ('deepseek-v4.1-flash', 'mimo-v2.6-pro'))


if __name__ == '__main__':
    unittest.main()
