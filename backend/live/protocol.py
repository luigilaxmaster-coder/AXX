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

from backend.actions.command_language import tabs_kept, tabs_wanted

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
                 'duration_ms': round((t - (t if self.started_at is None else self.started_at)) * 1000.0, 3),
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

        self.gap_ms = max(0.0, (t - (t if self.last_voice_at is None else self.last_voice_at)) * 1000.0)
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
                           'duration_ms': round((t - (t if self.started_at is None else self.started_at)) * 1000.0, 3),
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
    'cronch': 'chrome', 'croncil': 'chrome', 'cronchil': 'chrome', 'chorome': 'chrome', 'cum': 'chrome',
    'navegador chrome': 'chrome', 'google': 'chrome',
    'potifi': 'spotify', 'potify': 'spotify', 'spotifay': 'spotify',
    'espotifi': 'spotify', 'espotifai': 'spotify', 'espotify': 'spotify', 'spotifai': 'spotify',
    'edge': 'msedge', 'microsoft edge': 'msedge', 'excel': 'excel', 'microsoft excel': 'excel',
    'word': 'winword', 'microsoft word': 'winword', 'notepad': 'notepad',
    'bloc de notas': 'notepad', 'blog de notas': 'notepad', 'vlog de notas': 'notepad', 'block de notas': 'notepad', 'calculadora': 'calculator', 'calculator': 'calculator',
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
    r'\bno\s+l[oa]s?\s+(?:hagas|abras|cierres|toques|pongas|muevas|quites|borres|env[ií]es)\b|\bno\s+quiero\s+que\s+(?:abras|cierres|ejecutes|busques|env[ií]es)\b|'
    # Only his own whole sentence: «escribe no subas la foto» and «pon No me conectes» carry those words as text.
    r'^[\s¡]*(?:(?:todav[ií]a|a[uú]n|ya)\s+)?no\s+(?:quiero\s+que\s+)?(?:(?:me|te|se|l[oae]s?)\s+)*(?:apagues|apagar|prendas|enciendas|actives|desactives|conectes|desconectes|bloquees|reinicies|suspendas|canceles|subas|bajes|silencies|mutees)\b[^,.;]*$|'
    r'\b(?:todav[ií]a|aun)\s+no\s+(?:abras|cierres|ejecutes|lo\s+hagas)\b', re.I)
QUESTION_RE = re.compile(
    r'^(?:[\s¿¡]*)(?:qu[eé]|c[oó]mo|cu[aá]ndo|d[oó]nde|por\s+qu[eé]|qui[eé]n|cu[aá]l|'
    r'cu[aá]nto|podr[ií]as|puedes|me\s+puedes|sabes|tienes)\b', re.I)
REPORTED_RE = re.compile(
    r'\b(?:dijo\s+que|me\s+dijo|pregunt[oó]\s+que|me\s+pregunt[oó]|seg[uú]n\s+[^,]{0,40}|'
    r'dice\s+que|escribi[oó]\s+que|texto\s+citar|la\s+cita|citando)\b', re.I)
CONDITIONAL_RE = re.compile(r'^(?:[\s¡¿]*)(?:si|en\s+caso\s+de\s+que|a\s+menos\s+que|cuando)\b', re.I)
QUOTED_FULL_RE = re.compile(r'''^[\s]*[«"“'\u2018][^«»"“”'\u2019]+[»"”'\u2019][\s.!?]*$''')
_CLAUSE_VERB = (
    r'(?:busca(?:r|me)?|b[uú]scame|abr(?:e|ir|eme)|[aá]breme|cierra(?:me)?|ci[eé]rrame|cerrar|env[ií]a|enviar|escrib(?:e|ir|eme)|escr[ií]beme|haz(?:me)?|'
    r'hacer|pon(?:er|me|le|lo|la)?|googlea|s[uú]be(?:le|me)?|b[aá]ja(?:le|me)?|ve(?:te)?|entra(?:r)?|m[eé]tete|ll[eé]vame|muestra(?:me)?|mu[eé]strame|se[nñ][aá]la(?:me)?|'
    r'reprod[uú]ce(?:me)?|minimiza(?:la|lo)?|minim[ií]zal[oa]|maximiza(?:la|lo)?|maxim[ií]zal[oa]|cambia(?:te)?|pasa(?:la|lo|te)?|mueve(?:la|lo)?|m[uú]evel[oa]|quita|teclea|silencia|pausa|recarga|refresca|copia|pega|presiona|pulsa|dale|abras|cierres|busques|pongas|subas|bajes|entres|vayas|minimices|maximices|'
    # «conecta» or «activa» only starts another order when this computer's own things follow.
    r'(?:apaga|enciende|prende|activa|desactiva|conecta|desconecta|bloquea|reinicia|suspende)(?=\s+(?:(?:el|la|mi|esta?)\s+)?(?:wi-?\s?fi|bluetooth|sonido|pantalla|sesi[oó]n|computadora|compu|pc|laptop)\b)|'
    r'(?:cancela|anula|det[eé]n)(?=\s+(?:el\s+)?(?:apagado|reinicio)\b))'
)
COMPOSITE_SPLIT_RE = re.compile(
    r'\s*(?:;|\n+|[\s,.]+(?:y\s+|e\s+)?(?:luego|despu[eé]s(?!\s+de)|entonces)\s*,?\s+(?:me\s+)?(?=' + _CLAUSE_VERB + r'\b)|'
    r'[,.]?\s+(?:y|e)\s+(?:tambi[eé]n\s+|adem[aá]s\s+|que\s+|me\s+|ah[ií]\s+)*(?=' + _CLAUSE_VERB + r'\b)|[,.]\s+(?=' + _CLAUSE_VERB + r'\b))\s*',
    re.I)


_FILLER_ONLY = re.compile(r'(?:(?:okay|okey|ok|oye|hey|hola|axx|mira|escucha|a\s+ver|por\s+esto|por\s+eso|entonces|ahora|por\s+favor|porfa|'
                          r'disculpa|perdona|bueno|pues|dale|si|ya|gracias|perfecto|bien|primero|eh|este|no|espera(?:te)?|perdon|mejor|digo)[\s,.]*)+')
# «abre Chrome abre YouTube»: people chain orders without «y»; only after a first order that opens or closes.
_RUN_ON_RE = re.compile(r'(?<!que)(?<!donde)(?<!\bse)(?<!\by)(?<!\bo)\s+(?=(?:abre|[aá]breme|cierra|ci[eé]rrame|busca|b[uú]scame|ponl[oa]|maxim[ií]zal[oa]|minim[ií]zal[oa])\b)', re.I)
_SIDE_BY_SIDE = re.compile(r'(?:pon|coloca|ponme|abre)\s+(.+?)\s+y\s+(.+?)\s+(?:lado\s+a\s+lado|uno\s+al\s+lado\s+del\s+otro|juntos)[.!\s]*', re.I)
_OPENS_SITE = re.compile(r'(?:(?:me\s+)?(?:puedes|podrias|quiero(?:\s+que)?|necesito(?:\s+que)?)\s+)?(?:abre|abreme|abras|abrir|entra\s+a|entra\s+en|ve\s+a|vete\s+a|metete\s+(?:a|en))\s+(?:el\s+|la\s+|los\s+|las\s+|mis?\s+)?(.{2,40})')
_WEB_SEARCH = re.compile(r'(?:google\s+)?(?:chrome|edge|firefox|brave|opera|bing|duckduckgo|internet|google)|(?:(?:una|otra|nueva)\s+)*(?:navegador|pestana|pagina|ventana)(?:\s+nueva)?')
_SEARCH_INSIDE = re.compile(r'(?:busca|buscame|encuentra)\s+.+\s+dentro\s+de\s+.+|(?:busca|buscame|encuentra)\s+.+\s+en\s+(?:el\s+|la\s+)?(?:whatsapp|telegram|discord|word|excel|outlook|gmail|drive|antigravity|instagram|facebook|amazon)|'
                            r'(?:busca|buscame|encuentra)\s+(?:algo\s+)?en\s+(?:el\s+|la\s+|los\s+|las\s+|mis?\s+)?(?:google\s+drive|whatsapp|telegram|discord|word|excel|outlook|gmail|drive|antigravity|instagram|facebook|amazon|'
                            r'archivos|documentos|descargas|correos?|mensajes|fotos|carpetas?|pc|computadora)\b.*')
_OPEN_THERE = re.compile(r'(.*?\b(?:abre|[aá]breme)\s+)(.+?)\s+en\s+(?:la\s+(?:otra|segunda)\s+pantalla|el\s+(?:otro|segundo)\s+monitor)[.!\s]*', re.I)


_KNOWN_AFTER_SEE = r'(?:(?:la|el)\s+)?(?:excel|word|chrome|spotify|calculadora|notepad|configuraci[oó]n)(?:\W+(?:por\s+favor|porfa|ahora|ya|gracias))*\W*$'
_OPENER_RE = re.compile(
    r'^[\s¡]*(?:(?:oye|hey|hola|axx|okay|okey|ok|bueno|pues|eh|este|primero|por\s+favor|porfa|disculpa|perdona|escucha|entonces)[\s,.:]+(?=\w)|'
    rf'a\s+ver[\s,]+(?!{_KNOWN_AFTER_SEE})(?=\w)|'
    # «dale play» and «mira eso» are complete; «dale, abre…» and «mira, abre…» only lead into the order.
    r's[ií]\s*[,.]\s*(?=\w)|(?:dale|mira|ya|anda|perfecto|gracias|listo)(?:\s*[,.]\s*(?=\w)|\s+(?=(?:me\s+)?(?:puedes|quiero|necesito|abre|[aá]breme|cierra|ci[eé]rrame|busca|b[uú]scame|pon|ponme|entra|escribe|minimiza|maximiza|cambia)\b)))+', re.I)
_CLOSER_RE = re.compile(r'(?:[\s,.]+(?:por\s+favor|porfa|gracias)|(?<!\bde)(?<!\bhasta)(?<!\bpor)(?<!\by)[\s,]+(?:ahora(?:\s+mismo)?|ya))+[\s.!]*$', re.I)


# He stops what is under way, alone or before anything else he says.
_STOP = r'(?:(?:ya\s+)?(?:para(?:te)?|p[aá]rate|det[eé]nte|det[eé]n|stop|basta)(?:\s+(?:todo|ah[ií]|eso|ya|un\s+(?:momento|segundo|chin|poco)))*|no\s+sigas|cancela(?:lo)?(?:\s+(?:eso|todo))?|olv[ií]dalo|olvida\s+eso|d[eé]jalo(?:\s+as[ií])?|deja\s+eso)'
_STOP_LEAD = re.compile(rf'[\s¡]*(?:(?:no|axx|oye)[\s,]+)*({_STOP})(?:\s+ya)?(?:[\s,.!]+(?:{_STOP}|ya)\b)*(?:\s*[,.;!]+\s*(?:y\s+)?|\s+y\s+|\s*$)', re.I)
_YES_WORD = r'(?:si|sip|dale|ok|okey|okay|haz(?:lo|la)|hagal[oa]|claro(?:\s+que\s+si)?|adelante|confirmo|correcto|exacto|vale|por\s+supuesto|de\s+una|(?:es)?ta\s+bien|(?:asi|eso)\s+mismo)'
_YES_RE = re.compile(rf'(?:(?:por\s+favor|porfa|ya|axx|pues)[\s,.!]+)*{_YES_WORD}(?:[\s,.!]+(?:{_YES_WORD}|por\s+favor|porfa|ya|axx|gracias|pues|senor(?:a|ita)?))*[\s,.!]*')
# «Sí, hazlo» is often heard as «Sí, eso». Only so written: «si eso…» and «ya, si eso» put it off.
_YES_THAT = re.compile(r'¡?\s*sí[,.]\s*eso\s*[.!]?', re.I)
_YES_LEAD = re.compile(rf'{_YES_WORD}(?:[\s,.!]+{_YES_WORD})*[\s,.!]+')
_NO_RE = re.compile(r'(?:no|nop|mejor\s+no|dejalo|cancela(?:lo)?|nada)(?:[\s,.!]+(?:no|gracias|lo\s+hagas|asi|dejalo|nada|eso|mejor|axx))*[\s,.!]*')
_TOOK_BACK = re.compile(r'(?:,\s*|(?<=\w)\s+)(?:(?:ay|ah|oh)\s+)?(?:no|perd[oó]n|digo|mentira|me\s+equivoqu[eé])(?:[\s,]+(?:no|perd[oó]n|digo|mejor|espera(?:te)?|mentira))*[\s,.]*$', re.I)
_DICTATES = re.compile(r'(?:^|[,.;]\s*|\b(?:y|luego|despu[eé]s)\s+)(?:escribe|escr[ií]beme|teclea|dicta)\s', re.I)
_SEARCHES = re.compile(r'(?:b[uú]sca(?:me|r)?|googlea(?:me)?|encuentra)\b', re.I)
_ASKS = re.compile(r'\b(?:c[oó]mo|qu[eé]|cu[aá]l(?:es)?|cu[aá]ndo|cu[aá]nt[oa]s?|d[oó]nde|qui[eé]n)\b', re.I)
_INFINITIVE = re.compile(r'(?:abrir|cerrar|buscar|poner|entrar|escribir|hacer|enviar|cambiar|subir|bajar)\b', re.I)
# «busca por qué se apaga y enciende la computadora» is one search about a fault.
_ON_AND_OFF = re.compile(r'(?:apaga|enciende|prende|activa|desactiva|conecta|desconecta|bloquea|reinicia|suspende|cierra)\b', re.I)


def stop_lead(text: Any) -> dict[str, Any] | None:
    raw = _clean_text(text)
    raw = _OPENER_RE.sub('', raw).strip() or raw
    raw = _CLOSER_RE.sub('', raw).strip() or raw
    match = _STOP_LEAD.match(raw)
    if not match:
        return None
    rest = raw[match.end():].strip()
    if _FILLER_ONLY.fullmatch(plain(rest)) or re.match(r'(?:no|nada)\b', rest, re.I):
        rest = ''
    return {'rest': rest, 'hold': not rest and bool(re.match(r'(?:ya\s+)?(?:para|det|stop|basta)|no\s+sigas', plain(match[1])))}


# «Sigue. Dale.» is how a short «sí, dale» can be heard: after a question it is asked again, never taken as a yes.
GO_ON = re.compile(r'[\s,.!¡]*(?:(?:si|ok|okey|okay|vale)[\s,.!¡]+)*(?:(?:sigue|continua|dale|adelante)[\s,.!¡]*)+')


def yes_or_no(text: Any, clause: str = '', label: str = '') -> bool | None:
    """The answer to «¿Cierro la pestaña?»: also «sí, ciérrala», «sí, ciérrame esa» or «sí, cierra la pestaña»."""
    low = plain(_clean_text(text)).replace('¡', '').strip()
    if _YES_RE.fullmatch(low) or _YES_THAT.fullmatch(_clean_text(text)):
        return True
    if _NO_RE.fullmatch(low):
        return False
    if lead := _YES_LEAD.match(low):
        rest = plain(bare_order(low[lead.end():])).strip(' ,.!')
        same = re.fullmatch(r'(\w{3,})(?:\s+(?:es[aeo]|est[aeo]|ahi|aqui|ya|pues|rapido))*', rest)
        if rest == plain(bare_order(clause)).strip(' ,.!') or same and any(
                word[:3] == same[1][:3] for word in re.findall(r'\w{3,}', plain(f'{clause} {label}'))):
            return True
    return None


def yes_and(text: Any) -> str:
    """«sí y abre Word»: the yes, and what comes after it."""
    raw = _clean_text(text).lstrip('¡ ')
    lead = _YES_LEAD.match(plain(raw))
    rest = re.match(r'(?:y|e)\s+(?:luego\s+|despu[eé]s\s+|tambi[eé]n\s+)*(?=' + _CLAUSE_VERB + r'\b)', raw[lead.end():], re.I) if lead else None
    return raw[lead.end() + rest.end():] if rest else ''


def money_word(text: Any) -> bool:
    return bool(_MONEY.search(plain(text)))


# ---------- how people ask: «¿me abres…?», «quiero que cierres…», «tumba el…» are «abre…» and «cierra…» ----------
_IRREGULAR = {
    'pon': 'poner pones pongas pusieras', 'haz': 'hacer haces hagas hicieras', 've': 'ir vas vayas fueras', 'sal': 'salir sales salgas salieras',
    'trae': 'traer traes traigas trajeras', 'cierra': 'cerrar cierras cierres cerraras', 'enciende': 'encender enciendes enciendas encendieras',
    'mueve': 'mover mueves muevas movieras', 'devuelve': 'devolver devuelves devuelvas devolvieras', 'vuelve': 'volver vuelves vuelvas volvieras',
    'reproduce': 'reproducir reproduces reproduzcas reprodujeras', 'encuentra': 'encontrar encuentras encuentres encontraras',
    'muestra': 'mostrar muestras muestres mostraras', 'envia': 'enviar envias envies enviaras', 'conecta': 'conectar conectas conectes conectaras'}


def _forms() -> dict[str, tuple[str, str]]:
    """Every form of the orders AXX knows → (imperative, kind of form)."""
    kinds, table = ('infinitive', 'present', 'wish', 'wish'), {}
    for word in ('buscar bajar minimizar maximizar restaurar silenciar pausar apagar activar desactivar desconectar bloquear reiniciar cancelar quitar recargar refrescar '
                 'actualizar copiar pegar cortar guardar cambiar entrar llevar mandar borrar eliminar crear pasar regresar adelantar marcar desmarcar seleccionar presionar '
                 'pulsar tocar dejar agrandar achicar tomar grabar anotar apuntar organizar renombrar descargar instalar lanzar iniciar ajustar aumentar imprimir abrir subir '
                 'escribir prender suspender sacar echar tirar').split():
        stem, ending = word[:-2], word[-2:]
        soft = {'c': stem[:-1] + 'qu', 'g': stem + 'u', 'z': stem[:-1] + 'c'}.get(stem[-1], stem) if ending == 'ar' else stem
        order = stem + ('a' if ending == 'ar' else 'e')
        for form, kind in zip((word, order + 's', soft + ('es' if ending == 'ar' else 'as'), stem + ('aras' if ending == 'ar' else 'ieras')), kinds):
            table[form] = (order, kind)
        table[order] = (order, 'order')
    for order, forms in _IRREGULAR.items():
        table.update({form: (order, kind) for form, kind in zip(forms.split(), kinds)})
        table[order] = (order, 'order')
    return table


_FORMS = _forms()
_NAME_CALL = r'(?:oye|mira|mano|manito|loco|loca|bro|broder|compai|vale|wey|diablo|co[nñ]o|men|dimelo|epa|vamo\s+a\s+ver|t[uú]\s+sabes?)'
# «mi hermano abre YouTube» tells about his brother; with a comma he is calling somebody.
_KIN = r'(?:(?:mi\s+)?(?:hermano|pana|amor|primo)|compadre|jefe|tigre|papi|mami|muchacho)'
_CALLS = re.compile(rf'^[\s¿¡]*(?:{_NAME_CALL}[\s,.!]+|{_KIN}\s*,\s*)+(?=\w)', re.I)
_CALLS_END = re.compile(rf'(?:(?:\s*,\s*|\s+)(?:{_NAME_CALL}|{_KIN}|por\s+fa|porfis|porfavor|un\s+moment(?:o|ico|ito)|rapidito|si\s+puedes|cuando\s+puedas|si\s+me\s+haces\s+el\s+favor|te\s+lo\s+agradezco))+(?=[\s.!?]*$)', re.I)
# Where what follows is his own text, a search or a song, its last words belong to it: «escribe hola mi amor», «busca la canción Loco».
_FREE_TEXT = re.compile(r'\b(?:busc|googl|encuentr|pon|repro|escuch|escrib|tecle|dict|mand|envi|dile|dig|anot|apunt|record|recuerd)\w*')
_FRAME = re.compile(r'(?:si(?=\s+me\s+\w+s\s)|(?:(?:yo\s+)?(?:quiero|necesito|quisiera|me\s+gustar[ií]a|te\s+pido|te\s+agradecer[ií]a|ser[ií]a\s+bueno)\s+que|(?:a\s+)?ver\s+si|(?:ser[aá]|es\s+posible)\s+que|'
                    r'si\s+(?:t[uú]\s+)?(?:me\s+)?puedes,?|cuando\s+(?:t[uú]\s+)?puedas,?|(?:me\s+)?ha(?:z|ces)(?:me)?\s+el\s+favor\s*,?\s*(?:y|de|e)?|por\s+favor,?|(?:t[uú]|usted)(?=\s+(?:me|puedes)\s))\s+)', re.I)
_CAN_YOU = re.compile(r'(?:t[uú]\s+)?((?:me|nos|l[eoa]s?)\s+)?(?:l[oa]s?\s+)?(?:puedes|podr[ií]as|pudieras)\s+(?=\w)', re.I)
# «hay que apagar…», «vamos a cerrar…», «¿quieres abrir…?» may be said to anybody: the model decides.
_WANT_TO = re.compile(r'(?:yo\s+)?(?:quiero|necesito|quisiera|me\s+gustar[ií]a)\s+(?=\w)', re.I)
_WHY = re.compile(r'[\s,]+que\s+(?:(?:yo\s+)?(?:voy|vamos)\s+a|estoy|ya|yo|no\s+l[oa]s?|no\s+quiero|eso|es[ae]|me\s+(?:duelen?|molestan?|dan?|tienen?|pone|tengo)|tengo\s+que)\s(?:(?!\s+(?:y|e)\s+' + _CLAUSE_VERB + r'\b).)*', re.I)
# «cierra las pestañas que ya vi»: there the words say which ones.
_WHICH = re.compile(r'\b(?:l[aeo]s?|el)\s+que\s|\b(?:ventanas?|pestan\w+|tabs?|programas?|paginas?|app|aplicacion(?:es)?|videos?|archivos?|carpetas?|documentos?|computadora|pc)[\s,]+que\s')
_CLITICS = re.compile(r'(?:(?:me|nos|te|se)?(?:l[eoa]s?)?)$')
_KNOWN_AFTER = re.compile(r'(?P<verb>\w+)(?:\s+(?:de|a|al|en|para|pa|pal|por|ver))*\s+(?:ah[ií]\s+)?(?:(?:el|la|los|las|mi|del|al)\s+)?(?P<name>\S.*?)(?:\s+(?:ah[ií]|aqu[ií]|ese|esa|ya|abiert[oa]|otra\s+vez|al\s+frente|alante|adelante))*')
_OPENS = frozenset('corre corras correr prende prendeme prenderme tira tirame saca sacame echa echame jala jalame monta montame quiero necesito vamonos vamos devuelveme '
                   'regresame llevame metete entra pon ponme trae traeme ponte dame habilita abreme abre'.split())
_CLOSES = frozenset('tumba tumbame mata matame quita quitame cierra cierrame cierrate apaga apagame saca'.split())
# Programs whose names are also things in a house or places in town: only words said to a computer count.
_HOUSE_THINGS = frozenset('camara reloj fotos correo terminal calculadora'.split())
_FOR_A_PC = frozenset('abre abreme prende prendeme pon ponme habilita corre cierra cierrame cierrate apaga apagame'.split())
_MUSIC = r'(?:(?:la|el|esa|ese|esta|este|una|otra)\s+)?(?:cancion|musica|tema|pista|video|disco)'
# Short everyday ways of saying one order that AXX already has. The whole sentence, never a part of it.
_SAID_AS = [(re.compile(pattern), order) for pattern, order in (
    (rf'(?:(?:dale|pon|ponme|ponle|pasa(?:me|la|le)?|brinca(?:me|la|le|te)?|salta(?:me|la|te)?|cambia(?:me|la|le)?|quita(?:me|la)?)\s+(?:a\s+)?)?(?:next|skip|la\s+que\s+sigue|(?:la|el)?\s*(?:proxim[ao]|siguiente)(?:\s+(?:cancion|tema|pista))?)', 'siguiente canción'),
    (rf'(?:brinca|salta|pasa|cambiame|pasame|brincame|saltame)(?:te)?\s+(?:de\s+)?{_MUSIC}|cambia\s+(?:de\s+)?(?:la\s+|esa\s+|esta\s+)?cancion|(?:pasa|brinca|salta)l[ao](?:\s+que\s+(?:es[ae]\s+)?(?:no(?:\s+(?:me\s+)?(?:gusta|sirve|es))?|ya\s+la\s+(?:oi|escuche)))?', 'siguiente canción'),
    (rf'(?:devuelve|devuelveme|regresa|regresame|vuelve\s+a|pon|ponme|dale\s+a)\s+(?:{_MUSIC}(?:\s+(?:anterior|de\s+antes|pasada))|(?:la|el)\s+(?:anterior|de\s+antes))|devuelve(?:me)?\s+{_MUSIC}', 'canción anterior'),
    (rf'(?:para(?:me)?|pausa(?:me)?|deten(?:me)?|frena)\s+(?:{_MUSIC}|spotify)(?:\s+(?:ahi|un\s+moment\w+|un\s+chin))*|(?:dale|ponle|pon)\s+(?:a\s+)?pausa(?:\s+(?:a\s+)?(?:{_MUSIC}|eso|ahi))?', 'pausa la música'),
    (rf'(?:quita(?:le)?\s+la\s+pausa|(?:dale|ponle)\s+play(?:\s+(?:a\s+)?(?:{_MUSIC}|eso|ahi))?|(?:sigue|continua|reanuda|resume)\s+(?:con\s+)?{_MUSIC})', 'reanuda la música'),
    (r'sube(?:me|le|lo)\s+(?:un\s+(?:chin(?:chin|ito)?|poc(?:o|ito))|poc(?:o|ito))(?:\s+a\s+(?:eso|la\s+musica|esa\s+vaina))?|sube(?:me|le)\s+(?:un\s+(?:chin|poco|poquito)\s+)?(?:el|al)\s+volumen(?:\s+un\s+(?:chin|poco|poquito))', 'sube un poco el volumen'),
    (r'baja(?:me|le|lo)\s+(?:un\s+(?:chin(?:chin|ito)?|poc(?:o|ito))|poc(?:o|ito))(?:\s+a\s+(?:eso|la\s+musica|esa\s+vaina))?|baja(?:me|le)\s+(?:un\s+(?:chin|poco|poquito)\s+)?(?:el|al)\s+volumen(?:\s+un\s+(?:chin|poco|poquito))', 'baja un poco el volumen'),
    (rf'sube(?:me|le|lo)?(?:\s+mas)?(?:\s+a)?\s+(?:(?:el|al)\s+)?(?:volumen|sonido|audio|bocina)(?:\s+mas)?(?:\s+duro)?|subele(?:\s+mas)?(?:\s+a\s+(?:eso|la\s+musica|esa\s+vaina))?|(?:pon(?:me|lo|la)?|ponme\s+eso)(?:\s+eso)?\s+mas\s+(?:duro|alto|fuerte)|no\s+(?:se\s+)?oig?[eo]\s+(?:nada|bien)(?:\s+(?:sube(?:le|lo)|ponlo\s+mas\s+alto))?|mas\s+(?:duro|volumen)', 'sube el volumen'),
    (rf'baja(?:me|le|lo)?(?:\s+mas)?(?:\s+a)?\s+(?:(?:el|al)\s+)?(?:volumen|sonido|audio|bocina)(?:\s+mas)?|bajale(?:\s+mas)?(?:\s+(?:a\s+(?:eso|la\s+musica|esa\s+vaina)|dos|la\s+bulla))?|baja(?:me|le)?\s+(?:la\s+bulla|esa\s+(?:bulla|musica))|pon(?:me|lo|la)?(?:\s+eso)?\s+mas\s+(?:bajo|bajito|suave)|eso\s+esta\s+(?:muy|demasiado)\s+(?:alto|duro)(?:\s+baja(?:lo|le))?', 'baja el volumen'),
    (r'(?:pon(?:me|lo|la|le)?|deja(?:me|lo|la)?|sube(?:me|le|lo)?|baja(?:me|le|lo)?)\s+(?:el\s+)?(volumen|brillo|sonido)\s+(?:al?|en|hasta)\s+(?!un\b)(?:el\s+)?(\w+(?:\s+y\s+\w+)?)(?:\s+(?:por\s*ciento|%))?', r'pon el \1 al \2'),
    (r'(?:sube(?:le|lo)|pon(?:lo|la)|sube\s+el\s+volumen)\s+(?:al\s+maximo|a\s+todo(?:\s+lo\s+que\s+da)?|al\s+tope|al\s+full)', 'pon el volumen al 100'),
    (r'(?:pon(?:lo|la|me|le)?|deja(?:lo|la)?)\s+en\s+(?:mudo|mute|silencio)|quita(?:le|me)?\s+el\s+(?:volumen|audio|sonido)|(?:dale|ponle)\s+mute|calla\s+eso|silencia\s+eso', 'quita el sonido'),
    (r'(?:dale|hazle|haz|pega(?:le)?)\s+(?:un\s+)?(?:refresh|refrescar|f5)|(?:refresca|recarga|actualiza)(?:me|la|lo)?(?:\s+(?:la\s+|esa\s+|esta\s+)?(?:pagina|pestana|web|vaina)?(?:\s+(?:esa|esta))?)?(?:\s+otra\s+vez)?', 'actualiza la página'),
    (r'(?:echa(?:la|lo|te)?|vuelve(?:te)?|regresa(?:te)?|devuelvete|dale|tira)\s+(?:para\s+|pa\s*|hacia\s+)?a?tras|(?:regresa(?:te)?|vuelve(?:te)?|devuelvete)\s+a\s+la\s+(?:pagina\s+)?(?:de\s+antes|anterior)(?:\s+pagina)?', 'vuelve atrás'),
    (r'(?:devuelveme|recupera(?:me)?|abre(?:me)?(?:\s+otra\s+vez)?|reabre)\s+la\s+pestana\s+(?:que\s+(?:se\s+me\s+|se\s+|me\s+)?cerr\w+.*|cerrada|de\s+ahorita)|se\s+me\s+cerro\s+la\s+pestana.*', 'reabre la pestaña'),
    (r'(?:dale|pega(?:le)?|tira(?:le)?|mete(?:le)?|pon(?:le)?)\s+(?:un\s+|al\s+|a\s+)?enter(?:\s+ahi)?', 'pulsa enter'),
    (r'(?:dale|pon(?:le)?|mete(?:le)?)\s+(?:un\s+)?espacio', 'pulsa espacio'),
    (r'(?:pega|pegalo|pegamelo|pegame\s+eso)\s+(?:aqui|ahi)(?:\s+mismo)?', 'pega eso'),
    (r'(?:copiame|copia)\s+(?:eso|esto)\s+(?:ahi|aqui)', 'copia eso'),
    (r'(?:sigue|quedate|continua)\s+bajando(?:\s+ahi)?|(?:mas|dale|echale|tira(?:le)?|desliza)\s+(?:para\s+|pa\s*)?abajo|baja(?:me)?\s+(?:ahi|despacito|un\s+chin\s+(?:la\s+pagina|ahi))|baja(?:me)?\s+(?:un\s+(?:chin|poco|poquito)\s+)?(?:la\s+)?pagina(?:\s+un\s+(?:chin|poco|poquito))?', 'baja la página'),
    (r'(?:sigue|quedate|continua)\s+subiendo(?:\s+ahi)?|(?:mas|dale|echale|desliza)\s+(?:para\s+|pa\s*)?arriba|sube(?:me)?\s+(?:un\s+(?:chin|poco|poquito)\s+)?(?:la\s+)?pagina(?:\s+un\s+(?:chin|poco|poquito))?', 'sube la página'),
    (r'no\s+la\s+apagues|cancela\s+(?:el\s+apagado|lo\s+de\s+apagar).*', 'cancela el apagado'),
    (r'(?:prende|activa|enciende|conecta)(?:me)?\s+el\s+(?:guay\s*fay|guifi|wai\s*fai|wi\s*fi)(?:\s+ahi)?', 'activa el wifi'),
    (r'(?:apaga|desactiva|quita|desconecta)(?:me)?\s+el\s+(?:guay\s*fay|guifi|wai\s*fai|wi\s*fi)(?:\s+(?:ese|ahi))?', 'desactiva el wifi'),
    (r'(?:apaga|desactiva|quita|desconecta)(?:me)?\s+el\s+(?:blutu|blutut|bluetooth|blue\s*tooth)(?:\s+(?:ese|ahi))?', 'desactiva el bluetooth'),
)]


def _known_program(name: str) -> bool:
    from backend.actions.desktop import known_names
    from backend.actions.windows_apps import listed
    return bool(name) and (name in APP_ALIASES or name in known_names() or listed(name, plain, exact=True))


def as_order(text: str) -> str:
    """The plain order inside a natural request, or the same text. Questions about how, what or why, stories and dictation stay as they are."""
    from backend.actions.desktop import SOUNDS_LIKE_MUSIC
    raw = text.strip()
    said = _CALLS.sub('', raw)
    if not _FREE_TEXT.search(plain(said)):
        said = _CALLS_END.sub('', said)
    said = said.strip(' ¿¡')
    asked = '?' in raw or '¿' in raw
    body, want = said, False
    for _ in range(3):
        if frame := _FRAME.match(body):
            body, want = body[frame.end():], True
        else:
            break
    him = to = ''
    if can := _CAN_YOU.match(body):
        body, to, him = body[can.end():], 'infinitive', plain(can[1] or '').strip()
    elif wish := _WANT_TO.match(body):
        body, to = body[wish.end():], 'infinitive'
    elif lead := re.match(r'(me|nos|l[eoa]s?)\s+(?=\w)', body, re.I):
        him, body = plain(lead[1]), body[lead.end():]
    first = re.match(r'[^\W\d_]+', body)
    if not first or re.match(r'(?:escribe|teclea|dicta)', plain(first[0])):
        return said if first and said != raw.strip(' ¿¡') and not asked else raw
    word = plain(first[0]); known = _FORMS.get(word); tail = ''
    if not known and (tail := _CLITICS.search(word)[0]) and word != tail:
        known = _FORMS.get(word[:-len(tail)])
    order = None
    if known:
        verb, kind = known
        # «abres» alone can be about him; it is a request with «me», with question marks or after «quiero que».
        # «¿me buscas mañana?», «me buscas en la escuela»: himself, not something to look for. «necesito buscar…» may be at home.
        if verb == 'busca' and (to and not can or him and re.match(r'\s*(?:manana|hoy|luego|temprano|ahorita|en|al?|donde|cuando|despues|el\s+(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo))\b', plain(body[first.end():]))):
            return raw
        if (kind == 'order' and not him and not asked or kind == 'infinitive' and to and not (verb == 've' and not can) or kind == 'wish' and want or kind == 'present' and (him or want)) and not (to and kind != 'infinitive'):
            who = tail or (him if him in ('le', 'les', 'lo', 'la', 'los', 'las') else '')
            who = who if who not in ('me', 'nos', 'te', 'se') or kind == 'order' else 'me' if verb == 'pon' else ''
            who = who or ('me' if him == 'me' and verb == 'pon' else '')
            order = (first[0] if kind == 'order' and not him else verb + who) + body[first.end():]
    elif to and not can and word in ('escuchar', 'oir') and SOUNDS_LIKE_MUSIC.match(plain(body[first.end():]).strip()):
        order = 'ponme ' + re.sub(r'^\s*a\s+', '', body[first.end():])
    whole = (order or body if order or want or to or not asked else said).strip().rstrip('?').strip()
    low = re.sub(r'\s+', ' ', re.sub(r'[,.;:!?¡¿]+', ' ', plain(whole))).strip()
    if asked and order is None and not want:
        return raw
    for pattern, meant in _SAID_AS:
        if match := pattern.fullmatch(low):
            return match.expand(meant)
    if (named := _KNOWN_AFTER.fullmatch(low)) and not (plain(raw).strip(' .!') == low in (f"abre {named['name']}", f"cierra {named['name']}")) and _known_program(named['name']) and not (named['verb'] in ('pon', 'ponme') and 'spotify' in named['name']) \
            and not (named['name'] in _HOUSE_THINGS and named['verb'] not in _FOR_A_PC):
        verb = named['verb']
        if verb in _CLOSES and not (verb == 'saca' and ' de ' not in low):
            return 'cierra ' + named['name']
        if verb == 'sacame':
            return ('cierra ' if re.match(r'sacame\s+del?\b', low) else 'abre ') + named['name']
        if verb in _OPENS and not re.search(r'\b(?:al\s+frente|alante|adelante)$', low):
            return 'abre ' + named['name']
        if verb in _OPENS:
            return f"pon {named['name']} al frente"
    if order is None and not want:
        return said if said != raw.strip(' ¿¡') and not asked else raw
    if order is None:
        return raw
    return whole


def bare_order(text: Any) -> str:
    """The order without «oye AXX», «mira,», «por favor» or the recognizer's full stop; dictated words are left alone."""
    raw = _clean_text(text)
    opened = as_order(_OPENER_RE.sub('', raw).strip() or raw)
    if re.match(r'(?:escribe|escr[ií]beme|teclea|dicta)\b', opened, re.I):
        return opened[:-1] if opened.endswith('.') and opened.count('.') == 1 else opened
    if _DICTATES.search(opened):
        return opened
    if _SEARCHES.match(opened):
        # «busca Gracias a la vida», «busca cómo se dice por favor»: those words are what he is looking for.
        closed = opened if re.search(r'\b(?:decir|dice|palabra|significa)\b', opened, re.I) else re.sub(r'(?:[\s,.]+(?:por\s+favor|porfa|ahora(?:\s+mismo)?))+[\s.!]*$', '', opened, flags=re.I)
        return re.sub(r'(?<=\w)[.!\s]+$', '', closed) or raw
    closed = re.sub(r'(?<=\w)[.!\s]+$', '', _CLOSER_RE.sub('', opened)) or raw
    # «cierra Word que ya no lo uso»: the reason is not part of the name.
    return _WHY.sub('', closed) if not _WHICH.search(plain(closed)) and re.match(r'(?:abre|cierra|sube|baja|minimiza|maximiza|quita|apaga|prende|ponme)', plain(closed)) else closed


# What the local recognizer writes for «abre la…» and «cierra la…» through a laptop microphone; only as a whole step naming a program.
_HEARD_APP = r'(?:excel|word|chrome|spotify|calculadora|notepad|(?:bloc|blog|vlog|block)\s+de\s+notas|configuraci[oó]n)'
_HEARD_END = r'(?:[\s,]+(?:por\s+favor|porfa|gracias|ahora(?:\s+mismo)?|ya))*'
_HEARD_AS = {'abre': r'a\s+ver|haber|habr[eé]|[aá]vila', 'cierra': r'se\s+da|sierra|cerra'}
_HEARD = [(re.compile(
    r'(^(?:(?:a\s+ver(?=,)|axx|oye|hey|hola|ok|okay|okey|bueno|pues|dale|mira|entonces|por\s+favor|porfa)[\s,.]+)*|[,.;]\s*|\s[ye]\s+)(?:' + heard + r')\s+(?:la|el)\s+'
    r'(?=' + _HEARD_APP + _HEARD_END + r'[\s.!]*'
    r'(?:$|[,;]?\s*(?:[ye]\s+)?(?:' + _CLAUSE_VERB + r'|' + '|'.join(_HEARD_AS.values()) + r')\s' + (r'|\s[ye]\s+(?:la|el)\s+' + _HEARD_APP + _HEARD_END + r'[\s.!]*$' if verb == 'abre' else '') + r'))',
    re.I), rf'\1{verb} ') for verb, heard in _HEARD_AS.items()]


_LEAD = r'^((?:(?:ok|okay|okey|ah|hey|a\s+ver|axx|oye|mira|pues|bueno|ahora|por\s+favor|porfa)[\s,.]+|[\s¿¡]+)*)'
_ASKS_FOR = r'(?=(?:que\s+)?(?:abr|[aá]bre|cierr|ci[eé]rra|cerrar|pon|busc|b[uú]sca|entr|minimi|maximi|sub|baj|reprodu|escrib)\w*\b)'
# Longer ways of asking for the same thing, heard from the owner's own voice.
_LONG_ASKS = [(re.compile(pattern, re.I), short) for pattern, short in (
    (_LEAD + r'(?:(?:quiero|necesito|me\s+gustar[ií]a)\s+que\s+)?(?:intent(?:a|es)|trat(?:a|es)\s+de)\s+' + _ASKS_FOR, r'\1'),
    (_LEAD + r'(?:necesito|quiero)\s+r[aá]pido\s+(?:que\s+)?' + _ASKS_FOR, r'\1necesito que '),
    (_LEAD + r'me\s+gustar[ií]a\s+que\s+' + _ASKS_FOR, r'\1quiero que '),
    (_LEAD + r'((?:(?:puedes|podr[ií]as)\s+)?)(abrir|cerrar)me\s+(?=\w)', r'\1\2\3 '),
    (r'\b(abre|[aá]breme|cierra|ci[eé]rrame|abrir|cerrar)\s+tambi[eé]n\s+', r'\1 '),
    (r'\b((?:abre|[aá]breme|cierra|ci[eé]rrame|abrir|cerrar)\s+(?:la\s+)?ventana\s+de\s+\w+(?:\s\w+)?)\s+que\s+(?:yo\s+)?tengo(?:\s+(?:abiert[oa]|ah[ií]|aqu[ií]))?(?=[\s?.!]*$)', r'\1'),
    (_LEAD + r'(?:(?:puedes|podr[ií]as)\s+)?(?:(?:pon(?:me|er)?|pongas)\s+a\s+sonar|(?:dale|ponle|darle)\s+play\s+a)\s+(?:mi\s+)?spotify\b', r'\1pon Spotify'),
)]


def split_clauses(text: Any) -> list[str]:
    raw = _clean_text(text)
    opened = _OPENER_RE.sub('', raw)
    dictated = _DICTATES.search(opened)
    at = len(raw) - len(opened) + dictated.end() if dictated else len(raw)
    order, his_words = raw[:at], raw[at:]
    for heard, verb in (*_LONG_ASKS, *_HEARD):
        order = heard.sub(verb, order)
    raw = bare_order(order + his_words)
    if not raw:
        return []
    if side := _SIDE_BY_SIDE.fullmatch(raw):
        return [f'pon {side[1]} a la izquierda', f'pon {side[2]} a la derecha']
    if there := _OPEN_THERE.fullmatch(raw):
        return [there[1] + there[2], f'pon {there[2]} en la otra pantalla']
    parts = [part.strip(' ,') for part in COMPOSITE_SPLIT_RE.split(raw) if part.strip(' ,')]
    if len(parts) > 1 and _FILLER_ONLY.fullmatch(plain(parts[0])):
        # «Okay, por esto, abre Spotify»: the opening words are not an order of their own.
        parts = parts[1:]
    for index, part in enumerate(parts):
        if re.match(r'^(?:escribe|escr[ií]beme|teclea|dicta)\b', part, re.I):
            # What the owner dictates is his text, even when it sounds like more orders.
            return _join_site(parts[:index]) + [raw[raw.index(part):]]
        if _SEARCHES.match(part):
            # «busca cómo abrir y cerrar un PDF»: what he is looking for may contain verbs.
            while index + 1 < len(parts) and (_INFINITIVE.match(parts[index + 1])
                                              or re.search(r'\bse\s+\w+$', part, re.I) and _ON_AND_OFF.match(parts[index + 1])):
                start, last = raw.index(part), parts.pop(index + 1)
                part = parts[index] = raw[start:raw.index(last, start + len(part)) + len(last)]
    parts = [piece for part in parts for piece in (_RUN_ON_RE.split(part) if re.match(r'(?:abre|[aá]breme|cierra|ci[eé]rrame|entra)\b', part, re.I) else [part])]
    # «abre Spotify, no, abre Chrome»: he took the first one back.
    parts = [part for index, part in enumerate(parts) if index + 1 == len(parts) or not _TOOK_BACK.search(part)]
    steps = [step for part in parts for step in _named_list(part)] or [raw]
    return _join_site([bare_order(step) for step in steps])


def _join_site(steps: list[str]) -> list[str]:
    from backend.actions.desktop import NOT_MUSIC, SITES
    for index in range(len(steps) - 1, 0, -1):
        # «abre YouTube y busca gatitos» is one search inside YouTube, not YouTube plus a Google search.
        site, wanted = _OPENS_SITE.fullmatch(plain(steps[index - 1]).strip(' .!')), steps[index]
        verb = site and re.match(r'(b[uú]sca(?:me|r)?|pon|ponme|reproduce)\s+(?!lo\s+que\b|l[oa]s?[.!\s]*$)(\S.*)', wanted, re.I)
        place = re.search(r'\ben\s+(?:(?:el|la|mi)\s+)?(\w+(?:\s\w+)?)[.!\s]*$', plain(wanted))
        if (opened := re.fullmatch(r'(?:abre|abreme|abrir)\s+(.+)', plain(steps[index - 1]).strip(' .!'))) and re.fullmatch(r'(?:pon|ponme|trae)l[oa]\s+(?:al|pal|en\s+el)\s+frente', plain(wanted).strip(' .!')):
            steps[index] = f'pon {opened[1]} al frente'
        elsewhere = place and place[1] in {*SITES, 'internet', 'chrome', 'navegador', 'pagina', 'pc', 'computadora'}
        if verb and not elsewhere and plain(verb[1]).startswith('busca') and site[1] not in ('youtube', 'spotify') and not _WEB_SEARCH.fullmatch(site[1]):
            # What he looks for inside WhatsApp, Drive or a folder is never sent to Google: the chat works it out.
            steps[index] = wanted.rstrip(' .!') + ' dentro de ' + site[1]
        elif verb and not elsewhere and site[1] in ('youtube', 'google', 'spotify') and (plain(verb[1]).startswith('busca') or site[1] in ('youtube', 'spotify') and not NOT_MUSIC.match(plain(verb[2]))):
            steps[index] = wanted.rstrip(' .!') + ' en ' + site[1]
            if site[1] in ('youtube', 'google'):
                del steps[index - 1]
    return steps


def _named_list(part: str) -> list[str]:
    """«abre Word, Excel y YouTube» is three orders, but only when every name is a known program or site."""
    match = re.fullmatch(r'(.*?\b(?:abre|abrir|[aá]breme|cierra|cerrar|ci[eé]rrame|minimiza|maximiza|restaura))\s+(.+?)[.!\s]*', part, re.I)
    names = [name for name in re.split(r'\s*,\s*(?:y\s+)?|\s+[ye]\s+', match[2]) if name] if match else []
    if not 2 <= len(names) <= 6:
        return [part]
    from backend.actions.desktop import known_names
    from backend.actions.windows_apps import listed
    known = known_names() | set(APP_ALIASES)
    # «word excel y powerpoint»: the recognizer often drops the comma.
    names = [piece for name in names for piece in ([name] if plain(name) in known or not all(word in known for word in plain(name).split()) else name.split())]
    clean = [re.sub(r'^(?:el|la|los|las|mi)\s+', '', plain(name)).strip() for name in names]
    return [f'{match[1]} {name}' for name in names] if all(name in known or listed(name, plain) for name in clean) else [part]


def _canonical_target(raw: str) -> str:
    key = plain(raw).strip(' .!?')
    key = re.sub(r'^(?:la|el|las|los|mi|la\s+aplicacion|el\s+programa)\s+', '', key).strip()
    key = re.sub(r'^a\s+', '', key).strip()
    return APP_ALIASES.get(key, key)


_POLITE_PREFIX = (
    r'(?:(?:ok(?:ay)?|okey|oye|hey|hola|mira|escucha|a\s+ver|por\s+favor|por\s+esto|por\s+eso|'
    r'entonces|ahora|disculpa|perdona)[\s,]+)*'
    r'(?:(?:me\s+)?(?:puedes|podr[ií]as)|ser[ií]as\s+tan\s+amable\s+de|quiero\s+que|necesito\s+que|'
    r'ayudame\s+a|hazme\s+el\s+favor\s+de)[\s,]+'
)
_ACTION_VERB = (
    r'(?:abre|abrir|abrirme|abreme|lanza|lanzar|inicia|iniciar|arranca|cierra|cerrar|cerrarme|encierra|'
    r'baja|bajar|sube|subir|pon|poner|cambia|cambiar|busca|buscar|dime|responde|explica|haz|hacer|muestra|'
    r'entrar|ir|minimizar|maximizar|restaurar|mover|pasar|escribir|copiar|pegar|guardar|recargar|silenciar|'
    r'pausar|reproducir|quitar|presionar|volver|cierres|abras|busques|pongas|subas|bajes|entres|vayas|minimices|'
    r'ensenia|reproduce|pausa|continua|sigue|detente|'
    r'(?:apaga|activa|desactiva|conecta|desconecta|bloquea|reinicia|cancela|prende|enciende|suspende)r?|encender|silencia|quita)'
)
_POLITE_COMMAND_RE = re.compile(r'^[\s¡¿]*' + _POLITE_PREFIX + _ACTION_VERB + r'\b', re.I)
_CORRECTION_COMMAND_RE = re.compile(
    r'^[\s¡¿]*(?:no\s*,?\s*)?mejor\s+(?:abre|abrir|cierra|cerrar|encierra|pon|poner|sube|baja|'
    r'cambia|cambiar|busca|buscar|haz|hacer|muestra|reproduce)\b', re.I)


# What somebody else is asked to do: a closed list, so «dile a Forge que ya terminé» or «que Atlas cree eso» never starts paid work.
_ASKED_OF = (r'(?:(?:me|nos|l[aeo]s?)\s+)?(?:revise|prepare|busque|haga|investigue|escriba|organice|ordene|analice|resuma|compare|redacte|corrija|arregle|'
             r'traduzca|calcule|verifique|compruebe|termine|empiece|planifique|dise[nñ]e|arme|junte|recopile|lea|encuentre|aver[ií]g[uü]e|programe|pruebe|mejore|actualice|estudie)\b.*')
_WISH_FOR_ACT = re.compile(r'(?:(?:quiero|necesito|quisiera)\s+)?que\s+(?P<wished>\w{2,40})\s+(?P<wish>' + _ASKED_OF + ')', re.I | re.S)
_ACT_ORDER = re.compile(r'cr[eé]a(?:me)?\s+una\s+(?:nueva\s+)?misi[oó]n\s+para\s+(?P<goal>.+)|(?:di(?:le|la|lla)|p[ií]de(?:le|la)|m[aá]nda(?:le|la)|enc[aá]rga(?:le|la)|p[oó]n(?:le|la)|ordena(?:le)?|m[aá]nda)\s+(?:a\s+)?(?P<told>[^,.]{2,40}?)\s+que\s+(?P<asked>' + _ASKED_OF +
                        r')|pon\s+a\s+(?P<put>[^,.]{2,40}?)\s+a\s+(?P<doing>\w+[aei]r(?:l[aeo]s?|me|nos)?\b.*)|' + _WISH_FOR_ACT.pattern +
                        r'|(?P<called>\w{3,20}),\s+(?P<calls>(?:h[aá]z|prep[aá]ra|busca|b[uú]sca|investiga|escribe|escr[ií]be|organiza|analiza|resume|res[uú]me|compara|redacta|corrige|arregla|calcula|revisa|dise[nñ]a|planifica)(?:me|nos)?\s.+)', re.I | re.S)


def name_sound(name: Any) -> str:
    """How a name sounds in Spanish: the recognizer writes «forje» for Forge and «jenesis» for Genesis."""
    heard = re.sub(r'g(?=[ei])', 'j', plain(name).replace('qu', 'k').replace('h', ''))
    heard = re.sub(r'c(?=[ei])|z', 's', heard).replace('c', 'k').replace('v', 'b').replace('ll', 'y')
    return re.sub(r'[^a-z0-9ñ]|(.)(?=\1)', '', heard)


def act_order(text: Any) -> tuple[str, str] | None:
    """(Act, work) of a whole sentence that clearly gives work to an Act; the Act is '' in «crea una misión para…»."""
    raw = bare_order(text)
    match = _ACT_ORDER.fullmatch(raw)
    if not match or takes_back(raw) or not classify_speech(raw)['executable']:
        return None
    # «…y abre Chrome» is another order for AXX, not part of that work.
    if any(not re.match(r'\w+[aei]r(?:l[aeo]s?|me|nos)?\b', clause) for clause in split_clauses(match['calls'] or raw)[1:]):
        return None
    said = {key: value for key, value in match.groupdict().items() if value}
    work = next(said[key] for key in ('goal', 'asked', 'doing', 'wish', 'calls') if key in said).strip()
    return (next((said[key] for key in ('told', 'put', 'wished', 'called') if key in said), ''), work) if len(work.split()) > 1 else None


def classify_speech(text: Any) -> dict[str, Any]:
    raw = bare_order(text)
    low = plain(raw)
    if not raw or BACKCHANNEL_RE.fullmatch(low):
        return {'executable': False, 'reason': 'backchannel', 'question': False, 'negated': False,
                'quoted': False, 'conditional': False, 'reported': False}
    reason = None
    polite_command = bool(_POLITE_COMMAND_RE.match(raw)) and '?' not in raw and '¿' not in raw and not low.rstrip(' .').endswith(' o no')
    correction_command = bool(_CORRECTION_COMMAND_RE.match(raw)) and '?' not in raw and '¿' not in raw
    if QUOTED_FULL_RE.match(raw) or REPORTED_RE.search(raw):
        reason = 'quoted_or_reported'
    elif correction_command:
        reason = None
    elif '?' not in raw and '¿' not in raw and _WISH_FOR_ACT.fullmatch(raw):
        reason = None  # «que Forge prepare la presentación» is a wish; «qué …» carries its accent
    elif polite_command:
        # "Puedes abrir Spotify" sin signos de interrogación es una orden cortés,
        # no una pregunta; si lleva '?'/'¿' sigue bloqueada como pregunta.
        reason = None
    elif QUESTION_RE.search(raw) or '?' in raw or '¿' in raw or low.rstrip(' .').endswith(' o no'):
        reason = 'question'
    elif CONDITIONAL_RE.search(raw):
        reason = 'conditional'
    elif NEGATION_RE.search(raw):
        # A resolved write command owns everything after its explicit dictation carrier.
        # A negation inside that payload is literal text, while a bare negative instruction
        # still remains blocked before any resolver or model can execute it.
        written = _spoken_order(raw, plain(raw))
        if not isinstance(written, dict) or written.get('action') not in ('type_text', 'type_into'):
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


_TAKES_BACK = re.compile(r'\b(?:no|espera(?:te)?|mejor|cancela(?:lo)?|olvidalo|olvida|perdon|pero|si|cuando|dejalo|nada|digo)\b')


_MIND = re.compile(r'\w+\s+\w.*(?:[,.;…]\s*|\s)(?:(?:ay\s+)?no,?\s+(?:no|mejor|perdon|espera\w*|mentira|digo)|mentira,?|perdon,?|digo,?|(?:no,?\s+)?esperate,?|mejor(?=\s+(?:pon|abre|busca|cierra)))\s+\w|\w[,.;]\s*no\s*[,.;]\s*\w', re.S)


def changes_his_mind(text: Any) -> bool:
    """«abre Excel, digo, Word»: a rule would do the first thing; the model keeps the last."""
    raw = plain(text)
    return not _DICTATES.search(raw) and bool(_MIND.search(raw))


def takes_back(text: Any) -> bool:
    return bool(_TAKES_BACK.search(plain(text)))


def model_may_press(keys: list[str]) -> bool:
    """Gemini may move around; writing, sending, pasting, saving or deleting stay with the owner."""
    arrows = {'Left': 'ArrowLeft', 'Right': 'ArrowRight', 'Up': 'ArrowUp', 'Down': 'ArrowDown'}
    wanted = [arrows.get(key, key) for key in keys]
    return wanted == ['Alt', 'ArrowLeft'] or any(safe and wanted == allowed for _, allowed, safe, _ in _KEY_ORDERS)


_PAGES = {'primera': '1', 'uno': '1', 'segunda': '2', 'dos': '2', 'tercera': '3', 'tres': '3', 'cuarta': '4', 'cuatro': '4',
          'quinta': '5', 'cinco': '5', 'sexta': '6', 'seis': '6', 'septima': '7', 'siete': '7', 'octava': '8', 'ocho': '8', 'ultima': '9'}
_WISHES = {'abras': 'abre', 'cierres': 'cierra', 'busques': 'busca', 'pongas': 'pon', 'subas': 'sube', 'bajes': 'baja', 'entres': 'entra',
           'vayas': 've', 'minimices': 'minimiza', 'maximices': 'maximiza', 'muevas': 'mueve', 'cambies': 'cambia', 'silencies': 'silencia',
           'pauses': 'pausa', 'apagues': 'apaga', 'prendas': 'prende', 'enciendas': 'enciende', 'actives': 'activa', 'desactives': 'desactiva',
           'conectes': 'conecta', 'desconectes': 'desconecta', 'bloquees': 'bloquea', 'reinicies': 'reinicia', 'suspendas': 'suspende', 'canceles': 'cancela', 'quites': 'quita',
           'reproduzcas': 'reproduce', 'recargues': 'recarga', 'copies': 'copia', 'pegues': 'pega', 'guardes': 'guarda'}
_TAB = r'(?:pestan(?:a|ita)|tab)'
_THE = r'(?:(?:la|esta|esa|el|mi)\s+)?'
_PRESS = r'(?:(?:presiona|pulsa|aprieta|oprime|dale(?:\s+a)?|toca|teclea)\s+(?:(?:la\s+)?tecla\s+(?:de\s+)?)?(?:el\s+|la\s+|a\s+)?)'
# «dale a entrar» and «toca borrar» name a button on the screen; only a real press names the key.
_PRESS_KEY = r'(?:(?:presiona|pulsa|aprieta|oprime)\s+(?:(?:la\s+)?tecla\s+(?:de\s+)?)?(?:el\s+|la\s+)?|(?:dale\s+a|toca)\s+la\s+tecla\s+(?:de\s+)?)'
# Closed list of spoken keys: (sentence, keys, safe for a model to ask for, what LIVE says).
_KEY_ORDERS = tuple((re.compile(pattern), keys, safe, speech) for pattern, keys, safe, speech in (
    (r'(?:abre(?:me)?|pon(?:me)?|dame)\s+(?:una\s+)?(?:nueva\s+)?(?:ventana|pestana)\s+(?:nueva\s+)?(?:de\s+|en\s+)?(?:incognito|privada)', ['Control', 'Shift', 'N'], True, 'Abro una ventana de incógnito.'),
    (r'(?:acerca|agranda|amplia|aumenta)(?:me)?\s+(?:la\s+)?(?:pagina|letra|letras)|(?:hazme|haz|pon|ponme)\s+la\s+letra\s+mas\s+grande|(?:haz|dale|mete)\s+zoom', ['Control', 'Plus'], True, 'La acerco.'),
    (r'(?:aleja|achica|reduce)(?:me)?\s+(?:la\s+)?(?:pagina|letra|letras)|(?:hazme|haz|pon|ponme)\s+la\s+letra\s+mas\s+(?:chiquita|pequena)|quita(?:le)?\s+(?:el\s+)?zoom', ['Control', 'Minus'], True, 'La alejo.'),
    (rf'(?:abre(?:me)?|abrir|crea|haz|pon(?:me)?|dame)\s+(?:una?\s+|otra\s+)?(?:nueva\s+)?{_TAB}(?:\s+nueva)?(?:\s+mas)?|(?:nueva\s+{_TAB}|{_TAB}\s+nueva)', ['Control', 'T'], True, 'Abro una pestaña.'),
    (rf'(?:abre|reabre|recupera|restaura|vuelve\s+a\s+abrir|abre\s+de\s+nuevo)\s+{_THE}(?:ultima\s+)?{_TAB}(?:\s+(?:cerrada|que\s+cerre|que\s+se\s+cerro))?', ['Control', 'Shift', 'T'], True, 'Recupero la pestaña.'),
    (rf'(?:cierra(?:me)?|cerrar|quita(?:me)?)\s+{_THE}{_TAB}(?:\s+(?:actual|activa|de\s+ahora|abierta))?', ['Control', 'W'], True, 'Cierro la pestaña.'),
    (rf'(?:(?:cambia|pasa|ve|vete|salta|abre)\s+(?:a\s+|de\s+)?)?{_THE}(?:(?:siguiente|proxima|otra)\s+{_TAB}|{_TAB}\s+(?:siguiente|de\s+al\s+lado|de\s+la\s+derecha))|cambia\s+de\s+{_TAB}', ['Control', 'Tab'], True, 'Cambio de pestaña.'),
    (rf'(?:(?:cambia|pasa|ve|vete|vuelve|regresa)\s+(?:a\s+)?)?{_THE}(?:anterior\s+{_TAB}|{_TAB}\s+(?:anterior|de\s+antes|de\s+la\s+izquierda))', ['Control', 'Shift', 'Tab'], True, 'Vuelvo a la pestaña anterior.'),
    (r'(?:recarga|refresca|actualiza|recargame|refrescame)(?:\s+(?:(?:la|esta|esa)\s+)?(?:pagina|pestana|web|pantalla)|\s+(?:esto|eso))?', ['F5'], True, 'Recargo.'),
    (r'(?:(?:ve|ir|vete|avanza|dale)\s+(?:hacia\s+|para\s+|pa\s+)?|(?:hacia|para|pa)\s+)(?:adelante|alante)|(?:(?:ve|vete|pasa|cambia|abre|dale)\s+(?:a\s+)?(?:la\s+)?)?(?:pagina\s+siguiente|(?:siguiente|proxima)\s+pagina)', ['Alt', 'ArrowRight'], True, 'Voy adelante.'),
    (r'(?:abre|pasa|dale)\s+(?:a\s+)?(?:la\s+)?(?:pagina\s+anterior|anterior\s+pagina)', ['Alt', 'ArrowLeft'], True, 'Voy atrás.'),
    (r'(?:ve|vete|baja|bajame|llevame|dale)\s+(?:hasta\s+)?(?:al?\s+|el\s+)*(?:final|fondo|ultimo)(?:\s+(?:de\s+)?(?:la\s+)?(?:pagina|documento))?|baja\s+(?:hasta\s+)?abajo(?:\s+del\s+todo)?|baja\s+(?:del\s+)?todo', ['Control', 'End'], True, 'Voy al final.'),
    (r'(?:ve|vete|sube|subeme|llevame|dale|vuelve)\s+(?:hasta\s+)?(?:al?\s+|el\s+)*(?:principio|inicio|tope|comienzo)(?:\s+(?:de\s+)?(?:la\s+)?(?:pagina|documento))?|sube\s+(?:hasta\s+)?arriba(?:\s+del\s+todo)?|sube\s+(?:del\s+)?todo', ['Control', 'Home'], True, 'Voy al principio.'),
    (r'(?:pon(?:lo|la|me)?|ponlo|activa|quita|sal\s+de|salir\s+de|entra\s+en)\s+(?:en\s+)?(?:la\s+)?pantalla\s+completa|pantalla\s+completa', ['F11'], True, 'Cambio la pantalla completa.'),
    (r'(?:busca|encuentra)\s+(?:algo\s+)?en\s+(?:la|esta)\s+pagina|abre\s+(?:el\s+)?buscador\s+de\s+la\s+pagina', ['Control', 'F'], True, 'Abro la búsqueda de la página.'),
    (r'(?:ve|vete|pon(?:te|me)?|selecciona)\s+(?:a|en|al)?\s*(?:la\s+)?barra\s+de\s+(?:direcciones|busqueda)', ['Control', 'L'], True, 'Voy a la barra de direcciones.'),
    (r'(?:copia(?:lo|la|me)?|copiar)(?:\s+(?:esto|eso|el\s+texto|la\s+seleccion|lo\s+seleccionado))?', ['Control', 'C'], True, 'Copio.'),
    (r'(?:selecciona(?:lo|r)?|marca(?:lo)?)\s+todo(?:\s+el\s+texto)?', ['Control', 'A'], True, 'Selecciono todo.'),
    (r'(?:pega(?:lo|la|me)?|pegar)(?:\s+(?:esto|eso|el\s+texto|aqui|ahi|lo\s+que\s+copie|lo\s+copiado))?', ['Control', 'V'], False, 'Pego.'),
    (r'(?:corta(?:lo|la)?|cortar)(?:\s+(?:esto|eso|el\s+texto))?', ['Control', 'X'], False, 'Corto.'),
    (r'(?:deshaz|deshacer|deshazlo|desase|desaslo)(?:\s+(?:eso|esto|lo\s+ultimo|el\s+cambio))?', ['Control', 'Z'], False, 'Deshago.'),
    (r'(?:rehaz|rehacer|rehazlo)(?:\s+(?:eso|esto|lo\s+ultimo))?', ['Control', 'Y'], False, 'Rehago.'),
    (r'(?:guarda(?:lo|la|me)?|guardar)(?:\s+(?:esto|eso|el\s+(?:archivo|documento)|los\s+cambios))?', ['Control', 'S'], False, 'Guardo.'),
    (r'(?:imprime(?:lo|me)?|imprimir)(?:\s+(?:esto|eso|la\s+pagina|el\s+documento))?', ['Control', 'P'], False, 'Abro la ventana de imprimir.'),
    (rf'{_PRESS}(?:enter|intro)|{_PRESS_KEY}entrar|enter|intro', ['Enter'], False, 'Enter.'),
    (rf'{_PRESS}(?:escape|esc)|escape', ['Escape'], True, 'Escape.'),
    (r'(?:dale|presiona|pulsa|toca)\s+al\s+tabulador|' + rf'{_PRESS}(?:tab|tabulador)', ['Tab'], True, 'Tabulador.'),
    (rf'{_PRESS}(?:espacio|espaciadora|barra\s+espaciadora)', ['Space'], False, 'Espacio.'),
    (rf'{_PRESS}(?:retroceso|backspace)|{_PRESS_KEY}borrar', ['Backspace'], False, 'Borro.'),
    (rf'{_PRESS}flecha\s+(?:para\s+|de\s+|hacia\s+)?abajo', ['ArrowDown'], True, 'Abajo.'),
    (rf'{_PRESS}flecha\s+(?:para\s+|de\s+|hacia\s+)?arriba', ['ArrowUp'], True, 'Arriba.'),
    (rf'{_PRESS}flecha\s+(?:a\s+la\s+|hacia\s+la\s+)?izquierda', ['ArrowLeft'], True, 'Izquierda.'),
    (rf'{_PRESS}flecha\s+(?:a\s+la\s+|hacia\s+la\s+)?derecha', ['ArrowRight'], True, 'Derecha.'),
))
_NTH_TAB = re.compile(rf'(?:(?:ve|vete|cambia|pasa|abre)\s+(?:a\s+)?)?(?:la\s+)?(?:({"|".join(_PAGES)})\s+{_TAB}|{_TAB}\s+(?:numero\s+)?({"|".join(_PAGES)}|[1-8]))')
_CONTROL_KEY = re.compile(rf'(?:{_PRESS})?(?:control|ctrl)\s+(?:mas\s+)?(ce|c|ve|uve|v|equis|x|zeta|z|y|a|ese|s|te|t|efe|f)')
_LETTERS = {'ce': 'C', 've': 'V', 'uve': 'V', 'equis': 'X', 'zeta': 'Z', 'ese': 'S', 'te': 'T', 'efe': 'F'}
# Names a button, link, tab or option the owner can see. Paying stays with the chat and its approvals.
_CLICK_RE = re.compile(r'(?:(?:haz|hazle|hacer|da|dale|dame)\s+(?:un\s+)?(?:clic|click|clik|tap)\s+(?:en|a|al|sobre)|(?:aprieta|oprime)(?=\s+(?:el\s+|al\s+|en\s+el\s+)?(?:boton|enlace|link|opcion)\b)|pulsa|presiona|toca|dale\s+al?|dale\s+a\s+la)\s+'
                       r'(?:donde\s+dice\s+|(?:el\s+|la\s+|al\s+|en\s+el\s+)?(?:(?:boton|enlace|link|opcion|pestana)\s+(?:de\s+|que\s+dice\s+)?)?)(.{2,60}|\d)')
# What he says for a calculator key, and what Windows calls it.
_DIGITS = dict(zip('0123456789', 'cero uno dos tres cuatro cinco seis siete ocho nueve'.split()))
_CALCULATOR_KEYS = {'igual': 'es igual a', 'por': 'multiplicar por', 'entre': 'dividir por'}
_GO_TO_TAB = re.compile(r'(?:ve|vete|cambia|cambiate|pasa|pasame|vuelve|muestrame|abre|llevame)\s+(?:a\s+)?(?:la\s+)?(?:pestana|tab)\s+(?:de\s+|del\s+|que\s+dice\s+)(.{2,60})')
_MONEY = re.compile(r'\b(?:pag(?:ar|a|o|os|ue)|compr(?:ar|a|e)|pedido|transferir|donar|suscri\w*|elimin\w*|borrar?|vaciar|papelera|desinstalar|publicar|'
                    r'transferencia|dinero|vender|depositar|retirar|apostar|suprimir|postear|tuitear|'
                    r'pay|payments?|buy|purchase|order|checkout|donate|delete|remove|subscribe|uninstall|publish|'
                    r'transfer|money|sell|trade|withdraw|deposit|bet|erase|trash|post|tweet)\b')
# «toca una bachata», «dale a la siguiente canción»: music, not a button with that name.
_PLAYS = re.compile(r'(?:toca|tocame)\s+(?=(?:(?:una?|la|el|algo\s+de|otra)\s+)*(?:cancion|musica|tema|bachata|merengue|salsa|dembow|reggaeton|regueton|tipico|bolero|balada|rock|jazz)\b)')
_NEXT_SONG = re.compile(r'dale\s+(?:a\s+)?(?:la\s+|el\s+)?(?:siguiente|proxim[ao]|anterior)\s+(?:cancion|pista|tema)|dale\s+al?\s+(?:la\s+)?(?:cancion|pista|tema)\s+(?:siguiente|anterior)')
# «marca la casilla recordarme», «desactiva la opción de sonido».
_CHECK_RE = re.compile(r'(marca|marcame|tilda|activa|activame|desmarca|desmarcame|destilda|desactiva|desactivame|quitale\s+la\s+marca\s+a)\s+(?:en\s+)?(?:la\s+|el\s+)?'
                       r'(?:casilla|casillita|cajita|opcion|interruptor|cuadrito)\s+(?:(?:que\s+dice|donde\s+dice|llamad[ao]|de\s+la|del|de)\s+)?(.{2,60})')
_SEND_TOO = re.compile(r'(?:\s*,\s*|\s+)(?:(?:y|e)\s+)(?:luego\s+|despu[eé]s\s+)?(?:(?:me\s+)?(?:lo|la)\s+(?:env[ií]as|mandas)|env[ií]a(?:se)?l[oa]|m[aá]nda(?:se)?l[oa]|(?:env[ií]a|manda)\s+el\s+mensaje|(?:(?:le\s+)?das|dale|presiona|pulsa|toca)\s+(?:al?\s+)?(?:el\s+)?(?:la\s+tecla\s+)?(?:enter|intro|enviar))'
                       r'(?:[\s,]+(?:por\s+favor|porfa|gracias|ahora(?:\s+mismo)?|ya))*[.!\s]*$|\s*,\s*(?:dale|presiona|pulsa)\s+(?:al?\s+)?(?:enter|intro|enviar)'
                       r'(?:[\s,]+(?:por\s+favor|porfa|gracias|ahora(?:\s+mismo)?|ya))*[.!\s]*$', re.I)
_COURTESY = re.compile(r'(?:[\s,]+(?:por\s+favor|porfa|gracias|ahora(?:\s+mismo)?|ya))+[.!\s]*$', re.I)
# The last «en …» of what he dictates may name where it goes; the adapter knows if such a program or box is there.
_WHERE = re.compile(r'(.+)\s+en\s+(?:(?:el\s+|la\s+)?(ventana|chat|programa|aplicaci[oó]n|app|grupo|canal|conversaci[oó]n)\s+(?:de\s+(?:la\s+)?|del\s+)|el\s+|la\s+)?([\w .+-]{2,30}?)[.!\s]*', re.I | re.S)
# «en el campo», «en la caja» alone are ordinary words; a box is «el cuadro de texto» or «el campo nombre».
_FIELD = re.compile(r'(?:campo|cuadro|caja|casilla|barra)\s+(?:(?:de\s+la|del|de|que\s+dice)\s+)?(.+)')
# «en el chat», «en el documento»: which one is for the model to work out.
_SOME_PLACE = re.compile(r'(?:(?:ese|este|esa|esta|otro|otra|mi|un|una)\s+)?(?:chat|conversacion|mensaje|pantalla|documento|pagina|archivo|correo|ventana|computadora|pc|buscador|navegador|hoja|nota|notas)(?:\s.*)?')
_COPIED = re.compile(r'(?:esto|eso|lo\s+que\s+(?:copie|tengo\s+copiado|esta\s+copiado)|lo\s+copiado|el\s+texto|mi\s+portapapeles|el\s+portapapeles)')
# «escribe un poema», «escribe código para…»: he wants it written for him, not those words.
WRITE_FOR_ME = re.compile(r'(?:un|una|unos|unas|algo|otra\s+vez|de\s+nuevo|codigo)\b|a\s+\w+\s+(?:que|diciendo)\b|'
                              r'(?:\w+\s+)?(?:parrafos?|poemas?|correos?|emails?|cartas?|ensayos?|codigo|cuentos?|historias?|ideas?|lineas?|frases?|versos?|articulos?|scripts?)\s+(?:\w+\s+)?(?:sobre|para|de|acerca|que)\b')
_ASKED_TO_WRITE = re.compile(r'(?:el|la|los|las|me|en|esto|eso|lo)\b|' + WRITE_FOR_ME.pattern)
_NOT_A_BUTTON = frozenset('ahi alla eso esto primero segundo ultimo todo nada play pausa'.split())
_SCROLL_SIZE = {'un chin': 240, 'un chinchin': 240, 'un chinito': 240, 'chin': 240, 'un poco': 240, 'un poquito': 240, 'poquito': 240, 'poco': 240,
                'mas': 480, 'mucho': 960, 'bastante': 960, 'rapido': 960}
_SCROLL_RE = re.compile(
    r'(baja|bajar|bajale|bajame|bajalo|desliza|desplaza|desplazate|scroll|scrollea|haz\s+scroll|dale|ve|sigue|sube|subir|subele|subeme|subelo)'
    r'(?:\s+(?:para|pa|hacia))?(?:\s+(abajo|arriba|bajando|subiendo))?(?:\s+(?:en\s+)?(?:la|esta|el|mi)?\s*(?:pagina|pantalla|web|documento|contenido|lista))?'
    r'(?:\s+(?:para|pa|hacia))?(?:\s+(abajo|arriba))?((?:\s+(?:un\s+(?:chin(?:chin|ito)?|poc(?:o|ito))|chin|poc(?:o|ito)|mas|mucho|bastante|rapido))*)'
    r'(?:\s+(?:para|pa|hacia))?(?:\s+(abajo|arriba))?')
# First words of an order whose meaning the shared typed resolver decides; if it cannot, the sentence goes to the model.
_ORDER_WORDS = frozenset((
    'abre abrir abreme busca buscar buscame encuentra pon ponme poner ponle reproduce reproduceme reproducir sube subir subele baja bajar bajale aumenta '
    'reduce silencia mutea mutealo desmutea pausa reanuda quita para deten continua dale siguiente proxima anterior cancion pista minimiza minimizala maximiza '
    'maximizala restaura agranda achica esconde enfoca cambia cambiate pasa pasala pasate salta mueve muevela lleva llevame manda trae ve vete entra entrar metete minimizame minimizalo maximizame maximizalo pasame regresa ponlo ponla muevelo googlea reproduceme '
    'meteme navega accede ir cierra cerrar cierrame sal salir en activa mas menos tira cambiale ensename muestrame muestra '
    'apaga apagar apagame prende prender prendeme enciende encender enciendeme activar activame desactiva desactivar conecta conectar conectame desconecta desconectar desconectame habilita deshabilita '
    'bloquea bloquear bloqueame tranca reinicia reiniciar reiniciame suspende suspender duerme dormir cancela cancelar cancelame anula aborta detener brillo volumen deja ajusta '
    'silenciar mutear reactiva devuelve devuelveme dejame vuelve subeme bajame aumentar reducir quitar quitame quitale dame '
    'ponlos ponlas ponmelo ponmela traeme traelo traela meteme navega accede ir cierra cerrar cierrame sal salir en activa mas menos tira cambiale ensename muestrame muestra').split())

def _keys(keys: list[str], safe: bool, speech: str) -> dict[str, Any]:
    return {'kind': 'reflex', 'action': 'hotkey', 'semantic': 'hotkey', 'keys': keys, 'model_safe': safe,
            'command_id': 'axx.desktop.input', 'inputs': {'action': 'hotkey', 'keys': keys}, 'effect_class': 'input',
            'risk': 'local_state', 'local_only': True, 'requires_observation': True, 'speech': speech}


def _write_in(verb: str, said: str) -> dict[str, Any] | None:
    """«escribe X en Y», «pega X en Y», «escribe en Y X», with «y envíalo» only when he says it."""
    body = _SEND_TOO.sub('', said)
    send, paste = body != said, plain(verb).startswith('peg')
    if paste and re.match(r'en\s', body, re.I):
        # «pégalo en Word», «pega en Word lo que copié».
        body = 'esto ' + re.sub(r'\s+(?:esto|eso|lo\s+que\s+(?:copi[eé]|tengo\s+copiado)|lo\s+copiado)[.!\s]*$', '', body, flags=re.I)
    order = {'kind': 'reflex', 'action': 'type_into', 'semantic': 'type_into', 'model_safe': False, 'command_id': 'axx.desktop.input', 'effect_class': 'input',
             'risk': 'local_state', 'local_only': True, 'requires_observation': True, 'speech': 'Escrito.'}
    if not paste and (first := re.match(r'en\s+(?:el\s+|la\s+)?(\S+\s.*)', body, re.I | re.S)):
        if _SOME_PLACE.fullmatch(plain(first[1])) or _FIELD.fullmatch(plain(first[1])):
            return None
        return {**order, 'place': first[1].strip(), 'place_first': True, 'inputs': {'text': '', 'send': send}}
    if not (match := _WHERE.fullmatch(_COURTESY.sub('', body))):
        return None
    text, place = re.sub(r'^(?:ah[ií]|aqu[ií])(?:\s+que\s+|\s*[:,]\s*)', '', match[1].strip(' ,'), flags=re.I).strip('«»"“”'), re.sub(r'\s+', ' ', plain(match[3])).strip(' .')
    copied = paste and _COPIED.fullmatch(plain(text))
    if not text or len(text) > 2000 or _SOME_PLACE.fullmatch(place) or not copied and _ASKED_TO_WRITE.match(plain(text)):
        return None
    field = _FIELD.fullmatch(place)
    return {**order, 'place': place, 'inputs': {'send': send, **({} if copied else {'text': text})},
            # Not a program nor a box: then «en la playa» was part of what he dictated; «en el chat de Pedro» never was.
            **({'whole': re.sub(r'^(?:ah[ií]|aqu[ií])(?:\s+que\s+|\s*[:,]\s*)', '', said[:-1] if said.endswith('.') and said.count('.') == 1 else said, flags=re.I)} if not paste and not match[2] and len(said) <= 480 else {}),
            **({'field': '' if field[1] in ('texto', 'escribir') else field[1]} if field else {})}


def _spoken_order(raw: str, low: str) -> dict[str, Any] | None:
    """Keys, scrolling and dictation from closed lists; anything else that sounds like an order is left to the typed resolver."""
    if _SEARCH_INSIDE.fullmatch(low):
        # A search inside a program is not a Google search: the chat works it out.
        return None
    for pattern, keys, safe, speech in _KEY_ORDERS:
        if pattern.fullmatch(low):
            return _keys(keys, safe, speech)
    if match := _NTH_TAB.fullmatch(low):
        return _keys(['Control', _PAGES.get(match[1] or match[2], match[2])], True, 'Cambio de pestaña.')
    if match := _CONTROL_KEY.fullmatch(low):
        letter = _LETTERS.get(match[1], match[1].upper())
        return _keys(['Control', letter], letter in 'CATF', f'Control {letter}.')
    if (match := _GO_TO_TAB.fullmatch(low) or _CLICK_RE.fullmatch(low)) and match[1] not in _NOT_A_BUTTON and not _NEXT_SONG.fullmatch(low) and not _MONEY.search(match[1]) \
            and not re.match(r'(?:prim|segund|tercer|ultim)|(?:volumen|brillo|musica)\b|para\b|(?:la\s+)?tecla\b|(?:clic|click)\b|(?:abajo|arriba|atras|adelante)$', match[1]):
        return {'kind': 'reflex', 'action': 'click_name', 'semantic': 'click_name', 'target': _DIGITS.get(match[1], match[1]), 'also': _CALCULATOR_KEYS.get(match[1]),
                # «presiona a tu jefe»: without the word «botón» only a control with exactly that name is what he meant.
                'guess': bool(re.match(r'(?:pulsa|presiona)\s+(?!(?:(?:el|al|la)\s+|en\s+el\s+)?(?:boton|enlace|link|opcion|pestana)\b|donde\s+dice\b)', low)), 'tab': match.re is _GO_TO_TAB,
                # Gemini may move through a page; sending or accepting something is the owner's word only.
                'model_safe': match.re is _GO_TO_TAB, 'command_id': 'axx.desktop.input', 'inputs': {}, 'effect_class': 'input',
                'risk': 'local_state', 'local_only': True, 'requires_observation': True, 'speech': f'Le di a {match[1]}.'}
    if match := _CHECK_RE.fullmatch(low):
        return {'kind': 'reflex', 'action': 'set_check', 'semantic': 'set_check', 'target': match[2], 'on': not match[1].startswith(('des', 'quita')),
                'model_safe': False, 'command_id': 'axx.desktop.state', 'inputs': {}, 'effect_class': 'local_state',
                'risk': 'local_state', 'local_only': True, 'requires_observation': True, 'speech': 'Listo.'}
    if match := _SCROLL_RE.fullmatch(low):
        verb, where = match[1], next((w for w in (match[2], match[3], match[5]) if w), '')
        direction = ('down' if where in ('abajo', 'bajando') else 'up' if where in ('arriba', 'subiendo')
                     else 'down' if verb.startswith('baja') else 'up' if verb.startswith('sub') else None)
        if direction and (where or match[4] or 'pagina' in low or 'pantalla' in low):
            size = max((n for word, n in _SCROLL_SIZE.items() if re.search(rf'\b{word}\b', match[4] or '')), default=480)
            if re.search(r'\b(?:chin|chinito|poco|poquito)\b', low):
                size = 240
            return {'kind': 'reflex', 'action': 'scroll', 'semantic': 'scroll', 'direction': direction, 'magnitude': size,
                    'command_id': 'axx.desktop.input', 'requires_observation': True, 'effect_class': 'input',
                    'risk': 'local_state', 'local_only': True, 'speech': 'Bajo un chin.' if (direction, size) == ('down', 240)
                    else 'Subo un chin.' if size == 240 else 'Bajo.' if direction == 'down' else 'Subo.'}
    if match := re.match(r'^[\s¡]*(?:escribe|escr[ií]beme|teclea|dicta)[\s:,]+(?:(?:ah[ií]|aqu[ií])[\s:,]+(?!(?:est[aá]n?|hay|va|vamos|viene|no|se|te|es|fue|tienes?|dice)\b))?(.+)$', raw, re.I | re.S):
        text = match[1].strip().strip('«»"“”')
        # «escribe X en Word» names a window and «escribe un poema» asks for writing: neither is dictation.
        if text and len(text) <= 480 and not re.search(r'\ben\s+(?:el\s+|la\s+)?[\w .-]{2,30}[.!?]*$', text, re.I) \
                and not _ASKED_TO_WRITE.match(plain(text)) and not _SEND_TOO.search(text):
            return {'kind': 'reflex', 'action': 'type_text', 'semantic': 'type_text', 'model_safe': False,
                    'command_id': 'axx.desktop.input', 'inputs': {'action': 'type_text', 'text': text}, 'effect_class': 'input',
                    'risk': 'local_state', 'local_only': True, 'requires_observation': True, 'speech': 'Escrito.'}
    if (match := re.match(r'^[\s¡]*(escribe|escr[ií]beme|teclea|dicta|pega(?:me|lo|la)?|p[eé]ga(?:me|lo|la))[\s:,]+(.+)$', raw, re.I | re.S)) and (written := _write_in(match[1], match[2].strip())):
        return written
    # «escribe continúa y dale enter»: no place named, so the box of the window in front.
    if (match := re.match(r'^[\s¡]*(?:escribe|teclea|dicta)[\s:,]+(?:(?:ah[ií]|aqu[ií])[\s:,]+)?(.+)$', raw, re.I | re.S)) and _SEND_TOO.search(match[1]) \
            and (text := _SEND_TOO.sub('', match[1]).strip().strip('«»"“”')) and len(text) <= 480 and not _ASKED_TO_WRITE.match(plain(text)):
        return {'kind': 'reflex', 'action': 'type_into', 'semantic': 'type_into', 'model_safe': False, 'command_id': 'axx.desktop.input', 'effect_class': 'input', 'risk': 'local_state',
                'local_only': True, 'requires_observation': True, 'speech': 'Enviado.', 'place': 'ese cuadro', 'field': '', 'inputs': {'text': text, 'send': True}}
    if low.split(' ', 1)[0] in _ORDER_WORDS and ' ' in low or low in (
            'silencia', 'mutea', 'mutealo', 'desmutea', 'desmutealo', 'subele', 'bajale', 'minimizala', 'minimizalo', 'maximizala', 'maximizalo'):
        return {'kind': 'reflex', 'action': 'order', 'semantic': 'order', 'command_id': None, 'inputs': {}, 'order': low,
                'weak': True, 'effect_class': 'local_state', 'risk': 'local_state', 'local_only': True, 'speech': 'Listo.'}
    return None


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
    # How people really start and end an order: «dale, abre…», «quiero abrir…», «abre otra vez… ahí».
    low = re.sub(r'\bpa\s+(?:a)?bajo\b', 'para abajo', low)
    low = re.sub(r'\bpa\b', 'para', low)
    low = re.sub(r'^(?:(?:eh|este|bueno|pues|dale|anda|primero|no\s+espera(?:te)?|no\s+perdon|mira)\s+)+(?=(?:' + '|'.join(sorted(_ORDER_WORDS - {'para'} | {'lanza', 'ejecuta', 'mejor'})) + r')\b)', '', low)
    low = re.sub(r'^no\s+((?:abre|cierra|busca|pon)\s+.+?)\s+mejor$', r'\1', low)
    low = re.sub(r'^(?:quiero|necesito|quisiera)\s+(?=(?:abrir|cerrar|buscar|poner|entrar|ir|subir|bajar|minimizar|maximizar|cambiar|reproducir|'
                 r'apagar|encender|prender|activar|desactivar|conectar|desconectar|bloquear|reiniciar|suspender|cancelar|silenciar|quitar)\b)', '', low)
    low = re.sub(r'^(?:vuelve\s+a\s+abrir|reabre)\s+(?!.*\b(?:pestana|tab)\b)', 'abre ', low)
    low = _PLAYS.sub('reproduce ', low, count=1) if _PLAYS.match(low) else low
    low = re.sub(r'^dale\s+(?:a|para)\s+la\s+(cancion|pista)\s+(anterior|siguiente)$', r'\1 \2', low)
    low = re.sub(r'^(?:googlea|googleame|busca\s+en\s+internet)\s+(?:(?:ahi|aqui)\s+)?', 'busca ', low)
    # «ponme grande el Paint, que casi no veo»: a window, never a song.
    if big := re.match(r'(?:pon|haz)(?:me)?\s+(?:(?:bien|mas)\s+)?(?:grande\s+(?:el\s+|la\s+)?(.+?)|(?:el\s+|la\s+)?(.+?)\s+(?:(?:bien|mas)\s+)?grande)(?:\s+que\s.*)?$', low):
        from backend.simplicity import _names_known_app
        if _names_known_app(big[1] or big[2]):
            low = 'maximiza ' + (big[1] or big[2])
    if low == 'cierra ahi':
        low = 'cierra eso'
    if re.match(r'(?:abre|abreme|abrir|cierra|cierrame|cerrar|lanza|entra)\b', low):
        low = re.sub(r'\s+(?:ahi|aqui|de\s+nuevo|otra\s+vez|rapido|rapidito|de\s+una\s+vez|un\s+momento)$', '', low)
        low = re.sub(r'^(\w+)\s+(?:(?:me|ahi|otra\s+vez|de\s+nuevo)\s+)+(?=\w)', r'\1 ', low)
        low = re.sub(r'^(abre|abreme|abrir)\s+(?:una|otra|una\s+nueva)\s+ventana\s+(?:nueva\s+)?de\s+', r'\1 ', low)
    # «necesito que cierres Spotify» is «cierra Spotify».
    low = re.sub(r'^(?:me\s+)?(\w+)\b', lambda m: _WISHES.get(m[1], m[0]), low, count=1)
    low = re.sub(r'^(?:no\s*,?\s*)?mejor\s+(?=abre|abrir|cierra|cerrar|encierra|pon|poner|sube|baja|cambia|cambiar|busca|buscar|haz|hacer|muestra|reproduce)', '', low).strip()
    low = re.sub(r'^(?:oh|o|ay|ah)\s+(excel|word|chrome|spotify|calculadora|notepad|configuracion)\s*$', r'abre \1', low).strip()
    if not _SEARCHES.match(low):
        low = re.sub(r'\s+(?:(?:\w+\s+)?es\s+posible|si\s+puedes|por\s+favor|porfa|ahora|ya|gracias)\s*$', '', low).strip()
    if re.match(r'(?:abrir|cerrar|buscar|poner|reproducir|subir|bajar|entrar|salir|cambiar|mover|ir)\b.*\s(?:es|son|era|fue|cansa|cuesta|parece|toma|ayuda|sirve|aburre|da)\b', low) and not _ASKS.search(raw):
        return None  # «buscar trabajo es difícil» talks about it.
    if low in ('para', 'detente', 'deten', 'pausa', 'pausar', 'stop', 'calla', 'callate', 'silencio',
               'interrumpe', 'interrumpir', 'deten esto'):
        return {'kind': 'reflex', 'action': 'pause', 'semantic': 'pause', 'command_id': None,
                'effect_class': 'conversation', 'risk': 'none', 'local_only': True,
                'speech': 'Listo, me detengo.'}
    if re.fullmatch(r'(?:continua|continúa|sigue|siguele|seguir|reanuda|reanudar|dale)(?:\s+(?:adelante|hablando|contando|contandome|explicando|explicandome'
                    r'|(?:por|en)?\s*donde\s+(?:ibas|te\s+quedaste|estabas|quedaste|lo\s+dejaste)))?|(?:por|en)\s+(?:donde|que)\s+(?:ibas|te\s+quedaste|estabas)'
                    r'|(?:que|como)\s+(?:me\s+)?(?:decias|ibas\s+diciendo|estabas\s+diciendo)|(?:como|que)\s+me\s+estabas\s+diciendo', low.strip('¿? ')) and low != 'dale':
        return {'kind': 'reflex', 'action': 'continue', 'semantic': 'continue', 'command_id': None,
                'effect_class': 'conversation', 'risk': 'none', 'local_only': True,
                'speech': 'Sigo.'}
    if low in ('espera', 'esperate', 'espera un momento', 'espera un chin', 'esperate un chin', 'esperate un momento', 'cancela', 'cancelalo',
               'cancela eso', 'cancela todo', 'olvidalo', 'olvida eso', 'dejalo', 'deja eso', 'dejalo asi', 'no nada'):
        # Drops what is under way but keeps listening: the next order works without having to say «sigue».
        return {'kind': 'reflex', 'action': 'pause', 'semantic': 'pause', 'hold': False, 'command_id': None,
                'effect_class': 'conversation', 'risk': 'none', 'local_only': True, 'speech': 'Listo, lo dejo.'}
    spoken = _spoken_order(raw, low)
    if spoken and not spoken.get('weak'):
        return spoken
    # «la boca», «una tienda», «eso»: with an article and no such program, it was talk and not an order.
    talk = bool(re.match(r'(?:abri|abrio|ave|avre)\b|\w+\s+(?:el|la|los|las|un|una|unos|unas|mis?|tus?|sus?|eso|esto|es[ae]|aquello|bien|que|algo|todo|sesion|comillas|parentesis)\b', low)) or low.count(' ') > 3
    # Open exact app.
    match = re.fullmatch(r'(?:abre|abra|abrir|abreme|abri|abrio|habre|avre|ave|lanza|lanzar|lanzame|inicia|iniciar|iniciame|arranca|ejecuta)\s+'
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
                'command_id': 'axx.app.open', 'inputs': {'application': target}, 'maybe_talk': talk,
                'effect_class': 'navigate', 'risk': 'desktop_open', 'low_risk': True,
                'executable_on_partial': True, 'needs_catalog_validation': True,
                'speech': f'Preparo abrir {match.group(1).strip()}.'}
    # Close.
    if tabs_wanted(low) is not None or tabs_kept(low):
        return spoken
    if re.match(r'(?:cierra|cierrame|cerrar|quita)\s+(?:(?:toda|todas|todo|todos|las|los|la|el)\s+)*'
                r'(?:pestanas?|tabs?|todo|todos|todas|demas|ventanas|programas|aplicaciones)\b', low):
        return {'kind': 'needs_clarification', 'action': 'close_app', 'reason': 'one_window_at_a_time',
                'speech': 'Dime «cierra todas las pestañas menos esta», cuántas pestañas cierro o qué programa.'}
    if re.fullmatch(r'cierra(?:me)?\s+(?:eso|esto|esa|esta|la\s+ventana|la\s+aplicaci[oó]n|la\s+app|'
                    r'la\s+ventana\s+activa|esta\s+ventana|esa\s+ventana)', low):
        target = (context.get('current_window') or {}) if isinstance(context.get('current_window'), dict) else {}
        app = target.get('app_key') or target.get('process_name') or ''
        return {'kind': 'reflex', 'action': 'close_active', 'semantic': 'close_active',
                'command_id': 'axx.app.close' if app else 'axx.desktop.window.close',
                'inputs': {'application': app} if app else {},
                'requires_observation': not bool(app), 'risk': 'local_state', 'effect_class': 'local_state',
                'local_only': True, 'speech': 'Cierro esa ventana.'}
    match = re.fullmatch(r'(?:cierra|cerrar|cierrame|encierra|encierrame|serra|sierra|quita|quitame|mata|apaga)\s+(?:(?:la|el|mi)\s+)?(?:(?:aplicaci[oó]n|ventana)\s+(?:de\s+)?)?(.+)', low)
    if match:
        target = _canonical_target(match.group(1))
        if low.startswith(('serra', 'sierra', 'encierra')) and target not in set(APP_ALIASES.values()):
            # «sierra eléctrica» or «Sierra Leona» are talk, not a misheard «cierra».
            return None
        if low.startswith(('quita', 'mata', 'apaga')):
            from backend.simplicity import _names_known_app
            if not _names_known_app(target):
                return spoken
        if re.match(r'(?:es[ae]|est[ae]|la|una)\s+pestana\b', plain(target)):
            return None  # a tab is never a whole window
        that = re.match(r'es[ae]\s+|est[ae]\s+', target)
        if that and not re.match(r'(?:(?:otr[ao]|maldit[ao]|bendit[ao])\s+)?(?:ventana|vaina|cosa|app|aplicacion|pagina|pantalla|programa)\b', target[that.end():]):
            target, talk = target[that.end():], True  # «cierra esa puerta» names a thing in the room, or a program
        elif target == 'eso' or that:
            return {'kind': 'reflex', 'action': 'close_active', 'semantic': 'close_active',
                    'command_id': 'axx.desktop.window.close', 'inputs': {}, 'requires_observation': True,
                    'effect_class': 'local_state', 'risk': 'local_state', 'local_only': True,
                    'speech': 'Cierro esa ventana.'}
        return {'kind': 'reflex', 'action': 'close_app', 'semantic': 'close_app',
                'command_id': 'axx.app.close', 'inputs': {'application': target}, 'maybe_talk': talk,
                'effect_class': 'local_state', 'risk': 'local_state', 'local_only': True,
                'speech': f'Cierro {match.group(1).strip()}.'}
    # Scroll / volume follow-ups.
    if low in ('mas', 'menos') and not context.get('last_scroll_direction'):
        return None
    if low in ('un poco mas', 'un poco más', 'mas', 'más', 'un chin mas', 'un chin más', 'otro chin', 'otro poco', 'otro poquito'):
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
                    r'cambia(?:r)?\s+de\s+ventana|(?:dale\s+(?:a\s+)?)?alt\s+tab|siguiente\s+ventana|ventana\s+siguiente|'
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
        if 'ventana' in low or 'alt' in low:
            return {'kind': 'reflex', 'action': 'switch_window', 'semantic': 'switch_window', 'command_id': 'axx.desktop.window.focus',
                    'effect_class': 'input', 'risk': 'local_state', 'local_only': True, 'speech': 'Cambio a la otra ventana.'}
        return {'kind': 'needs_clarification', 'action': 'switch_window',
                'reason': 'no_other_window', 'speech': '¿A cuál de las ventanas te refieres?'}
    # Back navigation.
    if re.fullmatch(r'(?:ve|ir|vuelve|volver|regresa|retrocede|echa|echate|tira)\s+(?:para\s+|hacia\s+)?atr[aá]s|'
                    r'(?:ve|vuelve|regresa)\s+a\s+(?:la\s+)?(?:pagina\s+)?anterior|'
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
    return spoken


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
    'button': {'boton', 'button'},
    'menu': {'menu', 'menuitem', 'opcion'},
    'checkbox': {'casilla', 'checkbox', 'check', 'marca'},
    'radio': {'radio', 'opcion'},
    'tab': {'pestana', 'tab'},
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
    pause_core = (r'(?:pausa(?:r)?(?:\s+la\s+tarea)?|espera(?:te)?(?:\s+un\s+(?:chin|momento|segundo|segundito)|\s+un\s+momento)?|'
                  r'aguanta(?:\s+un\s+chin)?|un\s+(?:momento|chin|segundo|segundito)|hold(?:\s+on)?|'
                  r'para\s+un\s+(?:momento|chin|segundo|segundito))')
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
    redirect = re.sub(r'^(?:(?:no|mejor|perd[oó]n|corrige)\s*[,: ]+\s*)+', '', raw, flags=re.I).strip() or raw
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
    'order': {'required': {'text': 'str'}, 'optional': {}, 'risk': 'local_state'},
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
            if not isinstance(value, str) or not re.fullmatch(r'[\w. &+()-]{1,80}', value.strip()):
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
        self._poisoned: set[str] = set()
        self.completed: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.received_fragments = 0
        self.stream_repeats = 0
        self.stream_reordered = 0
        self.stream_restarts = 0

    def _reject(self, call_id: str, reason: str, **extra: Any) -> dict[str, Any]:
        if reason == 'stream_diverged':
            if len(self._poisoned) >= 512:
                self._poisoned.clear()
            self._poisoned.add(call_id)
            self._pending.pop(call_id, None)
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
        if call_id in self._poisoned:
            return self._reject(call_id, 'stream_diverged')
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
    """Bounded monotonic latency samples with recent-window percentile gating.

    `count` remains the lifetime count for compatibility; `window_count` is
    the number of retained samples used to calculate the reported percentiles.
    """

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
            window_count = len(values)
            enough = window_count >= min_samples
            return {'count': count, 'lifetime_count': count, 'window_count': window_count,
                    'sufficient_samples': enough, 'min_samples': min_samples,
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
