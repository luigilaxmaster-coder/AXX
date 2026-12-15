"""Hyperdrive interactive session lifecycle, Halt/barge-in control, and history compression.

Selectively adapts Spacedive's Halt semantics (Escape vs Mouse vs Typing, 3s trailing
transcript suppression, pending-call cancellation) and live correction flow onto AXX's
existing event hub and runtime state contract.
"""
from __future__ import annotations

import copy
import threading
import time
import uuid
from typing import Any


RUNTIME_STATES = (
    'idle',
    'listening',
    'observing',
    'interpreting',
    'executing',
    'verifying',
    'waiting_app',
    'escalating_model',
    'awaiting_permission',
    'paused',
    'recovering',
    'completed',
)
RUNTIME_STATE_SET = frozenset(RUNTIME_STATES)

RUNTIME_STATE_LABELS_ES = {
    'idle': 'En espera',
    'listening': 'Escuchando',
    'observing': 'Observando',
    'interpreting': 'Interpretando',
    'executing': 'Ejecutando',
    'verifying': 'Verificando',
    'waiting_app': 'Esperando aplicación',
    'escalating_model': 'Escalando modelo',
    'awaiting_permission': 'Requiriendo permiso',
    'paused': 'Pausado',
    'recovering': 'Recuperando',
    'completed': 'Completado',
}

HALT_REASONS = {
    'escape': {
        'message': 'El usuario presionó Escape para detener la operación.',
        'silences_audio': True,
    },
    'mouse': {
        'message': 'El usuario tomó el mouse; se detiene la entrada y se espera nueva instrucción.',
        'silences_audio': False,
    },
    'typing': {
        'message': 'El usuario comenzó a escribir; se detiene la entrada y se espera su instrucción.',
        'silences_audio': False,
    },
    'voice_barge_in': {
        'message': 'Interrupción por voz del usuario durante la ejecución.',
        'silences_audio': True,
    },
}


class HaltController:
    """Keep a stopped task stopped until genuine post-stop user intent arrives."""

    def __init__(self, *, transcript_delay_s: float = 3.0, clock=time.monotonic):
        self.transcript_delay_s = float(transcript_delay_s)
        self.clock = clock
        self.reason: str | None = None
        self.stopped_at: float = 0.0
        self.user_spoke_after_stop: bool = False
        self._cancelled_calls: dict[str, str] = {}

    @property
    def silences_audio(self) -> bool:
        return bool(self.reason and HALT_REASONS.get(self.reason, {}).get('silences_audio'))

    def stop(self, reason: str, active_call_ids: list[str] | tuple[str, ...] = (), *, now: float | None = None) -> dict[str, Any]:
        if reason not in HALT_REASONS:
            raise ValueError(f'Motivo de detención desconocido: {reason!r}')
        ts = self.clock() if now is None else float(now)
        self.reason = reason
        self.stopped_at = ts
        self.user_spoke_after_stop = False
        for cid in active_call_ids:
            if cid:
                self._cancelled_calls[str(cid)] = reason
        return {
            'reason': reason,
            'silences_audio': self.silences_audio,
            'cancelled_call_ids': list(active_call_ids),
            'stopped_at': ts,
        }

    def user_is_speaking(self) -> None:
        if self.reason is not None:
            self.user_spoke_after_stop = True

    def heard_words(self, *, now: float | None = None) -> bool:
        """Return True if words represent a new request (clearing halt), False if trailing noise."""
        if self.reason is None:
            return True
        ts = self.clock() if now is None else float(now)
        if self.user_spoke_after_stop or (ts - self.stopped_at) > self.transcript_delay_s:
            self.reason = None
            self.user_spoke_after_stop = False
            return True
        return False

    def end(self) -> None:
        self.reason = None
        self.user_spoke_after_stop = False

    def reason_for_call(self, call_id: str) -> str | None:
        return self._cancelled_calls.get(str(call_id)) or self.reason

    def acknowledge_calls(self, call_ids: list[str] | tuple[str, ...]) -> None:
        for cid in call_ids:
            self._cancelled_calls.pop(str(cid), None)


def compress_history(entries: list[dict[str, Any]], *, max_entries: int = 16) -> list[dict[str, Any]]:
    """Keep verified state transitions, errors, and corrections; drop bulky raw UI dumps."""
    if max_entries < 2:
        raise ValueError('max_entries debe ser >= 2')
    sanitized: list[dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        clean = {
            k: v for k, v in item.items()
            if k not in ('raw_controls', 'jpeg', 'image_base64', 'screenshot_bytes', 'raw_html')
        }
        if 'text' in clean and isinstance(clean['text'], str) and len(clean['text']) > 400:
            clean['text'] = clean['text'][:397] + '...'
        sanitized.append(clean)
    if len(sanitized) <= max_entries:
        return sanitized
    priority_kinds = {'user_correction', 'verified_step', 'error', 'halt'}
    priority_indices = [i for i, e in enumerate(sanitized) if e.get('kind') in priority_kinds]
    keep = set(priority_indices[-(max_entries // 2):])
    for i in range(len(sanitized) - 1, -1, -1):
        if len(keep) >= max_entries:
            break
        keep.add(i)
    return [sanitized[i] for i in sorted(keep)]


class HyperdriveSession:
    """Interactive runtime state machine with barge-in, cancellation, and recovery snapshots."""

    def __init__(
        self,
        session_id: str | None = None,
        *,
        conversation_id: str = '',
        agent_id: str = 'axx-hyperdrive',
        event_hub: Any = None,
        clock=time.monotonic,
    ):
        self.session_id = session_id or ('hd-' + uuid.uuid4().hex[:16])
        self.conversation_id = conversation_id
        self.agent_id = agent_id
        self.event_hub = event_hub
        self.clock = clock
        self.lock = threading.RLock()
        self.state: str = 'idle'
        self.goal: str = ''
        self.state_changed_at: float = self.clock()
        self.halt_controller = HaltController(clock=self.clock)
        self._pending_calls: dict[str, dict[str, Any]] = {}
        self.history: list[dict[str, Any]] = []
        self.corrections: list[dict[str, Any]] = []
        self.reconnect_count: int = 0

    def transition(self, new_state: str, *, detail: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
        if new_state not in RUNTIME_STATE_SET:
            raise ValueError(f'Estado de runtime no permitido: {new_state!r}')
        with self.lock:
            prev = self.state
            ts = self.clock() if now is None else float(now)
            self.state = new_state
            self.state_changed_at = ts
            entry = {
                'kind': 'state_transition',
                'from': prev,
                'to': new_state,
                'at': ts,
                'detail': dict(detail) if isinstance(detail, dict) else {},
            }
            self.history = compress_history(self.history + [entry])
            if self.event_hub is not None and self.conversation_id:
                try:
                    self.event_hub.publish_event(
                        conversation_id=self.conversation_id,
                        run_id=self.session_id,
                        agent_id=self.agent_id,
                        event_type='task.progress',
                        payload={'kind': 'hyperdrive.state', 'from': prev, 'state': new_state, **(detail or {})},
                    )
                except Exception:
                    pass
            return {'session_id': self.session_id, 'from': prev, 'state': new_state, 'at': ts}

    def start_goal(self, goal: str, *, now: float | None = None) -> dict[str, Any]:
        with self.lock:
            self.goal = str(goal or '').strip()[:1000]
            self.halt_controller.end()
            return self.transition('interpreting', detail={'goal': self.goal[:160]}, now=now)

    def register_call(self, call_id: str, *, tool: str = '', cancel_event: threading.Event | None = None) -> None:
        with self.lock:
            self._pending_calls[str(call_id)] = {
                'call_id': str(call_id),
                'tool': str(tool),
                'cancel_event': cancel_event or threading.Event(),
                'started_at': self.clock(),
            }

    def complete_call(self, call_id: str, *, verified: bool = False, summary: str = '') -> None:
        with self.lock:
            self._pending_calls.pop(str(call_id), None)
            self.halt_controller.acknowledge_calls([call_id])
            if verified:
                self.history = compress_history(self.history + [{
                    'kind': 'verified_step',
                    'call_id': str(call_id),
                    'text': str(summary)[:300],
                    'at': self.clock(),
                }])

    def is_call_cancelled(self, call_id: str) -> bool:
        with self.lock:
            if self.halt_controller.reason_for_call(call_id) is not None:
                return True
            row = self._pending_calls.get(str(call_id))
            return bool(row and row['cancel_event'].is_set())

    def halt(self, reason: str, *, now: float | None = None) -> dict[str, Any]:
        with self.lock:
            active_ids = list(self._pending_calls.keys())
            for row in self._pending_calls.values():
                row['cancel_event'].set()
            self._pending_calls.clear()
            receipt = self.halt_controller.stop(reason, active_ids, now=now)
            self.history = compress_history(self.history + [{
                'kind': 'halt',
                'reason': reason,
                'cancelled_calls': active_ids,
                'at': receipt['stopped_at'],
            }])
            self.transition('paused', detail={'halt_reason': reason, 'silences_audio': receipt['silences_audio']}, now=now)
            return receipt

    def barge_in_correction(self, instruction: str, *, now: float | None = None) -> dict[str, Any]:
        """Interrupt active execution with a live spoken/typed correction, preserving verified history."""
        clean = str(instruction or '').strip()[:1000]
        if not clean:
            raise ValueError('Indica la corrección para redirigir la tarea.')
        with self.lock:
            active_ids = list(self._pending_calls.keys())
            for row in self._pending_calls.values():
                row['cancel_event'].set()
            self._pending_calls.clear()
            self.halt_controller.stop('voice_barge_in', active_ids, now=now)
            self.halt_controller.end()
            previous_goal = self.goal
            self.goal = clean
            ts = self.clock() if now is None else float(now)
            corr = {'previous_goal': previous_goal, 'new_goal': clean, 'cancelled_calls': active_ids, 'at': ts}
            self.corrections.append(corr)
            self.history = compress_history(self.history + [{'kind': 'user_correction', 'text': clean, 'at': ts}])
            self.transition('recovering', detail={'cancelled_calls': len(active_ids)}, now=ts)
            self.transition('interpreting', detail={'goal': clean[:160], 'corrected': True}, now=ts)
            return {'session_id': self.session_id, 'state': self.state, **corr}

    def snapshot(self) -> dict[str, Any]:
        """Secret-free session recovery snapshot."""
        with self.lock:
            return {
                'session_id': self.session_id,
                'conversation_id': self.conversation_id,
                'state': self.state,
                'goal': self.goal,
                'halt_reason': self.halt_controller.reason,
                'pending_call_ids': list(self._pending_calls.keys()),
                'history': copy.deepcopy(self.history),
                'corrections': copy.deepcopy(self.corrections[-8:]),
                'reconnect_count': self.reconnect_count,
            }

    def restore(self, snap: dict[str, Any], *, now: float | None = None) -> dict[str, Any]:
        """Recover session context after disconnect without replaying uncertain calls."""
        if not isinstance(snap, dict) or not snap.get('session_id'):
            raise ValueError('Snapshot de sesión inválido.')
        with self.lock:
            self.goal = str(snap.get('goal') or '')[:1000]
            self.history = compress_history(list(snap.get('history') or []))
            self.corrections = list(snap.get('corrections') or [])[-8:]
            self.reconnect_count = int(snap.get('reconnect_count') or 0) + 1
            prior_state = snap.get('state') if snap.get('state') in RUNTIME_STATE_SET else 'paused'
            # Never auto-resume mid-execution after disconnect; move to recovering -> paused.
            self.transition('recovering', detail={'reconnect_count': self.reconnect_count, 'prior_state': prior_state}, now=now)
            if prior_state in ('executing', 'waiting_app', 'escalating_model'):
                self.transition('paused', detail={'reason': 'reconnected_requires_recheck'}, now=now)
            return self.snapshot()

    def status_payload(self) -> dict[str, Any]:
        with self.lock:
            return {
                'session_id': self.session_id,
                'state': self.state,
                'label_es': RUNTIME_STATE_LABELS_ES.get(self.state, self.state),
                'goal': self.goal,
                'pending_calls': len(self._pending_calls),
                'corrections_count': len(self.corrections),
                'halt_reason': self.halt_controller.reason,
                'reconnect_count': self.reconnect_count,
            }
