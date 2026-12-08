"""Tests for Creative Studio (S-011) and Magic Pen Scientific Solvers (D-002 / D-007)."""
from __future__ import annotations

import base64
import io
import math
import os
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from backend.agents.creative_studio import (
    ArtifactStore,
    BudgetGuardError,
    CreativeRouteError,
    CreativeStudioService,
    CredentialRequiredError,
    PaymentApprovalRequiredError,
    PermissionGuardError,
    select_modality_route,
)
from backend.spatial.generation_presets import methodology_candidate
from backend.spatial.scientific_solvers import (
    SIMULATION_DISCIPLINES,
    SimulationContractError,
    SolverSingularityError,
    solve_cfd_channel_2d,
    solve_educational_approximation,
    solve_fem_truss_2d,
    solve_kinematic_linkage,
    validate_simulation_output,
)


def _sample_png_bytes(width: int = 32, height: int = 32, rgb: tuple[int, int, int] = (40, 120, 210)) -> bytes:
    img = Image.new('RGB', (width, height), rgb)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


class TestCreativeStudio(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix='axx-creative-test-')
        self.root = Path(self._tmp.name)
        self.service = CreativeStudioService(self.root)

    def tearDown(self) -> None:
        self.service.artifacts.close()
        self._tmp.cleanup()

    def test_permission_guard_blocks_unapproved_operations(self) -> None:
        with self.assertRaises(PermissionGuardError) as tex_ctx:
            self.service.texture_map(approved=False)
        self.assertEqual(tex_ctx.exception.code, 'APPROVAL_REQUIRED')

        with self.assertRaises(PermissionGuardError) as vid_ctx:
            self.service.video_generate(approved=False)
        self.assertEqual(vid_ctx.exception.code, 'APPROVAL_REQUIRED')

        with self.assertRaises(PermissionGuardError) as img_ctx:
            self.service.image_generate(prompt='robot', approved=False)
        self.assertEqual(img_ctx.exception.code, 'APPROVAL_REQUIRED')

    def test_router_never_fakes_image_video_with_llm_and_enforces_paid_and_budget(self) -> None:
        llm_only = [{'name': 'local_ollama_chat', 'kind': 'ollama', 'modalities': ['text_chat'], 'paid': False}]
        with self.assertRaises(CreativeRouteError) as llm_ctx:
            select_modality_route(llm_only, 'image_generate', budget_usd=5.0, allow_paid=True)
        self.assertEqual(llm_ctx.exception.code, 'NO_ROUTE_AVAILABLE')

        paid_providers = [
            {
                'name': 'openai_images',
                'kind': 'openai_images',
                'modalities': ['image_generate'],
                'paid': True,
                'estimated_cost_usd': 0.04,
                'api_key_env': 'OPENAI_API_KEY',
            }
        ]
        with self.assertRaises(PaymentApprovalRequiredError) as pay_ctx:
            select_modality_route(paid_providers, 'image_generate', budget_usd=1.0, allow_paid=False)
        self.assertEqual(pay_ctx.exception.code, 'PAYMENT_APPROVAL_REQUIRED')

        with self.assertRaises(BudgetGuardError) as bud_ctx:
            select_modality_route(paid_providers, 'image_generate', budget_usd=0.01, allow_paid=True)
        self.assertEqual(bud_ctx.exception.code, 'BUDGET_EXCEEDED')

        route = select_modality_route(paid_providers, 'image_generate', budget_usd=0.25, allow_paid=True)
        self.assertEqual(route['provider_id'], 'openai_images')
        self.assertTrue(route['is_paid'])

        local_route = select_modality_route(None, 'texture_map', budget_usd=0.0, allow_paid=False)
        self.assertFalse(local_route['is_paid'])
        self.assertEqual(local_route['estimated_cost_usd'], 0.0)

    def test_cloud_image_and_video_fail_closed_without_grants_or_credentials(self) -> None:
        old_openai = os.environ.pop('OPENAI_API_KEY', None)
        old_gemini = os.environ.pop('GEMINI_API_KEY', None)
        try:
            # Missing allow_paid -> PAYMENT_APPROVAL_REQUIRED
            with self.assertRaises(PaymentApprovalRequiredError):
                self.service.image_generate(
                    prompt='turbine cross section',
                    approved=True,
                    allow_paid=False,
                    budget_usd=1.0,
                    preferred_provider='openai_images',
                )

            # Missing provider_authorized / budget_approved -> PAYMENT_APPROVAL_REQUIRED
            with self.assertRaises(PaymentApprovalRequiredError):
                self.service.image_generate(
                    prompt='turbine cross section',
                    approved=True,
                    allow_paid=True,
                    provider_authorized=False,
                    budget_approved=True,
                    budget_usd=1.0,
                    preferred_provider='openai_images',
                )

            # Exceeds budget -> BUDGET_EXCEEDED
            with self.assertRaises(BudgetGuardError):
                self.service.video_generate(
                    prompt='camera orbit',
                    backend='cloud',
                    preferred_provider='google_veo',
                    approved=True,
                    allow_paid=True,
                    provider_authorized=True,
                    budget_approved=True,
                    budget_usd=0.05,
                )

            # All flags True, but missing API key -> CREDENTIAL_REQUIRED
            with self.assertRaises(CredentialRequiredError) as cred_ctx:
                self.service.image_generate(
                    prompt='turbine cross section',
                    approved=True,
                    allow_paid=True,
                    provider_authorized=True,
                    budget_approved=True,
                    budget_usd=1.0,
                    preferred_provider='openai_images',
                )
            self.assertEqual(cred_ctx.exception.code, 'CREDENTIAL_REQUIRED')
        finally:
            if old_openai is not None:
                os.environ['OPENAI_API_KEY'] = old_openai
            if old_gemini is not None:
                os.environ['GEMINI_API_KEY'] = old_gemini

    def test_cloud_image_authorized_dry_run_and_mock_transport_artifact_registration(self) -> None:
        png_bytes = _sample_png_bytes(48, 48, (18, 90, 160))
        captured_requests: list[dict] = []

        def fake_transport(req_spec: dict) -> bytes:
            captured_requests.append(req_spec)
            return png_bytes

        svc = CreativeStudioService(
            self.root / 'cloud_ws',
            vault={'OPENAI_API_KEY': 'sk-test-authorized-only-in-memory'},
            http_dispatcher=fake_transport,
        )
        try:
            dry = svc.image_generate(
                prompt='industrial gearbox cutaway',
                width=512,
                height=512,
                approved=True,
                allow_paid=True,
                provider_authorized=True,
                budget_approved=True,
                budget_usd=0.50,
                preferred_provider='openai_images',
                dry_run=True,
            )
            self.assertEqual(dry['status'], 'prepared_request_only')
            self.assertEqual(dry['request']['headers']['Authorization'], '[REDACTED]')
            self.assertEqual(len(captured_requests), 0)

            res = svc.image_generate(
                prompt='industrial gearbox cutaway',
                width=48,
                height=48,
                output_stem='cloud_mock_gearbox',
                approved=True,
                allow_paid=True,
                provider_authorized=True,
                budget_approved=True,
                budget_usd=0.50,
                preferred_provider='openai_images',
                dry_run=False,
            )
            self.assertEqual(res['status'], 'completed')
            self.assertEqual(len(captured_requests), 1)
            art = res['artifact']
            self.assertEqual(art['mime_type'], 'image/png')
            self.assertGreater(art['byte_count'], 0)
            verified = svc.artifacts.verify(art['artifact_id'])
            self.assertTrue(verified['verified'])
            with Image.open(art['path']) as img:
                self.assertEqual(img.size, (48, 48))
        finally:
            svc.artifacts.close()

    def test_local_pbr_texture_map_and_artifact_store_readback(self) -> None:
        res = self.service.texture_map(
            material='brushed_metal',
            size=64,
            seed=7,
            output_stem='steel_brush',
            approved=True,
        )
        self.assertEqual(res['status'], 'completed')
        self.assertEqual(set(res['maps'].keys()), {'albedo', 'normal', 'roughness'})
        for ch_name, record in res['maps'].items():
            ver = self.service.artifacts.verify(record['artifact_id'])
            self.assertTrue(ver['verified'], f'{ch_name} failed SHA-256 readback')
            self.assertGreater(record['byte_count'], 64)
            with Image.open(record['path']) as img:
                self.assertEqual(img.format, 'PNG')
                self.assertEqual(img.size, (64, 64))
                if ch_name == 'normal':
                    arr = np.asarray(img)
                    self.assertTrue(np.all(arr[..., 2] >= 128), 'Tangent normal Z channel must point outward')

    def test_local_image_edit_and_storyboard_render(self) -> None:
        src_path = self.root / 'input_frame.png'
        src_path.write_bytes(_sample_png_bytes(64, 64, (80, 140, 200)))

        edited = self.service.image_edit(
            source_path=src_path,
            operations=[
                {'op': 'resize', 'width': 96, 'height': 72},
                {'op': 'contrast', 'factor': 1.25},
                {'op': 'tint', 'rgb': [255, 160, 80], 'strength': 0.2},
                {'op': 'caption', 'text': 'AXX Studio Frame'},
            ],
            output_stem='edited_frame',
            approved=True,
        )
        art = edited['artifact']
        self.assertTrue(self.service.artifacts.verify(art['artifact_id'])['verified'])
        with Image.open(art['path']) as img:
            self.assertEqual(img.size, (96, 72))

        sb = self.service.storyboard_render(
            panels=[
                {'title': 'Establishing', 'caption': 'Wide view', 'camera': 'wide'},
                {'title': 'Detail', 'caption': 'Zoom rotor', 'camera': 'closeup'},
                {'title': 'Cutaway', 'caption': 'Section view', 'camera': 'ortho', 'image_path': art['path']},
            ],
            title='Turbofan Sequence',
            columns=2,
            panel_size=(160, 90),
            output_stem='turbofan_sb',
            export_panel_frames=True,
            approved=True,
        )
        self.assertTrue(self.service.artifacts.verify(sb['artifact']['artifact_id'])['verified'])
        self.assertEqual(len(sb['panel_frames']), 3)
        for frame in sb['panel_frames']:
            self.assertTrue(self.service.artifacts.verify(frame['artifact_id'])['verified'])

    def test_local_video_generate_ffmpeg_cv2_and_blender(self) -> None:
        # 1. Deterministic storyboard animation via ffmpeg
        res_ff = self.service.video_generate(
            storyboard_panels=[
                {'title': 'Shot 1', 'caption': 'Start'},
                {'title': 'Shot 2', 'caption': 'Mid'},
            ],
            backend='ffmpeg',
            fps=8,
            frame_duration_frames=4,
            width=160,
            height=120,
            output_stem='anim_ffmpeg',
            approved=True,
        )
        self.assertEqual(res_ff['encoder_backend'], 'ffmpeg:libx264')
        self.assertTrue(self.service.artifacts.verify(res_ff['artifact']['artifact_id'])['verified'])
        cap = cv2.VideoCapture(res_ff['artifact']['path'])
        try:
            self.assertTrue(cap.isOpened())
            ok, frame = cap.read()
            self.assertTrue(ok)
            self.assertEqual(frame.shape[:2], (120, 160))
        finally:
            cap.release()

        # 2. Explicit cv2.VideoWriter backend
        res_cv = self.service.video_generate(
            backend='cv2',
            fps=8,
            frame_duration_frames=3,
            width=160,
            height=120,
            output_stem='anim_cv2',
            approved=True,
        )
        self.assertEqual(res_cv['encoder_backend'], 'cv2:mp4v')
        self.assertTrue(self.service.artifacts.verify(res_cv['artifact']['artifact_id'])['verified'])

        # 3. Headless Blender 4.5 turntable render when installed
        blender_exe = Path(r'C:\Program Files\Blender Foundation\Blender 4.5\blender.exe')
        if blender_exe.is_file():
            res_bl = self.service.video_generate(
                backend='blender',
                fps=8,
                frame_duration_frames=4,
                width=160,
                height=120,
                output_stem='anim_blender',
                approved=True,
            )
            self.assertIn('blender', res_bl['encoder_backend'])
            self.assertTrue(self.service.artifacts.verify(res_bl['artifact']['artifact_id'])['verified'])


class TestScientificSolvers(unittest.TestCase):
    def test_fem_truss_2d_equilibrium_residual_and_safety_factor(self) -> None:
        # Symmetric 3-bar triangle truss under 10 kN downward load at apex node 2
        res = solve_fem_truss_2d(
            nodes=[(0.0, 0.0), (2.0, 0.0), (1.0, 1.0)],
            elements=[
                {'n1': 0, 'n2': 1, 'area_m2': 1.0e-4, 'E_pa': 200.0e9, 'label': 'bottom_chord'},
                {'n1': 0, 'n2': 2, 'area_m2': 1.0e-4, 'E_pa': 200.0e9, 'label': 'left_strut'},
                {'n1': 1, 'n2': 2, 'area_m2': 1.0e-4, 'E_pa': 200.0e9, 'label': 'right_strut'},
            ],
            loads={2: (0.0, -10_000.0)},
            supports={0: 'pin', 1: 'roller_x'},
            default_yield_strength_pa=250.0e6,
        )
        self.assertEqual(res['discipline'], 'fem_static_linear')
        self.assertEqual(res['verification_level'], 'verified_numerical_fem')
        self.assertTrue(res['is_engineering_verified'])
        self.assertTrue(res['convergence']['converged'])
        self.assertLess(res['residual_norm'], 1.0e-8)
        self.assertLess(res['convergence']['global_equilibrium_residual'], 1.0e-8)

        # Analytical checks: reactions = +5000 N vertical at nodes 0 & 1
        self.assertAlmostEqual(res['reaction_forces_n'][0][1], 5000.0, places=4)
        self.assertAlmostEqual(res['reaction_forces_n'][1][1], 5000.0, places=4)

        # Bottom chord tension = +50 MPa; diagonal struts compression = -50*sqrt(2) MPa
        stresses = {e['label']: e['axial_stress_pa'] for e in res['element_results']}
        self.assertAlmostEqual(stresses['bottom_chord'], 50.0e6, delta=10.0)
        self.assertAlmostEqual(stresses['left_strut'], -50.0e6 * math.sqrt(2.0), delta=10.0)
        self.assertAlmostEqual(stresses['right_strut'], -50.0e6 * math.sqrt(2.0), delta=10.0)

        expected_sf = 250.0e6 / (50.0e6 * math.sqrt(2.0))
        self.assertAlmostEqual(res['min_safety_factor'], expected_sf, places=4)
        validate_simulation_output(res, claimed_discipline='fem_static_linear', require_engineering_verified=True)

    def test_fem_truss_2d_rejects_unstable_mechanism(self) -> None:
        # Only 2 constrained DOFs on a 2D truss -> rigid body rotation mechanism
        with self.assertRaises(SolverSingularityError):
            solve_fem_truss_2d(
                nodes=[(0.0, 0.0), (1.0, 0.0)],
                elements=[{'n1': 0, 'n2': 1, 'area_m2': 1e-4, 'E_pa': 200e9}],
                loads={1: (0.0, -100.0)},
                supports={0: 'pin'},
            )

    def test_cfd_channel_2d_reynolds_and_convergence(self) -> None:
        res = solve_cfd_channel_2d(
            nx=41,
            ny=21,
            length_m=1.0,
            height_m=0.2,
            inlet_velocity_ms=0.1,
            density_kg_m3=1.2,
            kinematic_viscosity_m2_s=1.0e-3,
            mode='channel',
            tol=1.0e-5,
            max_iters=1200,
        )
        self.assertEqual(res['discipline'], 'cfd_incompressible_2d')
        self.assertEqual(res['verification_level'], 'verified_numerical_cfd')
        self.assertTrue(res['is_engineering_verified'])
        self.assertTrue(res['converged'])
        self.assertAlmostEqual(res['reynolds_number'], 20.0, places=6)
        self.assertLessEqual(res['residual_l2'], 1.0e-5)
        self.assertGreater(res['pressure_drop_pa'], 0.0)
        self.assertAlmostEqual(res['max_velocity_ms'], 0.15, delta=0.015)
        validate_simulation_output(res, claimed_discipline='cfd_incompressible_2d', require_engineering_verified=True)

    def test_kinematics_and_educational_never_masquerade_as_fem_or_cfd(self) -> None:
        self.assertEqual(
            set(SIMULATION_DISCIPLINES.keys()),
            {'kinematic_ideal', 'educational_approximation', 'fem_static_linear', 'cfd_incompressible_2d'},
        )
        kin = solve_kinematic_linkage(link_lengths_m=[0.5, 0.3], joint_angles_rad=[0.0, math.pi / 2.0])
        self.assertEqual(kin['discipline'], 'kinematic_ideal')
        self.assertEqual(kin['verification_level'], 'unverified_kinematics_only')
        self.assertFalse(kin['is_engineering_verified'])
        self.assertAlmostEqual(kin['end_effector_xy_m'][0], 0.5, places=6)
        self.assertAlmostEqual(kin['end_effector_xy_m'][1], 0.3, places=6)

        validate_simulation_output(kin, claimed_discipline='kinematic_ideal', require_engineering_verified=False)
        with self.assertRaises(SimulationContractError):
            validate_simulation_output(kin, claimed_discipline='fem_static_linear')
        with self.assertRaises(SimulationContractError):
            validate_simulation_output(kin, require_engineering_verified=True)

        edu = solve_educational_approximation(
            concept='cantilever_tip_deflection',
            inputs={'load_n': 100.0, 'length_m': 1.0, 'E_pa': 200e9, 'moment_of_inertia_m4': 1e-8},
        )
        self.assertEqual(edu['verification_level'], 'educational_approximation_only')
        self.assertFalse(edu['is_engineering_verified'])
        with self.assertRaises(SimulationContractError):
            validate_simulation_output(edu, claimed_discipline='fem_static_linear')
        with self.assertRaises(SimulationContractError):
            validate_simulation_output(edu, require_engineering_verified=True)

    def test_omni_professional_candidate_remains_inactive(self) -> None:
        omni = methodology_candidate(version=12)
        self.assertEqual(omni['name'], 'MAGIC PEN — OMNI PROFESSIONAL')
        self.assertEqual(omni['state'], 'candidate')
        self.assertFalse(omni['default'])


if __name__ == '__main__':
    unittest.main()
