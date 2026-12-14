"""Focused U01 tests: Sculta GeometryProvider contract, closed-mesh orientation gate, and PBR director."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from backend.spatial.blender_pbr_director import (
    DOMAIN_DIRECTOR_PROFILES,
    plan_domain_materiality,
    probe_local_blender,
)
from backend.spatial.deterministic_gate import check_closed_mesh_orientation
from backend.spatial.sculta_adapter import ScultaGeometryProvider, UPSTREAM_REVISION


class U01MagicPenScultaPBRTests(unittest.TestCase):
    def test_sculta_provider_probe_capabilities_and_honest_fallback(self):
        provider = ScultaGeometryProvider()
        caps = provider.capabilities()
        self.assertEqual(caps['provider'], 'sculta')
        self.assertEqual(caps['upstream_reference'], UPSTREAM_REVISION)
        self.assertFalse(caps['arbitrary_script_allowed'])
        self.assertTrue(caps['preserves_scene_authority'])

        spec = {'units': 'mm', 'base': {'kind': 'box', 'x': 20, 'y': 10, 'z': 15}, 'operations': []}
        script = provider.compile_component(spec)
        self.assertIn('units("mm")', script)

        with patch.dict(os.environ, {'AXX_SCULTA_PATH': '', 'AXX_SCULTA_SHA256': ''}, clear=False):
            probe = provider.probe()
            self.assertFalse(probe['available'])
            self.assertEqual(probe['status'], 'DEPENDENCY_REQUIRED')

            no_fb = provider.export(spec)
            self.assertEqual(no_fb['status'], 'DEPENDENCY_REQUIRED')
            self.assertIsNone(no_fb['effective_provider'])

            with_fb = provider.export(spec, allow_native_fallback=True, native_builder=lambda s: {'built': True})
            self.assertEqual(with_fb['status'], 'FALLBACK_PRODUCED')
            self.assertEqual(with_fb['effective_provider'], 'axx_native_geometry')
            self.assertTrue(with_fb['fallback_used'])

    def test_closed_mesh_orientation_and_open_surface_not_supported(self):
        # Closed unit tetrahedron with outward winding
        verts = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        outward_faces = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]]
        res = check_closed_mesh_orientation({'op': 'mesh', 'vertices': verts, 'faces': outward_faces})
        self.assertEqual(res['status'], 'OUTWARD')
        self.assertTrue(res['outward'])
        self.assertGreater(res['signed_volume'], 0.16)

        inverted_faces = [[f[0], f[2], f[1]] for f in outward_faces]
        inv = check_closed_mesh_orientation({'op': 'mesh', 'vertices': verts, 'faces': inverted_faces})
        self.assertEqual(inv['status'], 'INVERTED')
        self.assertFalse(inv['outward'])

        open_mesh = {'op': 'mesh', 'vertices': verts[:3], 'faces': [[0, 1, 2]]}
        open_res = check_closed_mesh_orientation(open_mesh)
        self.assertEqual(open_res['status'], 'NOT_SUPPORTED')

    def test_domain_materiality_and_local_blender_probe(self):
        for domain in DOMAIN_DIRECTOR_PROFILES:
            plan = plan_domain_materiality(domain, ['chassis', 'core', 'optics', 'fasteners'])
            self.assertEqual(plan['domain'], domain)
            self.assertGreaterEqual(plan['distinct_materials'], 3)
            self.assertIn('hero', plan['camera_views'])

        probe = probe_local_blender()
        self.assertIn(probe['status'], ('AVAILABLE', 'DEPENDENCY_REQUIRED', 'RECOVERABLE_ERROR'))


if __name__ == '__main__':
    unittest.main()
