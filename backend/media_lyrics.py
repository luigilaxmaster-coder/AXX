"""Bounded, read-only LRCLIB lookup. No audio, account credentials or disk cache."""
from __future__ import annotations

from collections import OrderedDict
import copy
import json
import math
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

MAX_BYTES = 512 * 1024
USER_AGENT = 'AXX Desktop (https://github.com/luigilaxmaster-coder/AXX)'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def signature(body):
    if not isinstance(body, dict) or set(body) - {'title', 'artist', 'album', 'duration'}:
        raise ValueError('Invalid lyrics metadata')
    result = {}
    for key in ('title', 'artist', 'album'):
        value = body.get(key, '')
        if not isinstance(value, str) or len(value) > 300 or any(ord(c) < 32 for c in value):
            raise ValueError('Invalid lyrics metadata')
        result[key] = value.strip()
    duration = body.get('duration', 0)
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or not 0 <= duration <= 3600:
        raise ValueError('Invalid lyrics duration')
    result['duration'] = round(duration, 2)
    return result


def normalized(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def parse_lrc(text):
    if not isinstance(text, str) or len(text) > 180000:
        return []
    offset = re.search(r'\[offset:([+-]?\d{1,6})\]', text, re.I)
    shift = int(offset[1]) / 1000 if offset else 0
    lines = []
    for raw in text.splitlines()[:4000]:
        tags = list(re.finditer(r'\[(\d{1,3}):([0-5]\d)(?:[.:](\d{1,3}))?\]', raw))
        if not tags:
            continue
        value = raw[tags[-1].end():].strip()[:1500]
        for tag in tags:
            fraction = float('0.' + tag[3]) if tag[3] else 0
            at = int(tag[1]) * 60 + int(tag[2]) + fraction + shift
            if 0 <= at <= 3600:
                lines.append({'at': round(at, 3), 'text': value})
    return sorted(lines[:4000], key=lambda line: line['at'])


def project(record, requested):
    if not isinstance(record, dict):
        raise ValueError('Invalid lyrics response')
    # Reject a different recording instead of animating a plausible but wrong lyric.
    for local, remote in (('title', 'trackName'), ('artist', 'artistName')):
        if not isinstance(record.get(remote), str) or normalized(requested[local]) != normalized(record[remote]):
            return {'state': 'missing', 'reason': 'No hay una coincidencia exacta de canción y artista.'}
    duration = record.get('duration')
    if requested['duration'] and (isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or abs(duration - requested['duration']) > 2):
        return {'state': 'missing', 'reason': 'La duración pertenece a otra versión de la canción.'}
    if record.get('instrumental') is True:
        return {'state': 'instrumental', 'lines': [], 'plain': ''}
    lines = parse_lrc(record.get('syncedLyrics'))
    plain = record.get('plainLyrics')
    plain = plain[:180000] if isinstance(plain, str) else ''
    return {'state': 'synced' if lines else 'plain' if plain else 'missing', 'lines': lines, 'plain': '' if lines else plain,
            'record_id': record.get('id') if isinstance(record.get('id'), int) else None}


class LyricsService:
    def __init__(self, fetch=None, clock=time.monotonic):
        self._fetch = fetch or self._request
        self._clock = clock
        self._lock = threading.Lock()
        self._cache = OrderedDict()
        self._inflight = set()
        self._next_request = 0
        self._cooldown = 0

    @staticmethod
    def _request(metadata):
        query = {'track_name': metadata['title'], 'artist_name': metadata['artist']}
        if metadata['album']:
            query['album_name'] = metadata['album']
        if metadata['duration'] >= 1:
            query['duration'] = str(metadata['duration'])
        url = 'https://lrclib.net/api/get?' + urllib.parse.urlencode(query)
        req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
        with urllib.request.build_opener(NoRedirect).open(req, timeout=10) as response:
            if response.headers.get_content_type() != 'application/json':
                raise ValueError('Unexpected lyrics content type')
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError('Oversized lyrics response')
            return json.loads(data.decode('utf-8'))

    def lookup(self, body):
        metadata = signature(body)
        if not metadata['title'] or not metadata['artist']:
            return {'state': 'metadata_required', 'reason': 'Windows no publica canción y artista. Puedes corregirlos aquí.'}
        key = tuple(metadata.values())
        with self._lock:
            now = self._clock()
            cached = self._cache.get(key)
            if cached and cached[0] > now:
                self._cache.move_to_end(key)
                return copy.deepcopy(cached[1])
            if key in self._inflight or len(self._inflight) >= 2 or now < max(self._cooldown, self._next_request):
                return {'state': 'busy', 'retry_after': max(2, min(300, math.ceil(max(self._cooldown, self._next_request) - now)))}
            self._inflight.add(key)
            self._next_request = now + 1
        try:
            result = project(self._fetch(metadata), metadata)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                result = {'state': 'missing', 'reason': 'Esta canción aún no tiene letra en LRCLIB.'}
            else:
                delay = error.headers.get('Retry-After', '') if error.headers else ''
                delay = min(3600, max(30, int(delay))) if delay.isdigit() else 60
                with self._lock:
                    self._cooldown = self._clock() + delay
                result = {'state': 'unavailable', 'retry_after': delay}
        except (OSError, ValueError, UnicodeError):
            result = {'state': 'unavailable', 'retry_after': 30}
        finally:
            with self._lock:
                self._inflight.discard(key)
        result['source'] = 'LRCLIB'
        with self._lock:
            ttl = 21600 if result['state'] in ('synced', 'plain', 'instrumental') else result.get('retry_after', 300)
            self._cache[key] = (self._clock() + ttl, copy.deepcopy(result))
            self._cache.move_to_end(key)
            while len(self._cache) > 64:
                self._cache.popitem(last=False)
        return result


service = LyricsService()
