"""Piper is optional, but a selected voice must synthesize or fail explicitly."""
import base64
import io
import json
import os
import runpy
import subprocess
import sys
import threading
from pathlib import Path
import tempfile
import time
import types
import unittest
from unittest.mock import patch
import wave

from backend.speech.piper_tts import PiperSpeechService
from backend.speech.prosody import ProsodyAnalyzer, HumanizerDSP, StreamingMossMaster
from backend.speech.windows_tts import SpeechError


class PiperSpeechTests(unittest.TestCase):
    def test_worker_rejects_paths_and_unbounded_style_parameters(self):
        piper = types.SimpleNamespace(PiperVoice=None, PiperConfig=None, SynthesisConfig=None)
        with patch.dict('sys.modules', {'piper': piper, 'onnxruntime': types.SimpleNamespace()}):
            worker = runpy.run_path(str(Path(__file__).parents[2] / 'resources' / 'piper_worker.py'))
        self.assertTrue(worker['PRIVATE'].fullmatch('axx-morcito-es'))
        for name in ('../axx-morcito-es', 'axx-morcito-es.v3.bak', 'axx-x/other'):
            self.assertFalse(worker['PRIVATE'].fullmatch(name))
        for value in (-1, 2, True, float('nan'), '0.5'):
            with self.assertRaises(ValueError):
                worker['_bounded']({'noise_scale': value}, 'noise_scale', 0, 1.2)
        self.assertEqual(worker['_bounded']({'noise_scale': 0}, 'noise_scale', 0, 1.2), 0)

    def test_private_voice_discovery_preserves_identity_and_excludes_backups(self):
        with tempfile.TemporaryDirectory() as directory:
            service = PiperSpeechService(Path(directory))
            service.python.parent.mkdir(parents=True)
            service.python.touch()
            service.models.mkdir()
            for name in ('axx-morcito-es', 'axx-morcito-en', 'axx-morcito-es.v3.bak', 'axx-invalid'):
                (service.models / (name + '.onnx')).touch()
                (service.models / (name + '.onnx.json')).write_text(json.dumps(
                    {'axx': {'label': 'Axxmorcito', 'language': 'es-DO'}}) if name != 'axx-invalid' else '[]', encoding='utf-8')
            voices = {v['name']: v for v in service.voices()}
            self.assertIn('piper:axx-morcito-es', voices)
            self.assertIn('piper:axx-morcito-en', voices)
            self.assertEqual(voices['piper:axx-morcito-es']['label'], 'Axxmorcito')
            self.assertEqual(voices['piper:axx-morcito-es']['language'], 'es-DO')
            self.assertFalse(any('bak' in name or 'invalid' in name for name in voices))

    def test_missing_voice_does_not_replace_saved_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            service = PiperSpeechService(Path(directory))
            self.assertEqual(service.voices(), [])
            self.assertFalse(service.status()['available'])
            with self.assertRaises(SpeechError):
                service.synthesize({'voice': 'piper:es_ES-carlfm-x_low', 'text': 'Hola'})
            with self.assertRaises(SpeechError):
                service.prepare({'voice': ['invalid']})

    @unittest.skipUnless(os.name == 'nt', 'Local Piper voice requires Windows')
    def test_installed_voice_produces_valid_wav(self):
        directory = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx'
        service = PiperSpeechService(directory)
        self.addCleanup(service.close)
        voices = service.voices()
        if not voices:
            self.skipTest('Piper voice pack not installed')
        uri = voices[0]['name']
        service.prepare({'voice': uri})
        deadline = time.monotonic() + 20
        while uri not in service.status()['prepared_voices'] and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertIn(uri, service.status()['prepared_voices'])
        result = service.synthesize({'voice': uri, 'text': 'Hola, soy Axx.'})
        raw = base64.b64decode(result['audio_base64'], validate=True)
        with wave.open(io.BytesIO(raw)) as audio:
            self.assertGreater(audio.getnframes(), 0)
            self.assertEqual(audio.getsampwidth(), 2)
        self.assertEqual(result['engine'], 'piper-onnx')
        self.assertFalse(result['playback_verified'])
        # Nobody spoke for a while: the loaded voice leaves memory, and comes back when it is needed.
        service._stop()
        self.assertFalse(service.status()['ready'])
        self.assertTrue(service.synthesize({'voice': uri, 'text': 'Hola otra vez, soy Axx.'})['audio_base64'])

    def test_interrupting_a_phrase_drops_its_sound_and_keeps_the_voice_loaded(self):
        script = ("import base64,io,json,sys,time,wave\n"
                  "b=io.BytesIO();w=wave.open(b,'wb');w.setparams((1,2,22050,0,'NONE',''));w.writeframes(bytes(4410));w.close()\n"
                  "print(json.dumps({'ready':True}),flush=True)\n"
                  "for line in sys.stdin:\n"
                  " r=json.loads(line);time.sleep(.5)\n"
                  " print(json.dumps({'id':r['id'],'audio_base64':base64.b64encode(b.getvalue()).decode()}),flush=True)\n")
        started = []

        def spawn(_command, **kwargs):
            started.append(subprocess.Popen([sys.executable, '-u', '-c', script], stdin=kwargs['stdin'], stdout=kwargs['stdout']))
            return started[-1], None
        uri, errors = 'piper:axx-prueba-es', []
        with tempfile.TemporaryDirectory() as directory, patch('backend.speech.piper_tts.spawn_managed_process', side_effect=spawn), \
                patch.object(PiperSpeechService, '_models', lambda self: {uri: ('axx-prueba-es', 'Prueba', 'es-DO')}):
            service = PiperSpeechService(Path(directory))
            try:
                service.synthesize({'voice': uri, 'text': 'Hola.'})

                def speak():
                    try:
                        service.synthesize({'voice': uri, 'text': 'Esto lo vas a cortar.'})
                    except SpeechError as error:
                        errors.append(error.code)
                thread = threading.Thread(target=speak)
                thread.start()
                time.sleep(.2)
                self.assertEqual(service.cancel_active(), 1)
                self.assertTrue(service.synthesize({'voice': uri, 'text': 'Y esto lo oyes.'})['audio_base64'])
                thread.join(3)
                self.assertEqual(errors, ['CANCELLED'])
                self.assertEqual(len(started), 1)
            finally:
                service.close()
            self.assertIsNotNone(started[0].wait(3))

    def test_contextual_prosody_analyzer_segments_human_registers(self):
        clauses = ProsodyAnalyzer.segment(
            'Okay, vamos a ponernos serios, porque este detalle técnico cambia toda la arquitectura.'
        )
        self.assertGreaterEqual(len(clauses), 2)
        self.assertEqual(clauses[0].mood, 'intro')
        self.assertEqual(clauses[1].mood, 'serious')
        self.assertLess(clauses[1].volume, 0.90)
        self.assertGreater(clauses[1].length_factor, 1.0)
        self.assertEqual(ProsodyAnalyzer.detect_mood('Tranquilo, mi amor, aquí estoy contigo.'), 'affectionate')
        self.assertEqual(ProsodyAnalyzer.detect_mood('¡Increíble, funcionó a la perfección!'), 'excited')
        self.assertEqual(ProsodyAnalyzer.detect_mood('¿Cómo quieres configurar el sistema hoy?'), 'question')
        self.assertEqual(ProsodyAnalyzer.detect_mood('Primero analicemos la estructura del algoritmo.'), 'analytical')
        self.assertEqual(ProsodyAnalyzer.detect_mood('Quizás... en el fondo sea más sencillo.'), 'reflective')

    def test_padded_fft_prosody_dsp_is_finite_and_bounded(self):
        import numpy as np
        sr = 22050
        # Prime length exercises power-of-two zero-padding path.
        t = np.arange(15013, dtype=np.float32) / sr
        samples = (0.35 * np.sin(2 * np.pi * 180.0 * t) + 0.1 * np.sin(2 * np.pi * 1800.0 * t)).astype(np.float32)
        clause = ProsodyAnalyzer.segment('¿Cómo está todo hoy?')[0]
        processed = HumanizerDSP.process_clause_pcm(samples, sr, clause)
        self.assertGreater(len(processed), 1000)
        self.assertTrue(np.all(np.isfinite(processed)))
        self.assertLessEqual(float(np.max(np.abs(processed))), 1.0)

    def test_piper_disk_cache_reuses_saved_wav(self):
        with tempfile.TemporaryDirectory() as directory:
            service = PiperSpeechService(Path(directory))
            service.python.parent.mkdir(parents=True)
            service.python.touch()
            service.models.mkdir()
            (service.models / 'axx-morcito-es.onnx').touch()
            (service.models / 'axx-morcito-es.onnx.json').write_text(
                json.dumps({'axx': {'label': 'Axxmorcito', 'language': 'es-DO'}}), encoding='utf-8'
            )
            buf = io.BytesIO()
            with wave.open(buf, 'wb') as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(22050)
                out.writeframes(b'\x02\x00' * 2205)
            fake_wav = buf.getvalue()
            with patch.object(service, '_process_expressive_piper', return_value=fake_wav) as synth:
                first = service.synthesize({'voice': 'piper:axx-morcito-es', 'text': 'Hola, listo.'})
                self.assertEqual(synth.call_count, 1)
            # Clear RAM cache and verify persistent disk cache serves the WAV without re-synthesizing.
            service._audio_cache.clear()
            with patch.object(service, '_process_expressive_piper', side_effect=AssertionError('disk cache must hit')):
                second = service.synthesize({'voice': 'piper:axx-morcito-es', 'text': 'Hola, listo.'})
            self.assertEqual(first['evidence']['sha256'], second['evidence']['sha256'])

    def test_universal_human_mastering_dsp_all_registers(self):
        import numpy as np
        sr = 24000
        t = np.arange(int(sr * 0.6), dtype=np.float32) / sr
        raw = (0.10 * np.sin(2 * np.pi * 160.0 * t) + 0.08 * np.sin(2 * np.pi * 6500.0 * t)).astype(np.float32)
        self.assertEqual(HumanizerDSP.resolve_voice_register('moss:axx-dante'), 'male_deep')
        self.assertEqual(HumanizerDSP.resolve_voice_register('moss:axx-sam'), 'male_agile')
        self.assertEqual(HumanizerDSP.resolve_voice_register('moss:axx-morcito'), 'female_warm')
        self.assertEqual(HumanizerDSP.resolve_voice_register('moss:axx-morcito-emocion'), 'female_bright')
        self.assertEqual(HumanizerDSP.resolve_voice_register('piper:es_MX-ald-medium'), 'male_deep')
        for voice_id in ('moss:axx-morcito', 'moss:axx-dante', 'moss:axx-valeria', 'moss:axx-sam'):
            m = HumanizerDSP.master_moss_chunk_pcm(raw, sr, voice_id=voice_id, mood='neutral', is_first=True, is_last=True)
            self.assertEqual(len(m), len(raw))
            self.assertTrue(np.all(np.isfinite(m)))
            self.assertLessEqual(float(np.max(np.abs(m))), 0.94)
            self.assertEqual(float(m[0]), 0.0)
        deessed = HumanizerDSP.deess_dynamic(raw, sr)
        room = HumanizerDSP.apply_micro_room_presence(raw, sr, wet=0.045)
        leveled = HumanizerDSP.normalize_loudness(raw, target_rms=0.135)
        breath = HumanizerDSP.create_natural_breath_pause(220, sr, breath=True)
        for arr in (deessed, room, leveled, breath):
            self.assertTrue(np.all(np.isfinite(arr)))
        self.assertGreater(float(np.sqrt(np.mean(leveled ** 2))), float(np.sqrt(np.mean(raw ** 2))))
        self.assertEqual(len(breath), int(220 * sr / 1000))
        self.assertGreater(float(np.std(breath)), 0.0)

    def test_streaming_moss_master_is_sample_continuous_across_packet_boundaries(self):
        import numpy as np
        sr = 48000
        sizes = (7680, 15360, 15360, 10240)
        total = sum(sizes)
        t = np.arange(total, dtype=np.float32) / sr
        sib_env = np.where((t >= 0.30) & (t <= 0.55), 1.0, 0.25).astype(np.float32)
        sig = (
            0.35 * np.sin(2 * np.pi * 220.0 * t)
            + 0.20 * np.sin(2 * np.pi * 1500.0 * t)
            + 0.18 * sib_env * np.sin(2 * np.pi * 6500.0 * t)
        ).astype(np.float32)
        sig[10000:10400] *= 1.45

        continuous = StreamingMossMaster(sr, voice_id='moss:axx-morcito', mood='neutral').process(
            sig, is_first=True, is_last=True
        )
        stream_master = StreamingMossMaster(sr, voice_id='moss:axx-morcito', mood='neutral')
        parts = []
        pos = 0
        for idx, sz in enumerate(sizes):
            parts.append(stream_master.process(
                sig[pos:pos + sz],
                is_first=(idx == 0),
                is_last=(idx == len(sizes) - 1),
            ))
            pos += sz
        joined = np.concatenate(parts)

        self.assertEqual(joined.shape, continuous.shape)
        self.assertTrue(np.all(np.isfinite(joined)))
        self.assertLess(float(np.max(np.abs(joined - continuous))), 1e-4)
        self.assertEqual(float(joined[0]), 0.0)
        self.assertLessEqual(float(np.max(np.abs(joined))), 0.935)
        max_normal_diff = float(np.max(np.abs(np.diff(continuous))))
        seam = 0
        for sz in sizes[:-1]:
            seam += sz
            seam_jump = abs(float(joined[seam] - joined[seam - 1]))
            self.assertLess(seam_jump, 1.25 * max_normal_diff)
        tail = stream_master.flush_tail()
        self.assertTrue(np.all(np.isfinite(tail)))
        self.assertEqual(len(tail), stream_master._delay)

    def test_idle_auto_reap_stops_worker_and_respawns_cleanly(self):
        script = ("import base64,io,json,sys,wave\n"
                  "b=io.BytesIO();w=wave.open(b,'wb');w.setparams((1,2,22050,0,'NONE',''));w.writeframes(bytes(4410));w.close()\n"
                  "print(json.dumps({'ready':True}),flush=True)\n"
                  "for line in sys.stdin:\n"
                  " r=json.loads(line)\n"
                  " print(json.dumps({'id':r['id'],'audio_base64':base64.b64encode(b.getvalue()).decode()}),flush=True)\n")
        started = []

        def spawn(_command, **kwargs):
            proc = subprocess.Popen([sys.executable, '-u', '-c', script], stdin=kwargs['stdin'], stdout=kwargs['stdout'])
            started.append(proc)
            return proc, None

        uri = 'piper:axx-reap-es'
        with tempfile.TemporaryDirectory() as directory, \
                patch('backend.speech.piper_tts.spawn_managed_process', side_effect=spawn), \
                patch.object(PiperSpeechService, '_models', lambda self: {uri: ('axx-reap-es', 'Reap', 'es-DO')}):
            service = PiperSpeechService(Path(directory), idle_timeout_seconds=0.35)
            try:
                self.assertEqual(service.status()['idle_timeout_seconds'], 0.35)
                service.synthesize({'voice': uri, 'text': 'Primera frase única.'})
                self.assertTrue(service.status()['worker_alive'])
                self.assertEqual(len(started), 1)
                deadline = time.monotonic() + 2.5
                while service.status()['worker_alive'] and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertFalse(service.status()['ready'])
                self.assertFalse(service.status()['worker_alive'])
                self.assertIsNotNone(started[0].wait(2))
                # Uncached phrase cleanly respawns a new worker.
                service.synthesize({'voice': uri, 'text': 'Segunda frase distinta.'})
                self.assertEqual(len(started), 2)
                self.assertTrue(service.status()['worker_alive'])
            finally:
                service.close()

    def test_prewarm_phrases_caches_to_disk_and_stops_worker(self):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as out:
            out.setnchannels(1); out.setsampwidth(2); out.setframerate(22050)
            out.writeframes(b'\x01\x00' * 2205)
        fake_wav = buf.getvalue()
        uri = 'piper:axx-morcito-es'
        with tempfile.TemporaryDirectory() as directory:
            service = PiperSpeechService(Path(directory))
            service.python.parent.mkdir(parents=True)
            service.python.touch()
            service.models.mkdir()
            (service.models / 'axx-morcito-es.onnx').touch()
            (service.models / 'axx-morcito-es.onnx.json').write_text(
                json.dumps({'axx': {'label': 'Axxmorcito', 'language': 'es-DO'}}), encoding='utf-8'
            )
            with patch.object(service, '_process_expressive_piper', return_value=fake_wav) as synth, \
                    patch.object(service, '_stop', wraps=service._stop) as stop_spy:
                report = service.prewarm_phrases(uri, ('Listo.', 'Entendido.'), close_after=True)
                self.assertEqual(report['generated'], 2)
                self.assertEqual(report['already_cached'], 0)
                self.assertTrue(report['worker_stopped'])
                self.assertFalse(report['worker_alive'])
                self.assertEqual(synth.call_count, 2)
                self.assertGreaterEqual(stop_spy.call_count, 1)
            # Simulate cold restart: clear RAM cache and verify zero spawns.
            service._audio_cache.clear()
            with patch.object(service, '_process_expressive_piper', side_effect=AssertionError('must hit disk cache')):
                res = service.synthesize({'voice': uri, 'text': 'Listo.'})
                self.assertTrue(res['audio_base64'])
                self.assertFalse(service.status()['worker_alive'])
