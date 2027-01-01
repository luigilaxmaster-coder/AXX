"""Estimated spend of paid models in Magic Pen, with a hard ceiling the owner chooses (5 USD by default).

It counts tokens the provider reports and multiplies them by the connection's own prices (``usd_per_mtok_in`` / ``usd_per_mtok_out``) or, when
a connection declares none, by a stated assumption. It is an estimate, never an invoice. Subscriptions (ChatGPT/Codex), local Ollama and
connections confirmed free are not metered. Only usage numbers are stored: no prompts, answers, images or keys.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
import math
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional

DEFAULT_LIMIT_USD = 5.0
MAX_LIMIT_USD = 1000.0
ASSUMED_PRICES = {'in': 3.0, 'out': 15.0}  # Fallback ONLY for uncalibrated non-Ollama paid providers
# Provider-calibrated pricing (USD per 1M tokens) grounded in real reconciled statements
PROVIDER_CALIBRATED_PRICES: Dict[str, Dict[str, Any]] = {
    'ollama_cloud': {
        'in': 0.40,
        'out': 1.60,
        'confidence': 'reconciled_calibrated',
        'source': 'ollama_cloud_panel_reconciliation_2026-12-03',
    },
}
CACHE_WRITE_FACTOR, CACHE_READ_FACTOR = 1.25, 0.10  # of the input price, the usual prompt-cache terms
MAX_ENTRIES = 5000
UNMETERED_KINDS = {'ollama', 'compat'}
_LOCK = threading.RLock()


class BudgetExceeded(ValueError):
    """The estimated spend reached the owner's ceiling; no further paid call is made."""


def is_metered(connection: Dict[str, Any]) -> bool:
    """True when calls through this connection cost money. Codex is a subscription; unknown connections count as paid, the safe side."""
    if connection.get('name') == '@codex' or connection.get('protocol') == 'codex':
        return False
    if connection.get('free_confirmed') is True:
        return False
    if connection.get('kind') in UNMETERED_KINDS:
        from backend.inference.provider_settings import local_address
        from urllib.parse import urlsplit
        if local_address(urlsplit(connection.get('base_url', 'http://127.0.0.1')).hostname):
            return False
    return True


def prices_for(connection: Dict[str, Any]) -> Dict[str, Any]:
    declared_in, declared_out = connection.get('usd_per_mtok_in'), connection.get('usd_per_mtok_out')
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1000 for v in (declared_in, declared_out)):
        return {'in': float(declared_in), 'out': float(declared_out), 'assumed': False, 'confidence': 'provider_declared'}
    kind = str(connection.get('kind') or '').strip().lower()
    base_url = str(connection.get('base_url') or '').lower()
    if kind == 'ollama_cloud' or 'ollama.com' in base_url:
        cal = PROVIDER_CALIBRATED_PRICES['ollama_cloud']
        return {'in': cal['in'], 'out': cal['out'], 'assumed': False, 'confidence': cal['confidence'], 'source': cal['source']}
    return {**ASSUMED_PRICES, 'assumed': True, 'confidence': 'uncalibrated_fallback'}


def estimate_usd(usage: Dict[str, Any], prices: Dict[str, Any]) -> float:
    def count(key: str) -> int:
        value = usage.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0
    per_token_in, per_token_out = prices['in'] / 1_000_000, prices['out'] / 1_000_000
    return (count('input_tokens') * per_token_in + count('cache_creation_input_tokens') * per_token_in * CACHE_WRITE_FACTOR
            + count('cache_read_input_tokens') * per_token_in * CACHE_READ_FACTOR + count('output_tokens') * per_token_out)


BUDGET_MODES = ('fixed_budget', 'pay_as_you_go', 'free_only', 'subscription')


def uncapped_connection_id(connection: Dict[str, Any]) -> str:
    """Identity an owner's no-local-cap grant binds to: endpoint, route and credential, not the model."""
    from backend.inference.router import profile_id
    return profile_id({**(connection or {}), 'model': None})


def uncapped_authorized(connection: Dict[str, Any]) -> bool:
    grant = (connection or {}).get('uncapped_authorization')
    return isinstance(grant, dict) and grant.get('connection_id') == uncapped_connection_id(connection)


def set_budget_mode(entry: Dict[str, Any], mode: str, *, authorize_uncapped: bool = False) -> None:
    """Single writer for budget_mode. pay_as_you_go only lifts AXX's local cap after an explicit owner grant;
    provider quotas, 429s, concurrency, loop guards and the ledger are untouched."""
    if mode not in BUDGET_MODES:
        raise ValueError('Modo de presupuesto inválido')
    entry['budget_mode'] = mode
    if mode == 'pay_as_you_go' and authorize_uncapped is True:
        entry['uncapped_authorization'] = {'connection_id': uncapped_connection_id(entry), 'authorized_at': int(time.time()),
                                           'scope': 'local_budget_only', 'auto_purchase_credits': False}
    elif mode != 'pay_as_you_go' or not uncapped_authorized(entry):
        entry.pop('uncapped_authorization', None)


def budget_mode_for(connection: Dict[str, Any]) -> str:
    mode = str((connection or {}).get('budget_mode') or '').strip()
    if mode == 'pay_as_you_go' and not uncapped_authorized(connection):
        # Missing or stale grant (credential/endpoint changed): keep the local cap.
        return 'fixed_budget'
    if mode in BUDGET_MODES:
        return mode
    if not is_metered(connection):
        return 'subscription' if (connection or {}).get('name') == '@codex' else 'free_only'
    return 'fixed_budget'


class SpendBudget:
    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path, self.clock = Path(path), clock
        self._data = self._load()

    def _load(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and isinstance(data.get('entries'), list):
                limit = data.get('limit_usd')
                return {'limit_usd': float(limit) if isinstance(limit, (int, float)) and 0 < limit <= MAX_LIMIT_USD else DEFAULT_LIMIT_USD,
                        'since': float(data.get('since') or self.clock()), 'entries': [e for e in data['entries'] if isinstance(e, dict)][-MAX_ENTRIES:],
                        'spent_before_trim': float(data.get('spent_before_trim') or 0),
                        'reconciliations': [r for r in (data.get('reconciliations') or []) if isinstance(r, dict)][-50:],
                        'reservations': {str(k)[:128]: {'usd': float(v['usd']), 'state': str(v.get('state', 'unknown'))[:20]}
                            for k, v in (data.get('reservations', {}) if isinstance(data.get('reservations', {}), dict) else {}).items()
                            if isinstance(v, dict) and type(v.get('usd')) in (int, float) and math.isfinite(v['usd']) and 0 <= v['usd'] <= MAX_LIMIT_USD}}
        except (OSError, ValueError, TypeError):
            pass
        return {'limit_usd': DEFAULT_LIMIT_USD, 'since': self.clock(), 'entries': [], 'spent_before_trim': 0.0, 'reconciliations': [], 'reservations': {}}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        try:
            temporary.write_text(json.dumps(self._data, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def _refresh(self):
        if self.path.exists():
            self._data = self._load()

    def reserved(self):
        return sum(v['usd'] for v in self._data.get('reservations', {}).values())

    def spent(self) -> float:
        with _LOCK:
            return round(self._data['spent_before_trim'] + sum(float(e.get('usd', 0)) for e in self._data['entries']), 6)

    def reconcile_provider_statement(
        self,
        *,
        provider: str,
        provider_reported_usd: float,
        provider_reported_requests: int | None = None,
        provider_reported_tokens: int | None = None,
        credits_consumed: float | None = None,
        period_start: str = '',
        notes: str = '',
    ) -> Dict[str, Any]:
        """Record an official provider billing panel statement WITHOUT deleting or overwriting history."""
        with _LOCK:
            self._refresh()
            rec = {
                'provider': str(provider)[:64],
                'provider_reported_usd': round(float(provider_reported_usd), 4),
                'provider_reported_requests': int(provider_reported_requests) if provider_reported_requests is not None else None,
                'provider_reported_tokens': int(provider_reported_tokens) if provider_reported_tokens is not None else None,
                'credits_consumed': float(credits_consumed) if credits_consumed is not None else None,
                'period_start': str(period_start)[:32],
                'notes': str(notes)[:200],
                'reconciled_at': round(self.clock(), 1),
            }
            self._data.setdefault('reconciliations', []).append(rec)
            self._save()
            return rec

    def summary(self) -> Dict[str, Any]:
        with _LOCK:
            self._refresh()
            now = self.clock()
            spent, limit = self.spent(), self._data['limit_usd']
            reserved = self.reserved()
            entries = self._data['entries']
            recons = self._data.get('reconciliations') or []
            latest_rec = recons[-1] if recons else None
            rec_at = float(latest_rec.get('reconciled_at', 0)) if latest_rec else 0.0

            cal_prices = PROVIDER_CALIBRATED_PRICES['ollama_cloud']
            cal_total = sum(
                estimate_usd(e, cal_prices) if (e.get('assumed_prices') is True and 'axx' in str(e.get('connection', '')).lower())
                else float(e.get('usd', 0))
                for e in entries
            )
            pending_rec_usd = sum(
                estimate_usd(e, cal_prices) if (e.get('assumed_prices') is True and 'axx' in str(e.get('connection', '')).lower())
                else float(e.get('usd', 0))
                for e in entries if float(e.get('at', 0)) > rec_at
            )
            daily = sum(
                estimate_usd(e, cal_prices) if (e.get('assumed_prices') is True and 'axx' in str(e.get('connection', '')).lower())
                else float(e.get('usd', 0))
                for e in entries if now - float(e.get('at', 0)) <= 86400
            )
            weekly = sum(
                estimate_usd(e, cal_prices) if (e.get('assumed_prices') is True and 'axx' in str(e.get('connection', '')).lower())
                else float(e.get('usd', 0))
                for e in entries if now - float(e.get('at', 0)) <= 7 * 86400
            )
            monthly = sum(
                estimate_usd(e, cal_prices) if (e.get('assumed_prices') is True and 'axx' in str(e.get('connection', '')).lower())
                else float(e.get('usd', 0))
                for e in entries if now - float(e.get('at', 0)) <= 30 * 86400
            )
            in_toks = sum(int(e.get('input_tokens', 0)) for e in entries)
            out_toks = sum(int(e.get('output_tokens', 0)) for e in entries)
            prov_usd = latest_rec['provider_reported_usd'] if latest_rec else None
            avg_per_req = (
                round(prov_usd / max(1, latest_rec['provider_reported_requests']), 5)
                if latest_rec and latest_rec.get('provider_reported_requests')
                else round(cal_total / max(1, len(entries)), 5)
            )
            return {
                'limit_usd': limit,
                'spent_usd': round(spent, 4),  # preserved legacy sum for backward compatibility
                'legacy_uncalibrated_usd': round(spent, 4),
                'local_estimated_usd_calibrated': round(cal_total, 4),
                'provider_reported_usd': prov_usd,
                'provider_reported_requests': latest_rec.get('provider_reported_requests') if latest_rec else None,
                'provider_reported_tokens': latest_rec.get('provider_reported_tokens') if latest_rec else None,
                'credits_consumed': latest_rec.get('credits_consumed') if latest_rec else None,
                'pending_reconciliation_usd': round(pending_rec_usd, 4),
                'reconciled_at': rec_at or None,
                'confidence': 'reconciled_calibrated' if latest_rec else 'uncalibrated_fallback',
                'avg_usd_per_request_calibrated': avg_per_req,
                'monthly_projection_usd': round(avg_per_req * 300, 2),  # simulator @ ~10 calls/day
                'reserved_usd': round(reserved, 4),
                'remaining_usd': round(max(0.0, limit - spent - reserved), 4),
                'calls': len(entries),
                'daily_usd': round(daily, 4), 'weekly_usd': round(weekly, 4), 'monthly_usd': round(monthly, 4),
                'input_tokens_total': in_toks, 'output_tokens_total': out_toks,
                'modes_supported': list(BUDGET_MODES),
                'since': self._data['since'], 'estimate': True,
                'assumed_prices': ASSUMED_PRICES,
                'calibrated_prices': PROVIDER_CALIBRATED_PRICES,
            }

    def check(self, connection: Dict[str, Any]) -> None:
        """Called before every call. Respects per-profile budget_mode (fixed_budget, pay_as_you_go, free_only, subscription)."""
        mode = budget_mode_for(connection)
        if mode == 'free_only':
            if is_metered(connection):
                raise BudgetExceeded('El perfil está en modo Free Only y no permite conexiones de pago.')
            return
        if mode in ('pay_as_you_go', 'subscription') or not is_metered(connection):
            return
        with _LOCK:
            self._refresh()
            if self.spent()+self.reserved() >= self._data['limit_usd']:
                raise BudgetExceeded(f"Se alcanzó el presupuesto de {self._data['limit_usd']:.2f} USD (gasto estimado {self.spent():.2f} USD). "
                                     'Súbelo o restablécelo en «Mejores modelos», o elige un modelo gratuito o de suscripción.')

    @contextmanager
    def reserve_generation(self, connection, *, request_id, input_tokens_upper, max_output_tokens, min_output_tokens=512):
        """Persist a conservative quote before dispatch. Never changes the owner's limit.

        In pay_as_you_go mode, no internal USD cap blocks dispatch, while concurrency locks,
        duplicate request_id guards, and full usage accounting remain strictly active.
        """
        quote = {'max_tokens': max_output_tokens, 'dispatched': False, 'budget_mode': budget_mode_for(connection)}
        mode = quote['budget_mode']
        if mode == 'free_only' and is_metered(connection):
            raise BudgetExceeded('El perfil está en modo Free Only y no permite conexiones de pago.')
        if not is_metered(connection):
            yield quote
            return
        with _LOCK:
            self._refresh()
            if request_id in self._data['reservations']:
                raise BudgetExceeded('La llamada conserva un coste pendiente; no se repetirá sin reconciliarlo.')
            if any(e.get('request_id') == request_id for e in self._data['entries']):
                raise BudgetExceeded('Llamada duplicada: ese request_id ya fue facturado y no se reenviará.')
            prices = prices_for(connection)
            if mode == 'pay_as_you_go':
                allowed = max_output_tokens
                usd = estimate_usd({'cache_creation_input_tokens': input_tokens_upper, 'output_tokens': allowed}, prices)
            else:
                input_cost = estimate_usd({'cache_creation_input_tokens': input_tokens_upper}, prices)
                remaining = self._data['limit_usd']-self.spent()-self.reserved()-input_cost
                allowed = max_output_tokens if prices['out'] == 0 else min(max_output_tokens, math.floor(remaining*1000000/prices['out']))
                if remaining < 0 or allowed < min(min_output_tokens, max_output_tokens):
                    raise BudgetExceeded('El presupuesto restante no cubre la entrada y una respuesta acotada. No se ha enviado la llamada al proveedor.')
                usd = estimate_usd({'cache_creation_input_tokens': input_tokens_upper, 'output_tokens': allowed}, prices)
            quote['max_tokens'] = allowed
            self._data['reservations'][request_id] = {'usd': min(usd, MAX_LIMIT_USD), 'state': 'pending'}
            self._save()
        try:
            yield quote
        finally:
            with _LOCK:
                self._refresh()
                if request_id in self._data['reservations']:
                    attempted = quote.get('upstream_attempted', quote['dispatched'])
                    if attempted:
                        self._data['reservations'][request_id]['state'] = 'unknown'
                    else:
                        self._data['reservations'].pop(request_id, None)
                    self._save()

    def record(self, connection: Dict[str, Any], usage: Optional[Dict[str, Any]], purpose: str = '', *, request_id=None) -> float:
        """Add one call. Returns its estimated cost in USD (0 when unmetered or when the provider reported no usage)."""
        if not is_metered(connection) or not isinstance(usage, dict):
            return 0.0
        prices = prices_for(connection)
        usd = round(estimate_usd(usage, prices), 6)
        with _LOCK:
            self._refresh()
            if request_id is not None:
                self._data['reservations'].pop(request_id, None)
            self._data['entries'].append({'at': round(self.clock(), 1), 'connection': str(connection.get('name', ''))[:80], 'model': str(connection.get('model', ''))[:120],
                                          'purpose': purpose[:30], 'usd': usd, 'assumed_prices': prices['assumed'],
                                          **({'request_id': str(request_id)[:128]} if request_id is not None else {}),
                                          **{k: usage[k] for k in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')
                                             if isinstance(usage.get(k), int) and not isinstance(usage.get(k), bool)}})
            if len(self._data['entries']) > MAX_ENTRIES:
                overflow = self._data['entries'][:-MAX_ENTRIES]
                self._data['spent_before_trim'] += sum(float(e.get('usd', 0)) for e in overflow)
                self._data['entries'] = self._data['entries'][-MAX_ENTRIES:]
            self._save()
        return usd

    def configure(self, *, limit_usd: Optional[float] = None, reset: bool = False) -> Dict[str, Any]:
        """The owner's decision: change the ceiling and/or start counting again. Never called by a model or by page content."""
        with _LOCK:
            self._refresh()
            if limit_usd is not None:
                if isinstance(limit_usd, bool) or not isinstance(limit_usd, (int, float)) or not 0 < limit_usd <= MAX_LIMIT_USD:
                    raise ValueError(f'El presupuesto debe estar entre 0 y {MAX_LIMIT_USD:.0f} USD.')
                self._data['limit_usd'] = float(limit_usd)
            if reset:
                self._data.update(entries=[], spent_before_trim=0.0, since=self.clock())
                self._data['reservations'] = {k: v for k, v in self._data['reservations'].items() if v['state'] == 'pending'}
            self._save()
        return self.summary()
