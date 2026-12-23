"""Pure, deterministic LIVE protocol primitives.

No network, model, Windows or filesystem dependency is required to import this
module.  That keeps audio framing, VAD timing, transcript stabilization and
REFLEX decisions independently testable with monotonic clocks.
"""
from __future__ import annotations

import base64
import json
import math
import re
import struct
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

SAMPLE_RATE = 16000
FRAME_MS = 20
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000          # 320 mono samples
FRAME_BYTES = FRAME_SAMPLES * 2                        # PCM16 little-endian
FRAME_SECONDS = FRAME_MS / 1000.0
PRE_ROLL_MS = 250
RING_MS = 2000
RING_FRAMES = RING_MS // FRAME_MS
PRE_ROLL_FRAMES = (PRE_ROLL_MS + FRAME_MS - 1) // FRAME_MS
MAX_UTTERANCE_SECONDS = 30.0
AUDIO_SCHEMA = 'axx.live.audio.v1'
FRAME_STRUCT = struct.Struct('<4sBBHIdHH')             # 24-byte header
FRAME_MAGIC = b'AXL1'


def plain(value: Any) -> str:
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(ch for ch in text if not unicodedata.combining(ch))


def _clean_text(value: Any) -> str:
    return re.sub(r'\s+', ' ', str(value or '')).strip()


# ---------------------------------------------------------------------------
# Binary audio framing + bounded buffers
# ---------------------------------------------------------------------------

def pack_frame(pcm: bytes, *, seq: int, capture_mono_ms: float, sample_rate: int = SAMPLE_RATE,
               flags: int = 0) -> bytes:
    """Pack one mono PCM16 frame.  The client normally resamples to 16 kHz/20 ms."""
    if not isinstance(pcm, (bytes, bytearray, memoryview)) or len(pcm) == 0 or len(pcm) % 2:
        raise ValueError('El frame PCM16 debe tener un número par de bytes.')
    if len(pcm) > 192000:  # 20 ms at 48 kHz mono is 1920 bytes; 100 ms is still bounded.
        raise ValueError('Frame de audio demasiado grande.')
    if type(seq) is not int or not 0 <= seq <= 0xFFFFFFFF:
        raise ValueError('seq de audio inválido.')
    if type(sample_rate) is not int or not 4000 <= sample_rate <= 192000:
        raise ValueError('sample_rate inválido.')
    capture = max(0.0, float(capture_mono_ms))
    samples = len(pcm) // 2
    return FRAME_STRUCT.pack(FRAME_MAGIC, flags & 0xFF, 1, FRAME_STRUCT.size, seq,
                             capture, sample_rate, samples) + bytes(pcm)


def unpack_frame(data: bytes) -> dict[str, Any]:
    if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) < FRAME_STRUCT.size:
        raise ValueError('Frame de audio incompleto.')
    raw = bytes(data)
    magic, flags, version, header_len, seq, capture, rate, samples = FRAME_STRUCT.unpack_from(raw, 0)
    if magic != FRAME_MAGIC or version != 1 or header_len != FRAME_STRUCT.size:
        raise ValueError('Cabecera de audio no reconocida.')
    pcm = raw[header_len:]
    if len(pcm) != samples * 2 or samples == 0:
        raise ValueError('Longitud PCM no coincide con la cabecera.')
    return {'seq': seq, 'capture_mono_ms': capture, 'sample_rate': rate, 'samples': samples,
            'flags': flags, 'pcm': pcm, 'received_mono': None}


def pcm16_to_float(pcm: bytes) -> list[float]:
    count = len(pcm) // 2
    if count == 0:
        return []
    return [v / 32768.0 for v in struct.unpack('<' + 'h' * count, pcm[:count * 2])]


def rms_pcm16(pcm: bytes) -> float:
    count = len(pcm) // 2
    if count == 0:
        return 0.0
    values = struct.unpack('<' + 'h' * count, pcm[:count * 2])
    return math.sqrt(sum((v / 32768.0) ** 2 for v in values) / count)


def float_to_pcm16(samples: list[float] | tuple[float, ...]) -> bytes:
    clipped = [max(-1.0, min(1.0, float(x))) for x in samples]
    return struct.pack('<' + 'h' * len(clipped), *(int(round(x * 32767)) for x in clipped))


def resample_pcm16(pcm: bytes, source_rate: int, target_rate: int = SAMPLE_RATE) -> bytes:
    """Linear resampling for device-native frames; worklet already sends 16 kHz."""
    if source_rate == target_rate or not pcm:
        return pcm
    if type(source_rate) is not int or not 4000 <= source_rate <= 192000:
        raise ValueError('sample_rate de origen inválido.')
    input_values = pcm16_to_float(pcm)
    if not input_values:
        return b''
    ratio = target_rate / float(source_rate)
    out_count = max(1, int(round(len(input_values) * ratio)))
    output = []
    for i in range(out_count):
        pos = i / ratio
        left = int(pos)
        frac = pos - left
        a = input_values[min(left, len(input_values) - 1)]
        b = input_values[min(left + 1, len(input_values) - 1)]
        output.append(a + (b - a) * frac)
    return float_to_pcm16(output)


def pcm16_to_wav(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """Build an in-memory RIFF/WAVE container for the existing Whisper adapter."""
    if len(pcm) % 2:
        pcm = pcm[:-1]
    data_size = len(pcm)
    header = struct.pack('<4sI4s4sIHHIIHH4sI',
                         b'RIFF', 36 + data_size, b'WAVE', b'fmt ', 16, 1, 1,
                         rate, rate * 2, 2, 16, b'data', data_size)
    return header + pcm


class AudioRingBuffer:
    """Bounded ring: 2 s history, 250 ms pre-roll delivered on speech start."""

    def __init__(self, max_frames: int = RING_FRAMES):
        self.max_frames = max(1, int(max_frames))
        self._frames: deque[dict[str, Any]] = deque(maxlen=self.max_frames)
        self.dropped = 0

    def append(self, pcm: bytes, *, seq: int, t: float, rms: float | None = None) -> dict[str, Any]:
        frame = {'seq': int(seq), 't': float(t), 'pcm': bytes(pcm), 'rms': rms_pcm16(pcm) if rms is None else float(rms)}
        if len(self._frames) == self.max_frames:
            self.dropped += 1
        self._frames.append(frame)
        return frame

    def pre_roll(self, frames: int = PRE_ROLL_FRAMES) -> list[dict[str, Any]]:
        return list(self._frames)[-max(1, int(frames)):]

    def since(self, seq: int) -> list[dict[str, Any]]:
        return [frame for frame in self._frames if frame['seq'] > int(seq)]

    def all(self) -> list[dict[str, Any]]:
        return list(self._frames)

    def clear(self) -> None:
        self._frames.clear()

    def snapshot(self) -> dict[str, Any]:
        return {'frames': len(self._frames), 'max_frames': self.max_frames,
                'buffered_ms': len(self._frames) * FRAME_MS, 'pre_roll_ms': PRE_ROLL_FRAMES * FRAME_MS,
                'dropped': self.dropped}


# ---------------------------------------------------------------------------
# Adaptive VAD with speculative pause and incomplete-phrase extension
# ---------------------------------------------------------------------------

INCOMPLETE_TAIL_RE = re.compile(
    r'(?:,|\b(?:y|e|pero|porque|por\s+que|que|para|con|sin|de|del|a|al|en|el|la|los|las|un|una|'
    r'lo|le|les|me|te|se|mi|tu|su|si|cuando|donde|como|mientras|aunque|entonces|luego|despues|'
    r'todavia|tambien|sino|o|ni|mas|menos|muy|tan|hacia|desde|hasta|entre|sobre)\s*)$', re.I)


def phrase_looks_incomplete(text: Any) -> bool:
    """A trailing connector/comma earns up to ~600 ms extension, never forever."""
    value = _clean_text(text)
    if not value:
        return False
    return bool(INCOMPLETE_TAIL_RE.search(plain(value).rstrip()))


class AdaptiveVad:
    """Adaptive energy VAD with bounded, measurable timing.

    Defaults: speculative pause 140 ms (120-180), initial endpoint 300 ms
    (250-350), extension up to 600 ms for unfinished Spanish/Dominican phrases.
    """

    def __init__(self, *, clock=__import__('time').monotonic, frame_ms: int = FRAME_MS,
                 calibration_ms: int = 300, voice_confirm_ms: int = 40,
                 speculative_ms: int = 140, endpoint_ms: int = 300,
                 extended_endpoint_ms: int = 600, tts_confirm_ms: int = 80,
                 min_threshold: float = 0.008, max_threshold: float = 0.08,
                 noise_escape_ms: int = 750, noise_escape_db: float = 10.0,
                 noise_steady_db: float = 6.0):
        self.clock = clock
        for name, value in (('speculative_ms', speculative_ms), ('endpoint_ms', endpoint_ms),
                            ('extended_endpoint_ms', extended_endpoint_ms),
                            ('voice_confirm_ms', voice_confirm_ms), ('tts_confirm_ms', tts_confirm_ms),
                            ('calibration_ms', calibration_ms), ('frame_ms', frame_ms)):
            if not isinstance(value, int) or value <= 0:
                raise ValueError(f'{name} debe ser un entero positivo.')
        if type(noise_escape_ms) is not int or noise_escape_ms < 0:
            raise ValueError('noise_escape_ms debe ser un entero no negativo.')
        if not math.isfinite(noise_escape_db) or not 3.0 <= float(noise_escape_db) <= 30.0:
            raise ValueError('noise_escape_db debe estar entre 3 y 30 dB.')
        if not math.isfinite(noise_steady_db) or not 1.0 <= float(noise_steady_db) <= 15.0:
            raise ValueError('noise_steady_db debe estar entre 1 y 15 dB.')
        if not 120 <= speculative_ms <= 180:
            raise ValueError('La pausa especulativa debe estar entre 120 y 180 ms.')
        if not 250 <= endpoint_ms <= 350:
            raise ValueError('El endpoint inicial debe estar entre 250 y 350 ms.')
        if not endpoint_ms < extended_endpoint_ms <= 600:
            raise ValueError('La extensión debe superar el endpoint inicial y no exceder 600 ms.')
        self.frame_ms = frame_ms
        self.calibration_frames = max(1, calibration_ms // frame_ms)
        self.voice_confirm_frames = max(1, voice_confirm_ms // frame_ms)
        self.tts_confirm_frames = max(1, tts_confirm_ms // frame_ms)
        self.speculative_ms = speculative_ms
        self.endpoint_ms = endpoint_ms
        self.extended_endpoint_ms = extended_endpoint_ms
        self.noise_escape_ms = noise_escape_ms
        self.noise_escape_db = float(noise_escape_db)
        self.noise_steady_db = float(noise_steady_db)
        self.min_threshold = min_threshold
        self.max_threshold = max_threshold
        self._calibration: list[float] = []
        self.noise_floor = 0.0
        self.threshold = min_threshold
        self.speaking = False
        self.phase = 'calibrating'
        self.gap_ms = 0.0
        self.last_voice_at: float | None = None
        self.started_at: float | None = None
        self._voice_run = 0
        self._silence_run = 0
        self._speculative_sent = False
        self._extended_announced = False
        self._tts_during_utterance = False
        self._last_t = None
        self._last_partial = ''
        self._frames_seen = 0
        self._peak_db = -120.0
        self._steady_ms = 0.0
        self._steady_lo = -120.0
        self._steady_hi = -120.0

    def reset(self, *, keep_noise: bool = True) -> None:
        self.speaking = False
        self.phase = 'listening' if keep_noise else 'calibrating'
        self.gap_ms = 0.0
        self.last_voice_at = None
        self.started_at = None
        self._voice_run = self._silence_run = 0
        self._speculative_sent = self._extended_announced = False
        self._tts_during_utterance = False
        self._peak_db = -120.0
        self._steady_ms = 0.0
        self._steady_lo = self._steady_hi = -120.0
        if not keep_noise:
            self._calibration = []
            self.noise_floor = 0.0
            self.threshold = self.min_threshold

    @staticmethod
    def _db(rms: float) -> float:
        return 20.0 * math.log10(max(float(rms), 1e-6))

    def _track_steady(self, rms: float, dt_ms: float) -> None:
        """Track a steady sound well below speech peak (fan, hum, coil whine)."""
        if self.noise_escape_ms <= 0:
            return
        db = self._db(rms)
        if db > self._peak_db - self.noise_escape_db:
            self._steady_ms = 0.0
            self._steady_lo = self._steady_hi = db
            return
        lo = min(self._steady_lo, db) if self._steady_ms > 0 else db
        hi = max(self._steady_hi, db) if self._steady_ms > 0 else db
        if self._steady_ms > 0 and hi - lo <= self.noise_steady_db:
            self._steady_lo, self._steady_hi = lo, hi
            self._steady_ms += dt_ms
        else:
            self._steady_lo = self._steady_hi = db
            self._steady_ms = dt_ms

    def _end_noise_escape(self, base: dict[str, Any], t: float) -> list[dict[str, Any]]:
        steady_rms = 10.0 ** (self._steady_hi / 20.0)
        self.noise_floor = max(self.noise_floor, min(self.max_threshold, steady_rms))
        self.threshold = max(self.min_threshold, min(self.max_threshold,
                                                       self.noise_floor * 2.5 + 0.002))
        incomplete = phrase_looks_incomplete(self._last_partial)
        event = {**base, 'event': 'speech_ended', 'reason': 'noise_escape',
                 'gap_ms': round(min(self.gap_ms, 99999.0), 3),
                 'duration_ms': round((t - (self.started_at or t)) * 1000.0, 3),
                 'trailing_incomplete': incomplete, 'during_tts': self._tts_during_utterance,
                 'noise_escape': True, 'steady_db': round(self._steady_hi, 3)}
        self.reset(keep_noise=True)
        return [event]

    def set_partial_text(self, text: Any) -> None:
        self._last_partial = _clean_text(text)

    def _update_noise(self, rms: float) -> None:
        if rms < self.noise_floor:
            self.noise_floor = self.noise_floor * 0.85 + rms * 0.15
        else:
            bounded = min(rms, self.max_threshold)
            self.noise_floor = self.noise_floor * 0.997 + bounded * 0.003
        self.threshold = max(self.min_threshold, min(self.max_threshold,
                                                       self.noise_floor * 2.5 + 0.002))

    def feed(self, rms: float, *, t: float | None = None, seq: int | None = None,
             tts_active: bool = False, sample_rate: int = SAMPLE_RATE) -> list[dict[str, Any]]:
        t = float(self.clock() if t is None else t)
        if self._last_t is not None and t < self._last_t:
            t = self._last_t
        dt_ms = self.frame_ms if self._last_t is None else max(0.0, (t - self._last_t) * 1000.0)
        if dt_ms <= 0:
            dt_ms = self.frame_ms
        self._last_t = t
        self._frames_seen += 1
        rms = max(0.0, float(rms))
        events: list[dict[str, Any]] = []
        base = {'t': t, 't_ms': round(t * 1000.0, 3), 'seq': seq}

        if self.phase == 'calibrating':
            self._calibration.append(rms)
            ordered = sorted(self._calibration[-max(5, self.calibration_frames):])
            self.noise_floor = ordered[len(ordered) // 2]
            self.threshold = max(self.min_threshold, min(self.max_threshold,
                                                           self.noise_floor * 2.5 + 0.002))
            if len(self._calibration) >= self.calibration_frames:
                self.phase = 'listening'
                events.append({**base, 'event': 'vad_ready', 'noise_floor': round(self.noise_floor, 6),
                               'threshold': round(self.threshold, 6)})
            return events

        if tts_active:
            self._tts_during_utterance = True
        effective_threshold = self.threshold
        if tts_active:
            # Echo residual is expected while TTS plays: require stronger, longer
            # evidence before a barge-in.  The client also attenuates locally
            # immediately on sustained residual voice.
            effective_threshold = max(self.threshold * 1.8, 0.012)
        voiced = rms > effective_threshold
        if tts_active and voiced:
            required = self.tts_confirm_frames
        else:
            required = self.voice_confirm_frames

        if not self.speaking:
            if not voiced:
                self._voice_run = 0
                self._update_noise(rms)
                return events
            self._voice_run += 1
            if self._voice_run < required:
                return events
            self.speaking = True
            self.phase = 'speaking'
            self.started_at = t - (required - 1) * self.frame_ms / 1000.0
            self.last_voice_at = t
            self._speculative_sent = self._extended_announced = False
            self.gap_ms = 0.0
            self._silence_run = 0
            self._peak_db = self._db(rms)
            self._steady_ms = 0.0
            self._steady_lo = self._steady_hi = self._db(rms)
            events.append({**base, 'event': 'speech_started', 'during_tts': bool(tts_active),
                           'rms': round(rms, 6), 'threshold': round(effective_threshold, 6),
                           'pre_roll_ms': PRE_ROLL_MS, 'sample_rate': sample_rate,
                           'vad_latency_ms': round((required - 1) * self.frame_ms, 3)})
            return events

        # Speaking state.
        if voiced:
            self._silence_run = 0
            self._peak_db = max(self._peak_db, self._db(rms))
            self._track_steady(rms, dt_ms)
            if self._speculative_sent and self.gap_ms >= self.speculative_ms:
                events.append({**base, 'event': 'speech_resumed', 'gap_ms': round(self.gap_ms, 3),
                               'extended': self.gap_ms >= self.endpoint_ms})
            self.gap_ms = 0.0
            self.last_voice_at = t
            self._speculative_sent = self._extended_announced = False
            if self.noise_escape_ms > 0 and self._steady_ms >= self.noise_escape_ms:
                return events + self._end_noise_escape(base, t)
            if self.started_at is not None and t - self.started_at >= MAX_UTTERANCE_SECONDS:
                events.append({**base, 'event': 'speech_ended', 'reason': 'max_length',
                               'gap_ms': 0.0, 'duration_ms': round((t - self.started_at) * 1000.0, 3),
                               'trailing_incomplete': False})
                self.reset(keep_noise=True)
            return events

        self.gap_ms = max(0.0, (t - (self.last_voice_at or t)) * 1000.0)
        if self.gap_ms < self.speculative_ms:
            return events
        if not self._speculative_sent:
            self._speculative_sent = True
            incomplete = phrase_looks_incomplete(self._last_partial)
            events.append({**base, 'event': 'speech_paused', 'speculative': True,
                           'gap_ms': round(self.gap_ms, 3), 'incomplete_tail': incomplete,
                           'can_extend': incomplete})
        incomplete = phrase_looks_incomplete(self._last_partial)
        endpoint = self.endpoint_ms
        if incomplete:
            endpoint = self.extended_endpoint_ms
            if self.gap_ms >= self.endpoint_ms and not self._extended_announced:
                self._extended_announced = True
                events.append({**base, 'event': 'speech_paused', 'speculative': True,
                               'extended': True, 'gap_ms': round(self.gap_ms, 3),
                               'incomplete_tail': True, 'endpoint_ms': endpoint})
        if self.gap_ms >= endpoint:
            reason = 'extended_endpoint' if incomplete else 'endpoint'
            events.append({**base, 'event': 'speech_ended', 'reason': reason,
                           'gap_ms': round(min(self.gap_ms, 99999.0), 3),
                           'duration_ms': round((t - (self.started_at or t)) * 1000.0, 3),
                           'trailing_incomplete': incomplete, 'during_tts': self._tts_during_utterance})
            self.reset(keep_noise=True)
        return events

    def snapshot(self) -> dict[str, Any]:
        return {'phase': self.phase, 'speaking': self.speaking,
                'noise_floor': round(self.noise_floor, 6), 'threshold': round(self.threshold, 6),
                'speculative_ms': self.speculative_ms, 'endpoint_ms': self.endpoint_ms,
                'extended_endpoint_ms': self.extended_endpoint_ms, 'gap_ms': round(self.gap_ms, 3),
                'noise_escape_ms': self.noise_escape_ms,
                'speech_active_ms': None if not self.speaking or self.started_at is None else round(self.gap_ms, 3),
                'frames_seen': self._frames_seen}


# ---------------------------------------------------------------------------
# Transcript stabilization, intent invalidation and deterministic REFLEX
# ---------------------------------------------------------------------------

REFLEX_ACTIONS = {
    'open_app': ('navigate', 'desktop_open'),
    'close_app': ('local_state', 'close_app'),
    'close_active': ('local_state', 'close_active'),
    'scroll': ('input', 'scroll'),
    'switch_window': ('input', 'switch_window'),
    'back': ('input', 'back'),
    'click_point': ('input', 'click_point'),
    'point': ('input', 'point'),
    'pause': ('conversation', 'pause'),
    'continue': ('conversation', 'continue'),
}

APP_ALIASES = {
    'google chrome': 'chrome', 'chrome': 'chrome', 'crom': 'chrome', 'crome': 'chrome',
    'croncil': 'chrome', 'cronchil': 'chrome', 'chorome': 'chrome', 'cum': 'chrome',
    'navegador chrome': 'chrome', 'google': 'chrome',
    'potifi': 'spotify', 'potify': 'spotify', 'spotifay': 'spotify',
    'espotifi': 'spotify', 'espotifai': 'spotify', 'espotify': 'spotify', 'spotifai': 'spotify',
    'edge': 'msedge', 'microsoft edge': 'msedge', 'excel': 'excel', 'microsoft excel': 'excel',
    'word': 'winword', 'microsoft word': 'winword', 'notepad': 'notepad',
    'bloc de notas': 'notepad', 'calculadora': 'calculator', 'calculator': 'calculator',
    'configuracion': 'settings', 'configuración': 'settings', 'settings': 'settings',
    'spotify': 'spotify', 'explorador': 'explorer', 'explorer': 'explorer',
    'explorador de archivos': 'explorer', 'whatsapp': 'whatsapp', 'telegram': 'telegram',
    'obsidian': 'obsidian', 'visual studio code': 'code', 'vs code': 'code', 'code': 'code',
}

BACKCHANNEL_RE = re.compile(
    r'^(?:ok(?:ay)?|okey|aja|ajá|si|sí|ya|mmm+|hmm+|claro|entiendo|bien|perfecto|'
    r'de acuerdo|dale|hum+|ah|oh|gracias|listo|sale|tá|ta|correcto|exacto)[\s,.!]*$', re.I)
INTERRUPTION_CONTINUE_RE = re.compile(
    r'^(?:(?:ok|okay|okey|aja|si|ya|dale|perfecto|bien|listo|de\s+acuerdo|ta|oye|por\s+favor)[\s,]+)*'
    r'(?:sigue(?:\s+trabajando)?(?:\s+mientras\s+hago\s+esto)?|'
    r'continua(?:\s+con\s+eso|\s+trabajando)?|sigue\s+con\s+eso|sigue\s+ahi)[\s,.!]*$', re.I)
NEGATION_RE = re.compile(
    r'\bno\s+(?:abras|abrir|cierres|cerrar|ejecutes|ejecutar|hagas|hacer|toques|tocar|'
    r'busques|buscar|env[ií]es|enviar|compres|comprar|borres|borrar|elimines|eliminar|'
    r'publiques|publicar|sigas|seguir|pongas|poner|muevas|mover|uses|usar)\b|'
    r'\bno\s+lo\s+hagas\b|\bno\s+quiero\s+que\s+(?:abras|cierres|ejecutes|busques|env[ií]es)\b|'
    r'\b(?:todav[ií]a|aun)\s+no\s+(?:abras|cierres|ejecutes|lo\s+hagas)\b', re.I)
QUESTION_RE = re.compile(
    r'^(?:[\s¿¡]*)(?:qu[eé]|c[oó]mo|cu[aá]ndo|d[oó]nde|por\s+qu[eé]|qui[eé]n|cu[aá]l|'
    r'cu[aá]nto|podr[ií]as|puedes|me\s+puedes|sabes|tienes)\b', re.I)
REPORTED_RE = re.compile(
    r'\b(?:dijo\s+que|me\s+dijo|pregunt[oó]\s+que|me\s+pregunt[oó]|seg[uú]n\s+[^,]{0,40}|'
    r'dice\s+que|escribi[oó]\s+que|texto\s+citar|la\s+cita|citando)\b', re.I)
CONDITIONAL_RE = re.compile(r'^(?:[\s¡¿]*)(?:si|en\s+caso\s+de\s+que|a\s+menos\s+que|cuando)\b', re.I)
QUOTED_FULL_RE = re.compile(r'''^[\s]*[«"“'\u2018][^«»"“”'\u2019]+[»"”'\u2019][\s.!?]*$''')
COMPOSITE_SPLIT_RE = re.compile(
    r'\s*(?:;|\n+|\s+(?:y\s+)?(?:luego|despu[eé]s)\s*,?\s+|\s+y\s+(?=busca|buscar|abre|abrir|cierra|cerrar|'
    r'env[ií]a|enviar|escribe|escribir|haz|hacer|pon|poner|sube|baja|ve|muestra|se[nñ]ala|reproduce)\b)\s*',
    re.I)


def split_clauses(text: Any) -> list[str]:
    raw = _clean_text(text)
    if not raw:
        return []
    parts = [part.strip(' ,') for part in COMPOSITE_SPLIT_RE.split(raw) if part.strip(' ,')]
    return parts or [raw]


def _canonical_target(raw: str) -> str:
    key = plain(raw).strip(' .!?')
    key = re.sub(r'^(?:la|el|las|los|mi|la\s+aplicacion|el\s+programa)\s+', '', key).strip()
    key = re.sub(r'^a\s+', '', key).strip()
    return APP_ALIASES.get(key, key)


_POLITE_PREFIX = (
    r'(?:(?:ok(?:ay)?|okey|oye|hey|hola|mira|escucha|a\s+ver|por\s+favor|por\s+esto|por\s+eso|'
    r'entonces|ahora|disculpa|perdona)[\s,]+)*'
    r'(?:(?:me\s+)?puedes|podrias|serias\s+tan\s+amable\s+de|quiero\s+que|necesito\s+que|'
    r'ayudame\s+a|hazme\s+el\s+favor\s+de)[\s,]+'
)
_ACTION_VERB = (
    r'(?:abre|abrir|abreme|lanza|lanzar|inicia|iniciar|arranca|cierra|cerrar|encierra|'
    r'baja|sube|pon|poner|cambia|cambiar|busca|buscar|dime|responde|explica|haz|hacer|muestra|'
    r'ensenia|reproduce|pausa|continua|sigue|detente)'
)
_POLITE_COMMAND_RE = re.compile(r'^[\s¡¿]*' + _POLITE_PREFIX + _ACTION_VERB + r'\b', re.I)
_CORRECTION_COMMAND_RE = re.compile(
    r'^[\s¡¿]*(?:no\s*,?\s*)?mejor\s+(?:abre|abrir|cierra|cerrar|encierra|pon|poner|sube|baja|'
    r'cambia|cambiar|busca|buscar|haz|hacer|muestra|reproduce)\b', re.I)


def classify_speech(text: Any) -> dict[str, Any]:
    raw = _clean_text(text)
    low = plain(raw)
    if not raw or BACKCHANNEL_RE.fullmatch(low):
        return {'executable': False, 'reason': 'backchannel', 'question': False, 'negated': False,
                'quoted': False, 'conditional': False, 'reported': False}
    reason = None
    polite_command = bool(_POLITE_COMMAND_RE.match(raw)) and '?' not in raw and '¿' not in raw
    correction_command = bool(_CORRECTION_COMMAND_RE.match(raw)) and '?' not in raw and '¿' not in raw
    if QUOTED_FULL_RE.match(raw) or REPORTED_RE.search(raw):
        reason = 'quoted_or_reported'
    elif correction_command:
        reason = None
    elif polite_command:
        # "Puedes abrir Spotify" sin signos de interrogación es una orden cortés,
        # no una pregunta; si lleva '?'/'¿' sigue bloqueada como pregunta.
        reason = None
    elif QUESTION_RE.search(raw) or '?' in raw or '¿' in raw:
        reason = 'question'
    elif CONDITIONAL_RE.search(raw):
        reason = 'conditional'
    elif NEGATION_RE.search(raw):
        reason = 'negation'
    return {'executable': reason is None, 'reason': reason,
            'question': reason == 'question', 'negated': reason == 'negation',
            'quoted': reason == 'quoted_or_reported', 'conditional': reason == 'conditional',
            'reported': reason == 'quoted_or_reported', 'negation_spans': [m.group(0) for m in NEGATION_RE.finditer(raw)]}


def resolve_reflex(text: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """OpenSky-style deterministic local resolution; never guesses coordinates."""
    context = context if isinstance(context, dict) else {}
    raw = _clean_text(text)
    if not raw:
        return {'kind': 'ignore', 'reason': 'empty'}
    check = classify_speech(raw)
    if not check['executable']:
        return {'kind': 'blocked' if check['reason'] != 'backchannel' else 'ignore',
                'reason': check['reason'], **check}
    clauses = split_clauses(raw)
    primary_text = clauses[0]
    result = _resolve_reflex_clause(primary_text, context)
    if result is None:
        # A composite whose first clause is not local may still have a local
        # second clause only when explicitly asked; never execute out of order.
        result = {'kind': 'unsupported', 'reason': 'no_deterministic_match', 'text': raw}
    if len(clauses) > 1 and result.get('kind') in ('reflex', 'needs_context', 'needs_clarification', 'needs_grounding'):
        result = {**result, 'kind': 'composite', 'primary': result, 'clauses': clauses,
                  'deferred_text': ' '.join(clauses[1:]).strip(),
                  'executable_primary': result.get('kind') == 'reflex'}
    result.setdefault('text', raw)
    return result


def _resolve_reflex_clause(raw: str, context: dict[str, Any]) -> dict[str, Any] | None:
    low = plain(raw)
    low = re.sub(r'[,.;:!?¡¿]+', ' ', low)
    low = re.sub(r'\s+', ' ', low).strip()
    low = re.sub(r'^(?:oye|hey|hola|ok|escucha)[,\s]+(?=axx\b)', '', low)
    low = re.sub(r'^axx[,\s]+', '', low)
    # The local recognizer writes «abre la» as «a ver la» or «Ávila» through a laptop microphone; only a bare known app counts, before «a ver» is dropped as a filler.
    low = re.sub(r'^(?:a\s+ver|haber|habre|avila)\s+(?:(?:la|el)\s+)?(excel|word|chrome|spotify|calculadora|notepad|configuracion)\s*$', r'abre \1', low).strip()
    # ASR dominicano sin puntuación: quita muletillas, cortesías y coletillas
    # antes de interpretar la orden; nunca convierte una pregunta con '?' en orden.
    fillers = (
        r'(?:(?:okay|ok|okey|oye|hey|hola|mira|escucha|a\s+ver|por\s+esto|por\s+eso|'
        r'entonces|ahora|por\s+favor|porfa|disculpa|perdona|me\s+puedes|me\s+podrias|'
        r'puedes|podrias|quiero\s+que|necesito\s+que|ayudame\s+a|hazme\s+el\s+favor\s+de)[,\s]+)+'
    )
    for _ in range(3):
        cleaned = re.sub(r'^' + fillers, '', low).strip(' ,')
        if cleaned == low:
            break
        low = cleaned
    low = re.sub(r'^(?:no\s*,?\s*)?mejor\s+(?=abre|abrir|cierra|cerrar|encierra|pon|poner|sube|baja|cambia|cambiar|busca|buscar|haz|hacer|muestra|reproduce)', '', low).strip()
    low = re.sub(r'^(?:oh|o|ay|ah)\s+(excel|word|chrome|spotify|calculadora|notepad|configuracion)\s*$', r'abre \1', low).strip()
    low = re.sub(r'\s+(?:(?:\w+\s+)?es\s+posible|si\s+puedes|por\s+favor|porfa|ahora|ya|gracias)\s*$', '', low).strip()
    if low in ('para', 'detente', 'deten', 'pausa', 'pausar', 'stop', 'calla', 'callate', 'silencio',
               'interrumpe', 'interrumpir', 'deten esto'):
        return {'kind': 'reflex', 'action': 'pause', 'semantic': 'pause', 'command_id': None,
                'effect_class': 'conversation', 'risk': 'none', 'local_only': True,
                'speech': 'Listo, me detengo.'}
    if low in ('continua', 'continúa', 'sigue', 'seguir', 'reanuda', 'reanudar', 'sigue adelante', 'continua adelante'):
        return {'kind': 'reflex', 'action': 'continue', 'semantic': 'continue', 'command_id': None,
                'effect_class': 'conversation', 'risk': 'none', 'local_only': True,
                'speech': 'Sigo.'}
    # Open exact app.
    match = re.fullmatch(r'(?:abre|abra|abrir|abreme|abri|abrio|habre|avre|ave|lanza|lanzar|inicia|iniciar|arranca)\s+'
                         r'(?:(?:la|el)\s+)?(?:aplicaci[oó]n\s+|programa\s+)?(.+)', low)
    if match:
        target = _canonical_target(match.group(1))
        if not target or len(target) > 60 or re.search(r'\b(?:y|pero|luego|despues)\b', target):
            return None
        if target in set(APP_ALIASES.values()):
            return {'kind': 'reflex', 'action': 'open_app', 'semantic': 'open_app',
                    'command_id': 'axx.app.open', 'inputs': {'application': target},
                    'effect_class': 'navigate', 'risk': 'desktop_open', 'low_risk': True,
                    'executable_on_partial': True, 'speech': f'Listo, abro {match.group(1).strip()}.'}
        # Unknown labels still go through the existing application catalogue at
        # execution time; REFLEX only prepares, never guesses a binary.
        return {'kind': 'reflex', 'action': 'open_app', 'semantic': 'open_app',
                'command_id': 'axx.app.open', 'inputs': {'application': target},
                'effect_class': 'navigate', 'risk': 'desktop_open', 'low_risk': True,
                'executable_on_partial': True, 'needs_catalog_validation': True,
                'speech': f'Preparo abrir {match.group(1).strip()}.'}
    # Close.
    if re.fullmatch(r'cierra(?:me)?\s+(?:eso|esto|esa|esta|la\s+ventana|la\s+aplicaci[oó]n|la\s+app|'
                    r'la\s+ventana\s+activa|esta\s+ventana|esa\s+ventana)', low):
        target = (context.get('current_window') or {}) if isinstance(context.get('current_window'), dict) else {}
        app = target.get('app_key') or target.get('process_name') or ''
        return {'kind': 'reflex', 'action': 'close_active', 'semantic': 'close_active',
                'command_id': 'axx.app.close' if app else 'axx.desktop.window.close',
                'inputs': {'application': app} if app else {},
                'requires_observation': not bool(app), 'risk': 'local_state', 'effect_class': 'local_state',
                'local_only': True, 'speech': 'Cierro esa ventana.'}
    match = re.fullmatch(r'(?:cierra|cerrar|cierrame|encierra|encierrame|serra|sierra)\s+(?:(?:la|el|mi)\s+)?(?:(?:aplicaci[oó]n|ventana)\s+(?:de\s+)?)?(.+)', low)
    if match:
        target = _canonical_target(match.group(1))
        if target == 'eso' or target.startswith(('esa ', 'esta ')):
            return {'kind': 'reflex', 'action': 'close_active', 'semantic': 'close_active',
                    'command_id': 'axx.desktop.window.close', 'inputs': {}, 'requires_observation': True,
                    'effect_class': 'local_state', 'risk': 'local_state', 'local_only': True,
                    'speech': 'Cierro esa ventana.'}
        return {'kind': 'reflex', 'action': 'close_app', 'semantic': 'close_app',
                'command_id': 'axx.app.close', 'inputs': {'application': target},
                'effect_class': 'local_state', 'risk': 'local_state', 'local_only': True,
                'speech': f'Cierro {match.group(1).strip()}.'}
    # Scroll / volume follow-ups.
    if re.search(r'\b(?:baja|bajar)\s+(?:un\s+chin|un\s+poco|un\s+poquito|poquito|chin)\b', low) or low in ('baja un chin', 'baja un poco', 'bajale un chin'):
        return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': 'down',
                'magnitude': 240, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Bajo un chin.'}
    if re.search(r'\b(?:sube|subir)\s+(?:un\s+chin|un\s+poco|un\s+poquito|poquito|chin)\b', low) or low in ('sube un chin', 'sube un poco', 'subele un chin'):
        return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': 'up',
                'magnitude': 240, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Subo un chin.'}
    if low in ('un poco mas', 'un poco más', 'mas', 'más', 'un chin mas', 'un chin más'):
        direction = context.get('last_scroll_direction') or 'down'
        return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': direction,
                'magnitude': 180, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Un poco más.'}
    if low in ('un poco menos', 'menos', 'un chin menos'):
        direction = 'up' if (context.get('last_scroll_direction') or 'down') == 'down' else 'down'
        return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': direction,
                'magnitude': 180, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Un poco menos.'}
    if re.fullmatch(r'(?:sube|subir)(?:\s+(?:un\s+poco|un\s+chin))?', low):
        if context.get('last_scroll_direction') or context.get('scroll_context'):
            return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': 'up',
                    'magnitude': 300, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                    'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Subo.'}
        return {'kind': 'needs_context', 'action': 'scroll', 'reason': 'scroll_context_missing',
                'speech': '¿Qué quieres que suba?'}
    if re.fullmatch(r'(?:baja|bajar)', low):
        if context.get('last_scroll_direction') or context.get('scroll_context'):
            return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': 'down',
                    'magnitude': 300, 'command_id': 'axx.desktop.input', 'requires_observation': True,
                    'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Bajo.'}
        return {'kind': 'needs_context', 'action': 'scroll', 'reason': 'scroll_context_missing',
                'speech': '¿Qué quieres que baje?'}
    # Window switch / correction.
    if re.fullmatch(r'(?:la\s+otra\s+ventana|en\s+la\s+otra\s+ventana|cambia\s+a\s+la\s+otra\s+ventana|'
                    r'cambia(?:r)?\s+de\s+ventana|siguiente\s+ventana|ventana\s+siguiente|'
                    r'no\s*,?\s*en\s+(?:la|el)\s+otro(?:a)?|en\s+(?:la|el)\s+otro(?:a)?|la\s+otra)', low):
        candidates = context.get('window_candidates') or context.get('targets') or []
        current = context.get('current_window') if isinstance(context.get('current_window'), dict) else {}
        if isinstance(candidates, list) and len(candidates) >= 2:
            current_id = current.get('window_id') or current.get('id')
            other = next((c for c in candidates if isinstance(c, dict) and (c.get('window_id') or c.get('id')) != current_id), None)
            if other is not None:
                return {'kind': 'reflex', 'action': 'switch_window', 'semantic': 'switch_window',
                        'window': other, 'command_id': 'axx.desktop.window.focus',
                        'effect_class': 'input', 'risk': 'local_state', 'local_only': True,
                        'speech': 'Cambio a la otra ventana.'}
        return {'kind': 'needs_clarification', 'action': 'switch_window',
                'reason': 'no_other_window', 'speech': '¿A cuál de las ventanas te refieres?'}
    # Back navigation.
    if re.fullmatch(r'(?:ve|ir|vuelve|volver|regresa|retrocede)\s+(?:para\s+)?atr[aá]s|'
                    r'(?:dale\s+)?para\s+atr[aá]s|atr[aá]s|p[aá]gina\s+anterior|'
                    r'vuelve\s+a\s+la\s+p[aá]gina\s+anterior', low):
        return {'kind': 'reflex', 'action': 'back', 'semantic': 'back',
                'keys': ['Alt', 'Left'], 'command_id': 'axx.desktop.input', 'inputs': {'action': 'hotkey', 'keys': ['Alt', 'Left']},
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'requires_observation': True,
                'speech': 'Voy atrás.'}
    # Reuse the existing bounded generic UIA resolver through LiveActionRuntime.
    # This semantic is not a coordinate binding and cannot execute speculatively.
    from backend.simplicity import _is_generic_pointing
    if _is_generic_pointing(low):
        return {'kind': 'reflex', 'action': 'point', 'semantic': 'point',
                'command_id': 'axx.desktop.pointer.move', 'inputs': {},
                'effect_class': 'input', 'risk': 'local_state', 'local_only': True,
                'requires_observation': True, 'executable_on_partial': False,
                'speech': 'Buscaré un elemento observado para señalar.'}
    # Click / point at grounded target; coordinates never invented here.
    if re.fullmatch(r'(?:haz|hacer|da|dar)\s+(?:clic|click|tap)\s+(?:ah[ií]|all[ií]|en\s+eso|sobre\s+eso)|'
                    r'clic\s+ah[ií]|click\s+ah[ií]', low):
        point = context.get('point') if isinstance(context.get('point'), dict) else None
        if point and isinstance(point.get('x'), (int, float)) and isinstance(point.get('y'), (int, float)):
            return {'kind': 'reflex', 'action': 'click_point', 'semantic': 'click_point',
                    'point': {'x': int(point['x']), 'y': int(point['y'])},
                    'grounding': point.get('grounding') or {},
                    'command_id': 'axx.desktop.input', 'effect_class': 'input',
                    'risk': 'local_state', 'local_only': True, 'speech': 'Hago clic ahí.'}
        if point and point.get('confidence') is not None and point.get('confidence') < 0.6:
            return {'kind': 'needs_clarification', 'action': 'click_point', 'reason': 'low_confidence',
                    'speech': 'No estoy seguro de ese punto. ¿Me lo señalas o lo describo mejor?'}
        return {'kind': 'needs_grounding', 'action': 'click_point', 'reason': 'no_grounded_point',
                'speech': '¿A qué elemento te refieres? Todavía no tengo un punto verificado.'}
    if re.fullmatch(r'(?:se[nñ][aá]la(?:lo|melo)?|se[nñ][aá]lame(?:lo)?|se[nñ]ala\s+eso|mu[eé]stra(?:me)?(?:lo)?|apunta(?:lo)?)', low):
        target = context.get('grounded_target') if isinstance(context.get('grounded_target'), dict) else None
        point = context.get('point') if isinstance(context.get('point'), dict) else None
        if point or target:
            return {'kind': 'reflex', 'action': 'point', 'semantic': 'point',
                    'point': {'x': int(point['x']), 'y': int(point['y'])} if point and isinstance(point.get('x'), (int, float)) and isinstance(point.get('y'), (int, float)) else None,
                    'target': target, 'command_id': 'axx.desktop.pointer.move',
                    'effect_class': 'input', 'risk': 'local_state', 'local_only': True,
                    'speech': 'Te lo señalo.'}
        return {'kind': 'needs_grounding', 'action': 'point', 'reason': 'no_grounded_target',
                'speech': '¿Qué quieres que te señale?'}
    return None


class StableTranscriptTracker:
    """Stable prefix + provisional suffix, with intent-revision invalidation."""

    def __init__(self):
        self.stable_tokens: list[str] = []
        self.previous_text = ''
        self.previous_signature = ''
        self.intent_revision = 0
        self.invalidations: list[dict[str, Any]] = []
        self.utterance_id = ''

    def reset(self, utterance_id: str = '') -> None:
        self.stable_tokens = []
        self.previous_text = ''
        self.previous_signature = ''
        self.utterance_id = utterance_id

    @staticmethod
    def _tokens(text: Any) -> list[str]:
        return [tok for tok in _clean_text(text).split(' ') if tok]

    @staticmethod
    def intent_signature(text: Any) -> str:
        raw = _clean_text(text)
        if not raw:
            return ''
        check = classify_speech(raw)
        preview = resolve_reflex(raw)
        semantic = preview.get('primary') if preview.get('kind') == 'composite' else preview
        actionable = semantic if isinstance(semantic, dict) and semantic.get('kind') in ('reflex', 'needs_context', 'needs_grounding', 'needs_clarification') else None
        signature = {
            'executable': check['executable'], 'reason': check['reason'],
            'action': (actionable or {}).get('action'),
            'command_id': (actionable or {}).get('command_id'),
            'inputs': (actionable or {}).get('inputs'),
            'clauses': split_clauses(raw) if preview.get('kind') == 'composite' else None,
            'negated': check['negated'], 'question': check['question'],
        }
        return json.dumps(signature, sort_keys=True, ensure_ascii=False)

    def update(self, text: Any, *, final: bool = False, now: float | None = None) -> dict[str, Any]:
        raw = _clean_text(text)
        tokens = self._tokens(raw)
        stable_len = 0
        previous_tokens = self._tokens(self.previous_text)
        limit = min(len(previous_tokens), len(tokens))
        while stable_len < limit and previous_tokens[stable_len].casefold() == tokens[stable_len].casefold():
            stable_len += 1
        previous_stable = list(self.stable_tokens)
        common_tokens = tokens[:stable_len]
        if final:
            new_stable = tokens
        else:
            # Last token is always provisional until the recognizer closes the
            # phrase, so a trailing negation/correction is never locked in.
            new_stable = common_tokens[:max(0, len(common_tokens))]
            if len(new_stable) == len(tokens):
                new_stable = new_stable[:-1]
        stable_text = ' '.join(new_stable)
        provisional_text = ' '.join(tokens[len(new_stable):])
        signature = self.intent_signature(raw)
        changed = signature != self.previous_signature and (bool(self.previous_text) or bool(final and signature))
        invalidated = False
        if changed:
            self.intent_revision += 1
            previous_sem = resolve_reflex(self.previous_text)
            current_sem = resolve_reflex(raw)
            invalidated = bool(self.previous_signature) and (
                previous_sem.get('kind') != current_sem.get('kind') or
                previous_sem.get('action') != current_sem.get('action') or
                previous_sem.get('inputs') != current_sem.get('inputs') or
                classify_speech(raw)['reason'] != classify_speech(self.previous_text)['reason'])
            self.invalidations.append({'at': now, 'from': self.previous_text, 'to': raw,
                                       'previous_signature': self.previous_signature,
                                       'signature': signature, 'invalidated': invalidated,
                                       'intent_revision': self.intent_revision})
            if len(self.invalidations) > 50:
                self.invalidations = self.invalidations[-50:]
        self.stable_tokens = new_stable
        self.previous_text = raw
        self.previous_signature = signature
        analysis = classify_speech(raw)
        preview = resolve_reflex(raw)
        semantic = preview.get('primary') if preview.get('kind') == 'composite' else preview
        return {
            'utterance_id': self.utterance_id, 'text': raw, 'final': bool(final),
            'stable_text': stable_text, 'provisional_text': provisional_text,
            'stable_tokens': list(new_stable), 'provisional_tokens': tokens[len(new_stable):],
            'common_prefix_tokens': common_tokens, 'previous_stable_tokens': previous_stable,
            'provisional_text': provisional_text, 'stable_text': stable_text,
            'intent_revision': self.intent_revision, 'changed': changed, 'invalidated': invalidated,
            'intent_signature': signature, 'analysis': analysis,
            'semantic': semantic, 'preview': preview,
            'preparable': bool(analysis['executable'] and isinstance(semantic, dict) and
                               semantic.get('kind') == 'reflex' and semantic.get('executable_on_partial')),
            'executable': bool(final and analysis['executable'] and isinstance(semantic, dict) and semantic.get('kind') == 'reflex'),
            'now': now,
        }


# ---------------------------------------------------------------------------
# Structured AX/UI Automation target matching (cheapest grounding tier)
# ---------------------------------------------------------------------------

AX_ORDINALS = {
    'primer': 1, 'primero': 1, 'primera': 1, '1': 1,
    'segundo': 2, 'segunda': 2, '2': 2,
    'tercero': 3, 'tercera': 3, '3': 3,
    'cuarto': 4, 'cuarta': 4, '4': 4,
    'quinto': 5, 'quinta': 5, '5': 5,
    'sexto': 6, 'sexta': 6, '6': 6,
    'septimo': 7, 'septima': 7, '7': 7,
    'octavo': 8, 'octava': 8, '8': 8,
    'noveno': 9, 'novena': 9, '9': 9,
    'decimo': 10, 'decima': 10, '10': 10,
    'ultimo': -1, 'ultima': -1,
    'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5,
    'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10, 'last': -1,
}
AX_STOP = {
    'el', 'la', 'los', 'las', 'un', 'una', 'unos', 'unas', 'de', 'del', 'en', 'a', 'al',
    'que', 'con', 'para', 'por', 'favor', 'the', 'a', 'an', 'on', 'in', 'of', 'to', 'at',
    'for', 'please', 'that', 'this', 'it', 'one', 'item', 'element', 'elemento', 'esa', 'ese',
    'eso', 'esta', 'este', 'esto', 'me', 'mi', 'y', 'and', 'or', 'o',
}
AX_ROLE_WORDS = {
    'field': {'campo', 'caja', 'entrada', 'cuadro', 'texto', 'input', 'textbox', 'searchbox', 'buscador', 'barra', 'field', 'box'},
    'button': {'boton', 'bot?n', 'button', 'enlace', 'link', 'pestana', 'pesta?a', 'tab', 'opcion', 'opci?n', 'item'},
    'menu': {'menu', 'men?', 'menuitem', 'opcion', 'opci?n'},
    'checkbox': {'casilla', 'checkbox', 'check', 'marca'},
    'radio': {'radio', 'opcion', 'opci?n'},
    'tab': {'pestana', 'pesta?a', 'tab'},
    'link': {'enlace', 'link'},
}
AX_ROLE_MATCH = {
    'field': ('edit', 'text', 'search', 'combo', 'input', 'document'),
    'button': ('button', 'boton', 'push', 'split', 'toggle', 'hyperlink'),
    'menu': ('menu', 'item'),
    'checkbox': ('check', 'checkbox'),
    'radio': ('radio',),
    'tab': ('tab',),
    'link': ('link', 'hyperlink'),
}


def _ax_text(candidate: dict[str, Any]) -> str:
    return ' '.join(str(candidate.get(k) or '') for k in
                    ('name', 'label', 'title', 'placeholder', 'text', 'value', 'automation_id', 'id', 'description'))


def _ax_tokens(text: Any) -> list[str]:
    return re.findall(r'[a-z0-9]+', plain(text or ''))


def _ax_bounds(candidate: dict[str, Any]) -> dict[str, float] | None:
    source = candidate.get('bounds') if isinstance(candidate.get('bounds'), dict) else candidate
    if not isinstance(source, dict):
        return None
    try:
        x = float(source.get('x')); y = float(source.get('y'))
        width = float(source.get('width', source.get('w', 0))); height = float(source.get('height', source.get('h', 0)))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, width, height)) or width <= 0 or height <= 0:
        return None
    if abs(x) > 1e7 or abs(y) > 1e7 or width > 1e7 or height > 1e7:
        return None
    return {'x': x, 'y': y, 'width': width, 'height': height}


def match_ax_element(target: Any, candidates: Any, *, threshold: float = 0.5) -> dict[str, Any] | None:
    """Match a spoken target against a bounded accessibility table.

    Cheap, deterministic tier before a vision grounder. It never invents
    coordinates: candidates without positive finite bounds, or disabled/offscreen
    controls, are ignored. Ordinals choose in reading order within the best
    matching role group.
    """
    if not isinstance(candidates, list) or not target:
        return None
    tokens = _ax_tokens(target)
    ordinal = next((AX_ORDINALS[t] for t in tokens if t in AX_ORDINALS), None)
    role_families = set()
    role_words = set()
    for token in tokens:
        for family, words in AX_ROLE_WORDS.items():
            if token in words:
                role_families.add(family)
                role_words.add(token)
    content = [t for t in tokens if t not in AX_STOP and t not in AX_ORDINALS and t not in role_words]
    phrase = ' '.join(content)
    scored: list[tuple[float, dict[str, Any], dict[str, float]]] = []
    for candidate in candidates[:64]:
        if not isinstance(candidate, dict):
            continue
        if candidate.get('enabled') is False or candidate.get('disabled') is True or candidate.get('offscreen') is True or candidate.get('visible') is False:
            continue
        bounds = _ax_bounds(candidate)
        if bounds is None:
            continue
        candidate_tokens = set(_ax_tokens(_ax_text(candidate)))
        if not candidate_tokens:
            continue
        if content:
            hit = sum(1 for word in content if word in candidate_tokens or any(
                len(other) > 2 and (other.startswith(word) or word.startswith(other)
                                    or (len(word) >= 4 and len(other) >= 4 and word[:3] == other[:3]))
                for other in candidate_tokens))
            score = hit / len(content)
            if phrase and phrase in plain(_ax_text(candidate)):
                score = max(score, 0.95)
        else:
            score = 0.6 if role_families else 0.0
        role = plain(candidate.get('role') or candidate.get('control_type') or candidate.get('type') or '')
        if role_families:
            matched_role = any(any(marker in role for marker in AX_ROLE_MATCH[family]) for family in role_families)
            score = score + 0.25 if matched_role else score * 0.45
        if any(marker in role for marker in ('static', 'textblock', 'label')) and role_families - {'field'}:
            score *= 0.8
        if score > 0:
            scored.append((min(score, 1.0), candidate, bounds))
    if not scored:
        return None
    best = max(score for score, _, _ in scored)
    if best < threshold:
        return None
    group = [(score, candidate, bounds) for score, candidate, bounds in scored if score >= best - 0.15]
    if ordinal is None:
        score, candidate, bounds = max(group, key=lambda item: (item[0], bool(item[1].get('layer')),
                                                                 -float(item[2]['y']), float(item[2]['x'])))
    else:
        roles = sorted({plain(c.get('role') or c.get('control_type') or c.get('type') or '') for _, c, _ in group})
        counts = {role: sum(1 for _, c, _ in group if plain(c.get('role') or c.get('control_type') or c.get('type') or '') == role) for role in roles}
        role = max(roles, key=lambda r: (counts[r], any(m in r for m in ('button', 'edit', 'text', 'link', 'item', 'tab'))))
        ordered = sorted([(s, c, b) for s, c, b in group if plain(c.get('role') or c.get('control_type') or c.get('type') or '') == role],
                         key=lambda item: (round(item[2]['y'] / 8), item[2]['x']))
        index = len(ordered) - 1 if ordinal == -1 else ordinal - 1
        if index < 0 or index >= len(ordered):
            return None
        score, candidate, bounds = ordered[index]
    label = next((str(candidate.get(k)) for k in ('name', 'label', 'title', 'placeholder', 'text', 'value', 'id') if candidate.get(k)), str(target))
    return {
        'status': 'FOUND', 'source': 'ax_match', 'confidence': round(float(score), 3),
        'label': label[:160], 'role': str(candidate.get('role') or candidate.get('control_type') or candidate.get('type') or ''),
        'bounds': bounds, 'point': {'x': int(round(bounds['x'] + bounds['width'] / 2)),
                                    'y': int(round(bounds['y'] + bounds['height'] / 2))},
        'candidate': candidate,
    }


# ---------------------------------------------------------------------------
# Barge-in classification and typed streaming tool calls
# ---------------------------------------------------------------------------

def classify_interruption(text: Any, *, active_kind: str = 'speaking') -> dict[str, Any]:
    """Classify speech heard during TTS/execution; never blanket-cancel."""
    raw = _clean_text(text)
    low = plain(raw).strip(' .!?')
    if not raw or BACKCHANNEL_RE.fullmatch(low):
        return {'type': 'BACKCHANNEL', 'should_stop_tts': False, 'cancels_work': False,
                'resume_after': True, 'text': raw, 'reason': 'backchannel_only'}
    if INTERRUPTION_CONTINUE_RE.fullmatch(low):
        return {'type': 'BACKCHANNEL', 'should_stop_tts': False, 'cancels_work': False,
                'resume_after': True, 'text': raw, 'reason': 'continue_working',
                'continue_working': True}
    if re.search(r'\b(?:emergencia|auxilio|socorro|parada\s+de\s+emergencia|deten\s+todo|det[eé]n\s+todo|'
                 r'para\s+todo|stop\s+total|cancela\s+todo|cancelar\s+todo|aborta\s+todo)\b', low):
        return {'type': 'EMERGENCY_STOP', 'should_stop_tts': True, 'cancels_work': True,
                'cancel_session': True, 'resume_after': False, 'text': raw, 'reason': 'emergency_stop'}
    if re.search(r'\b(?:cancela|cancelar|termina|terminar|cierra|cerrar|apaga|salir)\s+(?:la\s+|esta\s+|de\s+)?sesi[oó]n\b|'
                 r'\b(?:termina|cierra)\s+(?:axx|la\s+conversaci[oó]n)\b', low):
        return {'type': 'CANCEL_SESSION', 'should_stop_tts': True, 'cancels_work': True,
                'cancel_session': True, 'resume_after': False, 'text': raw, 'reason': 'cancel_session'}
    cancel_core = (r'(?:para(?:\s+ya)?|detente(?:\s+ya)?|deten|stop|cancela(?:r)?(?:\s+eso)?(?:\s+ya)?|'
                   r'aborta|deten\s+la\s+tarea|cancela\s+la\s+tarea|olvidalo(?:\s+ya)?|olvidate\s+de\s+eso|'
                   r'dejalo(?:\s+asi|\s+quieto)?|deja\s+eso|no\s+lo\s+hagas|no\s+sigas|no\s+continues)')
    if re.fullmatch(rf'(?:(?:axx|oye|por\s+favor)[,\s]+)*{cancel_core}[\s,.!]*', low):
        return {'type': 'CANCEL_TASK', 'should_stop_tts': True, 'cancels_work': True,
                'cancel_session': False, 'resume_after': False, 'text': raw, 'reason': 'cancel_active_task'}
    pause_core = (r'(?:pausa(?:r)?(?:\s+la\s+tarea)?|espera(?:te)?(?:\s+un\s+(?:chin|momento|segundito)|\s+un\s+momento)?|'
                  r'aguanta(?:\s+un\s+chin)?|un\s+(?:momento|chin|segundito)|hold(?:\s+on)?|'
                  r'para\s+un\s+(?:momento|chin))')
    if re.fullmatch(rf'(?:(?:axx|oye|por\s+favor)[,\s]+)*{pause_core}[\s,.!]*', low):
        return {'type': 'PAUSE', 'should_stop_tts': True, 'cancels_work': False,
                'pause_work': True, 'resume_after': True, 'text': raw, 'reason': 'pause'}
    if QUESTION_RE.search(raw) or '?' in raw or '¿' in raw:
        return {'type': 'QUESTION', 'should_stop_tts': True, 'cancels_work': True,
                'resume_after': False, 'text': raw, 'reason': 'question_during_speech'}
    if re.fullmatch(r'(?:dale\s+|ve\s+|vuelve\s+)?para\s+atras', low):
        return {'type': 'CHANGE_TARGET', 'should_stop_tts': True, 'cancels_work': True,
                'resume_after': False, 'text': raw, 'corrected_text': 'Ve atrás',
                'reason': 'change_target'}
    redirect = re.sub(r'^(?:no|mejor|perd[oó]n|corrige)\s*[,: ]+\s*', '', raw, flags=re.I).strip() or raw
    if (re.fullmatch(r'(?:no[,: ]+)?(?:mejor\s+)?(?:abre|abrir|cierra|cerrar|ve\s+a|ve|entra\s+en|cambia\s+a|'
                     r'selecciona|muestra)\s+(?:(?:la|el|esa|ese)\s+)?(?:otra|otro)(?:\s+.{1,80})?', low)
            or re.fullmatch(r'(?:no[,: ]+)?(?:mejor\s+)?(?:en\s+)?la\s+otra(?:\s+.{1,80})?', low)
            or re.fullmatch(r'(?:la\s+|el\s+)?(?:otra|otro)\s+(?:pestana|ventana|archivo|pagina|'
                            r'aplicacion|app|carpeta|elemento)(?:\s+.{1,80})?', low)):
        return {'type': 'CHANGE_TARGET', 'should_stop_tts': True, 'cancels_work': True,
                'resume_after': False, 'text': raw, 'corrected_text': redirect,
                'reason': 'change_target'}
    if re.match(r'^(?:no\b|mejor\b|corrige\b|correcci[oó]n\b|perd[oó]n\b|era\b|no\s+era\b|en\s+el\s+otro\b|'
                r'la\s+otra\b|eso\s+no\b)', low) or active_kind in ('executing', 'preparing'):
        if re.match(r'^(?:no\b|mejor\b|corrige\b|correcci[oó]n\b|perd[oó]n\b|era\b|no\s+era\b)', low):
            corrected = re.sub(r'^(?:no|mejor|corrige|correcci[oó]n|perd[oó]n)\s*[,: ]+\s*', '', raw, flags=re.I).strip() or raw
            return {'type': 'CORRECTION', 'should_stop_tts': True, 'cancels_work': True,
                    'resume_after': False, 'text': raw, 'corrected_text': corrected, 'reason': 'correction'}
    # Any other substantive speech during TTS is a new/question-like interruption:
    # stop speech immediately, keep it as a new request rather than losing it.
    return {'type': 'CORRECTION', 'should_stop_tts': True,
            'cancels_work': active_kind in ('executing', 'preparing', 'speaking'),
            'resume_after': False, 'text': raw, 'corrected_text': raw, 'redirect': True,
            'reason': 'new_spoken_request'}


TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    'open_app': {'required': {'application': 'app_id'}, 'optional': {}, 'risk': 'desktop_open'},
    'close_app': {'required': {'application': 'app_id'}, 'optional': {'expected_title': 'str'}, 'risk': 'local_state'},
    'focus_window': {'required': {'window_id': 'int', 'pid': 'int'}, 'optional': {}, 'risk': 'local_state'},
    'scroll': {'required': {'direction': ('enum', ['up', 'down']), 'magnitude': 'int'}, 'optional': {}, 'risk': 'local_state'},
    'click_point': {'required': {'x': 'int', 'y': 'int', 'observation_id': 'str'}, 'optional': {}, 'risk': 'local_state'},
    'hotkey': {'required': {'keys': 'key_list'}, 'optional': {}, 'risk': 'local_state'},
    'point': {'required': {'x': 'int', 'y': 'int'}, 'optional': {'label': 'str'}, 'risk': 'local_state'},
}
IRREVERSIBLE_TOOLS = {'delete', 'publish', 'purchase', 'execute_shell', 'send_message', 'run_command'}


def validate_tool_call(name: Any, arguments: Any) -> dict[str, Any]:
    """Strict typed validation; fragments, shell strings and extra keys are rejected."""
    if not isinstance(name, str) or name in IRREVERSIBLE_TOOLS:
        return {'valid': False, 'errors': ['tool_not_streamable'], 'normalized': None}
    if not re.fullmatch(r'[a-z][a-z0-9_]{1,40}', name):
        return {'valid': False, 'errors': ['invalid_tool_name'], 'normalized': None}
    if name not in TOOL_SCHEMAS:
        return {'valid': False, 'errors': ['unknown_tool'], 'normalized': None}
    if not isinstance(arguments, dict):
        return {'valid': False, 'errors': ['arguments_must_be_object'], 'normalized': None}
    schema = TOOL_SCHEMAS[name]
    allowed = set(schema['required']) | set(schema.get('optional') or {})
    errors: list[str] = []
    extra = set(arguments) - allowed
    if extra:
        errors.append('unexpected_fields:' + ','.join(sorted(extra)))
    normalized: dict[str, Any] = {}
    for key, spec in schema['required'].items():
        if key not in arguments:
            errors.append('missing:' + key)
            continue
        value = arguments[key]
        if isinstance(spec, tuple) and spec[0] == 'enum':
            if value not in spec[1]:
                errors.append('invalid_enum:' + key)
            else:
                normalized[key] = value
        elif spec == 'str':
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 240:
                errors.append('invalid_str:' + key)
            else:
                normalized[key] = value.strip()
        elif spec == 'app_id':
            if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_. -]{1,80}', value.strip()):
                errors.append('invalid_app_id:' + key)
            else:
                normalized[key] = value.strip().casefold()
        elif spec == 'int':
            if type(value) is not int or abs(value) > 10_000_000:
                errors.append('invalid_int:' + key)
            else:
                normalized[key] = value
        elif spec == 'key_list':
            if (not isinstance(value, list) or not 1 <= len(value) <= 4 or
                    any(not isinstance(k, str) or k not in {'Control', 'Alt', 'Shift', 'Left', 'Right', 'Up', 'Down', 'Tab', 'Backspace', 'Escape', 'Enter'} and not re.fullmatch(r'(?:F(?:[1-9]|1[0-2])|[A-Z])', k) for k in value) or
                    len(set(value)) != len(value) or any(k in {'Alt', 'Control', 'Shift'} for k in value[-1:])):
                errors.append('invalid_keys:' + key)
            else:
                normalized[key] = list(value)
    for key, spec in (schema.get('optional') or {}).items():
        if key not in arguments:
            continue
        value = arguments[key]
        if spec == 'str':
            if not isinstance(value, str) or len(value) > 400:
                errors.append('invalid_str:' + key)
            else:
                normalized[key] = value.strip()
        elif spec == 'int':
            if type(value) is not int or abs(value) > 10_000_000:
                errors.append('invalid_int:' + key)
            else:
                normalized[key] = value
    return {'valid': not errors, 'errors': errors, 'normalized': normalized if not errors else None,
            'tool': name, 'risk': schema['risk']}


class ToolCallBuffer:
    """Streaming tool arguments: buffer text until explicitly complete, then validate once."""

    def __init__(self):
        self._pending: dict[str, dict[str, Any]] = {}
        self.completed: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.received_fragments = 0
        self.stream_repeats = 0
        self.stream_reordered = 0
        self.stream_restarts = 0

    def _reject(self, call_id: str, reason: str, **extra: Any) -> dict[str, Any]:
        result = {'accepted': False, 'state': 'rejected', 'reason': reason, 'call_id': call_id, **extra}
        self.rejected.append(result)
        return result

    def _sync_stream(self, row: dict[str, Any], call_id: str) -> dict[str, Any] | None:
        """Commit only the new suffix of the current attempt; reject divergence."""
        got = row.get('got', '')
        committed = row['buffer']
        shared = min(len(got), len(committed))
        if got[:shared] != committed[:shared]:
            return self._reject(call_id, 'stream_diverged')
        if len(got) > len(committed):
            suffix = got[len(committed):]
            if len(committed) + len(suffix) > 8192:
                return self._reject(call_id, 'fragment_bounds')
            row['buffer'] = committed + suffix
        return None

    def _drain_pending(self, row: dict[str, Any], call_id: str) -> dict[str, Any] | None:
        got = row.get('got', '')
        pending = row.get('stream_pending') or {}
        while True:
            ready = [offset for offset in pending if offset <= len(got)]
            if not ready:
                return None
            progressed = False
            for offset in sorted(ready):
                text = pending[offset]
                if offset + len(text) <= len(got):
                    if got[offset:offset + len(text)] != text:
                        return self._reject(call_id, 'stream_diverged')
                    pending.pop(offset)
                    self.stream_repeats += 1
                    continue
                if got[offset:] != text[:len(got) - offset]:
                    return self._reject(call_id, 'stream_diverged')
                row['got'] = got + text[len(got) - offset:]
                pending.pop(offset)
                progressed = True
                break
            if not progressed:
                return None
            got = row['got']

    def _accept_offset_fragment(self, row: dict[str, Any], call_id: str, fragment: str,
                                event: dict[str, Any]) -> dict[str, Any]:
        offset = event.get('fragment_offset')
        attempt = event.get('fragment_attempt', 0)
        if type(offset) is not int or not 0 <= offset <= 8192 or type(attempt) is not int or attempt < 0 or attempt > 1_000_000:
            return self._reject(call_id, 'invalid_stream_offset')
        if not isinstance(fragment, str) or len(fragment) > 4096:
            return self._reject(call_id, 'fragment_bounds')
        previous_attempt = int(row.get('stream_attempt', -1))
        if attempt < previous_attempt:
            self.stream_repeats += 1
            return {'accepted': True, 'state': 'duplicate', 'call_id': call_id,
                    'buffered_chars': len(row['buffer']), 'ignored': 'stale_attempt'}
        if attempt > previous_attempt:
            if previous_attempt >= 0:
                self.stream_restarts += 1
            row['stream_attempt'] = attempt
            row['got'] = ''
            row['stream_pending'] = {}
        got = row.get('got', '')
        end = offset + len(fragment)
        if end <= len(got):
            if got[offset:end] != fragment:
                return self._reject(call_id, 'stream_diverged')
            self.stream_repeats += 1
            return {'accepted': True, 'state': 'duplicate', 'call_id': call_id,
                    'buffered_chars': len(row['buffer'])}
        if offset > len(got):
            pending = row.setdefault('stream_pending', {})
            if pending.get(offset, fragment) != fragment:
                return self._reject(call_id, 'stream_diverged')
            if offset in pending:
                self.stream_repeats += 1
                return {'accepted': True, 'state': 'duplicate', 'call_id': call_id,
                        'buffered_chars': len(row['buffer'])}
            if len(pending) >= 256:
                return self._reject(call_id, 'too_many_fragments')
            pending[offset] = fragment
            self.stream_reordered += 1
            return {'accepted': True, 'state': 'buffering', 'call_id': call_id,
                    'buffered_chars': len(row['buffer'])}
        if got[offset:] != fragment[:len(got) - offset]:
            return self._reject(call_id, 'stream_diverged')
        row['got'] = got + fragment[len(got) - offset:]
        failure = self._drain_pending(row, call_id)
        if failure:
            return failure
        failure = self._sync_stream(row, call_id)
        if failure:
            return failure
        return {'accepted': True, 'state': 'buffering', 'call_id': call_id,
                'buffered_chars': len(row['buffer'])}

    def accept(self, event: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(event, dict):
            raise ValueError('Evento de herramienta inválido.')
        call_id = str(event.get('call_id') or '').strip()
        name = str(event.get('tool') or event.get('name') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', call_id):
            raise ValueError('call_id de herramienta inválido.')
        row = self._pending.setdefault(call_id, {'tool': name, 'buffer': '', 'complete': False, 'arguments': None,
                                                  'got': '', 'stream_pending': {}, 'stream_attempt': -1})
        if name and row['tool'] != name:
            row['tool'] = name
        self.received_fragments += 1
        fragment = event.get('arguments_fragment')
        duplicate_fragment = False
        if fragment is not None:
            if 'fragment_offset' in event:
                streamed = self._accept_offset_fragment(row, call_id, fragment, event)
                if streamed.get('state') == 'rejected':
                    return streamed
                duplicate_fragment = streamed.get('state') == 'duplicate'
            else:
                if not isinstance(fragment, str) or len(fragment) > 4096 or len(row['buffer']) + len(fragment) > 8192:
                    result = {'accepted': False, 'state': 'rejected', 'reason': 'fragment_bounds',
                              'call_id': call_id}
                    self.rejected.append(result)
                    return result
                row['buffer'] += fragment
        if event.get('arguments') is not None:
            if not isinstance(event['arguments'], dict):
                result = {'accepted': False, 'state': 'rejected', 'reason': 'arguments_must_be_object',
                          'call_id': call_id}
                self.rejected.append(result)
                return result
            row['arguments'] = dict(event['arguments'])
        if row['tool'] in IRREVERSIBLE_TOOLS:
            result = {'accepted': False, 'state': 'rejected', 'reason': 'irreversible_tool_never_streamed',
                      'call_id': call_id}
            self.rejected.append(result)
            self._pending.pop(call_id, None)
            return result
        complete = (event.get('arguments_complete') is True or event.get('final') is True
                    or (event.get('arguments') is not None and 'arguments_complete' not in event))
        if not complete:
            return {'accepted': True, 'state': 'duplicate' if duplicate_fragment else 'buffering',
                    'call_id': call_id, 'buffered_chars': len(row['buffer'])}
        if row['arguments'] is None:
            try:
                parsed = json.loads(row['buffer']) if row['buffer'].strip() else None
            except (ValueError, TypeError):
                result = {'accepted': False, 'state': 'rejected', 'reason': 'invalid_json',
                          'call_id': call_id}
                self.rejected.append(result)
                self._pending.pop(call_id, None)
                return result
            if not isinstance(parsed, dict):
                result = {'accepted': False, 'state': 'rejected', 'reason': 'arguments_must_be_object',
                          'call_id': call_id}
                self.rejected.append(result)
                self._pending.pop(call_id, None)
                return result
            row['arguments'] = parsed
        validation = validate_tool_call(row['tool'], row['arguments'])
        self._pending.pop(call_id, None)
        if not validation['valid']:
            result = {'accepted': False, 'state': 'rejected', 'reason': 'schema_validation',
                      'errors': validation['errors'], 'call_id': call_id}
            self.rejected.append(result)
            return result
        call = {'call_id': call_id, 'tool': row['tool'], 'arguments': validation['normalized'],
                'risk': validation['risk'], 'state': 'ready', 'verified': False}
        self.completed.append(call)
        return {'accepted': True, 'state': 'ready', 'call': call, 'call_id': call_id}

    def pending(self) -> list[dict[str, Any]]:
        return [{'call_id': key, **value} for key, value in self._pending.items()]


# ---------------------------------------------------------------------------
# Monotonic latency telemetry
# ---------------------------------------------------------------------------

class LatencyRecorder:
    """Bounded monotonic latency samples with p50/p95/p99 and honest sample counts."""

    def __init__(self, max_samples: int = 2048):
        self.max_samples = max(16, int(max_samples))
        self._samples: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=self.max_samples))
        self.counts: dict[str, int] = defaultdict(int)

    def record(self, name: str, value_ms: float, *, tags: dict[str, Any] | None = None) -> float:
        value = float(value_ms)
        if not math.isfinite(value) or value < 0:
            raise ValueError('Muestra de latencia inválida.')
        self._samples[name].append(value)
        self.counts[name] += 1
        return value

    def measure(self, name: str, started_mono: float, *, clock=None):
        clock = clock or __import__('time').monotonic
        return self.record(name, (clock() - started_mono) * 1000.0)

    @staticmethod
    def percentile(sorted_values: list[float], pct: float) -> float:
        if not sorted_values:
            return 0.0
        if len(sorted_values) == 1:
            return round(sorted_values[0], 3)
        rank = (len(sorted_values) - 1) * pct
        low = int(math.floor(rank))
        high = int(math.ceil(rank))
        if low == high:
            return round(sorted_values[low], 3)
        value = sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (rank - low)
        return round(value, 3)

    def summary(self, name: str | None = None, *, min_samples: int = 20) -> dict[str, Any]:
        def one(metric: str) -> dict[str, Any]:
            values = sorted(self._samples.get(metric, []))
            count = self.counts.get(metric, 0)
            enough = count >= min_samples
            return {'count': count, 'sufficient_samples': enough, 'min_samples': min_samples,
                    'p50_ms': self.percentile(values, 0.50), 'p95_ms': self.percentile(values, 0.95),
                    'p99_ms': self.percentile(values, 0.99),
                    'min_ms': round(values[0], 3) if values else None,
                    'max_ms': round(values[-1], 3) if values else None,
                    'status': 'MEASURED' if enough else 'INSUFFICIENT_SAMPLES'}
        if name is not None:
            return one(name)
        return {metric: one(metric) for metric in sorted(set(self._samples) | set(self.counts))}

    def snapshot_raw(self) -> dict[str, list[float]]:
        return {name: list(values) for name, values in self._samples.items()}
