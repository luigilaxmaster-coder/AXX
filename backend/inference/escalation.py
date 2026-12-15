"""Hyperdrive 3-tier escalation policy (Fast -> Intelligent Ollama -> Advanced ChatGPT).

Enforces AXX's provider policy:
- Only ChatGPT (axx-connect) and Ollama are AXX operational providers (never Gemini).
- Respects ChatGPT's 30% personal reserve and escalation_capacity() windows.
- Enforces a 401/auth circuit breaker so denied requests never spin in loops.
- Distinguishes MODEL_UNAVAILABLE from NOT_IMPLEMENTED and preserves deterministic local ops.
"""
from __future__ import annotations

import time
from typing import Any

from backend.connect.session_transport import escalation_capacity


ALLOWED_AXX_PROVIDERS = frozenset({'local_deterministic', 'ollama', 'ollama-local', 'ollama_cloud', 'axx-connect'})


class HyperdriveEscalationPolicy:
    """Deterministic tier selector with 401 circuit breaker and quota reserve awareness."""

    def __init__(self, *, auth_cooldown_s: float = 300.0, clock=time.monotonic):
        self.auth_cooldown_s = float(auth_cooldown_s)
        self.clock = clock
        self._auth_blocked: dict[str, dict[str, Any]] = {}

    def record_auth_failure(self, provider_key: str, *, status_code: int = 401, detail: str = '') -> None:
        self._auth_blocked[str(provider_key)] = {
            'status_code': int(status_code),
            'detail': str(detail)[:200],
            'blocked_at': self.clock(),
        }

    def clear_auth_failure(self, provider_key: str) -> None:
        self._auth_blocked.pop(str(provider_key), None)

    def is_auth_blocked(self, provider_key: str) -> bool:
        entry = self._auth_blocked.get(str(provider_key))
        if not entry:
            return False
        if (self.clock() - entry['blocked_at']) >= self.auth_cooldown_s:
            return False
        return True

    def provider_status(
        self,
        *,
        ollama_models: list[str] | tuple[str, ...] = (),
        ollama_cloud_enabled: bool = False,
        connect_snapshot: dict[str, Any] | None = None,
        personal_reserve: int = 30,
        chatgpt_model: str = 'gpt-6-astra',
    ) -> dict[str, Any]:
        cap_tier, cap_reason = (
            escalation_capacity(connect_snapshot, chatgpt_model, personal_reserve)
            if connect_snapshot is not None
            else ('unavailable', 'no_snapshot')
        )
        return {
            'ollama_local': {
                'available': bool(ollama_models) and not self.is_auth_blocked('ollama-local'),
                'models': list(ollama_models),
                'auth_blocked': self.is_auth_blocked('ollama-local'),
            },
            'ollama_cloud': {
                'available': bool(ollama_cloud_enabled) and not self.is_auth_blocked('ollama-cloud'),
                'auth_blocked': self.is_auth_blocked('ollama-cloud'),
            },
            'chatgpt_connect': {
                'available': cap_tier in ('selective', 'prefer_ollama') and not self.is_auth_blocked('axx-connect'),
                'capacity_tier': cap_tier,
                'capacity_reason': cap_reason,
                'personal_reserve_percent': personal_reserve,
                'auth_blocked': self.is_auth_blocked('axx-connect'),
            },
        }

    def select_route(
        self,
        task_kind: str,
        *,
        implemented: bool = True,
        deterministic_ok: bool = False,
        complexity: str = 'normal',
        ollama_models: list[str] | tuple[str, ...] = (),
        ollama_cloud_models: list[str] | tuple[str, ...] = (),
        connect_snapshot: dict[str, Any] | None = None,
        personal_reserve: int = 30,
        chatgpt_model: str = 'gpt-6-astra',
    ) -> dict[str, Any]:
        if not implemented:
            return {
                'allowed': False,
                'tier': None,
                'provider': None,
                'model': None,
                'error_code': 'NOT_IMPLEMENTED',
                'reason': f'La capacidad {task_kind!r} no tiene adaptador implementado.',
            }

        if deterministic_ok:
            return {
                'allowed': True,
                'tier': 'fast',
                'provider': 'local_deterministic',
                'model': None,
                'model_calls': 0,
                'reason': 'deterministic_fast_path',
            }

        local_ok = bool(ollama_models) and not self.is_auth_blocked('ollama-local')
        cloud_ollama_ok = bool(ollama_cloud_models) and not self.is_auth_blocked('ollama-cloud')

        connect_blocked = self.is_auth_blocked('axx-connect')
        cap_tier, cap_reason = (
            escalation_capacity(connect_snapshot, chatgpt_model, personal_reserve)
            if (connect_snapshot is not None and not connect_blocked)
            else ('auth_blocked' if connect_blocked else 'unavailable', 'auth_401' if connect_blocked else 'no_snapshot')
        )

        # Advanced complexity prefers ChatGPT only when capacity permits ('selective').
        # Under 'prefer_ollama', fall back to Ollama first to preserve the 30% reserve.
        if complexity == 'advanced':
            if cap_tier == 'selective':
                return {
                    'allowed': True,
                    'tier': 'advanced',
                    'provider': 'axx-connect',
                    'model': chatgpt_model,
                    'model_calls': 1,
                    'reason': 'chatgpt_selective_authorized',
                }
            if local_ok:
                return {
                    'allowed': True,
                    'tier': 'intelligent',
                    'provider': 'ollama-local',
                    'model': ollama_models[0],
                    'model_calls': 1,
                    'fallback_from': 'axx-connect',
                    'reason': f'fallback_ollama_from_{cap_tier}',
                }
            if cloud_ollama_ok:
                return {
                    'allowed': True,
                    'tier': 'intelligent',
                    'provider': 'ollama_cloud',
                    'model': ollama_cloud_models[0],
                    'model_calls': 1,
                    'fallback_from': 'axx-connect',
                    'reason': f'fallback_ollama_cloud_from_{cap_tier}',
                }
            if cap_tier == 'prefer_ollama':
                return {
                    'allowed': True,
                    'tier': 'advanced',
                    'provider': 'axx-connect',
                    'model': chatgpt_model,
                    'model_calls': 1,
                    'reason': 'chatgpt_no_local_ollama_fallback',
                }

        # Standard / intelligent tier prefers local Ollama first, then authorized Ollama Cloud / ChatGPT.
        if local_ok:
            return {
                'allowed': True,
                'tier': 'intelligent',
                'provider': 'ollama-local',
                'model': ollama_models[0],
                'model_calls': 1,
                'reason': 'local_ollama_ready',
            }
        if cloud_ollama_ok:
            return {
                'allowed': True,
                'tier': 'intelligent',
                'provider': 'ollama_cloud',
                'model': ollama_cloud_models[0],
                'model_calls': 1,
                'reason': 'ollama_cloud_ready',
            }
        if cap_tier in ('selective', 'prefer_ollama'):
            return {
                'allowed': True,
                'tier': 'advanced',
                'provider': 'axx-connect',
                'model': chatgpt_model,
                'model_calls': 1,
                'reason': f'chatgpt_{cap_tier}',
            }

        return {
            'allowed': False,
            'tier': None,
            'provider': None,
            'model': None,
            'error_code': 'MODEL_UNAVAILABLE',
            'reason': f'No hay modelo autorizado disponible (connect={cap_tier}:{cap_reason}).',
            'auth_blocked': {
                'ollama-cloud': self.is_auth_blocked('ollama-cloud'),
                'axx-connect': self.is_auth_blocked('axx-connect'),
            },
        }
