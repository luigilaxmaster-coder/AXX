"""Dominican Spanish ASR lexicon, safe normalization, and local/cloud alternatives matrix.

Lightweight, zero-dependency, idempotent normalization tailored to Dominican Spanish
expressions and AXX ecosystem names while keeping standard Spanish completely intact.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import re
from typing import Any

from . import dictation_models

DOMINICAN_VOICE_CONTEXT = (
    'Axx, Axxmorcito, DIVE, SkyDive, Spaces, FORGE, SCOUT, SENTINEL, ATLAS, Piper, MOSS, Spotify, '
    'Google Chrome, Antigravity, Obsidian, Blender, FreeCAD, GitHub, Figma, Notion, Excel, '
    'Calculadora, YouTube, WhatsApp, ChatGPT, Claude, Visual Studio Code, OpenCode. '
    'Español dominicano natural: qué lo qué, klk, un chin, bájale un chin, súbele un chin, '
    'qué tú crees de esto, mira eso, hazlo de nuevo, no el otro, dale eso a FORGE, '
    'espera déjame explicarte, sigue con lo que estabas haciendo, pa\', tá bien, espérate, '
    'ábreme Spotify, ciérrame Chrome, cámbiame de pestaña, baja un chin, sube un chin, '
    'pulsa el cinco, pulsa el siete, borra todo, dale enter, '
    'para un segundo, revisa mis notas en Obsidian, abre Antigravity, Okay, vamos a ponernos serios.'
)

# Ambiguity-safe corrections ordered from specific multi-word phrases to single tokens.
DOMINICAN_CORRECTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'\baxx?\s*morcito\b', re.IGNORECASE), 'Axxmorcito'),
    (re.compile(r'\b(?:forch|forje|forsch)\b', re.IGNORECASE), 'FORGE'),
    (re.compile(r'\b(?:escaut|escautt|scaut)\b', re.IGNORECASE), 'SCOUT'),
    (re.compile(r'\b(?:b[aá]jale|b[aá]hale|s[uú]bele)\s+(?:on|un)\s+(?:tin|chin)\b', re.IGNORECASE),
     lambda m: ('bájale' if m.group(0).lower().startswith('b') else 'súbele') + ' un chin'),
    (re.compile(r'\b(?:a\s*x\s*x|a\s*ex\s*ex|aks|ax)\b(?=\s*[,.:!?]|\s+(?:abre|ábreme|cierra|ciérrame|busca|revisa|para|baja|sube|dime|ayúdame|estás|por))', re.IGNORECASE), 'Axx'),
    (re.compile(r'\babre\s+mest\b[,]?', re.IGNORECASE), 'ábreme'),
    (re.compile(r'\b(?:abre\s*me|abreme)\b', re.IGNORECASE), 'ábreme'),
    # «Habré Chrome» is «abre Chrome»; «habré terminado» stays untouched.
    (re.compile(r'^(\W*)habré\b(?!\s+(?:de|\w+(?:ado|ido|ído)|hecho|dicho|visto|puesto|escrito|abierto|vuelto|sido)\b)', re.IGNORECASE), r'\1abre'),
    (re.compile(r'\b(?:espotifai|espotify|spotifai|spotifay|spotifi|potifi|potifí|potify|potifay|espotifi|espotifay|espotifí)\b', re.IGNORECASE), 'Spotify'),
    (re.compile(r'\b(?:anti[\s-]*gravity|antigravety|anti[\s-]*gráviti|antigráviti|antigraviti)\b', re.IGNORECASE), 'Antigravity'),
    (re.compile(r'\b(?:crome|croncil|cronchil|chorome|chorme)\b', re.IGNORECASE), 'Chrome'),
    (re.compile(r'\b(?:git[\s-]*hub|gít[\s-]*jab|git[\s-]*jab)\b', re.IGNORECASE), 'GitHub'),
    (re.compile(r'\bblénder\b', re.IGNORECASE), 'Blender'),
    (re.compile(r'\b(?:free[\s-]*cad|fricad)\b', re.IGNORECASE), 'FreeCAD'),
    (re.compile(r'\b(en|abre|ábreme|vault)\s+obsidiana\b', re.IGNORECASE), r'\1 Obsidian'),
    (re.compile(r'\b(?:encierva|encierba)\b', re.IGNORECASE), 'encierra'),
    (re.compile(r'\ben\s+cierra\s+(?:me|mi)\b', re.IGNORECASE), 'encierra mi'),
    (re.compile(r'\ben\s+(?:xiaomi|xiomi|siao\s*mi)\s+chrome\b', re.IGNORECASE), 'encierra mi Chrome'),
    (re.compile(r'\b(baja|baca|bata|bara|baya|sube|subi|supe|espera|espérate|para)\s+(?:on|un)\s+(?:tin|chin|(?:fin|sin)(?=\s*(?:[,.;:!?]|$)))\b', re.IGNORECASE),
     lambda m: (lambda raw, norm: (norm[0].upper() + norm[1:] if raw[0].isupper() else norm) + ' un chin')(
         m.group(1),
         'baja' if m.group(1).lower() in ('baca', 'bata', 'bara', 'baya') else ('sube' if m.group(1).lower() in ('subi', 'supe') else m.group(1).lower()),
     )),
    (re.compile(r'(?:^\W*que\s+lo\s+que(?=\s*(?:[,.;:!?]|$))|\bke\s+lo\s+ke\b|\bk\s*l\s*k\b)', re.IGNORECASE), 'qué lo qué'),
    (re.compile(r'\bta\s+bien\b', re.IGNORECASE), 'tá bien'),
    (re.compile(r'\b(?:yutub|yutu|youtub)\b', re.IGNORECASE), 'YouTube'),
    (re.compile(r'\b(?:guasap|wasap|watsap)\b', re.IGNORECASE), 'WhatsApp'),
    (re.compile(r'\b(?:chat\s*ge\s*pe\s*te|chat\s*gpt|chat\s+(?:hepat|jepet|yipiti|ye\s*pe\s*te))\b', re.IGNORECASE), 'ChatGPT'),
    (re.compile(r'\b(?:cloude|clode)\b', re.IGNORECASE), 'Claude'),
    (re.compile(r'\b(?:dalenta|dale\s+enta|dale\s+entra)(?=[\s.!?,]*$)', re.IGNORECASE), 'dale enter'),
    (re.compile(r'\b(?:vola|bola)(?=\s+(?:todo|eso|esto)\b)', re.IGNORECASE), 'borra'),
    (re.compile(r'\bcomo\s+est[aá]\s+soy\b', re.IGNORECASE), 'cómo estás hoy'),
    (re.compile(r'\b(v)[eé]ntame(?=\s+(?:una\s+historia|un\s+cuento|algo|eso|qu[eé])\b)', re.IGNORECASE),
     lambda m: 'Cuéntame' if m.group(1).isupper() else 'cuéntame'),
    (re.compile(r'\b(d)[ií]jame(?=\s+(?:por\s*qu[eé]|qu[eé]|c[oó]mo|cu[aá]l|cu[aá]ndo|d[oó]nde)\b)', re.IGNORECASE),
     lambda m: 'Dime' if m.group(1).isupper() else 'dime'),
    (re.compile(r'\b(?:okey|okei|ok)\s+vamos\s+a\s+ponernos\s+serios\b', re.IGNORECASE), 'Okay, vamos a ponernos serios'),
    # Capitalize leading word if lowered by replacement.
)


def normalize_dominican_transcript(text: str) -> str:
    """Apply safe, idempotent Dominican Spanish & AXX proper-noun normalization."""
    if not text:
        return text
    cleaned = re.sub(r'\s+', ' ', str(text)).strip()
    for pattern, replacement in DOMINICAN_CORRECTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    # Clean accidental doubled punctuation left by Whisper artifact removal.
    cleaned = re.sub(r'\s+([,.;:!?])', r'\1', cleaned)
    cleaned = re.sub(r',\s*,+', ', ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def evaluate_asr_alternatives(data_dir: Path | None = None) -> dict[str, Any]:
    """Return an honest, host-aware comparison matrix of ASR options for Dominican Spanish."""
    root = Path(data_dir) if data_dir else (Path(os.environ.get('LOCALAPPDATA') or str(Path.home())) / 'Axx')
    models_root = root / 'models'
    has_fw_pkg = bool(importlib.util.find_spec('faster_whisper'))
    has_cpp_bin = dictation_models.cpp_binary().is_file()

    def _fw_installed(size: str) -> bool:
        p = models_root / f'faster-whisper-{size}'
        return has_fw_pkg and all((p / f).is_file() for f in ('model.bin', 'tokenizer.json', 'config.json', 'vocabulary.txt'))

    def _gguf_installed(filename: str) -> bool:
        return has_cpp_bin and (models_root / 'dictation' / filename).is_file()

    catalog = [
        {
            'id': 'faster-whisper-base',
            'kind': 'local_cpu',
            'installed': _fw_installed('base'),
            'size_mb': 145,
            'license': 'MIT',
            'spanish_accent_quality': 'good_with_dominican_lexicon',
            'cpu_ram_profile': 'light (int8 CPU, ~0.95s load)',
            'latency_note': 'Fast local default; improved with DOMINICAN_VOICE_CONTEXT + lexicon.',
            'paid': False,
            'recommended_role': 'active_default',
        },
        {
            'id': 'canary-180m-flash',
            'kind': 'local_cpp_gguf',
            'installed': _gguf_installed('canary-180m-flash-Q8_0.gguf'),
            'cpp_binary_present': has_cpp_bin,
            'size_mb': 208,
            'license': 'CC-BY-4.0',
            'spanish_accent_quality': 'measured_below_whisper_base',
            'cpu_ram_profile': 'light (Q8_0 native C++)',
            'latency_note': 'Measured on 72 short Spanish orders: 32-39 exact against 51 of faster-whisper-base.',
            'paid': False,
            'recommended_role': 'dictation_only',
        },
        {
            'id': 'faster-whisper-small',
            'kind': 'local_cpu',
            'installed': _fw_installed('small'),
            'size_mb': 465,
            'license': 'MIT',
            'spanish_accent_quality': 'very_good_robust_accents',
            'cpu_ram_profile': 'medium (~2x base CPU latency)',
            'latency_note': 'Best drop-in Whisper upgrade if CPU latency stays <1.2s/utterance.',
            'paid': False,
            'recommended_role': 'quality_local_option',
        },
        {
            'id': 'parakeet-tdt-0.6b-v3',
            'kind': 'local_cpp_gguf',
            'installed': _gguf_installed('parakeet-tdt-0.6b-v3-Q8_0.gguf'),
            'cpp_binary_present': has_cpp_bin,
            'size_mb': 705,
            'license': 'CC-BY-4.0',
            'spanish_accent_quality': 'strong_multilingual_eu',
            'cpu_ram_profile': 'heavy (0.6B Q8_0)',
            'latency_note': 'High accuracy + auto language detection; heavy download & RAM.',
            'paid': False,
            'recommended_role': 'optional_heavy',
        },
        {
            'id': 'whisper-medium',
            'kind': 'local_cpp_gguf',
            'installed': _gguf_installed('whisper-medium-Q8_0.gguf'),
            'cpp_binary_present': has_cpp_bin,
            'size_mb': 793,
            'license': 'Apache-2.0',
            'spanish_accent_quality': 'excellent_accents',
            'cpu_ram_profile': 'heavy (793 MB Q8_0, slower CPU)',
            'latency_note': 'Better suited to offline dictation than live barge-in.',
            'paid': False,
            'recommended_role': 'dictation_only',
        },
        {
            'id': 'sensevoice',
            'kind': 'local_external',
            'installed': bool(importlib.util.find_spec('funasr')),
            'size_mb': 230,
            'license': 'MIT/ModelScope',
            'spanish_accent_quality': 'moderate_cjk_focused',
            'cpu_ram_profile': 'light',
            'latency_note': 'Strong for EN/ZH/JA/KO; weaker than Canary/Whisper on Dominican Spanish.',
            'paid': False,
            'recommended_role': 'not_recommended_for_es_do',
        },
        {
            'id': 'deepgram-nova-3',
            'kind': 'cloud_paid_opt_in',
            'installed': False,
            'size_mb': 0,
            'license': 'commercial_api',
            'spanish_accent_quality': 'excellent_realtime_es_caribbean',
            'cpu_ram_profile': 'minimal (cloud streaming)',
            'latency_note': 'Lowest latency (~180ms) if owner explicitly authorizes API key & billing.',
            'paid': True,
            'recommended_role': 'paid_cloud_optional',
        },
    ]
    return {
        'active_default': 'faster-whisper-base' if _fw_installed('base') else 'unavailable',
        'recommended_local_upgrade': None,  # nothing measured here hears short orders better than the default
        'downloads_triggered': 0,
        'cpp_binary_present': has_cpp_bin,
        'dominican_lexicon_active': True,
        'alternatives': catalog,
    }
