"""Guide progression and geometry fixtures, not native overlay acceptance."""
import copy
from types import SimpleNamespace
import unittest
from backend.agents.live_guide import LiveGuide
from backend.tests.test_omnis_scene import SceneTests
from backend.agents import scene


class LiveGuideTests(unittest.TestCase):
    def setUp(self):
        fixture = SceneTests(); fixture.setUp()
        self.raw, self.grant = fixture.observed, fixture.grant
        self.current = scene.build(self.raw, self.grant, None, 100); self.current['age_ms'] = 0
        self.enabled = True
        self.guide = LiveGuide(SimpleNamespace(scene=lambda *a, **k: copy.deepcopy(self.current),
            status=lambda _: {'active': True, 'grant_id': 'grant'}),
                              SimpleNamespace(is_enabled=lambda _: self.enabled))
        self.plan = {'schema_version': '1.0', 'kind': 'guide', 'goal': 'Confirmar', 'steps': [
            {'id': 'g1', 'instruction': 'Pulsa Confirmar', 'target': {'name': 'Confirmar', 'control_type': 'Button'},
             'postcondition': {'kind': 'exists', 'target': {'name': 'Confirmado', 'control_type': 'Text'}}}]}
        self.gid = self.guide.start('chat', 'grant', self.plan)['guide_id']

    def tick(self): return self.guide.tick('chat', self.gid)

    def new_scene(self):
        self.raw['observation_id'] += 'b'
        self.current = scene.build(self.raw, self.grant, self.current, 200); self.current['age_ms'] = 0

    def test_moves_reanchor_and_postcondition_alone_advances(self):
        self.assertEqual(self.tick()['bounds']['x'], -800)
        self.raw['controls'][0]['bounds']['x'] = -700; self.new_scene()
        self.assertEqual(self.tick()['bounds']['x'], -700)
        self.assertEqual(self.tick()['verified_step_ids'], [])
        self.raw['controls'][1]['name'] = 'Confirmado'; self.new_scene()
        self.assertEqual(self.tick()['state'], 'STEP_VERIFIED')
        self.assertEqual(self.tick()['state'], 'VERIFIED')

    def test_ambiguity_partial_background_and_disabled_do_not_point(self):
        for field, value in (('foreground', False), ('foreground', None)):
            self.current['window'][field] = value
            self.assertIsNone(self.tick()['bounds'])
        self.current['window']['foreground'] = True
        self.current['coverage']['truncated'] = True
        self.assertIsNone(self.tick()['bounds'])
        self.current['coverage']['truncated'] = False
        self.current['nodes'][0]['enabled'] = False
        self.assertIsNone(self.tick()['bounds'])
        self.current['nodes'][0]['enabled'] = True
        duplicate = copy.deepcopy(self.current['nodes'][0]); duplicate['node_id'] = 'duplicate'
        self.current['nodes'].append(duplicate)
        self.assertIsNone(self.tick()['bounds'])

    def test_old_scene_never_advances_and_process_reuse_revokes(self):
        self.tick()
        self.current['nodes'][1]['name'] = 'Confirmado'
        self.assertEqual(self.tick()['state'], 'WAITING_USER')
        self.current['window']['process_started'] = 'reused'
        with self.assertRaises(ValueError): self.tick()
        self.assertEqual(self.guide.sessions, {})

    def test_stop_flags_and_replacement_fence_old_guide(self):
        self.enabled = False
        with self.assertRaises(ValueError): self.tick()
        self.enabled = True
        self.guide.start('chat', 'grant', self.plan)
        with self.assertRaises(ValueError): self.tick()

    def test_expired_geometry_hidden(self):
        self.current['age_ms'] = 2001
        self.assertIsNone(self.tick()['bounds'])

    def test_invalidated_read_keeps_session_but_revoked_context_retires_it(self):
        self.tick(); reader = self.guide.sentinel.scene
        def invalid(*a, **k): raise ValueError('SOURCE_OBSERVATION_INVALIDATED')
        self.guide.sentinel.scene = invalid
        with self.assertRaisesRegex(ValueError, 'SOURCE_OBSERVATION_INVALIDATED'): self.tick()
        self.assertIn('chat', self.guide.sessions)
        self.guide.sentinel.scene = reader
        self.assertEqual(self.tick()['state'], 'WAITING_USER')
        def revoked(*a, **k): raise ValueError('SOURCE_CONTEXT_STALE: revoked grant')
        self.guide.sentinel.scene = revoked
        with self.assertRaisesRegex(ValueError, 'revoked'): self.tick()
        self.assertEqual(self.guide.sessions, {})


if __name__ == '__main__': unittest.main()
