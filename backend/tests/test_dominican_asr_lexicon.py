"""Unit tests for Dominican Spanish ASR lexicon & alternatives matrix."""
from __future__ import annotations

from pathlib import Path

from backend.speech.dominican_asr_lexicon import (
    DOMINICAN_VOICE_CONTEXT,
    evaluate_asr_alternatives,
    normalize_dominican_transcript,
)


def test_dominican_mishearings_normalized():
    cases = [
        ('Hola Axx, abre MEST, Spotify.', 'ábreme'),
        ('Hola Axx, abre MEST, espotifai.', 'Spotify'),
        ('baja on tin el volumen', 'baja un chin'),
        ('sube on tin', 'sube un chin'),
        ('espera un tin', 'espera un chin'),
        ('abre anti gravity', 'Antigravity'),
        ('cierra chorome', 'Chrome'),
        ('revisa en obsidiana la nota', 'en Obsidian'),
        ('abre git hub', 'GitHub'),
        ('ke lo ke mi hermano', 'qué lo qué'),
        ('ta bien listo', 'tá bien'),
        ('abre free cad', 'FreeCAD'),
        ('habré Spotify', 'abre Spotify'),
        ('ax abre Spotify', 'Axx abre Spotify'),
    ]
    for raw, expected in cases:
        out = normalize_dominican_transcript(raw)
        assert expected in out, f'{raw!r} -> {out!r} (expected {expected!r})'


def test_normalization_is_idempotent():
    samples = [
        'Hola Axx, abre MEST, espotifai.',
        'baja on tin y abre anti gravity',
        'ke lo ke, ta bien, revisa en obsidiana',
        'Okay, vamos a ponernos serios con chorome',
    ]
    for s in samples:
        once = normalize_dominican_transcript(s)
        twice = normalize_dominican_transcript(once)
        assert twice == once


def test_no_false_positives_on_standard_spanish():
    assert normalize_dominican_transcript('habré terminado el informe') == 'habré terminado el informe'
    assert normalize_dominican_transcript('encontré una piedra de obsidiana') == 'encontré una piedra de obsidiana'
    for said in ('Busca un hotel para un fin de semana.', 'Para un sin techo es difícil.', 'Dime que lo que hiciste está bien.',
                 'Habré de irme ya', 'Una nota obsidiana es una piedra'):
        assert normalize_dominican_transcript(said) == said
    assert 'Axx' in DOMINICAN_VOICE_CONTEXT
    assert 'Antigravity' in DOMINICAN_VOICE_CONTEXT


def test_alternatives_matrix_is_honest_and_zero_download(tmp_path: Path):
    res = evaluate_asr_alternatives(data_dir=tmp_path)
    assert res['downloads_triggered'] == 0
    assert res['dominican_lexicon_active'] is True
    assert res['recommended_local_upgrade'] == 'canary-180m-flash'
    ids = {a['id'] for a in res['alternatives']}
    assert {'faster-whisper-base', 'canary-180m-flash', 'faster-whisper-small', 'parakeet-tdt-0.6b-v3', 'deepgram-nova-3'} <= ids
    dg = next(a for a in res['alternatives'] if a['id'] == 'deepgram-nova-3')
    assert dg['paid'] is True
    assert dg['installed'] is False
