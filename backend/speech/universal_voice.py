"""Universal Voice Engine (PROJECT ULTRA CONVERGENCE — Section 07).

Decouples ASR, TTS, VAD, AEC, denoising, pause/turn detection, translation,
custom pronunciations, streaming, and realtime audiovisual transport from MCP
tool calls. Audio frames NEVER transit MCP tool invocations.

Supports local engines already in AXX (faster-whisper/offline_asr, MOSS, Piper,
Windows SAPI) plus pluggable adapters for ElevenLabs, Deepgram, AssemblyAI,
Parakeet, SenseVoice, Cartesia, Fish Audio, Kokoro, OpenAI Audio, Gemini Live,
Azure Speech, Google Speech, Amazon Transcribe/Polly, LiveKit, and Pipecat.
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

ASR_CATALOG: dict[str, dict[str, Any]] = {
    'faster_whisper': {'title': 'Faster Whisper (local)', 'local': True, 'paid': False, 'streaming': True, 'latency_ms': 280.0, 'auth': 'none'},
    'whisper_openai': {'title': 'OpenAI Whisper API', 'local': False, 'paid': True, 'streaming': False, 'latency_ms': 650.0, 'auth': 'api_key_vault'},
    'deepgram': {'title': 'Deepgram Nova', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 180.0, 'auth': 'api_key_vault'},
    'assemblyai': {'title': 'AssemblyAI Universal', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 260.0, 'auth': 'api_key_vault'},
    'parakeet': {'title': 'NVIDIA Parakeet', 'local': True, 'paid': False, 'streaming': True, 'latency_ms': 150.0, 'auth': 'none'},
    'sensevoice': {'title': 'SenseVoice', 'local': True, 'paid': False, 'streaming': False, 'latency_ms': 220.0, 'auth': 'none'},
    'google_speech': {'title': 'Google Cloud Speech-to-Text', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 240.0, 'auth': 'oauth_or_key'},
    'azure_speech': {'title': 'Azure AI Speech (ASR)', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 230.0, 'auth': 'api_key_vault'},
    'amazon_transcribe': {'title': 'Amazon Transcribe', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 320.0, 'auth': 'aws_sigv4'},
}

TTS_CATALOG: dict[str, dict[str, Any]] = {
    'moss': {'title': 'MOSS TTS Nano (local)', 'local': True, 'paid': False, 'streaming': True, 'latency_ms': 260.0, 'auth': 'none'},
    'piper': {'title': 'Piper TTS (local)', 'local': True, 'paid': False, 'streaming': True, 'latency_ms': 110.0, 'auth': 'none'},
    'windows_sapi': {'title': 'Windows SAPI (local)', 'local': True, 'paid': False, 'streaming': False, 'latency_ms': 95.0, 'auth': 'none'},
    'elevenlabs': {'title': 'ElevenLabs', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 210.0, 'auth': 'api_key_vault'},
    'cartesia': {'title': 'Cartesia Sonic', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 120.0, 'auth': 'api_key_vault'},
    'fish_audio': {'title': 'Fish Audio', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 200.0, 'auth': 'api_key_vault'},
    'kokoro': {'title': 'Kokoro TTS (local)', 'local': True, 'paid': False, 'streaming': True, 'latency_ms': 140.0, 'auth': 'none'},
    'openai_tts': {'title': 'OpenAI TTS', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 280.0, 'auth': 'api_key_vault'},
    'amazon_polly': {'title': 'Amazon Polly', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 240.0, 'auth': 'aws_sigv4'},
    'google_speech': {'title': 'Google Cloud TTS', 'local': False, 'paid': True, 'streaming': False, 'latency_ms': 260.0, 'auth': 'oauth_or_key'},
    'azure_speech': {'title': 'Azure AI Speech (TTS)', 'local': False, 'paid': True, 'streaming': True, 'latency_ms': 210.0, 'auth': 'api_key_vault'},
}

REALTIME_TRANSPORTS: dict[str, dict[str, Any]] = {
    'hybrid_duplex': {'title': 'AXX Hybrid Full-Duplex', 'protocol': 'websocket', 'local_capable': True, 'mcp_per_frame': False, 'barge_in': True},
    'gemini_live': {'title': 'Gemini Live Realtime', 'protocol': 'websocket', 'local_capable': False, 'mcp_per_frame': False, 'barge_in': True},
    'openai_realtime': {'title': 'OpenAI Realtime WebRTC/WS', 'protocol': 'webrtc', 'local_capable': False, 'mcp_per_frame': False, 'barge_in': True},
    'livekit': {'title': 'LiveKit Agents', 'protocol': 'webrtc', 'local_capable': True, 'mcp_per_frame': False, 'barge_in': True},
    'pipecat': {'title': 'Pipecat Modular Pipeline', 'protocol': 'webrtc', 'local_capable': True, 'mcp_per_frame': False, 'barge_in': True},
}


def apply_pronunciations(text: str, pronunciations: dict[str, str] | None) -> str:
    """Apply user-configured term-level phonetic replacements cleanly."""
    if not text or not pronunciations:
        return text
    out = text
    for term, replacement in sorted(pronunciations.items(), key=lambda kv: len(kv[0]), reverse=True):
        if not term:
            continue
        out = re.sub(rf'\b{re.escape(term)}\b', str(replacement), out, flags=re.IGNORECASE)
    return out


class UniversalVoiceEngine:
    """Composable voice subsystem with independent ASR/TTS adapters & per-Act voice identities."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._asr_adapters: dict[str, Callable[..., dict[str, Any]]] = {}
        self._tts_adapters: dict[str, Callable[..., Iterator[bytes] | dict[str, Any]]] = {}
        self._asr_meta: dict[str, dict[str, Any]] = copy.deepcopy(ASR_CATALOG)
        self._tts_meta: dict[str, dict[str, Any]] = copy.deepcopy(TTS_CATALOG)
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._db:
            self._db.executescript('''
                CREATE TABLE IF NOT EXISTS uc_act_voices (
                    act_id TEXT PRIMARY KEY,
                    tts_provider TEXT NOT NULL,
                    voice_id TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'es',
                    speed REAL NOT NULL DEFAULT 1.0,
                    expressiveness REAL NOT NULL DEFAULT 0.5,
                    pronunciations_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS uc_voice_pipeline_config (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    asr_provider TEXT NOT NULL DEFAULT 'faster_whisper',
                    tts_provider TEXT NOT NULL DEFAULT 'moss',
                    transport TEXT NOT NULL DEFAULT 'hybrid_duplex',
                    vad_enabled INTEGER NOT NULL DEFAULT 1,
                    aec_enabled INTEGER NOT NULL DEFAULT 1,
                    denoising_enabled INTEGER NOT NULL DEFAULT 1,
                    pause_detection_ms INTEGER NOT NULL DEFAULT 550,
                    turn_detection TEXT NOT NULL DEFAULT 'semantic_vad',
                    translation_target TEXT NOT NULL DEFAULT '',
                    reconnect_max_retries INTEGER NOT NULL DEFAULT 3,
                    updated_at REAL NOT NULL
                );
            ''')
            self._db.execute(
                '''INSERT OR IGNORE INTO uc_voice_pipeline_config (id, updated_at) VALUES (1, ?)''',
                (time.time(),),
            )

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def register_asr_adapter(self, adapter_id: str, fn: Callable[..., dict[str, Any]], *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        clean = str(adapter_id or '').strip()
        if not clean:
            raise ValueError('adapter_id is required')
        with self._lock:
            self._asr_adapters[clean] = fn
            self._asr_meta[clean] = {
                'title': str((meta or {}).get('title') or clean),
                'local': bool((meta or {}).get('local', True)),
                'paid': bool((meta or {}).get('paid', False)),
                'streaming': bool((meta or {}).get('streaming', False)),
                'latency_ms': float((meta or {}).get('latency_ms', 250.0)),
                'auth': str((meta or {}).get('auth') or 'none'),
                'custom_registered': True,
            }
            return copy.deepcopy(self._asr_meta[clean])

    def register_tts_adapter(self, adapter_id: str, fn: Callable[..., Any], *, meta: dict[str, Any] | None = None) -> dict[str, Any]:
        clean = str(adapter_id or '').strip()
        if not clean:
            raise ValueError('adapter_id is required')
        with self._lock:
            self._tts_adapters[clean] = fn
            self._tts_meta[clean] = {
                'title': str((meta or {}).get('title') or clean),
                'local': bool((meta or {}).get('local', True)),
                'paid': bool((meta or {}).get('paid', False)),
                'streaming': bool((meta or {}).get('streaming', True)),
                'latency_ms': float((meta or {}).get('latency_ms', 200.0)),
                'auth': str((meta or {}).get('auth') or 'none'),
                'custom_registered': True,
            }
            return copy.deepcopy(self._tts_meta[clean])

    def set_act_voice_identity(
        self,
        act_id: str,
        *,
        tts_provider: str,
        voice_id: str,
        language: str = 'es',
        speed: float = 1.0,
        expressiveness: float = 0.5,
        pronunciations: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        clean_act = str(act_id or '').strip().upper()
        if not clean_act:
            raise ValueError('act_id is required')
        if tts_provider not in self._tts_meta:
            raise ValueError(f'Unknown TTS provider: {tts_provider!r}')
        sp = max(0.5, min(float(speed), 2.0))
        expr = max(0.0, min(float(expressiveness), 1.0))
        pron = {str(k): str(v) for k, v in (pronunciations or {}).items() if str(k).strip()}
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO uc_act_voices (act_id, tts_provider, voice_id, language, speed, expressiveness, pronunciations_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(act_id) DO UPDATE SET
                       tts_provider=excluded.tts_provider,
                       voice_id=excluded.voice_id,
                       language=excluded.language,
                       speed=excluded.speed,
                       expressiveness=excluded.expressiveness,
                       pronunciations_json=excluded.pronunciations_json,
                       updated_at=excluded.updated_at''',
                (clean_act, tts_provider, str(voice_id), str(language), sp, expr, json.dumps(pron, ensure_ascii=False), now),
            )
        return self.get_act_voice_identity(clean_act) or {}

    def get_act_voice_identity(self, act_id: str) -> dict[str, Any] | None:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_act_voices WHERE act_id=?', (str(act_id).upper(),)).fetchone()
        if not r:
            return None
        return {
            'act_id': r['act_id'],
            'tts_provider': r['tts_provider'],
            'voice_id': r['voice_id'],
            'language': r['language'],
            'speed': float(r['speed']),
            'expressiveness': float(r['expressiveness']),
            'pronunciations': json.loads(r['pronunciations_json']),
            'updated_at': float(r['updated_at']),
        }

    def list_act_voices(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute('SELECT act_id FROM uc_act_voices ORDER BY act_id').fetchall()
        return [self.get_act_voice_identity(r['act_id']) for r in rows if self.get_act_voice_identity(r['act_id'])]

    def get_pipeline_config(self) -> dict[str, Any]:
        with self._lock:
            r = self._db.execute('SELECT * FROM uc_voice_pipeline_config WHERE id=1').fetchone()
        return {
            'asr_provider': r['asr_provider'],
            'tts_provider': r['tts_provider'],
            'transport': r['transport'],
            'vad_enabled': bool(r['vad_enabled']),
            'aec_enabled': bool(r['aec_enabled']),
            'denoising_enabled': bool(r['denoising_enabled']),
            'pause_detection_ms': int(r['pause_detection_ms']),
            'turn_detection': r['turn_detection'],
            'translation_target': r['translation_target'],
            'reconnect_max_retries': int(r['reconnect_max_retries']),
            'transport_boundary': 'audiovisual_stream',
            'mcp_per_frame': False,
        }

    def configure_pipeline(
        self,
        *,
        asr_provider: str | None = None,
        tts_provider: str | None = None,
        transport: str | None = None,
        vad_enabled: bool | None = None,
        aec_enabled: bool | None = None,
        denoising_enabled: bool | None = None,
        pause_detection_ms: int | None = None,
        turn_detection: str | None = None,
    ) -> dict[str, Any]:
        """Persist validated voice pipeline selections without downloading weights or enabling billing."""
        cur = self.get_pipeline_config()
        asr = str(asr_provider or cur['asr_provider'])
        tts = str(tts_provider or cur['tts_provider'])
        tr = str(transport or cur['transport'])
        if asr not in self._asr_meta:
            raise ValueError(f'Unknown ASR provider: {asr!r}')
        if tts not in self._tts_meta:
            raise ValueError(f'Unknown TTS provider: {tts!r}')
        if tr not in REALTIME_TRANSPORTS:
            raise ValueError(f'Unknown realtime transport: {tr!r}')
        pause_ms = cur['pause_detection_ms'] if pause_detection_ms is None else max(120, min(int(pause_detection_ms), 3000))
        with self._lock, self._db:
            self._db.execute(
                '''UPDATE uc_voice_pipeline_config SET
                       asr_provider=?, tts_provider=?, transport=?,
                       vad_enabled=?, aec_enabled=?, denoising_enabled=?,
                       pause_detection_ms=?, turn_detection=?, updated_at=?
                   WHERE id=1''',
                (
                    asr, tts, tr,
                    1 if (cur['vad_enabled'] if vad_enabled is None else bool(vad_enabled)) else 0,
                    1 if (cur['aec_enabled'] if aec_enabled is None else bool(aec_enabled)) else 0,
                    1 if (cur['denoising_enabled'] if denoising_enabled is None else bool(denoising_enabled)) else 0,
                    pause_ms,
                    str(turn_detection or cur['turn_detection'])[:64],
                    time.time(),
                ),
            )
        return self.get_pipeline_config()

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        provider_id: str | None = None,
        language: str = 'es',
        cancelled: threading.Event | None = None,
    ) -> dict[str, Any]:
        if cancelled is not None and cancelled.is_set():
            return {'ok': False, 'cancelled': True, 'text': '', 'transport_boundary': 'audiovisual_stream'}
        pid = provider_id or self.get_pipeline_config()['asr_provider']
        with self._lock:
            adapter = self._asr_adapters.get(pid)
        if adapter is None:
            return {
                'ok': False,
                'provider_id': pid,
                'reason': 'adapter_not_bound_or_auth_required',
                'text': '',
                'transport_boundary': 'audiovisual_stream',
                'mcp_per_frame': False,
            }
        out = adapter(audio_bytes, language=language, cancelled=cancelled)
        if cancelled is not None and cancelled.is_set():
            return {'ok': False, 'cancelled': True, 'provider_id': pid, 'text': '', 'transport_boundary': 'audiovisual_stream'}
        return {
            'ok': True,
            'provider_id': pid,
            'transport_boundary': 'audiovisual_stream',
            'mcp_per_frame': False,
            **dict(out),
        }

    def synthesize_stream(
        self,
        text: str,
        *,
        act_id: str | None = None,
        provider_id: str | None = None,
        voice_id: str | None = None,
        language: str = 'es',
        cancelled: threading.Event | None = None,
    ) -> dict[str, Any]:
        identity = self.get_act_voice_identity(act_id) if act_id else None
        pid = provider_id or (identity['tts_provider'] if identity else self.get_pipeline_config()['tts_provider'])
        vid = voice_id or (identity['voice_id'] if identity else 'default')
        lang = identity['language'] if (identity and not language) else language
        prepared_text = apply_pronunciations(text, identity['pronunciations'] if identity else None)
        with self._lock:
            adapter = self._tts_adapters.get(pid)
        if adapter is None:
            return {
                'ok': False,
                'provider_id': pid,
                'voice_id': vid,
                'reason': 'adapter_not_bound_or_auth_required',
                'chunks': [],
                'prepared_text': prepared_text,
                'transport_boundary': 'audiovisual_stream',
                'mcp_per_frame': False,
            }
        raw_out = adapter(prepared_text, voice_id=vid, language=lang, cancelled=cancelled)
        chunks: list[bytes] = []
        aborted = False
        if isinstance(raw_out, (bytes, bytearray)):
            if cancelled is not None and cancelled.is_set():
                aborted = True
            else:
                chunks.append(bytes(raw_out))
        elif hasattr(raw_out, '__iter__') and not isinstance(raw_out, (str, dict)):
            for chunk in raw_out:
                if cancelled is not None and cancelled.is_set():
                    aborted = True
                    break
                if isinstance(chunk, (bytes, bytearray)):
                    chunks.append(bytes(chunk))
        return {
            'ok': not aborted,
            'cancelled': aborted,
            'provider_id': pid,
            'voice_id': vid,
            'language': lang,
            'prepared_text': prepared_text,
            'chunk_count': len(chunks),
            'total_bytes': sum(len(c) for c in chunks),
            'chunks': chunks,
            'transport_boundary': 'audiovisual_stream',
            'mcp_per_frame': False,
        }

    def select_live_voice_stack(self, *, profile: str = 'auto', budget_mode: str = 'free_only', preferred_lang: str = 'es') -> dict[str, Any]:
        allow_paid = budget_mode == 'authorized'
        asr_candidates = [
            (k, v) for k, v in self._asr_meta.items()
            if (v['local'] or allow_paid) and (profile != 'private_local' or v['local'])
        ]
        tts_candidates = [
            (k, v) for k, v in self._tts_meta.items()
            if (v['local'] or allow_paid) and (profile != 'private_local' or v['local'])
        ]
        # Prefer registered live adapters first, then fastest latency.
        asr_candidates.sort(key=lambda kv: (0 if kv[0] in self._asr_adapters else 1, 0 if kv[1]['streaming'] else 1, kv[1]['latency_ms']))
        tts_candidates.sort(key=lambda kv: (0 if kv[0] in self._tts_adapters else 1, 0 if kv[1]['streaming'] else 1, kv[1]['latency_ms']))
        transport = 'hybrid_duplex' if profile == 'private_local' or not allow_paid else 'livekit'
        return {
            'language': preferred_lang,
            'profile': profile,
            'budget_mode': budget_mode,
            'asr': {'provider_id': asr_candidates[0][0], **asr_candidates[0][1]} if asr_candidates else None,
            'tts': {'provider_id': tts_candidates[0][0], **tts_candidates[0][1]} if tts_candidates else None,
            'realtime_transport': {'id': transport, **REALTIME_TRANSPORTS[transport]},
            'full_duplex': True,
            'barge_in_priority': True,
            'transport_boundary': 'audiovisual_stream',
            'mcp_per_frame': False,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            asr_rows = [{'id': k, **v, 'live_adapter_bound': k in self._asr_adapters} for k, v in sorted(self._asr_meta.items())]
            tts_rows = [{'id': k, **v, 'live_adapter_bound': k in self._tts_adapters} for k, v in sorted(self._tts_meta.items())]
        return {
            'pipeline': self.get_pipeline_config(),
            'asr_providers': asr_rows,
            'tts_providers': tts_rows,
            'realtime_transports': [{'id': k, **v} for k, v in REALTIME_TRANSPORTS.items()],
            'act_voices': self.list_act_voices(),
            'transport_boundary': 'audiovisual_stream',
            'mcp_per_frame': False,
        }

    def export_capabilities(self) -> list[dict[str, Any]]:
        caps: list[dict[str, Any]] = []
        with self._lock:
            for k, v in self._asr_meta.items():
                bound = k in self._asr_adapters
                caps.append({
                    'capability_id': f'voice:asr:{k}',
                    'version': '1.0.0',
                    'entity_kind': 'capability',
                    'provider_id': f'voice:{k}',
                    'category': 'voice',
                    'title': v['title'],
                    'input_modalities': ['audio'],
                    'output_modalities': ['text'],
                    'transport': 'webrtc' if v.get('streaming') else 'native_api',
                    'auth_mode': v.get('auth', 'none'),
                    'permissions': ['voice:asr'],
                    'supports_streaming': bool(v.get('streaming')),
                    'supports_cancellation': True,
                    'latency_ms_estimate': float(v.get('latency_ms', 250.0)),
                    'cost_model': {'unit': 'audio_seconds', 'usd_per_unit': 0.0 if not v.get('paid') else 0.0001, 'billable': bool(v.get('paid'))},
                    'compatibility': {'local': bool(v.get('local')), 'role': 'asr'},
                    'health_status': 'verified' if bound else ('available' if v.get('local') else 'needs_config'),
                    'provenance': 'universal_voice_engine',
                    'license': 'provider_terms',
                    'verification_criteria': 'live_adapter_bound' if bound else 'catalog_descriptor',
                    'native_vs_tool': 'tool_adapter',
                })
            for k, v in self._tts_meta.items():
                bound = k in self._tts_adapters
                caps.append({
                    'capability_id': f'voice:tts:{k}',
                    'version': '1.0.0',
                    'entity_kind': 'capability',
                    'provider_id': f'voice:{k}',
                    'category': 'voice',
                    'title': v['title'],
                    'input_modalities': ['text'],
                    'output_modalities': ['audio'],
                    'transport': 'websocket' if v.get('streaming') else 'native_api',
                    'auth_mode': v.get('auth', 'none'),
                    'permissions': ['voice:tts'],
                    'supports_streaming': bool(v.get('streaming')),
                    'supports_cancellation': True,
                    'latency_ms_estimate': float(v.get('latency_ms', 200.0)),
                    'cost_model': {'unit': 'audio_seconds', 'usd_per_unit': 0.0 if not v.get('paid') else 0.0002, 'billable': bool(v.get('paid'))},
                    'compatibility': {'local': bool(v.get('local')), 'role': 'tts'},
                    'health_status': 'verified' if bound else ('available' if v.get('local') else 'needs_config'),
                    'provenance': 'universal_voice_engine',
                    'license': 'provider_terms',
                    'verification_criteria': 'live_adapter_bound' if bound else 'catalog_descriptor',
                    'native_vs_tool': 'tool_adapter',
                })
        return caps
