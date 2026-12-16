from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.actions.command_language import resolve_preference_intent
from backend.agents.ambient_state import AMBIENT_STATES, VISUAL_MODES, AmbientStateManager
from backend.omega.overlay_and_fixture import OmegaOverlayProcess


class AmbientExperienceTests(unittest.TestCase):
    def test_states_modes_stale_discard_and_persistence(self):
        self.assertEqual(len(AMBIENT_STATES), 17)  # 16 runtime + disconnected
        self.assertEqual(VISUAL_MODES, ('minimal', 'ambient', 'immersive', 'focus', 'diagnostic'))
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / 'state.db'
            m1 = AmbientStateManager(db)
            s1 = m1.update(mission_id='m1', act_id='ATLAS', state='planning', current_action='Planificando')
            rev = s1['state_revision']
            s2 = m1.update(mission_id='m1', act_id='FORGE', state='executing', current_action='Ejecutando')
            self.assertGreater(s2['state_revision'], rev)
            # Stale update rejected cleanly
            s_stale = m1.update(mission_id='m1', act_id='OLD', state='paused', expected_min_revision=rev - 1)
            self.assertEqual(s_stale['state'], 'executing')
            m1.set_preferences({'visual_mode': 'focus', 'perimeter_opacity': 0.22, 'add_quiet_app': 'SketchUp'})
            m1.close()

            m2 = AmbientStateManager(db)
            prefs = m2.get_preferences()
            self.assertEqual(prefs['visual_mode'], 'focus')
            self.assertEqual(prefs['perimeter_opacity'], 0.22)
            self.assertIn('SketchUp', prefs['quiet_apps'])
            m2.close()

    def test_conversational_preferences_zero_inference(self):
        self.assertEqual(resolve_preference_intent('Reduce las animaciones')['patch']['reduced_motion'], True)
        self.assertEqual(resolve_preference_intent('Pon el perímetro más tenue')['patch']['perimeter_opacity'], 0.18)
        self.assertEqual(resolve_preference_intent('Cambia a modo focus')['patch']['visual_mode'], 'focus')
        self.assertEqual(resolve_preference_intent('No me interrumpas mientras estoy en SketchUp')['patch']['add_quiet_app'].lower(), 'sketchup')
        self.assertIsNotNone(resolve_preference_intent('Haz que todos los Acts utilicen el mismo material'))
        self.assertIsNotNone(resolve_preference_intent('Usa Ollama para todo excepto problemas complejos'))

    def test_diagnostic_hud_disabled_by_default(self):
        with TemporaryDirectory() as tmp:
            hud = OmegaOverlayProcess(Path(tmp), 'r1', 'm1', '0.28.0', 'abc', enabled=True)
            self.assertFalse(hud.enabled)
            hud_diag = OmegaOverlayProcess(Path(tmp), 'r1', 'm1', '0.28.0', 'abc', enabled=True, diagnostic_hud=True)
            self.assertEqual(hud_diag.enabled, True)


if __name__ == '__main__':
    unittest.main()
