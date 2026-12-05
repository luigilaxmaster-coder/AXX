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
    ):
        self._executor = action_executor
        self._broker_guard = broker_guard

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
