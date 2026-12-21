"""Cloud vision declarations must belong to the selected model, not its key."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.inference.intelligence_profile import UnifiedIntelligenceProfile


class VisualModelSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.profile = UnifiedIntelligenceProfile(str(Path(temp) / 'state.db'))
        self.addCleanup(self.profile.close)
        self.config = {'providers': [{'name': 'cloud', 'kind': 'ollama_cloud', 'base_url': 'https://ollama.com/v1',
            'enabled': True, 'model': 'visual-model', 'fallback_models': ['text-model', 'other-visual'],
            'capabilities': ['text', 'vision', 'tools'], 'tasks': ['chat', 'vision'],
            'billing_allowed': True, 'auth_optional': True}]}
        self.enterContext(patch('backend.inference.ollama_capabilities.available_models', return_value={
            'visual-model': frozenset({'completion', 'vision'}), 'text-model': frozenset({'completion'}),
            'other-visual': frozenset({'completion', 'vision'})}))
        self.profile.save({'primary_provider': 'cloud', 'primary_model': 'text-model',
                           'budget_mode': 'authorized', 'preference': 'max'}, self.config)

    def test_text_primary_never_receives_image_or_changes_saved_preference(self):
        def declared(_provider, model, **_kwargs):
            return frozenset({'completion', 'vision'} if model == 'visual-model' else {'completion'})
        with patch('backend.inference.ollama_capabilities.declared_capabilities', side_effect=declared):
            result = self.profile.candidates(self.config, task='vision', needs_vision=True)
        self.assertEqual([row['model'] for row in result], ['visual-model'])
        self.assertEqual(self.profile.public(self.config)['primary_model'], 'text-model')

    def test_unknown_variant_does_not_inherit_configured_models_vision(self):
        with patch('backend.inference.ollama_capabilities.declared_capabilities', return_value=None):
            result = self.profile.candidates(self.config, task='vision', needs_vision=True)
        self.assertEqual([row['model'] for row in result], ['visual-model'])

    def test_official_vision_declaration_admits_compatible_cloud_variant(self):
        def declared(_provider, model, **_kwargs):
            return frozenset({'completion', 'vision'} if model in ('visual-model', 'other-visual') else {'completion'})
        with patch('backend.inference.ollama_capabilities.declared_capabilities', side_effect=declared):
            result = self.profile.candidates(self.config, task='vision', needs_vision=True)
        self.assertEqual({row['model'] for row in result}, {'visual-model', 'other-visual'})
