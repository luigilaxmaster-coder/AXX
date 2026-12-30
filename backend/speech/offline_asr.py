"""Local Whisper transcription in a bounded, cancellable CPU worker."""
from __future__ import annotations
import base64
from dataclasses import dataclass, field
import difflib
import functools
import hashlib
import importlib.util
import importlib.abc
import io
import itertools
import json
import logging
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata
import uuid

from backend.inference.process_manager import spawn_managed_process, terminate_process_tree
from .windows_tts import SpeechError
from . import dictation_models
try:
    from .dominican_asr_lexicon import (
        DOMINICAN_VOICE_CONTEXT as _DOMINICAN_VOICE_CONTEXT,
        normalize_dominican_transcript as _normalize_dominican_transcript,
    )
except Exception:  # pragma: no cover - optional fallback for stripped workers
    _DOMINICAN_VOICE_CONTEXT = None
    _normalize_dominican_transcript = None

SNAPSHOT = 'd90ca5fe260221311c53c58e660288d3deb8d356'
MAX_AUDIO = 1400 * 1024
MAX_WORKER_REQUEST = ((MAX_AUDIO + 2) // 3) * 4 + 16384
MAX_SECONDS = 60
MAX_WORKER_OUTPUT = 256 * 1024
MAX_REQUEST_IDS = 4096
AUTO_REQUEST_PREFIX = 'asr-auto-'
VOICE_CONTEXT = _DOMINICAN_VOICE_CONTEXT or (
    'Axx, Axxmorcito, Piper, MOSS, Spotify, Google Chrome, Excel, Calculadora, YouTube, '
    'ChatGPT, Obsidian, WhatsApp, Telegram, Discord, Visual Studio Code, Blender. '
    'Órdenes en español dominicano: abre Chrome, abre Excel, abre la calculadora, cierra Chrome, '
    'baja un chin, sube un chin, cambia de ventana, interrumpe. '
    'Okay, vamos a ponernos serios. Hola Axx, ayúdame con esto, abre, busca, configura, '
    'transcribe en español claro y natural.'
)
# Whisper copies the style it is shown: orders spelled as orders. Measured on 72 short phrases (3 voices): 15 -> 47 exact.
ORDERS_CONTEXT = (
    'Axx, Spotify, WhatsApp, YouTube, Obsidian, Antigravity, Chrome, Excel, Blender, ChatGPT. '
    'Órdenes y charla en español dominicano. Pulsa el tres. Pulsa más. Dale a aceptar. Haz clic en enviar. '
    'Marca la casilla. Cierra Chrome. Abre la calculadora. Para. Sigue. Espera. Cancela. Borra eso. '
    'Quita el sonido. Apaga el wifi. Pon música. Baja un chin. Sube el volumen. Maximiza la ventana. '
    'Vuelve atrás. Escribe hola. Busca un hotel. Explícame por qué. ¿Qué hora es? No, la otra.'
)
# With that hint a bare noise comes out as an order, but the model scores it as «not speech»: noises >= 0.11, speech <= 0.03 even as loud as the noise.
# shortcut: measured with the base model only; the other sizes keep VOICE_CONTEXT until they are measured.
NOISE_LIMIT = .08


def _plain(text):
    return re.sub(r'\W+', ' ', ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if unicodedata.category(c) != 'Mn')).strip()


_HINTED = {_plain(part) for part in re.split(r'(?<=[.?])\s+', ORDERS_CONTEXT)}


def _copied_hint(text, confidence):
    """Damaged audio can come back as one of the examples of the hint: «Haz clic en enviar» out of a muffled «Abre la calculadora»."""
    parts = [_plain(part) for part in re.split(r'(?<=[.?!])\s+', text)]
    return confidence < -.4 and bool(text) and all(part in _HINTED for part in parts)


SPANISH_CORRECTIONS = (
    # Misheard verbs, only where nothing but the order makes sense.
    (re.compile(r'^(\W*)(?:posa|poza|olsa|puesa|pulza|bulsa)(?=\s+(?:el|la|más|menos|igual|por|entre|\d)\b)', re.IGNORECASE), r'\1Pulsa'),
    (re.compile(r'^(\W*)(?:c[eé]dra|sieda|sierra|si\s+era)(?=\s+(?:la|el)\s+(?:calculadora|ventana|pestaña|configuración|aplicación|bloc)\b)', re.IGNORECASE), r'\1Cierra'),
    (re.compile(r'^(\W*pulsa\s+el\s+)siente\b', re.IGNORECASE), r'\1siete'),
    (re.compile(r'\bporra(?=\s+(?:todo|eso|esto)\b)', re.IGNORECASE), 'borra'),
    (re.compile(r'\b(?:blog|vlog|block|bloco)\s+de\s+notas\b', re.IGNORECASE), 'bloc de notas'),
    (re.compile(r'\baxx?\s*morcito\b', re.IGNORECASE), 'Axxmorcito'),
    (re.compile(r'\b(?:a\s*x\s*x|a\s*ex\s*ex)\b', re.IGNORECASE), 'Axx'),
    (re.compile(r'\b(?:abreme|ábreme)\b', re.IGNORECASE), 'abre'),
    # «Habré Chrome» is «abre Chrome»; «habré terminado» is what it says.
    (re.compile(r'^(\W*)habré\b(?!\s+(?:\w+(?:ado|ido|ído)|hecho|dicho|visto|puesto|escrito|abierto|vuelto|sido)\b)', re.IGNORECASE), r'\1abre'),
    # «Avril Spotify» is «abre Spotify»; «en abril» stays a month.
    (re.compile(r'(?<!en )(?<!de )\b(?:avril|abril)(?=\s+(?:(?:el|la|mi)\s+)?(?:spotify|chrome|word|excel|chatgpt|claude|whatsapp|youtube|calculadora|configuración)\b)', re.IGNORECASE), 'abre'),
    (re.compile(r'\b(?:dalenta|dale\s+enta|dale\s+entra)(?=[\s.!]*$)', re.IGNORECASE), 'dale enter'),
    (re.compile(r'\b(?:cloude|clode)\b', re.IGNORECASE), 'Claude'),
    (re.compile(r'\bchat\s+(?:hepat|jepet|yipiti|ye\s*pe\s*te)\b', re.IGNORECASE), 'ChatGPT'),
    (re.compile(r'\b(?:espotifai|espotify|spotifai|spotifay|potifi|potifí|potify|potifay|espotifi|espotifay|espotifí)\b', re.IGNORECASE), 'Spotify'),
    (re.compile(r'\b(?:encierva|encierba)\b', re.IGNORECASE), 'encierra'),
    (re.compile(r'\ben\s+cierra\s+(?:me|mi)\b', re.IGNORECASE), 'encierra mi'),
    (re.compile(r'\ben\s+(?:xiaomi|xiomi|siao\s*mi)\s+chrome\b', re.IGNORECASE), 'encierra mi Chrome'),
    (re.compile(r'\b(?:croncil|cronchil|chorome)\b', re.IGNORECASE), 'Chrome'),
    (re.compile(r'\b(?:baca|baja|bata|basta|bara|baya|pasta)\s+(?:on|un)\s+(?:tin|fin|chin)\b', re.IGNORECASE), 'Baja un chin'),
    (re.compile(r'\b(?:sube|subi|sube|supe)\s+(?:on|un)\s+(?:tin|fin|chin)\b', re.IGNORECASE), 'Sube un chin'),
    (re.compile(r'\b(?:yutub|yutu|youtub)\b', re.IGNORECASE), 'YouTube'),
    (re.compile(r'\b(?:guasap|wasap|watsap)\b', re.IGNORECASE), 'WhatsApp'),
    (re.compile(r'\b(?:chat\s*ge\s*pe\s*te|chat\s*gpt)\b', re.IGNORECASE), 'ChatGPT'),
    (re.compile(r'\b(?:okey|okei|ok)\s+vamos\s+a\s+ponernos\s+serios\b', re.IGNORECASE), 'Okay, vamos a ponernos serios'),
)


def _trim_asr_silence(audio, sample_rate: int = 16000):
    import numpy as np
    if len(audio) <= int(sample_rate * 0.5):
        return audio
    peak = float(np.max(np.abs(audio)))
    if peak <= 1e-4:
        return audio
    threshold = max(0.008, peak * 0.04)
    active = np.where(np.abs(audio) > threshold)[0]
    if active.size == 0:
        return audio
    head = int(sample_rate * 0.14)
    tail = int(sample_rate * 0.18)
    start = max(0, int(active[0]) - head)
    end = min(len(audio), int(active[-1]) + tail)
    if end - start < int(sample_rate * 0.25):
        return audio
    return audio[start:end]


def _normalize_spanish_transcript(text: str) -> str:
    if not text:
        return text
    cleaned = re.sub(r'\s+', ' ', text).strip()
    if _normalize_dominican_transcript is not None:
        cleaned = _normalize_dominican_transcript(cleaned)
    for pattern, replacement in SPANISH_CORRECTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


LOG = logging.getLogger('axx.offline_asr')
_WORKER_MODEL = None
_WORKER_MODEL_PATH = None


@dataclass(eq=False)
class _ASRRequest:
    request_id: str
    context_owner: str | None = None
    deadline_mono: float | None = None
    cancelled: threading.Event = field(default_factory=threading.Event)
    cancel_event: threading.Event | None = None
    process: object = None
    job: object = None
    completed: bool = False

    def is_cancelled(self):
        return self.cancelled.is_set() or (self.cancel_event is not None and self.cancel_event.is_set())


def _request_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value):
        raise SpeechError('INVALID_REQUEST', 'Invalid transcription request_id')
    return value


def _context_deadline(context_owner, deadline_mono):
    if context_owner is not None and (not isinstance(context_owner, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', context_owner)):
        raise SpeechError('INVALID_REQUEST', 'Invalid internal transcription owner')
    if deadline_mono is None:
        if context_owner is not None:raise SpeechError('INVALID_REQUEST', 'Context transcription requires its lease deadline')
        return None
    if type(deadline_mono) not in (int, float) or not math.isfinite(deadline_mono):
        raise SpeechError('INVALID_REQUEST', 'Invalid internal transcription deadline')
    remaining = deadline_mono - time.monotonic()
    if remaining <= 0:raise SpeechError('DEADLINE_EXCEEDED', 'Transcription lease already expired')
    if remaining > 60:raise SpeechError('INVALID_REQUEST', 'Transcription lease exceeds its 60-second bound')
    return float(deadline_mono)


class InferenceOnlyImports(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname.split('.')[0] in {'torch','transformers','tensorflow','fairseq','onnxruntime'}:
            raise ModuleNotFoundError('Optional conversion framework is disabled in the Axx inference worker',name=fullname)
        return None


def guard_worker_imports():
    if not any(isinstance(finder,InferenceOnlyImports) for finder in sys.meta_path):
        sys.meta_path.insert(0,InferenceOnlyImports())


def excessive_repetition(text):
    words = re.findall(r'\w+', text.casefold())
    return len(words) >= 16 and any(words[i:i + n] == words[i + n:i + 2 * n] == words[i + 2 * n:i + 3 * n]
                                    for n in range(2, 6) for i in range(len(words) - 3 * n + 1))

def model_path():
    local_base = Path(os.environ.get('LOCALAPPDATA', str(Path.home())))/'Axx'/'models'/'faster-whisper-base'
    if getattr(sys,'frozen',False):
        # Existing private models survive upgrades independently of bundled data.
        candidates = [local_base, local_base.with_name('faster-whisper-tiny'),
                      Path(sys.executable).parent/'models'/'faster-whisper-tiny',
                      Path(sys.executable).parent/'resources'/'models'/'faster-whisper-tiny',
                      Path(getattr(sys,'_MEIPASS',Path(sys.executable).parent))/'models'/'faster-whisper-tiny',
                      Path(getattr(sys,'_MEIPASS',Path(sys.executable).parent))/'resources'/'models'/'faster-whisper-tiny']
    else:
        repo_root = Path(__file__).resolve().parents[2]
        hf_snapshots = Path.home()/'.cache'/'huggingface'/'hub'/'models--Systran--faster-whisper-tiny'/'snapshots'
        candidates = [local_base, repo_root/'resources'/'models'/'faster-whisper-tiny',
                      repo_root/'src-tauri'/'resources'/'models'/'faster-whisper-tiny',
                      Path(os.environ.get('LOCALAPPDATA', str(Path.home())))/'Axx'/'models'/'faster-whisper-tiny',
                      hf_snapshots/SNAPSHOT]
        if hf_snapshots.is_dir():
            candidates.extend(sorted(p for p in hf_snapshots.iterdir() if p.is_dir()))
    required = ('model.bin','tokenizer.json','config.json','vocabulary.txt')
    return next((p.resolve() for p in candidates if all((p/f).is_file() for f in required)),None)

def _load_worker_model(requested_model):
    global _WORKER_MODEL, _WORKER_MODEL_PATH
    from faster_whisper import WhisperModel
    from .transcribe_cpp import unload
    unload()
    if _WORKER_MODEL is None or _WORKER_MODEL_PATH != requested_model:
        _WORKER_MODEL = None
        threads = min(4, max(2, (os.cpu_count() or 4) // 2))
        _WORKER_MODEL = WhisperModel(requested_model,device='cpu',compute_type='int8',cpu_threads=threads,num_workers=1,local_files_only=True)
        _WORKER_MODEL_PATH = requested_model
    return _WORKER_MODEL


def worker_main(raw=None):
    """Only this isolated process imports the native ASR libraries/model."""
    started=time.monotonic()
    try:
        if raw is None: raw = sys.stdin.buffer.read(MAX_WORKER_REQUEST + 1)
        if len(raw)>MAX_WORKER_REQUEST: raise SpeechError('INVALID_REQUEST','Transcription worker request exceeds limit')
        request = json.loads(raw)
        # CTranslate2 also ships training-format converters. Those optional
        # frameworks are explicitly disabled in this inference-only worker.
        # They are unnecessary for an already converted local CTranslate2 model.
        guard_worker_imports()
        import av
        import numpy as np
        imported=time.monotonic()
        requested_model = request['model_path']
        if request.get('warmup'):
            if request.get('engine') == 'transcribe-cpp':
                global _WORKER_MODEL, _WORKER_MODEL_PATH
                _WORKER_MODEL = _WORKER_MODEL_PATH = None
                from .transcribe_cpp import transcribe
                transcribe(None, request)
            else: _load_worker_model(requested_model)
            sys.stdout.buffer.write(json.dumps({'ok':True,'result':{'ready':True,'model':Path(requested_model).name}}).encode('utf-8')+b'\n')
            sys.stdout.buffer.flush()
            return 0
        if 'audio_base64' in request:
            encoded = request['audio_base64']
            if ('audio_path' in request or not isinstance(encoded, str)
                    or not 1 <= len(encoded) <= ((MAX_AUDIO + 2) // 3) * 4):
                raise SpeechError('INVALID_REQUEST','Invalid bounded audio payload')
            try: audio_bytes = base64.b64decode(encoded, validate=True)
            except ValueError: raise SpeechError('INVALID_REQUEST','Audio is not valid base64') from None
            if not 0 < len(audio_bytes) <= MAX_AUDIO: raise SpeechError('INVALID_REQUEST','Audio exceeds byte limit')
            source = io.BytesIO(audio_bytes)
        else:
            path = Path(request['audio_path'])
            if not 0<path.stat().st_size<=MAX_AUDIO: raise SpeechError('INVALID_REQUEST','Audio exceeds byte limit')
            source = str(path)
        pieces=[];samples=0
        with av.open(source) as container:
            if not container.streams.audio: raise SpeechError('INVALID_REQUEST','Input contains no audio stream')
            if container.duration is not None and container.duration/av.time_base>MAX_SECONDS+1:
                raise SpeechError('INVALID_REQUEST','Audio exceeds its 60-second duration limit')
            resampler=av.AudioResampler(format='s16',layout='mono',rate=16000)
            for frame in container.decode(audio=0):
                for converted in resampler.resample(frame):
                    data=converted.to_ndarray().reshape(-1)
                    samples+=data.size
                    if samples>MAX_SECONDS*16000: raise SpeechError('INVALID_REQUEST','Audio exceeds its 60-second duration limit')
                    pieces.append(data.astype(np.float32)/32768.0)
            for converted in resampler.resample(None):
                data=converted.to_ndarray().reshape(-1);samples+=data.size
                if samples>MAX_SECONDS*16000: raise SpeechError('INVALID_REQUEST','Audio exceeds its 60-second duration limit')
                pieces.append(data.astype(np.float32)/32768.0)
        if not samples: raise SpeechError('INVALID_REQUEST','Input contains no decoded audio samples')
        audio=np.concatenate(pieces)
        decoded=time.monotonic()
        load_ms=inference_ms=0
        if float(np.sqrt(np.mean(np.square(audio))))<.0001:
            result={'text':'','segments':[],'language':request.get('language'),'language_probability':None,
                    'audio_duration_seconds':round(samples/16000,3),'silence_detected':True}
        elif request.get('engine') == 'transcribe-cpp':
            _WORKER_MODEL = _WORKER_MODEL_PATH = None
            from .transcribe_cpp import transcribe
            native = transcribe(audio, request)
            raw_text = native['text']
            if (request.get('language') or native.get('language') or '').startswith('es'):
                raw_text = _normalize_spanish_transcript(raw_text)
            result = {'text':raw_text, 'segments':[], 'language':native.get('language'),
                      'language_probability':None, 'audio_duration_seconds':round(samples/16000,3), 'silence_detected':False}
            inference_ms=round((time.monotonic()-decoded)*1000)
        else:
            # Reject silence and invalid audio before spending memory/time on a cold model.
            audio = _trim_asr_silence(audio, 16000)
            peak = float(np.max(np.abs(audio)))
            if 0.001 < peak < 0.35:
                audio = np.clip(audio * min(4.0, 0.75 / peak), -1.0, 1.0).astype(np.float32)
            model=_load_worker_model(requested_model)
            loaded=time.monotonic()
            load_ms=round((loaded-decoded)*1000)
            req_lang = request.get('language')
            use_es_prompt = (req_lang is None or str(req_lang).startswith('es')) and request['task'] == 'transcribe'
            orders = use_es_prompt and Path(requested_model).name == 'faster-whisper-base'
            read=functools.partial(model.transcribe,audio,language=req_lang,task=request['task'],
                best_of=1,temperature=(0.0, 0.2),
                compression_ratio_threshold=2.2,log_prob_threshold=-1.0,no_speech_threshold=0.55,
                condition_on_previous_text=False,vad_filter=False,max_new_tokens=224)
            generated,info=read(beam_size=2 if orders else 1,
                initial_prompt=ORDERS_CONTEXT if orders else VOICE_CONTEXT if use_es_prompt else None)
            if orders:
                generated=[segment for segment in itertools.islice(generated,129) if segment.no_speech_prob <= NOISE_LIMIT]
                hinted=' '.join(segment.text.strip() for segment in generated)
                if _copied_hint(hinted,min((segment.avg_logprob for segment in generated),default=0)):
                    # A second reading without the hint: when it hears something else, he did not say the example.
                    bare=list(itertools.islice(read(beam_size=1)[0],129))
                    if difflib.SequenceMatcher(None,_plain(hinted),_plain(' '.join(segment.text for segment in bare))).ratio() < .57:
                        generated=bare
            segments=[]
            for segment in generated:
                if len(segments)>=128: raise SpeechError('INVALID_RESPONSE','Too many transcription segments')
                seg_text = segment.text.strip()[:4000]
                if (info.language or req_lang or '').startswith('es'):
                    seg_text = _normalize_spanish_transcript(seg_text)
                if seg_text:
                    segments.append({'start':round(segment.start,3),'end':round(segment.end,3),'text':seg_text})
            full_text = ' '.join(s['text'] for s in segments).strip()
            if (info.language or req_lang or '').startswith('es'):
                full_text = _normalize_spanish_transcript(full_text)
            result={'text':full_text,'segments':segments,
                    'language':info.language,'language_probability':round(info.language_probability,6),
                    'audio_duration_seconds':round(samples/16000,3),'silence_detected':False}
            if excessive_repetition(result['text']):
                raise SpeechError('INVALID_RESPONSE','El dictado repitió palabras varias veces. Repite la orden antes de ejecutar una acción.')
            inference_ms=round((time.monotonic()-loaded)*1000)
        result.update({'engine':request.get('engine','faster-whisper'),'model':Path(request['model_path']).name.removeprefix('faster-whisper-'),'device':'cpu','compute_type':'int8' if request.get('engine','faster-whisper')=='faster-whisper' else 'Q8_0',
                       'task':request['task'],'translation_target':'en' if request['task']=='translate' else None,
                       'external_calls':0,'automatic_actions':False})
        result['timings_ms']={'imports':round((imported-started)*1000), 'decode':round((decoded-imported)*1000),
                              'model_load':load_ms,'inference':inference_ms,
                              'worker_total':round((time.monotonic()-started)*1000)}
        response,code={'ok':True,'result':result},0
    except Exception as exc:
        response,code={'ok':False,'error':{'code':getattr(exc,'code','PROCESS_FAILURE'),'message':str(exc)[:400]}},1
    encoded=json.dumps(response,ensure_ascii=False,allow_nan=False).encode('utf-8')
    if len(encoded)>MAX_WORKER_OUTPUT:
        encoded=b'{"ok":false,"error":{"code":"INVALID_RESPONSE","message":"Transcription output exceeds limit"}}';code=1
    sys.stdout.buffer.write(encoded+b'\n');sys.stdout.buffer.flush()
    return code


def worker_server_main():
    while raw := sys.stdin.buffer.readline(MAX_WORKER_REQUEST + 2):
        worker_main(raw)
        if len(raw)>MAX_WORKER_REQUEST:
            return 1
        raw = None
    return 0

class OfflineTranscriptionService:
    def __init__(self,data_dir):
        self.data_dir=Path(data_dir)/'speech'
        self.model_path=model_path()
        self.preferred=lambda:None  # the model the owner chose in Ajustes, when the app wires it
        self._preferred_broken=None
        self._busy=threading.Lock();self._lock=threading.Lock();self._active=None
        self._io_lock=threading.Lock();self._worker=None;self._closed=False
        self._requests={};self._used_request_ids=set()
        self._idle_timer=None;self._worker_pid=None;self._worker_started_at=None
        self._last_activity=time.monotonic()
        try:self._idle_timeout=max(0.0,float(os.environ.get('AXX_ASR_IDLE_SECONDS','180')))
        except (TypeError,ValueError):self._idle_timeout=180.0

    def status(self):
        with self._lock:
            worker=self._worker;alive=bool(worker and worker[0].poll() is None)
            pid=getattr(worker[0],'pid',None) if alive else None
            started=self._worker_started_at if alive else None
            idle=round(max(0.0,time.monotonic()-self._last_activity),3) if alive else 0.0
        engine,chosen=self._chosen('es','transcribe')
        return {'engine':engine,'model':chosen.name.removeprefix('faster-whisper-') if chosen else 'tiny','available':bool(self.model_path and importlib.util.find_spec('faster_whisper')),
                'device':'cpu','compute_type':'int8','local_only':True,'external_calls':0,'max_duration_seconds':MAX_SECONDS,
                'input_storage':'process_memory','input_transport':'bounded_worker_pipe',
                'busy':self._busy.locked() or self._io_lock.locked(),
                'worker_active':alive,'worker_pid':pid,'worker_started_at':started,
                'last_activity_age_seconds':idle,'idle_release_seconds':self._idle_timeout,
                'request_cancel_supported':True,'explicit_request_id_limit':MAX_REQUEST_IDS,
                'context_deadline_max_seconds':60,'legacy_deadline_seconds':90}

    def _chosen(self,language,task):
        """The owner's recognizer when it is installed and fits; otherwise the one AXX ships."""
        model=self.preferred()
        if model and model!=self._preferred_broken:
            try:return dictation_models.resolve(model,self.model_path,language,task)
            except SpeechError:pass
        return 'faster-whisper',self.model_path

    def warm(self):
        if not self.status()['available']: return
        def prepare():
            engine,path=self._chosen('es','transcribe')
            try:self._execute({'model_path':str(path),'engine':engine,'warmup':True})
            except Exception as exc:LOG.warning('Local transcription warmup failed: %s',exc)
        threading.Thread(target=prepare,name='axx-asr-warmup',daemon=True).start()

    def close(self):
        self.cancel_active()
        with self._lock:
            self._closed=True
            timer,self._idle_timer=self._idle_timer,None
        if timer:timer.cancel()
        with self._io_lock:
            self._stop_worker()

    def _arm_idle_timer(self):
        with self._lock:
            timer,self._idle_timer=self._idle_timer,None
        if timer:timer.cancel()
        if self._idle_timeout<=0 or self._closed:return
        with self._lock:
            if not self._worker or self._worker[0].poll() is not None:return
            timer=threading.Timer(self._idle_timeout,self._idle_tick)
            timer.daemon=True;timer.name='axx-asr-idle'
            self._idle_timer=timer;timer.start()

    def _touch_worker(self):
        with self._lock:
            self._last_activity=time.monotonic()
            alive=bool(self._worker and self._worker[0].poll() is None)
        if alive:self._arm_idle_timer()

    def keep_warm(self):
        """Count an active listener as activity so idle release defers.

        It never starts or loads a worker and never interrupts a request; a
        session that is merely listening keeps the next phrase warm.
        """
        with self._lock:
            self._last_activity=time.monotonic()
            alive=bool(self._worker and self._worker[0].poll() is None)
        return alive

    def _idle_tick(self):
        with self._lock:self._idle_timer=None
        if self._closed:return
        try:released=self.release_idle()
        except Exception:released=False
        if not released:self._arm_idle_timer()

    def release_idle(self,force=False):
        """Release the idle ASR worker without interrupting an active request."""
        if not self._io_lock.acquire(blocking=False):return False
        try:
            with self._lock:
                worker=self._worker
                active=self._busy.locked() or self._active is not None
                idle=time.monotonic()-self._last_activity
            if not worker:return False
            if not force and (active or idle<self._idle_timeout):return False
            self._stop_worker()
            return True
        finally:
            self._io_lock.release()

    def prepare_model(self, body):
        if not isinstance(body, dict) or set(body) != {'model'}: raise SpeechError('INVALID_REQUEST', 'Model preparation requires one model ID')
        engine, path = dictation_models.resolve(body['model'], self.model_path, None, 'prepare')
        if not self._busy.acquire(False): raise SpeechError('BUSY', 'Local transcription is busy')
        try: return self._execute({'model_path':str(path), 'engine':engine, 'warmup':True})
        finally: self._busy.release()

    def unload_model(self):
        self.cancel_active()
        with self._io_lock: self._stop_worker()
        return {'unloaded':True, 'api_version':1}

    @staticmethod
    def _cancel_locked(request):
        if request.completed or request.cancelled.is_set():return 0
        request.cancelled.set()
        # The ASR lock also guards completion/worker reuse. Never let the next
        # request inherit this process while its captured handle is being killed.
        if request.process is not None:terminate_process_tree(request.process,request.job)
        return 1

    def cancel(self,request_id,*,context_owner=None):
        """Cancel a captured ASR request; an optional internal owner must match."""
        request_id=_request_id(request_id)
        if context_owner is not None and (not isinstance(context_owner,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}',context_owner)):
            raise SpeechError('INVALID_REQUEST','Invalid internal transcription owner')
        with self._lock:
            request=self._requests.get(request_id)
            if request is None and self._active is not None and self._active.request_id==request_id:request=self._active
            if request is None or context_owner is not None and request.context_owner!=context_owner:return 0
            return self._cancel_locked(request)

    def cancel_active(self):
        with self._lock:
            requests=list(self._requests.values())
            if self._active is not None and not any(request is self._active for request in requests):requests.append(self._active)
            return sum(self._cancel_locked(request) for request in requests)

    def transcribe(self,body,*,context_owner=None,deadline_mono=None,cancel_event=None):
        """Use RAM/pipe only; internal callers must derive ownership from a valid lease."""
        started=time.monotonic()
        if not isinstance(body,dict) or set(body)-{'audio_base64','mime','language','task','request_id','model'}: raise SpeechError('INVALID_REQUEST','Unsupported transcription fields')
        if cancel_event is not None and not isinstance(cancel_event,threading.Event):
            raise SpeechError('INVALID_REQUEST','Invalid internal transcription cancellation event')
        if cancel_event is not None and cancel_event.is_set():raise SpeechError('CANCELLED','Local transcription lease was cancelled')
        explicit='request_id' in body
        request_id=_request_id(body['request_id']) if explicit else AUTO_REQUEST_PREFIX+uuid.uuid4().hex
        if explicit and request_id.startswith(AUTO_REQUEST_PREFIX):raise SpeechError('INVALID_REQUEST','Transcription request_id uses a reserved namespace')
        deadline_mono=_context_deadline(context_owner,deadline_mono)
        encoded,mime,language,task=body.get('audio_base64'),body.get('mime'),body.get('language'),body.get('task','transcribe')
        if not isinstance(encoded,str) or not 1<=len(encoded)<=((MAX_AUDIO+2)//3)*4:
            raise SpeechError('INVALID_REQUEST','Invalid bounded audio payload')
        if not isinstance(mime,str) or mime.split(';')[0].lower() not in ('audio/webm','audio/ogg','audio/wav','audio/x-wav','audio/mp4'):
            raise SpeechError('INVALID_REQUEST','Unsupported audio MIME type')
        mime=mime.split(';')[0].lower()
        if language in ('auto',''):language=None
        if language is not None and (not isinstance(language,str) or not re.fullmatch('[a-z]{2,3}',language)):
            raise SpeechError('INVALID_REQUEST','Invalid transcription language')
        if task not in ('transcribe','translate'):raise SpeechError('INVALID_REQUEST','Only transcription and translation into English are supported locally')
        try:raw=base64.b64decode(encoded,validate=True)
        except ValueError:raise SpeechError('INVALID_REQUEST','Audio is not valid base64') from None
        if not 0<len(raw)<=MAX_AUDIO:raise SpeechError('INVALID_REQUEST','Audio exceeds byte limit')
        valid = ((mime.startswith(('audio/wav','audio/x-wav')) and raw.startswith(b'RIFF') and raw[8:12]==b'WAVE')
                 or (mime.startswith('audio/webm') and raw.startswith(b'\x1a\x45\xdf\xa3'))
                 or (mime.startswith('audio/ogg') and raw.startswith(b'OggS'))
                 or (mime.startswith('audio/mp4') and raw[4:8]==b'ftyp'))
        if not valid:raise SpeechError('INVALID_REQUEST','Audio signature does not match its MIME type')
        engine, selected_model = dictation_models.resolve(body['model'], self.model_path, language, task) if 'model' in body else self._chosen(language, task)
        if engine == 'faster-whisper' and not ('model' in body and importlib.util.find_spec('faster_whisper') or 'model' not in body and self.status()['available']):raise SpeechError('NOT_SUPPORTED','El modelo local de transcripción o su motor no está disponible.')
        if not self._busy.acquire(False):raise SpeechError('BUSY','Local transcription is busy')
        context=None
        try:
            with self._lock:
                if self._closed:raise SpeechError('CANCELLED','Local transcription service is closed')
                if cancel_event is not None and cancel_event.is_set():raise SpeechError('CANCELLED','Local transcription lease was cancelled')
                if explicit:
                    identity=hashlib.sha256(request_id.encode('utf-8')).digest()
                    if identity in self._used_request_ids:raise SpeechError('REQUEST_ID_REUSED','Transcription request_id has already been used; use a new ID')
                    if len(self._used_request_ids)>=MAX_REQUEST_IDS:raise SpeechError('REQUEST_ID_LIMIT','Explicit transcription ID capacity reached; restart the service before using new IDs')
                    self._used_request_ids.add(identity)
                context=_ASRRequest(request_id,context_owner,deadline_mono,cancel_event=cancel_event)
                self._requests[request_id]=context
            request={'audio_base64':encoded,'model_path':str(selected_model),'language':language,'task':task,'engine':engine}
            try:result=self._execute(request,_context=context,wait_for_io=deadline_mono is None and cancel_event is None)
            except SpeechError as exc:
                if 'model' in body or selected_model==self.model_path or exc.code not in ('PROCESS_FAILURE','INVALID_REQUEST','NOT_SUPPORTED'):raise
                # A damaged download must not leave AXX deaf: use the shipped recognizer until the next start.
                self._preferred_broken=self.preferred();LOG.warning('Chosen recognizer failed: %s',exc)
                request.update(model_path=str(self.model_path),engine='faster-whisper');context.completed=False
                result=self._execute(request,_context=context,wait_for_io=deadline_mono is None and cancel_event is None)
            if context.is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled')
            result=dict(result)
            result['request_id']=request_id
            result['input_sha256']=hashlib.sha256(raw).hexdigest()
            result.setdefault('timings_ms',{})['service_total']=round((time.monotonic()-started)*1000)
            if context.deadline_mono is not None and time.monotonic()>=context.deadline_mono:
                raise SpeechError('DEADLINE_EXCEEDED','Transcription lease expired before delivery')
            if context.is_cancelled():raise SpeechError('CANCELLED','Local transcription lease was cancelled before delivery')
            return result
        finally:
            if context is not None:
                with self._lock:
                    context.completed=True
                    if self._requests.get(request_id) is context:self._requests.pop(request_id,None)
            self._busy.release()

    def _execute(self,request,*,_context=None,wait_for_io=True):
        context=_context or _ASRRequest(AUTO_REQUEST_PREFIX+uuid.uuid4().hex)
        if not self._io_lock.acquire(blocking=wait_for_io):raise SpeechError('BUSY','Local transcription worker is busy')
        try:
            if self._closed:raise SpeechError('CANCELLED','Local transcription service is closed')
            if context.is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled before dispatch')
            if context.deadline_mono is not None and time.monotonic()>=context.deadline_mono:
                raise SpeechError('DEADLINE_EXCEEDED','Transcription lease already expired')
            if not self._worker or self._worker[0].poll() is not None:
                self._stop_worker()
                command=([sys.executable,'--transcribe-worker'] if getattr(sys,'frozen',False)
                         else [sys.executable,'-m','backend.server','--transcribe-worker'])
                env=os.environ.copy();env.pop('AXX_HOST_TOKEN',None)
                env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
                # Someone is waiting for these short decodes: a render at normal priority doubled their time on the owner's PC.
                process,job=spawn_managed_process(command,creationflags=getattr(subprocess,'ABOVE_NORMAL_PRIORITY_CLASS',0),
                    stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    env=env,cwd=str(Path(__file__).resolve().parents[2]))
                responses=queue.Queue()
                def read_responses():
                    try:
                        while True:
                            line=process.stdout.readline(MAX_WORKER_OUTPUT+1)
                            responses.put(line)
                            if not line or len(line)>MAX_WORKER_OUTPUT:break
                    except (OSError,ValueError):
                        responses.put(b'')
                reader=threading.Thread(target=read_responses,name='axx-asr-output',daemon=True)
                reader.start()
                with self._lock:
                    self._worker=(process,job,responses,reader)
                    self._worker_pid=getattr(process,'pid',None)
                    self._worker_started_at=time.monotonic()
                    self._last_activity=time.monotonic()
            process,job,responses,reader=self._worker
            is_cancelled=context.is_cancelled;healthy=False
            with self._lock:
                context.process,context.job=process,job
                if self._closed:context.cancelled.set()
                self._active=context
            writer = None
            try:
                encoded=json.dumps(request,ensure_ascii=False).encode('utf-8')
                if len(encoded)>=MAX_WORKER_REQUEST:raise SpeechError('INVALID_REQUEST','Transcription worker request exceeds limit')
                deadline=context.deadline_mono if context.deadline_mono is not None else time.monotonic()+90
                write_errors = queue.Queue(maxsize=1)
                def write_request():
                    try:
                        if not is_cancelled():process.stdin.write(encoded+b'\n');process.stdin.flush()
                    except (OSError,ValueError):write_errors.put(True)
                writer=threading.Thread(target=write_request,name='axx-asr-input',daemon=True)
                writer.start()
                while True:
                    if is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled')
                    if time.monotonic()>=deadline:raise SpeechError('DEADLINE_EXCEEDED','Local transcription exceeded its request deadline')
                    if not write_errors.empty():raise SpeechError('PROCESS_FAILURE','Local transcription worker input failed')
                    try:line=responses.get(timeout=.025)
                    except queue.Empty:
                        if is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled')
                        if process.poll() is not None and not reader.is_alive():
                            raise SpeechError('PROCESS_FAILURE','Local transcription worker exited without a response')
                        continue
                    if is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled')
                    if time.monotonic()>=deadline:raise SpeechError('DEADLINE_EXCEEDED','Local transcription exceeded its request deadline')
                    if not line:raise SpeechError('PROCESS_FAILURE','Local transcription worker returned no response')
                    if len(line)>MAX_WORKER_OUTPUT:raise SpeechError('INVALID_RESPONSE','Transcription output exceeded limit')
                    try:response=json.loads(line)
                    except (ValueError,UnicodeError):raise SpeechError('PROCESS_FAILURE','Local transcription worker returned no valid response') from None
                    if not isinstance(response,dict) or type(response.get('ok')) is not bool:
                        raise SpeechError('INVALID_RESPONSE','Local transcription worker returned an invalid response')
                    if response['ok'] and not isinstance(response.get('result'),dict):
                        raise SpeechError('INVALID_RESPONSE','Local transcription worker returned no result')
                    healthy=True
                    if is_cancelled():raise SpeechError('CANCELLED','Local transcription was cancelled')
                    if not response.get('ok'):
                        error=response.get('error',{});raise SpeechError(error.get('code','PROCESS_FAILURE'),error.get('message','Transcription failed'))
                    return response['result']
            finally:
                with self._lock:
                    context.completed=True
                    if self._active is context:self._active=None
                if not healthy or is_cancelled() or process.poll() is not None:self._stop_worker()
                if writer:
                    writer.join(1)
                    if writer.is_alive():
                        self._stop_worker()
                        writer.join(1)
                        raise SpeechError('PROCESS_FAILURE','Local transcription worker input did not finish')
        finally:
            with self._lock:
                context.completed=True
                self._last_activity=time.monotonic()
                alive=bool(self._worker and self._worker[0].poll() is None)
            if alive and not self._closed:self._arm_idle_timer()
            self._io_lock.release()

    def _stop_worker(self):
        with self._lock:
            timer,self._idle_timer=self._idle_timer,None
            worker=self._worker;self._worker=None;self._worker_pid=None
        if timer:timer.cancel()
        if not worker:return
        process,job,_,reader=worker
        if process.poll() is None:terminate_process_tree(process,job)
        if job:job.close()
        reader.join(1)
        for pipe in (process.stdin,process.stdout):
            try:pipe.close()
            except (OSError,ValueError):pass
