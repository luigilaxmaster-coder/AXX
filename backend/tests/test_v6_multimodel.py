"""Unit tests for AXX Magic Pen Ultra Fidelity V6 Multi-Model modules."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.spatial.competitive_gen import select_blind_critics
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.model_adapters import get_model_profile
from backend.spatial.recipe_registry import RecipeRegistry


class V6MultiModelTests(unittest.TestCase):
    def test_model_adapter_profiles_unlock_reasoning_families(self):
        self.assertEqual(get_model_profile('glm-5.4')['protocol'], 'ollama_native')
        self.assertFalse(get_model_profile('glm-5.4')['think_json'])
        self.assertEqual(get_model_profile('kimi-k3.1-pro')['protocol'], 'ollama_native')
        self.assertEqual(get_model_profile('deepseek-v4-pro:0813')['protocol'], 'openai_v1')
        self.assertEqual(get_model_profile('deepseek-v4-pro:0813')['reasoning_effort'], 'low')

    def test_blind_critics_strictly_exclude_generators(self):
        gens = {'glm-5.4', 'kimi-k3.1-pro'}
        critics = select_blind_critics(gens, count=2)
        self.assertEqual(len(critics), 2)
        for c in critics:
            self.assertNotIn(c, gens)

    def test_recipe_registry_persists_and_queries_by_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg_path = Path(tmp) / 'recipes.json'
            reg = RecipeRegistry(reg_path)
            entry = reg.register(
                name='Triple-Fan GPU', category='electronic', tags=['gpu', 'electronic'],
                generator_model='kimi-k3.1-pro',
                objects=[{'id': 'o1', 'shape': 'procedural', 'material': 'metal_anodized', 'geometry': {'op': 'extrude'}}],
                visual_score=72.0, geometric_score=85.0, evaluator_models=['kimi-k2.7-code'],
            )
            self.assertTrue(entry['validated'])
            reg2 = RecipeRegistry(reg_path)
            hits = reg2.find_by_tags(['gpu'])
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]['generator_model'], 'kimi-k3.1-pro')

    def test_preset_v6_remains_candidate_and_not_default(self):
        p = methodology_candidate('mechanical', version=6)
        self.assertEqual(p['state'], 'candidate')
        self.assertFalse(p['default'])
        self.assertFalse(p['multimodel_v6']['gemma_mandatory'])


if __name__ == '__main__':
    unittest.main()
