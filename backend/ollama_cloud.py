"""Ollama Cloud Center: versioned official balance/usage contract with shared sync.

Uses only the documented official endpoints (GET https://ollama.com/api/balance and
GET https://ollama.com/api/usage). Credentials stay inside the backend: they are
read from the existing DPAPI vault and never returned, logged or cached in output.

The same snapshot is shared by Chat, Notch, Spaces, Intelligence and Companion
widgets. Official data, AXX-recorded estimates and external/other-app usage are
kept strictly separate. A failed refresh keeps the last valid official snapshot
with its age and error instead of replacing unknown data with zero.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

from backend.inference.router import NoRedirect

CONTRACT_VERSION = 'ollama.info.v1'
DEFAULT_BASE = 'https://ollama.com'
CACHE_TTL_SECONDS = 60.0
MAX_BYTES = 1024 * 1024
RANGES = ('24h', '7d', '30d')
MAX_BUCKETS = 40
MAX_GROUPS = 12


def _num(value: Any, *, integer: bool = False) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(float(value)) or float(value) < 0:
        return None
    return int(value) if integer else round(float(value), 8)


def _str(value: Any, limit: int = 160) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > limit or any(ord(c) < 32 for c in text):
        return None
    return text


def _clean_metrics(raw: Any) -> dict[str, Any]:
    source = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {
        'request_count': _num(source.get('request_count'), integer=True),
        'usage_usd': _num(source.get('usage_usd')),
        'input_tokens': _num(source.get('input_tokens'), integer=True),
        'cached_input_tokens': _num(source.get('cached_input_tokens'), integer=True),
        'output_tokens': _num(source.get('output_tokens'), integer=True),
    }
    return out


def _clean_groups(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    groups = []
    for item in raw[:MAX_GROUPS]:
        if not isinstance(item, dict):
            continue
        model = _str(item.get('model'), 160)
        if not model:
            continue
        groups.append({'model': model, **_clean_metrics(item)})
    return groups


def normalize_balance(raw: Any) -> dict[str, Any]:
    """Normalize both current credit plans and legacy percentage plans."""
    source = raw if isinstance(raw, dict) else {}
    included = source.get('included') if isinstance(source.get('included'), dict) else {}
    purchased = source.get('purchased') if isinstance(source.get('purchased'), dict) else {}
    credits = None
    legacy = None
    if any(key in included for key in ('balance_usd', 'allowance_usd', 'period')):
        period = included.get('period') if isinstance(included.get('period'), dict) else {}
        credits = {
            'balance_usd': _num(included.get('balance_usd')),
            'allowance_usd': _num(included.get('allowance_usd')),
            'period_from': _str(period.get('from'), 64),
            'period_until': _str(period.get('until'), 64),
        }
    if any(key in included for key in ('session', 'weekly')):
        legacy = {}
        for name in ('session', 'weekly'):
            limit = included.get(name) if isinstance(included.get(name), dict) else None
            legacy[name] = ({
                'remaining_percent': _num(limit.get('remaining_percent')),
                'resets_at': _str(limit.get('resets_at'), 64),
            } if limit else None)
    modality = 'credits' if credits is not None else 'legacy_percent' if legacy is not None else 'unknown'
    return {
        'modality': modality,
        'included': credits,
        'legacy_limits': legacy,
        'purchased': {'balance_usd': _num(purchased.get('balance_usd'))},
        'has_monthly_credit_period': modality == 'credits',
    }


def normalize_usage(raw: Any, *, requested_range: str, group_by_model: bool = False) -> dict[str, Any]:
    source = raw if isinstance(raw, dict) else {}
    totals = source.get('totals') if isinstance(source.get('totals'), dict) else {}
    result: dict[str, Any] = {
        'range': requested_range, 'scope': _str(source.get('scope'), 20) or 'self',
        'granularity': _str(source.get('granularity'), 12),
        'from': _str(source.get('from'), 64), 'until': _str(source.get('until'), 64),
        'totals': _clean_metrics(totals),
        'buckets': [], 'partial': False,
    }
    if group_by_model:
        result['group_by'] = 'model'
        result['totals']['groups'] = _clean_groups(totals.get('groups'))
        remainder = _clean_metrics(totals.get('remainder')) if isinstance(totals.get('remainder'), dict) else None
        result['totals']['remainder'] = remainder if remainder and remainder.get('request_count') is not None else None
    buckets = []
    for bucket in (source.get('buckets') if isinstance(source.get('buckets'), list) else [])[:MAX_BUCKETS]:
        if not isinstance(bucket, dict):
            continue
        entry = {
            'from': _str(bucket.get('from'), 64), 'until': _str(bucket.get('until'), 64),
            'partial': bucket.get('partial') is True,
            **_clean_metrics(bucket),
        }
        if group_by_model:
            entry['groups'] = _clean_groups(bucket.get('groups'))
        buckets.append(entry)
    result['buckets'] = buckets
    result['partial'] = bool(buckets and buckets[-1].get('partial') is True)
    return result


class OllamaCloudCenter:
    """Shared, rate-limit-aware official Ollama Cloud reader."""

    def __init__(self, config_path: Any, adapter: Any = None, *, spend_budget: Any = None,
                 opener_factory: Callable[[], urllib.request.OpenerDirector] | None = None,
                 clock: Callable[[], float] = time.time,
                 cache_ttl: float = CACHE_TTL_SECONDS):
        self.config_path = Path(config_path) if config_path else None
        self.adapter = adapter
        self.spend_budget = spend_budget
        self._opener_factory = opener_factory or (lambda: urllib.request.build_opener(NoRedirect()))
        self._clock = clock
        self.cache_ttl = float(cache_ttl)
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self._cache: dict[str, dict[str, Any]] = {}
        self._inflight: set[str] = set()
        self._cooldown_until = 0.0
        self._last_retry_after = 0
        self._live_access: dict[str, tuple[float, str]] = {}
        self._live_checking = False
        self._live_closed = False
        self._last_error: dict[str, Any] | None = None

    def close(self) -> None:
        with self.lock:
            self._live_closed = True
            self.condition.notify_all()

    def bind(self, adapter: Any = None, spend_budget: Any = None) -> None:
        if adapter is not None:
            self.adapter = adapter
        if spend_budget is not None:
            self.spend_budget = spend_budget

    def _config(self) -> dict[str, Any]:
        config = getattr(self.adapter, 'config', None)
        if isinstance(config, dict):
            return config
        if self.config_path and self.config_path.is_file():
            try:
                return json.loads(self.config_path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                return {}
        return {}

    def _key_for(self, entry: dict[str, Any]) -> tuple[str | None, str]:
        reference = entry.get('api_key_env')
        if not isinstance(reference, str) or not reference:
            return None, 'NO_CREDENTIAL_REFERENCE'
        env_value = os.environ.get(reference)
        if isinstance(env_value, str) and env_value.strip():
            key = env_value.strip()
        else:
            if self.config_path is None:
                return None, 'NOT_CONFIGURED'
            try:
                from backend.inference.vault import CredentialVault
                key = CredentialVault(self.config_path).api_key(entry)
            except Exception:
                return None, 'CREDENTIAL_UNAVAILABLE'
        if not key or len(key) > 8192:
            return None, 'CREDENTIAL_UNAVAILABLE'
        return key, 'READY'

    @staticmethod
    def _base_url(entry: dict[str, Any]) -> str:
        value = str(entry.get('base_url') or DEFAULT_BASE).strip().rstrip('/')
        value = value.removesuffix('/v1')
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme != 'https' or parsed.hostname != 'ollama.com' or parsed.username or parsed.password:
            raise ValueError('Ollama Cloud requiere https://ollama.com')
        return DEFAULT_BASE

    def _request_json(self, url: str, api_key: str, *, timeout: float = 10.0) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        headers = {'Accept': 'application/json', 'Authorization': 'Bearer ' + api_key}
        request = urllib.request.Request(url, headers=headers, method='GET')
        try:
            with self._opener_factory().open(request, timeout=timeout) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return None, {'code': 'RESPONSE_TOO_LARGE', 'message': 'Respuesta oficial demasiado grande.'}
            data = json.loads(raw.decode('utf-8'))
            if not isinstance(data, dict):
                return None, {'code': 'INVALID_RESPONSE', 'message': 'Respuesta oficial inválida.'}
            return data, {}
        except urllib.error.HTTPError as exc:
            retry_after = 0
            try:
                retry_after = max(0, min(3600, int(exc.headers.get('Retry-After') or 0)))
            except (TypeError, ValueError):
                retry_after = 0
            if exc.code == 429:
                return None, {'code': 'RATE_LIMITED', 'http_status': 429,
                              'message': 'Ollama limitó temporalmente las consultas oficiales.',
                              'retry_after_seconds': retry_after or 60}
            if exc.code in (401, 403):
                return None, {'code': 'AUTH_FAILED', 'http_status': exc.code,
                              'message': 'Ollama rechazó la credencial o la cuenta no está habilitada.'}
            if exc.code == 400:
                return None, {'code': 'INVALID_QUERY', 'http_status': 400,
                              'message': 'Ollama rechazó los parámetros de consulta.'}
            if exc.code == 503:
                return None, {'code': 'TEMPORARILY_UNAVAILABLE', 'http_status': 503,
                              'message': 'El reporte oficial de Ollama no está disponible temporalmente.',
                              'retry_after_seconds': retry_after or 30}
            return None, {'code': 'HTTP_ERROR', 'http_status': exc.code,
                          'message': f'Ollama respondió HTTP {exc.code} en la consulta oficial.'}
        except (OSError, ValueError) as exc:
            return None, {'code': 'NETWORK_ERROR',
                          'message': 'No se pudo consultar la API oficial de Ollama (' + type(exc).__name__ + ').'}

    def _cached_get(self, key: str, url: str, api_key: str, *, refresh: bool = False) -> dict[str, Any]:
        now = self._clock()
        with self.condition:
            cached = self._cache.get(key)
            if cached and not refresh and now - float(cached['at']) <= self.cache_ttl:
                return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': False,
                        'age_seconds': round(now - cached['at'], 1), 'error': None}
            if now < self._cooldown_until:
                wait = max(1, int(math.ceil(self._cooldown_until - now)))
                error = {'code': 'RATE_LIMITED', 'http_status': 429,
                         'message': 'Esperando la ventana permitida de la API oficial de Ollama.',
                         'retry_after_seconds': wait}
                if cached:
                    return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': True,
                            'age_seconds': round(now - cached['at'], 1), 'error': error}
                return {'data': None, 'cached': False, 'stale': False, 'age_seconds': None, 'error': error}
            while key in self._inflight:
                self.condition.wait(timeout=12.0)
                cached = self._cache.get(key)
                if cached and self._clock() - float(cached['at']) <= self.cache_ttl:
                    return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': False,
                            'age_seconds': round(self._clock() - float(cached['at']), 1), 'error': None}
                if key not in self._inflight:
                    break
            if key not in self._inflight:
                cached = self._cache.get(key)
                # The first check above rejected an expired entry. Only a
                # concurrent refresh can make that entry current again.
                if cached and cached.get('at', 0) >= now:
                    return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': False,
                            'age_seconds': round(self._clock() - cached['at'], 1), 'error': None}
                self._inflight.add(key)
                owner = True
            else:
                owner = False
        if not owner:
            cached = self._cache.get(key)
            error = {'code': 'BUSY', 'message': 'Sincronización en curso.'}
            if cached:
                return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': True,
                        'age_seconds': round(self._clock() - cached['at'], 1), 'error': error}
            return {'data': None, 'cached': False, 'stale': False, 'age_seconds': None, 'error': error}
        try:
            data, error = self._request_json(url, api_key)
            with self.condition:
                if data is not None:
                    self._cache[key] = {'at': self._clock(), 'data': data}
                    self._last_error = None
                    return {'data': copy.deepcopy(data), 'cached': False, 'stale': False, 'age_seconds': 0.0,
                            'error': None}
                self._last_error = error
                if error.get('code') == 'RATE_LIMITED':
                    retry = int(error.get('retry_after_seconds') or 60)
                    self._cooldown_until = max(self._cooldown_until, self._clock() + retry)
                    self._last_retry_after = retry
                cached = self._cache.get(key)
                if cached:
                    return {'data': copy.deepcopy(cached['data']), 'cached': True, 'stale': True,
                            'age_seconds': round(self._clock() - cached['at'], 1), 'error': error}
                return {'data': None, 'cached': False, 'stale': False, 'age_seconds': None, 'error': error}
        finally:
            with self.condition:
                self._inflight.discard(key)
                self.condition.notify_all()

    @staticmethod
    def _live_identity(entry: dict[str, Any]) -> str | None:
        # Match only credentials already loaded by the inference adapter. Never
        # read Vault or perform network I/O on the audio/control thread.
        from backend.inference.intelligence_profile import provider_is_ready
        ref = entry.get('api_key_env')
        if (entry.get('kind') != 'ollama_cloud' or entry.get('native_only')
                or entry.get('protocol', 'openai') != 'openai'
                or str(entry.get('base_url') or '').rstrip('/') != DEFAULT_BASE + '/v1'
                or not isinstance(ref, str) or not (ref.startswith('AXX_API_') or ref == 'OLLAMA_API_KEY')
                or not provider_is_ready(entry, budget_mode='authorized')):
            return None
        key = os.environ.get(ref, '').strip()
        return hashlib.sha256(key.encode()).hexdigest() if key else None

    def live_auth_states(self, providers: list[dict[str, Any]]) -> dict[str, str]:
        """Read private auth evidence without delaying LIVE. Deduplicate aliases by secret."""
        identities = {entry['name']: identity for entry in providers
                      if isinstance(entry, dict) and isinstance(entry.get('name'), str)
                      and (identity := self._live_identity(entry))}
        distinct = tuple(dict.fromkeys(identities.values()))
        with self.condition:
            now = self._clock()
            if self._live_closed or now < self._cooldown_until:
                return {}
            self._live_access = {fp: row for fp, row in self._live_access.items() if row[0] > now}
            pending = [fp for fp in distinct if fp not in self._live_access]
            if (len(distinct) > 1 and pending and not self._live_checking
                    and all(row[1] != 'UNAVAILABLE' for fp, row in self._live_access.items() if fp in distinct)):
                self._live_checking = True
                try:
                    threading.Thread(target=self._check_live_access, args=(pending,),
                                     name='axx-live-ollama-auth', daemon=True).start()
                except RuntimeError:
                    self._live_checking = False
            return {name: self._live_access[fp][1] for name, fp in identities.items()
                    if fp in self._live_access}

    def _check_live_access(self, pending: list[str]) -> None:
        try:
            for fp in pending:
                with self.lock:
                    if self._live_closed or self._clock() < self._cooldown_until:
                        break
                # Re-check the current binding before each GET. Never carry
                # authorization across a disabled, removed or rotated entry.
                entry = next((p for p in self._config().get('providers', [])
                              if isinstance(p, dict) and self._live_identity(p) == fp), None)
                if not entry:
                    continue
                key = os.environ.get(entry['api_key_env'], '').strip()
                if hashlib.sha256(key.encode()).hexdigest() != fp:
                    continue
                state = 'UNAVAILABLE'
                try:
                    reply = self._cached_get('balance:' + fp[:16], DEFAULT_BASE + '/api/balance', key)
                    error = reply.get('error') or {}
                    if error.get('http_status') == 401:
                        state = 'REJECTED'
                    elif not error and not reply.get('stale') and reply.get('data') is not None:
                        state = 'VERIFIED'
                except (OSError, ValueError, RuntimeError):
                    pass
                with self.lock:
                    if self._live_closed:
                        break
                    self._live_access[fp] = (self._clock() + 300, state)
                if state == 'UNAVAILABLE':
                    break  # 403, throttling, quota, and transport errors do not authorize rotation.
        finally:
            with self.condition:
                self._live_checking = False
                self.condition.notify_all()

    def _local_recorded(self) -> dict[str, Any]:
        summary = None
        if self.spend_budget is not None and hasattr(self.spend_budget, 'summary'):
            try:
                raw = self.spend_budget.summary()
                if isinstance(raw, dict):
                    summary = {
                        'limit_usd': raw.get('limit_usd'), 'spent_usd': raw.get('spent_usd'),
                        'local_estimated_usd_calibrated': raw.get('local_estimated_usd_calibrated'),
                        'remaining_usd': raw.get('remaining_usd'), 'reserved_usd': raw.get('reserved_usd'),
                        'daily_usd': raw.get('daily_usd'), 'weekly_usd': raw.get('weekly_usd'),
                        'monthly_usd': raw.get('monthly_usd'), 'calls': raw.get('calls'),
                        'input_tokens_total': raw.get('input_tokens_total'),
                        'output_tokens_total': raw.get('output_tokens_total'),
                        'confidence': raw.get('confidence'), 'estimate': True,
                    }
            except Exception:
                summary = None
        router_usage = None
        gate = getattr(self.adapter, 'cost_gate', None) if self.adapter is not None else None
        if gate is not None and hasattr(gate, 'provider_usage'):
            try:
                router_usage = gate.provider_usage()
            except Exception:
                router_usage = None
        return {
            'source': 'axx_local_records',
            'estimate': True,
            'ledger': summary,
            'router_budget': router_usage,
            'note': 'Gasto estimado/registrado por AXX; no es una factura ni el saldo oficial de Ollama.',
        }

    def _budget(self, config: dict[str, Any], providers: list[dict[str, Any]]) -> dict[str, Any]:
        budget = config.get('inference_budgets') if isinstance(config.get('inference_budgets'), dict) else {}
        personal = config.get('ollama_personal_budget') if isinstance(config.get('ollama_personal_budget'), dict) else {}
        summary = None
        if self.spend_budget is not None and hasattr(self.spend_budget, 'summary'):
            try:
                summary = self.spend_budget.summary()
            except Exception:
                summary = None
        monthly = None
        for value in (personal.get('monthly_limit_usd'), budget.get('monthly_limit_usd'), budget.get('limit_usd')):
            value = _num(value)
            if value is not None:
                monthly = value
                break
        return {
            'monthly_limit_usd': monthly,
            'personal': {
                'monthly_limit_usd': _num(personal.get('monthly_limit_usd')),
                'max_cost_per_task_usd': _num(personal.get('max_cost_per_task_usd')),
                'per_mission_limit_usd': _num(personal.get('per_mission_limit_usd')),
                'per_act_limit_usd': _num(personal.get('per_act_limit_usd')),
                'concurrency_limit': _num(personal.get('concurrency_limit'), integer=True),
                'alerts_enabled': personal.get('alerts_enabled') is True if 'alerts_enabled' in personal else None,
                'economy_mode': personal.get('economy_mode') is True if 'economy_mode' in personal else None,
            },
            'axx_ledger_limit_usd': (summary or {}).get('limit_usd'),
            'axx_ledger_remaining_usd': (summary or {}).get('remaining_usd'),
            'modes': [{'provider': p.get('name'), 'budget_mode': p.get('budget_mode') or 'unknown'}
                      for p in providers],
            'controls': {
                'settings_endpoint': '/axx-api/ollama/settings',
                'magic_pen_budget_endpoint': '/axx-api/pen/budget',
                'intelligence_profile_endpoint': '/axx-api/intelligence/profile',
                'auto_purchase': False,
            },
        }

    def _models(self, config: dict[str, Any], providers: list[dict[str, Any]]) -> dict[str, Any]:
        entries = []
        for entry in providers:
            models = []
            primary = _str(entry.get('model'), 160)
            if primary:
                models.append(primary)
            for model in entry.get('fallback_models') or []:
                text = _str(model, 160)
                if text and text not in models:
                    models.append(text)
            entries.append({
                'provider': entry.get('name'), 'enabled': entry.get('enabled') is True,
                'candidate_only': entry.get('candidate_only') is True,
                'model': primary, 'models': models[:12],
                'declared_capabilities': [c for c in (entry.get('capabilities') or []) if isinstance(c, str)][:12],
                'declared_tasks': [t for t in (entry.get('tasks') or []) if isinstance(t, str)][:12],
                'has_key': bool(entry.get('api_key_env') and (
                    os.environ.get(str(entry.get('api_key_env'))) or (
                        self.config_path and self._key_for(entry)[1] == 'READY'))),
            })
        return {'providers': entries, 'connected_count': sum(1 for e in entries if e['enabled'] and e['has_key'])}

    def snapshot(self, *, refresh: bool = False, active_provider: str | None = None,
                 active_model: str | None = None) -> dict[str, Any]:
        config = self._config()
        providers = [p for p in (config.get('providers') or []) if isinstance(p, dict) and p.get('kind') == 'ollama_cloud']
        now = self._clock()
        base: dict[str, Any] = {
            'schema_version': CONTRACT_VERSION, 'provider_kind': 'ollama_cloud',
            'generated_at': round(now, 3), 'sync': {
                'interval_seconds': int(self.cache_ttl), 'updated_at': None, 'cached': False,
                'stale': False, 'age_seconds': None, 'error': None, 'retry_at': None,
                'rate_limit_cooldown_until': round(self._cooldown_until, 3) if self._cooldown_until else None,
            },
            'connection': {'configured': bool(providers), 'state': 'NOT_CONFIGURED',
                           'profiles': [p.get('name') for p in providers][:16],
                           'active_provider': active_provider, 'active_model': active_model,
                           'account_identity': {'verified': False, 'method': 'credential_deduplication',
                                                'note': 'Ollama no expone un ID de cuenta en las APIs oficiales; '
                                                        'los perfiles que comparten credencial se agrupan para no duplicar consumo.'}},
            'plan': {'name': None, 'source': 'unavailable'},
            'balance': None, 'usage': {}, 'model_usage': None,
            'axx_recorded': self._local_recorded(),
            'external': {'available': False, 'usage_usd': None,
                         'note': 'El consumo agregado de Ollama puede incluir otras aplicaciones; la API no lo atribuye por app.'},
            'models': self._models(config, providers),
            'budget': self._budget(config, providers),
            'provenance': {'official': 'https://docs.ollama.com/api/balance + /api/usage',
                           'axx_recorded': 'existing SpendBudget/cost gate ledger',
                           'secrets_exposed': False},
        }
        if not providers:
            return base
        errors: list[dict[str, Any]] = []
        groups: dict[str, dict[str, Any]] = {}
        for entry in providers:
            key, key_state = self._key_for(entry)
            if key is None:
                groups.setdefault('unavailable', {'key': None, 'state': key_state, 'profiles': [], 'entries': []})
                groups['unavailable']['profiles'].append(entry.get('name'))
                groups['unavailable']['entries'].append(entry)
                continue
            fingerprint = hashlib.sha256(key.encode('utf-8')).hexdigest()
            group = groups.setdefault(fingerprint, {'key': key, 'state': 'READY', 'profiles': [], 'entries': []})
            group['profiles'].append(entry.get('name'))
            group['entries'].append(entry)
        ready_groups = [group for group in groups.values() if group['state'] == 'READY']
        if not ready_groups:
            state = next(iter(groups.values()))['state']
            base['connection']['state'] = state
            base['sync']['error'] = {'code': state, 'message': 'No hay una credencial de Ollama Cloud disponible en el Vault.'}
            return base
        active_group = None
        if active_provider:
            active_group = next((group for group in ready_groups
                                 if any(e.get('name') == active_provider for e in group['entries'])), None)
        ordered = ([active_group] if active_group is not None else []) + [group for group in ready_groups if group is not active_group]
        chosen = None
        selection_errors: list[dict[str, Any]] = []
        for group in ordered:
            first_entry = group['entries'][0]
            fingerprint = hashlib.sha256(group['key'].encode()).hexdigest()[:16]
            try:
                endpoint_base = self._base_url(first_entry)
            except ValueError as exc:
                selection_errors.append({'code': 'INVALID_ENDPOINT', 'message': str(exc)})
                continue
            balance_result = self._cached_get('balance:' + fingerprint, endpoint_base + '/api/balance',
                                              group['key'], refresh=refresh)
            if balance_result.get('data') is not None:
                chosen = (group, endpoint_base, fingerprint, balance_result)
                break
            error = balance_result.get('error') or {}
            selection_errors.append(error)
            if error.get('code') == 'RATE_LIMITED':
                break  # shared account rate limit: do not hammer further profiles
        if chosen is None:
            first_error = selection_errors[0] if selection_errors else {'code': 'CREDENTIAL_UNAVAILABLE',
                'message': 'No hay una credencial de Ollama Cloud utilizable.'}
            base['connection']['state'] = ('AUTH_FAILED' if selection_errors and all(
                item.get('code') == 'AUTH_FAILED' for item in selection_errors) else 'UNAVAILABLE')
            base['sync']['error'] = first_error
            base['connection']['profiles'] = [e.get('name') for e in ready_groups[0]['entries']]
            if first_error.get('code') == 'RATE_LIMITED':
                retry = int(first_error.get('retry_after_seconds') or 60)
                base['sync']['retry_at'] = round(now + retry, 3)
            return base
        primary_group, endpoint_base, fingerprint, balance_result = chosen
        plan_label = None
        plan_source = 'unavailable'
        for candidate in primary_group['entries']:
            if isinstance(candidate.get('plan_name'), str) and candidate['plan_name'].strip():
                plan_label = candidate['plan_name'].strip()[:80]
                plan_source = 'user_configured'
                break
        base['plan'] = {'name': plan_label, 'source': plan_source}
        base['connection']['state'] = 'CONNECTED' if any(e.get('enabled') is True for e in primary_group['entries']) else 'DISABLED'
        base['connection']['profiles'] = [e.get('name') for e in primary_group['entries']]
        base['connection']['account_identity'] = {
            **base['connection']['account_identity'],
            'method': 'credential_deduplication_and_official_auth',
            'note': 'Solo se consulta la cuenta del perfil activo; los perfiles con la misma credencial se agrupan y no se suman cuentas distintas.',
        }
        results: dict[str, dict[str, Any]] = {'balance': balance_result}
        for window in RANGES:
            url = endpoint_base + '/api/usage?range=' + urllib.parse.quote(window)
            results['usage:' + window] = self._cached_get(
                'usage:' + window + ':' + fingerprint,
                url, primary_group['key'], refresh=refresh)
        grouped_result = self._cached_get(
            'usage:7d:model:' + fingerprint,
            endpoint_base + '/api/usage?range=7d&group_by=model', primary_group['key'], refresh=refresh)
        results['usage:7d:model'] = grouped_result
        times = []
        cached_flags = []
        stale_flags = []
        for name, result in results.items():
            if result.get('data') is not None:
                data_key = name
                if name == 'balance':
                    base['balance'] = normalize_balance(result['data'])
                elif name == 'usage:7d:model':
                    base['model_usage'] = normalize_usage(result['data'], requested_range='7d', group_by_model=True)
                elif name.startswith('usage:'):
                    window = name.split(':', 1)[1]
                    base['usage'][window] = normalize_usage(result['data'], requested_range=window)
                cached_flags.append(bool(result.get('cached')))
                stale_flags.append(bool(result.get('stale')))
                times.append(now - float(result.get('age_seconds') or 0))
            if result.get('error'):
                errors.append({'operation': name.split(':')[0] + (':' + name.split(':', 1)[1] if ':' in name else ''),
                               **result['error']})
        if errors:
            first = errors[0]
            base['sync']['error'] = {**first, 'operations': [e['operation'] for e in errors][:8]}
            if base['sync']['error'].get('code') == 'RATE_LIMITED':
                retry = base['sync']['error'].get('retry_after_seconds')
                base['sync']['retry_at'] = round(now + float(retry or 60), 3)
        base['sync']['cached'] = bool(cached_flags) and not all(not c for c in cached_flags)
        base['sync']['stale'] = any(stale_flags)
        base['sync']['age_seconds'] = round(max(0.0, now - max(times)), 1) if times else None
        base['sync']['updated_at'] = round(max(times), 3) if times else None
        if base['balance'] is not None:
            base['connection']['state'] = 'CONNECTED'
        return base


_CENTERS: dict[str, OllamaCloudCenter] = {}
_CENTERS_LOCK = threading.RLock()


def shared_center(config_path: Any, adapter: Any = None, *, spend_budget: Any = None) -> OllamaCloudCenter:
    """Return one process-wide center per config path so all surfaces share caches."""
    key = str(Path(config_path).resolve()) if config_path else 'default'
    with _CENTERS_LOCK:
        center = _CENTERS.get(key)
        if center is None:
            center = OllamaCloudCenter(config_path, adapter, spend_budget=spend_budget)
            _CENTERS[key] = center
        else:
            center.bind(adapter=adapter, spend_budget=spend_budget)
        return center
