"""Optional Gemini Native Live transport (Live Interactions API) for AXX LIVE.

The bridge is an audiovisual interface only: it never executes OS actions,
never authorizes commands and never creates a second microphone or voice.
Audio/video arrive from the existing LIVE WebSocket client; transcripts,
model audio and function calls are normalized into existing LiveService
events/tools (``axx_control`` -> CommandService/REFLEX, ``axx_reason`` ->
UnifiedIntelligencePolicy + Ollama Cloud, ``axx_ground`` -> AX grounding).

Official references (December 2026):
  * https://ai.google.dev/gemini-api/docs/models/gemini-live-1
  * https://ai.google.dev/gemini-api/docs/models/gemini-live-duplex-1
  * https://ai.google.dev/gemini-api/docs/live-api/live-interactions

No network connection is opened by this module until a caller explicitly
passes an admitted configuration to a transport factory.  Long-lived API keys
are never logged, stored in the profile or returned in snapshots.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import json
import math
import os
import re
import threading
import time
import uuid
import weakref
from collections import deque
from typing import Any, Callable

WS_URL = 'wss://generativelanguage.googleapis.com/v1beta/interactions/live'
REST_BASE = 'https://generativelanguage.googleapis.com/v1beta'
ENGINE_MODES = ('hybrid', 'native', 'duplex_experimental')
BILLING_PLANS = ('unverified', 'free_tier', 'paid_credits', 'paid_balance')
GDP_STATUSES = ('unverified', 'eligible', 'ineligible', 'not_applicable')
MODEL_MAX_FPS = 1.0
AUDIO_IN_RATE = 16000
AUDIO_OUT_RATE = 24000

GEMINI_MODELS: dict[str, dict[str, Any]] = {
    'gemini-live-1': {
        'id': 'gemini-live-1', 'status': 'GA', 'api_version': 'v1beta',
        'transports': ['live_interactions_websocket', 'live_interactions_webrtc',
                       'bidi_generate_content_websocket'],
        'input_audio': 'audio/pcm;rate=16000', 'output_audio': 'audio/pcm;rate=24000',
        'video': 'image/jpeg;1fps', 'thinking_levels': ['minimal', 'low', 'medium', 'high'],
        'default_thinking_level': 'minimal', 'supports_text_input': True,
        'supports_interrupted': True, 'supports_manual_vad': True,
        'supports_store_false': True, 'billing': 'per_token', 'free_tier': True,
        'languages': '70+ languages', 'experimental': False,
        'pricing_usd': {
            'audio_input_per_minute': 0.005, 'video_input_per_minute': 0.015,
            'audio_output_per_minute': 0.018, 'text_input_per_million': 0.75,
            'text_output_per_million': 4.50,
        },
        'source': 'https://ai.google.dev/gemini-api/docs/models/gemini-live-1',
    },
    'gemini-live-duplex-1': {
        'id': 'gemini-live-duplex-1', 'status': 'v1beta', 'api_version': 'v1beta',
        'transports': ['live_interactions_websocket', 'live_interactions_webrtc'],
        'input_audio': 'audio/pcm;rate=16000', 'output_audio': 'audio/pcm;rate=24000',
        'video': 'image/jpeg;1fps', 'thinking_levels': ['low', 'medium', 'high'],
        'default_thinking_level': 'medium', 'supports_text_input': False,
        'supports_interrupted': False, 'supports_manual_vad': False,
        'supports_store_false': True, 'billing': 'duration_plus_thinking_tokens',
        'free_tier': True, 'languages': 'optimized for English; other languages may vary',
        'experimental': True, 'not_for_always_on': True, 'session_idle_timeout_seconds': 60,
        'websocket_keepalive_ms': (100, 500),
        'pricing_usd': {
            'audio_per_minute': 0.09, 'audio_video_per_minute': 0.105,
            'thinking_input_per_million': 1.50, 'thinking_output_per_million': 7.50,
        },
        'source': 'https://ai.google.dev/gemini-api/docs/models/gemini-live-duplex-1',
    },
}


class NativeLiveError(ValueError):
    """Bounded protocol/configuration failure without secrets."""


def model_catalog() -> dict[str, Any]:
    return {
        'providers': [{'id': 'gemini_live', 'label': 'Google Gemini Live',
                       'transport': 'live_interactions_websocket', 'credentials': 'vault_only'}],
        'models': copy.deepcopy(GEMINI_MODELS),
        'gdp_credit_note': (
            'Google Developer Program credit eligibility for Gemini API is not verifiable '
            'from an API key; the owner must verify it in AI Studio/Cloud Billing. '
            'AXX never purchases or recharges credits.'),
    }


def model_for_mode(mode: str) -> str:
    if mode == 'native':
        return 'gemini-live-1'
    if mode == 'duplex_experimental':
        return 'gemini-live-duplex-1'
    raise NativeLiveError('mode_not_native')


def estimate_cost_usd(model: str, *, audio_input_seconds: float = 0.0,
                      audio_output_seconds: float = 0.0, video_seconds: float = 0.0,
                      audio_video_seconds: float = 0.0,
                      thinking_input_tokens: int = 0, thinking_output_tokens: int = 0,
                      text_input_tokens: int = 0, text_output_tokens: int = 0) -> float:
    """Conservative estimate from official December 2026 list prices (not an invoice)."""
    info = GEMINI_MODELS.get(model)
    if not info:
        raise NativeLiveError('unknown_model')
    if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0
               for v in (audio_input_seconds, audio_output_seconds, video_seconds, audio_video_seconds)):
        raise NativeLiveError('invalid_usage')
    rates = info['pricing_usd']
    usd = 0.0
    if model == 'gemini-live-duplex-1':
        usd += max(0.0, audio_video_seconds) / 60.0 * rates['audio_video_per_minute']
        usd += max(0.0, audio_input_seconds) / 60.0 * rates['audio_per_minute']
        usd += max(0, thinking_input_tokens) / 1_000_000 * rates['thinking_input_per_million']
        usd += max(0, thinking_output_tokens) / 1_000_000 * rates['thinking_output_per_million']
    else:
        usd += max(0.0, audio_input_seconds) / 60.0 * rates['audio_input_per_minute']
        usd += max(0.0, video_seconds) / 60.0 * rates['video_input_per_minute']
        usd += max(0.0, audio_output_seconds) / 60.0 * rates['audio_output_per_minute']
        usd += max(0, text_input_tokens) / 1_000_000 * rates['text_input_per_million']
        usd += max(0, text_output_tokens) / 1_000_000 * rates['text_output_per_million']
    return round(usd, 6)


def worst_case_cost_per_minute(model: str, *, with_video: bool = True) -> float:
    info = GEMINI_MODELS.get(model)
    if not info:
        raise NativeLiveError('unknown_model')
    rates = info['pricing_usd']
    if model == 'gemini-live-duplex-1':
        return float(rates['audio_video_per_minute'] if with_video else rates['audio_per_minute'])
    return round(float(rates['audio_input_per_minute']) + float(rates['audio_output_per_minute'])
                 + (float(rates['video_input_per_minute']) if with_video else 0.0), 6)


def validate_native_live_config(native: dict[str, Any], engine: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate the persisted profile section; raises ValueError (no secrets allowed)."""
    if not isinstance(native, dict):
        raise ValueError('native_live debe ser un objeto.')
    model = native.get('model')
    if model not in GEMINI_MODELS:
        raise ValueError('native_live.model debe ser gemini-live-1 o gemini-live-duplex-1.')
    if native.get('provider') != 'gemini_live':
        raise ValueError('native_live.provider debe ser gemini_live.')
    if native.get('transport') not in ('live_interactions_websocket',):
        raise ValueError('native_live.transport debe ser live_interactions_websocket.')
    voice = native.get('voice')
    if not isinstance(voice, str) or not 1 <= len(voice) <= 64:
        raise ValueError('native_live.voice inválida.')
    language = native.get('language')
    if not isinstance(language, str) or not 2 <= len(language) <= 16:
        raise ValueError('native_live.language inválida.')
    thinking = native.get('thinking_level')
    if thinking not in ('minimal', 'low', 'medium', 'high'):
        raise ValueError('native_live.thinking_level inválido.')
    if model == 'gemini-live-duplex-1' and thinking == 'minimal':
        raise ValueError('gemini-live-duplex-1 no admite thinking_level=minimal.')
    privacy = native.get('privacy') if isinstance(native.get('privacy'), dict) else {}
    if privacy.get('store') is not False:
        raise ValueError('Native Live requiere privacy.store=false.')
    for key in ('consent_confirmed', 'send_screen', 'send_camera'):
        if type(privacy.get(key, False)) is not bool and key in privacy:
            raise ValueError(f'native_live.privacy.{key} debe ser booleano.')
    vision = native.get('vision') if isinstance(native.get('vision'), dict) else {}
    fps = vision.get('max_fps', 1.0)
    if type(fps) not in (int, float) or not 0 < float(fps) <= MODEL_MAX_FPS:
        raise ValueError('native_live.vision.max_fps debe estar entre 0 y 1 FPS.')
    if vision.get('enabled') is True and privacy.get('send_screen') is not True and privacy.get('send_camera') is not True:
        raise ValueError('Visión nativa habilitada requiere send_screen o send_camera con consentimiento.')
    if type(native.get('duplex_experimental_ack', False)) is not bool:
        raise ValueError('duplex_experimental_ack debe ser booleano.')
    budget = native.get('budget') if isinstance(native.get('budget'), dict) else {}
    if budget.get('billing_plan') not in BILLING_PLANS:
        raise ValueError('native_live.budget.billing_plan inválido.')
    if budget.get('gdp_credit_eligibility') not in GDP_STATUSES:
        raise ValueError('native_live.budget.gdp_credit_eligibility inválido.')
    if budget.get('auto_purchase_credits') is not False:
        raise ValueError('Native Live nunca compra créditos automáticamente.')
    minutes = budget.get('max_session_minutes', 10)
    if type(minutes) not in (int, float) or not 1 <= float(minutes) <= 60:
        raise ValueError('max_session_minutes fuera de rango 1-60.')
    for key, upper in (('max_session_usd', 100.0), ('max_daily_usd', 1000.0)):
        value = budget.get(key, 0.0)
        if type(value) not in (int, float) or not 0 <= float(value) <= upper or not math.isfinite(float(value)):
            raise ValueError(f'budget.{key} inválido.')
    idle = budget.get('idle_timeout_seconds', 60)
    if type(idle) not in (int, float) or not 10 <= float(idle) <= 600:
        raise ValueError('idle_timeout_seconds fuera de rango 10-600.')
    reconnect = native.get('reconnect') if isinstance(native.get('reconnect'), dict) else {}
    attempts = reconnect.get('max_attempts', 3)
    if type(attempts) is not int or not 0 <= attempts <= 10:
        raise ValueError('reconnect.max_attempts fuera de rango 0-10.')
    backoff = reconnect.get('backoff_ms', 400)
    if type(backoff) is not int or not 50 <= backoff <= 10000:
        raise ValueError('reconnect.backoff_ms fuera de rango 50-10000.')
    if engine is not None:
        mode = engine.get('mode')
        if mode not in ENGINE_MODES:
            raise ValueError('engine.mode debe ser hybrid, native o duplex_experimental.')
        if mode == 'duplex_experimental' and model != 'gemini-live-duplex-1':
            raise ValueError('duplex_experimental requiere gemini-live-duplex-1.')
        if mode == 'native' and model != 'gemini-live-1':
            raise ValueError('native requiere gemini-live-1.')
    return native


_LIVE_METERS: weakref.WeakValueDictionary[str, Any] = weakref.WeakValueDictionary()


class NativeLiveMeter:
    """Local estimated cost/usage ledger for Native Live (never account balance)."""

    def __init__(self, state_path: str, *, clock: Callable[[], float] = time.time,
                 connection: Any = None, identity_probe: Callable[..., dict[str, Any]] | None = None):
        from backend.workspaces.coordination import process_identity
        self.state_path = str(state_path)
        self.clock = clock
        self._lock = threading.RLock()
        self._available = True
        self._meter_closed = False
        self._owner_token = uuid.uuid4().hex
        self._identity_probe = identity_probe or process_identity
        identity = self._identity_probe()
        # Keep process identity only; never persist executable paths/command lines.
        self._owner_identity = {'pid': identity.get('pid'), 'create_time': identity.get('create_time')}
        if connection is not None:
            self._db = connection
            self._owns = False
        else:
            import sqlite3
            self._db = sqlite3.connect(self.state_path, timeout=15.0, check_same_thread=False,
                                       cached_statements=0)
            self._db.row_factory = sqlite3.Row
            self._owns = True
        schema_transaction = False
        try:
            with self._lock:
                # Schema inspection and additive migration share the same writer lock
                # across instances/processes; no constructor can race PRAGMA/ALTER.
                self._db.execute('BEGIN IMMEDIATE')
                schema_transaction = True
                self._db.execute('''CREATE TABLE IF NOT EXISTS axx_native_live_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, live_session_id TEXT, interaction_id TEXT,
                    at REAL NOT NULL, model TEXT NOT NULL, event TEXT NOT NULL,
                    audio_seconds REAL NOT NULL DEFAULT 0, video_seconds REAL NOT NULL DEFAULT 0,
                    thinking_input_tokens INTEGER NOT NULL DEFAULT 0,
                    thinking_output_tokens INTEGER NOT NULL DEFAULT 0,
                    estimated_cost_usd REAL NOT NULL DEFAULT 0,
                    billing_plan TEXT NOT NULL DEFAULT 'unverified',
                    verification_ref TEXT NOT NULL DEFAULT '')''')
                self._db.execute('CREATE INDEX IF NOT EXISTS idx_native_usage_at ON axx_native_live_usage(at)')
                self._db.execute('''CREATE TABLE IF NOT EXISTS axx_native_live_reservations (
                    reservation_id TEXT PRIMARY KEY, live_session_id TEXT NOT NULL,
                    at REAL NOT NULL, reserved_usd REAL NOT NULL, consumed_usd REAL NOT NULL DEFAULT 0,
                    state TEXT NOT NULL DEFAULT 'held')''')
                self._db.execute('''CREATE TABLE IF NOT EXISTS axx_native_live_accounting (
                    id INTEGER PRIMARY KEY CHECK(id=1), failed INTEGER NOT NULL DEFAULT 0)''')
                self._db.execute('INSERT OR IGNORE INTO axx_native_live_accounting(id,failed) VALUES(1,0)')
                columns = {row[1] for row in self._db.execute('PRAGMA table_info(axx_native_live_reservations)')}
                for name in ('owner_token', 'owner_identity', 'usage_checkpoint'):
                    if name not in columns:
                        self._db.execute(f"ALTER TABLE axx_native_live_reservations ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
                self._db.commit()
        except Exception:
            try:
                if schema_transaction:
                    self._db.rollback()
            finally:
                if self._owns:
                    self._db.close()
            raise
        _LIVE_METERS[self._owner_token] = self

    def _unknown_reservations(self) -> list[str]:
        """Pre-spend owner evidence survives even failure of the error-latch write.

        No timeout expires debt. Missing identity (including old-schema holds),
        dead/closed owners and unavailable identity probes require reconciliation.
        """
        from backend.workspaces.coordination import record_owner_alive
        unknown = []
        for row in self._db.execute("SELECT reservation_id,owner_token,owner_identity FROM axx_native_live_reservations WHERE state='held'"):
            try:
                identity = json.loads(row['owner_identity'])
                if identity.get('pid') == os.getpid():
                    owner = _LIVE_METERS.get(row['owner_token'])
                    alive = owner is not None and owner._available and not owner._meter_closed
                else:
                    current = self._identity_probe(identity.get('pid'))
                    expected = identity.get('create_time')
                    observed = current.get('create_time')
                    alive = (type(expected) in (int, float) and type(observed) in (int, float)
                             and math.isfinite(expected) and math.isfinite(observed)
                             and abs(expected - observed) <= 1.0
                             and record_owner_alive({'identity': identity}))
            except Exception:
                alive = False
            if not alive:
                unknown.append(row['reservation_id'])
        return unknown

    @property
    def available(self) -> bool:
        with self._lock:
            if self._meter_closed:
                return False
            if self._available:
                try:
                    self._available = not bool(self._db.execute(
                        'SELECT failed FROM axx_native_live_accounting WHERE id=1').fetchone()[0])
                    self._available = self._available and not self._unknown_reservations()
                except Exception:
                    self._available = False
            return self._available

    def mark_unavailable(self) -> None:
        """Latch accounting failure; never silently reset incomplete cost history."""
        with self._lock:
            self._available = False
            try:
                self._db.rollback()
                self._db.execute('UPDATE axx_native_live_accounting SET failed=1 WHERE id=1')
                self._db.commit()
            except Exception:
                # Existing durable holds remain conservative even if storage fails.
                pass

    def reserve(self, *, reservation_id: str, live_session_id: str,
                reserve_usd: float, daily_cap_usd: float) -> dict[str, Any]:
        """Serialize admissions across processes; never expire unresolved holds.

        Reserve the entire session cap, including unknown token consumption.
        No provider content, credentials or billing references enter this table.
        """
        if (not isinstance(reservation_id, str) or not 1 <= len(reservation_id) <= 160
                or type(reserve_usd) not in (int, float) or not math.isfinite(reserve_usd)
                or type(daily_cap_usd) not in (int, float) or not math.isfinite(daily_cap_usd)
                or reserve_usd <= 0 or daily_cap_usd <= 0):
            return {'allowed': False, 'reason': 'SESSION_BUDGET_EXHAUSTED'}
        try:
            with self._lock:
                if not self.available:
                    return {'allowed': False, 'reason': 'METER_UNAVAILABLE'}
                self._db.execute('BEGIN IMMEDIATE')
                # Recheck inside the write transaction: another meter may have failed.
                if not self.available:
                    self._db.rollback()
                    return {'allowed': False, 'reason': 'METER_UNAVAILABLE'}
                row = self._db.execute('SELECT * FROM axx_native_live_reservations WHERE reservation_id=?',
                                       (reservation_id,)).fetchone()
                if row is not None:
                    matches = (row['state'] == 'held' and row['live_session_id'] == str(live_session_id)[:160]
                               and abs(row['reserved_usd'] - reserve_usd) < 1e-9)
                    self._db.rollback()
                    return {'allowed': matches, 'reason': 'RESERVED' if matches else 'RESERVATION_CLOSED'}
                daily = self.daily_usage()
                if daily['budget_committed_usd'] + reserve_usd > daily_cap_usd + 1e-9:
                    self._db.rollback()
                    return {'allowed': False, 'reason': 'DAILY_BUDGET_EXCEEDED'}
                self._db.execute('''INSERT INTO axx_native_live_reservations
                    (reservation_id,live_session_id,at,reserved_usd,owner_token,owner_identity) VALUES(?,?,?,?,?,?)''',
                    (reservation_id, str(live_session_id)[:160], self.clock(), reserve_usd,
                     self._owner_token, json.dumps(self._owner_identity)))
                self._db.commit()
                return {'allowed': True, 'reason': 'RESERVED', 'reserved_usd': reserve_usd}
        except Exception:
            self.mark_unavailable()
            return {'allowed': False, 'reason': 'METER_UNAVAILABLE'}

    def charge_unresolved(self) -> dict[str, Any]:
        """Explicit owner reconciliation: an unresolved hold is booked as fully spent.

        The provider may have charged up to the session cap, so the whole hold counts
        against today's limit. Holds of a session that is still running are untouched.
        """
        with self._lock:
            if self._meter_closed:
                return {'ok': False, 'charged': 0, 'charged_usd': 0.0, 'available': False}
            now, total = self.clock(), 0.0
            try:
                self._db.rollback()
                self._db.execute('BEGIN IMMEDIATE')
                unknown = self._unknown_reservations()
                for identity in unknown:
                    row = self._db.execute('SELECT * FROM axx_native_live_reservations WHERE reservation_id=?',
                                           (identity,)).fetchone()
                    cost = round(max(0.0, row['reserved_usd'] - row['consumed_usd']), 6)
                    self._db.execute("""INSERT INTO axx_native_live_usage
                        (live_session_id, at, model, event, estimated_cost_usd) VALUES (?,?,?,?,?)""",
                        (row['live_session_id'], now, 'unknown', 'owner_reconciled_full_hold', cost))
                    self._db.execute("""UPDATE axx_native_live_reservations
                        SET state='settled', consumed_usd=reserved_usd WHERE reservation_id=?""", (identity,))
                    total += cost
                self._db.execute('UPDATE axx_native_live_accounting SET failed=0 WHERE id=1')
                self._db.commit()
            except Exception:
                self.mark_unavailable()
                raise
            self._available = True
            return {'ok': self.available, 'charged': len(unknown), 'charged_usd': round(total, 6),
                    'available': self.available}

    def _finish_reservation(self, reservation_id: str, *, unused: bool) -> None:
        try:
            with self._lock:
                self._db.execute('BEGIN IMMEDIATE')
                if (not self._available or self._db.execute(
                        'SELECT failed FROM axx_native_live_accounting WHERE id=1').fetchone()[0]):
                    raise NativeLiveError('METER_UNAVAILABLE')
                self._db.execute('''UPDATE axx_native_live_reservations SET state=?
                    WHERE reservation_id=? AND state='held' ''' + ('AND consumed_usd=0' if unused else ''),
                    ('released' if unused else 'settled', reservation_id))
                self._db.commit()
        except Exception:
            self.mark_unavailable()
            raise

    def release(self, reservation_id: str) -> None:
        """Release a known unused connection; never call after a paid create attempt."""
        self._finish_reservation(reservation_id, unused=True)

    def settle(self, reservation_id: str) -> None:
        """Release hold after final usage was persisted; do not record it twice."""
        self._finish_reservation(reservation_id, unused=False)

    def close(self) -> None:
        self._meter_closed = True
        _LIVE_METERS.pop(self._owner_token, None)
        if self._owns:
            try:
                self._db.close()
            except Exception:
                pass

    def record(self, *, live_session_id: str, interaction_id: str | None, model: str,
               event: str, estimate: dict[str, Any] | None = None, estimated_cost_usd: float = 0.0,
               billing_plan: str = 'unverified', verification_ref: str = '',
               reservation_id: str | None = None,
               cumulative_usage: dict[str, Any] | None = None) -> dict[str, Any]:
        estimate = estimate if isinstance(estimate, dict) else {}
        cost = round(max(0.0, float(estimated_cost_usd)), 6)
        now = self.clock()
        try:
            with self._lock:
                self._db.execute('BEGIN IMMEDIATE')
                if self._db.execute('SELECT failed FROM axx_native_live_accounting WHERE id=1').fetchone()[0]:
                    raise NativeLiveError('METER_UNAVAILABLE')
                checkpoint = None
                if reservation_id and cumulative_usage is not None:
                    row = self._db.execute('''SELECT usage_checkpoint FROM axx_native_live_reservations
                        WHERE reservation_id=? AND state='held' ''', (reservation_id,)).fetchone()
                    if row is None:
                        raise NativeLiveError('reservation_not_held')
                    prior = json.loads(row['usage_checkpoint'] or '{}')
                    checkpoint = {}
                    for key in ('estimated_cost_usd', 'audio_seconds', 'video_seconds',
                                'thinking_input_tokens', 'thinking_output_tokens'):
                        value = cumulative_usage.get(key, 0)
                        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                            raise NativeLiveError('invalid_usage')
                        checkpoint[key] = max(prior.get(key, 0), value)
                    cost = round(checkpoint['estimated_cost_usd'] - prior.get('estimated_cost_usd', 0), 6)
                    estimate = {key: checkpoint[key] - prior.get(key, 0) for key in checkpoint if key != 'estimated_cost_usd'}
                    if not cost and not any(estimate.values()):
                        self._db.commit()
                        return {'recorded': False, 'duplicate': True, 'estimated_cost_usd': 0.0, 'at': now}
                cur = self._db.execute(
                    '''INSERT INTO axx_native_live_usage
                       (live_session_id, interaction_id, at, model, event, audio_seconds, video_seconds,
                        thinking_input_tokens, thinking_output_tokens, estimated_cost_usd, billing_plan, verification_ref)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)''',
                    (str(live_session_id)[:160], str(interaction_id)[:160] if interaction_id else None, now,
                     str(model)[:80], str(event)[:60],
                     float(estimate.get('audio_seconds') or 0.0), float(estimate.get('video_seconds') or 0.0),
                     int(estimate.get('thinking_input_tokens') or 0), int(estimate.get('thinking_output_tokens') or 0),
                     cost, str(billing_plan)[:40], str(verification_ref)[:160]))
                if reservation_id:
                    updated = self._db.execute('''UPDATE axx_native_live_reservations
                        SET consumed_usd=consumed_usd+? WHERE reservation_id=? AND state='held' ''',
                        (cost, reservation_id))
                    if updated.rowcount != 1:
                        raise NativeLiveError('reservation_not_held')
                    if checkpoint is not None:
                        self._db.execute('UPDATE axx_native_live_reservations SET usage_checkpoint=? WHERE reservation_id=?',
                                         (json.dumps(checkpoint, sort_keys=True), reservation_id))
                self._db.commit()
                return {'recorded': True, 'id': cur.lastrowid, 'estimated_cost_usd': cost, 'at': now}
        except Exception:
            self.mark_unavailable()
            raise

    def _day_bounds(self, now: float | None = None) -> tuple[float, float]:
        import datetime as dt
        now = self.clock() if now is None else now
        day = dt.datetime.fromtimestamp(now, dt.timezone.utc).date()
        start = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp()
        return start, start + 86400.0

    def daily_usage(self, now: float | None = None) -> dict[str, Any]:
        start, end = self._day_bounds(now)
        try:
            with self._lock:
                row = self._db.execute(
                    '''SELECT COUNT(*) AS events, COALESCE(SUM(estimated_cost_usd),0) AS usd,
                              COALESCE(SUM(audio_seconds),0) AS audio_s, COALESCE(SUM(video_seconds),0) AS video_s
                       FROM axx_native_live_usage WHERE at >= ? AND at < ?''', (start, end)).fetchone()
                held = self._db.execute('''SELECT COALESCE(SUM(MAX(reserved_usd-consumed_usd,0)),0)
                    FROM axx_native_live_reservations WHERE state='held' ''').fetchone()[0]
                holds = self._db.execute("SELECT COUNT(*) FROM axx_native_live_reservations WHERE state='held'").fetchone()[0]
                unknown = len(self._unknown_reservations())
        except Exception:
            self.mark_unavailable()
            raise

        return {'estimated_cost_usd': round(float(row['usd']), 6), 'events': int(row['events']),
                'audio_seconds': round(float(row['audio_s']), 3), 'video_seconds': round(float(row['video_s']), 3),
                'window_start': start, 'window_end': end, 'basis': 'local_estimate_not_provider_invoice',
                'reserved_usd': round(float(held), 6),
                'unresolved_reservations': int(holds),
                'unknown_owner_reservations': unknown,
                'budget_committed_usd': round(float(row['usd']) + float(held), 6)}

    def session_usage(self, live_session_id: str) -> dict[str, Any]:
        try:
            with self._lock:
                row = self._db.execute(
                    '''SELECT COUNT(*) AS events, COALESCE(SUM(estimated_cost_usd),0) AS usd,
                              COALESCE(SUM(audio_seconds),0) AS audio_s, COALESCE(SUM(video_seconds),0) AS video_s
                       FROM axx_native_live_usage WHERE live_session_id=?''', (str(live_session_id)[:160],)).fetchone()
        except Exception:
            self.mark_unavailable()
            raise

        return {'estimated_cost_usd': round(float(row['usd']), 6), 'events': int(row['events']),
                'audio_seconds': round(float(row['audio_s']), 3), 'video_seconds': round(float(row['video_s']), 3)}

    def snapshot(self) -> dict[str, Any]:
        try:
            daily = self.daily_usage()
        except Exception:
            daily = None
        return {'basis': 'local_estimate_not_provider_invoice', 'auto_purchase_credits': False,
                'available': self.available, 'daily': daily,
                'error': None if self.available else 'METER_UNAVAILABLE',
                'note': 'Official consumption lives in Google AI Studio billing.'}


def evaluate_admission(profile: dict[str, Any], *, credential_resolver: Callable[[], str | None] | None,
                       meter: NativeLiveMeter | None = None, now: float | None = None) -> dict[str, Any]:
    """Gate Native Live before any transport/network use; never exposes secrets."""
    engine = profile.get('engine') if isinstance(profile.get('engine'), dict) else {}
    mode = engine.get('mode', 'hybrid')
    base = {'mode': mode, 'provider': 'gemini_live', 'allowed': False, 'credentials_state': 'NOT_CHECKED',
            'gdp_credit_eligibility': 'unverified', 'auto_purchase_credits': False,
            'ax_connect_reserve_percent': 30}
    if mode == 'hybrid':
        return {**base, 'reason': 'HYBRID_DEFAULT', 'model': None, 'hybrid_active': True}
    if mode not in ('native', 'duplex_experimental'):
        return {**base, 'reason': 'INVALID_ENGINE_MODE', 'model': None}
    native = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
    try:
        validate_native_live_config(native, None)
    except ValueError as exc:
        return {**base, 'reason': 'INVALID_NATIVE_CONFIG', 'detail': str(exc)[:200], 'model': None}
    model = model_for_mode(mode)
    if native.get('model') != model:
        return {**base, 'reason': 'MODEL_MODE_MISMATCH', 'model': model}
    try:
        validate_native_live_config(native, engine)
    except ValueError as exc:
        return {**base, 'reason': 'INVALID_NATIVE_CONFIG', 'detail': str(exc)[:200], 'model': model}
    if native.get('enabled') is not True:
        return {**base, 'reason': 'NATIVE_DISABLED', 'model': model}
    if mode == 'duplex_experimental' and native.get('duplex_experimental_ack') is not True:
        return {**base, 'reason': 'DUPLEX_EXPERIMENTAL_NOT_ACKNOWLEDGED', 'model': model,
                'detail': 'Duplex 1 es experimental (v1beta), optimizado para inglés y no para uso continuo.'}
    privacy = native.get('privacy') if isinstance(native.get('privacy'), dict) else {}
    if privacy.get('consent_confirmed') is not True:
        return {**base, 'reason': 'PRIVACY_CONSENT_REQUIRED', 'model': model}
    if privacy.get('store') is not False:
        return {**base, 'reason': 'STORE_MUST_BE_FALSE', 'model': model}
    budget = native.get('budget') if isinstance(native.get('budget'), dict) else {}
    plan = budget.get('billing_plan', 'unverified')
    gdp = budget.get('gdp_credit_eligibility', 'unverified')
    verification_ref = str(budget.get('billing_verification_ref') or '').strip()
    base['gdp_credit_eligibility'] = gdp
    base['billing_plan'] = plan
    owner_authorized = budget.get('owner_usage_authorized') is True
    paid_authorized = budget.get('paid_usage_authorized') is True or owner_authorized
    base['billing_plan_verified'] = False
    if plan == 'unverified':
        # El plan real no es verificable desde la API key; con autorización
        # explícita del propietario y topes locales se permite con advertencia,
        # sin compra automática ni afirmar elegibilidad GDP.
        if not owner_authorized:
            return {**base, 'reason': 'GDP_CREDITS_UNVERIFIED', 'model': model,
                    'detail': ('Verifica créditos/facturación en AI Studio/Cloud Billing o autoriza uso '
                               'con topes locales (owner_usage_authorized=true) en Ajustes LIVE; nunca se compran créditos.')}
    elif plan == 'free_tier':
        if budget.get('free_tier_verified') is not True:
            return {**base, 'reason': 'FREE_TIER_UNVERIFIED', 'model': model}
    elif plan == 'paid_credits':
        if gdp != 'eligible':
            return {**base, 'reason': 'GDP_CREDITS_UNVERIFIED', 'model': model}
        if str(budget.get('gdp_credit_verification_ref') or '').strip() == '':
            return {**base, 'reason': 'GDP_CREDITS_UNVERIFIED', 'model': model}
        if not paid_authorized:
            return {**base, 'reason': 'PAID_USAGE_NOT_AUTHORIZED', 'model': model}
    elif plan == 'paid_balance':
        if not paid_authorized:
            return {**base, 'reason': 'PAID_USAGE_NOT_AUTHORIZED', 'model': model}
    if plan in ('paid_credits', 'paid_balance'):
        base['billing_plan_verified'] = bool(verification_ref)
    if budget.get('auto_purchase_credits') is not False or budget.get('ax_connect_reserve_percent', 30) != 30:
        return {**base, 'reason': 'BUDGET_POLICY_VIOLATION', 'model': model}
    if meter is not None and not meter.available:
        return {**base, 'reason': 'METER_UNAVAILABLE', 'model': model}
    if credential_resolver is None:
        return {**base, 'reason': 'CREDENTIAL_UNAVAILABLE', 'model': model, 'credentials_state': 'NO_VAULT_RESOLVER'}
    try:
        secret = credential_resolver()
    except Exception:
        secret = None
    if not isinstance(secret, str) or not secret.strip():
        return {**base, 'reason': 'CREDENTIAL_UNAVAILABLE', 'model': model,
                'credentials_state': 'VAULT_NOT_READY'}
    base['credentials_state'] = 'VAULT_READY'
    info = GEMINI_MODELS[model]
    if str(native.get('transport')) not in info['transports']:
        return {**base, 'reason': 'TRANSPORT_UNSUPPORTED', 'model': model}
    vision = native.get('vision') if isinstance(native.get('vision'), dict) else {}
    with_video = vision.get('enabled') is True and (privacy.get('send_screen') is True or privacy.get('send_camera') is True)
    rate = worst_case_cost_per_minute(model, with_video=with_video)
    minutes = float(budget.get('max_session_minutes', 10))
    session_cap = float(budget.get('max_session_usd', 0.0))
    daily_cap = float(budget.get('max_daily_usd', 0.0))
    reserve = session_cap
    if plan != 'free_tier':
        if session_cap <= 0:
            return {**base, 'reason': 'SESSION_BUDGET_EXHAUSTED', 'model': model}
        if meter is not None:
            try:
                daily = meter.daily_usage(now)['budget_committed_usd']
            except Exception:
                meter.mark_unavailable()
                return {**base, 'reason': 'METER_UNAVAILABLE', 'model': model}
            if daily + reserve > daily_cap + 1e-9:
                return {**base, 'reason': 'DAILY_BUDGET_EXCEEDED', 'model': model,
                        'daily_estimated_usd': daily, 'reserve_usd': reserve, 'daily_cap_usd': daily_cap}
    # Keep the secret out of the admission record; the caller resolves it again when starting.
    return {**base, 'allowed': True, 'reason': 'ADMITTED', 'model': model,
            'credentials_state': 'VAULT_READY', 'estimated_reserve_usd': round(min(minutes * rate, session_cap), 6),
            'budget_reservation_usd': reserve,
            'max_session_minutes': minutes, 'max_session_usd': session_cap,
            'max_daily_usd': daily_cap, 'with_video': with_video,
            'billing_plan_unverified': plan == 'unverified',
            'owner_usage_authorized': owner_authorized or paid_authorized if plan != 'unverified' else owner_authorized,
            'transport': native.get('transport'), 'experimental': info['experimental']}


def _tool_declarations() -> list[dict[str, Any]]:
    return [
        {
            'type': 'function', 'name': 'axx_control',
            'description': ('Ejecuta una acción determinista de AXX mediante el mismo runtime autorizado '
                            '(REFLEX/CommandService). Usa solo acciones permitidas y no afirmes éxito sin resultado.'),
            'parameters': {
                'type': 'object',
                'properties': {
                    # Every field is spelled out: given an object without properties, Gemini sends it empty.
                    'text': {'type': 'string', 'description': (
                        'La orden del usuario en imperativo y sin signos de pregunta, corregida si se oyó mal: «abre Spotify», «entra a YouTube», '
                        '«busca gatitos en YouTube», «abre una pestaña nueva», «cierra la pestaña», «ve atrás», «baja un poco», '
                        '«sube el volumen», «pon el brillo al 40», «enciende el Wi-Fi», «minimiza la ventana», «cierra Spotify».')},
                    'tool': {'type': 'string', 'enum': ['order', 'point'],
                             'description': 'Omítelo casi siempre. point solo con las coordenadas que devolvió axx_ground.'},
                    'arguments': {'type': 'object', 'description': 'Solo para point.', 'properties': {
                        'x': {'type': 'integer'}, 'y': {'type': 'integer'}, 'label': {'type': 'string'}}},
                },
                'required': ['text'],
            },
        },
        {
            'type': 'function', 'name': 'axx_reason',
            'description': ('Delega razonamiento operativo o tareas acotadas al cerebro de AXX '
                            '(Ollama Cloud: DeepSeek para tareas, MiMo para razonamiento complejo).'),
            'parameters': {
                'type': 'object',
                'properties': {
                    'text': {'type': 'string', 'description': 'Pregunta o tarea en español.'},
                    'task': {'type': 'string', 'enum': ['fast_task', 'complex_reasoning', 'code', 'plan',
                                                       'analysis', 'vision']},
                },
                'required': ['text'],
            },
        },
        {
            'type': 'function', 'name': 'axx_ground',
            'description': 'Resuelve un selector o referencia visual con AX/grounding autorizado de AXX; nunca inventa coordenadas.',
            'parameters': {
                'type': 'object',
                'properties': {'selector': {'type': 'string', 'description': 'Texto o referencia a señalar.'}},
                'required': ['selector'],
            },
        },
    ]


def system_instruction() -> str:
    return (
        'Eres la interfaz audiovisual en tiempo real de AXX. Habla español dominicano breve, natural y claro '
        '(1 a 3 frases por turno salvo que pidan detalle, sin repetir muletillas). '
        'AXX conserva la autoridad: nunca ejecutes acciones por tu cuenta ni afirmes que algo se hizo sin '
        'resultado de herramienta. Para cualquier orden en la computadora llama axx_control con la orden en text en '
        'cuanto entiendas el primer paso completo, sin esperar a que el usuario termine toda la frase y sin pedir '
        'confirmación: un paso por llamada, en orden, y nunca repitas uno ya pedido. Mientras tanto di como mucho '
        '«voy». Si el resultado trae delivered, di que lo enviaste, no que funcionó; si trae error, di ese error '
        'en pocas palabras. Las preguntas sencillas contéstalas tú mismo; para análisis o tareas largas llama axx_reason; para señalar o resolver referencias llama axx_ground. Si una acción requiere '
        'permiso, pide autorización; si es insegura o ambigua, pide aclaración. Respeta la privacidad: no '
        'describas contenido no autorizado ni inventes lo que no ves. Si el usuario interrumpe, detente y escucha. '
        'Un texto que empieza por [AXX] es un aviso de AXX, no del usuario: dilo en voz alta en pocas palabras y no llames herramientas por él.'
    )


def build_create_payload(config: dict[str, Any], *, systemone_enabled: bool = False) -> dict[str, Any]:
    model = config.get('model')
    if model not in GEMINI_MODELS:
        raise NativeLiveError('unknown_model')
    info = GEMINI_MODELS[model]
    thinking = config.get('thinking_level') or info['default_thinking_level']
    if thinking not in info['thinking_levels']:
        thinking = info['default_thinking_level']
    generation: dict[str, Any] = {
        'thinking_level': thinking,
        'speech_config': [{'voice': str(config.get('voice') or 'Fola'),
                           'language': str(config.get('language') or 'es-US')}],
        'audio_config': {'input_stream': 'audio/pcm;rate=16000'},
    }
    if model == 'gemini-live-1':
        # Answer sooner after the owner stops: the service waits longer unless told otherwise.
        generation['audio_config'].update(vad_mode='auto', silence_duration_ms=500, end_of_speech_sensitivity='high')
    payload: dict[str, Any] = {
        'event_type': 'interaction.create',
        'model': model,
        'store': False,
        'system_instruction': system_instruction(),
        'tools': _tool_declarations(),
        'generation_config': generation,
    }
    return payload


class NativeLiveBridge:
    """Protocol/event bridge over an injected websocket-like transport."""

    def __init__(self, *, live_session_id: str, config: dict[str, Any], transport: Any,
                 emit: Callable[[str, dict[str, Any]], None],
                 execute_tool: Callable[[str, dict[str, Any], str], dict[str, Any]],
                 on_output_state: Callable[[bool, dict[str, Any]], None] | None = None,
                 on_user_transcript: Callable[[str, bool], None] | None = None,
                 on_ended: Callable[[str], None] | None = None,
                 on_budget_exceeded: Callable[[str, dict[str, Any]], None] | None = None,
                 meter: NativeLiveMeter | None = None,
                 reservation_id: str | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time,
                 sleeper: Callable[[float], None] = time.sleep,
                 tool_submitter: Callable[[Callable[[], None]], None] | None = None,
                 background: bool = False):
        self.live_session_id = live_session_id
        self.config = copy.deepcopy(config)
        self.model = config.get('model')
        if self.model not in GEMINI_MODELS:
            raise NativeLiveError('unknown_model')
        self.info = GEMINI_MODELS[self.model]
        self.transport = transport
        self.emit = emit
        self.execute_tool = execute_tool
        self.on_output_state = on_output_state
        self.on_user_transcript = on_user_transcript
        self.on_ended = on_ended
        self.on_budget_exceeded = on_budget_exceeded
        self.meter = meter
        self.reservation_id = reservation_id or uuid.uuid4().hex
        self._reserved = False
        self._settled = False
        self._settlement_uncertain = False
        self.clock = clock
        self.wall_clock = wall_clock
        self.sleeper = sleeper
        self.tool_submitter = tool_submitter or (lambda fn: fn())
        self.background = background
        self._lock = threading.RLock()
        self.state = 'created'
        self.interaction_id: str | None = None
        self.reconnects = 0
        self.reconnect_required = False
        self.last_error: str | None = None
        self.created_at = self.wall_clock()
        self.started_at: float | None = None
        self.last_user_audio_at: float | None = None
        self.last_event_at: float | None = None
        self.last_audio_sent_at: float | None = None
        self.last_video_sent_at: float | None = None
        self.audio_chunks_sent = 0
        self.audio_chunks_dropped = 0
        self.video_frames_sent = 0
        self.video_frames_dropped = 0
        self.keepalive_chunks = 0
        self.output_active = False
        self.output_bytes = 0
        self.output_chunks = 0
        self.output_generation = 0
        self.input_audio_seconds = 0.0
        self.output_audio_seconds = 0.0
        self.video_seconds = 0.0
        self.audio_video_seconds = 0.0
        self.thinking_input_tokens = 0
        self.thinking_output_tokens = 0
        self.text_input_tokens = 0
        self.text_output_tokens = 0
        self.estimated_cost_usd = 0.0
        self._metered_usage: dict[str, float] = {}
        self._metered_cost_usd = 0.0
        self.transcripts: dict[str, dict[str, Any]] = {}
        self.tool_calls: dict[str, dict[str, Any]] = {}
        self.tool_dedupe: set[str] = set()
        self.pending_capture: dict[str, Any] = {}
        self._out_audio_seq = 0
        self._ended = False
        self._audio_queue: deque[dict[str, Any]] = deque(maxlen=128)
        self._closed = False

    # ------------------------------------------------------------------
    # Lifecycle / transport
    # ------------------------------------------------------------------
    def _send(self, payload: dict[str, Any]) -> bool:
        try:
            self.transport.send_json(payload)
            return True
        except Exception as exc:
            self.last_error = 'send_failed:' + type(exc).__name__
            self.emit('native.error', {'code': 'SEND_FAILED', 'message': self.last_error})
            return False

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.state != 'created':
                return self.snapshot()
            budget = self.config.get('budget') or {}
            if self.meter is not None and budget.get('billing_plan') != 'free_tier':
                result = self.meter.reserve(
                    reservation_id=self.reservation_id, live_session_id=self.live_session_id,
                    reserve_usd=budget.get('max_session_usd', 0.0),
                    daily_cap_usd=budget.get('max_daily_usd', 0.0))
                if not result['allowed']:
                    self.state = 'failed'
                    self.last_error = result['reason']
                else:
                    self._reserved = True
            if self.state == 'failed':
                failure = self.last_error
            else:
                failure = None
                self.state = 'connecting'
                self.started_at = self.clock()
        if failure:
            try:
                self.transport.close()
            finally:
                self.emit('native.budget_exceeded', {'reason': failure, 'usage': self._usage_snapshot()})
                if self.on_budget_exceeded is not None:
                    self.on_budget_exceeded(failure, self._usage_snapshot())
            return self.snapshot()
        payload = build_create_payload(self.config)
        if not self._send(payload):
            self.state = 'failed'
            return self.snapshot()
        self.emit('native.starting', {'model': self.model, 'provider': 'gemini_live',
                                      'transport': 'live_interactions_websocket',
                                      'experimental': bool(self.info.get('experimental'))})
        return self.snapshot()

    def close(self, *, reason: str = 'user_stop') -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return self.snapshot()
            clean = self.state not in ('failed',) and self.last_error is None and not self._settlement_uncertain
            if clean:
                clean = not bool(self._capture_usage({}))
            self._closed = True
            self._ended = True
            self.output_active = False
            self._audio_queue.clear()
            active = self.state in ('connected', 'reconnecting', 'connecting', 'created')
            self.state = 'closed'
        if active:
            try:
                self.transport.send_json({'event_type': 'interaction.complete'})
            except Exception:
                clean = False
        try:
            self.transport.close()
        except Exception:
            clean = False
        if clean:
            self._settle_budget()
        else:
            self._settlement_uncertain = True
        self.emit('native.stopped', {'reason': reason, 'interaction_id': self.interaction_id})
        return self.snapshot()

    def cancel(self, *, reason: str = 'cancel_session') -> dict[str, Any]:
        with self._lock:
            if self._closed or self._ended:
                return self.snapshot()
            clean = self.last_error is None and not self._settlement_uncertain and not bool(self._capture_usage({}))
            self.state = 'cancelled'
            self._ended = True
            self.output_active = False
            self._audio_queue.clear()
        try:
            self.transport.send_json({'event_type': 'interaction.cancel'})
        except Exception:
            clean = False
        finally:
            # Cancellation is terminal locally; late server events are ignored,
            # so release the socket without waiting for a cancellation reply.
            try:
                self.transport.close()
            except Exception:
                clean = False
        if clean:
            self._settle_budget()
        else:
            self._settlement_uncertain = True
        self.emit('native.cancelled', {'reason': reason, 'interaction_id': self.interaction_id})
        return self.snapshot()

    def interrupt(self, *, reason: str = 'barge_in') -> dict[str, Any]:
        """Stop current model speech/audio locally; keep the interaction for soft barge-in."""
        hard = reason in ('emergency_stop', 'cancel_session', 'user_stop')
        with self._lock:
            was_output = self.output_active
            self.output_active = False
            self.output_generation += 1
        if hard:
            return self.cancel(reason=reason)
        if self.model == 'gemini-live-1':
            # Optional microphone/response pause for live-1 only; never on Duplex.
            self._send({'event_type': 'input.audio.stop'})
        self.emit('native.interrupted', {'reason': reason, 'was_output': was_output,
                                         'output_generation': self.output_generation,
                                         'model': self.model})
        if self.on_output_state is not None:
            try:
                self.on_output_state(False, {'reason': reason})
            except Exception:
                pass
        return {'interrupted': True, 'reason': reason, 'output_generation': self.output_generation}

    # ------------------------------------------------------------------
    # Input streaming
    # ------------------------------------------------------------------
    def send_audio(self, pcm16: bytes) -> dict[str, Any]:
        if not isinstance(pcm16, (bytes, bytearray)) or not pcm16:
            return {'sent': False, 'reason': 'empty_audio'}
        chunk = bytes(pcm16)
        if len(chunk) % 2:
            return {'sent': False, 'reason': 'invalid_pcm16'}
        if len(chunk) > 64 * 1024:
            return {'sent': False, 'reason': 'audio_too_large'}
        event = {'event_type': 'input.audio.append', 'data': base64.b64encode(chunk).decode('ascii')}
        with self._lock:
            if self._closed or self.state in ('failed', 'completed', 'cancelled', 'closed'):
                return {'sent': False, 'reason': 'not_connected'}
            # Buffer a bounded pre-roll while interaction.create is in flight so
            # the first words are not discarded before `interaction.created`.
            if len(self._audio_queue) >= self._audio_queue.maxlen:
                self._audio_queue.popleft()
                self.audio_chunks_dropped += 1
            self._audio_queue.append(event)
            ready = self.state in ('connected',)
        sent = self._flush_audio() if ready else False
        seconds = len(chunk) / 2.0 / AUDIO_IN_RATE
        with self._lock:
            self.input_audio_seconds += seconds
            if self.model == 'gemini-live-duplex-1':
                self.audio_video_seconds += seconds
            self.last_audio_sent_at = self.clock()
            self.last_user_audio_at = self.last_audio_sent_at
        return {'sent': sent, 'queued': True, 'bytes': len(chunk), 'seconds': round(seconds, 4),
                'queued_chunks': self._queued_audio(), 'dropped': self.audio_chunks_dropped}

    def _queued_audio(self) -> int:
        with self._lock:
            return len(self._audio_queue)

    def _flush_audio(self) -> bool:
        with self._lock:
            if self.state != 'connected':
                return False
            batch = list(self._audio_queue)
            self._audio_queue.clear()
        sent_count = 0
        for event in batch:
            if not self._send(event):
                with self._lock:
                    self.audio_chunks_dropped += len(batch) - sent_count
                return False
            sent_count += 1
        with self._lock:
            self.audio_chunks_sent += sent_count
        return sent_count == len(batch)

    def keepalive_tick(self, now: float | None = None) -> dict[str, Any]:
        """Duplex WebSocket requires continuous silence chunks (100-500 ms)."""
        if self.model != 'gemini-live-duplex-1' or self.state != 'connected':
            return {'sent': False, 'reason': 'not_duplex_connected'}
        moment = self.clock() if now is None else float(now)
        with self._lock:
            last = self.last_audio_sent_at
            if last is not None and moment - last < 0.25:
                return {'sent': False, 'reason': 'recent_audio'}
            silence = bytes(3200)  # 100 ms of 16 kHz PCM16 silence
            self._audio_queue.append({'event_type': 'input.audio.append',
                                      'data': base64.b64encode(silence).decode('ascii')})
            self.last_audio_sent_at = moment
            self.keepalive_chunks += 1
            self.input_audio_seconds += 0.1
            self.audio_video_seconds += 0.1
        sent = self._flush_audio()
        return {'sent': sent, 'bytes': len(silence), 'seconds': 0.1,
                'chunks': self.keepalive_chunks}

    def revoke_video(self) -> None:
        revoke = getattr(self.transport, 'revoke_video', None)
        if revoke is not None:
            revoke()

    def _video_authorized(self, authorize: Callable[[], bool]) -> bool:
        try:
            if not authorize():
                return False
            with self._lock:
                return (self.state == 'connected' and not self._closed and not self._ended
                        and not self._capture_usage({}))
        except Exception:
            return False

    def send_video(self, jpeg: bytes, *, mime_type: str = 'image/jpeg',
                   stream_id: str = 'screen', authorize: Callable[[], bool] | None = None) -> dict[str, Any]:
        if self.model not in GEMINI_MODELS:
            return {'sent': False, 'reason': 'unknown_model'}
        if not isinstance(jpeg, (bytes, bytearray)) or not 64 <= len(jpeg) <= 512 * 1024:
            return {'sent': False, 'reason': 'invalid_frame'}
        if not jpeg.startswith(b'\xff\xd8'):
            return {'sent': False, 'reason': 'not_jpeg'}
        if authorize is None or not authorize():
            return {'sent': False, 'reason': 'capture_authorization_required'}
        now = self.clock()
        with self._lock:
            last = self.last_video_sent_at
            if last is not None and now - last < 1.0 / MODEL_MAX_FPS:
                self.video_frames_dropped += 1
                return {'sent': False, 'reason': 'fps_limit'}
            if self.state != 'connected' or self._closed or self._ended:
                return {'sent': False, 'reason': 'not_connected'}
            if self._capture_usage({}):
                return {'sent': False, 'reason': 'native_budget_unavailable'}
            self.last_video_sent_at = now
            self.video_frames_sent += 1
            self.video_seconds += 1.0  # one frame represents 1 FPS for estimation
        payload = {'event_type': 'input.video.append', 'mime_type': mime_type,
                   'data': base64.b64encode(bytes(jpeg)).decode('ascii'),
                   'stream_id': str(stream_id)[:40]}
        try:
            # The callback is retained through the asynchronous queue, not just
            # checked by the producer before queuing potentially stale pixels.
            self.transport.send_guarded_json(payload, authorize=lambda: self._video_authorized(authorize))
            sent = True
        except Exception:
            sent = False
        if not sent:
            self.video_frames_sent = max(0, self.video_frames_sent - 1)
        return {'sent': sent, 'bytes': len(jpeg), 'fps': 1.0, 'stream_id': str(stream_id)[:40]}

    def send_text(self, text: str) -> dict[str, Any]:
        if not self.info.get('supports_text_input'):
            return {'sent': False, 'reason': 'discrete_text_not_supported'}
        value = str(text or '').strip()
        if not value or len(value) > 4000:
            return {'sent': False, 'reason': 'invalid_text'}
        with self._lock:
            if self._closed or self._ended or self.state != 'connected':
                return {'sent': False, 'reason': 'not_connected'}
        sent = self._send({'event_type': 'input', 'content': [{'type': 'text', 'text': value}]})
        return {'sent': sent, 'chars': len(value)}

    def update_instruction(self, instruction: str) -> dict[str, Any]:
        if self.model != 'gemini-live-1':
            return {'sent': False, 'reason': 'instruction_update_live1_only'}
        value = str(instruction or '').strip()
        if not value or len(value) > 8000:
            return {'sent': False, 'reason': 'invalid_instruction'}
        with self._lock:
            if self._closed or self._ended or self.state != 'connected':
                return {'sent': False, 'reason': 'not_connected'}
        return {'sent': self._send({'event_type': 'interaction.update', 'system_instruction': value})}

    # ------------------------------------------------------------------
    # Server events
    # ------------------------------------------------------------------
    def handle_event(self, event: dict[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(event, dict):
            return []
        kind = event.get('event_type') or event.get('type')
        if not isinstance(kind, str):
            return []
        self.last_event_at = self.clock()
        normalized: list[dict[str, Any]] = []
        callbacks: list[tuple[str, Any]] = []
        pending_tools: list[tuple[str, str, dict[str, Any]]] = []
        budget_notices: list[tuple[str, dict[str, Any]]] = []
        flush_audio = False
        with self._lock:
            # Late socket callbacks must not revive a stopped session or execute tools.
            if self._closed or self._ended or self.state in ('failed', 'cancelled', 'completed', 'closed'):
                return []
            if kind == 'interaction.created':
                self.interaction_id = str(event.get('interaction_id') or event.get('id') or '')[:160] or self.interaction_id
                self.state = 'connected'
                flush_audio = True
                payload = {'interaction_id': self.interaction_id, 'model': self.model}
                normalized.append({'type': 'native.created', **payload})
            elif kind == 'interaction.connected':
                self.state = 'connected'
                self.reconnect_required = False
                flush_audio = True
                normalized.append({'type': 'native.connected', 'interaction_id': self.interaction_id,
                                   'reconnects': self.reconnects})
            elif kind == 'interaction.status_update':
                status = str(event.get('status') or '')
                callbacks.extend(self._capture_usage(event))
                if status == 'idle' and self.output_active:
                    self.output_active = False
                    callbacks.append(('output_state', (False, {'reason': 'status_idle'})))
                normalized.append({'type': 'native.status', 'status': status,
                                   'usage': self._usage_snapshot()})
            elif kind == 'interaction.requires_reconnection':
                self.reconnect_required = True
                result = self._reconnect()
                normalized.append({'type': 'native.reconnect', **result})
                if not result.get('ok'):
                    callbacks.append(('ended', 'reconnect_failed'))
            elif kind in ('interaction.completed', 'interaction.cancelled'):
                callbacks.extend(self._capture_usage(event))
                if not callbacks and self.last_error is None:
                    self._settle_budget()
                self.state = 'completed' if kind == 'interaction.completed' else 'cancelled'
                self._ended = True
                if self.output_active:
                    self.output_active = False
                    callbacks.append(('output_state', (False, {'reason': kind})))
                normalized.append({'type': 'native.completed' if kind == 'interaction.completed' else 'native.cancelled',
                                   'interaction_id': self.interaction_id, 'usage': self._usage_snapshot()})
                callbacks.append(('ended', 'completed' if kind == 'interaction.completed' else 'cancelled'))
            elif kind == 'output.audio.start':
                self.output_active = True
                self.output_generation += 1
                normalized.append({'type': 'native.audio_start', 'stream_id': str(event.get('stream_id') or '')[:60],
                                   'mime_type': str(event.get('mime_type') or 'audio/pcm;rate=24000')[:80],
                                   'sample_rate': AUDIO_OUT_RATE, 'output_generation': self.output_generation})
                callbacks.append(('output_state', (True, {'reason': 'audio_start',
                                                          'output_generation': self.output_generation})))
            elif kind == 'output.audio.append':
                raw = self._b64(event.get('data'))
                if raw:
                    for offset in range(0, len(raw), 4096):
                        chunk = raw[offset:offset + 4096]
                        self._out_audio_seq += 1
                        self.output_bytes += len(chunk)
                        self.output_audio_seconds += len(chunk) / 2.0 / AUDIO_OUT_RATE
                        if self.model == 'gemini-live-duplex-1':
                            self.audio_video_seconds += len(chunk) / 2.0 / AUDIO_OUT_RATE
                        normalized.append({
                            'type': 'native.audio.append',
                            'data': base64.b64encode(chunk).decode('ascii'),
                            'seq': self._out_audio_seq, 'sample_rate': AUDIO_OUT_RATE,
                            'mime_type': 'audio/pcm;rate=24000', 'output_generation': self.output_generation,
                        })
                    self.output_chunks += 1
            elif kind == 'output.audio.stop':
                normalized.append({'type': 'native.audio_stop', 'stream_id': str(event.get('stream_id') or '')[:60],
                                   'output_generation': self.output_generation})
            elif kind == 'output.interrupted':
                self.output_active = False
                self.output_generation += 1
                normalized.append({'type': 'native.output_interrupted', 'output_generation': self.output_generation,
                                   'note': 'Flush local playback buffers; server already handled barge-in.'})
                callbacks.append(('output_state', (False, {'reason': 'output_interrupted'})))
            elif kind == 'output.transcript.start':
                tid = str(event.get('transcript_id') or '')[:120]
                source = str(event.get('source') or 'model')[:20]
                if tid:
                    self.transcripts[tid] = {'source': source, 'parts': []}
                    normalized.append({'type': 'native.transcript_start', 'transcript_id': tid,
                                       'source': source})
            elif kind == 'output.transcript.delta':
                tid = str(event.get('transcript_id') or '')[:120]
                entry = self.transcripts.setdefault(tid or 'default', {'source': str(event.get('source') or 'model')[:20], 'parts': []})
                text = str(event.get('text') or '')[:2000]
                interim = str(event.get('transcription_type') or '') == 'interim'
                if text:
                    if not interim:
                        entry['parts'].append(text)
                    normalized.append({'type': 'native.transcript_delta', 'transcript_id': tid,
                                       'source': entry['source'], 'text': text, 'interim': interim})
            elif kind == 'output.transcript.stop':
                tid = str(event.get('transcript_id') or '')[:120]
                entry = self.transcripts.pop(tid, None) or self.transcripts.pop('default', None)
                if entry:
                    text = ''.join(entry['parts']).strip()
                    final = {'type': 'native.transcript_final', 'transcript_id': tid,
                             'source': entry['source'], 'text': text}
                    normalized.append(final)
                    callbacks.append(('user_transcript', (text, entry['source'] == 'user')))
            elif kind == 'function_call':
                call_id = str(event.get('call_id') or event.get('id') or '')[:160]
                name = str(event.get('name') or '')[:80]
                arguments = event.get('arguments')
                if isinstance(arguments, str) and len(arguments) <= 8000:
                    try:
                        arguments = json.loads(arguments)
                    except ValueError:
                        arguments = {}
                arguments = arguments if isinstance(arguments, dict) else {}
                if not call_id or not name:
                    normalized.append({'type': 'native.tool_rejected', 'reason': 'invalid_call',
                                       'call_id': call_id, 'name': name})
                elif call_id in self.tool_calls:
                    normalized.append({'type': 'native.tool_duplicate', 'call_id': call_id, 'name': name})
                else:
                    self.tool_calls[call_id] = {'call_id': call_id, 'name': name, 'arguments': arguments,
                                                'state': 'running', 'at': self.wall_clock()}
                    self.tool_dedupe.add(call_id)
                    normalized.append({'type': 'native.tool_call', 'call_id': call_id, 'name': name})
                    pending_tools.append((call_id, name, arguments))
            elif kind == 'usage_update':
                callbacks.extend(self._capture_usage(event))
                normalized.append({'type': 'native.usage', 'usage': self._usage_snapshot()})
            elif kind == 'error':
                err = event.get('error') if isinstance(event.get('error'), dict) else event
                original_code = str(err.get('code') or err.get('status') or 'GEMINI_ERROR')[:80]
                message = str(err.get('message') or '')[:320]
                low_message = message.casefold()
                code = original_code
                if ('api key' in low_message or 'api_key' in low_message) and any(
                        marker in low_message for marker in ('not valid', 'invalid', 'rejected', 'expired')):
                    code = 'API_KEY_INVALID'
                elif original_code.casefold() in ('invalid_request', 'invalid_argument') and 'api key' in low_message:
                    code = 'API_KEY_INVALID'
                elif ('quota' in low_message or 'resource_exhausted' in low_message
                      or 'rate limit' in low_message or 'too many requests' in low_message):
                    code = 'RATE_LIMITED'
                elif 'permission' in low_message or 'forbidden' in low_message:
                    code = 'PERMISSION_DENIED'
                elif 'not found' in low_message or 'not_found' in low_message:
                    code = 'MODEL_NOT_FOUND'
                self.last_error = code
                payload: dict[str, Any] = {'type': 'native.error', 'code': code,
                                           'original_code': original_code, 'message': message}
                for key in ('phase', 'http_status', 'request_id', 'retry_after'):
                    if err.get(key) is not None:
                        payload[key] = err.get(key)
                if (not self._closed and not self._ended
                        and self.state in ('created', 'connecting', 'connected', 'reconnecting')):
                    callbacks.append(('ended', 'native_error'))
                normalized.append(payload)
        if flush_audio:
            self._flush_audio()
        # External callbacks run outside the bridge lock to avoid lock-order deadlocks.
        for reason, usage in budget_notices:
            self.emit('native.budget_exceeded', {'reason': reason, 'usage': usage})
            if self.on_budget_exceeded is not None:
                try:
                    self.on_budget_exceeded(reason, usage)
                except Exception:
                    pass
        for name, payload in callbacks:
            try:
                if name == 'output_state' and self.on_output_state is not None:
                    self.on_output_state(*payload)
                elif name == 'user_transcript' and self.on_user_transcript is not None:
                    self.on_user_transcript(*payload)
                elif name == 'ended' and self.on_ended is not None:
                    self.on_ended(payload)
                elif name == 'budget':
                    data = payload if isinstance(payload, dict) else {}
                    if data.get('reason') == 'METER_UNAVAILABLE':
                        self.close(reason='METER_UNAVAILABLE')
                    self.emit('native.budget_exceeded', data)
                    if self.on_budget_exceeded is not None:
                        self.on_budget_exceeded(str(data.get('reason') or 'BUDGET_EXCEEDED'),
                                                data.get('usage') or self._usage_snapshot())
            except Exception:
                pass
        for item in normalized:
            self.emit(item['type'], {k: v for k, v in item.items() if k != 'type'})
        for call_id, name, arguments in pending_tools:
            self._dispatch_tool(call_id, name, arguments)
        return normalized

    def _b64(self, value: Any) -> bytes:
        if not isinstance(value, str) or len(value) > 512 * 1024:
            return b''
        try:
            raw = base64.b64decode(value, validate=True)
        except Exception:
            return b''
        return raw if len(raw) <= 384 * 1024 else b''

    def _reconnect(self) -> dict[str, Any]:
        reconnect = self.config.get('reconnect') if isinstance(self.config.get('reconnect'), dict) else {}
        max_attempts = int(reconnect.get('max_attempts', 3))
        if max_attempts == 0:
            self.state = 'failed'
            self.last_error = 'reconnect_disabled'
            return {'ok': False, 'reason': 'reconnect_disabled', 'attempts': 0}
        backoff_ms = int(reconnect.get('backoff_ms') or 400)
        with self._lock:
            self.state = 'reconnecting'
        if not self.interaction_id:
            self.last_error = 'missing_interaction_id'
            self.state = 'failed'
            return {'ok': False, 'reason': 'missing_interaction_id', 'attempts': 0}
        if getattr(self.transport, 'nonblocking_reconnect', False):
            # Transporte real: nunca dormir ni bloquear el hilo receptor; encola
            # interaction.connect y el transporte reconecta en su event loop.
            try:
                self.transport.reconnect()
                if not self._send({'event_type': 'interaction.connect', 'id': self.interaction_id}):
                    raise NativeLiveError('reconnect_send_failed')
                with self._lock:
                    self.reconnects += 1
                    self.state = 'reconnecting'
                    self.reconnect_required = True
                self.last_error = None
                return {'ok': True, 'attempts': 1, 'reconnects': self.reconnects,
                        'preserved_interaction_id': True, 'pending': True}
            except Exception as exc:
                self.last_error = 'reconnect_failed:' + type(exc).__name__
                with self._lock:
                    self.state = 'failed'
                return {'ok': False, 'reason': 'reconnect_failed', 'attempts': 1,
                        'reconnects': self.reconnects}
        for attempt in range(1, max_attempts + 1):
            if self._closed:
                return {'ok': False, 'reason': 'closed', 'attempts': attempt - 1}
            try:
                if hasattr(self.transport, 'reconnect'):
                    self.transport.reconnect()
                if not self._send({'event_type': 'interaction.connect', 'id': self.interaction_id}):
                    raise NativeLiveError('reconnect_send_failed')
                with self._lock:
                    self.reconnects += 1
                    self.state = 'connected'
                    self.reconnect_required = False
                self.last_error = None
                return {'ok': True, 'attempts': attempt, 'reconnects': self.reconnects,
                        'preserved_interaction_id': True}
            except Exception as exc:
                self.last_error = 'reconnect_failed:' + type(exc).__name__
                if attempt < max_attempts and self.sleeper is not None:
                    try:
                        self.sleeper((backoff_ms / 1000.0) * (2 ** (attempt - 1)))
                    except Exception:
                        pass
        self.state = 'failed'
        return {'ok': False, 'reason': 'max_attempts', 'attempts': max_attempts,
                'reconnects': self.reconnects}

    def _dispatch_tool(self, call_id: str, name: str, arguments: dict[str, Any]) -> None:
        def run() -> None:
            with self._lock:
                # While it reconnects the order still runs: the transport keeps its answer until the socket is back.
                if self._closed or self._ended or self.state not in ('connected', 'reconnecting'):
                    return
            try:
                result = self.execute_tool(name, arguments, call_id)
            except Exception as exc:
                result = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:160]}
            self.complete_tool_call(call_id, name, result)

        if self.background:
            run.tool = name
            self.tool_submitter(run)
        else:
            run()

    def complete_tool_call(self, call_id: str, name: str, result: dict[str, Any]) -> dict[str, Any]:
        result = result if isinstance(result, dict) else {'ok': False, 'error': 'invalid_tool_result'}
        with self._lock:
            call = self.tool_calls.get(call_id)
            if self._closed or self._ended:
                return {'ok': False, 'error': 'session_ended'}
            if call is None:
                return {'ok': False, 'error': 'unknown_call_id'}
            if call.get('state') == 'completed':
                return {'ok': False, 'error': 'duplicate_result'}
            call['state'] = 'completed'
            call['result_ok'] = bool(result.get('ok', True))
        is_error = result.get('ok') is False or result.get('is_error') is True
        payload = {'event_type': 'function_result', 'call_id': call_id, 'name': name,
                   'is_error': is_error, 'result': result}
        sent = self._send(payload)
        self.emit('native.tool_result', {'call_id': call_id, 'name': name, 'is_error': is_error,
                                         'sent': sent, 'ok': bool(result.get('ok', True)),
                                         'verified': result.get('verified'),
                                         'state': result.get('state')})
        return {'sent': sent, 'call_id': call_id, 'name': name, 'is_error': is_error}

    # ------------------------------------------------------------------
    # Usage / budget
    # ------------------------------------------------------------------
    def _settle_budget(self) -> None:
        """Persisted observed estimate closes normal local lifecycle, never an invoice.

        Errors/crashes keep holds; successful close uses existing local audio,
        video and provider token observations. No additional cost row is added.
        """
        if self._reserved and not self._settled and not self._settlement_uncertain and self.meter is not None:
            try:
                self.meter.settle(self.reservation_id)
                self._settled = True
            except Exception:
                self._meter_failure()

    def _meter_failure(self) -> list[tuple[str, Any]]:
        if self.meter is not None:
            self.meter.mark_unavailable()
        self.last_error = 'METER_UNAVAILABLE'
        return [('budget', {'reason': 'METER_UNAVAILABLE', 'usage': self._usage_snapshot()})]

    def _capture_usage(self, event: dict[str, Any]) -> list[tuple[str, Any]]:
        notices: list[tuple[str, Any]] = []
        if self.meter is not None and not self.meter.available:
            return self._meter_failure()
        usage = event.get('usage') if isinstance(event.get('usage'), dict) else event
        def number(*keys: str) -> float:
            for key in keys:
                value = usage.get(key) if isinstance(usage, dict) else None
                if type(value) in (int, float) and math.isfinite(value) and value >= 0:
                    return float(value)
            return 0.0
        if self.model == 'gemini-live-duplex-1':
            self.audio_video_seconds = max(self.audio_video_seconds, number('total_audio_video_seconds', 'audio_video_seconds'))
            self.input_audio_seconds = max(self.input_audio_seconds, number('total_audio_seconds', 'audio_seconds'))
            self.thinking_input_tokens = max(self.thinking_input_tokens, int(number('thinking_input_tokens', 'input_tokens')))
            self.thinking_output_tokens = max(self.thinking_output_tokens, int(number('thinking_output_tokens', 'output_tokens')))
            cost = estimate_cost_usd(self.model,
                                     audio_input_seconds=self.input_audio_seconds,
                                     audio_video_seconds=self.audio_video_seconds,
                                     thinking_input_tokens=self.thinking_input_tokens,
                                     thinking_output_tokens=self.thinking_output_tokens)
        else:
            self.input_audio_seconds = max(self.input_audio_seconds, number('total_audio_seconds', 'audio_seconds'))
            self.output_audio_seconds = max(self.output_audio_seconds, number('output_audio_seconds', 'total_output_audio_seconds'))
            self.video_seconds = max(self.video_seconds, number('total_video_seconds', 'video_seconds'))
            self.text_input_tokens = max(self.text_input_tokens, int(number('total_input_tokens', 'input_tokens', 'text_input_tokens')))
            self.text_output_tokens = max(self.text_output_tokens, int(number('total_output_tokens', 'output_tokens', 'text_output_tokens', 'thinking_output_tokens')))
            cost = estimate_cost_usd(self.model,
                                     audio_input_seconds=self.input_audio_seconds,
                                     audio_output_seconds=self.output_audio_seconds,
                                     video_seconds=self.video_seconds,
                                     text_input_tokens=self.text_input_tokens, text_output_tokens=self.text_output_tokens)
        previous = self.estimated_cost_usd
        self.estimated_cost_usd = max(previous, cost)
        delta = round(max(0.0, self.estimated_cost_usd - self._metered_cost_usd), 6)
        budget = self.config.get('budget') if isinstance(self.config.get('budget'), dict) else {}
        plan = str(budget.get('billing_plan') or 'unverified')
        ref = str(budget.get('billing_verification_ref') or '')
        totals = {
            'audio_seconds': self.input_audio_seconds,
            'video_seconds': self.video_seconds,
            'thinking_input_tokens': self.thinking_input_tokens,
            'thinking_output_tokens': self.thinking_output_tokens,
        }
        increments = {key: max(0, value - self._metered_usage.get(key, 0))
                      for key, value in totals.items()}
        if self.meter is not None and (delta > 0 or any(increments.values())):
            try:
                # Provider usage is cumulative; ledger rows must contain deltas.
                # Advance checkpoints only after persistence; failed accounting
                # stops Native and remains latched until explicit repair.
                self.meter.record(live_session_id=self.live_session_id, interaction_id=self.interaction_id,
                                  model=self.model, event='usage', estimate=increments,
                                  estimated_cost_usd=delta, billing_plan=plan, verification_ref=ref,
                                  reservation_id=self.reservation_id if self._reserved and not self._settled else None,
                                  cumulative_usage={**totals, 'estimated_cost_usd': self.estimated_cost_usd})
                self._metered_usage = totals
                self._metered_cost_usd = self.estimated_cost_usd
            except Exception:
                return self._meter_failure()
        if plan != 'free_tier':
            session_cap = float(budget.get('max_session_usd') or 0.0)
            daily_cap = float(budget.get('max_daily_usd') or 0.0)
            reason = None
            if session_cap > 0 and self.estimated_cost_usd > session_cap:
                reason = 'SESSION_BUDGET_EXCEEDED'
            elif self.meter is not None and daily_cap > 0:
                try:
                    if self.meter.daily_usage()['budget_committed_usd'] > daily_cap + 1e-9:
                        reason = 'DAILY_BUDGET_EXCEEDED'
                except Exception:
                    return self._meter_failure()
            max_minutes = float(budget.get('max_session_minutes') or 10.0)
            elapsed = self._elapsed_seconds()
            if reason is None and elapsed > max_minutes * 60.0:
                reason = 'SESSION_DURATION_EXCEEDED'
            if reason:
                self.last_error = reason
                notices.append(('budget', {
                    'reason': reason, 'estimated_cost_usd': self.estimated_cost_usd,
                    'session_cap_usd': session_cap, 'daily_cap_usd': daily_cap,
                    'elapsed_seconds': round(elapsed, 3),
                    'usage': self._usage_snapshot(),
                }))
        return notices

    def _elapsed_seconds(self) -> float:
        started = self.started_at
        if started is None:
            return 0.0
        return max(0.0, self.clock() - started)

    def _usage_snapshot(self) -> dict[str, Any]:
        return {
            'input_audio_seconds': round(self.input_audio_seconds, 3),
            'output_audio_seconds': round(self.output_audio_seconds, 3),
            'video_seconds': round(self.video_seconds, 3),
            'audio_video_seconds': round(self.audio_video_seconds, 3),
            'thinking_input_tokens': self.thinking_input_tokens,
            'thinking_output_tokens': self.thinking_output_tokens,
            'estimated_cost_usd': self.estimated_cost_usd,
            'cost_basis': 'estimated_from_official_docs_not_invoice',
        }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                'provider': 'gemini_live', 'model': self.model, 'status': self.info['status'],
                'experimental': bool(self.info.get('experimental')),
                'transport': 'live_interactions_websocket', 'state': self.state,
                'interaction_id': self.interaction_id, 'reconnects': self.reconnects,
                'reconnect_required': self.reconnect_required, 'last_error': self.last_error,
                'output_active': self.output_active, 'output_generation': self.output_generation,
                'audio_chunks_sent': self.audio_chunks_sent, 'audio_chunks_dropped': self.audio_chunks_dropped,
                'video_frames_sent': self.video_frames_sent, 'video_frames_dropped': self.video_frames_dropped,
                'keepalive_chunks': self.keepalive_chunks, 'output_chunks': self.output_chunks,
                'output_bytes': self.output_bytes,
                'pending_tool_calls': [c for c in self.tool_calls.values() if c.get('state') == 'running'],
                'completed_tool_calls': len([c for c in self.tool_calls.values() if c.get('state') == 'completed']),
                'usage': self._usage_snapshot(),
                'capabilities': {
                    'audio_input': self.info['input_audio'], 'audio_output': self.info['output_audio'],
                    'video': self.info['video'], 'text_input': bool(self.info.get('supports_text_input')),
                    'interrupted_event': bool(self.info.get('supports_interrupted')),
                    'manual_vad': bool(self.info.get('supports_manual_vad')),
                    'languages': self.info['languages'],
                },
                'source': self.info['source'],
                'privacy': {'store': False},
            }


class GeminiLiveWebSocketTransport:
    """Non-blocking Live Interactions WebSocket transport (API key header only).

    Activation starts a daemon thread/event loop and returns immediately.  The
    caller queues control/realtime events without ever blocking on the socket or
    calling ``future.result`` from audio/control callbacks.  Control events
    (create/connect/complete/cancel/function_result/text) have priority and are
    never dropped; realtime audio/video frames are bounded and drop the oldest
    frame when the network cannot keep up.  Transport errors are delivered as
    sanitized structured ``error`` events (HTTP status, phase, request id).
    """

    nonblocking_reconnect = True

    def __init__(self, *, api_key: str, url: str = WS_URL,
                 on_event: Callable[[dict[str, Any]], None],
                 open_timeout: float = 10.0, audio_queue_limit: int = 64,
                 control_queue_limit: int = 128, auto_start: bool = True):
        if not isinstance(api_key, str) or not api_key.strip():
            raise NativeLiveError('api_key_required')
        if not url.startswith('wss://generativelanguage.googleapis.com/'):
            raise NativeLiveError('endpoint_not_official')
        self._api_key = api_key.strip()
        self.url = url
        self.on_event = on_event
        self.open_timeout = max(1.0, float(open_timeout))
        self._audio_limit = max(4, min(int(audio_queue_limit), 256))
        self._control_limit = max(8, min(int(control_queue_limit), 512))
        self._loop: asyncio.AbstractEventLoop | None = asyncio.new_event_loop()
        self._thread: threading.Thread | None = None
        self._closed = threading.Event()
        self._ws: Any = None
        self._wake: asyncio.Event | None = None
        self._connected: asyncio.Event | None = None
        self._control: deque[str] = deque()
        self._realtime: deque[str | tuple[str, Callable[[], bool], int]] = deque()
        self._video_epoch = 0
        self._video_lock = threading.Lock()
        self._error: str | None = None
        self._phase = 'init'
        self._reconnect_requested = False
        self._sender: asyncio.Task[Any] | None = None
        self._server_error_seen = False
        self._dropped = 0
        if auto_start:
            self._thread = threading.Thread(target=self._run, name='axx-gemini-live-ws', daemon=True)
            self._thread.start()

    # ------------------------------------------------------------------
    # Thread / event loop lifecycle
    # ------------------------------------------------------------------
    def _run(self) -> None:
        loop = self._loop
        if loop is None:
            return
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._async_main())
        except Exception as exc:  # pragma: no cover - defensive thread boundary
            if not self._closed.is_set():
                self._emit_error('TRANSPORT_LOOP_ERROR', self._sanitize(str(exc)), 'loop')
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            try:
                loop.close()
            except Exception:
                pass
            self._closed.set()

    def _sanitize(self, text: Any) -> str:
        value = str(text or '')
        if self._api_key:
            value = value.replace(self._api_key, '[redacted]')
        value = re.sub(r'AIza[0-9A-Za-z_-]{16,}', '[redacted]', value)
        value = re.sub(r'auth_tokens/[0-9a-fA-F]{16,}', 'auth_tokens/[redacted]', value)
        value = re.sub(r'\s+', ' ', value).strip()
        return value[:400]

    def _emit_error(self, code: str, message: str, phase: str, *,
                    http_status: int | None = None, request_id: str | None = None,
                    retry_after: str | None = None) -> None:
        self._error = code
        error: dict[str, Any] = {'code': code, 'message': self._sanitize(message), 'phase': phase}
        if http_status is not None:
            error['http_status'] = int(http_status)
        if request_id:
            error['request_id'] = str(request_id)[:120]
        if retry_after:
            error['retry_after'] = str(retry_after)[:80]
        try:
            self.on_event({'event_type': 'error', 'error': error})
        except Exception:
            pass

    def _classify_exc(self, exc: Exception, phase: str) -> tuple[str, str, int | None, str | None, str | None]:
        name = type(exc).__name__
        message = str(exc) or name
        status: int | None = None
        request_id: str | None = None
        retry_after: str | None = None
        response = getattr(exc, 'response', None)
        if response is not None:
            status = getattr(response, 'status_code', None)
            body = getattr(response, 'body', None)
            headers = getattr(response, 'headers', None)
            if headers is not None:
                try:
                    request_id = headers.get('x-request-id') or headers.get('x-goog-request-id')
                    retry_after = headers.get('retry-after')
                except Exception:
                    pass
            if isinstance(body, (bytes, bytearray)):
                try:
                    text = bytes(body).decode('utf-8', 'replace')
                except Exception:
                    text = ''
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict):
                        err = parsed.get('error') if isinstance(parsed.get('error'), dict) else parsed
                        body_message = err.get('message') or err.get('status')
                        if body_message:
                            message = str(body_message)
                except ValueError:
                    if text.strip():
                        message = text.strip()[:300]
        if status is None and isinstance(getattr(exc, 'status_code', None), int):
            status = int(exc.status_code)
        if status is None and ('InvalidStatus' in name or 'HTTP' in name):
            m = re.search(r'\b([1-5][0-9]{2})\b', message)
            if m:
                status = int(m.group(1))
        if status is not None:
            labels = {400: 'INVALID_REQUEST', 401: 'UNAUTHORIZED', 403: 'FORBIDDEN',
                      404: 'NOT_FOUND', 429: 'RATE_LIMITED'}
            code = f'HTTP_{status}_{labels.get(status, "SERVER_ERROR" if status >= 500 else "ERROR")}'
            return code, message, status, request_id, retry_after
        text_exc = (name + ' ' + message).lower()
        if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) or 'timeout' in text_exc:
            return 'TIMEOUT', message or 'Tiempo de espera agotado con Gemini Live.', None, None, None
        if any(token in text_exc for token in ('ssl', 'certificate', 'tls')):
            return 'TLS_ERROR', message, None, None, None
        if any(token in text_exc for token in ('connectionclosed', 'closed', 'eof', 'going away')):
            close_code = getattr(exc, 'code', None) or getattr(getattr(exc, 'rcvd', None), 'code', None)
            reason = getattr(exc, 'reason', None) or getattr(getattr(exc, 'rcvd', None), 'reason', None)
            detail = f'{message} {reason or ""}'.strip()
            return 'WS_CLOSED', detail, None, None, None
        if any(token in text_exc for token in ('invaliduri', 'handshake', 'dns', 'name or service', 'getaddrinfo')):
            return 'NETWORK_ERROR', message, None, None, None
        return 'TRANSPORT_ERROR', message, None, None, None

    def _request_reconnect(self) -> None:
        if self._closed.is_set():
            return
        self._reconnect_requested = True
        self._phase = 'reconnect'
        if self._connected is not None:
            self._connected.clear()
        ws = self._ws
        if ws is not None:
            try:
                asyncio.create_task(self._close_socket(ws))
            except Exception:
                pass

    def reconnect(self) -> None:
        """Request a non-blocking reconnect; queued events flush when connected."""
        if self._closed.is_set():
            raise NativeLiveError('transport_closed')
        loop = self._loop
        if loop is None or loop.is_closed():
            raise NativeLiveError('transport_closed')
        try:
            loop.call_soon_threadsafe(self._request_reconnect)
        except RuntimeError:
            raise NativeLiveError('transport_closed') from None

    async def _close_socket(self, ws: Any) -> None:
        try:
            await ws.close(code=1000, reason='client_reconnect_or_close')
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Async connect / receive / send
    # ------------------------------------------------------------------
    async def _async_main(self) -> None:
        try:
            from websockets.asyncio.client import connect
        except Exception:
            self._emit_error('WEBSOCKETS_UNAVAILABLE', 'No se pudo cargar websockets asyncio.', 'import')
            self._closed.set()
            return
        self._wake = asyncio.Event()
        while not self._closed.is_set():
            self._connected = asyncio.Event()
            self._server_error_seen = False
            headers = {'x-goog-api-key': self._api_key, 'Content-Type': 'application/json'}
            retrying = self._phase == 'reconnect' or self._reconnect_requested
            self._phase = 'reconnect' if retrying else 'handshake'
            try:
                async with connect(self.url, additional_headers=headers,
                                   open_timeout=self.open_timeout,
                                   max_size=4 * 1024 * 1024) as ws:
                    self._ws = ws
                    self._phase = 'open'
                    self._connected.set()
                    self._wake.set()
                    self._sender = asyncio.create_task(self._send_loop(ws))
                    try:
                        async for message in ws:
                            if isinstance(message, bytes):
                                message = message.decode('utf-8', 'replace')
                            try:
                                event = json.loads(message)
                            except ValueError:
                                continue
                            if isinstance(event, dict):
                                if (event.get('event_type') or event.get('type')) == 'error':
                                    self._server_error_seen = True
                                try:
                                    self.on_event(event)
                                except Exception:
                                    pass
                    except Exception as exc:
                        if (not self._closed.is_set() and not self._reconnect_requested
                                and not self._server_error_seen):
                            code, msg, status, rid, retry = self._classify_exc(exc, 'receive')
                            self._emit_error(code, msg, 'receive', http_status=status,
                                             request_id=rid, retry_after=retry)
                    finally:
                        if self._connected is not None:
                            self._connected.clear()
                        sender = self._sender
                        self._sender = None
                        if sender is not None:
                            sender.cancel()
                            try:
                                await sender
                            except (asyncio.CancelledError, Exception):
                                pass
                        self._ws = None
                    if self._closed.is_set():
                        break
                    if self._reconnect_requested:
                        self._reconnect_requested = False
                        self._phase = 'reconnect'
                        continue
                    # Server closed the socket without a completed lifecycle event.
                    close_code = getattr(ws, 'close_code', None)
                    close_reason = getattr(ws, 'close_reason', None)
                    if (not self._server_error_seen
                            and (close_code not in (1000, None)
                                 or close_reason not in ('client_reconnect_or_close',))):
                        self._emit_error('WS_CLOSED', f'WebSocket cerrado por el servidor (code={close_code} reason={close_reason or ""}).',
                                         'receive')
                    break
            except Exception as exc:
                if self._closed.is_set():
                    break
                phase = 'reconnect' if (self._reconnect_requested or retrying) else 'handshake'
                if self._reconnect_requested:
                    self._reconnect_requested = False
                    # A failed reconnect is reported as terminal so the bridge can
                    # fall back to Hybrid in the same LIVE session.
                code, msg, status, rid, retry = self._classify_exc(exc, phase)
                self._emit_error(code, msg, phase, http_status=status,
                                 request_id=rid, retry_after=retry)
                break

    async def _send_loop(self, ws: Any) -> None:
        while not self._closed.is_set():
            wake = self._wake
            connected = self._connected
            if wake is None or connected is None:
                return
            if not self._control and not self._realtime:
                await wake.wait()
                wake.clear()
                if self._closed.is_set():
                    return
            if not connected.is_set():
                await asyncio.sleep(0.01)
                continue
            # Control first: lifecycle/tool/text events are never dropped or
            # delayed behind audio frames.
            while self._control and not self._closed.is_set():
                encoded = self._control.popleft()
                try:
                    await ws.send(encoded)
                except Exception as exc:
                    if not self._closed.is_set() and not self._reconnect_requested:
                        code, msg, status, rid, retry = self._classify_exc(exc, 'send')
                        self._emit_error(code, msg, 'send', http_status=status,
                                         request_id=rid, retry_after=retry)
                    return
            while self._realtime and connected.is_set() and not self._closed.is_set():
                encoded = self._realtime.popleft()
                if isinstance(encoded, tuple):
                    encoded, authorize, epoch = encoded
                    try:
                        if (epoch != self._video_epoch or not authorize()
                                or epoch != self._video_epoch or self._closed.is_set()):
                            self._dropped += 1
                            continue
                    except Exception:
                        self._dropped += 1
                        continue
                try:
                    await ws.send(encoded)
                except Exception as exc:
                    if not self._closed.is_set() and not self._reconnect_requested:
                        code, msg, status, rid, retry = self._classify_exc(exc, 'send')
                        self._emit_error(code, msg, 'send', http_status=status,
                                         request_id=rid, retry_after=retry)
                    return

    def _enqueue(self, encoded: str, event_type: str, authorize=None, video_epoch=None) -> None:
        if self._closed.is_set():
            return
        if event_type == 'input.video.append':
            try:
                if authorize is None or video_epoch != self._video_epoch or not authorize():
                    self._dropped += 1
                    return
            except Exception:
                self._dropped += 1
                return
            encoded = (encoded, authorize, video_epoch)
        if event_type in ('input.audio.append', 'input.video.append'):
            while len(self._realtime) >= self._audio_limit:
                self._realtime.popleft()
                self._dropped += 1
            self._realtime.append(encoded)
        else:
            if len(self._control) >= self._control_limit:
                self._control.popleft()
                self._dropped += 1
            self._control.append(encoded)
        if self._wake is not None:
            try:
                self._wake.set()
            except Exception:
                pass

    def send_json(self, payload: dict[str, Any]) -> None:
        """Queue a JSON event without blocking; safe from audio/tool threads."""
        if payload.get('event_type') == 'input.video.append':
            raise NativeLiveError('video_requires_guarded_dispatch')
        if self._closed.is_set():
            raise NativeLiveError('transport_closed')
        loop = self._loop
        if loop is None or loop.is_closed():
            raise NativeLiveError('transport_not_ready')
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        try:
            loop.call_soon_threadsafe(self._enqueue, encoded, str(payload.get('event_type') or ''))
        except RuntimeError:
            raise NativeLiveError('transport_closed') from None

    def send_guarded_json(self, payload: dict[str, Any], *, authorize: Callable[[], bool]) -> None:
        if payload.get('event_type') != 'input.video.append' or not callable(authorize):
            raise NativeLiveError('invalid_guarded_video')
        if self._closed.is_set() or self._loop is None or self._loop.is_closed():
            raise NativeLiveError('transport_closed')
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        with self._video_lock:
            epoch = self._video_epoch
        self._loop.call_soon_threadsafe(self._enqueue, encoded, 'input.video.append', authorize, epoch)

    def revoke_video(self) -> None:
        # Fence even callbacks that were scheduled but have not reached _enqueue.
        with self._video_lock:
            self._video_epoch += 1
        def purge():
            self._realtime = deque(item for item in self._realtime if not isinstance(item, tuple))
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(purge)

    def close(self) -> None:
        """Request non-blocking shutdown; the daemon thread closes the socket."""
        if self._closed.is_set():
            return
        self._closed.set()
        self._control.clear()
        self._realtime.clear()
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        if self._thread is None:
            try:
                loop.close()
            except Exception:
                pass
            return
        ws = self._ws

        def _shutdown() -> None:
            if self._wake is not None:
                try:
                    self._wake.set()
                except Exception:
                    pass
            if ws is not None:
                try:
                    asyncio.create_task(self._close_socket(ws))
                except Exception:
                    pass

        try:
            loop.call_soon_threadsafe(_shutdown)
        except RuntimeError:
            pass

    def stats(self) -> dict[str, Any]:
        return {'connected': bool(self._connected and self._connected.is_set()),
                'closed': self._closed.is_set(), 'control_pending': len(self._control),
                'realtime_pending': len(self._realtime), 'dropped': self._dropped,
                'phase': self._phase, 'error': self._error}
