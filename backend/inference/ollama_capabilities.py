"""Bounded cache of public Ollama Cloud modality declarations, never aptitudes.

POST /api/show is metadata only: no generation, download or credential transfer.
https://docs.ollama.com/api/show
"""
from __future__ import annotations
import json
import re
import threading
import time
import urllib.parse
import urllib.request

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, frozenset[str] | None]] = {}
_INFLIGHT: set[str] = set()
_MAX_BYTES = 2 * 1024 * 1024
_CATALOG: tuple[float, dict[str, frozenset[str]]] = (0.0, {})
_CATALOG_INFLIGHT = False


def _official(provider: dict) -> bool:
    if provider.get('kind') != 'ollama_cloud':
        return False
    try:
        url = urllib.parse.urlsplit(provider.get('base_url') or '')
        return (url.scheme == 'https' and url.hostname == 'ollama.com' and url.port in (None, 443)
                and not (url.username or url.password or url.query or url.fragment)
                and url.path.rstrip('/') in ('', '/v1', '/api'))
    except ValueError:
        return False


def available_models(provider: dict, *, deadline: float | None = None) -> dict[str, frozenset[str]] | None:
    """Return current public catalogue ids; an unavailable catalogue stays unknown."""
    global _CATALOG, _CATALOG_INFLIGHT
    if not _official(provider):
        return None
    now = time.monotonic()
    with _LOCK:
        if _CATALOG[0] > now:
            return dict(_CATALOG[1]) if _CATALOG[1] else None
        if _CATALOG_INFLIGHT:
            return None
        remaining = (deadline if deadline is not None else now + 2) - now
        if remaining <= 0:
            return None
        _CATALOG_INFLIGHT = True
    models = {}
    try:
        from .router import NoRedirect
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        with opener.open('https://ollama.com/api/tags', timeout=min(2, remaining)) as response:
            raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError('Oversize cloud catalogue')
        data = json.loads(raw)
        rows = data.get('models') if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) > 1000:
            raise ValueError('Invalid cloud catalogue')
        for row in rows:
            if not isinstance(row, dict):
                continue
            name, caps = row.get('name') or row.get('model'), row.get('capabilities')
            if (isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', name)
                    and isinstance(caps, list) and len(caps) <= 32
                    and all(isinstance(cap, str) and len(cap) <= 80 for cap in caps)):
                models[name] = frozenset(caps)
    except (OSError, ValueError, TypeError):
        pass
    finally:
        with _LOCK:
            expires = time.monotonic() + (600 if models else 30)
            _CATALOG = (expires, models)
            for name, caps in models.items():
                _CACHE[name] = (expires, caps)
            while len(_CACHE) > 256:
                _CACHE.pop(next(iter(_CACHE)))
            _CATALOG_INFLIGHT = False
    return dict(models) if models else None


def canonical_model(provider: dict, model: str, *, deadline: float | None = None) -> str:
    models = available_models(provider, deadline=deadline)
    if not models or model in models:
        return model
    # Resolve only a unique tag alias from the current catalogue. Never guess a
    # different family, choose among ambiguous tags, or rewrite preferences.
    if ':' not in model:
        matches = [name for name in models if name.startswith(model + ':')]
        if len(matches) == 1:
            return matches[0]
    return model


def declared_capabilities(provider: dict, model: str, *, deadline: float | None = None) -> frozenset[str] | None:
    if not _official(provider) or not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{2,120}', model):
        return None
    catalog = available_models(provider, deadline=deadline)
    if catalog is not None:
        if model in catalog:
            return catalog[model]
        matches = [name for name in catalog if ':' not in model and name.startswith(model + ':')]
        if len(matches) == 1:
            return catalog[matches[0]]
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get(model)
        if cached and cached[0] > now:
            return cached[1]
        if model in _INFLIGHT:
            return None
        remaining = (deadline if deadline is not None else now + 2) - now
        if remaining <= 0:
            return None
        _INFLIGHT.add(model)
    value = None
    try:
        from .router import NoRedirect
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        request = urllib.request.Request('https://ollama.com/api/show',
            data=json.dumps({'model': model}).encode(), method='POST',
            headers={'Accept': 'application/json', 'Content-Type': 'application/json'})
        with opener.open(request, timeout=min(2, remaining)) as response:
            raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError('Oversize model metadata')
        data = json.loads(raw)
        caps = data.get('capabilities') if isinstance(data, dict) else None
        if not isinstance(caps, list) or len(caps) > 32 or not all(isinstance(cap, str) and len(cap) <= 80 for cap in caps):
            raise ValueError('Invalid model capability metadata')
        value = frozenset(caps)
    except (OSError, ValueError, TypeError):
        # No declaration is not a negative aptitude result. Unknown variants
        # cannot inherit a different model's image capability.
        pass
    finally:
        with _LOCK:
            if len(_CACHE) >= 256 and model not in _CACHE:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[model] = (time.monotonic() + (600 if value is not None else 30), value)
            _INFLIGHT.discard(model)
    return value
