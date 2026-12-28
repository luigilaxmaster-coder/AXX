"""Real-time token-by-token streaming for Ollama Cloud and local Ollama APIs.

Credentials remain strictly inside the native backend (loaded from DPAPI into
process env by provider_settings.load_credentials). Never logs or returns keys.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

MAX_PROMPT_BYTES = 120_000
MAX_RESPONSE_BYTES = 64_000
MAX_DELTAS = 4096
MAX_ACTIVE_STREAMS = 4
COMPLETED_TTL_SECONDS = 60.0
LOCAL_OLLAMA_ROOT = 'http://127.0.0.1:11434'
OLLAMA_CLOUD_V1 = 'https://ollama.com/v1'
_REQUEST_ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,128}$')
_OPEN_THINK_RE = re.compile(r'<think>', re.I)
_CLOSE_THINK_RE = re.compile(r'</think>', re.I)


class OllamaStreamError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _ThinkTagFilter:
    """Incrementally strips <think>...</think> blocks for spoken voice turns."""

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.in_think = False
        self.buffer = ''

    def feed(self, text: str) -> str:
        if not self.enabled or not text:
            return text
        self.buffer += text
        out = []
        while self.buffer:
            if self.in_think:
                m = _CLOSE_THINK_RE.search(self.buffer)
                if not m:
                    # Keep short tail in case </think> spans chunks
                    if len(self.buffer) > 16:
                        self.buffer = self.buffer[-16:]
                    break
                self.buffer = self.buffer[m.end():]
                self.in_think = False
            else:
                m = _OPEN_THINK_RE.search(self.buffer)
                if not m:
                    # Hold back partial prefix of "<think>"
                    hold = 0
                    low = self.buffer.lower()
                    for k in range(min(6, len(low)), 0, -1):
                        if '<think>'.startswith(low[-k:]):
                            hold = k
                            break
                    if hold:
                        out.append(self.buffer[:-hold])
                        self.buffer = self.buffer[-hold:]
                    else:
                        out.append(self.buffer)
                        self.buffer = ''
                    break
                out.append(self.buffer[:m.start()])
                self.buffer = self.buffer[m.end():]
                self.in_think = True
        return ''.join(out)

    def flush(self) -> str:
        if not self.enabled or self.in_think:
            self.buffer = ''
            return ''
        rest = self.buffer
        self.buffer = ''
        return rest


def _is_local_ollama_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'http' and host in ('127.0.0.1', 'localhost', '::1') and parsed.port == 11434


def _is_ollama_cloud_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme == 'https' and (parsed.hostname or '').lower() == 'ollama.com'


def _fetch_local_ollama_models(timeout: float = 1.5) -> set[str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    req = urllib.request.Request(LOCAL_OLLAMA_ROOT + '/api/tags', headers={'Accept': 'application/json'})
    try:
        with opener.open(req, timeout=timeout) as resp:
            if getattr(resp, 'status', 200) != 200:
                return set()
            data = json.loads(resp.read(512 * 1024).decode('utf-8'))
            return {
                str(item['name'])
                for item in data.get('models', [])
                if isinstance(item, dict) and isinstance(item.get('name'), str) and item['name']
            }
    except Exception:
        return set()


class OllamaStreamService:
    def __init__(self, *, local_tags_fetcher=None):
        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)
        self._streams: dict[str, dict] = {}
        self._request_to_stream: dict[str, str] = {}
        self._closed = False
        self._tags_cache: tuple[float, set[str]] = (0.0, set())
        self._local_tags_fetcher = local_tags_fetcher or _fetch_local_ollama_models

    def list_local_models(self, force: bool = False) -> set[str]:
        now = time.monotonic()
        with self._lock:
            cached_at, cached = self._tags_cache
            if not force and now - cached_at < 15.0:
                return set(cached)
        models = set(self._local_tags_fetcher())
        with self._lock:
            self._tags_cache = (now, set(models))
        return models

    def _evict_locked(self) -> None:
        now = time.monotonic()
        expired = [
            sid for sid, st in self._streams.items()
            if st['done'] and now - st['finished_at'] > COMPLETED_TTL_SECONDS
        ]
        for sid in expired:
            st = self._streams.pop(sid, None)
            if st and st.get('request_id'):
                self._request_to_stream.pop(st['request_id'], None)

    @staticmethod
    def _validate_body(body):
        if not isinstance(body, dict):
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid stream request body')
        allowed = {'model', 'messages', 'request_id', 'provider_name', 'max_tokens', 'voice_turn', 'temperature'}
        if set(body) - allowed:
            raise OllamaStreamError('INVALID_REQUEST', 'Unsupported stream fields')
        model = body.get('model')
        if not isinstance(model, str) or not 1 <= len(model.strip()) <= 200 or any(ord(c) < 32 for c in model):
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid model name')
        model = model.strip()
        messages = body.get('messages')
        if not isinstance(messages, list) or not 1 <= len(messages) <= 32:
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid chat messages')
        total_bytes = 0
        clean_messages = []
        for msg in messages:
            if not isinstance(msg, dict):
                raise OllamaStreamError('INVALID_REQUEST', 'Invalid message entry')
            role = msg.get('role')
            content = msg.get('content')
            if role not in ('system', 'user', 'assistant') or not isinstance(content, str):
                raise OllamaStreamError('INVALID_REQUEST', 'Invalid message role or content')
            total_bytes += len(content.encode('utf-8'))
            if total_bytes > MAX_PROMPT_BYTES:
                raise OllamaStreamError('INVALID_REQUEST', 'Prompt exceeds streaming size limit')
            clean_messages.append({'role': role, 'content': content})
        request_id = body.get('request_id')
        if request_id is not None:
            if not isinstance(request_id, str) or not _REQUEST_ID_RE.fullmatch(request_id):
                raise OllamaStreamError('INVALID_REQUEST', 'Invalid request_id')
        provider_name = body.get('provider_name', '')
        if not isinstance(provider_name, str) or len(provider_name) > 120:
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid provider_name')
        max_tokens = body.get('max_tokens')
        if max_tokens is not None and (type(max_tokens) is not int or not 1 <= max_tokens <= 8192):
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid max_tokens')
        temperature = body.get('temperature')
        if temperature is not None and (type(temperature) not in (int, float) or not 0 <= float(temperature) <= 2):
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid temperature')
        voice_turn = body.get('voice_turn', False)
        if type(voice_turn) is not bool:
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid voice_turn flag')
        return {
            'model': model,
            'messages': clean_messages,
            'request_id': request_id or uuid.uuid4().hex,
            'provider_name': provider_name.strip(),
            'max_tokens': max_tokens,
            'temperature': float(temperature) if temperature is not None else None,
            'voice_turn': voice_turn,
        }

    def _resolve_target(self, config: dict, req: dict) -> dict:
        providers = [p for p in (config or {}).get('providers', []) if isinstance(p, dict) and p.get('enabled') is True]
        name = req['provider_name']
        model = req['model']

        if name:
            entry = next((p for p in providers if p.get('name') == name), None)
            if entry is not None:
                url = str(entry.get('base_url', '')).rstrip('/')
                kind = entry.get('kind')
                if kind == 'ollama_cloud' or _is_ollama_cloud_url(url):
                    api_key = os.environ.get(str(entry.get('api_key_env', '')), '')
                    if not api_key:
                        raise OllamaStreamError('AUTH_REQUIRED', 'Ollama Cloud API key is missing')
                    return {
                        'mode': 'cloud',
                        'url': OLLAMA_CLOUD_V1 + '/chat/completions',
                        'api_key': api_key,
                        'provider': name,
                        'model': model,
                    }
                if _is_local_ollama_url(url):
                    return {
                        'mode': 'local',
                        'url': LOCAL_OLLAMA_ROOT + '/api/chat',
                        'api_key': '',
                        'provider': name,
                        'model': model,
                    }
                raise OllamaStreamError('STREAM_UNSUPPORTED', 'Selected provider does not support Ollama streaming')
            if name != 'ollama-local':
                raise OllamaStreamError('STREAM_UNSUPPORTED', 'Unknown provider for Ollama streaming')

        # 1. Exact model match on an enabled Ollama Cloud provider
        cloud_match = next(
            (p for p in providers
             if (p.get('kind') == 'ollama_cloud' or _is_ollama_cloud_url(str(p.get('base_url', ''))))
             and p.get('model') == model),
            None,
        )
        if cloud_match is not None and name != 'ollama-local':
            api_key = os.environ.get(str(cloud_match.get('api_key_env', '')), '')
            if not api_key:
                raise OllamaStreamError('AUTH_REQUIRED', 'Ollama Cloud API key is missing')
            return {
                'mode': 'cloud',
                'url': OLLAMA_CLOUD_V1 + '/chat/completions',
                'api_key': api_key,
                'provider': str(cloud_match.get('name') or 'ollama-cloud'),
                'model': model,
            }

        # 2. Local Ollama match (configured or installed locally on 127.0.0.1:11434)
        local_provider = next(
            (p for p in providers if _is_local_ollama_url(str(p.get('base_url', '')))),
            None,
        )
        if local_provider is not None:
            if local_provider.get('model') == model or model in self.list_local_models():
                return {
                    'mode': 'local',
                    'url': LOCAL_OLLAMA_ROOT + '/api/chat',
                    'api_key': '',
                    'provider': str(local_provider.get('name') or 'ollama-local'),
                    'model': model,
                }

        raise OllamaStreamError('STREAM_UNSUPPORTED', 'Selected provider/model does not support Ollama streaming')

    def start_stream(self, config: dict, body: dict) -> dict:
        req = self._validate_body(body)
        target = self._resolve_target(config, req)
        stream_id = uuid.uuid4().hex
        with self._lock:
            if self._closed:
                raise OllamaStreamError('CANCELLED', 'Stream service is closed')
            self._evict_locked()
            active = sum(1 for st in self._streams.values() if not st['done'])
            if active >= MAX_ACTIVE_STREAMS:
                raise OllamaStreamError('BUSY', 'Too many active Ollama streams')
            state = {
                'id': stream_id,
                'request_id': req['request_id'],
                'deltas': [],
                'bytes': 0,
                'done': False,
                'reason': '',
                'error': None,
                'route': {
                    'provider': target['provider'],
                    'model': target['model'],
                    'streamed_ollama': True,
                    'mode': target['mode'],
                },
                'created_at': time.monotonic(),
                'finished_at': 0.0,
                'first_token_ms': None,
                'cancelled': threading.Event(),
                'response': None,
            }
            self._streams[stream_id] = state
            self._request_to_stream[req['request_id']] = stream_id

        threading.Thread(
            target=self._run_stream,
            args=(state, target, req),
            name='axx-ollama-stream',
            daemon=True,
        ).start()
        return {
            'stream_id': stream_id,
            'request_id': req['request_id'],
            'route': dict(state['route']),
        }

    def _append_delta(self, state: dict, text: str) -> None:
        if not text:
            return
        raw_len = len(text.encode('utf-8'))
        with self._lock:
            if state['cancelled'].is_set():
                return
            state['bytes'] += raw_len
            if state['bytes'] > MAX_RESPONSE_BYTES or len(state['deltas']) >= MAX_DELTAS:
                raise OllamaStreamError('LIMIT_EXCEEDED', 'Streaming response exceeded its limit')
            if state['first_token_ms'] is None:
                state['first_token_ms'] = round((time.monotonic() - state['created_at']) * 1000)
            state['deltas'].append(text)
            self._changed.notify_all()

    def _run_stream(self, state: dict, target: dict, req: dict) -> None:
        think_filter = _ThinkTagFilter(enabled=req['voice_turn'])
        reason = 'stop'
        error = None
        response = None
        try:
            if target['mode'] == 'cloud':
                payload = {
                    'model': target['model'],
                    'messages': req['messages'],
                    'stream': True,
                }
                if req['max_tokens'] is not None:
                    payload['max_tokens'] = req['max_tokens']
                if req['temperature'] is not None:
                    payload['temperature'] = req['temperature']
                headers = {
                    'Content-Type': 'application/json',
                    'Accept': 'text/event-stream',
                    'Authorization': 'Bearer ' + target['api_key'],
                }
                opener = urllib.request.build_opener(_NoRedirect())
            else:
                payload = {
                    'model': target['model'],
                    'messages': req['messages'],
                    'stream': True,
                    'keep_alive': '30m',
                }
                options = {}
                if req['max_tokens'] is not None:
                    options['num_predict'] = req['max_tokens']
                if req['temperature'] is not None:
                    options['temperature'] = req['temperature']
                if options:
                    payload['options'] = options
                headers = {
                    'Content-Type': 'application/json',
                    'Accept': 'application/x-ndjson',
                }
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

            http_req = urllib.request.Request(
                target['url'],
                data=json.dumps(payload).encode('utf-8'),
                headers=headers,
                method='POST',
            )
            response = opener.open(http_req, timeout=60)
            with self._lock:
                state['response'] = response
                if state['cancelled'].is_set():
                    try:
                        response.close()
                    except OSError:
                        pass
                    return

            while not state['cancelled'].is_set():
                line = response.readline(1024 * 1024)
                if not line:
                    break
                text_line = line.decode('utf-8', errors='replace').strip()
                if not text_line or text_line.startswith(':'):
                    continue
                if target['mode'] == 'cloud':
                    if not text_line.startswith('data:'):
                        continue
                    data_str = text_line[5:].strip()
                    if data_str == '[DONE]':
                        break
                    obj = json.loads(data_str)
                    if obj.get('error'):
                        msg = str(obj['error'].get('message', obj['error']) if isinstance(obj['error'], dict) else obj['error'])[:200]
                        raise OllamaStreamError('UPSTREAM_ERROR', msg)
                    choices = obj.get('choices') or []
                    if choices and isinstance(choices[0], dict):
                        choice = choices[0]
                        delta_obj = choice.get('delta') or {}
                        content = delta_obj.get('content')
                        if isinstance(content, str) and content:
                            filtered = think_filter.feed(content)
                            if filtered:
                                self._append_delta(state, filtered)
                        fr = choice.get('finish_reason')
                        if isinstance(fr, str) and fr:
                            reason = fr
                            break
                else:
                    obj = json.loads(text_line)
                    if obj.get('error'):
                        raise OllamaStreamError('UPSTREAM_ERROR', str(obj['error'])[:200])
                    msg_obj = obj.get('message') or {}
                    content = msg_obj.get('content')
                    if isinstance(content, str) and content:
                        filtered = think_filter.feed(content)
                        if filtered:
                            self._append_delta(state, filtered)
                    if obj.get('done') is True:
                        dr = obj.get('done_reason')
                        if isinstance(dr, str) and dr:
                            reason = dr
                        break

            tail = think_filter.flush()
            if tail and not state['cancelled'].is_set():
                self._append_delta(state, tail)
        except OllamaStreamError as exc:
            if not state['cancelled'].is_set():
                error = {'code': exc.code, 'message': str(exc)}
        except urllib.error.HTTPError as exc:
            if not state['cancelled'].is_set():
                error = {'code': 'UPSTREAM_HTTP', 'message': f'Ollama returned HTTP {exc.code}'}
        except (OSError, ValueError, urllib.error.URLError) as exc:
            if not state['cancelled'].is_set():
                error = {'code': 'STREAM_ERROR', 'message': str(exc)[:200] or 'Ollama stream failed'}
        finally:
            if response is not None:
                try:
                    response.close()
                except OSError:
                    pass
            with self._lock:
                state['response'] = None
                if state['cancelled'].is_set() and error is None:
                    error = {'code': 'CANCELLED', 'message': 'Stream cancelled'}
                state['reason'] = reason
                state['error'] = error
                state['done'] = True
                state['finished_at'] = time.monotonic()
                self._changed.notify_all()

    def poll_stream(self, body: dict) -> dict:
        if not isinstance(body, dict) or set(body) != {'stream_id', 'after'}:
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid stream poll request')
        sid = body['stream_id']
        after = body['after']
        if not isinstance(sid, str) or type(after) is not int or after < 0:
            raise OllamaStreamError('INVALID_REQUEST', 'Invalid stream cursor')
        with self._lock:
            state = self._streams.get(sid)
            if state is None:
                raise OllamaStreamError('INVALID_REQUEST', 'Stream expired or unknown')
            if after > len(state['deltas']):
                raise OllamaStreamError('INVALID_REQUEST', 'Stream cursor ahead of output')
            self._changed.wait_for(lambda: state['done'] or len(state['deltas']) > after, timeout=0.5)
            deltas = state['deltas'][after:after + 64]
            next_cursor = after + len(deltas)
            return {
                'deltas': deltas,
                'next': next_cursor,
                'done': state['done'] and next_cursor == len(state['deltas']),
                'reason': state['reason'] or 'stop',
                'error': state['error'],
                'route': dict(state['route']),
                'first_token_ms': state['first_token_ms'],
            }

    def cancel(self, request_id: str) -> int:
        with self._lock:
            sid = self._request_to_stream.get(request_id)
            state = self._streams.get(sid) if sid else None
            if state is None or state['done']:
                return 0
            state['cancelled'].set()
            resp = state.get('response')
            self._changed.notify_all()
        if resp is not None:
            try:
                resp.close()
            except OSError:
                pass
        return 1

    def close(self) -> None:
        with self._lock:
            self._closed = True
            active = list(self._streams.values())
            for st in active:
                st['cancelled'].set()
            self._changed.notify_all()
        for st in active:
            resp = st.get('response')
            if resp is not None:
                try:
                    resp.close()
                except OSError:
                    pass
