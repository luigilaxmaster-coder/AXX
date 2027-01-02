"""Axx Hardened Sequential Failover Router.
Addresses findings H01 through H10.
Python 3.11+, standard library only.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import email.utils
import hashlib
import json
import logging
import math
import os
import ipaddress
from pathlib import Path
import re
import socket
import sqlite3
import statistics
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
import uuid

LOG = logging.getLogger('axx.router')
TASK_PROFILES = ('plan', 'parameters', 'repair', 'vision', 'code', 'writing', 'translation', 'chat')
OUTCOMES = ('succeeded', 'failed', 'user_confirmed', 'user_rejected')
MIN_TASK_OUTCOMES = 5
RECENT_ATTEMPTS = 24
RECENT_SECONDS = 86400
MIN_LATENCY_SAMPLES = 3


def profile_id(provider):
    # A changed endpoint/model must never inherit the old responder's quality score.
    identity = {key: provider.get(key) for key in ('name', 'base_url', 'model', 'protocol', 'route_kind')}
    if provider.get('credential_revision') is not None:
        identity['credential_revision'] = provider['credential_revision']
    if provider.get('kind') == 'freellmapi':
        identity['gateway_member_ids'] = sorted(provider.get('gateway_member_ids', []))
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:32]


def source_context_reason(provider):
    """Configured recipient eligibility, never an observation permission."""
    if provider.get('enabled') is not True:
        return 'disabled'
    if provider.get('candidate_only') is True:
        return 'candidate_only'
    if provider.get('kind') == 'freellmapi':
        return 'gateway_not_supported'
    if (provider.get('route_kind') != 'direct' or provider.get('protocol', 'openai') not in ('openai', 'anthropic')
            or urllib.parse.urlsplit(provider.get('base_url', '')).scheme not in ('http', 'https')):
        return 'unsupported_transport'
    if provider.get('allow_sensitive') is not True:
        return 'sensitive_not_allowed'
    return 'eligible'


def direct_local(provider: dict) -> bool:
    """An explicit direct route is required. A loopback cloud relay is not local."""
    if (provider.get('route_kind') != 'direct' or provider.get('cost_evidence') != 'direct_local'
            or provider.get('kind') in ('freellmapi', 'ollama_cloud')
            or str(provider.get('model', '')).strip().lower().endswith((':cloud', '-cloud'))
            or provider.get('remote_host') or provider.get('remote_model')):
        return False
    try:
        url = urllib.parse.urlsplit(provider.get('base_url', ''))
        return (url.scheme in ('http', 'https') and not url.username and not url.password
                and not url.query and not url.fragment and bool(url.hostname)
                and _is_local_endpoint(provider['base_url']))
    except (TypeError, ValueError, AttributeError):
        return False


def runs_local_model(provider: dict) -> bool:
    """The model itself runs on this computer; a loopback relay to a cloud model does not count."""
    if (provider.get('kind') in ('freellmapi', 'ollama_cloud')
            or str(provider.get('model', '')).strip().lower().endswith((':cloud', '-cloud'))):
        return False
    return provider.get('kind') == 'ollama' or _is_ollama_local_provider(provider) or direct_local(provider)


def without_local_models(config: dict | None) -> dict:
    config = config or {}
    return {**config, 'providers': [p for p in config.get('providers', [])
                                    if isinstance(p, dict) and not runs_local_model(p)]}


def automatic_free(provider):
    if provider.get('candidate_only') is True:
        return False
    if provider.get('billing_allowed', False) or provider.get('free_confirmed') is not True:
        return False
    if provider.get('kind') == 'freellmapi' and (provider.get('gateway_profile_verified') is not True
            or not str(provider.get('model', '')).startswith('auto:axx_') or provider.get('route_kind') != 'proxy'
            or not provider.get('gateway_attempt_limit')):
        return False
    return provider.get('cost_evidence') == 'free_tier' or direct_local(provider)


def effective_output_tokens(request: dict, provider: dict, *, automatic: bool) -> int | None:
    """Resolve an output target without expanding any configured ceiling."""
    task = str(request.get('axx_task', 'chat')).casefold()
    targets = {
        'classification': 96, 'classify': 96, 'tools': 256,
        'tool_selection': 256, 'delegation': 384, 'plan': 512,
        'grounding': 192, 'summary': 384, 'summarization': 384,
        'parameters': 256, 'repair': 1024, 'vision': 512,
        'code': 2048, 'cad': 8192, 'geometry': 8192,
    }
    if 'max_tokens' not in request and not automatic:
        return None
    target = request.get('max_tokens', targets.get(task, 1024))
    limits = [target]
    for key in ('max_output_tokens', 'model_max_output_tokens', 'global_max_output_tokens'):
        value = provider.get(key)
        if type(value) is int and value > 0:
            limits.append(value)
    return min(limits)


def reasoning_headroom(request: dict, payload: dict, provider: dict) -> int | None:
    """Larger output budget for one retry when a reasoning model spent a task target on thinking.

    Only an adaptive target (no caller ``max_tokens``) is raised, never above any configured
    ceiling. Returns None when there is nothing to raise.
    """
    current = payload.get('max_tokens')
    if 'max_tokens' in request or type(current) is not int or current <= 0:
        return None
    ceilings = [value for key in ('max_output_tokens', 'model_max_output_tokens', 'global_max_output_tokens')
                if type(value := provider.get(key)) is int and value > 0]
    ceiling = min(ceilings) if ceilings else (8192 if provider.get('kind') == 'ollama_cloud' else None)
    if ceiling is None:
        return None
    raised = min(ceiling, max(current * 4, 4096))
    return raised if raised > current else None


# Custom Exceptions with normalized error codes
class RouterError(Exception):
    code = 'PROCESS_FAILURE'
    def __init__(self, message: str, code: str | None = None, *, upstream_attempted: bool | None = None):
        super().__init__(message)
        self.upstream_attempted = upstream_attempted
        if code:
            self.code = code

class RequestError(RouterError):
    code = 'INVALID_REQUEST'

class Exhausted(RouterError):
    code = 'NO_PROVIDER_AVAILABLE'

    def __init__(self, message: str, *, upstream_attempted: bool | None = None,
                 diagnostics: list[dict[str, Any]] | None = None):
        super().__init__(message, upstream_attempted=upstream_attempted)
        self.diagnostics = diagnostics or []
        self.failure_category = 'no_provider_available'

class StateError(RouterError):
    code = 'STATE_UNAVAILABLE'

class PolicyBlocked(RouterError):
    code = 'UPSTREAM_POLICY'

class UpstreamError(RouterError):
    def __init__(self, status: int, retry_after: float = 0, is_policy: bool = False, message: str | None = None):
        msg = message or f'Upstream HTTP {status}'
        code = 'UPSTREAM_POLICY' if is_policy else ('UPSTREAM_AUTH' if status in (401, 403) else 'UPSTREAM_TEMPORARY')
        super().__init__(msg, code=code)
        self.status = status
        self.retry_after = retry_after
        self.is_policy = is_policy

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def visible_text(text: str) -> str:
    """Some models write their private reasoning inside the answer; it is never shown, kept or spoken."""
    return re.sub(r'(?is)\A\s*<think>.*?(?:</think>\s*|\Z)', '', text)


def parse_strict_json(raw_bytes: bytes) -> Any:
    """Parses JSON strictly forbidding NaN, Infinity, -Infinity (H02)."""
    def reject_constant(c):
        raise ValueError(f"Unacceptable non-standard JSON constant: {c}")
    return json.loads(raw_bytes.decode('utf-8'), parse_constant=reject_constant)

def retry_seconds(value: str | None) -> float:
    """Safely parses Retry-After header with 24h cap and timezone awareness (H03)."""
    if not value:
        return 0.0
    val_str = str(value).strip()
    try:
        f = float(val_str)
        if not math.isfinite(f) or f < 0:
            return 0.0
        return min(f, 86400.0)
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(val_str)
            if parsed.tzinfo is None:
                return 0.0
            now = dt.datetime.now(dt.timezone.utc)
            delta = (parsed - now).total_seconds()
            if not math.isfinite(delta) or delta < 0:
                return 0.0
            return min(delta, 86400.0)
        except (ValueError, TypeError, OverflowError):
            return 0.0

FAILURE_CATEGORIES = (
    'model_load_timeout',
    'inference_timeout',
    'memory_oom',
    'cpu_saturation',
    'model_swap',
    'provider_error',
    'cancelled',
    'planning_error',
    'adapter_defect',
)


def classify_failure(
    message: str,
    status: int | None = None,
    *,
    stage: str = 'inference',
    cancelled: bool = False,
    model_swap_detected: bool = False,
) -> str:
    """Classify runtime/provider failures into typed diagnostic categories without changing router error codes."""
    if cancelled:
        return 'cancelled'
    low = (message or '').casefold()
    if 'cancelled' in low or 'cancelado' in low:
        return 'cancelled'
    if status == 507 or any(
        tok in low
        for tok in (
            'out of memory',
            'oom',
            'requires more system memory',
            'not enough memory',
            'insufficient memory',
            'cuda out of memory',
            'kv cache',
        )
    ):
        return 'memory_oom'
    if status == 529 or any(
        tok in low for tok in ('cpu saturation', 'overloaded', 'too busy', 'server busy', 'resource_pressure')
    ):
        return 'cpu_saturation'
    is_timeout = status == 504 or any(tok in low for tok in ('timed out', 'timeout', 'deadline'))
    if stage == 'model_load' and (is_timeout or model_swap_detected):
        return 'model_load_timeout' if is_timeout else 'model_swap'
    if model_swap_detected and is_timeout:
        return 'model_swap'
    if is_timeout:
        return 'inference_timeout'
    if status in (400, 422) or any(tok in low for tok in ('output_schema', 'invalid request', 'tool_calls')):
        return 'planning_error'
    if status is not None and 400 <= status <= 599:
        return 'provider_error'
    if any(tok in low for tok in ('adapter', 'invalid inference worker', 'exited without a result')):
        return 'adapter_defect'
    return 'provider_error'


def _is_loopback_http(base_url: str) -> bool:
    u = urllib.parse.urlsplit(base_url)
    return u.scheme == 'http' and u.hostname in ('127.0.0.1', 'localhost')


def _is_ollama_local_provider(provider: dict) -> bool:
    base_url = str(provider.get('base_url') or '')
    if not _is_loopback_http(base_url):
        return False
    u = urllib.parse.urlsplit(base_url)
    if not u.path.rstrip('/').endswith('/v1'):
        return False
    name = str(provider.get('name') or '').casefold()
    return ('ollama' in name) or (u.port == 11434) or bool(provider.get('warm_load_ollama'))


def local_choice_schema(labels: list[str]) -> dict:
    """An exact, bounded choice. Labels do not confer execution authority."""
    if (not isinstance(labels, list) or not 2 <= len(labels) <= 32
            or any(not isinstance(x, str) or not x.isprintable() or not x.strip() or len(x) > 128 for x in labels)
            or len({x.strip().casefold() for x in labels}) != len(labels)):
        raise RequestError('Expected distinct local choices')
    return {'type':'object', 'additionalProperties':False, 'required':['choice'],
            'properties':{'choice':{'type':'string', 'enum':list(labels)}}}


def _local_choice(provider, request):
    if (not _is_ollama_local_provider(provider) or provider.get('kind') != 'ollama'
            or provider.get('protocol') == 'anthropic' or 'effort' in request
            or request.get('stream') or request.get('tools')):
        return False
    try:
        schema = request['output_schema']
        return schema == local_choice_schema(schema['properties']['choice']['enum'])
    except (KeyError, TypeError, RequestError):
        return False


def _validate_local_choice(message, options):
    def unique_object(pairs):
        if len(pairs) != 1 or pairs[0][0] != 'choice':
            raise ValueError
        return dict(pairs)
    try:
        selection = json.loads(message['content'], object_pairs_hook=unique_object)
    except (ValueError, TypeError, KeyError, RecursionError):
        selection = None
    if (not isinstance(selection, dict) or selection['choice'] not in options
            or message.get('tool_calls')):
        raise UpstreamError(502, message='Invalid local choice')


def declared_text_variant(provider: dict, request: dict) -> bool:
    model = request.get('model')
    return bool(model and request.get('provider_name') == provider['name']
                and not provider.get('candidate_only') and not provider.get('native_only')
                and provider.get('kind') != 'freellmapi' and not _is_ollama_local_provider(provider)
                and any(isinstance(provider.get(k), list) and model in provider[k]
                        for k in ('fallback_models', 'models', 'supported_models')))


def _installed_ollama_variant(provider: dict, model: str) -> bool:
    """Only allow manual text variants actually stored on this loopback server."""
    if (not _is_ollama_local_provider(provider) or model.lower().endswith((':cloud', '-cloud'))
            or not re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', model)):
        return False
    from backend.ollama_models import _get
    base = provider['base_url'].rstrip('/').removesuffix('/v1')
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        rows = _get(opener, base + '/api/tags', timeout=1).get('models')
        if not isinstance(rows, list) or not any(isinstance(row, dict)
                and (row.get('name') or row.get('model')) == model
                and not (row.get('remote_model') or row.get('remote_host')) for row in rows):
            return False
        info = _get(opener, base + '/api/show', {'model': model}, timeout=1)
        return bool(info) and not (info.get('remote_model') or info.get('remote_host'))
    except (OSError, ValueError):
        return False


def _probe_ollama_ps(base_url: str, timeout: float = 2.0) -> list[str] | None:
    u = urllib.parse.urlsplit(base_url)
    root = f'{u.scheme}://{u.netloc}'
    req = urllib.request.Request(f'{root}/api/ps', method='GET')
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            data = parse_strict_json(resp.read(1024 * 1024))
            models = data.get('models') if isinstance(data, dict) else None
            if isinstance(models, list):
                return [str(m.get('name') or m.get('model') or '') for m in models if isinstance(m, dict)]
    except Exception:
        return None
    return None


def _warm_load_ollama_model(provider: dict, budget_s: float) -> dict[str, Any]:
    """Bounded loopback Ollama model-load stage so weight loading is measured separately from inference."""
    base_url = str(provider.get('base_url') or '')
    u = urllib.parse.urlsplit(base_url)
    root = f'{u.scheme}://{u.netloc}'
    model = str(provider.get('model') or '')
    loaded_before = _probe_ollama_ps(base_url, timeout=min(2.0, max(0.5, budget_s)))
    swap_detected = bool(loaded_before is not None and len(loaded_before) > 0 and model not in loaded_before)
    if loaded_before is not None and model in loaded_before:
        return {
            'warmed': False,
            'already_loaded': True,
            'model_load_ms': 0.0,
            'model_swap_detected': False,
            'loaded_models_before': loaded_before,
        }
    t0 = time.monotonic()
    payload = json.dumps({'model': model, 'prompt': '', 'keep_alive': '10m', 'stream': False}).encode('utf-8')
    req = urllib.request.Request(
        f'{root}/api/generate',
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=max(1.0, budget_s)) as resp:
            resp.read(1024 * 1024)
        return {
            'warmed': True,
            'already_loaded': False,
            'model_load_ms': round((time.monotonic() - t0) * 1000.0, 2),
            'model_swap_detected': swap_detected,
            'loaded_models_before': loaded_before,
        }
    except urllib.error.HTTPError as exc:
        body_text = ''
        try:
            body_text = exc.read(4096).decode('utf-8', errors='replace')
        except Exception:
            pass
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if exc.code in (404, 405, 501):
            return {
                'warmed': False,
                'already_loaded': False,
                'model_load_ms': elapsed_ms,
                'model_swap_detected': swap_detected,
                'loaded_models_before': loaded_before,
                'skipped': f'http_{exc.code}',
            }
        cat = classify_failure(body_text, exc.code, stage='model_load', model_swap_detected=swap_detected)
        err = UpstreamError(exc.code, message=f'Ollama warm-load HTTP {exc.code}: {body_text[:200]}')
        err.failure_category = cat
        err.stage_telemetry = {
            'provider': provider.get('name'),
            'model': model,
            'stage_failed': 'model_load',
            'model_load_ms': elapsed_ms,
            'model_swap_detected': swap_detected,
            'loaded_models_before': loaded_before,
            'failure_category': cat,
        }
        raise err from None
    except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
        cat = classify_failure(str(exc), 504, stage='model_load', model_swap_detected=swap_detected)
        err = UpstreamError(503, message=f'Ollama model load failed ({model}): {exc}')
        err.failure_category = cat
        err.stage_telemetry = {
            'provider': provider.get('name'),
            'model': model,
            'stage_failed': 'model_load',
            'model_load_ms': elapsed_ms,
            'model_swap_detected': swap_detected,
            'loaded_models_before': loaded_before,
            'failure_category': cat,
        }
        raise err from None

def _is_local_endpoint(base_url: str) -> bool:
    host = urllib.parse.urlsplit(base_url).hostname
    if host == 'localhost':
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or (ip.is_private and not ip.is_link_local and not ip.is_unspecified and not ip.is_multicast)
    except ValueError:
        return False

def _optional_auth(p):
    if p.get('kind') == 'freellmapi':
        return False
    return _is_loopback_http(p['base_url']) or (p.get('auth_optional') is True and _is_local_endpoint(p['base_url']))

def _anthropic_schema(node):
    """Anthropic structured output rejects minItems > 1 and maxItems (verified live); AXX validators re-check every bound."""
    if isinstance(node, dict):
        return {k: _anthropic_schema(v) for k, v in node.items() if k != 'maxItems' and not (k == 'minItems' and v > 1)}
    if isinstance(node, list):
        return [_anthropic_schema(v) for v in node]
    return node


def _prepare_http_request(provider: dict, body: dict):
    """Build URL, headers, and serialized JSON payload for OpenAI-compat or Anthropic."""
    anthropic = provider.get('protocol') == 'anthropic'
    url = provider['base_url'].rstrip('/') + ('/messages' if anthropic else '/chat/completions')
    body = dict(body)
    if not anthropic and 'output_schema' in body:
        if not _local_choice(provider, body):
            raise RequestError('Unsupported output schema for this endpoint')
        body['response_format'] = {'type':'json_schema', 'json_schema':{
            'name':'axx_choice', 'strict':True, 'schema':body.pop('output_schema')}}
    if anthropic:
        messages = body['messages']
        system = []
        converted = []
        for message in messages:
            role = message['role']
            if role == 'system':
                if not isinstance(message['content'], str):
                    raise RequestError('Anthropic system content must be text')
                system.append(message['content'])
                continue
            if role == 'tool':
                tool_use_id = message.get('tool_call_id')
                if not isinstance(tool_use_id, str) or not tool_use_id:
                    raise RequestError('Anthropic tool message requires tool_call_id')
                tool_content = message.get('content', '')
                if not isinstance(tool_content, str):
                    tool_content = json.dumps(tool_content, ensure_ascii=False)
                block = {'type': 'tool_result', 'tool_use_id': tool_use_id, 'content': tool_content}
                if converted and converted[-1]['role'] == 'user' and isinstance(converted[-1]['content'], list) and all(
                        isinstance(item, dict) and item.get('type') == 'tool_result' for item in converted[-1]['content']):
                    converted[-1]['content'].append(block)
                else:
                    converted.append({'role': 'user', 'content': [block]})
                continue
            if role == 'assistant' and message.get('tool_calls'):
                blocks = []
                if isinstance(message.get('content'), str) and message['content']:
                    blocks.append({'type': 'text', 'text': message['content']})
                for tc in message['tool_calls']:
                    fn = tc.get('function') if isinstance(tc, dict) else None
                    if not isinstance(fn, dict) or not isinstance(fn.get('name'), str):
                        continue
                    raw_args = fn.get('arguments', '{}')
                    try:
                        parsed_input = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args if isinstance(raw_args, dict) else {})
                    except Exception:
                        parsed_input = {}
                    if not isinstance(parsed_input, dict):
                        parsed_input = {}
                    blocks.append({'type': 'tool_use', 'id': str(tc.get('id') or 'tool_call'),
                                   'name': fn['name'], 'input': parsed_input})
                converted.append({'role': 'assistant', 'content': blocks})
                continue
            content = message['content']
            if isinstance(content, str):
                converted.append({'role': role, 'content': content})
                continue
            blocks = []
            for part in content:
                if part.get('type') == 'text' and isinstance(part.get('text'), str):
                    blocks.append({'type': 'text', 'text': part['text']})
                elif part.get('type') == 'image_url' and isinstance(part.get('image_url'), dict):
                    image_url = part['image_url'].get('url', '')
                    match = re.fullmatch(r'data:(image/(?:jpeg|png|gif|webp));base64,([A-Za-z0-9+/]+={0,2})', image_url)
                    if not match:
                        raise RequestError('Anthropic vision requires a bounded base64 image data URL')
                    try:
                        raw = base64.b64decode(match.group(2), validate=True)
                    except ValueError:
                        raise RequestError('Invalid base64 image') from None
                    if not raw or len(raw) > 5 * 1024 * 1024:
                        raise RequestError('Anthropic image exceeds the 5 MiB limit')
                    blocks.append({'type': 'image', 'source': {'type': 'base64', 'media_type': match.group(1), 'data': match.group(2)}})
                else:
                    raise RequestError('Unsupported Anthropic message content block')
            converted.append({'role': role, 'content': blocks})
        body['system'] = '\n\n'.join(system)
        if body['system'] and provider.get('prompt_caching', True) is not False:
            ttl = provider.get('cache_ttl')
            control = provider['cache_control'] if isinstance(provider.get('cache_control'), dict) else ({'type': 'ephemeral', 'ttl': ttl} if ttl else {'type': 'ephemeral'})
            body['system'] = [{'type': 'text', 'text': body['system'], 'cache_control': control}]
        body['messages'] = converted
        if body.get('tools'):
            body['tools'] = [{'name': tool['function']['name'], 'description': tool['function'].get('description', ''),
                              'input_schema': tool['function'].get('parameters', {'type': 'object'})}
                             for tool in body['tools']]
        body.setdefault('max_tokens', provider.get('max_output_tokens', 2048))
        if re.match(r'claude-[a-z]+-[5-9]', str(body.get('model', provider.get('model', '')))):
            body.pop('temperature', None)
        schema = body.pop('output_schema', None)
        effort = body.pop('effort', None)
        if schema is not None or effort is not None:
            config = dict(body.pop('output_config', {}) or {})
            if schema is not None:
                config['format'] = {'type': 'json_schema', 'schema': _anthropic_schema(schema)}
            if effort is not None:
                config['effort'] = effort
            body['output_config'] = config
    is_gemini = provider.get('kind') == 'gemini' or ('googleapis.com' in provider.get('base_url', ''))
    if is_gemini and isinstance(body.get('model'), str):
        if body['model'].startswith('models/'):
            body['model'] = body['model'].removeprefix('models/')
    body_bytes = json.dumps(body, allow_nan=False).encode('utf-8')
    key_env = provider.get('api_key_env')
    api_key = os.environ.get(key_env, '').strip() if key_env and not provider.get('legacy_loopback') else ''
    if not api_key and _is_loopback_http(provider['base_url']):
        api_key = 'ollama-local'
    headers = {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + api_key
    }
    if provider.get('legacy_loopback'):
        headers.pop('Authorization', None)
    if is_gemini and api_key:
        headers['x-goog-api-key'] = api_key
        headers['api-key'] = api_key
    if anthropic:
        headers.pop('Authorization', None)
        headers.update({'x-api-key': api_key, 'anthropic-version': '2023-06-01'})
    return anthropic, url, headers, body_bytes


def _whole_answer(response, provider: dict, anthropic: bool) -> dict:
    """Read an answer that comes in one piece."""
    # Enforce 7 MiB maximum payload reading (H01/H05)
    raw = response.read(7 * 1024 * 1024 + 1)
    if len(raw) > 7 * 1024 * 1024:
        raise UpstreamError(502, message="Response payload exceeds 7 MiB limit")
    try:
        data = parse_strict_json(raw)
        if provider.get('kind') == 'freellmapi' and isinstance(data, dict):
            routed = urllib.parse.unquote(response.headers.get('X-Routed-Via', ''))
            platform, separator, model = routed.partition('/')
            if (separator and 0 < len(platform) <= 80 and 0 < len(model) <= 200
                    and platform not in ('cache', 'idempotency', 'auto', 'fusion')):
                data['provider'], data['model'] = platform, model
        if anthropic:
            if isinstance(data.get('error'), dict):
                error = data['error']
                kind = str(error.get('type', 'upstream_error'))[:80]
                status = {'rate_limit_error': 429, 'authentication_error': 401,
                          'permission_error': 403, 'overloaded_error': 529,
                          'invalid_request_error': 400}.get(kind, 502)
                raise UpstreamError(status, message=f'Anthropic {kind}: {str(error.get("message", ""))[:500]}')
            blocks = data.get('content', [])
            if not isinstance(blocks, list) or any(not isinstance(part, dict) for part in blocks):
                raise UpstreamError(502, message='Invalid Anthropic response blocks')
            if not blocks:
                # Diagnose protocol failures without logging bodies, images,
                # credentials or private reasoning. A valid HTTP status alone
                # does not establish a successful model response.
                reason = str(data.get('stop_reason', 'absent'))[:80]
                fmt = 'chat_completions' if isinstance(data.get('choices'), list) else str(data.get('type', 'unknown'))[:80]
                raise UpstreamError(502, message=f'Anthropic returned no content (format={fmt}, stop_reason={reason})')
            message = {'role': 'assistant', 'content': ''.join(part.get('text', '') for part in blocks
                                                                if part.get('type') == 'text' and isinstance(part.get('text'), str))}
            calls = [{'type': 'function', 'id': part.get('id'),
                      'function': {'name': part.get('name'), 'arguments': json.dumps(part.get('input'), allow_nan=False)}}
                     for part in blocks if part.get('type') == 'tool_use']
            if calls:
                message['tool_calls'] = calls
            usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
            return {'model': data.get('model'), 'choices': [{'message': message,
                                 'finish_reason': 'tool_calls' if calls else 'length' if data.get('stop_reason') == 'max_tokens' else 'stop'}],
                    'axx_response_diagnostics': {'stop_reason': str(data.get('stop_reason', 'absent'))[:80],
                                                 'block_types': sorted({str(p.get('type', 'unknown'))[:40] for p in blocks})[:8]},
                    'usage': {k: usage[k] for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')
                              if type(usage.get(k)) is int}}
        return data
    except (ValueError, UnicodeError) as exc:
        raise UpstreamError(502, message=f"Invalid response JSON: {exc}") from None


def http_stream_transport(
    provider: dict,
    body: dict,
    timeout: float,
    *,
    on_chunk: Callable[[dict], None] | None = None,
    cancel_event: Any = None,
    response_observer: Callable[[int], None] | None = None,
) -> dict:
    """Real incremental SSE transport for OpenAI/Ollama Cloud and Anthropic.

    Emits text deltas immediately via on_chunk while buffering tool call
    arguments until completion so incomplete tool JSON is never executed.
    """
    stream_body = dict(body, stream=True)
    if provider.get('protocol') != 'anthropic':
        stream_body.setdefault('stream_options', {'include_usage': True})
    anthropic, url, headers, body_bytes = _prepare_http_request(provider, stream_body)
    headers['Accept'] = 'text/event-stream'
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method='POST')
    started = time.monotonic()
    ttft_ms = None
    chunks_received = 0
    total_bytes = 0
    text_parts: list[str] = []
    tool_buffers: dict[int, dict[str, Any]] = {}
    usage: dict[str, int] = {}
    responder_model = None
    finish_reason = 'stop'
    ended = False
    current_event = None

    def _emit(payload: dict):
        if on_chunk is not None:
            on_chunk(payload)

    try:
        handlers: list[Any] = [NoRedirect()]
        if provider.get('legacy_loopback') or _is_loopback_http(provider.get('base_url', '')):
            handlers.append(urllib.request.ProxyHandler({}))
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as response:
            if response_observer is not None:
                response_observer(response.status)
            if 'application/json' in (response.headers.get('Content-Type') or ''):
                # Some servers ignore `stream` and answer whole.
                whole = _whole_answer(response, provider, anthropic)
                choices = whole.get('choices') if isinstance(whole, dict) else None
                message = choices[0].get('message') if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
                if isinstance(message, dict) and isinstance(message.get('content'), str) and message['content']:
                    _emit({'type': 'text_delta', 'delta': message['content'], 'index': 0})
                _emit({'type': 'done'})
                return whole
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RouterError('Streaming request cancelled', code='CANCELLED', upstream_attempted=True)
                raw_line = response.readline(256 * 1024)
                if not raw_line:
                    break
                total_bytes += len(raw_line)
                if total_bytes > 7 * 1024 * 1024:
                    raise UpstreamError(502, message='Streaming payload exceeds 7 MiB limit')
                line = raw_line.decode('utf-8', errors='replace').strip()
                if not line or line.startswith(':'):
                    continue
                if line.startswith('event:'):
                    current_event = line[6:].strip()
                    continue
                if not line.startswith('data:'):
                    continue
                data_str = line[5:].strip()
                if data_str == '[DONE]':
                    ended = True
                    break
                try:
                    evt = parse_strict_json(data_str.encode('utf-8'))
                except Exception:
                    continue
                if not isinstance(evt, dict):
                    continue
                chunks_received += 1

                if anthropic:
                    etype = evt.get('type') or current_event
                    if etype == 'message_start':
                        msg = evt.get('message') or {}
                        responder_model = msg.get('model') or responder_model
                        if isinstance(msg.get('usage'), dict):
                            for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'):
                                if type(msg['usage'].get(k)) is int:
                                    usage[k] = msg['usage'][k]
                    elif etype == 'content_block_start':
                        idx = int(evt.get('index', 0))
                        block = evt.get('content_block') or {}
                        if block.get('type') == 'tool_use':
                            tool_buffers[idx] = {
                                'id': block.get('id') or f'call_{idx}',
                                'name': block.get('name') or '',
                                'arguments_parts': [],
                                'complete': False,
                            }
                    elif etype == 'content_block_delta':
                        idx = int(evt.get('index', 0))
                        delta = evt.get('delta') or {}
                        if delta.get('type') == 'text_delta' and isinstance(delta.get('text'), str):
                            if ttft_ms is None and delta['text']:
                                ttft_ms = round((time.monotonic() - started) * 1000.0, 2)
                            text_parts.append(delta['text'])
                            _emit({'type': 'text_delta', 'delta': delta['text'], 'index': idx})
                        elif delta.get('type') == 'input_json_delta' and idx in tool_buffers:
                            part = delta.get('partial_json')
                            if isinstance(part, str):
                                tool_buffers[idx]['arguments_parts'].append(part)
                    elif etype == 'content_block_stop':
                        idx = int(evt.get('index', 0))
                        if idx in tool_buffers:
                            tool_buffers[idx]['complete'] = True
                    elif etype == 'message_delta':
                        delta = evt.get('delta') or {}
                        ended = ended or bool(delta.get('stop_reason'))
                        if delta.get('stop_reason') == 'max_tokens':
                            finish_reason = 'length'
                        elif delta.get('stop_reason') == 'tool_use':
                            finish_reason = 'tool_calls'
                        if isinstance(evt.get('usage'), dict):
                            for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'):
                                if type(evt['usage'].get(k)) is int:
                                    usage[k] = evt['usage'][k]
                    elif etype == 'message_stop':
                        ended = True
                    elif etype == 'error':
                        err_msg = (evt.get('error') or {}).get('message', 'Anthropic stream error')
                        raise UpstreamError(502, message=str(err_msg)[:200])
                else:
                    if evt.get('error'):
                        error = evt['error']
                        raise UpstreamError(502, message=str(error.get('message') if isinstance(error, dict) else error)[:200])
                    if evt.get('model'):
                        responder_model = evt['model']
                    if isinstance(evt.get('usage'), dict):
                        u = evt['usage']
                        if type(u.get('prompt_tokens')) is int:
                            usage['input_tokens'] = u['prompt_tokens']
                        if type(u.get('completion_tokens')) is int:
                            usage['output_tokens'] = u['completion_tokens']
                    choices = evt.get('choices') or []
                    if choices and isinstance(choices[0], dict):
                        ch = choices[0]
                        if ch.get('finish_reason'):
                            finish_reason = ch['finish_reason']
                            if finish_reason == 'error':
                                raise UpstreamError(502, message='The model stopped with an error')
                            ended = True
                        delta = ch.get('delta') or {}
                        if isinstance(delta.get('content'), str) and delta['content']:
                            if ttft_ms is None:
                                ttft_ms = round((time.monotonic() - started) * 1000.0, 2)
                            text_parts.append(delta['content'])
                            _emit({'type': 'text_delta', 'delta': delta['content'], 'index': 0})
                        for tc in delta.get('tool_calls') or []:
                            if not isinstance(tc, dict):
                                continue
                            idx = int(tc.get('index', 0))
                            buf = tool_buffers.setdefault(idx, {
                                'id': tc.get('id') or f'call_{idx}',
                                'name': '',
                                'arguments_parts': [],
                                'complete': False,
                            })
                            if tc.get('id'):
                                buf['id'] = tc['id']
                            fn = tc.get('function') or {}
                            if fn.get('name'):
                                buf['name'] += fn['name']
                            if isinstance(fn.get('arguments'), str):
                                buf['arguments_parts'].append(fn['arguments'])
    except urllib.error.HTTPError as exc:
        if response_observer is not None:
            response_observer(exc.code)
        hdrs = exc.headers or {}
        body_text = ''
        try:
            body_text = exc.read(4096).decode('utf-8', errors='replace').lower()
        except Exception:
            pass
        is_policy = exc.code == 403 and any(k in body_text for k in ('moderation', 'policy', 'safety', 'content_filter'))
        raise UpstreamError(exc.code, retry_seconds(hdrs.get('Retry-After')), is_policy=is_policy, message=f'HTTP {exc.code}: {body_text[:120]}') from None
    except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
        raise UpstreamError(503, message=f'Streaming transport connection error: {exc}') from None

    if not ended:
        raise UpstreamError(502, message='The answer was cut before its end')

    # Validate buffered tool calls: NEVER emit incomplete/unparseable tool JSON.
    calls = []
    for idx in sorted(tool_buffers):
        buf = tool_buffers[idx]
        raw_args = ''.join(buf['arguments_parts']).strip() or '{}'
        try:
            json.loads(raw_args)
        except Exception:
            raise UpstreamError(502, message=f'Incomplete or invalid tool call arguments in stream for {buf["name"]}') from None
        calls.append({
            'type': 'function',
            'id': buf['id'],
            'function': {'name': buf['name'], 'arguments': raw_args},
        })
    message: dict[str, Any] = {'role': 'assistant', 'content': ''.join(text_parts)}
    if calls:
        message['tool_calls'] = calls
        finish_reason = 'tool_calls'
    total_ms = round((time.monotonic() - started) * 1000.0, 2)
    _emit({'type': 'done', 'finish_reason': finish_reason, 'ttft_ms': ttft_ms, 'total_ms': total_ms})
    return {
        'model': responder_model or provider.get('model'),
        'choices': [{'message': message, 'finish_reason': finish_reason}],
        'usage': usage,
        'stream_metrics': {
            'ttft_ms': ttft_ms,
            'total_ms': total_ms,
            'chunks_received': chunks_received,
            'streamed': True,
        },
    }


def http_transport(provider: dict, body: dict, timeout: float, *, response_observer=None) -> dict:
    """Standard HTTP transport with socket timeout and strict response parsing."""
    anthropic, url, headers, body_bytes = _prepare_http_request(provider, body)
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method='POST')
    handlers: list[Any] = [NoRedirect()]
    if provider.get('legacy_loopback') or _is_loopback_http(provider.get('base_url', '')):
        handlers.append(urllib.request.ProxyHandler({}))
    try:
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as response:
            if response_observer is not None:
                response_observer(response.status)
            return _whole_answer(response, provider, anthropic)
    except urllib.error.HTTPError as exc:
        if response_observer is not None:
            response_observer(exc.code)
        headers = exc.headers or {}
        retry_val = headers.get('Retry-After')
        body_text = ''
        try:
            body_text = exc.read(4096).decode('utf-8', errors='replace').lower()
        except Exception:
            pass

        # H07: Distinguish moderation/policy blocks from pure auth failures
        is_policy = False
        if exc.code == 403:
            policy_keywords = ['moderation', 'policy', 'safety', 'content_filter', 'country', 'region', 'terms']
            if any(k in body_text for k in policy_keywords):
                is_policy = True
        
        raise UpstreamError(exc.code, retry_seconds(retry_val), is_policy=is_policy, message=f"HTTP {exc.code}: {body_text[:120]}") from None
    except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError) as exc:
        raise UpstreamError(503, message=f"Transport connection error: {exc}") from None
    except Exception as exc:
        # H10: Catch any unexpected transport exceptions
        if isinstance(exc, RouterError):
            raise
        raise UpstreamError(500, message=f"Unexpected transport failure: {exc}") from None

class Router:
    """Sequential failover router with full H01-H10 hardening."""
    def __init__(self, config: dict, state: str | Path = 'state.db', *,
                 transport: Callable = http_transport):
        self._validate_config(config)
        self.config = config
        self.providers = config.get('providers', [])
        self.timeout = float(config.get('timeout_seconds', 20))
        self.global_deadline = float(config.get('global_deadline_seconds', 70))
        self.max_attempts = int(config.get('max_attempts', 3))
        self.max_request_bytes = int(config.get('max_request_bytes', 2 * 1024 * 1024))
        self.allow_paid = bool(config.get('allow_paid', False))
        self.transport = transport
        self.state_path = Path(state)

        # Open SQLite with thread safety and busy timeout
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(self.state_path), timeout=10.0, check_same_thread=False, cached_statements=0)
            self.db.execute('PRAGMA journal_mode=WAL')
            self._init_schema()
        except sqlite3.Error as e:
            raise StateError(f"Failed to initialize SQLite state database: {e}")

    def _validate_config(self, config: dict):
        if not isinstance(config, dict):
            raise ValueError("Configuration must be a JSON object")
        if config.get('allow_paid', False) is not False:
            raise ValueError('Paid inference is disabled')
        deadline = config.get('global_deadline_seconds', 70)
        if type(deadline) not in (int, float) or not math.isfinite(deadline) or not 0 < deadline <= 70:
            raise ValueError('Invalid global_deadline_seconds')
        
        timeout = config.get('timeout_seconds', 20)
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 120:
            raise ValueError("Invalid timeout_seconds: must be a finite number between 0 and 120")
            
        max_attempts = config.get('max_attempts', 3)
        if type(max_attempts) is not int or not 1 <= max_attempts <= 10:
            raise ValueError("Invalid max_attempts: must be an integer between 1 and 10")
            
        max_req_bytes = config.get('max_request_bytes', 2 * 1024 * 1024)
        if type(max_req_bytes) is not int or not 1 <= max_req_bytes <= 8 * 1024 * 1024:
            raise ValueError("Invalid max_request_bytes")

        providers = config.get('providers', [])
        if not isinstance(providers, list):
            raise ValueError("providers must be a list")

        names = set()
        for p in providers:
            if not isinstance(p, dict):
                raise ValueError("Each provider must be an object")
            for field in ('name', 'base_url', 'model', 'api_key_env', 'daily_attempt_limit', 'capabilities'):
                if field not in p:
                    raise ValueError(f"Missing provider field: {field}")
            for field in ('name', 'base_url', 'model', 'api_key_env'):
                if not isinstance(p[field], str) or not p[field].strip():
                    raise ValueError(f'Invalid provider {field}')
            for field in ('free_confirmed', 'allow_sensitive', 'billing_allowed', 'auth_optional', 'gateway_profile_verified', 'candidate_only', 'gateway_keyless'):
                if field in p and type(p[field]) is not bool:
                    raise ValueError(f'Invalid provider {field}')
            
            # H06: Explicit enabled requirement
            if p.get('enabled') is not True and p.get('enabled') is not False:
                raise ValueError(f"Provider '{p.get('name')}' must explicitly specify 'enabled' boolean")
            
            # H06: Reject template models
            if p['model'].startswith('REPLACE_') or 'template' in p['model'].lower():
                raise ValueError(f"Provider '{p['name']}' has unconfigured template model: {p['model']}")

            u = urllib.parse.urlsplit(p['base_url'])
            if (u.scheme != 'https' and not (u.scheme == 'http' and _is_local_endpoint(p['base_url']))) or not u.hostname or u.username or u.password or u.query or u.fragment:
                raise ValueError("base_url must be HTTPS (or loopback HTTP) without credentials/query/fragment")
            if p.get('protocol', 'openai') not in ('openai', 'anthropic'):
                raise ValueError('Unsupported provider protocol')
                
            if p['name'] in names:
                raise ValueError(f"Duplicate provider name: {p['name']}")
            names.add(p['name'])
            
            if type(p['daily_attempt_limit']) is not int or p['daily_attempt_limit'] < 1:
                raise ValueError("daily_attempt_limit must be a positive integer")
            if not isinstance(p['capabilities'], list) or not all(isinstance(c, str) for c in p['capabilities']):
                raise ValueError("Invalid capabilities list")
            if type(p.get('max_output_tokens', 1024)) is not int or p.get('max_output_tokens', 1024) < 1:
                raise ValueError("Invalid max_output_tokens")
            if 'prompt_caching' in p and not isinstance(p['prompt_caching'], bool):
                raise ValueError('Invalid prompt_caching')
            if 'cache_ttl' in p and p['cache_ttl'] not in ('5m', '1h'):
                raise ValueError('Invalid cache_ttl')
            if 'cache_control' in p and not isinstance(p['cache_control'], dict):
                raise ValueError('Invalid cache_control')
            if 'tasks' in p and (not isinstance(p['tasks'], list) or not all(isinstance(t, str) for t in p['tasks'])):
                raise ValueError("Invalid tasks")
            if 'scope_limit' in p and (type(p['scope_limit']) is not int or p['scope_limit'] < 1):
                raise ValueError('scope_limit must be a positive integer')
            if 'quota_scope_id' in p and (not isinstance(p['quota_scope_id'], str) or not p['quota_scope_id'].strip()):
                raise ValueError('quota_scope_id must be a non-empty string')
            if p.get('cost_evidence', 'unknown') not in ('unknown', 'free_tier', 'direct_local', 'paid'):
                raise ValueError('Invalid cost_evidence')
            if p.get('route_kind', 'unknown') not in ('unknown', 'direct', 'proxy'):
                raise ValueError('Invalid route_kind')
            for field in ('context_window', 'image_context_tokens'):
                if field in p and (type(p[field]) is not int or not 1 <= p[field] <= 10000000):
                    raise ValueError(f'Invalid {field}')
            priority = p.get('task_priority', {})
            if (not isinstance(priority, dict) or any(task not in TASK_PROFILES or type(value) is not int
                    or not 0 <= value <= 100 for task, value in priority.items())):
                raise ValueError('Invalid task_priority')
            for field, maximum in (('gateway_attempt_limit', 20), ('gateway_timeout_ms', 70000)):
                if field in p and (type(p[field]) is not int or not 1 <= p[field] <= maximum):
                    raise ValueError(f'Invalid {field}')
            if 'gateway_free_model_ids' in p and (not isinstance(p['gateway_free_model_ids'], list)
                    or len(p['gateway_free_model_ids']) > 100 or not all(type(value) is int and value > 0
                                                                     for value in p['gateway_free_model_ids'])):
                raise ValueError('Invalid gateway_free_model_ids')
            if 'gateway_dashboard_env' in p and (not isinstance(p['gateway_dashboard_env'], str)
                    or not p['gateway_dashboard_env'].startswith('AXX_API_') or len(p['gateway_dashboard_env']) > 100):
                raise ValueError('Invalid gateway_dashboard_env')

    def _init_schema(self):
        # Schema with quota_scope_id (H04)
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS usage (
                name TEXT,
                day TEXT,
                attempts INTEGER,
                quota_scope_id TEXT,
                PRIMARY KEY(name, day)
            )
        ''')
        if 'quota_scope_id' not in {row[1] for row in self.db.execute('PRAGMA table_info(usage)')}:
            self.db.execute('ALTER TABLE usage ADD COLUMN quota_scope_id TEXT')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS scope_usage (
                scope_id TEXT,
                day TEXT,
                attempts INTEGER,
                PRIMARY KEY(scope_id, day)
            )
        ''')
        # Preserve local historical attempts when upgrading from per-model quotas.
        scopes = {p.get('quota_scope_id') or p['name'] for p in self.providers}
        for scope in scopes:
            names = [p['name'] for p in self.providers if (p.get('quota_scope_id') or p['name']) == scope]
            placeholders = ','.join('?' for _ in names)
            self.db.execute(f'INSERT OR IGNORE INTO scope_usage(scope_id,day,attempts) SELECT ?,day,SUM(attempts) FROM usage WHERE name IN ({placeholders}) GROUP BY day', [scope, *names])
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS cooldown (
                name TEXT PRIMARY KEY,
                until REAL,
                quota_scope_id TEXT
            )
        ''')
        if 'quota_scope_id' not in {row[1] for row in self.db.execute('PRAGMA table_info(cooldown)')}:
            self.db.execute('ALTER TABLE cooldown ADD COLUMN quota_scope_id TEXT')
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS metrics (
                name TEXT PRIMARY KEY,
                successes INTEGER DEFAULT 0,
                failures INTEGER DEFAULT 0,
                latency_ms REAL DEFAULT 0,
                last_status INTEGER
            )
        ''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS inference_routes (
            route_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, task TEXT NOT NULL,
            attribution_id TEXT NOT NULL, metadata TEXT NOT NULL)''')
        self.db.execute('CREATE INDEX IF NOT EXISTS inference_routes_profile ON inference_routes(profile_id,task)')
        self.db.execute('''CREATE TABLE IF NOT EXISTS task_outcomes (
            route_id TEXT NOT NULL, category TEXT NOT NULL, outcome TEXT NOT NULL,
            PRIMARY KEY(route_id,category))''')
        # Bound dispatch history independently of durable execution receipts.
        self.db.execute('''CREATE TABLE IF NOT EXISTS inference_attempt_window (
            seq INTEGER PRIMARY KEY, profile_id TEXT NOT NULL, task TEXT NOT NULL,
            workload INTEGER NOT NULL, at REAL NOT NULL, success INTEGER NOT NULL, elapsed_ms REAL NOT NULL)''')
        self.db.execute('''CREATE INDEX IF NOT EXISTS inference_window_lookup
            ON inference_attempt_window(profile_id,task,workload,seq DESC)''')
        self.db.commit()

    def close(self):
        """Explicitly closes SQLite connection to avoid file locks on Windows."""
        if hasattr(self, 'db') and self.db:
            try:
                self.db.close()
            except Exception:
                pass
            self.db = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def _reserve(self, p: dict, is_probe: bool = False) -> bool:
        """Atomic reservation honoring cooldown, daily limit, and quota_scope_id (H04)."""
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        scope_id = p.get('quota_scope_id') or p['name']
        now = time.time()
        try:
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                # Check cooldown by name or by quota scope
                if not is_probe:
                    row = self.db.execute(
                        'SELECT MAX(until) FROM cooldown WHERE name=? OR quota_scope_id=?',
                        (p['name'], scope_id)
                    ).fetchone()
                    if row and row[0] is not None and row[0] > now:
                        return False
                
                # Check provider daily limit
                self.db.execute('INSERT OR IGNORE INTO usage VALUES(?,?,0,?)', (p['name'], day, scope_id))
                cur = self.db.execute(
                    'UPDATE usage SET attempts=attempts+1 WHERE name=? AND day=? AND attempts<?',
                    (p['name'], day, p['daily_attempt_limit'])
                )
                if cur.rowcount != 1:
                    return False

                # Every attempt reserves the shared account budget, including configs
                # written before scope_limit existed. Use the strictest active row.
                self.db.execute('INSERT OR IGNORE INTO scope_usage VALUES(?,?,0)', (scope_id, day))
                cur_scope = self.db.execute(
                    'UPDATE scope_usage SET attempts=attempts+1 WHERE scope_id=? AND day=? AND attempts<?',
                    (scope_id, day, self._scope_limit(p))
                )
                if cur_scope.rowcount != 1:
                    self.db.execute('UPDATE usage SET attempts=attempts-1 WHERE name=? AND day=?', (p['name'], day))
                    return False

                return True
        except sqlite3.Error as e:
            raise StateError(f"Database reservation failed: {e}")

    def _scope_limit(self, provider: dict) -> int:
        scope_id = provider.get('quota_scope_id') or provider['name']
        limits = [p.get('scope_limit', p['daily_attempt_limit']) for p in self.providers
                  if p.get('enabled') and (p.get('quota_scope_id') or p['name']) == scope_id]
        return min(limits) if limits else provider.get('scope_limit', provider['daily_attempt_limit'])

    def _cool(self, p: dict, seconds: float):
        now = time.time()
        scope_id = p.get('quota_scope_id') or p['name']
        try:
            with self.db:
                self.db.execute(
                    'INSERT INTO cooldown VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET until=max(until,excluded.until)',
                    (p['name'], now + seconds, scope_id)
                )
        except sqlite3.Error as e:
            raise StateError(f"Database cooldown write failed: {e}")

    def _record(self, provider: dict, task: str, workload: int | None,
                success: bool, elapsed: float, status: int):
        try:
            with self.db:
                self.db.execute(
                    '''INSERT INTO metrics(name, successes, failures, latency_ms, last_status)
                       VALUES(?,?,?,?,?)
                       ON CONFLICT(name) DO UPDATE SET
                       successes = successes + excluded.successes,
                       failures = failures + excluded.failures,
                       latency_ms = latency_ms + excluded.latency_ms,
                       last_status = excluded.last_status''',
                    (provider['name'], int(success), int(not success), elapsed * 1000.0, status)
                )
                if workload is not None:
                    key = (profile_id(provider), task, workload)
                    self.db.execute('''INSERT INTO inference_attempt_window
                        (profile_id,task,workload,at,success,elapsed_ms) VALUES(?,?,?,?,?,?)''',
                        (*key, time.time(), int(success), elapsed * 1000.0))
                    self.db.execute('''DELETE FROM inference_attempt_window WHERE seq IN (
                        SELECT seq FROM inference_attempt_window WHERE profile_id=? AND task=? AND workload=?
                        ORDER BY seq DESC LIMIT -1 OFFSET ?)''', (*key, RECENT_ATTEMPTS))
        except sqlite3.Error as e:
            LOG.warning("Failed to record metrics: %s", e)

    def _recent_performance(self, profile: str, task: str, workload: int) -> dict:
        now = time.time()
        rows = self.db.execute('''SELECT success,elapsed_ms FROM inference_attempt_window
            WHERE profile_id=? AND task=? AND workload=? AND at BETWEEN ? AND ?
            ORDER BY seq DESC LIMIT ?''', (profile, task, workload, now - RECENT_SECONDS,
                                            now, RECENT_ATTEMPTS)).fetchall()
        passed = [ms for success, ms in rows if success]
        return {'samples': len(rows), 'valid_responses': len(passed),
                'median_ms': round(statistics.median(passed), 2) if len(passed) >= MIN_LATENCY_SAMPLES else None}

    def reset_cooldown(self, name: str):
        if name not in {p['name'] for p in self.providers}:
            raise ValueError(f"Unknown provider: {name}")
        try:
            with self.db:
                self.db.execute('DELETE FROM cooldown WHERE name=?', (name,))
        except sqlite3.Error as e:
            raise StateError(f"Failed to reset cooldown: {e}")

    def validate_request(self, request: dict):
        """Validates chat request with null checks per field (H02, D)."""
        if not isinstance(request, dict):
            raise RequestError("Request must be a JSON object")
        allowed = {'messages', 'axx_task', 'axx_sensitive', 'temperature', 'max_tokens', 'tools', 'stream', 'model', 'provider_name', 'selection_mode', 'axx_attempt_budget', 'effort', 'output_schema', 'probe', 'axx_cloud_only'}
        if 'axx_attempt_budget' in request and (type(request['axx_attempt_budget']) is not int or not 1 <= request['axx_attempt_budget'] <= 10):
            raise RequestError('axx_attempt_budget must be an integer between 1 and 10')
        if request.get('selection_mode', 'manual') not in ('manual', 'automatic_free'):
            raise RequestError('Invalid selection_mode')
        if request.get('selection_mode') == 'automatic_free' and request.get('axx_task', 'chat') not in TASK_PROFILES:
            raise RequestError('Unsupported automatic task profile')
        if 'provider_name' in request and (not isinstance(request['provider_name'], str) or len(request['provider_name']) > 80):
            raise RequestError('Invalid provider name')
        if 'model' in request and (not isinstance(request['model'], str) or len(request['model']) > 200):
            raise RequestError('Invalid model')
        if set(request) - allowed:
            raise RequestError('Unknown request fields')
        try:
            if len(json.dumps(request, allow_nan=False).encode('utf-8')) > self.max_request_bytes:
                raise RequestError('Request exceeds maximum size')
        except (ValueError, TypeError):
            raise RequestError('Request must contain finite JSON values') from None
        if not isinstance(request.get('axx_task', 'chat'), str):
            raise RequestError('axx_task must be a string')
        if type(request.get('axx_sensitive', False)) is not bool:
            raise RequestError('axx_sensitive must be boolean')

        if request.get('stream') is True:
            raise RequestError("stream=true is rejected in this runtime")

        messages = request.get('messages')
        if not isinstance(messages, list) or not messages:
            raise RequestError("'messages' must be a non-empty list")

        allowed_roles = {'system', 'user', 'assistant', 'tool'}
        for i, m in enumerate(messages):
            if not isinstance(m, dict):
                raise RequestError(f"Message {i} must be an object")
            role = m.get('role')
            if role not in allowed_roles:
                raise RequestError(f"Message {i} has invalid role: {role}")
            
            content = m.get('content')
            # Null validation by field: content can be null ONLY if tool_calls are present
            if content is None:
                if role == 'assistant' and m.get('tool_calls'):
                    pass
                else:
                    raise RequestError(f"Message {i} has null 'content' without tool_calls")
            elif not isinstance(content, (str, list)):
                raise RequestError(f"Message {i} content must be string or list")

        # Temperature / top_p finite checks
        if 'temperature' in request:
            t = request['temperature']
            if type(t) not in (int, float) or not math.isfinite(t) or not 0 <= t <= 2:
                raise RequestError("temperature must be a finite number between 0 and 2")
        
        if 'max_tokens' in request:
            mt = request['max_tokens']
            if type(mt) is not int or mt < 1:
                raise RequestError("max_tokens must be a positive integer")

        if 'effort' in request and request['effort'] not in ('low', 'medium', 'high', 'xhigh', 'max'):
            raise RequestError('Invalid reasoning effort')
        if 'output_schema' in request:
            schema = request['output_schema']
            if (not isinstance(schema, dict) or schema.get('type') != 'object'
                    or schema.get('additionalProperties') is not False
                    or len(json.dumps(schema, allow_nan=False).encode('utf-8')) > 32768):
                raise RequestError('Invalid bounded JSON output schema')

        if 'tools' in request:
            tools = request['tools']
            if tools is not None:
                if not isinstance(tools, list):
                    raise RequestError("'tools' must be a list")
                for t in tools:
                    function = t.get('function') if isinstance(t, dict) else None
                    if (not isinstance(function, dict) or t.get('type') != 'function'
                            or not isinstance(function.get('name'), str) or not function['name']):
                        raise RequestError("Each tool must have type='function' and a named function object")

    def _validate_response_message(self, response: dict) -> dict:
        """Validates upstream response structure (H05)."""
        if not isinstance(response, dict):
            raise UpstreamError(502, message="Response is not a JSON object")
        
        choices = response.get('choices')
        if not isinstance(choices, list) or len(choices) == 0:
            raise UpstreamError(502, message="Response has empty or missing choices")

        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            raise UpstreamError(502, message="Choice is not an object")

        message = first_choice.get('message')
        if not isinstance(message, dict):
            raise UpstreamError(502, message="Choice message is not an object")
        if message.get('role') != 'assistant':
            raise UpstreamError(502, message='Response message role must be assistant')

        # H05: Must have non-empty content OR valid structured tool_calls
        content = message.get('content')
        if isinstance(content, str):
            content = message['content'] = visible_text(content)
        tool_calls = message.get('tool_calls')
        if tool_calls is not None and not isinstance(tool_calls, list):
            raise UpstreamError(502, message='tool_calls must be an array')

        has_valid_content = isinstance(content, str) and len(content.strip()) > 0
        has_valid_tools = isinstance(tool_calls, list) and len(tool_calls) > 0

        if not has_valid_content and not has_valid_tools:
            reason = first_choice.get('finish_reason')
            diagnostic = response.get('axx_response_diagnostics', {})
            detail = f' (finish_reason={str(reason)[:40]}'
            if isinstance(diagnostic, dict):
                detail += ', stop_reason='+str(diagnostic.get('stop_reason', 'unknown'))[:80]
                detail += ', block_types='+str(diagnostic.get('block_types', []))[:120]
            error = UpstreamError(502, message='Response message contains neither valid text content nor tool_calls'+detail+')')
            error.response_usage = response.get('usage') if isinstance(response.get('usage'), dict) else {}
            error.finish_reason = reason
            error.answered = True
            raise error

        # If tool_calls present, validate each call structure
        if has_valid_tools:
            for tc in tool_calls:
                if not isinstance(tc, dict) or 'id' not in tc or 'function' not in tc:
                    raise UpstreamError(502, message="Malformed tool_call in assistant message")
                fn = tc.get('function')
                if not isinstance(fn, dict) or 'name' not in fn or 'arguments' not in fn:
                    raise UpstreamError(502, message="Malformed tool function object")
                if not isinstance(tc['id'], str) or not isinstance(fn['name'], str) or not isinstance(fn['arguments'], str):
                    raise UpstreamError(502, message='Invalid tool function types')
                if tc.get('type') != 'function' or not tc['id'].strip() or not fn['name'].strip():
                    raise UpstreamError(502, message='Tool calls require function type and non-empty id/name')
                try:
                    arguments = parse_strict_json(fn['arguments'].encode('utf-8'))
                    if not isinstance(arguments, dict):
                        raise ValueError('Tool arguments must be object')
                except (ValueError, UnicodeError):
                    raise UpstreamError(502, message='Tool arguments must be a JSON object') from None

        return response

    def _outcome_counts(self, profile, task, attribution=None):
        sql = '''SELECT o.outcome,COUNT(*) FROM task_outcomes o JOIN inference_routes r USING(route_id)
                 WHERE r.profile_id=? AND r.task=?'''
        values = [profile, task]
        if attribution:
            sql += ' AND r.attribution_id=?'
            values.append(attribution)
        rows = self.db.execute(sql + ' GROUP BY o.outcome', values).fetchall()
        return dict.fromkeys(OUTCOMES, 0) | dict(rows)

    def record_outcome(self, route, task, outcome):
        """Accept only a locally issued route receipt; execution and confirmation stay separate."""
        if not isinstance(route, dict) or task not in TASK_PROFILES or outcome not in OUTCOMES:
            raise ValueError('Invalid inference task outcome')
        route_id = route.get('route_id')
        if not isinstance(route_id, str) or not 1 <= len(route_id) <= 80:
            raise ValueError('Missing inference route receipt')
        try:
            row = self.db.execute('SELECT metadata FROM inference_routes WHERE route_id=?', (route_id,)).fetchone()
            if not row:
                raise ValueError('Unknown inference route receipt')
            recorded = json.loads(row[0])
            if recorded != route or recorded['task'] != task:
                raise ValueError('Inference outcome does not match its route receipt')
            category = 'execution' if outcome in ('succeeded', 'failed') else 'confirmation'
            with self.db:
                self.db.execute('''INSERT INTO task_outcomes VALUES(?,?,?)
                    ON CONFLICT(route_id,category) DO UPDATE SET outcome=excluded.outcome''', (route_id, category, outcome))
            return self._outcome_counts(recorded['profile_id'], task, recorded['attribution_id'])
        except sqlite3.Error as exc:
            raise StateError(f'Cannot persist task outcome: {exc}') from None

    def _route_metadata(self, provider, response, request, attempts, attempt_budget_used, *, stage_telemetry):
        def reported(field):
            value = response.get(field)
            return value.strip() if isinstance(value, str) and 0 < len(value.strip()) <= 200 else None
        responder_model, responder_provider = reported('model'), reported('provider')
        if provider.get('route_kind') != 'direct' and responder_model == provider['model']:
            responder_model = None
        if request.get('axx_sensitive') is True:
            responder_model = responder_model if responder_model == provider['model'] else None
            responder_provider = responder_provider if responder_provider == provider['name'] else None
        profile = profile_id(provider)
        identity = 'reported' if responder_model else 'unverified_profile'
        attribution = (hashlib.sha256(json.dumps([profile, responder_model, responder_provider]).encode()).hexdigest()[:32]
                       if responder_model else profile)
        mode = request.get('selection_mode', 'manual')
        metadata = dict(provider=provider['name'], model=provider['model'] if mode == 'manual' else responder_model,
                        configured_model=provider['model'], responder_model=responder_model, responder_provider=responder_provider,
                        identity=identity, profile_id=profile, attribution_id=attribution, route_id=str(uuid.uuid4()),
                        task=request.get('axx_task', 'chat'), selection_mode=mode, attempts=attempts, upstream_attempts=attempts,
                        attempt_budget_used=attempt_budget_used, stage_telemetry=stage_telemetry)
        try:
            with self.db:
                self.db.execute('INSERT INTO inference_routes VALUES(?,?,?,?,?)',
                                (metadata['route_id'], profile, metadata['task'], attribution, json.dumps(metadata)))
        except sqlite3.Error as exc:
            raise StateError(f'Cannot persist inference route receipt: {exc}') from None
        return metadata

    def _verified_gateway(self, provider, task, deadline_time):
        from .freellmapi import verify_provider
        remaining = deadline_time - time.monotonic()
        if remaining <= 0:
            raise UpstreamError(504, message='Global inference deadline exceeded')
        configured_tasks = provider.get('tasks')
        provider = dict(provider, **verify_provider(provider, timeout=min(5, remaining)))
        if configured_tasks and '*' not in configured_tasks:
            provider['tasks'] = [name for name in provider.get('tasks', []) if name in configured_tasks]
            if task not in provider['tasks']:
                raise ValueError('Gateway task no longer belongs to the configured scope')
        self._validate_config({'providers': [provider]})
        if type(provider.get('gateway_attempt_limit')) is not int:
            raise ValueError('The gateway has no verified attempt bound')
        return provider

    def _automatic_candidates(self, request, task, needs_tools, image_count, deadline_time,
                              workload, source_profile_ids=None):
        required = {'text'}
        if needs_tools:
            required.add('tools')
        if image_count or task == 'vision':
            required.add('vision')
        # UTF-8 byte count is a conservative text budget without a model-specific tokenizer.
        input_tokens = len(json.dumps({'messages': request['messages'], 'tools': request.get('tools')},
                                     ensure_ascii=False).encode('utf-8')) + 1024
        status = {p['name']: p for p in self.status()['providers']}
        candidates = []
        attempt_limit = min(self.max_attempts, request.get('axx_attempt_budget', self.max_attempts))
        for provider in self.providers:
            if source_profile_ids is not None and (profile_id(provider) not in source_profile_ids
                    or source_context_reason(provider) != 'eligible'):
                continue
            if not automatic_free(provider) or status[provider['name']]['state'] != 'ready_locally':
                continue
            if provider.get('kind') == 'freellmapi':
                try:
                    provider = self._verified_gateway(provider, task, deadline_time)
                except ValueError:
                    continue
                if not automatic_free(provider) or provider['gateway_attempt_limit'] > attempt_limit:
                    continue
            if not required.issubset(provider['capabilities']):
                continue
            tasks = provider.get('tasks')
            if tasks and '*' not in tasks and task not in tasks:
                continue
            if request.get('axx_sensitive') and not provider.get('allow_sensitive', False):
                continue
            # Unknown image token budgets are ineligible; a URL's length is not its image cost.
            if image_count and not provider.get('image_context_tokens'):
                continue
            output = min(request.get('max_tokens', provider.get('max_output_tokens', 1024)), provider.get('max_output_tokens', 1024))
            if provider.get('context_window', 0) < input_tokens + output + image_count * provider.get('image_context_tokens', 0):
                continue
            profile = profile_id(provider)
            counts = self._outcome_counts(profile, task)
            total = counts['succeeded'] + counts['failed']
            quality = counts['succeeded'] / total if total >= MIN_TASK_OUTCOMES else .5
            perf = self._recent_performance(profile, task, workload)
            # A valid reply is transport health only. Never promote it to task success.
            degraded = perf['samples'] >= MIN_LATENCY_SAMPLES and perf['valid_responses'] * 2 < perf['samples']
            local = direct_local(provider)
            priority = provider.get('task_priority', {}).get(task, 50)
            # Verified task failures take precedence over transport speed.
            rank = (quality < .5, degraded, -quality, priority, not local)
            evidence = dict(perf, task_outcomes=total, task_failures=counts['failed'],
                            task_success_rate=round(quality, 4) if total >= MIN_TASK_OUTCOMES else None,
                            task_priority=priority, direct_local=local, degraded=degraded, workload=workload)
            candidates.append((rank, provider, evidence))
        # Only probe residency when two comparable local models compete on one
        # loopback daemon. Bound the aggregate probe time across all endpoints.
        groups = {}
        for rank, provider, evidence in candidates:
            if evidence['direct_local'] and _is_ollama_local_provider(provider):
                groups.setdefault((rank, provider['base_url']), []).append((provider, evidence))
        probe_deadline = min(deadline_time, time.monotonic() + .15)
        for (_, url), group in groups.items():
            remaining = probe_deadline - time.monotonic()
            if len(group) > 1 and remaining > 0 and self.transport is http_transport:
                loaded = _probe_ollama_ps(url, timeout=min(.15, remaining))
                if loaded is not None:
                    for provider, evidence in group:
                        evidence['resident'] = provider['model'] in loaded
        # Avoid guessing the speed of a route without a comparable sample.
        # Python's stable sort preserves configuration order for equal ranks.
        ranked = [(rank + (not evidence.get('resident', False),), provider, evidence)
                  for rank, provider, evidence in candidates]
        missing = {rank for rank, _, evidence in ranked if evidence['median_ms'] is None}
        ranked.sort(key=lambda item: (item[0], 0 if item[0] in missing else item[2]['median_ms']))
        return [(provider, evidence) for _, provider, evidence in ranked]

    def chat(self, request: dict, deadline_time: float | None = None, *, http_receipts: list | None = None,
             source_profile_ids=None, source_attempt_guard=None) -> dict:
        accounting = {'upstream_attempts': 0, 'attempt_budget_used': 0}
        try:
            if source_profile_ids is not None and (not isinstance(source_profile_ids, tuple)
                    or not 1 <= len(source_profile_ids) <= 16 or not callable(source_attempt_guard)):
                raise RequestError('Invalid internal source destination policy')
            return self._chat(request, deadline_time, accounting, http_receipts, source_profile_ids, source_attempt_guard)
        except Exception as exc:
            # Counts describe this router's dispatches; gateway cost is a
            # conservative downstream bound, never an invented completion count.
            exc.upstream_attempted = accounting['upstream_attempts'] > 0
            exc.upstream_attempts = accounting['upstream_attempts']
            exc.attempt_budget_used = accounting['attempt_budget_used']
            raise

    def _chat(self, request: dict, deadline_time: float | None, accounting: dict, http_receipts=None,
              source_profile_ids=None, source_attempt_guard=None) -> dict:
        """Executes sequential failover with strict global deadline (H01-H10)."""
        self.validate_request(request)
        attempt_limit = min(self.max_attempts, request.get('axx_attempt_budget', self.max_attempts))
        structured = 'output_schema' in request or 'effort' in request
        if structured and (request.get('selection_mode', 'manual') != 'manual' or not request.get('provider_name') or not request.get('model')):
            raise RequestError('Structured visual generation requires an explicit provider and model')

        # Monotonic wall-clock deadline budget (H01)
        start_time = time.monotonic()
        if deadline_time is None:
            deadline_time = start_time + self.global_deadline

        req_task = request.get('axx_task', 'chat')
        req_sensitive = bool(request.get('axx_sensitive', False))
        needs_tools = bool(request.get('tools'))
        image_count = sum(1 for m in request['messages'] if isinstance(m.get('content'), list)
                          for part in m['content'] if isinstance(part, dict) and part.get('type') == 'image_url')
        needs_vision = bool(image_count)
        automatic = request.get('selection_mode', 'manual') == 'automatic_free'
        # Separate modality, tool use and short/long output budgets without storing user content.
        workload = (int(needs_vision) | (int(needs_tools) << 1)
                    | (int(request.get('max_tokens', 1024) > 512) << 2))
        providers = self._automatic_candidates(request, req_task, needs_tools, image_count, deadline_time,
                                               workload, source_profile_ids) if automatic else (
                                                   (p, None) for p in self.providers)

        attempts = 0
        attempt_budget_used = 0
        last_error = None
        is_probe = bool(request.get('probe'))

        sample = None if is_probe or structured or req_task not in TASK_PROFILES else workload
        for p, decision in providers:
            # Ollama Cloud carries its authorized catalogue through one profile;
            # resolve the declared model id before source-admission identity so
            # the variant admitted by Sentinel matches this exact attempt.
            if (
                not automatic
                and p.get('kind') == 'ollama_cloud'
                and request.get('provider_name') == p['name']
                and request.get('model')
                and re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', str(request['model']))
            ):
                p = {**p, 'model': str(request['model'])}
            elif (not automatic and not structured and not needs_tools and not needs_vision
                  and not req_sensitive and source_profile_ids is None and req_task == 'chat'
                  and p.get('enabled') and not p.get('candidate_only') and not p.get('native_only')
                  and request.get('provider_name') == p['name'] and request.get('model')
                  and request['model'] != p['model'] and p.get('kind') != 'freellmapi'):
                model = request['model']
                if _is_ollama_local_provider(p):
                    if _installed_ollama_variant(p, model):
                        p = {**p, 'model': model, 'capabilities': ['text']}
                elif declared_text_variant(p, request):
                    p = {**p, 'model': model, 'capabilities': ['text']}
            if source_profile_ids is not None and (profile_id(p) not in source_profile_ids
                    or source_context_reason(p) != 'eligible'):
                continue
            if request.get('axx_cloud_only') and runs_local_model(p):
                continue
            # Check remaining global deadline budget
            time_left = deadline_time - time.monotonic()
            if time_left <= 0:
                dead_err = UpstreamError(504, message="Global inference deadline exceeded (70s budget)")
                dead_err.failure_category = 'inference_timeout'
                raise dead_err

            if not p.get('enabled', False) or (not is_probe and p.get('candidate_only') is True):
                continue
            if structured and p.get('protocol') != 'anthropic' and not _local_choice(p, request):
                continue
            if 'effort' in request:
                from .provider_settings import anthropic_efforts
                if request['effort'] not in anthropic_efforts(p.get('model', '')):
                    continue
            # A new bounded manual request must also constrain proxy fanout.
            # Historical manual requests without this envelope retain their policy.
            bounded_manual_gateway = not automatic and 'axx_attempt_budget' in request and p.get('kind') == 'freellmapi'
            if bounded_manual_gateway:
                if request.get('model') and request['model'] != p['model'] or request.get('provider_name') and request['provider_name'] != p['name']:
                    continue
                try:
                    p = self._verified_gateway(p, req_task, deadline_time)
                except ValueError:
                    continue
            gateway = (automatic or bounded_manual_gateway) and p.get('kind') == 'freellmapi'
            attempt_cost = p['gateway_attempt_limit'] if gateway else 1
            if attempt_budget_used + attempt_cost > attempt_limit:
                continue
            if not automatic and p.get('kind') == 'ollama_cloud' and request.get('provider_name') == p['name']:
                pass
            elif not automatic and request.get('model'):
                clean_req = request['model'].removeprefix('models/')
                clean_p = p['model'].removeprefix('models/')
                if request['model'] != p['model'] and clean_req != clean_p:
                    continue
            if not automatic and request.get('provider_name') and request['provider_name'] != p['name']:
                continue

            # Cost policy check (H06, Section 6)
            if automatic and not automatic_free(p):
                continue
            if not self.allow_paid and not p.get('free_confirmed', False) and not p.get('billing_allowed', False):
                continue

            # Capability match check
            if needs_tools and 'tools' not in p.get('capabilities', []):
                continue
            if needs_vision and 'vision' not in p.get('capabilities', []):
                continue

            # Task & sensitivity checks
            if not is_probe:
                tasks = p.get('tasks')
                if tasks and '*' not in tasks and req_task not in tasks:
                    continue
            if req_sensitive and not p.get('allow_sensitive', False):
                continue

            # API key resolution check
            key_env = p.get('api_key_env')
            if not _optional_auth(p) and (not key_env or key_env not in os.environ or not os.environ[key_env].strip()):
                continue

            # Atomic quota reservation
            if source_profile_ids is not None:
                # The host grant is this attempt's admission point. It is not
                # an assertion that a remote dispatch can later be undone.
                source_attempt_guard(profile_id(p))
                time_left = deadline_time - time.monotonic()
                if time_left <= 0:
                    raise UpstreamError(504, message='Global inference deadline exceeded before source admission')
            if not self._reserve(p, is_probe=is_probe):
                continue

            attempts += 1
            attempt_budget_used += attempt_cost
            accounting.update(upstream_attempts=attempts, attempt_budget_used=attempt_budget_used)
            warm_info: dict[str, Any] = {'warmed': False, 'model_load_ms': 0.0, 'model_swap_detected': False}
            if _is_ollama_local_provider(p) and self._real_transport():
                time_left = deadline_time - time.monotonic()
                if time_left <= 0:
                    dead_err = UpstreamError(504, message='Global inference deadline exceeded before warm-load')
                    dead_err.failure_category = 'model_load_timeout'
                    raise dead_err
                load_budget = min(max(5.0, time_left * 0.65), max(1.0, time_left - 2.0))
                try:
                    warm_info = _warm_load_ollama_model(p, load_budget)
                except UpstreamError as werr:
                    load_ms = getattr(werr, 'stage_telemetry', {}).get('model_load_ms', 0.0)
                    self._record(p, req_task, sample, success=False, elapsed=load_ms / 1000.0, status=werr.status)
                    last_error = werr
                    self._cool(p, 15.0)
                    if attempt_budget_used >= attempt_limit:
                        break
                    continue
                time_left = max(0.1, deadline_time - time.monotonic())
            # Claude image + structured-output turns and local CPU Ollama patches can exceed 60s when not fault-injected (<30s).
            if _is_ollama_local_provider(p) and self.timeout >= 30 and request.get('max_tokens', 0) >= 1000:
                call_timeout = time_left
            else:
                call_timeout = min(max(self.timeout, 60) if p.get('protocol') == 'anthropic' else self.timeout, time_left)
            if req_task == 'vision' or request.get('max_tokens', 0) > 4096:  # visual plans and aptitude probes use their bounded request deadline
                call_timeout = time_left
            elif p.get('kind') == 'ollama_cloud' and request.get('max_tokens', 0) >= 2048:
                call_timeout = min(max(self.timeout, 45.0), time_left)
            if gateway:
                call_timeout = min(call_timeout, p.get('gateway_timeout_ms', 20000) / 1000)
            call_start = time.monotonic()

            try:
                # Prepare outgoing payload
                payload = {
                    'model': p['model'],
                    'messages': request['messages'],
                    'stream': False
                }
                if 'temperature' in request:
                    payload['temperature'] = request['temperature']
                max_out = effective_output_tokens(request, p, automatic=automatic)
                if max_out is not None:
                    payload['max_tokens'] = max_out
                if 'tools' in request and 'tools' in p.get('capabilities', []):
                    payload['tools'] = request['tools']
                if 'output_schema' in request:
                    payload['output_schema'] = request['output_schema']
                if 'effort' in request:
                    payload['effort'] = request['effort']

                transport_options = {}
                if http_receipts is not None and self._real_transport():
                    # The local transport owns this evidence. Response-supplied
                    # model/provider fields and attempt counts cannot create it.
                    configured = next(item for item in self.providers if item['name'] == p['name'])
                    def received_headers(status):
                        if type(status) is int and 100 <= status <= 599 and len(http_receipts) < 10:
                            http_receipts.append({'ordinal': attempts, 'profile_id': profile_id(configured),
                                'provider_name': configured['name'], 'configured_model': configured['model'],
                                'endpoint_scope': 'gateway_endpoint' if configured.get('kind') == 'freellmapi' else 'configured_endpoint',
                                'evidence_kind': 'http_response_headers', 'status': status, 'at': time.time(),
                                'downstream_confirmed': False})
                    transport_options['response_observer'] = received_headers
                resp = self.transport(p, payload, timeout=call_timeout, **transport_options)
                try:
                    validated_resp = self._validate_response_message(resp)
                except UpstreamError as empty:
                    # A reasoning model can spend a small adaptive target (vision 512, tools 256)
                    # entirely on thinking and return no text. Retry this provider once with room,
                    # as a separately admitted and counted attempt; otherwise fail as before.
                    cut = getattr(empty, 'finish_reason', None) == 'length'
                    roomier = reasoning_headroom(request, payload, p) if cut else None
                    # Others simply stop without a word, mostly after a tool: they answer when asked once more.
                    silent = not cut and getattr(empty, 'answered', False)
                    remaining = deadline_time - time.monotonic()
                    if roomier is None and not silent or remaining <= 1 or attempt_budget_used + attempt_cost > attempt_limit:
                        raise
                    if source_profile_ids is not None:
                        source_attempt_guard(profile_id(p))
                    if not self._reserve(p, is_probe=is_probe):
                        raise
                    attempts += 1
                    attempt_budget_used += attempt_cost
                    accounting.update(upstream_attempts=attempts, attempt_budget_used=attempt_budget_used)
                    if silent:
                        payload['messages'] = [*payload['messages'], {'role': 'user', 'content': 'Tu respuesta llegó vacía. Contesta ahora.'}]
                    else:
                        payload['max_tokens'] = roomier
                    resp = self.transport(p, payload, timeout=min(call_timeout, remaining), **transport_options)
                    validated_resp = self._validate_response_message(resp)
                if structured and _local_choice(p, request):
                    message = validated_resp['choices'][0]['message']
                    options = request['output_schema']['properties']['choice']['enum']
                    _validate_local_choice(message, options)

                elapsed = time.monotonic() - call_start
                self._record(p, req_task, sample, success=True, elapsed=elapsed, status=200)

                # record_outcome compares the complete returned receipt with its stored JSON.
                stage_telemetry = {
                    'provider': p['name'],
                    'model': p['model'],
                    'model_load_ms': warm_info.get('model_load_ms', 0.0),
                    'inference_ms': round(elapsed * 1000.0, 2),
                    'inference_budget_s': round(call_timeout, 3),
                    'model_swap_detected': bool(warm_info.get('model_swap_detected')),
                    'already_loaded': warm_info.get('already_loaded'),
                    'failure_category': None,
                }
                if decision is not None:
                    stage_telemetry['automatic_selection'] = decision
                validated_resp['axx_router'] = self._route_metadata(
                    p, validated_resp, request, attempts, attempt_budget_used, stage_telemetry=stage_telemetry)
                return validated_resp

            except UpstreamError as err:
                elapsed = time.monotonic() - call_start
                self._record(p, req_task, sample, success=False, elapsed=elapsed, status=err.status)
                cat = getattr(err, 'failure_category', None) or classify_failure(
                    str(err),
                    err.status,
                    stage='inference',
                    model_swap_detected=bool(warm_info.get('model_swap_detected')),
                )
                err.failure_category = cat
                err.stage_telemetry = getattr(err, 'stage_telemetry', None) or {
                    'provider': p['name'],
                    'model': p['model'],
                    'stage_failed': 'inference',
                    'model_load_ms': warm_info.get('model_load_ms', 0.0),
                    'inference_ms': round(elapsed * 1000.0, 2),
                    'inference_budget_s': round(call_timeout, 3),
                    'model_swap_detected': bool(warm_info.get('model_swap_detected')),
                    'failure_category': cat,
                }
                last_error = err

                # H07: Policy block must stop immediately, NO failover
                if err.is_policy or (err.status == 403 and not automatic):
                    raise PolicyBlocked(f"Request blocked by content policy: {err}")

                if err.status == 402:
                    raise PolicyBlocked('Provider requires payment; paid inference is disabled')

                # 400 Bad Request: Do not retry (client error)
                if err.status in (400, 422) or (err.status == 401 and not automatic):
                    raise

                # 429 Rate Limit: apply Retry-After cooldown
                if err.status == 429:
                    cooldown_time = err.retry_after if err.retry_after > 0 else 60.0
                    self._cool(p, cooldown_time)
                elif err.status in (500, 502, 503, 504):
                    # An empty reply is one model's answer, not an outage: the connection's other models stay available.
                    # Nor does one failing model close a connection he chose by hand: resting only helps to pick another.
                    if not request.get('provider_name') and not getattr(err, 'answered', False):
                        self._cool(p, 30.0)

                # Check max attempts limit
                if attempt_budget_used >= attempt_limit:
                    break

            except StateError:
                raise
            except Exception as exc:
                elapsed = time.monotonic() - call_start
                self._record(p, req_task, sample, success=False, elapsed=elapsed, status=500)
                last_error = exc
                if attempt_budget_used >= attempt_limit:
                    break

        if last_error:
            if isinstance(last_error, RouterError):
                last_error.upstream_attempted = attempts > 0
                raise last_error
            raise Exhausted(f"All eligible providers exhausted. Last error: {last_error}", upstream_attempted=attempts > 0,
                            diagnostics=self._request_diagnostics(request))
        diagnostics = self._request_diagnostics(request)
        summary = ''
        if diagnostics:
            primary = diagnostics[0]
            reasons = ','.join(primary.get('reasons') or []) or 'UNKNOWN'
            summary = f" ({primary.get('provider')}: {primary.get('code', reasons)})"
        raise Exhausted("No eligible provider available for request criteria" + summary,
                        upstream_attempted=False, diagnostics=diagnostics)

    def _request_diagnostics(self, request: dict) -> list[dict[str, Any]]:
        """Specific, non-generic reasons why each configured provider was not eligible.

        Returns at most one entry per provider, ordered with the explicitly
        requested provider first. It never performs a network request or
        reveals credentials.
        """
        req_task = request.get('axx_task', 'chat')
        req_sensitive = bool(request.get('axx_sensitive', False))
        needs_tools = bool(request.get('tools'))
        needs_vision = any(
            isinstance(m.get('content'), list) and any(
                isinstance(part, dict) and part.get('type') == 'image_url' for part in m.get('content'))
            for m in request.get('messages', []) if isinstance(m, dict)
        )
        automatic = request.get('selection_mode', 'manual') == 'automatic_free'
        structured = 'output_schema' in request or 'effort' in request
        requested_provider = request.get('provider_name')
        requested_model = request.get('model')
        rows: list[dict[str, Any]] = []
        for p in self.providers:
            reasons: list[str] = []
            codes: list[str] = []
            if requested_provider and p.get('name') != requested_provider:
                continue
            if not p.get('enabled', False):
                reasons.append('Proveedor deshabilitado en la configuración'); codes.append('PROVIDER_DISABLED')
            if p.get('candidate_only') is True and not request.get('probe'):
                reasons.append('Marcado solo como candidato'); codes.append('CANDIDATE_ONLY')
            if requested_model:
                clean_req = str(requested_model).removeprefix('models/')
                clean_p = str(p.get('model', '')).removeprefix('models/')
                allowed_override = (p.get('kind') == 'ollama_cloud'
                                    and re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', str(requested_model)))
                if not allowed_override and clean_req != clean_p:
                    reasons.append('El modelo solicitado no coincide con el configurado'); codes.append('MODEL_MISMATCH')
            if structured and p.get('protocol') != 'anthropic' and not _local_choice(p, request):
                reasons.append('La ruta no admite salida estructurada solicitada'); codes.append('STRUCTURED_OUTPUT_UNSUPPORTED')
            if automatic and not automatic_free(p):
                reasons.append('Ruta no confirmada como gratuita para selección automática'); codes.append('NOT_FREE_AUTOMATIC')
            if not self.allow_paid and automatic is False and not p.get('free_confirmed', False) and not p.get('billing_allowed', False):
                reasons.append('Presupuesto/facturación no autorizada para esta conexión'); codes.append('BUDGET_NOT_AUTHORIZED')
            if needs_tools and 'tools' not in p.get('capabilities', []):
                reasons.append('El modelo seleccionado no soporta herramientas'); codes.append('TOOLS_UNSUPPORTED')
            if needs_vision and 'vision' not in p.get('capabilities', []):
                reasons.append('El modelo seleccionado no soporta visión'); codes.append('VISION_UNSUPPORTED')
            if not request.get('probe'):
                tasks = p.get('tasks')
                if tasks and '*' not in tasks and req_task not in tasks:
                    reasons.append(f'El modelo no declara aptitud para la tarea {req_task}'); codes.append('TASK_UNSUPPORTED')
            if req_sensitive and not p.get('allow_sensitive', False):
                reasons.append('Restricción de privacidad: datos sensibles no autorizados en esta conexión'); codes.append('PRIVACY_RESTRICTED')
            key_env = p.get('api_key_env')
            if not _optional_auth(p) and (not key_env or key_env not in os.environ or not os.environ[key_env].strip()):
                reasons.append('Credencial ausente para la conexión'); codes.append('CREDENTIAL_MISSING')
            if not reasons:
                # Passed static filters: either it was tried and failed, or
                # admission (cooldown/quota/attempt budget) rejected it.
                reasons.append('Sin admisión disponible: cuota, cooldown o presupuesto de intentos agotado')
                codes.append('ADMISSION_UNAVAILABLE')
            rows.append({'provider': p.get('name'), 'model': p.get('model'),
                         'reasons': reasons, 'code': codes[0] if codes else 'UNAVAILABLE'})
        if not rows and requested_provider:
            known = [p.get('name') for p in self.providers]
            rows.append({'provider': requested_provider, 'model': requested_model,
                         'reasons': ['La conexión solicitada no existe en la configuración actual'],
                         'code': 'PROVIDER_NOT_FOUND', 'configured_providers': known[:20]})
        if not rows:
            rows.append({'provider': None, 'model': requested_model,
                         'reasons': ['No hay conexiones configuradas y habilitadas'],
                         'code': 'NO_PROVIDERS_CONFIGURED'})
        return rows[:20]

    def chat_stream(
        self,
        request: dict,
        *,
        on_chunk: Callable[[dict], None] | None = None,
        cancel_event: Any = None,
        deadline_time: float | None = None,
        http_receipts: list | None = None,
        stream_transport: Callable = http_stream_transport,
    ) -> dict:
        """Real streaming chat route preserving H01-H10 validation, quotas and tool safety."""
        req_copy = dict(request)
        req_copy['stream'] = False
        self.validate_request(req_copy)
        previous_transport = self.transport
        def _bound_stream(provider, payload, timeout, **kwargs):
            if on_chunk is not None:
                on_chunk({'type': 'start'})  # Each attempt writes its own text.
            return stream_transport(
                provider,
                payload,
                timeout,
                on_chunk=on_chunk,
                cancel_event=cancel_event,
                response_observer=kwargs.get('response_observer'),
            )
        _bound_stream.real = stream_transport is http_stream_transport
        self.transport = _bound_stream
        try:
            return self.chat(req_copy, deadline_time=deadline_time, http_receipts=http_receipts)
        finally:
            self.transport = previous_transport

    def _real_transport(self) -> bool:
        return self.transport is http_transport or getattr(self.transport, 'real', False)

    def status(self) -> dict:
        """Returns local health projection with explicit local quota semantics (H09)."""
        day = dt.datetime.now(dt.timezone.utc).date().isoformat()
        now = time.time()
        providers_status = []

        for p in self.providers:
            name = p['name']
            scope_id = p.get('quota_scope_id') or name
            
            # Local attempts
            usage_row = self.db.execute(
                'SELECT attempts FROM usage WHERE name=? AND day=?', (name, day)
            ).fetchone()
            attempts_today = usage_row[0] if usage_row else 0
            scope_row = self.db.execute('SELECT attempts FROM scope_usage WHERE scope_id=? AND day=?', (scope_id, day)).fetchone()
            scope_attempts = scope_row[0] if scope_row else 0
            scope_limit = self._scope_limit(p)

            # Cooldown check
            cooldown_row = self.db.execute(
                'SELECT MAX(until) FROM cooldown WHERE name=? OR quota_scope_id=?', (name, scope_id)
            ).fetchone()
            cooldown_remaining = max(0.0, cooldown_row[0] - now) if cooldown_row and cooldown_row[0] is not None else 0.0

            # Metrics
            m_row = self.db.execute(
                'SELECT successes, failures, latency_ms, last_status FROM metrics WHERE name=?', (name,)
            ).fetchone()
            if m_row:
                s, f, lat, st = m_row
                total_m = s + f
                mean_lat = (lat / total_m) if total_m > 0 else 0.0
                metrics_dict = {
                    'successes': s,
                    'failures': f,
                    'mean_attempt_ms': round(mean_lat, 2),
                    'last_status': st
                }
            else:
                metrics_dict = {'successes': 0, 'failures': 0, 'mean_attempt_ms': 0.0, 'last_status': None}

            # State determination (H09: 'ready' explicitly documented as local eligibility)
            key_env = p.get('api_key_env')
            has_key = _optional_auth(p) or bool(key_env and os.environ.get(key_env, '').strip())

            if not p.get('enabled', False):
                state = 'disabled'
            elif p.get('free_confirmed') is not True and p.get('billing_allowed') is not True:
                state = 'free_not_confirmed'
            elif not has_key:
                state = 'missing_key'
            elif cooldown_remaining > 0:
                state = 'cooldown'
            elif attempts_today >= p['daily_attempt_limit'] or scope_attempts >= scope_limit:
                state = 'local_quota_exhausted'
            else:
                state = 'ready_locally'

            providers_status.append({
                'name': name,
                'model': p['model'],
                'state': state,
                'quota_scope_id': scope_id,
                'capabilities': p.get('capabilities', []),
                'tasks': p.get('tasks', ['*']),
                'automatic_free_eligible': (automatic_free(p) and bool(p.get('context_window'))
                                            and 'text' in p['capabilities'] and state == 'ready_locally'
                                            and p.get('gateway_attempt_limit', 1) <= self.max_attempts),
                'cost_evidence': p.get('cost_evidence', 'unknown'),
                'route_kind': p.get('route_kind', 'unknown'),
                'context_window': p.get('context_window'),
                'image_context_tokens': p.get('image_context_tokens'),
                'task_priority': p.get('task_priority', {}),
                'gateway_attempt_limit': p.get('gateway_attempt_limit'),
                'gateway_profile_verified': p.get('gateway_profile_verified', False),
                'attempts_today': attempts_today,
                'daily_attempt_limit': p['daily_attempt_limit'],
                'scope_attempts_today': scope_attempts,
                'scope_daily_attempt_limit': scope_limit,
                'cooldown_remaining_seconds': round(cooldown_remaining, 1),
                'metrics': metrics_dict
            })

        return {
            'day_utc': day,
            'quota_source': 'local_attempts_only',
            'providers': providers_status
        }

def cli_main():
    """CLI entry point with safe stdin limit and UTF-8 handling."""
    parser = argparse.ArgumentParser(description="Axx Hardened Inference Router")
    parser.add_argument('--config', default='providers.example.json', help='Path to providers config JSON')
    parser.add_argument('--state', default='state.db', help='Path to state SQLite database')
    parser.add_argument('--status', action='store_true', help='Print status and exit')
    parser.add_argument('--reset-cooldown', metavar='NAME', help='Reset cooldown for provider')
    parser.add_argument('action', nargs='?', default=None, choices=['chat', 'status', 'reset-cooldown'])
    parser.add_argument('target', nargs='?', default=None)

    args = parser.parse_args()

    # Load configuration
    cfg_path = Path(args.config)
    if not cfg_path.exists():
        sys.stderr.write(f"Configuration file not found: {cfg_path}\n")
        sys.exit(1)

    try:
        config = parse_strict_json(cfg_path.read_bytes())
    except Exception as e:
        sys.stderr.write(f"Configuration error: {e}\n")
        sys.exit(1)

    router = None
    try:
        router = Router(config, state=args.state)
        
        # Handle status
        if args.status or args.action == 'status':
            st = router.status()
            sys.stdout.buffer.write(json.dumps(st, indent=2).encode('utf-8'))
            sys.stdout.buffer.write(b'\n')
            sys.exit(0)

        # Handle reset-cooldown
        reset_target = args.reset_cooldown or (args.target if args.action == 'reset-cooldown' else None)
        if reset_target:
            router.reset_cooldown(reset_target)
            sys.stdout.buffer.write(json.dumps({'ok': True, 'reset': reset_target}).encode('utf-8'))
            sys.stdout.buffer.write(b'\n')
            sys.exit(0)

        # Handle chat action: safe limited stdin read (H01)
        if args.action == 'chat' or args.action is None:
            max_limit = router.max_request_bytes + 1
            raw_input = sys.stdin.buffer.read(max_limit)
            if len(raw_input) > router.max_request_bytes:
                sys.stderr.write(f"Request payload exceeds max_request_bytes limit ({router.max_request_bytes})\n")
                sys.exit(1)
            
            try:
                req_obj = parse_strict_json(raw_input)
            except Exception as e:
                sys.stderr.write(f"Invalid JSON on stdin: {e}\n")
                sys.exit(1)

            res = router.chat(req_obj)
            sys.stdout.buffer.write(json.dumps(res, indent=2).encode('utf-8'))
            sys.stdout.buffer.write(b'\n')
            sys.exit(0)

    except Exception as exc:
        err_code = getattr(exc, 'code', 'PROCESS_FAILURE')
        err_dict = {'error': {'code': err_code, 'message': str(exc)}}
        sys.stdout.buffer.write(json.dumps(err_dict, indent=2).encode('utf-8'))
        sys.stdout.buffer.write(b'\n')
        sys.exit(1)
    finally:
        if router:
            router.close()

if __name__ == '__main__':
    cli_main()
