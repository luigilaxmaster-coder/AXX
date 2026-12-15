"""Local Motor router separating planner intent, target grounding, and guarded execution.

Follows DeskDive's motor separation without creating a second input controller:
UIA semantic pointing -> local OCR -> optional hardware-gated visual grounder ->
validated HyperdriveActionSpec for Guardian / REFLEX / ActionExecutor.
"""
from __future__ import annotations

from typing import Any, Callable

from .hyperdrive_contract import build_action_spec
from .smart_pointing import resolve_semantic_target


class LocalMotorRouter:
    """Resolve visual/semantic targets into validated Hyperdrive action specs."""

    def __init__(self, *, governor: Any = None):
        self.governor = governor
        self._grounders: dict[str, dict[str, Any]] = {}

    def register_grounder(
        self,
        name: str,
        fn: Callable[..., dict[str, Any]],
        *,
        required_vram_mb: int = 0,
        requires_cuda: bool = False,
        license_ok: bool = True,
        trust_remote_code: bool = False,
    ) -> None:
        if trust_remote_code:
            raise ValueError('No se registran motores locales con trust_remote_code=True sin revisión explícita.')
        if not license_ok:
            raise ValueError('Licencia del modelo motor no aprobada para registro.')
        self._grounders[str(name)] = {
            'name': str(name),
            'fn': fn,
            'required_vram_mb': max(0, int(required_vram_mb)),
            'requires_cuda': bool(requires_cuda),
        }

    def can_run_grounder(self, name: str, *, active_models: tuple[str, ...] = ()) -> tuple[bool, str]:
        entry = self._grounders.get(name)
        if not entry:
            return False, 'GROUNDER_NOT_REGISTERED'
        if self.governor is not None and hasattr(self.governor, 'evaluate_vram_admission'):
            adm = self.governor.evaluate_vram_admission(
                entry['required_vram_mb'],
                requires_cuda=entry['requires_cuda'],
                active_models=active_models,
            )
            if not adm.get('allowed', False):
                return False, str(adm.get('reason') or 'VRAM_OR_HARDWARE_BLOCKED')
        return True, 'ok'

    def resolve_and_build(
        self,
        *,
        goal: str,
        action_type: str,
        target_query: str,
        observed_window: dict[str, Any],
        ocr_lines: list[dict[str, Any]] | None = None,
        ocr_transform: dict[str, Any] | None = None,
        grounder_name: str | None = None,
        image_authorized: bool = False,
        frame_bytes: bytes | None = None,
        active_models: tuple[str, ...] = (),
        expected_effect: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        obs = (observed_window or {}).get('observation') or {}
        if not obs.get('observation_id') or not obs.get('window_id') or not obs.get('pid'):
            raise ValueError('Se requiere una observación vigente con window_id y pid.')

        # 1. Deterministic semantic cascade first (UIA -> local OCR, 0 LLM/VLM calls)
        pointing = resolve_semantic_target(
            observed_window,
            target_query,
            ocr_lines=ocr_lines,
            ocr_transform=ocr_transform,
            allow_visual_grounding=True,
        )
        if pointing['status'] == 'found':
            spec = build_action_spec(
                tier='fast',
                goal=goal,
                observation_id=str(obs['observation_id']),
                window_identity={'window_id': int(obs['window_id']), 'pid': int(obs['pid'])},
                preconditions=['authorized_window', 'observation_fresh'],
                target={
                    'control_id': pointing.get('control_id'),
                    'label': pointing.get('label'),
                    'x': pointing['point']['x'],
                    'y': pointing['point']['y'],
                    'bounds': pointing.get('bounds'),
                },
                action={'action': action_type, 'x': pointing['point']['x'], 'y': pointing['point']['y']},
                expected_effect=expected_effect or {'kind': 'semantic_or_os_check'},
                motor_source='uia' if pointing['source'] == 'uia' else 'ocr',
                evidence={
                    'model_calls': 0,
                    'pointing_source': pointing['source'],
                    'guard_path': 'Guardian->REFLEX->ActionExecutor',
                },
            )
            return {'status': 'ready', 'spec': spec, 'pointing': pointing, 'overlay_annotation': pointing['overlay_annotation']}

        if pointing['status'] in ('ambiguous', 'disabled', 'offscreen'):
            return {'status': 'abstained', 'reason': pointing['reason'], 'pointing': pointing, 'spec': None}

        # 2. Optional local specialized motor (only if explicitly registered, authorized, and fits VRAM/hardware)
        if grounder_name:
            allowed, reason = self.can_run_grounder(grounder_name, active_models=active_models)
            if not allowed:
                return {'status': 'blocked_hardware', 'reason': reason, 'pointing': pointing, 'spec': None}
            if not image_authorized or not frame_bytes:
                return {'status': 'needs_image_authorization', 'reason': 'IMAGE_AUTHORIZATION_REQUIRED', 'pointing': pointing, 'spec': None}
            proposal = self._grounders[grounder_name]['fn'](frame_bytes, target_query, obs)
            if not isinstance(proposal, dict) or proposal.get('status') != 'selected' or not proposal.get('point'):
                return {'status': 'abstained', 'reason': (proposal or {}).get('status', 'not_found'), 'pointing': pointing, 'spec': None}
            pt = proposal['point']
            spec = build_action_spec(
                tier='intelligent',
                goal=goal,
                observation_id=str(obs['observation_id']),
                window_identity={'window_id': int(obs['window_id']), 'pid': int(obs['pid'])},
                preconditions=['authorized_window', 'observation_fresh', 'image_authorized'],
                target={'label': target_query, 'x': int(pt['x']), 'y': int(pt['y'])},
                action={'action': action_type, 'x': int(pt['x']), 'y': int(pt['y'])},
                expected_effect=expected_effect or {'kind': 'semantic_or_os_check'},
                motor_source='local_motor',
                evidence={
                    'model_calls': 1,
                    'grounder': grounder_name,
                    'confidence': float(proposal.get('confidence', 0.0)),
                    'guard_path': 'Guardian->REFLEX->ActionExecutor',
                },
            )
            return {'status': 'ready', 'spec': spec, 'pointing': pointing, 'proposal': proposal}

        return {'status': 'needs_visual_grounding', 'reason': pointing['reason'], 'pointing': pointing, 'spec': None}
