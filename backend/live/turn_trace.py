"""End-to-end monotonic turn tracing for AXX LIVE (SkyDive Restore Gate 2).

Correlates every stage of a LIVE turn by ``session_id``, ``turn_id``, and
``execution_id`` using monotonic timestamps. Separates bridge/filler phrases
from real semantic content and separates cold vs warm turns across p50/p95/p99.
"""
from __future__ import annotations

from collections import deque
import math
import threading
import time
from typing import Any
import uuid

STAGES = (
    'session.ready',
    'speech.started',
    'audio.first_frame',
    'asr.first_partial',
    'speech.ended',
    'asr.final',
    'intent.resolved',
    'context.ready',
    'model.request.started',
    'model.first_token',
    'model.first_useful_content',
    'tool.dispatched',
    'tool.first_effect',
    'tool.completed',
    'tts.request.started',
    'tts.first_audio',
    'playback.started',
    'playback.completed',
    'interruption.detected',
    'playback.cancelled',
    'turn.completed',
)
STAGE_SET = frozenset(STAGES)


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    idx = (len(ordered) - 1) * p
    lo = int(math.floor(idx))
    hi = min(len(ordered) - 1, int(math.ceil(idx)))
    if lo == hi:
        return round(ordered[lo], 2)
    frac = idx - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 2)


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {'count': 0, 'p50_ms': None, 'p95_ms': None, 'p99_ms': None, 'min_ms': None, 'max_ms': None}
    return {
        'count': len(values),
        'p50_ms': _pct(values, 0.50),
        'p95_ms': _pct(values, 0.95),
        'p99_ms': _pct(values, 0.99),
        'min_ms': round(min(values), 2),
        'max_ms': round(max(values), 2),
    }


class TurnTracer:
    """Thread-safe bounded monotonic tracer for LIVE sessions and turns."""

    def __init__(self, *, clock=time.monotonic, max_turns: int = 256):
        self._clock = clock
        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._turns: dict[str, dict[str, Any]] = {}
        self._order: deque[str] = deque()
        self._max_turns = max(32, int(max_turns))

    def mark_session_ready(self, session_id: str, *, activation_ms: float | None = None,
                           cold: bool = True) -> dict[str, Any]:
        now_ms = round(self._clock() * 1000.0, 3)
        with self._lock:
            entry = self._sessions.setdefault(session_id, {
                'session_id': session_id, 'ready_mono_ms': now_ms,
                'activation_ms': round(float(activation_ms), 2) if activation_ms is not None else 0.0,
                'cold': bool(cold), 'turn_count': 0, 'active_turn_id': None,
            })
            entry['ready_mono_ms'] = now_ms
            if activation_ms is not None:
                entry['activation_ms'] = round(float(activation_ms), 2)
            return dict(entry)

    def start_turn(self, session_id: str, *, turn_id: str | None = None,
                   execution_id: str | None = None, source: str = 'voice') -> str:
        tid = turn_id or ('trn-' + uuid.uuid4().hex[:12])
        now_ms = round(self._clock() * 1000.0, 3)
        with self._lock:
            sess = self._sessions.setdefault(session_id, {
                'session_id': session_id, 'ready_mono_ms': now_ms,
                'activation_ms': 0.0, 'cold': True, 'turn_count': 0, 'active_turn_id': None,
            })
            sess['turn_count'] += 1
            is_cold = sess['turn_count'] == 1
            sess['active_turn_id'] = tid
            turn = {
                'session_id': session_id,
                'turn_id': tid,
                'execution_id': execution_id,
                'source': source,
                'cold': is_cold,
                'created_mono_ms': now_ms,
                'marks': {'session.ready': sess['ready_mono_ms']},
                'bridge_marks': {},
                'meta': {},
            }
            self._turns[tid] = turn
            self._order.append(tid)
            while len(self._order) > self._max_turns:
                oldest = self._order.popleft()
                self._turns.pop(oldest, None)
            return tid

    def active_turn_id(self, session_id: str) -> str | None:
        with self._lock:
            sess = self._sessions.get(session_id)
            return sess.get('active_turn_id') if sess else None

    def mark(self, session_id: str, stage: str, *, turn_id: str | None = None,
             execution_id: str | None = None, bridge_phrase: bool = False,
             mono_ms: float | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
        if stage not in STAGE_SET:
            raise ValueError(f'Etapa de traza desconocida: {stage}')
        ts = round(float(mono_ms) if mono_ms is not None else self._clock() * 1000.0, 3)
        with self._lock:
            tid = turn_id or self.active_turn_id(session_id)
            if not tid or tid not in self._turns:
                if stage == 'session.ready':
                    return self.mark_session_ready(session_id)
                tid = self.start_turn(session_id, turn_id=tid, execution_id=execution_id)
            turn = self._turns[tid]
            if execution_id:
                turn['execution_id'] = execution_id
            # Never count a bridge/filler phrase ("Dale", "A ver") as first useful semantic content or audio.
            if bridge_phrase and stage in ('model.first_useful_content', 'tts.request.started', 'tts.first_audio', 'playback.started'):
                turn['bridge_marks'].setdefault(stage, ts)
            else:
                if stage in ('asr.first_partial', 'model.first_token', 'model.first_useful_content',
                             'audio.first_frame', 'tts.first_audio', 'playback.started', 'tool.first_effect'):
                    turn['marks'].setdefault(stage, ts)
                else:
                    turn['marks'][stage] = ts
            if meta:
                turn['meta'].update({k: v for k, v in meta.items() if k != 'secret'})
            return {'session_id': session_id, 'turn_id': tid, 'stage': stage, 'mono_ms': ts, 'bridge_phrase': bridge_phrase}

    @staticmethod
    def _delta(marks: dict[str, float], start_key: str, end_key: str) -> float | None:
        a, b = marks.get(start_key), marks.get(end_key)
        if a is None or b is None:
            return None
        diff = b - a
        return round(diff, 2) if diff >= 0 else None

    def _derive(self, turn: dict[str, Any]) -> dict[str, Any]:
        m = turn['marks']
        anchor = 'speech.ended' if 'speech.ended' in m else ('asr.final' if 'asr.final' in m else 'intent.resolved')
        first_useful = m.get('model.first_useful_content') or m.get('tool.first_effect')
        end_to_useful = round(first_useful - m[anchor], 2) if (first_useful is not None and anchor in m and first_useful >= m[anchor]) else None
        first_audio = m.get('playback.started') or m.get('tts.first_audio') or m.get('tts.request.started')
        end_to_audio = round(first_audio - m[anchor], 2) if (first_audio is not None and anchor in m and first_audio >= m[anchor]) else None
        return {
            'asr_ms': self._delta(m, 'speech.ended', 'asr.final'),
            'intent_ms': self._delta(m, 'asr.final', 'intent.resolved'),
            'context_ms': self._delta(m, 'intent.resolved', 'context.ready'),
            'model_ttft_ms': self._delta(m, 'model.request.started', 'model.first_token'),
            'model_useful_ms': self._delta(m, 'model.request.started', 'model.first_useful_content'),
            'end_of_speech_to_useful_ms': end_to_useful,
            'end_of_speech_to_first_audio_ms': end_to_audio,
            'tool_effect_ms': self._delta(m, 'intent.resolved', 'tool.first_effect'),
            'tool_complete_ms': self._delta(m, 'tool.dispatched', 'tool.completed'),
            'tts_first_audio_ms': self._delta(m, 'tts.request.started', 'tts.first_audio'),
            'cancel_ms': self._delta(m, 'interruption.detected', 'playback.cancelled'),
            'total_turn_ms': self._delta(m, anchor, 'turn.completed'),
        }

    def export_turns(self, session_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock:
            items = [self._turns[tid] for tid in self._order if tid in self._turns
                     and (session_id is None or self._turns[tid]['session_id'] == session_id)]
            return [{
                'session_id': t['session_id'],
                'turn_id': t['turn_id'],
                'execution_id': t['execution_id'],
                'source': t['source'],
                'cold': t['cold'],
                'marks': dict(t['marks']),
                'bridge_marks': dict(t['bridge_marks']),
                'derived_ms': self._derive(t),
                'meta': dict(t['meta']),
            } for t in items[-max(1, min(200, int(limit))):]]

    def summary(self, session_id: str | None = None) -> dict[str, Any]:
        turns = self.export_turns(session_id=session_id, limit=200)
        with self._lock:
            activations = [s['activation_ms'] for sid, s in self._sessions.items()
                           if (session_id is None or sid == session_id) and s.get('activation_ms') is not None]
        metrics = (
            'asr_ms', 'intent_ms', 'model_ttft_ms', 'model_useful_ms',
            'end_of_speech_to_useful_ms', 'end_of_speech_to_first_audio_ms',
            'tool_effect_ms', 'tool_complete_ms', 'tts_first_audio_ms',
            'cancel_ms', 'total_turn_ms',
        )

        def collect(subset: list[dict[str, Any]]) -> dict[str, Any]:
            out = {}
            for key in metrics:
                vals = [t['derived_ms'][key] for t in subset if t['derived_ms'].get(key) is not None]
                out[key] = _stats(vals)
            return out

        cold_turns = [t for t in turns if t['cold']]
        warm_turns = [t for t in turns if not t['cold']]
        return {
            'schema_version': 1,
            'turn_count': len(turns),
            'cold_turn_count': len(cold_turns),
            'warm_turn_count': len(warm_turns),
            'activation_ms': _stats(activations),
            'all': collect(turns),
            'cold': collect(cold_turns),
            'warm': collect(warm_turns),
            'targets_ms': {
                'activation_p95': 100,
                'barge_in_p95': 150,
                'useful_spoken_p50': 1500,
                'useful_spoken_p95': 2500,
                'local_action_p50': 750,
            },
        }
