"""CUA real-effects adapter routed strictly through ActionExecutor and physical input broker.

Safety & compatibility invariants:
- No silent fallback from background_uia to foreground.
- Every mutation validates preconditions and verifies postconditions independently.
- Explicit capability matrix by application class and execution mode.
- Bounded focus-return with timeout to prevent native focus hangs.
"""
from __future__ import annotations

import time
from typing import Any, Callable

SUPPORTED_ACTIONS = frozenset({'click', 'type', 'scroll', 'select', 'menu', 'hotkey', 'drag', 'window_focus'})
EXECUTION_MODES = frozenset({'foreground', 'background_uia', 'sandbox_vm'})

# Real compatibility matrix (never claims universal control)
COMPATIBILITY_MATRIX: dict[str, dict[str, set[str]]] = {
    'wpf_native': {
        'foreground': {'click', 'type', 'scroll', 'select', 'menu', 'hotkey', 'drag', 'window_focus'},
        'background_uia': {'click', 'type', 'select'},
        'sandbox_vm': {'click', 'type', 'scroll', 'select', 'menu', 'hotkey', 'drag', 'window_focus'},
    },
    'win32_standard': {
        'foreground': {'click', 'type', 'scroll', 'select', 'menu', 'hotkey', 'drag', 'window_focus'},
        'background_uia': {'click', 'type', 'select'},
        'sandbox_vm': {'click', 'type', 'scroll', 'select', 'menu', 'hotkey', 'drag', 'window_focus'},
    },
    'chromium_browser': {
        'foreground': {'click', 'type', 'scroll', 'select', 'hotkey', 'drag', 'window_focus'},
        'background_uia': set(),  # Chromium DOM requires foreground or CDP/sandbox, never silent fallback
        'sandbox_vm': {'click', 'type', 'scroll', 'select', 'hotkey', 'drag', 'window_focus'},
    },
    'unknown_canvas': {
        'foreground': {'click', 'scroll', 'hotkey', 'drag', 'window_focus'},
        'background_uia': set(),
        'sandbox_vm': {'click', 'scroll', 'hotkey', 'drag', 'window_focus'},
    },
}


class CUAEffectsAdapter:
    def __init__(
        self,
        *,
        action_executor: Callable[[dict[str, Any]], dict[str, Any]],
        broker_guard: Callable[[str], bool] | None = None,
        isolated_sandbox_available: bool = False,
    ):
        self._executor = action_executor
        self._broker_guard = broker_guard
        self._isolated_sandbox_available = bool(isolated_sandbox_available)

    def platform_capability_manifest(self) -> dict[str, Any]:
        """Explicit Windows CUA capability manifest; never claims isolated VM/sandbox unless verified."""
        return {
            'platform': 'windows',
            'modes': {
                'OBSERVE': {'supported': True, 'mutates_desktop': False, 'requires_window_grant': True},
                'BACKGROUND': {
                    'supported': True,
                    'app_classes': ['wpf_native', 'win32_standard'],
                    'unsupported_app_classes': ['chromium_browser', 'unknown_canvas'],
                    'silent_foreground_fallback': False,
                },
                'FOREGROUND': {
                    'supported': True,
                    'requires_exclusive_cursor_lease': True,
                    'requires_explicit_approval': True,
                    'supports_preemption': True,
                },
                'ISOLATED': {
                    'supported': self._isolated_sandbox_available,
                    'status': 'AVAILABLE' if self._isolated_sandbox_available else 'UNAVAILABLE_FAIL_CLOSED',
                    'reason': None if self._isolated_sandbox_available else 'No verified Windows VM/sandbox runtime provisioned',
                },
            },
            'universal_background_cursor_claimed': False,
        }

    @staticmethod
    def validate_window_observation(observation: dict[str, Any], expected: dict[str, Any], *, max_age_s: float = 5.0) -> dict[str, Any]:
        """Verify window-bound observation identity and freshness; prevents cross-window overlay/action drift."""
        for field in ('window_id', 'pid', 'process_started'):
            if observation.get(field) is None or observation.get(field) != expected.get(field):
                return {'valid': False, 'state': 'UNKNOWN', 'reason': f'WINDOW_IDENTITY_MISMATCH:{field}'}
        if not observation.get('image_sha256'):
            return {'valid': False, 'state': 'needs_context', 'reason': 'MISSING_CAPTURE_HASH'}
        if not isinstance(observation.get('window_bounds'), dict):
            return {'valid': False, 'state': 'needs_context', 'reason': 'MISSING_WINDOW_BOUNDS'}
        observed_at = observation.get('observed_at')
        if observed_at is not None and (time.time() - float(observed_at)) > max_age_s:
            return {'valid': False, 'state': 'UNKNOWN', 'reason': 'STALE_OBSERVATION'}
        if observation.get('occluded') is True:
            return {'valid': False, 'state': 'WAITING_USER', 'reason': 'WINDOW_OCCLUDED'}
        return {'valid': True, 'state': 'OBSERVED', 'window_id': observation['window_id'], 'pid': observation['pid']}

    @staticmethod
    def is_supported(app_class: str, mode: str, action: str) -> bool:
        if mode not in EXECUTION_MODES or action not in SUPPORTED_ACTIONS:
            return False
        matrix = COMPATIBILITY_MATRIX.get(app_class, COMPATIBILITY_MATRIX['unknown_canvas'])
        return action in matrix.get(mode, set())

    def dispatch(
        self,
        *,
        action: str,
        app_class: str,
        mode: str,
        target: dict[str, Any],
        authorization_token: str,
        precondition: Callable[[], bool],
        postcondition: Callable[[], bool],
        restore_focus: Callable[[float], bool] | None = None,
        focus_return_timeout_s: float = 1.5,
    ) -> dict[str, Any]:
        if not authorization_token:
            raise PermissionError('CUA_EFFECT_UNAUTHORIZED: explicit authorization_token is required')
        if mode == 'sandbox_vm' and not self._isolated_sandbox_available:
            raise RuntimeError('ISOLATED_MODE_UNAVAILABLE: sandbox_vm fails closed when no verified VM/sandbox is provisioned')
        if not self.is_supported(app_class, mode, action):
            raise ValueError(
                f'NO_SILENT_BACKGROUND_FALLBACK: action={action} is unsupported for app_class={app_class} in mode={mode}'
            )
        if mode == 'foreground' and self._broker_guard is not None and not self._broker_guard(authorization_token):
            raise RuntimeError('PHYSICAL_INPUT_BROKER_BUSY: human input or another owner holds the input broker')
        if not precondition():
            raise RuntimeError('CUA_PRECONDITION_FAILED: target state or window identity changed before dispatch')

        started = time.perf_counter()
        exec_receipt = self._executor({
            'action': action,
            'app_class': app_class,
            'mode': mode,
            'target': target,
            'authorization_token': authorization_token,
        })
        post_ok = bool(postcondition())
        focus_restored = None
        if mode == 'foreground' and restore_focus is not None:
            focus_restored = bool(restore_focus(focus_return_timeout_s))

        return {
            'ok': bool(exec_receipt.get('delivered')) and post_ok,
            'action': action,
            'app_class': app_class,
            'mode': mode,
            'delivered': bool(exec_receipt.get('delivered')),
            'postcondition_verified': post_ok,
            'focus_restored': focus_restored,
            'duration_ms': round((time.perf_counter() - started) * 1000.0, 2),
            'executor_receipt': exec_receipt,
        }
