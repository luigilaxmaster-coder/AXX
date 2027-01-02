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
    assert res['recommended_local_upgrade'] is None
    ids = {a['id'] for a in res['alternatives']}
    assert {'faster-whisper-base', 'canary-180m-flash', 'faster-whisper-small', 'parakeet-tdt-0.6b-v3', 'deepgram-nova-3'} <= ids
    dg = next(a for a in res['alternatives'] if a['id'] == 'deepgram-nova-3')
    assert dg['paid'] is True
    assert dg['installed'] is False


def test_misheard_orders_become_orders_and_plain_talk_is_left_alone():
    from backend.speech.offline_asr import _normalize_spanish_transcript as fix
    for heard, said in (('Posa el 5.', 'Pulsa el 5.'), ('Pulsa el siente.', 'Pulsa el siete.'),
                        ('Posa el siet.', 'Pulsa el siete.'), ('Posa el sieto.', 'Pulsa el siete.'),
                        ('Posa mis.', 'Pulsa más.'), ('Olsa más.', 'Pulsa más.'),
                        ('Cédra la calculadora.', 'Cierra la calculadora.'),
                        ('Si era la calculadora.', 'Cierra la calculadora.'),
                        ('No, porra todo.', 'No, borra todo.'), ('No, vola todo.', 'No, borra todo.'),
                        ('Hola, como está soy?', 'Hola, cómo estás hoy?'),
                        ('Véntame una historia de un perro.', 'Cuéntame una historia de un perro.'),
                        ('Díjame porque el cielo es azul.', 'Dime porque el cielo es azul.'),
                        ('Escribe que siga en Cloude y dalenta.', 'Escribe que siga en Claude y dale enter.'),
                        ('Abre el blog de notas.', 'Abre el bloc de notas.'), ('Avril Spotify.', 'abre Spotify.'),
                        ('Abre Chat Hepat.', 'Abre ChatGPT.'), ('Escribe hola y dalenta.', 'Escribe hola y dale enter.')):
        assert fix(heard) == said
    for said in ('Posa para la foto.', 'Si era la una, no lo sé.', 'La Sierra la visité ayer.',
                 'Me duele la porra.', 'Una bola roja.', 'Mira mi blog de viajes.',
                 'En abril Chrome sube.', 'Abril fue bueno.'):
        assert fix(said) == said


def test_noise_is_never_an_order(tmp_path: Path):
    """The hint that spells orders right makes the base model answer noise with «Vuelve atrás»; its own score drops it."""
    import base64, io, random, struct, wave
    import pytest
    from backend.speech.offline_asr import OfflineTranscriptionService, model_path
    if model_path() is None or model_path().name != 'faster-whisper-base':
        pytest.skip('needs the base recognizer')
    asr = OfflineTranscriptionService(tmp_path)
    rng = random.Random(3)
    try:
        for n, (length, fade) in enumerate(((9000, 0), (16000, 0), (24000, 0), (12000, 1600), (20000, 5000))):
            out = io.BytesIO()
            with wave.open(out, 'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b''.join(struct.pack('<h', int(rng.gauss(0, 2500) * (2 ** (-i / fade) if fade else 1))) for i in range(length)))
            heard = asr.transcribe({'request_id': f'noise-{n}', 'audio_base64': base64.b64encode(out.getvalue()).decode(),
                                    'mime': 'audio/wav', 'language': 'es'})
            assert heard['text'] == '', heard['text']
    finally:
        asr.close()
