"""Tests for CUA real effects, Magic Pen Live Intelligence, and Anticipation / M15."""
from __future__ import annotations

import json
import unittest

from backend.agents.anticipation_m15 import evaluate_anticipation, evaluate_m15_source_planning_ready
from backend.agents.cua_effects import CUAEffectsAdapter
from backend.agents.magic_pen_live import generate_live_guide_plan, reanchor_guide_step


class OmnisCuaMagicPenM15Tests(unittest.TestCase):
    def test_cua_effects_enforces_no_silent_fallback_and_verifies_postcondition(self):
        dispatched = []
        adapter = CUAEffectsAdapter(
            action_executor=lambda req: (dispatched.append(req), {'delivered': True})[1],
            broker_guard=lambda tok: tok == 'auth-ok',
        )
        # Chromium does not support background_uia click -> must refuse, never fallback to foreground
        with self.assertRaises(ValueError):
            adapter.dispatch(
                action='click',
                app_class='chromium_browser',
                mode='background_uia',
                target={'x': 10, 'y': 20},
                authorization_token='auth-ok',
                precondition=lambda: True,
                postcondition=lambda: True,
            )
        self.assertEqual(len(dispatched), 0)

        # Valid foreground click with bounded focus return
        res = adapter.dispatch(
            action='click',
            app_class='wpf_native',
            mode='foreground',
            target={'control_id': 'btn-save'},
            authorization_token='auth-ok',
            precondition=lambda: True,
            postcondition=lambda: True,
            restore_focus=lambda timeout_s: timeout_s <= 2.0,
        )
        self.assertTrue(res['ok'])
        self.assertTrue(res['postcondition_verified'])
        self.assertTrue(res['focus_restored'])

    def test_magic_pen_live_guide_generation_and_dpi_reanchoring(self):
        controls = [
            {'control_id': 'c1', 'name': 'Guardar', 'control_type': 'Button', 'enabled': True, 'offscreen': False,
             'bounds': {'x': 100, 'y': 200, 'width': 80, 'height': 32}},
        ]
        plan = generate_live_guide_plan(
            goal='Guardar el documento',
            modality='interactive_tutorial',
            scene_controls=controls,
            model_call=lambda msgs: json.dumps({
                'modality': 'interactive_tutorial',
                'title': 'Guardar documento',
                'steps': [{'step_id': 's1', 'target_label': 'Guardar', 'instruction': 'Haz clic en Guardar', 'highlight': 'ring'}],
            }),
        )
        self.assertEqual(plan['source'], 'llm_live')
        anchored = reanchor_guide_step(plan['steps'][0], controls, dpi_scale=1.5)
        self.assertTrue(anchored['anchored'])
        self.assertEqual(anchored['bounds'], {'x': 150, 'y': 300, 'width': 120, 'height': 48})

        # Missing/offscreen target hides overlay safely
        missing = reanchor_guide_step(plan['steps'][0], [])
        self.assertFalse(missing['anchored'])
        self.assertFalse(missing['overlay_visible'])

    def test_anticipation_profiles_and_strict_m15_gate(self):
        signals = [
            {'kind': 'forgotten_requirement', 'utility': 0.9, 'summary': 'Falta test_feature.py'},
            {'kind': 'reuse_learned_strategy', 'utility': 0.7, 'summary': 'Usar pool residente'},
        ]
        self.assertEqual(len(evaluate_anticipation(profile='Discreto', signals=signals)), 1)
        full = evaluate_anticipation(profile='Full', signals=signals)
        self.assertEqual(len(full), 2)
        self.assertTrue(all(p['requires_explicit_authorization'] for p in full))

        blocked = evaluate_m15_source_planning_ready({
            'sentinel_observation_fresh': True,
            'source_grant_active': True,
            'guardian_verified_prefix': True,
            'budget_within_cap': True,
            'unresolved_unknown_effects': 1,
            'preparation_and_execution_separated': True,
        })
        self.assertFalse(blocked['source_planning_ready'])
        self.assertEqual(blocked['blocking_reasons'], ['no_unresolved_unknown_effects'])

        ready = evaluate_m15_source_planning_ready({
            'sentinel_observation_fresh': True,
            'source_grant_active': True,
            'guardian_verified_prefix': True,
            'budget_within_cap': True,
            'unresolved_unknown_effects': 0,
            'preparation_and_execution_separated': True,
        })
        self.assertTrue(ready['source_planning_ready'])


if __name__ == '__main__':
    unittest.main()
