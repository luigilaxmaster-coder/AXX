"""Narration by Axx's own local voices. Films with a "narrador" use the bilingual MOSS engine: several takes per line,
kept by how faithfully a local recognizer reads them back. Output stays in the ignored build folder.
python voz.py [film ...]"""
import base64, difflib, io, json, os, re, sys, unicodedata, wave
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
film = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(film.parents[1]))
data = Path(os.environ['LOCALAPPDATA']) / 'Axx'
TAKES = 6

def pcm(raw):
    with wave.open(io.BytesIO(raw)) as w: return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels()).mean(1) / 32768, w.getframerate()
NUM = {'25': {'es': 'veinticinco'}, '24': {'en': 'twenty four'}, '9': {'en': 'nine'}}
def words(s, lang='es'):
    s = re.sub(r'\d+', lambda m: NUM.get(m[0], {}).get(lang, m[0]), s); return re.findall(r'[a-z]+', unicodedata.normalize('NFD', s.lower()).encode('ascii', 'ignore').decode())
def trim(x, r):
    on = np.flatnonzero(np.abs(x) > .02); a, b = max(0, on[0] - int(.03 * r)), min(len(x), on[-1] + int(.16 * r)); x = x[a:b].copy(); n = int(.02 * r); x[:n] *= np.linspace(0, 1, n); m = int(.12 * r); x[-m:] *= np.linspace(1, 0, m) ** 2; return x

class Narrator:
    def __init__(self):
        from backend.speech.moss_tts import MossSpeechService
        from faster_whisper import WhisperModel
        self.tts = MossSpeechService(data); self.asr = WhisperModel(str(data / 'models' / 'faster-whisper-base'), device='cpu', compute_type='int8', cpu_threads=4)
    def say(self, text, who):
        best = None
        for _ in range(TAKES):
            x, r = pcm(base64.b64decode(self.tts.synthesize({'text': text, 'voice': who['voz'], 'language': who['idioma']})['audio_base64'])); x = trim(x, r)
            seg = list(self.asr.transcribe(resample_poly(x, 16, r // 1000).astype('f4'), language=who['idioma'], beam_size=5)[0]); heard = ' '.join(s.text for s in seg).strip()
            match = difflib.SequenceMatcher(None, ' '.join(words(text, who['idioma'])), ' '.join(words(heard, who['idioma']))).ratio(); sure = float(np.mean([s.avg_logprob for s in seg])) if seg else -3
            clip = float((np.abs(x) > .995).mean()); score = match * 4 + sure - clip * 60 - max(0, len(x) / r / max(1, len(text)) - .115) * 12
            if best is None or score > best[0]: best = (score, match, heard, x, r)
        _, match, heard, x, r = best; k = round(who.get('tono', 1) * 100)
        return resample_poly(x, 100, k), r, match, heard

def main():
    script = json.loads((film / 'guion.json').read_text(encoding='utf-8')); names = sys.argv[1:] or list(script)
    out = film / 'build' / 'voz'; out.mkdir(parents=True, exist_ok=True); piper = narrator = None
    try:
        for name in names:
            who = script[name].get('narrador')
            for key, text, style, _ in script[name]['voz']:
                target, note = out / f'{name}-{key}.wav', out / f'{name}-{key}.txt'
                stamp = json.dumps(who, sort_keys=True) + '|' + text if who else f'{style}|{text}'; extra = ''
                if not target.exists() or not note.exists() or note.read_text(encoding='utf-8') != stamp:
                    if who:
                        narrator = narrator or Narrator(); x, r, match, heard = narrator.say(text, who); extra = f'  [{match:.2f}] {heard}'
                        with wave.open(str(target), 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(r); w.writeframes((np.clip(x / max(1, np.abs(x).max()), -1, 1) * 32767).astype('<i2').tobytes())
                    else:
                        from backend.speech.piper_tts import PiperSpeechService
                        piper = piper or PiperSpeechService(data); target.write_bytes(base64.b64decode(piper.synthesize({'text': text, 'voice': 'piper:axx-morcito-es' + (f'@{style}' if style else '')})['audio_base64']))
                    note.write_text(stamp, encoding='utf-8')
                x, r = pcm(target.read_bytes()); loud = np.flatnonzero(np.abs(x) > .02)
                print(name, key, f'{loud[0] / r:.2f}-{loud[-1] / r:.2f}s', text + extra, flush=True)
    finally:
        if piper: piper.close()
        if narrator: narrator.tts.close()

if __name__ == '__main__': main()
