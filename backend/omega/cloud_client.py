"""Ollama Cloud client for PROJECT OMEGA reading authorized Vault credentials without exposing secrets."""
from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from PIL import Image

from backend.inference.provider_settings import load_credentials
from backend.spend_budget import estimate_usd, prices_for


class OmegaCloudClient:
    """Cloud-First Ollama API client with 401 circuit breaker, max-2 concurrency, SSE TTFT, and SpendBudget."""

    def __init__(self, telemetry, *, budget_usd: float = 2.0, max_concurrent: int = 2):
        self.telemetry = telemetry
        self.budget_usd = max(0.10, float(budget_usd))
        self.spent_usd = 0.0
        self.semaphore = threading.BoundedSemaphore(max(1, min(max_concurrent, 2)))
        self._lock = threading.Lock()
        self._key: str = ''
        self.provider_name: str = 'ollama_cloud'
        self.base_url: str = 'https://ollama.com/v1'
        self.catalog: list[str] = []
        self.available: bool = False
        self.auth_error: str | None = None
        self.blocked_keys: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []
        self._prices = prices_for({'kind': 'ollama_cloud', 'base_url': self.base_url})

    def initialize(self) -> dict[str, Any]:
        """Discover models and probe distinct Vault Ollama Cloud keys once (circuit-breaking any 401)."""
        if os.name != 'nt':
            self.auth_error = 'Vault credential discovery requires Windows'
            return {'available': False, 'reason': self.auth_error}
        cfg_path = Path(os.environ.get('LOCALAPPDATA', '')) / 'Axx' / 'providers.json'
        if not cfg_path.is_file():
            self.auth_error = 'providers.json not found in LOCALAPPDATA/Axx'
            return {'available': False, 'reason': self.auth_error}

        load_credentials(cfg_path)
        data = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
        cloud_entries = [
            p for p in data.get('providers', [])
            if isinstance(p, dict) and p.get('enabled') and p.get('kind') == 'ollama_cloud'
        ]

        # 1. Discover catalog once
        try:
            req = urllib.request.Request(self.base_url + '/models', headers={'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=12) as resp:
                rows = (json.loads(resp.read().decode('utf-8', errors='replace'))).get('data') or []
            self.catalog = sorted({str(r.get('id') or r.get('name')) for r in rows if isinstance(r, dict) and (r.get('id') or r.get('name'))})
        except Exception as exc:
            self.auth_error = f'catalog_discovery_failed:{type(exc).__name__}'

        # 2. Single minimal probe per distinct stored credential (never repeat 401!)
        tested_keys: set[str] = set()
        for entry in cloud_entries:
            ref = entry.get('api_key_env', '')
            key = os.environ.get(ref, '').strip() if ref else ''
            if not key or key in tested_keys:
                continue
            tested_keys.add(key)
            ok, detail, lat_ms = self._probe_key_once(key, model='mimo-v2.6-flash')
            if ok:
                self._key = key
                self.provider_name = str(entry.get('name') or 'ollama_cloud')
                self.base_url = str(entry.get('base_url') or 'https://ollama.com/v1').rstrip('/')
                self.available = True
                self.auth_error = None
                self.telemetry.log_provider_usage(
                    act_id='AXX', provider='ollama_cloud', model='mimo-v2.6-flash',
                    status='auth_verified', latency_ms=lat_ms,
                    details={'profile_name': self.provider_name, 'catalog_count': len(self.catalog), 'blocked_prior_keys': len(self.blocked_keys)},
                )
                return {
                    'available': True,
                    'profile_name': self.provider_name,
                    'catalog_count': len(self.catalog),
                    'catalog': self.catalog,
                    'blocked_keys': self.blocked_keys,
                    'probe_ms': lat_ms,
                }
            self.blocked_keys.append({'profile_name': entry.get('name'), 'ref': ref, 'error': detail})
            self.telemetry.log_provider_usage(
                act_id='AXX', provider='ollama_cloud', model='mimo-v2.6-flash',
                status='auth_blocked_401', latency_ms=lat_ms,
                details={'profile_name': entry.get('name'), 'error': detail},
            )

        self.available = False
        self.auth_error = self.auth_error or 'all_ollama_cloud_credentials_rejected_or_missing'
        return {'available': False, 'reason': self.auth_error, 'blocked_keys': self.blocked_keys, 'catalog_count': len(self.catalog)}

    def _probe_key_once(self, key: str, *, model: str = 'mimo-v2.6-flash') -> tuple[bool, str, float]:
        t0 = time.perf_counter()
        payload = json.dumps({'model': model, 'messages': [{'role': 'user', 'content': 'OK'}], 'max_tokens': 32, 'stream': False}).encode('utf-8')
        req = urllib.request.Request(
            self.base_url.rstrip('/') + '/chat/completions',
            data=payload,
            headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status == 200, 'HTTP 200', round((time.perf_counter() - t0) * 1000.0, 2)
        except urllib.error.HTTPError as exc:
            return False, f'HTTP {exc.code}', round((time.perf_counter() - t0) * 1000.0, 2)
        except Exception as exc:
            return False, type(exc).__name__, round((time.perf_counter() - t0) * 1000.0, 2)

    def _resolve_model(self, preferred: str) -> str:
        if not self.catalog or preferred in self.catalog:
            return preferred
        if preferred.split(':', 1)[0] in self.catalog:
            return preferred.split(':', 1)[0]
        match = next((m for m in self.catalog if m.startswith(preferred)), None)
        return match or ('mimo-v2.6-flash' if 'mimo-v2.6-flash' in self.catalog else self.catalog[0])

    def chat(
        self,
        *,
        act_id: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 768,
        temperature: float = 0.1,
        stream: bool = True,
        tools: list[dict[str, Any]] | None = None,
        fallback_model: str | None = None,
        timeout: float = 45.0,
    ) -> dict[str, Any]:
        if not self.available:
            return {'ok': False, 'error': self.auth_error or 'cloud_unavailable', 'model': model}
        with self._lock:
            if self.spent_usd >= self.budget_usd:
                return {'ok': False, 'error': 'budget_exceeded', 'model': model}

        chosen = self._resolve_model(model)
        result = self._dispatch_chat(
            act_id=act_id, model=chosen, messages=messages, max_tokens=max_tokens,
            temperature=temperature, stream=stream and not tools, tools=tools, timeout=timeout,
            fallback_used=False,
        )
        if not result.get('ok') and fallback_model and not self.auth_error:
            fb = self._resolve_model(fallback_model)
            if fb != chosen:
                result = self._dispatch_chat(
                    act_id=act_id, model=fb, messages=messages, max_tokens=max_tokens,
                    temperature=temperature, stream=stream and not tools, tools=tools, timeout=timeout,
                    fallback_used=True,
                )
        return result

    def _dispatch_chat(
        self,
        *,
        act_id: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int,
        temperature: float,
        stream: bool,
        tools: list[dict[str, Any]] | None,
        timeout: float,
        fallback_used: bool,
    ) -> dict[str, Any]:
        body_obj: dict[str, Any] = {
            'model': model,
            'messages': messages,
            'max_tokens': int(max_tokens),
            'temperature': float(temperature),
            'stream': bool(stream),
        }
        if tools:
            body_obj['tools'] = tools
        if stream:
            body_obj['stream_options'] = {'include_usage': True}

        req = urllib.request.Request(
            self.base_url.rstrip('/') + '/chat/completions',
            data=json.dumps(body_obj).encode('utf-8'),
            headers={'Authorization': 'Bearer ' + self._key, 'Content-Type': 'application/json'},
            method='POST',
        )
        ttft_ms: float | None = None
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: list[Any] = []
        usage: dict[str, Any] = {}
        with self.semaphore:
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if stream:
                        for raw in resp:
                            line = raw.decode('utf-8', errors='replace').strip()
                            if not line.startswith('data: ') or line == 'data: [DONE]':
                                continue
                            obj = json.loads(line[6:])
                            if obj.get('usage'):
                                usage = obj['usage']
                            choices = obj.get('choices') or []
                            if not choices:
                                continue
                            delta = choices[0].get('delta') or {}
                            txt = delta.get('content') or ''
                            rsn = delta.get('reasoning') or ''
                            if (txt or rsn) and ttft_ms is None:
                                ttft_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                            if txt:
                                content_parts.append(txt)
                            if rsn:
                                reasoning_parts.append(rsn)
                    else:
                        data = json.loads(resp.read().decode('utf-8', errors='replace'))
                        ttft_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                        usage = data.get('usage') or {}
                        msg = (data.get('choices') or [{}])[0].get('message') or {}
                        if msg.get('content'):
                            content_parts.append(msg['content'])
                        if msg.get('reasoning'):
                            reasoning_parts.append(msg['reasoning'])
                        if msg.get('tool_calls'):
                            tool_calls = list(msg['tool_calls'])
            except urllib.error.HTTPError as exc:
                total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if exc.code == 401:
                    self.available = False
                    self.auth_error = 'HTTP 401 circuit breaker triggered'
                self.telemetry.log_provider_usage(
                    act_id=act_id, provider='ollama_cloud', model=model, status=f'http_{exc.code}', latency_ms=total_ms,
                )
                return {'ok': False, 'error': f'HTTP {exc.code}', 'model': model, 'total_ms': total_ms}
            except Exception as exc:
                total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self.telemetry.log_provider_usage(
                    act_id=act_id, provider='ollama_cloud', model=model, status=f'error:{type(exc).__name__}', latency_ms=total_ms,
                )
                return {'ok': False, 'error': type(exc).__name__, 'model': model, 'total_ms': total_ms}

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        content = ''.join(content_parts).strip()
        in_tok = int(usage.get('prompt_tokens') or 0)
        out_tok = int(usage.get('completion_tokens') or 0)
        cached_tok = int((usage.get('prompt_tokens_details') or {}).get('cached_tokens') or 0)
        usd = estimate_usd({'input_tokens': max(0, in_tok - cached_tok), 'cache_read_input_tokens': cached_tok, 'output_tokens': out_tok}, self._prices)
        with self._lock:
            self.spent_usd = round(self.spent_usd + usd, 6)
        ok = bool(content or tool_calls)
        rec = {
            'ok': ok,
            'act_id': act_id,
            'provider': 'ollama_cloud',
            'model': model,
            'ttft_ms': ttft_ms or total_ms,
            'total_ms': total_ms,
            'input_tokens': in_tok,
            'output_tokens': out_tok,
            'cached_tokens': cached_tok,
            'estimated_usd': round(usd, 6),
            'fallback_used': fallback_used,
            'content': content,
            'tool_calls': tool_calls,
            'status': 'ok' if ok else 'empty_content',
        }
        with self._lock:
            self.calls.append({k: v for k, v in rec.items() if k not in ('content', 'tool_calls')})
        self.telemetry.log_provider_usage(
            act_id=act_id,
            provider='ollama_cloud',
            model=model,
            status=rec['status'],
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=total_ms,
            details={'ttft_ms': rec['ttft_ms'], 'cached_tokens': cached_tok, 'estimated_usd': rec['estimated_usd'], 'fallback_used': fallback_used},
        )
        return rec

    def vision(self, *, act_id: str, model: str, prompt: str, image_path: Path, max_tokens: int = 384) -> dict[str, Any]:
        img = Image.open(image_path).convert('RGB')
        if img.width > 1024:
            nh = max(1, int(round(img.height * (1024.0 / img.width))))
            img = img.resize((1024, nh), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='PNG', optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode('ascii')
        return self.chat(
            act_id=act_id,
            model=model,
            messages=[{'role': 'user', 'content': [
                {'type': 'text', 'text': prompt},
                {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b64}'}},
            ]}],
            max_tokens=max_tokens,
            temperature=0.0,
            stream=False,
            fallback_model='glm-5.4',
        )
