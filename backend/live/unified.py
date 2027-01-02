"""Unified intelligence policy over existing AXX authorities.

Roles (no fan-out, one generative model call per turn/tool):
  * REFLEX deterministic (R0) always has priority;
  * Laya System 1 (optional) classifies attention/intent/quick decisions;
  * Gemini Native Live (optional) is the audiovisual transport/interface;
  * Ollama Cloud keeps primary operational reasoning (R1/R2);
  * DeepSeek executes bounded tasks (R1) and MiMo handles complex reasoning (R2);
  * R3 remains vision/tools through the existing provider matrix.
"""
from __future__ import annotations

import re
from typing import Any

DEFAULT_MODELS = {
    'R1': 'deepseek-v4.1-flash:1214',
    'R2': 'mimo-v2.6-pro',
    'R3': 'gemma4:31b',
}

COMPLEX_RE = re.compile(
    r'\b(?:planifica(?:r|ci[oó]n)?|dise[nñ]a(?:r)?|arquitectura|estrategia|analiza(?:r)?|'
    r'compara(?:r)?|investiga(?:r)?|razona(?:r)?|paso\s+a\s+paso|optimiza(?:r)?|'
    r'refactoriza(?:r)?|depura(?:r)?|diagn[oó]stica|demuestra(?:r)?|explica\s+en\s+profundidad|'
    r'multi\s*paso|complejo|profundo)\b', re.I)
FAST_TASK_RE = re.compile(
    r'\b(?:abre|abrir|cierra|cerrar|busca|buscar|escribe|redacta|resume|resumir|traduce|'
    r'traducir|calcula|calcular|lista|listar|env[ií]a|enviar|guarda|guardar|crea|crear|'
    r'corrige|corregir|extrae|extraer|ordena|ordenar|convierte|convertir)\b', re.I)

VISION_RE = re.compile(
    r'\b(?:pantalla|seleccionado|selecci[oó]n|ventana\s+actual|mira(?:r)?\s+(?:eso|esto|aqu[ií]|ah[ií]|(?:la\s+)?(?:pantalla|imagen|foto|ventana))|'
    r'chequea\s+(?:eso|esto|la\s+pantalla)|qu[eé]\s+(?:t[uú]\s+)?(?:crees|opinas|piensas)\s+de\s+(?:eso|esto)|'
    r'qu[eé]\s+ves(?:\s+(?:ah[ií]|aqu[ií]|en\s+pantalla))?|'
    r'observa(?:r)?\s+(?:la\s+)?(?:pantalla|ventana|imagen)|describe\s+(?:la\s+)?(?:pantalla|imagen)|'
    r'qu[eé]\s+(?:hay|tengo)\s+(?:en\s+pantalla|seleccionado)|'
    r'abre\s+eso\s+y\s+ponlo\s+del\s+otro\s+lado)\b', re.I)

TASK_ROUTES = {
    'classification': 'R1', 'classify': 'R1', 'chat': 'R1', 'fast': 'R1',
    'code': 'R1', 'tools': 'R1', 'tool': 'R1', 'parameters': 'R1', 'repair': 'R1',
    'delegation': 'R1', 'summary': 'R1', 'summarization': 'R1', 'writing': 'R1',
    'translation': 'R1', 'grounding': 'R1',
    'plan': 'R2', 'reasoning': 'R2', 'analysis': 'R2', 'architecture': 'R2',
    'strategy': 'R2', 'complex_reasoning': 'R2',
    'vision': 'R3',
}


class UnifiedIntelligencePolicy:
    def __init__(self, *, models: dict[str, str] | None = None,
                 provider_kind: str = 'ollama_cloud'):
        self.models = {**DEFAULT_MODELS, **(models or {})}
        self.provider_kind = provider_kind

    @classmethod
    def from_profile(cls, profile: dict[str, Any]) -> 'UnifiedIntelligencePolicy':
        """Resolve the existing saved LIVE profile, without global mutable state."""
        setup = profile.get('setup') or {}
        provider = profile.get('provider') or {}
        routing = profile.get('routing') or {}
        models = dict(DEFAULT_MODELS)
        for route, key in (('R1', 'fast_model'), ('R2', 'reasoning_model')):
            value = setup.get(key)
            if isinstance(value, str) and value.strip():
                models[route] = value.strip()
        for route in models:
            value = (routing.get(route) or {}).get('model')
            if isinstance(value, str) and value.strip():
                models[route] = value.strip()
        # A manual operational model applies to textual reasoning only. Vision
        # retains its own capability-specific route; REFLEX is never disabled.
        if setup.get('auto_model') is False or provider.get('auto_model') is False:
            manual = provider.get('manual_model') or models['R1']
            models.update(R1=manual, R2=manual)
        return cls(models=models)

    def describe(self) -> dict[str, Any]:
        return {
            'roles': {
                'audiovisual_interface': 'gemini_live_native (optional, on demand)',
                'deterministic_actions': 'axx-reflex/deterministic (R0, priority)',
                'system_one_classifier': 'convaiinnovations/laya-multilingual via /v1/systemone (optional)',
                'operational_reasoning': 'Ollama Cloud (primary)',
                'task_execution': f"Tareas ({self.models['R1']}, R1)",
                'complex_reasoning': f"Razonamiento complejo ({self.models['R2']}, R2)",
                'vision_tools': f"R3 ({self.models['R3']})",
            },
            'fan_out': False,
            'single_generative_call_per_turn': True,
            'reflex_priority': True,
            'routing': {'R1': self.models['R1'], 'R2': self.models['R2'], 'R3': self.models['R3'],
                        'provider_kind': self.provider_kind},
        }

    @staticmethod
    def _reflex_decision(semantic: dict[str, Any] | None, analysis: dict[str, Any] | None) -> bool:
        analysis = analysis if isinstance(analysis, dict) else {}
        semantic = semantic if isinstance(semantic, dict) else {}
        if analysis and analysis.get('executable') is False:
            return False
        return semantic.get('kind') == 'reflex' and bool(semantic.get('action'))

    def decide_task(self, text: str = '', *, task: str | None = None,
                    semantic: dict[str, Any] | None = None,
                    analysis: dict[str, Any] | None = None,
                    systemone: dict[str, Any] | None = None,
                    needs_vision: bool = False, needs_tools: bool = False) -> dict[str, Any]:
        """Choose at most one route/model; never call all models."""
        systemone = systemone if isinstance(systemone, dict) else None
        systemone_ok = bool(systemone and systemone.get('ok') and systemone.get('decision'))
        advisory = None
        if systemone is not None:
            advisory = {
                'provider': systemone.get('provider'), 'model': systemone.get('model'),
                'kind': systemone.get('kind'), 'decision': systemone.get('decision'),
                'route': systemone.get('route'), 'confidence': systemone.get('confidence'),
                'abstain': systemone.get('abstain', False),
            }
        base = {'advisory_systemone': advisory, 'single_model_call': False,
                'models_called': [], 'provider_kind': self.provider_kind,
                'operational_primary': self.provider_kind}
        if self._reflex_decision(semantic, analysis):
            return {**base, 'engine': 'reflex', 'route': 'R0', 'model': None,
                    'inference': False, 'reason': 'deterministic_reflex_priority',
                    'reflex_priority': True,
                    'systemone_overridden': bool(systemone_ok and systemone.get('kind') == 'quick_decision'
                                                 and systemone.get('decision') not in ('reflex_priority', 'do_not_act'))}
        if systemone_ok and systemone.get('kind') == 'quick_decision':
            decision = systemone.get('decision')
            if decision in ('review', 'clarify', 'do_not_act') or systemone.get('route') == 'review':
                return {**base, 'engine': 'systemone', 'route': 'REVIEW', 'model': None,
                        'inference': False, 'reason': 'systemone_' + str(decision),
                        'require_review': decision == 'review',
                        'clarify': decision == 'clarify', 'do_not_act': decision == 'do_not_act',
                        'reflex_priority': True}
        if needs_vision or VISION_RE.search(str(text or '')):
            model = self.models['R3']
            return {**base, 'engine': self.provider_kind, 'route': 'R3', 'model': model,
                    'inference': True, 'reason': 'vision_or_tools_required',
                    'single_model_call': True, 'models_called': [model], 'reflex_priority': True}
        if systemone_ok and systemone.get('kind') == 'quick_decision':
            decision = systemone.get('decision')
            if decision == 'delegate_fast':
                route = 'R1'
            elif decision == 'delegate_reasoning':
                route = 'R2'
            elif decision == 'reflex_priority':
                # Deterministic REFLEX did not match, so this is not an executable command.
                route = 'R1' if not (task or '').lower() in ('plan', 'reasoning', 'analysis') else 'R2'
            else:
                route = None
            if route:
                model = self.models[route]
                return {**base, 'engine': self.provider_kind, 'route': route, 'model': model,
                        'inference': True, 'reason': 'systemone_' + str(decision),
                        'single_model_call': True, 'models_called': [model], 'reflex_priority': True}
        task_key = str(task or '').strip().lower()
        route = TASK_ROUTES.get(task_key)
        reason = 'task_' + task_key if route else None
        if route is None:
            if COMPLEX_RE.search(text or ''):
                route, reason = 'R2', 'complex_reasoning_heuristic'
            elif FAST_TASK_RE.search(text or '') or needs_tools:
                route, reason = 'R1', 'bounded_task_heuristic' if not needs_tools else 'tools_required'
            else:
                route, reason = 'R1', 'default_fast_operational'
        model = self.models[route]
        return {**base, 'engine': self.provider_kind, 'route': route, 'model': model,
                'inference': True, 'reason': reason, 'single_model_call': True,
                'models_called': [model], 'reflex_priority': True}

    def decide_reasoning(self, text: str, *, task: str | None = None,
                         systemone: dict[str, Any] | None = None,
                         needs_vision: bool = False, needs_tools: bool = False) -> dict[str, Any]:
        """Route a Native Live ``axx_reason`` call; REFLEX is never executed here."""
        decision = self.decide_task(text, task=task, semantic=None, analysis=None,
                                    systemone=systemone, needs_vision=needs_vision,
                                    needs_tools=needs_tools)
        if decision['route'] == 'REVIEW':
            return decision
        if not decision.get('inference'):
            return {**decision, 'engine': self.provider_kind, 'route': 'R1',
                    'model': self.models['R1'], 'inference': True, 'reason': 'native_reason_fast',
                    'single_model_call': True, 'models_called': [self.models['R1']]}
        return decision


# One larger, bounded retry when the first LIVE answer ran out of output budget while thinking.
LIVE_LENGTH_RETRY_TOKENS = {'R1': 2048, 'R2': 4096, 'R3': 2048}


def manual_cloud_name(profile: dict[str, Any], route: str) -> str | None:
    provider = profile.get('provider') or {}
    if route not in ('R1', 'R2') or (provider.get('auto_model') is not False
                                     and provider.get('selection_mode') != 'manual'):
        return None
    return str(provider.get('connection') or '').strip() or None


def select_cloud_name(providers: list[dict[str, Any]], preferred: str | None,
                      access: dict[str, str], *, route: str, model: str,
                      pinned: str | None = None) -> str | None:
    """Only a private 401 may replace an automatic choice before any inference."""
    from backend.inference.intelligence_profile import (CLOUD_KNOWN_SUFFIXES, provider_can_serve,
                                                        provider_is_ready)
    if pinned:
        # A manual choice must never auto-switch, even if its credential was rejected.
        return pinned if access.get(pinned) != 'REJECTED' and any(
            p.get('name') == pinned and p.get('kind') == 'ollama_cloud' and p.get('enabled') is True
            and not p.get('native_only') and not p.get('candidate_only') for p in providers) else None
    if not preferred or access.get(preferred) != 'REJECTED':
        return preferred
    for entry in providers:
        name = entry.get('name')
        if (entry.get('kind') != 'ollama_cloud' or entry.get('native_only')
                or access.get(name) != 'VERIFIED' or not provider_is_ready(entry, budget_mode='authorized')
                or not provider_can_serve(entry, task='vision' if route == 'R3' else 'chat',
                                          needs_vision=route == 'R3')):
            continue
        declared = [entry.get('model'), *(entry.get('models') or []), *(entry.get('fallback_models') or [])]
        if model in declared or (model in CLOUD_KNOWN_SUFFIXES and route != 'R3'):
            return name
    return None


def make_adapter_reasoner(adapter: Any, policy: UnifiedIntelligencePolicy | None = None):
    """Bridge Native tool calls to the existing InferenceAdapter (Ollama Cloud).

    The adapter keeps its existing router, budget, cancellation and worker
    isolation.  Only the configured Ollama Cloud provider/model route selected
    by ``UnifiedIntelligencePolicy`` is invoked; no fan-out or silent fallback.
    """
    policy = policy or UnifiedIntelligencePolicy()

    def reason(text: str, decision: dict[str, Any], context: dict[str, Any] | None = None) -> dict[str, Any]:
        config = getattr(adapter, 'config', None)
        providers = [p for p in ((config or {}).get('providers') or []) if isinstance(p, dict)]
        ollama = [p for p in providers if p.get('kind') == 'ollama_cloud' and p.get('enabled') is True
                  and not p.get('candidate_only') and not p.get('native_only')]
        wanted_model = str(decision.get('model') or '').strip()

        def declared(p: dict) -> bool:
            if not wanted_model:
                return False
            models = [p.get('model'), *(p.get('fallback_models') or []), *(p.get('models') or [])]
            return any(str(m or '').strip() == wanted_model for m in models)

        # Preferir la conexión que declara el modelo elegido; si ninguna lo
        # declara (p. ej. MiMo Pro sobre el catálogo Ollama), preferir la que
        # tenga capacidades de herramientas/visión antes que la primera fila
        # genérica de proveedor.
        candidate = next((p for p in ollama if declared(p)), None)
        if context and context.get('messages'):
            # A task carries what is on the screen: only the exact connection the owner authorized may read it.
            candidate = next((p for p in providers if p.get('name') == decision.get('provider_name') and p.get('enabled') is True), None)
            if candidate is None:
                return {'ok': False, 'error': 'PROVIDER_NOT_AUTHORIZED', 'route': decision.get('route'), 'model': wanted_model}
        if candidate is None:
            candidate = next((p for p in ollama if {'tools', 'vision'} <= set(p.get('capabilities') or [])),
                             ollama[0] if ollama else None)
        if candidate is None and decision.get('provider_kind') == 'ollama_cloud':
            return {'ok': False, 'error': 'NO_OLLAMA_CLOUD_PROVIDER', 'engine': 'ollama_cloud',
                    'route': decision.get('route'), 'model': decision.get('model')}
        if adapter is None or not hasattr(adapter, 'route'):
            return {'ok': False, 'error': 'ADAPTER_UNAVAILABLE', 'engine': decision.get('engine', 'ollama_cloud')}
        route = decision.get('route')
        model = decision.get('model')
        if route not in ('R1', 'R2', 'R3') or not model:
            return {'ok': False, 'error': 'ROUTE_NOT_GENERATIVE', 'route': route, 'model': model}
        provider_name = select_cloud_name(
            ollama, candidate.get('name') if candidate else None, decision.get('ollama_access') or {},
            route=route, model=model, pinned=decision.get('provider_name'))
        if not provider_name and candidate:
            return {'ok': False, 'error': 'BLOCKED_PROVIDER_AUTH', 'route': route, 'model': model}
        if not provider_name:
            return {'ok': False, 'error': 'NO_OLLAMA_CLOUD_PROVIDER', 'route': route, 'model': model}
        context = context if isinstance(context, dict) else {}
        context_line = ''
        for key in ('live_session_id', 'conversation_id', 'intent_revision', 'engine', 'active_window'):
            value = context.get(key)
            if isinstance(value, (str, int, float)) and not isinstance(value, bool):
                context_line += f' {key}={str(value)[:120]}'
        messages = [
            {'role': 'system', 'content': (
                'Eres el razonador operativo de AXX en sesión de voz. Responde en español dominicano '
                'natural, directo y breve (1 a 3 frases salvo que te pidan detalle), sin exagerar ni '
                'repetir muletillas en cada turno. '
                'No ejecutes acciones directamente: describe el resultado o pide la acción tipada. '
                'No inventes datos ni resultados de herramientas.')},
            {'role': 'user', 'content': (str(text or '')[:4000] + (('\n[contexto]' + context_line) if context_line else ''))},
        ]
        envelope = {
            'provider_name': provider_name, 'model': model,
            'messages': messages, 'task': 'reasoning' if route == 'R2' else 'chat',
            'selection_mode': 'manual', 'conversation_id': str(context.get('conversation_id') or 'live-native')[:120],
            'generation': {'max_tokens': 512 if route == 'R2' else 384},
        }
        options: dict[str, Any] = {}
        if context.get('messages'):
            envelope.update(messages=context['messages'], sensitivity='approved_sensitive', deadline_ms=30000,
                            generation={'max_tokens': 700, 'temperature': 0})
            if context.get('quick'):
                envelope.update(deadline_ms=8000, generation={'max_tokens': 300, 'temperature': 0})
            options['cancel_event'] = context['cancel']
        budget_context = {'subsystem': 'live_native', 'project_id': 'axx-live', 'priority': 'human'}
        try:
            result = adapter.route(envelope, budget_context=dict(budget_context), **options)
            # A reasoning model (MiMo on R2) can spend the whole small LIVE budget on thinking and
            # return no text. Like Magic Pen, retry once with a larger bounded budget; the retry is a
            # separate routed call, so the router admits and counts it against the same budgets.
            error = result.get('error') if isinstance(result, dict) and not result.get('ok') else None
            if isinstance(error, dict) and (error.get('finish_reason') == 'length'
                                            or 'finish_reason=length' in str(error.get('message') or '')):
                first = envelope['generation']['max_tokens']
                envelope = {**envelope, 'generation': {**envelope['generation'],
                                                       'max_tokens': LIVE_LENGTH_RETRY_TOKENS[route]}}
                result = adapter.route(envelope, budget_context=dict(budget_context), **options)
                if isinstance(result, dict):
                    result = {**result, 'length_retry': {'from_max_tokens': first,
                                                         'to_max_tokens': envelope['generation']['max_tokens']}}
        except Exception as exc:
            return {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:160],
                    'engine': 'ollama_cloud', 'route': route, 'model': model}
        if not isinstance(result, dict) or not result.get('ok'):
            error = result.get('error') if isinstance(result, dict) else None
            message = error.get('code') if isinstance(error, dict) else 'ROUTE_FAILED'
            upstream_status = error.get('upstream_http_status') if isinstance(error, dict) else None
            if type(upstream_status) is not int:
                upstream_status = None
            # Keep provider authentication failures distinct from quality or
            # empty-response failures. A policy 403 remains a policy block.
            provider_auth_blocked = (message == 'UPSTREAM_AUTH'
                                     or upstream_status == 401
                                     or (upstream_status == 403 and message != 'UPSTREAM_POLICY'))
            if provider_auth_blocked:
                return {'ok': False, 'error': 'BLOCKED_PROVIDER_AUTH',
                        'engine': 'ollama_cloud', 'route': route, 'model': model,
                        **({'provider_status': upstream_status} if upstream_status is not None else {})}
            return {'ok': False, 'error': str(message or 'ROUTE_FAILED')[:80],
                    'engine': 'ollama_cloud', 'route': route, 'model': model,
                    'usage': result.get('usage') if isinstance(result, dict) else None}
        message = result.get('message') if isinstance(result.get('message'), dict) else {}
        text_out = message.get('content')
        if isinstance(text_out, list):
            text_out = ' '.join(str(part.get('text') if isinstance(part, dict) else part) for part in text_out)
        text_out = str(text_out or '').strip()
        if not text_out:
            return {'ok': False, 'error': 'EMPTY_REASONER_RESPONSE', 'engine': 'ollama_cloud',
                    'route': route, 'model': model}
        usage = result.get('usage') if isinstance(result.get('usage'), dict) else {}
        tokens_in = usage.get('input_tokens') if type(usage.get('input_tokens')) is int else 0
        tokens_out = usage.get('output_tokens') if type(usage.get('output_tokens')) is int else 0
        return {'ok': True, 'engine': 'ollama_cloud', 'route': route, 'model': model,
                'text': text_out[:6000], 'tokens_in': tokens_in, 'tokens_out': tokens_out,
                'usage': usage, 'provider_name': provider_name,
                'route_evidence': result.get('route') if isinstance(result.get('route'), dict) else None,
                **({'length_retry': result['length_retry']} if 'length_retry' in result else {})}

    return reason
