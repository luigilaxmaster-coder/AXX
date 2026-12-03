"""AXX Magic Pen V6 — Per-Model Inference Adapters for Ollama Cloud.

Recovers reasoning models (GLM-5.4, Kimi K3.1/K2.7, DeepSeek V4, GPT-OSS 120B,
MiniMax M3, Mistral Large 4, Nemotron 3 Ultra, MiMo, Beam, Gemma 4) by selecting
the optimal wire protocol & thinking budget per architecture while preserving
full SpendBudget accounting, duplicate-call guards, and truncation detection.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from backend.spatial.multi_model_router import detect_truncation

# Per-model adapter profiles discovered empirically against live Ollama Cloud
MODEL_PROFILES: dict[str, dict[str, Any]] = {
    'kimi-k3.1-pro': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': True},
    'kimi-k2.7-code': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.2, 'max_tokens': 8192, 'vision': True},
    'glm-5.4': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': True},
    'gpt-oss:120b': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': False},
    'minimax-m3': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': False},
    'mistral-large-4': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': False, 'temperature': 0.2, 'max_tokens': 8192, 'vision': True},
    'nemotron-3-ultra': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': False},
    'mimo-v2.6-pro': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': True, 'temperature': 0.25, 'max_tokens': 8192, 'vision': False},
    'deepseek-v4-pro:0813': {'protocol': 'openai_v1', 'reasoning_effort': 'low', 'temperature': 0.2, 'max_tokens': 8192, 'vision': False},
    'deepseek-v4.1-flash': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': False, 'temperature': 0.2, 'max_tokens': 8192, 'vision': False},
    'beam': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': False, 'temperature': 0.25, 'max_tokens': 8192, 'vision': False},
    'gemma4:31b': {'protocol': 'ollama_native', 'think_json': False, 'think_plan': False, 'temperature': 0.2, 'max_tokens': 8192, 'vision': True},
}


def get_model_profile(model: str) -> dict[str, Any]:
    if model in MODEL_PROFILES:
        return dict(MODEL_PROFILES[model])
    low = model.lower()
    if 'deepseek-v4-pro' in low:
        return {'protocol': 'openai_v1', 'reasoning_effort': 'low', 'temperature': 0.2, 'max_tokens': 8192, 'vision': False}
    return {
        'protocol': 'ollama_native',
        'think_json': False,
        'think_plan': False,
        'temperature': 0.25,
        'max_tokens': 8192,
        'vision': any(k in low for k in ('gemma4', 'mistral-large-4', 'glm-5', 'kimi-k', 'vl', 'vision')),
    }


def call_ollama_cloud_adapted(
    *,
    base_provider: dict[str, Any],
    budget,
    model: str,
    system_txt: str,
    user_text: str,
    image_paths: list[Path] | None = None,
    role: str = 'component_worker',
    max_tokens: int | None = None,
    think: bool | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Call Ollama Cloud with the model's optimal protocol & thinking budget, recording SpendBudget."""
    prof = get_model_profile(model)
    key = os.environ.get(base_provider.get('api_key_env', ''), '')
    if not key:
        return {'ok': False, 'model': model, 'error': 'missing_api_key', 'seconds': 0.0, 'estimated_usd': 0.0, 'text': ''}

    max_out = max_tokens or prof['max_tokens']
    rid = f'v6-{role}-{uuid.uuid4().hex[:10]}'
    prov = {**base_provider, 'model': model}
    t0 = time.monotonic()

    img_b64_list = [base64.b64encode(p.read_bytes()).decode('ascii') for p in (image_paths or []) if p.exists()]
    use_native = prof['protocol'] == 'ollama_native'
    think_flag = prof['think_json'] if think is None else think

    with budget.reserve_generation(prov, request_id=rid,
                                   input_tokens_upper=len(system_txt) + len(user_text) + 4000,
                                   max_output_tokens=max_out) as quote:
        eff_max = quote['max_tokens']
        quote['dispatched'] = True
        try:
            if use_native:
                url = 'https://ollama.com/api/chat'
                user_msg: dict[str, Any] = {'role': 'user', 'content': user_text}
                if img_b64_list:
                    user_msg['images'] = img_b64_list
                payload: dict[str, Any] = {
                    'model': model,
                    'stream': False,
                    'think': bool(think_flag),
                    'messages': [
                        {'role': 'system', 'content': system_txt},
                        user_msg,
                    ],
                    'options': {
                        'num_predict': eff_max,
                        'temperature': prof.get('temperature', 0.25),
                    },
                }
                req = urllib.request.Request(
                    url, data=json.dumps(payload).encode('utf-8'),
                    headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
                    method='POST',
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode('utf-8', errors='replace'))
                msg = body.get('message') or {}
                text = msg.get('content') or ''
                thinking = msg.get('thinking') or ''
                in_tok = int(body.get('prompt_eval_count') or 0)
                out_tok = int(body.get('eval_count') or 0)
                usage = {'input_tokens': in_tok, 'output_tokens': out_tok, 'prompt_tokens': in_tok, 'completion_tokens': out_tok}
                finish = 'length' if body.get('done_reason') == 'length' else 'stop'
            else:
                url = 'https://ollama.com/v1/chat/completions'
                user_content: Any = user_text
                if img_b64_list:
                    user_content = [{'type': 'text', 'text': user_text}] + [
                        {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b}'}} for b in img_b64_list
                    ]
                payload = {
                    'model': model,
                    'max_tokens': eff_max,
                    'temperature': prof.get('temperature', 0.2),
                    'messages': [
                        {'role': 'system', 'content': system_txt},
                        {'role': 'user', 'content': user_content},
                    ],
                }
                if prof.get('reasoning_effort'):
                    payload['reasoning_effort'] = prof['reasoning_effort']
                req = urllib.request.Request(
                    url, data=json.dumps(payload).encode('utf-8'),
                    headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'},
                    method='POST',
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = json.loads(resp.read().decode('utf-8', errors='replace'))
                ch = (body.get('choices') or [{}])[0]
                msg = ch.get('message') or {}
                text = msg.get('content') or ''
                thinking = msg.get('reasoning') or ''
                usage = body.get('usage') or {}
                in_tok = int(usage.get('prompt_tokens') or 0)
                out_tok = int(usage.get('completion_tokens') or 0)
                finish = ch.get('finish_reason') or 'stop'

            usd = budget.record(prov, usage, f'v6-{role}', request_id=rid)
            dt = round(time.monotonic() - t0, 2)
            truncated, trunc_reason = detect_truncation(text, finish_reason=finish)
            return {
                'ok': bool(text.strip()),
                'model': model,
                'protocol': prof['protocol'],
                'role': role,
                'seconds': dt,
                'estimated_usd': round(usd, 5),
                'truncated': truncated,
                'truncation_reason': trunc_reason,
                'tokens': {
                    'input_tokens': in_tok,
                    'output_tokens': out_tok,
                    'thinking_chars': len(thinking),
                    'content_chars': len(text),
                },
                'text': text,
                'error': None if text.strip() else f'empty_content(finish={finish})',
            }
        except urllib.error.HTTPError as e:
            err = e.read().decode('utf-8', errors='replace')[:240]
            budget.record(prov, None, f'v6-{role}-err', request_id=rid)
            return {'ok': False, 'model': model, 'protocol': prof['protocol'], 'role': role,
                    'seconds': round(time.monotonic() - t0, 2), 'estimated_usd': 0.0,
                    'truncated': False, 'truncation_reason': 'http_error', 'tokens': {},
                    'text': '', 'error': f'HTTP {e.code}: {err}'}
        except Exception as e:
            budget.record(prov, None, f'v6-{role}-err', request_id=rid)
            return {'ok': False, 'model': model, 'protocol': prof['protocol'], 'role': role,
                    'seconds': round(time.monotonic() - t0, 2), 'estimated_usd': 0.0,
                    'truncated': False, 'truncation_reason': 'exception', 'tokens': {},
                    'text': '', 'error': str(e)[:240]}
