"""Private inference boundary: bounded workers, wall deadline and cancellation."""
from __future__ import annotations
import json
import collections
import copy
import hashlib
import ipaddress
import math
import os
import queue
import re
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from .router import (Router, RouterError, RequestError, UpstreamError, NoRedirect, classify_failure,
                     parse_strict_json, http_transport, profile_id, source_context_reason, visible_text,
                     declared_text_variant)
from .process_manager import spawn_managed_process, terminate_process_tree

MAX_WORKER_INPUT = 3 * 1024 * 1024
MAX_WORKER_OUTPUT = 8 * 1024 * 1024
MAX_PARTIAL_TEXT = 100_000
MAX_WORKER_ERROR = 64 * 1024
SOURCE_CHANNEL = b'AXX-SOURCE-1\n'
MAX_SOURCE_FRAME = 512
SPARE_WORKER_SECONDS = 120


def legacy_local_provider(connection, model, config):
    """Resolve a desktop legacy connection for one request, never a saved provider.

    Legacy renderer endpoints are origins, not arbitrary URL paths. Keep the
    same restriction and never forward credentials or use a configured fallback.
    """
    if (not isinstance(connection, dict) or set(connection) != {'kind', 'base_url'}
            or connection.get('kind') not in ('ollama', 'compat')
            or not isinstance(model, str) or not 1 <= len(model) <= 200
            or model != model.strip() or any(ord(c) < 32 for c in model)):
        raise RequestError('Invalid legacy local connection or model')
    raw = connection.get('base_url')
    if (not isinstance(raw, str) or not 1 <= len(raw) <= 2048
            or any(c.isspace() or ord(c) < 32 for c in raw)
            or any(c in raw for c in ('\\', '?', '#', '%'))):
        raise RequestError('Invalid legacy loopback origin')
    try:
        url = urllib.parse.urlsplit(raw)
        host, port = url.hostname, url.port
        loopback = host == 'localhost' or (host is not None and ipaddress.ip_address(host).is_loopback)
    except ValueError:
        raise RequestError('Invalid legacy loopback origin') from None
    if (url.scheme not in ('http', 'https') or not loopback or url.username is not None
            or url.password is not None or url.path not in ('', '/')
            or (port is not None and not 1 <= port <= 65535) or raw.rstrip('/').endswith(':')):
        raise RequestError('Legacy connection requires an HTTP(S) loopback origin')
    authority = f'[{host}]' if ':' in host else host
    if port is not None:
        authority += f':{port}'
    base = f'{url.scheme}://{authority}/v1'
    kind = connection['kind']
    existing = [p for p in config.get('providers', []) if isinstance(p, dict) and p.get('kind') == kind
                and p.get('base_url', '').rstrip('/') == base and p.get('model') == model]
    # Reuse existing limits/identity when present; do not reset quota counters.
    provider = copy.deepcopy(existing[0]) if len(existing) == 1 else {
        'name': 'legacy-loopback-' + hashlib.sha256(f'{kind}\n{base}\n{model}'.encode()).hexdigest()[:24],
        'daily_attempt_limit': 1000, 'max_output_tokens': 16384,
        'capabilities': ['text'], 'tasks': ['chat'], 'route_kind': 'direct',
        'cost_evidence': 'direct_local', 'free_confirmed': True,
    }
    provider.update(kind=kind, base_url=base, model=model, protocol='openai',
                    api_key_env='AXX_LEGACY_LOOPBACK_NO_CREDENTIAL', enabled=True,
                    billing_allowed=False, auth_optional=True, legacy_loopback=True)
    provider.pop('fallback_models', None)
    return provider


def worker_environment(config, request):
    """Only eligible inference credentials enter a child, never the host token.

    The existing router still selects/verifies the exact destination. This is
    process isolation, not an alternate provider selection or a permission grant.
    """
    providers = config.get('providers', [])
    references = {p.get('api_key_env') for p in providers} - {None, ''}
    result = {k: v for k, v in os.environ.items() if k not in references
        and not re.search(r'KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH', k, re.I)}
    for provider in providers:
        if provider.get('enabled') is not True: continue
        if request.get('selection_mode') != 'automatic_free':
            if request.get('provider_name') and provider['name'] != request['provider_name']: continue
            if request.get('model') and provider['model'] != request['model']:
                if not ((provider.get('kind') == 'ollama_cloud' and request.get('provider_name') == provider['name'])
                        or declared_text_variant(provider, request)):
                    continue
        else:
            from .router import automatic_free
            if not automatic_free(provider): continue
        reference = provider.get('api_key_env')
        if reference and reference in os.environ and not provider.get('legacy_loopback'):
            result[reference] = os.environ[reference]
    return result


def _source_json(raw):
    def unique(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise ValueError('Duplicate source protocol keys')
        return dict(pairs)
    def constant(_):
        raise ValueError('Non-finite source protocol value')
    return json.loads(raw.decode('utf8'), object_pairs_hook=unique, parse_constant=constant)



def normalize_usage(usage):
    """One shape for every provider: input_tokens (not served from cache), output_tokens and cache read/write tokens."""
    if not isinstance(usage, dict):
        return {}
    number = lambda value: value if type(value) is int and value >= 0 else None
    cached = number(usage.get('cache_read_input_tokens'))
    if cached is None and isinstance(usage.get('prompt_tokens_details'), dict):
        cached = number(usage['prompt_tokens_details'].get('cached_tokens'))
    prompt = number(usage.get('input_tokens'))
    if prompt is None and number(usage.get('prompt_tokens')) is not None:
        prompt = max(0, usage['prompt_tokens'] - (cached or 0))  # OpenAI-style prompt_tokens includes the cached part
    out = {'input_tokens': prompt, 'output_tokens': number(usage.get('output_tokens', usage.get('completion_tokens'))),
           'cache_read_input_tokens': cached, 'cache_creation_input_tokens': number(usage.get('cache_creation_input_tokens'))}
    return {k: v for k, v in out.items() if v is not None}

MAX_DEADLINE_MS = 300000  # chat stays at 70 s by its callers; a detailed 3D plan from a reasoning model needs minutes

class SourceDestinationPolicy:
    """In-process authority; never accepted from a request/model JSON field."""
    __slots__ = ('_allowed_profile_ids', '_revalidate')
    def __init__(self, allowed_profile_ids, revalidate):
        ids = tuple(sorted(set(allowed_profile_ids)))
        if (not 1 <= len(ids) <= 16 or not all(isinstance(key, str) and re.fullmatch('[0-9a-f]{32}', key) for key in ids)
                or not callable(revalidate)):
            raise ValueError('SOURCE_DESTINATION_UNAUTHORIZED: política interna inválida')
        self._allowed_profile_ids, self._revalidate = ids, revalidate

    @property
    def allowed_profile_ids(self):
        return self._allowed_profile_ids

    def authorize(self, identity=None, *, deadline_mono=None, cancelled=None):
        def check():
            if cancelled is not None and cancelled():
                raise RouterError('Source request cancelled', code='CANCELLED')
            if deadline_mono is not None and time.monotonic() >= deadline_mono:
                raise RouterError('Source admission deadline exceeded', code='DEADLINE_EXCEEDED')
        check()
        try:
            current = set(self._revalidate(deadline_mono=deadline_mono, cancelled=cancelled)) & set(self.allowed_profile_ids)
        except ValueError:
            check()
            raise RouterError('SOURCE_DESTINATION_UNAUTHORIZED: consentimiento sin vigencia',
                              code='SOURCE_DESTINATION_UNAUTHORIZED') from None
        check()
        if not current or identity is not None and identity not in current:
            raise RouterError('SOURCE_DESTINATION_UNAUTHORIZED: destino sin consentimiento vigente',
                              code='SOURCE_DESTINATION_UNAUTHORIZED')
        return tuple(sorted(current))


def _attempt_details(source):
    read = source.get if isinstance(source, dict) else lambda key, default=None: getattr(source, key, default)
    details = {key: read(key) for key in ('upstream_attempts', 'attempt_budget_used')
               if type(read(key)) is int and read(key) >= 0}
    attempted = read('upstream_attempted')
    if any(value > 0 for value in details.values()):
        details['upstream_attempted'] = True
    elif type(attempted) is bool:
        details['upstream_attempted'] = attempted
        if attempted is False:
            details.update(upstream_attempts=0, attempt_budget_used=0)
        else:
            # Inconsistent zero counts cannot release a mission reservation.
            details = {'upstream_attempted': True}
    return details


class ActiveRequest:
    def __init__(self, request_id, deadline_mono, cancel_event=None, dispatch_observer=None, source_policy=None):
        self.request_id, self.deadline_mono = request_id, deadline_mono
        self.cancelled, self.completed = False, False
        self.terminal_state = self.process = self.job = None
        self.lock = threading.Lock()
        self.partial_cond = threading.Condition(self.lock)
        self.cancel_event = cancel_event
        self.dispatch_observer = dispatch_observer
        self.source_policy = source_policy
        self.partials, self.text = False, ''

    def set_partial(self, text: str) -> None:
        with self.partial_cond:
            self.text = text
            self.partial_cond.notify_all()

    def finish_partial(self) -> None:
        with self.partial_cond:
            self.completed = True
            self.partial_cond.notify_all()

    def is_cancelled(self):
        return self.cancelled or (self.cancel_event is not None and self.cancel_event.is_set())

def cloud_web(config, request):
    """Ollama Cloud's own web search/read, called where the credential already lives."""
    provider = next((p for p in config.get('providers', []) if p.get('name') == request.get('provider_name')
                     and p.get('enabled') is True and p.get('kind') == 'ollama_cloud'), None)
    key = os.environ.get((provider or {}).get('api_key_env') or '', '').strip()
    if not key:
        raise RequestError('Ollama Cloud no está conectado')
    kind, value = request['axx_web']['kind'], request['axx_web']['value']
    payload = {'query': value, 'max_results': 10} if kind == 'search' else {'url': value}
    call = urllib.request.Request('https://ollama.com/api/web_' + kind, data=json.dumps(payload).encode(), method='POST',
                                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    try:
        with urllib.request.build_opener(NoRedirect()).open(call, timeout=40) as response:
            data = parse_strict_json(response.read(4 * 1024 * 1024))
    except urllib.error.HTTPError as exc:
        raise UpstreamError(exc.code, message=f'La búsqueda web respondió HTTP {exc.code}') from None
    if kind == 'search':
        return {'results': [{k: str(row.get(k) or '')[:1200] for k in ('title', 'url', 'content')} for row in data.get('results', [])[:10]]}
    return {'title': str(data.get('title') or '')[:300], 'content': str(data.get('content') or '')[:20000],
            'links': [str(link)[:400] for link in (data.get('links') or [])[:60]]}


def worker_main(state_path: str) -> int:
    """Legacy terminal JSON, or opt-in source admission on the same pipes."""
    router, dispatched, http_receipts = None, False, []
    try:
        first = sys.stdin.buffer.readline(MAX_WORKER_INPUT + 1)
        source_channel = first == SOURCE_CHANNEL
        raw = sys.stdin.buffer.readline(MAX_WORKER_INPUT + 1) if source_channel else first + sys.stdin.buffer.read(max(0, MAX_WORKER_INPUT + 1 - len(first)))
        if len(raw) > MAX_WORKER_INPUT:
            raise RequestError('Worker input exceeds size limit')
        data = parse_strict_json(raw)
        if not isinstance(data, dict):
            raise RequestError('Worker input must be an object')
        config = data['config']
        if config.get('allow_paid', False) is not False:
            raise RequestError('Paid inference is disabled')
        seconds = data.get('remaining_seconds', 70)
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= MAX_DEADLINE_MS / 1000:
            raise RequestError('Invalid worker deadline')
        router = Router(config, state=state_path)
        source_options = {}
        if source_channel:
            policy = data.get('source_policy')
            if (not isinstance(policy, dict) or set(policy) != {'version', 'allowed_profile_ids'} or type(policy['version']) is not int or policy['version'] != 1
                    or not isinstance(policy['allowed_profile_ids'], list) or not 1 <= len(policy['allowed_profile_ids']) <= 16
                    or any(not isinstance(key, str) or not re.fullmatch('[0-9a-f]{32}', key) for key in policy['allowed_profile_ids'])
                    or len(set(policy['allowed_profile_ids'])) != len(policy['allowed_profile_ids'])):
                raise RequestError('Invalid internal source destination policy')
            ordinal = 0
            def admit(identity):
                nonlocal ordinal
                ordinal += 1
                if ordinal > 16:
                    raise RequestError('Source admission frame limit exceeded')
                frame = {'source_attempt': 1, 'ordinal': ordinal, 'profile_id': identity, 'nonce': uuid.uuid4().hex}
                sys.stdout.buffer.write(json.dumps(frame).encode('utf8') + b'\n'); sys.stdout.buffer.flush()
                raw_reply = sys.stdin.buffer.readline(MAX_SOURCE_FRAME + 1)
                if len(raw_reply) > MAX_SOURCE_FRAME or not raw_reply.endswith(b'\n'):
                    raise RouterError('Source admission channel closed', code='SOURCE_DESTINATION_UNAUTHORIZED')
                try: reply = _source_json(raw_reply)
                except Exception: reply = None
                if (not isinstance(reply, dict) or reply.get('permitted') is not True
                        or type(reply.get('source_attempt')) is not int or type(reply.get('ordinal')) is not int
                        or reply != dict(frame, permitted=True)):
                    raise RouterError('Source attempt was not authorized', code='SOURCE_DESTINATION_UNAUTHORIZED')
            source_options = {'source_profile_ids': tuple(policy['allowed_profile_ids']), 'source_attempt_guard': admit}
        elif 'source_policy' in data:
            raise RequestError('Source policy requires the dedicated admission channel')
        request, deadline = data['request'], time.monotonic() + seconds
        dispatched = True
        if 'axx_web' in request:
            result = cloud_web(config, request)
        elif data.get('partials') is True and not source_channel:
            parts = []
            def progress(event):
                if event.get('type') == 'start':
                    parts.clear()
                elif event.get('type') == 'text_delta':
                    parts.append(event['delta'])
                    text = visible_text(''.join(parts)).lstrip()
                    if text and '<think>'.startswith(text.lower()):
                        return
                    sys.stdout.buffer.write(json.dumps({'partial': text}).encode('utf-8') + b'\n'); sys.stdout.buffer.flush()
            result = router.chat_stream(request, on_chunk=progress, deadline_time=deadline, http_receipts=http_receipts)
        else:
            result = router.chat(request, deadline_time=deadline, http_receipts=http_receipts, **source_options)
        response, code = {'ok': True, 'result': result}, 0
    except Exception as exc:
        error_code = getattr(exc, 'code', 'PROCESS_FAILURE')
        if isinstance(exc, UpstreamError) and exc.status == 504:
            error_code = 'DEADLINE_EXCEEDED'
        response = {'ok': False, 'error': {'code': error_code, 'message': str(exc),
                    'retryable': error_code in ('UPSTREAM_TEMPORARY', 'NO_PROVIDER_AVAILABLE', 'STATE_UNAVAILABLE')}}
        response['error'].update(_attempt_details(exc) if dispatched else _attempt_details({'upstream_attempted': False}))
        if getattr(exc, 'diagnostics', None):
            response['error']['diagnostics'] = copy.deepcopy(exc.diagnostics)
        if isinstance(exc, UpstreamError):
            response['error']['upstream_http_status'] = exc.status
        failure_cat = getattr(exc, 'failure_category', None) or classify_failure(
            str(exc),
            exc.status if isinstance(exc, UpstreamError) else None,
            cancelled=(error_code == 'CANCELLED'),
        )
        response['error']['failure_category'] = failure_cat
        stage_tel = getattr(exc, 'stage_telemetry', None)
        if isinstance(stage_tel, dict):
            response['error']['stage_telemetry'] = stage_tel
        usage = normalize_usage(getattr(exc, 'response_usage', None))
        if usage:
            response['error']['usage'] = usage
        finish_reason = getattr(exc, 'finish_reason', None)
        if isinstance(finish_reason, str):
            response['error']['finish_reason'] = finish_reason[:40]
        code = 1
    finally:
        if router:
            router.close()
    # One bounded terminal envelope, not an acknowledgement stream. The worker
    # does not receive source refs or know the mission ledger.
    response['dispatch_receipt'] = {'version': 1, 'endpoint_receipts': http_receipts}
    encoded = json.dumps(response, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > MAX_WORKER_OUTPUT:
        encoded = b'{"ok":false,"error":{"code":"INVALID_RESPONSE","message":"Response exceeds worker limit","retryable":false}}'
        code = 1
    sys.stdout.buffer.write(encoded + b'\n')
    sys.stdout.buffer.flush()
    return code

class InferenceAdapter:
    supports_cancel_event = True
    supports_dispatch_observer = True
    supports_source_destination_policy = True

    def __init__(self, config: dict, state_path: str | Path = 'state.db', *, router_instance: Router | None = None):
        if config.get('allow_paid', False) is not False:
            raise ValueError('Paid inference is disabled')
        self.config, self.state_path = config, Path(state_path).resolve()
        self.router = router_instance or Router(config, state=self.state_path)
        self.active_requests, self.conversation_locks = {}, {}
        self.cancelled_early = collections.deque(maxlen=64)  # cancelled while AXX was still preparing them
        self.lock = threading.RLock()
        self.cost_gate = self._cost_gate(config)
        self.spare = None  # (environment, process, job) waiting for the next question

    def _cost_gate(self, config):
        if config.get('inference_budgets') is None: return None
        from .budget import InferenceCostGate
        return InferenceCostGate(self.state_path, config['inference_budgets'])

    def _spawn_worker(self, env):
        command = ([sys.executable, '--router-worker'] if getattr(sys, 'frozen', False)
                   else [sys.executable, '-m', 'backend.server', '--router-worker'])
        return spawn_managed_process(command + ['--state', str(self.state_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env, cwd=str(Path(__file__).resolve().parents[2]))

    def prewarm(self, request: dict) -> bool:
        """Start the next question's worker while he is still speaking (0.8 s here). It has received nothing and contacts nobody."""
        try:
            env = worker_environment(self.config, request)
            with self.lock:
                if self.router is None or self.spare and self.spare[0] == env and self.spare[1].poll() is None:
                    return False
            proc, job = self._spawn_worker(env)
        except Exception:
            return False  # only a head start: the question itself reports what is wrong
        with self.lock:
            closed = self.router is None
            extra = (env, proc, job) if closed else self.spare
            if not closed:
                self.spare = (env, proc, job)
        if extra:
            self._end_spare(extra)
        if closed:
            return False
        timer = threading.Timer(SPARE_WORKER_SECONDS, self._drop_spare, [proc])
        timer.daemon = True
        timer.start()
        return True

    def _take_spare(self, env):
        with self.lock:
            if self.spare is None or self.spare[0] != env or self.spare[1].poll() is not None:
                return None
            (_, proc, job), self.spare = self.spare, None
            return proc, job

    def _drop_spare(self, only=None):
        with self.lock:
            if self.spare is None or only is not None and self.spare[1] is not only:
                return
            spare, self.spare = self.spare, None
        self._end_spare(spare)

    @staticmethod
    def _end_spare(spare):
        _, proc, job = spare
        terminate_process_tree(proc, job)
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            pipe.close()

    def close(self):
        with self.lock:
            ids = list(self.active_requests)
        for request_id in ids:
            self.cancel(request_id)
        with self.lock:
            if self.router:
                self.router.close()
                self.router = None
            if self.cost_gate: self.cost_gate.close()
        self._drop_spare()

    def update_config(self, new_config: dict):
        new_gate = self._cost_gate(new_config)
        try:
            new_router = Router(new_config, state=self.state_path)
        except Exception:
            if new_gate: new_gate.close()
            raise
        with self.lock:
            for active in self.active_requests.values():
                if active.source_policy is not None:
                    active.cancelled = True
            self.config = new_config
            if self.router:
                try:
                    self.router.close()
                except Exception:
                    pass
            self.router = new_router
            if self.cost_gate: self.cost_gate.close()
            self.cost_gate = new_gate
        self._drop_spare()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def get_status(self) -> dict:
        with self.lock:
            result = self.router.status() if self.router else {'error': 'Adapter closed', 'providers': []}
            if self.cost_gate: result['inference_budgets'] = self.cost_gate.snapshot()
            return result

    def record_outcome(self, route: dict, task: str, outcome: str) -> dict:
        with self.lock:
            if self.router is None:
                raise ValueError('Adapter closed')
            return self.router.record_outcome(route, task, outcome)

    def cancel(self, request_id: str) -> bool:
        with self.lock:
            req = self.active_requests.get(request_id)
            if not req:
                self.cancelled_early.append(request_id)
                return False
            with req.lock:
                if req.completed or req.terminal_state:
                    self.cancelled_early.append(request_id)  # that call is over; its next tool round must not start
                    return False
                req.cancelled, req.terminal_state = True, 'CANCELLED'
                proc, job = req.process, req.job
        if proc:
            terminate_process_tree(proc, job)
        return True

    @staticmethod
    def _error(request_id, code, message, retryable=False, upstream_attempted=None,
               upstream_attempts=None, attempt_budget_used=None, upstream_http_status=None,
               failure_category=None, stage_telemetry=None, diagnostics=None):
        result = {'request_id': request_id, 'ok': False,
                'error': {'code': code, 'retryable': retryable, 'message': message}}
        result['error'].update(_attempt_details({'upstream_attempted': upstream_attempted,
            'upstream_attempts': upstream_attempts, 'attempt_budget_used': attempt_budget_used}))
        if type(upstream_http_status) is int and 100 <= upstream_http_status <= 599:
            result['error']['upstream_http_status'] = upstream_http_status
        if isinstance(failure_category, str) and failure_category:
            result['error']['failure_category'] = failure_category
        if isinstance(stage_telemetry, dict):
            result['error']['stage_telemetry'] = stage_telemetry
        if diagnostics:
            result['error']['diagnostics'] = copy.deepcopy(diagnostics)[:20]
        return result

    @staticmethod
    def _observe_dispatch(active, event, accounting=None):
        if active.dispatch_observer is None:
            return
        try:
            active.dispatch_observer(event)
        except Exception:
            # Neither observer/SQLite diagnostics nor late model content may
            # become a source-derived error message.
            error = RouterError('Cannot persist source dispatch receipt', code='STATE_UNAVAILABLE')
            for key, value in _attempt_details(accounting or {}).items():
                setattr(error, key, value)
            raise error from None

    @staticmethod
    def _terminal_endpoint_receipts(worker, config):
        receipt = worker.get('dispatch_receipt', {'version': 1, 'endpoint_receipts': []})
        if (not isinstance(receipt, dict) or set(receipt) != {'version', 'endpoint_receipts'}
                or type(receipt['version']) is not int or receipt['version'] != 1
                or not isinstance(receipt['endpoint_receipts'], list) or len(receipt['endpoint_receipts']) > 10):
            raise RouterError('Invalid source dispatch receipt', code='INVALID_RESPONSE')
        profiles = {profile_id(provider): provider for provider in config.get('providers', [])}
        result = []
        keys = {'ordinal', 'profile_id', 'provider_name', 'configured_model', 'endpoint_scope',
                'evidence_kind', 'status', 'at', 'downstream_confirmed'}
        for item in receipt['endpoint_receipts']:
            identity = item.get('profile_id') if isinstance(item, dict) else None
            provider = profiles.get(identity) if isinstance(identity, str) else None
            if (not provider or set(item) != keys or type(item['ordinal']) is not int or not 1 <= item['ordinal'] <= 10
                    or item['provider_name'] != provider['name'] or item['configured_model'] != provider['model']
                    or item['endpoint_scope'] != ('gateway_endpoint' if provider.get('kind') == 'freellmapi' else 'configured_endpoint')
                    or item['evidence_kind'] != 'http_response_headers' or item['downstream_confirmed'] is not False
                    or type(item['status']) is not int or not 100 <= item['status'] <= 599
                    or type(item['at']) not in (int, float) or not math.isfinite(item['at']) or not 0 < item['at'] <= time.time() + 5
                    or result and item['ordinal'] <= result[-1]['ordinal']):
                raise RouterError('Invalid source dispatch receipt', code='INVALID_RESPONSE')
            result.append(dict(item))
        return result

    def _worker_result(self, active, request, config_override=None):
        if active.is_cancelled():
            return {'ok': False, 'error': {'code': 'CANCELLED', 'message': 'Request cancelled before dispatch',
                                          'retryable': False, 'upstream_attempted': False}}
        worker_config = copy.deepcopy(self.config if config_override is None else config_override)
        # Preserve long visual requests and remove sub-microsecond clock subtraction noise.
        envelope = {'config': worker_config, 'request': request,
                    'remaining_seconds': min(MAX_DEADLINE_MS / 1000, max(.001, round(active.deadline_mono - time.monotonic(), 6)))}
        if active.source_policy is not None:
            active.source_policy.authorize(deadline_mono=active.deadline_mono, cancelled=active.is_cancelled)
            envelope['source_policy'] = {'version': 1, 'allowed_profile_ids': list(active.source_policy.allowed_profile_ids)}
        if active.partials:
            envelope['partials'] = True
        data = json.dumps(envelope,
                         allow_nan=False).encode('utf-8')
        if len(data) > MAX_WORKER_INPUT:
            raise RequestError('Worker input exceeds size limit')
        child_env = worker_environment(worker_config, request)
        if active.is_cancelled():
            return {'ok': False, 'error': {'code': 'CANCELLED', 'message': 'Request cancelled before dispatch',
                                          'retryable': False, 'upstream_attempted': False}}
        self._observe_dispatch(active, {'stage': 'unknown', 'code': 'CHANNEL_START', 'at': time.time()})
        if active.is_cancelled():
            return {'ok': False, 'error': {'code': 'CANCELLED', 'message': 'Request cancelled before dispatch',
                                          'retryable': False, 'upstream_attempted': False}}
        proc, job = self._take_spare(child_env) or self._spawn_worker(child_env)
        with active.lock:
            active.process, active.job = proc, job
        output, errors, overflow = bytearray(), bytearray(), threading.Event()
        admissions, invalid_frame = queue.Queue(maxsize=1), threading.Event()
        last_ordinal, nonces = 0, set()
        def collect(pipe, target, limit):
            try:
                while True:
                    chunk = pipe.read(8192)
                    if not chunk:
                        break
                    if len(target) + len(chunk) > limit:
                        overflow.set()
                        break
                    target.extend(chunk)
            finally:
                pipe.close()
        def collect_partials():
            try:
                while True:
                    line = proc.stdout.readline(MAX_WORKER_OUTPUT + 1)
                    if not line:
                        break
                    if line.startswith(b'{"partial":') and line.endswith(b'\n'):
                        active.set_partial(json.loads(line)['partial'][:MAX_PARTIAL_TEXT])
                    elif len(output) + len(line) > MAX_WORKER_OUTPUT:
                        overflow.set(); break
                    else:
                        output.extend(line)
            finally:
                proc.stdout.close()
        def collect_source():
            total = 0
            try:
                while True:
                    line = proc.stdout.readline(MAX_WORKER_OUTPUT + 1)
                    if not line:
                        break
                    total += len(line)
                    if total > MAX_WORKER_OUTPUT or not line.endswith(b'\n'):
                        overflow.set(); break
                    value = _source_json(line)
                    if isinstance(value, dict) and type(value.get('ok')) is bool:
                        if output:
                            invalid_frame.set(); break
                        output.extend(line)
                    elif (len(line) <= MAX_SOURCE_FRAME and not output and isinstance(value, dict)
                            and set(value) == {'source_attempt', 'ordinal', 'profile_id', 'nonce'}):
                        admissions.put_nowait(value)
                    else:
                        invalid_frame.set(); break
            except Exception:
                invalid_frame.set()
            finally:
                proc.stdout.close()
        stdout_reader = (threading.Thread(target=collect_source, daemon=True) if active.source_policy is not None
                         else threading.Thread(target=collect_partials, daemon=True) if active.partials
                         else threading.Thread(target=collect, args=(proc.stdout, output, MAX_WORKER_OUTPUT), daemon=True))
        readers = [stdout_reader,
                   threading.Thread(target=collect, args=(proc.stderr, errors, MAX_WORKER_ERROR), daemon=True)]
        write_errors = []
        initial_write_complete = threading.Event()
        acknowledgements, acknowledgement_pending = queue.Queue(maxsize=1), threading.Event()
        writer_stop = threading.Event()
        def write_input():
            try:
                # A cancellation during process creation must not deliver a request
                # to the child. Before stdin is written, it cannot contact upstream.
                if active.is_cancelled():
                    proc.stdin.close()
                    return
                proc.stdin.write(SOURCE_CHANNEL + data + b'\n' if active.source_policy is not None else data)
                if active.source_policy is None:
                    proc.stdin.close()
                else:
                    proc.stdin.flush()
                initial_write_complete.set()
                if active.source_policy is not None:
                    while not writer_stop.is_set():
                        try:
                            reply = acknowledgements.get(timeout=.02)
                        except queue.Empty:
                            if proc.poll() is not None:
                                break
                            continue
                        try:
                            if writer_stop.is_set() or active.is_cancelled() or time.monotonic() >= active.deadline_mono:
                                break
                            # One writer keeps blocked pipe writes outside the host deadline/cancellation loop.
                            proc.stdin.write(reply)
                            proc.stdin.flush()
                        finally:
                            acknowledgement_pending.clear()
            except (OSError, ValueError) as exc:
                write_errors.append(exc)
                if active.source_policy is None:
                    try:
                        proc.stdin.close()
                    except (OSError, ValueError):
                        pass
            finally:
                if active.source_policy is not None:
                    try:
                        proc.stdin.close()
                    except (OSError, ValueError):
                        pass
        writer = threading.Thread(target=write_input, daemon=True)
        for reader in readers:
            reader.start()
        writer.start()
        try:
            while proc.poll() is None:
                if active.is_cancelled():
                    return {'ok': False, 'error': {'code': 'CANCELLED', 'message': 'Request cancelled', 'retryable': False}}
                if overflow.is_set():
                    raise RouterError('Worker output exceeds size limit', code='INVALID_RESPONSE')
                if invalid_frame.is_set():
                    raise RouterError('Invalid source admission frame', code='INVALID_RESPONSE')
                try:
                    # An early frame must not block the deadline loop behind an unfinished pipe write.
                    frame = admissions.get_nowait() if initial_write_complete.is_set() and not acknowledgement_pending.is_set() else None
                except queue.Empty:
                    frame = None
                if frame is not None:
                    if (type(frame.get('source_attempt')) is not int or frame['source_attempt'] != 1
                            or type(frame.get('ordinal')) is not int or frame['ordinal'] != last_ordinal + 1 or frame['ordinal'] > 16
                            or not isinstance(frame.get('nonce'), str) or not re.fullmatch('[0-9a-f]{32}', frame['nonce'])
                            or frame['nonce'] in nonces or not isinstance(frame.get('profile_id'), str)
                            or not re.fullmatch('[0-9a-f]{32}', frame['profile_id'])):
                        raise RouterError('Invalid source admission frame', code='INVALID_RESPONSE')
                    last_ordinal = frame['ordinal']; nonces.add(frame['nonce'])
                    permitted = False
                    try:
                        with self.lock:
                            config_snapshot = self.config
                            current = {profile_id(p): p for p in config_snapshot.get('providers', [])}
                        original = {profile_id(p): p for p in worker_config.get('providers', [])}
                        identity = frame['profile_id']
                        if (identity in current and identity in original and source_context_reason(current[identity]) == 'eligible'
                                and source_context_reason(original[identity]) == 'eligible'):
                            # Policy acquisition is bounded/cancelable and must
                            # never retain the adapter lock while it waits.
                            active.source_policy.authorize(identity, deadline_mono=active.deadline_mono, cancelled=active.is_cancelled)
                            with self.lock:
                                permitted = (self.config is config_snapshot and not active.is_cancelled()
                                    and time.monotonic() < active.deadline_mono)
                    except Exception:
                        pass
                    # Never assume that initial flush proves the child drained
                    # its pipe. Enqueue without waiting; only the existing
                    # writer may touch stdin, including close during cleanup.
                    acknowledgement_pending.set()
                    try:
                        acknowledgements.put_nowait(json.dumps(dict(frame, permitted=permitted)).encode('utf8') + b'\n')
                    except queue.Full:
                        acknowledgement_pending.clear()
                        raise RouterError('Source acknowledgement queue exceeded its limit', code='INVALID_RESPONSE') from None
                if time.monotonic() >= active.deadline_mono:
                    raise RouterError('Inference wall deadline exceeded', code='DEADLINE_EXCEEDED')
                if write_errors:
                    raise RouterError('Inference worker input channel failed')
                time.sleep(.02)
            read_deadline = time.monotonic() + 1
            for reader in readers:
                reader.join(timeout=max(0, read_deadline - time.monotonic()))
            if overflow.is_set():
                raise RouterError('Worker output exceeds size limit', code='INVALID_RESPONSE')
            if invalid_frame.is_set() or not admissions.empty():
                raise RouterError('Invalid source admission frame', code='INVALID_RESPONSE')
            if not output:
                raise RouterError('Inference worker exited without a result')
            result = parse_strict_json(bytes(output))
            if not isinstance(result, dict) or type(result.get('ok')) is not bool:
                raise RouterError('Invalid inference worker envelope', code='INVALID_RESPONSE')
            if result['ok'] and proc.returncode != 0:
                raise RouterError('Inference worker failed after producing output')
            if active.dispatch_observer is not None:
                receipts = self._terminal_endpoint_receipts(result, worker_config)
                accounting = result.get('result', {}).get('axx_router', {}) if result['ok'] else result.get('error', {})
                self._observe_dispatch(active, {'stage': 'runtime_delivered', 'code': 'WORKER_TERMINAL',
                    'at': time.time(), 'endpoint_receipts': receipts}, accounting)
            return result
        finally:
            active.finish_partial()
            writer_stop.set()
            if proc.poll() is None:
                terminate_process_tree(proc, job)
            if job:
                job.close()
            # Worker termination releases blocked writes; join pipe threads for at most one further second.
            cleanup_deadline = time.monotonic() + 1
            for pipe_thread in [writer, *readers]:
                pipe_thread.join(timeout=max(0, cleanup_deadline - time.monotonic()))

    def partial(self, request_id: str, after: int = 0, wait: float = .4) -> dict:
        """Event-driven wait for streaming partial text beyond `after` chars (zero polling)."""
        until = time.monotonic() + max(0.0, float(wait))
        with self.lock:
            active = self.active_requests.get(request_id)
        if active is None:
            return {'active': False, 'text': ''}
        with active.partial_cond:
            while len(active.text) <= after and not active.completed and not active.is_cancelled():
                remaining = until - time.monotonic()
                if remaining <= 0:
                    break
                active.partial_cond.wait(timeout=remaining)
            text = active.text
            still_active = not active.completed and not active.is_cancelled()
        return {'active': still_active, 'text': text}

    def web(self, provider_name: str, kind: str, value: str) -> dict:
        """Search or read the public web through the owner's Ollama Cloud connection."""
        if kind not in ('search', 'fetch') or not isinstance(value, str) or not 1 <= len(value.strip()) <= 2000:
            raise RequestError('Invalid web request')
        if kind == 'fetch':
            u = urllib.parse.urlsplit(value)
            if u.scheme != 'https' or not u.hostname or u.username or u.password:
                raise RequestError('Only public HTTPS pages are supported')
        active = ActiveRequest(uuid.uuid4().hex, time.monotonic() + 60)
        with self.lock:
            if self.router is None or len(self.active_requests) >= 2:
                return self._error(active.request_id, 'BUSY', 'Inference capacity is busy', True, upstream_attempted=False)
            self.active_requests[active.request_id] = active
        try:
            return self._worker_result(active, {'axx_web': {'kind': kind, 'value': value.strip()}, 'provider_name': provider_name})
        except RouterError as exc:
            return self._error(active.request_id, getattr(exc, 'code', 'PROCESS_FAILURE'), str(exc), True)
        finally:
            with self.lock:
                self.active_requests.pop(active.request_id, None)

    def route_candidate(self, envelope: dict, provider_name: str, *, provider_override=None) -> dict:
        """Internal evaluation boundary: exact configured route, unchanged free policy and capacity."""
        return self.route(dict(envelope, selection_mode='automatic_free'), _candidate_provider=provider_name,
                          _candidate_override=provider_override)

    def route(self, envelope: dict, *, budget_context=None, trace_id: str | None = None, legacy_local=None, **kwargs):
        local_provider = None
        if legacy_local is not None:
            try:
                if (not isinstance(envelope, dict) or envelope.get('selection_mode', 'manual') != 'manual'
                        or (envelope.get('generation') or {}).get('tools') or kwargs.get('source_policy')
                        or kwargs.get('_candidate_provider') is not None):
                    raise RequestError('Legacy local inference requires a manual text route')
                local_provider = legacy_local_provider(legacy_local, envelope.get('model'), self.config)
                if envelope.get('provider_name') not in (None, '', local_provider['name']):
                    raise RequestError('Conflicting legacy provider identity')
                envelope = dict(envelope, provider_name=local_provider['name'], selection_mode='manual')
                kwargs['_legacy_provider'] = local_provider
            except (RequestError, ValueError, TypeError) as exc:
                return self._error(str((envelope if isinstance(envelope, dict) else {}).get('request_id') or uuid.uuid4().hex),
                                   'INVALID_REQUEST', str(exc), upstream_attempted=False)
        # Background work may fill two places; the third is for the person who is waiting.
        kwargs['_human'] = bool(budget_context) and budget_context.get('priority') == 'human'
        gate = self.cost_gate
        eff_trace = trace_id or (envelope.get('trace_id') if isinstance(envelope, dict) else None)
        if gate is None or not isinstance(envelope, dict) or envelope.get('selection_mode') == 'automatic_free':
            res = self._route(envelope, **kwargs)
            if eff_trace and isinstance(res, dict):
                res.setdefault('trace_id', eff_trace)
            return res
        reservation = None
        request_id = envelope.get('request_id') or uuid.uuid4().hex
        try:
            candidates = []
            for p in ([local_provider] if local_provider is not None else self.config.get('providers', [])):
                if not p.get('enabled'):
                    continue
                if envelope.get('provider_name') and p['name'] != envelope['provider_name']:
                    continue
                if envelope.get('model') and p['model'] != envelope['model']:
                    if p.get('kind') == 'ollama_cloud' and envelope.get('provider_name') == p['name']:
                        candidates.append({**p, 'model': envelope['model']})
                    continue
                candidates.append(p)
            if len(candidates) != 1:
                raise RequestError('A budgeted request requires one exact selected provider/model')
            generation = envelope.get('generation', {})
            if not isinstance(generation, dict): raise RequestError('generation must be an object')
            request = {'messages': envelope.get('messages', []), **generation}
            reservation = gate.reserve(request_id, candidates[0], request,
                budget_context or {'subsystem': envelope.get('task', 'chat'), 'priority': 'autonomous'})
            gate.delivered(reservation)
            result = self._route(dict(envelope, request_id=request_id,
                **({'upstream_attempt_budget': 1} if reservation else {})), **kwargs)
            receipt = gate.settle(reservation, result)
            if receipt: result['budget'] = receipt
            if eff_trace and isinstance(result, dict):
                result.setdefault('trace_id', eff_trace)
            return result
        except Exception as exc:
            if reservation:
                try: gate.settle(reservation, {'ok': False})
                except Exception: pass  # Keep the original durable reservation; do not release uncertain spend.
            err = self._error(str(request_id)[:128], getattr(exc, 'code', 'BUDGET_BLOCKED'),
                str(exc), upstream_attempted=False if reservation is None else True)
            if eff_trace:
                err['trace_id'] = eff_trace
            return err

    def _route(self, envelope: dict, *, _candidate_provider=None, _candidate_override=None, _legacy_provider=None, cancel_event=None,
              dispatch_observer=None, source_policy=None, _human=False) -> dict:
        request_id = str(uuid.uuid4())
        if not isinstance(envelope, dict):
            return self._error(request_id, 'INVALID_REQUEST', 'Envelope must be an object', upstream_attempted=False)
        request_id = envelope.get('request_id') or request_id
        if cancel_event is not None and not isinstance(cancel_event, threading.Event):
            return self._error(str(request_id)[:128], 'INVALID_REQUEST', 'Invalid internal cancellation event', upstream_attempted=False)
        if dispatch_observer is not None and not callable(dispatch_observer):
            return self._error(str(request_id)[:128], 'INVALID_REQUEST', 'Invalid internal dispatch observer', upstream_attempted=False)
        if source_policy is not None and (type(source_policy) is not SourceDestinationPolicy
                or envelope.get('sensitivity') != 'approved_sensitive' or cancel_event is None):
            return self._error(str(request_id)[:128], 'INVALID_REQUEST', 'Invalid internal source destination policy', upstream_attempted=False)
        conversation_id, deadline_ms = envelope.get('conversation_id', 'default'), envelope.get('deadline_ms', 70000)
        if (not isinstance(request_id, str) or not 1 <= len(request_id) <= 128
                or not isinstance(conversation_id, str) or not 1 <= len(conversation_id) <= 128
                or type(deadline_ms) is not int or not 1 <= deadline_ms <= MAX_DEADLINE_MS):
            return self._error(str(request_id)[:128], 'INVALID_REQUEST', 'Invalid request identity or deadline', upstream_attempted=False)
        if 'upstream_attempt_budget' in envelope and (type(envelope['upstream_attempt_budget']) is not int
                or not 1 <= envelope['upstream_attempt_budget'] <= 10):
            return self._error(request_id, 'INVALID_REQUEST', 'upstream_attempt_budget must be an integer between 1 and 10', upstream_attempted=False)
        if envelope.get('sensitivity', 'public') not in ('public', 'approved_sensitive'):
            return self._error(request_id, 'INVALID_REQUEST', 'Local-only content cannot use remote inference', upstream_attempted=False)
        active = ActiveRequest(request_id, time.monotonic() + deadline_ms / 1000, cancel_event, dispatch_observer, source_policy)
        active.partials = envelope.get('partials') is True and source_policy is None and _legacy_provider is None
        # An interrupted question frees its turn a moment after it is cancelled; the one replacing it waits for that.
        until = time.monotonic() + min(5, deadline_ms / 1000)
        while time.monotonic() < until and not active.is_cancelled():
            with self.lock:
                holder = self.active_requests.get(self.conversation_locks.get(conversation_id))
            if holder is None or not holder.is_cancelled(): break
            time.sleep(.02)
        with self.lock:
            if active.is_cancelled() or request_id in self.cancelled_early:
                return self._error(request_id, 'CANCELLED', 'Request cancelled before registration', upstream_attempted=False)
            if self.router is None:
                return self._error(request_id, 'PROCESS_FAILURE', 'Adapter closed', upstream_attempted=False)
            candidate_config = None
            if _legacy_provider is not None:
                candidate_config = copy.deepcopy(self.config)
                candidate_config['providers'] = [copy.deepcopy(_legacy_provider)]
                candidate_config['max_attempts'] = 1
            if _candidate_provider is not None:
                providers = [p for p in self.config.get('providers', []) if p['name'] == _candidate_provider]
                if len(providers) != 1 or envelope.get('selection_mode') != 'automatic_free':
                    return self._error(request_id, 'INVALID_REQUEST', 'Invalid candidate route', upstream_attempted=False)
                candidate_config = copy.deepcopy(self.config)
                candidate_config['providers'] = copy.deepcopy(providers)
                if _candidate_override is not None:
                    if not isinstance(_candidate_override, dict) or any(_candidate_override.get(key) != providers[0].get(key)
                            for key in ('name', 'base_url', 'api_key_env', 'gateway_dashboard_env', 'kind')):
                        return self._error(request_id, 'INVALID_REQUEST', 'Candidate route identity changed', upstream_attempted=False)
                    candidate_config['providers'] = [copy.deepcopy(_candidate_override)]
                candidate_config['providers'][0]['candidate_only'] = False
                # Isolation must retain the account limit imposed by every configured sibling route.
                candidate_config['providers'][0]['scope_limit'] = min(
                    self.router._scope_limit(providers[0]),
                    candidate_config['providers'][0].get('scope_limit', providers[0]['daily_attempt_limit']))
            if request_id in self.active_requests or conversation_id in self.conversation_locks or len(self.active_requests) >= 2 + _human:
                return self._error(request_id, 'BUSY', 'Inference capacity is busy', True, upstream_attempted=False)
            self.active_requests[request_id], self.conversation_locks[conversation_id] = active, request_id
        dispatched = False
        try:
            request = {'messages': envelope.get('messages', []), 'axx_task': envelope.get('task', 'chat'),
                       'selection_mode': envelope.get('selection_mode', 'manual'),
                       'axx_sensitive': envelope.get('sensitivity') == 'approved_sensitive'}
            if envelope.get('probe'):
                request['probe'] = True
            if envelope.get('cloud_only'):
                request['axx_cloud_only'] = True
            if 'upstream_attempt_budget' in envelope:
                request['axx_attempt_budget'] = envelope['upstream_attempt_budget']
            if envelope.get('model') and request['selection_mode'] != 'automatic_free':
                request['model'] = envelope['model']
            if envelope.get('provider_name') and request['selection_mode'] != 'automatic_free':
                request['provider_name'] = envelope['provider_name']
            generation = envelope.get('generation', {})
            if not isinstance(generation, dict):
                raise RequestError('generation must be an object')
            if set(generation) - {'temperature', 'max_tokens', 'tools', 'effort', 'output_schema'}:
                raise RequestError('Unsupported generation fields')
            for key in ('temperature', 'max_tokens', 'tools', 'effort', 'output_schema'):
                if key in generation:
                    request[key] = generation[key]
            self.router.validate_request(request)
            source_options = {}
            if source_policy is not None:
                source_policy.authorize(deadline_mono=active.deadline_mono, cancelled=active.is_cancelled)
                def admit(identity):
                    with self.lock:
                        if active.is_cancelled() or time.monotonic() >= active.deadline_mono:
                            raise RouterError('Source request cancelled', code='CANCELLED')
                        config_snapshot = self.config
                        current = next((p for p in config_snapshot.get('providers', []) if profile_id(p) == identity), None)
                        if current is None or source_context_reason(current) != 'eligible':
                            raise RouterError('SOURCE_DESTINATION_UNAUTHORIZED', code='SOURCE_DESTINATION_UNAUTHORIZED')
                    source_policy.authorize(identity, deadline_mono=active.deadline_mono, cancelled=active.is_cancelled)
                    with self.lock:
                        if self.config is not config_snapshot or active.is_cancelled() or time.monotonic() >= active.deadline_mono:
                            raise RouterError('Source request cancelled', code='CANCELLED')
                source_options = {'source_profile_ids': source_policy.allowed_profile_ids, 'source_attempt_guard': admit}
            if active.is_cancelled():
                return self._error(request_id, 'CANCELLED', 'Request cancelled before dispatch', upstream_attempted=False)
            # Injection is reserved for deterministic offline tests.
            dispatched = True
            if self.router.transport is not http_transport:
                self._observe_dispatch(active, {'stage': 'unknown', 'code': 'CHANNEL_START', 'at': time.time()})
                if active.is_cancelled():
                    return self._error(request_id, 'CANCELLED', 'Request cancelled before dispatch', upstream_attempted=False)
                self._observe_dispatch(active, {'stage': 'runtime_delivered', 'code': 'INLINE_TEST',
                    'at': time.time(), 'endpoint_receipts': []})
                if candidate_config is None:
                    raw_result = self.router.chat(request, deadline_time=active.deadline_mono, **source_options)
                else:
                    candidate_router = Router(candidate_config, state=self.state_path, transport=self.router.transport)
                    try:
                        raw_result = candidate_router.chat(request, deadline_time=active.deadline_mono, **source_options)
                    finally:
                        candidate_router.close()
            else:
                worker = self._worker_result(active, request) if candidate_config is None else self._worker_result(active, request, candidate_config)
                if not worker['ok']:
                    error = worker.get('error', {})
                    with active.lock:
                        if active.is_cancelled():
                            return self._error(request_id, 'CANCELLED', 'Request cancelled; late response discarded',
                                               **_attempt_details(error))
                        failed = self._error(request_id, error.get('code', 'PROCESS_FAILURE'),
                                             error.get('message', 'Inference failed'), bool(error.get('retryable')),
                                             upstream_http_status=error.get('upstream_http_status'),
                                             failure_category=error.get('failure_category'),
                                             stage_telemetry=error.get('stage_telemetry'),
                                             diagnostics=error.get('diagnostics'), **_attempt_details(error))
                        usage = normalize_usage(error.get('usage'))
                        if usage:
                            failed['usage'] = usage
                        if isinstance(error.get('finish_reason'), str):
                            failed['finish_reason'] = error['finish_reason'][:40]
                        return failed
                raw_result = worker['result']
            with active.lock:
                if active.is_cancelled():
                    return self._error(request_id, 'CANCELLED', 'Request cancelled; late response discarded',
                                       **_attempt_details(raw_result.get('axx_router', {})))
                if time.monotonic() >= active.deadline_mono:
                    return self._error(request_id, 'DEADLINE_EXCEEDED', 'Inference wall deadline exceeded',
                                       **_attempt_details(raw_result.get('axx_router', {})))
                self.router._validate_response_message(raw_result)
                active.completed, active.terminal_state = True, 'COMPLETED'
            finish_reason = raw_result['choices'][0].get('finish_reason')
            return {'request_id': request_id, 'ok': True, 'message': raw_result['choices'][0]['message'],
                    'route': raw_result.get('axx_router', {}), **({'finish_reason': finish_reason} if isinstance(finish_reason, str) else {}),
                    **({'usage': normalize_usage(raw_result['usage'])} if normalize_usage(raw_result.get('usage')) else {}),
                    **_attempt_details(raw_result.get('axx_router', {}))}
        except Exception as exc:
            code = getattr(exc, 'code', 'PROCESS_FAILURE')
            if isinstance(exc, UpstreamError) and exc.status == 504:
                code = 'DEADLINE_EXCEEDED'
            if active.is_cancelled():
                code = 'CANCELLED'
            return self._error(request_id, code, 'Request cancelled' if active.is_cancelled() else str(exc),
                               code in ('NO_PROVIDER_AVAILABLE', 'STATE_UNAVAILABLE', 'UPSTREAM_TEMPORARY'),
                               upstream_http_status=exc.status if isinstance(exc, UpstreamError) else None,
                               failure_category=getattr(exc, 'failure_category', None) or classify_failure(
                                   str(exc),
                                   exc.status if isinstance(exc, UpstreamError) else None,
                                   cancelled=active.is_cancelled(),
                               ),
                               stage_telemetry=getattr(exc, 'stage_telemetry', None),
                               diagnostics=getattr(exc, 'diagnostics', None),
                               **(_attempt_details(exc) if dispatched else _attempt_details({'upstream_attempted': False})))
        finally:
            with self.lock:
                self.active_requests.pop(request_id, None)
                if self.conversation_locks.get(conversation_id) == request_id:
                    self.conversation_locks.pop(conversation_id, None)
