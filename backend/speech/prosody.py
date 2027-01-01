"""Dynamic Prosody & Context-Aware Humanization Engine for Axx Speech Services.

Provides:
1. Semantic, emotional, and communicative-intent clause analysis across 8 human vocal registers:
   - serious (firm, grounded, lower volume, deeper chest resonance, deliberate pace)
   - analytical (clear, didactic, articulate midrange, steady pace)
   - affectionate (warm, close-mic intimacy, velvet high-shelf roll-off, gentle pace)
   - reflective (thoughtful, hushed storytelling/aside, warm midrange, measured pauses)
   - excited (energetic, bright presence, faster pace, fuller projection)
   - question (curious, upward-inflected variability, open presence)
   - intro (conversational discourse pivot, crisp attack, micro-pause before shift)
   - neutral (fluid, natural conversational baseline)
2. Contrast & pivot splitting so multi-idea sentences shift voice naturally mid-utterance
   while consecutive same-mood clauses merge for seamless neural continuity.
3. Pure-NumPy FFT cascaded biquad EQ and silence trimming (zero scipy dependency).
"""
from __future__ import annotations

import re
import numpy as np


def _next_pow2(n: int) -> int:
    return 1 << (max(1, n) - 1).bit_length()


class ProsodyClause:
    __slots__ = ('text', 'mood', 'pitch_cents', 'volume', 'length_factor', 'pause_ms', 'noise_scale', 'noise_w')

    def __init__(
        self,
        text: str,
        mood: str,
        pitch_cents: float,
        volume: float,
        length_factor: float,
        pause_ms: int,
        noise_scale: float = 0.50,
        noise_w: float = 0.65,
    ):
        self.text = text
        self.mood = mood
        self.pitch_cents = pitch_cents
        self.volume = volume
        self.length_factor = length_factor
        self.pause_ms = pause_ms
        self.noise_scale = noise_scale
        self.noise_w = noise_w

    def __repr__(self) -> str:
        return (
            f"<Clause '{self.text}' mood={self.mood} vol={self.volume:.2f} "
            f"len={self.length_factor:.2f} noise={self.noise_scale:.2f} pause={self.pause_ms}ms>"
        )


class ProsodyAnalyzer:
    RE_SERIOUS = re.compile(
        r'\b(vamos a ponernos serios|ponernos serios|hablemos en serio|poni[eé]ndonos serios|'
        r'en serio|hablando en serio|fuera de broma|sin bromas|esto es serio|esto es muy serio|'
        r'esto es importante|es muy importante|esc[uú]chame bien|pon atenci[oó]n|presta atenci[oó]n|'
        r'atenci[oó]n|hablemos claro|de verdad|muy en serio|ten cuidado|mucho cuidado|cuidado con|'
        r'ojo con esto|te lo digo en serio|peligro|advertencia|urgente|cr[ií]tico|error cr[ií]tico|'
        r'no hagas eso|bajo ninguna circunstancia|la verdad es que|siendo honestos|sin rodeos|'
        r'punto clave|fundamental)\b',
        re.I
    )
    RE_INTRO = re.compile(
        r'^(okay|okey|ok|a ver|bueno|mira|oye|bien|perfecto|entendido|d[eé]jame ver|veamos|vale|'
        r'entonces|ahora bien|por cierto|f[ií]jate que|escucha)[,]?\s*',
        re.I
    )
    RE_AFFECTION = re.compile(
        r'\b(amor|mi amor|amorcito|axxmorcito|cielo|coraz[oó]n|cari[nñ]o|beb[eé]|'
        r'tranquil[oa]|no te preocupes|todo va a estar bien|todo saldr[aá] bien|'
        r'aqu[ií] estoy|estoy contigo|estoy aqu[ií] para ti|te entiendo|te comprendo|'
        r'te quiero|te adoro|con calma|respira|descansa|suave|lamento mucho|lo siento mucho|'
        r'perd[oó]n|disculpa|cu[eé]ntame|me alegra escucharte)\b',
        re.I
    )
    RE_ANALYTICAL = re.compile(
        r'\b(por ejemplo|es decir|en otras palabras|primero|en primer lugar|segundo|tercero|'
        r'adem[aá]s|sin embargo|no obstante|por lo tanto|en conclusi[oó]n|en resumen|'
        r'analicemos|te explico|explico|funciona as[ií]|el motivo es|la raz[oó]n es|'
        r't[eé]cnicamente|arquitectura|algoritmo|configuraci[oó]n|par[aá]metro|c[oó]digo|'
        r'sistema|proceso|paso a paso|estructura|implementaci[oó]n|verificaci[oó]n)\b',
        re.I
    )
    RE_REFLECTIVE = re.compile(
        r'(\.\.\.|…|\b(?:imag[ií]nate|pi[eé]nsalo as[ií]|curiosamente|entre nosotros|'
        r'te cuento un secreto|alguna vez|en el fondo|a veces|quiz[aá]s|tal vez|'
        r'es curioso|me pregunto|si lo piensas)\b)',
        re.I
    )
    RE_EXCITE = re.compile(
        r'([!¡]|\b(?:genial|excelente|incre[ií]ble|maravilloso|vamos all[aá]|fant[aá]stico|'
        r'espectacular|brutal|qu[eé] bien|buen[ií]sim[oa]|perfecto|lo logramos|funcion[oó]|'
        r'listo|felicidades|enhorabuena|me encanta|s[uú]per|s[ií] que s[ií]|claro que s[ií]|'
        r'guau|wow)\b)',
        re.I
    )
    RE_CONTRAST_PIVOT = re.compile(
        r'(?:,\s+|\s+)(?=(?:pero|aunque|sin embargo|no obstante|ahora bien|eso s[ií]|'
        r'vamos a ponernos serios|en serio|hablando en serio|esc[uú]chame bien|ten cuidado|'
        r'tranquil[oa]|no te preocupes|por ejemplo|es decir|te explico)\b)',
        re.I
    )

    MOOD_PROFILES = {
        # (pitch_cents, volume, length_factor, noise_scale, noise_w, base_pause_ms)
        # pitch_cents=0.0 preserves 100% pure neural VITS/MOSS phase without WSOLA graininess;
        # low noise_scale (0.34-0.42) & natural length_factor (0.98-1.06) keep consonants crisp.
        'serious':      (0.0, 0.87, 1.06, 0.34, 0.48, 165),
        'analytical':   (0.0, 0.98, 1.02, 0.36, 0.50, 120),
        'affectionate': (0.0, 0.91, 1.04, 0.35, 0.48, 145),
        'reflective':   (0.0, 0.92, 1.04, 0.36, 0.50, 155),
        'intro':        (0.0, 1.01, 0.99, 0.38, 0.52, 85),
        'question':     (0.0, 1.01, 1.01, 0.40, 0.54, 130),
        'excited':      (0.0, 1.04, 0.98, 0.42, 0.56, 115),
        'neutral':      (0.0, 1.00, 1.02, 0.36, 0.50, 125),
    }

    MOOD_CONTOURS = {
        # Normalized clause positions (0..1) -> expressive delta cents layered over base pitch_cents.
        # Coupled with phase-coherent single-voice prosodic warping & syllabic stress inflection.
        'serious':      ((0.0, 0.25, 0.65, 1.0), (-15.0, -5.0, -45.0, -75.0)),
        'analytical':   ((0.0, 0.22, 0.68, 1.0), (22.0, 18.0, -16.0, -45.0)),
        'affectionate': ((0.0, 0.28, 0.65, 1.0), (14.0, 26.0, -12.0, -38.0)),
        'reflective':   ((0.0, 0.30, 0.72, 1.0), (10.0, -8.0, -32.0, -58.0)),
        'intro':        ((0.0, 0.35, 0.78, 1.0), (18.0, 32.0, 14.0, 36.0)),
        'question':     ((0.0, 0.24, 0.60, 0.88, 1.0), (16.0, -4.0, -12.0, 52.0, 46.0)),
        'excited':      ((0.0, 0.26, 0.64, 1.0), (22.0, 42.0, 18.0, -14.0)),
        'neutral':      ((0.0, 0.20, 0.62, 1.0), (22.0, 18.0, -14.0, -48.0)),
    }

    @classmethod
    def classify_chunk(cls, chunk: str, idx: int = 0) -> str:
        stripped = chunk.strip()
        lower = stripped.lower()
        if not stripped:
            return 'neutral'

        is_intro = bool(cls.RE_INTRO.fullmatch(stripped)) or (
            bool(cls.RE_INTRO.match(lower)) and idx == 0 and len(stripped) <= 22
        )
        if is_intro and not cls.RE_SERIOUS.search(lower):
            return 'intro'
        if cls.RE_SERIOUS.search(lower):
            return 'serious'
        if cls.RE_AFFECTION.search(lower):
            return 'affectionate'
        if '?' in stripped or lower.startswith(('¿', 'qué ', 'cómo ', 'cuál ', 'cuándo ', 'por qué ', 'dónde ', 'quién ')):
            return 'question'
        if '!' in stripped or cls.RE_EXCITE.search(lower):
            return 'excited'
        if cls.RE_REFLECTIVE.search(lower):
            return 'reflective'
        if cls.RE_ANALYTICAL.search(lower):
            return 'analytical'
        return 'neutral'

    @classmethod
    def detect_mood(cls, text: str) -> str:
        """Returns the dominant communicative mood of a phrase or sentence."""
        clauses = cls.segment(text)
        if not clauses:
            return 'neutral'
        # Priority order if multiple moods appear in a phrase
        priority = ('serious', 'affectionate', 'excited', 'question', 'reflective', 'analytical', 'intro', 'neutral')
        present = {c.mood for c in clauses}
        for m in priority:
            if m in present:
                return m
        return clauses[0].mood

    @classmethod
    def segment(cls, text: str) -> list[ProsodyClause]:
        clean = text.strip()
        if not clean:
            return []

        # Split on sentence boundaries: . ; : ! ?
        sentences = [s.strip() for s in re.split(r'(?<=[.;:!?])\s+', clean) if s.strip()]
        if not sentences:
            sentences = [clean]

        raw_chunks: list[str] = []
        for s in sentences:
            # 1. Check if leading discourse intro ("Okay,", "Mira,", "Bueno,") precedes a serious/dramatic clause
            m_intro = cls.RE_INTRO.match(s)
            if m_intro and m_intro.end() < len(s):
                first = s[:m_intro.end()].strip()
                rest = s[m_intro.end():].strip()
                rest_mood = cls.classify_chunk(rest, idx=1)
                if first and rest and (rest_mood == 'serious' or cls.RE_SERIOUS.search(rest)):
                    raw_chunks.append(first)
                    s = rest

            # 2. Split on mid-sentence contrast/register pivots only for serious shifts or long multi-clause sentences
            parts = [p.strip() for p in cls.RE_CONTRAST_PIVOT.split(s) if p and p.strip()]
            if len(parts) > 1 and (cls.RE_SERIOUS.search(s) or (len(s) > 110 and all(len(p) >= 28 for p in parts))):
                for p in parts:
                    raw_chunks.append(p)
            else:
                # Also check if RE_SERIOUS starts mid-clause without a conjunction
                m_ser = cls.RE_SERIOUS.search(s)
                if m_ser and m_ser.start() > 2:
                    before = s[:m_ser.start()].strip().rstrip(',')
                    after = s[m_ser.start():].strip()
                    if before and after:
                        raw_chunks.append(before)
                        raw_chunks.append(after)
                        continue
                if s:
                    raw_chunks.append(s)

        clauses: list[ProsodyClause] = []

        for idx, chunk in enumerate(raw_chunks):
            punct = chunk[-1] if chunk[-1] in ',.;:!?' else ''
            mood = cls.classify_chunk(chunk, idx=idx)
            pitch_cents, volume, length_factor, noise_scale, noise_w, base_pause = cls.MOOD_PROFILES.get(
                mood, cls.MOOD_PROFILES['neutral']
            )
            pause_ms = 65 if (mood == 'neutral' and punct == ',') else (80 if punct == ',' else base_pause)

            # Merge consecutive clauses that share the exact same mood (unless separated by a dramatic pause)
            # so VITS/MOSS preserves long-form neural coarticulation within the same register.
            if (
                clauses
                and clauses[-1].mood == mood
                and mood in ('neutral', 'analytical', 'affectionate', 'question')
                and len(clauses[-1].text) + len(chunk) <= 240
            ):
                clauses[-1].text = f"{clauses[-1].text} {chunk}".strip()
                clauses[-1].pause_ms = pause_ms
            else:
                clauses.append(
                    ProsodyClause(
                        chunk, mood, pitch_cents, volume, length_factor, pause_ms,
                        noise_scale=noise_scale, noise_w=noise_w
                    )
                )

        return clauses


class HumanizerDSP:
    VOICE_PROFILES = {
        'axx-morcito': 'female_warm',
        'axx-morcito-calma': 'female_warm',
        'axx-morcito-es': 'female_warm',
        'axx-morcito-en': 'female_warm',
        'axx-valeria': 'female_warm',
        'axx-elena': 'female_warm',
        'axx-alba': 'female_warm',
        'axx-aura': 'female_warm',
        'axx-morcito-emocion': 'female_bright',
        'axx-morcito-atencion': 'female_bright',
        'axx-nova': 'female_bright',
        'axx-sam': 'male_agile',
        'axx-mateo': 'male_agile',
        'es_es-carlfm-x_low': 'male_agile',
        'axx-dante': 'male_deep',
        'axx-titan': 'male_deep',
        'es_mx-ald-medium': 'male_deep',
    }

    @classmethod
    def resolve_voice_register(cls, voice_id: str) -> str:
        raw = str(voice_id or '').strip().lower()
        raw = raw.removeprefix('moss:').removeprefix('piper:').split('@', 1)[0]
        if raw in cls.VOICE_PROFILES:
            return cls.VOICE_PROFILES[raw]
        for key, reg in cls.VOICE_PROFILES.items():
            if key in raw:
                return reg
        return 'female_warm'

    @staticmethod
    def biquad_peaking(gain_db: float, f0: float, q: float, fs: int) -> tuple[np.ndarray, np.ndarray]:
        A = 10.0 ** (gain_db / 40.0)
        w0 = 2.0 * np.pi * f0 / fs
        alpha = np.sin(w0) / (2.0 * q)
        b0 = 1.0 + alpha * A
        b1 = -2.0 * np.cos(w0)
        b2 = 1.0 - alpha * A
        a0 = 1.0 + alpha / A
        a1 = -2.0 * np.cos(w0)
        a2 = 1.0 - alpha / A
        return np.array([b0, b1, b2], dtype=np.float32) / a0, np.array([a0, a1, a2], dtype=np.float32) / a0

    @staticmethod
    def biquad_highpass(f0: float, q: float, fs: int) -> tuple[np.ndarray, np.ndarray]:
        w0 = 2.0 * np.pi * f0 / fs
        cos_w0 = np.cos(w0)
        alpha = np.sin(w0) / (2.0 * q)
        b0 = (1.0 + cos_w0) * 0.5
        b1 = -(1.0 + cos_w0)
        b2 = (1.0 + cos_w0) * 0.5
        a0 = 1.0 + alpha
        a1 = -2.0 * cos_w0
        a2 = 1.0 - alpha
        return np.array([b0, b1, b2], dtype=np.float32) / a0, np.array([a0, a1, a2], dtype=np.float32) / a0

    @classmethod
    def pitch_shift_wsola(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        shift_cents: float,
        contour: tuple[tuple[float, ...], tuple[float, ...]] | None = None,
    ) -> np.ndarray:
        """Phase-coherent WSOLA time-pitch shift with optional intonation contour.

        Preserves exact phrase duration while shifting fundamental pitch and
        applying natural phrase-level intonation inflection.
        """
        if (abs(shift_cents) < 5.0 and contour is None) or len(samples) < int(sample_rate * 0.08):
            return samples

        n = len(samples)
        win_size = max(128, int(0.020 * sample_rate))
        hop_out = win_size // 2
        pad_tail = int(win_size * 1.6) + hop_out
        padded = np.concatenate([samples, np.zeros(pad_tail, dtype=np.float32)])
        n_pad = len(padded)

        u = np.linspace(0.0, 1.0, n, dtype=np.float64)
        if contour is not None:
            pts_u, pts_dc = contour
            delta_cents = np.interp(u, pts_u, pts_dc)
        else:
            delta_cents = np.zeros(n, dtype=np.float64)
        curve_n = np.clip(shift_cents + delta_cents, -350.0, 350.0)
        if pad_tail > 0:
            curve = np.concatenate([curve_n, np.full(pad_tail, float(curve_n[-1]), dtype=np.float64)])
        else:
            curve = curve_n

        inv_factor = 1.0 / (2.0 ** (curve / 1200.0))
        t_of_x = np.empty(n_pad, dtype=np.float64)
        t_of_x[0] = 0.0
        t_of_x[1:] = np.cumsum(0.5 * (inv_factor[:-1] + inv_factor[1:]))
        total_res = max(win_size + 16, int(round(t_of_x[-1])))
        res_t = np.arange(total_res + 1, dtype=np.float64)
        x_at_res_t = np.interp(res_t, t_of_x, np.arange(n_pad, dtype=np.float64))
        # Catmull-Rom 4-point cubic spline interpolation preserves high-frequency vocal crispness
        idx1 = np.clip(np.floor(x_at_res_t).astype(np.int64), 0, n_pad - 1)
        t = (x_at_res_t - idx1).astype(np.float32)
        idx0 = np.clip(idx1 - 1, 0, n_pad - 1)
        idx2 = np.clip(idx1 + 1, 0, n_pad - 1)
        idx3 = np.clip(idx1 + 2, 0, n_pad - 1)
        p0, p1, p2, p3 = padded[idx0], padded[idx1], padded[idx2], padded[idx3]
        t2 = t * t
        t3 = t2 * t
        resampled = (
            0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
        ).astype(np.float32)

        window = np.hanning(win_size).astype(np.float32)
        output = np.zeros(n + win_size, dtype=np.float32)
        weights = np.zeros(n + win_size, dtype=np.float32)

        search_range = int(0.005 * sample_rate)
        sliding = getattr(np.lib.stride_tricks, 'sliding_window_view', None)
        res_len = len(resampled)
        out_pos = 0

        while out_pos < n:
            nom_in = int(round(t_of_x[min(out_pos, n_pad - 1)]))
            if nom_in + win_size > res_len:
                break
            best_pos = nom_in
            low = max(0, nom_in - search_range)
            high = min(res_len - win_size, nom_in + search_range)
            if out_pos > 0 and high > low + 4:
                ref = output[out_pos:out_pos + win_size]
                if sliding is not None:
                    cands = sliding(resampled[low:high + win_size], win_size)[::2]
                    if len(cands):
                        corrs = cands @ ref
                        best_pos = low + int(np.argmax(corrs)) * 2
                else:
                    best_corr = -1e9
                    for pos in range(low, high + 1, 2):
                        corr = float(np.dot(ref, resampled[pos:pos + win_size]))
                        if corr > best_corr:
                            best_corr = corr
                            best_pos = pos

            output[out_pos:out_pos + win_size] += resampled[best_pos:best_pos + win_size] * window
            weights[out_pos:out_pos + win_size] += window
            out_pos += hop_out

        weights = np.maximum(weights[:n], 1e-4)
        return (output[:n] / weights).astype(np.float32)

    @staticmethod
    def trim_silence(
        samples: np.ndarray,
        sample_rate: int,
        threshold: float = 0.0045,
        head_ms: int = 16,
        tail_ms: int = 24,
    ) -> np.ndarray:
        """Removes excess VITS/ONNX leading and trailing dead air while preserving natural consonant attacks and releases."""
        if len(samples) < int(sample_rate * 0.12):
            return samples
        win = max(64, int(0.010 * sample_rate))
        abs_s = np.abs(samples)
        active = np.where(abs_s > threshold)[0]
        if len(active) < 16:
            return samples
        head_pad = int(head_ms * sample_rate / 1000.0)
        tail_pad = int(tail_ms * sample_rate / 1000.0)
        start = max(0, int(active[0]) - head_pad)
        end = min(len(samples), int(active[-1]) + tail_pad + win // 2)
        if end - start < int(sample_rate * 0.06):
            return samples
        return samples[start:end].copy()

    @classmethod
    def apply_vocal_warmth_eq(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        mood: str = 'neutral',
        engine: str = 'piper',
        voice_id: str = '',
    ) -> np.ndarray:
        """Cascaded Audio EQ Cookbook biquad filters evaluated in pure NumPy FFT.

        For Piper VITS (`engine='piper'`), reshapes chest fundamental (+3.3 dB @ 155 Hz),
        tames boxy midrange (-2.2 dB @ 470 Hz) and metallic nasal peak (-3.3 dB @ 1850 Hz)
        to align with the user's measured reference voice envelope.
        For MOSS (`engine='moss'`), applies light mastering polish only.
        """
        n = len(samples)
        if n < 128:
            return samples

        try:
            if engine == 'moss':
                if mood == 'serious':
                    stages = [
                        cls.biquad_peaking(1.1, 165.0, 0.9, sample_rate),
                        cls.biquad_peaking(-1.4, 4200.0, 1.2, sample_rate),
                    ]
                elif mood in ('affectionate', 'reflective'):
                    stages = [
                        cls.biquad_peaking(1.0, 185.0, 0.95, sample_rate),
                        cls.biquad_peaking(-1.3, 4000.0, 1.2, sample_rate),
                    ]
                elif mood in ('analytical', 'excited', 'question', 'intro'):
                    stages = [
                        cls.biquad_peaking(0.7, 210.0, 1.0, sample_rate),
                        cls.biquad_peaking(0.9, 2400.0, 1.1, sample_rate),
                        cls.biquad_peaking(-0.8, 5200.0, 1.3, sample_rate),
                    ]
                else:
                    stages = [
                        cls.biquad_peaking(0.7, 175.0, 0.95, sample_rate),
                        cls.biquad_peaking(-0.9, 4600.0, 1.3, sample_rate),
                    ]
            else:
                # Register-matched transparent spectral polish for all Piper ONNX voices
                reg = cls.resolve_voice_register(voice_id)
                chest_hz = 128.0 if reg == 'male_deep' else 142.0 if reg == 'male_agile' else 165.0
                chest_db = 2.1 if reg.startswith('male') else 1.8
                stages = [
                    cls.biquad_peaking(chest_db, chest_hz, 0.85, sample_rate),
                    cls.biquad_peaking(-1.5, 480.0, 1.05, sample_rate),
                    cls.biquad_peaking(-1.3, 1880.0, 0.90, sample_rate),
                    cls.biquad_peaking(-0.6, 4200.0, 1.15, sample_rate),
                ]
                if mood == 'serious':
                    stages.extend([
                        cls.biquad_peaking(0.9, 150.0, 0.90, sample_rate),
                        cls.biquad_peaking(-1.0, 3600.0, 1.20, sample_rate),
                    ])
                elif mood == 'analytical':
                    stages.append(cls.biquad_peaking(0.9, 2500.0, 1.20, sample_rate))
                elif mood == 'affectionate':
                    stages.extend([
                        cls.biquad_peaking(0.7, 180.0, 0.95, sample_rate),
                        cls.biquad_peaking(-1.1, 3500.0, 1.15, sample_rate),
                    ])
                elif mood == 'reflective':
                    stages.append(cls.biquad_peaking(-0.8, 3600.0, 1.20, sample_rate))
                elif mood in ('intro', 'question', 'excited'):
                    stages.append(cls.biquad_peaking(1.0, 2450.0, 1.10, sample_rate))

            n_fft = _next_pow2(n)
            w = (2.0 * np.pi / float(sample_rate)) * np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            z1 = np.exp(-1j * w)
            z2 = z1 * z1
            H = np.ones_like(z1, dtype=np.complex128)
            for b, a in stages:
                H *= (b[0] + b[1] * z1 + b[2] * z2) / (a[0] + a[1] * z1 + a[2] * z2)
            filtered = np.fft.irfft(np.fft.rfft(samples, n=n_fft) * H, n=n_fft)[:n].astype(np.float32)
            peak = float(np.max(np.abs(filtered))) if len(filtered) else 0.0
            if peak > 0.92:
                filtered = np.tanh(filtered * (0.90 / peak)).astype(np.float32) * (peak if peak < 0.98 else 0.95)
            return filtered
        except Exception:
            return samples

    @classmethod
    def deess_dynamic(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        threshold_db: float = -24.0,
        max_cut_db: float = 4.5,
    ) -> np.ndarray:
        """Pure-NumPy split-band dynamic de-esser (5.2–9.0 kHz) with 12 ms envelope smoothing."""
        n = len(samples)
        if n < 256 or sample_rate < 16000:
            return samples
        try:
            n_fft = _next_pow2(n)
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            high_f = min(9000.0, sample_rate * 0.46)
            if high_f <= 5400.0:
                return samples
            # Smooth raised-cosine band window for 5.2 - high_f Hz
            band = np.clip((freqs - 4600.0) / 800.0, 0.0, 1.0) * np.clip((high_f + 700.0 - freqs) / 700.0, 0.0, 1.0)
            spec = np.fft.rfft(samples, n=n_fft)
            sib = np.fft.irfft(spec * band, n=n_fft)[:n].astype(np.float32)
            # Fast 12 ms boxcar RMS envelope
            win = max(16, int(0.012 * sample_rate))
            sq = sib * sib
            cs = np.concatenate([[0.0], np.cumsum(sq, dtype=np.float64)])
            lo = np.maximum(0, np.arange(n) - win // 2)
            hi = np.minimum(n, lo + win)
            env = np.sqrt(np.maximum(0.0, (cs[hi] - cs[lo]) / np.maximum(1, hi - lo))).astype(np.float32)
            thresh = float(10.0 ** (threshold_db / 20.0))
            min_gain = float(10.0 ** (-max_cut_db / 20.0))
            over = np.maximum(0.0, (env - thresh) / max(thresh, 1e-5))
            gain = np.clip(1.0 / (1.0 + over * 1.6), min_gain, 1.0).astype(np.float32)
            return (samples - sib * (1.0 - gain)).astype(np.float32)
        except Exception:
            return samples

    @staticmethod
    def apply_micro_room_presence(samples: np.ndarray, sample_rate: int, wet: float = 0.045) -> np.ndarray:
        """Warm early-reflection comb (4.8 ms + 8.3 ms, low-passed ~3.2 kHz) for physical proximity."""
        n = len(samples)
        d1 = int(0.0048 * sample_rate)
        d2 = int(0.0083 * sample_rate)
        if n <= d2 + 16 or wet <= 0.0:
            return samples
        try:
            ref = np.zeros(n, dtype=np.float32)
            ref[d1:] += 0.65 * samples[:-d1]
            ref[d2:] -= 0.35 * samples[:-d2]
            # 1-pole low-pass at ~3.2 kHz so reflections stay warm and natural
            alpha = float(np.clip((2.0 * np.pi * 3200.0) / (2.0 * np.pi * 3200.0 + sample_rate), 0.05, 0.95))
            n_fft = _next_pow2(n)
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            lp = 1.0 / (1.0 + (freqs / 3200.0) ** 2)
            ref = np.fft.irfft(np.fft.rfft(ref, n=n_fft) * lp, n=n_fft)[:n].astype(np.float32)
            _ = alpha
            return ((1.0 - wet) * samples + wet * ref).astype(np.float32)
        except Exception:
            return samples

    @staticmethod
    def normalize_loudness(
        samples: np.ndarray,
        target_rms: float = 0.135,
        peak_ceiling: float = 0.92,
    ) -> np.ndarray:
        """Active-speech RMS loudness leveling with soft-knee tanh ceiling."""
        if len(samples) < 64:
            return samples
        active = samples[np.abs(samples) > 0.01]
        if len(active) < 32:
            return samples
        cur_rms = float(np.sqrt(np.mean(active.astype(np.float64) ** 2)))
        if cur_rms < 1e-4:
            return samples
        gain = float(np.clip(target_rms / cur_rms, 0.55, 1.85))
        out = (samples * gain).astype(np.float32)
        peak = float(np.max(np.abs(out)))
        if peak > peak_ceiling:
            out = (np.tanh(out / peak_ceiling) * peak_ceiling).astype(np.float32)
        return out

    @staticmethod
    def create_comfort_pause(duration_ms: int, sample_rate: int) -> np.ndarray:
        """Natural comfort ambience floor (-68 dBFS) to prevent abrupt silence dropouts."""
        n = int(duration_ms * sample_rate / 1000.0)
        if n <= 0:
            return np.zeros(0, dtype=np.float32)
        return np.random.normal(0.0, 5e-5, n).astype(np.float32)

    @staticmethod
    def create_natural_breath_pause(duration_ms: int, sample_rate: int, breath: bool = False) -> np.ndarray:
        """Pink-filtered room ambience (-62 dBFS) with optional soft inhalation contour."""
        n = int(duration_ms * sample_rate / 1000.0)
        if n <= 0:
            return np.zeros(0, dtype=np.float32)
        rng = np.random.default_rng()
        white = rng.standard_normal(n).astype(np.float32)
        if n >= 64:
            n_fft = _next_pow2(n)
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            # Gentle 1/sqrt(f) pink weighting rolled off smoothly
            pink_h = 1.0 / np.sqrt(np.maximum(freqs, 60.0) / 250.0)
            pink_h[0] = 0.0
            ambience = np.fft.irfft(np.fft.rfft(white, n=n_fft) * pink_h, n=n_fft)[:n].astype(np.float32)
            rms = float(np.sqrt(np.mean(ambience ** 2))) + 1e-8
            ambience = ambience * (0.00079 / rms)  # ~ -62 dBFS
        else:
            ambience = white * 0.0003
        if breath and duration_ms >= 180 and n >= int(0.16 * sample_rate):
            b_len = min(int(0.125 * sample_rate), int(n * 0.65))
            b_start = max(0, (n - b_len) // 2)
            b_raw = rng.standard_normal(b_len).astype(np.float32)
            n_fft = _next_pow2(b_len)
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            bp = np.clip((freqs - 500.0) / 250.0, 0.0, 1.0) * np.clip((2400.0 - freqs) / 400.0, 0.0, 1.0)
            b_filt = np.fft.irfft(np.fft.rfft(b_raw, n=n_fft) * bp, n=n_fft)[:b_len].astype(np.float32)
            b_rms = float(np.sqrt(np.mean(b_filt ** 2))) + 1e-8
            env = np.hanning(b_len).astype(np.float32)
            # Peak around -48 dBFS (0.004) — ultra-subtle natural cue, never distracting
            ambience[b_start:b_start + b_len] += b_filt * (0.004 / b_rms) * env
        return ambience

    @classmethod
    def master_moss_chunk_pcm(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        voice_id: str = '',
        mood: str = 'neutral',
        is_first: bool = False,
        is_last: bool = False,
    ) -> np.ndarray:
        """Streaming-safe acoustic mastering for all MOSS voices (delegates to StreamingMossMaster)."""
        master = StreamingMossMaster(sample_rate, voice_id=voice_id, mood=mood)
        return master.process(samples, is_first=is_first, is_last=is_last)

    @classmethod
    def _syllabic_stress_envelope(cls, samples: np.ndarray, sample_rate: int) -> np.ndarray:
        """Extracts zero-phase 1.2-5.5 Hz syllabic stress modulation envelope in [-1, 1]."""
        n = len(samples)
        if n < 256:
            return np.zeros(n, dtype=np.float32)
        env = np.abs(samples).astype(np.float32)
        n_fft = _next_pow2(n)
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
        spec = np.fft.rfft(env, n=n_fft)
        # Smooth band-pass between 1.0 Hz and 5.5 Hz (human syllable stress rate)
        low_cut = 1.0 / (1.0 + (1.0 / np.maximum(freqs, 1e-3)) ** 4)
        high_cut = 1.0 / (1.0 + (freqs / 5.5) ** 4)
        mod = np.fft.irfft(spec * low_cut * high_cut, n=n_fft)[:n].astype(np.float32)
        scale = float(np.percentile(np.abs(mod), 92)) if n > 0 else 0.0
        if scale > 1e-4:
            mod = np.tanh(mod / (scale * 1.15)).astype(np.float32)
        else:
            mod = np.zeros(n, dtype=np.float32)
        return mod

    @classmethod
    def apply_natural_intonation_warp(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        mood: str = 'neutral',
        base_cents: float = 0.0,
        u_start: float = 0.0,
        u_end: float = 1.0,
        syl_mod: np.ndarray | None = None,
    ) -> np.ndarray:
        """Single-voice phase-coherent cubic Catmull-Rom prosodic pitch & cadence warp.

        Couples phrase-level intonation contours (question rise, attack peak,
        declarative declination + prepausal lengthening) with syllabic stress
        micro-inflection without WSOLA overlap-add windowing artifacts.
        """
        n = len(samples)
        if n < int(sample_rate * 0.10):
            return samples

        u = np.linspace(float(u_start), float(u_end), n, dtype=np.float64)
        pts_u, pts_dc = ProsodyAnalyzer.MOOD_CONTOURS.get(mood, ProsodyAnalyzer.MOOD_CONTOURS['neutral'])
        macro_cents = np.interp(u, pts_u, pts_dc)

        if syl_mod is None or len(syl_mod) != n:
            syl_mod = cls._syllabic_stress_envelope(samples, sample_rate)
        syl_cents = 16.0 * syl_mod.astype(np.float64)

        total_cents = np.clip(base_cents + macro_cents + syl_cents, -58.0, 58.0)
        inst_rate = 2.0 ** (total_cents / 1200.0)

        # Cumulative source phase trajectory tau(k)
        t_of_x = np.empty(n, dtype=np.float64)
        t_of_x[0] = 0.0
        t_of_x[1:] = np.cumsum(0.5 * (1.0 / inst_rate[:-1] + 1.0 / inst_rate[1:]))
        out_len = max(64, int(round(t_of_x[-1])))
        out_grid = np.linspace(0.0, t_of_x[-1], out_len, dtype=np.float64)
        src_pos = np.interp(out_grid, t_of_x, np.arange(n, dtype=np.float64))

        idx1 = np.clip(np.floor(src_pos).astype(np.int64), 0, n - 1)
        t = (src_pos - idx1).astype(np.float32)
        idx0 = np.clip(idx1 - 1, 0, n - 1)
        idx2 = np.clip(idx1 + 1, 0, n - 1)
        idx3 = np.clip(idx1 + 2, 0, n - 1)
        p0, p1, p2, p3 = samples[idx0], samples[idx1], samples[idx2], samples[idx3]
        t2 = t * t
        t3 = t2 * t
        warped = (
            0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
        ).astype(np.float32)
        return warped

    @classmethod
    def apply_dynamic_timbre_contour(
        cls,
        samples: np.ndarray,
        sample_rate: int,
        mood: str = 'neutral',
        u_start: float = 0.0,
        u_end: float = 1.0,
        syl_mod: np.ndarray | None = None,
    ) -> np.ndarray:
        """Modulates vocal timbre (chest warmth vs upper-harmonic projection) and micro-dynamics."""
        n = len(samples)
        if n < 256:
            return samples
        try:
            u = np.linspace(float(u_start), float(u_end), n, dtype=np.float32)
            pts_u, pts_dc = ProsodyAnalyzer.MOOD_CONTOURS.get(mood, ProsodyAnalyzer.MOOD_CONTOURS['neutral'])
            macro_norm = (np.interp(u, pts_u, pts_dc) / 80.0).astype(np.float32)
            if syl_mod is None or len(syl_mod) != n:
                syl_mod = cls._syllabic_stress_envelope(samples, sample_rate)
            expr = np.clip(0.55 * syl_mod + 0.45 * macro_norm, -1.0, 1.0)

            n_fft = _next_pow2(n)
            w = (2.0 * np.pi / float(sample_rate)) * np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))
            z1 = np.exp(-1j * w)
            z2 = z1 * z1
            spec = np.fft.rfft(samples, n=n_fft)

            # Projected upper-mid presence filter (+3.4 dB @ 2450 Hz) for stressed/rising zones
            b_p, a_p = cls.biquad_peaking(3.4, 2450.0, 0.95, sample_rate)
            H_pres = (b_p[0] + b_p[1] * z1 + b_p[2] * z2) / (a_p[0] + a_p[1] * z1 + a_p[2] * z2)
            pres_sig = np.fft.irfft(spec * H_pres, n=n_fft)[:n].astype(np.float32)

            # Warm chest resonance filter (+3.2 dB @ 175 Hz, -2.0 dB @ 3100 Hz) for falling/intimate zones
            b_c1, a_c1 = cls.biquad_peaking(3.2, 175.0, 0.85, sample_rate)
            b_c2, a_c2 = cls.biquad_peaking(-2.0, 3100.0, 1.05, sample_rate)
            H_chest = (
                ((b_c1[0] + b_c1[1] * z1 + b_c1[2] * z2) / (a_c1[0] + a_c1[1] * z1 + a_c1[2] * z2))
                * ((b_c2[0] + b_c2[1] * z1 + b_c2[2] * z2) / (a_c2[0] + a_c2[1] * z1 + a_c2[2] * z2))
            )
            chest_sig = np.fft.irfft(spec * H_chest, n=n_fft)[:n].astype(np.float32)

            pos_w = np.maximum(0.0, expr) * 0.55
            neg_w = np.maximum(0.0, -expr) * 0.55
            base_w = 1.0 - pos_w - neg_w
            blended = base_w * samples + pos_w * pres_sig + neg_w * chest_sig

            # Subtle human breath-pressure micro-dynamics (+0.7 dB on stress, -0.9 dB on cadence tail)
            dyn_gain = 1.0 + 0.085 * expr
            return (blended * dyn_gain).astype(np.float32)
        except Exception:
            return samples

    @classmethod
    def process_clause_pcm(cls, samples: np.ndarray, sample_rate: int, clause: ProsodyClause, voice_id: str = '') -> np.ndarray:
        # 1. Trim VITS boundary dead air while preserving natural consonant attacks and releases
        samples = cls.trim_silence(samples, sample_rate, threshold=0.0040, head_ms=18, tail_ms=28)

        # Compute syllabic stress envelope once and reuse across pitch warp & timbre contour
        syl_mod = cls._syllabic_stress_envelope(samples, sample_rate)

        # 2. Phase-coherent human intonation contour + syllabic stress pitch inflection
        samples = cls.apply_natural_intonation_warp(
            samples, sample_rate, mood=clause.mood, base_cents=clause.pitch_cents, syl_mod=syl_mod
        )

        # 3. Dynamic vocal timbre modulation (projected presence on peaks, warm chest on cadences)
        samples = cls.apply_dynamic_timbre_contour(samples, sample_rate, mood=clause.mood, syl_mod=syl_mod)

        # 4. Volume contour
        if abs(clause.volume - 1.0) >= 0.02:
            samples = samples * clause.volume

        # 5. Register-matched vocal warmth EQ
        samples = cls.apply_vocal_warmth_eq(samples, sample_rate, mood=clause.mood, engine='piper', voice_id=voice_id)

        # 6. Dynamic split-band de-esser + subtle physical room proximity
        samples = cls.deess_dynamic(samples, sample_rate, threshold_db=-24.0, max_cut_db=4.2)
        samples = cls.apply_micro_room_presence(samples, sample_rate, wet=0.045)

        # 7. Active-speech loudness normalization across all voices (-17.4 dBFS)
        samples = cls.normalize_loudness(samples, target_rms=0.135, peak_ceiling=0.92)

        # 8. Clean boundary transitions: 2 ms micro anti-click attack (preserves plosive bursts)
        # and 18 ms smooth cadence release
        attack_len = min(len(samples) // 6, int(0.002 * sample_rate))
        if attack_len > 0:
            attack_fade = 0.5 * (1.0 - np.cos(np.pi * np.arange(attack_len, dtype=np.float32) / attack_len))
            samples[:attack_len] *= attack_fade
        release_len = min(len(samples) // 4, int(0.018 * sample_rate))
        if release_len > 0:
            release_fade = 0.5 * (1.0 - np.cos(np.pi * np.arange(release_len, dtype=np.float32) / release_len))
            samples[-release_len:] *= release_fade[::-1]

        return samples


class StreamingMossMaster:
    """Stateful overlap-save causal mastering chain for gapless MOSS PCM streaming.

    Eliminates packet-seam clicks, circular pre-ringing, and per-packet gain jumps by
    carrying exact FIR filter history, phase-aligned de-esser delay, and moving-RMS
    envelope across consecutive streaming packets.
    """

    def __init__(self, sample_rate: int, voice_id: str = '', mood: str = 'neutral'):
        self.sample_rate = int(sample_rate)
        self.reg = HumanizerDSP.resolve_voice_register(voice_id)

        stages = [HumanizerDSP.biquad_highpass(65.0, 0.70710678, self.sample_rate)]
        if self.reg == 'male_deep':
            stages.extend([
                HumanizerDSP.biquad_peaking(1.2, 125.0, 0.85, self.sample_rate),
                HumanizerDSP.biquad_peaking(0.7, 2000.0, 1.05, self.sample_rate),
                HumanizerDSP.biquad_peaking(-1.1, 3850.0, 1.25, self.sample_rate),
            ])
        elif self.reg == 'male_agile':
            stages.extend([
                HumanizerDSP.biquad_peaking(1.0, 140.0, 0.90, self.sample_rate),
                HumanizerDSP.biquad_peaking(0.8, 2200.0, 1.05, self.sample_rate),
                HumanizerDSP.biquad_peaking(-1.0, 3950.0, 1.25, self.sample_rate),
            ])
        elif self.reg == 'female_bright':
            stages.extend([
                HumanizerDSP.biquad_peaking(0.8, 185.0, 0.95, self.sample_rate),
                HumanizerDSP.biquad_peaking(0.6, 2300.0, 1.10, self.sample_rate),
                HumanizerDSP.biquad_peaking(-1.2, 4100.0, 1.25, self.sample_rate),
            ])
        else:
            stages.extend([
                HumanizerDSP.biquad_peaking(1.0, 165.0, 0.90, self.sample_rate),
                HumanizerDSP.biquad_peaking(0.7, 2100.0, 1.05, self.sample_rate),
                HumanizerDSP.biquad_peaking(-1.0, 3900.0, 1.25, self.sample_rate),
            ])
        if mood == 'serious':
            stages.append(HumanizerDSP.biquad_peaking(
                0.6, 150.0 if self.reg.startswith('female') else 120.0, 0.95, self.sample_rate
            ))
        elif mood in ('affectionate', 'reflective'):
            stages.append(HumanizerDSP.biquad_peaking(-0.7, 3600.0, 1.2, self.sample_rate))

        n_ir = 4096
        m_eq = 2048 if self.sample_rate >= 40000 else 1024
        freqs = np.fft.rfftfreq(n_ir, d=1.0 / float(self.sample_rate))
        w = (2.0 * np.pi / float(self.sample_rate)) * freqs
        z1 = np.exp(-1j * w)
        z2 = z1 * z1
        H = np.ones_like(z1, dtype=np.complex128)
        for b, a in stages:
            H *= (b[0] + b[1] * z1 + b[2] * z2) / (a[0] + a[1] * z1 + a[2] * z2)
        h_eq = np.fft.irfft(H, n=n_ir)[:m_eq].astype(np.float32)
        taper = min(128, m_eq)
        h_eq[-taper:] *= (0.5 * (1.0 + np.cos(np.pi * np.arange(taper, dtype=np.float32) / taper)))
        self._m_eq = m_eq
        self._h_eq = h_eq
        self._prev_eq = np.zeros(m_eq - 1, dtype=np.float32)
        self._eq_fft_cache: dict[int, np.ndarray] = {}

        # Linear-phase symmetric FIR bandpass de-esser with phase-aligned main path delay
        self._deess_enabled = False
        self._m_sib = 0
        self._delay = 0
        self._h_sib = np.zeros(0, dtype=np.float32)
        self._prev_sib = np.zeros(0, dtype=np.float32)
        self._prev_delay = np.zeros(0, dtype=np.float32)
        self._sib_fft_cache: dict[int, np.ndarray] = {}
        self._env_win = max(16, int(0.012 * self.sample_rate))
        self._prev_sib_sq = np.zeros(self._env_win - 1, dtype=np.float64)
        self._deess_thresh = float(10.0 ** (-24.0 / 20.0))
        self._deess_min_gain = float(10.0 ** (-3.2 / 20.0))

        if self.sample_rate >= 16000:
            high_f = min(9000.0, self.sample_rate * 0.46)
            if high_f > 5400.0:
                m_sib = 257 if self.sample_rate >= 40000 else 129
                delay = m_sib // 2
                n_bp = 1024
                bp_freqs = np.fft.rfftfreq(n_bp, d=1.0 / float(self.sample_rate))
                band = (
                    np.clip((bp_freqs - 4600.0) / 800.0, 0.0, 1.0)
                    * np.clip((high_f + 700.0 - bp_freqs) / 700.0, 0.0, 1.0)
                )
                w_bp = (2.0 * np.pi / float(self.sample_rate)) * bp_freqs
                H_sib = band * np.exp(-1j * w_bp * delay)
                h_sib = np.fft.irfft(H_sib, n=n_bp)[:m_sib].astype(np.float32)
                h_sib *= np.hanning(m_sib).astype(np.float32)
                self._deess_enabled = True
                self._m_sib = m_sib
                self._delay = delay
                self._h_sib = h_sib
                self._prev_sib = np.zeros(m_sib - 1, dtype=np.float32)
                self._prev_delay = np.zeros(delay, dtype=np.float32)

    @staticmethod
    def _soft_limit(x: np.ndarray, knee: float = 0.80, ceiling: float = 0.93) -> np.ndarray:
        abs_x = np.abs(x)
        if not np.any(abs_x > knee):
            return x
        h = ceiling - knee
        out = x.copy()
        mask = abs_x > knee
        over = abs_x[mask] - knee
        out[mask] = np.sign(x[mask]) * (knee + h * np.tanh(over / h))
        return out.astype(np.float32, copy=False)

    def _convolve_overlap_save(
        self,
        arr: np.ndarray,
        h: np.ndarray,
        m: int,
        prev: np.ndarray,
        cache: dict[int, np.ndarray],
    ) -> tuple[np.ndarray, np.ndarray]:
        n = len(arr)
        buf = np.concatenate([prev, arr])
        n_fft = _next_pow2(len(buf))
        h_fft = cache.get(n_fft)
        if h_fft is None:
            h_fft = np.fft.rfft(h, n=n_fft)
            cache[n_fft] = h_fft
        y = np.fft.irfft(np.fft.rfft(buf, n=n_fft) * h_fft, n=n_fft)[m - 1 : m - 1 + n].astype(np.float32)
        next_prev = buf[-(m - 1):].copy()
        return y, next_prev

    def process(self, samples: np.ndarray, is_first: bool = False, is_last: bool = False) -> np.ndarray:
        arr = np.ascontiguousarray(samples, dtype=np.float32)
        n = len(arr)
        if n == 0:
            return arr

        y, self._prev_eq = self._convolve_overlap_save(
            arr, self._h_eq, self._m_eq, self._prev_eq, self._eq_fft_cache
        )

        if self._deess_enabled:
            sib, self._prev_sib = self._convolve_overlap_save(
                y, self._h_sib, self._m_sib, self._prev_sib, self._sib_fft_cache
            )
            y_full = np.concatenate([self._prev_delay, y])
            y_aligned = y_full[:n]
            self._prev_delay = y_full[-self._delay:].copy()

            w = self._env_win
            sq_buf = np.concatenate([self._prev_sib_sq, (sib * sib).astype(np.float64)])
            cs = np.concatenate([[0.0], np.cumsum(sq_buf)])
            win_sum = cs[w : w + n] - cs[0 : n]
            env = np.sqrt(np.maximum(0.0, win_sum / float(w))).astype(np.float32)
            self._prev_sib_sq = sq_buf[-(w - 1):].copy()

            over = np.maximum(0.0, (env - self._deess_thresh) / max(self._deess_thresh, 1e-5))
            gain = np.clip(1.0 / (1.0 + over * 1.6), self._deess_min_gain, 1.0).astype(np.float32)
            out = y_aligned - sib * (1.0 - gain)
        else:
            out = y

        out = self._soft_limit(out, knee=0.80, ceiling=0.93)

        if is_first and n > 32:
            fade_in = min(int(0.0015 * self.sample_rate), n // 2)
            if fade_in > 0:
                out = out.copy()
                out[:fade_in] *= 0.5 * (1.0 - np.cos(np.pi * np.arange(fade_in, dtype=np.float32) / fade_in))
        if is_last and n > 64:
            fade_out = min(int(0.015 * self.sample_rate), n // 2)
            if fade_out > 0:
                out = out.copy()
                out[-fade_out:] *= 0.5 * (1.0 + np.cos(np.pi * np.arange(fade_out, dtype=np.float32) / fade_out))
        return out.astype(np.float32, copy=False)

    def flush_tail(self) -> np.ndarray:
        if self._delay <= 0 or len(self._prev_delay) == 0:
            return np.zeros(0, dtype=np.float32)
        tail = self._soft_limit(self._prev_delay.copy(), knee=0.80, ceiling=0.93)
        self._prev_delay = np.zeros(self._delay, dtype=np.float32)
        tlen = len(tail)
        if tlen > 1:
            tail *= 0.5 * (1.0 + np.cos(np.pi * np.arange(tlen, dtype=np.float32) / (tlen - 1)))
        elif tlen == 1:
            tail[0] = 0.0
        return tail.astype(np.float32, copy=False)
