"""Unified intelligence profile over AXX's existing providers and router.

One persisted decision (provider, performance preference, budget, allowed
alternatives) drives chat, the twelve Syndicate Acts and the other modules.
It never creates a second transport, never stores credentials, never enables
paid billing and never touches the AX Connect reserve.
"""
from __future__ import annotations

import json
import ipaddress
import os
import re
import sqlite3
import threading
import time
import urllib.parse
from typing import Any, Iterable

from backend.agents.syndicate_catalog import (
    AVOID_UNIVERSAL_MODELS,
    CLOUD_PREFERRED_MODELS,
    LOCAL_PREFERRED_MODELS,
    PACKS,
)

PREFERENCES = ('auto', 'fast', 'balanced', 'max', 'economy', 'manual')
PREFERENCE_LABELS = {
    'auto': 'Automático',
    'economy': 'Económico',
    'fast': 'Rápido',
    'balanced': 'Equilibrado',
    'max': 'Máxima inteligencia',
    'manual': 'Manual (avanzado)',
}
BUDGET_MODES = ('free_only', 'authorized')
# Owner preference (VERTEX): DeepSeek Flash for quick work, MiMo Pro for complex reasoning. Every id below was
# present in the account's Ollama Cloud /api/tags catalog on 2026-12-20 (build/vertex/catalog-check.json).
FAST_MODEL_ORDER = (
    'deepseek-v4.1-flash', 'mimo-v2.6-flash', 'glm-5.3-flash',
    'minimax-m3.1-flash', *LOCAL_PREFERRED_MODELS,
)
MAX_MODEL_ORDER = (
    'mimo-v2.6-pro', 'kimi-k3.1-pro', 'deepseek-v4-pro:0813', 'glm-5.4',
    'kimi-k2.7-code', 'deepseek-v4.1-flash', 'glm-5.3-flash',
    'minimax-m3.1-flash', 'mimo-v2.6-flash', *LOCAL_PREFERRED_MODELS,
)
BALANCED_MODEL_ORDER = (*CLOUD_PREFERRED_MODELS, *LOCAL_PREFERRED_MODELS)
# Lowest cost first: local/free routes, then the light cloud tiers. Never a paid pro tier ahead of them.
ECONOMY_MODEL_ORDER = (*LOCAL_PREFERRED_MODELS, 'deepseek-v4.1-flash', 'mimo-v2.6-flash', 'glm-5.3-flash', 'minimax-m3.1-flash')
COMPLEX_TASKS = frozenset({'plan', 'code', 'repair', 'reasoning', 'analysis', 'vision', 'parameters', 'architecture'})
MODEL_ORDERS = {'fast': FAST_MODEL_ORDER, 'max': MAX_MODEL_ORDER, 'economy': ECONOMY_MODEL_ORDER}


def effective_preference(preference: str | None, task: str = 'chat') -> str:
    """'auto' picks per task: deep work escalates, everything else stays fast. Other modes are literal."""
    preference = preference or 'balanced'
    if preference == 'auto':
        return 'max' if task in COMPLEX_TASKS else 'fast'
    return preference
DEFAULT_PROFILE = {
    'version': 1,
    'preference': 'auto',  # new profiles only; a saved preference is never rewritten
    'primary_provider': '',
    'primary_model': '',
    'allowed_providers': [],
    'budget_mode': 'authorized',
    'onboarding_completed': False,
}


def _norm_model(model: str) -> str:
    """Compare model ids without provider variant separators or tags."""
    return re.sub(r'[.:]', '-', str(model or '').strip().lower().removesuffix('-cloud'))


def provider_ref(name: str) -> str:
    """AgentProfile id shape for a provider name (keeps the existing contract)."""
    return re.sub(r'[^A-Za-z0-9_.:-]+', '-', (name or '').strip()).strip('-')[:160]


def resolve_provider_name(config: dict | None, ref: str | None) -> str:
    """Map a stored provider ref back to the real configured provider name.

    Older Syndicate profiles stored the sanitized id (``axx-11``) while the
    connection was named ``axx 11``; resolving both forms here removes the
    mismatch that produced NO_PROVIDER_AVAILABLE without a single upstream call.
    """
    if not isinstance(ref, str) or not ref.strip():
        return ''
    ref = ref.strip()
    providers = [p for p in (config or {}).get('providers', []) if isinstance(p, dict)]
    for p in providers:
        if p.get('name') == ref:
            return p['name']
    matches = [p['name'] for p in providers if provider_ref(p.get('name', '')) == ref]
    return matches[0] if len(matches) == 1 else ''


def provider_is_ready(provider: dict, *, budget_mode: str = 'free_only') -> bool:
    if not isinstance(provider, dict) or provider.get('enabled') is not True or provider.get('candidate_only') is True:
        return False
    if not provider.get('model'):
        return False
    kind = provider.get('kind')
    local = kind == 'ollama' or str(provider.get('base_url', '')).startswith(('http://127.0.0.1', 'http://localhost'))
    key_env = provider.get('api_key_env')
    optional_auth = provider.get('auth_optional') is True or local
    if not optional_auth and (not key_env or not os.environ.get(key_env, '').strip()):
        return False
    if budget_mode == 'free_only' and not (provider.get('free_confirmed') is True or local):
        return False
    if provider.get('billing_allowed') is not True and provider.get('free_confirmed') is not True and not local:
        return False
    return True


CLOUD_KNOWN_SUFFIXES = (
    'deepseek-v4.1-flash:1214', 'deepseek-v4.1-flash', 'mimo-v2.6-pro', 'mimo-v2.6-flash',
    'glm-5.4', 'glm-5.3-flash', 'kimi-k3.1-pro', 'kimi-k2.7-code', 'minimax-m3.1-flash',
)


def _provider_models(provider: dict, preference: str) -> list[str]:
    order = MODEL_ORDERS.get(preference, BALANCED_MODEL_ORDER)
    configured = str(provider.get('model') or '').strip()
    declared = []
    for key in ('fallback_models', 'models', 'supported_models'):
        values = provider.get(key)
        if isinstance(values, list):
            declared.extend(v for v in values if isinstance(v, str) and v.strip())
    if provider.get('kind') == 'ollama_cloud':
        from .ollama_capabilities import available_models, canonical_model
        catalog = available_models(provider)
        if catalog is not None:
            # Availability is upstream evidence; historical preference tables
            # rank that evidence but never manufacture available model ids.
            declared = [name for name, caps in catalog.items() if 'completion' in caps]
            configured = canonical_model(provider, configured)
            if configured not in declared:
                configured = ''
    ranked = []
    universe = [configured, *declared]
    for wanted in order:
        # Exact id first, then tagged variants of it (e.g. 'deepseek-v4.1-flash' before ':1214').
        exact = [a for a in universe if a and _norm_model(a) == _norm_model(wanted)]
        tagged = [a for a in universe if a and _norm_model(a).startswith(_norm_model(wanted))]
        for available in exact + tagged:
            if available not in ranked:
                ranked.append(available)
    for value in universe:
        if value and value not in ranked:
            ranked.append(value)
    return ranked or ([configured] if configured else [])


def provider_can_serve(provider: dict, *, task: str = 'chat', needs_tools: bool = False,
                       needs_vision: bool = False, sensitive: bool = False) -> bool:
    caps = provider.get('capabilities') or []
    if needs_tools and 'tools' not in caps:
        return False
    if needs_vision and 'vision' not in caps:
        return False
    from .router import supports_task
    if not supports_task(provider, task):
        return False
    if sensitive and provider.get('allow_sensitive') is not True:
        return False
    return True


def cloud_provider(provider: dict) -> bool:
    """Known cloud transports only; a local daemon or anonymous proxy is not one."""
    kind = provider.get('kind')
    if kind not in {'ollama_cloud', 'openai', 'anthropic', 'gemini', 'openrouter', 'groq', 'deepseek', 'mistral'}:
        return False
    raw = provider.get('base_url')
    if not raw:
        return kind == 'ollama_cloud'  # semantic config fixtures; real router requires the URL
    try:
        parsed = urllib.parse.urlsplit(raw)
        host = parsed.hostname or ''
        if parsed.scheme != 'https' or parsed.username or parsed.password or host.casefold() == 'localhost' or host.endswith('.local'):
            return False
        try:
            address = ipaddress.ip_address(host)
            return address.is_global
        except ValueError:
            return bool(host and '.' in host)
    except (ValueError, TypeError):
        return False


class UnifiedIntelligenceProfile:
    def __init__(self, db_path: str):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False, cached_statements=0)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute('''
                CREATE TABLE IF NOT EXISTS axx_intelligence_profile (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    data_json TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
            ''')

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    def _load(self) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute('SELECT data_json FROM axx_intelligence_profile WHERE id=1').fetchone()
        if not row:
            return dict(DEFAULT_PROFILE)
        try:
            data = json.loads(row['data_json'])
        except (TypeError, ValueError):
            return dict(DEFAULT_PROFILE)
        profile = dict(DEFAULT_PROFILE)
        if isinstance(data, dict):
            profile.update({k: data[k] for k in DEFAULT_PROFILE if k in data})
        return profile

    def _write(self, profile: dict[str, Any]) -> None:
        with self._lock, self._db:
            self._db.execute(
                '''INSERT INTO axx_intelligence_profile(id, data_json, updated_at)
                   VALUES(1, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at''',
                (json.dumps(profile, ensure_ascii=False), time.time()))

    def _ordered_providers(self, config: dict, profile: dict, *, budget_mode: str | None = None) -> list[dict]:
        providers = [p for p in (config or {}).get('providers', []) if isinstance(p, dict)]
        mode = budget_mode or profile.get('budget_mode') or 'free_only'
        allowed = set(profile.get('allowed_providers') or [])
        ready = [p for p in providers if provider_is_ready(p, budget_mode=mode) and (not allowed or p.get('name') in allowed)]
        if not ready and allowed:
            # The explicit allowlist may reference a removed provider: fall
            # back to every enabled provider already authorized in providers.json.
            ready = [p for p in providers if provider_is_ready(p, budget_mode=mode)]
        preference = effective_preference(profile.get('preference'))
        primary = resolve_provider_name(config, profile.get('primary_provider')) if profile.get('primary_provider') else ''

        order = MODEL_ORDERS.get(preference, BALANCED_MODEL_ORDER)

        def model_rank(p: dict) -> int:
            models = _provider_models(p, preference)
            for position, wanted in enumerate(order):
                wanted_norm = _norm_model(wanted)
                for candidate in models:
                    candidate_norm = _norm_model(candidate)
                    if candidate_norm == wanted_norm or candidate_norm.startswith(wanted_norm):
                        return position
            return len(order)

        def cap_score(p: dict) -> int:
            caps = set(p.get('capabilities') or [])
            tasks = p.get('tasks') or []
            return len(caps & {'text', 'vision', 'tools'}) + (1 if len(tasks) > 1 else 0)

        def rank(item: tuple[int, dict]):
            idx, p = item
            kind = p.get('kind')
            if p.get('name') == primary:
                return (0, idx)
            best = model_rank(p)
            caps = -cap_score(p)
            if preference == 'fast':
                cloud_rank = 0 if kind in ('ollama', 'compat') else 1
                return (1, cloud_rank, caps, best, idx)
            if preference == 'max':
                return (1, 0 if kind == 'ollama_cloud' else 1, caps, best, idx)
            if preference == 'economy':
                return (1, 0 if kind in ('ollama', 'compat') or p.get('free_confirmed') else 1, best, caps, idx)
            if preference == 'balanced':
                return (1, 0 if kind == 'ollama_cloud' else 1 if kind in ('ollama', 'compat') else 2, caps, best, idx)
            return (1, idx)

        ordered = [item for _, item in sorted(enumerate(ready), key=rank)]
        return ordered

    def _resolve_primary(self, config: dict, profile: dict) -> tuple[dict | None, str, str]:
        ordered = self._ordered_providers(config, profile)
        if not ordered:
            return None, 'NO_AUTHORIZED_PROVIDER', ''
        named = resolve_provider_name(config, profile.get('primary_provider')) if profile.get('primary_provider') else ''
        chosen = next((p for p in ordered if p.get('name') == named), None)
        issue = ''
        if profile.get('primary_provider') and not named:
            issue = 'PRIMARY_PROVIDER_NOT_FOUND'
        elif named and chosen is None:
            issue = 'PRIMARY_PROVIDER_NOT_READY'
        chosen = chosen or ordered[0]
        model = (profile.get('primary_model') or '').strip() if chosen.get('name') == named else ''
        if not model:
            # No explicit owner choice: the effective model follows the active mode among the models this
            # connection declares, instead of always leading with whatever id the connection was saved with.
            ranked = _provider_models(chosen, effective_preference(profile.get('preference')))
            model = ranked[0] if ranked else str(chosen.get('model') or '')
        return chosen, issue, model

    def public(self, config: dict | None = None) -> dict[str, Any]:
        profile = self._load()
        config = config or {}
        chosen, issue, model = self._resolve_primary(config, profile) if config else (None, '', '')
        providers = [p for p in config.get('providers', []) if isinstance(p, dict)]
        connections = []
        from backend.inference.router import source_context_reason
        for p in providers:
            if p.get('candidate_only') is True:
                continue
            ready = provider_is_ready(p, budget_mode='authorized')
            source_reason = source_context_reason(p)
            connections.append({
                'name': p.get('name'), 'kind': p.get('kind'), 'model': p.get('model'),
                'enabled': p.get('enabled') is True, 'ready': ready,
                'free_confirmed': p.get('free_confirmed') is True,
                'billing_allowed': p.get('billing_allowed') is True,
                'allow_sensitive': p.get('allow_sensitive') is True,
                'source_context_eligible': source_reason == 'eligible',
                'source_context_reason': source_reason,
                'capabilities': list(p.get('capabilities') or []),
                'tasks': list(p.get('tasks') or []),
                'has_key': bool(os.environ.get(p.get('api_key_env', ''), '').strip()) if p.get('api_key_env') else None,
                'issue': '' if ready else (
                    'DISABLED' if p.get('enabled') is not True else
                    'MISSING_CREDENTIAL' if (p.get('api_key_env') and not os.environ.get(p.get('api_key_env'), '').strip()
                                             and p.get('auth_optional') is not True and p.get('kind') != 'ollama')
                    else 'BUDGET_OR_FREE_NOT_AUTHORIZED'),
            })
        return {
            'profile': profile,
            'preference': profile['preference'],
            'preference_label': PREFERENCE_LABELS.get(profile['preference'], profile['preference']),
            'primary_provider': profile.get('primary_provider') or '',
            'primary_model': profile.get('primary_model') or '',
            'allowed_providers': list(profile.get('allowed_providers') or []),
            'budget_mode': profile.get('budget_mode'),
            'onboarding_completed': bool(profile.get('onboarding_completed')),
            'effective_primary': ({
                'provider_name': chosen.get('name'), 'model': model, 'kind': chosen.get('kind'),
                'billing_allowed': chosen.get('billing_allowed') is True,
                'free_confirmed': chosen.get('free_confirmed') is True,
                'reason': issue or None,
            } if chosen else {'provider_name': None, 'model': None, 'reason': issue or 'NO_AUTHORIZED_PROVIDER'}),
            'connected': chosen is not None,
            'connections': connections,
            'preferences': [{'id': key, 'label': PREFERENCE_LABELS[key]} for key in PREFERENCES],
            'budget_modes': [
                {'id': 'free_only', 'label': 'Solo rutas gratuitas o locales'},
                {'id': 'authorized', 'label': 'También conexiones con cuota ya autorizadas'},
            ],
        }

    def candidates(self, config: dict | None, *, task: str = 'chat', needs_tools: bool = False,
                   needs_vision: bool = False, sensitive: bool = False, provider_name: str | None = None,
                   model: str | None = None, exclude: Iterable[tuple[str, str]] = (),
                   preference: str | None = None, cloud_only: bool = False) -> list[dict[str, str]]:
        profile = self._load()
        config = config or {}
        mode = effective_preference(preference or profile.get('preference'), task)
        scratch = {**profile, 'preference': mode}
        ordered = self._ordered_providers(config, scratch)
        primary, _issue, primary_model = self._resolve_primary(config, scratch) if ordered else (None, 'NO_AUTHORIZED_PROVIDER', '')
        excluded = {(str(p), str(m)) for p, m in (exclude or ())}
        candidates: list[dict[str, str]] = []
        metadata_deadline = time.monotonic() + 2

        def add(provider: dict, candidate_model: str) -> None:
            if not provider or not candidate_model:
                return
            if cloud_only and not cloud_provider(provider):
                return
            key = (provider['name'], candidate_model)
            if key in excluded or provider.get('kind') == 'freellmapi' and provider.get('name') != (provider_name or ''):
                return
            if not provider_is_ready(provider, budget_mode=profile.get('budget_mode') or 'free_only'):
                return
            if not provider_can_serve(provider, task=task, needs_tools=needs_tools,
                                      needs_vision=needs_vision, sensitive=sensitive):
                return
            # A cloud key can authorize a catalogue, but the saved connection's
            # vision declaration describes its configured model, not every id
            # in that catalogue. Unknown variants never inherit image access.
            if needs_vision and provider.get('kind') == 'ollama_cloud':
                from .ollama_capabilities import declared_capabilities
                declared = declared_capabilities(provider, candidate_model, deadline=metadata_deadline)
                if declared is not None:
                    if 'vision' not in declared:
                        return
                elif _norm_model(candidate_model) != _norm_model(provider.get('model', '')):
                    return
            if any(item['provider_name'] == key[0] and item['model'] == key[1] for item in candidates):
                return
            candidates.append({'provider_name': key[0], 'model': key[1], 'kind': provider.get('kind') or ''})

        # An explicit request wins when its route is real and ready.
        if provider_name and model:
            name = resolve_provider_name(config, provider_name) or provider_name
            explicit = next((p for p in (config.get('providers') or []) if isinstance(p, dict)
                             and p.get('name') == name), None)
            if explicit is not None:
                cleaned = str(model)
                if explicit.get('kind') != 'ollama_cloud' and _norm_model(cleaned) != _norm_model(explicit.get('model', '')):
                    # Same provider can only receive a different id when it
                    # was declared as supported; never invent model ids.
                    declared = {_norm_model(m) for m in (explicit.get('fallback_models') or [])}
                    if _norm_model(cleaned) not in declared:
                        cleaned = str(explicit.get('model') or '')
                if preference is None:
                    add(explicit, cleaned)
        if primary is not None:
            add(primary, primary_model)
        for provider in ordered:
            for candidate_model in _provider_models(provider, mode):
                add(provider, candidate_model)
        # Explicit requested provider comes before global primary unless it
        # was incompatible and already dropped.
        if provider_name and model and candidates:
            named = resolve_provider_name(config, provider_name) or provider_name
            candidates.sort(key=lambda item: 0 if item['provider_name'] == named else 1)
        return candidates

    def resolve_for_act(self, config: dict | None, act: dict[str, Any]) -> dict[str, str] | None:
        """Global inheritance for an Act; explicit advanced overrides keep their binding."""
        profile = self._load()
        intel = act.get('intelligence') or {}
        inherit = intel.get('inherit_global')
        if inherit is False:
            return None
        # Profiles created before the flag existed inherit only when they are
        # Syndicate Acts; personal/custom Acts keep their explicit binding.
        if inherit is None and not str(act.get('agent_id', '')).startswith('syndicate-'):
            return None
        if profile.get('preference') == 'manual' and not profile.get('primary_provider'):
            return None
        config = config or {}
        if intel.get('cloud_only') is True or str(act.get('agent_id', '')) in {
                'syndicate-' + name.lower() for name in PACKS}:
            config = {**config, 'providers': [p for p in config.get('providers', []) if cloud_provider(p)]}
        ordered = self._ordered_providers(config, profile)
        if not ordered:
            return None
        primary, _issue, primary_model = self._resolve_primary(config, profile)
        name = act.get('name')
        pack = PACKS.get(str(name or '').upper(), {})
        provider = primary
        model = primary_model
        if provider is not None:
            preferred = [pack.get('primary'), pack.get('secondary')]
            available = _provider_models(provider, effective_preference(profile.get('preference')))
            norm_available = {_norm_model(item): item for item in available}
            for wanted in preferred:
                if not wanted:
                    continue
                match = next((value for key, value in norm_available.items()
                              if key == _norm_model(wanted) or key.startswith(_norm_model(wanted))), None)
                if match:
                    model = match
                    break
        return {'provider_name': provider['name'], 'model': model} if provider else None

    def save(self, patch: dict[str, Any], config: dict | None = None) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError('Perfil de inteligencia inválido')
        allowed = {'preference', 'primary_provider', 'primary_model', 'allowed_providers',
                   'budget_mode', 'onboarding_completed'}
        if set(patch) - allowed:
            raise ValueError('Campos de perfil de inteligencia no admitidos')
        profile = self._load()
        if 'preference' in patch:
            if patch['preference'] not in PREFERENCES:
                raise ValueError('Preferencia de inteligencia inválida')
            profile['preference'] = patch['preference']
        if 'budget_mode' in patch:
            if patch['budget_mode'] not in BUDGET_MODES:
                raise ValueError('Modo de presupuesto inválido')
            profile['budget_mode'] = patch['budget_mode']
        names = {p.get('name') for p in (config or {}).get('providers', []) if isinstance(p, dict)}
        if 'primary_provider' in patch:
            name = str(patch['primary_provider'] or '').strip()
            if name and names and name not in names:
                raise ValueError('La conexión principal no existe en la configuración actual')
            profile['primary_provider'] = name
            if not name:
                profile['primary_model'] = ''
        if 'primary_model' in patch:
            model = str(patch['primary_model'] or '').strip()
            if len(model) > 200:
                raise ValueError('Identificador de modelo demasiado largo')
            if model and model.startswith(('sk-', 'AIza')) or re.fullmatch(r'[0-9a-fA-F]{24,}\.[A-Za-z0-9_-]{16,}', model or ''):
                raise ValueError('Ese valor parece una clave; no se guarda como modelo')
            profile['primary_model'] = model
        if 'allowed_providers' in patch:
            values = patch['allowed_providers']
            if not isinstance(values, list) or len(values) > 40 or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError('Proveedores alternativos inválidos')
            clean = list(dict.fromkeys(v.strip() for v in values))
            if names and any(v not in names for v in clean):
                raise ValueError('Uno de los proveedores alternativos no existe')
            profile['allowed_providers'] = clean
        if 'onboarding_completed' in patch:
            if type(patch['onboarding_completed']) is not bool:
                raise ValueError('onboarding_completed debe ser booleano')
            profile['onboarding_completed'] = patch['onboarding_completed']
        # Pick a sane primary automatically when the user leaves it empty.
        if config and not profile.get('primary_provider'):
            chosen, _issue, chosen_model = self._resolve_primary(config, profile)
            if chosen:
                profile['primary_provider'] = chosen['name']
                profile['primary_model'] = profile.get('primary_model') or chosen_model
        self._write(profile)
        return self.public(config)

    def sync_with_config(self, config: dict | None, old_name: str = '', new_name: str = '') -> dict[str, Any]:
        """Keep the stored profile consistent after a connection is renamed/removed."""
        profile = self._load()
        config = config or {}
        names = {p.get('name') for p in config.get('providers', []) if isinstance(p, dict)}
        changed = False
        if old_name and new_name and profile.get('primary_provider') == old_name and new_name in names:
            profile['primary_provider'] = new_name
            changed = True
        if profile.get('primary_provider') and profile['primary_provider'] not in names:
            profile['primary_provider'] = ''
            profile['primary_model'] = ''
            changed = True
        kept = [name for name in profile.get('allowed_providers') or [] if name in names]
        if kept != (profile.get('allowed_providers') or []):
            profile['allowed_providers'] = kept
            changed = True
        if config and not profile.get('primary_provider'):
            chosen, _issue, model = self._resolve_primary(config, profile)
            if chosen:
                profile['primary_provider'] = chosen['name']
                profile['primary_model'] = model
                changed = True
        if changed or not self._db_has_row():
            self._write(profile)
        return profile

    def _db_has_row(self) -> bool:
        with self._lock:
            return self._db.execute('SELECT 1 FROM axx_intelligence_profile WHERE id=1').fetchone() is not None

    def mark_onboarded(self) -> None:
        profile = self._load()
        profile['onboarding_completed'] = True
        self._write(profile)
