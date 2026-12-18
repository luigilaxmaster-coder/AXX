"""Optional Laya System 1 adapter over the existing /v1/systemone contract.

Laya Multilingual (convaiinnovations/laya-multilingual, 322M, Apache-2.0) is a
non-autoregressive typed-decision model.  This module never downloads weights,
never executes actions and never replaces REFLEX.  It calls an already-running
``laya-serve``-compatible HTTP endpoint, returns typed advisory decisions and
fails open (``ok=False``) on timeout, error, budget or rate limits.

Endpoint contract (Laya ``laya-serve`` / Jev-compatible)::

    POST /v1/systemone
    {"state": {...}, "questions": {"name": {"type": "choice" | "score" | "noul",
                                             "instructions": "...",
                                             "criteria": {...} | [...]}}}

The response is parsed defensively; unknown fields are ignored and a malformed
answer never raises into the LIVE audio/decision path.  No audio, images,
secrets or raw captures are sent: only a bounded textual state.
"""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from typing import Any, Callable

LAYA_MODELS = {
    'multilingual': 'convaiinnovations/laya-multilingual',
    'english': 'convaiinnovations/laya',
    'typed-decisions': 'convaiinnovations/laya-typed-decisions',
}
DEFAULT_MODEL = LAYA_MODELS['multilingual']
DEFAULT_BASE_URL = 'http://127.0.0.1:8000'
DEFAULT_ENDPOINT = '/v1/systemone'
DECISION_KINDS = ('attention', 'intent', 'backchannel', 'correction',
                  'quick_decision', 'semantic_endpoint', 'stale_context')
MAX_TEXT = 2000
MAX_STATE_BYTES = 8192
MAX_QUESTIONS = 4
MAX_RESPONSE_BYTES = 256 * 1024


class SystemOneError(ValueError):
    """Bounded adapter failure; never includes credentials or raw state."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def strict_json(raw: bytes) -> Any:
    def bad_constant(value):
        raise ValueError('non_finite_json')
    return json.loads(raw.decode('utf-8'), parse_constant=bad_constant)


def validate_endpoint(base_url: str, endpoint: str) -> str:
    base = str(base_url or '').strip().rstrip('/')
    path = str(endpoint or DEFAULT_ENDPOINT).strip()
    if not base or len(base) > 300 or len(path) > 120 or not path.startswith('/'):
        raise SystemOneError('invalid_endpoint')
    parsed = urllib.parse.urlsplit(base)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise SystemOneError('invalid_endpoint')
    host = parsed.hostname.lower()
    loopback = host in ('localhost', '127.0.0.1', '::1')
    if parsed.scheme == 'http' and not loopback:
        raise SystemOneError('https_required_for_non_loopback')
    return base + path


def _choice(label: str, yes: str, no: str) -> dict[str, Any]:
    return {'type': 'choice', 'instructions': label,
            'criteria': {'A': yes, 'B': no}}


def build_questions(kind: str) -> dict[str, dict[str, Any]]:
    """Return <=20-option Spanish schemas for one decision kind."""
    if kind not in DECISION_KINDS:
        raise SystemOneError('unknown_kind')
    if kind == 'attention':
        return {
            'attention': {
                'type': 'choice',
                'instructions': ('Clasifica la atención del usuario en español dominicano: '
                                 '¿es un turno directo, un backchannel breve, una corrección, '
                                 'una pregunta, una orden de parar/pausar, ruido o conversación?'),
                'criteria': {
                    'direct_user': 'orden, petición o frase dirigida claramente a Axx',
                    'backchannel': 'sí, ok, ajá, sigue, dale, entiendo, señal breve de escucha',
                    'correction': 'corrige, cambia de objetivo, «no era», «mejor la otra»',
                    'question': 'pregunta o consulta que no debe ejecutarse como orden',
                    'stop_or_pause': 'para, espera, pausa, cancela, detente, déjalo así',
                    'noise': 'ruido, televisión, conversación ajena o fragmento sin intención',
                    'other': 'otro caso no listado',
                },
            },
            'needs_response': _choice('¿Requiere una respuesta o acción de Axx?',
                                      'sí requiere respuesta o acción', 'no requiere respuesta'),
        }
    if kind == 'intent':
        return {
            'intent': {
                'type': 'choice',
                'instructions': ('Clasifica la intención operativa de la frase. REFLEX local '
                                 'tiene prioridad para órdenes deterministas.'),
                'criteria': {
                    'reflex_action': 'abrir, cerrar, buscar, desplazar, atrás, volumen, clic, señalar',
                    'quick_task': 'tarea acotada de un paso que puede resolver DeepSeek',
                    'complex_reasoning': 'planificación, análisis, diseño o comparación compleja',
                    'question': 'pregunta informativa o conversacional',
                    'correction': 'corrección de una orden o cambio de objetivo',
                    'conversation': 'saludo, charla breve o seguimiento social',
                    'other': 'otro caso',
                },
            },
            'needs_confirmation': _choice('¿La orden es ambigua o requiere aclaración antes de actuar?',
                                          'sí es ambigua o falta contexto', 'no es clara y ejecutable'),
        }
    if kind == 'backchannel':
        return {
            'backchannel': _choice('Durante la respuesta de Axx, ¿el usuario solo da un backchannel?',
                                   'sí, es un backchannel breve que no cancela', 'no, es una interrupción real'),
            'intent_after': {
                'type': 'choice',
                'instructions': '¿Qué quiere hacer el usuario con esa interrupción?',
                'criteria': {
                    'continue_working': 'seguir trabajando o continuar sin cancelar',
                    'pause': 'pausar temporalmente',
                    'cancel_task': 'cancelar la tarea actual',
                    'correction': 'corregir o cambiar el objetivo',
                    'emergency_stop': 'detener todo inmediatamente',
                    'question': 'hacer una pregunta',
                    'other': 'otro caso',
                },
            },
        }
    if kind == 'correction':
        return {
            'correction': {
                'type': 'choice',
                'instructions': '¿La frase corrige o redirige una intención anterior?',
                'criteria': {
                    'none': 'no corrige ni redirige nada',
                    'change_target': 'cambia de ventana, app, pestaña o destino',
                    'cancel_current': 'cancela o descarta lo que se estaba haciendo',
                    'pause': 'pausa o pide esperar',
                    'new_instruction': 'reemplaza por una instrucción nueva',
                },
            },
            'is_correction': _choice('¿Es una corrección explícita o implícita?',
                                     'sí corrige una orden previa', 'no es una corrección'),
        }
    if kind == 'quick_decision':
        return {
            'decision': {
                'type': 'choice',
                'instructions': ('Decide el enrutamiento rápido sin ejecutar nada: REFLEX '
                                 'determinista conserva prioridad si la orden coincide.'),
                'criteria': {
                    'reflex_priority': 'orden determinista disponible en REFLEX local',
                    'clarify': 'falta contexto o hay ambigüedad; preguntar antes de actuar',
                    'review': 'confianza baja o caso dudoso; revisar sin actuar',
                    'delegate_fast': 'tarea acotada delegable a un modelo rápido',
                    'delegate_reasoning': 'razonamiento complejo para un modelo mayor',
                    'do_not_act': 'pregunta, negación, cita, backchannel o ruido: no actuar',
                },
            },
            'is_executable': _choice('¿La frase es una orden ejecutable y no una pregunta, negación o cita?',
                                     'sí es una orden ejecutable', 'no debe ejecutarse como orden'),
        }
    if kind == 'semantic_endpoint':
        return {
            'endpoint': {
                'type': 'choice',
                'instructions': ('¿El final de la frase es un cierre semántico completo o el '
                                 'usuario se quedó pensando a medias?'),
                'criteria': {
                    'complete': 'la idea u orden está completa',
                    'incomplete': 'frase cortada o falta información esencial',
                    'stop_requested': 'el usuario pide detenerse, pausar o cancelar',
                },
            },
            'is_complete': _choice('¿Se puede promover este texto como transcripción final?',
                                   'sí está completo para procesar', 'no está incompleto'),
        }
    if kind == 'stale_context':
        return {
            'context_freshness': {
                'type': 'choice',
                'instructions': ('Evalúa si la referencia del usuario («eso», «ahí», «la otra») '
                                 'sigue siendo válida con el contexto observado actual.'),
                'criteria': {
                    'fresh': 'el contexto actual coincide y está vigente',
                    'stale_window': 'la ventana u observación cambió; el objetivo puede ser obsoleto',
                    'missing_target': 'no hay objetivo observado suficiente',
                    'ambiguous': 'hay varios candidatos o la referencia es ambigua',
                },
            },
            'should_abstain': _choice('¿Debe abstenerse de actuar sin nueva observación?',
                                      'sí debe pedir observación o aclaración', 'no el contexto es suficiente'),
        }
    raise SystemOneError('unknown_kind')


def _state_for_request(text: str, kind: str, extra: dict[str, Any] | None) -> dict[str, Any]:
    extra = extra if isinstance(extra, dict) else {}
    state: dict[str, Any] = {
        'language': 'es-DO',
        'kind': kind,
        'utterance': str(text or '')[:MAX_TEXT],
    }
    for key in ('active_tts', 'has_active_operation', 'has_window', 'has_point',
                'has_ax_elements', 'candidate_count', 'intent_revision', 'engine',
                'active_operation', 'window_changed', 'observation_id'):
        if key in extra:
            value = extra[key]
            if isinstance(value, (bool, int, float)) or value is None:
                state[key] = value
            elif isinstance(value, str):
                state[key] = value[:200]
    if isinstance(extra.get('ax_roles'), list):
        state['ax_roles'] = [str(v)[:40] for v in extra['ax_roles'][:16] if isinstance(v, str)]
    encoded = json.dumps(state, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > MAX_STATE_BYTES:
        # Keep the text bounded first; metadata is small and bounded above.
        state['utterance'] = state['utterance'][:max(1, MAX_TEXT // 2)]
        encoded = json.dumps(state, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(encoded) > MAX_STATE_BYTES:
            state = {'language': 'es-DO', 'kind': kind, 'utterance': state['utterance'][:1000]}
    return state


def _primary_decision(kind: str, answers: dict[str, Any]) -> dict[str, Any]:
    def choice(name: str) -> tuple[str | None, float, dict[str, Any]]:
        answer = answers.get(name)
        if not isinstance(answer, dict):
            return None, 0.0, {}
        label = answer.get('choice')
        if not isinstance(label, str) or not label:
            return None, 0.0, answer
        confidence = answer.get('confidence')
        if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= float(confidence) <= 1:
            distribution = answer.get('distribution') if isinstance(answer.get('distribution'), dict) else {}
            numeric = [float(v) for v in distribution.values()
                       if type(v) in (int, float) and math.isfinite(v) and 0 <= float(v) <= 1]
            confidence = max(numeric) if numeric else 0.0
        return label, float(confidence), answer

    if kind == 'attention':
        label, conf, raw = choice('attention')
        needed, conf2, _ = choice('needs_response')
        return {'decision': label, 'confidence': conf, 'needs_response': needed == 'A',
                'secondary_confidence': conf2, 'raw': {'attention': raw}}
    if kind == 'intent':
        label, conf, raw = choice('intent')
        ambiguous, conf2, _ = choice('needs_confirmation')
        return {'decision': label, 'confidence': conf, 'needs_confirmation': ambiguous == 'A',
                'secondary_confidence': conf2, 'raw': {'intent': raw}}
    if kind == 'backchannel':
        label, conf, raw = choice('backchannel')
        intent, conf2, _ = choice('intent_after')
        is_backchannel = label == 'A'
        if not is_backchannel and intent == 'continue_working':
            is_backchannel = True
        return {'decision': 'backchannel' if is_backchannel else 'interruption',
                'confidence': conf, 'continue_working': bool(is_backchannel or intent == 'continue_working'),
                'intent_after': intent, 'secondary_confidence': conf2, 'raw': {'backchannel': raw}}
    if kind == 'correction':
        label, conf, raw = choice('correction')
        explicit, conf2, _ = choice('is_correction')
        return {'decision': label, 'confidence': conf,
                'is_correction': bool(label and label != 'none' or explicit == 'A'),
                'secondary_confidence': conf2, 'raw': {'correction': raw}}
    if kind == 'quick_decision':
        label, conf, raw = choice('decision')
        executable, conf2, _ = choice('is_executable')
        return {'decision': label, 'confidence': conf, 'is_executable': executable == 'A',
                'secondary_confidence': conf2, 'raw': {'decision': raw}}
    if kind == 'semantic_endpoint':
        label, conf, raw = choice('endpoint')
        complete, conf2, _ = choice('is_complete')
        return {'decision': label, 'confidence': conf,
                'complete': bool(label == 'complete' and complete != 'B'),
                'stop_requested': label == 'stop_requested',
                'secondary_confidence': conf2, 'raw': {'endpoint': raw}}
    if kind == 'stale_context':
        label, conf, raw = choice('context_freshness')
        abstain, conf2, _ = choice('should_abstain')
        return {'decision': label, 'confidence': conf,
                'should_abstain': bool(abstain == 'A' or label != 'fresh'),
                'secondary_confidence': conf2, 'raw': {'context_freshness': raw}}
    return {'decision': None, 'confidence': 0.0}


class LayaSystemOne:
    """Thread-safe optional client for a self-hosted /v1/systemone endpoint."""

    def __init__(self, *, base_url: str = DEFAULT_BASE_URL, endpoint: str = DEFAULT_ENDPOINT,
                 model: str = DEFAULT_MODEL, timeout_ms: int = 180,
                 confidence_threshold: float = 0.72,
                 max_calls_per_minute: int = 30, max_calls_per_session: int = 200,
                 api_key_resolver: Callable[[], str | None] | None = None,
                 transport: Callable[..., dict[str, Any]] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time):
        self.url = validate_endpoint(base_url, endpoint)
        if not isinstance(model, str) or not 1 <= len(model) <= 160:
            raise SystemOneError('invalid_model')
        if type(timeout_ms) is not int or not 50 <= timeout_ms <= 5000:
            raise SystemOneError('invalid_timeout')
        if type(confidence_threshold) not in (int, float) or not 0 < float(confidence_threshold) <= 1:
            raise SystemOneError('invalid_threshold')
        if type(max_calls_per_minute) is not int or not 1 <= max_calls_per_minute <= 600:
            raise SystemOneError('invalid_rate_limit')
        if type(max_calls_per_session) is not int or not 1 <= max_calls_per_session <= 10000:
            raise SystemOneError('invalid_session_limit')
        self.model = model
        self.timeout_s = timeout_ms / 1000.0
        self.confidence_threshold = float(confidence_threshold)
        self.max_calls_per_minute = max_calls_per_minute
        self.max_calls_per_session = max_calls_per_session
        self.api_key_resolver = api_key_resolver
        self._transport = transport or self._default_transport
        self.clock = clock
        self.wall_clock = wall_clock
        self._lock = threading.RLock()
        self._recent: deque[float] = deque()
        self._consecutive_failures = 0
        self._circuit_open_until = 0.0
        self._session_calls: dict[str, int] = {}
        self._stats: dict[str, Any] = {
            'calls': 0, 'failures': 0, 'timeouts': 0, 'rate_limited': 0,
            'circuit_rejected': 0, 'queries': 0, 'state_bytes': 0,
            'total_latency_ms': 0.0, 'last_latency_ms': None,
            'last_reason': None, 'last_error': None, 'by_kind': {},
        }

    def _default_transport(self, url: str, headers: dict[str, str], payload: dict[str, Any],
                           timeout_s: float) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        request = urllib.request.Request(url, data=body, headers=headers, method='POST')
        try:
            with urllib.request.build_opener(_NoRedirect()).open(request, timeout=timeout_s) as response:
                if response.status != 200:
                    raise SystemOneError('http_status')
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise SystemOneError('response_too_large')
                parsed = strict_json(raw)
                if not isinstance(parsed, dict):
                    raise SystemOneError('invalid_response_shape')
                return parsed
        except urllib.error.HTTPError as exc:
            raise SystemOneError(f'http_{exc.code}') from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, 'reason', None)
            if isinstance(reason, TimeoutError):
                raise SystemOneError('timeout') from None
            raise SystemOneError('network_error') from None
        except TimeoutError:
            raise SystemOneError('timeout') from None
        except (ValueError, OSError):
            raise SystemOneError('network_error') from None

    def _circuit_open(self) -> bool:
        return self._circuit_open_until > self.clock()

    def status(self) -> dict[str, Any]:
        with self._lock:
            now = self.clock()
            self._prune_window(now)
            calls = self._stats['calls']
            total = float(self._stats['total_latency_ms'])
            return {
                'provider': 'laya_http', 'model': self.model, 'endpoint_path': urllib.parse.urlsplit(self.url).path,
                'base_url': urllib.parse.urlsplit(self.url).netloc, 'configured': True,
                'contract': 'POST /v1/systemone (Laya laya-serve / Jev-compatible)',
                'license': 'Apache-2.0 (convaiinnovations/laya-multilingual, 322M)',
                'downloaded_by_axx': False, 'download_requires_owner_authorization': True,
                'timeout_ms': int(self.timeout_s * 1000), 'confidence_threshold': self.confidence_threshold,
                'max_calls_per_minute': self.max_calls_per_minute,
                'max_calls_per_session': self.max_calls_per_session,
                'calls': calls, 'failures': self._stats['failures'], 'timeouts': self._stats['timeouts'],
                'rate_limited': self._stats['rate_limited'], 'circuit_rejected': self._stats['circuit_rejected'],
                'queries': self._stats['queries'], 'state_bytes': self._stats['state_bytes'],
                'mean_latency_ms': round(total / calls, 3) if calls else None,
                'last_latency_ms': self._stats['last_latency_ms'],
                'last_reason': self._stats['last_reason'], 'last_error': self._stats['last_error'],
                'by_kind': json.loads(json.dumps(self._stats['by_kind'])),
                'circuit_open': self._circuit_open(),
                'estimated_cost_usd': 0.0, 'cost_basis': 'self-hosted; no provider billing in AXX',
                'privacy': {'sends_audio': False, 'sends_images': False, 'sends_secrets': False,
                            'state_fields': ['language', 'kind', 'utterance', 'bounded_context_flags']},
            }

    def _prune_window(self, now: float) -> None:
        cutoff = now - 60.0
        while self._recent and self._recent[0] < cutoff:
            self._recent.popleft()

    def _admit(self, session_id: str | None) -> str | None:
        now = self.clock()
        if self._circuit_open():
            self._stats['circuit_rejected'] += 1
            return 'circuit_open'
        self._prune_window(now)
        if len(self._recent) >= self.max_calls_per_minute:
            self._stats['rate_limited'] += 1
            return 'rate_limited'
        if session_id:
            key = str(session_id)[:160]
            if self._session_calls.get(key, 0) >= self.max_calls_per_session:
                self._stats['rate_limited'] += 1
                return 'session_limit'
        return None

    def _record_failure(self, reason: str) -> None:
        self._stats['failures'] += 1
        self._stats['last_error'] = reason
        self._consecutive_failures += 1
        if self._consecutive_failures >= 3:
            # Short circuit; a later call probes again automatically.
            self._circuit_open_until = self.clock() + 15.0
            self._consecutive_failures = 2

    def evaluate(self, text: str, *, kind: str, state: dict[str, Any] | None = None,
                 session_id: str | None = None) -> dict[str, Any]:
        """Return an advisory typed decision; never execute side effects."""
        if kind not in DECISION_KINDS:
            return self._fail(kind, 'unknown_kind', session_id)
        clean = str(text or '').strip()
        if len(clean) < 1 or len(clean) > MAX_TEXT:
            return self._fail(kind, 'invalid_text', session_id)
        with self._lock:
            denied = self._admit(session_id)
            if denied:
                self._stats['last_reason'] = denied
                return self._fail(kind, denied, session_id, counted=False)
            now = self.clock()
            self._recent.append(now)
            self._stats['calls'] += 1
            if session_id:
                key = str(session_id)[:160]
                self._session_calls[key] = self._session_calls.get(key, 0) + 1
        questions = build_questions(kind)
        request_state = _state_for_request(clean, kind, state)
        payload = {'state': request_state, 'questions': questions}
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
        api_key = None
        if self.api_key_resolver is not None:
            try:
                api_key = self.api_key_resolver()
            except Exception:
                api_key = None
        if api_key:
            headers['Authorization'] = 'Bearer ' + api_key
        state_bytes = len(json.dumps(request_state, ensure_ascii=False).encode('utf-8'))
        started = self.clock()
        try:
            raw = self._transport(self.url, headers, payload, self.timeout_s)
            elapsed_ms = max(0.0, (self.clock() - started) * 1000.0)
            if not isinstance(raw, dict) or not isinstance(raw.get('answers'), dict):
                raise SystemOneError('invalid_response_shape')
            answers = raw['answers']
            if len(answers) > MAX_QUESTIONS or any(name not in questions for name in answers):
                raise SystemOneError('unexpected_answer_fields')
            for name, answer in answers.items():
                if not isinstance(answer, dict):
                    raise SystemOneError('invalid_answer_shape')
                criteria = questions[name].get('criteria')
                label = answer.get('choice')
                if isinstance(criteria, dict) and label is not None and label not in criteria:
                    raise SystemOneError('invalid_choice')
                if isinstance(criteria, list) and label is not None and label not in criteria:
                    raise SystemOneError('invalid_choice')
            primary = _primary_decision(kind, answers)
            if not primary.get('decision'):
                raise SystemOneError('missing_primary_answer')
            confidence = float(primary.get('confidence') or 0.0)
            route = raw.get('route') if isinstance(raw.get('route'), str) else None
            abstain = raw.get('abstain') is True or raw.get('abstained') is True or route == 'review'
            prediction_set = raw.get('prediction_set') or primary.get('raw', {}).get('prediction_set')
            ambiguous = isinstance(prediction_set, list) and len(prediction_set) > 1
            review = bool(abstain or ambiguous or confidence < self.confidence_threshold)
            normalized = {
                'ok': True, 'provider': 'laya_http', 'model': self.model, 'kind': kind,
                'decision': primary.get('decision'), 'confidence': round(confidence, 6),
                'route': 'review' if review else 'auto', 'abstain': bool(review),
                'reasons': [r for r in (
                    'provider_abstain' if abstain else None,
                    'ambiguous_prediction_set' if ambiguous else None,
                    'below_threshold' if confidence < self.confidence_threshold else None,
                ) if r],
                'primary': primary, 'answers': answers,
                'routing': raw.get('routing') if isinstance(raw.get('routing'), dict) else {},
                'latency_ms': round(elapsed_ms, 3), 'queries': len(questions), 'state_bytes': state_bytes,
                'usage': {'requests': 1, 'queries': len(questions), 'state_bytes': state_bytes,
                          'estimated_cost_usd': 0.0},
                'advisory_only': True, 'reflex_priority': True,
            }
            with self._lock:
                self._consecutive_failures = 0
                self._circuit_open_until = 0.0
                self._stats['queries'] += len(questions)
                self._stats['state_bytes'] += state_bytes
                self._stats['total_latency_ms'] += elapsed_ms
                self._stats['last_latency_ms'] = round(elapsed_ms, 3)
                self._stats['last_reason'] = normalized['route']
                by_kind = self._stats['by_kind'].setdefault(kind, {'calls': 0, 'review': 0, 'failures': 0})
                by_kind['calls'] += 1
                if review:
                    by_kind['review'] += 1
            return normalized
        except SystemOneError as exc:
            elapsed_ms = max(0.0, (self.clock() - started) * 1000.0)
            reason = str(exc)
            with self._lock:
                self._stats['total_latency_ms'] += elapsed_ms
                self._stats['last_latency_ms'] = round(elapsed_ms, 3)
                if reason == 'timeout':
                    self._stats['timeouts'] += 1
                self._record_failure(reason)
                by_kind = self._stats['by_kind'].setdefault(kind, {'calls': 0, 'review': 0, 'failures': 0})
                by_kind['failures'] += 1
            return self._fail(kind, reason, session_id, counted=True)
        except Exception:
            with self._lock:
                self._record_failure('adapter_error')
            return self._fail(kind, 'adapter_error', session_id, counted=True)

    def _fail(self, kind: str, reason: str, session_id: str | None, *, counted: bool = False) -> dict[str, Any]:
        return {
            'ok': False, 'provider': 'laya_http', 'model': self.model, 'kind': kind,
            'decision': None, 'confidence': 0.0, 'route': 'review', 'abstain': True,
            'reasons': [reason], 'error': reason, 'latency_ms': None, 'queries': 0, 'state_bytes': 0,
            'usage': {'requests': 1 if counted else 0, 'queries': 0, 'state_bytes': 0,
                      'estimated_cost_usd': 0.0},
            'advisory_only': True, 'reflex_priority': True,
        }


def from_profile(profile: dict[str, Any] | None, *, api_key_resolver: Callable[[], str | None] | None = None,
                 transport: Callable[..., dict[str, Any]] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time) -> LayaSystemOne | None:
    """Build the optional adapter only when the owner enabled it in the profile."""
    engine = profile.get('systemone') if isinstance(profile, dict) else None
    if not isinstance(engine, dict) or engine.get('enabled') is not True:
        return None
    try:
        return LayaSystemOne(
            base_url=str(engine.get('base_url') or DEFAULT_BASE_URL),
            endpoint=str(engine.get('endpoint') or DEFAULT_ENDPOINT),
            model=str(engine.get('model') or DEFAULT_MODEL),
            timeout_ms=int(engine.get('timeout_ms') or 180),
            confidence_threshold=float(engine.get('confidence_threshold') or 0.72),
            max_calls_per_minute=int(engine.get('max_calls_per_minute') or 30),
            max_calls_per_session=int(engine.get('max_calls_per_session') or 200),
            api_key_resolver=api_key_resolver, transport=transport,
            clock=clock, wall_clock=wall_clock,
        )
    except (SystemOneError, TypeError, ValueError):
        return None
