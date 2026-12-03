"""AXX Magic Pen V5 — Dynamic Multi-Model Router & Adaptive Output Management.

Dynamically discovers the live Ollama Cloud catalog, routes by task role
(planning, component_worker, visual_audit, repair, explanation), separates
self-evaluation from independent visual evaluators, detects truncation, and
differentiates reasoning vs geometric output tokens when reported.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
import uuid
from typing import Any

# Role preferences (filtered against live discovered catalog; never assumes static availability).
ROLE_MODEL_PREFERENCES: dict[str, tuple[str, ...]] = {
    'research': ('gemma4:31b', 'beam', 'glm-5.4', 'mistral-large-4'),
    'planning': ('gemma4:31b', 'beam', 'kimi-k2.7-code', 'glm-5.4'),
    'geometric_reasoning': ('gemma4:31b', 'beam', 'kimi-k2.7-code', 'glm-5.4'),
    'structured_gen': ('gemma4:31b', 'beam'),
    'component_worker': ('gemma4:31b', 'beam'),
    'visual_audit': ('mistral-large-4', 'glm-5.4', 'kimi-k2.7-code', 'gemma4:31b'),
    'repair': ('gemma4:31b', 'beam'),
    'explanation': ('gemma4:31b', 'beam', 'mistral-large-4'),
}

VISION_CAPABLE_HINTS = ('gemma4', 'mistral-large-4', 'glm-5', 'kimi-k2', 'qwen3.5', 'vl', 'vision')


def discover_ollama_cloud_catalog(base_url: str, api_key: str, *, timeout: float = 12.0) -> list[str]:
    """Query live Ollama Cloud /v1/models endpoint; returns empty list on failure."""
    url = base_url.rstrip('/')
    if not url.endswith('/models'):
        url = url + ('/models' if url.endswith('/v1') else '/v1/models')
    req = urllib.request.Request(url, headers={'Authorization': f'Bearer {api_key}', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        rows = data.get('data') if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return []
        return sorted({str(r.get('id') or r.get('name')) for r in rows if isinstance(r, dict) and (r.get('id') or r.get('name'))})
    except Exception:
        return []


def detect_truncation(text: str, *, finish_reason: str | None = None) -> tuple[bool, str]:
    """Detect whether an LLM JSON response was truncated before completion."""
    if finish_reason in ('length', 'max_tokens'):
        return True, f'finish_reason={finish_reason}'
    s = (text or '').strip()
    if not s:
        return True, 'empty_response'
    # Strip markdown fences
    if s.startswith('```'):
        lines = s.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        s = '\n'.join(lines).strip()
    start = s.find('{')
    if start < 0:
        return True, 'no_json_object_start'
    depth = 0
    in_str = False
    esc = False
    for ch in s[start:]:
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return False, 'complete'
    return True, f'unclosed_json_depth={depth}'


def split_token_usage(usage: dict[str, Any] | None) -> dict[str, int]:
    """Differentiate reasoning tokens from geometric output tokens when reported by provider."""
    u = usage or {}
    prompt_t = int(u.get('prompt_tokens') or u.get('input_tokens') or 0)
    comp_t = int(u.get('completion_tokens') or u.get('output_tokens') or 0)
    details = u.get('completion_tokens_details') or {}
    reasoning_t = int(u.get('reasoning_tokens') or details.get('reasoning_tokens') or 0)
    geometric_t = max(0, comp_t - reasoning_t)
    return {
        'input_tokens': prompt_t,
        'output_tokens': comp_t,
        'reasoning_tokens': reasoning_t,
        'geometric_output_tokens': geometric_t,
    }


class MultiModelRouter:
    """Role-aware model selector backed by live catalog discovery and adaptive output controls."""

    def __init__(self, adapter, budget, base_provider: dict[str, Any], *,
                 live_catalog: list[str] | None = None) -> None:
        self.adapter = adapter
        self.budget = budget
        self.base_provider = dict(base_provider)
        if live_catalog is None:
            key = os.environ.get(self.base_provider.get('api_key_env', ''), '')
            live_catalog = discover_ollama_cloud_catalog(self.base_provider.get('base_url', ''), key) if key else []
        self.live_catalog = list(live_catalog)
        self.primary_model = self.base_provider.get('model', 'gemma4:31b')
        self.call_log: list[dict[str, Any]] = []

    def select_model(self, role: str, *, exclude: set[str] | None = None, require_vision: bool = False) -> str:
        excluded = set(exclude or ())
        prefs = list(ROLE_MODEL_PREFERENCES.get(role, (self.primary_model,)))
        if self.primary_model not in prefs:
            prefs.append(self.primary_model)
        if self.live_catalog:
            for m in prefs:
                if m in self.live_catalog and m not in excluded:
                    if not require_vision or any(h in m.lower() for h in VISION_CAPABLE_HINTS):
                        return m
            for m in self.live_catalog:
                if m not in excluded and (not require_vision or any(h in m.lower() for h in VISION_CAPABLE_HINTS)):
                    return m
        for m in prefs:
            if m not in excluded:
                return m
        return self.primary_model

    def select_independent_auditor(self, generator_model: str) -> tuple[str, bool]:
        """Prefer a different vision-capable model than the generator for independent visual audit."""
        chosen = self.select_model('visual_audit', exclude={generator_model}, require_vision=True)
        is_independent = chosen != generator_model
        return chosen, is_independent

    def call(self, role: str, system_txt: str, user_content: list[dict[str, Any]], *,
             model_override: str | None = None, max_tokens: int = 8192,
             task: str = 'chat', purpose: str | None = None,
             auto_continue_on_truncation: bool = True) -> dict[str, Any]:
        model = model_override or self.select_model(role, require_vision=(task == 'vision'))
        alias_name = self.base_provider['name'] if model == self.base_provider.get('model') else f"{self.base_provider['name']}::{model}"
        prov = {**self.base_provider, 'name': alias_name, 'model': model}
        # Dynamically register model alias on the ephemeral InferenceAdapter if not already present
        rtr = getattr(self.adapter, 'router', None)
        if rtr is not None and hasattr(rtr, 'providers'):
            if isinstance(rtr.providers, dict):
                rtr.providers.setdefault(alias_name, prov)
            elif isinstance(rtr.providers, list) and not any(p.get('name') == alias_name for p in rtr.providers):
                rtr.providers.append(prov)
        if rtr is not None and hasattr(rtr, 'config') and isinstance(rtr.config.get('providers'), list):
            if not any(p.get('name') == alias_name for p in rtr.config['providers']):
                rtr.config['providers'].append(prov)
        rid = f'v5-{role}-{uuid.uuid4().hex[:12]}'
        req = {
            'request_id': rid, 'conversation_id': rid, 'task': task,
            'selection_mode': 'manual', 'allow_paid': False, 'deadline_ms': 180000,
            'provider_name': alias_name, 'model': model,
            'generation': {'max_tokens': max_tokens},
            'messages': [
                {'role': 'system', 'content': system_txt},
                {'role': 'user', 'content': user_content},
            ],
        }
        t0 = time.monotonic()
        with self.budget.reserve_generation(prov, request_id=rid,
                                            input_tokens_upper=len(system_txt) + 6000,
                                            max_output_tokens=max_tokens) as quote:
            req['generation']['max_tokens'] = quote['max_tokens']
            quote['dispatched'] = True
            resp = self.adapter.route(req)
            usd = self.budget.record(prov, resp.get('usage'), purpose or f'v5-{role}', request_id=rid)
        dt = round(time.monotonic() - t0, 2)
        text = resp.get('message', {}).get('content', '') if resp.get('ok') else ''
        finish = resp.get('finish_reason')
        truncated, trunc_reason = detect_truncation(text, finish_reason=finish) if resp.get('ok') else (False, 'error')
        tokens = split_token_usage(resp.get('usage'))

        # Structured continuation if truncated (never silently accept partial JSON)
        continued = False
        if resp.get('ok') and truncated and auto_continue_on_truncation and task == 'chat' and len(text) > 120:
            rid2 = f'v5-{role}-cont-{uuid.uuid4().hex[:10]}'
            cont_req = {
                'request_id': rid2, 'conversation_id': rid, 'task': 'chat',
                'selection_mode': 'manual', 'allow_paid': False, 'deadline_ms': 180000,
                'provider_name': prov['name'], 'model': model,
                'generation': {'max_tokens': min(max_tokens, 6144)},
                'messages': [
                    {'role': 'system', 'content': system_txt},
                    {'role': 'user', 'content': user_content},
                    {'role': 'assistant', 'content': text},
                    {'role': 'user', 'content': [{'type': 'text', 'text': 'Tu JSON anterior quedó truncado. Continúa EXACTAMENTE donde se cortó hasta cerrar el objeto JSON completo sin repetir lo ya enviado.'}]},
                ],
            }
            with self.budget.reserve_generation(prov, request_id=rid2,
                                                input_tokens_upper=len(system_txt) + len(text) + 1000,
                                                max_output_tokens=6144) as q2:
                cont_req['generation']['max_tokens'] = q2['max_tokens']
                q2['dispatched'] = True
                r2 = self.adapter.route(cont_req)
                usd += self.budget.record(prov, r2.get('usage'), f'v5-{role}-continue', request_id=rid2)
            if r2.get('ok'):
                text = text + r2['message']['content']
                truncated, trunc_reason = detect_truncation(text, finish_reason=r2.get('finish_reason'))
                continued = True
                t2 = split_token_usage(r2.get('usage'))
                for k in tokens:
                    tokens[k] += t2[k]

        entry = {
            'role': role, 'model': model, 'ok': bool(resp.get('ok')),
            'seconds': dt, 'estimated_usd': round(usd, 5),
            'truncated': truncated, 'truncation_reason': trunc_reason,
            'continued': continued, 'tokens': tokens,
            'error': None if resp.get('ok') else str(resp.get('error'))[:200],
        }
        self.call_log.append(entry)
        return {**entry, 'text': text, 'raw': resp}
