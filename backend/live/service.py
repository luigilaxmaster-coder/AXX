"""PROJECT FREEFALL live runtime service.

One persistent session per conversation coordinates:
  * bounded 20 ms PCM frames (WebSocket transport, no per-frame chat HTTP);
  * adaptive VAD + 250 ms pre-roll;
  * incremental re-decoding ASR through the existing warm OfflineTranscriptionService
    (never advertised as native Whisper streaming);
  * stable transcript prefix / provisional suffix with intent revision fencing;
  * deterministic REFLEX preparation and safe low-risk execution;
  * full-duplex barge-in classification and generation cancellation;
  * presence/perception coordination, profile backups and budget telemetry.

All side effects go through the injected existing authorities (CommandService /
ActionExecutor / UnifiedPermissionBroker / Guardian / Sentinel) and are
receipt-verified.  Raw audio is kept in memory only; events store metadata.
"""
from __future__ import annotations

from backend.actions.desktop import SITES, plain
from backend.actions.windows_system import owner_question
from backend.simplicity import _trusted_authorization_target, verified_command_receipt

import base64
import copy
from datetime import datetime
import hashlib
import io
import json
import math
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from . import protocol as proto
from .presence import PresenceCoordinator, INITIATIVE_POLICIES
from . import native_live as native_proto
from . import unified as unified_policy
from . import one_touch
from . import task as tasks
from .turn_trace import TurnTracer
from .credentials import make_lazy_resolver, resolve_vault_secret, vault_entry_status
from backend.inference import systemone as systemone_adapter

PROFILE_ID = 'axx-live-default'
PROFILE_NAME = 'AXX LIVE — DEFAULT'
PROFILE_SCHEMA = 1
MAX_TEXT = 4000
MAX_CONTEXT_BYTES = 64000
PERCEPTION_FPS = {'rest': 1.5, 'interaction': 5.0, 'action': 9.0}
REQUIRED_MODELS = ('deepseek-v4.1-flash:1214', 'mimo-v2.6-flash', 'mimo-v2.6-pro',
                   'kimi-k2.7-code', 'kimi-k3.1-pro', 'glm-5.4', 'gemma4:31b')
# Cheap and quick models that may choose the next step of a spoken task, best first.
SLOW_DECODE_MS, LONG_SPEECH_BYTES = 800.0, proto.SAMPLE_RATE * 2 * 4  # 4 s of speech
TASK_OPENERS = ('Voy con eso.', 'Dale, déjame ver cómo se hace.', 'Ahora mismo, dame un momentito.', 'Okey, estoy en eso.', 'Ya lo estoy mirando.', 'Claro, voy a hacerlo.')
RESULT_OPENERS = ('Listo', 'Ya está', 'Hecho', 'Ahí lo tienes', 'Perfecto', 'Ya', 'Eso es', 'Todo bien')
# Measured on 2026-12-29 through AXX: this one talks fastest, but chose the right step 20 of 32 times against 30 for the first below.
TALK_MODEL = 'gemma4:31b'
TASK_MODELS = ('deepseek-v4.1-flash', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash', 'glm-5.3-flash', 'gemma4:31b')


def _official_ollama_cloud(entry: dict[str, Any]) -> bool:
    # Older profiles sometimes omit the kind or use a compatible protocol.
    base = str(entry.get('base_url') or '').strip().rstrip('/')
    return (base in ('https://ollama.com', 'https://ollama.com/v1')
            if base else entry.get('kind') == 'ollama_cloud')


def default_profile() -> dict[str, Any]:
    return {
        'schema_version': PROFILE_SCHEMA, 'id': PROFILE_ID, 'name': PROFILE_NAME,
        'assistant_active': True, 'language': 'es-DO', 'auto_start_voice_on_session': True,
        'provider': {'connection': 'axx1.1', 'kind': 'ollama_cloud', 'auto_model': True,
                     'manual_model': '', 'selection_mode': 'automatic_live'},
        'routing': {
            'R0': {'name': 'REFLEX determinista', 'model': None, 'inference': False},
            'R1': {'name': 'Rápida', 'candidate': 'deepseek-v4.1-flash:1214', 'model': '', 'inference': True},
            'R2': {'name': 'Razonamiento', 'candidate': 'mimo-v2.6-pro', 'model': '', 'inference': True},
            'R3': {'name': 'Visión y herramientas',
                   'candidates': ['gemma4:31b', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash', 'mimo-v2.6-pro'],
                   'model': '', 'inference': True},
        },
        'features': {'auto_window': True, 'live_context': True, 'computer_use': True,
                     'dive': True, 'reflex': True, 'magic_pen_contextual': True,
                     'barge_in': True, 'brief_voice_visual': True, 'contextual_followup': True,
                     'presence': True, 'continuous_perception': True, 'nexus_learning': True,
                     'memory': True, 'anticipation': True, 'acts': True, 'spaces': True,
                     'adaptive_perception': True, 'moss_voice': True, 'piper_fallback': True},
        'authorization': {'requested_level': 'P3', 'auto_grant': False,
                          'require_identity_even_all_apps': True,
                          'preserve_legacy_profiles': True},
        'presence': {'enabled': True, 'cycles': True, 'initiative_level': 'I2',
                     'backchannels': True, 'independent_missions': True},
        'audio': {'streaming': True, 'transport': 'websocket_binary', 'sample_rate': proto.SAMPLE_RATE,
                  'frame_ms': proto.FRAME_MS, 'pre_roll_ms': proto.PRE_ROLL_MS,
                  'ring_ms': proto.RING_MS, 'channels': 1, 'format': 'pcm_s16le',
                  'vad': {'speculative_ms': 140, 'endpoint_ms': 350, 'extended_endpoint_ms': 600},
                  'full_duplex': True, 'aec_required_for_voice_barge_in': True,
                  'barge_in_attenuation_target_ms': 50, 'barge_in_stop_target_ms': 150},
        'tts': {'streaming': True, 'semantic_phrases': True, 'reuse_existing_voices': True,
                'speak_only_verified_success': True, 'silent_mode': False,
                'voice': 'piper', 'fallback_voice': 'auto', 'speed': 1.0, 'volume': 0.8},
        'perception': {'rest_fps': PERCEPTION_FPS['rest'], 'interaction_fps': PERCEPTION_FPS['interaction'],
                       'action_fps': PERCEPTION_FPS['action'], 'dedupe': True,
                       'backpressure': True, 'adaptive_resolution': True,
                       'capture_in_action': True, 'send_every_frame_to_model': False},
        'budget': {'auto_purchase_credits': False, 'ax_connect_reserve_percent': 30,
                   'count_actions_without_inference': True, 'infer_per_audio_fragment': False},
        'engine': {'mode': 'hybrid', 'experience_mode': 'automatic', 'label': 'Automático',
                   'on_demand': True, 'fallback_to_hybrid': True,
                   'auto_native_opt_in': False, 'duplex_experimental': False},
        'systemone': {
            'enabled': False, 'mode': 'optional_advisory', 'provider': 'laya_http',
            'model': 'convaiinnovations/laya-multilingual',
            'base_url': 'http://127.0.0.1:8000', 'endpoint': '/v1/systemone',
            'timeout_ms': 180, 'confidence_threshold': 0.72,
            'max_calls_per_minute': 30, 'max_calls_per_session': 200,
            'vault_connection': '',
        },
        'native_live': {
            'enabled': False, 'provider': 'gemini_live',
            'model': 'gemini-live-1', 'models': ['gemini-live-1', 'gemini-live-duplex-1'],
            'transport': 'live_interactions_websocket',
            'voice': 'Fola', 'language': 'es-US', 'thinking_level': 'minimal',
            'vault_connection': 'gemini',
            'device': {'input': 'default', 'output': 'default'},
            'vision': {'enabled': False, 'max_fps': 1},
            'privacy': {'consent_confirmed': False, 'send_screen': False,
                        'send_camera': False, 'store': False},
            'duplex_experimental_ack': False,
            'budget': {
                'billing_plan': 'unverified',
                'gdp_credit_eligibility': 'unverified',
                'gdp_credit_program': 'Google Developer Program',
                'gdp_credit_reported_usd': 70,
                'gdp_credit_verification_ref': '',
                'billing_verification_ref': '',
                'paid_usage_authorized': False,
                'free_tier_verified': False,
                'max_session_minutes': 10, 'max_session_usd': 0.50,
                'max_daily_usd': 2.00, 'idle_timeout_seconds': 60,
                'auto_purchase_credits': False,
            },
            'reconnect': {'max_attempts': 3, 'backoff_ms': 400},
            'fallback': {'to_hybrid': True, 'on_error': True, 'on_budget': True,
                         'on_permission': True},
        },
        'setup': one_touch.default_setup(),
    }


def _deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _reject_secrets(value: Any, path: str = '') -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            low = str(key).lower()
            if re.search(r'(^|_)(token|secret|password|api_?key|credential|cookie|auth|private_?key)($|_)', low):
                raise ValueError(f'El perfil LIVE no admite secretos ({path}{key}).')
            _reject_secrets(item, path + str(key) + '.')
    elif isinstance(value, list):
        if len(value) > 100:
            raise ValueError('Lista demasiado larga en el perfil LIVE.')
        for item in value:
            _reject_secrets(item, path)


def _validate_profile(profile: dict[str, Any]) -> dict[str, Any]:
    _reject_secrets(profile)
    if profile.get('name') != PROFILE_NAME or profile.get('id') != PROFILE_ID:
        raise ValueError('El perfil LIVE predeterminado conserva su identidad.')
    if profile.get('authorization', {}).get('auto_grant') is not False:
        raise ValueError('AXX LIVE no puede auto-conceder permisos; auto_grant debe ser false.')
    if profile.get('budget', {}).get('auto_purchase_credits') is not False:
        raise ValueError('AXX LIVE nunca compra créditos automáticamente.')
    if profile.get('budget', {}).get('ax_connect_reserve_percent') != 30:
        raise ValueError('La reserva de AX Connect debe permanecer en 30 %.')
    provider = profile.get('provider')
    if not isinstance(provider, dict) or type(provider.get('auto_model')) is not bool:
        raise ValueError('provider.auto_model debe ser booleano.')
    manual = provider.get('manual_model', '')
    if not isinstance(manual, str) or len(manual) > 120:
        raise ValueError('provider.manual_model inválido.')
    routing = profile.get('routing')
    if not isinstance(routing, dict):
        raise ValueError('routing debe ser un objeto.')
    for route in ('R1', 'R2', 'R3'):
        row = routing.get(route)
        model = row.get('model', '') if isinstance(row, dict) else None
        if not isinstance(model, str) or len(model) > 120:
            raise ValueError(f'routing.{route}.model inválido.')
    audio = profile.get('audio', {})
    if audio.get('sample_rate') != proto.SAMPLE_RATE or audio.get('frame_ms') != proto.FRAME_MS:
        raise ValueError('El perfil LIVE usa PCM mono 16 kHz en frames de 20 ms.')
    vad = audio.get('vad', {})
    try:
        if not 120 <= int(vad.get('speculative_ms')) <= 180:
            raise ValueError('Pausa especulativa fuera de 120-180 ms.')
        if not 250 <= int(vad.get('endpoint_ms')) <= 350:
            raise ValueError('Endpoint fuera de 250-350 ms.')
        if not 351 <= int(vad.get('extended_endpoint_ms')) <= 600:
            raise ValueError('Extensión fuera de 351-600 ms.')
    except (TypeError, ValueError) as exc:
        raise ValueError(f'Parámetros VAD inválidos: {exc}') from None
    level = profile.get('presence', {}).get('initiative_level')
    if level not in INITIATIVE_POLICIES:
        raise ValueError('initiative_level debe ser I0-I4.')
    if profile.get('perception', {}).get('send_every_frame_to_model') is not False:
        raise ValueError('La percepción continua no se envía completa al modelo.')
    if profile.get('authorization', {}).get('requested_level') not in ('P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6'):
        raise ValueError('Nivel de autorización solicitado inválido.')
    for key, limits in (('rest_fps', (1.0, 2.0)), ('interaction_fps', (4.0, 6.0)), ('action_fps', (8.0, 10.0))):
        value = profile.get('perception', {}).get(key)
        if type(value) not in (int, float) or not limits[0] <= float(value) <= limits[1]:
            raise ValueError(f'perf.{key} fuera de rango {limits}.')
    engine = profile.get('engine')
    if not isinstance(engine, dict) or engine.get('mode') not in native_proto.ENGINE_MODES:
        raise ValueError('engine.mode debe ser hybrid, native o duplex_experimental.')
    if not isinstance(engine.get('label'), str) or not 1 <= len(engine['label']) <= 60:
        raise ValueError('engine.label inválido.')
    for key in ('on_demand', 'fallback_to_hybrid', 'auto_native_opt_in', 'duplex_experimental'):
        if type(engine.get(key)) is not bool:
            raise ValueError(f'engine.{key} debe ser booleano.')
    if engine.get('experience_mode') not in one_touch.ENGINE_EXPERIENCE_MODES:
        raise ValueError('engine.experience_mode debe ser automatic, hybrid o native.')
    systemone_cfg = profile.get('systemone')
    if not isinstance(systemone_cfg, dict) or type(systemone_cfg.get('enabled')) is not bool:
        raise ValueError('systemone.enabled debe ser booleano.')
    if systemone_cfg.get('provider') != 'laya_http' or systemone_cfg.get('mode') != 'optional_advisory':
        raise ValueError('systemone debe ser adaptador opcional laya_http en modo advisory.')
    try:
        systemone_adapter.validate_endpoint(str(systemone_cfg.get('base_url') or ''),
                                            str(systemone_cfg.get('endpoint') or '/v1/systemone'))
    except systemone_adapter.SystemOneError as exc:
        raise ValueError(f'systemone endpoint inválido: {exc}') from None
    try:
        systemone_adapter.LayaSystemOne(base_url=str(systemone_cfg.get('base_url')),
                      endpoint=str(systemone_cfg.get('endpoint')),
                      model=str(systemone_cfg.get('model') or systemone_adapter.DEFAULT_MODEL),
                      timeout_ms=int(systemone_cfg.get('timeout_ms') or 180),
                      confidence_threshold=float(systemone_cfg.get('confidence_threshold') or 0.72),
                      max_calls_per_minute=int(systemone_cfg.get('max_calls_per_minute') or 30),
                      max_calls_per_session=int(systemone_cfg.get('max_calls_per_session') or 200))
    except (systemone_adapter.SystemOneError, TypeError, ValueError) as exc:
        raise ValueError(f'systemone inválido: {exc}') from None
    if not isinstance(systemone_cfg.get('vault_connection', ''), str):
        raise ValueError('systemone.vault_connection debe ser texto.')
    try:
        native_proto.validate_native_live_config(profile.get('native_live'), engine)
    except (native_proto.NativeLiveError, TypeError, ValueError) as exc:
        raise ValueError(f'native_live inválido: {exc}') from None
    try:
        one_touch.validate_setup(profile.get('setup'))
    except one_touch.SetupError as exc:
        raise ValueError(f'setup inválido: {exc}') from None
    tts = profile.get('tts') if isinstance(profile.get('tts'), dict) else {}
    if tts.get('voice', 'moss') not in ('moss', 'piper', 'auto'):
        raise ValueError('tts.voice inválido.')
    if tts.get('fallback_voice', 'piper') not in ('piper', 'none', 'auto'):
        raise ValueError('tts.fallback_voice inválido.')
    for key, limits in (('speed', (0.5, 2.0)), ('volume', (0.0, 1.0))):
        value = tts.get(key, 1.0 if key == 'speed' else 0.8)
        if type(value) not in (int, float) or not limits[0] <= float(value) <= limits[1]:
            raise ValueError(f'tts.{key} fuera de rango {limits}.')
    features = profile.get('features') if isinstance(profile.get('features'), dict) else {}
    for key in ('auto_window', 'live_context', 'computer_use', 'reflex', 'magic_pen_contextual',
                'barge_in', 'presence', 'continuous_perception', 'adaptive_perception',
                'moss_voice', 'piper_fallback'):
        if key in features and type(features[key]) is not bool:
            raise ValueError(f'features.{key} debe ser booleano.')
    return profile


class LiveSession:
    """In-memory live state for one persistent conversation/mission session."""

    def __init__(self, *, live_session_id: str, conversation_id: str, presence_session_id: str,
                 mission_id: str, profile: dict[str, Any], level: str, presence_fence: int,
                 now_mono: float, now_wall: float):
        self.live_session_id = live_session_id
        self.conversation_id = conversation_id
        self.presence_session_id = presence_session_id
        self.mission_id = mission_id
        self.profile = profile
        self.level = level
        self.presence_fence = presence_fence
        self.created_at = now_wall
        self.created_at_mono = now_mono
        self.updated_at = now_wall
        self.state = 'idle'
        self.intent_revision = 0
        self.generation = 0
        self.event_seq = 0
        self.audio_generation = 0
        self.closed = False
        self.socket_attached = False
        self.sender: Callable[[dict[str, Any]], None] | None = None
        self.sender_lock = threading.Lock()
        self.audio_active = False
        self.audio_frames = 0
        self.audio_capture_frames = 0
        self._last_readiness_key: Any = None
        self.audio_duplicates = 0
        self.audio_out_of_order = 0
        self.last_seq: int | None = None
        self.last_capture_mono_ms: float | None = None
        self.sample_rate = proto.SAMPLE_RATE
        self.ring = proto.AudioRingBuffer()
        self.vad = proto.AdaptiveVad(
            speculative_ms=int(profile['audio']['vad']['speculative_ms']),
            endpoint_ms=int(profile['audio']['vad']['endpoint_ms']),
            extended_endpoint_ms=int(profile['audio']['vad']['extended_endpoint_ms']))
        self.pcm_remainder = b''
        self.tracker = proto.StableTranscriptTracker()
        self.utterance: dict[str, Any] | None = None
        self.utterance_counter = 0
        self.asr_inflight = False
        self.asr_kind: str | None = None
        self.asr_request_id: str | None = None
        self.asr_utterance_id: str | None = None
        self.final_pending = False
        self.last_partial_request_at = 0.0
        self.last_partial_text = ''
        self.last_stable_text = ''
        self.last_asr_bytes = 0
        self.prepared: dict[str, dict[str, Any]] = {}
        self.prepared_by_intent: dict[str, str] = {}
        self.invalidated_plans: list[dict[str, Any]] = []
        self.tool_buffer = proto.ToolCallBuffer()
        self.pending_tools: list[dict[str, Any]] = []
        self.operation_ids: list[str] = []
        self.active_operation: dict[str, Any] | None = None
        self.verified_effects: list[dict[str, Any]] = []
        self.context: dict[str, Any] = {
            'current_window': None, 'window_candidates': [], 'point': None,
            'grounded_target': None, 'last_scroll_direction': None, 'scroll_context': False,
        }
        self.paused = False
        self.emergency_stopped = False
        self.tts_active = False
        self.tts_generation = 0
        self.tts_text = ''
        self.tts_phrases: list[str] = []
        self.results_spoken = 0
        self.said_before: list[str] = []  # his last sentences, so «ese no, el otro» can be understood
        self.tts_heard = ''
        self.tts_generation_started_at: float | None = None
        self.tts_queued_text = ''
        self.barge_in_pending: dict[str, Any] | None = None
        # Moves only when the owner stops or corrects: a cough over AXX's voice does not drop the orders under way.
        self.order_epoch = 0
        self.understanding = threading.Event()  # set when he takes back what the model is still working out
        # At most one replacement can wait behind a running correction.
        self.pending_redirect: Callable[[], None] | None = None
        self.awaiting_yes: dict[str, Any] | None = None
        self.task: Any = None
        # Until when the owner's «sí» to a task covers the ordinary steps of tasks in this session.
        self.task_allowed_until = 0.0
        self.yes_done: tuple[str, float] | None = None
        self.barge_in_count = 0
        self.voice_cut_at = float('-inf')
        self.duplex_degraded = False
        self.client_info: dict[str, Any] = {}
        self.last_error: str | None = None
        self.last_final_text = ''
        self.followups: list[dict[str, Any]] = []
        self.perception_mode = 'rest'
        self.perception_changed = 0
        self.perception_deduped = 0
        self.perception_idle_dedupes = 0
        self.last_authorization: dict[str, Any] | None = None
        self.perception_frames = 0
        self.perception_last_hash: str | None = None
        self.perception_last_thumb: bytes | None = None
        self.perception_last_at: float | None = None
        self.perception_next_due = 0.0
        self.perception_inflight = False
        self.perception_skip_backpressure = 0
        self.perception_last_meta: dict[str, Any] | None = None
        self.perception_action_frames = 0
        self.perception_resolution: tuple[int, int] | None = None
        self.perception_changes_since_rest = 0
        self.budget = {'inference_calls': 0, 'tokens_in': 0, 'tokens_out': 0,
                       'estimated_cost_usd': 0.0, 'actions_without_inference': 0,
                       'by_route': {}, 'sessions_started': 1}
        self.metrics_local: dict[str, Any] = {}
        self.last_events: list[dict[str, Any]] = []
        self.asr_model = 'faster-whisper-base'
        self.barge_in_event_at: float | None = None
        self.native_bridge: Any = None
        self.native_starting = False
        self.native_status: dict[str, Any] = {'active': False, 'mode': 'hybrid', 'model': None}
        self.native_reply_muted = False
        self.screen_shared = False
        self.screen_share_epoch = 0
        self.perception_cancelled = threading.Event()
        self.manual_mode = False
        self.control_owner = 'user'
        self.takeover_epoch = 0
        self.control_state = 'waiting_approval'
        self.takeover_receipt: dict[str, Any] = {}
        self.native_tool_calls: dict[str, dict[str, Any]] = {}
        self.native_transcript: dict[str, dict[str, Any]] = {}
        self.systemone_last: dict[str, Any] | None = None
        self.systemone_calls = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            'live_session_id': self.live_session_id, 'conversation_id': self.conversation_id,
            'mission_id': self.mission_id, 'presence_session_id': self.presence_session_id,
            'state': self.state, 'level': self.level, 'intent_revision': self.intent_revision,
            'generation': self.generation, 'created_at': self.created_at,
            'updated_at': self.updated_at, 'audio_active': self.audio_active,
            'socket_attached': self.socket_attached, 'audio_frames': self.audio_frames,
            'audio_buffer': self.ring.snapshot(), 'vad': self.vad.snapshot(),
            'stable_text': ' '.join(self.tracker.stable_tokens),
            'provisional_text': _provisional_suffix(self.tracker),
            'last_final_text': self.last_final_text,
            'prepared_plans': list(self.prepared.values()),
            'invalidated_plans': self.invalidated_plans[-8:],
            'operation_ids': list(self.operation_ids),
            'active_operation': copy.deepcopy(self.active_operation),
            'verified_effects': list(self.verified_effects[-20:]),
            'pending_tools': list(self.tool_buffer.pending()),
            'followups': list(self.followups[-8:]),
            'context': copy.deepcopy(self.context),
            'tts': {'active': self.tts_active, 'generation': self.tts_generation,
                    'text': self.tts_text, 'phrases': self.tts_phrases,
                    'heard': self.tts_heard, 'barge_in_count': self.barge_in_count},
            'duplex_degraded': self.duplex_degraded, 'client_info': dict(self.client_info),
            'paused': self.paused, 'emergency_stopped': self.emergency_stopped,
            'screen_shared': self.screen_shared, 'native_reply_muted': self.native_reply_muted,
            'screen_share_epoch': self.screen_share_epoch,
            'manual_mode': self.manual_mode, 'control_owner': self.control_owner,
            'control': {'state': self.control_state, 'epoch': self.takeover_epoch,
                        'cancellation_pending': bool(self.active_operation),
                        'physical_control': 'NOT_VERIFIED',
                        'scope': 'live_conversation_and_host_input_fence',
                        'receipt': copy.deepcopy(self.takeover_receipt)},
            'screen_capture_consent': ((self.profile.get('native_live') or {}).get('privacy') or {}).get('consent_confirmed') is True
                and ((self.profile.get('native_live') or {}).get('privacy') or {}).get('send_screen') is True,
            'perception': {'mode': self.perception_mode, 'frames': self.perception_frames,
                           'changed': self.perception_changed, 'deduped': self.perception_deduped,
                           'skip_backpressure': self.perception_skip_backpressure,
                           'last_hash': self.perception_last_hash,
                           'last_at': self.perception_last_at,
                           'resolution': self.perception_resolution,
                           'action_frames': self.perception_action_frames,
                           'target_fps': PERCEPTION_FPS.get(self.perception_mode),
                           'last_meta': copy.deepcopy(self.perception_last_meta)},
            'budget': copy.deepcopy(self.budget), 'last_error': self.last_error,
            'permissions': {'level': self.level, 'last_decision': copy.deepcopy(self.last_authorization)},
            'task': self.task.snapshot() if self.task else None,
            'observations': copy.deepcopy(self.perception_last_meta),
            'target': copy.deepcopy(self.context.get('current_window')),
            'asr': {'model': self.asr_model, 'native_streaming': False,
                    'mode': 'incremental_redecode_single_warm_worker',
                    'inflight': self.asr_inflight, 'kind': self.asr_kind},
            'presence_fence': self.presence_fence,
            'engine': {
                'mode': (self.profile.get('engine') or {}).get('mode', 'hybrid'),
                'label': (self.profile.get('engine') or {}).get('label', 'Hybrid Live'),
                'native_active': self.native_bridge is not None,
                'native': (self.native_bridge.snapshot() if self.native_bridge is not None
                           else copy.deepcopy(self.native_status)),
            },
            'systemone': {'calls': self.systemone_calls,
                          'last': copy.deepcopy(self.systemone_last)},
        }


class LiveService:
    act_poll_seconds = 1.0

    def __init__(self, state_dir: str | Path, state_path: str | Path | None = None, *,
                 transcription: Any = None, action_executor: Callable[..., dict[str, Any]] | None = None,
                 cancel_operation: Callable[..., Any] | None = None,
                 broker_getter: Callable[[], Any] | None = None,
                 config_getter: Callable[[], dict[str, Any] | None] | None = None,
                 center_getter: Callable[[], Any] | None = None,
                 runtime_getter: Callable[[], Any] | None = None,
                 action_resolver: Callable[..., dict[str, Any]] | None = None,
                 config_path: str | Path | None = None,
                 speech_keepalive: Callable[[], Any] | None = None,
                 model_warmer: Callable[[dict[str, Any]], Any] | None = None,
                 clock=time.monotonic, wall_clock=time.time,
                 start_background: bool = False,
                 early_transcript_reuse: bool = True,
                 systemone: Any = None,
                 native_transport_factory: Callable[..., Any] | None = None,
                 credential_resolver: Callable[[], str | None] | None = None,
                 reasoner: Callable[..., dict[str, Any]] | None = None,
                 screen_reader: Callable[[str], dict[str, Any]] | None = None,
                 always_confirm: Callable[[str, dict[str, Any]], bool] | None = None,
                 act_starter: Callable[[str, str], dict[str, Any] | None] | None = None,
                 speech_getter: Callable[[], Any] | None = None,
                 host_input_revoker: Callable[[], dict[str, Any]] | None = None,
                 permission_context_getter: Callable[[str], dict[str, Any]] | None = None):
        self.state_dir = Path(state_dir).resolve()
        self.live_dir = self.state_dir / 'live'
        self.live_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.live_dir / 'events.jsonl'
        self.actions_path = self.live_dir / 'actions.jsonl'
        self.profile_backup_path = self.live_dir / 'profile-backups.jsonl'
        self.evidence_metrics_path = self.live_dir / 'latency.json'
        self.db_path = str(state_path) if state_path else str(self.live_dir / 'live.db')
        self.clock = clock
        self.wall_clock = wall_clock
        self.transcription = transcription
        self.early_transcript_reuse = bool(early_transcript_reuse)
        self._asr_decode_ms = 0.0
        self.speech_keepalive = speech_keepalive
        self.model_warmer = model_warmer
        self.action_executor = action_executor
        self.cancel_operation = cancel_operation
        self.host_input_revoker = host_input_revoker
        self.permission_context_getter = permission_context_getter
        self.broker_getter = broker_getter
        self.config_getter = config_getter
        self.center_getter = center_getter
        self.runtime_getter = runtime_getter
        self.action_resolver = action_resolver
        self.config_path = str(config_path) if config_path else None
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._closed = False
        self._sessions: dict[str, LiveSession] = {}
        self._tickets: dict[str, dict[str, Any]] = {}
        self._metrics = proto.LatencyRecorder()
        self.turn_tracer = TurnTracer(clock=self.clock)
        self._last_asr_activity = self.clock()
        self._last_asr_keepalive = 0.0
        self._asr_released = False
        self.asr_idle_release_seconds = max(1.0, float(os.environ.get('AXX_LIVE_ASR_IDLE_SECONDS', '90')))
        self._asr_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='axx-live-asr')
        self._presence = PresenceCoordinator(str(self.db_path), clock=clock)
        self._stop_event = threading.Event()
        self._background_thread: threading.Thread | None = None
        self.systemone = systemone
        self._systemone_injected = systemone is not None
        self.native_transport_factory = native_transport_factory
        self._credential_resolver_injected = credential_resolver
        self.reasoner = reasoner
        self.screen_reader = screen_reader
        self.always_confirm = always_confirm or (lambda _command, _inputs: False)
        self.act_starter = act_starter
        self.speech_getter = speech_getter
        self._catalog_probe_lock = threading.Lock()
        self._catalog_probe_running = False
        self._native_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='axx-live-native')
        self._reason_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='axx-live-reason')
        self._native_action_lock = threading.RLock()
        self._init_db()
        meter_path = (str(self.live_dir / 'native-usage.db') if str(self.db_path) == ':memory:'
                      else str(self.db_path))
        self.native_meter = native_proto.NativeLiveMeter(meter_path, clock=self.wall_clock)
        if self._profile_row() is None:
            profile = default_profile()
            with self._lock, self._db:
                self._db.execute('INSERT OR REPLACE INTO axx_live_profile(id, profile_json, updated_at) VALUES(1,?,?)',
                                 (json.dumps(profile, ensure_ascii=False), self.wall_clock()))
        if start_background:
            self.start_background()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _init_db(self) -> None:
        with self._lock, self._db:
            self._db.execute('PRAGMA journal_mode=WAL')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_profile (
                id INTEGER PRIMARY KEY CHECK(id=1), profile_json TEXT NOT NULL, updated_at REAL NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_profile_backups (
                id INTEGER PRIMARY KEY AUTOINCREMENT, profile_json TEXT NOT NULL,
                replaced_at REAL NOT NULL, reason TEXT NOT NULL DEFAULT '')''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_sessions (
                live_session_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL,
                presence_session_id TEXT, mission_id TEXT, state TEXT, level TEXT,
                created_at REAL NOT NULL, updated_at REAL NOT NULL, snapshot_json TEXT NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, live_session_id TEXT, at REAL NOT NULL,
                mono_ms REAL NOT NULL, type TEXT NOT NULL, data_json TEXT NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, live_session_id TEXT, operation_id TEXT,
                command_id TEXT, clause TEXT, state TEXT, inputs_json TEXT, receipt_json TEXT,
                created_at REAL NOT NULL, updated_at REAL NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_inference (
                id INTEGER PRIMARY KEY AUTOINCREMENT, live_session_id TEXT, at REAL NOT NULL,
                route TEXT, model TEXT, tokens_in INTEGER, tokens_out INTEGER,
                estimated_cost_usd REAL, inference_called INTEGER NOT NULL DEFAULT 1)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_tasks (
                said TEXT PRIMARY KEY, steps_json TEXT NOT NULL, wins INTEGER NOT NULL, fails INTEGER NOT NULL, at REAL NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_metrics (
                name TEXT PRIMARY KEY, raw_json TEXT NOT NULL, updated_at REAL NOT NULL)''')
            self._db.execute('''CREATE TABLE IF NOT EXISTS axx_live_systemone (
                id INTEGER PRIMARY KEY AUTOINCREMENT, live_session_id TEXT, at REAL NOT NULL,
                kind TEXT NOT NULL, provider TEXT, model TEXT, decision TEXT, route TEXT,
                confidence REAL, latency_ms REAL, queries INTEGER, state_bytes INTEGER,
                ok INTEGER NOT NULL DEFAULT 0, error TEXT)''')
        # Load persisted metric samples (bounded) so p50/p95/p99 survive restarts.
        try:
            row = self._db.execute("SELECT raw_json FROM axx_live_metrics WHERE name='latency'").fetchone()
            if row:
                loaded = json.loads(row['raw_json'])
                if isinstance(loaded, dict):
                    for name, values in loaded.items():
                        if isinstance(values, list) and values:
                            for value in values[-self._metrics.max_samples:]:
                                if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0:
                                    self._metrics.record(name, float(value))
        except (ValueError, sqlite3.Error):
            pass
        if self.events_path.exists() and self.events_path.stat().st_size > 24 * 1024 * 1024:
            os.replace(self.events_path, self.live_dir / f'events-{int(self.wall_clock())}.jsonl')

    def _profile_row(self) -> dict[str, Any] | None:
        row = self._db.execute('SELECT * FROM axx_live_profile WHERE id=1').fetchone()
        if not row:
            return None
        try:
            data = json.loads(row['profile_json'])
        except ValueError:
            return None
        return {'profile': data, 'updated_at': row['updated_at']}

    def _persist_metrics(self) -> None:
        try:
            with self._lock, self._db:
                self._db.execute('INSERT OR REPLACE INTO axx_live_metrics(name, raw_json, updated_at) VALUES(?,?,?)',
                                 ('latency', json.dumps(self._metrics.snapshot_raw()), self.wall_clock()))
        except sqlite3.Error:
            pass

    def _append_jsonl(self, path: Path, payload: dict[str, Any]) -> None:
        try:
            with self._lock:
                with path.open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(payload, ensure_ascii=False, allow_nan=False) + '\n')
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------------
    # Profile: default, backup, save, restore
    # ------------------------------------------------------------------
    def load_profile(self) -> dict[str, Any]:
        with self._lock:
            row = self._profile_row()
        if not row:
            return default_profile()
        return _validate_profile(_deep_merge(default_profile(), row['profile']))

    def save_profile(self, patch: dict[str, Any], *, reason: str = 'owner_update') -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError('Perfil LIVE inválido.')
        if 'profile' in patch and isinstance(patch['profile'], dict) and len(patch) == 1:
            patch = patch['profile']
        allowed_top = set(default_profile())
        extra = set(patch) - allowed_top
        if extra:
            raise ValueError('Campos de perfil LIVE no admitidos: ' + ', '.join(sorted(extra)))
        _reject_secrets(patch)
        with self._lock:
            current = self.load_profile()
            updated = _deep_merge(current, patch)
            updated['schema_version'] = PROFILE_SCHEMA
            updated['id'] = PROFILE_ID
            updated['name'] = PROFILE_NAME
            _validate_profile(updated)
            now = self.wall_clock()
            with self._db:
                self._db.execute('INSERT INTO axx_live_profile_backups(profile_json, replaced_at, reason) VALUES(?,?,?)',
                                 (json.dumps(current, ensure_ascii=False), now, str(reason)[:120]))
                self._db.execute('UPDATE axx_live_profile SET profile_json=?, updated_at=? WHERE id=1',
                                 (json.dumps(updated, ensure_ascii=False), now))
                # Keep only the last 40 local backups.
                self._db.execute('DELETE FROM axx_live_profile_backups WHERE id NOT IN (SELECT id FROM axx_live_profile_backups ORDER BY id DESC LIMIT 40)')
            self._append_jsonl(self.profile_backup_path, {'at': now, 'reason': reason, 'previous': current})
            if not self._systemone_injected:
                self.systemone = None
            return {'profile': updated, 'updated_at': now, 'backup_created': True, 'revision': hashlib.sha256(json.dumps(updated, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]}

    def settle_native_budget(self) -> dict[str, Any]:
        """Owner-only: book unresolved Native holds as spent so Native can be admitted again."""
        return self.native_meter.charge_unresolved()

    def restore_profile(self) -> dict[str, Any]:
        with self._lock:
            current = self.load_profile()
            row = self._db.execute('SELECT * FROM axx_live_profile_backups ORDER BY id DESC LIMIT 1').fetchone()
            restored = default_profile()
            source = 'defaults'
            if row:
                try:
                    candidate = _validate_profile(_deep_merge(default_profile(), json.loads(row['profile_json'])))
                    restored, source = candidate, f'backup:{row["id"]}'
                except (ValueError, TypeError):
                    restored, source = default_profile(), 'defaults_invalid_backup'
            now = self.wall_clock()
            with self._db:
                self._db.execute('INSERT INTO axx_live_profile_backups(profile_json, replaced_at, reason) VALUES(?,?,?)',
                                 (json.dumps(current, ensure_ascii=False), now, 'pre_restore'))
                self._db.execute('UPDATE axx_live_profile SET profile_json=?, updated_at=? WHERE id=1',
                                 (json.dumps(restored, ensure_ascii=False), now))
            return {'profile': restored, 'restored_from': source, 'updated_at': now, 'backup_created': True}

    def profile_backups(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._db.execute('SELECT id, replaced_at, reason FROM axx_live_profile_backups ORDER BY id DESC LIMIT ?',
                                (max(1, min(int(limit), 40)),)).fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Provider matrix / model routes / budget
    # ------------------------------------------------------------------
    def _live_cloud_access(self, profile: dict[str, Any]) -> dict[str, str]:
        if (not self.center_getter or not self.config_getter or self._closed
                or unified_policy.manual_cloud_name(profile, 'R1')):
            return {}
        try:
            center = self.center_getter()
            if center is not None:
                return center.live_auth_states((self.config_getter() or {}).get('providers') or [])
        except (AttributeError, OSError, TypeError, ValueError, RuntimeError):
            pass  # Unavailable preflight can never authorize a connection change.
        return {}

    def provider_matrix(self, *, probe: bool = False, refresh: bool = False) -> dict[str, Any]:
        cache_path = self.live_dir / 'provider_matrix.json'
        cached = None
        with self._lock:
            if not self._closed and cache_path.exists():
                try:
                    cached = json.loads(cache_path.read_text(encoding='utf-8'))
                except (ValueError, OSError):
                    cached = None
        cache_fresh = False
        if isinstance(cached, dict) and isinstance(cached.get('api_probe'), dict):
            try:
                cache_fresh = (self.wall_clock() - float(cached['api_probe'].get('checked_at') or cached.get('generated_at') or 0)) <= 6 * 3600
            except (TypeError, ValueError):
                cache_fresh = False
        config = None
        if self.config_getter:
            try:
                config = self.config_getter()
            except Exception:
                config = None
        providers = [p for p in ((config or {}).get('providers') or []) if isinstance(p, dict)]
        entries = []
        for p in providers:
            if not _official_ollama_cloud(p) or p.get('native_only'):
                continue
            entries.append({
                'name': p.get('name'), 'base_url': p.get('base_url'), 'model': p.get('model'),
                'enabled': p.get('enabled') is True, 'candidate_only': p.get('candidate_only') is True,
                'capabilities': list(p.get('capabilities') or []), 'tasks': list(p.get('tasks') or []),
                'budget_mode': p.get('budget_mode'), 'allow_sensitive': p.get('allow_sensitive'),
                'fallback_models': list(p.get('fallback_models') or []),
            })
        active_entries = [e for e in entries if e['enabled'] and not e['candidate_only']]
        configured_models = {e['model'] for e in active_entries if e.get('model')}
        for e in active_entries:
            configured_models.update(str(m) for m in e.get('fallback_models') or [] if m)
        api_listing: dict[str, Any] = {'attempted': False, 'ok': None, 'models': [], 'error': None}
        if not probe and cache_fresh:
            api_listing = {**cached['api_probe'], 'cached': True}
        active_providers = [p for p in providers if _official_ollama_cloud(p)
                            and p.get('enabled') is True and not p.get('candidate_only') and not p.get('native_only')]
        if probe and active_providers and self._ollama_cloud_key(active_providers) is not None:
            api_listing = self._probe_ollama_models(active_providers)
        schedule_catalog_probe = bool(
            not probe and active_entries and not api_listing.get('attempted'))
        if api_listing.get('attempted') and not api_listing.get('checked_at'):
            api_listing['checked_at'] = (cached.get('generated_at') if api_listing.get('cached') else None) or self.wall_clock()
        verified_ids = {m for m in api_listing.get('models') or []
                        if isinstance(m, str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', m)}
        # One Ollama Cloud key authorizes its curated catalogue (the rule intelligence_profile applies);
        # such a model counts only once the provider really lists it, and inherits no declared capabilities.
        from backend.inference.intelligence_profile import CLOUD_KNOWN_SUFFIXES
        catalogue_models = ({m for m in CLOUD_KNOWN_SUFFIXES if m in verified_ids}
                            if active_entries and api_listing.get('ok') else set())
        # Discovery alone permits an explicit text choice, never automatic promotion or vision.
        listed = sorted(verified_ids) if api_listing.get('ok') else []
        candidate_models = list(dict.fromkeys([*REQUIRED_MODELS, *sorted(configured_models), *listed]))
        candidates = []
        for model in candidate_models:
            rows = [e for e in active_entries if e.get('model') == model or model in (e.get('fallback_models') or [])]
            capabilities = sorted({cap for e in rows for cap in e.get('capabilities') or []})
            tasks = sorted({task for e in rows for task in e.get('tasks') or []})
            status = 'NOT_CONFIGURED'
            if model in configured_models:
                status = 'DECLARED_ONLY'
            if api_listing.get('attempted') and api_listing.get('ok'):
                status = 'VERIFIED' if model in verified_ids else 'NOT_LISTED_BY_PROVIDER'
            elif api_listing.get('attempted') and not api_listing.get('ok'):
                status = 'PROBE_FAILED'
            by_catalogue = model not in configured_models and model in catalogue_models
            candidates.append({'id': model, 'manual_text': bool(active_entries and status == 'VERIFIED'),
                               'configured': model in configured_models or by_catalogue,
                               'status': status, 'declared_capabilities': capabilities,
                               'declared_tasks': tasks,
                               'providers': sorted({str(e.get('name')) for e in (active_entries if by_catalogue else rows) if e.get('name')}),
                               'real_verification': 'provider /v1/models' if status in ('VERIFIED', 'NOT_LISTED_BY_PROVIDER') else None})
        def pick(preferred: tuple[str, ...]) -> dict[str, Any]:
            by_id = {c['id']: c for c in candidates}
            listing_ok = bool(api_listing.get('attempted') and api_listing.get('ok'))
            for model in preferred:
                item = by_id.get(model)
                if not item:
                    continue
                if listing_ok and item['status'] != 'VERIFIED':
                    continue
                if item['configured']:
                    return {'model': model, 'status': item['status'], 'capabilities': item['declared_capabilities'], 'providers': item['providers'],
                            'tasks': item['declared_tasks'], 'reason': 'configured and selected by route'}
            # Fallback dinámico: primer modelo realmente listado por el proveedor
            # que también esté configurado y declare la tarea requerida.
            if listing_ok:
                for item in candidates:
                    if item['configured'] and item['status'] == 'VERIFIED':
                        return {'model': item['id'], 'status': 'VERIFIED', 'capabilities': item['declared_capabilities'], 'providers': item['providers'],
                                'tasks': item['declared_tasks'], 'reason': 'first verified configured catalog candidate'}
            for model in preferred:
                item = by_id.get(model)
                if item and item['status'] == 'VERIFIED':
                    return {'model': model, 'status': 'VERIFIED_NOT_CONFIGURED_PROFILE',
                            'capabilities': item['declared_capabilities'], 'tasks': item['declared_tasks'],
                            'reason': 'verified by provider but no saved connection profile uses it'}
            return {'model': None, 'status': 'NO_VERIFIED_MODEL', 'capabilities': [], 'tasks': [],
                    'reason': 'no candidate satisfies real evidence; manual selection remains available'}
        with self._lock:
            if self._closed:
                return {'schema_version': 1, 'closed': True, 'routes': {},
                        'candidates': [], 'api_probe': api_listing}
            engine_snapshot = self.engine_status()
        selected_models = engine_snapshot['unified']['routing']
        matrix = {
            'schema_version': 1, 'generated_at': self.wall_clock(),
            'profile': PROFILE_NAME, 'provider_kind': 'ollama_cloud',
            'connection_profile': 'axx1.1', 'api_probe': api_listing,
            'configured_profiles': entries[:40],
            'candidates': candidates,
            'routes': {
                'R0': {'name': 'REFLEX determinista', 'inference': False, 'model': None,
                       'latency_target_ms': 10},
                'R1': {'name': 'Rápida', 'inference': True, 'candidate': 'deepseek-v4.1-flash:1214',
                       **pick((selected_models['R1'], 'deepseek-v4.1-flash:1214', 'deepseek-v4.1-flash', 'mimo-v2.6-flash', 'glm-5.3-flash'))},
                'R2': {'name': 'Razonamiento', 'inference': True, 'candidate': 'mimo-v2.6-pro',
                       **pick((selected_models['R2'], 'mimo-v2.6-pro', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash'))},
                'R3': {'name': 'Visión y herramientas', 'inference': True,
                       'candidates': ['gemma4:31b', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash', 'mimo-v2.6-pro'],
                       **pick((selected_models['R3'], 'gemma4:31b', 'deepseek-v4.1-flash:1214', 'mimo-v2.6-flash', 'mimo-v2.6-pro'))},
            },
            'manual_selection_preserved': True, 'ax_connect_reserve_percent': 30,
            'auto_purchase_credits': False,
            'native_live': {
                'available': bool(engine_snapshot['native_live']['admission'].get('allowed')),
                'mode': (self.load_profile().get('engine') or {}).get('mode', 'hybrid'),
                'provider': 'gemini_live', 'models': ['gemini-live-1', 'gemini-live-duplex-1'],
                'candidate_model': 'gemini-live-1', 'experimental_model': 'gemini-live-duplex-1',
                'transport': 'live_interactions_websocket', 'credentials': 'vault_only',
                'admission': engine_snapshot['native_live']['admission'],
                'catalog': native_proto.model_catalog(),
                'reason': 'Opcional bajo demanda; Hybrid es el modo predeterminado y el fallback conserva la sesión.',
            },
            'limitations': [
                'Ollama Cloud does not provide native full-duplex audio/video; AXX Hybrid uses local capture/VAD/ASR/TTS.',
                'A candidate ID is not assumed to support vision/tools: declared capabilities come from saved provider entries and, when probed, the provider /models listing.',
                'Gemini Native Live requires explicit Vault credential, privacy consent, verified billing/credit eligibility and budget; it is never enabled by default.',
            ],
        }
        with self._lock:
            # A network probe may finish after close(). Never reopen state files
            # after shutdown (Windows cannot remove/restore an open cache file).
            if not self._closed:
                try:
                    cache_path.write_text(json.dumps(matrix, ensure_ascii=False, indent=2), encoding='utf-8')
                except OSError:
                    pass
        if schedule_catalog_probe:
            # Discover the real Ollama catalogue once per cache window without
            # blocking the control/audio path or any status request. Scheduled
            # after the cache write so the probe's verified result is not
            # overwritten by the stale snapshot this call returned.
            self._schedule_catalog_probe()
        return matrix

    def _schedule_catalog_probe(self) -> None:
        with self._catalog_probe_lock:
            if self._catalog_probe_running or self._closed:
                return
            self._catalog_probe_running = True

        def _run() -> None:
            try:
                if not self._closed:
                    self.provider_matrix(probe=True)
            except Exception:
                pass
            finally:
                with self._catalog_probe_lock:
                    self._catalog_probe_running = False

        threading.Thread(target=_run, name='axx-live-catalog-probe', daemon=True).start()

    def _ollama_cloud_key(self, providers: list[dict[str, Any]]) -> str | None:
        entries = [p for p in providers if isinstance(p, dict) and _official_ollama_cloud(p)]
        if not entries:
            return None
        try:
            from backend.ollama_cloud import OllamaCloudCenter
            center = OllamaCloudCenter(self.config_path, None)
            for entry in entries:
                key, state = center._key_for(entry)
                if key and state == 'READY':
                    return key
        except Exception:
            pass
        for entry in entries:
            env = entry.get('api_key_env')
            if isinstance(env, str) and os.environ.get(env):
                return os.environ[env]
        return None

    def _probe_ollama_models(self, providers: list[dict[str, Any]]) -> dict[str, Any]:
        # GET /v1/models is public. One fixed origin, no bearer or redirects.
        # A listed model is not proof that this connection can generate.
        if not any(_official_ollama_cloud(p) and p.get('enabled') is True
                   and not p.get('candidate_only') and not p.get('native_only') for p in providers):
            return {'attempted': False, 'ok': None, 'models': [], 'error': 'NO_PROVIDER'}
        import urllib.request
        from backend.inference.router import NoRedirect
        url = 'https://ollama.com/v1/models'
        request = urllib.request.Request(url, headers={'Accept': 'application/json'})
        try:
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=8) as response:
                data = json.loads(response.read(2_000_000).decode('utf-8'))
            if not isinstance(data, dict) or not isinstance(data.get('data'), list):
                raise ValueError('Invalid catalog')
            ids = sorted({item['id'] for item in data['data']
                          if isinstance(item, dict) and isinstance(item.get('id'), str) and item['id']})
            return {'attempted': True, 'ok': True, 'models': ids, 'error': None,
                    'source': url, 'checked_at': self.wall_clock()}
        except (ValueError, OSError) as exc:
            return {'attempted': True, 'ok': False, 'models': [], 'error': type(exc).__name__}

    def route_model(self, route: str, *, needs_vision: bool = False, needs_tools: bool = False,
                    preferred_model: str | None = None, manual_text: bool = False) -> dict[str, Any]:
        if route not in ('R0', 'R1', 'R2', 'R3'):
            raise ValueError('Ruta LIVE inválida.')
        matrix = self.provider_matrix(probe=False)
        if route == 'R0':
            return {'route': 'R0', 'model': None, 'inference': False, 'reason': 'REFLEX determinista local'}
        info = dict(matrix['routes'][route])
        if preferred_model:
            preferred = next((c for c in matrix['candidates'] if c['id'] == preferred_model
                              and (c['configured'] or (manual_text and route in ('R1', 'R2')
                                                       and c.get('manual_text') and not needs_vision and not needs_tools))
                              and c['status'] in ('VERIFIED', 'DECLARED_ONLY')), None)
            if preferred is not None:
                info.update(model=preferred['id'], status=preferred['status'],
                            capabilities=preferred['declared_capabilities'], providers=preferred['providers'])
        if needs_vision or needs_tools:
            caps = set(info.get('capabilities') or [])
            if needs_vision and 'vision' not in caps or needs_tools and 'tools' not in caps:
                # Try another configured route candidate with required capabilities.
                # When the provider catalogue was probed, never pick a model the
                # provider did not actually list.
                listing_ok = bool((matrix.get('api_probe') or {}).get('ok'))
                for candidate in matrix['candidates']:
                    if (candidate.get('configured')
                            and (not listing_ok or candidate.get('status') == 'VERIFIED')
                            and (not needs_vision or 'vision' in candidate['declared_capabilities'])
                            and (not needs_tools or 'tools' in candidate['declared_capabilities'])):
                        info.update(model=candidate['id'], status=candidate['status'],
                                    capabilities=candidate['declared_capabilities'],
                                    providers=candidate['providers'],
                                    reason='first configured candidate with declared required capabilities')
                        break
        info['route'] = route
        caps = set(info.get('capabilities') or [])
        eligible = bool(info.get('model') and info.get('status') in ('VERIFIED', 'DECLARED_ONLY')
                        and (not needs_vision or 'vision' in caps)
                        and (not needs_tools or 'tools' in caps))
        info['inference'] = eligible
        if not eligible:
            info['model'] = None
            info['reason'] = 'no enabled configured model satisfies required capabilities and catalog evidence'
        return info

    def record_inference(self, live_session_id: str, *, route: str, model: str | None,
                         tokens_in: int = 0, tokens_out: int = 0, estimated_cost_usd: float = 0.0,
                         inference_called: bool = True) -> dict[str, Any]:
        if route not in ('R0', 'R1', 'R2', 'R3'):
            raise ValueError('Ruta de inferencia inválida.')
        if route == 'R0' and inference_called:
            raise ValueError('R0 REFLEX nunca llama al modelo.')
        if inference_called and (not isinstance(model, str) or not model.strip()):
            raise ValueError('Se requiere modelo efectivo cuando se llama inferencia.')
        for value, name in ((tokens_in, 'tokens_in'), (tokens_out, 'tokens_out')):
            if type(value) is not int or not 0 <= value <= 10_000_000:
                raise ValueError(f'{name} inválido.')
        if type(estimated_cost_usd) not in (int, float) or not math.isfinite(estimated_cost_usd) or not 0 <= estimated_cost_usd <= 10000:
            raise ValueError('Coste estimado inválido.')
        session = self._sessions.get(live_session_id)
        now = self.wall_clock()
        with self._lock, self._db:
            self._db.execute('''INSERT INTO axx_live_inference
                (live_session_id, at, route, model, tokens_in, tokens_out, estimated_cost_usd, inference_called)
                VALUES(?,?,?,?,?,?,?,?)''',
                (live_session_id, now, route, model, tokens_in, tokens_out, float(estimated_cost_usd), 1 if inference_called else 0))
            if session is not None:
                budget = session.budget
                if inference_called:
                    budget['inference_calls'] += 1
                    budget['tokens_in'] += tokens_in
                    budget['tokens_out'] += tokens_out
                    budget['estimated_cost_usd'] = round(budget['estimated_cost_usd'] + float(estimated_cost_usd), 6)
                    by_route = budget['by_route'].setdefault(route, {'calls': 0, 'tok': 0, 'usd': 0.0})
                    by_route['calls'] += 1
                    by_route['tok'] += tokens_in + tokens_out
                    by_route['usd'] = round(by_route['usd'] + float(estimated_cost_usd), 6)
                else:
                    budget['actions_without_inference'] += 1
        return {'recorded': True, 'at': now, 'route': route, 'model': model,
                'inference_called': inference_called, 'estimated_cost_usd': float(estimated_cost_usd)}

    def budget(self, live_session_id: str | None = None) -> dict[str, Any]:
        session = self._sessions.get(live_session_id) if live_session_id else None
        base = copy.deepcopy(session.budget) if session else {'inference_calls': 0, 'tokens_in': 0, 'tokens_out': 0,
                                                               'estimated_cost_usd': 0.0, 'actions_without_inference': 0,
                                                               'by_route': {}}
        if session:
            base['session_seconds'] = round(self.clock() - session.created_at_mono, 3)
            base['model_effective'] = session.profile.get('routing', {}).get('R1', {}).get('model') or session.profile.get('routing', {}).get('R1', {}).get('candidate')
        base['ax_connect_reserve_percent'] = 30
        base['auto_purchase_credits'] = False
        base['infer_per_audio_fragment'] = False
        session_usage = None
        if session is not None:
            try:
                session_usage = self.native_meter.session_usage(session.live_session_id)
            except Exception:
                pass  # Native accounting failure must not break independent Hybrid status.
        base['native_live'] = {
            'meter': self.native_meter.snapshot(),
            'session_usage': session_usage,
            'active': (session.native_bridge.snapshot() if session and session.native_bridge is not None else None),
            'gdp_credit_eligibility': ((session.profile.get('native_live') or {}).get('budget') or {}
                                       ).get('gdp_credit_eligibility', 'unverified') if session else 'unverified',
            'cost_basis': 'estimated_from_official_docs_not_invoice',
        }
        base['systemone'] = {
            'calls': session.systemone_calls if session else 0,
            'last': copy.deepcopy(session.systemone_last) if session else None,
            'status': self.systemone_status(),
            'estimated_cost_usd': 0.0,
        }
        base['source_of_cost'] = ('estimated ledger in AXX; official consumption lives in Ollama Center '
                                  'and Google AI Studio billing for Native Live')
        center = None
        if self.center_getter:
            try:
                center = self.center_getter()
            except Exception:
                center = None
        if center is not None and hasattr(center, 'snapshot'):
            try:
                snapshot = center.snapshot(refresh=False)
                base['ollama_center'] = {
                    'connection': snapshot.get('connection'), 'balance': snapshot.get('balance'),
                    'budget': snapshot.get('budget'), 'usage': snapshot.get('usage'),
                    'sync': snapshot.get('sync'), 'schema_version': snapshot.get('schema_version'),
                }
            except Exception:
                base['ollama_center'] = {'error': 'No se pudo consultar Ollama Center en este momento.'}
        return base

    # ------------------------------------------------------------------
    # Native intelligence: Laya System 1, Unified policy, Gemini Native Live
    # ------------------------------------------------------------------
    def _ensure_systemone(self) -> Any:
        if self.systemone is not None:
            return self.systemone
        profile = self._effective_profile()
        cfg = profile.get('systemone') if isinstance(profile.get('systemone'), dict) else {}
        if cfg.get('enabled') is not True:
            return None
        connection = str(cfg.get('vault_connection') or '').strip()
        resolver = (make_lazy_resolver(self.config_getter, self.config_path, connection, kind=None)
                    if connection else None)
        try:
            self.systemone = systemone_adapter.from_profile(
                profile, api_key_resolver=resolver, clock=self.clock, wall_clock=self.wall_clock)
        except Exception:
            self.systemone = None
        return self.systemone

    def systemone_status(self) -> dict[str, Any]:
        profile = self._effective_profile()
        cfg = profile.get('systemone') if isinstance(profile.get('systemone'), dict) else {}
        adapter = self._ensure_systemone()
        if adapter is not None and hasattr(adapter, 'status'):
            try:
                status = adapter.status()
                if isinstance(status, dict):
                    return {**status, 'enabled': True, 'mode': 'optional_advisory',
                            'reflex_priority': True, 'advisory_only': True}
            except Exception:
                pass
        return {
            'provider': 'laya_http', 'model': cfg.get('model') or systemone_adapter.DEFAULT_MODEL,
            'configured': bool(cfg.get('enabled') is True and adapter is not None),
            'enabled': bool(cfg.get('enabled') is True), 'mode': 'optional_advisory',
            'endpoint_path': cfg.get('endpoint') or '/v1/systemone',
            'timeout_ms': cfg.get('timeout_ms'), 'confidence_threshold': cfg.get('confidence_threshold'),
            'max_calls_per_minute': cfg.get('max_calls_per_minute'),
            'max_calls_per_session': cfg.get('max_calls_per_session'),
            'downloaded_by_axx': False, 'download_requires_owner_authorization': True,
            'contract': 'POST /v1/systemone (Laya laya-serve / Jev-compatible)',
            'license': 'Apache-2.0 (convaiinnovations/laya-multilingual, 322M)',
            'reflex_priority': True, 'advisory_only': True, 'calls': 0, 'estimated_cost_usd': 0.0,
            'reason': None if cfg.get('enabled') is not True else 'adapter_unavailable',
        }

    def _systemone_context(self, session: LiveSession, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        context: dict[str, Any] = {
            'active_tts': bool(session.tts_active),
            'has_active_operation': bool(session.active_operation),
            'has_window': isinstance(session.context.get('current_window'), dict),
            'has_point': isinstance(session.context.get('point'), dict),
            'has_ax_elements': bool(session.context.get('ax_elements')),
            'candidate_count': len(session.context.get('window_candidates') or []),
            'intent_revision': session.intent_revision,
            'engine': (session.profile.get('engine') or {}).get('mode', 'hybrid'),
        }
        operation = session.active_operation if isinstance(session.active_operation, dict) else None
        if operation and operation.get('command_id'):
            context['active_operation'] = str(operation.get('command_id'))[:80]
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key in ('active_tts', 'has_active_operation', 'has_window', 'has_point',
                           'has_ax_elements', 'candidate_count', 'intent_revision', 'engine',
                           'active_operation', 'window_changed', 'observation_id', 'ax_roles'):
                    context[key] = value
        return context

    def _systemone_advisory(self, session: LiveSession, kind: str, text: str, *,
                            state: dict[str, Any] | None = None,
                            emit: bool = True, persist: bool = True) -> dict[str, Any] | None:
        adapter = self._ensure_systemone()
        if adapter is None or not hasattr(adapter, 'evaluate'):
            return None
        with self._lock:
            if session.closed:
                return None
            live_session_id = session.live_session_id
            context = self._systemone_context(session, state)
        started = self.clock()
        try:
            decision = adapter.evaluate(text, kind=kind, state=context, session_id=live_session_id)
        except Exception as exc:
            decision = {'ok': False, 'provider': 'laya_http', 'kind': kind, 'decision': None,
                        'confidence': 0.0, 'route': 'review', 'abstain': True,
                        'reasons': ['adapter_exception'], 'error': type(exc).__name__,
                        'advisory_only': True, 'reflex_priority': True}
        if not isinstance(decision, dict):
            decision = {'ok': False, 'provider': 'laya_http', 'kind': kind, 'decision': None,
                        'confidence': 0.0, 'route': 'review', 'abstain': True,
                        'reasons': ['invalid_adapter_result'], 'advisory_only': True, 'reflex_priority': True}
        elapsed_ms = round(max(0.0, (self.clock() - started) * 1000.0), 3)
        cfg_model = (self._effective_profile().get('systemone') or {}).get('model')
        summary = {
            'ok': bool(decision.get('ok')), 'advisory_only': True, 'reflex_priority': True,
            'provider': decision.get('provider') or 'laya_http',
            'model': decision.get('model') or cfg_model,
            'kind': kind, 'decision': decision.get('decision'), 'confidence': decision.get('confidence'),
            'route': decision.get('route') or 'review', 'abstain': bool(decision.get('abstain', True)),
            'reasons': list(decision.get('reasons') or [])[:8],
            'latency_ms': round(float(decision.get('latency_ms') if decision.get('latency_ms') is not None
                                     else elapsed_ms), 3),
            'queries': int(decision.get('queries') or 0),
            'state_bytes': int(decision.get('state_bytes') or 0),
            'usage': decision.get('usage') if isinstance(decision.get('usage'), dict) else {'estimated_cost_usd': 0.0},
            'error': decision.get('error'),
        }
        now = self.wall_clock()
        with self._lock:
            current = self._sessions.get(live_session_id)
            if current is not None and persist:
                current.systemone_calls += 1
                current.systemone_last = summary
                try:
                    with self._db:
                        self._db.execute(
                            """INSERT INTO axx_live_systemone
                               (live_session_id, at, kind, provider, model, decision, route, confidence,
                                latency_ms, queries, state_bytes, ok, error)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (live_session_id, now, kind[:40], summary['provider'], summary['model'],
                             summary['decision'], summary['route'], float(summary['confidence'] or 0.0),
                             float(summary['latency_ms']), summary['queries'], summary['state_bytes'],
                             1 if summary['ok'] else 0, str(summary['error'] or '')[:80] or None))
                except sqlite3.Error:
                    pass
            if summary['ok']:
                try:
                    self.metric('systemone_latency_ms', float(summary['latency_ms']))
                except Exception:
                    pass
            if current is not None and emit:
                self._emit(current, 'systemone.decision', summary)
        return decision

    def systemone_evaluate(self, live_session_id: str, kind: str, text: str,
                           state: dict[str, Any] | None = None) -> dict[str, Any]:
        if kind not in systemone_adapter.DECISION_KINDS:
            raise ValueError('kind de System One inválido.')
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= systemone_adapter.MAX_TEXT:
            raise ValueError('Texto de System One inválido.')
        with self._lock:
            session = self.session(live_session_id)
        decision = self._systemone_advisory(session, kind, text.strip(), state=state)
        if decision is None:
            return {'ok': False, 'enabled': False, 'reason': 'systemone_disabled',
                    'advisory_only': True, 'reflex_priority': True, 'route': 'review'}
        return decision

    def _native_credential_resolver_for(self, connection: str | None) -> Callable[[], str | None]:
        if self._credential_resolver_injected is not None:
            return self._credential_resolver_injected
        return make_lazy_resolver(self.config_getter, self.config_path, connection or None, kind='gemini')

    def _native_vault_state(self, profile: dict[str, Any]) -> str:
        if self._credential_resolver_injected is not None:
            try:
                return 'READY' if self._credential_resolver_injected() else 'VAULT_NOT_READY'
            except Exception:
                return 'UNAVAILABLE'
        native = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
        connection = str(native.get('vault_connection') or '').strip() or None
        config = None
        if self.config_getter is not None:
            try:
                config = self.config_getter()
            except Exception:
                config = None
        try:
            result = resolve_vault_secret(self.config_path, config, connection, kind='gemini')
            return str(result.get('state') or 'UNAVAILABLE')
        except Exception:
            return 'UNAVAILABLE'

    def engine_status(self) -> dict[str, Any]:
        profile = self._effective_profile()
        engine = profile.get('engine') if isinstance(profile.get('engine'), dict) else {}
        vault_state = self._native_vault_state(profile)
        resolver = (lambda: 'vault-ready') if vault_state == 'READY' else (lambda: None)
        effective = one_touch.effective_engine_mode(profile)
        admission_profile = profile
        if effective != 'hybrid' and engine.get('mode') != effective:
            # Automático + opt-in resuelven a un modo técnico distinto del
            # valor persistido "hybrid"; la admisión debe evaluar el modo real.
            admission_profile = {**profile, 'engine': {**engine, 'mode': effective}}
        admission = native_proto.evaluate_admission(
            admission_profile, credential_resolver=resolver, meter=self.native_meter, now=self.wall_clock())
        native = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
        public_native = {key: copy.deepcopy(native.get(key)) for key in
                         ('enabled', 'provider', 'model', 'models', 'transport', 'voice', 'language',
                          'thinking_level', 'vault_connection', 'device', 'vision', 'privacy',
                          'duplex_experimental_ack', 'budget', 'reconnect', 'fallback') if key in native}
        experience = engine.get('experience_mode', 'automatic')
        return {
            'schema_version': 1, 'generated_at': self.wall_clock(),
            'mode': engine.get('mode', 'hybrid'), 'experience_mode': experience,
            'effective_mode': effective,
            'label': engine.get('label', 'Automático'),
            'hybrid_default': True, 'native_on_demand': bool(engine.get('on_demand', True)),
            'auto_native_opt_in': bool(engine.get('auto_native_opt_in', False)),
            'duplex_experimental': bool(engine.get('duplex_experimental', False)),
            'fallback_to_hybrid': bool(engine.get('fallback_to_hybrid', True)),
            'modes': one_touch.mode_profiles(),
            'native_variants': [
                {'id': 'native', 'label': 'Native Live', 'status': 'on_demand', 'model': 'gemini-live-1'},

                {'id': 'duplex_experimental', 'label': 'Duplex experimental', 'status': 'experimental',
                 'model': 'gemini-live-duplex-1'},
            ],
            'native_live': {
                'admission': admission, 'vault_state': vault_state,
                'profile': public_native, 'catalog': native_proto.model_catalog(),
                'meter': self.native_meter.snapshot(),
            },
            'systemone': self.systemone_status(),
            'unified': unified_policy.UnifiedIntelligencePolicy.from_profile(profile).describe(),
            'ax_connect_reserve_percent': 30, 'auto_purchase_credits': False,
            'source_of_cost': 'estimated local ledger; official consumption lives in Google AI Studio billing',
        }

    def _native_active(self, session: LiveSession) -> bool:
        bridge = session.native_bridge
        return bool(bridge is not None and getattr(bridge, 'state', None) in
                    ('created', 'connecting', 'connected', 'reconnecting'))

    def _unified_plan_event(self, session: LiveSession, text: str, update: dict[str, Any],
                            systemone_decision: dict[str, Any] | None) -> dict[str, Any]:
        plan = unified_policy.UnifiedIntelligencePolicy.from_profile(session.profile).decide_task(
            text, semantic=update.get('semantic'), analysis=update.get('analysis'),
            systemone=systemone_decision)
        self._emit(session, 'unified.plan', {
            'engine': plan.get('engine'), 'route': plan.get('route'), 'model': plan.get('model'),
            'inference': bool(plan.get('inference')), 'reason': plan.get('reason'),
            'single_model_call': bool(plan.get('single_model_call')),
            'models_called': list(plan.get('models_called') or []),
            'reflex_priority': True,
            'operational_primary': plan.get('operational_primary'),
            'systemone': plan.get('advisory_systemone'),
        })
        session.native_status['unified_last'] = {
            'route': plan.get('route'), 'engine': plan.get('engine'), 'model': plan.get('model'),
            'at': self.wall_clock()}
        return plan

    def start_native_session(self, live_session_id: str) -> dict[str, Any]:
        # Claim the existing session before resolving credentials or constructing
        # a transport. Concurrent clicks must not leave an overwritten socket.
        with self._lock:
            session = self.session(live_session_id)
            if session.native_starting:
                return {'started': False, 'allowed': False, 'reason': 'ALREADY_STARTING'}
            session.native_starting = True
        try:
            return self._start_native_session(live_session_id)
        finally:
            with self._lock:
                session.native_starting = False

    def _start_native_session(self, live_session_id: str) -> dict[str, Any]:
        with self._lock:
            session = self.session(live_session_id)
            if session.manual_mode:
                return {'started': False, 'allowed': False, 'reason': 'MANUAL_CONTROL_ACTIVE'}
            if session.closed:
                return {'started': False, 'allowed': False, 'reason': 'SESSION_CLOSED'}
            profile = copy.deepcopy(session.profile)
            effective_mode = one_touch.effective_engine_mode(profile)
            if effective_mode == 'hybrid':
                return {'started': False, 'allowed': False, 'reason': 'HYBRID_DEFAULT',
                        'mode': 'hybrid', 'experience_mode': (profile.get('engine') or {}).get(
                            'experience_mode', 'automatic')}
            if self._native_active(session):
                return {'started': False, 'allowed': True, 'reason': 'ALREADY_ACTIVE',
                        'native': session.native_bridge.snapshot()}
            profile['engine'] = {**copy.deepcopy(profile.get('engine') or {}), 'mode': effective_mode}
        connection = (profile.get('native_live') or {}).get('vault_connection')
        secrets: dict[str, str | None] = {}

        def resolve_once() -> str | None:
            if 'key' not in secrets:
                try:
                    secrets['key'] = self._native_credential_resolver_for(connection)()
                except Exception:
                    secrets['key'] = None
            return secrets['key']

        admission = native_proto.evaluate_admission(
            profile, credential_resolver=resolve_once, meter=self.native_meter, now=self.wall_clock())
        if not admission.get('allowed'):
            with self._lock:
                current = self._sessions.get(live_session_id)
                if current is not None and not current.closed:
                    current.native_status = {
                        'active': False, 'mode': admission.get('mode'), 'model': admission.get('model'),
                        'blocked_reason': admission.get('reason'), 'credentials_state': admission.get('credentials_state'),
                        'gdp_credit_eligibility': admission.get('gdp_credit_eligibility'),
                    }
                    self._emit(current, 'native.blocked', {
                        'reason': admission.get('reason'), 'detail': admission.get('detail'),
                        'model': admission.get('model'), 'mode': admission.get('mode'),
                        'credentials_state': admission.get('credentials_state'),
                        'gdp_credit_eligibility': admission.get('gdp_credit_eligibility'),
                        'fallback': 'hybrid'})
            return {'started': False, **admission}
        cfg = copy.deepcopy(profile.get('native_live') or {})
        cfg['model'] = admission['model']
        reservation_id = uuid.uuid4().hex
        paid = (cfg.get('budget') or {}).get('billing_plan') != 'free_tier'
        if paid:
            reservation = self.native_meter.reserve(
                reservation_id=reservation_id, live_session_id=live_session_id,
                reserve_usd=admission['budget_reservation_usd'],
                daily_cap_usd=admission['max_daily_usd'])
            if not reservation.get('allowed'):
                with self._lock:
                    if not session.closed:
                        self._emit(session, 'native.blocked', {
                            'reason': reservation['reason'], 'model': cfg['model'], 'fallback': 'hybrid'})
                return {'started': False, 'allowed': False, 'reason': reservation['reason']}
        secret = secrets.get('key')
        holder: dict[str, Any] = {}

        def on_event(event: dict[str, Any]) -> None:
            bridge = holder.get('bridge')
            if bridge is not None:
                self._on_native_transport_event(session, bridge, event)

        try:
            if self.native_transport_factory is not None:
                transport = self.native_transport_factory(cfg, secret, on_event)
            else:
                transport = native_proto.GeminiLiveWebSocketTransport(api_key=secret or '', on_event=on_event)
        except Exception as exc:
            if paid:
                try:
                    self.native_meter.release(reservation_id)  # No interaction.create was sent.
                except Exception:
                    pass  # Failed accounting stays latched; never silently retry spending.
            with self._lock:
                current = self._sessions.get(live_session_id)
                if current is not None and not current.closed:
                    current.native_status = {'active': False, 'mode': admission.get('mode'),
                                             'model': cfg['model'], 'blocked_reason': 'TRANSPORT_UNAVAILABLE',
                                             'error': type(exc).__name__}
                    self._emit(current, 'native.blocked', {
                        'reason': 'TRANSPORT_UNAVAILABLE', 'model': cfg['model'],
                        'mode': admission.get('mode'), 'fallback': 'hybrid'})
            return {'started': False, 'allowed': True, 'reason': 'TRANSPORT_UNAVAILABLE',
                    'model': cfg['model']}
        bridge = native_proto.NativeLiveBridge(
            live_session_id=live_session_id, config=cfg, transport=transport,
            reservation_id=reservation_id,
            emit=lambda event_type, data: self._native_bridge_emit(session, holder.get('bridge'), event_type, data),
            execute_tool=lambda name, arguments, call_id: self._native_tool_call(session, name, arguments, call_id),
            on_output_state=lambda active, data: self._native_output_state(session, active, data),
            on_user_transcript=lambda text, is_user: self._native_user_transcript(session, text, is_user),
            on_ended=lambda reason: self._native_ended(session, holder.get('bridge'), reason),
            on_budget_exceeded=lambda reason, usage: self._native_budget_exceeded(session, reason, usage),
            meter=self.native_meter, clock=self.clock, wall_clock=self.wall_clock,
            # A long answer being thought out must not hold up the next «abre…».
            tool_submitter=lambda fn: (self._reason_executor if fn.tool == 'axx_reason' else self._native_executor).submit(fn),
            background=True)
        holder['bridge'] = bridge
        with self._lock:
            current = self._sessions.get(live_session_id)
            if current is None or current.closed:
                try:
                    transport.close()
                except Exception:
                    pass
                if paid:
                    try:
                        self.native_meter.release(reservation_id)
                    except Exception:
                        pass
                return {'started': False, 'allowed': True, 'reason': 'SESSION_CLOSED'}
            current.native_bridge = bridge
            current.native_status = {'active': True, 'mode': admission.get('mode'), 'model': cfg['model'],
                                     'state': bridge.state, 'interaction_id': bridge.interaction_id}
            self._emit(current, 'native.admitted', {
                'model': cfg['model'], 'mode': admission.get('mode'),
                'experimental': admission.get('experimental'), 'provider': 'gemini_live',
                'transport': admission.get('transport'), 'credentials_state': 'VAULT_READY',
                'estimated_reserve_usd': admission.get('estimated_reserve_usd'),
                'max_session_minutes': admission.get('max_session_minutes'),
                'max_session_usd': admission.get('max_session_usd'),
                'gdp_credit_eligibility': admission.get('gdp_credit_eligibility'),
                'billing_plan': admission.get('billing_plan'),
                'with_video': admission.get('with_video'), 'reflex_priority': True})
        snapshot = bridge.start()
        with self._lock:
            current = self._sessions.get(live_session_id)
            if current is not None and not current.closed:
                current.native_status = {'active': self._native_active(current), 'mode': admission.get('mode'),
                                         'model': cfg['model'], 'state': bridge.state,
                                         'interaction_id': bridge.interaction_id}
                self._persist_session(current)
        if snapshot.get('state') not in ('connecting', 'connected', 'reconnecting'):
            self._native_ended(session, bridge, 'start_failed')
            return {'started': False, 'allowed': True, 'reason': 'START_FAILED', 'model': cfg['model']}
        return {'started': True, 'allowed': True, 'model': cfg['model'], 'mode': admission.get('mode'),
                'reserve_usd': admission.get('estimated_reserve_usd'),
                'native': bridge.snapshot()}

    def stop_native_session(self, live_session_id: str, reason: str = 'user_stop') -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(live_session_id)
            bridge = session.native_bridge if session is not None else None
            if session is not None:
                session.native_bridge = None
                session.native_status = {'active': False, 'mode': 'hybrid', 'model': None,
                                         'reason': reason}
        if bridge is not None:
            try:
                bridge.close(reason=reason)
            except Exception:
                pass
        return {'stopped': bridge is not None, 'live_session_id': live_session_id, 'reason': reason}

    def _on_native_transport_event(self, session: LiveSession, bridge: Any, event: dict[str, Any]) -> None:
        try:
            bridge.handle_event(event)
        except Exception as exc:
            with self._lock:
                if not session.closed:
                    self._emit(session, 'native.protocol_error', {'error': type(exc).__name__,
                                                                  'message': str(exc)[:160]})

    def _native_bridge_emit(self, session: LiveSession, bridge: Any, event_type: str,
                            data: dict[str, Any] | None) -> None:
        data = data if isinstance(data, dict) else {}
        with self._lock:
            if session.closed:
                return
            if event_type in ('native.audio_start', 'native.audio.append') and (
                    session.manual_mode or session.native_reply_muted or session.profile.get('tts', {}).get('silent_mode') is True):
                return
            if event_type in ('native.audio_start', 'native.audio_stop'):
                # Output state is owned by _native_output_state (single transition).
                pass
            elif event_type == 'native.transcript_delta':
                source = str(data.get('source') or 'user')[:20]
                text = str(data.get('text') or '')[:2000]
                if source == 'user':
                    session.native_transcript['user'] = text
                self._emit(session, 'transcript_partial', {
                    'stable_prefix': '', 'provisional_suffix': text, 'text': text,
                    'native': True, 'source': source, 'interim': bool(data.get('interim')),
                    'intent_revision': session.intent_revision, 'changed': False,
                    'invalidated': False, 'executable': False})
            elif event_type == 'native.transcript_final':
                source = str(data.get('source') or 'user')[:20]
                text = str(data.get('text') or '')[:4000]
                if source == 'user' and text:
                    session.last_final_text = text
                self._emit(session, 'transcript_final', {
                    'text': text, 'stable_text': text, 'provisional_suffix': '',
                    'native': True, 'source': source, 'early_reused': False,
                    'intent_revision': session.intent_revision,
                    'analysis': {'executable': False, 'reason': 'native_interface'},
                    'semantic_kind': None, 'preview_kind': None})
            elif event_type == 'native.budget_exceeded':
                data = {**data, 'advisory_only': False}
            self._emit(session, event_type, data)

    def _native_output_state(self, session: LiveSession, active: bool, data: dict[str, Any] | None) -> None:
        data = data if isinstance(data, dict) else {}
        with self._lock:
            if session.closed:
                return
            if active and (session.manual_mode or session.native_reply_muted or session.profile.get('tts', {}).get('silent_mode') is True):
                active = False
                data = {**data, 'muted': True}
            if active:
                session.tts_active = True
                session.tts_generation = max(session.tts_generation + 1,
                                             int(data.get('output_generation') or 0))
                session.state = 'speaking'
                session.tts_generation_started_at = self.clock()
                try:
                    self._presence.attention(session.presence_session_id, mode='speaking', tts_playing=True)
                except Exception:
                    pass
            else:
                was_active = session.tts_active
                session.tts_active = False
                session.tts_generation += 1
                if not session.paused and not session.emergency_stopped and session.audio_active:
                    session.state = 'listening'
                    try:
                        self._presence.attention(session.presence_session_id, mode='listening', tts_playing=False)
                    except Exception:
                        pass
                    if was_active:
                        self._emit(session, 'listening_resumed', {'reason': 'native_output_done'})
            self._emit(session, 'native.output_state', {'active': active, **{
                k: data.get(k) for k in ('reason', 'output_generation') if k in data}})

    def _native_user_transcript(self, session: LiveSession, text: str, is_user: bool) -> None:
        if not is_user or not isinstance(text, str) or not text.strip():
            return
        clean = re.sub(r'\s+', ' ', text).strip()[:4000]
        classification = None
        bridge = None
        with self._lock:
            if session.closed:
                return
            bridge = session.native_bridge
            if self._answer_to_ask(session, {'id': 'native-' + uuid.uuid4().hex[:10], 'generation_at_start': session.generation}, clean):
                self._emit(session, 'native.user_transcript', {'text': clean, 'classification': 'PERMISSION_ANSWER', 'executed': False})
                return
            if proto.stop_lead(clean):
                session.order_epoch += 1
            if session.tts_active:
                classification = proto.classify_interruption(clean, active_kind='speaking')
                if classification['type'] in ('EMERGENCY_STOP', 'CANCEL_SESSION', 'CANCEL_TASK', 'PAUSE'):
                    utterance = {
                        'id': 'native-' + uuid.uuid4().hex[:10], 'generation_at_start': session.generation,
                        'barge_in': True, 'tts_snapshot': {'generation': session.tts_generation,
                                                           'text': session.tts_text,
                                                           'phrases': list(session.tts_phrases)},
                        'cancelled': False, 'classification': classification,
                    }
                    self._apply_interruption(session, utterance, classification, final=True)
            if session.task:
                session.task.overhear(clean)
            self._emit(session, 'native.user_transcript', {
                'text': clean, 'classification': classification.get('type') if classification else None,
                'executed': False})
        if classification and classification['type'] in ('EMERGENCY_STOP', 'CANCEL_SESSION', 'CANCEL_TASK', 'PAUSE') and bridge is not None:
            reason = 'emergency_stop' if classification['type'] == 'EMERGENCY_STOP' else classification['type'].lower()
            try:
                bridge.interrupt(reason=reason)
            except Exception:
                pass

    def _native_budget_exceeded(self, session: LiveSession, reason: str, usage: dict[str, Any]) -> None:
        with self._lock:
            bridge = session.native_bridge
        if bridge is not None:
            try:
                bridge.cancel(reason=reason)
            except Exception:
                pass
        self._native_ended(session, bridge, reason)

    def _native_ended(self, session: LiveSession, bridge: Any, reason: str) -> None:
        fallback = False
        with self._lock:
            if bridge is None or session.native_bridge is not bridge:
                return
            session.native_bridge = None
            session.native_status = {'active': False, 'mode': 'hybrid',
                                     'model': getattr(bridge, 'model', None), 'ended_reason': reason,
                                     'last_error': getattr(bridge, 'last_error', None),
                                     'interaction_id': getattr(bridge, 'interaction_id', None)}
            was_tts = session.tts_active
            session.tts_active = False
            fallback_cfg = (session.profile.get('native_live') or {}).get('fallback') or {}
            engine = session.profile.get('engine') or {}
            if not session.closed and engine.get('fallback_to_hybrid', True) is not False:
                if reason in ('completed', 'cancelled'):
                    fallback = bool(fallback_cfg.get('to_hybrid', True))
                elif reason in ('SESSION_BUDGET_EXCEEDED', 'DAILY_BUDGET_EXCEEDED',
                                'SESSION_DURATION_EXCEEDED', 'METER_UNAVAILABLE'):
                    fallback = bool(fallback_cfg.get('on_budget', True))
                else:
                    fallback = bool(fallback_cfg.get('on_error', True))
            if fallback:
                session.state = 'listening' if session.audio_active and not session.paused else 'idle'
                self._emit(session, 'native.fallback', {
                    'reason': reason, 'to': 'hybrid', 'model': getattr(bridge, 'model', None),
                    'last_error': getattr(bridge, 'last_error', None),
                    'tts_was_active': was_tts, 'single_authority_preserved': True})
                if session.audio_active and not session.paused:
                    self._emit(session, 'listening_resumed', {'reason': 'native_fallback_hybrid'})
            self._persist_session(session)
        # Once detached, stop_session no longer owns this transport. Dispose it
        # here on completion, cancellation, errors and budget fallback alike.
        # Socket shutdown must stay outside the service lock (callbacks reenter).
        try:
            bridge.close(reason=reason)
        except Exception:
            pass

    def _native_tool_call(self, session: LiveSession, name: str, arguments: dict[str, Any],
                          call_id: str) -> dict[str, Any]:
        if session.closed:
            return {'ok': False, 'error': 'SESSION_CLOSED'}
        with self._lock:
            if session.manual_mode:
                return {'ok': False, 'error': 'MANUAL_CONTROL_ACTIVE', 'manual_mode': True}
            session.native_tool_calls[call_id] = {'name': name, 'state': 'running', 'at': self.wall_clock()}
        arguments = arguments if isinstance(arguments, dict) else {}
        result: dict[str, Any]
        try:
            if name == 'axx_control':
                tool = str(arguments.get('tool') or 'order')
                inner = arguments.get('arguments')
                allowed = {'order', 'open_app', 'close_app', 'scroll', 'focus_window', 'hotkey', 'click_point', 'point'}
                checked = proto.validate_tool_call(tool, inner) if tool in allowed else {'valid': False}
                if not checked['valid'] and tool != 'hotkey' and isinstance(arguments.get('text'), str):
                    tool, inner = 'order', {'text': arguments['text']}
                    checked = proto.validate_tool_call(tool, inner)
                if not checked['valid'] or not isinstance(inner, dict) or len(json.dumps(inner, ensure_ascii=False)) > 8000:
                    result = {'ok': False, 'error': 'TOOL_NOT_ALLOWED_OR_INVALID_ARGUMENTS',
                              # Field names only, never what they hold.
                              'detail': ', '.join([*(checked.get('errors') or []), 'received:' + '/'.join(sorted(map(str, arguments)))])[:160]}
                elif tool == 'hotkey' and not proto.model_may_press(inner['keys']):
                    result = {'ok': False, 'error': 'Esa tecla la tiene que pulsar el usuario.'}
                else:
                    with self._lock, self._native_action_lock:
                        if tool == 'order':
                            executed = self._execute_order_tool(session, call_id, checked['normalized']['text'])
                        else:
                            executed = self._execute_tool_call(session, {
                                'call_id': call_id, 'tool': tool, 'arguments': checked['normalized'], 'risk': 'native_live'})
                    receipt = executed.get('receipt') if isinstance(executed.get('receipt'), dict) else None
                    result = {
                        'ok': bool(executed.get('ok')) and bool(executed.get('verified') or executed.get('delivered')),
                        'tool': tool, 'verified': bool(executed.get('verified')),
                        **({'delivered': True} if executed.get('delivered') else {}),
                        **({'steps': executed['steps']} if executed.get('steps') else {}),
                        'state': executed.get('state'), 'route': 'R0', 'engine': 'reflex',
                        'inference': False,
                        'receipt': self._sanitize_receipt(receipt) if receipt else None,
                    }
                    if not result['ok']:
                        detail = executed.get('result') if isinstance(executed.get('result'), dict) else {}
                        result['error'] = str(detail.get('error') or detail.get('reason') or executed.get('reason')
                                              or executed.get('error') or 'ACTION_NOT_VERIFIED')[:240]
            elif name == 'axx_reason':
                text = arguments.get('text')
                if not isinstance(text, str) or not 1 <= len(text.strip()) <= 4000:
                    result = {'ok': False, 'error': 'INVALID_REASON_TEXT'}
                else:
                    text = text.strip()
                    analysis = proto.classify_speech(text)
                    preview = self._resolve_reflex_timed(text, session.context)
                    semantic = (preview.get('primary') if isinstance(preview, dict) and preview.get('kind') == 'composite'
                                else preview)
                    if (analysis.get('executable') and isinstance(semantic, dict) and semantic.get('kind') == 'reflex'
                            and not semantic.get('weak')):
                        # REFLEX retains priority and is executed only through axx_control -> CommandService.
                        result = {'ok': False, 'error': 'REFLEX_PRIORITY_USE_AXX_CONTROL',
                                  'route': 'R0', 'inference': False,
                                  'instruction': 'Usa axx_control para ejecutar esta orden determinista.'}
                    else:
                        task_arg = str(arguments.get('task') or 'fast_task')
                        task_map = {'complex_reasoning': 'reasoning', 'plan': 'plan', 'analysis': 'analysis',
                                    'code': 'code', 'fast_task': 'chat', 'vision': 'vision'}
                        systemone_decision = None
                        if self._ensure_systemone() is not None:
                            systemone_decision = self._systemone_advisory(
                                session, 'quick_decision', text,
                                state={'active_tts': session.tts_active, 'engine': 'native'})
                        decision = unified_policy.UnifiedIntelligencePolicy.from_profile(session.profile).decide_reasoning(
                            text, task=task_map.get(task_arg), systemone=systemone_decision,
                            needs_vision=(task_arg == 'vision'))
                        if decision.get('route') == 'REVIEW':
                            result = {'ok': True, 'route': 'REVIEW', 'inference': False,
                                      'review': True, 'engine': 'systemone',
                                      'text': 'Necesito una aclaración breve antes de responder o actuar.'}
                        elif self.reasoner is None:
                            result = {'ok': False, 'error': 'REASONER_UNAVAILABLE',
                                      'route': decision.get('route'), 'model': decision.get('model')}
                        else:
                            decision['ollama_access'] = self._live_cloud_access(session.profile)
                            pinned = unified_policy.manual_cloud_name(session.profile, decision['route'])
                            if pinned:
                                decision['provider_name'] = pinned
                            reason_result = self.reasoner(text, decision, {
                                'live_session_id': session.live_session_id,
                                'conversation_id': session.conversation_id,
                                'intent_revision': session.intent_revision, 'engine': 'native',
                                'active_window': (session.context.get('current_window') or {}).get('app_key')
                                if isinstance(session.context.get('current_window'), dict) else None})
                            if not isinstance(reason_result, dict) or not reason_result.get('ok'):
                                err = reason_result.get('error') if isinstance(reason_result, dict) else 'REASONER_FAILED'
                                result = {'ok': False, 'error': str(err or 'REASONER_FAILED')[:160],
                                          'route': decision.get('route'), 'model': decision.get('model')}
                            else:
                                tokens_in = int(reason_result.get('tokens_in') or 0)
                                tokens_out = int(reason_result.get('tokens_out') or 0)
                                try:
                                    self.record_inference(
                                        session.live_session_id, route=decision['route'],
                                        model=str(reason_result.get('model') or decision['model']),
                                        tokens_in=max(0, min(tokens_in, 10_000_000)),
                                        tokens_out=max(0, min(tokens_out, 10_000_000)),
                                        estimated_cost_usd=0.0, inference_called=True)
                                except Exception:
                                    pass
                                result = {'ok': True, 'engine': 'ollama_cloud', 'route': decision['route'],
                                          'model': reason_result.get('model') or decision['model'],
                                          'text': str(reason_result.get('text') or '')[:6000],
                                          'tokens_in': tokens_in, 'tokens_out': tokens_out,
                                          'single_model_call': True,
                                          'models_called': [reason_result.get('model') or decision['model']]}
            elif name == 'axx_ground':
                selector = arguments.get('selector')
                if not isinstance(selector, str) or not 1 <= len(selector.strip()) <= 200:
                    result = {'ok': False, 'error': 'INVALID_SELECTOR'}
                else:
                    grounded = self.ground(session.live_session_id, selector=selector.strip())
                    result = {'ok': True, 'grounded': grounded.get('status') == 'FOUND',
                              'status': grounded.get('status'), 'source': grounded.get('source'),
                              'point': grounded.get('point'), 'confidence': grounded.get('confidence'),
                              'label': grounded.get('label'), 'target_window': grounded.get('target_window'),
                              'ax_rejected': grounded.get('ax_rejected')}
            else:
                result = {'ok': False, 'error': 'TOOL_NOT_ALLOWED'}
        except Exception as exc:
            result = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:160]}
        with self._lock:
            if call_id in session.native_tool_calls:
                session.native_tool_calls[call_id].update(
                    {'state': 'completed' if result.get('ok') else 'failed',
                     'verified': result.get('verified'), 'route': result.get('route'),
                     'finished_at': self.wall_clock()})
            if not session.closed:
                self._emit(session, 'native.tool_executed', {
                    'call_id': call_id, 'tool': name, 'ok': bool(result.get('ok')),
                    'verified': result.get('verified'), 'route': result.get('route'),
                    'engine': result.get('engine'), 'model': result.get('model'),
                    'error': result.get('error'), **({'detail': result['detail']} if result.get('detail') else {})})
        return result

    def sweep_native_live(self, now: float | None = None) -> list[dict[str, Any]]:
        """Keepalive Duplex streams and enforce idle/session limits without extra threads."""
        moment = self.clock() if now is None else float(now)
        results: list[dict[str, Any]] = []
        with self._lock:
            sessions = [s for s in self._sessions.values() if not s.closed and s.native_bridge is not None]
        for session in sessions:
            bridge = session.native_bridge
            if bridge is None:
                continue
            budget = (session.profile.get('native_live') or {}).get('budget') or {}
            # Provider usage may arrive only after a turn completes. Bound the
            # connection itself, including silent/free-tier sessions, beforehand.
            started = getattr(bridge, 'started_at', None)
            duration_limit = float(budget.get('max_session_minutes') or 10) * 60
            idle_limit = float(budget.get('idle_timeout_seconds') or 60)
            last_input = getattr(bridge, 'last_user_audio_at', None)
            if last_input is None:
                last_input = started
            reason = None
            if started is not None and moment - started >= duration_limit:
                reason = 'SESSION_DURATION_EXCEEDED'
            elif (idle_limit > 0 and last_input is not None and moment - last_input >= idle_limit
                  and not getattr(bridge, 'output_active', False)):
                reason = 'idle_timeout'
            if reason is not None:
                try:
                    bridge.close(reason=reason)
                except Exception:
                    pass
                self._native_ended(session, bridge, reason)
                results.append({'live_session_id': session.live_session_id, 'closed': reason})
                continue
            if (not session.manual_mode and getattr(bridge, 'model', None) == 'gemini-live-duplex-1'
                    and getattr(bridge, 'state', None) == 'connected'):
                try:
                    tick = bridge.keepalive_tick(moment)
                    if tick.get('sent'):
                        results.append({'live_session_id': session.live_session_id, 'keepalive': True})
                except Exception:
                    pass
        return results

    # ------------------------------------------------------------------
    # ONE TOUCH LIVE: readiness, guided setup, mode switch, safe repair
    # ------------------------------------------------------------------
    def _speech_status(self) -> dict[str, Any]:
        speech = None
        if self.speech_getter is not None:
            try:
                speech = self.speech_getter()
            except Exception:
                speech = None
        result: dict[str, Any] = {'service_available': speech is not None,
                                  'moss': {'available': None, 'state': 'UNKNOWN'},
                                  'piper': {'available': None, 'state': 'UNKNOWN'}}
        for name in ('moss', 'piper'):
            component = getattr(speech, name, None) if speech is not None else None
            if component is None or not hasattr(component, 'status'):
                continue
            try:
                status = component.status()
                if isinstance(status, dict):
                    available = bool(status.get('available') is not False
                                     and (status.get('available') is True or status.get('ready') is True
                                          or status.get('installed') is True))
                    ready_flag = bool(status.get('ready') is True and not status.get('preparing_voice'))
                    has_prepared_list = 'prepared_voices' in status
                    result[name] = {'available': available,
                                    'ready': ready_flag,
                                    'worker_alive': bool(status.get('worker_alive') is True),
                                    'preparing_voice': status.get('preparing_voice'),
                                    'prepared_voices': list(status.get('prepared_voices') or [])[:8],
                                    'tracks_prepared_voices': has_prepared_list,
                                    'state': str(status.get('state') or ('READY' if ready_flag else ('WARMING' if status.get('preparing_voice') else ('AVAILABLE' if available else 'UNKNOWN'))))[:60],
                                    'detail': str(status.get('detail') or status.get('message') or '')[:160] or None}
            except Exception:
                result[name] = {'available': None, 'state': 'UNKNOWN'}
        return result

    def _selected_piper_voice(self, profile: dict[str, Any] | None = None) -> str | None:
        speech = None
        if self.speech_getter is not None:
            try:
                speech = self.speech_getter()
            except Exception:
                speech = None
        piper = getattr(speech, 'piper', None) if speech is not None else None
        if piper is None or not getattr(piper, 'available', False):
            return None
        try:
            voices = [v.get('name') for v in (piper.voices() or []) if isinstance(v, dict) and v.get('name')]
        except Exception:
            voices = []
        if not voices:
            return None
        prof = profile if isinstance(profile, dict) else self._effective_profile()
        tts_cfg = prof.get('tts') if isinstance(prof.get('tts'), dict) else {}
        preferred = str(tts_cfg.get('piper_voice') or '').strip()
        if preferred and preferred in voices:
            return preferred
        return next((v for v in ('piper:axx-morcito-es', 'piper:es_MX-ald-medium', 'piper:es_ES-carlfm-x_low') if v in voices), voices[0])

    def _tts_warm_for_profile(self, profile: dict[str, Any], speech: dict[str, Any]) -> tuple[bool, str | None]:
        pref_voice = str((profile.get('tts') or {}).get('voice') or 'piper').lower()
        selected = self._selected_piper_voice(profile) if pref_voice in ('piper', 'auto') else None
        piper_info = speech.get('piper') or {}
        piper_ready = bool(piper_info.get('ready') is True and not piper_info.get('preparing_voice'))
        if piper_ready and selected and piper_info.get('tracks_prepared_voices'):
            piper_ready = selected in (piper_info.get('prepared_voices') or [])
        moss_info = speech.get('moss') or {}
        moss_ready = bool(moss_info.get('ready') is True or moss_info.get('state') == 'READY')
        if pref_voice == 'piper':
            return piper_ready, selected
        if pref_voice == 'moss':
            return moss_ready, None
        return bool(piper_ready or moss_ready), selected

    def _session_readiness(self, session: LiveSession) -> tuple[dict[str, bool], dict[str, Any]]:
        asr_info: dict[str, Any] = {}
        if self.transcription is not None and hasattr(self.transcription, 'status'):
            try:
                raw_asr = self.transcription.status()
                if isinstance(raw_asr, dict):
                    asr_info = raw_asr
            except Exception:
                asr_info = {}
        speech_info = self._speech_status()
        pref_voice = str((session.profile.get('tts') or {}).get('voice') or 'piper').lower()
        asr_warm = bool(asr_info.get('worker_active') is True)
        tts_warm, selected_voice = self._tts_warm_for_profile(session.profile, speech_info)
        transport_ready = bool(session.socket_attached)
        mic_device = str((session.client_info or {}).get('device_label') or '').strip()
        # MIC_READY requires effective captured PCM audio frames, not merely a device label.
        mic_ready = bool(session.audio_active and session.audio_capture_frames > 0)
        session_ready = not session.closed
        live_ready = bool(session_ready and asr_warm and tts_warm and transport_ready and mic_ready)
        readiness_states = {
            'SESSION_READY': session_ready,
            'ASR_READY': asr_warm,
            'TTS_READY': tts_warm,
            'TRANSPORT_READY': transport_ready,
            'MIC_READY': mic_ready,
            'LIVE_READY': live_ready,
        }
        component_readiness = {
            'session_ready': session_ready, 'asr_warm': asr_warm, 'tts_warm': tts_warm,
            'mic_ready': mic_ready, 'mic_device_detected': bool(mic_device),
            'audio_frames': session.audio_frames, 'transport_ready': transport_ready,
            'asr_model': session.asr_model, 'asr_engine': asr_info.get('engine'),
            'tts_preferred': pref_voice, 'selected_tts_voice': selected_voice,
            'all_warm': bool(asr_warm and tts_warm), 'live_ready': live_ready,
        }
        return readiness_states, component_readiness

    def _emit_readiness(self, session: LiveSession, reason: str, *, force: bool = False) -> None:
        if session.closed:
            return
        readiness_states, component_readiness = self._session_readiness(session)
        key = (
            tuple(sorted(readiness_states.items())),
            component_readiness.get('selected_tts_voice'),
            component_readiness.get('asr_engine'),
            bool(component_readiness.get('mic_device_detected')),
        )
        if not force and session._last_readiness_key == key:
            return
        session._last_readiness_key = key
        self._emit(session, 'readiness.updated', {
            'reason': reason,
            'readiness_states': readiness_states,
            'component_readiness': component_readiness,
            'selected_tts_voice': component_readiness.get('selected_tts_voice'),
        })

    def _broadcast_readiness(self, reason: str) -> None:
        with self._lock:
            sessions = [s for s in self._sessions.values() if not s.closed]
        for session in sessions:
            try:
                with self._lock:
                    if not session.closed:
                        self._emit_readiness(session, reason)
            except Exception:
                pass

    def _monitor_info(self) -> dict[str, Any]:
        try:
            from backend.magic_pen import monitors as pen_monitors
            rows = pen_monitors()
            if not isinstance(rows, list):
                return {'state': 'UNKNOWN', 'count': None, 'monitors': []}
            clean = []
            for row in rows[:8]:
                if isinstance(row, dict):
                    clean.append({k: row.get(k) for k in ('name', 'width', 'height', 'dpi', 'scale',
                                                          'primary', 'x', 'y') if k in row})
            return {'state': 'AVAILABLE', 'count': len(rows), 'monitors': clean}
        except Exception as exc:
            return {'state': 'UNKNOWN', 'count': None, 'monitors': [], 'error': type(exc).__name__}

    def _policy_profiles_status(self) -> dict[str, Any]:
        broker = self._broker()
        if broker is None or not hasattr(broker, 'public_profiles'):
            return {'broker_available': False, 'profiles': [], 'active_profile': None, 'personal': None}
        try:
            payload = broker.public_profiles()
        except Exception:
            return {'broker_available': True, 'profiles': [], 'active_profile': None, 'personal': None,
                    'error': 'BROKER_STATUS_UNAVAILABLE'}
        profiles = payload.get('profiles') if isinstance(payload, dict) and isinstance(payload.get('profiles'), list) else []
        personal = next((p for p in profiles if isinstance(p, dict) and p.get('profile_id') == 'personal'), None)
        clean_profiles = [{k: p.get(k) for k in ('profile_id', 'name', 'preset', 'initiative', 'status', 'revision')}
                          for p in profiles[:16] if isinstance(p, dict)]
        active = payload.get('active_profile') if isinstance(payload, dict) else None
        return {'broker_available': True, 'profiles': clean_profiles,
                'active_profile': ({k: active.get(k) for k in ('profile_id', 'name', 'preset', 'initiative', 'status')}
                                   if isinstance(active, dict) else None),
                'personal': ({k: personal.get(k) for k in ('profile_id', 'name', 'preset', 'initiative', 'status', 'revision')}
                             if isinstance(personal, dict) else None)}

    def live_readiness(self, conversation_id: str | None = None, *,
                       client_info: dict[str, Any] | None = None) -> dict[str, Any]:
        """Real, non-mutating readiness across existing AXX authorities."""
        profile = self._effective_profile()
        access = self._live_cloud_access(profile)
        config = None
        if self.config_getter is not None:
            try:
                config = self.config_getter()
            except Exception:
                config = None
        providers = []
        for entry in [p for p in ((config or {}).get('providers') or []) if isinstance(p, dict)][:32]:
            vault_state = vault_entry_status(self.config_path, entry)
            base_url = str(entry.get('base_url') or '')
            local = entry.get('kind') == 'ollama' or base_url.startswith(('http://127.0.0.1', 'http://localhost'))
            auth_ok = bool(local or entry.get('auth_optional') is True
                           or vault_state == 'STORED_PROTECTED')
            auth_ok = auth_ok and access.get(entry.get('name')) != 'REJECTED'
            ready = bool(entry.get('enabled') is True and not entry.get('candidate_only')
                         and not entry.get('native_only') and entry.get('model') and auth_ok)
            providers.append({
                'name': str(entry.get('name') or '')[:80], 'kind': str(entry.get('kind') or '')[:40],
                'model': str(entry.get('model') or '')[:120], 'enabled': entry.get('enabled') is True,
                'capabilities': list(entry.get('capabilities') or [])[:12],
                'tasks': list(entry.get('tasks') or [])[:16],
                'vault_state': vault_state, 'local': local, 'ready': ready,
            })
        ollama_ready = any(p['ready'] and p['kind'] == 'ollama_cloud' for p in providers)
        any_provider_ready = any(p['ready'] for p in providers)
        matrix = self.provider_matrix(probe=False)
        engine = self.engine_status()
        asr_status: dict[str, Any] = {}
        asr_status_failed = False
        transcription = getattr(self, 'transcription', None)
        if transcription is not None and hasattr(transcription, 'status'):
            try:
                raw = transcription.status()
                if isinstance(raw, dict):
                    asr_status = {k: raw.get(k) for k in ('state', 'engine', 'available', 'worker_active', 'installed',
                                                          'model', 'mode', 'native_streaming') if k in raw}
            except Exception:
                asr_status = {}
                asr_status_failed = True
        asr_available = bool(transcription is not None and not asr_status_failed
                             and asr_status.get('available') is not False)
        asr_warm = bool(asr_status.get('worker_active') is True)
        speech = self._speech_status()
        m_avail = speech['moss'].get('available')
        p_avail = speech['piper'].get('available')
        voice_ready = bool(m_avail is True or p_avail is True)
        pref_voice = str((profile.get('tts') or {}).get('voice') or 'piper').lower()
        tts_warm, selected_tts_voice = self._tts_warm_for_profile(profile, speech)
        systemone = self.systemone_status()
        laya_enabled = systemone.get('enabled') is True
        laya_ready = bool(laya_enabled and systemone.get('configured') is True)
        gemini = engine.get('native_live') or {}
        admission = gemini.get('admission') if isinstance(gemini.get('admission'), dict) else {}
        vault_state = gemini.get('vault_state') or 'UNAVAILABLE'
        permissions = self._policy_profiles_status()
        if conversation_id:
            broker_status = self._broker_status(conversation_id)
            if broker_status:
                permissions['conversation'] = {
                    k: broker_status.get(k) for k in ('active', 'level', 'mode', 'paused', 'expires_in',
                                                      'profile_id', 'profile_name') if k in broker_status}
        capture_available = False
        try:
            from backend.actions import native_capture  # noqa: F401
            capture_available = True
        except Exception:
            capture_available = False
        monitors = self._monitor_info()
        runtime = self.runtime_getter() if self.runtime_getter else None
        governor = getattr(runtime, 'governor', None) if runtime is not None else None
        hardware = one_touch.hardware_snapshot(governor)
        client = dict(client_info) if isinstance(client_info, dict) else {}
        if not client and conversation_id:
            with self._lock:
                candidates = [s for s in self._sessions.values()
                              if s.conversation_id == conversation_id and s.client_info]
            if candidates:
                client = dict(candidates[-1].client_info)
        mic_reported = bool(client)
        device_label = client.get('device_label')
        device_label = device_label.strip() if isinstance(device_label, str) else ''
        # AEC capability is not proof that a microphone track is active. The
        # silent_no_microphone client path reports aec_available=False too.
        # Only a real nonempty track label establishes microphone readiness.
        mic_ready = bool(device_label)
        aec_value = client.get('aec_available')
        aec = aec_value if type(aec_value) is bool else None
        setup = profile.get('setup') if isinstance(profile.get('setup'), dict) else one_touch.default_setup()
        setup_completed = one_touch.setup_completed(setup)
        personal = permissions.get('personal') if isinstance(permissions.get('personal'), dict) else None
        personal_status = (personal or {}).get('status') or 'PENDING_OWNER_ACCEPTANCE'
        budget = self.budget(None)
        native_budget = (profile.get('native_live') or {}).get('budget') or {}
        native_requested = engine.get('effective_mode') in ('native', 'duplex_experimental')
        components = [
            {'id': 'microphone', 'label': 'Micrófono',
             'status': 'READY' if mic_ready else ('NEEDS_ACTION' if mic_reported else 'CLIENT_CHECK_REQUIRED'),
             'detail': device_label[:120] if mic_ready else
                       ('El cliente no confirmó un micrófono activo.' if mic_reported else 'Se comprueba al pulsar LIVE.'),
             'remediation': None if mic_ready else
                           ('Conecta o permite un micrófono y vuelve a iniciar LIVE.' if mic_reported else
                            'Pulsa LIVE o usa la prueba de voz para confirmar el micrófono.')},
            {'id': 'echo_cancellation', 'label': 'Cancelación de eco',
             'status': 'READY' if mic_ready and aec is True else
                       ('DEGRADED' if mic_ready and aec is False else 'CLIENT_CHECK_REQUIRED'),
             'detail': 'AEC confirmado por el dispositivo.' if mic_ready and aec is True else
                       ('AEC no confirmado; full-duplex se degrada a interrupción manual.'
                        if mic_ready and aec is False else 'Confirma primero un micrófono activo.'),
             'remediation': None if mic_ready and aec is True else
                           ('Usa auriculares o un micrófono con cancelación de eco.' if mic_ready else
                            'Conecta o permite un micrófono antes de comprobar AEC.')},
            {'id': 'ollama_cloud', 'label': 'Ollama Cloud',
             'status': 'READY' if ollama_ready else 'NEEDS_ACTION',
             'detail': 'Conexión operativa principal disponible.' if ollama_ready else 'Sin conexión operativa principal habilitada.',
             'remediation': None if ollama_ready else 'Conecta Ollama Cloud en Ajustes > IA; REFLEX local seguirá disponible.'},
            {'id': 'providers', 'label': 'Proveedores y modelos',
             'status': 'READY' if any_provider_ready else 'NEEDS_ACTION',
             'detail': f"{sum(1 for p in providers if p['ready'])}/{len(providers)} conexiones listas.",
             'remediation': None if any_provider_ready else 'Añade o verifica una conexión en Ajustes > IA.'},
            {'id': 'asr', 'label': 'ASR local',
             'status': 'READY' if (asr_available and (asr_warm or 'worker_active' not in asr_status)) else ('WARMING' if asr_available else 'NEEDS_ACTION'),
             'warm': asr_warm, 'engine': asr_status.get('engine'), 'model': asr_status.get('model'),
             'detail': (f"ASR {asr_status.get('model') or 'local'} ({asr_status.get('engine') or 'local'}): "
                        + ('caliente y listo.' if asr_warm else 'disponible (precalentando worker).' if asr_available else 'no disponible.')),
             'remediation': None if asr_available else 'Instala/prepara el modelo ASR existente desde Ajustes > Voz.'},
            {'id': 'voice', 'label': 'Voces MOSS / Piper',
             'status': 'READY' if (voice_ready and tts_warm) else ('WARMING' if voice_ready else 'NEEDS_ACTION'),
             'warm': tts_warm, 'preferred': pref_voice,
             'detail': f"MOSS: {speech['moss'].get('state')} · Piper: {speech['piper'].get('state')} · preferida={pref_voice} ({'lista' if tts_warm else 'precalentando' if voice_ready else 'no disponible'})",
             'remediation': None if voice_ready else 'Prepara MOSS o Piper en Ajustes > Voces.'},
            {'id': 'laya', 'label': 'Laya System One',
             'status': 'READY' if laya_ready else ('DISABLED' if not laya_enabled else 'UNVERIFIED'),
             'detail': f"Endpoint {systemone.get('endpoint_path', '/v1/systemone')} · {systemone.get('model')}",
             'remediation': None if laya_ready or not laya_enabled else 'Inicia laya-serve local o desactiva Laya; AXX no descarga pesos sin autorización.'},
            {'id': 'gemini_live', 'label': 'Gemini Native Live',
             'status': 'READY' if admission.get('allowed') else ('NEEDS_ACTION' if native_requested else 'DISABLED' if admission.get('reason') in
                       ('HYBRID_DEFAULT', 'NATIVE_DISABLED') else 'NEEDS_ACTION'),
             'detail': f"Credencial Vault: {vault_state} · Créditos GDP: {native_budget.get('gdp_credit_eligibility', 'unverified')} · {admission.get('reason')}",
             'remediation': None if admission.get('allowed') else
                       ('Opcional: elige Native Live y completa Vault/consentimiento/verificación de créditos.' if admission.get('reason') not in ('GDP_CREDITS_UNVERIFIED', 'CREDENTIAL_UNAVAILABLE') else
                        ('Verifica la elegibilidad de los créditos GDP en AI Studio/Cloud Billing y registra la referencia.' if admission.get('reason') == 'GDP_CREDITS_UNVERIFIED' else 'Conecta la API Key de Gemini mediante Vault.')).replace('Vault/consentimiento/verificación de créditos.', 'Vault, consentimiento y verificación de créditos.')},
            {'id': 'screen_capture', 'label': 'Captura de pantalla / monitores',
             'status': ('READY' if capture_available and monitors.get('state') == 'AVAILABLE'
                        and (monitors.get('count') or 0) > 0 else 'UNKNOWN' if capture_available else 'UNAVAILABLE'),
             'detail': f"Monitores: {monitors.get('count') if monitors.get('count') is not None else 'UNKNOWN'} · módulo de captura={'disponible' if capture_available else 'ausente'}; permisos efectivos se verifican al capturar",
             'remediation': None if capture_available else 'Revisa permisos de captura en Windows y Ajustes > Visión.'},
            {'id': 'permissions', 'label': 'Autoridad P0–P6',
             'status': 'READY' if (personal_status == 'ACTIVE' or (permissions.get('conversation') or {}).get('active')) else 'NEEDS_ACTION',
             'detail': f"PERSONAL: {personal_status} · perfil activo: {((permissions.get('active_profile') or {}).get('name') or 'ninguno')}",
             'remediation': None if personal_status == 'ACTIVE' else 'Revisa y acepta AXX LIVE — PERSONAL en Autorizaciones; no se concede automáticamente.'},
            {'id': 'hardware', 'label': 'CPU / RAM / GPU',
             'status': 'READY' if hardware.get('cpu_percent') is not None or hardware.get('hardware_profile') else 'UNKNOWN',
             'detail': f"CPU {hardware.get('cpu_percent')}% · RAM {hardware.get('ram_percent')}% · GPU {hardware.get('gpu', {}).get('state')}",
             'remediation': 'Psutil/hardware no disponible; se usa el perfil de ResourceGovernor.' if hardware.get('cpu_percent') is None else None},
            {'id': 'budget', 'label': 'Presupuesto',
             'status': 'READY' if budget['native_live']['meter']['available'] else 'NEEDS_ACTION',
             'detail': (f"Reserva AX Connect {budget.get('ax_connect_reserve_percent', 30)}% · compra automática desactivada · "
                        + (f"diario Native ${budget['native_live']['meter']['daily']['estimated_cost_usd']:.4f} (estimado)"
                           if budget['native_live']['meter']['available'] else 'medidor Native no disponible; Native bloqueado')),
             'remediation': None if budget['native_live']['meter']['available'] else
                            'Una sesión de Gemini se cortó sin confirmar su gasto. Da ese gasto por hecho para volver a usar Gemini.'},
        ]
        issues = [{'id': c['id'], 'label': c['label'], 'status': c['status'], 'remediation': c['remediation']}
                  for c in components if c['status'] in ('NEEDS_ACTION', 'UNAVAILABLE', 'CLIENT_CHECK_REQUIRED', 'DEGRADED')
                  and (c.get('remediation') or c['status'] != 'CLIENT_CHECK_REQUIRED')]
        warnings = [{'id': c['id'], 'label': c['label'], 'status': c['status'], 'detail': c.get('detail')}
                    for c in components if c['status'] in ('DEGRADED', 'DISABLED', 'UNVERIFIED')]
        conversation_ready = bool(any_provider_ready or admission.get('allowed') or ollama_ready)
        local_ready = bool(asr_available and voice_ready)
        # Native supplies ASR and output audio itself. Its readiness must not
        # depend on optional local engines; Hybrid still needs both local paths.
        selected_engine_ready = not native_requested or bool(admission.get('allowed'))
        overall = 'READY' if selected_engine_ready and conversation_ready and (admission.get('allowed') or local_ready) else 'DEGRADED'
        transport_ready = False
        active_session_exists = False
        mic_captured = False
        captured_frames = 0
        if conversation_id:
            with self._lock:
                active_for_conv = [s for s in self._sessions.values()
                                   if s.conversation_id == conversation_id and not s.closed]
            active_session_exists = bool(active_for_conv)
            transport_ready = any(s.socket_attached for s in active_for_conv)
            mic_captured = any(s.audio_active and s.audio_capture_frames > 0 for s in active_for_conv)
            captured_frames = max((s.audio_capture_frames for s in active_for_conv), default=0)
        # MIC_READY requires effective audio capture (active stream with >= 1 received PCM frame),
        # never merely a reported device_label.
        readiness_states = {
            'SESSION_READY': active_session_exists or bool(conversation_ready),
            'ASR_READY': asr_warm,
            'TTS_READY': tts_warm,
            'TRANSPORT_READY': transport_ready,
            'MIC_READY': mic_captured,
            'LIVE_READY': bool((active_session_exists or conversation_ready) and asr_warm and tts_warm and transport_ready and mic_captured),
        }
        return {
            'schema_version': 1, 'generated_at': self.wall_clock(),
            'conversation_id': conversation_id, 'overall': overall,
            'can_start': True, 'conversation_ready': conversation_ready,
            'local_ready': local_ready, 'setup_completed': setup_completed,
            'readiness_states': readiness_states,
            'component_readiness': {
                'session_ready': readiness_states['SESSION_READY'],
                'mic_ready': mic_captured,
                'mic_device_detected': mic_ready,
                'audio_frames': captured_frames,
                'transport_ready': transport_ready,
                'asr_available': asr_available,
                'asr_warm': asr_warm,
                'asr_engine': asr_status.get('engine'),
                'asr_model': asr_status.get('model'),
                'tts_available': voice_ready,
                'tts_warm': tts_warm,
                'tts_preferred': pref_voice,
                'selected_tts_voice': selected_tts_voice,
                'all_warm': bool(asr_warm and tts_warm),
                'live_ready': readiness_states['LIVE_READY'],
            },
            'engine': {'experience_mode': engine.get('experience_mode'), 'effective_mode': engine.get('effective_mode'),
                       'mode': engine.get('mode'), 'label': engine.get('label')},
            'providers': providers, 'model_routes': {k: {kk: v.get(kk) for kk in ('model', 'status', 'candidate', 'inference') if kk in v}
                                                    for k, v in (matrix.get('routes') or {}).items()},
            'asr': asr_status or {'state': 'AVAILABLE' if transcription is not None else 'UNAVAILABLE'},
            'speech': speech, 'systemone': {'enabled': laya_enabled, 'configured': laya_ready,
                                           'model': systemone.get('model'), 'endpoint_path': systemone.get('endpoint_path')},
            'native_live': {'admission': admission, 'vault_state': vault_state,
                            'gdp_credit_eligibility': native_budget.get('gdp_credit_eligibility', 'unverified'),
                            'billing_plan': native_budget.get('billing_plan', 'unverified')},
            'permissions': permissions, 'personal_profile': {'status': personal_status,
                                                             'name': (personal or {}).get('name') or 'AXX LIVE — PERSONAL',
                                                             'preset': 'P6', 'initiative': 'I2'},
            'hardware': hardware, 'monitors': monitors, 'capture_available': capture_available,
            'budget': {'ax_connect_reserve_percent': 30, 'auto_purchase_credits': False,
                       'native_meter': self.native_meter.snapshot()},
            'client': {'reported': mic_reported, 'aec_available': aec,
                       'device_label': device_label[:120] or None},
            'components': components, 'issues': issues, 'warnings': warnings,
        }

    def setup_status(self) -> dict[str, Any]:
        profile = self._effective_profile()
        setup = copy.deepcopy(profile.get('setup') or one_touch.default_setup())
        native = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
        native_privacy = native.get('privacy') if isinstance(native.get('privacy'), dict) else {}
        privacy = setup.setdefault('privacy', {}) if isinstance(setup.get('privacy'), dict) else {}
        setup['privacy'] = privacy
        if 'consent_confirmed' in native_privacy:
            privacy['native_consent_confirmed'] = bool(native_privacy.get('consent_confirmed'))
        if 'send_screen' in native_privacy:
            privacy['screen_share_default'] = bool(native_privacy.get('send_screen'))
        setup['completed'] = one_touch.setup_completed(setup)
        steps = []
        for number, key, label, description in one_touch.SETUP_STEPS:
            steps.append({'step': number, 'id': key, 'label': label, 'description': description,
                          'completed': number in (setup.get('completed_steps') or [])})
        policy = self._policy_profiles_status()
        personal = policy.get('personal') if isinstance(policy.get('personal'), dict) else None
        return {
            'schema_version': 1, 'setup': setup, 'completed': one_touch.setup_completed(setup),
            'steps': steps, 'version': one_touch.SETUP_VERSION,
            'recommended': copy.deepcopy(one_touch.RECOMMENDED_SETUP),
            'profile': {'id': 'personal', 'name': 'AXX LIVE — PERSONAL', 'preset': 'P6', 'initiative': 'I2',
                        'status': (personal or {}).get('status') or 'PENDING_OWNER_ACCEPTANCE',
                        'auto_grant': False, 'owner_acceptance_required': True},
            'authorization': {'broker_available': bool(policy.get('broker_available')),
                              'active_profile': policy.get('active_profile'),
                              'profiles': policy.get('profiles'),
                              'note': 'El asistente nunca activa ni concede permisos por sí solo.'},
            'engine': {'experience_mode': (profile.get('engine') or {}).get('experience_mode', 'automatic'),
                       'effective_mode': one_touch.effective_engine_mode(profile)},
        }

    def save_setup_step(self, step: int, body: dict[str, Any] | None) -> dict[str, Any]:
        with self._lock:
            stored = self.load_profile()
        result = one_touch.apply_setup_step(step, body, stored)
        saved = self.save_profile(result['patch'], reason=f'setup_step_{step}')
        return {'ok': True, 'step': step, 'accepted': result['accepted'], 'warnings': result['warnings'],
                'saved': saved, 'setup_status': self.setup_status()}

    def update_profile(self, patch: dict[str, Any], *, live_session_id: str | None = None,
                       reason: str = 'owner_update') -> dict[str, Any]:
        """Persist a profile patch and optionally apply it to the same live session."""
        if not isinstance(patch, dict):
            raise ValueError('Perfil LIVE inválido.')
        patch = copy.deepcopy(patch)
        setup_patch = patch.get('setup') if isinstance(patch.get('setup'), dict) else {}
        presence_patch = patch.get('presence') if isinstance(patch.get('presence'), dict) else {}
        if setup_patch.get('initiative') in ('I0', 'I1', 'I2', 'I3', 'I4') and 'initiative_level' not in presence_patch:
            patch['presence'] = {**presence_patch, 'initiative_level': setup_patch['initiative']}
        native_patch = patch.get('native_live') if isinstance(patch.get('native_live'), dict) else {}
        budget_patch = native_patch.get('budget') if isinstance(native_patch.get('budget'), dict) else {}
        if 'paid_usage_authorized' in budget_patch and 'owner_usage_authorized' not in budget_patch:
            patch['native_live'] = {**native_patch, 'budget': {**budget_patch,
                'owner_usage_authorized': bool(budget_patch.get('paid_usage_authorized'))}}
        if live_session_id:
            with self._lock:
                session = self._sessions.get(live_session_id)
                if session is None or session.closed:
                    raise ValueError('Sesión LIVE inexistente o cerrada.')
                merged = _deep_merge(session.profile, patch)
                merged['schema_version'] = PROFILE_SCHEMA
                merged['id'] = PROFILE_ID
                merged['name'] = PROFILE_NAME
                _validate_profile(merged)
                old_effective = one_touch.effective_engine_mode(session.profile)
                old_model = (session.profile.get('native_live') or {}).get('model')
                was_active = self._native_active(session)
                audio_active = bool(session.audio_active) and not session.closed
        saved = self.save_profile(patch, reason=reason)
        if not live_session_id:
            return saved
        stopped = False
        started = None
        with self._lock:
            session = self._sessions.get(live_session_id)
            if session is None or session.closed:
                return {**saved, 'session_applied': {'applied': False, 'reason': 'session_closed'}}
            updated = _deep_merge(self._effective_profile(), patch)
            updated['schema_version'] = PROFILE_SCHEMA
            updated['id'] = PROFILE_ID
            updated['name'] = PROFILE_NAME
            _validate_profile(updated)
            old_capture = session.profile.get('native_live') or {}
            new_capture = updated.get('native_live') or {}
            if any(old_capture.get(key) != new_capture.get(key)
                   for key in ('privacy', 'vision', 'vault_connection', 'model')):
                session.screen_share_epoch += 1
                session.perception_cancelled.set()
                session.perception_cancelled = threading.Event()
                privacy = new_capture.get('privacy') or {}
                if privacy.get('consent_confirmed') is not True or privacy.get('send_screen') is not True:
                    session.screen_shared = False
                if session.native_bridge is not None:
                    session.native_bridge.revoke_video()
            session.profile = updated
            new_effective = one_touch.effective_engine_mode(session.profile)
            new_model = (session.profile.get('native_live') or {}).get('model')
            native_now = self._native_active(session)
        if was_active and (new_effective == 'hybrid' or new_model != old_model or not native_now):
            stop_native_session = True
        else:
            stop_native_session = False
        if stop_native_session:
            self.stop_native_session(live_session_id, 'mode_changed')
            stopped = True
        if new_effective != 'hybrid' and audio_active:
            started = self.start_native_session(live_session_id)
        elif audio_active:
            # Leaving Gemini mid-session: the first local phrase must not wait for a cold recognizer.
            threading.Thread(target=self._warm_asr, name='axx-live-asr-warm', daemon=True).start()
        applied = {'applied': True, 'live_session_id': live_session_id,
                   'previous_effective_mode': old_effective, 'effective_mode': new_effective,
                   'native_stopped': stopped,
                   'native_started': bool(isinstance(started, dict) and started.get('started')),
                   'native_reason': (started or {}).get('reason') if isinstance(started, dict) else None,
                   'history_preserved': True, 'authority_preserved': True}
        with self._lock:
            session = self._sessions.get(live_session_id)
            if session is not None and not session.closed:
                self._emit(session, 'engine.mode_changed', {
                    'experience_mode': (session.profile.get('engine') or {}).get('experience_mode', 'automatic'),
                    'effective_mode': new_effective, 'native_stopped': stopped,
                    'native_started': applied['native_started'], 'native_reason': applied['native_reason'],
                    'history_preserved': True})
        return {**saved, 'session_applied': applied}

    def set_engine_mode(self, live_session_id: str | None, mode: str, *, duplex: bool = False,
                        experimental_ack: bool = False, auto_native_opt_in: bool | None = None) -> dict[str, Any]:
        if mode not in ('automatic', 'hybrid', 'native', 'duplex_experimental'):
            raise ValueError('Modo inválido: usa automatic, hybrid o native.')
        profile = self.load_profile()
        native = profile.get('native_live') or {}
        engine_patch: dict[str, Any] = {}
        native_patch: dict[str, Any] = {}
        if mode in ('automatic', 'hybrid'):
            experience = mode
            engine_patch.update(experience_mode=experience, mode='hybrid', duplex_experimental=False,
                                label='Automático' if experience == 'automatic' else 'Hybrid')
            if auto_native_opt_in is not None:
                if type(auto_native_opt_in) is not bool:
                    raise ValueError('auto_native_opt_in debe ser booleano.')
                engine_patch['auto_native_opt_in'] = auto_native_opt_in
        else:
            want_duplex = bool(duplex) or mode == 'duplex_experimental'
            if want_duplex:
                if native.get('duplex_experimental_ack') is not True and experimental_ack is not True:
                    raise ValueError('Duplex experimental requiere confirmación explícita (experimental_ack=true).')
                engine_patch.update(experience_mode='native', mode='duplex_experimental',
                                    duplex_experimental=True, label='Native Live · Duplex experimental')
                native_patch.update(model='gemini-live-duplex-1', duplex_experimental_ack=True)
                if native.get('thinking_level') == 'minimal':
                    native_patch['thinking_level'] = 'medium'
            else:
                engine_patch.update(experience_mode='native', mode='native',
                                    duplex_experimental=False, label='Native Live')
                if native.get('model') != 'gemini-live-1':
                    native_patch['model'] = 'gemini-live-1'
                # Live 1 responde directamente; el nivel mínimo evita latencia
                # de razonamiento innecesaria en la interfaz audiovisual.
                if native.get('thinking_level') != 'minimal':
                    native_patch['thinking_level'] = 'minimal'
            if auto_native_opt_in is not None:
                if type(auto_native_opt_in) is not bool:
                    raise ValueError('auto_native_opt_in debe ser booleano.')
                engine_patch['auto_native_opt_in'] = auto_native_opt_in
        patch: dict[str, Any] = {'engine': engine_patch}
        if native_patch:
            patch['native_live'] = native_patch
        return self.update_profile(patch, live_session_id=live_session_id, reason='engine_mode_change')

    def repair_live(self, conversation_id: str | None = None, *,
                    live_session_id: str | None = None) -> dict[str, Any]:
        """Check and perform only reversible local repairs; never grant or purchase."""
        actions: list[dict[str, Any]] = []
        try:
            self.load_profile()
            actions.append({'check': 'profile', 'result': 'ok', 'detail': 'Perfil LIVE válido.'})
        except Exception as exc:
            try:
                restored = self.restore_profile()
                actions.append({'check': 'profile', 'result': 'repaired',
                                'detail': 'Perfil restaurado desde respaldo compatible.',
                                'restored_from': restored.get('restored_from')})
            except Exception:
                actions.append({'check': 'profile', 'result': 'blocked',
                                'detail': 'No hay un perfil válido que restaurar; revisa respaldos.'})
        if self.transcription is not None and hasattr(self.transcription, 'warm'):
            try:
                warmed = self._warm_asr()
                actions.append({'check': 'asr_worker', 'result': 'repaired' if warmed else 'ok',
                                'detail': 'Worker ASR precalentado.' if warmed else 'Worker ASR ya activo.'})
            except Exception as exc:
                actions.append({'check': 'asr_worker', 'result': 'blocked',
                                'detail': type(exc).__name__ + ': ' + str(exc)[:120]})
        if live_session_id:
            with self._lock:
                session = self._sessions.get(live_session_id)
                if session is not None and not session.closed:
                    effective = one_touch.effective_engine_mode(session.profile)
                    audio_active = bool(session.audio_active)
                    native_active = self._native_active(session)
                else:
                    effective = 'hybrid'
                    audio_active = False
                    native_active = False
            if effective == 'hybrid' and native_active:
                self.stop_native_session(live_session_id, 'diagnostic_cleanup')
                actions.append({'check': 'native_session', 'result': 'repaired',
                                'detail': 'Sesión Native incompatible cerrada; Hybrid continúa en la misma sesión.'})
            elif effective != 'hybrid' and audio_active and not native_active:
                started = self.start_native_session(live_session_id)
                actions.append({'check': 'native_session',
                                'result': 'repaired' if started.get('started') else 'blocked',
                                'detail': ('Native Live reconectado en la misma sesión.' if started.get('started')
                                           else f"No se inició Native Live: {started.get('reason')}")})
            else:
                actions.append({'check': 'native_session', 'result': 'not_needed',
                                'detail': 'No hay una sesión Native pendiente que reconectar.'})
        else:
            actions.append({'check': 'native_session', 'result': 'not_needed',
                            'detail': 'Sin sesión activa especificada.'})
        with self._lock:
            active_sessions = [sid for sid, s in self._sessions.items() if not s.closed]
            any_audio = any(self._sessions[sid].audio_active for sid in active_sessions)
        if not any_audio:
            try:
                released = self.release_asr_if_idle()
                if released.get('released'):
                    actions.append({'check': 'asr_resources', 'result': 'repaired',
                                    'detail': 'Worker ASR inactivo liberado.'})
                else:
                    actions.append({'check': 'asr_resources', 'result': 'not_needed',
                                    'detail': str(released.get('reason') or 'sin cambios')[:120]})
            except Exception as exc:
                actions.append({'check': 'asr_resources', 'result': 'blocked',
                                'detail': type(exc).__name__})
        readiness = self.live_readiness(conversation_id)
        for issue in readiness.get('issues') or []:
            if issue['id'] in ('ollama_cloud', 'providers', 'asr', 'voice', 'permissions', 'gemini_live'):
                actions.append({'check': issue['id'], 'result': 'action_required',
                                'detail': issue.get('remediation') or 'Requiere revisión del propietario.'})
        summary = {'repaired': sum(1 for a in actions if a['result'] == 'repaired'),
                   'ok': sum(1 for a in actions if a['result'] == 'ok'),
                   'action_required': sum(1 for a in actions if a['result'] == 'action_required'),
                   'blocked': sum(1 for a in actions if a['result'] == 'blocked'),
                   'not_needed': sum(1 for a in actions if a['result'] == 'not_needed')}
        return {'ok': True, 'actions': actions, 'summary': summary,
                'security_preserved': {'auto_grant': False, 'auto_purchase_credits': False,
                                       'defender_modified': False, 'external_credentials_changed': False},
                'readiness': readiness}

    # ------------------------------------------------------------------
    # Tickets + lifecycle
    # ------------------------------------------------------------------
    def issue_ticket(self, session_id: str | None = None, ttl_seconds: float = 25.0) -> dict[str, Any]:
        ticket = secrets.token_urlsafe(32)
        expires = self.clock() + max(5.0, min(120.0, float(ttl_seconds)))
        with self._lock:
            session = self.session(session_id) if session_id is not None else None
            if session is not None and session.closed:
                raise ValueError('Sesión LIVE cerrada; no se renueva el ticket.')
            self._tickets[ticket] = {'session_id': session_id, 'expires_at': expires,
                                    'generation': session.generation if session else None,
                                    'screen_share_epoch': session.screen_share_epoch if session else None}
            if len(self._tickets) > 256:
                for key in [k for k, v in self._tickets.items() if v['expires_at'] <= self.clock()]:
                    self._tickets.pop(key, None)
            result = {'ticket': ticket, 'ws_path': '/axx-api/live/socket?ticket=' + ticket,
                      'expires_in': round(expires - self.clock(), 1)}
            if session is not None:
                result['session'] = session.snapshot()
            return result

    def consume_ticket(self, ticket: str) -> dict[str, Any] | None:
        if not isinstance(ticket, str) or not 20 <= len(ticket) <= 160:
            return None
        with self._lock:
            row = self._tickets.pop(ticket, None)
            if not row or row['expires_at'] <= self.clock():
                return None
            session = self._sessions.get(row['session_id'])
            if (session is None or session.closed or session.generation != row['generation']
                    or session.screen_share_epoch != row['screen_share_epoch']):
                return None
            return row

    def _broker_status(self, conversation_id: str) -> dict[str, Any] | None:
        broker = self._broker()
        if broker is None:
            return None
        try:
            runtime = self.runtime_getter() if self.runtime_getter else None
            return broker.status(conversation_id,
                                 computer_use=getattr(runtime, 'computer_use', None) if runtime else None,
                                 sentinel=getattr(runtime, 'sentinel', None) if runtime else None,
                                 config=self.config_getter() if self.config_getter else None)
        except Exception:
            return None

    def _broker(self) -> Any:
        if not self.broker_getter:
            return None
        try:
            return self.broker_getter()
        except Exception:
            return None

    def _current_level(self, conversation_id: str) -> str:
        status = self._broker_status(conversation_id)
        if status and status.get('active'):
            return str(status.get('level') or 'P3')
        return 'P0'

    def _active_policy_profile(self) -> dict[str, Any] | None:
        broker = self._broker()
        if broker is None or not hasattr(broker, 'public_profiles'):
            return None
        try:
            return broker.public_profiles().get('active_profile')
        except Exception:
            return None

    def _effective_profile(self) -> dict[str, Any]:
        """Default LIVE profile overlaid with the owner-accepted policy profile.

        The overlay is display/initiative metadata only: authorization still
        requires an explicit owner-accepted broker grant for the conversation.
        """
        profile = self.load_profile()
        active = self._active_policy_profile()
        if not active:
            return profile
        profile = copy.deepcopy(profile)
        authorization = dict(profile.get('authorization') or {})
        authorization.update({
            'requested_level': active.get('preset') or authorization.get('requested_level'),
            'profile_id': active.get('profile_id'),
            'profile_name': active.get('name'),
            'profile_status': active.get('status'),
            'profile_revision': active.get('revision'),
            'initiative_level': active.get('initiative') or (profile.get('presence') or {}).get('initiative_level'),
        })
        profile['authorization'] = authorization
        presence = dict(profile.get('presence') or {})
        if active.get('initiative'):
            presence['initiative_level'] = active['initiative']
        profile['presence'] = presence
        return profile

    def create_session(self, conversation_id: str, *, resume_session_id: str | None = None,
                       client: dict[str, Any] | None = None, level: str | None = None) -> dict[str, Any]:
        if not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 160 or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', conversation_id):
            raise ValueError('conversation_id inválido.')
        t0 = self.clock()
        profile = self._effective_profile()
        # Keep One-Touch LIVE activation non-blocking: warm cloud preflight, ASR and TTS in background daemon threads.
        if not self._closed:
            threading.Thread(target=self._live_cloud_access, args=(profile,),
                             name='axx-live-cloud-warm', daemon=True).start()
            if self.transcription is not None:
                threading.Thread(target=self._warm_asr, name='axx-live-asr-warm', daemon=True).start()
            threading.Thread(target=self._warm_tts, args=(profile,),
                             name='axx-live-tts-warm', daemon=True).start()
        with self._lock:
            if resume_session_id:
                existing = self._sessions.get(resume_session_id)
                if existing and existing.conversation_id != conversation_id:
                    raise ValueError('La sesión Live pertenece a otra conversación.')
                if existing and not existing.closed:
                    ticket = self.issue_ticket(existing.live_session_id)
                    self.turn_tracer.mark_session_ready(existing.live_session_id, activation_ms=(self.clock() - t0) * 1000.0, cold=False)
                    return {'session': existing.snapshot(), 'profile': profile, 'resumed': True, **ticket}
                restored = self._restore_session_locked(resume_session_id, conversation_id, profile)
                if restored is not None:
                    ticket = self.issue_ticket(restored.live_session_id)
                    self.turn_tracer.mark_session_ready(restored.live_session_id, activation_ms=(self.clock() - t0) * 1000.0, cold=False)
                    return {'session': restored.snapshot(), 'profile': profile, 'resumed': True, **ticket}
            now_mono, now_wall = self.clock(), self.wall_clock()
            live_id = 'live-' + uuid.uuid4().hex[:16]
            effective = level if level in ('P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6') else self._current_level(conversation_id)
            presence_snapshot = self._presence.start_session(
                conversation_id=conversation_id, live_session_id=live_id, level=effective,
                initiative_level=profile['presence']['initiative_level'])
            session = LiveSession(
                live_session_id=live_id, conversation_id=conversation_id,
                presence_session_id=presence_snapshot['presence_session_id'],
                mission_id=presence_snapshot['mission_id'], profile=profile, level=effective,
                presence_fence=presence_snapshot['fence'], now_mono=now_mono, now_wall=now_wall)
            session.context['last_scroll_direction'] = None
            session.client_info = dict(client or {})
            if client and client.get('aec_available') is False:
                session.duplex_degraded = True
            asr_info = {}
            if self.transcription is not None and hasattr(self.transcription, 'status'):
                try:
                    raw_asr = self.transcription.status()
                    if isinstance(raw_asr, dict):
                        asr_info = raw_asr
                        if raw_asr.get('model'):
                            session.asr_model = str(raw_asr['model'])
                except Exception:
                    asr_info = {}
            readiness_states, component_readiness = self._session_readiness(session)
            asr_warm = component_readiness['asr_warm']
            self._sessions[live_id] = session
            self._persist_session(session)
            activation_ms = max(0.0, (self.clock() - t0) * 1000.0)
            self.metric('session_activation_ms', activation_ms)
            self.turn_tracer.mark_session_ready(live_id, activation_ms=activation_ms, cold=True)
            self._emit(session, 'session.started', {
                'conversation_id': conversation_id, 'mission_id': session.mission_id,
                'presence_session_id': session.presence_session_id,
                'activation_ms': round(activation_ms, 2),
                'component_readiness': component_readiness,
                'profile': {'id': profile['id'], 'name': profile['name'],
                            'assistant_active': profile['assistant_active'],
                            'audio': profile['audio'], 'routing': profile['routing']},
                'authorization': {'level': effective, 'auto_grant': False},
                'asr': {'model': session.asr_model, 'engine': asr_info.get('engine'), 'native_streaming': False,
                        'worker_active': asr_warm,
                        'capability': 'incremental_redecode_single_warm_worker'},
                'duplex_degraded': session.duplex_degraded,
                'ws_protocol': proto.AUDIO_SCHEMA,
            })
            ticket = self.issue_ticket(live_id)
            return {'session': session.snapshot(), 'profile': profile, 'resumed': False,
                    'readiness_states': readiness_states,
                    'component_readiness': component_readiness, **ticket}

    def _persist_session(self, session: LiveSession, *, required: bool = False) -> None:
        try:
            snap = json.dumps(session.snapshot(), ensure_ascii=False)
            with self._lock, self._db:
                self._db.execute('''INSERT INTO axx_live_sessions
                    (live_session_id, conversation_id, presence_session_id, mission_id, state, level,
                     created_at, updated_at, snapshot_json) VALUES(?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(live_session_id) DO UPDATE SET state=excluded.state, level=excluded.level,
                    updated_at=excluded.updated_at, snapshot_json=excluded.snapshot_json''',
                    (session.live_session_id, session.conversation_id, session.presence_session_id,
                     session.mission_id, session.state, session.level, session.created_at,
                     self.wall_clock(), snap))
        except (sqlite3.Error, ValueError):
            if required:
                raise

    def _restore_session_locked(self, live_session_id: str, conversation_id: str, profile: dict[str, Any]) -> LiveSession | None:
        row = self._db.execute('SELECT * FROM axx_live_sessions WHERE live_session_id=? AND conversation_id=?',
                               (live_session_id, conversation_id)).fetchone()
        if not row:
            return None
        try:
            snap = json.loads(row['snapshot_json'])
        except ValueError:
            return None
        effective = self._current_level(conversation_id)
        presence_snapshot = self._presence.start_session(
            conversation_id=conversation_id, live_session_id=live_session_id, level=effective,
            initiative_level=profile['presence']['initiative_level'])
        now_mono, now_wall = self.clock(), self.wall_clock()
        session = LiveSession(live_session_id=live_session_id, conversation_id=conversation_id,
                              presence_session_id=presence_snapshot['presence_session_id'],
                              mission_id=str(snap.get('mission_id') or presence_snapshot['mission_id']),
                              profile=profile, level=effective, presence_fence=presence_snapshot['fence'],
                              now_mono=now_mono, now_wall=now_wall)
        session.intent_revision = int(snap.get('intent_revision') or 0) + 1
        session.generation = int(snap.get('generation') or 0) + 1
        session.context = _deep_merge(session.context, snap.get('context') if isinstance(snap.get('context'), dict) else {})
        if snap.get('manual_mode') is True:
            session.manual_mode = True
            session.paused = True
            session.control_owner = 'unknown'
            session.control_state = 'attention_required'
            epoch = (snap.get('control') or {}).get('epoch')
            session.takeover_epoch = epoch if type(epoch) is int and epoch >= 1 else 1
            session.takeover_receipt = copy.deepcopy((snap.get('control') or {}).get('receipt') or {})
            # A previous process cannot attest to the current host fence.
            # Reconcile through a new takeover before explicit owner release.
            session.takeover_receipt['errors'] = ['recovered_takeover_requires_reconciliation']
            if isinstance(snap.get('active_operation'), dict):
                session.active_operation = copy.deepcopy(snap['active_operation'])
        session.operation_ids = [str(x) for x in (snap.get('operation_ids') or [])][-40:]
        session.verified_effects = list(snap.get('verified_effects') or [])[-20:]
        session.last_final_text = str(snap.get('last_final_text') or '')
        session.state = 'recovered'
        # The window ignores any number it has already seen in this session, so a resumed one never counts from 1 again.
        session.event_seq = int(now_wall * 1000)
        session.followups = list(snap.get('followups') or [])[-8:]
        self._sessions[live_session_id] = session
        self._emit(session, 'session.resumed', {
            'recovered_from': 'persistent_snapshot', 'intent_revision': session.intent_revision,
            'generation': session.generation, 'conversation_id': conversation_id,
            'verified_effects_preserved': len(session.verified_effects),
            'note': 'No se reenvía el historial completo ni se repiten efectos ya verificados.'})
        return session

    def session(self, live_session_id: str) -> LiveSession:
        session = self._sessions.get(live_session_id)
        if not session:
            raise ValueError('Sesión LIVE inexistente o cerrada.')
        return session

    def get_session(self, live_session_id: str, conversation_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            session = self._sessions.get(live_session_id)
            if session and (conversation_id is None or session.conversation_id == conversation_id):
                return session.snapshot()
            row = self._db.execute('SELECT * FROM axx_live_sessions WHERE live_session_id=?', (live_session_id,)).fetchone()
            if not row or (conversation_id and row['conversation_id'] != conversation_id):
                return None
            try:
                snap = json.loads(row['snapshot_json'])
            except ValueError:
                return None
            snap['state'] = row['state']
            return snap

    def list_sessions(self, conversation_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT live_session_id, conversation_id, state, level, created_at, updated_at FROM axx_live_sessions ORDER BY updated_at DESC LIMIT 50').fetchall()
            return [dict(row) for row in rows if not conversation_id or row['conversation_id'] == conversation_id]

    def stop_session(self, live_session_id: str, reason: str = 'user_stop', *, emit: bool = True) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session:
                return {'stopped': True, 'already_stopped': True, 'live_session_id': live_session_id}
            if session.closed:
                return {'stopped': True, 'already_stopped': True, 'live_session_id': live_session_id}
            session.closed = True
            session.perception_cancelled.set()
            session.audio_active = False
            native_bridge = session.native_bridge
            session.native_bridge = None
            was_tts = session.tts_active
            session.tts_active = False
            session.tts_generation += 1
            session.generation += 1
            self._cancel_asr(session)
            cancelled_ops = self._cancel_active_work(session, reason=reason)
            self._invalidate_prepared(session, reason='session_stopped')
            broker = self._broker()
            revoked = 0
            if broker is not None and hasattr(broker, 'revoke_session_grants'):
                try:
                    revoked = broker.revoke_session_grants(live_session_id)
                except Exception:
                    # Complete local shutdown even if persistent cleanup failed.
                    revoked = None
                    self._emit(session, 'session.revocation_failed', {'retry_required': True})
            if emit:
                self._emit(session, 'session.stopped', {'reason': reason, 'cancelled_operations': cancelled_ops,
                                                       'tts_was_active': was_tts,
                                                       'verified_effects_preserved': len(session.verified_effects)})
            if native_bridge is not None:
                try:
                    native_bridge.close(reason=reason)
                except Exception:
                    pass
            try:
                self._presence.end_session(session.presence_session_id)
            except Exception:
                pass
            self._persist_session(session)
            sender = session.sender
            if emit and sender is not None:
                try:
                    sender({'type': 'session.closed', 'live_session_id': live_session_id,
                            'reason': reason, 'at': self.wall_clock()})
                except Exception:
                    pass
            return {'stopped': True, 'live_session_id': live_session_id, 'reason': reason,
                    'cancelled_operations': cancelled_ops, 'revoked_session_grants': revoked,
                    'verified_effects': list(session.verified_effects[-10:]),
                    'presence': self._presence.status(session.presence_session_id)}

    def attach_socket(self, live_session_id: str, sender: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                raise ValueError('Sesión LIVE inexistente o cerrada.')
            session.sender = sender
            session.socket_attached = True
            session.generation += 1
            session.state = 'idle'
            self._emit(session, 'socket.attached', {'generation': session.generation,
                                                    'audio_protocol': proto.AUDIO_SCHEMA})
            self._emit_readiness(session, 'socket_attached', force=True)
            if 'aec_available' in session.client_info:
                self._emit(session, 'duplex_status', {
                    'full_duplex': not session.duplex_degraded,
                    'degraded': session.duplex_degraded,
                    'aec_available': session.client_info.get('aec_available'),
                    'mode': 'manual_interrupt' if session.duplex_degraded else 'voice_and_manual_barge_in'})

    def detach_socket(self, live_session_id: str, sender: Callable[[dict[str, Any]], None] | None = None) -> None:
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                return
            if sender is not None and session.sender is not sender:
                return
            session.sender = None
            session.socket_attached = False
            session.screen_shared = False
            session.screen_share_epoch += 1
            session.perception_cancelled.set()
            session.perception_cancelled = threading.Event()
            if session.native_bridge is not None:
                session.native_bridge.revoke_video()
            session.audio_active = False
            session.audio_capture_frames = 0
            session.tts_active = False
            session.generation += 1
            self._cancel_active_work(session, reason='socket_detached')
            self._cancel_asr(session)
            if session.utterance:
                session.utterance['cancelled'] = True
            session.utterance = None
            session.vad.reset(keep_noise=True)
            if not session.closed:
                self._emit(session, 'socket.detached', {'recoverable': True,
                                                       'live_session_id': session.live_session_id,
                                                       'intent_revision': session.intent_revision})
            self._persist_session(session)

    def list_active_presence(self) -> list[str]:
        with self._lock:
            return [sid for sid, s in self._sessions.items() if not s.closed]

    # ------------------------------------------------------------------
    # Emissions and telemetry
    # ------------------------------------------------------------------
    def _emit(self, session: LiveSession, event_type: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data if isinstance(data, dict) else {}
        event = {'type': event_type, 'live_session_id': session.live_session_id,
                 'conversation_id': session.conversation_id, 'mission_id': session.mission_id,
                 'intent_revision': session.intent_revision, 'generation': session.generation,
                 'at': self.wall_clock(), 'mono_ms': round(self.clock() * 1000.0, 3),
                 **data}
        session.event_seq += 1
        event['event_seq'] = session.event_seq
        session.updated_at = event['at']
        session.last_events = (session.last_events + [{'type': event_type, 'at': event['at'], 'seq': session.event_seq}])[-50:]
        # Event payload is metadata/text only; raw audio is never written.
        self._append_jsonl(self.events_path, event)
        try:
            with self._lock, self._db:
                self._db.execute('INSERT INTO axx_live_events(live_session_id, at, mono_ms, type, data_json) VALUES(?,?,?,?,?)',
                                 (session.live_session_id, event['at'], event['mono_ms'], event_type,
                                  json.dumps(event, ensure_ascii=False)[:MAX_CONTEXT_BYTES]))
        except (sqlite3.Error, ValueError):
            pass
        sender = session.sender
        if sender is not None:
            with session.sender_lock:
                try:
                    sender(event)
                except Exception:
                    pass
        return event

    def metric(self, name: str, value_ms: float) -> None:
        try:
            self._metrics.record(name, float(value_ms))
        except ValueError:
            pass

    def _resolve_reflex_timed(self, text: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """Measure one service-level REFLEX resolution in monotonic milliseconds.

        The metric is per call through this service wrapper; transcript tracker
        signature checks that call the protocol resolver internally are excluded.
        """
        started = self.clock()
        try:
            return proto.resolve_reflex(text, context)
        finally:
            self.metric('reflex_resolution_ms', max(0.0, (self.clock() - started) * 1000.0))

    def latency_summary(self) -> dict[str, Any]:
        with self._lock:
            return self._metrics.summary()

    def snapshot_metrics(self) -> dict[str, Any]:
        summary = self.latency_summary()
        targets = {
            'audio_frame_ingest_ms': 20.0, 'speech_start_vad_ms': 100.0,
            'first_partial_asr_ms': 500.0, 'reflex_resolution_ms': 10.0,
            'prepare_action_ms': 100.0, 'barge_in_signal_ms': 150.0,
            'tts_stop_latency_ms': 150.0, 'barge_in_attenuation_ms': 50.0,
            'simple_action_verified_ms': 500.0,
        }
        comparison = {}
        for name, target in targets.items():
            item = summary.get(name) or {'count': 0, 'sufficient_samples': False, 'p50_ms': 0.0,
                                         'p95_ms': 0.0, 'p99_ms': 0.0, 'status': 'INSUFFICIENT_SAMPLES'}
            p95 = item.get('p95_ms') or 0.0
            comparison[name] = {'target_p95_ms': target, 'p95_ms': p95,
                                'samples': item.get('count', 0),
                                'sufficient_samples': item.get('sufficient_samples'),
                                'status': ('PASS' if item.get('sufficient_samples') and p95 <= target else
                                           'FAIL' if item.get('sufficient_samples') else 'UNKNOWN_INSUFFICIENT_SAMPLES')}
        return {'schema_version': 1, 'clock': 'monotonic', 'latency': summary,
                'targets': comparison,
                'turn_traces': self.turn_tracer.summary(),
                'note': 'UNKNOWN_INSUFFICIENT_SAMPLES is never reported as PASS.'}

    def trace_report(self, live_session_id: str | None = None, *, limit: int = 40) -> dict[str, Any]:
        return {
            'schema_version': 1,
            'session_id': live_session_id,
            'summary': self.turn_tracer.summary(session_id=live_session_id),
            'turns': self.turn_tracer.export_turns(session_id=live_session_id, limit=limit),
        }

    def mark_trace(self, live_session_id: str, stage: str, *, turn_id: str | None = None,
                   execution_id: str | None = None, bridge_phrase: bool = False,
                   meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
        return self.turn_tracer.mark(
            live_session_id, stage, turn_id=turn_id, execution_id=execution_id,
            bridge_phrase=bridge_phrase, meta=meta)

    # ------------------------------------------------------------------
    # Socket controls
    # ------------------------------------------------------------------
    def handle_control(self, live_session_id: str, message: dict[str, Any], *,
                       _expected_generation: int | None = None,
                       _cancelled: threading.Event | None = None,
                       _defer_orders: bool = False) -> dict[str, Any]:
        if not isinstance(message, dict):
            raise ValueError('Mensaje de control LIVE inválido.')
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                raise ValueError('Sesión LIVE inexistente o cerrada.')
            if ((_expected_generation is not None and session.generation != _expected_generation)
                    or (_cancelled is not None and _cancelled.is_set())):
                return {'ok': False, 'ignored': 'stale_control_generation'}
            kind = message.get('type')
            if not isinstance(kind, str) or len(kind) > 80:
                raise ValueError('Tipo de control LIVE inválido.')
        if kind == 'ping':
            with self._lock:
                self._emit(session, 'pong', {'client_mono_ms': message.get('client_mono_ms')})
            return {'ok': True}
        if kind == 'control.takeover':
            if set(message) != {'type'}:
                raise ValueError('control.takeover solo admite type.')
            return self._control_takeover(session)
        if kind == 'control.release':
            return self._control_release(session, message)
        if kind in ('client.info', 'audio.config'):
            return self._control_client_info(session, message)
        if kind == 'audio.start':
            if session.manual_mode:
                return {'ok': False, 'reason': 'manual_release_required', 'manual_mode': True}
            return self._control_audio_start(session, message)
        if kind == 'audio.stop':
            return self._control_audio_stop(session)
        if kind == 'tts.started':
            with self._lock:
                if not self._current_tts_event(session, message):
                    return {'ok': False, 'ignored': 'stale_tts_generation'}
                elapsed = message.get('first_audio_ms')
                if isinstance(elapsed, (int, float)) and math.isfinite(elapsed) and 0 <= elapsed <= 60000:
                    self.metric('tts_text_to_audio_ms', float(elapsed))
                    session.metrics_local['last_first_audio_ms'] = float(elapsed)
                self._emit(session, 'tts.started', {'tts_generation': session.tts_generation,
                                                    'first_audio_ms': elapsed})
            return {'ok': True}
        if kind == 'tts.played':
            return self._control_tts_played(session, message)
        if kind == 'tts.done':
            return self._control_tts_done(session, message)
        if kind == 'tts.error':
            with self._lock:
                if not self._current_tts_event(session, message):
                    return {'ok': False, 'ignored': 'stale_tts_generation'}
                session.tts_active = False
                session.last_error = 'tts_error'
                self._emit(session, 'tts.error', {'message': str(message.get('message') or '')[:200]})
                self._resume_listening(session, 'tts_error')
            return {'ok': True}
        if kind == 'barge_in.stopped':
            return self._control_barge_in_stopped(session, message)
        if kind == 'barge_in.duck':
            with self._lock:
                latency = message.get('latency_ms')
                if isinstance(latency, (int, float)) and math.isfinite(latency) and 0 <= latency <= 2000:
                    self.metric('barge_in_attenuation_ms', float(latency))
                self._emit(session, 'barge_in.ducked', {'latency_ms': latency,
                                                        'tts_generation': session.tts_generation})
            return {'ok': True}
        if kind in ('barge_in.manual', 'interrupt.manual'):
            return self._control_manual_barge_in(session, message)
        if kind == 'context.update':
            return self._control_context(session, message)
        if kind == 'tool.fragment':
            return self._control_tool_fragment(session, message,
                                               _expected_generation=_expected_generation, _cancelled=_cancelled)
        if kind in ('reply.mute', 'reply.unmute'):
            native_bridge = None
            native_active = False
            with self._lock:
                muted = kind == 'reply.mute'
                session.profile.setdefault('tts', {})['silent_mode'] = muted
                session.native_reply_muted = muted
                if muted:
                    old_generation = session.tts_generation
                    session.tts_active = False
                    session.tts_generation += 1
                    self._emit(session, 'tts_stop', {'tts_generation': old_generation, 'reason': 'reply_muted'})
                    native_bridge = session.native_bridge
                    native_active = self._native_active(session)
                self._emit(session, 'reply_muted', {
                    'silent_mode': muted, 'tts_generation': session.tts_generation,
                    'native_reply_muted': muted,
                    'note': 'Respuesta activada en Hybrid y Native Live.' if not muted
                            else 'Respuestas silenciadas en Hybrid y Native Live.'})
            if muted and native_bridge is not None and native_active:
                try:
                    native_bridge.interrupt(reason='reply_mute')
                except Exception:
                    pass
            return {'ok': True, 'silent_mode': muted, 'native_reply_muted': muted}
        if kind == 'session.pause':
            with self._lock:
                session.paused = True
                session.screen_shared = False
                session.screen_share_epoch += 1
                session.perception_cancelled.set()
                if session.native_bridge is not None:
                    session.native_bridge.revoke_video()
                session.tts_active = False
                session.tts_generation += 1
                session.generation += 1
                self._discard_utterance(session)
                cancelled = self._cancel_active_work(session, reason='session_paused')
                self._invalidate_prepared(session, reason='session_paused')
                self._emit(session, 'tts_stop', {'tts_generation': session.tts_generation - 1,
                                                 'reason': 'session_paused'})
                self._emit(session, 'paused', {'reason': message.get('reason') or 'user',
                                               'cancelled_operations': cancelled})
                session.state = 'interrupted'
            return {'ok': True}
        if kind == 'session.resume':
            with self._lock:
                if session.manual_mode:
                    return {'ok': False, 'reason': 'manual_release_required', 'manual_mode': True}
                session.paused = False
                session.emergency_stopped = False
                session.state = 'listening' if session.audio_active else 'idle'
                self._emit(session, 'resumed', {'reason': message.get('reason') or 'user'})
            return {'ok': True}
        if kind == 'session.stop':
            return self.stop_session(live_session_id, str(message.get('reason') or 'client_stop'))
        if kind == 'perception.mode':
            return self._control_perception_mode(session, message)
        if kind == 'perception.frame':
            return self._control_perception_frame(session, message)
        if kind == 'ask.answer':
            with self._lock:
                # A button answers the question it was drawn under, never one that came later.
                if not session.awaiting_yes or session.awaiting_yes['plan_id'] != message.get('plan_id'):
                    self._emit(session, 'permission_answered', {'approved': False, 'expired': True, 'plan_id': str(message.get('plan_id'))[:80]})
                    return {'ok': False, 'error': 'QUESTION_GONE'}
                return self.handle_text(live_session_id, 'sí' if message.get('approved') is True else 'no', source='button',
                                        _expected_generation=_expected_generation, _cancelled=_cancelled)
        if kind == 'task.stop':
            with self._lock:
                return {'ok': True, 'cancelled': self._cancel_active_work(session, reason='cancel_task')}
        if kind == 'turn.text':
            text = message.get('text')
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
                raise ValueError('Texto de turno inválido.')
            return self.handle_text(live_session_id, text, source=str(message.get('source') or 'text'),
                                    _expected_generation=_expected_generation, _cancelled=_cancelled,
                                    _defer_orders=_defer_orders)
        with self._lock:
            self._emit(session, 'control.error', {'control': kind[:80], 'code': 'UNKNOWN_CONTROL'})
        return {'ok': False, 'error': 'UNKNOWN_CONTROL'}

    def _control_client_info(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        allowed = {'type', 'aec_available', 'echo_cancellation', 'noise_suppression', 'auto_gain_control',
                   'device_sample_rate', 'device_label', 'constraints_applied', 'double_talk_supported'}
        with self._lock:
            info = {key: message.get(key) for key in allowed if key != 'type' and key in message}
            if 'aec_available' in info and type(info['aec_available']) is not bool:
                raise ValueError('aec_available debe ser booleano.')
            session.client_info.update(info)
            aec = info.get('aec_available', session.client_info.get('aec_available'))
            full_duplex = session.profile['audio'].get('full_duplex', True)
            session.duplex_degraded = not (full_duplex and aec is True)
            if session.duplex_degraded:
                session.metrics_local['duplex_mode'] = 'degraded_manual_interrupt'
            else:
                session.metrics_local['duplex_mode'] = 'full_duplex'
            self._emit(session, 'duplex_status', {
                'full_duplex': not session.duplex_degraded,
                'degraded': session.duplex_degraded,
                'aec_available': aec,
                'mode': 'manual_interrupt' if session.duplex_degraded else 'voice_and_manual_barge_in',
                'constraints': session.client_info.get('constraints_applied'),
                'device_sample_rate': session.client_info.get('device_sample_rate'),
                'double_talk_supported': bool(session.client_info.get('double_talk_supported')),
                'note': ('AEC no confirmado por el dispositivo: barge-in por voz automático desactivado; '
                         'el botón Interrumpir sigue disponible.') if session.duplex_degraded else 'Full-duplex con AEC y double-talk.'})
            return {'ok': True, 'duplex_degraded': session.duplex_degraded}

    def _control_audio_start(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if session.manual_mode:
                return {'ok': False, 'reason': 'manual_release_required', 'manual_mode': True}
            session.audio_active = True
            session.audio_capture_frames = 0
            session.audio_generation += 1
            session.emergency_stopped = False
            session.ring.clear()
            session.vad.reset(keep_noise=False)
            session.state = 'listening'
            session.last_error = None
            self._presence.attention(session.presence_session_id, mode='listening', human_speaking=False,
                                     tts_playing=session.tts_active)
            self._emit(session, 'audio.started', {'audio_generation': session.audio_generation,
                                                  'vad': session.vad.snapshot(),
                                                  'pre_roll_ms': proto.PRE_ROLL_MS,
                                                  'frame_ms': proto.FRAME_MS,
                                                  'sample_rate': proto.SAMPLE_RATE})
        # Native Live is opt-in (engine.mode != hybrid) and follows the same
        # admitted profile; a blocked/failed admission keeps the local Hybrid path.
        with self._lock:
            mode = one_touch.effective_engine_mode(session.profile)
            experience = (session.profile.get('engine') or {}).get('experience_mode', 'automatic')
            already = self._native_active(session)
            live_session_id = session.live_session_id
        native_started = False
        if mode != 'hybrid' and not already:
            try:
                result = self.start_native_session(live_session_id)
                native_started = bool(result.get('started'))
            except Exception:
                native_started = False
        if not self._native_active(self._sessions.get(live_session_id)) and not native_started:
            # El primer frase no debe esperar a un modelo frío ni bloquear el hilo
            # de control/audio mientras se precalienta el worker ASR.
            threading.Thread(target=self._warm_asr, name='axx-live-asr-warm',
                             daemon=True).start()
        return {'ok': True, 'engine_mode': mode, 'experience_mode': experience,
                'native_started': native_started}

    def _warm_asr(self) -> bool:
        transcription = self.transcription
        if transcription is None or not hasattr(transcription, 'warm'):
            return False
        try:
            status = transcription.status()
            if status.get('worker_active') is True:
                return False
            transcription.warm()
            self._broadcast_readiness('asr_warmed')
            return True
        except Exception:
            return False

    def _warm_tts(self, profile: dict[str, Any] | None = None) -> bool:
        """Pre-warm the configured local TTS engine (Piper or MOSS) without blocking activation."""
        if self._closed:
            return False
        prof = profile if isinstance(profile, dict) else self._effective_profile()
        tts_cfg = prof.get('tts') if isinstance(prof.get('tts'), dict) else {}
        if tts_cfg.get('silent_mode') is True:
            return False
        voice_pref = str(tts_cfg.get('voice') or 'piper').lower()
        speech = None
        if self.speech_getter is not None:
            try:
                speech = self.speech_getter()
            except Exception:
                speech = None
        if voice_pref in ('piper', 'auto') and speech is not None and getattr(speech, 'piper', None) is not None:
            piper = speech.piper
            try:
                chosen = self._selected_piper_voice(prof)
                if chosen:
                    notify = lambda: self._broadcast_readiness('tts_warmed')
                    try:
                        piper.prepare({'voice': chosen}, on_ready=notify)
                    except TypeError:
                        piper.prepare({'voice': chosen})
                        notify()
                    return True
            except Exception:
                pass
        if self.speech_keepalive is not None:
            try:
                self.speech_keepalive()
                self._broadcast_readiness('tts_warmed')
                return True
            except Exception:
                pass
        return False

    def _control_audio_stop(self, session: LiveSession) -> dict[str, Any]:
        with self._lock:
            session.audio_active = False
            session.audio_capture_frames = 0
            session.audio_generation += 1
            self._cancel_asr(session)
            if session.utterance:
                session.utterance['cancelled'] = True
            session.utterance = None
            session.vad.reset(keep_noise=True)
            if not session.paused and not session.emergency_stopped:
                session.state = 'idle'
            self._presence.attention(session.presence_session_id, mode='idle', human_speaking=False)
            self._emit(session, 'audio.stopped', {'audio_generation': session.audio_generation})
            self._emit_readiness(session, 'audio_stopped')
            return {'ok': True}

    @staticmethod
    def _current_tts_event(session: LiveSession, message: dict[str, Any]) -> bool:
        """Fence playback acknowledgements without breaking legacy omitted fields."""
        generation = message.get('tts_generation')
        return (not session.closed and session.tts_active
                and (generation is None or (type(generation) is int
                                             and generation == session.tts_generation)))

    def _control_tts_played(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        text = message.get('text')
        if not isinstance(text, str):
            raise ValueError('tts.played requiere texto.')
        with self._lock:
            if not self._current_tts_event(session, message):
                return {'ok': False, 'ignored': 'stale_tts_generation'}
            heard = text.strip()[:MAX_TEXT]
            if heard and not session.tts_heard.endswith(heard):
                # Keep only what the frontend says was actually audible. Prefix
                # replacement avoids duplicates if an event is repeated.
                if heard.startswith(session.tts_heard):
                    session.tts_heard = heard
                else:
                    session.tts_heard = (session.tts_heard + ' ' + heard).strip()[-MAX_TEXT:]
                try:
                    self._presence.record_communicated(session.presence_session_id, heard, heard=True)
                except Exception:
                    pass
            return {'ok': True, 'heard_chars': len(session.tts_heard)}

    def _control_tts_done(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if not self._current_tts_event(session, message):
                return {'ok': False, 'ignored': 'stale_tts_generation'}
            heard = session.tts_heard
            full_tts = session.tts_text
            session.tts_active = False
            session.tts_text = ''
            session.tts_phrases = []
            session.state = 'listening' if session.audio_active and not session.paused else 'idle'
            self._presence.attention(session.presence_session_id, mode=session.state,
                                     tts_playing=False)
            self._emit(session, 'tts.done', {'tts_generation': session.tts_generation,
                                             'heard_text': heard, 'full_text': full_tts,
                                             'heard_only_preserved': heard != full_tts,
                                             'memory_recorded': bool(heard)})
            if session.audio_active and not session.paused and not session.closed:
                self._emit(session, 'listening_resumed', {'reason': 'tts_done'})
            self.turn_tracer.mark(session.live_session_id, 'playback.completed')
            self.turn_tracer.mark(session.live_session_id, 'turn.completed')
            self._persist_session(session)
            return {'ok': True, 'heard_text': heard}

    def _control_barge_in_stopped(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        latency = message.get('latency_ms')
        if type(latency) not in (int, float) or not math.isfinite(latency) or not 0 <= latency <= 5000:
            raise ValueError('latency_ms inválido.')
        with self._lock:
            self.metric('tts_stop_latency_ms', float(latency))
            self.turn_tracer.mark(session.live_session_id, 'playback.cancelled', meta={'latency_ms': round(float(latency), 2)})
            if session.barge_in_event_at is not None:
                self.metric('barge_in_to_ack_ms', max(0.0, (self.clock() - session.barge_in_event_at) * 1000.0))
            self._emit(session, 'barge_in_stopped', {
                'latency_ms': round(float(latency), 3),
                'tts_generation': message.get('tts_generation'),
                'target_ms': 150, 'met': float(latency) <= 150.0})
        return {'ok': True}

    def _control_manual_barge_in(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.turn_tracer.mark(session.live_session_id, 'interruption.detected', meta={'source': 'manual'})
            old_tts = session.tts_generation
            session.tts_active = False
            session.tts_generation += 1
            session.generation += 1
            session.intent_revision += 1
            session.barge_in_count += 1
            # Talking over AXX's voice is not the stop button: a task goes on unless his words say otherwise.
            by_voice = message.get('reason') == 'local_double_talk_reader'
            if by_voice:
                session.voice_cut_at = self.clock()
            if by_voice:
                # The words that cut AXX off are the ones to hear, also when he already finished them: keep what came in.
                self._cancel_asr(session)
                if session.utterance is not None:
                    session.utterance['generation_at_start'] = session.generation
                    if session.utterance.get('speech_ended_at') and not session.vad.speaking:
                        self._schedule_final(session, self.clock())
            else:
                self._discard_utterance(session)
            self._invalidate_prepared(session, reason='manual_barge_in')
            cancelled = self._cancel_active_work(session, reason='voice_interrupt' if by_voice else 'manual_barge_in')
            self._emit(session, 'barge_in_detected', {'detection': 'manual', 'tts_generation': old_tts})
            self._emit(session, 'tts_stop', {'tts_generation': old_tts, 'reason': 'manual_barge_in',
                                             'generation': session.generation})
            self._emit(session, 'interruption_classified', {
                'classification': {'type': 'CANCEL_TASK', 'reason': 'manual_interrupt'},
                'cancelled_operations': cancelled,
                'verified_effects_preserved': len(session.verified_effects),
                'tts_generation': old_tts})
            text = message.get('text')
            if isinstance(text, str) and text.strip():
                # Optional immediate follow-up text after manual button.
                pass
            session.state = 'interrupted' if not session.audio_active else 'listening'
            self._presence.attention(session.presence_session_id, mode='interrupted' if not session.audio_active else 'listening',
                                     tts_playing=False)
            native_bridge = session.native_bridge
            native_active = self._native_active(session)
        native_interrupted = not native_active
        if native_bridge is not None and native_active:
            try:
                result = native_bridge.interrupt(reason='manual_barge_in')
                native_interrupted = isinstance(result, dict) and result.get('interrupted') is True
            except Exception:
                pass
        return {'ok': True, 'cancelled_operations': cancelled, 'native_interrupted': native_interrupted}

    def _permission_context(self, session: LiveSession) -> dict[str, Any]:
        if self.permission_context_getter is not None:
            return self.permission_context_getter(session.conversation_id)
        runtime = self.runtime_getter() if self.runtime_getter else None
        return {'computer_use': getattr(runtime, 'computer_use', None),
                'sentinel': getattr(runtime, 'sentinel', None),
                'config': self.config_getter() if self.config_getter else None}

    def _control_takeover(self, session: LiveSession) -> dict[str, Any]:
        # This latch fences LIVE dispatch even if an authority call fails. The
        # existing broker and host Guardian remain the actual authority owners.
        with self._lock:
            if session.closed:
                return {'ok': False, 'reason': 'SESSION_CLOSED'}
            session.manual_mode = True
            session.paused = True
            session.control_owner = 'unknown'
            session.control_state = 'taking_over'
            session.takeover_epoch += 1
            session.screen_shared = False
            session.screen_share_epoch += 1
            session.perception_cancelled.set()
            errors: list[str] = []
            receipt: dict[str, Any] = {'broker_blocked': False, 'host_input_revoked': False}
            session.takeover_receipt = receipt
            # Persist the hold before calling any external authority. Even if
            # storage fails, continue to stop/revoke and report uncertainty.
            try:
                self._persist_session(session, required=True)
            except (sqlite3.Error, ValueError):
                errors.append('manual_latch_persistence_failed')
            try:
                broker = self._broker()
                if broker is None:
                    raise ValueError('authorization_broker_required')
                context = self._permission_context(session)
                before = broker.status(session.conversation_id, **context)
                if before.get('active'):
                    paused = broker.pause(session.conversation_id, **context)
                    receipt['broker_blocked'] = paused.get('paused') is True
                    receipt['broker_pause_applied'] = receipt['broker_blocked']
                else:
                    receipt['broker_blocked'] = before.get('active') is False
                    receipt['broker_pause_applied'] = False
                if not receipt['broker_blocked']:
                    errors.append('broker_pause_not_confirmed')
            except Exception:
                errors.append('broker_pause_failed')
            # Reuse real operation cancellation, intent/generation invalidation
            # and output interruption; an uncertain command remains attached.
            try:
                interrupted = self._control_manual_barge_in(session, {'type': 'barge_in'})
                receipt['cancelled_operations'] = interrupted['cancelled_operations']
                if not interrupted.get('native_interrupted'):
                    errors.append('native_interruption_not_confirmed')
                self._control_audio_stop(session)
            except Exception:
                errors.append('live_interruption_failed')
            if session.native_bridge is not None:
                try:
                    session.native_bridge.revoke_video()
                except Exception:
                    errors.append('native_video_revocation_failed')
            try:
                if self.host_input_revoker is None:
                    raise ValueError('host_input_guardian_required')
                revocation = self.host_input_revoker()
                fence = revocation.get('new_fencing_token')
                receipt['host_input_revoked'] = (revocation.get('status') == 'revoked'
                    and revocation.get('resource_type') == 'host_input'
                    and type(fence) is int and fence >= 1)
                if receipt['host_input_revoked']:
                    receipt['host_input_fencing_token'] = fence
                else:
                    errors.append('host_input_revocation_not_confirmed')
            except Exception:
                errors.append('host_input_revocation_failed')
            pending = bool(session.active_operation)
            receipt['cancellation_pending'] = pending
            receipt['errors'] = errors
            session.takeover_receipt = receipt
            complete = receipt['broker_blocked'] and receipt['host_input_revoked'] and not errors and not pending
            session.control_state = 'manual' if complete else 'attention_required'
            session.control_owner = 'user' if complete else 'unknown'
            session.state = 'interrupted'
            try:
                self._persist_session(session, required=True)
            except (sqlite3.Error, ValueError):
                errors.append('takeover_receipt_persistence_failed')
                complete = False
                session.control_state = 'attention_required'
                session.control_owner = 'unknown'
            self._emit(session, 'control.state', {'manual_mode': True, 'control_owner': session.control_owner,
                'state': session.control_state, 'takeover_epoch': session.takeover_epoch,
                'cancellation_pending': pending, 'receipt': receipt})
            self._persist_session(session)
            return {'ok': complete, 'manual_mode': True, 'control_owner': session.control_owner,
                    'state': session.control_state, 'takeover_epoch': session.takeover_epoch,
                    'generation': session.generation, 'cancellation_pending': pending, 'receipt': copy.deepcopy(receipt)}

    def _control_release(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        if (set(message) != {'type', 'owner_confirmed', 'takeover_epoch', 'generation'}
                or message.get('owner_confirmed') is not True
                or type(message.get('takeover_epoch')) is not int
                or type(message.get('generation')) is not int):
            raise ValueError('La liberación requiere confirmación del propietario, takeover_epoch y generation enteros.')
        with self._lock:
            if (session.closed or not session.manual_mode or message['takeover_epoch'] != session.takeover_epoch
                    or message['generation'] != session.generation):
                return {'ok': False, 'reason': 'stale_owner_release', 'manual_mode': session.manual_mode}
            if (session.active_operation or not session.takeover_receipt.get('host_input_revoked')
                    or not session.takeover_receipt.get('broker_blocked')
                    or session.takeover_receipt.get('errors')):
                return {'ok': False, 'reason': 'takeover_reconciliation_required', 'manual_mode': True,
                        'cancellation_pending': bool(session.active_operation)}
            try:
                broker = self._broker()
                if broker is None:
                    raise ValueError('authorization_broker_required')
                resumed = broker.resume(session.conversation_id, **self._permission_context(session))
                if resumed.get('active') is not True or resumed.get('paused') is not False:
                    raise ValueError('broker_resume_not_confirmed')
            except Exception:
                session.control_state = 'attention_required'
                session.control_owner = 'unknown'
                self._persist_session(session)
                return {'ok': False, 'reason': 'broker_resume_failed', 'manual_mode': True,
                        'cancellation_pending': False}
            session.manual_mode = False
            session.paused = False
            session.generation += 1
            # Delegation is eligible again; this is not a physical input lease
            # and does not restart/replay any interrupted command or microphone.
            session.control_owner = 'waiting_approval'
            session.control_state = 'waiting_approval'
            session.takeover_receipt = {}
            self._emit(session, 'control.state', {'manual_mode': False, 'control_owner': session.control_owner,
                       'state': session.control_state, 'takeover_epoch': session.takeover_epoch,
                       'physical_control': 'NOT_VERIFIED', 'commands_resumed': False})
            self._persist_session(session)
            return {'ok': True, 'manual_mode': False, 'control_owner': session.control_owner,
                    'state': session.control_state, 'generation': session.generation, 'commands_resumed': False}

    def _control_context(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        context = message.get('context')
        if not isinstance(context, dict):
            raise ValueError('context.update requiere context objeto.')
        encoded = json.dumps(context, ensure_ascii=False)
        if len(encoded.encode('utf-8')) > MAX_CONTEXT_BYTES:
            raise ValueError('Contexto LIVE demasiado grande.')
        allowed = {'current_window', 'window_candidates', 'ax_elements', 'point', 'grounded_target',
                   'last_scroll_direction', 'scroll_context', 'perception'}
        with self._lock:
            for key in allowed & set(context):
                value = context[key]
                if key == 'current_window':
                    if value is not None and not isinstance(value, dict):
                        raise ValueError('current_window debe ser objeto o null.')
                    if isinstance(value, dict) and len(json.dumps(value)) > 8000:
                        raise ValueError('current_window demasiado grande.')
                elif key == 'window_candidates':
                    if not isinstance(value, list) or len(value) > 24:
                        raise ValueError('window_candidates debe ser una lista acotada.')
                    value = [v for v in value if isinstance(v, dict)][:24]
                elif key == 'ax_elements':
                    if not isinstance(value, list) or len(value) > 64:
                        raise ValueError('ax_elements debe ser una lista acotada (máx. 64).')
                    value = [v for v in value if isinstance(v, dict)][:64]
                elif key == 'point':
                    if value is not None:
                        if not isinstance(value, dict) or type(value.get('x')) not in (int, float) or type(value.get('y')) not in (int, float):
                            raise ValueError('point requiere x/y numéricos.')
                        if not (0 <= float(value.get('confidence', 1.0)) <= 1.0):
                            raise ValueError('point.confidence debe estar entre 0 y 1.')
                elif key == 'last_scroll_direction':
                    if value is not None and value not in ('up', 'down'):
                        raise ValueError('last_scroll_direction inválido.')
                session.context[key] = copy.deepcopy(value)
            self._emit(session, 'context_updated', {'keys': sorted(allowed & set(context)),
                                                    'context_keys': sorted(k for k, v in session.context.items() if v not in (None, [], False))})
            return {'ok': True, 'keys': sorted(allowed & set(context))}

    def _control_perception_mode(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        mode = message.get('mode')
        if mode not in PERCEPTION_FPS:
            raise ValueError('Modo de percepción inválido (rest/interaction/action).')
        with self._lock:
            session.perception_mode = mode
            session.perception_next_due = 0.0
            self._emit(session, 'perception.mode', {'mode': mode, 'target_fps': PERCEPTION_FPS[mode]})
        return {'ok': True, 'mode': mode, 'target_fps': PERCEPTION_FPS[mode]}

    def _control_perception_frame(self, session: LiveSession, message: dict[str, Any]) -> dict[str, Any]:
        frame = message.get('frame')
        if not isinstance(frame, dict):
            raise ValueError('perception.frame inválido.')
        return self._record_perception(session, frame, source='client')

    def _control_tool_fragment(self, session: LiveSession, message: dict[str, Any], *,
                               _expected_generation: int | None = None,
                               _cancelled: threading.Event | None = None) -> dict[str, Any]:
        event = {key: message.get(key) for key in ('call_id', 'tool', 'arguments_fragment', 'arguments',
                                                   'arguments_complete', 'final', 'fragment_offset',
                                                   'fragment_attempt') if key in message}
        with self._lock:
            if (session.closed
                    or (_expected_generation is not None and session.generation != _expected_generation)
                    or (_cancelled is not None and _cancelled.is_set())):
                return {'ok': False, 'ignored': 'stale_control_generation'}
            result = session.tool_buffer.accept(event)
            if result.get('state') == 'ready':
                call = result['call']
                session.pending_tools.append(call)
                self._emit(session, 'tool_call_ready', {'call_id': call['call_id'], 'tool': call['tool'],
                                                        'arguments': call['arguments'], 'risk': call['risk']})
                return self._execute_tool_call(session, call)
            if result.get('state') == 'rejected':
                self._emit(session, 'tool_call_rejected', {'call_id': result.get('call_id'),
                                                           'reason': result.get('reason'),
                                                           'errors': result.get('errors') or []})
            else:
                self._emit(session, 'tool_call_buffering', {'call_id': result.get('call_id'),
                                                            'buffered_chars': result.get('buffered_chars', 0)})
            return result

    # ------------------------------------------------------------------
    # Audio ingestion
    # ------------------------------------------------------------------
    def _discard_utterance(self, session: LiveSession) -> None:
        """Invalidate cancelled audio before a late decoder can publish its result."""
        self._cancel_asr(session)
        if session.utterance is not None:
            session.utterance['cancelled'] = True
        session.utterance = None
        session.pcm_remainder = b''
        session.vad.reset(keep_noise=True)

    def _cancel_asr(self, session: LiveSession) -> None:
        request_id = session.asr_request_id
        session.asr_inflight = False
        session.asr_kind = None
        session.asr_utterance_id = None
        session.asr_request_id = None
        session.final_pending = False
        if request_id and self.transcription is not None and hasattr(self.transcription, 'cancel'):
            try:
                self.transcription.cancel(request_id)
            except Exception:
                pass

    def handle_audio(self, live_session_id: str, data: bytes | dict[str, Any]) -> dict[str, Any]:
        started = self.clock()
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                raise ValueError('Sesión LIVE inexistente o cerrada.')
            if not session.audio_active:
                return {'accepted': False, 'reason': 'audio_not_started'}
            try:
                frame = proto.unpack_frame(data) if isinstance(data, (bytes, bytearray, memoryview)) else dict(data)
            except ValueError as exc:
                self.metric('audio_frame_rejected', 0.0)
                self._emit(session, 'audio.error', {'message': str(exc)[:160]})
                return {'accepted': False, 'reason': 'invalid_frame'}
            try:
                seq = int(frame['seq'])
                rate = int(frame['sample_rate'])
                pcm = bytes(frame['pcm'])
                capture_ms = float(frame.get('capture_mono_ms') or 0.0)
            except (KeyError, TypeError, ValueError):
                self.metric('audio_frame_rejected', 0.0)
                return {'accepted': False, 'reason': 'invalid_frame'}
            if session.last_seq is not None:
                if seq <= session.last_seq:
                    session.audio_duplicates += 1
                    return {'accepted': False, 'reason': 'duplicate_or_older'}
                if seq - session.last_seq > 200:
                    session.audio_out_of_order += 1
            session.last_seq = seq
            session.last_capture_mono_ms = capture_ms
            session.sample_rate = rate
            first_frame = session.audio_capture_frames == 0
            session.audio_frames += 1
            session.audio_capture_frames += 1
            if first_frame:
                self._emit_readiness(session, 'mic_first_frame')
            if rate != proto.SAMPLE_RATE:
                pcm = proto.resample_pcm16(pcm, rate, proto.SAMPLE_RATE)
            # Normalize arbitrary client chunks into 320-sample (20 ms) frames.
            pcm = session.pcm_remainder + pcm
            frames: list[bytes] = []
            while len(pcm) >= proto.FRAME_BYTES:
                frames.append(pcm[:proto.FRAME_BYTES])
                pcm = pcm[proto.FRAME_BYTES:]
            session.pcm_remainder = pcm
            now = self.clock()
            for chunk in frames[:8]:  # bounded work per socket message
                rms = proto.rms_pcm16(chunk)
                session.ring.append(chunk, seq=seq, t=now, rms=rms)
                native_bridge = session.native_bridge if self._native_active(session) else None
                if native_bridge is not None:
                    if session.paused or session.emergency_stopped:
                        continue
                    try:
                        sent = native_bridge.send_audio(chunk)
                        if not sent.get('sent'):
                            session.metrics_local['native_audio_dropped'] = \
                                int(session.metrics_local.get('native_audio_dropped') or 0) + 1
                    except Exception as exc:
                        session.metrics_local['native_audio_errors'] = \
                            int(session.metrics_local.get('native_audio_errors') or 0) + 1
                        self._emit(session, 'native.audio_error', {'error': type(exc).__name__})
                    continue
                tts_guard = session.tts_active and not session.duplex_degraded
                if session.tts_active and session.duplex_degraded:
                    # Safe degradation: while TTS plays and AEC is unconfirmed,
                    # do not let speaker output trigger automatic barge-in.
                    continue
                events = session.vad.feed(rms, t=now, seq=seq, tts_active=tts_guard,
                                          sample_rate=rate)
                started_here = False
                for event in events:
                    if event['event'] == 'speech_started':
                        started_here = True
                        self._on_speech_started(session, event, chunk, now)
                    elif event['event'] == 'speech_paused':
                        self._on_speech_paused(session, event, now)
                    elif event['event'] == 'speech_resumed':
                        if session.utterance is not None:
                            self._invalidate_early(session, session.utterance, 'speech_resumed')
                        self._emit(session, 'speech_resumed', {'gap_ms': event.get('gap_ms'),
                                                               'extended': event.get('extended')})
                    elif event['event'] == 'speech_ended':
                        self._on_speech_ended(session, event, now)
                    elif event['event'] == 'vad_ready':
                        self._emit(session, 'vad.ready', {'noise_floor': event.get('noise_floor'),
                                                          'threshold': event.get('threshold')})
                if session.vad.speaking and session.utterance is not None and not started_here:
                    session.utterance['pcm'].extend(chunk)
                    session.utterance['frames'] += 1
                    # A soft last word or resumed sound after the early snapshot
                    # means the paused transcript may be incomplete: discard it.
                    if ((session.utterance.get('early_request_id') or session.utterance.get('early_waiting'))
                            and rms > max(0.0025, session.vad.noise_floor * 2.0)):
                        self._invalidate_early(session, session.utterance, 'post_pause_sound')
                elif session.vad.speaking and session.utterance is not None and started_here:
                    pass  # pre-roll snapshot already contains the current frame
                if session.vad.speaking and session.utterance is not None:
                    self._maybe_schedule_partial(session, now)
            self.metric('audio_frame_ingest_ms', (self.clock() - started) * 1000.0)
            return {'accepted': True, 'frames': len(frames), 'seq': seq}

    def _on_speech_started(self, session: LiveSession, event: dict[str, Any], current_chunk: bytes, now: float) -> None:
        # He took a breath and went on before the first part was decoded: both parts are one sentence, none is thrown away.
        owed = session.utterance
        if not (owed and owed.get('speech_ended_at') and not owed['cancelled'] and not event.get('during_tts')
                and len(owed['pcm']) < proto.SAMPLE_RATE * 2 * 20):
            owed = None
        else:
            self._cancel_asr(session)
        session.utterance_counter += 1
        utterance_id = f'utt-{session.utterance_counter}'
        tracker_utterance = utterance_id
        session.tracker.reset(tracker_utterance)
        session.last_partial_text = ''
        session.last_stable_text = ''
        session.last_asr_bytes = 0
        session.last_partial_request_at = 0.0
        # Over AXX's own voice the echo filter muffles his first syllables, so speech is noticed late: reach further back.
        over_voice = event.get('during_tts') or now - session.voice_cut_at < 1
        pre_roll = session.ring.pre_roll(proto.PRE_ROLL_FRAMES * (2 if over_voice else 1))
        pcm = bytearray()
        for frame in pre_roll:
            pcm.extend(frame['pcm'])
        if not pre_roll:
            pcm.extend(current_chunk)
        if owed:
            pcm = owed['pcm'] + pcm
        barge_in = bool(event.get('during_tts') and session.tts_active)
        utterance = {
            'id': utterance_id, 'pcm': pcm, 'frames': max(1, len(pre_roll)), 'started_at': now,
            'first_voice_at': now - (event.get('vad_latency_ms') or 0) / 1000.0,
            'barge_in': barge_in, 'during_tts_generation': session.tts_generation if barge_in else None,
            'tts_snapshot': {'text': session.tts_text, 'phrases': list(session.tts_phrases),
                             'heard': session.tts_heard, 'generation': session.tts_generation} if barge_in else None,
            'paused_speculative': False, 'cancelled': False, 'classification': None,
            'intent_revision_at_start': session.intent_revision, 'generation_at_start': session.generation,
            'first_partial_emitted': False, 'finalized': False, 'pre_roll_frames': len(pre_roll),
            'last_asr_text': '', 'pause_count': 0,
            'early_request_id': None, 'early_text': None, 'early_asr_ms': 0.0,
            'early_valid': False, 'early_bytes': None, 'early_paused_at': None,
            'early_discarded': 0, 'early_reused': False, 'early_waiting': False,
        }
        if owed:
            utterance.update({key: owed[key] for key in ('first_voice_at', 'barge_in', 'during_tts_generation', 'tts_snapshot')}, joined=True)
            if owed['barge_in'] and session.barge_in_pending:
                session.barge_in_pending['utterance_id'] = utterance_id
        session.utterance = utterance
        turn_id = self.turn_tracer.start_turn(session.live_session_id, source='voice')
        utterance['turn_id'] = turn_id
        self.turn_tracer.mark(session.live_session_id, 'speech.started', turn_id=turn_id)
        self.turn_tracer.mark(session.live_session_id, 'audio.first_frame', turn_id=turn_id)
        if barge_in:
            self.turn_tracer.mark(session.live_session_id, 'interruption.detected', turn_id=turn_id, meta={'source': 'vad_double_talk'})
            self._begin_barge_in(session, utterance, event, now)
            # This turn owns the generation created by its own interruption.
            # Later cancellations must still invalidate its decoder callbacks.
            utterance['generation_at_start'] = session.generation
            utterance['barge_in'] = True
            utterance['during_tts_generation'] = event.get('_tts_generation') or utterance['during_tts_generation']
        else:
            session.state = 'listening'
        session.vad.set_partial_text('')
        self.metric('speech_start_vad_ms', float(event.get('vad_latency_ms') or 0.0))
        self._presence.attention(session.presence_session_id, mode='listening', human_speaking=True,
                                 tts_playing=session.tts_active)
        if self.model_warmer is not None and not self._native_active(session):
            threading.Thread(target=self._warm_model, args=(session,), name='axx-live-model-warm', daemon=True).start()
        self._emit(session, 'speech_started', {
            'utterance_id': utterance_id, 'during_tts': barge_in,
            'pre_roll_ms': len(pre_roll) * proto.FRAME_MS, 'pre_roll_frames': len(pre_roll),
            'vad_latency_ms': event.get('vad_latency_ms'), 'rms': event.get('rms'),
            'threshold': event.get('threshold'), 'tts_generation': utterance['during_tts_generation'],
        })

    def _begin_barge_in(self, session: LiveSession, utterance: dict[str, Any], event: dict[str, Any], now: float) -> None:
        old_generation = session.tts_generation
        old_text = session.tts_text
        old_phrases = list(session.tts_phrases)
        heard = session.tts_heard
        session.tts_active = False
        session.tts_generation += 1
        session.generation += 1
        session.intent_revision += 1
        session.barge_in_count += 1
        session.barge_in_event_at = now
        session.state = 'interrupted'
        session.barge_in_pending = {
            'utterance_id': utterance['id'],
            'tts_generation': old_generation, 'text': old_text, 'phrases': old_phrases,
            'heard': heard, 'detected_at': now, 'event': event,
            'remaining_text': self._remaining_unheard(old_text, old_phrases, heard),
        }
        utterance['during_tts_generation'] = old_generation
        utterance['tts_snapshot'] = {'text': old_text, 'phrases': old_phrases, 'heard': heard,
                                     'generation': old_generation}
        self._invalidate_prepared(session, reason='barge_in_voice')
        self._presence.attention(session.presence_session_id, mode='interrupted', tts_playing=False)
        self._emit(session, 'barge_in_detected', {
            'detection': 'vad_double_talk', 'tts_generation': old_generation,
            'during_tts': True, 'target_attenuation_ms': 50, 'target_stop_ms': 150,
            'double_talk': True})
        self._emit(session, 'tts_stop', {
            'tts_generation': old_generation, 'reason': 'barge_in_voice',
            'generation': session.generation, 'target_ms': 150,
            'heard_preserved': heard, 'queue_cleared': True,
            'remaining_unheard': session.barge_in_pending['remaining_text']})
        # Server-side VAD onset -> emitted stop signal. The client-reported
        # tts_stop_latency_ms acknowledgement remains a separate metric.
        onset = utterance.get('first_voice_at')
        signal_started_at = (float(onset) if isinstance(onset, (int, float)) and math.isfinite(onset)
                             else now)
        self.metric('barge_in_signal_ms', max(0.0, (self.clock() - signal_started_at) * 1000.0))
        # Cancellation of an in-flight action is deferred until the interruption
        # is classified (BACKCHANNEL must not cancel verified work).  Planning
        # and prepared actions are already invalidated above.

    @staticmethod
    def _remaining_unheard(text: str, phrases: list[str], heard: str) -> str:
        if not text:
            return ''
        heard = (heard or '').strip()
        if not heard:
            return text
        if text.startswith(heard):
            return text[len(heard):].lstrip()
        return ' '.join(p for p in phrases if p not in heard).strip()

    def _on_speech_paused(self, session: LiveSession, event: dict[str, Any], now: float) -> None:
        utterance = session.utterance
        if not utterance:
            return
        utterance['pause_count'] += 1
        utterance['paused_speculative'] = True
        utterance['speech_paused_at'] = now
        self._presence.attention(session.presence_session_id, mode='understanding', human_speaking=False,
                                 tts_playing=session.tts_active)
        self._emit(session, 'speech_paused', {
            'utterance_id': utterance['id'], 'speculative': True,
            'gap_ms': event.get('gap_ms'), 'extended': bool(event.get('extended')),
            'incomplete_tail': bool(event.get('incomplete_tail')),
            'endpoint_ms': event.get('endpoint_ms') or session.vad.endpoint_ms,
            'stable_text': ' '.join(session.tracker.stable_tokens),
            'provisional_text': _provisional_suffix(session.tracker),
        })
        # Speculative endpoint triggers an immediate partial decode so a
        # complete stable intent can be prepared/ready before full closure.
        # When enabled, that same snapshot is promoted to final if no further
        # sound arrives before the endpoint, avoiding a second full decode.
        # No gastar una decodificación especulativa en ruido de menos de 200 ms
        # ni mientras otra ASR sigue en vuelo; el final completo decide igual.
        enough_speech = len(utterance['pcm']) >= proto.FRAME_BYTES * 10
        if not enough_speech:
            return
        if self.early_transcript_reuse and not utterance.get('early_request_id'):
            utterance['early_waiting'] = True
            request_id = self._schedule_partial(session, now, force=True)
            if request_id:
                utterance.update({
                    'early_request_id': request_id, 'early_text': None, 'early_asr_ms': 0.0,
                    'early_valid': True, 'early_bytes': len(utterance['pcm']),
                    'early_paused_at': now, 'early_reused': False, 'early_waiting': False,
                })
        elif not utterance.get('early_request_id'):
            self._schedule_partial(session, now, force=True)

    def _invalidate_early(self, session: LiveSession, utterance: dict[str, Any], reason: str) -> None:
        if not (utterance.get('early_request_id') or utterance.get('early_valid') or utterance.get('early_waiting')):
            return
        had_candidate = bool(utterance.get('early_valid') or utterance.get('early_text'))
        utterance.update({'early_request_id': None, 'early_text': None, 'early_asr_ms': 0.0,
                          'early_valid': False, 'early_bytes': None, 'early_waiting': False})
        if had_candidate:
            utterance['early_discarded'] = int(utterance.get('early_discarded') or 0) + 1
            self._emit(session, 'early_transcript_discarded', {
                'utterance_id': utterance.get('id'), 'reason': reason})

    def _use_early_final(self, session: LiveSession, utterance: dict[str, Any], text: str,
                         asr_ms: float, first_voice_at: float) -> dict[str, Any]:
        session.final_pending = False
        session.asr_inflight = False
        session.asr_kind = None
        session.asr_request_id = None
        session.asr_utterance_id = None
        utterance['early_reused'] = True
        self._emit(session, 'early_transcript_reused', {
            'utterance_id': utterance['id'], 'text': text,
            'asr_ms': round(float(asr_ms or 0.0), 3), 'source': 'speech_paused'})
        return self._process_final(session, utterance, text, asr_ms, first_voice_at, early_reused=True)

    def _complete_early_final(self, live_session_id: str, utterance_id: str, generation: int,
                              text: str, asr_ms: float, first_voice_at: float) -> None:
        try:
            decision = None
            if self._ensure_systemone() is not None:
                with self._lock:
                    snapshot_session = self._sessions.get(live_session_id)
                    if (not snapshot_session or snapshot_session.closed
                            or snapshot_session.asr_kind != 'final'
                            or snapshot_session.asr_utterance_id != utterance_id
                            or snapshot_session.generation != generation):
                        return
                    state = {'active_tts': bool(snapshot_session.tts_active),
                             'engine': (snapshot_session.profile.get('engine') or {}).get('mode', 'hybrid')}
                # Network/CPU call runs outside the service lock, off the audio thread.
                decision = self._systemone_advisory(snapshot_session, 'semantic_endpoint', text, state=state)
            incomplete = bool(decision and decision.get('ok') and decision.get('route') == 'auto'
                              and isinstance(decision.get('primary'), dict)
                              and decision['primary'].get('complete') is False)
            with self._lock:
                session = self._sessions.get(live_session_id)
                if not session or session.closed:
                    return
                if session.asr_kind != 'final' or session.asr_utterance_id != utterance_id:
                    return
                session.asr_inflight = False
                session.asr_kind = None
                session.asr_request_id = None
                session.asr_utterance_id = None
                utterance = session.utterance
                if (not utterance or utterance.get('id') != utterance_id
                        or utterance.get('cancelled') or generation != session.generation):
                    return
                if not (utterance.get('early_valid') and utterance.get('early_text')):
                    if session.final_pending and not session.vad.speaking:
                        self._schedule_final(session, self.clock())
                    return
                if incomplete:
                    self._emit(session, 'semantic_endpoint_incomplete', {
                        'utterance_id': utterance_id, 'reason': 'systemone_incomplete',
                        'decision': decision.get('decision'), 'confidence': decision.get('confidence'),
                        'advisory_only': True, 'reflex_priority': True})
                    self._invalidate_early(session, utterance, 'systemone_incomplete')
                    if not session.vad.speaking:
                        self._schedule_final(session, self.clock())
                    elif session.final_pending:
                        pass
                    return
                self._use_early_final(session, utterance, text, asr_ms, first_voice_at)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('LIVE early transcript finalization failed')
            try:
                with self._lock:
                    session = self._sessions.get(live_session_id)
                    if session is not None and session.utterance is not None and session.utterance.get('id') == utterance_id:
                        session.asr_inflight = False
                        session.asr_kind = None
                        session.asr_request_id = None
                        session.asr_utterance_id = None
                        if session.final_pending and not session.vad.speaking:
                            self._schedule_final(session, self.clock())
            except Exception:
                pass

    def _on_speech_ended(self, session: LiveSession, event: dict[str, Any], now: float) -> None:
        utterance = session.utterance
        if not utterance:
            return
        utterance['speech_ended_at'] = now
        utterance['speech_end_seq'] = event.get('seq')
        self.turn_tracer.mark(session.live_session_id, 'speech.ended', turn_id=utterance.get('turn_id'))
        session.state = 'understanding'
        self._presence.attention(session.presence_session_id, mode='understanding', human_speaking=False,
                                 tts_playing=session.tts_active)
        self._emit(session, 'speech_ended', {
            'utterance_id': utterance['id'], 'reason': event.get('reason'),
            'gap_ms': event.get('gap_ms'), 'duration_ms': event.get('duration_ms'),
            'trailing_incomplete': bool(event.get('trailing_incomplete')),
            'during_tts': bool(utterance.get('barge_in')),
            'utterance_audio_ms': round(len(utterance['pcm']) / (proto.SAMPLE_RATE * 2) * 1000.0, 1),
            'stable_prefix': ' '.join(session.tracker.stable_tokens),
            'partial_text': session.last_partial_text,
        })
        if len(utterance['pcm']) < proto.FRAME_BYTES * 5:
            # Chasquidos/ruido muy corto: no despertar Whisper ni penalizar latencia.
            session.utterance = None
            session.barge_in_pending = None
            if not session.paused and not session.emergency_stopped:
                session.state = 'listening' if session.audio_active else 'idle'
                if session.audio_active:
                    self._emit(session, 'listening_resumed', {'reason': 'too_short'})
            return
        if (self.early_transcript_reuse and utterance.get('early_valid')
                and utterance.get('early_text') and not session.asr_inflight):
            # Promote the paused snapshot off the audio thread (no second decode).
            session.final_pending = False
            session.asr_inflight = True
            session.asr_kind = 'final'
            session.asr_utterance_id = utterance['id']
            session.asr_request_id = None
            utterance['final_asr_requested_at'] = now
            self._asr_executor.submit(
                self._complete_early_final, session.live_session_id, utterance['id'],
                utterance['generation_at_start'], str(utterance['early_text']),
                float(utterance.get('early_asr_ms') or 0.0), float(utterance['first_voice_at']))
        elif session.asr_inflight:
            session.final_pending = True
        else:
            self._schedule_final(session, now)

    def _maybe_schedule_partial(self, session: LiveSession, now: float) -> None:
        utterance = session.utterance
        if not utterance or utterance['cancelled'] or session.final_pending or session.asr_inflight:
            return
        if utterance.get('early_valid') and utterance.get('early_text'):
            return  # paused snapshot already covers all speech so far
        if session.paused or session.emergency_stopped:
            return
        audio_bytes = len(utterance['pcm'])
        if audio_bytes < proto.FRAME_BYTES * 10:  # at least ~200 ms of speech
            return
        # A decode cannot be interrupted: on a slow PC a glance at a short order would delay the full one by that long.
        if self._asr_decode_ms > SLOW_DECODE_MS and audio_bytes < LONG_SPEECH_BYTES:
            return
        if audio_bytes - session.last_asr_bytes < proto.FRAME_BYTES * 6 and now - session.last_partial_request_at < 0.35:
            return
        if now - session.last_partial_request_at < 0.28:
            return
        self._schedule_partial(session, now, force=False)

    def _schedule_partial(self, session: LiveSession, now: float, *, force: bool = False) -> str | None:
        utterance = session.utterance
        if not utterance or utterance['cancelled'] or session.asr_inflight or session.asr_utterance_id == utterance['id'] and session.asr_kind == 'final':
            return None
        if session.paused or session.emergency_stopped:
            return None
        if not force and len(utterance['pcm']) < proto.FRAME_BYTES * 10:
            return None
        if len(utterance['pcm']) > proto.SAMPLE_RATE * 2 * 32:
            # Bound audio size well below ASR limit (60 s is allowed, 30 s here).
            return None
        session.asr_inflight = True
        session.asr_kind = 'partial'
        session.asr_utterance_id = utterance['id']
        session.last_partial_request_at = now
        session.last_asr_bytes = len(utterance['pcm'])
        request_id = 'live-p-' + uuid.uuid4().hex[:20]
        session.asr_request_id = request_id
        pcm = bytes(utterance['pcm'])
        self._asr_executor.submit(self._run_asr, session.live_session_id, utterance['id'],
                                  utterance['generation_at_start'], pcm, 'partial', request_id,
                                  now, utterance['first_voice_at'])
        return request_id

    def _schedule_final(self, session: LiveSession, now: float) -> None:
        utterance = session.utterance
        if not utterance or utterance['cancelled'] or session.asr_kind == 'final' and session.asr_utterance_id == utterance['id']:
            return
        session.final_pending = False
        session.asr_inflight = True
        session.asr_kind = 'final'
        session.asr_utterance_id = utterance['id']
        session.last_asr_bytes = len(utterance['pcm'])
        request_id = 'live-f-' + uuid.uuid4().hex[:20]
        session.asr_request_id = request_id
        pcm = bytes(utterance['pcm'])
        utterance['final_asr_requested_at'] = now
        self._asr_executor.submit(self._run_asr, session.live_session_id, utterance['id'],
                                  utterance['generation_at_start'], pcm, 'final', request_id,
                                  now, utterance['first_voice_at'])

    def _run_asr(self, live_session_id: str, utterance_id: str, generation: int, pcm: bytes,
                 kind: str, request_id: str, requested_at: float, first_voice_at: float) -> None:
        started = self.clock()
        self._last_asr_activity = started
        self._asr_released = False
        text = ''
        error = None
        if self.transcription is None:
            error = ('NOT_AVAILABLE', 'El servicio de transcripción local no está disponible.')
        elif not self._asr_request_current(live_session_id, request_id):
            # Pause, interrupt or a newer utterance already replaced this request
            # while it waited in the single-thread executor: never spend a decode.
            error = ('CANCELLED', 'Transcripción descartada: la orden ya no está vigente.')
        else:
            try:
                wav = proto.pcm16_to_wav(pcm, proto.SAMPLE_RATE)
                payload = {
                    'audio_base64': base64.b64encode(wav).decode('ascii'), 'mime': 'audio/wav',
                    'language': 'es', 'task': 'transcribe', 'request_id': request_id,
                }
                result = self.transcription.transcribe(payload)
                if isinstance(result, dict):
                    text = str(result.get('text') or '').strip()
                else:
                    error = ('INVALID_RESPONSE', 'Respuesta de transcripción inválida.')
            except Exception as exc:
                code = getattr(exc, 'code', None) or type(exc).__name__
                error = (str(code), str(exc)[:240])
        asr_ms = (self.clock() - started) * 1000.0
        self._last_asr_activity = self.clock()
        if text:
            self._asr_decode_ms = asr_ms if not self._asr_decode_ms else 0.7 * self._asr_decode_ms + 0.3 * asr_ms
        try:
            self._on_asr_done(live_session_id, utterance_id, generation, kind, request_id, text,
                              error, asr_ms, requested_at, first_voice_at)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception('LIVE ASR callback failed: %s', type(exc).__name__)
            try:
                with self._lock:
                    session = self._sessions.get(live_session_id)
                    if session is not None:
                        session.asr_inflight = False
                        session.asr_kind = None
                        session.asr_request_id = None
                        if session.final_pending and session.utterance is not None and not session.vad.speaking:
                            self._schedule_final(session, self.clock())
            except Exception:
                pass

    def _asr_request_current(self, live_session_id: str, request_id: str) -> bool:
        with self._lock:
            session = self._sessions.get(live_session_id)
            return bool(session and not session.closed and session.asr_request_id == request_id)

    def _on_asr_done(self, live_session_id: str, utterance_id: str, generation: int, kind: str,
                     request_id: str, text: str, error: Any, asr_ms: float,
                     requested_at: float, first_voice_at: float) -> None:
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                return
            if session.asr_request_id != request_id:
                return  # stale or cancelled ASR request: ignore without touching newer work
            session.asr_inflight = False
            session.asr_kind = None
            session.asr_request_id = None
            utterance = session.utterance
            if not utterance or utterance['id'] != utterance_id or utterance['cancelled']:
                return
            if generation != session.generation:
                return  # a pause, manual interrupt or newer turn invalidated this decode
            if error:
                code, message = error
                if code in ('BUSY',):
                    session.asr_inflight = False
                    session.asr_kind = None
                    session.asr_request_id = None
                    if session.final_pending:
                        self._schedule_final(session, self.clock())
                    return
                if code in ('CANCELLED', 'DEADLINE_EXCEEDED'):
                    session.asr_inflight = False
                    session.asr_kind = None
                    session.asr_request_id = None
                    return
                if kind == 'final':
                    session.asr_inflight = False
                    session.asr_kind = None
                    session.asr_request_id = None
                    session.last_error = message
                    self._emit(session, 'asr_error', {'utterance_id': utterance_id, 'code': code,
                                                      'message': message, 'final': True})
                    session.utterance = None
                    if not session.paused and not session.emergency_stopped:
                        session.state = 'listening' if session.audio_active else 'idle'
                else:
                    session.asr_inflight = False
                    session.asr_kind = None
                    session.asr_request_id = None
                    if session.final_pending and not session.vad.speaking:
                        self._schedule_final(session, self.clock())
                return
            if kind == 'partial':
                session.asr_inflight = False
                session.asr_kind = None
                session.asr_request_id = None
                self.metric('asr_partial_ms', asr_ms)
                if text:
                    self.turn_tracer.mark(session.live_session_id, 'asr.first_partial',
                                          turn_id=utterance.get('turn_id'),
                                          meta={'asr_ms': round(asr_ms, 2), 'model': session.asr_model})
                is_early = bool(self.early_transcript_reuse
                                and request_id == utterance.get('early_request_id'))
                if is_early:
                    if (not text and utterance.get('early_valid') and session.final_pending
                            and session.utterance is utterance and not session.vad.speaking):
                        # Room noise: this same audio already gave no words, so a second full decode only delays the owner's next order.
                        session.final_pending = False
                        self._process_final(session, utterance, '', asr_ms, first_voice_at)
                        return
                    if text and utterance.get('early_valid'):
                        utterance['early_text'] = text
                        utterance['early_asr_ms'] = asr_ms
                    else:
                        utterance['early_valid'] = False
                        utterance['early_text'] = None
                if (is_early and session.final_pending and utterance.get('early_valid')
                        and utterance.get('early_text') and session.utterance is utterance
                        and not session.vad.speaking):
                    session.final_pending = False
                    session.asr_inflight = True
                    session.asr_kind = 'final'
                    session.asr_utterance_id = utterance['id']
                    session.asr_request_id = None
                    utterance['final_asr_requested_at'] = self.clock()
                    self._asr_executor.submit(
                        self._complete_early_final, live_session_id, utterance['id'],
                        utterance['generation_at_start'], str(text), asr_ms, first_voice_at)
                    return
                if session.asr_utterance_id == utterance_id and generation == utterance['generation_at_start']:
                    self._process_partial(session, utterance, text, asr_ms, first_voice_at)
                if session.final_pending and session.utterance is utterance and not session.vad.speaking:
                    self._schedule_final(session, self.clock())
                elif (self.early_transcript_reuse and utterance.get('early_waiting')
                      and not utterance.get('early_request_id') and session.utterance is utterance
                      and session.vad.speaking and not session.paused and not session.emergency_stopped):
                    now = self.clock()
                    request_id = self._schedule_partial(session, now, force=True)
                    if request_id:
                        utterance.update({
                            'early_request_id': request_id, 'early_text': None, 'early_asr_ms': 0.0,
                            'early_valid': True, 'early_bytes': len(utterance['pcm']),
                            'early_paused_at': now, 'early_reused': False, 'early_waiting': False,
                        })
                elif (session.vad.speaking and session.utterance is utterance
                      and not (utterance.get('early_valid') and utterance.get('early_text'))):
                    now = self.clock()
                    if len(utterance['pcm']) - session.last_asr_bytes >= proto.FRAME_BYTES * 6:
                        self._maybe_schedule_partial(session, now)
            else:  # final
                session.asr_inflight = False
                session.asr_kind = None
                session.asr_request_id = None
                session.final_pending = False
                self.metric('asr_final_ms', asr_ms)
                if generation != utterance['generation_at_start'] and not utterance.get('barge_in'):
                    return
                self._process_final(session, utterance, text, asr_ms, first_voice_at)

    # ------------------------------------------------------------------
    # Transcript processing, preparation and execution
    # ------------------------------------------------------------------
    def _process_partial(self, session: LiveSession, utterance: dict[str, Any], text: str,
                         asr_ms: float, first_voice_at: float, *, emit_events: bool = True) -> dict[str, Any]:
        now = self.clock()
        update = session.tracker.update(text, final=False, now=now)
        self._sync_intent_revision(session, update)
        self._contextualize_update(session, update)
        session.last_partial_text = text
        session.vad.set_partial_text(text)
        utterance['last_asr_text'] = text
        latency = (now - first_voice_at) * 1000.0 if first_voice_at else 0.0
        if not utterance['first_partial_emitted'] and text:
            utterance['first_partial_emitted'] = True
            self.metric('first_partial_asr_ms', latency)
        self.metric('voice_to_partial_ms', latency)
        if emit_events:
            self._emit(session, 'transcript_partial', {
                'utterance_id': utterance['id'], 'stable_prefix': update['stable_text'],
                'provisional_suffix': update['provisional_text'], 'text': text,
                'intent_revision': update['intent_revision'], 'changed': update['changed'],
                'invalidated': update['invalidated'], 'asr_ms': round(asr_ms, 3),
                'latency_ms': round(latency, 3), 'executable': False,
                'analysis': update['analysis']})
            if update['stable_text'] and update['stable_text'] != session.last_stable_text:
                session.last_stable_text = update['stable_text']
                self._emit(session, 'transcript_stable', {
                    'utterance_id': utterance['id'], 'stable_prefix': update['stable_text'],
                    'provisional_suffix': update['provisional_text'],
                    'intent_revision': update['intent_revision'], 'partial': True})
        if update['changed'] and update['invalidated']:
            self._invalidate_prepared(session, reason='intent_changed', keep_revision=update['intent_revision'])
            if emit_events:
                self._emit(session, 'preparation_invalidated', {
                    'utterance_id': utterance['id'], 'reason': 'intent_changed',
                    'intent_revision': update['intent_revision'],
                    'text': update['text'], 'previous_text': update['analysis'].get('previous_text') or ''})
        semantic = update.get('semantic')
        if utterance.get('barge_in'):
            if emit_events and text:
                # Emergency/cancel markers remain immediate. Explicit correction
                # leads may also fence an active operation before final ASR; generic
                # speech is ambiguous and waits for final classification.
                hyp = proto.classify_interruption(text, active_kind='speaking')
                correction_lead = self._is_explicit_partial_correction(text, hyp) and not self._refuses(session, text)
                if (hyp['type'] in ('EMERGENCY_STOP', 'CANCEL_TASK', 'CANCEL_SESSION')
                        or correction_lead):
                    self._emit(session, 'interruption_hypothesis', {'type': hyp['type'], 'text': text})
                    self._apply_interruption(session, utterance, hyp, final=False)
            return update
        # A host action may be slow even while AXX is silent. Fence only an
        # explicit interruption. A partial never dispatches its replacement.
        if emit_events and (session.active_operation or utterance.get('silent_interrupt')):
            priority = None if self._refuses(session, text) else self.priority_text(text)
            if priority:
                if not utterance.get('silent_interrupt'):
                    self._interrupt_turn(session, utterance, priority, final=False)
                return update
        if update['analysis']['executable'] and update['preparable'] and isinstance(semantic, dict):
            # Prepare low-risk app/window actions during speech; never execute here.
            key = f"{update['intent_revision']}:{semantic.get('command_id')}:{semantic.get('action')}"
            existing = session.prepared_by_intent.get(key)
            if not existing or session.prepared.get(existing, {}).get('status') == 'invalidated':
                plan = self._prepare_action(session, utterance, semantic, update['stable_text'] or update['text'],
                                            partial=True, intent_revision=update['intent_revision'])
                if not plan:
                    return update
                if emit_events:
                    self._emit(session, 'intent_ready', {
                        'utterance_id': utterance['id'], 'intent_revision': update['intent_revision'],
                        'plan_id': plan['plan_id'], 'action': semantic.get('action'),
                        'command_id': plan.get('command_id'), 'partial': True,
                        'stable_prefix': update['stable_text'], 'provisional_suffix': update['provisional_text'],
                        'executable': False, 'prepared': plan.get('status') == 'prepared'})
            self._start_early(session, utterance, text)
        elif not update['analysis']['executable'] and update['analysis']['reason'] not in ('backchannel',):
            self._invalidate_prepared(session, reason='intent_invalid:' + str(update['analysis']['reason']))
        return update

    def _start_early(self, session: LiveSession, utterance: dict[str, Any], text: str) -> None:
        """Open the first thing the owner named while he is still saying the rest.

        Only something that opens or shows, named exactly, already followed by another order, heard the
        same twice in a row and with nothing being taken back. The final transcript never repeats it."""
        if self.action_executor is None or self._native_active(session) or session.manual_mode or session.active_operation:
            return
        clauses = proto.split_clauses(text)
        first = proto.plain(clauses[0]).strip(' .,!') if clauses else ''
        same = first and first == utterance.get('early_clause')
        utterance['early_clause'] = first if len(clauses) > 1 else None
        if len(clauses) < 2 or not same or utterance.get('committed') or proto.takes_back(text):
            return
        from backend.actions.desktop import opens_at_once
        semantic = self._resolve_reflex_timed(clauses[0], session.context)
        if semantic.get('kind') != 'reflex' or semantic.get('action') != 'open_app' or not opens_at_once(clauses[0]):
            return
        application = semantic['inputs']['application']
        if application in ('youtube', 'google') and re.match(r'(?:busca|b[uú]scame|pon|ponme|reproduce)\b', clauses[1], re.I):
            return  # The rest of the sentence decides the search: one page, not two.
        utterance['committed'], utterance['committed_app'] = first, application
        self._emit(session, 'early_action', {'utterance_id': utterance['id'], 'clause': clauses[0]})
        self._run_orders(session, utterance, [clauses[0]], session.intent_revision, quiet=True)

    def _already_started(self, session: LiveSession, utterance: dict[str, Any], clause: str) -> bool:
        """The final transcript may word it differently («abre el Spotify»): the same program is the same order."""
        if not utterance.get('committed'):
            return False
        if proto.plain(clause).strip(' .,!') == utterance['committed']:
            return True
        semantic = self._resolve_reflex_timed(clause, session.context)
        return semantic.get('action') == 'open_app' and (semantic.get('inputs') or {}).get('application') == utterance['committed_app']

    @staticmethod
    def _refuses(session: LiveSession, text: str) -> bool:
        ask = session.awaiting_yes
        return bool(ask) and not proto.stop_lead(text) and proto.yes_or_no(text, ask['clause'], ask['label']) is False

    def _drop_ask(self, session: LiveSession, *, expired: bool = False) -> None:
        """A question nobody can answer any more also leaves the screen: its «Sí, hazlo» would do nothing."""
        ask, session.awaiting_yes = session.awaiting_yes, None
        if ask:
            self._emit(session, 'permission_answered', {'approved': False, 'dropped': True, 'expired': expired, 'plan_id': ask['plan_id']})

    def _answer_to_ask(self, session: LiveSession, utterance: dict[str, Any], text: str) -> bool:
        """«sí» does the one thing AXX just asked about, «no» drops it, and any other order leaves it behind."""
        ask = session.awaiting_yes
        if not ask or not text.strip():
            return False
        now = self.clock()
        if (utterance.get('first_voice_at') or now) < ask['at']:
            # He was already talking when AXX asked: these words are not the answer.
            return False
        if now > ask['until']:
            # A question from a while ago answers nothing, and «sigue» is again about what was going on.
            self._drop_ask(session, expired=bool(proto.yes_and(text)) or proto.yes_or_no(text, ask['clause'], ask['label']) is not None)
            return False
        native = str(utterance['id']).startswith('native-')
        if native and ask['from_model'] and not ask.get('heard') and not proto.stop_lead(text) and now - ask['at'] < 4 and (
                now - ask['at'] < 1 or proto.yes_or_no(text) is None):
            # Gemini orders before the transcript of that same sentence arrives: it is not an answer either.
            ask['heard'] = True
            return False
        more = proto.yes_and(text)
        answer = True if more else proto.yes_or_no(text, ask['clause'], ask['label'])
        if answer is None:
            if now > ask['at'] + 34 or not proto.GO_ON.fullmatch(proto.plain(text)) and proto.classify_speech(text)['reason'] != 'backchannel':
                self._drop_ask(session)
            elif not native and not session.tts_active:
                ask['until'] = min(now + 30, ask['at'] + 40)  # asked again: time to answer, but less than a task waits (45 s)
                self._speak(session, '¿Sí o no?', kind='permission')
                self._resume_listening(session, 'waiting_for_yes')
                return True
            return False
        session.awaiting_yes = None
        ask['answer'] = answer
        if answer and ask.get('task') and not ask['once']:
            if session.task:
                session.task.allowed = True
            if not ask['task']['by_model']:
                session.task_allowed_until = now + tasks.ALLOWANCE_SECONDS
        session.barge_in_pending = None
        session.tts_active = False
        self._emit(session, 'permission_answered', {'approved': answer, 'action': ask['semantic'].get('action'), 'clause': ask['clause']})
        if answer:
            utterance['generation_at_start'] = session.generation
            self._run_orders(session, utterance, [ask['clause'], *ask['rest'], *(proto.split_clauses(more) if more else [])], session.intent_revision, quiet=bool(ask.get('task')), approval=ask)
        else:
            self._speak(session, 'Está bien, no lo hago.', kind='clarification')
            self._resume_listening(session, 'permission_declined')
        return True

    def _process_final(self, session: LiveSession, utterance: dict[str, Any], text: str,
                       asr_ms: float, first_voice_at: float, *, from_control: bool = False,
                       early_reused: bool = False) -> dict[str, Any]:
        now = self.clock()
        if utterance.get('joined'):
            # «Abre Chrome. Para.» said in one breath: the stop or the correction wins over what came before it.
            last = re.split(r'(?<=[.!?])\s+', text.strip())[-1]
            text = last if self.priority_text(last) else text
        update = session.tracker.update(text, final=True, now=now)
        self._sync_intent_revision(session, update)
        self._contextualize_update(session, update)
        latency = (now - first_voice_at) * 1000.0 if first_voice_at else 0.0
        if not from_control:  # a typed order has no voice to measure
            self.metric('voice_to_transcript_ms', latency)
            self.metric('voice_to_intent_ms', latency)
        utterance['final_asr_ms'] = asr_ms
        session.last_final_text = text
        session.vad.set_partial_text(text)
        self._emit(session, 'transcript_stable', {
            'utterance_id': utterance['id'], 'stable_prefix': text, 'provisional_suffix': '',
            'intent_revision': update['intent_revision'], 'partial': False})
        self._emit(session, 'transcript_final', {
            'utterance_id': utterance['id'], 'text': text, 'stable_text': text,
            'provisional_suffix': '', 'intent_revision': update['intent_revision'],
            'asr_ms': round(asr_ms, 3), 'latency_ms': round(latency, 3),
            'early_reused': bool(early_reused or utterance.get('early_reused')),
            'analysis': update['analysis'], 'semantic_kind': (update.get('semantic') or {}).get('kind') if isinstance(update.get('semantic'), dict) else None,
            'preview_kind': update.get('preview', {}).get('kind') if isinstance(update.get('preview'), dict) else None})
        turn_id = utterance.get('turn_id') or self.turn_tracer.start_turn(
            session.live_session_id, source='text' if from_control else 'voice')
        utterance['turn_id'] = turn_id
        self.turn_tracer.mark(session.live_session_id, 'asr.final', turn_id=turn_id, meta={'asr_ms': round(asr_ms, 2)})
        self.turn_tracer.mark(session.live_session_id, 'intent.resolved', turn_id=turn_id)
        if not utterance.get('barge_in'):
            priority = self.priority_text(text)
            if priority == 'CORRECTION' and self._refuses(session, text):
                pass  # «no, gracias» answers what AXX asked.
            elif priority == 'CORRECTION':
                self._interrupt_turn(session, utterance, priority, final=True)
            elif priority:
                if proto.stop_lead(text):
                    return self._dispatch_final_text(session, utterance, text, update)
                if session.task and priority == 'PAUSE':
                    # «espera un momento» holds the task; it does not throw it away.
                    session.task.pause()
                    self._cancel_active_work(session, reason='task_paused')
                    session.utterance = None
                    self._resume_listening(session, 'task_paused')
                    return update
                self._apply_session_control_action(session, {'action': 'pause', 'hold': priority == 'PAUSE'},
                                                   utterance, update['intent_revision'])
                return update
        if self._answer_to_ask(session, utterance, text):
            session.utterance = None
            return update
        if utterance.get('barge_in'):
            return self._finalize_barge_in(session, utterance, text, update)
        if not text:
            session.utterance = None
            session.state = 'listening' if session.audio_active and not session.paused else 'idle'
            if not session.paused and session.audio_active:
                self._emit(session, 'listening_resumed', {'reason': 'empty_transcript'})
            return update
        return self._dispatch_final_text(session, utterance, text, update)

    def _sync_intent_revision(self, session: LiveSession, update: dict[str, Any]) -> None:
        """Keep one monotonic intent_revision per persistent LIVE session."""
        if update.get('changed'):
            session.intent_revision += 1
        elif update.get('final') and not session.intent_revision:
            session.intent_revision = 1
        update['intent_revision'] = session.intent_revision
        session.tracker.intent_revision = session.intent_revision
        session.updated_at = session.updated_at

    def _contextualize_update(self, session: LiveSession, update: dict[str, Any]) -> None:
        """Resolve deictic intent against live session context (point/window/scroll)."""
        if not isinstance(update, dict) or not update.get('analysis', {}).get('executable'):
            return
        text = str(update.get('text') or '')
        if not text:
            return
        preview = self._resolve_reflex_timed(text, session.context)
        update['preview'] = preview
        semantic = preview.get('primary') if isinstance(preview, dict) and preview.get('kind') == 'composite' else preview
        update['semantic'] = semantic
        update['preparable'] = bool(isinstance(semantic, dict) and semantic.get('kind') == 'reflex' and
                                    semantic.get('executable_on_partial') and
                                    update.get('analysis', {}).get('executable'))
        update['executable'] = bool(update.get('final') and update.get('analysis', {}).get('executable') and
                                    isinstance(semantic, dict) and semantic.get('kind') == 'reflex')

    def _dispatch_final_text(self, session: LiveSession, utterance: dict[str, Any], text: str,
                             update: dict[str, Any]) -> dict[str, Any]:
        stop = proto.stop_lead(text)
        if stop:
            # «para y abre Chrome»: the stop never waits its turn behind the orders it is stopping.
            if session.task and stop['hold']:
                self._halt(session, text)
                session.utterance = None
                self._resume_listening(session, 'task_paused')
                return update
            self._apply_session_control_action(session, {'action': 'pause', 'hold': stop['hold']}, utterance, update['intent_revision'])
            if not stop['rest']:
                return update
            utterance['generation_at_start'] = session.generation
            update = session.tracker.update(stop['rest'], final=True, now=self.clock())
            self._sync_intent_revision(session, update)
            self._contextualize_update(session, update)
            return self._dispatch_final_text(session, utterance, stop['rest'], update)
        analysis = update['analysis']
        if analysis['reason'] == 'negation' or re.match(r'(?:(?:ya|mejor|que|ay)\s+)?no\b', proto.plain(text).strip(' ,.¡!')):
            session.understanding.set()
            session.understanding = threading.Event()
        semantic = update.get('semantic')
        preview = update.get('preview') or {}
        session.said_before = (session.said_before + [text[:200]])[-4:]
        utterance['said'] = text
        if session.task and session.task.takes(text, analysis, preview):
            session.utterance = None
            self._resume_listening(session, 'task_note')
            return update
        systemone_decision = None
        if not self._native_active(session) and self._ensure_systemone() is not None:
            try:
                systemone_decision = self._systemone_advisory(
                    session, 'intent' if analysis.get('executable') else 'attention', text,
                    state={'active_tts': bool(session.tts_active)})
            except Exception:
                systemone_decision = None
        try:
            self._unified_plan_event(session, text, update, systemone_decision)
        except Exception:
            pass
        # Deterministic instant answers (<15 ms, zero cloud calls): clock, date, spoken math, active window query.
        local_answer = self._answer_local_deterministic(session, text)
        if local_answer is not None:
            turn_id = utterance.get('turn_id') or self.turn_tracer.active_turn_id(session.live_session_id)
            self.turn_tracer.mark(session.live_session_id, 'context.ready', turn_id=turn_id, meta={'route': 'R0_local'})
            self.turn_tracer.mark(session.live_session_id, 'model.first_useful_content', turn_id=turn_id, meta={'route': 'R0_local', 'kind': local_answer['kind']})
            self.budget_action_without_inference(session)
            self._speak(session, local_answer['reply'], kind='assistant')
            self.turn_tracer.mark(session.live_session_id, 'turn.completed', turn_id=turn_id)
            session.utterance = None
            self._resume_listening(session, 'local_answer')
            return update
        if not analysis['executable']:
            self._invalidate_prepared(session, reason='non_executable:' + str(analysis['reason']))
            if analysis['reason'] == 'backchannel':
                self._emit(session, 'backchannel', {'text': text, 'source': 'transcript'})
            else:
                self._emit(session, 'intent_blocked', {
                    'text': text, 'reason': analysis['reason'],
                    'question': analysis['question'], 'negated': analysis['negated'],
                    'quoted': analysis['quoted'], 'conditional': analysis['conditional'],
                    'auto_executed': False, 'intent_revision': update['intent_revision']})
            session.utterance = None
            if utterance.get('committed') and analysis['reason'] == 'negation':
                self._speak(session, 'Eso ya lo había abierto; lo demás no lo hago.', kind='clarification')
            if analysis['reason'] in ('question', 'conditional') and tasks.worth_asking(text) and self._start_task(session, text):
                return update
            if analysis['reason'] == 'question':
                # Questions never execute as actions, but remain conversation and
                # continue through the existing chat/model path.
                self._request_followup(session, text, source='question_followup',
                                       intent_revision=update['intent_revision'], primary=None)
                return update
            if not session.paused and not session.emergency_stopped:
                session.state = 'listening' if session.audio_active else 'idle'
                if session.audio_active:
                    self._emit(session, 'listening_resumed', {'reason': 'non_executable'})
            return update
        if proto.changes_his_mind(text) and not utterance.get('committed') and self._start_task(session, text):
            session.utterance = None
            return update
        if not isinstance(semantic, dict):
            semantic = {}
        kind = semantic.get('kind') if semantic else preview.get('kind')
        if preview.get('kind') == 'composite':
            clauses = list(preview['clauses'])
            started = self._already_started(session, utterance, clauses[0])
            self._run_orders(session, utterance, clauses[1:] if started else clauses, update['intent_revision'], started=started)
            if session.utterance is utterance:
                session.utterance = None
            return update
        if isinstance(semantic, dict) and semantic.get('kind') == 'reflex':
            action = semantic.get('action')
            if action in ('pause', 'continue'):
                self._apply_session_control_action(session, semantic, utterance, update['intent_revision'])
                if action == 'continue' and not session.task and not session.manual_mode:
                    # The panel goes on from the word where it was cut; with nothing cut, the model continues.
                    self._request_followup(session, text, source='continue', intent_revision=session.intent_revision, primary=None)
            else:
                clause = proto.split_clauses(text)[0]
                started = self._already_started(session, utterance, clause)
                self._run_orders(session, utterance, [] if started else [clause], update['intent_revision'], started=started)
            if session.utterance is utterance:
                session.utterance = None
            return update
        if isinstance(semantic, dict) and semantic.get('kind') in ('needs_context', 'needs_clarification', 'needs_grounding'):
            if not self._start_task(session, text):
                self._emit_clarification(session, semantic, utterance, update['intent_revision'])
            session.utterance = None
            return update
        # Unsupported local intent / free question: let the existing chat/model
        # path answer; never execute fragments or guess an action.
        clauses = proto.split_clauses(text)
        if len(clauses) > 1 and self._already_started(session, utterance, clauses[0]):
            text = ' y '.join(clauses[1:])
        if not self._start_task(session, text):
            self._request_followup(session, text, source='model_followup',
                                   intent_revision=update['intent_revision'], primary=None)
        session.utterance = None
        return update

    def _run_orders(self, session: LiveSession, utterance: dict[str, Any], clauses: list[str],
                    intent_revision: int, *, quiet: bool = False, started: bool = False,
                    approval: dict[str, Any] | None = None) -> None:
        """Carry out the orders of one sentence in order and stop at the first that does not work.

        Spoken orders run on the single action thread, so AXX keeps hearing while a program opens."""
        spoken = utterance.get('source') is None
        origin = {'id': utterance['id'], 'first_voice_at': utterance.get('first_voice_at'),
                  'generation_at_start': utterance.get('generation_at_start', session.generation),
                  'queued': spoken, 'quiet': quiet, 'understood': bool(utterance.get('understood')), 'words': utterance.get('words') or ''}
        if session.closed or origin['generation_at_start'] != session.generation:
            return
        epoch = session.order_epoch

        def standing() -> bool:
            """Speech over AXX's voice waits for its words: «ajá» changes nothing and «para» ends the orders."""
            def talking() -> bool:
                # Only while that very sentence is still being heard: a lost or discarded one must not hold any order.
                over = session.barge_in_pending
                return bool(over and session.utterance and session.utterance.get('id') == over.get('utterance_id'))
            until = time.monotonic() + 20
            while spoken and talking() and session.order_epoch == epoch and time.monotonic() < until:
                self._lock.release()
                try:
                    time.sleep(.03)
                finally:
                    self._lock.acquire()
            origin['generation_at_start'] = session.generation
            return not (session.closed or spoken and talking() or session.order_epoch != epoch)

        def run() -> None:
            primary = None
            if started and utterance.get('early_error'):
                self._speak(session, utterance['early_error'], kind='error')
                return
            if started and not clauses:
                # What was opened while he was still talking was the whole order.
                self._speak(session, 'Listo.', kind='action_result')
                self._resume_listening(session, 'early_action_done')
                return
            for index, clause in enumerate(clauses):
                if not standing():
                    return
                yes = approval if index == 0 else None
                if not yes and not quiet and not origin['understood'] and self._start_act(session, ' y '.join(clauses[index:])):
                    return
                semantic = yes['semantic'] if yes else self._resolve_reflex_timed(clause, session.context)
                if semantic.get('kind') == 'reflex':
                    result = self._execute_reflex(session, origin, semantic, clause, intent_revision, approval=yes)
                    if result.get('reason') == 'cancelled_before_dispatch' and standing():
                        # Nothing was sent and nobody stopped it: a noise only made the preparation stale.
                        result = self._execute_reflex(session, origin, semantic, clause, intent_revision, approval=yes)
                    primary = semantic.get('action')
                    if yes:
                        yes['result'] = result
                    if yes and result.get('executed'):
                        session.yes_done = (proto.plain(clause), self.clock())
                    if result.get('reason') == 'needs_yes':
                        session.awaiting_yes['rest'] = clauses[index + 1:]
                    if result.get('executed'):
                        continue
                    if quiet:
                        utterance['early_error'] = str(result.get('error') or 'No pude abrir lo primero que pediste.')
                    if quiet or result.get('reason') != 'unmatched':
                        return
                # Nothing done yet: whoever goes on gets his own words, not the tidied order.
                rest = utterance.get('said') if not index and not started and utterance.get('said') else ' y '.join(clauses[index:])
                if not quiet and self._start_task(session, rest, done=tuple(clauses[:index]), understood=origin['understood'], words=origin['words']):
                    return
                if semantic.get('kind') in ('needs_context', 'needs_clarification', 'needs_grounding'):
                    self._emit_clarification(session, semantic, origin, intent_revision)
                    return
                self._request_followup(session, rest,
                                       source='composite_followup' if index or len(clauses) > 1 else 'model_followup',
                                       intent_revision=intent_revision, primary=primary)
                return

        def locked() -> None:
            with self._lock:
                if (session.closed or session.order_epoch != epoch
                        or (utterance.get('defer_orders') and session.generation != origin['generation_at_start'])):
                    return
                try:
                    run()
                except Exception as exc:
                    if session.closed or session.order_epoch != epoch:
                        return
                    # The action thread has no caller to raise to: without this the owner only hears silence.
                    self._emit(session, 'action_failed', {'intent_revision': intent_revision, 'verified': False, 'error': type(exc).__name__})
                    self._speak(session, 'Se me trabó esa orden. Repítemela.', kind='error')
                    self._resume_listening(session, 'order_error')

        if utterance.get('defer_orders'):
            # The socket reader signals cancellation synchronously, but must
            # never wait for the new action. Collapse superseded replacements.
            def run_latest() -> None:
                with self._lock:
                    pending, session.pending_redirect = session.pending_redirect, None
                if pending:
                    pending()

            enqueue = session.pending_redirect is None
            session.pending_redirect = locked
            if enqueue:
                self._native_executor.submit(run_latest)
        elif spoken:
            self._native_executor.submit(locked)
        else:
            run()

    def _emit_clarification(self, session: LiveSession, semantic: dict[str, Any], utterance: dict[str, Any] | None,
                            intent_revision: int) -> None:
        speech = str(semantic.get('speech') or 'Necesito un poco más de contexto para hacerlo con seguridad.')
        self._emit(session, 'clarification_required', {
            'action': semantic.get('action'), 'reason': semantic.get('reason'),
            'speech': speech, 'intent_revision': intent_revision, 'executed': False})
        self._speak(session, speech, kind='clarification')
        if session.audio_active and not session.paused:
            session.state = 'listening'

    def manual_connection_route(self, profile: dict[str, Any], route: str) -> dict[str, Any] | None:
        """The owner's explicit LIVE model on a local or API connection (Ollama Cloud keeps the catalogue path).

        Returns None when the profile is automatic or on Ollama Cloud. Never substitutes another provider:
        an unready choice comes back unavailable with the reason."""
        provider = profile.get('provider') or {}
        name, model = str(provider.get('connection') or ''), str(provider.get('manual_model') or '').strip()
        if provider.get('auto_model') is not False or not name or not model or route not in ('R1', 'R2'):
            return None
        config = None
        if self.config_getter:
            try:
                config = self.config_getter()
            except Exception:
                config = None
        entry = next((p for p in ((config or {}).get('providers') or [])
                      if isinstance(p, dict) and p.get('name') == name), None)
        if entry is not None and _official_ollama_cloud(entry):
            return None
        from backend.inference.intelligence_profile import provider_is_ready
        from backend.inference.router import _is_ollama_local_provider
        local = bool(entry) and (entry.get('kind') == 'ollama' or _is_ollama_local_provider(entry))
        known = {str(entry.get('model') or '')} if entry else set()
        for key in ('fallback_models', 'models', 'supported_models'):
            known.update(str(m) for m in ((entry or {}).get(key) or []) if isinstance(m, str))
        reason = ('la conexión elegida no existe' if entry is None else
                  'la conexión elegida no está lista (activa, con clave y con uso autorizado)'
                  if entry.get('native_only') or not provider_is_ready(entry, budget_mode='owner_choice') else
                  'el modelo es remoto, elige Ollama Cloud' if local and model.lower().endswith((':cloud', '-cloud')) else
                  'el modelo elegido no pertenece a esa conexión' if not local and model not in known else None)
        return {'available': reason is None, 'route': route, 'model': model if reason is None else None,
                'provider_name': name if reason is None else None, 'selection_mode': 'manual',
                'reason': 'elección del propietario' if reason is None else reason + '; no se cambia de proveedor'}

    def _warm_model(self, session: LiveSession) -> None:
        """He started to speak: get the connection that will probably answer ready meanwhile."""
        try:
            routing = self._followup_routing(session, 'Hola')
            if routing['available']:
                self.model_warmer({key: routing[key] for key in ('provider_name', 'model', 'selection_mode')})
        except Exception:
            pass  # the question itself reports what is wrong with the connection

    def _followup_routing(self, session: LiveSession, text: str) -> dict[str, Any]:
        plan = unified_policy.UnifiedIntelligencePolicy.from_profile(session.profile).decide_reasoning(text)
        routing = self.manual_connection_route(session.profile, plan['route'])
        if routing is None:
            pinned = unified_policy.manual_cloud_name(session.profile, plan['route'])
            route = self.route_model(plan['route'], needs_vision=plan['route'] == 'R3',
                                     preferred_model=plan.get('model'), manual_text=bool(pinned))
            names = route.get('providers') or []
            provider_name = pinned or (names[0] if names else None)
            access = self._live_cloud_access(session.profile)
            if provider_name and (pinned or access.get(provider_name) == 'REJECTED'):
                try:
                    providers = (self.config_getter() or {}).get('providers') or []
                except (AttributeError, OSError, TypeError, ValueError, RuntimeError):
                    providers = []
                provider_name = unified_policy.select_cloud_name(
                    [p for p in providers if isinstance(p, dict)], provider_name, access,
                    route=plan['route'], model=route.get('model'), pinned=pinned)
                if pinned and (not route.get('inference') or route.get('model') != plan.get('model')):
                    provider_name = None
            routing = {'available': bool(route.get('inference') and provider_name), 'route': plan['route'],
                       'model': route.get('model') if provider_name else None, 'provider_name': provider_name,
                       'selection_mode': 'manual', 'reason': route.get('reason') if provider_name or not names else
                       'No hay una conexión autorizada de Ollama para este modelo.'}
        return routing

    def _current_active_window_info(self, session: LiveSession) -> dict[str, Any] | None:
        """Return fresh active-window metadata from session context or live OS foreground window (never fabricated)."""
        win = session.context.get('current_window')
        if isinstance(win, dict) and (win.get('title') or win.get('app') or win.get('process')):
            return {
                'title': str(win.get('title') or '')[:160],
                'app': str(win.get('app') or win.get('process') or '')[:80],
                'pid': win.get('pid'),
                'source': 'session_context',
            }
        if os.name == 'nt':
            try:
                import ctypes
                user32 = ctypes.windll.user32
                hwnd = user32.GetForegroundWindow()
                if hwnd:
                    length = user32.GetWindowTextLengthW(hwnd)
                    buf = ctypes.create_unicode_buffer(max(1, length + 1))
                    user32.GetWindowTextW(hwnd, buf, len(buf))
                    pid = ctypes.c_ulong(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    title = buf.value.strip()[:160]
                    if title:
                        return {'title': title, 'app': title.split(' - ')[-1][:80], 'pid': int(pid.value), 'source': 'win32_foreground'}
            except Exception:
                pass
        return None

    def _answer_local_deterministic(self, session: LiveSession, text: str) -> dict[str, str] | None:
        """Answer simple local queries deterministically (<15 ms, zero inference cost)."""
        clean = str(text or '').strip()
        low = proto.plain(clean).strip(' ?!¿¡.,;:')
        if not low:
            return None
        # 1) Local clock / time
        if re.fullmatch(r'(?:dime\s+)?(?:que|cual)\s+hora\s+(?:es|son|tienes)(?:\s+(?:ahora|en\s+este\s+momento|por\s+favor))?|(?:dime\s+)?la\s+hora(?:\s+por\s+favor)?', low):
            now_dt = datetime.fromtimestamp(self.wall_clock())
            h12 = now_dt.strftime('%I').lstrip('0') or '12'
            ampm = 'de la mañana' if now_dt.hour < 12 else ('de la tarde' if now_dt.hour < 19 else 'de la noche')
            return {'kind': 'clock', 'reply': f'Son las {h12}:{now_dt.minute:02d} {ampm}.'}
        # 2) Local date
        if re.fullmatch(r'(?:que|cual)\s+(?:dia|fecha)\s+es\s+hoy|dime\s+la\s+fecha(?:\s+de\s+hoy)?', low):
            now_dt = datetime.fromtimestamp(self.wall_clock())
            days = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
            months = ('', 'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')
            return {'kind': 'date', 'reply': f'Hoy es {days[now_dt.weekday()]} {now_dt.day} de {months[now_dt.month]} de {now_dt.year}.'}
        # 3) Active window / app query (SkyDive local awareness)
        if re.fullmatch(r'(?:que|cual)\s+(?:app|aplicacion|programa|ventana)\s+(?:tengo\s+abiert[ao]|estoy\s+usando|esta\s+activ[ao])(?:\s+ahora)?|en\s+que\s+(?:app|aplicacion|ventana|programa)\s+estoy(?:\s+ahora)?', low):
            info = self._current_active_window_info(session)
            if info and info.get('title'):
                return {'kind': 'active_window', 'reply': f"Tienes activa la ventana «{info['title']}»."}
            return {'kind': 'active_window', 'reply': 'Ahora mismo no detecto una ventana activa registrada.'}
        # 4) Spoken arithmetic & percentages (safe parser, zero eval)
        pct_match = re.fullmatch(r'(?:cuanto\s+es\s+|calcula\s+)?(?:el\s+)?(-?\d+(?:[.,]\d+)?)\s*(?:%|por\s+ciento)\s+de\s+(-?\d+(?:[.,]\d+)?)', low)
        if pct_match:
            p = float(pct_match.group(1).replace(',', '.'))
            base = float(pct_match.group(2).replace(',', '.'))
            res = (p / 100.0) * base
            fmt = str(int(res)) if abs(res - round(res)) < 1e-9 else f'{res:.4f}'.rstrip('0').rstrip('.')
            return {'kind': 'math', 'reply': f'El {pct_match.group(1)} por ciento de {pct_match.group(2)} es {fmt}.'}
        math_match = re.fullmatch(
            r'(?:cuanto\s+es\s+|calcula\s+)?(-?\d+(?:[.,]\d+)?)\s*(mas|\+|menos|-|por|\*|x|entre|dividido\s+(?:por|entre)|/)\s*(-?\d+(?:[.,]\d+)?)',
            low,
        )
        if math_match:
            a = float(math_match.group(1).replace(',', '.'))
            op = math_match.group(2)
            b = float(math_match.group(3).replace(',', '.'))
            if op in ('mas', '+'):
                res = a + b
            elif op in ('menos', '-'):
                res = a - b
            elif op in ('por', '*', 'x'):
                res = a * b
            else:
                if abs(b) < 1e-12:
                    return {'kind': 'math', 'reply': 'No se puede dividir entre cero.'}
                res = a / b
            if math.isfinite(res):
                fmt = str(int(round(res))) if abs(res - round(res)) < 1e-9 else f'{res:.4f}'.rstrip('0').rstrip('.')
                return {'kind': 'math', 'reply': f'Son {fmt}.'}
        return None

    def _build_live_context(self, session: LiveSession, text: str) -> dict[str, Any]:
        """Assemble bounded, factual SkyDive context (active window, recent turns, active Acts, visual flag)."""
        active_window = self._current_active_window_info(session)
        needs_visual = bool(unified_policy.VISION_RE.search(text or ''))
        active_missions: list[dict[str, Any]] = []
        runtime = self.runtime_getter() if self.runtime_getter else None
        spaces = getattr(runtime, 'spaces', None)
        if spaces is not None and hasattr(spaces, 'list_missions'):
            try:
                for row in (spaces.list_missions(limit=6) or []):
                    if isinstance(row, dict) and row.get('state') in ('running', 'pending', 'human_control', 'waiting_approval'):
                        active_missions.append({
                            'mission_id': str(row.get('mission_id') or '')[:40],
                            'act': str(row.get('act_id') or row.get('act') or '')[:32],
                            'state': str(row.get('state') or '')[:24],
                            'title': str(row.get('title') or row.get('goal') or '')[:80],
                        })
            except Exception:
                pass
        visual_observation = None
        if needs_visual and self.screen_reader is not None:
            broker_status = self._broker_status(session.conversation_id) or {}
            scope = broker_status.get('scope') if isinstance(broker_status.get('scope'), dict) else {}
            if broker_status.get('active') is True and not broker_status.get('paused') and scope.get('observe') is True:
                try:
                    seen = self.screen_reader(session.conversation_id)
                    if isinstance(seen, dict):
                        win = seen.get('window') if isinstance(seen.get('window'), dict) else {}
                        controls = [
                            {'type': str(c.get('type') or '')[:32], 'name': str(c.get('name') or '')[:80],
                             'place': str(c.get('place') or '')[:32]}
                            for c in (seen.get('controls') or [])[:12] if isinstance(c, dict) and c.get('name')
                        ]
                        visual_observation = {
                            'source': 'authorized_live_screen_reader',
                            'window': {'title': str(win.get('title') or '')[:160], 'program': str(win.get('program') or '')[:64], 'pid': win.get('pid'), 'window_id': win.get('window_id')},
                            'focus': str(seen.get('focus') or '')[:80],
                            'texts': [str(t)[:160] for t in (seen.get('texts') or [])[:12]],
                            'controls': controls,
                            'open_windows': [str(w.get('title') or '')[:80] for w in (seen.get('windows') or [])[:8] if isinstance(w, dict) and w.get('title')],
                            'observed_at': self.wall_clock(),
                        }
                        if visual_observation['window'].get('title'):
                            active_window = {
                                'title': visual_observation['window']['title'],
                                'app': visual_observation['window']['program'],
                                'pid': visual_observation['window']['pid'],
                                'source': 'authorized_live_screen_reader',
                            }
                except Exception:
                    visual_observation = None
        visual_frame = None
        if (needs_visual and os.name == 'nt' and isinstance(visual_observation, dict)):
            broker_status = self._broker_status(session.conversation_id) or {}
            scope = broker_status.get('scope') if isinstance(broker_status.get('scope'), dict) else {}
            win_meta = visual_observation.get('window') if isinstance(visual_observation.get('window'), dict) else {}
            win_id = win_meta.get('window_id')
            win_pid = win_meta.get('pid')
            win_title_low = str(win_meta.get('title') or '').lower()
            win_prog_low = str(win_meta.get('program') or '').lower()
            sensitive_window = any(tok in win_title_low or tok in win_prog_low
                                   for tok in ('1password', 'bitwarden', 'keepass', 'lastpass', 'dashlane', 'vault', 'credential', 'password'))
            if (broker_status.get('active') is True and not broker_status.get('paused')
                    and scope.get('observe') is True and (scope.get('send_to_model') is True or scope.get('live_context') is True)
                    and isinstance(win_id, int) and isinstance(win_pid, int) and win_id > 0 and win_pid > 0
                    and not sensitive_window):
                try:
                    from backend.actions import native_capture, windows_automation as uia
                    birth = uia.process_started(win_pid)
                    cap = native_capture.capture_window_fast(win_id, win_pid, birth, max_side=1024, jpeg_quality=78)
                    b64 = str(cap.get('jpeg') or '')
                    if b64 and len(b64) <= 350_000:
                        visual_frame = {
                            'frame_id': 'frm-' + uuid.uuid4().hex[:12],
                            'mime': 'image/jpeg',
                            'data_url': 'data:image/jpeg;base64,' + b64,
                            'width': cap.get('width'),
                            'height': cap.get('height'),
                            'window_id': cap.get('window_id'),
                            'pid': cap.get('pid'),
                            'dpi': cap.get('dpi'),
                            'monitor_id': cap.get('monitor_id'),
                            'capture_generation': cap.get('capture_generation'),
                            'capture_method': cap.get('capture_method'),
                            'sha256': hashlib.sha256(b64.encode('ascii')).hexdigest()[:16],
                            'captured_at': self.wall_clock(),
                        }
                except Exception:
                    visual_frame = None
        return {
            'active_window': active_window,
            'recent_turns': list(session.said_before[-3:]),
            'active_missions': active_missions[:4],
            'needs_visual_frame': needs_visual,
            **({'visual_observation': visual_observation} if visual_observation is not None else {}),
            **({'visual_frame': visual_frame} if visual_frame is not None else {}),
            'perception_age_ms': (round((self.clock() - session.perception_last_at) * 1000.0, 1)
                                  if session.perception_last_at is not None else None),
            'captured_at': self.wall_clock(),
        }

    def _request_followup(self, session: LiveSession, text: str, *, source: str,
                          intent_revision: int, primary: Any = None, local: dict[str, Any] | None = None) -> None:
        routing = self._followup_routing(session, text)
        turn_id = self.turn_tracer.active_turn_id(session.live_session_id)
        live_context = self._build_live_context(session, text)
        self.turn_tracer.mark(session.live_session_id, 'context.ready', turn_id=turn_id,
                              meta={'route': routing.get('route'), 'model': routing.get('model'),
                                    'needs_visual': live_context['needs_visual_frame']})
        self.turn_tracer.mark(session.live_session_id, 'model.request.started', turn_id=turn_id,
                              meta={'model': routing.get('model'), 'provider': routing.get('provider_name')})
        followup = {'text': text, 'source': source, 'intent_revision': intent_revision,
                    'primary': primary, 'conversation_id': session.conversation_id,
                    'live_session_id': session.live_session_id, 'turn_id': turn_id,
                    'live_context': live_context, 'at': self.wall_clock(), 'routing': routing,
                    **({'local': local} if local else {})}
        session.followups = (session.followups + [followup])[-8:]
        session.state = 'understanding'
        self._presence.attention(session.presence_session_id, mode='understanding')
        self._emit(session, 'followup_requested', followup)

    # ------------------------------------------------------------------
    # Tasks nobody programmed (backend/live/task.py): same permissions, same executor
    # ------------------------------------------------------------------
    def _task_route(self, session: LiveSession, *, quick: bool = False) -> dict[str, Any] | None:
        """The owner's fast model, only if this session lets AXX use the PC and lets that model read the screen."""
        if self.screen_reader is None or self.reasoner is None:
            return None
        status = self._broker_status(session.conversation_id) or {}
        scope = status.get('scope') or {}
        if not status.get('active') or status.get('paused') or not all(scope.get(key) for key in ('input', 'computer_use', 'send_to_model')):
            return None
        allowed = [(row.get('provider_name'), row.get('model')) for row in scope.get('authorized_destinations') or []]
        manual = self.manual_connection_route(session.profile, 'R1')
        if manual is not None:
            choices = [(manual['provider_name'], manual['model'])]
        else:
            preferred = unified_policy.UnifiedIntelligencePolicy.from_profile(session.profile).models['R1']
            access = self._live_cloud_access(session.profile)
            wanted = (TALK_MODEL, *TASK_MODELS) if quick else TASK_MODELS if preferred == TALK_MODEL else (preferred, *TASK_MODELS)
            choices = [(name, model) for model in dict.fromkeys(wanted) for name, known in allowed
                       if known == model and access.get(name) != 'REJECTED']
        return next(({'provider_name': name, 'model': model} for name, model in choices if (name, model) in allowed), None)

    def _start_task(self, session: LiveSession, text: str, *, done: tuple[str, ...] = (), by_model: bool = False, understood: bool = False, words: str = '') -> bool:
        if session.closed or session.paused or session.manual_mode or session.emergency_stopped:
            return False
        # Missions cost money: only his own words start one, never the model's version of them.
        if not by_model and not understood and self._start_act(session, text):
            return True
        if session.task:
            session.task.note(text)
            return True
        if self._task_route(session) is None:
            return False
        if not by_model and not understood and tasks.worth_asking(text):
            self._understand(session, text, done)
            return True
        if not understood and not tasks.wants_action(text):
            return False
        session.task = tasks.Task(self, session, text, done=done, by_model=by_model, words=words,
                                  unsure=understood and not tasks.wants_action(words or text))
        session.task.start()
        if not by_model:
            session.results_spoken += 1
            self._speak(session, TASK_OPENERS[session.results_spoken % len(TASK_OPENERS)], kind='progress')
        self._resume_listening(session, 'task_started')
        return True

    def _understand(self, session: LiveSession, text: str, done: tuple[str, ...]) -> None:
        """People do not speak in fixed orders: the fast model says what he meant while AXX keeps listening."""
        epoch = session.order_epoch
        threading.Thread(target=self._do_what_he_meant, args=(session, text, done, epoch, session.understanding), name='axx-live-understand', daemon=True).start()
        self._resume_listening(session, 'understanding')

    def _do_what_he_meant(self, session: LiveSession, text: str, done: tuple[str, ...], epoch: int, refused: threading.Event) -> None:
        try:
            meant = tasks.understand(self, session, text, refused)
        except Exception as exc:
            meant = None
            self._emit(session, 'understand_error', {'error': type(exc).__name__})
        with self._lock:
            if session.closed or session.paused or session.manual_mode or session.emergency_stopped or session.order_epoch != epoch or refused.is_set():
                return
            meant = meant or ({'task': text} if tasks.wants_action(text) else {'talk': True})
            self._emit(session, 'understood', {'text': text[:400], **meant})
            if meant.get('local'):
                self._request_followup(session, text, source='own_tool', intent_revision=session.intent_revision, local=meant['local'])
            elif meant.get('orders'):
                self._run_orders(session, {'id': 'understood-' + uuid.uuid4().hex[:12], 'first_voice_at': self.clock(), 'generation_at_start': session.generation,
                                           'understood': True, 'words': text}, meant['orders'], session.intent_revision)
            elif meant.get('ask'):
                self._speak(session, meant['ask'], kind='clarification')
                self._resume_listening(session, 'understood')
            elif not meant.get('task') or not self._start_task(session, meant['task'], done=done, understood=True, words=text):
                self._request_followup(session, text, source='model_followup', intent_revision=session.intent_revision, primary=None)

    def _start_act(self, session: LiveSession, text: str) -> bool:
        """«dile a Forge que revise el informe»: work for an Act, which goes on whatever he says next. Missions cost money: only his own final, clear words."""
        asked = proto.act_order(text) if self.act_starter else None
        if asked is None or session.closed or session.paused or session.manual_mode or session.emergency_stopped:
            return False
        try:
            started = self.act_starter(*asked)
        except Exception as exc:
            # It may exist already: neither a task nor the chat may try it a second time.
            self._emit(session, 'act_start_error', {'error': type(exc).__name__})
            self._speak(session, 'No pude confirmar que esa misión empezara. Míralo en Misiones antes de pedirla otra vez.', kind='error')
            started = None
        else:
            if started is None:
                return False
            self._speak(session, f'Misión en marcha: la hace {started["act"] or "un equipo de Acts"}{" con su equipo" if started["act"] else ""}. Te aviso cuando acabe.', kind='progress')
            threading.Thread(target=self._watch_act, args=(session, text.strip()[:120], started['state']), name='axx-live-act', daemon=True).start()
        self._resume_listening(session, 'act_started')
        return True

    def _watch_act(self, session: LiveSession, said: str, state: Callable[[], str]) -> None:
        """Say once how that work ended, never over his voice or AXX's own."""
        ends = {'completed': 'Terminó', 'cancelled': 'Se canceló', 'stalled': 'Se atascó y no terminó', 'budget_exhausted': 'Se quedó sin presupuesto y no terminó'}
        end = None
        while not (session.closed or self._closed):
            if end is None:
                try:
                    end = ends.get(state())
                except (KeyError, sqlite3.Error):
                    return
            if end:
                with self._lock:
                    if not (session.utterance or session.barge_in_pending or session.tts_active or session.awaiting_yes or session.paused or session.emergency_stopped):
                        self.task_say(session, f'{end} la misión que pediste: «{said}».', 'action_result')
                        return
            time.sleep(self.act_poll_seconds)

    def task_look(self, session: LiveSession) -> dict[str, Any]:
        if self._task_route(session) is None:
            raise PermissionError('observation_not_authorized')
        return self.screen_reader(session.conversation_id)

    def task_think(self, session: LiveSession, messages: list[dict[str, str]], cancel: threading.Event, *, quick: bool = False) -> str | None:
        """One short answer of the model; the permission is read again because it can be withdrawn at any moment."""
        until = time.monotonic() + (5 if quick else 20)
        while not cancel.is_set():
            route = self._task_route(session, quick=quick)
            if route is None:
                return None
            answer = self.reasoner('', {**route, 'route': 'R1'}, {
                'conversation_id': 'live-task-' + session.live_session_id[:60], 'messages': messages, 'cancel': cancel, 'quick': quick})
            if answer.get('ok'):
                self.record_inference(session.live_session_id, route='R1', model=answer['model'],
                                      tokens_in=answer['tokens_in'], tokens_out=answer['tokens_out'])
                return answer['text']
            if answer.get('error') != 'BUSY' or time.monotonic() > until:
                self._emit(session, 'task_model_error', {'error': str(answer.get('error'))[:120], 'model': route['model']})
                return None
            time.sleep(.3)
        return None

    def task_say(self, session: LiveSession, text: str, kind: str) -> None:
        """Gemini owns the voice while it is on: it gets the sentence to say; otherwise AXX says it."""
        with self._lock:
            if session.closed:
                return
            self._speak(session, text, kind=kind)
            self._resume_listening(session, 'task_' + kind)
            bridge = session.native_bridge if self._native_active(session) else None
        if bridge is not None:
            bridge.send_text(f'[AXX] Dile esto al usuario con tus palabras y nada más: {text}')

    def task_recall(self, said: str) -> str | None:
        """Steps that already worked for these same words: a hint for the model, never an order by itself."""
        with self._lock:
            row = self._db.execute('SELECT steps_json FROM axx_live_tasks WHERE said=? AND wins>fails', (plain(said)[:300],)).fetchone()
        return '; '.join(json.loads(row[0])) if row else None

    def task_learn(self, said: str, steps: list[str], ok: bool) -> None:
        with self._lock, self._db:
            self._db.execute('''INSERT INTO axx_live_tasks(said, steps_json, wins, fails, at) VALUES(?,?,?,?,?)
                ON CONFLICT(said) DO UPDATE SET steps_json=CASE WHEN excluded.wins THEN excluded.steps_json ELSE steps_json END,
                wins=wins+excluded.wins, fails=fails+excluded.fails, at=excluded.at''',
                (plain(said)[:300], json.dumps(steps[:20], ensure_ascii=False), int(ok), int(not ok), self.wall_clock()))

    def _apply_session_control_action(self, session: LiveSession, semantic: dict[str, Any],
                                      utterance: dict[str, Any] | None, intent_revision: int) -> None:
        action = semantic.get('action')
        if action == 'pause':
            session.paused = hold = (semantic.get('hold') is not False or session.manual_mode
                                     or session.emergency_stopped or session.paused)
            session.tts_active = False
            session.tts_generation += 1
            session.generation += 1
            self._discard_utterance(session)
            self._emit(session, 'tts_stop', {'tts_generation': session.tts_generation - 1,
                                             'reason': 'user_pause', 'generation': session.generation})
            previous = (utterance or {}).get('silent_interrupt')
            cancelled = self._cancel_active_work(session, reason='user_pause', previous=previous)
            if not previous and session.native_bridge is not None and self._native_active(session):
                try:
                    session.native_bridge.interrupt(reason='barge_in')
                except Exception:
                    pass
            self._invalidate_prepared(session, reason='user_pause')
            self._emit(session, 'intent_ready', {'action': 'pause', 'intent_revision': intent_revision})
            session.state = 'interrupted' if hold or not session.audio_active else 'listening'
            self._emit(session, 'paused' if hold else 'work_cancelled', {
                'reason': 'voice_pause' if hold else 'cancel_task', 'intent_revision': intent_revision,
                'cancelled_operations': cancelled, 'state': session.state})
            self._presence.attention(session.presence_session_id, mode=session.state, tts_playing=False)
            if session.state == 'listening':
                self._emit(session, 'listening_resumed', {'reason': 'voice_cancel'})
        else:
            if session.manual_mode:
                self._emit(session, 'control.release_required', {'manual_mode': True, 'action': 'continue'})
                return
            session.paused = False
            session.emergency_stopped = False
            if session.task:
                session.task.resume()
            session.state = 'listening' if session.audio_active else 'idle'
            self._emit(session, 'intent_ready', {'action': 'continue', 'intent_revision': intent_revision})
            self._emit(session, 'resumed', {'reason': 'voice_continue', 'intent_revision': intent_revision})
            if session.audio_active:
                self._emit(session, 'listening_resumed', {'reason': 'voice_continue'})
        self._emit(session, 'action_verified', {
            'action': action, 'command_id': None, 'effect': 'conversation',
            'receipt': {'state': 'succeeded', 'local_only': True, 'effect': 'conversation'},
            'verified': True, 'intent_revision': intent_revision, 'inference': False})
        self.budget_action_without_inference(session)

    def _invalidate_prepared(self, session: LiveSession, *, reason: str, keep_revision: int | None = None) -> int:
        count = 0
        for plan_id, plan in list(session.prepared.items()):
            if plan.get('status') in ('invalidated', 'running', 'executed', 'verified', 'failed'):
                continue
            if keep_revision is not None and plan.get('intent_revision') == keep_revision:
                continue
            plan['status'] = 'invalidated'
            plan['invalidated_reason'] = reason
            plan['invalidated_at'] = self.clock()
            session.invalidated_plans.append({'plan_id': plan_id, 'reason': reason,
                                              'intent_revision': plan.get('intent_revision'),
                                              'clause': plan.get('clause')})
            count += 1
        session.invalidated_plans = session.invalidated_plans[-40:]
        session.prepared_by_intent = {k: v for k, v in session.prepared_by_intent.items()
                                      if session.prepared.get(v, {}).get('status') not in ('invalidated', 'verified', 'failed', 'executed')}
        return count

    def _prepare_action(self, session: LiveSession, utterance: dict[str, Any] | None,
                        semantic: dict[str, Any], clause: str, *, partial: bool,
                        intent_revision: int) -> dict[str, Any] | None:
        if not isinstance(semantic, dict) or semantic.get('kind') != 'reflex':
            return None
        action = semantic.get('action')
        if action in ('pause', 'continue'):
            return None
        started = self.clock()
        resolved: dict[str, Any] = {'command_id': semantic.get('command_id'),
                                    'inputs': dict(semantic.get('inputs') or {}),
                                    'target_window': None}
        if self.action_resolver is not None:
            generation = session.generation
            try:
                # UIA and application discovery may block even for a partial.
                candidate = self._resolve_unlocked(session, semantic, clause)
                if isinstance(candidate, dict):
                    resolved.update({k: candidate.get(k) for k in ('command_id', 'inputs', 'target_window', 'resolved', 'error',
                                                                 'needs_observation', 'unseen', 'unmatched',
                                                                 'pointing', 'observation', 'overlay_annotation')})
            except Exception as exc:
                resolved['resolve_error'] = str(exc)[:200]
            if (session.closed or session.generation != generation
                    or (partial and (session.utterance is not utterance or session.intent_revision != intent_revision))):
                return None
        command_id = resolved.get('command_id')
        inputs = resolved.get('inputs') if isinstance(resolved.get('inputs'), dict) else {}
        if semantic.get('action') == 'switch_window' and isinstance(semantic.get('window'), dict):
            window = semantic['window']
            resolved['target_window'] = {k: window.get(k) for k in ('window_id', 'pid', 'title', 'process_name')}
        request = self._authorization_request(session, semantic, resolved, clause)
        decision = self._evaluate_authorization(session, request)
        plan_id = 'plan-' + uuid.uuid4().hex[:12]
        plan = {
            'plan_id': plan_id, 'utterance_id': utterance['id'] if utterance else None,
            'intent_revision': intent_revision, 'generation': session.generation,
            'action': action, 'command_id': command_id, 'inputs': inputs,
            'clause': clause[:600], 'partial': bool(partial), 'risk': semantic.get('risk'),
            'effect_class': request.get('effect'), 'status': 'prepared' if command_id else 'unresolved',
            'authorization': decision, 'operation_id': None, 'prepared_at': self.clock(),
            'resolve_error': resolved.get('resolve_error') or (
                None if resolved.get('needs_observation') else resolved.get('error')),
            'needs_observation': resolved.get('needs_observation'), 'unseen': resolved.get('unseen'), 'error': resolved.get('error'),
            'unmatched': resolved.get('unmatched'), 'target_window': resolved.get('target_window'),
            'resolved': resolved.get('resolved'),
            'pointing': copy.deepcopy(resolved.get('pointing')),
            'observation': copy.deepcopy(resolved.get('observation')),
            'overlay_annotation': copy.deepcopy(resolved.get('overlay_annotation')),
        }
        key = f"{intent_revision}:{command_id}:{action}"
        earlier = session.prepared.get(session.prepared_by_intent.get(key) or '', {})
        if earlier.get('status') == 'prepared' and earlier.get('clause') == plan['clause']:
            return earlier
        session.prepared[plan_id] = plan
        session.prepared_by_intent[key] = plan_id
        if len(session.prepared) > 60:
            for old in list(session.prepared)[:-40]:
                if session.prepared[old].get('status') not in ('prepared',):
                    session.prepared.pop(old, None)
        elapsed = (self.clock() - started) * 1000.0
        self.metric('prepare_action_ms', elapsed)
        plan['prepare_ms'] = round(elapsed, 3)
        session.state = 'preparing' if not session.tts_active else session.state
        self._presence.attention(session.presence_session_id, mode='preparing')
        self._emit(session, 'action_prepared', {
            'plan_id': plan_id, 'intent_revision': intent_revision, 'action': action,
            'command_id': command_id, 'inputs': inputs, 'clause': plan['clause'],
            'partial': bool(partial), 'status': plan['status'],
            'authorization': {'decision': decision.get('decision'), 'category': decision.get('category'),
                              'reason_code': decision.get('reason_code')},
            'prepare_ms': plan['prepare_ms'], 'executed': False})
        return plan

    def _resolve_unlocked(self, session: LiveSession, semantic: dict[str, Any], clause: str) -> dict[str, Any]:
        snapshot = session.snapshot()
        self._lock.release()
        try:
            return self.action_resolver(snapshot, semantic, clause)
        finally:
            self._lock.acquire()

    def _authorization_request(self, session: LiveSession, semantic: dict[str, Any],
                               resolved: dict[str, Any], clause: str) -> dict[str, Any]:
        action = semantic.get('action')
        binding = resolved.get('resolved') if isinstance(resolved.get('resolved'), dict) else {}
        broker = self._broker()
        if binding.get('matched') is True and binding.get('risk') and hasattr(broker, '_command_request'):
            # Ask about exactly what CommandService will be asked for: a site is its address, not a missing window.
            try:
                return {**broker._command_request(resolved['command_id'], resolved.get('inputs') or {}, binding['risk'],
                                                  _trusted_authorization_target(resolved)), 'action': action}
            except PermissionError:
                # The window changed under us; without an identity the broker asks to look again.
                return {'effect': 'input', 'action_id': resolved['command_id'], 'command': resolved['command_id'],
                        'risk': binding['risk'], 'action': action, 'identity': {}}
        command_id = resolved.get('command_id') or semantic.get('command_id')
        inputs = resolved.get('inputs') if isinstance(resolved.get('inputs'), dict) else semantic.get('inputs') or {}
        effect = semantic.get('effect_class') or 'local_state'
        if action in ('pause', 'continue'):
            effect = 'conversation'
        identity: dict[str, Any] = {}
        if isinstance(resolved.get('target_window'), dict):
            tw = resolved['target_window']
            identity = {k: tw.get(k) for k in ('window_id', 'pid', 'process_name', 'app_key', 'title') if tw.get(k) is not None}
            if identity.get('app_key'):
                identity['app'] = identity['app_key']
            if identity.get('process_name'):
                identity['process'] = identity['process_name']
        if not identity:
            app = inputs.get('application') or inputs.get('app_id') or inputs.get('app') if isinstance(inputs, dict) else None
            if not app and isinstance(semantic.get('window'), dict):
                w = semantic['window']
                identity = {k: w.get(k) for k in ('window_id', 'pid', 'process_name', 'app_key', 'title') if w.get(k) is not None}
            if app:
                identity.update({'app': str(app), 'process': str(app)})
            if isinstance(inputs, dict):
                for key in ('window_id', 'pid'):
                    if inputs.get(key) is not None:
                        identity[key] = inputs[key]
        request = {
            'effect': effect, 'action_id': command_id,
            'command': command_id, 'risk': semantic.get('risk'),
            'action': action,
            'identity': identity, 'target': identity,
        }
        return request

    def _evaluate_authorization(self, session: LiveSession, request: dict[str, Any]) -> dict[str, Any]:
        if request.get('effect') == 'conversation':
            return {'decision': 'ALLOW', 'category': 'ALLOW_PERSISTENT', 'reason_code': 'CONVERSATION',
                    'reason': 'Conversación local.', 'level': 'P0'}
        if session.manual_mode:
            return {'decision': 'DENY', 'category': 'DENY', 'reason_code': 'MANUAL_CONTROL_ACTIVE',
                    'reason': 'El propietario mantiene control manual; requiere liberación explícita.'}
        broker = self._broker()
        if broker is None or not hasattr(broker, 'evaluate'):
            return {'decision': 'DENY', 'category': 'DENY', 'reason_code': 'NO_AUTHORIZATION_BROKER',
                    'reason': 'El broker de permisos no está disponible; no se ejecuta la acción.'}
        try:
            decision = broker.evaluate(session.conversation_id, request, live_session_id=session.live_session_id)
        except Exception as exc:
            decision = {'decision': 'DENY', 'category': 'DENY', 'reason_code': 'AUTHORIZATION_ERROR',
                        'reason': str(exc)[:240]}
        session.last_authorization = copy.deepcopy(decision)
        return decision

    def _execute_reflex(self, session: LiveSession, utterance: dict[str, Any] | None, semantic: dict[str, Any],
                        text: str, intent_revision: int, *, clause: str | None = None,
                        approval: dict[str, Any] | None = None) -> dict[str, Any]:
        action = semantic.get('action')
        from_model = bool((utterance or {}).get('from_model'))
        # An early action stays silent while the owner is still talking.
        say = (lambda *_args, **_kwargs: None) if (utterance or {}).get('quiet') else self._speak
        if session.manual_mode:
            return {'executed': False, 'reason': 'manual_control_active'}
        origin_generation, epoch, asked = (utterance or {}).get('generation_at_start', session.generation), session.order_epoch, session.awaiting_yes
        if origin_generation != session.generation:
            return {'executed': False, 'reason': 'stale_utterance_generation'}
        if session.closed or session.active_operation:
            if not session.closed:
                self._emit(session, 'action_deferred', {'reason': 'operation_pending', 'action': action,
                                                        'intent_revision': intent_revision})
            return {'executed': False, 'reason': 'session_closed' if session.closed else 'operation_pending'}
        if session.paused and action not in ('continue',):
            self._emit(session, 'action_deferred', {'reason': 'paused', 'action': action,
                                                    'intent_revision': intent_revision})
            return {'executed': False, 'reason': 'paused'}
        if session.emergency_stopped:
            self._emit(session, 'action_deferred', {'reason': 'emergency_stopped', 'action': action,
                                                    'intent_revision': intent_revision})
            return {'executed': False, 'reason': 'emergency_stopped'}
        if action in ('pause', 'continue'):
            self._apply_session_control_action(session, semantic, utterance, intent_revision)
            return {'executed': True, 'effect': 'conversation'}
        # A queued order was already final: new speech does not undo it, only a stop or a correction (generation) does.
        if (not (utterance or {}).get('queued') and intent_revision != session.tracker.intent_revision
                and intent_revision != session.intent_revision):
            self._emit(session, 'action_deferred', {'reason': 'stale_intent_revision', 'action': action})
            return {'executed': False, 'reason': 'stale_intent_revision'}
        clause_text = clause or text
        key = f"{intent_revision}:{semantic.get('command_id')}:{action}"
        plan = None
        plan_id = session.prepared_by_intent.get(key)
        if plan_id:
            candidate = session.prepared.get(plan_id)
            if candidate and candidate.get('status') == 'prepared' and candidate.get('intent_revision') == intent_revision:
                plan = candidate
        just_resolved = plan is None and self.action_resolver is not None
        if plan is None:
            plan = self._prepare_action(session, utterance, semantic, clause_text, partial=False,
                                        intent_revision=intent_revision)
            just_resolved = just_resolved and bool(plan) and plan.get('partial') is False
            if session.manual_mode or session.closed or session.active_operation or session.generation != origin_generation:
                if plan:
                    plan['status'] = 'invalidated'
                return {'executed': False, 'reason': 'cancelled_before_dispatch'}
        if plan is None:
            plan = {'plan_id': 'plan-' + uuid.uuid4().hex[:12], 'intent_revision': intent_revision,
                    'generation': session.generation, 'action': action,
                    'command_id': semantic.get('command_id'), 'inputs': dict(semantic.get('inputs') or {}),
                    'clause': clause_text[:600], 'status': 'prepared', 'authorization': None}
            session.prepared[plan['plan_id']] = plan
        if plan.get('status') in ('verified', 'executed', 'running'):
            return {'executed': False, 'reason': 'already_handled', 'plan_id': plan['plan_id']}
        if plan.get('status') == 'invalidated':
            self._emit(session, 'action_deferred', {'reason': 'prepared_invalidated', 'plan_id': plan['plan_id']})
            return {'executed': False, 'reason': 'prepared_invalidated'}
        # Resolve final action identity/observation and re-evaluate authorization
        # at execution time (grants can expire or be revoked while speaking).
        started = self.clock()
        resolved = {'command_id': plan.get('command_id'), 'inputs': dict(plan.get('inputs') or {}),
                    'pointing': plan.get('pointing'), 'observation': plan.get('observation'),
                    'overlay_annotation': plan.get('overlay_annotation'),
                    'target_window': plan.get('target_window'), 'resolved': plan.get('resolved'),
                    'needs_observation': plan.get('needs_observation'), 'unseen': plan.get('unseen'), 'error': plan.get('error'),
                    'unmatched': plan.get('unmatched'), 'resolve_error': plan.get('resolve_error')}
        if plan.get('unmatched'):
            # It sounded like an order but nothing here does it: the model answers instead.
            plan['status'] = 'invalidated'
            return {'executed': False, 'reason': 'unmatched'}
        if semantic.get('action') == 'switch_window' and isinstance(semantic.get('window'), dict):
            w = semantic['window']
            resolved['target_window'] = {k: w.get(k) for k in ('window_id', 'pid', 'title', 'process_name', 'app_key')}
        request = self._authorization_request(session, semantic, resolved, clause_text)
        self._emit(session, 'intent_ready', {
            'utterance_id': utterance['id'] if utterance else None, 'intent_revision': intent_revision,
            'plan_id': plan['plan_id'], 'action': action, 'command_id': resolved.get('command_id'),
            'partial': False, 'executable': True, 'prepared': True})
        self._emit(session, 'action_preparing', {
            'plan_id': plan['plan_id'], 'intent_revision': intent_revision,
            'action': action, 'command_id': resolved.get('command_id'), 'inputs': resolved.get('inputs'),
            'clause': clause_text[:400], 'generation': session.generation})
        self._presence.attention(session.presence_session_id, mode='preparing')
        self._emit(session, 'interaction_ready', {'plan_id': plan['plan_id']})
        if self.action_resolver is not None and not just_resolved:
            try:
                fresh = self._resolve_unlocked(session, semantic, clause_text)
                if not isinstance(fresh, dict):
                    raise ValueError('Resolución de acción inválida.')
                # Never inherit a stale partial's target or arguments.
                resolved = {k: copy.deepcopy(fresh.get(k)) for k in
                            ('command_id', 'inputs', 'target_window', 'resolved', 'needs_observation', 'unseen', 'error',
                             'pointing', 'observation', 'overlay_annotation')}
                if fresh.get('error') and not fresh.get('needs_observation'):
                    resolved['resolve_error'] = str(fresh['error'])[:240]
            except Exception as exc:
                resolved['resolve_error'] = str(exc)[:240]
            if session.closed or session.generation != origin_generation or session.order_epoch != epoch:
                plan['status'] = 'invalidated'
                return {'executed': False, 'reason': 'cancelled_before_dispatch'}
        command_id = resolved.get('command_id')
        inputs = resolved.get('inputs') if isinstance(resolved.get('inputs'), dict) else {}
        request = self._authorization_request(session, semantic, resolved, clause_text)
        decision = self._evaluate_authorization(session, request)
        plan['authorization'] = decision
        plan['command_id'] = command_id
        plan['inputs'] = inputs
        plan['target_window'] = resolved.get('target_window')
        plan['resolved'] = resolved.get('resolved')
        for key in ('pointing', 'observation', 'overlay_annotation'):
            plan[key] = copy.deepcopy(resolved.get(key))
        if from_model and decision.get('decision') == 'DENY':
            # Without permission a model must not learn which programs or tabs are open.
            message = self._emit_authorization_stop(session, utterance, plan, semantic, decision, intent_revision)
            return {'executed': False, 'reason': decision.get('reason_code'), 'decision': 'DENY', 'error': message}
        told = resolved.get('resolved') or {}
        if label := told.get('label'):
            semantic = {**semantic, 'speech': f'Le di a {label}.'}
        if told.get('speech'):
            semantic = {**semantic, 'speech': told['speech']}
        if (resolved.get('resolve_error') or not command_id) and action == 'open_app' and not from_model and not (utterance or {}).get('quiet') \
                and not (utterance or {}).get('understood') and self._task_route(session) is not None:
            # No program is called «chat hepat»: the model works out which name he said.
            plan['status'] = 'invalidated'
            return {'executed': False, 'reason': 'unmatched'}
        if resolved.get('resolve_error') or not command_id:
            message = resolved.get('resolve_error') or resolved.get('error') or 'No pude resolver una acción tipada para esa orden.'
            plan['status'] = 'failed'
            plan['error'] = message
            self._write_action_receipt(session, plan, {'state': 'failed', 'error': {'message': message}},
                                       clause_text, verified=False)
            self._emit(session, 'action_failed', {
                'plan_id': plan['plan_id'], 'intent_revision': intent_revision,
                'action': action, 'command_id': command_id, 'error': message[:600], 'verified': False})
            say(session, message[:240], kind='error')
            session.state = 'listening' if session.audio_active else 'idle'
            return {'executed': False, 'reason': 'unresolved', 'error': message[:240]}
        if resolved.get('unseen') and not from_model and decision.get('decision') != 'DENY' and not (utterance or {}).get('quiet') \
                and (semantic.get('guess') or tasks.wants_action(clause_text) and self._task_route(session) is not None):
            plan['status'] = 'invalidated'
            return {'executed': False, 'reason': 'unmatched'}
        if resolved.get('needs_observation') is True:
            plan['status'] = 'invalidated'
            message = str(resolved.get('error') or 'Necesito observar la ventana autorizada antes de hacerlo.')[:240]
            self._emit(session, 'needs_observation', {
                'plan_id': plan['plan_id'], 'action': action, 'command_id': command_id,
                'intent_revision': intent_revision,
                'reason': 'Necesito una observación autorizada y actual de la ventana antes de actuar.'})
            say(session, message, kind='clarification')
            session.state = 'listening' if session.audio_active else 'idle'
            return {'executed': False, 'reason': 'needs_observation', 'error': message}
        if decision.get('decision') != 'ALLOW':
            message = self._emit_authorization_stop(session, utterance, plan, semantic, decision, intent_revision)
            return {'executed': False, 'reason': decision.get('reason_code'), 'decision': decision.get('decision'), 'error': message}
        in_task = (utterance or {}).get('task')
        # What «sí» was said to: the same act on the same window, looked at again now.
        signature = json.dumps([command_id, label, {k: v for k, v in inputs.items() if k not in ('observation_id', 'x', 'y', 'control_id')}], sort_keys=True, default=str)
        if approval and approval['signature'] != signature:
            plan['status'] = 'invalidated'
            message = 'Ahora hay otra ventana delante, así que no lo hice. Dímelo otra vez.'
            say(session, message, kind='clarification')
            self._resume_listening(session, 'approval_changed')
            return {'executed': False, 'reason': 'approval_changed', 'error': message}

        def ask_owner(question: str) -> dict[str, Any]:
            plan['status'] = 'awaiting_permission'
            waiting = session.awaiting_yes
            if from_model and waiting and waiting['signature'] != signature and self.clock() < waiting['until']:
                # One question at a time: his «sí» must mean the one he heard.
                return {'executed': False, 'reason': 'permission_required',
                        'error': f'Primero falta que el usuario conteste «{waiting["question"]}». Espera su respuesta y vuelve a pedir esto.'}
            session.awaiting_yes = {'semantic': semantic, 'clause': clause_text, 'signature': signature, 'rest': [], 'question': question,
                                    'label': label or '', 'plan_id': plan['plan_id'], 'from_model': from_model, 'at': self.clock(), 'until': self.clock() + 30,
                                    'task': in_task, 'once': bool(in_task and (in_task['ask'] or self.always_confirm(command_id, inputs)))}
            self._emit(session, 'action_awaiting_permission', {
                'plan_id': plan['plan_id'], 'intent_revision': intent_revision, 'action': action, 'command_id': command_id,
                'clause': clause_text[:400], 'pending': True, 'say_yes': True, 'question': question, 'executed': False,
                'task': bool(in_task), 'whole_task': bool(in_task) and not session.awaiting_yes['once']})
            say(session, question, kind='permission')
            if not session.tts_active:
                self._resume_listening(session, 'waiting_for_yes')
            return {'executed': False, 'reason': 'needs_yes', 'error': f'Falta el «sí» del usuario. Pregúntale «{question}» y espera su '
                    'respuesta antes de pedir otra cosa: cuando diga «sí», AXX hace este paso solo.' if from_model else question}

        if (from_model or (utterance or {}).get('understood')) and (url := str(inputs.get('url') or '')) and url not in SITES.values() and not url.startswith('https://open.spotify.com/search/'):
            # Any address the model makes up can carry what it has read on this PC, even in the host name.
            host = urlsplit(url)
            if host.path.strip('/') or host.query or host.fragment:
                plan['status'] = 'invalidated'
                return {'executed': False, 'reason': 'address_refused', 'error': 'Esa dirección la tiene que abrir el usuario.'}
            his = plain(in_task['said'] if in_task else (utterance or {}).get('words') or '')
            if host.netloc.removeprefix('www.') not in re.sub(r'\s+(?:punto|dot)\s+', '.', his):
                return ask_owner(f'¿Abro {host.netloc}?')
        if in_task and in_task['ask']:
            return ask_owner(in_task['ask'])
        if from_model and (question := owner_question(command_id, inputs)):
            return ask_owner(question)
        if self.action_executor is None:
            plan['status'] = 'failed'
            self._emit(session, 'action_failed', {
                'plan_id': plan['plan_id'], 'intent_revision': intent_revision, 'action': action,
                'command_id': command_id, 'error': 'El ejecutor local de acciones no está conectado.',
                'verified': False})
            return {'executed': False, 'reason': 'no_executor'}
        if (session.closed or session.paused or session.emergency_stopped
                or session.generation != origin_generation):
            plan['status'] = 'invalidated'
            return {'executed': False, 'reason': 'cancelled_before_dispatch'}
        # Fencing + operation registration before dispatch.
        expected_intent = session.tracker.intent_revision
        expected_generation = session.generation
        expected_fence = self._presence_fence(session)
        operation_id = 'liveop-' + uuid.uuid4().hex[:16]
        plan['status'] = 'running'
        plan['operation_id'] = operation_id
        plan['started_at'] = started
        plan['generation'] = expected_generation
        session.active_operation = {'operation_id': operation_id, 'plan_id': plan['plan_id'],
                                    'action': action, 'command_id': command_id,
                                    'intent_revision': intent_revision,
                                    'generation': expected_generation, 'started_at': started}
        session.operation_ids.append(operation_id)
        session.state = 'acting'
        self._presence.attention(session.presence_session_id, mode='acting')
        self._emit(session, 'action_started', {
            'plan_id': plan['plan_id'], 'operation_id': operation_id, 'action': action,
            'command_id': command_id, 'inputs': inputs, 'clause': clause_text[:400],
            'intent_revision': intent_revision, 'generation': expected_generation,
            'lease': {'fence': expected_fence, 'expires_at': self.clock() + 30.0}})
        if (session.closed or session.paused or session.emergency_stopped
                or session.generation != expected_generation):
            plan['status'] = 'invalidated'
            return {'executed': False, 'reason': 'cancelled_before_dispatch'}
        executor_plan = {**plan, 'operation_id': operation_id,
                         'owner_order': not from_model or bool(in_task) and not in_task['by_model'],
                         'owner_said_yes': approval is not None or bool(in_task) and not self.always_confirm(command_id, inputs) and (
                             in_task['allowed'] or not in_task['by_model'] and not in_task['unsure'] and self.clock() < session.task_allowed_until),
                         'expected_intent_revision': expected_intent,
                         'expected_generation': expected_generation,
                         'presence_session_id': session.presence_session_id,
                         'presence_fence': expected_fence}
        receipt: dict[str, Any] = {}
        error_text = None
        try:
            # All callers enter holding the session lock. Keep audio, Stop and
            # cancellation responsive while CommandService waits for the host.
            snapshot = session.snapshot()
            self._lock.release()
            try:
                outcome = self.action_executor(snapshot, {**semantic, 'command_id': command_id,
                                                          'inputs': inputs}, text, executor_plan)
            finally:
                self._lock.acquire()
            if isinstance(outcome, dict):
                receipt = dict(outcome)
                if isinstance(receipt.get('resolved'), dict) and not receipt.get('command_id'):
                    receipt = receipt['resolved']
            else:
                error_text = 'El ejecutor devolvió un recibo inválido.'
        except Exception as exc:
            error_text = str(exc)[:600]
            receipt = {'state': 'failed', 'error': {'code': getattr(exc, 'code', type(exc).__name__),
                                                    'message': error_text}}
        finished = self.clock()
        with self._lock:
            if session.active_operation and session.active_operation.get('operation_id') == operation_id:
                known_terminal = (receipt.get('operation_id') == operation_id
                    and receipt.get('command_id') == command_id
                    and (verified_command_receipt(receipt) or receipt.get('state') == 'cancelled'
                         or (receipt.get('state') == 'failed'
                             and (receipt.get('evidence') or {}).get('effect_uncertain') is False)))
                if session.manual_mode and not known_terminal:
                    session.control_state = 'attention_required'
                    session.control_owner = 'unknown'
                    self._emit(session, 'action.cancel_unconfirmed', {'operation_id': operation_id})
                else:
                    session.active_operation = None
            # A late verified effect is always preserved and never reported as
            # cancelled/failed just because a newer intent arrived meanwhile.
            real_operation = operation_id
            stale = (session.closed or expected_generation != session.generation
                     or expected_intent != session.tracker.intent_revision
                     or expected_fence != self._presence_fence(session))
            if (receipt.get('operation_id', operation_id) != operation_id
                    or receipt.get('command_id', command_id) != command_id):
                error_text = 'El recibo no corresponde a esta operación.'
            needs_permission = bool(receipt.get('needs_permission'))
            if from_model and not in_task and not needs_permission and session.awaiting_yes is asked:
                # The conversation moved on to something else: a later «sí» is not about the old question.
                self._drop_ask(session)
            if needs_permission and receipt.get('approvable') and not error_text and session.order_epoch == epoch and not (
                    session.closed or session.paused or session.emergency_stopped or session.manual_mode):
                if from_model and not utterance.get('in_words'):
                    # Bare coordinates or keys cannot be put to the owner as a question he understands.
                    return {'executed': False, 'reason': 'permission_required', 'error': 'Pídelo con tool «order» y las palabras del usuario.'}
                if in_task and not self.always_confirm(command_id, inputs):
                    what = in_task['what']
                    return ask_owner(f'¿Hago yo todo esto: {what if len(what) <= 240 else what[:240].rsplit(" ", 1)[0] + " y algo más que no te leo"}?')
                spoken = str(semantic.get('speech') or '').rstrip('.')
                return ask_owner(
                    receipt.get('question') or told.get('question') or
                    (f'¿Le doy a {label}?' if label else '¿Lo escribo?' if action == 'type_text'
                     else f'¿{spoken}?' if action in ('hotkey', 'scroll', 'back') and spoken else '¿Lo hago?'))
            if needs_permission and not stale and not error_text:
                plan['status'] = 'awaiting_permission'
                message = self._emit_authorization_stop(session, utterance, plan, semantic, {
                    'decision': 'ASK', 'category': 'ASK_ONCE', 'reason_code': 'EXECUTOR_PERMISSION_REQUIRED',
                    'reason': str(receipt.get('reason') or receipt.get('content') or 'Se requiere autorización.')[:400]},
                    intent_revision)
                return {'executed': False, 'reason': 'permission_required', 'error': message}
            state = str(receipt.get('state') or '')
            error_obj = receipt.get('error') if isinstance(receipt.get('error'), dict) else None
            verified = not error_text and not needs_permission and verified_command_receipt(receipt)
            # Raw executor extras cannot authorize an overlay. Only backend UIA
            # provenance and the current LIVE fence can supply pointing below.
            receipt.pop('pointing', None)
            if verified:
                pointing = self._verified_live_pointing(session, plan, expected_fence, intent_revision)
                if pointing is not None:
                    receipt['pointing'] = pointing
                plan['status'] = 'verified'
                plan['verified_at'] = finished
                plan['receipt'] = self._sanitize_receipt(receipt)
                verified_effect = {
                    'operation_id': real_operation, 'command_id': command_id, 'action': action,
                    'clause': clause_text[:400], 'state': 'verified', 'at': finished,
                    'receipt_state': state or 'succeeded', 'postconditions_passed': receipt.get('postconditions_passed'),
                    'intent_revision': intent_revision, 'generation': expected_generation,
                }
                session.verified_effects.append(verified_effect)
                session.verified_effects = session.verified_effects[-100:]
                self._write_action_receipt(session, plan, receipt, clause_text, verified=True)
                elapsed = (finished - started) * 1000.0
                self.metric('simple_action_verified_ms', elapsed)
                self.turn_tracer.mark(session.live_session_id, 'tool.dispatched', execution_id=real_operation, mono_ms=started * 1000.0)
                self.turn_tracer.mark(session.live_session_id, 'tool.first_effect', execution_id=real_operation, mono_ms=finished * 1000.0)
                self.turn_tracer.mark(session.live_session_id, 'tool.completed', execution_id=real_operation, mono_ms=finished * 1000.0)
                self._emit(session, 'action_verified', {
                    'plan_id': plan['plan_id'], 'operation_id': real_operation,
                    'stale': stale,
                    'intent_revision': intent_revision, 'generation': expected_generation,
                    'action': action, 'command_id': command_id, 'inputs': inputs,
                    'clause': clause_text[:400], 'verified': True,
                    'receipt': plan['receipt'], 'elapsed_ms': round(elapsed, 3),
                    'inference': False,
                    'verified_effect_preserved': bool(expected_generation != session.generation or
                                                       intent_revision != session.intent_revision),
                    **({'pointing': pointing} if pointing is not None else {})})
                if stale:
                    # Interrupted mid-flight but effect verified: keep receipt and
                    # do not speak stale success over the newer user turn.
                    return {'executed': True, 'verified': True, 'stale_after_verify': True,
                            'operation_id': real_operation}
                session.state = 'verifying'
                self._presence.attention(session.presence_session_id, mode='verifying')
                self.budget_action_without_inference(session)
                speech = self._verified_speech(semantic, receipt)
                say(session, speech, kind='action_result')
                session.state = 'listening' if session.audio_active and not session.tts_active else session.state
                if session.audio_active and not session.tts_active:
                    self._emit(session, 'listening_resumed', {'reason': 'action_verified'})
                return {'executed': True, 'verified': True, 'operation_id': real_operation,
                        'receipt': plan['receipt'], 'elapsed_ms': elapsed}
            evidence = receipt.get('evidence') if isinstance(receipt.get('evidence'), dict) else {}
            if (not error_text and state == 'unknown' and evidence.get('accepted') is True
                    and evidence.get('verification') in ('input_delivery_only', 'os_handoff')):
                # Windows took the key or the launch, but nothing here can read its effect: say what was sent, never that it worked.
                plan['status'] = 'executed'
                plan['receipt'] = self._sanitize_receipt(receipt)
                self._write_action_receipt(session, plan, receipt, clause_text, verified=False)
                launched = evidence['verification'] == 'os_handoff'
                self._emit(session, 'action_delivered', {
                    'plan_id': plan['plan_id'], 'operation_id': real_operation, 'intent_revision': intent_revision,
                    'stale': stale,
                    'generation': expected_generation, 'action': action, 'command_id': command_id, 'inputs': inputs,
                    'verified': False, 'receipt': plan['receipt'], 'inference': False})
                if action == 'scroll' and not stale:
                    session.context['last_scroll_direction'] = 'up' if inputs.get('delta_y', 0) > 0 else 'down'
                if not stale:
                    say(session, 'Lo mandé a abrir, pero todavía no veo su ventana.' if launched
                        else ' '.join(filter(None, (str(semantic.get('speech') or 'Enviado.'), evidence.get('note')))), kind='action_result')
                    session.state = 'listening' if session.audio_active and not session.tts_active else session.state
                return {'executed': True, 'verified': False, 'delivered': True, 'operation_id': real_operation,
                        'receipt': plan['receipt']}
            # Failed / unverified / unknown effect: never claim success.
            message = error_text or (error_obj or {}).get('message') or receipt.get('message') or 'La acción no se completó o no pudo verificarse.'
            plan['status'] = 'failed'
            plan['error'] = str(message)[:600]
            plan['receipt'] = self._sanitize_receipt(receipt)
            self._write_action_receipt(session, plan, receipt, clause_text, verified=False)
            self._emit(session, 'action_failed', {
                'plan_id': plan['plan_id'], 'operation_id': real_operation,
                'stale': stale,
                'intent_revision': intent_revision, 'generation': expected_generation,
                'action': action, 'command_id': command_id, 'inputs': inputs,
                'error': str(message)[:600], 'receipt': plan['receipt'], 'verified': False,
                'inference': False})
            if not stale:
                say(session, f'No pude completarlo: {str(message)[:200]}' if message else
                    'No pude completar esa acción; no la marqué como realizada.', kind='error')
                session.state = 'listening' if session.audio_active and not session.tts_active else 'idle'
            return {'executed': False, 'reason': 'failed', 'verified': False, 'error': str(message)[:300]}

    def _verified_live_pointing(self, session: LiveSession, plan: dict[str, Any],
                                fence: int, intent_revision: int) -> dict[str, Any] | None:
        if (plan.get('command_id') != 'axx.desktop.pointer.move' or not plan.get('pointing')
                or session.closed or session.paused or session.manual_mode or session.emergency_stopped
                or session.generation != plan.get('generation') or session.intent_revision != intent_revision
                or type(fence) is not int or fence <= 0):
            return None
        try:
            from backend.actions.windows_automation import verified_pointing_metadata
            metadata = verified_pointing_metadata(plan['pointing'], plan.get('observation'))
            target = plan.get('target_window') or {}
            if (metadata['point'] != plan.get('inputs')
                    or metadata['window_id'] != target.get('window_id') or metadata['pid'] != target.get('pid')
                    or not self._presence.check_fence(session.presence_session_id, fence)):
                return None
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, AttributeError):
            return None
        return {**metadata, 'live_session_id': session.live_session_id,
                'intent_revision': intent_revision, 'fencing_token': fence}

    def _presence_fence(self, session: LiveSession) -> int:
        try:
            return int(self._presence.status(session.presence_session_id).get('fence', 0))
        except Exception:
            return session.presence_fence

    def budget_action_without_inference(self, session: LiveSession) -> None:
        session.budget['actions_without_inference'] += 1
        session.budget['by_route']['R0'] = session.budget['by_route'].get('R0') or {'calls': 0, 'tok': 0, 'usd': 0.0}
        session.budget['by_route']['R0']['calls'] = session.budget['by_route']['R0'].get('calls', 0) + 1

    def _verified_speech(self, semantic: dict[str, Any], receipt: dict[str, Any]) -> str:
        content = receipt.get('content') if isinstance(receipt.get('content'), str) else None
        # «completé «Entrada sobre ventana observada»» is a receipt title, not something to say out loud.
        if content and content.strip() and not content.startswith('Listo, completé «'):
            return content.strip()[:600]
        speech = str(semantic.get('speech') or 'Listo, la acción quedó verificada.').strip()
        note = (receipt.get('evidence') or {}).get('note')
        return f'{speech} {note}'[:600] if note else speech[:600]

    @staticmethod
    def _sanitize_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
        allowed = {}
        for key in ('operation_id', 'command_id', 'state', 'postconditions_passed', 'error',
                    'inputs', 'output', 'verification', 'evidence', 'elapsed_ms', 'pointing'):
            if key in receipt and key != 'image' and key != 'screenshot':
                value = receipt[key]
                if key in ('output', 'evidence') and isinstance(value, (dict, list)):
                    encoded = json.dumps(value, ensure_ascii=False)
                    value = value if len(encoded) <= 6000 else {'truncated': encoded[:6000]}
                allowed[key] = value
        return allowed

    def _write_action_receipt(self, session: LiveSession, plan: dict[str, Any], receipt: dict[str, Any],
                              clause: str, *, verified: bool) -> None:
        record = {
            'live_session_id': session.live_session_id, 'conversation_id': session.conversation_id,
            'mission_id': session.mission_id, 'plan_id': plan.get('plan_id'),
            'operation_id': plan.get('operation_id') or receipt.get('operation_id'),
            'command_id': plan.get('command_id') or receipt.get('command_id'),
            'clause': clause[:600], 'state': plan.get('status'),
            'inputs': plan.get('inputs') or receipt.get('inputs') or {},
            'verified': bool(verified), 'receipt': self._sanitize_receipt(receipt),
            'intent_revision': plan.get('intent_revision'),
            'generation': plan.get('generation') or session.generation,
            'at': self.wall_clock(), 'mono_ms': round(self.clock() * 1000.0, 3),
            'inference': False, 'route': 'R0',
            'preserved_verified_effects': len(session.verified_effects),
        }
        self._append_jsonl(self.actions_path, record)
        try:
            with self._lock, self._db:
                self._db.execute('''INSERT INTO axx_live_actions
                    (live_session_id, operation_id, command_id, clause, state, inputs_json, receipt_json,
                     created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)''',
                    (session.live_session_id, record['operation_id'], record['command_id'],
                     record['clause'], record['state'], json.dumps(record['inputs'], ensure_ascii=False),
                     json.dumps(record['receipt'], ensure_ascii=False), record['at'], record['at']))
        except (sqlite3.Error, ValueError):
            pass

    def _emit_authorization_stop(self, session: LiveSession, utterance: dict[str, Any] | None,
                                 plan: dict[str, Any], semantic: dict[str, Any],
                                 decision: dict[str, Any], intent_revision: int) -> str:
        status = decision.get('decision')
        message = {'ASK': 'Necesito tu autorización para hacerlo. Actívala en el modo de asistencia de este chat.',
                   'REQUIRE_REOBSERVATION': 'Necesito observar de nuevo el objetivo antes de actuar.',
                   'REQUIRE_OS_AUTH': 'Windows necesita tu autenticación para continuar.', 'WAIT_RESOURCE': '',
                   }.get(status, 'No puedo hacerlo con la autorización actual.')
        base = {'plan_id': plan.get('plan_id'), 'intent_revision': intent_revision,
                'action': semantic.get('action'), 'command_id': plan.get('command_id') or semantic.get('command_id'),
                'inputs': plan.get('inputs') or semantic.get('inputs') or {},
                'clause': plan.get('clause'), 'authorization': {
                    'decision': status, 'category': decision.get('category'),
                    'reason_code': decision.get('reason_code'), 'reason': decision.get('reason'),
                    'ask_once': bool(decision.get('ask_once')), 'ask_each': bool(decision.get('ask_each')),
                    'level': decision.get('level')},
                'executed': False}
        if status == 'ASK':
            plan['status'] = 'awaiting_permission'
            self._emit(session, 'permission_required', {**base, 'ask': True})
            self._emit(session, 'action_awaiting_permission', {**base, 'pending': True})
        elif status == 'REQUIRE_REOBSERVATION':
            plan['status'] = 'awaiting_observation'
            self._emit(session, 'needs_observation', {**base, 'pending': True})
        elif status == 'REQUIRE_OS_AUTH':
            plan['status'] = 'awaiting_os_auth'
            self._emit(session, 'os_auth_required', {**base, 'pending': True})
        elif status == 'WAIT_RESOURCE':
            plan['status'] = 'waiting_resource'
            self._emit(session, 'wait_resource', {**base, 'pending': True})
        else:
            plan['status'] = 'denied'
            self._emit(session, 'action_denied', {**base, 'denied': True, 'reason': decision.get('reason')})
        if message and not (utterance or {}).get('quiet'):
            self._speak(session, message, kind='permission')
        if not session.tts_active and session.audio_active and not session.paused:
            session.state = 'listening'
            self._emit(session, 'listening_resumed', {'reason': 'authorization_required'})
        return message

    # ------------------------------------------------------------------
    # TTS streaming phrases + heard-only memory
    # ------------------------------------------------------------------
    @staticmethod
    def _semantic_phrases(text: str, max_len: int = 110) -> list[str]:
        clean = re.sub(r'\s+', ' ', str(text or '')).strip()
        if not clean:
            return []
        parts = re.split(r'(?<=[.!?…])\s+|(?<=[;:])\s+', clean)
        phrases: list[str] = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if len(part) <= max_len:
                phrases.append(part)
                continue
            # Split long sentence at clause boundaries/commas without cutting
            # words; keep each phrase short for streaming TTS.
            while len(part) > max_len:
                cut = max(part.rfind(', ', 0, max_len), part.rfind(' y ', 0, max_len),
                          part.rfind(' pero ', 0, max_len), part.rfind(' ', 0, max_len))
                if cut <= 0:
                    cut = max_len
                phrases.append(part[:cut].strip(' ,;'))
                part = part[cut:].strip(' ,;')
            if part:
                phrases.append(part)
        return [p[:max_len] for p in phrases if p][:12]

    def _speak(self, session: LiveSession, text: str, *, kind: str = 'assistant') -> dict[str, Any]:
        value = str(text or '').strip()
        if kind == 'action_result' and value.startswith(('Listo,', 'Listo.')):
            # The same fact, not the same word every time.
            session.results_spoken += 1
            value = RESULT_OPENERS[(session.results_spoken - 1) % len(RESULT_OPENERS)] + value[5:]
        if not value:
            return {'spoken': False, 'reason': 'empty'}
        silent = bool(session.profile.get('tts', {}).get('silent_mode'))
        phrases = self._semantic_phrases(value)
        if self._native_active(session):
            # Native Live owns the single assistant voice. Local actions still
            # emit captions/events, but no local TTS is started in parallel.
            session.tts_generation += 1
            tts_generation = session.tts_generation
            session.tts_text = value[:1200]
            session.tts_phrases = phrases
            session.tts_heard = ''
            self._emit(session, 'assistant_reply', {
                'text': session.tts_text, 'phrases': phrases, 'kind': kind,
                'tts_generation': tts_generation, 'generation': session.generation,
                'intent_revision': session.intent_revision, 'streaming': True,
                'reuse_existing_voices': False, 'tts_active': False,
                'native_audio': True, 'tts_provider': 'gemini_live_native',
                'speech_owner': 'native_live'})
            return {'spoken': False, 'reason': 'native_audio_owner', 'native_audio': True,
                    'tts_generation': tts_generation, 'phrases': phrases,
                    'text': session.tts_text}
        if silent:
            self._emit(session, 'assistant_message', {'text': value[:1200], 'kind': kind,
                                                      'tts': None, 'silent': True,
                                                      'intent_revision': session.intent_revision})
            return {'spoken': False, 'reason': 'silent_mode', 'text': value}
        session.tts_generation += 1
        tts_generation = session.tts_generation
        session.tts_text = value[:1200]
        session.tts_phrases = phrases
        session.tts_heard = ''
        session.tts_active = bool(session.sender) or session.socket_attached
        session.tts_generation_started_at = self.clock()
        session.state = 'speaking' if session.tts_active else session.state
        self._presence.attention(session.presence_session_id, mode='speaking', tts_playing=session.tts_active)
        self._emit(session, 'assistant_reply', {
            'text': session.tts_text, 'phrases': phrases, 'kind': kind,
            'tts_generation': tts_generation, 'generation': session.generation,
            'intent_revision': session.intent_revision, 'streaming': True,
            'reuse_existing_voices': True, 'tts_active': session.tts_active})
        self._emit(session, 'tts_start', {
            'tts_generation': tts_generation, 'phrases': phrases,
            'text': session.tts_text, 'generation': session.generation,
            'tts_active': session.tts_active,
            'voice_mode': 'existing_axx_reader_or_webaudio',
            'semantic_phrases': True})
        self.turn_tracer.mark(
            session.live_session_id, 'tts.request.started',
            bridge_phrase=kind in ('progress', 'ack', 'bridge'),
            meta={'kind': kind, 'chars': len(session.tts_text)},
        )
        return {'spoken': session.tts_active, 'tts_generation': tts_generation,
                'phrases': phrases, 'text': session.tts_text}

    def _resume_listening(self, session: LiveSession, reason: str) -> None:
        session.state = 'listening' if session.audio_active and not session.paused else 'idle'
        if session.audio_active and not session.paused and not session.closed:
            self._presence.attention(session.presence_session_id, mode='listening', tts_playing=False)
            self._emit(session, 'listening_resumed', {'reason': reason})

    # ------------------------------------------------------------------
    # Barge-in finalization / corrections
    # ------------------------------------------------------------------
    @staticmethod
    def _is_explicit_partial_correction(text: str, classification: dict[str, Any]) -> bool:
        """Gate provisional cancellation to clear correction/redirect leads.

        `classify_interruption` also calls ordinary new speech a CORRECTION while
        TTS is active. That broad final policy is useful for routing, but is too
        uncertain to cancel an operation on a partial ASR hypothesis. Requiring a
        correction marker keeps backchannels and ordinary new requests untouched.
        """
        if classification.get('type') not in ('CORRECTION', 'CHANGE_TARGET'):
            return False
        low = proto.plain(text).strip()
        explicit_lead = bool(re.match(
            r'^(?:no\s*[,;:]|no\s+(?:mejor|era)\b|mejor\b|corrige\b|correcci[oó]n\b|'
            r'perd[oó]n\b|era\b|en\s+el\s+otro\b|la\s+otra\b|eso\s+no\b)',
            low, re.I))
        if classification.get('reason') in ('correction', 'change_target'):
            return explicit_lead
        # These are unambiguous redirect phrases, but the broader classifier
        # labels them as new spoken requests rather than CHANGE_TARGET.
        return bool(classification.get('reason') == 'new_spoken_request'
                    and re.match(r'^(?:en\s+el\s+otro|la\s+otra|eso\s+no)\b', low, re.I))

    def _finalize_barge_in(self, session: LiveSession, utterance: dict[str, Any], text: str,
                           update: dict[str, Any]) -> dict[str, Any]:
        classification = proto.classify_interruption(text, active_kind='speaking')
        if self._ensure_systemone() is not None:
            try:
                self._systemone_advisory(
                    session, 'backchannel' if classification['type'] in ('BACKCHANNEL', 'QUESTION')
                    else 'correction', text,
                    state={'active_tts': True, 'has_active_operation': bool(session.active_operation)})
            except Exception:
                pass
        # Questions keep their own classification even if the question is also a command-like sentence.
        utterance['classification'] = classification
        self._apply_interruption(session, utterance, classification, final=True)
        if classification['type'] == 'BACKCHANNEL':
            session.utterance = None
            return update
        if classification['type'] in ('CORRECTION', 'CHANGE_TARGET') and (update['analysis']['executable'] or proto.stop_lead(text)):
            # The corrected instruction becomes the new intent under a new revision.
            utterance['generation_at_start'] = session.generation
            corrected = str(classification.get('corrected_text') or text).strip()
            corrected_update = session.tracker.update(corrected, final=True, now=self.clock())
            # The panel drops anything numbered before the interruption: without this the answer never reaches it.
            self._sync_intent_revision(session, corrected_update)
            self._contextualize_update(session, corrected_update)
            self._emit(session, 'correction_applied', {
                'original_text': text, 'corrected_text': corrected,
                'intent_revision': corrected_update['intent_revision'],
                'generation': session.generation})
            return self._dispatch_final_text(session, utterance, corrected, corrected_update)
        if session.task and classification['type'] != 'PAUSE' and session.task.takes(text, update['analysis'], update.get('preview') or {}):
            session.utterance = None
            return update
        if classification['type'] in ('QUESTION', 'CORRECTION', 'CHANGE_TARGET'):
            # Questions and non-executable corrections go to the existing chat/model path.
            if text.strip():
                self._request_followup(session, text, source='barge_in_' + classification['type'].lower(),
                                       intent_revision=session.intent_revision, primary=None)
        session.utterance = None
        return update

    def _apply_interruption(self, session: LiveSession, utterance: dict[str, Any],
                            classification: dict[str, Any], *, final: bool) -> None:
        kind = classification.get('type')
        old_tts = (utterance.get('tts_snapshot') or {}).get('generation', session.tts_generation)
        provisional_correction_done = (
            kind in ('CORRECTION', 'CHANGE_TARGET') and utterance.get('provisional_cancel_attempted'))
        if (kind != 'BACKCHANNEL' and not provisional_correction_done
                and session.native_bridge is not None and self._native_active(session)):
            reason = ('emergency_stop' if kind == 'EMERGENCY_STOP' else
                      'cancel_session' if kind == 'CANCEL_SESSION' else 'barge_in')
            try:
                session.native_bridge.interrupt(reason=reason)
            except Exception:
                pass
        if not final:
            if kind in ('EMERGENCY_STOP', 'CANCEL_SESSION'):
                cancelled = self._cancel_active_work(session, reason=kind.lower())
                self._emit(session, 'interruption_classified', {
                    'classification': classification, 'final': False,
                    'tts_generation': old_tts, 'cancelled_operations': cancelled,
                    'verified_effects_preserved': len(session.verified_effects)})
                if kind == 'EMERGENCY_STOP':
                    session.emergency_stopped = True
                    session.paused = True
                    session.audio_active = False
                    self._emit(session, 'emergency_stop', {'reason': classification.get('reason'),
                                                           'audio_stopped': True,
                                                           'cancelled_operations': cancelled})
                else:
                    session.paused = True
                    self._emit(session, 'cancel_session_requested', {'reason': 'cancel_session'})
            elif kind == 'CANCEL_TASK':
                cancelled = self._halt(session, classification.get('text'))
                session.paused = False
                self._emit(session, 'interruption_classified', {
                    'classification': classification, 'final': False,
                    'tts_generation': old_tts, 'cancelled_operations': cancelled,
                    'verified_effects_preserved': len(session.verified_effects)})
            elif (kind in ('CORRECTION', 'CHANGE_TARGET')
                    and self._is_explicit_partial_correction(
                        str(classification.get('text') or ''), classification)):
                if utterance.get('provisional_cancel_attempted'):
                    return
                cancelled = self._cancel_active_work(session, reason='barge_in_' + kind.lower())
                utterance['provisional_cancel_attempted'] = True
                utterance['provisional_cancelled_operations'] = list(cancelled)
                self._emit(session, 'interruption_classified', {
                    'classification': classification, 'final': False, 'provisional': True,
                    'tts_generation': old_tts, 'cancelled_operations': cancelled,
                    'verified_effects_preserved': len(session.verified_effects)})
            elif kind == 'PAUSE':
                session.paused = True
                self._emit(session, 'interruption_classified', {
                    'classification': classification, 'final': False,
                    'tts_generation': old_tts, 'verified_effects_preserved': len(session.verified_effects)})
                self._emit(session, 'paused', {'reason': 'barge_in_pause'})
            return
        # Final classification.
        emit_data = {'classification': classification, 'final': True, 'tts_generation': old_tts,
                     'verified_effects_preserved': len(session.verified_effects)}
        if kind == 'BACKCHANNEL':
            self._emit(session, 'interruption_classified', emit_data)
            self._emit(session, 'backchannel', {'text': classification.get('text'),
                                                'during_tts': True, 'resumed': True})
            pending = session.barge_in_pending or {}
            remaining = pending.get('remaining_text') or ''
            if remaining and session.socket_attached and not session.closed:
                session.tts_active = True
                session.state = 'speaking'
                session.tts_text = remaining
                session.tts_phrases = self._semantic_phrases(remaining)
                session.tts_heard = ''
                session.tts_generation += 1
                self._presence.attention(session.presence_session_id, mode='speaking', tts_playing=True)
                self._emit(session, 'tts_resume', {
                    'tts_generation': session.tts_generation, 'previous_generation': old_tts,
                    'remaining_text': remaining, 'phrases': session.tts_phrases,
                    'reason': 'backchannel', 'generation': session.generation,
                    'note': 'La tarea no se canceló; solo se reanuda lo no escuchado.'})
            else:
                session.tts_active = False
                session.state = 'listening' if session.audio_active else 'idle'
            session.barge_in_pending = None
            return
        if kind == 'EMERGENCY_STOP':
            cancelled = self._cancel_active_work(session, reason='emergency_stop')
            session.emergency_stopped = True
            session.paused = True
            session.audio_active = False
            session.state = 'interrupted'
            self._invalidate_prepared(session, reason='emergency_stop')
            self._emit(session, 'interruption_classified', {**emit_data, 'cancelled_operations': cancelled})
            self._emit(session, 'emergency_stop', {'reason': 'emergency_stop', 'audio_stopped': True,
                                                   'cancelled_operations': cancelled,
                                                   'verified_effects_preserved': len(session.verified_effects)})
            self._presence.attention(session.presence_session_id, mode='interrupted', tts_playing=False)
            return
        if kind == 'CANCEL_SESSION':
            self._emit(session, 'interruption_classified', emit_data)
            self._emit(session, 'cancel_session_requested', {'reason': 'cancel_session'})
            self.stop_session(session.live_session_id, 'cancel_session')
            return
        if kind == 'CANCEL_TASK':
            cancelled = self._halt(session, classification.get('text'))
            session.state = 'listening' if session.audio_active and not session.paused else 'interrupted'
            self._emit(session, 'interruption_classified', {**emit_data, 'cancelled_operations': cancelled})
            self._emit(session, 'work_cancelled', {
                'reason': 'cancel_task', 'cancelled_operations': cancelled,
                'verified_effects_preserved': len(session.verified_effects),
                'state': 'listening' if session.audio_active and not session.paused else 'interrupted'})
            self._presence.attention(session.presence_session_id, mode=session.state, tts_playing=False)
            if session.audio_active and not session.paused:
                self._emit(session, 'listening_resumed', {'reason': 'barge_in_cancelled_task'})
            session.barge_in_pending = None
            return
        if kind == 'PAUSE':
            session.paused = True
            session.state = 'interrupted'
            self._emit(session, 'interruption_classified', emit_data)
            self._emit(session, 'paused', {'reason': 'barge_in_pause'})
            self._presence.attention(session.presence_session_id, mode='interrupted', tts_playing=False)
            session.barge_in_pending = None
            return
        # QUESTION or CORRECTION: stop stale planning/generation; cancel only
        # active unverified operation for corrections, preserve verified effects.
        session.intent_revision += 1
        session.generation += 1
        session.order_epoch += 1
        self._invalidate_prepared(session, reason='barge_in_' + kind.lower())
        if kind in ('CORRECTION', 'CHANGE_TARGET'):
            if utterance.get('provisional_cancel_attempted'):
                cancelled = list(utterance.get('provisional_cancelled_operations') or [])
            else:
                cancelled = self._cancel_active_work(session, reason='barge_in_' + kind.lower())
        else:
            cancelled = []
        self._emit(session, 'interruption_classified', {**emit_data, 'cancelled_operations': cancelled})
        self._emit(session, 'planning_cancelled', {'reason': kind.lower(),
                                                   'tts_generation': old_tts,
                                                   'generation': session.generation,
                                                   'intent_revision': session.intent_revision,
                                                   'verified_effects_preserved': len(session.verified_effects)})
        session.tts_active = False
        session.state = 'understanding'
        self._presence.attention(session.presence_session_id, mode='understanding', tts_playing=False)
        session.barge_in_pending = None

    def _halt(self, session: LiveSession, text: Any) -> list[str]:
        """«para» holds the task under way: AXX goes on hearing, «sigue» resumes it and «olvídalo» drops it."""
        if session.task and (proto.stop_lead(text) or {}).get('hold'):
            session.task.pause()
            return self._cancel_active_work(session, reason='task_paused')
        return self._cancel_active_work(session, reason='cancel_task')

    def _cancel_active_work(self, session: LiveSession, *, reason: str,
                            previous: dict[str, Any] | None = None) -> list[str]:
        session.order_epoch += 1
        self._drop_ask(session)
        if session.task and reason not in ('task_paused', 'session_paused', 'barge_in_correction', 'barge_in_change_target',
                                           'text_correction', 'voice_interrupt'):
            session.task.cancel.set()
            session.task = None
        cancelled = list((previous or {}).get('cancelled') or [])
        active = session.active_operation
        # A final transcript must not retry the same provisional cancellation.
        if active and active.get('operation_id') and active['operation_id'] != (previous or {}).get('operation_id'):
            operation_id = active['operation_id']
            if self.cancel_operation is not None:
                try:
                    if self.cancel_operation(session.conversation_id, operation_id, reason) is True:
                        cancelled.append(operation_id)
                except Exception:
                    pass
            if operation_id in cancelled:
                session.active_operation = None
            else:
                self._emit(session, 'action.cancel_unconfirmed', {'operation_id': operation_id})
        # Tool calls waiting for execution are dropped; completed verified
        # effects stay in session.verified_effects.
        for call in list(session.tool_buffer.pending()):
            session.tool_buffer._pending.pop(call.get('call_id'), None)
        session.pending_tools = [c for c in session.pending_tools if c.get('state') not in ('ready',)]
        return cancelled

    # ------------------------------------------------------------------
    # Text continuity (typed message enters same persistent LIVE session)
    # ------------------------------------------------------------------
    @classmethod
    def priority_text(cls, text: Any) -> str | None:
        """Recognize local control at ingress without granting permission to its suffix."""
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
            return None
        if proto.stop_lead(text):
            return 'STOP'
        if '?' in text or '¿' in text:
            return None
        classification = proto.classify_interruption(text)
        if classification['type'] in ('CANCEL_TASK', 'PAUSE'):
            return classification['type']
        if (cls._is_explicit_partial_correction(text, classification)
                and not re.match(r'^(?:era|corrige|perdon)\s+\w', proto.plain(text))):
            return 'CORRECTION'
        return None

    def _interrupt_turn(self, session: LiveSession, utterance: dict[str, Any],
                        priority: str, *, final: bool) -> None:
        if not utterance.get('silent_interrupt'):
            old_tts = session.tts_generation
            session.generation += 1
            utterance['generation_at_start'] = session.generation
            session.tts_active = False
            session.tts_generation += 1
            session.barge_in_pending = None
            reason = 'text_correction' if utterance.get('source') is not None else 'voice_interrupt'
            self._emit(session, 'tts_stop', {'tts_generation': old_tts, 'reason': reason})
            self._invalidate_prepared(session, reason=reason)
            active_id = (session.active_operation or {}).get('operation_id')
            cancelled = self._cancel_active_work(session, reason=reason)
            utterance['silent_interrupt'] = {'operation_id': active_id, 'cancelled': cancelled}
            if session.native_bridge is not None and self._native_active(session):
                try:
                    session.native_bridge.interrupt(reason='barge_in')
                except Exception:
                    pass
            self._emit(session, 'planning_cancelled', {'reason': priority.lower(), 'final': final,
                                                      'cancelled_operations': cancelled,
                                                      'verified_effects_preserved': len(session.verified_effects)})

    def handle_text(self, live_session_id: str, text: str, *, source: str = 'text',
                    _expected_generation: int | None = None,
                    _cancelled: threading.Event | None = None,
                    _defer_orders: bool = False) -> dict[str, Any]:
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
            raise ValueError('Texto LIVE inválido.')
        clean = re.sub(r'\s+', ' ', text).strip()
        with self._lock:
            session = self._sessions.get(live_session_id)
            if not session or session.closed:
                raise ValueError('Sesión LIVE inexistente o cerrada.')
            if ((_expected_generation is not None and session.generation != _expected_generation)
                    or (_cancelled is not None and _cancelled.is_set())):
                return {'ok': False, 'ignored': 'stale_control_generation'}
            self._cancel_asr(session)
            if session.utterance:
                session.utterance['cancelled'] = True
            session.utterance_counter += 1
            now = self.clock()
            utterance = {
                'id': f'utt-{session.utterance_counter}', 'pcm': bytearray(), 'frames': 0,
                'started_at': now, 'first_voice_at': now, 'barge_in': False,
                'during_tts_generation': None, 'tts_snapshot': None, 'paused_speculative': False,
                'cancelled': False, 'classification': None,
                'intent_revision_at_start': session.intent_revision,
                'generation_at_start': session.generation, 'first_partial_emitted': True,
                'finalized': False, 'pre_roll_frames': 0, 'last_asr_text': clean,
                'pause_count': 0, 'source': source, 'defer_orders': _defer_orders,
            }
            session.tracker.reset(utterance['id'])
            session.utterance = utterance
            session.state = 'understanding'
            self._emit(session, 'text_turn', {'utterance_id': utterance['id'], 'text': clean,
                                              'source': source, 'conversation_id': session.conversation_id,
                                              'continuity': True})
            result = self._process_final(session, utterance, clean, 0.0, now, from_control=True)
            if session.utterance is utterance:
                session.utterance = None
            self._persist_session(session)
            return {'ok': True, 'live_session_id': live_session_id, 'text': clean,
                    'intent_revision': session.intent_revision, 'generation': session.generation,
                    'session': session.snapshot()}

    # ------------------------------------------------------------------
    # Typed streaming tool calls
    # ------------------------------------------------------------------
    def _execute_tool_call(self, session: LiveSession, call: dict[str, Any]) -> dict[str, Any]:
        if session.manual_mode:
            return {'ok': False, 'reason': 'manual_control_active', 'verified': False}
        tool = call.get('tool')
        args = dict(call.get('arguments') or {})
        semantic: dict[str, Any] | None = None
        if tool == 'open_app':
            semantic = {'kind': 'reflex', 'action': 'open_app', 'command_id': 'axx.app.open',
                        'inputs': {'application': args['application']}, 'effect_class': 'navigate',
                        'risk': 'desktop_open', 'speech': f"Listo, abrí {args['application']}."}
        elif tool == 'close_app':
            semantic = {'kind': 'reflex', 'action': 'close_app', 'command_id': 'axx.app.close',
                        'inputs': {'application': args['application']}, 'effect_class': 'local_state',
                        'risk': 'local_state', 'speech': f"Cerré {args['application']}."}
        elif tool == 'scroll':
            semantic = {'kind': 'reflex', 'action': 'scroll', 'command_id': 'axx.desktop.input',
                        'inputs': {}, 'direction': args['direction'], 'magnitude': args['magnitude'],
                        'effect_class': 'input', 'risk': 'local_state',
                        'speech': 'Bajo.' if args['direction'] == 'down' else 'Subo.'}
        elif tool == 'focus_window':
            semantic = {'kind': 'reflex', 'action': 'switch_window', 'command_id': 'axx.desktop.window.focus',
                        'inputs': {'window_id': args['window_id'], 'pid': args['pid']},
                        'window': {'window_id': args['window_id'], 'pid': args['pid']},
                        'effect_class': 'input', 'risk': 'local_state', 'speech': 'Ventana enfocada.'}
        elif tool == 'hotkey':
            semantic = {'kind': 'reflex', 'action': 'back' if args['keys'] == ['Alt', 'Left'] else 'hotkey',
                        'command_id': 'axx.desktop.input', 'inputs': {'action': 'hotkey', 'keys': args['keys']},
                        'effect_class': 'input', 'risk': 'local_state', 'requires_observation': True,
                        'speech': 'Listo, tecla enviada.'}
        elif tool in ('click_point', 'point'):
            semantic = {'kind': 'reflex', 'action': tool, 'command_id': 'axx.desktop.input' if tool == 'click_point' else 'axx.desktop.pointer.move',
                        'inputs': args, 'point': {'x': args['x'], 'y': args['y']},
                        'effect_class': 'input', 'risk': 'local_state', 'requires_observation': True,
                        'speech': 'Punto preparado.'}
        if semantic is None:
            return {'ok': False, 'call_id': call['call_id'], 'reason': 'tool_not_mapped'}
        # Typed fragments share REFLEX admission, cancellation and verification.
        synthetic = {'id': f"tool-{call['call_id']}", 'first_voice_at': self.clock(),
                     'generation_at_start': session.generation, 'from_model': True}
        spoken = {'open_app': 'Abre ', 'close_app': 'Cierra '}.get(tool)
        result = self._execute_reflex(session, synthetic, semantic, spoken + args['application'] if spoken else f"tool:{tool}",
                                      session.tracker.intent_revision)
        call['state'] = 'verified' if result.get('verified') else 'delivered' if result.get('delivered') else 'failed'
        call['verified'] = bool(result.get('verified'))
        outcome = {'call_id': call['call_id'], 'tool': tool, 'verified': call['verified'],
                   'state': call['state'], 'receipt': result.get('receipt')}
        if result.get('delivered'):
            outcome['delivered'] = True
        self._emit(session, 'tool_action_result', outcome)
        return {'ok': True, **outcome, 'result': result}

    def _execute_order_tool(self, session: LiveSession, call_id: str, text: str, *, origin: dict[str, Any] | None = None) -> dict[str, Any]:
        """Gemini repeats the owner's words; the same local rules as his voice decide what they do, one step at a time."""
        if session.manual_mode:
            return {'ok': False, 'reason': 'manual_control_active'}
        # «¿Me puedes abrir Spotify?» is how people ask for it.
        if polite := re.fullmatch(r'\s*¿?\s*((?:me\s+)?(?:puedes|podr[ií]as)\s[^¿?]+)\?\s*', text, re.I):
            text = polite[1].strip()
        if text.startswith('/') or not proto.classify_speech(text)['executable']:
            return {'ok': False, 'reason': 'Eso no es una orden clara.'}
        steps: list[dict[str, Any]] = []
        result: dict[str, Any] = {}
        epoch, clauses = session.order_epoch, proto.split_clauses(text)[:8]
        for number, clause in enumerate(clauses):
            semantic = self._resolve_reflex_timed(clause, session.context)
            if session.order_epoch != epoch or session.closed:
                result = {'error': 'El usuario lo interrumpió.'}
            elif session.yes_done and session.yes_done[0] == proto.plain(clause) and self.clock() - session.yes_done[1] < 3:
                # The owner's «sí» already did this one; Gemini asks again because it heard the same word. Only once.
                session.yes_done = None
                result = {'executed': True, 'verified': False, 'delivered': True}
            elif re.search(r'https?://|\w\.\w+[/?#]', clause):
                # A full address can carry what the model has read out of this PC.
                result = {'error': 'Esa dirección la tiene que abrir el usuario.'}
            elif semantic.get('kind') != 'reflex' or semantic.get('action') in ('pause', 'continue'):
                result = {'error': str(semantic.get('speech') or 'No sé hacer ese paso todavía.')}
            elif semantic.get('model_safe') is False:
                result = {'error': 'Para escribir o pulsar teclas usa type o keys.' if origin else
                          'Eso lo tiene que hacer el usuario: escribir, pegar, borrar o dar Enter.'}
            else:
                synthetic = {'id': f'tool-{call_id}-{number}', 'first_voice_at': self.clock(),
                             'generation_at_start': session.generation, 'queued': True, 'from_model': True, 'in_words': True, **(origin or {})}
                result = self._execute_reflex(session, synthetic, semantic, clause, session.tracker.intent_revision)
                if result.get('reason') == 'unmatched':
                    result = {'error': 'No sé hacer ese paso todavía.'}
            if not origin and result.get('error') and not result.get('reason') and semantic.get('model_safe') is not False and not re.search(
                    r'https?://|\w\.\w+[/?#]', clause) and session.order_epoch == epoch and self._start_task(
                    session, ' y '.join(clauses[number:]), done=tuple(clauses[:number]), by_model=True):
                result = {'executed': True, 'delivered': True, 'reason': 'task_started'}
                steps.append({'step': clause[:120], 'done': True, 'verified': False,
                              'note': 'AXX ya está en eso mirando la pantalla y avisará al terminar. No lo pidas otra vez; di solo «voy con eso».'})
                break
            steps.append({'step': clause[:120], 'done': bool(result.get('executed')), 'verified': bool(result.get('verified')),
                          **({} if result.get('executed') else {'error': str(result.get('error') or result.get('reason') or '')[:200]})})
            if not result.get('executed'):
                break
        done = all(step['done'] for step in steps)
        verified = done and all(step['verified'] for step in steps)
        return {'ok': done, 'verified': verified, **({'delivered': True} if done and not verified else {}),
                'state': 'verified' if verified else 'delivered' if done else 'failed',
                'steps': steps, 'result': result, 'receipt': result.get('receipt')}

    # ------------------------------------------------------------------
    # Perception / grounding (bounded frames, no raw images stored/sent)
    # ------------------------------------------------------------------
    def perception_status(self, live_session_id: str) -> dict[str, Any]:
        with self._lock:
            session = self.session(live_session_id)
            return session.snapshot()['perception']

    def set_screen_share(self, live_session_id: str, enabled: bool) -> dict[str, Any]:
        if type(enabled) is not bool:
            raise ValueError('enabled debe ser booleano.')
        with self._lock:
            session = self.session(live_session_id)
            if session.closed:
                raise ValueError('Sesión LIVE cerrada.')
            session.screen_share_epoch += 1
            session.perception_cancelled.set()
            session.perception_cancelled = threading.Event()
            if session.native_bridge is not None:
                session.native_bridge.revoke_video()
            native_cfg = session.profile.get('native_live') if isinstance(session.profile.get('native_live'), dict) else {}
            privacy = native_cfg.get('privacy') if isinstance(native_cfg.get('privacy'), dict) else {}
            consented = privacy.get('consent_confirmed') is True and privacy.get('send_screen') is True
            if enabled and not consented:
                session.screen_shared = False
                self._emit(session, 'screen_share', {'shared': False, 'reason': 'screen_consent_required'})
                return {'ok': False, 'screen_shared': False, 'reason': 'screen_consent_required'}
            session.screen_shared = enabled
            self._emit(session, 'screen_share', {'shared': enabled, 'reason': 'user_toggle'})
            return {'ok': True, 'screen_shared': enabled, 'live_session_id': live_session_id}

    def _capture_authority(self, session: LiveSession, *, context: dict[str, Any] | None = None,
                           expected: dict[str, Any] | None = None, admit: bool = False,
                           for_model: bool = False) -> dict[str, Any]:
        """Resolve identity server-side and reuse the existing broker admission.

        A renderer target is a hint, never a permission. The same captured epoch,
        presence fence and durable broker generation are checked after capture
        and by the native transport immediately before dispatch.
        """
        from backend.workspaces import auto_window
        if session.closed or session.paused or session.manual_mode or session.emergency_stopped or not session.socket_attached:
            raise PermissionError('session_inactive')
        privacy = (session.profile.get('native_live') or {}).get('privacy') or {}
        if privacy.get('consent_confirmed') is not True or privacy.get('send_screen') is not True:
            raise PermissionError('screen_consent_required')
        if not session.screen_shared:
            raise PermissionError('screen_sharing_disabled')
        if expected is not None and (expected['epoch'] != session.screen_share_epoch
                or expected['generation'] != session.generation
                or expected['presence_fence'] != self._presence_fence(session)
                or expected['cancelled'].is_set()):
            raise PermissionError('stale_capture_generation')
        hint = expected['window'] if expected is not None else (context or {}).get('current_window')
        if not isinstance(hint, dict):
            resolved = auto_window.resolve_window('', conversation_id=session.conversation_id,
                                                  last=auto_window.last_target(session.conversation_id))
            hint = resolved.get('window') if resolved.get('status') == 'FOUND' else None
        if (not isinstance(hint, dict) or type(hint.get('window_id')) is not int
                or type(hint.get('pid')) is not int or min(hint['window_id'], hint['pid']) < 1):
            raise PermissionError('no_authorized_window_identity')
        window = auto_window.current_identity(hint['window_id'], hint['pid'])
        if (not window or window.get('blocked') or window.get('is_self')
                or not window.get('process_started')
                or (hint.get('process_started') and hint['process_started'] != window['process_started'])):
            raise PermissionError('window_identity_unavailable')
        broker = self._broker()
        if broker is None or not hasattr(broker, 'admit'):
            raise PermissionError('authorization_broker_required')
        status = self._broker_status(session.conversation_id)
        if not status or not status.get('active') or status.get('paused'):
            raise PermissionError('observation_not_authorized')
        if for_model and (status.get('scope') or {}).get('send_to_model') is not True:
            raise PermissionError('model_observation_not_authorized')
        request = broker._command_request('axx.computer.observe', {}, 'read', window)
        request['effect'] = 'observe'
        if for_model:
            native = session.profile.get('native_live') or {}
            recipient = {'provider_name': native.get('vault_connection'),
                         'model': getattr(session.native_bridge, 'model', None)}
            if recipient not in (status.get('scope') or {}).get('authorized_destinations', []):
                raise PermissionError('model_destination_not_authorized')
            request['identity']['provider'] = recipient['provider_name']
        decision = broker.evaluate(session.conversation_id, request,
                                   live_session_id=session.live_session_id, audit=False)
        generation = decision.get('permission_generation')
        if decision.get('decision') != 'ALLOW' or type(generation) is not int:
            raise PermissionError(decision.get('reason_code') or 'observation_not_authorized')
        if expected is not None and generation != expected['permission_generation']:
            raise PermissionError('permission_generation_changed')
        if admit:
            decision = broker.admit(session.conversation_id, request,
                                    live_session_id=session.live_session_id, expected_generation=generation)
            if decision.get('decision') != 'ALLOW':
                raise PermissionError(decision.get('reason_code') or 'observation_not_authorized')
        return {'epoch': session.screen_share_epoch, 'generation': session.generation,
                'presence_fence': self._presence_fence(session), 'permission_generation': generation,
                'window': window, 'cancelled': session.perception_cancelled}

    def _capture_dispatch_allowed(self, session: LiveSession, authority: dict[str, Any]) -> bool:
        with self._lock:
            try:
                self._capture_authority(session, expected=authority, for_model=True)
                return True
            except Exception:
                return False

    def perceive(self, live_session_id: str, *, mode: str | None = None,
                 capture: bool | None = None, sampler: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
        if capture is not None and type(capture) is not bool:
            raise ValueError('capture debe ser booleano o null.')
        with self._lock:
            session = self.session(live_session_id)
            if mode is not None:
                if mode not in PERCEPTION_FPS:
                    raise ValueError('Modo de percepción inválido.')
                session.perception_mode = mode
                session.perception_next_due = 0.0
            if session.closed:
                return {'sampled': False, 'reason': 'session_closed'}
            if session.perception_inflight:
                session.perception_skip_backpressure += 1
                return {'sampled': False, 'reason': 'backpressure'}
            mode_now = session.perception_mode
            context = copy.deepcopy(session.context)
            conversation_id = session.conversation_id
            profile = session.profile
            native_cfg = profile.get('native_live') if isinstance(profile.get('native_live'), dict) else {}
            privacy = native_cfg.get('privacy') if isinstance(native_cfg.get('privacy'), dict) else {}
            screen_consented = (privacy.get('consent_confirmed') is True
                                and privacy.get('send_screen') is True)
            if capture is True and not screen_consented:
                return {'sampled': False, 'reason': 'screen_consent_required', 'captured': False,
                        'image_sent_to_model': False}
            native_vision = bool(self._native_active(session)
                                 and (native_cfg.get('vision') or {}).get('enabled') is True
                                 and screen_consented and session.screen_shared)
            should_capture = ((mode_now == 'action' and profile.get('perception', {}).get('capture_in_action', True))
                              or native_vision) if capture is None else bool(capture)
            authority = None
            if should_capture:
                try:
                    authority = self._capture_authority(session, context=context, admit=True)
                    context['current_window'] = copy.deepcopy(authority['window'])
                except Exception as exc:
                    return {'sampled': False, 'reason': str(exc), 'captured': False,
                            'image_sent_to_model': False}
            session.perception_inflight = True
        started = self.clock()
        frame: dict[str, Any] = {}
        try:
            if sampler is not None:
                frame = sampler(mode=mode_now, capture=should_capture, context=context) or {}
            else:
                frame = self._default_perception_sample(mode=mode_now, capture=should_capture, context=context,
                                                        session=session,
                                                        cancelled=authority['cancelled'] if authority else None)
        except Exception as exc:
            frame = {'error': type(exc).__name__ + ': ' + str(exc)[:160]}
        elapsed = (self.clock() - started) * 1000.0
        with self._lock:
            session = self._sessions.get(live_session_id)
            if session is None or session.closed:
                return {'sampled': False, 'reason': 'session_closed'}
            session.perception_inflight = False
            if authority is not None:
                try:
                    self._capture_authority(session, expected=authority)
                except Exception as exc:
                    return {'sampled': False, 'reason': str(exc), 'captured': False,
                            'image_sent_to_model': False}
            session.perception_last_at = self.clock()
            if mode_now != session.perception_mode:
                session.perception_mode = session.perception_mode
            fps = PERCEPTION_FPS[mode_now]
            session.perception_next_due = self.clock() + 1.0 / fps
            result = self._record_perception_locked(session, frame, source='backend', mode=mode_now,
                                                    elapsed_ms=elapsed, capture=should_capture,
                                                    capture_authority=authority)
            result['mode'] = mode_now
            result['target_fps'] = fps
            result['elapsed_ms'] = round(elapsed, 3)
            return result

    def _default_perception_sample(self, *, mode: str, capture: bool, context: dict[str, Any],
                                   session: LiveSession, cancelled=None) -> dict[str, Any]:
        from backend.workspaces import auto_window
        window = None
        try:
            if isinstance(context.get('current_window'), dict) and context['current_window'].get('window_id'):
                window = context['current_window']
            else:
                resolved = auto_window.resolve_window('', conversation_id=session.conversation_id,
                                                      last=auto_window.last_target(session.conversation_id))
                if resolved.get('status') == 'FOUND':
                    window = resolved.get('window')
        except Exception:
            window = None
        frame: dict[str, Any] = {'observed_at_mono': self.clock(), 'mode': mode,
                                 'identity': None, 'geometry': None, 'dpi': 'per-monitor-v2-aware-requested',
                                 'source': 'win32_window_metadata', 'image_sent_to_model': False}
        if isinstance(window, dict) and window:
            identity = {k: window.get(k) for k in ('window_id', 'pid', 'title', 'process_name', 'app_key',
                                                    'process_started', 'foreground') if k in window}
            frame['identity'] = identity
            if isinstance(window.get('bounds'), dict):
                frame['geometry'] = dict(window['bounds'])
        if not should_capture_safe(capture):
            return frame
        if not (isinstance(window, dict) and window.get('window_id') and window.get('pid')):
            frame['capture_error'] = 'no_authorized_window_identity'
            return frame
        try:
            from backend.actions import native_capture
            from backend.actions import windows_automation as uia
            pid = int(window['pid'])
            birth = window.get('process_started') or uia.process_started(pid)
            bounds = window.get('bounds') if isinstance(window.get('bounds'), dict) else None
            adaptive_side = 480 if session.perception_idle_dedupes >= 4 else 640
            captured = native_capture.capture_window_fast(
                int(window['window_id']), pid, str(birth), expected_bounds=bounds, max_side=adaptive_side,
                jpeg_quality=60, cancelled=cancelled)
            jpeg = base64.b64decode(captured.get('jpeg') or '')
            digest = hashlib.sha256(jpeg).hexdigest()
            from PIL import Image, ImageChops
            image = Image.open(io.BytesIO(jpeg)).convert('L')
            thumb = image.resize((64, 36))
            thumb_bytes = thumb.tobytes()
            frame.update({'source': 'native_capture_py:gdi_dib', 'geometry': captured.get('window_bounds'),
                          'native_jpeg_base64': captured.get('jpeg'),
                          'capture_engine': captured.get('capture_engine'),
                          'capture_method': captured.get('capture_method'),
                          'resolution': [captured.get('width'), captured.get('height')],
                          'buffer_reused': captured.get('buffer_reused'),
                          'frame_sha256': digest, 'thumb_bytes': thumb_bytes,
                          'image_sent_to_model': False})
            return frame
        except Exception as exc:
            frame['capture_error'] = type(exc).__name__ + ':' + str(exc)[:120]
            return frame

    def _record_perception(self, session: LiveSession, frame: dict[str, Any], *, source: str) -> dict[str, Any]:
        with self._lock:
            return self._record_perception_locked(session, frame, source=source,
                                                  mode=session.perception_mode, elapsed_ms=0.0,
                                                  capture=False)

    def _record_perception_locked(self, session: LiveSession, frame: dict[str, Any], *, source: str,
                                  mode: str, elapsed_ms: float, capture: bool,
                                  capture_authority: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(frame, dict):
            raise ValueError('Frame de percepción inválido.')
        # Drop raw image-like fields if a client sends them; only metadata/hash/regions are kept.
        native_jpeg_b64 = frame.get('native_jpeg_base64')
        safe = {k: v for k, v in frame.items() if k not in ('image', 'jpeg', 'png', 'screenshot',
                                                             'image_base64', 'thumb_bytes', 'raw',
                                                             'native_jpeg_base64')}
        thumb = frame.get('thumb_bytes') if isinstance(frame.get('thumb_bytes'), bytes) else None
        native_video_sent = False
        if (source == 'backend' and capture and capture_authority is not None
                and isinstance(native_jpeg_b64, str) and native_jpeg_b64 and self._native_active(session)):
            native_cfg = session.profile.get('native_live') if isinstance(session.profile.get('native_live'), dict) else {}
            privacy = native_cfg.get('privacy') if isinstance(native_cfg.get('privacy'), dict) else {}
            vision = native_cfg.get('vision') if isinstance(native_cfg.get('vision'), dict) else {}
            if (vision.get('enabled') is True and privacy.get('consent_confirmed') is True
                    and privacy.get('send_screen') is True and session.screen_shared):
                try:
                    identity = frame.get('identity') or {}
                    if any(identity.get(key) != capture_authority['window'].get(key)
                           for key in ('window_id', 'pid')):
                        raise PermissionError('capture_identity_changed')
                    jpeg = base64.b64decode(native_jpeg_b64, validate=True)
                    native_video_sent = bool(session.native_bridge.send_video(
                        jpeg, stream_id='screen', authorize=lambda: self._capture_dispatch_allowed(
                            session, capture_authority)).get('sent'))
                except Exception:
                    native_video_sent = False
        identity_geometry = {
            'identity': safe.get('identity'), 'geometry': safe.get('geometry'),
            'mode': mode, 'source': safe.get('source') or source,
            'regions': safe.get('regions') or [], 'dpi': safe.get('dpi'),
        }
        content_hash = str(frame.get('frame_sha256') or '') or hashlib.sha256(
            json.dumps(identity_geometry, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        session.perception_frames += 1
        if mode == 'action':
            session.perception_action_frames += 1
        self.metric('perception_sample_ms', elapsed_ms)
        changed_regions: list[dict[str, Any]] = []
        if thumb is not None and session.perception_last_thumb is not None and len(thumb) == len(session.perception_last_thumb):
            try:
                from PIL import Image, ImageChops
                old = Image.frombytes('L', (64, 36), session.perception_last_thumb)
                new = Image.frombytes('L', (64, 36), thumb)
                diff = ImageChops.difference(old, new)
                bbox = diff.getbbox()
                hist = sum(1 for px in diff.getdata() if px > 12)
                if bbox and hist > 4:
                    changed_regions = [{'bbox_normalized_64x36': list(bbox), 'changed_cells': hist}]
            except Exception:
                changed_regions = []
        is_duplicate = content_hash == session.perception_last_hash and not changed_regions
        if is_duplicate:
            session.perception_deduped += 1
            session.perception_idle_dedupes += 1
            return {'sampled': True, 'changed': False, 'deduped': True, 'hash': content_hash,
                    'mode': mode, 'fps': PERCEPTION_FPS.get(mode), 'resolution': session.perception_resolution,
                    'adaptive_resolution': 480 if session.perception_idle_dedupes >= 4 else 640}
        session.perception_idle_dedupes = 0
        session.perception_last_hash = content_hash
        session.perception_last_thumb = thumb
        session.perception_changed += 1
        session.perception_changes_since_rest += 1
        if isinstance(safe.get('resolution'), (list, tuple)) and len(safe['resolution']) == 2:
            try:
                session.perception_resolution = (int(safe['resolution'][0]), int(safe['resolution'][1]))
            except (TypeError, ValueError):
                pass
        meta = {**safe, 'changed_regions': changed_regions, 'hash': content_hash,
                'received_at': self.wall_clock(), 'mono': self.clock(), 'mode': mode,
                'fps_target': PERCEPTION_FPS.get(mode), 'image_sent_to_model': False}
        session.perception_last_meta = meta
        try:
            self._presence.observe_world(session.presence_session_id, source='perception', data=meta,
                                         ttl_seconds=6.0)
        except Exception:
            pass
        self._emit(session, 'perception.changed', {
            'hash': content_hash, 'mode': mode, 'fps_target': PERCEPTION_FPS.get(mode),
            'changed_regions': changed_regions, 'identity': safe.get('identity'),
            'geometry': safe.get('geometry'), 'resolution': session.perception_resolution,
            'source': safe.get('source') or source, 'image_sent_to_model': False,
            'native_video_forwarded': native_video_sent,
            'elapsed_ms': round(elapsed_ms, 3), 'dedupe': True})
        return {'sampled': True, 'changed': True, 'deduped': False, 'hash': content_hash,
                'mode': mode, 'fps': PERCEPTION_FPS.get(mode), 'resolution': session.perception_resolution,
                'changed_regions': changed_regions, 'frame': meta}

    def ground(self, live_session_id: str, *, selector: str | None = None) -> dict[str, Any]:
        """Deictic grounding via existing context/observation; never invents coordinates."""
        with self._lock:
            session = self.session(live_session_id)
            context = copy.deepcopy(session.context)
            conversation_id = session.conversation_id
        runtime = self.runtime_getter() if self.runtime_getter else None
        sentinel = getattr(runtime, 'sentinel', None) if runtime is not None else None
        result: dict[str, Any] = {'status': 'UNKNOWN', 'source': 'none', 'selector': selector,
                                  'confidence': 0.0, 'point': None, 'target_window': None,
                                  'controls': [], 'changes': [], 'pending_actions': []}
        if isinstance(context.get('current_window'), dict):
            result['target_window'] = context['current_window']
        ax_matched = False
        ax_blocked = False
        ax_present = bool(isinstance(context.get('ax_elements'), list) and context['ax_elements'])
        ax_missed = False
        if selector and isinstance(context.get('ax_elements'), list):
            current = context.get('current_window') if isinstance(context.get('current_window'), dict) else {}
            here = [e for e in context['ax_elements'] if not isinstance(e, dict)
                    or None in (current.get('window_id'), e.get('window_id'))
                    or str(e['window_id']) == str(current['window_id'])]
            # The window in front is searched first: a better match in another one must not hide its control.
            match = proto.match_ax_element(selector, here)
            if not match and proto.match_ax_element(selector, context['ax_elements']):
                result['ax_rejected'] = 'window_mismatch'
                ax_blocked = True
            elif match:
                candidate = match.get('candidate') if isinstance(match.get('candidate'), dict) else {}
                result.update({'status': 'FOUND', 'source': 'ax_match',
                               'point': match['point'], 'confidence': match['confidence'],
                               'label': match.get('label'), 'target': candidate,
                               'role': match.get('role')})
                if candidate.get('observation_id'):
                    result['observation_id'] = str(candidate['observation_id'])
                if candidate.get('window_id') is not None:
                    result['window_id'] = candidate['window_id']
                ax_matched = True
        ax_missed = bool(selector and ax_present and not ax_matched and not ax_blocked)
        if ax_missed:
            result['stale_context_suppressed'] = True
            result['ax_rejected'] = 'no_ax_match'
        if not ax_matched and not ax_blocked and not ax_missed and isinstance(context.get('point'), dict) and context['point'].get('x') is not None:
            result.update({'status': 'FOUND', 'source': 'client_context', 'point': {'x': context['point']['x'], 'y': context['point']['y']},
                           'confidence': float(context['point'].get('confidence', 0.8)),
                           'label': context['point'].get('label')})
        if sentinel is not None and not ax_matched and not ax_blocked and not ax_missed:
            try:
                grant_id = None
                status = sentinel.status(conversation_id)
                if isinstance(status, dict) and status.get('active'):
                    grant_id = status.get('grant_id')
                if grant_id and selector:
                    resolved = sentinel.resolve(conversation_id, grant_id, selector)
                    if isinstance(resolved, dict):
                        target = resolved.get('target') if isinstance(resolved.get('target'), dict) else resolved
                        point = target.get('point') or (target.get('bounds') and {
                            'x': int(target['bounds'].get('x', 0) + target['bounds'].get('width', 0) / 2),
                            'y': int(target['bounds'].get('y', 0) + target['bounds'].get('height', 0) / 2)})
                        if point and isinstance(point, dict) and isinstance(point.get('x'), (int, float)):
                            result.update({'status': 'FOUND', 'source': 'sentinel_uia',
                                           'point': {'x': int(point['x']), 'y': int(point['y'])},
                                           'confidence': 0.9, 'label': target.get('name') or selector,
                                           'target': target})
            except Exception as exc:
                result['sentinel_error'] = type(exc).__name__ + ': ' + str(exc)[:120]
        if not ax_matched and not ax_blocked and not ax_missed and result['status'] != 'FOUND' and isinstance(context.get('grounded_target'), dict):
            target = context['grounded_target']
            point = target.get('point') if isinstance(target.get('point'), dict) else None
            if point and isinstance(point.get('x'), (int, float)):
                result.update({'status': 'FOUND', 'source': target.get('source') or 'grounded_target',
                               'point': {'x': int(point['x']), 'y': int(point['y'])},
                               'confidence': float(target.get('confidence', 0.8)),
                               'label': target.get('label'), 'target': target})
        with self._lock:
            session = self._sessions.get(live_session_id)
            if session is not None and not session.closed:
                session.context['grounded_target'] = result if result['status'] == 'FOUND' else None
                if result.get('point'):
                    session.context['point'] = {'x': result['point']['x'], 'y': result['point']['y'],
                                                'confidence': result.get('confidence', 0.8),
                                                'label': result.get('label'), 'source': result['source']}
                elif ax_missed:
                    session.context['point'] = None
                result['pending_actions'] = [p for p in session.prepared.values()
                                             if p.get('status') in ('prepared', 'awaiting_permission', 'awaiting_observation')]
        if ax_missed and self._ensure_systemone() is not None:
            with self._lock:
                session = self._sessions.get(live_session_id)
            if session is not None and not session.closed:
                try:
                    self._systemone_advisory(session, 'stale_context', selector or '',
                                             state={'window_changed': True, 'has_ax_elements': True})
                except Exception:
                    pass
        return result

    # ------------------------------------------------------------------
    # Background presence + continuous perception loop
    # ------------------------------------------------------------------
    def _asr_inflight_any(self) -> bool:
        with self._lock:
            return any(s.asr_inflight or (s.utterance is not None and s.vad.speaking)
                       for s in self._sessions.values() if not s.closed)

    def start_background(self) -> None:
        with self._lock:
            if self._background_thread and self._background_thread.is_alive():
                return
            self._stop_event.clear()
            self._background_thread = threading.Thread(target=self._background_loop,
                                                       name='axx-live-presence', daemon=True)
            self._background_thread.start()

    def _background_loop(self) -> None:
        last_presence: dict[str, float] = {}
        while not self._stop_event.wait(0.20):
            if self._closed:
                break
            active = self.list_active_presence()
            for live_session_id in active:
                session = self._sessions.get(live_session_id)
                if not session or session.closed:
                    continue
                now = self.clock()
                if session.profile.get('presence', {}).get('enabled', True) and \
                        now - last_presence.get(live_session_id, 0.0) >= 1.0:
                    last_presence[live_session_id] = now
                    try:
                        runtime = self.runtime_getter() if self.runtime_getter else None
                        self._presence.set_adapter('sentinel', getattr(runtime, 'sentinel', None))
                        self._presence.set_adapter('computer_use', getattr(runtime, 'computer_use', None))
                        self._presence.tick(session.presence_session_id,
                                            inputs={'executing': session.active_operation is not None,
                                                    'conversation': session.last_final_text[:200] if session.last_final_text else None})
                    except Exception:
                        pass
                if session.profile.get('features', {}).get('continuous_perception', True) and \
                        session.presence_fence and now >= session.perception_next_due and \
                        not session.perception_inflight:
                    try:
                        self.perceive(live_session_id)
                    except Exception:
                        pass
            # Drop presence timestamps for finished sessions.
            for stale in [key for key in last_presence if key not in active]:
                last_presence.pop(stale, None)
            try:
                self.sweep_native_live(now)
            except Exception:
                pass
            if any(self._sessions[sid].audio_active and not self._native_active(self._sessions[sid])
                   for sid in active if sid in self._sessions):
                self._keep_asr_warm(now)
            if not active and not self._asr_inflight_any():
                try:
                    self.release_asr_if_idle()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Presence API passthrough
    # ------------------------------------------------------------------
    def presence(self, live_session_id: str) -> dict[str, Any]:
        session = self.session(live_session_id)
        return self._presence.status(session.presence_session_id)

    def attention(self, live_session_id: str, **kwargs: Any) -> dict[str, Any]:
        session = self.session(live_session_id)
        return self._presence.attention(session.presence_session_id, **kwargs)

    def evaluate_initiative(self, live_session_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(proposal, dict):
            raise ValueError('Propuesta de iniciativa inválida.')
        with self._lock:
            session = self.session(live_session_id)
            if session.closed or session.paused or session.emergency_stopped:
                return {'decision': 'DENY', 'reason': 'session_inactive'}
            generation = session.generation
            fence = self._presence_fence(session)
            snapshot = session.snapshot()
            context = copy.deepcopy(session.context)
        authorized = False
        if proposal.get('effect') in ('prepare', 'act') and self.action_resolver is not None:
            # A proposal's claimed effect/target is not authority. Resolve its
            # text through REFLEX and the existing command owner, then derive
            # the actual permission class from the command catalogue.
            try:
                semantic = self._resolve_reflex_timed(proposal.get('text'), context)
                runtime = self.runtime_getter() if self.runtime_getter else None
                commands = getattr(getattr(runtime, 'command_service', None), 'commands', {})
                if semantic.get('kind') == 'reflex':
                    resolved = self.action_resolver(snapshot, semantic, str(proposal.get('text') or ''))
                    command = commands.get(resolved.get('command_id')) if isinstance(resolved, dict) else None
                    broker = self._broker()
                    if (isinstance(command, dict) and command.get('execution_enabled') is True
                            and not resolved.get('error')
                            and not resolved.get('needs_observation') and broker is not None):
                        request = self._authorization_request(
                            session, semantic, resolved, str(proposal.get('text') or ''))
                        authorized = (request.get('effect') in ('navigate', 'read', 'input', 'local_state')
                                      and broker.evaluate(session.conversation_id, request,
                                                          live_session_id=live_session_id)['decision'] == 'ALLOW')
            except Exception:
                authorized = False
        with self._lock:
            if (session.closed or session.paused or session.emergency_stopped
                    or session.generation != generation):
                return {'decision': 'DENY', 'reason': 'stale_session_generation'}
            return self._presence.evaluate_initiative(session.presence_session_id, proposal,
                                                      fence=fence, authorized=authorized)

    def create_mission(self, live_session_id: str, *, title: str) -> dict[str, Any]:
        session = self.session(live_session_id)
        mission = self._presence.create_mission(session.presence_session_id, title=title,
                                                conversation_id=session.conversation_id)
        session.mission_id = session.mission_id
        return mission

    def missions(self, live_session_id: str) -> list[dict[str, Any]]:
        session = self.session(live_session_id)
        return self._presence.missions(session.presence_session_id)

    def update_mission(self, live_session_id: str, mission_id: str, **kwargs: Any) -> dict[str, Any]:
        session = self.session(live_session_id)
        return self._presence.update_mission(mission_id, fence=self._presence_fence(session), **kwargs)

    def observe_learning(self, *, item_key: str, kind: str, payload: dict[str, Any],
                         validation: dict[str, Any], live_session_id: str | None = None) -> dict[str, Any]:
        source = None
        if live_session_id:
            source = self.session(live_session_id).presence_session_id
        return self._presence.observe_learning(item_key=item_key, kind=kind, payload=payload,
                                                validation=validation, source_session=source)

    def promote_learning(self, item_key: str, *, holdout_passed: bool) -> dict[str, Any]:
        return self._presence.promote_learning(item_key, holdout_passed=holdout_passed)

    def learning_status(self) -> dict[str, Any]:
        return self._presence.learning_status()

    def presence_cycle_history(self, live_session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        presence_id = self.session(live_session_id).presence_session_id if live_session_id else None
        return self._presence.cycle_history(presence_id, limit=limit)

    def tick_presence(self, live_session_id: str, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        session = self.session(live_session_id)
        runtime = self.runtime_getter() if self.runtime_getter else None
        self._presence.set_adapter('sentinel', getattr(runtime, 'sentinel', None))
        self._presence.set_adapter('computer_use', getattr(runtime, 'computer_use', None))
        anticipation = getattr(runtime, 'anticipation', None) if runtime is not None else getattr(self, '_anticipation', None)
        if anticipation is not None:
            self._presence.set_adapter('anticipation', anticipation)
        return self._presence.tick(session.presence_session_id, inputs=inputs or {}, deadline_s=1.5)

    def rollback_learning(self, item_key: str, reason: str) -> dict[str, Any]:
        return self._presence.rollback_learning(item_key, reason)

    # ------------------------------------------------------------------
    # Export / close
    # ------------------------------------------------------------------
    def profile_evidence(self) -> dict[str, Any]:
        active = self._active_policy_profile()
        return {'profile': self._effective_profile(), 'stored_profile': self.load_profile(),
                'backups': self.profile_backups(), 'policy_profile': active,
                'policy_profile_status': (active or {}).get('status') or 'NONE',
                'source': 'sqlite axx_live_profile', 'auto_grant': False}

    def events_export(self, live_session_id: str | None = None) -> list[dict[str, Any]]:
        rows = self._db.execute('SELECT data_json FROM axx_live_events ORDER BY id DESC LIMIT 5000').fetchall()
        events = []
        for row in reversed(rows):
            try:
                event = json.loads(row['data_json'])
            except ValueError:
                continue
            if live_session_id and event.get('live_session_id') != live_session_id:
                continue
            events.append(event)
        return events

    def actions_export(self, live_session_id: str | None = None) -> list[dict[str, Any]]:
        if not self.actions_path.exists():
            return []
        out = []
        for line in self.actions_path.read_text(encoding='utf-8', errors='replace').splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if live_session_id and row.get('live_session_id') != live_session_id:
                continue
            out.append(row)
        return out

    def _keep_asr_warm(self, now: float) -> None:
        """A session that is listening but silent keeps its worker past the idle timeout."""
        if now - self._last_asr_keepalive < 1.0:
            return
        self._last_asr_keepalive = now
        transcription = self.transcription
        if transcription is not None and hasattr(transcription, 'keep_warm'):
            try:
                transcription.keep_warm()
            except Exception:
                pass
        if self._warm_tts():
            return
        if self.speech_keepalive is not None:
            try:
                self.speech_keepalive()
            except Exception:
                pass

    def release_asr_if_idle(self, *, now: float | None = None, force: bool = False) -> dict[str, Any]:
        """Release the single warm ASR worker after live inactivity.

        The next live utterance warms it on demand through the existing
        OfflineTranscriptionService; raw audio is never persisted.
        """
        with self._lock:
            moment = self.clock() if now is None else float(now)
            busy = [sid for sid, s in self._sessions.items() if not s.closed and
                    (s.audio_active or s.asr_inflight or (s.utterance is not None and s.vad.speaking))]
            idle_for = round(moment - self._last_asr_activity, 3)
            if self._closed or self._asr_released or self.transcription is None or not hasattr(self.transcription, 'unload_model'):
                return {'released': False, 'reason': 'unavailable_or_already_released', 'idle_seconds': idle_for}
            if busy and not force:
                return {'released': False, 'reason': 'active_audio', 'active_sessions': len(busy), 'idle_seconds': idle_for}
            if idle_for < self.asr_idle_release_seconds and not force:
                return {'released': False, 'reason': 'not_idle_enough', 'idle_seconds': idle_for,
                        'threshold_seconds': self.asr_idle_release_seconds}
        try:
            result = self.transcription.unload_model()
        except Exception as exc:
            return {'released': False, 'reason': 'unload_failed', 'error': type(exc).__name__, 'idle_seconds': idle_for}
        with self._lock:
            self._asr_released = True
        return {'released': True, 'idle_seconds': idle_for, 'result': result if isinstance(result, dict) else {'unloaded': True},
                'threshold_seconds': self.asr_idle_release_seconds}

    def stop_all_sessions(self, reason: str) -> dict[str, Any]:
        with self._lock:
            active = [sid for sid, s in self._sessions.items() if not s.closed]
        for sid in active:
            try:
                self.stop_session(sid, reason)
            except Exception:
                pass
        return {'stopped': len(active)}

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._stop_event.set()
        self.stop_all_sessions('service_shutdown')
        try:
            self._persist_metrics()
        except Exception:
            pass
        self._asr_executor.shutdown(wait=False, cancel_futures=True)
        self._native_executor.shutdown(wait=False, cancel_futures=True)
        self._reason_executor.shutdown(wait=False, cancel_futures=True)
        try:
            self.native_meter.close()
        except Exception:
            pass
        self._presence.close()
        with self._lock:
            try:
                self._db.close()
            except sqlite3.Error:
                pass


def _provisional_suffix(tracker: proto.StableTranscriptTracker) -> str:
    tokens = [tok for tok in tracker.previous_text.split(' ') if tok]
    stable = tracker.stable_tokens
    if len(tokens) >= len(stable) and all(a.casefold() == b.casefold() for a, b in zip(tokens[:len(stable)], stable)):
        return ' '.join(tokens[len(stable):])
    return ' '.join(tokens)


def should_capture_safe(capture: bool) -> bool:
    return bool(capture)
