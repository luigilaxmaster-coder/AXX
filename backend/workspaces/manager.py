"""Background Interaction Router & Real Event-Correlated Virtual Cursor Telemetry (PR-15 & PR-16 / PC-01..PC-05 / I-10).

Enforces Invariants:
- PC-01..PC-05: Routes interaction through strict preference hierarchy:
  1. direct_api
  2. isolated_browser
  3. uia_background (with composite window identity verification and zero silent SendInput fallback)
  4. isolated_vm
  5. host_foreground (gated by AttentionGuardian + active host_input lease)
- I-10: Virtual cursor telemetry frames MUST correlate with a real registered tool/action event
  ('tool.dispatched', 'tool.progress', 'tool.completed'); decorative or unbacked cursor movements are rejected.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any

from backend.workspaces.browser_sessions import BrowserSessionManager
from backend.workspaces.focus_guard import AttentionGuardian, PhysicalFocusProhibitedError
from backend.workspaces.leases import ResourceLeaseManager, verify_window_identity
from backend.workspaces.vm_provider import IsolatedVMProvider

ALLOWED_CURSOR_EVENT_TYPES = frozenset({'tool.dispatched', 'tool.progress', 'tool.completed'})
ALLOWED_UIA_PATTERNS = frozenset({'InvokePattern', 'ValuePattern', 'TogglePattern', 'SelectionItemPattern', 'ExpandCollapsePattern'})


class FabricatedCursorTelemetryError(ValueError):
    """Raised when a virtual cursor frame is emitted without a real verified tool execution event (I-10)."""


class VirtualCursorTelemetryService:
    """Tracks and validates virtual cursor telemetry strictly correlated to real tool execution events (I-10).

    Frames are immutable, monotonically sequenced and bounded; the frontend polls with ``poll(since_seq)``
    for backpressure (client acknowledges by advancing its cursor sequence). No decorative movement can be
    emitted: every frame requires a registered real tool event, finite coordinates and a surface identity.
    """

    MAX_REGISTERED_EVENTS = 4096
    MAX_CURSOR_FRAMES = 4096
    MAX_POLL_LIMIT = 128

    def __init__(self):
        self._lock = threading.RLock()
        self._seq = 0
        self.registered_tool_events: dict[str, dict[str, Any]] = {}
        self.cursor_frames: list[dict[str, Any]] = []

    def register_real_tool_event(
        self,
        *,
        event_id: str,
        event_type: str,
        run_id: str,
        agent_id: str,
        workspace_id: str,
        fencing_token: int,
        lease_id: str | None = None,
        observation_id: str | None = None,
    ) -> dict[str, Any]:
        if event_type not in ALLOWED_CURSOR_EVENT_TYPES:
            raise FabricatedCursorTelemetryError(
                f'Virtual cursor telemetry can only bind to {sorted(ALLOWED_CURSOR_EVENT_TYPES)}, got {event_type!r}'
            )
        if not isinstance(event_id, str) or not 1 <= len(event_id) <= 240:
            raise FabricatedCursorTelemetryError('Virtual cursor event_id is required')
        if not isinstance(agent_id, str) or not agent_id.strip():
            agent_id = 'AXX'
        if not isinstance(workspace_id, str) or not workspace_id.strip():
            workspace_id = 'local'
        if not isinstance(run_id, str) or not run_id.strip():
            run_id = 'local'
        if type(fencing_token) is not int or fencing_token < 0:
            raise FabricatedCursorTelemetryError('Virtual cursor fencing_token must be a non-negative integer')
        record = {
            'event_id': event_id,
            'event_type': event_type,
            'run_id': run_id[:200],
            'agent_id': agent_id.strip()[:120],
            'workspace_id': workspace_id.strip()[:200],
            'fencing_token': int(fencing_token),
            'lease_id': None if lease_id is None else str(lease_id)[:300],
            'observation_id': None if observation_id is None else str(observation_id)[:240],
        }
        with self._lock:
            if event_id not in self.registered_tool_events and len(self.registered_tool_events) >= self.MAX_REGISTERED_EVENTS:
                oldest = next(iter(self.registered_tool_events))
                self.registered_tool_events.pop(oldest, None)
            self.registered_tool_events[event_id] = record
        return record

    def emit_cursor_frame(
        self,
        *,
        cursor_id: str,
        correlating_event_id: str,
        surface_type: str,
        x: float,
        y: float,
        action_state: str,
        surface_width: int | None = None,
        surface_height: int | None = None,
    ) -> dict[str, Any]:
        """Emit a virtual cursor frame only if backed by a registered real tool event (I-10).

        ``surface_width``/``surface_height`` give the pixel space of ``x``/``y`` so a viewer can place the cursor
        on a scaled preview; without them the frame is listed but never drawn over a picture."""
        if not isinstance(cursor_id, str) or not 1 <= len(cursor_id) <= 200:
            raise FabricatedCursorTelemetryError('Virtual cursor cursor_id is required')
        if not isinstance(surface_type, str) or not 1 <= len(surface_type) <= 80:
            raise FabricatedCursorTelemetryError('Virtual cursor surface_type is required')
        if not isinstance(action_state, str) or not 1 <= len(action_state) <= 80:
            raise FabricatedCursorTelemetryError('Virtual cursor action_state is required')
        try:
            fx, fy = float(x), float(y)
        except (TypeError, ValueError) as exc:
            raise FabricatedCursorTelemetryError('Virtual cursor coordinates must be finite numbers') from exc
        if not (math.isfinite(fx) and math.isfinite(fy)) or abs(fx) > 1_000_000 or abs(fy) > 1_000_000:
            raise FabricatedCursorTelemetryError('Virtual cursor coordinates out of bounds')
        if (surface_width is None) != (surface_height is None):
            raise FabricatedCursorTelemetryError('Virtual cursor surface size needs both width and height')
        if surface_width is not None:
            if any(type(v) is not int or not 1 <= v <= 32768 for v in (surface_width, surface_height)):
                raise FabricatedCursorTelemetryError('Virtual cursor surface size must be positive integers')
            if not (0 <= fx < surface_width and 0 <= fy < surface_height):
                raise FabricatedCursorTelemetryError('Virtual cursor coordinates fall outside their surface')
        with self._lock:
            if not correlating_event_id or correlating_event_id not in self.registered_tool_events:
                raise FabricatedCursorTelemetryError(
                    f'Virtual cursor frame rejected (I-10): correlating_event_id={correlating_event_id!r} is not a real tool event'
                )
            ev = self.registered_tool_events[correlating_event_id]
            self._seq += 1
            frame = {
                'seq': self._seq,
                'cursor_id': cursor_id,
                'correlating_event_id': correlating_event_id,
                'event_type': ev['event_type'],
                'run_id': ev['run_id'],
                'agent_id': ev['agent_id'],
                'workspace_id': ev['workspace_id'],
                'fencing_token': ev['fencing_token'],
                'lease_id': ev.get('lease_id'),
                'observation_id': ev.get('observation_id'),
                'surface_type': surface_type,
                'x': fx,
                'y': fy,
                'action_state': action_state,
                'surface_width': surface_width,
                'surface_height': surface_height,
                'affects_physical_host_cursor': False,
                'ts_ms': int(time.time() * 1000),
            }
            if len(self.cursor_frames) >= self.MAX_CURSOR_FRAMES:
                self.cursor_frames = self.cursor_frames[-(self.MAX_CURSOR_FRAMES - 1):]
            self.cursor_frames.append(frame)
            return dict(frame)

    def recent_host(self, window_ms: int = 6000, limit: int = 8) -> list[dict[str, Any]]:
        """Latest real frame per agent on the owner's desktop (Space guest frames excluded), newest first.

        Feeds the click-through desktop overlay; ``state`` is ``working`` while the action runs and ``verified``
        once its postconditions passed. Nothing older than ``window_ms`` is returned."""
        cutoff = int(time.time() * 1000) - max(0, int(window_ms))
        latest: dict[str, dict[str, Any]] = {}
        with self._lock:
            for f in reversed(self.cursor_frames):
                if f['ts_ms'] < cutoff:
                    break
                if f['workspace_id'].startswith('space:') or f['agent_id'] in latest:
                    continue
                if f['surface_type'] not in ('desktop', 'screen', 'window'):
                    continue
                latest[f['agent_id']] = {
                    'agent_id': f['agent_id'], 'x': f['x'], 'y': f['y'], 'surface_type': f['surface_type'],
                    'action': f['action_state'], 'state': 'working' if f['event_type'] == 'tool.progress' else 'verified',
                    'seq': f['seq'], 'ts_ms': f['ts_ms'], 'event_id': f['correlating_event_id']}
                if len(latest) >= limit:
                    break
        return list(latest.values())

    def poll(self, since_seq: int | None = 0, limit: int = 64) -> dict[str, Any]:
        """Return frames after ``since_seq`` bounded by ``limit``; advancing next_seq acknowledges delivery."""
        if since_seq is None:
            since_seq = 0
        if type(since_seq) is not int or since_seq < 0:
            raise ValueError('since_seq must be a non-negative integer')
        if type(limit) is not int or not 1 <= limit <= self.MAX_POLL_LIMIT:
            raise ValueError(f'limit must be an integer between 1 and {self.MAX_POLL_LIMIT}')
        with self._lock:
            latest = self._seq
            pending = [dict(f) for f in self.cursor_frames if f['seq'] > since_seq]
            batch = pending[:limit]
            next_seq = batch[-1]['seq'] if batch else max(since_seq, latest)
            return {
                'frames': batch,
                'next_seq': next_seq,
                'latest_seq': latest,
                'dropped': max(0, len(pending) - len(batch)),
                'backpressure': len(pending) > limit,
                'max_frames': self.MAX_CURSOR_FRAMES,
            }


class BackgroundInteractionRouter:
    """Routes background computer-use actions across API, isolated browser, semantic UIA, isolated VM, and gated host input."""

    def __init__(
        self,
        *,
        lease_manager: ResourceLeaseManager,
        focus_guard: AttentionGuardian,
        browser_manager: BrowserSessionManager,
        vm_provider: IsolatedVMProvider,
        cursor_telemetry: VirtualCursorTelemetryService | None = None,
        cua_config_path=None,
    ):
        from backend.workspaces.cua_driver import CuaDriver
        self.cua_driver = CuaDriver(config_path=cua_config_path)
        self.lease_manager = lease_manager
        self.focus_guard = focus_guard
        self.browser_manager = browser_manager
        self.vm_provider = vm_provider
        self.cursor_telemetry = cursor_telemetry or VirtualCursorTelemetryService()

    def invoke_cua_admitted(self, *, owner_run_id, fencing_token, window_key, hwnd, pid,
                            control_id, postcondition, operation_id, cancelled):
        from backend.workspaces.window_identity import read_window_identity
        def validate():
            if cancelled.is_set():
                raise ValueError('Window operation cancelled')
            live = read_window_identity(hwnd)
            if live['pid'] != pid:
                raise ValueError('Window process changed')
            self.focus_guard.verify_background_window(owner_run_id=owner_run_id,
                fencing_token=fencing_token, window_key=window_key, live_window_info=live)
        validate()
        result = self.cua_driver.invoke(hwnd=hwnd, pid=pid, control_id=control_id,
            postcondition=postcondition, operation_key=operation_id, validate=validate, cancelled=cancelled)
        position = result.get('position') if isinstance(result, dict) else None
        if (isinstance(result, dict) and result.get('verified') is True
                and result.get('executed') is True and isinstance(position, dict)):
            try:
                px, py = float(position.get('x')), float(position.get('y'))
                event_id = 'cua:' + str(operation_id)[:200]
                self.cursor_telemetry.register_real_tool_event(
                    event_id=event_id, event_type='tool.dispatched', run_id=str(owner_run_id),
                    agent_id='CUA', workspace_id=str(window_key)[:200], fencing_token=int(fencing_token),
                    lease_id=str(window_key), observation_id=str(control_id))
                self.cursor_telemetry.emit_cursor_frame(
                    cursor_id='cua-' + str(operation_id)[:16], correlating_event_id=event_id,
                    surface_type='window', x=px, y=py, action_state='clicking')
            except (FabricatedCursorTelemetryError, TypeError, ValueError):
                pass
        return result

    def execute_uia_background_action(
        self,
        *,
        owner_run_id: str,
        fencing_token: int,
        leased_window_key: str,
        live_window_info: dict[str, Any],
        uia_pattern: str,
        control_id: str,
        value: Any = None,
        requires_physical_focus: bool = False,
        attempted_silent_sendinput_fallback: bool = False,
        foreground_policy: str = 'queue',
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        """Execute a semantic UIA action on a background window without stealing focus (PC-01, PC-03, PC-04)."""
        if attempted_silent_sendinput_fallback:
            raise PhysicalFocusProhibitedError(
                'Silent fallback from semantic UIA to physical SendInput is strictly prohibited (PC-04 / I-06)'
            )

        # 1. Verify window ResourceLease fencing token
        self.lease_manager.verify_fencing_token(
            resource_type='window',
            resource_key=leased_window_key,
            owner_run_id=owner_run_id,
            fencing_token=int(fencing_token),
        )

        # 2. Verify live window composite identity (hwnd + pid + process_start_ms + class_name) (PC-03)
        verify_window_identity(leased_window_key, live_window_info)

        # 3. If the control requires physical focus (cannot be driven via semantic UIA pattern),
        #    NEVER silently use SendInput; consult AttentionGuardian policy instead (PC-04).
        if requires_physical_focus or uia_pattern not in ALLOWED_UIA_PATTERNS:
            fg_eval = self.focus_guard.evaluate_foreground_request(
                foreground_policy=foreground_policy,
                owner_run_id=owner_run_id,
                fencing_token=None,
                approval_token=approval_token,
                attempted_silent_fallback=False,
            )
            return {
                'status': fg_eval['decision'],
                'executed': False,
                'channel': 'uia_background',
                'reason': fg_eval['reason'],
                'used_host_sendinput': False,
                'stole_foreground_focus': False,
            }

        # The legacy HTTP route accepts caller-supplied lease data and does not
        # carry a reviewed ActionExecutor operation. Never dispatch mutations here.
        # The Cua adapter remains unavailable for execution until that admission
        # contract is registered and wired through CommandService.
        return {
            'status': 'unsupported_mode',
            'executed': False,
            'reason': 'Cua mutation requires a reviewed ActionExecutor admission; no action was dispatched',
            'channel': 'uia_background',
            'window_key': leased_window_key,
            'uia_pattern': uia_pattern,
            'control_id': control_id,
            'value': value,
            'fencing_token': int(fencing_token),
            'used_host_sendinput': False,
            'stole_foreground_focus': False,
        }
