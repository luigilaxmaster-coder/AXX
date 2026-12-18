"""PRESENCE: coordination layer over AXX's existing conversation, perception,
reasoning, execution, anticipation and learning services.

It is intentionally a coordinator, not a second assistant engine: observation
comes from Sentinel/Computer Use/Live Context when available, anticipation is
delegated to the existing AnticipationService, authorization goes through
UnifiedPermissionBroker and learning only promotes validated/verified items.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import threading
import time
import uuid
from typing import Any, Callable

CYCLES = ('conversation', 'perception', 'reasoning', 'execution', 'learning',
          'anticipation', 'telemetry')
INITIATIVE_LEVELS = ('I0', 'I1', 'I2', 'I3', 'I4')
INITIATIVE_POLICIES = {
    'I0': {'label': 'Silencioso', 'suggest': False, 'prepare': False, 'act': False},
    'I1': {'label': 'Sugerir solo a pedido', 'suggest': False, 'prepare': False, 'act': False},
    'I2': {'label': 'Sugerir con contexto', 'suggest': True, 'prepare': False, 'act': False},
    'I3': {'label': 'Preparar acción reversible', 'suggest': True, 'prepare': True, 'act': False},
    'I4': {'label': 'Actuar en subconjunto de bajo riesgo', 'suggest': True, 'prepare': True, 'act': True},
}
LEARNING_STAGES = ('observed', 'validated', 'verified', 'active', 'rejected')
MISSION_STATUSES = ('active', 'paused', 'completed', 'cancelled')


def _bounded_world(value: Any, *, depth: int = 0, max_depth: int = 4, max_items: int = 64) -> Any:
    if depth > max_depth:
        return '[truncated]'
    if isinstance(value, str):
        return value[:800]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_bounded_world(item, depth=depth + 1, max_depth=max_depth, max_items=max_items)
                for item in value[:max_items]]
    if isinstance(value, dict):
        out = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= max_items:
                break
            out[str(key)[:80]] = _bounded_world(item, depth=depth + 1, max_depth=max_depth, max_items=max_items)
        return out
    return str(value)[:400]


class PresenceCoordinator:
    """Concurrent, fenced presence sessions layered over existing services."""

    def __init__(self, db_path: str | None = None, *, clock=time.monotonic,
                 adapters: dict[str, Any] | None = None,
                 executor: concurrent.futures.Executor | None = None):
        self.clock = clock
        self.adapters = dict(adapters or {})
        self._lock = threading.RLock()
        self._owns_executor = executor is None
        self._executor = executor or concurrent.futures.ThreadPoolExecutor(
            max_workers=4, thread_name_prefix='axx-presence')
        self._sessions: dict[str, dict[str, Any]] = {}
        self._missions: dict[str, dict[str, Any]] = {}
        self._learning: dict[str, dict[str, Any]] = {}
        self._fence_counter = 0
        self._cycle_history: list[dict[str, Any]] = []
        self._closed = False

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._owns_executor:
            self._executor.shutdown(wait=False, cancel_futures=True)

    def set_adapter(self, name: str, adapter: Any) -> None:
        with self._lock:
            self.adapters[name] = adapter

    # ------------------------------------------------------------------
    # Sessions + fencing
    # ------------------------------------------------------------------
    def start_session(self, *, conversation_id: str, live_session_id: str | None = None,
                      level: str = 'P2', initiative_level: str = 'I1',
                      mission_id: str | None = None) -> dict[str, Any]:
        if not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 160:
            raise ValueError('conversation_id inválido.')
        if initiative_level not in INITIATIVE_POLICIES:
            raise ValueError('Nivel de iniciativa inválido (I0-I4).')
        with self._lock:
            self._fence_counter += 1
            presence_id = 'prs-' + uuid.uuid4().hex[:16]
            mission_id = mission_id or ('msn-' + uuid.uuid4().hex[:12])
            session = {
                'presence_session_id': presence_id, 'conversation_id': conversation_id,
                'live_session_id': live_session_id, 'mission_id': mission_id,
                'level': level, 'initiative_level': initiative_level,
                'fence': self._fence_counter, 'created_at': self.clock(),
                'updated_at': self.clock(), 'active': True,
                'attention': {'mode': 'idle', 'human_speaking': False, 'tts_playing': False,
                              'target': None, 'updated_at': self.clock()},
                'cycles': {cycle: {'runs': 0, 'errors': 0, 'last_ms': None, 'last_at': None}
                           for cycle in CYCLES},
                'world': {}, 'communicated': [], 'heard': [],
                'pending_initiatives': [], 'initiative_history': [],
                'last_initiative_at': None, 'initiative_burst': [],
                'mission_ids': [mission_id],
            }
            self._sessions[presence_id] = session
            self._missions[mission_id] = {
                'mission_id': mission_id, 'conversation_id': conversation_id,
                'live_session_id': live_session_id, 'presence_session_id': presence_id,
                'title': '', 'status': 'active', 'fence': self._fence_counter,
                'created_at': session['created_at'], 'updated_at': session['created_at'],
                'steps': [], 'independent_of_conversation': True,
            }
            return self._snapshot(session)

    def _session_locked(self, presence_session_id: str) -> dict[str, Any]:
        session = self._sessions.get(presence_session_id)
        if not session:
            raise ValueError('Sesión de presencia inexistente.')
        return session

    def _snapshot(self, session: dict[str, Any]) -> dict[str, Any]:
        return {
            'presence_session_id': session['presence_session_id'],
            'conversation_id': session['conversation_id'],
            'live_session_id': session['live_session_id'],
            'mission_id': session['mission_id'], 'mission_ids': list(session['mission_ids']),
            'level': session['level'], 'initiative_level': session['initiative_level'],
            'initiative_label': INITIATIVE_POLICIES[session['initiative_level']]['label'],
            'fence': session['fence'], 'active': session['active'],
            'attention': dict(session['attention']),
            'cycles': {key: dict(value) for key, value in session['cycles'].items()},
            'world': _bounded_world(session['world']), 'communicated_count': len(session['communicated']),
            'heard_count': len(session['heard']),
            'pending_initiatives': len(session['pending_initiatives']),
            'mission_ids': list(session['mission_ids']),
        }

    def end_session(self, presence_session_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._session_locked(presence_session_id)
            session['active'] = False
            session['updated_at'] = self.clock()
            session['fence'] = self._next_fence_locked()
            for mission_id in session['mission_ids']:
                mission = self._missions.get(mission_id)
                if mission and mission['status'] == 'active':
                    mission['status'] = 'cancelled'
                    mission['updated_at'] = self.clock()
            return self._snapshot(session)

    def _next_fence_locked(self) -> int:
        self._fence_counter += 1
        return self._fence_counter

    def status(self, presence_session_id: str) -> dict[str, Any]:
        with self._lock:
            return self._snapshot(self._session_locked(presence_session_id))

    def check_fence(self, presence_session_id: str, fence: int) -> bool:
        with self._lock:
            session = self._sessions.get(presence_session_id)
            return bool(session and session['active'] and int(fence) == int(session['fence']))

    # ------------------------------------------------------------------
    # Attention, backchannels and bounded temporal world
    # ------------------------------------------------------------------
    def attention(self, presence_session_id: str, *, mode: str | None = None,
                  human_speaking: bool | None = None, tts_playing: bool | None = None,
                  target: dict[str, Any] | None = None,
                  backchannel: str | None = None) -> dict[str, Any]:
        with self._lock:
            session = self._session_locked(presence_session_id)
            attention = session['attention']
            if mode is not None:
                if mode not in ('idle', 'listening', 'understanding', 'preparing', 'acting',
                                'verifying', 'interrupted', 'speaking'):
                    raise ValueError('Modo de atención inválido.')
                attention['mode'] = mode
            if human_speaking is not None:
                attention['human_speaking'] = bool(human_speaking)
            if tts_playing is not None:
                attention['tts_playing'] = bool(tts_playing)
            if target is not None:
                attention['target'] = _bounded_world(target, max_items=16)
            if backchannel:
                session['communicated'].append({'kind': 'backchannel', 'text': str(backchannel)[:80],
                                                'at': self.clock(), 'heard': True})
                session['communicated'] = session['communicated'][-120:]
            attention['updated_at'] = self.clock()
            session['updated_at'] = attention['updated_at']
            return dict(attention)

    def observe_world(self, presence_session_id: str, *, source: str, data: dict[str, Any],
                      ttl_seconds: float = 8.0, fence: int | None = None) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ValueError('Observación de mundo inválida.')
        with self._lock:
            session = self._session_locked(presence_session_id)
            if fence is not None and not self.check_fence(presence_session_id, fence):
                raise ValueError('Fence de presencia obsoleto.')
            now = self.clock()
            entry = {'source': str(source)[:60], 'data': _bounded_world(data), 'at': now,
                     'expires_at': now + max(0.5, min(120.0, float(ttl_seconds)))}
            world = session['world']
            # Bounded temporal world: at most 32 named entries, expired dropped.
            for key in list(world):
                if not isinstance(world[key], dict) or world[key].get('expires_at', 0) <= now:
                    world.pop(key, None)
            world[str(source)[:60]] = entry
            while len(world) > 32:
                oldest = min(world, key=lambda k: world[k].get('at', 0))
                world.pop(oldest, None)
            session['updated_at'] = now
            return dict(entry)

    def record_communicated(self, presence_session_id: str, text: str, *, heard: bool,
                            kind: str = 'assistant') -> dict[str, Any]:
        """Only text actually communicated/heard enters memory; unheard drafts do not."""
        value = str(text or '').strip()
        if not value:
            raise ValueError('Texto comunicado vacío.')
        with self._lock:
            session = self._session_locked(presence_session_id)
            now = self.clock()
            row = {'kind': kind, 'text': value[:2000], 'heard': bool(heard), 'at': now,
                   'presence_session_id': presence_session_id}
            if heard:
                session['communicated'].append(row)
                session['heard'].append({'text': value[:2000], 'at': now})
                session['communicated'] = session['communicated'][-120:]
                session['heard'] = session['heard'][-120:]
            session['updated_at'] = now
            return {'recorded': bool(heard), 'communicated_count': len(session['communicated']),
                    'heard_count': len(session['heard']), 'memory': 'communicated' if heard else 'not_heard'}
        # Unheard TTS text is explicitly not remembered as communicated.

    # ------------------------------------------------------------------
    # Initiative I0-I4 governor
    # ------------------------------------------------------------------
    def evaluate_initiative(self, presence_session_id: str, proposal: dict[str, Any], *,
                            fence: int | None = None, authorized: bool | None = None) -> dict[str, Any]:
        """Governor for proactive suggestions/prepared actions. Never bypasses P0-P6."""
        if not isinstance(proposal, dict):
            raise ValueError('Propuesta de iniciativa inválida.')
        with self._lock:
            session = self._session_locked(presence_session_id)
            if session['active'] is not True:
                return {'decision': 'DENY', 'reason': 'session_inactive', 'fence_ok': False}
            if fence is not None and int(fence) != int(session['fence']):
                return {'decision': 'DENY', 'reason': 'stale_fence', 'fence_ok': False}
            level = session['initiative_level']
            policy = INITIATIVE_POLICIES[level]
            risk = str(proposal.get('risk') or 'low')
            effect = str(proposal.get('effect') or 'suggestion')
            reversible = proposal.get('reversible', True) is True
            now = self.clock()
            attention = session['attention']
            if attention.get('human_speaking') or attention.get('tts_playing'):
                return {'decision': 'DEFER', 'reason': 'user_or_tts_active', 'level': level}
            if effect == 'suggestion':
                permitted = bool(policy['suggest'])
                action = 'suggest'
            elif effect == 'prepare':
                permitted = bool(policy['prepare'])
                action = 'prepare'
            elif effect == 'act':
                permitted = bool(policy['act'])
                action = 'act'
            else:
                return {'decision': 'DENY', 'reason': 'unknown_effect', 'level': level}
            if not permitted:
                return {'decision': 'DENY', 'reason': 'initiative_level_denied', 'level': level,
                        'action': action}
            if action in ('prepare', 'act') and (not reversible or risk in ('high', 'irreversible', 'destructive')):
                return {'decision': 'DENY', 'reason': 'irreversible_or_high_risk', 'level': level,
                        'action': action}
            if action == 'act' and session['level'] in ('P0', 'P1', 'P2'):
                return {'decision': 'DENY', 'reason': 'authorization_level_denied', 'level': level,
                        'authorization_level': session['level']}
            # Burst governor: at most 2 initiatives per 30 s, cooldown 6 s.
            recent = [t for t in session['initiative_burst'] if now - t <= 30.0]
            session['initiative_burst'] = recent
            if session['last_initiative_at'] is not None and now - session['last_initiative_at'] < 6.0:
                return {'decision': 'DEFER', 'reason': 'cooldown', 'level': level}
            if len(recent) >= 2:
                return {'decision': 'DEFER', 'reason': 'burst_limit', 'level': level}
            if action in ('prepare', 'act') and authorized is not True:
                return {'decision': 'ASK', 'reason': 'authorization_required', 'level': level,
                        'action': action}
            session['last_initiative_at'] = now
            session['initiative_burst'].append(now)
            record = {'action': action, 'effect': effect, 'risk': risk, 'at': now,
                      'text': str(proposal.get('text') or '')[:400], 'decision': 'ALLOW'}
            session['initiative_history'] = (session['initiative_history'] + [record])[-40:]
            if action in ('suggest', 'prepare'):
                session['pending_initiatives'] = (session['pending_initiatives'] + [record])[-8:]
            return {'decision': 'ALLOW', **record, 'level': level,
                    'requires_user_action': action == 'suggest'}

    def acknowledge_initiatives(self, presence_session_id: str) -> int:
        with self._lock:
            session = self._session_locked(presence_session_id)
            count = len(session['pending_initiatives'])
            session['pending_initiatives'] = []
            return count

    # ------------------------------------------------------------------
    # NEXUS-style learning: validated -> verified -> active with holdout
    # ------------------------------------------------------------------
    @staticmethod
    def _holdout(key: str, ratio: float = 0.2) -> bool:
        digest = hashlib.sha256(key.encode('utf-8')).digest()
        return (digest[0] / 255.0) < ratio

    def observe_learning(self, *, item_key: str, kind: str, payload: dict[str, Any],
                         validation: dict[str, Any], source_session: str | None = None) -> dict[str, Any]:
        if not isinstance(item_key, str) or not 1 <= len(item_key) <= 160:
            raise ValueError('item_key de aprendizaje inválido.')
        if not isinstance(validation, dict):
            raise ValueError('validación de aprendizaje inválida.')
        with self._lock:
            now = self.clock()
            entry = self._learning.setdefault(item_key, {
                'item_key': item_key, 'kind': str(kind)[:60],
                'payload': _bounded_world(payload or {}, max_items=24),
                'stage': 'observed', 'created_at': now, 'updated_at': now,
                'validation_runs': 0, 'verification_runs': 0, 'holdout': self._holdout(item_key),
                'source_session': source_session, 'history': [],
                'active_eligible': False,
            })
            if validation.get('passed') is not True:
                entry['stage'] = 'rejected'
                entry['history'].append({'stage': 'rejected', 'at': now,
                                         'reason': str(validation.get('reason') or 'validation_failed')[:200]})
                entry['updated_at'] = now
                return dict(entry)
            entry['validation_runs'] += 1
            entry['history'].append({'stage': 'validated', 'at': now})
            entry['stage'] = 'validated'
            if entry['validation_runs'] >= 2 or validation.get('verified') is True:
                entry['verification_runs'] += 1
                entry['stage'] = 'verified'
                entry['history'].append({'stage': 'verified', 'at': now})
            # Promotion to active requires verified, at least 2 runs, holdout
            # support and an explicit promotion call; never auto-promote from one sample.
            entry['active_eligible'] = bool(entry['stage'] == 'verified' and entry['validation_runs'] >= 2 and
                                            not entry['holdout'] and validation.get('holdout_ok', True) is True)
            entry['updated_at'] = now
            entry['history'] = entry['history'][-30:]
            return dict(entry)

    def promote_learning(self, item_key: str, *, holdout_passed: bool) -> dict[str, Any]:
        with self._lock:
            entry = self._learning.get(item_key)
            if not entry:
                raise ValueError('Elemento de aprendizaje inexistente.')
            now = self.clock()
            if (entry['stage'] != 'verified' or entry['validation_runs'] < 2
                    or holdout_passed is not True or entry['holdout'] or entry.get('active_eligible') is not True):
                entry['history'].append({'stage': 'promotion_denied', 'at': now,
                                         'reason': 'verification_or_holdout_missing'})
                entry['updated_at'] = now
                return {**entry, 'promoted': False}
            entry['stage'] = 'active'
            entry['active_eligible'] = True
            entry['promoted_at'] = now
            entry['history'].append({'stage': 'active', 'at': now, 'holdout_passed': True})
            entry['updated_at'] = now
            return {**entry, 'promoted': True}

    def rollback_learning(self, item_key: str, reason: str) -> dict[str, Any]:
        with self._lock:
            entry = self._learning.get(item_key)
            if not entry:
                raise ValueError('Elemento de aprendizaje inexistente.')
            entry['stage'] = 'rejected'
            entry['active_eligible'] = False
            entry['updated_at'] = self.clock()
            entry['history'].append({'stage': 'rollback', 'at': entry['updated_at'],
                                     'reason': str(reason)[:240]})
            return dict(entry)

    def learning_status(self) -> dict[str, Any]:
        with self._lock:
            counts = {stage: 0 for stage in LEARNING_STAGES}
            for entry in self._learning.values():
                counts[entry['stage']] = counts.get(entry['stage'], 0) + 1
            return {'items': [dict(entry) for entry in self._learning.values()],
                    'stage_counts': counts, 'holdout_ratio': 0.2,
                    'rule': 'validated -> verified -> active; one sample never auto-promotes'}

    # ------------------------------------------------------------------
    # Independent missions
    # ------------------------------------------------------------------
    def create_mission(self, presence_session_id: str, *, title: str,
                       conversation_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            session = self._session_locked(presence_session_id)
            mission_id = 'msn-' + uuid.uuid4().hex[:12]
            now = self.clock()
            mission = {'mission_id': mission_id,
                       'conversation_id': conversation_id or session['conversation_id'],
                       'live_session_id': session['live_session_id'],
                       'presence_session_id': presence_session_id, 'title': str(title)[:240],
                       'status': 'active', 'fence': session['fence'], 'created_at': now,
                       'updated_at': now, 'steps': [], 'independent_of_conversation': True}
            self._missions[mission_id] = mission
            session['mission_ids'].append(mission_id)
            return dict(mission)

    def update_mission(self, mission_id: str, *, status: str | None = None,
                       step: dict[str, Any] | None = None, fence: int | None = None) -> dict[str, Any]:
        with self._lock:
            mission = self._missions.get(mission_id)
            if not mission:
                raise ValueError('Misión inexistente.')
            session = self._sessions.get(mission['presence_session_id'])
            if session and not session['active']:
                raise ValueError('La sesión de presencia terminó; la misión no admite más cambios.')
            if fence is not None and session and int(fence) != int(session['fence']):
                raise ValueError('Fence de misión obsoleto.')
            if status is not None:
                if status not in MISSION_STATUSES:
                    raise ValueError('Estado de misión inválido.')
                mission['status'] = status
            if step is not None:
                mission['steps'] = (mission['steps'] + [{'at': self.clock(), **_bounded_world(step)}])[-60:]
            mission['updated_at'] = self.clock()
            return dict(mission)

    def missions(self, presence_session_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            values = list(self._missions.values())
            if presence_session_id:
                values = [m for m in values if m['presence_session_id'] == presence_session_id]
            return [dict(m) for m in values]

    # ------------------------------------------------------------------
    # Concurrent cycles
    # ------------------------------------------------------------------
    def _cycle_perception(self, session: dict[str, Any], inputs: dict[str, Any]) -> dict[str, Any]:
        observed: dict[str, Any] = {}
        sentinel = self.adapters.get('sentinel')
        if sentinel is not None:
            try:
                status = sentinel.status(session['conversation_id'])
                if isinstance(status, dict):
                    observed['sentinel'] = {k: status.get(k) for k in
                                            ('state', 'active', 'window_id', 'pid', 'title', 'application')}
            except Exception as exc:
                observed['sentinel_error'] = type(exc).__name__
        computer = self.adapters.get('computer_use')
        if computer is not None and session['conversation_id']:
            try:
                status = computer.status(session['conversation_id'])
                if isinstance(status, dict):
                    observed['computer_use'] = {k: status.get(k) for k in
                                               ('active', 'scope', 'window_id', 'pid', 'title', 'allow_input')}
            except Exception as exc:
                observed['computer_use_error'] = type(exc).__name__
        if isinstance(inputs.get('perception'), dict):
            observed['supplied'] = _bounded_world(inputs['perception'], max_items=24)
        return observed

    def _cycle_anticipation(self, session: dict[str, Any], inputs: dict[str, Any]) -> dict[str, Any]:
        anticipation = self.adapters.get('anticipation')
        if anticipation is None:
            return {'available': False, 'suggestions': []}
        try:
            snapshot = anticipation.status(inputs.get('task_id')) if hasattr(anticipation, 'status') else {}
            return {'available': True, 'snapshot': _bounded_world(snapshot, max_items=24)}
        except Exception as exc:
            return {'available': False, 'error': type(exc).__name__}

    def tick(self, presence_session_id: str, *, inputs: dict[str, Any] | None = None,
             deadline_s: float = 1.5) -> dict[str, Any]:
        """Run the concurrent presence cycles for one active session.

        The cycles share no mutable state during execution; results merge under
        the session lock and respect the session fence.  This is a bounded
        coordination tick, not a busy loop.
        """
        inputs = inputs if isinstance(inputs, dict) else {}
        with self._lock:
            session = self._session_locked(presence_session_id)
            if not session['active']:
                raise ValueError('La sesión de presencia no está activa.')
            fence = session['fence']
            conversation_id = session['conversation_id']
            started = self.clock()
        if inputs.get('perception'):
            self.observe_world(presence_session_id, source='perception', data=inputs['perception'],
                               ttl_seconds=8.0, fence=fence)
        if inputs.get('conversation'):
            self.observe_world(presence_session_id, source='conversation',
                               data={'turn': inputs['conversation']}, ttl_seconds=30.0, fence=fence)

        tasks: dict[str, Callable[[], dict[str, Any]]] = {
            'conversation': lambda: {'turn_seen': bool(inputs.get('conversation')),
                                     'conversation_id': conversation_id,
                                     'heard_count': len(self._sessions.get(presence_session_id, {}).get('heard', []))},
            'perception': lambda: self._cycle_perception(session, inputs),
            'reasoning': lambda: {'initiative_level': session['initiative_level'],
                                  'pending_proposals': len(inputs.get('proposals') or [])},
            'execution': lambda: {'executing': bool(inputs.get('executing')),
                                  'verified_effects': len(inputs.get('verified_effects') or [])},
            'learning': lambda: self.learning_status()['stage_counts'],
            'anticipation': lambda: self._cycle_anticipation(session, inputs),
            'telemetry': lambda: {'tick_started': started, 'inputs_keys': sorted(inputs)[:20]},
        }
        futures = {name: self._executor.submit(fn) for name, fn in tasks.items()}
        results: dict[str, Any] = {}
        errors: dict[str, str] = {}
        done, not_done = concurrent.futures.wait(futures.values(), timeout=deadline_s)
        for name, future in futures.items():
            if future in not_done:
                future.cancel()
                errors[name] = 'deadline'
                continue
            try:
                results[name] = future.result(timeout=0.01)
            except Exception as exc:
                errors[name] = type(exc).__name__
        finished = self.clock()
        with self._lock:
            live = self._sessions.get(presence_session_id)
            if live is not None and live['active'] and live['fence'] == fence:
                for name in CYCLES:
                    cycle = live['cycles'][name]
                    cycle['runs'] += 1
                    cycle['last_at'] = finished
                    cycle['last_ms'] = round((finished - started) * 1000.0, 3)
                    if name in errors:
                        cycle['errors'] += 1
                live['updated_at'] = finished
                record = {'presence_session_id': presence_session_id, 'fence': fence,
                          'started': started, 'finished': finished,
                          'duration_ms': round((finished - started) * 1000.0, 3),
                          'cycles': {name: {'ok': name not in errors,
                                            **({'error': errors[name]} if name in errors else {})}
                                     for name in CYCLES},
                          'results': _bounded_world(results, max_items=32)}
                self._cycle_history = (self._cycle_history + [record])[-200:]
            elif live is not None and live['fence'] != fence:
                errors['fence'] = 'stale_fence_discarded'
        return {'presence_session_id': presence_session_id, 'fence': fence,
                'duration_ms': round((finished - started) * 1000.0, 3),
                'cycles': {name: ('error' if name in errors else 'ok') for name in CYCLES},
                'errors': errors, 'results': _bounded_world(results, max_items=32),
                'status': self.status(presence_session_id)}

    def cycle_history(self, presence_session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = list(self._cycle_history)
            if presence_session_id:
                rows = [r for r in rows if r['presence_session_id'] == presence_session_id]
            return rows[-max(1, min(int(limit), 200)):]
