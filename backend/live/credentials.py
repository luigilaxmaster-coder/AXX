"""Resolve provider credentials only from the existing DPAPI CredentialVault.

The LIVE profile never stores secrets, environment variables are not used as a
fallback for Native Live, and status output contains only non-sensitive state.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from backend.inference.vault import CredentialVault


def find_connection(config: dict[str, Any] | None, connection: str | None = None,
                    *, kind: str | None = None) -> dict[str, Any] | None:
    providers = [p for p in ((config or {}).get('providers') or []) if isinstance(p, dict)]
    if connection:
        match = next((p for p in providers if p.get('name') == connection), None)
        if match is not None:
            return match
    if kind:
        matches = [p for p in providers if p.get('kind') == kind and p.get('enabled') is True]
        if len(matches) == 1:
            return matches[0]
    return None


def resolve_vault_secret(config_path: str | Path | None, config: dict[str, Any] | None,
                         connection: str | None = None, *, kind: str | None = None) -> dict[str, Any]:
    """Return ``{state, connection, api_key}``; ``api_key`` stays in memory only."""
    entry = find_connection(config, connection, kind=kind)
    if entry is None:
        return {'state': 'NOT_CONFIGURED', 'connection': connection or None, 'api_key': None}
    reference = entry.get('api_key_env')
    if not isinstance(reference, str) or not reference.startswith('AXX_API_'):
        return {'state': 'VAULT_RECORD_REQUIRED', 'connection': entry.get('name'), 'api_key': None}
    if not config_path:
        return {'state': 'VAULT_UNAVAILABLE', 'connection': entry.get('name'), 'api_key': None}
    try:
        vault = CredentialVault(config_path)
        status = vault.status(entry)
        if status.get('state') != 'STORED_PROTECTED':
            return {'state': status.get('state') or 'NOT_CONFIGURED',
                    'connection': entry.get('name'), 'api_key': None}
        return {'state': 'READY', 'connection': entry.get('name'),
                'api_key': vault.api_key(entry)}
    except (ValueError, OSError, KeyError):
        return {'state': 'UNAVAILABLE', 'connection': entry.get('name'), 'api_key': None}


def make_lazy_resolver(config_getter: Callable[[], dict[str, Any] | None] | None,
                       config_path: str | Path | None, connection: str | None = None,
                       *, kind: str | None = None) -> Callable[[], str | None]:
    """Return a callable that reads the secret on demand and never caches/logs it."""
    def resolve() -> str | None:
        config = None
        if config_getter is not None:
            try:
                config = config_getter()
            except Exception:
                config = None
        result = resolve_vault_secret(config_path, config, connection, kind=kind)
        return result.get('api_key') if result.get('state') == 'READY' else None
    return resolve


def vault_entry_status(config_path: str | Path | None, entry: dict[str, Any] | None) -> str:
    """Return the existing Vault state for one provider entry without returning secrets."""
    if not isinstance(entry, dict):
        return 'NOT_CONFIGURED'
    reference = entry.get('api_key_env')
    if not isinstance(reference, str) or not reference.startswith('AXX_API_'):
        return 'VAULT_RECORD_REQUIRED'
    if not config_path:
        return 'VAULT_UNAVAILABLE'
    try:
        return str(CredentialVault(config_path).status(entry).get('state') or 'UNAVAILABLE')
    except (ValueError, OSError, KeyError):
        return 'UNAVAILABLE'
