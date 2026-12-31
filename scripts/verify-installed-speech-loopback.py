"""Verify installed local Piper -> Whisper with synthetic speech, without microphone or playback."""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.connect.mcp_server import LocalAxxClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/functional/installed-speech.json')
    args = parser.parse_args()
    descriptor = LocalAxxClient()._descriptor()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(method, path, body=None):
        req = urllib.request.Request('http://127.0.0.1:' + str(descriptor['port']) + path,
            data=None if body is None else json.dumps(body).encode(), method=method,
            headers={'Authorization': 'Bearer ' + descriptor['token'], 'Content-Type': 'application/json'})
        with opener.open(req, timeout=100) as response:
            raw = response.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError('Oversize speech response')
            return json.loads(raw)
    report = {'scope': 'INSTALLED_SYNTHETIC_LOCAL_AUDIO', 'microphone': 'NOT_USED',
              'physical_audio': 'NOT_VERIFIED', 'playback': False, 'model_download': False,
              'instance_id': descriptor['instance_id']}
    began = time.monotonic()
    try:
        voices = request('GET', '/axx-api/speech/voices').get('voices', [])
        voice = next((r['name'] for r in voices if r['name'] == 'piper:es_ES-carlfm-x_low'), None)
        if not voice:
            raise RuntimeError('Installed lightweight Spanish Piper voice unavailable')
        audio = request('POST', '/axx-api/speech/synthesize', {
            'text': 'Axx está listo para una prueba de voz.', 'voice': voice, 'rate': 0, 'volume': 100})
        wav = base64.b64decode(audio['audio_base64'], validate=True)
        if not wav.startswith(b'RIFF') or len(wav) <= 44:
            raise ValueError('Invalid generated WAV')
        report.update(tts_verified=True, voice=voice, audio_sha256=hashlib.sha256(wav).hexdigest(),
                      audio_bytes=len(wav), tts_seconds=round(time.monotonic() - began, 2))
        transcript = request('POST', '/axx-api/speech/transcribe', {
            'audio_base64': audio['audio_base64'], 'mime': audio.get('mime', 'audio/wav'),
            'language': 'es', 'task': 'transcribe'})
        text = transcript.get('text', '').strip()
        report.update(asr_verified=bool(text), synthetic_transcript=text,
                      total_seconds=round(time.monotonic() - began, 2))
        report['verified'] = bool(text)
    except Exception as exc:
        report.update(verified=False, error_type=type(exc).__name__,
                      http_status=getattr(exc, 'code', None))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report.get('verified') else 1


if __name__ == '__main__':
    raise SystemExit(main())
